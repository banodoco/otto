"""P3-R1.5: the CLI's remaining decisions and effects are library use cases.

Three claims, each proved against the real code:

1. the modules the card extracted — ``board_post`` (the message-post effect),
   ``permissions_mutation`` (the permission write and its file), ``schedules_export``
   (the relay projection) and ``failure`` (the escape classifier) — import without
   ``otto.cli`` entering ``sys.modules`` (a fresh interpreter per module, so another
   test's import cannot mask a dependency), so a library caller reproduces the
   decision without the parser;
2. for each moved noun the library call and the CLI invocation reach the same
   target, decision, effects and reason: the same bytes on disk, the same post
   (the fake transport sees the same envelope), the same refusal reason — and a
   refusal leaves no effect;
3. an internal failure (a bare ``RuntimeError``) is kept apart from a typed
   ``Refused`` refusal: it is reported under the internal-failure diagnostic and
   keeps its traceback rather than being shown as bad input.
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
from otto.bootstrap import board_post, failure, permissions_mutation, schedules_export
from otto.cli import emitter
from otto.config import load_workspace
from otto.outcomes import Refused
from otto.packs.boards.boards import BoardMessage, format_message, parse_message

REPO_ROOT = Path(__file__).resolve().parents[1]

LIBRARY_MODULES = (
    "otto.bootstrap.board_post",
    "otto.bootstrap.failure",
    "otto.bootstrap.permissions_mutation",
    "otto.bootstrap.schedules_export",
)

REPO = "owner/repo"


def _main(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = cli.main(list(argv))
    return status, out.getvalue(), err.getvalue()


def _run(call) -> tuple[int, str, str]:
    """Run a library call through the real emitter and capture its streams."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = call()
    return status, out.getvalue(), err.getvalue()


def _args(*argv: str):
    """The parsed arguments a library caller passes — the CLI's own tree, no parser import."""
    return cli._parser().parse_args(list(argv))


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


def _workspace(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "otto.toml").write_text(
        'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n',
        encoding="utf-8")
    return root


class LibraryImportsNoCliTests(unittest.TestCase):
    def test_importing_a_use_case_never_imports_otto_cli(self):
        for module in LIBRARY_MODULES:
            with self.subTest(module=module):
                probe = ("import importlib, sys\n"
                         f"importlib.import_module({module!r})\n"
                         "sys.exit(1 if 'otto.cli' in sys.modules else 0)\n")
                result = subprocess.run([sys.executable, "-B", "-c", probe], cwd=REPO_ROOT,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0,
                                 f"importing {module} pulled in otto.cli\n{result.stderr}")


class PermissionsMutationParityTests(unittest.TestCase):
    """``otto permissions grant`` writes through ``permissions_mutation.apply_mutation``."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def _grant(self, root: Path, *extra: str) -> list[str]:
        return ["--root", str(root), "permissions", "grant", "--rule", "r1",
                "--actor", "worker", "--action", "board.read", "--decision", "go",
                "--notify", "silent", "--by", "orchestrator", *extra]

    def _library(self, argv):
        args = _args(*argv)
        workspace = load_workspace(Path(argv[1]), validate_registrations=False)
        return _run(lambda: permissions_mutation.apply_mutation(
            workspace, args, out=emitter.out, err=emitter.err))

    def test_a_write_lands_the_same_bytes_and_reports_the_same_decision(self):
        library_root = _workspace(self.root / "library")
        cli_root = _workspace(self.root / "cli")

        library = self._library(self._grant(library_root, "--write", "--json"))
        cli_run = _main(*self._grant(cli_root, "--write", "--json"))

        self.assertEqual(library[0], exits.OK)
        self.assertEqual(cli_run, library, "the CLI and the library disagree on status/streams")
        self.assertTrue(json.loads(library[1])["written"])
        written = Path(".otto/permissions.toml")
        self.assertEqual((cli_root / written).read_bytes(),
                         (library_root / written).read_bytes())
        # target: the same ledger path, the same one file, and nothing else.
        self.assertEqual(sorted(_tree(cli_root)), sorted(_tree(library_root)))

    def test_a_dry_run_is_the_same_decision_and_writes_nothing(self):
        root = _workspace(self.root / "ws")
        before = _tree(root)
        argv = self._grant(root, "--json")

        self.assertEqual(self._library(argv)[0], exits.OK)
        self.assertEqual(_main(*argv), self._library(argv))
        self.assertEqual(_tree(root), before)

    def test_a_refused_mutation_is_the_same_reason_and_writes_nothing(self):
        root = _workspace(self.root / "ws")
        before = _tree(root)
        argv = self._grant(root, "--expires", "bogus", "--write", "--json")

        library = self._library(argv)
        self.assertEqual(library[0], exits.USAGE)
        self.assertEqual(library[2], "expires must be an ISO-8601 UTC instant: 'bogus'\n")
        self.assertEqual(_main(*argv), library)
        self.assertEqual(_tree(root), before, "a refusal wrote something")


class SchedulesExportParityTests(unittest.TestCase):
    """``otto schedules export`` writes through ``schedules_export.run``."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def _library(self, argv):
        args = _args(*argv)
        return _run(lambda: schedules_export.run(args, out=emitter.out, err=emitter.err))

    def test_the_projection_written_is_the_same_bytes_as_the_library_produces(self):
        _workspace(self.root)
        library_out = self.root / "library.json"
        cli_out = self.root / "cli.json"

        library = self._library(["--root", str(self.root), "schedules", "export",
                                 "--format", "relay", "--out", str(library_out)])
        cli_run = _main("--root", str(self.root), "schedules", "export",
                        "--format", "relay", "--out", str(cli_out))

        self.assertEqual(library[0], exits.OK)
        self.assertEqual(cli_run[0], exits.OK)
        self.assertEqual(cli_out.read_bytes(), library_out.read_bytes())
        self.assertEqual(cli_run[2], library[2])
        self.assertEqual(cli_run[1].replace(str(cli_out), "<out>"),
                         library[1].replace(str(library_out), "<out>"))
        self.assertEqual(json.loads(cli_out.read_text())["version"], 1)

    def test_a_broken_declaration_is_the_same_pending_refusal_and_writes_nothing(self):
        _workspace(self.root)
        (self.root / "otto.toml").write_text("version = [\n", encoding="utf-8")
        before = _tree(self.root)
        argv = ["--root", str(self.root), "schedules", "export", "--format", "relay"]

        library = self._library(argv)
        self.assertEqual(library[0], exits.PENDING)
        self.assertIn("the workspace declaration is invalid", library[2])
        self.assertEqual(_main(*argv), library)
        self.assertEqual(_tree(self.root), before, "a pending refusal wrote something")


class _RecordingTransport:
    """A stand-in for ``otto.packs.boards.boards.post_message``.

    Records every call and answers with ``result`` (``None`` means the provider
    never confirmed): the one seam both the library use case and the CLI reach.
    """

    def __init__(self, result=None):
        self.result = result
        self.calls = []

    def __call__(self, repository, issue, message, **kwargs):
        self.calls.append((repository, issue, message, kwargs))
        result = self.result

        class _Effect:
            def needed(self):
                return True

            def apply(self):
                return None if result is None else {"url": result["url"]}

            def confirmed_result(self):
                return result

        return _Effect()


class BoardPostParityTests(unittest.TestCase):
    """``otto board post`` sends through ``board_post.post`` — one target, one decision."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.message = BoardMessage(
            run="run-1", message_id="wf2-example", from_role="worker",
            from_session="worker-session", to_role="manager", to_session="manager-session",
            message_type="STATUS", reply_to=None, body="checked message")
        self.source = self.root / "message.txt"
        self.source.write_text(format_message(self.message), encoding="utf-8")

    def _library(self, transport):
        message = parse_message(self.source.read_text(encoding="utf-8"), extra_types={})
        with patch("otto.packs.boards.boards.post_message", transport):
            return board_post.post(message, repository=REPO, issue=7, run="run-1",
                                   actor="worker", actor_session="worker-session")

    def _cli(self, transport):
        with patch("otto.packs.boards.boards.post_message", transport):
            return _main("--root", str(self.root), "board", "post", "--repo", REPO,
                         "--issue", "7", "--run", "run-1", "--actor", "worker",
                         "--actor-session", "worker-session",
                         "--message-file", str(self.source), "--json")

    def test_the_post_effect_and_the_cli_post_reach_the_same_envelope(self):
        result = {"url": "https://api.github.com/repos/owner/repo/issues/comments/1",
                  "provider_id": 1}
        library_transport = _RecordingTransport(result)
        created, returned = self._library(library_transport)
        cli_transport = _RecordingTransport(result)
        cli_run = self._cli(cli_transport)

        self.assertEqual(returned, result)
        self.assertEqual(created, {"url": result["url"]})
        self.assertEqual(cli_run[0], exits.OK)
        (l_repo, l_issue, l_message, l_kwargs), = library_transport.calls
        (c_repo, c_issue, c_message, c_kwargs), = cli_transport.calls
        # target + decision: the same repository/issue/envelope and the same binding.
        self.assertEqual((l_repo, l_issue), (c_repo, c_issue))
        self.assertEqual(l_message, c_message)
        for key in ("run", "actor", "actor_session", "reconcile"):
            self.assertEqual(l_kwargs[key], c_kwargs[key], key)
        # effects/bytes: the CLI rendered exactly the returned provider result.
        self.assertEqual(json.loads(cli_run[1]),
                         {"url": result["url"], "provider_id": result["provider_id"],
                          "created": True})

    def test_an_unconfirmed_post_is_the_same_typed_refusal_and_writes_nothing(self):
        before = _tree(self.root)
        transport = _RecordingTransport(result=None)
        with patch("otto.packs.boards.boards.post_message", transport):
            message = parse_message(self.source.read_text(encoding="utf-8"), extra_types={})
            with self.assertRaises(Refused) as refused:
                board_post.post(message, repository=REPO, issue=7, run="run-1",
                                actor="worker", actor_session="worker-session")
        self.assertEqual(refused.exception.code, "board-unconfirmed")
        self.assertEqual(str(refused.exception),
                         "board operation has no verified provider result; "
                         "reconcile before retry")

        status, stdout, stderr = self._cli(_RecordingTransport(result=None))
        self.assertEqual(status, exits.FAILURE)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, f"{refused.exception}\n")
        self.assertEqual(_tree(self.root), before, "a refused post wrote something")


class InternalFailureIsNotATypedRefusalTests(unittest.TestCase):
    """The classifier keeps a typed refusal, a builtin refusal and a defect apart."""

    def test_the_three_kinds_are_classified_distinctly(self):
        self.assertEqual(failure.classify(Refused("setup-refused", "d")),
                         failure.TYPED_REFUSAL)
        self.assertEqual(failure.classify(ValueError("d")), failure.INPUT_REFUSAL)
        self.assertEqual(failure.classify(OSError("d")), failure.INPUT_REFUSAL)
        self.assertEqual(failure.classify(RuntimeError("d")), failure.INTERNAL)
        self.assertEqual(failure.classify(exits.InternalFailure("d")), failure.INTERNAL)

    def test_a_typed_refusal_renders_its_located_reason_alone(self):
        from types import SimpleNamespace
        where = SimpleNamespace(path="ledger.toml", line=7)
        err = io.StringIO()
        status = failure.report(Refused("perm-refused", "unknown role", where=where),
                                err=lambda text: print(text, file=err))
        self.assertEqual(status, exits.FAILURE)
        self.assertEqual(err.getvalue(), "ledger.toml:7: unknown role\n")

    def test_an_unexpected_runtime_error_keeps_its_traceback_through_main(self):
        with patch.object(cli, "_setup_command", side_effect=RuntimeError("boom")):
            status, stdout, stderr = _main("setup", "--repo-root", ".", "--owner", "o.md",
                                           "--intake", "i.md")
        self.assertEqual(status, exits.FAILURE)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr.splitlines()[0], "otto: internal failure (RuntimeError): boom")
        self.assertIn("Traceback (most recent call last)", stderr)


if __name__ == "__main__":
    unittest.main()
