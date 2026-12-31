"""PER-3: a pulse claim names its claimant, its original due time is locked, and only the
holder of record settles a transferred loop."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from otto.config import load_workspace
from otto.core.board_codec import board_types
from otto.ids import LocatedError
from otto.packs.delivery.dispatch_types import ScopeGraph
from otto.pulse_events import CLAIMANT_UNKNOWN, _Declared, _loop_asks, _loops, _Post
from otto.pulse_render import render_interventions
from test_pulse_events import END, ago, stamp
from test_pulse_interventions import Case, Github, intervention, linked, url

BOARD = 'org/app#10'
REPOSITORIES = ['org/app']
GRAPH = ScopeGraph('workspace:w', {}, {}, {})
DECLARED = _Declared({}, {}, set(), {}, [])
T0 = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)


def loop(ref, state, owner, expect, **fields):
    extra = ''.join(f' | {name}={value}' for name, value in fields.items())
    return f'LOOP: {ref} | {state} | owner={owner} | receipt=https://example.test/r | expect={expect}{extra}'


def post(number, hours, role, body, *, message_id='', session='', generation='', reply_to='',
         to='all', to_session='', seen_through=''):
    return _Post(BOARD, number, f'https://github.com/org/app/issues/10#issuecomment-{number}',
                 T0 + timedelta(hours=hours), role, to, 'STATUS', reply_to,
                 message_id or f'm-{number}', '', body, session=session, to_session=to_session,
                 generation=generation, seen_through=seen_through)


def asks(carried, end=T0 + timedelta(hours=30)):
    return _loop_asks(GRAPH, DECLARED, carried, set(), {}, set(), set(), end, 'w')


class LockedDeadline(unittest.TestCase):
    REF = 'org/app#41:deploy'

    def carried(self, *posts, floor=None):
        return _loops(list(posts), REPOSITORIES, floor)[0]

    def test_a_repost_with_a_later_expect_cannot_move_the_first_due_time(self):
        first = post(1, 0, 'a-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-10T06:00Z'))
        again = post(2, 8, 'a-lead', loop(self.REF, 'RE_STALLED', 'a-lead', 'merge@2026-12-11T06:00Z'))
        (ask,) = asks(self.carried(first, again))
        self.assertEqual((ask.deadline, ask.attempt_deadline),
                         ('2026-12-10T06:00:00+00:00', '2026-12-11T06:00:00+00:00'))

    def test_a_repost_cannot_reset_or_erase_an_explicit_original_due(self):
        first = post(1, 0, 'a-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-10T06:00Z',
                                          original_due='2026-12-10T06:00Z'))
        later = post(2, 8, 'a-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-11T06:00Z',
                                          original_due='2026-12-11T06:00Z'))
        omitted = post(3, 9, 'b-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-12T06:00Z'))
        for latest in (later, omitted):
            (ask,) = asks(self.carried(first, latest))
            self.assertEqual(ask.deadline, '2026-12-10T06:00:00+00:00')

    def test_verified_moving_stays_an_ask_once_its_original_due_has_passed(self):
        first = post(1, 0, 'a-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-10T06:00Z'))
        moving = post(2, 8, 'a-lead', loop(self.REF, 'VERIFIED_MOVING', 'a-lead',
                                           'merge@2026-12-12T06:00Z'))
        self.assertEqual([ask.deadline for ask in asks(self.carried(first, moving))],
                         ['2026-12-10T06:00:00+00:00'])
        fresh = post(2, 8, 'a-lead', loop('org/app#42:other', 'VERIFIED_MOVING', 'a-lead',
                                          'merge@2026-12-12T06:00Z'))
        self.assertEqual(asks(self.carried(fresh)), [])

    def test_the_first_statement_seeds_the_lock_from_before_the_ledger_window(self):
        old = post(1, 0, 'a-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-10T06:00Z'))
        again = post(2, 28, 'a-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-12T06:00Z'))
        carried = self.carried(old, again, floor=T0 + timedelta(hours=24))
        self.assertEqual({key[2] for key in carried}, {self.REF})
        (ask,) = asks(carried, end=T0 + timedelta(hours=48))
        self.assertEqual(ask.deadline, '2026-12-10T06:00:00+00:00')

    def test_a_loop_resolved_and_opened_again_starts_a_new_due_time(self):
        first = post(1, 0, 'a-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-10T06:00Z'))
        closed = post(2, 4, 'a-lead', f'resolved: {self.REF}')
        reopened = post(3, 8, 'a-lead', loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-11T06:00Z'))
        (ask,) = asks(self.carried(first, closed, reopened))
        self.assertEqual((ask.deadline, ask.attempt_deadline), ('2026-12-11T06:00:00+00:00', None))


class Claimant(unittest.TestCase):
    REF = 'org/app#41:deploy'

    def test_a_loop_names_its_claimant_or_reads_unknown(self):
        both = post(1, 0, 'a-lead', '\n'.join((
            loop(self.REF, 'PENDING', 'a-lead', 'merge@2026-12-10T06:00Z', claimant='@a-orchestrator'),
            loop('org/app#42:x', 'PENDING', 'a-lead', 'merge@2026-12-10T06:00Z'))))
        found = {ask.ref: ask.claimant for ask in asks(_loops([both], REPOSITORIES)[0])}
        self.assertEqual(found, {self.REF.partition(':')[0]: 'a-orchestrator',
                                 'org/app#42': CLAIMANT_UNKNOWN})


class Custody(unittest.TestCase):
    """The golden path, minimally: orchestrator generation 1 hands the loop to the lead."""
    REF = 'org/app#41:deploy'

    def ledger(self, *posts):
        return _loops(list(posts), REPOSITORIES)[0]

    def opened(self):
        return post(1, 0, 'orch', loop(self.REF, 'PENDING', 'orch', 'merge@2026-12-10T06:00Z'),
                    session='s-orch', generation='1')

    def handover(self, **kept):
        fields = dict(session='s-orch', generation='1', to='lead', to_session='s-lead-2')
        return post(2, 1, 'orch', f'Handover of {self.REF} to lead.', **{**fields, **kept})

    def accepted(self, **kept):
        fields = dict(session='s-lead-2', generation='2', reply_to='m-2', seen_through='2')
        return post(3, 2, 'lead', loop(self.REF, 'PENDING', 'lead', 'merge@2026-12-10T08:00Z'),
                    **{**fields, **kept})

    def stale(self, number, role, session, generation):
        return post(number, 3, role, f'resolved: {self.REF}', session=session, generation=generation)

    def open_after(self, *later, handover=None, accepted=None):
        carried = self.ledger(self.opened(), handover or self.handover(),
                              accepted or self.accepted(), *later)
        return {key[0] for key in carried if key[2] == self.REF}

    def test_a_former_holders_resolved_after_a_confirmed_transfer_settles_nothing(self):
        self.assertEqual(self.open_after(self.stale(4, 'orch', 's-orch', '1')), {'orch', 'lead'})

    def test_the_same_role_at_a_stale_generation_or_session_settles_nothing(self):
        for session, generation in (('s-lead-1', '1'), ('s-lead-2', '1'), ('s-lead-1', '2'), ('', '')):
            with self.subTest(session=session, generation=generation):
                self.assertEqual(self.open_after(self.stale(4, 'lead', session, generation)),
                                 {'orch', 'lead'})

    def test_only_the_holder_of_record_settles_for_every_ledger(self):
        self.assertEqual(self.open_after(self.stale(4, 'lead', 's-lead-2', '2')), set())

    def test_a_refused_resolved_is_not_counted_among_the_refs_a_ledger_named(self):
        _, named, _ = _loops([self.opened(), self.handover(), self.accepted(),
                              post(4, 3, 'orch', loop('org/app#43:y', 'PENDING', 'orch', 'merge@2026-12-10T06:00Z')
                                   + f'\nresolved: {self.REF}', session='s-orch', generation='1')],
                             REPOSITORIES)
        self.assertEqual(named['org/app#10', '', 'orch'], ('org/app#43:y',))

    def test_a_handover_nobody_confirms_leaves_the_former_holder_the_holder(self):
        resolved = self.stale(4, 'orch', 's-orch', '1')
        unanswered = self.ledger(self.opened(), self.handover(), resolved)
        self.assertFalse([key for key in unanswered if key[2] == self.REF])

    def test_an_acknowledgement_that_does_not_match_its_handover_confirms_nothing(self):
        stale = self.stale(4, 'orch', 's-orch', '1')
        for kept in ({'session': 's-impostor'},   # not the session the handover addressed
                     {'generation': '1'},         # not a later generation
                     {'seen_through': '1'},       # never read the handover
                     {'reply_to': 'm-9'}):        # answers nothing
            with self.subTest(kept=kept):
                carried = self.ledger(self.opened(), self.handover(), self.accepted(**kept), stale)
                # No transfer: the line closes the loop as it always did.
                self.assertFalse([key for key in carried if key[2] == self.REF])

    def test_a_handover_from_a_role_that_never_carried_the_loop_confirms_nothing(self):
        stranger = self.handover(session='s-x')._replace(role='stranger')
        carried = self.ledger(self.opened(), stranger, self.accepted(), self.stale(4, 'orch', 's-orch', '1'))
        self.assertFalse([key for key in carried if key[2] == self.REF])


class CustodyAcrossTheWindow(unittest.TestCase):
    """A read that starts mid-lineage keeps the loop open; it never reverts to "any line closes"."""
    REF = Custody.REF
    custody = Custody()

    def open_after(self, *posts):
        carried = _loops(list(posts), REPOSITORIES)[0]
        return {key[0] for key in carried if key[2] == self.REF}

    def test_a_window_that_starts_at_the_acknowledgement_keeps_the_loop_open(self):
        c = self.custody
        # Neither the handover nor the former holder's ledger is in the window.
        for stale in (c.stale(4, 'orch', 's-orch', '1'), c.stale(4, 'lead', 's-lead-1', '1')):
            self.assertEqual(self.open_after(c.accepted(), stale), {'lead'})
        # The acknowledgement still locks the due time its own ledger carries.
        carried = _loops([c.accepted()], REPOSITORIES)[0]
        self.assertEqual(carried['lead', '', self.REF, BOARD][1][0][1]['original_due'],
                         '2026-12-10T08:00:00+00:00')

    def test_a_window_that_starts_at_the_handover_keeps_the_loop_open(self):
        c = self.custody
        self.assertEqual(self.open_after(c.handover(), c.accepted(), c.stale(4, 'orch', 's-orch', '1')),
                         {'lead'})

    def test_a_loop_whose_lineage_the_window_cannot_show_is_not_closed_by_anyone_in_it(self):
        c = self.custody
        # Not even the acknowledging session's own line: closing needs a lineage to check.
        self.assertEqual(self.open_after(c.accepted(), c.stale(4, 'lead', 's-lead-2', '2')), {'lead'})

    def test_a_window_that_starts_after_the_acknowledgement_settles_nothing_and_locks_only_what_it_shows(self):
        c = self.custody
        # The handover, the former holder's ledger *and* the acknowledgement are all before
        # the window, so the successor's re-post is a transfer the read cannot check -- and
        # the loop's original due time is not recoverable from anything it can see.
        reposted = post(4, 20, 'lead', loop(self.REF, 'RE_STALLED', 'lead', 'merge@2026-12-11T02:00Z'),
                        session='s-lead-2', generation='2', reply_to='m-3', seen_through='3')
        self.assertEqual(self.open_after(reposted, c.stale(5, 'lead', 's-lead-2', '2')), {'lead'})
        # The due time it carries is the window's own first statement, never a time the read
        # cannot see; and the loop is reported open rather than falsely settled.
        carried = _loops([reposted], REPOSITORIES)[0]
        self.assertEqual(carried['lead', '', self.REF, BOARD][1][0][1]['original_due'],
                         '2026-12-11T02:00:00+00:00')
        (ask,) = asks(carried, end=T0 + timedelta(hours=30))
        self.assertEqual((ask.owners, ask.deadline, ask.claimant),
                         (('lead',), '2026-12-11T02:00:00+00:00', CLAIMANT_UNKNOWN))

    def test_a_read_that_shows_the_whole_lineage_still_closes_on_the_holders_line(self):
        c = self.custody
        self.assertEqual(self.open_after(c.opened(), c.handover(), c.accepted(),
                                         c.stale(4, 'lead', 's-lead-2', '2')), set())

    def test_an_acknowledgement_of_a_handover_the_window_does_show_is_still_refused_as_before(self):
        c = self.custody
        # The window shows the handover and the loop's carrier, and the answer does not match.
        for kept in ({'session': 's-impostor'}, {'generation': '1'}, {'seen_through': '1'}):
            self.assertEqual(self.open_after(c.opened(), c.handover(), c.accepted(**kept),
                                             c.stale(4, 'orch', 's-orch', '1')), set(), kept)

    def holder_ledger(self, number, hours, session, generation, *lines, role='lead'):
        return post(number, hours, role, '\n'.join(lines), session=session, generation=generation)

    def confirmed(self):
        c = self.custody
        return [c.opened(), c.handover(), c.accepted()]

    def entry(self, *later):
        carried, _, dropped = _loops(self.confirmed() + list(later), REPOSITORIES)
        return carried.get(('lead', '', self.REF, BOARD)), dropped

    def test_a_stale_same_role_ledger_cannot_replace_the_holders_entry(self):
        for session, generation in (('s-lead-1', '1'), ('s-lead-2', '1'), ('s-lead-1', '2'), ('', '')):
            stale = self.holder_ledger(
                4, 3, session, generation,
                loop(self.REF, 'VERIFIED_MOVING', 'lead', 'merge@2026-12-12T06:00Z'))
            held, _ = self.entry(stale)
            self.assertEqual(held[0].comment_id, 3, (session, generation))
            self.assertEqual(held[1][0][0], 'PENDING', (session, generation))

    def test_a_stale_same_role_whole_ledger_cannot_drop_the_holders_entry_by_omission(self):
        stale = self.holder_ledger(
            4, 3, 's-lead-1', '1', loop('org/app#43:y', 'PENDING', 'lead', 'merge@2026-12-10T06:00Z'))
        held, dropped = self.entry(stale)
        self.assertEqual(held[0].comment_id, 3)
        self.assertNotIn(('lead', '', self.REF, BOARD), dropped)
        # The same ledger from the holder is the whole ledger: the omitted loop is dropped.
        holder = self.holder_ledger(
            4, 3, 's-lead-2', '2', loop('org/app#43:y', 'PENDING', 'lead', 'merge@2026-12-10T06:00Z'))
        held, dropped = self.entry(holder)
        self.assertIsNone(held)
        self.assertIn(('lead', '', self.REF, BOARD), dropped)

    def test_the_holders_own_newer_ledger_still_replaces_its_entry(self):
        newer = self.holder_ledger(
            4, 3, 's-lead-2', '2', loop(self.REF, 'RE_STALLED', 'lead', 'merge@2026-12-12T06:00Z'))
        held, _ = self.entry(newer)
        self.assertEqual((held[0].comment_id, held[1][0][0]), (4, 'RE_STALLED'))


class CustodyThroughTheCollector(Case):
    """The collector, reading a board whose tail starts after the handover."""
    REF = 'org/app#41:deploy'

    @staticmethod
    def envelope(sender, session, generation, body, *, message_id, reply_to='none', to='all',
                 to_session='all', seen_through=''):
        head = ['run: loop-1', f'message_id: {message_id}', f'from: {sender}',
                f'from_session: {session}', f'to: {to}', f'to_session: {to_session}',
                'type: STATUS', f'reply_to: {reply_to}', 'activity: idle',
                f'generation: {generation}']
        if seen_through:
            head.append(f'seen_through: {seen_through}')
        return '\n'.join(head) + '\n\n' + body

    def ledger(self, owner, state='PENDING'):
        return (f'LOOP: {self.REF} | {state} | owner={owner} | receipt=https://example.test/r | '
                'expect=org/app#44 merged@2026-12-09T06:00Z | original_due=2026-12-09T06:00Z')

    def board(self, *tail):
        """250+ comments: the handover is comment 200, the last page starts at comment 201."""
        noise = [linked(n, 100, self.envelope('noise', 's-n', 1, 'nothing', message_id=f'n-{n}'))
                 for n in range(1, 199)]
        opened = linked(199, 30, self.envelope('orch', 's-orch', 1, self.ledger('orch'),
                                               message_id='open'))
        handover = linked(200, 29, self.envelope(
            'orch', 's-orch', 1, f'Handover of {self.REF} to lead.', message_id='handover',
            to='lead', to_session='s-lead-2'))
        acknowledged = linked(201, 20, self.envelope(
            'lead', 's-lead-2', 2, self.ledger('lead'), message_id='ack', reply_to='handover',
            seen_through=200))
        quiet = [linked(n, 19, self.envelope('noise', 's-n', 1, 'nothing', message_id=f'n-{n}'))
                 for n in range(202, 252)]
        return {10: [*noise, opened, handover, acknowledged, *quiet, *tail]}

    def asks(self, *tail):
        events = self.collect(Github(self.board(*tail)))
        return [ask for ask in events.asks if ask.id == self.REF]

    def test_the_board_is_cut_after_the_handover(self):
        reader = Github(self.board())
        self.collect(reader)
        pages = [path for path in reader.paths if 'page=' in path and 'since=' not in path]
        self.assertEqual([path.rpartition('page=')[2] for path in pages], ['3'])

    def test_a_former_holders_resolved_cannot_close_a_loop_whose_handover_is_before_the_window(self):
        stale = linked(252, 5, self.envelope('orch', 's-orch', 1, f'resolved: {self.REF}',
                                             message_id='stale-orch'))
        same_role = linked(253, 4, self.envelope('lead', 's-lead-1', 1, f'resolved: {self.REF}',
                                                 message_id='stale-lead'))
        for tail in ((), (stale,), (stale, same_role)):
            (ask,) = self.asks(*tail)
            self.assertEqual((ask.owners, ask.deadline), (('lead',), '2026-12-09T06:00:00+00:00'),
                             len(tail))

    def test_a_stale_same_role_status_cannot_replace_or_drop_the_holders_ledger(self):
        mixed = linked(252, 5, self.envelope(
            'lead', 's-lead-1', 1,
            self.ledger('lead', 'VERIFIED_MOVING') + '\n'
            + 'LOOP: org/app#43:y | PENDING | owner=lead | receipt=https://example.test/r | '
              'expect=org/app#45 merged@2026-12-09T07:00Z\n' + f'resolved: {self.REF}',
            message_id='stale-status'))
        omitting = linked(253, 4, self.envelope(
            'lead', 's-lead-1', 1,
            'LOOP: org/app#43:y | PENDING | owner=lead | receipt=https://example.test/r | '
            'expect=org/app#45 merged@2026-12-09T07:00Z', message_id='stale-omit'))
        events = self.collect(Github(self.board(mixed, omitting)))
        held = {ask.id: ask for ask in events.asks}
        self.assertEqual(held[self.REF].owners, ('lead',))
        self.assertEqual(held[self.REF].deadline, '2026-12-09T06:00:00+00:00')
        self.assertNotIn(self.REF, [ref for row in events.dropped for ref in row.refs])


class OnceThroughThePulse(Case):
    """A replacement cannot read on time what already missed."""

    def pulse_rows(self, *records):
        reader = Github({10: list(records)},
                        single={'/repos/org/app/pulls/5': {'merged_at': None,
                                                           'created_at': stamp(ago(9))}})
        return self.collect(reader).interventions

    def test_a_replacement_stays_missed_against_the_first_attempts_deadline(self):
        alone, = self.pulse_rows(intervention(1, 8))
        replaced, = self.pulse_rows(intervention(1, 8), intervention(2, 2, origin=url(1)))
        self.assertEqual((alone.state, replaced.state), ('MISSED', 'MISSED'))
        self.assertEqual((replaced.deadline, replaced.due_in_s, replaced.attempt),
                         (alone.deadline, alone.due_in_s, 2))
        self.assertEqual(replaced.attempt_deadline, (END + timedelta(hours=4)).isoformat())
        self.assertIsNone(alone.attempt_deadline)

    def test_an_unverified_first_attempt_cannot_lend_its_deadline(self):
        row, = self.pulse_rows(intervention(2, 2, origin=url(1)))
        self.assertEqual((row.lineage_unknown, row.state, row.attempt_deadline), (True, 'ACTING', None))

    def test_the_record_names_its_claimant_or_reads_unknown(self):
        named, = self.pulse_rows(intervention(1, 2, claimant='alpha-lead'))
        bare, = self.pulse_rows(intervention(1, 2))
        self.assertEqual((named.claimant, bare.claimant), ('alpha-lead', CLAIMANT_UNKNOWN))

    def test_the_rendered_claim_reads_a_holder_and_the_original_due_time(self):
        rows = self.collect(Github({10: [intervention(1, 8, claimant='alpha-lead'),
                                         intervention(2, 2, origin=url(1), claimant='alpha-lead')]},
                                   single={'/repos/org/app/pulls/5': {'merged_at': None,
                                                                      'created_at': stamp(ago(9))}}))
        text = render_interventions(self.pulse_with(rows))
        self.assertIn('claimant alpha-lead', text)
        self.assertIn('original deadline 2h0m past', text)
        self.assertIn('this attempt due', text)

    def pulse_with(self, events):
        from otto.pulse import build_pulse
        return build_pulse(self.graph, end=END, events=events, changes=[])


class DeepBoardType(unittest.TestCase):
    """The packed ``DEEP`` type and the Hub#4 Deep Dive log work as installed."""
    BASE = 'version = 1\n\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n'

    def load(self, extra):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'otto.toml').write_text(self.BASE + extra, encoding='utf-8')
            return load_workspace(Path(folder))

    def test_the_packed_type_serves_the_hub_log_with_no_declaration(self):
        config = self.load('\n[boards]\ndeep_dive_log = "peteromallet/otto-hub#4"').config
        self.assertEqual(config.deep_dive_log, 'peteromallet/otto-hub#4')
        self.assertEqual(config.board_type_extensions, {})
        self.assertIn('DEEP', config.board_types)

    def test_a_second_declaration_of_the_type_is_refused(self):
        with self.assertRaisesRegex(ValueError, "cannot redefine default board type 'DEEP'"):
            board_types({'DEEP': 'Another deep dive.'})
        with self.assertRaisesRegex(LocatedError, "cannot redefine default board type 'DEEP'"):
            self.load('\n[boards]\ndeep_dive_log = "peteromallet/otto-hub#4"\n\n'
                      '[boards.types]\nDEEP = "Another deep dive."')


if __name__ == '__main__':
    unittest.main()
