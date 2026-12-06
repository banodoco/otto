"""Issue #47: literal tag/version control without importing candidate code."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1]
SCRIPT = SOURCE / "scripts" / "check_release_version.py"


class ReleaseVersionTests(unittest.TestCase):
    def invoke(self, tag, body):
        with tempfile.TemporaryDirectory() as directory:
            version_file = Path(directory) / "__init__.py"
            version_file.write_text(body, encoding="utf-8")
            return subprocess.run([sys.executable, str(SCRIPT), tag, "--version-file",
                                   str(version_file)], capture_output=True, text=True)

    def test_exact_v_tag_matches_literal_version_without_importing(self):
        result = self.invoke("v1.2.3", '__version__ = "1.2.3"\nraise RuntimeError("do not import")\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("matches package version 1.2.3", result.stdout)

    def test_wrong_version_and_missing_v_refuse(self):
        for tag in ("v1.2.4", "1.2.3", "refs/tags/v1.2.3", "v"):
            with self.subTest(tag=tag):
                result = self.invoke(tag, '__version__ = "1.2.3"\n')
                self.assertEqual(result.returncode, 1)
                self.assertIn("does not match", result.stderr)

    def test_absent_dynamic_duplicate_and_malformed_versions_refuse(self):
        for body in ("", '__version__ = str(1)\n',
                     '__version__ = "1.2.3"\n__version__ = "1.2.4"\n',
                     '__version__ = "1.2.3"\n__version__ += ".1"\n',
                     '__version__ = "1.2.3"\nif True:\n    __version__ = "9"\n',
                     '__version__ = ""\n', "__version__ =\n"):
            with self.subTest(body=body):
                result = self.invoke("v1.2.3", body)
                self.assertEqual(result.returncode, 1)
                self.assertIn("release version check failed", result.stderr)
