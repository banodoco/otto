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


class LeadFindings(unittest.TestCase):
    """The P1 defects the Lead reproduced on the C11-2 preflight."""

    def test_an_error_message_is_not_a_version(self):
        run = lambda argv: (0, "uv: command not found")
        findings = image.preflight_tools(["uv"], run=run)
        self.assertEqual(codes(findings), {"tool.version_unidentified"})

    def test_an_error_naming_the_tool_without_a_version_is_refused(self):
        run = lambda argv: (0, "Error: uv is not installed")
        findings = image.preflight_tools(["uv"], run=run)
        self.assertEqual(codes(findings), {"tool.version_unidentified"})

    def test_a_longer_word_containing_the_name_is_refused(self):
        cases = (("uv", "luv 1.0.0"), ("omp", "chomp 1.0.0"), ("omp", "computer 1.0.0"))
        for tool, output in cases:
            with self.subTest(tool=tool, output=output):
                run = lambda argv, out=output: (0, out)
                findings = image.preflight_tools([tool], run=run)
                self.assertEqual(codes(findings), {"tool.version_unidentified"})

    def test_a_boolean_returncode_is_refused(self):
        run = lambda argv: (False, "uv 0.5.1")
        findings = image.preflight_tools(["uv"], run=run)
        self.assertEqual(codes(findings), {"tool.version_failed"})

    def test_a_float_returncode_is_refused(self):
        run = lambda argv: (0.0, "uv 0.5.1")
        findings = image.preflight_tools(["uv"], run=run)
        self.assertEqual(codes(findings), {"tool.version_failed"})

    def test_bytes_output_is_refused_without_crashing(self):
        run = lambda argv: (0, b"uv 0.5.1")
        findings = image.preflight_tools(["uv"], run=run)
        self.assertEqual(codes(findings), {"tool.version_failed"})

    def test_non_text_output_is_refused_without_crashing(self):
        run = lambda argv: (0, 123)
        findings = image.preflight_tools(["uv"], run=run)
        self.assertEqual(codes(findings), {"tool.version_failed"})

    def test_a_timeout_is_refused_rather_than_escaping(self):
        def run(argv):
            raise subprocess.TimeoutExpired(list(argv), 1)

        findings = image.preflight_tools(["uv"], run=run)
        self.assertEqual(codes(findings), {"tool.version_failed"})

    def test_a_path_tool_is_matched_by_its_basename(self):
        seen = []

        def run(argv):
            seen.append(list(argv))
            return 0, "uv 0.5.1"

        self.assertEqual(image.preflight_tool("/usr/local/bin/uv", run=run), [])
        self.assertEqual(seen, [["/usr/local/bin/uv", "--version"]])

    def test_an_empty_tool_list_is_refused(self):
        findings = image.preflight_tools((), run=lambda argv: (0, "uv 0.5.1"))
        self.assertEqual(codes(findings), {"tool.none"})

    def test_a_bare_string_is_refused(self):
        run = lambda argv: (0, "uv 0.5.1")
        findings = image.preflight_tools("uv", run=run)
        self.assertEqual(codes(findings), {"tool.invalid"})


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


class CoupledVersionTests(unittest.TestCase):
    """C11 second half: the version must be coupled to the tool on its own line."""

    def test_an_error_banner_with_an_incidental_number_is_refused(self):
        cases = (("uv", "Error: uv requires Python 3.12"),
                 ("uv", "[12:34:56.789] ERROR: uv: command not found"),
                 ("omp", "omp: unknown option --version (node v20.11.0)"))
        for tool, output in cases:
            with self.subTest(tool=tool, output=output):
                run = lambda argv, out=output: (0, out)
                findings = image.preflight_tools([tool], run=run)
                self.assertEqual(codes(findings), {"tool.version_unidentified"})

    def test_a_coupled_version_still_identifies_the_tool(self):
        cases = (("uv", "uv 0.5.1"), ("omp", "omp v1.2"),
                 ("omp", "omp version 1.2.3"), ("git", "git version 2.43.0"))
        for tool, output in cases:
            with self.subTest(tool=tool, output=output):
                run = lambda argv, out=output: (0, out)
                self.assertEqual(image.preflight_tools([tool], run=run), [])

    def test_a_version_on_a_later_line_is_not_coupled(self):
        run = lambda argv: (0, "uv\n1.0.0")
        self.assertEqual(codes(image.preflight_tools(["uv"], run=run)),
                         {"tool.version_unidentified"})

    def test_a_tool_named_only_by_another_line_still_passes_on_its_own(self):
        # Several lines are fine; one line must couple the name and the version.
        run = lambda argv: (0, "warning: cache is cold\nuv 0.5.1\n")
        self.assertEqual(image.preflight_tools(["uv"], run=run), [])


class LeadRegressions(unittest.TestCase):
    """The P0/P1 defects the Lead reproduced on the C11-2 preflight (PR #614)."""

    def test_a_real_slash_version_report_identifies_the_tool(self):
        # A real ``omp --version`` writes ``omp/17.4.0``; the preflight must admit
        # it, or every live worker refuses its own tools.
        for tool, output in (("omp", "omp/17.4.0"), ("uv", "uv/0.5.1"),
                             ("uv", "/usr/local/bin/uv 0.13.17")):
            with self.subTest(tool=tool, output=output):
                run = lambda argv, out=output: (0, out)
                self.assertEqual(image.preflight_tools([tool], run=run), [])

    def test_a_banner_that_merely_mentions_the_tool_is_refused(self):
        # Every one of these names the tool beside a version-looking number, but
        # the name never opens the line, so none is a version report.
        cases = (("uv", "[ERROR] uv 0.4.0 not installed"),
                 ("uv", "[12:34:56] [ERROR] uv 0.4.0 failed"),
                 ("uv", "2026-12-20 ERROR: uv 0.4.0 failed"),
                 ("uv", "uv: error: requires uv 0.5.0 or higher"),
                 ("uv", "bash: uv 0.4.0: permission denied"))
        for tool, output in cases:
            with self.subTest(tool=tool, output=output):
                run = lambda argv, out=output: (0, out)
                findings = image.preflight_tools([tool], run=run)
                self.assertEqual(codes(findings), {"tool.version_unidentified"})

    def test_a_line_opening_with_name_version_and_a_failure_word_is_refused(self):
        run = lambda argv: (0, "uv 0.4.0: cannot open shared object file")
        self.assertEqual(codes(image.preflight_tools(["uv"], run=run)),
                         {"tool.version_unidentified"})

    def test_a_real_version_line_carrying_a_suffix_still_passes(self):
        run = lambda argv: (0, "uv 0.13.17 (a1b2c3d 2024-01-01)")
        self.assertEqual(image.preflight_tools(["uv"], run=run), [])


class ToolSequenceTests(unittest.TestCase):
    """C11 second half: the tool list is materialised, never half-read."""

    def test_an_empty_generator_is_refused_rather_than_skipped(self):
        findings = image.preflight_tools((t for t in ()), run=lambda argv: (0, "uv 1.0.0"))
        self.assertEqual(codes(findings), {"tool.none"})

    def test_a_one_shot_iterable_is_checked(self):
        seen = []

        def run(argv):
            seen.append(argv[0])
            return 0, f"{argv[0]} 1.0.0"

        findings = image.preflight_tools((t for t in ("omp", "uv")), run=run)
        self.assertEqual(seen, ["omp", "uv"])
        self.assertEqual(findings, [])

    def test_a_non_iterable_is_refused_without_raising(self):
        for value in (123, True, None, 1.5):
            with self.subTest(value=value):
                findings = image.preflight_tools(value, run=lambda argv: (0, "uv 1.0.0"))
                self.assertEqual(codes(findings), {"tool.invalid"})

    def test_bytes_bytearray_and_mappings_are_refused(self):
        for value in (b"uv", bytearray(b"uv"), {"uv": "1.0.0"}):
            with self.subTest(value=value):
                findings = image.preflight_tools(value, run=lambda argv: (0, "uv 1.0.0"))
                self.assertEqual(codes(findings), {"tool.invalid"})


if __name__ == "__main__":
    unittest.main()
