"""Disposable project history, the actual workspace review budget and Otto admission."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto.dispatch_review import (
    ReviewReport, ReviewRequest, admitted_repairs, record_verdict, start_review,
)
from otto.dispatch_workspace import _git
from test_dispatch_admission import Rig, TASK, card, raw_manifest

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import review_budget


PROJECT = "task-dispatch-and-flow"
REPORT = "https://example.org/review/41"
FIX = f"task:{PROJECT}/RS1.1"


class DispatchReviewTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.git = lambda *args: _git(root, *args)
        self.git("init", "--template=", "-b", "main")
        pack = root / "dev" / "projects" / PROJECT
        pack.mkdir(parents=True)
        (pack / "inputs.md").write_text(
            "**Review rounds:** RS1 and R, one round each (owner, recorded).\n")
        (pack / "tasks.md").write_text(
            "| A | N | — | lib | tests | [x] |\n"
            "| RS1 (one round) | S | A | range | verdict | [ ] rounds used: 0 of 1 |\n"
            "| R (one round) | S | RS1 | range | verdict | [ ] rounds used: 0 of 1 |\n")
        self.git("add", "dev")
        self.base = self.commit("authority")
        self.git("update-ref", "refs/remotes/origin/main", self.base)
        self.ref = f"refs/remotes/origin/project/{PROJECT}"
        (root / "work.txt").write_text("candidate")
        self.git("add", "work.txt")
        self.head = self.commit("candidate")
        self.git("update-ref", self.ref, self.head)
        self.enterContext(patch.object(review_budget, "git", self.git))
        self.request = ReviewRequest(PROJECT, "RS1", 1, "reviewer", self.base, self.head)
        self.report = ReviewReport(self.request, "HOLD", REPORT)
        self.launched = []
        self.ports = dict(authorize=lambda request: {"author"}, record=review_budget.run)

    def commit(self, title):
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.org",
                 "commit", "--allow-empty", "-m", title)
        return self.git("rev-parse", "HEAD")

    def start(self, **changes):
        params = dict(self.ports, request=self.request, launch=self.launched.append)
        return start_review(**(params | changes))

    def verdict(self, receipt, report):
        return record_verdict(self.request, receipt, read_report=lambda _: report, **self.ports)

    def test_one_read_only_launch_even_after_lost_parent_response(self):
        def lost(request):
            self.launched.append(request)
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            self.start(launch=lost)
        receipt = self.start()
        self.assertEqual(self.launched, [self.request])
        self.assertTrue(self.launched[0].read_only)
        self.assertEqual(set(asdict(self.launched[0])),
                         {"project", "row", "round", "reviewer", "base", "head"})
        with self.assertRaisesRegex(ValueError, "missing"):
            self.verdict(receipt, None)
        self.assertEqual(self.start(), receipt)
        self.assertEqual(self.verdict(receipt, self.report), self.report)
        self.assertEqual(self.verdict(receipt, self.report), self.report)
        with self.assertRaises(ValueError):
            self.verdict(receipt, replace(self.report, result="ACCEPT"))
        self.assertEqual(self.launched, [self.request])

    def test_two_parents_one_authorization(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(lambda _: self.start(), range(2)))
        self.assertEqual(len(set(receipts)), 1)
        self.assertEqual(self.launched, [self.request])
        for change in (dict(reviewer="another"), dict(round=2), dict(row="R")):
            with self.assertRaises(ValueError):
                self.start(request=replace(self.request, **change))
        self.assertEqual(self.launched, [self.request])

    def test_fail_closed_before_launch(self):
        for blocked in (None, (), {"reviewer", "author"}, True):
            with self.assertRaises(ValueError):
                self.start(authorize=lambda _: blocked)
        for change in (dict(head=self.base), dict(base="abcd"), dict(head="a" * 40)):
            with self.assertRaises(ValueError):
                self.start(request=replace(self.request, **change))
        for change in (dict(reviewer="another"), dict(launch=1), dict(receipt=""), dict(result="HOLD")):
            with self.assertRaises(ValueError):
                self.start(record=lambda *args: {**asdict(self.request), "launch": True,
                                                "receipt": "token", **change})
        self.assertEqual(self.launched, [])
        self.start()
        self.assertEqual(self.launched, [self.request])

    def test_revocation_after_reserving_never_reopens_a_round(self):
        grants = iter([{"author"}, None])
        with self.assertRaises(ValueError):
            self.start(authorize=lambda _: next(grants))
        self.assertTrue(self.start())
        self.assertEqual(self.launched, [])

    def test_revocation_during_report_read_prevents_verdict(self):
        receipt = self.start()
        grants = iter([{"author"}, None])
        with self.assertRaises(ValueError):
            record_verdict(self.request, receipt, read_report=lambda _: self.report,
                           authorize=lambda _: next(grants), record=review_budget.run)
        with self.assertRaises(ValueError):
            review_budget.run("verify", asdict(self.request), self.report.evidence(receipt))
        accept = replace(self.report, result="ACCEPT")
        self.assertEqual(self.verdict(receipt, accept), accept)
        with self.assertRaises(ValueError):
            admitted_repairs(accept, receipt, record=review_budget.run, refresh=None)

    def test_stale_head_wrong_reviewer_range_or_receipt_never_binds(self):
        receipt = self.start()
        for change in (dict(reviewer="author"), dict(head="a" * 40), dict(row="R")):
            with self.assertRaises(ValueError):
                self.verdict(receipt, replace(self.report, request=replace(self.request, **change)))
        with self.assertRaises(ValueError):
            self.verdict("another", self.report)
        self.git("update-ref", self.ref, self.commit("new tip"))
        with self.assertRaisesRegex(ValueError, "head"):
            self.verdict(receipt, self.report)

    def test_hold_uses_only_accepted_rows_in_shared_priority_and_dependency_order(self):
        receipt = self.start()
        def repairs(rig):
            return admitted_repairs(self.report, receipt, record=review_budget.run, refresh=rig.refresh)
        unrelated = card("task:alpha/RS1.1", review_report=REPORT, priority=10)
        no_fix = Rig(self, [unrelated])
        with self.assertRaises(ValueError):
            repairs(no_fix)
        self.verdict(receipt, self.report)
        self.assertEqual(repairs(no_fix), ())
        fix = replace(card(FIX, review_report=REPORT, priority=-1), dependencies=(TASK,))
        waiting = Rig(self, [card(), unrelated, fix])
        self.assertEqual(repairs(waiting), ())
        self.assertEqual(waiting.snapshot().tasks[FIX].readiness, "WAITING")
        done = replace(card(), terminal_evidence={"verified_closure_receipt": "close-1"},
                       progress_closed=True)
        ready = Rig(self, [done, unrelated, fix], raw=raw_manifest(cap=1))
        self.assertEqual(repairs(ready), (FIX,))
        self.assertEqual(ready.plan().choice().task, FIX)
        self.assertEqual(ready.sent, [])
        self.assertEqual(self.start(), receipt)
        self.assertEqual(self.launched, [self.request])
