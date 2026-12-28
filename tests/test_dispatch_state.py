"""Shared snapshot readiness, scope, capacity, and D05 fixtures."""
from copy import deepcopy
from dataclasses import replace
import unittest

from otto.packs.boards import boards
from otto.packs.delivery.dispatch_ports import resolve_actor
from otto.packs.delivery.dispatch_types import ScopeGraph
from test_dispatch_events import (
    CASES, FIXTURES, TASK, BOARD, RUN, EXTRA, World, FakeCapacity,
    actor_key, task_actors, fixture_card, capacity_receipt,
)


class ContractFixtures(unittest.TestCase):
    def test_E03(self):
        row = CASES["E03"]
        cards = [fixture_card(), fixture_card("task:alpha/A-2", dependencies=(TASK,))]
        world = World(row["input"]["events"], cards=cards)
        snap = world.read()
        task = snap.tasks[TASK]
        self.assertEqual(task.state, row["expected"]["task"]["state"])
        self.assertIsNone(task.next_mover)
        self.assertEqual(task.writer_charge, 0)
        self.assertEqual(task.readiness, "DONE")
        self.assertEqual(snap.tasks["task:alpha/A-2"].readiness, "READY")
        self.assertIn("projection-stale", [f.code for f in snap.findings])
        self.assertFalse(any(f.code == "projection-stale" and f.blocking for f in snap.findings))
        world.assert_one_read(self)

    def test_E04(self):
        row = CASES["E04"]
        world = World(row["input"]["events"], cards=())
        snap = world.read()
        task = snap.tasks[TASK]
        self.assertEqual(task.lifecycle, "removed")
        self.assertEqual(task.state, "released")
        self.assertIsNone(task.card)
        self.assertIsNone(task.holder)
        self.assertIsNone(task.attempt)
        self.assertEqual(task.writer_charge, 0)
        self.assertEqual(list(task.notes), row["expected"]["notes"])
        world.assert_one_read(self)

    def test_E06(self):
        row = CASES["E06"]
        card = fixture_card(terminal_evidence=row["input"]["record_terminal"], progress_closed=True)
        world = World(row["input"]["events"], cards=[card])
        snap = world.read()
        state = snap.tasks[TASK]
        self.assertEqual(state.readiness, "DONE")
        self.assertEqual(state.writer_charge, 0)
        self.assertIsNone(state.holder)
        self.assertIsNone(state.attempt)
        self.assertIsNone(state.next_mover)
        self.assertEqual(state.terminal_evidence, row["expected"]["terminal_evidence"])

    def test_E08(self):
        row = CASES["E08"]
        actors = task_actors()
        same = []
        for left, right in row["input"]["comparisons"]:
            a = resolve_actor(actors, left, "project:alpha")
            b = resolve_actor(actors, right, "project:alpha")
            same.append(a is not None and a == b)
        self.assertEqual(same, row["expected"]["same_actor"])
        self.assertIsNone(resolve_actor(actors, "unregistered-session", "project:alpha"))
        reserve, proof = deepcopy(CASES["E01"]["input"]["events"][0]), deepcopy(CASES["E01"]["input"]["events"][5])
        orch = FIXTURES["fixture_context"]["actors"]["orchestrator"]
        reserve["subject"] = orch
        reserve["data"].update(holder=orch, binding=None, chatless_role="role:alpha/orchestrator")
        reserve["data"].pop("admission_ticket")
        proof.update(actor=orch, subject=orch, causes=["reserve-a1"])
        world = World([reserve, proof], extra_proofs=[proof])
        snap = world.read()
        self.assertEqual(snap.tasks[TASK].state, "proof")
        self.assertEqual(snap.tasks[TASK].holder.ref, orch)
        self.assertEqual(snap.tasks[TASK].writer_charge, 0)

    def test_E09(self):
        row = CASES["E09"]
        inp = row["input"]
        graph = ScopeGraph("workspace:fixture", {inp["release"]: list(inp["lanes"])},
                           inp["lanes"], inp["projects"], inp["operational_owners"])
        self.assertEqual(len(graph.tasks_for(inp["release"])), row["expected"]["release_unique_tasks"])
        self.assertEqual(len(graph.tasks_for(graph.workspace)), row["expected"]["workspace_unique_tasks"])
        self.assertEqual(list(graph.unassigned), row["expected"]["unassigned"])
        world = World(cards=[fixture_card(task) for tasks in inp["projects"].values() for task in tasks], graph=graph)
        snap = world.read()
        self.assertEqual(len(snap.tasks), 3)
        self.assertIn(("scope-owner-ambiguous", TASK), [(f.code, f.task) for f in snap.findings])
        self.assertEqual(snap.tasks[TASK].readiness, "CHECK")

    def test_E11(self):
        world = World(CASES["E02"]["input"]["events"][:1], pool=True, capacity=FakeCapacity(), fail_page=2)
        for i in range(1002, 1102):
            msg = boards.BoardMessage(RUN, f"info-{i}", "dispatcher", "dispatcher", "STATUS", None,
                                      "informational only", "session-dispatch-a", "session-dispatch-a")
            time = "2026-12-10T09:10:00Z"
            world.native.append({"id": i, "body": boards.format_message(msg, extra_types=EXTRA),
                "user": {"login": "fixture-dispatcher"}, "created_at": time, "updated_at": time})
        snap = world.read()
        self.assertFalse(snap.coverage[BOARD].complete)
        self.assertIn("board-incomplete", [f.code for f in snap.findings])
        self.assertEqual(snap.tasks[TASK].readiness, "CHECK")
        self.assertEqual(snap.allocations["pool:p1"].coverage, "unknown")
        self.assertIsNone(snap.allocations["pool:p1"].free)
        self.assertEqual(len(world.transport.calls), 3)
        world.assert_one_read(self)

    def test_D05(self):
        row = CASES["D05"]
        base = row["input"]
        for mutation in [None, *base["variants"]]:
            with self.subTest(variant=mutation["id"] if mutation else "valid"):
                values = deepcopy(base)
                if mutation:
                    components = mutation["path"].lstrip("/").split("/")
                    target = values
                    for part in components[:-1]:
                        target = target[part]
                    if mutation["op"] == "remove":
                        del target[components[-1]]
                    else:
                        target[components[-1]] = mutation["value"]
                condition = values["condition"]
                task = base["card_state"]["task"]
                card = fixture_card(task, conditions=(condition,), card_digest=condition["card_digest"],
                                    source_digest=condition["source_digest"])
                world = World(cards=[card], condition=values["authority_observation"],
                    condition_evidence=values["evidence_observations"], stamps=[values["stamp"]], now=values["now"])
                snap = world.read()
                state = snap.tasks[task]
                self.assertEqual(state.readiness, "CHECK" if mutation else "READY")
                self.assertIsNone(state.holder)
                self.assertIsNone(state.attempt)
                self.assertEqual(snap.events, ())
                if not mutation:
                    self.assertEqual(snap.decisions[(task, condition["gate"], condition["id"])],
                                     row["expected"]["satisfied_by"])
                else:
                    self.assertIn("condition-unconfirmed", {f.code for f in snap.findings})
                world.assert_one_read(self)

    def test_D05_typed_attempt_free_decision_and_revocation(self):
        values = CASES["D05"]["input"]
        stamp, condition = values["stamp"], values["condition"]
        task = stamp["task"]
        card = fixture_card(task, conditions=(condition,))
        record = {"version": 1, "event_id": "condition-recorded", "kind": "decision-recorded",
                  "run": RUN, "task": task, "actor": stamp["decider"], "subject": stamp["id"],
                  "causes": [], "data": deepcopy(stamp),
                  "observed_source": {"created_at": stamp["issued_at"]}}
        revoked = deepcopy(record)
        revoked.update(event_id="condition-revoked", kind="decision-revoked", causes=["condition-recorded"])
        revoked["data"]["revoked"] = True
        revoked["observed_source"]["created_at"] = "2026-12-10T10:01:00Z"
        for events, expected in (([record], "READY"), ([record, revoked], "CHECK")):
            world = World(events, cards=[card], condition=values["authority_observation"],
                          condition_evidence=values["evidence_observations"], extra_proofs=events, now=values["now"])
            snapshot = world.read()
            self.assertEqual(snapshot.tasks[task].readiness, expected)
            self.assertEqual(len(snapshot.events), len(events))
            self.assertIsNone(snapshot.tasks[task].attempt)

    def test_A08_capacity_observation(self):
        case = CASES["A08"]
        trace = case["input"]["cap_one_trace"]
        want = {row["step"]: row for row in case["expected"]["cap_one_trace"]["observations"]}
        events = {e["event_id"]: e for e in CASES["E02"]["input"]["events"]}
        cards = [fixture_card(trace["candidate"]), fixture_card(trace["other_candidate"])]
        for row in trace["observations"]:
            with self.subTest(step=row["step"]):
                receipt = capacity_receipt(trace["durable_commit"], outcome=row["receipt_outcome"],
                                           link=row["verified_event_link"])
                observer = FakeCapacity([receipt], revision=row["store_revision"])
                world = World([events[i] for i in row["board_event_ids"]], cards=cards,
                              pool=True, capacity=observer)
                snap = world.read()
                projection = snap.allocations[trace["pool"]]
                expected = want[row["step"]]
                self.assertEqual((projection.active, projection.reserved, projection.unknown,
                                  projection.total_charge, projection.free),
                                 tuple(expected[k] for k in ("active", "reserved", "unknown", "total_charge", "free")))
                self.assertEqual([charge.allocation_id for charge in projection.charges], expected["allocation_ids"])
                self.assertEqual(snap.tasks[TASK].attempt is not None, expected["visible_reservation"])
                self.assertEqual(snap.tasks[trace["other_candidate"]].readiness, "READY")
                self.assertEqual(sum(projection.used_starts.values()), expected["used_starts"])
                self.assertEqual(len(observer.calls), 1)
                world.assert_one_read(self)
        valid = capacity_receipt(trace["durable_commit"], outcome="unknown")
        for observer in (None, FakeCapacity([valid], identity=None), FakeCapacity([valid], coverage="partial"),
                         FakeCapacity([replace(valid, admission_ticket="foreign-ticket")]),
                         FakeCapacity([valid], wrong_frontier=True)):
            with self.subTest(observer=observer):
                world = World([events["reserve-a1"]], cards=cards, pool=True, capacity=observer)
                snap = world.read()
                p = snap.allocations[trace["pool"]]
                self.assertEqual(p.coverage, "unknown")
                self.assertIsNone(p.free)
                self.assertGreaterEqual(p.total_charge, 1)
                if observer is not None:
                    self.assertEqual(len(observer.calls), 1)
                world.assert_one_read(self)

    def test_snapshot_is_immutable(self):
        snap = World(CASES["E02"]["input"]["events"]).read()
        with self.assertRaises(TypeError):
            snap.tasks[TASK] = None
        with self.assertRaises(TypeError):
            snap.events[0].data["base"] = "a"*40
        with self.assertRaises(TypeError):
            snap.coverage[BOARD].frontier[177] = 0

    def test_release_open_and_owner_only_movers(self):
        events = CASES["E04"]["input"]["events"]
        for owner in (None, actor_key(FIXTURES["fixture_context"]["actors"]["owner"])):
            snapshot = World(events, cards=[fixture_card(gate_owner=owner)]).read()
            state = snapshot.tasks[TASK]
            self.assertIsNone(state.holder)
            self.assertIsNone(state.attempt)
            self.assertEqual(state.writer_charge, 0)
            self.assertEqual(state.next_mover, owner or state.card.dispatcher)
            self.assertEqual(state.readiness, "WAITING" if owner else "READY")
