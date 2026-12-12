"""One real served tick over disposable boards, repositories and local processes."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import json
import subprocess
import sys
import unittest

from otto.dispatch_workers import (HandoffError, Permit, enable_handoffs,
                                   inspect_handoffs, serve_pass)
from otto.dispatch_workspace import WorkspaceError
from test_dispatch_admission import Rig, TASK, S, WORKER2, card, raw_manifest
from test_dispatch_binding import _confirmed
from test_dispatch_workspace import commit, git, python


class PassTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        source = self.root / "source"
        git(self.root, "init", "-q", "-b", "main", str(source))
        self.base = commit(source, "base", "initial")
        self.grant = Permit(source, "main", "task/a", ("src",), python("pass"), "fixture")
        self.beta = TASK.replace("alpha/", "beta/")
        self.other = card(self.beta, holder=WORKER2, binding="worker-2/g1", row_order=1)
        self.calls = []

    def setup(self, *cards, raw=None):
        def bound(item):
            data = dict(item.fields["admission"], bases={"fixture/one": self.base})
            return replace(item, fields={**item.fields, "admission": data})
        self.rig = Rig(self, [bound(c) for c in cards], raw=raw)
        enable_handoffs(self.rig.store)

    def claim(self, plan, choice):
        self.calls.append(choice.task)
        return _confirmed(self.rig, plan, f"op-{len(self.calls)}", task=choice.task)

    def serve(self, scope="lane:alpha", **overrides):
        defaults = dict(refresh=self.rig.refresh, claim=self.claim, authorize=lambda c: self.grant,
                        scratch=self.root, parallelism=2,
                        routes={"web": lambda j: j.take(j.choice.worker_binding)})
        return serve_pass(scope, self.rig.store, **{**defaults, **overrides})

    def test_scoped_wave_does_not_repeat_a_take_after_restart(self):
        self.setup(card(), self.other)
        item, = self.serve("project:beta")
        self.assertIsNone(item.attention, item.attention)
        self.assertEqual(item.result.task, self.beta)
        self.rig.restart()
        self.assertEqual(self.serve("project:beta"), ())
        self.assertEqual(self.calls, [self.beta])
        self.assertEqual(len(self.rig.sent), 1)
        blocked, = self.serve()
        self.assertIsInstance(blocked.attention, HandoffError)
        self.assertEqual(len(self.rig.sent), 1)

    def test_priority_and_host_limit(self):
        self.setup(card(priority=2), card(S, priority=1, row_order=1))
        item, = self.serve(parallelism=1)
        self.assertIsNone(item.attention, item.attention)
        self.assertEqual(self.calls, [S])

    def test_bad_frontier_does_not_skip_pool_order_or_spend_a_slot(self):
        self.setup(card(), self.other)
        first, = self.serve(routes={})
        self.assertIsInstance(first.attention, HandoffError)
        commit(self.grant.source, "new")
        first, = self.serve()
        self.assertIsInstance(first.attention, WorkspaceError)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.rig.sent, [])

    def test_blocked_pool_does_not_delay_a_disjoint_pool(self):
        self.setup(card(), card(S, route="ember", row_order=1),
                   raw=raw_manifest(disjoint=True))
        items = self.serve(routes={"ember": lambda j: j.take("local")})
        self.assertEqual(self.calls, [S])
        self.assertEqual(items[0].result.task, S)
        self.assertEqual(items[1].task, TASK)
        self.assertIsInstance(items[1].attention, HandoffError)

    def test_conflict_alert_is_immediate_and_first_claim_still_runs(self):
        self.setup(card(), self.other)
        alert = Event()

        def run(job):
            if not alert.wait(5):
                raise AssertionError("error hidden behind slow worker")
            return job.take("one")

        ok, failure = self.serve(routes={"web": run},
                                 on_result=lambda item: alert.set() if item.attention else None)
        self.assertIsNone(ok.attention, ok.attention)
        self.assertIsInstance(failure.attention, HandoffError)
        self.assertEqual(self.calls, [TASK])

    def test_lost_claim_reply_retains_custody_and_cannot_relaunch(self):
        self.setup(card())

        def lose(plan, choice):
            self.claim(plan, choice)
            raise TimeoutError("no response")

        item, = self.serve(claim=lose)
        self.assertIsInstance(item.attention, TimeoutError)
        self.rig.restart()
        self.assertEqual(self.serve(), ())
        self.assertEqual(self.calls, [TASK])
        self.assertEqual(len(self.rig.sent), 1)
        self.assertFalse(inspect_handoffs(self.rig.store))

    def test_no_unverified_result_or_cross_task_substitution(self):
        self.setup(card())
        item, = self.serve(routes={"web": lambda j: replace(j.take("one"), task=S)})
        self.assertIsInstance(item.attention, HandoffError)
        self.assertEqual(inspect_handoffs(self.rig.store)[0]["phase"], "taken")

    def test_disposable_cli_lane_from_ready_to_recovered_proofs(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "dispatch_demo.py"
        result = json.loads(subprocess.check_output(
            [sys.executable, "-I", str(script)], cwd=self.root, timeout=180))
        self.assertEqual(result["reservations"], 2)
        self.assertEqual(result["barrier"], 2)
        self.assertEqual(result["new_reservations_after_restart"], 0)
        rows = result["recovered_after_reopen"]
        self.assertEqual({row["task"] for row in rows}, {TASK, self.beta})
        self.assertEqual(len({row["pid"] for row in rows}), 2)

    def test_project_and_due_occurrence_share_a_wave(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "dispatch_demo.py"
        result = json.loads(subprocess.check_output(
            [sys.executable, "-I", str(script), "--mixed", "--refresh"], cwd=self.root, timeout=180))
        self.assertEqual(result["reservations"], 2)
        self.assertEqual(result["new_reservations_after_restart"], 0)
        rows = result["recovered_after_reopen"]
        self.assertEqual({row["task"] for row in rows}, {TASK, "task:beta/DAILY-20261210T102230000000Z"})
        self.assertEqual({row["phase"] for row in rows}, {"proved"})
        self.assertNotEqual(result["source"], result["destination"])
        self.assertTrue(all(row["worker_head"] != row["head"] for row in rows))

    def test_known_deferral_can_free_sibling_slot_but_failed_permit_cannot(self):
        from otto.dispatch_selection import selection_reader
        self.setup(card(), self.other, raw=raw_manifest(cap=1))
        failure, = self.serve(authorize=lambda c: None if c.task == TASK else self.grant)
        self.assertIsInstance(failure.attention, HandoffError)
        self.assertEqual(self.calls, [])
        self.rig.decorate_cards = lambda read: selection_reader(
            read, version="v1", eligibility={"source-available": lambda c: c.task == self.beta})
        sibling, = self.serve()
        self.assertIsNone(sibling.attention, sibling.attention)
        self.assertEqual(self.calls, [self.beta])
        self.assertEqual(self.rig.snapshot().tasks[TASK].readiness, "WAITING")
