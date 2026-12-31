"""P3-4a — a workspace template is a named pack selection plus starter values.

``PK-5b`` preserved the installed ``T1`` behaviour byte-identically *before* the
conversion; this is the second parity gate, and it proves the conversion itself.
Every template's values are the declaration in the pack that ships it, read
through the one loader (``otto/pack_manifest.py``), and the facts recorded from
the pre-conversion tree
(``dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-4a-t1-parity.json``)
still hold: byte-identical starters, effective guidance and overrides, and both
ends of an ``otto upgrade`` preview.

A pack the wheel has never heard of ships a workspace template with zero Core
change, because nothing here is special-cased for a name — and a workspace whose
``[organisation]`` pin names the installed bundle still skips the
previous-package diff, exactly as it did before the conversion.
"""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
import hashlib
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto import cli, templates, views
from otto.config import load_workspace
from otto.inventory import compose_workspace
from otto.pack_manifest import load_pack, pack_digest

REPO = Path(__file__).resolve().parents[1]
OTTO = REPO / "otto"
#: The pre-conversion facts, recorded before the conversion landed.
RECORDED = json.loads(
    (REPO / "dev/projects/p3-strata-cli-and-pack-composition/evidence/"
     "p3-4a-t1-parity.json").read_text(encoding="utf-8"))


class DeclarationTests(unittest.TestCase):
    """The catalogue is the packs' own declaration, and nothing else."""

    def test_the_catalogue_is_exactly_what_the_shipped_packs_declare(self):
        declared = templates.organisation_templates()
        self.assertEqual(sorted(declared), RECORDED["names"])
        for name, entry in declared.items():
            self.assertEqual(templates.ORGANISATION_CATALOGUE[name], entry)
        # No Core-held values: with no packs beside the package, the walk is
        # empty, so no template lives in ``otto/templates.py`` itself.
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty, True)
        with patch.object(templates, "PACKS_ROOT", empty):
            self.assertEqual(dict(templates.organisation_templates()), {})

    def test_every_value_is_the_pack_s_own_declaration(self):
        declared = templates.organisation_templates()
        seen = set()
        for pack in sorted((OTTO / "packs").glob("*/")):
            manifest = load_pack(pack)
            for name, body in manifest.contributes.get(
                    templates.TEMPLATE_CAPABILITY, {}).items():
                with self.subTest(template=name, pack=manifest.id):
                    seen.add(name)
                    entry = declared[name]
                    self.assertEqual(entry.version, body["version"])
                    self.assertEqual(list(entry.project_templates),
                                     body.get("project_templates", []))
                    self.assertEqual(list(entry.starter_paths), body.get("starter_paths", []))
                    self.assertEqual(list(entry.documents), body.get("documents", []))
                    self.assertEqual(list(entry.declarations), body.get("declarations", []))
                    self.assertEqual(list(entry.replaceable), body.get("replaceable", []))
                    self.assertEqual(dict(entry.copies), body.get("copies", {}))
                    self.assertEqual(dict(entry.seeds), body.get("seeds", {}))
                    self.assertEqual(dict(entry.appends), body.get("appends", {}))
                    # One optional routing default (MA-8), declared here and read
                    # through this same loader.
                    self.assertEqual(entry.routing, body.get("routing", ""))
                    self.assertEqual(
                        [asdict(setting) for setting in entry.settings],
                        [{"anchor": setting["anchor"], "default": setting["default"],
                          "unit": setting["unit"], "consumer": setting["consumer"],
                          "overridable": setting.get("overridable", True)}
                         for setting in body.get("settings", [])])
        # Every shipped name is declared by a pack that ships it.
        self.assertEqual(seen, set(RECORDED["names"]))


class RecordedParityTests(unittest.TestCase):
    """Every fact recorded from the pre-conversion tree still holds."""

    #: The override sets the pre-conversion tree was recorded with, in order.
    OVERRIDES = ({}, {"check-in-cadence": 30}, {"check-in-cadence": 30, "status-size": 4})

    def test_recorded_selections_and_resources_are_unchanged(self):
        for name in RECORDED["names"]:
            with self.subTest(template=name):
                self.assertEqual(asdict(templates.organisation_selection(name)),
                                 RECORDED["selections"][name])
                bundle = templates.organisation_bundle(name)
                self.assertEqual(dict(bundle.resources), RECORDED["resources"][name])
                entry = json.loads(json.dumps(asdict(bundle.entry)))
                for field, value in RECORDED["entries"][name].items():
                    self.assertEqual(entry[field], value, field)
                for anchor, admitted in RECORDED["replaceable"][name].items():
                    self.assertEqual(bundle.may_replace(anchor), admitted, anchor)

    def test_recorded_effective_guidance_resolves_unchanged(self):
        for name in RECORDED["names"]:
            for overrides, expected in zip(self.OVERRIDES, RECORDED["settings"][name]):
                with self.subTest(template=name, overrides=overrides):
                    try:
                        resolved = {
                            key: json.loads(json.dumps(asdict(setting)))
                            for key, setting in
                            templates.organisation_bundle(name).resolve_settings(overrides).items()}
                    except ValueError as exc:
                        self.assertIn("refused", expected)
                        self.assertEqual(str(exc), expected["refused"].replace("<name>", name))
                        continue
                    self.assertEqual(resolved, expected)


class CommandTestCase(unittest.TestCase):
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


class CreationTests(CommandTestCase):
    """A fresh workspace is still created from the recorded starter bytes."""

    def generated_targets(self, root):
        """The files the views pass writes, so creation is compared on the rest."""
        declared, errors = views.load_views(load_workspace(root))
        self.assertEqual(errors, [])
        return {"otto.toml"} | {view.target for view in declared}

    def test_recorded_starter_bytes_are_unchanged(self):
        for name in RECORDED["names"]:
            with self.subTest(template=name):
                files = templates.workspace_files(templates.organisation_selection(name))
                self.assertEqual(sorted(files), sorted(RECORDED["starters"][name]))
                for relative, content in files.items():
                    self.assertEqual(hashlib.sha256(content).hexdigest(),
                                     RECORDED["starters"][name][relative], relative)

    def test_a_fresh_workspace_is_created_from_the_selection(self):
        for name in RECORDED["names"]:
            with self.subTest(template=name):
                root = self.outer / f"new-{name}"
                self.command("new", root, "--template", name)
                self.command("--root", root, "check")
                self.assertEqual(load_workspace(root).config.organisation,
                                 templates.organisation_selection(name))
                files = templates.workspace_files(templates.organisation_selection(name))
                generated = self.generated_targets(root)
                for relative, content in files.items():
                    if relative in generated:
                        continue
                    path = root / relative
                    self.assertTrue(path.is_file(), relative)
                    self.assertEqual(path.read_bytes(), content, relative)
                declaration = (root / "otto.toml").read_bytes()
                self.assertIn(b"[organisation]", declaration)
                self.assertIn(f'name = "{name}"'.encode(), declaration)


class UpgradePreviewTests(CommandTestCase):
    """A direct pin resolves both ends, and skips the previous-package diff."""

    def workspace(self, name="work"):
        repo = self.outer / name
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        root = repo / "workspace"
        self.command("new", root, "--template", "software")
        return root

    def test_an_exact_pin_needs_no_previous_package(self):
        for name in ("software", "hub", "marketing"):
            with self.subTest(template=name):
                entry = templates.organisation_templates()[name]
                self.assertEqual(
                    templates.organisation_bundle(name, version=entry.version).entry, entry)
                # A pin whose digest covers every resource may skip the diff.
                self.assertFalse(templates.legacy_selection(name, entry))
        # ``projects@1`` predates its inherited guidance inventory, so its
        # matching digest alone cannot certify it unchanged.
        self.assertTrue(templates.legacy_selection(
            "projects", templates.organisation_templates()["projects"]))

    def test_a_direct_pin_previews_without_a_previous_package(self):
        root = self.workspace()
        project = templates.create_project(load_workspace(root), "held")
        held = project.relative_to(root).as_posix()
        preview = json.loads(self.command(
            "--root", root, "upgrade", "--owner", f"{held}/plan.md",
            "--intake", f"{held}/inputs.md", "--authority", "inputs.md#D1", "--preview"))
        self.assertEqual(preview["effects"], [])
        after = preview["context"]["after"]["organisation"]
        self.assertEqual(after, asdict(templates.organisation_selection("software")))


class ThirdPartyPackTests(CommandTestCase):
    """Any pack ships a workspace template, with zero Core change."""

    def workspace(self, name="studio"):
        repo = self.outer / name
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        root = repo / "workspace"
        self.command("new", root, "--without-vision")
        pack = root / ".otto/packs/asteroid"
        (pack / "procedures").mkdir(parents=True)
        (pack / "procedures/procedure.md").write_text(
            "# Asteroid procedure\n\nLook the asteroid up before acting.\n", encoding="utf-8")
        (pack / "declarations.toml").write_text(
            '[kinds.piece]\nname = "pieces"\nfolder = "pieces"\n', encoding="utf-8")
        (pack / "pack.toml").write_text(
            'version = 1\nid = "asteroid"\nname = "Asteroid"\napplies_to = "*"\n'
            'bindings = []\n\n'
            f'[contributes.{templates.TEMPLATE_CAPABILITY}.asteroid]\n'
            'version = "3"\n'
            'project_templates = []\n'
            'starter_paths = []\n'
            'documents = ["procedures/*.md"]\n'
            'declarations = ["declarations.toml"]\n'
            'replaceable = ["otto:workstreams/plan"]\n\n'
            f'[contributes.{templates.TEMPLATE_CAPABILITY}.asteroid.copies]\n'
            '"procedures/procedure.md" = "procedures/procedure.md"\n',
            encoding="utf-8")
        declaration = root / "otto.toml"
        declaration.write_text(declaration.read_text(encoding="utf-8")
                               + '\n[[packs]]\nid = "asteroid"\norigin = "local"\n'
                                 'path = ".otto/packs/asteroid"\n', encoding="utf-8")
        return root, pack

    def test_a_workspace_selected_pack_ships_its_own_template(self):
        root, pack = self.workspace()
        # The wheel's own catalogue never heard of it...
        self.assertNotIn("asteroid", templates.organisation_templates())
        # ...but the one loader composes it from the workspace's own selection.
        composed = compose_workspace(root, load_workspace(root), package_root=OTTO)
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual([resolved.id for resolved in composed.packs], ["asteroid"])
        layers = [resolved.root for resolved in composed.packs]
        self.assertEqual(layers, [pack])
        entry = templates.organisation_templates(*layers)["asteroid"]
        self.assertEqual(entry.version, "3")
        self.assertEqual(entry.documents, ("procedures/*.md",))
        self.assertEqual(entry.copies, (("procedures/procedure.md", "procedures/procedure.md"),))

        # The selection binds the pack's own bytes, and nothing refuses it.
        bundle = templates.organisation_bundle("asteroid", packs=layers)
        self.assertEqual(bundle.selection.name, "asteroid")
        self.assertEqual(bundle.selection.version, "3")
        self.assertEqual(bundle.contents["procedures/procedure.md"],
                         "# Asteroid procedure\n\nLook the asteroid up before acting.\n")
        self.assertTrue(bundle.may_replace("otto:workstreams/plan"))
        self.assertFalse(bundle.may_replace("otto:workstreams/review"))

        # A fresh workspace is created from them, with no Core change.
        selection = templates.organisation_selection("asteroid", packs=layers)
        files = templates.workspace_files(selection, packs=layers)
        self.assertEqual(files["procedures/procedure.md"],
                         b"# Asteroid procedure\n\nLook the asteroid up before acting.\n")
        self.assertIn(b'[kinds.piece]', files["otto.toml"])
        self.assertIn(b'name = "asteroid"\nversion = "3"', files["otto.toml"])

        # An unknown name is still refused by name, never guessed.
        with self.assertRaisesRegex(ValueError, "unknown organisation template"):
            templates.organisation_bundle("absent", packs=layers)

    def test_a_pack_template_shadows_only_within_its_own_layer(self):
        # The wheel keeps answering for a name no caller layer declares.
        root, _ = self.workspace()
        layers = [resolved.root
                  for resolved in compose_workspace(root, load_workspace(root),
                                                    package_root=OTTO).packs]
        self.assertEqual(templates.organisation_selection("software", packs=layers),
                         templates.organisation_selection("software"))

    def test_previous_catalogue_preserves_local_and_git_selection_filters(self):
        root, pack = self.workspace()
        with (pack / "pack.toml").open("a") as manifest:
            manifest.write('\n[contributes.roles.spotter]\ndescription = "Find the asteroid."\n')
        previous = self.outer / "previous/otto"
        shutil.copytree(OTTO / "starter", previous / "starter")
        declaration = root / "otto.toml"
        local = declaration.read_text()
        commit, digest = "1" * 40, pack_digest(pack)
        vendored = local.replace('origin = "local"\npath =',
                                 'origin = "git"\nrepo = "example/asteroid"\n'
                                 f'commit = "{commit}"\nsha256 = "{digest}"\nvendor =')

        for configured in (local, vendored):
            declaration.write_text(configured + 'select = ["asteroid"]\n')
            selected = templates.organisation_selection("asteroid", packs=templates.workspace_packs(root))
            previous_bundle = templates.previous_organisation_bundle(
                root, "asteroid", "3", package=previous, assets=REPO)
            self.assertEqual(previous_bundle.selection, selected)

            declaration.write_text(configured + 'select = ["spotter"]\n')
            with self.assertRaisesRegex(ValueError, "unknown organisation template 'asteroid'"):
                templates.previous_organisation_bundle(root, "asteroid", "3", package=previous, assets=REPO)

        declaration.write_text(vendored + 'select = ["asteroid"]\n')
        with (pack / "procedures/procedure.md").open("a") as changed:
            changed.write("\nUnauthenticated change.\n")
        with self.assertRaisesRegex(ValueError, "vendored bytes hash"):
            templates.previous_organisation_bundle(root, "asteroid", "3", package=previous, assets=REPO)


if __name__ == "__main__":
    unittest.main()
