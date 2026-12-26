"""Private ranking is independent of evidence, actor, dispatch and block structure."""
import json

from otto import dated_edit, dated_insert
from test_dated_work import CLOCK, DOC, DatedCase, LEAD, OWNER, PROJECT


class PriorityTests(DatedCase):
    def default(self, value):
        self.substitute(self.project, "[[item]]", f"priority = {value}\n[[item]]", 1)

    def test_legacy_shape_and_both_override_directions(self):
        rows = self.rows()
        self.assertTrue(all("priority" not in r and "priority_source" not in r
                            for r in rows.values()))
        self.default(3)
        for key, value in (("B", 2), ("C", 4), ("D", 1)):
            self.substitute(self.project, f'id = "{key}"', f'id = "{key}"\npriority = {value}')
        ranked = self.rows()
        self.assertEqual([(ranked[k]["priority"], ranked[k]["priority_source"])
                          for k in ("B", "V", "C", "D", "E")],
                         [(2, "item"), (3, "record"), (4, "item"), (1, "item"), (3, "record")])
        self.assertNotIn("priority", ranked["A"])
        for key, before in rows.items():
            self.assertEqual(before, {k: v for k, v in ranked[key].items()
                                      if k not in {"priority", "priority_source"}})
        self.substitute(self.project, "priority = 3", "priority = 1")
        self.assertEqual(self.rows()["V"]["priority"], 1)
        self.assertEqual(self.rows()["C"]["priority"], 4)

    def test_removing_default_only_changes_inherited_rows_in_preview(self):
        self.substitute(self.project, 'id = "V"', 'id = "V"\npriority = 5')
        without_default = self.project.read_text()
        self.default(5)
        path = self.project.relative_to(self.root).as_posix()
        result = dated_edit.preview(self.root, **CLOCK, change={"replace": {path: without_default}})
        self.assertFalse(result["can_apply"])  # Whole-record changes require source review.
        self.assertEqual([x["ref"] for x in result["changed"]],
                         [PROJECT + k for k in ("B", "C", "D", "E")])
        for item in result["changed"]:
            self.assertEqual(item["before"]["priority_source"], "record")
            self.assertNotIn("priority", item["after"])
            self.assertNotIn("priority_source", item["after"])

    def test_reject_bad_values_and_masked_bad_defaults(self):
        original = self.question.read_text()
        for bad in ["true", "0", "-1", "6", "1.0", '"1"', '"P1"', "[1]"]:
            for data in [original + f"priority = {bad}\n",
                         f"priority = {bad}\n" + original + "priority = 2\n"]:
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "priority"):
                    self.question.write_text(data)
                    self.snapshot()

    def test_human_next_action_on_role_work_does_not_override_hold(self):
        self.default(4)
        self.substitute(self.project, 'id = "V"',
                        'id = "V"\nnext_actor = "person:owner"\npriority = 1')
        args = ("today", "--at", CLOCK["at"], "--actor", OWNER, "--view", "chairman")
        rows = json.loads(self.invoke(*args, "--json"))["items"]
        self.assertEqual([r["id"] for r in rows], ["A", "D", "V"])  # deadlines first
        self.assertEqual(rows[2]["actor"], OWNER)
        self.assertEqual(rows[2]["assignee"], "agent:design")
        self.assertTrue(rows[2]["blocking"])
        self.assertFalse(rows[2]["eligible"])
        self.assertIn("P4 from record", self.invoke(*args))

    def test_strict_next_actor_filters_before_indexing_the_week(self):
        self.substitute(self.project, 'id = "C"',
                        'id = "C"\nholder = "person:owner"\ngeneration = 1')
        self.substitute(self.project, 'id = "D"', 'id = "D"\nnext_actor = "role:editor"')
        args = ("today", "--at", CLOCK["at"], "--week", "2027-01-11", "--json")
        broad = json.loads(self.invoke(*args, "--actor", OWNER, "--view", "chairman"))
        self.assertEqual([i["id"] for i in broad["items"]], ["A", "C"])
        personal = json.loads(self.invoke(*args, "--next-actor", OWNER, "--view", "chairman"))
        self.assertEqual(personal["items"], broad["items"][:1])
        self.assertEqual(personal["week"]["days"]["2027-01-11"],
                         [{"key": DOC + "A", "fields": ["deadline"]}])
        self.assertEqual(personal["items"][0]["releases"], [PROJECT + "C", PROJECT + "V"])
        self.assertIn("invalid actor", self.invoke(*args, "--next-actor", "owner", status=1))

    def test_equal_deadline_priority_outranks_target(self):
        self.default(4)
        self.substitute(self.project, 'id = "V"', 'id = "V"\npriority = 1')
        for key in ("V", "C"):
            self.substitute(self.project, f'id = "{key}"',
                            f'id = "{key}"\ndeadline = "2027-01-11T15:00:00Z"')
        rows = json.loads(self.invoke("today", "--at", CLOCK["at"], "--json"))["items"]
        self.assertEqual([row["id"] for row in rows[:4]], ["A", "V", "C", "D"])

    def test_edit_preserves_active_pickup_and_cannot_bypass_authority(self):
        self.confirm()
        self.finish("A")
        self.record("V", "offer")
        self.record("V", "acknowledge", offer="V-offer")
        old = self.rows()["V"]
        change = dict(ref=PROJECT + "V", actor=LEAD, set={"priority": 1})
        with self.assertRaisesRegex(ValueError, "follow_up"):
            dated_edit.preview(self.root, **CLOCK, change=dict(change, actor=OWNER))
        preview = dated_edit.preview(self.root, **CLOCK, change=change)
        self.assertFalse(preview["invalidated"])
        self.assertFalse(preview["newly_ready"])
        self.assertFalse(preview["dispatch"])
        dated_edit.preview(self.root, **CLOCK, change=change, apply=preview["preview_id"])
        self.assertEqual(self.rows()["V"], dict(old, priority=1, priority_source="item"))

    def test_edit_and_clear_keep_existing_acceptance(self):
        self.confirm()
        self.finish("A")
        self.question.write_text("priority = 3\n" + self.question.read_text())
        old = self.rows()["A"]
        for value, expected in [(1, "item"), (None, "record")]:
            change = dict(ref=DOC + "A", actor=LEAD, set={"priority": value})
            result = dated_edit.preview(self.root, **CLOCK, change=change)
            self.assertEqual(result["changed"][0]["after"]["priority_source"], expected)
            self.assertFalse(result["invalidated"])
            self.assertTrue(result["can_apply"])
            dated_edit.preview(self.root, **CLOCK, change=change, apply=result["preview_id"])
            row = self.rows()["A"]
            self.assertEqual(row["priority"], value or 3)
            self.assertEqual(row["fingerprint"], old["fingerprint"])
            self.assertTrue(row["completed"])
            if value == 1:
                for bad in (True, 1.0):
                    change["set"]["priority"] = bad
                    with self.assertRaises(ValueError):
                        dated_edit.preview(self.root, **CLOCK, change=change)

    def test_insert_separate_block_and_member_priorities(self):
        spec = json.loads((self.root / "insert.json").read_text())
        spec["block"]["priority"] = 1
        spec["tasks"][0]["priority"] = 3
        preview = dated_insert.insert(self.root, **CLOCK, spec=spec)
        items = {x["ref"]: x["after"] for x in preview["changed"]}
        self.assertEqual(items[PROJECT + "print"]["priority"], 1)
        self.assertEqual(items[PROJECT + "print-art"]["priority"], 3)
        self.assertNotIn("priority", items[PROJECT + "print-copy"])
        self.assertFalse(preview["dispatch"])
