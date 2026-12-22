"""Explain managed-worker health from independent observations (RT-1).

This module answers one question for the managed-worker retirement policy:
*given the independent, timestamped observations we hold about one worker,
is it alive and working, quietly waiting, stalled, or actually gone?* It is
the observation layer only. It never issues a stop; it reports the health
state, the evidence behind it, and whether that evidence on its own could
authorise a termination.

Design rules, taken from the retirement decision table
(``dev/releases/managed-workers/retirement.md``):

* Observations are *independent* and *timestamped*. Each carries the source
  that produced it and the clock time at which it was read, so a replay is
  reproducible with a controlled clock and never reads the wall clock itself.
* Missing telemetry is *unknown*: never "healthy" and never "dead".
* A single missing heartbeat is not evidence of a stop. Suspicion needs
  repeated misses *and* stale progress, and even then it only authorises a
  probe, never a kill.
* A quiet live child, a long tool call and a declared role wait all preserve
  the worker until its authorised deadline.
* Conflicting independent observations are unknown, never a guess.

The classifier is pure: :func:`assess` takes the observation set and an
explicit ``now``. :class:`HealthMonitor` binds a clock and an observation
list, and :func:`replay` walks a timeline deterministically.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Iterator, Mapping, Protocol, Sequence


class Source:
    """Independent observation sources. Each is read on its own."""

    CHILD = "child-process"
    HEARTBEAT = "controller-heartbeat"
    TOOL = "tool-activity"
    ROLE_WAIT = "role-wait"
    LOG = "log-progress"
    WRITER = "writer-progress"
    TASK = "task-state"
    PROVIDER = "provider-status"
    DEADLINE = "cancellation-deadline"

    ALL = (CHILD, HEARTBEAT, TOOL, ROLE_WAIT, LOG, WRITER, TASK, PROVIDER, DEADLINE)


class Child:
    RUNNING = "running"
    EXITED = "exited"
    ABSENT = "absent"


class Tool:
    IN_PROGRESS = "in-progress"
    IDLE = "idle"


class RoleWait:
    WAITING = "waiting"
    NONE = "none"


class Log:
    PRESENT = "present"
    MISSING = "missing"


class Writer:
    WRITING = "writing"
    STALLED = "stalled"


class Task:
    RUNNING = "running"
    FINISHED = "finished"
    CANCELLED = "cancelled"


class Provider:
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


class Deadline:
    AUTHORIZED = "authorized"
    UNAUTHORIZED = "unauthorized"


class HealthState(str, Enum):
    """The retirement policy's health vocabulary, plus a fresh-work state."""

    ACTIVE = "active"      # fresh, independent evidence of live work
    QUIET = "quiet"        # live but silent, and the silence is explained
    SUSPECT = "suspect"    # missed heartbeats with stale progress; probe only
    IDLE = "idle"          # task terminal, child still running beyond grace
    EXPIRED = "expired"    # authorised absolute deadline reached
    EXITED = "exited"      # child process confirmed gone
    UNKNOWN = "unknown"    # incomplete or conflicting evidence


@dataclass(frozen=True)
class HealthThresholds:
    """Numbers from the retirement policy's fake-clock rehearsal.

    The policy fixes a 30-second heartbeat, suspicion after three misses with
    no other progress, a two-minute idle grace and a ten-minute cancellation
    deadline. Live pools select their own thresholds from measured workload
    durations; these accelerate testing and are the defaults here.
    """

    heartbeat_interval: float = 30.0
    suspicion_misses: int = 3
    idle_grace: float = 120.0
    cancellation_deadline: float = 600.0
    log_stale_after: float = 60.0


DEFAULT_THRESHOLDS = HealthThresholds()


class Clock(Protocol):
    """Anything that can report epoch seconds."""

    def now(self) -> float: ...


class SystemClock:
    """Wall clock used outside tests."""

    def now(self) -> float:
        return time.time()


class ManualClock:
    """Controlled clock for deterministic replay.

    Time only moves when the test moves it, so a replay of timestamped
    observations reproduces exactly and never depends on wall-clock drift.
    """

    def __init__(self, start: float = 0.0) -> None:
        self._now = float(start)

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        self._now += float(seconds)
        return self._now

    def set(self, when: float) -> float:
        self._now = float(when)
        return self._now


@dataclass(frozen=True)
class Observation:
    """One independent, timestamped reading about a worker.

    ``source`` names the independent producer, ``at`` is the clock time the
    reading was taken, ``state`` is the source-specific verdict, and
    ``event_at`` (when relevant) is the time of the underlying event the
    reading describes -- for example the last heartbeat or checkpoint write.
    """

    source: str
    at: float
    state: str
    event_at: float | None = None
    detail: str = ""

    def event_time(self) -> float:
        return self.at if self.event_at is None else self.event_at


@dataclass(frozen=True)
class WorkerHealth:
    """An explained health verdict for one worker.

    ``may_terminate`` is deliberately narrow: it is true only for a confirmed
    idle resource beyond grace, or an absolute deadline reached under explicit
    launch terms. It is never true for quiet, suspect, unknown or exited
    evidence. ``missing`` lists the independent sources the verdict needed but
    did not have; ``evidence`` maps each source to its age in seconds.
    """

    state: HealthState
    reason: str
    next_mover: str = ""
    may_terminate: bool = False
    evidence: Mapping[str, float] = field(default_factory=dict)
    missing: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "state": self.state.value,
            "reason": self.reason,
            "next_mover": self.next_mover,
            "may_terminate": self.may_terminate,
            "evidence": dict(self.evidence),
            "missing": list(self.missing),
            "notes": list(self.notes),
        }


def _unknown(reason: str, *, evidence: Mapping[str, float],
             missing: Sequence[str] = (), notes: Sequence[str] = ()) -> WorkerHealth:
    return WorkerHealth(HealthState.UNKNOWN, reason=reason, evidence=evidence,
                        missing=tuple(missing), notes=tuple(notes))


def _latest_per_source(observations: Iterable[Observation], now: float):
    """Return (latest observation per source, observations dated after now).

    An observation dated after the assessment clock is not evidence yet; the
    caller must not let a future reading influence a past verdict.
    """
    latest: dict[str, Observation] = {}
    future: list[Observation] = []
    for obs in observations:
        if obs.at > now:
            future.append(obs)
            continue
        current = latest.get(obs.source)
        if current is None or obs.at >= current.at:
            latest[obs.source] = obs
    return latest, future


def _ages(latest: Mapping[str, Observation], now: float) -> dict[str, float]:
    return {source: round(now - obs.event_time(), 6) for source, obs in latest.items()}


def _missed_heartbeats(heartbeat: Observation, now: float,
                       thresholds: HealthThresholds) -> int:
    elapsed = now - heartbeat.event_time()
    if elapsed <= 0:
        return 0
    return int(elapsed // thresholds.heartbeat_interval)


def _fresh_progress(now: float, latest: Mapping[str, Observation],
                    thresholds: HealthThresholds):
    """Return (age, source) of the freshest advancing progress, or None.

    A missing log or a stalled writer is not progress. A repeated log line
    does not advance ``event_at``, so it is not progress either.
    """
    best = None
    for source in (Source.LOG, Source.WRITER):
        obs = latest.get(source)
        if obs is None or obs.state in (Log.MISSING, Writer.STALLED):
            continue
        age = now - obs.event_time()
        if age <= thresholds.log_stale_after and (best is None or age < best[0]):
            best = (age, source)
    return best


def assess(observations: Iterable[Observation], *, now: float,
           thresholds: HealthThresholds = DEFAULT_THRESHOLDS) -> WorkerHealth:
    """Classify one worker from its independent observations at ``now``.

    The function is pure and deterministic: it never reads the wall clock and
    never issues a stop. It returns the first matching state in the policy's
    precedence order and explains it.
    """
    latest, future = _latest_per_source(observations, now)
    evidence = _ages(latest, now)

    if future:
        return _unknown(
            "an observation is dated after the assessment clock",
            evidence=evidence,
            notes=(f"{len(future)} future-dated observation(s) ignored",),
        )

    child = latest.get(Source.CHILD)
    if child is None:
        return _unknown(
            "no child-process observation; a live child cannot be told from an exit",
            evidence=evidence,
            missing=(Source.CHILD,),
        )
    if child.state == Child.EXITED:
        return WorkerHealth(
            HealthState.EXITED,
            reason="child process has exited",
            next_mover="the retirement policy: verify exit, backups and receipts",
            evidence=evidence,
        )
    if child.state != Child.RUNNING:
        return _unknown(
            f"child state {child.state!r} is not a confirmed liveness signal",
            evidence=evidence,
        )

    # Conflicting independent observations are unknown, never a guess.
    provider = latest.get(Source.PROVIDER)
    if provider is not None and provider.state == Provider.STOPPED:
        return _unknown(
            "child reports running but the provider reports stopped",
            evidence=evidence,
            notes=("conflicting independent observations",),
        )

    # An explicit provider UNAVAILABLE/UNKNOWN is not a clean status: liveness
    # is unproven, so nothing may be terminated on this evidence.  It is checked
    # before any terminal-task eligibility.
    if provider is not None and provider.state in (Provider.UNAVAILABLE, Provider.UNKNOWN):
        return _unknown(
            f"provider reports {provider.state}; liveness is unproven",
            evidence=evidence,
            notes=("a provider that cannot be read authorises no stop",),
        )

    # Missing log evidence is incomplete evidence: it is checked before any
    # terminal-task eligibility so a terminal task cannot authorise a stop while
    # the evidence behind it is missing.
    log = latest.get(Source.LOG)
    if log is not None and log.state == Log.MISSING:
        return _unknown(
            "log evidence is missing",
            evidence=evidence,
            missing=(Source.LOG,),
        )

    # Absolute deadline: only explicit launch terms permit a stop.
    deadline = latest.get(Source.DEADLINE)
    if deadline is not None and deadline.event_at is not None and now >= deadline.event_at:
        if deadline.state == Deadline.AUTHORIZED:
            return WorkerHealth(
                HealthState.EXPIRED,
                reason="absolute cancellation deadline reached under explicit launch terms",
                next_mover="the independent expiry handler",
                may_terminate=True,
                evidence=evidence,
            )
        return _unknown(
            "absolute cancellation deadline passed but no launch authorisation is recorded",
            evidence=evidence,
            notes=("a worker cannot authorise its own cancellation",),
        )

    # A declared wait preserves the worker until its authorised deadline.
    role_wait = latest.get(Source.ROLE_WAIT)
    if role_wait is not None and role_wait.state == RoleWait.WAITING:
        return WorkerHealth(
            HealthState.QUIET,
            reason="child is live and waiting on a role or handoff",
            next_mover="the awaited role",
            evidence=evidence,
        )

    # A tool call still running is work, not silence.
    tool = latest.get(Source.TOOL)
    if tool is not None and tool.state == Tool.IN_PROGRESS:
        return WorkerHealth(
            HealthState.QUIET,
            reason="child is live with a tool call in progress",
            next_mover="the running tool",
            evidence=evidence,
        )

    task = latest.get(Source.TASK)
    if task is not None and task.state in (Task.FINISHED, Task.CANCELLED):
        idle_for = now - task.event_time()
        if idle_for >= thresholds.idle_grace:
            return WorkerHealth(
                HealthState.IDLE,
                reason="task is terminal and the child is still running beyond idle grace",
                next_mover="ordinary drain under the launch policy",
                may_terminate=True,
                evidence=evidence,
            )
        return WorkerHealth(
            HealthState.QUIET,
            reason="task is terminal; the child is draining within grace",
            next_mover="the child's own shutdown",
            evidence=evidence,
        )

    heartbeat = latest.get(Source.HEARTBEAT)
    if heartbeat is None:
        return _unknown(
            "no controller heartbeat observation; silence cannot be told from a stall",
            evidence=evidence,
            missing=(Source.HEARTBEAT,),
        )

    missed = _missed_heartbeats(heartbeat, now, thresholds)
    if missed == 0:
        return WorkerHealth(
            HealthState.ACTIVE,
            reason="fresh controller heartbeat",
            evidence=evidence,
        )
    if missed < thresholds.suspicion_misses:
        return WorkerHealth(
            HealthState.QUIET,
            reason=f"{missed} missed heartbeat(s) within tolerance; child is live",
            evidence=evidence,
        )

    progress = _fresh_progress(now, latest, thresholds)
    if progress is not None:
        _, source = progress
        return WorkerHealth(
            HealthState.QUIET,
            reason=f"heartbeats stale but {source} progress is fresh",
            next_mover="the child's own progress",
            evidence=evidence,
        )

    if Source.LOG not in latest and Source.WRITER not in latest:
        return _unknown(
            "heartbeats are stale and no progress source is present",
            evidence=evidence,
            missing=(Source.LOG, Source.WRITER),
        )

    notes = ()
    writer = latest.get(Source.WRITER)
    if writer is not None and writer.state == Writer.STALLED:
        notes = ("writer progress has stopped while the child is alive",)
    return WorkerHealth(
        HealthState.SUSPECT,
        reason="missed heartbeats with stale progress; probe the exact host and provider",
        next_mover="a probe of the exact host and provider, then a recovery decision",
        evidence=evidence,
        notes=notes,
    )


class HealthMonitor:
    """Accumulate independent observations and assess them against a clock."""

    def __init__(self, *, clock: Clock | None = None,
                 thresholds: HealthThresholds | None = None) -> None:
        self.clock = clock if clock is not None else SystemClock()
        self.thresholds = thresholds if thresholds is not None else DEFAULT_THRESHOLDS
        self._observations: list[Observation] = []

    def observe(self, observation: Observation) -> Observation:
        self._observations.append(observation)
        return observation

    def observations(self) -> tuple[Observation, ...]:
        return tuple(self._observations)

    def assess(self, now: float | None = None) -> WorkerHealth:
        when = self.clock.now() if now is None else now
        return assess(self._observations, now=when, thresholds=self.thresholds)


def replay(timeline: Iterable[Observation], *, thresholds: HealthThresholds | None = None,
           at: float | None = None) -> Iterator[tuple[float, WorkerHealth]]:
    """Replay a timeline of observations deterministically.

    Yields ``(now, verdict)`` after each observation in timestamp order, with
    ``now`` taken from the observation itself, so no wall clock is consulted.
    An optional final ``at`` appends one more assessment at that time.
    """
    resolved = thresholds if thresholds is not None else DEFAULT_THRESHOLDS
    ordered = sorted(timeline, key=lambda obs: obs.at)
    for index, obs in enumerate(ordered):
        window = ordered[: index + 1]
        yield obs.at, assess(window, now=obs.at, thresholds=resolved)
    if at is not None:
        yield at, assess(ordered, now=at, thresholds=resolved)


__all__ = [
    "Child", "Clock", "Deadline", "DEFAULT_THRESHOLDS", "HealthMonitor",
    "HealthState", "HealthThresholds", "Log", "ManualClock", "Observation",
    "Provider", "RoleWait", "Source", "SystemClock", "Task", "Tool",
    "WorkerHealth", "Writer", "assess", "replay",
]
