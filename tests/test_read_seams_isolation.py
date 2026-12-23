"""P1-5 — the config/record/view read seams are published and process-isolated.

Two properties, each the card's own focused proof:

1. **No cross-module private reach.** The four recorded private symbols —
   ``_capture_workspace_inputs``, ``_suspend_workspace_input_capture``,
   ``_block_regions``, ``_live_lines`` — no longer appear in any import of
   another module. Their homes are published under public names
   (``otto.core.inputs`` and ``otto.views`` / ``otto.records``).
2. **Single-process isolation.** ``config.py`` installs no process-global audit
   hook and no ``os.open`` rebind of its own; a capture restores ``os.open`` and
   leaves the one observer inert, so ``A → failing B → A`` in one process gives
   identical results.
"""
from __future__ import annotations

import ast
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest

from otto.core.inputs import (
    InputReadProvenanceError,
    capture_workspace_inputs,
    suspend_workspace_input_capture,
    workspace_input_digest,
)

REPO = Path(__file__).resolve().parents[1]
PACKAGE = REPO / "otto"

#: The four symbols the card retires.
RETIRED_PRIVATE_NAMES = {
    "_capture_workspace_inputs",
    "_suspend_workspace_input_capture",
    "_block_regions",
    "_live_lines",
}


def _python_files():
    return sorted(path for path in PACKAGE.rglob("*.py")
                  if "__pycache__" not in path.parts)


def _otto_workspace_modules():
    return {name for name in sys.modules if name.startswith("_otto_workspace_")}


class PublishedSeam(unittest.TestCase):
    def test_public_symbols_are_underscore_free(self):
        for name in ("capture_workspace_inputs", "suspend_workspace_input_capture",
                     "workspace_input_digest", "InputReadProvenanceError"):
            self.assertFalse(name.startswith("_"), name)

    def test_core_inputs_is_a_stdlib_leaf(self):
        tree = ast.parse((PACKAGE / "core" / "inputs.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, "core/inputs.py may only import stdlib")
                self.assertFalse((node.module or "").startswith("otto"),
                                 f"core/inputs.py imports {node.module!r}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("otto"),
                                     f"core/inputs.py imports {alias.name!r}")


class NoCrossModulePrivateReach(unittest.TestCase):
    def test_retired_private_names_are_not_imported_cross_module(self):
        offenders = []
        for path in _python_files():
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                for alias in node.names:
                    if alias.name in RETIRED_PRIVATE_NAMES:
                        offenders.append(
                            f"{path.relative_to(REPO)}:{node.lineno} {alias.name}")
        self.assertEqual(offenders, [],
                         "retired private names still imported:\n" + "\n".join(offenders))

    def test_config_installs_no_process_global_state(self):
        tree = ast.parse((PACKAGE / "config.py").read_text(encoding="utf-8"))
        offenders = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if (isinstance(target, ast.Attribute) and target.attr == "open"
                            and isinstance(target.value, ast.Name)
                            and target.value.id == "os"):
                        offenders.append(f"os.open rebind at line {node.lineno}")
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "addaudithook"):
                offenders.append(f"sys.addaudithook at line {node.lineno}")
        self.assertEqual(offenders, [],
                         "config.py installs process-global state: " + "; ".join(offenders))


class SingleProcessIsolation(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        (self.root / "observed.md").write_text("hello\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _capture(self):
        with capture_workspace_inputs(self.root) as reads:
            (self.root / "observed.md").read_bytes()
        return {path: set(versions) for path, versions in reads.items()}

    def test_capture_restores_os_open(self):
        saved = os.open
        self._capture()
        self.assertIs(os.open, saved)

    def test_failing_capture_leaves_no_residue_and_repeats_identically(self):
        saved_open = os.open
        before_modules = _otto_workspace_modules()
        first = self._capture()
        with self.assertRaises(RuntimeError):
            with capture_workspace_inputs(self.root):
                raise RuntimeError("workspace B failed")
        self.assertIs(os.open, saved_open)
        self.assertEqual(_otto_workspace_modules(), before_modules)
        self.assertEqual(self._capture(), first)

    def test_suspend_is_scoped_and_restores_captures(self):
        saved = os.open
        with capture_workspace_inputs(self.root) as reads:
            (self.root / "observed.md").read_bytes()
            with suspend_workspace_input_capture():
                (self.root / "observed.md").read_bytes()
            (self.root / "observed.md").read_bytes()
        self.assertIs(os.open, saved)
        self.assertEqual(list(reads), ["observed.md"])

    def test_failing_adapter_leaves_no_module_or_open_residue(self):
        from otto.config import _load_adapter

        class Source:
            @staticmethod
            def error(key, message):
                return ValueError(message)

        adapter = self.root / "bad_adapter.py"
        adapter.write_text("raise RuntimeError('boom')\n", encoding="utf-8")
        saved_open = os.open
        before_modules = _otto_workspace_modules()
        with self.assertRaises(ValueError):
            _load_adapter(self.root, adapter, "bad_adapter.py", Source(),
                          captured_inputs={})
        self.assertIs(os.open, saved_open)
        self.assertEqual(_otto_workspace_modules(), before_modules)

    def test_digest_matches_file_bytes(self):
        expected = hashlib.sha256(b"hello\n").hexdigest()
        self.assertEqual(workspace_input_digest(self.root / "observed.md"), expected)

    def test_provenance_refusal_is_a_value_error(self):
        self.assertTrue(issubclass(InputReadProvenanceError, ValueError))


if __name__ == "__main__":
    unittest.main()
