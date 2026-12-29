"""WF-1: guard-first execution, receipts and state-based idempotence."""
from argparse import Namespace
from contextlib import redirect_stdout
from dataclasses import replace
import importlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from otto.checks import Check, Context
from otto.config import load_workspace


BASE = 'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'


class TransitionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "otto.toml").write_text(BASE, encoding="utf-8")
        self.workspace = load_workspace(self.root)
        # Keep test discovery available on the tests-only (pre-engine) head.
        self.api = importlib.import_module("otto.transitions")

    def effect(self, name="record", kind="change", calls=None):
        target = self.root / name

        def apply():
            if calls is not None:
                calls.append(name)
            target.write_text("done\n", encoding="utf-8")
            return name

        return self.api.Effect(name, kind, lambda: not target.exists(), apply)

    def transition(self, *, guards=(), effects=lambda w, a: ()):
        return self.api.Transition("example", "An example transition",
                                   guards=guards, effects=effects)

    def test_all_guards_run_and_every_missing_item_is_returned_before_effects(self):
        order = []

        def guard(name, missing):
            def run(workspace, args):
                self.assertIs(workspace, self.workspace)
                self.assertEqual(args.card, "WF-1")
                order.append(name)
                return missing
            return self.api.Guard(name, run)

        def effects(workspace, args):
            self.fail("a refused transition must not even construct effects")

        transition = self.transition(
            guards=(guard("ready", ["fill Pending fields", "supply proof"]),
                    guard("owner", []), guard("dependency", ["merge WF-0"])),
            effects=effects)
        receipt = self.api.run_transition(self.workspace, transition, Namespace(card="WF-1"))
        self.assertEqual(order, ["ready", "owner", "dependency"])
        self.assertEqual(receipt.checked, ("ready", "owner", "dependency"))
        self.assertEqual(receipt.missing, ("ready: fill Pending fields", "ready: supply proof",
                                           "dependency: merge WF-0"))
        self.assertEqual(receipt.status, "refused")
        self.assertFalse(receipt.ok)
        self.assertEqual((receipt.changed, receipt.posted), ((), ()))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["otto.toml"])

    def test_guard_exceptions_and_malformed_results_fail_closed_and_keep_other_findings(self):
        def broken(workspace, args):
            raise RuntimeError("cannot inspect owner")

        for result in (None, False, "missing", [1], [""], ["   "]):
            with self.subTest(result=result):
                transition = self.transition(guards=(
                    self.api.Guard("broken", broken),
                    self.api.Guard("malformed", lambda w, a: result),
                    self.api.Guard("later", lambda w, a: ["still missing"])),
                    effects=lambda w, a: self.fail("must not construct effects"))
                receipt = self.api.run_transition(self.workspace, transition)
                self.assertFalse(receipt.ok)
                self.assertEqual(receipt.checked, ("broken", "malformed", "later"))
                self.assertIn("cannot inspect owner", receipt.missing[0])
                self.assertIn("list of nonempty strings", receipt.missing[1])
                self.assertEqual(receipt.missing[2], "later: still missing")

    def test_success_receipt_and_second_run_noop_survive_fresh_workspace_load(self):
        calls, order = [], []

        def guard(workspace, args):
            order.append("guard")
            return []

        def effects(workspace, args):
            order.append("effects")
            return (self.effect(calls=calls), self.effect("board", "post", calls))

        transition = self.transition(guards=(self.api.Guard("ready", guard),), effects=effects)
        first = self.api.run_transition(self.workspace, transition)
        self.assertTrue(first.ok)
        self.assertEqual(first.status, "applied")
        self.assertEqual(first.checked, ("ready",))
        self.assertEqual(first.changed, ("record",))
        self.assertEqual(first.posted, ("board",))
        self.assertEqual(first.render(), "transition example: applied\nchecked:\n- ready\n"
                         "changed:\n- record\nposted:\n- board\n")
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.root.iterdir()}
        second = self.api.run_transition(load_workspace(self.root), transition)
        self.assertTrue(second.ok)
        self.assertEqual(second.status, "no-op")
        self.assertEqual((second.changed, second.posted), ((), ()))
        self.assertEqual(second.skipped, ("record", "board"))
        self.assertEqual(calls, ["record", "board"])
        self.assertEqual(order, ["guard", "effects", "guard", "effects"])
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in self.root.iterdir()})

    def test_dry_run_reports_every_pending_edit_and_post_but_performs_none(self):
        calls = []
        transition = self.transition(
            guards=(self.api.Guard("ready", lambda w, a: []),),
            effects=lambda w, a: (self.effect(calls=calls), self.effect("board", "post", calls)))
        receipt = self.api.run_transition(self.workspace, transition, dry_run=True)
        self.assertTrue(receipt.ok)
        self.assertTrue(receipt.dry_run)
        self.assertEqual(receipt.status, "dry-run")
        self.assertEqual((receipt.changed, receipt.posted), ((), ()))
        self.assertEqual(receipt.planned_changes, ("record",))
        self.assertEqual(receipt.planned_posts, ("board",))
        self.assertIn("would change:\n- record\n", receipt.render())
        self.assertIn("would post:\n- board\n", receipt.render())
        self.assertEqual(calls, [])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["otto.toml"])

    def test_dry_run_still_refuses_failed_guards(self):
        transition = self.transition(guards=(self.api.Guard("owner", lambda w, a: ["missing"]),),
                                     effects=lambda w, a: self.fail("must not plan effects"))
        receipt = self.api.run_transition(self.workspace, transition, dry_run=True)
        self.assertEqual(receipt.status, "refused")
        self.assertEqual((receipt.planned_changes, receipt.planned_posts), ((), ()))

    def test_every_effect_is_preflighted_before_any_application(self):
        def broken():
            raise OSError("cannot inspect board")

        for probe in (broken, lambda: None, lambda: 1):
            with self.subTest(probe=probe):
                transition = self.transition(effects=lambda w, a: (
                    self.effect(), self.api.Effect("board", "post", probe,
                                                   lambda: self.fail("must not post"))))
                receipt = self.api.run_transition(self.workspace, transition)
                self.assertFalse(receipt.ok)
                self.assertEqual(receipt.status, "failed")
                self.assertIn("board", receipt.errors[0])
                self.assertFalse((self.root / "record").exists())
                self.assertEqual((receipt.changed, receipt.posted), ((), ()))

    def test_invalid_or_duplicate_effects_are_refused_before_any_application(self):
        for effects in ([self.effect()], (self.effect(), object()),
                        (self.effect(), self.effect())):
            with self.subTest(effects=effects):
                receipt = self.api.run_transition(self.workspace,
                    self.transition(effects=lambda w, a: effects))
                self.assertFalse(receipt.ok)
                self.assertFalse((self.root / "record").exists())

    def test_partial_failure_keeps_truthful_receipt_and_retry_skips_completed_effect(self):
        calls = []
        fail = True

        def post():
            if fail:
                raise OSError("board offline")
            (self.root / "board").write_text("posted\n", encoding="utf-8")
            return "https://example.invalid/issue/1#comment-2"

        transition = self.transition(effects=lambda w, a: (
            self.effect(calls=calls),
            self.api.Effect("board", "post", lambda: not (self.root / "board").exists(), post),
            self.effect("last", calls=calls)))
        first = self.api.run_transition(self.workspace, transition)
        self.assertEqual(first.status, "failed")
        self.assertEqual(first.changed, ("record",))
        self.assertEqual(first.posted, ())
        self.assertIn("board offline", first.errors[0])
        self.assertFalse((self.root / "last").exists())
        fail = False
        second = self.api.run_transition(load_workspace(self.root), transition)
        self.assertEqual(second.status, "applied")
        self.assertEqual(second.skipped, ("record",))
        self.assertEqual(second.changed, ("last",))
        self.assertEqual(second.posted, ("https://example.invalid/issue/1#comment-2",))
        self.assertEqual(calls, ["record", "last"])

    def test_effect_may_report_a_race_as_noop_and_invalid_report_is_not_success(self):
        for result, ok in ((None, True), (False, False), ("", False), ([], False)):
            with self.subTest(result=result):
                transition = self.transition(effects=lambda w, a: (
                    self.api.Effect("record", "change", lambda: True, lambda: result),))
                receipt = self.api.run_transition(self.workspace, transition)
                self.assertEqual(receipt.ok, ok)
                self.assertEqual((receipt.changed, receipt.posted), ((), ()))
                if ok:
                    self.assertEqual(receipt.status, "no-op")
                    self.assertEqual(receipt.skipped, ("record",))
                else:
                    self.assertIn("record", receipt.errors[0])

    def test_registered_check_guard_runs_selected_check_and_collects_all_its_findings(self):
        seen = []

        def check(context):
            seen.append(context)
            return ["fill owner", "supply approval"]

        with patch("otto.checks.workspace_registry", return_value=(
                Check("readiness", "always", "Readiness", check),
                Check("unrelated", "always", "Unrelated", lambda c: self.fail("unselected")))):
            transition = self.transition(guards=(self.api.Guard.from_check("readiness"),))
            receipt = self.api.run_transition(self.workspace, transition)
        self.assertEqual(seen, [Context(self.root)])
        self.assertEqual(receipt.checked, ("readiness",))
        self.assertEqual(receipt.missing, ("readiness: fill owner", "readiness: supply approval"))

    def test_unknown_registered_check_and_missing_pr_context_never_silently_pass(self):
        called = []
        entry = Check("proof", "pr", "Proof", lambda c: called.append(c) or [])
        with patch("otto.checks.workspace_registry", return_value=(entry,)):
            receipt = self.api.run_transition(self.workspace, self.transition(guards=(
                self.api.Guard.from_check("absent"), self.api.Guard.from_check("proof"))))
            self.assertFalse(receipt.ok)
            self.assertIn("unknown check", receipt.missing[0])
            self.assertTrue(any("base" in item for item in receipt.missing))
            self.assertTrue(any("body" in item for item in receipt.missing))
            self.assertEqual(called, [])
            context = Context(self.root, "abc", body_file=self.root / "body.md")
            receipt = self.api.run_transition(self.workspace, self.transition(guards=(
                self.api.Guard.from_check("proof", context=lambda w, a: context),)))
        self.assertTrue(receipt.ok)
        self.assertEqual(called, [context])

    def check_workspace(self, *, status="ready", duplicate=False, target="present",
                        template=None):
        """A real legacy pack plus a declared, nonempty two-stage pipeline."""
        (self.root / "otto.toml").write_text(BASE + '''
[paths]
items = "items"
goals = "goals"
pipelines = "pipelines"
[ids.project]
policy = "slug"
source = "parent"
[ids.goal]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "project"
root = "items"
files = ["*/plan.md"]
reader = "headers"
pack = true
[[record_kinds]]
name = "goal"
root = "goals"
files = ["*.md"]
reader = "headers"
[[relation_kinds]]
name = "serves"
sources = ["project"]
targets = ["goal"]
roles = ["primary"]
''', encoding="utf-8")
        plan = self.root / "items/demo/plan.md"
        plan.parent.mkdir(parents=True, exist_ok=True)
        text = f"# Demo\n\n**Status:** {status}\n"
        if duplicate:
            text += "**Status:** done\n"
        if template is not None:
            text += f"**Template:** {template}\n"
        text += ("\n## Relationships\n\n"
                 "| Relation | Target | Role |\n"
                 "| --- | --- | --- |\n"
                 f"| serves | goal:{target} | primary |\n")
        plan.write_text(text, encoding="utf-8")
        goal = self.root / "goals/present.md"
        goal.parent.mkdir(exist_ok=True)
        goal.write_text("# Present goal\n", encoding="utf-8")
        pipeline = self.root / "pipelines/delivery.toml"
        pipeline.parent.mkdir(exist_ok=True)
        pipeline.write_text('''version = 1
id = "delivery"
[[stages]]
id = "project"
kinds = ["project"]
statuses = ["ready"]
[[stages]]
id = "goal"
kinds = ["goal"]
[[links]]
relation = "serves"
from = "project"
to = "goal"
''', encoding="utf-8")
        return load_workspace(self.root)

    def selected_check(self, workspace, name, *, dry_run=False):
        from otto.effects import record_from_template

        target = self.root / "ready.txt"
        self.assertFalse(target.exists())
        calls = []

        def effects(w, args):
            calls.append("factory")
            return (record_from_template(w.root, "ready.txt", "ready"),)

        receipt = self.api.run_transition(workspace, self.transition(
            guards=(self.api.Guard.from_check(name),), effects=effects), dry_run=dry_run)
        self.assertEqual(receipt.checked, (name,))
        return receipt, calls, target

    def assert_selected_refused(self, workspace, name, diagnostic, *, dry_run):
        receipt, calls, target = self.selected_check(workspace, name, dry_run=dry_run)
        try:
            self.assertEqual(receipt.status, "refused")
            self.assertFalse(receipt.ok)
            self.assertEqual(receipt.missing, (f"{name}: {diagnostic}",))
            self.assertEqual((receipt.changed, receipt.posted, receipt.planned_changes,
                              receipt.planned_posts, receipt.skipped, receipt.errors),
                             ((), (), (), (), (), ()))
            self.assertEqual(calls, [])
            self.assertFalse(target.exists())
        finally:
            # A fail-first mutation must not contaminate the next subtest.
            # Cleanup follows the assertion, so unexpected writes still fail.
            target.unlink(missing_ok=True)

    def assert_selected_passes(self, workspace, name, *, dry_run):
        receipt, calls, target = self.selected_check(workspace, name, dry_run=dry_run)
        self.assertTrue(receipt.ok, receipt.render())
        self.assertEqual(receipt.missing, ())
        self.assertEqual(calls, ["factory"])
        if dry_run:
            self.assertEqual(receipt.status, "dry-run")
            self.assertEqual(len(receipt.planned_changes), 1)
            self.assertEqual(receipt.changed, ())
            self.assertFalse(target.exists())
        else:
            self.assertEqual(receipt.status, "applied")
            self.assertEqual(receipt.changed, ("ready.txt",))
            self.assertEqual(target.read_text(encoding="utf-8"), "ready")
            target.unlink()

    def test_selected_checks_refuse_malformed_records_before_effects(self):
        workspace = self.check_workspace(duplicate=True)
        diagnostic = "items/demo/plan.md:4: duplicate status field"
        for name in ("pack-shape", "pipeline-conformance"):
            for dry_run in (True, False):
                with self.subTest(name=name, dry_run=dry_run):
                    self.assert_selected_refused(workspace, name, diagnostic, dry_run=dry_run)

    def test_pipeline_guard_refuses_malformed_graph_but_pack_guard_is_independent(self):
        workspace = self.check_workspace(target="missing")
        diagnostic = ("items/demo/plan.md:9: items/demo/plan.md: "
                      "serves names unknown goal:missing")
        for dry_run in (True, False):
            with self.subTest(name="pipeline-conformance", dry_run=dry_run):
                self.assert_selected_refused(workspace, "pipeline-conformance", diagnostic,
                                             dry_run=dry_run)
            with self.subTest(name="pack-shape", dry_run=dry_run):
                self.assert_selected_passes(workspace, "pack-shape", dry_run=dry_run)

    def test_selected_checks_pass_valid_inputs_and_run_their_own_validation(self):
        workspace = self.check_workspace()
        for name in ("pack-shape", "pipeline-conformance"):
            for dry_run in (True, False):
                with self.subTest(name=name, dry_run=dry_run):
                    self.assert_selected_passes(workspace, name, dry_run=dry_run)
        workspace = self.check_workspace(status="done")
        self.assert_selected_refused(
            workspace, "pipeline-conformance",
            "items/demo/plan.md:3: pipeline delivery: project:demo status 'done' "
            "is not allowed in stage project", dry_run=False)
        workspace = self.check_workspace(template="nonexistent")
        receipt, calls, target = self.selected_check(workspace, "pack-shape")
        self.assertEqual(receipt.status, "refused")
        self.assertTrue(any("unknown project template 'nonexistent'" in item
                            for item in receipt.missing), receipt.render())
        self.assertEqual(calls, [])
        self.assertFalse(target.exists())

    def test_unrelated_selected_check_remains_independent_of_malformed_records(self):
        workspace = self.check_workspace(duplicate=True)
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                self.assert_selected_passes(workspace, "markdown-links", dry_run=dry_run)

    def test_full_check_retains_one_shared_prerequisite_diagnostic(self):
        from otto import checks

        for kwargs, diagnostic in (
            ({"duplicate": True}, "items/demo/plan.md:4: duplicate status field"),
            ({"target": "missing"}, "items/demo/plan.md:9: items/demo/plan.md: "
             "serves names unknown goal:missing"),
        ):
            with self.subTest(kwargs=kwargs):
                workspace = self.check_workspace(**kwargs)
                output = io.StringIO()
                with redirect_stdout(output):
                    result = checks.run_registry(Context(self.root),
                                                 checks.workspace_registry(workspace),
                                                 ordered=True)
                self.assertEqual(result, 1)
                lines = output.getvalue().splitlines()
                shared = [line for line in lines if line.startswith((
                    "ERROR pack-shape:", "ERROR relationship-validity:",
                    "ERROR pipeline-conformance:"))]
                self.assertEqual(shared, [f"ERROR relationship-validity: {diagnostic}"])

    def test_constructor_contracts_reject_ambiguous_names_and_callbacks(self):
        guard = self.api.Guard("ready", lambda w, a: [])
        effect = self.effect()
        transition = self.transition(guards=(guard,))
        invalid = (
            lambda: replace(guard, name=""), lambda: replace(guard, name="two names"),
            lambda: replace(guard, run=None), lambda: replace(effect, name="bad\nname"),
            lambda: replace(effect, kind="shell"), lambda: replace(effect, needed=None),
            lambda: replace(effect, apply=None), lambda: replace(transition, name=""),
            lambda: replace(transition, description=""),
            lambda: replace(transition, description="two\nlines"),
            lambda: replace(transition, guards=[guard]),
            lambda: replace(transition, guards=(guard, guard)),
            lambda: replace(transition, effects=None),
            lambda: replace(transition, arguments="schema"),
        )
        for build in invalid:
            with self.subTest(build=build), self.assertRaises(ValueError):
                build()

    def test_runner_returns_receipt_without_printing(self):
        output = io.StringIO()
        with redirect_stdout(output):
            receipt = self.api.run_transition(self.workspace, self.transition())
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(receipt.status, "no-op")


    def agent_test_case(self, *, covers="otto.toml"):
        case = self.root / "agent-tests/cases/example-case.md"
        case.parent.mkdir(parents=True)
        case.write_text(
            "---\nid: example-case\nrole: worker\nhost: chatgpt-web\n"
            f"covers: {covers}\n---\n# Example case\n\n"
            "## Given\nRead the workspace.\n\n"
            "## Expect\n- Report findings.\n\n"
            "## Must not\n- Make changes.\n", encoding="utf-8")
        return load_workspace(self.root)

    def test_automatic_agent_tests_guard_passes_valid_case(self):
        from otto.packs.guidance import agent_tests

        workspace = self.agent_test_case()
        self.assertEqual(agent_tests.validate(self.root), [])
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                self.assert_selected_passes(workspace, "agent-tests", dry_run=dry_run)

    def test_automatic_agent_tests_guard_surfaces_real_validator_errors(self):
        from otto.packs.guidance import agent_tests

        workspace = self.agent_test_case(covers="absent.md")
        runs = self.root / "agent-tests/runs"
        runs.mkdir()
        (runs / "invalid.md").write_text("# Invalid run\n", encoding="utf-8")
        expected = [
            "agent-tests/cases/example-case.md: covered file does not exist: absent.md",
            "agent-tests/runs/invalid.md: a run sheet is named YYYY-MM-DD-<subject>.md",
        ]
        self.assertEqual(agent_tests.validate(self.root), expected)
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                receipt, calls, target = self.selected_check(
                    workspace, "agent-tests", dry_run=dry_run)
                try:
                    self.assertFalse(receipt.ok)
                    self.assertEqual(receipt.status, "refused")
                    self.assertEqual(receipt.missing,
                                     tuple(f"agent-tests: {error}" for error in expected))
                    self.assertEqual((receipt.changed, receipt.posted,
                                      receipt.planned_changes, receipt.planned_posts),
                                     ((), (), (), ()))
                    self.assertEqual(calls, [])
                    self.assertFalse(target.exists())
                finally:
                    target.unlink(missing_ok=True)

    def test_agent_tests_guard_is_unknown_without_opt_in_or_registration(self):
        receipt = self.api.run_transition(self.workspace, self.transition(
            guards=(self.api.Guard.from_check("agent-tests"),),
            effects=lambda w, a: self.fail("must not construct effects")))
        self.assertEqual(receipt.status, "refused")
        self.assertEqual(receipt.missing, ("agent-tests: unknown check 'agent-tests'",))


if __name__ == "__main__":
    unittest.main()
