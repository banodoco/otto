"""P3-2: pack-scoped ``otto --help`` read through PK-S's one inventory.

The card reads *"its effective selection inventory for pack-scoped ``--help``
rather than inventing a temporary selector"*. This proves the help section names
the workspace's selected packs (composed by ``otto.pack_cli.compose_workspace``,
PK-S's loader) and is omitted — never fatal — outside a workspace, so ``--help``
keeps working with no host and no network.
"""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from otto.cli import _parser, main

WORKSPACE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
SELECTION = ('[[packs]]\nid = "cost-accounting"\norigin = "local"\n'
             'path = ".otto/packs/cost-accounting"\n')
PACK = 'version = 1\nid = "cost-accounting"\nname = "Cost accounting"\napplies_to = "*"\n'


def _help_text(root: Path) -> str:
    parser = _parser()
    parser.set_defaults(root=root)
    return parser.format_help()


class PackScopedHelpTests(unittest.TestCase):
    def _root(self) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name).resolve()

    def test_help_outside_a_workspace_is_not_fatal_and_shows_no_packs(self):
        root = self._root()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                main(["--root", str(root), "--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertEqual(err.getvalue(), "")
        self.assertNotIn("selected packs", _help_text(root))

    def test_help_names_the_selected_packs_only(self):
        root = self._root()
        (root / "otto.toml").write_text(WORKSPACE + SELECTION, encoding="utf-8")
        pack = root / ".otto" / "packs" / "cost-accounting"
        pack.mkdir(parents=True)
        (pack / "pack.toml").write_text(PACK, encoding="utf-8")
        text = _help_text(root)
        self.assertIn("selected packs", text)
        self.assertIn("cost-accounting", text)
        self.assertIn("local", text)


if __name__ == "__main__":
    unittest.main()
