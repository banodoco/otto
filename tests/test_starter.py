"""TP-2: new workspaces and the live, adapter-free README view."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import re
from pathlib import Path
import tempfile
import unittest

from skills.empty_package import empty_package

from otto import __version__
from otto.cli import main
from otto.config import load_workspace
from otto.records import load_records
from otto.templates import (PACKAGE_ROOT, create_project, organisation_selection,
                            project_template_files, starter_files, vision_summary_view,
                            workspace_files)
from otto import views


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
        pack = create_project(load_workspace(self.root), name)
        plan = pack / "plan.md"
        plan.write_text(plan.read_text(encoding="utf-8").replace(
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
        self.new("--template", "projects")
        workspace = load_workspace(self.root)
        self.assertEqual(workspace.config.organisation, organisation_selection("projects"))
        self.assertEqual(workspace.name, "my-workspace")
        self.assertEqual(workspace.skill_namespace, "my-workspace-")
        self.assertIsNone(workspace.config.adapters)
        self.assertEqual({record.ref.kind for record in load_records(workspace).records},
                         {"vision"})
        self.assertEqual((self.root / "otto-version.txt").read_text(encoding="utf-8"),
                         __version__ + "\n")
        config = (self.root / "otto.toml").read_text(encoding="utf-8")
        config_lines = config.partition("[organisation]")[0].rstrip().splitlines()
        self.assertTrue(20 <= len(config_lines) <= 30, config_lines)
        for path in ("README.md", "vision.md", "gaps/templates/gap.md",
                     "projects/README.md", "agent/start.md", ".gitignore"):
            self.assertTrue((self.root / path).is_file(), path)
        self.assertFalse((self.root / "projects/templates").exists())
        pack = project_template_files(workspace)
        provenance = pack["inputs.md"].decode("utf-8")
        for name in ("plan.md", "inputs.md", "tasks.md"):
            source = (PACKAGE_ROOT / "templates/project" / name).read_text(encoding="utf-8")
            digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
            self.assertIn(f"Otto package: templates/project/{name}; UTF-8 text sha256 {digest}",
                          provenance)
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
        self.new("--template", "projects")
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
        self.new("--template", "projects")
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

    def test_new_workspace_ships_the_inert_allocation_example(self):
        from otto.templates import ALLOCATION_EXAMPLE, allocation_example
        self.new("--template", "projects")
        example = self.root / ALLOCATION_EXAMPLE
        self.assertTrue(example.is_file())
        self.assertEqual(example.read_bytes(), allocation_example())
        # Inert: Otto only ever loads `model-allocation.yaml`, so a fresh
        # workspace activates nothing, and the neutral example names no
        # Codex-first rail that would enrol it in Otto Dev's policy.
        self.assertFalse((self.root / "model-allocation.yaml").exists())
        self.assertNotIn(b"codex-astra", example.read_bytes())
        self.assertIn(ALLOCATION_EXAMPLE, starter_files())
        self.assertEqual(self.command("check"), (0, "", ""))


    def write_selected_starter(self, *, vision=True):
        self.root.mkdir()
        selection = organisation_selection("projects")
        for relative, content in workspace_files(selection, vision=vision).items():
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        (self.root / "otto-version.txt").write_text(__version__ + "\n", encoding="utf-8")
        # Match the existing new-workspace prerequisites, without using the
        # shared CLI setup function reserved to F-3.
        views.sync(self.root, vision_summary_view(load_workspace(self.root)))
        self.assertEqual(self.command("views", "generate")[0], 0)
        result = self.command("skills", "build")
        self.assertEqual(result[0], 0, result)

    def test_selected_vision_scaffold_and_summary(self):
        self.write_selected_starter()
        workspace = load_workspace(self.root)
        self.assertEqual({kind.name for kind in workspace.record_kinds},
                         {"vision", "pillar", "principle", "gap", "project"})
        self.assertTrue((self.root / "vision/templates/subject.md").is_file())
        self.assertTrue((self.root / "vision/templates/aspiration.md").is_file())
        self.assertEqual(len(vision_summary_view(workspace)), 1)
        views.sync(self.root, vision_summary_view(workspace))
        self.assertEqual(self.command("views", "generate")[0], 0)
        self.assertEqual(self.command("check"), (0, "", ""))

        subject = self.root / "vision/pillars/quality.md"
        subject.write_text("# Quality\n\n## Statement\n\nMake work dependable.\n\n"
                           "## Explanation\n\nPreserve evidence.\n\n## Aspirations\n\n"
                           "### Reliable output\n\nIt stays available.\n", encoding="utf-8")
        principle = self.root / "vision/principles/control.md"
        principle.write_text("# Control\n\n## Statement\n\nKeep decisions explicit.\n\n"
                             "## Explanation\n\nPreserve ownership.\n\n## Aspirations\n\n"
                             "### Clear choices\n\nKeep decisions findable.\n", encoding="utf-8")
        gap = self.root / "gaps/output.md"
        gap.write_text("# Output gap\n\n**Status:** open\n\n"
                       "**Primary aspiration:** [Reliable output](../vision/pillars/quality.md#reliable-output)\n\n"
                       "## Relationships\n\n| Relation | Target | Role |\n| --- | --- | --- |\n"
                       "| gap-pillar | pillar:quality | primary |\n", encoding="utf-8")
        declared = vision_summary_view(load_workspace(self.root))
        self.assertTrue(views.check_registered(load_workspace(self.root), declared, []))
        authored = {path: path.read_bytes() for path in (subject, principle, gap)}
        self.assertEqual(views.sync(self.root, declared), ["vision/summary.md"])
        summary = (self.root / "vision/summary.md").read_text(encoding="utf-8")
        self.assertIn("[Quality](pillars/quality.md) — Make work dependable.", summary)
        self.assertIn("[Reliable output](pillars/quality.md#reliable-output)", summary)
        self.assertIn("[Control](principles/control.md)", summary)
        self.assertIn("[Output gap](../gaps/output.md) — open; primary: [Quality]", summary)
        self.assertEqual(views.check_registered(load_workspace(self.root), declared, []), [])
        self.assertEqual(views.sync(self.root, declared), [])
        self.assertEqual({path: path.read_bytes() for path in authored}, authored)
        self.assertEqual(self.command("check"), (0, "", ""))

    def test_selected_vision_off_preserves_other_scaffolds(self):
        self.write_selected_starter(vision=False)
        workspace = load_workspace(self.root)
        self.assertEqual({kind.name for kind in workspace.record_kinds}, {"gap", "project"})
        self.assertEqual(vision_summary_view(workspace), ())
        self.assertFalse((self.root / "vision.md").exists())
        self.assertFalse((self.root / "vision").exists())
        self.assertFalse(workspace.relation_kinds)
        self.assertTrue((self.root / "gaps/templates/gap.md").is_file())
        self.assertTrue((self.root / ".github/ISSUE_TEMPLATE/intake.md").is_file())
        self.assertTrue((self.root / "agent-tests/cases/start-here.md").is_file())
        self.assertNotIn("vision.md", (self.root / "README.md").read_text(encoding="utf-8"))
        self.assertNotIn("vision.md", (self.root / "agent/start.md").read_text(encoding="utf-8"))
        self.assertFalse((self.root / "releases").exists())
        self.assertFalse((self.root / ".github/workflows").exists())
        self.assertEqual(self.command("views", "generate")[0], 0)
        self.assertEqual(self.command("check"), (0, "", ""))
        self.assertFalse((self.root / "vision").exists())
        with self.assertRaisesRegex(ValueError, "boolean"):
            starter_files(vision="off")


if __name__ == "__main__":
    unittest.main()
