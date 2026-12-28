"""Focused proof for CL-4a: the one generated relay/wake projection.

``export_relay_projection`` is the single writer; ``otto schedules export`` is its
one entry point; every route reads back through the pinned consumer
(``otto.wake.WakeRoute.from_route``) and every projection reads back through the
pinned schema (``read_relay_projection``).
"""
from __future__ import annotations

import contextlib
import io
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from otto.cli import main
from otto.config import load_workspace
from otto.core.workspace import CommsBinding
from otto.runtime.schedules import (
    RELAY_PROJECTION_VERSION,
    binding_declaration,
    check_comms_schedule_drift,
    derive_routes,
    derive_slots,
    export_relay_projection,
    projection_drift,
    read_relay_projection,
)
from otto.wake import WakeRoute


def binding(**overrides) -> CommsBinding:
    fields = dict(
        assignment="boards-hosts-orchestrator",
        role="orchestrator",
        board="banodoco/otto#176",
        wake_owner="relay",
        run="otto-organisations-2026-12",
        binding_id="lane:boards-and-hosts/orchestrator",
        generation=1,
        session="boards-hosts-orchestrator",
        timezone="Europe/Berlin",
        due_minutes=(17, 47),
        trusted=("peteromallet",),
        wake=True,
        scope="lane:boards-and-hosts",
        resource_policy="no-browser-relay",
    )
    fields.update(overrides)
    return CommsBinding(**fields)


def workspace(check_in: str = "3h"):
    return SimpleNamespace(config=SimpleNamespace(
        orchestration=SimpleNamespace(check_in=check_in)))


def fence(b, source="bindings/fixture"):
    """The same declaration as a brief fence, so parity is provable."""
    text = f"**State:** running\n\n```otto-schedule\n{binding_declaration(b)}\n```\n"
    return source, text


class ExportParity(unittest.TestCase):
    """The export equals what today's fences derive over the same declaration."""

    def test_exported_routes_equal_the_fence_derivation(self):
        b = binding()
        projection = export_relay_projection(
            workspace(), bindings={b.assignment: b})
        source, text = fence(b, source=f"bindings/{b.assignment}")
        expected = derive_routes([(source, text)], default_check_in="3h")
        self.assertEqual(projection["routes"], expected["routes"])

    def test_exported_slots_equal_the_fence_derivation(self):
        b = binding()
        projection = export_relay_projection(
            workspace(), bindings={b.assignment: b})
        source, text = fence(b, source=f"bindings/{b.assignment}")
        expected = derive_slots([(source, text)], default_check_in="3h")
        self.assertEqual(projection["slots"], expected["slots"])

    def test_the_declared_default_check_in_is_used(self):
        b = binding(check_in=None)
        projection = export_relay_projection(
            workspace(check_in="90m"), bindings={b.assignment: b})
        self.assertEqual(projection["slots"][0]["check_in"], "90m")

    def test_a_declared_check_in_wins_over_the_default(self):
        b = binding(check_in="30m")
        projection = export_relay_projection(
            workspace(check_in="90m"), bindings={b.assignment: b})
        self.assertEqual(projection["slots"][0]["check_in"], "30m")

    def test_a_declared_reports_to_is_carried_onto_the_route(self):
        b = binding(reports_to="release-lead")
        projection = export_relay_projection(
            workspace(), bindings={b.assignment: b})
        self.assertEqual(projection["routes"][0]["reports_to"], "release-lead")
        # The fence spells the same key, so the projection still equals it.
        source, text = fence(b, source=f"bindings/{b.assignment}")
        expected = derive_routes([(source, text)], default_check_in="3h")
        self.assertEqual(projection["routes"], expected["routes"])

    def test_an_undeclared_reports_to_adds_no_key(self):
        b = binding()
        projection = export_relay_projection(
            workspace(), bindings={b.assignment: b})
        self.assertNotIn("reports_to", projection["routes"][0])


class AbsentAndMalformed(unittest.TestCase):
    """An absent binding generates nothing; a malformed one fails closed."""

    def test_no_bindings_generates_nothing(self):
        projection = export_relay_projection(workspace(), bindings={})
        self.assertEqual(projection, {"version": RELAY_PROJECTION_VERSION,
                                      "routes": [], "slots": []})

    def test_an_absent_assignment_is_not_a_stale_row(self):
        projection = export_relay_projection(
            workspace(), bindings={"only": binding(assignment="only")})
        self.assertEqual([row["binding_id"] for row in projection["slots"]],
                         ["lane:boards-and-hosts/orchestrator"])

    def test_a_malformed_binding_fails_the_whole_projection_closed(self):
        good = binding(assignment="good")
        bad = binding(assignment="bad", run=None)  # a required fact is absent
        projection = export_relay_projection(
            workspace(), bindings={"good": good, "bad": bad})
        self.assertEqual(projection["routes"], [])
        self.assertEqual(projection["slots"], [])

    def test_a_duplicate_binding_generation_fails_closed(self):
        first = binding(assignment="first")
        second = binding(assignment="second")  # same binding_id + generation
        projection = export_relay_projection(
            workspace(), bindings={"first": first, "second": second})
        self.assertEqual(projection["routes"], [])
        self.assertEqual(projection["slots"], [])


class ConsumerReadback(unittest.TestCase):
    """Five rows, including two assignments of one role, read via the consumer."""

    def rows(self):
        return {
            "boards-hosts-orchestrator": binding(
                assignment="boards-hosts-orchestrator", role="orchestrator",
                board="banodoco/otto#176"),
            "fleet-orchestrator": binding(
                assignment="fleet-orchestrator", role="orchestrator",
                board="banodoco/otto#900", binding_id="lane:fleet/orchestrator",
                session="fleet-orchestrator"),
            "boards-hosts-manager": binding(
                assignment="boards-hosts-manager", role="dispatcher",
                board="banodoco/otto#176", binding_id="lane:boards-and-hosts/manager",
                session="boards-hosts-manager"),
            "fleet-manager": binding(
                assignment="fleet-manager", role="dispatcher", board="banodoco/otto#900",
                binding_id="lane:fleet/manager", session="fleet-manager"),
            "otto-lead": binding(
                assignment="otto-lead", role="otto-lead", board="banodoco/otto#174",
                binding_id="workspace:otto/lead", session="otto-lead"),
        }

    def test_five_rows_with_two_assignments_of_one_role(self):
        projection = export_relay_projection(workspace(), bindings=self.rows())
        self.assertEqual(len(projection["routes"]), 5)
        roles = [route["role"] for route in projection["routes"]]
        self.assertEqual(roles.count("orchestrator"), 2)
        self.assertEqual(roles.count("dispatcher"), 2)

    def test_every_route_reads_back_through_the_pinned_consumer(self):
        projection = export_relay_projection(workspace(), bindings=self.rows())
        for route in projection["routes"]:
            with self.subTest(route=route["binding_id"]):
                read = WakeRoute.from_route(route)
                self.assertEqual(read.board, route["board"])
                self.assertEqual(read.wake_owner, route["wake_owner"])

    def test_the_export_feeds_the_in_repo_role_directory(self):
        from otto.packs.boards.correspondence import role_directory

        projection = export_relay_projection(workspace(), bindings=self.rows())
        directory = role_directory(projection)
        self.assertEqual(sorted(row["role"] for row in directory["rows"]),
                         ["dispatcher", "dispatcher", "orchestrator",
                          "orchestrator", "otto-lead"])

    def test_a_manual_binding_is_addressable_and_not_woken(self):
        manual = {"lead": binding(assignment="lead", role="otto-lead",
                                  board="banodoco/otto#174", wake_owner="manual",
                                  wake=False)}
        projection = export_relay_projection(workspace(), bindings=manual)
        self.assertEqual(len(projection["routes"]), 1)
        self.assertFalse(projection["routes"][0]["wake"])
        WakeRoute.from_route(projection["routes"][0])  # addressable


class PinnedSchema(unittest.TestCase):
    def test_a_projection_reads_back_through_the_pinned_schema(self):
        b = binding()
        projection = export_relay_projection(workspace(), bindings={b.assignment: b})
        self.assertIs(read_relay_projection(projection), projection)

    def test_a_foreign_top_level_field_is_refused(self):
        with self.assertRaises(ValueError):
            read_relay_projection({"version": 1, "routes": [], "slots": [],
                                   "extra": []})

    def test_a_foreign_route_field_is_refused(self):
        b = binding()
        projection = export_relay_projection(workspace(), bindings={b.assignment: b})
        projection["routes"][0]["smuggled"] = True
        with self.assertRaises(ValueError):
            read_relay_projection(projection)


OTTO_TOML = """version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"

[orchestration]
check_in = "3h"

[[role.orchestrator.lines]]
name = "report"
to = "orchestrator"
purpose = "report"
tier = "standard"
when = "always"

[bindings.boards-hosts-orchestrator]
role = "orchestrator"
board = "banodoco/otto#176"
wake_owner = "relay"
run = "otto-organisations-2026-12"
binding_id = "lane:boards-and-hosts/orchestrator"
generation = 1
session = "boards-hosts-orchestrator"
timezone = "Europe/Berlin"
due_minutes = [17, 47]
trusted = ["peteromallet"]
wake = true
scope = "lane:boards-and-hosts"
resource_policy = "no-browser-relay"
"""


class ExportVerb(unittest.TestCase):
    """``otto schedules export --format relay --out <path>``."""

    def _run(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(argv)
        return code, out.getvalue()

    def test_writes_the_projection_from_the_declared_bindings(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "otto.toml").write_text(OTTO_TOML, encoding="utf-8")
            out = root / "relay.json"
            code, _ = self._run(["--root", str(root), "schedules", "export",
                                 "--format", "relay", "--out", str(out)])
            self.assertEqual(code, 0)
            payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["version"], RELAY_PROJECTION_VERSION)
        self.assertEqual(len(payload["routes"]), 1)
        self.assertEqual(payload["routes"][0]["board"], "banodoco/otto#176")
        self.assertEqual(payload["slots"][0]["due_minutes"], [17, 47])

    def test_a_missing_format_is_refused(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "otto.toml").write_text(OTTO_TOML, encoding="utf-8")
            code, _ = self._run(["--root", str(root), "schedules", "export"])
        self.assertEqual(code, 2)

    def test_export_flag_without_the_export_verb_is_refused(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "otto.toml").write_text(OTTO_TOML, encoding="utf-8")
            code, _ = self._run(["--root", str(root), "schedules",
                                 "--format", "relay"])
        self.assertEqual(code, 2)


DRIFT_TOML = OTTO_TOML + '''
[kinds.lane]
name = "lanes"
files = ["briefs/*.md"]
'''


def fence_text(b, **overrides):
    """The same binding as a brief fence, with fields open to drift."""
    declared = binding_declaration(replace(b, **overrides) if overrides else b)
    return f"**State:** running\n\n```otto-schedule\n{declared}\n```\n"


class DriftRefusal(unittest.TestCase):
    """The fence stays authoritative: a mismatch is drift, a one-sided row is not."""

    def test_a_matching_fence_and_binding_do_not_drift(self):
        b = binding()
        findings = projection_drift(
            [("dev/briefs/lane.md", fence_text(b))], {b.assignment: b},
            default_check_in="3h")
        self.assertEqual(findings, [])

    def test_a_changed_binding_drifts_from_its_fence(self):
        b = binding()
        findings = projection_drift(
            [("dev/briefs/lane.md", fence_text(b, due_minutes=(5, 35)))],
            {b.assignment: b}, default_check_in="3h")
        self.assertTrue(findings)
        self.assertTrue(all("drifts" in finding for finding in findings))

    def test_a_row_on_only_one_side_is_the_transition_not_drift(self):
        b = binding()
        self.assertEqual(
            projection_drift([("dev/briefs/lane.md", fence_text(b))], {},
                             default_check_in="3h"), [])
        self.assertEqual(
            projection_drift([], {b.assignment: b}, default_check_in="3h"), [])

    def test_a_malformed_binding_empties_its_side_and_reports_no_row(self):
        b = binding()
        findings = projection_drift(
            [("dev/briefs/lane.md", fence_text(b))],
            {b.assignment: binding(run=None)}, default_check_in="3h")
        self.assertEqual(findings, [])  # fail-closed on the binding side

    def test_a_paused_fence_has_no_row_and_is_not_drift(self):
        b = binding()
        paused = fence_text(b).replace("**State:** running", "**State:** paused")
        self.assertEqual(
            projection_drift([("dev/briefs/lane.md", paused)], {b.assignment: b},
                             default_check_in="3h"), [])


class CheckEntry(unittest.TestCase):
    """``otto check`` refuses a fence/binding drift through its own check entry."""

    def _workspace(self, tmp, fence):
        root = Path(tmp)
        (root / "otto.toml").write_text(DRIFT_TOML, encoding="utf-8")
        (root / "briefs").mkdir(exist_ok=True)
        (root / "briefs" / "lane.md").write_text(fence, encoding="utf-8")
        return load_workspace(root, validate_registrations=False)

    def _matching(self, tmp):
        b = self._workspace(tmp, "**State:** done\n").config.comms.bindings[
            "boards-hosts-orchestrator"]
        return b

    def test_a_matching_fence_is_silent(self):
        with TemporaryDirectory() as tmp:
            b = self._matching(tmp)
            workspace = self._workspace(tmp, fence_text(b))
            findings = check_comms_schedule_drift(workspace)
        self.assertEqual(findings, [])

    def test_a_drifting_fence_is_refused(self):
        with TemporaryDirectory() as tmp:
            b = self._matching(tmp)
            workspace = self._workspace(tmp, fence_text(b, due_minutes=(5, 35)))
            findings = check_comms_schedule_drift(workspace)
        self.assertTrue(findings)
        self.assertTrue(all("drifts" in finding for finding in findings))

    def test_a_workspace_without_bindings_is_not_checked(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "otto.toml").write_text(
                'version = 1\n\n[workspace]\nname = "sample"\n'
                'skill_namespace = "sample-"\n', encoding="utf-8")
            (root / "briefs").mkdir(exist_ok=True)
            (root / "briefs" / "lane.md").write_text("**State:** running\n",
                                                     encoding="utf-8")
            workspace = load_workspace(root, validate_registrations=False)
            findings = check_comms_schedule_drift(workspace)
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
