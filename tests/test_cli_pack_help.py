"""P3-F3: render the *selected* help at the ``--root`` the caller typed.

The card reads *"render actual selected help at the requested root"*. This
proves the root parser's ``--help`` reflects the command set the workspace at
the parsed ``--root`` selects through PK-S's one inventory
(``otto.pack_cli.compose_workspace``) — never the parser default and never a
static epilog appended to the whole parser. A marketing selection shows no
runtime or board verb; a boards selection shows its verbs; a refused selection
fails closed rather than naming the raw ``[[packs]]`` declarations; and a caller
outside a workspace still gets a working ``--help`` with no pack section — all
with no host and no network.
"""
from __future__ import annotations

import contextlib
import io
import re
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otto.cli import main

WORKSPACE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
MARKETING = '[[packs]]\nid = "marketing"\norigin = "wheel"\n'
BOARDS = '[[packs]]\nid = "boards"\norigin = "wheel"\n'
REFUSED = ('[[packs]]\nid = "boards"\norigin = "wheel"\n'
           'select = ["no-such-item"]\n')

#: The runtime/host verbs the ``delivery`` pack brings, and the board verbs the
#: ``boards`` pack brings — the two groups a marketing workspace must not list.
RUNTIME_VERBS = ("run", "host", "schedule", "wake-role", "lanes", "schedules",
                 "adherence", "host-profile", "launch", "claim", "routing",
                 "session", "chat", "transition", "transitions", "pulse", "task",
                 "task-events", "accounting", "usage")
BOARD_VERBS = ("board", "comms")


def _help(root: Path | None) -> tuple[int, str, str]:
    """Run the real ``main`` with ``--help``, at ``root`` when one is given."""
    argv = ["--help"] if root is None else ["--root", str(root), "--help"]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = main(argv)
        except SystemExit as exc:
            status = exc.code
    return status, out.getvalue(), err.getvalue()


def _choices(text: str) -> set[str]:
    """The top-level command choices argparse renders in its usage metavar."""
    block = re.search(r"\{(.*?)\}", text, re.S).group(1)
    return {name.strip() for name in block.split(",") if name.strip()}


def _body_verbs(text: str) -> set[str]:
    """The verbs argparse lists one-per-line under ``positional arguments``."""
    return {line.strip().split()[0] for line in text.splitlines()
            if line.startswith("    ") and line.strip() and not line.lstrip().startswith("-")}


def _epilog_verbs(text: str) -> list[str]:
    """The verbs the ``Commands:`` epilog names, in order."""
    match = re.search(r"Commands: (.*?)\.\s*(?:selected packs|\Z)", text, re.S)
    return [entry.strip() for entry in match.group(1).split(",")] if match else []


class PackScopedHelpTests(unittest.TestCase):
    def workspace(self, selection: str = "") -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "otto.toml").write_text(WORKSPACE + selection, encoding="utf-8")
        return root

    def test_marketing_selection_lists_no_runtime_or_board_verbs(self):
        status, out, err = _help(self.workspace(MARKETING))
        self.assertEqual(status, 0)
        self.assertEqual(err, "")
        self.assertIn("check", _choices(out))
        for verb in (*RUNTIME_VERBS, *BOARD_VERBS):
            with self.subTest(verb=verb):
                self.assertNotIn(verb, _choices(out))
                self.assertNotIn(verb, _body_verbs(out))
                self.assertNotIn(verb, _epilog_verbs(out))
        self.assertNotIn("wake-role", out)
        self.assertIn("selected packs", out)
        self.assertIn("marketing", out)

    def test_boards_selection_shows_its_verbs_and_hides_the_runtime_ones(self):
        status, out, err = _help(self.workspace(BOARDS))
        self.assertEqual(status, 0)
        self.assertEqual(err, "")
        self.assertTrue(set(BOARD_VERBS) <= _choices(out))
        self.assertTrue(set(BOARD_VERBS) <= _body_verbs(out))
        for verb in RUNTIME_VERBS:
            with self.subTest(verb=verb):
                self.assertNotIn(verb, _choices(out))
        self.assertIn("selected packs", out)
        self.assertIn("boards", out)

    def test_a_refused_selection_is_not_fatal_and_shows_no_raw_declaration(self):
        status, out, err = _help(self.workspace(REFUSED))
        self.assertEqual(status, 0)
        self.assertEqual(err, "")
        self.assertNotIn("selected packs", out)
        self.assertNotIn("no-such-item", out)
        for verb in (*RUNTIME_VERBS, *BOARD_VERBS):
            self.assertNotIn(verb, _choices(out))
        self.assertIn("check", _choices(out))

    def test_help_outside_a_workspace_is_not_fatal_and_shows_no_pack_section(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        status, out, err = _help(Path(temporary.name).resolve())
        self.assertEqual(status, 0)
        self.assertEqual(err, "")
        self.assertNotIn("selected packs", out)
        self.assertIn("board", _choices(out))

    def test_help_reads_the_parsed_root_not_the_parser_default(self):
        # The checkout the tests run in has no ``otto.toml``, so the parser
        # default selects no pack; only honouring the *typed* ``--root`` hides
        # the runtime verbs and shows the section.
        status, out, err = _help(self.workspace(MARKETING))
        self.assertEqual(status, 0)
        self.assertEqual(err, "")
        self.assertNotIn("wake-role", _choices(out))
        self.assertIn("selected packs", out)

    def test_help_opens_no_host_and_no_network(self):
        root = self.workspace(MARKETING)
        with mock.patch("socket.socket", side_effect=AssertionError("network")), \
                mock.patch.object(socket, "create_connection",
                                  side_effect=AssertionError("network")), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError("spawn")):
            status, out, err = _help(root)
        self.assertEqual(status, 0)
        self.assertEqual(err, "")
        self.assertNotIn("board", _choices(out))


if __name__ == "__main__":
    unittest.main()
