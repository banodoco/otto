"""RS4 F6: one weekly calendar, replayed through the live ``ControllerService``.

The RS4 round-1 report (Finding 6) calls the mandatory weekly replay proof
absent: due-slot arithmetic and packaging cadence were covered, but nothing
drove a weekly occurrence through the production service and the named weekly
declaration was never compared with its conventional numeric cron.

The fence's uniqueness is ``(schedule_id, canonical_UTC_slot)``, so a weekly
occurrence that resolves to the wrong weekday moves every launch and a repaired
calendar can silently re-launch a spent slot. These tests drive a multi-week
window through the real service — frozen handoff, initial replay, restart, a
second holder's takeover and a repeated replay — and count launches by canonical
key, with an independent ``once`` and a deferred one-shot in the same exercise.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from otto.controller.cas import FenceConflict
from otto.controller.fence import GitCasScheduleFence
from otto.controller.runner import (
    ControllerRunner,
    ScheduleSpec,
    ShellLauncher,
    _iso,
    pulse_command,
)
from otto.controller.service import ControllerService

#: Three consecutive Mondays at 09:30Z: the multi-week window the replay covers.
MONDAYS = ("2026-01-05T09:30:00Z", "2026-01-12T09:30:00Z", "2026-01-19T09:30:00Z")
#: The Sundays a Monday-first reader would wrongly select for the same window.
SUNDAYS = ("2026-01-04T09:30:00Z", "2026-01-11T09:30:00Z", "2026-01-18T09:30:00Z")
#: Frozen handoff cut line: before the first Monday, so week 1 is genuine debt.
FREEZE = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
CUT = _iso(FREEZE)


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def handoff(**changes):
    return {"frozen_at": CUT, "adopted": [], "held_hosts": [], "owed": [], **changes}


def row(sid, target, *, kind, schedule, **changes):
    return {"id": sid, "kind": kind, "schedule": schedule,
            "command": f"python -m deploy.aws.controller.tick --host={target}", **changes}


class Clock:
    def __init__(self, now=FREEZE):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


class MemoryRef:
    """In-memory transport for the real fence, as ``test_service`` uses."""

    def __init__(self):
        self.sha = None
        self.blobs = {}

    def read_tree(self):
        return self.sha, self.blobs

    def write_tree(self, blobs, *, expected, message):
        if expected != self.sha:
            raise FenceConflict("stale ref")
        self.sha = (self.sha or 0) + 1
        self.blobs = blobs
        return self.sha

    def read(self):
        return self.sha, json.loads(self.blobs.get("schedule.json", '{"slots": {}}'))

    def compare_and_swap(self, document, *, expected):
        return self.write_tree({"schedule.json": json.dumps(document)}, expected=expected, message="")

    def close(self):
        self.blobs = dict(self.blobs)


class WeeklyCalendarTest(unittest.TestCase):
    """The agreed weekly calendar: named and conventional numeric select one day."""

    def due(self, spec, since, until):
        return ScheduleSpec.from_mapping(spec).due_slots(_at(since), _at(until))

    def test_a_named_weekly_declaration_matches_its_numeric_cron_across_a_month(self):
        named = self.due({"id": "w", "kind": "weekly", "schedule": "mon 09:30"},
                         "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")
        numeric = self.due({"id": "c", "kind": "cron", "schedule": "30 9 * * 1"},
                           "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")
        self.assertEqual(list(MONDAYS) + ["2026-01-26T09:30:00Z"], named)
        self.assertEqual(named, numeric)

    def test_zero_and_seven_both_select_sunday_never_monday(self):
        # Conventional five-field cron: Sunday is 0 or 7, Monday is 1. A
        # Monday-first mapping would make ``0`` select Monday and shift every slot.
        for field in ("0", "7", "sun"):
            with self.subTest(field=field):
                slots = self.due({"id": "c", "kind": "cron", "schedule": f"30 9 * * {field}"},
                                 "2026-01-01T00:00:00Z", "2026-01-20T00:00:00Z")
                self.assertEqual(["2026-01-04T09:30:00Z", "2026-01-11T09:30:00Z",
                                  "2026-01-18T09:30:00Z"], slots)

    def test_a_monday_weekly_declaration_never_fires_on_a_sunday(self):
        slots = self.due({"id": "w", "kind": "weekly", "schedule": "mon 09:30"},
                         "2026-01-01T00:00:00Z", "2026-01-20T00:00:00Z")
        self.assertEqual(list(MONDAYS), slots)
        self.assertTrue(set(slots).isdisjoint(SUNDAYS))


class WeeklyReplayCase(unittest.TestCase):
    """Fake time, real in-memory fences, one control ref — as ``ServiceCase``."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.clock = Clock()
        self.control = MemoryRef()
        self.fences = {}
        self.launched = []
        self.deferred = set()

    @property
    def state(self):
        return json.loads(self.control.blobs["control.json"])

    def launch(self, spec, key, intent):
        # A one-shot that proves no-launch on its first attempt, then completes.
        if spec.schedule_id == "d" and spec.schedule_id not in self.deferred:
            self.deferred.add(spec.schedule_id)
            return {"status": "deferred", "returncode": 75}
        self.launched.append(key.name)
        return {"status": "ok", "returncode": 0, "woke": spec.adapter == "tick"}

    def service(self, rows, *, holder="host-a", seed=None):
        for item in rows:
            self.fences.setdefault(
                item["id"], GitCasScheduleFence("local", item["id"], cas=MemoryRef(), clock=self.clock))
        store = SimpleNamespace(remote="local", fence_for=self.fences.__getitem__)
        launcher = ShellLauncher(host_lock=self.root / "host.lock", receipts_dir=self.root / "receipts",
                                 clock=self.clock, max_in_flight=4)
        runner = ControllerRunner(rows, store, mode="live", holder=holder, clock=self.clock,
                                  pulse_cmd=pulse_command("/dispatch"), ledger=self.root / "ledger",
                                  launcher=launcher, launch=self.launch)
        runner.bind_pulse_runner(lambda argv: {"ok": True})
        service = ControllerService(runner, seed or handoff(), adapter=lambda *args: {})
        service.control = self.control
        self.addCleanup(service.close)
        return service

    def pass_at(self, service, moment):
        """One live pass at ``moment``, joined, plus the collecting pass after it."""
        self.clock.now = _at(moment)
        service.tick()
        self._join(service)
        service.tick()
        self._join(service)

    @staticmethod
    def _join(service):
        for future in [*service.jobs.values(), *service.hooks.values()]:
            future.result(timeout=5)


class LiveWeeklyReplayTest(WeeklyReplayCase):
    #: One row per host, so the pass admits each on the week it falls due rather
    #: than deferring to the host-exclusion rule.
    EXPECTED = {"w@" + MONDAYS[0], "w@" + MONDAYS[1], "w@" + MONDAYS[2],
                "o@2026-01-07T12:00:00Z", "d@2026-01-06T08:00:00Z"}

    def rows(self):
        return [row("w", "h1", kind="weekly", schedule="mon 09:30"),
                row("o", "h2", kind="once", schedule="2026-01-07T12:00:00Z"),
                row("d", "h3", kind="once", schedule="2026-01-06T08:00:00Z")]

    def weeks(self, service):
        for monday in MONDAYS:
            self.pass_at(service, monday.replace("09:30", "10:00"))

    def test_the_live_service_covers_the_multiple_week_window_exactly_once(self):
        service = self.service(self.rows())
        self.weeks(service)
        # The weekly fired on each of its three Mondays, the independent ``once``
        # once and the deferred one-shot once — and no canonical key twice.
        self.assertEqual(self.EXPECTED, set(self.launched))
        self.assertEqual(len(self.launched), len(set(self.launched)))
        self.assertTrue(set(self.launched).isdisjoint("w@" + sunday for sunday in SUNDAYS))

    def test_a_restart_and_a_second_holder_never_relaunch_a_spent_slot(self):
        service = self.service(self.rows())
        self.weeks(service)
        spent = list(self.launched)
        self.assertEqual(self.EXPECTED, set(spent))
        service.close()

        # Restart on the same control ref: the watermark and spent slots stand.
        resumed = self.service(self.rows())
        self.weeks(resumed)
        self.assertEqual(spent, self.launched, "a restart re-launched a spent slot")
        resumed.close()

        # A second holder, a week later, past the first lease: only the new
        # Monday is due; every earlier canonical key stays spent.
        self.clock.advance(8 * 24 * 60 * 60)
        takeover = self.service(self.rows(), holder="host-b")
        self.pass_at(takeover, "2026-01-26T10:00:00Z")
        self.assertEqual({"w@2026-01-26T09:30:00Z"}, set(self.launched) - set(spent))
        self.assertEqual(len(self.launched), len(set(self.launched)))

    def test_a_repeated_replay_of_a_covered_window_launches_nothing_new(self):
        service = self.service(self.rows())
        self.weeks(service)
        after_first = list(self.launched)
        self.assertEqual(self.EXPECTED, set(after_first))
        # Re-covering the same three weeks from the same state is silent.
        self.weeks(service)
        self.assertEqual(after_first, self.launched)


if __name__ == "__main__":
    unittest.main()
