"""Rehearse targeted owner edits on copied, local commitments."""
import subprocess
import tomllib

from otto import dated_edit
from test_dated_work import CLOCK, DOC, DatedCase, LEAD, PROJECT


RECORD = "studio::project:launch"
DOCUMENT = "studio::document:brief"
EDITOR = "role:lead"
WHEN = "2027-01-11T19:00:00.123456+05:30"


def move(**fields):
    return {"ref": RECORD, "actor": EDITOR, "set": fields}


class RecordTimingEdit(DatedCase):
    def preview(self, change, **options):
        return dated_edit.preview(self.root, change=change, **CLOCK, **options)

    def patch_only(self, change, **options):
        proposal = self.preview(change, **options)
        self.assertFalse(proposal["can_apply"] or proposal["applied"] or proposal["dispatch"])
        with self.assertRaisesRegex(ValueError, "proposal only"):
            self.preview(change, apply=proposal["preview_id"], **options)
        return proposal

    def apply_edit(self, change):
        result = self.preview(change)
        self.assertTrue(result["can_apply"], result["reasons"])
        written = self.preview(change, apply=result["preview_id"])
        self.assertTrue(written["applied"])
        self.assertEqual(self.snapshot()["revision"], result["after_revision"])
        return result

    def test_first_dates_are_a_reviewable_proposal_even_from_every_tasks_follow_up(self):
        old = self.project.read_bytes().rstrip().replace(b"\n", b"\r\n")
        self.project.write_bytes(old)
        children = self.rows()
        change = dict(move(target=WHEN, plan_day="2027-01-11"), actor=LEAD)
        result = self.patch_only(change)
        self.assertEqual(self.project.read_bytes(), old)
        self.assertEqual(result["critical_path"]["after"], result["critical_path"]["before"])
        added, = result["changed"]
        self.assertEqual((added["ref"], added["before"], added["after"]["state"]),
                         (RECORD, None, "proposed"))
        self.assertEqual(added["after"]["target"], WHEN)
        self.assertFalse(added["after"].get("follow_up") or added["after"]["eligible"])
        # A reviewed patch remains usable on a file without a final newline.
        subprocess.run(["git", "apply", "-"], cwd=self.root, input=result["patch"].encode(),
                       capture_output=True, check=True)
        self.assertEqual(self.project.read_bytes(), old + b'\r\n\r\n[timing]\r\n'
                         b'plan_day = "2027-01-11"\r\n' + f'target = "{WHEN}"\r\n'.encode())
        rows = self.rows()
        self.assertEqual(rows.pop("project:launch")["intent"], "proposed")
        self.assertEqual(rows, children)
        self.patch_only(move(target=None))

    def test_one_apply_can_set_change_and_clear_dates_preserving_comments_and_crlf(self):
        table = ('[timing] # top\ncheck_at = "2027-01-10"  # check note\n'
                 'intent = "confirmed"\nfollow_up = "role:lead"\n'
                 '  "target"  =  "2027-01-11T13:00Z"\t# keep comment\n')
        self.substitute(self.project, "[[item]]", table + "\n[[item]]", 1)
        old = self.project.read_text().rstrip().replace("\n", "\r\n").encode()
        self.project.write_bytes(old)
        children = self.rows()
        children.pop("project:launch")
        fields = dict(check_at=None, target=WHEN, plan_day="2027-01-12",
                      deadline="2027-01-12T08:00:00Z", not_before="2027-01-11T10:00:00Z")
        result = self.apply_edit(move(**fields))
        expected = old.replace(b'check_at = "2027-01-10"',
                               b'deadline = "2027-01-12T08:00:00Z"\r\n'
                               b'not_before = "2027-01-11T10:00:00Z"\r\n'
                               b'plan_day = "2027-01-12"\r\n')
        self.assertEqual(self.project.read_bytes(), expected.replace(b"2027-01-11T13:00Z", WHEN.encode()))
        after = self.rows()
        owner = after.pop("project:launch")
        self.assertEqual(owner["state"], "record")
        self.assertNotIn("check_at", owner)
        self.assertEqual({key: owner.get(key) for key in fields}, fields)
        self.assertEqual(after, children)
        self.assertEqual([x["ref"] for x in result["changed"]], [RECORD])
        self.assertEqual(result["affected_holders"], [EDITOR])

    def test_owner_only_can_clear_last_date_and_add_another_without_confirming(self):
        self.root = self.root / "solo"
        self.root.mkdir()
        (self.root / "otto.toml").write_bytes((self.root.parent / "otto.toml").read_bytes())
        (self.root / "documents").mkdir()
        (self.root / "documents/brief.md").write_text("# A brief\n")
        path = self.root / "documents/commitments.toml"
        path.write_text(self.question.read_text().partition("[[item]]")[0]
                        + '[timing]\nfollow_up = "role:lead"\ntarget = "2027-01-11" # note')
        clear = dict(move(target=None), ref=DOCUMENT)
        result = self.apply_edit(clear)
        self.assertEqual(result["critical_path"], {"before": [], "after": []})
        self.assertEqual(tomllib.loads(path.read_text())["timing"], {"follow_up": EDITOR})
        self.assertTrue(path.read_text().endswith(" # note"))
        self.apply_edit(dict(move(check_at=WHEN), ref=DOCUMENT))
        row, = self.snapshot()["items"]
        self.assertEqual((row["state"], row["check_at"]), ("proposed", WHEN))
        with self.assertRaisesRegex(ValueError, "absent"):
            self.preview(clear)

    def test_no_actor_no_role_or_partial_read_cannot_authorize_an_edit(self):
        self.project.write_text(self.project.read_text() + "\n[timing] # no role")
        result = self.patch_only(move(target=WHEN))
        self.assertIn(f'+target = "{WHEN}"', result["patch"])
        self.assertTrue(self.project.read_text().endswith("[timing] # no role"))
        self.question.write_text(self.question.read_text() + '\n[timing]\nfollow_up = "role:lead"\n')
        edit = dict(move(target=WHEN), ref=DOCUMENT)
        self.patch_only({"ref": DOCUMENT, "set": edit["set"]})
        self.patch_only(edit, paths=["documents/commitments.toml"])
        self.assertTrue(self.preview(edit)["can_apply"])
        with self.assertRaisesRegex(ValueError, "follow_up"):
            self.preview(dict(edit, actor=LEAD))

    def test_unknown_record_and_non_date_changes_fail_before_writing(self):
        old = self.project.read_bytes()
        for ref in ("other::project:launch", "project:launch", RECORD + "::",
                    "studio::project:other", RECORD + "::missing", None):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.preview(dict(move(target=WHEN), ref=ref))
        with self.assertRaises(ValueError):
            self.preview(move(target=WHEN), paths=["documents/commitments.toml"])
        bad = [dict(intent="confirmed"), dict(follow_up=EDITOR), dict(hold="wait"),
               dict(assignee=LEAD), dict(summary="new"), dict(members=["C"]), dict(needs=["V"]),
               dict(subject="v2"), dict(target=None), dict(target=True), dict(plan_day=WHEN),
               dict(check_at="2027-01-11T12:00"), dict(not_before="2027-01-12T00:00Z", deadline=WHEN)]
        for fields in bad:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.preview(move(**fields))
        self.assertEqual(self.project.read_bytes(), old)
        with self.assertRaisesRegex(ValueError, "must be proposed"):
            self.preview({"replace": {"projects/launch/commitments.toml": old.decode()
                                      + '\n[timing]\nintent="confirmed"\nfollow_up="role:lead"\n'}})

    def test_retained_preview_is_bound_to_child_and_sibling_and_exact_operation(self):
        self.project.write_text(self.project.read_text() + '\n[timing]\nfollow_up="role:lead"\n')
        original = self.project.read_bytes()
        edit = move(target=WHEN)
        token = self.preview(edit)["preview_id"]
        child = {"ref": PROJECT + "V", "actor": LEAD, "set": edit["set"]}
        for other in (move(deadline=WHEN), child):
            with self.assertRaisesRegex(ValueError, "stale"):
                self.preview(other, apply=token)
        self.question.write_text(self.question.read_text() + "\n# sibling revision")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.preview(edit, apply=token)
        self.assertEqual(self.project.read_bytes(), original)
        token = self.preview(edit)["preview_id"]
        self.apply_edit(child)
        with self.assertRaisesRegex(ValueError, "stale"):
            self.preview(edit, apply=token)
        self.assertNotIn("target", self.rows()["project:launch"])
        applied = self.apply_edit(edit)
        with self.assertRaisesRegex(ValueError, "stale"):
            self.preview(edit, apply=applied["preview_id"])

    def test_conflicts_are_warnings_limited_to_later_dates_in_this_companion(self):
        self.confirm()
        self.finish("A")
        self.project.write_text(self.project.read_text() + '\n[timing]\nfollow_up="role:lead"\n')
        old = self.rows()
        result = self.apply_edit(move(deadline="2027-01-11T15:00:00+02:00"))
        self.assertEqual(result["conflicts"]["before"], [])
        self.assertCountEqual(result["conflicts"]["after"], [
            dict(ref=PROJECT + key, record=RECORD, reason=field + " after record deadline")
            for key, field in (("V", "target"), ("B", "target"), ("D", "deadline"))])
        self.assertFalse(result["newly_blocked"] or result["invalidated"] or result["newly_ready"])
        self.assertEqual(self.rows()["C"], old["C"])
        self.assertTrue(self.rows()["V"]["eligible"])
        child = dict(ref=PROJECT + "C", actor=LEAD, set={"target": "2027-01-11T13:00:00.000001Z"})
        self.assertIn(dict(ref=child["ref"], record=RECORD, reason="target after record deadline"),
                      self.preview(child)["conflicts"]["after"])
        early = self.preview(move(deadline="2027-01-11T08:00:00Z"))
        self.assertNotIn(DOC + "A", [c["ref"] for c in early["conflicts"]["after"]])

    def test_civil_deadline_without_source_zone_cannot_order_offset_times(self):
        change = move(deadline="2027-01-11")
        self.assertEqual(self.preview(change)["conflicts"]["after"],
                         [dict(ref=RECORD, reason="unresolved source time zone")])
        self.project.write_text('zone = "Pacific/Kiritimati"\n' + self.project.read_text())
        warnings = self.preview(change)["conflicts"]["after"]
        self.assertEqual({c["ref"] for c in warnings if c.get("record") == RECORD},
                         {PROJECT + key for key in "BCDV"})
