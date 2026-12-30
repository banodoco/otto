"""MQ-9 focused proof: one request stays traceable end to end, and missing evidence keeps the project open.

Strictly offline. The only provider is a counting fixture, the Hub is :class:`FixtureHub`, and
nothing here makes an AWS, GitHub or network call or enables production. Two layers are exercised
over one set of facts:

* the MQ-1/MQ-2 decision and operator view (``otto.core.machine_quotas`` with
  ``otto.engine.quota_authority``): read-only, and
* the MQ-3/MQ-4/MQ-5/MQ-6 record (the SQLite Fleet writer, the launch ledger, the recovery book,
  the drain receipt and the redacted register).

They are joined by the one identity the whole project shares, ``operation_id/attempt_id/generation``:
both layers derive the allocation id from it the same way, so ``alloc-...`` names the same machine in
the preview, in the launch ledger, in Fleet's append-only history, in the recovery receipts and in the
Hub comment. The second half of the file is a closure gate that fails closed: a missing launch
receipt, review disposition or pilot receipt, or any gate that is not recorded ``cleared``, keeps the
project open. Every number here is a fixture and no approval is implied.
"""

import hashlib
import re
import sqlite3
import sys
import unittest
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
for _path in (ROOT, HERE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import test_quota_launch as kit  # noqa: E402  (the shared offline launch/Fleet/recovery fixture)

from otto.core import machine_quotas as mq  # noqa: E402
from otto.core.board_codec import parse_message  # noqa: E402
from otto.engine import quota_authority as qa  # noqa: E402
from otto.hosts import quota_register as reg  # noqa: E402
from otto.hosts.fleet_quota_writer import FleetQuotaRefused, FleetQuotaStore  # noqa: E402
from otto.hosts.quota_recovery import CleanupWatcher, CloseRequest  # noqa: E402

HOUR, START, LANE_A = kit.HOUR, kit.START, kit.LANE_A
DemandKey, MachineAsk = mq.DemandKey, mq.MachineAsk
REPO, ISSUE, AUDIENCE, BOT = "banodoco/otto-hub", 7, "org-members", "otto-register-bot"
#: The line at the foot of every allocation comment: the comment is a view, never a control.
VIEW_MARK = "_A view of Fleet. Fleet is the record; this comment starts, stops and changes nothing._"
#: The line at the foot of every board REQUEST: it asks, and it grants nothing.
ASK_MARK = "This request grants nothing."


# --------------------------------------------------------------------------- #
# The closure gate: what is missing keeps the project open
# --------------------------------------------------------------------------- #

_PLACEHOLDER = re.compile(r"(?i)\b(todo|tbd|pending|unknown|n/?a)\b")


@dataclass(frozen=True)
class Receipt:
    """One recorded artefact, named the way the closure gate names it."""

    name: str
    reference: str
    ruling: str = ""

    def counts_for(self, group: "EvidenceGroup") -> bool:
        """A receipt counts only if it is this group's own, really recorded, and ruled as required."""

        if self.name not in group.alternatives:
            return False
        reference = (self.reference or "").strip()
        if not reference or not reference.isprintable() or _PLACEHOLDER.search(reference):
            return False
        if group.rulings and not any(word in f"{self.ruling} {reference}".upper() for word in group.rulings):
            return False
        return True


@dataclass(frozen=True)
class EvidenceGroup:
    """One required outcome, satisfied by any one of its named receipts."""

    name: str
    alternatives: tuple[str, ...]
    rulings: tuple[str, ...] = ()


#: Every outcome MQ-9 needs a receipt for. ``or`` is a real alternative: either record proves the launch.
REQUIRED_EVIDENCE = (
    EvidenceGroup("MQ-0A launch", ("MQ-0A lane receipt", "MQ-0A #174 milestone")),
    EvidenceGroup("MQ-0W launch", ("MQ-0W lane receipt", "MQ-0W #174 milestone")),
    EvidenceGroup("R review disposition", ("R acceptance or disposition",), rulings=("ACCEPT", "HOLD")),
    EvidenceGroup("MQ-D2 live pilot", ("MQ-D2 live pilot receipt",)),
)

#: Every gate the owner or a rollout decision owns. ``cleared`` is the only word that closes one.
REQUIRED_GATES = (
    "post-R HOLD review-allowance disposition",
    "MQ-D2 owner pilot decision",
    "Hub owner publication approval",
    "AP-D2 rollout gate",
    "Fleet #422 live rollout",
)
CLEARED = "cleared"


@dataclass(frozen=True)
class ClosureBundle:
    receipts: tuple[Receipt, ...] = ()
    gates: dict[str, str] = field(default_factory=dict)
    handoffs: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClosureVerdict:
    ready: bool
    blockers: tuple[str, ...]

    def render(self) -> str:
        return ("CLOSED: every required receipt and gate is recorded." if self.ready
                else "OPEN: " + "; ".join(self.blockers))


def evaluate_closure_readiness(bundle: ClosureBundle) -> ClosureVerdict:
    """May this project be called closed? Fails closed: anything unrecorded is a blocker.

    A group is satisfied only by one of its own receipts, carried by a real reference (never a
    placeholder) and, where the group names rulings, by one of them. Every gate must read exactly
    ``cleared``: ``held``, an empty value and a missing key all block. An unresolved handoff is
    never closure. Nothing is inferred from a plan line, a comment, a merged pull request or an
    earlier launch.
    """

    blockers = []
    for group in REQUIRED_EVIDENCE:
        if not any(receipt.counts_for(group) for receipt in bundle.receipts):
            blockers.append(f"missing: {group.name} ({' or '.join(group.alternatives)})")
    for gate in REQUIRED_GATES:
        recorded = bundle.gates.get(gate, None)
        if recorded != CLEARED:
            blockers.append(f"gate not cleared: {gate} ("
                            + ("not recorded" if recorded is None else f"recorded {recorded!r}") + ")")
    for handoff in bundle.handoffs:
        blockers.append(f"unresolved handoff: {handoff}")
    return ClosureVerdict(not blockers, tuple(blockers))


#: The two launches were cleared on 30 December 2026 with their own evidence, and R returned HOLD
#: with remediation landed at ``d5501b75``. Every gate below still belongs to the owner or to a
#: rollout decision, so the real state of the project is ``held``.
RECORDED_RECEIPTS = (
    Receipt("MQ-0A lane receipt", "https://github.com/banodoco/otto/issues/175#issuecomment-8227963321"),
    Receipt("MQ-0A #174 milestone", "https://github.com/banodoco/otto/issues/174#issuecomment-8227966806"),
    Receipt("MQ-0W lane receipt", "https://github.com/banodoco/otto/issues/1237#issuecomment-8228143294"),
    Receipt("MQ-0W #174 milestone", "https://github.com/banodoco/otto/issues/174#issuecomment-8228148292"),
    Receipt("R acceptance or disposition", "refs/otto/tasks/project-machine-quotas@d5501b75",
            ruling="HOLD: R1.1-R1.12 remediation landed at d5501b75"),
)
PILOT_RECEIPT = Receipt("MQ-D2 live pilot receipt", "refs/otto/tasks/project-machine-quotas/pilot-mq-d2@head")


def recorded_bundle(**changes) -> ClosureBundle:
    """The evidence as recorded today, with every owner gate still held."""

    bundle = ClosureBundle(receipts=RECORDED_RECEIPTS, gates={gate: "held" for gate in REQUIRED_GATES})
    return replace(bundle, **changes)


def closed_bundle(**changes) -> ClosureBundle:
    """The same evidence with the pilot receipt present and every gate cleared."""

    bundle = recorded_bundle(receipts=(*RECORDED_RECEIPTS, PILOT_RECEIPT),
                             gates={gate: CLEARED for gate in REQUIRED_GATES})
    return replace(bundle, **changes)


class ClosureGate(unittest.TestCase):
    """No live service, no fixture: just the rule that missing evidence prevents closure."""

    def test_the_recorded_state_is_open_and_names_the_pilot_and_every_gate(self):
        verdict = evaluate_closure_readiness(recorded_bundle())
        self.assertFalse(verdict.ready)
        self.assertIn("missing: MQ-D2 live pilot (MQ-D2 live pilot receipt)", verdict.blockers)
        for gate in REQUIRED_GATES:
            self.assertIn(f"gate not cleared: {gate} (recorded 'held')", verdict.blockers)
        self.assertTrue(verdict.render().startswith("OPEN: "))
        self.assertEqual(len(verdict.blockers), 1 + len(REQUIRED_GATES))

    def test_a_complete_bundle_closes_and_every_piece_of_it_is_required(self):
        self.assertTrue(evaluate_closure_readiness(closed_bundle()).ready)
        for group in REQUIRED_EVIDENCE:
            with self.subTest(group=group.name):
                without = tuple(r for r in closed_bundle().receipts if r.name not in group.alternatives)
                verdict = evaluate_closure_readiness(closed_bundle(receipts=without))
                self.assertFalse(verdict.ready)
                self.assertIn(f"missing: {group.name} ({' or '.join(group.alternatives)})", verdict.blockers)
        for gate in REQUIRED_GATES:
            with self.subTest(gate=gate):
                held = {**closed_bundle().gates, gate: "held"}
                verdict = evaluate_closure_readiness(closed_bundle(gates=held))
                self.assertEqual(verdict.blockers, (f"gate not cleared: {gate} (recorded 'held')",))
        for gate in REQUIRED_GATES:
            with self.subTest(missing=gate):
                absent = {key: value for key, value in closed_bundle().gates.items() if key != gate}
                self.assertIn(f"gate not cleared: {gate} (not recorded)",
                              evaluate_closure_readiness(closed_bundle(gates=absent)).blockers)

    def test_either_record_of_a_launch_counts_but_a_placeholder_or_an_unruled_receipt_never_does(self):
        lane_only = tuple(r for r in closed_bundle().receipts
                          if r.name not in ("MQ-0A #174 milestone", "MQ-0W #174 milestone"))
        self.assertTrue(evaluate_closure_readiness(closed_bundle(receipts=lane_only)).ready)
        milestone_only = tuple(r for r in closed_bundle().receipts
                               if r.name not in ("MQ-0A lane receipt", "MQ-0W lane receipt"))
        self.assertTrue(evaluate_closure_readiness(closed_bundle(receipts=milestone_only)).ready)

        for placeholder in ("", "   ", "TODO", "pending - see the plan", "unknown"):
            with self.subTest(placeholder=placeholder):
                receipts = tuple(replace(r, reference=placeholder)
                                 if r.name.startswith("MQ-0A") else r for r in closed_bundle().receipts)
                verdict = evaluate_closure_readiness(closed_bundle(receipts=receipts))
                self.assertIn("missing: MQ-0A launch (MQ-0A lane receipt or MQ-0A #174 milestone)",
                              verdict.blockers)

        for ruling in ("", "looks fine to me", "deferred"):
            with self.subTest(ruling=ruling):
                receipts = tuple(replace(r, ruling=ruling) if r.name == "R acceptance or disposition" else r
                                 for r in closed_bundle().receipts)
                verdict = evaluate_closure_readiness(closed_bundle(receipts=receipts))
                self.assertIn("missing: R review disposition (R acceptance or disposition)", verdict.blockers)

    def test_a_merged_pull_request_is_supporting_evidence_and_never_a_launch_receipt(self):
        """Every offline commit and merge is real, and none of them is a launch or a pilot."""

        supporting = (Receipt("PR #1291 (plan)", "d21ed554"),
                      Receipt("PR #1299 (MQ-0W guard fix)", "872c661f"),
                      Receipt("R1.1-R1.12 remediation", "d5501b75"))
        disposition = Receipt("R acceptance or disposition", "refs/otto/tasks/project-machine-quotas@d5501b75",
                              ruling="HOLD: R1.1-R1.12 remediation landed at d5501b75")
        verdict = evaluate_closure_readiness(ClosureBundle(
            receipts=(*supporting, disposition, PILOT_RECEIPT),
            gates={gate: CLEARED for gate in REQUIRED_GATES}))
        self.assertFalse(verdict.ready)
        self.assertIn("missing: MQ-0A launch (MQ-0A lane receipt or MQ-0A #174 milestone)", verdict.blockers)
        self.assertIn("missing: MQ-0W launch (MQ-0W lane receipt or MQ-0W #174 milestone)", verdict.blockers)
        self.assertEqual(len(verdict.blockers), 2)      # the disposition is recorded in its own right
        self.assertIn("d5501b75", verdict.blockers[0] + disposition.reference)

    def test_an_unresolved_handoff_always_blocks_even_when_every_gate_is_cleared(self):
        verdict = evaluate_closure_readiness(closed_bundle(
            handoffs=("AP-1 claim on #175 has no manager STATUS", "WOP-1 dispatcher binding never verified")))
        self.assertFalse(verdict.ready)
        self.assertEqual(verdict.blockers, (
            "unresolved handoff: AP-1 claim on #175 has no manager STATUS",
            "unresolved handoff: WOP-1 dispatcher binding never verified"))


# --------------------------------------------------------------------------- #
# One allocation, read through every store it is recorded in
# --------------------------------------------------------------------------- #

class Traceable(kit.Fixture):
    """The launch fixture, plus the Hub register and the MQ-1/MQ-2 operator view over the same facts."""

    def fleet_fingerprint(self):
        """Everything Fleet and its provider hold, so 'the preview changed nothing' is one comparison."""

        allocations = self.store.allocations()
        return (allocations,
                {a.allocation_id: self.store.history(a.allocation_id) for a in allocations},
                (self.provider.provision_calls, self.provider.purchases, self.provider.charges,
                 self.provider.stop_calls, self.provider.release_calls))

    # ----- the record -----------------------------------------------------------------

    def register(self):
        """A verified register destination, its fixture Hub and one publisher over this Fleet store."""

        self.dest = reg.RegisterDestination(
            repository=REPO, issue=ISSUE, hub_owner="hub-owner", approved_audience=AUDIENCE,
            authorized_writer=BOT, recovery_contact="fleet-operator", stale_after_seconds=900)
        self.audience = reg.AudiencePolicy(role_aliases={"rita": "Lead", "orla": "Orchestrator"})
        self.audience.verify(self.dest, observed_visibility=AUDIENCE, verified_by="hub-owner")
        self.hub = reg.FixtureHub(writer=BOT, repository=REPO, issue=ISSUE, visibility=AUDIENCE)
        self.publisher = reg.MachineAllocationsPublisher(
            store=FleetQuotaStore(self.store.path), ceilings=self.config.ceilings, destination=self.dest,
            audience=self.audience, hub=self.hub, clock=self.clock, state_dir=self.root / "register-state")
        return self.publisher, self.hub

    def comment_for(self, allocation, *, issue=ISSUE):
        """The one publisher comment for one allocation, found by its opaque marker."""

        marker = f"message_id: alloc-reg-{self.audience.opaque('allocation', allocation.allocation_id)}"
        found = [c for c in self.hub.comments_of(REPO, issue) if marker in c.body.splitlines()]
        self.assertEqual(len(found), 1, f"{len(found)} comments for {allocation.allocation_id}")
        return found[0]

    def rows(self, sql):
        """Read the store's own table the way a restart would: one connection, closed immediately."""

        db = sqlite3.connect(self.store.path)
        try:
            return db.execute(sql).fetchall()
        finally:
            db.close()

    def checkpoint_work(self, allocation, task, *, holder="orla"):
        """Claim one machine's work and store a complete checkpoint off the host."""

        assignment = kit.work_for(task, holder=holder)
        self.work.claims[allocation.allocation_id] = assignment
        refs = [self.checkpoints.upload(assignment, 0, b"unpushed patch"),
                self.checkpoints.upload(assignment, 1, b"evidence", kind="evidence")]
        self.checkpoints.commit(assignment, refs, base_revision="d5501b75", next_step="hand MQ-9 over",
                                uploaded_at="2026-12-30T00:00:00Z")
        self.driver.bind(allocation)
        return assignment

    def assert_no_leak(self):
        """Nothing on the Hub names a provider token, a host id or a cost."""

        text = self.hub.dump()
        self.assertIsNone(re.search(r"\bi-[0-9a-f]{8,17}\b", text))
        for allocation in self.store.allocations():
            for value in (allocation.provider_token, allocation.provider_host_id, allocation.config_digest):
                self.assertTrue(not value or value not in text, value)
        for forbidden in ("arn:aws", "$", "USD", "ssh", "client_token", "private brief", "host-"):
            self.assertNotIn(forbidden, text)

    # ----- the preview and the operator view -------------------------------------------------

    def preview(self, who, *, name="preview"):
        """A read-only MQ-1/MQ-2 layer over the *same* appointments, with its own store and fixture provider.

        Nothing here writes to Fleet, and its fixture provider cannot spend.
        """

        self.previews = getattr(self, "previews", 0) + 1
        policy = mq.QuotaPolicy(
            version=1, enabled=True, expires_at=START + 1000 * HOUR, ceilings=dict(self.config.ceilings),
            cost=kit.COST,
            roles=(mq.RoleRule("chairman", "portfolio", 40), mq.RoleRule("lead", "workspace", 24),
                   mq.RoleRule("lead", "release", 16), mq.RoleRule("orchestrator", "lane", 12)),
            approver="Chairman", consult="Release Lead")
        store = mq.QuotaReservationStore.provision(self.root / f"{name}-{self.previews}.json", policy)
        provider = mq.FakeMachineProvider()
        return SimpleNamespace(policy=policy, store=store, provider=provider,
                               controller=mq.QuotaController(store, provider, who.authority, self.clock))

    def orchestrator_claim(self, who, *, actor="orla", scope=LANE_A):
        """The claim the live lane appointment already entitles ``actor`` to present."""

        binding = who.authority.binding(actor)
        self.assertIsNotNone(binding, f"{actor} holds no live appointment")
        grant = next(g for g in binding.roles if g.role == "orchestrator" and g.scope == scope)
        return mq.ActorClaim(actor, "orchestrator", binding.session_id, binding.generation, grant.holder_epoch,
                             scope.level)

    def preview_request(self, who, run, *, scope=LANE_A, operation=None, attempt="a1", ask=None):
        return mq.QuotaRequest(demand=DemandKey(scope.workspace, run), scope=scope,
                               claim=self.orchestrator_claim(who, scope=scope),
                               operation_id=operation or f"op-{run}", attempt_id=attempt, ask=ask or kit.ASK)

    def replay(self, preview, who, run, **changes):
        """Read the operator view, then send the *same* request through the preview layer."""

        request = self.preview_request(who, run, **changes)
        view = qa.inspect_for_operator(preview.controller, who.authority.resolver(), request)
        outcome = qa.request_machine(preview.controller, who.authority.resolver(), request)
        return request, view, outcome


# --------------------------------------------------------------------------- #
# 1. Request -> decision -> binding -> work -> reconciliation -> disposition -> cost
# --------------------------------------------------------------------------- #

class Lifecycle(Traceable):
    def test_one_request_traces_from_preview_through_ledger_recovery_and_register(self):
        who = self.session(jobs=True)
        result = self.started(who, self.rita, "p1")
        allocation, identity = result.allocation, result.allocation.identity
        demand = DemandKey("studio", "p1")

        # The identity every stage is keyed by, and the id both layers derive from it.
        self.assertEqual((identity.operation_id, identity.attempt_id, identity.generation), ("op-p1", "a1", 1))
        self.assertEqual(allocation.allocation_id, "alloc-"
                         + hashlib.sha256(f"{demand}|{identity.key}".encode("ascii")).hexdigest()[:16])
        self.assertEqual(self.rows("SELECT operation_id, attempt_id, generation, allocation_id FROM reservations"),
                         [("op-p1", "a1", 1, allocation.allocation_id)])

        # Stage 1: request -> decision. One machine, one charge, and the launch ledger's own record.
        self.assertEqual((result.status, result.outcome), ("started", "granted"))
        record = who.state.ledger.launch(demand)
        self.assertEqual((record["allocation_id"], record["operation_id"], record["attempt_id"], record["demand"]),
                         (allocation.allocation_id, "op-p1", "a1", str(demand)))
        self.assertEqual(who.state.ledger.launch_for_allocation(allocation.allocation_id), record)
        self.assertEqual(record["brief_sha256"], result.brief_sha256)
        self.assertEqual((self.provider.purchases, self.provider.charges), (1, 1))
        self.assertEqual([event.event for event in self.store.history(allocation.allocation_id)],
                         ["reserve", "launch_attempt", "launch_confirmed"])

        # Stage 2: binding and appointment. The lane takes the machine over, and Fleet records who holds it.
        orla = self.session(jobs=True).coordinator.claim(result.appointment_id, "orla").claim
        self.assertEqual((orla.actor, orla.appointment_id, orla.epoch), ("orla", result.appointment_id, 1))
        self.assertEqual(self.store.allocation(allocation.allocation_id).holder, "orla")
        handover = [e for e in self.store.history(allocation.allocation_id) if e.event == "handover"]
        self.assertEqual(len(handover), 1)
        self.assertEqual((handover[0].detail["old_holder"], handover[0].detail["new_holder"],
                          handover[0].detail["appointment_id"], handover[0].detail["holder_epoch"]),
                         ("rita", "orla", result.appointment_id, 1))
        self.assertEqual({g.role for g in who.authority.binding("orla").roles}, {"orchestrator"})

        # Stage 3: claim -> work. The holder's checkpointed assignment is attached to this allocation.
        assignment = self.checkpoint_work(allocation, "MQ-9/p1", holder="orla")
        self.assertEqual(who.recovery.assignments(allocation.allocation_id), {"p1": "active"})
        self.assertTrue(self.checkpoints.restore(assignment.attempt_id).complete)

        # Stage 4: reconciliation. The machine and its slot are read separately from the job.
        running = who.recovery.verdict(allocation.allocation_id, job_state="stopped")
        self.assertEqual((running.allocation_id, running.job_completed, running.machine_state, running.slot_free),
                         (allocation.allocation_id, True, "running", False))
        self.assertIn("machine", running.detail)

        # The same request in the preview layer names the *same* allocation, and changes nothing in Fleet.
        before = self.fleet_fingerprint()
        preview = self.preview(who)
        request, view, outcome = self.replay(preview, who, "p1")
        self.assertEqual(request.key, f"{identity.operation_id}/{identity.attempt_id}/{identity.generation}")
        self.assertTrue(outcome.verdict.eligible, outcome.verdict.detail)
        self.assertEqual((outcome.decision.outcome, outcome.decision.code), ("granted", None))
        self.assertEqual(outcome.decision.reservation.reservation_id, allocation.allocation_id)
        self.assertEqual(outcome.decision.reservation.operation_id, identity.operation_id)
        self.assertEqual(view.outcome, "within-limits")
        self.assertIn("Preview only. Nothing was reserved, started or sent.", view.text)
        self.assertEqual((preview.provider.launch_calls, preview.provider.purchases), (1, 1))
        self.assertEqual(self.fleet_fingerprint(), before)      # a preview never touches the record

        # The Hub shows the running lease, and publication itself changes nothing.
        publisher, hub = self.register()
        self.assertTrue(publisher.sync().ok)
        live = self.comment_for(allocation)
        self.assertIn(f"### Machine allocation `alloc-{self.audience.opaque('allocation', allocation.allocation_id)}`"
                      " - **running**", live.body)
        self.assertIn("| Current holder | Orchestrator |", live.body)
        self.assertIn(f"| Lease expires | {reg.utc(allocation.lease_expires_at)} |", live.body)
        self.assertIn("| Evidence | complete |", live.body)
        self.assertIn(VIEW_MARK, live.body)
        self.assertEqual(self.fleet_fingerprint(), before)

        # Stage 5: reconciliation of the disk and the disposition. The machine is released exactly once.
        self.provider.surviving_storage_gib = 30
        closed = who.recovery.close_assignment(CloseRequest(
            allocation_id=allocation.allocation_id, identity=identity, project="p1", actor="orla",
            authority_token=orla.token, assignment=assignment))
        self.assertEqual((closed.status, closed.allocation.state, closed.allocation.disposition),
                         ("closed", "released", "terminated"), closed.detail)
        self.assertEqual(closed.allocation.retained_storage_gib, 30)
        self.assertEqual((closed.verdict.slot_free, closed.verdict.machine_released, closed.verdict.code),
                         (True, True, "released"))
        self.assertEqual((self.provider.stop_calls, self.provider.release_calls, self.provider.charges), (1, 1, 1))
        # The operator's own door returns the same outcome and re-uses it: no second stop, no second release.
        door = who.coordinator.close_project(orla, demand, assignment=assignment)
        self.assertEqual((door.status, door.detail, door.allocation.state), ("closed", "closed", "released"))
        self.assertEqual((self.provider.stop_calls, self.provider.release_calls), (1, 1))
        self.assertEqual([event.event for event in self.store.history(allocation.allocation_id)],
                         ["reserve", "launch_attempt", "launch_confirmed", "handover", "release_requested",
                          "release"])
        self.assertTrue(all(event.allocation_id == allocation.allocation_id
                            for event in self.store.history(allocation.allocation_id)))

        # The recovery receipts: the drain receipt and the book both name the same attempt and host.
        self.assertIsNotNone(closed.drain)
        self.assertEqual(closed.drain.identity.key(),
                         f"{identity.operation_id}/{identity.attempt_id}/g{identity.generation}")
        self.assertEqual((closed.drain.state, closed.drain.resolved, closed.drain.released),
                         ("stopped", True, True))
        host = self.book.host(allocation.provider_host_id)
        self.assertEqual((host.ownership, host.allocation_id), ("exclusive-disposable", allocation.allocation_id))
        self.assertEqual(self.book.terminated(demand), (identity,))
        self.assertEqual(self.store.allocation(allocation.allocation_id).retained_storage_gib, 30)

        # Stage 6: register disposition. One comment lives through the whole life, then keeps the record.
        marker = "alloc-reg-" + self.audience.opaque("allocation", allocation.allocation_id)
        report = publisher.sync()
        final = self.comment_for(allocation)
        self.assertEqual((report.ok, report.current, report.edited), (True, True, (marker,)))
        self.assertEqual(final.comment_id, live.comment_id)
        self.assertIn("**released (terminated)**", final.body)
        self.assertIn("| Last holder | Orchestrator |", final.body)
        self.assertIn(f"| Released at | {reg.utc(closed.allocation.released_at)} |", final.body)
        self.assertNotIn("| Lease expires |", final.body)
        self.assertEqual(len(hub.comments_of(REPO, ISSUE)), 1)
        body = hub.body_of(REPO, ISSUE)
        self.assertIn("| Running | 0 |", body)
        self.assertIn("| Pending cleanup | 0 |", body)
        # The two earlier launches ran outside this project's Fleet; the register lists them as handoffs
        # whose evidence is explicitly partial, never as reservations.
        handoff = reg.HandoffRecord(
            handoff_id="mq-0a-ap1", project_ref="role-appointments", status="cleared", revision=1, run_ref="AP-1",
            requester="lead", holder="ap1-manager", accountable_scope="lane:studio/A", cleanup_owner="lead",
            started_at=START, links=("https://github.com/banodoco/otto/issues/175#issuecomment-8227963321",))
        again = publisher.sync(handoffs=(handoff,))
        self.assertTrue(again.ok)
        listed = hub.body_of(REPO, ISSUE)
        self.assertIn("Earlier handoffs listed (not Fleet reservations): 1.", listed)
        earlier = [c for c in hub.comments_of(REPO, ISSUE) if "Earlier handoff" in c.body]
        self.assertEqual(len(earlier), 1)
        self.assertIn("| Evidence | partial: earlier handoff recorded outside Fleet", earlier[0].body)
        self.assertIn("https://github.com/banodoco/otto/issues/175#issuecomment-8227963321", earlier[0].body)
        self.assert_no_leak()

        # Nothing above changed Fleet: the register is a view, and a view starts and stops nothing.
        self.assertEqual([a.allocation_id for a in self.store.allocations()], [allocation.allocation_id])
        self.assertEqual(self.store.allocation(allocation.allocation_id).state, "released")
        self.assertEqual((self.provider.purchases, self.provider.charges, self.provider.release_calls), (1, 1, 1))


# --------------------------------------------------------------------------- #
# 2. A fresh operator: pending cleanup, and three things that are not each other
# --------------------------------------------------------------------------- #

class OperatorReading(Traceable):
    """One set of machines, read as a report, as a request and as the lease it is charged to."""

    SHORT = MachineAsk(host_class="medium", lease_seconds=600, lifetime_seconds=8 * HOUR, storage_gib=50)

    def build(self):
        """Four machines in one lane: one released with a disk left behind, one lease already over."""

        who = self.session(jobs=True)
        started = {run: self.started(who, self.rita, run, ask=self.SHORT if run == "p2" else kit.ASK)
                   for run in ("p1", "p2", "p3", "p4")}
        orla = who.coordinator.claim(started["p1"].appointment_id, "orla").claim
        finished = self.checkpoint_work(started["p1"].allocation, "MQ-9/p1")
        self.provider.surviving_storage_gib = 30
        gone = who.coordinator.close_project(orla, DemandKey("studio", "p1"), assignment=finished)
        self.assertEqual((gone.status, gone.allocation.state), ("closed", "released"), gone.detail)
        self.checkpoint_work(started["p2"].allocation, "MQ-9/p2")
        self.clock.advance(1200)                        # p2's ten-minute lease is over; Fleet still says active
        self.assertEqual(self.store.allocation(started["p2"].allocation.allocation_id).state, "active")
        return who, started, orla

    def test_a_fresh_operator_finds_pending_cleanup_and_tells_a_report_a_request_and_a_lease_apart(self):
        who, started, orla = self.build()
        publisher, hub = self.register()
        self.assertTrue(publisher.sync().ok)
        report = hub.body_of(REPO, ISSUE)

        # (a) The report: freshness first, one distinct total, and the pending cleanup it counts.
        self.assertIn(f"Current until {reg.utc(self.clock() + 900)}. After that, treat this page as STALE and "
                      "ask Fleet, even if no banner appears.", report)
        self.assertIn("**Fleet revision:**", report)
        self.assertIn("**3 machine(s)** hold a slot", report)
        self.assertIn("| Running | 2 |", report)
        self.assertIn("| Pending cleanup | 1 |", report)
        self.assertIn("Retired allocations kept in this register: 1 (1 with retained storage awaiting cleanup)",
                      report)
        self.assertIn("Comments here are not requests. Send capacity requests on the appropriate role board.",
                      report)
        self.assertIn("_A redacted view of Fleet. Fleet is the record and is checked before any machine is "
                      "bought._", report)

        # The expired lease and the retained disk are both readable, and read the same as Fleet does.
        expired = self.store.allocation(started["p2"].allocation.allocation_id)
        comment = self.comment_for(expired)
        self.assertIn("**pending cleanup (lease expired)**", comment.body)
        self.assertIn("| Cleanup owner | Lead |", comment.body)
        self.assertNotIn("**running**", comment.body)
        released = self.store.allocation(started["p1"].allocation.allocation_id)
        self.assertIn("**released (terminated)**", self.comment_for(released).body)
        self.assertEqual((released.retained_storage_gib, released.counted), (30, False))
        self.assertTrue(expired.counted)                      # still holds its slot, and still costs

        # ...and the same reading from Fleet's own stores, without the Hub.
        lapsed = who.coordinator.wake_status(DemandKey("studio", "p2"))
        self.assertEqual((lapsed.allocation_id, "lease-ended" in lapsed.pending), (expired.allocation_id, True))
        verdict = who.recovery.verdict(expired.allocation_id)
        self.assertEqual((verdict.allocation_id, verdict.slot_free, verdict.code),
                         (expired.allocation_id, False, "machine-held"))
        stored = who.recovery.settle_storage(released.allocation_id)
        self.assertEqual((stored.verified, stored.retained_storage_gib), (True, 30))

        # (b) Three artefacts, three identities. A reader must never mix them up.
        lease = self.store.allocation(started["p3"].allocation.allocation_id)
        status = who.coordinator.wake_status(DemandKey("studio", "p3"))
        self.assertEqual((lease.counted, status.allocation_id, status.pending),
                         (True, lease.allocation_id, ()))        # live lease: nothing is outstanding
        self.assertIn(f"| Lease expires | {reg.utc(lease.lease_expires_at)} |",
                      self.comment_for(lease).body)
        self.assertNotIn(ASK_MARK, report)                       # the page never asks for anything
        self.assertNotIn(lease.allocation_id, report)            # and it never names a Fleet id
        preview = self.preview(who)
        for run in ("p1", "p2", "p3", "p4"):                    # the same four requests, replayed
            _, _, granted = self.replay(preview, who, run, ask=self.SHORT if run == "p2" else kit.ASK)
            self.assertEqual(granted.decision.outcome, "granted")
        self.assertEqual(self.held("lane:studio/A"), 3)          # replays added nothing to the record
        self.assign("p5")
        self.assertEqual(self.control.ledger.assignment(DemandKey("studio", "p5")).state, "runnable")
        self.clock.advance(700)                                 # the short lease in the preview has lapsed too
        request = self.preview_request(who, "p5")
        core = preview.controller.inspect(request)
        reading = qa.inspect_for_operator(preview.controller, who.authority.resolver(), request)
        self.assertEqual(qa.render_operator_decision(core, verdict=who.authority.resolver().authorize(request)),
                         reading.text)                           # the object and the printed page say the same thing
        self.assertEqual((core.decision.outcome, core.decision.code), ("waiting", "ceiling-reached"))
        self.assertTrue(reading.text.startswith("NO ROOM: this request is not queued"), reading.text)
        self.assertEqual(reading.limiting_usage, "A 4/4")
        self.assertIn("Check pending cleanup with orla first.", reading.text)
        self.assertIn("Nothing was reserved, started or sent.", reading.text)

        # Step 2: one addressed REQUEST with everything the approver needs. It reserves nothing.
        escalation = qa.build_escalation_request(core, approver="chairman")
        self.assertEqual((escalation.message.message_type, escalation.message.to_role,
                          escalation.message.from_role), ("REQUEST", "chairman", "orchestrator"))
        self.assertEqual((escalation.operation, escalation.shortfall),
                         (request.identity, "lane A holds 4 of 4; this run needs 1 more"))
        self.assertEqual(parse_message(escalation.text), escalation.message)
        for needle in (ASK_MARK, "operation: op-p5/a1", "duration: 8h00m (lease 2h00m)",
                       "shortfall: lane A holds 4 of 4; this run needs 1 more", "pending cleanup: alloc-",
                       "lease expired, machine still held"):
            self.assertIn(needle, escalation.text)
        self.assertNotIn(VIEW_MARK, escalation.text)            # a board message is not the register page

        # Steps 3 and 4: the Chairman consults the Lead, rules, and the retry rechecks every limit itself.
        rehearsal = qa.rehearse_chairman_consultation(
            core, chairman="cleo", chairman_role="chairman", consulted="rita", consulted_title="Release Lead",
            lead_role="lead", lead_reply="Lane A is on the release's critical path; settle its expired lease "
                                         "first, then the lane has room.",
            ruling="assign-spare-capacity", rationale="Lane A is blocking r1 and the release has room.")
        self.assertEqual(rehearsal.steps, ("1. Explain the refusal", "2. Ask once", "3. Choose deliberately",
                                           "4. Retry explicitly"))
        self.assertEqual((rehearsal.explanation.outcome, rehearsal.explanation.limiting_usage),
                         ("no-room", "A 4/4"))
        self.assertEqual(rehearsal.consultation.grants, ())
        self.assertEqual(rehearsal.retry_operation, request.identity)
        self.assertEqual((rehearsal.consultation.chairman, rehearsal.consultation.consulted), ("cleo", "rita"))
        self.assertEqual(rehearsal.consultation.consult_message.reply_to, escalation.message.message_id)
        self.assertEqual((rehearsal.consultation.ruling_message.message_type,
                          rehearsal.consultation.ruling_message.reply_to),
                         ("DECISION", escalation.message.message_id))
        self.assertEqual((rehearsal.consultation.ruling, rehearsal.consultation.scope),
                         ("assign-spare-capacity", "lane:studio/A"))
        self.assertEqual(preview.provider.purchases, 4)

        # A ruling on the board grants nothing on its own: the identical retry is still refused.
        still_waiting = preview.controller.request(rehearsal.retry_request)
        self.assertEqual((still_waiting.outcome, still_waiting.code), ("waiting", "ceiling-reached"))
        self.assertEqual(preview.provider.purchases, 4)
        # Only a change applied through the protected control moves it; then the same identity gets its machine.
        preview.store.activate_policy(replace(preview.policy, version=2,
                                             ceilings={**preview.policy.ceilings, "lane:studio/A": 5}))
        retried = preview.controller.request(rehearsal.retry_request)
        self.assertEqual((retried.outcome, retried.reservation.operation_id), ("granted", "op-p5"))
        self.assertEqual(preview.provider.purchases, 5)

        # The record refuses the same over-ceiling request, and the operator text explains that refusal too.
        self.started(who, self.rita, "p5")                      # lane A is now full in Fleet as well
        self.assign("p6")
        blocked = who.coordinator.start(self.rita, self.request("p6"))
        self.assertEqual((blocked.status, blocked.code), ("waiting", "ceiling-reached"), blocked.detail)
        self.assertIsNone(blocked.allocation)
        with self.assertRaises(FleetQuotaRefused) as caught:
            who.fleet.record_handover(expired.allocation_id, new_holder="omar", authority_token="no-token")
        self.assertEqual(caught.exception.code, "not-authorised")
        explained = qa.explain_refusal(caught.exception)
        self.assertTrue(explained.heading.startswith("AUTHORITY REFUSED"), explained.heading)
        self.assertTrue(explained.steps[0].startswith("1. "))
        self.assertIn("Nothing was changed.", explained.text)

        # (c) An independent watcher acts on the same cleanup, and starts nothing to do it.
        purchases = self.provider.purchases
        watcher = CleanupWatcher(coordinator=who.recovery, store=FleetQuotaStore(self.store.path),
                                 guard=who.guard, work=self.work, clock=self.clock, actor="orla",
                                 authority_token=orla.token)
        sweep = watcher.sweep()
        self.assertIn((expired.allocation_id, "closed"), sweep.actions)
        self.assertEqual([(e.code, e.owner) for e in sweep.escalations], [("retained-storage", "rita")])
        self.assertEqual(self.provider.purchases, purchases)             # cleanup bought nothing
        self.assertEqual(self.store.allocation(expired.allocation_id).state, "released")
        self.assertEqual(who.coordinator.wake_status(DemandKey("studio", "p2")).pending, ())
        self.assertTrue(publisher.sync().ok)
        swept = hub.body_of(REPO, ISSUE)
        self.assertIn("| Pending cleanup | 0 |", swept)
        self.assertIn("| Running | 3 |", swept)
        self.assertIn("Retired allocations kept in this register: 2 (2 with retained storage awaiting cleanup)",
                      swept)

        # The disk is the last thing outstanding: removing it reconciles the cost and frees the budget.
        for allocation in (released, expired):
            self.provider.set_host(allocation.provider_host_id, storage_gib=0)
        final = watcher.sweep()
        self.assertEqual(final.complete, True, [e.detail for e in final.escalations])
        self.assertEqual(sorted(final.actions), sorted(((released.allocation_id, "storage-reconciled"),
                                                        (expired.allocation_id, "storage-reconciled"))))
        self.assertEqual([self.store.allocation(a.allocation_id).retained_storage_gib
                          for a in (released, expired)], [0, 0])
        self.assert_no_leak()


if __name__ == "__main__":
    unittest.main()
