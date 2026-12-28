"""Black-box proofs of the documented examples, including live-shaped source changes."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from otto import cli, dated_edit, dated_source, dated_work
from otto.task_events import TaskEventStore, new_event


EXAMPLE = Path(__file__).resolve().parents[1] / "examples/dated-work"
CLOCK = {"at": "2027-01-11T09:00:00Z", "zone": "UTC"}
DOC = "studio::document:brief::"
PROJECT = "studio::project:launch::"
LEAD = "role:producer"
OWNER = "person:owner"


class DatedCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "studio"
        shutil.copytree(EXAMPLE, self.root)
        self.oracle = json.loads((self.root / "expected.json").read_text())
        self.cases = {e["case"]: e for e in json.loads(
            (self.root / "migration-cases.json").read_text())}
        self.brief = self.root / "documents/brief.md"
        self.question = self.root / "documents/commitments.toml"
        self.project = self.root / "projects/launch/commitments.toml"
        self.tasks = self.root / "projects/launch/tasks.md"

    def substitute(self, path, old, new, count=-1):
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, count))

    def confirm(self):
        for path in (self.question, self.project):
            self.substitute(path, '"proposed"', '"confirmed"')
        for role, name in (("agent", "writing"), ("agent", "design"), ("role", "editor")):
            actor = f'assignee = "{role}:{name}"'
            self.substitute(self.project, actor,
                            actor + f'\nholder = "agent:{name}-1"\ngeneration = 1\nsubject = "{name}-v1"')
        self.substitute(self.tasks, "[ ] Held for A", "[ ]")

    def snapshot(self, **kw):
        return dated_work.snapshot(self.root, **{**CLOCK, **kw})

    def rows(self, **kw):
        return {r["id"]: r for r in self.snapshot(**kw)["items"]}

    def args_for(self, key, kind, event_id=None, **kw):
        row = self.rows()[key]
        return {**CLOCK, "item": row["ref"], "kind": kind, "event_id": event_id or f"{key}-{kind}",
                "actor": row["follow_up"] if kind in ("offer", "reopen") else row["holder"],
                "subject": row["fingerprint"], "evidence": "Moonrise on brief v1", **kw}

    def record(self, key, kind, event_id=None, **kw):
        args = self.args_for(key, kind, event_id, **kw)
        preview = dated_edit.record_event(self.root, **args)
        self.assertTrue(preview["can_apply"], preview["reasons"])
        return dated_edit.record_event(self.root, **args, apply=preview["preview_id"])

    def checked(self, key, proof="v1"):
        lines = self.tasks.read_text().splitlines(keepends=True)
        for i, line in enumerate(lines):
            if line.startswith(f"| {key} "):
                self.assertIn("[ ]", line)
                lines[i] = line.replace("[ ]", f"[x] [proof](proof/{key}/{proof})")
                break
        else:
            self.fail(f"missing task {key}")
        self.tasks.write_text("".join(lines))

    def finish(self, key):
        if key == "A":
            return self.record(key, "accept")
        self.checked(key)
        return self.record(key, "accept" if key == "D" else "complete")

    def invoke(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--root", str(self.root), *args])
        self.assertEqual(status, code, err.getvalue())
        if status:
            self.assertEqual("", out.getvalue())
            return err.getvalue()
        self.assertEqual("", err.getvalue())
        return out.getvalue()


class GraphProjection(DatedCase):
    def test_six_oracle_frontiers_match_source_and_graph(self):
        rows = self.rows()
        self.assertEqual({k: r["ref"] for k, r in rows.items()}, self.oracle["refs"])
        for key, expected in self.oracle["expanded_requires"].items():
            self.assertEqual({k.split("::")[-1] for k in rows[key]["requires"]}, set(expected))
        self.assertTrue(all(not r["eligible"] and r["state"] == "proposed" for r in rows.values()))
        for key, field, when in self.oracle["timeline"]:
            self.assertEqual(rows[key][field], when)
        for case in self.oracle["hypothetical"]:
            with self.subTest(case=case["case"]):
                shutil.copytree(EXAMPLE, self.root, dirs_exist_ok=True)
                self.confirm()
                for key in case["evidence"]:
                    self.finish(key)
                if "reopened" in case["case"]:
                    self.finish("V")
                    self.record("V", "reopen")
                self.assertEqual(sorted(case["clear_actions"]),
                                 sorted(k for k, r in self.rows().items() if r["eligible"]))

    def test_answer_home_subject_and_later_evidence_replay(self):
        self.confirm()
        source = self.brief.read_bytes()
        original = self.args_for("A", "accept")
        self.assertEqual(self.rows()["A"]["releases"], [PROJECT+"C", PROJECT+"V"])
        result = self.record("A", "accept")
        self.assertEqual(result["newly_ready"], [PROJECT+"C", PROJECT+"V"])
        self.assertEqual(self.brief.read_bytes(), source)
        self.assertEqual(self.rows()["A"]["fingerprint"], original["subject"])
        self.assertTrue(dated_edit.record_event(self.root, **original)["replay"])
        self.assertEqual(self.question.read_text().count("[[event]]"), 1)
        with self.assertRaises(ValueError):
            dated_edit.record_event(self.root, **dict(original, evidence="different answer"))
        self.brief.write_text("Preface\n" + self.brief.read_text())
        self.assertTrue(self.rows()["A"]["completed"])
        self.substitute(self.brief, "**Footsteps**", "**Snowfall**")
        view = self.rows()
        self.assertFalse(view["A"]["completed"])
        self.assertEqual(view["A"]["stale_events"], ["A-accept"])
        self.assertEqual(view["V"]["blocking"], [DOC+"A"])

    def test_no_decision_from_a_tick_or_an_unversioned_delivery(self):
        self.confirm()
        self.finish("A")
        self.substitute(self.project, 'subject = "writing-v1"', 'subject = "latest"')
        self.checked("C")
        self.assertEqual(self.rows()["C"]["state"], "unknown")
        with self.assertRaises(ValueError):
            self.record("C", "complete")
        self.substitute(self.project, 'subject = "latest"', 'subject = "writing-v2"')
        self.record("C", "complete")
        self.finish("V")
        self.checked("D")
        self.assertFalse(self.rows()["D"]["completed"])
        self.record("D", "accept")
        self.assertTrue(self.rows()["D"]["completed"])
        self.substitute(self.project, 'subject = "design-v1"', 'subject = "design-v2"')
        rows = self.rows()
        self.assertFalse(rows["D"]["completed"])
        self.assertFalse(rows["B"]["completed"])
        self.assertTrue(rows["E"]["eligible"])
        self.record("V", "complete", "new-version")
        self.assertTrue(self.rows()["B"]["completed"])
        self.assertFalse(self.rows()["D"]["completed"])

    def test_input_task_needs_both_proof_and_its_own_affirmative_verdict(self):
        self.confirm()
        self.substitute(self.project, 'action = "review"', 'action = "input"')
        for key in ("A", "C", "V"):
            self.finish(key)
        self.record("D", "accept")
        self.assertFalse(self.rows()["D"]["completed"])
        self.checked("D")
        self.assertTrue(self.rows()["D"]["completed"])
        self.record("D", "reopen")
        self.assertFalse(self.rows()["D"]["completed"])

    def test_approval_is_specific_to_reviewed_head_and_the_question(self):
        self.confirm()
        self.substitute(self.question, 'action = "input"',
                        'action = "approval"\nsubject = "commit-4829a5b6"')
        original = self.args_for("A", "accept")
        self.record("A", "accept")
        self.assertTrue(self.rows()["A"]["completed"])
        self.substitute(self.question, "4829a5b6", "aac16bed")
        self.assertTrue(self.rows()["A"]["eligible"])
        with self.assertRaisesRegex(ValueError, "stale"):
            dated_edit.record_event(self.root, **dict(original, event_id="different"))

    def test_two_independent_results_yield_one_return_then_reopen_one_member(self):
        self.confirm()
        for key in ("A", "C"):
            self.finish(key)
        self.assertIn(PROJECT+"D", self.rows()["V"]["releases"])
        result = self.finish("V")
        self.assertEqual(result["newly_ready"], [PROJECT+"D"])
        self.finish("D")
        self.finish("E")
        old = self.args_for("D", "accept", "late")
        result = self.record("V", "reopen")
        self.assertIn(PROJECT+"D", result["invalidated"])
        self.assertTrue(self.rows()["E"]["completed"])
        self.assertEqual(self.rows()["D"]["state"], "waiting")
        self.record("V", "complete", "V-redone")
        self.assertTrue(self.rows()["D"]["eligible"])
        with self.assertRaises(ValueError):
            dated_edit.record_event(self.root, **old)

    def test_refused_pickup_is_a_lead_problem_and_replacement_gets_new_subject(self):
        self.confirm()
        self.finish("A")
        self.record("C", "offer")
        old = self.args_for("C", "acknowledge", offer="C-offer")
        self.assertEqual(self.rows()["C"]["state"], "offered")
        for fields in ({"actor": OWNER}, {"offer": "other"}):
            with self.assertRaises(ValueError):
                dated_edit.record_event(self.root, **{**old, **fields})
        self.record("C", "refuse", offer="C-offer")
        row = self.rows()["C"]
        self.assertEqual(row["state"], self.cases["refused pickup"]["state"])
        self.assertFalse(row["completed"])
        self.assertFalse(row["releases"])
        self.assertEqual(row["follow_up"], LEAD)
        self.assertFalse(self.rows()["E"]["eligible"])
        self.record("C", "reopen")
        with self.assertRaises(ValueError):
            dated_edit.record_event(self.root, **old)
        self.record("C", "offer", "second-offer")
        old = self.args_for("C", "acknowledge", offer="second-offer")
        self.substitute(self.project, 'holder = "agent:writing-1"\ngeneration = 1',
                        'holder = "agent:writing-2"\ngeneration = 2')
        with self.assertRaises(ValueError):
            dated_edit.record_event(self.root, **old)
        self.assertIsNone(self.rows()["C"]["handoff"])
        self.record("C", "offer", "reassigned")
        self.record("C", "acknowledge", "fresh", offer="reassigned")
        self.assertEqual(self.rows()["C"]["state"], "acknowledged")

    def test_undated_prose_superseded_and_declined(self):
        self.confirm()
        self.substitute(self.question, 'deadline = "2027-01-11T10:00:00Z"\n', "")
        self.assertEqual(self.rows()["A"]["date_flags"], self.cases["undated request"]["flags"])
        self.record("A", "decline")
        self.assertEqual(self.rows()["A"]["state"], self.cases["declined action"]["state"])
        self.assertEqual(self.rows()["A"]["releases"], [])
        self.assertFalse(self.rows()["C"]["eligible"])
        self.record("A", "reopen")
        self.record("A", "accept", "decided")
        self.substitute(self.tasks, "| N | — |", "| N | after editorial clearance |", 1)
        self.assertFalse(self.rows()["V"]["eligible"])
        self.substitute(self.tasks, "[ ]", self.cases["superseded proof"]["progress"], 2)
        self.assertFalse(self.rows()["C"]["completed"])
        self.assertFalse(self.rows()["E"]["eligible"])


class Dates(DatedCase):
    def test_source_midnight_does_not_follow_the_viewer(self):
        case = self.cases["source midnight"]
        self.substitute(self.question, 'schema = ', f'zone = "{case["zone"]}"\nschema = ')
        self.substitute(self.question, 'deadline = "2027-01-11T10:00:00Z"',
                        'deadline = "2027-01-10"\nplan_day = "2027-01-10"')
        item = self.rows(at=case["at"], zone=case["display"])["A"]
        self.assertIn("overdue", item["date_flags"])
        self.assertIn("today", item["date_flags"])
        self.assertNotIn("overdue", self.rows(at="2027-01-10T09:59:59Z")["A"]["date_flags"])
        self.assertEqual(self.rows(at=case["at"], zone="Pacific/Auckland")["A"]["plan_day"],
                         item["plan_day"])

    def test_unknown_zone_is_never_an_implicit_deadline_or_free_start(self):
        self.confirm()
        self.substitute(self.question, 'deadline = "2027-01-11T10:00:00Z"',
                        'not_before = "2027-01-11"')
        self.assertEqual(self.rows()["A"]["state"], "unknown")
        self.substitute(self.question, 'schema = ', 'zone = "Pacific/Kiritimati"\nschema = ')
        self.assertTrue(self.rows()["A"]["eligible"])

    def test_repeated_hour_and_inherited_start(self):
        self.confirm()
        self.finish("A")
        case = self.cases["repeated hour"]
        self.substitute(self.project, 'kind = "block"',
                        f'kind = "block"\nnot_before = "{case["not_before"]}"')
        self.substitute(self.project, 'id = "C"', f'id = "C"\ndeadline = "{case["deadline"]}"')
        self.assertEqual(self.rows()["C"]["state"], "later")
        later = self.rows(at="2027-11-07T01:03:00-05:00", zone="America/New_York")
        self.assertTrue(later["C"]["eligible"])
        self.assertNotIn("overdue", later["C"]["date_flags"])
        bad = self.cases["inherited start"]
        self.substitute(self.project, case["deadline"], bad["deadline"])
        self.substitute(self.project, case["not_before"], bad["not_before"])
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_no_answer_before_recording_or_after_an_observation_cutoff(self):
        self.confirm()
        late = "2027-01-11T11:00:00Z"
        self.record("A", "accept", recorded_at=late)
        self.assertEqual(self.rows()["A"]["pending_events"], ["A-accept"])
        self.assertFalse(self.rows()["A"]["completed"])
        self.assertFalse(self.rows(at=late, observed_at=CLOCK["at"])["A"]["completed"])
        self.assertTrue(self.rows(at=late)["A"]["completed"])
        with self.assertRaises(ValueError):
            self.rows(zone="Missing/Zone")


class TypedHoldEvent(DatedCase):
    """F7: a card held by a typed task-event survives zero status prose."""

    def test_typed_hold_event_holds_a_card_with_no_status_prose(self):
        self.confirm()
        self.assertNotIn("Held", self.tasks.read_text())
        self.assertEqual(self.rows()["V"]["state"], "waiting")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)
        store = TaskEventStore(self.root / "projects/launch", "launch")
        store.append([new_event("launch", "V", "hold", "agent:design-1",
                                reason="awaiting legal clearance")], expected=store.head())
        row = self.rows()["V"]
        self.assertEqual(row["state"], "held")
        self.assertTrue(row["event_held"])
        self.assertEqual(row["event_hold_reason"], "awaiting legal clearance")
        self.assertIn("awaiting legal clearance", row["reasons"])
        self.assertFalse(row["eligible"])
        self.assertNotIn("event_held", self.rows()["C"])
