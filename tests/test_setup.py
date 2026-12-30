"""F-3 scratch setup, preservation and recovery contract.

All Git writes are in temporary local repositories. The tag response is an
explicit fixture, never a live installation or proof of a release.
"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto import cli
from otto.config import load_workspace


class SetupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.outer = Path(directory.name).resolve()

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(map(str, args)))
        return code, out.getvalue(), err.getvalue()

    def test_setup_root_rejects_caller_supplied_symlink(self):
        target = self.outer / "target"
        target.mkdir()
        link = self.outer / "linked-root"
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "must not traverse symlinks"):
            cli._setup_root(link / "workspace")

    def ok(self, *args):
        result = self.invoke(*args)
        self.assertEqual(result[0], 0, result)
        return result[1]

    def git(self, root, *args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    def repo(self, path):
        path.mkdir()
        self.git(path, "init", "-q")
        (path / "local-note.txt").write_bytes(b"preserve local repository evidence\r\n")
        self.git(path, "add", "local-note.txt")
        self.git(path, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "scratch fixture")
        return path

    def snapshot(self, root):
        result = {}
        for path in root.rglob("*"):
            relative = path.relative_to(root)
            if ".git" in relative.parts:
                continue
            if path.is_symlink():
                result[relative.as_posix()] = ("link", str(path.readlink()))
            elif path.is_file():
                result[relative.as_posix()] = ("file", path.read_bytes())
        return result

    def test_fresh_preview_apply_root_and_vision_off(self):
        root = self.outer / "root"
        preview = json.loads(self.ok("new", root, "--preview"))
        self.assertFalse(root.exists())
        self.assertEqual(preview["context"]["owner_go"], "not established")
        self.assertIsNone(preview["package"]["verified_tag_commit"])
        self.assertEqual(preview["package"]["qualification"], "candidate")
        self.assertIn("vision/summary.md", [item["path"] for item in preview["effects"]])
        result = json.loads(self.ok("new", root, "--apply", preview["preview_id"]))
        self.assertEqual(result["status"], "applied")
        self.assertEqual(set(result["completed"]), {e["path"] for e in preview["effects"]})
        # TM-1 §§4.1–4.2. Fresh setup supplies direction alone. The project
        # declaration and intake scaffold require a deliberate selection.
        workspace = load_workspace(root)
        self.assertIsNone(workspace.config.organisation)
        self.assertNotIn("project", {kind.name for kind in workspace.record_kinds})
        self.assertFalse((root / ".github/ISSUE_TEMPLATE/intake.md").exists())
        self.assertEqual(self.invoke("--root", root, "check"), (0, "", ""))
        before = self.snapshot(root)
        failed = self.invoke("new", root)
        self.assertEqual(failed[0], 1)
        self.assertIn("destination already exists", failed[2])
        self.assertEqual(self.snapshot(root), before)

        off = self.outer / "off"
        self.ok("new", off, "--template", "projects", "--without-vision")
        self.assertFalse((off / "vision").exists())
        self.assertFalse((off / "vision.md").exists())
        self.assertEqual(self.invoke("--root", off, "check"), (0, "", ""))
        self.assertEqual({k.name for k in load_workspace(off).record_kinds}, {"gap", "project"})

    def test_nested_preview_places_root_intake_and_preserves_source(self):
        repo = self.repo(self.outer / "nested-repo")
        workspace = repo / "work" / "notes"
        before = self.snapshot(repo)
        args = ("new", workspace, "--template", "projects", "--repo-root", repo)
        preview = json.loads(self.ok(*args, "--preview"))
        self.assertEqual(self.snapshot(repo), before)
        self.assertEqual(preview["repository_root"], str(repo))
        self.assertEqual(preview["workspace_root"], str(workspace))
        self.assertEqual(preview["source"]["head"], self.git(repo, "rev-parse", "HEAD"))
        self.assertEqual(preview["source"]["tree"], self.git(repo, "rev-parse", "HEAD^{tree}"))
        paths = {e["path"] for e in preview["effects"]}
        self.assertIn(".github/ISSUE_TEMPLATE/intake.md", paths)
        self.assertIn("work/notes/otto.toml", paths)
        self.assertNotIn("work/notes/.github/ISSUE_TEMPLATE/intake.md", paths)
        result = json.loads(self.ok(*args, "--apply", preview["preview_id"]))
        self.assertEqual(result["status"], "applied")
        self.assertEqual(self.snapshot(repo)["local-note.txt"], before["local-note.txt"])
        self.assertFalse((workspace / ".github").exists())
        self.assertEqual(self.invoke("--root", workspace, "check"), (0, "", ""))

    def test_nested_foreign_root_file_refuses_before_creating_workspace(self):
        repo = self.repo(self.outer / "foreign")
        foreign = repo / ".github/ISSUE_TEMPLATE/intake.md"
        foreign.parent.mkdir(parents=True)
        foreign.write_bytes(b"our authored issue intake")
        before = self.snapshot(repo)
        workspace = repo / "notes"
        args = ("new", workspace, "--template", "projects", "--repo-root", repo)
        code, out, err = self.invoke(*args, "--preview")
        self.assertEqual(code, 1, (out, err))
        preview = json.loads(out)
        self.assertTrue(preview["refusals"])
        code, out, err = self.invoke(*args, "--apply", preview["preview_id"])
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(json.loads(out)["status"], "refused")
        self.assertFalse(workspace.exists())
        self.assertEqual(self.snapshot(repo), before)

    def test_release_pin_refusal_and_root_ci_preview(self):
        repo = self.repo(self.outer / "ci")
        workspace = repo / "dev-notes"
        commit, tag = "1" * 40, "v0.3.0"
        real_run = subprocess.run

        def advertised(argv, **kwargs):
            if argv[:2] == ["git", "ls-remote"]:
                self.assertEqual(argv[3], cli._OTTO_REPOSITORY)
                return subprocess.CompletedProcess(argv, 0,
                    f"{'2' * 40}\trefs/tags/{tag}\n{commit}\trefs/tags/{tag}^{{}}\n", "")
            return real_run(argv, **kwargs)

        with patch("otto.engine.repo_setup.subprocess.run", side_effect=advertised):
            new = ("new", workspace, "--template", "projects", "--repo-root", repo, "--ci")
            failed = self.invoke(*new, "--pin-commit", "3" * 40, "--pin-tag", tag)
            self.assertEqual(failed[0], 1, failed)
            self.assertIn("incorrect Otto release pin", failed[2])
            self.assertFalse(workspace.exists())
            args = (*new, "--pin-commit", commit, "--pin-tag", tag)
            preview = json.loads(self.ok(*args, "--preview"))
            self.assertEqual(preview["package"]["verified_tag_commit"], commit)
            self.assertEqual(preview["package"]["qualification"], "candidate")
            self.assertIsNone(preview["package"]["artifact_sha256"])
            self.assertFalse((repo / ".github").exists())
            result = json.loads(self.ok(*args, "--apply", preview["preview_id"]))
            self.assertEqual(result["status"], "applied")
            workflow = (repo / ".github/workflows/otto-workspace.yml").read_text()
            self.assertIn('working-directory: "dev-notes"', workflow)
            self.assertIn("contents: read", workflow)
            self.assertIn("persist-credentials: false", workflow)
            self.assertIn("_verify_release_pin(pin.get('commit'), pin.get('tag'))", workflow)
            self.assertIn("pin['commit']", workflow)
            self.assertIn("otto skills build", workflow)
            self.assertIn("otto check", workflow)
            self.assertFalse((workspace / ".github/workflows").exists())
            self.assertEqual(load_workspace(workspace).config.otto.commit, commit)

            # A matching tag cannot promote the development package itself.
            refusal = self.invoke("--root", workspace, "setup", "--repo-root", repo,
                                  "--owner", "README.md", "--intake", "agent/triage.md")
            self.assertEqual(refusal[0], 1, refusal)
            self.assertIn("verified release install required", refusal[2])

    def populated(self):
        root = self.outer / "populated"
        self.ok("new", root, "--template", "projects")
        self.git(root, "init", "-q")
        # A local project, historical receipt, and hold remain entirely owned
        # by the caller. This fixture does not enroll or authorize a delivery.
        project = root / "projects" / "sample"
        project.mkdir()
        for name, data in {
            "plan.md": b"# Sample\n\n**Status:** queued\n",
            "tasks.md": b"# Tasks\n\n| A-1 | held | prior proof |\n",
            "inputs.md": b"# Inputs\n\nOwner GO pending; preserve receipt R-1.\n",
            "prior-evidence.txt": b"Historical receipt, exact bytes.\r\n",
        }.items():
            (project / name).write_bytes(data)
        self.git(root, "add", ".")
        self.git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "populated scratch workspace")
        return root

    def test_populated_setup_noop_and_stale_preview(self):
        root = self.populated()
        args = ("--root", root, "setup", "--repo-root", root, "--owner", "README.md",
                "--intake", "agent/triage.md", "--candidate")
        before = self.snapshot(root)
        preview = json.loads(self.ok(*args))
        self.assertEqual(self.snapshot(root), before)
        self.assertEqual(preview["effects"][0]["state"], "unchanged")
        result = json.loads(self.ok(*args, "--apply", preview["preview_id"]))
        self.assertEqual(result["status"], "no-op")
        self.assertEqual(self.snapshot(root), before)
        (root / "projects/sample/inputs.md").write_bytes(b"Later authored owner decision.\n")
        changed = self.snapshot(root)
        code, out, err = self.invoke(*args, "--apply", preview["preview_id"])
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(json.loads(out)["status"], "refused")
        self.assertEqual(self.snapshot(root), changed)

    def test_setup_supplies_the_inert_example_once_and_preserves_local_edits(self):
        from otto.templates import allocation_example
        root = self.populated()
        example = root / "model-allocation.example.yaml"
        args = ("--root", root, "setup", "--repo-root", root, "--owner", "README.md",
                "--intake", "agent/triage.md", "--candidate")
        # `otto new` already supplied it, so adoption leaves it alone.
        self.assertEqual(example.read_bytes(), allocation_example())
        # An edited copy is never observed, hashed or rewritten: it is absent
        # from the effects entirely, so no preview can replace it.
        example.write_bytes(b"# local rails only\n")
        preview = json.loads(self.ok(*args))
        self.assertEqual([effect["path"] for effect in preview["effects"]],
                         [".github/ISSUE_TEMPLATE/intake.md"])
        self.ok(*args, "--apply", preview["preview_id"])
        self.assertEqual(example.read_bytes(), b"# local rails only\n")

    def test_setup_hands_a_workspace_without_the_example_the_exact_packaged_bytes(self):
        from otto.templates import allocation_example
        root = self.populated()
        example = root / "model-allocation.example.yaml"
        example.unlink()
        args = ("--root", root, "setup", "--repo-root", root, "--owner", "README.md",
                "--intake", "agent/triage.md", "--candidate")
        preview = json.loads(self.ok(*args))
        states = {effect["path"]: effect["state"] for effect in preview["effects"]}
        self.assertEqual(states["model-allocation.example.yaml"], "create")
        result = json.loads(self.ok(*args, "--apply", preview["preview_id"]))
        self.assertEqual(result["status"], "applied")
        self.assertEqual(example.read_bytes(), allocation_example())
        # Supplied once: the next adoption pass finds nothing to write.
        again = json.loads(self.ok(*args))
        self.assertEqual([effect["path"] for effect in again["effects"]],
                         [".github/ISSUE_TEMPLATE/intake.md"])

    def test_protected_setup_paths_never_open_and_ordinary_preservation(self):
        import builtins
        import os

        root = self.populated()
        # Entirely synthetic bytes in the scratch repository. Stage the fake
        # .env explicitly to exercise the tracked case even if ignored.
        fake = {
            ".env": b"FIXTURE_ONLY=not-a-real-credential\n",
            "nested/service-token.json": b"fake token fixture\n",
            ".codex/auth.json": b"fake auth fixture\n",
            "vault/opaque.bin": b"explicitly protected fake bytes\n",
        }
        for relative, content in fake.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.git(root, "add", "-f", ".env", ".codex/auth.json", "vault/opaque.bin")
        # Make the token fixture unignored even under a user's global excludes.
        with (root / ".gitignore").open("a", encoding="utf-8") as stream:
            stream.write("\n!nested/\n!nested/service-token.json\n")
        self.assertIn("nested/service-token.json",
                      self.git(root, "ls-files", "--others", "--exclude-standard").splitlines())

        blocked = set(fake) | {"missing/.env.production", "vault/absent.bin"}
        blocked = {root / relative for relative in blocked}
        attempted = []

        def guard(original):
            def checked(path, *args, **kwargs):
                if isinstance(path, (str, bytes, os.PathLike)):
                    candidate = Path(os.fsdecode(path)).resolve()
                    if candidate in blocked:
                        attempted.append(candidate)
                        self.fail(f"setup attempted to open protected fixture: {candidate.name}")
                return original(path, *args, **kwargs)
            return checked

        options = dict(owner="README.md", intake="agent/triage.md",
                       package=cli._setup_package(), protected_paths=("vault",))
        files = {"fixture/ordinary.txt": b"ordinary reviewed effect\n"}
        ordinary = "projects/sample/prior-evidence.txt"
        ordinary_bytes = (root / ordinary).read_bytes()
        before = self.snapshot(root)
        cli_args = ("--root", root, "setup", "--repo-root", root, "--owner", "README.md",
                    "--intake", "agent/triage.md", "--candidate", "--protect-path", "vault")
        with patch("os.open", side_effect=guard(os.open)), \
                patch("io.open", side_effect=guard(io.open)), \
                patch("builtins.open", side_effect=guard(builtins.open)):
            # Exercise the user-facing populated setup command as well as
            # the shared preview/apply boundary used by consumers.
            command_preview = json.loads(self.ok(*cli_args))
            self.assertEqual(command_preview["source"]["unobserved_protected_paths"], sorted(fake))
            self.assertEqual(json.loads(self.ok(*cli_args, "--apply",
                                               command_preview["preview_id"]))["status"], "no-op")

            preview = cli.preview_setup(root, root, files, **options)
            self.assertEqual(preview["source"]["unobserved_protected_paths"], sorted(fake))
            self.assertEqual(preview["protected_paths"], ["vault"])
            self.assertIn("protected contents excluded", preview["source"]["scope"])
            self.assertTrue(any("not perfect secret detection" in claim and "unverified" in claim
                                for claim in preview["claims_left"]))
            for relative, content in fake.items():
                self.assertNotIn(relative, preview["preserved"])
                self.assertNotIn(cli._setup_hash(content), json.dumps(preview))
            self.assertEqual(preview["preserved"][ordinary]["sha256"], cli._setup_hash(ordinary_bytes))
            self.assertIsNone(preview["effects"][0]["before"])
            self.assertEqual(preview["effects"][0]["state"], "create")

            result = cli.apply_setup(root, root, files, preview_id=preview["preview_id"], **options)
            self.assertEqual(result["status"], "applied")
            self.assertEqual(result["completed"], ["fixture/ordinary.txt"])
            self.assertEqual(result["actual"]["fixture/ordinary.txt"], preview["effects"][0]["after"])
            self.assertEqual(result["preservation_changes"], [])
            repeat = cli.preview_setup(root, root, files, **options)
            self.assertEqual(repeat["effects"][0]["before"], repeat["effects"][0]["after"])
            self.assertEqual(cli.apply_setup(root, root, files, preview_id=repeat["preview_id"],
                                             **options)["status"], "no-op")

            # The protected bytes remain deliberately unverified; ordinary
            # authored changes still invalidate an earlier preview.
            (root / ordinary).write_bytes(b"later ordinary edit\n")
            stale = cli.apply_setup(root, root, files, preview_id=repeat["preview_id"], **options)
            self.assertEqual(stale["status"], "refused")

            # Existing and absent protected targets must refuse before any
            # effect, even when proposed bytes are the same as the fixture.
            for relative in sorted(fake.keys() | {"missing/.env.production", "vault/absent.bin"}):
                with self.subTest(target=relative):
                    proposed = {"fixture/must-not-create.txt": b"never",
                                relative: fake.get(relative, b"never")}
                    with self.assertRaisesRegex(ValueError, "protected setup target"):
                        cli.preview_setup(root, root, proposed, **options)
                    with self.assertRaisesRegex(ValueError, "protected setup target"):
                        cli.apply_setup(root, root, proposed, preview_id=repeat["preview_id"], **options)
            self.assertFalse((root / "fixture/must-not-create.txt").exists())
            self.assertFalse((root / "missing/.env.production").exists())
            self.assertFalse((root / "vault/absent.bin").exists())

            with self.assertRaisesRegex(ValueError, "protected setup owner/intake reference"):
                cli.preview_setup(root, root, {}, **{**options, "owner": ".env"})
            code, out, err = self.invoke(*cli_args, "--context", root / "vault/opaque.bin")
            self.assertEqual(code, 1, (out, err))
            self.assertIn("protected setup context input", err)

        self.assertEqual(attempted, [])
        # The instrumentation covers all setup observations. Only the test
        # itself may inspect these synthetic bytes, here after observation.
        after = self.snapshot(root)
        self.assertEqual({relative: after[relative] for relative in fake},
                         {relative: before[relative] for relative in fake})
        self.assertEqual(after[ordinary], ("file", b"later ordinary edit\n"))
        self.assertEqual(after["fixture/ordinary.txt"], ("file", files["fixture/ordinary.txt"]))

    def test_consumable_delivery_recovery_fixture(self):
        root = self.populated()
        options = dict(owner="projects/sample/inputs.md", intake="agent/triage.md",
                       package=cli._setup_package(), context={
                           "project": "projects/sample/plan.md",
                           "task": "A-1", "hold": "pending owner GO",
                           "historical_receipt": "projects/sample/prior-evidence.txt",
                           "custody": {"state": "not established", "receiver": "fixture manager"},
                           "proof_receiver": "fixture manager",
                       })
        # These are inert proposed files, not a second project or a run record.
        files = {"fixture/one.txt": b"first reviewed effect\n",
                 "fixture/two.txt": b"second reviewed effect\n"}
        before = self.snapshot(root)
        preview = cli.preview_setup(root, root, files, **options)
        self.assertEqual(self.snapshot(root), before)
        self.assertEqual(preview["context"], options["context"])
        self.assertEqual(preview["preserved"]["projects/sample/prior-evidence.txt"]["sha256"],
                         cli._setup_hash(before["projects/sample/prior-evidence.txt"][1]))

        original = cli._setup_create

        def fail_second(directory, path, content):
            if path == "fixture/two.txt":
                raise OSError("fixture: second effect failed before publication")
            original(directory, path, content)

        with patch("otto.engine.repo_setup._setup_create", side_effect=fail_second):
            result = cli.apply_setup(root, root, files, preview_id=preview["preview_id"], **options)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["completed"], ["fixture/one.txt"])
        self.assertEqual([x["path"] for x in result["failed"]], ["fixture/two.txt"])
        self.assertEqual(result["uncertain"], [])
        self.assertFalse((root / "fixture/two.txt").exists())
        refresh = cli.preview_setup(root, root, files, **options)
        self.assertNotEqual(refresh["preview_id"], preview["preview_id"])
        self.assertEqual([e["state"] for e in refresh["effects"]], ["unchanged", "create"])
        recovered = cli.apply_setup(root, root, files, preview_id=refresh["preview_id"], **options)
        self.assertEqual(recovered["status"], "applied")
        self.assertEqual(recovered["completed"], ["fixture/two.txt"])
        repeat = cli.preview_setup(root, root, files, **options)
        result = cli.apply_setup(root, root, files, preview_id=repeat["preview_id"], **options)
        self.assertEqual(result["status"], "no-op")
        self.assertEqual(result["completed"], [])
        self.assertEqual({p: v for p, v in self.snapshot(root).items() if p in before}, before)

        # A later human edit is not owned by the earlier preview.
        (root / "fixture/one.txt").write_bytes(b"later authored bytes")
        current = self.snapshot(root)
        foreign = cli.preview_setup(root, root, files, **options)
        self.assertTrue(foreign["refusals"])
        result = cli.apply_setup(root, root, files, preview_id=foreign["preview_id"], **options)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(self.snapshot(root), current)

    def test_nested_contribution_join_explicit_update_preserves_local_intake(self):
        repo = self.repo(self.outer / "contribution")
        root = repo / "work"
        self.ok("new", root, "--template", "projects", "--repo-root", repo)
        intake = repo / ".github/ISSUE_TEMPLATE/intake.md"
        intake.write_bytes(b"our authored issue intake and vocabulary\n")
        config = root / "otto.toml"
        config.chmod(0o600)
        initial_config = config.read_bytes()
        new_config = initial_config + b"\n# fixture: explicitly selected contribution mapping\n"
        options = dict(owner="README.md", intake="agent/triage.md",
                       package=cli._setup_package(), context={
                           "repository": "scratch contribution repository",
                           "target_branch": self.git(repo, "symbolic-ref", "--short", "HEAD"),
                           "selected_features": ["form fixture only"],
                           "planning_auto_merge": "unavailable for activation",
                           "custody": {"state": "fixture-local", "receiver": "fixture owner"},
                       })
        files = {"work/otto.toml": new_config,
                 ".github/PULL_REQUEST_TEMPLATE/implementation.md": b"fixture review form\n"}
        # An existing local config is foreign to a create-only proposal.
        before = self.snapshot(repo)
        refused = cli.preview_setup(repo, root, files, **options)
        self.assertTrue(refused["refusals"])
        self.assertEqual(self.snapshot(repo), before)
        updates = {"work/otto.toml": {
            "before": cli._setup_observe(config), "owner": "work/README.md",
            "authority": "fixture reviewed configuration delta only",
        }}
        options["reviewed_updates"] = updates
        preview = cli.preview_setup(repo, root, files, **options)
        self.assertFalse(preview["refusals"])
        self.assertEqual([e["state"] for e in preview["effects"]], ["create", "update"])
        self.assertEqual(self.snapshot(repo), before)
        result = cli.apply_setup(repo, root, files, preview_id=preview["preview_id"], **options)
        self.assertEqual(result["status"], "applied")
        self.assertEqual(config.read_bytes(), new_config)
        self.assertEqual(cli._setup_observe(config)["mode"], 0o600)
        self.assertEqual(intake.read_bytes(), b"our authored issue intake and vocabulary\n")
        self.assertEqual(result["preservation_changes"], [])
        repeat = cli.preview_setup(repo, root, files, **options)
        self.assertTrue(all(e["state"] == "unchanged" for e in repeat["effects"]))
        result = cli.apply_setup(repo, root, files, preview_id=repeat["preview_id"], **options)
        self.assertEqual(result["status"], "no-op")
        config.write_bytes(new_config + b"# later local edit\n")
        later = self.snapshot(repo)
        refusal = cli.preview_setup(repo, root, files, **options)
        self.assertTrue(refusal["refusals"])
        self.assertEqual(cli.apply_setup(repo, root, files, preview_id=refusal["preview_id"],
                                         **options)["status"], "refused")
        self.assertEqual(self.snapshot(repo), later)

    def test_foreign_symlink_and_overlapping_targets_refuse(self):
        root = self.populated()
        outside = self.outer / "outside"
        outside.mkdir()
        (root / "foreign").symlink_to(outside, target_is_directory=True)
        options = dict(owner="README.md", intake="agent/triage.md", package=cli._setup_package())
        with self.assertRaisesRegex(ValueError, "foreign setup parent"):
            cli.preview_setup(root, root, {"foreign/no.txt": b"never"}, **options)
        self.assertEqual(list(outside.iterdir()), [])
        with self.assertRaisesRegex(ValueError, "overlapping setup destinations"):
            cli.preview_setup(root, root, {"a": b"x", "a/b": b"y"}, **options)
        self.assertFalse((root / "a").exists())

    def test_startup_and_replacement_guidance_via_actual_reader(self):
        # Source-reader and stated decision cases only: no actor/judge run,
        # actual launch, board post, owner GO or custody claim.
        root = self.outer / "guidance"
        self.ok("new", root)
        start = json.loads(self.ok("--root", root, "guidance", "show",
                                   "otto:workstreams/start-session", "--json"))
        replacement = json.loads(self.ok("--root", root, "guidance", "show",
                                         "otto:workstreams/hand-over", "--json"))
        self.assertEqual(start["origin"], "otto")
        self.assertIn("Refuse absent, pending, refused or conflicting authority", start["source"])
        self.assertIn("connector-only author verifies read/push/comment", start["source"])
        self.assertIn("proof owner and venue", start["source"])
        self.assertIn("prepared/unconfirmed, not running", start["source"])
        self.assertIn("If the prior holder might still push", replacement["source"])
        self.assertIn("same branch at the observed head", replacement["source"])
        self.assertIn("new session identity, the old cursor", replacement["source"])


if __name__ == "__main__":
    unittest.main()
