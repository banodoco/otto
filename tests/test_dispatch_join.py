"""Integrated join cases J01-J05 against the landed dispatch cards.

Every case drives real package interfaces with fake external ports only
(fake board transports, fake capacity store transport, fixed clock via
snapshot identity). No case skips because a module is missing, and no
case parses printed output: refusals are asserted on typed receipts and
findings, queues on typed entries.

Run: python3 -m unittest discover -s tests -p test_dispatch_join.py
"""
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from otto.packs.delivery.dispatch_capacity import CapacityRefusal
from otto.packs.delivery.dispatch_config import ObligationDeclaration
from otto.packs.delivery.dispatch_holders import charge_totals, project_holder
from otto.packs.delivery.dispatch_known_red import entry_from_mapping, evaluate_known_red
from otto.packs.delivery.dispatch_queues import build_queue, role_queue
from otto.packs.delivery.dispatch_types import AllocationCharge, Finding, utc
from otto.packs.delivery.dispatch_views import Window, flow_view, pulse_view, readiness_view, task_flags
from otto.transitions import invoke
from test_dispatch_admission import POOL, Rig, card, raw_manifest
from test_dispatch_commands import Fixture, raw_commands
from test_dispatch_events import (
    CASES, TASK, FakeProofs, actor_key, capacity_receipt, scope_world,
)
from test_dispatch_views import (
    DISPATCHER, END, HEALTHY, ORCH, WINDOW, WORKER,
    event as views_event, snapshot as views_snapshot, state as views_state,
    v01_snapshot,
)

WORKER_REF = "actor:alpha/worker-1/session-worker-1/g1"
ORCH_REF = "actor:alpha/orchestrator/session-orch-a/g1"
DISPATCHER_REF = "actor:alpha/dispatcher/session-dispatch-a/g1"
OWNER_REF = "actor:workspace/owner/session-owner/g1"
OWNER_KEY = actor_key(OWNER_REF)


def _retask(events, task, prefix):
    """Retarget fixture events at one task with fresh exact identities."""
    out = []
    for src in events:
        event = deepcopy(src)
        event["task"] = task
        event["event_id"] = prefix + "-" + event["event_id"]
        if event.get("attempt"):
            event["attempt"] = prefix + "-" + event["attempt"]
        event["causes"] = [prefix + "-" + cause for cause in event["causes"]]
        out.append(event)
    return out


class ContractFixtures(unittest.TestCase):
    def test_J01(self):
        # One real Rig snapshot (read_dispatch over fake HB boards) through
        # readiness, admission eligibility, pulse/flow state and writer
        # accounting, compared per card. Stamped row derives from D05's
        # real condition reader; active card carries a seeded durable
        # receipt so its allocation charge is real store state.
        d05 = CASES["D05"]["input"]
        stamp, condition = d05["stamp"], d05["condition"]
        ready, stamped, prose = TASK, "task:alpha/stamped", "task:alpha/prose"
        owner, active = "task:alpha/owner-only", "task:alpha/A-2"
        blocked, chatless, closed = (
            "task:alpha/B-1", "task:alpha/C-1", "task:alpha/closed")
        prose_condition = {**condition, "task": prose, "digest": "prose-v1"}
        cards = [
            card(ready),
            replace(card(stamped, row_order=1), conditions=(condition,),
                    card_digest=condition["card_digest"],
                    source_digest=condition["source_digest"]),
            replace(card(prose, row_order=2), conditions=(prose_condition,)),
            replace(card(owner, row_order=3, location="owner-computer"),
                    gate_owner=OWNER_KEY),
            card(active, row_order=4),
            card(blocked, row_order=5),
            card(chatless, row_order=6),
            replace(card(closed, row_order=7),
                    terminal_evidence={"verified_closure_receipt":
                                       "historical-closure-1"},
                    progress_closed=True),
        ]
        rig = Rig(self, cards=cards,
                  raw=raw_manifest(cap=2, lane_cap=2, route_cap=2, starts=4),
                  now=d05["now"])
        from test_dispatch_events import FakeAuthority
        rig.world.observation = replace(rig.world.observation,
                                        decision_stamps=[stamp])
        rig.world.authority = FakeAuthority(
            rig.world.actors, d05["authority_observation"],
            d05["evidence_observations"])
        chatless_event = {
            "version": 1, "event_id": "reserve-chat", "kind": "reserved",
            "run": "fixture-run", "actor": DISPATCHER_REF, "subject": ORCH_REF,
            "task": chatless, "attempt": "reserve-chat", "causes": [],
            "data": {"holder": ORCH_REF, "base": "b" * 40,
                     "repository": "fixture/one", "route": "web",
                     "binding": None, "operation_id": "reserve-chat",
                     "chatless_role": "role:alpha/orchestrator"},
            "observed_source": {"created_at": "2026-12-10T10:05:00Z"},
        }
        events = (_retask(CASES["E02"]["input"]["events"], active, "act")
                  + _retask(CASES["E01"]["input"]["events"][:3], blocked, "blk")
                  + [chatless_event])
        rig.set_events(events)
        rig.world.proofs = FakeProofs(extra=events)
        rig.world.proofs.closure_records.add(
            (closed, "historical-closure-1"))
        trace = CASES["A08"]["input"]["cap_one_trace"]["durable_commit"]
        receipt = capacity_receipt(trace, outcome="unknown",
                                   attempt="act-reserve-a1")
        rig.seed(replace(receipt, task=active, allocation_id="alloc-act",
                         expected_event_id="act-reserve-a1"))
        snap = rig.snapshot()
        # state, readiness (landed vocabulary: gate-owner cards WAIT),
        # next mover, writer charge -- per card, all four readers agree.
        expected = {
            ready: ("unheld", "READY", DISPATCHER_REF, 0),
            stamped: ("unheld", "READY", DISPATCHER_REF, 0),
            prose: ("unheld", "CHECK", DISPATCHER_REF, 0),
            owner: ("unheld", "WAITING", OWNER_REF, 0),
            active: ("active", "HELD", WORKER_REF, 1),
            blocked: ("blocked", "HELD", ORCH_REF, 0),
            chatless: ("chatless", "HELD", ORCH_REF, 0),
            closed: ("done", "DONE", None, 0),
        }
        readiness = {row.task: row.readiness for row in readiness_view(snap)}
        holders = {}
        for task, want in expected.items():
            state = snap.tasks[task]
            mover = state.next_mover.ref if state.next_mover else None
            self.assertEqual((state.state, state.readiness, mover,
                              state.writer_charge), want, task)
            self.assertEqual(readiness[task], want[1], task)
            projection = project_holder(state, now=snap.identity.observed_at)
            holders[task] = projection
            self.assertEqual((projection.state,
                              projection.next_mover.ref
                              if projection.next_mover else None,
                              projection.writer_charge),
                             (want[0], want[2], want[3]), task)
        self.assertEqual(charge_totals(holders.values()),
                         {"active": 1, "reserved": 0, "unknown": 0, "total": 1})
        # Admission eligibility before capacity: ready and stamped pass
        # candidate checks; the active charge fills the shared cap so
        # ready is admitted and stamped waits on shared-cap alone.
        plan = rig.plan(snapshot=snap)
        self.assertEqual([c.task for c in plan.admitted], [ready])
        self.assertEqual(plan.refusals[stamped],
                         ("shared-cap", "route-cap", "lane-cap"))
        self.assertEqual(plan.refusals[owner], ("execution-location",))
        self.assertEqual(plan.refusals[prose], ("custody-coverage-unknown",))
        self.assertIn("custody-conflict", plan.refusals[active])
        self.assertEqual(plan.refusals[blocked], ("task-not-ready",))
        self.assertEqual(plan.refusals[chatless], ("task-not-ready",))
        self.assertEqual(plan.refusals[closed], ("task-not-open",))
        self.assertEqual((plan.usage[POOL]["before"],
                          plan.usage[POOL]["projected"]), (1, 2))
        self.assertEqual(snap.tasks[stamped].readiness, "READY")
        # Pulse/flow writer accounting on the same snapshot agrees.
        window = Window.ending_at(snap.identity.observed_at)
        pulse = pulse_view(snap, window, health=HEALTHY)
        held = {row.task: (row.phase, row.writer_charge, row.next_mover)
                for row in pulse.levels["lane:alpha"].held}
        self.assertEqual(held, {
            active: ("active", 1, WORKER_REF),
            blocked: ("blocked", 0, ORCH_REF),
            chatless: ("chatless", 0, ORCH_REF),
        })
        flow = flow_view(snap, "lane:alpha", window, health=HEALTHY)
        self.assertEqual((flow.capacity.active, flow.capacity.reserved,
                          flow.capacity.unknown, flow.capacity.total,
                          flow.capacity.free), (1, 0, 0, 1, 1))
        self.assertEqual(pulse.capacity_by_scope["lane:alpha"].total, 1)
        self.assertEqual({f.identity[3] for f in pulse.flags},
                         {"NO CLOSE", "READINESS CHECK"})
        # R.2 missing J01 comparison: one real Rig fixture per fault
        # state, comparing snapshot, holder view (real projection),
        # admission refusal, flow and pulse against fixed values.
        # State 1 old fault on main: holder charge 0 / startable True
        # (this block's holder-charge assertion fails there).
        # State 2 old fault on main: holder mover = holder ORCH_REF
        # (this block's holder-mover assertion fails there).
        r1_events = deepcopy(CASES["E01"]["input"]["events"][:4])
        r1_progress = {
            "version": 1, "event_id": "r2-unadmitted-progress",
            "kind": "progress", "run": "fixture-run", "task": TASK,
            "attempt": "reserve-a1", "actor": WORKER_REF,
            "subject": WORKER_REF, "causes": ["block-b1"],
            "data": {"evidence_refs": ["observed-writer"],
                     "resumes": "block-b1", "binding": "worker-1/g1"},
            "observed_source": {"created_at": "2026-12-10T09:11:00Z"},
        }
        r1 = Rig(self, raw=raw_manifest())
        r1.world.proofs = FakeProofs(extra=r1_events + [r1_progress])
        r1.set_events(r1_events + [r1_progress])
        r1_snap = r1.snapshot()
        r1_state = r1_snap.tasks[TASK]
        self.assertEqual((r1_state.phase, r1_state.holder.ref,
                          r1_state.next_mover.ref, r1_state.writer_charge,
                          r1_state.charge_component, r1_state.possible_writer,
                          r1_state.allocation_unknown_reason),
                         ("resume-waiting", WORKER_REF, DISPATCHER_REF, 1,
                          "unknown", True, "missing-ticket"))
        r1_holder = project_holder(r1_state, now=r1_snap.identity.observed_at)
        self.assertEqual((r1_holder.state, r1_holder.holder.ref,
                          r1_holder.next_mover.ref, r1_holder.writer_charge,
                          r1_holder.charge_component,
                          r1_holder.allocation_unknown_reason,
                          r1_holder.startable, r1_holder.worker_eligible),
                         ("resume-waiting", WORKER_REF, DISPATCHER_REF, 1,
                          "unknown", "missing-ticket", False, False))
        r1_plan = r1.plan(snapshot=r1_snap)
        self.assertNotIn(TASK, [c.task for c in r1_plan.admitted])
        self.assertEqual(r1_plan.refusals[TASK], ("custody-coverage-unknown",))
        r1_window = Window.ending_at(r1_snap.identity.observed_at)
        r1_flow = flow_view(r1_snap, "lane:alpha", r1_window, health=HEALTHY)
        self.assertEqual((r1_flow.capacity.active, r1_flow.capacity.reserved,
                          r1_flow.capacity.unknown, r1_flow.capacity.total),
                         (0, 0, 1, 1))
        r1_pulse = pulse_view(r1_snap, r1_window, health=HEALTHY)
        self.assertEqual({row.task: (row.phase, row.writer_charge, row.next_mover)
                          for row in r1_pulse.levels["lane:alpha"].held},
                         {TASK: ("resume-waiting", 1, DISPATCHER_REF)})
        self.assertEqual((r1_pulse.capacity_by_scope["lane:alpha"].unknown,
                          r1_pulse.capacity_by_scope["lane:alpha"].total),
                         (1, 1))
        # State 2: chatless proof whose configured decider is another
        # actor (dispatcher) than the holder (orchestrator).
        r2_task = "task:alpha/C-1"
        r2_card = replace(card(r2_task, row_order=1),
                          proof_decider=actor_key(DISPATCHER_REF))
        r2_chatless = {
            "version": 1, "event_id": "r2-reserve-chat", "kind": "reserved",
            "run": "fixture-run", "actor": DISPATCHER_REF,
            "subject": ORCH_REF, "task": r2_task,
            "attempt": "r2-reserve-chat", "causes": [],
            "data": {"holder": ORCH_REF, "base": "b" * 40,
                     "repository": "fixture/one", "route": "web",
                     "binding": None, "operation_id": "r2-reserve-chat",
                     "chatless_role": "role:alpha/orchestrator"},
            "observed_source": {"created_at": "2026-12-10T10:05:00Z"},
        }
        r2_proof = {
            "version": 1, "event_id": "r2-proof-chat", "kind": "proof",
            "run": "fixture-run", "actor": ORCH_REF, "subject": ORCH_REF,
            "task": r2_task, "attempt": "r2-reserve-chat",
            "causes": ["r2-reserve-chat"],
            "data": {"repositories": [{
                "repository": "fixture/one", "head": "a" * 40,
                "base": "b" * 40, "branch": "task/alpha/C-1", "run": "c7",
                "attempt": 1, "conclusion": "success"}], "claims_left": []},
            "observed_source": {"created_at": "2026-12-10T10:06:00Z"},
        }
        r2 = Rig(self, cards=[card(row_order=0), r2_card],
                raw=raw_manifest())
        r2.world.proofs = FakeProofs(extra=[r2_chatless, r2_proof])
        r2.set_events([r2_chatless, r2_proof])
        r2_snap = r2.snapshot()
        r2_state = r2_snap.tasks[r2_task]
        self.assertEqual((r2_state.phase, r2_state.holder.ref,
                          r2_state.next_mover.ref,
                          r2_state.card.proof_decider.ref,
                          r2_state.writer_charge,
                          r2_state.reservation.data["binding"]),
                         ("proof", ORCH_REF, DISPATCHER_REF, DISPATCHER_REF,
                          0, None))
        r2_holder = project_holder(r2_state, now=r2_snap.identity.observed_at)
        self.assertEqual((r2_holder.state, r2_holder.holder.ref,
                          r2_holder.next_mover.ref, r2_holder.writer_charge,
                          r2_holder.charge_component, r2_holder.startable),
                         ("proof", ORCH_REF, DISPATCHER_REF, 0, None, False))
        r2_plan = r2.plan(snapshot=r2_snap)
        self.assertNotIn(r2_task, [c.task for c in r2_plan.admitted])
        self.assertEqual(r2_plan.refusals[r2_task], ("task-not-ready",))
        r2_window = Window.ending_at(r2_snap.identity.observed_at)
        r2_flow = flow_view(r2_snap, "lane:alpha", r2_window, health=HEALTHY)
        self.assertEqual((r2_flow.capacity.active, r2_flow.capacity.reserved,
                          r2_flow.capacity.unknown, r2_flow.capacity.total,
                          r2_flow.capacity.free),
                         (0, 0, 0, 0, 3))
        r2_pulse = pulse_view(r2_snap, r2_window, health=HEALTHY)
        self.assertEqual({row.task: (row.phase, row.writer_charge, row.next_mover)
                          for row in r2_pulse.levels["lane:alpha"].held},
                         {r2_task: ("proof", 0, DISPATCHER_REF)})
        self.assertEqual(r2_pulse.capacity_by_scope["lane:alpha"].total, 0)
        self._j01_cap_one_trace()

    def _j01_cap_one_trace(self):
        # A08 cap-one trace through the real durable store: at every
        # checkpoint admission, flow and pulse all account one charge,
        # the other allocation is refused, and no second post is sent.
        from test_dispatch_admission import (
            OperationIds, charge_tuple,
        )
        rig = Rig(self, raw=raw_manifest(cap=1, route_cap=1, lane_cap=1,
                                         starts=2), revision=7)
        plan = rig.plan()
        ids = OperationIds("alloc-a1", "ticket-a1", "reserve-a1")
        result = rig.commit(plan, "claim-a1", ids=ids)
        self.assertEqual(result.receipt.outcome, "unknown")
        e02 = CASES["E02"]["input"]["events"]
        other = "task:alpha/A-2"
        for step, events, components in (
                ("unknown", [], (0, 0, 1, 1, 0)),
                ("visible", e02[:1], (0, 1, 0, 1, 0)),
                ("reopen", e02[:1], (0, 1, 0, 1, 0)),
                ("lagging-frontier", [], (0, 0, 1, 1, 0)),
                ("started", e02, (1, 0, 0, 1, 0))):
            with self.subTest(step=step):
                rig.set_events(events)
                if step == "reopen":
                    snap0 = rig.snapshot()
                    with rig.store.guard(TASK) as guard:
                        rig.store.reconcile(guard, result.receipt, snap0)
                    rig.restart()
                snapshot = rig.snapshot()
                self.assertEqual(charge_tuple(snapshot), components)
                window = Window.ending_at(snapshot.identity.observed_at)
                flow = flow_view(snapshot, "lane:alpha", window,
                                 health=HEALTHY)
                self.assertEqual(flow.capacity.total, 1)
                pulse = pulse_view(snapshot, window, health=HEALTHY)
                self.assertEqual(
                    pulse.capacity_by_scope["lane:alpha"].total, 1)
                plan_now = rig.plan(snapshot=snapshot)
                self.assertIn("shared-cap", plan_now.refusals[other])
                with self.assertRaises(CapacityRefusal):
                    rig.commit(plan_now, "claim-other", task=other)
                self.assertTrue(rig.commit(plan, "claim-a1", ids=ids).replay)
                self.assertEqual(len(rig.sent), 1)

    def test_J02(self):
        # Real accept consumes the register before expiry (run stays
        # red); at the exact expiry instant the repair owner's queue
        # owns the obligation. Entry identity/owner/expiry are J02's;
        # its binding gate is the accept gate proof-result/<repo>.
        case = CASES["J02"]
        raw = raw_commands()
        raw["decision_kinds"].append({
            "id": "known-red", "source": "fixture/dispatch/manifest.toml",
            "resolver": "dispatch.known-red",
            "allowed_gate_ids": ["proof-result/fixture/one"],
            "authority": "fixture.command-authority"})
        raw["known_red"] = {
            "source": "fixture/dispatch/manifest.toml",
            "record_binding": "fixture.known-red",
            "steward": ORCH_REF, "matcher": "dispatch.known-red"}
        fixture = Fixture(self, raw=raw)
        fixture.history(red=True)
        refused = fixture.accept()
        self.assertFalse(refused.ok)
        self.assertEqual([g.code for g in refused.findings], ["proof-result"])
        self.assertEqual(fixture.venue.heads["fixture/one"], "b" * 40)
        entry_raw = deepcopy(case["input"]["entry"])
        entry_raw["bindings"] = [{"task": TASK,
                                  "gate": "proof-result/fixture/one",
                                  "candidate_sha": "a" * 40}]
        entry = entry_from_mapping(entry_raw)
        run_key = ("fixture/one", "c7", 1)
        fixture.runs[run_key] = replace(
            fixture.runs[run_key], check_id="windows-install",
            failure_signature="install-old-signature",
            failures=("test_install_old",))
        fixture.known_red = {"entries": (entry,),
                             "authorized_deciders": (entry.decider,)}
        accepted = fixture.accept()
        self.assertTrue(accepted.ok, accepted.missing)
        self.assertEqual(accepted.findings, ())
        self.assertIn("fixture/one:project/alpha", accepted.changed)
        self.assertEqual(fixture.venue.heads["fixture/one"], "a" * 40)
        self.assertEqual(fixture.snapshot().tasks[TASK].lifecycle, "done")
        self.assertTrue(fixture.runs[run_key].red)
        from otto.packs.delivery.dispatch_known_red import KnownRedObservation
        observation = KnownRedObservation(
            "fixture/one", "windows-install", ("test_install_old",),
            "install-old-signature", TASK, "proof-result/fixture/one",
            candidate_sha="a" * 40)
        before = evaluate_known_red(
            (entry,), observation, now=case["input"]["times"][0],
            steward=entry.steward, authorized_deciders=(entry.decider,))
        self.assertTrue(before.satisfied)
        self.assertEqual(before.entry_ids, ("KR-1",))
        self.assertEqual(before.test_result, "red")
        # Advance the clock to the exact expiry; check the queue.
        snap = views_snapshot()
        for moment, owner in ((case["input"]["times"][0], None),
                              (case["input"]["times"][1],
                               case["expected"]["at_expiry_queue_owner"])):
            view = build_queue(snap, flags=(), known_red_entries=(entry,),
                               known_red_steward=entry.steward, now=moment)
            if owner is None:
                self.assertEqual(view.entries, ())
            else:
                self.assertEqual([e.owner_role for e in view.entries], [owner])
                self.assertEqual(len(view.entries),
                                 case["expected"]["at_expiry_obligation_count"])
                self.assertEqual(view.entries[0].obligation_id,
                                 "known-red:KR-1:expired")
        at_expiry = evaluate_known_red(
            (entry,), observation, now=case["input"]["times"][1],
            steward=entry.steward, authorized_deciders=(entry.decider,))
        self.assertFalse(at_expiry.satisfied)
        self.assertEqual([(f.code, f.owner) for f in at_expiry.findings],
                         [("known-red-expired", "role:build-owner")])

    def test_J03(self):
        # Keep the E13/Q02 scope-ingress checks, then route every flag
        # the package actually emits (task_flags union over scenarios
        # plus scope pulse flags) through build_queue: exactly one base
        # entry per flag identity, owner preserved, escalation a view.
        for expected in CASES["E13"]["expected"]["checkpoints"]:
            with self.subTest(prefix=expected["prefix"]):
                world = scope_world(expected["prefix"])
                snap = world.read()
                counts_before = dict(world.counts)
                view = build_queue(snap, now=snap.identity.observed_at)
                self.assertEqual(world.counts, counts_before)
                oracle = next(c for c in CASES["Q02"]["expected"]["checkpoints"]
                              if c["prefix"] == expected["prefix"])
                self.assertEqual(sorted(str(e.subject.event_id)
                                        for e in view.entries),
                                 sorted(oracle["open_root_ids"]))
                for root_id, owner in oracle["base_owner_per_root"].items():
                    mine = [e for e in role_queue(view, owner)
                            if e.subject.event_id == root_id
                            and e.escalated_from is None]
                    self.assertEqual(len(mine),
                                     oracle["base_copies_per_root"][root_id])
                self.assertEqual(dict(snap.tasks), {})
                self.assertEqual(utc(snap.identity.observed_at),
                                 utc(CASES["E13"]["input"]["as_of"]))
        charges = tuple(AllocationCharge(
            f"alloc-{i}", "task:alpha/A", f"a{i}", "pool:p1", "lane:alpha",
            "web", "active") for i in range(3))
        proof61 = views_event("proof", "task:alpha/B", "b1", "10:58",
                              "B-proof-61")
        scenarios = [
            (v01_snapshot(), "lane:alpha", {}),
            (views_snapshot(states={"task:alpha/A": views_state(
                "task:alpha/A", "active", "HELD", holder=WORKER)},
                charges=charges), "lane:alpha", {}),
            (views_snapshot(states={"task:alpha/D": views_state(
                "task:alpha/D")}, limit=1), "lane:alpha", {}),
            (views_snapshot(states={"task:alpha/B": views_state(
                "task:alpha/B", "active", "HELD", holder=WORKER)}),
             "lane:alpha", {}),
            (views_snapshot(states={"task:alpha/B": views_state(
                "task:alpha/B", "proof", "HELD", holder=WORKER,
                proof=proof61, mover=ORCH)}), "project:alpha", {}),
            (views_snapshot(states={"task:alpha/B": views_state(
                "task:alpha/B", "stale", "HELD", holder=WORKER, charge=1)}),
             "project:alpha", {}),
            (views_snapshot(states={"task:alpha/A": views_state(
                "task:alpha/A", "unheld", "CHECK")}, limit=1, findings=[
                Finding("condition-unconfirmed", "fixture/cards.md", "prose",
                        "orchestrator", "confirm-condition",
                        "task:alpha/A")]), "lane:alpha", {}),
            (v01_snapshot(), "workspace:fixture",
             {"queued_projects": ("project:beta",)}),
            (views_snapshot(states={"task:alpha/B": views_state(
                "task:alpha/B", "proof", "HELD", holder=WORKER, mover=ORCH)}),
             "project:alpha",
             {"next_mover_opportunities": {"task:alpha/B": 2}}),
            (views_snapshot(states={"task:alpha/A": views_state(
                "task:alpha/A", "blocked", "HELD", holder=WORKER)}, findings=[
                Finding("projection-stale", "fixture/cards.md", "stale",
                        "records-owner", "regenerate", "task:alpha/A"),
                Finding("allocation-unknown", "fixture/cards.md", "unknown",
                        "admission-coordinator", "reconcile", "task:alpha/A"),
                Finding("capacity-coverage-unknown", "pool:p1", "unknown",
                        "admission-coordinator", "observe", None),
                Finding("known-red-expired", "KR-1", "expired",
                        "role:build-owner", "repair", "task:alpha/A"),
                Finding("known-red-unowned", "KR-2", "unowned", "steward",
                        "record-owner", "task:alpha/A"),
             ]), "lane:alpha", {}),
        ]
        from otto.packs.delivery.dispatch_ports import HealthObservation
        emitted = {}
        for snap, scope, extra in scenarios:
            flags = task_flags(snap, scope, WINDOW,
                               health_obs=HealthObservation("complete"),
                               **extra)
            view = build_queue(snap, flags=flags)
            self.assertEqual(len(view.entries), len(flags))
            identities = [e.identity for e in view.entries]
            self.assertEqual(len(set(identities)), len(identities))
            for flag in flags:
                mine = [e for e in view.entries
                        if e.identity == ("obligation", *flag.identity)]
                self.assertEqual(len(mine), 1, flag.identity)
                self.assertEqual(mine[0].owner_role, flag.owner_role)
                emitted[flag.identity[3]] = flag.owner_role
            self.assertEqual(sum(view.counts_by_owner().values()),
                             len(view.entries))
        scope_snap = scope_world(2).read()
        scope_pulse = pulse_view(
            scope_snap, Window.ending_at(scope_snap.identity.observed_at),
            health=HEALTHY)
        for flag in scope_pulse.flags:
            emitted.setdefault(flag.identity[3], flag.owner_role)
        self.assertEqual(emitted, {
            "ALLOCATION UNKNOWN": "admission-coordinator",
            "CAPACITY UNKNOWN": "admission-coordinator",
            "EMPTY QUEUE": "orchestrator",
            "EXPIRED KNOWN RED": "role:build-owner",
            "IDLE SLOTS": "dispatcher",
            "INVALID KNOWN RED": "steward",
            "NO CLOSE": "lead",
            "ORCHESTRATOR NEXT MOVER": "orchestrator",
            "OVER CAP": "orchestrator",
            "PLAN NOT ACTIVE": "orchestrator",
            "PROJECTION STALE": "records-owner",
            "PROOF WAITING": "orchestrator",
            "READINESS CHECK": "orchestrator",
            "SILENT CHATS": "orchestrator",
            "TOOL-FAULT": "role:release-fixture/lead",
            "UNANSWERED ASK": "role:release-fixture/lead",
        })
        # Escalation is a distinct labelled view of the same identity.
        declaration = ObligationDeclaration(
            "proof-duty", "transitions/dispatch/manifest.toml",
            "proof-waiting", "orchestrator", "dispatch.proof-waiting",
            "accept-release-or-resume-proof", {"seconds": 60},
            ("orchestrator", "lead"))
        obligations = {"proof-duty": declaration}
        proof = views_event("proof", "task:alpha/B", "b1", "10:50", "B-proof")
        proof_snap = views_snapshot([proof], {"task:alpha/B": views_state(
            "task:alpha/B", "proof", "HELD", holder=WORKER, proof=proof,
            mover=ORCH, attempt="b1")})
        proof_flags = [f for f in task_flags(
            proof_snap, "project:alpha", WINDOW,
            health_obs=HealthObservation("complete"))
            if f.identity[3] == "PROOF WAITING"]
        self.assertEqual(len(proof_flags), 1)
        view = build_queue(proof_snap, obligations,
                           flags=tuple(proof_flags), now=utc(END))
        self.assertEqual(len(view.entries), 1)
        base = view.entries[0]
        self.assertTrue(base.overdue)
        self.assertEqual(view.counts_by_owner(), {"orchestrator": 1})
        up = role_queue(view, "lead")
        self.assertEqual([e.identity for e in up], [base.identity])
        self.assertEqual(up[0].escalated_from, "orchestrator")
        self.assertEqual([e.escalated_from
                          for e in role_queue(view, "orchestrator")], [None])
        early = build_queue(proof_snap, obligations,
                            flags=tuple(proof_flags),
                            now=proof.evidence.created_at)
        self.assertFalse(early.entries[0].overdue)
        self.assertEqual(role_queue(early, "lead"), ())

    def test_J04(self):
        # Command entry paths through the real transition runner
        # (otto.transitions.invoke -> declared dispatch commands):
        # success, dry-run, typed refusals and an unknown transition.
        # One registered reader serves each invocation exactly once.
        # Assertions read typed Receipt fields, never printed output.
        fixture = Fixture(self)
        before = fixture.reader_calls
        dry = fixture.claim(dry_run=True)
        self.assertTrue(dry.ok, dry.missing)
        self.assertEqual(dry.status, "dry-run")
        self.assertEqual(dry.planned_posts, ("guarded worker reservation",))
        self.assertEqual(fixture.reader_calls - before, 1)
        self.assertEqual(fixture.rig.sent, [])
        before = fixture.reader_calls
        claimed = fixture.claim()
        self.assertTrue(claimed.ok, claimed.missing)
        self.assertEqual(len(claimed.posted), 1)
        self.assertEqual(fixture.reader_calls - before, 1)
        before = fixture.reader_calls
        released = fixture.release()
        self.assertTrue(released.ok, released.missing)
        self.assertEqual(fixture.reader_calls - before, 1)
        self.assertEqual(fixture.snapshot().tasks[TASK].phase, "released")

        refused_fixture = Fixture(self)
        refused_fixture.history(red=True)
        before = refused_fixture.reader_calls
        refused = refused_fixture.accept()
        self.assertFalse(refused.ok)
        self.assertEqual([g.code for g in refused.findings], ["proof-result"])
        self.assertEqual(refused_fixture.reader_calls - before, 1)
        self.assertEqual(refused_fixture.venue.heads["fixture/one"], "b" * 40)
        session_fixture = Fixture(self)
        before = session_fixture.reader_calls
        bad_session = session_fixture.claim(session="no-such-session")
        self.assertFalse(bad_session.ok)
        self.assertEqual([g.code for g in bad_session.findings],
                         ["actor-not-allowed"])
        self.assertEqual(session_fixture.reader_calls - before, 1)
        before = refused_fixture.reader_calls
        with self.assertRaises(ValueError):
            invoke(refused_fixture.workspace, "task-nope", ())
        self.assertEqual(refused_fixture.reader_calls - before, 0)

        proof_fixture = Fixture(self)
        proof_fixture.history()
        before = proof_fixture.reader_calls
        accepted = proof_fixture.accept()
        self.assertTrue(accepted.ok, accepted.missing)
        self.assertEqual(accepted.status, "applied")
        self.assertEqual(proof_fixture.reader_calls - before, 1)
        self.assertEqual(proof_fixture.snapshot().tasks[TASK].lifecycle,
                         "done")
        # CLI entry paths share the same one-reader rule: the snapshot
        # provider is called exactly once per invocation, with no
        # secondary read and no posts. Printed output is discarded.
        from otto.cli import _parser, _task_queue_dispatch, _task_views_dispatch
        for expected in CASES["E13"]["expected"]["checkpoints"]:
            with self.subTest(prefix=expected["prefix"]):
                world = scope_world(expected["prefix"])
                calls = []

                def provider(workspace, world=world, calls=calls):
                    calls.append(1)
                    return world.read()

                workspace = SimpleNamespace(
                    root=Path("."), config=SimpleNamespace(dispatch=None))
                with redirect_stdout(io.StringIO()):
                    code = _task_queue_dispatch(
                        _parser().parse_args(
                            ["task", "queue", "release:fixture", "--json"]),
                        workspace, snapshot_provider=provider,
                        health_provider=lambda ws: HEALTHY)
                self.assertEqual(code, 0)
                self.assertEqual(len(calls), 1)
                self.assertEqual(world.posts, [])
        snap = v01_snapshot()
        workspace = SimpleNamespace(config=SimpleNamespace(dispatch=None),
                                    root=Path("."))
        for argv in (("task", "ready", "lane:alpha"),
                     ("task", "flow", "lane:alpha"),
                     ("task", "pulse")):
            calls = []

            def counting(ws, calls=calls):
                calls.append(1)
                return snap

            with redirect_stdout(io.StringIO()):
                code = _task_views_dispatch(
                    _parser().parse_args(list(argv)), workspace,
                    snapshot_provider=counting,
                    health_provider=lambda ws: HEALTHY)
            self.assertEqual(code, 0)
            self.assertEqual(len(calls), 1)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            refused_code = _task_views_dispatch(
                _parser().parse_args(["task", "pulse"]), workspace)
            queue_refused = _task_queue_dispatch(
                _parser().parse_args(["task", "queue"]), workspace)
        self.assertEqual((refused_code, queue_refused), (1, 1))

    def test_J05(self):
        # Real holder projections joined with readiness and admission
        # eligibility on one Rig snapshot sequence: active -> released
        # (READY, dispatcher mover, custody cleared), owner-only
        # (owner mover from the start, never worker-admitted), done
        # (no mover, not startable).
        released_task = "task:alpha/A-rel"
        owner_task = "task:alpha/A-owner"
        done_task = "task:alpha/A-done"
        cards = [
            card(released_task),
            replace(card(owner_task, location="owner-computer"),
                    gate_owner=OWNER_KEY),
            replace(card(done_task),
                    terminal_evidence={"verified_closure_receipt":
                                       "historical-closure-1"},
                    progress_closed=True),
        ]
        rig = Rig(self, cards=cards, raw=raw_manifest())
        rig.world.proofs.closure_records.add(
            (done_task, "historical-closure-1"))

        def projections(snapshot):
            return {task: project_holder(snapshot.tasks[task],
                                         now=snapshot.identity.observed_at)
                    for task in (released_task, owner_task, done_task)}

        events = _retask(CASES["E02"]["input"]["events"], released_task, "rel")
        rig.set_events(events)
        rig.world.proofs = FakeProofs(extra=events)
        rig.world.proofs.closure_records.add(
            (done_task, "historical-closure-1"))
        snap = rig.snapshot()
        proj = projections(snap)[released_task]
        self.assertEqual((proj.state, proj.holder.ref, proj.attempt,
                          proj.next_mover.ref, proj.writer_charge,
                          proj.charge_component, proj.startable),
                         ("active", WORKER_REF, "rel-reserve-a1",
                          WORKER_REF, 1, "active", False))
        self.assertEqual(snap.tasks[released_task].writer_charge, 1)
        plan = rig.plan(snapshot=snap)
        self.assertEqual(plan.refusals[released_task],
                         ("custody-coverage-unknown",))
        events = _retask(CASES["E04"]["input"]["events"], released_task, "rel")
        rig.set_events(events)
        rig.world.proofs = FakeProofs(extra=events)
        rig.world.proofs.closure_records.add(
            (done_task, "historical-closure-1"))
        snap = rig.snapshot()
        all_proj = projections(snap)
        rel = all_proj[released_task]
        self.assertEqual((snap.tasks[released_task].state,
                          snap.tasks[released_task].readiness),
                         ("released", "READY"))
        self.assertEqual((rel.state, rel.lifecycle, rel.holder, rel.attempt,
                          rel.next_mover.ref, rel.writer_charge,
                          rel.startable, rel.worker_eligible),
                         ("released", "open", None, None, DISPATCHER_REF,
                          0, True, True))
        own = all_proj[owner_task]
        self.assertEqual((snap.tasks[owner_task].state,
                          snap.tasks[owner_task].readiness),
                         ("unheld", "WAITING"))
        self.assertEqual((own.state, own.lifecycle, own.holder, own.attempt,
                          own.next_mover.ref, own.writer_charge,
                          own.startable, own.worker_eligible),
                         ("unheld", "open", None, None, OWNER_REF, 0,
                          False, False))
        done = all_proj[done_task]
        self.assertEqual((snap.tasks[done_task].state,
                          snap.tasks[done_task].readiness),
                         ("done", "DONE"))
        self.assertEqual((done.state, done.lifecycle, done.holder,
                          done.attempt, done.next_mover, done.writer_charge,
                          done.startable, done.worker_eligible),
                         ("done", "done", None, None, None, 0, False, False))
        self.assertEqual(charge_totals(all_proj.values()),
                         {"active": 0, "reserved": 0, "unknown": 0,
                          "total": 0})
        for task, projection in all_proj.items():
            state = snap.tasks[task]
            self.assertEqual(projection.next_mover, state.next_mover, task)
            self.assertEqual(projection.writer_charge,
                             state.writer_charge, task)
        plan = rig.plan(snapshot=snap)
        self.assertEqual([c.task for c in plan.admitted], [released_task])
        self.assertEqual(plan.refusals[owner_task], ("execution-location",))
        self.assertEqual(plan.refusals[done_task], ("task-not-open",))


if __name__ == "__main__":
    unittest.main()
