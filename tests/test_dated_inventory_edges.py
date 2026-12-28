"""Dated source boundaries exercised on a disposable Lantern walk."""
import json
from unittest.mock import patch

from otto import dated_edit, dated_insert
from otto.config import load_workspace
from otto.dated_calendar import compare_calendar
from otto.records import load_records
from otto.templates import read_task_rows
from otto.packs.delivery.time_snapshot import build_snapshot, read_timed_outcomes
from test_dated_calendar import REVISION, SCOPE, timed
from test_dated_work import CLOCK, DOC, PROJECT, DatedCase


class InventoryEdges(DatedCase):
    def test_request_and_calendar_share_a_document_without_becoming_tasks(self):
        self.brief.write_text(self.brief.read_text() +
                              "\n| Request | Depends on | Progress |\n| --- | --- | --- |\n"
                              "| Opening | Owner | Awaiting choice |\n")
        question = self.rows()["A"]
        self.brief.write_text(self.brief.read_text() + timed(
            dict(Milestone="opening", Outcome="Choose opening", Type="deadline", Due="2027-01-11")))
        view = self.snapshot()
        self.assertEqual(len(view["items"]), 6)
        self.assertEqual(self.rows()["A"]["fingerprint"], question["fingerprint"])
        workspace = load_workspace(self.root)
        records = load_records(workspace)
        milestones = read_timed_outcomes(workspace, records, kinds=SCOPE["kinds"])
        feed = build_snapshot("studio", REVISION, view["day"], milestones,
                              records=[r.ref for r in records.records], **SCOPE)
        report = compare_calendar(view, feed, revision=REVISION, scope=SCOPE)
        self.assertFalse(report["partial"])
        self.assertEqual(report["coverage"]["document:brief"], "matched")
        self.assertEqual(report["matches"][0]["milestones"][0]["id"],
                         "document:brief milestones:opening")

    def test_unknown_task_header_and_detached_rows_without_outer_pipes_fail(self):
        table = self.tasks.read_text()
        orphan = "X Extra check | N | V | Poster | Link a proof | [ ]"
        self.assertEqual(read_task_rows(table + orphan)[-1].task_id, "X")
        for body in (table + "\n" + orphan, orphan + "\n\n" + table,
                     table + "Some notes\n" + orphan + " |"):
            self.tasks.write_text(body)
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "orphan table row"):
                self.snapshot()
        self.tasks.write_text(table.replace("Task / outcome", "Unrelated data"))
        with self.assertRaisesRegex(ValueError, "task header"):
            self.snapshot()

    def test_failed_or_uncertain_linked_proof_cannot_release_another_task(self):
        self.confirm()
        self.substitute(self.project, 'needs = ["studio::document:brief::A"]', "")
        table = self.tasks.read_text()
        draft = next(line for line in table.splitlines() if line.startswith("| C "))

        def proof(label, path="proof.md"):
            self.tasks.write_text(table.replace(draft, draft.replace("[ ]", f"[x] [{label}]({path})")))
            return self.rows()

        for label in ("FAILED", "REVOKED", "not approved", "pending review"):
            with self.subTest(label=label):
                rows = proof(label)
                self.assertFalse(rows["C"]["completed"])
                self.assertFalse(rows["E"]["eligible"])
                self.assertEqual(rows["E"]["blocking"], [PROJECT + "C"])
        rows = proof("proof", "proof/failed-case.md")
        self.assertTrue(rows["C"]["completed"])
        self.assertTrue(rows["E"]["eligible"])

    def test_member_gates_cannot_live_in_another_companion(self):
        self.assertEqual(self.rows()["C"]["requires"], [DOC + "A"])
        self.project.write_text(self.project.read_text() + '''
[[item]]
id = "entry"
kind = "block"
summary = "Wait for opening"
members = ["studio::document:brief::A"]
not_before = "2027-01-11T09:30:00Z"
''')
        with self.assertRaisesRegex(ValueError, "same companion"):
            self.snapshot()

    def test_insert_after_nested_blocks_preserves_task_gates_and_non_table_holds(self):
        spec = json.loads((self.root / "insert.json").read_text())
        spec.update(after=["outer"], before={"D": "*"})
        self.substitute(self.tasks, "[ ] Held for A", "[ ]")
        project = self.project.read_text().replace('members = ["V", "C"]', 'members = ["V"]')
        project += '''
[[item]]
id = "outer"
kind = "block"
summary = "Complete inner block"
members = ["B"]
'''
        for condition, expected, held in (
            ('needs = ["C"]', "C, V", False),
            ('needs = ["studio::document:brief::A"]', "V", True),
            ('needs = ["other::document:brief::A"]', "V", True),
            ('hold = "Await rights"', "V", True),
            ('not_before = "2027-01-11T12:00:00Z"', "V", True),
        ):
            with self.subTest(condition=condition):
                self.project.write_text(project.replace('needs = ["studio::document:brief::A"]',
                                                        condition))
                with patch.object(dated_edit, "preview", wraps=dated_edit.preview) as preview:
                    result = dated_insert.insert(self.root, **CLOCK, spec=spec)
                self.assertFalse(result["can_apply"] or result["applied"] or result["dispatch"])
                edits = preview.call_args.kwargs["change"]["replace"]
                rows = {r.task_id: r for r in read_task_rows(edits["projects/launch/tasks.md"])}
                for key in ("print-art", "print-copy"):
                    self.assertEqual(rows[key].depends_on, expected)
                    self.assertEqual(rows[key].progress.startswith("[ ] Held"), held)
