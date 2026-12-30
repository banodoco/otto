"""P4-6b focused proof: the unit is **generated from the declared schedule**.

The card's packaging criterion is that the installed surface is a function of
what the host declared — ``systemd``/``launchd`` units carry no machine cadence
binding committed in git. This module proves that property the only way it can be
proved: two different declared schedules render two different cadences, the
rendered cadence equals the leaf's own derivation, and the derived tick is never
coarser than any declared schedule (a coarser tick is the missed-slot bug).

Nothing here reads the host: the installer is rendered with ``--print`` and the
derivation is exercised in-process. A ``systemd-analyze`` parse check runs only
where that tool exists.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.controller.cadence import (  # noqa: E402
    DEFAULT_TICK_SECONDS,
    REPRESENTABLE_TICKS,
    on_calendar,
    schedule_period_seconds,
    tick_for,
)
from otto.controller.runner import ScheduleSpec, load_schedules  # noqa: E402

INSTALL = _REPO_ROOT / "otto" / "controller" / "deploy" / "install.sh"


def _spec(**row) -> ScheduleSpec:
    return ScheduleSpec.from_mapping(row)


def _document(tmp: Path, *rows: dict) -> Path:
    path = tmp / "controller-schedules.json"
    path.write_text(json.dumps({"schema": 1, "schedules": list(rows)}), encoding="utf-8")
    return path


class CadenceDerivationTest(unittest.TestCase):
    """The tick is read off the declaration, per kind, and clamped provably."""

    def test_an_interval_declaration_sets_its_own_period(self):
        self.assertEqual(1800, schedule_period_seconds(_spec(id="a", kind="interval", schedule="30m")))
        self.assertEqual(300, tick_for([_spec(id="a", kind="interval", schedule="5m")]).seconds)

    def test_a_cron_declaration_sets_the_gap_between_its_matches(self):
        self.assertEqual(86400, schedule_period_seconds(
            _spec(id="a", kind="cron", schedule="0 9 * * *")))
        self.assertEqual(1800, schedule_period_seconds(
            _spec(id="a", kind="cron", schedule="0,30 9 * * *")))

    def test_a_weekly_declaration_is_a_seven_day_period(self):
        self.assertEqual(7 * 86400, schedule_period_seconds(
            _spec(id="a", kind="weekly", schedule="mon 09:30")))

    def test_a_once_declaration_constrains_nothing(self):
        self.assertIsNone(schedule_period_seconds(
            _spec(id="a", kind="once", schedule="2026-03-01T00:00:00Z")))

    def test_a_disabled_declaration_constrains_nothing(self):
        self.assertIsNone(schedule_period_seconds(
            _spec(id="a", kind="interval", schedule="1m", enabled=False)))

    def test_staggered_board_polls_require_minute_resolution(self):
        specs = [_spec(id=f"poll-{offset}", kind="cron", schedule=f"{offset}-59/5 * * * *")
                 for offset in range(5)]
        self.assertEqual(60, tick_for(specs).seconds)

    def test_the_finest_declaration_wins(self):
        tick = tick_for([
            _spec(id="hourly", kind="cron", schedule="0 * * * *"),
            _spec(id="every-five", kind="interval", schedule="5m"),
        ])
        self.assertEqual(300, tick.seconds)
        self.assertEqual("*:0/5", tick.on_calendar)

    def test_the_tick_is_never_coarser_than_any_declared_period(self):
        specs = [
            _spec(id="15m", kind="interval", schedule="15m"),
            _spec(id="45m", kind="interval", schedule="45m"),
            _spec(id="nine-ish", kind="cron", schedule="0,30 9 * * *"),
            _spec(id="weekly", kind="weekly", schedule="mon 09:30"),
        ]
        tick = tick_for(specs)
        for spec in specs:
            period = schedule_period_seconds(spec)
            self.assertIsNotNone(period)
            self.assertLessEqual(tick.seconds, period,
                                 f"{spec.schedule_id}: tick is coarser than the declaration")

    def test_a_declaration_that_names_no_schedule_keeps_todays_timer(self):
        self.assertEqual(DEFAULT_TICK_SECONDS, tick_for([]).seconds)
        self.assertEqual(DEFAULT_TICK_SECONDS, tick_for([
            _spec(id="off", kind="interval", schedule="1m", enabled=False)]).seconds)

    def test_a_declaration_between_two_representable_ticks_rounds_down(self):
        # A 45-minute declaration rounds down to a cadence systemd can hold, so
        # the rendered unit is never an interval the supervisor cannot keep.
        tick = tick_for([_spec(id="a", kind="interval", schedule="45m")])
        self.assertEqual(1800, tick.seconds)
        self.assertEqual("*:0/30", tick.on_calendar)

    @unittest.skipUnless(shutil.which("systemd-analyze"), "systemd-analyze is not installed")
    def test_the_rendered_expressions_parse_and_keep_their_cadence(self):
        for seconds in REPRESENTABLE_TICKS:
            result = subprocess.run(["systemd-analyze", "calendar", on_calendar(seconds)],
                                    capture_output=True, text=True)
            self.assertEqual(0, result.returncode,
                             f"{on_calendar(seconds)} did not parse: {result.stderr}")


class GeneratedUnitTest(unittest.TestCase):
    """``install.sh`` renders the cadence the declaration needs — and no other."""

    def _render(self, platform: str, *extra: str) -> str:
        result = subprocess.run(
            ["bash", str(INSTALL), "--print", "--platform", platform, *extra],
            capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        return result.stdout

    def test_linux_timer_is_generated_from_the_declared_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _document(Path(tmp),
                            {"id": "quarter-hourly", "kind": "interval", "schedule": "15m"})
            rendered = self._render("linux", "--schedules", str(doc))
        self.assertIn("OnCalendar=*:0/15\n", rendered)
        self.assertIn("--window-seconds 900", rendered)

    def test_macos_interval_is_generated_from_the_declared_schedule(self):
        import plistlib

        with tempfile.TemporaryDirectory() as tmp:
            doc = _document(Path(tmp),
                            {"id": "quarter-hourly", "kind": "interval", "schedule": "15m"})
            rendered = self._render("darwin", "--schedules", str(doc))
        plist = plistlib.loads(rendered.split("# === ", 1)[1].split(" ===\n", 1)[1].encode())
        self.assertEqual(900, plist["StartInterval"])

    def test_two_declarations_render_two_different_cadences(self):
        # The proof of *generation*: the unit is a function of the declaration,
        # not a constant the installer happens to contain.
        with tempfile.TemporaryDirectory() as tmp:
            five = _document(Path(tmp), {"id": "five", "kind": "interval", "schedule": "5m"})
            five_render = self._render("linux", "--schedules", str(five))
        with tempfile.TemporaryDirectory() as tmp:
            twenty = _document(Path(tmp), {"id": "twenty", "kind": "interval", "schedule": "20m"})
            twenty_render = self._render("linux", "--schedules", str(twenty))
        self.assertIn("OnCalendar=*:0/5\n", five_render)
        self.assertIn("OnCalendar=*:0/20\n", twenty_render)
        self.assertNotEqual(five_render, twenty_render)

    def test_the_rendered_unit_equals_the_leaf_derivation(self):
        # One home for the rule: the installer binds exactly what the leaf computes
        # for the same document, so the two can never drift apart.
        rows = [{"id": "hours", "kind": "cron", "schedule": "0 */6 * * *"},
                {"id": "quarter", "kind": "interval", "schedule": "15m"}]
        with tempfile.TemporaryDirectory() as tmp:
            doc = _document(Path(tmp), *rows)
            expected = tick_for(load_schedules(doc))
            rendered = self._render("linux", "--schedules", str(doc))
        self.assertIn(f"OnCalendar={expected.on_calendar}\n", rendered)
        self.assertIn(f"--window-seconds {expected.seconds}", rendered)

    def test_a_host_that_declares_nothing_keeps_the_default_timer(self):
        with tempfile.TemporaryDirectory() as tmp:
            absent = Path(tmp) / "no-such-schedules.json"
            result = subprocess.run(
                ["bash", str(INSTALL), "--print", "--platform", "linux",
                 "--schedules", str(absent)], capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("OnCalendar=*:0/5\n", result.stdout)
        self.assertIn("no declared schedule", result.stderr)

    def test_an_operator_may_pin_the_cadence_explicitly(self):
        pinned = self._render("linux", "--cadence", "*:0/10", "--interval", "600")
        self.assertIn("OnCalendar=*:0/10\n", pinned)
        self.assertIn("--window-seconds 600", pinned)

    def test_half_a_pinned_cadence_is_refused_rather_than_guessed(self):
        result = subprocess.run(
            ["bash", str(INSTALL), "--print", "--platform", "linux", "--cadence", "*:0/10"],
            capture_output=True, text=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("--interval", result.stderr)


class WindowsTileTheDeclaredSlotsTest(unittest.TestCase):
    """A replay window equal to the generated tick sees every declared slot once."""

    WINDOWS = 8

    def _windows(self, seconds: int, count: int) -> list[tuple[datetime, datetime]]:
        from datetime import timedelta

        origin = datetime(2026, 1, 1, tzinfo=timezone.utc)
        return [(origin + timedelta(seconds=seconds * i),
                 origin + timedelta(seconds=seconds * (i + 1))) for i in range(count)]

    def test_every_declared_slot_falls_in_exactly_one_window(self):
        from datetime import datetime

        spec = _spec(id="five", kind="interval", schedule="5m")
        tick = tick_for([spec])
        windows = self._windows(tick.seconds, self.WINDOWS)
        horizon_end = windows[-1][1]
        slots = spec.due_slots(windows[0][0], horizon_end)
        self.assertTrue(slots)
        for slot in slots:
            moment = datetime.strptime(slot, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            hits = [w for w in windows if w[0] < moment <= w[1]]
            self.assertEqual(1, len(hits), f"{slot} fell in {len(hits)} windows")

    def test_a_declared_slot_is_never_later_than_one_tick(self):
        # The property the tick exists for: a declared occurrence is evaluated
        # within one wake-up, never skipped because the timer was too coarse.
        for declared in ("5m", "15m", "30m", "9h"):
            spec = _spec(id=declared, kind="interval", schedule=declared)
            tick = tick_for([spec])
            self.assertLessEqual(tick.seconds, schedule_period_seconds(spec), declared)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
