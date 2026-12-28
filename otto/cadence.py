"""``otto.cadence`` — the one pure resolver over a lane brief's ``otto-schedule``.

A **dependency-free leaf** (standard library only, Python 3.11+). Nothing here
imports :mod:`otto.runtime` or :mod:`otto.cli`, so the relay sunset may consume
the cadence export while the runtime consolidation is still in flight: the
projection is a pure function of the brief bytes.

The module is a *lift* of the pure resolver in ``otto/runtime/schedules.py`` —
the fenced-block grammar, the canonical-state rule, the strict key set and the
HB-3 due-slot row are the same code, so an existing brief derives the **same**
row here as it does there. It adds exactly two things:

* the two **cadence keys** ``pulse`` and ``deep``, which the runtime's
  ``OPTIONAL_FIELDS`` (:data:`otto.runtime.schedules.OPTIONAL_FIELDS`) rejects as
  unknown keys — so a brief that declares a cadence is *not* silently emptied
  out of the table, and
* the caller's **workspace defaults** for those cadences (``default_pulse`` /
  ``default_deep``), resolved exactly the way ``default_check_in`` already is.

A lane declares its recurring wake in exactly one fenced block whose info string
is ``otto-schedule``::

    ```otto-schedule
    role = "orchestrator"
    run = "otto-organisations-2026-12"
    binding_id = "lane:live-improvement-loop/orchestrator"
    generation = 1
    session = "live-improvement-loop-orchestrator"   # a mailbox label, never one machine
    timezone = "Europe/London"
    due_minutes = [0, 30]             # the hourly wake, or a cadence below
    scope = "lane:live-improvement-loop"
    resource_policy = "offline-only"
    check_in = "3h"                   # optional; else the caller's declared default
    pulse = "30m"                     # optional cadence: the lane's pulse/heartbeat
    deep = "3h"                       # optional cadence: the lane's deep-work block
    ```

Cadence semantics
-----------------

``pulse`` and ``deep`` name the lane's two recurring cadences on the one delivery
rail. Each is a **duration** — ``<count><unit>`` with unit ``s``, ``m``, ``h`` or
``d`` (the same spelling :data:`otto.config._DURATION` already accepts) — or the
exact opt-out word ``none``. A cadence is resolved in one order and only one::

    declared in the block   →   the caller's workspace default   →   undeclared

and an **unreadable declaration is never a silent fall-through to the default**
(nor to a fallback row): it raises :class:`CadenceError`. The same holds, one
level up, for an unreadable workspace default.

A cadence that is an exact whole number of minutes dividing an hour (1, 2, 3, 4,
5, 6, 10, 12, 15, 20, 30 or 60) has an **hourly due-minute projection** —
:func:`cadence_due_minutes` — the runtime's own ``recurrence="hourly"`` +
``due_minutes`` model. ``pulse = "30m"`` projects to ``(0, 30)``; ``deep = "3h"``
has no such projection and is carried as a declared cadence only.

The block may therefore declare its wake either explicitly (``due_minutes``, the
existing form) or through a cadence key: when ``due_minutes`` is absent, exactly
one declared cadence must project onto the hourly model, and its due minutes
become the row's own — so a ``pulse``/``deep`` block resolves to the identical
due-slot shape the runtime resolver emits. Two projected cadences is ambiguous
and refused. A cadence carried *beside* an explicit ``due_minutes`` is the
lane's own cadence and is never required to agree with the host wake grid: the
two are different facts (a host may wake hourly while the lane moves on a
fifteen-minute pulse), so nothing is silently re-derived from one to the other.

Fail-closed, and the one deliberate difference from the runtime resolver
-----------------------------------------------------------------------

Every invariant the runtime resolver holds is kept: a lane is scheduled iff its
canonical state is exactly ``running``; ``schedule = "none"`` is honoured
verbatim; an unknown key, an unparseable or ambiguous fence, a missing or
malformed field, a canonical/block state disagreement or a duplicate
``(binding_id, generation)`` makes the whole projection fail.

The one deliberate difference is *how* it fails: the runtime resolver swallows
every refusal into an **empty table**, so an operator sees a lane silently
vanish. This leaf **raises** a typed :class:`CadenceError` instead — the same
fail-closed refusal, made observable. :func:`empty_table` is exported for a
caller that wants the old silent shape, and :func:`derive_slots_lenient` wraps
the strict resolver with it, so ``P4-5b``'s re-home onto this leaf keeps the
runtime's exact behaviour available.

The module authors no schedule, installs nothing, reads no host, reads no durable
store and calls no model. Rebuild is total: the projection is derived from the
brief bytes alone, so deleting any store loses no cadence. The only filesystem
read is :func:`read_briefs` / :func:`derive_from_paths`, which read the brief
text itself (a Git-checked-out file), never a schedule database.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

SCHEMA_VERSION = "cadence/1"

#: The brief declares its wake in exactly one fenced block with this info string.
BLOCK_INFO = "otto-schedule"

#: The one state whose lane is scheduled; anything else schedules nothing.
RUNNING = "running"

#: The one declared opt-out word, honoured verbatim whatever ``state`` says.
OPT_OUT = "none"

#: HB-3's row fields that the projection requires the brief to declare.
REQUIRED_FIELDS = ("role", "run", "binding_id", "generation", "session",
                   "timezone", "scope", "resource_policy")

#: The two cadence keys this leaf adds. ``pulse`` is the lane's reporting
#: cadence, ``deep`` its deep-work cadence; either may declare the wake cadence
#: when ``due_minutes`` is absent.
CADENCE_FIELDS = ("pulse", "deep")

#: A cadence's declared opt-out word — "this lane keeps no cadence of this kind".
#: Distinct from the block's own ``schedule = "none"`` opt-out, which stands the
#: whole lane down.
CADENCE_OPT_OUT = "none"

#: The complete ``otto-schedule`` key set — the runtime's required plus optional
#: fields (``state``, ``check_in``, ``schedule``, ``host`` and the route keys) and
#: this leaf's cadence keys. ``due_minutes`` moves from required to optional here
#: because a cadence key may declare the same fact; a block declaring neither is
#: still refused. Any other key is a schema error, never a forward-compatible extra.
OPTIONAL_FIELDS = ("state", "check_in", "schedule", "host", "board", "trusted",
                   "wake", "wake_owner", "reports_to", "repo_id", "due_minutes",
                   "pulse", "deep")
ALLOWED_FIELDS = frozenset(REQUIRED_FIELDS) | frozenset(OPTIONAL_FIELDS)

#: The whole-minute periods that divide an hour, so they are exactly expressible
#: in the runtime's ``recurrence="hourly"`` + ``due_minutes`` model.
_HOURLY_PERIODS = (1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60)

#: ``<count><unit>`` — a positive integer count and one duration unit. No float,
#: no sign, no whitespace: the spelling :data:`otto.config._DURATION` accepts.
_CADENCE = re.compile(r"^(?P<count>[1-9][0-9]*)(?P<unit>[smhd])$")
_UNIT_MINUTES = {"s": 1, "m": 1, "h": 60, "d": 1440}
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

_OPEN = re.compile(r"^[ \t]*```" + re.escape(BLOCK_INFO) + r"[ \t]*$")
_CLOSE = re.compile(r"^[ \t]*```[ \t]*$")

#: The brief's canonical Markdown state, in either bolded or plain header form.
_STATE_HEADER = re.compile(r"^[ \t]*(?:\*\*State:\*\*|State:)[ \t]*(\S.*?)[ \t]*$",
                           re.MULTILINE)

_MISSING = object()


class CadenceError(ValueError):
    """An ``otto-schedule`` cadence declaration could not be read into one row.

    A :class:`ValueError` so a caller that already fails closed on the runtime
    resolver's refusals keeps catching them, and typed so a caller may refuse
    the projection on its own terms. Raised — never swallowed into a guessed or
    fallback row.
    """


# --------------------------------------------------------------------------- #
# Cadence values: parse, project, render.
# --------------------------------------------------------------------------- #


def parse_cadence(expression: object) -> int:
    """One cadence duration as a whole number of minutes, or raise.

    ``"30m"`` → ``30``; ``"3h"`` → ``180``; ``"2d"`` → ``2880``. A value that is
    not an exact ``<count><unit>`` duration, or that is not a whole number of
    minutes (``"90s"``), is refused rather than rounded or guessed.
    """
    if not isinstance(expression, str):
        raise CadenceError("a cadence must be a duration such as '30m' or '3h'")
    match = _CADENCE.match(expression)
    if match is None:
        raise CadenceError(f"{expression!r} is not a duration such as '30m' or '3h'")
    seconds = int(match.group("count")) * _UNIT_SECONDS[match.group("unit")]
    if seconds % 60:
        raise CadenceError(f"{expression!r} is not a whole number of minutes")
    return seconds // 60


def render_cadence(minutes: int) -> str:
    """Canonical duration spelling of a whole-minute cadence (inverse of parse)."""
    if type(minutes) is not int or minutes < 1:
        raise CadenceError("a cadence is a positive whole number of minutes")
    for unit, per in (("d", 1440), ("h", 60)):
        if minutes % per == 0:
            return f"{minutes // per}{unit}"
    return f"{minutes}m"


def cadence_seconds(expression: object) -> int:
    """The cadence's period in seconds."""
    return parse_cadence(expression) * 60


def cadence_due_minutes(minutes: int) -> tuple[int, ...]:
    """The cadence's due minutes within the hour, or ``()`` when it has none.

    The runtime model is ``recurrence="hourly"`` + ``due_minutes`` in 0..59, so
    only a period that divides 60 minutes — see :data:`_HOURLY_PERIODS` — has a
    projection: ``30`` → ``(0, 30)``, ``60`` → ``(0,)``. A 45-minute or a
    three-hour period has no hourly projection and yields ``()``; it is carried
    as a declared cadence and never silently rounded onto the hourly grid.
    """
    if type(minutes) is not int or minutes < 1:
        raise CadenceError("a cadence is a positive whole number of minutes")
    if minutes not in _HOURLY_PERIODS:
        return ()
    return tuple(range(0, 60, minutes))


def _resolve_cadence(name: str, data: Mapping[str, Any], default: object) -> int | None:
    """One cadence resolved from its declaration, else the workspace default.

    ``None`` when neither declares one, or when a declaration opts out with the
    exact word ``none``. A declared value is an **override**: an unreadable one
    is refused here and never silently replaced by ``default``.
    """
    declared = data[name] if name in data else _MISSING
    if declared is not _MISSING:
        return None if declared == CADENCE_OPT_OUT else _cadence_value(name, declared)
    if default is None:
        return None
    return _cadence_value(name, default)


def _cadence_value(name: str, value: object) -> int:
    try:
        return parse_cadence(value)
    except CadenceError as exc:
        raise CadenceError(f"{name}: {exc}") from exc


# --------------------------------------------------------------------------- #
# The fenced-block grammar (lifted verbatim from the runtime resolver).
# --------------------------------------------------------------------------- #


def _blocks(text: str) -> list[str]:
    """Every closed ``otto-schedule`` block body, or raise on an unclosed fence."""
    lines = (text or "").splitlines()
    bodies: list[str] = []
    index = 0
    while index < len(lines):
        if _OPEN.match(lines[index]):
            close = index + 1
            while close < len(lines) and not _CLOSE.match(lines[close]):
                close += 1
            if close >= len(lines):
                raise CadenceError("an otto-schedule fence is never closed")
            bodies.append("\n".join(lines[index + 1:close]))
            index = close + 1
        else:
            index += 1
    return bodies


def _block(text: str) -> str | None:
    """The single ``otto-schedule`` block, or ``None`` when the brief declares none.

    More than one block is an ambiguous declaration, not a first-wins guess.
    """
    blocks = _blocks(text)
    if not blocks:
        return None
    if len(blocks) != 1:
        raise CadenceError("a brief declares at most one otto-schedule block")
    return blocks[0]


def _state_header(text: str) -> str | None:
    """The leading bare token of the brief's canonical ``**State:**`` / ``State:`` line."""
    match = _STATE_HEADER.search(text or "")
    return match.group(1).split(None, 1)[0] if match else None


def _running(text: str, data: Mapping[str, Any]) -> bool:
    """Whether the brief's canonical state is exactly running; raise when malformed."""
    header = _state_header(text)
    declared = data.get("state", _MISSING)
    if header is not None:
        if declared is not _MISSING and (not isinstance(declared, str) or declared != header):
            raise CadenceError(
                "the fenced state contradicts the canonical State header's leading token")
        return header == RUNNING
    if declared is _MISSING:
        raise CadenceError("a brief without a canonical State header must declare state")
    if not isinstance(declared, str) or not declared or declared != declared.strip():
        raise CadenceError("state must be an exact nonempty string")
    return declared == RUNNING


def _minutes(value: object) -> list[int]:
    if (not isinstance(value, list) or not value
            or any(type(n) is not int or not 0 <= n < 60 for n in value)
            or len(set(value)) != len(value)):
        raise CadenceError("due_minutes must be distinct integers in 0..59")
    return sorted(value)


def _text(data: Mapping[str, Any], name: str) -> str:
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise CadenceError(f"{name} must be a nonempty exact string")
    return value


@dataclass(frozen=True)
class Declaration:
    """One brief's parsed, schema-checked ``otto-schedule`` declaration.

    ``data`` is the TOML table exactly as declared; ``cadence`` maps each
    resolved cadence key (``pulse`` / ``deep``) to its period in minutes.
    """

    data: Mapping[str, Any]
    cadence: Mapping[str, int]


def _declaration(text: str, *, default_pulse: object, default_deep: object) -> Declaration | None:
    """The parsed, schema-checked declaration of one brief, cadences resolved.

    ``None`` when the brief declares no block, opts out with ``schedule = "none"``
    or is not running; a :class:`Declaration` for a running one;
    :class:`CadenceError` for an unreadable or ambiguous one (an unclosed or
    duplicated fence, unparseable TOML, an unknown key, a non-opt-out
    ``schedule`` value, a missing/malformed/contradicting state, or an unreadable
    cadence declaration or workspace default).
    """
    block = _block(text)
    if block is None:
        return None
    try:
        data = tomllib.loads(block)
    except Exception as exc:  # noqa: BLE001 — an unreadable declaration is not a guess
        raise CadenceError("unparseable otto-schedule declaration") from exc
    if not isinstance(data, dict):
        raise CadenceError("an otto-schedule block must be a TOML table")
    unknown = set(data) - ALLOWED_FIELDS
    if unknown:
        raise CadenceError(f"unknown otto-schedule key(s): {sorted(unknown)}")
    if "schedule" in data and data["schedule"] != OPT_OUT:
        raise CadenceError("schedule is only ever the opt-out word 'none'")
    if data.get("schedule") == OPT_OUT or not _running(text, data):
        # A deactivating state schedules nothing, so its cadence is moot.
        return None
    cadence = {name: _resolve_cadence(name, data, default)
               for name, default in (("pulse", default_pulse), ("deep", default_deep))}
    cadence = {name: minutes for name, minutes in cadence.items() if minutes is not None}
    return Declaration(data=data, cadence=cadence)


def _due_minutes(data: Mapping[str, Any], cadence: Mapping[str, int]) -> list[int]:
    """The row's hourly wake, from ``due_minutes`` or from the declared cadences.

    An explicit ``due_minutes`` is authoritative and is used verbatim; a cadence
    carried beside it is the lane's own cadence and never re-derives the wake.
    With no explicit ``due_minutes``, exactly one declared cadence must project
    onto the hourly model and its due minutes become the row's own; two
    projected cadences is ambiguous and refused — never a silent first-wins pick.
    """
    declared = data.get("due_minutes", _MISSING)
    if declared is not _MISSING:
        return _minutes(declared)
    projected = {name: cadence_due_minutes(minutes)
                 for name, minutes in cadence.items() if cadence_due_minutes(minutes)}
    if len(projected) == 1:
        return list(next(iter(projected.values())))
    if not projected:
        raise CadenceError(
            "due_minutes is required unless a cadence key declares an hourly wake")
    raise CadenceError(
        f"ambiguous wake cadence: {sorted(projected)} both project onto the hourly model")


def _row(source: str, declaration: Declaration, default_check_in: str) -> dict:
    """One HB-3 slot row from one parsed declaration, or raise (never guess)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    data = declaration.data
    timezone = _text(data, "timezone")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise CadenceError(f"unknown declared timezone {timezone!r}") from exc
    generation = data.get("generation")
    if type(generation) is not int or generation < 1:
        raise CadenceError("generation must be an integer >= 1")
    check_in = data.get("check_in", default_check_in)
    if (not isinstance(check_in, str) or not check_in or check_in != check_in.strip()
            or len(check_in.splitlines()) != 1):
        raise CadenceError("check_in must be one exact nonempty declared line")
    host = data.get("host")
    if host is not None and (not isinstance(host, str) or not host or host != host.strip()):
        raise CadenceError("host must be one exact nonempty declared label")
    row = {
        "source": source,
        **{name: _text(data, name) for name in
           ("role", "run", "binding_id", "session", "scope", "resource_policy")},
        "generation": generation,
        "timezone": timezone,
        "recurrence": "hourly",
        "due_minutes": _due_minutes(data, declaration.cadence),
        "check_in": check_in,
    }
    if host is not None:
        row["host"] = host
    repo_id = data.get("repo_id")
    if repo_id is not None:
        if type(repo_id) is not int or repo_id < 1:
            raise CadenceError("repo_id must be a positive integer")
        row["repo_id"] = repo_id
    for name in CADENCE_FIELDS:
        minutes = declaration.cadence.get(name)
        if minutes is not None:
            row[name] = render_cadence(minutes)
    return row


# --------------------------------------------------------------------------- #
# The resolver: one brief, then the whole table.
# --------------------------------------------------------------------------- #


def empty_table() -> dict:
    """An empty, well-formed projection — the runtime resolver's silent shape."""
    return {"version": 1, "slots": []}


def overlap_conflicts(rows: Iterable[dict]) -> list[dict]:
    """Named same-host overlapping slot pairs (the runtime resolver's static refusal).

    Two declared slots overlap when they name the same host and share at least
    one due minute: one host cannot serve two roles in the same minute. A row
    that declares no ``host`` is host-independent and never conflicts.
    """
    by_host: dict[str, list[dict]] = {}
    for row in rows:
        host = row.get("host")
        if isinstance(host, str) and host:
            by_host.setdefault(host, []).append(row)
    conflicts: list[dict] = []
    for host, group in sorted(by_host.items()):
        ordered = sorted(group, key=lambda r: (str(r.get("role")), str(r.get("run"))))
        for index, first in enumerate(ordered):
            for second in ordered[index + 1:]:
                shared = sorted(set(first["due_minutes"]) & set(second["due_minutes"]))
                if shared:
                    conflicts.append({
                        "host": host,
                        "first": {"role": first.get("role"), "run": first.get("run"),
                                  "source": first.get("source")},
                        "second": {"role": second.get("role"), "run": second.get("run"),
                                   "source": second.get("source")},
                        "minutes": shared,
                    })
    return conflicts


def refuse_overlapping_slots(rows: Iterable[dict]) -> None:
    """Raise, naming both slots, when two same-host slots share a minute."""
    conflicts = overlap_conflicts(rows)
    if conflicts:
        first = conflicts[0]
        raise CadenceError(
            f"overlapping same-host schedule on {first['host']!r}: "
            f"{first['first']['role']!r} ({first['first']['source']}) and "
            f"{first['second']['role']!r} ({first['second']['source']}) "
            f"share minute(s) {first['minutes']}")


def resolve_cadence(text: str | None, *, default_check_in: str,
                    default_pulse: object = None, default_deep: object = None) -> dict | None:
    """One brief's resolved due-slot row, or ``None`` when it declares no wake.

    Pure: the result is a function of ``text`` and the caller's workspace
    defaults alone, so a rebuild from Git needs no durable store. Raises
    :class:`CadenceError` for an unreadable or ambiguous declaration — never an
    empty row and never a fallback one.
    """
    declaration = _declaration(text or "", default_pulse=default_pulse,
                               default_deep=default_deep)
    if declaration is None:
        return None
    return _row("(brief)", declaration, default_check_in)


def derive_slots(briefs: Iterable[tuple[str, str | None]], *, default_check_in: str,
                 default_pulse: object = None, default_deep: object = None) -> dict:
    """Derive the HB-3 slot table from ``(source, text)`` lane-brief pairs.

    ``default_check_in`` / ``default_pulse`` / ``default_deep`` are the
    workspace's declared ``[orchestration]`` defaults; a value is used only for a
    running lane that declares none of its own. The result is
    ``{"version": 1, "slots": [...]}`` — the runtime resolver's own due-slot
    shape — deterministically ordered by
    ``(run, role, binding_id, generation, session)``.

    Strict by design: any unreadable or ambiguous brief raises
    :class:`CadenceError` rather than silently emptying the table. Use
    :func:`derive_slots_lenient` for the runtime's silent shape.
    """
    rows: list[dict] = []
    seen: set[tuple[object, object]] = set()
    for source, text in briefs:
        declaration = _declaration(text or "", default_pulse=default_pulse,
                                   default_deep=default_deep)
        if declaration is None:
            continue
        row = _row(str(source), declaration, default_check_in)
        key = (row["binding_id"], row["generation"])
        if key in seen:
            # One binding/generation cannot be resolved by silently taking both.
            raise CadenceError(
                f"duplicate (binding_id, generation) {key!r} in the declared briefs")
        seen.add(key)
        rows.append(row)
    rows.sort(key=lambda row: (row["run"], row["role"], row["binding_id"],
                               row["generation"], row["session"]))
    refuse_overlapping_slots(rows)
    return {"version": 1, "slots": rows}


def derive_slots_lenient(briefs: Iterable[tuple[str, str | None]], *, default_check_in: str,
                         default_pulse: object = None, default_deep: object = None) -> dict:
    """``derive_slots`` with the runtime resolver's silent empty-table refusal."""
    try:
        return derive_slots(briefs, default_check_in=default_check_in,
                            default_pulse=default_pulse, default_deep=default_deep)
    except CadenceError:
        return empty_table()


def read_briefs(paths: Sequence[Path | str]) -> list[tuple[str, str | None]]:
    """Read ``(source, text)`` pairs from brief paths; unreadable text is ``None``."""
    pairs: list[tuple[str, str | None]] = []
    for path in paths:
        try:
            pairs.append((str(path), Path(path).read_text(encoding="utf-8")))
        except OSError:
            pairs.append((str(path), None))
    return pairs


def derive_from_paths(paths: Sequence[Path | str], *, default_check_in: str,
                      default_pulse: object = None, default_deep: object = None) -> dict:
    """``derive_slots`` over brief paths; a brief that cannot be read is unreadable."""
    briefs = read_briefs(paths)
    if any(text is None for _, text in briefs):
        raise CadenceError("a declared brief could not be read")
    return derive_slots(briefs, default_check_in=default_check_in,
                        default_pulse=default_pulse, default_deep=default_deep)
