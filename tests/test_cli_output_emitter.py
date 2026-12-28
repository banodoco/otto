"""P3-2: the CLI's one output surface.

The card's clause is *"route every migrated CLI output through one emitter (no
bare ``print()``)"*. This module asserts that surface with ``ast`` over the
``otto/cli/`` package: every migrated write goes through ``otto.cli.emitter``,
and the package is a directory (``otto/cli/``) — never a module ``otto/cli.py``
shadowed by it.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI_PACKAGE = REPO_ROOT / "otto" / "cli"
EMITTER = CLI_PACKAGE / "emitter.py"


def _modules() -> list[Path]:
    return sorted(p for p in CLI_PACKAGE.rglob("*.py") if "__pycache__" not in p.parts)


def _bare_print_lines(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return sorted(node.lineno for node in ast.walk(tree)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                  and node.func.id == "print")


class OutputEmitterTests(unittest.TestCase):
    def test_the_cli_is_a_package_not_a_shadowed_module(self):
        # A module and a package cannot share a name without the package
        # silently winning; the conversion deleted the module.
        self.assertFalse((REPO_ROOT / "otto" / "cli.py").exists(),
                         "otto/cli.py must not shadow the otto/cli/ package")
        self.assertTrue(EMITTER.exists())

    def test_only_the_emitter_writes_with_a_bare_print(self):
        offenders = {path.name: lines for path in _modules() if path != EMITTER
                     for lines in [_bare_print_lines(path)] if lines}
        self.assertEqual({}, offenders,
                         "route every CLI write through otto.cli.emitter")

    def test_the_emitter_is_the_one_surface(self):
        tree = ast.parse(EMITTER.read_text(encoding="utf-8"), filename=str(EMITTER))
        functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        self.assertEqual({"out", "err", "document"}, functions)


if __name__ == "__main__":
    unittest.main()
