"""Canonical project packs feed the same Card reader as other work sources."""
from pathlib import Path
import unittest

from otto.config import load_workspace
from otto.dispatch_project import project_cards
from otto.dispatch_types import Card
from otto.records import load_records
from otto.templates import common_shape


HEADER = """| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
|---|---|---|---|---|---|
"""
FIRST = "| **A-1** First | X | — | data | count | [ ] |\n"
SECOND = "| B-1 Second | S | `A-1` | docs | inspect | [x] [proof](report.md) |\n"


def bind(task, row, order, **kw):
    return Card(task, f"tasks.md:{row.line}", "row", "source", None, None,
                fields={"order": order, "route": row.route}, **kw)


class ProjectCardsTests(unittest.TestCase):
    def test_existing_project_pack(self):
        ws = load_workspace(Path(__file__).resolve().parents[1] / "dev")
        project = next(r for r in load_records(ws).records
                       if str(r.ref) == "project:programmatic-dispatch")
        path = (ws.root / project.source.path).with_name("tasks.md")
        cards = project_cards(str(project.ref), path.read_text(encoding="utf-8"),
                              task_header=common_shape(ws).task_header, bind=bind)
        by_task = {c.task: c for c in cards}
        self.assertEqual(by_task["task:programmatic-dispatch/PD-3"].dependencies,
                         ("task:programmatic-dispatch/PD-1", "task:programmatic-dispatch/PD-2"))

    def test_real_rows_preserve_order_progress_and_authoritative_dependencies(self):
        text = HEADER + FIRST + SECOND
        cards = project_cards("project:alpha", text, bind=lambda *a: bind(
            *a, dependencies=("task:other/X",)))
        first, second = cards
        self.assertEqual(first.task, "task:alpha/A-1")
        self.assertEqual(first.fields, {"order": 0, "route": "X"})
        self.assertFalse(first.progress_closed)
        self.assertEqual(second.dependencies, ("task:other/X", first.task))
        self.assertTrue(second.progress_closed)
        self.assertIsNone(second.terminal_evidence)
        self.assertTrue(second.readiness_errors)
        self.assertNotEqual(first.task, project_cards("project:beta", text, bind=bind)[0].task)

        # A separate trusted gate cannot erase an unresolved local reference.
        with self.assertRaisesRegex(ValueError, "no existing task"):
            project_cards("project:alpha", HEADER + SECOND,
                          bind=lambda *a: bind(*a, dependencies=("task:other/X",)))

    def test_explicit_header_and_non_local_condition(self):
        header = HEADER.replace("Task / outcome", "Unit")
        text = header + FIRST.replace("—", "after customer approval")
        with self.assertRaises(ValueError):
            project_cards("project:alpha", text, bind=bind)
        columns = tuple(c.strip() for c in header.splitlines()[0].strip("|").split("|"))
        row, = project_cards("project:alpha", header + FIRST, task_header=columns, bind=bind)
        self.assertEqual(row.task, "task:alpha/A-1")
        # A supplied binding for some other gate must never satisfy prose implicitly.
        with self.assertRaisesRegex(ValueError, "no existing task"):
            project_cards("project:alpha", text, task_header=columns,
                          bind=lambda *a: bind(*a, dependencies=("task:other/X",)))

    def test_reject_malformed_duplicate_missing_and_wrong_bindings(self):
        for text in (HEADER, HEADER + FIRST + FIRST, HEADER + FIRST.replace("data |", ""),
                     HEADER + FIRST.replace("**A-1**", "?"), HEADER + SECOND,
                     HEADER + FIRST.replace("—", "A-1"), HEADER + FIRST.replace("[ ]", "[x]")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                project_cards("project:alpha", text, bind=bind)
        for project in ("alpha", "lane:alpha", "project:"):
            with self.assertRaises(ValueError):
                project_cards(project, HEADER + FIRST, bind=bind)
        for bad in (lambda *a: None, lambda t, r, i: bind("task:other/A-1", r, i)):
            with self.assertRaises(ValueError):
                project_cards("project:alpha", HEADER + FIRST, bind=bad)

    def test_disconnected_or_duplicate_tables_never_drop_tasks(self):
        for text in (HEADER + FIRST + "\n" + SECOND, HEADER + FIRST + "\n" + HEADER + SECOND):
            with self.assertRaises(ValueError):
                project_cards("project:alpha", text, bind=lambda *_: self.fail("partial table"))

    def test_explicit_mixed_dependencies_keep_local_checks_and_external_edges(self):
        text = HEADER + FIRST + SECOND.replace("`A-1`", "A-1, Plan 102 R")
        cards = project_cards("project:alpha", text, bind=bind, resolve_dependencies=lambda c, r:
                              ("task:102/R",) if r.depends_on == "A-1, Plan 102 R" else None)
        self.assertEqual(cards[1].dependencies, ("task:102/R", "task:alpha/A-1"))
        with self.assertRaisesRegex(ValueError, "no existing task"):
            project_cards("project:alpha", text.replace("A-1, Plan", "X-9, Plan"), bind=bind,
                          resolve_dependencies=lambda *_: ("task:102/R",))
        for bad in (True, ("task:alpha/A-1",), ({"task": "task:other/X"},)):
            with self.assertRaises(ValueError):
                project_cards("project:alpha", text, bind=bind, resolve_dependencies=lambda *_: bad)

    def test_manual_gate_needs_current_proof_and_unknown_prose_is_local_to_card(self):
        from test_dispatch_events import CASES, World, fixture_card
        values = CASES["D05"]["input"]
        condition = values["condition"]
        task = condition["task"]
        clause = "checked by hand (orchestrator, source pins)"
        text = HEADER + FIRST + FIRST.replace("**A-1**", "stamped").replace("—", clause)

        def observe(resolve, stamps=()):
            cards = project_cards("project:alpha", text, bind=lambda t, r, i: fixture_card(t),
                                  resolve_dependencies=resolve)
            return World(cards=cards, condition=values["authority_observation"],
                         condition_evidence=values["evidence_observations"], stamps=stamps,
                         now=values["now"]).read()

        def resolve(card, row):
            return (condition,) if row.depends_on == clause else None

        unknown = observe(lambda *_: None)
        self.assertEqual(unknown.tasks[task].readiness, "CHECK")
        self.assertEqual(unknown.tasks["task:alpha/A-1"].readiness, "READY")
        self.assertEqual(observe(resolve).tasks[task].readiness, "CHECK")
        self.assertEqual(observe(resolve, [values["stamp"]]).tasks[task].readiness, "READY")
