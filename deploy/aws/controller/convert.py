"""``deploy/aws/controller/convert.py`` — the one deterministic legacy→Otto cutover
converter.

This module is the *only* thing that reads the frozen ``personal-relay``
schedule document. It is a converter, never a runtime importer: it does not
execute imported shell, does not resolve a legacy path, and does not import
``otto``. It emits fixed adapter invocations with validated arguments:

``python -m deploy.aws.controller.tick``      — one role clock (22 rows)
``python -m deploy.aws.controller.intake board`` — one board poll (12 rows)
``python -m deploy.aws.controller.observe digest|fleet`` — the two interval rows

Four subcommands, all offline and deterministic:

``plan``
    Read-only map and diff. Nothing is written; every live row is classified,
    converted and printed beside its legacy command, and every refusal is fatal.
``render``
    The validated controller projection: ``controller.toml`` (mode ``0600``,
    the five keys :data:`otto.controller.config.KNOWN_KEYS` allows), the schedule
    document it binds, and the protected ``intake.json`` the intake adapter
    reads (mode ``0600``).
``env``
    The unit's ``/etc/otto/controller.env``: the runtime variables every adapter
    reads (``OTTO_CONTROLLER_ALLOWED_HOSTS`` derived from the converted hosts,
    the fleet function, release prefix, buckets, fleet bindings and exactly one
    notify destination). A missing or malformed value is fatal, and
    ``install.sh`` refuses to install without every one of them.
``handoff``
    The frozen cut-line import: ``handoff.json`` with the adopted/held/owed
    record the controller seeds its Git control ref from, plus the journal cursor
    seed (``board:<wake>``, ``inbox:<repo_id>:<issue>``, ``<mon-id>``). An
    ``owed`` entry is a deferred occurrence the relay never launched: it carries
    the attempt's ``intent_id`` and that attempt's ``no_launch_evidence``, and a
    deferral without a slot, without proof, or with any submission evidence is
    refused rather than dropped or replayed.

Everything the operator never wants in version control — identity, board
bindings, repo ids, models — arrives in a **private bindings file** passed with
``--bindings``. A missing binding is fatal: a cutover that guessed an owner id
or a board binding would dispatch on the wrong board, which is worse than
stopping.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "ConvertRefused",
    "ConvertedRow",
    "Conversion",
    "convert_row",
    "convert_document",
    "build_intake",
    "build_handoff",
    "plan_command",
    "render_command",
    "env_command",
    "build_env",
    "handoff_command",
    "main",
]

PROG = "python -m deploy.aws.controller.convert"

#: The interpreter a rendered schedule command names. The installer passes the
#: pinned venv's absolute path; ``python`` is only the runbook/testing default.
DEFAULT_PYTHON = "python"

TICK_MODULE = "deploy.aws.controller.tick"
INTAKE_MODULE = "deploy.aws.controller.intake"
OBSERVE_MODULE = "deploy.aws.controller.observe"

#: The legacy release root. A ``cd`` into anything else is an unmapped path.
LEGACY_ROOT = "/opt/personal-relay"

#: The five keys ``otto.controller.config`` accepts in ``controller.toml``; the
#: renderer writes exactly these and nothing else (an unknown key is fatal there).
CONFIG_KEYS = ("holder", "workspace", "fence_repo", "schedules", "ledger")

#: Repository name → owner comes from the private bindings, never from this
#: file: the frozen document spells one board several ways (``otto#174``,
#: ``owner/otto#174``), and the map that resolves the short form names the
#: organisations this deployment belongs to. A published converter names none.

BOARD_REF = re.compile(r"^(?:(?P<owner>[A-Za-z0-9][A-Za-z0-9._-]*)/)?"
                       r"(?P<repo>[A-Za-z0-9][A-Za-z0-9._-]*)#(?P<issue>[1-9][0-9]*)$")
INSTANCE_ID = re.compile(r"^i-[0-9a-f]{17}$")
JOB_ID = re.compile(r"[0-9a-f]{32}")
COMMAND_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
ROLE_NAME = re.compile(r"^[a-z][a-z0-9-]*$")
WORKSPACE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DURATION = re.compile(r"^(?P<amount>[0-9]+)(?P<unit>[smhd])$")

#: Every legacy token that must never survive into a rendered command.
LEGACY_TOKENS = (
    "/opt/personal-relay",
    "relay-cli",
    "otto_tools",
    "personal-relay",
    ".local/state/personal-relay",
    "relay-defaults-converge",
)

#: ``--flag value`` arguments a route accepts, in the one order the renderer emits
#: them. A flag another route owns is refused rather than silently dropped.
TICK_VALUE_FLAGS = ("host", "role", "workspace", "target", "lane", "route", "minutes")
TICK_BOOL_FLAGS = ("deep", "allow-no-dispatch")
BOARD_VALUE_FLAGS = ("board", "wake") + TICK_VALUE_FLAGS
#: Legacy-only flags, dropped with a recorded reason. The relay's ``--state-file``
#: cursors are imported by ``handoff``, never replayed at run time; the digest
#: window and its ``--sync`` are fixed in the observe adapter.
DIGEST_VALUE_FLAGS = ("hours", "workspace")
DIGEST_BOOL_FLAGS = ("sync",)


def route_flags(route: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(value-taking, boolean)`` flags this route's own adapter accepts."""
    if route == "board":
        # ``--state-file`` is the relay's own cursor path: imported by ``handoff``
        # (where it is recorded) and never replayed at run time.
        return BOARD_VALUE_FLAGS + ("state-file",), TICK_BOOL_FLAGS
    if route == "tick":
        return TICK_VALUE_FLAGS, TICK_BOOL_FLAGS
    if route == "digest":
        return DIGEST_VALUE_FLAGS, DIGEST_BOOL_FLAGS
    return (), ()

#: The two interval rows, by the verb the live document runs. Each maps to one
#: pinned Slice-4 invocation; the relay's window/`--sync` are fixed in the
#: adapter, so a row that asked for anything else is refused rather than
#: silently narrowed.
DIGEST_HOURS = 3


class ConvertRefused(Exception):
    """The document, a row or a binding cannot be converted as written."""


# --------------------------------------------------------------------------- #
# document loading


def read_json(path: str | os.PathLike[str]) -> Any:
    def unique_fields(pairs):
        record = dict(pairs)
        if len(record) != len(pairs):
            raise ConvertRefused(f"{path} carries duplicate JSON fields")
        return record

    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    except OSError as exc:
        raise ConvertRefused(f"cannot read {path}: {exc}") from exc
    except ValueError as exc:
        raise ConvertRefused(f"{path} is not JSON: {exc}") from exc


def schedule_rows(document: Any, source: str = "<document>") -> list[dict]:
    """The rows of a relay schedule document (``{"tasks": [...]}`` or a list)."""
    rows = document.get("tasks") if isinstance(document, Mapping) else document
    if rows is None and isinstance(document, Mapping):
        rows = document.get("schedules")
    if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
        raise ConvertRefused(f"{source} carries no list of schedules")
    return [dict(row) for row in rows]


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_instant(text: Any, what: str) -> str:
    """Validate ``YYYY-MM-DDTHH:MM:SSZ`` and return it unchanged."""
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", text):
        raise ConvertRefused(f"{what} must be a canonical UTC instant, not {text!r}")
    try:
        datetime.fromisoformat(text)
    except ValueError as exc:
        raise ConvertRefused(f"{what} is not a real UTC instant: {text!r}") from exc
    return text


def atomic_write(path: Path, payload: bytes, mode: int) -> bool:
    """Write ``payload`` at ``mode`` when it differs; return whether bytes moved."""
    if path.exists() and path.read_bytes() == payload:
        os.chmod(path, mode)
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".tmp-{os.getpid()}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    os.chmod(temporary, mode)
    os.replace(temporary, path)
    return True


# --------------------------------------------------------------------------- #
# one row


def repo_owners(bindings: Mapping[str, Any] | None) -> dict[str, str]:
    """The ``owners`` binding: repository name → owner, or a refusal."""
    mapping = (bindings or {}).get("owners") or {}
    if not isinstance(mapping, Mapping) or not all(
            isinstance(key, str) and isinstance(value, str) for key, value in mapping.items()):
        raise ConvertRefused("the bindings 'owners' map must name repositories and owners")
    return dict(mapping)


def canonical_ref(text: str, what: str, *, owners: Mapping[str, str] | None = None) -> str:
    """``otto#174`` / ``owner/otto#174`` → the canonical ``owner/repo#N``."""
    match = BOARD_REF.match(str(text or "").strip())
    if match is None:
        raise ConvertRefused(f"{what} {text!r} is not an owner/repo#number reference")
    repo = match.group("repo")
    owner = match.group("owner")
    if owner is None:
        owner = dict(owners or {}).get(repo)
        if owner is None:
            raise ConvertRefused(f"{what} {text!r} names no owner and {repo!r} is unmapped: "
                                 f"pass --bindings so the owners map can resolve it")
    return f"{owner}/{repo}#{int(match.group('issue'))}"


def interval_seconds(kind: str, schedule: Any, row_id: str) -> int | None:
    """The period of an ``interval`` row; ``None`` for every other kind."""
    if str(kind).lower() != "interval":
        return None
    match = DURATION.match(str(schedule or "").strip().lower())
    if match is None:
        raise ConvertRefused(f"schedule {row_id} has an unreadable interval {schedule!r}")
    factor = {"s": 1, "m": 60, "h": 3600, "d": 86400}[match.group("unit")]
    seconds = int(match.group("amount")) * factor
    if seconds <= 0:
        raise ConvertRefused(f"schedule {row_id} has a zero interval {schedule!r}")
    return seconds


def _split_legacy(command: str, row_id: str) -> list[str]:
    """Tokenise one legacy command, refusing any ``cd`` outside the release root."""
    text = str(command or "").strip()
    if not text:
        raise ConvertRefused(f"schedule {row_id} carries no command")
    if text.startswith("cd "):
        head, separator, rest = text.partition("&&")
        if not separator:
            raise ConvertRefused(f"schedule {row_id}: `cd` without a command")
        directory = head[3:].strip().strip("'\"")
        if directory != LEGACY_ROOT:
            raise ConvertRefused(
                f"schedule {row_id}: unmapped working directory {directory!r} "
                f"(only {LEGACY_ROOT} is a legacy release root)")
        text = rest.strip()
    try:
        return shlex.split(text)
    except ValueError as exc:
        raise ConvertRefused(f"schedule {row_id}: unreadable command: {exc}") from exc


def _read_flags(tokens: Sequence[str], row_id: str, *, value_flags: Sequence[str],
                bool_flags: Sequence[str]) -> dict[str, Any]:
    """Every long flag of one token run, refusing anything outside the whitelist."""
    flags: dict[str, Any] = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if not token.startswith("--"):
            raise ConvertRefused(f"schedule {row_id}: unexpected argument {token!r}")
        name, separator, inline = token[2:].partition("=")
        if name in bool_flags:
            if separator:
                raise ConvertRefused(f"schedule {row_id}: --{name} takes no value")
            flags[name] = True
            index += 1
            continue
        if name not in value_flags:
            raise ConvertRefused(f"schedule {row_id}: unknown flag --{name}")
        if separator:
            flags[name] = inline
            index += 1
            continue
        if index + 1 >= len(tokens):
            raise ConvertRefused(f"schedule {row_id}: --{name} needs a value")
        flags[name] = tokens[index + 1]
        index += 2
    return flags


@dataclass(frozen=True)
class ConvertedRow:
    """One live row as Otto will run it."""

    schedule_id: str
    name: str
    kind: str
    schedule: str
    owner: str | None
    action: str
    command: str
    route: str
    legacy_command: str
    timeout_seconds: int | None = None
    notify_on: str | None = None
    records_slot: bool = True
    #: The live row's own last-run instant. An ``interval`` row's next slot is
    #: derived from it, so keeping it is what preserves the UTC phase instead of
    #: starting a fresh clock at install time.
    last_run_at: str | None = None
    legacy_state_file: str | None = None
    dropped_flags: tuple[str, ...] = ()
    #: parsed bindings, kept for the intake projection and the handoff record
    host: str | None = None
    role: str | None = None
    wake: str | None = None
    board: str | None = None
    target: str | None = None
    lane: str | None = None
    workspace: str | None = None
    route_name: str | None = None
    minutes: int | None = None
    deep: bool = False
    allow_no_dispatch: bool = False

    @property
    def wake_name(self) -> str | None:
        """The agent this row wakes — its board addressee, else its owner."""
        return self.wake or self.owner

    def document(self) -> dict:
        """The row as the controller's schedule document carries it."""
        row: dict[str, Any] = {
            "id": self.schedule_id,
            "name": self.name,
            "kind": self.kind,
            "schedule": self.schedule,
            "enabled": True,
            "action": self.action,
            "command": self.command,
            "route": self.route,
        }
        for key, value in (("owner", self.owner),
                           ("timeout_seconds", self.timeout_seconds),
                           ("notify_on", self.notify_on),
                           ("last_run_at", self.last_run_at),
                           ("cwd", None),
                           ("records_slot", self.records_slot),
                           ("host", self.host),
                           ("role", self.role),
                           ("wake", self.wake),
                           ("board", self.board),
                           ("target", self.target),
                           ("lane", self.lane),
                           ("workspace", self.workspace),
                           ("minutes", self.minutes),
                           ("deep", self.deep or None),
                           ("allow_no_dispatch", self.allow_no_dispatch or None)):
            if value is not None:
                row[key] = value
        return row

    def manifest(self) -> dict:
        return {
            "id": self.schedule_id,
            "name": self.name,
            "kind": self.kind,
            "schedule": self.schedule,
            "route": self.route,
            "host": self.host,
            "role": self.role,
            "wake": self.wake,
            "board": self.board,
            "target": self.target,
            "minutes": self.minutes,
            "deep": self.deep,
            "allow_no_dispatch": self.allow_no_dispatch,
            "last_run_at": self.last_run_at,
            # The audit keeps a *binding* to what the row used to be, not the
            # legacy path itself: a digest is checkable against the frozen
            # document and names nothing the new host would not otherwise have.
            "legacy_command_sha256": sha256_bytes(self.legacy_command.encode("utf-8")),
            "legacy_state_file_sha256": (sha256_bytes(self.legacy_state_file.encode("utf-8"))
                                         if self.legacy_state_file else None),
            "dropped_flags": list(self.dropped_flags),
            "command": self.command,
        }


def _tick_arguments(flags: Mapping[str, Any], row_id: str, *,
                    owners: Mapping[str, str] | None = None) -> str:
    """The validated ``--host … --minutes …`` run every adapter takes."""
    host = flags.get("host")
    if host is None or not INSTANCE_ID.match(str(host)):
        raise ConvertRefused(f"schedule {row_id}: --host {host!r} is not an instance id")
    role = flags.get("role")
    if role is None or not ROLE_NAME.match(str(role)):
        raise ConvertRefused(f"schedule {row_id}: --role {role!r} is not a role name")
    workspace = flags.get("workspace")
    if workspace is None or not WORKSPACE_NAME.match(str(workspace)):
        raise ConvertRefused(f"schedule {row_id}: --workspace {workspace!r} is not a workspace name")
    target = canonical_ref(str(flags.get("target") or ""), f"schedule {row_id}: --target",
                           owners=owners)
    minutes = flags.get("minutes")
    if minutes is None or not str(minutes).isdigit() or int(minutes) <= 0:
        raise ConvertRefused(f"schedule {row_id}: --minutes {minutes!r} is not a positive integer")
    parts = [f"--host {host}", f"--role {role}", f"--workspace {workspace}", f"--target {target}"]
    if flags.get("lane"):
        parts.append(f"--lane {flags['lane']}")
    if flags.get("route"):
        parts.append(f"--route {flags['route']}")
    parts.append(f"--minutes {int(minutes)}")
    if flags.get("deep"):
        parts.append("--deep")
    if flags.get("allow-no-dispatch"):
        parts.append("--allow-no-dispatch")
    return " ".join(parts)


def _split_verb(tokens: Sequence[str], row_id: str) -> tuple[str, list[str]]:
    """``(route, flag tokens)`` — the route's own verb is consumed, never parsed.

    The live document spells the same four routes two ways (a ``relay-cli``
    subcommand, or the running script itself), so the dispatcher is resolved to
    the program token and the verb after it; the verb is never read as a flag.
    """
    tail = list(tokens)
    if "-m" in tail:
        tail = tail[tail.index("-m") + 1:]
    if not tail:
        raise ConvertRefused(f"schedule {row_id}: empty command")
    program, rest = tail[0], tail[1:]
    verb = rest[0] if rest else ""
    if program.endswith("otto_tools.board_wake") or program.endswith("board_wake"):
        return "board", rest
    if program.endswith("aws-tick"):
        return "tick", rest
    if program.endswith("lead-digest"):
        return "digest", rest
    if program.endswith("relay-cli"):
        if verb == "aws-tick":
            return "tick", rest[1:]
        if verb == "lead-digest":
            return "digest", rest[1:]
        if verb == "fleet" and rest[1:2] == ["list"]:
            return "fleet", rest[2:]
    raise ConvertRefused(f"schedule {row_id}: unknown command {program!r}"
                         + (f" {verb!r}" if verb else ""))


def convert_row(row: Mapping[str, Any], *, python: str = DEFAULT_PYTHON,
                owners: Mapping[str, str] | None = None) -> ConvertedRow:
    """One live row → one fixed adapter invocation, or a refusal."""
    schedule_id = str(row.get("id") or row.get("schedule_id") or row.get("name") or "").strip()
    if not schedule_id:
        raise ConvertRefused("a schedule carries no id")
    name = str(row.get("name") or schedule_id)
    kind = str(row.get("kind") or "cron").lower()
    if kind not in ("cron", "interval", "weekly", "once"):
        raise ConvertRefused(f"schedule {schedule_id} has unknown kind {kind!r}")
    schedule = row.get("schedule")
    if kind == "cron":
        if not isinstance(schedule, str) or len(schedule.split()) != 5:
            raise ConvertRefused(f"schedule {schedule_id} has an unreadable cron expression "
                                 f"{schedule!r}")
        schedule = " ".join(schedule.split())
    interval_seconds(kind, schedule, schedule_id)
    command = str(row.get("command") or "")
    tokens = _split_legacy(command, schedule_id)
    route, arguments = _split_verb(tokens, schedule_id)
    value_flags, bool_flags = route_flags(route)
    flags = _read_flags(arguments, schedule_id, value_flags=value_flags, bool_flags=bool_flags)
    dropped: list[str] = []

    if route == "board":
        board = canonical_ref(str(flags.get("board") or ""), f"schedule {schedule_id}: --board",
                              owners=owners)
        wake = flags.get("wake")
        if wake is None or not ROLE_NAME.match(str(wake)):
            raise ConvertRefused(f"schedule {schedule_id}: --wake {wake!r} is not an agent name")
        rendered = (f"{python} -m {INTAKE_MODULE} board --board {board} --wake {wake} "
                    f"{_tick_arguments(flags, schedule_id, owners=owners)}")
        legacy_state = flags.get("state-file")
    elif route == "tick":
        rendered = (f"{python} -m {TICK_MODULE} "
                    f"{_tick_arguments(flags, schedule_id, owners=owners)}")
        legacy_state = None
    elif route == "digest":
        if flags.get("hours") is not None and str(flags["hours"]) != str(DIGEST_HOURS):
            raise ConvertRefused(f"schedule {schedule_id}: the digest window is fixed at "
                                 f"{DIGEST_HOURS}h; {flags['hours']}h cannot be preserved")
        rendered = f"{python} -m {OBSERVE_MODULE} digest"
        legacy_state = None
    else:  # fleet
        if flags:
            raise ConvertRefused(f"schedule {schedule_id}: `fleet list` takes no flags")
        rendered = f"{python} -m {OBSERVE_MODULE} fleet"
        legacy_state = None

    for extra in ("hours", "sync"):
        if extra in flags:
            dropped.append(f"--{extra}")
    if "state-file" in flags:
        dropped.append("--state-file")
    if route == "digest" and flags.get("workspace"):
        # ``observe`` binds the workspace by absolute path (OTTO_CONTROLLER_WORKSPACE),
        # never by the legacy name.
        dropped.append("--workspace")

    for token in LEGACY_TOKENS:
        if token in rendered:
            raise ConvertRefused(f"schedule {schedule_id}: rendered command still names {token!r}")

    timeout = row.get("timeout_seconds")
    return ConvertedRow(
        schedule_id=schedule_id, name=name, kind=kind, schedule=str(schedule),
        owner=(str(row["owner"]) if row.get("owner") else None),
        action=str(row.get("action") or "shell"), command=rendered, route=route,
        legacy_command=command,
        timeout_seconds=(int(timeout) if isinstance(timeout, int) else None),
        notify_on=(str(row["notify_on"]) if row.get("notify_on") else None),
        records_slot=bool(row.get("records_slot", True)),
        last_run_at=(parse_instant(row["last_run_at"], f"schedule {schedule_id}: last_run_at")
                     if row.get("last_run_at") else None),
        legacy_state_file=(str(legacy_state) if legacy_state else None),
        dropped_flags=tuple(dict.fromkeys(dropped)),
        host=(str(flags["host"]) if flags.get("host") else None),
        role=(str(flags["role"]) if flags.get("role") else None),
        wake=(str(flags["wake"]) if flags.get("wake") else None),
        board=(canonical_ref(str(flags["board"]), f"schedule {schedule_id}: --board",
                             owners=owners) if flags.get("board") else None),
        target=(canonical_ref(str(flags["target"]), f"schedule {schedule_id}: --target",
                              owners=owners) if flags.get("target") else None),
        lane=(str(flags["lane"]) if flags.get("lane") else None),
        workspace=(str(flags["workspace"]) if flags.get("workspace") else None),
        route_name=(str(flags["route"]) if flags.get("route") else None),
        minutes=(int(flags["minutes"]) if str(flags.get("minutes") or "").isdigit() else None),
        deep=bool(flags.get("deep")),
        allow_no_dispatch=bool(flags.get("allow-no-dispatch")),
    )


@dataclass(frozen=True)
class Conversion:
    """The whole document: retained rows, dropped rows and the manifest."""

    rows: tuple[ConvertedRow, ...]
    dropped: tuple[dict, ...]
    source_sha256: str
    counts: Mapping[str, Any]

    def document(self, *, source: str | None = None) -> dict:
        payload: dict[str, Any] = {
            "schema": 1,
            "note": ("Rendered by deploy/aws/controller/convert.py render from the frozen "
                     "legacy schedule document. Do not hand-edit: re-run render."),
            "source": {"sha256": self.source_sha256, **(dict(source=source) if source else {})},
            "counts": dict(self.counts),
            "schedules": [row.document() for row in self.rows],
        }
        return payload

    def manifest(self) -> dict:
        return {
            "source_sha256": self.source_sha256,
            "counts": dict(self.counts),
            "schedules": [row.manifest() for row in self.rows],
            "dropped": list(self.dropped),
        }


def convert_document(rows: Iterable[Mapping[str, Any]], *, python: str = DEFAULT_PYTHON,
                     owners: Mapping[str, str] | None = None,
                     source_sha256: str = "") -> Conversion:
    """Every live row classified: 54 in, the enabled 36 converted, 18 recorded."""
    retained: list[ConvertedRow] = []
    dropped: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        enabled = bool(row.get("enabled", True))
        schedule_id = str(row.get("id") or row.get("name") or "")
        if not enabled:
            dropped.append({"id": schedule_id, "name": row.get("name"),
                            "kind": row.get("kind"), "reason": "disabled"})
            continue
        converted = convert_row(row, python=python, owners=owners)
        if converted.schedule_id in seen:
            raise ConvertRefused(f"duplicate schedule id {converted.schedule_id!r}")
        seen.add(converted.schedule_id)
        retained.append(converted)

    conflicts = _role_conflicts(retained)
    if conflicts:
        raise ConvertRefused("; ".join(conflicts))

    routes: dict[str, int] = {}
    hosts: set[str] = set()
    for row in retained:
        routes[row.route] = routes.get(row.route, 0) + 1
        if row.host:
            hosts.add(row.host)
    counts = {
        "rows": len(retained) + len(dropped),
        "retained": len(retained),
        "dropped": len(dropped),
        "cron": sum(1 for row in retained if row.kind == "cron"),
        "interval": sum(1 for row in retained if row.kind == "interval"),
        "routes": routes,
        "hosts": sorted(hosts),
        "host_count": len(hosts),
        "boards": sorted({row.board for row in retained if row.board}),
        # A count, never the paths: the projection that lands beside the running
        # controller names no legacy location.
        "legacy_state_file_count": len({row.legacy_state_file for row in retained
                                        if row.legacy_state_file}),
    }
    return Conversion(rows=tuple(retained), dropped=tuple(dropped),
                      source_sha256=source_sha256, counts=counts)


def _role_conflicts(rows: Sequence[ConvertedRow]) -> list[str]:
    """Every agent whose clock and board path name different roles.

    Mirrors the controller's own pure check: role is what renders the brief, so
    a mismatch is refused here, before a document that cannot load is written.
    """
    first: dict[str, ConvertedRow] = {}
    conflicts: list[str] = []
    for row in rows:
        agent = row.wake_name
        if agent is None or row.route not in ("tick", "board"):
            continue
        seen = first.get(agent)
        if seen is None:
            first[agent] = row
        elif seen.role != row.role:
            conflicts.append(f"wake paths for {agent!r} name different roles: "
                             f"{seen.schedule_id} declares --role {seen.role or '(none)'} but "
                             f"{row.schedule_id} declares --role {row.role or '(none)'}")
    return conflicts


def load_conversion(source: str | os.PathLike[str], *, python: str = DEFAULT_PYTHON,
                    owners: Mapping[str, str] | None = None) -> Conversion:
    path = Path(source)
    raw = path.read_bytes()
    document = json.loads(raw.decode("utf-8"))
    rows = schedule_rows(document, str(path))
    return convert_document(rows, python=python, owners=owners,
                            source_sha256=sha256_bytes(raw))


# --------------------------------------------------------------------------- #
# render: the controller projection


def require_bindings(path: str | os.PathLike[str] | None) -> dict:
    """The private identity/binding file, refused when absent or incomplete."""
    if path is None:
        raise ConvertRefused(
            "render needs --bindings: identity, board routes and monitor bindings "
            "live in one private file, never in the public repo")
    bindings = read_json(path)
    if not isinstance(bindings, Mapping):
        raise ConvertRefused(f"{path} is not a bindings object")
    for key in ("owner_id", "self_id", "self_login", "allowed_repos", "model_route",
                "inbox", "threads", "adoptions", "routes", "monitors", "owners"):
        if key not in bindings:
            raise ConvertRefused(f"{path} is missing the binding {key!r}")
    return dict(bindings)


#: The exact fields ``otto.runtime.quick_chat.plan_resume`` reads from a trusted
#: native-session handoff. ``intake.py`` resumes the session only when all three
#: proofs hold, so the converter carries the record whole or not at all.
HANDOFF_KEYS = ("session", "native_id", "native_url", "trusted", "predecessor_stopped",
                "session_compatible")


def _continuity(entry: Mapping[str, Any], what: str) -> dict:
    """How a bound thread's session continues: a trusted ``handoff`` or ``fresh``.

    ``intake.py`` holds an owner request on a bound thread that has neither, so a
    binding that declares neither is refused here instead of rendering a thread
    that silently never answers.
    """
    handoff, fresh = entry.get("handoff"), entry.get("fresh")
    if handoff is not None and fresh is not None:
        raise ConvertRefused(f"{what} declares both 'handoff' and 'fresh'; it continues one way")
    if handoff is not None:
        if not isinstance(handoff, Mapping) or set(handoff) != set(HANDOFF_KEYS):
            raise ConvertRefused(f"{what}: 'handoff' must carry exactly {', '.join(HANDOFF_KEYS)}")
        text = ("session", "native_id", "native_url")
        flags = ("trusted", "predecessor_stopped", "session_compatible")
        if any(not isinstance(handoff[key], str) or not handoff[key] for key in text) \
                or any(not isinstance(handoff[key], bool) for key in flags):
            raise ConvertRefused(f"{what}: 'handoff' needs non-empty session ids and boolean flags")
        if handoff["session"] != handoff["native_id"] or not handoff["native_url"].startswith("file://"):
            raise ConvertRefused(f"{what}: 'handoff' must name one native session (file:// url)")
        return {"handoff": {key: handoff[key] for key in HANDOFF_KEYS}}
    if fresh is True:
        return {"fresh": True}
    raise ConvertRefused(
        f"{what} declares neither a trusted 'handoff' nor \"fresh\": true; the owner's "
        "requests on it would be held forever")


def _binding_ref(entry: Mapping[str, Any], what: str, *, repository: str | None = None,
                 issue: int | None = None, bound_session: bool = False) -> dict:
    where = repository or str(entry.get("repository") or "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*", where):
        raise ConvertRefused(f"{what} names no repository")
    repo_id = entry.get("repo_id")
    issue = issue if issue is not None else entry.get("issue")
    if not isinstance(repo_id, int) or repo_id <= 0:
        raise ConvertRefused(f"{what} ({where}#{issue}) carries no numeric repo_id")
    if not isinstance(issue, int) or issue <= 0:
        raise ConvertRefused(f"{what} ({where}) carries no issue number")
    bound = {
        "repository": where,
        "repo_id": repo_id,
        "issue": issue,
        "issue_id": entry.get("issue_id"),
        "run": str(entry.get("run") or ""),
        "trusted": list(entry.get("trusted") or ()),
        "session": str(entry.get("session") or ""),
        "binding_id": str(entry.get("binding_id") or ""),
        "generation": int(entry.get("generation") or 1),
        "wake": bool(entry.get("wake", True)),
        "wake_owner": str(entry.get("wake_owner") or "controller"),
    }
    for key in ("run", "session", "binding_id"):
        if not bound[key]:
            raise ConvertRefused(f"{what} ({where}#{issue}) is missing {key!r}")
    if bound["wake_owner"] != "controller":
        raise ConvertRefused(f"{what} ({where}#{issue}) must carry wake_owner=controller")
    if bound_session:
        bound.update(_continuity(entry, f"{what} ({where}#{issue})"))
    return bound


def _fleet_identity(record: Mapping[str, Any], what: str, *, require_command=False) -> None:
    job, command = record.get("job_id"), record.get("command_id")
    if not isinstance(job, str) or not JOB_ID.fullmatch(job):
        raise ConvertRefused(f"{what}: missing or invalid fleet job_id")
    if require_command or command is not None:
        if not isinstance(command, str) or not COMMAND_ID.fullmatch(command):
            raise ConvertRefused(f"{what}: missing or invalid SSM command_id")


def _session_monitor(entry: Mapping, binding: Mapping, sessions: Mapping, monitor_id: str) -> dict:
    what = f"monitor {monitor_id}"
    session_id = entry.get("session_id")
    session = sessions.get(session_id, {})
    instance = binding.get("instance_id")
    target = binding.get("target", entry.get("target"))
    if not isinstance(instance, str) or (instance != "local" and not INSTANCE_ID.fullmatch(instance)):
        raise ConvertRefused(f"{what}: missing or invalid instance_id")
    if session:
        kind = "local" if instance == "local" else "ec2"
        if (session.get("kind") != kind or (session.get("instance_id") or session.get("host")) != instance
                or any(session.get(k) is not None and session[k] != binding.get(k)
                       for k in ("job_id", "command_id"))):
            raise ConvertRefused(f"{what}: binding conflicts with archived session")
    # The frozen registry includes finished sessions that never obtained a
    # fleet job. Observe that final status once; never poll a legacy path.
    if (target in (None, "archived") and session.get("status") in ("done", "failed")
            and binding.get("job_id") is None and binding.get("command_id") is None):
        return {"target": "archived", "session_id": session_id, "status": session["status"]}
    if instance == "local" or target not in (None, "ec2"):
        raise ConvertRefused(f"{what}: unsupported session; verify terminal disposition before transfer")
    _fleet_identity(binding, what, require_command=True)
    return {"target": "ec2", "instance_id": instance,
            "job_id": binding["job_id"], "command_id": binding["command_id"]}


def build_intake(conversion: Conversion, bindings: Mapping[str, Any],
                 registry: Mapping[str, Any] | None = None) -> dict:
    """The protected ``intake.json`` beside ``controller.toml``.

    Routes come from the converted *board* rows joined to the private route
    bindings; monitors come from the archived registry joined to the private
    monitor bindings. An unbound board or monitor is fatal — the alternative is
    an adapter polling a board nobody is accountable for.
    """
    route_bindings = bindings.get("routes") or {}
    routes: list[dict] = []
    seen_boards: set[str] = set()
    for row in conversion.rows:
        if row.route != "board" or row.board is None or row.board in seen_boards:
            continue
        seen_boards.add(row.board)
        entry = route_bindings.get(row.board)
        if entry is None:
            raise ConvertRefused(f"no route binding for board {row.board} "
                                 f"(schedule {row.schedule_id})")
        reference = BOARD_REF.match(row.board)
        bound = _binding_ref(entry, f"route {row.board}",
                             repository=row.board.split("#")[0],
                             issue=int(reference.group("issue")))
        routes.append({
            "role": row.wake,
            "run": bound["run"],
            "binding_id": bound["binding_id"],
            "generation": bound["generation"],
            "session": bound["session"],
            "board": row.board,
            "trusted": bound["trusted"],
            "wake": bound["wake"],
            "wake_owner": "controller",
            "repo_id": bound["repo_id"],
            # The wake's own machine: an agent that writes `to_session: i-...`
            # reaches this route, and no other instance id does.
            "session_aliases": [row.host] if row.host else [],
        })

    monitor_bindings = bindings.get("monitors") or {}
    sessions = {}
    for session in (registry or {}).get("sessions") or []:
        sid = session.get("session_id") or session.get("id")
        if (not isinstance(sid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", sid)
                or sid in sessions or session.get("id", sid) != sid):
            raise ConvertRefused("invalid or duplicate archived session id")
        sessions[sid] = session
    monitors: list[dict] = []
    monitor_ids = set()
    rows = (registry or {}).get("monitors")
    if rows is not None and not isinstance(rows, list):
        raise ConvertRefused("the archived registry does not carry a monitor list")
    for entry in rows or []:
        monitor_id = str(entry.get("id") or entry.get("monitor_id") or "")
        if not monitor_id or monitor_id in monitor_ids:
            raise ConvertRefused("missing or duplicate archived monitor id")
        monitor_ids.add(monitor_id)
        binding = monitor_bindings.get(monitor_id)
        if binding is None:
            raise ConvertRefused(f"no monitor binding for {monitor_id} "
                                 f"({entry.get('label')!r})")
        kind = str(entry.get("kind") or binding.get("kind") or "board")
        if str(binding.get("kind") or kind) != kind:
            raise ConvertRefused(f"monitor {monitor_id}: the binding says "
                                 f"{binding.get('kind')!r} but the registry says {kind!r}")
        common = {
            "id": monitor_id,
            "kind": kind,
            "run": str(binding.get("run") or ""),
            "trusted": list(binding.get("trusted") or ()),
            "interval_seconds": int(entry.get("interval_seconds")
                                    or binding.get("interval_seconds") or 600),
        }
        if not common["run"]:
            raise ConvertRefused(f"monitor {monitor_id} carries no run binding")
        if kind == "board":
            reference = str(binding.get("board") or entry.get("ref") or "")
            match = BOARD_REF.match(reference)
            if match is None:
                raise ConvertRefused(f"monitor {monitor_id}: {reference!r} is not a board ref")
            monitors.append({**common, "repository": reference.split("#")[0],
                             "issue": int(match.group("issue")),
                             "repo_id": binding.get("repo_id")})
        elif kind == "session":
            monitors.append({**common, **_session_monitor(entry, binding, sessions, monitor_id)})
        else:
            raise ConvertRefused(f"monitor {monitor_id}: unsupported kind {kind!r}")

    threads = [_binding_ref(entry, "thread", bound_session=True)
               for entry in bindings.get("threads") or []]
    adoptions = [_binding_ref(entry, "adoption") for entry in bindings.get("adoptions") or []]
    inbox = _binding_ref(bindings["inbox"], "inbox", bound_session=True)
    return {
        "owner_id": int(bindings["owner_id"]),
        "self_id": int(bindings["self_id"]),
        "self_login": str(bindings["self_login"]),
        "allowed_repos": {str(name): int(repo_id)
                          for name, repo_id in dict(bindings["allowed_repos"]).items()},
        "inbox": inbox,
        "threads": threads,
        "adoptions": adoptions,
        "routes": sorted(routes, key=lambda route: route["board"]),
        "monitors": sorted(monitors, key=lambda monitor: monitor["id"]),
        "model_route": str(bindings["model_route"]),
    }


def render_config(*, holder: str, workspace: str, fence_repo: str, schedules: str,
                  ledger: str) -> str:
    """``controller.toml`` with exactly the five keys the leaf accepts."""
    for name, value in (("holder", holder), ("workspace", workspace),
                        ("fence_repo", fence_repo), ("schedules", schedules),
                        ("ledger", ledger)):
        if not value:
            raise ConvertRefused(f"render needs a {name}")
    lines = [
        "# otto-controller host-local authority — written by "
        "deploy/aws/controller/convert.py render.",
        "# Modes are enforced by otto.controller.config: 0600, never git-tracked,",
        "# and only these five keys exist. Bindings live in /etc/otto/intake.json.",
        f'holder = {json.dumps(holder)}',
        f'workspace = {json.dumps(workspace)}',
        f'fence_repo = {json.dumps(fence_repo)}',
        f'schedules = {json.dumps(schedules)}',
        f'ledger = {json.dumps(ledger)}',
        "",
    ]
    return "\n".join(lines)


def render_command(args: argparse.Namespace) -> int:
    bindings = require_bindings(args.bindings)
    conversion = load_conversion(args.source, python=args.python, owners=repo_owners(bindings))
    registry = read_json(args.registry) if args.registry else None
    intake = build_intake(conversion, bindings, registry)
    out = Path(args.out)
    if out.exists() and not out.is_dir():
        raise ConvertRefused(f"--out {out} is not a directory")
    schedules_path = out / "schedules.json"
    config_path = out / "controller.toml"
    intake_path = out / "intake.json"
    manifest_path = out / "manifest.json"
    document = conversion.document(source=str(args.source))
    config = render_config(holder=args.holder,
                           workspace=args.workspace,
                           fence_repo=args.fence_repo,
                           schedules=str(schedules_path),
                           ledger=str(args.ledger))
    manifest = conversion.manifest()
    manifest["bindings"] = {"path": str(args.bindings), "owner_id": intake["owner_id"],
                            "routes": len(intake["routes"]), "monitors": len(intake["monitors"]),
                            "threads": len(intake["threads"]),
                            "adoptions": len(intake["adoptions"])}
    moved = {
        "schedules": atomic_write(schedules_path,
                                  (canonical_json(document) + "\n").encode("utf-8"), 0o644),
        "intake": atomic_write(intake_path, (canonical_json(intake) + "\n").encode("utf-8"), 0o600),
        "manifest": atomic_write(manifest_path,
                                 (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode(),
                                 0o644),
        "controller.toml": atomic_write(config_path, config.encode("utf-8"), 0o600),
    }
    summary = {"out": str(out), "written": sorted(name for name, wrote in moved.items() if wrote),
               "counts": dict(conversion.counts),
               "intake": {"routes": len(intake["routes"]), "monitors": len(intake["monitors"]),
                          "threads": len(intake["threads"]),
                          "adoptions": len(intake["adoptions"])}}
    print(json.dumps(summary, indent=2, sort_keys=True) if args.json else _render_text(summary))
    return 0


def _render_text(summary: Mapping[str, Any]) -> str:
    counts = summary["counts"]
    lines = [f"out: {summary['out']}",
             f"written: {', '.join(summary['written']) or 'nothing (already current)'}",
             f"rows: {counts['retained']} retained of {counts['rows']} "
             f"({counts['cron']} cron + {counts['interval']} interval), "
             f"{counts['dropped']} dropped",
             f"hosts: {counts['host_count']}",
             f"intake: {summary['intake']['routes']} routes, "
             f"{summary['intake']['monitors']} monitors, "
             f"{summary['intake']['threads']} threads, "
             f"{summary['intake']['adoptions']} adoptions"]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# env: the unit's runtime contract

#: ``OTTO_NOTIFY_DESTINATION`` → the variables that destination cannot run without.
NOTIFY_DESTINATIONS = ("github", "sns", "discord")

#: A value a systemd ``EnvironmentFile`` reads back unchanged and the adapters can
#: take as one token: no whitespace, quote, ``$`` or backslash.
ENV_VALUE = re.compile(r"^[A-Za-z0-9._:/@#,+=-]+$")
BUCKET = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
#: ``tick.RELEASE_PREFIX``: the one immutable prefix a wake downloads Step 0 from.
RELEASE_PREFIX = re.compile(
    r"^s3://(?P<bucket>[a-z0-9][a-z0-9.-]{1,61}[a-z0-9])/workspace/otto-controller/"
    r"releases/[0-9a-f]{40}$")
FLEET_FUNCTION = re.compile(r"^(?:arn:aws[a-z-]*:lambda:[a-z0-9-]+:\d{12}:function:)?"
                            r"[A-Za-z0-9_-]{1,64}$")
SNS_TOPIC = re.compile(r"^arn:aws[a-z-]*:sns:[a-z0-9-]+:\d{12}:[A-Za-z0-9_-]+$")
GITHUB_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+$")


#: Where the host keeps the model-routing table ``OTTO_MODEL_ROUTING`` names. The
#: unit pins the same default; install.sh refuses to install without the file.
DEFAULT_MODEL_ROUTING = "/etc/otto/model-routing.yaml"


def build_env(hosts: Sequence[str], *, fleet_function: str | None, release_prefix: str | None,
              bucket: str | None, fleet_bindings: str | None, notify_destination: str | None,
              notify_github_repo: str | None = None, notify_github_issue: str | None = None,
              notify_sns_topic_arn: str | None = None,
              notify_discord_webhook_file: str | None = None,
              region: str | None = None,
              model_routing: str = DEFAULT_MODEL_ROUTING) -> dict[str, str]:
    """The complete ``controller.env`` mapping, or a refusal naming what is missing.

    ``hosts`` are the converted rows' fleet instances: the only hosts the tick
    adapter may start or stop. Every other value is operator input, validated
    against the shape the adapter that reads it accepts, so a typo stops the
    render instead of the first scheduled launch.
    """
    wanted = {
        "--fleet-function": fleet_function, "--release-prefix": release_prefix,
        "--bucket": bucket, "--fleet-bindings": fleet_bindings,
        "--notify-destination": notify_destination,
    }
    if notify_destination == "github":
        wanted.update({"--notify-github-repo": notify_github_repo,
                       "--notify-github-issue": notify_github_issue})
    elif notify_destination == "sns":
        wanted["--notify-sns-topic-arn"] = notify_sns_topic_arn
    elif notify_destination == "discord":
        wanted["--notify-discord-webhook-file"] = notify_discord_webhook_file
    missing = sorted(flag for flag, value in wanted.items() if not value)
    if missing:
        raise ConvertRefused(f"env needs {', '.join(missing)}")
    if not hosts:
        raise ConvertRefused("the conversion names no fleet host to allow")
    if any(not INSTANCE_ID.match(host) for host in hosts):
        raise ConvertRefused("a converted host is not an EC2 instance id")
    if notify_destination not in NOTIFY_DESTINATIONS:
        raise ConvertRefused(f"--notify-destination must be one of {', '.join(NOTIFY_DESTINATIONS)}")
    if not FLEET_FUNCTION.match(fleet_function):
        raise ConvertRefused("--fleet-function is neither a Lambda ARN nor a function name")
    if not BUCKET.match(bucket):
        raise ConvertRefused("--bucket is not an S3 bucket name")
    match = RELEASE_PREFIX.match(release_prefix)
    if match is None:
        raise ConvertRefused("--release-prefix must be "
                             "s3://<bucket>/workspace/otto-controller/releases/<40-hex sha>")
    if match.group("bucket") != bucket:
        raise ConvertRefused("--release-prefix names a different bucket than --bucket")
    if not fleet_bindings.startswith("/"):
        raise ConvertRefused("--fleet-bindings must be an absolute path")
    if not model_routing.startswith("/"):
        raise ConvertRefused("--model-routing must be an absolute path")
    values = {
        "OTTO_CONTROLLER_ALLOWED_HOSTS": ",".join(sorted(hosts)),
        "OTTO_AWS_FLEET_FUNCTION": fleet_function,
        "OMP_RELEASE_PREFIX": release_prefix,
        # observe.py publishes through OTTO_CONTROLLER_BUCKET; OMP_BUCKET is the
        # name the fleet's own setup scripts read. One bucket, both names.
        "OTTO_CONTROLLER_BUCKET": bucket,
        "OMP_BUCKET": bucket,
        "OTTO_FLEET_BINDINGS": fleet_bindings,
        "OTTO_NOTIFY_DESTINATION": notify_destination,
        "OTTO_MODEL_ROUTING": model_routing,
    }
    if region:
        values.update({"OTTO_AWS_REGION": region, "AWS_REGION": region})
    if notify_destination == "github":
        if not GITHUB_REPO.match(notify_github_repo or ""):
            raise ConvertRefused("--notify-github-repo must be owner/name")
        if not str(notify_github_issue).isdigit() or int(str(notify_github_issue)) < 1:
            raise ConvertRefused("--notify-github-issue must be a positive integer")
        values["OTTO_NOTIFY_GITHUB_REPO"] = str(notify_github_repo)
        values["OTTO_NOTIFY_GITHUB_ISSUE"] = str(int(str(notify_github_issue)))
    elif notify_destination == "sns":
        if not SNS_TOPIC.match(notify_sns_topic_arn or ""):
            raise ConvertRefused("--notify-sns-topic-arn is not an SNS topic ARN")
        values["OTTO_NOTIFY_SNS_TOPIC_ARN"] = str(notify_sns_topic_arn)
    else:
        if not str(notify_discord_webhook_file).startswith("/"):
            raise ConvertRefused("--notify-discord-webhook-file must be an absolute path "
                                 "(the webhook itself never lands in this file)")
        values["OTTO_NOTIFY_DISCORD_WEBHOOK_URL_FILE"] = str(notify_discord_webhook_file)
    for name, value in values.items():
        if not ENV_VALUE.match(value):
            raise ConvertRefused(f"{name} carries a character an EnvironmentFile cannot hold")
    return values


def render_env(values: Mapping[str, str]) -> str:
    lines = ["# otto-controller runtime environment — written by "
             "deploy/aws/controller/convert.py env.",
             "# Read by systemd as root; install.sh sets root:<service group> 0640 and "
             "refuses to install without every required variable.",
             *(f"{name}={values[name]}" for name in sorted(values)), ""]
    return "\n".join(lines)


def env_command(args: argparse.Namespace) -> int:
    bindings = require_bindings(args.bindings) if args.bindings else None
    conversion = load_conversion(args.source, python=args.python, owners=repo_owners(bindings))
    values = build_env(
        conversion.counts["hosts"], fleet_function=args.fleet_function,
        release_prefix=args.release_prefix, bucket=args.bucket,
        fleet_bindings=args.fleet_bindings, notify_destination=args.notify_destination,
        notify_github_repo=args.notify_github_repo, notify_github_issue=args.notify_github_issue,
        notify_sns_topic_arn=args.notify_sns_topic_arn,
        notify_discord_webhook_file=args.notify_discord_webhook_file, region=args.region,
        model_routing=args.model_routing)
    path = Path(args.out) / "controller.env"
    if path.exists() and not args.force:
        current = path.read_text(encoding="utf-8")
        if current != render_env(values):
            raise ConvertRefused(f"{path} already exists with different contents; "
                                 "re-run with --force to replace what the operator set")
    wrote = atomic_write(path, render_env(values).encode("utf-8"), 0o640)
    summary = {"env": str(path), "written": wrote, "hosts": conversion.counts["host_count"],
               "variables": sorted(values)}
    print(json.dumps(summary, indent=2, sort_keys=True) if args.json else
          f"env: {path}\nwritten: {wrote}\nhosts allowed: {summary['hosts']}\n"
          f"variables: {', '.join(summary['variables'])}")
    return 0


# --------------------------------------------------------------------------- #
# plan: read-only map and diff


def plan_command(args: argparse.Namespace) -> int:
    bindings = require_bindings(args.bindings) if args.bindings else None
    conversion = load_conversion(args.source, python=args.python, owners=repo_owners(bindings))
    if args.json:
        print(json.dumps(conversion.manifest(), indent=2, sort_keys=True))
        return 0
    counts = conversion.counts
    print(f"source: {args.source}")
    print(f"sha256: {conversion.source_sha256}")
    print(f"rows: {counts['rows']} = {counts['retained']} retained + {counts['dropped']} dropped")
    print(f"retained: {counts['cron']} cron + {counts['interval']} interval, "
          f"{counts['host_count']} hosts")
    for route, total in sorted(counts["routes"].items()):
        print(f"  route {route}: {total}")
    print(f"boards: {', '.join(counts['boards'])}")
    print(f"legacy cursor files: {counts['legacy_state_file_count']}")
    print("")
    for row in conversion.rows:
        print(f"{row.schedule_id} {row.name} [{row.kind} {row.schedule}] → {row.command}")
        print(f"    was: {row.legacy_command}")
        if row.dropped_flags:
            print(f"    dropped: {', '.join(row.dropped_flags)}")
    print("")
    for entry in conversion.dropped:
        print(f"dropped {entry['id']} {entry['name']} ({entry['reason']})")
    return 0


# --------------------------------------------------------------------------- #
# handoff: the frozen cut line


def _intents(directory: Path, *, optional: bool) -> list[dict]:
    """A missing default archive is optional; unreadable evidence never is."""
    try:
        paths = sorted(directory.iterdir())
    except OSError as exc:
        if optional and isinstance(exc, FileNotFoundError):
            return []
        raise ConvertRefused(f"cannot read intent directory {directory}: {exc}") from exc
    records = []
    for path in paths:
        if path.suffix != ".json":
            continue
        document = read_json(path)
        rows = document.get("intents") if isinstance(document, Mapping) else None
        if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
            raise ConvertRefused(f"{path} carries no valid intent list")
        records.extend(rows)
    return records


def _live_intents(records: Sequence[Mapping], schedules: Sequence[ConvertedRow], cut_line: str) -> dict:
    """Bind every live submission to exactly one schedule and one host/slot."""
    index = {}
    jobs = set()
    for record in records:
        _fleet_identity(record, "archived intent")
        job = record["job_id"]
        if job in jobs:
            raise ConvertRefused(f"duplicate archived job {job}")
        jobs.add(job)
        terminal = record.get("terminal")
        if terminal is not None:
            if not isinstance(terminal, Mapping) or terminal.get("status") not in (
                    "Success", "Failed", "Cancelled", "TimedOut", "Undeliverable", "Terminated", "Absent"):
                raise ConvertRefused(f"intent {job} has no verified terminal status")
            continue
        host = record.get("host")
        matches = [row for row in schedules if record.get("schedule") in (row.schedule_id, row.name)]
        if len(matches) != 1 or not host or matches[0].host != host:
            raise ConvertRefused(f"intent {job} matches no frozen in-flight row or converted schedule "
                                 "unambiguously on its host")
        obligation = record.get("obligation")
        if not isinstance(obligation, str) or "@" not in obligation:
            raise ConvertRefused(f"intent {job} has no obligation slot")
        slot = parse_instant(obligation.rsplit("@", 1)[1], f"intent {job} slot")
        if slot > cut_line:
            raise ConvertRefused(f"intent {job} is after the cut line")
        if (host, slot) in index:
            raise ConvertRefused(f"conflicting live submissions on {host} at {slot}")
        index[host, slot] = (matches[0].schedule_id, record)
    return index


def _resolutions(values: Sequence[str]) -> dict:
    result = {}
    for value in values:
        key, _, identity = value.partition("=")
        if key in result:
            raise ConvertRefused(f"duplicate resolution for {key}")
        if identity == "absent":
            result[key] = None
        else:
            job, sep, command = identity.partition(":")
            record = {"job_id": job, "command_id": command if sep else None}
            _fleet_identity(record, f"resolution for {key}")
            result[key] = record
    return result


def _slot_of(row: Mapping[str, Any]) -> str | None:
    inflight = row.get("inflight") or {}
    for candidate in (inflight.get("original_slot_at"), inflight.get("slot"),
                      row.get("original_slot_at")):
        if isinstance(candidate, str) and candidate:
            return parse_instant(candidate, "a frozen slot")
    return None


#: The one non-launch outcome a deferred attempt may carry: the fence's own
#: ``deferred_no_launch`` state. A bare ``deferred`` status is not proof.
DEFERRED_NO_LAUNCH = "deferred_no_launch"
#: Fields that prove a submission was attempted. An owed occurrence carries none.
SUBMISSION_FIELDS = ("job_id", "command_id")
#: Fields that prove a process ran. An owed occurrence carries none, or an
#: explicit ``false``.
LAUNCH_FIELDS = ("launched", "pid")


def _deferred(row: Mapping[str, Any]) -> bool:
    """Is this frozen row an attempt the relay deferred instead of submitting?"""
    return (str(row.get("last_slot_status") or "").lower() == "deferred"
            or str(row.get("last_status") or "").lower() == "deferred")


def _no_launch_evidence(row: Mapping[str, Any], sid: str, intent: str) -> dict:
    """The affirmative, attempt-specific proof that a deferred attempt never ran.

    ``no_launch_evidence`` is the fence's own record
    (:meth:`otto.controller.fence.ScheduleStore.record_outcome`): a non-empty
    mapping naming the non-launch outcome, asserting that nothing woke and
    nothing was adopted, and stating where and when the absence was observed.
    It belongs to one attempt, so its ``intent_id`` must be this row's. A
    missing, empty, unreadable or mismatched record is refused — never read as
    proof, and never silently dropped.
    """
    evidence = row.get("no_launch_evidence")
    if not isinstance(evidence, Mapping) or not evidence:
        raise ConvertRefused(
            f"{sid}: a deferred attempt needs non-empty no_launch_evidence; "
            "a bare deferred status is not proof that nothing ran")
    if str(evidence.get("outcome") or "") != DEFERRED_NO_LAUNCH:
        raise ConvertRefused(f"{sid}: no_launch_evidence must record "
                             f"outcome={DEFERRED_NO_LAUNCH!r}")
    if evidence.get("woke") is not False or evidence.get("adopted") is not False:
        raise ConvertRefused(f"{sid}: no_launch_evidence must assert woke=False and adopted=False")
    if evidence.get("intent_id") != intent:
        raise ConvertRefused(f"{sid}: no_launch_evidence belongs to another attempt")
    source = evidence.get("source")
    if not isinstance(source, str) or not source.strip():
        raise ConvertRefused(f"{sid}: no_launch_evidence must name its source")
    observed = evidence.get("observed_at")
    if not isinstance(observed, str):
        raise ConvertRefused(f"{sid}: no_launch_evidence must record observed_at")
    parse_instant(observed, f"{sid} no_launch_evidence observed_at")
    return dict(evidence)


def _owed_entries(sid: str, row: Mapping[str, Any]) -> list[dict]:
    """The deferred occurrences a converted controller still owes, with their proof.

    A deferred row is an occurrence the relay never launched, so the controller
    owes it — but only when the frozen row proves it: the attempt is named by
    ``intent_id``, the row carries that attempt's ``no_launch_evidence``, and
    the row shows no submission and no launch at all. The slot, the intent and
    the proof are carried onto the ``owed`` entry. A missing slot, a missing or
    mismatched proof, or any submission evidence refuses the whole handoff: a
    deferred occurrence is never silently dropped and never replayed as an
    interrupted submission.
    """
    if not _deferred(row):
        return []
    inflight = row.get("inflight") or {}
    for field in SUBMISSION_FIELDS:
        if row.get(field) or inflight.get(field):
            raise ConvertRefused(
                f"{sid}: a deferred attempt also carries {field}; an interrupted "
                "submission is never owed as an unlaunched occurrence")
    for field in LAUNCH_FIELDS:
        for source in (row, inflight):
            if field in source and source[field] is not False:
                raise ConvertRefused(
                    f"{sid}: a deferred attempt carries ambiguous {field}={source[field]!r}; "
                    "no launch evidence may be present")
    slot = row.get("original_slot_at") if isinstance(row.get("original_slot_at"), str) else None
    slot = slot or (row.get("last_slot_at") if isinstance(row.get("last_slot_at"), str) else None)
    if not slot:
        raise ConvertRefused(f"{sid}: a deferred attempt carries no original or last slot; "
                             "reconcile the occurrence before the handoff")
    intent = row.get("intent_id")
    if not isinstance(intent, str) or not intent.strip():
        raise ConvertRefused(f"{sid}: a deferred attempt needs the intent_id it belongs to")
    return [{"schedule_id": sid, "canonical_utc_slot": parse_instant(slot, "a deferred slot"),
             "intent_id": intent, "no_launch_evidence": _no_launch_evidence(row, sid, intent)}]


def build_handoff(conversion: Conversion, frozen: Sequence[Mapping[str, Any]], *,
                  cut_line: str, intents: Sequence[Mapping[str, Any]] = (),
                  resolutions: Sequence[str] = ()) -> dict:
    """Only pollable imports transfer. Spend explicitly verified absences, never replay them.

    An ``owed`` entry is a deferred occurrence the relay never launched; it
    carries the ``intent_id`` and the ``no_launch_evidence`` that prove the
    non-launch, and an unproven or ambiguous deferral refuses the handoff
    rather than reaching the controller as an unexplained debt.
    """
    by_id = {row.schedule_id: row for row in conversion.rows}
    live = _live_intents(intents, conversion.rows, cut_line)
    resolved = _resolutions(resolutions)
    adopted: list[dict] = []
    owed: list[dict] = []
    held: set[str] = set()
    claimed: set[tuple[str, str]] = set()
    adopted_ids, jobs, commands, intent_ids = set(), set(), set(), set()

    def adopt(sid: str, slot: str, host: str, record: Mapping) -> None:
        _fleet_identity(record, f"{sid}@{slot}")
        job, command = record["job_id"], record.get("command_id")
        intent = record.get("intent_id") or job
        if (sid in adopted_ids or job in jobs or (command and command in commands)
                or not isinstance(intent, str) or not intent.strip() or intent in intent_ids):
            raise ConvertRefused(f"conflicting submission identity for {sid}@{slot}")
        adopted_ids.add(sid)
        jobs.add(job)
        commands.add(command)
        intent_ids.add(intent)
        adopted.append({"schedule_id": sid, "canonical_utc_slot": slot, "target_instance": host,
                        "job_id": job, "command_id": command, "intent_id": intent})
        if not command:
            held.add(host)

    for row in frozen:
        sid = str(row.get("id") or row.get("name") or "")
        inflight = row.get("inflight") or {}
        if not isinstance(inflight, Mapping):
            raise ConvertRefused(f"{sid}: the inflight record is not an object")
        active = inflight.get("state") in ("reserved", "running", "inflight", "dispatched")
        entries = _owed_entries(sid, row)
        if not row.get("enabled", True) and not active:
            if entries:
                raise ConvertRefused(f"{sid}: a disabled row cannot carry a deferred occurrence")
            continue
        converted = by_id.get(sid)
        if converted is None:
            raise ConvertRefused(f"frozen row {sid!r} is not in the converted document")
        if not active:
            owed.extend(entries)
            continue
        host, slot = converted.host, _slot_of(row)
        if not host or not slot or slot > cut_line or (host, slot) in claimed:
            raise ConvertRefused(f"{sid}: missing, future or conflicting in-flight host/slot")
        claimed.add((host, slot))
        key = f"{sid}@{slot}"
        if (host, slot) in live:
            owner, record = live.pop((host, slot))
            if owner != sid:
                raise ConvertRefused(f"{key}: intent belongs to a different schedule")
        elif key in resolved:
            record = resolved.pop(key)
            if record is None:
                if inflight.get("job_id") or inflight.get("command_id"):
                    raise ConvertRefused(f"{key}: absence conflicts with submission evidence")
                continue
        elif inflight.get("job_id"):
            record = inflight
        else:
            raise ConvertRefused(f"{key}: unresolved reservation; verify --resolve-reservation")
        identity = {}
        for field in ("job_id", "command_id", "intent_id"):
            if inflight.get(field) and record.get(field) and inflight[field] != record[field]:
                raise ConvertRefused(f"{key}: conflicting {field}")
            identity[field] = record.get(field) or inflight.get(field)
        adopt(sid, slot, host, identity)
    if resolved:
        raise ConvertRefused(f"unmatched or already resolved reservation: {next(iter(resolved))}")
    for (host, slot), (sid, record) in live.items():
        adopt(sid, slot, host, record)
    occupied = {(job["schedule_id"], job["canonical_utc_slot"]) for job in adopted}
    if any((item["schedule_id"], item["canonical_utc_slot"]) in occupied for item in owed):
        raise ConvertRefused("a live submission also appears as deferred debt")

    deadlines = _cut_candidates(frozen)
    latest = max(deadlines) if deadlines else cut_line
    return {
        "frozen_at": cut_line,
        "adopted": sorted(adopted, key=lambda entry: (entry["canonical_utc_slot"],
                                                      entry["schedule_id"])),
        "held_hosts": sorted(host for host in held if host),
        "owed": sorted(owed, key=lambda entry: (entry["canonical_utc_slot"], entry["schedule_id"])),
        "latest_frozen_slot": latest,
    }


def _cut_candidates(frozen: Sequence[Mapping[str, Any]]) -> list[str]:
    slots: list[str] = []
    for row in frozen:
        for key in ("last_slot_at", "last_run_at", "original_slot_at"):
            value = row.get(key)
            if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
                slots.append(value)
    return slots


def journal_cursors(conversion: Conversion, bindings: Mapping[str, Any] | None, *,
                    registry: Mapping[str, Any] | None = None,
                    daemon_state: Mapping[str, Any] | None = None,
                    board_state_dir: str | os.PathLike[str] | None = None) -> dict[str, int]:
    """The journal's cursor map: ``board:<wake>``, ``inbox:<repo_id>:<issue>``, ``<mon-id>``."""
    cursors: dict[str, int] = {}
    boards = {row.wake for row in conversion.rows if row.route == "board" and row.wake}
    directory = Path(board_state_dir) if board_state_dir else None
    if directory is not None and directory.is_dir():
        for path in sorted(directory.glob("board-wake-*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            wake = str(data.get("wake") or "")
            if not wake:
                continue
            cursor = data.get("last_comment_id")
            if isinstance(cursor, int):
                cursors[f"board:{wake}"] = cursor
    for wake in sorted(boards):
        cursors.setdefault(f"board:{wake}", 0)

    if bindings is not None:
        inbox = bindings["inbox"]
        repo_id = int(inbox["repo_id"])
        cursors[f"inbox:{repo_id}:{int(inbox['issue'])}"] = int(inbox.get("cursor_comment_id") or 0)
        for entry in bindings.get("threads") or []:
            cursors[f"inbox:{int(entry['repo_id'])}:{int(entry['issue'])}"] = int(
                entry.get("cursor_comment_id") or 0)

    threads = (daemon_state or {}).get("threads") or {}
    if bindings is not None and isinstance(threads, Mapping):
        known = {str(entry["repository"]): int(entry["repo_id"])
                 for entry in [bindings["inbox"], *(bindings.get("threads") or [])]
                 if entry.get("repo_id")}
        for value in threads.values():
            if not isinstance(value, Mapping):
                continue
            issue_ref = str(value.get("issue") or "")
            match = BOARD_REF.match(issue_ref)
            if match is None:
                continue
            repository = issue_ref.split("#")[0]
            repo_id = known.get(repository)
            if repo_id is None:
                continue
            cursors[f"inbox:{repo_id}:{int(match.group('issue'))}"] = int(
                value.get("cursor_comment_id") or 0)

    label_to_id = {}
    for entry in ((registry or {}).get("monitors") or []):
        label = str(entry.get("label") or "")
        monitor_id = str(entry.get("id") or entry.get("monitor_id") or "")
        if label and monitor_id:
            label_to_id[label] = monitor_id
    for label, monitor_id in label_to_id.items():
        cursors.setdefault(monitor_id, 0)
    for label, value in ((daemon_state or {}).get("monitors") or {}).items():
        monitor_id = label_to_id.get(str(label))
        if monitor_id is None or not isinstance(value, Mapping):
            continue
        cursors[monitor_id] = int(value.get("cursor_comment_id") or 0)
    return cursors


#: The journal's ``pending`` entry shape (Slice 3's journal API). A scheduled
#: clock is *not* an intake item: it is handed to the controller through
#: ``handoff.json``. Only a comment-backed ask — an owner reply, a board
#: interrupt or a monitor alert — belongs here, so ``comment_id`` is mandatory.
PENDING_KEYS = frozenset({"stream", "kind", "comment_id", "digest", "phase",
                          "job_id", "command_id", "intent_id", "reply_digest"})
PENDING_STATUSES = ("queued", "invoking", "sending")
ASK_KINDS = ("owner", "wake", "urgent", "info")
SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


def read_open_asks(path: str | os.PathLike[str]) -> list[dict]:
    """Every open direct ask in the archived ledger, as comment-backed items.

    The ledger's ``obligation`` view is read **read-only**: an open ``int:<board>:<comment>:<owner>``
    is one ask GitHub still owes an answer to, and ``ask-coordinator:<repo_id>:<issue>:<comment>``
    is one ask routed to a seat. Nothing is invented here — the body digest is
    not on the host, so it must come from the operator's export.
    """
    import sqlite3  # local: only ``handoff`` ever reads an archive

    connection = sqlite3.connect(f"file:{Path(path)}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        cursor = connection.execute(
            "SELECT ob, owner, opened_at, due_at, ref FROM obligation "
            "WHERE closed_at IS NULL AND (ob LIKE 'int:%' OR ob LIKE 'ask-coordinator:%') "
            "ORDER BY ob")
        return [_ask_record(row["ob"], {key: row[key] for key in row.keys()})
                for row in cursor.fetchall()]
    except sqlite3.DatabaseError as exc:
        raise ConvertRefused(f"cannot read the archived ledger {path}: {exc}") from exc
    finally:
        connection.close()


def _ask_record(obligation: str, row: Mapping[str, Any] | None = None) -> dict:
    if obligation.startswith("int:"):
        parts = obligation[len("int:"):].rsplit(":", 2)
        if len(parts) != 3 or not parts[1].isdigit():
            raise ConvertRefused(f"ledger obligation {obligation!r} is not int:<board>:<comment>:<owner>")
        return {"ob": obligation, "board": parts[0], "comment_id": int(parts[1]),
                "owner": parts[2], "opened_at": (row or {}).get("opened_at"),
                "due_at": (row or {}).get("due_at"), "ref": (row or {}).get("ref")}
    parts = obligation[len("ask-coordinator:"):].split(":")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ConvertRefused(f"ledger obligation {obligation!r} is not ask-coordinator:<repo>:<issue>:<comment>")
    return {"ob": obligation, "repo_id": int(parts[0]), "issue": int(parts[1]),
            "comment_id": int(parts[2]), "opened_at": (row or {}).get("opened_at"),
            "due_at": (row or {}).get("due_at"), "ref": (row or {}).get("ref")}


def ask_cursor(ask: Mapping[str, Any], board_wakes: Mapping[str, str],
               owners: Mapping[str, str] | None = None) -> tuple[str, str]:
    """``(cursor key, journal kind)`` for one open ask, or a refusal."""
    if ask.get("board"):
        board = canonical_ref(str(ask["board"]), "an open ask", owners=owners)
        wake = board_wakes.get(board)
        if wake is None:
            raise ConvertRefused(f"open ask on {board} has no converted board route")
        return f"board:{wake}", "wake"
    if ask.get("repo_id") and ask.get("issue"):
        return f"inbox:{int(ask['repo_id'])}:{int(ask['issue'])}", "owner"
    raise ConvertRefused("an open ask names neither a board nor a repo id and issue")


def _normalise_ask(entry: Mapping[str, Any], board_wakes: Mapping[str, str],
                   owners: Mapping[str, str] | None = None) -> dict:
    """One exported ask → the journal's pending shape, refusing anything unkeyable."""
    unknown = sorted(set(entry) - PENDING_KEYS - {"board", "repo_id", "issue", "ob"})
    if unknown:
        raise ConvertRefused("an open ask carries no field the journal reads: "
                             + ", ".join(unknown))
    if entry.get("stream"):
        stream, kind = str(entry["stream"]), str(entry.get("kind") or "wake")
    else:
        stream, kind = ask_cursor(entry, board_wakes, owners)
    comment_id = entry.get("comment_id")
    if not isinstance(comment_id, int) or comment_id <= 0:
        raise ConvertRefused(f"open ask {stream} carries no positive comment id")
    digest = str(entry.get("digest") or "")
    if not SHA256_HEX.match(digest):
        raise ConvertRefused(f"open ask {stream}#{comment_id} carries no sha256 body digest")
    return {
        "stream": stream,
        "kind": kind,
        "comment_id": comment_id,
        "digest": digest,
        "phase": str(entry.get("phase") or "queued"),
        "job_id": str(entry.get("job_id") or ""),
        "command_id": str(entry.get("command_id") or ""),
        "intent_id": str(entry.get("intent_id") or ""),
        "reply_digest": str(entry.get("reply_digest") or ""),
    }


def journal_pending(entries: Sequence[Mapping[str, Any]], *, cursors: Mapping[str, int],
                    board_wakes: Mapping[str, str],
                    owners: Mapping[str, str] | None = None) -> list[dict]:
    """The comment-backed open asks, validated into the journal's ``pending`` shape.

    Anything that is not provably one ask on one cursor is refused: a pending
    item the journal cannot key is an ask that would be silently dropped.
    """
    pending: list[dict] = []
    seen: set[tuple[str, int]] = set()
    for entry in entries:
        ask = _normalise_ask(entry, board_wakes, owners)
        if ask["stream"] not in cursors:
            raise ConvertRefused(f"open ask stream {ask['stream']!r} is not a cursor "
                                 f"({', '.join(sorted(cursors))})")
        if ask["kind"] not in ASK_KINDS:
            raise ConvertRefused(f"open ask kind {ask['kind']!r} is not one of "
                                 f"{', '.join(ASK_KINDS)}")
        if ask["phase"] not in PENDING_STATUSES:
            raise ConvertRefused(f"open ask {ask['stream']}#{ask['comment_id']} has phase "
                                 f"{ask['phase']!r}")
        key = (ask["stream"], ask["comment_id"])
        if key in seen:
            raise ConvertRefused(f"open ask {key[0]}#{key[1]} is listed twice")
        seen.add(key)
        pending.append(ask)
    return sorted(pending, key=lambda item: (item["stream"], item["comment_id"]))


def cross_check_asks(pending: Sequence[Mapping[str, Any]],
                     ledger_asks: Sequence[Mapping[str, Any]],
                     board_wakes: Mapping[str, str],
                     owners: Mapping[str, str] | None = None) -> None:
    """The export must name exactly the asks the archived ledger still holds open.

    The export carries the body digests the frozen host never stored; the ledger
    says which asks are still open. A disagreement either way is fatal, so
    neither a lost ask nor a phantom one can reach the new journal.
    """
    want = {ask_cursor(ask, board_wakes, owners)[0] + f"#{int(ask['comment_id'])}"
            for ask in ledger_asks}
    have = {str(ask["stream"]) + f"#{int(ask['comment_id'])}" for ask in pending}
    missing = sorted(want - have)
    extra = sorted(have - want)
    if missing or extra:
        raise ConvertRefused("the open-ask export does not match the archived ledger: "
                             f"missing {missing}, unexpected {extra}")


def handoff_command(args: argparse.Namespace) -> int:
    source = Path(args.source)
    bindings = read_json(args.bindings) if args.bindings else None
    owners = repo_owners(bindings)
    conversion = load_conversion(source, python=args.python, owners=owners)
    frozen_rows = schedule_rows(json.loads(source.read_text(encoding="utf-8")), str(source))
    intents = _intents(Path(args.intents_dir) if args.intents_dir else source.parent / "intents",
                       optional=args.intents_dir is None)
    cut_line = parse_instant(args.cut_line, "--cut-line") if args.cut_line else iso_now()
    handoff = build_handoff(conversion, frozen_rows, cut_line=cut_line, intents=intents,
                            resolutions=args.resolve_reservation)
    registry = read_json(args.registry) if args.registry else None
    if registry is not None:
        if bindings is None:
            raise ConvertRefused("a registry handoff requires --bindings")
        build_intake(conversion, bindings, registry)
    daemon_state = read_json(args.daemon_state) if args.daemon_state else None
    cursors = journal_cursors(conversion, bindings, registry=registry, daemon_state=daemon_state,
                              board_state_dir=args.board_state_dir)
    board_wakes = {row.board: row.wake for row in conversion.rows
                   if row.route == "board" and row.board and row.wake}
    exported = read_json(args.open_asks) if args.open_asks else []
    if not isinstance(exported, list):
        raise ConvertRefused("--open-asks must carry a list of comment-backed asks")
    pending = journal_pending(exported, cursors=cursors, board_wakes=board_wakes, owners=owners)
    if args.ledger:
        cross_check_asks(pending, read_open_asks(args.ledger), board_wakes, owners)

    # ``handoff.json`` is exactly the record the controller seeds its control ref
    # from: the adopted jobs, the hosts held until terminal proof, and the slots
    # still owed. Anything else belongs in the manifest or the journal seed.
    record = {
        "frozen_at": handoff["frozen_at"],
        "adopted": handoff["adopted"],
        "held_hosts": handoff["held_hosts"],
        "owed": handoff["owed"],
    }
    seed = {"cursors": cursors, "pending": pending}
    state_dir = Path(args.state_dir)
    handoff_path = Path(args.handoff_path) if args.handoff_path else state_dir / "handoff.json"
    summary = {
        "handoff": str(handoff_path),
        "frozen_at": handoff["frozen_at"],
        "latest_frozen_slot": handoff["latest_frozen_slot"],
        "adopted": len(record["adopted"]),
        "held_hosts": record["held_hosts"],
        "owed": len(record["owed"]),
        "cursor_keys": sorted(cursors),
        "pending": len(pending),
        "source_sha256": conversion.source_sha256,
        "dry_run": bool(args.dry_run),
    }
    if not args.dry_run:
        if handoff_path.exists():
            existing = json.loads(handoff_path.read_text(encoding="utf-8"))
            if existing != record and not args.force:
                raise ConvertRefused(
                    f"{handoff_path} already records a different cut line; "
                    "re-run with --force only after reconciling the old record")
        summary["written"] = atomic_write(
            handoff_path, (json.dumps(record, indent=1, sort_keys=True) + "\n").encode("utf-8"),
            0o600)
        if args.seed:
            atomic_write(Path(args.seed),
                         (json.dumps(seed, indent=1, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        if args.journal_remote:
            _seed_journal(args.journal_remote, seed)
    print(json.dumps(summary, indent=2, sort_keys=True) if args.json else _handoff_text(summary))
    return 0


def _seed_journal(remote: str, seed: Mapping[str, Any]) -> None:
    """Hand the frozen cursors and pending asks to the journal (Slice 3's API)."""
    from deploy.aws.controller.journal import Journal  # local import: the adapter's own API

    Journal(remote).initialize(dict(seed["cursors"]), pending=list(seed["pending"]))


def _handoff_text(summary: Mapping[str, Any]) -> str:
    return "\n".join([
        f"handoff: {summary['handoff']}",
        f"frozen_at: {summary['frozen_at']} (latest slot {summary['latest_frozen_slot']})",
        f"adopted: {summary['adopted']}, owed: {summary['owed']}, pending asks: {summary['pending']}",
        f"held hosts: {', '.join(summary['held_hosts']) or 'none'}",
        f"cursor keys: {len(summary['cursor_keys'])}",
        f"dry run: {summary['dry_run']}",
    ])


# --------------------------------------------------------------------------- #
# command line


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Deterministic personal-relay → Otto cutover converter: plan, render, env, "
                    "handoff.")
    subparsers = parser.add_subparsers(dest="verb", required=True)

    def common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--source", required=True,
                         help="the frozen personal-relay schedules.json")
        sub.add_argument("--python", default=DEFAULT_PYTHON,
                         help="interpreter a rendered schedule command names "
                              f"(default {DEFAULT_PYTHON})")
        sub.add_argument("--json", action="store_true", help="machine-readable output")

    plan = subparsers.add_parser("plan", help="read-only map and diff; writes nothing")
    common(plan)
    plan.add_argument("--bindings", help="private bindings, for the owners map "
                                         "(a short repo reference needs it)")
    plan.set_defaults(handler=plan_command)

    render = subparsers.add_parser("render", help="write the validated controller projection")
    common(render)
    render.add_argument("--bindings", required=True,
                        help="private identity/route/monitor bindings (never committed)")
    render.add_argument("--registry", help="the archived registry.json (monitor baselines)")
    render.add_argument("--out", default="/etc/otto", help="projection directory")
    render.add_argument("--holder", required=True, help="this controller's identity")
    render.add_argument("--workspace", required=True, help="dispatch-enabled workspace root")
    render.add_argument("--fence-repo", required=True, help="the writable Git CAS remote")
    render.add_argument("--ledger", default="/var/lib/otto-controller/ledger.jsonl")
    render.set_defaults(handler=render_command)

    env = subparsers.add_parser("env", help="write the unit's validated controller.env")
    common(env)
    env.add_argument("--bindings", help="private bindings, for the owners map")
    env.add_argument("--out", default="/etc/otto", help="directory that receives controller.env")
    env.add_argument("--fleet-function", help="fleet Lambda ARN or name (OTTO_AWS_FLEET_FUNCTION)")
    env.add_argument("--release-prefix",
                     help="s3://<bucket>/workspace/otto-controller/releases/<sha> (OMP_RELEASE_PREFIX)")
    env.add_argument("--bucket", help="the artifact bucket (OTTO_CONTROLLER_BUCKET, OMP_BUCKET)")
    env.add_argument("--fleet-bindings", help="absolute path of the fleet bindings file")
    env.add_argument("--notify-destination", choices=NOTIFY_DESTINATIONS,
                     help="the one alert destination")
    env.add_argument("--notify-github-repo", help="owner/name of the incident issue's repository")
    env.add_argument("--notify-github-issue", help="the incident issue number")
    env.add_argument("--notify-sns-topic-arn", help="the alert topic")
    env.add_argument("--notify-discord-webhook-file",
                     help="file holding the Discord webhook URL (never inlined)")
    env.add_argument("--region", help="AWS region (OTTO_AWS_REGION, AWS_REGION)")
    env.add_argument("--model-routing", default=DEFAULT_MODEL_ROUTING,
                     help="absolute path of the host's model-routing.yaml (OTTO_MODEL_ROUTING)")
    env.add_argument("--force", action="store_true",
                     help="replace a controller.env whose contents differ")
    env.set_defaults(handler=env_command)

    handoff = subparsers.add_parser("handoff", help="freeze open items at the cut line")
    common(handoff)
    handoff.add_argument("--state-dir", default=os.environ.get("OTTO_CONTROLLER_STATE_DIR",
                                                              "/var/lib/otto-controller"))
    handoff.add_argument("--handoff-path", default=os.environ.get("OTTO_CONTROLLER_HANDOFF"))
    handoff.add_argument("--cut-line", help="the freeze instant T (defaults to now)")
    handoff.add_argument("--bindings", help="private bindings (identity cursors, repo ids)")
    handoff.add_argument("--registry", help="the archived registry.json")
    handoff.add_argument("--daemon-state", help="the archived daemon_state.json")
    handoff.add_argument("--board-state-dir", help="the archived board-wake cursor directory")
    handoff.add_argument("--intents-dir", help="the archived intents/ directory")
    handoff.add_argument("--resolve-reservation", action="append", default=[], metavar="SCHEDULE_ID@UTC=JOB_ID",
                         help="verified JOB_ID[:COMMAND_ID] or 'absent' after independently proving "
                              "non-submission for this exact frozen reservation (repeatable)")
    handoff.add_argument("--open-asks",
                         help="comment-backed open asks (with body digests) exported from the archive")
    handoff.add_argument("--ledger",
                         help="the archived ledger.sqlite3, cross-checked against --open-asks")
    handoff.add_argument("--seed", help="write the journal cursor/pending seed here")
    handoff.add_argument("--journal-remote", help="seed this Git journal through Slice 3's API")
    handoff.add_argument("--force", action="store_true",
                         help="replace a handoff record that already exists")
    handoff.add_argument("--dry-run", action="store_true", help="print the record, write nothing")
    handoff.set_defaults(handler=handoff_command)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except ConvertRefused as exc:
        print(f"convert refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
