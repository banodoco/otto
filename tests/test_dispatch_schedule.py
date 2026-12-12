"""A recurring source feeds ordinary cards to the existing scope and admission."""
from dataclasses import replace
from datetime import datetime
import unittest

from otto.dispatch_schedule import scheduled_cards
from otto.dispatch_types import utc
from test_dispatch_admission import Rig, card


SERIES = "task:alpha/DAILY"
FIRST = "2026-12-09T10:00:00Z"
SECOND = "2026-12-10T10:00:00Z"


def bind(task, due, previous):
    return replace(card(task), dependencies=(previous,) if previous else ())


class ScheduleTests(unittest.TestCase):
    def test_explicit_series_in_existing_project_lane_and_release(self):
        cards = scheduled_cards(SERIES, [SECOND, FIRST], bind=bind)
        first, second = cards
        self.assertEqual(second.dependencies, (first.task,))
        self.assertEqual(utc(first.fields["dispatch_not_before"]), utc(FIRST))
        self.assertEqual(utc(second.fields["dispatch_not_before"]), utc(SECOND))
        rig = Rig(self, cards)
        snapshot = rig.snapshot()
        for scope in ("project:alpha", "lane:alpha", "release:fixture"):
            self.assertEqual(snapshot.scope.tasks_for(scope), {first.task, second.task})
        self.assertEqual(snapshot.tasks[second.task].readiness, "WAITING")
        self.assertEqual([c.task for c in rig.plan(snapshot=snapshot).admitted], [first.task])
        self.assertFalse(rig.sent)

    def test_stable_across_order_formats_and_horizon_extension(self):
        cards = scheduled_cards(SERIES, [FIRST, SECOND], bind=bind)
        future = "2026-12-10T10:00:00.000001Z"
        expanded = scheduled_cards(SERIES, [future, utc(SECOND), utc(FIRST)], bind=bind)
        self.assertEqual(expanded[:2], cards)
        self.assertNotEqual(expanded[-1].task, cards[-1].task)
        self.assertEqual(scheduled_cards(SERIES, [], bind=bind), ())

    def test_bad_instants_and_duplicate_spellings_are_refused_before_binding(self):
        for values in ([FIRST, utc(FIRST)], ["no date"], [datetime(2026, 12, 9)],
                       ["2026-12-09T11:00:00+01:00"]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                scheduled_cards(SERIES, values, bind=lambda *args: self.fail("unexpected bind"))

    def test_mismatched_identity_due_time_or_missing_predecessor(self):
        with self.assertRaisesRegex(ValueError, "exact occurrence"):
            scheduled_cards(SERIES, [FIRST], bind=lambda *args: card())
        with self.assertRaisesRegex(ValueError, "due time"):
            scheduled_cards(SERIES, [FIRST], bind=lambda task, *_: card(task, dispatch_not_before=SECOND))
        with self.assertRaisesRegex(ValueError, "previous occurrence"):
            scheduled_cards(SERIES, [FIRST, SECOND], bind=lambda task, *_: card(task))
