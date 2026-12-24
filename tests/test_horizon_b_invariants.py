"""Horizon B invariants: schedule audits, host pre-flight, reconciliation, shadow safety."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from otto.controller.cas import ControllerRefused
from otto.controller.fence import (
    COMPLETED,
    DEFERRED_NO_LAUNCH,
    GitCasScheduleFence,
    ScheduleSlotKey,
)
from otto.controller.runner import ControllerRunner
from otto.controller.shadow import ShadowLedger
from otto.runtime.launch import evaluate_host_preflight
from otto.runtime.schedules import (
    check_merged_plans_scheduled,
    check_scheduled_host_health,
    check_staggered_schedules,
)


def cron(name, expression, **extra):
    return {"id": name, "kind": "cron", "schedule": expression, **extra}


class ScheduleAuditTest(unittest.TestCase):
    def test_a_shared_firing_minute_is_a_collision(self):
        findings = check_staggered_schedules([cron("a", "30 */3 * * *"), cron("b", "0,30 6 * * *")])
        self.assertEqual([(["a", "b"], [30], [6])],
                         [(f["schedules"], f["minutes"], f["hours"]) for f in findings])

    def test_staggered_disabled_other_controller_and_disjoint_dates_pass(self):
        self.assertEqual([], check_staggered_schedules([
            cron("a", "0 * * * *"),
            cron("b", "7 * * * *"),
            cron("off", "0 * * * *", enabled=False),
            cron("elsewhere", "0 * * * *", controller="other"),
        ]))
        self.assertEqual([], check_staggered_schedules(
            [cron("jan", "0 0 * 1 *"), cron("feb", "0 0 * 2 *")]))
        self.assertEqual([], check_staggered_schedules(
            [cron("never", "0 0 31 2 *"), cron("daily", "0 0 * * *")]))

    def test_an_unreadable_cron_is_reported_not_passed(self):
        findings = check_staggered_schedules([cron("bad", "61 * * * *")])
        self.assertEqual(["INVALID_SCHEDULE"], [f["code"] for f in findings])

    def test_scheduled_hosts_must_be_running_and_leased(self):
        schedules = [{"id": h, "host": h} for h in
                     ("stopped", "expiring", "fresh", "unseen", "unleased", "dying")]
        schedules += [{"id": "off", "host": "stopped", "enabled": False}, {"id": "hostless"}]
        up = {"state": "running"}
        findings = check_scheduled_host_health(schedules, {
            "stopped": {"state": "stopped"},
            "expiring": {**up, "lease_minutes_remaining": 179},
            "fresh": {**up, "lease_minutes_remaining": 180},
            "unleased": up,
            "dying": {"state": "shutting-down"},
        })
        self.assertEqual({"stopped": "HOST_STOPPED", "expiring": "LEASE_EXPIRING",
                          "unseen": "HOST_UNKNOWN", "unleased": "LEASE_UNKNOWN",
                          "dying": "HOST_NOT_RUNNING"},
                         {f["host"]: f["code"] for f in findings})

    def test_a_merged_plan_needs_a_schedule_or_a_park_record(self):
        findings = check_merged_plans_scheduled(
            ["scheduled", "parked", "orphan", "disabled-only"],
            [{"id": "s", "plan": "scheduled"},
             {"id": "d", "plan": "disabled-only", "enabled": False}],
            {"parked": "waiting on the board"})
        self.assertEqual(["orphan", "disabled-only"], [f["plan"] for f in findings])


class HostPreflightTest(unittest.TestCase):
    OK = '{"status": "ok"}'
    # The installer's own record shape.
    LINE = ("{} uid=1000 user=ubuntu stage={} time=2026-12-24T00:00:00Z "
            "profile=codex attempt=a1 exit={} revision=abc123\n")

    def test_admits_the_installer_record_and_both_status_forms(self):
        for marker in (self.LINE.format("ready", "verification", 0),
                       "status=ok stage=done exit=0 rev=abc123\n", self.OK):
            with self.subTest(marker=marker):
                self.assertTrue(evaluate_host_preflight(5120, marker).admitted)

    def test_refuses_an_unproven_host(self):
        cases = [
            (5119, self.OK, "LOW_DISK"),
            (None, self.OK, "LOW_DISK"),
            (9000, self.LINE.format("failed", "skills", 1), "SETUP_MARKER_FAILED"),
            (9000, self.LINE.format("running", "product", "-"), "SETUP_MARKER_FAILED"),
            (9000, "status=ok exit=1", "SETUP_MARKER_FAILED"),
            (9000, '{"status": "failed"}', "SETUP_MARKER_FAILED"),
            (9000, '{"status": "ok", "exit": 2}', "SETUP_MARKER_FAILED"),
            (9000, "{truncat", "SETUP_MARKER_UNPARSEABLE"),
            (9000, "stage=skills exit=0", "SETUP_MARKER_UNPARSEABLE"),
            (9000, None, "SETUP_MARKER_UNPARSEABLE"),
            (9000, '["ok"]', "SETUP_MARKER_UNPARSEABLE"),
        ]
        for disk, marker, reason in cases:
            with self.subTest(disk=disk, marker=marker):
                verdict = evaluate_host_preflight(disk, marker)
                self.assertEqual((False, reason), (verdict.admitted, verdict.reason))


HOLDER = "host-a"
SINCE = "2026-01-01T00:00:00Z"
NOW = "2026-01-01T03:30:00Z"  # an hourly interval is due at 01:00, 02:00 and 03:00


def slot(hour):
    return f"2026-01-01T{hour:02d}:00:00Z"


class ControllerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.remote = self.root / "remote.git"
        subprocess.run(["git", "init", "--bare", "--quiet", str(self.remote)], check=True)
        self.launched: list[str] = []
        self.returncode = 0

    def fence(self):
        clock = lambda: datetime(2026, 1, 1, 3, 30, tzinfo=timezone.utc)
        fence = GitCasScheduleFence(str(self.remote), "tick", clock=clock)
        self.addCleanup(fence.close)
        return fence

    def runner(self, mode="live", schedules=None):
        def launch(spec, key, intent_id):
            self.launched.append(key.canonical_utc_slot)
            return {"status": "ok", "returncode": self.returncode}

        runner = ControllerRunner(
            schedules or [{"id": "tick", "kind": "interval", "schedule": "1h"}],
            fence=self.fence(), mode=mode, holder=HOLDER, launch=launch,
            ledger=ShadowLedger(self.root / "ledger.jsonl"))
        runner.bind_pulse_runner(lambda argv: {"ok": True})
        return runner


class ReconciliationTest(ControllerCase):
    def test_claimed_and_live_slots_are_left_alone_across_restarts(self):
        fence = self.fence()
        owner = fence.claim_ownership(HOLDER, ttl_s=900)
        fence.reserve_slot(ScheduleSlotKey("tick", slot(1)), HOLDER, owner.generation, "in-flight")

        self.runner().reconcile_unclaimed_slots(SINCE, NOW, live_jobs=[f"tick@{slot(2)}"])
        self.assertEqual([slot(3)], self.launched)

        # A restart sees the completed slot as claimed; nothing launches twice.
        self.assertEqual([], self.runner().reconcile_unclaimed_slots(
            SINCE, NOW, live_jobs=[f"tick@{slot(2)}"]))
        self.assertEqual([slot(3)], self.launched)

    def test_a_deferred_slot_gets_one_retry_per_cycle(self):
        self.returncode = 75
        duplicated = [{"id": "tick", "kind": "once", "schedule": slot(1)}] * 2
        runner = self.runner(schedules=duplicated)
        key = ScheduleSlotKey("tick", slot(1))
        for cycle in (1, 2):
            runner.reconcile_unclaimed_slots(SINCE, NOW)
            self.assertEqual(cycle, len(self.launched))
        self.assertEqual(DEFERRED_NO_LAUNCH, self.fence().reservation(key).state)

        self.returncode = 0
        runner.reconcile_unclaimed_slots(SINCE, NOW)
        self.assertEqual(COMPLETED, self.fence().reservation(key).state)

    def test_a_long_outage_is_capped_newest_first(self):
        self.runner().reconcile_unclaimed_slots(SINCE, NOW, max_slots=2)
        self.assertEqual([slot(3), slot(2)], self.launched)


class ShadowZeroMutationTest(ControllerCase):
    def test_shadow_pushes_no_ref_and_launches_nothing(self):
        runner = self.runner(mode="shadow")
        reconciled = runner.reconcile_unclaimed_slots(SINCE, NOW)
        passed = runner.run_once(NOW, since=SINCE)
        self.assertEqual(["reserve"] * 6, [d.action for d in reconciled + passed])
        self.assertEqual([], self.launched)
        refs = subprocess.run(["git", "for-each-ref"], cwd=self.remote, check=True,
                              capture_output=True, text=True).stdout
        self.assertEqual("", refs)

    def test_a_shadow_runner_cannot_reach_a_fence_writer(self):
        fence = self.runner(mode="shadow").fence
        for writer in ("claim_ownership", "reserve_slot", "record_dispatch",
                       "record_outcome", "mark_ambiguous", "cas"):
            with self.subTest(writer=writer), self.assertRaises(ControllerRefused):
                getattr(fence, writer)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
