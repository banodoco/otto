"""Exercise public pulse rows and the legacy readers on real dispatch carriers."""
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from functools import partial
import io
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock

from otto import adherence, cli, gh
from otto.packs.boards import health
from otto.adherence import Tick, window_key
from otto.config import load_workspace
from otto.declarations import Invocation, load_rule_registry
from otto.packs.delivery import dispatch_types
from otto.packs.delivery.dispatch_types import (BoardCoverage, Card, Finding, ScopeGraph, TaskState,
                                                workspace_scope_graph)
from otto.packs.delivery.dispatch_views import Window
from otto.idle_detection import assess_session_activity
from otto.policies import BranchPolicy, BranchPolicySet
from otto.pulse import build_pulse, duration, pulse_slots, read_pulse, render_pulse
from otto.runtime.lanes import CONTROL_ENV
from otto.runtime.lead_digest import classify_open_pr_queue, scope_pull_requests
from otto.core.observations import ActivitySnapshot
from otto.surfaces import Change, RestSource
from test_config import MINIMAL
from test_dispatch_events import BOARD, World
from test_dispatch_views import WINDOW, WORKER, HEALTHY, snapshot, v01_snapshot, at, event
from test_idle_detection_experiments import HealthState, hourly_samples, live_health, NOW
from test_runtime_extract import _open_pr, NOW as PR_NOW

def read_report(workspace, *, scope=None, window='24h', at=None, read=None, dates=None):
    """The ``otto.pulse/1`` library read; ``otto pulse`` itself emits ``otto.pulse/2``."""
    end = datetime.fromisoformat(at) if isinstance(at, str) else at or datetime.now(timezone.utc)
    readers = load_rule_registry(workspace).readers

    def invoke(name, when, since):
        arguments = {'at': when.isoformat(), 'since': since.isoformat()}
        return readers[name].func(Invocation('pulse', workspace.root, arguments,
                                             workspace=workspace)).values

    return read_pulse(workspace, scope=scope, current=Window.ending_at(end, duration(window)),
                      historical=at is not None, sources=workspace_scope_graph(workspace), invoke=invoke,
                      read=read or partial(gh.read, operation='pulse'),
                      dates=dates or partial(gh.commit_dates, operation='branch-tips'),
                      adherence=adherence, contracts=dispatch_types,
                      control_dir=os.environ.get(CONTROL_ENV))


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


SCHEDULE = {'lane:a': 3600, 'lane:b': 3600}


def pulse(snap, *, ticks=(), schedule=SCHEDULE, **kwargs):
    slots, faults = pulse_slots(ticks, WINDOW, schedule, adherence)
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
                 ('UNKNOWN', active, dict(changes=[new], errors=['repo missing']))]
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

    def test_typed_waits_without_dispatch_name_blocker_owner_and_action(self):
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
            (root / 'second.md').write_text('# Second\n\n**Status:** drafting\n**Owner:** second-manager\n'
                                            '**Updated:** 2026-12-01T10:00:00Z\n')
            before = set(root.iterdir())
            report = read_report(load_workspace(root), scope='project:first', window='3h')
            blocker = report['roots'][0]
            self.assertEqual((blocker['id'], blocker['owner'], blocker['action']),
                             ('project:second', 'second-manager', 'complete prerequisite'))
            self.assertEqual(set(root.iterdir()), before)


SCHEDULED_BRIEF = '''# Alpha lane

**State:** running

```otto-schedule
role = "orchestrator"
run = "fixture"
binding_id = "lane:alpha/orchestrator"
generation = 1
session = "alpha-orchestrator"
timezone = "UTC"
due_minutes = [0]
scope = "Alpha lane"
resource_policy = "offline-only"
check_in = "1h"
```

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:alpha | included |
'''

PACK_WORKSPACE = MINIMAL.replace('[workspace]', 'repos=["org/app"]\n[workspace]') + '''
[kinds.project]
name = "projects"
folder = "projects"
[kinds.lane]
name = "lanes"
files = ["briefs/*.md"]
[[relation_kinds]]
name = "includes-project"
sources = ["lane"]
targets = ["project"]
roles = ["included"]
[[relation_kinds]]
name = "waits-on"
sources = ["project"]
targets = ["project"]
roles = ["blocking"]
'''

TASKS = '| Task | Depends on | Progress | Focused proof |\n| --- | --- | --- | --- |\n| A1 first | — | {} | x |\n'


def pack_workspace(root, *, waits=''):
    """One lane with a declared 1h schedule over project alpha; beta is unassigned."""
    (root / 'otto.toml').write_text(PACK_WORKSPACE)
    (root / 'briefs').mkdir()
    (root / 'briefs/alpha.md').write_text(SCHEDULED_BRIEF)
    for name in ('alpha', 'beta'):
        (root / 'projects' / name).mkdir(parents=True)
        (root / 'projects' / name / 'tasks.md').write_text(TASKS.format('[ ]'))
        (root / 'projects' / name / 'plan.md').write_text(f'# {name}\n\n**Owner:** {name}-manager\n')
    if waits:
        with (root / 'projects/alpha/plan.md').open('a') as plan:
            plan.write('\n## Relationships\n\n| Relation | Target | Role |\n| --- | --- | --- |\n'
                       f'| waits-on | {waits} | blocking |\n')


def pull(number, created, *, merged=None, closed=None):
    stamp = lambda value: value and f'2026-12-{value}:00Z'
    return dict(number=number, head=dict(ref=f'p{number}', sha=f'h{number}'), base=dict(ref='main'),
                created_at=stamp(created), merged_at=stamp(merged), closed_at=stamp(closed or merged),
                updated_at=stamp(closed or merged or created))


def logged(read):
    """``read`` with the complete, empty activity log a live repository reader has."""
    read.batched = lambda repository, reader: RestSource(
        repository, reader, activity=lambda since, cap: ActivitySnapshot(complete=True))
    return read


def reader(pulls=(), branches=()):
    def read(path):
        if '/branches?' in path:
            return [dict(name=name, commit={'sha': name}) for name in branches]
        if '/compare/' in path:
            return {'ahead_by': 1, 'commits': [{'commit': {'committer': {'date': '2026-12-10T10:30:00Z'}}}]}
        if 'state=open' in path:
            return [row for row in pulls if not row['closed_at']]
        return list(pulls)
    return logged(read)


def record_tick(root, lane, hour, *, cost=1.5, day=10):
    stamp = f'2026-12-{day}T{hour:02d}:00:00Z'
    adherence.append_tick(root / 'control', adherence.build_tick(
        lane, stamp, 'ran', at=stamp, model_id='m', prompt='p', markers=adherence.REQUIRED_MARKERS,
        cost_usd=cost))


class RepositoryCoverage(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def load(self, repos):
        (self.root / 'otto.toml').write_text(MINIMAL.replace('[workspace]', f'repos={repos}\n[workspace]'))
        return load_workspace(self.root)

    def test_an_offline_repository_reads_unknown_while_the_other_stays_visible(self):
        def read(path):
            if 'org/down' in path:
                raise OSError('offline')
            return reader([pull(7, '10T10:00', merged='10T11:00')])(path)

        report = read_report(self.load('["org/good", "org/down"]'), read=read, at=WINDOW.end,
                                 window='3h')
        self.assertEqual(report['verdict'], 'UNKNOWN')
        self.assertEqual(report['output']['live'], ['org/good#7'])
        self.assertFalse(report['coverage']['output'])
        self.assertEqual({(r['axis'], r['code']) for r in report['coverage']['reasons']
                          if r['detail'] == 'offline'}, {('output', 'unavailable')})
        self.assertIn('offline', render_pulse(report))

    def test_an_overdue_review_outranks_branch_motion_when_sources_are_complete(self):
        report = read_report(self.load('["org/app"]'), at=WINDOW.end, window='3h',
                                 read=reader([pull(1, '01T09:00')], branches=['new']),
                                 dates=lambda _, shas: dict.fromkeys(shas, '2026-12-10T10:30:00Z'))
        self.assertEqual(report['output']['in_progress'], ['org/app:new'])
        self.assertEqual(report['verdict'], 'JAMMED')

    def test_both_review_populations_reconcile_oldest_first(self):
        pulls = [pull(12, '10T09:30', closed='10T11:00'), pull(11, '10T10:00'),
                 *(pull(n, f'{n:02d}T09:00') for n in (9, 3, 7, 1, 5, 8, 2, 6, 4)), pull(10, '09T10:00')]
        report = read_report(self.load('["org/app"]'), read=reader(pulls), at=WINDOW.end, window='3h')
        self.assertEqual([row['id'] for row in report['reviews']],
                         [f'org/app#{n}' for n in range(1, 12)])
        self.assertEqual(report['output']['in_review'], ['org/app#11'])
        self.assertEqual(report['review_counts'], {'entered_in_window': 1, 'open': 11})
        text = render_pulse(report)
        self.assertIn('Entered review this window: 1 · Open reviews: 11', text)
        self.assertLess(text.index('org/app#1 · in review'), text.index('org/app#2 · in review'))
        self.assertNotIn('org/app#12', text)


class ScopedFlowCoverage(unittest.TestCase):
    def test_one_incomplete_board_leaves_an_unrelated_scope_covered(self):
        finding = Finding('board-incomplete', 'board:beta', 'page failed', 'transport-owner',
                          'observe-board', board='board:beta')
        snap = replace(world(state(A, ready='READY'), state(X, ready='READY')),
                       coverage={'board:alpha': BoardCoverage('board:alpha', (1,), {}, True),
                                 'board:beta': BoardCoverage('board:beta', (2,), {}, False)},
                       board_scopes={'board:alpha': ('project:alpha',), 'board:beta': ('project:beta',)},
                       findings=(finding,))
        alpha = pulse(snap, scope='lane:a')
        self.assertTrue(alpha['coverage']['flow'])
        self.assertEqual((alpha['verdict'], alpha['checks']), ('DARK', []))
        beta = pulse(snap, scope='lane:b')
        self.assertEqual(beta['verdict'], 'UNKNOWN')
        self.assertFalse(beta['coverage']['flow'])
        self.assertEqual([(c['code'], c['owner'], c['action']) for c in beta['checks']],
                         [('board-incomplete', 'transport-owner', 'observe-board')])

    def test_the_dispatch_reader_records_which_scopes_each_board_speaks_for(self):
        self.assertEqual(World().read().board_scopes, {BOARD: frozenset({'project:alpha'})})

    def test_a_check_only_scope_is_never_dry_and_names_the_repair(self):
        finding = Finding('card-check', 'tasks.md', 'vendor unsettled', 'records-owner', 'repair-card', A)
        snap = replace(world(state(A, ready='CHECK')), findings=(finding,))
        report = pulse(snap, scope='project:alpha')
        self.assertEqual(report['verdict'], 'UNKNOWN')
        self.assertEqual([(c['code'], c['owner'], c['action'], c['tasks']) for c in report['checks']],
                         [('card-check', 'records-owner', 'repair-card', [A])])
        self.assertIn('CHECK card-check · records-owner: repair-card', render_pulse(report))


class ExpectedSchedule(unittest.TestCase):
    def test_a_scheduled_lane_that_never_ticked_goes_dark(self):
        snap = world(state(A, ready='READY'))
        report = pulse(snap, scope='lane:a')
        self.assertEqual(report['verdict'], 'DARK')
        self.assertEqual((report['effort']['missed'], report['effort']['dark']), (3, ['lane:a']))
        unscheduled = pulse(snap, scope='lane:a', schedule={})
        self.assertEqual(unscheduled['verdict'], 'QUIET')
        self.assertEqual((unscheduled['effort']['wakes'], unscheduled['effort']['unscheduled']),
                         (None, ['lane:a']))
        self.assertEqual(pulse(snap, scope='lane:a', effort_known=False)['verdict'], 'UNKNOWN')

    def test_a_wake_without_a_cost_never_renders_as_zero_dollars(self):
        ticks = [replace(tick('a', 9), cost_usd=None)]
        report = pulse(world(state(A)), scope='lane:a', ticks=ticks)
        self.assertIsNone(report['effort']['cost_usd'])
        self.assertEqual((report['coverage']['effort_counts'], report['coverage']['effort_cost']),
                         (True, False))
        self.assertIn('unknown cost', render_pulse(report))

    def test_the_declared_schedule_and_supervisor_directory_drive_dark(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / 'workspace'
            root.mkdir()
            pack_workspace(root)
            record_tick(Path(tmp), 'other', 10)
            with mock.patch.dict(os.environ, {'OTTO_LANE_CONTROL': str(Path(tmp) / 'control')}):
                lane, project, card = (read_report(load_workspace(root), scope=scope, read=reader(),
                                                       at=None, window='3h')
                                       for scope in ('lane:alpha', 'project:alpha', 'task:alpha/A1'))
        self.assertEqual((lane['verdict'], lane['effort']['wakes']), ('DARK', 0))
        for report in (project, card):
            self.assertEqual(report['verdict'], 'DARK')
            self.assertEqual({key: report['effort'][key] for key in ('wakes', 'cost_usd', 'served', 'missed')},
                             dict.fromkeys(('wakes', 'cost_usd', 'served', 'missed')))


class HistoricalReads(unittest.TestCase):
    def commit(self, when):
        env = dict(os.environ, GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when)
        for args in (('add', '-A', 'otto.toml', 'briefs', 'projects'),
                     ('-c', 'user.name=F', '-c', 'user.email=f@example.invalid', 'commit', '-qm', 'x')):
            subprocess.run(['git', *args], cwd=self.root, env=env, check=True, capture_output=True)

    def read(self, pulls):
        return read_report(load_workspace(self.root), read=reader(pulls), at=WINDOW.end, window='3h')

    def test_later_edits_never_change_what_an_earlier_instant_reports(self):
        with TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            pack_workspace(self.root, waits='project:beta')
            subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=self.root, check=True)
            self.commit('2026-12-10T08:00:00Z')
            record_tick(self.root, 'alpha', 10)
            pulls = [pull(1, '01T09:00'), pull(2, '10T10:00', merged='10T11:00')]
            first = self.read(pulls)

            (self.root / 'projects/alpha/tasks.md').write_text(TASKS.format('[x]'))
            (self.root / 'projects/beta/plan.md').write_text('# beta\n\n**Waiting on:** a new ruling\n')
            self.commit('2026-12-11T09:00:00Z')
            record_tick(self.root, 'alpha', 11, day=11)
            second = self.read([pull(1, '01T09:00', merged='11T10:00'), pulls[1],
                                pull(3, '11T09:00', merged='11T10:00')])

        self.assertEqual([root['id'] for root in first['roots']], ['project:beta'])
        self.assertEqual(first['flow']['ready'], 2)
        self.assertEqual([a['prior'] for a in first['alerts'] if a['name'] == 'Changed'], ['JAMMED'])
        for key in ('output', 'reviews', 'review_counts', 'effort', 'verdict'):
            self.assertEqual(second[key], first[key], key)
        self.assertEqual((second['roots'], second['authored_waits']), ([], []))
        self.assertEqual({r['axis'] for r in second['coverage']['reasons']
                          if r['code'] == 'historical_unavailable'}, {'flow', 'cause'})
        self.assertFalse(second['coverage']['flow'])
        self.assertNotIn('Changed', [a['name'] for a in second['alerts']])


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
        policies = BranchPolicySet('main', None, {'alpha': policy})
        pull = _open_pr(1, base=policy.base)
        self.assertEqual(classify_open_pr_queue([pull], now=PR_NOW, policies=policies)['ready'][0]['number'], 1)
        self.assertIn('non_trunk_base', classify_open_pr_queue([pull], now=PR_NOW)['needs_decision'][0]['reasons'])
        opened = [dict(head_ref=name, title='alpha') for name in ('alphabet', 'alpha', 'lane/alpha/t',
                                                                  'fix/not-alpha', policy.base)]
        rows = scope_pull_requests([dict(opened=opened)], project='alpha', policies=policies)
        self.assertEqual([p['head_ref'] for p in rows[0]['opened']], ['alpha', 'lane/alpha/t', policy.base])
        # Pulse attributes a card branch by the project's declared base too.
        card = dict(head_ref='fix/card', base_ref=policy.base)
        rows = scope_pull_requests([dict(opened=[card])], project='alpha', policies=policies)
        self.assertEqual(rows[0]['opened'], [card])

    def test_workspace_graph_derives_dispatch_authority_from_the_declared_records(self):
        workspace = load_workspace(Path(__file__).resolve().parents[1] / 'dev')
        module = workspace._module
        graph = module._dispatch_cards(workspace).scope
        third = 'project:momentum-and-stall-visibility'
        self.assertIn(third, graph.descendants('lane:transitions-and-dispatch'))
        self.assertTrue(graph.tasks_for(third))
        # A dispatcher's authority is exactly what the records place under the
        # scopes its boards are rooted at -- read from the workspace graph, never
        # a second hand-kept list. A project the records place under a served
        # scope is covered; one they place elsewhere is not. (This assertion used
        # to read the other way: the scopes stayed the four declared roots, so a
        # newly placed project's cards read CHECK -- RM#22 comment 8170412407.)
        scopes = {scope for actor in module._dispatch_actors(workspace) for scope in actor.scopes}
        self.assertIn(third, scopes)
        self.assertIn('project:declared-transitions', scopes)
        self.assertNotIn('project:p1-read-model-and-document-spine', scopes)
