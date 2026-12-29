"""P1-7: the executable-prose floor.

Every ``otto ...`` code span in the shipped ``guidance/``, ``templates/`` and the
CLI epilog must resolve against the live argparse tree. The green case is the
shipped tree; the red cases prove the detector refuses a dead verb and a dead
flag rather than passing anything it cannot resolve.
"""
import unittest
from pathlib import Path
import json
import tempfile

from otto import checks
from otto.bootstrap import command_tree, workspace_registry
from otto.templates import PACKAGE_ROOT
from tests.dev_candidate import load_candidate_dev


class CommandDriftTests(unittest.TestCase):
    """One document's code spans against the live parser."""

    @classmethod
    def setUpClass(cls):
        parser = command_tree._parser()
        cls.verbs = checks._subcommands(parser)
        cls.global_options = checks._options(parser)
        assert cls.verbs, "the live parser must expose top-level verbs"

    def drift(self, text):
        return checks.command_drift(text, "doc.md", verbs=self.verbs,
                                    global_options=self.global_options)

    def test_a_live_verb_and_its_own_flag_are_green(self):
        self.assertEqual(self.drift("Run `otto check --base main`."), [])

    def test_a_nested_subcommand_flag_is_not_a_dead_flag(self):
        self.assertEqual(self.drift(
            "Run `otto transition release-finalize --release release:$release --base BASE`."), [])

    def test_a_passthrough_remainder_accepts_a_trailing_flag(self):
        self.assertEqual(self.drift("Run `otto board read --repo a/b --issue 1 --tail 5`."), [])

    def test_a_placeholder_verb_is_not_a_command(self):
        self.assertEqual(self.drift("Every `otto <verb> --flag` line is checked."), [])

    def test_a_dead_verb_is_refused_by_name(self):
        findings = self.drift("Run `otto frobnicate` for zero-token actionability.")
        self.assertEqual(len(findings), 1)
        self.assertIn("frobnicate", findings[0])
        self.assertIn("no top-level verb", findings[0])

    def test_a_dead_flag_is_refused_by_name(self):
        findings = self.drift("Run `otto check --frobnicate`.")
        self.assertEqual(len(findings), 1)
        self.assertIn("--frobnicate", findings[0])
        self.assertIn("no flag", findings[0])

    def test_a_dead_verb_reports_its_line(self):
        findings = self.drift("line one\n\nRun `otto frobnicate`.")
        self.assertEqual(len(findings), 1)
        self.assertIn("doc.md:3:", findings[0])


class ShippedProseTests(unittest.TestCase):
    """The shipped tree itself is the green case."""

    def test_the_shipped_prose_resolves_against_the_live_parser(self):
        self.assertEqual(checks.prose_floor(checks.Context(Path.cwd()), command_tree._parser()), [])

    def test_the_registry_runs_the_executable_prose_check(self):
        self.assertIn("executable-prose",
                      {entry.id for entry in _dev_registry()})

    def test_the_operating_contract_names_no_dead_command(self):
        contract = PACKAGE_ROOT / "guidance" / "operating-contract.md"
        parser = command_tree._parser()
        self.assertEqual(checks.command_drift(contract.read_text(encoding="utf-8"),
                                              contract.as_posix(),
                                              verbs=checks._subcommands(parser),
                                              global_options=checks._options(parser)), [])


class CoverageFloorTests(unittest.TestCase):
    """The P1-7 coverage ratchet refuses a regression and a new gap."""

    def tree(self, workstreams, cases, manifest):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "guidance" / "workstreams").mkdir(parents=True)
        (root / "dev" / "agent-tests" / "cases").mkdir(parents=True)
        for name in workstreams:
            (root / "guidance" / "workstreams" / name).write_text("# x\n", encoding="utf-8")
        for name, covers in cases.items():
            body = "---\ncovers:\n" + "".join(f"  - {c}\n" for c in covers) + "---\n# c\n"
            (root / "dev" / "agent-tests" / "cases" / name).write_text(body, encoding="utf-8")
        if manifest is not None:
            (root / "dev" / "agent-tests" / "coverage-floor.json").write_text(
                json.dumps(manifest), encoding="utf-8")
        return root

    def test_a_covered_workstream_that_loses_its_case_is_refused(self):
        root = self.tree(
            ["a.md", "b.md"], {"c.md": ["agent/shared/workstreams/a.md"]},
            {"tested_workstreams": ["a.md", "b.md"], "allowed_untested": []})
        findings = checks.coverage_floor_findings(root)
        self.assertEqual(len(findings), 1)
        self.assertIn("b.md", findings[0])
        self.assertIn("lost its covering case", findings[0])

    def test_a_new_workstream_with_no_case_is_refused(self):
        root = self.tree(
            ["a.md", "b.md", "new.md"],
            {"c.md": ["otto:workstreams/a"]},
            {"tested_workstreams": ["a.md"], "allowed_untested": ["b.md"]})
        findings = checks.coverage_floor_findings(root)
        self.assertEqual(len(findings), 1)
        self.assertIn("new.md", findings[0])
        self.assertIn("has no covering case", findings[0])

    def test_a_tree_at_its_floor_is_green(self):
        root = self.tree(
            ["a.md", "b.md"], {"c.md": ["otto:workstreams/a"]},
            {"tested_workstreams": ["a.md"], "allowed_untested": ["b.md"]})
        self.assertEqual(checks.coverage_floor_findings(root), [])

    def test_a_missing_manifest_is_not_a_finding(self):
        root = self.tree(["a.md"], {"c.md": ["otto:workstreams/a"]}, None)
        self.assertEqual(checks.coverage_floor_findings(root), [])

    def test_the_shipped_floor_passes(self):
        self.assertEqual(checks.coverage_floor_findings(PACKAGE_ROOT), [])

    def test_the_registry_runs_the_coverage_floor(self):
        self.assertIn("agent-test-coverage-floor",
                      {entry.id for entry in _dev_registry()})


def _dev_registry():
    workspace = load_candidate_dev()
    return workspace_registry.workspace_registry(workspace, listing=True)


if __name__ == "__main__":
    unittest.main()
