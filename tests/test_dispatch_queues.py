"""TD-6b role queues: Q01-Q07 plus routing, span filters and CLI."""
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
import unittest

from otto.packs.delivery.dispatch_config import ObligationDeclaration
from otto.packs.delivery.dispatch_known_red import entry_from_mapping
from otto.packs.delivery.dispatch_ports import HealthObservation
from otto.packs.delivery.dispatch_queues import build_queue, build_obligations, queue_to_dict, role_queue
from otto.packs.delivery.dispatch_types import ActorKey, Finding, Signal, utc
from test_dispatch_events import CASES, scope_world
from test_dispatch_views import (
    DISPATCHER, END, HEALTHY, ORCH, WORKER, event, snapshot, state, v01_snapshot,
    at,
)

SRC = "transitions/dispatch/manifest.toml"
FIXTURE = json.loads((Path(__file__).parent / "fixtures/task_dispatch/td-6b/queues.json").read_text())
OWNER = ActorKey("role:workspace/owner", "session-owner", 1)


def signal(flag_id, scope, subject, owner, action="clear-flag"):
    key = subject if isinstance(subject, str) else (subject.logical_board, subject.event_id)
    return Signal(("workspace:fixture", "fixture-run", scope, flag_id, key),
                  scope, subject, (subject,), "dispatch.fixture", owner, action)


def declaration(ident, row):
    return ObligationDeclaration(ident, SRC, row["signal"], row["owner"],
                                 row["clear"], row["action"], row["due"],
                                 tuple(row["escalation"]))


class ContractFixtures(unittest.TestCase):
    def test_Q01(self):
        case = CASES["Q01"]
        flags = tuple(signal(row["kind"], row["scope"], f"subject-{i}", row["owner"])
                      for i, row in enumerate(case["input"]["signals"]))
        snap = snapshot()
        view = build_queue(snap, flags=flags)
        expected = case["expected"]
        self.assertEqual(view.counts_by_owner(), expected["base_queue_counts"])
        self.assertEqual(len(view.entries), expected["total_base_obligations"])
        identities = [e.identity for e in view.entries]
        self.assertEqual(len(set(identities)), len(identities))
        for row in case["input"]["signals"]:
            owners = [e.owner_role for e in view.entries
                      if e.signal_id in (row["kind"], row["kind"].lower().replace(" ", "-"))
                      or row["kind"] in e.obligation_id]
            self.assertEqual(owners, [row["owner"]], row["kind"])
        # Integrated path: real TD-4 pulse flags route exactly once each.
        pulse_snap = v01_snapshot()
        from otto.packs.delivery.dispatch_views import Window, pulse_view
        pulse = pulse_view(pulse_snap, Window(utc("2026-12-10T09:00:00Z"), utc(END)),
                           health=HEALTHY)
        integrated = build_queue(pulse_snap, flags=pulse.flags)
        self.assertEqual(len(integrated.entries), len(pulse.flags))
        self.assertEqual(
            sum(len(role_queue(integrated, role)) for role in integrated.counts_by_owner()),
            len(pulse.flags))

    def test_Q02(self):
        case = CASES["Q02"]
        scope = case["input"]["scope"]
        role = case["input"]["role_filter"]
        for expected in case["expected"]["checkpoints"]:
            with self.subTest(prefix=expected["prefix"]):
                world = scope_world(expected["prefix"])
                snap = world.read()
                counts_before = dict(world.counts)
                view = build_queue(snap, flags=(), now=snap.identity.observed_at)
                self.assertEqual(world.counts, counts_before)  # no queue-side read
                open_ids = sorted(str(e.subject.event_id) for e in view.entries)
                self.assertEqual(open_ids, sorted(expected["open_root_ids"]))
                for root_id, owner in expected["base_owner_per_root"].items():
                    mine = [e for e in view.entries if e.subject.event_id == root_id]
                    self.assertEqual(len(mine), 1, root_id)
                    self.assertEqual(mine[0].owner_role, owner)
                    in_role = [e for e in role_queue(view, owner, scope)
                               if e.subject.event_id == root_id]
                    self.assertEqual(len(in_role), 1)
                resolved = {s.subject.event_id for s in snap.scope_signals
                            if s.resolution is not None}
                self.assertEqual(sorted(resolved), sorted(expected["resolved_root_ids"]))
        # Pulse-computed flags must not double-route the same roots.
        world = scope_world(2)
        snap = world.read()
        view = build_queue(snap, now=snap.identity.observed_at)
        self.assertEqual(sorted(str(e.subject.event_id) for e in view.entries),
                         case["expected"]["after_first_two"])
        self.assertEqual(view.counts_by_owner(), {case["input"]["role_filter"]: 2})

    def test_Q03(self):
        case = CASES["Q03"]
        entry = entry_from_mapping(case["input"]["entry"])
        row = FIXTURE["known_red_expired"]
        self.assertEqual(row["escalation"], case["input"]["escalation_chain"])
        obligations = {"kr-duty": declaration("kr-duty", row)}
        view = build_queue(snapshot(), obligations, flags=(),
                           known_red_entries=(entry,),
                           known_red_steward=entry.steward,
                           now=case["input"]["now"])
        expected = case["expected"]
        self.assertEqual(len(view.entries), 1)
        entry_queue = view.entries[0]
        self.assertEqual(entry_queue.obligation_id, expected["id"])
        self.assertEqual(entry_queue.owner_role, expected["base_owner"])
        self.assertTrue(entry_queue.overdue)  # expired 12:00 + 30 min < 12:31
        up = role_queue(view, expected["escalation_visible_to"])
        self.assertEqual([e.identity for e in up], [entry_queue.identity])
        self.assertEqual(up[0].escalated_from, expected["base_owner"])
        self.assertEqual(role_queue(view, "lead"), ())  # one level up only
        self.assertEqual(view.counts_by_owner(), {expected["base_owner"]: 1})

    def test_Q04(self):
        task = "task:alpha/A"
        relay = event("answered", task, "a1", "10:00", "relay-1", who=DISPATCHER)
        finding = Finding("permission-refused", "fixture/cards.md",
                          "owner permission required", "owner",
                          "owner-decides-permission", task)
        blocked = snapshot(
            [relay],
            {task: state(task, "blocked", "HELD", holder=WORKER, mover=OWNER, attempt="a1")},
            findings=[finding])
        view = build_queue(blocked, flags=())
        mine = [e for e in view.entries if e.signal_id == "permission"]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0].owner_role, "owner")  # relay/handoff clear nothing
        self.assertEqual(mine[0].action, "owner-decides-permission")
        decided = snapshot([], {task: state(task, "proof", "HELD", holder=WORKER,
                                            mover=ORCH, attempt="a1")})
        self.assertEqual(build_queue(decided, flags=()).entries, ())

    def test_Q05(self):
        case = CASES["Q05"]
        task = "task:alpha/A"
        proof = event("proof", task, "a1", "10:32", case["input"]["latest_stop"])
        snap = snapshot([proof], {task: state(task, "proof", "HELD", holder=WORKER,
                                              proof=proof, mover=ORCH, attempt="a1")})
        obligations = {"nm-duty": declaration("nm-duty", FIXTURE["orchestrator_next_mover"])}
        view = build_queue(snap, obligations, flags=(),
                           next_mover_opportunities={task: case["input"]["elapsed_opportunities"]},
                           served_slots={task: case["input"]["served_slots"]})
        self.assertEqual(len(view.entries), 1)
        entry = view.entries[0]
        self.assertEqual(entry.due_basis, case["expected"]["due_basis"])
        self.assertEqual(entry.obligation.elapsed_opportunities, 2)
        self.assertEqual(entry.served_slots, 0)  # evidence only, not the basis
        self.assertTrue(entry.overdue)
        self.assertEqual(entry.owner_role, case["expected"]["base_owner"])
        self.assertIn(case["expected"]["root_event"], entry.obligation.evidence)
        self.assertIn(entry.action, case["expected"]["allowed_actions"])
        one = build_queue(snap, obligations, flags=(), next_mover_opportunities={task: 1})
        self.assertEqual(one.entries, ())
        # Joined TD-4 path: its flag and the derivation are one obligation.
        joined = build_queue(snap, next_mover_opportunities={task: 2})
        mine = [e for e in joined.entries if "NEXT MOVER" in e.obligation_id
                or e.signal_id == "orchestrator-next-mover"]
        self.assertEqual(len(mine), 1)

    def test_unknown_next_mover_count_preserves_known_sibling(self):
        tasks = ("task:alpha/A", "task:alpha/B", "task:alpha/C")
        snap = snapshot(states={t: state(t, "proof", "HELD", mover=ORCH) for t in tasks})
        counts = dict(zip(tasks, (None, 2, 1)))
        for flags in ((), None):
            with self.subTest(flags=flags):
                view = build_queue(snap, flags=flags, next_mover_opportunities=counts)
                movers = [e for e in view.entries if e.signal_id == "orchestrator-next-mover"]
                self.assertEqual([e.subject for e in movers], [tasks[1]])
                self.assertEqual(movers[0].obligation.elapsed_opportunities, 2)
                self.assertEqual(view.coverage, "unknown")

    def test_Q06(self):
        task_b, task_a = "task:alpha/B", "task:alpha/A"
        proof = event("proof", task_b, "b1", "10:50", "B-proof")
        reply = event("progress", task_b, "b1", "11:30", "B-progress")
        before = snapshot(
            [proof, reply],
            {task_b: state(task_b, "proof", "HELD", holder=WORKER, proof=proof,
                           mover=ORCH, attempt="b1"),
             task_a: state(task_a, "unheld", "CHECK")},
            findings=[Finding("condition-unconfirmed", "fixture/cards.md", "prose",
                              "orchestrator", "confirm-condition", task_a)])
        view = build_queue(before, health=HEALTHY)
        kinds = {e.signal_id for e in view.entries}
        self.assertIn("proof-waiting", kinds)
        self.assertIn("readiness-check", kinds)  # unrelated reply discharges nothing
        after = snapshot(
            [proof, reply],
            {task_b: state(task_b, "released", "READY"),
             task_a: state(task_a, "unheld", "READY")})
        after_view = build_queue(after, health=HEALTHY)
        self.assertEqual({e.signal_id for e in after_view.entries}
                         & {"proof-waiting", "readiness-check"}, set())

    def test_Q07(self):
        case = CASES["Q07"]
        entry = entry_from_mapping(case["input"]["known_red"])
        steward = case["input"]["known_red"]["steward"]
        view = build_queue(snapshot(), flags=(), known_red_entries=(entry,),
                           known_red_steward=steward, now="2026-12-10T11:00:00Z")
        self.assertEqual(len(view.entries), 1)
        self.assertEqual(view.entries[0].owner_role, case["expected"]["known_red_owner"])
        with self.assertRaises(ValueError) as err:
            build_queue(snapshot(), {}, flags=(signal(
                case["input"]["signal_without_rule"], "lane:alpha", "task:alpha/A",
                "orchestrator"),))
        self.assertIn(case["expected"]["config_error"], str(err.exception))
        # Unassigned projects stay in the workspace queue, out of lane spans.
        queued = build_queue(snapshot(), flags=(signal(
            "PLAN NOT ACTIVE", "project:beta", "project:beta", "orchestrator"),))
        self.assertEqual(len(queued.for_scope("workspace:fixture")), 1)
        self.assertEqual(queued.for_scope("lane:alpha"), ())


class RoutingAndCliTests(unittest.TestCase):
    def test_declaration_owner_action_and_escalation_win(self):
        obligations = {"plan-duty": ObligationDeclaration(
            "plan-duty", SRC, "plan-not-active", "orchestrator", "dispatch.plan-active",
            "activate-project", {"seconds": 60}, ("orchestrator", "lead"))}
        snap = snapshot()
        view = build_queue(snap, obligations, flags=(signal(
            "PLAN NOT ACTIVE", "project:beta", "project:beta", "someone-else"),),
            now=at("12:02"))
        entry = view.entries[0]
        self.assertEqual((entry.owner_role, entry.action), ("orchestrator", "activate-project"))
        self.assertTrue(entry.overdue)  # opened at snapshot time; +60s <= now? equal is due
        up = role_queue(view, "lead")
        self.assertEqual([e.identity for e in up], [entry.identity])

    def test_scope_and_role_filters(self):
        flags = (signal("PROOF WAITING", "project:alpha", "task:alpha/B", "orchestrator"),
                 signal("IDLE SLOTS", "lane:alpha", "lane:alpha", "dispatcher"))
        view = build_queue(snapshot(), flags=flags)
        self.assertEqual(len(view.for_scope("project:alpha")), 1)
        self.assertEqual(len(view.for_scope("lane:alpha")), 2)
        self.assertEqual(len(view.for_role("dispatcher", "lane:alpha")), 1)
        self.assertEqual(view.for_role("dispatcher", "project:alpha"), ())
        payload = queue_to_dict(view)
        self.assertEqual(payload["counts_by_owner"], {"dispatcher": 1, "orchestrator": 1})

    def test_cli_parser_and_dispatch(self):
        from otto.cli import _parser, _task_queue_dispatch
        args = _parser().parse_args(["task", "queue", "lane:alpha", "--owed-by", "orchestrator"])
        self.assertEqual(args.task_command, "queue")
        self.assertEqual(args.owed_by, "orchestrator")
        proof = event("proof", "task:alpha/B", "b1", "10:50", "B-proof")
        snap = snapshot([proof], {"task:alpha/B": state(
            "task:alpha/B", "proof", "HELD", holder=WORKER, proof=proof, mover=ORCH,
            attempt="b1")})
        workspace = SimpleNamespace(config=SimpleNamespace(dispatch=None), root=Path("."))
        out = io.StringIO()
        with redirect_stdout(out):
            code = _task_queue_dispatch(
                args, workspace, snapshot_provider=lambda ws: snap,
                health_provider=lambda ws: HEALTHY)
        self.assertEqual(code, 0)
        self.assertIn("OBLIGATION", out.getvalue())
        self.assertIn("owner=orchestrator", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = _task_queue_dispatch(
                _parser().parse_args(["task", "queue", "--json"]), workspace,
                snapshot_provider=lambda ws: snap, health_provider=lambda ws: HEALTHY)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(json.loads(out.getvalue())["counts_by_owner"]["orchestrator"], 1)

    def test_cli_refuses_without_opt_in(self):
        from otto.cli import _parser, _task_queue_dispatch
        workspace = SimpleNamespace(config=SimpleNamespace(dispatch=None), root=Path("."))
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = _task_queue_dispatch(_parser().parse_args(["task", "queue"]), workspace)
        self.assertEqual(code, 1)
        self.assertIn("dispatch-opted", err.getvalue())


if __name__ == "__main__":
    unittest.main()
