"""Source proof for TM-4. The second release is a disposable package fixture."""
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


class InheritanceTests(unittest.TestCase):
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
        self.assets = self.outer / "assets"
        # The fixture is the shipped asset tree, so it carries every folder the
        # package ships -- including `docs/`, which the guidance links into.
        for folder in ("templates", "guidance", "docs"):
            shutil.copytree(templates.PACKAGE_ROOT / folder, self.assets / folder)
        for module in (templates, cli):
            self.enterContext(patch.object(module, "PACKAGE_ROOT", self.assets))
        first = templates.ORGANISATION_CATALOGUE["projects"]
        cadence, size = first.settings
        self.second = replace(first, version="2", settings=(
            replace(cadence, default=30), replace(size, default=8)))
        self.previous = Path(templates.__file__).resolve().parent

    @contextmanager
    def release_two(self, **changes):
        entries = {"projects": replace(self.second, **changes)}
        # A normal in-place upgrade retains the canonical generated repo links.
        settings = self.assets / "guidance/settings.md"
        plan = self.assets / "guidance/workstreams/plan.md"
        inputs = self.assets / "templates/project/inputs.md"
        original = {p: p.read_bytes() for p in (settings, plan, inputs)}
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
            settings.write_text(settings.read_text().replace("Hourly.", "Every thirty minutes.")
                                .replace("At most ten lines", "At most eight lines"))
            plan.write_text(plan.read_text() + "\nReconfirm the current owner before resuming.\n")
            inputs.write_text(inputs.read_text() + "\nRecord the decision date.\n")
            with patch.object(templates, "_declared_template", second_release):
                yield
        finally:
            for path, content in original.items():
                path.write_bytes(content)

    def populated(self, name, override=None):
        repo = self.outer / name
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        root = repo / "work"
        self.command("new", root, "--template", "projects")
        project = templates.create_project(load_workspace(root), "held")
        (project / "inputs.md").write_text((project / "inputs.md").read_text() +
                                           "\nDecision D1 permits the pin update only.\n")
        tasks = project / "tasks.md"
        tasks.write_text(tasks.read_text().replace(
            "| Focused proof |\n| --- | --- | --- | --- | --- |\n| | | | | |",
            "| Focused proof | Progress |\n| --- | --- | --- | --- | --- | --- |\n"
            "| R-1 Review | S | — | Plan | Report | [ ] HOLD, rounds used 1/1 |"))
        declaration = root / "otto.toml"
        text = declaration.read_text()
        if "[otto]" not in text:
            text += '\n[otto]\ncommit = "' + "1" * 40 + '"\n'
        if override is not None:
            text += f"\n[organisation.overrides]\ncheck-in-cadence = {override}  # local choice\n"
        declaration.write_bytes(text.replace('version = "1"', "version = '1' # selected")
                                .replace("\n", "\r\n").encode())
        if override is not None:
            # Role skills show the effective cadence and its source.
            self.command("--root", root, "skills", "build")
        copy = root / "projects/templates/project/plan.md"
        copy.parent.mkdir(parents=True)
        copy.write_text("Old local copy, no authority.\n")
        return root

    def upgrade(self, root, *args, status=0):
        return self.command("--root", root, "upgrade", "--owner", "projects/held/plan.md",
                            "--intake", "projects/held/inputs.md", "--authority", "inputs.md#D1",
                            "--previous-package", self.previous, *args, status=status)

    def settings(self, root):
        return json.loads(self.command("--root", root, "settings"))

    def snapshot(self, root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                if p.is_file() and not p.is_symlink()}

    def test_two_populated_workspaces_preview_apply_repeat_and_remove_override(self):
        inherited = self.populated("inherited")
        local = self.populated("explicit", 15)
        initial = self.settings(inherited)
        self.assertEqual(initial["organisation"], self.settings(local)["organisation"])
        for root, explicit in ((inherited, False), (local, True)):
            with self.subTest(root=root):
                original = self.snapshot(root)
                self.assertIn(b"HOLD, rounds used 1/1", original["projects/held/tasks.md"])
                self.command("--root", root, "check")
                old = self.settings(root)
                source = "otto.toml:organisation.overrides.check-in-cadence"
                old_setting = old["settings"]["check-in-cadence"]
                self.assertEqual(old_setting["value"], 15 if explicit else 60)
                self.assertEqual(old_setting["source"], source if explicit else
                                 "projects@1:otto:settings#check-in-cadence")
                with self.release_two():
                    preview = json.loads(self.upgrade(root, "--preview", "--template-version", "2"))
                    self.assertEqual(self.snapshot(root), original)
                    context = preview["context"]
                    self.assertEqual(context["before"]["settings"], old["settings"])
                    self.assertEqual([e["path"] for e in preview["effects"]], ["work/otto.toml"])
                    self.assertIn("work/projects/templates/project/plan.md", preview["preserved"])
                    self.assertEqual({c["key"] for c in context["changes"] if c["section"] == "resources"},
                                     {"guidance/settings.md", "guidance/workstreams/plan.md",
                                      "templates/project/inputs.md"})
                    guidance = next(c for c in context["changes"] if c["key"] == "guidance/workstreams/plan.md")
                    self.assertIn("+Reconfirm the current owner before resuming.\n", guidance["diff"])
                    self.assertEqual(context["retained_overrides"], {
                        "check-in-cadence": {"value": 15, "default_changed": True}} if explicit else {})
                    applied = json.loads(self.upgrade(root, "--apply", preview["preview_id"],
                                                      "--template-version", "2"))
                    self.assertEqual(applied["status"], "applied")
                    self.assertEqual(applied["completed"], ["work/otto.toml"])
                    new = self.settings(root)
                    self.assertEqual(new["settings"], context["after"]["settings"])
                    self.assertEqual(new["otto"], old["otto"])
                    cadence = new["settings"]["check-in-cadence"]
                    self.assertEqual(cadence["value"], 15 if explicit else 30)
                    self.assertEqual(cadence["source"], source if explicit else
                                     "projects@2:otto:settings#check-in-cadence")
                    self.assertEqual(cadence["consumer"], "otto:workstreams/check-in#report-by-role")
                    self.assertEqual(new["settings"]["status-size"]["value"], 8)
                    self.assertEqual(new["settings"]["status-size"]["source"],
                                     "projects@2:otto:settings#status-size")
                    expected = original["otto.toml"].replace(b"version = '1'", b"version = '2'").replace(
                        old["organisation"]["sha256"].encode(), new["organisation"]["sha256"].encode())
                    self.assertEqual(self.snapshot(root), {**original, "otto.toml": expected})
                    self.assertIn(".generated/skills/otto-plan/SKILL.md", context["generated_refresh"])
                    self.command("--root", root, "skills", "build")
                    self.command("--root", root, "check")
                    repeat = json.loads(self.upgrade(root))
                    self.assertEqual(repeat["effects"], [])
                    self.assertEqual(repeat["context"]["changes"], [])
                    self.assertEqual(repeat["context"]["generated_refresh"], {})
                    self.assertEqual(json.loads(self.upgrade(root, "--apply", repeat["preview_id"]))["status"],
                                     "no-op")
                    if explicit:
                        declaration = root / "otto.toml"
                        declaration.write_bytes(expected.replace(
                            b"check-in-cadence = 15  # local choice\r\n", b""))
                        self.assertEqual(self.settings(root)["settings"], self.settings(inherited)["settings"])
                    fresh = templates.create_project(load_workspace(root), "later", package_root=self.assets)
                    self.assertIn("Record the decision date.", (fresh / "inputs.md").read_text())

    def test_refuse_unavailable_and_incompatible_targets_before_writing(self):
        root = self.populated("local", 60)  # Equal to the original default is still explicit.
        original = self.snapshot(root)
        cadence, size = self.second.settings
        for changes, message in (
                ({"settings": (size,)}, "unavailable setting"),
                ({"settings": (replace(cadence, overridable=False), size)}, "unavailable setting"),
                ({"settings": (replace(cadence, unit="hours"), size)}, "incompatible setting"),
                ({"project_templates": ("standard",)}, "separate record migration")):
            with self.subTest(changes=changes), self.release_two(**changes):
                self.assertIn(message, self.upgrade(root, "--apply", "anything", status=1))
                self.assertEqual(self.snapshot(root), original)
        with self.release_two():
            self.assertIn("unavailable organisation", self.upgrade(root, "--template-version", "main", status=1))
            preview = json.loads(self.upgrade(root))
            self.assertEqual(preview["context"]["after"]["settings"]["check-in-cadence"]["value"], 60)
        self.assertEqual(self.snapshot(root), original)

    def test_stale_preview_and_foreign_target(self):
        root = self.populated("stale", 15)
        with self.release_two():
            for path in (root / "projects/held/tasks.md", self.assets / "guidance/workstreams/plan.md"):
                preview = json.loads(self.upgrade(root))
                path.write_bytes(path.read_bytes() + b"\nNew obligation\n")
                original = self.snapshot(root)
                result = json.loads(self.upgrade(root, "--apply", preview["preview_id"], status=1))
                self.assertEqual(result["status"], "refused")
                self.assertEqual(self.snapshot(root), original)
            preview = json.loads(self.upgrade(root))
            (root / "vision/summary.md").write_text("Authored summary\n")
            original = self.snapshot(root)
            self.assertIn("ownership marker", self.upgrade(root, "--apply", preview["preview_id"], status=1))
            self.assertEqual(self.snapshot(root), original)

    def test_invalid_declarations_and_ambiguous_replacement(self):
        root = self.populated("invalid")
        declaration = root / "otto.toml"
        original = declaration.read_text()
        for extra, error in (
            ("[organisation.overrides]\nunknown = 1", "unavailable setting"),
            ("[organisation.overrides]\nstatus-size = true", "positive integer"),
            ("[organisation.overrides]\ncheck-in-cadence = 0", "positive integer"),
            ('[guidance.replacements]\n"otto:operating-contract" = "workspace:sample:rules"', "does not allow"),
            ('[guidance.replacements]\n"otto:workstreams/plan" = "workspace:sample:x"\n'
             '"otto:workstreams/iterate" = "workspace:sample:x"', "ambiguous guidance replacement"),
        ):
            with self.subTest(extra=extra):
                declaration.write_text(original + "\n" + extra + "\n")
                before = self.snapshot(root)
                with self.assertRaisesRegex(ValueError, error):
                    load_workspace(root)
                self.assertIn(error, self.upgrade(root, status=1))
                self.assertEqual(self.snapshot(root), before)

    def test_require_the_exact_previous_resources_and_compatible_common_shape(self):
        root = self.populated("history")
        original = self.snapshot(root)
        with self.release_two():
            failure = self.command("--root", root, "upgrade", "--owner", "README.md",
                                   "--intake", "vision.md", "--authority", "D1", status=1)
            self.assertIn("cannot resolve pinned resources", failure)
            with (self.assets / "templates/project/inputs.md").open("a") as stream:
                stream.write("\n## New required heading\n")
            self.assertIn("incompatible common pack", self.upgrade(root, status=1))
            self.assertEqual(self.snapshot(root), original)

    def test_refuse_moved_package_with_existing_generated_links(self):
        root = self.populated("moved")
        original = self.snapshot(root)
        with self.release_two():
            moved = self.outer / "other-install"
            shutil.copytree(self.assets, moved)
            with patch.object(templates, "PACKAGE_ROOT", moved), patch.object(cli, "PACKAGE_ROOT", moved):
                self.assertIn("canonical repo link", self.upgrade(root, status=1))
        self.assertEqual(self.snapshot(root), original)

    def test_retained_replacement_requires_permission_and_real_target(self):
        root = self.populated("replacement")
        source = "otto:workstreams/plan"
        target = "workspace:work:shared/workstreams/write"
        with (root / "otto.toml").open("a") as stream:
            stream.write(f'\n[guidance.replacements]\n"{source}" = "{target}"\n')
        with self.release_two():
            self.assertIn("invalid guidance replacement", self.upgrade(root, status=1))
        local = root / "agent/shared/workstreams/write.md"
        local.parent.mkdir(parents=True)
        local.write_text("""---
description: Prepare the local brief.
skill: true
---
# Prepare the brief
## When to use
Before writing.
## Outcome
A local brief.
## Inputs
The product request.
## Procedure
Draft the product brief.
## Completion
The owner approves the brief.
""")
        with self.release_two(replaceable=()):
            self.assertIn("does not allow replacing", self.upgrade(root, status=1))
        with self.release_two():
            preview = json.loads(self.upgrade(root))
            self.assertEqual(preview["context"]["retained_replacements"][source]["target"], target)
            self.upgrade(root, "--apply", preview["preview_id"])
            self.assertEqual(load_workspace(root).skill_config.replacements, ((source, target),))

    def test_engine_pin_is_separate_and_requires_observed_provenance(self):
        root = self.populated("engine", 15)
        original = self.snapshot(root)
        prior = self.settings(root)
        proposed = "2" * 40
        args = ("--pin-commit", proposed)
        self.assertIn("installed Otto VCS provenance", self.upgrade(root, *args, status=1))
        self.assertEqual(self.snapshot(root), original)
        # Simulate the evidence boundary only. This is not an installed-package proof.
        evidence = cli._setup_package()
        evidence["installed_vcs_commit"] = proposed
        with (patch("otto.bootstrap.workspace_setup._setup_package", return_value=evidence),
              patch("otto.engine.repo_setup._setup_package", return_value=evidence)):
            preview = json.loads(self.upgrade(root, *args))
            self.assertEqual(preview["context"]["changes"], [
                {"section": "otto", "key": "commit", "before": prior["otto"]["commit"], "after": proposed}])
            result = json.loads(self.upgrade(root, *args, "--apply", preview["preview_id"]))
            self.assertEqual(result["status"], "applied")
        self.assertEqual(self.settings(root), {**prior, "otto": {"commit": proposed, "tag": None}})

    def test_unpinned_candidate_cannot_apply_a_template_change(self):
        root = self.populated("unpinned")
        declaration = root / "otto.toml"
        declaration.write_bytes(declaration.read_bytes().split(b"[otto]")[0])
        original = self.snapshot(root)
        with self.release_two():
            self.assertIn("exact Otto commit", self.upgrade(root, "--apply", "anything", status=1))
        self.assertEqual(self.snapshot(root), original)

    def test_no_execution_or_effect_on_stale_override_or_protected_input(self):
        root = self.populated("protected", 15)
        protected = root / ".env"
        protected.write_bytes(b"fixture")
        with self.release_two():
            preview = json.loads(self.upgrade(root))
            self.assertNotIn("work/.env", preview["preserved"])
            declaration = root / "otto.toml"
            declaration.write_bytes(declaration.read_bytes().replace(b"= 15 ", b"= 20 "))
            original = self.snapshot(root)
            result = json.loads(self.upgrade(root, "--apply", preview["preview_id"], status=1))
            self.assertEqual(result["status"], "refused")
            self.assertIn("protected", self.upgrade(root, "--protect-path", "work/otto.toml", status=1))
            self.assertEqual(self.snapshot(root), original)

    def test_same_version_procedure_change_is_diffed_not_concealed(self):
        """R1.4: an inherited procedure change within one template version, with
        no workspace file otherwise changed, is diffed and left for resolution
        rather than concealed by a selection digest that omits it."""
        root = self.populated("procedure")
        original = self.snapshot(root)
        procedure = self.assets / "guidance/workstreams/check-in.md"
        before = procedure.read_text()
        # The consumer keeps its anchors and setting links; only its body moves.
        procedure.write_text(before + "\nRecord the owner before resuming.\n")
        try:
            preview = json.loads(self.upgrade(root, "--preview"))
        finally:
            procedure.write_text(before)
        self.assertEqual(self.snapshot(root), original)
        changes = {c["key"]: c for c in preview["context"]["changes"]
                   if c["section"] == "resources"}
        self.assertIn("guidance/workstreams/check-in.md", changes)
        change = changes["guidance/workstreams/check-in.md"]
        self.assertTrue(change["inherited"])
        self.assertTrue(change["requires_resolution"])
        self.assertIn("+Record the owner before resuming.\n", change["diff"])
        self.assertIn(change["summary"], preview["context"]["inherited_changes"])

    def test_legacy_selection_refuses_without_a_previous_package(self):
        """R1.4: a projects@1 pin whose digest omits its inherited procedures
        cannot be certified unchanged against the installed bundle alone, so a
        preview without --previous-package is refused rather than reported as
        zero changes."""
        root = self.populated("legacy")
        original = self.snapshot(root)
        failure = self.command("--root", root, "upgrade", "--owner", "projects/held/plan.md",
                               "--intake", "projects/held/inputs.md", "--authority", "inputs.md#D1",
                               "--preview", status=1)
        self.assertIn("--previous-package", failure)
        self.assertEqual(self.snapshot(root), original)

    def test_non_consumer_inherited_procedure_is_diffed(self):
        """R1.4: an inherited procedure outside the settings consumers is in
        the projects@1 diff when the previous package is supplied, rather than
        staying invisible."""
        root = self.populated("reviewed")
        original = self.snapshot(root)
        procedure = self.assets / "guidance/workstreams/review.md"
        before = procedure.read_text()
        procedure.write_text(before + "\nReconfirm the reviewer before resuming.\n")
        try:
            preview = json.loads(self.upgrade(root, "--preview"))
        finally:
            procedure.write_text(before)
        self.assertEqual(self.snapshot(root), original)
        changes = {c["key"]: c for c in preview["context"]["changes"]
                   if c["section"] == "resources"}
        self.assertIn("guidance/workstreams/review.md", changes)
        change = changes["guidance/workstreams/review.md"]
        self.assertTrue(change["inherited"])
        self.assertTrue(change["requires_resolution"])
        self.assertIn("+Reconfirm the reviewer before resuming.\n", change["diff"])
        self.assertIn(change["summary"], preview["context"]["inherited_changes"])


if __name__ == "__main__":
    unittest.main()
