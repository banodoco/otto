"""Calendar comparisons against the real time producer, with synthetic records."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from otto.config import load_workspace
from otto.dated_calendar import compare_calendar, render_calendar
from otto.dated_work import snapshot
from otto.records import load_records
from otto.packs.delivery.time_snapshot import HEADER, build_snapshot, read_timed_outcomes

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "dated-work"
REVISION = "ab" * 20  # fictional source revision shared by the two reads
SCOPE = {"kinds": ["project", "document"], "stale_days": 3}
CLOCK = {"at": "2027-01-11T09:00:00Z", "zone": "UTC"}


def timed(*rows):
    header = "| " + " | ".join(HEADER) + " |\n"
    body = "\n## Timed outcomes\n\n" + header + "| --- " * len(HEADER) + "|\n"
    for row in rows:
        cells = {"Type": "target", "State": "planned", "Due": "TBD", **row}
        body += "| " + " | ".join(cells.get(k, "") for k in HEADER) + " |\n"
    return body


class DatedCalendar(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "studio"
        shutil.copytree(EXAMPLE, self.root)
        self.plan = self.root / "projects/launch/plan.md"
        self.plan.write_text(self.plan.read_text() + timed(
            dict(Milestone="C", Outcome="Present invitation", Review="2027-01-13"),
            dict(Milestone="screen", Outcome="Screen poster", Period="2027-01", Type="deadline",
                 Due="2027-01-12", State="done", Completed="2027-01-10", Evidence="Internal draft")))
        # Identical local ID and key on another kind must never cross-match.
        (self.root / "documents/launch.md").write_text("# Separate document\n" + timed(
            dict(Milestone="C", Outcome="Unrelated", Due="2027-12-30")))
        self.view = snapshot(self.root, **CLOCK)
        self.feed = self.produce()

    def produce(self, *, as_of="2027-01-11", scope=SCOPE, inventory=True, revision=REVISION, root=None):
        workspace = load_workspace(root or self.root)
        batch = load_records(workspace)
        rows = read_timed_outcomes(workspace, batch, kinds=scope["kinds"])
        owners = [r.ref for r in batch.records if inventory and r.ref.kind in scope["kinds"]]
        return build_snapshot("studio", revision, as_of, rows, records=owners, **scope)

    def compare(self, **kw):
        defaults = dict(view=self.view, feed=self.feed, revision=REVISION, scope=SCOPE)
        return compare_calendar(**{**defaults, **kw})

    def test_compare_owned_calendar_once_without_copying_task_state_or_evidence(self):
        before = deepcopy((self.view, self.feed))
        report = self.compare()
        self.assertEqual((self.view, self.feed), before)
        self.assertEqual(report, self.compare())
        self.assertTrue(report["private"])
        self.assertFalse(report["dispatch"])
        self.assertFalse(report["partial"])
        self.assertEqual(report["revision"], REVISION)
        self.assertEqual(report["input_revision"], self.view["revision"])
        self.assertEqual(report["coverage"], {"project:launch": "matched",
                                              "document:brief": "no_milestones"})
        group, = report["matches"]
        self.assertEqual(group["record"], "project:launch")
        invitation, screen = group["milestones"]
        self.assertEqual(invitation["id"], "project:launch milestones:C")
        self.assertEqual(invitation["review"], "2027-01-13")
        self.assertIsNone(invitation["due"])
        self.assertEqual(screen["kind"], "deadline")
        self.assertEqual(screen["period"], "2027-01")
        self.assertEqual(screen["due"], "2027-01-12")
        self.assertRegex(screen["source"], r"^projects/launch/plan.md#L[0-9]+$")
        for word in ("Internal draft", "2027-12-30", "document:launch", "eligible", "completed",
                     "person:owner", "2027-01-10", "agent:writing"):
            self.assertNotIn(word, json.dumps(report))
        self.assertEqual(snapshot(self.root, **CLOCK), self.view)
        self.assertIn("no timed outcomes supplied", render_calendar(report))

    def test_move_review_without_touching_task_or_creating_deadline(self):
        left = self.compare()
        self.plan.write_text(self.plan.read_text().replace("2027-01-13", "2027-02-13"))
        revision = "cd" * 20
        fresh = self.produce(revision=revision)
        right = self.compare(view=snapshot(self.root, **CLOCK), feed=fresh, revision=revision)
        self.assertEqual(left["input_revision"], right["input_revision"])
        old = left["matches"][0]["milestones"]
        new = right["matches"][0]["milestones"]
        self.assertEqual(new, [dict(old[0], review="2027-02-13"), old[1]])
        self.assertEqual(self.compare(revision=revision)["matches"], [])

    def test_missing_inventory_is_unknown_even_on_a_selected_kind(self):
        report = self.compare(feed=self.produce(inventory=False))
        self.assertTrue(report["partial"])
        self.assertEqual(report["coverage"]["document:brief"], "unknown")
        self.assertEqual(report["coverage"]["project:launch"], "matched")
        self.assertIn("absent from inventory", render_calendar(report))
        scope = {"kinds": ["project"], "stale_days": 4}
        report = self.compare(feed=self.produce(scope=scope), scope=scope)
        self.assertEqual(report["coverage"]["document:brief"], "unknown")
        self.assertIn("outside read scope", render_calendar(report))

    def test_empty_studio_requires_explicit_inventory_and_read_scope(self):
        view = snapshot(EXAMPLE, **CLOCK)
        feed = self.produce(root=EXAMPLE)
        self.assertEqual(feed["items"], [])
        report = self.compare(view=view, feed=feed)
        self.assertFalse(report["partial"])
        self.assertEqual(report["coverage"], {"document:brief": "no_milestones",
                                              "project:launch": "no_milestones"})
        for field in ("read_parameters", "undated_records"):
            missing = feed.copy()
            del missing[field]
            with self.subTest(field=field):
                result = self.compare(view=view, feed=missing)
                self.assertTrue(result["partial"])
                self.assertEqual(set(result["coverage"].values()), {"unknown"})

    def test_unmatched_and_legacy_feeds_never_prove_an_empty_calendar(self):
        legacy = self.feed.copy()
        del legacy["read_parameters"]
        for feed in (legacy, None, dict(self.feed, schema="otto.time.v9"),
                     dict(self.feed, workspace="other"), dict(self.feed, revision="working-tree"),
                     dict(self.feed, revision=self.view["revision"]), dict(self.feed, partial=True),
                     dict(self.feed, as_of="2027-01-10"), dict(self.feed, as_of="2027-01-12"),
                     dict(self.feed, read_parameters={"kinds": ["project"]}),
                     dict(self.feed, read_parameters=dict(SCOPE, kinds=["project"])),
                     dict(self.feed, read_parameters=dict(SCOPE, stale_days=True)),
                     dict(self.feed, read_parameters=dict(SCOPE, stale_days=4))):
            with self.subTest(feed=feed):
                report = self.compare(feed=feed)
                self.assertEqual(set(report["coverage"].values()), {"unknown"})
                self.assertEqual(report["matches"], [])
                self.assertTrue(report["partial"])
                self.assertNotIn("Internal draft", render_calendar(report))

    def test_comparison_respects_the_display_day_not_the_utc_prefix(self):
        view = snapshot(self.root, at="2027-01-11T12:00:00Z", zone="Pacific/Kiritimati")
        self.assertTrue(self.compare(view=view)["partial"])
        report = self.compare(view=view, feed=self.produce(as_of="2027-01-12"))
        self.assertFalse(report["partial"])
        self.assertEqual(report["as_of"], "2027-01-12")

    def test_malformed_or_ambiguous_inventory_is_not_displayed(self):
        row = self.feed["items"][0]
        for extra in (dict(items=[row, row]), dict(undated_records=["project:launch"]),
                      dict(undated_records=["document:brief"] * 2),
                      dict(items=[dict(row, id="launch milestones:C")]),
                      dict(items=[dict(row, source="../outside.md#L2")]),
                      dict(items=[dict(row, due="2027-02-29")]),
                      dict(items=[dict(row, id="campaign:launch milestones:C")]),
                      dict(items=[dict(row, progress="2027-01-30")])):
            with self.subTest(extra=extra):
                report = self.compare(feed={**self.feed, **extra})
                self.assertEqual(report["matches"], [])
                self.assertEqual(set(report["coverage"].values()), {"unknown"})

    def test_refuse_untrusted_or_ambiguous_caller_expectations(self):
        for args in (dict(revision="working-tree"), dict(revision="abcd"),
                     dict(revision=self.view["revision"]), dict(revision="0" * 40),
                     dict(scope={"kinds": ["project"]}), dict(scope=dict(SCOPE, stale_days=False)),
                     dict(view=dict(self.view, private=False)), dict(view=dict(self.view, items=[])),
                     dict(view=dict(self.view, day="2027-02-01"))):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.compare(**args)
