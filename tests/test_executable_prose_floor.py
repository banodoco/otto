"""P1-7: the executable-prose floor.

Every ``otto ...`` code span in the shipped ``guidance/``, ``templates/`` and the
CLI epilog must resolve against the live argparse tree. The green case is the
shipped tree; the red cases prove the detector refuses a dead verb and a dead
flag rather than passing anything it cannot resolve.
"""
import unittest
from pathlib import Path

from otto import checks
from otto.templates import PACKAGE_ROOT


class CommandDriftTests(unittest.TestCase):
    """One document's code spans against the live parser."""

    @classmethod
    def setUpClass(cls):
        parser = checks._otto_parser()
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
        self.assertEqual(checks.prose_floor(checks.Context(Path.cwd())), [])

    def test_the_registry_runs_the_executable_prose_check(self):
        self.assertIn("executable-prose",
                      {entry.id for entry in _dev_registry()})

    def test_the_operating_contract_names_no_dead_command(self):
        contract = PACKAGE_ROOT / "guidance" / "operating-contract.md"
        parser = checks._otto_parser()
        self.assertEqual(checks.command_drift(contract.read_text(encoding="utf-8"),
                                              contract.as_posix(),
                                              verbs=checks._subcommands(parser),
                                              global_options=checks._options(parser)), [])


def _dev_registry():
    from otto.config import load_workspace
    workspace = load_workspace(Path("dev"))
    return checks.workspace_registry(workspace, listing=True)


if __name__ == "__main__":
    unittest.main()
