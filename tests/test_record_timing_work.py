"""A project clock accompanies the graph without becoming a unit of work."""
import json
import subprocess

from otto import dated_edit, dated_source, dated_work
from test_dated_work import CLOCK, DatedCase, LEAD, PROJECT


REF = "studio::project:launch"
ID = "project:launch"


class RecordTimingWork(DatedCase):
    def schedule(self, text):
        self.substitute(self.project, "[[item]]", f"[timing]\n{text}\n\n[[item]]", 1)

    def test_owner_has_a_clock_but_no_occurrence_and_no_action(self):
        before = self.rows()
        self.schedule('intent = "confirmed"\nfollow_up = "role:producer"\n'
                      'not_before = "2027-01-11T09:00:00-04:00"\n'
                      'check_at = "2027-01-11T04:00:00-05:00"\n'
                      'deadline = "2027-01-11T08:00:00.123456-05:00"')
        rows = self.rows()
        owner = rows.pop(ID)
        self.assertEqual(rows, before)
        self.assertEqual((owner["ref"], owner["kind"], owner["state"]), (REF, "record", "record"))
        self.assertEqual(set(owner["date_flags"]), {"today", "check_due", "starts_later"})
        self.assertFalse(owner["completed"] or owner["eligible"])
        for attr in ("actor", "holder", "generation", "handoff", "occurrence", "fingerprint",
                     "receipt", "event", "offer"):
            self.assertIsNone(owner[attr])
        for attr in ("requires", "successors", "blocking", "releases", "history"):
            self.assertEqual(owner[attr], [])
        at = "2027-01-11T13:00:00.123456Z"
        self.assertEqual(set(self.rows(at=at)[ID]["date_flags"]), {"today", "check_due"})
        self.assertIn("overdue", self.rows(at=at.replace("456", "457"))[ID]["date_flags"])
        bundle = dated_source.read_sources(self.root)
        for kind in ("offer", "acknowledge", "refuse", "accept", "decline", "reopen", "complete"):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "record timing"):
                dated_work.event_record(bundle, item=REF, actor=LEAD, kind=kind, event_id="e",
                                        subject=None, evidence="evidence", **CLOCK)

    def test_zone_is_required_only_for_civil_boundaries(self):
        self.schedule('plan_day = "2027-01-11"\ncheck_at = "2027-01-11"')
        row = self.rows()[ID]
        self.assertEqual(row["state"], "proposed")
        self.assertIn("source timezone required", row["reasons"])
        self.assertEqual(set(row["date_flags"]), {"today", "unresolved_time"})
        self.substitute(self.project, "[timing]", 'zone = "Pacific/Auckland"\n[timing]')
        row = self.rows(at="2027-01-10T11:00:00Z")[ID]
        self.assertEqual(set(row["date_flags"]), {"today", "check_due"})
        self.assertEqual(row["plan_day"], "2027-01-11")
        self.assertFalse(row["eligible"])

    def test_move_project_with_active_handoff_and_prior_evidence(self):
        self.confirm()
        self.finish("A")
        self.finish("C")
        self.record("V", "offer")
        children = self.rows()
        self.assertEqual(children["V"]["state"], "offered")
        self.assertTrue(children["C"]["completed"])
        self.schedule('intent = "confirmed"\nfollow_up = "role:producer"\n'
                      'deadline = "2027-01-11T18:00:00Z"')
        deadline = "2027-01-12T10:00:00.025+05:30"
        change = {"ref": REF, "actor": LEAD, "set": {"deadline": deadline}}
        args = ("work", "edit", json.dumps(change), "--at", CLOCK["at"], "--zone", "UTC", "--json")
        preview = json.loads(self.invoke(*args))
        self.assertTrue(preview["can_apply"])
        self.assertEqual([x["ref"] for x in preview["changed"]], [REF])
        self.assertFalse(preview["newly_blocked"] or preview["newly_ready"] or preview["invalidated"])
        applied = json.loads(self.invoke(*args, "--apply", preview["preview_id"]))
        after = self.snapshot()
        self.assertEqual(after["revision"], applied["after_revision"])
        rows = self.rows()
        self.assertEqual(rows.pop(ID)["deadline"], deadline)
        self.assertEqual(rows, children)
        self.assertTrue(dated_edit.record_event(self.root, **self.args_for("V", "offer"))["replay"])
        self.record("V", "acknowledge", offer="V-offer")
        self.finish("V")
        self.assertTrue(self.rows()["D"]["eligible"])
        self.assertEqual(self.rows()[ID]["deadline"], deadline)

    def test_inserting_a_timed_group_preserves_the_project(self):
        self.schedule('target = "2027-01-14T13:40:00Z"')
        before = self.rows()[ID]
        spec = json.loads((self.root / "insert.json").read_text())
        spec["block"]["target"] = "2027-01-11T17:30:00+02:00"
        spec["tasks"][0]["target"] = "2027-01-11T14:45:00Z"
        result = json.loads(self.invoke("work", "insert", json.dumps(spec), "--at", CLOCK["at"], "--json"))
        self.assertNotIn(REF, [item["ref"] for item in result["changed"]])
        self.assertFalse(result["can_apply"])
        subprocess.run(["git", "apply", "-"], input=result["patch"], cwd=self.root, text=True,
                       capture_output=True, check=True)
        rows = self.rows()
        self.assertEqual(rows[ID], before)
        self.assertEqual(rows["print"]["target"], spec["block"]["target"])
        key = "print-" + spec["tasks"][0]["id"]
        self.assertEqual(rows[key]["target"], spec["tasks"][0]["target"])
        self.assertIn(PROJECT + "print", rows["D"]["requires"])
