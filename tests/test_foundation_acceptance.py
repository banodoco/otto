"""F-5: joined source/candidate-wheel acceptance, entirely in scratch.

Reuse the ordinary unittest runner, committed contrasting fixtures, installed
CLI, setup/template APIs, board parser and existing agent-test runner. No model,
transport, release installation, publication or live workspace is exercised.
"""
import hashlib
from io import BytesIO
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest
import venv
import zipfile

# Setup only: entering the composition root is what wires the seams this
# module's in-process calls read through.  No assertion depends on it.
import otto.bootstrap  # noqa: F401
from otto import __version__
from tests.dev_candidate import prepare_candidate_dev
from test_starter_upgrade import (FRONT_DOOR_SETUP, LOCAL_FRONT_DOOR_RULE, PRE_F6_START,
                                  PROJECT_PROBE, digest, exercise_pre_f6_front_door,
                                  seed_pre_catalogue_declaration, snapshot)


SOURCE = Path(__file__).resolve().parents[1]
OLD_VERSION = "0.0.0.dev5"
OLD_GUIDANCE = "The earlier synthetic foundation fixture has a different shared instruction."
OLD_TEMPLATE = "Earlier synthetic foundation template note."
CURRENT_GUIDANCE = "The aim is useful work and a handoff, not a fully configured organisation."
ROLE = """---
description: Own a bounded engineering assignment.
---

# Engineer

## Responsibility
Own the accepted engineering assignment.

## Authority
Stay inside the actual owner grant.

## Responsibilities
Inspect the build.

## Handoff
Return evidence to the assigned receiver.
"""
STREAM = """---
description: Inspect a local build.
skill: true
---

# Inspect build

## When to use
When a build needs inspection.

## Outcome
An evidence-based disposition.

## Inputs
The accepted assignment and evidence.

## Procedure
Preserve the local build evidence.

## Completion
Return the result and limits.
"""
CASES = ("lead-check-in", "owner-go-refusal", "review-stop-selection", "worker-handoff")
SOURCE_CLI = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
              "from otto.cli import main; raise SystemExit(main())")
CREATE = ("import sys; import otto.bootstrap; from otto.config import load_workspace; "
          "from otto.templates import create_project; "
          "create_project(load_workspace('.'), sys.argv[1], template=sys.argv[2])")
HANDOFF = """from otto.packs.boards.boards import BoardMessage, format_message, parse_message
message = BoardMessage(run='fixture', message_id='f5-1', from_role='worker',
    to_role='manager', message_type='STATUS', reply_to=None,
    from_session='worker-fixture', to_session='manager-fixture',
    body='Candidate 2222222222222222222222222222222222222222; native proof not run.')
assert parse_message(format_message(message)) == message
"""


class FoundationAcceptanceTests(unittest.TestCase):
    def test_exact_wheel_inheritance_setup_upgrade_and_refusals(self):
        with tempfile.TemporaryDirectory(prefix="otto-f5-acceptance-") as directory:
            scratch = Path(directory).resolve()
            self.assertFalse(scratch.is_relative_to(SOURCE))
            env = dict(os.environ)
            for key in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX",
                        "PIP_ROOT", "PIP_USER"):
                env.pop(key, None)
            env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
            env["SOURCE_DATE_EPOCH"] = "1700000000"

            def run(*command, cwd=scratch, code=0):
                result = subprocess.run([str(x) for x in command], cwd=cwd,
                                        env=env, capture_output=True, text=True,
                                        encoding="utf-8", timeout=300, check=False)
                self.assertEqual(result.returncode, code,
                                 f"{command}\n{result.stdout}\n{result.stderr}")
                return result

            # Keep the exact tracked export separate from the nested consumer
            # that will exercise the candidate catalogue.
            head = run("git", "-C", SOURCE, "rev-parse", "HEAD").stdout.strip()
            tree = run("git", "-C", SOURCE, "rev-parse", "HEAD^{tree}").stdout.strip()
            run("git", "-C", SOURCE, "diff", "--quiet", "HEAD", "--",
                "otto", "guidance", "templates", "docs", "pyproject.toml", "README.md", "LICENSE")
            archive = subprocess.run(["git", "-C", str(SOURCE), "archive", "--format=tar", head],
                                     env=env, capture_output=True, check=True, timeout=60).stdout
            checkout = scratch / "nested-otto"
            checkout.mkdir()
            with tarfile.open(fileobj=BytesIO(archive)) as exported:
                exported.extractall(checkout, filter="data")
            exported_dev = checkout / "dev"
            self.assertTrue((exported_dev / "otto.toml").is_file())
            self.assertTrue((checkout / "pyproject.toml").is_file())
            dev_pin = (exported_dev / "otto.toml").read_bytes()
            print(f"F-5 exact checkout HEAD={head} tree={tree}")

            # Build the unmodified candidate and a deliberately synthetic
            # earlier package from the same exact archived inputs.
            candidate = scratch / "candidate-source"
            candidate.mkdir()
            for filename in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copyfile(checkout / filename, candidate / filename)
            for folder in ("otto", "templates", "guidance", "docs"):
                shutil.copytree(checkout / folder, candidate / folder)
            old = scratch / "old-source"
            shutil.copytree(candidate, old)

            def replace_once(path, before, after):
                raw = path.read_bytes()
                before, after = before.encode(), after.encode()
                self.assertEqual(raw.count(before), 1, path)
                path.write_bytes(raw.replace(before, after, 1))

            replace_once(old / "otto/__init__.py",
                         f'__version__ = "{__version__}"', f'__version__ = "{OLD_VERSION}"')
            replace_once(old / "guidance/stand-up.md", CURRENT_GUIDANCE, OLD_GUIDANCE)
            plan = old / "templates/project/plan.md"
            plan.write_bytes(plan.read_bytes() + b"\n" + OLD_TEMPLATE.encode() + b"\n")
            candidate_inputs, old_inputs = snapshot(candidate), snapshot(old)
            self.assertEqual(candidate_inputs.keys(), old_inputs.keys())
            self.assertEqual({name for name in candidate_inputs
                              if candidate_inputs[name] != old_inputs[name]},
                             {"otto/__init__.py", "guidance/stand-up.md", "templates/project/plan.md"})

            venv_dir = scratch / "venv"
            venv.EnvBuilder(with_pip=True).create(venv_dir)
            scripts = venv_dir / ("Scripts" if os.name == "nt" else "bin")
            python = scripts / ("python.exe" if os.name == "nt" else "python")
            otto = scripts / ("otto.exe" if os.name == "nt" else "otto")
            wheelhouse = scratch / "wheelhouse"
            wheelhouse.mkdir()
            pin = scratch / "requirements.txt"

            def build(source, version, inputs):
                run(python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", wheelhouse, source)
                wheels = list(wheelhouse.glob(f"banodoco_otto-{version}-*.whl"))
                self.assertEqual(len(wheels), 1, wheels)
                wheel = wheels[0]
                sha = hashlib.sha256(wheel.read_bytes()).hexdigest()
                print(f"F-5 {version}: source-sha256={digest(inputs)} "
                      f"wheel={wheel.name} wheel-sha256={sha}")
                return wheel, sha

            new_wheel, new_sha = build(candidate, __version__, candidate_inputs)
            old_wheel, old_sha = build(old, OLD_VERSION, old_inputs)
            with zipfile.ZipFile(new_wheel) as package:
                for folder in ("guidance", "templates"):
                    expected = {p.relative_to(candidate).as_posix(): p.read_bytes()
                                for p in (candidate / folder).rglob("*") if p.is_file()}
                    actual = {name.removeprefix("otto/_assets/"): package.read(name)
                              for name in package.namelist()
                              if name.startswith(f"otto/_assets/{folder}/") and not name.endswith("/")}
                    self.assertEqual(actual, expected)

            def install(wheel, sha, version):
                self.assertEqual(hashlib.sha256(wheel.read_bytes()).hexdigest(), sha)
                pin.write_text(f"banodoco-otto=={version} --hash=sha256:{sha}\n", encoding="utf-8")
                run(python, "-m", "pip", "install", "--no-index", "--no-deps",
                    "--require-hashes", "--find-links", wheelhouse, "--force-reinstall", "-r", pin)
                self.assertEqual(run(otto, "--version").stdout.strip(), f"otto {version}")
                info = json.loads(run(python, "-I", "-c",
                    "import importlib.metadata, json, otto, sys; from pathlib import Path; "
                    "from otto.templates import PACKAGE_ROOT; "
                    "print(json.dumps([otto.__version__, importlib.metadata.version('banodoco-otto'), "
                    "str(Path(otto.__file__).resolve()), str(PACKAGE_ROOT.resolve()), sys.prefix]))"
                ).stdout)
                self.assertEqual(info[:2], [version, version])
                self.assertEqual(Path(info[4]).resolve(), venv_dir.resolve())
                self.assertTrue(Path(info[2]).is_relative_to(venv_dir.resolve()), info)
                self.assertTrue(Path(info[3]).is_relative_to(venv_dir.resolve()), info)
                return Path(info[3])

            def installed(root, *args, code=0):
                return run(otto, *args, cwd=root, code=code)

            def from_source(root, *args):
                return run(sys.executable, "-I", "-c", SOURCE_CLI, SOURCE, *args, cwd=root)

            def refresh(root):
                installed(root, "skills", "build")
                installed(root, "views", "generate")
                self.assertEqual(installed(root, "skills", "check").stdout, "")
                self.assertEqual(installed(root, "check").stdout, "")

            def write(root, relative, data):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
                return path

            def local_engineer(root):
                write(root, "agent/roles/engineer.md", ROLE.replace("\n", "\r\n"))
                write(root, "agent/roles/engineer/inspect-build.md", STREAM)

            def create(root, name, template="standard", code=0):
                return run(python, "-I", "-c", CREATE, name, template, cwd=root, code=code)

            def authored(root):
                return {name: data for name, data in snapshot(root).items()
                        if ".generated" not in Path(name).parts and "__pycache__" not in Path(name).parts}

            def read(root, identity):
                return json.loads(installed(root, "guidance", "show", identity, "--json").stdout)

            assets = install(new_wheel, new_sha, __version__)
            # Keep all relative link targets. The installed reader must reject
            # a different catalogue before we exercise the candidate selection.
            dev = shutil.copytree(checkout, scratch / "candidate-consumer", symlinks=True) / "dev"
            prepare_candidate_dev(dev)
            candidate_pin = (dev / "otto.toml").read_bytes()
            pinned = tomllib.loads(dev_pin.decode())
            selected_dev = tomllib.loads(candidate_pin.decode())
            for key in ("version", "sha256"):
                pinned["organisation"][key] = selected_dev["organisation"][key]
            self.assertEqual(pinned, selected_dev)
            if candidate_pin != dev_pin:
                before = snapshot(exported_dev)
                refused = installed(exported_dev, "skills", "build", code=1)
                self.assertRegex(refused.stderr, "organisation 'software' (version|sha256) "
                                                 "does not match the installed catalogue")
                self.assertEqual(snapshot(exported_dev), before)
            engineering = scratch / "engineering"
            run(otto, "new", engineering, "--name", "engineering", "--template", "projects")
            local_engineer(engineering)
            shutil.copytree(checkout / "tests/fixtures/foundation/agent-tests/cases",
                            engineering / "agent-tests/cases", dirs_exist_ok=True)
            create(engineering, "standard-first")
            create(engineering, "loop-first", "loop")
            self.assertFalse((engineering / "projects/standard-first/rounds.md").exists())
            self.assertTrue((engineering / "projects/loop-first/rounds.md").is_file())
            self.assertTrue((engineering / "vision/summary.md").is_file())

            # A fresh nested workspace has different root/vision selection;
            # its caller-owned repository file remains byte-identical.
            repo = scratch / "studio-repository"
            repo.mkdir()
            run("git", "init", "-q", cwd=repo)
            note = write(repo, "local-note.txt", b"Keep caller bytes.\r\n")
            run("git", "add", "local-note.txt", cwd=repo)
            run("git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-qm", "scratch repository", cwd=repo)
            studio = repo / "work" / "notes"
            run(otto, "new", studio, "--repo-root", repo, "--without-vision", "--name", "studio",
                "--template", "projects")
            self.assertEqual(note.read_bytes(), b"Keep caller bytes.\r\n")
            self.assertFalse((studio / "vision").exists())
            self.assertTrue((repo / ".github/ISSUE_TEMPLATE/intake.md").is_file())
            self.assertFalse((studio / ".github").exists())

            # Existing Marketing fixture deliberately has different kinds,
            # pipelines, local workstreams and vocabulary. Its existing
            # synthetic record adapter is not used by the guidance reader.
            marketing = scratch / "marketing"
            shutil.copytree(checkout / "tests/fixtures/marketing", marketing)
            for root in (dev, engineering, studio, marketing):
                with self.subTest(workspace=root.name):
                    refresh(root)
                    before = authored(root)
                    rows = json.loads(installed(root, "guidance", "list", "--json").stdout)
                    self.assertEqual(rows, json.loads(from_source(
                        root, "guidance", "list", "--json").stdout))
                    common = [row for row in rows if row["origin"] == "otto"]
                    self.assertEqual({row["id"] for row in common if row["kind"] == "role"},
                                     {"otto:roles/" + role for role in
                                      ("chairman", "initiative-lead", "leader", "manager",
                                       "mr-backstop", "orchestrator", "qualifier", "worker")})
                    for row in common:
                        self.assertEqual(row["package_version"], __version__)
                        self.assertIsNone(row["verified_commit"])
                        path = assets / row["path"]
                        self.assertEqual(path.read_bytes(), (candidate / row["path"]).read_bytes())
                        self.assertEqual(row["content_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
                    for role in ("chairman", "leader", "orchestrator", "manager", "worker"):
                        role_id = "otto:roles/" + role
                        self.assertEqual(read(root, role_id), json.loads(from_source(
                            root, "guidance", "show", role_id, "--json").stdout))
                        selection = json.loads(installed(
                            root, "workstreams", "--role", role, "--json").stdout)
                        self.assertEqual(selection, json.loads(from_source(
                            root, "workstreams", "--role", role, "--json").stdout))
                        self.assertTrue(selection["workstreams"])
                    if root == dev:
                        # The inherited plan carries Otto dev's additive rules;
                        # the skill's repository remains the installed assets.
                        skill = root / ".generated/skills/otto-plan"
                        self.assertEqual((skill / "repo").resolve(), assets)
                        self.assertIn("refs/otto/tasks/<plan>", (skill / "SKILL.md").read_text())
                        self.assertFalse((root / ".generated/skills/otto-dev-plan").exists())
                    elif root == marketing:
                        # An unmanaged empty-base workspace keeps inherited
                        # guidance available (stand-up) but activates no inherited
                        # role or workstream, so Otto's plan package is not
                        # generated there.
                        self.assertFalse((root / ".generated/skills/otto-plan").exists())
                        self.assertEqual((root / ".generated/skills/otto-stand-up/repo").resolve(), assets)
                    else:
                        self.assertEqual((root / ".generated/skills/otto-plan/repo").resolve(), assets)
                    self.assertEqual(authored(root), before, "discovery rewrote local source")
                    print(f"F-5 {root.name}: {len(rows)} exact source/wheel inventory rows; "
                          f"{len(common)} inherited, {len(rows) - len(common)} local")
            self.assertEqual((dev / "otto.toml").read_bytes(), candidate_pin)
            self.assertEqual((exported_dev / "otto.toml").read_bytes(), dev_pin)
            self.assertIn("project:complete-workspace-foundation", installed(
                dev, "pipeline", "show", "delivery", "release:workspace-delivery").stdout)
            selected = json.loads(installed(
                engineering, "workstreams", "--role", "engineer", "--json").stdout)["workstreams"]
            self.assertEqual(selected[0]["canonical_id"],
                             "workspace:engineering:roles/engineer/inspect-build")
            self.assertEqual(selected, json.loads(from_source(
                engineering, "workstreams", "--role", "engineer", "--json").stdout)["workstreams"])
            self.assertTrue(any(row["canonical_id"] == "workspace:demo-marketing:shared/workstreams/research"
                                for row in json.loads(installed(
                                    marketing, "workstreams", "--role", "manager", "--json").stdout)["workstreams"]))

            # Cold source/navigation and deterministic board serialization
            # only; these are not an actor's behavior or a real board post.
            for role, stream, phrase in (
                ("leader", "check-in", "## Report by role"),
                ("worker", "hand-over", "## Candidate handoff"),
                ("manager", "start-session", "Refuse absent, pending, refused or conflicting authority"),
                ("manager", "review", "Reviews follow what the plan needs, never a route"),
            ):
                identity = "otto:workstreams/" + stream
                self.assertIn(identity, read(engineering, "otto:roles/" + role)["body"])
                self.assertIn(phrase, read(engineering, identity)["source"])
            run(python, "-I", "-c", HANDOFF, cwd=engineering)
            for action in ("list", "status", "coverage"):
                self.assertEqual(installed(engineering, "agent-test", action).stdout,
                                 from_source(engineering, "agent-test", action).stdout)
            statuses = dict(line.split("\t")[:2] for line in
                            installed(engineering, "agent-test", "status").stdout.splitlines())
            self.assertEqual({name: statuses[name] for name in CASES},
                             {name: "never run" for name in CASES})
            coverage = installed(engineering, "agent-test", "coverage").stdout
            self.assertIn("otto:roles/leader\tlead-check-in", coverage)
            self.assertIn("otto:roles/worker\tworker-handoff", coverage)
            self.assertIn("otto:workstreams/review\treview-stop-selection", coverage)

            # Discriminating failures must not mutate authored files.
            before = snapshot(engineering)
            for args, message in (
                (("guidance", "show", "otto:absent"), "missing guidance identity"),
                (("guidance", "show", "stand-up"), "ambiguous guidance identity"),
                (("workstreams", "--role", "absent"), "unknown role"),
            ):
                self.assertIn(message, installed(engineering, *args, code=1).stderr)
            self.assertIn("unknown project template", create(
                engineering, "invalid-first", "absent", code=1).stderr)
            self.assertIn("destination already exists", run(
                otto, "new", engineering, code=1).stderr)
            self.assertEqual(snapshot(engineering), before)
            rounds = engineering / "projects/loop-first/rounds.md"
            raw = rounds.read_bytes()
            rounds.unlink()
            self.assertIn("missing required document rounds.md",
                          installed(engineering, "check", code=1).stdout)
            rounds.write_bytes(raw)
            case = engineering / "agent-tests/cases/lead-check-in.md"
            raw = case.read_bytes()
            for invalid in (b"otto:absent", b"otto:roles/leader#absent-anchor"):
                case.write_bytes(raw.replace(b"otto:roles/leader", invalid, 1))
                error = installed(engineering, "agent-test", "list", code=1).stdout
                self.assertIn("covered inherited guidance", error)
            case.write_bytes(raw)
            refresh(engineering)
            self.assertEqual(authored(engineering), {name: data for name, data in before.items()
                            if ".generated" not in Path(name).parts and "__pycache__" not in Path(name).parts})

            destination = scratch / "skills-destination"
            destination.mkdir()
            self.assertIn("would-link", installed(
                engineering, "skills", "install", "--dry-run", "--destination", destination).stdout)
            self.assertEqual(list(destination.iterdir()), [])
            installed(engineering, "skills", "install", "--destination", destination)
            self.assertEqual((destination / "otto-plan").resolve(),
                             engineering / ".generated/skills/otto-plan")
            foreign = snapshot(destination)
            for flags in (("--dry-run",), ()):
                failure = installed(studio, "skills", "install", *flags,
                                    "--destination", destination, code=1)
                self.assertIn("foreign symlink", failure.stdout + failure.stderr)
                self.assertEqual(snapshot(destination), foreign)

            # A populated real-inheritance upgrade, not the existing
            # deliberately local-only pin-isolation control. Only the
            # synthetic older package's three stated inputs differ.
            self.assertEqual(install(old_wheel, old_sha, OLD_VERSION), assets)
            populated = scratch / "populated"
            run(otto, "new", populated, "--name", "populated", "--template", "projects")
            seed_pre_catalogue_declaration(self, populated)
            # The older package is synthetic; seed the exact historical
            # pre-retirement front door before authoring or generation.
            write(populated, "agent/start.md", PRE_F6_START + LOCAL_FRONT_DOOR_RULE)
            local_engineer(populated)
            create(populated, "historical-standard")
            create(populated, "historical-loop", "loop")
            write(populated, "projects/historical-standard/evidence.txt", b"Owner receipt: caf\xc3\xa9.\r\n")
            refresh(populated)
            old_record = read(populated, "otto:stand-up")
            self.assertIn(OLD_GUIDANCE, old_record["source"])
            local_record = read(populated, "workspace:populated:roles/engineer")
            self.assertIn(OLD_TEMPLATE, (populated / "projects/historical-standard/plan.md").read_text())
            old_destination = scratch / "upgrade-destination"
            old_destination.mkdir()
            installed(populated, "skills", "install", "--destination", old_destination)
            installed_links = snapshot(old_destination)
            frozen, local = snapshot(populated), authored(populated)
            expected = {"selected": False,
                        "projects": ["project:historical-loop", "project:historical-standard"]}
            self.assertEqual(json.loads(run(python, "-I", "-c", PROJECT_PROBE, cwd=populated).stdout),
                             expected)
            self.assertEqual(install(new_wheel, new_sha, __version__), assets)
            self.assertEqual(snapshot(populated), frozen, "pin installation modified workspace")
            self.assertEqual(json.loads(run(python, "-I", "-c", PROJECT_PROBE, cwd=populated).stdout),
                             expected)
            current = read(populated, "otto:stand-up")
            self.assertIn(CURRENT_GUIDANCE, current["source"])
            self.assertNotEqual(current["content_sha256"], old_record["content_sha256"])
            self.assertEqual(read(populated, "workspace:populated:roles/engineer"), local_record)
            installed(populated, "skills", "check", code=1)
            refresh(populated)
            self.assertEqual(authored(populated), local)
            installed(populated, "skills", "install", "--destination", old_destination)
            self.assertEqual(snapshot(old_destination), installed_links)
            converged = snapshot(populated)
            refresh(populated)
            self.assertEqual(snapshot(populated), converged)
            create(populated, "current-standard")
            self.assertNotIn(OLD_TEMPLATE, (populated / "projects/current-standard/plan.md").read_text())
            self.assertEqual((populated / "projects/historical-standard/plan.md").read_bytes(),
                             local["projects/historical-standard/plan.md"][1:])
            refresh(populated)

            # Preserve the original F-5 pin-only and regeneration assertions
            # above. They deliberately do not imply that the stale front door
            # works. Now exercise the separately reviewed R1.1 edit using the
            # actual installed candidate, not an imported source checkout.
            self.assertEqual((populated / "agent/start.md").read_bytes(),
                             PRE_F6_START + LOCAL_FRONT_DOOR_RULE)
            self.assertIn(b"otto:run-contract", PRE_F6_START)
            self.assertFalse((assets / "guidance/run-contract.md").exists())
            self.assertIn("missing guidance identity", installed(
                populated, "guidance", "show", "otto:run-contract", code=1).stderr)
            candidate_starter = candidate / "otto/starter/agent/start.md"
            installed_starter = assets.parent / "starter/agent/start.md"
            self.assertEqual(installed_starter.read_bytes(), candidate_starter.read_bytes())

            def invoke(request, proposal):
                return json.loads(run(python, "-I", "-c", FRONT_DOOR_SETUP,
                                      request, proposal, cwd=populated).stdout)

            repaired = exercise_pre_f6_front_door(
                self, populated, installed_starter.read_bytes(), invoke)
            # Follow the reader commands from the repaired front door, binding
            # each result to actual candidate package bytes and identity.
            identities = set(re.findall(r"otto guidance show (otto:[a-z/-]+)",
                                        repaired.decode("utf-8")))
            self.assertEqual(identities, {
                "otto:workstreams/start-session", "otto:workstreams/hand-over",
                "otto:workstreams/check-in", "otto:roles/worker",
                "otto:operating-contract", "otto:settings",
                "otto:workstreams/declare-a-command",
            })
            for identity in sorted(identities):
                record = read(populated, identity)
                self.assertEqual(record["id"], identity)
                self.assertEqual(record["origin"], "otto")
                self.assertEqual(record["package_version"], __version__)
                path = Path(record["path"])
                self.assertEqual((assets / path).read_bytes(), (candidate / path).read_bytes())
                self.assertEqual(record["content_sha256"],
                                 hashlib.sha256((assets / path).read_bytes()).hexdigest())
            after_edit = {name: data for name, data in authored(populated).items()
                          if name != ".git" and not name.startswith(".git/")}
            refresh(populated)
            self.assertEqual({name: data for name, data in authored(populated).items()
                              if name != ".git" and not name.startswith(".git/")}, after_edit)
            start_skill = populated / ".generated/skills/populated-start/SKILL.md"
            self.assertIn(b"otto:operating-contract", start_skill.read_bytes())
            self.assertNotIn(b"otto:run-contract", start_skill.read_bytes())
            converged = snapshot(populated)
            refresh(populated)
            self.assertEqual(snapshot(populated), converged)
            print("F-5 R1.1: actual historical front door repaired by reviewed setup; "
                  "installed candidate operating layer reached; regeneration converged")
            print("F-5 populated upgrade: local authored bytes retained, shared guidance changed, "
                  "owned skill links preserved, generation converged, new template consumed; "
                  "actor/judge and real handoff not run")


if __name__ == "__main__":
    unittest.main()
