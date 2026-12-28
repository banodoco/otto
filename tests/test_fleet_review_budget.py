"""Disposable review ledger. No live model, grant, board or reservation."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from otto.dispatch_review import (MultiRepositoryReviewRequest, ReviewRange,
                                  ReviewReport, ReviewRequest)
from scripts import fleet_review_budget as adapter

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "shared-github-reads"
BASE, HEAD = "a" * 40, "b" * 40
REPORT = "https://example.test/review/1"


class FleetReviewTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tip = HEAD
        self.request = ReviewRequest(PROJECT, "R", 1, "reader", BASE, HEAD)
        self.sent = []
        self.enterContext(patch.object(adapter.budget, "git", side_effect=self.git))
        self.stops = adapter.bindings()
        self.reviewer = self.stops[PROJECT, "R"]["binding"]
        self.enterContext(patch.object(adapter, "bindings", return_value=self.stops))
        for stop in self.stops.values():
            stop.update(done=False, consumed=False, waiting=[])

    def git(self, *args):
        if args[-1] == "--git-common-dir":
            return str(self.directory)
        if args[-1] == "--show-toplevel":
            return str(ROOT)
        if args[0] == "show":
            return (ROOT / args[1].split(":", 1)[1]).read_text()
        if args[0] in ("merge-base", "status"):
            return ""
        if args[0] == "rev-parse":
            return self.tip if "origin/project/" in args[-1] else "c" * 40
        self.fail(args)

    def authorize(self, req):
        authors = {"author"}
        if hasattr(req, "ranges"):
            authors = {r.repository: {"author"} for r in req.ranges}
        return req.reviewer, dict(self.reviewer), authors

    def start(self, req):
        return adapter.start(req, authorize=self.authorize, launch=self.sent.append)

    def test_all_eight_and_no_ordinary_author(self):
        self.assertEqual(len(self.stops), 8)
        self.assertEqual({p for (p, r) in self.stops if r == "RS1"}, {"managed-worker-startup"})
        self.assertTrue(self.reviewer["read_only"] and self.reviewer["independent"])
        self.assertTrue(all(s["binding"] == self.reviewer for s in self.stops.values()))
        for change in (dict(row="GH-1"), dict(row="RS1"), dict(round=2),
                       dict(reviewer="author"), dict(head="f" * 40)):
            with self.assertRaises(ValueError):
                self.start(replace(self.request, **change))
        self.assertFalse(self.sent)

    def test_observed_reviewer_must_match_the_session_and_the_read_only_route(self):
        for change in (dict(model="other"), dict(role="worker"), dict(read_only=False),
                       dict(effort="low"), dict(transport="cli")):
            def wrong(req):
                return req.reviewer, {**self.reviewer, **change}, {"author"}

            with self.assertRaisesRegex(ValueError, "mismatch"):
                adapter.start(self.request, authorize=wrong, launch=self.sent.append)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            adapter.start(self.request, authorize=lambda _: ("different", self.reviewer, {"author"}),
                          launch=self.sent.append)
        self.assertFalse(self.sent)
        self.assertFalse((self.directory / "otto-review-budget.sqlite3").exists())

    def test_open_dependencies_and_closed_stop(self):
        stop = self.stops[PROJECT, "R"]
        for consumed, waiting in ((False, ["task:shared-github-reads/GH-2"]), (True, [])):
            stop.update(consumed=consumed, waiting=waiting)
            with self.assertRaisesRegex(ValueError, "blocked|consumed"):
                self.start(self.request)
        self.assertFalse(self.sent)
        # An untouched stop opens its one round.
        stop.update(consumed=False, waiting=[])
        self.start(self.request)
        self.assertEqual(self.sent, [self.request])

    def test_a_consumed_hold_spends_the_round_and_refuses_a_second_review(self):
        # R2-4: an open HOLD releases nobody. It is not ``done``, yet its round
        # is spent, so the adapter must refuse a second review over it.
        stop = self.stops[PROJECT, "R"]
        stop.update(done=False, consumed=True, waiting=[])
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.start(self.request)
        self.assertFalse(self.sent)
        # A verified ACCEPT is released as well as spent, and still refuses.
        stop.update(done=True)
        with self.assertRaisesRegex(ValueError, "consumed"):
            self.start(self.request)
        self.assertFalse(self.sent)

    def test_one_round_across_retries_and_fresh_reviewer_per_stop(self):
        receipt = self.start(self.request)
        self.assertEqual(self.start(self.request), receipt)
        for change in (dict(reviewer="other"), dict(project="session-log-backup")):
            with self.assertRaises(ValueError):
                self.start(replace(self.request, **change))
        self.assertEqual(self.sent, [self.request])

    def test_lost_acknowledgement_never_resends(self):
        def disconnect(req):
            self.sent.append(req)
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            adapter.start(self.request, authorize=self.authorize, launch=disconnect)
        self.assertTrue(self.start(self.request))
        self.assertEqual(self.sent, [self.request])

    def test_changed_head_between_reservation_and_send(self):
        def authorize(req):
            if (self.directory / "otto-review-budget.sqlite3").exists():
                self.tip = "e" * 40
            return self.authorize(req)
        with self.assertRaisesRegex(ValueError, "range"):
            adapter.start(self.request, authorize=authorize, launch=self.sent.append)
        self.assertFalse(self.sent)

    def test_join_needs_both_ranges_and_all_authors(self):
        single = replace(self.request, project=adapter.QUALIFICATION)
        with self.assertRaisesRegex(ValueError, "both"):
            self.start(single)
        req = MultiRepositoryReviewRequest(
            single.project, "R", 1, "reader",
            (ReviewRange(adapter.OTTO, BASE, HEAD), ReviewRange(adapter.ASTRID, "d"*40, "e"*40)))
        with self.assertRaisesRegex(ValueError, "independent"):
            adapter.start(req, authorize=lambda _: ("reader", self.reviewer,
                          {adapter.OTTO: {"author"}, adapter.ASTRID: {"reader"}}), launch=self.sent.append)
        receipt = self.start(req)
        different = replace(req, ranges=tuple(replace(r, head="f"*40)
                            if r.repository == adapter.ASTRID else r for r in req.ranges))
        with self.assertRaisesRegex(ValueError, "different Astrid"):
            self.start(different)
        report = ReviewReport(req, "HOLD", REPORT)
        self.assertEqual(adapter.verdict(req, receipt, authorize=self.authorize,
                         read_report=lambda _: report), report)
        with self.assertRaises(ValueError):
            adapter.verdict(req, receipt, authorize=self.authorize,
                            read_report=lambda _: replace(report, result="ACCEPT"))
        self.assertEqual(self.start(req), receipt)
        self.assertEqual(self.sent, [req])
