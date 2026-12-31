"""P3-R1.1 — one composition root: ``otto.bootstrap`` wires the seams, ``otto`` does not.

Every case runs in a fresh interpreter, so a seam filled by an earlier test
cannot hide a missing one.  The bare ``otto`` package imports nothing; a library
entry point that does not go through ``otto.bootstrap`` gets a loud
``RuntimeError`` naming ``compose`` rather than a silent half-wired framework;
and one that does reaches every seam family.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

#: Every declared seam accessor, with the call that resolves it.
ACCESSORS = """
import otto.checks, otto.templates, otto.views
from otto.core import engine_seams
engine_seams.CheckPolicy, engine_seams.rule_factory, engine_seams.organisation_bundle
otto.templates._document_readers()
otto.views._guidance_readers()
otto.views.inbox_renderers()
otto.checks._skill_package_readers()
otto.checks._runtime_readers()
"""


def run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code)], cwd=REPO_ROOT,
                          capture_output=True, text=True, timeout=120)


class CompositionRootTests(unittest.TestCase):
    def test_bare_package_import_loads_nothing_else(self):
        result = run("""
            import sys, otto
            print(sorted(m for m in sys.modules if m.startswith("otto") and m != "otto"))
        """)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "[]"), result.stderr)

    def test_a_seam_reached_without_bootstrap_names_the_composition_root(self):
        for module, call in (("otto.config", "otto.core.engine_seams.CheckPolicy"),
                             ("otto.templates", "otto.templates._document_readers()"),
                             ("otto.views", "otto.views._guidance_readers()"),
                             ("otto.views", "otto.views.inbox_renderers()"),
                             ("otto.checks", "otto.checks._skill_package_readers()"),
                             ("otto.checks", "otto.checks._runtime_readers()")):
            with self.subTest(call=call):
                result = run(f"""
                    import otto.core.engine_seams, {module}
                    {call}
                """)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("RuntimeError", result.stderr)
                self.assertIn("compose", result.stderr)

    def test_importing_the_composition_root_fills_every_seam(self):
        result = run("import otto.bootstrap\n" + ACCESSORS + "print('ok')")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "ok"), result.stderr)

    def test_compose_fills_every_seam_and_is_idempotent(self):
        result = run("from otto.bootstrap.composition import compose\ncompose(); compose()\n"
                     + ACCESSORS + "print('ok')")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "ok"), result.stderr)

    def test_isolated_library_entry_creates_loads_and_checks_a_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "ws"
            result = run(f"""
                from pathlib import Path
                from otto.bootstrap.workspace_setup import create_workspace
                create_workspace(Path({str(target)!r}), "ws", vision=False)
                from otto.config import load_workspace
                workspace = load_workspace(Path({str(target)!r}))
                from otto.bootstrap.workspace_registry import workspace_registry
                print(type(workspace).__name__, bool(workspace_registry(workspace)))
            """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Workspace", result.stdout)


if __name__ == "__main__":
    unittest.main()
