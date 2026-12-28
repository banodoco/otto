"""Rehearse the same night market morning as its owner, producer and designers."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from io import StringIO
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto.cli import main


FIXTURES = Path(__file__).resolve().parents[1] / "examples/plan"
AT = "2027-01-10T09:00:00Z"
OWNER = "person:owner"
PROJECT = "studio::project:launch::"


def ids(report):
    return [row["id"] for row in report["items"]]


@patch.dict(os.environ, OTTO_ACTOR=OWNER, OTTO_ZONE="UTC")
class PlanPeople(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.studio = shutil.copytree(FIXTURES / "studio", self.base / "studio")
        venue = shutil.copytree(FIXTURES / "venue", self.base / "venue")
        self.selection = ("--at", AT, "--workspace", str(self.studio), "--workspace", str(venue))

    def invoke(self, *args, error=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--root", str(self.studio), *args])
        if error:
            self.assertEqual((code, out.getvalue()), (1, ""))
            self.assertIn(error, err.getvalue())
        else:
            self.assertEqual((code, err.getvalue()), (0, ""))
        return out.getvalue()

    def report(self, *args):
        data = json.loads(self.invoke(*args, "--json"))
        self.assertIs(data["dispatch"], False)
        return data

    def plan(self, *args):
        data = self.report("plan", *args, *self.selection)
        self.assertEqual(data["schema"], "otto.plan.v1")
        self.assertIs(data["private"], True)
        self.assertEqual(data["summary"]["listed"], len({r["key"] for r in data["items"]}))
        return data

    def test_owner_sees_all_deadlines_including_the_blocked_review(self):
        before = {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        owner = self.plan("--me")
        self.assertEqual(owner["start"], "2027-01-11")
        self.assertEqual(owner["start"], owner["end"])
        self.assertEqual(owner["actor"], OWNER)
        self.assertEqual(owner["summary"]["due"], 3)
        self.assertEqual(owner["summary"]["undated"], 1)
        self.assertEqual([(i["id"], i["category"], i["matches"][0]["time"])
                          for i in owner["items"]], [
            ("A", "due", "09:00"), ("entrance", "check", "11:30"), ("room", "due", "15:30"),
            ("D", "due", "16:00"), ("badge", "proposed", None)])
        self.assertEqual(self.plan("tomorrow", "--view", "chairman")["items"], owner["items"])
        due = self.plan("--actor", "owner", "--due-only")
        self.assertEqual(ids(due), ["A", "room", "D"])
        choice, room, review = due["items"]
        self.assertEqual(choice["releases"], [PROJECT + "C", PROJECT + "V"])
        self.assertEqual(room["deadline"], "2027-01-12T00:30:00+09:00")
        self.assertEqual(review["state"], "waiting")
        self.assertIn(PROJECT + "B", review["blocking"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()})

    def test_priority_and_scope_preserve_project_and_block_boundaries(self):
        ranked = self.plan("--me", "--sort", "priority", "--group-by", "org")
        self.assertEqual(ids(ranked), ["A", "D", "entrance", "room", "badge"])
        self.assertEqual([i["priority"] for i in ranked["items"]], [1, 2, 4, 4, 5])
        groups = {g["label"]: g["keys"] for g in ranked["groups"]}
        self.assertEqual(groups["studio"], [PROJECT + "A", PROJECT + "D"])
        self.assertEqual(len(groups["venue"]), 3)
        lead = self.plan("--actor", "role:producer", "--view", "lead", "--project", "launch")
        self.assertEqual(lead["summary"]["due"], 3)
        self.assertEqual([i["id"] for i in lead["items"] if i["category"] == "milestone"],
                         ["B", "project:launch"])
        self.assertEqual(ids(self.plan("--org", "studio", "--block", "B")), ["V", "C", "B"])
        design, = self.plan("--actor", "agent:design", "--view", "waiting")["items"]
        self.assertEqual(design["key"], PROJECT + "V")
        self.assertEqual(design["blocking"], [PROJECT + "A"])
        self.assertEqual(design["follow_up"], "role:producer")

    def test_terminal_distinguishes_deadlines_from_checks_and_shows_dependencies(self):
        overview = self.invoke("plan", "--me", *self.selection)
        for part in ("Tomorrow", "3 due", "1 check-in", "1 proposal", "Would unblock",
                     "Write the invitation", "Lay out the market poster", "Waiting for"):
            self.assertIn(part, overview)
        self.assertNotIn("Consider a quiet hour", overview)
        detailed = self.invoke("plan", "--me", "--due-only", "--dependencies", *self.selection)
        for part in ("09:00", "15:30", "16:00", PROJECT + "A", PROJECT + "V", PROJECT + "D",
                     "projects/launch/tasks.md", "documents/access.md", "role:producer"):
            self.assertIn(part, detailed)
        self.assertNotIn("11:30", detailed)
        self.assertNotIn("badge", detailed)

    def test_check_time_orders_and_labels_a_row_with_a_plan_day(self):
        path = self.base / "venue/documents/commitments.toml"
        path.write_text(path.read_text().replace("check_at =", 'plan_day = "2027-01-11"\ncheck_at ='))
        args = ("--me", "--org", "venue")
        report = self.plan(*args)
        self.assertEqual(ids(report), ["entrance", "room", "badge"])
        self.assertEqual(report["items"][0]["category"], "check")
        text = self.invoke("plan", *args, *self.selection)
        self.assertRegex(text, r"11:30\s+Check in")
        self.assertLess(text.index("11:30"), text.index("15:30"))

    def test_deadline_week_does_not_repeat_a_decision_on_its_plan_day(self):
        path = self.base / "venue/documents/commitments.toml"
        path.write_text(path.read_text().replace("deadline =", 'plan_day = "2027-01-12"\ndeadline ='))
        args = ("--me", "--org", "venue", "--week", "2027-01-11", "--due-only")
        report = self.plan(*args)
        room, = report["items"]
        self.assertEqual([m["field"] for m in room["dates"]], ["deadline", "plan_day"])
        self.assertEqual([m["field"] for m in room["matches"]], ["deadline"])
        self.assertEqual(report["groups"], [dict(label="2027-01-11", keys=[room["key"]])])
        self.assertEqual(self.invoke("plan", *args, *self.selection).count(room["summary"]), 1)

    def test_viewer_zone_decides_the_day_and_undated_work_stays_separate(self):
        os.environ["OTTO_ZONE"] = "Asia/Tokyo"
        self.assertEqual(ids(self.plan("--me")), ["A", "entrance", "badge"])
        self.assertEqual(ids(self.plan("--me", "--day", "2027-01-12")), ["room", "D"])
        week = self.plan("--me", "--week", "2027-01-11")
        self.assertEqual([(g["label"], len(g["keys"])) for g in week["groups"]],
                         [("2027-01-11", 3), ("2027-01-12", 2)])
        self.assertEqual(ids(self.plan("--me", "--zone", "UTC", "--due-only")), ["A", "room", "D"])
        self.assertEqual(ids(self.plan("--me", "--view", "unscheduled")), ["quiet-hour"])
        self.assertEqual(ids(self.plan("--me", "--overdue")), [])
        empty = self.plan("--me", "--day", "2027-01-13")
        self.assertEqual(empty["items"], [])
        self.assertEqual([i["id"] for i in empty["suggestions"]], ["quiet-hour"])

    def test_blank_selectors_cannot_broaden_agent_queries(self):
        for flag in ("org", "initiative", "project", "block", "item", "workspace"):
            with self.subTest(flag=flag):
                self.invoke("plan", "--me", *self.selection, "--" + flag, "", "--json",
                            error="nonempty text")

    def test_earliest_time_is_not_permission_to_start(self):
        path = self.studio / "projects/launch/commitments.toml"
        path.write_text(path.read_text().replace('deadline = "2027-01-11T12',
                                                'not_before = "2027-01-11T12'))
        output = self.invoke("plan", "--actor", "agent:design", *self.selection)
        self.assertIn("12:00  Earliest", output)
        self.assertIn("Waiting for", output)
        self.assertNotIn("Can start", output)

    def test_missing_personal_identity_cannot_broaden_the_request(self):
        del os.environ["OTTO_ACTOR"]
        self.invoke("plan", "--me", *self.selection, "--json", error="OTTO_ACTOR")

    def test_owner_choice_releases_both_agents_only_after_evidence_is_observed(self):
        tasks = self.studio / "projects/launch/tasks.md"
        tasks.write_text(tasks.read_text().replace("[ ]", "[x] [Crane](inputs.md#owner-decisions)", 1))
        current = self.report("today", "--at", AT, "--actor", OWNER)
        choice = next(row for row in current["items"] if row["id"] == "A")
        event = ("work", "event", choice["ref"], "accept", "--at", AT, "--actor", OWNER,
                 "--subject", choice["fingerprint"], "--event-id", "choose-crane",
                 "--evidence", "Crane for both drafts, print-options-v1")
        preview = self.report(*event)
        self.assertEqual(preview["newly_ready"], [PROJECT + "C", PROJECT + "V"])
        self.assertTrue(self.report(*event, "--apply", preview["preview_id"])["applied"])
        with patch("otto.plan.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromisoformat("2027-01-10T08:59:59Z")
            self.assertEqual(ids(self.plan("--view", "ready", "--org", "studio")), ["A"])
            clock.now.return_value = datetime.fromisoformat(AT)
            self.assertEqual(ids(self.plan("--view", "ready", "--org", "studio")), ["V", "C"])
            self.assertEqual(ids(self.plan("--me", "--due-only")), ["room", "D"])
            self.assertEqual(ids(self.plan("--me", "--view", "waiting")), ["D"])
