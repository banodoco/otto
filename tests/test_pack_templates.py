"""A selected pack's workspace template works from the effective PK-S selection.

A ``local`` or ``git`` pack ships a template; the workspace selects the pack in
``[[packs]]`` and names the template in ``[organisation]``. Configuration,
creation, reload and the upgrade preview all resolve it from that one
composition — never a directory walk or a private catalogue — and every datum
that changes a fresh workspace's starter is part of the verified identity.
"""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto import cli, templates
from otto.config import load_workspace, upgrade_declaration
from otto.pack_manifest import pack_digest

ORBIT = b"---\ndescription: A pack-owned orbit note.\n---\n\n# Orbit\n\nPack-owned starter bytes.\n"
CHART = b"\x00\x01chart\xff"
APPEND = "\nSee the [orbit](agent/orbit.md).\n"


def pack_toml(*, append=APPEND, seed="charts/chart.bin", extra="",
              template="asteroid", seed_source="seeds/chart.bin"):
    return (
        'version = 1\nid = "asteroid"\nname = "Asteroid"\napplies_to = "*"\nbindings = []\n\n'
        f'[contributes.organisation_templates.{template}]\n'
        'version = "3"\nproject_templates = []\nstarter_paths = ["agent/orbit.md"]\n'
        'documents = ["procedures/*.md"]\ndeclarations = ["declarations.toml"]\n'
        'replaceable = ["otto:workstreams/plan"]\n\n'
        f'[[contributes.organisation_templates.{template}.settings]]\n'
        'anchor = "check-in-cadence"\ndefault = 45\nunit = "minutes"\n'
        'consumer = "otto:workstreams/check-in#report-by-role"\n\n'
        f'[contributes.organisation_templates.{template}.seeds]\n"{seed_source}" = "{seed}"\n\n'
        f'[contributes.organisation_templates.{template}.appends]\n"README.md" = {json.dumps(append)}\n'
        + extra)


class PackTemplateCase(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        repo = Path(scratch.name).resolve() / "studio"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        self.root = repo / "workspace"
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(cli.main(["new", str(self.root), "--without-vision"]), 0, err.getvalue())
        self.base = (self.root / "otto.toml").read_text(encoding="utf-8")

    def write_pack(self, **kwargs):
        pack = self.root / ".otto/packs/asteroid"
        (pack / "procedures").mkdir(parents=True, exist_ok=True)
        (pack / "starter/agent").mkdir(parents=True, exist_ok=True)
        (pack / "seeds").mkdir(exist_ok=True)
        (pack / "procedures/procedure.md").write_text(
            "---\ndescription: A procedure the pack owns.\n---\n\n# Procedure\n", encoding="utf-8")
        (pack / "starter/agent/orbit.md").write_bytes(ORBIT)
        (pack / "seeds/chart.bin").write_bytes(kwargs.pop("chart", CHART))
        (pack / "declarations.toml").write_text(
            '[kinds.piece]\nname = "pieces"\nfolder = "pieces"\n', encoding="utf-8")
        (pack / "pack.toml").write_text(pack_toml(**kwargs), encoding="utf-8")
        return pack

    def select(self, origin, pack, *, select=(), organisation=True):
        block = '\n[[packs]]\nid = "asteroid"\n'
        if origin == "git":
            block += (f'origin = "git"\nrepo = "https://example.invalid/asteroid.git"\n'
                      f'commit = "{"a" * 40}"\nsha256 = "{pack_digest(pack)}"\n'
                      'vendor = ".otto/packs/asteroid"\n')
        else:
            block += 'origin = "local"\npath = ".otto/packs/asteroid"\n'
        if select:
            block += "select = [" + ", ".join(f'"{name}"' for name in select) + "]\n"
        text = self.base + block
        (self.root / "otto.toml").write_text(text, encoding="utf-8")
        if organisation:
            self.pin(text)

    def pin(self, text=None, name="asteroid"):
        text = text if text is not None else (self.root / "otto.toml").read_text(encoding="utf-8")
        selection = templates.organisation_selection(name, packs=templates.workspace_packs(self.root))
        (self.root / "otto.toml").write_text(
            text + f'\n[organisation]\nname = "{name}"\nversion = "{selection.version}"\n'
                   f'sha256 = "{selection.sha256}"\n', encoding="utf-8")
        return selection

    def digest(self):
        return templates.organisation_selection(
            "asteroid", packs=templates.workspace_packs(self.root)).sha256


class SelectedTemplateTests(PackTemplateCase):
    def test_a_selected_template_works_from_configuration_to_upgrade(self):
        for origin in ("local", "git"):
            with self.subTest(origin=origin):
                self.setUp()
                pack = self.write_pack()
                self.select(origin, pack)
                packs = templates.workspace_packs(self.root)
                self.assertEqual(templates.organisation_templates(packs)["asteroid"].version, "3")

                # Reload: the workspace's own declaration resolves through the loader.
                workspace = load_workspace(self.root)
                selection = templates.organisation_selection("asteroid", packs=packs)
                self.assertEqual(workspace.config.organisation, selection)
                # Guidance: the pack's replaceable inventory and settings are effective.
                self.assertEqual(workspace.config.skills.replaceable,
                                 frozenset({"otto:workstreams/plan"}))
                self.assertEqual(workspace.config.settings["check-in-cadence"].value, 45)

                # Creation: pack-owned starter bytes, seed and append reach the files.
                files = templates.workspace_files(selection, packs=packs)
                self.assertEqual(files["agent/orbit.md"], ORBIT)
                self.assertEqual(files["charts/chart.bin"], CHART)
                self.assertTrue(files["README.md"].endswith(APPEND.encode()))
                self.assertIn(f'sha256 = "{selection.sha256}"', files["otto.toml"].decode())

                # Upgrade preview: both ends resolve from the same selection.
                bundle = templates.organisation_bundle("asteroid", packs=packs)
                text = (self.root / "otto.toml").read_text(encoding="utf-8")
                before, after, edited = upgrade_declaration(self.root, text, bundle, bundle, None)
                self.assertEqual(before.config.organisation, after.config.organisation)
                self.assertEqual(edited, text.encode())

    def test_discovery_is_not_activation(self):
        pack = self.write_pack()
        self.select("local", pack, organisation=False)
        self.assertIn("asteroid", templates.organisation_templates(templates.workspace_packs(self.root)))
        self.assertIsNone(load_workspace(self.root).config.organisation)


class CommandCallSiteTests(PackTemplateCase):
    """The commands an operator runs resolve the workspace's own composition."""

    def command(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = cli.main(["--root", str(self.root), *args])
        return status, out.getvalue(), err.getvalue()

    def select_asteroid(self):
        pack = self.write_pack()
        self.select("local", pack)
        return pack

    def test_guidance_show_reads_the_selected_packs_setting(self):
        self.select_asteroid()
        status, out, err = self.command("guidance", "show",
                                        "otto:settings?effective#check-in-cadence", "--json")
        self.assertEqual(status, 0, err)
        self.assertEqual(json.loads(out)["value"], 45)

    def test_the_upgrade_preview_resolves_both_ends_from_the_composition(self):
        self.select_asteroid()
        status, out, err = self.command("upgrade", "--owner", "README.md", "--intake", "README.md",
                                        "--authority", "README.md#direction")
        preview = json.loads(out)
        self.assertEqual((status, preview["refusals"]), (0, []), err)
        self.assertEqual(preview["context"]["before"]["organisation"]["name"], "asteroid")
        self.assertEqual(preview["context"]["after"]["organisation"]["name"], "asteroid")


class RefusalTests(PackTemplateCase):
    def test_an_excluded_template_is_refused(self):
        pack = self.write_pack(extra=(
            '\n[contributes.organisation_templates.comet]\nversion = "1"\n'
            'project_templates = []\nstarter_paths = []\n'))
        self.select("local", pack, select=("comet",), organisation=False)
        packs = templates.workspace_packs(self.root)
        self.assertEqual(sorted(set(templates.organisation_templates(packs)) & {"asteroid", "comet"}),
                         ["comet"])
        with self.assertRaisesRegex(ValueError, "unknown organisation template 'asteroid'"):
            templates.organisation_selection("asteroid", packs=packs)

    def test_a_duplicate_name_is_refused(self):
        # Against a shipped template of another pack...
        pack = self.write_pack(template="software")
        self.select("local", pack, organisation=False)
        with self.assertRaisesRegex(ValueError, "'software' is declared by both pack 'delivery'"):
            templates.organisation_templates(templates.workspace_packs(self.root))
        # ...and between two selected packs, refused by the composer.
        rival = self.root / ".otto/packs/rival"
        rival.mkdir(parents=True)
        (rival / "pack.toml").write_text(
            pack_toml(template="software").replace('id = "asteroid"', 'id = "rival"'),
            encoding="utf-8")
        text = (self.root / "otto.toml").read_text(encoding="utf-8")
        (self.root / "otto.toml").write_text(
            text + '\n[[packs]]\nid = "rival"\norigin = "local"\npath = ".otto/packs/rival"\n',
            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "name collision"):
            templates.workspace_packs(self.root).require_composable()

    def test_a_missing_resource_is_refused_before_any_file_is_projected(self):
        pack = self.write_pack(seed_source="seeds/absent.bin")
        self.select("local", pack, organisation=False)
        packs = templates.workspace_packs(self.root)
        with self.assertRaisesRegex(ValueError, "missing or unsafe organisation resource: seeds/absent.bin"):
            templates.organisation_selection("asteroid", packs=packs)

    def test_a_removed_pack_refuses_its_template_at_load(self):
        pack = self.write_pack()
        self.select("local", pack)
        self.assertEqual(load_workspace(self.root).config.organisation.name, "asteroid")
        text = (self.root / "otto.toml").read_text(encoding="utf-8")
        without = text.replace(
            '\n[[packs]]\nid = "asteroid"\norigin = "local"\npath = ".otto/packs/asteroid"\n', "")
        self.assertNotEqual(text, without)
        (self.root / "otto.toml").write_text(without, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unknown organisation template 'asteroid'"):
            load_workspace(self.root)

    def test_an_append_to_a_path_the_starter_never_writes_is_refused(self):
        pack = self.write_pack()
        text = (pack / "pack.toml").read_text(encoding="utf-8").replace(
            '[contributes.organisation_templates.asteroid.appends]\n"README.md"',
            '[contributes.organisation_templates.asteroid.appends]\n"nowhere.md"')
        (pack / "pack.toml").write_text(text, encoding="utf-8")
        self.select("local", pack, organisation=False)
        with self.assertRaisesRegex(ValueError, "appends to 'nowhere.md'"):
            templates.organisation_selection("asteroid", packs=templates.workspace_packs(self.root))

    def test_an_escaping_destination_is_refused(self):
        pack = self.write_pack(seed="../outside.md")
        self.select("local", pack, organisation=False)
        with self.assertRaisesRegex(ValueError, "relative path inside the workspace"):
            templates.organisation_selection("asteroid", packs=templates.workspace_packs(self.root))


class StarterIdentityTests(PackTemplateCase):
    """Changing only one starter-affecting datum is a verified change or a refusal."""

    def test_each_starter_datum_changes_the_verified_identity(self):
        pack = self.write_pack()
        self.select("local", pack, organisation=False)
        original = self.digest()
        variants = {
            "append prose": dict(append="\nSee orbit.\n"),
            "seed destination": dict(seed="charts/other.bin"),
            "non-document seed bytes": dict(chart=CHART + b"!"),
        }
        for label, change in variants.items():
            with self.subTest(change=label):
                self.write_pack(**change)
                self.assertNotEqual(self.digest(), original)
        self.write_pack()
        self.assertEqual(self.digest(), original)

    def test_a_recorded_pin_refuses_a_changed_starter(self):
        for label, change in {"append prose": dict(append="\nChanged.\n"),
                              "seed destination": dict(seed="elsewhere.bin"),
                              "seed bytes": dict(chart=b"other")}.items():
            with self.subTest(change=label):
                self.setUp()
                pack = self.write_pack()
                self.select("local", pack)
                load_workspace(self.root)
                # The pack is local, so editing it is a legitimate change the pin
                # must now refuse rather than certify.
                self.write_pack(**change)
                with self.assertRaisesRegex(ValueError, "sha256 does not match"):
                    load_workspace(self.root)


class ShippedStarterTests(unittest.TestCase):
    def test_only_the_recorded_shipped_starter_keeps_its_legacy_digest(self):
        entry = templates.ORGANISATION_CATALOGUE["software"]
        original = templates.organisation_selection("software")
        self.assertTrue(templates.compatible_starter("software", entry))
        changed = {
            "append prose": replace(entry, appends=(("README.md", "\nChanged.\n"), *entry.appends[1:])),
            "seed destination": replace(entry, seeds=((entry.seeds[0][0], "moved.md"), *entry.seeds[1:])),
            "dropped append": replace(entry, appends=entry.appends[:-1]),
        }
        for label, variant in changed.items():
            with self.subTest(change=label):
                self.assertFalse(templates.compatible_starter("software", variant))
                with patch.object(templates, "ORGANISATION_CATALOGUE", {"software": variant}):
                    self.assertNotEqual(templates.organisation_selection("software").sha256,
                                        original.sha256)

    def test_a_template_without_starter_data_digests_as_before(self):
        entry = templates.ORGANISATION_CATALOGUE["hub"]
        document = templates._digest_document("hub", entry)
        self.assertEqual(set(document), set(templates.DIGESTED_FIELDS))


if __name__ == "__main__":
    unittest.main()
