"""Use a fixed observation to check tomorrow, calendar weeks and visible dates."""

from datetime import datetime
import unittest

from otto.plan_dates import moments, period


NOW = datetime.fromisoformat("2026-12-27T00:15:00Z")


class PlanningPeriod(unittest.TestCase):
    def test_calendar_tomorrow_tracks_the_viewer(self):
        for at, zone, expected in (
            ("2026-12-27T00:15Z", "America/Los_Angeles", "2026-12-27"),
            ("2026-12-27T00:15Z", "Asia/Kathmandu", "2026-12-28"),
            ("2026-12-31T23:00-03:00", "UTC", "2027-01-02"),
            ("2028-02-28T15:00Z", "UTC", "2028-02-29"),
            # Adding 24 elapsed hours would skip or duplicate a local date.
            ("2026-03-08T04:30Z", "America/New_York", "2026-03-08"),
            ("2026-11-01T04:30Z", "America/New_York", "2026-11-02"),
        ):
            with self.subTest(at=at, zone=zone):
                result = period("tomorrow", now=datetime.fromisoformat(at), zone=zone)
                self.assertEqual(result, (expected, expected))

    def test_week_starts_monday_unless_an_explicit_first_day_was_chosen(self):
        self.assertEqual(period("week", now=NOW, zone="UTC"), ("2026-12-21", "2026-12-27"))
        self.assertEqual(period("all", now=NOW, zone="UTC"), (None, None))
        self.assertEqual(period("today", now=NOW, zone="America/Los_Angeles"),
                         ("2026-12-26", "2026-12-26"))
        self.assertEqual(period("tomorrow", now=NOW, zone="UTC", week="2026-12-30"),
                         ("2026-12-30", "2027-01-05"))
        self.assertEqual(period("week", now=NOW, zone="UTC", day="2026-12-30"),
                         ("2026-12-30", "2026-12-30"))

    def test_skipped_display_day_is_invalid_even_for_empty_weeks(self):
        for selection in (dict(day="2011-12-30"), dict(week="2011-12-26")):
            with self.assertRaisesRegex(ValueError, "does not exist"):
                period("today", now=NOW, zone="Pacific/Apia", **selection)
        self.assertEqual(period("today", now=NOW, zone="America/Havana", day="2026-03-08"),
                         ("2026-03-08", "2026-03-08"))

    def test_invalid_periods(self):
        for case in (
            dict(zone="Bad/Zone"), dict(now=NOW.replace(tzinfo=None)), dict(when="unknown"),
            dict(day="2026-02-29"), dict(day="2026-12-27T09:00Z"), dict(week="9999-12-31"),
            dict(day="2026-12-26", week="2026-12-27"),
            dict(now=datetime.fromisoformat("9999-12-31T09:00Z")),
        ):
            with self.subTest(case=case), self.assertRaises(ValueError):
                period(**(dict(when="tomorrow", now=NOW, zone="UTC") | case))


class PlanningMoments(unittest.TestCase):
    def test_all_fields_use_their_own_boundaries_on_a_short_source_day(self):
        day = "2026-03-08"
        row = dict(source_zone="America/Los_Angeles", plan_day=day, not_before=day,
                   check_at=day, target=day, deadline=day)
        result = moments(row, zone="UTC")
        self.assertEqual([(m["field"], m["day"], m["time"]) for m in result], [
            ("plan_day", day, None),
            ("not_before", day, "08:00"),
            ("check_at", day, "08:00"),
            ("target", "2026-03-09", "06:59:59.999999"),
            ("deadline", "2026-03-09", "06:59:59.999999"),
        ])
        self.assertEqual(result[-1]["instant"], "2026-03-09T06:59:59.999999+00:00")
        self.assertTrue(all(m["value"] == day and not m["unresolved"] for m in result))
        local = moments(row, zone=row["source_zone"])
        self.assertTrue(all(m["day"] == day and m["time"] is None for m in local))
        self.assertEqual([m["instant"] for m in local], [m["instant"] for m in result])

    def test_zone_not_granted_cannot_be_inferred(self):
        day = "2026-12-27"
        row = dict(plan_day=day, deadline=day, source_zone=None)
        for zone in ("Pacific/Kiritimati", "America/Adak"):
            self.assertEqual(moments(row, zone=zone), [
                dict(field="plan_day", value=day, day=day, time=None, instant=None, unresolved=False),
                dict(field="deadline", value=day, day=day, time=None, instant=None, unresolved=True),
            ])

    def test_day_shift_and_partial_hour_offsets(self):
        day = "2026-12-27"
        row = dict(source_zone="Asia/Kathmandu", not_before=day, plan_day=day, deadline=day)
        start, plan, due = moments(row, zone="UTC")
        self.assertEqual((start["day"], start["time"]), ("2026-12-26", "18:15"))
        self.assertEqual((plan["day"], plan["instant"]), (day, None))
        self.assertEqual((due["day"], due["time"]), (day, "18:14:59.999999"))

    def test_absolute_instants_resolve_the_repeated_hour_and_preserve_precision(self):
        row = dict(deadline="2026-11-01T01:05:01-05:00", check_at="2026-11-01T01:55:01.000001-04:00",
                   target="2026-11-01T05:55:01Z")
        result = moments(row, zone="America/New_York")
        self.assertEqual([(m["field"], m["time"]) for m in result], [
            ("target", "01:55:01"), ("check_at", "01:55:01.000001"), ("deadline", "01:05:01")])
        self.assertEqual(result[-1]["instant"], "2026-11-01T06:05:01.000000+00:00")

    def test_inherited_starts_contribute_once_and_preserve_the_original_row(self):
        start, inherited = "2026-12-27T11:00Z", "2026-12-27T12:00Z"
        row = dict(not_before=start, starts=[start, inherited, inherited])
        own, other = moments(row, zone="UTC")
        self.assertNotIn("inherited", own)
        self.assertTrue(other["inherited"])
        self.assertEqual(other["value"], inherited)
        self.assertEqual(row, dict(not_before=start, starts=[start, inherited, inherited]))
        self.assertEqual(moments({}, zone="UTC"), [])

    def test_skipped_source_day_and_invalid_values(self):
        for row in (dict(deadline="2011-12-30", source_zone="Pacific/Apia"),
                    dict(target="2026-01-01", source_zone="Invalid/Zone"),
                    dict(plan_day="2026-01-01T01:00Z"), dict(check_at="2026-01-01T01:00"),
                    dict(deadline="2026-01-01T01:00-00:00")):
            with self.subTest(row=row), self.assertRaises(ValueError):
                moments(row, zone="UTC")
