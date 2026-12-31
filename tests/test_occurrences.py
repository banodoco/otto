"""URS-1: compile a declared wake into one typed occurrence, and shadow-compare it.

The declaration surface resolves one :class:`~otto.core.workspace.Schedule` per
``(binding, id)``; a pack ``[[contributes.obligations]]`` row and an ``otto-host``
``cadence_cron`` describe the same wake in other words.  This suite proves the one
compiler: the next cron/interval/``at`` instant, the pack obligation's period
combined with its host cadence, and the shadow comparison against today's rendered
``otto-schedule`` rows.  Two parity cases pin the reader against
``otto.config._cron_error`` (validation) and ``otto.controller.runner._cron_next``
(the next instant) so the three readers can never silently disagree.
"""
from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

import otto.bootstrap  # noqa: F401  (wires the engine seams otto.config reads)
from otto.config import _cron_error, load_workspace
from otto.core.workspace import Clock, Schedule, ScheduleConfig
from otto.runtime.occurrences import (
    CRON_HORIZON_DAYS,
    Occurrence,
    clock_instants,
    compile_declaration,
    cron_instants,
    duration_seconds,
    interval_instants,
    obligation_instants,
    occurrences,
    rendered_row_occurrences,
    shadow_differences,
)

AFTER = datetime(2027, 1, 6, 12, 0, tzinfo=timezone.utc)  # a Wednesday


class ClockInstantsTests(unittest.TestCase):
    def test_a_cron_fires_at_the_next_matching_minute(self):
        self.assertEqual(cron_instants("5 * * * *", AFTER, count=2),
                         (datetime(2027, 1, 6, 12, 5, tzinfo=timezone.utc),
                          datetime(2027, 1, 6, 13, 5, tzinfo=timezone.utc)))

    def test_a_weekly_cron_lands_on_its_named_weekday(self):
        # 09:00 on Monday, the first after a Wednesday.
        self.assertEqual(cron_instants("0 9 * * 1", AFTER),
                         (datetime(2027, 1, 11, 9, 0, tzinfo=timezone.utc),))

    def test_a_cron_that_matches_nothing_in_the_horizon_yields_nothing(self):
        self.assertEqual(cron_instants("0 0 30 2 *", AFTER,
                                       horizon_days=CRON_HORIZON_DAYS), ())

    def test_an_interval_is_epoch_anchored_not_shifted_by_after(self):
        self.assertEqual(interval_instants("6h", AFTER, count=3),
                         (datetime(2027, 1, 6, 18, 0, tzinfo=timezone.utc),
                          datetime(2027, 1, 7, 0, 0, tzinfo=timezone.utc),
                          datetime(2027, 1, 7, 6, 0, tzinfo=timezone.utc)))
        # The same grid whatever second the caller asks at.
        odd = AFTER.replace(minute=37, second=42)
        self.assertEqual(interval_instants("6h", odd)[0],
                         datetime(2027, 1, 6, 18, 0, tzinfo=timezone.utc))

    def test_a_half_hour_interval_lands_on_the_half_hour(self):
        self.assertEqual(interval_instants("30m", AFTER, count=2),
                         (datetime(2027, 1, 6, 12, 30, tzinfo=timezone.utc),
                          datetime(2027, 1, 6, 13, 0, tzinfo=timezone.utc)))

    def test_a_one_shot_fires_once_and_only_in_the_future(self):
        future = Clock("at", "2027-01-06T14:00:00Z")
        self.assertEqual(clock_instants(future, AFTER),
                         (datetime(2027, 1, 6, 14, 0, tzinfo=timezone.utc),))
        self.assertEqual(clock_instants(Clock("at", "2027-01-06T11:00:00Z"), AFTER), ())

    def test_an_unknown_clock_kind_is_refused(self):
        with self.assertRaises(ValueError):
            clock_instants(Clock("moonphase", "full"), AFTER)

    def test_a_naive_after_is_refused(self):
        with self.assertRaises(ValueError):
            cron_instants("* * * * *", datetime(2027, 1, 6, 12, 0))

    def test_a_malformed_duration_is_refused(self):
        for bad in ("6", "0m", "6 hours", "-3h"):
            with self.assertRaises(ValueError):
                duration_seconds(bad)


class ScheduleOccurrenceTests(unittest.TestCase):
    def test_a_disabled_row_and_a_clockless_row_yield_nothing(self):
        self.assertEqual(occurrences(Schedule("c", "pulse", "check-in", "m.md",
                                              Clock("cron", "5 * * * *"), enabled=False), AFTER), ())
        self.assertEqual(occurrences(Schedule("c", "pulse", "check-in", "m.md", None), AFTER), ())

    def test_an_occurrence_carries_the_provenance_the_row_names(self):
        row = Schedule("catalogue", "pulse", "check-in", "check-ins/catalogue.md",
                       Clock("cron", "5 * * * *"))
        self.assertEqual(occurrences(row, AFTER),
                         (Occurrence(id="pulse", due=datetime(2027, 1, 6, 12, 5, tzinfo=timezone.utc),
                                     binding="catalogue", workstream="check-in",
                                     message="check-ins/catalogue.md"),))

    def test_a_declaration_compiles_in_binding_id_order(self):
        text = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"

[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/pulse.md"
cron = "5 * * * *"

[role.curator.check_ins.deep]
workstream = "audit"
message = "check-ins/deep.md"
interval = "6h"

[bindings.catalogue]
role = "curator"

[bindings.ledger]
role = "curator"
'''
        with tempfile.TemporaryDirectory() as name:
            root = Path(name).resolve()
            (root / "otto.toml").write_text(text, encoding="utf-8")
            schedules = load_workspace(root).config.schedules
        compiled = compile_declaration(schedules, AFTER)
        self.assertEqual([(row.binding, row.id) for row in compiled],
                         [("catalogue", "deep"), ("catalogue", "pulse"),
                          ("ledger", "deep"), ("ledger", "pulse")])
        self.assertEqual(compiled[1].due, datetime(2027, 1, 6, 12, 5, tzinfo=timezone.utc))

    def test_an_empty_declaration_compiles_to_nothing(self):
        self.assertEqual(compile_declaration(ScheduleConfig(), AFTER), ())


class ObligationOccurrenceTests(unittest.TestCase):
    def test_a_daily_obligation_takes_its_time_of_day_from_the_host(self):
        rows = obligation_instants({"id": "reconcile-daily", "role": "accountant",
                                    "due": "daily"},
                                   cadence_cron="0 3 * * *", after=AFTER)
        self.assertEqual(rows, (Occurrence(id="reconcile-daily", role="accountant",
                                           due=datetime(2027, 1, 7, 3, 0, tzinfo=timezone.utc)),))

    def test_a_weekly_obligation_lands_on_its_host_weekday(self):
        rows = obligation_instants({"id": "review-weekly", "role": "accountant",
                                    "due": "weekly"},
                                   cadence_cron="0 9 * * 1", after=AFTER, count=2)
        self.assertEqual([row.due for row in rows],
                         [datetime(2027, 1, 11, 9, 0, tzinfo=timezone.utc),
                          datetime(2027, 1, 18, 9, 0, tzinfo=timezone.utc)])

    def test_a_weekly_obligation_with_a_wildcard_day_keeps_afters_weekday(self):
        rows = obligation_instants({"id": "sweep", "role": "coordinator", "due": "weekly"},
                                   cadence_cron="0 6 * * *", after=AFTER)
        self.assertEqual(rows[0].due, datetime(2027, 1, 13, 6, 0, tzinfo=timezone.utc))
        self.assertEqual(rows[0].due.weekday(), AFTER.weekday())

    def test_an_unknown_due_word_is_refused(self):
        with self.assertRaises(ValueError) as raised:
            obligation_instants({"id": "x", "role": "r", "due": "fortnightly"},
                                cadence_cron="0 0 * * *", after=AFTER)
        self.assertIn("fortnightly", str(raised.exception))


class ShadowComparisonTests(unittest.TestCase):
    ROW = {"role": "orchestrator", "binding_id": "lane:runtime/orchestrator",
           "timezone": "Europe/London", "recurrence": "hourly", "due_minutes": [0, 30],
           "check_in": "3h", "session": "runtime-orchestrator"}

    def test_a_rendered_row_compiles_to_the_same_typed_occurrence(self):
        rows = rendered_row_occurrences(self.ROW, AFTER, count=2)
        # 12:30 and 13:00 London in January are UTC (GMT).
        self.assertEqual([row.due for row in rows],
                         [datetime(2027, 1, 6, 12, 30, tzinfo=timezone.utc),
                          datetime(2027, 1, 6, 13, 0, tzinfo=timezone.utc)])
        self.assertEqual(rows[0].binding, "lane:runtime/orchestrator")

    def test_shadow_differences_name_each_side(self):
        rendered = rendered_row_occurrences(self.ROW, AFTER, count=2)
        declared = (Occurrence(id="orchestrator", binding="lane:runtime/orchestrator",
                               due=datetime(2027, 1, 6, 12, 30, tzinfo=timezone.utc)),
                    Occurrence(id="orchestrator", binding="lane:runtime/orchestrator",
                               due=datetime(2027, 1, 6, 14, 30, tzinfo=timezone.utc)))
        differences = shadow_differences(declared, rendered)
        self.assertEqual(differences, [
            "declared-only: binding='lane:runtime/orchestrator' id='orchestrator' "
            "due=2027-01-06T14:30:00+00:00",
            "rendered-only: binding='lane:runtime/orchestrator' "
            "due=2027-01-06T13:00:00+00:00",
        ])

    def test_agreeing_sides_report_no_difference(self):
        rendered = rendered_row_occurrences(self.ROW, AFTER, count=1)
        self.assertEqual(shadow_differences(rendered, rendered), [])


class CronReaderParityTests(unittest.TestCase):
    """The one cron reader may not silently disagree with the two older ones."""

    CORPUS = (
        "5 * * * *", "*/15 * * * *", "0 9 * * 1", "30 2 1 * *", "0 */3 * * *",
        "15 0 1 1 *", "0 0 * * 0", "0,30 6-18 * * 1-5", "59 23 31 12 *",
        "5/2 * * * *", "0 0 1 */2 *",
    )
    MALFORMED = (
        "", "* * * *", "* * * * * *", "60 * * * *", "* 24 * * *", "*/0 * * * *",
        "1-2-3 * * * *", "a * * * *", "1,,2 * * * *", "5 * * * 8",
    )

    def test_validation_agrees_with_otto_config(self):
        for expression in self.CORPUS:
            self.assertIsNone(_cron_error(expression), expression)
            cron_instants(expression, AFTER)
        for expression in self.MALFORMED:
            self.assertIsNotNone(_cron_error(expression), expression)
            with self.assertRaises(ValueError):
                cron_instants(expression, AFTER)

    def test_the_next_instant_agrees_with_the_controller_reader(self):
        from otto.controller.runner import _cron_next

        for expression in self.CORPUS:
            expected = _cron_next(expression, AFTER)
            compiled = cron_instants(expression, AFTER, count=1)
            self.assertEqual(compiled[0] if compiled else None, expected, expression)


if __name__ == "__main__":
    unittest.main()
