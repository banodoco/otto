"""DS-3: located table selection shared by reads and row effects."""
import tempfile
import unittest
from pathlib import Path

from otto import effects
from otto.ids import LocatedError, RecordRef, SourceLocation
from otto.core.records import Record
from otto.tables import RowAddress, resolve_document, select_table

OWNER_PATH = "plans/107-example/plan.md"
SIBLING_PATH = "plans/107-example/tasks.md"
OWNER = Record(RecordRef("project", "107"), SourceLocation(OWNER_PATH, 2))
HEADER = ("Task", "Holder", "State")
POSTS_HEADER = ("Deliverable", "Channel", "Status")

EMPTY_INLINE = (
    "# Plan 107\n"
    "\n"
    "## Tasks\n"
    "\n"
    "| Task | Holder | State |\n"
    "| --- | --- | --- |\n"
)


def select(text, **kwargs):
    kwargs.setdefault("owner", OWNER)
    kwargs.setdefault("table", "tasks")
    kwargs.setdefault("header", HEADER)
    return select_table(text, **kwargs)


class LocatedTableTests(unittest.TestCase):
    def test_empty_inline_table_retains_canonical_provenance(self):
        located = select(EMPTY_INLINE, heading="Tasks", key_column="Task")
        self.assertEqual(located.document, OWNER_PATH)
        self.assertEqual(located.scope_heading, "Tasks")
        self.assertEqual(located.scope_location, SourceLocation(OWNER_PATH, 3))
        self.assertEqual(located.matched_headers, (SourceLocation(OWNER_PATH, 5),))
        self.assertEqual(located.omitted_headers, ())
        self.assertEqual(located.rows, ())
        self.assertEqual(located.count, 0)
        self.assertEqual(located.owner, OWNER.ref)
        self.assertEqual(located.table, "tasks")

    def test_empty_sibling_table_resolves_owner_relative_path(self):
        located = select(EMPTY_INLINE, document="tasks.md", heading="Tasks",
                         key_column="Task")
        self.assertEqual(located.document, SIBLING_PATH)
        self.assertEqual(located.scope_location, SourceLocation(SIBLING_PATH, 3))
        self.assertEqual(located.matched_headers, (SourceLocation(SIBLING_PATH, 5),))
        self.assertEqual(located.rows, ())
        self.assertEqual(located.count, 0)

    def test_orphan_after_note_refused_at_exact_line_with_scope(self):
        text = EMPTY_INLINE + "\nA note between.\n| stray | x | y |\n"
        with self.assertRaises(LocatedError) as caught:
            select(text, heading="Tasks", key_column="Task")
        self.assertEqual(
            str(caught.exception),
            "plans/107-example/plan.md:9: orphan table row in "
            "plans/107-example/plan.md (scope heading 'Tasks' at "
            "plans/107-example/plan.md:3, table 'tasks'); matched header at "
            "plans/107-example/plan.md:5")

    def test_orphan_in_empty_sibling_names_full_sibling_path(self):
        text = EMPTY_INLINE + "\nA note between.\n| stray | x | y |\n"
        with self.assertRaises(LocatedError) as caught:
            select(text, document="tasks.md", heading="Tasks", key_column="Task")
        self.assertEqual(caught.exception.source, SourceLocation(SIBLING_PATH, 9))
        self.assertIn("plans/107-example/tasks.md:5", str(caught.exception))

    def test_duplicate_headers_refused_with_both_locations_unless_all(self):
        text = ("## Tasks\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-1 | POM | open |\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-2 | POM | open |\n")
        with self.assertRaises(LocatedError) as caught:
            select(text, heading="Tasks", key_column="Task")
        self.assertEqual(
            str(caught.exception),
            "plans/107-example/plan.md:7: ambiguous 'tasks' tables in "
            "plans/107-example/plan.md (scope heading 'Tasks' at "
            "plans/107-example/plan.md:1): exact header at "
            "plans/107-example/plan.md:3, plans/107-example/plan.md:7")
        located = select(text, heading="Tasks", key_column="Task", match="all")
        self.assertEqual([row.key for row in located.rows], ["A-1", "A-2"])
        self.assertEqual(located.matched_headers,
                         (SourceLocation(OWNER_PATH, 3), SourceLocation(OWNER_PATH, 7)))

    def test_identical_headers_resolve_to_the_one_table_holding_the_key(self):
        text = ("## Tasks\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-1 | POM | open |\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-2 | KIM | open |\n")
        located = select(text, heading="Tasks", key_column="Task", key_value="A-2")
        self.assertEqual([row.key for row in located.rows], ["A-2"])
        self.assertEqual(located.matched_headers, (SourceLocation(OWNER_PATH, 7),))
        self.assertEqual(located.omitted_headers, ())
        with self.assertRaises(LocatedError) as caught:
            select(text, heading="Tasks", key_column="Task", key_value="A-9")
        self.assertIn("no row with key 'A-9'", str(caught.exception))

    def test_identical_headers_with_a_duplicated_key_still_refuse(self):
        text = ("## Tasks\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-1 | POM | open |\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-1 | KIM | open |\n")
        with self.assertRaises(LocatedError) as caught:
            select(text, heading="Tasks", key_column="Task", key_value="A-1")
        self.assertIn("ambiguous key 'A-1'", str(caught.exception))
        self.assertIn("plans/107-example/plan.md:3", str(caught.exception))
        self.assertIn("plans/107-example/plan.md:7", str(caught.exception))

    def test_duplicate_keys_across_tables_name_both_rows_and_headers(self):
        text = ("## Tasks\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-1 | POM | open |\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-1 | KIM | open |\n")
        with self.assertRaises(LocatedError) as caught:
            select(text, heading="Tasks", key_column="Task", match="all")
        self.assertEqual(
            str(caught.exception),
            "plans/107-example/plan.md:9: duplicate key 'A-1' for table "
            "'tasks': first at plans/107-example/plan.md:5 (header "
            "plans/107-example/plan.md:3), again at "
            "plans/107-example/plan.md:9 (header plans/107-example/plan.md:7)")

    def test_exclusive_wrong_header_refused_and_omit_reports_it(self):
        text = ("## Posts\n"
                "\n"
                "| Deliverable | Channel |\n"
                "| --- | --- |\n"
                "| work | scratch-x |\n"
                "\n"
                "| Unexpected | Wrong |\n"
                "| --- | --- |\n"
                "| a | b |\n")
        with self.assertRaises(LocatedError) as caught:
            select_table(text, owner=OWNER, table="posts",
                         header=("Deliverable", "Channel"), heading="Posts")
        self.assertEqual(
            str(caught.exception),
            "plans/107-example/plan.md:7: unexpected table header "
            "('Unexpected', 'Wrong') in plans/107-example/plan.md (scope "
            "heading 'Posts' at plans/107-example/plan.md:1, table 'posts'); "
            "expected header ('Deliverable', 'Channel'); declared header "
            "matched at plans/107-example/plan.md:3")
        only_wrong = ("## Posts\n\n"
                      "| Channel | Planned | Status |\n"
                      "| --- | --- | --- |\n"
                      "| x | 2026-01-01 | draft |\n")
        with self.assertRaises(LocatedError) as caught:
            select_table(only_wrong, owner=OWNER, table="posts",
                         header=("Deliverable", "Channel", "Planned", "Status"),
                         heading="Posts")
        self.assertIn("'Deliverable'", str(caught.exception))
        self.assertIn("no table with the declared header is present",
                      str(caught.exception))
        located = select_table(text, owner=OWNER, table="posts",
                               header=("Deliverable", "Channel"), heading="Posts",
                               layout="omit")
        self.assertEqual(located.omitted_headers, (SourceLocation(OWNER_PATH, 7),))
        self.assertEqual(located.count, 1)

    def test_intentional_omission_context_survives_empty_selection(self):
        text = ("## Tasks\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "\n"
                "| Unit | Owner | State |\n"
                "| --- | --- | --- |\n"
                "| U-1 | POM | open |\n")
        located = select(text, heading="Tasks", key_column="Task", layout="omit")
        self.assertEqual(located.rows, ())
        self.assertEqual(located.count, 0)
        self.assertEqual(located.matched_headers, (SourceLocation(OWNER_PATH, 3),))
        self.assertEqual(located.omitted_headers, (SourceLocation(OWNER_PATH, 6),))

    def test_context_resets_at_heading_unattributed_row_refused(self):
        text = ("## Tasks\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "\n"
                "| Unit | Owner | State |\n"
                "| --- | --- | --- |\n"
                "| U-1 | POM | open |\n"
                "\n"
                "### Detail\n"
                "\n"
                "| stray | x | y |\n")
        with self.assertRaises(LocatedError) as caught:
            select(text, heading="Tasks", key_column="Task", layout="omit")
        self.assertEqual(caught.exception.source, SourceLocation(OWNER_PATH, 12))
        self.assertIn("orphan table row", str(caught.exception))
        self.assertIn("plans/107-example/plan.md:3", str(caught.exception))

    def test_prose_with_pipes_in_detail_section_is_not_an_orphan_table_row(self):
        text = ("## Tasks\n"
                "\n"
                "| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-1 | POM | open |\n"
                "\n"
                "## Detail\n"
                "\n"
                "- Schema: `{variant_of: str | dict, primary: \"preserve\" | \"promote\"}`\n"
                "- CLI: `generate image|video|audio` with `--at SECONDS|end`\n")
        located = select(text, key_column="Task")
        self.assertEqual([row.key for row in located.rows], ["A-1"])

    def test_unkeyed_counts_preserved_and_empty_count_retains_provenance(self):
        text = ("| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| A-1 | POM | open |\n"
                "| A-2 | KIM | open |\n"
                "| A-3 | POM | done |\n")
        located = select(text)
        self.assertEqual(located.count, 3)
        self.assertEqual([row.key for row in located.rows], [None, None, None])
        self.assertEqual([row.address for row in located.rows], [None, None, None])
        empty = select("| Task | Holder | State |\n| --- | --- | --- |\n")
        self.assertEqual(empty.count, 0)
        self.assertEqual(empty.matched_headers, (SourceLocation(OWNER_PATH, 1),))
        self.assertEqual(empty.document, OWNER_PATH)

    def test_leading_token_keys_holder_and_row_addresses(self):
        text = ("| Task | Holder | State |\n"
                "| --- | --- | --- |\n"
                "| **A-1** Write | POM | open |\n"
                "| " + chr(96) + "A-2" + chr(96) + " Check | KIM | open |\n")
        located = select(text, key_column="Task", leading_token=True,
                         holder_column="Holder")
        self.assertEqual([row.key for row in located.rows], ["A-1", "A-2"])
        self.assertEqual([row.holder for row in located.rows], ["POM", "KIM"])
        row = located.row("A-2")
        self.assertEqual(row.cells["State"], "open")
        self.assertEqual(row.source, SourceLocation(OWNER_PATH, 4))
        self.assertEqual(row.header, SourceLocation(OWNER_PATH, 1))
        self.assertEqual(row.address, RowAddress(OWNER.ref, "tasks", "A-2"))
        self.assertTrue(row.well_formed)

    def test_blank_malformed_key_and_width_rows_name_containing_header(self):
        cases = (
            ("| Task | Holder | State |\n| --- | --- | --- |\n"
             "|  | POM | open |\n", {}, "blank row key"),
            ("| Task | Holder | State |\n| --- | --- | --- |\n"
             "| ? | POM | open |\n", {"leading_token": True}, "malformed row key '?'"),
            ("| Task | Holder | State |\n| --- | --- | --- |\n"
             "| A-1 | POM |\n", {}, "malformed row width"),
        )
        for text, extra, fragment in cases:
            with self.subTest(fragment=fragment):
                with self.assertRaises(LocatedError) as caught:
                    select(text, key_column="Task", **extra)
                self.assertEqual(caught.exception.source,
                                 SourceLocation(OWNER_PATH, 3))
                self.assertIn(fragment, str(caught.exception))
                self.assertIn("containing header at plans/107-example/plan.md:1",
                              str(caught.exception))

    def test_no_match_error_names_heading_or_owner(self):
        with self.assertRaises(LocatedError) as caught:
            select("# Plan 107\n\ntext\n")
        self.assertEqual(
            str(caught.exception),
            "plans/107-example/plan.md:2: no 'tasks' table with header "
            "('Task', 'Holder', 'State') in plans/107-example/plan.md (scope "
            "whole document plans/107-example/plan.md); owner at "
            "plans/107-example/plan.md:2")
        text = ("# Plan 107\n"
                "\n"
                "## Tasks\n"
                "\n"
                "| Unit | Owner |\n"
                "| --- | --- |\n"
                "| U-1 | POM |\n")
        with self.assertRaises(LocatedError) as caught:
            select(text, heading="Tasks", layout="omit")
        self.assertEqual(caught.exception.source, SourceLocation(OWNER_PATH, 3))
        self.assertIn("heading 'Tasks' at plans/107-example/plan.md:3",
                      str(caught.exception))
        self.assertIn("owner at plans/107-example/plan.md:2", str(caught.exception))

    def test_duplicate_scope_heading_refused_with_both_locations(self):
        text = EMPTY_INLINE + "\n## Tasks\n"
        with self.assertRaises(LocatedError) as caught:
            select(text, heading="Tasks")
        self.assertEqual(caught.exception.source, SourceLocation(OWNER_PATH, 8))
        self.assertIn("plans/107-example/plan.md:3, plans/107-example/plan.md:8",
                      str(caught.exception))

    def test_required_singleton_blank_cell_surfaced_as_authored(self):
        text = ("## Posts\n"
                "\n"
                "| Deliverable | Channel | Status |\n"
                "| --- | --- | --- |\n"
                "| work | — | draft |\n")
        located = select_table(text, owner=OWNER, table="posts",
                               header=POSTS_HEADER, heading="Posts",
                               key_column="Deliverable")
        row = located.row("work")
        # The selector surfaces the authored blank singleton value exactly;
        # refusing it as a required reference belongs to the declared check.
        self.assertEqual(row.cells["Channel"], "—")
        self.assertEqual(row.source, SourceLocation(OWNER_PATH, 5))

    def test_resolve_document(self):
        self.assertEqual(resolve_document(OWNER_PATH, "."), OWNER_PATH)
        self.assertEqual(resolve_document(OWNER_PATH, "tasks.md"), SIBLING_PATH)
        self.assertEqual(resolve_document(OWNER_PATH, "sub/tasks.md"),
                         "plans/107-example/sub/tasks.md")
        self.assertEqual(resolve_document(OWNER_PATH, "../shared.md"),
                         "plans/shared.md")
        for document in ("../escape.md", "/absolute.md"):
            with self.subTest(document=document):
                with self.assertRaises(ValueError):
                    resolve_document("plan.md", document)


class SharedSelectorEffectTests(unittest.TestCase):
    TEXT = ("# Plan 107\n"
            "\n"
            "## Posts\n"
            "\n"
            "| Deliverable | Channel | Status |\n"
            "| --- | --- | --- |\n"
            "| work | scratch-x | approved |\n"
            "\n"
            "## Archive\n"
            "\n"
            "| Deliverable | Channel | Status |\n"
            "| --- | --- | --- |\n"
            "| old | scratch-x | approved |\n")

    def test_wrong_section_read_and_write_refuse_with_scope_and_key(self):
        located = select_table(self.TEXT, owner=OWNER, table="posts",
                               header=POSTS_HEADER, heading="Posts",
                               key_column="Deliverable")
        self.assertEqual(located.row("work").source, SourceLocation(OWNER_PATH, 7))
        with self.assertRaises(LocatedError) as caught:
            located.row("old")
        self.assertEqual(
            str(caught.exception),
            "plans/107-example/plan.md:3: no row with key 'old' in "
            "plans/107-example/plan.md (scope heading 'Posts' at "
            "plans/107-example/plan.md:3, table 'posts'); matched header at "
            "plans/107-example/plan.md:5")

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        target = root / OWNER_PATH
        target.parent.mkdir(parents=True)
        target.write_text(self.TEXT, encoding="utf-8")
        effect = effects.update_table_row(
            root, OWNER_PATH, POSTS_HEADER, "old", {"Status": "posted"},
            key_column="Deliverable", section="Posts")
        with self.assertRaises(LocatedError) as caught:
            effect.apply()
        self.assertIn("no row with key 'old'", str(caught.exception))
        self.assertEqual(target.read_text(encoding="utf-8"), self.TEXT)

    def test_successful_write_changes_only_selected_row_bytes(self):
        located = select_table(self.TEXT, owner=OWNER, table="posts",
                               header=POSTS_HEADER, heading="Posts",
                               key_column="Deliverable")
        self.assertEqual(located.row("work").source.line, 7)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        target = root / OWNER_PATH
        target.parent.mkdir(parents=True)
        target.write_text(self.TEXT, encoding="utf-8")
        effect = effects.update_table_row(
            root, OWNER_PATH, POSTS_HEADER, "work", {"Status": "posted"},
            key_column="Deliverable", section="Posts")
        self.assertEqual(effect.apply(), OWNER_PATH)
        expected = self.TEXT.replace("| work | scratch-x | approved |",
                                     "| work | scratch-x | posted |")
        self.assertEqual(target.read_text(encoding="utf-8"), expected)
        archive = self.TEXT[self.TEXT.index("## Archive"):]
        self.assertEqual(expected[expected.index("## Archive"):], archive)


if __name__ == "__main__":
    unittest.main()
