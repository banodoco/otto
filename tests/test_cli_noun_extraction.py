"""P3-F2: noun decisions live in importable library use cases, not in ``otto.cli``.

Three claims, each proved against the real code:

1. a library module — setup, upgrade, the check registry, the task and host
   use cases, the command tree, and the delivery pack's setup composers — imports
   without ``otto.cli`` entering ``sys.modules`` (a fresh interpreter per module,
   so another test's import cannot mask a dependency);
2. for ``otto new`` the library use case and the CLI reach the same decision and
   the same refusal reason, and a refused or previewed invocation writes nothing;
3. an internal failure is reported under its own diagnostic, apart from a user
   refusal. P3-R1.5 narrowed what counts as a refusal: the builtin
   ``ValueError``/``OSError`` posture is a refusal, but a bare ``RuntimeError``
   (the codebase's own defect type, ``otto.exits.InternalFailure``, subclasses
   it) is an internal failure that keeps its traceback rather than being shown
   as bad input.
"""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from otto import cli, exits
from otto.bootstrap import workspace_setup
from otto.outcomes import Refused

REPO_ROOT = Path(__file__).resolve().parents[1]

LIBRARY_MODULES = (
    "otto.engine.repo_setup",
    "otto.bootstrap.workspace_setup",
    "otto.bootstrap.workspace_registry",
    "otto.bootstrap.command_tree",
    "otto.bootstrap.task_dispatch",
    "otto.bootstrap.host_control",
    "otto.bootstrap.board_watch",
    "otto.packs.delivery.delivery",
    "otto.packs.delivery.contribution_setup",
    "otto.packs.delivery.contribution_auto_merge",
    "otto.checks",
    "otto.declarations",
    "otto.transitions",
)


def _tree(root: Path) -> dict[str, bytes | str]:
    """Every path under ``root`` with its bytes (or link target): the write witness."""
    seen: dict[str, bytes | str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            seen[relative] = str(path.readlink())
        elif path.is_file():
            seen[relative] = path.read_bytes()
        else:
            seen[relative] = b""
    return seen


def _main(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = cli.main(list(argv))
    return status, out.getvalue(), err.getvalue()


class LibraryImportsNoCliTests(unittest.TestCase):
    def test_importing_a_library_module_never_imports_otto_cli(self):
        for module in LIBRARY_MODULES:
            with self.subTest(module=module):
                probe = ("import importlib, sys\n"
                         f"importlib.import_module({module!r})\n"
                         "sys.exit(1 if 'otto.cli' in sys.modules else 0)\n")
                result = subprocess.run([sys.executable, "-B", "-c", probe], cwd=REPO_ROOT,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0,
                                 f"importing {module} pulled in otto.cli\n{result.stderr}")

    def test_the_prose_floor_reads_the_live_tree_without_the_cli_facade(self):
        probe = ("import sys\n"
                 "from otto import checks\n"
                 "from otto.bootstrap import command_tree\n"
                 "verbs = checks._subcommands(command_tree._parser())\n"
                 "assert 'setup' in verbs and 'new' in verbs, sorted(verbs)\n"
                 "sys.exit(1 if 'otto.cli' in sys.modules else 0)\n")
        result = subprocess.run([sys.executable, "-B", "-c", probe], cwd=REPO_ROOT,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class NewWorkspaceParityTests(unittest.TestCase):
    """``otto new`` is its use case plus rendering: same decision, same refusal."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name).resolve()

    def test_a_preview_is_the_use_case_payload_and_writes_nothing(self):
        target = self.tmp / "fresh"
        outcome = workspace_setup.create_workspace(target, "fresh", preview_only=True)
        self.assertFalse(outcome.refused)
        self.assertFalse(target.exists())
        before = _tree(self.tmp)

        status, out, _ = _main("new", str(target), "--name", "fresh", "--preview")

        self.assertEqual(status, exits.OK)
        self.assertEqual(json.loads(out), outcome.payload)
        self.assertEqual(_tree(self.tmp), before)

    def test_the_same_bad_input_is_the_same_refusal_and_writes_nothing(self):
        existing = self.tmp / "taken"
        existing.mkdir()
        (existing / "keep.md").write_text("mine\n", encoding="utf-8")
        before = _tree(self.tmp)

        with self.assertRaises(Refused) as library:
            workspace_setup.create_workspace(existing, "taken")
        status, out, err = _main("new", str(existing), "--name", "taken")

        self.assertEqual(status, exits.FAILURE)
        self.assertEqual(out, "")
        self.assertEqual(err.strip(), str(library.exception))
        self.assertIn("workspace destination already exists", err)
        self.assertEqual(library.exception.code, "new-refused")
        self.assertEqual(_tree(self.tmp), before)

    def test_a_bad_workspace_name_is_refused_before_any_write(self):
        before = _tree(self.tmp)
        with self.assertRaises(Refused) as library:
            workspace_setup.create_workspace(self.tmp / "ws", "Not Kebab")
        status, _, err = _main("new", str(self.tmp / "ws"), "--name", "Not Kebab")
        self.assertEqual(status, exits.FAILURE)
        self.assertEqual(err.strip(), str(library.exception))
        self.assertEqual(_tree(self.tmp), before)

    def test_setup_outside_its_repository_is_the_same_refusal_and_writes_nothing(self):
        repo, root = self.tmp / "repo", self.tmp / "elsewhere"
        repo.mkdir()
        root.mkdir()
        before = _tree(self.tmp)
        args = dict(owner="README.md", intake="agent/triage.md")

        with self.assertRaises(Refused) as library:
            workspace_setup.setup_workspace(
                root=root, repo_root=repo, context_file=None, protect_paths=(),
                candidate=True, ci=False, apply_id=None, **args)
        status, _, err = _main("--root", str(root), "setup", "--repo-root", str(repo),
                               "--owner", "README.md", "--intake", "agent/triage.md")

        self.assertEqual(status, exits.FAILURE)
        self.assertEqual(err.strip(), str(library.exception))
        self.assertEqual(str(library.exception), "workspace must be inside repository root")
        self.assertEqual(_tree(self.tmp), before)


class InternalFailureIsNotARefusalTests(unittest.TestCase):
    """The CLI says "internal failure" for a defect and nothing of the kind for a refusal."""

    def run_with(self, failure: BaseException):
        with patch.object(cli, "_setup_command", side_effect=failure):
            return _main("setup", "--repo-root", ".", "--owner", "o.md", "--intake", "i.md")

    def test_a_refusal_prints_its_reason_alone(self):
        # The typed refusal and the builtin input/environment posture (P1-0b:
        # ``Refused`` *is* a ``ValueError``) print their reason alone.
        for failure in (Refused("setup-refused", "owner record missing"),
                        ValueError("owner record missing"),
                        OSError("owner record missing")):
            with self.subTest(type=type(failure).__name__):
                status, _, err = self.run_with(failure)
                self.assertEqual(status, exits.FAILURE)
                self.assertEqual(err, "owner record missing\n")

    def test_a_defect_is_labelled_and_keeps_its_traceback(self):
        # P3-R1.5 moved a bare ``RuntimeError`` here: it is not a refusal (the
        # refusal value is a ``ValueError``), so an unexpected one keeps its
        # traceback under the internal-failure diagnostic.
        for failure in (exits.InternalFailure("unknown host command: nope"),
                        RuntimeError("owner record missing"),
                        TypeError("unsupported operand"), KeyError("missing"),
                        AttributeError("no attribute"), AssertionError("invariant")):
            with self.subTest(type=type(failure).__name__):
                status, _, err = self.run_with(failure)
                self.assertEqual(status, exits.FAILURE)
                first = err.splitlines()[0]
                self.assertTrue(first.startswith(
                    f"otto: internal failure ({type(failure).__name__}): "), first)
                self.assertIn("Traceback (most recent call last)", err)

    def test_an_unreachable_host_command_is_an_internal_failure_not_a_refusal(self):
        from otto.bootstrap import host_control
        from types import SimpleNamespace
        args = SimpleNamespace(host_command="nonexistent", state_dir=Path("."), adapter="omp-relay",
                               base_url=None, json=True, binding_id="b", generation=None,
                               session=None)
        with patch("otto.hosts.get_adapter", return_value=object()), \
                patch("otto.hosts.BindingStore", return_value=object()):
            with self.assertRaises(exits.InternalFailure):
                host_control.run(args, out=lambda *a, **k: None)

    def test_a_refused_host_input_is_a_refusal(self):
        from otto.bootstrap import host_control
        from types import SimpleNamespace
        args = SimpleNamespace(host_command="observe", state_dir=None, adapter="omp-relay",
                               base_url=None, json=True, binding_id="b")
        with self.assertRaises(Refused):
            host_control.run(args, out=lambda *a, **k: None)


if __name__ == "__main__":
    unittest.main()
