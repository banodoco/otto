"""P3-R1.4 — a declared local or vendored Git template creates a fresh workspace.

The finding: ``otto/cli/__init__.py`` passed no source selection to workspace
creation, and ``create_workspace`` composed only ``compose_selections(target, ())``,
so a requested template could only come from the wheel catalogue. The old
``tests/test_pack_templates.py`` created a blank workspace, wrote the pack and
pin into it afterwards and checked a ``workspace_files`` projection — reload and
projection, never creation from the declared selection. Here a workspace that
declares a ``local`` or vendored ``git`` pack is carried through the public
creation path (``otto new`` and ``create_workspace``) into a distinct fresh
target that reopens without injection, resolves its guidance and previews its
upgrade. A filtered, missing, duplicate or tampered source is refused before any
byte of the fresh target is written.
"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from otto import cli, templates
from otto.bootstrap import workspace_setup
from otto.config import load_workspace
from otto.outcomes import Refused
from otto.pack_manifest import pack_digest

ORBIT = b"---\ndescription: A pack-owned orbit note.\n---\n\n# Orbit\n\nPack-owned starter bytes.\n"
CHART = b"\x00\x01chart\xff"
APPEND = "\nSee the [orbit](agent/orbit.md).\n"
COMMIT = "a" * 40


def pack_toml() -> str:
    return (
        'version = 1\nid = "asteroid"\nname = "Asteroid"\napplies_to = "*"\nbindings = []\n\n'
        '[contributes.organisation_templates.asteroid]\n'
        'version = "3"\nproject_templates = []\n'
        'starter_paths = ["agent/orbit.md", "projects/README.md", "agent/triage.md",\n'
        '".github/ISSUE_TEMPLATE/intake.md", "agent-tests/README.md", "agent-tests/golden-path.md",\n'
        '"agent-tests/cases/start-here.md", "agent-tests/runs/TEMPLATE.md"]\n'
        'documents = ["procedures/*.md"]\nreplaceable = ["otto:workstreams/plan"]\n\n'
        '[[contributes.organisation_templates.asteroid.settings]]\n'
        'anchor = "check-in-cadence"\ndefault = 45\nunit = "minutes"\n'
        'consumer = "otto:workstreams/check-in#report-by-role"\n\n'
        '[contributes.organisation_templates.asteroid.seeds]\n'
        '"seeds/chart.bin" = "charts/chart.bin"\n\n'
        '[contributes.organisation_templates.asteroid.appends]\n'
        f'"README.md" = {json.dumps(APPEND)}\n\n'
        # A second contribution, so a ``select`` can legally filter the pack
        # down to something that is not the requested template.
        '[contributes.organisation_templates.comet]\n'
        'version = "1"\nproject_templates = []\nstarter_paths = []\n'
    )


def run(*argv):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = cli.main(list(argv))
    return status, out.getvalue(), err.getvalue()


class ThirdPartyTemplateCase(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name).resolve() / "studio"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.source = self.repo / "source"
        status, _, err = run("new", str(self.source), "--without-vision")
        self.assertEqual(status, 0, err)
        self.base = (self.source / "otto.toml").read_text(encoding="utf-8")

    def write_pack(self):
        """One pack tree beside the source workspace's declaration."""
        pack = self.source / ".otto/packs/asteroid"
        (pack / "procedures").mkdir(parents=True, exist_ok=True)
        (pack / "starter/agent").mkdir(parents=True, exist_ok=True)
        (pack / "seeds").mkdir(exist_ok=True)
        (pack / "procedures/procedure.md").write_text(
            "---\ndescription: A procedure the pack owns.\n---\n\n# Procedure\n", encoding="utf-8")
        (pack / "starter/agent/orbit.md").write_bytes(ORBIT)
        (pack / "seeds/chart.bin").write_bytes(CHART)
        (pack / "pack.toml").write_text(pack_toml(), encoding="utf-8")
        return pack

    def declare(self, pack, origin, *, select="", extra=""):
        """Record the pack selection in the source workspace's own ``otto.toml``."""
        if origin == "git":
            block = (f'\n[[packs]]\nid = "asteroid"\norigin = "git"\n'
                     f'repo = "https://example.invalid/asteroid.git"\ncommit = "{COMMIT}"\n'
                     f'sha256 = "{pack_digest(pack)}"\nvendor = ".otto/packs/asteroid"\n')
        else:
            block = '\n[[packs]]\nid = "asteroid"\norigin = "local"\npath = ".otto/packs/asteroid"\n'
        if select:
            block += "select = [" + ", ".join(f'"{name}"' for name in select) + "]\n"
        (self.source / "otto.toml").write_text(self.base + block + extra, encoding="utf-8")

    def assert_carried(self, target):
        """A fresh target resolves the declared template with no injection."""
        self.assertTrue((target / ".otto/packs/asteroid/pack.toml").is_file())
        self.assertEqual((target / ".otto/packs/asteroid/starter/agent/orbit.md").read_bytes(), ORBIT)
        text = (target / "otto.toml").read_text(encoding="utf-8")
        self.assertEqual(text.count('id = "asteroid"'), 1)
        self.assertIn('[organisation]\nname = "asteroid"', text)

        workspace = load_workspace(target)
        packs = templates.workspace_packs(target)
        self.assertEqual(workspace.config.organisation,
                         templates.organisation_selection("asteroid", packs=packs))
        self.assertEqual(workspace.config.skills.replaceable, frozenset({"otto:workstreams/plan"}))
        self.assertEqual(workspace.config.settings["check-in-cadence"].value, 45)
        self.assertEqual((target / "agent/orbit.md").read_bytes(), ORBIT)
        self.assertEqual((target / "charts/chart.bin").read_bytes(), CHART)
        self.assertTrue((target / "README.md").read_bytes().endswith(APPEND.encode()))

        status, out, err = run("--root", str(target), "upgrade", "--owner", "README.md",
                               "--intake", "README.md", "--authority", "README.md#direction")
        self.assertEqual(status, 0, err)
        preview = json.loads(out)
        self.assertEqual(preview["refusals"], [])
        self.assertEqual(preview["context"]["before"]["organisation"]["name"], "asteroid")
        self.assertEqual(preview["context"]["after"]["organisation"]["name"], "asteroid")

    def assert_no_write(self, target, library, cli_argv):
        """The same refusal from both doors, and never a partial fresh target."""
        status, out, err = run(*cli_argv)
        self.assertEqual((status, out), (1, ""))
        self.assertEqual(err.strip(), str(library.exception))
        self.assertFalse(target.exists())
        self.assertFalse(target.is_symlink())


class CarriedTemplateTests(ThirdPartyTemplateCase):
    def test_a_local_declaration_creates_reopens_and_upgrades(self):
        pack = self.write_pack()
        self.declare(pack, "local")

        status, _, err = run("new", str(self.repo / "cli-target"),
                             "--pack-source", str(self.source), "--template", "asteroid")
        self.assertEqual(status, 0, err)
        self.assert_carried(self.repo / "cli-target")

        outcome = workspace_setup.create_workspace(self.repo / "library-target", "library-target",
                                                   template="asteroid", pack_source=self.source)
        self.assertFalse(outcome.refused)
        self.assert_carried(self.repo / "library-target")

    def test_a_vendored_git_declaration_creates_reopens_and_upgrades(self):
        pack = self.write_pack()
        self.declare(pack, "git")

        status, _, err = run("new", str(self.repo / "cli-target"),
                             "--pack-source", str(self.source), "--template", "asteroid")
        self.assertEqual(status, 0, err)
        self.assert_carried(self.repo / "cli-target")

        outcome = workspace_setup.create_workspace(self.repo / "library-target", "library-target",
                                                   template="asteroid", pack_source=self.source)
        self.assertFalse(outcome.refused)
        self.assert_carried(self.repo / "library-target")


class RefusalBeforeWriteTests(ThirdPartyTemplateCase):
    """A declared source that cannot be composed names its reason and writes nothing."""

    def refuse(self, target_name, match):
        target = self.repo / target_name
        with self.assertRaises(Refused) as caught:
            workspace_setup.create_workspace(target, target_name,
                                             template="asteroid", pack_source=self.source)
        self.assertRegex(str(caught.exception), match)
        self.assertEqual(caught.exception.code, "new-refused")
        self.assert_no_write(target, caught, ["new", str(target), "--pack-source",
                                              str(self.source), "--template", "asteroid"])

    def test_a_selection_that_filters_the_template_out_is_refused(self):
        # ``comet`` is activated and the requested ``asteroid`` is filtered out.
        pack = self.write_pack()
        self.declare(pack, "local", select=("comet",))
        self.refuse("filtered", "unknown organisation template 'asteroid'")

    def test_a_wildcard_select_is_refused(self):
        pack = self.write_pack()
        self.declare(pack, "local", extra="", select=("*",))
        self.refuse("wildcard", "wildcards and implicit activation are refused")

    def test_a_missing_pack_tree_is_refused(self):
        # The declaration is recorded but its bytes were never vendored.
        self.declare(None, "local")
        self.refuse("missing", "no pack.toml")

    def test_a_duplicate_declaration_is_refused(self):
        pack = self.write_pack()
        self.declare(pack, "local", extra='\n[[packs]]\nid = "asteroid"\norigin = "local"\n'
                                          'path = ".otto/packs/asteroid"\n')
        self.refuse("duplicate", "duplicate pack 'asteroid'")

    def test_tampered_git_bytes_are_refused(self):
        pack = self.write_pack()
        self.declare(pack, "git")
        (pack / "starter/agent/orbit.md").write_bytes(ORBIT + b"tampered\n")
        self.refuse("tampered", "vendored bytes hash to")


if __name__ == "__main__":
    unittest.main()
