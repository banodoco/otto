"""TP-5: the shared reader and task-contract diagnostics."""
from collections import Counter
from pathlib import Path
import unittest

from otto.ids import LocatedError, SourceLocation
from otto.templates import TaskRow, _cells, read_task_rows, _task_contract_errors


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


class FalseEmptyTableTests(unittest.TestCase):
    """The blank line under a separator must refuse, never read as an empty table."""

    def test_blank_line_under_the_separator_refuses_instead_of_reading_empty(self):
        # Red control: before the fix this exact text read as () -- _tables ends
        # the row run at the blank line, so FIRST and SECOND were both lost.
        text = HEADER + RULE + "\n" + FIRST + SECOND
        with self.assertRaises(LocatedError) as caught:
            read_task_rows(text)
        self.assertEqual(caught.exception.source, SourceLocation("tasks.md", 4))
        self.assertEqual(
            str(caught.exception),
            "tasks.md:4: orphan table row in tasks.md: the header at line 1 is "
            "separated from its rows by a blank line, which would silently read "
            "as an empty table; remove the blank line")

    def test_a_second_table_header_under_the_blank_line_is_not_refused(self):
        text = HEADER + RULE + "\n| Task | State |\n| --- | --- |\n| **A-1** standing | Open |\n"
        self.assertEqual(read_task_rows(text),
                         (TaskRow("A-1", "standing", "", "", "", "", "", 6, True),))

    def test_a_genuinely_empty_table_or_prose_after_the_blank_line_is_not_refused(self):
        self.assertEqual(read_task_rows(HEADER + RULE), ())
        self.assertEqual(read_task_rows(HEADER + RULE + "\nNot a table.\n"), ())

    def test_unescaped_literal_pipes_are_surfaced_as_malformed(self):
        row = ("| BC-4a **Gate facts.** Return exactly `pending | cleared | unknown` "
               "with authoritative evidence. | X | BC-3 | Scope | Proof | [ ] |\n")
        self.assertEqual(len(_cells(row)), 8)
        text = HEADER + RULE + row
        self.assertEqual([(r.task_id, r.well_formed) for r in read_task_rows(text)],
                         [("BC-4a", False)])
        self.assertEqual(diagnostics(text), [
            "tasks.md:3: task contract: task row must have the same number of cells as its header"])

    def test_a_pipe_free_cell_keeps_the_row_well_formed(self):
        row = ("| BC-4a **Gate facts.** Return exactly `pending, cleared, unknown` "
               "with authoritative evidence. | X | BC-3 | Scope | Proof | [ ] |\n")
        self.assertEqual(len(_cells(row)), 6)
        rows = read_task_rows(HEADER + RULE + row)
        self.assertEqual([(r.task_id, r.well_formed) for r in rows], [("BC-4a", True)])
        self.assertIn("`pending, cleared, unknown`", rows[0].outcome)

    def test_the_comms_lines_task_table_reads_every_row_well_formed(self):
        path = (Path(__file__).resolve().parents[1]
                / "dev/projects/comms-lines-and-cli/tasks.md")
        text = path.read_text(encoding="utf-8")
        rows = read_task_rows(text)
        self.assertEqual([row.task_id for row in rows], [
            "BC-0", "BC-2", "BC-2.1", "BC-3", "BC-4a", "BC-5", "CL-1", "CL-2",
            "CL-3", "CL-4a", "CL-3a", "CL-5", "CL-4b", "R"])
        self.assertTrue(all(row.well_formed for row in rows))
        gate = next(row for row in rows if row.task_id == "BC-4a")
        self.assertIn("`pending, cleared, unknown`", gate.outcome)
        # The tasks table's Depends on column names rows in this file only, so
        # the pack stays green under the strict task-contract check.
        ids = {row.task_id for row in rows}
        for row in rows:
            for dependency in row.depends_on.replace("—", "").split(","):
                if dependency.strip():
                    self.assertIn(dependency.strip(), ids)
        self.assertEqual(diagnostics(text), [])
