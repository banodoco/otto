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

import json
import os
import re
import subprocess
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from .cas import ControllerRefused, canonical_utc_slot
from .fence import (
    AMBIGUOUS,
    COMPLETED,
    DEFERRED_NO_LAUNCH,
    DISPATCHED,
    RESERVED,
    SPENT_STATES,
    GitCasScheduleFence,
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
    "DEFERRED_EXIT_CODE",
]

#: The launcher's "the host lock is busy; nothing ran" exit code, matching the
#: relay's ``DEFERRED_EXIT_CODE``. Nothing else may be read as a deferral.
DEFERRED_EXIT_CODE = 75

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
                start = end = int(part)
            allowed.update(range(start, end + 1, step))
        if not allowed or min(allowed) < low or max(allowed) > high:
            raise ControllerRefused(f"cron field {field_text!r} is out of range")
        return allowed

    minutes = values(fields[0], 0, 59)
    hours = values(fields[1], 0, 23)
    days = values(fields[2], 1, 31)
    months = values(fields[3], 1, 12)
    weekdays_field = fields[4]
    weekdays: set[int] = set()
    for part in weekdays_field.split(","):
        name = part.strip().lower()
        if name.isdigit():
            weekdays.add(int(name) % 7)
        elif name[:3] in _WEEKDAYS:
            weekdays.add(_WEEKDAYS.index(name[:3]))
        else:
            weekdays.update(values(part, 0, 6))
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
            anchor_at = anchor_at.replace(second=0, microsecond=0)
            if anchor_at > after:
                return anchor_at
            elapsed = (after - anchor_at).total_seconds()
            steps = int(elapsed // seconds) + 1
            return anchor_at + timedelta(seconds=steps * seconds)
    minute_aligned = after.replace(second=0, microsecond=0)
    phase = minute_aligned.minute * 60 + minute_aligned.hour * 3600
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
            last_run_at=data.get("last_run_at"),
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
        if not self.enabled:
            return []
        slots: list[str] = []
        if self.kind == "once":
            at = _parse_ts(self.schedule)
            if at is not None and since < at <= until:
                slots.append(canonical_utc_slot(at))
            return slots
        if self.kind == "interval":
            seconds = _duration_seconds(self.schedule)
            moment = _interval_next(seconds, since, self.last_run_at)
            while moment <= until:
                slots.append(canonical_utc_slot(moment))
                moment += timedelta(seconds=seconds)
            return slots
        if self.kind in ("cron", "weekly"):
            expression = self.schedule
            if self.kind == "weekly" and not str(expression).strip().startswith(("*", "0", "1", "2", "3", "4", "5", "6")):
                expression = _weekly_expression(str(expression))
            moment = _cron_next(str(expression), since)
            while moment is not None and moment <= until:
                slots.append(canonical_utc_slot(moment))
                moment = _cron_next(str(expression), moment)
            return slots
        raise ControllerRefused(f"schedule {self.schedule_id} has unknown kind {self.kind!r}")

    def next_slot(self, now: datetime) -> str | None:
        """The next slot at or after ``now`` — the one a live pass would reserve."""
        slots = self.due_slots(now - timedelta(seconds=1), now + timedelta(days=366))
        return slots[0] if slots else None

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
    return f"{minute} {hour} * * {_WEEKDAYS.index(day)}"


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
        payload = json.loads(stdout or "{}")
    except ValueError as exc:
        return PulseResult(ok=False, returncode=returncode,
                           detail=f"pulse output is not JSON: {exc}")
    return PulseResult(ok=True, payload=payload if isinstance(payload, Mapping) else {},
                       returncode=returncode)


@dataclass(frozen=True)
class LaunchResult:
    """What the launcher did. ``deferred`` is only ever exit 75."""

    status: str
    returncode: int
    receipt: Mapping[str, Any] = field(default_factory=dict)

    @property
    def deferred(self) -> bool:
        return self.returncode == DEFERRED_EXIT_CODE


class ControllerRunner:
    """One host's controller loop over a set of schedules.

    ``pulse_cmd`` is the pinned Otto subprocess contract; ``launch`` is the
    callable that actually starts a worker. Both are injected, so the runner is
    testable without Otto and without a worker, and the production wiring stays a
    single line in :mod:`otto.controller.__main__`.
    """

    def __init__(self, schedules: Iterable[ScheduleSpec | Mapping[str, Any]], fence,
                 pulse_cmd: Sequence[str] | str | None = None, *, mode: str = "shadow",
                 ledger: ShadowLedger | Path | str | None = None, clock=None,
                 launch: Callable[[ScheduleSpec, ScheduleSlotKey, str], Any] | None = None,
                 holder: str | None = None) -> None:
        if mode not in ("shadow", "live"):
            raise ControllerRefused(f"mode {mode!r} is not shadow or live")
        self.schedules = [s if isinstance(s, ScheduleSpec) else ScheduleSpec.from_mapping(s)
                          for s in schedules]
        self.fence = ReadOnlyFence(fence) if mode == "shadow" else fence
        self.mode = mode
        self.holder = holder or f"controller-{os.uname().nodename}"
        self._clock = clock or (lambda: datetime.now(timezone.utc))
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
        self._launch = launch or self._default_launch
        self.production_touch_count = 0

    # -- injection points ------------------------------------------------ #
    def _default_launch(self, spec: ScheduleSpec, key: ScheduleSlotKey, intent_id: str) -> Any:
        """The real launcher: the schedule's own command, run as the worker's host would.

        A schedule with no command is a bookkeeping-only slot and reports ``ok``
        without starting anything, which is what the ``notify``-style schedules in
        the relay's default set are.
        """
        if not spec.command:
            return {"status": "ok", "returncode": 0, "summary": "no command; slot recorded"}
        env = {**os.environ, "OTTO_CONTROLLER_INTENT_ID": intent_id,
               "OTTO_CONTROLLER_SLOT": key.canonical_utc_slot}
        result = subprocess.run(spec.command, shell=True, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, env=env, check=False)
        return {"status": "ok" if result.returncode == 0 else "failed",
                "returncode": result.returncode,
                "stdout": result.stdout[-4000:], "stderr": result.stderr[-4000:]}

    def _pulse(self, window_seconds: int) -> PulseResult:
        """Ask the pinned Otto contract what it sees, over the process boundary."""
        runner = getattr(self, "_pulse_runner", None)
        argv = (*self.pulse_cmd, f"--window-seconds={int(window_seconds)}")
        if callable(runner):
            return _pulse_result(runner(list(argv)))
        try:
            result = subprocess.run(list(argv), capture_output=True, text=True, check=False,
                                    stdin=subprocess.DEVNULL)
        except OSError as exc:
            return PulseResult(ok=False, returncode=None,
                               detail=f"cannot run {argv[0]}: {exc}", argv=self.pulse_cmd)
        if result.returncode != 0:
            return PulseResult(ok=False, returncode=result.returncode,
                               detail=(result.stderr or "")[-500:], argv=self.pulse_cmd)
        try:
            payload = json.loads(result.stdout or "{}")
        except ValueError as exc:
            return PulseResult(ok=False, returncode=result.returncode,
                               detail=f"pulse output is not JSON: {exc}", argv=self.pulse_cmd)
        return PulseResult(ok=True, payload=payload if isinstance(payload, Mapping) else {},
                           returncode=result.returncode, argv=self.pulse_cmd)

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
        """One pass over every schedule. ``since`` replays a window; otherwise ``now``.

        Returns the decisions in evaluation order. In ``shadow`` mode nothing
        outside the ledger is written; in ``live`` mode each due slot goes through
        the fence before its launch.
        """
        moment = _parse_ts(now) or self._clock()
        start = _parse_ts(since) or moment
        pulse = self._pulse(int(max(0.0, (moment - start).total_seconds())))
        decisions: list[Decision] = []
        for spec in self.schedules:
            for slot in spec.due_slots(start, moment):
                decisions.append(self._consider(spec, slot, pulse, moment))
        return decisions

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
        the rest wait for the next cycle.
        """
        moment = _parse_ts(now) or self._clock()
        start = _parse_ts(since)
        if start is None:
            raise ControllerRefused(f"since {since!r} is not an instant")
        if max_slots < 1:
            raise ControllerRefused("max_slots must be at least 1")
        seen = set(live_jobs)
        unclaimed: list[tuple[str, ScheduleSpec, Mapping[str, Any] | None]] = []
        for spec in self.schedules:
            slots = spec.due_slots(start, moment)
            if not slots:
                continue
            self._bind(spec.schedule_id)
            for slot in slots:
                key = ScheduleSlotKey(spec.schedule_id, slot)
                if key.name in seen:
                    continue
                seen.add(key.name)
                row = self.fence.reservation(key)
                if row is None:
                    unclaimed.append((slot, spec, None))
                elif row.state == DEFERRED_NO_LAUNCH:
                    unclaimed.append((slot, spec, row.no_launch_evidence))
        if not unclaimed:
            return []
        unclaimed.sort(key=lambda item: item[0], reverse=True)
        pulse = self._pulse(int(max(0.0, (moment - start).total_seconds())))
        return [self._consider(spec, slot, pulse, moment, no_launch_evidence=evidence)
                for slot, spec, evidence in unclaimed[:max_slots]]

    def _bind(self, schedule_id: str) -> None:
        # A group of per-schedule fences: ownership is local to a schedule's
        # ref, so the right ref must be selected before it is read.
        bind = getattr(self.fence, "bind", None)
        if callable(bind):
            bind(schedule_id)

    def _consider(self, spec: ScheduleSpec, slot: str, pulse: PulseResult, moment: datetime,
                  *, no_launch_evidence: Mapping[str, Any] | None = None) -> Decision:
        key = ScheduleSlotKey(spec.schedule_id, slot)
        self._bind(spec.schedule_id)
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
                                         holder=self.holder))
        current = self.fence.ownership()
        if current is not None and not current.expired(moment) and current.holder != self.holder:
            return self._record(Decision(**base, action="skip_taken_over",
                                         reason=f"{current.holder} holds generation "
                                                f"{current.generation} until "
                                                f"{current.lease_until_utc}",
                                         holder=current.holder, generation=current.generation))
        if self.mode == "shadow":
            # Observe-only: read the ref, decide, write nothing durable.
            return self._record(self._shadow_decision(spec, key, base, moment))
        return self._record(self._live_decision(spec, key, base, moment, no_launch_evidence))

    def _shadow_decision(self, spec: ScheduleSpec, key: ScheduleSlotKey,
                         base: Mapping[str, Any], moment: datetime) -> Decision:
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
                        holder=self.holder, generation=(
                            self.fence.ownership().generation if self.fence.ownership() else None))

    def _live_decision(self, spec: ScheduleSpec, key: ScheduleSlotKey,
                       base: Mapping[str, Any], moment: datetime,
                       no_launch_evidence: Mapping[str, Any] | None) -> Decision:
        ownership = self.fence.ownership()
        if ownership is None:
            ownership = self.fence.claim_ownership(self.holder, expected_generation=0, ttl_s=900)
        intent_id = uuid.uuid4().hex
        try:
            self.fence.reserve_slot(key, self.holder, ownership.generation, intent_id,
                                    no_launch_evidence=no_launch_evidence)
        except ReservationRefused as exc:
            action = "skip_spent" if exc.state in SPENT_STATES else "refused"
            return Decision(**base, action=action, reason=exc.reason, holder=exc.holder,
                            generation=exc.generation, intent_id=intent_id)
        # Reservation is durable *before* the launch: from here on the slot is
        # spent, so no crash can produce a second launch of it.
        try:
            outcome = self._launch(spec, key, intent_id)
        except BaseException as exc:  # noqa: BLE001 - a launcher that dies leaves an unknown outcome
            self.fence.mark_ambiguous(key, self.holder, ownership.generation,
                                      receipt={"error": f"{type(exc).__name__}: {exc}",
                                               "intent_id": intent_id})
            return Decision(**base, action="ambiguous",
                            reason=f"launcher raised after reservation: {type(exc).__name__}",
                            holder=self.holder, generation=ownership.generation,
                            intent_id=intent_id)
        receipt = dict(outcome) if isinstance(outcome, Mapping) else {"value": outcome}
        receipt.setdefault("intent_id", intent_id)
        if receipt.get("returncode") == DEFERRED_EXIT_CODE:
            evidence = {"reason": "launcher reported the host lock busy (exit 75)",
                        "intent_id": intent_id, "returncode": DEFERRED_EXIT_CODE,
                        "at": _iso(moment)}
            self.fence.record_outcome(key, self.holder, ownership.generation,
                                      DEFERRED_NO_LAUNCH, receipt,
                                      no_launch_evidence=evidence)
            return Decision(**base, action="defer",
                            reason="exit 75 with no_launch_evidence; slot may be re-armed",
                            holder=self.holder, generation=ownership.generation,
                            intent_id=intent_id)
        self.fence.record_dispatch(key, self.holder, ownership.generation, receipt)
        status = str(receipt.get("status") or "ok")
        state = COMPLETED if status == "ok" else AMBIGUOUS if status == "unknown" else DISPATCHED
        self.fence.record_outcome(key, self.holder, ownership.generation, state, receipt)
        return Decision(**base, action=("reserve" if state == COMPLETED else state),
                        reason=f"launched; outcome {status}",
                        holder=self.holder, generation=ownership.generation,
                        intent_id=intent_id)

    def _record(self, decision: Decision) -> Decision:
        # The shadow ledger is written in both modes: it is the parity record a
        # cutover is judged on, and it is never the fence.
        return self.ledger.record(decision)

    # -- parity ---------------------------------------------------------- #
    def parity(self, production: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
        """Diff this run's ledger against the production log."""
        from .shadow import diff_shadow_decisions

        return diff_shadow_decisions(self.ledger.decisions(), production)
