"""C11 focused proof: the worker image's tool-version preflight (chunk C11).

Every tool the worker image installs is invoked as ``<tool> --version`` and must
exit 0 with non-empty, tool-identifying output, so a zero-byte shim is refused
instead of trusted. The runner is injected, so the image module stays offline
(``deploy/aws/image/image.py`` imports no ``subprocess``); this proof supplies
both a real ``subprocess`` runner and a fake one.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("aws_image_preflight", ROOT / "deploy/aws/image/image.py")
image = module_from_spec(SPEC)
# Register before execution so the dataclass machinery can resolve the module
# by name (it looks the class's module up in sys.modules).
sys.modules[SPEC.name] = image
SPEC.loader.exec_module(image)


def real_runner(argv):
    """A real process runner: a missing or non-executable file is returncode 127."""

    try:
        done = subprocess.run(list(argv), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return done.returncode, done.stdout + done.stderr


def make_shim(directory: Path, name: str, body: str = "") -> Path:
    """Write an executable file for ``name``; an empty body is a zero-byte shim."""

    path = directory / name
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def codes(findings) -> set[str]:
    return {finding.code for finding in findings}


class FakeRunner(unittest.TestCase):
    """The preflight asks each tool for its version and reads the answer."""

    def test_a_tool_that_names_itself_passes(self):
        def run(argv):
            self.assertEqual(list(argv), ["uv", "--version"])
            return 0, "uv 0.5.1\n"

        self.assertEqual(image.preflight_tools(["uv"], run=run), [])

    def test_every_tool_is_checked_once_in_order(self):
        seen = []

        def run(argv):
            seen.append(argv[0])
            return 0, f"{argv[0]} 1.2.3"

        findings = image.preflight_tools(["omp", "uv"], run=run)
        self.assertEqual(seen, ["omp", "uv"])
        self.assertEqual(findings, [])

    def test_a_nonzero_exit_is_refused(self):
        findings = image.preflight_tools(["omp"], run=lambda argv: (3, "omp 1.0"))
        self.assertEqual(codes(findings), {"tool.version_failed"})

    def test_empty_output_is_refused(self):
        findings = image.preflight_tools(["omp"], run=lambda argv: (0, "   \n"))
        self.assertEqual(codes(findings), {"tool.version_empty"})

    def test_unidentified_output_is_refused(self):
        findings = image.preflight_tools(["omp"], run=lambda argv: (0, "17.4.0"))
        self.assertEqual(codes(findings), {"tool.version_unidentified"})

    def test_a_runner_that_cannot_run_the_tool_is_refused(self):
        def run(argv):
            raise FileNotFoundError(argv[0])

        findings = image.preflight_tools(["uv"], run=run)
        self.assertEqual(codes(findings), {"tool.version_failed"})

    def test_an_unnamed_tool_is_refused(self):
        findings = image.preflight_tool("   ", run=lambda argv: (0, "x"))
        self.assertEqual(codes(findings), {"tool.unnamed"})

    def test_default_tools_are_named(self):
        self.assertTrue(image.DEFAULT_TOOLS)
        self.assertIn("uv", image.DEFAULT_TOOLS)


class RealRunner(unittest.TestCase):
    """A real zero-byte shim fails the preflight; a real tool passes it."""

    def test_zero_byte_shim_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            make_shim(directory, "uv", "")
            with mock.patch.dict(os.environ, {"PATH": str(directory)}):
                findings = image.preflight_tools(["uv"], run=real_runner)
        self.assertEqual(codes(findings), {"tool.version_failed"})

    def test_a_real_tool_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            make_shim(directory, "uv", "#!/bin/sh\necho 'uv 0.5.1'\n")
            with mock.patch.dict(os.environ, {"PATH": str(directory)}):
                findings = image.preflight_tools(["uv"], run=real_runner)
        self.assertEqual(findings, [])

    def test_a_silent_executable_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            make_shim(directory, "uv", "#!/bin/sh\nexit 0\n")
            with mock.patch.dict(os.environ, {"PATH": str(directory)}):
                findings = image.preflight_tools(["uv"], run=real_runner)
        self.assertEqual(codes(findings), {"tool.version_empty"})


class OfflineGuarantee(unittest.TestCase):
    """The preflight keeps the image module offline and subprocess-free."""

    def test_the_image_module_imports_no_subprocess(self):
        source = (ROOT / "deploy/aws/image/image.py").read_text(encoding="utf-8")
        self.assertNotIn("import subprocess", source)
        self.assertNotIn("boto3", source)
        self.assertNotIn("botocore", source)
        self.assertEqual(image.MODE, "offline")


if __name__ == "__main__":
    unittest.main()
