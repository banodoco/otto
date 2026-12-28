"""``otto.pulse/2``: what boards, records and repositories prove, cut into windows."""
from __future__ import annotations

from datetime import timedelta
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from otto import adherence
from otto.config import load_workspace
from otto.packs.boards.boards import continuation_link
from otto.packs.boards.comms import RESOLUTION_MESSAGE_TYPES, parse_field_block
from otto.packs.delivery import dispatch_types
from otto.packs.delivery.dispatch_types import ScopeGraph, workspace_scope_graph
from otto.pulse import build_pulse, read_pulse
from otto.pulse_events import AskItem, BoardCodec, PulseEventsBundle, collect_pulse_events
from otto.runtime.lead_digest import comment_entry
from otto.runtime.schedules import derive_routes
from otto.surfaces import Change, instant
from test_config import MINIMAL
import test_pulse_v2_contract as contract

END = instant('2026-12-10T12:00:00Z')
SINCE = END - timedelta(hours=24)


CODEC = BoardCodec(comment_entry, parse_field_block, continuation_link, RESOLUTION_MESSAGE_TYPES,
                   derive_routes)


def ago(hours):
    return END - timedelta(hours=hours)


def stamp(at):
    return at.strftime('%Y-%m-%dT%H:%M:%SZ')


def graph():
    return ScopeGraph('workspace:w', {'release:r': ['lane:alpha', 'lane:beta']},
                      {'lane:alpha': ['project:a'], 'lane:beta': ['project:b']},
                      {'project:a': ['task:a/A-1', 'task:a/A-2'], 'project:b': ['task:b/B-1']})


def merged(number, hours, scope='task:a/A-1', role='deliverable', **extra):
    return Change(f'org/app#{number}', 'live', ago(hours), scope, role, base='main', **extra)


def review(number, hours, scope='task:a/A-1', role='deliverable', **extra):
    return Change(f'org/app#{number}', 'in-review', ago(hours), scope, role, base='main', **extra)


def ask(ref, scope, owners=('owner',)):
    return AskItem(owners=owners, scope=scope, subject='pin', action='merge', ref=ref,
                   receipt=f'https://github.com/org/app/pull/{ref.rpartition("#")[2]}')


def document(changes=(), *, scope=None, **inputs):
    return build_pulse(graph(), end=END, changes=changes, scope=scope, **inputs)


def rows(result):
    return {row.scope: row for row in (result.summary, *result.children)}


class Verdicts(unittest.TestCase):
    def test_a_seen_merge_proves_movement_and_only_a_full_read_proves_stillness(self):
        offline = ['org/other: offline']
        partial = document([merged(1, 0.5)], errors=offline)
        self.assertEqual(partial.summary.state, 'MOVING')
        self.assertTrue(all(counts.partial for counts in partial.summary.windows))
        self.assertEqual(rows(document(errors=offline))['workspace:w'].state, 'UNKNOWN')
        old = review(2, 9)
        self.assertEqual(rows(document([old], errors=offline))['lane:alpha'].state, 'UNKNOWN')
        self.assertEqual(rows(document([old]))['lane:alpha'].state, 'JAMMED')

    def test_one_read_is_cut_into_every_window(self):
        result = document([merged(1, 0.5), merged(2, 2), merged(3, 20), merged(4, 30)])
        self.assertEqual(result.windows, ('1h', '3h', '24h'))
        self.assertEqual([c.merged_product for c in result.summary.windows], [1, 2, 3])
        self.assertEqual([row['id'] for row in result.changes], ['org/app#1', 'org/app#2', 'org/app#3'])
        single = build_pulse(graph(), '3h', end=END, changes=[merged(3, 20)])
        self.assertEqual((single.windows, [c.merged_product for c in single.summary.windows]), (('3h',), [0]))

    def test_a_lane_waiting_on_the_owner_needs_them_while_the_workspace_still_moves(self):
        events = PulseEventsBundle(asks=(ask('org/app#9', 'lane:alpha'),),
                                   awaiting=frozenset({'org/app#9'}))
        changes = [merged(1, 0.5), review(9, 4, role='control')]
        result = document(changes, events=events)
        self.assertEqual(rows(result)['workspace:w'].state, 'MOVING')
        self.assertEqual(rows(result)['lane:alpha'].state, 'NEEDS YOU')
        other = document(changes, events=events, viewer='otto-lead')
        self.assertEqual(rows(other)['lane:alpha'].state, 'MOVING')

    def test_drafts_and_stale_backlog_never_jam_and_records_reviews_stay_listed(self):
        ancient = review(1, 24 * 10)
        draft = review(2, 30, draft=True)
        records = review(3, 30, role='control')
        events = PulseEventsBundle(notes=(('org/app#1', 'stale_backlog'),))
        result = document([ancient, draft, records], events=events)
        self.assertNotEqual(rows(result)['lane:alpha'].state, 'JAMMED')
        self.assertEqual({(row['id'], row['role'], row['draft'], row['note']) for row in result.open_prs},
                         {('org/app#1', 'deliverable', False, 'stale_backlog'),
                          ('org/app#2', 'deliverable', True, ''),
                          ('org/app#3', 'control', False, '')})
        self.assertEqual(result.summary.open_prs, 3)
        waiting = document([ancient, draft, records, review(4, 8)], events=events)
        self.assertEqual(rows(waiting)['lane:alpha'].state, 'JAMMED')

    def test_work_landed_for_another_lane_is_listed_but_counted_by_its_owner(self):
        events = PulseEventsBundle(landed_by=(('lane:alpha', 'org/app#7'),))
        changes = [merged(7, 0.5, 'task:b/B-1', branch='alpha/b-1'), merged(8, 0.5)]
        result = document(changes, events=events)
        self.assertEqual(rows(result)['lane:alpha'].landed_for_others, ('org/app#7',))
        self.assertEqual(rows(result)['lane:alpha'].windows[0].merged_product, 1)
        self.assertEqual(rows(result)['lane:beta'].windows[0].merged_product, 1)
        lane = document(changes, events=events, scope='lane:alpha')
        self.assertEqual([c.merged_product for c in lane.summary.windows], [1, 1, 1])
        self.assertEqual({row['id'] for row in lane.changes}, {'org/app#7', 'org/app#8'})
        self.assertEqual(rows(lane)['project:b'].parent, 'lane:beta')

    def test_a_busy_workspace_stays_under_the_size_bound_without_losing_a_count(self):
        title = 'A very long pull request title about many things ' * 6
        changes = [merged(n, n / 20, title=title, url=f'https://github.com/org/app/pull/{n}',
                          author='app/worker', merger='app/lead', branch=f'task/a/A-1-{n}')
                   for n in range(1, 221)]
        changes += [review(n, n / 20, title=title) for n in range(500, 540)]
        result = document(changes)
        self.assertLess(len(result.to_json().encode()), 100_000)
        self.assertEqual(result.summary.windows[-1].merged_product, 220)
        self.assertEqual(len(result.changes), 220)


BRIEF = '''# {name}

**State:** running

**Status:** active

**Board:** [#{board}](https://github.com/org/app/issues/{board})

**Orchestrator:** `{name}-orchestrator`

```otto-schedule
role = "{name}-orchestrator"
run = "fixture"
binding_id = "lane:{name}/orchestrator"
generation = 1
session = "{name}-orchestrator"
timezone = "UTC"
due_minutes = [{minute}]
scope = "lane:{name}"
resource_policy = "offline-only"
board = "org/app#{board}"
trusted = ["agent-bot"]
```

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:{project} | included |
'''

WORKSPACE = MINIMAL.replace('[workspace]', 'repos=["org/app"]\n[workspace]') + '''
[kinds.project]
name = "projects"
folder = "projects"
[kinds.lane]
name = "lanes"
files = ["briefs/*.md"]
[kinds.release]
name = "releases"
files = ["releases/*.md"]
[[relation_kinds]]
name = "has-lane"
sources = ["release"]
targets = ["lane"]
roles = ["delivery"]
[[relation_kinds]]
name = "includes-project"
sources = ["lane"]
targets = ["project"]
roles = ["included"]
'''

RELEASE = '''# R

**Status:** active

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:alpha | delivery |
| has-lane | lane:beta | delivery |
'''

TABLE = '| Task | Depends on | Progress | Focused proof |\n| --- | --- | --- | --- |\n{}'


def table(a1='[ ]'):
    return TABLE.format(f'| A-1 first | — | {a1} | x |\n| A-2 second | — | [ ] | x |\n')


def git(root, *args, at=None):
    env = dict(os.environ)
    if at:
        env.update(GIT_COMMITTER_DATE=stamp(at), GIT_AUTHOR_DATE=stamp(at))
    subprocess.run(['git', '-c', 'user.name=F', '-c', 'user.email=f@example.invalid', *args],
                   cwd=root, env=env, check=True, capture_output=True)


def fixture(root):
    """A two-lane workspace whose A-1 row was ticked two hours before ``END``."""
    (root / 'otto.toml').write_text(WORKSPACE)
    (root / 'CODEOWNERS').write_text('/otto.toml @boss\n')
    for folder in ('briefs', 'releases', 'projects/a', 'projects/b'):
        (root / folder).mkdir(parents=True)
    (root / 'briefs/alpha.md').write_text(BRIEF.format(name='alpha', board=10, project='a', minute=0))
    (root / 'briefs/beta.md').write_text(BRIEF.format(name='beta', board=20, project='b', minute=1))
    (root / 'releases/r.md').write_text(RELEASE)
    (root / 'projects/a/plan.md').write_text(
        '# A\n\n**Status:** active\n\n**Waiting on:** Merge of #5, which Finding #6 does not block.\n')
    (root / 'projects/b/plan.md').write_text('# B\n\n**Status:** active\n')
    (root / 'projects/a/tasks.md').write_text(table())
    (root / 'projects/b/tasks.md').write_text(TABLE.format('| B-1 only | — | [ ] | x |\n'))
    git(root, 'init', '-q', '-b', 'main')
    git(root, 'add', '-A')
    git(root, 'commit', '-qm', 'base', at=ago(48))
    (root / 'projects/a/tasks.md').write_text(table('[x] [MERGED](https://github.com/org/app/pull/3)'))
    git(root, 'commit', '-qam', 'tick A-1 (#3)', at=ago(2))


def post(number, hours, body, *, author='agent-bot[bot]', association='NONE'):
    return dict(id=number, body=body, created_at=stamp(ago(hours)), user={'login': author},
                author_association=association)


def message(sender, kind, body, *, reply_to='none', message_id=''):
    head = [f'run: fixture', f'message_id: {message_id}', f'from: {sender}', 'to: otto-lead',
            f'type: {kind}', f'reply_to: {reply_to}']
    return '\n'.join(head) + '\n\n' + body


class Reader:
    """A budgeted GitHub GET over canned boards and pull requests."""

    def __init__(self, boards=None, pulls=(), runs=()):
        self.boards, self.pulls, self.runs, self.paths = boards or {}, list(pulls), list(runs), []

    def __call__(self, path):
        self.paths.append(path)
        if '/comments?' in path:
            return self.boards.get(int(path.split('/issues/')[1].split('/')[0]), [])
        if '/check-runs' in path:
            return {'check_runs': self.runs}
        if '/branches?' in path:
            return []
        if '/pulls?' in path:
            return [row for row in self.pulls if not row.get('merged_at') or 'state=all' in path]
        if '/pulls/' in path:
            return {'merged_at': stamp(ago(30)) if path.endswith(('/5', '/6')) else None}
        raise AssertionError(path)


class Collected(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / 'ws'
        self.root.mkdir()
        fixture(self.root)

    def collect(self, reader, *, changes=(), root=None):
        workspace = load_workspace(root or self.root)
        scope_graph, records, _ = workspace_scope_graph(workspace)
        scope_graph = ScopeGraph('workspace:w', scope_graph.release_lanes,
                                 scope_graph.lane_projects, graph().project_tasks)
        return scope_graph, collect_pulse_events(
            workspace, graph=scope_graph, changes=list(changes), since=SINCE, end=END,
            read=reader, records=records, board_codec=CODEC)

    def test_a_board_cut_off_by_pagination_is_a_partial_read(self):
        full_page = [post(n, 1, 'CLAIM orchestrator@i-1 lane=alpha;') for n in range(100)]
        scope_graph, events = self.collect(Reader({10: full_page}))
        self.assertTrue(any(gap.startswith('board org/app#10: comments truncated') for gap in events.gaps))
        row = rows(build_pulse(scope_graph, end=END, events=events))['lane:alpha']
        self.assertEqual(row.state, 'UNKNOWN')
        self.assertTrue(all(counts.partial for counts in row.windows))

    def test_wake_claims_are_wakes_never_task_claims(self):
        boards = {10: [post(1, 1, 'CLAIM orchestrator@i-1 lane=alpha; slot=slot:x'),
                       post(2, 2, 'CLAIM lead@i-2 lane=otto-default;'),
                       post(3, 1, 'CLAIM orchestrator@i-3 lane=alpha;', author='stranger')]}
        _, events = self.collect(Reader(boards))
        self.assertEqual(sorted(scope for scope, _ in events.wakes), ['lane:alpha', 'workspace:w'])
        self.assertEqual(dict(events.last_heard)['lane:alpha'], ago(1).isoformat())
        self.assertNotIn('started', {point.state for point in events.checkpoints})

    def test_a_block_resolves_on_an_answer_or_an_unblocked_status_only(self):
        lead = dict(author='boss', association='MEMBER')
        boards = {10: [
            post(1111111, 9, message('alpha-orchestrator', 'BLOCKED', 'Needs a host', message_id='m1')),
            post(2222222, 8, message('beta-orchestrator', 'BLOCKED', 'Needs a ruling', message_id='m2')),
            post(3333333, 7, message('gamma-orchestrator', 'BLOCKED', 'Needs money', message_id='m3')),
            post(4444444, 6, message('otto-lead', 'RULING', 'Use the spare host', reply_to='1111111'), **lead),
            post(5555555, 5, message('beta-orchestrator', 'STATUS', 'check-in: ok | blocked=0')),
            post(6666666, 4, message('otto-lead', 'RULING', 'Unrelated ruling'), **lead),
        ]}
        _, events = self.collect(Reader(boards))
        self.assertEqual({(b.summary, b.resolved, b.resolved_by) for b in events.blockers},
                         {('Needs a host', True, 'otto-lead'),
                          ('Needs a ruling', True, 'beta-orchestrator'),
                          ('Needs money', False, None)})

    def test_asks_name_every_role_and_a_newer_ledger_closes_them(self):
        def ledger(*lines):
            return message('otto-lead', 'STATUS', '\n'.join(lines))

        link = 'https://github.com/org/app/issues/10#issuecomment-9'
        loop = lambda ref, state, owners, expect: (
            f'LOOP: org/app#{ref} | {state} | owner={owners} | receipt={link} | expect={expect}')
        boards = {10: [
            post(1, 5, ledger(loop(30, 'PENDING', 'otto-lead', 'old-ask@2026-12-10T10:00:00Z'))),
            post(2, 1, ledger(
                loop(30, 'VERIFIED_MOVING', 'otto-lead', 'done@2026-12-10T10:00:00Z'),
                loop(31, 'PENDING', '@boss;otto-lead', 'approve-the-plan@2026-12-10T15:00:00Z'),
                loop(32, 'PENDING', 'alpha-orchestrator', 'dispatch-next-card@2026-12-10T13:00:00Z'))),
        ]}
        _, events = self.collect(Reader(boards))
        self.assertEqual([(a.ref, a.owners, a.scope, a.action, a.deadline, a.receipt) for a in events.asks], [
            ('org/app#32', ('alpha-orchestrator',), 'lane:alpha', 'dispatch next card',
             '2026-12-10T13:00:00+00:00', link),
            ('org/app#31', ('owner', 'otto-lead'), None, 'approve the plan',
             '2026-12-10T15:00:00+00:00', link)])

    def test_a_green_pull_request_awaiting_a_code_owner_is_one_owner_ask(self):
        url = 'https://github.com/org/app/pull/7'
        opened = dict(number=7, title='Pin the tool', html_url=url, draft=False,
                      updated_at=stamp(ago(1)), head={'sha': 'h7'},
                      requested_reviewers=[{'login': 'boss'}])
        green = [{'status': 'completed', 'conclusion': 'success'}]
        _, events = self.collect(Reader(pulls=[opened], runs=green), changes=[review(7, 4, role='control')])
        self.assertEqual(events.awaiting, {'org/app#7'})
        self.assertEqual([(a.owners, a.scope, a.ref, a.receipt, a.age_s) for a in events.asks],
                         [(('owner',), 'lane:alpha', 'org/app#7', url, 4 * 3600)])
        red = [{'status': 'completed', 'conclusion': 'failure'}]
        _, events = self.collect(Reader(pulls=[opened], runs=red), changes=[review(7, 4)])
        self.assertEqual((events.awaiting, events.asks), (frozenset(), ()))

    def test_a_wait_on_a_merged_pull_request_is_stale(self):
        _, events = self.collect(Reader())
        self.assertEqual([(w.scope, w.ref, w.source) for w in events.stale_waits],
                         [('project:a', 'org/app#5', 'projects/a/plan.md')])

    def test_ticks_come_from_history_and_a_shallow_clone_reports_them_unknown(self):
        git(self.temp, 'clone', '-q', str(self.root), 'full')
        scope_graph, events = self.collect(Reader(), root=self.temp / 'full')
        self.assertEqual([(p.card, p.state, p.evidence) for p in events.checkpoints],
                         [('A-1', 'ticked', '#3 10:00')])
        self.assertIn('task-event refs not on remote: card starts are unread', events.gaps)
        counts = rows(build_pulse(scope_graph, end=END, events=events))['lane:alpha'].windows
        self.assertEqual([(c.cards_started, c.cards_ticked) for c in counts],
                         [(None, 0), (None, 1), (None, 1)])

        git(self.temp, 'clone', '-q', '--depth', '1', f'file://{self.root}', 'shallow')
        scope_graph, events = self.collect(Reader(), root=self.temp / 'shallow')
        self.assertEqual(events.ticks_unread, {'project:a', 'project:b'})
        result = build_pulse(scope_graph, end=END, events=events)
        self.assertEqual({c.cards_ticked for c in rows(result)['workspace:w'].windows} or {None}, {None})


class EveryZoom(unittest.TestCase):
    """Documents read end to end obey the contract the renderer builds against."""

    def test_one_read_of_the_widest_window_keeps_the_contract_at_every_zoom(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)

            def pull(number, hours, branch, *, merged_hours=None):
                at = merged_hours is not None and stamp(ago(merged_hours))
                return dict(number=number, head={'ref': branch, 'sha': f'h{number}'},
                            base={'ref': 'main'}, created_at=stamp(ago(hours)), merged_at=at or None,
                            closed_at=at or None, updated_at=at or stamp(ago(hours)))

            boards = {10: [post(1, 0.5, 'CLAIM orchestrator@i-1 lane=alpha;'),
                           post(2, 2, message('alpha-orchestrator', 'GO', 'task: A-2'))]}
            reader = Reader(boards, [pull(1, 3, 'x', merged_hours=0.5), pull(2, 9, 'y', merged_hours=2),
                                     pull(4, 6, 'z')])
            workspace = load_workspace(root)
            documents = {}
            for zoom, scope in (('workspace', None), ('lane', 'lane:alpha'), ('project', 'project:a')):
                result = read_pulse(workspace, scope=scope, end=END, sources=workspace_scope_graph(workspace),
                                    invoke=None, read=reader, dates=lambda _, shas: {},
                                    adherence=adherence, contracts=dispatch_types, control_dir=tmp,
                                    board_codec=CODEC)
                documents[zoom] = json.loads(result.to_json())
        self.assertTrue(all(f'since={stamp(SINCE)}' in path for path in reader.paths if '/comments?' in path))
        workspace_row = documents['workspace']['summary']
        self.assertEqual([c['merged_product'] for c in workspace_row['windows']], [1, 2, 2])
        self.assertEqual(documents['workspace']['workspace'], 'workspace:sample')
        self.assertEqual(documents['project']['summary']['in_progress_card_ids'], ['task:a/A-2'])
        with mock.patch.object(contract, 'SAMPLE', documents):
            checks = unittest.defaultTestLoader.loadTestsFromTestCase(contract.PulseV2Contract)
            outcome = unittest.TestResult()
            checks.run(outcome)
        self.assertEqual([text for _, text in (*outcome.errors, *outcome.failures)], [])


if __name__ == '__main__':
    unittest.main()
