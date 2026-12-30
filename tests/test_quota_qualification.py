"""MQ-7 focused proof: the paid pilot stays shut until four gates open, and the whole path is rehearsed offline.

Real parts: the appointment and custody stores, the MQ-2 resolver over a parsed permission ledger, the MQ-3
SQLite Fleet store and writer, the MQ-4 launch coordinator, the MQ-5 host-mutation gate, drain, retirement and
cleanup watcher, and the MQ-6 register publisher.  Fixtures: one counting provider, the fixture Hub, a task
adapter, a transport, a board and a controlled clock.  No test can reach AWS or GitHub, and every number is an
illustrative fixture, never an approved limit.
"""

import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.bootstrap.quota_launch import HolderClaim
from otto.bootstrap.quota_qualification import (
    FIXTURE_DESTINATION,
    GATE_NAMES,
    ILLUSTRATIVE_DECISION,
    LEGACY_WRITERS,
    HubApproval,
    LiveGateClosed,
    LivePilotGates,
    MigrationReport,
    OfflineOnly,
    OfflineStack,
    ReviewDisposition,
    RolloutApproval,
    check_live_pilot_gates,
    fence_legacy_writers,
    reconcile_migration_state,
    rehearse_lead_qualification,
    rehearse_safe_rollback,
    require_live_pilot_gates,
)
from otto.core.machine_quotas import DemandKey, QuotaError
from otto.hosts.fleet_quota_writer import (
    Ec2TransportAdapterSpec,
    FleetQuotaRefused,
    FleetRequest,
    ProtectedFleetConfig,
)
from otto.hosts.quota_recovery import HostOwnershipClass, Mutation
from otto.hosts.quota_register import assert_redacted
from otto.hosts.worker_limits import LimitRequest
from otto.runtime.launch import active_holder, slot_key

CANDIDATE = "d5501b75" + "0" * 32
OWNER_LINK = "https://github.com/banodoco/otto/issues/174#issuecomment-1"
STANDALONE = ("standalone-token-0001", "medium", 3600, {"storage_gib": "20"})


def approved_review(**changes):
    return ReviewDisposition(**{"reviewed_candidate": CANDIDATE, "outcome": "accept", "recorded_in": OWNER_LINK,
                                "decided_by": "independent-reviewer", **changes})


def approved_decision(**changes):
    return replace(ILLUSTRATIVE_DECISION, **{"decided_by": "owner", "recorded_in": OWNER_LINK, **changes})


def approved_hub(**changes):
    return HubApproval(**{"destination": FIXTURE_DESTINATION, "approved_by": FIXTURE_DESTINATION.hub_owner,
                          "recorded_in": OWNER_LINK, **changes})


def approved_rollout(**changes):
    fields = {name: f"receipt:{name}" for name in (
        "ap_d2_receipt", "fleet_422_receipt", "live_adapter_ref", "distributed_store_ref", "iam_writer_fencing_ref",
        "p4_rs4_ref", "p4_p4_6_ref")}
    return RolloutApproval(**{**fields, "adapter_gaps_closed": tuple(
        gap.port_method for gap in Ec2TransportAdapterSpec().gaps), **changes})


def approved_gates(**changes):
    return LivePilotGates(**{
        "r_review_disposition": approved_review(), "mq_d2_decision": approved_decision(),
        "hub_owner_approval": approved_hub(), "ap_and_fleet_rollout": approved_rollout(), **changes})


class Fixture(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.stack = OfflineStack(Path(temporary.name))
        self.provider = self.stack.provider

    def standalone(self):
        """A machine bought before Fleet held the lease: the provider shows it, Fleet never made it."""

        return self.provider.provision(*STANDALONE).host_id

    def counters(self):
        p = self.provider
        return (p.provision_calls, p.purchases, p.charges, p.stop_calls, p.release_calls)

    def lead_claim(self):
        held = active_holder(self.stack.state.custody, slot_key("studio", "lead", "r1"))
        return HolderClaim(held["claimant"], held["appointment_id"], int(held["epoch"]))


# --------------------------------------------------------------------------- #
# 1. The four live-pilot gates
# --------------------------------------------------------------------------- #

class LivePilotGateTests(unittest.TestCase):
    def test_nothing_recorded_means_all_four_gates_are_open_to_closure(self):
        report = check_live_pilot_gates()
        self.assertFalse(report.open)
        self.assertEqual(report.missing, GATE_NAMES)
        self.assertEqual(GATE_NAMES, ("r_review_disposition", "mq_d2_decision", "hub_owner_approval",
                                      "ap_and_fleet_rollout"))
        for name in GATE_NAMES:
            self.assertEqual(report.problems_of(name), ("not recorded",))
        with self.assertRaises(LiveGateClosed) as caught:
            require_live_pilot_gates(LivePilotGates())
        self.assertEqual(caught.exception.code, "live-gates-closed")
        for name in GATE_NAMES:
            self.assertIn(name, caught.exception.detail)

    def test_the_illustrative_numbers_never_open_the_decision_gate(self):
        self.assertIsNone(ILLUSTRATIVE_DECISION.decided_by)
        report = check_live_pilot_gates(approved_gates(mq_d2_decision=ILLUSTRATIVE_DECISION), candidate=CANDIDATE)
        self.assertEqual(report.missing, ("mq_d2_decision",))
        self.assertTrue(any("not decided by the owner" in p for p in report.problems_of("mq_d2_decision")))

    def test_every_gate_alone_keeps_the_pilot_shut(self):
        self.assertTrue(check_live_pilot_gates(approved_gates(), candidate=CANDIDATE).open)
        require_live_pilot_gates(approved_gates(), candidate=CANDIDATE)
        for name in GATE_NAMES:
            with self.subTest(missing=name):
                gates = approved_gates(**{name: None})
                report = check_live_pilot_gates(gates, candidate=CANDIDATE)
                self.assertFalse(report.open)
                self.assertEqual(report.missing, (name,))
                with self.assertRaises(LiveGateClosed) as caught:
                    require_live_pilot_gates(gates, candidate=CANDIDATE)
                self.assertIn(name, caught.exception.detail)
                for other in GATE_NAMES:
                    if other != name:
                        self.assertNotIn(other, caught.exception.detail)

    def test_a_record_of_the_wrong_kind_is_not_an_approval(self):
        for name in GATE_NAMES:
            with self.subTest(gate=name):
                report = check_live_pilot_gates(approved_gates(**{name: "approved"}), candidate=CANDIDATE)
                self.assertEqual(report.missing, (name,))

    def test_the_review_disposition_must_clear_the_hold_on_the_exact_candidate(self):
        cases = {
            "a hold": approved_review(outcome="hold"),
            "a round that was only requested": approved_review(outcome="re-review"),
            "an open blocking finding": approved_review(open_blocking_findings=1),
            "a short commit": approved_review(reviewed_candidate=CANDIDATE[:8]),
            "an uppercase commit": approved_review(reviewed_candidate=CANDIDATE.upper()),
            "a padded commit": approved_review(reviewed_candidate=CANDIDATE + " "),
            "no recorded link": approved_review(recorded_in=""),
            "no named decider": approved_review(decided_by=None),
        }
        for label, review in cases.items():
            with self.subTest(label):
                self.assertEqual(check_live_pilot_gates(approved_gates(r_review_disposition=review),
                                                        candidate=CANDIDATE).missing, ("r_review_disposition",))
        for outcome in ("accept", "owner-amendment", "orchestrator-ruling"):
            with self.subTest(outcome=outcome):
                self.assertTrue(check_live_pilot_gates(
                    approved_gates(r_review_disposition=approved_review(outcome=outcome)), candidate=CANDIDATE).open)
        stale = check_live_pilot_gates(approved_gates(), candidate="808e7b88" + "0" * 32)
        self.assertEqual(stale.missing, ("r_review_disposition",))
        self.assertTrue(any("not the candidate" in p for p in stale.problems_of("r_review_disposition")))
        self.assertTrue(check_live_pilot_gates(approved_gates(), candidate=CANDIDATE).open)

    def test_the_live_gate_needs_the_exact_full_candidate_commit(self):
        """No prefix, omission, case change or extra text stands in for the one reviewed 40-character SHA."""

        other = "e6612c86" + "0" * 32
        cases = {
            "an omitted candidate": None,
            "an empty candidate": "",
            "a one-character prefix": "d",
            "a seven-character prefix": CANDIDATE[:7],
            "a twelve-character prefix": CANDIDATE[:12],
            "the reviewed commit with extra text": CANDIDATE + "extra",
            "the reviewed commit padded": CANDIDATE + "\n",
            "an uppercase commit": CANDIDATE.upper(),
            "another full commit": other,
        }
        for label, candidate in cases.items():
            with self.subTest(label):
                gates = approved_gates()
                report = check_live_pilot_gates(gates, candidate=candidate)
                self.assertFalse(report.open)
                self.assertEqual(report.missing, ("r_review_disposition",))
                with self.assertRaises(LiveGateClosed) as caught:
                    require_live_pilot_gates(gates, candidate=candidate)
                self.assertEqual(caught.exception.code, "live-gates-closed")
        # a reviewed commit that is only a prefix of the candidate is closed too, whichever side is longer
        for label, review in {"a reviewed prefix": CANDIDATE[:12], "a reviewed commit with extra text": CANDIDATE + "x"}.items():
            with self.subTest(label):
                gates = approved_gates(r_review_disposition=approved_review(reviewed_candidate=review))
                self.assertEqual(check_live_pilot_gates(gates, candidate=CANDIDATE).missing, ("r_review_disposition",))
                self.assertEqual(check_live_pilot_gates(gates, candidate=review).missing, ("r_review_disposition",))
        self.assertTrue(check_live_pilot_gates(approved_gates(), candidate=CANDIDATE).open)

    def test_the_owner_decision_names_every_limit_and_both_owners(self):
        cases = {
            "decided by a manager": dict(decided_by="manager"),
            "not recorded anywhere": dict(recorded_in=None),
            "no roles": dict(enabled_roles=()),
            "no assignments": dict(assignments=()),
            "no ceilings": dict(ceilings={}),
            "a zero release ceiling": dict(ceilings={"portfolio:acme": 8, "workspace:studio": 4,
                                                     "release:studio/r1": 0}),
            "no venue": dict(venue=""),
            "no machine-hour ceiling": dict(max_machine_hours=0),
            "a lifetime above the machine-hour ceiling": dict(max_machine_hours=4),
            "a disk above the storage ceiling": dict(max_storage_gib=10),
            "a lease past the lifetime": dict(lease_seconds=9 * 3600),
            "no cleanup owner": dict(cleanup_owner=""),
            "no rollback owner": dict(rollback_owner=""),
        }
        for label, change in cases.items():
            with self.subTest(label):
                report = check_live_pilot_gates(approved_gates(mq_d2_decision=approved_decision(**change)), candidate=CANDIDATE)
                self.assertEqual(report.missing, ("mq_d2_decision",), report.problems_of("mq_d2_decision"))

    def test_the_hub_owner_binds_destination_audience_publisher_and_contact(self):
        empty = check_live_pilot_gates(approved_gates(hub_owner_approval=HubApproval()), candidate=CANDIDATE)
        self.assertEqual(empty.problems_of("hub_owner_approval"), (
            "no destination", "no approved audience", "no authorized publisher", "no recovery contact"))
        for label, approval in {"someone else approved it": approved_hub(approved_by="the-lead"),
                                "nobody approved it": approved_hub(approved_by=None),
                                "no recorded link": approved_hub(recorded_in=None)}.items():
            with self.subTest(label):
                self.assertEqual(check_live_pilot_gates(approved_gates(hub_owner_approval=approval), candidate=CANDIDATE).missing,
                                 ("hub_owner_approval",))

    def test_each_rollout_receipt_and_each_adapter_gap_is_required(self):
        fields = ("ap_d2_receipt", "fleet_422_receipt", "live_adapter_ref", "distributed_store_ref",
                  "iam_writer_fencing_ref", "p4_rs4_ref", "p4_p4_6_ref")
        for name in fields:
            with self.subTest(field=name):
                report = check_live_pilot_gates(approved_gates(ap_and_fleet_rollout=approved_rollout(**{name: None})), candidate=CANDIDATE)
                self.assertEqual(report.missing, ("ap_and_fleet_rollout",))
                self.assertEqual(report.problems_of("ap_and_fleet_rollout"), (f"{name} is not recorded",))
        gaps = tuple(gap.port_method for gap in Ec2TransportAdapterSpec().gaps)
        self.assertGreaterEqual(len(gaps), 1)
        for gap in gaps:
            with self.subTest(gap=gap):
                partial = approved_rollout(adapter_gaps_closed=tuple(g for g in gaps if g != gap))
                report = check_live_pilot_gates(approved_gates(ap_and_fleet_rollout=partial), candidate=CANDIDATE)
                self.assertEqual(report.problems_of("ap_and_fleet_rollout"), (f"adapter gaps still open: {gap}",))


# --------------------------------------------------------------------------- #
# 2. Offline only
# --------------------------------------------------------------------------- #

class OfflineOnlyTests(Fixture):
    def test_a_rehearsal_refuses_anything_that_could_spend_or_publish(self):
        class Live:
            fixture = False

        self.stack.provider = Live()
        with self.assertRaises(OfflineOnly) as caught:
            rehearse_lead_qualification(self.stack)
        self.assertEqual(caught.exception.code, "provider-not-fixture")

    def test_a_rehearsal_refuses_a_stack_that_enables_production_or_a_real_hub(self):
        self.stack.runtime_config = replace(self.stack.runtime_config, production_enabled=True)
        with self.assertRaises(OfflineOnly) as caught:
            rehearse_safe_rollback(self.stack, reason="x")
        self.assertEqual(caught.exception.code, "production-enabled")
        stack = OfflineStack(Path(self.stack.root) / "second")
        stack.hub = object()
        with self.assertRaises(OfflineOnly) as caught:
            rehearse_lead_qualification(stack)
        self.assertEqual(caught.exception.code, "hub-not-fixture")
        self.assertEqual(self.counters(), (0, 0, 0, 0, 0))

    def test_open_gates_do_not_make_the_rehearsal_live(self):
        report = rehearse_lead_qualification(self.stack, gates=approved_gates(), candidate=CANDIDATE)
        self.assertTrue(report.live_gates.open)
        self.assertFalse(report.production_enabled)
        self.assertEqual(report.live_calls, 0)
        self.assertFalse(self.stack.config.production_enabled)
        self.assertTrue(self.provider.fixture)
        self.assertTrue(report.qualified, report.failed_checks)

    def test_the_rehearsal_reports_the_gates_it_did_not_have(self):
        report = rehearse_lead_qualification(self.stack)
        self.assertEqual(report.live_gates.missing, GATE_NAMES)
        self.assertFalse(report.live_gates.open)
        self.assertTrue(report.qualified, report.failed_checks)


# --------------------------------------------------------------------------- #
# 3. Reconcile existing state, then fence old writers
# --------------------------------------------------------------------------- #

class MigrationTests(Fixture):
    def test_incumbents_inventory_and_history_are_reconciled_without_adoption(self):
        host = self.standalone()
        orla = self.stack.appoint("orchestrator", "A", "orla", release="r1", lane="A")
        report = self.stack.migration()
        self.assertTrue(report.ready, report.blockers)
        self.assertEqual([(c.claimant, c.role, c.live) for c in report.incumbents], [("orla", "orchestrator", True)])
        self.assertEqual(report.incumbents[0].appointment_id, orla.appointment_id)
        [finding] = report.hosts
        self.assertEqual((finding.host_id, finding.classification, finding.allocation_id),
                         (host, "pre-existing", None))
        self.assertEqual(self.stack.store.allocations(), ())
        self.assertIs(self.stack.guard.ownership_of(host), HostOwnershipClass.PRE_EXISTING)
        self.assertEqual(report.history_events, 0)
        self.assertEqual(self.stack.migration().hosts, report.hosts)     # reading again changes nothing

    def test_a_named_independent_host_stays_independent_and_a_shared_one_keeps_its_class(self):
        solo = self.standalone()
        other = self.provider.provision("shared-token-0002", "medium", 3600, {"storage_gib": "20"}).host_id
        self.stack.guard.register(other, HostOwnershipClass.SHARED)
        report = self.stack.migration(independent_hosts=[solo, other])
        classes = {h.host_id: h.classification for h in report.hosts}
        self.assertEqual(classes, {solo: "independent", other: "shared"})
        self.assertEqual(len(report.unmanaged), 2)

    def test_a_superseded_claim_is_listed_but_not_live(self):
        self.stack.appoint("lead", "r1", "rita", release="r1")
        self.stack.appoint("lead", "r1", "rhea", release="r1")
        live = {c.claimant: c.live for c in self.stack.migration().incumbents}
        self.assertEqual(live, {"rita": False, "rhea": True})

    def test_a_disposable_claim_with_no_fleet_allocation_is_quarantined_and_blocks_everything(self):
        host = self.standalone()
        self.stack.guard.register(host, HostOwnershipClass.EXCLUSIVE_DISPOSABLE, allocation_id="alloc-ghost")
        before = self.counters()
        report = rehearse_lead_qualification(self.stack)
        self.assertFalse(report.qualified)
        self.assertEqual(report.migration.quarantined, (host,))
        self.assertTrue(report.blockers[0].startswith(f"disputed:{host}"))
        self.assertEqual(self.counters(), before)                      # nothing was bought or changed
        self.assertIsNone(report.fence)
        self.assertEqual(self.stack.store.allocations(), ())
        self.assertIs(self.stack.guard.ownership_of(host), HostOwnershipClass.PRE_EXISTING)
        self.assertFalse(self.stack.guard.preflight(Mutation.TERMINATE, host).allowed)
        self.assertEqual(self.stack.writer_census().admitted, (self.stack.predecessor,))   # nobody fenced early
        again = self.stack.migration()                      # the dispute does not clear by being read twice
        self.assertEqual((again.ready, again.quarantined), (False, (host,)))
        self.stack.guard.register(host, HostOwnershipClass.PRE_EXISTING)       # its owner reclassifies it
        self.assertTrue(self.stack.migration().ready)

    def test_an_incomplete_inventory_blocks_the_start(self):
        self.provider.inventory_complete = False
        before = self.counters()
        report = rehearse_lead_qualification(self.stack)
        self.assertFalse(report.qualified)
        self.assertTrue(report.blockers[0].startswith("inventory-incomplete"))
        self.assertEqual(self.counters(), before)
        with self.assertRaises(QuotaError) as caught:
            rehearse_safe_rollback(self.stack, reason="x")
        self.assertEqual(caught.exception.code, "migration-blocked")

    def test_uncertain_supply_and_unrecorded_releases_are_counted_not_hidden(self):
        self.stack.fence_legacy()
        lead = self.stack.appoint("lead", "r1", "rita", release="r1")
        self.stack.assign("p-uncertain")
        self.provider.inject("lost_before_launch")
        self.stack.coordinator.start(lead, self.stack.request("p-uncertain"))
        [held] = self.stack.store.allocations()
        self.assertEqual(held.state, "uncertain")
        report = self.stack.migration()
        self.assertEqual(report.uncertain_supply, (held.allocation_id,))
        self.assertTrue(report.ready)                                  # counted by Fleet, so a slot is held
        self.assertGreater(report.history_events, 0)

    def test_history_is_a_prefix_check_that_catches_a_rewritten_row(self):
        self.stack.fence_legacy()
        lead = self.stack.appoint("lead", "r1", "rita", release="r1")
        self.stack.assign("p1")
        self.stack.coordinator.start(lead, self.stack.request("p1"))
        before = self.stack.migration()
        self.assertGreater(before.history_events, 0)
        self.assertTrue(before.history_preserved_in(self.stack.migration()))
        [(allocation_id, events)] = before.history.items()
        rewritten = {allocation_id: (events[0][:1] + ("forged",) + events[0][2:],) + events[1:]}
        self.assertFalse(before.history_preserved_in(rewritten))
        self.assertFalse(before.history_preserved_in({}))
        self.assertTrue(before.history_preserved_in({allocation_id: events + ((99, "later", 0.0, "x"),)}))
        self.assertIsInstance(before, MigrationReport)

    def test_a_released_allocation_that_the_provider_still_runs_is_disputed(self):
        self.stack.fence_legacy()
        lead = self.stack.appoint("lead", "r1", "rita", release="r1")
        self.stack.assign("p1")
        allocation = self.stack.coordinator.start(lead, self.stack.request("p1")).allocation
        assignment = self.stack.work_for("p1", "rita")
        self.stack.work.claim(allocation.allocation_id, assignment, project="p1")
        self.stack.driver.bind(allocation, assignment)
        refs = [self.stack.checkpoints.upload(assignment, 0, b"patch")]
        self.stack.checkpoints.commit(assignment, refs, base_revision="abc", next_step="done",
                                      uploaded_at="2026-12-30T00:00:00Z")
        closed = self.stack.coordinator.close_project(lead, DemandKey("studio", "p1"))
        self.assertEqual(closed.status, "closed")
        self.assertTrue(self.stack.migration().ready)
        # The console cannot revive a terminated host, so put the contradiction into the fixture directly.
        self.provider._hosts[allocation.provider_token] = replace(
            self.provider._hosts[allocation.provider_token], state="running")
        report = self.stack.migration()
        self.assertFalse(report.ready)
        self.assertEqual(report.quarantined, (allocation.allocation_id,))


class FenceTests(Fixture):
    def valid_request(self, lead):
        """A request the authority would accept, so only the writer lease can be what refuses it."""

        self.stack.assign("p-fenced")
        return FleetRequest(
            demand=DemandKey("studio", "p-fenced"), scope=self.stack.decision.scope,
            identity=LimitRequest("op-p-fenced", "a1", 1), ask=self.stack.ask, requester=lead.actor,
            holder=lead.actor, cleanup_owner=lead.actor, authority_token=lead.token,
            assignment=self.stack.authority.assignment(DemandKey("studio", "p-fenced")),
            requester_role="lead", requester_level="release")

    def test_the_successor_cannot_start_until_the_old_writers_are_fenced(self):
        lead = self.stack.appoint("lead", "r1", "rita", release="r1")
        decision = self.stack.fleet.reserve_and_launch(self.valid_request(lead))
        self.assertEqual((decision.outcome, decision.code), ("refused", "writer-fenced"))
        self.assertEqual(self.counters(), (0, 0, 0, 0, 0))
        report = self.stack.fence_legacy()
        self.assertTrue(report.complete)
        granted = self.stack.fleet.reserve_and_launch(self.valid_request(lead))
        self.assertEqual((granted.outcome, granted.code), ("granted", None), granted.detail)
        self.assertEqual(self.provider.purchases, 1)

    def test_every_legacy_writer_and_the_old_generation_are_fenced_and_buy_nothing(self):
        report = self.stack.fence_legacy()
        self.assertEqual(set(report.fenced), {*(w.identity for w in LEGACY_WRITERS), self.stack.predecessor})
        self.assertEqual(self.stack.successor.generation, 2)
        self.assertTrue(report.successor_admitted)
        self.assertTrue(report.complete)
        lead = self.stack.appoint("lead", "r1", "rita", release="r1")
        for identity in report.fenced:
            with self.subTest(writer=identity.writer_id, generation=identity.generation):
                writer = self.stack.writer_for(identity)
                before = self.counters()
                decision = writer.reserve_and_launch(self.valid_request(lead))
                self.assertEqual((decision.outcome, decision.code), ("refused", "writer-fenced"))
                self.assertEqual(self.counters(), before)
                self.assertEqual(self.stack.store.allocations(), ())
        self.assertEqual({p.writer for p in report.proofs}, set(report.fenced))
        self.assertTrue(all(p.cannot_spend for p in report.proofs))

    def test_the_named_entry_points_are_the_ones_the_notes_list_and_each_is_still_a_gap(self):
        paths = {w.entry_point for w in LEGACY_WRITERS}
        self.assertTrue({"deploy/aws/fleet-baseline/controller/index.py", "otto/calibration/ec2.py"} <= paths)
        report = self.stack.fence_legacy()
        for path in paths:
            self.assertTrue(any(path in gap and "AP-D2 / Fleet #422" in gap for gap in report.enforcement_gaps), path)

    def test_a_fenced_writer_cannot_stop_or_release_a_machine_that_exists(self):
        self.stack.fence_legacy()
        lead = self.stack.appoint("lead", "r1", "rita", release="r1")
        self.stack.assign("p1")
        allocation = self.stack.coordinator.start(lead, self.stack.request("p1")).allocation
        before = self.counters()
        census = self.stack.writer_census(allocation.allocation_id)
        self.assertEqual(census.admitted, (self.stack.successor,))
        self.assertTrue(census.single_writer)
        self.assertEqual(len(census.proofs), len(LEGACY_WRITERS) + 1)
        for proof in census.proofs:
            self.assertEqual((proof.reserve, proof.stop, proof.release), ("writer-fenced",) * 3, proof.writer)
        self.assertEqual(self.counters(), before)
        self.assertEqual(self.stack.store.allocation(allocation.allocation_id).state, "active")

    def test_a_fenced_writer_can_never_be_handed_the_lease_again(self):
        report = self.stack.fence_legacy()
        for identity in report.fenced:
            with self.subTest(writer=identity.writer_id):
                with self.assertRaises(FleetQuotaRefused) as caught:
                    self.stack.store.activate(self.stack.config, identity, self.stack.clock())
                self.assertEqual(caught.exception.code, "writer-fenced")
        self.assertTrue(self.stack.writer_census().single_writer)

    def test_fencing_twice_is_harmless_and_the_successor_cannot_be_fenced_as_a_legacy_writer(self):
        first = self.stack.fence_legacy()
        second = self.stack.fence_legacy()
        self.assertTrue(first.complete and second.complete)
        with self.assertRaises(QuotaError) as caught:
            fence_legacy_writers(store=self.stack.store, config=self.stack.config, successor=self.stack.successor,
                                 now=self.stack.clock(), superseded=(self.stack.successor,))
        self.assertEqual(caught.exception.code, "invalid-value")
        self.assertTrue(self.stack.writer_census().single_writer)

    def test_reconcile_can_be_called_without_the_stack(self):
        self.standalone()
        report = reconcile_migration_state(state=self.stack.state, store=self.stack.store, guard=self.stack.guard)
        self.assertEqual(len(report.unmanaged), 1)


# --------------------------------------------------------------------------- #
# 4. One bounded Lead qualification, end to end
# --------------------------------------------------------------------------- #

class LeadQualificationTests(Fixture):
    def test_one_bounded_lead_launch_is_claimed_published_and_cleaned_up(self):
        report = rehearse_lead_qualification(self.stack)
        self.assertTrue(report.qualified, (report.blockers, report.failed_checks))
        self.assertEqual((report.purchases, report.charges, report.releases, report.provision_calls), (1, 1, 1, 1))
        self.assertEqual((report.launch_status, report.close_status, report.final_state, report.disposition),
                         ("started", "closed", "released", "terminated"))
        self.assertTrue(report.fence.complete)
        self.assertTrue(report.migration.ready)
        self.assertEqual(report.deliveries, 1)
        self.assertEqual(report.delivery_receipt, "delivery-1")
        self.assertTrue(report.task_claimed)
        self.assertEqual(report.work_receipt, "w-mq7-lead-pilot#1")
        self.assertIsNotNone(report.lead_claim_receipt)
        allocation = self.stack.store.allocation(report.allocation_id)
        self.assertEqual(self.stack.work.claimed_work(allocation.allocation_id).holder, "rita")
        self.assertEqual([e.event for e in self.stack.store.history(allocation.allocation_id)].count("release"), 1)
        self.assertEqual(self.stack.store.allocations().__len__(), 1)
        self.assertEqual(self.stack.store.terminated_generation(allocation.demand), 1)

    def test_the_hub_shows_one_redacted_comment_through_its_whole_life(self):
        report = rehearse_lead_qualification(self.stack)
        started, final = report.hub_started, report.hub_final
        self.assertEqual((started.comments, started.statuses, started.holders, started.machines),
                         (1, ("running",), ("Lead",), 1))
        self.assertEqual((final.comments, final.statuses, final.holders, final.machines),
                         (1, ("released (terminated)",), ("Lead",), 0))
        self.assertTrue(started.current and final.current)
        self.assertTrue(started.redacted and final.redacted)
        self.assertLess(started.fleet_revision, final.fleet_revision)
        destination = FIXTURE_DESTINATION
        everything = self.stack.hub.dump()
        allocation = self.stack.store.allocation(report.allocation_id)
        for private in (allocation.provider_token, allocation.provider_host_id, self.stack.config.digest,
                        str(self.stack.state.directory), "brief-sha256"):
            self.assertNotIn(private, everything)
        assert_redacted(everything, secrets=self.stack.secrets())
        self.assertEqual(len(self.stack.hub.comments_of(destination.repository, destination.issue)), 1)
        self.assertEqual({c.author for c in self.stack.hub.comments_of(destination.repository, destination.issue)},
                         {destination.authorized_writer})

    def test_a_standalone_host_is_never_adopted_stopped_or_counted(self):
        host = self.standalone()
        report = rehearse_lead_qualification(self.stack)
        self.assertTrue(report.qualified, report.failed_checks)
        self.assertEqual([(h.host_id, h.classification) for h in report.migration.unmanaged],
                         [(host, "pre-existing")])
        self.assertEqual(report.hub_started.machines, 1)                 # only Fleet's own machine is a slot
        self.assertEqual((report.purchases, report.charges, report.releases), (1, 1, 1))
        standalone = next(h for h in self.provider.list_inventory().hosts if h.host_id == host)
        self.assertEqual(standalone.state, "running")
        self.assertEqual(self.stack.provider.stop_calls, 1)               # the Lead's own machine only
        self.assertTrue(any(e.startswith("unmanaged-host") for e in report.cleanup_escalations))
        refused = self.stack.guard.preflight(Mutation.TERMINATE, host)
        self.assertEqual((refused.allowed, refused.code), (False, "pre-existing-host-protected"))

    def test_a_standalone_host_stays_unmanaged_but_consumes_shared_storage_headroom(self):
        """A 20 GiB machine Fleet never bought is never touched, yet its disk counts against the storage ceiling."""

        shared = replace(ILLUSTRATIVE_DECISION, max_storage_gib=50)            # exactly one 50 GiB machine fits
        self.assertEqual(shared.storage_gib, 50)
        with tempfile.TemporaryDirectory() as root:
            alone = rehearse_lead_qualification(OfflineStack(Path(root) / "alone", shared))
            self.assertTrue(alone.qualified, alone.failed_checks)              # the ceiling alone admits the machine
        stack = OfflineStack(Path(self.stack.root) / "shared", shared)
        host = stack.provider.provision(*STANDALONE).host_id
        p = stack.provider
        before = (p.provision_calls, p.purchases, p.charges, p.stop_calls, p.release_calls)
        report = rehearse_lead_qualification(stack)
        self.assertEqual([(h.host_id, h.classification) for h in report.migration.unmanaged], [(host, "pre-existing")])
        self.assertEqual((report.launch_status, report.purchases, report.charges), ("waiting", 0, 0))
        self.assertTrue(any("storage-exhausted" in blocker for blocker in report.blockers), report.blockers)
        self.assertFalse(report.qualified)
        self.assertEqual(stack.store.allocations(), ())
        self.assertEqual((p.provision_calls, p.purchases, p.charges, p.stop_calls, p.release_calls), before)

        self.assertEqual(next(h for h in stack.provider.list_inventory().hosts if h.host_id == host).state, "running")
        headroom = rehearse_lead_qualification(OfflineStack(Path(self.stack.root) / "roomy",
                                                            replace(shared, max_storage_gib=70)))
        self.assertTrue(headroom.qualified, headroom.failed_checks)            # 20 + 50 fits when the ceiling grows

    def test_retained_storage_and_residual_cost_are_accounted(self):
        self.provider.surviving_storage_gib = 20
        report = rehearse_lead_qualification(self.stack, work_seconds=1800)
        self.assertTrue(report.qualified, report.failed_checks)
        self.assertEqual(report.retained_storage_gib, 20)
        cost = report.residual_cost
        self.assertEqual((cost.machine_hours, cost.machine_cost_usd), (0.5, 0.025))
        self.assertEqual((cost.retained_storage_gib, cost.retained_storage_monthly_usd), (20, 1.6))
        self.assertEqual((cost.open_allocations, cost.held_storage_gib, cost.worst_case_further_hours), (0, 0, 0.0))
        self.assertTrue(any(e.startswith("retained-storage") for e in report.cleanup_escalations))

    def test_a_clean_release_leaves_no_residual_storage_or_escalation(self):
        report = rehearse_lead_qualification(self.stack)
        self.assertEqual((report.retained_storage_gib, report.cleanup_escalations), (0, ()))
        self.assertEqual(report.residual_cost.retained_storage_gib, 0)
        self.assertEqual(report.residual_cost.open_allocations, 0)

    def test_rehearsed_work_must_end_inside_the_first_lease(self):
        with self.assertRaises(QuotaError) as caught:
            rehearse_lead_qualification(self.stack, work_seconds=3 * 3600)
        self.assertEqual(caught.exception.code, "invalid-value")

    def test_an_unauthorised_lead_buys_nothing(self):
        stack = OfflineStack(Path(self.stack.root) / "no-roles", replace(ILLUSTRATIVE_DECISION, enabled_roles=("worker",)))
        report = rehearse_lead_qualification(stack)
        self.assertFalse(report.qualified)
        self.assertEqual((report.launch_status, report.purchases, report.charges), ("refused", 0, 0))
        self.assertTrue(report.blockers[0].startswith("the launch was refused"))
        self.assertEqual(stack.provider.provision_calls, 0)


# --------------------------------------------------------------------------- #
# 5. Safe rollback
# --------------------------------------------------------------------------- #

class SafeRollbackTests(Fixture):
    def test_pause_keeps_the_running_allocation_and_refuses_every_new_start(self):
        host = self.standalone()
        gates_before = self.counters()
        report = rehearse_safe_rollback(self.stack, reason="the Lead's pilot found a drift")
        self.assertTrue(report.safe, report.failed_checks)
        self.assertTrue(report.paused)
        self.assertEqual((report.new_start_status, report.new_start_code), ("refused", "starts-paused"))
        self.assertFalse(report.new_start_effects)
        self.assertEqual(report.replay_status, "reused")                 # the running start is replayable, not repeated
        self.assertTrue(report.active_work_untouched)
        self.assertTrue(report.history_preserved and report.receipts_preserved)
        self.assertEqual(self.counters(), (gates_before[0] + 1, gates_before[1] + 1, gates_before[2] + 1,
                                           gates_before[3], gates_before[4]))      # one purchase, no stop, no release
        self.assertTrue(self.stack.runtime_config.cleanup_only)
        self.assertEqual(self.stack.runtime_config.digest, self.stack.config.digest)
        self.assertEqual(len(self.stack.transport.payloads), 1)
        self.assertEqual(report.rollback_owner, "chairman")
        self.assertEqual([h.host_id for h in self.provider.list_inventory().hosts if h.host_id == host], [host])
        [row] = report.allocations
        self.assertEqual((row.state, row.provider_state, row.consistent, row.action),
                         ("active", "running", True, "active-preserved"))
        self.assertEqual(row.storage_gib, 50)

    def test_a_start_under_the_pause_changes_nothing_anywhere(self):
        rehearse_safe_rollback(self.stack, reason="pause drill")
        lead = self.lead_claim()
        self.stack.assign("after-pause")
        before = (self.counters(), len(self.stack.store.allocations()), len(self.stack.transport.payloads),
                  self.stack.board.calls, len(self.stack.hub.calls))
        result = self.stack.coordinator.start(lead, self.stack.request("after-pause"))
        self.assertEqual((result.status, result.code), ("refused", "starts-paused"))
        self.assertEqual((self.counters(), len(self.stack.store.allocations()), len(self.stack.transport.payloads),
                          self.stack.board.calls, len(self.stack.hub.calls)), before)
        self.assertIsNone(self.stack.state.ledger.launch(DemandKey("studio", "after-pause")))

    def test_the_report_names_what_stays_usable_and_what_re_entry_needs(self):
        report = rehearse_safe_rollback(self.stack, reason="owner asked for a pause", elapsed_seconds=900)
        [usable] = report.post_rollback_usability
        self.assertTrue(usable.usable)
        self.assertFalse(usable.new_starts)
        self.assertEqual((usable.state, usable.cleanup_owner), ("active", "rita"))
        self.assertIn("existing work", usable.reason)
        self.assertEqual(report.usable_allocations, (usable,))
        conditions = {c.code: c for c in report.re_entry_conditions}
        self.assertEqual(set(conditions), {"cause-recorded", "allocations-reconciled", "storage-settled",
                                           "single-writer", "register-current", "owner-reapproval",
                                           "live-gates-reconfirmed"})
        self.assertEqual({code for code, c in conditions.items() if not c.met},
                         {"owner-reapproval", "live-gates-reconfirmed"})
        self.assertIn("above policy 1", conditions["owner-reapproval"].detail)
        self.assertIn("r_review_disposition", conditions["live-gates-reconfirmed"].detail)
        self.assertFalse(report.can_re_enter)

    def test_re_entry_stays_closed_without_the_owner_even_when_every_gate_is_still_open(self):
        report = rehearse_safe_rollback(self.stack, reason="drill", gates=approved_gates(), candidate=CANDIDATE)
        conditions = {c.code: c.met for c in report.re_entry_conditions}
        self.assertTrue(conditions["live-gates-reconfirmed"])
        self.assertFalse(conditions["owner-reapproval"])
        self.assertFalse(report.can_re_enter)
        empty = rehearse_safe_rollback(OfflineStack(Path(self.stack.root) / "blank"), reason="")
        self.assertFalse({c.code: c.met for c in empty.re_entry_conditions}["cause-recorded"])

    def test_residual_cost_covers_the_running_machine_and_its_bound(self):
        report = rehearse_safe_rollback(self.stack, reason="drill", elapsed_seconds=900)
        cost = report.residual_cost
        self.assertEqual((cost.machine_hours, cost.machine_cost_usd), (0.25, 0.0125))
        self.assertEqual((cost.open_allocations, cost.held_storage_gib, cost.held_storage_monthly_usd), (1, 50, 4.0))
        self.assertEqual(cost.retained_storage_gib, 0)
        self.assertEqual(cost.worst_case_further_hours, 7.75)           # the 8-hour lifetime bounds the exposure

    def test_the_register_stays_current_and_redacted_during_the_pause(self):
        report = rehearse_safe_rollback(self.stack, reason="drill")
        self.assertTrue(report.hub.current and report.hub.redacted)
        self.assertEqual((report.hub.comments, report.hub.statuses, report.hub.machines),
                         (1, ("running",), 1))
        self.assertEqual(report.hub.pending, ())

    def test_one_writer_remains_and_every_legacy_writer_is_refused_on_the_live_machine(self):
        report = rehearse_safe_rollback(self.stack, reason="drill")
        census = report.census
        self.assertTrue(census.single_writer)
        self.assertEqual(census.admitted, (self.stack.successor,))
        self.assertEqual(set(census.refused), {*(w.identity for w in LEGACY_WRITERS), self.stack.predecessor})
        for proof in census.proofs:
            self.assertEqual((proof.reserve, proof.stop, proof.release, proof.effects),
                             ("writer-fenced", "writer-fenced", "writer-fenced", False))

    def test_cleanup_still_drains_and_releases_under_the_pause(self):
        report = rehearse_safe_rollback(self.stack, reason="drill", settle_active_work=True)
        self.assertTrue(report.safe, report.failed_checks)
        self.assertEqual(report.cleanup_after_pause, "closed")
        self.assertTrue(report.active_work_untouched)                    # untouched by the pause itself
        [row] = report.allocations
        self.assertEqual((row.state, row.action), ("released", "released-and-verified"))
        self.assertEqual((self.provider.purchases, self.provider.charges, self.provider.release_calls), (1, 1, 1))
        self.assertEqual(report.hub.statuses, ("released (terminated)",))
        self.assertEqual(report.hub.machines, 0)
        self.assertEqual(report.usable_allocations, ())
        [released] = report.post_rollback_usability
        self.assertFalse(released.usable)
        self.assertIn("no machine to use", released.reason)
        self.assertEqual(report.residual_cost.open_allocations, 0)
        self.assertTrue({c.code: c.met for c in report.re_entry_conditions}["storage-settled"])

    def test_surviving_storage_after_a_paused_release_blocks_re_entry_until_cleaned(self):
        self.provider.surviving_storage_gib = 20
        report = rehearse_safe_rollback(self.stack, reason="drill", settle_active_work=True)
        self.assertEqual((report.residual_cost.retained_storage_gib, report.residual_cost.retained_storage_monthly_usd),
                         (20, 1.6))
        self.assertFalse({c.code: c.met for c in report.re_entry_conditions}["storage-settled"])
        [row] = report.allocations
        self.assertEqual(row.retained_storage_gib, 20)

    def test_the_pause_binds_a_live_second_controller_and_a_restarted_one_in_the_store(self):
        self.stack.fence_legacy()
        original = self.stack.runtime_config
        live = self.stack.controller(original)                           # holds the original document and generation
        self.assertFalse(original.cleanup_only)
        report = rehearse_safe_rollback(self.stack, reason="owner asked for a pause", settle_active_work=False)
        self.assertTrue(report.safe, report.failed_checks)
        self.assertTrue(self.stack.store.starts_paused())
        self.assertTrue(self.stack.runtime_config.cleanup_only)          # the stack's own writers are cleanup-only
        fresh = ProtectedFleetConfig.verify(self.stack.config.to_bytes(), self.stack.config.digest,
                                            now=self.stack.clock())
        self.assertFalse(fresh.cleanup_only)                             # a restart reads the unpaused document
        restarted = self.stack.controller(fresh)
        lead = self.lead_claim()
        for name, (_, _, coordinator) in {"live": live, "restarted": restarted}.items():
            with self.subTest(controller=name):
                run = f"after-pause-{name}"
                self.stack.assign(run)
                before = (self.counters(), len(self.stack.store.allocations()), len(self.stack.transport.payloads))
                refused = coordinator.start(lead, self.stack.request(run))
                self.assertEqual((refused.status, refused.code), ("refused", "starts-paused"))
                self.assertEqual((self.counters(), len(self.stack.store.allocations()),
                                  len(self.stack.transport.payloads)), before)
        # authorised cleanup carries on through the controller that was already running
        demand = DemandKey(self.stack.decision.workspace, self.stack.decision.assignments[0])
        closed = live[2].close_project(lead, demand)
        self.assertEqual(closed.status, "closed")
        self.assertEqual(self.stack.store.allocations()[0].state, "released")
        self.stack.store.resume_starts()
        self.assertFalse(self.stack.store.starts_paused())

    def test_a_pause_never_stops_or_releases_a_machine_by_itself(self):
        report = rehearse_safe_rollback(self.stack, reason="drill")
        self.assertEqual((self.provider.stop_calls, self.provider.release_calls), (0, 0))
        self.assertEqual(self.stack.store.allocations()[0].state, "active")
        self.assertTrue(self.stack.driver.running(self.stack.store.allocations()[0].identity.operation_id))
        self.assertTrue(report.active_work_untouched)


if __name__ == "__main__":
    unittest.main()
