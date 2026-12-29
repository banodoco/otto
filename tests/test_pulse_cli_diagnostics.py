"""`otto pulse` fails closed with one structured ``LOAD FAILED`` diagnostic.

F15: a workspace or adapter that will not load is a deterministic nonzero exit
and one parseable diagnostic (a human block or a JSON document), never a bare
string and never a silent success. The fixtures import a symbol the installed
Otto no longer ships, the exact shape an out-of-date consumer adapter takes.
"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import otto.pulse as pulse_module
from otto.cli import (DEFAULT_PULSE_VIEWER, DEFAULT_PULSE_WINDOWS, _PULSE_SCHEMA_VERSION, _parser,
                      _report_malformed_findings, main)
from otto.pulse_events import SIZE_LIMIT, ChildRow, PulseV2
from otto.templates import organisation_bundle

REPO_ROOT = Path(__file__).resolve().parents[1]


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
    def test_a_warning_flood_does_not_fill_stderr_before_the_report(self):
        findings = [dict(comment_id=i, board='org/app#10', author='bot', url=None,
                         error='bad header ' + 'é' * 1000) for i in range(899)]
        lines = []
        _report_malformed_findings(findings, lines.append)
        self.assertLess(len('\n'.join(lines).encode()), 3000)
        self.assertIn('899 malformed', lines[-1])
        self.assertIn('OTTO_PULSE_ALL_FINDINGS=1', lines[-1])
        lines.clear()
        _report_malformed_findings(findings, lines.append, all_findings=True)
        self.assertEqual(len(lines), 899)
        self.assertIn(findings[-1]['error'], lines[-1])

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

    def notice(self, text="Reconcile the receipt before retrying.", pin=COMMIT):
        notice = self.root / ".otto/pin-instructions.json"
        notice.parent.mkdir(exist_ok=True)
        notice.write_text(json.dumps({"commit": pin, "instructions": text}), encoding="utf-8")

    def test_instruction_precedes_failed_pulse_and_stays_pending_until_ack(self):
        self.broken_adapter()
        self.notice()
        role = "steerable-motion-orchestrator"
        with mock.patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state")):
            status, out, err = self.invoke("pulse", "--for", role)
            self.assertEqual(status, 1)
            self.assertLess(err.index("Reconcile"), err.index("pulse: loading"))
            status, out, err = self.invoke("pulse", "--for", role, "--json")
            self.assertEqual(json.loads(out)["verdict"], "LOAD_FAILED")
            self.assertIn("Reconcile", err)
            args = ("pin-instructions", "--for", role, "--json")
            current = json.loads(self.invoke(*args)[1])["notice"]
            self.assertNotEqual(self.invoke(*args, "--ack", "stale")[0], 0)
            self.assertNotEqual(self.invoke("pin-instructions", "--ack", current["id"])[0], 0)
            self.assertIn("Reconcile", self.invoke(*args)[1])
            self.assertEqual(self.invoke(*args, "--ack", current["id"])[0], 0)
            self.assertIsNone(json.loads(self.invoke(*args)[1])["notice"])
            self.assertNotIn("Reconcile", self.invoke("pulse", "--for", role)[2])
            self.assertIn("Reconcile", self.invoke("pulse", "--for", "lead")[2])
            self.assertIn("Reconcile", self.invoke("pin-instructions")[1])
            self.notice("Escalate any unreconciled receipt.")
            self.assertIn("Escalate", self.invoke("pulse", "--for", role)[2])

    def test_ack_is_local_to_this_holder_and_survives_identical_guidance(self):
        self.broken_adapter()
        self.notice()
        with mock.patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state")):
            args = ("pin-instructions", "--for", "lead", "--actor-session")
            notice = json.loads(self.invoke(*args, "one", "--json")[1])["notice"]
            self.assertEqual(self.invoke(*args, "one", "--ack", notice["id"])[0], 0)
            new = "b" * 40
            (self.root / "otto.toml").write_text(DECLARATION.replace(COMMIT, new))
            self.notice(pin=new)
            self.assertEqual(self.invoke(*args, "one")[1], "")
            self.assertIn("Reconcile", self.invoke(*args, "two")[1])

    def test_mismatched_pin_does_not_show_stale_advice_or_break_pulse_diagnostics(self):
        self.broken_adapter()
        self.notice(pin="a" * 40)
        status, out, err = self.invoke("pulse", "--json")
        self.assertEqual(json.loads(out)["verdict"], "LOAD_FAILED")
        self.assertIn("instructions unavailable", err)
        self.assertNotIn("Reconcile", err)
        self.assertNotEqual(self.invoke("pin-instructions")[0], 0)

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
        self.assertEqual(json.loads(output)["schema"], "otto.pulse/2")


class PulseCatalogueSkew(unittest.TestCase):
    """A stale organisation pin blinds no read, and still stops every check and delivery."""

    setUp = PulseLoadDiagnostics.setUp
    invoke = PulseLoadDiagnostics.invoke

    def declare(self, *, name="software", sha256="ab" * 32, extra=""):
        version = organisation_bundle("software").selection.version
        (self.root / "otto.toml").write_text(
            HEALTHY + f'\n[organisation]\nname = "{name}"\nversion = "{version}"\n'
            f'sha256 = "{sha256}"\n{extra}', encoding="utf-8")

    def test_pulse_reads_a_skewed_workspace_and_names_the_skew(self):
        self.declare()
        installed = organisation_bundle("software").selection.sha256
        status, output, error = self.invoke("pulse", "--json")
        self.assertEqual(status, 0, error)
        document = json.loads(output)
        self.assertEqual(document["schema"], "otto.pulse/2")
        self.assertEqual([gap for gap in document["gaps"] if "catalogue_skew" in gap], [
            "PROVISIONAL catalogue_skew: organisation 'software' catalogue sha256 differs from "
            f"installed otto (declared abababab, installed {installed[:8]})"])
        for arguments in ((), ("--interventions",)):
            with self.subTest(arguments):
                status, output, _ = self.invoke("pulse", *arguments)
                self.assertEqual(status, 0)
                self.assertIn("PROVISIONAL catalogue_skew", output)

    def test_an_adapter_that_rereads_its_declaration_strictly_is_never_run(self):
        self.declare(extra='\n[adapters]\nmodule = "reader.py"\n')
        (self.root / "reader.py").write_text(
            "from pathlib import Path\nfrom otto.config import load_workspace\n"
            "load_workspace(Path(__file__).parent)\n", encoding="utf-8")
        status, output, error = self.invoke("pulse", "--json")
        self.assertEqual(status, 0, error)
        self.assertIn("adapter reader.py not run", json.loads(output)["gaps"][0])

    def test_check_and_every_review_path_stay_strict(self):
        self.declare()
        status, output, error = self.invoke("check")
        self.assertNotEqual(status, 0, output)
        self.assertIn("organisation 'software' sha256 does not match the installed catalogue", error)
        for arguments in (("--reviews", "all"), ("--for", "holder", "--managed", "S1"),
                          ("respond", "H1", "fixed", "--managed", "S1")):
            with self.subTest(arguments):
                status, output, _ = self.invoke("pulse", *arguments, "--json")
                self.assertEqual(status, 1, output)
                self.assertEqual(json.loads(output)["verdict"], "LOAD_FAILED")

    def test_an_invalid_declaration_is_still_load_failed(self):
        for label, break_it in (
                ("unknown organisation", lambda: self.declare(name="nowhere")),
                ("mistyped digest", lambda: self.declare(sha256="abc")),
                ("bad syntax", lambda: (self.root / "otto.toml").write_text(
                    "version = = 1\n", encoding="utf-8"))):
            with self.subTest(label):
                break_it()
                status, output, _ = self.invoke("pulse", "--json")
                self.assertEqual(status, 1)
                self.assertEqual(json.loads(output)["verdict"], "LOAD_FAILED")


HEALTHY = 'version = 1\n\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n'


class PulseCliSurface(unittest.TestCase):
    """`otto pulse` reads one viewer over a list of windows, and says so before it reads."""

    def parse(self, *args):
        return _parser().parse_args(["pulse", *args])

    def test_window_defaults_to_the_three_window_read(self):
        self.assertEqual(self.parse().window, tuple(DEFAULT_PULSE_WINDOWS.split(",")))
        self.assertEqual(self.parse().window, ("1h", "3h", "24h"))

    def test_window_takes_one_duration_or_a_comma_separated_list(self):
        self.assertEqual(self.parse("--window", "6h").window, ("6h",))
        self.assertEqual(self.parse("--window", "1h,6h,7d").window, ("1h", "6h", "7d"))
        self.assertEqual(self.parse("--window", "1h, 3h, 24h").window, ("1h", "3h", "24h"))

    def test_viewer_defaults_to_owner_and_for_names_another(self):
        self.assertEqual(self.parse().for_role, DEFAULT_PULSE_VIEWER)
        self.assertEqual(self.parse().for_role, "owner")
        self.assertEqual(self.parse("--for", "chairman").for_role, "chairman")
        self.assertEqual(self.parse("--for", "release-19-lead").for_role, "release-19-lead")
        self.assertEqual(self.parse("--for", "@peteromallet").for_role, "@peteromallet")

    def test_full_defaults_off_and_is_a_boolean_flag(self):
        self.assertFalse(self.parse().full)
        self.assertTrue(self.parse("--full").full)


class PulseWindowRefusal(unittest.TestCase):
    """An invalid window token is refused before the workspace is loaded or read."""

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main([*args])
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def test_an_invalid_token_is_refused_before_any_read(self):
        # A root that cannot load would answer LOAD FAILED (status 1) if the read
        # started; a window refused at parse time proves no load or network ran.
        status, output, error = self.invoke("--root", "/nonexistent-otto-root",
                                            "pulse", "--window", "foo")
        self.assertEqual(status, 2)
        self.assertEqual(output, "")
        self.assertIn("--window", error)
        self.assertIn("invalid window 'foo'", error)
        self.assertIn("expected a positive duration", error)

    def test_an_empty_token_is_refused(self):
        status, output, error = self.invoke("--root", "/nonexistent-otto-root",
                                            "pulse", "--window", "1h,,3h")
        self.assertEqual((status, output), (2, ""))
        self.assertIn("--window", error)

    def test_a_valid_list_reaches_the_read(self):
        # The same nonexistent root with a valid list gets past the parser and
        # fails closed at load (status 1), so the parse is not the refusal.
        status, output, error = self.invoke("--root", "/nonexistent-otto-root",
                                            "pulse", "--window", "1h,3h,24h")
        self.assertEqual(status, 1)
        self.assertEqual(output, "")
        self.assertIn("LOAD FAILED", error)


class PulseJsonFull(unittest.TestCase):
    """``--json --full`` is unbounded: the flag reaches the writer, so nothing is folded.

    The compact document is a copy trimmed to :data:`SIZE_LIMIT`; a reader who asked
    for every row must get every row, which is the promise ``--json`` cannot keep alone.
    """

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "otto.toml").write_text(HEALTHY, encoding="utf-8")

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def test_json_full_emits_every_row_the_bounded_document_folds(self):
        rows = 2000
        document = PulseV2(
            scope="workspace:sample", generated_at="2026-12-28T00:00:00+00:00",
            windows=("24h",),
            summary=ChildRow("workspace:sample", "workspace", None, "MOVING", (), 0, 0, None),
            changes=tuple({"id": f"banodoco/otto#{1000 + index}", "role": "deliverable",
                           "owner": "project:sample", "at": "2026-12-28T00:00:00+00:00",
                           "title": "a merged title " * 20} for index in range(rows)))

        def reader(workspace, *, scope=None, windows=None, viewer=None, **ports):
            return document

        with mock.patch.object(pulse_module, "read_pulse", reader):
            status, bounded, _ = self.invoke("pulse", "--json")
            self.assertEqual(status, 0)
            status, whole, _ = self.invoke("pulse", "--json", "--full")
            self.assertEqual(status, 0)
        self.assertLess(len(bounded.encode()), SIZE_LIMIT)
        self.assertLess(len(json.loads(bounded)["changes"]), rows)
        self.assertEqual(len(json.loads(whole)["changes"]), rows)
        self.assertGreater(len(whole.encode()), SIZE_LIMIT)


class PulseModuleEntryPoint(unittest.TestCase):
    """`python3 -m otto …` is the documented spelling and works from the checkout."""

    def run_module(self, *args):
        return subprocess.run([sys.executable, "-m", "otto", *args], cwd=REPO_ROOT,
                              capture_output=True, text=True, timeout=180)

    def test_dash_m_help_exits_zero_and_lists_the_command(self):
        result = self.run_module("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pulse", result.stdout)

    def test_dash_m_pulse_help_names_every_v2_flag(self):
        result = self.run_module("pulse", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for flag in ("--window", "--for", "--full", "--json", "--at"):
            self.assertIn(flag, result.stdout)

    def test_dash_m_runs_a_pulse_against_a_healthy_workspace(self):
        with tempfile.TemporaryDirectory() as name:
            (Path(name) / "otto.toml").write_text(HEALTHY, encoding="utf-8")
            result = self.run_module("--root", name, "pulse", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout)["schema"], "otto.pulse/2")


if __name__ == "__main__":
    unittest.main()
