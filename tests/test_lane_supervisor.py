"""IL-1 — the multi-lane supervisor over the ``otto.runtime.lanes`` primitives.

The supervisor is proved on the behaviour the loop depends on, not on the relay
it will be wrapped by:

* one pass runs **every enabled lane once** and writes a ``lane-status.json``
  that ``read_dispatcher_health`` parses back with no failing lane;
* every pass runs under the **single writer lock** — a second pass while one is
  held changes nothing;
* a **host cap** defers a wake instead of running it, and the refusal is
  recorded;
* a lane that repeats one identical failure ``repeat_fail_limit`` times is
  **auto-paused** and one urgent alert is sent; the pause holds until it is
  resumed;
* the mid-tick ``running`` row **carries a lane's spend forward**, so a reader
  never sees a zeroed lane while its worker is up;
* a launch that raises is a **failed wake**, not a crash of the pass.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from otto.runtime.lanes import acquire_flock, release_flock
from otto.runtime.lead_digest import read_dispatcher_health
from otto.runtime.supervisor import LaneRun, Supervisor

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


class _Launcher:
    """A test lane command: records the calls and returns a scripted run."""

    def __init__(self, run=None, *, raises=None):
        self.calls: list[str] = []
        self.run = run if run is not None else LaneRun()
        self.raises = raises

    def __call__(self, config):
        self.calls.append(config.name)
        if self.raises is not None:
            raise self.raises
        return self.run(config) if callable(self.run) else self.run


class _Scripted:
    """A lane command with one result per call; the final result repeats."""

    def __init__(self, *results):
        self.calls: list[str] = []
        self.results = list(results)

    def __call__(self, config):
        self.calls.append(config.name)
        index = min(len(self.calls) - 1, len(self.results) - 1)
        return self.results[index]


class _Notifier:
    """A receipt-store notifier: one send per ``operation_id``, as core expects."""

    def __init__(self):
        self.calls: list[dict] = []
        self.sent: dict[str, dict] = {}

    def send(self, **kwargs):
        operation_id = kwargs.get("operation_id")
        self.calls.append(kwargs)
        if operation_id in self.sent:
            return {"deduped": True, "operation_id": operation_id}
        self.sent[operation_id] = kwargs
        return {"deduped": False, "operation_id": operation_id}


def _session(directory: Path, *, name: str, usd: float, moment: datetime) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    record = {"type": "message", "id": "e1", "timestamp": moment.isoformat(),
              "message": {"role": "assistant",
                          "usage": {"input": 10, "output": 5, "totalTokens": 15,
                                    "cost": {"input": usd, "output": 0.0, "total": usd}}}}
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    return path


class SupervisorPassTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.control = self.root / "control"

    def tearDown(self):
        self._tmp.cleanup()

    def _supervisor(self, *, launcher, lanes, notifier=None, **cfg):
        config = {"lanes": lanes, **cfg}
        return Supervisor(config, launch=launcher, notifier=notifier,
                          control_dir=self.control, session_root=self.root / "sessions",
                          pid=4242, model="test-model")

    def test_one_pass_runs_every_enabled_lane_and_the_record_reads_back(self):
        lanes = [{"name": "alpha", "board": "b/1", "role": "orchestrator"},
                 {"name": "beta", "board": "b/2"},
                 {"name": "gamma", "enabled": False}]
        launcher = _Launcher()
        supervisor = self._supervisor(launcher=launcher, lanes=lanes)

        document = supervisor.run_once(now=NOW)

        self.assertEqual(launcher.calls, ["alpha", "beta"])
        self.assertEqual(document["state"], "ran")
        self.assertEqual(document["supervisorPid"], 4242)
        self.assertEqual(document["updatedAt"], "2026-01-01T12:00:00Z")
        self.assertEqual(document["model"], "test-model")
        self.assertEqual(document["capacity"]["maxConcurrentLocalWorkers"], 3)
        self.assertEqual(document["lanes"]["alpha"]["state"], "ran")
        self.assertEqual(document["lanes"]["alpha"]["board"], "b/1")

        report = read_dispatcher_health(self.control / "lane-status.json")
        self.assertTrue(report["available"])
        self.assertEqual(report["supervisor"]["pid"], 4242)
        self.assertEqual(report["totals"]["lanes"], 2)
        self.assertEqual(report["totals"]["failing"], [])
        self.assertEqual([row["lane"] for row in report["lanes"]], ["alpha", "beta"])

    def test_one_pass_narrows_to_a_named_lane(self):
        lanes = [{"name": "alpha"}, {"name": "beta"}]
        launcher = _Launcher()
        supervisor = self._supervisor(launcher=launcher, lanes=lanes)

        document = supervisor.run_once(lane="beta", now=NOW)

        self.assertEqual(launcher.calls, ["beta"])
        self.assertEqual(list(document["lanes"]), ["beta"])

    def test_a_held_writer_lock_refuses_a_second_pass(self):
        launcher = _Launcher()
        supervisor = self._supervisor(launcher=launcher, lanes=[{"name": "alpha"}])
        self.control.mkdir(parents=True, exist_ok=True)
        held = acquire_flock(supervisor.lock_path)
        self.assertIsNotNone(held)
        try:
            document = supervisor.run_once(now=NOW)
        finally:
            release_flock(held)

        self.assertEqual(document["state"], "locked")
        self.assertEqual(document["lanes"], {})
        self.assertEqual(launcher.calls, [])
        self.assertFalse(supervisor.status_path.exists())

    def test_a_host_cap_defers_the_wake_instead_of_running_it(self):
        launcher = _Launcher()
        supervisor = self._supervisor(
            launcher=launcher, lanes=[{"name": "alpha"}],
            hostLimits={"maxConcurrentLocalWorkers": 2, "maxLocalWorkersPerLane": 1})

        document = supervisor.run_once(running_by_lane={"alpha": 1}, now=NOW)

        self.assertEqual(launcher.calls, [])
        row = document["lanes"]["alpha"]
        self.assertEqual(row["state"], "deferred")
        self.assertEqual(row["admission"]["code"], "lane-cap")
        self.assertIsNone(row["exitCode"])

    def test_a_disk_floor_defers_the_wake(self):
        launcher = _Launcher()
        supervisor = self._supervisor(
            launcher=launcher, lanes=[{"name": "alpha"}],
            hostLimits={"minFreeDiskGib": 10.0})

        document = supervisor.run_once(free_disk_gib=2.0, now=NOW)

        self.assertEqual(launcher.calls, [])
        self.assertEqual(document["lanes"]["alpha"]["admission"]["code"], "disk")

    def test_a_launch_that_raises_is_a_failed_wake_not_a_crash(self):
        launcher = _Launcher(raises=RuntimeError("boom"))
        supervisor = self._supervisor(launcher=launcher, lanes=[{"name": "alpha"}])

        document = supervisor.run_once(now=NOW)

        row = document["lanes"]["alpha"]
        self.assertEqual(row["state"], "failed")
        self.assertEqual(row["exitCode"], 1)
        self.assertIn("RuntimeError: boom", row["stderrTail"])


class SupervisorPauseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.control = self.root / "control"

    def tearDown(self):
        self._tmp.cleanup()

    def _supervisor(self, launcher, notifier, **cfg):
        config = {"lanes": [{"name": "alpha"}],
                  "budget": {"usd_per_hour": 3.0, "repeat_fail_limit": 3,
                             "mode": "enforce"}, **cfg}
        return Supervisor(config, launch=launcher, notifier=notifier,
                          control_dir=self.control, session_root=self.root / "sessions")

    def _observe_supervisor(self, launcher, notifier):
        """The same supervisor with ``CA-2``'s shipped ``observe`` default."""
        return self._supervisor(launcher, notifier, budget={"usd_per_hour": 3.0,
                                                            "repeat_fail_limit": 3})

    def test_the_shipped_observe_mode_logs_the_breach_and_keeps_running(self):
        failure = LaneRun(exit_code=1, stderr_tail="same failure 901")
        launcher = _Scripted(failure, failure, failure, LaneRun(exit_code=0))
        notifier = _Notifier()
        supervisor = self._observe_supervisor(launcher, notifier)

        document = None
        for _ in range(3):
            document = supervisor.run_once(now=NOW)

        row = document["lanes"]["alpha"]
        # The breaker ships in ``observe``: the same verdict is on the record
        # as ``would_have_paused``, the lane keeps its schedule, and the
        # operator is not paged for a pause that did not happen.
        self.assertEqual(row["state"], "failed")
        self.assertEqual(row["breaker"]["breaker_mode"], "observe")
        self.assertEqual(row["breaker"]["breaker_kind"], "repeat-failure")
        self.assertEqual(row["breaker"]["failure_streak"], 3)
        self.assertTrue(row["breaker"]["would_have_paused"])
        self.assertFalse(row["breaker"]["breached"])
        self.assertEqual(notifier.calls, [])
        self.assertEqual(launcher.calls, ["alpha", "alpha", "alpha"])

        # And it is not sticky: the fourth wake still launches.
        supervisor.run_once(now=NOW)
        self.assertEqual(launcher.calls, ["alpha", "alpha", "alpha", "alpha"])

    def test_three_identical_failures_pause_the_lane_and_alert_once_in_enforce(self):
        failure = LaneRun(exit_code=1, stderr_tail="same failure 901")
        launcher = _Scripted(failure, failure, failure, LaneRun(exit_code=0))
        notifier = _Notifier()
        supervisor = self._supervisor(launcher, notifier)

        first = supervisor.run_once(now=NOW)
        second = supervisor.run_once(now=NOW)
        third = supervisor.run_once(now=NOW)

        self.assertEqual(first["lanes"]["alpha"]["state"], "failed")
        self.assertEqual(first["lanes"]["alpha"]["breaker"]["failure_streak"], 1)
        self.assertEqual(second["lanes"]["alpha"]["breaker"]["failure_streak"], 2)
        self.assertEqual(third["lanes"]["alpha"]["state"], "paused")
        self.assertEqual(third["lanes"]["alpha"]["breaker"]["breaker_kind"], "repeat-failure")
        self.assertEqual(len(notifier.calls), 1)
        self.assertEqual(notifier.calls[0]["severity"], "urgent")
        self.assertTrue(notifier.calls[0]["operation_id"].startswith("breaker:alpha:"))

        # The pause holds: a fourth pass launches nothing and alerts nothing more.
        fourth = supervisor.run_once(now=NOW)
        self.assertEqual(fourth["lanes"]["alpha"]["state"], "paused")
        self.assertEqual(launcher.calls, ["alpha", "alpha", "alpha"])
        self.assertEqual(len(notifier.calls), 1)

        # Resuming clears the pause; a clean wake resets the streak to zero.
        resumed = supervisor.run_once(resume=True, now=NOW)
        self.assertEqual(launcher.calls, ["alpha", "alpha", "alpha", "alpha"])
        self.assertEqual(resumed["lanes"]["alpha"]["state"], "ran")
        self.assertEqual(resumed["lanes"]["alpha"]["breaker"]["failure_streak"], 0)

    def test_an_hourly_budget_breach_pauses_the_lane(self):
        launcher = _Launcher()
        notifier = _Notifier()
        supervisor = self._supervisor(launcher, notifier)

        def run(config):
            session = _session(supervisor.breaker.session_dir(config.name),
                               name="s.jsonl", usd=4.5, moment=NOW)
            return LaneRun(exit_code=0, session_path=str(session))

        supervisor.launch = run
        document = supervisor.run_once(now=NOW)

        row = document["lanes"]["alpha"]
        self.assertEqual(row["state"], "paused")
        self.assertEqual(row["breaker"]["breaker_kind"], "budget")
        self.assertEqual(row["cost"]["total"], 4.5)
        self.assertEqual(len(notifier.calls), 1)


class SupervisorMidTickTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.control = self.root / "control"
        self.sessions = self.root / "sessions"
        self.status = self.control / "lane-status.json"

    def tearDown(self):
        self._tmp.cleanup()

    def test_the_running_row_carries_the_previous_spend_forward(self):
        supervisor = Supervisor({"lanes": [{"name": "alpha"}]},
                                launch=None, control_dir=self.control,
                                session_root=self.sessions)
        session = _session(self.sessions / "alpha", name="s.jsonl", usd=0.4,
                           moment=NOW - timedelta(minutes=1))
        supervisor.launch = lambda config: LaneRun(exit_code=0, session_path=str(session))
        supervisor.run_once(now=NOW)
        self.assertEqual(json.loads(self.status.read_text())["lanes"]["alpha"]["cost"]["total"], 0.4)

        seen: dict = {}

        def observe(config):
            seen.update(json.loads(self.status.read_text())["lanes"][config.name])
            return LaneRun(exit_code=0, session_path=str(session))

        supervisor.launch = observe
        document = supervisor.run_once(now=NOW)

        self.assertEqual(seen["state"], "running")            # published mid-tick
        self.assertEqual(seen["cost"]["total"], 0.4)          # spend carried, not zeroed
        self.assertEqual(document["state"], "ran")
        self.assertEqual(document["lanes"]["alpha"]["cost"]["total"], 0.4)

    def test_the_metrics_contract_survives_a_breaker_pause(self):
        supervisor = Supervisor(
            {"lanes": [{"name": "alpha"}],
             "budget": {"repeat_fail_limit": 1, "mode": "enforce"}},
            launch=_Launcher(LaneRun(exit_code=2, stderr_tail="fatal")),
            control_dir=self.control, session_root=self.sessions)

        supervisor.run_once(now=NOW)

        report = read_dispatcher_health(self.status)
        self.assertEqual(report["totals"]["failing"], ["alpha"])   # M4 reads red
        self.assertEqual(report["lanes"][0]["exit_code"], 2)


if __name__ == "__main__":
    unittest.main()
