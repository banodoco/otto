"""TP-2: exercise the installed wheel outside any source checkout."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest
import venv
import zipfile

# Setup only: entering the composition root is what wires the seams this
# module's in-process calls read through.  No assertion depends on it.
import otto.bootstrap  # noqa: F401
from otto import __version__


SOURCE = Path(__file__).resolve().parents[1]


class StarterWheelTests(unittest.TestCase):
    def test_clean_wheel_install_new_check_and_skills_build(self):
        with tempfile.TemporaryDirectory(prefix="otto-wheel-proof-") as directory:
            scratch = Path(directory).resolve()
            self.assertFalse(scratch.is_relative_to(SOURCE))
            # Build the exact source's resources in scratch, without polluting
            # the checkout with setuptools build and egg-info output.
            source = scratch / "source"
            source.mkdir()
            for filename in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copyfile(SOURCE / filename, source / filename)
            for folder in ("otto", "templates", "guidance", "docs"):
                shutil.copytree(SOURCE / folder, source / folder,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

            # Nothing in the calling environment may supply the otto import.
            env = dict(os.environ)
            for key in ("PYTHONPATH", "PYTHONHOME"):
                env.pop(key, None)
            venv_dir = scratch / "venv"
            venv.EnvBuilder(with_pip=True).create(venv_dir)
            scripts = venv_dir / ("Scripts" if os.name == "nt" else "bin")
            python = scripts / ("python.exe" if os.name == "nt" else "python")
            otto = scripts / ("otto.exe" if os.name == "nt" else "otto")

            def run(*command, cwd=scratch):
                result = subprocess.run([str(arg) for arg in command], cwd=cwd,
                                        env=env, capture_output=True, text=True,
                                        encoding="utf-8", timeout=300, check=False)
                self.assertEqual(result.returncode, 0,
                                 f"{command}\n{result.stdout}\n{result.stderr}")
                return result.stdout

            wheelhouse = scratch / "wheelhouse"
            wheelhouse.mkdir()
            run(python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir",
                wheelhouse, source)
            wheels = list(wheelhouse.glob("banodoco_otto-*.whl"))
            self.assertEqual(len(wheels), 1, wheels)
            wheel = wheels[0]
            starter = SOURCE / "otto/starter"
            expected = {p.relative_to(SOURCE).as_posix()
                        for p in starter.rglob("*") if p.is_file()
                        and "__pycache__" not in p.parts and p.suffix != ".pyc"}
            with zipfile.ZipFile(wheel) as archive:
                files = set(archive.namelist())
                self.assertIn("otto/packs/delivery/delivery_guards.py", files)
                self.assertFalse(any(name.endswith("dev/delivery.py") for name in files))
                self.assertEqual({name for name in files
                                  if name.startswith("otto/starter/") and not name.endswith("/")},
                                 expected)
                # The common project pack comes from the same package assets
                # as the checker's template, not a divergent starter copy.
                for name in ("plan.md", "inputs.md", "tasks.md"):
                    self.assertIn("otto/_assets/templates/project/" + name, files)
            run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheel)
            run(python, "-I", "-c",
                "import otto, sys, importlib.metadata; from pathlib import Path; "
                "assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()); "
                "assert importlib.metadata.version('banodoco-otto') == otto.__version__")
            self.assertEqual(run(otto, "--version").strip(), "otto " + __version__)

            empty = scratch / "empty-workspace"
            run(otto, "new", empty)
            self.assertEqual(run(otto, "check", cwd=empty), "")
            run(python, "-I", "-c",
                "import otto.bootstrap; "
                "from otto.config import load_workspace; "
                "assert load_workspace('.').config.organisation is None", cwd=empty)
            for relative in ("README.md", "agent/start.md", "agent/stand-up.md",
                             "vision.md", "vision/summary.md", "gaps/templates/gap.md"):
                self.assertTrue((empty / relative).is_file(), relative)
            for relative in ("projects", "agent-tests", "agent/triage.md", ".github", ".generated"):
                self.assertFalse((empty / relative).exists(), relative)

            workspace = scratch / "new-workspace"
            run(otto, "new", workspace, "--name", "wheel-workspace", "--template", "projects")
            run(python, "-I", "-c",
                "import otto.bootstrap; from otto.config import load_workspace; "
                "from otto.templates import organisation_selection; "
                "assert load_workspace('.').config.organisation == organisation_selection('projects')",
                cwd=workspace)
            self.assertFalse((workspace / "projects/templates").exists())
            for filename in expected:
                relative = Path(filename).relative_to("otto/starter")
                self.assertTrue((workspace / relative).is_file(), filename)
            self.assertEqual((workspace / "otto-version.txt").read_text(encoding="utf-8"),
                             __version__ + "\n")
            self.assertEqual(run(otto, "check", cwd=workspace), "")
            # Both new instances consume the same installed manifest path;
            # no checkout or starter copy is the authority for their contents.
            run(python, "-I", "-c",
                "import otto.bootstrap; from otto.config import load_workspace; "
                "from otto.templates import create_project; "
                "create_project(load_workspace('.'), 'standard-draft'); "
                "create_project(load_workspace('.'), 'loop-draft', template='loop')",
                cwd=workspace)
            self.assertFalse((workspace / "projects/standard-draft/rounds.md").exists())
            self.assertTrue((workspace / "projects/loop-draft/rounds.md").is_file())
            self.assertIn("LOOP-1", (workspace / "projects/loop-draft/tasks.md").read_text(encoding="utf-8"))
            run(otto, "views", "generate", cwd=workspace)
            self.assertEqual(run(otto, "check", cwd=workspace), "")
            output = workspace / ".generated/skills"
            shutil.rmtree(output)
            run(otto, "skills", "build", cwd=workspace)
            self.assertTrue((output / "wheel-workspace-start/SKILL.md").is_file())
            self.assertEqual(run(otto, "check", cwd=workspace), "")

            # Resolve the current installed guidance from the same Python as
            # Otto, outside the checkout; the interview has one source.
            guidance = Path(run(python, "-I", "-c",
                                'import otto.bootstrap; from otto.templates import PACKAGE_ROOT; '
                                'print(PACKAGE_ROOT / "guidance")',
                                cwd=workspace).strip()).resolve()
            self.assertTrue(guidance.is_relative_to(venv_dir.resolve()), guidance)
            for relative in ("stand-up.md", "glossary.md", "operating-contract.md", "settings.md",
                             "roles/worker.md"):
                self.assertEqual((guidance / relative).read_bytes(),
                                 (SOURCE / "guidance" / relative).read_bytes())
            stand_up = output / "wheel-workspace-stand-up/SKILL.md"
            self.assertTrue(stand_up.is_file(), "stand-up skill absent from clean installed build")
            self.assertIn("name: wheel-workspace-stand-up",
                          stand_up.read_text(encoding="utf-8"))

            # Follow the locator actually emitted in the generated skill,
            # rather than proving a separately hardcoded resource path.
            commands = [line for line in stand_up.read_text(encoding="utf-8").splitlines()
                        if line.startswith("python3 -c ")]
            self.assertEqual(len(commands), 1, commands)
            argv = shlex.split(commands[0])
            self.assertEqual(argv[:2], ["python3", "-c"])
            self.assertEqual(len(argv), 3)
            located = Path(run(python, "-I", *argv[1:], cwd=workspace).strip()).resolve()
            self.assertEqual(located, guidance / "stand-up.md")
            self.assertTrue(located.is_relative_to(venv_dir.resolve()), located)
            self.assertEqual(located.read_bytes(),
                             (SOURCE / "guidance/stand-up.md").read_bytes())


            # Exercise the actual delivery setup and guard registry in this same
            # clean install. Only the test fixture is copied, never a dev adapter.
            fixture = scratch / "delivery_guard_fixture.py"
            # The delivery fixture creates project packs. Select the starter
            # for that workspace only, leaving its plain-workspace control empty.
            guard_source = (SOURCE / "tests/test_delivery_guards.py").read_text(encoding="utf-8")
            creation = 'cli.main(["new", str(self.root), "--name", "different-studio",'
            self.assertEqual(guard_source.count(creation), 1)
            fixture.write_text(guard_source.replace(creation, creation + ' "--template", "projects",'),
                               encoding="utf-8")
            identity = run(python, "-I", "-c", """
import hashlib, importlib.metadata, json, sys
from pathlib import Path
from otto.packs.delivery import delivery_guards
wheel = Path(sys.argv[1]).resolve()
module = Path(delivery_guards.__file__).resolve()
assert module.is_relative_to(Path(sys.prefix).resolve()), module
dist = importlib.metadata.distribution("banodoco-otto")
direct = json.loads(dist.read_text("direct_url.json"))
digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
assert direct["url"] == wheel.as_uri(), direct
archive = direct["archive_info"]
observed = archive.get("hashes", {}).get("sha256") or archive.get("hash", "").removeprefix("sha256=")
assert observed == digest, direct
print(json.dumps(dict(wheel=wheel.name, artifact_sha256=digest, installed_from=direct["url"],
                      record_sha256=hashlib.sha256(dist.read_text("RECORD").encode()).hexdigest(),
                      version=dist.version, module=str(module)), sort_keys=True))
""", wheel)
            print("RD-5 FIX installed artifact:", identity.strip())
            proof = run(python, "-I", "-c", """
import runpy, sys, unittest
from pathlib import Path
from otto.packs.delivery import delivery_guards
assert Path(delivery_guards.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
suite = unittest.defaultTestLoader.loadTestsFromTestCase(
    runpy.run_path(sys.argv[1])["DeliveryGuardsTests"])
result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
print("RD-5 FIX installed guard tests:", result.testsRun,
      "failures:", len(result.failures), "errors:", len(result.errors),
      "skips:", len(result.skipped))
raise SystemExit(not result.wasSuccessful())
""", fixture)
            print(proof.strip())

if __name__ == "__main__":
    unittest.main()
