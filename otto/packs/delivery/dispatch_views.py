"""Flow, pulse and readiness projections over one dispatch snapshot (TD-4).

Every view consumes the TD-7 ``DispatchSnapshot`` plus an injected window
and clock; none re-reads boards, cards or capacity stores, and none parses
another command's printed lines. Health input arrives only through the
``HealthPort`` seam in ``otto/dispatch_ports.py`` (HB-4 calculation stays
uniformly there). Flags are typed ``Signal`` values with one owner and one
clearing action each; TD-6b routes them into role queues later.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from .dispatch_ports import HealthObservation, health_observation_from_report
from .dispatch_types import (
    ActorKey, EventRef, Finding, Signal, canonical_scope, frozen, utc,
)

DEFAULT_WINDOW_SECONDS = 3 * 3600
PROOF_WAITING_SECONDS = 3600

_ACCEPT_KINDS = {"merged", "terminal-record-confirmed"}
_ANSWER_KINDS = {"answered", "resume-requested"}
_SPECIFICITY = {"project": 0, "lane": 1, "release": 2, "workspace": 3}


@dataclass(frozen=True)
class Window:
    """Half-open ``[start, end)`` observation window (contract section 8.1)."""
    start: datetime
    end: datetime

    def __post_init__(self):
        object.__setattr__(self, "start", utc(self.start))
        object.__setattr__(self, "end", utc(self.end))
        if not self.start < self.end:
            raise ValueError("window start must precede end")

    @classmethod
    def ending_at(cls, end, seconds=DEFAULT_WINDOW_SECONDS):
        if type(seconds) is not int or seconds <= 0:
            raise ValueError("window_seconds must be a positive integer")
        end = utc(end)
        return cls(end - timedelta(seconds=seconds), end)

    @property
    def seconds(self):
        return int((self.end - self.start).total_seconds())

    def contains(self, moment):
        return self.start <= utc(moment) < self.end


@dataclass(frozen=True)
class ViewThresholds:
    proof_waiting_seconds: int = PROOF_WAITING_SECONDS
    idle_seconds: int | None = None  # None: use the pulse window length
    proof_threshold_source: str = "dispatch.proof-waiting"
    health_threshold_source: str = "health.quiet_missed_slots"

    def __post_init__(self):
        if type(self.proof_waiting_seconds) is not int or self.proof_waiting_seconds <= 0:
            raise ValueError("proof waiting threshold must be a positive integer")
        if self.idle_seconds is not None and (
                type(self.idle_seconds) is not int or self.idle_seconds <= 0):
            raise ValueError("idle threshold must be a positive integer")


@dataclass(frozen=True)
class Counts:
    starts: int = 0
    proofs: int = 0
    accepts: int = 0
    blocks: int = 0
    answers: int = 0
    releases: int = 0

    def as_dict(self):
        return {"starts": self.starts, "proofs": self.proofs, "accepts": self.accepts,
                "blocks": self.blocks, "answers": self.answers, "releases": self.releases}


@dataclass(frozen=True)
class CardCheck:
    """One readiness row plus the located findings that explain it."""
    task: str
    readiness: str
    findings: tuple[Finding, ...] = ()

    @property
    def fixes(self):
        seen = []
        for finding in self.findings:
            if finding.action and finding.action not in seen:
                seen.append(finding.action)
        return tuple(seen)

    @property
    def fix(self):
        if self.fixes:
            return "; ".join(self.fixes)
        return {"CHECK": "confirm-condition-or-repair-card",
                "WAITING": "await-dependency-or-gate-owner",
                "HELD": "release-or-move-held-task"}.get(self.readiness, "")


@dataclass(frozen=True)
class HeldTask:
    task: str
    phase: str
    next_mover: str | None
    writer_charge: int
    proof_age_minutes: float | None


@dataclass(frozen=True)
class CapacitySummary:
    active: int
    reserved: int
    unknown: int
    total: int
    limit: int | str | None
    free: int | str | None
    coverage: str


@dataclass(frozen=True)
class FlowView:
    scope: str
    window: Window
    counts: Counts
    held_by_state: Mapping
    held: tuple[HeldTask, ...]
    capacity: CapacitySummary
    claim_to_first_proof_minutes: tuple[float, ...]
    proof_to_accept_minutes: tuple[float, ...]
    median_claim_to_proof: float | None
    median_proof_to_accept: float | None
    last_start_at: datetime | None
    counts_unknown: bool
    findings: tuple[Finding, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "held_by_state", frozen(self.held_by_state))


@dataclass(frozen=True)
class LevelView:
    scope: str
    counts: Counts
    held: tuple[HeldTask, ...]
    timeline: Mapping

    def __post_init__(self):
        object.__setattr__(self, "timeline", frozen(self.timeline))


@dataclass(frozen=True)
class PulseView:
    window: Window
    levels: Mapping
    flags: tuple[Signal, ...]
    findings: tuple[Finding, ...]
    healthy: bool
    counts_unknown: bool
    capacity_by_scope: Mapping

    def __post_init__(self):
        for name in ("levels", "capacity_by_scope"):
            object.__setattr__(self, name, frozen(getattr(self, name)))


def _scope_tasks(snapshot, scope):
    graph = snapshot.scope
    return graph.tasks_for(scope or graph.workspace)


def _events_for(snapshot, tasks):
    return [event for event in snapshot.events if event.task in tasks]


def _dedupe(events):
    seen, result = set(), []
    for event in events:
        if event.identity not in seen:
            seen.add(event.identity)
            result.append(event)
    return result


def count_events(events, window=None):
    """Hand-counted window counts (contract section 8.1).

    Starts and releases count once per attempt, proofs once per unique
    valid proof event, accepts once per confirmed terminal acceptance
    (distinct task), blocks once per stop event and answers once per
    state-moving answer. Delivery acknowledgements count nothing.
    """
    events = [e for e in _dedupe(events) if window is None or window.contains(e.evidence.created_at)]
    starts = {(e.task, e.attempt) for e in events if e.kind == "started"}
    releases = {(e.task, e.attempt) for e in events if e.kind == "released"}
    return Counts(
        starts=len(starts),
        proofs=sum(e.kind == "proof" for e in events),
        accepts=len({e.task for e in events if e.kind in _ACCEPT_KINDS}),
        blocks=sum(e.kind == "blocked" for e in events),
        answers=sum(e.kind in _ANSWER_KINDS for e in events),
        releases=len(releases),
    )


def duration_samples(events, window=None):
    """Accepted-attempt durations from full history.

    A sample is taken only when its terminal acceptance falls in the
    window; claim-to-first-proof uses the first proof of that attempt and
    proof-to-accept uses the last proof actually accepted. Negative or
    cross-attempt pairings never produce a sample.
    """
    events = _dedupe(events)
    reserved, proofs = {}, {}
    for event in events:
        key = (event.task, event.attempt)
        if event.kind == "reserved":
            reserved[key] = event
        elif event.kind == "proof":
            proofs.setdefault(key, []).append(event)
    claim_to_proof, proof_to_accept = [], []
    for event in events:
        if event.kind not in _ACCEPT_KINDS:
            continue
        if window is not None and not window.contains(event.evidence.created_at):
            continue
        key = (event.task, event.attempt)
        attempts = proofs.get(key) or []
        accepted_at = event.evidence.created_at
        usable = [p for p in attempts if p.evidence.created_at <= accepted_at]
        if usable and key in reserved:
            first = min(p.evidence.created_at for p in usable)
            claim = reserved[key].evidence.created_at
            if claim <= first:
                claim_to_proof.append((first - claim).total_seconds() / 60)
            last = max(usable, key=lambda p: p.evidence.created_at).evidence.created_at
            if last <= accepted_at:
                proof_to_accept.append((accepted_at - last).total_seconds() / 60)
    return tuple(claim_to_proof), tuple(proof_to_accept)


def _median(values):
    return float(median(values)) if values else None


def _held_rows(snapshot, tasks, end):
    rows = []
    for task in sorted(tasks):
        state = snapshot.tasks.get(task)
        if state is None or state.lifecycle == "done" or state.holder is None:
            continue
        age = None
        if state.proof is not None:
            age = max(0.0, (end - state.proof.evidence.created_at).total_seconds() / 60)
        rows.append(HeldTask(task, state.phase or state.state,
                             state.next_mover.ref if state.next_mover else None,
                             state.writer_charge, age))
    return tuple(rows)


def _pool_lanes(observation):
    return {lane if lane.startswith("lane:") else "lane:" + lane
            for lane in observation.lanes}


def capacity_for_scope(snapshot, scope):
    """The snapshot's single allocation projection, summed for one scope."""
    graph = snapshot.scope
    if scope not in graph.scopes:
        raise ValueError(f"unknown scope {scope}")
    if scope.startswith(("workspace:", "release:")):
        relevant = list(snapshot.allocations.items())
    else:
        lane = scope if scope.startswith("lane:") else next(
            (lane for lane, projects in graph.lane_projects.items() if scope in projects), None)
        relevant = [(pool, proj) for pool, proj in snapshot.allocations.items()
                    if lane is None or pool not in snapshot.capacity
                    or not _pool_lanes(snapshot.capacity[pool])
                    or lane in _pool_lanes(snapshot.capacity[pool])]
    if not relevant:
        return CapacitySummary(0, 0, 0, 0, None, None, "unknown")
    active = sum(p.active for _, p in relevant)
    reserved = sum(p.reserved for _, p in relevant)
    unknown = sum(p.unknown for _, p in relevant)
    total = sum(p.total_charge for _, p in relevant)
    limits = [p.limit for _, p in relevant]
    limit = "unlimited" if all(v == "unlimited" for v in limits) else sum(
        v for v in limits if type(v) is int)
    coverage = "complete" if all(p.coverage == "complete" for _, p in relevant) else "unknown"
    free = None
    if coverage == "complete":
        free = "unlimited" if limit == "unlimited" else max(0, limit - total)
    return CapacitySummary(active, reserved, unknown, total, limit, free, coverage)


def _incomplete_boards(snapshot):
    return tuple(name for name, cov in sorted(snapshot.coverage.items()) if not cov.complete)


def _coverage_findings(snapshot, health_obs):
    findings = []
    for board in _incomplete_boards(snapshot):
        findings.append(Finding("board-incomplete", board, "incomplete board coverage",
                                "transport-owner", "observe-board", board=board))
    if health_obs is None or health_obs.quiet_unknown:
        detail = "; ".join(health_obs.errors) if health_obs and health_obs.errors else \
            "HB-4 quiet/health coverage is unevaluable"
        findings.append(Finding("schedule-coverage-unknown", "health", detail,
                                "transport-owner", "observe-health"))
    return tuple(findings)


def observe_health(health, invocation=None):
    if health is None:
        return HealthObservation("unknown", errors=("health port not supplied",))
    if isinstance(health, HealthObservation):
        return health
    if isinstance(health, Mapping):
        return health_observation_from_report(health)
    result = health.observe_health(invocation)
    if not isinstance(result, HealthObservation):
        raise ValueError("health port did not return HealthObservation")
    return result


def _signal(snapshot, scope, flag_id, subject, evidence, threshold_source, owner, action):
    # Subject keys stay hashable and stable across levels for TD-6b dedupe.
    if isinstance(subject, EventRef):
        subject_key = (subject.logical_board, subject.event_id)
    elif isinstance(subject, str):
        subject_key = subject
    else:
        subject_key = str(subject)
    return Signal((snapshot.identity.workspace, snapshot.identity.run, scope,
                   flag_id, subject_key), scope, subject, frozen(evidence),
                  threshold_source, owner, action)


def task_flags(snapshot, scope, window, *, counts=None, capacity=None, health_obs=None,
               thresholds=None, queued_projects=(), next_mover_opportunities=None,
               counts_unknown=False):
    """Every TD-4 flag for one scope, each with its declared owner/action.

    Owners follow the worked declaration in contract section 8.2 (NO CLOSE
    is the lead's, IDLE SLOTS the dispatcher's). Coverage-unknown state
    suppresses EMPTY QUEUE, IDLE SLOTS and NO CLOSE rather than rendering
    healthy emptiness.
    """
    thresholds = thresholds or ViewThresholds()
    graph = snapshot.scope
    tasks = _scope_tasks(snapshot, scope)
    states = {t: snapshot.tasks[t] for t in tasks if t in snapshot.tasks}
    events = _events_for(snapshot, tasks)
    counts = counts if counts is not None else count_events(events, window)
    capacity = capacity if capacity is not None else capacity_for_scope(snapshot, scope)
    health_obs = health_obs if health_obs is not None else HealthObservation("unknown")
    flags = []
    lead_scoped = scope.startswith(("workspace:", "release:"))

    def add(flag_id, subject, evidence, source, owner, action):
        flags.append(_signal(snapshot, scope, flag_id, subject, evidence, source, owner, action))

    if type(capacity.limit) is int and capacity.total > capacity.limit:
        add("OVER CAP", scope, (capacity.total, capacity.limit), "dispatch.capacity-limit",
            "lead" if lead_scoped else "orchestrator", "release-or-stop-held-work")
    free_known = capacity.free is not None and capacity.free != 0
    ready = [t for t, s in states.items() if s.readiness == "READY"]
    idle_needed = thresholds.idle_seconds or window.seconds
    last_start = max((e.evidence.created_at for e in events
                      if e.kind == "started" and e.evidence.created_at <= window.end),
                     default=None)
    idle_for = window.seconds if last_start is None else (
        window.end - last_start).total_seconds()
    if free_known and states and ready and counts.starts == 0 and idle_for >= idle_needed \
            and not counts_unknown:
        add("IDLE SLOTS", scope, tuple(sorted(ready)), "dispatch.idle-window",
            "dispatcher", "admit-ready-work")
    if free_known and states and not ready and not counts_unknown:
        checks = tuple(sorted(t for t, s in states.items() if s.readiness == "CHECK"))
        add("EMPTY QUEUE", scope, checks, "dispatch.capacity",
            "orchestrator", "resolve-check-cards-or-activate-work")
    held = [t for t, s in states.items() if s.holder is not None and s.lifecycle != "done"]
    if held and counts.accepts == 0 and not counts_unknown:
        add("NO CLOSE", scope, tuple(sorted(held)), "dispatch.accept-window",
            "lead", "dispose-held-work")
    quiet_subjects = set()
    for finding in health_obs.findings:
        if isinstance(finding, Mapping) and finding.get("signal") == "quiet":
            quiet_subjects.add(str(finding.get("subject", "")))
    for task in sorted(states):
        state = states[task]
        if state.phase == "proof" and state.proof is not None:
            age = (window.end - state.proof.evidence.created_at).total_seconds()
            if age > thresholds.proof_waiting_seconds:
                add("PROOF WAITING", task, (state.proof.ref,), thresholds.proof_threshold_source,
                    "orchestrator", "accept-release-or-resume-proof")
        silent = state.phase in {"stale", "nudged"}
        if state.holder is not None and not silent:
            silent = state.holder.ref in quiet_subjects or state.holder.session_ref in quiet_subjects
        if silent:
            add("SILENT CHATS", task, (state.holder.ref if state.holder else task,),
                thresholds.health_threshold_source, "orchestrator",
                "diagnose-or-stop-silent-holder")
        if state.readiness == "CHECK":
            own = [f for f in snapshot.findings if f.task == task]
            add("READINESS CHECK", task, tuple(f.code for f in own) or ("CHECK",),
                "dispatch.readiness", "orchestrator",
                own[0].action if own else "confirm-condition-or-repair-card")
        elapsed = (next_mover_opportunities or {}).get(task)
        if elapsed is not None and state.next_mover is not None \
                and "orchestrator" in state.next_mover.role_ref and elapsed >= 2:
            add("ORCHESTRATOR NEXT MOVER", task, (elapsed,),
                "dispatch.elapsed-opportunities", "orchestrator",
                "perform-named-transition-or-release")
    descendants = graph.descendants(scope)
    for project in sorted(set(queued_projects) & descendants):
        if project in graph.project_tasks:
            add("PLAN NOT ACTIVE", project, (project,), "dispatch.project-state",
                "orchestrator", "activate-or-remove-queued-project")
    for signal in snapshot.scope_signals:
        if signal.resolution is None and signal.scope in descendants:
            flag_id = "TOOL-FAULT" if signal.signal_kind == "tool-fault" else "UNANSWERED ASK"
            flags.append(_signal(snapshot, signal.scope, flag_id, signal.subject,
                                 (signal.opening_event.ref,), "dispatch.scope-signal",
                                 signal.owner_role, signal.clearing_action))
    for finding in snapshot.findings:
        if finding.task is not None and finding.task not in tasks:
            continue
        fscope = graph.project_of(finding.task) if finding.task else scope
        if fscope not in descendants and finding.code not in {"board-incomplete"}:
            continue
        if finding.code == "projection-stale":
            flags.append(_signal(snapshot, fscope or scope, "PROJECTION STALE", finding.task,
                                 (finding.code,), "dispatch.coverage", finding.owner, finding.action))
        elif finding.code == "allocation-unknown":
            add("ALLOCATION UNKNOWN", finding.task or scope, (finding.code,),
                "dispatch.coverage", finding.owner or "admission-coordinator", finding.action)
        elif finding.code == "capacity-coverage-unknown":
            add("CAPACITY UNKNOWN", scope, (finding.code,), "dispatch.coverage",
                finding.owner, finding.action)
        elif finding.code.startswith("known-red-expired"):
            flags.append(_signal(snapshot, fscope or scope, "EXPIRED KNOWN RED", finding.task,
                                 (finding.source,), "dispatch.known-red", finding.owner, finding.action))
        elif finding.code.startswith("known-red"):
            flags.append(_signal(snapshot, fscope or scope, "INVALID KNOWN RED", finding.task,
                                 (finding.source,), "dispatch.known-red", finding.owner, finding.action))
    return tuple(flags)


def readiness_view(snapshot, scope=None):
    """The card check: one readiness row per task, each failure with its fix."""
    scope = scope or snapshot.scope.workspace
    canonical_scope(scope)
    rows = []
    for task in sorted(_scope_tasks(snapshot, scope)):
        state = snapshot.tasks.get(task)
        if state is None:
            rows.append(CardCheck(task, "CHECK", (Finding(
                "card-check", snapshot.scope.workspace, "task has no snapshot state",
                "records-owner", "repair-card", task),)))
            continue
        own = tuple(f for f in snapshot.findings if f.task == task)
        rows.append(CardCheck(task, state.readiness, own))
    return tuple(rows)


def flow_view(snapshot, scope, window, *, health=None, invocation=None, thresholds=None):
    """Held-by-state, capacity, last start and accepted durations for a scope."""
    scope = canonical_scope(scope)
    tasks = _scope_tasks(snapshot, scope)
    events = _events_for(snapshot, tasks)
    counts = count_events(events, window)
    claim_samples, proof_samples = duration_samples(events, window)
    held = _held_rows(snapshot, tasks, window.end)
    by_state = {}
    for row in held:
        by_state[row.phase] = by_state.get(row.phase, 0) + 1
    last_start = max((e.evidence.created_at for e in _dedupe(events)
                      if e.kind == "started" and e.evidence.created_at <= window.end),
                     default=None)
    health_obs = observe_health(health, invocation)
    return FlowView(scope, window, counts, by_state, held,
                    capacity_for_scope(snapshot, scope), claim_samples, proof_samples,
                    _median(claim_samples), _median(proof_samples), last_start,
                    bool(_incomplete_boards(snapshot)),
                    _coverage_findings(snapshot, health_obs))


def _level_scopes(snapshot, scope=None):
    graph = snapshot.scope
    return sorted(graph.descendants(scope or graph.workspace),
                  key=lambda s: (_SPECIFICITY[s.split(":", 1)[0]], s))


def queue_flags(snapshot, window, *, health=None, invocation=None, queued_projects=(),
                next_mover_opportunities=None):
    """Use the same flag reduction without building a pulse's event timelines."""
    observation = observe_health(health, invocation)
    unknown = bool(_incomplete_boards(snapshot))
    return _dedupe_flags(
        flag for scope in _level_scopes(snapshot)
        for flag in task_flags(snapshot, scope, window, health_obs=observation,
                               queued_projects=queued_projects, counts_unknown=unknown,
                               next_mover_opportunities=next_mover_opportunities))


def pulse_view(snapshot, window, *, scope=None, health=None, invocation=None, thresholds=None,
               queued_projects=(), next_mover_opportunities=None):
    """Window counts, held states, per-project timelines and flags per level.

    Levels are the workspace (including unassigned projects), each
    release, lane and project. A task-subject flag appears once, at its
    most specific level; scope-aggregate flags stay per scope.
    """
    thresholds = thresholds or ViewThresholds()
    health_obs = observe_health(health, invocation)
    counts_unknown = bool(_incomplete_boards(snapshot))
    levels, capacities, candidates = {}, {}, []
    root = scope or snapshot.scope.workspace
    for scope in _level_scopes(snapshot, root):
        tasks = _scope_tasks(snapshot, scope)
        events = _events_for(snapshot, tasks)
        counts = count_events(events, window)
        capacity = capacity_for_scope(snapshot, scope)
        capacities[scope] = capacity
        timeline = {}
        for project in sorted(graph_projects(snapshot, scope)):
            project_tasks = _scope_tasks(snapshot, project)
            timeline[project] = tuple(
                e for e in _dedupe(events)
                if e.task in project_tasks and window.contains(e.evidence.created_at))
        levels[scope] = LevelView(scope, counts, _held_rows(snapshot, tasks, window.end), timeline)
        candidates.extend(task_flags(snapshot, scope, window, counts=counts, capacity=capacity,
                                     health_obs=health_obs, thresholds=thresholds,
                                     queued_projects=queued_projects,
                                     next_mover_opportunities=next_mover_opportunities,
                                     counts_unknown=counts_unknown))
    flags = _dedupe_flags(candidates)
    coverage_findings = _coverage_findings(snapshot, health_obs)
    selected = snapshot.scope.tasks_for(root)
    schedule_unknown = any(n is None and task in selected
                           for task, n in (next_mover_opportunities or {}).items())
    if schedule_unknown:
        coverage_findings += (Finding("schedule-coverage-unknown", "dispatch.cadence",
                                     "elapsed next-mover opportunities are unknown",
                                     "transport-owner", "observe-schedule"),)
    workspace_capacity = capacities.get(root)
    healthy = not counts_unknown and not schedule_unknown and health_obs.coverage == "complete" \
        and not health_obs.quiet_unknown \
        and workspace_capacity is not None and workspace_capacity.coverage == "complete"
    findings = tuple(f for f in snapshot.findings if not f.task or f.task in selected) + coverage_findings
    return PulseView(window, levels, flags, findings, healthy, counts_unknown, capacities)


def graph_projects(snapshot, scope):
    graph = snapshot.scope
    return [p for p in graph.descendants(scope) if p in graph.project_tasks]


def _dedupe_flags(flags):
    best = {}
    for flag in flags:
        flag_id, subject_key = flag.identity[3], flag.identity[4]
        key = (flag_id, subject_key)
        rank = _SPECIFICITY.get(flag.scope.split(":", 1)[0], 9)
        if key not in best or rank < best[key][0]:
            best[key] = (rank, flag)
    return tuple(flag for _, flag in sorted(
        best.values(), key=lambda item: (item[1].identity[3], str(item[1].identity[4]))))


def _plain(value):
    if isinstance(value, ActorKey):
        return value.ref
    if isinstance(value, EventRef):
        return {"logical_board": value.logical_board, "event_id": value.event_id}
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "__dataclass_fields__"):
        return {name: _plain(getattr(value, name)) for name in value.__dataclass_fields__}
    return value


def view_to_dict(view):
    return _plain(view)


def render_readiness(rows):
    lines = []
    for row in rows:
        line = f"{row.readiness} {row.task}"
        if row.fix:
            line += f" fix: {row.fix}"
        lines.append(line)
    return "\n".join(lines) + ("\n" if lines else "")


def render_flow(view):
    counts = view.counts.as_dict()
    lines = [f"flow {view.scope} [{view.window.start.isoformat()}, {view.window.end.isoformat()})",
             "counts: " + " ".join(f"{k}={v}" for k, v in counts.items()),
             "held: " + (", ".join(f"{k}={v}" for k, v in sorted(view.held_by_state.items())) or "none"),
             f"capacity: total={view.capacity.total} free={view.capacity.free} "
             f"coverage={view.capacity.coverage}",
             f"last start: {view.last_start_at.isoformat() if view.last_start_at else 'n/a'}",
             f"median claim->proof minutes: "
             f"{view.median_claim_to_proof if view.median_claim_to_proof is not None else 'n/a'}",
             f"median proof->accept minutes: "
             f"{view.median_proof_to_accept if view.median_proof_to_accept is not None else 'n/a'}"]
    for row in view.held:
        lines.append(f"held {row.task} {row.phase} next={row.next_mover or '-'} "
                     f"charge={row.writer_charge}")
    return "\n".join(lines) + "\n"


def render_pulse(view):
    lines = [f"pulse [{view.window.start.isoformat()}, {view.window.end.isoformat()}) "
             f"healthy={str(view.healthy).lower()}"]
    for scope in sorted(view.levels):
        level = view.levels[scope]
        if view.counts_unknown:
            lines.append(f"{scope}: counts=unknown")
        else:
            counts = level.counts.as_dict()
            lines.append(f"{scope}: " + " ".join(f"{k}={v}" for k, v in counts.items()))
        for row in level.held:
            lines.append(f"  held {row.task} {row.phase} next={row.next_mover or '-'} "
                         f"charge={row.writer_charge}")
        for project, events in sorted(level.timeline.items()):
            for event in events:
                lines.append(f"  {project} {event.evidence.created_at.isoformat()} "
                             f"{event.kind} {event.task} {event.event_id}")
    for flag in view.flags:
        flag_id = flag.identity[3]
        lines.append(f"FLAG {flag_id} scope={flag.scope} subject={flag.subject} "
                     f"owner={flag.owner_role} action={flag.required_transition}")
    for finding in view.findings:
        if finding.code in {"board-incomplete", "schedule-coverage-unknown"}:
            lines.append(f"FINDING {finding.code}: {finding.detail} "
                         f"owner={finding.owner} action={finding.action}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# Executive rollup: the Lead's twelve-line headline
#
# One unit: the **lane**. A lane is counted exactly once, in one state, by the
# precedence needs-decision → moving → held → stalled — so a burst of activity
# can never hide a decision that is waiting on someone. ``moving`` is real
# progress (a card ticked, a merge, a commit or a dispatched tick inside the
# window); ``stalled`` is open cards with none of those. A finished lane is
# omitted rather than reported as a zero, and a lane whose window could not be
# read is counted ``unknown`` instead of being reported as idle.
#
# Every non-moving row names its next mover — an orchestrator or the lead, never
# the owner: the owner is reached only *through* the lead's escalation, which is
# what ``lead: decide or escalate`` says. Overflow folds green lanes first into
# ``+N more``, so the headline is never longer than ``EXECUTIVE_MAX_LINES``.
#
# These functions stay pure: the caller does the git and GitHub reads and hands
# in plain rows.
# --------------------------------------------------------------------------- #
EXECUTIVE_MAX_LINES = 12
LANE_NAME_WIDTH = 12
LANE_BODY_WIDTH = 20
#: Render order, and the mark that leads each state's row.
LANE_STATES: tuple[tuple[str, str], ...] = (
    ("stalled", "🔴"), ("needs-decision", "🟡"), ("held", "⚪"), ("moving", "🟢"),
)
LANE_ICON = dict(LANE_STATES)
#: The one accountable mover per non-moving state, used whenever the caller
#: names none (or names the owner): the owner acts only through the lead.
LANE_DEFAULT_MOVER = {
    "stalled": "lead: restart or release",
    "needs-decision": "lead: decide or escalate",
    "held": "lead: confirm hold",
}
#: Name fragments that mark a next mover as the owner rather than a mover.
_OWNER_MOVER_MARKERS = ("peter", "@owner", "owner:", "otto-owner")


@dataclass(frozen=True)
class LaneEvidence:
    """One lane's window evidence, as the caller read it.

    ``done``/``merges``/``commits``/``ticks`` are counts inside the window;
    ``decision``/``hold`` are the one phrase that names the pending call;
    ``finished``/``unknown`` are the caller's own verdicts and always win.
    """
    name: str
    done: int = 0
    open_cards: int = 0
    merges: int = 0
    commits: int = 0
    ticks: int = 0
    decision: str = ""
    hold: str = ""
    next_mover: str = ""
    finished: bool = False
    unknown: bool = False

    @classmethod
    def of(cls, row):
        """Accept a mapping for callers that assemble evidence from JSON."""
        return row if isinstance(row, cls) else cls(**row)


def lane_state(evidence):
    """The one state a lane is counted in, by this module's precedence."""
    if evidence.finished:
        return "finished"
    if evidence.unknown:
        return "unknown"
    if evidence.decision:
        return "needs-decision"
    if evidence.done or evidence.merges or evidence.commits or evidence.ticks:
        return "moving"
    if evidence.hold:
        return "held"
    if evidence.open_cards:
        return "stalled"
    return "finished"


def next_mover(state, mover):
    """A row's accountable mover: an orchestrator or the lead, never the owner.

    Only the states that are waiting on someone have a mover; a moving lane's
    row names none, and an owner — named or implied — is always re-routed to the
    lead, which is the only party that can escalate an owner-only decision.
    """
    if state not in LANE_DEFAULT_MOVER:
        return ""
    text = str(mover or "").strip()
    if not text or any(marker in text.lower() for marker in _OWNER_MOVER_MARKERS):
        return LANE_DEFAULT_MOVER[state]
    return text


@dataclass(frozen=True)
class ExecutiveRow:
    """One lane's headline row, already classified and already routed."""
    name: str
    state: str
    done: int = 0
    open_cards: int = 0
    merges: int = 0
    commits: int = 0
    ticks: int = 0
    detail: str = ""
    next_mover: str = ""


@dataclass(frozen=True)
class ExecutiveView:
    """The Lead's headline: lane counts, what moved, and what is silent."""
    workspace: str
    hours: float
    as_of: datetime
    rows: tuple
    counts: Mapping
    cards: Mapping | None = None
    repos: Mapping | None = None
    silent: tuple = ()
    unread: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "rows", tuple(self.rows))
        object.__setattr__(self, "counts", frozen(self.counts))
        object.__setattr__(self, "silent", tuple(self.silent))
        object.__setattr__(self, "unread", tuple(self.unread))
        for name in ("cards", "repos"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, frozen(value))


def executive_view(*, workspace, hours, now, lanes, cards=None, repos=None,
                   silent=(), unread=()):
    """The pure projection behind ``render_executive``.

    ``lanes`` is the caller's evidence (``LaneEvidence`` or its mapping form),
    ``cards`` a ``card_delta`` result, ``repos`` a merge/commit/active summary,
    ``silent`` the ``silent_repos`` rows and ``unread`` the repos that could not
    be read at all. Nothing here reads a file, a repository or the network.
    """
    counts = {"stalled": 0, "needs-decision": 0, "held": 0, "moving": 0, "unknown": 0}
    rows = []
    for raw in lanes:
        evidence = LaneEvidence.of(raw)
        state = lane_state(evidence)
        if state == "finished":
            continue
        counts[state] = counts.get(state, 0) + 1
        if state == "unknown":
            continue
        detail = evidence.decision if state == "needs-decision" else evidence.hold
        rows.append(ExecutiveRow(
            evidence.name, state, evidence.done, evidence.open_cards,
            evidence.merges, evidence.commits, evidence.ticks, detail,
            next_mover(state, evidence.next_mover)))
    # Within a state the busiest lane comes first, so an overflowing headline
    # folds the quietest greens rather than an arbitrary alphabetical tail.
    rank = {name: index for index, (name, _) in enumerate(LANE_STATES)}

    def order(row):
        if row.state == "moving":
            return (rank[row.state], -(row.done + row.merges + row.commits + row.ticks), row.name)
        if row.state == "stalled":
            return (rank[row.state], -row.open_cards, row.name)
        return (rank[row.state], 0, row.name)

    rows.sort(key=order)
    return ExecutiveView(str(workspace), float(hours), utc(now), tuple(rows),
                         counts, cards, repos, tuple(silent),
                         tuple(str(row.get("repo") if isinstance(row, Mapping) else row)
                               for row in unread))


def _counts_line(view):
    line = " · ".join(f"{LANE_ICON[name]} {view.counts.get(name, 0)} {name}"
                      for name, _ in LANE_STATES)
    if view.counts.get("unknown"):
        line += f" · ? {view.counts['unknown']} unknown"
    # The ratio is by design: the reader acts on the split, not the total.
    return f"{line}  (lanes)"


def _percent(done, total):
    if not total:
        return "n/a"
    return f"{100.0 * float(done) / float(total):.1f}%"


def _cards_line(cards):
    if not cards:
        return "Cards   n/a"
    if not cards.get("available"):
        return f"Cards   n/a  ({cards.get('note') or 'no baseline in window history'})"
    before, after = cards.get("total_before"), cards.get("total_after")
    done_before, done_after = cards.get("done_before"), cards.get("done_after")
    # Done and scope are shown apart on purpose: a card added while ten others
    # were ticked is growth, not a regression.
    return (f"Cards   {_percent(done_before, before)} → {_percent(done_after, after)}  "
            f"({done_before} → {done_after} of {after} · "
            f"+{cards.get('delta_done', 0)} done · +{cards.get('new', 0)} new)")


def _repos_line(repos):
    if not repos:
        return "Repos   n/a"
    return (f"Repos   {repos.get('merges', 0)} merges · {repos.get('commits', 0)} commits · "
            f"{repos.get('active', 0)} of {repos.get('total', 0)} repos active")


def _silent_line(view):
    silent, unread = list(view.silent), list(view.unread)
    if not silent and not unread:
        return None
    names = " · ".join(
        f"{row.get('repo') if isinstance(row, Mapping) else row} = 0" for row in silent
    ) or "none"
    line = f"🔴 SILENT  {names}  (merges + commits)"
    if unread:
        line += f"  · ? {len(unread)} unread"
    return line


def _row_line(row):
    body = f"+{row.done} · "
    if row.state == "moving":
        if row.merges:
            return f"{LANE_ICON[row.state]} {row.name:<{LANE_NAME_WIDTH}} {body}{row.merges} merges"
        if row.commits:
            return f"{LANE_ICON[row.state]} {row.name:<{LANE_NAME_WIDTH}} {body}{row.commits} commits"
        return f"{LANE_ICON[row.state]} {row.name:<{LANE_NAME_WIDTH}} {body}{row.ticks} ticks"
    if row.state == "stalled":
        body += f"{row.open_cards} open cards"
    else:
        body += row.detail or row.state
    return f"{LANE_ICON[row.state]} {row.name:<{LANE_NAME_WIDTH}} {body:<{LANE_BODY_WIDTH}} → {row.next_mover}"


def _fit_rows(rows, budget):
    """``(shown, folded)`` for ``budget`` lines: greens fold before anything else."""
    if len(rows) <= budget:
        return list(rows), 0
    keep = [row for row in rows if row.state != "moving"]
    greens = [row for row in rows if row.state == "moving"]
    room = max(budget - 1, 1)  # the "+N more" line the fold spends
    if len(keep) >= room:
        shown = keep[:room]
    else:
        shown = keep + greens[:room - len(keep)]
    return shown, len(rows) - len(shown)


def _hours_label(hours):
    return f"{float(hours):g}h"


def render_executive(view):
    """The Lead's headline, capped at ``EXECUTIVE_MAX_LINES`` lines."""
    lines = [
        f"PULSE · {view.workspace} · last {_hours_label(view.hours)} · "
        f"as of {view.as_of.strftime('%H:%M')}Z",
        _counts_line(view),
        _cards_line(view.cards),
        _repos_line(view.repos),
    ]
    silent = _silent_line(view)
    if silent:
        lines.append(silent)
    shown, folded = _fit_rows(view.rows, max(EXECUTIVE_MAX_LINES - len(lines), 1))
    lines.extend(_row_line(row) for row in shown)
    if folded:
        lines.append(f"+{folded} more")
    return "\n".join(lines) + "\n"


def executive_lanes(snapshot, window, *, scope=None):
    """One ``LaneEvidence`` per lane scope, from the dispatch record alone.

    The record answers what moved inside the window (card ticks and dispatched
    starts/proofs/releases) and how many cards are still open; anything only git
    or GitHub can see is the caller's to add. A lane whose tasks the record does
    not cover is reported ``unknown``, never as idle.
    """
    graph = snapshot.scope
    lanes = []
    selected = graph.descendants(scope or graph.workspace)
    for lane in sorted(selected.intersection(graph.lane_projects)):
        tasks = graph.tasks_for(lane)
        states = {task: snapshot.tasks[task] for task in tasks if task in snapshot.tasks}
        events = _events_for(snapshot, tasks)
        counts = count_events(events, window)
        open_cards = sum(1 for state in states.values() if state.lifecycle != "done")
        waiting = any(state.phase == "proof" for state in states.values())
        decisions = [signal for signal in snapshot.scope_signals
                     if signal.resolution is None and signal.scope in graph.descendants(lane)]
        decision = decisions[0] if decisions else None
        lanes.append(LaneEvidence(
            name=lane.split(":", 1)[1],
            done=counts.accepts,
            open_cards=open_cards,
            ticks=counts.starts + counts.proofs + counts.releases,
            decision=str(decision.signal_kind).replace("-", " ") if decision else "",
            hold="proof waiting" if waiting and not counts.accepts else "",
            next_mover=(f"{decision.owner_role}: answer or escalate" if decision else ""),
            unknown=not tasks and not events,
        ))
    return tuple(lanes)
