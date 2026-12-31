"""One weekday dialect for every cron reader: standard cron, ``0``/``7`` Sunday and ``1`` Monday.

The packaged Monday synthesis row is ``10 0 * * 1``. The controller once read that ``1`` as
Tuesday (Python's ``weekday()`` numbers from Monday), so the row's slot, the interval the
installer derived from it and the schedule-collision check each carried their own idea of
the day. These tests read the same expressions through every reader.
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.controller.cas import ControllerRefused  # noqa: E402
from otto.controller.runner import ScheduleSpec  # noqa: E402
from otto.core.cron_weekdays import cron_weekdays  # noqa: E402
from otto.runtime.schedules import check_staggered_schedules  # noqa: E402

#: Wednesday 30 December 2026; the next Monday is 4 January 2027, the next Sunday the 3rd.
WED = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
MONDAY, SUNDAY, TUESDAY, SATURDAY = ("2027-01-04", "2027-01-03", "2027-01-05", "2027-01-02")
MON, TUE, WED_, THU, FRI, SAT, SUN = range(7)      # Python weekdays


def first_slot(kind, schedule):
    spec = ScheduleSpec(schedule_id="row", kind=kind, schedule=schedule)
    slot = next(iter(spec.iter_slots(WED, datetime(2027, 1, 20, tzinfo=timezone.utc))))
    return datetime.strptime(slot, "%Y-%m-%dT%H:%M:%SZ")


class CronWeekdayField(unittest.TestCase):
    def test_numbers_and_names_are_standard_cron_read_as_python_weekdays(self):
        self.assertEqual(cron_weekdays("1"), {MON})
        self.assertEqual(cron_weekdays("2"), {TUE})
        self.assertEqual(cron_weekdays("6"), {SAT})
        self.assertEqual(cron_weekdays("0"), {SUN})
        self.assertEqual(cron_weekdays("7"), {SUN})
        self.assertEqual(cron_weekdays("Mon, SUNDAY"), {MON, SUN})
        self.assertEqual(cron_weekdays("*"), set(range(7)))

    def test_ranges_and_steps_keep_the_same_numbering(self):
        self.assertEqual(cron_weekdays("1-5"), {MON, TUE, WED_, THU, FRI})
        self.assertEqual(cron_weekdays("mon-fri"), cron_weekdays("1-5"))
        self.assertEqual(cron_weekdays("5-7"), {FRI, SAT, SUN})
        self.assertEqual(cron_weekdays("0-7"), set(range(7)))
        self.assertEqual(cron_weekdays("*/2"), {SUN, TUE, THU, SAT})
        self.assertEqual(cron_weekdays("1-5/2"), {MON, WED_, FRI})

    def test_an_unreadable_field_is_refused_never_a_day(self):
        for field in ("8", "x", "", "fri-mon", "*/0", "*/x", "1-", "mo"):
            with self.assertRaises(ValueError, msg=field):
                cron_weekdays(field)


class ControllerSlots(unittest.TestCase):
    def test_the_packaged_monday_row_fires_on_monday_not_tuesday(self):
        slot = first_slot("cron", "10 0 * * 1")
        self.assertEqual((slot.strftime("%Y-%m-%d %H:%M"), slot.weekday()), (f"{MONDAY} 00:10", MON))

    def test_zero_and_seven_fire_on_sunday(self):
        for field in ("0", "7", "sun"):
            self.assertEqual(first_slot("cron", f"10 0 * * {field}").strftime("%Y-%m-%d"), SUNDAY, field)

    def test_every_number_is_its_own_day(self):
        days = {"1": MONDAY, "2": TUESDAY, "6": SATURDAY}
        for field, date in days.items():
            self.assertEqual(first_slot("cron", f"10 0 * * {field}").strftime("%Y-%m-%d"), date, field)
        self.assertEqual(first_slot("cron", "10 0 * * 1-5").strftime("%Y-%m-%d"), "2026-12-31")

    def test_a_weekly_declaration_names_the_same_day_as_its_cron(self):
        for word, field, date in (("mon", "1", MONDAY), ("sun", "0", SUNDAY), ("sat", "6", SATURDAY),
                                  ("tue", "2", TUESDAY)):
            weekly = first_slot("weekly", f"{word} 09:30")
            self.assertEqual((weekly.strftime("%Y-%m-%d"), weekly.hour, weekly.minute), (date, 9, 30), word)
            self.assertEqual(weekly, first_slot("cron", f"30 9 * * {field}"), word)

    def test_a_bad_weekday_field_is_a_refusal(self):
        with self.assertRaises(ControllerRefused):
            first_slot("cron", "10 0 * * 8")


class CollisionAudit(unittest.TestCase):
    @staticmethod
    def collides(left, right):
        rows = [{"id": "a", "kind": "cron", "schedule": f"10 0 * * {left}"},
                {"id": "b", "kind": "cron", "schedule": f"10 0 * * {right}"}]
        return bool(check_staggered_schedules(rows))

    def test_the_audit_reads_the_days_the_controller_fires(self):
        self.assertTrue(self.collides("1", "mon"))
        self.assertFalse(self.collides("1", "tue"))
        self.assertTrue(self.collides("0", "7"))
        self.assertTrue(self.collides("0", "sun"))
        self.assertFalse(self.collides("1", "0"))
        self.assertTrue(self.collides("1-5", "5"))
        self.assertFalse(self.collides("1-5", "6,0"))

    def test_an_unreadable_weekday_is_an_invalid_schedule_finding(self):
        findings = check_staggered_schedules([{"id": "a", "kind": "cron", "schedule": "10 0 * * 9"}])
        self.assertEqual([f["code"] for f in findings], ["INVALID_SCHEDULE"])


if __name__ == "__main__":
    unittest.main()
