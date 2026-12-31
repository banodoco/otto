"""Focused proof for C9's brief-derived wake slot table (``otto.runtime.schedules``)
and its read-only ``otto schedules`` verb (C9-1 derivation, C9-2 surface), plus WR-5's
Git-derived assignment routes (``derive_routes``)."""
from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from otto.cli import main
from otto.core.workspace import DEFAULT_CHECK_IN
from otto.hosts.schedule import plan_schedule
from otto.runtime.schedules import (
    DEFAULT_WAKE_OWNER,
    OPT_OUT,
    RUNNING,
    SCHEMA_VERSION,
    WAKE_OWNERS,
    derive_from_paths,
    derive_routes,
    derive_routes_from_paths,
    derive_slots,
    empty_routes,
    empty_table,
    read_briefs,
    read_relay_projection,
)
from otto.wake import WakeRoute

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


#: The same declaration plus the three optional route keys (WR-5).
GOOD_ROUTE = GOOD.replace(
    'session = "i-0a04cbb936d0732fe"',
    'session = "live-improvement-loop-orchestrator"',
) + 'board = "banodoco/otto#590"\ntrusted = ["peteromallet"]\nwake = true\n'


def routes(*briefs: str, default_check_in: str = "3h") -> dict:
    return derive_routes(list(enumerate(briefs)), default_check_in=default_check_in)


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

    def test_a_non_none_schedule_word_fails_closed(self):
        # C9-1 finding 1: any value other than the opt-out word must not schedule,
        # and must empty the whole projection rather than fall through.
        for word in ('schedule = "off"', 'schedule = "disabled"', 'schedule = "None"',
                     "schedule = false"):
            with self.subTest(word=word):
                self.assertEqual(slots(brief(GOOD + word + "\n")), empty_table())

    def test_an_unknown_key_fails_closed(self):
        self.assertEqual(slots(brief(GOOD + 'cadence = "15m"\n')), empty_table())

    def test_a_non_string_state_alongside_a_running_brief_fails_closed(self):
        # C9-1 finding 2: a malformed state must empty the whole projection, never
        # silently drop the one brief and keep the other's slot.
        self.assertEqual(
            slots(brief(GOOD),
                  brief(GOOD.replace('state = "running"', "state = 1"))),
            empty_table())

    def test_an_unclosed_fence_fails_closed(self):
        # C9-1 finding 3: an opening otto-schedule fence with no closing fence is
        # unreadable, never "the brief declares none".
        unclosed = "# Lane brief\n\n```otto-schedule\n" + GOOD
        self.assertEqual(slots(brief(GOOD), unclosed), empty_table())
        self.assertEqual(slots(unclosed), empty_table())

    def test_a_check_in_with_surrounding_whitespace_fails_closed(self):
        self.assertEqual(slots(brief(GOOD + 'check_in = " 3h "\n')), empty_table())

    def test_a_fenced_state_contradicting_the_header_fails_closed(self):
        # C9-1 finding 4: the canonical header is the liveness authority.
        self.assertEqual(slots(brief(GOOD, extra="**State:** done")), empty_table())

    def test_unreadable_brief_path_yields_an_empty_table(self):
        missing = Path("/nonexistent/brief.md")
        self.assertEqual(derive_from_paths([missing], default_check_in="3h"), empty_table())

    def test_read_briefs_marks_unreadable_text_as_none(self):
        self.assertEqual(read_briefs([Path("/nonexistent/brief.md")]),
                         [("/nonexistent/brief.md", None)])



class CanonicalState(unittest.TestCase):
    """Liveness is bound to the brief's canonical Markdown state (Lead schema ruling)."""

    def test_a_running_header_activates_a_brief_that_omits_state_in_the_block(self):
        block = GOOD.replace('state = "running"\n', "")
        row = slots(brief(block, extra="**State:** running"))["slots"][0]
        self.assertEqual(row["binding_id"], "lane:loop/orchestrator")

    def test_a_non_running_header_deactivates_the_lane(self):
        self.assertEqual(slots(brief(GOOD, extra="**State:** done")), empty_table())
        self.assertEqual(slots(brief(GOOD, extra="State: paused")), empty_table())

    def test_a_matching_fenced_state_beside_the_header_is_allowed(self):
        self.assertEqual(len(slots(brief(GOOD, extra="**State:** running"))["slots"]), 1)

    def test_a_non_string_fenced_state_beside_the_header_fails_closed(self):
        self.assertEqual(
            slots(brief(GOOD.replace('state = "running"', "state = 1"),
                        extra="**State:** running")),
            empty_table())

    def test_a_running_header_without_a_block_declares_no_row(self):
        # The block carries the HB-3 row fields; a header alone has nothing to project.
        self.assertEqual(slots(brief(None, extra="**State:** running")), empty_table())

    def test_a_state_less_non_running_brief_does_not_poison_a_running_lane(self):
        # A `state`-less brief whose canonical header is non-running deactivates
        # cleanly beside a running lane, rather than emptying the whole projection
        # the way a *contradiction* does.
        paused = brief(GOOD.replace('state = "running"\n', ""),
                       extra="**State:** paused — owner hold")
        running = brief(GOOD, extra="**State:** running — launched 19 December 2026")
        self.assertEqual(len(slots(paused, running)["slots"]), 1)

    def test_a_prose_suffixed_running_header_still_activates_the_lane(self):
        # dev/releases/organisations/briefs/runtime-and-allocation.md:9 states its
        # state in prose; only the leading bare token is the state.
        extra = "**State:** running — launched 19 December 2026 on the owner's authorization."
        block = GOOD.replace('state = "running"\n', "")
        row = slots(brief(block, extra=extra))["slots"][0]
        self.assertEqual(row["binding_id"], "lane:loop/orchestrator")

    def test_a_prose_suffixed_non_running_header_deactivates_the_lane(self):
        extra = "**State:** paused — owner hold until 21 December 2026"
        self.assertEqual(slots(brief(GOOD, extra=extra)), empty_table())

    def test_a_fenced_state_must_match_the_headers_leading_token(self):
        extra = "**State:** running — launched 19 December 2026"
        self.assertEqual(len(slots(brief(GOOD, extra=extra))["slots"]), 1)
        # The prose is not the state: declaring it in the block contradicts the token.
        contradicted = GOOD.replace('state = "running"', 'state = "running — launched"')
        self.assertEqual(slots(brief(contradicted, extra=extra)), empty_table())


class Routes(unittest.TestCase):
    """WR-5: assignment routes come from Git — mailbox, trust set and wake eligibility."""

    def test_a_running_brief_with_a_board_gives_one_route(self):
        table = routes(brief(GOOD_ROUTE))
        self.assertEqual(table["version"], 1)
        self.assertEqual(len(table["routes"]), 1)
        route = table["routes"][0]
        self.assertEqual((route["binding_id"], route["generation"]),
                         ("lane:loop/orchestrator", 1))
        self.assertEqual(route["session"], "live-improvement-loop-orchestrator")
        self.assertEqual(route["board"], "banodoco/otto#590")
        self.assertEqual(route["trusted"], ["peteromallet"])
        self.assertTrue(route["wake"])

    def test_a_route_may_declare_a_static_host(self):
        # A same-host refusal reads `host`, so a route that declares one is still
        # a complete row and the pinned schema (the projection reader) accepts it.
        route = routes(brief(GOOD_ROUTE + 'host = "i-host-1"\n'))["routes"][0]
        self.assertEqual(route["host"], "i-host-1")
        projection = {"version": 1, "routes": [route], "slots": []}
        self.assertIs(read_relay_projection(projection), projection)

    def test_a_running_brief_without_a_board_is_a_slot_not_a_route(self):
        self.assertEqual(routes(brief(GOOD)), empty_routes())
        self.assertEqual(len(slots(brief(GOOD))["slots"]), 1)

    def test_a_prose_suffixed_running_header_still_activates_the_route(self):
        extra = "**State:** running — launched 19 December 2026 on the owner's authorization."
        self.assertEqual(len(routes(brief(GOOD_ROUTE, extra=extra))["routes"]), 1)

    def test_paused_done_or_retired_gives_no_route(self):
        for state in ("paused", "done", "retired"):
            with self.subTest(state=state):
                block = GOOD_ROUTE.replace('state = "running"', f'state = "{state}"')
                self.assertEqual(routes(brief(block)), empty_routes())

    def test_a_closed_or_reopened_issue_under_a_retired_brief_gives_no_route(self):
        # Eligibility is the Git state; a reopened issue can never resurrect a
        # retired assignment (risk: resurrection).
        block = GOOD_ROUTE.replace('state = "running"', 'state = "retired"')
        for prose in ("closed issue #590", "reopened issue #590"):
            with self.subTest(prose=prose):
                self.assertEqual(routes(brief(block, extra=f"**State:** retired — {prose}")),
                                 empty_routes())

    def test_a_duplicate_binding_empties_the_table(self):
        other = GOOD_ROUTE.replace('role = "orchestrator"', 'role = "manager"')
        self.assertEqual(routes(brief(GOOD_ROUTE), brief(other)), empty_routes())

    def test_a_rollover_keeps_its_root(self):
        # A route names the root/logical board; a segment rollover (the
        # otto-board-continuation chain) is resolved by otto.packs.boards.boards at read time, so
        # a prose continuation marker in the brief never moves the route's root.
        successor = ("otto-board-continuation: successor=#700 board=banodoco/otto "
                     "run=otto-organisations-2026-12")
        route = routes(brief(GOOD_ROUTE, extra=successor))["routes"][0]
        self.assertEqual(route["board"], "banodoco/otto#590")

    def test_a_route_never_binds_a_role_to_one_machine(self):
        # schedules.py:20's old example was an EC2 instance id; a route's session is
        # a mailbox label, so an instance id is refused rather than binding one machine.
        instance = GOOD_ROUTE.replace('session = "live-improvement-loop-orchestrator"',
                                      'session = "i-0a04cbb936d0732fe"')
        self.assertEqual(routes(brief(instance)), empty_routes())

    def test_wake_false_reads_the_board_but_never_wakes(self):
        route = routes(brief(GOOD_ROUTE.replace("wake = true", "wake = false")))["routes"][0]
        self.assertFalse(route["wake"])

    def test_missing_optional_keys_default_to_an_empty_trust_set(self):
        block = GOOD_ROUTE.replace('trusted = ["peteromallet"]\n', "")
        block = block.replace("wake = true\n", "")
        route = routes(brief(block))["routes"][0]
        self.assertEqual(route["trusted"], [])
        self.assertTrue(route["wake"])

    def test_a_malformed_route_declaration_fails_closed(self):
        bad = {
            "board": GOOD_ROUTE.replace('"banodoco/otto#590"', '"not-a-board"'),
            "trusted (non-list)": GOOD_ROUTE.replace('["peteromallet"]', '"peteromallet"'),
            "trusted (blank author)": GOOD_ROUTE.replace('["peteromallet"]', '[""]'),
            "wake (non-bool)": GOOD_ROUTE.replace("wake = true", 'wake = "yes"'),
        }
        for name, block in bad.items():
            with self.subTest(case=name):
                self.assertEqual(routes(brief(block)), empty_routes())

    def test_routes_from_paths_round_trip(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp, "loop.md")
            path.write_text(brief(GOOD_ROUTE), encoding="utf-8")
            table = derive_routes_from_paths([path], default_check_in="3h")
            missing = derive_routes_from_paths([Path(tmp, "absent.md")], default_check_in="3h")
        self.assertEqual(table["routes"][0]["source"], str(path))
        self.assertEqual(missing, empty_routes())


class WakeOwner(unittest.TestCase):
    """Opus 5.5 invariant 1: one declared wake owner per route, ``relay`` by default."""

    def test_an_undeclared_wake_owner_defaults_to_relay(self):
        route = routes(brief(GOOD_ROUTE))["routes"][0]
        self.assertEqual(route["wake_owner"], DEFAULT_WAKE_OWNER)
        self.assertEqual(route["wake_owner"], "relay")
        self.assertEqual(WAKE_OWNERS, ("relay", "controller", "manual"))

    def test_an_explicit_controller_wake_owner_is_projected(self):
        block = GOOD_ROUTE + 'wake_owner = "controller"\n'
        self.assertEqual(routes(brief(block))["routes"][0]["wake_owner"], "controller")

    def test_an_explicit_relay_wake_owner_is_projected(self):
        block = GOOD_ROUTE + 'wake_owner = "relay"\n'
        self.assertEqual(routes(brief(block))["routes"][0]["wake_owner"], "relay")

    def test_an_explicit_manual_wake_owner_is_addressable_without_a_wake(self):
        # CL-1: ``manual`` names a role a human wakes. The route stays
        # addressable, but nothing here may derive an automatic wake for it,
        # even where the block asks for one (no relay fallback).
        route = routes(brief(GOOD_ROUTE + 'wake_owner = "manual"\n'))["routes"][0]
        self.assertEqual(route["wake_owner"], "manual")
        self.assertFalse(route["wake"])

    def test_an_unknown_wake_owner_fails_closed(self):
        for bad in ('wake_owner = "otto"\n', 'wake_owner = "RELAY"\n',
                    "wake_owner = true\n", 'wake_owner = ["relay"]\n',
                    'wake_owner = ""\n'):
            with self.subTest(case=bad.strip()):
                self.assertEqual(routes(brief(GOOD_ROUTE + bad)), empty_routes())

    def test_a_slot_may_declare_a_wake_owner_without_becoming_a_route(self):
        # wake_owner is a route key; a boardless running brief stays a slot.
        block = GOOD + 'wake_owner = "relay"\n'
        self.assertEqual(routes(brief(block)), empty_routes())
        self.assertEqual(len(slots(brief(block))["slots"]), 1)


class RealLaneBriefs(unittest.TestCase):
    """The lane briefs under dev/ derive their live routes once the State token runs."""

    def test_the_lane_briefs_derive_their_declared_wake_owner(self):
        root = Path(__file__).resolve().parents[1]
        release = root / "dev/releases/dispatch-mechanism.md"
        lane = root / "dev/releases/dispatch-mechanism/briefs/boards-and-hosts.md"
        by_role = {route["role"]: route for route in derive_routes_from_paths(
            [release, lane], default_check_in="3h")["routes"]}
        # The boards-and-hosts lane is parked (`**State:** paused`, Lead RULING
        # banodoco/otto#174/8192870726), so its brief derives no live route and
        # only the release page's otto-lead route stays live.
        self.assertEqual(set(by_role), {"otto-lead"})
        self.assertEqual(by_role["otto-lead"]["board"], "banodoco/otto#174")
        for role, route in by_role.items():
            with self.subTest(role=role):
                self.assertEqual(route["wake_owner"], "relay")
                self.assertIn("astrid-worker-c954b8f9", route["trusted"])
        # Re-arming the lane restores its orchestrator route on #176; re-derive on
        # a running copy of the same brief so that route stays covered.
        with TemporaryDirectory() as tmp:
            armed = Path(tmp) / lane.name
            armed.write_text(lane.read_text(encoding="utf-8").replace(
                "**State:** paused", "**State:** running", 1), encoding="utf-8")
            armed_routes = {route["role"]: route for route in
                            derive_routes_from_paths([armed], default_check_in="3h")["routes"]}
        self.assertEqual(set(armed_routes), {"boards-hosts-orchestrator"})
        armed = armed_routes["boards-hosts-orchestrator"]
        self.assertEqual(armed["board"], "banodoco/otto#176")
        # ``personal-relay`` no longer owns this lane's wake, and a manual owner is a
        # human's act, never a derived one: re-arming the lane wakes nobody by itself.
        self.assertEqual(armed["wake_owner"], "manual")
        self.assertFalse(armed["wake"])
        # The declared route stays valid where the relay reads it: ``WakeRoute``
        # refuses ``wake_owner = "manual"`` beside an automatic ``wake``.
        self.assertFalse(WakeRoute.from_route(armed).wake)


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


class SchedulesVerb(unittest.TestCase):
    """C9-2: ``otto schedules`` surfaces the derived table and feeds HB-3 unchanged."""

    def _run(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def _brief(self, tmp, text, name="loop.md"):
        briefs = Path(tmp, "briefs")
        briefs.mkdir(exist_ok=True)
        path = Path(briefs, name)
        path.write_text(text, encoding="utf-8")
        return path

    def test_json_verb_prints_the_derived_table(self):
        with TemporaryDirectory() as tmp:
            path = self._brief(tmp, brief(GOOD))
            expected = derive_from_paths([path], default_check_in="3h")
            code, out = self._run(["schedules", "--json", "--default-check-in", "3h", str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), expected)

    def test_the_printed_table_feeds_plan_schedule_unchanged(self):
        with TemporaryDirectory() as tmp:
            path = self._brief(tmp, brief(GOOD))
            _, out = self._run(["schedules", "--json", "--default-check-in", "3h", str(path)])
        binding = SimpleNamespace(actor="orchestrator", run="otto-organisations-2026-12",
                                  binding_id="lane:loop/orchestrator", generation=1,
                                  session="i-0a04cbb936d0732fe")
        plan = plan_schedule(binding, json.loads(out))
        self.assertEqual(tuple(plan.due_minutes), (0, 30))
        self.assertEqual(plan.check_in, "3h")

    def test_a_non_running_brief_yields_an_empty_table(self):
        with TemporaryDirectory() as tmp:
            path = self._brief(tmp, brief(GOOD.replace(RUNNING, "done")))
            code, out = self._run(["schedules", "--json", "--default-check-in", "3h", str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), empty_table())

    def test_the_default_check_in_flag_is_honoured(self):
        with TemporaryDirectory() as tmp:
            path = self._brief(tmp, brief(GOOD))
            _, out = self._run(["schedules", "--json", "--default-check-in", "90m", str(path)])
        self.assertEqual(json.loads(out)["slots"][0]["check_in"], "90m")

    def test_a_glob_expands_to_every_matching_brief(self):
        with TemporaryDirectory() as tmp:
            self._brief(tmp, brief(GOOD))
            self._brief(tmp, brief(GOOD.replace("lane:loop/orchestrator", "lane:loop/manager")),
                        name="manager.md")
            _, out = self._run(["schedules", "--json", "--default-check-in", "3h",
                                str(Path(tmp, "briefs", "*.md"))])
        self.assertEqual(len(json.loads(out)["slots"]), 2)

    def test_an_unreadable_brief_path_yields_an_empty_table(self):
        code, out = self._run(["schedules", "--json", "--default-check-in", "3h",
                               "/nonexistent/brief.md"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), empty_table())

    def test_human_output_lists_the_slot(self):
        with TemporaryDirectory() as tmp:
            path = self._brief(tmp, brief(GOOD))
            code, out = self._run(["schedules", "--default-check-in", "3h", str(path)])
        self.assertEqual(code, 0)
        self.assertIn("lane:loop/orchestrator", out)
        self.assertIn("1 slot(s)", out)

    def test_an_empty_table_says_so_in_human_output(self):
        with TemporaryDirectory() as tmp:
            path = self._brief(tmp, brief(None))
            _, out = self._run(["schedules", "--default-check-in", "3h", str(path)])
        self.assertIn("no lane scheduled", out)

    def test_a_recursive_glob_skips_directories_and_keeps_the_briefs(self):
        # `briefs/**` matches the directories as well as the files; a directory is
        # not a brief and must be skipped, not turn the whole table empty.
        with TemporaryDirectory() as tmp:
            self._brief(tmp, brief(GOOD))
            nested = Path(tmp, "briefs", "nested")
            nested.mkdir()
            (nested / "manager.md").write_text(
                brief(GOOD.replace("lane:loop/orchestrator", "lane:loop/manager")),
                encoding="utf-8")
            code, out = self._run(["schedules", "--json", "--default-check-in", "3h",
                                   str(Path(tmp, "briefs", "**"))])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["slots"]), 2)

    def test_overlapping_globs_do_not_duplicate_a_brief(self):
        # One brief named by two patterns is one brief, not a duplicate binding.
        with TemporaryDirectory() as tmp:
            path = self._brief(tmp, brief(GOOD))
            code, out = self._run(["schedules", "--json", "--default-check-in", "3h",
                                   str(Path(tmp, "briefs", "*.md")), str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["slots"]), 1)

    def test_an_invalid_workspace_declaration_is_refused_not_defaulted(self):
        # A declaration that exists but is invalid is a refusal, never a silent 3h.
        with TemporaryDirectory() as tmp:
            path = self._brief(tmp, brief(GOOD))
            Path(tmp, "otto.toml").write_text(
                'version = 1\n\n[workspace]\nname = "w"\nskill_namespace = "w-"\n\n'
                '[orchestration]\ncheck_in = "0m"\n', encoding="utf-8")
            code, out = self._run(["--root", tmp, "schedules", "--json", str(path)])
        self.assertEqual(code, 3)
        self.assertEqual(out, "")


class LeadFindings(unittest.TestCase):
    """The Lead's re-review of PR #578: four defects, each fixed with a regression test.

    (1) a read-only verb must not execute workspace adapter code; (2) an
    unresolvable or broken symlink brief must fail closed, never crash or be
    dropped; (3) a broken or directory ``otto.toml`` is refused, never defaulted;
    (4) ``--default-check-in`` accepts only a declared duration.
    """

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def _brief(self, tmp, text, name="loop.md"):
        briefs = Path(tmp, "briefs")
        briefs.mkdir(exist_ok=True)
        path = Path(briefs, name)
        path.write_text(text, encoding="utf-8")
        return path

    def _workspace(self, tmp, *, extra="", name="w"):
        root = Path(tmp) / name
        root.mkdir()
        (root / "otto.toml").write_text(
            'version = 1\n\n[workspace]\nname = "w"\nskill_namespace = "w-"\n' + extra,
            encoding="utf-8")
        return root

    # (1) no adapter execution -------------------------------------------------

    def test_the_workspace_declaration_is_read_without_executing_adapter_code(self):
        with TemporaryDirectory() as tmp:
            brief_path = self._brief(tmp, brief(GOOD))
            marker = Path(tmp, "adapter_ran.txt")
            Path(tmp, "adapter.py").write_text(
                "from pathlib import Path\n"
                f"Path({str(marker)!r}).write_text('ran', encoding='utf-8')\n",
                encoding="utf-8")
            root = self._workspace(
                tmp,
                extra='\n[orchestration]\ncheck_in = "2h"\n\n[adapters]\nmodule = "adapter.py"\n')
            code, out, _ = self._run(["--root", str(root), "schedules", "--json",
                                      str(brief_path)])
            self.assertEqual(code, 0)
            self.assertFalse(marker.exists(), "otto schedules executed workspace adapter code")
        table = json.loads(out)
        self.assertEqual(len(table["slots"]), 1)
        # The declared cadence is read from the workspace file, not the flag default.
        self.assertEqual(table["slots"][0]["check_in"], "2h")

    # (2) symlink briefs fail closed, never crash or disappear -----------------

    def test_a_broken_symlink_brief_fails_closed_rather_than_being_dropped(self):
        with TemporaryDirectory() as tmp:
            good = self._brief(tmp, brief(GOOD))
            broken = Path(tmp, "briefs", "broken.md")
            broken.symlink_to(Path(tmp, "briefs", "missing.md"))
            code, out, _ = self._run(["schedules", "--json", "--default-check-in", "3h",
                                      str(good), str(broken)])
        self.assertEqual(code, 0)
        # The readable brief must not be reported as if the unreadable one were absent.
        self.assertEqual(json.loads(out), empty_table())

    def test_a_circular_symlink_brief_fails_closed_rather_than_being_dropped(self):
        with TemporaryDirectory() as tmp:
            good = self._brief(tmp, brief(GOOD))
            spin = Path(tmp, "briefs", "spin.md")
            spin.symlink_to(spin)
            code, out, _ = self._run(["schedules", "--json", "--default-check-in", "3h",
                                      str(good), str(spin)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), empty_table())

    def test_a_resolvable_symlink_to_a_real_brief_is_still_read(self):
        with TemporaryDirectory() as tmp:
            real = self._brief(tmp, brief(GOOD))
            alias = Path(tmp, "alias.md")
            alias.symlink_to(real)
            code, out, _ = self._run(["schedules", "--json", "--default-check-in", "3h",
                                      str(alias)])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["slots"]), 1)

    # (3) a present-but-unreadable declaration is refused, never defaulted -----

    def test_a_directory_otto_toml_is_refused_not_defaulted(self):
        with TemporaryDirectory() as tmp:
            brief_path = self._brief(tmp, brief(GOOD))
            (Path(tmp) / "otto.toml").mkdir()
            code, out, _ = self._run(["--root", tmp, "schedules", "--json", str(brief_path)])
        self.assertEqual(code, 3)
        self.assertEqual(out, "")

    def test_a_broken_symlink_otto_toml_is_refused_not_defaulted(self):
        with TemporaryDirectory() as tmp:
            brief_path = self._brief(tmp, brief(GOOD))
            (Path(tmp) / "otto.toml").symlink_to(Path(tmp, "absent.toml"))
            code, out, _ = self._run(["--root", tmp, "schedules", "--json", str(brief_path)])
        self.assertEqual(code, 3)
        self.assertEqual(out, "")

    def test_an_absent_otto_toml_still_uses_the_config_default(self):
        with TemporaryDirectory() as tmp:
            brief_path = self._brief(tmp, brief(GOOD))
            code, out, _ = self._run(["--root", tmp, "schedules", "--json", str(brief_path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["slots"][0]["check_in"], DEFAULT_CHECK_IN)

    # (4) --default-check-in is a declared duration ----------------------------

    def test_an_invalid_default_check_in_is_refused(self):
        for bad in ("0m", "3x", "three hours", "", "h", "3"):
            with self.subTest(bad=bad):
                code, out, err = self._run(["schedules", "--json", "--default-check-in", bad,
                                            "/nonexistent/brief.md"])
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn("--default-check-in", err)

    def test_a_declared_duration_is_accepted(self):
        for good in ("3h", "30m", "45s", "1d"):
            with self.subTest(good=good):
                code, out, _ = self._run(["schedules", "--json", "--default-check-in", good,
                                          "/nonexistent/brief.md"])
                self.assertEqual(code, 0)
                self.assertEqual(json.loads(out), empty_table())


class HostOverlap(unittest.TestCase):
    """WR-4: two same-host slots sharing a minute are refused statically and named."""

    HOSTED = GOOD + 'host = "i-host-1"\n'

    def _hosted(self, slot, role, *, host="i-host-1", minutes="[30, 0]"):
        return (self.HOSTED.replace("lane:loop/orchestrator", f"lane:{slot}")
                .replace('"orchestrator"', f'"{role}"')
                .replace('host = "i-host-1"', f'host = "{host}"')
                .replace("due_minutes = [30, 0]", f"due_minutes = {minutes}"))

    def test_overlapping_same_host_slots_are_refused(self):
        # Two roles on one host both due at :00 and :30: the table fails closed.
        a = self._hosted("a", "orchestrator")
        b = self._hosted("b", "dispatcher")
        self.assertEqual(slots(brief(a), brief(b)), empty_table())

    def test_non_overlapping_same_host_slots_are_admitted(self):
        a = self._hosted("a", "orchestrator")
        b = self._hosted("b", "dispatcher", minutes="[15]")
        self.assertEqual(len(slots(brief(a), brief(b))["slots"]), 2)

    def test_overlapping_different_hosts_are_admitted(self):
        a = self._hosted("a", "orchestrator")
        b = self._hosted("b", "dispatcher", host="i-host-2")
        self.assertEqual(len(slots(brief(a), brief(b))["slots"]), 2)

    def test_a_hostless_slot_never_conflicts(self):
        a = GOOD.replace("lane:loop/orchestrator", "lane:a")
        b = self._hosted("b", "dispatcher")
        self.assertEqual(len(slots(brief(a), brief(b))["slots"]), 2)

    def test_refusal_names_both_slots(self):
        from otto.runtime.schedules import overlap_conflicts, refuse_overlapping_slots
        rows = [
            {"host": "i-host-1", "role": "orchestrator", "run": "r",
             "source": "a.md", "due_minutes": [0, 30]},
            {"host": "i-host-1", "role": "dispatcher", "run": "r",
             "source": "b.md", "due_minutes": [30]},
        ]
        conflicts = overlap_conflicts(rows)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["minutes"], [30])
        with self.assertRaises(ValueError) as caught:
            refuse_overlapping_slots(rows)
        self.assertIn("orchestrator", str(caught.exception))
        self.assertIn("dispatcher", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
