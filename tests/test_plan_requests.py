"""A requested reply has a clock without manufacturing an accepted deadline."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from otto import dated_source, dated_work, plan
from otto.plan_text import render


REQUEST = """schema = "otto.commitments.v1"
workspace = "desk"
record = "document:returns"
initiative = "fair"
source = "asks.md"

[[item]]
id = "review"
kind = "request"
section = "Opening"
summary = "Review the opening"
subject = "board-entry-17"
action = "input"
requested_by = "role:producer"
assignee = "person:owner"
follow_up = "role:producer"
deadline = "2027-01-11T03:30:00Z"
intent = "proposed"
"""
NOW = "2027-01-10T18:15:00Z"


class PlanRequests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "otto.toml").write_text('[workspace]\nname = "desk"\n')
        (self.root / "asks.md").write_text("# Brief\n\n## Opening\n\nReview version 17.\n")
        self.path = self.root / "commitments.toml"
        self.path.write_text(REQUEST)

    def report(self, **kw):
        return plan.build([self.root], actor="person:owner", at=NOW, **kw)

    def test_from_board_to_one_proposed_reply_and_no_acceptance(self):
        report = self.report(initiative="fair", group_by="initiative")
        row, = report["items"]
        self.assertEqual((row["category"], row["state"]), ("requested", "proposed"))
        self.assertEqual(report["groups"], [{"label": "desk::fair", "keys": [row["key"]]}])
        self.assertEqual(report["summary"]["due"], 0)
        self.assertEqual(report["summary"]["requested"], 1)
        self.assertEqual(row["request_ref"], "board-entry-17")
        self.assertIn("03:30  Reply by", render(report))
        self.assertIn("from role:producer", render(report))
        self.assertEqual(self.report(due_only=True)["items"], [])
        self.assertEqual(self.report(initiative="show")["items"], [])
        self.assertEqual(self.report(zone="America/New_York")["items"], [])
        self.assertEqual(self.path.read_text(), REQUEST)

    def test_reply_time_stays_provisional_in_secondary_clocks(self):
        self.path.write_text(REQUEST + 'plan_day = "2027-01-11"\n')
        text = render(self.report())
        self.assertIn("reply by 2027-01-11 03:30", text)
        self.assertNotIn("due 2027-01-11", text)

    def test_unmarked_date_remains_just_a_proposal(self):
        self.path.write_text(REQUEST.replace('requested_by = "role:producer"\n', ""))
        row, = self.report()["items"]
        self.assertEqual(row["category"], "proposed")
        self.assertNotIn("request_ref", row)

    def test_sender_is_part_of_subject_but_priority_is_not(self):
        def read(text):
            self.path.write_text(text)
            return dated_work.snapshot(self.root, at=NOW, zone="UTC")["items"][0]["fingerprint"]
        prior = read(REQUEST)
        self.assertNotEqual(prior, read(REQUEST.replace("role:producer", "role:editor", 1)))
        self.assertEqual(prior, read(REQUEST + "priority = 1\n"))

    def test_past_request_is_separate_from_acceptance_and_does_not_disappear(self):
        report = plan.build([self.root], at="2027-01-11T03:30:00.001Z", when="all", overdue=True)
        self.assertEqual(report["summary"]["overdue"], 0)
        self.assertEqual(report["summary"]["past_requests"], 1)
        self.assertEqual(report["items"][0]["category"], "requested")

    def test_unresolved_deadline_cannot_look_like_a_free_day(self):
        self.path.write_text(REQUEST.replace("T03:30:00Z", ""))
        report = self.report(due_only=True)
        self.assertFalse(report["items"])
        self.assertEqual(report["summary"]["unresolved_deadlines"], 1)
        self.assertIn("time zone", render(report))
        self.assertEqual(self.report()["items"][0]["category"], "unresolved")

    def test_malformed_request_or_group_is_refused(self):
        for bad in (REQUEST.replace("role:producer", "producer", 1),
                    REQUEST.replace('subject = "board-entry-17"\n', ""),
                    REQUEST.replace('assignee = "person:owner"\n', ""),
                    REQUEST.replace('deadline = "2027-01-11T03:30:00Z"\n', ""),
                    REQUEST.replace('initiative = "fair"', 'initiative = "../fair"')):
            with self.subTest(bad=bad):
                self.path.write_text(bad)
                with self.assertRaises(ValueError):
                    dated_source.read_sources(self.root)

    def test_duplicate_roots_unknown_scope_and_narrowed_view(self):
        with self.assertRaisesRegex(ValueError, "only once"):
            plan.build([self.root, self.root], at=NOW)
        with self.assertRaisesRegex(ValueError, "visible item"):
            self.report(item="typo")
        self.assertIn("No entries match", render(self.report(orgs=["unknown"])))
        self.assertIn("view ready", render(self.report(view="ready")))
