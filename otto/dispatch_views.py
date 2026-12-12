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
from pathlib import PurePosixPath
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
class LaneSelection:
    """Canonical view scope and release for the caller's capacity adapter."""
    scope: str
    release: str | None


def resolve_lane(graph, *, lane=None, release=None, default_release=None, briefs=None):
    """Resolve a lane across releases, narrowing only for an explicit release.

    The adapter can provide {lane_ref: workspace_relative_path} from its
    records. Paths are exact aliases, never opened. Only the graph determines
    membership. Pass the resulting scope to flow_view or pulse_view.
    """
    if release is not None and release not in graph.release_lanes:
        raise ValueError(f"unknown release {release!r}")
    if lane is None:
        selected = release if release is not None else default_release
        if selected is None:
            return LaneSelection(graph.workspace, None)
        if not graph.release_lanes.get(selected):
            raise ValueError(f"no lanes for release {selected!r}")
        return LaneSelection(selected, selected)

    briefs = briefs or {}
    matches = {}
    for ref in graph.lane_projects:
        name = ref.removeprefix("lane:")
        path = briefs.get(ref)
        if path is not None:
            brief = PurePosixPath(path)
            if brief.is_absolute() or ".." in brief.parts or not brief.name or str(brief) != path:
                raise ValueError(f"expected a workspace-relative brief path for {ref}")
            name = brief.stem
        if lane not in (ref, name, path):
            continue
        listed = {r for r, lanes in graph.release_lanes.items() if ref in lanes}
        if listed and (release is None or release in listed):
            matches[ref] = listed
    if not matches:
        guard = f" for release {release}" if release is not None else ""
        raise ValueError(f"lane {lane!r} not found{guard}")
    if len(matches) > 1:
        raise ValueError(f"ambiguous lane {lane!r}, use an exact brief path or lane ref")
    ref, listed = next(iter(matches.items()))
    selected = release if release is not None else default_release
    if selected not in listed:
        if len(listed) != 1:
            raise ValueError(f"ambiguous release for {ref}, specify a release")
        selected, = listed
    return LaneSelection(ref, selected)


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


def capacity_for_scope(snapshot, scope, *, visible_scopes=None):
    """The snapshot's single allocation projection, summed for one scope."""
    graph = snapshot.scope
    if scope not in graph.scopes:
        raise ValueError(f"unknown scope {scope}")
    if scope == graph.workspace:
        relevant = list(snapshot.allocations.items())
    else:
        if scope in graph.release_lanes:
            lanes = set(graph.release_lanes[scope])
        elif scope in graph.lane_projects:
            lanes = {scope}
        else:
            # A project may also appear in a lane outside the selected release.
            lane = next((lane for lane, projects in graph.lane_projects.items()
                         if scope in projects and (visible_scopes is None or lane in visible_scopes)),
                        None)
            lanes = {lane} if lane else set()
        relevant = [(pool, proj) for pool, proj in snapshot.allocations.items()
                    if not lanes or pool not in snapshot.capacity
                    or not _pool_lanes(snapshot.capacity[pool])
                    or lanes & _pool_lanes(snapshot.capacity[pool])]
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
        if next_mover_opportunities and state.next_mover is not None \
                and "orchestrator" in state.next_mover.role_ref \
                and next_mover_opportunities.get(task, 0) >= 2:
            add("ORCHESTRATOR NEXT MOVER", task, (next_mover_opportunities[task],),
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


def pulse_view(snapshot, window, *, health=None, invocation=None, thresholds=None,
               queued_projects=(), next_mover_opportunities=None, scope=None):
    """Window counts, held states, per-project timelines and flags per level.

    Levels are the requested scope and its descendants. By default this
    includes the whole workspace and unassigned projects. A task flag appears
    once at its most specific level. Aggregate flags stay per scope.
    """
    root = snapshot.scope.workspace if scope is None else canonical_scope(scope)
    scopes = snapshot.scope.descendants(root)
    thresholds = thresholds or ViewThresholds()
    health_obs = observe_health(health, invocation)
    counts_unknown = bool(_incomplete_boards(snapshot))
    levels, capacities, candidates = {}, {}, []
    for scope in sorted(scopes, key=lambda s: (_SPECIFICITY[s.split(":", 1)[0]], s)):
        tasks = _scope_tasks(snapshot, scope)
        events = _events_for(snapshot, tasks)
        counts = count_events(events, window)
        capacity = capacity_for_scope(snapshot, scope, visible_scopes=scopes if scope != root else None)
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
    healthy = not counts_unknown and health_obs.coverage == "complete" \
        and not health_obs.quiet_unknown \
        and capacities[root].coverage == "complete"
    findings = snapshot.findings
    if root != snapshot.scope.workspace:
        visible = snapshot.scope.tasks_for(root)
        findings = tuple(f for f in findings if f.task is None or f.task in visible)
    return PulseView(window, levels, flags, findings + coverage_findings, healthy, counts_unknown, capacities)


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
