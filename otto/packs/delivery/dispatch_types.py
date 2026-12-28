"""Immutable contracts shared by task dispatch consumers (TD-7).

No transport, store implementation, clock, or workspace-specific policy lives here.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import MappingProxyType
from collections.abc import Mapping
import re


def frozen(value):
    if isinstance(value, Mapping):
        return MappingProxyType({k: frozen(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(frozen(v) for v in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(value)
    return value


def utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
        raise ValueError("expected an explicit UTC instant")
    return value.astimezone(timezone.utc)


def canonical_task(value):
    if not isinstance(value, str) or not re.fullmatch(r"task:[^:/\s]+/[^:/\s]+", value):
        raise ValueError("expected fully qualified TaskRef")
    return value


def canonical_scope(value):
    if not isinstance(value, str) or not re.fullmatch(r"(workspace|release|lane|project):[^:\s]+", value):
        raise ValueError("expected exact canonical scope")
    return value


@dataclass(frozen=True)
class ActorKey:
    role_ref: str
    session_ref: str
    binding_generation: int

    def __post_init__(self):
        if (not re.fullmatch(r"role:[^/\s]+/[^/\s]+", self.role_ref)
                or not isinstance(self.session_ref, str) or not self.session_ref
                or type(self.binding_generation) is not int or self.binding_generation < 1):
            raise ValueError("invalid canonical ActorKey")

    @property
    def ref(self):
        return f"actor:{self.role_ref[5:]}/{self.session_ref}/g{self.binding_generation}"


@dataclass(frozen=True)
class ActorBinding:
    key: ActorKey
    aliases: tuple[str, ...]
    provider_author: str
    header_role: str
    header_session: str
    scopes: tuple[str, ...]
    authority_ref: str

    def __post_init__(self):
        for name in ("aliases", "scopes"):
            object.__setattr__(self, name, tuple(getattr(self, name)))


@dataclass(frozen=True)
class ScopeGraph:
    workspace: str
    release_lanes: Mapping
    lane_projects: Mapping
    project_tasks: Mapping
    operational_owners: Mapping = field(default_factory=dict)
    #: The projects each release declares. Where declared, they bound the release:
    #: a lane spanning releases brings only its members into each one.
    release_projects: Mapping = field(default_factory=dict)

    def __post_init__(self):
        canonical_scope(self.workspace)
        for name in ("release_lanes", "lane_projects", "project_tasks", "operational_owners",
                     "release_projects"):
            object.__setattr__(self, name, frozen(getattr(self, name)))
        for table, prefix, child_prefix in (
            (self.release_lanes, "release:", "lane:"), (self.lane_projects, "lane:", "project:"),
            (self.project_tasks, "project:", "task:"),
        ):
            for key, children in table.items():
                canonical_scope(key)
                if not key.startswith(prefix) or len(set(children)) != len(children):
                    raise ValueError(f"invalid scope edge {key}")
                for child in children:
                    (canonical_task if child_prefix == "task:" else canonical_scope)(child)
                    if not child.startswith(child_prefix):
                        raise ValueError(f"invalid scope edge {key} -> {child}")
        for lanes in self.release_lanes.values():
            if any(lane not in self.lane_projects for lane in lanes):
                raise ValueError("release names unknown lane")
        for projects in self.lane_projects.values():
            if any(project not in self.project_tasks for project in projects):
                raise ValueError("lane names unknown project")
        for release, projects in self.release_projects.items():
            if (release not in self.release_lanes or len(set(projects)) != len(projects)
                    or any(project not in self.project_tasks for project in projects)):
                raise ValueError(f"invalid release membership {release}")
        seen = set()
        for project, tasks in self.project_tasks.items():
            for task in tasks:
                if task in seen or task.split("/", 1)[0][5:] != project[8:]:
                    raise ValueError(f"ambiguous task owner {task}")
                seen.add(task)

    @property
    def scopes(self):
        return frozenset((self.workspace, *self.release_lanes, *self.lane_projects,
                          *self.project_tasks))

    @property
    def unassigned(self):
        assigned = {p for values in self.lane_projects.values() for p in values}
        return tuple(sorted(set(self.project_tasks) - assigned))

    def descendants(self, scope):
        if scope not in self.scopes:
            raise ValueError(f"unknown scope {scope}")
        if scope == self.workspace:
            return self.scopes
        if members := self.release_projects.get(scope):
            return frozenset((scope, *self.release_lanes[scope], *members))
        children = self.release_lanes.get(scope, self.lane_projects.get(scope, ()))
        return frozenset((scope, *(v for c in children for v in self.descendants(c))))

    def tasks_for(self, scope):
        return frozenset(t for p in self.descendants(scope) for t in self.project_tasks.get(p, ()))

    def project_of(self, task):
        canonical_task(task)
        project = "project:" + task.split("/", 1)[0][5:]
        return project if project in self.project_tasks else None

    def owner(self, task):
        project = self.project_of(task)
        owners = self.operational_owners.get(project, ())
        return owners[0] if len(owners) == 1 else None


def workspace_scope_graph(workspace, *, declaration=None):
    """Read membership once; observing a project confers no dispatch authority."""
    from ...records import load_records
    from ...relationships import RelationshipIndex, RelationshipSchema

    batch = load_records(workspace)
    index = RelationshipIndex.from_batch(batch, schema=RelationshipSchema.from_workspace(workspace))
    declaration = declaration or {}
    lane_relation = declaration.get("release_lane_relation", "has-lane")
    project_relation = declaration.get("lane_project_relation", "includes-project")
    member_relation = declaration.get("release_project_relation", "includes")
    tables = {kind: {str(ref): [] for ref in sorted(index.records) if ref.kind == kind}
              for kind in ("release", "lane", "project")}
    owners, members = {}, {}
    for edge in index.relationships:
        source, target = str(edge.source), str(edge.target)
        if edge.kind == lane_relation:
            tables["release"][source].append(target)
        elif edge.kind == project_relation:
            tables["lane"][source].append(target)
            owners.setdefault(target, []).append(source)
        elif edge.kind == member_relation and source in tables["release"] and target in tables["project"]:
            members.setdefault(source, []).append(target)
    graph = ScopeGraph(declaration.get("workspace", "workspace:" + workspace.name),
                       tables["release"], tables["lane"], tables["project"], owners, members)
    waits = tuple((str(edge.source), str(edge.target)) for edge in index.relationships
                  if edge.kind == "waits-on" and batch.category(edge.target, "Status")
                  not in ("done", "cancelled"))
    return graph, batch.records, waits


@dataclass(frozen=True)
class BoardBinding:
    logical_board: str
    repository: str
    root_issue: int
    run: str
    scope: str
    recipient_role: str
    recipient_session: str
    trusted_authors: tuple[str, ...]
    allowed_descendants: tuple[str, ...] = ()
    resolver: str = "transport-owner"

    def __post_init__(self):
        object.__setattr__(self, "trusted_authors", tuple(self.trusted_authors))
        object.__setattr__(self, "allowed_descendants", tuple(self.allowed_descendants))


@dataclass(frozen=True)
class Finding:
    code: str
    source: str
    detail: str
    owner: str
    action: str
    task: str | None = None
    board: str | None = None
    event_id: str | None = None
    blocking: bool = True

    def to_dict(self):
        """Project through the one ``Finding`` projection (P1-3, terminal at P3-4).

        ``otto.packs.boards.health.project_finding`` is the single home; this module stays
        free of ``otto.packs.boards.health`` (and its ``boards`` dependency) at import time,
        so the import is deliberately local. The record stays the dispatch
        pack's own diagnostic: a code-bearing finding that is not raised is
        neither ``Outcome`` (whose ``ok``/``code`` invariant forbids it) nor
        ``Refused`` (which nothing here raises), so it reads *through* the one
        P1-0b projection rather than being folded onto the reflection side of
        the channel.
        """
        from ..boards.health import project_finding
        return project_finding(self)



@dataclass(frozen=True)
class EventRef:
    logical_board: str
    event_id: str


@dataclass(frozen=True)
class NativeRef:
    repository: str
    issue: int
    comment: int


@dataclass(frozen=True)
class EventEvidence:
    ref: EventRef
    native: NativeRef
    created_at: datetime
    provider_author: str
    digest: str
    body: str
    provenance: str
    reply_to: str | None


@dataclass(frozen=True)
class DispatchEvent:
    workspace: str
    run: str
    kind: str
    actor: ActorKey
    subject: object
    causes: tuple[EventRef, ...]
    data: Mapping
    evidence: EventEvidence
    task: str | None = None
    attempt: str | None = None
    scope: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "subject", frozen(self.subject))
        object.__setattr__(self, "data", frozen(self.data))
        object.__setattr__(self, "causes", tuple(self.causes))

    @property
    def ref(self):
        return self.evidence.ref

    @property
    def event_id(self):
        return self.ref.event_id

    @property
    def identity(self):
        return (self.workspace, self.run, self.ref.logical_board, self.event_id)


@dataclass(frozen=True)
class BoardCoverage:
    logical_board: str
    segments: tuple[int, ...]
    frontier: Mapping
    complete: bool
    detail: Mapping = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "segments", tuple(self.segments))
        object.__setattr__(self, "frontier", frozen(self.frontier))
        object.__setattr__(self, "detail", frozen(self.detail))


@dataclass(frozen=True)
class Card:
    task: str
    source: str
    card_digest: str
    source_digest: str
    dispatcher: ActorKey | None
    proof_decider: ActorKey | None
    dependencies: tuple[str, ...] = ()
    conditions: tuple = ()
    readiness_errors: tuple[str, ...] = ()
    progress_closed: bool = False
    terminal_evidence: object = None
    gate_owner: ActorKey | None = None
    location: str | None = None
    fields: Mapping = field(default_factory=dict)

    def __post_init__(self):
        canonical_task(self.task)
        for name in ("dependencies", "conditions", "readiness_errors", "terminal_evidence", "fields"):
            object.__setattr__(self, name, frozen(getattr(self, name)))


@dataclass(frozen=True)
class CapacityReceipt:
    operation_id: str
    allocation_id: str
    task: str
    pool: str
    lane: str
    route: str
    worker_binding: str
    admission_ticket: str
    expected_event_id: str
    outcome: str
    attempt: str | None = None
    verified_event_link: Mapping | None = None
    expected_board: str | None = None
    uncertainty: str = "post"

    def __post_init__(self):
        canonical_task(self.task)
        if self.outcome not in {"pending", "unknown", "confirmed", "refused"}:
            raise ValueError("unknown receipt outcome")
        object.__setattr__(self, "verified_event_link", frozen(self.verified_event_link))


@dataclass(frozen=True)
class CapacityObservation:
    pool: str
    store_identity: str | None
    coordinator: str | None
    binding_generation: int | None
    revision: int | None
    coverage: str
    routes: tuple[str, ...] = ()
    lanes: tuple[str, ...] = ()
    board_frontiers: Mapping = field(default_factory=dict)
    receipts: tuple[CapacityReceipt, ...] = ()
    used_starts: Mapping = field(default_factory=dict)
    errors: tuple[str, ...] = ()

    def __post_init__(self):
        for name in ("routes", "lanes", "board_frontiers", "receipts", "used_starts", "errors"):
            object.__setattr__(self, name, frozen(getattr(self, name)))

    @property
    def verified(self):
        return (self.coverage == "complete" and bool(self.store_identity and self.coordinator)
                and type(self.binding_generation) is int and self.binding_generation > 0
                and type(self.revision) is int and self.revision >= 0 and not self.errors)


@dataclass(frozen=True)
class AllocationCharge:
    allocation_id: str
    task: str
    attempt: str | None
    pool: str | None
    lane: str | None
    route: str | None
    component: str
    evidence: tuple = ()


@dataclass(frozen=True)
class CapacityProjection:
    pool: str
    coverage: str
    charges: tuple[AllocationCharge, ...]
    limit: int | str
    used_starts: Mapping = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "charges", tuple(self.charges))
        object.__setattr__(self, "used_starts", frozen(self.used_starts))

    @property
    def active(self):
        return sum(c.component == "active" for c in self.charges)

    @property
    def reserved(self):
        return sum(c.component == "reserved" for c in self.charges)

    @property
    def unknown(self):
        return sum(c.component == "unknown" for c in self.charges)

    @property
    def total_charge(self):
        return len(self.charges)

    @property
    def free(self):
        if self.coverage != "complete":
            return None
        return "unlimited" if self.limit == "unlimited" else max(0, self.limit - self.total_charge)


@dataclass(frozen=True)
class TaskState:
    task: str
    card: Card | None = None
    lifecycle: str = "open"
    state: str = "unheld"
    phase: str = "unheld"
    holder: ActorKey | None = None
    attempt: str | None = None
    next_mover: ActorKey | None = None
    current_stop: EventRef | None = None
    instruction: EventRef | None = None
    admission: EventRef | None = None
    reservation: DispatchEvent | None = None
    started: EventRef | None = None
    proof: DispatchEvent | None = None
    delivery: Mapping = field(default_factory=dict)
    notes: tuple = ()
    readiness: str = "CHECK"
    writer_charge: int = 0
    charge_component: str | None = None
    possible_writer: bool = False
    allocation_unknown_reason: str | None = None
    allocation_event: EventRef | None = None
    terminal_evidence: object = None

    def __post_init__(self):
        for name in ("delivery", "notes", "terminal_evidence"):
            object.__setattr__(self, name, frozen(getattr(self, name)))


@dataclass(frozen=True)
class ScopeSignal:
    identity: tuple
    signal_kind: str
    scope: str
    subject: EventRef
    opening_native: NativeRef
    owner_role: str
    owner_authority: str
    opening_actor: ActorKey
    opening_authority: str
    opening_evidence_refs: tuple
    clearing_action: str
    opening_event: DispatchEvent
    resolution: DispatchEvent | None = None
    resolution_authority: str | None = None
    coverage: str = "complete"


@dataclass(frozen=True)
class Signal:
    identity: tuple
    scope: str
    subject: object
    opening_evidence: object
    threshold_source: str
    owner_role: str
    required_transition: str


@dataclass(frozen=True)
class Obligation:
    identity: tuple
    signal: Signal | ScopeSignal
    owner_role: str
    action: str
    opened_at: datetime
    due_at: datetime | None
    elapsed_opportunities: int | None = None
    escalated_from: str | None = None
    evidence: tuple = ()
    coverage: str = "unknown"


@dataclass(frozen=True)
class DispatchIdentity:
    workspace: str
    repository: str
    source_sha: str
    run: str
    observed_at: datetime
    clock_source: str
    digests: Mapping = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "observed_at", utc(self.observed_at))
        object.__setattr__(self, "digests", frozen(self.digests))


@dataclass(frozen=True)
class DispatchSnapshot:
    identity: DispatchIdentity
    coverage: Mapping
    capacity: Mapping
    allocations: Mapping
    scope: ScopeGraph
    actors: tuple[ActorBinding, ...]
    events: tuple[DispatchEvent, ...]
    scope_signals: tuple[ScopeSignal, ...]
    tasks: Mapping
    decisions: Mapping
    findings: tuple[Finding, ...]
    retained_evidence: tuple[EventEvidence, ...] = ()
    #: ``logical_board -> scopes`` each declared binding speaks for. A board absent
    #: here may speak for any scope.
    board_scopes: Mapping = field(default_factory=dict)

    def __post_init__(self):
        for name in ("coverage", "capacity", "allocations", "actors", "events", "scope_signals",
                     "tasks", "decisions", "findings", "retained_evidence", "board_scopes"):
            object.__setattr__(self, name, frozen(getattr(self, name)))
