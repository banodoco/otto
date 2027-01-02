"""Stage E1: what is being done about a stall, proved or not, and where it shows."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import timedelta
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from otto import pulse_flow
from otto.cli import _board_codec, _intervention_history, main
from otto.config import load_workspace
from otto.packs.boards.boards import BoardMessage, board_types, format_message, parse_message
from otto.packs.boards.checkin import lint_intervention
from otto.packs.boards.comms import intervention_history, lint_authored_intervention
from otto.packs.delivery.dispatch_types import ScopeGraph, workspace_scope_graph
from otto.pulse import build_pulse
from otto.pulse_events import (AskItem, BlockerItem, PulseEventsBundle, UnknownViewer,
                               _with_awaiting, collect_pulse_events, resolve_viewer)
from otto.pulse_render import HEIGHT, WIDTH, render_interventions, render_pulse
from otto.runtime import lead_digest
from test_pulse_events import (END, SINCE, Reader, ago, document, fixture, graph, merged, post,
                               review, rows, stamp)

BOARD = 'https://github.com/org/app/issues/{}#issuecomment-{}'


def url(number, board=10):
    return BOARD.format(board, number)


def instant_in(hours):
    return (END + timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%MZ')


def envelope(sender, kind, body, *, message_id, to='all', run='fixture', reply_to='none'):
    head = [f'run: {run}', f'message_id: {message_id}', f'from: {sender}', f'to: {to}',
            f'type: {kind}', f'reply_to: {reply_to}']
    return '\n'.join(head) + '\n\n' + body


def intervention(number, hours, *, on='lane:alpha', expect='pr:org/app#5', deadline=None,
                 sender='otto-lead', run='fixture', board=10, **extra):
    fields = {'on': on, 'stall': 'silent', 'do': 'restart the dispatcher', 'expect': expect,
              'deadline': deadline or instant_in(-hours + 6), **extra}
    body = '\n'.join(f'{name}: {value}' for name, value in fields.items() if value)
    return linked(number, hours, envelope(sender, 'INTERVENTION', body, message_id=f'i-{number}',
                                          run=run), board=board)


def linked(number, hours, body, *, board=10, bot=False, **comment):
    """A comment with its own URL, by a member unless it is the shared bot's."""
    row = post(number, hours, body, author='agent-bot[bot]' if bot else 'member',
               association='NONE' if bot else 'MEMBER')
    if bot:
        row['user']['type'] = 'Bot'
        row['performed_via_github_app'] = {'slug': 'agent-bot'}
    return {**row, 'html_url': url(number, board), **comment}


class Github(Reader):
    """The canned boards, plus single pull requests, commits, runs and comments."""

    def __init__(self, boards=None, *, single=None, **inputs):
        super().__init__(boards, **inputs)
        self.single = single or {}

    def __call__(self, path):
        if path in self.single:
            self.paths.append(path)
            if isinstance(self.single[path], Exception):
                raise self.single[path]
            return self.single[path]
        return super().__call__(path)


def merged_pull(number, hours):
    return {f'/repos/org/app/pulls/{number}': {'merged_at': stamp(ago(hours)),
                                                'created_at': stamp(ago(hours + 1))}}


class Case(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        fixture(self.root)
        self.workspace = load_workspace(self.root)

    def collect(self, reader, *, changes=(), since=SINCE):
        scope_graph, records, _ = workspace_scope_graph(self.workspace)
        self.graph = ScopeGraph('workspace:w', scope_graph.release_lanes,
                                scope_graph.lane_projects, graph().project_tasks)
        return collect_pulse_events(
            self.workspace, graph=self.graph, changes=list(changes), since=since, end=END,
            read=reader, records=records, board_codec=_board_codec(self.workspace))

    def pulse(self, reader, *, changes=(), scope=None, **inputs):
        events = self.collect(reader, changes=changes)
        return build_pulse(self.graph, end=END, events=events, changes=list(changes),
                           scope=scope, **inputs)

    def only(self, result):
        self.assertEqual(len(result.interventions), 1, result.gaps)
        return result.interventions[0]


class Stalls(Case):
    def test_closed_proof_reuses_the_listing_inside_this_read_only(self):
        boards = {10: [intervention(1, 2, expect='closed:org/app#5')]}
        path = '/repos/org/app/pulls/5'
        closed = {'state': 'closed', 'closed_at': stamp(ago(1)), 'merged_at': None}
        reader = Github(boards, single={path: ValueError('unread')})
        scope_graph, records, _ = workspace_scope_graph(self.workspace)
        result = collect_pulse_events(
            self.workspace, graph=scope_graph, changes=[], since=SINCE, end=END,
            read=reader, records=records, board_codec=_board_codec(self.workspace),
            closed_pulls={path: closed})
        self.assertTrue(self.only(result).proofs[0].met)
        self.assertNotIn(path, reader.paths)
        self.assertIsNone(self.only(self.collect(reader)).proofs[0].met)
        self.assertIn(path, reader.paths)

    def test_an_intervention_never_makes_a_silent_lane_look_heard(self):
        boards = {10: [intervention(1, 0.5, sender='alpha-orchestrator')]}
        result = self.pulse(Github(boards, single=merged_pull(5, 30)))
        lane = rows(result)['lane:alpha']
        self.assertEqual((lane.state, lane.last_heard_s), ('SILENT', None))
        self.assertIn('reported 30m ago', lane.action)
        self.assertIn('\u21b3 reported 30m ago', render_pulse(result))

    def test_a_proof_met_while_the_stall_holds_is_never_worked(self):
        boards = {10: [intervention(1, 2)]}
        result = self.pulse(Github(boards, single=merged_pull(5, 38 / 60)))
        item = self.only(result)
        self.assertEqual((item.state, item.still, item.proofs[0].met), ('MISSED', 'silent', True))
        self.assertIn('try 1 \u00b7 fix landed 38m ago, still silent \u00b7 NO RECORDED ACTION',
                      render_pulse(result))
        again = self.pulse(Github({10: [intervention(1, 8), intervention(2, 2, origin=url(1))]},
                                  single=merged_pull(5, 15 / 60)))
        self.assertIn('try 2 \u00b7 fix landed 15m ago, still silent', render_pulse(again))

    def test_proof_after_the_post_with_the_lane_heard_again_is_worked_then_folds(self):
        heard = post(2, 0.2, 'CLAIM orchestrator@i-1 lane=alpha;')
        result = self.pulse(Github({10: [intervention(1, 2), heard]}, single=merged_pull(5, 1)))
        self.assertEqual(self.only(result).state, 'WORKED')
        self.assertIn('WORKED, fix landed 1h0m ago', render_pulse(result))
        old = self.pulse(Github({10: [intervention(1, 5), heard]}, single=merged_pull(5, 4)))
        self.assertEqual(self.only(old).state, 'WORKED')
        self.assertNotIn('WORKED, fix landed', render_pulse(old))
        self.assertIn('WORKED', render_pulse(old, full=True))

    def test_a_merge_from_before_the_post_proves_nothing(self):
        result = self.pulse(Github({10: [intervention(1, 2, deadline=instant_in(-1))]},
                                   single=merged_pull(5, 3)))
        item = self.only(result)
        self.assertEqual((item.state, item.proofs[0].met), ('MISSED', False))
        self.assertIn('LATE 1h0m', render_pulse(result))

    def test_a_deadline_is_forgiven_two_minutes_and_ages_are_never_negative(self):
        skewed = intervention(1, -1 / 60, deadline=instant_in(1))
        skewed['created_at'] = stamp(END - timedelta(seconds=1))
        late = intervention(2, 1, deadline=instant_in(-1 / 60))
        result = self.pulse(Github({10: [skewed, late]}, single=merged_pull(5, 30)))
        self.assertTrue(all(item.acted_ago_s >= 0 for item in result.interventions))
        self.assertEqual({item.state for item in result.interventions}, {'ACTING'})
        self.assertNotIn('LATE', render_pulse(result))

    def test_an_unread_board_reads_unknown_never_no_recorded_action(self):
        full_page = [post(n, 1, 'CLAIM orchestrator@i-1 lane=beta;') for n in range(100)]
        result = self.pulse(Github({20: full_page}))
        text = render_pulse(result)
        self.assertEqual(result.boards_unread, 1)
        self.assertNotIn('NO RECORDED ACTION', text)
        self.assertIn('acting: unknown', text)
        self.assertIn('NEEDS YOU  unread (1 board)', text)
        self.assertIn('OWED BY OTHERS  unread (1 board)', text)

    def test_a_silent_lane_with_nothing_recorded_says_so_when_every_board_was_read(self):
        result = self.pulse(Github())
        self.assertEqual(rows(result)['lane:alpha'].action, 'NO RECORDED ACTION')
        self.assertIn('NEEDS YOU  no asks \u00b7 3 stalls below have no recorded action',
                      render_pulse(result))

    def test_no_declared_board_is_never_a_healthy_silence(self):
        events = PulseEventsBundle(gaps=('no board declared: wakes, asks and blockers unread',),
                                   boards_unread=None)
        result = document(events=events)
        self.assertEqual(rows(result)['lane:alpha'].state, 'UNKNOWN')
        self.assertIn('NEEDS YOU  unread (no board read)', render_pulse(result))

    def test_a_blocker_joins_only_by_its_exact_receipt(self):
        blocked = linked(3, 3, envelope('alpha-orchestrator', 'BLOCKED', 'Needs a host',
                                        message_id='b1'))
        near = intervention(4, 1, ref=url(33), stall='blocked')
        result = self.pulse(Github({10: [blocked, near]}, single=merged_pull(5, 0.5)))
        self.assertEqual(result.blockers[0].receipt, url(3))
        lines = render_pulse(result).splitlines()
        at = next(i for i, line in enumerate(lines) if 'Needs a host' in line)
        self.assertIn('NO RECORDED ACTION', lines[at + 1])
        joined = intervention(4, 1, ref=url(3), stall='blocked')
        result = self.pulse(Github({10: [blocked, joined]}, single=merged_pull(5, 0.5)))
        self.assertEqual(self.only(result).still, 'blocked')

    def test_a_checkin_blocked_aggregate_with_matching_loop_credits_the_block(self):
        due = instant_in(2)
        body = (
            f'check-in: ok | slot=alpha@2026-12-27T11:00Z | did=1 | blocked=1 | ack=none | next={due}\n\n'
            'run: fixture\n'
            'message_id: s-loop-block\n'
            'from: alpha-orchestrator\n'
            'to: otto-lead\n'
            'type: STATUS\n'
            'reply_to: none\n\n'
            'blocked: 1 — owner base wave gates landing\n'
            f'LOOP: org/app#10:owner-base-wave | PENDING | owner=@owner | receipt={url(3)} '
            f'| expect=owner-merges-base-wave@{due}\n'
        )
        status = linked(3, 1, body, bot=True)
        result = self.pulse(Github({10: [status]}, single=merged_pull(5, 0.5)))
        text = render_pulse(result, viewer='alpha-orchestrator', full=True)
        lines = text.splitlines()
        at = next(i for i, line in enumerate(lines) if 'owner base wave gates landing' in line)
        self.assertNotIn('NO RECORDED ACTION', lines[at + 1])
        self.assertIn('loop (owner)', lines[at + 1])
        self.assertIn('owner merges base wave', lines[at + 1])
        # Control: the exact same blocked=1 check-in without any LOOP line still reads NO RECORDED ACTION.
        bare_body = '\n'.join(line for line in body.splitlines() if not line.startswith('LOOP:')) + '\n'
        bare_result = self.pulse(Github({10: [linked(4, 1, bare_body, bot=True)]},
                                        single=merged_pull(5, 0.5)))
        bare_lines = render_pulse(bare_result, viewer='alpha-orchestrator', full=True).splitlines()
        bare_at = next(i for i, line in enumerate(bare_lines)
                       if 'owner base wave gates landing' in line)
        self.assertIn('NO RECORDED ACTION', bare_lines[bare_at + 1])


class Labels(Case):
    def test_a_receipt_nothing_backs_is_only_reported(self):
        made_up = intervention(1, 1, receipt='https://github.com/org/app/pull/99')
        old = intervention(2, 1, receipt='org/app#98')
        single = {'/repos/org/app/pulls/99': ValueError('not found'),
                  '/repos/org/app/pulls/98': {'created_at': stamp(ago(9))},
                  **merged_pull(5, 30)}
        result = self.pulse(Github({10: [made_up, old]}, single=single))
        self.assertEqual({item.kind_label for item in result.interventions}, {'reported'})

    def test_a_verified_launch_receipt_reads_acted(self):
        single = {'/repos/org/app/actions/runs/7': {'created_at': stamp(ago(1.1))},
                  **merged_pull(5, 30)}
        item = self.only(self.pulse(Github(
            {10: [intervention(1, 1, receipt='https://github.com/org/app/actions/runs/7')]},
            single=single)))
        self.assertEqual(item.kind_label, 'acted')

    def test_delegation_is_asked_only_through_an_open_routed_request(self):
        def records(reply=()):
            request = linked(1, 2, envelope('otto-lead', 'REQUEST', 'Restart it', message_id='r1',
                                            to='beta-orchestrator'))
            return [request, *reply, intervention(3, 1, owner='beta-orchestrator', request='r1')]

        def label(board):
            return self.only(self.pulse(Github({10: board}, single=merged_pull(5, 30))))

        asked = label(records())
        self.assertEqual((asked.kind_label, asked.request_receipt), ('asked', url(1)))
        done = linked(2, 1.5, envelope('beta-orchestrator', 'DONE', 'ok', message_id='d1',
                                       to='otto-lead', reply_to='r1'))
        self.assertEqual(label(records([done])).kind_label, 'reported')
        unrequested = [intervention(3, 1, owner='beta-orchestrator')]
        self.assertEqual(label(unrequested).kind_label, 'reported')

    def test_delegation_is_asked_through_a_ruling_to_the_owner_about_the_same_thing(self):
        def label(kind='RULING', *, to='beta-orchestrator', sender='otto-lead', body='Merge #5 today',
                  hours=1.5, run='fixture'):
            ruling = linked(1, hours, envelope(sender, kind, body, message_id='m1', to=to, run=run))
            record = intervention(3, 1, owner='beta-orchestrator')
            return self.only(self.pulse(Github({10: [ruling, record]}, single=merged_pull(5, 30))))

        asked = label()
        self.assertEqual((asked.kind_label, asked.request_receipt), ('asked', url(1)))
        for change in (dict(kind='NOTE'), dict(to='alpha-orchestrator'), dict(sender='release-lead'),
                       dict(body='Merge #50 today'), dict(hours=5), dict(run='other')):
            with self.subTest(**change):
                self.assertEqual(label(**change).kind_label, 'reported')


class Records(Case):
    def test_an_edited_record_is_unknown(self):
        edited = {**intervention(1, 2), 'updated_at': stamp(ago(1))}
        result = self.pulse(Github({10: [edited]}, single=merged_pull(5, 30)))
        self.assertEqual(self.only(result).state, 'UNKNOWN')
        self.assertIn('record edited, state unknown', render_pulse(result))

    def test_an_edit_cannot_move_a_record_into_another_loop(self):
        hijack = {**intervention(2, 1, origin=url(1)), 'updated_at': stamp(ago(0.5))}
        result = self.pulse(Github({10: [intervention(1, 8), hijack]}, single=merged_pull(5, 30)))
        self.assertEqual({(item.receipt, item.state, item.attempt) for item in result.interventions},
                         {(url(1), 'MISSED', 1), (url(2), 'UNKNOWN', 1)})
        # A repeat naming an edited first attempt still counts it: its address cannot be edited.
        first = {**intervention(1, 8), 'updated_at': stamp(ago(7))}
        item = self.only(self.pulse(Github({10: [first, intervention(2, 2, origin=url(1))]},
                                           single=merged_pull(5, 30))))
        self.assertEqual((item.receipt, item.attempt, item.edited), (url(2), 2, False))

    def test_a_chain_of_repeats_older_than_the_read_never_recounts_from_one(self):
        chain = {f'/repos/org/app/issues/comments/{n}':
                 intervention(n, 110 - 10 * n, origin=url(n - 1) if n > 1 else None)
                 for n in (1, 2, 3)}
        check_in = linked(4, 1, envelope('alpha-orchestrator', 'STATUS',
                                         f'intervention: {url(3)}', message_id='s1'))
        item = self.only(self.pulse(Github({10: [check_in]}, single={**chain, **merged_pull(5, 120)})))
        self.assertEqual((item.receipt, item.origin, item.attempt, item.lineage_unknown),
                         (url(3), url(1), 3, False))
        lost = {**chain, '/repos/org/app/issues/comments/1': ValueError('gone'), **merged_pull(5, 120)}
        result = self.pulse(Github({10: [check_in]}, single=lost))
        item = self.only(result)
        self.assertEqual((item.attempt, item.lineage_unknown), (3, True))
        self.assertIn('try 3+ (lineage unknown)', render_pulse(result))
        self.assertTrue(any(gap.startswith('interventions unread') for gap in result.gaps))

    def test_a_block_that_left_the_read_is_never_counted_as_cleared(self):
        heard = post(2, 0.2, 'CLAIM orchestrator@i-1 lane=alpha;')

        def state(*board, **fields):
            return self.only(self.pulse(Github({10: [*board, heard]}, single=merged_pull(5, 0.5)))).state

        self.assertEqual(state(intervention(1, 2, stall='blocked', ref=url(99))), 'UNKNOWN')
        self.assertEqual(state(intervention(1, 3, stall='blocked', expect='card:a/A-1')), 'UNKNOWN')
        # Naming no block, the record is about the pull request it expects, now merged.
        self.assertEqual(state(intervention(1, 2, stall='blocked')), 'WORKED')
        blocked = linked(3, 3, envelope('alpha-orchestrator', 'BLOCKED', 'Needs a host',
                                        message_id='b1'))
        cleared = linked(4, 0.4, envelope('alpha-orchestrator', 'STATUS', 'resolved: b1',
                                          message_id='s1'))
        self.assertEqual(state(blocked, intervention(1, 2, stall='blocked', ref=url(3)), cleared),
                         'WORKED')

    def test_another_merge_never_clears_the_pull_request_that_is_jammed(self):
        sibling = merged(8, 0.5)
        stuck = review(4, 30, updated_at=ago(1))
        for fields in (dict(ref='org/app#4'), dict(expect='card:a/A-1'), dict(expect='pr:org/app#5')):
            with self.subTest(**fields):
                record = intervention(1, 3, stall='jammed', **fields)
                item = self.only(self.pulse(Github({10: [record]}, single=merged_pull(5, 2)),
                                            changes=[stuck, sibling]))
                self.assertNotEqual(item.state, 'WORKED')
                self.assertEqual(item.still, 'jammed')
        freed = intervention(1, 3, stall='jammed', expect='pr:org/app#4')
        item = self.only(self.pulse(Github({10: [freed]}), changes=[merged(4, 0.5), sibling]))
        self.assertEqual(item.state, 'WORKED')

    def test_a_batch_works_only_when_all_of_it_lands_whatever_else_is_blocked(self):
        numbers = (6500, 6501, 6497, 6502, 6507)
        batch = intervention(1, 3, stall='blocked',
                             expect=' '.join(f'pr:org/app#{n}' for n in numbers))
        other = linked(2, 4, envelope('alpha-orchestrator', 'BLOCKED', 'Fixes wait on a host',
                                      message_id='b1'))

        def item(landed, *board):
            single = {f'/repos/org/app/pulls/{n}': {'merged_at': stamp(ago(1)) if n in landed else None}
                      for n in numbers}
            return self.only(self.pulse(Github({10: [other, batch, *board]}, single=single)))

        worked = item(numbers)
        self.assertEqual((worked.state, worked.still), ('WORKED', ''))
        self.assertEqual(item(numbers[:1]).state, 'ACTING')
        named = linked(3, 0.5, envelope('alpha-orchestrator', 'BLOCKED', '#6497 broke main',
                                        message_id='b2'))
        held = item(numbers, named)
        self.assertEqual((held.state, held.still), ('MISSED', 'blocked'))

    def test_closed_is_proved_only_by_an_unmerged_closure_after_the_post_still_in_force(self):
        def proof(**pull):
            single = {'/repos/org/app/pulls/5': {'state': 'closed', 'merged_at': None,
                                                 'closed_at': stamp(ago(1)), **pull}}
            item = self.only(self.pulse(Github({10: [intervention(1, 2, expect='closed:org/app#5')]},
                                               single=single)))
            self.assertEqual(item.proofs[0].kind, 'closed')
            return item.proofs[0].met

        self.assertIs(proof(), True)
        self.assertIs(proof(closed_at=stamp(ago(3))), False)
        self.assertIs(proof(merged_at=stamp(ago(1))), False)
        self.assertIs(proof(state='open', closed_at=None), False)
        # What the repository read already holds is never read again.
        record = intervention(1, 2, expect='closed:org/app#4')
        for changes in ([review(4, 30)], [merged(4, 1)]):
            with self.subTest(changes=changes):
                reader = Github({10: [record]})
                item = self.only(self.pulse(reader, changes=changes))
                self.assertIs(item.proofs[0].met, False)
                self.assertNotIn('/repos/org/app/pulls/4', reader.paths)

    def test_a_malformed_carry_link_is_reported_without_making_acting_unknown(self):
        check_in = linked(2, 1, envelope(
            'alpha-orchestrator', 'STATUS', 'intervention: https://github.com/org/app/issues/10',
            message_id='s1'))
        record = intervention(3, 1, origin='``')
        result = self.pulse(Github({10: [check_in, record]}, single=merged_pull(5, 30)))
        reported = [gap for gap in result.gaps if gap.startswith('intervention')]
        self.assertEqual(reported, [f"intervention link {url(2)}: 'https://github.com/org/app/issues/10'"
                                    ' is not a board comment permalink'])
        self.assertNotIn('acting: unknown', render_pulse(result))
        self.assertIn('NO RECORDED ACTION', render_pulse(result))

    def test_a_malformed_record_is_a_gap_and_earns_no_credit(self):
        bad = [intervention(1, 1, expect='the lane will recover'),
               intervention(2, 1, expect='ci:org/app'),
               intervention(3, 1, on='lane:nowhere'),
               intervention(4, 1, deadline=instant_in(20))]
        result = self.pulse(Github({10: bad}))
        self.assertEqual(result.interventions, ())
        self.assertEqual(sum(': malformed: ' in gap for gap in result.gaps), 4)
        self.assertEqual(rows(result)['lane:alpha'].action, 'NO RECORDED ACTION')

    def test_attempts_are_counted_from_the_loop_not_declared(self):
        boards = {10: [intervention(1, 8, attempt='9'),
                       intervention(2, 5, origin=url(1)),
                       intervention(3, 2, origin=url(1)),
                       intervention(4, 2, origin=url(1), run='other')]}
        result = self.pulse(Github(boards, single=merged_pull(5, 30)))
        self.assertEqual(sorted((item.run, item.attempt, item.receipt) for item in result.interventions),
                         [('fixture', 3, url(3)), ('other', 1, url(4))])

    def test_a_loop_older_than_the_window_is_carried_by_a_line_naming_it(self):
        first = intervention(1, 30)
        check_in = linked(2, 1, envelope('alpha-orchestrator', 'STATUS',
                                         f'intervention: {url(1)}', message_id='s1'))
        single = {'/repos/org/app/issues/comments/1': first, **merged_pull(5, 40)}
        item = self.only(self.pulse(Github({10: [check_in]}, single=single)))
        self.assertEqual((item.receipt, item.state), (url(1), 'MISSED'))

        lost = self.pulse(Github({10: [check_in]}, single={
            '/repos/org/app/issues/comments/1': ValueError('gone')}))
        self.assertTrue(any(gap.startswith('interventions unread') for gap in lost.gaps))
        self.assertNotIn('NO RECORDED ACTION', render_pulse(lost))
        self.assertIn('acting: unknown', render_pulse(lost))

    def test_a_bulleted_or_indented_intervention_line_still_carries_the_loop(self):
        # ``intervention:`` is the recommended spelling, but a post that marks the
        # carry with a leading bullet or indent must still hold the loop open: the
        # older post is 30h out, so only the naming line keeps it in the record.
        first = intervention(1, 30)
        single = {'/repos/org/app/issues/comments/1': first, **merged_pull(5, 40)}
        for line in (f'- intervention: {url(1)}', f'  intervention: {url(1)}'):
            with self.subTest(line=line):
                check_in = linked(2, 1, envelope('alpha-orchestrator', 'STATUS', line,
                                                 message_id='s1'))
                item = self.only(self.pulse(Github({10: [check_in]}, single=single)))
                self.assertEqual((item.receipt, item.state), (url(1), 'MISSED'))

    def test_a_board_post_cannot_prove_its_own_card(self):
        started = linked(2, 0.5, envelope('alpha-orchestrator', 'GO', 'task: A-2', message_id='g1'))
        claimed = intervention(1, 1, expect='card:a/A-2', on='project:a')
        item = self.only(self.pulse(Github({10: [claimed, started]})))
        self.assertIsNot(item.proofs[0].met, True)


class BubbleUp(Case):
    def test_a_stalled_child_shows_under_a_parent_that_a_sibling_keeps_moving(self):
        graph_ = ScopeGraph('workspace:w', {'release:r': ['lane:alpha']},
                            {'lane:alpha': ['project:a', 'project:b']},
                            {'project:a': ['task:a/A-1'], 'project:b': ['task:b/B-1']})
        boards = {10: [intervention(1, 4, on='project:b', deadline=instant_in(-1 / 3))]}
        changes = [merged(8, 0.5, 'task:a/A-1')]
        _, records, _ = workspace_scope_graph(self.workspace)
        events = collect_pulse_events(
            self.workspace, graph=graph_, changes=changes, since=SINCE, end=END,
            read=Github(boards, single=merged_pull(5, 30)), records=records,
            board_codec=_board_codec(self.workspace))
        result = build_pulse(graph_, end=END, events=events, changes=changes)
        self.assertEqual(rows(result)['lane:alpha'].state, 'MOVING')
        self.assertIn('\u21b3 project:b still quiet \u00b7 reported 4h0m ago \u00b7 try 1 \u00b7 LATE 20m',
                      render_pulse(result))

    def test_the_moving_threshold_does_not_follow_the_requested_columns(self):
        for windows in (('1h', '24h'), ('1h', '3h', '24h'), ('30m', '24h')):
            with self.subTest(windows=windows):
                state = rows(document([merged(1, 2)], windows=windows))['lane:alpha'].state
                self.assertEqual(state, 'MOVING')
                state = rows(document([merged(1, 5)], windows=windows))['lane:alpha'].state
                self.assertNotEqual(state, 'MOVING')
        self.assertEqual(rows(document([merged(1, 5)], windows=('24h',)))['lane:alpha'].state,
                         'MOVING')


class Budget(Case):
    def test_a_crowded_workspace_folds_within_the_budget_and_keeps_late_first(self):
        # ``alpha`` keeps the fixture's declared board; the rest only fill the rollup.
        names = ['lane:alpha', *(f'lane:l{n:02}' for n in range(1, 30))]
        lanes = {name: [f'project:p{n:02}'] for n, name in enumerate(names)}
        graph_ = ScopeGraph('workspace:w', {'release:r': list(lanes)}, lanes,
                            {f'project:p{n:02}': [] for n in range(30)})
        boards = {10: [intervention(n, 4, on=name, deadline=instant_in(-1 if n == 0 else 1),
                                    do='x' * 300)
                       for n, name in enumerate(names)]}
        _, records, _ = workspace_scope_graph(self.workspace)
        events = collect_pulse_events(
            self.workspace, graph=graph_, changes=[], since=SINCE, end=END,
            read=Github(boards, single=merged_pull(5, 30)), records=records,
            board_codec=_board_codec(self.workspace))
        events = replace(events, last_heard=tuple((lane, ago(5).isoformat()) for lane in lanes),
                         listening=frozenset(lanes),
                         blockers=tuple(BlockerItem('org/app#10', 'lane:alpha', 'b' * 200, 'x',
                                                    ago(1).isoformat(), receipt=url(n))
                                        for n in range(100, 120)))
        result = build_pulse(graph_, end=END, events=events,
                             changes=[merged(n, n / 40, 'task:p00/x') for n in range(1, 300)])
        text = render_pulse(result)
        self.assertLessEqual(len(text.splitlines()), HEIGHT)
        self.assertTrue(all(len(line) <= WIDTH for line in text.splitlines()), text)
        self.assertIn('FOLDED  ', text)
        self.assertIn('LATE 1h0m', text)
        self.assertGreater(len(render_pulse(result, full=True).splitlines()), HEIGHT)
        self.assertLess(len(result.to_json().encode()), 100_000)

    def test_only_the_emitted_copy_is_trimmed_to_the_size_bound(self):
        events = self.collect(Github({10: [intervention(1, 1)]}, single=merged_pull(5, 30)))
        item = events.interventions[0]
        many = tuple(replace(item, id=f'fixture|{n}', do='d' * 160) for n in range(2000))
        changes = [merged(n, n / 100, title='t' * 200) for n in range(1, 700)]
        result = build_pulse(self.graph, end=END, events=replace(events, interventions=many),
                             changes=changes)
        emitted = result.to_json()
        self.assertLess(len(emitted.encode()), 100_000)
        document = json.loads(emitted)
        self.assertTrue(any(gap.startswith('size bound: ') for gap in document['gaps']))
        kept = {entry['id'] for entry in document.get('interventions', ())}
        for row in (document['summary'], *document['children']):
            self.assertLessEqual(set(row['action_ids']), kept)
        self.assertEqual(document['summary']['windows'][-1]['merged_product'], 699)
        self.assertEqual((len(result.changes), len(result.interventions)), (699, 2000))
        self.assertIn('LANDED  699 = 699 product + 0 records', render_pulse(result))


class EveryIntervention(Case):
    """The count line and ``--interventions``: every state, at every zoom, unread never zero."""

    def count_line(self, result):
        line, = [line for line in render_pulse(result).splitlines()
                 if line.startswith('Interventions')]
        return line.removeprefix('Interventions').strip()

    def mixed(self):
        """One record in each state: two on a silent lane, one on a heard one, one edited."""
        board = [intervention(1, 1),
                 intervention(2, 2, expect='pr:org/app#6'),
                 intervention(3, 2, on='lane:beta', expect='pr:org/app#7'),
                 {**intervention(4, 3), 'updated_at': stamp(ago(1))},
                 post(9, 0.2, 'CLAIM orchestrator@i-1 lane=beta;')]
        single = {**merged_pull(5, 30), **merged_pull(6, 38 / 60), **merged_pull(7, 1)}
        return Github({10: board}, single=single)

    def test_a_worked_fix_on_a_moving_lane_is_counted_and_listed_at_every_zoom(self):
        heard = post(2, 0.2, 'CLAIM orchestrator@i-1 lane=alpha;')
        for scope in (None, 'lane:alpha'):
            with self.subTest(scope=scope):
                result = self.pulse(Github({10: [intervention(1, 5), heard]},
                                           single=merged_pull(5, 4)),
                                    changes=[merged(8, 0.5, 'task:a/A-1')], scope=scope)
                self.assertEqual(rows(result)['lane:alpha'].state, 'MOVING')
                # Old enough that no row prints it; the count and the list still do.
                self.assertNotIn('WORKED, fix landed', render_pulse(result))
                self.assertEqual(self.count_line(result),
                                 '0 ACTING \u00b7 0 MISSED \u00b7 1 WORKED \u00b7 0 UNKNOWN')
                listed = render_interventions(result)
                self.assertIn('WORKED   lane:alpha \u00b7 otto-lead \u2192 otto-lead', listed)
                self.assertIn('fix landed 4h0m ago', listed)
                self.assertIn(f'  link   {url(1)}', listed)

    def test_the_four_states_stay_distinct_and_list_what_failed_first(self):
        result = self.pulse(self.mixed())
        self.assertEqual(self.count_line(result),
                         '1 ACTING \u00b7 1 MISSED \u00b7 1 WORKED \u00b7 1 UNKNOWN')
        listed = render_interventions(result)
        heads = [line.split()[0] for line in listed.splitlines()
                 if line.startswith(('MISSED', 'ACTING', 'UNKNOWN', 'WORKED'))]
        self.assertEqual(heads, ['MISSED', 'ACTING', 'UNKNOWN', 'WORKED'])
        # A landed fix with the stall still holding is missed, though its deadline is not up.
        missed = listed[listed.index('MISSED   '):listed.index('ACTING   ')]
        self.assertIn('due in 4h0m', missed)
        self.assertIn('  do     restart the dispatcher', missed)
        self.assertIn('  proof  pr:org/app#6 met \u00b7 still silent', missed)
        self.assertEqual(render_interventions(result.to_dict()), listed)

    def test_an_unread_board_is_never_counted_as_no_interventions(self):
        full_page = [post(n, 1, 'CLAIM orchestrator@i-1 lane=beta;') for n in range(100)]
        nothing = self.pulse(Github({20: full_page}))
        self.assertEqual(self.count_line(nothing), 'unread (1 board)')
        self.assertIn('\nunread (1 board)', render_interventions(nothing))
        some = self.pulse(Github({10: [intervention(1, 1)], 20: full_page},
                                 single=merged_pull(5, 30)))
        self.assertEqual(self.count_line(some), '\u22651 ACTING \u00b7 unread (1 board)')
        none = document(events=PulseEventsBundle(boards_unread=None))
        self.assertEqual(self.count_line(none), 'unread (no board read)')

    def test_the_command_lists_them_and_the_json_already_holds_them(self):
        reader = self.mixed()
        outputs = []
        for flags in (('--interventions',), ('--interventions', '--json')):
            out = io.StringIO()
            with mock.patch('otto.gh.read', side_effect=lambda path, **_: reader(path)), \
                    redirect_stdout(out), redirect_stderr(io.StringIO()):
                status = main(['--root', str(self.root), 'pulse', '--at', END.isoformat(), *flags])
            self.assertEqual(status, 0)
            outputs.append(out.getvalue())
        text, emitted = outputs
        self.assertTrue(text.startswith('interventions \u00b7 workspace:'), text)
        self.assertEqual({row['receipt'] for row in json.loads(emitted)['interventions']},
                         {url(n) for n in (1, 2, 3, 4)})
        for number in (1, 2, 3, 4):
            self.assertIn(f'  link   {url(number)}', text)


class Bottlenecked(Case):
    def test_a_bottleneck_holds_by_its_exact_id_while_the_lane_reads_moving(self):
        ident = 'ready:lane:alpha'
        boards = {10: [intervention(1, 2, stall=f'bottleneck {ident}')]}
        changes = [merged(1, 0.5)]

        def ready(count):
            cards = {f'task:a/R-{n}': pulse_flow.CardFact('READY') for n in range(count)}
            return pulse_flow.Inventory(cards, observed=frozenset({'project:a'}))

        def judged(count, **facts):
            events = self.collect(Github(boards, single=merged_pull(5, 1)), changes=changes)
            return build_pulse(self.graph, end=END, changes=changes, inventory=ready(count),
                               events=replace(events, **{'starts_unread': frozenset(), **facts}))

        held = judged(12)
        item, lane = self.only(held), rows(held)['lane:alpha']
        self.assertEqual((lane.state, item.state, item.still), ('MOVING', 'MISSED', 'bottleneck'))
        self.assertIn(item.id, lane.action_ids)
        text = render_pulse(held).splitlines()
        entry = next(n for n, line in enumerate(text) if line.lstrip().startswith('READY'))
        self.assertIn('try 1 \u00b7 fix landed', text[entry + 1])
        self.assertEqual(sum('try 1' in line for line in text), 1)
        self.assertEqual(self.only(judged(2)).state, 'WORKED')
        unread = self.pulse(Github(boards, single=merged_pull(5, 1)), changes=changes)
        self.assertEqual(self.only(unread).state, 'UNKNOWN')
        takers = judged(2, starts_unread=frozenset({'project:a'}))
        self.assertEqual(self.only(takers).state, 'UNKNOWN')

    def test_an_unread_review_queue_never_reads_cleared(self):
        boards = {10: [intervention(1, 2, stall='bottleneck review:lane:alpha@bob')]}
        reader = Github(boards, single=merged_pull(5, 1))

        def state(changes=(), **inputs):
            return self.only(self.pulse(reader, changes=changes, **inputs)).state

        self.assertEqual(state(), 'WORKED')
        self.assertEqual(state(errors=['org/app: open review state unread: denied']), 'UNKNOWN')
        # Over REST mergeability and checks are unread: the five may still wait on bob.
        rest = [review(n, 1, requested_reviewers=('bob',), reviewers_complete=True)
                for n in range(20, 25)]
        self.assertEqual(state(rest), 'UNKNOWN')

    def test_a_gate_reads_cleared_only_when_gate_evidence_was_read(self):
        boards = {10: [intervention(1, 2, stall='bottleneck gate:release:r|native-consumer')]}
        reader = Github(boards, single=merged_pull(5, 1))
        self.assertEqual(self.only(self.pulse(reader)).state, 'WORKED')
        scope_graph, records, _ = workspace_scope_graph(self.workspace)
        events = collect_pulse_events(
            self.workspace, graph=self.graph, changes=[], since=SINCE, end=END, read=reader,
            records=records, board_codec=replace(_board_codec(self.workspace), evidence=None))
        self.assertEqual(self.only(build_pulse(self.graph, end=END, events=events)).state,
                         'UNKNOWN')


class Authority(Case):
    def test_a_shared_bot_cannot_speak_as_the_owner_or_close_an_owner_block(self):
        block = envelope('alpha-orchestrator', 'BLOCKED', 'Needs money', message_id='m1', to='owner')
        def ruling(sender):
            return envelope(sender, 'RULING', 'Spend it\nresolved: m1', message_id='m2', reply_to='m1')

        unblock = envelope('alpha-orchestrator', 'STATUS', 'resolved: m1', message_id='s')
        boards = {10: [linked(1, 3, block, bot=True),
                       linked(2, 2, ruling('owner'), bot=True),
                       linked(3, 2, ruling('boss'), bot=True),
                       linked(4, 2, ruling('otto-lead'), bot=True),
                       linked(5, 1, unblock, bot=True)]}
        self.assertFalse(self.collect(Github(boards)).blockers[0].resolved)
        boards[10].append(post(6, 0.5, ruling('owner'), author='boss', association='OWNER'))
        self.assertTrue(self.collect(Github(boards)).blockers[0].resolved)

    def test_loop_owners_split_on_plus_and_shared_receipts_stay_separate(self):
        line = 'LOOP: {} | PENDING | owner=@boss+otto-lead | receipt=' + url(9) + ' | expect=rule'
        ledger = envelope('otto-lead', 'STATUS', '\n'.join(map(line.format, ('#422/81', '#422/82'))),
                          message_id='l1')
        other = envelope('otto-lead', 'STATUS', line.format('#422/83'), message_id='l2',
                         run='second')
        events = self.collect(Github({10: [linked(1, 2, ledger), linked(2, 1, other)]}))
        self.assertEqual(sorted((a.id, a.owners) for a in events.asks),
                         [(f'org/app#422/8{n}', ('owner', 'otto-lead')) for n in (1, 2, 3)])

    def test_another_repositorys_number_is_not_the_awaiting_pull_request(self):
        pull = dict(title='t', url='u', owner='lane:alpha', since=ago(1))
        posted = AskItem(owners=('owner',), scope=None, subject='s', action='merge other#7',
                         ref='org/other#7', id='org/other#7')
        asks = _with_awaiting([posted], ['org/app#7'], {'org/app#7': pull, 'org/other#7': pull},
                              END, 'w')
        self.assertEqual(sorted(ask.ref for ask in asks), ['org/app#7', 'org/other#7'])

    def test_an_ask_that_only_names_the_owner_a_watcher_stays_its_leads(self):
        pull = dict(title='t', url='u', owner='lane:alpha', since=ago(1))
        theirs = AskItem(owners=('alpha-orchestrator', 'owner'), scope=None, subject='s',
                         action='fix #7', ref='org/app#7', id='org/app#7:fix')
        asks = _with_awaiting([theirs], ['org/app#7'], {'org/app#7': pull}, END, 'w')
        self.assertEqual(asks[0], theirs)
        self.assertEqual([(ask.lead, ask.action, ask.ref) for ask in asks[1:]],
                         [('owner', 'review and merge', 'org/app#7')])


class Viewer(Case):
    def resolve(self, name):
        scope_graph, records, _ = workspace_scope_graph(self.workspace)
        return resolve_viewer(self.workspace, scope_graph, records, _board_codec(self.workspace), name)

    def test_lane_ids_alias_their_orchestrator_and_real_roles_pass(self):
        for name, role in (('alpha', 'alpha-orchestrator'), ('lane:beta', 'beta-orchestrator'),
                           ('alpha-orchestrator', 'alpha-orchestrator'), ('owner', 'owner'),
                           ('chairman', 'chairman'), ('@boss', 'owner'),
                           ('project-manager', 'project-manager'),
                           ('@peteromallet', 'peteromallet'), ('otto-lead', 'otto-lead'),
                           ('release-19-lead', 'release-19-lead')):
            with self.subTest(name=name):
                self.assertEqual(self.resolve(name), role)
        for name in ('bogus', 'alph', 'gamma-orchestrator'):
            with self.subTest(name=name), self.assertRaises(UnknownViewer):
                self.resolve(name)

    def test_the_command_refuses_an_unknown_role_before_reading_github(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch('otto.gh.read', side_effect=AssertionError('read')), \
                redirect_stdout(out), redirect_stderr(err):
            status = main(['--root', str(self.root), 'pulse', '--for', 'bogus'])
        self.assertEqual((status, out.getvalue()), (2, ''))
        self.assertIn("unknown role 'bogus'", err.getvalue())

    def test_empty_lane_graph_names_workspace_root_and_scope_counts_on_unknown_role(self):
        empty = ScopeGraph(
            'workspace:' + self.workspace.name,
            {'release:r1': ()},
            {},
            {'project:p1': ()},
            {},
            {},
        )
        with self.assertRaises(UnknownViewer) as raised:
            resolve_viewer(self.workspace, empty, {}, _board_codec(self.workspace),
                           'timeline-integration-orchestrator')
        detail = str(raised.exception)
        self.assertIn('none declared;', detail)
        self.assertIn(f'workspace={self.workspace.name}', detail)
        self.assertIn(f'root={self.workspace.root}', detail)
        self.assertIn('releases=1 lanes=0 projects=1', detail)
        with self.assertRaises(UnknownViewer) as populated:
            self.resolve('gamma-orchestrator')
        self.assertIn('(alpha, beta)', str(populated.exception))
        self.assertNotIn('none declared', str(populated.exception))


class BoardType(unittest.TestCase):
    BODY = ('on: lane:alpha\nstall: silent\ndo: restart it\nexpect: pr:org/app#5\n'
            f'deadline: {instant_in(2)}\n')

    def test_a_repeat_is_checked_against_a_board_longer_than_a_thousand_comments(self):
        def comment(number, body='chatter'):
            return dict(body=body, html_url=url(number), created_at=stamp(ago(5 - number / 10_000)),
                        author_association='MEMBER')

        def record(do, **extra):
            fields = self.BODY.replace('restart it', do) + ''.join(
                f'{name}: {value}\n' for name, value in extra.items())
            return BoardMessage('r', do.replace(' ', '-'), 'a', 'all', 'INTERVENTION', None, fields)

        first = comment(1, format_message(record('restart it')))
        rows = [first, *(comment(n) for n in range(2, 1300)),
                comment(1300, format_message(record('replace it', origin=url(1))))]

        def read(path):
            if path.endswith('/issues/comments/1'):
                return first
            page = int(path.rpartition('page=')[2])
            return rows[(page - 1) * 100:page * 100]

        repeat = record('page the owner', origin=url(1))
        with mock.patch('otto.gh.read', side_effect=read):
            prior = _intervention_history('org/app', 10, repeat, None)
        self.assertEqual([item['do'] for item in prior], ['restart it', 'replace it'])
        with mock.patch('otto.gh.read', side_effect=ValueError('offline')), \
                self.assertRaisesRegex(ValueError, 'earlier attempts unread'):
            _intervention_history('org/app', 10, repeat, None)

    def test_an_intervention_round_trips_and_is_never_an_ask(self):
        self.assertIn('INTERVENTION', board_types())
        message = BoardMessage('r', 'm', 'a', 'owner', 'INTERVENTION', None, self.BODY)
        self.assertEqual(parse_message(format_message(message)), message)
        self.assertFalse(lead_digest._is_ask('INTERVENTION', 'otto-lead'))

    def test_the_write_lint_refuses_what_no_reader_could_verify(self):
        def problems(**changed):
            fields = {'on': 'lane:alpha', 'stall': 'silent', 'do': 'restart it',
                      'expect': 'card:a/A-1', 'deadline': instant_in(2), **changed}
            return lint_intervention(fields, now=END)[0]

        self.assertEqual(problems(), [])
        for changed in ({'expect': 'it recovers'}, {'expect': 'tag:v1'}, {'deadline': instant_in(13)},
                        {'deadline': 'soon'}, {'deadline': instant_in(-1)}, {'do': ''}):
            with self.subTest(changed=changed):
                self.assertTrue(problems(**changed))

    def test_a_repeat_after_a_miss_must_change_and_the_third_is_warned(self):
        def authored(do, **extra):
            body = self.BODY.replace('restart it', do) + ''.join(
                f'{name}: {value}\n' for name, value in extra.items())
            return BoardMessage('r', 'm9', 'anyone', 'all', 'INTERVENTION', None, body)

        earlier = [(format_message(replace(authored('restart it'), message_id=f'm{n}', body=(
            self.BODY.replace(instant_in(2), instant_in(-1))
            + (f'origin: {url(1)}\n' if n > 1 else '')))), url(n), ago(3 - n / 10))
            for n in (1, 2)]
        prior = intervention_history(earlier, run='r', origin=url(1))
        self.assertEqual(len(prior), 2)
        problems, warnings = lint_authored_intervention(authored('restart it'), now=END, prior=prior)
        self.assertEqual((len(problems), len(warnings)), (1, 1))
        self.assertIn('attempt 3', warnings[0])
        problems, _ = lint_authored_intervention(authored('replace the host'), now=END, prior=prior)
        self.assertEqual(problems, [])
        self.assertEqual(intervention_history(earlier, run='other', origin=url(1)), [])


if __name__ == '__main__':
    unittest.main()
