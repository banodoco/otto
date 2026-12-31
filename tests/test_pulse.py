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

from otto import adherence, cli, gh, pulse_flow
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
from otto.pulse import (_live_dependencies, _local_files, _read_merge_states, _with_conflicts,
                        build_pulse, duration, pulse_slots, read_pulse, render_pulse)
from otto.runtime.lanes import CONTROL_ENV
from otto.runtime.lead_digest import classify_open_pr_queue, scope_pull_requests
from otto.core.observations import ActivitySnapshot
from otto.pulse_events import AskItem, CardRow, DEFAULT_VIEWER, PulseEventsBundle
from otto.pulse_claims import extract_board_claims
from otto.surfaces import Change, RestSource, instant
from tests.dev_candidate import load_candidate_dev
from test_config import MINIMAL
from test_dispatch_events import BOARD, World
from test_dispatch_views import WINDOW, WORKER, HEALTHY, snapshot, v01_snapshot, at, event
import test_pulse_hold_review as hold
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

    def test_workspace_graph_reads_the_third_project_without_expanding_authority(self):
        workspace = load_candidate_dev()
        module = workspace._module
        graph = module._dispatch_cards(workspace).scope
        third = 'project:momentum-and-stall-visibility'
        self.assertIn(third, graph.descendants('lane:transitions-and-dispatch'))
        self.assertTrue(graph.tasks_for(third))
        self.assertFalse(any(third in actor.scopes for actor in module._dispatch_actors(workspace)))


def _git(root, *args):
    return subprocess.run(['git', '-c', 'user.name=F', '-c', 'user.email=f@example.invalid', *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


class ShallowCheckout(unittest.TestCase):
    """A checkout that cannot compare a commit with a parent says nothing, never ``[]``."""

    def test_a_commit_a_shallow_clone_was_cut_at_is_unanswerable_not_empty(self):
        with TemporaryDirectory() as directory:
            origin, shallow = Path(directory, 'origin'), Path(directory, 'shallow')
            origin.mkdir()
            _git(origin, 'init', '-q', '-b', 'main')
            (origin / 'one').write_text('1')
            _git(origin, 'add', '-A')
            _git(origin, 'commit', '-qm', 'first')
            (origin / 'two').write_text('2')
            _git(origin, 'add', '-A')
            _git(origin, 'commit', '-qm', 'second')
            (origin / 'three').write_text('3')
            _git(origin, 'add', '-A')
            _git(origin, 'commit', '-qm', 'third')
            second, third = _git(origin, 'rev-parse', 'HEAD~1'), _git(origin, 'rev-parse', 'HEAD')
            subprocess.run(['git', 'clone', '-q', '--depth', '1', f'file://{origin}', str(shallow)],
                           check=True, capture_output=True)
            for root in (origin, shallow):
                _git(root, 'config', 'remote.origin.url', 'https://github.com/org/app.git')
            full, cut = _local_files(origin, 'org/app'), _local_files(shallow, 'org/app')
            self.assertEqual((full(second), full(third)), (['two'], ['three']))
            # The depth-1 checkout holds the tip but not its parent: git prints no paths at all.
            self.assertIsNone(cut(third))
            self.assertEqual(cut.many([third, 'f' * 40]), {})
            self.assertEqual(full.many([second, third]), {second: ['two'], third: ['three']})


GRAPH = ScopeGraph('workspace:w', {'release:one': ('lane:a', 'lane:b', 'lane:c')},
                   {'lane:a': ('project:alpha',), 'lane:b': ('project:beta',),
                    'lane:c': ('project:gamma',)},
                   {'project:alpha': ('task:alpha/A',), 'project:beta': ('task:beta/B',),
                    'project:gamma': ('task:gamma/C',)})
END = instant('2026-12-29T15:00Z')


def review(number, scope, hours, **kwargs):
    return Change(f'org/app#{number}', 'in-review', END - timedelta(hours=hours), scope,
                  pr_number=number, **kwargs)


def lanes(*, changes=(), errors=(), scope='release:one'):
    document = build_pulse(GRAPH, end=END, scope=scope, changes=changes, errors=errors)
    return document, {row.scope: row for row in (document.summary, *document.children)}


class FinishedProjectsKeepNoCardInHand(unittest.TestCase):
    """A ``Status: done`` project reports no card in progress, however its card's row reads."""

    graph = ScopeGraph('workspace:w', {}, {'lane:a': ('project:done', 'project:live')},
                       {'project:done': ('task:done/R',), 'project:live': ('task:live/A',)})
    #: Both cards are started and neither is ticked; only ``project:live`` is still worked.
    cards = (CardRow('task:done/R', 'project:done', 'in_progress', False, 'R review the candidate'),
             CardRow('task:live/A', 'project:live', 'in_progress', False, 'A first'))
    facts = {'project:done': pulse_flow.ProjectFact(status='done', idle=True),
             'project:live': pulse_flow.ProjectFact(status='active', active=True)}

    def read(self, **facts):
        inventory = pulse_flow.Inventory(projects={**self.facts, **facts})
        document = build_pulse(self.graph, end=END, events=PulseEventsBundle(cards=self.cards),
                               inventory=inventory, scope='lane:a')
        return {row.scope: row for row in (document.summary, *document.children)}, document

    def test_a_finished_projects_started_card_is_not_reported_in_progress(self):
        rows, document = self.read()
        self.assertEqual(rows['project:done'].in_progress_card_ids, ())
        self.assertEqual(rows['project:live'].in_progress_card_ids, ('task:live/A',))
        self.assertEqual(document.summary.in_progress_cards, 1)

    def test_an_idle_project_that_is_not_finished_still_carries_its_card(self):
        # ``idle`` is queued, paused or finished: only a finished record keeps no work in hand.
        rows, document = self.read(**{'project:done': pulse_flow.ProjectFact(
            status='paused', idle=True, queued=True)})
        self.assertEqual(rows['project:done'].in_progress_card_ids, ('task:done/R',))
        self.assertEqual(document.summary.in_progress_cards, 2)


class ScopedGapsKeepVerdicts(unittest.TestCase):
    """One unreadable diff or branch never unreads the rest of the workspace."""

    JAM = review(10, 'project:alpha', 30)
    UNKNOWN_DIFF = ('org/app#1313: changed paths unavailable at the files stage (no answer); '
                    'counted as deliverable, scope=project:beta basis=branch-name')
    UNREAD_BRANCH = ('org/app@beta/work: comparison unread: boom; '
                     'scope=project:beta basis=branch-name')

    def test_an_unknown_diff_or_branch_leaves_another_scopes_proven_jam_and_quiet(self):
        beta = review(1313, 'project:beta', 1)
        baseline, rows = lanes(changes=[self.JAM, beta])
        self.assertEqual((rows['lane:a'].state, rows['lane:c'].state), ('JAMMED', 'QUIET'))
        for errors in ([self.UNKNOWN_DIFF], [self.UNREAD_BRANCH], [self.UNKNOWN_DIFF, self.UNREAD_BRANCH]):
            with self.subTest(errors=errors):
                document, rows = lanes(changes=[self.JAM, beta], errors=errors)
                self.assertEqual((rows['lane:a'].state, rows['lane:a'].jammed_by),
                                 ('JAMMED', 'org/app#10'))
                self.assertEqual(rows['lane:c'].state, 'QUIET')
                self.assertEqual((rows['release:one'].state, rows['release:one'].jammed_by),
                                 ('JAMMED', 'org/app#10'))
                self.assertFalse(any(c.partial for c in rows['lane:a'].windows + rows['lane:c'].windows))
                # The scope the diagnostic names reads it as a floor, and says nothing negative.
                self.assertTrue(all(c.partial for c in rows['lane:b'].windows))
                self.assertEqual(document.summary.jammed_by, 'org/app#10')

    def test_a_jam_proven_only_by_an_unread_diff_is_not_a_jam(self):
        stale = review(1313, 'project:beta', 30)
        _, rows = lanes(changes=[stale], errors=[self.UNKNOWN_DIFF])
        self.assertEqual((rows['lane:b'].state, rows['lane:b'].jammed_by), ('UNKNOWN', None))
        # With the diff read, the same review is a jam.
        self.assertEqual(lanes(changes=[stale])[1]['lane:b'].state, 'JAMMED')

    def test_a_branch_nothing_can_place_floors_only_the_workspace_total(self):
        _, rows = lanes(errors=['org/app@who: tip commit date unavailable'], scope='workspace:w')
        self.assertEqual(rows['release:one'].state, 'QUIET')
        self.assertEqual(rows['workspace:w'].state, 'UNKNOWN')

    def test_a_repository_that_could_not_be_read_still_forbids_every_negative_and_every_jam(self):
        for error in ('org/app: pulls?state=all truncated at 5 pages, still inside the window',
                      'org/app: offline'):
            with self.subTest(error=error):
                _, rows = lanes(changes=[self.JAM], errors=[error])
                self.assertEqual({r.state for r in rows.values()}, {'UNKNOWN'})
                self.assertTrue(all(c.partial for r in rows.values() for c in r.windows))


class DependencyObligations(unittest.TestCase):
    """Otto #590: a lane that merged lately is MOVING and still says what it is held up on."""

    SIBLING = Change('org/app#1249', 'live', hold.NOW - timedelta(minutes=110), 'task:widget/T-20')

    def supplier(self, **kwargs):
        return Change('org/app#1222', 'in-review', hold.NOW - timedelta(days=2), 'lane:b',
                      pr_number=1222, **kwargs)

    def read(self, *changes, asks=(), scope=None, **kwargs):
        posts = (hold.stalled(1, 5),)
        claims, _ = extract_board_claims(
            hold.GRAPH, hold.DECLARED, posts, set(hold.DECLARED.boards), (hold.CARD,), (), hold.NOW,
            lambda ref, repo: hold._canonical_ref(ref, repo, ['org/app']),
            checkin=hold.parse_pulse, parents=hold.PARENTS)
        events = PulseEventsBundle(cards=(hold.CARD,), board_claims=claims, asks=tuple(asks))
        return build_pulse(hold.GRAPH, end=hold.NOW, events=events, scope=scope,
                           changes=changes, **kwargs)

    def test_a_conflicting_supplier_is_one_loud_obligation_per_block_on_a_moving_lane(self):
        document = self.read(self.SIBLING, self.supplier(conflicted=True), scope='release:one')
        rows = {row.scope: row for row in (document.summary, *document.children)}
        self.assertEqual(rows['lane:a'].state, 'MOVING')
        self.assertEqual(sorted(o.id.rpartition(':')[2] for o in document.obligations),
                         sorted(hold.TOPICS))
        for item in document.obligations:
            self.assertEqual((item.loud, item.review_basis, item.owning_pr, item.accountable),
                             (True, 'blocked', 'org/app#1222', 'lead'))
            self.assertEqual(item.affected_scopes, ('lane:b',))
            self.assertEqual(item.impact, 2)
            self.assertEqual(item.due, '2026-12-29T18:00Z')
            self.assertFalse(item.overdue)
            self.assertEqual([(d.id, d.state, d.merge_state, d.scope) for d in item.dependencies],
                             [('org/app#1222', 'open', 'conflicting', 'lane:b')])
            self.assertTrue(item.evidence.startswith('https://github.com/org/app/'))
        everything = tuple(o.id for o in document.obligations)
        # Each consumer lists the one obligation, owner and affected alike, and none twice.
        self.assertEqual(len(everything), len(set(everything)))
        for scope in ('release:one', 'lane:a'):
            self.assertEqual(sorted(rows[scope].obligation_ids), sorted(everything), scope)
        supplier = self.read(self.SIBLING, self.supplier(conflicted=True), scope='lane:b')
        self.assertEqual(sorted(supplier.summary.obligation_ids), sorted(everything))
        self.assertEqual({o.id for o in supplier.obligations}, set(everything))

    def test_a_conflict_nothing_read_is_unknown_never_clean_and_a_merge_resolves_it(self):
        unread = self.read(self.SIBLING, self.supplier())
        self.assertEqual({d.merge_state for o in unread.obligations for d in o.dependencies}, {'unknown'})
        self.assertEqual(len(unread.obligations), 6)
        read = self.read(self.SIBLING, self.supplier(), merge_states={'ORG/app#1222': 'conflicting'})
        self.assertEqual({d.merge_state for o in read.obligations for d in o.dependencies},
                         {'conflicting'})
        # A listing's own answer wins over a later read of the same pull request.
        clean = self.read(self.SIBLING, self.supplier(conflicted=False),
                          merge_states={'org/app#1222': 'conflicting'})
        self.assertEqual({d.merge_state for o in clean.obligations for d in o.dependencies},
                         {'mergeable'})
        merged = replace(self.supplier(), step='live', at=hold.NOW - timedelta(minutes=1))
        self.assertEqual(self.read(self.SIBLING, merged).obligations, ())

    def test_a_dependency_that_cannot_land_is_loud_even_when_the_hold_is_young(self):
        closed = self.supplier(closed_at=hold.NOW - timedelta(hours=1))
        document = self.read(closed)
        self.assertEqual({d.state for o in document.obligations for d in o.dependencies}, {'closed'})
        self.assertTrue(all(o.loud for o in document.obligations))

    def test_what_blocks_the_widest_loud_wait_outranks_a_routine_ask(self):
        routine = AskItem((DEFAULT_VIEWER,), 'lane:b', 'a routine merge', 'merge', ref='org/app#1100')
        blocking = AskItem((DEFAULT_VIEWER,), 'lane:b', 'the supplier', 'rebase', ref='org/app#1222')
        document = self.read(self.supplier(conflicted=True), asks=(routine, blocking))
        self.assertEqual([ask.ref for ask in document.asks], ['org/app#1222', 'org/app#1100'])
        # Once the supplier merged nothing waits on it, and the order is the old one.
        merged = replace(self.supplier(), step='live', at=hold.NOW - timedelta(minutes=1))
        quiet = self.read(merged, asks=(routine, blocking))
        self.assertEqual([ask.ref for ask in quiet.asks][0], 'org/app#1100')


class MergeStateReads(unittest.TestCase):
    """Conflict state comes from the bounded merge-state read, only for declared repositories."""

    class Source:
        def __init__(self, found):
            self.found, self.asked = found, []

        def merge_states(self, numbers):
            self.asked.append(list(numbers))
            return self.found

    def workspace(self, *refs):
        return SimpleNamespace(repositories=SimpleNamespace(
            entries=[SimpleNamespace(ref=ref) for ref in refs]))

    def test_only_a_declared_repository_is_asked_and_unknown_is_kept_unknown(self):
        source = self.Source({7: {'merge_state': 'conflicting'}, 8: {'merge_state': 'unknown'},
                              9: {'merge_state': 'garbage'}})
        with mock.patch('otto.pulse.repository_source', return_value=source) as made:
            words, gaps = _read_merge_states(
                self.workspace('org/app'), None,
                ['org/app#7', 'org/app#8', 'org/app#9', 'org/elsewhere#1', 'org/app#x'])
        self.assertEqual((words, gaps), ({'org/app#7': 'conflicting', 'org/app#8': 'unknown'}, []))
        self.assertEqual(source.asked, [[7, 8, 9]])
        made.assert_called_once()

    def test_a_failed_or_incapable_source_leaves_every_pull_request_unknown(self):
        class Refusing:
            def merge_states(self, numbers):
                raise OSError('rate limited')

        for source in (Refusing(), object()):
            with mock.patch('otto.pulse.repository_source', return_value=source):
                words, gaps = _read_merge_states(self.workspace('org/app'), None, ['org/app#7'])
            self.assertEqual(words, {})
            self.assertEqual(len(gaps), isinstance(source, Refusing))
        changes = [review(7, 'project:alpha', 30)]
        self.assertEqual(_with_conflicts(changes, {}), changes)

    def test_a_read_word_marks_only_an_open_review_whose_listing_was_silent(self):
        silent, known, merged = review(7, 'project:alpha', 30), review(8, 'project:alpha', 30,
                                                                         conflicted=False), \
            replace(review(9, 'project:alpha', 30), step='live')
        words = {c.id: 'conflicting' for c in (silent, known, merged)}
        self.assertEqual([c.conflicted for c in _with_conflicts([silent, known, merged], words)],
                         [True, False, None])
        self.assertEqual(_with_conflicts([silent], {silent.id: 'mergeable'})[0].conflicted, False)
        self.assertIsNone(_with_conflicts([silent], {silent.id: 'unknown'})[0].conflicted)

    def test_only_an_unresolved_dependency_nothing_has_said_is_asked(self):
        changes = [replace(review(1, 'lane:b', 30), step='live'), review(2, 'lane:b', 30, draft=True),
                   review(3, 'lane:b', 30, conflicted=True), review(4, 'lane:b', 30),
                   review(5, 'lane:b', 30)]
        states = {'org/app#5': 'superseded'}
        refs = [f'org/app#{n}' for n in (1, 2, 3, 4, 5, 6)] + ['ORG/app#4']
        # Merged, drafted, already told and superseded are left; an unread one is still asked.
        self.assertEqual(_live_dependencies(refs, changes, {}, states), ['org/app#4', 'org/app#6'])
