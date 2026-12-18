"""P0 proliferation: the software organisation template installs, inherits and upgrades.

The three blocking fixes this file proves:

1. the ``software`` bundle is registered so ``otto new --template software``
   and ``otto upgrade`` resolve it;
2. selecting it composes its declared operating model (release/lane record
   kinds, the has-lane/includes-project relations, the standard/loop project
   bindings and the inherited guidance references) instead of an empty
   skeleton;
3. ``otto upgrade`` previews the explicit SHA and heading diffs of every
   changed inherited ``guidance/`` or ``templates/`` document, and never
   silently rewrites one.
"""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import hashlib
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch
from otto import cli, delivery_guards, templates
from otto.config import load_workspace

PLAN = "guidance/workstreams/plan.md"
ITERATE = "guidance/workstreams/iterate.md"
DELIVERY_PIPELINE = "templates/delivery/delivery.toml"
WORKSPACE_PIPELINE = "pipelines/delivery.toml"
DISPATCH_TRANSITION = "templates/dispatch/project-ready.toml"
PINNED = "The agreed plan is testable and sufficiently decomposed"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SoftwareOrganisationTests(unittest.TestCase):
    def command(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(map(str, args)))
        self.assertEqual(code, status, (args, err.getvalue(), out.getvalue()[:800]))
        return err.getvalue() or out.getvalue()

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()
        # A disposable, byte-identical package the tests may modify to model a
        # pin bump without touching the checkout under test.
        self.assets = self.outer / "assets"
        for folder in ("templates", "guidance", "docs"):
            shutil.copytree(templates.PACKAGE_ROOT / folder, self.assets / folder)
        # The authored package root, used as the independently authenticated
        # "before"; its parent holds templates/, guidance/ and docs/.
        self.authored = templates.PACKAGE_ROOT
        self.previous = Path(templates.__file__).resolve().parent

    def workspace(self, name="work"):
        repo = self.outer / name
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        root = repo / "workspace"
        self.command("new", root, "--template", "software")
        return root

    def snapshot(self, root):
        return {path.relative_to(root).as_posix(): path.read_bytes()
                for path in root.rglob("*") if path.is_file() and not path.is_symlink()}

    def test_catalogue_registers_software_and_resolves_it(self):
        self.assertIn("software", templates.ORGANISATION_CATALOGUE)
        # It ships beside the Foundation entry without changing it.
        self.assertEqual(sorted(templates.ORGANISATION_CATALOGUE), ["hub", "projects", "software"])
        selection = templates.organisation_selection("software")
        self.assertEqual(selection.version, "1")
        self.assertRegex(selection.sha256, "^[0-9a-f]{64}$")
        error = self.command("new", self.outer / "ghost", "--template", "absent", status=1)
        self.assertIn("software", error)

    def test_new_software_workspace_passes_check_and_inherits_its_model(self):
        root = self.workspace()
        self.command("--root", root, "check")
        workspace = load_workspace(root)
        self.assertEqual(workspace.config.organisation,
                         templates.organisation_selection("software"))

        # The declared operating model is written, never dropped to a skeleton.
        kinds = {kind.name for kind in workspace.record_kinds}
        self.assertLessEqual({"vision", "gap", "project", "release", "lane"}, kinds)
        relations = {rule["name"] for rule in workspace.relation_kinds}
        self.assertLessEqual({"gap-pillar", "has-lane", "includes-project"}, relations)

        # The canonical delivery pipeline is copied from the package.
        pipeline = root / "pipelines/delivery.toml"
        self.assertEqual(tomllib.loads(pipeline.read_text()),
                         tomllib.loads((templates.PACKAGE_ROOT / DELIVERY_PIPELINE).read_text()))

        # Every project binding and guidance reference resolves from the package.
        inventory = templates.discover_templates(workspace)
        for name, workstream in (("standard", PLAN), ("loop", ITERATE)):
            manifest = inventory[name]
            self.assertEqual(manifest.owner, templates.PACKAGE_ROOT.resolve())
            self.assertEqual(manifest.workstream.relative_to(manifest.owner).as_posix(), workstream)
        for canonical in ("otto:workstreams/plan", "otto:workstreams/iterate"):
            self.assertIn(canonical, self.command("--root", root, "guidance", "show", canonical))
        self.command("--root", root, "skills", "build")
        self.command("--root", root, "check")

    def test_bundle_ships_the_packaged_operating_procedures(self):
        bundle = templates.organisation_bundle("software")
        expected = {
            PLAN, ITERATE, "guidance/settings.md", "guidance/operating-contract.md",
            DELIVERY_PIPELINE, "templates/delivery/declarations.toml",
            DISPATCH_TRANSITION, "templates/contribution/README.md",
        }
        self.assertLessEqual(expected, set(bundle.resources))
        self.assertLessEqual(expected, set(bundle.contents))
        for relative in expected:
            self.assertRegex(bundle.resources[relative], "^[0-9a-f]{64}$")
            self.assertEqual(bundle.contents[relative],
                             (templates.PACKAGE_ROOT / relative).read_text(encoding="utf-8"))
        # A missing declared document is refused rather than silently skipped.
        broken = replace(templates._SOFTWARE_V1, documents=("templates/absent/*.md",))
        with patch.object(templates, "ORGANISATION_CATALOGUE", {"software": broken}):
            with self.assertRaises(ValueError) as caught:
                templates.organisation_bundle("software")
        self.assertIn("declares no document", str(caught.exception))

    def test_upgrade_preview_reports_changed_inherited_procedure_digests(self):
        with patch.object(templates, "PACKAGE_ROOT", self.assets), \
                patch.object(cli, "PACKAGE_ROOT", self.assets), \
                patch.object(delivery_guards, "PACKAGE_ROOT", self.assets):
            root = self.workspace("upgrade")
            self.command("--root", root, "check")
            project = templates.create_project(load_workspace(root), "held")
            held = project.relative_to(root).as_posix()
            (project / "inputs.md").write_text((project / "inputs.md").read_text()
                                               + "\nDecision D1 permits the pin update only.\n")
            declaration = root / "otto.toml"
            text = declaration.read_text()
            if "[otto]" not in text:
                text += '\n[otto]\ncommit = "' + "1" * 40 + '"\n'
            declaration.write_text(text)
            original = self.snapshot(root)

            # A same-version, procedure-only change: no workspace file moves.
            plan = self.assets / PLAN
            self.assertIn(PINNED, plan.read_text())
            plan.write_text(plan.read_text().replace(
                PINNED, "Reconfirm the current owner, then: the agreed plan is testable and"))
            # The pipeline ships as a workspace copy, so a package change is
            # both inherited and copied: reordering its links is enough to
            # contradict the copy the workspace selected.
            pipeline = self.assets / DELIVERY_PIPELINE
            text = pipeline.read_text(encoding="utf-8")
            links = [block for block in text.split("[[links]]") if block.strip()]
            self.assertEqual(len(links), 3)
            pipeline.write_text("[[links]]".join([links[0], links[2], links[1]]))

            preview = json.loads(self.command(
                "--root", root, "upgrade", "--owner", f"{held}/plan.md",
                "--intake", f"{held}/inputs.md", "--authority", "inputs.md#D1",
                "--previous-package", self.previous, "--preview"))
            self.assertEqual(self.snapshot(root), original)  # nothing is auto-merged
            self.assertEqual([effect["path"] for effect in preview["effects"]],
                             [declaration.relative_to(root.parent).as_posix()])
            context = preview["context"]

            changed = {change["key"]: change for change in context["changes"]
                       if change["section"] == "resources"}
            self.assertEqual(set(changed), {PLAN, DELIVERY_PIPELINE})
            guidance = changed[PLAN]
            self.assertTrue(guidance["inherited"])
            self.assertTrue(guidance["requires_resolution"])
            self.assertEqual(guidance["before_sha256"], digest(self.authored / PLAN))
            self.assertEqual(guidance["after_sha256"], digest(self.assets / PLAN))
            self.assertNotEqual(guidance["before_sha256"], guidance["after_sha256"])
            self.assertIn("Reconfirm the current owner", "".join(guidance["diff"]))
            self.assertEqual([entry["heading"] for entry in guidance["headings"]], ["Completion"])
            self.assertEqual(guidance["headings"][0]["status"], "changed")
            self.assertEqual(guidance["headings"][0]["before_sha256"],
                             digest_of_section(self.authored / PLAN, "Completion"))
            self.assertIn("inherited procedure", guidance["summary"])
            self.assertIn("resolve it explicitly", guidance["summary"])

            # The pipeline is an inherited procedure too; a non-Markdown
            # resource authenticates its digests with an empty heading set.
            delivery = changed[DELIVERY_PIPELINE]
            self.assertTrue(delivery["inherited"] and delivery["requires_resolution"])
            self.assertNotEqual(delivery["before_sha256"], delivery["after_sha256"])
            self.assertEqual(delivery["headings"], [])

            # The human preview lists every inherited procedure a pin bump would
            # change, and demands an explicit decision for each.
            self.assertEqual(len(context["inherited_changes"]), 2)
            self.assertTrue(any(PLAN in line for line in context["inherited_changes"]))
            self.assertTrue(any(DELIVERY_PIPELINE in line for line in context["inherited_changes"]))

            # Explicit resolution: only the declaration moves. Inherited
            # documents are never written into the workspace, and the copied
            # pipeline keeps its own bytes until a human reconciles it.
            self.command("--root", root, "upgrade", "--owner", f"{held}/plan.md",
                         "--intake", f"{held}/inputs.md", "--authority", "inputs.md#D1",
                         "--previous-package", self.previous, "--apply", preview["preview_id"])
            applied = self.snapshot(root)
            self.assertNotIn(PLAN, applied)
            self.assertEqual(applied[WORKSPACE_PIPELINE], original[WORKSPACE_PIPELINE])
            self.assertNotEqual(applied["otto.toml"], original["otto.toml"])
            self.assertIn(preview["context"]["after"]["organisation"]["sha256"].encode(),
                          applied["otto.toml"])
            # The declaration moved, but the workspace is not silently made
            # consistent: the changed guidance leaves the generated skill
            # stale, and the unchanged pipeline copy contradicts the package.
            stale = self.command("--root", root, "check", status=1)
            self.assertIn("generated SKILL.md is stale", stale)
            self.command("--root", root, "skills", "build")
            refusal = self.command("--root", root, "check", status=1)
            self.assertIn("delivery guards are inactive", refusal)

            # Reconciling the copy by hand restores the workspace.
            shutil.copyfile(self.assets / DELIVERY_PIPELINE, root / WORKSPACE_PIPELINE)
            self.command("--root", root, "check")


def digest_of_section(path: Path, title: str) -> str:
    from otto import markdown
    text = path.read_text(encoding="utf-8")
    return hashlib.sha256((markdown.section_by_heading(text, title) or "").encode("utf-8")).hexdigest()


if __name__ == "__main__":
    unittest.main()
