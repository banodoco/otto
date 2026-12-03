"""TP-2: new workspaces and the live, adapter-free README view."""
from contextlib import redirect_stderr, redirect_stdout
import io
import re
from pathlib import Path
import shutil
import tempfile
import unittest

from skills.empty_package import empty_package

from otto import __version__
from otto.cli import main
from otto.config import load_workspace
from otto.records import load_records
from otto.templates import PACKAGE_ROOT


class StarterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.outer = Path(temporary.name).resolve()
        self.root = self.outer / "My Workspace"

    def run_otto(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(list(args))
        return status, out.getvalue(), err.getvalue()

    def command(self, *args):
        return self.run_otto("--root", str(self.root), *args)

    def new(self, *args):
        # --root deliberately points to an unrelated non-workspace. new
        # must not load it, or a checkout-relative starter.
        result = self.run_otto("--root", str(self.outer), "new", str(self.root), *args)
        self.assertEqual(result[0], 0, result)

    def project(self, name, status, decisions):
        pack = self.root / "projects" / name
        shutil.copytree(self.root / "projects/templates/project", pack)
        plan = pack / "plan.md"
        plan.write_text(plan.read_text(encoding="utf-8").replace(
            "# Project name", "# " + name).replace(
                "**Status:** queued", "**Status:** " + status), encoding="utf-8")
        inputs = pack / "inputs.md"
        text = inputs.read_text(encoding="utf-8")
        start = text.index("## Owner decisions")
        end = text.index("## Source identities", start)
        inputs.write_text(text[:start] + "## Owner decisions\n\n" + decisions +
                          "\n\n" + text[end:], encoding="utf-8")
        return inputs

    def now(self):
        text = (self.root / "README.md").read_text(encoding="utf-8")
        before, tail = text.split("<!-- block:now:start -->", 1)
        body, after = tail.split("<!-- block:now:end -->", 1)
        return body, before, after

    def test_new_copies_resources_and_records_version_without_checkout(self):
        self.new()
        workspace = load_workspace(self.root)
        self.assertEqual(workspace.name, "my-workspace")
        self.assertEqual(workspace.skill_namespace, "my-workspace-")
        self.assertIsNone(workspace.config.adapters)
        self.assertEqual({record.ref.kind for record in load_records(workspace).records},
                         {"vision"})
        self.assertEqual((self.root / "otto-version.txt").read_text(encoding="utf-8"),
                         __version__ + "\n")
        config_lines = (self.root / "otto.toml").read_text(encoding="utf-8").splitlines()
        self.assertTrue(20 <= len(config_lines) <= 30, config_lines)
        for path in ("README.md", "vision.md", "gaps/templates/gap.md",
                     "projects/README.md", "agent/start.md", ".gitignore"):
            self.assertTrue((self.root / path).is_file(), path)
        for name in ("plan.md", "inputs.md", "tasks.md"):
            self.assertEqual(
                (self.root / "projects/templates/project" / name).read_bytes(),
                (PACKAGE_ROOT / "templates/project" / name).read_bytes())
        self.assertEqual(self.command("check"), (0, "", ""))
        result = self.command("skills", "build")
        self.assertEqual(result[0], 0, result)
        self.assertTrue((self.root / ".generated/skills/my-workspace-start/SKILL.md").is_file())
        body, _, _ = self.now()
        self.assertIn("### Active projects\n\nNone.", body)
        self.assertIn("### Open decisions\n\nNone.", body)

    def test_new_workspace_build_exposes_stand_up_skill(self):
        self.new()
        result = self.command("skills", "build")
        self.assertEqual(result[0], 0, result)
        output = self.root / ".generated/skills"
        self.assertTrue((output / "my-workspace-start/SKILL.md").is_file())
        stand_up = output / "my-workspace-stand-up/SKILL.md"
        self.assertTrue(stand_up.is_file(), "new workspace must expose the stand-up skill")
        self.assertIn("name: my-workspace-stand-up", stand_up.read_text(encoding="utf-8"))
        self.assertEqual(self.command("check"), (0, "", ""))

    def test_shared_glossary_defines_each_task_and_communication_term_once(self):
        glossary = (PACKAGE_ROOT / "guidance/glossary.md").read_text(encoding="utf-8")
        for term in ("task", "card", "round", "issue", "board"):
            with self.subTest(term=term):
                self.assertEqual(len(re.findall(r"^\*\*" + term + r":\*\* ", glossary, re.M)), 1)

    def test_explicit_name_and_existing_destination_refusal(self):
        self.new("--name", "team-notes")
        self.assertEqual(load_workspace(self.root).name, "team-notes")
        sentinel = self.root / "keep.txt"
        sentinel.write_text("unchanged", encoding="utf-8")
        result = self.run_otto("new", str(self.root), "--name", "other")
        self.assertEqual(result[0], 1, result)
        self.assertIn("destination already exists", result[2])
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "unchanged")
        self.assertEqual(load_workspace(self.root).name, "team-notes")

    def test_invalid_name_does_not_create_destination(self):
        result = self.run_otto("new", str(self.root), "--name", 'Bad"\nname')
        self.assertEqual(result[0], 1, result)
        self.assertIn("lowercase kebab-case", result[2])
        self.assertFalse(self.root.exists())

    def test_decision_resolution_refreshes_only_now_region(self):
        self.new()
        readme = self.root / "README.md"
        text = readme.read_text(encoding="utf-8")
        readme.write_text(text.replace("## Direction", "## Direction\n\nMy own direction.")
                          + "\nA personal note after the generated region.\n", encoding="utf-8")
        inputs = self.project("alpha", "active",
                              "- [ ] Choose a direction\n"
                              "- [ ] Retain this question\n"
                              "- [x] Old decision\n"
                              "~~~md\n- [ ] Example, not a decision\n~~~\n"
                              "  - [ ] Nested task, not a decision")
        self.project("beta", "queued", "- [ ] Choose a date")
        before = self.now()[1:]
        stale = self.command("check")
        self.assertEqual(stale[0], 1, stale)
        self.assertIn("ERROR generated-views:", stale[1])
        self.assertEqual(self.command("views", "generate"), (0, "README.md\n", ""))
        body, *outside = self.now()
        self.assertEqual(tuple(outside), before)
        self.assertIn("- [alpha](projects/alpha/plan.md)", body)
        self.assertNotIn("(projects/beta/plan.md)", body)
        self.assertIn("[alpha](projects/alpha/inputs.md#owner-decisions): Choose a direction", body)
        self.assertIn("Retain this question", body)
        self.assertIn("[beta](projects/beta/inputs.md#owner-decisions): Choose a date", body)
        for absent in ("Old decision", "Example, not a decision", "Nested task, not a decision"):
            self.assertNotIn(absent, body)
        self.assertEqual(self.command("check"), (0, "", ""))

        inputs.write_text(inputs.read_text(encoding="utf-8").replace(
            "- [ ] Choose a direction", "- [x] Choose a direction — approved on 2026-11-30"),
            encoding="utf-8")
        old_readme = readme.read_bytes()
        stale = self.command("check")
        self.assertEqual(stale[0], 1, stale)
        self.assertIn("ERROR generated-views:", stale[1])
        self.assertEqual(readme.read_bytes(), old_readme, "check must not rewrite the README")
        self.assertEqual(self.command("views", "generate"), (0, "README.md\n", ""))
        body, *outside = self.now()
        self.assertNotIn("Choose a direction", body)
        self.assertIn("Retain this question", body)
        self.assertIn("Choose a date", body)
        self.assertIn("[alpha](projects/alpha/plan.md)", body)
        self.assertEqual(tuple(outside), before)
        self.assertEqual(self.command("views", "generate"), (0, "", ""))
        self.assertEqual(self.command("check"), (0, "", ""))

    def test_malformed_now_marker_reports_error_without_rewrite(self):
        self.new()
        readme = self.root / "README.md"
        text = readme.read_text(encoding="utf-8").replace("<!-- block:now:end -->", "")
        readme.write_text(text, encoding="utf-8")
        result = self.command("views", "generate")
        self.assertEqual(result[0], 1, result)
        self.assertIn("block:now", result[2])
        self.assertEqual(readme.read_text(encoding="utf-8"), text)

    def test_plain_readme_in_existing_workspace_is_not_a_view(self):
        empty_package(self)
        self.root.mkdir()
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "old"\nskill_namespace = "old-"\n',
            encoding="utf-8")
        readme = self.root / "README.md"
        readme.write_text("# My own README\n\nNo generated block.\n", encoding="utf-8")
        self.assertEqual(self.command("views", "generate"), (0, "", ""))
        self.assertEqual(self.command("check"), (0, "", ""))
        self.assertEqual(readme.read_text(encoding="utf-8"),
                         "# My own README\n\nNo generated block.\n")


if __name__ == "__main__":
    unittest.main()
