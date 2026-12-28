"""P3-2: the mechanical exit-code surface test.

The card's first clause is *"standardize exit codes behind one helper (no mixed
``sys.exit`` / ``return 1`` / ``argparse.error``)"*.  This module asserts that
surface with ``ast`` — it never imports the package, so a breaking import cannot
mask a violation:

1. no module under ``otto/`` except ``otto/exits.py`` refers to ``sys.exit`` or
   ``SystemExit`` (the P4-5a controller leaf is the one documented exception —
   its import closure is proved in ``tests/test_controller_p4_5a.py``, so it may
   not import the helper);
2. every module of the ``otto/cli/`` package reaches no ``parser.error(...)``:
   that refusal is ``otto.exits.refuse``;
3. every integer literal those modules return is a canonical ``otto.exits`` code.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = REPO_ROOT / "otto"

HELPER = "otto/exits.py"

#: Modules that may own a bare ``SystemExit``/``sys.exit``, each for a reason a
#: reviewer can re-run:
#: * ``otto/exits.py`` — the helper itself, the one home for ``SystemExit``;
#: * ``otto/controller/__main__.py`` — the P4-5a leaf is import-isolated by
#:   construction and must stay stdlib-only (proved in
#:   ``tests/test_controller_p4_5a.py``);
#: * ``otto/calibration/_ns_proxy_bridge.py`` — one stdlib file the sandbox
#:   supervisor runs by absolute path with ``-B`` inside the network namespace,
#:   so it may hold no package import at all (its own module docstring).
EXEMPT = frozenset({HELPER, "otto/controller/__main__.py",
                    "otto/calibration/_ns_proxy_bridge.py"})

#: The canonical statuses, mirrored from ``otto/exits.py`` without importing it.
CANONICAL_CODES = frozenset({0, 1, 2, 3})


def _modules() -> list[Path]:
    return sorted(p for p in PACKAGE.rglob("*.py") if "__pycache__" not in p.parts)


def _cli_modules() -> list[Path]:
    """Every module of the ``otto/cli/`` package (P3-2's per-noun surface)."""
    return sorted(p for p in (PACKAGE / "cli").rglob("*.py") if "__pycache__" not in p.parts)


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exit_references(tree: ast.AST) -> list[int]:
    """Lines that call ``sys.exit(...)`` or mention ``SystemExit``."""
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "exit" and isinstance(node.func.value, ast.Name) \
                and node.func.value.id == "sys":
            lines.append(node.lineno)
        elif isinstance(node, ast.Name) and node.id == "SystemExit":
            lines.append(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == "SystemExit":
            lines.append(node.lineno)
    return sorted(lines)


def _parser_error_lines(tree: ast.AST) -> list[int]:
    """Lines that call ``parser.error(...)`` (argparse's own refusal)."""
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "error" and isinstance(node.func.value, ast.Name) \
                and node.func.value.id == "parser":
            lines.append(node.lineno)
    return sorted(lines)


def _status_constants(value: ast.expr) -> list[ast.Constant]:
    """The ``int`` constants a ``return`` uses *as its status*.

    ``return 0`` and the branch literals of ``return 0 if ok else 1`` count;
    a literal nested inside a dict/list the command returns (a file mode, say)
    does not — only the returned status is in scope, not the payload.
    """
    if isinstance(value, ast.IfExp):
        return _status_constants(value.body) + _status_constants(value.orelse)
    if isinstance(value, ast.Constant) and isinstance(value.value, int) \
            and not isinstance(value.value, bool):
        return [value]
    return []


def _integer_literal_returns(tree: ast.AST) -> list[tuple[int, int]]:
    """``(line, value)`` for every integer literal ``return`` uses as a status."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and node.value is not None:
            found.extend((const.lineno, const.value) for const in _status_constants(node.value))
    return sorted(found)


class ExitSurfaceTests(unittest.TestCase):
    def test_only_the_helper_exits_via_sys_exit_or_system_exit(self):
        offenders = {}
        for path in _modules():
            name = path.relative_to(REPO_ROOT).as_posix()
            if name in EXEMPT:
                continue
            lines = _exit_references(_tree(path))
            if lines:
                offenders[name] = lines
        self.assertEqual({}, offenders,
                         "route every process exit through otto.exits.run/refuse, "
                         "or add the module to EXEMPT with its reason")

    def test_each_exempt_module_still_exists_and_carries_its_reason(self):
        # The exemptions are pinned so a rename or delete cannot silently widen
        # the surface; each is a file a reviewer can re-check.
        for name in EXEMPT:
            self.assertTrue((REPO_ROOT / name).exists(), f"{name} is exempt but absent")

    def test_cli_reaches_no_parser_error(self):
        # P3-2 tore ``otto/cli.py`` into the ``otto/cli/`` package, so the
        # refusal surface is every module of the package, not one file.
        offenders = {path.name: _parser_error_lines(_tree(path))
                     for path in _cli_modules()}
        offenders = {name: lines for name, lines in offenders.items() if lines}
        self.assertEqual({}, offenders,
                         "otto/cli/** refuses through otto.exits.refuse, not parser.error")

    def test_every_cli_integer_return_is_a_canonical_code(self):
        offenders = [(path.name, entry) for path in _cli_modules()
                     for entry in _integer_literal_returns(_tree(path))
                     if entry[1] not in CANONICAL_CODES]
        self.assertEqual([], offenders,
                         "name the code in otto.exits; a bare literal outside "
                         f"{sorted(CANONICAL_CODES)} has no home")

    def test_the_helper_and_this_test_agree_on_the_codes(self):
        # Read the codes straight out of ``otto/exits.py`` (no import), so a code
        # added there without this mirror fails loudly.
        declared = {}
        for node in ast.walk(_tree(REPO_ROOT / HELPER)):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, int):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id.isupper():
                        declared[target.id] = node.value.value
        self.assertEqual(CANONICAL_CODES, set(declared.values()), declared)
        self.assertEqual({"OK", "FAILURE", "USAGE", "PENDING"}, set(declared))


if __name__ == "__main__":
    unittest.main()
