"""``otto.runtime.role_spec`` — compile one role brief into a deployable host spec.

Core, workspace-neutral and read-only. A role brief already declares its *wake* in
exactly one ``otto-schedule`` fenced block, which :mod:`otto.runtime.schedules`
parses under a strict schema. This module reads that **same** block (it never
re-parses or loosens it) beside a second fenced block whose info string is
``otto-host``::

    ```otto-host
    name = "chairman"
    size = "t3.small"
    minutes = 60
    repos = ["banodoco/otto", "banodoco/astrid-dev"]
    workspace = "home"                      # "home" (default) or "astrid"
    cadence_cron = "50 */3 * * *"           # optional 5-field cron
    route = "banodoco/otto#174"             # optional assignment→board link
    verify_routes = ["banodoco/otto#174"]   # optional; each an owner/repo#N link
    github_app = "otto-chairman-bot"        # optional dedicated bot identity
    ```

The two blocks are combined into one :class:`RoleDeploySpec`, which carries a
deterministic ``canonical_digest`` over the normalized JSON of the schedule
fields, the host fields and the brief's stripped prompt body — so a content change
at an unchanged generation is visible, and :func:`validate_generation_progression`
refuses it.

The one hard policy this module owns is the **bot identity** rule: a ``chairman``
role must run under a dedicated ``github_app`` and may never share the fleet-wide
``banodoco-otto-lead`` or ``astrid-worker`` identities, so one role's writes can
never be attributed to the shared machinery.

Finally :func:`verify_handshake` binds a controller's deploy proof
(:class:`ControllerHandshakeEvidence`) to the challenge the spec issued
(:class:`HandshakeChallenge`): a controller-side ``exit_code == 0``, the exact
instance, the exact author, an unexpired observation and an exact
``(binding_id, generation, spec_digest, nonce)`` match — nothing inferred.

The module authors no schedule, installs nothing, reads no host and calls no
model. Standard library only (Python 3.11+).
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .trusted_receipts import AttributionContext, ReceiptStore, verify_trusted_receipt

from .schedules import _OPEN as _SCHEDULE_OPEN
from .schedules import SCHEMA_VERSION as SCHEDULE_SCHEMA_VERSION

#: The fenced info string that declares a role's host.
HOST_BLOCK_INFO = "otto-host"

#: The complete ``otto-host`` key set. Like ``otto-schedule`` it is a strict
#: schema: an unknown key is unreadable, never a forward-compatible extra.
HOST_REQUIRED_FIELDS = ("name", "size", "minutes", "repos")
HOST_OPTIONAL_FIELDS = ("workspace", "cadence_cron", "route", "verify_routes",
                        "github_app")
HOST_ALLOWED_FIELDS = frozenset(HOST_REQUIRED_FIELDS) | frozenset(HOST_OPTIONAL_FIELDS)

#: The EC2 sizes a role may request. A role names a bounded instance, never an
#: arbitrary type; the fleet's calibration corpus declares the same allowlist.
ALLOWED_SIZES = ("t3.small", "t3.medium", "t3.large", "t3.xlarge", "t3.2xlarge")

#: The workspaces a host may run in. ``home`` is the default.
WORKSPACES = ("home", "astrid")

#: The inclusive run-length window, in minutes. ``60`` covers an hourly run and
#: ``120`` a two-hour sweep; ``10`` is the shortest useful wake.
MIN_MINUTES = 10
MAX_MINUTES = 120

#: ``name`` is a DNS-label-shaped identifier: lowercase alphanumerics and hyphens,
#: starting with an alphanumeric, at most 48 characters.
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")

#: ``owner/repo`` — one repository, the only shape a deploy may name.
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+$")

#: ``owner/repo#N`` — an assignment→board link, the shape ``repos`` never takes.
_ROUTE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+#[1-9][0-9]*$")

#: The shared fleet identities a ``chairman`` may never borrow.
SHARED_BOT_IDENTITIES = frozenset({"banodoco-otto-lead", "astrid-worker", "astrid-worker-c954b8f9"})

#: ``workspace`` lives on :class:`HostSpec` under this name; ``home`` is the default.
DEFAULT_WORKSPACE = "home"

_MISSING = object()


def _open_host() -> re.Pattern[str]:
    return re.compile(r"^[ \t]*```" + re.escape(HOST_BLOCK_INFO) + r"[ \t]*$")


_HOST_OPEN = _open_host()
_HOST_CLOSE = re.compile(r"^[ \t]*```[ \t]*$")


def _host_blocks(text: str) -> list[str]:
    """Every closed ``otto-host`` block body, or raise on an unclosed fence."""
    lines = (text or "").splitlines()
    bodies: list[str] = []
    index = 0
    while index < len(lines):
        if _HOST_OPEN.match(lines[index]):
            close = index + 1
            while close < len(lines) and not _HOST_CLOSE.match(lines[close]):
                close += 1
            if close >= len(lines):
                raise ValueError("an otto-host fence is never closed")
            bodies.append("\n".join(lines[index + 1:close]))
            index = close + 1
        else:
            index += 1
    return bodies


def _host_block(text: str) -> str | None:
    """The single ``otto-host`` block, or ``None``. Two blocks is ambiguous."""
    blocks = _host_blocks(text)
    if not blocks:
        return None
    if len(blocks) != 1:
        raise ValueError("a brief declares at most one otto-host block")
    return blocks[0]


# --------------------------------------------------------------------------- #
# Five-field cron validation (self-contained; no guessed semantics).
# --------------------------------------------------------------------------- #

_CRON_FIELD = re.compile(r"^(\*|\d{1,2})(?:-(\d{1,2}))?(?:/(\d{1,2}))?$")


def _cron_field_values(text: str, low: int, high: int) -> list[int]:
    """Expand one cron field to its explicit values, or raise on a bad field."""
    values: list[int] = []
    for part in text.split(","):
        match = _CRON_FIELD.match(part)
        if match is None:
            raise ValueError(f"cron field {part!r} is not a number, range, step or '*'")
        start_text, stop_text, step_text = match.group(1), match.group(2), match.group(3)
        step = int(step_text) if step_text is not None else 1
        if step < 1:
            raise ValueError(f"cron field step in {part!r} must be positive")
        if start_text == "*":
            start, stop = low, high
        else:
            start = int(start_text)
            stop = int(stop_text) if stop_text is not None else start
        if not (low <= start <= high and low <= stop <= high) or start > stop:
            raise ValueError(f"cron field {part!r} is out of range {low}..{high}")
        values.extend(range(start, stop + 1, step))
    return sorted(set(values))


def parse_cron_minutes(expression: str) -> list[int]:
    """The minute offsets a five-field cron expression fires, or raise.

    Every field is validated; a malformed expression is unreadable, never a
    silently-zeroed run. The returned minutes are the distinct set the minute
    field names.
    """
    if not isinstance(expression, str):
        raise ValueError("cron expression must be a string")
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError(f"cron {expression!r} is not five fields")
    minutes = _cron_field_values(fields[0], 0, 59)
    _cron_field_values(fields[1], 0, 23)
    _cron_field_values(fields[2], 1, 31)
    _cron_field_values(fields[3], 1, 12)
    _cron_field_values(fields[4], 0, 7)
    return minutes


def cadence_hours(expression: str) -> int | None:
    """The whole-hour cadence a fixed-step cron expresses, or ``None``.

    ``50 */3 * * *`` fires once every three hours at minute 50, so it returns
    ``3``. An expression whose day/month/weekday fields vary, or whose hours are
    not a single ``*/N`` step, has no single cadence and returns ``None``.
    """
    fields = expression.split() if isinstance(expression, str) else []
    if len(fields) != 5:
        return None
    _, hours, days, months, weekdays = fields
    if days != "*" or months != "*" or weekdays != "*":
        return None
    match = re.compile(r"^\*/(\d{1,2})$").match(hours)
    if match is None:
        return None
    step = int(match.group(1))
    if step < 1 or 24 % step != 0:
        return None
    parse_cron_minutes(expression)
    return step


# --------------------------------------------------------------------------- #
# Host spec.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class HostSpec:
    """One role's compiled host declaration: where it runs and under what identity."""

    name: str
    size: str
    minutes: int
    repos: tuple[str, ...]
    workspace: str = DEFAULT_WORKSPACE
    cadence_cron: str | None = None
    route: str | None = None
    verify_routes: tuple[str, ...] = ()
    github_app: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or _NAME.match(self.name) is None:
            raise ValueError("name must match [a-z0-9][a-z0-9-]{0,47}")
        if self.size not in ALLOWED_SIZES:
            raise ValueError(f"size must be one of {ALLOWED_SIZES}, got {self.size!r}")
        if type(self.minutes) is not int or not MIN_MINUTES <= self.minutes <= MAX_MINUTES:
            raise ValueError(f"minutes must be an integer in {MIN_MINUTES}..{MAX_MINUTES}")
        if not isinstance(self.repos, tuple) or not self.repos:
            raise ValueError("repos must be a nonempty tuple of owner/repo strings")
        for repo in self.repos:
            if not isinstance(repo, str) or _REPO.match(repo) is None:
                raise ValueError(f"repos entries must be owner/repo, got {repo!r}")
        if self.workspace not in WORKSPACES:
            raise ValueError(f"workspace must be one of {WORKSPACES}, got {self.workspace!r}")
        if self.cadence_cron is not None:
            if not isinstance(self.cadence_cron, str):
                raise ValueError("cadence_cron must be a five-field cron string")
            parse_cron_minutes(self.cadence_cron)
        if self.route is not None and (not isinstance(self.route, str)
                                       or _ROUTE.match(self.route) is None):
            raise ValueError(f"route must be owner/repo#N, got {self.route!r}")
        if not isinstance(self.verify_routes, tuple):
            raise ValueError("verify_routes must be a tuple of owner/repo#N links")
        for link in self.verify_routes:
            if not isinstance(link, str) or _ROUTE.match(link) is None:
                raise ValueError(f"verify_routes entries must be owner/repo#N, got {link!r}")
        if self.github_app is not None and (not isinstance(self.github_app, str)
                                            or not self.github_app.strip()
                                            or self.github_app != self.github_app.strip()):
            raise ValueError("github_app must be one exact nonempty identity name")

    def canonical(self) -> dict:
        """The normalized, deterministic projection digested into a spec."""
        return {
            "name": self.name,
            "size": self.size,
            "minutes": self.minutes,
            "repos": list(self.repos),
            "workspace": self.workspace,
            "cadence_cron": self.cadence_cron,
            "route": self.route,
            "verify_routes": list(self.verify_routes),
            "github_app": self.github_app,
        }


def _string(data: dict, name: str) -> str:
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a nonempty exact string")
    return value


def _string_list(data: dict, name: str, *, required: bool) -> tuple[str, ...]:
    value = data.get(name, _MISSING)
    if value is _MISSING:
        if required:
            raise ValueError(f"{name} is required")
        return ()
    if not isinstance(value, list) or not value:
        raise ValueError(f"{name} must be a nonempty array of strings")
    for item in value:
        if not isinstance(item, str) or not item or item != item.strip():
            raise ValueError(f"{name} entries must be exact nonempty strings")
    return tuple(value)


def parse_host_spec(text: str, *, role: str | None = None) -> HostSpec:
    """The single ``otto-host`` block of one brief as a validated :class:`HostSpec`.

    Raises ``ValueError`` for an unreadable or ambiguous declaration: an unclosed
    or duplicated fence, unparseable TOML, an unknown key, a missing or malformed
    required field, or — when ``role == "chairman"`` — a shared fleet bot identity.
    """
    block = _host_block(text)
    if block is None:
        raise ValueError("a brief declares no otto-host block")
    try:
        data = tomllib.loads(block)
    except Exception as exc:  # noqa: BLE001 — an unreadable declaration is not a guess
        raise ValueError("unparseable otto-host declaration") from exc
    if not isinstance(data, dict):
        raise ValueError("an otto-host block must be a TOML table")
    unknown = set(data) - HOST_ALLOWED_FIELDS
    if unknown:
        raise ValueError(f"unknown otto-host key(s): {sorted(unknown)}")
    for name in HOST_REQUIRED_FIELDS:
        if name not in data:
            raise ValueError(f"otto-host declares no {name!r}")
    minutes = data["minutes"]
    if type(minutes) is not int:
        raise ValueError("minutes must be an integer")
    workspace = data.get("workspace", DEFAULT_WORKSPACE)
    if not isinstance(workspace, str):
        raise ValueError("workspace must be a string")
    cadence = data.get("cadence_cron")
    if cadence is not None and not isinstance(cadence, str):
        raise ValueError("cadence_cron must be a five-field cron string")
    route = data.get("route")
    if route is not None and not isinstance(route, str):
        raise ValueError("route must be owner/repo#N")
    github_app = data.get("github_app")
    if github_app is not None and not isinstance(github_app, str):
        raise ValueError("github_app must be a string")
    if role == "chairman":
        if github_app is None:
            raise ValueError("a chairman host must declare a dedicated github_app identity")
        if github_app.casefold().removesuffix("[bot]") in SHARED_BOT_IDENTITIES:
            raise ValueError(
                f"a chairman host may not share the fleet identity {github_app!r}")
    spec = HostSpec(
        name=_string(data, "name"),
        size=_string(data, "size"),
        minutes=minutes,
        repos=_string_list(data, "repos", required=True),
        workspace=workspace,
        cadence_cron=cadence,
        route=route,
        verify_routes=_string_list(data, "verify_routes", required=False),
        github_app=github_app,
    )
    return spec


# --------------------------------------------------------------------------- #
# Role deploy spec.
# --------------------------------------------------------------------------- #

#: The schedule fields folded into a deploy spec's canonical digest (and nothing
#: that is not: the digest is stable across runs and read order).
_SCHEDULE_DIGEST_FIELDS = ("role", "run", "binding_id", "generation", "session",
                           "timezone", "due_minutes", "scope", "resource_policy",
                           "check_in", "host", "board")


def _canonical_digest(schedule: dict, host: HostSpec, prompt_body: str) -> str:
    payload = {
        "schedule_version": SCHEDULE_SCHEMA_VERSION,
        "schedule": {name: schedule[name] for name in _SCHEDULE_DIGEST_FIELDS
                     if name in schedule},
        "host": host.canonical(),
        "prompt": prompt_body.strip(),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class RoleDeploySpec:
    """A parsed ``otto-schedule`` + ``otto-host`` pair plus its canonical digest."""

    role: str
    run: str
    binding_id: str
    generation: int
    session: str
    host: HostSpec
    schedule: dict = field(repr=False)
    prompt_body: str = field(default="", repr=False)
    canonical_digest: str = ""

    def __post_init__(self) -> None:
        if not self.canonical_digest:
            digest = _canonical_digest(self.schedule, self.host, self.prompt_body)
            object.__setattr__(self, "canonical_digest", digest)

    def canonical(self) -> dict:
        """The normalized identity a controller asserts against."""
        return {
            "role": self.role,
            "run": self.run,
            "binding_id": self.binding_id,
            "generation": self.generation,
            "session": self.session,
            "host": self.host.canonical(),
            "canonical_digest": self.canonical_digest,
        }


def _declared_schedule(text: str) -> dict:
    """The brief's ``otto-schedule`` block parsed by :mod:`schedules` (strict)."""
    # ``schedules._declaration`` owns the strict ``otto-schedule`` schema; this
    # module never re-implements it, so both read exactly one declaration shape.
    from .schedules import _declaration

    declaration = _declaration(text)
    if declaration is None:
        raise ValueError("a brief declares no running otto-schedule block")
    return declaration


def parse_role_deploy_spec(text: str) -> RoleDeploySpec:
    """Compile one role brief into a :class:`RoleDeploySpec`, or raise.

    Reads the brief's single ``otto-schedule`` block (via :mod:`schedules`) beside
    its single ``otto-host`` block. The stripped prompt body is everything outside
    both blocks, so the canonical digest tracks prose changes too.
    """
    schedule = _declared_schedule(text)
    role = schedule.get("role")
    host = parse_host_spec(text, role=role if isinstance(role, str) else None)
    return RoleDeploySpec(
        role=_string(schedule, "role"),
        run=_string(schedule, "run"),
        binding_id=_string(schedule, "binding_id"),
        generation=schedule["generation"],
        session=_string(schedule, "session"),
        host=host,
        schedule=dict(schedule),
        prompt_body=_prompt_body(text),
    )


def _prompt_body(text: str) -> str:
    """The brief's prose with every fenced block stripped out."""
    lines = (text or "").splitlines()
    kept: list[str] = []
    inside = False
    for line in lines:
        if _HOST_OPEN.match(line) or _schedule_block_open(line):
            inside = True
            continue
        if inside:
            if _HOST_CLOSE.match(line):
                inside = False
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def _schedule_block_open(line: str) -> bool:
    """Whether ``line`` opens the brief's ``otto-schedule`` block."""
    return _SCHEDULE_OPEN.match(line) is not None


def validate_generation_progression(prev_generation: int, prev_digest: str,
                                    new_generation: int, new_digest: str) -> None:
    """Refuse a silent mutation of an already-published generation, or raise.

    A generation is append-only: the same generation must keep the same digest, and
    a new generation must be strictly greater than the one it replaces. A changed
    digest at an unchanged generation (a quiet content edit) and a generation
    rollback are both refused — never a first-wins guess.
    """
    if type(prev_generation) is not int or type(new_generation) is not int:
        raise ValueError("generations must be integers")
    if new_generation < prev_generation:
        raise ValueError(
            f"generation rollback: {new_generation} < {prev_generation}")
    if new_generation == prev_generation and new_digest != prev_digest:
        raise ValueError(
            f"spec digest changed at generation {new_generation} "
            f"({prev_digest} -> {new_digest})")


# --------------------------------------------------------------------------- #
# Controller handshake.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class HandshakeChallenge:
    """What a spec-issuing side asks a controller to prove it deployed."""

    binding_id: str
    generation: int
    spec_digest: str
    instance_id: str
    nonce: str
    expires_at: datetime


@dataclass(frozen=True)
class ControllerHandshakeEvidence:
    """What a controller reports back: the exact job, machine, author and result."""

    job_id: str
    instance_id: str
    exit_code: int
    posted_comment_author: str
    posted_comment_body: str
    observed_at: datetime


def verify_handshake(challenge: HandshakeChallenge,
                     evidence: ControllerHandshakeEvidence,
                     expected_author: str) -> None:
    """Prove a controller deployed exactly the challenged spec, or raise.

    Every one of these must hold, and none is inferred:

    * the controller-side run exited ``0`` — a failed run proves nothing;
    * the instance is the challenged one — a run on another machine is not proof;
    * the comment author is exactly ``expected_author`` — the dedicated identity;
    * the observation is not after ``expires_at`` — a stale proof is refused;
    * the posted comment carries the exact
      ``(binding_id, generation, spec_digest, nonce)`` the challenge issued.
    """
    if type(evidence.exit_code) is not int or evidence.exit_code != 0:
        raise ValueError(f"handshake refused: controller exit_code is {evidence.exit_code!r}, not 0")
    if evidence.instance_id != challenge.instance_id:
        raise ValueError(
            f"handshake refused: instance {evidence.instance_id!r} is not the challenged "
            f"{challenge.instance_id!r}")
    if evidence.posted_comment_author != expected_author:
        raise ValueError(
            f"handshake refused: author {evidence.posted_comment_author!r} is not the "
            f"expected {expected_author!r}")
    if not isinstance(evidence.observed_at, datetime) or not isinstance(challenge.expires_at, datetime):
        raise ValueError("handshake refused: observation and expiry must be datetimes")
    if evidence.observed_at > challenge.expires_at:
        raise ValueError(
            f"handshake refused: observed at {evidence.observed_at.isoformat()} after "
            f"expiry {challenge.expires_at.isoformat()}")
    expected = {
        "binding_id": challenge.binding_id,
        "generation": challenge.generation,
        "spec_digest": challenge.spec_digest,
        "nonce": challenge.nonce,
    }
    body = evidence.posted_comment_body or ""
    for name, value in expected.items():
        fields = [token for token in body.split() if token.startswith(f"{name}=")]
        if fields != [f"{name}={value}"]:
            raise ValueError(
                f"handshake refused: posted comment does not carry {name}={value}")


def verify_principal_handshake(challenge: HandshakeChallenge,
                               evidence: ControllerHandshakeEvidence,
                               expected_author: str, *, store: ReceiptStore,
                               receipt_id: str, reader_id: str,
                               expected: AttributionContext, now: datetime,
                               max_age: timedelta) -> None:
    """Verify a handshake and its independent principal-bound broker record.

    The caller must independently resolve ``expected`` from trusted job and
    GitHub data. This opt-in verifier does not authorize shared Chairman
    identity or change the dedicated-identity deployment rule.
    """
    verify_handshake(challenge, evidence, expected_author)
    if expected.operation != "post_board_comment":
        raise ValueError("handshake refused: require a verified comment receipt")
    if expected.job_id != evidence.job_id or expected.generation != challenge.generation:
        raise ValueError("handshake refused: receipt job or generation mismatch")
    verify_trusted_receipt(store, receipt_id, reader_id=reader_id, expected=expected,
                           content=evidence.posted_comment_body.encode("utf-8"),
                           now=now, max_age=max_age)
