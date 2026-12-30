"""IL-1 — ``otto lanes``: the in-repo caller of the multi-lane supervisor.

One pass over ``otto lanes`` runs every configured lane through the
:class:`~otto.runtime.supervisor.Supervisor`, bounded per lane, and writes the
``lane-status.json`` record the Lead's digest reads. These cases pin the
caller's own contract: argv resolution, the brief on stdin, a bounded exit
``124``, ``--dry-run`` running nothing, ``--lane`` narrowing, the breaker's
``observe`` and ``enforce`` verdicts reaching the alert command only when they
pause, and the record round-tripping through
:func:`otto.runtime.lead_digest.read_dispatcher_health`.

The default runner is a real subprocess; the cases inject a runner so a pass is
deterministic and offline.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from otto.cli import _parser
from otto.runtime.lanes import (
    DEFAULT_LAUNCH,
    CommandNotifier,
    _as_argv,
    _launch_argv,
    _subprocess_runner,
    run_lanes_command,
)
from otto.runtime.lead_digest import read_dispatcher_health


class _Runner:
    """A scripted launch command: records every call, returns one result each time."""

    def __init__(self, results=None, default=None):
        self.calls: list[dict] = []
        self.results = list(results or [])
        self.default = default or (0, "ok\n", "", 0.01)

    def __call__(self, argv, *, text, cwd, timeout, env):
        self.calls.append({"argv": tuple(argv), "text": text, "cwd": Path(cwd),
                           "timeout": timeout, "env": dict(env)})
        return self.results.pop(0) if self.results else self.default


class _Notifier:
    def __init__(self):
        self.calls: list[dict] = []

    def send(self, **payload):
        self.calls.append(payload)
        return {"delivered": True, "operation_id": payload.get("operation_id")}


def _args(*argv):
    return _parser().parse_args(["lanes", *argv])


def _quiet(fn, *args, **kwargs):
    """Run ``fn`` with stdout and stderr captured, so a pass never dirties the log."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*args, **kwargs)


def _pass(*argv, runner, notifier=None):
    """One ``otto lanes`` pass over ``argv`` (stdout captured); returns its exit code."""
    return _quiet(lambda: run_lanes_command(_args(*argv), runner=runner, notifier=notifier))


class LanesArgvTests(unittest.TestCase):
    def test_as_argv_accepts_a_string_or_an_array_and_rejects_empty(self):
        self.assertEqual(_as_argv("omp --flag"), ("omp", "--flag"))
        self.assertEqual(_as_argv(["omp", "run"]), ("omp", "run"))
        self.assertIsNone(_as_argv("   "))
        self.assertIsNone(_as_argv([]))
        self.assertIsNone(_as_argv(None))
        with self.assertRaises(ValueError):
            _as_argv(7)

    def test_launch_argv_precedence_is_flag_then_lane_then_document_then_default(self):
        cfg = {"launch": "doc-launch"}
        self.assertEqual(_launch_argv(("flag",), {"launch": "lane-launch"}, cfg), ("flag",))
        self.assertEqual(_launch_argv(None, {"launch": "lane-launch"}, cfg), ("lane-launch",))
        self.assertEqual(_launch_argv(None, {}, cfg), ("doc-launch",))
        self.assertEqual(_launch_argv(None, {}, {}), DEFAULT_LAUNCH)


class LanesPassTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.control = self.root / "control"
        self.config = self.root / "lane-config.json"

    def tearDown(self):
        self._tmp.cleanup()

    def _write_config(self, payload):
        self.config.write_text(json.dumps(payload), encoding="utf-8")

    def test_one_pass_runs_every_enabled_lane_and_the_record_reads_back(self):
        self._write_config({"model": "test-model", "lanes": [
            {"name": "alpha", "board": "b/1", "role": "orchestrator"},
            {"name": "beta", "board": "b/2"},
            {"name": "gamma", "enabled": False}]})
        runner = _Runner()

        code = _pass(
            "--config", str(self.config), "--control", str(self.control), "--json",
            runner=runner)

        self.assertEqual(code, 0)
        self.assertEqual([call["argv"] for call in runner.calls], [DEFAULT_LAUNCH, DEFAULT_LAUNCH])
        # every launch command received the lane's identity, not the pass's
        self.assertEqual([call["env"]["OTTO_LANE"] for call in runner.calls], ["alpha", "beta"])
        report = read_dispatcher_health(self.control / "lane-status.json")
        self.assertTrue(report["available"])
        self.assertEqual(report["totals"]["lanes"], 2)
        self.assertEqual(report["totals"]["failing"], [])

    def test_the_declared_brief_is_piped_on_stdin(self):
        brief = ("**State:** running\n\n```otto-schedule\n"
                 'role = "orchestrator"\nrun = "alpha"\nbinding_id = "lane:alpha/orchestrator"\n'
                 'generation = 1\nsession = "alpha-orchestrator"\ntimezone = "Europe/London"\n'
                 'due_minutes = [0, 30]\nscope = "lane:alpha"\nresource_policy = "offline-only"\n'
                 "```\n")
        (self.root / "alpha.md").write_text(brief, encoding="utf-8")
        self._write_config({"lanes": [{"name": "alpha", "brief": "alpha.md"}]})
        runner = _Runner()

        _pass(
            "--config", str(self.config), "--control", str(self.control),
            "--workspace", str(self.root), runner=runner)

        self.assertEqual(runner.calls[0]["text"], brief)

    def test_one_pass_narrows_to_a_named_lane(self):
        self._write_config({"lanes": [{"name": "alpha"}, {"name": "beta"}]})
        runner = _Runner()

        _pass(
            "--config", str(self.config), "--control", str(self.control), "--lane", "beta",
            runner=runner)

        self.assertEqual([call["env"]["OTTO_LANE"] for call in runner.calls], ["beta"])

    def test_a_failing_lane_is_recorded_not_a_command_failure(self):
        self._write_config({"lanes": [{"name": "alpha"}]})
        runner = _Runner(results=[(1, "", "boom", 0.2)])

        code = _pass(
            "--config", str(self.config), "--control", str(self.control), runner=runner)

        self.assertEqual(code, 0)
        report = read_dispatcher_health(self.control / "lane-status.json")
        self.assertEqual(report["totals"]["failing"], ["alpha"])
        self.assertEqual(report["lanes"][0]["exit_code"], 1)

    def test_a_dry_run_runs_nothing_and_records_the_pass(self):
        self._write_config({"lanes": [{"name": "alpha"}]})
        runner = _Runner()

        _pass(
            "--config", str(self.config), "--control", str(self.control), "--dry-run",
            runner=runner)

        self.assertEqual(runner.calls, [])
        record = json.loads((self.control / "lane-status.json").read_text(encoding="utf-8"))
        self.assertTrue(record["lanes"]["alpha"]["dryRun"])

    def test_three_identical_failures_pause_the_lane_and_alert_once_in_enforce(self):
        self._write_config({"lanes": [{"name": "alpha"}],
                            "budget": {"mode": "enforce"}})
        runner = _Runner(results=[(1, "", "same", 0.1)] * 3)
        notifier = _Notifier()
        argv = ("--config", str(self.config), "--control", str(self.control))

        for _ in range(3):
            _pass(*argv, runner=runner, notifier=notifier)

        record = json.loads((self.control / "lane-status.json").read_text(encoding="utf-8"))
        self.assertEqual(record["lanes"]["alpha"]["state"], "paused")
        self.assertEqual(len(notifier.calls), 1)
        self.assertEqual(notifier.calls[0]["severity"], "urgent")
        # a paused lane is not launched again until --resume
        self.assertEqual(len(runner.calls), 3)

    def test_the_shipped_observe_mode_logs_the_same_breach_without_pausing(self):
        self._write_config({"lanes": [{"name": "alpha"}]})
        runner = _Runner(results=[(1, "", "same", 0.1)] * 3)
        notifier = _Notifier()
        argv = ("--config", str(self.config), "--control", str(self.control))

        for _ in range(3):
            _pass(*argv, runner=runner, notifier=notifier)

        record = json.loads((self.control / "lane-status.json").read_text(encoding="utf-8"))
        row = record["lanes"]["alpha"]
        # ``observe`` is the mode ``CA-2`` ships: the breach is on the record
        # as something that *would* have paused, and the lane keeps running.
        self.assertEqual(row["state"], "failed")
        self.assertEqual(row["breaker"]["breaker_mode"], "observe")
        self.assertTrue(row["breaker"]["would_have_paused"])
        self.assertEqual(notifier.calls, [])
        self.assertEqual(len(runner.calls), 3)

    def test_a_missing_config_refuses_with_a_message(self):
        code = _quiet(lambda: run_lanes_command(
            _args("--config", str(self.root / "nope.json"), "--control", str(self.control))))
        self.assertEqual(code, 1)


class LanesCommandTests(unittest.TestCase):
    def test_a_breach_reaches_the_alert_command_through_its_own_runner(self):
        seen: list[tuple] = []

        def alert_runner(argv, *, text, cwd, timeout, env):
            seen.append((tuple(argv), json.loads(text)))
            return 0, "sent", "", 0.01

        notifier = CommandNotifier(("alert",), runner=alert_runner)
        receipt = notifier.send(title="t", severity="urgent", operation_id="op")

        self.assertTrue(receipt["delivered"])
        self.assertEqual(seen[0][0], ("alert",))
        self.assertEqual(seen[0][1]["operation_id"], "op")

    def test_the_default_runner_is_a_real_bounded_subprocess(self):
        code, out, err, seconds = _subprocess_runner(
            ["python3", "-c", "import sys; sys.stdin.read(); print('hi')"],
            text="brief", cwd=Path.cwd(), timeout=30.0, env={})

        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "hi")
        self.assertEqual(err, "")
        self.assertGreaterEqual(seconds, 0.0)

    def test_the_default_runner_records_a_timeout_as_exit_124(self):
        code, _out, err, _seconds = _subprocess_runner(
            ["python3", "-c", "import time; time.sleep(5)"],
            text="", cwd=Path.cwd(), timeout=0.2, env={})

        self.assertEqual(code, 124)
        self.assertIn("timed out", err)


if __name__ == "__main__":
    unittest.main()
