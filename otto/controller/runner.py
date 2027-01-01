"""P4-5a: the controller loop over the pinned ``otto task pulse`` contract.

The controller is a leaf module that talks to Otto only through one versioned
subprocess contract — ``otto task pulse --json`` — so it can be pinned to a
commit while Otto moves. Neither this module nor anything it imports touches
``otto/runtime/**`` or ``otto/cli.py``; the contract is the process boundary.

Two modes, and the difference is deliberately absolute:

* ``shadow`` (the default, credentialless) evaluates every due slot — ``cron``,
  ``interval``, ``once`` and weekly — mints the same slot key the live path
  would, asks the pinned pulse contract, records a :class:`Decision` in a local
  ledger and **never claims ownership, never reserves a production slot and
  never launches a worker**. Production refs are not touched at all.
* ``live`` acquires the Git CAS reservation *before* it invokes the launcher, so
  a crash can never produce two launches of one slot. The three crash boundaries
  are handled separately and honestly:

  ======================  =====================================================
  crash after             what a later attempt does
  ======================  =====================================================
  reservation             slot is ``reserved`` and spent — refused, no relaunch
  dispatch                no receipt exists, so the outcome is unknown —
                          ``ambiguous``, fails closed, no relaunch
  receipt                 the row already carries the outcome — refused
  ======================  =====================================================

  ``exit 75`` from the launcher means "the host lock was busy": nothing ran, so
  the slot is recorded ``deferred_no_launch`` **with** the launcher's own
  ``no_launch_evidence``, and that evidence is the only thing that may re-arm it.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import shlex
import signal
import subprocess
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

from ..core import tool_readiness as readiness
from ..core.cron_weekdays import cron_weekdays
from .cas import ControllerRefused, canonical_utc_slot
from .fence import (
    AMBIGUOUS,
    COMPLETED,
    DEFERRED_NO_LAUNCH,
    FAILED,
    SPENT_STATES,
    ReservationRefused,
    ScheduleSlotKey,
)
from .shadow import Decision, ReadOnlyFence, ShadowLedger

__all__ = [
    "ScheduleSpec",
    "load_schedules",
    "wake_role_conflicts",
    "check_wake_role_consistency",
    "PulseResult",
    "LaunchResult",
    "ControllerRunner",
    "ShellLauncher",
    "RecoveryPlan",
    "RecoveryRun",
    "MAX_IN_FLIGHT",
    "DEFAULT_MAX_IN_FLIGHT",
    "DEFAULT_LAUNCH_TIMEOUT_S",
    "FAILURE_ACTIONS",
    "DEFERRED_EXIT_CODE",
    "tool_readiness_of",
]

#: The launcher's "the host lock is busy; nothing ran" exit code, matching the
#: relay's ``DEFERRED_EXIT_CODE``. Nothing else may be read as a deferral.
DEFERRED_EXIT_CODE = 75

#: The hard ceiling on concurrent jobs one controller host may run. Admission is
#: a bounded semaphore: the job past the cap waits, and a host that stays full
#: defers (exit 75) rather than admitting without bound. The operator picks any
#: value in ``1..MAX_IN_FLIGHT`` (``--max-in-flight`` or
#: ``OTTO_CONTROLLER_MAX_IN_FLIGHT``); a larger one is refused, never clamped.
#: Per-target serialization is independent of this number: two jobs never share
#: one ``target_instance``, whatever the cap.
MAX_IN_FLIGHT = 16

#: The cap a controller runs with when the operator names none.
DEFAULT_MAX_IN_FLIGHT = 12

#: Used only when a row omits its budget. Killing a local process group does
#: not prove that a remote worker stopped.
DEFAULT_LAUNCH_TIMEOUT_S = 900.0
FINALIZATION_MARGIN_S = 180

#: How long a job waits for an in-flight slot before the host is called busy and
#: the attempt defers with everything else untouched.
DEFAULT_ADMISSION_WAIT_S = 30.0

#: The decisions that make a controller run non-zero: an attempt that failed, a
#: crash whose outcome is unknown, or a pulse contract that could not be read.
#: A non-zero child exit must reach the CLI, never be swallowed into exit 0.
FAILURE_ACTIONS = frozenset({"failed", "ambiguous", "unresolved"})

#: The ``notify_on`` spellings the relay's runner understands. ``failure`` (the
#: default) notifies only on a non-zero exit; ``always``/``never`` are absolute;
#: a comma list of codes notifies on exactly those.
_NOTIFY_NEVER = frozenset({"", "never", "none", "false", "no"})
_NOTIFY_ALWAYS = frozenset({"always", "any", "true", "yes"})
_NOTIFY_FAILURE = frozenset({"failure", "failure-only", "failed", "nonzero", "non-zero"})

#: The default pinned pulse contract, overridable so a pin can be explicit.
DEFAULT_PULSE_CMD = ("otto", "task", "pulse", "--json")


def pulse_command(workspace: str | None = None) -> list[str]:
    """The pinned ``otto task pulse`` contract, bound to a workspace root.

    ``otto task pulse`` reads a **dispatch-enabled workspace** (``dev/otto.toml``),
    never a bare repository root, and the global ``--root`` flag must precede the
    ``task`` subcommand. With no workspace the command is the bare pinned default,
    so this is a pure widening of :data:`DEFAULT_PULSE_CMD`.
    """
    if not workspace:
        return list(DEFAULT_PULSE_CMD)
    return ["otto", "--root", str(workspace), "task", "pulse", "--json"]


_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _cron_next(expression: str, after: datetime) -> datetime | None:
    """The first minute matching a five-field cron expression strictly after ``after``."""
    fields = expression.split()
    if len(fields) != 5:
        raise ControllerRefused(f"cron {expression!r} is not five fields")

    def values(field_text: str, low: int, high: int) -> set[int]:
        allowed: set[int] = set()
        for part in field_text.split(","):
            step = 1
            if "/" in part:
                part, _, step_text = part.partition("/")
                step = int(step_text)
            if part == "*":
                start, end = low, high
            elif "-" in part:
                start_text, _, end_text = part.partition("-")
                start, end = int(start_text), int(end_text)
            else:
                start = int(part)
                end = high if step > 1 else start
            allowed.update(range(start, end + 1, step))
        if not allowed or min(allowed) < low or max(allowed) > high:
            raise ControllerRefused(f"cron field {field_text!r} is out of range")
        return allowed

    minutes = values(fields[0], 0, 59)
    hours = values(fields[1], 0, 23)
    days = values(fields[2], 1, 31)
    months = values(fields[3], 1, 12)
    try:
        weekdays = cron_weekdays(fields[4])
    except ValueError as exc:
        raise ControllerRefused(f"cron {expression!r}: {exc}") from exc
    moment = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(366 * 24 * 60):
        if (moment.minute in minutes and moment.hour in hours and moment.month in months
                and moment.day in days and (moment.weekday() in weekdays)):
            return moment
        moment += timedelta(minutes=1)
    return None


def _interval_next(seconds: int, after: datetime, anchor: str | None) -> datetime:
    """The first interval instant strictly after ``after``.

    Without an anchor the phase is the minute the interval lands on, not
    ``after`` itself: ``30m`` must fire at ``:00``/``:30``, and an arbitrary
    ``after`` (a downtime boundary, say) must not shift every later slot by its
    own seconds. An anchor — the task's own ``last_run_at`` — keeps a schedule
    whose phase was already chosen.
    """
    if anchor:
        anchor_at = _parse_ts(anchor)
        if anchor_at is not None:
            anchor_at = anchor_at.replace(microsecond=0)
            if anchor_at > after:
                return anchor_at
            elapsed = (after - anchor_at).total_seconds()
            steps = int(elapsed // seconds) + 1
            return anchor_at + timedelta(seconds=steps * seconds)
    phase = after.minute * 60 + after.hour * 3600 + after.second
    next_phase = ((int(phase // seconds) + 1) * seconds)
    # ``next_phase`` counts seconds from midnight, so it must be added to
    # midnight. A top-of-hour base adds the hour-of-day twice and phases every
    # interval but the first to a wrong, later instant (e.g. a 30m slot seen at
    # 22:31 landing at the next day's 21:00).
    moment = after.replace(hour=0, minute=0, second=0, microsecond=0) \
        + timedelta(seconds=next_phase)
    if moment <= after:
        moment += timedelta(seconds=seconds)
    return moment


_FLAG_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _flag_value(text: str | None, name: str) -> str | None:
    """The value of ``--<name> <v>`` / ``--<name>=<v>`` in a command string.

    A command is an opaque shell string, so the flag is read as a whole token
    (never a substring of a path) and its value may be bare or quoted. Absent is
    ``None`` — the caller decides whether that is legal, never this helper.
    """
    if not text:
        return None
    pattern = _FLAG_RE_CACHE.get(name)
    if pattern is None:
        pattern = re.compile(r"(?<![\w-])--" + re.escape(name)
                             + r"(?![\w-])(?:=|\s+)(?P<value>'[^']*'|\"[^\"]*\"|\S+)")
        _FLAG_RE_CACHE[name] = pattern
    match = pattern.search(text)
    if match is None:
        return None
    value = match.group("value")
    if len(value) >= 2 and value[0] in "'\"" and value[-1] == value[0]:
        return value[1:-1]
    return value


@dataclass(frozen=True)
class ScheduleSpec:
    """One enabled schedule as the controller sees it.

    ``kind`` is one of ``once``, ``interval``, ``cron``, ``weekly``; ``schedule``
    is the kind's own expression (an ISO instant, ``30m``/``3h``/``2d``, or a
    five-field cron). ``owner`` names the human the slot is owed by, which is what
    the ledger and the pulse view are keyed on.
    """

    schedule_id: str
    kind: str
    schedule: Any = None
    name: str = ""
    owner: str | None = None
    enabled: bool = True
    last_run_at: str | None = None
    action: str = "shell"
    command: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "ScheduleSpec":
        # The relay's own documents name a schedule rather than id it, and the
        # fence key must be *the same* string on both sides — so ``name`` is the
        # id when no id is given, not a separate identity.
        schedule_id = str(data.get("id") or data.get("schedule_id") or data.get("name") or "")
        if not schedule_id:
            raise ControllerRefused(f"schedule {data.get('name')!r} carries no id")
        raw_schedule = data.get("schedule")
        if isinstance(raw_schedule, Sequence) and not isinstance(raw_schedule, str):
            raw_schedule = " ".join(str(part) for part in raw_schedule)
        return cls(
            schedule_id=schedule_id,
            kind=str(data.get("kind") or "interval").lower(),
            schedule=raw_schedule,
            name=str(data.get("name") or schedule_id),
            owner=(str(data["owner"]) if data.get("owner") else None),
            enabled=bool(data.get("enabled", True)),
            last_run_at=data.get("next_run_at") or data.get("last_run_at"),
            action=str(data.get("action") or "shell"),
            command=data.get("command"),
            raw=dict(data),
        )

    # -- due evaluation -------------------------------------------------- #
    def due_slots(self, since: datetime, until: datetime) -> list[str]:
        """Every canonical slot this schedule fires on in ``(since, until]``.

        A replay of a downtime window returns the same slots in the same order as
        a live pass would, which is what makes the shadow replay meaningful.
        """
        return list(self.iter_slots(since, until))

    def iter_slots(self, since: datetime, until: datetime) -> Iterator[str]:
        if not self.enabled or since >= until:
            return
        since = since.astimezone(timezone.utc)
        if self.kind == "once":
            at = _parse_ts(self.schedule)
            if at is not None and since < at <= until:
                yield canonical_utc_slot(at)
            return
        if self.kind == "interval":
            seconds = _duration_seconds(self.schedule)
            if seconds <= 0:
                raise ControllerRefused(f"{self.schedule_id} needs a positive interval")
            moment = _interval_next(seconds, since, self.last_run_at)
            while moment <= until:
                yield canonical_utc_slot(moment)
                moment += timedelta(seconds=seconds)
            return
        if self.kind in ("cron", "weekly"):
            expression = self.schedule
            if self.kind == "weekly" and not str(expression).strip().startswith(("*", "0", "1", "2", "3", "4", "5", "6")):
                expression = _weekly_expression(str(expression))
            moment = _cron_next(str(expression), since)
            while moment is not None and moment <= until:
                yield canonical_utc_slot(moment)
                moment = _cron_next(str(expression), moment)
            return
        raise ControllerRefused(f"schedule {self.schedule_id} has unknown kind {self.kind!r}")

    def next_slot(self, now: datetime) -> str | None:
        """The next slot at or after ``now`` — the one a live pass would reserve."""
        return next(self.iter_slots(now - timedelta(seconds=1), now + timedelta(days=366)), None)

    @property
    def target(self) -> str | None:
        targets = {v for v in (self.raw.get("target_instance"), self.raw.get("host"),
                               _flag_value(self.command, "host")) if v}
        if len(targets) > 1:
            raise ControllerRefused(f"conflicting targets for {self.schedule_id}")
        return next(iter(targets), None)

    @property
    def adapter(self) -> str | None:
        if not self.command:
            return None
        for name in ("tick", "intake", "observe"):
            if f"-m deploy.aws.controller.{name}" in self.command:
                return name
        return None

    def adapter_argv(self) -> list[str]:
        """Only reviewed module invocations run in the foreground service."""
        import sys

        argv = shlex.split(self.command or "")
        hosts = [arg for arg in argv if arg == "--host" or arg.startswith("--host=")]
        if (len(argv) < 3 or len(hosts) > 1
                or not re.fullmatch(r"python(?:3(?:\.\d+)?)?", Path(argv[0]).name)
                or argv[1] != "-m" or not self.adapter
                or argv[2] != f"deploy.aws.controller.{self.adapter}"
                or (self.adapter == "intake" and argv[3:4] != ["board"])
                or (self.adapter == "observe" and argv[3:4] not in (["digest"], ["fleet"]))
                or (self.adapter in ("tick", "intake") and not self.target)):
            raise ControllerRefused(f"invalid controller invocation for {self.schedule_id}")
        return [sys.executable, *argv[1:]]

    # -- wake identity --------------------------------------------------- #
    @property
    def role(self) -> str | None:
        """The ``--role`` this schedule launches its agent with, if it names one."""
        return _flag_value(self.command, "role")

    @property
    def wake_name(self) -> str | None:
        """The agent this schedule wakes — its ``--wake`` name, else its ``owner``.

        A clock and its board-wake canary wake the *same* agent, so grouping by
        this value is what lets the two wake paths' roles be compared.
        """
        return _flag_value(self.command, "wake") or self.owner


def _duration_seconds(text: Any) -> int:
    if isinstance(text, (int, float)):
        return int(text)
    if isinstance(text, str):
        match = str(text).strip().lower()
        unit = match[-1] if match else ""
        try:
            if unit in ("s", "m", "h", "d"):
                amount = float(match[:-1])
                return int(amount * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit])
            return int(float(match))
        except ValueError:
            pass
    raise ControllerRefused(f"{text!r} is not a duration")


def _weekly_expression(text: str) -> str:
    """``"mon 09:30"`` (or ``"mon"``) as a five-field cron expression."""
    parts = text.split()
    day = parts[0].strip().lower()[:3]
    if day not in _WEEKDAYS:
        raise ControllerRefused(f"{text!r} is not a weekly schedule")
    hour, minute = 0, 0
    if len(parts) > 1 and ":" in parts[1]:
        hour_text, _, minute_text = parts[1].partition(":")
        hour, minute = int(hour_text), int(minute_text)
    # Standard cron numbers the week from Sunday (0), so Monday is 1 and Sunday 0.
    return f"{minute} {hour} * * {(_WEEKDAYS.index(day) + 1) % 7}"


def wake_role_conflicts(specs: Iterable[ScheduleSpec]) -> list[str]:
    """Every agent whose wake paths disagree on their role, as one message each.

    A clock entry and its board-wake canary wake the *same* agent (its ``owner``
    and its ``--wake`` name agree), so both must launch it with the same
    ``--role`` — otherwise the brief the agent renders depends on which path woke
    it. A path that names no role at all is a disagreement too, because it would
    launch the agent with a default role instead of the declared one (Chairman
    item 2, ``banodoco/otto#174``). The check is pure: it reads the loaded specs
    and writes nothing.
    """
    first_by_agent: dict[str, ScheduleSpec] = {}
    conflicts: list[str] = []
    for spec in specs:
        agent = spec.wake_name
        if agent is None:
            continue
        first = first_by_agent.get(agent)
        if first is None:
            first_by_agent[agent] = spec
        elif first.role != spec.role:
            conflicts.append(
                f"wake paths for {agent!r} name different roles: "
                f"{first.schedule_id} declares --role {first.role or '(none)'} but "
                f"{spec.schedule_id} declares --role {spec.role or '(none)'}")
    return conflicts


def check_wake_role_consistency(specs: Iterable[ScheduleSpec]) -> None:
    """Refuse a document in which one agent's wake paths name different roles.

    Fails closed before any slot is evaluated: a document that would launch one
    agent with two different roles is unreadable, never a first-wins guess.
    """
    conflicts = wake_role_conflicts(specs)
    if conflicts:
        raise ControllerRefused("; ".join(conflicts))


def load_schedules(path: Path | str) -> list[ScheduleSpec]:
    """Load a schedule document — the relay's own ``{"schedules": [...]}`` shape included.

    The document is refused, not repaired, when one agent's clock and canary name
    different roles: role is what renders the brief, so a mismatch must never
    reach a run.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, Mapping):
        rows = data.get("schedules") or data.get("tasks") or []
    else:
        rows = data
    if not isinstance(rows, Iterable):
        raise ControllerRefused(f"{path} does not carry a list of schedules")
    specs = [ScheduleSpec.from_mapping(row) for row in rows]
    check_wake_role_consistency(specs)
    return specs


@dataclass(frozen=True)
class PulseResult:
    """What the pinned ``otto task pulse`` contract returned.

    ``ok`` is false when the contract itself failed (a non-zero exit or output
    that is not JSON). A failed pulse is never treated as "nothing is due": the
    controller records it and refuses to act on it.
    """

    ok: bool
    payload: Mapping[str, Any] = field(default_factory=dict)
    returncode: int | None = None
    detail: str = ""
    argv: tuple[str, ...] = ()

    @property
    def fingerprint(self) -> str:
        """A stable identity for the view, so parity can compare two records."""
        return json.dumps(self.payload, sort_keys=True, ensure_ascii=False)


def _pulse_result(result: Any) -> "PulseResult":
    """Coerce an injected pulse runner's ``CompletedProcess``/mapping to a PulseResult."""
    if isinstance(result, PulseResult):
        return result
    if isinstance(result, Mapping):
        return PulseResult(ok=bool(result.get("ok", True)),
                           payload=result.get("payload") or {}, returncode=result.get("returncode"),
                           detail=str(result.get("detail") or ""))
    returncode = int(getattr(result, "returncode", 1) or 0)
    stdout = getattr(result, "stdout", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    if returncode != 0:
        return PulseResult(ok=False, returncode=returncode, detail=stderr[-500:])
    try:
        payload = json.loads(stdout)
    except ValueError as exc:
        return PulseResult(ok=False, returncode=returncode,
                           detail=f"pulse output is not JSON: {exc}")
    if not isinstance(payload, Mapping) or payload.get("ok") is False:
        return PulseResult(ok=False, returncode=returncode, detail="invalid pulse result")
    return PulseResult(ok=True, payload=payload, returncode=returncode)


@dataclass(frozen=True)
class LaunchResult:
    """What the launcher did. ``deferred`` is only ever exit 75."""

    status: str
    returncode: int
    receipt: Mapping[str, Any] = field(default_factory=dict)

    @property
    def deferred(self) -> bool:
        return self.returncode == DEFERRED_EXIT_CODE


@dataclass(frozen=True)
class RecoveryPlan:
    """One bounded recovery pass, read-only.

    ``unclaimed`` is every due, unheld ``(schedule_id, slot)`` in the window,
    newest first — or oldest first for a replay — so the scan always reaches the
    window's time boundary; ``page`` is the bounded attempt set. ``complete`` is
    true only when the whole window was attempted — a partial scan therefore
    reports ``complete=False`` and advances no completeness watermark.

    ``before_cut_line`` names the occurrences at or before the frozen handoff
    instant: they are never scanned for attempts and never touched. ``skipped``
    counts, by fence state, the occurrences this pass deliberately left alone.
    """

    since: str
    until: str
    unclaimed: tuple[tuple[str, str], ...] = ()
    page: tuple[tuple[str, str], ...] = ()
    mode: str = "reconcile"
    cut_line: str | None = None
    before_cut_line: tuple[tuple[str, str], ...] = ()
    skipped: Mapping[str, int] = field(default_factory=dict)

    @property
    def scanned(self) -> int:
        return len(self.unclaimed)

    @property
    def complete(self) -> bool:
        return len(self.page) == len(self.unclaimed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "since": self.since,
            "until": self.until,
            "cut_line": self.cut_line,
            "scanned": self.scanned,
            "attempted": len(self.page),
            "complete": self.complete,
            "before_cut_line": [f"{schedule_id}@{slot}" for schedule_id, slot in self.before_cut_line],
            "skipped": dict(self.skipped),
        }


@dataclass(frozen=True)
class RecoveryRun:
    """One operator-requested recovery pass: the plan it scanned and what it did.

    ``plan.complete`` is the honest answer to "was the whole requested window
    attempted" — a bounded page over a wider window reports ``complete=False``
    and advances no watermark, so a partial scan can never be read as a finished
    one. ``decisions`` holds one entry per attempt, in the order they were made.
    """

    plan: RecoveryPlan
    decisions: tuple[Decision, ...] = ()

    @property
    def attempted(self) -> int:
        return len(self.decisions)

    def to_dict(self) -> dict[str, Any]:
        return {**self.plan.to_dict(),
                "results": [decision.to_dict() for decision in self.decisions]}


def _notify_wanted(notify_on: Any, returncode: int) -> bool:
    """Whether ``notify_on`` selects an attempt that ended ``returncode``.

    The relay's runner notifies on *failure* by default; ``always``/``never`` are
    absolute, and an explicit code list notifies on exactly those codes.
    """
    if notify_on is None:
        notify_on = "failure"
    if isinstance(notify_on, (list, tuple, set, frozenset)):
        return int(returncode) in {int(code) for code in notify_on}
    if isinstance(notify_on, bool):
        return notify_on
    text = str(notify_on).strip().lower()
    if text in _NOTIFY_NEVER:
        return False
    if text in _NOTIFY_ALWAYS:
        return True
    if text in _NOTIFY_FAILURE:
        return returncode != 0
    codes = {int(part) for part in re.split(r"[,\s]+", text) if part.strip()}
    return int(returncode) in codes


def job_id_for(intent_id: str) -> str:
    return hashlib.sha256(intent_id.encode()).hexdigest()[:32]


def _reported_tool_readiness(adapter: Mapping[str, Any]) -> Any:
    """The adapter's own readiness record, at the top level or inside ``adherence``.

    ``None`` means the adapter reported nothing — as opposed to a record it did
    report, which may itself carry an ``unknown`` status.
    """
    reported = adapter.get("tool_readiness")
    if reported is None:
        adherence = adapter.get("adherence")
        reported = adherence.get("tool_readiness") if isinstance(adherence, Mapping) else None
    return reported


def tool_readiness_of(adapter: Mapping[str, Any], *, host: str | None, slot: str,
                      checked_at: Any) -> dict[str, Any]:
    """The adapter's own bounded tool-readiness record, or an explicit unknown.

    The tick reports whether the worker tooling on the host it ran on was usable
    — at the top level of its receipt or inside ``adherence``. A receipt that
    reports nothing is ``unknown``, never ``ready``, so an older tick cannot read
    as a healthy toolchain, and the record is bounded and de-secreted here before
    it reaches any receipt, control ref or published document.

    ``host`` is the schedule's *target* — the machine the tick ran on, never the
    controller's own name. A reported record keeps the time its tooling was proven:
    an undated one stays undated rather than being stamped ``checked_at`` (the
    time the *launch* finished), and a ``ready`` proof from some other host reads
    as ``unknown`` for this one. Only a missing record is dated ``checked_at``.
    """
    reported = _reported_tool_readiness(adapter)
    if reported is None:
        return readiness.missing(host=host, slot=slot, checked_at=checked_at)
    clean = readiness.sanitize(reported, host=host, slot=slot)
    if host is not None and clean["host"] != host and not readiness.is_failed(clean):
        return readiness.missing(host=host, slot=slot, checked_at=checked_at,
                                 fault="tool_readiness_host_mismatch")
    return clean


def _notification(receipt: dict[str, Any], policy: Any) -> None:
    requested = receipt["status"] != "deferred" and _notify_wanted(policy, receipt["returncode"])
    receipt.update(notify_requested=requested, queued=requested, delivered=None)
    if requested:
        # The receipt and its outbox item are one write. Never include a
        # command, environment, adapter output or exception text in Git.
        event = {k: receipt[k] for k in ("schedule_id", "canonical_utc_slot", "status",
                                          "returncode", "job_id", "intent_id")}
        event["kind"] = "schedule"
        event["id"] = "schedule-" + job_id_for(f'{receipt["intent_id"]}:{receipt["status"]}')
        receipt["pending_notify"] = event


class ShellLauncher:
    """Run one bounded child in its own process group. Delivery is not a launch step."""

    def __init__(self, *, host: str | None = None, max_in_flight: int = DEFAULT_MAX_IN_FLIGHT,
                 timeout_s: float | None = None,
                 admission_wait_s: float = DEFAULT_ADMISSION_WAIT_S,
                 workdir: str | os.PathLike[str] | None = None,
                 receipts_dir: str | os.PathLike[str] | None = None,
                 host_lock: str | os.PathLike[str] | None = None,
                 clock: Callable[[], datetime] | None = None,
                 popen: Callable[..., subprocess.Popen] = subprocess.Popen) -> None:
        if type(max_in_flight) is not int or not 1 <= max_in_flight <= MAX_IN_FLIGHT:
            raise ControllerRefused(f"max_in_flight must be between 1 and {MAX_IN_FLIGHT}")
        if timeout_s is not None and (not math.isfinite(timeout_s) or timeout_s <= 0):
            raise ControllerRefused("a launch needs a positive timeout_s")
        self.host = host or os.uname().nodename
        self.max_in_flight = int(max_in_flight)
        self.timeout_s = timeout_s
        self.admission_wait_s = float(admission_wait_s)
        self.workdir = Path(workdir).expanduser() if workdir else None
        self.receipts_dir = Path(receipts_dir or os.environ.get(
            "OTTO_CONTROLLER_RECEIPTS",
            str(Path(os.environ.get("TMPDIR", "/tmp")) / "otto-controller-receipts")))
        self.host_lock_path = Path(host_lock or os.environ.get(
            "OTTO_CONTROLLER_HOST_LOCK",
            str(Path(os.environ.get("TMPDIR", "/tmp")) / f"otto-controller-{self.host}.lock")))
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock_guard = threading.Lock()
        self._popen = popen
        self._admission = threading.BoundedSemaphore(self.max_in_flight)
        self._inflight = 0
        self._inflight_peak = 0
        self._lock_handle = None

    # -- host exclusion -------------------------------------------------- #
    def _acquire_host_lock(self) -> bool:
        """One non-blocking exclusive ``flock`` per host; ``False`` means busy."""
        with self._lock_guard:
            return self._try_lock()

    def _try_lock(self) -> bool:
        if self._lock_handle is not None:
            return True
        self.host_lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.host_lock_path, "a+")  # noqa: SIM115 - held for the launcher's life
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._lock_handle = handle
        return True

    def release_host_lock(self) -> None:
        if self._lock_handle is not None:
            try:
                fcntl.flock(self._lock_handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            self._lock_handle.close()
            self._lock_handle = None

    def close(self) -> None:
        self.release_host_lock()

    # -- receipts -------------------------------------------------------- #
    def _now(self) -> datetime:
        return self._clock()

    def _deferred(self, reason: str, spec: ScheduleSpec, key: ScheduleSlotKey,
                  intent_id: str) -> dict[str, Any]:
        return {
            "status": "deferred",
            "returncode": DEFERRED_EXIT_CODE,
            "reason": reason,
            "intent_id": intent_id,
            "schedule_id": spec.schedule_id,
            "canonical_utc_slot": key.canonical_utc_slot,
            "owner": spec.owner,
            "host": self.host,
            "job_id": None,
            "at": _iso(self._now()),
        }

    def _cwd(self, spec: ScheduleSpec) -> Path | None:
        raw = spec.raw.get("cwd") if isinstance(spec.raw, Mapping) else None
        if raw:
            return Path(str(raw)).expanduser()
        return self.workdir

    def _envelope(self, spec: ScheduleSpec, key: ScheduleSlotKey, intent_id: str,
                  job_id: str) -> dict[str, str]:
        """The obligation envelope: the occurrence the child is running for.

        ``OTTO_SLOT_OB`` is the uniqueness key itself, so a child can always name
        the ``(schedule_id, canonical_utc_slot)`` it holds — the relay's own
        variables, kept by name so a cutover changes no wrapper.
        """
        return {
            "OTTO_SCHEDULE": spec.schedule_id,
            "OTTO_OWNER": spec.owner or "",
            "OTTO_SLOT_OB": key.name,
            "OTTO_CONTROLLER_INTENT_ID": intent_id,
            "OTTO_CONTROLLER_SLOT": key.canonical_utc_slot,
            "OTTO_CONTROLLER_JOB_ID": job_id,
            "OTTO_CONTROLLER_HOST": self.host,
        }

    def _write_receipt(self, receipt: Mapping[str, Any]) -> str | None:
        job_id = receipt.get("job_id")
        if not job_id:
            return None
        self.receipts_dir.mkdir(parents=True, exist_ok=True)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", job_id):
            raise ControllerRefused("invalid receipt job id")
        path = self.receipts_dir / f"{job_id}.json"
        tmp = path.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(receipt, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        return str(path)

    def timeout_for(self, spec: ScheduleSpec) -> float:
        timeout = spec.raw.get("timeout_seconds", DEFAULT_LAUNCH_TIMEOUT_S)
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                or not math.isfinite(timeout) or timeout <= 0):
            raise ControllerRefused(f"{spec.schedule_id} needs positive timeout_seconds")
        return min(timeout, self.timeout_s) if self.timeout_s is not None else timeout

    # -- the callable ---------------------------------------------------- #
    def __call__(self, spec: ScheduleSpec, key: ScheduleSlotKey, intent_id: str, *,
                 extra_env: Mapping[str, str] | None = None) -> dict[str, Any]:
        if not spec.command or not spec.command.strip():
            raise ControllerRefused(f"{spec.schedule_id} needs a non-empty command")
        if not self._acquire_host_lock():
            return self._deferred(
                f"host lock {self.host_lock_path} is held by another launcher; nothing ran",
                spec, key, intent_id)
        if not self._admission.acquire(timeout=self.admission_wait_s):
            return self._deferred(
                f"{self.max_in_flight} jobs already in flight on {self.host}; nothing ran",
                spec, key, intent_id)
        self._inflight += 1
        self._inflight_peak = max(self._inflight_peak, self._inflight)
        try:
            return self._run(spec, key, intent_id, extra_env or {})
        finally:
            self._inflight -= 1
            self._admission.release()

    def _run(self, spec: ScheduleSpec, key: ScheduleSlotKey, intent_id: str,
             extra_env: Mapping[str, str]) -> dict[str, Any]:
        job_id = extra_env.get("OTTO_CONTROLLER_JOB_ID") or job_id_for(intent_id)
        timeout = self.timeout_for(spec)
        env = {**os.environ, **self._envelope(spec, key, intent_id, job_id), **extra_env,
               "OTTO_CONTROLLER_TIMEOUT_SECONDS": str(timeout)}
        if "OTTO_CONTROLLER_CONFIRMED_ABSENT" not in extra_env:
            env.pop("OTTO_CONTROLLER_CONFIRMED_ABSENT", None)
        cwd = self._cwd(spec)
        started = self._now()
        stdout = ""
        timed_out = False
        returncode = 127
        spawn_error: str | None = None
        try:
            proc = self._popen(spec.adapter_argv() if spec.adapter else spec.command,
                               shell=not spec.adapter, text=True, errors="replace",
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, env=env,
                               cwd=str(cwd) if cwd else None, start_new_session=True)
        except OSError as exc:
            spawn_error = type(exc).__name__
            returncode = 127
        else:
            try:
                stdout, _ = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                self._kill_group(proc)
                try:
                    stdout, _ = proc.communicate(timeout=30)
                except subprocess.TimeoutExpired:  # pragma: no cover - SIGKILL is not ignorable
                    stdout = ""
            returncode = proc.returncode if proc.returncode is not None else -9
        finished = self._now()
        status = "timeout" if timed_out else ("ok" if returncode == 0 else "failed")
        if timed_out:
            # Even a late 75 after SIGKILL is not no-launch evidence.
            returncode = 124
        elif returncode == DEFERRED_EXIT_CODE:
            status = "deferred"
        adapter = {}
        quiet_intake = False
        if spec.adapter in ("tick", "intake") and not spawn_error:
            try:
                payload = json.loads(stdout or "")
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                adapter = payload
            reported = adapter.get("status")
            adopting = extra_env.get("OTTO_CONTROLLER_ADOPT_ONLY") == "1"
            woke = adapter.get("woke", adapter.get("launched"))
            if adopting:
                # A failed poll/config refusal is not a failed remote job.
                confirmed = (adapter.get("job_id") == job_id and reported == status and woke is False
                             and ((returncode in (0, 3) and adapter.get("adopted") is True)
                                  or (returncode == 4 and adapter.get("outcome") == "absent")
                                  or (spec.adapter == "intake" and returncode == DEFERRED_EXIT_CODE
                                      and adapter.get("intent_id") == intent_id
                                      and adapter.get("adopted") is False
                                      and adapter.get("outcome") == DEFERRED_NO_LAUNCH)))
            elif spec.adapter == "tick":
                confirmed = reported == status and adapter.get("job_id") in (None, job_id)
            else:
                confirmed = ((returncode == 0 and isinstance(woke, bool))
                             or (returncode == 3 and reported == "failed" and woke is True)
                             or (returncode == 4 and reported == "failed" and woke is False
                                 and adapter.get("outcome") == "refused" and adapter.get("job_id") == job_id)
                             or (returncode == DEFERRED_EXIT_CODE and reported == "deferred"
                                 and woke is False))
            # RS4 F3: a deferral is retry authority only when the adapter says
            # so *affirmatively* — an explicit ``woke``/``launched`` of ``False``
            # — and no present launch indicator contradicts it. A bare
            # ``deferred`` (nothing said) and any contradictory pair (one
            # ``False``, one present non-``False``) are unknown outcomes, never a
            # no-launch proof the runner may manufacture from the local intent,
            # return code and clock. The launcher's own host-lock/admission
            # deferrals never reach here: they spawn no child.
            no_launch_proven = (
                woke is False
                and adapter.get("woke", False) is False
                and adapter.get("launched", False) is False
            )
            if (timed_out or not confirmed or reported in ("unknown", "ambiguous")
                    or (status == "deferred" and not no_launch_proven)):
                status, returncode = "unknown", 1
            # A quiet board-wake canary — an ``intake`` pass that neither launched
            # nor adopted a wake, proved quiet and reported no readiness of its
            # own — was never asked about the worker tooling, so it publishes *no*
            # record rather than a manufactured ``unknown``.
            # ``observe.build_liveness`` reads an absent record as "never asked" (a
            # role keeps reading from its launches), where an ``unknown`` row
            # poisons every role the canary covers. Only a settled ``ok``/``deferred``
            # pass counts: an ``unknown``, contradictory or failed-refused ``intake``
            # run (e.g. ``{"status": "deferred", "woke": false, "launched": true}``
            # collapsed above, or ``returncode == 4``/``status == "failed"`` with
            # ``woke=False``) keeps its explicit record, and so do launched or
            # adopted ``intake`` wakes and every ``tick`` schedule.
            quiet_intake = (spec.adapter == "intake"
                            and status in ("ok", "deferred")
                            and no_launch_proven
                            and adapter.get("adopted") is not True
                            and _reported_tool_readiness(adapter) is None)
        receipt: dict[str, Any] = {
            "status": status,
            "returncode": returncode,
            "job_id": job_id,
            "pid": None if spawn_error else proc.pid,
            "intent_id": intent_id,
            "schedule_id": spec.schedule_id,
            "canonical_utc_slot": key.canonical_utc_slot,
            "owner": spec.owner,
            "host": self.host,
            "target_instance": spec.target,
            "woke": adapter.get("woke", adapter.get("launched", False)) is True,
            "adopted": adapter.get("adopted") is True,
            "started_at": _iso(started),
            "finished_at": _iso(finished),
            "duration_s": round((finished - started).total_seconds(), 3),
            "timeout_s": timeout,
            "timed_out": timed_out,
            "tool_readiness": None if quiet_intake else tool_readiness_of(
                adapter, host=spec.target, slot=key.canonical_utc_slot, checked_at=finished),
        }
        if returncode == DEFERRED_EXIT_CODE and adapter.get("outcome") == DEFERRED_NO_LAUNCH:
            receipt["outcome"] = DEFERRED_NO_LAUNCH
        if adapter.get("outcome") in ("refused", "absent") and returncode == 4:
            receipt["outcome"] = adapter["outcome"]
        if adapter.get("reason") in ("lookup_unsupported", "lookup_failed", "submission_unconfirmed",
                                     "operator_confirmed_absent", "fleet_confirmed_absent"):
            receipt["reason"] = adapter["reason"]
        if spawn_error:
            receipt["error"] = spawn_error
        notify_on = spec.raw.get("notify_on") if isinstance(spec.raw, Mapping) else None
        receipt["notify_on"] = notify_on if notify_on is not None else "failure"
        _notification(receipt, receipt["notify_on"])
        path = self._write_receipt(receipt)
        if path:
            receipt["receipt_path"] = path
        return receipt

    @staticmethod
    def _kill_group(proc: subprocess.Popen) -> None:
        """Kill the child's whole process group, so no orphan outlives the slot."""
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:  # pragma: no cover - the child is already gone
                pass


class ControllerRunner:
    """One host's controller loop over a set of schedules.

    ``pulse_cmd`` is the pinned Otto subprocess contract; ``launch`` is the
    callable that actually starts a worker. Both are injected, so the runner is
    testable without Otto and without a worker, and the production wiring stays a
    single line in :mod:`otto.controller.__main__`.

    ``fence`` may not be ``None``: an unfenced dispatch path is the failure this
    leaf exists to remove, so it is refused where the runner is built rather than
    where it launches. ``launch`` defaults to a :class:`ShellLauncher`, which is
    the relay's executor contract in one narrow callable.
    """

    def __init__(self, schedules: Iterable[ScheduleSpec | Mapping[str, Any]], fence,
                 pulse_cmd: Sequence[str] | str | None = None, *, mode: str = "shadow",
                 ledger: ShadowLedger | Path | str | None = None, clock=None,
                 launch: Callable[[ScheduleSpec, ScheduleSlotKey, str], Any] | None = None,
                 holder: str | None = None, launcher: "ShellLauncher | None" = None,
                 lease_ttl_s: float = 900.0) -> None:
        if mode not in ("shadow", "live"):
            raise ControllerRefused(f"mode {mode!r} is not shadow or live")
        if fence is None:
            raise ControllerRefused(
                "the controller requires a fence per schedule; an unfenced dispatch "
                "path is refused")
        self.schedules = [s if isinstance(s, ScheduleSpec) else ScheduleSpec.from_mapping(s)
                          for s in schedules]
        self.fence = ReadOnlyFence(fence) if mode == "shadow" else fence
        self.mode = mode
        self.holder = holder or f"controller-{os.uname().nodename}"
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.lease_ttl_s = float(lease_ttl_s)
        if pulse_cmd is None:
            self.pulse_cmd: tuple[str, ...] = tuple(DEFAULT_PULSE_CMD)
        elif isinstance(pulse_cmd, str):
            self.pulse_cmd = (pulse_cmd,)
        else:
            self.pulse_cmd = tuple(pulse_cmd)
        self.ledger = (ledger if isinstance(ledger, ShadowLedger)
                       else ShadowLedger(ledger or Path(os.environ.get(
                           "OTTO_CONTROLLER_LEDGER",
                           str(Path(os.environ.get("TMPDIR", "/tmp")) / "otto-controller-shadow.jsonl")))))
        self.launcher = launcher or ShellLauncher(host=self.holder, clock=self._clock)
        self._launch = launch
        self.production_touch_count = 0
        if self.mode == "live":
            for spec in self.schedules:
                if spec.enabled:
                    if not launch and (not isinstance(spec.command, str) or not spec.command.strip()):
                        raise ControllerRefused(f"{spec.schedule_id} needs a non-empty command")
                    self.launcher.timeout_for(spec)
                    _notify_wanted(spec.raw.get("notify_on"), 0)

    def _pulse(self, window_seconds: int) -> PulseResult:
        """Ask the pinned Otto contract what it sees, over the process boundary."""
        runner = getattr(self, "_pulse_runner", None)
        argv = (*self.pulse_cmd, f"--window-seconds={int(window_seconds)}")
        if callable(runner):
            return _pulse_result(runner(list(argv)))
        try:
            result = subprocess.run(list(argv), capture_output=True, text=True, check=False,
                                    stdin=subprocess.DEVNULL, timeout=10)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return PulseResult(ok=False, detail=f"cannot run pulse: {type(exc).__name__}", argv=argv)
        return _pulse_result(result)

    def bind_pulse_runner(self, runner: Callable[[Sequence[str]], Any] | None) -> None:
        """Inject the subprocess runner for the pulse contract (a test seam).

        The contract is one subprocess call; this is the only thing about it that
        a test cannot stage with a local file, so it is an explicit seam rather
        than an environment variable.
        """
        self._pulse_runner = runner

    # -- the loop -------------------------------------------------------- #
    def run_once(self, now: datetime | str | None = None, *, since: datetime | str | None = None
                 ) -> list[Decision]:
        """Finite replay, defaulting to the last minute. The service never joins a pass."""
        moment = _parse_ts(now) or self._clock()
        start = _parse_ts(since) if since is not None else moment - timedelta(seconds=60)
        if start is None:
            raise ControllerRefused(f"since {since!r} is not an instant")
        pulse = self._pulse(int(max(0.0, (moment - start).total_seconds())))
        if self.mode == "shadow" or not pulse.ok:
            return [self._consider(spec, slot, pulse, moment)
                    for spec in self.schedules for slot in spec.iter_slots(start, moment)]

        # Finite replays may wait, but never queue unbounded work. Serialize
        # successive slots of one schedule and every path to one target.
        decisions: list[Decision] = []
        batch = []
        busy = set()
        with ThreadPoolExecutor(max_workers=self.launcher.max_in_flight) as pool:
            for spec in self.schedules:
                for slot in spec.iter_slots(start, moment):
                    keys = {("schedule", spec.schedule_id)}
                    if spec.target:
                        keys.add(("target", spec.target))
                    if len(batch) == self.launcher.max_in_flight or keys & busy:
                        decisions.extend(job.result() for job in batch)
                        batch.clear()
                        busy.clear()
                    busy.update(keys)
                    batch.append(pool.submit(self._consider, spec, slot, pulse, moment))
            decisions.extend(job.result() for job in batch)
        return decisions

    def _recovery_scan(self, since: datetime | str, now: datetime | str | None,
                       live_jobs: Iterable[str], *, cut_line: datetime | str | None = None,
                       order: str = "newest", selected: Iterable[str] | None = None) -> tuple[
                           datetime, list[tuple[str, ScheduleSpec, Mapping[str, Any] | None]],
                           list[tuple[str, str]], dict[str, int]]:
        """Every due occurrence in ``(since, now]``, classified, in ``order``.

        The scan always reaches the window's time boundary — *only the attempts*
        are bounded by the caller, never the read. An occurrence is left out of
        ``unclaimed`` when it is named in ``live_jobs``
        (``<schedule_id>@<canonical_utc_slot>``), when the fence already holds it
        as spent (``reserved``/``dispatched``/``completed``/``failed``/
        ``ambiguous`` — an unresolved reservation belongs to its holder and is
        never re-tried, and a spent slot is never re-launched), or when it is not
        in ``selected``. ``deferred_no_launch`` carrying its own
        ``no_launch_evidence`` is the one touched row that is retryable, and it
        is retried with that evidence.

        ``cut_line`` — the frozen handoff instant — is absolute: every occurrence
        at or before it is returned untouched in the second list and is never
        scanned for attempts, whatever window the operator asked for. The third
        value counts, by fence state, what the scan deliberately left alone.
        """
        if order not in ("oldest", "newest"):
            raise ControllerRefused(f"unknown recovery order {order!r}")
        moment = _parse_ts(now) or self._clock()
        requested = _parse_ts(since)
        if requested is None:
            raise ControllerRefused(f"since {since!r} is not an instant")
        cut = _parse_ts(cut_line)
        start = max(requested, cut) if cut is not None else requested
        wanted = None if selected is None else set(selected)
        live = set(live_jobs)
        seen = set(live)
        before_cut_line: list[tuple[str, str]] = []
        unclaimed: list[tuple[str, ScheduleSpec, Mapping[str, Any] | None]] = []
        skipped: dict[str, int] = {}
        for spec in self.schedules:
            if wanted is not None and spec.schedule_id not in wanted:
                continue
            if cut is not None:
                before_cut_line.extend((spec.schedule_id, slot)
                                       for slot in spec.due_slots(requested, cut))
            slots = spec.due_slots(start, moment)
            if not slots:
                continue
            fence = self.fence_for(spec.schedule_id)
            for slot in slots:
                key = ScheduleSlotKey(spec.schedule_id, slot)
                if key.name in seen:
                    if key.name in live:
                        skipped["live"] = skipped.get("live", 0) + 1
                    continue
                seen.add(key.name)
                row = fence.reservation(key)
                if row is None:
                    unclaimed.append((slot, spec, None))
                elif row.state == DEFERRED_NO_LAUNCH and row.no_launch_evidence:
                    unclaimed.append((slot, spec, row.no_launch_evidence))
                else:
                    skipped[row.state] = skipped.get(row.state, 0) + 1
        unclaimed.sort(key=lambda item: item[0], reverse=order == "newest")
        return moment, unclaimed, before_cut_line, skipped

    def recovery_plan(self, since: datetime | str, now: datetime | str | None = None, *,
                      live_jobs: Iterable[str] = (), max_slots: int = 10,
                      cut_line: datetime | str | None = None, order: str = "newest",
                      mode: str = "reconcile",
                      selected: Iterable[str] | None = None) -> "RecoveryPlan":
        """The read-only shape of one bounded recovery pass.

        ``unclaimed`` is the whole window (the scan reaches the boundary);
        ``page`` is the bounded attempt set. ``complete`` is true only when every
        unclaimed slot is attempted, so a partial scan reports ``complete=False``
        and advances no completeness watermark.
        """
        return self._recovery_pass(
            since, now, live_jobs, max_slots=max_slots, cut_line=cut_line, order=order,
            mode=mode, selected=selected)[0]

    def _recovery_pass(self, since: datetime | str, now: datetime | str | None,
                       live_jobs: Iterable[str], *, max_slots: int,
                       cut_line: datetime | str | None, order: str, mode: str,
                       selected: Iterable[str] | None) -> tuple[
                           "RecoveryPlan", list[tuple[str, ScheduleSpec, Mapping[str, Any] | None]]]:
        """One scan, both halves of it: the plan and the page it will attempt."""
        if max_slots < 1:
            raise ControllerRefused("max_slots must be at least 1")
        moment, unclaimed, before_cut_line, skipped = self._recovery_scan(
            since, now, live_jobs, cut_line=cut_line, order=order, selected=selected)
        page = unclaimed[:max_slots]
        plan = RecoveryPlan(
            since=_iso(_parse_ts(since)), until=_iso(moment), mode=mode,
            cut_line=_iso(_parse_ts(cut_line)) if cut_line is not None else None,
            unclaimed=tuple((spec.schedule_id, slot) for slot, spec, _e in unclaimed),
            page=tuple((spec.schedule_id, slot) for slot, spec, _e in page),
            before_cut_line=tuple(before_cut_line), skipped=dict(skipped))
        return plan, page

    def reconcile_unclaimed_slots(self, since: datetime | str,
                                  now: datetime | str | None = None, *,
                                  live_jobs: Iterable[str] = (),
                                  max_slots: int = 10) -> list[Decision]:
        """Startup pass: retry the due slots in ``(since, now]`` that nothing holds.

        A slot is left alone when it is named in ``live_jobs``
        (``<schedule_id>@<canonical_utc_slot>``) or the fence records it as spent,
        so a wake in flight across a restart is preserved. Each remaining slot is
        tried once per call; a deferred one carries its recorded
        ``no_launch_evidence``. At most ``max_slots`` are tried, newest first;
        the rest wait for the next cycle, and :meth:`recovery_plan` reports
        whether the window was fully attempted.
        """
        return list(self.run_recovery(since, now, live_jobs=live_jobs,
                                      max_slots=max_slots).decisions)

    def run_recovery(self, since: datetime | str, now: datetime | str | None = None, *,
                     live_jobs: Iterable[str] = (), max_slots: int = 10,
                     cut_line: datetime | str | None = None, order: str = "newest",
                     mode: str = "reconcile",
                     selected: Iterable[str] | None = None) -> "RecoveryRun":
        """One operator-requested recovery pass: scan the window, attempt one page.

        This is the *operator* recovery path, not the ordinary tick. It never
        collapses the window into one owed occurrence: every due occurrence in
        ``(since, now]`` is classified by the shared scan, and ``order`` decides
        which end of the window the bounded page is taken from — ``oldest`` for a
        replay in canonical order, ``newest`` for a reconciliation that retries
        the freshest unclaimed debt first. A pass whose page is smaller than the
        window reports ``complete=False``; nothing here advances a watermark, so
        the next call resumes from what the fence records rather than from local
        state.
        """
        plan, page = self._recovery_pass(since, now, live_jobs, max_slots=max_slots,
                                         cut_line=cut_line, order=order, mode=mode,
                                         selected=selected)
        if not page:
            return RecoveryRun(plan=plan)
        start, moment = _parse_ts(plan.since), _parse_ts(plan.until)
        pulse = self._pulse(int(max(0.0, (moment - start).total_seconds())))
        # Serialized like the startup pass: successive slots of one schedule and
        # every path to one target are attempted one at a time, never in parallel.
        return RecoveryRun(plan=plan, decisions=tuple(
            self._consider(spec, slot, pulse, moment, no_launch_evidence=evidence)
            for slot, spec, evidence in page))

    def fence_for(self, schedule_id: str):
        if self.mode == "shadow":
            # The read-only facade allows bind, but never exposes the writer.
            bind = getattr(self.fence, "bind", None)
            if bind:
                bind(schedule_id)
            return self.fence
        lookup = getattr(self.fence, "fence_for", None)
        return lookup(schedule_id) if lookup else self.fence

    def _consider(self, spec: ScheduleSpec, slot: str, pulse: PulseResult, moment: datetime,
                  *, no_launch_evidence: Mapping[str, Any] | None = None) -> Decision:
        return self.run_slot(spec, slot, pulse, moment, uuid.uuid4().hex,
                             no_launch_evidence=no_launch_evidence)[0]

    def run_slot(self, spec: ScheduleSpec, slot: str, pulse: PulseResult, moment: datetime,
                 intent_id: str, *, no_launch_evidence: Mapping[str, Any] | None = None,
                 extra_env: Mapping[str, str] | None = None) -> tuple[Decision, dict]:
        key = ScheduleSlotKey(spec.schedule_id, slot)
        fence = self.fence_for(spec.schedule_id)
        base = {
            "schedule_id": spec.schedule_id,
            "canonical_utc_slot": key.canonical_utc_slot,
            "observed_at": _iso(moment),
            "mode": self.mode,
            "otto_view": {"ok": pulse.ok, "fingerprint": pulse.fingerprint} if pulse.ok else {
                "ok": False, "detail": pulse.detail},
        }
        if not pulse.ok:
            # A contract that failed tells us nothing about what is due, so the
            # controller records the gap rather than inventing a decision.
            return self._record(Decision(**base, action="unresolved",
                                         reason=f"pulse contract failed: {pulse.detail}",
                                         holder=self.holder)), {}
        current = fence.ownership()
        if current is not None and not current.expired(moment) and current.holder != self.holder:
            return self._record(Decision(**base, action="skip_taken_over",
                                         reason=f"{current.holder} holds generation "
                                                f"{current.generation} until "
                                                f"{current.lease_until_utc}",
                                         holder=current.holder, generation=current.generation)), {}
        if self.mode == "shadow":
            return self._record(self._shadow_decision(spec, key, base, current)), {}
        decision, receipt = self._live_decision(
            spec, key, base, moment, no_launch_evidence, current, fence, intent_id, extra_env)
        return self._record(decision), receipt

    def _shadow_decision(self, spec: ScheduleSpec, key: ScheduleSlotKey,
                         base: Mapping[str, Any], current) -> Decision:
        existing = self.fence.reservation(key)
        if existing is not None and existing.state in SPENT_STATES:
            return Decision(**base, action="skip_spent",
                            reason=f"slot is {existing.state} (holder {existing.holder} @ "
                                   f"{existing.generation})",
                            holder=existing.holder, generation=existing.generation)
        if existing is not None and existing.state == DEFERRED_NO_LAUNCH:
            return Decision(**base, action="defer",
                            reason="slot was deferred with no launch; retry needs its evidence",
                            holder=existing.holder, generation=existing.generation)
        return Decision(**base, action="reserve", reason="slot is free at this generation",
                        holder=self.holder,
                        generation=current.generation if current is not None else None)

    def _live_decision(self, spec: ScheduleSpec, key: ScheduleSlotKey,
                       base: Mapping[str, Any], moment: datetime,
                       no_launch_evidence: Mapping[str, Any] | None,
                       ownership, fence, intent_id: str, extra_env) -> tuple[Decision, dict]:
        ttl = max(self.lease_ttl_s, self.launcher.timeout_for(spec) + FINALIZATION_MARGIN_S)
        try:
            if ownership is None or ownership.holder != self.holder or ownership.expired(moment):
                ownership = fence.take_over(
                    self.holder, ttl_s=ttl,
                    expected_generation=ownership.generation if ownership else 0)
        except ReservationRefused as exc:
            return Decision(**base, action="skip_taken_over", reason=exc.reason,
                            holder=exc.holder, generation=exc.generation), {}
        try:
            fence.reserve_slot(key, self.holder, ownership.generation, intent_id,
                               no_launch_evidence=no_launch_evidence, lease_seconds=ttl)
        except ReservationRefused as exc:
            action = "skip_spent" if exc.state in SPENT_STATES else "refused"
            return Decision(**base, action=action, reason=exc.reason, holder=exc.holder,
                            generation=exc.generation, intent_id=intent_id), {}

        # A reserved slot cannot be replayed, even if the child dies before
        # returning its receipt. An unknown submission is never exit 75.
        try:
            outcome = (self._launch(spec, key, intent_id) if self._launch else
                       self.launcher(spec, key, intent_id, extra_env=extra_env))
            receipt = dict(outcome)
        except Exception as exc:
            receipt = {"status": "unknown", "returncode": 1, "error": type(exc).__name__}
        receipt.pop("receipt_path", None)
        receipt.update(key.to_dict(), intent_id=intent_id)
        receipt.setdefault("job_id", job_id_for(intent_id))
        status = receipt.get("status", "unknown")
        code = receipt.get("returncode", 1)
        evidence = None
        if status in ("unknown", "ambiguous") or (status == "timeout" and spec.target):
            state, action = AMBIGUOUS, "ambiguous"
            receipt.update(status="unknown", returncode=1)
        elif code == DEFERRED_EXIT_CODE:
            state, action = DEFERRED_NO_LAUNCH, "defer"
            receipt["status"] = "deferred"
            evidence = {"intent_id": intent_id, "returncode": code, "at": _iso(self._clock())}
        elif code == 0 and status == "ok":
            state, action = COMPLETED, "reserve"
        else:
            state, action = FAILED, "failed"
        _notification(receipt, spec.raw.get("notify_on"))
        # Outcome and outbox item become durable in the very same final CAS.
        fence.record_outcome(key, self.holder, ownership.generation, state, receipt,
                             no_launch_evidence=evidence, intent_id=intent_id)
        return Decision(**base, action=action, reason=f"launcher outcome {receipt['status']}",
                        holder=self.holder, generation=ownership.generation,
                        intent_id=intent_id), receipt

    def _record(self, decision: Decision) -> Decision:
        # The shadow ledger is written in both modes: it is the parity record a
        # cutover is judged on, and it is never the fence.
        return self.ledger.record(decision)

    # -- parity ---------------------------------------------------------- #
    def parity(self, production: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
        """Diff this run's ledger against the production log."""
        from .shadow import diff_shadow_decisions

        return diff_shadow_decisions(self.ledger.decisions(), production)
