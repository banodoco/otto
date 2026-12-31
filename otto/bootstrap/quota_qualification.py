"""MQ-7: qualify the fixed limit with one Lead, offline, and keep the paid run shut until four gates open.

Nothing here spends.  Every rehearsal runs on a counting fixture provider, a fixture Hub and a controlled
clock, and refuses anything else (:class:`OfflineOnly`).  What the module adds to MQ-1..MQ-6 is the part no
single store can prove alone:

* **The live gate.**  :func:`check_live_pilot_gates` names exactly which of the four conditions that must hold
  before a paid pilot are not yet met.  The review disposition after R's HOLD, the owner's MQ-D2 decision, the
  Hub owner's publication binding and the AP-D2 / Fleet #422 rollout each fail closed on their own, and an
  absent or half-filled record is never read as approval.  :func:`require_live_pilot_gates` is what a future
  live runner calls first; this module has no live path of its own.
* **Migration, then fence.**  :func:`reconcile_migration_state` reads the appointments that already hold
  roles, the provider's inventory and the retained provider history, and classifies every machine Fleet did not
  buy as ``pre-existing`` or ``independent``: a standalone host shares the physical and cost limits but is
  never adopted as managed capacity, and the host-mutation gate will not stop or terminate it.
  :func:`fence_legacy_writers` then advances the Fleet writer lease: the archived controller, the direct
  calibration launcher, the operator CLI and every superseded writer generation are fenced, and each is shown
  to be refused, with zero provider effect, when it tries to reserve, launch, stop or release.  The order is
  the point: the successor holds no lease until the old writers are fenced, so a new path cannot start first.
* **One bounded Lead qualification.**  :func:`rehearse_lead_qualification` drives the integrated stack end to
  end: reconcile, fence, one Lead launch, the task claim and a stored work receipt, a redacted Hub readback of
  the summary and the allocation comment, a verified drain and release, and the residual cost.
* **Safe reversal.**  :func:`rehearse_safe_rollback` reverses the migration in the order the allocation notes
  require: pause new starts, keep every receipt and the immutable provider history, leave running work alone,
  reconcile every allocation and its storage, and leave one writer.  The report says which allocation, if any,
  stays usable and what has to be true before the pilot may start again.

The reports are for the operator and name provider ids; the only thing published is the redacted register.  The
fixtures behind them (the numbers in :data:`ILLUSTRATIVE_DECISION`, the fixture destination, the policy commit)
are rehearsal values and approve nothing.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import astuple, dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Iterable, Mapping, Sequence

from .. import permissions as perms
from ..core.machine_quotas import (
    CLOSED_STATES,
    ControlledClock,
    CostBounds,
    DemandKey,
    MachineAsk,
    ProjectAssignment,
    QuotaError,
    ScopePath,
)
from ..engine import quota_authority as qa
from ..hosts.fleet_quota_writer import (
    Ec2TransportAdapterSpec,
    FaultInjectingCountingProvider,
    FleetAllocation,
    FleetQuotaRefused,
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    ProtectedFleetConfig,
    WriterIdentity,
)
from ..hosts.quota_recovery import (
    GONE,
    CleanupWatcher,
    HostMutationGuard,
    HostOwnershipClass,
    QuotaRecoveryCoordinator,
    RecoveryBook,
)
from ..hosts.quota_register import (
    AudiencePolicy,
    FixtureHub,
    MachineAllocationsPublisher,
    PrivacyViolation,
    RegisterDestination,
    assert_redacted,
)
from ..hosts.worker_checkpoint import Assignment, CheckpointStore
from ..hosts.worker_drain import DrainCoordinator, DrainStore
from ..hosts.worker_limits import LimitRequest
from ..hosts.worker_recovery import RecoveryLedger
from ..hosts.worker_retirement import RetirementStore
from ..runtime.launch import STATE_REDEEMED, active_holder, claim_role, custody_epoch
from ..worker_brief import WorkerBrief, render_brief
from .quota_launch import (
    HolderClaim,
    LaunchAppointmentAuthority,
    LaunchState,
    QuotaLaunchCoordinator,
    StartRequest,
    mint_appointment,
)

# ``worker_drain`` (imported above through the recovery module) puts ``deploy/aws`` on the import path.
from driver import OperationRecord, State  # noqa: E402
from driver.errors import DriverError  # noqa: E402

__all__ = [
    "AllocationCost", "AllocationReconciliation", "AllocationUsability", "FIXTURE_DESTINATION", "FenceReport",
    "GATE_NAMES", "GateStatus", "HostFinding", "HubApproval", "HubReadback", "ILLUSTRATIVE_DECISION",
    "IncumbentClaim", "LEGACY_WRITERS", "LegacyWriter", "LiveGateClosed", "LiveGateReport", "LivePilotGates",
    "MigrationReport", "OfflineBoardPublisher", "OfflineLaunchTransport", "OfflineOnly", "OfflineStack",
    "OfflineTaskDriver", "OfflineWorkSource", "PilotDecision", "QualificationRehearsalReport", "ReEntryCondition",
    "ResidualCost", "ReviewDisposition", "RolloutApproval", "SafeRollbackReport", "WriterCensus", "WriterProof",
    "check_live_pilot_gates", "fence_legacy_writers", "read_back_register", "reconcile_migration_state",
    "rehearse_lead_qualification", "rehearse_safe_rollback", "require_live_pilot_gates"]

HOUR = 3600
OFFLINE_EPOCH = 1_800_000_000.0
OFFLINE_POLICY_COMMIT = "a1b2c3d4" * 5
"""The commit the rehearsal's permission ledger claims to be read from. A fixture; it attests nothing."""

FLEET_WRITER_ID = "fleet-quota-writer"
UNATTRIBUTED_CLAIM = "unattributed-disposable-claim"
"""The marker a quarantined host keeps when its disposable claim named no allocation at all."""
OWNER = "owner"
"""The only actor whose word makes an owner decision (MQ-D2) an approval."""

_COMMIT = re.compile(r"[0-9a-f]{40}")
_BOARD = ("banodoco/otto", 174)


class LiveGateClosed(QuotaError):
    """A paid pilot was asked for while at least one of the four conditions is unmet."""


class OfflineOnly(QuotaError):
    """A rehearsal was handed something that could spend or publish for real."""


def _text(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _positive(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat()


# --------------------------------------------------------------------------- #
# The four gates that must open before any paid launch
# --------------------------------------------------------------------------- #

GATE_NAMES = ("r_review_disposition", "mq_d2_decision", "hub_owner_approval", "ap_and_fleet_rollout")
"""The four pre-pilot conditions, in the order the plan lists them."""

REVIEW_CLEARANCES = ("accept", "owner-amendment", "orchestrator-ruling")
"""The only recorded outcomes that clear a review HOLD: an independent ACCEPT on the exact candidate, a recorded
owner amendment to the accepted plan, or the orchestrator's ruling under the owner's delegation.
``guidance/workstreams/review.md`` lets nothing else add a round or close a blocking finding."""


@dataclass(frozen=True)
class ReviewDisposition:
    """How the closing review's HOLD was disposed of, on the exact candidate that would be qualified."""

    reviewed_candidate: str
    outcome: str
    recorded_in: str
    decided_by: str
    open_blocking_findings: int = 0

    def problems(self, candidate: str | None = None) -> tuple[str, ...]:
        found = []
        reviewed = isinstance(self.reviewed_candidate, str) and _COMMIT.fullmatch(self.reviewed_candidate) is not None
        if not reviewed:
            found.append("the reviewed candidate is not a full 40-character lowercase commit")
        if not (isinstance(candidate, str) and _COMMIT.fullmatch(candidate) is not None):
            found.append("the candidate being qualified is not a full 40-character lowercase commit")
        elif reviewed and candidate != self.reviewed_candidate:
            found.append(f"the disposition is for {self.reviewed_candidate[:8]}, not the candidate {candidate[:8]}")
        if self.outcome not in REVIEW_CLEARANCES:
            found.append(f"{self.outcome!r} does not clear the HOLD (one of {', '.join(REVIEW_CLEARANCES)})")
        if not _text(self.recorded_in):
            found.append("no link to the recorded ACCEPT, amendment or ruling")
        if not _text(self.decided_by):
            found.append("no one is named as having decided it")
        if self.open_blocking_findings != 0:
            found.append(f"{self.open_blocking_findings} blocking finding(s) are still open")
        return tuple(found)


@dataclass(frozen=True)
class PilotDecision:
    """The owner's MQ-D2 selection: where the pilot runs, what it may spend and who cleans up or reverses it.

    ``decided_by`` and ``recorded_in`` stay ``None`` on a draft; :meth:`problems` then lists them, so a
    draft can run a rehearsal and can never open the gate.  Delegation to a lane is MQ-8's, not this pilot's.
    """

    workspace: str
    portfolio: str
    release: str
    enabled_roles: tuple[str, ...]
    assignments: tuple[str, ...]
    ceilings: Mapping[str, int]
    venue: str
    host_class: str
    storage_gib: int
    lease_seconds: int
    lifetime_seconds: int
    max_machine_hours: float
    max_storage_gib: int
    hourly_rate_usd: float
    storage_gib_month_usd: float
    cleanup_owner: str
    rollback_owner: str
    decided_by: str | None = None
    recorded_in: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "enabled_roles", tuple(self.enabled_roles))
        object.__setattr__(self, "assignments", tuple(self.assignments))
        object.__setattr__(self, "ceilings", MappingProxyType(dict(self.ceilings)))

    @property
    def scope(self) -> ScopePath:
        return ScopePath(self.portfolio, self.workspace, self.release)

    def problems(self) -> tuple[str, ...]:
        found = [f"{name} is not set" for name in (
            "workspace", "portfolio", "release", "venue", "host_class", "cleanup_owner", "rollback_owner")
            if not _text(getattr(self, name))]
        if not self.enabled_roles or not all(_text(role) for role in self.enabled_roles):
            found.append("no role is enabled")
        if not self.assignments or not all(_text(run) for run in self.assignments):
            found.append("no project run is assigned")
        scope_keys = self.scope.keys() if all(_text(v) for v in (self.workspace, self.portfolio, self.release)) else {}
        for level, key in scope_keys.items():
            if not isinstance(self.ceilings.get(key), int) or self.ceilings[key] < 1:
                found.append(f"no positive {level} ceiling is set ({key})")
        for name in ("storage_gib", "lease_seconds", "lifetime_seconds", "max_machine_hours", "max_storage_gib",
                     "hourly_rate_usd", "storage_gib_month_usd"):
            if not _positive(getattr(self, name)):
                found.append(f"{name} is not a positive number")
        if _positive(self.lease_seconds) and _positive(self.lifetime_seconds) and self.lease_seconds > self.lifetime_seconds:
            found.append("a lease is longer than the machine's lifetime")
        if (_positive(self.max_machine_hours) and _positive(self.lifetime_seconds)
                and self.lifetime_seconds / HOUR > self.max_machine_hours):
            found.append("one machine's lifetime exceeds the machine-hour ceiling")
        if (_positive(self.max_storage_gib) and _positive(self.storage_gib)
                and self.storage_gib > self.max_storage_gib):
            found.append("one machine's disk exceeds the storage ceiling")
        if self.decided_by != OWNER:
            found.append(f"not decided by the {OWNER} (decided_by={self.decided_by!r})")
        if not _text(self.recorded_in):
            found.append("no link to the recorded decision")
        return tuple(found)

    def to_config(self, *, policy_version: int = 1, expires_at: float) -> ProtectedFleetConfig:
        """The draft Fleet configuration these numbers describe. Production stays off; the owner pins and installs it."""

        return ProtectedFleetConfig(
            policy_version=policy_version, expires_at=expires_at, ceilings=dict(self.ceilings),
            cost_bounds=CostBounds(
                host_class=self.host_class, hourly_rate_usd=self.hourly_rate_usd,
                storage_gib_month_usd=self.storage_gib_month_usd, max_machine_hours=self.max_machine_hours,
                max_storage_gib=self.max_storage_gib, max_lease_seconds=self.lease_seconds,
                max_total_lifetime_seconds=self.lifetime_seconds),
            allowed_host_classes=(self.host_class,), production_enabled=False)


@dataclass(frozen=True)
class HubApproval:
    """The Hub owner's approved publication binding: destination, audience, publisher and recovery contact."""

    destination: RegisterDestination | None = None
    approved_by: str | None = None
    recorded_in: str | None = None

    def problems(self) -> tuple[str, ...]:
        if not isinstance(self.destination, RegisterDestination):
            return ("no destination", "no approved audience", "no authorized publisher", "no recovery contact")
        found = []
        if self.approved_by != self.destination.hub_owner:
            found.append(f"not approved by the Hub owner {self.destination.hub_owner!r}")
        if not _text(self.recorded_in):
            found.append("no link to the recorded approval")
        return tuple(found)


@dataclass(frozen=True)
class RolloutApproval:
    """AP-D2 (#175) and Fleet #422's live controller path: the adapter, store, fencing and P4 gates.

    ``adapter_gaps_closed`` must name every port method :class:`Ec2TransportAdapterSpec` still lists as a gap.
    """

    ap_d2_receipt: str | None = None
    fleet_422_receipt: str | None = None
    live_adapter_ref: str | None = None
    adapter_gaps_closed: tuple[str, ...] = ()
    distributed_store_ref: str | None = None
    iam_writer_fencing_ref: str | None = None
    p4_rs4_ref: str | None = None
    p4_p4_6_ref: str | None = None

    def problems(self) -> tuple[str, ...]:
        found = [f"{name} is not recorded" for name in (
            "ap_d2_receipt", "fleet_422_receipt", "live_adapter_ref", "distributed_store_ref",
            "iam_writer_fencing_ref", "p4_rs4_ref", "p4_p4_6_ref") if not _text(getattr(self, name))]
        still_open = sorted({gap.port_method for gap in Ec2TransportAdapterSpec().gaps} - set(self.adapter_gaps_closed))
        if still_open:
            found.append(f"adapter gaps still open: {', '.join(still_open)}")
        return tuple(found)


@dataclass(frozen=True)
class LivePilotGates:
    """What has been recorded for each gate. Everything defaults to absent, and absent is closed."""

    r_review_disposition: ReviewDisposition | None = None
    mq_d2_decision: PilotDecision | None = None
    hub_owner_approval: HubApproval | None = None
    ap_and_fleet_rollout: RolloutApproval | None = None


_GATE_TYPES = {"r_review_disposition": ReviewDisposition, "mq_d2_decision": PilotDecision,
               "hub_owner_approval": HubApproval, "ap_and_fleet_rollout": RolloutApproval}


@dataclass(frozen=True)
class GateStatus:
    name: str
    approved: bool
    problems: tuple[str, ...]


@dataclass(frozen=True)
class LiveGateReport:
    gates: tuple[GateStatus, ...]

    @property
    def open(self) -> bool:
        return all(gate.approved for gate in self.gates)

    @property
    def missing(self) -> tuple[str, ...]:
        """Exactly the gates that are not approved, in the plan's order."""

        return tuple(gate.name for gate in self.gates if not gate.approved)

    def problems_of(self, name: str) -> tuple[str, ...]:
        return next(gate.problems for gate in self.gates if gate.name == name)


def check_live_pilot_gates(gates: LivePilotGates | None = None, *, candidate: str | None = None) -> LiveGateReport:
    """Judge all four gates. Reads only, and never raises: a missing record is a closed gate.

    ``candidate`` is the commit about to be qualified, as a full 40-character lowercase SHA. The review
    disposition must name exactly that SHA: an omitted, shortened, extended or other commit leaves it closed.
    """

    gates = gates or LivePilotGates()
    statuses = []
    for name in GATE_NAMES:
        record = getattr(gates, name)
        if record is None:
            problems: tuple[str, ...] = ("not recorded",)
        elif not isinstance(record, _GATE_TYPES[name]):
            problems = (f"not a {_GATE_TYPES[name].__name__}",)
        elif isinstance(record, ReviewDisposition):
            problems = record.problems(candidate)
        else:
            problems = record.problems()
        statuses.append(GateStatus(name, not problems, problems))
    return LiveGateReport(tuple(statuses))


def require_live_pilot_gates(gates: LivePilotGates | None = None, *, candidate: str | None = None) -> LiveGateReport:
    """What a live runner calls before it does anything: the report if all four gates are open, else a refusal."""

    report = check_live_pilot_gates(gates, candidate=candidate)
    if not report.open:
        raise LiveGateClosed("live-gates-closed", "the paid pilot may not start; unmet: " + "; ".join(
            f"{gate.name} ({'; '.join(gate.problems)})" for gate in report.gates if not gate.approved))
    return report


# --------------------------------------------------------------------------- #
# Offline stand-ins for what the integrated stack talks to
# --------------------------------------------------------------------------- #

class OfflineLaunchTransport:
    """Delivers nothing anywhere. Idempotent on the delivery key and able to read a delivery back."""

    def __init__(self) -> None:
        self.payloads: list[Any] = []
        self.accepted: dict[str, str] = {}

    def deliver(self, payload: Any, *, delivery_key: str) -> str:
        if delivery_key not in self.accepted:
            self.payloads.append(payload)
            self.accepted[delivery_key] = f"delivery-{len(self.payloads)}"
        return self.accepted[delivery_key]

    def lookup_delivery(self, delivery_key: str) -> str | None:
        return self.accepted.get(delivery_key)


class OfflineBoardPublisher:
    """A board that dedupes by intent, so a replayed reply is never a second comment."""

    def __init__(self) -> None:
        self.calls = 0
        self.posts: dict[str, str] = {}

    def publish_receipt(self, intent_id: str, text: str) -> str:
        self.calls += 1
        self.posts.setdefault(intent_id, text)
        return f"comment-{list(self.posts).index(intent_id) + 1}"


class OfflineWorkSource:
    """Who claimed which project's work on which machine: one claim per ``(allocation_id, project)``.

    A project is named by the project run it was claimed under, or by the task its assignment carries.
    With a ``project`` the answer is that project's own claim and never a sibling's; without one it is the
    machine's only claim, or ``None`` when no one claimed it or the claims on it are ambiguous.
    """

    def __init__(self) -> None:
        self.claims: dict[tuple[str, str], Assignment] = {}

    def claim(self, allocation_id: str, assignment: Assignment, project: str | None = None) -> None:
        self.claims[(allocation_id, project if project is not None else assignment.task)] = assignment

    def claimed_work(self, allocation_id: str, project: str | None = None) -> Assignment | None:
        if project is not None:
            exact = self.claims.get((allocation_id, project))
            if exact is not None:
                return exact
            named = [a for (allocation, _), a in self.claims.items() if allocation == allocation_id and a.task == project]
            return named[0] if len(named) == 1 else None
        on_machine = [a for (allocation, _), a in self.claims.items() if allocation == allocation_id]
        return on_machine[0] if len(on_machine) == 1 else None


class OfflineTaskDriver:
    """The task adapter's shape over the fixture provider: ``stop`` stops the whole host and the job with it."""

    def __init__(self, provider: FaultInjectingCountingProvider) -> None:
        self.provider = provider
        self.records: dict[str, OperationRecord] = {}
        self.stop_calls: list[str] = []

    def bind(self, allocation: FleetAllocation, assignment: Assignment) -> None:
        ident = allocation.identity
        self.records[ident.operation_id] = OperationRecord(
            operation_id=ident.operation_id, attempt_id=ident.attempt_id, generation=ident.generation,
            workspace=assignment.workspace, task=assignment.task, run=allocation.demand.project_run,
            cluster=allocation.provider_host_id, task_definition="td", fingerprint="fp", client_token="ct",
            started_by="otto", state=State.RUNNING,
            resource_id=f"otto-ec2/{allocation.provider_host_id}/job-{ident.operation_id}/cmd-1")

    @staticmethod
    def host_of(operation_id: str, resource_id: str) -> str:
        return resource_id.split("/")[1]

    def running(self, operation_id: str) -> bool:
        return self.records[operation_id].state == State.RUNNING

    def inspect(self, operation_id: str) -> Mapping[str, Any]:
        if operation_id not in self.records:
            raise DriverError("no durable record")
        return self.records[operation_id].to_dict()

    reconcile = inspect

    def drain(self, operation_id: str, *, checkpoint_ref: str) -> Mapping[str, Any]:
        self.records[operation_id].checkpoint_ref = checkpoint_ref
        return self.inspect(operation_id)

    def stop(self, operation_id: str, *, reason: str, expected_resource_id: str = "") -> Mapping[str, Any]:
        self.stop_calls.append(operation_id)
        record = self.records[operation_id]
        self.provider.stop_host(self.host_of(operation_id, record.resource_id))
        record.state, record.stopped_at = State.STOPPED, _iso(OFFLINE_EPOCH)
        return self.inspect(operation_id)


def _brief(run: str) -> WorkerBrief:
    return render_brief(
        creator="lead-qualification", reply_to=f"issue-{_BOARD[1]}", outcome=f"Qualify the fixed limit with {run}",
        repository=_BOARD[0], base_sha="a" * 40, branch=f"work/{run}", commit_policy="one commit, no push",
        proof=["the focused qualification checks pass"], role_ref="roles/lead", role_revision="rev1",
        role_text="Run one bounded qualification and stop.", lane_ref="releases/release", lane_revision="rev1",
        lane_text="Keep the release green.", escalation="Ask the Chairman.",
        stop_rules="Stop at a failing check.", helper_policy="No helpers.")


ILLUSTRATIVE_DECISION = PilotDecision(
    workspace="studio", portfolio="acme", release="r1", enabled_roles=("lead",),
    assignments=("mq7-lead-pilot", "mq7-after-pause"),
    ceilings={"portfolio:acme": 8, "workspace:studio": 4, "release:studio/r1": 2},
    venue="offline-fixture", host_class="medium", storage_gib=50, lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR,
    max_machine_hours=400, max_storage_gib=4000, hourly_rate_usd=0.05, storage_gib_month_usd=0.08,
    cleanup_owner="rita", rollback_owner="chairman")
"""Fixture numbers for the rehearsal. Every one is illustrative and unapproved: ``decided_by`` is ``None``."""

FIXTURE_DESTINATION = RegisterDestination(
    repository="fixture-org/otto-hub", issue=1, hub_owner="fixture-hub-owner", approved_audience="fixture-audience",
    authorized_writer="fixture-register-bot", recovery_contact="fixture-operator")
"""A destination that exists only in :class:`~otto.hosts.quota_register.FixtureHub`. It names no real Hub."""


# --------------------------------------------------------------------------- #
# Legacy writers
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class LegacyWriter:
    """One code path that bought or changed machines before Fleet held the one lease."""

    writer_id: str
    entry_point: str
    kind: str
    generation: int = 1

    @property
    def identity(self) -> WriterIdentity:
        return WriterIdentity(self.writer_id, self.generation)


LEGACY_WRITERS = (
    LegacyWriter("legacy-fleet-baseline-controller", "deploy/aws/fleet-baseline/controller/index.py",
                 "archived-controller"),
    LegacyWriter("legacy-calibration-ec2", "otto/calibration/ec2.py", "direct-calibration-launch"),
    LegacyWriter("legacy-ec2-operator-cli", "deploy/aws/driver/ec2_cli.py", "operator-start-attach-restart"),
)
"""The writers the allocation notes name, plus the operator CLI that launches, starts, stops and extends hosts."""


@dataclass(frozen=True)
class WriterProof:
    """What one fenced writer was observed to do. ``cannot_spend`` is the claim: refused everywhere, no effect."""

    writer: WriterIdentity
    reserve: str | None
    stop: str | None
    release: str | None
    effects: bool

    @property
    def fenced(self) -> bool:
        tried = [code for code in (self.reserve, self.stop, self.release) if code is not None]
        return self.reserve == "writer-fenced" and all(code == "writer-fenced" for code in tried)

    @property
    def cannot_spend(self) -> bool:
        return self.fenced and not self.effects


@dataclass(frozen=True)
class FenceReport:
    successor: WriterIdentity
    fenced: tuple[WriterIdentity, ...]
    proofs: tuple[WriterProof, ...]
    successor_admitted: bool
    enforcement_gaps: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return (self.successor_admitted and all(proof.cannot_spend for proof in self.proofs)
                and {proof.writer for proof in self.proofs} == set(self.fenced))


def _admits(store: FleetQuotaStore, writer: WriterIdentity, config_digest: str) -> bool:
    """Would the store let ``writer`` write now? An empty transaction: it changes nothing."""

    try:
        with store.transaction(writer, config_digest):
            return True
    except FleetQuotaRefused as refusal:
        if refusal.code == "writer-fenced":
            return False
        raise


def fence_legacy_writers(*, store: FleetQuotaStore, config: ProtectedFleetConfig, successor: WriterIdentity,
                         now: float, superseded: Iterable[WriterIdentity] = (),
                         legacy: Sequence[LegacyWriter] = LEGACY_WRITERS,
                         prove: Callable[[WriterIdentity], WriterProof] | None = None) -> FenceReport:
    """Fence every old writer, then give the successor the lease. Safe to repeat.

    Each legacy entry point and each superseded generation is fenced up to its own generation, so none can be
    handed the lease again; the lease then advances to ``successor``. ``prove`` is called once per fenced
    identity and must try that writer against the real store.
    """

    entries = {writer.identity: writer for writer in legacy}
    fenced = tuple(dict.fromkeys([*entries, *superseded]))
    for identity in fenced:
        if identity.writer_id == successor.writer_id and identity.generation >= successor.generation:
            raise QuotaError("invalid-value", f"{identity.writer_id} generation {identity.generation} is not older "
                                              f"than the successor, generation {successor.generation}")
    for identity in fenced:
        entry = entries.get(identity)
        store.fence(identity, f"MQ-7 migration: {entry.entry_point if entry else 'superseded writer generation'}", now)
    store.activate(config, successor, now)
    return FenceReport(
        successor, fenced, tuple(prove(identity) for identity in fenced) if prove else (),
        _admits(store, successor, config.digest),
        tuple(f"{writer.entry_point} ({writer.kind}) is fenced at the Fleet lease; its own code is not changed here, "
              "so it must be removed or routed through admission by the AP-D2 / Fleet #422 rollout"
              for writer in legacy))


@dataclass(frozen=True)
class WriterCensus:
    """Which writers the store admits right now. One writer is the only acceptable answer."""

    admitted: tuple[WriterIdentity, ...]
    refused: tuple[WriterIdentity, ...]
    proofs: tuple[WriterProof, ...]

    @property
    def single_writer(self) -> bool:
        return len(self.admitted) == 1 and all(proof.cannot_spend for proof in self.proofs)


# --------------------------------------------------------------------------- #
# Migration reconciliation
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class IncumbentClaim:
    """An appointment that already holds (or once held) a role slot."""

    appointment_id: str
    slot: str
    role: str
    claimant: str | None
    epoch: int
    live: bool


@dataclass(frozen=True)
class HostFinding:
    """One machine the provider shows. ``classification`` is ``managed`` only for a machine Fleet itself bought."""

    host_id: str
    provider_state: str
    classification: str
    allocation_id: str | None = None
    detail: str = ""


@dataclass(frozen=True)
class MigrationReport:
    inventory_complete: bool
    incumbents: tuple[IncumbentClaim, ...]
    hosts: tuple[HostFinding, ...]
    history: Mapping[str, tuple[tuple[int, str, float, str], ...]]
    uncertain_supply: tuple[str, ...]
    release_unrecorded: tuple[str, ...]
    quarantined: tuple[str, ...]
    blockers: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return not self.blockers

    @property
    def live_incumbents(self) -> tuple[IncumbentClaim, ...]:
        return tuple(claim for claim in self.incumbents if claim.live)

    @property
    def unmanaged(self) -> tuple[HostFinding, ...]:
        return tuple(host for host in self.hosts if host.classification != "managed")

    @property
    def history_events(self) -> int:
        return sum(len(events) for events in self.history.values())

    def history_preserved_in(self, later: "MigrationReport | Mapping[str, tuple]") -> bool:
        """True if every event read here is still the same event, in the same place, in ``later``."""

        other = later.history if isinstance(later, MigrationReport) else later
        return all(other.get(allocation_id, ())[:len(events)] == events for allocation_id, events in self.history.items())


def _history_of(store: FleetQuotaStore) -> dict[str, tuple[tuple[int, str, float, str], ...]]:
    return {allocation.allocation_id: tuple((event.sequence, event.event, event.at, event.actor)
                                            for event in store.history(allocation.allocation_id))
            for allocation in store.allocations()}


def reconcile_migration_state(*, state: LaunchState, store: FleetQuotaStore, guard: HostMutationGuard,
                              independent_hosts: Iterable[str] = ()) -> MigrationReport:
    """Read what exists before the new path is enabled, and classify every machine Fleet did not buy.

    Reads appointments, custody, the quota store and its provider history, and the provider inventory. The
    only thing written is an ownership class in the host-mutation book, and only a *protective* one: an
    unmanaged host becomes ``pre-existing`` (or ``independent`` if named), a host already marked shared or
    local keeps its mark, and a host claimed disposable for an allocation Fleet never made is demoted. Nothing
    is ever promoted to managed capacity. Blockers: an incomplete inventory, and any row that Fleet and the
    provider disagree about.
    """

    named_independent = frozenset(independent_hosts)
    incumbents = []
    for appointment in state.appointments.all():
        if appointment.state != STATE_REDEEMED:
            continue
        holder = active_holder(state.custody, appointment.slot)
        live = (holder is not None and holder.get("appointment_id") == appointment.appointment_id
                and holder.get("receipt_id") == appointment.claim_receipt_id)
        incumbents.append(IncumbentClaim(
            appointment.appointment_id, appointment.slot, appointment.role, appointment.redeemed_by,
            int(holder["epoch"]) if live else custody_epoch(state.custody, appointment.slot), live))

    inventory = guard.list_inventory()
    allocations = store.allocations()
    by_token = {allocation.provider_token: allocation for allocation in allocations}
    history = _history_of(store)
    known = frozenset(allocation.allocation_id for allocation in allocations)
    blockers: list[str] = []
    quarantined: list[str] = []
    if not inventory.complete:
        blockers.append("inventory-incomplete: absence from the provider's list proves nothing")

    hosts = []
    for host in inventory.hosts:
        allocation = by_token.get(host.token)
        if allocation is not None:
            hosts.append(HostFinding(host.host_id, host.state, "managed", allocation.allocation_id))
            continue
        if host.state in GONE:
            continue
        record = guard.record(host.host_id)
        if record is not None and (record.ownership is HostOwnershipClass.EXCLUSIVE_DISPOSABLE
                                   or (record.allocation_id is not None and record.allocation_id not in known)):
            # The book calls this host disposable, or ties it to an allocation Fleet never made, yet no Fleet
            # allocation's token is this host's. A disposable claim is demoted, but the marker stays, so the
            # dispute is reported on every read until someone reclassifies the host without it.
            if record.ownership is HostOwnershipClass.EXCLUSIVE_DISPOSABLE:
                record = guard.register(host.host_id, HostOwnershipClass.PRE_EXISTING,
                                        allocation_id=record.allocation_id or UNATTRIBUTED_CLAIM)
            quarantined.append(host.host_id)
            blockers.append(f"disputed:{host.host_id}: the host book ties it to {record.allocation_id}, which no "
                            "Fleet allocation backs; it is protected, and stays blocked until its owner "
                            "reclassifies it")
            hosts.append(HostFinding(host.host_id, host.state, record.ownership.value, None,
                                     "quarantined: an ownership claim with no Fleet allocation behind it"))
            continue
        if record is not None and record.ownership not in (HostOwnershipClass.PRE_EXISTING,
                                                           HostOwnershipClass.INDEPENDENT):
            hosts.append(HostFinding(host.host_id, host.state, record.ownership.value, None,
                                     f"already classified {record.ownership.value}; left as it was"))
            continue
        ownership = (HostOwnershipClass.INDEPENDENT if host.host_id in named_independent
                     or (record is not None and record.ownership is HostOwnershipClass.INDEPENDENT)
                     else HostOwnershipClass.PRE_EXISTING)
        if record is None or record.ownership is not ownership:
            guard.register(host.host_id, ownership)
        hosts.append(HostFinding(host.host_id, host.state, ownership.value, None,
                                 "standalone: shares the limits, is never managed capacity"))

    live_hosts = {host.token: host for host in inventory.hosts}
    uncertain, unrecorded = [], []
    for allocation in allocations:
        host = live_hosts.get(allocation.provider_token)
        if not history[allocation.allocation_id]:
            quarantined.append(allocation.allocation_id)
            blockers.append(f"disputed:{allocation.allocation_id}: no provider history is retained for it")
        if allocation.state in ("reserved", "booting", "uncertain"):
            uncertain.append(allocation.allocation_id)
        if allocation.counted:
            if host is None and inventory.complete and allocation.state not in ("reserved", "uncertain"):
                quarantined.append(allocation.allocation_id)
                blockers.append(f"disputed:{allocation.allocation_id}: Fleet holds a slot but the complete inventory "
                                "shows no such machine")
            elif host is not None and host.state in GONE:
                unrecorded.append(allocation.allocation_id)
        elif allocation.state in CLOSED_STATES and host is not None and host.state not in GONE:
            quarantined.append(allocation.allocation_id)
            blockers.append(f"disputed:{allocation.allocation_id}: Fleet says released but the provider shows the "
                            f"machine {host.state}")
    return MigrationReport(inventory.complete, tuple(incumbents), tuple(hosts), MappingProxyType(history),
                           tuple(uncertain), tuple(unrecorded), tuple(dict.fromkeys(quarantined)), tuple(blockers))


# --------------------------------------------------------------------------- #
# The offline integrated stack
# --------------------------------------------------------------------------- #

def _rules(roles: Iterable[str]) -> str:
    return perms.PACKAGED_PERMISSIONS_TOML + "".join(
        f'\n[[rules]]\nid = "{role}-allocate"\nactor = "{role}"\naction = "fleet.lifecycle"\n'
        'decision = "go"\nnotify = "daily_flag"\n' for role in roles)


class OfflineStack:
    """Every real part of the integrated quota stack over fixtures, in one place.

    Real: the appointment and custody stores, the permission resolver, the SQLite Fleet store and writer, the
    host-mutation gate, the drain, retirement and recovery stores, the launch coordinator and the register
    publisher. Fixtures: a counting provider, a task adapter, a delivery transport, a board, a Hub and a clock.
    The store starts under the *predecessor* writer generation; the successor holds no lease until
    :func:`fence_legacy_writers` has run, so the new path cannot be used out of order.
    """

    def __init__(self, root: str | Path, decision: PilotDecision = ILLUSTRATIVE_DECISION, *,
                 destination: RegisterDestination = FIXTURE_DESTINATION, start: float = OFFLINE_EPOCH) -> None:
        self.root, self.decision, self.destination = Path(root), decision, destination
        self.root.mkdir(parents=True, exist_ok=True)
        self.clock = ControlledClock(start)
        self.provider = FaultInjectingCountingProvider()
        draft = decision.to_config(expires_at=start + 1000 * HOUR)
        self.config = ProtectedFleetConfig.verify(draft.to_bytes(), hashlib.sha256(draft.to_bytes()).hexdigest(),
                                                  now=start)
        self.runtime_config = self.config
        self.predecessor = WriterIdentity(FLEET_WRITER_ID, 1)
        self.successor = WriterIdentity(FLEET_WRITER_ID, 2)
        self.store = FleetQuotaStore.provision(self.root / "fleet.db", self.config, self.predecessor, start)
        self.workspace_root = str(self.root / "workspace")
        self.state = LaunchState(self.root / "state", decision.workspace)
        trusted = qa.TrustedLedger(perms.parse_source(_rules(decision.enabled_roles)), commit=OFFLINE_POLICY_COMMIT,
                                   source="enrolled", path=".otto/permissions.toml")
        self.authority = LaunchAppointmentAuthority(
            state=self.state, portfolio=decision.portfolio, trusted=trusted, pinned_commit=OFFLINE_POLICY_COMMIT,
            clock=self.clock, allowed_slots=self.config.allowed_slots)
        self.book = RecoveryBook(self.root / "book.db")
        self.guard = HostMutationGuard(self.provider, self.book, clock=self.clock)
        self.checkpoints = CheckpointStore(self.root / "checkpoints")
        self.drains = DrainCoordinator(DrainStore(self.root / "drain.json"), clock=self.clock)
        self.retirements = RetirementStore(self.root / "retirement")
        self.recoveries = RecoveryLedger(self.root / "recoveries")
        self.work, self.driver = OfflineWorkSource(), OfflineTaskDriver(self.provider)
        self.transport, self.board = OfflineLaunchTransport(), OfflineBoardPublisher()
        self.hub = FixtureHub(writer=destination.authorized_writer, repository=destination.repository,
                              issue=destination.issue, visibility=destination.approved_audience)
        self.audience = AudiencePolicy()
        self.audience.verify(destination, observed_visibility=destination.approved_audience,
                             verified_by=destination.hub_owner)
        self.register = MachineAllocationsPublisher(
            store=FleetQuotaStore(self.store.path), ceilings=self.config.ceilings, destination=destination,
            audience=self.audience, hub=self.hub, clock=self.clock, state_dir=self.root / "register")
        self.paused = False
        self._wire()

    # ----- wiring -----------------------------------------------------------------------------------------

    def writer_for(self, identity: WriterIdentity, config: ProtectedFleetConfig | None = None) -> FleetQuotaWriter:
        return FleetQuotaWriter(
            config=config or self.runtime_config, store=FleetQuotaStore(self.store.path), provider=self.guard,
            authority=self.authority, writer=identity, clock=self.clock, checkpoint=self.provider.checkpoint)

    def _wire(self) -> None:
        self.fleet, self.recovery, self.coordinator = self.controller()

    def controller(self, config: ProtectedFleetConfig | None = None
                   ) -> tuple[FleetQuotaWriter, QuotaRecoveryCoordinator, QuotaLaunchCoordinator]:
        """A controller of this one store: a writer of the successor generation, and the coordinators over it.

        ``config`` is the document that controller was started with; a second controller keeps whichever one it
        began with, which is why a pause has to live in the store and not only in the stack's own writers.
        """

        fleet = self.writer_for(self.successor, config)
        recovery = QuotaRecoveryCoordinator(
            writer=fleet, store=FleetQuotaStore(self.store.path), guard=self.guard, authority=self.authority,
            checkpoints=self.checkpoints, drains=self.drains, retirements=self.retirements,
            recoveries=self.recoveries, work=self.work, clock=self.clock, task_driver=self.driver,
            host_of=self.driver.host_of)
        coordinator = QuotaLaunchCoordinator(
            state=self.state, authority=self.authority, fleet=fleet, store=FleetQuotaStore(self.store.path),
            transport=self.transport, publisher=self.board, clock=self.clock, workspace_root=self.workspace_root,
            recovery=recovery)
        return fleet, recovery, coordinator

    def pause_new_starts(self, *, reason: str, actor: str) -> ProtectedFleetConfig:
        """Pause new starts in the store itself, for every controller, and verify this stack's writers for cleanup only.

        The store's pause binds a controller already running on the original document and one restarted later;
        the cleanup-only document keeps this stack's own writers from starting anything even if it is lifted.
        Cleanup keeps working under both.
        """

        self.store.pause_starts(reason=reason, actor=actor, now=self.clock())
        self.runtime_config = ProtectedFleetConfig.verify(
            self.config.to_bytes(), self.config.digest, now=self.clock(), cleanup_only=True)
        self.paused = True
        self._wire()
        return self.runtime_config

    def assert_offline(self) -> None:
        """Refuse to rehearse over anything that could spend or publish for real."""

        if not isinstance(self.provider, FaultInjectingCountingProvider) or self.provider.fixture is not True:
            raise OfflineOnly("provider-not-fixture", "the rehearsal runs on the counting fixture provider only")
        if self.config.production_enabled or self.runtime_config.production_enabled:
            raise OfflineOnly("production-enabled", "the rehearsal configuration must keep production disabled")
        if not isinstance(self.hub, FixtureHub):
            raise OfflineOnly("hub-not-fixture", "the rehearsal publishes to the fixture Hub only")

    # ----- who and what ---------------------------------------------------------------------------------------

    @property
    def ask(self) -> MachineAsk:
        d = self.decision
        return MachineAsk(d.host_class, d.lease_seconds, d.lifetime_seconds, d.storage_gib)

    def appoint(self, role: str, target: str, claimant: str, *, release: str | None = None,
                lane: str | None = None, issued_by: str | None = None) -> HolderClaim:
        """Mint and really redeem one appointment; return the claim its holder presents."""

        appointment = mint_appointment(self.state, workspace_root=self.workspace_root, role=role, target=target,
                                       at=self.clock(), release=release, lane=lane, claimant=claimant)
        self.state.ledger.declare(appointment.appointment_id, issued_by=issued_by)
        payload = claim_role(appointment_id=appointment.appointment_id, claimant=claimant,
                             state_dir=self.state.directory, now=_iso(self.clock()))
        if not payload["ok"]:
            raise QuotaError("appointment-unclaimed", f"{claimant} could not claim {role}@{target}: {payload}")
        return HolderClaim.from_payload(payload)

    def assign(self, run: str) -> DemandKey:
        """Accept ``run`` as direct Lead work in the pilot scope."""

        scope = self.decision.scope
        self.state.ledger.assign(ProjectAssignment(
            workspace=scope.workspace, project_run=run, project_slug=run, scope=scope, state="runnable",
            direct_lead_allowed=True))
        return DemandKey(scope.workspace, run)

    def request(self, run: str, *, attempt: str = "a1") -> StartRequest:
        return StartRequest(demand=DemandKey(self.decision.workspace, run), scope=self.decision.scope,
                            operation_id=f"op-{run}", attempt_id=attempt, ask=self.ask, brief=_brief(run))

    def work_for(self, run: str, holder: str) -> Assignment:
        return Assignment(attempt_id=f"w-{run}", run="run-1", task=f"MQ-7/{run}", workspace=self.decision.workspace,
                          repo=_BOARD[0], issue=_BOARD[1], generation=1, holder=holder)

    def secrets(self) -> tuple[str, ...]:
        """Every provider-side value that must never reach the Hub."""

        values = [self.config.digest]
        for allocation in self.store.allocations():
            values += [allocation.provider_token, allocation.provider_host_id or ""]
        return tuple(value for value in values if value)

    # ----- writers ---------------------------------------------------------------------------------------------

    def prove_fenced(self, identity: WriterIdentity, allocation_id: str | None = None) -> WriterProof:
        """Try ``identity`` against the real store: reserve (and stop and release, given a machine). It must buy nothing."""

        provider = self.provider
        before = (provider.provision_calls, provider.purchases, provider.charges, provider.stop_calls,
                  provider.release_calls, len(self.store.allocations()))
        writer = self.writer_for(identity)
        probe = FleetRequest(
            demand=DemandKey(self.decision.workspace, "fence-probe"), scope=self.decision.scope,
            identity=LimitRequest("op-fence-probe", "a1", 1), ask=self.ask, requester="fence-probe",
            holder="fence-probe", cleanup_owner="fence-probe", authority_token="fence-probe:0")
        reserve = writer.reserve_and_launch(probe).code
        codes: dict[str, str | None] = {"stop": None, "release": None}
        if allocation_id is not None:
            for action, call in (("stop", writer.stop_host), ("release", writer.release_host)):
                try:
                    call(allocation_id, actor="fence-probe", authority_token="fence-probe:0")
                    codes[action] = "allowed"
                except FleetQuotaRefused as refusal:
                    codes[action] = refusal.code
        after = (provider.provision_calls, provider.purchases, provider.charges, provider.stop_calls,
                 provider.release_calls, len(self.store.allocations()))
        return WriterProof(identity, reserve, codes["stop"], codes["release"], before != after)

    def fence_legacy(self) -> FenceReport:
        return fence_legacy_writers(
            store=self.store, config=self.config, successor=self.successor, now=self.clock(),
            superseded=(self.predecessor,), prove=self.prove_fenced)

    def writer_census(self, allocation_id: str | None = None) -> WriterCensus:
        """Which of every known writer the store admits now, with each refused one shown unable to spend."""

        known = (*(writer.identity for writer in LEGACY_WRITERS), self.predecessor, self.successor)
        admitted = tuple(identity for identity in known if _admits(self.store, identity, self.config.digest))
        refused = tuple(identity for identity in known if identity not in admitted)
        return WriterCensus(admitted, refused, tuple(self.prove_fenced(identity, allocation_id)
                                                     for identity in refused))

    def migration(self, independent_hosts: Iterable[str] = ()) -> MigrationReport:
        return reconcile_migration_state(state=self.state, store=FleetQuotaStore(self.store.path), guard=self.guard,
                                         independent_hosts=independent_hosts)


# --------------------------------------------------------------------------- #
# Hub readback and residual cost
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class HubReadback:
    """What a reader of the fixture Hub sees, and whether anything private is in it."""

    synced: bool
    current: bool
    fleet_revision: int | None
    comments: int
    statuses: tuple[str, ...]
    holders: tuple[str, ...]
    machines: int | None
    redacted: bool
    leak: str | None
    pending: tuple[str, ...]


_STATUS = re.compile(r"### Machine allocation `[^`]+` - \*\*(.+?)\*\*")
_HOLDER = re.compile(r"\| (?:Current|Last) holder \| (.+?) \|")
_MACHINES = re.compile(r"\*\*(\d+) machine\(s\)\*\* hold a slot")
_REVISION = re.compile(r"\*\*Fleet revision:\*\* (\d+)")


def read_back_register(stack: OfflineStack, *, sync: bool = True) -> HubReadback:
    """Publish the register to the fixture Hub (unless ``sync`` is false) and read the summary and comments back."""

    destination, hub = stack.destination, stack.hub
    report = stack.register.sync() if sync else None
    comments = [c for c in hub.comments_of(destination.repository, destination.issue)
                if "Machine allocation" in c.body]
    body = hub.body_of(destination.repository, destination.issue)
    leak = None
    try:
        assert_redacted(hub.dump(), secrets=stack.secrets())
    except PrivacyViolation as violation:
        leak = violation.detail
    total, revision = _MACHINES.search(body), _REVISION.search(body)
    return HubReadback(
        synced=report.ok if report else False, current=report.current if report else False,
        fleet_revision=int(revision.group(1)) if revision else None, comments=len(comments),
        statuses=tuple(m.group(1) for c in comments for m in [_STATUS.search(c.body)] if m),
        holders=tuple(m.group(1) for c in comments for m in [_HOLDER.search(c.body)] if m),
        machines=int(total.group(1)) if total else None, redacted=leak is None, leak=leak,
        pending=report.pending if report else stack.register.pending())


@dataclass(frozen=True)
class AllocationCost:
    """``held_storage_gib`` is the disk of a machine still holding its slot; ``retained_storage_gib`` is what a
    released machine still bills."""

    allocation_id: str
    machine_hours: float
    machine_cost_usd: float
    held_storage_gib: int
    held_storage_monthly_usd: float
    retained_storage_gib: int
    retained_storage_monthly_usd: float
    still_accruing: bool
    worst_case_further_hours: float


@dataclass(frozen=True)
class ResidualCost:
    """Estimated spend so far and what could still accrue, priced at the rehearsal's rates. A display, not a bill."""

    allocations: tuple[AllocationCost, ...]

    @property
    def machine_hours(self) -> float:
        return round(sum(a.machine_hours for a in self.allocations), 6)

    @property
    def machine_cost_usd(self) -> float:
        return round(sum(a.machine_cost_usd for a in self.allocations), 6)

    @property
    def retained_storage_gib(self) -> int:
        return sum(a.retained_storage_gib for a in self.allocations)

    @property
    def retained_storage_monthly_usd(self) -> float:
        return round(sum(a.retained_storage_monthly_usd for a in self.allocations), 6)

    @property
    def held_storage_gib(self) -> int:
        return sum(a.held_storage_gib for a in self.allocations)

    @property
    def held_storage_monthly_usd(self) -> float:
        return round(sum(a.held_storage_monthly_usd for a in self.allocations), 6)

    @property
    def open_allocations(self) -> int:
        return sum(1 for a in self.allocations if a.still_accruing)

    @property
    def worst_case_further_hours(self) -> float:
        return round(sum(a.worst_case_further_hours for a in self.allocations), 6)


def _residual_cost(stack: OfflineStack) -> ResidualCost:
    now, cost = stack.clock(), stack.config.cost_bounds
    rows = []
    for allocation in stack.store.allocations():
        if allocation.first_launch_at is None:
            continue
        end = allocation.released_at if allocation.released_at is not None else now
        hours = max(0.0, end - allocation.first_launch_at) / HOUR
        accruing = allocation.counted
        held = allocation.storage_gib_reserved if accruing else 0
        retained = 0 if accruing else allocation.retained_storage_gib
        rows.append(AllocationCost(
            allocation.allocation_id, round(hours, 6), round(hours * cost.hourly_rate_usd, 6), held,
            round(held * cost.storage_gib_month_usd, 6), retained, round(retained * cost.storage_gib_month_usd, 6),
            accruing, round(max(0.0, allocation.lifetime_expires_at - now) / HOUR, 6) if accruing else 0.0))
    return ResidualCost(tuple(rows))


# --------------------------------------------------------------------------- #
# One bounded Lead qualification
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class _Counters:
    provision_calls: int
    purchases: int
    charges: int
    stop_calls: int
    release_calls: int

    @classmethod
    def read(cls, provider: FaultInjectingCountingProvider) -> "_Counters":
        return cls(provider.provision_calls, provider.purchases, provider.charges, provider.stop_calls,
                   provider.release_calls)

    def since(self, earlier: "_Counters") -> "_Counters":
        return _Counters(*(now - then for now, then in zip(astuple(self), astuple(earlier))))


@dataclass(frozen=True)
class QualificationRehearsalReport:
    """The whole rehearsal. ``qualified`` is true only if no check failed and nothing blocked."""

    live_gates: LiveGateReport
    migration: MigrationReport
    fence: FenceReport | None
    blockers: tuple[str, ...]
    launch_status: str | None
    allocation_id: str | None
    delivery_receipt: str | None
    deliveries: int
    lead_claim_receipt: str | None
    task_claimed: bool
    work_receipt: str | None
    hub_started: HubReadback | None
    hub_final: HubReadback | None
    close_status: str | None
    final_state: str | None
    disposition: str | None
    purchases: int
    charges: int
    releases: int
    stops: int
    provision_calls: int
    retained_storage_gib: int
    residual_cost: ResidualCost | None
    cleanup_escalations: tuple[str, ...]
    failed_checks: tuple[str, ...]
    production_enabled: bool = False
    live_calls: int = 0

    @property
    def qualified(self) -> bool:
        return not self.blockers and not self.failed_checks and self.launch_status == "started"


def _lead(stack: OfflineStack, lead_actor: str | None) -> HolderClaim:
    claim = stack.appoint("lead", stack.decision.release, lead_actor or stack.decision.cleanup_owner,
                          release=stack.decision.release)
    stack.audience.role_aliases[claim.actor] = "Lead"
    return claim


def _claim_work(stack: OfflineStack, run: str, allocation: FleetAllocation, holder: str) -> tuple[Assignment, str]:
    """The Lead's task is claimed on the machine, running there, with a complete checkpoint stored off the host."""

    assignment = stack.work_for(run, holder)
    stack.work.claim(allocation.allocation_id, assignment, project=run)
    stack.driver.bind(allocation, assignment)
    refs = [stack.checkpoints.upload(assignment, 0, b"unpushed patch"),
            stack.checkpoints.upload(assignment, 1, b"evidence", kind="evidence")]
    stack.checkpoints.commit(assignment, refs, base_revision="abc123", next_step="finish MQ-7",
                             uploaded_at=_iso(stack.clock()))
    restored = stack.checkpoints.restore(assignment.attempt_id)
    receipt = f"{assignment.attempt_id}#{restored.sequence}" if restored.found and restored.complete else ""
    return assignment, receipt


def _settle_and_sweep(stack: OfflineStack, lead: HolderClaim, allocation_id: str) -> tuple[int, bool, tuple[str, ...]]:
    """After a release: charge the disk the provider still bills, then sweep. ``(retained GiB, verified, escalations)``."""

    storage = stack.recovery.settle_storage(allocation_id)
    sweep = CleanupWatcher(coordinator=stack.recovery, store=FleetQuotaStore(stack.store.path), guard=stack.guard,
                           work=stack.work, clock=stack.clock, actor=lead.actor,
                           authority_token=lead.token).sweep()
    return (storage.retained_storage_gib, storage.verified,
            tuple(f"{e.code}: {e.owner}" for e in sweep.escalations))


def _bounded_work(stack: OfflineStack, seconds: int) -> None:
    """Let ``seconds`` of the pilot's work pass on the controlled clock. It must end inside the first lease."""

    if not 0 <= seconds < stack.decision.lease_seconds:
        raise QuotaError("invalid-value", "the rehearsed work must end inside the first lease")
    stack.clock.advance(seconds)


def rehearse_lead_qualification(stack: OfflineStack, *, lead_actor: str | None = None,
                                gates: LivePilotGates | None = None, candidate: str | None = None,
                                independent_hosts: Iterable[str] = (), work_seconds: int = 1800
                                ) -> QualificationRehearsalReport:
    """One bounded offline Lead qualification across the whole integrated stack.

    Order: reconcile (stop if anything is disputed), fence the old writers, one Lead launch, claim the task and
    store its work receipt, publish and read back the register, let ``work_seconds`` pass, drain and release,
    settle storage, read the register again. The report counts what the provider, transport and board were
    asked to do from the start of this call.
    """

    stack.assert_offline()
    live_gates = check_live_pilot_gates(gates, candidate=candidate)
    baseline = _Counters.read(stack.provider)
    payloads_before, posts_before = len(stack.transport.payloads), len(stack.board.posts)
    migration = stack.migration(independent_hosts)
    empty = dict(
        launch_status=None, allocation_id=None, delivery_receipt=None, deliveries=0, lead_claim_receipt=None,
        task_claimed=False, work_receipt=None, hub_started=None, hub_final=None, close_status=None,
        final_state=None, disposition=None, retained_storage_gib=0, residual_cost=None, cleanup_escalations=())

    def report(**changes: Any) -> QualificationRehearsalReport:
        used = _Counters.read(stack.provider).since(baseline)
        return QualificationRehearsalReport(
            live_gates=live_gates, migration=migration, fence=changes.pop("fence", None),
            blockers=changes.pop("blockers", ()), purchases=used.purchases, charges=used.charges,
            releases=used.release_calls, stops=used.stop_calls, provision_calls=used.provision_calls,
            failed_checks=changes.pop("failed_checks", ()), **{**empty, **changes})

    if not migration.ready:
        return report(blockers=migration.blockers)
    fence = stack.fence_legacy()
    if not fence.complete:
        return report(fence=fence, blockers=("a legacy writer could still spend",))

    lead = _lead(stack, lead_actor)
    run = stack.decision.assignments[0]
    demand = stack.assign(run)
    started = stack.coordinator.start(lead, stack.request(run))
    if not started.ok:
        return report(fence=fence, launch_status=started.status,
                      blockers=(f"the launch was {started.status}: {started.code}",))
    allocation = started.allocation
    record = stack.state.ledger.launch(demand)
    held = active_holder(stack.state.custody, record["starter"]["slot"])
    assignment, work_receipt = _claim_work(stack, run, allocation, lead.actor)
    wake = stack.coordinator.wake_status(demand)
    hub_started = read_back_register(stack)

    _bounded_work(stack, work_seconds)
    closed = stack.coordinator.close_project(lead, demand)
    final = FleetQuotaStore(stack.store.path).allocation(allocation.allocation_id)
    retained, verified, escalations = _settle_and_sweep(stack, lead, allocation.allocation_id) \
        if final.state in CLOSED_STATES else (0, False, ())
    hub_final = read_back_register(stack)
    history = [event.event for event in stack.store.history(allocation.allocation_id)]
    used = _Counters.read(stack.provider).since(baseline)
    checks = {
        "one purchase": used.purchases == 1, "one charge": used.charges == 1,
        "one provision call": used.provision_calls == 1, "one release": used.release_calls == 1,
        "one delivery": len(stack.transport.payloads) - payloads_before == 1
                        and record["delivery"]["state"] == "delivered",
        "board reply published once": stack.state.ledger.launch(demand)["publication"]["state"] == "published"
                                       and len(stack.board.posts) - posts_before == 1,
        "the Lead's claim is the live holder": held is not None and held["claimant"] == lead.actor
                                               and held["appointment_id"] == lead.appointment_id,
        "task claimed on the allocation": stack.work.claimed_work(allocation.allocation_id) == assignment,
        "work receipt stored": bool(work_receipt),
        "nothing pending after launch": wake.pending == (),
        "register current after launch": hub_started.current and hub_started.comments == 1
                                         and hub_started.statuses == ("running",),
        "register redacted": hub_started.redacted and hub_final.redacted,
        "closed through the recovery boundary": closed.status == "closed" and final.state == "released"
                                                and final.disposition == "terminated",
        "one release in Fleet history": history.count("release") == 1,
        "slot freed": not final.counted,
        "register shows the release": hub_final.comments == 1 and hub_final.statuses == ("released (terminated)",)
                                      and hub_final.machines == 0,
        "a Lead holds the register comment": hub_started.holders == ("Lead",),
        "task job ended": not stack.driver.running(final.identity.operation_id),
    }
    return report(
        fence=fence, launch_status=started.status, allocation_id=allocation.allocation_id,
        delivery_receipt=record["delivery"]["receipt"], deliveries=len(stack.transport.payloads) - payloads_before,
        lead_claim_receipt=held["receipt_id"] if held else None,
        task_claimed=checks["task claimed on the allocation"], work_receipt=work_receipt or None,
        hub_started=hub_started, hub_final=hub_final, close_status=closed.status, final_state=final.state,
        disposition=final.disposition, retained_storage_gib=retained, residual_cost=_residual_cost(stack),
        cleanup_escalations=escalations,
        failed_checks=tuple(name for name, ok in checks.items() if not ok) + (() if verified else ("storage verified",)))


# --------------------------------------------------------------------------- #
# Safe rollback
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class AllocationReconciliation:
    allocation_id: str
    state: str
    provider_state: str | None
    consistent: bool
    storage_gib: int | None
    retained_storage_gib: int
    history_events: int
    action: str


@dataclass(frozen=True)
class AllocationUsability:
    """Whether one allocation can still be used after the reversal, and for what."""

    allocation_id: str
    state: str
    usable: bool
    reason: str
    cleanup_owner: str
    lease_expires_at: float | None
    new_starts: bool = False


@dataclass(frozen=True)
class ReEntryCondition:
    code: str
    met: bool
    detail: str


@dataclass(frozen=True)
class SafeRollbackReport:
    reason: str
    rollback_owner: str
    paused: bool
    new_start_status: str | None
    new_start_code: str | None
    new_start_effects: bool
    replay_status: str | None
    active_work_untouched: bool
    history_preserved: bool
    receipts_preserved: bool
    allocations: tuple[AllocationReconciliation, ...]
    hub: HubReadback
    census: WriterCensus
    residual_cost: ResidualCost
    post_rollback_usability: tuple[AllocationUsability, ...]
    re_entry_conditions: tuple[ReEntryCondition, ...]
    cleanup_after_pause: str | None
    failed_checks: tuple[str, ...]
    live_gates: LiveGateReport
    production_enabled: bool = False
    live_calls: int = 0

    @property
    def safe(self) -> bool:
        return not self.failed_checks

    @property
    def usable_allocations(self) -> tuple[AllocationUsability, ...]:
        return tuple(item for item in self.post_rollback_usability if item.usable)

    @property
    def can_re_enter(self) -> bool:
        return all(condition.met for condition in self.re_entry_conditions)


def _reconcile_allocations(stack: OfflineStack) -> tuple[AllocationReconciliation, ...]:
    """Read every allocation against the provider and settle the storage of the released ones. Starts nothing."""

    rows = []
    for allocation in stack.store.allocations():
        host = stack.guard.describe_by_token(allocation.provider_token)
        reading = None
        if allocation.state in CLOSED_STATES and allocation.provider_host_id:
            stack.recovery.settle_storage(allocation.allocation_id)
        if host is not None:
            reading = stack.guard.reconcile_storage(host.host_id)
        allocation = stack.store.allocation(allocation.allocation_id)
        gone = host is not None and host.state in GONE
        if allocation.state in CLOSED_STATES:
            consistent, action = gone or host is None, "released-and-verified" if gone else "released-unverified"
        elif allocation.state in ("reserved", "booting", "uncertain"):
            consistent, action = False, "needs-settlement"
        elif host is None:
            consistent, action = False, "machine-missing"
        elif gone:
            consistent, action = False, "release-unrecorded"
        else:
            consistent, action = True, "active-preserved"
        rows.append(AllocationReconciliation(
            allocation.allocation_id, allocation.state, host.state if host else None, consistent,
            reading.gib if reading and reading.verified else None, allocation.retained_storage_gib,
            len(stack.store.history(allocation.allocation_id)), action))
    return tuple(rows)


def _usability(stack: OfflineStack) -> tuple[AllocationUsability, ...]:
    now, rows = stack.clock(), []
    for allocation in stack.store.allocations():
        lapsed = ((allocation.lease_expires_at is not None and now >= allocation.lease_expires_at)
                  or now >= allocation.lifetime_expires_at)
        if not allocation.counted:
            usable, reason = False, f"{allocation.state}: there is no machine to use"
        elif allocation.state != "active":
            usable, reason = False, f"{allocation.state}: settle it before any use"
        elif lapsed:
            usable, reason = False, "its lease or lifetime has ended: settle it, never reuse it"
        else:
            usable, reason = True, ("only its existing work may continue until the lease ends; no new start may use "
                                    "it, and its cleanup owner must still drain and release it")
        rows.append(AllocationUsability(allocation.allocation_id, allocation.state, usable, reason,
                                        allocation.cleanup_owner, allocation.lease_expires_at))
    return tuple(rows)


def _re_entry(stack: OfflineStack, *, reason: str, allocations: Sequence[AllocationReconciliation], hub: HubReadback,
              census: WriterCensus, cost: ResidualCost, gates: LiveGateReport) -> tuple[ReEntryCondition, ...]:
    policy = stack.config.policy_version
    return (
        ReEntryCondition("cause-recorded", _text(reason), "the reason for the reversal is written down and its fix proved"),
        ReEntryCondition("allocations-reconciled", all(row.consistent for row in allocations),
                         "every allocation matches the provider, and none is uncertain, draining or unrecorded"),
        ReEntryCondition("storage-settled", cost.retained_storage_gib == 0,
                         "no released machine still bills a disk; a remainder is cleaned up or accepted by its owner"),
        ReEntryCondition("single-writer", census.single_writer,
                         "exactly one writer holds the lease and every legacy writer is fenced"),
        ReEntryCondition("register-current", hub.current and hub.redacted and not hub.pending,
                         "the Hub register matches Fleet, redacted, with nothing pending"),
        ReEntryCondition("owner-reapproval", False,
                         f"the owner pins and installs a configuration above policy {policy} (cleanup-only "
                         "documents cannot start anything), and renews MQ-D2 with the same limits or new ones"),
        ReEntryCondition("live-gates-reconfirmed", gates.open,
                         "all four live-pilot gates are still approved for the exact candidate"
                         + ("" if gates.open else f" (open: {', '.join(gates.missing)})")))


def rehearse_safe_rollback(stack: OfflineStack, *, reason: str, lead_actor: str | None = None,
                           gates: LivePilotGates | None = None, candidate: str | None = None,
                           settle_active_work: bool = False, elapsed_seconds: int = 900,
                           independent_hosts: Iterable[str] = ()) -> SafeRollbackReport:
    """Reverse the pilot mid-flight, in the order that loses nothing.

    The pilot is brought up (reconcile, fence, one Lead launch with its task running and checkpointed) and runs
    for ``elapsed_seconds``. Then: pause new starts, prove a start is refused with no provider call, check that
    receipts, provider history and the running work are exactly as they were, reconcile every allocation and the
    storage it still bills, count the writers, and read the register back. With ``settle_active_work`` the
    Lead's work then finishes and is drained and released *under the pause*, which proves cleanup survives it.
    """

    stack.assert_offline()
    live_gates = check_live_pilot_gates(gates, candidate=candidate)
    migration = stack.migration(independent_hosts)
    if not migration.ready:
        raise QuotaError("migration-blocked", "; ".join(migration.blockers))
    fence = stack.fence_legacy()
    if not fence.complete:
        raise QuotaError("fence-incomplete", "a legacy writer could still spend")
    lead = _lead(stack, lead_actor)
    run = stack.decision.assignments[0]
    demand = stack.assign(run)
    request = stack.request(run)
    started = stack.coordinator.start(lead, request)
    if not started.ok:
        raise QuotaError("launch-failed", f"the pilot launch was {started.status}: {started.code}")
    allocation = started.allocation
    _claim_work(stack, run, allocation, lead.actor)
    read_back_register(stack)
    _bounded_work(stack, elapsed_seconds)

    # ----- what must survive the reversal ---------------------------------------------------------------------
    before = _history_of(stack.store)
    record = stack.state.ledger.launch(demand)
    receipts = (record["delivery"]["receipt"], record["publication"]["post"], dict(stack.board.posts),
                len(stack.transport.payloads))
    version = stack.store.allocation(allocation.allocation_id).version
    operation = allocation.identity.operation_id
    effects_before = (_Counters.read(stack.provider), len(stack.store.allocations()), stack.board.calls,
                      len(stack.transport.payloads))

    # ----- 1. pause new starts; prove none can begin ----------------------------------------------------------
    stack.pause_new_starts(reason=reason.strip() or "no cause recorded", actor=stack.decision.rollback_owner)
    probe_run = stack.decision.assignments[1]
    stack.assign(probe_run)
    refused = stack.coordinator.start(lead, stack.request(probe_run))
    new_start_effects = (_Counters.read(stack.provider), len(stack.store.allocations()), stack.board.calls,
                         len(stack.transport.payloads)) != effects_before
    replay = stack.coordinator.start(lead, request)

    # ----- 2. receipts, history and running work are untouched ---------------------------------------------------
    untouched = (stack.store.allocation(allocation.allocation_id).version == version
                 and stack.store.allocation(allocation.allocation_id).state == "active"
                 and stack.driver.running(operation)
                 and stack.provider.stop_calls == effects_before[0].stop_calls
                 and stack.provider.release_calls == effects_before[0].release_calls)
    again = stack.state.ledger.launch(demand)
    receipts_kept = receipts == (again["delivery"]["receipt"], again["publication"]["post"], dict(stack.board.posts),
                                 len(stack.transport.payloads))

    # ----- 3. reconcile every allocation, then let cleanup run under the pause -------------------------------------------
    cleanup = None
    if settle_active_work:
        closed = stack.coordinator.close_project(lead, demand)
        cleanup = closed.status
        if closed.allocation is not None and closed.allocation.state in CLOSED_STATES:
            _settle_and_sweep(stack, lead, allocation.allocation_id)
    reconciled = _reconcile_allocations(stack)
    hub = read_back_register(stack)
    census = stack.writer_census(allocation.allocation_id)
    cost = _residual_cost(stack)
    after = _history_of(stack.store)
    history_kept = all(after.get(key, ())[:len(events)] == events for key, events in before.items())
    checks = {
        "new starts are refused as paused": refused.status == "refused" and refused.code == "starts-paused",
        "a refused start has no effect": not new_start_effects,
        "running work and its slot are untouched by the pause": untouched,
        "a replay of the running start delivers nothing twice": len(stack.transport.payloads) == receipts[3],
        "receipts are preserved": receipts_kept,
        "provider history is preserved": history_kept,
        "every allocation reconciles": all(row.consistent for row in reconciled),
        "register is current and redacted": hub.current and hub.redacted,
        "one writer remains": census.single_writer,
        "cleanup works under the pause": (not settle_active_work) or cleanup == "closed",
    }
    return SafeRollbackReport(
        reason=reason, rollback_owner=stack.decision.rollback_owner, paused=stack.paused,
        new_start_status=refused.status, new_start_code=refused.code, new_start_effects=new_start_effects,
        replay_status=replay.status, active_work_untouched=untouched, history_preserved=history_kept,
        receipts_preserved=receipts_kept, allocations=reconciled, hub=hub, census=census, residual_cost=cost,
        post_rollback_usability=_usability(stack),
        re_entry_conditions=_re_entry(stack, reason=reason, allocations=reconciled, hub=hub, census=census,
                                      cost=cost, gates=live_gates),
        live_gates=live_gates,
        cleanup_after_pause=cleanup, failed_checks=tuple(name for name, ok in checks.items() if not ok))
