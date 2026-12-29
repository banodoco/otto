"""Rehearse a real inherited change without repinning the checked-in workspace."""
from contextlib import redirect_stdout
from dataclasses import asdict
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import tomllib
import unittest

from otto.config import load_workspace
from otto.templates import organisation_selection, previous_organisation_bundle, workspace_packs
from scripts.ci_dev_workspace import rehearse
from tests.dev_candidate import prepare_candidate_dev

REPO = Path(__file__).resolve().parents[1]


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.test", *args],
        cwd=repo, text=True).strip()


class DevUpgradeTests(unittest.TestCase):
    def previous(self, checkout, *, installed=False):
        package = checkout / "otto"
        assets = package / "_assets" if installed else checkout
        for folder in ("guidance", "templates"):
            shutil.copytree(REPO / folder, assets / folder)
        shutil.copytree(REPO / "otto/starter", package / "starter")
        for manifest in (REPO / "otto/packs").glob("*/pack.toml"):
            target = package / "packs" / manifest.parent.name / "pack.toml"
            target.parent.mkdir(parents=True)
            shutil.copyfile(manifest, target)
        return package, assets

    def workspace(self, outer):
        root = outer / "candidate/dev"
        shutil.copytree(REPO / "dev", root, ignore=shutil.ignore_patterns(".generated", "__pycache__"))
        git(root.parent, "init", "-q")
        return root

    def test_exact_pins_required_before_rehearsing_a_changed_procedure(self):
        outer = Path(self.enterContext(tempfile.TemporaryDirectory()))
        previous = outer / "previous"
        package, assets = self.previous(previous)
        procedure = "guidance/workstreams/plan.md"
        with (assets / procedure).open("a") as doc:
            doc.write("\nEarlier planning procedure.\n")
        manifest = package / "packs/delivery/pack.toml"
        template = '[contributes.organisation_templates.software]\nversion = "1"'
        manifest.write_text(manifest.read_text().replace(template, template.replace('"1"', '"0"')))
        git(previous, "init", "-q")
        git(previous, "add", ".")
        git(previous, "commit", "-qm", "previous package")
        commit = git(previous, "rev-parse", "HEAD")

        root = self.workspace(outer)
        path = root / "otto.toml"
        original = path.read_text()
        data = tomllib.loads(original)
        self.assertEqual(data["organisation"]["name"], "software")
        selected = workspace_packs(root)
        self.assertEqual([(pack.id, pack.origin) for pack in selected.packs],
                         [("delivery", "wheel"), ("desloppify", "local")])
        self.assertFalse((root / ".otto/packs/delivery").exists())
        current = organisation_selection("software", packs=selected)
        old = previous_organisation_bundle(root, "software", "0", package=package, assets=assets).selection
        self.assertEqual(old.version, "0")
        self.assertNotEqual(old.sha256, current.sha256)
        with self.assertRaisesRegex(ValueError, "not the dev pin"):
            rehearse(root, previous)
        # Even a digest that would be correct *after* upgrade cannot stand in
        # for the verified package that this checkout actually pins.
        wrong = original.replace(data["otto"]["commit"], commit)
        wrong = wrong.replace('[organisation]\nname = "software"\nversion = "1"',
                              '[organisation]\nname = "software"\nversion = "0"')
        wrong = wrong.replace(data["organisation"]["sha256"], current.sha256)
        path.write_text(wrong)
        with self.assertRaisesRegex(ValueError, "cannot resolve pinned resources"):
            rehearse(root, previous)
        self.assertEqual(path.read_text(), wrong)

        path.write_text(wrong.replace(current.sha256, old.sha256))
        stray = previous / "guidance/untracked.md"
        stray.write_text("A local change cannot supply the prior package.\n")
        with self.assertRaisesRegex(ValueError, "dirty"):
            rehearse(root, previous)
        stray.unlink()
        with redirect_stdout(StringIO()) as output:
            rehearse(root, previous)
        preview = json.loads(output.getvalue())
        self.assertEqual(preview["before"], asdict(old))
        self.assertEqual(preview["after"], asdict(current))
        self.assertIn(procedure, {change["key"] for change in preview["changes"]})
        self.assertEqual(tomllib.loads(path.read_text())["organisation"], asdict(current))
        self.assertEqual(load_workspace(root).config.organisation, current)
        self.assertEqual((REPO / "dev/otto.toml").read_text(), original)

    def test_candidate_match_still_requires_the_previous_wheel_pack(self):
        outer = Path(self.enterContext(tempfile.TemporaryDirectory()))
        previous = outer / "previous"
        package, _ = self.previous(previous, installed=True)
        root = self.workspace(outer)
        # This control deliberately gives both packages the same selection.
        # The real fallback can legitimately predate the candidate catalogue.
        prepare_candidate_dev(root)
        path = root / "otto.toml"
        original = path.read_text()
        data = tomllib.loads(original)
        self.assertEqual(asdict(organisation_selection("software", packs=workspace_packs(root))),
                         data["organisation"])

        git(previous, "init", "-q")
        git(previous, "add", ".")
        git(previous, "commit", "-qm", "complete previous package")
        commit = git(previous, "rev-parse", "HEAD")
        path.write_text(original.replace(data["otto"]["commit"], commit))
        with redirect_stdout(StringIO()) as output:
            rehearse(root, previous)
        self.assertEqual(json.loads(output.getvalue())["changes"], [])

        shutil.rmtree(package / "packs/delivery")
        git(previous, "add", "-A")
        git(previous, "commit", "-qm", "incomplete previous package")
        commit = git(previous, "rev-parse", "HEAD")
        pinned = original.replace(data["otto"]["commit"], commit)
        path.write_text(pinned)
        with self.assertRaisesRegex(ValueError, "cannot resolve pinned resources.*no pack.toml"):
            rehearse(root, previous)
        self.assertEqual(path.read_text(), pinned)


class ColdStartReadingTests(unittest.TestCase):
    """A workspace's own declaration reads in a fresh interpreter that loads no pack.

    The ``[dispatch]`` manifest reader must be reachable from the declaration path
    itself, not by importing the ``delivery`` pack: ``otto.workspace.resolve`` and
    the bootstrap upgrade are non-CLI entry points, and §2 keeps ``workspace`` from
    reaching into ``packs`` at all.  This runs the public seam in its own process —
    the way the dev-workspace job does — and refuses to be satisfied by any
    import-side-effect registration.
    """

    def test_a_fresh_interpreter_reads_the_dispatch_declaration(self):
        outer = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = outer / "candidate/dev"
        shutil.copytree(REPO / "dev", root,
                        ignore=shutil.ignore_patterns(".generated", "__pycache__"))
        authored = tomllib.loads((root / "otto.toml").read_text())["dispatch"]["manifest"]
        script = textwrap.dedent("""
            import json, sys
            from otto.workspace import resolve
            result = resolve(sys.argv[1], validate_registrations=False)
            workspace = result.values.get("workspace") if result.ok else None
            print(json.dumps({
                "ok": result.ok,
                "detail": result.detail,
                "manifest": workspace.config.dispatch.manifest if workspace else None,
                "delivery_pack": sorted(m for m in sys.modules
                                        if m.startswith("otto.packs.delivery")),
            }))
            """)
        proc = subprocess.run([sys.executable, "-c", script, str(root)], cwd=REPO,
                              env={**os.environ, "PYTHONPATH": str(REPO)},
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"], payload["detail"])
        self.assertEqual(payload["manifest"], authored)
        self.assertEqual(payload["delivery_pack"], [],
                         "the cold start must not depend on importing the pack")
