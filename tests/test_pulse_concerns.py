"""One concern survives changes of zoom without changing authority or delivery totals."""
from dataclasses import replace
from datetime import timedelta
import json
import unittest

from otto.packs.delivery.dispatch_types import ScopeGraph, TaskState
from otto.pulse import build_pulse
from otto.pulse_accountability import AccountabilityRecord
from otto.pulse_claims import BoardClaim, Explanation
from otto.pulse_events import CardCheckpoint, CardRow, PulseEventsBundle
from otto.pulse_render import render_pulse
from otto.surfaces import Change, instant

END = instant('2026-12-29T04:00Z')
GRAPH = ScopeGraph('workspace:w', {'release:one': ('lane:ops',)}, {'lane:ops': ('project:widget',),
                   'lane:elsewhere': ()}, {'project:widget': ('task:widget/T1',),
                                            'project:aux': ('task:aux/T2',)})
RECORDS = {
    'lane:ops': AccountabilityRecord('running', 'active', {}, 'brief.md', ('ops-orchestrator',)),
    'project:widget': AccountabilityRecord('active', 'active', {'Owner': 'ops-orchestrator'}, 'w.md'),
    'project:aux': AccountabilityRecord('active', 'active',
                                         {'Owner': 'ops-orchestrator, the lane holder'}, 'a.md'),
}
EXPLANATION = Explanation('handoff:project:widget', 'ops-orchestrator', 'Test venue reserved',
                          'https://github.com/acme/app/issues/1#issuecomment-1',
                          '2026-12-29T06:00Z', '2026-12-29T03:00Z',
                          'https://github.com/acme/app/issues/1#issuecomment-2', 'lane:ops', True)


def read(scope=None, *, graph=GRAPH, events=None, changes=(), end=END):
    tasks = {key: TaskState(key, readiness='READY') for key in graph.tasks_for(graph.workspace)}
    return build_pulse(graph, end=end, scope=scope, events=events, changes=changes, tasks=tasks,
                       records=RECORDS, observed=frozenset(graph.project_tasks))


class ConcernIntegration(unittest.TestCase):
    def test_missing_membership_visible_to_both_readers_without_changing_totals(self):
        movement = Change('acme/app#1', 'live', END - timedelta(minutes=5), 'task:widget/T1')
        for scope in (None, 'release:one', 'lane:ops', 'project:aux'):
            with self.subTest(scope=scope):
                doc = read(scope, changes=(movement,))
                concern, = doc.concerns
                self.assertEqual(concern.id, 'ownership:project:aux')
                self.assertIn('project:aux', render_pulse(doc))
                self.assertEqual(concern.refs, ('a.md', 'brief.md'))
                self.assertEqual(json.loads(doc.to_json())['concerns'][0]['id'], concern.id)
                if scope != 'project:aux':
                    self.assertEqual(doc.summary.state, 'MOVING')
                if scope in ('release:one', 'lane:ops'):
                    self.assertNotIn('project:aux', doc.accountability)
                    self.assertNotIn('project:aux', {c.scope for c in doc.children})
        self.assertFalse(read('lane:elsewhere').concerns)

    def test_wrong_lane_still_reaches_the_holder_after_placement_elsewhere(self):
        graph = replace(GRAPH, lane_projects={'lane:ops': ('project:widget',),
                                             'lane:elsewhere': ('project:aux',)})
        self.assertIn('ownership:project:aux', [c.id for c in read('lane:ops', graph=graph).concerns])

    def test_delegating_a_track_is_not_a_lane_assignment(self):
        graph = replace(GRAPH, lane_projects={'lane:ops': ('project:widget',),
                                             'lane:elsewhere': ('project:aux',)})
        records = {**RECORDS, 'project:aux': AccountabilityRecord(
            'active', 'active', {'Owner': 'ops-orchestrator for track X', 'Next': 'Take T2'}, 'a.md')}
        doc = build_pulse(graph, end=END, records=records, scope='project:aux')
        self.assertEqual(doc.accountability, {'project:aux': 'accounted'})
        self.assertEqual(doc.accountability_evidence['project:aux']['action'], 'Take T2')
        self.assertFalse(doc.concerns)

    def test_quiet_until_due_or_evidence_changes_and_cannot_self_renew(self):
        def concern(*answers, end=END, points=()):
            events = PulseEventsBundle(explanations=answers, checkpoints=points)
            return read('project:widget', events=events, end=end).concerns[0]
        self.assertEqual(concern().state, 'open')
        self.assertEqual(concern(EXPLANATION).state, 'explained')
        self.assertEqual(concern(EXPLANATION, end=END + timedelta(hours=2)).state, 'recheck')
        self.assertEqual(concern(replace(EXPLANATION, verified=False)).state, 'recheck')
        self.assertEqual(concern(replace(EXPLANATION, scope='lane:elsewhere')).state, 'open')
        again = replace(EXPLANATION, at='2026-12-29T03:59Z', recheck='2026-12-29T08:00Z')
        self.assertEqual(concern(EXPLANATION, again).state, 'recheck')
        self.assertEqual(concern(EXPLANATION, replace(again, receipt='other')).state, 'explained')
        point = CardCheckpoint('T1', 'project:widget', 'reviewed', at='2026-12-29T03:45Z')
        self.assertEqual(concern(EXPLANATION, points=(point,)).state, 'recheck')

    def test_review_hold_is_a_valid_wait_until_fix_rows_release_it(self):
        key = 'task:widget/T1'
        gate = BoardClaim('task_wait', key, 'ops-orchestrator', 'post',
                          END.isoformat(), 'gate: T1', 'lane:ops')
        card = CardRow(key, 'project:widget', 'reviewed', True)
        events = PulseEventsBundle(board_claims=(gate,), cards=(card,))
        for lifecycle, readiness, count in (('open', 'WAITING', 0), ('done', 'DONE', 1)):
            state = TaskState(key, lifecycle=lifecycle, readiness=readiness)
            doc = build_pulse(GRAPH, end=END, scope=key, tasks={key: state}, events=events)
            self.assertEqual(len(doc.concerns), count)

    def test_contradiction_cannot_be_muted_or_duplicate_owner_asks(self):
        claim = BoardClaim('task_wait', 'task:widget/T1', 'ops-orchestrator', 'evidence',
                           END.isoformat(), 'gate: T1', 'lane:ops')
        answer = replace(EXPLANATION, id='task_wait:task:widget/T1')
        events = PulseEventsBundle(board_claims=(claim, claim), explanations=(answer,))
        doc = read('task:widget/T1', events=events)
        self.assertEqual(len(doc.concerns), 1)
        self.assertEqual(doc.concerns[0].state, 'contradicted')
        self.assertFalse(doc.asks)
        self.assertFalse(read('task:aux/T2', events=events).concerns)

    def test_blocked_hold_is_one_loud_obligation_for_its_owner_however_often_it_is_carried(self):
        def claim(role, **kwargs):
            return BoardClaim('hold-review', '', role, 'https://github.com/acme/app/issues/1#issuecomment-1',
                              '2026-12-29T01:00:00+00:00', 'nothing ready with blocked=2', 'project:widget',
                              'r:acme/app#1:t1', review_basis='blocked', **kwargs)
        mirrored = (claim('ops-orchestrator', awaiting=('acme/app#9',)), claim('ops-orchestrator'))
        doc = read('project:widget', events=PulseEventsBundle(board_claims=mirrored))
        concern, = [c for c in doc.concerns if c.id.startswith('hold-review:')]
        self.assertEqual((concern.id, concern.owner, concern.state, concern.review_basis),
                         ('hold-review:r:acme/app#1:t1', 'ops-orchestrator', 'open', 'blocked'))
        self.assertIn('Name who unblocks', concern.action)
        # A planned pause of the owning project is not an alarm.
        parked = {**RECORDS, 'project:widget': AccountabilityRecord(
            'active', 'active', {'Owner': 'ops-orchestrator', 'Hold': 'Until pilot'}, 'w.md')}
        paused = build_pulse(GRAPH, end=END, scope='project:widget', records=parked,
                             events=PulseEventsBundle(board_claims=mirrored),
                             tasks={k: TaskState(k, readiness='READY') for k in GRAPH.tasks_for(GRAPH.workspace)},
                             observed=frozenset(GRAPH.project_tasks))
        self.assertFalse([c for c in paused.concerns if c.id.startswith('hold-review:')])
