"""Exercise public pulse rows and the legacy readers on real dispatch carriers."""
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import timedelta
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from otto import adherence, cli, health
from otto.adherence import Tick, window_key
from otto.config import load_workspace
from otto.dispatch_types import Card, ScopeGraph, TaskState
from otto.idle_detection import assess_session_activity
from otto.policies import BranchPolicy
from otto.pulse import build_pulse, pulse_slots
from otto.runtime.lead_digest import classify_open_pr_queue, scope_pull_requests
from otto.surfaces import Change
from test_config import MINIMAL
from test_dispatch_views import WINDOW, WORKER, HEALTHY, snapshot, v01_snapshot, at, event
from test_idle_detection_experiments import HealthState, hourly_samples, live_health, NOW
from test_runtime_extract import _open_pr, NOW as PR_NOW

A, B, C, D = ('task:alpha/' + letter for letter in 'ABCD')
X = 'task:beta/X'


def state(task, *deps, ready='WAITING'):
    card = Card(task, 'tasks.md', 'a', 'b', WORKER, WORKER, dependencies=deps)
    return TaskState(task, card=card, readiness=ready)


def world(*states, events=()):
    graph = ScopeGraph('workspace:w', {'release:r': ['lane:a', 'lane:b']},
                       {'lane:a': ['project:alpha'], 'lane:b': ['project:beta']},
                       {'project:alpha': [s.task for s in states if s.task.startswith('task:alpha/')],
                        'project:beta': [s.task for s in states if s.task.startswith('task:beta/')]})
    return replace(snapshot(events=events, states={s.task: s for s in states}), scope=graph)


def pulse(snap, *, ticks=(), **kwargs):
    slots, faults = pulse_slots(ticks, WINDOW, 3600, adherence)
    return build_pulse(snap.scope, WINDOW, snapshot=snap, cadence=3600, slots=slots, faults=faults, **kwargs)


def tick(lane, hour, failure=None):
    stamp = window_key(at(f'{hour:02d}:00:00'))
    return Tick(lane, stamp, 'failed' if failure else 'ran', stamp, detail=failure, cost_usd=1.5)


class Pulse(unittest.TestCase):
    def test_first_match_and_missing_sources(self):
        active = world(state(A, ready='READY'))
        new = Change('p', 'in-progress', at('11:00:00'), A)
        old = Change('q', 'in-review', at('08:00:00'), A)
        accepted = Change('r', 'accepted', at('10:00:00'), A)
        served = [tick('a', h) for h in (9, 10, 11)]
        cases = [('JAMMED', active, dict(changes=[old, new])),
                 ('MOVING', active, dict(changes=[old, accepted])),
                 ('GATED', world(state(A)), dict(waits=[('project:alpha', 'gap:review')])),
                 ('DRY', world(), dict(ticks=served)),
                 ('DARK', active, dict(ticks=served[:1])),
                 ('SPINNING', active, dict(ticks=served)),
                 ('QUIET', active, dict(ticks=served[:2])),
                 ('UNKNOWN', active, dict(changes=[old], errors=['repo missing'])),
                 ('MOVING', active, dict(changes=[new], errors=['repo missing']))]
        for expected, snap, options in cases:
            with self.subTest(expected=expected):
                self.assertEqual(pulse(snap, **options)['verdict'], expected)
        unexplained = pulse(world(state(A)))
        self.assertEqual(unexplained['unexplained_waits'], [A])
        self.assertNotEqual(unexplained['verdict'], 'GATED')

    def test_shared_root_across_diamond_does_not_free_downstream_or_dual_wait(self):
        snap = world(state(A), state(B, A), state(C, A), state(D, B, C), state(X))
        waits = [('project:alpha', 'gap:approve'), ('project:beta', 'gap:approve'),
                 ('project:beta', 'gap:budget')]
        report = pulse(snap, waits=waits)
        approval, budget = report['roots']
        self.assertEqual(approval['id'], 'gap:approve')
        self.assertEqual(approval['holds'], [A, B, C, D, X])
        self.assertEqual(approval['frees_now'], [A])
        self.assertEqual(budget['holds'], [X])
        self.assertEqual(budget['frees_now'], [])
        self.assertEqual(pulse(snap, scope='lane:a', waits=waits)['roots'][0]['holds'], [A, B, C, D])

    def test_changed_reports_cleared_root_even_when_scope_stays_gated(self):
        snap = world(state(A))
        before = pulse(snap, waits=[('project:alpha', 'gap:first'), ('project:alpha', 'gap:second')])
        after = pulse(snap, waits=[('project:alpha', 'gap:second')], previous=before)
        self.assertEqual(after['alerts'], [dict(name='Changed', prior='GATED', added=[],
                                                cleared=['gap:first'], partial=False)])
        self.assertEqual(after['roots'][0]['frees_now'], [A])

    def test_older_gate_tiebreak_and_cross_project_cycle(self):
        def blocked(task, gate, time):
            return replace(event('blocked', task, '1', time, gate),
                           data=dict(gate=gate, decider='lead', needed_action='approve'))
        facts = [blocked(A, 'new', '11:00:00'), blocked(X, 'old', '09:00:00')]
        snap = world(*(replace(state(e.task, ready='HELD'), phase='blocked', current_stop=e.ref)
                       for e in facts), events=facts)
        self.assertEqual([r['id'] for r in pulse(snap)['roots']], ['old', 'new'])
        report = pulse(world(state(A, X), state(X, A)))
        self.assertEqual(len(report['roots']), 1)
        self.assertEqual(report['roots'][0]['owner'], 'release:r')
        self.assertEqual(report['roots'][0]['frees_now'], [])

    def test_tool_fault_consecutive_only_and_shared_under_one_root(self):
        snap = world(state(A), state(X))
        ticks = [tick(lane, h, 'bad-input') for lane in ('a', 'b') for h in (9, 10, 11)]
        report = pulse(snap, ticks=ticks)
        self.assertEqual(report['roots'][0]['holds'], [A, X])
        self.assertEqual([a['name'] for a in report['alerts']].count('Tool fault'), 1)
        self.assertEqual(report['effort']['cost_usd'], 9)
        self.assertEqual(pulse(snap, ticks=[ticks[0], tick('a', 10), ticks[2]])['roots'], [])

    def test_wasted_wakes_and_control_are_denominators_only(self):
        snap = world(state(A, ready='READY'))
        ticks = [tick('a', h) for h in (9, 10, 11)] + [tick('b', 9)]
        changes = [Change(str(i), 'live', at('10:00:00'), 'lane:a', 'control') for i in range(6)]
        result = pulse(snap, ticks=ticks, changes=changes)
        self.assertEqual(result['alerts'], [dict(name='Bureaucracy', ratio='6:0'),
                                            dict(name='Wasted wakes', wasted=1, total=4)])
        self.assertFalse(any(result['output'].values()))
        self.assertEqual(result['effort']['control_accepted'], 6)
        self.assertNotEqual(result['verdict'], 'MOVING')
        changes.extend(Change(f'app{i}', 'accepted', at('10:00:00'), A) for i in range(2))
        self.assertNotIn('Bureaucracy', [a['name'] for a in pulse(snap, changes=changes)['alerts']])

    def test_all_five_zooms_and_rollup_not_worst_child(self):
        snap = world(state(A), state(X))
        changes = [Change('one', 'in-review', at('08:00:00'), X), Change('two', 'live', at('11:00:00'), A)]
        for scope in ('workspace:w', 'release:r', 'lane:a', 'project:alpha', A):
            with self.subTest(scope=scope):
                report = pulse(snap, changes=changes, scope=scope)
                self.assertEqual(report['output']['live'], ['two'])
                self.assertEqual(report['verdict'], 'MOVING')
        self.assertEqual(pulse(snap, changes=changes, scope=X)['verdict'], 'JAMMED')
        with self.assertRaisesRegex(ValueError, 'unknown task'):
            pulse(snap, scope='task:alpha/missing')

    def test_at_diff_and_typed_waits_without_dispatch_or_any_stored_state(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'otto.toml').write_text(MINIMAL + '''
[kinds.project]
name = "projects"
files = ["*.md"]
[[relation_kinds]]
name = "waits-on"
sources = ["project"]
targets = ["project"]
roles = ["blocking"]
[[surfaces]]
kind = "project"
steps = {approved = "accepted", drafting = "in-progress"}
''')
            (root / 'first.md').write_text('# First\n\n**Status:** approved\n**Updated:** 2026-12-10T10:00:00Z\n\n'
                                           '## Relationships\n\n| Relation | Target | Role |\n|---|---|---|\n'
                                           '| waits-on | project:second | blocking |\n')
            (root / 'second.md').write_text('# Second\n\n**Status:** drafting\n**Updated:** 2026-12-01T10:00:00Z\n')
            before = set(root.iterdir())
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(['--root', str(root), 'pulse', 'project:first', '--window', '3h',
                                 '--at', WINDOW.end.isoformat(), '--json'])
            self.assertEqual(code, 0)
            report = json.loads(out.getvalue())
            self.assertEqual(report['output']['accepted'], ['project:first'])
            self.assertEqual(report['roots'][0]['id'], 'project:second')
            self.assertEqual(report['alerts'][0]['name'], 'Changed')
            self.assertEqual(report['alerts'][0]['prior'], 'UNKNOWN')
            self.assertEqual(set(root.iterdir()), before)
            earlier = cli._read_pulse(load_workspace(root), window='3h', at=WINDOW.start, scope='project:first')
            self.assertEqual(earlier['output']['accepted'], [])
            self.assertEqual(earlier['alerts'], [])


class ReaderRegressions(unittest.TestCase):
    def test_task_pulse_filters_levels_flags_and_headline(self):
        args = cli._parser().parse_args(['task', 'pulse', 'lane:b', '--json'])
        snap = replace(v01_snapshot(), scope=replace(v01_snapshot().scope,
                       lane_projects={'lane:alpha': ['project:alpha'], 'lane:b': ['project:beta']}))
        out = io.StringIO()
        with redirect_stdout(out):
            rc = cli._task_views_dispatch(args, SimpleNamespace(root=Path('.')),
                                          snapshot_provider=lambda _: snap, health_provider=lambda _: HEALTHY)
        self.assertEqual(rc, 0)
        data = json.loads(out.getvalue())
        self.assertEqual(set(data['levels']), {'lane:b', 'project:beta'})
        self.assertNotIn('task:alpha/', out.getvalue())
        self.assertNotIn('alpha', json.dumps(data['executive']))

    def test_measured_silence_and_absent_telemetry_are_not_healthy(self):
        def read(samples):
            return health.board_health([], health.health_settings(), expected_run='pulse',
                                       activity_samples=samples, activity_assessor=assess_session_activity)
        self.assertEqual(read([])['signal_coverage']['no-output-delta']['state'], 'unevaluable')
        samples = hourly_samples({'commits': 1}, intervals=1)
        result = read([('worker', live_health(state=HealthState.ACTIVE, at=NOW), samples)])
        self.assertEqual(result['signal_coverage']['no-output-delta']['state'], 'measured-unhealthy')
        self.assertIn('worker', [f['subject'] for f in result['findings'] if f['signal'] == 'no-output-delta'])

    def test_release_policy_not_global_exemption_and_titles_never_assign_a_pull(self):
        policy = BranchPolicy('release-train', 'release/19/plan-04', slug='alpha')
        pull = _open_pr(1, base=policy.base)
        self.assertEqual(classify_open_pr_queue([pull], now=PR_NOW, policy=policy)['ready'][0]['number'], 1)
        self.assertIn('non_trunk_base', classify_open_pr_queue([pull], now=PR_NOW)['needs_decision'][0]['reasons'])
        opened = [dict(head_ref=name, title='alpha') for name in ('alphabet', 'alpha', 'lane/alpha/t',
                                                                  'fix/not-alpha', policy.base)]
        rows = scope_pull_requests([dict(opened=opened)], project='alpha', policy=policy)
        self.assertEqual([p['head_ref'] for p in rows[0]['opened']], ['alpha', 'lane/alpha/t', policy.base])
        # Pulse attributes a card branch by the project's declared base too.
        card = dict(head_ref='fix/card', base_ref=policy.base)
        rows = scope_pull_requests([dict(opened=[card])], project='alpha', policy=policy)
        self.assertEqual(rows[0]['opened'], [card])

    def test_workspace_graph_reads_the_third_project_without_expanding_authority(self):
        workspace = load_workspace(Path(__file__).resolve().parents[1] / 'dev')
        module = workspace._module
        graph = module._dispatch_cards(workspace).scope
        third = 'project:momentum-and-stall-visibility'
        self.assertIn(third, graph.descendants('lane:transitions-and-dispatch'))
        self.assertTrue(graph.tasks_for(third))
        self.assertFalse(any(third in actor.scopes for actor in module._dispatch_actors(workspace)))
