"""Rehearse reusable insertions on the queued, synthetic source pair."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto import dated_edit, dated_insert
from otto.dated_source import read_sources
from otto.templates import read_task_rows


EXAMPLE = Path(__file__).resolve().parents[1] / "examples/dated-work"
SOURCE = "projects/launch/tasks.md"
COMPANION = "projects/launch/commitments.toml"
PREFIX = "studio::project:launch::"
CLOCK = {"at": "2027-01-11T09:00:00Z", "zone": "UTC"}


class InsertionTests(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads((EXAMPLE / "insert.json").read_text(encoding="utf-8"))

    def copy(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return shutil.copytree(EXAMPLE, Path(folder.name) / "studio")

    def readback(self, root=EXAMPLE):
        before = read_sources(root)
        original = deepcopy(self.spec)
        with patch.object(dated_edit, "preview", wraps=dated_edit.preview) as preview:
            result = dated_insert.insert(root, **CLOCK, spec=self.spec)
        self.assertEqual(preview.call_count, 1)
        self.assertEqual(self.spec, original)
        self.assertFalse(result["can_apply"])
        self.assertFalse(result["applied"])
        self.assertFalse(result["dispatch"])
        self.assertEqual(before, read_sources(root))
        edits = preview.call_args.kwargs["change"]["replace"]
        self.assertEqual(set(edits), {SOURCE, COMPANION})
        after = read_sources(root, overrides=edits)
        self.assertEqual(before["revision"], result["before_revision"])
        self.assertEqual(after["revision"], result["after_revision"])
        self.assertNotEqual(before["revision"], after["revision"])
        rows = {r.task_id: r for r in read_task_rows(edits[SOURCE])}
        nodes = {n["id"]: n for n in after["nodes"].values()}
        return result, rows, nodes, edits

    def test_patch_preserves_table_gates_with_separate_member_and_group_exits(self):
        result, rows, nodes, _ = self.readback()
        self.assertEqual(result, dated_insert.insert(EXAMPLE, **CLOCK, spec=self.spec))
        self.assertIn("+++ b/" + SOURCE, result["patch"])
        self.assertIn("+++ b/" + COMPANION, result["patch"])
        self.assertEqual(result["coverage"]["after"]["items"], 9)
        self.assertEqual(rows["C"].progress, "[ ] Held for A")
        self.assertEqual(rows["V"].progress, "[ ] Held for A")
        self.assertEqual(rows["D"].depends_on, "V, C, print-art, print-copy")
        self.assertEqual(rows["E"].depends_on, "C, print-copy")
        self.assertEqual(nodes["D"]["requires"], [PREFIX + key for key in
                         ("B", "C", "V", "print", "print-art", "print-copy")])
        self.assertEqual(nodes["E"]["requires"], [PREFIX + key for key in ("C", "print-copy")])
        for key in ("print-art", "print-copy"):
            self.assertEqual(rows[key].depends_on, "C")
            self.assertEqual(nodes[key]["requires"], [PREFIX + "C"])
            self.assertEqual(nodes[key]["intent"], "proposed")
        self.assertEqual(nodes["D"]["deadline"], "2027-01-11T16:00:00Z")
        self.assertNotIn("target", nodes["print-art"])

    def test_fresh_instance_remaps_links_and_does_not_inherit_dates(self):
        self.spec["tasks"][1].update(needs=["art"], target="2027-01-11T14:50Z",
                                    action="review", intent="proposed")
        _, rows, nodes, _ = self.readback()
        self.assertEqual(rows["print-copy"].depends_on, "C, print-art")
        self.assertEqual(nodes["print-copy"]["action"], "review")
        self.assertEqual(nodes["print-copy"]["target"], "2027-01-11T14:50Z")
        self.spec["block"]["id"] = "next"
        result, rows, nodes, _ = self.readback()
        self.assertNotIn("print-copy", result["patch"])
        self.assertEqual(rows["next-copy"].depends_on, "C, next-art")
        self.assertEqual(nodes["next"]["members"], [PREFIX + "next-art", PREFIX + "next-copy"])
        self.assertEqual(nodes["next-copy"]["requires"], [PREFIX + "C", PREFIX + "next-art"])

    def test_entry_block_is_expanded_to_tasks_in_the_table(self):
        self.spec["after"] = ["B"]
        self.spec["before"] = {"D": "*"}
        _, rows, nodes, _ = self.readback()
        self.assertEqual(rows["print-art"].depends_on, "C, V")
        self.assertEqual(nodes["print-art"]["requires"], [PREFIX + key for key in "BCV"])
        self.assertEqual(nodes["E"]["requires"], [PREFIX + "C"])
        self.assertEqual(nodes["D"]["action"], "review")

    def test_external_gates_remain_held_for_table_only_readers(self):
        self.spec["block"]["not_before"] = "2027-01-11T13:15Z"
        self.spec["before"] = {"E": "*"}
        _, rows, nodes, _ = self.readback()
        for key in ("print-art", "print-copy"):
            self.assertTrue(rows[key].progress.startswith("[ ] Held"))
            self.assertTrue(nodes[key]["source_held"])
            self.assertEqual(nodes[key]["starts"], ["2027-01-11T13:15Z"])
        self.assertIn(PREFIX + "print", nodes["E"]["needs"])
        self.spec["after"] = ["studio::document:brief::A"]
        with self.assertRaisesRegex(ValueError, "external prerequisites"):
            dated_insert.insert(EXAMPLE, **CLOCK, spec=self.spec)

    def test_preserve_other_cells_line_endings_and_comments(self):
        root = self.copy()
        for path in (root / SOURCE, root / COMPANION):
            content = path.read_text().replace('needs = ["B"]', 'needs = ["B"] # original')
            content = content.replace("| V, C | Owner", "|  V, C     | Owner")
            path.write_bytes(content.replace("\n", "\r\n").encode())
        _, _, _, edits = self.readback(root)
        self.assertIn('needs = ["B", "print"] # original', edits[COMPANION])
        self.assertIn("|  V, C, print-art, print-copy     | Owner", edits[SOURCE])
        for content in edits.values():
            self.assertNotIn("\n", content.replace("\r\n", ""))

    def test_cycles_and_impossible_dates_fail_before_a_patch_can_be_issued(self):
        for spec in (dict(self.spec, after=["D"]),
                     dict(self.spec, tasks=[dict(self.spec["tasks"][0], needs=["copy"]),
                                            dict(self.spec["tasks"][1], needs=["art"])]),
                     dict(self.spec, block=dict(self.spec["block"], not_before="2027-01-15"),
                          tasks=[dict(row, deadline="2027-01-12") for row in self.spec["tasks"]])):
            with self.subTest(spec=spec), self.assertRaisesRegex(ValueError, "cycle|start after deadline"):
                dated_insert.insert(EXAMPLE, **CLOCK, spec=spec)

    def test_invalid_recipe_fields_and_ambiguous_gates_are_refused(self):
        bad = [None, {}, dict(self.spec, apply=True), dict(self.spec, companion="../commitments.toml"),
               dict(self.spec, tasks=[]), dict(self.spec, tasks=[self.spec["tasks"][0]] * 2)]
        for field, variants in {
            "before": [{}, {"D": "unknown"}, {"unknown": "*"}, {"B": "*"}, {"E": []}],
            "after": [[], ["C", "C"], ["unknown"], ["other::document:brief::A"], "C"],
        }.items():
            bad.extend(dict(self.spec, **{field: value}) for value in variants)
        for override in ({"id": "B"}, {"id": "../x"}, {"intent": "confirmed"}, {"needs": []}):
            bad.append(dict(self.spec, block=dict(self.spec["block"], **override)))
        for override in ({"intent": "confirmed"}, {"id": "a/b"}, {"scope": "A | B"},
                         {"proof": "Proof\n| injected"}, {"progress": "[x]"}, {"outcome": ""},
                         {"needs": ["C"]}, {"holder": "person:owner"}, {"assignee": "me"}):
            bad.append(dict(self.spec, tasks=[dict(self.spec["tasks"][0], **override),
                                              self.spec["tasks"][1]]))
        for spec in bad:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                dated_insert.insert(EXAMPLE, **CLOCK, spec=spec)

    def test_changed_source_and_previous_evidence_are_preserved(self):
        root = self.copy()
        table = root / SOURCE
        content = table.read_text().replace("both exact versions | [ ]", "both exact versions | [x] [proof](x)")
        table.write_text(content)
        with self.assertRaisesRegex(ValueError, "existing results"):
            dated_insert.insert(root, **CLOCK, spec=self.spec)
        self.assertEqual(table.read_text(), content)
        original = dated_edit.preview

        def changed(*args, **kwargs):
            result = original(*args, **kwargs)
            return dict(result, before_revision="changed during preparation")

        with patch.object(dated_edit, "preview", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "source changed"):
                dated_insert.insert(EXAMPLE, **CLOCK, spec=self.spec)
