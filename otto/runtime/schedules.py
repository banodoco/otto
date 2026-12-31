"""``otto.runtime.schedules`` — derive the fleet wake slots and assignment routes from briefs.

Core, workspace-neutral and read-only. The cadence authority is already landed and
already exactly one: :func:`otto.hosts.schedule.plan_schedule` selects exactly one
declared row for an exact ``(role, run, binding_id, generation, session)`` binding
from a caller-supplied ``{"slots": [...]}`` table and refuses any inferred cadence,
timezone or fallback row. The gap this module closes is the table's *provenance*:
every deployment hand-maintains it, so a lane whose brief flips to ``state =
"running"`` is silently unscheduled and a retired lane keeps waking.

The projection is a pure function of the brief bytes. A lane brief is Markdown; it
declares its wake by carrying **exactly one** fenced block whose info string is
``otto-schedule``::

    ```otto-schedule
    role = "orchestrator"
    run = "otto-organisations-2026-12"
    binding_id = "lane:live-improvement-loop/orchestrator"
    generation = 1
    session = "live-improvement-loop-orchestrator"   # a mailbox label, never one machine
    timezone = "Europe/London"
    due_minutes = [0, 30]
    scope = "lane:live-improvement-loop"
    resource_policy = "offline-only"
    check_in = "3h"                   # optional; else the caller's declared default
    board = "banodoco/otto#590"       # optional; a route's assignment→board link
    trusted = ["peteromallet"]        # optional; the wake trust set (author logins)
    wake = true                       # optional; false reads the board but never wakes
    wake_owner = "relay"              # optional; "relay" (default), "controller" or "manual"
    ```

Liveness is bound to the brief's **canonical Markdown state**, never to a second
hand-maintained key, so a ``**State:**`` flip can never leave a dead lane waking:

- If the brief carries a canonical ``**State:**`` / ``State:`` header, its **leading
  bare token** is the liveness authority: ``running`` activates, any other token
  deactivates. The prose a brief appends after that token (``**State:** running —
  launched 19 December 2026``) is not part of the state and can never deactivate a
  running lane. The block may also declare ``state``; when it does it must equal the
  leading token — anything else contradicts and fails closed.
- If the brief carries no canonical header, the block **must** declare ``state`` as
  an exact nonempty string: ``running`` activates, any other string deactivates, and
  a missing or non-string ``state`` fails closed.

Five invariants hold, and every one fails closed rather than guessing:

(a) a lane is scheduled **iff** its canonical state is exactly running; a missing
    block, a deactivating state or a malformed state schedules nothing;
(b) ``schedule = "none"`` is the only opt-out and is honoured verbatim, so a
    running lane may stand itself down in one declared word;
(c) a declaration with no ``check_in`` resolves the caller's ``[orchestration]
    check_in`` default, and never zero or an invented cadence;
(d) the derivation is a pure function of the brief bytes, so two reads of one tree
    produce one table;
(e) the block is a **strict schema**: an unknown key, or a ``schedule`` value other
    than the opt-out word, is unreadable — never a silent first-wins guess.

A declaration that cannot be read into exactly one valid HB-3 row — an unclosed or
duplicated fence, unparseable TOML, an unknown key, a missing or malformed field,
a canonical/block state disagreement, or a duplicate ``(binding_id, generation)`` —
is *unreadable or ambiguous*, and makes the whole projection empty: no slot is ever
manufactured from a guess. The module authors no schedule, installs nothing, reads
no host and calls no model. Standard library only (Python 3.11+).

``derive_routes`` projects the **same** block to the assignment's reachability: the
mailbox (``session``), the trust set (``trusted``), wake eligibility (``wake``) and
the single wake owner (``wake_owner``), plus the assignment→board link (``board``,
``owner/repo#N``). ``wake_owner`` is ``relay`` (default), ``controller`` or
``manual``; a route declares exactly one so a later cutover to ``otto-controller``
can never double-wake a lane still on the other, and a ``manual`` owner is a
human's act — the route stays addressable but derives no automatic wake. A route
exists iff the brief's canonical state is running
**and** it declares a board, so the route keys are optional in the block but a running
brief that declares no ``board`` is a scheduled slot, not a route. Eligibility is the
Git state alone: a paused, done or retired brief yields no route whether its issue is
closed or reopened, so a reopened issue can never resurrect a retired assignment. A
route names a role, never a machine — its ``session`` is a mailbox label and an EC2
instance id is refused.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from ..core.schedules import WAKE_OWNERS  # noqa: F401  (re-export; see module note)

SCHEMA_VERSION = "schedules/1"

#: The brief declares its wake in exactly one fenced block with this info string.
BLOCK_INFO = "otto-schedule"

#: The one state whose lane is scheduled; anything else schedules nothing.
RUNNING = "running"

#: The one declared opt-out word, honoured verbatim whatever ``state`` says.
OPT_OUT = "none"

#: HB-3's row fields that the projection requires the brief to declare.
REQUIRED_FIELDS = ("role", "run", "binding_id", "generation", "session",
                   "timezone", "due_minutes", "scope", "resource_policy")

#: ``WAKE_OWNERS`` is the declared wake-owner vocabulary, whose one home is
#: :mod:`otto.core.schedules` (P3-F1m); it is re-exported here so
#: ``otto.runtime.schedules.WAKE_OWNERS`` keeps its name and every use below
#: (:func:`_wake_owner`) reads the same object.

#: The wake owner an undeclared route resolves to — today's behaviour.
DEFAULT_WAKE_OWNER = "relay"

#: The complete ``otto-schedule`` key set — the required fields plus the optional ones
#: (``state``, ``check_in``, ``schedule`` for the slot; ``host`` for the static
#: same-host refusal; ``board``, ``trusted``, ``wake``, ``wake_owner``, ``reports_to``
#: for the route). Any other key is a schema error, never a forward-compatible extra.
OPTIONAL_FIELDS = ("state", "check_in", "schedule", "host", "board", "trusted",
                   "wake", "wake_owner", "reports_to", "repo_id")
ALLOWED_FIELDS = frozenset(REQUIRED_FIELDS) | frozenset(OPTIONAL_FIELDS)

_OPEN = re.compile(r"^[ \t]*```" + re.escape(BLOCK_INFO) + r"[ \t]*$")
_CLOSE = re.compile(r"^[ \t]*```[ \t]*$")

#: The brief's canonical Markdown state, in either bolded or plain header form.
_STATE_HEADER = re.compile(r"^[ \t]*(?:\*\*State:\*\*|State:)[ \t]*(\S.*?)[ \t]*$",
                           re.MULTILINE)

#: A route's board link — ``owner/repo#N``, the assignment's canonical (root) board.
_BOARD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+#[1-9][0-9]*$")

#: An EC2 instance id — a route names a role, never one machine, so this is refused.
_INSTANCE_ID = re.compile(r"^i-[0-9a-f]{8}(?:[0-9a-f]{9})?$")

_MISSING = object()


def empty_table() -> dict:
    """An empty, well-formed projection — what every unreadable input yields."""
    return {"version": 1, "slots": []}


def empty_routes() -> dict:
    """An empty, well-formed route projection — what every unreadable input yields."""
    return {"version": 1, "routes": []}


def _blocks(text: str) -> list[str]:
    """Every closed ``otto-schedule`` block body, or raise on an unclosed fence.

    An opening ``otto-schedule`` fence with no matching closing fence is an
    unreadable declaration, not "the brief declares none".
    """
    lines = (text or "").splitlines()
    bodies: list[str] = []
    index = 0
    while index < len(lines):
        if _OPEN.match(lines[index]):
            close = index + 1
            while close < len(lines) and not _CLOSE.match(lines[close]):
                close += 1
            if close >= len(lines):
                raise ValueError("an otto-schedule fence is never closed")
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
        raise ValueError("a brief declares at most one otto-schedule block")
    return blocks[0]


def _state_header(text: str) -> str | None:
    """The leading bare token of the brief's canonical ``**State:**`` / ``State:`` line.

    A brief states its state in prose (``**State:** running — launched 19 December
    2026 …``); only the first whitespace-delimited token is the state, so a prose
    suffix can never silently deactivate a running lane.
    """
    match = _STATE_HEADER.search(text or "")
    return match.group(1).split(None, 1)[0] if match else None


def _running(text: str, data: dict) -> bool:
    """Whether the brief's canonical state is exactly running; raise when malformed.

    The canonical Markdown header's leading bare token wins when present, and a
    fenced ``state`` that disagrees with it is a contradiction (fail closed). With no
    canonical header the block's own ``state`` must be an exact nonempty string.
    """
    header = _state_header(text)
    declared = data.get("state", _MISSING)
    if header is not None:
        if declared is not _MISSING and (not isinstance(declared, str) or declared != header):
            raise ValueError("the fenced state contradicts the canonical State header's leading token")
        return header == RUNNING
    if declared is _MISSING:
        raise ValueError("a brief without a canonical State header must declare state")
    if not isinstance(declared, str) or not declared or declared != declared.strip():
        raise ValueError("state must be an exact nonempty string")
    return declared == RUNNING


def _minutes(value: object) -> list[int]:
    if (not isinstance(value, list) or not value
            or any(type(n) is not int or not 0 <= n < 60 for n in value)
            or len(set(value)) != len(value)):
        raise ValueError("due_minutes must be distinct integers in 0..59")
    return sorted(value)


def _text(data: dict, name: str) -> str:
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a nonempty exact string")
    return value


def _row(source: str, data: dict, default_check_in: str) -> dict:
    """One HB-3 slot row from one parsed declaration, or raise (never guess)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    timezone = _text(data, "timezone")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown declared timezone {timezone!r}") from exc
    generation = data.get("generation")
    if type(generation) is not int or generation < 1:
        raise ValueError("generation must be an integer >= 1")
    check_in = data.get("check_in", default_check_in)
    if (not isinstance(check_in, str) or not check_in or check_in != check_in.strip()
            or len(check_in.splitlines()) != 1):
        raise ValueError("check_in must be one exact nonempty declared line")
    host = data.get("host")
    if host is not None and (not isinstance(host, str) or not host or host != host.strip()):
        raise ValueError("host must be one exact nonempty declared label")
    row = {
        "source": source,
        **{name: _text(data, name) for name in
           ("role", "run", "binding_id", "session", "scope", "resource_policy")},
        "generation": generation,
        "timezone": timezone,
        "recurrence": "hourly",
        "due_minutes": _minutes(data.get("due_minutes")),
        "check_in": check_in,
    }
    if host is not None:
        row["host"] = host
    repo_id = data.get("repo_id")
    if repo_id is not None:
        if type(repo_id) is not int or repo_id < 1:
            raise ValueError("repo_id must be a positive integer")
        row["repo_id"] = repo_id
    return row


def _declaration(text: str) -> dict | None:
    """The parsed, schema-checked ``otto-schedule`` declaration of one brief.

    ``None`` when the brief declares no block or opts out with ``schedule = "none"``;
    a ``dict`` for a running declaration; ``ValueError`` for an unreadable or
    ambiguous one (an unclosed or duplicated fence, unparseable TOML, an unknown key,
    a non-opt-out ``schedule`` value, or a missing/malformed/contradicting state).
    """
    block = _block(text)
    if block is None:
        return None
    try:
        data = tomllib.loads(block)
    except Exception as exc:  # noqa: BLE001 — an unreadable declaration is not a guess
        raise ValueError("unparseable otto-schedule declaration") from exc
    if not isinstance(data, dict):
        raise ValueError("an otto-schedule block must be a TOML table")
    unknown = set(data) - ALLOWED_FIELDS
    if unknown:
        raise ValueError(f"unknown otto-schedule key(s): {sorted(unknown)}")
    if "schedule" in data and data["schedule"] != OPT_OUT:
        raise ValueError("schedule is only ever the opt-out word 'none'")
    if data.get("schedule") == OPT_OUT or not _running(text, data):
        return None
    return data


def derive_slots(briefs: Iterable[tuple[str, str]], *, default_check_in: str) -> dict:
    """Derive HB-3's slot table from ``(source, text)`` lane-brief pairs.

    ``default_check_in`` is the workspace's declared ``[orchestration] check_in``
    (for example ``"3h"``); it is used only for a running lane that declares no
    ``check_in`` of its own. The result is ``{"version": 1, "slots": [...]}`` in
    HB-3's existing input shape, deterministically ordered by
    ``(run, role, binding_id, generation, session)``.
    """
    rows: list[dict] = []
    seen: set[tuple[object, object]] = set()
    for source, text in briefs:
        try:
            data = _declaration(text)
        except ValueError:
            return empty_table()
        if data is None:
            continue
        try:
            row = _row(str(source), data, default_check_in)
        except ValueError:
            return empty_table()
        key = (row["binding_id"], row["generation"])
        if key in seen:
            # One binding/generation cannot be resolved by silently taking both.
            return empty_table()
        seen.add(key)
        rows.append(row)
    rows.sort(key=lambda row: (row["run"], row["role"], row["binding_id"],
                               row["generation"], row["session"]))
    try:
        refuse_overlapping_slots(rows)
    except ValueError:
        # Two roles on one host sharing a minute cannot both be admitted.
        return empty_table()
    return {"version": 1, "slots": rows}


def overlap_conflicts(rows: Iterable[dict]) -> list[dict]:
    """Named same-host overlapping slot pairs (WR-4 static refusal).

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
        raise ValueError(
            f"overlapping same-host schedule on {first['host']!r}: "
            f"{first['first']['role']!r} ({first['first']['source']}) and "
            f"{first['second']['role']!r} ({first['second']['source']}) "
            f"share minute(s) {first['minutes']}")


# --------------------------------------------------------------------------- #
# canonical lane pause: one source for pause, retry and resume
# --------------------------------------------------------------------------- #
#
# A lane's schedule has one reader. :func:`lane_schedule_verdict` is the sole
# place a pause, a retry and a resume are decided — from the same canonical
# brief state the derivation above already reads, plus the lane's own last
# recorded row — so a paused lane is never launched as if it were merely
# stalled, a stalled lane is never suppressed as if it were paused, and a
# deliberate stand-down is read as neither. No caller re-derives the
# comparison, and no second source is consulted.

#: The lane is running, and its last record is neither a pause nor a failure.
LANE_ACTIVE = "active"
#: The lane is paused: suppressed until a caller resumes it.
LANE_PAUSED = "paused"
#: The lane failed and is retried on the next wake — never read as a pause.
LANE_STALLED = "stalled"
#: The brief's canonical state is not ``running``, or it opts out with
#: ``schedule = "none"``: a deliberate stand-down, neither pause nor stall.
LANE_STOOD_DOWN = "stood-down"
#: The brief is not readable as exactly one declaration: fail closed, and name
#: no verdict the caller could act on.
LANE_UNREADABLE = "unreadable"

#: Every verdict a reader can receive.
LANE_VERDICTS = (LANE_ACTIVE, LANE_PAUSED, LANE_STALLED, LANE_STOOD_DOWN,
                 LANE_UNREADABLE)

#: The recorded row states that are verdicts. The supervisor writes these and
#: this module reads them, so the two spellings cannot drift apart.
RECORDED_PAUSED = "paused"
RECORDED_FAILED = "failed"


def _brief_verdict(brief_text: str) -> tuple[str, str] | None:
    """The verdict the brief alone states, or ``None`` when it is running.

    Reuse, never a second parser: a brief that the derivation above cannot read
    is unreadable here too, and one it would not schedule is a stand-down.
    """
    try:
        data = _declaration(brief_text)
        blank = _block(brief_text) is None
    except ValueError as exc:
        return LANE_UNREADABLE, f"unreadable otto-schedule declaration: {exc}"
    if data is not None:
        return None
    if blank:
        return LANE_STOOD_DOWN, "the brief declares no otto-schedule block"
    return LANE_STOOD_DOWN, "the brief is not running (or opts out with schedule = none)"


def _recorded_verdict(recorded, resume: bool) -> tuple[str, str] | None:
    """The verdict the lane's own recorded row states, or ``None`` for no verdict.

    Only the two states this module names are verdicts. Any other recorded value
    — including no row at all — invents nothing: a reader that does not
    understand a record must never silently stop a lane.
    """
    if not isinstance(recorded, Mapping):
        return None
    breaker = recorded.get("breaker") if isinstance(recorded.get("breaker"), Mapping) else {}
    state = recorded.get("state")
    if state == RECORDED_PAUSED:
        if resume:
            return LANE_ACTIVE, "an explicit resume clears the recorded pause"
        detail = str(breaker.get("pause_reason") or "").strip()
        return LANE_PAUSED, f"recorded pause ({detail or 'no reason recorded'})"
    if state == RECORDED_FAILED:
        digest = recorded.get("failureHash") or breaker.get("failure_hash")
        detail = f" ({digest})" if isinstance(digest, str) and digest else ""
        return LANE_STALLED, f"recorded failure{detail}; retried on the next wake"
    return None


def _verdict(state: str, *, suppressed: bool, retry: bool, resume_required: bool,
             reason: str) -> dict:
    """One verdict row. The keys are the whole caller surface of a pause read."""
    return {"state": state, "suppressed": suppressed, "retry": retry,
            "resume_required": resume_required, "reason": reason}


def lane_schedule_verdict(brief_text: str | None = None, *, recorded=None,
                          resume: bool = False, brief_error: str | None = None) -> dict:
    """One lane's schedule verdict, from one schedule source.

    ``brief_text`` is the lane's brief as read — ``None`` when the caller holds
    none — and ``recorded`` is that lane's own last recorded row, the same
    object the supervisor persists and reads back. ``resume`` is a caller's
    explicit act, and the only thing that clears a pause. ``brief_error`` is why
    a brief the lane declares could not be read at all (no file, no decoding):
    the caller names the failure and this function answers it.

    Returns ``{"state", "suppressed", "retry", "resume_required", "reason"}``:

    (a) ``suppressed`` means this wake is not granted; ``retry`` means it is
        granted *as a retry after a failure*; ``resume_required`` means the
        pause stands until a caller resumes it;
    (b) a paused lane is suppressed, and only ``resume=True`` clears it — it is
        never launched as if it were merely stalled;
    (c) a stalled lane is retried and never suppressed (so a stall is never
        misread as a pause), and its recorded failure is named;
    (d) a brief that is not running — deactivated, opted out with
        ``schedule = "none"`` or declaring no block — is a deliberate
        stand-down: suppressed, and neither a pause nor a stall. The brief's
        canonical state wins, so a resume cannot schedule a stood-down lane;
    (e) a brief that is unreadable — malformed, or declared but not readable
        (``brief_error``) — is ``unreadable`` and suppressed, the same
        fail-closed answer :func:`derive_slots` gives, and a resume never
        clears it;
    (f) with no brief and no recorded verdict the lane is active, so a reader
        never invents a suppression.

    This is a pure function of its arguments: it reads no clock, no host and no
    file, and it never mutates the record it is shown.
    """
    if brief_error is not None:
        return _verdict(LANE_UNREADABLE, suppressed=True, retry=False,
                        resume_required=False,
                        reason=f"unreadable brief: {brief_error}")
    if brief_text is not None:
        stated = _brief_verdict(brief_text)
        if stated is not None:
            state, reason = stated
            return _verdict(state, suppressed=True, retry=False,
                            resume_required=False, reason=reason)
    observed = _recorded_verdict(recorded, resume)
    if observed is not None:
        state, reason = observed
        if state == LANE_PAUSED:
            return _verdict(state, suppressed=True, retry=False,
                            resume_required=True, reason=reason)
        if state == LANE_STALLED:
            return _verdict(state, suppressed=False, retry=True,
                            resume_required=False, reason=reason)
        return _verdict(state, suppressed=False, retry=False,
                        resume_required=False, reason=reason)
    return _verdict(LANE_ACTIVE, suppressed=False, retry=False,
                    resume_required=False, reason="running, with no pause recorded")


def suppress_paused_slots(table, recorded_by_source, *, resume: bool = False) -> dict:
    """The one schedule table, with every canonically suppressed lane's slot dropped.

    ``recorded_by_source`` maps a slot row's ``source`` (the derivation's own
    name for the declaration it read) to that lane's last recorded row. Every
    row is decided by :func:`lane_schedule_verdict`, so pause, retry and resume
    are read from the one schedule source, and the drops are reported beside the
    surviving slots so a reader sees what was suppressed and why rather than an
    unexplained gap. A malformed table is refused closed, exactly as the
    derivations above refuse one.
    """
    if not isinstance(table, Mapping) or not isinstance(table.get("slots"), list):
        return {"version": 1, "slots": [], "suppressed": []}
    recorded_by_source = recorded_by_source if isinstance(recorded_by_source, Mapping) else {}
    kept: list[dict] = []
    suppressed: list[dict] = []
    for row in table["slots"]:
        source = row.get("source") if isinstance(row, Mapping) else None
        recorded = recorded_by_source.get(source) if isinstance(source, str) else None
        verdict = lane_schedule_verdict(recorded=recorded, resume=resume)
        if verdict["suppressed"]:
            suppressed.append({"source": source, "state": verdict["state"],
                               "reason": verdict["reason"]})
            continue
        kept.append(row)
    return {"version": 1, "slots": kept, "suppressed": suppressed}


def _mailbox(data: dict) -> str:
    """A route's mailbox label — never an EC2 instance id (a route names a role)."""
    label = _text(data, "session")
    if _INSTANCE_ID.match(label):
        raise ValueError("a route's session is a mailbox label, never one machine")
    return label


def _board(value: object) -> str:
    if not isinstance(value, str) or not _BOARD.match(value):
        raise ValueError("board must be an 'owner/repo#N' link")
    return value


def _trusted(value: object) -> list[str]:
    if not isinstance(value, list) or any(
            not isinstance(author, str) or not author or author != author.strip()
            for author in value):
        raise ValueError("trusted must be a list of nonempty exact author logins")
    return list(value)


def _wake(value: object) -> bool:
    if value is not _MISSING and type(value) is not bool:
        raise ValueError("wake must be a boolean")
    return True if value is _MISSING else value


def _wake_owner(value: object) -> str:
    """A route's single wake owner: ``relay`` (default), ``controller`` or ``manual``.

    ``wake_owner`` names the one component allowed to wake the role, so a later
    cutover to ``otto-controller`` can never double-wake a lane that still
    declares ``relay``. ``manual`` names a role no component wakes automatically —
    a human acts — so :func:`_route` derives no wake for it. An undeclared owner
    resolves to today's behaviour (:data:`DEFAULT_WAKE_OWNER`); any other value is
    unreadable and fails closed.
    """
    if value is _MISSING:
        return DEFAULT_WAKE_OWNER
    if value not in WAKE_OWNERS:
        raise ValueError("wake_owner must be 'relay', 'controller' or 'manual'")
    return value


def _reports_to(value: object) -> str | None:
    """A route's parent role, or ``None`` when the binding declares none (§7 Phase 3).

    A role name the relay escalates along — never a board link (that is ``board``)
    and never a machine. An undeclared parent adds no key, so the export carries
    no ``reports_to: null``; a declared one must be one nonempty exact string.
    """
    if value is _MISSING or value is None:
        return None
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("reports_to must be one nonempty exact role name")
    return value


def _route(source: str, data: dict, default_check_in: str) -> dict:
    """One assignment route from one parsed declaration, or raise (never guess)."""
    route = _row(source, data, default_check_in)
    route["session"] = _mailbox(data)
    route["board"] = _board(data.get("board"))
    route["trusted"] = _trusted(data.get("trusted", []))
    route["wake"] = _wake(data.get("wake", _MISSING))
    route["wake_owner"] = _wake_owner(data.get("wake_owner", _MISSING))
    reports_to = _reports_to(data.get("reports_to", _MISSING))
    if reports_to is not None:
        route["reports_to"] = reports_to
    if route["wake_owner"] == "manual":
        # A manual owner is never an automatic wake: the route stays addressable,
        # but nothing here may derive a wake for it (no relay fallback).
        route["wake"] = False
    return route


def derive_routes(briefs: Iterable[tuple[str, str]], *, default_check_in: str) -> dict:
    """Derive the assignment route table from ``(source, text)`` lane-brief pairs.

    A route is one running brief's assignment identity, keyed by
    ``binding_id``+``generation``, plus its reachability read from the same single
    ``otto-schedule`` block: the mailbox (``session``), the trust set (``trusted``)
    and wake eligibility (``wake``), and the assignment→board link (``board``). A
    running brief that declares no ``board`` is a scheduled slot, not a route. The
    result is ``{"version": 1, "routes": [...]}``, deterministically ordered by
    ``(run, role, binding_id, generation, session)``. Eligibility is the brief's
    canonical state alone, so a retired brief yields no route whatever its issue says.
    """
    routes: list[dict] = []
    seen: set[tuple[object, object]] = set()
    for source, text in briefs:
        try:
            data = _declaration(text)
        except ValueError:
            return empty_routes()
        if data is None or "board" not in data:
            continue
        try:
            route = _route(str(source), data, default_check_in)
        except ValueError:
            return empty_routes()
        key = (route["binding_id"], route["generation"])
        if key in seen:
            # One binding/generation cannot be resolved by silently taking both.
            return empty_routes()
        seen.add(key)
        routes.append(route)
    routes.sort(key=lambda route: (route["run"], route["role"], route["binding_id"],
                                   route["generation"], route["session"]))
    return {"version": 1, "routes": routes}


def read_briefs(paths: Sequence[Path | str]) -> list[tuple[str, str | None]]:
    """Read ``(source, text)`` pairs from brief paths; unreadable text is ``None``."""
    pairs: list[tuple[str, str | None]] = []
    for path in paths:
        try:
            pairs.append((str(path), Path(path).read_text(encoding="utf-8")))
        except OSError:
            pairs.append((str(path), None))
    return pairs


def derive_from_paths(paths: Sequence[Path | str], *, default_check_in: str) -> dict:
    """``derive_slots`` over brief paths; a brief that cannot be read is unreadable."""
    briefs = read_briefs(paths)
    if any(text is None for _, text in briefs):
        return empty_table()
    return derive_slots([(source, text) for source, text in briefs],
                        default_check_in=default_check_in)


def derive_routes_from_paths(paths: Sequence[Path | str], *, default_check_in: str) -> dict:
    """``derive_routes`` over brief paths; a brief that cannot be read is unreadable."""
    briefs = read_briefs(paths)
    if any(text is None for _, text in briefs):
        return empty_routes()
    return derive_routes([(source, text) for source, text in briefs],
                         default_check_in=default_check_in)


# --------------------------------------------------------------------------- #
# CL-4a: one generated relay/wake projection from the declared bindings.
#
# The brief ``otto-schedule`` fences stay authoritative until CL-4b flips them,
# so this file gains exactly one *writer* — :func:`export_relay_projection` —
# and no second producer: it renders each declared ``[bindings.<assignment>]``
# back into the same single ``otto-schedule`` schema and calls the same
# :func:`derive_routes`/:func:`derive_slots` the fences already use, so the
# export and the fences can never disagree on shape. ``_schedules_command`` is
# read-only and is never called here.
# --------------------------------------------------------------------------- #

#: The one ``otto schedules export --format`` name this writer produces.
EXPORT_FORMATS = ("relay",)

#: The relay projection's pinned top-level shape: one object of ``routes`` and
#: ``slots``. A name outside this set is refused rather than read.
RELAY_PROJECTION_FIELDS = frozenset({"version", "routes", "slots"})

#: The relay projection's pinned version.
RELAY_PROJECTION_VERSION = 1

#: Every field one exported route row may carry — exactly what ``derive_routes``
#: emits, so the pinned consumer (``otto.wake.WakeRoute.from_route``) reads the
#: export unchanged (including the static ``host`` a same-host refusal reads),
#: plus the immutable ``repo_id`` a Quick-chat route keys its identity by.
RELAY_ROUTE_FIELDS = frozenset({"source", "role", "run", "binding_id", "generation",
                                "session", "timezone", "recurrence", "due_minutes",
                                "check_in", "scope", "resource_policy",
                                "board", "host", "trusted", "wake", "wake_owner",
                                "reports_to", "repo_id"})

#: The schedule facts every projected binding must declare. A binding missing one
#: renders an empty scalar, which the derivation refuses — so a malformed
#: binding fails the whole projection closed rather than dropping a row.
_BINDING_REQUIRED = ("role", "run", "binding_id", "generation", "session",
                     "timezone", "due_minutes", "scope", "resource_policy")

#: The optional schedule facts, rendered only when the binding declares them.
_BINDING_OPTIONAL = ("check_in", "board", "trusted", "wake", "wake_owner", "reports_to",
                     "repo_id")


def _toml_scalar(value: object) -> str:
    """One TOML scalar/array literal for a value the bindings already validated."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_scalar(item) for item in value) + "]"
    raise TypeError(f"cannot render {value!r} as a TOML value")


def binding_declaration(binding: object) -> str:
    """Render one ``CommsBinding`` back into the single ``otto-schedule`` schema.

    The export and the brief fences therefore read exactly one declaration shape;
    a required field the binding omits renders as the empty scalar, which the
    derivation refuses, so a malformed binding fails closed instead of producing a
    row from a guess.
    """
    lines: list[str] = []
    for name in _BINDING_REQUIRED:
        value = getattr(binding, name, None)
        lines.append(f"{name} = {_toml_scalar('' if value is None else value)}")
    for name in _BINDING_OPTIONAL:
        value = getattr(binding, name, None)
        if value is None:
            continue
        lines.append(f"{name} = {_toml_scalar(list(value) if name == 'trusted' else value)}")
    return "\n".join(lines)


def _binding_brief(binding: object) -> str:
    """One binding as a brief whose canonical state is exactly ``running``."""
    return f"**State:** {RUNNING}\n\n```{BLOCK_INFO}\n{binding_declaration(binding)}\n```\n"


def _workspace_check_in(workspace: object) -> str:
    """The workspace's declared ``[orchestration] check_in``, or the default."""
    from ..core.workspace import DEFAULT_CHECK_IN

    orchestration = getattr(getattr(workspace, "config", None), "orchestration", None)
    declared = getattr(orchestration, "check_in", None)
    return declared or DEFAULT_CHECK_IN


def _bindings_projection(bindings, default_check_in: str) -> dict:
    """The projection ``derive_routes``/``derive_slots`` yield for declared bindings."""
    pairs = [(f"bindings/{assignment}", _binding_brief(binding))
             for assignment, binding in sorted(bindings.items())]
    routes = derive_routes(pairs, default_check_in=default_check_in)
    slots = derive_slots(pairs, default_check_in=default_check_in)
    return {"version": RELAY_PROJECTION_VERSION,
            "routes": routes["routes"], "slots": slots["slots"]}


def export_relay_projection(workspace: object, *, bindings) -> dict:
    """The one writer: the relay/wake projection derived from the declared bindings.

    ``bindings`` is the workspace's ``[bindings.<assignment>]`` mapping (one
    ``CommsBinding`` per assignment); ``workspace`` supplies the declared
    ``[orchestration] check_in`` default. Both the ``routes`` and the ``slots``
    come from the *same* :func:`derive_routes`/:func:`derive_slots` the brief
    fences already use, so there is one producer and one writer — never a
    read-only call to ``_schedules_command``. An **absent** binding generates
    nothing (the projection carries no row for an assignment it does not
    declare); a **malformed** one fails the whole projection closed, because both
    derivations return their empty shape rather than a guessed row.
    """
    return _bindings_projection(bindings, _workspace_check_in(workspace))


def read_relay_projection(data: object) -> dict:
    """Read a relay projection against its pinned schema, or refuse (fail closed).

    The schema is exactly ``{version, routes, slots}``; every route row is
    ``derive_routes``' own field set, so the pinned consumer
    (``otto.wake.WakeRoute.from_route``) reads an export it did not have to trust.
    """
    if not isinstance(data, dict) or set(data) != RELAY_PROJECTION_FIELDS:
        raise ValueError("a relay projection is exactly {version, routes, slots}")
    if data["version"] != RELAY_PROJECTION_VERSION:
        raise ValueError(f"unsupported relay projection version {data['version']!r}")
    for key in ("routes", "slots"):
        if not isinstance(data[key], list):
            raise ValueError(f"a relay projection's {key} must be a list")
    for route in data["routes"]:
        if not isinstance(route, dict) or not set(route) <= RELAY_ROUTE_FIELDS:
            raise ValueError("a relay route carries a field outside the pinned schema")
    return data


def _fence_projection(briefs, default_check_in: str) -> dict:
    """The projection the ``(source, text)`` fence briefs derive."""
    routes = derive_routes(briefs, default_check_in=default_check_in)
    slots = derive_slots(briefs, default_check_in=default_check_in)
    return {"version": RELAY_PROJECTION_VERSION,
            "routes": routes["routes"], "slots": slots["slots"]}


def _identity(row: dict) -> tuple:
    """The one key a fence row and a binding row share: binding id and generation."""
    return (row.get("binding_id"), row.get("generation"))


def _without_source(row: dict) -> dict:
    """A row with ``source`` removed — the fence and the binding name it differently."""
    return {name: value for name, value in row.items() if name != "source"}


def projection_drift(fence_briefs, bindings, *, default_check_in: str) -> list[str]:
    """Identities the fence and the binding project *differently* (CL-4a's refusal).

    ``otto check`` refuses drift while both sources exist: a ``(binding_id,
    generation)`` present in **both** the fence projection and the binding
    projection must read back equal, ``source`` aside. An identity present in only
    one source is the transition itself — not drift — so a half-migrated workspace
    is never red for the rows it has not moved yet. The comparison covers both the
    route and the slot tables. A malformed input empties its own side (the
    derivations fail closed), so it reports every identity it still shares as
    drift rather than a guessed row.
    """
    fence = _fence_projection(fence_briefs, default_check_in)
    bound = _bindings_projection(bindings, default_check_in)
    findings: list[str] = []
    for table in ("routes", "slots"):
        left = {_identity(row): row for row in fence[table]}
        right = {_identity(row): row for row in bound[table]}
        for ident in sorted(set(left) & set(right), key=lambda key: (str(key[0]), key[1])):
            if _without_source(left[ident]) != _without_source(right[ident]):
                findings.append(
                    f"{table} row {ident[0]} gen {ident[1]} drifts between the "
                    "otto-schedule fence and its binding")
    return findings


def workspace_fence_briefs(workspace: object) -> list[tuple[str, str]]:
    """The ``(source, text)`` briefs of the workspace's own ``otto-schedule`` fences.

    A workspace's lane briefs are its declared record files; this reads every
    declared record file that carries an ``otto-schedule`` block, so the drift
    check compares the very fences ``otto schedules`` derives from and nothing
    else. A workspace that declares no such file simply has no fences.
    """
    root = Path(workspace.root)
    patterns: list[str] = []
    for kind in workspace.config.record_kinds:
        patterns.extend(kind.files)
    pairs: list[tuple[str, str]] = []
    seen: set[Path] = set()
    for pattern in sorted(set(patterns)):
        for path in sorted(root.glob(pattern)):
            if not path.is_file() or path in seen:
                continue
            seen.add(path)
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                continue
            if any(_OPEN.match(line) for line in text.splitlines()):
                pairs.append((str(path.relative_to(root)), text))
    return pairs


def check_comms_schedule_drift(workspace: object) -> list[str]:
    """``otto check``: refuse a fence/binding disagreement while both exist (CL-4a).

    A workspace that declares no bindings has nothing to drift from, and one that
    has no fences is mid-transition, so both are silent here — only a workspace
    that declares *both* is compared.
    """
    bindings = workspace.config.comms.bindings
    if not bindings:
        return []
    briefs = workspace_fence_briefs(workspace)
    if not briefs:
        return []
    return projection_drift(briefs, bindings,
                            default_check_in=_workspace_check_in(workspace))


# --------------------------------------------------------------------------- #
# operational invariants: pure audits over declared schedules and observed facts
# --------------------------------------------------------------------------- #
#
# Each takes schedule mappings (``id``/``name``, ``kind``, ``schedule``, ``enabled``
# and the optional ``controller``, ``host``, ``plan``), reads no clock and no host,
# and returns findings (an empty list is a pass). A disabled schedule is ignored.

#: A scheduled host with less lease than this left is due for renewal now.
MIN_LEASE_MINUTES = 180

_CRON_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_CRON_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 6))
_MONTH_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _enabled(schedules: Iterable[dict]) -> Iterable[tuple[str, dict]]:
    for row in schedules:
        if row.get("enabled", True):
            yield str(row.get("id") or row.get("schedule_id") or row.get("name") or ""), row


def _cron_sets(expression: object) -> list[set[int]]:
    """The five allowed-value sets of a cron expression, or ``ValueError``.

    Mirrors the dialect of ``otto.controller.runner`` (weekday 0 is Monday), which
    this pack may not import: ``packs`` may not depend on ``adapters``.
    """
    fields = str(expression).split()
    if len(fields) != 5:
        raise ValueError(f"cron {expression!r} is not five fields")
    sets: list[set[int]] = []
    for index, (text, (low, high)) in enumerate(zip(fields, _CRON_BOUNDS)):
        allowed: set[int] = set()
        for part in text.split(","):
            name = part.strip().lower()[:3]
            if index == 4 and name in _CRON_WEEKDAYS:
                allowed.add(_CRON_WEEKDAYS.index(name))
                continue
            if index == 4 and name.isdigit() and "/" not in part and "-" not in part:
                allowed.add(int(part) % 7)
                continue
            part, _, step = part.partition("/")
            if part == "*":
                start, end = low, high
            else:
                first, dash, last = part.partition("-")
                start, end = int(first), int(last if dash else first)
            allowed.update(range(start, end + 1, int(step) if step else 1))
        if not allowed or min(allowed) < low or max(allowed) > high:
            raise ValueError(f"cron field {text!r} is out of range")
        sets.append(allowed)
    return sets


def check_staggered_schedules(schedules: Iterable[dict]) -> list[dict]:
    """Enabled cron schedules on one controller that can fire in the same minute.

    A cron expression that cannot be read is an ``INVALID_SCHEDULE`` finding,
    never a silent pass.
    """
    findings: list[dict] = []
    seen: dict[str, list[tuple[str, list[set[int]]]]] = {}
    for name, row in _enabled(schedules):
        if str(row.get("kind") or "").lower() != "cron":
            continue
        controller = str(row.get("controller") or "")
        try:
            sets = _cron_sets(row.get("schedule"))
        except ValueError as exc:
            findings.append({"code": "INVALID_SCHEDULE", "schedule": name, "detail": str(exc)})
            continue
        for other, others in seen.setdefault(controller, []):
            minutes, hours, days, months, weekdays = (a & b for a, b in zip(sets, others))
            # Over the years every weekday meets every real calendar date, so a
            # shared date exists iff some shared month is long enough for a shared day.
            if (minutes and hours and weekdays and days
                    and any(min(days) <= _MONTH_DAYS[month - 1] for month in months)):
                findings.append({"code": "SCHEDULE_COLLISION", "controller": controller,
                                 "schedules": [other, name], "minutes": sorted(minutes),
                                 "hours": sorted(hours)})
        seen[controller].append((name, sets))
    return findings


def check_scheduled_host_health(schedules: Iterable[dict], host_states: dict, *,
                                min_lease_minutes: int = MIN_LEASE_MINUTES) -> list[dict]:
    """**Scheduled = Running & Renewed**: every scheduled host is up and leased.

    ``host_states`` maps a host to ``{"state": str, "lease_minutes_remaining": number}``.
    An unobserved host or lease is a finding, because health is unproven. A
    schedule that names no ``host`` is host-independent.
    """
    findings: list[dict] = []
    for name, row in _enabled(schedules):
        host = row.get("host")
        if not host:
            continue
        observed = host_states.get(host)
        state = (observed or {}).get("state")
        lease = (observed or {}).get("lease_minutes_remaining")
        if not state:
            code = "HOST_UNKNOWN"
        elif state == "stopped":
            code = "HOST_STOPPED"
        elif state != "running":
            code = "HOST_NOT_RUNNING"
        elif lease is None:
            code = "LEASE_UNKNOWN"
        elif lease < min_lease_minutes:
            code = "LEASE_EXPIRING"
        else:
            continue
        findings.append({"code": code, "schedule": name, "host": host, "state": state,
                         "lease_minutes_remaining": lease})
    return findings


def check_merged_plans_scheduled(active_plans: Iterable[str], schedules: Iterable[dict],
                                 parked_plans: Iterable[str]) -> list[dict]:
    """**Merged = Scheduled or Parked**: each active merged plan has one or the other.

    ``parked_plans`` holds the plan ids with an explicit park record (a mapping
    keyed by plan id works). A plan is scheduled by an enabled schedule naming it.
    """
    covered = {row.get("plan") for _, row in _enabled(schedules)}
    covered.update(parked_plans)
    return [{"code": "MERGED_UNSCHEDULED", "plan": plan}
            for plan in dict.fromkeys(active_plans) if plan not in covered]
