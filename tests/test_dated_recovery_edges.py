"""Receipt recovery and partial rollbacks in disposable Lantern walk copies."""

from otto import dated_edit
from test_dated_work import CLOCK, DatedCase, LEAD, PROJECT


class RecoveryEdges(DatedCase):
    def setUp(self):
        super().setUp()
        self.confirm()

    def change(self, key, *, proposal=False, **fields):
        edit = dict(actor=LEAD, ref=self.rows()[key]["ref"], set=fields)
        args = dict(change=edit, **CLOCK)
        preview = dated_edit.preview(self.root, **args)
        self.assertEqual(preview["can_apply"], not proposal, preview["reasons"])
        if proposal:
            with self.assertRaisesRegex(ValueError, "proposal only"):
                dated_edit.preview(self.root, apply=preview["preview_id"], **args)
        else:
            dated_edit.preview(self.root, apply=preview["preview_id"], **args)
        return preview

    def test_returning_holder_needs_a_generation_above_all_receipts(self):
        self.finish("A")
        self.finish("C")
        first = 'holder = "agent:writing-1"\ngeneration = 1'
        second = 'holder = "agent:writing-2"\ngeneration = 2'
        self.substitute(self.project, first, second)
        self.record("C", "offer")
        self.record("C", "refuse", offer="C-offer")
        self.assertEqual(self.rows()["C"]["state"], "refused")
        for invalid in (first, first.replace("generation = 1", "generation = 2")):
            self.substitute(self.project, second, invalid)
            with self.assertRaisesRegex(ValueError, "generation"):
                self.snapshot()
            self.substitute(self.project, invalid, second)
        self.substitute(self.project, second, first.replace("generation = 1", "generation = 3"))
        rows = self.rows()
        self.assertTrue(rows["C"]["eligible"])
        self.assertFalse(rows["E"]["eligible"])
        self.assertEqual(rows["C"]["stale_events"], ["C-complete", "C-offer", "C-refuse"])
        self.record("C", "complete", "returned")
        self.assertTrue(self.rows()["E"]["eligible"])

    def test_checked_task_reopens_then_loses_its_source_check(self):
        self.substitute(self.project, 'needs = ["studio::document:brief::A"]', "needs = []")
        self.checked("C")
        self.assertTrue(self.rows()["C"]["completed"])
        saved = self.project.read_bytes()
        self.change("C", subject="writing-v2", proposal=True)
        self.assertEqual(self.project.read_bytes(), saved)
        self.record("C", "reopen")
        self.substitute(self.tasks, "[x] [proof](proof/C/v1)", "[ ]")
        self.assertEqual(self.rows()["C"]["occurrence"], "C-reopen")
        self.assertTrue(self.rows()["C"]["eligible"])
        self.assertFalse(self.rows()["E"]["eligible"])
        self.checked("C", "v2")
        with self.assertRaisesRegex(ValueError, "no response"):
            self.record("C", "reopen", "duplicate")
        self.assertFalse(self.rows()["C"]["completed"])
        self.record("C", "complete")
        self.assertTrue(self.rows()["E"]["eligible"])

    def test_cannot_rebind_checked_proof_by_removing_last_predecessor(self):
        self.checked("C")
        self.change("B", needs=[], proposal=True)
        self.assertFalse(self.rows()["C"]["completed"])
        self.assertFalse(self.rows()["E"]["eligible"])

    def test_returning_proof_keeps_a_new_pickup_on_the_reopened_occurrence(self):
        self.finish("A")
        self.finish("C")
        self.record("C", "reopen")
        self.substitute(self.tasks, "[x] [proof](proof/C/v1)", "[ ]")
        self.record("C", "offer")
        self.record("C", "acknowledge", offer="C-offer")
        self.checked("C")
        row = self.rows()["C"]
        self.assertEqual(row["occurrence"], "C-reopen")
        self.assertEqual(row["state"], "acknowledged")
        self.assertEqual(row["handoff"]["offer"], "C-offer")
        self.record("C", "complete", "fresh")
        self.assertTrue(self.rows()["E"]["eligible"])

    def test_completion_follows_the_proof_not_just_the_tick(self):
        self.finish("A")
        self.record("C", "offer")
        self.record("C", "acknowledge", offer="C-offer")
        self.checked("C")
        self.assertEqual(self.rows()["C"]["state"], "acknowledged")
        old = self.args_for("C", "complete")
        self.record("C", "complete")
        self.finish("E")
        self.substitute(self.tasks, "proof/C/v1", "proof/C/v2")
        rows = self.rows()
        self.assertFalse(rows["C"]["completed"])
        self.assertIn("C-complete", rows["C"]["stale_events"])
        self.assertEqual(rows["E"]["state"], "waiting")
        with self.assertRaisesRegex(ValueError, "stale"):
            dated_edit.record_event(self.root, **dict(old, event_id="mistaken-retry"))
        self.record("C", "complete", "new-proof")
        self.assertTrue(self.rows()["E"]["eligible"])
        self.substitute(self.tasks, "proof/C/v2", "proof/C/v1")
        self.assertFalse(self.rows()["C"]["completed"])
        self.assertFalse(self.rows()["E"]["eligible"])

    def test_delayed_verdict_cannot_post_after_a_prerequisite_reopens(self):
        for key in ("A", "C", "V"):
            self.finish(key)
        self.checked("D")
        args = self.args_for("D", "accept", recorded_at="2027-01-11T11:00:00Z")
        token = dated_edit.record_event(self.root, **args)["preview_id"]
        self.record("V", "reopen", at="2027-01-11T10:00:00Z")
        saved = self.project.read_bytes()
        for apply in (None, token):
            with self.assertRaisesRegex(ValueError, "stale"):
                dated_edit.record_event(self.root, apply=apply, **args)
        self.assertEqual(saved, self.project.read_bytes())

    def test_upstream_reopen_cannot_silently_discard_active_pickup(self):
        self.finish("A")
        self.record("C", "offer")
        self.record("C", "acknowledge", offer="C-offer")
        saved = self.question.read_bytes()
        args = self.args_for("A", "reopen")
        preview = dated_edit.record_event(self.root, **args)
        self.assertIn("active handoff requires source review", preview["reasons"])
        with self.assertRaisesRegex(ValueError, "proposal only"):
            dated_edit.record_event(self.root, apply=preview["preview_id"], **args)
        self.assertEqual(saved, self.question.read_bytes())
        self.assertEqual(self.rows()["C"]["state"], "acknowledged")
        self.record("C", "reopen")
        self.record("A", "reopen")
        self.assertEqual(self.rows()["C"]["state"], "waiting")

    def test_restoring_prior_subject_cannot_restore_an_old_acceptance(self):
        original = self.args_for("A", "accept")
        self.finish("A")
        self.change("A", subject="brief-v2")
        self.change("A", subject=None, proposal=True)
        self.record("A", "decline")
        self.change("A", subject=None)
        rows = self.rows()
        self.assertEqual(rows["A"]["stale_events"], ["A-accept", "A-decline"])
        self.assertTrue(rows["A"]["eligible"])
        self.assertFalse(rows["C"]["eligible"])
        with self.assertRaisesRegex(ValueError, "stale"):
            dated_edit.record_event(self.root, **dict(original, event_id="new-id"))
        self.record("A", "accept", "fresh")
        self.assertTrue(self.rows()["C"]["eligible"])

    def test_moving_start_and_unresolved_check_preserves_the_result(self):
        for key in ("A", "C", "E"):
            self.finish(key)
        before = self.rows()
        preview = self.change("C", not_before="2027-01-12T10:00:00Z", check_at="2027-01-12")
        self.assertEqual(preview["invalidated"], [])
        rows = self.rows()
        self.assertIn("starts_later", rows["C"]["date_flags"])
        self.assertIn("unresolved_time", rows["C"]["date_flags"])
        for key in ("C", "E"):
            self.assertEqual(rows[key]["result"], before[key]["result"])

    def test_checked_unversioned_successor_is_never_an_immediate_release(self):
        self.checked("C")
        for version in ("HEAD~1", "HEAD^", "draft-latest", "latest.pdf", "refs/heads/topic"):
            with self.subTest(version=version):
                self.substitute(self.project, 'subject = "writing-v1"', f'subject = "{version}"')
                self.assertEqual(self.rows()["A"]["releases"], [PROJECT + "V"])
                self.substitute(self.project, f'subject = "{version}"', 'subject = "writing-v1"')
        self.substitute(self.project, 'subject = "writing-v1"', 'subject = "HEAD~1"')
        self.assertEqual(self.finish("A")["newly_ready"], [PROJECT + "V"])
        self.assertEqual(self.rows()["C"]["state"], "unknown")
        with self.assertRaises(ValueError):
            self.record("C", "complete")
