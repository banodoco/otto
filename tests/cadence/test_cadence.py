"""P4-5c: the dependency-free cadence-export leaf (``otto.cadence``).

Four proofs, the card's own acceptance:

1. the leaf is a pure resolver over the ``otto-schedule`` block whose rows are
   the runtime resolver's own due-slot shape, and a ``pulse``/``deep`` block
   resolves rather than being emptied out;
2. an invalid cadence override (and an unknown key) is refused with a typed
   error — never a silent guess and never a fallback row;
3. rebuild is total: the projection is derived from the brief bytes alone, so a
   store delete loses no cadence and no durable store is read;
4. the leaf's import closure excludes ``otto.runtime`` and ``otto.cli``.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from otto import cadence
from otto.cadence import CadenceError
from otto.runtime import schedules as runtime_schedules

REPO_ROOT = Path(__file__).resolve().parents[2]

#: The declaration the runtime resolver already reads, with no cadence keys.
GOOD = """state = "running"
role = "orchestrator"
run = "otto-organisations-2026-12"
binding_id = "lane:loop/orchestrator"
generation = 1
session = "loop-orchestrator"
timezone = "Europe/London"
due_minutes = [30, 0]
scope = "lane:live-improvement-loop"
resource_policy = "offline-only"
"""

#: The same declaration with neither an explicit wake nor a cadence — the
#: cadence keys are the only way it can declare one.
NO_WAKE = """state = "running"
role = "orchestrator"
run = "otto-organisations-2026-12"
binding_id = "lane:loop/orchestrator"
generation = 1
session = "loop-orchestrator"
timezone = "Europe/London"
scope = "lane:live-improvement-loop"
resource_policy = "offline-only"
"""

#: The whole-wake cadence form: ``pulse``/``deep`` declare the wake, so the
#: block carries no ``due_minutes``. The runtime resolver rejects both keys.
CADENCE_BLOCK = NO_WAKE + 'pulse = "30m"\ndeep = "3h"\n'


def brief(block: str | None) -> str:
    """A lane brief whose only schedule declaration is ``block`` (if any)."""
    parts = ["# Lane brief — Example", "", "**Lane:** example", ""]
    if block is not None:
        parts += ["```otto-schedule", block.rstrip("\n"), "```", ""]
    return "\n".join(parts)


class ResolverParityTest(unittest.TestCase):
    """Proof 1: one pure resolver over the block, in the runtime's own shape."""

    def test_existing_brief_derives_the_identical_runtime_row(self):
        """A brief that declares no cadence is byte-identical to the runtime's."""
        briefs = [("lane/brief.md", brief(GOOD))]
        self.assertEqual(
            cadence.derive_slots(briefs, default_check_in="3h"),
            runtime_schedules.derive_slots(briefs, default_check_in="3h"))

    def test_runtime_resolver_still_rejects_the_cadence_keys(self):
        """The gap this leaf closes: the runtime resolver empties a cadence block."""
        briefs = [("lane/brief.md", brief(CADENCE_BLOCK))]
        self.assertEqual(runtime_schedules.derive_slots(briefs, default_check_in="3h"),
                         runtime_schedules.empty_table())

    def test_pulse_and_deep_block_resolves_instead_of_being_emptied(self):
        table = cadence.derive_slots([("lane/brief.md", brief(CADENCE_BLOCK))],
                                     default_check_in="3h")
        self.assertEqual(table["version"], 1)
        self.assertEqual(len(table["slots"]), 1)
        row = table["slots"][0]
        # The row is the runtime's due-slot shape, plus the resolved cadences.
        self.assertEqual(row["recurrence"], "hourly")
        self.assertEqual(row["due_minutes"], [0, 30])          # pulse = "30m"
        self.assertEqual(row["pulse"], "30m")
        self.assertEqual(row["deep"], "3h")
        self.assertEqual(row["role"], "orchestrator")
        self.assertEqual(row["check_in"], "3h")

    def test_workspace_defaults_resolve_an_undeclared_cadence(self):
        row = cadence.resolve_cadence(brief(GOOD), default_check_in="3h",
                                      default_pulse="15m", default_deep="1d")
        self.assertEqual(row["pulse"], "15m")
        self.assertEqual(row["deep"], "1d")

    def test_declared_cadence_overrides_the_workspace_default(self):
        row = cadence.resolve_cadence(brief(NO_WAKE + 'pulse = "10m"\n'),
                                      default_check_in="3h", default_pulse="15m")
        self.assertEqual(row["pulse"], "10m")

    def test_cadence_opt_out_leaves_no_cadence(self):
        row = cadence.resolve_cadence(brief(GOOD + 'pulse = "none"\n'),
                                      default_check_in="3h", default_pulse="15m")
        self.assertNotIn("pulse", row)
        self.assertNotIn("deep", row)

    def test_non_running_briefs_declare_no_wake(self):
        opt_out = GOOD + 'schedule = "none"\n'
        self.assertIsNone(cadence.resolve_cadence(brief(opt_out), default_check_in="3h"))
        paused = GOOD.replace('state = "running"', 'state = "paused"')
        self.assertIsNone(cadence.resolve_cadence(brief(paused), default_check_in="3h",
                                                  default_pulse="30m"))

    def test_cadence_helpers_round_trip_and_project(self):
        self.assertEqual(cadence.parse_cadence("30m"), 30)
        self.assertEqual(cadence.parse_cadence("3h"), 180)
        self.assertEqual(cadence.parse_cadence("1d"), 1440)
        self.assertEqual(cadence.cadence_seconds("3h"), 10800)
        self.assertEqual(cadence.cadence_due_minutes(cadence.parse_cadence("30m")), (0, 30))
        self.assertEqual(cadence.cadence_due_minutes(cadence.parse_cadence("3h")), ())
        self.assertEqual(cadence.render_cadence(cadence.parse_cadence("3h")), "3h")
        self.assertEqual(cadence.render_cadence(cadence.parse_cadence("1d")), "1d")


class InvalidOverrideRefusalTest(unittest.TestCase):
    """Proof 2: fail closed, typed, with no silent guess and no fallback row."""

    def test_invalid_cadence_value_is_refused_not_fallen_back(self):
        block = NO_WAKE + 'pulse = "soon"\n'
        with self.assertRaises(CadenceError) as caught:
            cadence.resolve_cadence(brief(block), default_check_in="3h",
                                    default_pulse="15m")
        self.assertIn("pulse", str(caught.exception))
        # Nothing was silently resolved to the workspace default either.
        with self.assertRaises(CadenceError):
            cadence.derive_slots([("lane/brief.md", brief(block))],
                                 default_check_in="3h", default_pulse="15m")

    def test_invalid_cadence_forms_are_all_refused(self):
        for value in ('"0m"', '"45s"', '"1.5h"', '30', '"30"', '""', '"none "',
                      'true', '[]'):
            with self.subTest(value=value):
                block = NO_WAKE + f"pulse = {value}\n"
                with self.assertRaises(CadenceError):
                    cadence.resolve_cadence(brief(block), default_check_in="3h")

    def test_unknown_cadence_key_is_refused(self):
        block = NO_WAKE + 'pluse = "30m"\n'
        with self.assertRaises(CadenceError) as caught:
            cadence.resolve_cadence(brief(block), default_check_in="3h")
        self.assertIn("unknown otto-schedule key", str(caught.exception))

    def test_ambiguous_wake_cadence_is_refused(self):
        """Two cadences both declaring the wake is ambiguous, never first-wins."""
        block = NO_WAKE + 'pulse = "30m"\ndeep = "15m"\n'
        with self.assertRaises(CadenceError) as caught:
            cadence.resolve_cadence(brief(block), default_check_in="3h")
        self.assertIn("ambiguous", str(caught.exception))

    def test_carried_cadence_beside_due_minutes_is_kept_verbatim(self):
        """A lane cadence carried beside the host wake never re-derives it."""
        row = cadence.resolve_cadence(brief(GOOD + 'pulse = "15m"\n'),
                                      default_check_in="3h")
        self.assertEqual(row["pulse"], "15m")
        self.assertEqual(row["due_minutes"], [0, 30])

    def test_wake_must_be_declared(self):
        with self.assertRaises(CadenceError):
            cadence.resolve_cadence(brief(NO_WAKE), default_check_in="3h")

    def test_typed_error_is_a_value_error(self):
        """A caller failing closed on the runtime's refusals keeps catching it."""
        self.assertTrue(issubclass(CadenceError, ValueError))

    def test_lenient_wrapper_keeps_the_runtime_shape(self):
        block = NO_WAKE + 'pulse = "soon"\n'
        self.assertEqual(cadence.derive_slots_lenient([("lane/brief.md", brief(block))],
                                                      default_check_in="3h"),
                         cadence.empty_table())


class RebuildFromGitTest(unittest.TestCase):
    """Proof 3: rebuild is total — the brief bytes alone carry the cadence."""

    def test_store_delete_loses_no_cadence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "brief.md").write_text(brief(CADENCE_BLOCK), encoding="utf-8")
            store = root / "store"
            store.mkdir()
            (store / "schedules.sqlite3").write_bytes(b"durable store")
            (store / "cache.json").write_text('{"slots": []}', encoding="utf-8")

            before = cadence.derive_from_paths([root / "brief.md"], default_check_in="3h")
            self.assertEqual([row["pulse"] for row in before["slots"]], ["30m"])

            for entry in sorted(store.iterdir()):
                entry.unlink()
            store.rmdir()

            after = cadence.derive_from_paths([root / "brief.md"], default_check_in="3h")
            self.assertEqual(after, before)
            self.assertEqual(after["slots"][0]["deep"], "3h")

    def test_resolver_reads_only_the_brief_text(self):
        pairs = cadence.read_briefs([Path("/nonexistent/brief.md")])
        self.assertEqual(pairs, [("/nonexistent/brief.md", None)])
        with self.assertRaises(CadenceError):
            cadence.derive_from_paths([Path("/nonexistent/brief.md")], default_check_in="3h")


class ImportClosureTest(unittest.TestCase):
    """Proof 4: importing the leaf pulls neither ``otto.runtime`` nor ``otto.cli``."""

    CODE = (
        "import json, sys\n"
        "import otto.cadence\n"
        "leaked = sorted(m for m in sys.modules\n"
        "                if m == 'otto.runtime' or m.startswith('otto.runtime.')\n"
        "                or m == 'otto.cli' or m.startswith('otto.cli.'))\n"
        "print(json.dumps(leaked))\n"
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('otto.'))))\n"
    )

    def test_closure_excludes_runtime_and_cli(self):
        proc = subprocess.run([sys.executable, "-c", self.CODE], cwd=REPO_ROOT,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        leaked, imported = json.loads(proc.stdout.splitlines()[0]), \
            json.loads(proc.stdout.splitlines()[1])
        self.assertEqual(leaked, [], f"leaked runtime/cli modules: {leaked}")
        self.assertIn("otto.cadence", imported)

    def test_leaf_reaches_no_durable_store_module(self):
        proc = subprocess.run(
            [sys.executable, "-c",
             "import sys, otto.cadence; "
             "print(sorted(m for m in sys.modules if m == 'sqlite3' or m.startswith('otto.runtime')));"],
            cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
