"""One consumer round spanning two repositories. No review transport or live ledger."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from otto.packs.delivery.dispatch_review import MultiRepositoryReviewRequest, ReviewRange, ReviewReport, admitted_repairs, record_verdict, start_review
from test_dispatch_admission import Rig, card, raw_manifest
from test_review_budget import REPORT, budget as review_budget


PROJECT = "task-dispatch-and-flow"
FIX = f"task:{PROJECT}/RS1.1"


class RangeReviewTests(unittest.TestCase):
    def setUp(self):
        self.agent = ReviewRange("Org/Agent", "a"*40, "b"*40)
        self.runtime = ReviewRange("org/runtime", "c"*40, "d"*40)
        self.request = MultiRepositoryReviewRequest(
            PROJECT, "RS1", 1, "reviewer", (self.runtime, self.agent))
        self.authors = {"org/agent": {"alice"}, "org/runtime": {"bob"}}
        self.launches = []
        self.path = Path(self.enterContext(TemporaryDirectory())) / "consumer-round.json"
        self.ports = dict(authorize=lambda _: self.authors, record=self.record)

    def record(self, action, request, evidence):
        # A single recorded board row. Reopen it for every call, including after a lost reply.
        if action == "start" and not self.path.exists():
            row = dict(request, receipt="only-round", report=None, result=None)
            with self.path.open("x") as f:
                json.dump(row, f)
            return dict(row, launch=True)
        row = json.loads(self.path.read_text())
        if action == "verdict" and row["result"] is None:
            if any(row[k] != v for k, v in request.items()) or evidence["receipt"] != row["receipt"]:
                raise ValueError("wrong round")
            row.update(evidence)
            self.path.write_text(json.dumps(row))
        return dict(row, launch=False)

    def start(self, **overrides):
        args = dict(self.ports, request=self.request, launch=self.launches.append)
        return start_review(**(args | overrides))

    def test_exact_ranges_survive_interruption_and_hold_repair(self):
        def lost(request):
            self.launches.append(request)
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            self.start(launch=lost)
        reordered = replace(self.request, ranges=(self.agent, self.runtime))
        self.assertEqual(self.request.ranges, (self.agent, self.runtime))
        self.assertEqual(self.agent.repository, "org/agent")
        receipt = self.start(request=reordered)
        self.assertEqual(receipt, "only-round")
        report = ReviewReport(reordered, "HOLD", REPORT)
        for _ in range(2):
            record_verdict(self.request, receipt, read_report=lambda _: report, **self.ports)
        # Include the fixture dispatcher's home project to exercise shared capacity.
        fix = card(FIX, review_report=REPORT, priority=-1)
        rig = Rig(self, [card(), fix], raw=raw_manifest(cap=1))
        self.assertEqual(admitted_repairs(report, receipt, record=self.record, refresh=rig.refresh), (FIX,))
        self.assertEqual(self.start(), receipt)
        self.assertEqual(self.launches, [self.request])
        self.assertEqual(rig.sent, [])

    def test_changed_range_or_report_never_rebinds(self):
        receipt = self.start()
        for i in (0, 1):
            for field in ("base", "head"):
                ranges = list(self.request.ranges)
                ranges[i] = replace(ranges[i], **{field: "e"*40})
                other = replace(self.request, ranges=tuple(ranges))
                with self.assertRaises(ValueError):
                    self.start(request=other)
                with self.assertRaises(ValueError):
                    record_verdict(self.request, receipt, **self.ports,
                                   read_report=lambda _: ReviewReport(other, "ACCEPT", REPORT))
        self.assertIsNone(json.loads(self.path.read_text())["result"])
        self.assertEqual(self.launches, [self.request])

    def test_partial_or_mixed_readback_blocks_the_send(self):
        for action in ("start", "reserved"):
            for extra in ({"ranges": []}, {"head": self.runtime.head}, {"round": True},
                          {"round": 1.0}, {"repository": "org/other"}):
                def incomplete(step, request, evidence):
                    row = dict(request, receipt="round", launch=step=="start", result=None, report=None)
                    return row | extra if step == action else row
                with self.assertRaises(ValueError):
                    self.start(record=incomplete)
        self.assertEqual(self.launches, [])

    def test_verdict_and_repairs_require_the_full_committed_identity(self):
        receipt = self.start()
        report = ReviewReport(self.request, "HOLD", REPORT)

        def partial(action, request, evidence):
            row = self.record(action, request, evidence)
            row["ranges"].pop()
            return row

        with self.assertRaises(ValueError):
            record_verdict(self.request, receipt, authorize=self.ports["authorize"],
                           record=partial, read_report=lambda _: report)
        with self.assertRaises(ValueError):
            admitted_repairs(report, receipt, record=partial, refresh=lambda: self.fail("unverified"))
        for change in (dict(result="ACCEPT"), dict(report=REPORT + "/other")):
            with self.assertRaises(ValueError):
                record_verdict(self.request, receipt, **self.ports,
                               read_report=lambda _: replace(report, **change))
        self.assertEqual(self.start(), receipt)
        self.assertEqual(self.launches, [self.request])

    def test_coverage_and_independence_on_every_repository(self):
        for authors in ({"alice"}, {"org/agent": {"alice"}}, self.authors | {"org/runtime": set()},
                        self.authors | {"org/runtime": {"reviewer"}}):
            with self.assertRaises(ValueError):
                self.start(authorize=lambda _: authors)
        with self.assertRaisesRegex(ValueError, "single-repository"):
            self.start(record=review_budget.run)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.launches, [])

    def test_ambiguous_or_invalid_ranges(self):
        duplicate = replace(self.runtime, repository="ORG/AGENT")
        for ranges in ((), (self.agent,), (self.agent, duplicate), (self.agent, None),
                       [self.agent, self.runtime]):
            with self.assertRaises(ValueError):
                replace(self.request, ranges=ranges)
        for change in (dict(repository="agent"), dict(base="short"), dict(head=self.agent.base)):
            with self.assertRaises(ValueError):
                replace(self.agent, **change)
