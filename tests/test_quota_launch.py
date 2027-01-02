"""MQ-4 focused proof: the Lead and its lane share one allocation, and no old holder can spend it.

Real parts: the appointment store, ``claim_role`` and the custody store; the MQ-3 SQLite
Fleet writer; the MQ-2 resolver over a parsed permission ledger.  Fixtures: one counting
provider, a delivery transport and a board publisher that can lose a reply, and a
controlled clock.  Every number is a fixture and none is an approved limit.

Two sessions are two coordinators built over the same directories.  They share no memory,
so anything they agree on was read from the stores.
"""

import hashlib
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto import permissions as perms
from otto.bootstrap.quota_launch import (
    BoardPostError,
    HolderClaim,
    LaunchAppointmentAuthority,
    LaunchIntegrityError,
    LaunchState,
    QuotaLaunchCoordinator,
    StartRequest,
    mint_appointment,
    read_staged_brief,
    stage_private_brief,
    wake_status,
)
from otto.core.machine_quotas import LAUNCH_WINDOW_SECONDS, ControlledClock, CostBounds, DemandKey, MachineAsk, ProjectAssignment, ScopePath
from otto.engine import quota_authority as qa
from otto.hosts.fleet_quota_writer import (
    FaultInjectingCountingProvider,
    FleetQuotaRefused,
    FleetQuotaStore,
    FleetQuotaWriter,
    AuthorityQuery,
    FleetRequest,
    InjectedCrash,
    ProtectedFleetConfig,
    RenewalRequest,
    TransferRequest,
    WriterIdentity,
)
from otto.hosts.quota_recovery import (
    CloseRequest,
    HostMutationGuard,
    HostMutationRefused,
    HostOwnershipClass,
    QuotaRecoveryCoordinator,
    RecoveryBook,
)
from otto.hosts.quota_register import (
    AudiencePolicy,
    FixtureHub,
    MachineAllocationsPublisher,
    RegisterDestination,
)
from otto.hosts.worker_checkpoint import Assignment, CheckpointStore
from otto.hosts.worker_drain import DrainCoordinator, DrainStore
from otto.hosts.worker_limits import LimitRequest
from otto.hosts.worker_recovery import RecoveryLedger
from otto.hosts.worker_retirement import RetirementStore

from driver import OperationRecord, State  # noqa: E402  (worker_drain put deploy/aws on the path)
from driver.errors import DriverError  # noqa: E402
from otto.runtime.launch import (
    AWS_PROMPT_LIMIT_BYTES,
    AppointmentStore,
    active_holder,
    claim_role,
    custody_epoch,
    slot_key,
)
from otto.worker_brief import WorkerBrief, brief_digest, render_brief

HOUR = 3600
START = 1_800_000_000.0
COMMIT = "a1b2c3d4" * 5
COST = CostBounds(host_class="medium", hourly_rate_usd=0.05, storage_gib_month_usd=0.08,
                  max_machine_hours=400, max_storage_gib=4000, max_lease_seconds=2 * HOUR,
                  max_total_lifetime_seconds=8 * HOUR)
ASK = MachineAsk(host_class="medium", lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR, storage_gib=50)
LANE_A = ScopePath("acme", "studio", "r1", "A")
LANE_B = ScopePath("acme", "studio", "r1", "B")
RELEASE_R1 = ScopePath("acme", "studio", "r1")
LANE_A2 = ScopePath("acme", "studio", "r2", "A")
LANE_B2 = ScopePath("acme", "studio", "r2", "B")
WRITER = WriterIdentity("fleet-quota-writer", 1)


def _rules(*roles):
    return perms.PACKAGED_PERMISSIONS_TOML + "".join(
        f'\n[[rules]]\nid = "{role}-allocate"\nactor = "{role}"\naction = "fleet.lifecycle"\n'
        'decision = "go"\nnotify = "daily_flag"\n' for role in roles)


ENROLLED = _rules("lead", "orchestrator")
LEAD_ONLY = _rules("lead")


def trusted(text=ENROLLED):
    return qa.TrustedLedger(perms.parse_source(text), commit=COMMIT, source="enrolled", path=".otto/permissions.toml")


def draft(options=None, **ceilings):
    table = {"portfolio:acme": 40, "workspace:studio": 8, "release:studio/r1": 8, "release:studio/r2": 8,
             "lane:studio/A": 4, "lane:studio/B": 4, **ceilings}
    return ProtectedFleetConfig(policy_version=1, expires_at=START + 1000 * HOUR, ceilings=table,
                                cost_bounds=COST, allowed_host_classes=("medium",), **(options or {}))


def make_brief(name="p1", padding=0):
    return render_brief(
        creator="rita", reply_to="issue-174", outcome=f"Deliver {name}", repository="banodoco/otto",
        base_sha="a" * 40, branch=f"work/{name}", commit_policy="one commit, no push",
        proof=["the focused tests pass"], role_ref="roles/orchestrator", role_revision="rev1",
        role_text="Work the lane.\n" + "Follow the plan exactly. " * (padding // 25), lane_ref="lanes/A",
        lane_revision="rev1", lane_text="Keep the lane green.", escalation="Ask the Lead.",
        stop_rules="Stop at a failing check.", helper_policy="No helpers.")


def stamp(at=START):
    return datetime.fromtimestamp(at, timezone.utc).isoformat()


class Transport:
    """Delivers nothing anywhere; idempotent on the delivery key, and can be told to fail or lose a reply.

    ``failures`` fail before the transport accepts anything. ``lose_reply`` accepts the delivery and then
    raises, as a network does when the answer is lost.
    """

    def __init__(self):
        self.payloads, self.failures, self.lose_reply = [], 0, 0
        self.accepted, self.lookups, self.keys, self.hook = {}, 0, [], None

    def deliver(self, payload, *, delivery_key):
        self.keys.append(delivery_key)
        if self.hook is not None:
            self.hook()
        if self.failures:
            self.failures -= 1
            raise ConnectionError("injected: host unreachable")
        if delivery_key in self.accepted:
            return self.accepted[delivery_key]
        self.payloads.append(payload)
        self.accepted[delivery_key] = f"delivery-{len(self.payloads)}"
        if self.lose_reply:
            self.lose_reply -= 1
            raise ConnectionError("injected: accepted, reply lost")
        return self.accepted[delivery_key]

    def lookup_delivery(self, delivery_key):
        self.lookups += 1
        return self.accepted.get(delivery_key)


class Publisher:
    """A board that dedupes by intent. ``lose`` fails a post before it lands, ``lose_reply`` after."""

    def __init__(self):
        self.calls, self.posts, self.lose, self.lose_reply = 0, {}, 0, 0

    def publish_receipt(self, intent_id, text):
        self.calls += 1
        if self.lose:
            self.lose -= 1
            raise BoardPostError("injected: the post never reached the board")
        self.posts.setdefault(intent_id, text)
        if self.lose_reply:
            self.lose_reply -= 1
            raise BoardPostError("injected: posted, reply lost")
        return f"comment-{list(self.posts).index(intent_id) + 1}"


class Work:
    """Who claimed which machine's work."""

    def __init__(self):
        self.claims = {}

    def claimed_work(self, allocation_id):
        return self.claims.get(allocation_id)


class Ec2StyleDriver:
    """The AW-3 task adapter's shape: ``stop`` stops the whole host and the job with it."""

    def __init__(self, provider):
        self.provider, self.records, self.stop_calls = provider, {}, []

    def bind(self, allocation):
        ident = allocation.identity
        self.records[ident.operation_id] = OperationRecord(
            operation_id=ident.operation_id, attempt_id=ident.attempt_id, generation=ident.generation,
            workspace="studio", task="MQ-5", run=allocation.demand.project_run, cluster=allocation.provider_host_id,
            task_definition="td", fingerprint="fp", client_token="ct", started_by="otto", state=State.RUNNING,
            resource_id=f"otto-ec2/{allocation.provider_host_id}/job-{ident.operation_id}/cmd-1")

    @staticmethod
    def host_of(operation_id, resource_id):
        return resource_id.split("/")[1]

    def inspect(self, operation_id):
        if operation_id not in self.records:
            raise DriverError("no durable record")
        return self.records[operation_id].to_dict()

    reconcile = inspect

    def drain(self, operation_id, *, checkpoint_ref):
        self.records[operation_id].checkpoint_ref = checkpoint_ref
        return self.inspect(operation_id)

    def stop(self, operation_id, *, reason, expected_resource_id=""):
        self.stop_calls.append(operation_id)
        record = self.records[operation_id]
        self.provider.stop_host(self.host_of(operation_id, record.resource_id))
        record.state, record.stopped_at = State.STOPPED, "2026-12-30T00:00:00Z"
        return self.inspect(operation_id)


def work_for(task, holder="orla"):
    return Assignment(attempt_id="w-" + task.rsplit("/", 1)[-1], run="run-1", task=task, workspace="studio", repo="banodoco/otto",
                      issue=1239, generation=1, holder=holder)


class Fixture(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state_dir, self.workspace_root = self.root / "state", str(self.root / "workspace")
        self.clock, self.provider = ControlledClock(START), FaultInjectingCountingProvider()
        self.transport, self.publisher = Transport(), Publisher()
        self.book, self.work, self.driver = RecoveryBook(self.root / "book.db"), Work(), Ec2StyleDriver(self.provider)
        self.checkpoints = CheckpointStore(self.root / "checkpoints")
        self.drains = DrainCoordinator(DrainStore(self.root / "drain.json"), clock=self.clock)
        self.retirements, self.recoveries = RetirementStore(self.root / "retirement"), RecoveryLedger(self.root / "recoveries")
        self.open(draft())
        self.control = LaunchState(self.state_dir, "studio")
        self.ines = self.appoint("lead", "studio", "ines")
        self.rita = self.appoint("lead", "r1", "rita", release="r1", issued_by="ines")
        self.rhea = self.appoint("lead", "r2", "rhea", release="r2", issued_by="ines")

    def open(self, config):
        config = ProtectedFleetConfig.verify(config.to_bytes(), hashlib.sha256(config.to_bytes()).hexdigest(),
                                             now=START)
        self.config = config
        self.store = FleetQuotaStore.provision(self.root / f"fleet-{len(list(self.root.glob('fleet-*.db')))}.db",
                                               config, WRITER, START)

    def session(self, *, ledger=None, pin=COMMIT, slots=True, jobs=False, recovery=True):
        """One isolated session: its own state handles, authority, guarded writer, recovery and coordinator.

        The writer's provider is the host-mutation guard, so every stop and release meets the one gate.
        ``jobs`` also wires the task driver, so a close drains a running job before it stops the host.
        """

        state = LaunchState(self.state_dir, "studio")
        authority = LaunchAppointmentAuthority(
            state=state, portfolio="acme", trusted=ledger or trusted(), pinned_commit=pin, clock=self.clock,
            allowed_slots=self.config.allowed_slots if slots else None)
        guard = HostMutationGuard(self.provider, self.book, clock=self.clock)
        fleet = FleetQuotaWriter(config=self.config, store=FleetQuotaStore(self.store.path), provider=guard,
                                 authority=authority, writer=WRITER, clock=self.clock,
                                 checkpoint=self.provider.checkpoint)
        recoverer = QuotaRecoveryCoordinator(
            writer=fleet, store=FleetQuotaStore(self.store.path), guard=guard, authority=authority,
            checkpoints=self.checkpoints, drains=self.drains, retirements=self.retirements,
            recoveries=self.recoveries, work=self.work, clock=self.clock,
            **({"task_driver": self.driver, "host_of": self.driver.host_of} if jobs else {}))
        coordinator = QuotaLaunchCoordinator(
            state=state, authority=authority, fleet=fleet, store=FleetQuotaStore(self.store.path),
            transport=self.transport, publisher=self.publisher, clock=self.clock,
            workspace_root=self.workspace_root, recovery=recoverer if recovery else None, work=self.work)
        return SimpleNamespace(state=state, authority=authority, fleet=fleet, coordinator=coordinator,
                               recovery=recoverer, guard=guard)

    def appoint(self, role, target, claimant, *, release=None, lane=None, issued_by=None, cross_release=()):
        """Mint and really redeem one appointment; return the claim its holder presents."""

        appointment = mint_appointment(self.control, workspace_root=self.workspace_root, role=role, target=target,
                                       at=START, release=release, lane=lane, claimant=claimant)
        self.control.ledger.declare(appointment.appointment_id, issued_by=issued_by, cross_release=cross_release)
        payload = claim_role(appointment_id=appointment.appointment_id, claimant=claimant,
                             state_dir=self.state_dir, now=stamp())
        self.assertTrue(payload["ok"], payload)
        return HolderClaim.from_payload(payload)

    def assign(self, run, scope=LANE_A, state="runnable", reason=None):
        self.control.ledger.assign(ProjectAssignment(
            workspace="studio", project_run=run, project_slug=run, scope=scope, state=state,
            blocked_reason=reason, assigned_lane=scope.lane))

    def request(self, run, scope=LANE_A, *, brief=None, **changes):
        settings = dict(demand=DemandKey("studio", run), scope=scope, operation_id=f"op-{run}", attempt_id="a1",
                        ask=ASK, brief=brief or make_brief(run), lane_claimant="orla")
        return StartRequest(**{**settings, **changes})

    def started(self, who, claim, run, scope=LANE_A, **changes):
        self.assign(run, scope)
        result = who.coordinator.start(claim, self.request(run, scope, **changes))
        self.assertEqual((result.status, result.code), ("started", None), result.detail)
        return result

    # ----- observation ---------------------------------------------------------------------

    def renewal(self, claim):
        """A renewal of ``self.alloc`` exactly as recorded, presented by ``claim``."""

        held = self.store.allocation(self.alloc)
        return RenewalRequest(
            allocation_id=held.allocation_id, expected_version=held.version, demand=held.demand,
            identity=held.identity, provider_host_id=held.provider_host_id, holder=held.holder,
            requester=claim.actor, demand_observed_at=self.clock(), authority_token=claim.token)

    def effects(self):
        """Every durable and external effect, so 'nothing happened' is one comparison."""

        def read(path):
            return path.read_bytes() if path.exists() else b""
        histories = {a.allocation_id: self.store.history(a.allocation_id) for a in self.store.allocations()}
        return (read(self.state_dir / "appointments.json"), read(self.state_dir / "custody" / "hosts.json"),
                read(self.state_dir / "quota-launch" / "hosts.json"), self.store.allocations(), histories,
                (self.provider.provision_calls, self.provider.purchases, self.provider.charges),
                len(self.transport.payloads), self.publisher.calls)

    def lane_appointments(self):
        return [a for a in AppointmentStore(self.state_dir).all() if a.role == "orchestrator"]

    def held(self, key):
        return sum(1 for allocation in self.store.allocations() if key in allocation.charged_keys)

    def assertNothingHappened(self, before, result, code):
        self.assertEqual((result.status, result.code), ("refused", code), result.detail)
        self.assertEqual(self.effects(), before)


# --------------------------------------------------------------------------- #
# 1. One allocation across retries, holder change and two isolated sessions
# --------------------------------------------------------------------------- #

class OneAllocation(Fixture):
    def test_lead_bootstrap_then_orchestrator_reuse_never_buys_a_second_machine(self):
        lead, orchestrator = self.session(), self.session()
        first = self.started(lead, self.rita, "p1")
        allocation = first.allocation
        self.assertEqual((first.outcome, allocation.state, self.provider.provision_calls, self.provider.purchases),
                         ("granted", "active", 1, 1))
        self.assertEqual(first.holder["actor"], "rita")         # the Lead holds until the lane is claimed
        self.assertEqual(len(self.lane_appointments()), 1)

        retry = lead.coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((retry.status, retry.allocation.allocation_id, retry.allocation.provider_token),
                         ("reused", allocation.allocation_id, allocation.provider_token))

        claimed = orchestrator.coordinator.claim(first.appointment_id, "orla")
        self.assertTrue(claimed.redeemed, claimed.detail)
        self.assertEqual((claimed.claim.epoch, claimed.allocations), (1, (allocation.allocation_id,)))
        orla = claimed.claim
        # The orchestrator asks under its own operation id, from an isolated session.
        reused = orchestrator.coordinator.start(orla, self.request("p1", operation_id="op-orla"))
        self.assertEqual((reused.status, reused.outcome), ("reused", "existing"))
        self.assertEqual((reused.allocation.allocation_id, reused.allocation.provider_token),
                         (allocation.allocation_id, allocation.provider_token))
        self.assertEqual((reused.holder["actor"], reused.holder["epoch"]), ("orla", 1))      # the holder changed
        # The Lead retries again after the handover: still the same allocation, and the holder stays the lane's.
        again = lead.coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((again.allocation.allocation_id, again.holder["actor"]), (allocation.allocation_id, "orla"))

        self.assertEqual((self.provider.provision_calls, self.provider.purchases, self.provider.charges), (1, 1, 1))
        self.assertEqual(len(self.store.allocations()), 1)
        self.assertEqual(len(self.transport.payloads), 1)       # delivered once
        self.assertEqual(len(self.lane_appointments()), 1)

    def test_a_crash_after_the_reservation_resumes_without_a_second_purchase(self):
        self.provider.inject("fail_after_attempt_before_launch")
        lead = self.session()
        self.assign("p1", LANE_A)
        with self.assertRaises(BaseException):
            lead.coordinator.start(self.rita, self.request("p1"))
        # Another caller's launch may still be in flight: the slot is held and nothing is bought again.
        waiting = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((waiting.status, waiting.code, self.provider.provision_calls), ("pending", "host-pending", 0))
        self.clock.advance(LAUNCH_WINDOW_SECONDS + 1)
        resumed = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual(resumed.status, "started", resumed.detail)
        self.assertEqual((self.provider.purchases, len(self.store.allocations()), len(self.transport.payloads)),
                         (1, 1, 1))

    def test_a_failed_delivery_is_resent_on_retry_and_never_rebought(self):
        self.transport.failures = 1
        self.assign("p1")
        first = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((first.status, first.code), ("pending", "delivery-failed"))
        self.assertEqual(first.allocation.state, "active")
        second = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((second.status, second.allocation.allocation_id), ("started", first.allocation.allocation_id))
        self.assertEqual((self.provider.provision_calls, len(self.transport.payloads)), (1, 1))


# --------------------------------------------------------------------------- #
# 2. Two projects, one lane
# --------------------------------------------------------------------------- #

class OneLaneTwoProjects(Fixture):
    def test_two_projects_use_two_allocations_and_one_lane_appointment(self):
        lead = self.session()
        one = self.started(lead, self.rita, "p1")
        two = self.started(lead, self.rita, "p2")
        self.assertNotEqual(one.allocation.allocation_id, two.allocation.allocation_id)
        self.assertEqual((self.provider.provision_calls, self.provider.purchases, len(self.store.allocations())),
                         (2, 2, 2))
        self.assertEqual(one.appointment_id, two.appointment_id)
        self.assertEqual(len(self.lane_appointments()), 1)
        self.assertEqual(self.held("lane:studio/A"), 2)

    def test_closing_one_project_preserves_its_sibling_and_the_lane_holder(self):
        lead, orchestrator = self.session(), self.session()
        one = self.started(lead, self.rita, "p1")
        two = self.started(lead, self.rita, "p2")
        orla = orchestrator.coordinator.claim(one.appointment_id, "orla").claim
        lane = slot_key("studio", "orchestrator", "A")
        holder, epoch = active_holder(self.control.custody, lane), custody_epoch(self.control.custody, lane)
        appointment = AppointmentStore(self.state_dir).get(one.appointment_id)

        closed = orchestrator.coordinator.close_project(orla, DemandKey("studio", "p1"))
        self.assertEqual((closed.status, closed.allocation.state, closed.allocation.disposition),
                         ("closed", "released", "terminated"))
        sibling = self.store.allocation(two.allocation.allocation_id)
        self.assertEqual((sibling.state, sibling.counted), ("active", True))
        self.assertEqual(self.held("lane:studio/A"), 1)
        self.assertEqual(AppointmentStore(self.state_dir).get(one.appointment_id), appointment)
        self.assertEqual((active_holder(self.control.custody, lane), custody_epoch(self.control.custody, lane)),
                         (holder, epoch))
        self.assertEqual(self.provider.release_calls, 1)

        # The lane outlived its first host project: the next one joins the same appointment.
        three = self.started(lead, self.rita, "p3")
        self.assertEqual(three.appointment_id, one.appointment_id)
        self.assertEqual((len(self.lane_appointments()), three.holder["actor"]), (1, "orla"))


# --------------------------------------------------------------------------- #
# 3. The original charge survives a release boundary until a verified move
# --------------------------------------------------------------------------- #

class ReleaseBoundary(Fixture):
    def setUp(self):
        super().setUp()
        self.lead, self.ops = self.session(), self.session()
        self.one = self.started(self.lead, self.rita, "p1")
        self.orla = self.ops.coordinator.claim(self.one.appointment_id, "orla").claim
        self.demand = DemandKey("studio", "p1")
        self.assign("p1", LANE_A2)        # the project was accepted into release r2; its charge has not moved

    def snapshot(self):
        return (self.store.allocation(self.one.allocation.allocation_id),
                self.control.ledger.launch(self.demand), custody_epoch(self.control.custody, self.lane))

    lane = slot_key("studio", "orchestrator", "A")

    def test_the_charge_stays_until_a_move_succeeds_and_the_donor_is_verified_returned(self):
        self.assertEqual((self.held("release:studio/r1"), self.held("release:studio/r2")), (1, 0))
        # A Release Lead of r1 has no cross-release authority: nothing moves, nothing is written.
        before = self.effects(), self.snapshot()
        refused = self.lead.coordinator.move_allocation(self.rita, self.demand, LANE_A2, operation_id="mv-1",
                                                        new_holder="omar")
        self.assertEqual((refused.committed, refused.code), (False, "cross-release-refused"))
        self.assertEqual((self.effects(), self.snapshot()), before)

        moved = self.lead.coordinator.move_allocation(self.ines, self.demand, LANE_A2, operation_id="mv-1",
                                                      new_holder="omar", new_cleanup_owner="ines")
        self.assertTrue(moved.committed, moved.detail)
        self.assertEqual((moved.allocation.scope, moved.allocation.donor_scope), (LANE_A2, LANE_A))
        self.assertEqual((self.held("release:studio/r1"), self.held("release:studio/r2")), (1, 1))   # both sides charged

        # The donor's holder still holds the machine: the slot is not returned.
        early = self.lead.coordinator.confirm_donor_returned(self.one.allocation.allocation_id)
        self.assertEqual((early.committed, early.code), (False, "disposition-unverified"))
        self.assertEqual(self.held("release:studio/r1"), 1)

        # The lane is handed to the holder in r2. Only now has the donor's custody ended.
        appointed = self.lead.coordinator.appoint_lane(self.ines, LANE_A2, claimant="omar")
        self.assertIsNotNone(appointed.appointment, appointed.detail)
        self.assertFalse(self.lead.authority.donor_custody_ended(self.one.allocation.allocation_id, LANE_A))
        omar = self.ops.coordinator.claim(appointed.appointment.appointment_id, "omar")
        self.assertTrue(omar.redeemed, omar.detail)
        self.assertEqual(omar.allocations, (self.one.allocation.allocation_id,))
        returned = self.lead.coordinator.confirm_donor_returned(self.one.allocation.allocation_id)
        self.assertTrue(returned.committed, returned.detail)
        self.assertEqual((self.held("release:studio/r1"), self.held("release:studio/r2")), (0, 1))
        self.assertEqual((self.provider.provision_calls, self.provider.purchases), (1, 1))
        self.assertEqual(self.store.allocation(self.one.allocation.allocation_id).provider_token,
                         self.one.allocation.provider_token)
        # The donor's holder, displaced by the handover, can no longer act on the machine it gave up.
        before = self.effects()
        late = self.ops.coordinator.close_project(self.orla, self.demand)
        self.assertEqual((late.status, late.code), ("refused", "stale-holder"))
        self.assertEqual(self.effects(), before)

    def test_a_rejected_move_changes_neither_side(self):
        self.open(draft(**{"release:studio/r2": 1}))        # a fresh store whose r2 has room for one machine
        lead = self.session()
        one = self.started(lead, self.rita, "q1")
        self.started(lead, self.rhea, "q2", LANE_B2)        # r2's only slot is taken
        self.assign("q1", LANE_A2)
        before = (self.store.allocation(one.allocation.allocation_id), self.control.ledger.launch("studio/q1/primary"),
                  custody_epoch(self.control.custody, self.lane), self.provider.provision_calls)
        result = lead.coordinator.move_allocation(self.ines, DemandKey("studio", "q1"), LANE_A2,
                                                  operation_id="mv-full", new_holder="omar")
        self.assertEqual((result.committed, result.code, result.allocation.scope), (False, "ceiling-reached", LANE_A))
        after = (self.store.allocation(one.allocation.allocation_id), self.control.ledger.launch("studio/q1/primary"),
                 custody_epoch(self.control.custody, self.lane), self.provider.provision_calls)
        self.assertEqual(after, before)
        self.assertEqual((self.held("release:studio/r1"), self.held("release:studio/r2")), (1, 1))
        self.assertFalse(result.allocation.donor_blocked)


# --------------------------------------------------------------------------- #
# 4. The old holder's delayed start
# --------------------------------------------------------------------------- #

class DelayedStart(Fixture):
    def setUp(self):
        super().setUp()
        self.lead, self.ops = self.session(), self.session()
        one = self.started(self.lead, self.rita, "p1")
        self.apt1 = one.appointment_id
        self.orla = self.ops.coordinator.claim(self.apt1, "orla").claim
        self.assign("late", LANE_A)

    def reappoint(self, claimant):
        appointed = self.lead.coordinator.appoint_lane(self.rita, LANE_A, claimant=claimant)
        self.assertIsNotNone(appointed.appointment, appointed.detail)
        claimed = self.ops.coordinator.claim(appointed.appointment.appointment_id, claimant)
        self.assertTrue(claimed.redeemed, claimed.detail)
        return claimed.claim

    def delayed(self, claim):
        before = self.effects()
        result = self.ops.coordinator.start(claim, self.request("late"))
        self.assertEqual(self.provider.provision_calls, 1)
        return before, result

    def test_a_displaced_holder_is_refused_before_any_provider_call(self):
        omar = self.reappoint("omar")
        self.assertEqual(omar.epoch, 2)
        before, result = self.delayed(self.orla)
        self.assertNothingHappened(before, result, "stale-holder")
        # Even a direct write at Fleet, presenting the same stale token, is refused inside its transaction.
        decision = self.ops.fleet.reserve_and_launch(FleetRequest(
            demand=DemandKey("studio", "late"), scope=LANE_A, identity=LimitRequest("op-late", "a1", 1), ask=ASK,
            requester="orla", holder="orla", cleanup_owner="orla", authority_token=self.orla.token))
        self.assertEqual((decision.outcome, decision.code), ("refused", "not-authorised"))
        self.assertEqual(self.provider.provision_calls, 1)
        self.assertEqual(len(self.store.allocations()), 1)
        # The new holder is not stopped by the old one's history.
        ok = self.ops.coordinator.start(omar, self.request("late"))
        self.assertEqual(ok.status, "started", ok.detail)

    def test_the_same_actor_at_an_older_epoch_is_stale_epoch(self):
        again = self.reappoint("orla")
        self.assertEqual((again.actor, again.epoch), ("orla", 2))
        before, result = self.delayed(self.orla)
        self.assertNothingHappened(before, result, "stale-epoch")
        self.assertEqual(self.ops.coordinator.start(again, self.request("late")).status, "started")

    def test_the_old_holder_cannot_close_or_move_after_a_handover(self):
        self.reappoint("omar")
        before = self.effects()
        closed = self.ops.coordinator.close_project(self.orla, DemandKey("studio", "p1"))
        self.assertEqual((closed.status, closed.code), ("refused", "stale-holder"))
        self.assertEqual(self.effects(), before)
        moved = self.ops.coordinator.move_allocation(self.orla, DemandKey("studio", "p1"), LANE_A,
                                                     operation_id="mv-x", new_holder="orla")
        self.assertEqual((moved.committed, moved.code), (False, "stale-holder"))
        self.assertEqual(self.effects(), before)

    def test_a_pending_appointment_grants_nothing_until_it_is_claimed(self):
        appointed = self.lead.coordinator.appoint_lane(self.rita, LANE_A, claimant="omar")
        pending = HolderClaim("omar", appointed.appointment.appointment_id, 1)
        before = self.effects()
        result = self.ops.coordinator.start(pending, self.request("late"))
        self.assertNothingHappened(before, result, "unclaimed-appointment")


# --------------------------------------------------------------------------- #
# 5. A lost board reply
# --------------------------------------------------------------------------- #

class LostBoardReply(Fixture):
    def test_publication_retries_alone_and_never_launches_again(self):
        self.publisher.lose = 1
        who = self.session()
        first = self.started(who, self.rita, "p1")
        self.assertEqual(first.publication, "pending")
        self.assertEqual((self.publisher.calls, len(self.publisher.posts)), (1, 0))
        launched = (self.provider.provision_calls, self.provider.purchases, len(self.transport.payloads))

        published = self.session().coordinator.publish_pending()
        self.assertEqual(published, ("studio/p1/primary",))
        self.assertEqual((self.provider.provision_calls, self.provider.purchases, len(self.transport.payloads)),
                         launched)
        self.assertEqual(launched, (1, 1, 1))
        self.assertEqual(len(self.publisher.posts), 1)
        text = next(iter(self.publisher.posts.values()))
        self.assertIn(first.allocation.allocation_id, text)
        self.assertNotIn(first.allocation.provider_token, text)
        retry = who.coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((retry.status, retry.publication, retry.allocation.allocation_id),
                         ("reused", "published", first.allocation.allocation_id))
        self.assertEqual(self.session().coordinator.publish_pending(), ())

    def test_a_start_retry_also_publishes_only(self):
        self.publisher.lose = 2
        who = self.session()
        self.started(who, self.rita, "p1")
        self.assertEqual(who.coordinator.start(self.rita, self.request("p1")).publication, "pending")
        self.assertEqual(who.coordinator.start(self.rita, self.request("p1")).publication, "published")
        self.assertEqual((self.provider.provision_calls, len(self.transport.payloads), len(self.publisher.posts)),
                         (1, 1, 1))

    def test_a_reply_posted_but_lost_is_not_posted_twice(self):
        self.publisher.lose_reply = 1
        who = self.session()
        first = self.started(who, self.rita, "p1")
        self.assertEqual(first.publication, "pending")
        self.assertEqual(len(self.publisher.posts), 1)
        who.coordinator.publish_pending()
        self.assertEqual((len(self.publisher.posts), self.publisher.calls), (1, 2))
        self.assertEqual(who.coordinator.wake_status(DemandKey("studio", "p1")).publication, "published")


# --------------------------------------------------------------------------- #
# 6. Private brief staging over 3,000 bytes
# --------------------------------------------------------------------------- #

class BriefStaging(Fixture):
    def big(self):
        brief = make_brief("big", padding=4500)
        self.assertGreater(len(brief.text.encode()), AWS_PROMPT_LIMIT_BYTES)
        return brief

    def test_an_oversized_brief_is_staged_privately_and_only_a_pointer_travels(self):
        brief = self.big()
        self.assign("big")
        result = self.session().coordinator.start(self.rita, self.request("big", brief=brief))
        self.assertEqual((result.status, result.code), ("started", None), result.detail)
        payload = self.transport.payloads[0]
        self.assertLessEqual(payload.payload_bytes, AWS_PROMPT_LIMIT_BYTES)
        self.assertNotIn("Follow the plan exactly.", payload.text)
        self.assertIn(f"brief-sha256: {brief.sha256}", payload.text)
        self.assertIn("otto claim --appointment", payload.text)

        staged = self.state_dir / "briefs" / f"{brief.sha256}.brief"
        self.assertEqual(stat.S_IMODE(staged.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(staged.parent.stat().st_mode), 0o700)
        self.assertEqual(hashlib.sha256(staged.read_bytes()).hexdigest(), brief.sha256)
        self.assertEqual(staged.read_text(), brief.text)
        record = self.control.ledger.launch("studio/big/primary")
        self.assertEqual((record["brief_sha256"], record["staged"], payload.staged_ref),
                         (brief.sha256, True, f"staged://{brief.sha256}"))
        self.assertEqual(result.staged_ref, payload.staged_ref)
        self.assertEqual(AppointmentStore(self.state_dir).get(result.appointment_id).brief_sha256, brief.sha256)
        self.assertEqual(read_staged_brief(staged, brief.sha256), brief.text)

    def test_a_small_brief_stays_inline(self):
        brief = make_brief("small")
        self.assign("small")
        result = self.session().coordinator.start(self.rita, self.request("small", brief=brief))
        payload = self.transport.payloads[0]
        self.assertEqual((result.status, result.staged_ref, payload.staged_ref), ("started", None, None))
        self.assertIn("Keep the lane green.", payload.text)
        self.assertFalse((self.state_dir / "briefs").exists())

    def test_a_tampered_or_loosened_staged_brief_is_refused_at_claim(self):
        brief = self.big()
        self.assign("big")
        who = self.session()
        result = who.coordinator.start(self.rita, self.request("big", brief=brief))
        staged = self.state_dir / "briefs" / f"{brief.sha256}.brief"
        lane = slot_key("studio", "orchestrator", "A")

        staged.write_text(brief.text.replace("Follow", "Ignore"))
        refused = who.coordinator.claim(result.appointment_id, "orla")
        self.assertEqual((refused.redeemed, refused.code), (False, "brief-tampered"))
        self.assertEqual(custody_epoch(self.control.custody, lane), 0)
        self.assertEqual(AppointmentStore(self.state_dir).get(result.appointment_id).state, "pending")
        status = who.coordinator.wake_status(DemandKey("studio", "big"))
        self.assertEqual((status.brief_intact, "brief-integrity" in status.pending), (False, True))
        with self.assertRaises(LaunchIntegrityError):
            read_staged_brief(staged, brief.sha256)

        staged.write_text(brief.text)
        os.chmod(staged, 0o644)
        self.assertFalse(who.coordinator.claim(result.appointment_id, "orla").redeemed)
        os.chmod(staged, 0o600)
        self.assertTrue(who.coordinator.claim(result.appointment_id, "orla").redeemed)

    def test_staging_is_idempotent_and_never_accepts_a_swapped_file(self):
        brief = make_brief("big", padding=4500)
        first = stage_private_brief(self.root / "private", brief.text)
        self.assertEqual(stage_private_brief(self.root / "private", brief.text), first)
        Path(first.path).write_text("swapped")
        os.chmod(first.path, 0o600)
        with self.assertRaises(LaunchIntegrityError):
            stage_private_brief(self.root / "private", brief.text)

    def test_a_credential_in_a_brief_is_refused_before_anything_happens(self):
        brief = make_brief("leak")
        text = brief.text + "\nghp_" + "a" * 30
        leaky = WorkerBrief(text=text, sha256=brief_digest(text), sources=brief.sources)
        self.assign("leak")
        before = self.effects()
        result = self.session().coordinator.start(self.rita, self.request("leak", brief=leaky))
        self.assertNothingHappened(before, result, "credential-in-brief")


# --------------------------------------------------------------------------- #
# 7. A real claim against the fixture
# --------------------------------------------------------------------------- #

class RealClaim(Fixture):
    def test_the_claim_advances_custody_and_links_receipt_and_allocation(self):
        who = self.session()
        result = self.started(who, self.rita, "p1")
        lane = slot_key("studio", "orchestrator", "A")
        pending = AppointmentStore(self.state_dir).get(result.appointment_id)
        self.assertEqual((pending.state, pending.expected_epoch, custody_epoch(self.control.custody, lane)),
                         ("pending", 0, 0))

        claimed = who.coordinator.claim(result.appointment_id, "orla")
        self.assertEqual((claimed.redeemed, claimed.claim.epoch, claimed.payload["previous_epoch"]), (True, 1, 0))
        stored = AppointmentStore(self.state_dir).get(result.appointment_id)
        self.assertEqual((stored.state, stored.redeemed_by, stored.claim_receipt_id),
                         ("redeemed", "orla", claimed.receipt_id))
        self.assertEqual(active_holder(self.control.custody, lane)["receipt_id"], claimed.receipt_id)
        record = self.control.ledger.launch("studio/p1/primary")
        self.assertEqual(record["claims"], [{"appointment_id": result.appointment_id, "receipt_id": claimed.receipt_id,
                                             "epoch": 1, "claimant": "orla"}])
        self.assertEqual(claimed.allocations, (result.allocation.allocation_id,))

        replay = who.coordinator.claim(result.appointment_id, "orla")
        self.assertEqual((replay.redeemed, replay.receipt_id, replay.payload["idempotent"]),
                         (True, claimed.receipt_id, True))
        self.assertEqual(self.control.ledger.launch("studio/p1/primary")["claims"], record["claims"])
        double = who.coordinator.claim(result.appointment_id, "omar")
        self.assertEqual((double.redeemed, double.code), (False, "appointment_already_redeemed"))
        self.assertEqual(custody_epoch(self.control.custody, lane), 1)

    def test_a_second_appointment_for_a_moved_slot_is_refused_as_stale(self):
        who = self.session()
        result = self.started(who, self.rita, "p1")
        rival = mint_appointment(self.control, workspace_root=self.workspace_root, role="orchestrator", target="A",
                                 at=START, release="r1", lane="A", claimant="omar")
        self.assertEqual(rival.expected_epoch, 0)
        self.assertTrue(who.coordinator.claim(result.appointment_id, "orla").redeemed)
        stale = who.coordinator.claim(rival.appointment_id, "omar")
        self.assertEqual((stale.redeemed, stale.code), (False, "stale_epoch"))
        self.assertEqual(custody_epoch(self.control.custody, slot_key("studio", "orchestrator", "A")), 1)


# --------------------------------------------------------------------------- #
# 8. Independent wake status
# --------------------------------------------------------------------------- #

class WakeStatus(Fixture):
    def test_it_reads_live_state_and_changes_nothing(self):
        self.publisher.lose = 1
        who = self.session()
        result = self.started(who, self.rita, "p1")
        watcher = LaunchState(self.state_dir, "studio")         # no writer, transport or publisher
        demand = DemandKey("studio", "p1")

        before = self.effects()
        status = wake_status(watcher, FleetQuotaStore(self.store.path), demand, now=START)
        self.assertEqual(self.effects(), before)
        self.assertEqual((status.holder["actor"], status.custody_epoch, status.lane_appointment_state),
                         ("rita", 0, "pending"))
        self.assertEqual((status.allocation_id, status.allocation_state, status.brief_sha256, status.delivered),
                         (result.allocation.allocation_id, "active", result.brief_sha256, True))
        self.assertEqual((status.publication, status.pending), ("pending", ("publication",)))

        claimed = who.coordinator.claim(result.appointment_id, "orla")
        who.coordinator.publish_pending()
        after = wake_status(watcher, FleetQuotaStore(self.store.path), demand, now=START)
        self.assertEqual((after.holder["actor"], after.custody_epoch, after.lane_appointment_state, after.publication,
                          after.pending), ("orla", claimed.claim.epoch, "redeemed", "published", ()))

        self.provider.set_host(result.allocation.provider_host_id, state="stopped")
        who.fleet.mark_stopped(result.allocation.allocation_id)
        self.clock.advance(3 * HOUR)
        settled = self.effects()
        late = who.coordinator.wake_status(demand)
        self.assertEqual((late.allocation_state, late.pending), ("stopped_assigned", ("lease-ended",)))
        self.assertEqual(self.effects(), settled)
        self.assertEqual(wake_status(watcher, None, DemandKey("studio", "nothing"), now=START).pending,
                         ("no-launch-record",))


# --------------------------------------------------------------------------- #
# 9. Local, existing-host and unapproved starts add no effects
# --------------------------------------------------------------------------- #

class NoExtraEffects(Fixture):
    def test_local_and_existing_host_starts_never_touch_fleet(self):
        who = self.session()
        self.assign("p1")
        local = who.coordinator.start(self.rita, self.request("p1", mode="local"))
        self.assertEqual((local.status, local.mode, local.allocation), ("started", "local", None), local.detail)
        self.assign("p2")
        pinned = who.coordinator.start(self.rita, self.request("p2", mode="existing_host", host="i-0abc"))
        self.assertEqual((pinned.status, pinned.allocation), ("started", None), pinned.detail)
        self.assertEqual([(p.mode, p.host_id, p.allocation_id) for p in self.transport.payloads],
                         [("local", None, None), ("existing_host", "i-0abc", None)])
        self.assertEqual((self.store.allocations(), self.provider.provision_calls, self.provider.purchases), ((), 0, 0))
        self.assertEqual(len(self.lane_appointments()), 1)            # the lane is still appointed once
        self.assertEqual(who.coordinator.start(self.rita, self.request("p1", mode="local")).status, "reused")
        self.assertEqual(who.coordinator.start(self.rita, self.request("p1")).code, "mode-conflict")
        self.assertEqual((self.store.allocations(), self.provider.provision_calls), ((), 0))

    def test_an_existing_host_start_must_name_its_host(self):
        self.assign("p1")
        before = self.effects()
        result = self.session().coordinator.start(self.rita, self.request("p1", mode="existing_host"))
        self.assertNothingHappened(before, result, "host-required")

    def unclaimed(self):
        return mint_appointment(self.control, workspace_root=self.workspace_root, role="orchestrator", target="A",
                                at=START, release="r1", lane="A", claimant="orla")

    def test_unapproved_starts_fail_closed_with_zero_effects(self):
        who = self.session()
        self.assign("p1")
        self.assign("blocked", state="blocked", reason="waiting on review")
        self.assign("elsewhere", ScopePath("acme", "studio", "r2", "B"))
        cases = [
            ("missing-authority", who, None, self.request("p1")),
            ("unapproved-run", who, self.rita, self.request("ghost")),
            ("project-blocked", who, self.rita, self.request("blocked")),
            ("fabricated-scope", who, self.rita, self.request("elsewhere", LANE_A)),
            ("stale-policy", self.session(pin="b" * 40), self.rita, self.request("p1")),
            ("wildcard-only-refused", self.session(ledger=qa.TrustedLedger(perms.packaged_permissions(), None,
                                                                          "packaged")), self.rita, self.request("p1")),
            ("cross-release-refused", who, self.appoint("lead", "r2", "rhea2", release="r2", issued_by="ines"),
             self.request("p1")),
            ("unclaimed-appointment", who, HolderClaim("orla", self.unclaimed().appointment_id, 1),
             self.request("p1")),
        ]
        for code, session, claim, request in cases:
            with self.subTest(code=code):
                before = self.effects()
                self.assertNothingHappened(before, session.coordinator.start(claim, request), code)

    def test_a_worker_may_not_provision(self):
        wanda = self.appoint("worker", "A", "wanda", release="r1", lane="A", issued_by="rita")
        self.assign("p2")
        before = self.effects()
        result = self.session().coordinator.start(wanda, self.request("p2"))
        self.assertNothingHappened(before, result, "not-eligible")


class Dispatchers(Fixture):
    def test_an_approved_dispatcher_binds_without_provisioning(self):
        who = self.session()
        result = self.started(who, self.rita, "p1")
        demand = DemandKey("studio", "p1")
        approved = who.coordinator.approve_dispatcher(self.rita, "dispatch-1213", demand)
        self.assertTrue(approved.ok, approved.detail)
        before = self.effects()
        bound = self.session().coordinator.bind_dispatcher("dispatch-1213", demand)
        self.assertEqual((bound.ok, bound.allocation_id, bound.appointment_id),
                         (True, result.allocation.allocation_id, self.rita.appointment_id))
        self.assertEqual(self.provider.provision_calls, 1)
        self.assertEqual(self.store.allocations(), before[3])
        self.assertEqual(self.store.history(result.allocation.allocation_id), before[4][result.allocation.allocation_id])

    def test_unapproved_unbound_and_stale_dispatchers_cause_nothing(self):
        who = self.session()
        result = self.started(who, self.rita, "p1")
        demand = DemandKey("studio", "p1")
        before = self.effects()
        denied = who.coordinator.bind_dispatcher("dispatch-9", demand)
        self.assertEqual((denied.ok, denied.code), (False, "dispatcher-unapproved"))
        self.assertEqual(self.effects(), before)
        self.assertEqual(self.control.ledger.read()["bindings"], {})

        self.assertTrue(who.coordinator.approve_dispatcher(self.rita, "dispatch-1", demand).ok)
        self.assertEqual(who.coordinator.bind_dispatcher("dispatch-1", DemandKey("studio", "p2")).code,
                         "dispatcher-unapproved")
        orla = who.coordinator.claim(result.appointment_id, "orla").claim
        self.assertEqual(who.coordinator.close_project(orla, demand).status, "closed")
        bindings_before = self.control.ledger.read()["bindings"]
        unbound = who.coordinator.bind_dispatcher("dispatch-1", demand)
        self.assertEqual((unbound.ok, unbound.code), (False, "dispatcher-unbound"))
        self.assertEqual(self.control.ledger.read()["bindings"], bindings_before)
        self.assertEqual(self.provider.provision_calls, 1)

    def test_a_dispatcher_cannot_be_approved_by_a_session_that_is_not_the_live_holder(self):
        who = self.session()
        self.started(who, self.rita, "p1")
        stale = HolderClaim("rita", self.rita.appointment_id, self.rita.epoch + 1)
        denied = who.coordinator.approve_dispatcher(stale, "dispatch-1", DemandKey("studio", "p1"))
        self.assertEqual((denied.ok, denied.code), (False, "stale-epoch"))
        self.assertEqual(self.control.ledger.read()["dispatchers"], {})


# --------------------------------------------------------------------------- #
# 10. R-1: the slot, the lane, direct work and the role's own allowance
# --------------------------------------------------------------------------- #

class AssignmentAndSlot(Fixture):
    def test_a_fabricated_slot_of_an_approved_run_buys_nothing(self):
        who = self.session()
        self.started(who, self.rita, "p1")
        before = self.effects()
        extra = DemandKey("studio", "p1", "extra")
        result = who.coordinator.start(self.rita, self.request("p1", demand=extra, operation_id="op-extra"))
        self.assertNothingHappened(before, result, "slot-not-permitted")
        self.assertEqual((self.provider.purchases, self.provider.charges, len(self.store.allocations())), (1, 1, 1))
        # Fleet refuses it on its own, even if the authority was never told the slots.
        blind = self.session(slots=False).coordinator.start(
            self.rita, self.request("p1", demand=extra, operation_id="op-extra"))
        self.assertNothingHappened(before, blind, "slot-not-permitted")

    def test_a_slot_the_policy_names_is_a_second_machine(self):
        self.open(draft({"allowed_slots": ("primary", "extra")}))
        who = self.session()
        self.started(who, self.rita, "p1")
        extra = who.coordinator.start(self.rita, self.request("p1", demand=DemandKey("studio", "p1", "extra"),
                                                              operation_id="op-extra"))
        self.assertEqual((extra.status, self.provider.purchases, self.provider.charges), ("started", 2, 2))

    def test_the_accepted_assignment_decides_the_lane_and_direct_work(self):
        who = self.session()
        ledger = self.control.ledger

        def assign(run, scope, **changes):
            ledger.assign(ProjectAssignment(workspace="studio", project_run=run, project_slug=run, scope=scope,
                                            state="runnable", **{"assigned_lane": scope.lane, **changes}))

        assign("lane-lies", LANE_A, assigned_lane="B")
        assign("direct-off", RELEASE_R1)
        assign("laned", LANE_A)
        assign("direct-on", RELEASE_R1, direct_lead_allowed=True)
        for run, scope, code in (("lane-lies", LANE_A, "scope-mismatch"), ("direct-off", RELEASE_R1, "direct-lead-disallowed"),
                                 ("laned", RELEASE_R1, "fabricated-scope")):
            with self.subTest(run=run):
                before = self.effects()
                self.assertNothingHappened(before, who.coordinator.start(self.rita, self.request(run, scope)), code)
        # A flattering assignment offered straight to Fleet is refused by the authority, not believed.
        flattering = ProjectAssignment(workspace="studio", project_run="direct-off", project_slug="direct-off",
                                       scope=RELEASE_R1, state="runnable", direct_lead_allowed=True)
        before = self.effects()
        decision = who.fleet.reserve_and_launch(FleetRequest(
            demand=DemandKey("studio", "direct-off"), scope=RELEASE_R1, identity=LimitRequest("op-x", "a1", 1),
            ask=ASK, requester="rita", holder="rita", cleanup_owner="rita", authority_token=self.rita.token,
            assignment=flattering))
        self.assertEqual((decision.outcome, decision.code), ("refused", "not-authorised"))
        self.assertEqual(self.effects(), before)
        # Direct work the assignment approves is work like any other.
        direct = who.coordinator.start(self.rita, self.request("direct-on", RELEASE_R1))
        self.assertEqual((direct.status, direct.allocation.scope), ("started", RELEASE_R1), direct.detail)

    def test_a_role_allowance_below_the_scope_ceiling_binds_by_the_role_presented(self):
        self.open(draft({"role_allowances": {"lead@release": 1, "orchestrator@lane": 2}}))
        lead, ops = self.session(), self.session()
        first = self.started(lead, self.rita, "p1")
        self.assign("p2")
        full = lead.coordinator.start(self.rita, self.request("p2"))
        self.assertEqual((full.status, full.code), ("waiting", "role-ceiling-reached"))
        # The same person cannot ask under a different role than the appointment they hold.
        orla = ops.coordinator.claim(first.appointment_id, "orla").claim
        second = ops.coordinator.start(orla, self.request("p2"))
        self.assertEqual((second.status, second.allocation.requester), ("started", "orla"), second.detail)
        self.assign("p3")
        third = ops.coordinator.start(orla, self.request("p3"))
        self.assertEqual((third.status, third.code), ("waiting", "role-ceiling-reached"))
        self.assertEqual((self.provider.purchases, self.provider.charges), (2, 2))
        query = AuthorityQuery("reserve", "orla", orla.token, DemandKey("studio", "p3"), LANE_A, role="lead")
        self.assertEqual(ops.authority.check(query).code, "role-mismatch")


# --------------------------------------------------------------------------- #
# 11. R-2: every privileged action is judged for the presented appointment
# --------------------------------------------------------------------------- #

class PrivilegedOperations(Fixture):
    def setUp(self):
        super().setUp()
        self.lead = self.session()
        self.one = self.started(self.lead, self.rita, "p1")
        self.demand = DemandKey("studio", "p1")
        self.alloc = self.one.allocation.allocation_id
        self.orla = self.lead.coordinator.claim(self.one.appointment_id, "orla").claim
        self.wanda = self.appoint("worker", "A", "wanda", release="r1", lane="A", issued_by="rita")

    def refused(self, claim, session=None, handover=True):
        """Every privileged action, offered by ``claim``: each must be refused and change nothing."""

        session = session or self.session()
        before = self.effects()
        coordinator, fleet = session.coordinator, session.fleet
        outcomes = {
            "appoint_lane": coordinator.appoint_lane(claim, LANE_A, claimant="eve").code,
            "approve_dispatcher": coordinator.approve_dispatcher(claim, "dispatch-x", self.demand).code,
            "close": coordinator.close_project(claim, self.demand).code,
        }
        for name, call in (("stop", lambda: fleet.stop_host(self.alloc, actor=claim.actor, authority_token=claim.token)),
                           ("release", lambda: fleet.release_host(self.alloc, actor=claim.actor,
                                                                  authority_token=claim.token)),
                           ("cancel", lambda: fleet.cancel_before_launch(self.alloc, actor=claim.actor,
                                                                         authority_token=claim.token)),
                           ("grow_disk", lambda: fleet.reserve_disk_growth(self.alloc, 10, claim.token,
                                                                           actor=claim.actor)),
                           ("renew", lambda: fleet.renew_lease(self.renewal(claim))),
                           *((("handover", lambda: fleet.record_handover(self.alloc, new_holder=claim.actor,
                                                                         authority_token=claim.token)),)
                             if handover else ())):
            with self.assertRaises(FleetQuotaRefused, msg=name) as caught:
                call()
            outcomes[name] = caught.exception.code
        self.assertEqual(self.effects(), before)
        self.assertEqual((self.provider.stop_calls, self.provider.release_calls), (0, 0))
        return outcomes

    def test_a_worker_may_do_none_of_it(self):
        refused = self.refused(self.wanda)
        self.assertEqual(refused["appoint_lane"], "not-eligible")
        self.assertEqual(refused["approve_dispatcher"], "not-eligible")
        self.assertEqual(refused["close"], "not-eligible")
        for name in ("stop", "release", "cancel", "grow_disk", "handover", "renew"):
            self.assertEqual(refused[name], "not-authorised", name)

    def test_a_lane_holder_the_ledger_never_named_may_do_none_of_it_either(self):
        limited = self.session(ledger=trusted(LEAD_ONLY))
        refused = self.refused(self.orla, limited, handover=False)      # holding is not provisioning
        for name in ("appoint_lane", "approve_dispatcher", "close"):
            self.assertNotIn(refused[name], (None, ""), name)
        for name in ("stop", "release", "cancel", "grow_disk", "renew"):
            self.assertEqual(refused[name], "not-authorised", name)
        # The Lead, whom the ledger does name, still can.
        self.assertTrue(limited.coordinator.approve_dispatcher(self.rita, "dispatch-1", self.demand).ok)
        self.clock.advance(60)
        renewed = limited.fleet.renew_lease(self.renewal(self.rita))
        self.assertEqual(renewed.allocation.lease_expires_at, self.clock() + renewed.allocation.ask.lease_seconds)

    def test_the_cleanup_owner_recorded_on_the_allocation_may_clean_up_and_nothing_more(self):
        self.assign("p2")
        mine = self.lead.coordinator.start(self.rita, self.request("p2", cleanup_owner="wanda"))
        self.assertEqual(mine.status, "started", mine.detail)
        who = self.session()
        # Not the owner of p1's machine: refused. The owner of p2's: closes it, once.
        self.assertEqual(who.coordinator.close_project(self.wanda, self.demand).code, "not-eligible")
        self.assertEqual(who.coordinator.appoint_lane(self.wanda, LANE_A, claimant="eve").code, "not-eligible")
        closed = who.coordinator.close_project(self.wanda, DemandKey("studio", "p2"))
        self.assertEqual((closed.status, closed.allocation.state), ("closed", "released"), closed.detail)
        self.assertEqual(self.provider.release_calls, 1)
        # A caller cannot name itself cleanup owner afterwards: the record is Fleet's.
        query = AuthorityQuery("release", "wanda", self.wanda.token, self.demand, LANE_A, self.alloc)
        self.assertEqual(who.authority.check(query).code, "not-eligible")

    def test_a_same_person_second_appointment_is_never_borrowed(self):
        rita_r2 = self.appoint("lead", "r2", "rita", release="r2", issued_by="ines")
        self.assertEqual((rita_r2.actor, self.rita.actor), ("rita", "rita"))
        self.assign("q1", LANE_B2)
        who = self.session()
        before = self.effects()
        borrowed = who.coordinator.start(self.rita, self.request("q1", LANE_B2))
        self.assertNothingHappened(before, borrowed, "cross-release-refused")
        started = who.coordinator.start(rita_r2, self.request("q1", LANE_B2))
        self.assertEqual(started.status, "started", started.detail)
        # And the r2 appointment cannot be used to reach back into r1.
        self.assign("q2")
        before = self.effects()
        self.assertNothingHappened(before, who.coordinator.start(rita_r2, self.request("q2")), "cross-release-refused")

    def test_cross_release_authority_cannot_be_self_declared(self):
        who = self.session()
        before = self.effects()
        for claim in (self.rita, self.orla, self.wanda):
            with self.subTest(actor=claim.actor):
                forged = who.coordinator.appoint_lane(claim, LANE_A, claimant="eve", cross_release=("r2",))
                self.assertIsNone(forged.appointment)
                self.assertEqual(self.effects(), before)
        self.assertEqual(who.coordinator.appoint_lane(self.rita, LANE_A, claimant="eve",
                                                      cross_release=("r2",)).code, "cross-release-refused")
        # The Workspace Lead's own authority reaches r2, so the declaration is hers to make, and is recorded.
        granted = who.coordinator.appoint_lane(self.ines, LANE_A, claimant="omar", cross_release=("r2",))
        self.assertIsNotNone(granted.appointment, granted.detail)
        declaration = self.control.ledger.read()["declarations"][granted.appointment.appointment_id]
        self.assertEqual(declaration, {"issued_by": "ines", "cross_release": ["r2"]})
        self.assertEqual(who.coordinator.appoint_lane(self.rita, LANE_A, claimant="eve").code, None)


# --------------------------------------------------------------------------- #
# 12. R-5: one delivery, one purchase, one receipt, and a fenced old holder
# --------------------------------------------------------------------------- #

class OnceOnlyDelivery(Fixture):
    def race(self, *calls):
        barrier, results = threading.Barrier(len(calls)), [None] * len(calls)

        def run(index, call):
            barrier.wait()
            try:
                results[index] = call()
            except BaseException as error:
                results[index] = error

        threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results

    def test_two_barrier_synchronised_sessions_deliver_exactly_once(self):
        self.assign("p1")
        self.transport.hook = lambda: time.sleep(0.3)       # The first sender is still inside the transport.
        one, two = self.session(), self.session()
        results = self.race(lambda: one.coordinator.start(self.rita, self.request("p1")),
                            lambda: two.coordinator.start(self.rita, self.request("p1")))
        for result in results:
            self.assertNotIsInstance(result, BaseException)
        # Whoever loses the race either finds the delivery done, or finds the machine still being settled by the
        # winner and waits; never a second sender. The next start finds it delivered.
        statuses = sorted(result.status for result in results)
        self.assertEqual(statuses.count("started"), 1, statuses)
        self.assertTrue(set(statuses) <= {"started", "reused", "pending"}, statuses)
        self.assertEqual(self.session().coordinator.start(self.rita, self.request("p1")).status, "reused")
        self.assertEqual(len(self.transport.keys), 1)                     # the transport was called once
        self.assertEqual((len(self.transport.payloads), len(self.lane_appointments())), (1, 1))
        self.assertEqual((self.provider.provision_calls, self.provider.purchases, self.provider.charges), (1, 1, 1))
        self.assertEqual(len(self.publisher.posts), 1)
        record = self.control.ledger.launch("studio/p1/primary")
        self.assertEqual((record["delivery"]["state"], record["delivery"]["receipt"], record["delivery"]["attempts"]),
                         ("delivered", "delivery-1", 1))
        self.assertEqual(record["delivery"]["key"], self.transport.keys[0])

    def test_an_accepted_but_lost_reply_is_read_back_not_resent(self):
        self.transport.lose_reply = 1
        self.assign("p1")
        first = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((first.status, first.code), ("pending", "delivery-failed"))
        record = self.control.ledger.launch("studio/p1/primary")
        self.assertEqual((record["delivery"]["state"], len(self.transport.payloads)), ("claimed", 1))
        second = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual(second.status, "started", second.detail)
        self.assertEqual((self.transport.lookups, len(self.transport.keys), len(self.transport.payloads)), (1, 1, 1))
        record = self.control.ledger.launch("studio/p1/primary")
        self.assertEqual((record["delivery"]["state"], record["delivery"]["receipt"]), ("delivered", "delivery-1"))
        self.assertEqual((self.provider.purchases, self.provider.charges, len(self.publisher.posts)), (1, 1, 1))
        self.assertEqual(self.session().coordinator.start(self.rita, self.request("p1")).status, "reused")
        self.assertEqual(len(self.transport.keys), 1)

    def test_without_a_readback_the_same_key_makes_the_resend_safe(self):
        self.transport.lose_reply = 1
        self.transport.lookup_delivery = None
        self.assign("p1")
        self.session().coordinator.start(self.rita, self.request("p1"))
        second = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual(second.status, "started", second.detail)
        self.assertEqual((len(self.transport.keys), len(set(self.transport.keys)), len(self.transport.payloads)),
                         (2, 1, 1))

    def test_a_crash_after_the_claim_and_before_the_send_sends_once_later(self):
        self.assign("p1")

        def die():
            self.transport.hook = None
            raise InjectedCrash("injected: the process died before the send")

        self.transport.hook = die
        with self.assertRaises(InjectedCrash):
            self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual(self.control.ledger.launch("studio/p1/primary")["delivery"]["state"], "claimed")
        self.assertEqual(len(self.transport.payloads), 0)
        done = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((done.status, len(self.transport.payloads), self.provider.purchases), ("started", 1, 1))

    def displace_rita(self):
        """Another Lead redeems r1's Lead slot: rita is no longer its holder."""

        return self.appoint("lead", "r1", "ross", release="r1", issued_by="ines")

    def test_a_holder_displaced_after_admission_buys_a_machine_but_delivers_nothing(self):
        self.assign("p1")
        who = self.session()
        real = who.fleet.reserve_and_launch

        def reserve_then_lose_custody(request):
            decision = real(request)
            self.displace_rita()
            return decision

        who.fleet.reserve_and_launch = reserve_then_lose_custody
        result = who.coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((result.status, result.code), ("refused", "stale-holder"))
        self.assertEqual((len(self.transport.keys), len(self.lane_appointments())), (0, 0))
        self.assertIsNone(self.control.ledger.launch("studio/p1/primary"))
        self.assertEqual(self.provider.purchases, 1)

    def test_a_holder_displaced_before_the_transport_is_called_is_fenced_and_its_successor_delivers(self):
        self.assign("p1")
        who = self.session()
        real, ross = who.coordinator._ensure_lane, []

        def ensure_then_lose_custody(*arguments):
            lane = real(*arguments)
            ross.append(self.displace_rita())
            return lane

        who.coordinator._ensure_lane = ensure_then_lose_custody
        result = who.coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((result.status, result.code), ("refused", "stale-holder"))
        self.assertEqual(len(self.transport.keys), 0)
        self.assertEqual(self.control.ledger.launch("studio/p1/primary")["delivery"]["state"], "pending")
        resumed = self.session().coordinator.start(ross[0], self.request("p1"))
        self.assertEqual((resumed.status, len(self.transport.payloads), self.provider.purchases),
                         ("started", 1, 1), resumed.detail)
        stale_epoch = self.session().coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((stale_epoch.status, stale_epoch.code), ("refused", "stale-holder"))
        self.assertEqual(len(self.transport.keys), 1)


# --------------------------------------------------------------------------- #
# 13. R-6: one enforced disposal boundary
# --------------------------------------------------------------------------- #

class DisposalBoundary(Fixture):
    """The real authority, coordinator, writer, guard, task driver and recovery coordinator, in one fixture."""

    def setUp(self):
        super().setUp()
        self.open(draft(**{"lane:studio/A": 8}))
        self.ops = self.session(jobs=True)
        self.one = self.started(self.ops, self.rita, "p1")
        self.orla = self.ops.coordinator.claim(self.one.appointment_id, "orla").claim

    def machine(self, run, *, checkpointed=True):
        """Start another run's machine whose job is running, with its work claimed."""

        result = self.one if run == "p1" else self.started(self.ops, self.rita, run)
        allocation = result.allocation
        assignment = work_for(f"MQ-5/{run}")
        self.work.claims[allocation.allocation_id] = assignment
        self.driver.bind(allocation)
        if checkpointed:
            refs = [self.checkpoints.upload(assignment, 0, b"unpushed patch"),
                    self.checkpoints.upload(assignment, 1, b"evidence", kind="evidence")]
            self.checkpoints.commit(assignment, refs, base_revision="abc123", next_step="finish MQ-5",
                                    uploaded_at="2026-12-30T00:00:00Z")
        return allocation

    def unsafe_calls(self):
        return (self.provider.stop_calls, self.provider.release_calls, len(self.driver.stop_calls))

    def test_work_without_a_stored_checkpoint_is_never_stopped(self):
        allocation = self.machine("p1", checkpointed=False)
        result = self.ops.coordinator.close_project(self.orla, DemandKey("studio", "p1"))
        self.assertEqual((result.status, result.code), ("refused", "no-verified-checkpoint"))
        self.assertEqual(self.unsafe_calls(), (0, 0, 0))
        self.assertEqual(self.store.allocation(allocation.allocation_id).state, "active")
        self.assertIsNone(self.control.ledger.launch("studio/p1/primary")["closed"])

    def test_a_host_that_is_not_exclusively_ours_is_never_touched(self):
        for index, ownership in enumerate((HostOwnershipClass.SHARED, HostOwnershipClass.LOCAL,
                                           HostOwnershipClass.PRE_EXISTING, HostOwnershipClass.INDEPENDENT)):
            with self.subTest(ownership=ownership.value):
                run = f"x{index}"
                allocation = self.machine(run)
                self.ops.recovery.classify(allocation.provider_host_id, ownership,
                                           allocation_id=allocation.allocation_id)
                result = self.ops.coordinator.close_project(self.rita, DemandKey("studio", run))
                self.assertEqual((result.status, result.code), ("refused", f"{ownership.value}-host-protected"))
                self.assertEqual(self.store.allocation(allocation.allocation_id).state, "active")
                self.assertIsNone(self.control.ledger.launch(f"studio/{run}/primary")["closed"])
        self.assertEqual(self.unsafe_calls(), (0, 0, 0))

    def test_a_drained_exclusive_host_is_released_once_on_provider_evidence(self):
        allocation = self.machine("p1")
        result = self.ops.coordinator.close_project(self.orla, DemandKey("studio", "p1"))
        self.assertEqual((result.status, result.allocation.state, result.allocation.disposition),
                         ("closed", "released", "terminated"), result.detail)
        self.assertEqual(self.provider.release_calls, 1)
        self.assertEqual(self.store.history(allocation.allocation_id)[-1].event, "release")
        self.assertEqual([e.event for e in self.store.history(allocation.allocation_id)].count("release"), 1)
        again = self.ops.coordinator.close_project(self.orla, DemandKey("studio", "p1"))
        self.assertEqual((again.status, again.code), ("refused", "unknown-allocation"))
        self.assertEqual(self.provider.release_calls, 1)
        self.assertEqual((self.provider.purchases, self.provider.charges), (1, 1))

    def test_nothing_is_disposed_of_without_the_recovery_coordinator(self):
        self.machine("p1")
        bare = self.session(recovery=False)
        result = bare.coordinator.close_project(self.orla, DemandKey("studio", "p1"))
        self.assertEqual((result.status, result.code), ("refused", "recovery-coordinator-required"))
        self.assertEqual(self.unsafe_calls(), (0, 0, 0))
        self.assertEqual(self.provider.release_calls, 0)

    def test_a_refusal_of_the_gate_is_a_result_and_leaves_the_launch_open(self):
        allocation = self.machine("p1")

        def refuse(request):
            raise HostMutationRefused("host-protected", "injected: the gate said no")

        self.ops.recovery.close_assignment = refuse
        result = self.ops.coordinator.close_project(self.orla, DemandKey("studio", "p1"))
        self.assertEqual((result.status, result.code, result.allocation.allocation_id),
                         ("refused", "host-protected", allocation.allocation_id))
        self.assertIsNone(self.control.ledger.launch("studio/p1/primary")["closed"])

    def test_an_unauthorised_caller_drains_nothing(self):
        self.machine("p1")
        wanda = self.appoint("worker", "A", "wanda", release="r1", lane="A", issued_by="rita")
        result = self.ops.coordinator.close_project(wanda, DemandKey("studio", "p1"))
        self.assertEqual((result.status, result.code), ("refused", "not-eligible"))
        self.assertEqual(self.unsafe_calls(), (0, 0, 0))


# --------------------------------------------------------------------------- #
# 14. R-8: no reuse of a machine past its lease, no binding to a machine that is not running
# --------------------------------------------------------------------------- #

class ExpiredAndReopened(Fixture):
    def test_an_expired_active_machine_is_neither_reused_nor_delivered_to(self):
        who = self.session()
        self.started(who, self.rita, "p1")
        self.transport.failures = 1
        self.assign("p2")
        pending = who.coordinator.start(self.rita, self.request("p2"))
        self.assertEqual(pending.code, "delivery-failed")
        self.clock.advance(2 * HOUR + 1)
        before = self.effects()
        for run in ("p1", "p2"):
            with self.subTest(run=run):
                result = who.coordinator.start(self.rita, self.request(run))
                self.assertNothingHappened(before, result, "lease-expired")
        self.assertEqual((len(self.transport.keys), self.provider.purchases), (2, 2))

    def test_a_lifetime_that_is_over_is_named_as_such(self):
        who = self.session()
        allocation = self.started(who, self.rita, "p1").allocation
        lapsed = who.coordinator._lapsed(replace(allocation, lease_expires_at=None), START + 8 * HOUR)
        self.assertEqual(lapsed[0], "lifetime-over")
        self.assertIsNone(who.coordinator._lapsed(replace(allocation, state="stopped_assigned"), START + 99 * HOUR))

    def approved(self, who, run):
        result = self.started(who, self.rita, run)
        demand = DemandKey("studio", run)
        self.assertTrue(who.coordinator.approve_dispatcher(self.rita, f"dispatch-{run}", demand).ok)
        return result.allocation, demand

    def test_a_dispatcher_binds_only_to_an_unexpired_running_machine(self):
        who = self.session()
        live, live_demand = self.approved(who, "live")
        self.assertTrue(who.coordinator.bind_dispatcher("dispatch-live", live_demand).ok)

        stopped, stopped_demand = self.approved(who, "stopped")
        self.provider.set_host(stopped.provider_host_id, state="stopped")
        who.fleet.mark_stopped(stopped.allocation_id)

        draining, draining_demand = self.approved(who, "draining")
        self.provider.release_host = lambda host_id: None       # the release is requested and never lands
        pending = who.coordinator.close_project(self.rita, draining_demand)
        self.assertEqual(pending.status, "pending", pending.detail)
        self.assertEqual(self.store.allocation(draining.allocation_id).state, "draining")

        before = self.control.ledger.read()["bindings"]
        for name, demand, state in (("stopped", stopped_demand, "stopped_assigned"),
                                    ("draining", draining_demand, "draining")):
            with self.subTest(state=state):
                refused = who.coordinator.bind_dispatcher(f"dispatch-{name}", demand)
                self.assertEqual((refused.ok, refused.code), (False, "dispatcher-unbound"))
                self.assertIn(state, refused.detail)
        self.assertEqual(self.control.ledger.read()["bindings"], before)

        self.clock.advance(2 * HOUR + 1)
        expired = who.coordinator.bind_dispatcher("dispatch-live", live_demand)
        self.assertEqual((expired.ok, expired.code), (False, "lease-expired"))

    def test_a_terminated_generation_is_never_revived_and_a_newer_one_reopens(self):
        who = self.session()
        first = self.started(who, self.rita, "p1")
        demand = DemandKey("studio", "p1")
        closed = who.coordinator.close_project(self.rita, demand)
        self.assertEqual(closed.status, "closed", closed.detail)
        self.assertEqual(self.store.terminated_generation(demand), 1)
        before = self.effects()
        for changes, code in (({}, "attempt-finished"),
                              ({"operation_id": "op-again", "attempt_id": "a2"}, "generation-terminated")):
            with self.subTest(changes=changes):
                stale = self.session().coordinator.start(self.rita, self.request("p1", **changes))
                self.assertNothingHappened(before, stale, code)
        reopened = self.session().coordinator.start(
            self.rita, self.request("p1", operation_id="op-again", attempt_id="a2", generation=2))
        self.assertEqual(reopened.status, "started", reopened.detail)
        self.assertNotEqual(reopened.allocation.allocation_id, first.allocation.allocation_id)
        self.assertEqual((self.provider.purchases, self.provider.charges), (2, 2))
        self.assertEqual(len(self.control.ledger.read()["archive"]), 1)


# --------------------------------------------------------------------------- #
# 15. R-9: the donor's custody ends on the donor's own slot
# --------------------------------------------------------------------------- #

class DonorCustody(Fixture):
    def setUp(self):
        super().setUp()
        self.lead, self.ops = self.session(), self.session()
        self.one = self.started(self.lead, self.rita, "p1")
        self.two = self.started(self.lead, self.rita, "p2", LANE_B, lane_claimant="bea")
        self.orla = self.ops.coordinator.claim(self.one.appointment_id, "orla").claim      # lane A's holder
        self.bea = self.ops.coordinator.claim(self.two.appointment_id, "bea").claim        # lane B's holder
        self.demand, self.alloc = DemandKey("studio", "p1"), self.one.allocation.allocation_id
        self.assign("p1", LANE_B)                    # the run was accepted into lane B; its charge has not moved

    def move(self, who=None, claim=None):
        return (who or self.lead).coordinator.move_allocation(claim or self.rita, self.demand, LANE_B,
                                                              operation_id="mv-1", new_holder="bea")

    def test_a_different_holder_of_the_destination_lane_is_not_the_donor_returning(self):
        moved = self.move()
        self.assertTrue(moved.committed, moved.detail)
        self.assertEqual((moved.allocation.scope, moved.allocation.donor_scope, moved.allocation.holder),
                         (LANE_B, LANE_A, "bea"))
        record = self.control.ledger.launch(self.demand)
        intent = record["moves"][0]
        self.assertEqual((intent["donor_scope"], intent["target_scope"], intent["donor_slot"], intent["target_slot"]),
                         (LANE_A.key, LANE_B.key, slot_key("studio", "orchestrator", "A"),
                          slot_key("studio", "orchestrator", "B")))
        self.assertEqual((intent["donor_holder"]["actor"], intent["donor_epoch"]), ("orla", 1))
        self.assertEqual((record["scope"], record["lane_slot"]),
                         (asdict_scope(LANE_B), slot_key("studio", "orchestrator", "B")))
        # Both holders are live; the donor's slot stays blocked.
        self.assertFalse(self.lead.authority.donor_custody_ended(self.alloc, LANE_A))
        early = self.lead.coordinator.confirm_donor_returned(self.alloc)
        self.assertEqual((early.committed, early.code), (False, "disposition-unverified"))
        self.assertEqual((self.held("lane:studio/A"), self.held("lane:studio/B")), (1, 2))
        # Nobody but the donor may say the donor is done.
        stranger = self.ops.coordinator.settle_donor_custody(self.bea, self.alloc)
        self.assertEqual((stranger.committed, stranger.code), (False, "not-the-donor"))
        lead = self.ops.coordinator.settle_donor_custody(self.rita, self.alloc)
        self.assertEqual((lead.committed, lead.code), (False, "not-the-donor"))
        self.assertEqual(self.held("lane:studio/A"), 1)

        settled = self.ops.coordinator.settle_donor_custody(self.orla, self.alloc)
        self.assertTrue(settled.committed, settled.detail)
        self.assertTrue(self.lead.authority.donor_custody_ended(self.alloc, LANE_A))
        returned = self.lead.coordinator.confirm_donor_returned(self.alloc)
        self.assertTrue(returned.committed, returned.detail)
        self.assertEqual((self.held("lane:studio/A"), self.held("lane:studio/B")), (0, 2))
        self.assertEqual((self.provider.purchases, self.provider.charges), (2, 2))

    def test_a_crash_after_fleets_commit_converges_on_one_transfer(self):
        crashing = self.session()
        real = crashing.fleet.transfer_allocation

        def commit_then_die(request):
            real(request)
            raise InjectedCrash("injected: the process died after Fleet committed")

        crashing.fleet.transfer_allocation = commit_then_die
        with self.assertRaises(InjectedCrash):
            self.move(crashing)
        moved = self.store.allocation(self.alloc)
        self.assertEqual((moved.scope, moved.donor_scope), (LANE_B, LANE_A))
        stale = self.control.ledger.launch(self.demand)
        self.assertEqual((stale["scope"], len(stale["moves"])), (asdict_scope(LANE_A), 1))     # the ledger never heard

        replay = self.move(self.session())
        self.assertTrue(replay.committed, replay.detail)
        events = [event.event for event in self.store.history(self.alloc)]
        self.assertEqual((events.count("transfer_committed"), events.count("transfer_attempt"),
                          events.count("transfer_rejected")), (1, 1, 0))
        final = self.store.allocation(self.alloc)
        self.assertEqual((final.scope, final.donor_scope, final.holder, final.transfer_operation_id),
                         (LANE_B, LANE_A, "bea", "mv-1"))
        record = self.control.ledger.launch(self.demand)
        self.assertEqual((record["scope"], record["lane_slot"], len(record["moves"])),
                         (asdict_scope(LANE_B), slot_key("studio", "orchestrator", "B"), 1))
        self.assertEqual(record["moves"][0]["donor_holder"]["actor"], "orla")
        # The donor is still blocked, exactly as if nothing had crashed.
        self.assertFalse(self.lead.authority.donor_custody_ended(self.alloc, LANE_A))
        self.assertEqual((self.held("lane:studio/A"), self.held("lane:studio/B")), (1, 2))
        # The same operation aimed elsewhere is a conflict, never a second move.
        other = self.lead.coordinator.move_allocation(self.rita, self.demand, LANE_A2, operation_id="mv-1",
                                                      new_holder="bea")
        self.assertEqual((other.committed, other.code), (False, "operation-conflict"))

    def test_a_lane_reappointed_over_a_live_donor_job_is_not_the_donor_returning(self):
        self.assertTrue(self.move().committed)
        self.work.claims[self.alloc] = work_for("banodoco/otto#1239-MQ-5", holder="orla")      # live, uncheckpointed
        # The donor cannot call its own work settled while the work source still shows it running.
        unsettled = self.ops.coordinator.settle_donor_custody(self.orla, self.alloc)
        self.assertEqual((unsettled.committed, unsettled.code), (False, "donor-work-unsettled"))
        # A new orchestrator takes lane A over the job: the donor is fenced, but its work did not leave.
        appointed = self.ops.coordinator.appoint_lane(self.rita, LANE_A, claimant="omar")
        self.assertTrue(self.ops.coordinator.claim(appointed.appointment.appointment_id, "omar").redeemed)
        self.assertFalse(self.ops.coordinator.state.verify(self.orla).allowed)
        self.assertFalse(self.lead.authority.donor_custody_ended(self.alloc, LANE_A))
        early = self.lead.coordinator.confirm_donor_returned(self.alloc)
        self.assertEqual((early.committed, early.code), (False, "disposition-unverified"))
        self.assertEqual(self.held("lane:studio/A"), 1)
        # Only once the work source reports the job gone is the fenced donor's slot returned.
        del self.work.claims[self.alloc]
        returned = self.lead.coordinator.confirm_donor_returned(self.alloc)
        self.assertTrue(returned.committed, returned.detail)
        self.assertEqual(self.held("lane:studio/A"), 0)

    def test_an_authority_with_no_work_source_never_calls_a_fenced_donor_returned(self):
        self.assertTrue(self.move().committed)
        blind = self.session()
        blind.authority.work = None
        appointed = self.ops.coordinator.appoint_lane(self.rita, LANE_A, claimant="omar")
        self.assertTrue(self.ops.coordinator.claim(appointed.appointment.appointment_id, "omar").redeemed)
        self.assertFalse(blind.authority.donor_custody_ended(self.alloc, LANE_A))


def asdict_scope(scope):
    return {"portfolio": scope.portfolio, "workspace": scope.workspace, "release": scope.release, "lane": scope.lane}


# --------------------------------------------------------------------------- #
# 16. R-10: the handover reaches Fleet, and the Hub shows it
# --------------------------------------------------------------------------- #

class HandoverReachesTheRegister(Fixture):
    REPO, ISSUE, AUDIENCE, BOT = "banodoco/otto-hub", 7, "org-members", "otto-register-bot"

    def publisher_and_hub(self):
        destination = RegisterDestination(
            repository=self.REPO, issue=self.ISSUE, hub_owner="hub-owner", approved_audience=self.AUDIENCE,
            authorized_writer=self.BOT, recovery_contact="fleet-operator", stale_after_seconds=900)
        audience = AudiencePolicy(role_aliases={"rita": "Lead", "orla": "Orchestrator"})
        audience.verify(destination, observed_visibility=self.AUDIENCE, verified_by="hub-owner")
        hub = FixtureHub(writer=self.BOT, repository=self.REPO, issue=self.ISSUE, visibility=self.AUDIENCE)
        return MachineAllocationsPublisher(
            store=FleetQuotaStore(self.store.path), ceilings=self.config.ceilings, destination=destination,
            audience=audience, hub=hub, clock=self.clock), hub

    def comment(self, hub):
        [comment] = [c for c in hub.comments_of(self.REPO, self.ISSUE) if "Machine allocation" in c.body]
        return comment

    def test_start_claim_and_close_show_one_comment_through_its_whole_life(self):
        publisher, hub = self.publisher_and_hub()
        who = self.session()
        result = self.started(who, self.rita, "p1")
        alloc = result.allocation.allocation_id
        self.assertTrue(publisher.sync().ok)
        started = self.comment(hub)
        self.assertIn("| Current holder | Lead |", started.body)
        self.assertIn("**running**", started.body)

        claimed = self.session().coordinator.claim(result.appointment_id, "orla")
        self.assertEqual(claimed.handovers, {alloc: "recorded"})
        self.assertEqual(self.store.allocation(alloc).holder, "orla")
        handovers = [e for e in self.store.history(alloc) if e.event == "handover"]
        self.assertEqual(len(handovers), 1)
        self.assertEqual((handovers[0].detail["old_holder"], handovers[0].detail["new_holder"],
                          handovers[0].detail["appointment_id"], handovers[0].detail["holder_epoch"]),
                         ("rita", "orla", result.appointment_id, 1))
        self.assertTrue(publisher.sync().ok)
        handed = self.comment(hub)
        self.assertEqual(handed.comment_id, started.comment_id)         # the same comment, edited
        self.assertIn("| Current holder | Orchestrator |", handed.body)
        self.assertNotIn("| Current holder | Lead |", handed.body)

        replayed = self.session().coordinator.claim(result.appointment_id, "orla")
        self.assertEqual(replayed.handovers, {alloc: "recorded"})
        self.assertEqual(len([e for e in self.store.history(alloc) if e.event == "handover"]), 1)

        closed = self.session().coordinator.close_project(claimed.claim, DemandKey("studio", "p1"))
        self.assertEqual((closed.status, closed.allocation.state), ("closed", "released"), closed.detail)
        self.assertTrue(publisher.sync().ok)
        final = self.comment(hub)
        self.assertEqual(final.comment_id, started.comment_id)
        self.assertIn("| Last holder | Orchestrator |", final.body)
        self.assertIn("released (terminated)", final.body)
        self.assertEqual((self.provider.purchases, self.provider.charges, self.provider.release_calls), (1, 1, 1))
        self.assertEqual(len(hub.comments_of(self.REPO, self.ISSUE)), 1)

    def test_a_project_started_by_the_lead_in_a_held_lane_shows_the_lane_holder_from_creation(self):
        publisher, hub = self.publisher_and_hub()
        who = self.session()
        one = self.started(who, self.rita, "p1")
        orla = self.session().coordinator.claim(one.appointment_id, "orla").claim
        two = self.started(who, self.rita, "p2")
        alloc = two.allocation.allocation_id
        self.assertEqual((two.allocation.holder, two.holder["actor"]), ("orla", "orla"))
        self.assertEqual(self.store.allocation(alloc).holder, "orla")
        handovers = [event for event in self.store.history(alloc) if event.event == "handover"]
        self.assertEqual([(e.detail["old_holder"], e.detail["new_holder"], e.detail["holder_epoch"])
                          for e in handovers], [("rita", "orla", 1)])
        self.assertTrue(publisher.sync().ok)
        bodies = [c.body for c in hub.comments_of(self.REPO, self.ISSUE) if "Machine allocation" in c.body]
        self.assertEqual(len(bodies), 2)
        self.assertTrue(all("| Current holder | Orchestrator |" in body for body in bodies), bodies)
        # A retry by the Lead changes nothing, and the holder stays the lane's through retirement.
        who.coordinator.start(self.rita, self.request("p2"))
        self.assertEqual(len([e for e in self.store.history(alloc) if e.event == "handover"]), 1)
        closed = self.session().coordinator.close_project(orla, DemandKey("studio", "p2"))
        self.assertEqual(closed.status, "closed", closed.detail)
        self.assertTrue(publisher.sync().ok)
        finals = [c.body for c in hub.comments_of(self.REPO, self.ISSUE) if "Machine allocation" in c.body]
        self.assertTrue(any("| Last holder | Orchestrator |" in body for body in finals), finals)
        self.assertEqual(self.store.allocation(alloc).holder, "orla")

    def test_a_displaced_session_cannot_record_itself_as_the_holder(self):
        who = self.session()
        result = self.started(who, self.rita, "p1")
        alloc = result.allocation.allocation_id
        orla = who.coordinator.claim(result.appointment_id, "orla").claim
        newer = self.lead_reappoints()
        self.assertEqual(self.store.allocation(alloc).holder, "omar")       # the newer holder's claim moved it
        with self.assertRaises(FleetQuotaRefused) as caught:
            who.fleet.record_handover(alloc, new_holder="orla", authority_token=orla.token,
                                      appointment_id=orla.appointment_id, holder_epoch=orla.epoch)
        self.assertEqual(caught.exception.code, "not-authorised")
        self.assertEqual(newer.actor, "omar")

    def lead_reappoints(self):
        appointed = self.session().coordinator.appoint_lane(self.rita, LANE_A, claimant="omar")
        claimed = self.session().coordinator.claim(appointed.appointment.appointment_id, "omar")
        self.assertTrue(claimed.redeemed, claimed.detail)
        return claimed.claim


# --------------------------------------------------------------------------- #
# 17. R2: the role presented, the release covered, one delivery and the right machine
# --------------------------------------------------------------------------- #

class PresentedRoleGoverns(Fixture):
    """ines is the Workspace Lead and also a Release Lead of r1; the Release Lead role may not provision."""

    def setUp(self):
        super().setUp()
        self.open(draft({"role_allowances": {"lead@workspace": 2, "lead@release": 0}}))
        self.who = self.session()
        self.one = self.started(self.who, self.ines, "p1")
        self.alloc, self.demand = self.one.allocation.allocation_id, DemandKey("studio", "p1")
        self.assign("p1", LANE_B)                          # accepted into lane B; the charge has not moved
        self.ines_r1 = self.appoint("lead", "r1", "ines", release="r1", issued_by="ines")

    def transfer(self, token, **role):
        allocation = self.store.allocation(self.alloc)
        return self.who.fleet.transfer_allocation(TransferRequest(
            allocation_id=self.alloc, operation_id="mv-direct", expected_version=allocation.version,
            donor_scope=LANE_A, target_scope=LANE_B, new_holder="bea", new_cleanup_owner="ines",
            authorized_by="ines", authority_token=token, **role))

    def test_the_move_is_judged_for_the_appointment_presented_never_the_broader_one_held(self):
        zero = self.who.coordinator.move_allocation(self.ines_r1, self.demand, LANE_B, operation_id="mv-1",
                                                    new_holder="bea")
        self.assertEqual((zero.committed, zero.code), (False, "role-not-allowed"))
        self.assertEqual(self.store.allocation(self.alloc).scope, LANE_A)
        self.assertEqual(self.store.allocation(self.alloc).holder, "ines")
        # The same person presenting the appointment that may provision moves it.
        moved = self.who.coordinator.move_allocation(self.ines, self.demand, LANE_B, operation_id="mv-2",
                                                     new_holder="bea")
        self.assertTrue(moved.committed, moved.detail)

    def test_a_role_the_token_does_not_stand_for_is_refused_by_the_authority_and_the_writer(self):
        for changes in ({"requester_role": "lead", "requester_level": "workspace"},    # the broader one, borrowed
                        {"requester_role": "orchestrator", "requester_level": "lane"},
                        {}):                                                           # silent, with two held
            with self.subTest(**changes):
                refused = self.transfer(self.ines_r1.token, **changes)
                self.assertEqual((refused.committed, refused.code), (False, "not-authorised"))
        self.assertEqual(self.store.allocation(self.alloc).scope, LANE_A)
        query = AuthorityQuery("transfer", "ines", self.ines_r1.token, self.demand, LANE_B, self.alloc, LANE_A)
        self.assertEqual(self.who.authority.check(query).code, "role-required")
        named = AuthorityQuery("transfer", "ines", self.ines_r1.token, self.demand, LANE_B, self.alloc, LANE_A,
                               role="lead", role_level="workspace")
        self.assertEqual(self.who.authority.check(named).code, "role-mismatch")
        # The workspace appointment, named as what it is, moves it directly through the writer.
        moved = self.transfer(self.ines.token, requester_role="lead", requester_level="workspace")
        self.assertTrue(moved.committed, moved.detail)


class CrossReleaseCustody(Fixture):
    """Releases r1 and r2 share lane A's slot. Holding it for one is not holding the other's machines."""

    def setUp(self):
        super().setUp()
        self.who = self.session()
        self.one = self.started(self.who, self.rita, "p1")
        self.alloc, self.demand = self.one.allocation.allocation_id, DemandKey("studio", "p1")

    def handovers(self):
        return [event for event in self.store.history(self.alloc) if event.event == "handover"]

    def test_a_replacement_issued_by_another_release_leaves_the_machine_where_it_was(self):
        before = (self.store.allocation(self.alloc), self.control.ledger.launch(self.demand),
                  self.who.coordinator.wake_status(self.demand).holder)
        appointed = self.who.coordinator.appoint_lane(self.rhea, LANE_A2, claimant="omar")
        self.assertIsNotNone(appointed.appointment, appointed.detail)
        claimed = self.session().coordinator.claim(appointed.appointment.appointment_id, "omar")
        self.assertTrue(claimed.redeemed, claimed.detail)
        self.assertEqual((claimed.allocations, dict(claimed.handovers)), ((), {}))
        after = (self.store.allocation(self.alloc), self.control.ledger.launch(self.demand),
                 self.who.coordinator.wake_status(self.demand).holder)
        self.assertEqual(after, before)
        self.assertEqual((after[0].holder, after[2]["actor"], self.handovers()), ("rita", "rita", []))

    def test_a_prior_holder_of_the_machines_release_keeps_it_in_fleet_after_a_foreign_claim(self):
        orla = self.who.coordinator.claim(self.one.appointment_id, "orla")
        self.assertEqual(orla.handovers, {self.alloc: "recorded"})
        appointed = self.who.coordinator.appoint_lane(self.rhea, LANE_A2, claimant="omar")
        claimed = self.session().coordinator.claim(appointed.appointment.appointment_id, "omar")
        self.assertEqual((claimed.redeemed, claimed.allocations), (True, ()))
        self.assertEqual((self.store.allocation(self.alloc).holder, len(self.handovers())), ("orla", 1))
        self.assertEqual([entry["claimant"] for entry in self.control.ledger.launch(self.demand)["claims"]],
                         ["orla"])

    def test_a_declared_and_vouched_cross_release_authority_does_hand_it_over(self):
        appointed = self.who.coordinator.appoint_lane(self.ines, LANE_A2, claimant="omar", cross_release=("r1",))
        claimed = self.session().coordinator.claim(appointed.appointment.appointment_id, "omar")
        self.assertEqual((claimed.allocations, dict(claimed.handovers)), ((self.alloc,), {self.alloc: "recorded"}))
        self.assertEqual(self.store.allocation(self.alloc).holder, "omar")

    def test_fleet_itself_refuses_a_handover_the_appointment_does_not_reach(self):
        appointed = self.who.coordinator.appoint_lane(self.rhea, LANE_A2, claimant="omar")
        omar = self.session().coordinator.claim(appointed.appointment.appointment_id, "omar").claim
        with self.assertRaises(FleetQuotaRefused) as caught:
            self.who.fleet.record_handover(self.alloc, new_holder="omar", authority_token=omar.token,
                                           appointment_id=omar.appointment_id, holder_epoch=omar.epoch)
        self.assertEqual(caught.exception.code, "not-authorised")
        self.assertEqual(self.store.allocation(self.alloc).holder, "rita")


class DirectLeadDelivery(Fixture):
    def setUp(self):
        super().setUp()
        self.control.ledger.assign(ProjectAssignment(
            workspace="studio", project_run="direct", project_slug="direct", scope=RELEASE_R1, state="runnable",
            direct_lead_allowed=True))
        self.demand = DemandKey("studio", "direct")

    def replacement(self):
        """Another Lead redeems r1's Lead slot: rita no longer holds it."""

        return self.appoint("lead", "r1", "ross", release="r1", issued_by="ines")

    def test_a_replacement_lead_retrying_a_lost_reply_reads_the_delivery_back_and_never_resends(self):
        self.transport.lose_reply = 1
        first = self.session().coordinator.start(self.rita, self.request("direct", RELEASE_R1))
        self.assertEqual((first.status, first.code), ("pending", "delivery-failed"))
        key = self.control.ledger.launch(self.demand)["delivery"]["key"]
        ross = self.replacement()
        second = self.session().coordinator.start(ross, self.request("direct", RELEASE_R1))
        self.assertEqual(second.status, "started", second.detail)
        self.assertEqual((len(self.transport.payloads), len(self.transport.keys), self.transport.lookups),
                         (1, 1, 1))
        record = self.control.ledger.launch(self.demand)
        self.assertEqual((record["delivery"]["key"], record["delivery"]["state"]), (key, "delivered"))
        self.assertEqual(self.session().coordinator.start(ross, self.request("direct", RELEASE_R1)).status, "reused")
        self.assertEqual((self.provider.purchases, len(self.transport.payloads)), (1, 1))

    def test_custody_lost_while_the_delivery_is_read_back_sends_nothing(self):
        self.transport.failures = 1
        first = self.session().coordinator.start(self.rita, self.request("direct", RELEASE_R1))
        self.assertEqual((first.status, first.code), ("pending", "delivery-failed"))
        sent, ross, real = len(self.transport.keys), [], self.transport.lookup_delivery

        def lookup_then_lose_custody(delivery_key):
            self.transport.lookup_delivery = real
            ross.append(self.replacement())
            return real(delivery_key)

        self.transport.lookup_delivery = lookup_then_lose_custody
        stale = self.session().coordinator.start(self.rita, self.request("direct", RELEASE_R1))
        self.assertEqual((stale.status, stale.code), ("refused", "stale-holder"))
        self.assertEqual((len(self.transport.keys), len(self.transport.payloads)), (sent, 0))
        resumed = self.session().coordinator.start(ross[0], self.request("direct", RELEASE_R1))
        self.assertEqual((resumed.status, len(self.transport.payloads), self.provider.purchases), ("started", 1, 1))


class ExpiryAndGenerationTwo(Fixture):
    def test_a_booting_machine_whose_lease_ended_is_never_delivered_to(self):
        self.provider.initial_state = "pending"             # the host is still booting when it is handed back
        self.assign("p1")
        who = self.session()
        real = who.coordinator._ensure_lane

        def ensure_then_time_passes(*arguments):
            lane = real(*arguments)
            self.clock.advance(2 * HOUR + 1)
            return lane

        who.coordinator._ensure_lane = ensure_then_time_passes
        result = who.coordinator.start(self.rita, self.request("p1"))
        self.assertEqual((result.status, result.code, result.allocation.state), ("refused", "lease-expired", "booting"))
        self.assertEqual((len(self.transport.keys), len(self.transport.payloads)), (0, 0))
        lapsed = who.coordinator._lapsed(replace(result.allocation, lease_expires_at=None), START + 8 * HOUR)
        self.assertEqual(lapsed[0], "lifetime-over")

    def test_a_machine_released_before_the_launch_closed_is_replaced_by_a_fresh_delivery(self):
        who = self.session()
        first = self.started(who, self.rita, "p1")
        old = first.allocation
        closed = who.recovery.close_assignment(CloseRequest(
            allocation_id=old.allocation_id, identity=old.identity, project="p1", actor="rita",
            authority_token=self.rita.token))
        self.assertEqual(closed.status, "closed", closed.detail)       # recovery released it; the launch record is open
        stale = self.control.ledger.launch("studio/p1/primary")
        self.assertEqual((stale["closed"], stale["delivery"]["state"], stale["allocation_id"]),
                         (None, "delivered", old.allocation_id))

        again = self.session().coordinator.start(
            self.rita, self.request("p1", operation_id="op-again", attempt_id="a2", generation=2))
        self.assertEqual((again.status, again.code), ("started", None), again.detail)
        self.assertNotEqual(again.allocation.allocation_id, old.allocation_id)
        record = self.control.ledger.launch("studio/p1/primary")
        self.assertEqual((record["allocation_id"], record["delivery"]["state"]),
                         (again.allocation.allocation_id, "delivered"))
        self.assertNotEqual(record["delivery"]["key"], stale["delivery"]["key"])
        self.assertEqual((len(self.transport.payloads), len(set(self.transport.keys))), (2, 2))
        self.assertEqual(self.transport.payloads[1].host_id, again.allocation.provider_host_id)
        archived = self.control.ledger.read()["archive"]
        self.assertEqual([entry["allocation_id"] for entry in archived], [old.allocation_id])
        self.assertEqual(self.session().coordinator.start(
            self.rita, self.request("p1", operation_id="op-again", attempt_id="a2", generation=2)).status, "reused")
        self.assertEqual(len(self.transport.payloads), 2)


if __name__ == "__main__":
    unittest.main()
