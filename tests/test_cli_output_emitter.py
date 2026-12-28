"""P3-2/P3-F4: the CLI's one output surface.

The card's clause is *"route every migrated CLI output through one emitter (no
bare ``print()``)"*. This module asserts that surface with ``ast`` over the
``otto/cli/`` package: every migrated write goes through ``otto.cli.emitter``,
and the package is a directory (``otto/cli/``) — never a module ``otto/cli.py``
shadowed by it.

P3-F4 closed the two gaps the finding names — "the package-only print guard
misses delegated commands (``plan_cli.py``, ``dated_cli.py``) and
``exits.refuse`` prints separately":

* the delegated command modules take the writer the CLI injects
  (``run(args, *, out=…)``) instead of printing themselves, so the guard covers
  them too;
* nothing writes to ``sys.stdout``/``sys.stderr`` beside the emitter, so a
  ``sys.stdout.write`` cannot slip past the print check;
* the process door ``otto/exits.py`` is ``core`` and may not import the CLI's
  emitter, so its one refusal write is pinned here rather than left unguarded.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI_PACKAGE = REPO_ROOT / "otto" / "cli"
EMITTER = CLI_PACKAGE / "emitter.py"
EXITS = REPO_ROOT / "otto" / "exits.py"

#: The command modules that left ``otto/cli/`` for the ``application`` stratum.
#: They render through the writer the CLI injects, never through ``print``.
DELEGATED = (REPO_ROOT / "otto" / "plan_cli.py", REPO_ROOT / "otto" / "dated_cli.py")


def _modules() -> list[Path]:
    return sorted(p for p in CLI_PACKAGE.rglob("*.py") if "__pycache__" not in p.parts)


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _bare_print_lines(path: Path) -> list[int]:
    return sorted(node.lineno for node in ast.walk(_tree(path))
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                  and node.func.id == "print")


def _stream_write_lines(path: Path) -> list[int]:
    """Lines that write ``sys.stdout``/``sys.stderr`` directly."""
    lines = []
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "write" \
                and isinstance(node.func.value, ast.Attribute) \
                and node.func.value.attr in ("stdout", "stderr") \
                and isinstance(node.func.value.value, ast.Name) \
                and node.func.value.value.id == "sys":
            lines.append(node.lineno)
    return sorted(lines)


def _keyword_only_parameters(path: Path, function: str) -> set[str]:
    node = next(n for n in _tree(path).body
                if isinstance(n, ast.FunctionDef) and n.name == function)
    return {arg.arg for arg in node.args.kwonlyargs}


def _function_span(path: Path, function: str) -> range:
    node = next(n for n in _tree(path).body
                if isinstance(n, ast.FunctionDef) and n.name == function)
    return range(node.lineno, (node.end_lineno or node.lineno) + 1)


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
        functions = {node.name for node in _tree(EMITTER).body
                     if isinstance(node, ast.FunctionDef)}
        self.assertEqual({"out", "err", "document"}, functions)

    def test_no_module_writes_a_stream_beside_the_emitter(self):
        # ``sys.stdout.write`` is a bare ``print`` the print guard cannot see.
        offenders = {path.name: lines for path in _modules() if path != EMITTER
                     for lines in [_stream_write_lines(path)] if lines}
        self.assertEqual({}, offenders,
                         "the emitter owns stdout/stderr; write through it")

    def test_delegated_command_modules_write_nothing_themselves(self):
        offenders = {}
        for path in DELEGATED:
            lines = _bare_print_lines(path) + _stream_write_lines(path)
            if lines:
                offenders[path.name] = lines
        self.assertEqual({}, offenders,
                         "plan_cli/dated_cli render through the injected writer")

    def test_delegated_command_modules_take_the_writer_the_cli_injects(self):
        for path in DELEGATED:
            with self.subTest(module=path.name):
                self.assertEqual({"out"}, _keyword_only_parameters(path, "run"),
                                 "``run(args, *, out)`` is the one writer seam")

    def test_the_cli_passes_the_one_emitter_to_every_delegated_command(self):
        calls = {}
        for node in ast.walk(_tree(CLI_PACKAGE / "__init__.py")):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in ("run_plan", "run_dated"):
                calls[node.func.id] = {kw.arg: ast.unparse(kw.value) for kw in node.keywords}
        self.assertEqual({"run_plan": {"out": "emitter.out"},
                          "run_dated": {"out": "emitter.out"}}, calls,
                         "the entry point injects otto.cli.emitter.out, so the "
                         "delegated modules never reach a second surface")

    def test_the_process_door_writes_only_its_own_refusal(self):
        # ``otto.exits`` is core: it may not import ``otto.cli.emitter``, so its
        # single refusal line is the one write outside the emitter — pinned
        # rather than unguarded.
        self.assertEqual([], [node.names[0].name for node in ast.walk(_tree(EXITS))
                              if isinstance(node, ast.ImportFrom)
                              and (node.level or (node.module or "").startswith("otto"))],
                         "otto.exits is core and must import no otto module")
        refusal = _function_span(EXITS, "refuse")
        self.assertEqual([line for line in _bare_print_lines(EXITS)
                          if line not in refusal], [],
                         "the process door's only write is its refusal line")


if __name__ == "__main__":
    unittest.main()
