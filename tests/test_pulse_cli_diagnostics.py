"""`otto pulse` fails closed with one structured ``LOAD FAILED`` diagnostic.

F15: a workspace or adapter that will not load is a deterministic nonzero exit
and one parseable diagnostic (a human block or a JSON document), never a bare
string and never a silent success. The fixtures import a symbol the installed
Otto no longer ships, the exact shape an out-of-date consumer adapter takes.
"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from otto.cli import _PULSE_SCHEMA_VERSION, main


COMMIT = "0dd6c1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8"
DECLARATION = f'''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"

[otto]
commit = "{COMMIT}"
tag = "v0.5.0"

[adapters]
module = "reader.py"
records = "records"

[views]
register = "views"
marker_prefix = "<!-- Example: "
hint = "refresh"
'''


class PulseLoadDiagnostics(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def broken_adapter(self):
        (self.root / "otto.toml").write_text(DECLARATION, encoding="utf-8")
        (self.root / "reader.py").write_text(
            "from otto.skills.documents import document_snapshot\n", encoding="utf-8")

    def test_json_load_failure_is_one_parseable_diagnostic(self):
        self.broken_adapter()
        status, output, error = self.invoke("pulse", "--json")
        self.assertEqual(status, 1)
        self.assertEqual(error, "")
        payload = json.loads(output)  # a single valid JSON document on stdout
        self.assertEqual(payload["verdict"], "LOAD_FAILED")
        self.assertEqual(payload["schema_version"], _PULSE_SCHEMA_VERSION)
        self.assertEqual(payload["workspace"], str(self.root))
        self.assertEqual(payload["adapter"], "reader.py")
        self.assertIn(COMMIT, payload["declared_pin"])
        self.assertIn("v0.5.0", payload["declared_pin"])
        self.assertIn("document_snapshot", payload["cause"])
        self.assertIn("reader.py", payload["remedy"])
        self.assertIn(COMMIT, payload["remedy"])

    def test_human_load_failure_names_every_field(self):
        self.broken_adapter()
        status, output, error = self.invoke("pulse")
        self.assertEqual(status, 1)
        self.assertEqual(output, "")
        self.assertIn("LOAD FAILED", error)
        for token in (str(self.root), "reader.py", COMMIT, "v0.5.0",
                      "document_snapshot", "remedy:"):
            self.assertIn(token, error)

    def test_missing_declaration_reports_load_failed_not_success(self):
        status, output, _ = self.invoke("pulse", "--json")
        self.assertEqual(status, 1)
        payload = json.loads(output)
        self.assertEqual(payload["verdict"], "LOAD_FAILED")
        self.assertIsNone(payload["adapter"])
        self.assertIsNone(payload["declared_pin"])
        self.assertIn("otto.toml", payload["remedy"])

    def test_healthy_workspace_still_succeeds(self):
        (self.root / "otto.toml").write_text(
            'version = 1\n\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n',
            encoding="utf-8")
        status, output, error = self.invoke("pulse", "--json")
        self.assertEqual((status, error), (0, ""))
        self.assertIn("verdict", json.loads(output))


if __name__ == "__main__":
    unittest.main()
