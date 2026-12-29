"""Accountability uses scoped positive evidence and refuses to infer stalls from gaps."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from otto.packs.delivery.dispatch_types import Card, ScopeGraph, TaskState
from otto.pulse_accountability import AccountabilityRecord, assess_projects
from otto.pulse_events import AskItem, CardCheckpoint, CardRow, PulseEventsBundle, StaleWait
from otto.surfaces import Change


END = datetime(2026, 12, 29, tzinfo=timezone.utc)
PROJECT = 'project:contact-app'
LANE = 'lane:runtime'
OTHER = 'project:runtime'
FIRST = 'task:contact-app/CA-1'
LATER = 'task:contact-app/CA-2'
PROJECT_RECORD = 'projects/contact-app/plan.md'
LANE_RECORD = 'releases/platform/briefs/runtime.md'


def task(key, *, needs=(), readiness='READY', lifecycle='open'):
    return TaskState(key, card=Card(key, 'projects/contact-app/tasks.md', '', '', None, None,
                                    dependencies=needs), readiness=readiness, lifecycle=lifecycle)


def project_record(**fields):
    return AccountabilityRecord('active', 'active', {'Owner': '@alice', **fields}, PROJECT_RECORD)


class ProjectAccountabilityTests(unittest.TestCase):
    def assess(self, *, graph=None, record=None, events=None, tasks=None, coverage=True,
               opened=None, merged=None, row_state='QUIET', last_heard_s=None):
        graph = graph or ScopeGraph('workspace:test', {}, {LANE: (OTHER,)},
                                    {PROJECT: (FIRST, LATER), OTHER: ()})
        records = {PROJECT: record or project_record(), LANE: AccountabilityRecord(
            'running', 'active', {}, LANE_RECORD, ('runtime-orchestrator',),
            '[#590](https://github.com/acme/otto/issues/590). '
            'The Lead coordinates on [#174](https://github.com/acme/otto/issues/174).')}
        return assess_projects(
            graph, projects=(PROJECT,), records=records, events=events or PulseEventsBundle(),
            tasks={FIRST: task(FIRST), LATER: task(LATER, needs=(FIRST,), readiness='WAITING')}
            if tasks is None else tasks, observed={PROJECT}, opened=opened or {}, merged=merged or {},
            row_for=lambda scope: SimpleNamespace(state=row_state, last_heard_s=last_heard_s),
            coverage={PROJECT: coverage}, recent=END - timedelta(hours=3), end=END)

    def test_owner_of_a_different_lane_is_actionable_with_partial_coverage(self):
        row, = self.assess(coverage=False, record=project_record(**{
            'Owner': 'the `runtime-orchestrator` lane holder ([#590](https://github.com/acme/otto/issues/590)); '
                     'the Lead keeps placement',
            'Waiting on': 'staging access and a production decision for CA-2',
        }))
        self.assertEqual((row.kind, row.owner, row.lane), ('ownership', 'runtime-orchestrator', LANE))
        self.assertEqual(row.refs, (PROJECT_RECORD, LANE_RECORD, 'acme/otto#590'))
        self.assertTrue(row.attention)

    def test_the_same_named_holder_covers_a_project_in_the_lane_brief(self):
        graph = ScopeGraph('workspace:test', {}, {LANE: (PROJECT, OTHER)},
                           {PROJECT: (FIRST, LATER), OTHER: ()})
        row, = self.assess(graph=graph, record=project_record(**{
            'Owner': '`runtime-orchestrator`', 'Next action': 'Start CA-1 after the handoff',
        }))
        self.assertEqual((row.state, row.owner, row.lane), ('accounted', 'runtime-orchestrator', LANE))
        self.assertFalse(row.attention)

    def test_missing_ownership_is_visible_even_without_a_board_read(self):
        row, = self.assess(coverage=False, record=project_record(Owner='Unassigned'))
        self.assertEqual(row.kind, 'ownership')
        self.assertIn('no recorded owner or lane', row.reason)

    def test_direct_ownership_and_explicit_parks_do_not_require_lane_placement(self):
        direct, = self.assess(record=project_record(**{'Next action': 'Start CA-1'}), coverage=False)
        self.assertEqual((direct.state, direct.owner, direct.action), ('accounted', '@alice', 'Start CA-1'))
        park, = self.assess(record=project_record(Owner='Unassigned', Hold='Parked until the owner releases it'))
        self.assertEqual(park.state, 'parked')
        self.assertFalse(park.attention)
        for status in ('queued', 'paused', 'done', 'cancelled'):
            with self.subTest(status=status):
                self.assertEqual(self.assess(record=replace(project_record(), status=status, category=None)), ())

    def test_partial_or_negative_hold_does_not_park_independent_work(self):
        for fields in ({'Hold': 'No'}, {'Parked': 'false'}, {'Hold': 'Only CA-2 is on hold'},
                       {'Waiting on': 'CA-1 starts **now, in parallel**. CA-2 is blocked.'},
                       {'Waiting on': 'CA-2 is blocked. CA-1 can proceed.'}):
            with self.subTest(fields=fields):
                row, = self.assess(record=project_record(**fields), row_state='NEEDS YOU')
                self.assertEqual(row.kind, 'handoff')

    def test_wait_must_cover_the_current_frontier(self):
        later = AskItem(('ops',), PROJECT, 'Staging access for CA-2', 'Grant access', receipt='receipt-later')
        row, = self.assess(events=PulseEventsBundle(parked=(later,)), row_state='GATED',
                           record=project_record(**{'Waiting on': 'Staging access for CA-2'}))
        self.assertEqual(row.kind, 'handoff')
        self.assertEqual(row.refs, (PROJECT_RECORD, FIRST))
        self.assertIn('leaves ready work', row.reason)
        current = AskItem(('ops',), FIRST, 'Sandbox setup', 'Grant access', receipt='receipt-current')
        waiting, = self.assess(events=PulseEventsBundle(parked=(later, current)))
        self.assertEqual((waiting.state, waiting.owner, waiting.refs),
                         ('waiting', 'ops', (PROJECT_RECORD, 'receipt-current')))
        partial = {FIRST: task(FIRST), LATER: task(LATER)}
        both_ready, = self.assess(events=PulseEventsBundle(parked=(current,)), tasks=partial)
        self.assertEqual(both_ready.kind, 'handoff')

    def test_no_idle_claim_with_unread_delivery_tasks_or_starts(self):
        unread_events = PulseEventsBundle(starts_unread=frozenset((PROJECT,)))
        for options in ({'coverage': False}, {'tasks': {}}, {'events': unread_events}):
            with self.subTest(options=options):
                row, = self.assess(**options)
                self.assertEqual(row.state, 'unknown')
                self.assertFalse(row.attention)
        supported = AskItem(('ops',), FIRST, 'Sandbox setup', 'Grant access', receipt='receipt-current')
        wait, = self.assess(events=replace(unread_events, parked=(supported,)), coverage=False)
        self.assertEqual(wait.state, 'waiting')

    def test_age_with_no_review_mover_and_a_supported_handoff(self):
        change = Change('acme/otto#601', 'in-review', END - timedelta(hours=30), FIRST)
        row, = self.assess(opened={change.id: change})
        self.assertEqual(row.kind, 'handoff')
        self.assertIn(change.id, row.refs)
        out, = self.assess(opened={change.id: change}, coverage=False)
        self.assertEqual(out.state, 'unknown')
        assigned, = self.assess(opened={change.id: replace(change, requested_reviewers=('sam',))})
        self.assertEqual((assigned.state, assigned.owner), ('waiting', 'sam'))
        scoped_to_lane = AskItem(('sam',), LANE, 'Review the head', 'Review', ref=change.id,
                                 receipt='receipt-review')
        posted, = self.assess(opened={change.id: change}, events=PulseEventsBundle(asks=(scoped_to_lane,)))
        self.assertEqual((posted.state, posted.owner, posted.refs),
                         ('waiting', 'sam', (PROJECT_RECORD, 'receipt-review')))

    def test_unticked_landing_and_closed_ledger_are_record_drift(self):
        landed = CardCheckpoint('CA-1', PROJECT, 'landed', at=(END - timedelta(hours=24)).isoformat(),
                                pr='acme/otto#601')
        cards = (CardRow(FIRST, PROJECT, 'landed', False), CardRow(LATER, PROJECT, 'todo', False))
        events = PulseEventsBundle(cards=cards, checkpoints=(landed,), starts_unread=frozenset((PROJECT,)))
        row, = self.assess(events=events)
        self.assertEqual((row.kind, row.refs), ('drift', (PROJECT_RECORD, 'acme/otto#601')))
        self.assertIn('Landed work', row.reason)
        plan = replace(project_record(**{'Waiting on': 'CA-1 needs review', 'Status': 'Active'}),
                       status=None, category=None)
        stale, = self.assess(record=plan, events=events)
        self.assertEqual(stale, row)
        done = {key: task(key, lifecycle='done', readiness='DONE') for key in (FIRST, LATER)}
        closed, = self.assess(tasks=done, events=events)
        self.assertEqual(closed.kind, 'drift')
        self.assertIn('task ledger closed', closed.reason)

    def test_ticked_card_with_a_live_product_review_is_a_positive_contradiction(self):
        change = Change('acme/otto#601', 'in-review', END - timedelta(hours=2), FIRST)
        cards = (CardRow(FIRST, PROJECT, 'in_review', True),)
        row, = self.assess(coverage=False, opened={change.id: change}, events=PulseEventsBundle(cards=cards))
        self.assertEqual((row.kind, row.refs), ('drift', (PROJECT_RECORD, FIRST, change.id)))

    def test_stale_wait_is_material_only_when_it_is_still_the_current_explanation(self):
        stale = StaleWait(PROJECT, 'acme/otto#601', (END - timedelta(hours=27)).isoformat(), PROJECT_RECORD)
        record = project_record(**{'Waiting on': 'CA-1 waits on #601'})
        row, = self.assess(record=record, events=PulseEventsBundle(stale_waits=(stale,)))
        self.assertEqual(row.kind, 'drift')
        current = AskItem(('ops',), FIRST, 'Sandbox setup', 'Grant access', receipt='receipt-current')
        covered, = self.assess(record=record, events=PulseEventsBundle(stale_waits=(stale,), parked=(current,)))
        self.assertEqual(covered.state, 'waiting')

    def test_movement_and_a_recent_check_in_keep_ready_work_from_alerting(self):
        change = Change('acme/otto#601', 'accepted', END - timedelta(hours=2), FIRST)
        moved, = self.assess(merged={change.id: change}, coverage=False)
        self.assertEqual(moved.state, 'moving')
        heard, = self.assess(row_state='IDLE', last_heard_s=60)
        self.assertEqual(heard.state, 'accounted')
        quiet, = self.assess(row_state='IDLE', last_heard_s=25 * 60 * 60)
        self.assertEqual(quiet.kind, 'handoff')


if __name__ == '__main__':
    unittest.main()
