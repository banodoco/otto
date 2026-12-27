"""`otto routing switch`: pre-switch compaction then a pin through the one writer.

Every case drives the real CLI entry point (``otto.cli.main``) against the
shipped ``dev/model-routing.yaml`` with a throwaway allocation state file. No
real ``omp`` runs: ``otto.runtime.routing._default_rpc_runner`` is patched to a
double, exactly as a test must, so the suite stays offline and fast.
"""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from otto import cli
from otto.runtime import allocation as allocation_runtime
from otto.runtime import routing as routing_runtime

REPO = Path(__file__).resolve().parents[1]
DEV_ROUTING = REPO / "dev" / "model-routing.yaml"


def _invoke(*args):
    """Run the CLI in-process; return ``(code, stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main(list(args))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def _write_session(path: Path, model: str) -> Path:
    path.write_text(json.dumps({"type": "model_change", "model": model}) + "\n",
                    encoding="utf-8")
    return path


class _Runner:
    """The ``runner(argv, stdin_text, timeout)`` shape the compaction calls."""

    def __init__(self, *, success: bool = True, stdout: str | None = None,
                 raises: Exception | None = None):
        self.success = success
        self._stdout = stdout
        self.raises = raises
        self.calls: list[dict] = []

    def __call__(self, argv, stdin_text, timeout):
        self.calls.append({"argv": [str(a) for a in argv], "stdin": stdin_text})
        if self.raises is not None:
            raise self.raises
        if self._stdout is not None:
            return {"ok": True, "returncode": 0, "stdout": self._stdout, "stderr": ""}
        response = {"id": "compact-1", "type": "response", "command": "compact",
                    "success": self.success}
        if self.success:
            response["data"] = {"summary": "the brief"}
        else:
            response["error"] = "the summarizer refused"
        frames = [json.dumps({"type": "ready"}),
                  json.dumps(response)]
        return {"ok": True, "returncode": 0, "stdout": "\n".join(frames) + "\n",
                "stderr": ""}


class RoutingSwitchCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / "state.json"
        self.session = _write_session(self.root / "s.jsonl", "aws/old")

    def args(self, *extra):
        return ("routing", "switch", "--routing", str(DEV_ROUTING),
                "--state", str(self.state), "--json", *extra)


class LastSessionModelTests(RoutingSwitchCase):
    def test_reads_model_change(self):
        self.assertEqual(routing_runtime.last_session_model(self.session), "aws/old")

    def test_reads_split_provider_and_model(self):
        path = self.root / "a.jsonl"
        path.write_text(json.dumps({"type": "message", "message": {
            "role": "assistant", "provider": "aws", "model": "astra"}}) + "\n",
            encoding="utf-8")
        self.assertEqual(routing_runtime.last_session_model(path), "aws/astra")

    def test_missing_file_is_none(self):
        self.assertIsNone(routing_runtime.last_session_model(self.root / "absent.jsonl"))

    def test_same_provider_by_prefix(self):
        self.assertTrue(routing_runtime.same_provider("aws/a", "aws/b"))
        self.assertFalse(routing_runtime.same_provider("gcp/x", "aws/y"))
        self.assertTrue(routing_runtime.same_provider(None, "aws/x"))


class CompactBeforeSwitchTests(RoutingSwitchCase):
    def test_success_compacts_on_previous_model(self):
        runner = _Runner()
        result = routing_runtime.compact_session_before_switch(
            self.session, "aws/old", "aws/new", runner=runner)
        self.assertTrue(result["compacted"])
        self.assertEqual(result["summary"], "the brief")
        self.assertIsNone(result["error"])
        argv = runner.calls[0]["argv"]
        self.assertEqual(argv[:1], ["omp"])
        self.assertIn("--mode", argv)
        self.assertEqual(argv[argv.index("--model") + 1], "aws/old")
        self.assertEqual(argv[argv.index("--resume") + 1], str(self.session))

    def test_sends_a_compact_command(self):
        runner = _Runner()
        routing_runtime.compact_session_before_switch(self.session, "aws/old",
                                                      "aws/new", runner=runner)
        payload = json.loads(runner.calls[0]["stdin"].strip())
        self.assertEqual((payload["type"], payload["id"]), ("compact", "compact-1"))

    def test_cross_provider_instructions_name_both_providers(self):
        runner = _Runner()
        result = routing_runtime.compact_session_before_switch(
            self.session, "aws/old", "gcp/new", runner=runner)
        self.assertTrue(result["cross_provider"])
        self.assertIn("across providers",
                      json.loads(runner.calls[0]["stdin"].strip())["customInstructions"])

    def test_failure_reports_error(self):
        result = routing_runtime.compact_session_before_switch(
            self.session, "aws/old", "aws/new", runner=_Runner(success=False))
        self.assertFalse(result["compacted"])
        self.assertEqual(result["error"], "the summarizer refused")

    def test_missing_session_is_reported_not_raised(self):
        result = routing_runtime.compact_session_before_switch(
            self.root / "absent.jsonl", "aws/old", "aws/new", runner=_Runner())
        self.assertFalse(result["compacted"])
        self.assertIn("not found", result["error"])

    def test_runner_exception_is_caught(self):
        result = routing_runtime.compact_session_before_switch(
            self.session, "aws/old", "aws/new", runner=_Runner(raises=RuntimeError("boom")))
        self.assertFalse(result["compacted"])
        self.assertIn("boom", result["error"])


class RoutingSwitchCliTests(RoutingSwitchCase):
    def test_dry_run_reports_the_plan_and_writes_nothing(self):
        code, out, err = _invoke(*self.args("--route", "N", "--to", "gcp/gemini",
                                            "--session", str(self.session), "--dry-run"))
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        self.assertTrue(plan["dry_run"])
        self.assertTrue(plan["would_pin"])
        self.assertEqual(plan["previous_model"], "aws/old")
        self.assertTrue(plan["cross_provider"])
        self.assertTrue(plan["would_compact"])
        # Nothing was pinned and no runner was ever reached.
        self.assertFalse(self.state.exists())

    def test_dry_run_resolves_an_alias_to_its_provider(self):
        code, out, err = _invoke(*self.args("--route", "N", "--to", "sonnet",
                                            "--session", str(self.session), "--dry-run"))
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        self.assertFalse(plan["cross_provider"])           # aws -> aws
        self.assertTrue(plan["target_model"].startswith("aws/"))

    def test_switch_compacts_then_pins_through_the_override_writer(self):
        runner = _Runner()
        with mock.patch.object(routing_runtime, "_default_rpc_runner", runner):
            code, out, err = _invoke(*self.args("--route", "N", "--to", "gcp/gemini",
                                                "--session", str(self.session),
                                                "--reason", "trial"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["compacted"])
        self.assertTrue(payload["cross_provider"])
        self.assertEqual(payload["pinned"]["target"], "gcp/gemini")
        # The compaction ran on the PREVIOUS model, before the pin existed.
        self.assertEqual(runner.calls[0]["argv"][
            runner.calls[0]["argv"].index("--model") + 1], "aws/old")
        # The pin is the same durable state format `routing override` writes.
        state = json.loads(self.state.read_text(encoding="utf-8"))
        bucket = state["scopes"][str(DEV_ROUTING)]
        self.assertEqual(bucket["overrides"]["N"]["target"], "gcp/gemini")
        self.assertEqual(bucket["overrides"]["N"]["reason"], "trial")

    def test_no_compact_pins_without_running_the_rpc(self):
        runner = _Runner()
        with mock.patch.object(routing_runtime, "_default_rpc_runner", runner):
            code, out, err = _invoke(*self.args("--route", "N", "--to", "sonnet",
                                                "--session", str(self.session),
                                                "--no-compact"))
        self.assertEqual(code, 0, err)
        self.assertIsNone(json.loads(out)["compaction"])
        self.assertEqual(runner.calls, [])
        self.assertTrue(self.state.exists())

    def test_switch_without_a_session_pins_directly(self):
        code, out, err = _invoke(*self.args("--route", "N", "--to", "sonnet"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertIsNone(payload["compaction"])
        self.assertEqual(payload["pinned"]["target"], "sonnet")

    def test_expires_is_recorded(self):
        when = allocation_runtime.format_time(
            datetime.now(timezone.utc) + timedelta(hours=6))
        code, out, err = _invoke(*self.args("--route", "N", "--to", "sonnet",
                                            "--expires", when))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["pinned"]["expires_at"], when)

    def test_lane_and_owner_are_recorded_in_the_reason(self):
        code, out, err = _invoke(*self.args("--route", "N", "--to", "sonnet",
                                            "--lane", "pack-integration",
                                            "--owner", "peter", "--reason", "trial"))
        self.assertEqual(code, 0, err)
        reason = json.loads(out)["pinned"]["reason"]
        self.assertIn("trial", reason)
        self.assertIn("lane=pack-integration", reason)
        self.assertIn("owner=peter", reason)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
