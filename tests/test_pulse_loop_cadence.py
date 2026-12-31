"""The 12 h loop cadence: a role that reposts its ``LOOP:`` ledger when a loop changes or comes
due, and at least every 12 hours, never has a loop read ``DROPPED`` by the hourly ``STATUS``
posts in between that carry no ledger."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import test_pulse_events as base
from otto.pulse import build_pulse
from otto.pulse_render import render_pulse

SENDER = 'alpha-orchestrator'
LINK = 'https://github.com/org/app/issues/10#issuecomment-9'
# Due 08:00Z, four hours before the pulse reads at 12:00Z; the other two are still ahead.
OVERDUE = 'org/app#41'
SOON = 'org/app#42'
OWNER_ASK = 'org/app#43'


def loop(ref, expect, owner='otto-lead', state='PENDING'):
    return f'LOOP: {ref} | {state} | owner={owner} | receipt={LINK} | expect={expect}'


LEDGER = (loop(OVERDUE, 'merge@2026-12-10T08:00:00Z'),
          loop(SOON, 'dispatch-next-card@2026-12-10T15:00:00Z', owner=SENDER),
          loop(OWNER_ASK, 'approve-the-plan@2026-12-10T18:00:00Z', owner='@boss;otto-lead'))


def status(number, hours, *lines):
    return base.post(number, hours, base.message(SENDER, 'STATUS', '\n'.join(lines)))


def hourly(first=1, start=11):
    """One ledger-less hourly ``STATUS`` per hour, ``start`` hours ago down to one hour ago."""
    return [status(100 + n, n, 'check-in: ok | did=0 | blocked=0', 'RIGHT: nothing changed')
            for n in range(start, 0, -1)][first - 1:]


class TwelveHourLoopCadence(unittest.TestCase):
    collect = base.Collected.collect

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'ws'
        self.root.mkdir()
        base.fixture(self.root)

    def pulse(self, *posts):
        scope_graph, events = self.collect(base.Reader({10: list(posts)}))
        return events, render_pulse(build_pulse(scope_graph, end=base.END, events=events, viewer='otto-lead'),
                                    full=True)

    def test_eleven_hourly_statuses_without_a_ledger_leave_every_loop_open_and_none_dropped(self):
        events, text = self.pulse(status(1, 12, *LEDGER), *hourly())
        self.assertEqual(len(hourly()), 11)
        self.assertEqual(sorted(ask.ref for ask in events.asks), [OVERDUE, SOON, OWNER_ASK])
        self.assertEqual(events.dropped, ())
        self.assertNotIn('DROPPED', text)
        # The first due time still stands, so the overdue loop reads LATE and the others do not.
        due = {ask.ref: ask.deadline for ask in events.asks}
        self.assertEqual(due[OVERDUE], '2026-12-10T08:00:00+00:00')
        late = [line for line in text.splitlines() if 'LATE' in line]
        self.assertEqual([OVERDUE in line for line in late], [True], late)

    def test_a_repost_when_a_loop_changes_keeps_the_rest_and_never_moves_the_first_due_time(self):
        changed = [loop(OVERDUE, 'merge@2026-12-10T20:00:00Z', state='RE_STALLED'), *LEDGER[1:]]
        events, text = self.pulse(status(1, 12, *LEDGER), *hourly(), status(2, 0.25, *changed))
        self.assertEqual(sorted(ask.ref for ask in events.asks), [OVERDUE, SOON, OWNER_ASK])
        self.assertEqual(events.dropped, ())
        self.assertNotIn('DROPPED', text)
        self.assertEqual({ask.ref: ask.deadline for ask in events.asks}[OVERDUE], '2026-12-10T08:00:00+00:00')

    def test_a_ledger_that_leaves_an_open_loop_out_is_still_dropped(self):
        events, text = self.pulse(status(1, 12, *LEDGER), *hourly(), status(2, 0.25, *LEDGER[1:]))
        self.assertEqual([(d.sender, d.refs) for d in events.dropped], [(SENDER, (OVERDUE,))])
        self.assertIn('DROPPED', text)


if __name__ == '__main__':
    unittest.main()
