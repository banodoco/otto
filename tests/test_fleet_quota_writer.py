"""MQ-3 focused proof: two controllers, one store, one counting provider, one clock.

Every number is a fixture and none is an approved limit. No test can reach a
real provider: the writer refuses any provider that is not a declared fixture
unless a verified file enables production, and that refusal is itself proved.
"""

import hashlib
import inspect
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from deploy.aws.driver.client import TaskDriver
from deploy.aws.driver.ec2_fleet_transport import Ec2FleetTransport
from deploy.aws.driver.ec2_task_driver import Ec2TaskDriverTransport
from otto.core.machine_quotas import (
    LAUNCH_WINDOW_SECONDS,
    ActorRoleBinding,
    ControlledClock,
    CostBounds,
    DemandKey,
    MachineAsk,
    ProjectAssignment,
    QuotaError,
    RoleGrant,
    ScopePath,
)
from otto.dedication import AW3_CALLS
from otto.hosts.fleet_quota_writer import (
    PROVISION_RETRY_SECONDS,
    Ec2TransportAdapterSpec,
    FaultInjectingCountingProvider,
    FleetQuotaRefused,
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    InjectedCrash,
    ProtectedFleetConfig,
    RenewalRequest,
    TransferRequest,
    WriterIdentity,
)
from otto.hosts.worker_limits import LimitRequest

HOUR = 3600
START = 1_800_000_000.0
COST = CostBounds(host_class="medium", hourly_rate_usd=0.05, storage_gib_month_usd=0.08,
                  max_machine_hours=400, max_storage_gib=4000, max_lease_seconds=2 * HOUR,
                  max_total_lifetime_seconds=8 * HOUR)
ASK = MachineAsk(host_class="medium", lease_seconds=2 * HOUR, lifetime_seconds=8 * HOUR, storage_gib=50)
LANE_A = ScopePath("acme", "studio", "r1", "A")
LANE_B = ScopePath("acme", "studio", "r1", "B")
RELEASE = ScopePath("acme", "studio", "r1")
WRITER = WriterIdentity("fleet-quota-writer", 1)
SUCCESSOR = WriterIdentity("fleet-quota-writer", 2)
LEAD = {"actor": "lead", "authority_token": "good"}


def draft(*, workspace=8, release=8, a=2, b=2, cost=None, **changes):
    settings = dict(
        policy_version=1, expires_at=START + 1000 * HOUR,
        ceilings={"portfolio:acme": 40, "workspace:studio": workspace, "release:studio/r1": release,
                  "lane:studio/A": a, "lane:studio/B": b},
        cost_bounds=replace(COST, **(cost or {})), allowed_host_classes=("medium",))
    return ProtectedFleetConfig(**{**settings, **changes})


def digest_of(config):
    return hashlib.sha256(config.to_bytes()).hexdigest()


def verified(config, **options):
    return ProtectedFleetConfig.verify(config.to_bytes(), digest_of(config), **{"now": START, **options})


class FixtureAuthority:
    """Accepts one token. ``ended`` holds the donor returns its owner has recorded."""

    def __init__(self):
        self.ended, self.queries = set(), []

    def authorizes(self, query):
        self.queries.append(query)
        return query.authority_token == "good"

    def donor_custody_ended(self, allocation_id, donor_scope):
        return (allocation_id, donor_scope.key) in self.ended


class ReadingAuthority(FixtureAuthority):
    """An authority that also answers for assignments and live roles, as the deployed one does."""

    def __init__(self):
        super().__init__()
        self.assignments, self.bindings = {}, {}

    def assign(self, run, scope, *, lane=None, **changes):
        self.assignments[run] = ProjectAssignment(
            workspace="studio", project_run=run, project_slug=run, scope=scope, state="runnable",
            assigned_lane=lane or scope.lane, **changes)

    def appoint(self, actor, *grants):
        self.bindings[actor] = ActorRoleBinding(
            actor, tuple(RoleGrant(role, scope, 1) for role, scope in grants), "session", 1)

    def assignment(self, demand):
        return self.assignments.get(demand.project_run)

    def binding(self, actor_id):
        return self.bindings.get(actor_id)


class PresentingAuthority(ReadingAuthority):
    """Each token stands for one appointment; a claimed role that is not the token's is refused."""

    TOKENS = {"lead-token": ("lead", "release"), "lane-token": ("orchestrator", "lane")}

    def authorizes(self, query):
        self.queries.append(query)
        presented = self.TOKENS.get(query.authority_token)
        return presented is not None and all(claim in (None, fact) for claim, fact in
                                             zip((query.role, query.role_level), presented))


class Fixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.clock = ControlledClock(START)
        self.provider = FaultInjectingCountingProvider()
        self.authority = FixtureAuthority()

    def open(self, config=None, *, name="fleet.db"):
        """Two controllers over one new store."""

        self.config = verified(config or draft())
        self.store = FleetQuotaStore.provision(self.root / name, self.config, WRITER, START)
        self.one, self.two = self.controller(), self.controller()

    def controller(self, **changes):
        settings = dict(config=self.config, store=FleetQuotaStore(self.store.path), provider=self.provider,
                        authority=self.authority, writer=WRITER, clock=self.clock,
                        checkpoint=self.provider.checkpoint)
        return FleetQuotaWriter(**{**settings, **changes})

    @staticmethod
    def request(run, scope=LANE_A, *, operation=None, attempt="a1", generation=1, slot="primary", ask=ASK,
                **changes):
        settings = dict(demand=DemandKey("studio", run, slot), scope=scope,
                        identity=LimitRequest(operation or f"op-{run}", attempt, generation), ask=ask,
                        requester="lead", holder="lead", cleanup_owner="lead", authority_token="good")
        return FleetRequest(**{**settings, **changes})

    def launched(self, run, scope=LANE_A, **changes):
        decision = self.one.reserve_and_launch(self.request(run, scope, **changes))
        self.assertEqual((decision.outcome, decision.code), ("granted", None))
        return decision.allocation

    def transfer(self, allocation, target=LANE_B, **changes):
        settings = dict(allocation_id=allocation.allocation_id, operation_id="move-1",
                        expected_version=allocation.version, donor_scope=allocation.scope, target_scope=target,
                        new_holder="orchestrator-b", new_cleanup_owner="lead", authorized_by="lead",
                        authority_token="good")
        return TransferRequest(**{**settings, **changes})

    def race(self, *calls):
        """Run every call at once; return the results in order."""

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

    def events(self, allocation):
        return [event.event for event in self.store.history(allocation.allocation_id)]

    def held(self, key):
        return sum(1 for allocation in self.store.allocations() if key in allocation.charged_keys)

    def assertBought(self, purchases):
        self.assertEqual((self.provider.purchases, self.provider.charges), (purchases, purchases))

    def assertRefused(self, code, call, *args, **kwargs):
        with self.assertRaises(FleetQuotaRefused) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception


class TwoControllersRace(Fixture):
    ROUNDS = 8

    def assertOneWinner(self, decisions, code, scope):
        self.assertEqual(sorted(d.outcome for d in decisions), ["granted", "waiting"], decisions)
        loser = next(d for d in decisions if d.outcome == "waiting")
        self.assertEqual((loser.code, loser.limiting_scope, loser.allocation), (code, scope, None))
        self.assertBought(1)
        self.assertEqual(self.provider.provision_calls, 1)
        self.assertEqual(len(self.store.allocations()), 1)

    def _race(self, config, second_scope, code, scope):
        for number in range(self.ROUNDS):
            with self.subTest(round=number):
                self.provider = FaultInjectingCountingProvider()
                self.open(config, name=f"race-{number}.db")
                self.assertOneWinner(self.race(
                    lambda: self.one.reserve_and_launch(self.request("p1")),
                    lambda: self.two.reserve_and_launch(self.request("p2", second_scope))), code, scope)

    def test_last_lane_slot(self):
        self._race(draft(a=1), LANE_A, "ceiling-reached", "lane:studio/A")

    def test_last_release_slot_between_two_lanes(self):
        self._race(draft(release=1), LANE_B, "ceiling-reached", "release:studio/r1")

    def test_last_workspace_slot_between_two_lanes(self):
        self._race(draft(workspace=1), LANE_B, "ceiling-reached", "workspace:studio")

    def test_a_budget_with_room_for_exactly_one(self):
        self._race(draft(cost={"max_machine_hours": 8}), LANE_B, "machine-hours-exhausted", None)
        self._race_storage()

    def _race_storage(self):
        self.provider = FaultInjectingCountingProvider()
        self.open(draft(cost={"max_storage_gib": 50}), name="storage.db")
        self.assertOneWinner(self.race(
            lambda: self.one.reserve_and_launch(self.request("p1")),
            lambda: self.two.reserve_and_launch(self.request("p2", LANE_B))), "storage-exhausted", None)

    def test_a_decision_made_before_the_other_controller_commits(self):
        """Controller one reads the provider, then two takes the last slot, then one writes."""

        self.open(draft(a=1))
        real, winner = self.provider.list_inventory, []

        def interleaved():
            reading = real()
            self.provider.list_inventory = real
            winner.append(self.two.reserve_and_launch(self.request("p2")))
            return reading

        self.provider.list_inventory = interleaved
        loser = self.one.reserve_and_launch(self.request("p1"))
        self.assertOneWinner([winner[0], loser], "ceiling-reached", "lane:studio/A")

    def test_one_request_through_both_controllers_buys_once(self):
        for number in range(self.ROUNDS):
            with self.subTest(round=number):
                self.provider = FaultInjectingCountingProvider()
                self.open(draft(a=1), name=f"same-{number}.db")
                decisions = self.race(lambda: self.one.reserve_and_launch(self.request("p1")),
                                      lambda: self.two.reserve_and_launch(self.request("p1")))
                self.assertEqual({d.allocation.allocation_id for d in decisions},
                                 {self.store.allocations()[0].allocation_id})
                self.assertBought(1)
                self.assertEqual(self.store.allocations()[0].state, "active")

    def test_separate_processes_share_one_limit(self):
        """No shared memory: only the store can stop the second and third purchase."""

        self.open(draft(a=1))
        script = f"""
import sys, time
from pathlib import Path
sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'tests')!r}]
import test_fleet_quota_writer as t
root, run = Path(sys.argv[1]), sys.argv[2]
provider = t.FaultInjectingCountingProvider()
writer = t.FleetQuotaWriter(config=t.verified(t.draft(a=1)), store=t.FleetQuotaStore(root / "fleet.db"),
                            provider=provider, authority=t.FixtureAuthority(), writer=t.WRITER,
                            clock=t.ControlledClock(t.START))
(root / f"ready-{{run}}").touch()
while not (root / "go").exists():
    time.sleep(0.001)
print(writer.reserve_and_launch(t.Fixture.request(run)).outcome, provider.purchases)
"""
        runs = ("p1", "p2", "p3")
        children = [subprocess.Popen([sys.executable, "-B", "-c", script, str(self.root), run],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for run in runs]
        try:
            while not all((self.root / f"ready-{run}").exists() for run in runs):
                self.assertFalse([c.stderr.read() for c in children if c.poll() not in (None, 0)])
            (self.root / "go").touch()
            answers = [child.communicate(timeout=60) for child in children]
        finally:
            for child in children:
                child.kill()
                child.wait()
        self.assertEqual(sorted(out.strip() for out, _ in answers), ["granted 1", "waiting 0", "waiting 0"],
                         answers)

    def test_a_write_from_a_stale_version_is_refused(self):
        self.open()
        seen = self.launched("p1")
        self.provider.set_host(seen.provider_host_id, state="stopped")
        self.two.mark_stopped(seen.allocation_id)
        with self.assertRaises(FleetQuotaRefused) as caught:
            with self.store.transaction(WRITER, self.config.digest) as tx:
                tx.update(seen.allocation_id, seen.version, START, holder="intruder")
        self.assertEqual(caught.exception.code, "version-conflict")
        self.assertEqual(self.store.allocation(seen.allocation_id).holder, "lead")


class ReplayAndIdentity(Fixture):
    def test_an_active_allocation_is_returned_unchanged(self):
        self.open(draft(a=1))
        first = self.launched("p1")
        again = self.two.reserve_and_launch(self.request("p1"))
        self.assertEqual((again.outcome, again.allocation), ("existing", first))
        self.assertBought(1)
        self.assertEqual(self.provider.provision_calls, 1)

    def test_a_new_operation_or_requester_for_the_same_demand_gets_the_same_machine(self):
        self.open()
        first = self.launched("p1")
        other = self.two.reserve_and_launch(self.request("p1", operation="op-other", attempt="a9",
                                                         requester="orchestrator"))
        self.assertEqual((other.outcome, other.allocation), ("existing", first))
        self.assertBought(1)

    def test_a_lost_reply_is_settled_from_the_original_token(self):
        self.open(draft(a=1))
        self.provider.inject("fail_after_launch_before_persist")
        lost = self.one.reserve_and_launch(self.request("p1")).allocation
        self.assertEqual((lost.state, lost.provider_host_id), ("uncertain", None))
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "ceiling-reached")

        found = self.two.reserve_and_launch(self.request("p1")).allocation
        self.assertEqual((found.state, found.provider_token), ("active", lost.provider_token))
        self.assertBought(1)
        self.assertEqual(self.provider.provision_calls, 1)

    def test_a_request_the_provider_never_saw_is_repeated_with_the_same_token(self):
        self.open()
        self.provider.inject("lost_before_launch")
        lost = self.one.reserve_and_launch(self.request("p1")).allocation
        found = self.two.reserve_and_launch(self.request("p1")).allocation
        self.assertEqual((lost.state, found.state), ("uncertain", "active"))
        self.assertEqual(found.provider_token, lost.provider_token)
        self.assertEqual(self.provider.provision_calls, 2)
        self.assertBought(1)

    def test_an_operation_cannot_serve_two_demands_or_two_machines(self):
        self.open()
        self.launched("p1")
        self.assertEqual(self.one.reserve_and_launch(self.request("p2", operation="op-p1", attempt="a2")).code,
                         "operation-conflict")
        self.assertEqual(self.one.reserve_and_launch(
            self.request("p1", ask=replace(ASK, storage_gib=60))).code, "operation-conflict")

    def test_a_demand_that_changed_scope_gets_no_second_machine(self):
        self.open()
        self.launched("p1")
        moved = self.one.reserve_and_launch(self.request("p1", LANE_B, operation="op-new", attempt="a2"))
        self.assertEqual((moved.code, moved.limiting_scope), ("scope-moved", "lane:studio/A"))
        self.assertBought(1)

    def test_after_release_only_a_new_attempt_at_a_higher_generation_buys_a_replacement(self):
        self.open(draft(a=1))
        first = self.launched("p1")
        self.one.reserve_and_launch(self.request("p1", operation="op-joined", attempt="a7"))
        self.one.release_host(first.allocation_id, **LEAD)
        self.one.confirm_released(first.allocation_id, verified_by_provider=True)
        for late in (self.request("p1"), self.request("p1", operation="op-joined", attempt="a7")):
            self.assertEqual(self.two.reserve_and_launch(late).code, "attempt-finished")
        for generation in (0, 1):
            late = self.request("p1", operation="op-new", attempt="a2", generation=generation)
            self.assertEqual(self.two.reserve_and_launch(late).code, "generation-terminated")
        self.assertBought(1)
        second = self.two.reserve_and_launch(self.request("p1", attempt="a2", generation=2))
        self.assertEqual(second.outcome, "granted")
        self.assertNotEqual(second.allocation.provider_token, first.provider_token)
        self.assertBought(2)

    def test_a_retry_buys_only_what_is_still_approved(self):
        cases = {"lifetime-over": lambda: self.clock.advance(8 * HOUR),
                 "provider-token-expired": lambda: self.clock.advance(PROVISION_RETRY_SECONDS),
                 "inventory-incomplete": lambda: setattr(self.provider, "inventory_complete", False)}
        for code, change in cases.items():
            for bought in (False, True):
                with self.subTest(code=code, bought=bought):
                    self.setUp()
                    self.open()
                    self.provider.inject("fail_after_launch_before_persist" if bought else "lost_before_launch")
                    self.one.reserve_and_launch(self.request("p1"))
                    change()
                    retry = self.two.reserve_and_launch(self.request("p1"))
                    self.assertEqual(self.provider.provision_calls, 1)
                    if bought:      # Recording the original machine is always allowed; reusing it late is not.
                        self.assertEqual(self.store.allocations()[0].provider_host_id, "host-1")
                        late = code == "lifetime-over"
                        self.assertEqual((retry.outcome, retry.code),
                                         ("refused", "lifetime-over") if late else ("existing", None))
                    else:
                        self.assertEqual((retry.code, retry.allocation.state), (code, "uncertain"))
                    self.assertEqual(self.held("lane:studio/A"), 1)


class ExpiredMachines(Fixture):
    def test_a_machine_past_its_time_is_refused_and_stays_charged_until_cleaned_up(self):
        for ask, elapsed, code in ((ASK, 2 * HOUR, "lease-expired"), (ASK, 8 * HOUR, "lifetime-over"),
                                   (replace(ASK, lease_seconds=HOUR), HOUR, "lease-expired")):
            for state in ("pending", "running", "stopped"):
                with self.subTest(code=code, state=state):
                    self.setUp()
                    self.provider.initial_state = state
                    self.open(draft(a=1))
                    held = self.launched("p1", ask=ask)
                    self.clock.advance(ask.lease_seconds - 1)
                    self.assertEqual(self.two.reserve_and_launch(self.request("p1", ask=ask)).outcome, "existing")
                    self.clock.advance(elapsed - ask.lease_seconds + 1)
                    for late in (self.request("p1", ask=ask), self.request("p1", operation="op-b", attempt="b1")):
                        decision = self.two.reserve_and_launch(late)
                        self.assertEqual((decision.outcome, decision.code, decision.allocation),
                                         ("refused", code, None))
                    self.assertEqual(self.store.allocation(held.allocation_id), held)
                    self.assertEqual(self.provider.provision_calls, 1)
                    self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "ceiling-reached")
        self.provider.set_host(held.provider_host_id, state="terminated", storage_gib=0)
        self.assertTrue(self.one.confirm_released(held.allocation_id, verified_by_provider=True).freed)
        self.launched("p1", attempt="a2", generation=2)


class EarlyLeaseRenewal(Fixture):
    """A lease renews early only inside the signed lifetime, and a refusal changes nothing."""

    def renewal(self, held, **changes):
        current = self.store.allocation(held.allocation_id)
        settings = dict(allocation_id=current.allocation_id, expected_version=current.version,
                        demand=current.demand, identity=current.identity,
                        provider_host_id=current.provider_host_id, holder=current.holder, requester="lead",
                        demand_observed_at=self.clock(), authority_token="good")
        return RenewalRequest(**{**settings, **changes})

    def committed(self):
        with self.store.transaction(WRITER, self.config.digest) as tx:
            return tx.committed(self.clock())

    def fingerprint(self, held):
        """Everything a refused renewal must leave alone."""

        return (self.store.allocation(held.allocation_id), self.events(held), self.committed(),
                self.held("lane:studio/A"))

    def assertUnchanged(self, held, code, request):
        before = self.fingerprint(held)
        self.assertRefused(code, self.one.renew_lease, request)
        self.assertEqual(self.fingerprint(held), before)

    def test_renewal_reaches_at_most_the_approved_lifetime_and_adds_no_cost_or_capacity(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        cap, committed = held.lifetime_expires_at, self.committed()
        self.assertEqual(held.lease_expires_at, START + 2 * HOUR)
        ends = []
        while self.store.allocation(held.allocation_id).lease_expires_at < cap:
            self.clock.advance(90 * 60)
            before = self.store.allocation(held.allocation_id)
            result = self.one.renew_lease(self.renewal(held))
            again = result.allocation
            self.assertEqual(result.previous_expires_at, before.lease_expires_at)
            self.assertEqual(again.lease_expires_at, min(self.clock() + 2 * HOUR, cap))
            self.assertEqual(again.version, before.version + 1)
            self.assertEqual((again.state, again.scope, again.holder, again.storage_gib_reserved,
                              again.lifetime_expires_at, again.ask), (before.state, before.scope, before.holder,
                                                                      before.storage_gib_reserved, cap, before.ask))
            self.assertEqual(self.committed(), committed)
            self.assertEqual(self.held("lane:studio/A"), 1)
            ends.append(again.lease_expires_at)
        self.assertEqual(ends[-1], cap)
        self.assertTrue(all(end <= cap for end in ends))
        self.assertEqual(self.events(held).count("lease_renewed"), len(ends))
        self.clock.advance(60)
        self.assertUnchanged(held, "lease-at-cap", self.renewal(held))
        self.assertEqual((self.provider.provision_calls, self.provider.release_calls), (1, 0))

    def test_an_expired_or_over_lifetime_lease_is_never_renewed_and_its_slot_stays_held(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        for advance, code in ((2 * HOUR, "lease-expired"), (6 * HOUR, "lifetime-over")):
            with self.subTest(code=code):
                self.clock.advance(advance)
                self.assertUnchanged(held, code, self.renewal(held))
                self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "ceiling-reached")
        self.assertEqual(self.store.allocation(held.allocation_id).lease_expires_at, START + 2 * HOUR)

    def test_only_demand_seen_recently_and_not_ahead_of_now_renews(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.clock.advance(HOUR)
        for seen in (self.clock() - 901, self.clock() + 1, 0):
            with self.subTest(seen=seen):
                self.assertUnchanged(held, "stale-demand", self.renewal(held, demand_observed_at=seen))
        self.assertEqual(self.one.renew_lease(self.renewal(held, demand_observed_at=self.clock() - 900))
                         .allocation.lease_expires_at, START + 3 * HOUR)

    def test_a_request_must_match_the_recorded_machine_holder_demand_and_generation(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.clock.advance(HOUR)
        current = self.store.allocation(held.allocation_id)
        for change in (dict(provider_host_id="i-somewhere-else"), dict(holder="orchestrator"),
                       dict(demand=DemandKey("studio", "p2", "primary")),
                       dict(identity=LimitRequest("op-p1", "another-attempt", 1)),
                       dict(identity=LimitRequest("op-p1", "a1", 0))):
            with self.subTest(change=change):
                self.assertUnchanged(held, "renewal-mismatch", self.renewal(held, **change))
        self.assertEqual(self.store.allocation(held.allocation_id), current)

    def test_a_retired_generation_is_never_renewed(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.one.release_host(held.allocation_id, **LEAD)
        self.provider.set_host(held.provider_host_id, state="terminated", storage_gib=0)
        self.assertTrue(self.one.confirm_released(held.allocation_id, verified_by_provider=True).freed)
        before = (self.store.allocation(held.allocation_id), self.events(held), self.committed())
        self.assertRefused("generation-terminated", self.one.renew_lease, self.renewal(held))
        self.assertEqual((self.store.allocation(held.allocation_id), self.events(held), self.committed()), before)

    def test_a_requested_stop_or_a_draining_machine_is_not_renewed(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.clock.advance(HOUR)
        self.one.stop_host(held.allocation_id, **LEAD)
        self.assertUnchanged(held, "stop-requested", self.renewal(held))
        self.provider.set_host(held.provider_host_id, state="stopped")
        self.one.mark_stopped(held.allocation_id)
        self.assertUnchanged(held, "wrong-state", self.renewal(held))

    def test_a_revoked_authority_or_paused_starts_refuse_without_a_write(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.clock.advance(HOUR)
        self.assertUnchanged(held, "not-authorised", self.renewal(held, authority_token="revoked"))
        self.store.pause_starts(reason="owner hold", actor="owner", now=self.clock())
        self.assertUnchanged(held, "starts-paused", self.renewal(held))
        self.store.resume_starts()
        self.assertEqual(self.one.renew_lease(self.renewal(held)).allocation.lease_expires_at, START + 3 * HOUR)

    def test_a_fenced_writer_cannot_renew(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.clock.advance(HOUR)
        self.store.activate(self.config, SUCCESSOR, self.clock())
        before = (self.store.allocation(held.allocation_id), self.events(held))
        self.assertRefused("writer-fenced", self.one.renew_lease, self.renewal(held))
        self.assertEqual((self.store.allocation(held.allocation_id), self.events(held)), before)

    def test_two_controllers_renewing_one_version_write_once(self):
        for number in range(8):
            with self.subTest(round=number):
                self.provider = FaultInjectingCountingProvider()
                self.open(draft(a=1), name=f"renew-{number}.db")
                held = self.launched("p1")
                self.clock.advance(HOUR)
                request = self.renewal(held)
                results = self.race(lambda: self.one.renew_lease(request), lambda: self.two.renew_lease(request))
                self.assertEqual(sorted(type(result).__name__ for result in results),
                                 ["FleetQuotaRefused", "LeaseRenewal"])
                loser = next(result for result in results if isinstance(result, FleetQuotaRefused))
                self.assertEqual(loser.code, "version-conflict")
                self.assertEqual(self.events(held).count("lease_renewed"), 1)
                self.assertEqual(self.store.allocation(held.allocation_id).lease_expires_at, self.clock() + 2 * HOUR)
                self.assertRefused("version-conflict", self.two.renew_lease, request)


class PausedStarts(Fixture):
    def pause(self):
        self.store.pause_starts(reason="rollback of MQ-7", actor="owner", now=self.clock())

    def test_a_pause_binds_running_and_restarted_controllers_and_leaves_cleanup_open(self):
        self.open()
        held, other = self.launched("p1"), self.launched("p2")
        growth = self.one.reserve_disk_growth(held.allocation_id, 10, "good", growth_id="g1")
        held = self.store.allocation(held.allocation_id)
        self.assertFalse(self.store.starts_paused())
        self.pause()
        self.assertTrue(FleetQuotaStore(self.store.path).starts_paused())
        restarted = self.controller(config=verified(draft()))
        before = self.store.allocations()
        for writer in (self.one, self.two, restarted):
            decision = writer.reserve_and_launch(self.request("p3"))
            self.assertEqual((decision.outcome, decision.code), ("refused", "starts-paused"))
            self.assertIn("rollback of MQ-7", decision.detail)
            self.assertRefused("starts-paused", writer.reserve_disk_growth, other.allocation_id, 10, "good")
            self.assertRefused("starts-paused", writer.reserve_disk_growth, held.allocation_id, 10, "good",
                               growth_id="g1")
            self.assertRefused("starts-paused", writer.mark_disk_growth_submitted, growth.growth_id)
            self.assertEqual(writer.transfer_allocation(self.transfer(held)).code, "starts-paused")
        self.assertEqual(self.store.allocations(), before)
        self.assertBought(2)

        self.assertEqual(self.one.cancel_disk_growth("g1", "good").state, "cancelled")
        self.one.stop_host(held.allocation_id, **LEAD)
        self.assertEqual(self.one.mark_stopped(held.allocation_id).state, "stopped_assigned")
        for writer, allocation in ((self.two, held), (restarted, other)):
            writer.release_host(allocation.allocation_id, **LEAD)
            self.assertTrue(writer.confirm_released(allocation.allocation_id, verified_by_provider=True).freed)
            self.assertEqual(writer.reconcile_storage(allocation.allocation_id).retained_storage_gib, 0)

    def test_a_pause_between_the_attempt_and_the_call_stops_the_purchase(self):
        self.open()

        def checkpoint(boundary):
            if boundary == "fail_after_attempt_before_launch":
                self.pause()
        decision = self.controller(checkpoint=checkpoint).reserve_and_launch(self.request("p1"))
        self.assertEqual((decision.code, decision.allocation.state), ("starts-paused", "uncertain"))
        self.assertEqual(self.provider.provision_calls, 0)

    def test_a_pause_still_records_a_machine_already_bought(self):
        self.open()
        self.provider.inject("fail_after_launch_before_persist")
        self.one.reserve_and_launch(self.request("p1"))
        self.pause()
        self.assertEqual(self.two.reserve_and_launch(self.request("p1")).allocation.state, "active")
        self.assertBought(1)

    def test_only_an_explicit_resume_ends_a_pause(self):
        self.open()
        self.pause()
        self.store.pause_starts(reason="a later reason", actor="other", now=self.clock())
        self.config = verified(draft(policy_version=2))
        self.store.activate(self.config, SUCCESSOR, START)
        writer = self.controller(writer=SUCCESSOR)
        decision = writer.reserve_and_launch(self.request("p1"))
        self.assertEqual(decision.code, "starts-paused")
        self.assertIn("rollback of MQ-7", decision.detail)
        self.store.resume_starts()
        self.assertFalse(self.store.starts_paused())
        self.assertEqual(writer.reserve_and_launch(self.request("p1")).outcome, "granted")
        for reason in ("", "two\nlines"):
            with self.assertRaises(QuotaError):
                self.store.pause_starts(reason=reason, actor="owner", now=START)


class StandaloneStorage(Fixture):
    def standalone(self, gib=20):
        return self.provider.provision("someone-elses-token", "medium", HOUR, {"storage_gib": str(gib)})

    def ask(self, gib):
        return replace(ASK, storage_gib=gib)

    def test_a_machine_outside_the_quota_uses_storage_but_is_never_managed(self):
        self.open(draft(cost={"max_storage_gib": 50}))
        outside = self.standalone()
        refused = self.one.reserve_and_launch(self.request("p1", ask=self.ask(50)))
        self.assertEqual((refused.outcome, refused.code), ("waiting", "storage-exhausted"))
        self.assertEqual(self.one.reserve_and_launch(self.request("p1", ask=self.ask(31))).code,
                         "storage-exhausted")
        held = self.launched("p1", ask=self.ask(30))
        self.assertEqual(self.store.allocations(), (held,))
        self.assertRefused("storage-exhausted", self.one.reserve_disk_growth, held.allocation_id, 1, "good")
        self.assertIn(outside, self.provider.list_inventory().hosts)
        self.assertEqual((self.provider.stop_calls, self.provider.release_calls), (0, 0))

    def test_our_own_machines_are_counted_once_held_or_released(self):
        self.open(draft(cost={"max_storage_gib": 100}))
        self.provider.surviving_storage_gib = 30
        held = self.launched("p1")
        self.launched("p2")
        self.one.release_host(held.allocation_id, **LEAD)
        self.one.confirm_released(held.allocation_id, verified_by_provider=True)
        self.launched("p3", ask=self.ask(20))      # 50 held, 30 surviving, 20 new.

    def test_a_standalone_machine_that_appears_after_the_reservation_stops_the_purchase(self):
        self.open(draft(cost={"max_storage_gib": 50}))
        self.provider.inject("fail_after_reserve_before_launch")
        with self.assertRaises(InjectedCrash):
            self.one.reserve_and_launch(self.request("p1"))
        self.standalone()
        self.assertEqual(self.two.reserve_and_launch(self.request("p1")).code, "budget-exceeded")
        self.assertBought(1)        # The standalone one.


class TerminatedGenerations(Fixture):
    def release(self, allocation, writer=None):
        self.one.release_host(allocation.allocation_id, **LEAD)
        return (writer or self.one).confirm_released(allocation.allocation_id, verified_by_provider=True)

    def test_a_delayed_generation_cannot_use_its_successors_machine(self):
        self.open()
        self.release(self.launched("p1"))
        self.launched("p1", attempt="a2", generation=2)
        late = self.two.reserve_and_launch(self.request("p1", operation="op-late", attempt="a3"))
        self.assertEqual((late.code, late.allocation), ("generation-terminated", None))
        self.assertBought(2)
        self.assertEqual(self.launched("p2").identity.generation, 1)     # Another demand is unaffected.

    def test_every_generation_that_shared_the_machine_is_retired(self):
        self.open()
        held = self.launched("p1")
        self.two.reserve_and_launch(self.request("p1", operation="op-other", attempt="a9", generation=4))
        self.release(held)
        self.assertEqual(self.store.terminated_generation(held.demand), 4)
        self.assertEqual(self.one.reserve_and_launch(self.request("p1", attempt="a2", generation=4)).code,
                         "generation-terminated")
        self.launched("p1", attempt="a3", generation=5)

    def test_release_and_retirement_commit_together(self):
        self.open()
        held = self.launched("p1")
        self.provider.inject("fail_during_release_write")
        with self.assertRaises(InjectedCrash):
            self.release(held)
        self.assertEqual((self.store.allocation(held.allocation_id).state,
                          self.store.terminated_generation(held.demand)), ("draining", -1))
        self.release(held)
        self.assertEqual(self.store.terminated_generation(held.demand), 1)
        with sqlite3.connect(self.store.path) as db:
            for statement in ("DELETE FROM terminated_generations",
                              "UPDATE terminated_generations SET max_terminated_generation = 0"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(statement)
        db.close()

    def test_a_launch_that_never_happened_retires_nothing(self):
        self.open()
        self.provider.inject("reject_launch")
        self.one.reserve_and_launch(self.request("p1"))
        self.launched("p1", attempt="a2")


class AssignmentsSlotsAndRoles(Fixture):
    def setUp(self):
        super().setUp()
        self.authority = ReadingAuthority()
        for run in ("p1", "p2", "p3"):
            self.authority.assign(run, LANE_A)

    def test_a_made_up_slot_does_not_add_a_machine(self):
        self.open()
        self.launched("p1")
        extra = self.two.reserve_and_launch(self.request("p1", operation="op-extra", attempt="a2", slot="extra"))
        self.assertEqual((extra.outcome, extra.code), ("refused", "slot-not-permitted"))
        self.assertBought(1)
        self.assertEqual(len(self.store.allocations()), 1)

    def test_a_configured_slot_does(self):
        self.open(draft(allowed_slots=("primary", "extra")))
        self.launched("p1")
        self.launched("p1", operation="op-extra", slot="extra")
        self.assertBought(2)

    def test_the_request_must_match_the_accepted_assignment(self):
        self.open()
        self.authority.assign("wrong-lane", LANE_A, lane="B")
        self.authority.assign("lane-work", RELEASE, lane="A", direct_lead_allowed=True)
        self.authority.assign("direct", RELEASE)
        self.authority.assign("blocked", LANE_A)
        self.authority.assignments["blocked"] = replace(self.authority.assignments["blocked"], state="blocked")
        for run, scope, code in (("wrong-lane", LANE_A, "scope-mismatch"), ("p1", LANE_B, "scope-mismatch"),
                                 ("lane-work", RELEASE, "fabricated-scope"),
                                 ("direct", RELEASE, "direct-lead-disallowed"),
                                 ("blocked", LANE_A, "project-blocked"), ("unknown", LANE_A, "unapproved-run")):
            with self.subTest(run=run, scope=scope.key):
                claimed = ProjectAssignment(workspace="studio", project_run=run, project_slug=run, scope=scope,
                                            state="runnable", assigned_lane=scope.lane, direct_lead_allowed=True)
                # The caller's flattering claim never outranks the authority's record.
                decision = self.one.reserve_and_launch(self.request(run, scope, assignment=claimed))
                self.assertEqual((decision.outcome, decision.code), ("refused", code))
        self.assertBought(0)
        self.authority.assign("direct", RELEASE, direct_lead_allowed=True)
        self.launched("direct", RELEASE)

    def test_an_authority_without_records_still_refuses_unproven_direct_work(self):
        self.authority = FixtureAuthority()
        self.open()
        self.assertEqual(self.one.reserve_and_launch(self.request("p1", RELEASE)).code, "direct-lead-disallowed")
        claim = ProjectAssignment(workspace="studio", project_run="p1", project_slug="p1", scope=RELEASE,
                                  state="runnable", direct_lead_allowed=True)
        self.launched("p1", RELEASE, assignment=claim)
        self.assertEqual(self.authority.queries[-1].assignment, claim)      # It was asked to vouch for the claim.

    def test_a_role_allowance_below_the_ceiling_binds_whoever_filled_the_lane(self):
        self.open(draft(a=5, role_allowances={"orchestrator@lane": 2, "lead": 3, "worker": 0}))
        self.authority.appoint("orla", ("orchestrator", LANE_A))
        self.authority.appoint("lead", ("lead", RELEASE))
        self.authority.appoint("wes", ("worker", LANE_A))
        self.launched("p1")
        self.launched("p2", requester="orla")
        full = self.one.reserve_and_launch(self.request("p3", requester="orla"))
        self.assertEqual((full.outcome, full.code, full.limiting_scope),
                         ("waiting", "role-ceiling-reached", "lane:studio/A"))
        for actor in ("wes", "stranger"):
            self.assertEqual(self.one.reserve_and_launch(self.request("p3", requester=actor)).code,
                             "role-not-allowed")
        # Claiming a role the actor does not hold gains nothing.
        self.assertEqual(self.one.reserve_and_launch(
            self.request("p3", requester="orla", requester_role="lead")).code, "role-not-allowed")
        self.launched("p3")
        self.assertBought(3)

    def dual(self, allowances, *extra):
        """``dana`` is release Lead and lane orchestrator, and presents one token at a time."""

        self.authority = PresentingAuthority()
        for run in ("p1", "p2", "p3"):
            self.authority.assign(run, LANE_A)
        self.authority.appoint("dana", ("lead", RELEASE), ("orchestrator", LANE_A), *extra)
        self.open(draft(a=5, role_allowances=allowances))

    def ask_as(self, run, token, role=None, level=None):
        decision = self.one.reserve_and_launch(self.request(
            run, requester="dana", authority_token=token, requester_role=role, requester_level=level))
        return decision.code or decision.outcome

    def test_a_dual_role_caller_gets_the_allowance_of_the_appointment_it_presents(self):
        for barred, token, usable in (("lead@release", "lead-token", "lane-token"),
                                      ("orchestrator@lane", "lane-token", "lead-token")):
            with self.subTest(barred=barred):
                self.setUp()
                allowances = {"lead@release": 5, "orchestrator@lane": 5, barred: 0}
                self.dual(allowances)
                own, other = PresentingAuthority.TOKENS[token], PresentingAuthority.TOKENS[usable]
                self.assertEqual(self.ask_as("p1", token, *own), "role-not-allowed")
                self.assertEqual(self.ask_as("p1", token, *other), "not-authorised")     # Borrowing is caught.
                for partial in ((None, None), (own[0], other[1]), (None, own[1])):
                    self.assertNotEqual(self.ask_as("p1", token, *partial), "granted")
                self.assertEqual(self.ask_as("p1", token), "role-not-allowed")
                self.assertEqual((self.store.allocations(), self.provider.provision_calls), ((), 0))
                self.assertEqual(self.ask_as("p1", usable), "role-not-allowed")          # Not guessed either way.
                self.assertEqual(self.ask_as("p1", usable, *other), "granted")

    def test_one_role_at_two_levels_must_also_be_named(self):
        self.dual({"lead@release": 0, "lead@lane": 5}, ("lead", LANE_A))
        self.assertEqual(self.ask_as("p1", "lead-token", "lead"), "role-not-allowed")
        self.assertEqual(self.ask_as("p1", "lead-token", "lead", "lane"), "not-authorised")
        self.assertBought(0)

    def test_an_authority_that_names_no_roles_needs_the_claim_in_full(self):
        self.authority = FixtureAuthority()
        self.open(draft(role_allowances={"lead@lane": 1}))
        for role, level in ((None, None), ("lead", None), (None, "lane"), ("lead", "release")):
            self.assertEqual(self.one.reserve_and_launch(self.request(
                "p1", requester_role=role, requester_level=level)).code, "role-not-allowed")
        self.launched("p1", requester_role="lead", requester_level="lane")

    def test_a_transfer_is_bound_to_the_presented_appointment(self):
        self.dual({"lead@release": 0, "orchestrator@lane": 5}, ("orchestrator", LANE_B))
        self.assertEqual(self.ask_as("p1", "lane-token", "orchestrator", "lane"), "granted")
        held = self.store.allocations()[0]
        for token, role, level, code in (("lead-token", None, None, "role-not-allowed"),
                                         ("lead-token", "lead", "release", "role-not-allowed"),
                                         ("lead-token", "orchestrator", "lane", "not-authorised"),
                                         ("lane-token", None, None, "role-not-allowed")):
            result = self.one.transfer_allocation(self.transfer(
                held, authorized_by="dana", authority_token=token, requester_role=role, requester_level=level))
            self.assertEqual((result.committed, result.code), (False, code))
        self.assertEqual(self.store.allocation(held.allocation_id), held)
        self.assertTrue(self.one.transfer_allocation(self.transfer(
            held, authorized_by="dana", authority_token="lane-token", requester_role="orchestrator",
            requester_level="lane")).committed)

    def test_two_controllers_race_for_the_last_role_slot(self):
        self.authority.appoint("orla", ("orchestrator", LANE_A))
        self.open(draft(a=5, role_allowances={"orchestrator": 1}))
        results = self.race(*[
            lambda writer=writer, run=run: writer.reserve_and_launch(self.request(run, requester="orla"))
            for writer, run in ((self.one, "p1"), (self.two, "p2"))])
        self.assertEqual(sorted(r.code or r.outcome for r in results), ["granted", "role-ceiling-reached"])
        self.assertBought(1)

    def test_a_transfer_respects_the_role_that_authorises_it(self):
        self.open(draft(role_allowances={"lead@lane": 1, "lead@release": 5}))
        self.authority.appoint("lead", ("lead", RELEASE))
        self.authority.assign("p2", LANE_B)
        moving, _ = self.launched("p1"), self.launched("p2", LANE_B)
        self.authority.appoint("lead", ("lead", LANE_B))
        self.assertEqual(self.one.transfer_allocation(self.transfer(moving)).code, "role-ceiling-reached")
        self.assertEqual(self.store.allocation(moving.allocation_id), moving)

    def test_an_earlier_document_keeps_its_digest_and_gets_the_strict_defaults(self):
        document = json.loads(draft().to_bytes())
        self.assertFalse({"allowed_slots", "role_allowances"} & set(document))
        config = draft(allowed_slots=("primary", "extra"), role_allowances={"lead@lane": 1})
        loaded = verified(config)
        self.assertEqual((loaded.allowed_slots, dict(loaded.role_allowances)),
                         (("primary", "extra"), {"lead@lane": 1}))
        for bad in ({"allowed_slots": ()}, {"allowed_slots": "primary"}, {"role_allowances": {"lead@moon": 1}},
                    {"role_allowances": {"lead": True}}):
            with self.subTest(bad), self.assertRaises(QuotaError):
                draft(**bad)


class PolicyAndWriterAtThePurchase(Fixture):
    def tighten(self, **limits):
        """The owner activates a stricter configuration; returns a controller running under it."""

        self.config = verified(draft(policy_version=2, **limits))
        self.store.activate(self.config, WRITER, START)
        return self.controller()

    LIMITS = {
        "hours": ({"cost": {"max_machine_hours": 7}}, "budget-exceeded"),
        "storage": ({"cost": {"max_storage_gib": 49}}, "budget-exceeded"),
        "lease": ({"cost": {"max_lease_seconds": HOUR}}, "lifetime-exceeded"),
        "lifetime": ({"cost": {"max_total_lifetime_seconds": 4 * HOUR}}, "lifetime-exceeded"),
        "ceiling": ({"a": 0}, "policy-tightened"),
        "slot": ({"allowed_slots": ("other",)}, "policy-tightened"),
    }

    def test_a_tighter_policy_stops_an_unbought_machine_and_keeps_its_charge(self):
        for boundary in ("fail_after_reserve_before_launch", "fail_after_attempt_before_launch"):
            for name, (limits, code) in self.LIMITS.items():
                with self.subTest(boundary=boundary, limit=name):
                    self.setUp()
                    self.open()
                    self.provider.inject(boundary)
                    with self.assertRaises(InjectedCrash):
                        self.one.reserve_and_launch(self.request("p1"))
                    before = self.store.allocations()
                    writer = self.tighten(**limits)
                    self.clock.advance(LAUNCH_WINDOW_SECONDS)
                    retry = writer.reserve_and_launch(self.request("p1"))
                    self.assertEqual((retry.code, retry.allocation), (code, before[0]))
                    self.assertEqual(self.store.allocations(), before)
                    self.assertEqual(self.held("lane:studio/A"), 1)
                    self.assertEqual(self.provider.provision_calls, 0)

    def test_two_reservations_may_not_both_launch_over_a_lowered_ceiling(self):
        self.open()
        self.launched("p1")
        self.provider.inject("fail_after_reserve_before_launch")
        with self.assertRaises(InjectedCrash):
            self.one.reserve_and_launch(self.request("p2"))
        self.assertEqual(self.tighten(a=1).reserve_and_launch(self.request("p2")).code, "policy-tightened")
        self.assertBought(1)

    def test_a_tighter_policy_still_adopts_a_machine_already_bought(self):
        for name, (limits, _) in self.LIMITS.items():
            with self.subTest(limit=name):
                self.setUp()
                self.open()
                self.provider.inject("fail_after_launch_before_persist")
                self.one.reserve_and_launch(self.request("p1"))
                found = self.tighten(**limits).reserve_and_launch(self.request("p1"))
                self.assertEqual((found.code, found.allocation.state), (None, "active"))
                self.assertEqual(self.provider.provision_calls, 1)
                self.assertBought(1)

    def at_the_last_moment(self, act):
        """A controller during whose launch ``act`` runs between the saved attempt and the call."""

        def checkpoint(boundary):
            if boundary == "fail_after_attempt_before_launch":
                act()
        return self.controller(checkpoint=checkpoint)

    def test_a_policy_change_after_the_attempt_stops_the_call(self):
        self.open()
        stricter = verified(draft(policy_version=2, cost={"max_machine_hours": 7}))
        overtaken = self.at_the_last_moment(lambda: self.store.activate(stricter, WRITER, START))
        decision = overtaken.reserve_and_launch(self.request("p1"))
        self.assertEqual((decision.code, decision.allocation.state), ("config-digest-mismatch", "uncertain"))
        self.assertEqual((self.provider.provision_calls, self.held("lane:studio/A")), (0, 1))

    def test_a_revoked_authority_after_the_attempt_stops_the_call(self):
        self.open()
        writer = self.at_the_last_moment(lambda: setattr(self.authority, "authorizes", lambda query: False))
        self.assertEqual(writer.reserve_and_launch(self.request("p1")).code, "not-authorised")
        self.assertEqual(self.provider.provision_calls, 0)

    def test_a_writer_replaced_after_the_attempt_never_calls_and_its_successor_recovers(self):
        self.open()
        overtaken = self.at_the_last_moment(lambda: self.store.activate(self.config, SUCCESSOR, START))
        decision = overtaken.reserve_and_launch(self.request("p1"))
        self.assertEqual((decision.code, decision.allocation.state), ("writer-fenced", "uncertain"))
        self.assertEqual(self.provider.provision_calls, 0)
        # The fenced writer's launch window does not hold its successor up.
        done = self.controller(writer=SUCCESSOR).reserve_and_launch(self.request("p1")).allocation
        self.assertEqual((done.state, done.provider_token), ("active", decision.allocation.provider_token))
        self.assertEqual(self.provider.provision_calls, 1)
        self.assertBought(1)


class DiskGrowthBudget(Fixture):
    def grow(self, writer, allocation, gib, **changes):
        return writer.reserve_disk_growth(allocation.allocation_id, gib, "good", now=self.clock(), **changes)

    def test_growth_is_charged_before_the_disk_changes(self):
        self.open(draft(cost={"max_storage_gib": 100}))
        held = self.launched("p1")
        growth = self.grow(self.one, held, 50)
        self.assertEqual((growth.target_gib, growth.state), (100, "reserved"))
        self.assertEqual(self.store.allocation(held.allocation_id).storage_gib_reserved, 100)
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "storage-exhausted")
        self.assertRefused("disposition-unverified", self.one.confirm_disk_growth, growth.growth_id)
        self.provider.set_host(held.provider_host_id, storage_gib=100)
        self.assertRefused("disposition-unverified", self.one.cancel_disk_growth, growth.growth_id, "good")
        self.assertEqual(self.one.confirm_disk_growth(growth.growth_id).state, "confirmed")
        self.assertEqual(self.one.confirm_disk_growth(growth.growth_id).state, "confirmed")
        self.assertEqual(self.store.allocation(held.allocation_id).storage_gib_reserved, 100)
        self.assertEqual(self.events(held)[-2:], ["disk_growth_reserved", "disk_growth_confirmed"])
        self.assertBought(1)

    def test_oversized_or_unauthorised_growth_changes_nothing(self):
        self.open(draft(cost={"max_storage_gib": 100}))
        held = self.launched("p1")
        before = self.store.history(held.allocation_id)
        self.assertRefused("storage-exhausted", self.grow, self.one, held, 51)
        self.assertRefused("not-authorised", self.one.reserve_disk_growth, held.allocation_id, 1, "forged")
        for size in (0, -5, True, 1.5):
            with self.assertRaises(QuotaError):
                self.grow(self.one, held, size)
        self.store.activate(self.config, SUCCESSOR, START)
        self.assertRefused("writer-fenced", self.grow, self.one, held, 1)
        self.assertEqual((self.store.allocation(held.allocation_id), self.store.history(held.allocation_id)),
                         (held, before))

    def test_two_growths_race_for_the_last_of_the_budget(self):
        for number in range(6):
            with self.subTest(round=number):
                self.provider = FaultInjectingCountingProvider()
                self.open(draft(cost={"max_storage_gib": 150}), name=f"grow-{number}.db")
                first, second = self.launched("p1"), self.launched("p2", LANE_B)
                results = self.race(lambda: self.grow(self.one, first, 50), lambda: self.grow(self.two, second, 50))
                self.assertEqual(sorted(getattr(r, "code", None) or r.state for r in results),
                                 ["reserved", "storage-exhausted"])
                self.assertEqual(sum(a.storage_gib_reserved for a in self.store.allocations()), 150)

    def test_one_machine_has_one_unsettled_growth_and_a_named_one_replays(self):
        self.open()
        held = self.launched("p1")
        growth = self.grow(self.one, held, 50, growth_id="grow-1")
        self.assertEqual(self.grow(self.two, held, 50, growth_id="grow-1"), growth)
        self.assertRefused("operation-conflict", self.grow, self.two, held, 60, growth_id="grow-1")
        self.assertRefused("growth-pending", self.grow, self.two, held, 50)
        self.assertEqual(self.store.allocation(held.allocation_id).storage_gib_reserved, 100)
        self.assertRefused("not-authorised", self.one.cancel_disk_growth, "grow-1", "forged")
        self.assertEqual(self.one.cancel_disk_growth("grow-1", "good").state, "cancelled")
        self.assertEqual(self.one.cancel_disk_growth("grow-1", "good").state, "cancelled")
        self.assertEqual(self.store.allocation(held.allocation_id).storage_gib_reserved, 50)
        self.assertEqual(self.grow(self.one, held, 10).target_gib, 60)
        self.assertRefused("unknown-growth", self.one.confirm_disk_growth, "nothing")

    def test_a_growth_with_a_lost_reply_stays_charged_until_it_lands(self):
        self.open(draft(cost={"max_storage_gib": 110}))
        held = self.launched("p1")
        growth = self.grow(self.one, held, 50, growth_id="g1")
        self.assertEqual(self.one.mark_disk_growth_submitted("g1", now=self.clock()).state, "submitted")
        # The provider accepted it and the reply was lost: the disk still reads its old size.
        self.assertRefused("disk-growth-uncertain", self.one.cancel_disk_growth, "g1", "good")
        self.assertRefused("disk-growth-uncertain", self.two.mark_disk_growth_submitted, "g1")
        self.assertRefused("disposition-unverified", self.one.confirm_disk_growth, "g1")
        self.assertEqual(self.grow(self.two, held, 50, growth_id="g1"), replace(growth, state="submitted"))
        self.assertRefused("growth-pending", self.grow, self.two, held, 5)
        rival = self.request("p2", LANE_B, ask=replace(ASK, storage_gib=50))
        self.assertEqual(self.two.reserve_and_launch(rival).code, "storage-exhausted")
        self.provider.set_host(held.provider_host_id, storage_gib=100)      # It lands.
        self.assertEqual(self.one.confirm_disk_growth("g1").state, "confirmed")
        self.assertEqual(self.two.reserve_and_launch(rival).code, "storage-exhausted")
        self.assertEqual(self.store.allocation(held.allocation_id).storage_gib_reserved, 100)
        self.assertEqual(self.events(held)[-3:],
                         ["disk_growth_reserved", "disk_growth_submitted", "disk_growth_confirmed"])

    def test_a_positive_rejection_refunds_a_submitted_growth(self):
        self.open()
        held = self.launched("p1")
        self.grow(self.one, held, 50, growth_id="g1")
        self.one.mark_disk_growth_submitted("g1")
        self.assertRefused("not-authorised", self.one.cancel_disk_growth, "g1", "forged",
                           provider_confirmed_not_applied=True)
        self.provider.storage_verified = False
        self.assertRefused("disposition-unverified", self.one.cancel_disk_growth, "g1", "good",
                           provider_confirmed_not_applied=True)
        self.provider.storage_verified = True
        self.assertEqual(self.one.cancel_disk_growth("g1", "good", provider_confirmed_not_applied=True).state,
                         "cancelled")
        self.assertEqual(self.store.allocation(held.allocation_id).storage_gib_reserved, 50)

    def test_an_unsent_growth_is_judged_again_before_it_is_sent(self):
        cases = {
            "storage-exhausted": lambda: draft(policy_version=2, cost={"max_storage_gib": 99}),
            "config-expired": lambda: self.clock.advance(1000 * HOUR),
            "inventory-incomplete": lambda: setattr(self.provider, "inventory_complete", False),
            "starts-paused": lambda: self.store.pause_starts(reason="stop", actor="owner", now=START),
        }
        for code, change in cases.items():
            with self.subTest(code):
                self.setUp()
                self.open()
                held = self.launched("p1")
                self.grow(self.one, held, 50, growth_id="g1")
                tighter, writer = change(), self.two
                if tighter is not None:
                    self.config = verified(tighter)
                    self.store.activate(self.config, WRITER, START)
                    self.assertRefused("config-digest-mismatch", self.grow, self.two, held, 50, growth_id="g1")
                    writer = self.controller()
                self.assertRefused(code, self.grow, writer, held, 50, growth_id="g1")
                self.assertRefused(code, writer.mark_disk_growth_submitted, "g1")
                self.assertEqual(self.store.disk_growth("g1").state, "reserved")
                self.assertEqual(self.store.allocation(held.allocation_id).storage_gib_reserved, 100)

    def test_a_growth_in_flight_at_release_stays_charged_while_the_disk_survives(self):
        for lands in (True, False):
            with self.subTest(lands=lands):
                self.setUp()
                self.open()
                self.provider.surviving_storage_gib = 50
                held = self.launched("p1")
                self.grow(self.one, held, 50, growth_id="g1")
                self.one.mark_disk_growth_submitted("g1")
                self.one.release_host(held.allocation_id, **LEAD)
                released = self.one.confirm_released(held.allocation_id, verified_by_provider=True)
                self.assertEqual((released.freed, released.allocation.retained_storage_gib), (True, 100))
                self.assertEqual(self.one.reconcile_storage(held.allocation_id).retained_storage_gib, 100)
                if lands:
                    self.provider.set_host(held.provider_host_id, storage_gib=100)
                    self.assertEqual(self.one.confirm_disk_growth("g1").state, "confirmed")
                    self.assertEqual(self.store.allocation(held.allocation_id).retained_storage_gib, 100)
                self.provider.set_host(held.provider_host_id, storage_gib=0)
                self.assertEqual(self.one.reconcile_storage(held.allocation_id).retained_storage_gib, 0)
                self.assertEqual(self.store.disk_growth("g1").state, "confirmed" if lands else "closed")

    def test_a_release_closes_an_unsettled_growth(self):
        self.open()
        held = self.launched("p1")
        growth = self.grow(self.one, held, 50)
        self.one.release_host(held.allocation_id, **LEAD)
        self.one.confirm_released(held.allocation_id, verified_by_provider=True)
        self.assertEqual(self.store.disk_growth(growth.growth_id).state, "closed")
        self.assertRefused("wrong-state", self.one.cancel_disk_growth, growth.growth_id, "good")


class Handovers(Fixture):
    def hand(self, allocation, **changes):
        return self.one.record_handover(allocation.allocation_id, **{
            "new_holder": "orla", "authority_token": "good", "appointment_id": "apt-1", "holder_epoch": 3,
            "now": self.clock(), **changes})

    def test_the_holder_changes_and_nothing_else_does(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.clock.advance(60)
        handed = self.hand(held)
        self.assertEqual(handed, replace(held, holder="orla", version=held.version + 1, updated_at=self.clock()))
        self.assertEqual(self.store.allocation(held.allocation_id), handed)
        event = self.store.history(held.allocation_id)[-1]
        self.assertEqual((event.event, event.actor, dict(event.detail)),
                         ("handover", "orla", {"old_holder": "lead", "new_holder": "orla",
                                               "appointment_id": "apt-1", "holder_epoch": 3}))
        self.assertEqual(self.authority.queries[-1].action, "handover")
        self.assertEqual(self.hand(held), handed)       # A replay adds nothing.
        self.assertEqual(self.events(held).count("handover"), 1)
        self.assertEqual(self.provider.provision_calls, 1)
        self.assertBought(1)

    def test_an_unauthorised_fenced_or_late_handover_is_refused(self):
        self.open()
        held = self.launched("p1")
        self.assertRefused("not-authorised", self.hand, held, authority_token="forged")
        self.assertEqual(self.store.allocation(held.allocation_id), held)
        self.one.release_host(held.allocation_id, **LEAD)
        self.one.confirm_released(held.allocation_id, verified_by_provider=True)
        self.assertRefused("wrong-state", self.hand, held)
        self.assertEqual(self.store.allocation(held.allocation_id).holder, "lead")
        self.store.activate(self.config, SUCCESSOR, START)
        self.assertRefused("writer-fenced", self.hand, held)

    def test_a_handover_during_a_launch_does_not_strand_it(self):
        self.open()
        buy = self.provider.provision

        def handed_while_rejecting(**call):
            self.hand(self.store.allocations()[0])
            return buy(**call)

        self.provider.provision = handed_while_rejecting
        self.provider.inject("reject_launch")
        decision = self.one.reserve_and_launch(self.request("p1"))
        self.assertEqual((decision.outcome, decision.allocation.holder), ("launch_failed", "orla"))
        self.assertEqual(self.held("lane:studio/A"), 0)


class FaultsAtEveryBoundary(Fixture):
    CRASHES = {     # boundary: (state left behind, provider calls before the retry)
        "fail_before_reserve_write": (None, 0),
        "fail_after_reserve_before_launch": ("reserved", 0),
        "fail_after_attempt_before_launch": ("uncertain", 0),
        "fail_during_confirm_write": ("uncertain", 1),
    }

    def test_a_crash_at_any_launch_boundary_costs_at_most_one_machine(self):
        for boundary, (state, calls) in self.CRASHES.items():
            with self.subTest(boundary):
                self.setUp()
                self.open(draft(a=1))
                self.provider.inject(boundary)
                with self.assertRaises(InjectedCrash):
                    self.one.reserve_and_launch(self.request("p1"))
                left = self.store.allocations()
                self.assertEqual([a.state for a in left], [state] if state else [])
                self.assertEqual(self.provider.provision_calls, calls)
                self.assertBought(calls)
                if state:       # Whatever was written still blocks the slot.
                    self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "ceiling-reached")

                self.clock.advance(LAUNCH_WINDOW_SECONDS)
                done = self.two.reserve_and_launch(self.request("p1")).allocation
                self.assertEqual(done.state, "active")
                self.assertEqual(self.provider.provision_calls, 1)
                self.assertBought(1)
                if state:
                    self.assertEqual(done.provider_token, left[0].provider_token)
                self.assertEqual(self.events(done).count("launch_confirmed"), 1)

    def test_nobody_repeats_a_launch_that_may_be_in_flight(self):
        self.open()
        self.provider.inject("fail_after_attempt_before_launch")
        with self.assertRaises(InjectedCrash):
            self.one.reserve_and_launch(self.request("p1"))
        self.clock.advance(LAUNCH_WINDOW_SECONDS - 1)
        self.assertEqual(self.two.reserve_and_launch(self.request("p1")).allocation.state, "uncertain")
        self.assertEqual(self.provider.provision_calls, 0)

    def test_a_definite_rejection_returns_the_slot_but_a_later_one_does_not(self):
        self.open(draft(a=1))
        self.provider.inject("reject_launch")
        self.assertEqual(self.one.reserve_and_launch(self.request("p1")).outcome, "launch_failed")
        self.assertEqual(self.held("lane:studio/A"), 0)
        self.provider.inject("lost_before_launch")
        self.one.reserve_and_launch(self.request("p2"))
        self.provider.inject("reject_launch")
        self.assertEqual(self.one.reserve_and_launch(self.request("p2")).allocation.state, "uncertain")
        self.assertEqual(self.held("lane:studio/A"), 1)

    def test_a_crash_during_release_frees_the_slot_on_the_retry_only(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.one.release_host(held.allocation_id, **LEAD)
        self.provider.inject("fail_during_release_write")
        with self.assertRaises(InjectedCrash):
            self.one.confirm_released(held.allocation_id, verified_by_provider=True)
        self.assertEqual(self.store.allocation(held.allocation_id).state, "draining")
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "ceiling-reached")
        results = self.race(*[
            lambda writer=writer: writer.confirm_released(held.allocation_id, verified_by_provider=True)
            for writer in (self.one, self.two)])
        self.assertEqual(sorted(result.freed for result in results), [False, True])
        self.assertEqual(self.events(held).count("release"), 1)
        self.assertBought(1)

    def test_a_crash_during_transfer_changes_neither_side(self):
        self.open()
        held = self.launched("p1")
        self.provider.inject("fail_during_transfer_write")
        with self.assertRaises(InjectedCrash):
            self.one.transfer_allocation(self.transfer(held))
        self.assertEqual(self.store.allocation(held.allocation_id), held)
        self.assertEqual((self.held("lane:studio/A"), self.held("lane:studio/B")), (1, 0))
        self.assertTrue(self.two.transfer_allocation(self.transfer(held)).committed)
        self.assertBought(1)

    def test_a_watcher_can_settle_an_uncertain_launch_without_buying(self):
        self.open()
        for run, fault, settled in (("p1", "fail_after_launch_before_persist", "active"),
                                    ("p2", "lost_before_launch", "uncertain")):
            self.provider.inject(fault)
            lost = self.one.reserve_and_launch(self.request(run)).allocation
            self.assertEqual((lost.state, self.two.recover(lost.allocation_id).state), ("uncertain", settled))
        self.assertEqual(self.provider.provision_calls, 2)
        self.assertBought(1)


class SlotsReturnOnEvidence(Fixture):
    def test_a_stopped_machine_keeps_its_slot(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.assertRefused("disposition-unverified", self.one.mark_stopped, held.allocation_id)
        self.one.stop_host(held.allocation_id, **LEAD)
        self.assertEqual(self.one.mark_stopped(held.allocation_id).state, "stopped_assigned")
        self.clock.advance(9 * HOUR)
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "ceiling-reached")
        self.assertRefused("disposition-unverified", self.one.confirm_released, held.allocation_id,
                           verified_by_provider=True)
        self.assertEqual((self.provider.stop_calls, self.provider.release_calls), (1, 0))

    def test_the_callers_word_is_not_evidence(self):
        self.open()
        held = self.launched("p1")
        for state in ("running", "stopped", "shutting-down"):
            self.provider.set_host(held.provider_host_id, state=state)
            for claim in (True, False):
                self.assertRefused("disposition-unverified", self.one.confirm_released, held.allocation_id,
                                   verified_by_provider=claim)
        self.assertEqual(self.held("lane:studio/A"), 1)

    def test_history_and_surviving_storage_outlive_the_machine(self):
        self.open(draft(a=1, cost={"max_storage_gib": 100}))
        self.provider.surviving_storage_gib = 30
        held = self.launched("p1")
        self.one.release_host(held.allocation_id, **LEAD)
        self.clock.advance(HOUR)
        self.one.confirm_released(held.allocation_id, verified_by_provider=True)
        self.assertEqual(self.store.allocation(held.allocation_id).retained_storage_gib, 30)
        big = self.request("p2", ask=replace(ASK, storage_gib=71))
        self.assertEqual(self.two.reserve_and_launch(big).code, "storage-exhausted")

        self.provider.set_host(held.provider_host_id, storage_gib=0)
        self.provider.storage_verified = False
        self.assertRefused("disposition-unverified", self.one.reconcile_storage, held.allocation_id)
        self.provider.storage_verified = True
        self.assertEqual(self.one.reconcile_storage(held.allocation_id).retained_storage_gib, 0)
        self.assertEqual(self.two.reserve_and_launch(big).outcome, "granted")

        self.assertEqual(self.events(held), ["reserve", "launch_attempt", "launch_confirmed",
                                             "release_requested", "release", "storage_reconciled"])
        self.assertEqual({e.provider_token for e in self.store.history(held.allocation_id)},
                         {held.provider_token})
        with sqlite3.connect(self.store.path) as db:
            for statement in ("DELETE FROM provider_history", "UPDATE provider_history SET actor = 'x'",
                              "DELETE FROM reservations"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(statement)
        db.close()

    def test_unreadable_storage_is_charged_in_full(self):
        self.open()
        held = self.launched("p1")
        self.one.release_host(held.allocation_id, **LEAD)
        self.provider.storage_verified = False
        released = self.one.confirm_released(held.allocation_id, verified_by_provider=True)
        self.assertTrue(released.freed)
        self.assertEqual(released.allocation.retained_storage_gib, 50)

    def test_a_grown_disk_raises_the_charge_and_never_lowers_it(self):
        self.open()
        held = self.launched("p1")
        for observed, charged in ((100, 100), (20, 100)):
            self.provider.set_host(held.provider_host_id, storage_gib=observed)
            self.assertEqual(self.one.reconcile_storage(held.allocation_id).storage_gib_reserved, charged)

    def test_hours_settle_to_time_held_only_once_the_hardware_is_gone(self):
        self.open(draft(cost={"max_machine_hours": 15}))
        held = self.launched("p1")
        self.clock.advance(7 * HOUR)
        self.provider.set_host(held.provider_host_id, state="pooled")
        self.one.confirm_released(held.allocation_id, verified_by_provider=True)
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "machine-hours-exhausted")
        self.provider.set_host(held.provider_host_id, state="terminated", storage_gib=0)
        self.one.reconcile_storage(held.allocation_id)
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).outcome, "granted")

    def test_an_unlaunched_reservation_can_be_withdrawn_and_an_attempted_one_cannot(self):
        self.open(draft(a=1))
        self.provider.inject("fail_after_reserve_before_launch")
        with self.assertRaises(InjectedCrash):
            self.one.reserve_and_launch(self.request("p1"))
        stuck = self.store.allocations()[0]
        self.assertEqual(self.one.cancel_before_launch(stuck.allocation_id, **LEAD).state,
                         "cancelled_before_launch")
        self.provider.inject("lost_before_launch")
        attempted = self.one.reserve_and_launch(self.request("p2")).allocation
        self.assertRefused("wrong-state", self.one.cancel_before_launch, attempted.allocation_id, **LEAD)

    def test_host_operations_need_authority(self):
        self.open()
        held = self.launched("p1")
        for operation in (self.one.stop_host, self.one.release_host, self.one.cancel_before_launch):
            for token in ("", "forged"):
                self.assertRefused("not-authorised", operation, held.allocation_id, actor="lead",
                                   authority_token=token)
        self.assertEqual((self.provider.stop_calls, self.provider.release_calls), (0, 0))
        refused = self.one.reserve_and_launch(self.request("p2", authority_token="forged"))
        self.assertEqual((refused.outcome, refused.code), ("refused", "not-authorised"))
        self.assertNotIn("good", repr(self.request("p1")) + repr(self.transfer(held))
                         + repr(self.authority.queries))


class Transfers(Fixture):
    def test_the_donor_waits_for_a_verified_return(self):
        self.open(draft(a=1, b=1))
        held = self.launched("p1")
        result = self.one.transfer_allocation(self.transfer(held))
        moved = result.allocation
        self.assertTrue(result.committed)
        self.assertEqual((moved.scope, moved.holder, moved.donor_scope, moved.donor_returned),
                         (LANE_B, "orchestrator-b", LANE_A, False))
        self.assertEqual((moved.provider_token, moved.provider_host_id),
                         (held.provider_token, held.provider_host_id))
        # Both lanes are full; the shared release counts the one machine once.
        self.assertEqual([self.held(key) for key in ("lane:studio/A", "lane:studio/B", "release:studio/r1")],
                         [1, 1, 1])
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).limiting_scope, "lane:studio/A")
        self.assertRefused("disposition-unverified", self.one.confirm_donor_returned, held.allocation_id)
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).code, "ceiling-reached")

        self.authority.ended.add((held.allocation_id, "lane:studio/A"))
        self.assertTrue(self.one.confirm_donor_returned(held.allocation_id).donor_returned)
        self.assertEqual(self.one.confirm_donor_returned(held.allocation_id).version, moved.version + 1)
        self.assertEqual(self.two.reserve_and_launch(self.request("p2")).outcome, "granted")
        self.assertEqual(self.two.reserve_and_launch(self.request("p3", LANE_B)).limiting_scope, "lane:studio/B")
        self.assertEqual(self.events(held)[-3:], ["transfer_attempt", "transfer_committed", "donor_returned"])

    def test_a_full_destination_changes_neither_side(self):
        self.open(draft(a=2, b=1))
        held, incumbent = self.launched("p1"), self.launched("p2", LANE_B)
        before = self.store.allocations()
        result = self.one.transfer_allocation(self.transfer(held))
        self.assertEqual((result.committed, result.code, result.limiting_scope),
                         (False, "ceiling-reached", "lane:studio/B"))
        self.assertEqual(self.store.allocations(), before)
        self.assertEqual(self.events(held)[-2:], ["transfer_attempt", "transfer_rejected"])
        self.assertEqual(self.store.history(held.allocation_id)[-1].detail["code"], "ceiling-reached")
        self.assertNotIn("transfer_rejected", self.events(incumbent))
        self.assertBought(2)

    def test_a_full_parent_on_the_destination_path_also_refuses(self):
        config = draft(a=2)
        self.open(replace(config, ceilings={**config.ceilings, "release:studio/r2": 1, "lane:studio/C": 2}))
        other = ScopePath("acme", "studio", "r2", "C")
        held = self.launched("p1")
        self.launched("p2", other)
        result = self.one.transfer_allocation(self.transfer(held, other))
        self.assertEqual((result.code, result.limiting_scope), ("ceiling-reached", "release:studio/r2"))
        self.assertEqual(self.store.allocation(held.allocation_id), held)

    def test_a_transfer_inside_a_full_shared_parent_needs_no_extra_slot(self):
        self.open(draft(release=1))
        self.assertTrue(self.one.transfer_allocation(self.transfer(self.launched("p1"))).committed)

    def test_two_transfers_race_for_the_last_destination_slot(self):
        for number in range(6):
            with self.subTest(round=number):
                self.provider = FaultInjectingCountingProvider()
                self.open(draft(a=2, b=1), name=f"move-{number}.db")
                first, second = self.launched("p1"), self.launched("p2")
                results = self.race(
                    lambda: self.one.transfer_allocation(self.transfer(first)),
                    lambda: self.two.transfer_allocation(self.transfer(second, operation_id="move-2")))
                self.assertEqual(sorted(r.committed for r in results), [False, True])
                self.assertEqual(self.held("lane:studio/B"), 1)

    def test_a_transfer_replays_and_a_stale_or_unauthorised_one_is_recorded_and_refused(self):
        self.open()
        held = self.launched("p1")
        move = self.transfer(held)
        for code, bad in {
            "not-authorised": replace(move, authority_token="forged"),
            "version-conflict": replace(move, expected_version=held.version - 1),
            "scope-moved": replace(move, donor_scope=LANE_B, target_scope=LANE_A),
            "transfer-no-change": replace(move, target_scope=LANE_A),
            "missing-ceiling": replace(move, target_scope=replace(LANE_B, lane="Z")),
            "scope-incomplete": replace(move, target_scope=ScopePath("acme", "studio", None, "B")),
        }.items():
            with self.subTest(code):
                self.assertEqual(self.one.transfer_allocation(bad).code, code)
                self.assertEqual(self.store.allocation(held.allocation_id), held)
        first = self.one.transfer_allocation(move)
        self.assertEqual(self.two.transfer_allocation(move), first)
        self.assertEqual(self.events(held).count("transfer_committed"), 1)
        query = self.authority.queries[-1]
        self.assertEqual((query.action, query.donor_scope, query.scope), ("transfer", LANE_A, LANE_B))
        # The old scope's delayed request cannot revive or duplicate the machine.
        self.assertEqual(self.one.reserve_and_launch(self.request("p1")).code, "scope-moved")
        self.assertEqual(self.one.transfer_allocation(self.transfer(
            first.allocation, LANE_A, operation_id="move-2")).code, "donor-return-pending")

    def test_an_unsettled_or_draining_machine_cannot_move(self):
        self.open()
        self.provider.inject("lost_before_launch")
        uncertain = self.one.reserve_and_launch(self.request("p1")).allocation
        self.assertEqual(self.one.transfer_allocation(self.transfer(uncertain)).code, "operation-pending")
        draining = self.one.release_host(self.launched("p2").allocation_id, **LEAD)
        self.assertEqual(self.one.transfer_allocation(self.transfer(draining)).code, "wrong-state")

    def test_a_verified_release_returns_the_donors_slot_too(self):
        self.open(draft(a=1, b=1))
        held = self.launched("p1")
        self.one.transfer_allocation(self.transfer(held))
        self.one.release_host(held.allocation_id, **LEAD)
        self.one.confirm_released(held.allocation_id, verified_by_provider=True)
        for run, scope in (("p2", LANE_A), ("p3", LANE_B)):
            self.assertEqual(self.two.reserve_and_launch(self.request(run, scope)).outcome, "granted")


class ProtectedConfiguration(Fixture):
    def install(self, config, *, mode=0o400):
        path = self.root / "fleet-quota.json"
        path.write_bytes(config.to_bytes())
        path.chmod(mode)
        return path

    def load(self, path, config, **options):
        return ProtectedFleetConfig.load(path, digest_of(config), **{
            "agent_roots": [self.root / "workspace"], "now": START, **options})

    def test_a_live_provider_is_refused_by_default(self):
        class LiveProvider(FaultInjectingCountingProvider):
            fixture = False

        class Undeclared(FaultInjectingCountingProvider):
            fixture = None

        self.open()
        self.assertFalse(self.config.production_enabled)
        document = json.loads(draft().to_bytes())
        del document["production_enabled"]
        raw = json.dumps(document).encode()
        silent = ProtectedFleetConfig.verify(raw, hashlib.sha256(raw).hexdigest(), now=START)
        for config in (self.config, silent):
            for provider in (LiveProvider(), Undeclared()):
                self.assertRefused("production-disabled", self.controller, config=config, provider=provider)
                self.assertEqual(provider.provision_calls, 0)

        # Enabling it in memory is not enough: it must come from the protected file.
        enabled = draft(production_enabled=True)
        self.assertRefused("config-unverified", self.controller, config=verified(enabled),
                           provider=LiveProvider())
        self.controller(config=self.load(self.install(enabled), enabled), provider=LiveProvider())

    def test_only_the_approved_document_loads(self):
        config = draft()
        path = self.install(config)
        self.assertEqual(self.load(path, config).source_path, os.path.realpath(path))
        self.assertRefused("config-digest-mismatch", self.load, path, draft(a=99))
        self.assertRefused("config-unverified", ProtectedFleetConfig.verify, config.to_bytes(), "", now=START)
        self.assertRefused("config-unverified", self.controller_for_draft)

    def controller_for_draft(self):
        self.open()
        self.controller(config=draft())

    def test_an_expired_document_loads_for_cleanup_only(self):
        self.open(draft(a=1))
        held = self.launched("p1")
        self.clock.advance(1000 * HOUR)
        self.assertRefused("config-expired", verified, draft(a=1), now=self.clock())
        self.assertEqual(self.one.reserve_and_launch(self.request("p2", LANE_B)).code, "config-expired")
        janitor = self.controller(config=verified(draft(a=1), now=self.clock(), cleanup_only=True))
        self.assertEqual(janitor.reserve_and_launch(self.request("p2", LANE_B)).code, "starts-paused")
        janitor.release_host(held.allocation_id, **LEAD)
        self.assertTrue(janitor.confirm_released(held.allocation_id, verified_by_provider=True).freed)

    def test_a_file_an_agent_could_change_is_refused(self):
        config = draft()
        for mode in (0o600, 0o420, 0o402):
            with self.subTest(mode=oct(mode)):
                path = self.install(config, mode=mode)
                self.assertRefused("config-agent-writable", self.load, path, config)
                path.unlink()
        path = self.install(config)
        self.assertRefused("config-agent-writable", self.load, path, config, agent_roots=[self.root])
        self.assertRefused("config-unverified", self.load, path, config, agent_roots=[])
        link = self.root / "link.json"
        link.symlink_to(path)
        self.assertRefused("config-unverified", self.load, link, config)
        self.root.chmod(0o777)
        self.addCleanup(self.root.chmod, 0o700)
        self.assertRefused("config-agent-writable", self.load, path, config)

    def test_malformed_documents_are_errors(self):
        good = json.loads(draft().to_bytes())
        for change in ({"ceilings": {"lane:A": 1}}, {"ceilings": {"lane:studio/A": -1}},
                       {"production_enabled": 1}, {"surprise": 1}, {"schema": 2},
                       {"allowed_host_classes": ["large"]}, {"allowed_host_classes": []}):
            raw = json.dumps({**good, **change}).encode()
            with self.subTest(change), self.assertRaises(QuotaError) as caught:
                ProtectedFleetConfig.verify(raw, hashlib.sha256(raw).hexdigest(), now=START)
            self.assertEqual(caught.exception.code, "invalid-config")
        raw = draft().to_bytes().replace(b'"policy_version":1', b'"policy_version":1,"policy_version":9')
        with self.assertRaises(QuotaError):
            ProtectedFleetConfig.verify(raw, hashlib.sha256(raw).hexdigest(), now=START)

    def test_requests_outside_the_bounds_are_refused_before_any_write(self):
        self.open(draft(b=0))
        for code, request in {
            "host-class-not-allowed": self.request("p", ask=replace(ASK, host_class="huge")),
            "lease-too-long": self.request("p", ask=replace(ASK, lease_seconds=3 * HOUR)),
            "lifetime-too-long": self.request("p", ask=replace(ASK, lifetime_seconds=9 * HOUR)),
            "zero-ceiling": self.request("p", LANE_B),
            "missing-ceiling": self.request("p", replace(LANE_A, lane="Z")),
            "scope-incomplete": self.request("p", ScopePath("acme", "studio", None, "A")),
        }.items():
            with self.subTest(code):
                self.assertEqual(self.one.reserve_and_launch(request).code, code)
        self.provider.inventory_complete = False
        self.assertEqual(self.one.reserve_and_launch(self.request("p")).code, "inventory-incomplete")
        self.assertEqual((self.store.allocations(), self.provider.provision_calls), ((), 0))


class OneProtectedWriter(Fixture):
    def test_controllers_cannot_decide_under_different_ceilings(self):
        self.open(draft(a=1))
        self.launched("p1")
        generous = verified(draft(a=9, policy_version=2))
        self.assertEqual(self.controller(config=generous).reserve_and_launch(self.request("p2")).code,
                         "config-digest-mismatch")
        self.store.activate(generous, WRITER, START)
        self.assertEqual(self.one.reserve_and_launch(self.request("p2")).code, "config-digest-mismatch")
        self.assertEqual(self.controller(config=generous).reserve_and_launch(self.request("p2")).outcome,
                         "granted")
        self.assertRefused("stale-config", self.store.activate, self.config, WRITER, START)

    def test_a_replaced_writer_is_fenced_even_with_a_launch_in_flight(self):
        self.open()
        buy = self.provider.provision

        def replaced_while_buying(**call):
            host = buy(**call)
            self.store.activate(self.config, SUCCESSOR, START)
            return host

        self.provider.provision = replaced_while_buying
        overtaken = self.one.reserve_and_launch(self.request("p1"))
        self.assertEqual((overtaken.code, overtaken.allocation.state), ("writer-fenced", "uncertain"))
        self.assertEqual(self.one.reserve_and_launch(self.request("p2")).code, "writer-fenced")
        held = self.controller(writer=SUCCESSOR).reserve_and_launch(self.request("p1")).allocation
        self.assertEqual(held.state, "active")
        self.assertBought(1)

    def test_a_legacy_writer_cannot_take_the_lease_or_return_after_fencing(self):
        self.open()
        legacy = WriterIdentity("fleet-baseline-controller", 7)
        self.assertEqual(self.controller(writer=legacy).reserve_and_launch(self.request("p1")).code,
                         "writer-fenced")
        self.store.fence(legacy, "archived", START)
        self.assertRefused("writer-fenced", self.store.activate, self.config, legacy, START)
        self.store.fence(WRITER, "emergency stop", START)
        self.assertEqual(self.one.reserve_and_launch(self.request("p1")).code, "writer-fenced")
        self.assertBought(0)

    def test_a_missing_or_foreign_store_is_never_an_empty_one(self):
        self.open()
        foreign = self.root / "foreign.db"
        foreign.touch()
        for path in (self.root / "missing.db", foreign):
            with self.assertRaises(QuotaError) as caught:
                self.controller(store=FleetQuotaStore(path)).reserve_and_launch(self.request("p1"))
            self.assertEqual(caught.exception.code, "store-unusable")
        self.assertFalse((self.root / "missing.db").exists())
        with self.assertRaises(QuotaError):
            FleetQuotaStore.provision(self.store.path, self.config, WRITER, START)


class DeployedInterfaces(unittest.TestCase):
    """Read-only checks against the files Fleet Operations owns."""

    def test_the_four_task_operations_keep_their_signatures(self):
        self.assertEqual(AW3_CALLS, ("run_task", "describe_tasks", "list_tasks", "stop_task"))
        expected = {
            Ec2TaskDriverTransport: {
                "run_task": ["cluster", "task_definition", "client_token", "count", "launch_type",
                             "started_by", "tags", "overrides"],
                "describe_tasks": ["cluster", "tasks"],
                "list_tasks": ["cluster", "started_by", "next_token", "max_results"],
                "stop_task": ["cluster", "task", "reason"]},
            TaskDriver: {"launch": ["intent"], "inspect": ["operation_id"],
                         "drain": ["operation_id", "checkpoint_ref"]},
        }
        for owner, methods in expected.items():
            for name, parameters in methods.items():
                with self.subTest(f"{owner.__name__}.{name}"):
                    self.assertEqual(list(inspect.signature(getattr(owner, name)).parameters)[1:], parameters)
        public = {name for name in vars(Ec2TaskDriverTransport) if not name.startswith("_")}
        self.assertEqual(public, set(AW3_CALLS))

    def test_the_adapter_mapping_names_real_host_operations_and_covers_the_port(self):
        spec = Ec2TransportAdapterSpec()
        self.assertEqual([m.port_method for m in spec.mappings],
                         ["provision", "describe_by_token", "list_inventory", "stop_host", "release_host",
                          "reconcile_storage"])
        self.assertEqual(spec.transport, f"{Ec2FleetTransport.__module__}.{Ec2FleetTransport.__name__}")
        for mapping in spec.mappings:
            if mapping.transport_method is not None:
                self.assertTrue(callable(getattr(Ec2FleetTransport, mapping.transport_method)))
                self.assertNotIn(mapping.transport_method, AW3_CALLS)


if __name__ == "__main__":
    unittest.main()
