"""R.4: ordinary queue/pulse consume the declared HB schedule, not served ticks."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path

from otto.cli import _parser, _task_queue_dispatch, _task_views_dispatch
from otto.config import load_workspace
from otto.declarations import RuleEntry, RuleRegistry, StateRead
from otto.packs.delivery.dispatch_ports import HealthObservation
from otto.packs.delivery.dispatch_types import ActorBinding, ActorKey, ScopeSignal
from test_dispatch_views import DISPATCHER, ORCH, RUN, WORKER, at, event, snapshot, state

SRC = "transitions/dispatch/manifest.toml"
TASKS = ("task:alpha/A", "task:alpha/B", "task:alpha/C")
UNKNOWN = ActorKey("role:alpha/orchestrator", "session-orch-other", 1)
FIXTURES = {}

MANIFEST = """
version = 1
[bindings]
source = "fixture"
cards = "fixture.cards"
actors = "fixture.actors"
authority = "fixture.authority"
boards = "fixture.boards"
proofs = "fixture.proofs"
[scope]
source = "fixture"
workspace = "workspace:fixture"
release_lane_relation = "includes-lane"
lane_project_relation = "includes-project"
task_owner_binding = "fixture.owner"
[[forms]]
id = "reserved"
source = "fixture"
board_type = "RESERVE"
event_kind = "reserved"
schema = "dispatch.reserved-form"
formatter = "dispatch.reserved-format"
[[statuses]]
id = "unheld"
source = "fixture"
terminal = false
next_mover = "dispatch.context-mover"
charge = "dispatch.context-charge"
[[moves]]
id = "reserve"
source = "fixture"
event = "reserved"
from = ["unheld"]
to = "unheld"
guard = "dispatch.move-authorized"
[readiness]
source = "fixture"
rules = []
condition_decision = "condition-confirmed"
[[decision_kinds]]
id = "condition-confirmed"
source = "fixture"
resolver = "dispatch.condition-confirmed"
allowed_gate_ids = ["readiness/manual-1"]
authority = "dispatch.condition-authority"
[cadence]
source = "fixture-host-schedule"
slot_table = "fixture.slots"
"""


def route(signal, owner, action, due):
    common = (f'source = "{SRC}"\nowner = "{owner}"\n'
              f'clear = "dispatch.fixture-clear"\naction = "{action}"\n')
    return (f'\n[[signals]]\nid = "{signal}"\npredicate = "dispatch.fixture-predicate"\n'
            f'subject_key = "dispatch.fixture-subject"\n{common}[signals.due]\n{due}\n'
            f'[[obligations]]\nid = "{signal}-duty"\nsignal = "{signal}"\n'
            f'{common}escalation = []\n[obligations.due]\n{due}\n')


def binding(key, role):
    return ActorBinding(key, (key.session_ref,), "fixture", role, key.session_ref,
                        ("project:alpha",), "authority:" + role)


def slot_row(key, role, minutes, delay):
    return {"role": role, "run": RUN, "binding_id": key.session_ref,
            "generation": key.binding_generation, "session": key.session_ref,
            "timezone": "UTC", "recurrence": "hourly", "due_minutes": minutes,
            "scope": "project:alpha", "check_in": "fixture/check-in.md",
            "resource_policy": "fixture-only", "slot_lateness_minutes": delay}


def fixture_registry(workspace):
    fixture = FIXTURES[str(workspace.root)]
    return RuleRegistry(readers={
        "dispatch.snapshot": RuleEntry(fixture.read_snapshot),
        "dispatch.health": RuleEntry(lambda invocation: HealthObservation("complete")),
        "fixture.slots": RuleEntry(fixture.read_slots),
    })


class OrdinaryScheduleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        FIXTURES[str(root)] = self
        self.addCleanup(lambda: FIXTURES.pop(str(root), None))
        (root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "fixture"\nskill_namespace = "fixture-"\n'
            '[adapters]\nmodule = "reader.py"\n[transitions]\ndirectory = "transitions"\n'
            'rules = "rules"\n[boards.types]\n'
            'RESERVE = "Reserve an attempt.\\n@body-fields: payload"\n'
            '[dispatch]\nmanifest = "' + SRC + '"\n', encoding="utf-8")
        (root / "reader.py").write_text(
            "from test_dispatch_queue_schedule import fixture_registry\n"
            "def rules(workspace):\n    return fixture_registry(workspace)\n", encoding="utf-8")
        path = root / SRC
        path.parent.mkdir(parents=True)
        path.write_text(MANIFEST
            + route("orchestrator-next-mover", "orchestrator", "perform-named-transition-or-release",
                    'elapsed_opportunities = 2\nrole = "orchestrator"')
            + route("unanswered-ask", "dispatcher", "clear-ask",
                    'elapsed_opportunities = 2\nrole = "dispatcher"')
            + route("no-close", "lead", "dispose-held-work", "seconds = 3600"), encoding="utf-8")
        self.workspace = load_workspace(root)
        self.now = at("11:30")
        self.unknown_delay = None
        self.unreadable = False
        self.calls = []

    def read_snapshot(self, invocation):
        self.calls.append(("snapshot", invocation))
        proofs = tuple(event("proof", task, "a" + str(i), time, "proof-" + str(i))
                       for i, (task, time) in enumerate(zip(TASKS, ("11:20", "11:00", "11:00"))))
        states = {task: state(task, "proof", "HELD", holder=WORKER, proof=proof,
                              mover=mover, attempt=proof.attempt)
                  for task, proof, mover in zip(TASKS, proofs, (ORCH, ORCH, UNKNOWN))}
        ask = replace(event("scope-ask-opened", None, None, "11:00", "ask", who=WORKER),
                      scope="project:alpha")
        signal = ScopeSignal(("fixture-ask", ask.ref), "unanswered-ask", ask.scope,
                             ask.ref, ask.evidence.native, "dispatcher", "authority:dispatcher",
                             WORKER, "authority:worker", (ask.ref,), "clear-ask", ask)
        snap = snapshot((*proofs, ask), states, scope_signals=(signal,), limit=0)
        snap = replace(snap, identity=replace(snap.identity, observed_at=self.now),
                       actors=(binding(ORCH, "orchestrator"), binding(UNKNOWN, "orchestrator"),
                               binding(DISPATCHER, "dispatcher"), binding(WORKER, "worker-1")))
        return StateRead({"snapshot": snap, "dispatch": snap})

    def read_slots(self, invocation):
        self.calls.append(("schedule", invocation))
        if self.unreadable:
            raise OSError("fixture schedule inaccessible")
        # No tick events/receipts are supplied. These are the declared
        # HB rows and measured delays, not precomputed opportunity counts.
        return {"slots": [
            slot_row(ORCH, "orchestrator", [12, 42], 5),
            slot_row(UNKNOWN, "orchestrator", [12, 42], self.unknown_delay),
            slot_row(DISPATCHER, "dispatcher", [22, 52], 5),
        ]}

    def command(self, name, *extra):
        self.calls.clear()
        args = _parser().parse_args(["task", name, "--json", *extra])
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = (_task_queue_dispatch if name == "queue" else _task_views_dispatch)(
                args, self.workspace)
        return code, out.getvalue(), err.getvalue()

    def read(self, name):
        code, out, err = self.command(name)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def assert_one_run(self):
        self.assertEqual([name for name, _ in self.calls], ["snapshot", "schedule"])
        self.assertIs(self.calls[0][1], self.calls[1][1])

    @staticmethod
    def movers(queue):
        return [e for e in queue["entries"] if e["signal_id"] == "orchestrator-next-mover"]

    @staticmethod
    def ask(queue):
        return next(e for e in queue["entries"] if e["signal_id"] == "unanswered-ask")

    def test_ordinary_queue_one_two_mixed_unknown_and_deadline(self):
        one = self.read("queue")
        self.assertEqual(self.movers(one), [])
        first_calls = tuple(self.calls)

        self.now = at("11:50")  # second orchestrator slot elapsed, dispatcher still one
        two = self.read("queue")
        movers = self.movers(two)
        # Regression: the old ordinary queue never supplies these counts.
        self.assertEqual([e["subject"] for e in movers], [TASKS[1]])
        self.assertEqual(movers[0]["elapsed_opportunities"], 2)
        self.assertTrue(movers[0]["overdue"])
        self.assertIsNone(movers[0]["served_slots"])
        self.assertEqual(two["coverage"], "unknown")
        self.assertEqual([kind for kind, _ in first_calls], ["snapshot", "schedule"])
        self.assertIs(first_calls[0][1], first_calls[1][1])
        self.assert_one_run()

    def test_ordinary_deadline_uses_declared_role_and_anchor(self):
        one = self.read("queue")
        # Independent old-fault assertion: the ordinary queue supplied no count.
        self.assertEqual(self.ask(one)["elapsed_opportunities"], 1)
        self.assertFalse(self.ask(one)["overdue"])
        self.assert_one_run()

        self.now = at("11:50")  # next mover has two, independent deadline role still one
        two = self.read("queue")
        self.assertEqual(self.ask(two)["elapsed_opportunities"], 1)
        self.assertFalse(self.ask(two)["overdue"])
        self.assert_one_run()

        self.now = at("12:00")  # the independently declared deadline role now has two
        due = self.read("queue")
        self.assertEqual([e["subject"] for e in self.movers(due)], [TASKS[1]])
        self.assertEqual(self.ask(due)["elapsed_opportunities"], 2)
        self.assertEqual(self.ask(due)["due_basis"], "elapsed_opportunities")
        self.assertTrue(self.ask(due)["overdue"])
        self.assertEqual(due["coverage"], "unknown")
        self.assert_one_run()

    def test_ordinary_pulse_known_sibling_not_hidden_by_unknown(self):
        self.now = at("12:00")
        pulse = self.read("pulse")
        movers = [f["subject"] for f in pulse["flags"]
                  if f["identity"][3] == "ORCHESTRATOR NEXT MOVER"]
        self.assertEqual(movers, [TASKS[1]])
        self.assertFalse(pulse["healthy"])
        self.assertIn("schedule-coverage-unknown", {f["code"] for f in pulse["findings"]})
        self.assert_one_run()

    def test_known_zero_and_one_do_not_make_coverage_unknown(self):
        self.unknown_delay = 5
        queue = self.read("queue")
        self.assertEqual(self.movers(queue), [])
        self.assertEqual(queue["coverage"], "complete")
        self.assert_one_run()

    def test_unreadable_schedule_refuses_both_ordinary_commands(self):
        self.unreadable = True
        for name in ("queue", "pulse"):
            with self.subTest(command=name):
                code, out, err = self.command(name)
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn("schedule coverage unknown", err)
                self.assert_one_run()

    def test_mismatched_command_clock_is_refused(self):
        for name in ("queue", "pulse"):
            with self.subTest(command=name):
                code, out, err = self.command(name, "--at", at("11:31").isoformat())
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn("clocks differ", err)
                self.assertEqual([kind for kind, _ in self.calls], ["snapshot"])


if __name__ == "__main__":
    unittest.main()
