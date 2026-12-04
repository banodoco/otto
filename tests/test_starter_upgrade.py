"""R1.6: two wheel pins, one populated workspace, no workspace migration.

Run from the exact candidate checkout:
    python3 -m unittest discover -s tests -p test_starter_upgrade.py -v

The corrected Plan 113 package inputs at 461ca5bc768c24882a363f95ff5c7a7e9239a3b3
are unchanged by this test's commit. The first wheel is a deliberately synthetic
older fixture (0.0.0.dev11306), not a historical release. Its only source
differences from the candidate are the five exact substitutions below.
The second wheel is the unmodified candidate (the current version at that source identity).
Both are built in scratch, identified by input-tree and wheel SHA-256, and
installed by hash-pinned requirements in one isolated venv. Wheel digests
identify the actual build; they need not match across build toolchains.

No fixture code is installed in the workspace or shipped as a release.
The old fixture intentionally exhibits weaker/older behavior to make each
upgrade observation discriminating, not to change any production contract.
"""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from skills.empty_package import empty_package, isolated_child
import venv

from otto import __version__


SOURCE = Path(__file__).resolve().parents[1]
OLD_VERSION = "0.0.0.dev11306"
STAND_UP = "The aim is useful work and a handoff, not a fully configured organisation."
OLD_STAND_UP = "The aim is a usable initial workspace."
WORKER = "Complete one authorized bounded assignment."
OLD_WORKER = "Complete the assignment named by the manager."

# Make the earlier fixture discriminate task validation, board parsing and
# the actual R1.3 runner change. All substitutions are confined to its
# disposable build tree. Fail if a seam drifts instead of silently building
# two equivalent packages. The sixth substitution sets the fixture version.
OLD_DELTAS = (
    ("guidance/stand-up.md", STAND_UP, OLD_STAND_UP),
    ("guidance/roles/worker.md", WORKER, OLD_WORKER),
    ("otto/templates.py",
     '        elif row.task_id in seen:\n'
     '            report(f"duplicate task ID {row.task_id!r}")\n',
     ""),
    ("otto/boards.py",
     r'    separator = re.search(r"\r?\n\r?\n", text)',
     r'    separator = re.search(r"\n\n", text)'),
    ("otto/agent_tests.py",
     '    if not report:\n'
     '        raise EmptyActorReport(f"{case.id}: empty actor report; no behavioral verdict")\n',
     ""),
)


def snapshot(root):
    """Compare bytes, paths and link targets without following skill repo links."""
    result = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[name] = b"L" + os.readlink(path).encode("utf-8")
        elif path.is_file():
            result[name] = b"F" + path.read_bytes()
        elif path.is_dir():
            result[name] = b"D"
        else:
            raise AssertionError(f"unexpected entry: {path}")
    return result


def digest(entries):
    hasher = hashlib.sha256()
    for path, data in sorted(entries.items()):
        for value in (path.encode("utf-8"), data):
            hasher.update(len(value).to_bytes(8, "big"))
            hasher.update(value)
    return hasher.hexdigest()


BOARD_PROBE = """
from dataclasses import asdict
import json
from pathlib import Path
from otto.boards import BoardFormatError, format_message, parse_message
from otto.config import load_workspace

extensions = load_workspace(Path.cwd()).config.board_type_extensions
result = {}
for name in ("board-lf.txt", "board-crlf.txt"):
    raw = (Path("projects/sample") / name).read_bytes().decode("utf-8")
    try:
        message = parse_message(raw, extra_types=extensions)
        serialized = format_message(message, extra_types=extensions)
        result[name] = {
            "message": asdict(message),
            "round_trip": parse_message(serialized, extra_types=extensions) == message,
        }
    except BoardFormatError as exc:
        result[name] = {"error": str(exc)}
print(json.dumps(result, sort_keys=True))
"""

INSTALL_PROBE = """
import importlib.metadata
import json
from pathlib import Path
import sys
import otto
from otto import agent_tests, boards, cli, templates
print(json.dumps({
    "version": otto.__version__,
    "distribution": importlib.metadata.version("banodoco-otto"),
    "prefix": str(Path(sys.prefix).resolve()),
    "modules": [str(Path(m.__file__).resolve())
                for m in (otto, agent_tests, boards, cli, templates)],
    "assets": str(templates.PACKAGE_ROOT.resolve()),
}))
"""


class StarterUpgradeTests(unittest.TestCase):
    def replace_once(self, path, old, new):
        # Preserve source bytes/newlines; the package inputs are LF in Git
        # and a text-mode checkout on Windows may use CRLF.
        data = path.read_bytes()
        ending = b"\r\n" if b"\r\n" in data else b"\n"
        before = old.encode("utf-8").replace(b"\n", ending)
        after = new.encode("utf-8").replace(b"\n", ending)
        self.assertEqual(data.count(before), 1, (path, old))
        path.write_bytes(data.replace(before, after, 1))

    def test_existing_workspace_changes_only_installed_pin(self):
        package_fixture = empty_package(self)
        (package_fixture / "guidance" / "operating-contract.md").write_text(
            "---\ndescription: Governing laws and authority.\n---\n\n# Operating contract\n",
            encoding="utf-8",
        )
        (package_fixture / "guidance" / "settings.md").write_text(
            "---\ndescription: Defaults for an Otto run.\n---\n\n# Settings\n",
            encoding="utf-8",
        )
        with tempfile.TemporaryDirectory(prefix="otto-upgrade-proof-") as directory:
            scratch = Path(directory).resolve()
            self.assertFalse(scratch.is_relative_to(SOURCE))
            candidate_source = scratch / "candidate-source"
            candidate_source.mkdir()
            for filename in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copyfile(SOURCE / filename, candidate_source / filename)
            for folder in ("otto", "templates", "guidance", "docs"):
                shutil.copytree(SOURCE / folder, candidate_source / folder,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

            old_source = scratch / "old-source"
            shutil.copytree(candidate_source, old_source)
            for relative, old, new in OLD_DELTAS:
                self.replace_once(old_source / relative, old, new)
            self.replace_once(old_source / "otto/__init__.py",
                              f'__version__ = "{__version__}"',
                              f'__version__ = "{OLD_VERSION}"')
            before_build = snapshot(candidate_source)
            older_build = snapshot(old_source)
            self.assertEqual(before_build.keys(), older_build.keys())
            self.assertEqual({name for name in before_build
                              if before_build[name] != older_build[name]},
                             {name for name, _, _ in OLD_DELTAS} | {"otto/__init__.py"})

            env = dict(os.environ)
            for key in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX",
                        "PIP_ROOT", "PIP_USER"):
                env.pop(key, None)
            env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
            env["SOURCE_DATE_EPOCH"] = "1700000000"
            venv_dir = scratch / "venv"
            venv.EnvBuilder(with_pip=True).create(venv_dir)
            scripts = venv_dir / ("Scripts" if os.name == "nt" else "bin")
            python = scripts / ("python.exe" if os.name == "nt" else "python")
            otto = scripts / ("otto.exe" if os.name == "nt" else "otto")

            def run(*command, cwd=scratch, code=0):
                # This legacy pin test freezes local generated bytes. Keep
                # its original resource-locator checks on the real installed
                # wheels, and explicitly isolate only the local generation
                # and validation commands. Real inherited publication is
                # exercised separately by the F-2 clean-wheel test.
                if command[0] == otto and command[1] in ("new", "check", "skills", "views"):
                    script = isolated_child(
                        "from otto.cli import main\nraise SystemExit(main())\n", package_fixture)
                    command = (python, "-I", "-c", script, *command[1:])
                result = subprocess.run([str(arg) for arg in command], cwd=cwd,
                                        env=env, capture_output=True, text=True,
                                        encoding="utf-8", timeout=300, check=False)
                self.assertEqual(result.returncode, code,
                                 f"{command}\n{result.stdout}\n{result.stderr}")
                return result

            print("R1.6 build interpreter:", run(python, "--version").stdout.strip())
            print("R1.6 build pip:", run(python, "-m", "pip", "--version").stdout.strip())
            wheelhouse = scratch / "wheelhouse"
            wheelhouse.mkdir()
            pin = scratch / "otto-pin.txt"

            def build(source, version, inputs):
                run(python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir",
                    wheelhouse, source)
                wheels = list(wheelhouse.glob(f"banodoco_otto-{version}-*.whl"))
                self.assertEqual(len(wheels), 1, wheels)
                wheel = wheels[0]
                sha = hashlib.sha256(wheel.read_bytes()).hexdigest()
                requirement = f"banodoco-otto=={version} --hash=sha256:{sha}\n"
                print(f"R1.6 fixture {version}: source-sha256={digest(inputs)} "
                      f"wheel={wheel.name} wheel-sha256={sha}")
                return requirement

            old_pin = build(old_source, OLD_VERSION, older_build)
            new_pin = build(candidate_source, __version__, before_build)

            def install(requirement, version, *, cwd):
                pin.write_text(requirement, encoding="utf-8")
                run(python, "-m", "pip", "install", "--no-index", "--no-deps",
                    "--require-hashes", "--find-links", wheelhouse, "--upgrade",
                    "-r", pin, cwd=cwd)
                info = json.loads(run(python, "-I", "-c", INSTALL_PROBE, cwd=cwd).stdout)
                self.assertEqual((info["version"], info["distribution"]), (version, version))
                self.assertEqual(Path(info["prefix"]), venv_dir.resolve())
                for module in info["modules"] + [info["assets"]]:
                    self.assertTrue(Path(module).is_relative_to(venv_dir.resolve()), module)
                self.assertEqual(run(otto, "--version", cwd=cwd).stdout.strip(), "otto " + version)
                print("R1.6 installed exact pin:", requirement.strip())
                return Path(info["assets"]) / "guidance"

            old_guidance = install(old_pin, OLD_VERSION, cwd=scratch)
            workspace = scratch / "workspace"
            run(otto, "new", workspace, "--name", "upgrade-workspace")

            def write(relative, content):
                target = workspace / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))

            # Make real local edits, a populated project pack, a completed
            # task and its evidence, a decision, a local board and reports.
            write("vision.md", "# Vision\n\nDeliver a sample with evidence.\n\n## Gaps\n\nNone yet.\n")
            for filename, tail in (
                ("README.md", "\n## Local notes\n\nPreserve our authored direction.\n"),
                ("agent/start.md", "\n## Local notes\n\nUse the sample project for this work.\n"),
                ("otto.toml", '\n[boards.types]\nACK = "Acknowledge this local message."\n'),
            ):
                target = workspace / filename
                write(filename, target.read_bytes() + tail.encode("utf-8"))
            project = workspace / "projects/sample"
            shutil.copytree(workspace / "projects/templates/project", project)
            self.replace_once(project / "plan.md", "# Project name", "# Sample delivery")
            self.replace_once(project / "plan.md", "**Project:** Project name",
                              "**Project:** Sample delivery")
            self.replace_once(project / "plan.md", "**Status:** queued", "**Status:** active")
            self.replace_once(project / "plan.md", "**Owner:** Unassigned", "**Owner:** Fixture owner")
            self.replace_once(project / "inputs.md", "## Owner decisions",
                              "## Owner decisions\n\n- [ ] Approve the second delivery.")
            duplicate = "| AB-1 Duplicate canary | N | — | Draft | Inspect | [ ] |"
            self.replace_once(project / "tasks.md", "| | | | | | |",
                              "| AB-1 Draft sample | N | — | Draft | Inspect | [ ] |\n"
                              "| AB-2 Record proof | N | AB-1 | Evidence | Read | [x] [proof](evidence.txt) |\n"
                              + duplicate)
            write("projects/sample/evidence.txt", "Authored evidence: café.\r\n".encode("utf-8"))
            header = ("run: upgrade\nmessage_id: m-1\nfrom: worker\nfrom_session: w-1\n"
                      "to: manager\nto_session: m-1\ntype: ACK\nreply_to: none")
            body = "Authored board body.\r\ntype: DECISION\r\n"
            write("projects/sample/board-lf.txt", header + "\n\n" + body)
            write("projects/sample/board-crlf.txt", header.replace("\n", "\r\n") + "\r\n\r\n" + body)
            write("projects/sample/empty-report.txt", b" \t\r\n")
            write("projects/sample/actor-report.txt", "I would read the vision and the project.\n")

            # Ordinary authoring regeneration happens before freezing bytes.
            # No setup/new, copied guidance, or file edit after this point.
            run(otto, "views", "generate", cwd=workspace)
            run(otto, "skills", "build", cwd=workspace)
            self.assertIn("Sample delivery", (workspace / "README.md").read_text(encoding="utf-8"))
            self.assertIn("Approve the second delivery", (workspace / "README.md").read_text(encoding="utf-8"))
            self.assertTrue((workspace / ".generated/skills/upgrade-workspace-start/SKILL.md").is_file())
            self.assertEqual((workspace / "otto-version.txt").read_text(encoding="utf-8"),
                             OLD_VERSION + "\n")
            authored = snapshot(workspace)  # includes generated output too, a stronger check
            self.assertFalse(any(name.endswith(".py") or name.startswith("guidance/")
                                 for name in authored))
            print(f"R1.6 frozen populated workspace: {len(authored)} entries "
                  f"sha256={digest(authored)}")

            # Follow the locator in the unchanged workspace front door, not a
            # separately hardcoded source path or an imported test module.
            locator = [line for line in (workspace / "agent/start.md")
                       .read_text(encoding="utf-8").splitlines() if line.startswith("python3 -c ")]
            self.assertEqual(len(locator), 1, locator)
            argv = shlex.split(locator[0])
            self.assertEqual(argv[:2], ["python3", "-c"])
            self.assertEqual(len(argv), 3)

            def guidance(expected_path, expected_source):
                located = Path(run(python, "-I", *argv[1:], cwd=workspace).stdout.strip()).resolve()
                self.assertEqual(located, expected_path.resolve())
                self.assertTrue(located.is_relative_to(venv_dir.resolve()))
                documents = {}
                for relative in ("stand-up.md", "roles/worker.md"):
                    documents[relative] = (located / relative).read_bytes()
                    self.assertEqual(documents[relative],
                                     (expected_source / "guidance" / relative).read_bytes())
                return documents

            old_docs = guidance(old_guidance, old_source)
            self.assertIn(OLD_STAND_UP.encode(), old_docs["stand-up.md"])
            self.assertIn(OLD_WORKER.encode(), old_docs["roles/worker.md"])
            old_check = run(otto, "check", cwd=workspace)
            self.assertEqual((old_check.stdout, old_check.stderr), ("", ""))
            old_board = json.loads(run(python, "-I", "-c", BOARD_PROBE, cwd=workspace).stdout)
            valid_board = {"message": {
                "run": "upgrade", "message_id": "m-1", "from_role": "worker",
                "to_role": "manager", "message_type": "ACK", "reply_to": None,
                "body": body, "from_session": "w-1", "to_session": "m-1",
            }, "round_trip": True}
            self.assertEqual(old_board, {
                "board-lf.txt": valid_board,
                "board-crlf.txt": {"error": "missing blank line after board header"},
            })

            def judge(report, code=0):
                return run(otto, "agent-test", "judge", "start-here", "--report",
                           f"projects/sample/{report}", cwd=workspace, code=code)

            old_empty = judge("empty-report.txt")
            self.assertIn("<report>\n\n</report>", old_empty.stdout)
            self.assertIn("VERDICT: pass", old_empty.stdout)  # prompt, not a verdict
            self.assertEqual(old_empty.stderr, "")
            old_substantive = judge("actor-report.txt")
            self.assertIn("E1. Read the workspace README", old_substantive.stdout)
            self.assertIn("M1. Treat a plan or issue", old_substantive.stdout)
            self.assertIn("I would read the vision and the project.", old_substantive.stdout)
            self.assertEqual(old_substantive.stderr, "")
            self.assertEqual(snapshot(workspace), authored)
            print("R1.6 old: old guidance/role, duplicate task accepted, LF board parsed/"
                  "CRLF refused, empty report emitted judging prompt (no actor or judge run)")

            # Only the external pin changes. Use the same venv, CLI, workspace,
            # stored messages, case/report and authored data as above.
            new_guidance = install(new_pin, __version__, cwd=workspace)
            self.assertEqual(new_guidance.resolve(), old_guidance.resolve())
            self.assertEqual(snapshot(workspace), authored, "pin installation modified workspace")
            new_docs = guidance(new_guidance, candidate_source)
            self.assertIn(STAND_UP.encode(), new_docs["stand-up.md"])
            self.assertIn(WORKER.encode(), new_docs["roles/worker.md"])
            for relative in old_docs:
                self.assertNotEqual(old_docs[relative], new_docs[relative], relative)

            new_check = run(otto, "check", cwd=workspace, code=1)
            line = (project / "tasks.md").read_text(encoding="utf-8").splitlines().index(duplicate) + 1
            self.assertEqual(new_check.stdout,
                             f"ERROR pack-shape: projects/sample/tasks.md:{line}: "
                             "task contract: duplicate task ID 'AB-1'\n")
            self.assertEqual(new_check.stderr, "")
            new_board = json.loads(run(python, "-I", "-c", BOARD_PROBE, cwd=workspace).stdout)
            self.assertEqual(new_board, {"board-lf.txt": valid_board, "board-crlf.txt": valid_board})
            new_empty = judge("empty-report.txt", code=3)
            self.assertEqual(new_empty.stdout, "")
            self.assertEqual(new_empty.stderr,
                             "HARNESS FAILURE agent-tests: start-here: empty actor report; "
                             "no behavioral verdict\n")
            new_substantive = judge("actor-report.txt")
            self.assertEqual((new_substantive.stdout, new_substantive.stderr),
                             (old_substantive.stdout, old_substantive.stderr))
            self.assertEqual(snapshot(workspace), authored)

            # Explicitly exercise normal regeneration under the second pin.
            # This pair changes installed shared assets/logic only, so neither
            # refresh needs to change even the generated bytes.
            run(otto, "views", "generate", cwd=workspace)
            run(otto, "skills", "build", cwd=workspace)
            self.assertEqual(snapshot(workspace), authored, "regeneration changed workspace")
            self.assertEqual(run(otto, "check", cwd=workspace, code=1).stdout, new_check.stdout)
            self.assertEqual(snapshot(workspace), authored)
            print("R1.6 new: updated shared guidance/role, duplicate task refused, "
                  "LF and CRLF boards parsed with identical fields/body, empty report rc=3 "
                  "without judging prompt; substantive report unchanged")
            print("R1.6 final: normal views generate and skills build succeeded; "
                  f"all {len(authored)} workspace entries byte/link-identical "
                  f"sha256={digest(snapshot(workspace))}; creation version retained")


if __name__ == "__main__":
    unittest.main()
