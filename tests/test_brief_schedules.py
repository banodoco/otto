"""Focused proof for C9-1: the brief-derived wake slot table (``otto.runtime.schedules``)."""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from otto.hosts.schedule import plan_schedule
from otto.runtime.schedules import (
    OPT_OUT,
    RUNNING,
    SCHEMA_VERSION,
    derive_from_paths,
    derive_slots,
    empty_table,
    read_briefs,
)

GOOD = """state = "running"
role = "orchestrator"
run = "otto-organisations-2026-12"
binding_id = "lane:loop/orchestrator"
generation = 1
session = "i-0a04cbb936d0732fe"
timezone = "Europe/London"
due_minutes = [30, 0]
scope = "lane:live-improvement-loop"
resource_policy = "offline-only"
"""


def brief(block: str | None, *, extra: str = "") -> str:
    """A lane brief whose only schedule declaration is ``block`` (if any)."""
    parts = ["# Lane brief — Example", "", "**Lane:** example", ""]
    if extra:
        parts += [extra, ""]
    if block is not None:
        parts += ["```otto-schedule", block.rstrip("\n"), "```", ""]
    return "\n".join(parts)


def slots(*briefs: str, default_check_in: str = "3h") -> dict:
    return derive_slots(list(enumerate(briefs)), default_check_in=default_check_in)


class Derivation(unittest.TestCase):
    def test_running_lane_is_scheduled_with_no_hand_edit(self):
        table = slots(brief(GOOD))
        self.assertEqual(table["version"], 1)
        self.assertEqual(len(table["slots"]), 1)
        row = table["slots"][0]
        self.assertEqual(row["role"], "orchestrator")
        self.assertEqual(row["run"], "otto-organisations-2026-12")
        self.assertEqual(row["binding_id"], "lane:loop/orchestrator")
        self.assertEqual(row["generation"], 1)
        self.assertEqual(row["session"], "i-0a04cbb936d0732fe")
        self.assertEqual(row["timezone"], "Europe/London")
        self.assertEqual(row["recurrence"], "hourly")
        self.assertEqual(row["due_minutes"], [0, 30])
        self.assertEqual(row["scope"], "lane:live-improvement-loop")
        self.assertEqual(row["resource_policy"], "offline-only")

    def test_a_lane_that_flips_away_disappears(self):
        table = slots(brief(GOOD.replace(RUNNING, "active")), brief(None))
        self.assertEqual(table, empty_table())

    def test_a_brief_with_no_declaration_is_simply_unscheduled(self):
        self.assertEqual(slots(brief(None)), empty_table())

    def test_schedule_none_is_honoured_verbatim_while_the_lane_runs(self):
        table = slots(brief(GOOD + 'schedule = "none"\n'))
        self.assertEqual(table, empty_table())
        self.assertEqual(OPT_OUT, "none")

    def test_omitting_a_missing_check_in_resolves_the_declared_default(self):
        row = slots(brief(GOOD), default_check_in="90m")["slots"][0]
        self.assertEqual(row["check_in"], "90m")

    def test_a_declared_check_in_is_kept(self):
        row = slots(brief(GOOD + 'check_in = "45m"\n'))["slots"][0]
        self.assertEqual(row["check_in"], "45m")

    def test_two_reads_of_one_tree_produce_one_table(self):
        briefs = [brief(GOOD), brief(None)]
        self.assertEqual(derive_slots(list(enumerate(briefs)), default_check_in="3h"),
                         derive_slots(list(enumerate(briefs)), default_check_in="3h"))

    def test_deterministic_order_is_stable(self):
        # Ordered by (run, role, binding_id, generation, session), never input order.
        a = brief(GOOD.replace("lane:loop/orchestrator", "lane:aaa"))
        b = brief(GOOD.replace("lane:loop/orchestrator", "lane:zzz"))
        table = slots(b, a)
        self.assertEqual([row["binding_id"] for row in table["slots"]],
                         ["lane:aaa", "lane:zzz"])


class FailClosed(unittest.TestCase):
    def test_unparseable_declaration_yields_an_empty_table(self):
        self.assertEqual(slots(brief("state = \n not toml")), empty_table())

    def test_missing_required_field_yields_an_empty_table(self):
        self.assertEqual(slots(brief(GOOD.replace('scope = "lane:live-improvement-loop"\n', ""))),
                         empty_table())

    def test_unknown_timezone_yields_an_empty_table(self):
        self.assertEqual(slots(brief(GOOD.replace("Europe/London", "Mars/Olympus"))),
                         empty_table())

    def test_duplicate_due_minutes_yield_an_empty_table(self):
        self.assertEqual(slots(brief(GOOD.replace("[30, 0]", "[30, 30]"))), empty_table())

    def test_out_of_range_due_minutes_yield_an_empty_table(self):
        self.assertEqual(slots(brief(GOOD.replace("[30, 0]", "[60, 0]"))), empty_table())

    def test_duplicate_binding_generation_yields_an_empty_table(self):
        other = GOOD.replace('role = "orchestrator"', 'role = "manager"')
        self.assertEqual(slots(brief(GOOD), brief(other)), empty_table())

    def test_ambiguous_state_is_not_running(self):
        self.assertEqual(slots(brief(GOOD.replace('state = "running"', "state = 1"))),
                         empty_table())

    def test_two_declaration_blocks_are_ambiguous(self):
        text = brief(GOOD) + "\n```otto-schedule\nstate = \"running\"\n```\n"
        self.assertEqual(derive_slots([("x", text)], default_check_in="3h"), empty_table())

    def test_unreadable_brief_path_yields_an_empty_table(self):
        missing = Path("/nonexistent/brief.md")
        self.assertEqual(derive_from_paths([missing], default_check_in="3h"), empty_table())

    def test_read_briefs_marks_unreadable_text_as_none(self):
        self.assertEqual(read_briefs([Path("/nonexistent/brief.md")]),
                         [("/nonexistent/brief.md", None)])


class FeedsPlanSchedule(unittest.TestCase):
    def test_the_derived_table_feeds_plan_schedule_unchanged(self):
        table = slots(brief(GOOD))
        binding = SimpleNamespace(actor="orchestrator", run="otto-organisations-2026-12",
                                  binding_id="lane:loop/orchestrator", generation=1,
                                  session="i-0a04cbb936d0732fe")
        plan = plan_schedule(binding, table)
        self.assertEqual(tuple(plan.due_minutes), (0, 30))
        self.assertEqual(plan.timezone, "Europe/London")
        self.assertEqual(plan.check_in, "3h")

    def test_a_retired_lane_is_refused_by_plan_schedule(self):
        table = slots(brief(None))
        binding = SimpleNamespace(actor="orchestrator", run="otto-organisations-2026-12",
                                  binding_id="lane:loop/orchestrator", generation=1,
                                  session="i-0a04cbb936d0732fe")
        with self.assertRaises(ValueError):
            plan_schedule(binding, table)


class FromPaths(unittest.TestCase):
    def test_paths_round_trip_through_the_projection(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp, "loop.md")
            path.write_text(brief(GOOD), encoding="utf-8")
            table = derive_from_paths([path], default_check_in="3h")
        self.assertEqual(len(table["slots"]), 1)
        self.assertEqual(table["slots"][0]["source"], str(path))


if __name__ == "__main__":
    unittest.main()
