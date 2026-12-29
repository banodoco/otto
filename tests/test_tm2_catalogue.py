"""TM-2. Also run this file with the isolated wheel interpreter and -I."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from otto import cli, templates
from otto.config import load_workspace
from otto.records import load_records


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()
        self.root = self.outer / "sample"

    def command(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = cli.main(list(map(str, args)))
        self.assertEqual(result, status, (args, out.getvalue(), err.getvalue()))
        return err.getvalue() if status else out.getvalue()

    def test_empty_with_and_without_vision(self):
        for vision in (True, False):
            with self.subTest(vision=vision):
                root = self.outer / ("direction" if vision else "basic")
                self.command("new", root, *([] if vision else ["--without-vision"]))
                self.command("--root", root, "check")
                workspace = load_workspace(root)
                self.assertIsNone(workspace.config.organisation)
                self.assertEqual({kind.name for kind in workspace.record_kinds},
                                 {"vision", "pillar", "principle", "gap"} if vision else {"gap"})
                self.assertEqual([r.ref.kind for r in load_records(workspace).records],
                                 ["vision"] if vision else [])
                for path in ("README.md", "agent/start.md", "agent/stand-up.md",
                             "gaps/templates/gap.md", "otto-version.txt"):
                    self.assertTrue((root / path).is_file(), path)
                for path in ("vision.md", "vision/summary.md", "vision/templates/aspiration.md"):
                    self.assertEqual((root / path).exists(), vision, path)
                for path in ("projects", "agent-tests", "agent/triage.md", "releases",
                             "pipelines", ".github", ".generated", "templates"):
                    self.assertFalse((root / path).exists(), path)
                with self.assertRaisesRegex(ValueError, "declared generic project"):
                    templates.create_project(workspace, "unexpected")

    def test_installed_entries_and_their_record_resources(self):
        self.assertIn("projects", templates.ORGANISATION_CATALOGUE)
        for name, entry in templates.ORGANISATION_CATALOGUE.items():
            with self.subTest(name=name):
                root = self.outer / name
                args = ("new", root, "--template", name)
                preview = json.loads(self.command(*args, "--preview"))
                self.assertFalse(root.exists())
                selection = templates.organisation_selection(name)
                self.assertEqual(preview["context"]["organisation"], asdict(selection))
                self.assertEqual(selection.version, entry.version)
                self.assertRegex(selection.sha256, "^[0-9a-f]{64}$")
                self.command(*args, "--apply", preview["preview_id"])
                self.command("--root", root, "check")
                workspace = load_workspace(root)
                self.assertEqual(workspace.config.organisation, selection)
                for path in entry.starter_paths:
                    self.assertTrue((root / path).is_file(), path)
                for path in ("projects/templates", "templates", ".github/workflows"):
                    self.assertFalse((root / path).exists(), path)
                releases = root / "releases"
                if name == "software":
                    # The navigation index is seeded, but no release records are.
                    self.assertEqual(list(releases.iterdir()), [releases / "README.md"])
                    self.assertIn("<!-- block:delivery-map:start -->",
                                  (releases / "README.md").read_text(encoding="utf-8"))
                else:
                    self.assertFalse(releases.exists())
                inventory = templates.discover_templates(workspace)
                for project in entry.project_templates:
                    manifest = inventory[project]
                    self.assertEqual(manifest.owner, templates.PACKAGE_ROOT.resolve())
                    for path in (manifest.source, manifest.workstream,
                                 *(doc.source for doc in manifest.documents)):
                        self.assertTrue(path.is_relative_to(manifest.owner) and path.is_file(), path)
                    pack = templates.create_project(workspace, project, template=project)
                    for path in (*templates.COMMON, *(doc.path for doc in manifest.documents)):
                        self.assertTrue((pack / path).is_file(), path)
                self.command("--root", root, "views", "generate")
                self.command("--root", root, "check")

    def test_later_selection_is_explicit_and_new_never_adopts(self):
        root = self.root
        self.command("new", root, "--without-vision")
        declaration = root / "otto.toml"
        original = declaration.read_bytes()
        self.assertIn("already exists", self.command("new", root, "--template", "projects", status=1))
        self.assertEqual(declaration.read_bytes(), original)
        self.assertIsNone(load_workspace(root).config.organisation)

        # Model a deliberate local edit using a separately staged selection.
        # Merely having a project kind or changing an engine pin selects nothing.
        staged = self.outer / "staged"
        self.command("new", staged, "--template", "projects", "--without-vision")
        self.command("--root", staged, "check")
        chosen = (staged / "otto.toml").read_text()
        self.assertNotIn("vision.md", (staged / "agent/start.md").read_text())
        (root / "projects").mkdir()
        local = original + b'\n[kinds.project]\nname = "projects"\nfolder = "projects"\n'
        if "otto" not in tomllib.loads(original.decode()):
            local += b'\n[otto]\ncommit = "' + b'1' * 40 + b'"\n'
        declaration.write_bytes(local)
        self.assertIsNone(load_workspace(root).config.organisation)
        copy = root / "projects/templates/project/plan.md"
        copy.parent.mkdir(parents=True)
        copy.write_text("Old local content\n")
        self.command("--root", root, "check")
        self.assertEqual(declaration.read_bytes(), local)
        self.assertIsNone(load_workspace(root).config.organisation)
        selection = tomllib.loads(chosen)["organisation"]
        selected = "".join(f'{key} = "{value}"\n' for key, value in selection.items())
        declaration.write_bytes(local + b"\n[organisation]\n" + selected.encode())
        workspace = load_workspace(root)
        self.assertEqual(workspace.config.organisation, load_workspace(staged).config.organisation)
        pack = templates.create_project(workspace, "example")
        self.assertNotIn("Old local content", (pack / "plan.md").read_text())
        self.assertEqual(copy.read_text(), "Old local content\n")
        self.command("--root", root, "check")

    def test_later_selection_composes_the_declared_operating_model(self):
        # R1.3: a workspace that selects an organisation later resolves the
        # declared record inventory, not an empty skeleton. The selection is
        # the organisation record alone; no declaration is copied by hand.
        staged = self.outer / "staged-software"
        self.command("new", staged, "--template", "software", "--without-vision")
        created = load_workspace(staged)
        self.assertTrue({"release", "lane"} <= {kind.name for kind in created.record_kinds})
        self.command("--root", staged, "check")

        root = self.outer / "later-software"
        self.command("new", root, "--without-vision")
        # The composed model keeps the base project kind a fresh creation
        # writes; its directory is the workspace's to provide, exactly as the
        # existing later-selection fixture does.
        (root / "projects").mkdir()
        # The sanctioned adoption writes the organisation's copied resources
        # beside the selection; the composition itself only supplies the
        # declarations, so the fixture places the pipeline adoption copies.
        (root / "pipelines").mkdir()
        (root / "pipelines/delivery.toml").write_bytes(
            (staged / "pipelines/delivery.toml").read_bytes())
        declaration = root / "otto.toml"
        selection = tomllib.loads((staged / "otto.toml").read_text())["organisation"]
        record = "".join(f'{key} = "{value}"\n' for key, value in selection.items())
        declaration.write_bytes(declaration.read_bytes() + b"\n[organisation]\n" + record.encode())

        workspace = load_workspace(root)
        self.assertEqual(workspace.config.organisation, created.config.organisation)
        self.assertTrue({"release", "lane", "project"} <= {kind.name for kind in workspace.record_kinds})
        self.assertEqual({relation["name"] for relation in workspace.config.relation_kinds},
                         {"has-lane", "includes-project"})
        self.command("--root", root, "check")

    def test_later_selection_keeps_workspace_declarations(self):
        # R1.3: the workspace's own compact kind wins over the fragment's.
        staged = self.outer / "staged-software"
        self.command("new", staged, "--template", "software", "--without-vision")
        root = self.outer / "authored-lane"
        self.command("new", root, "--without-vision")
        (root / "projects").mkdir()
        declaration = root / "otto.toml"
        local = declaration.read_bytes() + (
            b'\n[kinds.lane]\nname = "my-lanes"\nfiles = ["my-lanes/*.md"]\n')
        selection = tomllib.loads((staged / "otto.toml").read_text())["organisation"]
        record = "".join(f'{key} = "{value}"\n' for key, value in selection.items())
        declaration.write_bytes(local + b"\n[organisation]\n" + record.encode())

        workspace = load_workspace(root)
        lane = next(kind for kind in workspace.record_kinds if kind.name == "lane")
        self.assertEqual(lane.files, ("my-lanes/*.md",))

    def test_later_selection_folder_is_filled_afterwards(self):
        # R1.3: the organisation supplies the project kind, so its folder is the
        # organisation's model, not a directory the workspace promised. A later
        # selection with no projects/ still resolves the declared model and
        # passes check; records appear once the workspace fills the folder.
        staged = self.outer / "staged-software"
        self.command("new", staged, "--template", "software", "--without-vision")
        root = self.outer / "empty-software"
        self.command("new", root, "--without-vision")
        self.assertFalse((root / "projects").exists())
        for source, target in templates.ORGANISATION_CATALOGUE["software"].copies:
            copy = root / target
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes((templates.PACKAGE_ROOT / source).read_bytes())
        declaration = root / "otto.toml"
        selection = tomllib.loads((staged / "otto.toml").read_text())["organisation"]
        record = "".join(f'{key} = "{value}"\n' for key, value in selection.items())
        declaration.write_bytes(declaration.read_bytes() + b"\n[organisation]\n" + record.encode())

        workspace = load_workspace(root)
        self.assertIn("project", {kind.name for kind in workspace.record_kinds})
        self.assertEqual(workspace.sources["project"], ())
        self.command("--root", root, "check")

        pack = templates.create_project(workspace, "example")
        self.assertEqual(pack, root / "projects/example")
        self.assertEqual(load_workspace(root).sources["project"], ("projects/example/plan.md",))
        self.command("--root", root, "check")

    def test_unknown_partial_or_changed_selection_refuses(self):
        for invalid in ("", "standard", "loop", "../projects", "projects@main"):
            self.assertIn("unknown organisation", self.command("new", self.root, "--template",
                                                               invalid, status=1))
            self.assertFalse(self.root.exists())
        self.command("new", self.root, "--template", "projects")
        declaration = self.root / "otto.toml"
        original = declaration.read_text()
        # Creation also writes the pack selection the template came from
        # (``[[packs]]``), so only the ``[organisation]`` pin is taken here: each
        # subtest corrupts one field of the pin, not the selection beside it.
        before, section = original.split("[organisation]")
        section = section.split("\n[[packs]]")[0]
        for bad in (section.replace('"projects"', '"absent"'), section.replace('"1"', '"2"'),
                    section.replace('sha256 = "', 'sha256 = "0'), '\nname = "projects"\n',
                    '\nsource = "other"\n' + section):
            with self.subTest(section=bad):
                declaration.write_text(before + "[organisation]" + bad)
                with self.assertRaisesRegex(ValueError, "otto.toml.*organisation"):
                    load_workspace(self.root)

    def test_missing_resource_and_changed_content(self):
        root = self.outer / "assets"
        for folder in ("templates", "guidance"):
            shutil.copytree(templates.PACKAGE_ROOT / folder, root / folder)
        original = templates.organisation_selection("projects")
        self.assertEqual(templates.organisation_selection("projects", package_root=root), original)
        source = root / "templates/loop/rounds.md"
        source.write_bytes(source.read_bytes() + b"\nChanged\n")
        self.assertNotEqual(templates.organisation_selection("projects", package_root=root), original)
        source.unlink()
        with self.assertRaisesRegex(ValueError, "missing document source"):
            templates.organisation_selection("projects", package_root=root)

    def test_unverified_pin_refuses_before_writing(self):
        with patch("otto.engine.repo_setup._verify_release_pin",
                   side_effect=ValueError("incorrect Otto release pin")):
            error = self.command("new", self.root, "--pin-commit", "1" * 40,
                                 "--pin-tag", "v1", "--template", "projects", status=1)
        self.assertIn("incorrect Otto release pin", error)
        self.assertFalse(self.root.exists())

    def test_installed_source_pin_is_separate_from_selection(self):
        commit = "2" * 40
        evidence = cli._setup_package()
        evidence["installed_vcs_commit"] = commit
        with (patch("otto.bootstrap.workspace_setup._setup_package", return_value=evidence),
              patch("otto.engine.repo_setup._setup_package", return_value=evidence)):
            conflict = self.command("new", self.root, "--pin-commit", "3" * 40,
                                    "--pin-tag", "v1", status=1)
            self.assertIn("contradicts", conflict)
            self.assertFalse(self.root.exists())
            self.command("new", self.root)
        config = load_workspace(self.root).config
        self.assertEqual(config.otto.commit, commit)
        self.assertIsNone(config.otto.tag)
        self.assertIsNone(config.organisation)

    def test_commit_only_pin_adopts_under_candidate_only(self):
        # R1.9: an unqualified local creation records a commit-only [otto] pin
        # (no release tag). Populated setup must accept that compatible form,
        # while a release claim or CI setup still requires a verified tag.
        root = self.outer / "commit-only"
        self.command("new", root)
        (root / "agent/triage.md").write_bytes(b"# Triage\n\nlocal intake record\n")
        run = ["git", "-C", str(root), "-c", "user.name=Fixture",
               "-c", "user.email=fixture@example.invalid"]
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run([*run, "add", "."], check=True)
        subprocess.run([*run, "commit", "-qm", "commit-only scratch workspace"], check=True)
        commit = "b" * 40
        declaration = root / "otto.toml"
        declaration.write_bytes(declaration.read_bytes() + f'\n[otto]\ncommit = "{commit}"\n'.encode())
        self.assertEqual(load_workspace(root).config.otto.commit, commit)
        self.assertIsNone(load_workspace(root).config.otto.tag)

        args = ("--root", root, "setup", "--repo-root", root,
                "--owner", "README.md", "--intake", "agent/triage.md", "--candidate")
        preview = json.loads(self.command(*args))
        self.assertEqual(preview["package"]["declared_pin"], {"commit": commit})
        self.assertIsNone(preview["package"]["verified_tag_commit"])
        self.assertEqual(preview["package"]["qualification"], "candidate")
        result = json.loads(self.command(*args, "--apply", preview["preview_id"]))
        self.assertIn(result["status"], ("applied", "no-op"))

        # A commit-only pin is --candidate only; a release claim still refuses.
        self.assertIn("tagged Otto pin", self.command(*args[:-1], status=1))
        # CI keeps demanding a verified release tag even with --candidate.
        self.assertIn("CI setup requires an exact verified release pin",
                      self.command(*args, "--ci", status=1))

    def test_preview_cannot_switch_templates(self):
        preview = json.loads(self.command("new", self.root, "--preview"))
        self.assertIsNone(preview["context"]["organisation"])
        self.command("new", self.root, "--template", "projects", "--apply",
                     preview["preview_id"], status=1)
        self.assertFalse(self.root.exists())

    def _inherited_operating_docs(self, root):
        records = json.loads(self.command("--root", root, "guidance", "list", "--json"))
        return [row for row in records
                if row["origin"] == "otto" and row["kind"] in ("role", "workstream")]

    def test_empty_base_keeps_operating_guidance_available_but_inactive(self):
        # R1.7: an empty base has no operating model. Its inherited roles and
        # workstreams stay available for inspection while none is active and no
        # operating skill is generated until a template is deliberately chosen.
        root = self.outer / "empty-model"
        self.command("new", root, "--without-vision")
        self.command("--root", root, "check")
        inherited = self._inherited_operating_docs(root)
        self.assertTrue(inherited)
        self.assertTrue(all(row["effective"] for row in inherited))
        self.assertFalse(any(row["active"] for row in inherited))
        self.command("--root", root, "skills", "build")
        output = root / load_workspace(root).skill_config.output
        generated = {path.name for path in output.iterdir()}
        self.assertTrue(generated)
        self.assertFalse(generated & {row["skill_name"] for row in inherited if row["skill_name"]})

    def test_selection_activates_the_declared_operating_model(self):
        # R1.7: choosing an organisation makes its declared roles and workstreams
        # active and generates their operating skills; the same texts stay
        # available and ungenerated in an empty base.
        root = self.outer / "chosen-model"
        self.command("new", root, "--template", "projects", "--without-vision")
        inherited = self._inherited_operating_docs(root)
        self.assertTrue(inherited)
        self.assertTrue(all(row["active"] for row in inherited))
        self.command("--root", root, "skills", "build")
        output = root / load_workspace(root).skill_config.output
        self.assertTrue({row["skill_name"] for row in inherited if row["skill_name"]}
                        <= {path.name for path in output.iterdir()})


if __name__ == "__main__":
    unittest.main()
