"""TM-8 source rehearsal. A fresh marketing workspace runs one production and
survives an upgrade, using only the packaged bundle — no file from Astrid
Marketing is read.

The card's focused proof is: *production recorded; upgrade keeps overrides;
every needed outside file recorded as a failure*. This rehearsal records the
production through the installed front doors (``otto new``, ``otto check``,
``otto views generate``) on disposable copies, then exercises the second
release as a disposable package fixture (the TM-4 pattern) so the same
workspace is carried across two organisation versions. It reads the packaged
``marketing`` bundle in ``otto/templates.py``; the Marketing workspace's own
record kinds, local checks and pipelines are authored during that workspace's
adoption (TM-7) and are deliberately out of scope here.

Run foreground from the exact candidate checkout:
    python3 -m unittest tests.test_tm8_rehearsal -v
"""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto import cli, templates
from otto.config import load_workspace

# The production the workspace runs end to end.
PRODUCTION = "pilot"
PRODUCTION_FILES = ("projects/pilot/plan.md", "projects/pilot/inputs.md",
                    "projects/pilot/tasks.md")


class MarketingRehearsalTests(unittest.TestCase):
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
        # The marketing bundle is resolved entirely from the package root; the
        # fixture copies the three packaged asset trees it declares and nothing
        # from any consumer workspace.
        self.assets = self.outer / "assets"
        for folder in ("templates", "guidance", "docs"):
            shutil.copytree(templates.PACKAGE_ROOT / folder, self.assets / folder)
        self.previous = Path(templates.__file__).resolve().parent
        for module in (templates, cli):
            self.enterContext(patch.object(module, "PACKAGE_ROOT", self.assets))
        self.repo = self.outer / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.root = self.repo / "work"

    @contextmanager
    def release_two(self):
        """A disposable second organisation version with one changed procedure."""
        entries = {"marketing": replace(
            templates.ORGANISATION_CATALOGUE["marketing"], version="2")}
        guidance = self.assets / "templates/marketing/guidance.md"
        original = guidance.read_text()
        # The workspace declares the pack that publishes its template (PK-20),
        # so release two is simulated where that pack is read: the entry the
        # candidate's own resolution returns. A previous package supplies its
        # catalogue explicitly — ``catalogue=`` — and is never touched.
        declared = templates._declared_template

        def second_release(name, packs=(), *, catalogue=None):
            resolved = declared(name, packs, catalogue=catalogue)
            if catalogue is None and name in entries:
                return replace(resolved, entry=entries[name])
            return resolved

        try:
            guidance.write_text(original
                                + "\nReconfirm the approver before commissioning.\n")
            with patch.object(templates, "_declared_template", second_release):
                yield
        finally:
            guidance.write_text(original)

    def fresh(self):
        """A fresh marketing workspace and a pinned declaration, nothing else."""
        self.command("new", self.root, "--template", "marketing", "--without-vision")
        self.command("--root", self.root, "check")
        declaration = self.root / "otto.toml"
        declaration.write_text(declaration.read_text()
                               + '\n[otto]\ncommit = "' + "1" * 40 + '"\n')
        return load_workspace(self.root)

    def run_production(self):
        self.command("--root", self.root, "new", "project", PRODUCTION,
                     "--template", "marketing")
        return self.root / "projects" / PRODUCTION

    def upgrade(self, *args, status=0):
        return self.command("--root", self.root, "upgrade",
                            "--owner", f"projects/{PRODUCTION}/plan.md",
                            "--intake", f"projects/{PRODUCTION}/inputs.md",
                            "--authority", "inputs.md#D1",
                            "--previous-package", self.previous, *args, status=status)

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in self.root.rglob("*")
                if path.is_file() and not path.is_symlink()}

    def test_a_fresh_marketing_workspace_runs_one_production(self):
        workspace = self.fresh()
        self.assertEqual(workspace.config.organisation.name, "marketing")
        self.assertEqual(workspace.config.organisation.version, "1")

        production = self.run_production()
        self.assertIn("**Template:** marketing", (production / "plan.md").read_text())
        for name in PRODUCTION_FILES:
            self.assertTrue((self.root / name).is_file(), name)

        # The production runs through the installed front doors only: a check,
        # a view generation and a re-check all succeed on the disposable copy.
        self.command("--root", self.root, "check")
        self.command("--root", self.root, "views", "generate")
        self.command("--root", self.root, "check")

        # Every resource the production reads is packaged: no consumer workspace
        # (Astrid Marketing included) is a source for this workspace.
        manifest = templates.discover_templates(load_workspace(self.root))["marketing"]
        for path in (manifest.source, manifest.workstream,
                     *(document.source for document in manifest.documents)):
            self.assertTrue(path.is_file() and path.is_relative_to(manifest.owner), path)

    def test_upgrade_carries_the_production_and_reports_the_change(self):
        self.fresh()
        self.run_production()
        original = self.snapshot()

        with self.release_two():
            preview = json.loads(self.upgrade("--preview", "--template-version", "2"))
            # A preview writes nothing.
            self.assertEqual(self.snapshot(), original)
            self.assertEqual([effect["path"] for effect in preview["effects"]],
                             ["work/otto.toml"])
            self.assertEqual(preview["context"]["before"]["organisation"]["version"], "1")
            self.assertEqual(preview["context"]["after"]["organisation"]["version"], "2")
            change = next(c for c in preview["context"]["changes"]
                          if c["section"] == "resources")
            self.assertEqual(change["key"], "templates/marketing/guidance.md")
            self.assertTrue(change["inherited"])
            self.assertTrue(change["requires_resolution"])
            self.assertIn("+Reconfirm the approver before commissioning.\n",
                          change["diff"])
            # The production's authored records are held, not rewritten.
            for name in PRODUCTION_FILES:
                self.assertIn(f"work/{name}", preview["preserved"])

            applied = json.loads(self.upgrade("--apply", preview["preview_id"],
                                              "--template-version", "2"))
            self.assertEqual(applied["status"], "applied")
            self.assertEqual(applied["completed"], ["work/otto.toml"])

            # Only the declaration moved; every production byte is unchanged.
            after = self.snapshot()
            self.assertEqual({p for p in after if p != "otto.toml"},
                             {p for p in original if p != "otto.toml"})
            for name, content in original.items():
                if name != "otto.toml":
                    self.assertEqual(after[name], content, name)
            self.command("--root", self.root, "check")
            self.assertEqual(load_workspace(self.root).config.organisation.version, "2")

            # Repeating the upgrade is a no-op, so the carried workspace settles.
            repeat = json.loads(self.upgrade())
            self.assertEqual(repeat["effects"], [])
            self.assertEqual(repeat["context"]["changes"], [])

    def test_every_needed_outside_file_is_recorded_as_a_failure(self):
        # The only files a fresh marketing workspace may read are the packaged
        # bundle's own. A missing packaged resource is reported at its line and
        # never silently tolerated, so a workspace short of an outside file is
        # a recorded failure, not a quiet success.
        source = self.assets / "templates/marketing/guidance.md"
        source.unlink()
        with self.assertRaisesRegex(ValueError, "workstream target does not exist"):
            templates.organisation_selection("marketing")

        manifest = self.assets / "templates/marketing/template.toml"
        manifest.unlink()
        with self.assertRaisesRegex(ValueError, "cannot read templates/marketing/template.toml"):
            templates.organisation_selection("marketing")

if __name__ == "__main__":
    unittest.main()
