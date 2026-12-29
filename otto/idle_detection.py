"""OTTO-IDLE-1: three-axis session activity, and the durable wake/stop reconciler.

This module answers two questions the retirement loop needs and must never
conflate.

1. *Is this session making material progress, and if not, is the silence
   explained?* :func:`assess_session_activity` keeps three strictly
   orthogonal axes and combines them without ever letting one mask another:

   * **liveness** -- from :mod:`otto.hosts.worker_health` (heartbeat, tool
     call, child/cgroup state). A fresh heartbeat protects live execution
     from termination, but it *never* suppresses ``STALLED_CHATTER``: an
     agent that keeps posting ``STATUS`` chatter with a healthy heartbeat and
     no material output is exactly the failure this detects.
   * **progress** -- role-specific *material* output only: commits, pull
     request opens/updates/merges, ticked cards, completed reviews, resolved
     lead decisions and verified investigation receipts. ``STATUS`` comments
     are never progress. Incomplete telemetry returns ``UNKNOWN``, never zero
     progress.
   * **actionability** -- from :mod:`otto.ready`, open obligations and
     :class:`WaitingDependency` values carrying an explicit ``expires_at``
     and ``recheck_at``. A valid dependency yields ``WAITING_EXTERNAL``; an
     expired one escalates and never grants indefinite immunity.

   The optional ``activity`` header on a ``STATUS`` post
   (:data:`otto.core.board_codec.ACTIVITY_VALUES`) is a self-declaration and one input
   among the three. ``activity: idle`` yields ``IDLE_DECLARED`` for a clean
   drain *only* when the gate is idle and the worker is quiescent;
   ``activity: active`` never suppresses ``STALLED_CHATTER``.

2. *How does the controller survive its own crash mid-stop?*
   :class:`WakeStopReconciler` writes the desired host state and a fresh
   generation to disk with an atomic replace **before** it calls the host
   API, fences every host call by generation and deduplicates logical event
   deliveries, so a trusted actionable event landing after the final idle
   check and before the host finishes stopping is neither lost nor delivered
   twice.

Everything here is pure and deterministic except :class:`WakeStopReconciler`,
which owns one JSON file. Nothing calls a model, spends, polls or reads the
wall clock.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Iterable, Mapping, Sequence

from .core.board_codec import ACTIVITY_IDLE, ACTIVITY_VALUES
from .core.board_vocabulary import ACTIONABLE, INFORMATIONAL
from .hosts.worker_health import HealthState, WorkerHealth
from .ready import IDLE as READY_IDLE, UNKNOWN as READY_UNKNOWN

__all__ = [
    "MATERIAL_OUTPUT_KINDS", "NON_MATERIAL_OUTPUT_KINDS",
    "PRODUCT_OUTPUT_KINDS", "RECORDS_OUTPUT_KINDS", "PROGRESS_OUTPUT_KINDS",
    "ActivityState", "ProgressState", "ProgressSample", "WaitingDependency",
    "ActivityAssessment", "assess_session_activity", "material_delta",
    "records_delta",
    "WakeEvent", "WakeOutcome", "must_wake",
    "ControllerState", "HostAction", "WakeStopReconciler", "ReconcilerError",
    "ActionState", "DesiredState", "HostState", "declare_intent", "reconcile",
    "apply_action", "deliver",
]

# --- Progress axis --------------------------------------------------------

# Real *product* delivery: a Stage-1/Stage-2 merge of non-records work, or a
# required gate turning green. These are the only counters that prove a session
# advanced the product the release exists to ship.
PRODUCT_OUTPUT_KINDS = (
    "stage-1-merges",
    "stage-2-merges",
    "required-gates-green",
)

# *Records* churn: ``astrid-dev``/docs pull requests, ticked cards and status
# posts. It keeps the board tidy but ships no product, so counting it as
# progress is exactly the failure this detector exists to catch -- a busy
# session that looks productive while the product stands still.
RECORDS_OUTPUT_KINDS = (
    "records-pull-requests",
    "docs-pull-requests",
    "astrid-dev-pull-requests",
    "cards-ticked",
    "status-posts",
)

# Role-specific material output, product first. A ``STATUS`` comment, an
# acknowledgement or a heartbeat is *not* on this list and can never count as
# progress. ``PRODUCT_OUTPUT_KINDS``/``RECORDS_OUTPUT_KINDS`` partition it:
# only the product half advances :class:`ProgressState`.
MATERIAL_OUTPUT_KINDS = (
    "commits",
    "pull-request-opens",
    "pull-request-updates",
    "pull-request-merges",
    "reviews-completed",
    "lead-decisions-resolved",
    "investigation-receipts",
) + PRODUCT_OUTPUT_KINDS + RECORDS_OUTPUT_KINDS

#: The material counters that prove product delivery (product + ordinary
#: engineering output); records chatter is deliberately *not* here.
PROGRESS_OUTPUT_KINDS = frozenset(PRODUCT_OUTPUT_KINDS) | frozenset({
    "commits", "pull-request-opens", "pull-request-updates",
    "pull-request-merges", "reviews-completed", "lead-decisions-resolved",
    "investigation-receipts"})

# Chatter and liveness are deliberately excluded: counting them would let a
# session "prove" progress with the very traffic the detector is watching for.
NON_MATERIAL_OUTPUT_KINDS = frozenset({
    "status", "comment", "comments", "ack", "heartbeat", "chatter", "pings"})


class ProgressState:
    """The progress axis' verdict, reported verbatim in the assessment."""

    ADVANCING = "advancing"
    NO_OUTPUT_DELTA = "no-output-delta"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ProgressSample:
    """One role-specific material-output reading at an instant (epoch seconds).

    ``counts`` maps a :data:`MATERIAL_OUTPUT_KINDS` entry to a cumulative
    count. ``telemetry_complete`` is the caller's statement that every counter
    was fully observed; when it is ``False`` the sample cannot support a
    progress verdict and the classifier returns ``UNKNOWN``.
    """

    at: float
    role: str
    counts: Mapping[str, int] = field(default_factory=dict)
    telemetry_complete: bool = True
    source: str = ""

    def __post_init__(self) -> None:
        if isinstance(self.at, bool) or not isinstance(self.at, (int, float)):
            raise ValueError("ProgressSample.at must be a number of epoch seconds")
        if not isinstance(self.role, str) or not self.role:
            raise ValueError("ProgressSample needs a nonempty role")
        if not isinstance(self.telemetry_complete, bool):
            raise ValueError("ProgressSample.telemetry_complete must be a bool")
        if not isinstance(self.counts, Mapping):
            raise ValueError("ProgressSample.counts must be a mapping")
        counts = {}
        for kind, value in self.counts.items():
            if not isinstance(kind, str) or not kind:
                raise ValueError("a material-output kind must be a nonempty string")
            if kind in NON_MATERIAL_OUTPUT_KINDS:
                raise ValueError(
                    f"{kind!r} is not material output; STATUS/chatter never counts")
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(
                    f"material-output count {kind!r} must be a non-negative integer")
            counts[kind] = value
        object.__setattr__(self, "counts", MappingProxyType(counts))

    def total(self) -> int:
        return sum(self.counts.values())


def _delta(before: ProgressSample, after: ProgressSample, kinds) -> int:
    """Counters in ``kinds`` produced between two samples (a reset is zero)."""
    produced = 0
    for kind, value in after.counts.items():
        if kind not in kinds:
            continue
        prior = before.counts.get(kind, 0)
        if value > prior:
            produced += value - prior
    return produced


def material_delta(before: ProgressSample, after: ProgressSample) -> int:
    """*Product* output produced between two samples (a counter reset is zero).

    Only :data:`PROGRESS_OUTPUT_KINDS` count: records churn (ticked cards, docs
    PRs, status posts) is deliberately excluded, so a session cannot "prove"
    progress by tidying the board. Compare :func:`records_delta` for that axis."""
    return _delta(before, after, PROGRESS_OUTPUT_KINDS)


def records_delta(before: ProgressSample, after: ProgressSample) -> int:
    """Records/board chatter produced between two samples (a reset is zero)."""
    return _delta(before, after, RECORDS_OUTPUT_KINDS)


def _progress_view(progress: Sequence[ProgressSample]):
    """Return (state, zero-product intervals, records-only?) or UNKNOWN.

    ``state`` advances only on :func:`material_delta` (product). The zero-run
    counts the trailing intervals with no product output -- the signal a
    ``STALLED_CHATTER`` verdict keys on -- and ``records_only`` is true when
    those silent intervals *did* carry records churn, which is what
    distinguishes a genuinely idle session from one busy on the board."""
    samples = sorted(progress, key=lambda sample: sample.at)
    if not samples or any(not sample.telemetry_complete for sample in samples):
        return ProgressState.UNKNOWN, 0, False
    if len({sample.role for sample in samples}) != 1:
        return ProgressState.UNKNOWN, 0, False
    pairs = list(zip(samples, samples[1:]))
    deltas = [material_delta(a, b) for a, b in pairs]
    zero_run = 0
    records_in_run = 0
    for delta, (a, b) in zip(reversed(deltas), reversed(pairs)):
        if delta != 0:
            break
        zero_run += 1
        records_in_run += records_delta(a, b)
    advancing = bool(deltas) and deltas[-1] > 0
    return ((ProgressState.ADVANCING if advancing else ProgressState.NO_OUTPUT_DELTA),
            zero_run, records_in_run > 0)


# --- Actionability axis ---------------------------------------------------

@dataclass(frozen=True)
class WaitingDependency:
    """One verifiable external dependency the session is waiting on.

    Immunity requires both an explicit ``expires_at`` and an explicit
    ``recheck_at`` no later than it: an unbounded wait is not verifiable and
    therefore never grants ``WAITING_EXTERNAL``. Once ``expires_at`` passes,
    the dependency stops insulating the session and escalates instead.
    """

    ref: str
    kind: str
    expires_at: float
    recheck_at: float

    def __post_init__(self) -> None:
        if not isinstance(self.ref, str) or not self.ref:
            raise ValueError("a waiting dependency needs a nonempty ref")
        if not isinstance(self.kind, str) or not self.kind:
            raise ValueError("a waiting dependency needs a nonempty kind")
        for name in ("expires_at", "recheck_at"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"a waiting dependency needs a numeric {name}")
        if self.recheck_at > self.expires_at:
            raise ValueError("recheck_at must not be later than expires_at")

    def valid(self, now: float) -> bool:
        """True only while the dependency is verifiably unexpired."""
        return now < self.expires_at


# --- Combined assessment --------------------------------------------------

class ActivityState(str, Enum):
    """The combined verdict, one label per experiment the detector serves."""

    ACTIVE = "active"                    # material output inside the window
    QUIET = "quiet"                      # live and silent, the silence explained
    WAITING_EXTERNAL = "waiting-external"  # verifiable external dependency
    IDLE_DECLARED = "idle-declared"      # declared idle, gate idle, worker quiescent
    STALLED_CHATTER = "stalled-chatter"  # scheduled intervals with zero material output
    UNKNOWN = "unknown"                  # missing or non-live telemetry


@dataclass(frozen=True)
class ActivityAssessment:
    """One combined activity verdict with the three axes kept separate."""

    state: ActivityState
    reason: str
    liveness: str
    progress: str
    actionability: str
    advisory: bool = False
    may_terminate: bool = False
    eligible_for_stop: bool = False
    zero_output_intervals: int = 0
    missing: tuple[str, ...] = ()
    next_mover: str = ""
    #: True when the zero-output run carried records/board chatter only: the
    #: session was busy on the board but shipped no product. The distinction
    #: between "quiet" and "busy-but-not-shipping" is the whole point of the
    #: product/records split.
    records_only_chatter: bool = False
    evidence: Mapping[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "state": self.state.value,
            "reason": self.reason,
            "liveness": self.liveness,
            "progress": self.progress,
            "actionability": self.actionability,
            "advisory": self.advisory,
            "may_terminate": self.may_terminate,
            "eligible_for_stop": self.eligible_for_stop,
            "zero_output_intervals": self.zero_output_intervals,
            "missing": list(self.missing),
            "next_mover": self.next_mover,
            "records_only_chatter": self.records_only_chatter,
            "evidence": dict(self.evidence),
        }


def _unknown_health(health: WorkerHealth) -> bool:
    return health.state == HealthState.UNKNOWN


def _task_terminal(health: WorkerHealth) -> bool:
    return health.state == HealthState.IDLE


def _live(health: WorkerHealth) -> bool:
    return health.state in (HealthState.ACTIVE, HealthState.QUIET,
                            HealthState.SUSPECT, HealthState.IDLE)


def assess_session_activity(
    *,
    health: WorkerHealth,
    progress: Sequence[ProgressSample],
    now: float,
    activity_declaration: str | None = None,
    ready: str | None = None,
    waiting: Iterable[WaitingDependency] = (),
    open_obligations: Iterable[str] = (),
    chatter_intervals: int = 3,
) -> ActivityAssessment:
    """Classify one live session from the three axes, strictly orthogonally.

    ``health`` is the liveness verdict from :func:`otto.hosts.worker_health.assess`,
    ``progress`` the ordered material-output samples, ``ready`` the
    :mod:`otto.ready` outcome, and ``activity_declaration`` the parsed
    ``STATUS`` header (validated here against :data:`otto.core.board_codec.ACTIVITY_VALUES`).
    Missing telemetry, an unknown liveness verdict or a non-live session all
    return ``UNKNOWN`` and never authorise a stop.
    """
    if isinstance(chatter_intervals, bool) or not isinstance(chatter_intervals, int) \
            or chatter_intervals < 1:
        raise ValueError("chatter_intervals must be a positive integer")
    if activity_declaration is not None and activity_declaration not in ACTIVITY_VALUES:
        raise ValueError(
            f"activity declaration {activity_declaration!r} is not one of "
            + ", ".join(ACTIVITY_VALUES))

    liveness = health.state.value
    dependencies = tuple(waiting)
    valid_waiting = tuple(dep for dep in dependencies if dep.valid(now))
    expired_waiting = tuple(dep for dep in dependencies if not dep.valid(now))
    obligations = tuple(str(obligation) for obligation in open_obligations if obligation)

    progress_state, zero_run, records_only = _progress_view(progress)

    def build(state, reason, *, actionability, **extra):
        return ActivityAssessment(
            state=state, reason=reason, liveness=liveness,
            progress=progress_state if progress_state != ProgressState.UNKNOWN
            else ProgressState.UNKNOWN,
            actionability=actionability, zero_output_intervals=zero_run,
            records_only_chatter=records_only, **extra)

    # 1. Missing liveness telemetry is unknown, never a guess.
    if _unknown_health(health):
        return build(ActivityState.UNKNOWN,
                     "liveness telemetry is incomplete: " + (health.reason or "unknown"),
                     actionability=READY_UNKNOWN, missing=tuple(health.missing),
                     next_mover=health.next_mover)

    # 2. Missing progress telemetry is unknown, never zero progress.
    if progress_state == ProgressState.UNKNOWN:
        return build(ActivityState.UNKNOWN,
                     "progress telemetry is incomplete or inconsistent; "
                     "a missing reading is never zero progress",
                     actionability=READY_UNKNOWN, missing=("progress-telemetry",))

    actionability = _actionability(ready, valid_waiting, obligations)

    # 3. A non-live child (exited/expired) is not a session to classify.
    if not _live(health):
        return build(ActivityState.UNKNOWN,
                     f"no live session: child is {liveness}",
                     actionability=actionability, next_mover=health.next_mover)

    # 4. A declared idle drains cleanly only with the gate idle and the worker
    #    quiescent; otherwise the declaration is ignored, not honoured.
    if activity_declaration == ACTIVITY_IDLE and ready == READY_IDLE \
            and _task_terminal(health):
        return build(
            ActivityState.IDLE_DECLARED,
            "author declared idle with an idle gate and a quiescent worker: clean drain",
            actionability="idle", eligible_for_stop=True, may_terminate=True,
            next_mover="ordinary drain under the launch policy")

    # 5. Material output inside the window is the strongest signal.
    if progress_state == ProgressState.ADVANCING:
        return build(ActivityState.ACTIVE,
                     "material output produced inside the window",
                     actionability=actionability)

    # 6. A verifiable dependency or an open obligation explains the silence.
    if valid_waiting or obligations:
        detail = ", ".join([dep.ref for dep in valid_waiting] + list(obligations))
        return build(ActivityState.WAITING_EXTERNAL,
                     f"waiting on a verifiable external dependency: {detail}",
                     actionability=actionability,
                     next_mover="the awaited dependency or the recheck deadline")

    # 7. Scheduled intervals with zero *product* output are chatter -- a fresh
    #    heartbeat never masks it, and a terminal task is not chatter. Records
    #    churn is not material delivery: a session whose silent intervals moved
    #    records only (ticked cards, docs PRs, status posts) is stalled chatter
    #    too, flagged at once rather than waiting out the interval count.
    if not _task_terminal(health) and (zero_run >= chatter_intervals or records_only):
        escalated = ""
        if expired_waiting:
            escalated = ("; a dependency has expired ("
                         + ", ".join(dep.ref for dep in expired_waiting)
                         + ") and no longer insulates the session")
        if records_only:
            observed = (f"{zero_run} completed scheduled interval(s) produced records "
                        f"chatter only (no product delivery){escalated}")
        else:
            observed = (f"{zero_run} completed scheduled interval(s) with zero material "
                        f"output{escalated}")
        return build(ActivityState.STALLED_CHATTER, observed,
                     actionability=actionability, advisory=True,
                     next_mover="the lead or chairman: probe the lane and decide")

    # 8. Otherwise the session is live and quiet, and the silence is explained.
    note = ""
    if expired_waiting:
        note = ("; a waiting dependency has expired ("
                + ", ".join(dep.ref for dep in expired_waiting) + ") and needs a recheck")
    if _task_terminal(health):
        note += "; the worker's task is terminal"
    return build(ActivityState.QUIET,
                 "live and silent within tolerance" + note,
                 actionability=actionability, next_mover=health.next_mover)


def _actionability(ready, valid_waiting, obligations) -> str:
    if obligations or valid_waiting:
        return "waiting-external"
    if ready == READY_IDLE:
        return "idle"
    if ready == ACTIONABLE:
        return "actionable"
    return READY_UNKNOWN


# --- Wake events ----------------------------------------------------------

@dataclass(frozen=True)
class WakeEvent:
    """One logical event delivered to the session's intake.

    Only a trusted ``actionable`` event wakes a session; ``STATUS`` chatter is
    ``informational`` and never does.
    """

    logical_id: str
    classification: str = INFORMATIONAL
    trusted: bool = True
    source: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.logical_id, str) or not self.logical_id:
            raise ValueError("a wake event needs a nonempty logical id")
        if self.classification not in (ACTIONABLE, INFORMATIONAL, "filtered"):
            raise ValueError(f"unknown event classification {self.classification!r}")

    @property
    def actionable(self) -> bool:
        return self.trusted and self.classification == ACTIONABLE


@dataclass(frozen=True)
class WakeOutcome:
    """What one delivery did: ``woke`` is true only on the first actionable delivery."""

    logical_id: str
    delivered: bool
    woke: bool


def must_wake(event: WakeEvent) -> bool:
    """A session is woken only by a trusted actionable event, never by STATUS."""
    return event.actionable


# --- Durable controller reconciliation ------------------------------------

class ActionState:
    START = "start"
    STOP = "stop"


class DesiredState:
    RUNNING = "running"
    STOPPED = "stopped"
    ALL = (RUNNING, STOPPED)


class HostState:
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    STARTING = "starting"
    UNKNOWN = "unknown"
    ALL = (RUNNING, STOPPING, STOPPED, STARTING, UNKNOWN)


class ReconcilerError(ValueError):
    """A malformed, stale or unverifiable reconciler operation."""


@dataclass(frozen=True)
class HostAction:
    """One generation-fenced host call the controller is about to make."""

    kind: str
    generation: int
    reason: str = ""

    def __post_init__(self) -> None:
        if self.kind not in (ActionState.START, ActionState.STOP):
            raise ValueError(f"unknown host action {self.kind!r}")
        if isinstance(self.generation, bool) or not isinstance(self.generation, int) \
                or self.generation < 1:
            raise ValueError("a host action needs a positive generation")


@dataclass(frozen=True)
class ControllerState:
    """The durable intent for one host, written before any host call."""

    host: str
    desired: str = DesiredState.RUNNING
    generation: int = 1
    applied_generation: int = 0
    host_state: str = HostState.UNKNOWN
    delivered: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"host": self.host, "desired": self.desired,
                "generation": self.generation,
                "applied_generation": self.applied_generation,
                "host_state": self.host_state, "delivered": list(self.delivered)}

    @classmethod
    def from_dict(cls, data) -> "ControllerState":
        if not isinstance(data, dict):
            raise ReconcilerError("controller state must be an object")
        host = data.get("host")
        if not isinstance(host, str) or not host:
            raise ReconcilerError("controller state needs a nonempty host")
        desired = data.get("desired", DesiredState.RUNNING)
        if desired not in DesiredState.ALL:
            raise ReconcilerError(f"unknown desired state {desired!r}")
        generation = data.get("generation", 1)
        applied = data.get("applied_generation", 0)
        for name, value in (("generation", generation), ("applied_generation", applied)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ReconcilerError(f"controller state {name} must be a non-negative integer")
        if generation < 1:
            raise ReconcilerError("controller state generation must be positive")
        host_state = data.get("host_state", HostState.UNKNOWN)
        if host_state not in HostState.ALL:
            raise ReconcilerError(f"unknown host state {host_state!r}")
        delivered = data.get("delivered", [])
        if not isinstance(delivered, list) or any(
                not isinstance(item, str) or not item for item in delivered):
            raise ReconcilerError("controller state delivered must be a list of ids")
        if len(set(delivered)) != len(delivered):
            raise ReconcilerError("controller state delivered contains duplicates")
        return cls(host=host, desired=desired, generation=generation,
                   applied_generation=applied, host_state=host_state,
                   delivered=tuple(delivered))


def declare_intent(state: ControllerState, *, desired: str) -> ControllerState:
    """Write-ahead a desired state; the generation bumps only on a real change."""
    if desired not in DesiredState.ALL:
        raise ReconcilerError(f"unknown desired state {desired!r}")
    if state.desired == desired:
        return state
    return replace(state, desired=desired, generation=state.generation + 1)


def reconcile(state: ControllerState, *, host_state: str) -> tuple[ControllerState, HostAction | None]:
    """Converge the observed host state to the desired state; return the next action."""
    if host_state not in HostState.ALL:
        raise ReconcilerError(f"unknown host state {host_state!r}")
    current = replace(state, host_state=host_state)
    if current.desired == DesiredState.RUNNING and host_state in (HostState.STOPPED, HostState.STOPPING):
        return (replace(current, host_state=HostState.STARTING),
                HostAction(ActionState.START, current.generation,
                           f"desired running while the host is {host_state}"))
    if current.desired == DesiredState.STOPPED and host_state in (HostState.RUNNING, HostState.STARTING):
        return (replace(current, host_state=HostState.STOPPING),
                HostAction(ActionState.STOP, current.generation,
                           f"desired stopped while the host is {host_state}"))
    return current, None


def apply_action(state: ControllerState, action: HostAction, *, host) -> ControllerState:
    """Refuse a stale action, otherwise call the host and record the generation."""
    if action.generation != state.generation:
        raise ReconcilerError(
            f"stale {action.kind} action at generation {action.generation}; "
            f"current generation is {state.generation}")
    if action.kind == ActionState.START:
        host.start(generation=action.generation)
        return replace(state, host_state=HostState.RUNNING,
                       applied_generation=action.generation)
    host.stop(generation=action.generation)
    return replace(state, host_state=HostState.STOPPING,
                   applied_generation=action.generation)


def deliver(state: ControllerState, event: WakeEvent) -> tuple[ControllerState, WakeOutcome]:
    """Record one logical event; wake exactly once, and idempotently ensure intent."""
    first = event.logical_id not in state.delivered
    if first:
        state = replace(state, delivered=state.delivered + (event.logical_id,))
    if event.actionable:
        state = declare_intent(state, desired=DesiredState.RUNNING)
    return state, WakeOutcome(event.logical_id, first, event.actionable and first)


def _atomic_write(path: Path, text: str) -> None:
    """Durable atomic publication; mirror of the board delivery-state write."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".otto-wakestop-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


class WakeStopReconciler:
    """A durable, generation-fenced desired-state reconciler for one host.

    The controller persists its intent with :meth:`declare` **before** it
    calls any host API, so a crash between the intent and the call cannot lose
    the wake or double-stop the host. On restart it reloads the intent and
    :meth:`observe`s the actual host state to converge. ``delivered`` ids make
    an at-least-once bus replay exactly-once at the logical level.
    """

    def __init__(self, path, host_name: str, host) -> None:
        self.path = Path(path)
        self.host_name = host_name
        self.host = host
        loaded = self.load()
        self.state = loaded if loaded is not None else ControllerState(host=host_name)

    def load(self) -> ControllerState | None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        return ControllerState.from_dict(data)

    def save(self, state: ControllerState) -> None:
        _atomic_write(self.path, json.dumps(state.to_dict(), sort_keys=True))
        self.state = state

    def declare(self, desired: str) -> None:
        """Persist the intent before any host call."""
        self.save(declare_intent(self.state, desired=desired))

    def observe(self, host_state: str) -> HostAction | None:
        """Converge to the observed host state; return the action to apply."""
        state, action = reconcile(self.state, host_state=host_state)
        self.save(state)
        return action

    def note(self, event: WakeEvent) -> WakeOutcome:
        """Record one event delivery durably and return what it did."""
        state, outcome = deliver(self.state, event)
        self.save(state)
        return outcome

    def apply(self, action: HostAction) -> ControllerState:
        """Apply a fenced action against the real host (raises when stale)."""
        self.save(apply_action(self.state, action, host=self.host))
        return self.state
