"""Rehearse a real inherited change without repinning the checked-in workspace."""
from contextlib import redirect_stdout
from dataclasses import asdict
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest

from otto.config import load_workspace
from otto.templates import organisation_selection, workspace_packs
from scripts.ci_dev_workspace import rehearse

REPO = Path(__file__).resolve().parents[1]


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.test", *args],
        cwd=repo, text=True).strip()


class DevUpgradeTests(unittest.TestCase):
    def test_exact_pins_required_before_rehearsing_a_changed_procedure(self):
        outer = Path(self.enterContext(tempfile.TemporaryDirectory()))
        previous = outer / "previous"
        for folder in ("guidance", "templates", "otto/starter"):
            shutil.copytree(REPO / folder, previous / folder)
        procedure = "guidance/workstreams/plan.md"
        with (previous / procedure).open("a") as doc:
            doc.write("\nEarlier planning procedure.\n")
        git(previous, "init", "-q")
        git(previous, "add", ".")
        git(previous, "commit", "-qm", "previous package")
        commit = git(previous, "rev-parse", "HEAD")

        root = outer / "candidate/dev"
        shutil.copytree(REPO / "dev", root, ignore=shutil.ignore_patterns(".generated", "__pycache__"))
        git(root.parent, "init", "-q")
        path = root / "otto.toml"
        original = path.read_text()
        data = tomllib.loads(original)
        self.assertEqual(data["organisation"]["name"], "software")
        selected = workspace_packs(root)
        self.assertEqual([(pack.id, pack.origin) for pack in selected.packs],
                         [("delivery", "wheel"), ("desloppify", "local")])
        self.assertFalse((root / ".otto/packs/delivery").exists())
        current = organisation_selection("software", packs=selected)
        old = organisation_selection("software", package_root=previous,
                                     starter_root=previous / "otto/starter", packs=selected)
        self.assertNotEqual(old.sha256, current.sha256)
        with self.assertRaisesRegex(ValueError, "not the dev pin"):
            rehearse(root, previous)
        # Even a digest that would be correct *after* upgrade cannot stand in
        # for the verified package that this checkout actually pins.
        wrong = original.replace(data["otto"]["commit"], commit).replace(
            data["organisation"]["sha256"], current.sha256)
        path.write_text(wrong)
        with self.assertRaisesRegex(ValueError, "pinned catalogue"):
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
        self.assertEqual(path.read_text(), wrong)
        self.assertEqual(load_workspace(root).config.organisation, current)
        self.assertEqual((REPO / "dev/otto.toml").read_text(), original)
