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
import unittest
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
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    ProtectedFleetConfig,
    WriterIdentity,
)
from otto.hosts.worker_limits import LimitRequest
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
LANE_A2 = ScopePath("acme", "studio", "r2", "A")
LANE_B2 = ScopePath("acme", "studio", "r2", "B")
WRITER = WriterIdentity("fleet-quota-writer", 1)
ENROLLED = perms.PACKAGED_PERMISSIONS_TOML + "".join(
    f'\n[[rules]]\nid = "{role}-allocate"\nactor = "{role}"\naction = "fleet.lifecycle"\n'
    'decision = "go"\nnotify = "daily_flag"\n' for role in ("lead", "orchestrator"))


def trusted(text=ENROLLED):
    return qa.TrustedLedger(perms.parse_source(text), commit=COMMIT, source="enrolled", path=".otto/permissions.toml")


def draft(**ceilings):
    table = {"portfolio:acme": 40, "workspace:studio": 8, "release:studio/r1": 8, "release:studio/r2": 8,
             "lane:studio/A": 4, "lane:studio/B": 4, **ceilings}
    return ProtectedFleetConfig(policy_version=1, expires_at=START + 1000 * HOUR, ceilings=table,
                                cost_bounds=COST, allowed_host_classes=("medium",))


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
    """Delivers nothing anywhere; records what it was handed and can be told to fail."""

    def __init__(self):
        self.payloads, self.failures = [], 0

    def deliver(self, payload):
        if self.failures:
            self.failures -= 1
            raise ConnectionError("injected: host unreachable")
        self.payloads.append(payload)
        return f"delivery-{len(self.payloads)}"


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


class Fixture(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state_dir, self.workspace_root = self.root / "state", str(self.root / "workspace")
        self.clock, self.provider = ControlledClock(START), FaultInjectingCountingProvider()
        self.transport, self.publisher = Transport(), Publisher()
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

    def session(self, *, ledger=None, pin=COMMIT):
        """One isolated session: its own state handles, authority, writer and coordinator."""

        state = LaunchState(self.state_dir, "studio")
        authority = LaunchAppointmentAuthority(state=state, portfolio="acme", trusted=ledger or trusted(),
                                               pinned_commit=pin, clock=self.clock)
        fleet = FleetQuotaWriter(config=self.config, store=FleetQuotaStore(self.store.path), provider=self.provider,
                                 authority=authority, writer=WRITER, clock=self.clock,
                                 checkpoint=self.provider.checkpoint)
        coordinator = QuotaLaunchCoordinator(
            state=state, authority=authority, fleet=fleet, store=FleetQuotaStore(self.store.path),
            transport=self.transport, publisher=self.publisher, clock=self.clock,
            workspace_root=self.workspace_root)
        return SimpleNamespace(state=state, authority=authority, fleet=fleet, coordinator=coordinator)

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


if __name__ == "__main__":
    unittest.main()
