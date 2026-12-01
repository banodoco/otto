"""TP-5: the shared reader and task-contract diagnostics."""
from collections import Counter
import unittest

from otto.templates import TaskRow, read_task_rows, _task_contract_errors


HEADER = "| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
RULE = "| --- | --- | --- | --- | --- | --- |\n"
FIRST = "| **A-1** Write | Team | — | Draft | Inspect draft | [ ] |\n"
SECOND = "| A-2 Publish | Team | A-1 | Note | Read note | [x] [proof](inputs.md) |\n"


def diagnostics(text):
    rows = read_task_rows(text)
    ids = Counter(row.task_id for row in rows if row.well_formed and row.task_id is not None)
    return [str(error) for error in _task_contract_errors(rows, "tasks.md", ids)]


class TaskRowTests(unittest.TestCase):
    def test_one_reader_preserves_fields_and_locations(self):
        text = "# Tasks\n\n" + HEADER + RULE + FIRST + SECOND
        self.assertEqual(read_task_rows(text), (
            TaskRow("A-1", "Write", "—", "[ ]", "Inspect draft", "Team", "Draft", 5, True),
            TaskRow("A-2", "Publish", "A-1", "[x] [proof](inputs.md)",
                    "Read note", "Team", "Note", 6, True),
        ))
        self.assertEqual(diagnostics(text), [])

    def test_exact_custom_header_and_existing_id_syntax(self):
        header = "| Task | State |\n| --- | --- |\n"
        rows = ("| **A-1 standing** | Open |\n"
                "| " + chr(96) + "R.2" + chr(96) + " check | Open |\n"
                "| **A-1**suffix | Open |\n")
        result = read_task_rows(header + rows, ("Task", "State"))
        self.assertEqual([(r.task_id, r.outcome) for r in result],
                         [("A-1", "standing"), ("R.2", "check"), (None, "**A-1**suffix")])
        self.assertEqual(read_task_rows(header + rows, ("Other", "State")), ())

    def test_dev_numeric_ids_and_alternate_route_headers(self):
        text = HEADER + RULE + FIRST.replace("A-1", "38-01")
        result = read_task_rows(text)
        self.assertEqual(result[0].task_id, "38-01")
        self.assertEqual(diagnostics(text), [])
        text = "| Unit | Route | Progress |\n| --- | --- | --- |\n| 66-U4 | S | Release 18 |\n"
        row = read_task_rows(text)[0]
        self.assertEqual((row.task_id, row.route, row.progress), ("66-U4", "S", "Release 18"))

    def test_duplicate_ids_across_live_tables(self):
        text = HEADER + RULE + FIRST + "\n" + HEADER + RULE + FIRST
        self.assertEqual(diagnostics(text), ["tasks.md:7: task contract: duplicate task ID 'A-1'"])

    def test_dependency_must_name_a_real_task_including_forward_refs(self):
        self.assertEqual(diagnostics(HEADER + RULE + SECOND + FIRST), [])
        text = HEADER + RULE + FIRST + SECOND.replace("A-1 | Note", "A-1, A-3 | Note")
        self.assertEqual(diagnostics(text),
                         ["tasks.md:4: task contract: Depends on names no existing task: 'A-3'"])
        text = HEADER + RULE + FIRST.replace("—", "A-1")
        self.assertEqual(diagnostics(text),
                         ["tasks.md:3: task contract: task 'A-1' cannot depend on itself"])

    def test_progress_requires_exact_leading_box(self):
        for value in ("done", "later [ ]", "[X]", "[ ]suffix", ""):
            with self.subTest(value=value):
                text = HEADER + RULE + FIRST.replace("[ ]", value)
                self.assertEqual(diagnostics(text),
                                 ["tasks.md:3: task contract: Progress must start with [ ] or [x]"])

    def test_completed_progress_requires_a_link_not_an_image_or_plain_url(self):
        for value in ("[x]", "[x] done", "[x] https://example.com", "[x] ![image](proof.png)",
                      "[x] [proof]( )", r"[x] \[proof](inputs.md)",
                      "[x] " + chr(96) + "[proof](inputs.md)" + chr(96)):
            with self.subTest(value=value):
                text = HEADER + RULE + SECOND.replace("A-1 | Note", "— | Note").replace(
                    "[x] [proof](inputs.md)", value)
                self.assertEqual(diagnostics(text),
                                 ["tasks.md:3: task contract: completed Progress must link to evidence"])
        self.assertEqual(diagnostics(HEADER + RULE + FIRST + SECOND), [])

    def test_fenced_examples_and_blank_scaffold_do_not_supply_dependencies(self):
        scaffold = "| | | | | | |\n"
        fence = chr(96) * 3
        text = HEADER + RULE + scaffold + "\n" + fence + "\n" + HEADER + RULE + FIRST + fence + "\n"
        self.assertEqual(read_task_rows(text), ())
        self.assertEqual(diagnostics(text), [])
        text += "\n" + HEADER + RULE + SECOND
        self.assertEqual(len(read_task_rows(text)), 1)
        self.assertIn("Depends on names no existing task: 'A-1'", diagnostics(text)[0])

    def test_nonempty_malformed_rows_and_missing_ids_are_not_silently_discarded(self):
        text = HEADER + RULE + "| A-1 | Team |\n" + FIRST.replace("**A-1** Write", "?")
        self.assertEqual(diagnostics(text), [
            "tasks.md:3: task contract: task row must have the same number of cells as its header",
            "tasks.md:4: task contract: task row must start with a valid task ID",
        ])
