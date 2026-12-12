"""RD-2: compose delivery with the actual F-3/F-4 interfaces, including a wheel."""
from contextlib import chdir, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import venv

from otto import cli
from otto.config import load_workspace
from otto.delivery import delivery_setup
from otto.pipelines import show_pipeline
from otto.records import load_records
from otto.templates import create_project


SOURCE = Path(__file__).resolve().parents[1]
PROJECTS = ("first", "second", "loop")


class DeliverySetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="delivery-fixtures-")
        self.addCleanup(temp.cleanup)
        self.outer = Path(temp.name).resolve()

    def git(self, repo, *args):
        return subprocess.run(["git", "-C", str(repo), *args], check=True,
                              capture_output=True, text=True).stdout

    def commit(self, repo):
        self.git(repo, "add", ".")
        self.git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "delivery fixture")

    def write(self, root, path, content):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target

    def snapshot(self, repo):
        return {p.relative_to(repo).as_posix(): ("link", os.readlink(p)) if p.is_symlink()
                else (p.stat().st_mode, p.read_bytes())
                for p in repo.rglob("*") if ".git" not in p.relative_to(repo).parts
                and (p.is_symlink() or p.is_file())}

    def workspace(self, name, nested=False):
        repo = self.outer / name
        root = repo / "work" / "studio" if nested else repo
        args = ["new", str(root), "--name", name]
        if nested:
            repo.mkdir()
            self.git(repo, "init", "-q")
            self.write(repo, "local-custody.md", b"# Existing repository custody\n")
            self.commit(repo)
            args += ["--repo-root", str(repo)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(args)
        self.assertEqual(code, 0, (stdout.getvalue(), stderr.getvalue()))
        if not nested:
            self.git(repo, "init", "-q")
        for project in (*PROJECTS, "backlog"):
            create_project(load_workspace(root), project,
                           template="loop" if project == "loop" else "standard")
        self.write(root, "projects/first/prior-evidence.txt", b"Held receipt, exact bytes.\r\n")
        config = root / "otto.toml"
        config.write_bytes(config.read_bytes() + b"\n# Local authored policy: retain our names.\n")
        if name == "different-studio":
            config.write_bytes(config.read_bytes().replace(b'name = "projects"', b'name = "initiatives"')
                               + b'\n[paths]\npipelines = "flows"\n')
        self.commit(repo)
        return repo, root

    def options(self, repo, root, *, create=False):
        return dict(release="current", lane="continuing", projects=PROJECTS,
                    owner="README.md", intake="agent/triage.md", candidate=True,
                    create_records=create, context={"custody": "fixture only", "hold": "unchanged"})

    def review(self, repo, root):
        config = root / "otto.toml"
        return {config.relative_to(repo).as_posix(): {
            "before": cli._setup_observe(config), "owner": "README.md",
            "authority": "fixture approved append-only declaration"}}

    def graph(self, root, lane_path):
        workspace = load_workspace(root)
        records = load_records(workspace)
        paths = {str(record.ref): record.source.path for record in records.records}
        self.assertEqual(paths["release:current"], "releases/current.md")
        self.assertEqual(paths["lane:continuing"], lane_path)
        for project in (*PROJECTS, "backlog"):
            self.assertEqual(paths[f"project:{project}"], f"projects/{project}/plan.md")
        shown = show_pipeline(workspace, "delivery", "release:current").splitlines()
        self.assertEqual(len(shown), 3, shown)
        for project in PROJECTS:
            self.assertTrue(any(f"project=project:{project} " in line for line in shown), shown)
        self.assertNotIn("project:backlog", "\n".join(shown))
        return workspace

    def assert_preserved(self, repo, before, exceptions=()):
        after = self.snapshot(repo)
        self.assertEqual({p: after[p] for p in before if p not in exceptions},
                         {p: v for p, v in before.items() if p not in exceptions})

    def test_fresh_clone_inherits_dispatch_preview(self):
        from otto.dispatch_preview import main

        repo, root = self.workspace("preview-sample")
        opts = self.options(repo, root, create=True)
        opts["reviewed_updates"] = self.review(repo, root)
        preview = delivery_setup(repo, root, **opts)
        self.assertFalse(preview["refusals"])
        result = delivery_setup(repo, root, preview_id=preview["preview_id"], **opts)
        self.assertEqual(result["status"], "applied", result)
        for project in (*PROJECTS, "backlog"):
            (root / "projects" / project / "tasks.md").write_text(
                "| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
                "|---|---|---|---|---|---|\n"
                "| A-1 Check import | X | — | parser | Run the import fixture | [ ] |\n",
                encoding="utf-8")
        self.commit(repo)
        clone = self.outer / "clone"
        self.git(repo, "clone", "--no-local", str(repo), str(clone))
        before = self.snapshot(clone)
        self.assertIn("python3 -m otto.dispatch_preview --guide",
                      (clone / "releases/README.md").read_text(encoding="utf-8"))
        with chdir(clone), redirect_stdout(io.StringIO()) as guide:
            main(["--guide"])
        for args, members in ((["--project", "project:first"], ("first",)),
                              (["--lane", "lane:continuing", "--release", "release:current"], PROJECTS)):
            self.assertIn(" ".join(args), guide.getvalue())
            with chdir(clone), redirect_stdout(io.StringIO()) as output:
                main(args)
            report = json.loads(output.getvalue())
            self.assertEqual(report["mode"], "preview")
            self.assertCountEqual([row["task"] for row in report["tasks"]],
                                  [f"task:{member}/A-1" for member in members])
        self.assertEqual(self.snapshot(clone), before)

    def test_new_root_nested_and_differently_named(self):
        for name, nested in (("root-workspace", False), ("nested-workspace", True),
                             ("different-studio", True)):
            with self.subTest(name=name):
                repo, root = self.workspace(name, nested)
                opts = self.options(repo, root, create=True)
                before = self.snapshot(repo)
                refused = delivery_setup(repo, root, **opts)
                self.assertTrue(refused["refusals"], "config is not owned by a create request")
                self.assertEqual(self.snapshot(repo), before)
                opts["reviewed_updates"] = self.review(repo, root)
                preview = delivery_setup(repo, root, **opts)
                self.assertFalse(preview["refusals"])
                self.assertEqual(self.snapshot(repo), before)
                canonical = preview["context"]["delivery"]["canonical_paths"]
                self.assertEqual(canonical["lane:continuing"], "releases/current/briefs/continuing.md")
                self.assertEqual(preview["context"]["hold"], "unchanged")
                result = delivery_setup(repo, root, preview_id=preview["preview_id"], **opts)
                self.assertEqual(result["status"], "applied", result)
                self.assertEqual(result["preservation_changes"], [])
                config_path = (root / "otto.toml").relative_to(repo).as_posix()
                self.assert_preserved(repo, before, (config_path,))
                self.assertTrue((root / "otto.toml").read_bytes().startswith(before[config_path][1]))
                workspace = self.graph(root, "releases/current/briefs/continuing.md")
                self.assertEqual(workspace.name, name)
                if name == "different-studio":
                    self.assertTrue((root / "flows/delivery.toml").is_file())
                    self.assertEqual(next(k.label for k in workspace.record_kinds if k.name == "project"),
                                     "initiatives")
                self.assertIn(b"No owner GO", (root / "releases/current.md").read_bytes())
                current = self.snapshot(repo)
                repeat = delivery_setup(repo, root, **opts)
                self.assertEqual(delivery_setup(repo, root, preview_id=repeat["preview_id"], **opts)["status"], "no-op")
                self.assertEqual(self.snapshot(repo), current)

    def test_populated_adoption_preserves_history_and_local_policy(self):
        repo, root = self.workspace("existing-studio", True)
        release = (b"# Authored release\n\n**Status:** active\n\n## Relationships\n\n"
                   b"| Relation | Target | Role |\n| --- | --- | --- |\n"
                   b"| has-lane | lane:continuing | delivery |\n\n## Rulings\n\nDo not reset this hold.\n")
        self.write(root, "releases/archive.md", release.replace(b"active", b"done"))
        self.write(root, "releases/current.md", release)
        lane = (b"# Existing lane\n\n**Status:** active\n\n## Relationships\n\n"
                b"| Relation | Target | Role |\n| --- | --- | --- |\n" +
                "".join(f"| includes-project | project:{p} | included |\n" for p in PROJECTS).encode()
                + b"\n## Custody\n\nBoard 61; review 1/1; held task A-1.\n")
        self.write(root, "releases/archive/briefs/continuing.md", lane)
        self.write(root, "releases/README.md", b"# Authored local navigation\n")
        tasks = root / "projects/first/tasks.md"
        tasks.write_bytes(tasks.read_bytes().replace(b"| | | | | | |",
            b"| **A-1** Retain historic evidence | N | \xe2\x80\x94 | Existing evidence | Observe unchanged receipt | [ ] Held; receipt 17 |"))
        self.commit(repo)
        before = self.snapshot(repo)
        opts = self.options(repo, root)
        opts["reviewed_updates"] = self.review(repo, root)
        preview = delivery_setup(repo, root, **opts)
        self.assertFalse(preview["refusals"])
        self.assertEqual(self.snapshot(repo), before)
        self.assertEqual({e["path"] for e in preview["effects"]}, {
            (root / "otto.toml").relative_to(repo).as_posix(),
            (root / "pipelines/delivery.toml").relative_to(repo).as_posix()})
        result = delivery_setup(repo, root, preview_id=preview["preview_id"], **opts)
        self.assertEqual(result["status"], "applied", result)
        self.assert_preserved(repo, before, ((root / "otto.toml").relative_to(repo).as_posix(),))
        self.graph(root, "releases/archive/briefs/continuing.md")
        # Both release identities reach the same lane; no second lane or pack.
        self.assertEqual(len(show_pipeline(load_workspace(root), "delivery", "release:archive").splitlines()), 3)
        pipeline = root / "pipelines/delivery.toml"
        pipeline.write_bytes(b"# Local comment, preserve formatting\n" + pipeline.read_bytes())
        opts.pop("reviewed_updates")
        current = self.snapshot(repo)
        repeat = delivery_setup(repo, root, **opts)
        self.assertEqual(repeat["effects"], [])
        self.assertEqual(delivery_setup(repo, root, preview_id=repeat["preview_id"], **opts)["status"], "no-op")
        self.assertEqual(self.snapshot(repo), current)

    def test_missing_foreign_conflicting_and_stale_refuse_without_effects(self):
        repo, root = self.workspace("refusal-studio")
        opts = self.options(repo, root)
        opts["reviewed_updates"] = self.review(repo, root)
        before = self.snapshot(repo)
        with self.assertRaisesRegex(ValueError, "missing canonical delivery record"):
            delivery_setup(repo, root, **opts)
        self.assertEqual(self.snapshot(repo), before)
        opts["create_records"] = True
        with self.assertRaisesRegex(ValueError, "missing canonical delivery record"):
            delivery_setup(repo, root, **{**opts, "projects": ("absent",)})
        self.assertEqual(self.snapshot(repo), before)
        with self.assertRaisesRegex(ValueError, "different Git repository"):
            delivery_setup(self.outer, root, **{**opts, "reviewed_updates": {}})
        self.assertEqual(self.snapshot(repo), before)
        foreign = self.write(root, "pipelines/delivery.toml", b"foreign authored pipeline\n")
        current = self.snapshot(repo)
        refusal = delivery_setup(repo, root, **opts)
        self.assertTrue(any("pipelines/delivery.toml" in r for r in refusal["refusals"]))
        self.assertEqual(delivery_setup(repo, root, preview_id=refusal["preview_id"], **opts)["status"], "refused")
        self.assertEqual(self.snapshot(repo), current)
        foreign.unlink()
        conflict = self.write(root, "releases/current.md", b"# Someone else's release\n")
        current = self.snapshot(repo)
        with self.assertRaisesRegex(ValueError, "conflicting delivery destination"):
            delivery_setup(repo, root, **opts)
        self.assertEqual(self.snapshot(repo), current)
        conflict.unlink()
        preview = delivery_setup(repo, root, **opts)
        self.write(root, "projects/first/inputs.md", b"# Later authored decision\n")
        current = self.snapshot(repo)
        self.assertEqual(delivery_setup(repo, root, preview_id=preview["preview_id"], **opts)["status"], "refused")
        self.assertEqual(self.snapshot(repo), current)
        (root / "projects/first/tasks.md").unlink()
        current = self.snapshot(repo)
        with self.assertRaisesRegex(ValueError, "missing or foreign delivery source"):
            delivery_setup(repo, root, **opts)
        self.assertEqual(self.snapshot(repo), current)


class InstalledDeliveryTests(unittest.TestCase):
    def test_clean_wheel_delivery_fixtures(self):
        # Same scratch-only packaging boundary as test_starter_wheel. Run the
        # focused scenarios with the installed package, not the source import.
        with tempfile.TemporaryDirectory(prefix="delivery-wheel-") as temp:
            scratch = Path(temp).resolve()
            source = scratch / "source"
            source.mkdir()
            for filename in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copyfile(SOURCE / filename, source / filename)
            for folder in ("otto", "templates", "guidance", "docs"):
                shutil.copytree(SOURCE / folder, source / folder,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            environment = dict(os.environ)
            for key in ("PYTHONPATH", "PYTHONHOME"):
                environment.pop(key, None)
            venv_dir = scratch / "venv"
            venv.EnvBuilder(with_pip=True).create(venv_dir)
            python = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

            def run(*args):
                result = subprocess.run([str(x) for x in args], cwd=scratch, env=environment,
                                        capture_output=True, text=True, timeout=300)
                self.assertEqual(result.returncode, 0, (args, result.stdout, result.stderr))

            run(python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", scratch, source)
            wheels = list(scratch.glob("banodoco_otto-*.whl"))
            self.assertEqual(len(wheels), 1)
            run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheels[0])
            fixture = scratch / "delivery_fixture.py"
            shutil.copyfile(__file__, fixture)
            run(python, "-I", "-c", """
import runpy, sys, unittest
from pathlib import Path
from otto.delivery import RESOURCES
assert RESOURCES.resolve().is_relative_to(Path(sys.prefix).resolve()), RESOURCES
fixture = runpy.run_path(sys.argv[1])
suite = unittest.defaultTestLoader.loadTestsFromTestCase(fixture['DeliverySetupTests'])
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
""", fixture)


if __name__ == "__main__":
    unittest.main()
