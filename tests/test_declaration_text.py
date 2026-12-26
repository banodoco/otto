"""Contract for the workspace-independent TOML text reader."""
from pathlib import Path
import subprocess
import sys
import unittest

from otto import config
from otto.core import declaration_text
from otto.ids import LocatedError, SourceLocation


class DeclarationTextTests(unittest.TestCase):
    def test_import_and_parse_without_workspace_or_cli(self):
        # A fresh interpreter avoids imports cached by test discovery.
        loaded = subprocess.check_output(
            [sys.executable, "-B", "-c", """
import sys
from otto.core.declaration_text import parse_declaration
parse_declaration('[[item]]\\nid="test"\\n')
print(*sorted(set(sys.modules) & {'otto.config', 'otto.application', 'otto.cli'}))
"""], cwd=Path(__file__).resolve().parents[1], text=True)
        self.assertEqual(loaded.strip(), "")

    def test_legacy_imports_keep_identity_and_diagnostics(self):
        for name in ("DeclarationSourceMap", "KeyPath", "parse_declaration"):
            self.assertIs(getattr(config, name), getattr(declaration_text, name))
        text = '[[item]]\nid="first"\n[[item]]\n"key.with.dots" = { leaf = "x" }\n'
        _, source = config.parse_declaration(text, "commitments.toml")
        key = ("item", 1, "key.with.dots", "leaf")
        self.assertEqual(source.location(key), SourceLocation("commitments.toml", 4))
        self.assertEqual(source.line(("item", 1, "missing")), 3)
        with self.assertRaises(LocatedError) as error:
            declaration_text.parse_declaration(text + "id = ]", "commitments.toml")
        self.assertEqual(error.exception.source, SourceLocation("commitments.toml", 5))
