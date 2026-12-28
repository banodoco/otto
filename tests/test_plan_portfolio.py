"""Source grants for planning. All identities and workspaces are fictional."""
import unittest
from unittest.mock import patch

import test_dated_portfolio as demo


V2 = "otto.dated-grant.v2"
LABELS = dict(initiative="festival", project="edition", block="proofs")


class PlanningPortfolio(unittest.TestCase):
    def setUp(self):
        self.p = demo.Portfolio()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        self.entry = self.p.add()
        self.name = self.entry["workspace"]
        self.path = self.p.base / self.entry["root"] / demo.COMPANION

    def grant(self, *rules, **options):
        return self.p.grant(self.entry, schema=V2, rules=rules, **options)

    def test_actor_is_an_exact_constraint_before_any_source_read(self):
        def denied(actor):
            with patch("otto.dated_portfolio._grant") as read, self.assertRaisesRegex(
                ValueError, "^invalid portfolio registry or request$"
            ) as error:
                self.p.read(actor=actor)
            read.assert_not_called()
            self.assertIsNone(error.exception.__context__)

        denied(demo.OWNER)  # An unfiltered registry cannot answer a personal query.
        self.p.header["actor"] = demo.OWNER
        self.grant(demo.rule(self.name), dict(demo.rule(self.name, "B", "other"), **LABELS),
                   actor=demo.OWNER)
        for actor in ("person:other", "agent:sealed-agent", "role:sealed-producer", "*", ""):
            with self.subTest(actor=actor):
                denied(actor)
        result = self.p.read(actor=demo.OWNER)
        self.assertEqual(result, self.p.read())
        self.assertFalse(result["partial"])
        self.p.assert_private(result)
        row, = result["items"]
        self.assertEqual(row["id"], "choose")
        self.assertTrue(row.keys().isdisjoint(LABELS))
        self.grant(demo.rule(self.name))  # A nonmatching source grant remains a gap.
        result = self.p.read(actor=demo.OWNER)
        self.assertEqual((result["partial"], result["items"]), (True, []))

    def test_exact_items_can_share_kind_rank_and_group_labels_independently(self):
        source = self.path.read_text().replace('id = "A"', 'id = "A"\npriority = 1')
        demo.write(self.path, "priority = 4\n" + source.replace(
            "[[item]]", '[timing]\nplan_day = "2027-01-11"\n[[item]]', 1)
            + '\n[[item]]\nid = "C"\nkind = "block"\nsummary = "sealed group"\nmembers = ["B"]\n')
        public = dict(demo.rule(self.name, fields=["state", "priority", "kind"]), **LABELS)
        second = demo.rule(self.name, "B", "other", fields=["state", "priority"])
        grouping = demo.rule(self.name, "C", "group", fields=["state", "kind"])
        record = dict(grouping, id="edition", ref=public["ref"].rsplit("::", 1)[0])
        self.grant(public, second, grouping, record)
        result = self.p.read()
        self.p.assert_private(result)
        self.assertFalse(result["partial"] or result["dispatch"])
        first, owner, block, last = result["items"]
        common = dict(workspace="desk", summary="Choose a cover", date_flags=[])
        self.assertEqual(first, dict(common, id="choose", state="ready", kind="request",
                                     priority=1, **LABELS))
        self.assertEqual(last, dict(common, id="other", state="waiting", priority=4))
        self.assertEqual(owner, dict(common, id="edition", state="proposed", kind="record"))
        self.assertEqual(block, dict(common, id="group", state="proposed", kind="block"))

    def test_withheld_or_absent_ranks_preserve_the_original_projection(self):
        before = self.p.read()
        self.grant(demo.rule(self.name, fields=["state", "deadline", "priority"]))
        self.assertEqual(self.p.read(), before)
        self.path.write_text("priority = 2\n" + self.path.read_text())
        self.assertTrue(self.p.read()["partial"])
        self.grant(demo.rule(self.name))
        self.assertEqual(self.p.read(), before)

    def test_v1_does_not_silently_acquire_new_permissions(self):
        for changes in (LABELS, {"fields": ["state", "kind"]}, {"fields": ["state", "priority"]}):
            with self.subTest(changes=changes):
                self.p.grant(self.entry, rules=[dict(demo.rule(self.name), **changes)])
                result = self.p.read()
                self.assertEqual((result["partial"], result["items"]), (True, []))

    def test_v2_only_accepts_public_names_and_specific_fields(self):
        for changes in (dict(initiative="*"), dict(project="../brief"), dict(block=""),
                        dict(project="project:sealed"), dict(block=["a"]), dict(priority=1),
                        dict(kind="task"), dict(fields=["state", "priority", "priority"]),
                        dict(fields=["state", "priority_source"]), dict(fields=["state", "actor"]),
                        dict(fields=["state", "project"]), dict(fields=["state", "requires"])):
            with self.subTest(changes=changes):
                self.grant(dict(demo.rule(self.name), **changes))
                result = self.p.read()
                self.assertEqual((result["partial"], result["items"]), (True, []))

    def test_edited_expired_or_revoked_planning_grant_leaves_v1_sibling_intact(self):
        self.p.add("sealed-sibling", "other")
        rule = dict(demo.rule(self.name), **LABELS)
        grant = self.grant(rule, expires_at=demo.AT)
        gap = self.p.read()
        self.assertTrue(gap["partial"])
        self.assertEqual([row["workspace"] for row in gap["items"]], ["other"])
        self.grant(rule)
        self.assertEqual(len(self.p.read()["items"]), 2)
        grant.write_text(grant.read_text().replace("festival", "different"))
        self.assertEqual(self.p.read(), gap)
        self.grant(rule)
        grant.unlink()
        self.assertEqual(self.p.read(), gap)
