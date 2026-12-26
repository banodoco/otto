"""Rehearse private priority changes and a combined week with temporary inputs."""
import subprocess
from unittest.mock import patch

from otto import dated_edit, plan_changes
from test_dated_work import CLOCK, DOC, DatedCase, LEAD, OWNER, PROJECT


def move(ref, **fields):
    return {"ref": ref, "set": fields}


class PlanChanges(DatedCase):
    def setUp(self):
        super().setUp()
        self.clock = self.enterContext(patch.object(plan_changes, "_observed_at",
                                                   return_value=CLOCK["at"]))

    def rank(self, ref, priority, actor=LEAD, apply=None):
        return plan_changes.reprioritise(self.root, ref, priority,
                                         actor=actor, apply=apply, **CLOCK)

    def batch(self, *changes, actor=LEAD):
        before = self.snapshot()
        report = plan_changes.preview_batch(self.root, list(changes), actor=actor, **CLOCK)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(report["before_revision"], before["revision"])
        self.assertFalse(report["applied"] or report["can_apply"] or report["dispatch"])
        return report

    def test_priority_override_apply_and_clear_are_the_original_edit(self):
        self.substitute(self.project, "[[item]]", "priority = 4\n[[item]]", 1)
        for value, expected in [(1, (1, "item")), (None, (4, "record"))]:
            before = self.snapshot()
            proposal = self.rank("V", value)
            operation = dict(move(PROJECT + "V", priority=value), actor=LEAD)
            self.assertEqual(proposal, dated_edit.preview(self.root, change=operation,
                                                          observed_at=CLOCK["at"], **CLOCK))
            self.assertEqual(before, self.snapshot())
            token = proposal["preview_id"]
            applied = self.rank(PROJECT + "V", value, apply=token)
            self.assertTrue(applied["applied"])
            self.assertFalse(applied["dispatch"])
            row = self.rows()["V"]
            self.assertEqual((row["priority"], row["priority_source"]), expected)
            self.assertEqual(row["blocking"], [DOC + "A"])

    def test_receipt_waits_for_observation_but_clock_drift_alone_keeps_preview_valid(self):
        self.confirm()
        self.finish("A")
        self.clock.return_value = "2027-01-11T08:59:58Z"
        token = self.rank("V", 2)["preview_id"]
        self.clock.return_value = "2027-01-11T08:59:59Z"
        change = move(PROJECT + "V", priority=2)
        single = self.rank("V", 2)
        self.assertEqual(token, single["preview_id"])
        multi = plan_changes.preview_workspaces([self.root], [change], actor=LEAD, **CLOCK)
        for preview in (single, self.batch(change), multi["workspaces"]["studio"]):
            self.assertEqual(preview["at"], CLOCK["at"])
            self.assertEqual(preview["observed_at"], self.clock.return_value)
            for side in ("before", "after"):
                row = preview["changed"][0][side]
                self.assertEqual(row["state"], "waiting")
                self.assertEqual(row["blocking"], [DOC + "A"])
                self.assertFalse(row["eligible"])
        self.clock.return_value = CLOCK["at"]
        with self.assertRaisesRegex(ValueError, "stale"):
            self.rank("V", 2, apply=token)
        refreshed = self.rank("V", 2)
        self.assertEqual(refreshed["changed"][0]["before"]["state"], "ready")
        self.clock.return_value = "2027-01-11T09:00:01Z"
        self.assertTrue(self.rank("V", 2, apply=refreshed["preview_id"])["applied"])

    def test_actor_target_rank_and_sibling_bytes_cannot_be_swapped(self):
        original = self.project.read_bytes()
        preview = self.rank("C", 2, actor=None)
        self.assertFalse(preview["can_apply"])
        with self.assertRaisesRegex(ValueError, "proposal only"):
            self.rank("C", 2, actor=None, apply=preview["preview_id"])
        token = self.rank("C", 2)["preview_id"]
        with self.assertRaisesRegex(ValueError, "follow_up"):
            self.rank("C", 2, actor=OWNER, apply=token)
        for key, rank in [("V", 2), ("C", 3)]:
            with self.assertRaisesRegex(ValueError, "stale"):
                self.rank(key, rank, apply=token)
        self.question.write_text(self.question.read_text() + "\n# changed sibling\n")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.rank("C", 2, apply=token)
        self.assertEqual(self.project.read_bytes(), original)

    def test_ambiguous_short_id_needs_the_exact_local_key(self):
        self.question.write_text(self.question.read_text() + '''
[[item]]
id = "V"
kind = "request"
summary = "Verify"
section = "Choose the opening"
follow_up = "role:producer"
''')
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.rank("V", 1)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.batch(move("V", plan_day="2027-01-12"))
        for key in (PROJECT + "V", DOC + "V"):
            self.assertEqual([x["ref"] for x in self.rank(key, 1)["changed"]], [key])
        for ref in (None, "v", "V ", "project:launch", PROJECT[:-2], "foreign::project:launch::V"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.rank(ref, 1)

    def test_combined_diff_preserves_every_change_and_catches_new_conflict(self):
        first = move("B", target="2027-01-11T15:00:00Z", priority=2)
        second = move(PROJECT + "D", deadline="2027-01-11T14:45:00Z")
        third = move("A", plan_day="2027-01-11")
        for entry in (first, second, third):
            self.assertEqual(self.batch(entry)["conflicts"]["after"], [])
        result = self.batch(first, second, third)
        self.assertEqual(result, self.batch(third, second, first))
        self.assertEqual(result["conflicts"]["after"], [
            dict(ref=PROJECT + "D", predecessor=PROJECT + "B",
                 reason="prerequisite planned after dependent")])
        self.assertEqual({i["ref"] for i in result["changed"]},
                         {DOC + "A", PROJECT + "B", PROJECT + "D"})
        # Inspect the reviewed patch in this disposable fixture.
        subprocess.run(["git", "apply", "-"], cwd=self.root, input=result["patch"].encode(),
                       capture_output=True, check=True)
        self.assertEqual(self.snapshot()["revision"], result["after_revision"])
        rows = self.rows()
        self.assertEqual(rows["A"]["plan_day"], third["set"]["plan_day"])
        self.assertEqual(rows["B"]["priority"], 2)
        self.assertEqual(rows["B"]["target"], first["set"]["target"])
        self.assertEqual(rows["D"]["deadline"], second["set"]["deadline"])

    def test_record_and_member_bounds_are_evaluated_on_the_final_plan(self):
        owner = PROJECT[:-2]
        self.substitute(self.project, 'id = "V"', 'id = "V"\ndeadline = "2027-01-11T15:00Z"')
        start = move("B", not_before="2027-01-12T10:00Z")
        later = move("V", deadline="2027-01-12T11:00Z")
        with self.assertRaisesRegex(ValueError, "earliest start"):
            self.batch(start)
        result = self.batch(start, later, move(owner, deadline="2027-01-12T10:30Z"))
        self.assertIn("first record timing requires a reviewed patch", result["reasons"])
        warning = dict(ref=PROJECT + "V", record=owner, reason="deadline after record deadline")
        self.assertIn(warning, result["conflicts"]["after"])

    def test_preview_identifies_ready_and_blocked_changes_without_moving_proof(self):
        self.confirm()
        self.finish("A")
        self.substitute(self.project, 'id = "V"', 'id = "V"\nnot_before = "2027-01-12T12:00Z"')
        result = self.batch(move("V", not_before=None), move("C", not_before="2027-01-12T10:00Z"))
        self.assertEqual(result["newly_ready"], [PROJECT + "V"])
        self.assertEqual(result["newly_blocked"], [PROJECT + "C"])
        self.assertFalse(result["invalidated"])
        self.assertTrue(self.rows()["A"]["completed"])

    def test_batch_keeps_custody_and_handoff_guards(self):
        self.confirm()
        self.finish("A")
        self.record("V", "offer")
        self.record("V", "acknowledge", offer="V-offer")
        change = move("V", plan_day="2027-01-12")
        self.assertIn("active handoff requires source review", self.batch(change)["reasons"])
        self.assertIn("no matching follow_up supplied", self.batch(change, actor=None)["reasons"])
        with self.assertRaisesRegex(ValueError, "follow_up"):
            self.batch(change, actor=OWNER)

    def test_batch_rejects_nonplanning_fields_invalid_ranks_and_duplicate_edits(self):
        for value in (True, "1", 1.0, 0, 6):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "priority"):
                self.rank("C", value)
        valid = move("V", priority=3)
        cases = [[], [valid, move(PROJECT + "V", plan_day="2027-01-12")],
                 [dict(valid, actor=LEAD)], [move("C", hold=None)], [move("V", needs=[])],
                 [move("C", priority=False)], [move("C", assignee=OWNER)],
                 [move(PROJECT[:-2], priority=1)], [move("D", deadline="2027-01-12T10:00")],
                 [valid, move("bad", priority=4)]]
        before = self.snapshot()
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.batch(*changes)
        self.assertEqual(self.snapshot(), before)

    def test_preview_refuses_racing_source_writes(self):
        read = dated_edit.read_sources

        def race(*args, **kwargs):
            if bool(kwargs.get("overrides")) == during_overrides:
                self.project.write_text(self.project.read_text() + "\n# another writer\n")
            return read(*args, **kwargs)

        with patch.object(dated_edit, "read_sources", side_effect=race):
            for during_overrides in (False, True):
                with self.assertRaisesRegex(ValueError, "source changed"):
                    self.batch(move("V", priority=2))
                with self.assertRaisesRegex(ValueError, "source changed"):
                    self.rank("V", 2)
        self.assertNotIn("priority", self.rows()["V"])
