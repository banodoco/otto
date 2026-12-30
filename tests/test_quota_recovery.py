"""MQ-5 focused proof: protect work through release and recovery.

One counting provider, one controlled clock, two controllers over one store and a
task adapter that behaves like the EC2 one: its ``stop_task`` stops the whole host,
and a finished job reads ``stopped`` while the host keeps running. No test can reach
a real provider. Every number is a fixture and none is an approved limit.
"""

import hashlib
import sqlite3
from contextlib import closing
import sys
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from otto.core.machine_quotas import ControlledClock, CostBounds, DemandKey, MachineAsk, ScopePath
from otto.hosts.fleet_quota_writer import (
    AuthorityQuery,
    FaultInjectingCountingProvider,
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    InjectedCrash,
    ProtectedFleetConfig,
    WriterIdentity,
)
from otto.hosts.quota_recovery import (
    CleanupWatcher,
    CloseRequest,
    Disposition,
    HostMutationGuard,
    HostMutationRefused,
    HostOwnershipClass,
    Mutation,
    QuotaRecoveryCoordinator,
    RecoveryBook,
    verify_machine_disposition,
)
from otto.hosts.worker_checkpoint import Assignment, CheckpointStore
from otto.hosts.worker_drain import Code, DrainCoordinator, DrainStore, Identity, Outcome, Reason
from otto.hosts.worker_limits import LimitRequest
from otto.hosts.worker_recovery import LATE_RESULT, RecoveryLedger, RecoveryRefused
from otto.hosts.worker_retirement import RetirementStore

from driver import OperationRecord, State  # noqa: E402  (worker_drain put deploy/aws on the path)
from driver.errors import DriverError  # noqa: E402

HOUR = 3600
START = 1_800_000_000.0
COST = CostBounds(host_class="medium", hourly_rate_usd=0.05, storage_gib_month_usd=0.08,
                  max_machine_hours=400, max_storage_gib=4000, max_lease_seconds=2 * HOUR,
                  max_total_lifetime_seconds=8 * HOUR)
ASK = MachineAsk(host_class="medium", lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR, storage_gib=50)
LANE_A = ScopePath("acme", "studio", "r1", "A")
WRITER = WriterIdentity("fleet-quota-writer", 1)
PROTECTED = (HostOwnershipClass.SHARED, HostOwnershipClass.LOCAL, HostOwnershipClass.PRE_EXISTING,
             HostOwnershipClass.INDEPENDENT)


def draft(*, workspace=8, release=8, a=8, cost=None, **changes):
    settings = dict(
        policy_version=1, expires_at=START + 1000 * HOUR,
        ceilings={"portfolio:acme": 40, "workspace:studio": workspace, "release:studio/r1": release,
                  "lane:studio/A": a},
        cost_bounds=replace(COST, **(cost or {})), allowed_host_classes=("medium",))
    return ProtectedFleetConfig(**{**settings, **changes})


def verified(config, **options):
    digest = hashlib.sha256(config.to_bytes()).hexdigest()
    return ProtectedFleetConfig.verify(config.to_bytes(), digest, **{"now": START, **options})


def work(attempt="a1", holder="orch-a", generation=1, task="MQ-5/p1"):
    return Assignment(attempt_id=attempt, run="run-1", task=task, workspace="studio", repo="banodoco/otto",
                      issue=1239, generation=generation, holder=holder)


class Provider(FaultInjectingCountingProvider):
    """The counting provider, plus a disk to grow and a release that may not land yet."""

    def __init__(self):
        super().__init__()
        self.grow_calls = 0
        self.release_lands = True

    def release_host(self, host_id):
        if self.release_lands:
            super().release_host(host_id)
        else:
            with self._mutex:
                self.release_calls += 1

    def grow_disk(self, host_id, gib):
        self.grow_calls += 1


class FixtureAuthority:
    """Accepts one token, and knows which actor holds each lane's appointment."""

    def __init__(self):
        self.queries = []
        self.lane_holders = {"lane:studio/A": "orch-a"}

    def authorizes(self, query):
        self.queries.append(query)
        return query.authority_token == "good"

    def donor_custody_ended(self, allocation_id, donor_scope):
        return False


class Work:
    """Who claimed which machine's work."""

    def __init__(self):
        self.claims = {}

    def claimed_work(self, allocation_id):
        return self.claims.get(allocation_id)


class Ec2StyleDriver:
    """An AW-3 ``StopDriver`` over the EC2 fleet: ``stop`` stops the host; a job may end alone."""

    def __init__(self, provider):
        self.provider = provider
        self.records, self.stop_calls = {}, []
        self.stop_mode = "ok"       # ok, or lost: the request is sent and the reply never comes
        self.drain_error = None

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
        if self.drain_error is not None:
            raise self.drain_error
        self.records[operation_id].checkpoint_ref = checkpoint_ref
        return self.inspect(operation_id)

    def stop(self, operation_id, *, reason, expected_resource_id=""):
        self.stop_calls.append(operation_id)
        if self.stop_mode == "lost":
            raise DriverError("reply lost")
        self.land(operation_id)
        return self.inspect(operation_id)

    def land(self, operation_id):
        """The stop reaches the fleet: the whole host stops, and the job with it."""

        record = self.records[operation_id]
        self.provider.stop_host(self.host_of(operation_id, record.resource_id))
        record.state, record.stopped_at = State.STOPPED, "2026-12-30T00:00:00Z"

    def finish_job(self, operation_id):
        """The command exits 0. The host is untouched."""

        record = self.records[operation_id]
        record.state, record.stopped_at = State.STOPPED, "2026-12-30T00:00:00Z"


class Fixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root, self.stores = Path(temporary.name), 0
        self.clock = ControlledClock(START)
        self.provider = Provider()
        self.authority, self.work, self.driver = FixtureAuthority(), Work(), Ec2StyleDriver(self.provider)
        self.checkpoints = CheckpointStore(self.root / "checkpoints")
        self.drains = DrainCoordinator(DrainStore(self.root / "drain.json"), clock=self.clock)
        self.retirements = RetirementStore(self.root / "retirement")
        self.recoveries = RecoveryLedger(self.root / "recoveries")
        self.book = RecoveryBook(self.root / "book.db")
        self.guard = HostMutationGuard(self.provider, self.book, clock=self.clock)
        self.open()

    def open(self, config=None):
        """A new store, a writer and a coordinator over the shared provider, guard and book."""

        self.stores += 1
        self.draft = config or draft()
        self.config = verified(self.draft)
        self.store = FleetQuotaStore.provision(self.root / f"fleet-{self.stores}.db", self.config, WRITER, START)
        self.writer = self.controller()
        self.coord = self.coordinator(self.writer)

    def controller(self, config=None):
        return FleetQuotaWriter(config=config or self.config, store=FleetQuotaStore(self.store.path),
                                provider=self.guard, authority=self.authority, writer=WRITER, clock=self.clock,
                                checkpoint=self.provider.checkpoint)

    def coordinator(self, writer):
        return QuotaRecoveryCoordinator(
            writer=writer, store=FleetQuotaStore(self.store.path), guard=self.guard, authority=self.authority,
            checkpoints=self.checkpoints, drains=self.drains, retirements=self.retirements,
            recoveries=self.recoveries, work=self.work, clock=self.clock, task_driver=self.driver,
            host_of=self.driver.host_of)

    @staticmethod
    def request(run, scope=LANE_A, *, operation=None, attempt="a1", generation=1, ask=ASK, **changes):
        settings = dict(demand=DemandKey("studio", run), scope=scope,
                        identity=LimitRequest(operation or f"op-{run}", attempt, generation), ask=ask,
                        requester="lead", holder="orch-a", cleanup_owner="lead", authority_token="good")
        return FleetRequest(**{**settings, **changes})

    def launched(self, run, scope=LANE_A, **changes):
        decision = self.writer.reserve_and_launch(self.request(run, scope, **changes))
        self.assertEqual((decision.outcome, decision.code), ("granted", None), decision)
        return decision.allocation

    def checkpoint(self, assignment):
        refs = [self.checkpoints.upload(assignment, 0, b"unpushed patch"),
                self.checkpoints.upload(assignment, 1, b"evidence", kind="evidence")]
        return self.checkpoints.commit(assignment, refs, base_revision="abc123", next_step="finish MQ-5",
                                       uploaded_at="2026-12-30T00:00:00Z")

    def claim(self, allocation, assignment, *, checkpointed=True, bind=True):
        """A holder claims the machine's work; its job runs on the host."""

        self.work.claims[allocation.allocation_id] = assignment
        if checkpointed:
            self.checkpoint(assignment)
        if bind:
            self.driver.bind(allocation)
        self.coord.attach_project(allocation.allocation_id, assignment.task, assignment.holder)

    def close(self, allocation, project="MQ-5/p1", **changes):
        settings = dict(allocation_id=allocation.allocation_id, identity=allocation.identity, project=project,
                        actor="lead", authority_token="good", assignment=self.work.claims.get(allocation.allocation_id))
        return self.coord.close_assignment(CloseRequest(**{**settings, **changes}))

    def current(self, allocation):
        return self.store.allocation(allocation.allocation_id)

    def events(self, allocation):
        return [event.event for event in self.store.history(allocation.allocation_id)]

    def held(self, key="lane:studio/A"):
        return sum(1 for allocation in self.store.allocations() if key in allocation.charged_keys)

    def assertEffects(self, *, stops, releases, purchases=None):
        self.assertEqual((self.provider.stop_calls, self.provider.release_calls), (stops, releases))
        if purchases is not None:
            self.assertEqual((self.provider.purchases, self.provider.charges), (purchases, purchases))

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


class CrashAfterBootBeforeClaim(Fixture):
    def crash_after_boot(self, run="p1"):
        """The machine is bought, then the controller dies before it can record or claim it."""

        return self.writer.reserve_and_launch(self.request(run))

    def test_a_lost_reply_is_settled_by_readback_without_a_second_purchase_or_a_leaked_slot(self):
        self.open(draft(a=1))
        self.provider.inject("fail_after_launch_before_persist")
        crashed = self.crash_after_boot()
        self.assertEqual(crashed.allocation.state, "uncertain")
        self.assertEqual((self.provider.purchases, self.provider.provision_calls), (1, 1))
        # The slot is held while the machine is unaccounted for: a replacement cannot buy a second one.
        waiting = self.writer.reserve_and_launch(self.request("p2"))
        self.assertEqual((waiting.outcome, waiting.code), ("waiting", "ceiling-reached"))
        self.assertEqual(self.provider.purchases, 1)

        # A fresh controller and coordinator find it by its saved token and release it: no one ever claimed it.
        restarted = self.coordinator(self.controller())
        settled = restarted.settle_unclaimed(crashed.allocation.allocation_id, actor="lead",
                                             authority_token="good")
        self.assertEqual((settled.status, settled.freed, settled.host_action), ("closed", True, "terminate"))
        self.assertEqual((self.provider.provision_calls, self.provider.purchases), (1, 1))
        self.assertEffects(stops=0, releases=1)
        self.assertEqual(self.current(crashed.allocation).state, "released")
        self.assertEqual(self.held(), 0)

        # Only after the verified release may an authorised replacement buy the one machine.
        replacement = self.writer.reserve_and_launch(self.request("p2"))
        self.assertEqual(replacement.outcome, "granted")
        self.assertEffects(stops=0, releases=1, purchases=2)

    def test_a_crash_in_the_confirm_write_recovers_the_same_machine(self):
        self.provider.inject("fail_during_confirm_write")
        with self.assertRaises(InjectedCrash):
            self.crash_after_boot()
        [allocation] = self.store.allocations()
        self.assertEqual((allocation.state, allocation.provider_host_id), ("uncertain", None))
        self.assertEqual(self.provider.purchases, 1)

        settled = self.coordinator(self.controller()).settle_unclaimed(
            allocation.allocation_id, actor="lead", authority_token="good")
        self.assertEqual((settled.status, settled.freed), ("closed", True))
        self.assertEqual((self.provider.provision_calls, self.provider.purchases), (1, 1))
        self.assertEqual(self.events(allocation).count("release"), 1)

    def test_a_replayed_settlement_releases_nothing_twice(self):
        self.provider.inject("fail_after_launch_before_persist")
        allocation = self.crash_after_boot().allocation
        first = self.coord.settle_unclaimed(allocation.allocation_id, actor="lead", authority_token="good")
        again = self.coord.settle_unclaimed(allocation.allocation_id, actor="lead", authority_token="good")
        self.assertEqual((first.freed, again.status, again.freed), (True, "already-closed", False))
        self.assertEffects(stops=0, releases=1, purchases=1)

    def test_a_machine_whose_work_was_claimed_is_never_released(self):
        allocation = self.launched("p1")
        self.work.claims[allocation.allocation_id] = work()
        result = self.coord.settle_unclaimed(allocation.allocation_id, actor="lead", authority_token="good")
        self.assertEqual((result.status, result.freed), ("claimed", False))
        self.assertEffects(stops=0, releases=0)
        self.assertEqual(self.current(allocation).state, "active")

    def test_a_reservation_that_never_launched_is_withdrawn_not_released(self):
        self.provider.inject("fail_after_reserve_before_launch")
        with self.assertRaises(InjectedCrash):
            self.writer.reserve_and_launch(self.request("p1"))
        [allocation] = self.store.allocations()
        result = self.coord.settle_unclaimed(allocation.allocation_id, actor="lead", authority_token="good")
        self.assertEqual((result.status, self.current(allocation).state), ("cancelled", "cancelled_before_launch"))
        self.assertEqual(self.provider.provision_calls, 0)
        self.assertEffects(stops=0, releases=0, purchases=0)


class InterruptedDrain(Fixture):
    def setUp(self):
        super().setUp()
        self.allocation = self.launched("p1")
        self.claim(self.allocation, work())
        self.key = Identity("op-p1", "a1", 1).key()

    def test_an_interrupted_drain_keeps_the_slot_and_checkpoint_and_resumes_by_readback(self):
        # 1. The driver refuses the checkpoint record: nothing is stopped and the work stays checkpointed off-host.
        self.driver.drain_error = DriverError("store unavailable")
        first = self.close(self.allocation)
        self.assertEqual((first.status, first.code, first.freed), ("drain-held", "job-exit-unconfirmed", False))
        self.assertEqual(first.drain.escalates.startswith("provider still reports"), True)
        self.assertEffects(stops=0, releases=0)
        self.assertEqual(self.current(self.allocation).state, "active")
        self.assertTrue(self.checkpoints.restore("a1").found)
        self.assertIsNotNone(self.drains.store.intent(self.key))     # the intent is durable
        self.assertIn("lead:", first.escalation)

        # 2. A child of the attempt is still running: an ordinary drain waits for it.
        self.driver.drain_error = None
        second = self.close(self.allocation, children=("child-1",))
        self.assertEqual((second.status, second.freed), ("drain-held", False))
        self.assertEffects(stops=0, releases=0)

        # 3. The stop request is sent and its reply is lost.
        self.driver.stop_mode = "lost"
        third = self.close(self.allocation)
        self.assertEqual((third.status, third.freed), ("drain-held", False))
        self.assertEqual(len(self.driver.stop_calls), 1)
        self.assertEffects(stops=0, releases=0)
        self.assertEqual(self.held(), 1)

        # 4. The request lands. The retry reads the provider back: no second stop, one release.
        self.driver.land("op-p1")
        done = self.close(self.allocation)
        self.assertEqual((done.status, done.freed), ("closed", True))
        self.assertEqual(len(self.driver.stop_calls), 1)
        self.assertEffects(stops=1, releases=1)
        self.assertEqual(self.current(self.allocation).state, "released")
        self.assertTrue(self.book.job_exited("op-p1", 1))
        self.assertEqual(self.held(), 0)

    def test_work_without_a_stored_checkpoint_is_never_stopped(self):
        other = self.launched("p2")
        self.claim(other, work("w-p2", task="MQ-5/p2"), checkpointed=False)
        result = self.close(other, "MQ-5/p2")
        self.assertEqual((result.status, result.code, result.freed), ("drain-held", "no-verified-checkpoint", False))
        self.assertEqual(self.drains.store.intent(Identity("op-p2", "a1", 1).key()), None)
        self.assertEffects(stops=0, releases=0)
        self.assertEqual(self.current(other).state, "active")

    def test_pending_effects_hold_an_ordinary_drain(self):
        result = self.close(self.allocation, pending_effects=("delivery-1",))
        self.assertEqual((result.status, result.freed), ("drain-held", False))
        self.assertEffects(stops=0, releases=0)


class StaleCloseReplay(Fixture):
    def test_a_replayed_close_frees_nothing_and_never_reaches_the_successor(self):
        first = self.launched("p1")
        self.claim(first, work())
        close = lambda: self.close(first)      # noqa: E731  one request, replayed
        done = close()
        self.assertEqual((done.status, done.freed), ("closed", True))
        self.assertEffects(stops=1, releases=1)

        replay = close()
        self.assertEqual((replay.status, replay.freed), ("already-closed", False))
        self.assertEffects(stops=1, releases=1)

        # The project reopens: a new attempt on the same demand is live.
        reopened = self.coord.reopen(self.request("p1", operation="op-p1b", attempt="a2", generation=2))
        self.assertEqual(reopened.status, "reopened")
        successor = reopened.decision.allocation
        self.assertNotEqual(successor.allocation_id, first.allocation_id)
        before = self.current(successor)

        late = close()
        self.assertEqual((late.status, late.freed), ("already-closed", False))
        wrong = self.close(successor, identity=first.identity)     # the old identity aimed at the live allocation
        self.assertEqual((wrong.status, wrong.code, wrong.freed), ("stale", "stale-identity", False))
        after = self.current(successor)
        self.assertEqual((after.version, after.state), (before.version, before.state))
        self.assertEffects(stops=1, releases=1, purchases=2)
        self.assertEqual(self.events(successor), ["reserve", "launch_attempt", "launch_confirmed"])
        self.assertEqual(self.held(), 1)

    def test_a_close_for_an_unknown_allocation_changes_nothing(self):
        result = self.coord.close_assignment(CloseRequest(
            "alloc-nope", LimitRequest("op-x", "a1", 1), "p", "lead", "good"))
        self.assertEqual((result.status, result.code, result.freed), ("unknown", "unknown-reservation", False))


class ReopenAndAntiRevival(Fixture):
    def test_a_stale_retry_cannot_revive_a_terminated_predecessor(self):
        original = self.request("p1")
        first = self.launched("p1")
        self.claim(first, work())
        previous = work()
        successor_assignment = work("a2", holder="orch-a2", generation=2)

        # While the predecessor holds its machine, a replacement is held: nothing has exited.
        not_yet = self.coord.reopen(self.request("p1", operation="op-p1b", attempt="a2", generation=2))
        self.assertEqual((not_yet.status, not_yet.code), ("refused", "predecessor-not-released"))
        self.assertEffects(stops=0, releases=0, purchases=1)

        self.assertTrue(self.close(first).freed)

        # The predecessor's own request, replayed by a stale retry, is refused twice over.
        revived = self.coord.reopen(original)
        self.assertEqual((revived.status, revived.code), ("refused", "revival-refused"))
        direct = self.writer.reserve_and_launch(original)
        self.assertEqual((direct.outcome, direct.code), ("refused", "attempt-finished"))
        stale = self.coord.reopen(self.request("p1", operation="op-p1", attempt="a9", generation=1))
        self.assertEqual((stale.status, stale.code), ("refused", "stale-generation"))
        self.assertEffects(stops=1, releases=1, purchases=1)

        # A fresh operation, attempt and generation reopens the project on a new allocation.
        reopened = self.coord.reopen(self.request("p1", operation="op-p1b", attempt="a2", generation=2))
        self.assertEqual(reopened.status, "reopened")
        self.assertNotEqual(reopened.decision.allocation.allocation_id, first.allocation_id)
        self.assertEffects(stops=1, releases=1, purchases=2)
        self.assertEqual(self.current(first).state, "released")

        # The unfinished work moves to the successor once, from the checkpoint.
        recovered = self.coord.recover_work(
            previous=previous, successor=successor_assignment, predecessor_allocation_id=first.allocation_id,
            reopened=reopened, observed_at=START)
        self.assertEqual((recovered.decision.outcome, recovered.decision.reason),
                         ("replace", "confirmed transfer and fresh admission"))
        self.assertEqual(recovered.decision.restored["next_step"], "finish MQ-5")
        again = self.coord.recover_work(
            previous=previous, successor=successor_assignment, predecessor_allocation_id=first.allocation_id,
            reopened=reopened, observed_at=START)
        self.assertEqual(again.entry, recovered.entry)
        event = recovered.entry["event_id"]
        with self.assertRaises(RecoveryRefused) as late:
            self.coord.record_result(event, attempt="a1", result_id="from-the-predecessor")
        self.assertEqual(late.exception.code, LATE_RESULT)
        self.assertEqual(self.coord.record_result(event, attempt="a2", result_id="result-1")["results"], ["result-1"])

    def test_recovery_holds_until_the_predecessors_machine_is_verifiably_released(self):
        first = self.launched("p1")
        self.claim(first, work())
        stopped = self.close(first, disposition=Disposition.STOP)
        self.assertEqual(stopped.status, "stopped")
        reopened = self.coord.reopen(self.request("p1", operation="op-p1b", attempt="a2", generation=2))
        self.assertEqual(reopened.code, "predecessor-not-released")
        recovered = self.coord.recover_work(
            previous=work(), successor=work("a2", holder="orch-a2", generation=2),
            predecessor_allocation_id=first.allocation_id, reopened=reopened, observed_at=START)
        self.assertEqual(recovered.decision.outcome, "hold")
        self.assertIsNone(recovered.entry)


class SurvivingRoleSiblingsAndSharedHosts(Fixture):
    def test_closing_one_project_keeps_the_sibling_and_the_lane_role(self):
        one, two = self.launched("p1"), self.launched("p2")
        self.claim(one, work("w1", task="MQ-5/p1"))
        self.claim(two, work("w2", task="MQ-5/p2"))
        sibling_before = self.current(two)
        self.authority.queries.clear()

        result = self.close(one, "MQ-5/p1")
        self.assertEqual((result.status, result.freed), ("closed", True))
        self.assertEqual(result.survivors, (two.allocation_id,))
        sibling = self.current(two)
        self.assertEqual((sibling.state, sibling.version, sibling.holder, sibling.cleanup_owner),
                         (sibling_before.state, sibling_before.version, "orch-a", "lead"))
        self.assertEqual(self.provider.describe_by_token(two.provider_token).state, "running")
        self.assertEffects(stops=1, releases=1)
        self.assertEqual(self.held(), 1)
        # Nothing asked the appointment authority about the sibling, and the lane's holder still acts.
        self.assertTrue(all(query.allocation_id in (None, one.allocation_id) for query in self.authority.queries))
        self.assertEqual(self.authority.lane_holders["lane:studio/A"], "orch-a")
        self.assertTrue(self.authority.authorizes(AuthorityQuery(
            "reserve", "orch-a", "good", DemandKey("studio", "p3"), LANE_A)))

    def test_two_projects_on_one_host_end_one_assignment_and_leave_the_host_running(self):
        shared = self.launched("p1")
        self.claim(shared, work("w-x", task="MQ-5/x"))
        self.claim(shared, work("w-y", task="MQ-5/y"), checkpointed=False, bind=False)
        result = self.close(shared, "MQ-5/x")
        self.assertEqual((result.status, result.code, result.freed), ("assignment-closed", "siblings-remain", False))
        self.assertEffects(stops=0, releases=0)
        self.assertEqual(self.coord.assignments(shared.allocation_id), {"MQ-5/x": "closed", "MQ-5/y": "active"})
        self.assertEqual(self.current(shared).state, "active")
        self.assertEqual(self.driver.stop_calls, [])
        # Even a direct host-wide stop is refused while the sibling runs.
        with self.assertRaises(HostMutationRefused) as refused:
            self.guard.stop_host(shared.provider_host_id)
        self.assertEqual(refused.exception.code, "assignments-active")
        self.assertEffects(stops=0, releases=0)

    def test_no_stop_or_terminate_ever_reaches_a_protected_host(self):
        for ownership in PROTECTED:
            with self.subTest(ownership=ownership):
                run = f"h-{ownership.value}"
                allocation = self.launched(run)
                host_id = allocation.provider_host_id
                self.coord.classify(host_id, ownership, allocation_id=allocation.allocation_id)
                self.claim(allocation, work(f"w-{run}", task=f"MQ-5/{run}"))
                stops, releases = self.provider.stop_calls, self.provider.release_calls
                code = f"{ownership.value}-host-protected"

                closed = self.close(allocation, f"MQ-5/{run}")
                self.assertEqual((closed.status, closed.code, closed.freed, closed.host_action),
                                 ("assignment-closed", code, False, "protected"))
                for call in (lambda: self.guard.stop_host(host_id), lambda: self.guard.release_host(host_id),
                             lambda: self.guard.grow_disk(host_id, 100)):
                    with self.assertRaises(HostMutationRefused) as refused:
                        call()
                    self.assertEqual(refused.exception.code, code)
                with self.assertRaises(HostMutationRefused):
                    self.guard.authorize_disposal(host_id, authorized_by="lead", evidence_kind="checkpoint",
                                                  evidence_ref="a1#1")

                # The AW-3 adapter's stop_task stops the whole host, so it is refused before it is sent.
                intent = self.drains.request(identity=Identity(allocation.identity.operation_id, "a1", 1),
                                             reason=Reason.IDLE_BEYOND_GRACE, requested_by="lead",
                                             checkpoint_ref="ckpt-1")
                receipt = self.drains.run(intent, self.guard.guard_driver(self.driver, self.driver.host_of))
                self.assertEqual((receipt.outcome, receipt.code), (Outcome.REFUSED, Code.NOT_OWNER))
                self.assertEqual(self.driver.stop_calls, [])
                self.assertEqual((self.provider.stop_calls, self.provider.release_calls, self.provider.grow_calls),
                                 (stops, releases, 0))
                self.assertEqual(self.provider.describe_by_token(allocation.provider_token).state, "running")
                self.assertEqual(self.current(allocation).state, "active")
        refusals = [entry for entry in self.guard.audit() if entry.outcome == "refused"]
        self.assertTrue(refusals)
        self.assertTrue(all(entry.outcome != "sent" for entry in self.guard.audit()))
        self.assertEffects(stops=0, releases=0)

    def test_a_machine_no_one_registered_is_presumed_pre_existing(self):
        allocation = self.launched("p1")
        self.claim(allocation, work())
        for call in (lambda: self.guard.stop_host(allocation.provider_host_id),
                     lambda: self.guard.release_host(allocation.provider_host_id)):
            with self.assertRaises(HostMutationRefused) as refused:
                call()
            self.assertEqual(refused.exception.code, "pre-existing-host-protected")
        intent = self.drains.request(identity=Identity("op-p1", "a1", 1), reason=Reason.IDLE_BEYOND_GRACE,
                                     requested_by="lead", checkpoint_ref="ckpt-1")
        receipt = self.drains.run(intent, self.guard.guard_driver(self.driver, self.driver.host_of))
        self.assertEqual((receipt.outcome, receipt.code), (Outcome.REFUSED, Code.NOT_OWNER))
        self.assertEffects(stops=0, releases=0)
        self.assertEqual(self.driver.stop_calls, [])

    def test_a_disposable_host_needs_authority_and_verified_evidence_first(self):
        allocation = self.launched("p1")
        self.coord.adopt(allocation)
        host_id = allocation.provider_host_id
        for call in (lambda: self.guard.release_host(host_id), lambda: self.guard.stop_host(host_id)):
            with self.assertRaises(HostMutationRefused) as refused:
                call()
            self.assertEqual(refused.exception.code, "disposal-unauthorised")
        self.assertEffects(stops=0, releases=0)
        self.guard.grow_disk(host_id, 100)       # growth is not destructive
        self.assertEqual(self.provider.grow_calls, 1)

    def test_a_protected_host_cannot_be_reclassified_as_disposable(self):
        allocation = self.launched("p1")
        self.coord.classify(allocation.provider_host_id, HostOwnershipClass.SHARED)
        with self.assertRaises(HostMutationRefused) as refused:
            self.coord.classify(allocation.provider_host_id, HostOwnershipClass.EXCLUSIVE_DISPOSABLE)
        self.assertEqual(refused.exception.code, "ownership-conflict")
        self.assertIs(self.coord.adopt(allocation).ownership, HostOwnershipClass.SHARED)


class OneReleaseRetainedDiskAndHistory(Fixture):
    def test_one_release_keeps_the_disk_charge_and_the_history_until_storage_is_verified_clean(self):
        self.open(draft(a=1, cost={"max_storage_gib": 60}))
        self.provider.surviving_storage_gib = 30
        allocation = self.launched("p1")
        self.claim(allocation, work())

        closed = self.close(allocation)
        self.assertEqual((closed.status, closed.freed), ("closed", True))
        replay = self.close(allocation)
        self.assertEqual((replay.status, replay.freed), ("already-closed", False))
        confirm = self.coord.confirm_verified_release(allocation.allocation_id)
        self.assertEqual(confirm.freed, False)
        self.assertEffects(stops=1, releases=1)

        released = self.current(allocation)
        self.assertEqual((released.state, released.disposition, released.retained_storage_gib), ("released", "terminated", 30))
        self.assertIsNotNone(released.hardware_gone_at)
        self.assertEqual(self.held(), 0)
        self.assertEqual(self.events(allocation).count("release"), 1)

        # The slot is free but the 30 GiB still bills: a 50 GiB replacement does not fit the 60 GiB bound.
        blocked = self.writer.reserve_and_launch(self.request("p2"))
        self.assertEqual((blocked.outcome, blocked.code), ("waiting", "storage-exhausted"))
        self.assertEqual(self.provider.purchases, 1)

        # The history cannot be edited or deleted, before or after termination.
        history = self.events(allocation)
        with closing(sqlite3.connect(self.store.path)) as db:
            for statement in ("UPDATE provider_history SET event = 'x'", "DELETE FROM provider_history",
                              "DELETE FROM reservations"):
                with self.assertRaises(sqlite3.DatabaseError):
                    db.execute(statement)
        self.assertEqual(self.events(allocation), history)

        # The watcher cannot clear it by itself: an operator removes the disk and the next reading follows it down.
        watcher = self.watcher()
        self.assertEqual([e.code for e in watcher.sweep().escalations], ["retained-storage"])
        self.provider.set_host(allocation.provider_host_id, storage_gib=0)
        report = watcher.sweep()
        self.assertEqual((report.complete, report.actions), (True, ((allocation.allocation_id, "storage-reconciled"),)))
        self.assertEqual(self.current(allocation).retained_storage_gib, 0)
        self.assertEqual(self.events(allocation)[:len(history)], history)
        self.assertEqual(self.events(allocation)[-1], "storage_reconciled")
        again = self.writer.reserve_and_launch(self.request("p2"))
        self.assertEqual(again.outcome, "granted")

    def watcher(self, coordinator=None):
        return CleanupWatcher(coordinator=coordinator or self.coord, store=self.coord._store, guard=self.guard,
                              work=self.work, clock=self.clock, actor="lead", authority_token="good")


class StopAloneFreesNothing(Fixture):
    def test_a_stop_holds_the_slot_and_only_a_verified_release_admits_exactly_one_replacement(self):
        self.open(draft(a=1))
        allocation = self.launched("p1")
        self.claim(allocation, work())
        self.assertEqual(self.writer.reserve_and_launch(self.request("p2")).outcome, "waiting")

        stopped = self.close(allocation, disposition=Disposition.STOP)
        self.assertEqual((stopped.status, stopped.freed, stopped.host_action), ("stopped", False, "stop"))
        self.assertEqual(self.current(allocation).state, "stopped_assigned")
        self.assertEqual(stopped.verdict.code, "machine-stopped-held")
        self.assertFalse(stopped.verdict.slot_free)
        self.assertEffects(stops=1, releases=0)
        self.assertEqual(self.held(), 1)
        waiting = self.writer.reserve_and_launch(self.request("p2"))
        self.assertEqual((waiting.outcome, waiting.code), ("waiting", "ceiling-reached"))
        self.assertEqual(self.provider.purchases, 1)
        # Asking for a release the provider has not made frees nothing either.
        unverified = self.coord.confirm_verified_release(allocation.allocation_id)
        self.assertEqual((unverified.freed, unverified.code), (False, "disposition-unverified"))
        self.assertEqual(self.held(), 1)

        released = self.close(allocation)
        self.assertEqual((released.status, released.freed), ("closed", True))
        self.assertEffects(stops=1, releases=1)
        self.assertEqual(self.held(), 0)

        # Two replacements race for the one freed slot: one wins, the other is deferred at the cap.
        results = self.race(lambda: self.controller().reserve_and_launch(self.request("p2")),
                            lambda: self.controller().reserve_and_launch(self.request("p3")))
        self.assertEqual(sorted(result.outcome for result in results), ["granted", "waiting"], results)
        self.assertEqual(next(r for r in results if r.outcome == "waiting").code, "ceiling-reached")
        self.assertEffects(stops=1, releases=1, purchases=2)
        self.assertEqual(self.held(), 1)


class JobCompletionVersusMachineDisposition(Fixture):
    def test_a_stopped_job_on_a_running_host_frees_nothing(self):
        self.open(draft(a=1))
        allocation = self.launched("p1")
        self.claim(allocation, work())
        self.driver.finish_job("op-p1")
        job_state = self.driver.inspect("op-p1")["state"]
        self.assertEqual(job_state, State.STOPPED)

        verdict = self.coord.verdict(allocation.allocation_id, job_state=job_state)
        self.assertTrue(verdict.job_completed)
        self.assertEqual((verdict.machine_state, verdict.machine_released, verdict.slot_free),
                         ("running", False, False))
        self.assertEqual(verdict.code, "job-done-machine-held")
        self.assertEqual(self.current(allocation).state, "active")
        self.assertEqual(self.writer.reserve_and_launch(self.request("p2")).outcome, "waiting")
        self.assertEffects(stops=0, releases=0)
        # Confirming "the job ended" is not a release: the provider still shows a running host.
        self.assertFalse(self.coord.confirm_verified_release(allocation.allocation_id).freed)

        # The close sees the exit without stopping the task, then disposes of the machine; the release has not landed.
        self.provider.release_lands = False
        pending = self.close(allocation)
        self.assertEqual((pending.status, pending.freed, pending.host_action), ("release-pending", False, "terminate"))
        self.assertTrue(self.book.job_exited("op-p1", 1))
        self.assertEqual(self.driver.stop_calls, [])
        self.assertEqual(self.current(allocation).state, "draining")
        self.assertEqual(self.held(), 1)
        # A retry reads the provider back; it does not send a second termination.
        retry = self.close(allocation)
        self.assertEqual((retry.status, retry.freed), ("release-pending", False))
        self.assertEffects(stops=0, releases=1)

        self.provider.set_host(allocation.provider_host_id, state="terminated")
        done = self.close(allocation)
        self.assertEqual((done.status, done.freed), ("closed", True))
        self.assertEffects(stops=0, releases=1)
        self.assertEqual(self.writer.reserve_and_launch(self.request("p2")).outcome, "granted")

    def test_the_verdict_reports_each_half_on_its_own_evidence(self):
        allocation = self.launched("p1")
        read = lambda **kw: verify_machine_disposition(self.provider, self.coord._store,   # noqa: E731
                                                       allocation.allocation_id, **kw)
        self.assertEqual(read().code, "machine-held")
        self.assertEqual(read(job_state="stopped").code, "job-done-machine-held")
        self.provider.set_host(allocation.provider_host_id, state="terminated")
        gone = read(job_state="stopped")
        self.assertEqual((gone.machine_released, gone.slot_free, gone.code), (True, False, "release-unrecorded"))
        self.assertTrue(self.coord.confirm_verified_release(allocation.allocation_id).freed)
        self.assertEqual((read().slot_free, read().code), (True, "released"))


class GuardedEffects(Fixture):
    def test_each_destructive_effect_reaches_the_provider_once(self):
        allocation = self.launched("p1")
        self.coord.adopt(allocation)
        host = allocation.provider_host_id
        self.guard.authorize_disposal(host, authorized_by="lead", evidence_kind="no-work", evidence_ref="never ran")
        for _ in range(3):
            self.guard.stop_host(host)
            self.guard.release_host(host)
        self.assertEffects(stops=1, releases=1)
        outcomes = [(entry.mutation, entry.outcome) for entry in self.guard.audit()]
        self.assertEqual(outcomes.count(("stop", "sent")), 1)
        self.assertEqual(outcomes.count(("terminate", "sent")), 1)
        self.assertEqual(outcomes.count(("terminate", "suppressed")), 2)

    def test_a_stop_by_the_task_adapter_and_a_host_stop_are_one_effect(self):
        allocation = self.launched("p1")
        self.claim(allocation, work())
        self.coord.adopt(allocation)
        self.guard.authorize_disposal(allocation.provider_host_id, authorized_by="lead", evidence_kind="checkpoint",
                                      evidence_ref="a1#1")
        self.book.finish_close(allocation.allocation_id, "MQ-5/p1", START)
        guarded = self.guard.guard_driver(self.driver, self.driver.host_of)
        guarded.stop("op-p1", reason="done", expected_resource_id=self.driver.records["op-p1"].resource_id)
        self.guard.stop_host(allocation.provider_host_id)
        self.assertEqual((self.provider.stop_calls, len(self.driver.stop_calls)), (1, 1))

    def test_the_guard_passes_reads_and_purchases_through(self):
        self.assertTrue(self.guard.fixture)
        allocation = self.launched("p1")
        self.assertEqual(self.guard.describe_by_token(allocation.provider_token).host_id, allocation.provider_host_id)
        self.assertEqual(len(self.guard.list_inventory().hosts), 1)
        self.assertEqual(self.guard.preflight(Mutation.TERMINATE, allocation.provider_host_id).code,
                         "pre-existing-host-protected")


class IndependentCleanupWatcher(Fixture):
    def watcher(self, coordinator):
        return CleanupWatcher(coordinator=coordinator, store=coordinator._store, guard=self.guard, work=self.work,
                              clock=self.clock, actor="lead", authority_token="good")

    def test_it_settles_expires_and_escalates_while_new_starts_are_paused(self):
        provider = self.provider
        # E: exclusive, claimed, checkpointed; U: booted and never claimed; X: claimed, nothing checkpointed;
        # S: shared; M: terminated at the console; R: released leaving disk; O: a launch landing after its cancel.
        exclusive = self.launched("e")
        self.claim(exclusive, work("w-e", task="MQ-5/e"))
        provider.inject("fail_after_launch_before_persist")
        unclaimed = self.writer.reserve_and_launch(self.request("u")).allocation
        undrained = self.launched("x")
        self.claim(undrained, work("w-x", task="MQ-5/x"), checkpointed=False)
        shared = self.launched("s")
        self.coord.classify(shared.provider_host_id, HostOwnershipClass.SHARED, allocation_id=shared.allocation_id)
        mismatched = self.launched("m")
        provider.surviving_storage_gib = 20
        leftover = self.launched("r")
        self.assertTrue(self.close(leftover, with_job=False).freed)
        provider.surviving_storage_gib = 0
        provider.inject("fail_after_reserve_before_launch")
        with self.assertRaises(InjectedCrash):
            self.writer.reserve_and_launch(self.request("o"))
        orphaned = next(a for a in self.store.allocations() if a.demand.project_run == "o")
        self.writer.cancel_before_launch(orphaned.allocation_id, actor="lead", authority_token="good")
        provider.provision(orphaned.provider_token, "medium", HOUR, {"storage_gib": "50"})   # lands late
        provider.provision("someone-elses-token", "medium", HOUR, {"storage_gib": "10"})
        foreign = next(h for h in provider.list_inventory().hosts if h.token == "someone-elses-token")
        provider.set_host(mismatched.provider_host_id, state="terminated", storage_gib=0)    # the operator's console

        # Starts are paused and every lease is over: only cleanup is allowed.
        self.clock.advance(3 * HOUR)
        paused = self.controller(verified(self.draft, cleanup_only=True, now=START + 3 * HOUR))
        refused = paused.reserve_and_launch(self.request("new"))
        self.assertEqual((refused.outcome, refused.code), ("refused", "starts-paused"))
        purchases = provider.purchases
        watcher = self.watcher(self.coordinator(paused))

        report = watcher.sweep()
        actions = dict((allocation_id, action) for allocation_id, action in report.actions)
        self.assertEqual(actions[exclusive.allocation_id], "closed")
        self.assertEqual(actions[unclaimed.allocation_id], "closed")
        self.assertEqual(actions[mismatched.allocation_id], "release-confirmed")
        self.assertEqual(actions[orphaned.allocation_id], "orphan-terminated")
        escalations = {(e.code, e.allocation_id or e.host_id) for e in report.escalations}
        self.assertEqual(escalations, {
            ("expired-protected-host", shared.allocation_id),
            ("no-verified-checkpoint", undrained.allocation_id),
            ("orphan-machine", orphaned.allocation_id),
            ("retained-storage", leftover.allocation_id),
            ("unmanaged-host", foreign.host_id)})
        self.assertTrue(all(e.owner for e in report.escalations))
        self.assertEqual(provider.purchases, purchases)
        # Exactly the three disposable machines the watcher was entitled to dispose of were released.
        self.assertEqual(provider.release_calls, 1 + 1 + 1 + 1)       # leftover, exclusive, unclaimed, orphan
        for kept in (shared, undrained):
            self.assertEqual(provider.describe_by_token(kept.provider_token).state, "running")
            self.assertEqual(self.store.allocation(kept.allocation_id).state, "active")
        self.assertEqual(self.driver.stop_calls, ["op-e"])
        self.assertEqual({a.state for a in (self.store.allocation(exclusive.allocation_id),
                                            self.store.allocation(unclaimed.allocation_id),
                                            self.store.allocation(mismatched.allocation_id))}, {"released"})

        # A second sweep repeats no effect and still reports what no one has settled.
        calls = (provider.stop_calls, provider.release_calls)
        again = watcher.sweep()
        self.assertEqual((provider.stop_calls, provider.release_calls), calls)
        self.assertEqual({e.code for e in again.escalations}, {
            "expired-protected-host", "no-verified-checkpoint", "retained-storage", "unmanaged-host"})

    def test_expiry_never_confers_a_right_to_touch_a_shared_host_or_undrained_work(self):
        shared = self.launched("s")
        self.coord.classify(shared.provider_host_id, HostOwnershipClass.LOCAL, allocation_id=shared.allocation_id)
        two = self.launched("t")
        self.claim(two, work("w-t1", task="MQ-5/t1"))
        self.claim(two, work("w-t2", task="MQ-5/t2"), checkpointed=False, bind=False)
        self.clock.advance(HOUR * 9)           # past the lease and the whole approved lifetime
        report = self.watcher(self.coord).sweep()
        self.assertEqual({(e.code, e.allocation_id) for e in report.escalations},
                         {("expired-protected-host", shared.allocation_id),
                          ("expired-with-siblings", two.allocation_id)})
        self.assertEffects(stops=0, releases=0)
        self.assertEqual({a.state for a in self.store.allocations()}, {"active"})

    def test_an_unconfirmed_release_stays_visible_until_the_provider_confirms(self):
        allocation = self.launched("p1")
        self.provider.release_lands = False
        self.claim(allocation, work())
        self.assertEqual(self.close(allocation).status, "release-pending")
        report = self.watcher(self.coord).sweep()
        self.assertEqual([e.code for e in report.escalations], ["release-unconfirmed"])
        self.provider.set_host(allocation.provider_host_id, state="terminated", storage_gib=0)
        report = self.watcher(self.coord).sweep()
        self.assertEqual((report.actions, report.complete), (((allocation.allocation_id, "release-confirmed"),), True))
        self.assertEffects(stops=1, releases=1)


if __name__ == "__main__":
    unittest.main()
