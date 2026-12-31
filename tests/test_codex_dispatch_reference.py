"""Offline proof of the reference command, including replay from a fresh process."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "codex-dispatch" / "dispatch.py"


@unittest.skipUnless(sys.platform == "linux", "requires Linux child supervision")
class ReferenceTests(unittest.TestCase):
    def run_example(self, cwd, *args):
        return subprocess.run([sys.executable, "-B", str(EXAMPLE), *args], cwd=cwd,
                              capture_output=True, text=True, timeout=30)

    def test_one_invocation_for_two_obligations_and_duplicate_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = ["--state-dir", str(Path(tmp) / "state")]
            first = self.run_example(tmp, *args)
            self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
            a = json.loads(first.stdout)
            self.assertTrue(a["dispatched"])
            self.assertEqual(a["worker"], "offline")
            self.assertEqual(a["fixture_obligations"], {"schedule": "settled", "comment": "settled"})
            self.assertEqual(len(a["turns"]), 1)
            self.assertFalse(a["production_evidence"])
            self.assertEqual(a["receipt"]["classification"], "success")
            second = self.run_example(tmp, *args)
            self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
            self.assertEqual(json.loads(second.stdout), {**a, "dispatched": False})

    def test_unapproved_binary_never_runs_even_for_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "codex"
            binary.write_text("#!/bin/sh\ntouch " + str(root / "unexpected") + "\n")
            binary.chmod(0o700)
            args = ["--binary", str(binary), "--version-line", "fixture 1"]
            prepared = self.run_example(tmp, "--prepare", *args)
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            pins = json.loads(prepared.stdout.splitlines()[-1])
            self.assertEqual(len(pins["artifact_sha256"]), 64)
            (root / "home").mkdir(mode=0o700)
            (root / "home/.codex").mkdir(mode=0o700)
            refused = self.run_example(tmp, "--live", "--profile-home", str(root / "home"), *args, "--model", "test", "--effort", "high",
                                       "--artifact-sha256", pins["artifact_sha256"],
                                       "--manifest-sha256", "0" * 64, "--state-dir", str(root / "private"))
            self.assertNotEqual(refused.returncode, 0)
            self.assertFalse((root / "unexpected").exists())
