"""``otto.pulse/2``: what boards, records and repositories prove, cut into windows."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from otto import adherence, gh
from otto.cli import _board_codec
from otto.config import load_workspace
from otto.packs.boards.boards import continuation_link
from otto.packs.boards.checkin import parse_pulse
from otto.packs.boards.comms import RESOLUTION_MESSAGE_TYPES, parse_field_block
from otto.packs.delivery import dispatch_types
from otto.packs.delivery.dispatch_types import ScopeGraph, workspace_scope_graph
from otto.pulse import build_pulse, read_pulse
from otto.pulse_render import render_pulse
from otto.pulse_events import (STATE_LOOKBACK, AskItem, BoardCodec, CardProgress, PulseEventsBundle,
                               TaskLogs, _is_stale_holder, collect_pulse_events, progress_text)
from otto.task_events import TaskEvent, project_task_states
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
        old = review(2, 30)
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

    def test_a_lane_that_needs_you_still_carries_the_jam_its_verdict_does_not_name(self):
        """A row's ask outranks ``JAMMED`` in its verdict (so the lane reads ``NEEDS YOU``), but the
        proven overdue review is a fact about it and stays on the row for the compact view to show."""
        events = PulseEventsBundle(asks=(ask('org/app#9', 'lane:alpha'),),
                                   awaiting=frozenset({'org/app#9'}))
        lane = rows(document([review(4, 30), review(9, 4, role='control')], events=events))['lane:alpha']
        self.assertEqual((lane.state, lane.jammed_by), ('NEEDS YOU', None))
        self.assertEqual(lane.overdue_jams, ({'id': 'org/app#4', 'base_ref': 'main'},))
        moving = rows(document([review(4, 30), review(9, 4, role='control'), merged(1, 1)],
                               events=events))['lane:alpha']
        self.assertEqual(moving.overdue_jams, ())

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
        waiting = document([ancient, draft, records, review(4, 30)], events=events)
        self.assertEqual((rows(waiting)['lane:alpha'].state, rows(waiting)['lane:alpha'].jammed_by),
                         ('JAMMED', 'org/app#4'))

    def test_a_row_that_merged_product_is_not_jammed_however_narrow_the_window(self):
        overdue = review(4, 30)
        for windows in (('1h',), ('1h', '3h', '24h')):
            with self.subTest(windows=windows):
                lane = rows(document([overdue, merged(1, 6)], windows=windows))['lane:alpha']
                self.assertEqual((lane.state == 'JAMMED', lane.jammed_by), (False, None))
        unread = PulseEventsBundle(gaps=('board org/app#10: unread: offline',), boards_unread=1)
        self.assertEqual(rows(document([overdue], events=unread))['lane:alpha'].state, 'JAMMED')
        superseded = PulseEventsBundle(reviews=(('org/app#4', 'superseded'),))
        self.assertNotEqual(rows(document([overdue], events=superseded))['lane:alpha'].state, 'JAMMED')

    def test_a_jammed_row_lists_every_overdue_review_oldest_first_with_its_base(self):
        old = replace(review(7, 40), base='release/19/main')
        changes = [review(4, 30), old, review(5, 2), review(6, 35, draft=True)]
        lane = rows(document(changes))['lane:alpha']
        self.assertEqual((lane.state, lane.jammed_by), ('JAMMED', 'org/app#7'))
        self.assertEqual(lane.overdue_jams, ({'id': 'org/app#7', 'base_ref': 'release/19/main'},
                                             {'id': 'org/app#4', 'base_ref': 'main'}))
        moving = rows(document([*changes, merged(1, 1)]))['lane:alpha']
        self.assertEqual(moving.overdue_jams, ())

    def test_release_lane_and_unplaced_rows_add_up_without_counting_twice(self):
        shared = ScopeGraph('workspace:w', {'release:r': ['lane:alpha'], 'release:s': ['lane:beta']},
                            {'lane:alpha': ['project:a'], 'lane:beta': ['project:a', 'project:b']},
                            {'project:a': ['task:a/A-1'], 'project:b': [], 'project:c': []})
        changes = [merged(1, 0.5, release='release:r'), merged(2, 0.5, release='release:s'),
                   merged(3, 0.5), merged(4, 0.5, 'project:b'), merged(5, 0.5, 'project:c'),
                   merged(6, 0.5, None), review(7, 1), review(8, 1, 'lane:beta')]
        for scope in (None, 'release:r', 'release:s', 'lane:alpha', 'lane:beta'):
            with self.subTest(scope=scope):
                result = build_pulse(shared, end=END, changes=changes, scope=scope)
                children = [row for row in result.children if row.kind != 'release']
                self.assertEqual(sum(row.windows[-1].merged_product for row in children if row.windows),
                                 result.summary.windows[-1].merged_product)
                self.assertEqual(sum(row.open_prs for row in children), result.summary.open_prs)
        workspace = build_pulse(shared, end=END, changes=changes)
        by_scope = rows(workspace)
        # Each release's own lane wins; with two open lanes and no release, neither does.
        self.assertEqual([row['owner'] for row in sorted(workspace.changes, key=lambda r: r['id'])],
                         ['lane:alpha', 'lane:beta', None, 'lane:beta', 'project:c', None])
        self.assertEqual({key for key in by_scope if key.startswith('unplaced')}, {'unplaced'})
        self.assertEqual(by_scope['release:s'].windows[-1].merged_product, 2)
        closed = PulseEventsBundle(inactive_lanes=frozenset({'lane:beta'}))
        sole = build_pulse(shared, end=END, changes=[merged(3, 0.5)], events=closed)
        self.assertEqual(sole.changes[0]['owner'], 'lane:alpha')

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

    def test_record_merges_shrink_before_any_product_merge_and_full_drops_nothing(self):
        text = dict(title='A long title about one change ' * 4, url='https://github.com/org/app/pull/1',
                    branch='records/something-long', author='app/worker', merger='app/lead')
        changes = [merged(n, n / 40, **text) for n in range(1, 81)]
        changes += [merged(n, n / 400, role='control', **text) for n in range(1000, 1400)]
        result = document(changes)
        emitted = json.loads(result.to_json())
        self.assertLess(len(result.to_json().encode()), 100_000)
        self.assertEqual(emitted['summary']['windows'][-1]['merged_records'], 400)
        self.assertEqual(sum(row['role'] == 'deliverable' for row in emitted['changes']), 80)
        self.assertEqual(emitted['omitted']['record_details'], 400)
        self.assertEqual(len(emitted['changes']) + emitted['omitted'].get('changes', 0), 480)
        whole = json.loads(result.to_json(full=True))
        self.assertEqual((len(whole['changes']), whole['omitted']), (480, {}))

    def test_a_gap_about_another_project_stays_out_of_a_scoped_read(self):
        promotion = 'org/app#99: promotion of release/1/plan-78: constituents are unknown'
        graph_ = ScopeGraph('workspace:w', {}, {}, {'project:55-x': [], 'project:78-y': []})
        for scope, shown in ((None, True), ('project:55-x', False), ('project:78-y', True)):
            with self.subTest(scope=scope):
                result = build_pulse(graph_, end=END, scope=scope, errors=[promotion, 'org/app: offline'])
                self.assertEqual((promotion in result.gaps, 'org/app: offline' in result.gaps),
                                 (shown, True))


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


#: Task tables recording no ticks: neither has a ``Progress`` column.
FIVE_COLUMNS = ('| Task | Depends on | Outcome | Owns | Focused proof |\n'
                '| --- | --- | --- | --- | --- |\n| B-1 only | — | x | y | z |\n')
QUEUED = ('| Task | Depends on | Owns | Focused proof |\n| --- | --- | --- | --- |\n'
          '| B-1 only | — | y | z |\n')


def logs(**plans):
    """The event logs of the plans named, as one read of their refs folds them."""
    return TaskLogs(plans, {plan: project_task_states(events) for plan, events in plans.items()})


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


def message(sender, kind, body, *, reply_to='none', message_id='', run='fixture',
            to='otto-lead', **envelope):
    head = [f'run: {run}', f'message_id: {message_id}', f'from: {sender}', f'to: {to}',
            f'type: {kind}', f'reply_to: {reply_to}', *(f'{name}: {value}' for name, value in envelope.items())]
    return '\n'.join(head) + '\n\n' + body


def checkin_first(line, *, sender='alpha-orchestrator', subagents='subagents: 0',
                  body='RIGHT: nothing held.', **envelope):
    """A post opening with the terminal check-in preface, ahead of its envelope (RM#22)."""
    return f'{line}\n{subagents}\n\n{message(sender, "STATUS", body, **envelope)}'


def checkin_contiguous(line, *, sender='alpha-orchestrator', subagents='subagents: 0',
                       body='RIGHT: nothing held.', **envelope):
    """A post carrying its check-in preface and its envelope in ONE paragraph (RM#22)."""
    return f'{line}\n{subagents}\n{message(sender, "STATUS", body, **envelope)}'


def bot_checkin(number, hours, line, *, to='owner', run='fixture', from_session=''):
    """A check-in a shared bot account posts, addressed ``to:`` whoever it names."""
    envelope = {'run': run}
    if from_session:
        envelope.update({'from_session': from_session, 'to_session': from_session})
    body = message('alpha-orchestrator', 'STATUS', line, to=to, **envelope)
    return dict(id=number, body=body, created_at=stamp(ago(hours)),
                user={'login': 'agent-bot[bot]', 'type': 'Bot'}, author_association='NONE')


def person_checkin(number, hours, line, *, to='owner', run='fixture'):
    """The same check-in posted by a person's own account, not by a bot."""
    return dict(bot_checkin(number, hours, line, to=to, run=run),
                user={'login': 'agent-bot[bot]'})


class Reader:
    """A budgeted GitHub GET over canned boards and pull requests."""

    def __init__(self, boards=None, pulls=(), comments=()):
        self.boards, self.pulls, self.paths = boards or {}, list(pulls), []
        self.comments = list(comments)

    def __call__(self, path):
        self.paths.append(path)
        if '/issues/comments?' in path:
            return self.comments
        if '/comments?' in path:
            rows = self.boards.get(int(path.split('/issues/')[1].split('/')[0]), [])
            if 'since=' not in path:  # a numbered page of the whole board
                page = int(path.rpartition('page=')[2])
                return rows[(page - 1) * 100:page * 100]
            since = path.split('since=')[1].split('&')[0]
            return [row for row in rows if row['created_at'] >= since]
        if '/issues/' in path:
            return {'comments': len(self.boards.get(int(path.rpartition('/')[2]), []))}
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

    def collect(self, reader, *, changes=(), root=None, since=SINCE, tasks=None, task_logs=None,
                codec=CODEC):
        workspace = load_workspace(root or self.root)
        scope_graph, records, _ = workspace_scope_graph(workspace)
        scope_graph = ScopeGraph('workspace:w', scope_graph.release_lanes,
                                 scope_graph.lane_projects, tasks or graph().project_tasks)
        return scope_graph, collect_pulse_events(
            workspace, graph=scope_graph, changes=list(changes), since=since, end=END,
            read=reader, records=records, board_codec=codec, task_logs=task_logs)

    def commit_table(self, project, text):
        (self.root / f'projects/{project}/tasks.md').write_text(text)
        git(self.root, 'commit', '-qam', f'table {project}', at=ago(2))

    def assert_ticks_survive_an_unread_project(self, ticks, unread_table):
        cards = [f'A-{n}' for n in range(1, ticks + 1)]
        self.commit_table('a', TABLE.format(''.join(f'| {c} card | — | [x] | x |\n' for c in cards)))
        self.commit_table('b', unread_table)
        scope_graph, events = self.collect(Reader(), tasks={
            'project:a': [f'task:a/{c}' for c in cards], 'project:b': ['task:b/B-1']})
        self.assertEqual(events.ticks_unread, {'project:b'})

        result = build_pulse(scope_graph, end=END, events=events)
        counts = {scope: (row.windows[-1].cards_ticked, row.windows[-1].cards_ticked_floor)
                  for scope, row in rows(result).items() if scope in ('workspace:w', 'release:r')}
        self.assertEqual(counts, {'workspace:w': (ticks, True), 'release:r': (ticks, True)})
        text = render_pulse(result, full=True)
        self.assertIn(f'ticked \u2265{ticks}', text)
        self.assertIn('card ticks unread for 1 projects: b', text)
        # Nothing ticked in the last hour, and only one of the two projects could show it.
        self.assertIn('ticked \u22650', render_pulse(build_pulse(scope_graph, '1h', end=END,
                                                                 events=events)))

        covered = build_pulse(scope_graph, end=END, events=events, scope='project:a')
        self.assertIn(f'ticked {ticks}', render_pulse(covered))
        self.assertFalse(any(gap.startswith('card ticks') for gap in covered.gaps))
        unseen = build_pulse(scope_graph, end=END, events=events, scope='project:b')
        self.assertIsNone(unseen.summary.windows[-1].cards_ticked)
        self.assertIn('ticked \u2013', render_pulse(unseen))
        self.assertIn('card ticks unread for 1 projects: b', unseen.gaps)

    def test_a_five_column_project_leaves_the_ticks_read_elsewhere_as_a_floor(self):
        self.assert_ticks_survive_an_unread_project(4, FIVE_COLUMNS)

    def test_a_queued_project_without_progress_leaves_the_other_ticks_as_a_floor(self):
        self.assert_ticks_survive_an_unread_project(3, QUEUED)

    def test_a_wholly_covered_scope_reads_an_exact_zero_tick_and_a_floor_of_zero_starts(self):
        scope_graph, events = self.collect(Reader(), task_logs=logs(a=[], b=[]))
        result = build_pulse(scope_graph, '1h', end=END, events=events)
        [window] = json.loads(result.to_json())['summary']['windows']
        self.assertEqual((window['cards_started'], window['cards_ticked']), (0, 0))
        # No branch or pull request is linked, and that proves only a lower bound of starts.
        self.assertTrue(window['cards_started_floor'])
        self.assertNotIn('cards_ticked_floor', window)
        line = next(line for line in render_pulse(result).splitlines() if line.startswith('Cards started'))
        self.assertRegex(line, r'Cards started\s+\u22650\b')
        self.assertIn('ticked 0', line)

    def test_ticks_no_project_records_are_unread_and_never_zero(self):
        self.commit_table('a', FIVE_COLUMNS.replace('B-1', 'A-1'))
        self.commit_table('b', QUEUED)
        scope_graph, events = self.collect(Reader())
        result = build_pulse(scope_graph, end=END, events=events)
        self.assertEqual({(c.cards_ticked, c.cards_ticked_floor) for c in result.summary.windows},
                         {(None, False)})
        self.assertIn('ticked \u2013', render_pulse(result))

    def test_a_go_post_is_permission_and_starts_nothing(self):
        boards = {10: [post(1, 3, message('alpha-orchestrator', 'GO', 'task: A-2'))]}
        scope_graph, events = self.collect(Reader(boards))
        result = build_pulse(scope_graph, end=END, events=events)
        widest = result.summary.windows[-1]
        self.assertEqual((widest.cards_started, widest.cards_started_floor,
                          widest.cards_ticked, widest.cards_ticked_floor), (0, True, 1, False))
        self.assertFalse(result.started_known)
        line = next(line for line in render_pulse(result).splitlines()
                    if line.startswith('Cards started'))
        self.assertIn('\u22650', line)
        self.assertIn('ticked 1', line)
        # The card is still read as in hand: custody is what the GO tells.
        self.assertEqual(rows(result)['lane:alpha'].in_progress_card_ids, ('task:a/A-2',))

    def test_a_board_admit_start_line_is_not_a_start(self):
        admit = message('alpha-orchestrator', 'STATUS', 'ADMIT START [1] A-2\n\ntask: A-2')
        boards = {10: [post(1, 1, admit)]}
        scope_graph, events = self.collect(Reader(boards), task_logs=logs(a=[], b=[]))
        result = build_pulse(scope_graph, '3h', end=END, events=events, scope='project:a')
        self.assertEqual([(c.cards_started, c.cards_started_floor) for c in result.summary.windows],
                         [(0, True)])

    def test_ticks_can_be_a_floor_while_starts_are_a_floor_of_zero(self):
        self.commit_table('b', QUEUED)
        git(self.temp, 'clone', '-q', '--depth', '1', f'file://{self.root}', 'shallow')
        scope_graph, events = self.collect(Reader(), root=self.temp / 'shallow',
                                           task_logs=logs(a=[], b=[]))
        result = build_pulse(scope_graph, end=END, events=events)
        widest = result.summary.windows[-1]
        self.assertEqual((widest.cards_started, widest.cards_started_floor,
                          widest.cards_ticked, widest.cards_ticked_floor), (0, True, 0, True))
        self.assertTrue(result.started_known)

    def test_a_project_publishing_events_keeps_the_ticks_its_progress_column_records(self):
        claim = TaskEvent(schema_version=1, event_id='e1', ts=stamp(ago(3)), plan='a',
                          task_id='A-2', kind='claim', actor='worker')
        scope_graph, events = self.collect(Reader(), task_logs=logs(a=[claim]))
        result = build_pulse(scope_graph, end=END, events=events, scope='project:a')
        widest = result.summary.windows[-1]
        # The claim is custody: it starts nothing, so the only start is the floor of zero.
        self.assertEqual((widest.cards_started, widest.cards_started_floor,
                          widest.cards_ticked, widest.cards_ticked_floor), (0, True, 1, False))
        self.assertEqual(widest.cards_claimed, 1)

    ACCEPTED = '[x] [MERGED](https://github.com/org/app/pull/3)'

    def acceptance(self, event_id, kind, hours):
        meta = {'status': self.ACCEPTED} if kind == 'tick' else None
        return TaskEvent(schema_version=1, event_id=event_id, ts=stamp(ago(hours)), plan='a',
                         task_id='A-2', kind=kind, actor='worker', meta=meta)

    def mirror_checkbox(self, hours):
        """A commit ticking A-2 in ``tasks.md``, as a reconcile of the task event ref does."""
        (self.root / 'projects/a/tasks.md').write_text(TABLE.format(
            f'| A-1 first | — | {self.ACCEPTED} | x |\n| A-2 second | — | {self.ACCEPTED} | x |\n'))
        git(self.root, 'commit', '-qam', 'reconcile A-2 (#1442)', at=ago(hours))

    def accepted_cards(self, events):
        """``(A-2 done now, {window: cards A-2 was accepted in})`` over 1h, 3h, 24h and 48h."""
        scope_graph, collected = self.collect(Reader(), since=END - timedelta(hours=48), task_logs=logs(a=events))
        result = build_pulse(scope_graph, end=END, events=collected, scope='task:a/A-2',
                             windows=('1h', '3h', '24h', '48h'))
        done = next(card.ticked for card in collected.cards if card.id == 'task:a/A-2')
        return done, {w: c.cards_ticked for w, c in self.windows(result).items()}

    def test_an_acceptance_undone_later_is_still_history_while_the_card_is_open(self):
        done, ticked = self.accepted_cards([self.acceptance('t', 'tick', 2), self.acceptance('u', 'untick', 0.5)])
        self.assertFalse(done)
        self.assertEqual(ticked, {'1h': 0, '3h': 1, '24h': 1, '48h': 1})

    def test_a_card_accepted_again_after_a_reopening_moves_once_and_its_mirrored_box_never(self):
        self.mirror_checkbox(0.5)
        done, ticked = self.accepted_cards([
            self.acceptance('t1', 'tick', 30), self.acceptance('u', 'untick', 4),
            self.acceptance('t2', 'tick', 2)])
        self.assertTrue(done)
        self.assertEqual(ticked, {'1h': 0, '3h': 1, '24h': 1, '48h': 1})

    def test_a_box_mirroring_an_acceptance_already_in_the_task_events_is_not_a_second_one(self):
        self.mirror_checkbox(2)
        done, ticked = self.accepted_cards([self.acceptance('t', 'tick', 30)])
        self.assertTrue(done)
        self.assertEqual(ticked, {'1h': 0, '3h': 0, '24h': 0, '48h': 1})

    def windows(self, result):
        """``{window: counts}`` of the summary the document was read for."""
        return {counts.window: counts for counts in result.summary.windows}

    def claim(self, task, hours):
        return TaskEvent(schema_version=1, event_id=f'c-{task}-{hours}', ts=stamp(ago(hours)), plan='a',
                         task_id=task, kind='claim', actor='worker')

    def test_coverage_names_only_the_projects_inside_the_scope(self):
        self.commit_table('b', FIVE_COLUMNS)
        scope_graph, events = self.collect(Reader())          # no event log: every start is unread
        whole = build_pulse(scope_graph, end=END, events=events)
        self.assertEqual((whole.starts_unread, whole.ticks_unread),
                         (('project:a', 'project:b'), ('project:b',)))
        a = build_pulse(scope_graph, end=END, events=events, scope='lane:alpha')
        self.assertEqual((a.starts_unread, a.ticks_unread), (('project:a',), ()))
        b = build_pulse(scope_graph, end=END, events=events, scope='project:b')
        self.assertEqual((b.starts_unread, b.ticks_unread), (('project:b',), ('project:b',)))
        # The gaps are written from those sets, so a zoom never names a project it does not hold.
        self.assertIn('card custody is unread for a', '\n'.join(a.gaps))
        self.assertNotIn('a, b', '\n'.join(a.gaps))
        self.assertFalse([gap for gap in a.gaps if gap.startswith('card ticks unread')])
        self.assertIn('task-event refs not on remote for 1 projects: card custody is unread for b', b.gaps)
        self.assertIn('card ticks unread for 1 projects: b', b.gaps)
        self.assertIn('task-event refs not on remote for 2 projects: card custody is unread for a, b',
                      whole.gaps)
        # Sorted, unique, and only said when something is unread.
        emitted = json.loads(whole.to_json())
        self.assertEqual((emitted['starts_unread'], emitted['ticks_unread']),
                         (['project:a', 'project:b'], ['project:b']))
        scope_graph, events = self.collect(Reader(), task_logs=logs(a=[], b=[]))
        covered = json.loads(build_pulse(scope_graph, end=END, events=events).to_json())
        self.assertNotIn('starts_unread', covered)
        self.assertNotIn('ticks_unread', covered)

    def test_unread_coverage_never_poisons_a_moving_verdict(self):
        scope_graph, events = self.collect(Reader(), changes=[merged(1, 1)])
        result = build_pulse(scope_graph, end=END, events=events, changes=[merged(1, 1)])
        self.assertTrue(result.starts_unread)
        self.assertEqual(rows(result)['lane:alpha'].state, 'MOVING')
        self.assertFalse(any(counts.partial for counts in rows(result)['lane:alpha'].windows))
        self.assertTrue(all(counts.window in ('1h', '3h', '24h') for counts in result.summary.windows))

    def test_each_window_counts_the_first_linked_pull_request_inside_it(self):
        # B-1's pull request opened two hours ago, its GO three: only the pull request is a
        # start, so the 1h window holds none and the 3h window one, each a lower bound.
        boards = {20: [post(1, 3, message('beta-orchestrator', 'GO', 'task: B-1'))]}
        opened = review(9, 2, scope='task:b/B-1')
        scope_graph, events = self.collect(Reader(boards), changes=[opened], task_logs=logs(a=[]))
        result = build_pulse(scope_graph, end=END, events=events, changes=[opened],
                             scope='project:b', windows=('1h', '3h'))
        by_window = self.windows(result)
        self.assertEqual((by_window['1h'].cards_started, by_window['1h'].cards_started_floor), (0, True))
        self.assertEqual((by_window['3h'].cards_started, by_window['3h'].cards_started_floor), (1, True))
        line = next(line for line in render_pulse(result).splitlines() if line.startswith('Cards started'))
        self.assertRegex(line, r'Cards started\s+\u22650\s+\u22651\b')

    def test_an_explicit_claim_and_an_earlier_go_are_custody_and_start_nothing(self):
        boards = {10: [post(1, 5, message('alpha-orchestrator', 'GO', 'task: A-2'))]}
        scope_graph, events = self.collect(Reader(boards), task_logs=logs(a=[self.claim('A-2', 2)], b=[]))
        result = build_pulse(scope_graph, end=END, events=events, scope='project:a',
                             windows=('3h', '24h'))
        narrow, wide = self.windows(result)['3h'], self.windows(result)['24h']
        # Claimed is custody, counted from the event; neither it nor the GO is a start.
        self.assertEqual((narrow.cards_started, narrow.cards_claimed), (0, 1))
        self.assertEqual((wide.cards_started, wide.cards_claimed), (0, 1))
        self.assertEqual((narrow.cards_claimed_floor, wide.cards_claimed_floor), (False, False))
        line = next(line for line in render_pulse(result).splitlines() if line.startswith('Cards started'))
        self.assertIn('claimed 1/1', line)
        self.assertNotIn('ticked 1/', line)

    def test_claims_are_exact_where_every_log_was_read_a_floor_where_some_were_and_unread_otherwise(self):
        claimed = self.claim('A-2', 2)
        scope_graph, events = self.collect(Reader(), task_logs=logs(a=[claimed], b=[]))
        whole = self.windows(build_pulse(scope_graph, end=END, events=events))['3h']
        self.assertEqual((whole.cards_claimed, whole.cards_claimed_floor), (1, False))
        scope_graph, events = self.collect(Reader(), task_logs=logs(a=[claimed]))
        mixed = self.windows(build_pulse(scope_graph, end=END, events=events))['3h']
        self.assertEqual((mixed.cards_claimed, mixed.cards_claimed_floor), (1, True))
        zero = self.windows(build_pulse(scope_graph, end=END, events=events, scope='lane:beta'))['3h']
        self.assertEqual(zero.cards_claimed, None)
        scope_graph, events = self.collect(Reader(), task_logs=logs(a=[], b=[]))
        empty = self.windows(build_pulse(scope_graph, end=END, events=events))['3h']
        self.assertEqual((empty.cards_claimed, empty.cards_claimed_floor), (0, False))
        # No log read for anything: claims are unread, never zero, and the page says nothing of them.
        scope_graph, events = self.collect(Reader())
        unread = build_pulse(scope_graph, end=END, events=events)
        self.assertEqual({counts.cards_claimed for counts in unread.summary.windows}, {None})
        self.assertNotIn('claimed', next(line for line in render_pulse(unread).splitlines()
                                         if line.startswith('Cards started')))
        self.assertNotIn('cards_claimed', json.dumps(json.loads(unread.to_json())['summary']))

    def test_uncarded_projects_do_not_create_false_claim_coverage(self):
        # Finding #9: when every carded project lacks a readable task-event ref,
        # an uncarded project in the same workspace must not turn None into 0(floor).
        scope_graph, events = self.collect(Reader())
        with_uncarded = replace(
            scope_graph,
            project_tasks={**scope_graph.project_tasks, 'project:c': ()},
        )
        unread = build_pulse(with_uncarded, end=END, events=events)
        for counts in unread.summary.windows:
            self.assertIsNone(counts.cards_claimed)
            self.assertFalse(counts.cards_claimed_floor)
        self.assertNotIn('claimed', next(line for line in render_pulse(unread).splitlines()
                                         if line.startswith('Cards started')))

    def test_control_pr_never_manufactures_a_card_start_checkpoint(self):
        # Finding #8: acceptance-record / control PRs opened after a deliverable lands
        # must not emit a 'started' checkpoint or inflate cards_started.
        landed = merged(7, 2.0, scope='task:a/A-2')
        control_open = replace(review(8, 0.8, scope='task:a/A-2'), role='control')
        control_merged = replace(merged(8, 0.5, scope='task:a/A-2'), role='control')
        still_open_control = replace(review(9, 0.3, scope='task:a/A-2'), role='control')
        changes = [landed, control_open, control_merged, still_open_control]
        scope_graph, events = self.collect(Reader(), changes=changes, task_logs=logs(a=[], b=[]))
        result = build_pulse(scope_graph, end=END, events=events, changes=changes,
                             scope='project:a', windows=('1h', '3h'))
        hour = self.windows(result)['1h']
        self.assertEqual((hour.cards_started, hour.cards_landed), (0, 0))
        started = [point for point in result.checkpoints if point.card == 'A-2' and point.state == 'started']
        self.assertEqual(started, [])

    def test_a_pull_request_opened_and_merged_in_one_window_starts_and_lands_without_accepting(self):
        opened, landed = review(7, 0.8, scope='task:a/A-2'), merged(7, 0.5, scope='task:a/A-2')
        scope_graph, events = self.collect(Reader(), changes=[opened, landed],
                                           task_logs=logs(a=[], b=[]))
        result = build_pulse(scope_graph, end=END, events=events, changes=[opened, landed],
                             scope='project:a', windows=('1h', '3h'))
        hour = self.windows(result)['1h']
        self.assertEqual((hour.cards_started, hour.cards_landed, hour.cards_ticked, hour.cards_claimed),
                         (1, 1, 0, 0))
        self.assertEqual({point.state for point in result.checkpoints if point.card == 'A-2'},
                         {'started', 'landed'})
        self.assertNotIn('ticked', {point.state for point in result.checkpoints if point.card == 'A-2'})

    def test_an_earlier_go_does_not_hide_the_pull_request_start_and_the_merge_is_its_own_landing(self):
        boards = {10: [post(1, 5, message('alpha-orchestrator', 'GO', 'task: A-2'))]}
        opened, landed = review(7, 0.8, scope='task:a/A-2'), merged(7, 0.5, scope='task:a/A-2')
        scope_graph, events = self.collect(Reader(boards), changes=[opened, landed],
                                           task_logs=logs(a=[], b=[]))
        result = build_pulse(scope_graph, end=END, events=events, changes=[opened, landed],
                             scope='project:a', windows=('1h', '24h'))
        hour, day = self.windows(result)['1h'], self.windows(result)['24h']
        self.assertEqual((hour.cards_started, hour.cards_landed, hour.cards_ticked), (1, 1, 0))
        self.assertEqual((day.cards_started, day.cards_landed), (1, 1))
        started = [point for point in result.checkpoints if point.card == 'A-2' and point.state == 'started']
        # The GO stays the card's custody row; only the pull request is a counted start.
        self.assertEqual([(point.at, point.linked) for point in started],
                         [(ago(5).isoformat(), False), (ago(0.8).isoformat(), True)])

    def test_a_shallow_history_floors_the_ticks_a_full_one_reads_exactly(self):
        git(self.temp, 'clone', '-q', '--depth', '1', f'file://{self.root}', 'shallow')
        for root, expect in ((self.root, ()), (self.temp / 'shallow', ('project:a',))):
            scope_graph, events = self.collect(Reader(), root=root, task_logs=logs(a=[], b=[]))
            result = build_pulse(scope_graph, end=END, events=events, scope='project:a')
            self.assertEqual(result.ticks_unread, expect, root)
            self.assertEqual(result.starts_unread, (), root)
            # A shallow clone has no tick baseline at all: unread, where the full history counts.
            self.assertEqual([counts.cards_ticked for counts in result.summary.windows],
                             [None] * 3 if expect else [0, 1, 1], root)

    def test_the_compact_document_with_coverage_and_claims_stays_inside_the_bound(self):
        self.commit_table('b', FIVE_COLUMNS)
        scope_graph, events = self.collect(Reader(), task_logs=logs(a=[self.claim('A-2', 2)]))
        result = build_pulse(scope_graph, end=END, events=events)
        text = result.to_json()
        self.assertLess(len(text.encode()), 100_000)
        loaded = json.loads(text)
        self.assertEqual(loaded['starts_unread'], ['project:b'])
        self.assertEqual([counts['cards_claimed'] for counts in loaded['summary']['windows']], [0, 1, 1])
        self.assertEqual({counts['cards_claimed_floor'] for counts in loaded['summary']['windows']}, {True})
        # ``--full`` is the same document, nothing trimmed.
        self.assertEqual(json.loads(result.to_json(full=True))['starts_unread'], ['project:b'])

    def event(self, task, kind, hours, **fields):
        meta = fields.pop('meta', None)
        return TaskEvent(schema_version=1, event_id=f'{kind}-{task}-{hours}', ts=stamp(ago(hours)), plan='a',
                         task_id=task, kind=kind, actor='worker', meta=meta, **fields)

    def shape(self, events):
        return [(r.task[-3:], r.stage, r.phase, r.pause, r.head, r.qualifies, r.verified)
                for r in events.handoffs]

    def test_typed_handoff_receipts_are_kept_whole_before_the_checkpoints_collapse(self):
        submitted = {'status': '[ ] [PR](https://github.com/org/app/pull/9)'}
        log = [self.event('A-2', 'claim', 5, meta={'run': 'r1'}),
               self.event('A-2', 'hold', 4, reason='gpu'),
               self.event('A-2', 'unhold', 3),
               self.event('A-2', 'evidence', 2.5, commit='abc1234', meta=submitted),
               self.event('A-2', 'evidence', 2, commit='abc1234', meta={**submitted, 'draft': True}),
               self.event('A-2', 'evidence', 1, commit='abc1234', meta={'verdict': 'HOLD'})]
        _, events = self.collect(Reader(), task_logs=logs(a=log, b=[]))
        self.assertEqual(self.shape(events), [
            ('A-2', 'dispatch', 'close', '', '', True, True),
            ('A-2', 'dispatch', 'pause', 'gpu', '', True, True),
            ('A-2', 'dispatch', 'resume', '', '', True, True),
            ('A-2', 'decision', 'open', '', 'abc1234', True, True),
            ('A-2', 'decision', 'open', '', 'abc1234', False, True),      # a bare draft opens nothing
            ('A-2', 'decision', 'close', '', 'abc1234', True, True)])
        self.assertEqual([r.run for r in events.handoffs][:1], ['r1'])
        self.assertEqual(events.handoffs[0].at, ago(5).isoformat())      # the event's own time
        # The collapsed checkpoints still read as before: no reviewed row in the transitions.
        self.assertNotIn('reviewed', {state for _, state, _ in events.transitions})

    def test_board_posts_are_receipts_only_through_their_own_typed_card(self):
        boards = {10: [post(1, 6, message('alpha-orchestrator', 'GO', 'task: A-2')),
                       post(2, 5, message('alpha-orchestrator', 'RESERVE', 'task: A-2')),
                       post(3, 4, message('alpha-orchestrator', 'READY-PROOF',
                                          'head: abc1234\ndraft: yes\n\nREADY-PROOF A-2')),
                       post(4, 3, message('alpha-orchestrator', 'READY-PROOF',
                                          'head: abc1234\n\nREADY-PROOF A-2')),
                       post(5, 2, message('alpha-orchestrator', 'GO', 'task: not a card')),
                       post(6, 1, message('alpha-orchestrator', 'STATUS', 'GO on A-2, probably'))]}
        _, events = self.collect(Reader(boards), task_logs=logs(a=[], b=[]))
        self.assertEqual([(r.stage, r.phase, r.qualifies) for r in events.handoffs],
                         [('dispatch', 'open', True), ('dispatch', 'close', True),
                          ('decision', 'open', False), ('decision', 'open', True)])
        self.assertEqual({r.task for r in events.handoffs}, {'task:a/A-2'})

    def test_an_open_handoff_is_a_drag_beside_an_unchanged_verdict_and_costs_no_request(self):
        go = post(1, 5, message('alpha-orchestrator', 'GO', 'task: A-2'))
        plain = post(1, 5, message('alpha-orchestrator', 'STATUS', 'task: A-2'))
        counted = {}
        for name, boards in (('with', {10: [go]}), ('without', {10: [plain]})):
            reader = Reader(boards)
            scope_graph, events = self.collect(reader, changes=[merged(1, 1)], task_logs=logs(a=[], b=[]))
            counted[name] = (sorted(reader.paths), scope_graph, events)
        # The same boards and pull requests are asked for, in the same number, either way.
        self.assertEqual(counted['with'][0], counted['without'][0])
        scope_graph, events = counted['with'][1:]
        result = build_pulse(scope_graph, end=END, events=events, changes=[merged(1, 1)])
        plain_result = build_pulse(scope_graph, end=END, events=counted['without'][2],
                                   changes=[merged(1, 1)])
        drag, = [row for row in result.bottlenecks if row.kind == 'drag']
        self.assertEqual((drag.id, drag.scope, drag.loud, drag.provisional, drag.drag.stage),
                         (f'drag:task:a/A-2|dispatch|{drag.refs[0]}', 'project:a', True, False, 'dispatch'))
        self.assertEqual(drag.drag.gross_s, 5 * 3600)
        self.assertEqual(plain_result.bottlenecks, ())
        # Not a verdict: every row reads the state it read without the receipt, MOVING included.
        self.assertEqual({r.scope: r.state for r in (result.summary, *result.children)},
                         {r.scope: r.state for r in (plain_result.summary, *plain_result.children)})
        self.assertEqual(rows(result)['lane:alpha'].state, 'MOVING')
        self.assertIn(drag.id, rows(result)['lane:alpha'].bottleneck_ids)
        self.assertEqual(json.loads(result.to_json())['bottlenecks'][0]['drag']['gross_s'], 5 * 3600)

    def status_board(self, *bodies):
        return {10: [post(n, 8 - n, message('alpha-orchestrator', 'STATUS', body)) for n, body in enumerate(bodies, 1)]}

    def test_a_lane_status_reports_receipts_of_a_board_the_read_does_not_hold(self):
        base = 'https://github.com/org/app/issues/'
        lines = [
            f'handoff: task:a/A-2 dispatch open {stamp(ago(6))} ref={base}1#issuecomment-11 by=lead '
            f'after={stamp(ago(5.9))}',
            f'handoff: task:a/A-2 dispatch close {stamp(ago(5))} ref={base}2#issuecomment-22 by=orch chain=22',
            f'handoff: task:a/A-2 decision open {stamp(ago(4.5))} ref={base}2#issuecomment-33 head=abc1234 chain=22 draft',
            f'handoff: task:a/A-2 dispatch pause {stamp(ago(5.5))} pause=gpu',
            f'handoff: task:a/A-2 decision close {stamp(ago(3))} ref={base}2#issuecomment-44 chain=22 edited',
        ]
        junk = ['handoff: task:zzz/Z-1 dispatch open ' + stamp(ago(2)),            # outside this lane
                'handoff: task:a/A-2 merge open ' + stamp(ago(2)),                 # not a handoff stage
                'handoff: task:a/A-2 dispatch pause ' + stamp(ago(2)) + ' pause=lunch',
                'handoff: task:a/A-2 dispatch open ' + stamp(ago(2)) + ' ref=a ref=b',
                'GO on task:a/A-2, probably ' + stamp(ago(2))]
        # The first receipt is repeated by the next hour's STATUS: still one receipt.
        _, events = self.collect(Reader(self.status_board('\n'.join(lines[:3]), '\n'.join([*lines[2:], *junk]))),
                                 task_logs=logs(a=[], b=[]))
        shaped = [(r.stage, r.phase, r.ref.rsplit('#', 1)[-1], r.actor, r.chain, r.head, r.pause, r.after,
                   r.qualifies, r.verified) for r in events.handoffs]
        self.assertEqual(shaped, [
            ('dispatch', 'open', 'issuecomment-11', 'lead', '', '', '', stamp(ago(5.9)), True, True),
            ('dispatch', 'pause', 'issuecomment-2', 'alpha-orchestrator', '', '', 'gpu', '', True, True),
            ('dispatch', 'close', 'issuecomment-22', 'orch', '22', '', '', '', True, True),
            ('decision', 'open', 'issuecomment-33', 'alpha-orchestrator', '22', 'abc1234', '', '', False, True),
            ('decision', 'close', 'issuecomment-44', 'alpha-orchestrator', '22', '', '', '', True, False)])
        self.assertEqual({r.task for r in events.handoffs}, {'task:a/A-2'})
        self.assertEqual({r.at for r in events.handoffs}, {stamp(ago(h)) for h in (6, 5.5, 5, 4.5, 3)})
        self.assertEqual(len(events.handoffs), 5)
        self.assertEqual([r.verified for r in events.handoffs if r.phase == 'close' and r.stage == 'decision'], [False])

    def test_a_status_projection_makes_the_pair_a_drag_with_no_request_for_the_other_board(self):
        order = f'handoff: task:a/A-2 dispatch open {stamp(ago(6))} ref=https://github.com/org/app/issues/1#issuecomment-11 after={stamp(ago(5.9))}'
        boards = self.status_board(order)
        reader = Reader(boards)
        scope_graph, events = self.collect(reader, changes=[merged(1, 1)], task_logs=logs(a=[], b=[]))
        plain = Reader(self.status_board('nothing to report'))
        self.collect(plain, changes=[merged(1, 1)], task_logs=logs(a=[], b=[]))
        self.assertEqual(sorted(reader.paths), sorted(plain.paths), 'the same requests, receipts or none')
        result = build_pulse(scope_graph, end=END, events=events, changes=[merged(1, 1)])
        drag, = [row for row in result.bottlenecks if row.kind == 'drag']
        self.assertEqual((drag.drag.stage, drag.loud, drag.drag.gross_s), ('dispatch', True, int(5.9 * 3600)))

    def test_a_board_cut_off_by_pagination_is_a_partial_read(self):
        full_page = [post(n, 1, 'CLAIM orchestrator@i-1 lane=alpha;') for n in range(100)]
        scope_graph, events = self.collect(Reader({10: full_page}))
        self.assertTrue(any(gap.startswith('board org/app#10: comments truncated') for gap in events.gaps))
        row = rows(build_pulse(scope_graph, end=END, events=events))['lane:alpha']
        self.assertEqual(row.state, 'UNKNOWN')
        self.assertTrue(all(counts.partial for counts in row.windows))

    def test_a_board_with_an_unreadable_comment_is_not_read_whole(self):
        broken = dict(post(2, 1, 'CLAIM orchestrator@i-1 lane=alpha;'), updated_at='not a time')
        _, events = self.collect(Reader({10: [post(1, 1, 'CLAIM orchestrator@i-1 lane=alpha;'), broken]}))
        self.assertTrue(any(gap.startswith('board org/app#10: unreadable comment') for gap in events.gaps))
        self.assertEqual(events.boards_unread, 1)
        self.assertEqual([read for board, _, read in events.boards if board == 'org/app#10'], [False])
        # The comments that did parse are still heard.
        self.assertTrue(events.wakes)

    def test_wake_claims_are_wakes_never_task_claims(self):
        boards = {10: [post(1, 1, 'CLAIM orchestrator@i-1 lane=alpha; slot=slot:x'),
                       post(2, 2, 'CLAIM lead@i-2 lane=otto-default;'),
                       post(3, 1, 'CLAIM orchestrator@i-3 lane=alpha;', author='stranger')]}
        _, events = self.collect(Reader(boards))
        self.assertEqual(sorted(scope for scope, _ in events.wakes), ['lane:alpha', 'workspace:w'])
        self.assertEqual(dict(events.last_heard)['lane:alpha'], ago(1).isoformat())
        self.assertNotIn('started', {point.state for point in events.checkpoints})

    def test_a_block_closes_on_a_resolved_line_never_on_an_answer_or_an_unblocked_status(self):
        lead = dict(author='boss', association='MEMBER')
        boards = {10: [
            post(1111111, 9, message('alpha-orchestrator', 'BLOCKED', 'Needs a host', message_id='m1')),
            post(2222222, 8, message('beta-orchestrator', 'BLOCKED', 'Needs a ruling', message_id='m2')),
            post(3333333, 7, message('gamma-orchestrator', 'BLOCKED', 'Needs money', message_id='m3')),
            post(4444444, 6, message('otto-lead', 'RULING', 'Use the spare host', reply_to='1111111'), **lead),
            post(5555555, 5, message('beta-orchestrator', 'STATUS', 'check-in: ok | blocked=0')),
            post(6666666, 4, message('otto-lead', 'RULING', 'Unrelated ruling'), **lead),
        ]}

        def standing(extra=()):
            _, events = self.collect(Reader({10: boards[10] + list(extra)}))
            return {(b.summary, b.resolved, b.resolved_by) for b in events.blockers}

        # Answered is not recovered: the ruling, the unrelated ruling and beta's zero close nothing.
        self.assertEqual(standing(), {('Needs a host', False, None), ('Needs a ruling', False, None),
                                      ('Needs money', False, None)})
        closing = [post(7777777, 3, message('otto-lead', 'STATUS', 'resolved: m1'), **lead),
                   post(8888888, 2, message('beta-orchestrator', 'STATUS', 'resolved: m2'))]
        self.assertEqual(standing(closing), {('Needs a host', True, 'otto-lead'),
                                             ('Needs a ruling', True, 'beta-orchestrator'),
                                             ('Needs money', False, None)})

    def test_a_positive_blocked_count_raises_a_block_whatever_the_check_in_state(self):
        strict = ('check-in: ok | slot=runtime-and-allocation@2026-12-10T10:00Z | did=4 | blocked=6'
                  ' | ack=none | next=2026-12-10T11:00Z')
        for codec, line in ((replace(CODEC, checkin=parse_pulse), strict),
                            (CODEC, 'check-in: ok | blocked=6')):
            with self.subTest(line=line):
                boards = {10: [post(1, 3, message('alpha-orchestrator', 'STATUS', line))]}
                scope_graph, events = self.collect(Reader(boards), codec=codec)
                [item] = events.blockers
                self.assertEqual((item.author, item.resolved, item.scope), ('alpha-orchestrator', False, 'lane:alpha'))
                self.assertIn('blocked=6', item.summary)
                result = build_pulse(scope_graph, end=END, events=events, viewer='alpha-orchestrator')
                self.assertRegex(render_pulse(result), r'Blockers\s+1 open')

    def test_a_check_in_without_a_positive_count_or_the_blocked_state_raises_nothing(self):
        for line in ('check-in: ok | blocked=0', 'check-in: idle', 'prose says blocked=6 here',
                     'check-in: ok | did=3'):
            with self.subTest(line=line):
                _, events = self.collect(Reader({10: [post(1, 3, message('alpha-orchestrator', 'STATUS', line))]}))
                self.assertEqual(events.blockers, ())
        # A quoted check-in in a ruling is not the lane reporting.
        quoted = post(1, 3, message('otto-lead', 'RULING', 'check-in: ok | blocked=6'))
        self.assertEqual(self.collect(Reader({10: [quoted]}))[1].blockers, ())
        # The blocked state alone still raises, as it always did.
        bare = post(1, 3, message('alpha-orchestrator', 'STATUS', 'check-in: blocked\nblocked on the host'))
        [item] = self.collect(Reader({10: [bare]}))[1].blockers
        self.assertEqual((item.summary, item.resolved), ('blocked on the host', False))

    def test_a_lead_acknowledgement_leaves_the_block_open_until_recovery_is_stated(self):
        lead = dict(author='boss', association='MEMBER')
        raised = post(8192962331, 5, message('alpha-orchestrator', 'BLOCKED', 'Needs a host', message_id='b1'))
        parked = post(8193297978, 4.8, message('otto-lead', 'ACK', 'Stay parked; do not resume.',
                                              reply_to='8192962331'), **lead)
        ruled = post(8193297979, 4.7, message('otto-lead', 'RULING', 'Hold until the pin lands.',
                                             reply_to='b1'), **lead)
        other = post(8193297980, 4.6, message('otto-lead', 'STATUS', 'resolved: b2'), **lead)
        edited = dict(post(8193297981, 4.5, message('otto-lead', 'STATUS', 'resolved: b1'), **lead),
                      updated_at=stamp(ago(1)))
        wrong_board = post(8193297982, 4.4, message('otto-lead', 'STATUS', 'resolved: b1'), **lead)
        boards = {10: [raised, parked, ruled, other, edited], 20: [wrong_board]}
        [item] = self.collect(Reader(boards))[1].blockers
        self.assertEqual((item.resolved, item.resolved_by), (False, None))
        # Recovery stated by the lead on the block's own board does close it, by comment id too.
        for ref in ('b1', '8192962331'):
            with self.subTest(ref=ref):
                closing = post(8193297990, 3, message('otto-lead', 'STATUS', f'resolved: {ref}'), **lead)
                [item] = self.collect(Reader({10: [raised, parked, closing]}))[1].blockers
                self.assertEqual((item.resolved, item.resolved_by), (True, 'otto-lead'))

    def test_blocked_zero_reconciles_only_the_reporters_own_aggregate(self):
        explicit = post(1, 9, message('alpha-orchestrator', 'BLOCKED', 'Needs a host', message_id='m1'))
        raised = post(2, 8, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=6'))
        sibling = post(3, 7, message('beta-orchestrator', 'STATUS', 'check-in: ok | blocked=0'))
        other_run = post(4, 6, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=0',
                                       run='another'))
        edited = dict(post(5, 5, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=0')),
                      updated_at=stamp(ago(1)))
        gate = post(6, 4.5, message('alpha-orchestrator', 'STATUS', 'check-in: blocked\nblocked on gate X',
                                    run='gate'))

        def blocks(*extra):
            _, events = self.collect(Reader({10: [explicit, raised, *extra]}))
            return [(b.summary, b.resolved) for b in events.blockers]

        # Another reporter, another run or an edited zero reconcile nothing.
        self.assertEqual(blocks(sibling, other_run, edited),
                         [('Needs a host', False), ('check-in: ok | blocked=6', False)])
        zero = post(7, 4, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=0'))
        # The reporter's own zero closes its aggregate, never its explicit BLOCKED or another run's gate.
        self.assertEqual(blocks(gate, zero), [('Needs a host', False), ('check-in: ok | blocked=6', True),
                                              ('blocked on gate X', False)])

    def test_an_aggregate_raised_by_legacy_prose_closes_and_refreshes_from_the_same_host(self):
        # ``from_session`` a host states about itself: the fleet's legacy label spells the
        # instance id inside prose, and the canonical label is the bare id. One host is one
        # holder, so its own later check-in is not read as a session it has moved past.
        legacy = 'omp-fleet worker i-0a04cbb936d0732fe (no public session URL)'
        canonical = 'i-0a04cbb936d0732fe'
        raised = post(1, 6, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=6',
                                    **{'from_session': legacy}))

        def zero(number, session):
            return post(number, 5, message('alpha-orchestrator', 'STATUS',
                                           'check-in: ok | blocked=0',
                                           **{'from_session': session}))

        # One host, spelled two ways, is one holder: its own zero closes the aggregate.
        [item] = self.collect(Reader({10: [raised, zero(2, canonical)]}))[1].blockers
        self.assertEqual((item.summary, item.resolved, item.resolved_by),
                         ('check-in: ok | blocked=6', True, 'alpha-orchestrator'))
        # Another host is another holder: its zero closes nothing.
        [item] = self.collect(Reader({10: [raised, zero(3, 'i-0b1e795f122534611')]}))[1].blockers
        self.assertEqual((item.summary, item.resolved, item.resolved_by),
                         ('check-in: ok | blocked=6', False, None))
        # The same host's later raised check-in refreshes the aggregate it already owns.
        refreshed = post(4, 4, message('alpha-orchestrator', 'STATUS',
                                       'check-in: ok | blocked=9\nblocked on the spare host',
                                       **{'from_session': canonical}))
        [item] = self.collect(Reader({10: [raised, refreshed]}))[1].blockers
        self.assertEqual((item.summary, item.resolved), ('blocked on the spare host', False))

    def test_a_bot_check_in_refreshes_the_owner_block_it_already_stands_in_for(self):
        # RM#22/8295070405: every hourly check-in of one series is one block. The
        # first raises it, the later two state a newer count -- one of them to the
        # role itself -- and the series stays one open block carrying the last line.
        first = bot_checkin(1, 5, 'check-in: blocked | blocked=5')
        second = bot_checkin(2, 4, 'check-in: ok | blocked=6')
        third = bot_checkin(3, 3, 'check-in: ok | blocked=7', to='self')
        [item] = self.collect(Reader({10: [first, second, third]}))[1].blockers
        self.assertEqual((item.summary, item.resolved, item.opened_at),
                         ('check-in: ok | blocked=7', False, ago(5).isoformat()))

    def test_a_bot_refresh_never_closes_the_owner_block_it_raised(self):
        # The bot's own ``blocked=0`` and its own ``resolved:`` line close nothing: an
        # owner block is not discharged on a shared account, however often it refreshes.
        raised = bot_checkin(1, 5, 'check-in: blocked | blocked=5')
        zero = bot_checkin(2, 4, 'check-in: ok | blocked=0', to='self')
        [item] = self.collect(Reader({10: [raised, zero]}))[1].blockers
        self.assertEqual((item.summary, item.resolved, item.resolved_by),
                         ('check-in: blocked | blocked=5', False, None))
        stated = dict(post(3, 3, message('alpha-orchestrator', 'STATUS', 'resolved: 1')),
                      user={'login': 'agent-bot[bot]', 'type': 'Bot'})
        [item] = self.collect(Reader({10: [raised, stated]}))[1].blockers
        self.assertEqual((item.resolved, item.resolved_by), (False, None))

    def test_a_person_zeroing_or_resolving_the_series_still_closes_it(self):
        raised = bot_checkin(1, 5, 'check-in: blocked | blocked=5')
        zero = person_checkin(2, 4, 'check-in: ok | blocked=0', to='self')
        [item] = self.collect(Reader({10: [raised, zero]}))[1].blockers
        self.assertEqual((item.summary, item.resolved, item.resolved_by),
                         ('check-in: blocked | blocked=5', True, 'alpha-orchestrator'))
        closing = person_checkin(3, 3, 'resolved: 1', to='self')
        [item] = self.collect(Reader({10: [raised, closing]}))[1].blockers
        self.assertEqual((item.resolved, item.resolved_by), (True, 'alpha-orchestrator'))

    def test_a_stale_holder_check_in_neither_repeats_nor_overwrites_the_block(self):
        # A second host of the same role has moved past the block's holder: its check-in
        # posts no copy of the block and leaves the live holder's summary alone.
        live = bot_checkin(1, 5, 'check-in: blocked | blocked=5',
                           from_session='i-0a04cbb936d0732fe')
        stale = bot_checkin(2, 4, 'check-in: ok | blocked=9',
                            from_session='i-0b1e795f122534611')
        [item] = self.collect(Reader({10: [live, stale]}))[1].blockers
        self.assertEqual((item.summary, item.resolved), ('check-in: blocked | blocked=5', False))

    def test_a_check_in_preface_ahead_of_the_envelope_is_read_as_that_post(self):
        line = ('check-in: ok | slot=c3adf0709206@2027-01-01T13:16:00Z | did=3 | blocked=0'
                ' | ack=8281486843 | next=2027-01-01T13:46Z')
        bullets = ('subagents: 2\n- role=portable-generation-worker session=i-0eb425a4'
                   '\n- role=docs-worker session=i-0eb425a5')
        for subagents in ('subagents: 0', bullets):
            with self.subTest(subagents=subagents):
                body = checkin_first(line, subagents=subagents, run='r19-portable-generation',
                                     message_id='m-1', reply_to='8280457038',
                                     **{'from_session': 'i-0eb425a4', 'to_session': 'i-0b1e795f'},
                                     body='RIGHT: nothing held.\nresolved: 8280457038')
                fields = parse_field_block(body)
                self.assertEqual((fields['from'], fields['to'], fields['type']),
                                 ('alpha-orchestrator', 'otto-lead', 'STATUS'))
                self.assertEqual((fields['run'], fields['from_session'], fields['reply_to']),
                                 ('r19-portable-generation', 'i-0eb425a4', '8280457038'))
                self.assertEqual(parse_pulse(body)['blocked'], 0)
                header = CODEC.header(body)
                self.assertEqual((header['from_role'], header['to_role'], header['msg_type']),
                                 ('alpha-orchestrator', 'otto-lead', 'STATUS'))
                self.assertEqual(header['body'], 'RIGHT: nothing held.\nresolved: 8280457038')
                entry = comment_entry(post(8181904773, 1, body), board='org/app#10', moment=END,
                                      header_parser=CODEC.header)
                self.assertEqual((entry['from'], entry['to'], entry['type'], entry['structured']),
                                 ('alpha-orchestrator', 'otto-lead', 'STATUS', True))
                self.assertEqual(entry['summary'], 'RIGHT: nothing held.')

    def test_a_contiguous_check_in_and_envelope_in_one_paragraph_is_read_as_that_post(self):
        # Live on banodoco/otto#590#issuecomment-8279297608: no blank line separates the
        # terminal check-in line, its subagents count and ``from:``/``to:``/``type:``, so
        # the opening paragraph *is* the envelope and the body follows the separator after it.
        line = ('check-in: ok | slot=c3adf0709206@2027-01-01T13:16:00Z | did=3 | blocked=0'
                ' | ack=8281486843 | next=2027-01-01T13:46Z')
        bullets = ('subagents: 2\n- role=portable-generation-worker session=i-0eb425a4'
                   '\n- role=docs-worker session=i-0eb425a5')
        # The live opening paragraph verbatim: the envelope fields, then ``subagents:``,
        # closed by the blank line before the message itself.
        live = ('check-in: ok | slot=c3adf0709206@2027-01-01T10:44:00Z | did=8 | blocked=1'
                ' | ack=8278655643 | next=2027-01-01T11:45Z\n'
                'run: otto-organisations-2026-12\nmessage_id: ra-orch-status-20270101T1145Z\n'
                'from: runtime-and-allocation-orchestrator\nfrom_session: i-0a04cbb936d0732fe\n'
                'to: otto-lead\nto_session: i-0b1e795f122534611\ncc: chairman; owner\ntype: STATUS\n'
                'reply_to: 8278655643\nactivity: active\nsubagents: 0\n\n'
                '**ACK `#590/8278655643`** Both ordered items are discharged below.')
        rights = checkin_contiguous(line, subagents='subagents: 0', run='r19-portable-generation',
                                    message_id='m-1', reply_to='8280457038',
                                    **{'from_session': 'i-0eb425a4'}, body='RIGHT: nothing held.')
        with_bullets = checkin_contiguous(line, subagents=bullets, run='r19-portable-generation',
                                          message_id='m-1', reply_to='8280457038',
                                          **{'from_session': 'i-0eb425a4'}, body='RIGHT: nothing held.')
        cases = (('subagents: 0', rights, 'alpha-orchestrator', 0, 'RIGHT: nothing held.'),
                 ('bullets', with_bullets, 'alpha-orchestrator', 0, 'RIGHT: nothing held.'),
                 ('live #590', live, 'runtime-and-allocation-orchestrator', 1,
                  '**ACK `#590/8278655643`** Both ordered items are discharged below.'))
        for label, body, sender, blocked, message_body in cases:
            with self.subTest(case=label):
                fields = parse_field_block(body)
                self.assertEqual((fields['from'], fields['to'], fields['type']),
                                 (sender, 'otto-lead', 'STATUS'))
                self.assertEqual(parse_pulse(body)['blocked'], blocked)
                header = CODEC.header(body)
                self.assertEqual((header['from_role'], header['to_role'], header['msg_type']),
                                 (sender, 'otto-lead', 'STATUS'))
                self.assertEqual(header['body'], message_body)
                entry = comment_entry(post(8279297608, 1, body), board='org/app#10', moment=END,
                                      header_parser=CODEC.header)
                self.assertEqual((entry['from'], entry['to'], entry['type'], entry['structured']),
                                 (sender, 'otto-lead', 'STATUS', True))
                self.assertEqual(entry['summary'],
                                 message_body.replace('**', '').replace('`', ''))

    def test_a_run_of_blank_lines_between_preface_envelope_and_body_parses_cleanly(self):
        # A post whose paragraphs are separated by more than one blank line -- or by
        # whitespace-only lines -- still reads its envelope as the header and never a
        # leading blank line as part of the message body.
        line = ('check-in: ok | slot=c3adf0709206@2027-01-01T13:16:00Z | did=3 | blocked=0'
                ' | ack=8281486843 | next=2027-01-01T13:46Z')
        envelope = ('run: r19-portable-generation\nmessage_id: m-1\nfrom: alpha-orchestrator\n'
                    'to: otto-lead\ntype: STATUS')
        for gap in ('\n\n', '\n\n\n', '\n \n\t\r\n'):
            cases = (('preface, envelope', f'{line}\nsubagents: 0{gap}{envelope}{gap}RIGHT: nothing held.'),
                     # The same run after an opening paragraph that already *is* the envelope.
                     ('contiguous', f'{line}\nsubagents: 0\n{envelope}{gap}RIGHT: nothing held.'))
            for label, body in cases:
                with self.subTest(gap=gap, shape=label):
                    fields = parse_field_block(body)
                    self.assertEqual((fields['from'], fields['to'], fields['type']),
                                     ('alpha-orchestrator', 'otto-lead', 'STATUS'))
                    self.assertEqual(parse_pulse(body)['blocked'], 0)
                    header = CODEC.header(body)
                    self.assertEqual((header['from_role'], header['to_role'], header['msg_type']),
                                     ('alpha-orchestrator', 'otto-lead', 'STATUS'))
                    self.assertEqual(header['body'], 'RIGHT: nothing held.')
                    entry = comment_entry(post(8279297609, 1, body), board='org/app#10', moment=END,
                                          header_parser=CODEC.header)
                    self.assertEqual((entry['structured'], entry['summary']),
                                     (True, 'RIGHT: nothing held.'))

    def test_a_check_in_preface_never_makes_prose_a_post(self):
        line = 'check-in: ok | slot=s@2027-01-01T13:16:00Z | did=1 | blocked=0 | ack=none | next=none'
        prose = f'{line}\nsubagents: 0\n\nNothing to report; prose and nothing else.'
        buried = 'Ordinary prose first.\n\nfrom: alpha-orchestrator\nto: otto-lead\ntype: STATUS\n'
        partial = (f'{line}\nsubagents: 0\n\nNothing to report.\n'
                   'from: alpha-orchestrator\nto: otto-lead\n')
        for body in (prose, buried, partial):
            with self.subTest(body=body):
                self.assertIsNone(CODEC.header(body))
        entry = comment_entry(post(8181904774, 1, prose), board='org/app#10', moment=END,
                              header_parser=CODEC.header)
        self.assertEqual((entry['type'], entry['structured']), ('PROSE', False))

    def test_a_check_in_first_status_closes_the_aggregate_it_reports_zero_blocks_for(self):
        held = post(1, 9, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=2', run='r19'))
        zero = post(2, 8, checkin_first('check-in: ok | blocked=0', run='r19'))
        open_graph, open_events = self.collect(Reader({10: [held]}))
        [item] = open_events.blockers
        self.assertEqual((item.author, item.resolved), ('alpha-orchestrator', False))
        self.assertRegex(render_pulse(build_pulse(open_graph, end=END, events=open_events,
                                                  viewer='alpha-orchestrator')), r'Blockers\s+1 open')
        scope_graph, events = self.collect(Reader({10: [held, zero]}))
        [item] = events.blockers
        self.assertEqual((item.author, item.resolved, item.resolved_by),
                         ('alpha-orchestrator', True, 'alpha-orchestrator'))
        self.assertRegex(render_pulse(build_pulse(scope_graph, end=END, events=events,
                                                  viewer='alpha-orchestrator')), r'Blockers\s+0 open')

    def test_a_check_in_first_status_states_recovery_for_the_role_its_envelope_names(self):
        blocked = post(8192962331, 5, message('alpha-orchestrator', 'BLOCKED', 'Needs a host',
                                              message_id='b1'))
        closing = post(2, 4, checkin_first('check-in: ok | blocked=0 | did=1',
                                           body='The host landed.\nresolved: b1'))
        [item] = self.collect(Reader({10: [blocked, closing]}))[1].blockers
        self.assertEqual((item.author, item.resolved, item.resolved_by),
                         ('alpha-orchestrator', True, 'alpha-orchestrator'))

    def test_a_partial_resolution_keeps_the_aggregate_open_with_its_remaining_count(self):
        boards = {10: [post(1, 9, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=6')),
                       post(2, 6, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=2'))]}
        [item] = self.collect(Reader(boards))[1].blockers
        self.assertEqual((item.resolved, item.summary, item.opened_at),
                         (False, 'check-in: ok | blocked=2', ago(9).isoformat()))
        boards[10].append(post(3, 3, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=0')))
        [item] = self.collect(Reader(boards))[1].blockers
        self.assertEqual((item.resolved, item.resolved_by, item.resolved_at),
                         (True, 'alpha-orchestrator', ago(3).isoformat()))
        # One resolved line closes the one block it names, not its siblings.
        boards = {10: [post(1, 9, message('alpha-orchestrator', 'BLOCKED', 'First', message_id='m1')),
                       post(2, 8, message('alpha-orchestrator', 'BLOCKED', 'Second', message_id='m2')),
                       post(3, 7, message('alpha-orchestrator', 'STATUS', 'resolved: m1'))]}
        self.assertEqual([(b.summary, b.resolved) for b in self.collect(Reader(boards))[1].blockers],
                         [('First', True), ('Second', False)])

    def test_a_missing_or_edited_report_never_clears_a_block(self):
        raised = post(1, 9, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=6'))
        # No later report at all: the block stays, however long the lane is silent.
        [item] = self.collect(Reader({10: [raised]}))[1].blockers
        self.assertFalse(item.resolved)
        # A zero or a resolution that was edited after it was read proves nothing, but an
        # edited report of a block is still loud.
        late = dict(post(2, 5, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=0')),
                    updated_at=stamp(ago(1)))
        [item] = self.collect(Reader({10: [raised, late]}))[1].blockers
        self.assertFalse(item.resolved)
        edited_raise = dict(post(1, 3, message('alpha-orchestrator', 'STATUS', 'check-in: ok | blocked=6')),
                            updated_at=stamp(ago(1)))
        [item] = self.collect(Reader({10: [edited_raise]}))[1].blockers
        self.assertFalse(item.resolved)

    def test_only_the_confirmed_successor_session_reports_for_the_block(self):
        def report(number, hours, count, session, generation):
            return post(number, hours, message('alpha-orchestrator', 'STATUS', f'check-in: ok | blocked={count}',
                                              from_session=session, generation=generation))

        first = report(1, 9, 6, 's-1', 1)
        successor = report(2, 7, 4, 's-2', 2)
        stale_zero = report(3, 5, 0, 's-1', 1)
        # The former session's zero, after the successor reported, closes nothing.
        [item] = self.collect(Reader({10: [first, successor, stale_zero]}))[1].blockers
        self.assertEqual((item.resolved, item.summary), (False, 'check-in: ok | blocked=4'))
        # Nor does another session of the same generation.
        rival = report(4, 4, 0, 's-3', 2)
        [item] = self.collect(Reader({10: [first, successor, rival]}))[1].blockers
        self.assertFalse(item.resolved)
        # The successor's own zero does.
        own = report(5, 3, 0, 's-2', 2)
        [item] = self.collect(Reader({10: [first, successor, stale_zero, own]}))[1].blockers
        self.assertEqual((item.resolved, item.resolved_by), (True, 'alpha-orchestrator'))

    def test_a_sibling_board_retiring_its_mirror_of_a_loop_does_not_close_the_consumers_loop(self):
        ref = 'org/app#590:hc-4c.2'
        line = f'LOOP: {ref} | PENDING | owner=otto-lead | receipt=https://github.com/org/app/issues/10#issuecomment-9 | expect=rule'

        def ledger(sender, *lines, **envelope):
            return message(sender, 'STATUS', '\n'.join(lines), **envelope)

        consumer = post(1, 6, ledger('alpha-orchestrator', line))
        mirror = post(2, 5, ledger('beta-orchestrator', line))
        retired = post(3, 4, ledger('beta-orchestrator', f'resolved: {ref}'))
        _, events = self.collect(Reader({10: [consumer], 20: [mirror, retired]}))
        self.assertEqual([a.id for a in events.asks], [ref])
        # The same line on the consumer's own board and run closes it; another run's does not.
        own = post(4, 3, ledger('alpha-orchestrator', f'resolved: {ref}'))
        self.assertEqual(self.collect(Reader({10: [consumer, own], 20: [mirror, retired]}))[1].asks, ())
        elsewhere = post(4, 3, ledger('alpha-orchestrator', f'resolved: {ref}', run='another'))
        self.assertEqual([a.id for a in self.collect(Reader({10: [consumer, elsewhere]}))[1].asks], [ref])

    def test_asks_name_every_role_and_a_newer_ledger_closes_them(self):
        def ledger(*lines):
            return message('otto-lead', 'STATUS', '\n'.join(lines))

        link = 'https://github.com/org/app/issues/10#issuecomment-9'

        def loop(ref, state, owners, expect):
            return f'LOOP: org/app#{ref} | {state} | owner={owners} | receipt={link} | expect={expect}'

        boards = {10: [
            post(1, 5, ledger(loop(30, 'PENDING', 'otto-lead', 'old-ask@2026-12-10T13:00:00Z'))),
            post(2, 1, ledger(
                loop(30, 'VERIFIED_MOVING', 'otto-lead', 'done@2026-12-10T13:00:00Z'),
                loop(31, 'PENDING', '@boss;otto-lead', 'approve-the-plan@2026-12-10T15:00:00Z'),
                loop(32, 'PENDING', 'alpha-orchestrator', 'dispatch-next-card@2026-12-10T13:00:00Z'),
                loop(33, 'VERIFIED_MOVING', 'otto-lead', 'deploy@2026-12-10T11:00:00Z'))),
        ]}
        _, events = self.collect(Reader(boards))
        # Verified moving holds only until what it expected falls due.
        self.assertEqual([(a.ref, a.owners, a.scope, a.action, a.deadline, a.receipt) for a in events.asks], [
            ('org/app#33', ('otto-lead',), None, 'deploy', '2026-12-10T11:00:00+00:00', link),
            ('org/app#32', ('alpha-orchestrator',), 'lane:alpha', 'dispatch next card',
             '2026-12-10T13:00:00+00:00', link),
            ('org/app#31', ('owner', 'otto-lead'), None, 'approve the plan',
             '2026-12-10T15:00:00+00:00', link)])

    def test_one_issues_many_obligations_stay_distinct_and_cross_posts_merge(self):
        topics = [f'R1.{n}' for n in (1, 2, 3, 4, 10, 11, 12, 13, 14)]

        def line(topic, owners, expect, receipt=''):
            return (f'LOOP: org/app#125:{topic} | PENDING | owner={owners} | expect={expect}'
                    + (f' | receipt={receipt}' if receipt else ''))

        boards = {10: [
            post(1, 3, message('alpha-orchestrator', 'STATUS', '\n'.join(
                line(t, 'alpha-orchestrator', 'dispatch@2026-12-10T15:00:00Z') for t in topics))),
            # Another ledger repeats two of them: same topic and lead, spelled differently.
            post(2, 1, message('beta-orchestrator', 'STATUS', '\n'.join((
                line('r1.1', 'alpha-orchestrator+otto-lead', 'review@2026-12-10T13:00:00Z'),
                line('R1.2', 'alpha-orchestrator', 'dispatch@2026-12-10T18:00:00Z'))))),
            # A different lead on the same topic is a different obligation.
            post(3, 1, message('otto-lead', 'STATUS', line('R1.3', 'otto-lead', 'rule'))),
        ]}
        _, events = self.collect(Reader(boards))
        mine = {a.subject.casefold(): a for a in events.asks if a.lead == 'alpha-orchestrator'}
        self.assertEqual(sorted(mine), sorted(t.casefold() for t in topics))
        self.assertEqual(len(events.asks), len(topics) + 1)
        self.assertEqual(len({a.id for a in events.asks}), len(events.asks))
        first = mine['r1.1']
        self.assertEqual((first.action, first.watchers, first.deadline, len(first.sources)),
                         ('review \u00b7 dispatch', ('otto-lead',), '2026-12-10T13:00:00+00:00', 2))
        self.assertEqual((mine['r1.2'].action, mine['r1.2'].deadline, mine['r1.4'].sources),
                         ('dispatch', '2026-12-10T15:00:00+00:00', ()))

    def test_copies_citing_one_receipt_merge_across_repository_spellings(self):
        receipt = 'https://github.com/org/app/issues/10#issuecomment-9'

        def line(ref):
            return f'LOOP: {ref} | PENDING | owner=otto-lead | receipt={receipt} | expect=rule'

        boards = {10: [post(1, 2, message('alpha-orchestrator', 'STATUS', line('elsewhere#7:pin'))),
                       post(2, 1, message('beta-orchestrator', 'STATUS', '\n'.join((
                           line('org/elsewhere#7:pin'), line('org/elsewhere#8:pin')))))]}
        _, events = self.collect(Reader(boards))
        self.assertEqual(sorted(a.ref for a in events.asks), ['org/elsewhere#7', 'org/elsewhere#8'])

    def test_the_owners_login_and_the_word_owner_are_one_reader(self):
        ledger = post(1, 2, message('release-19-lead', 'STATUS',
                                    'LOOP: org/app#40 | PENDING | owner=@peteromallet | expect=decide'))
        spoke = post(2, 1, message('owner', 'DECISION', 'Go'), author='peteromallet',
                     association='MEMBER')
        scope_graph, events = self.collect(Reader({10: [ledger, spoke]}))
        for viewer in ('owner', 'peteromallet'):
            with self.subTest(viewer=viewer):
                result = build_pulse(scope_graph, end=END, events=events, viewer=viewer)
                self.assertEqual([(a.ref, a.lead) for a in result.asks], [('org/app#40', 'owner')])
                self.assertEqual(result.viewer, 'owner')
        # A shared bot claiming to be the owner names nobody.
        claimed = post(2, 1, message('owner', 'DECISION', 'Go'))
        _, events = self.collect(Reader({10: [ledger, claimed]}))
        self.assertEqual([a.lead for a in events.asks], ['peteromallet'])
        # A declared owner needs no post at all.
        config = self.root / 'otto.toml'
        config.write_text(config.read_text() + '\n[role.owner]\nlines = []\n'
                          '[bindings.owner]\nrole = "owner"\ntrusted = ["peteromallet"]\n')
        _, events = self.collect(Reader({10: [ledger]}))
        self.assertEqual([a.lead for a in events.asks], ['owner'])

    def test_a_merge_closes_a_short_named_loop_only_when_nothing_past_it_was_expected(self):
        lines = [f'LOOP: app#{number}:card | PENDING | owner=release-19-lead | expect={expect}'
                 f'@2026-12-10T10:00:00Z' for number, expect in
                 ((5, 'certify-and-no-ff-merge-onto-release-19-main'), (6, 'deploy-to-staging'))]
        board = {10: [post(1, 2, message('release-19-lead', 'STATUS', '\n'.join(lines)))]}
        _, events = self.collect(Reader(board), changes=[merged(5, 3), merged(6, 3)])
        self.assertEqual([(a.ref, a.id) for a in events.asks], [('org/app#6', 'org/app#6:card')])

    def test_an_unplaced_ask_stays_in_its_readers_scoped_inbox(self):
        line = 'LOOP: org/app#4076:pin | PENDING | owner=release-19-lead | expect=rule-on-the-pin'
        board = {10: [post(1, 2, message('astrid-initiative-lead', 'STATUS', line))]}
        scope_graph, events = self.collect(Reader(board))
        result = build_pulse(scope_graph, end=END, events=events, scope='release:r',
                             viewer='release-19-lead')
        self.assertEqual([(a.ref, a.scope) for a in result.asks], [('org/app#4076', None)])
        self.assertTrue(result.asks[0].subject.startswith('(unplaced) '))
        self.assertIn('NEEDS YOU  1 ask', render_pulse(result))
        other = build_pulse(scope_graph, end=END, events=events, scope='release:r', viewer='otto-lead')
        self.assertEqual(other.asks, ())

    def test_a_loop_left_out_of_a_newer_ledger_is_reported_dropped_and_others_are_kept(self):
        def ledger(sender, *lines):
            return message(sender, 'STATUS', '\n'.join(lines))

        def loop(number, state='PENDING'):
            return f'LOOP: org/app#{number} | {state} | owner=otto-lead | expect=rule'

        boards = {10: [post(1, 5, ledger('alpha-orchestrator', loop(31), loop(32), loop(33))),
                       post(2, 4, ledger('beta-orchestrator', loop(32))),
                       post(3, 1, ledger('alpha-orchestrator', loop(32, 'VERIFIED_MOVING'),
                                         'resolved: app#33'))]}
        scope_graph, events = self.collect(Reader(boards))
        self.assertEqual([a.ref for a in events.asks], ['org/app#32'])
        self.assertEqual([(d.sender, d.refs, d.summary.split(' (latest')[0]) for d in events.dropped], [
            ('alpha-orchestrator', ('org/app#31',),
             'loop DROPPED: alpha-orchestrator left 1 unresolved out of its ledger: org/app#31')])
        # A compliance finding, never something that could not be read.
        result = build_pulse(scope_graph, end=END, events=events, viewer='alpha-orchestrator')
        self.assertFalse([gap for gap in result.gaps if 'DROPPED' in gap])
        self.assertEqual(result.boards_unread, 0)
        self.assertEqual(json.loads(result.to_json())['dropped'][0]['sender'], 'alpha-orchestrator')

    def test_a_loop_ref_carrying_spaces_is_one_ask_a_matching_resolved_line_closes(self):
        ref = 'org/app#31:p3 join rs3'
        line = f'LOOP: {ref} | PENDING | owner=otto-lead | expect=rule'
        opened = {10: [post(1, 2, message('alpha-orchestrator', 'STATUS', line))]}
        _, events = self.collect(Reader(opened))
        self.assertEqual([(a.id, a.ref, a.subject) for a in events.asks],
                         [(ref, 'org/app#31', 'p3 join rs3')])
        closed = {10: [*opened[10],
                       post(2, 1, message('alpha-orchestrator', 'STATUS', f'resolved: {ref}'))]}
        _, events = self.collect(Reader(closed))
        self.assertEqual(list(events.asks), [])

    def test_a_space_carrying_loop_left_out_of_a_newer_ledger_is_dropped_unless_resolved(self):
        ref = 'org/app#31:p3 join rs3'

        def ledger(sender, *lines):
            return message(sender, 'STATUS', '\n'.join(lines))

        def loop(value, state='PENDING'):
            return f'LOOP: {value} | {state} | owner=otto-lead | expect=rule'

        later = loop('org/app#32')
        boards = {10: [post(1, 5, ledger('alpha-orchestrator', loop(ref))),
                       post(2, 4, ledger('alpha-orchestrator', later))]}
        _, events = self.collect(Reader(boards))
        self.assertEqual([(d.sender, d.refs) for d in events.dropped],
                         [('alpha-orchestrator', (ref,))])
        resolved = {10: [*boards[10],
                         post(3, 1, ledger('alpha-orchestrator', later, f'resolved: {ref}'))]}
        _, events = self.collect(Reader(resolved))
        self.assertEqual(list(events.dropped), [])

    def test_resolved_line_with_trailing_receipt_url_closes_loop_without_dropping(self):
        ref = 'org/app#6494:scripts-6494-bind-proof'
        spaced = 'org/app#31:p3 join rs3'
        receipt = 'https://github.com/org/app/pull/6497'

        def ledger(sender, *lines):
            return message(sender, 'STATUS', '\n'.join(lines))

        def loop(value, state='PENDING'):
            return f'LOOP: {value} | {state} | owner=otto-lead | expect=rule'

        later = loop('org/app#32')
        boards = {10: [
            post(1, 5, ledger('alpha-orchestrator', loop(ref), loop(spaced))),
            post(2, 1, ledger('alpha-orchestrator', later,
                              f'resolved: app#6494:scripts-6494-bind-proof {receipt}',
                              f'resolved: {spaced} {receipt}')),
        ]}
        _, events = self.collect(Reader(boards))
        self.assertEqual([a.ref for a in events.asks], ['org/app#32'])
        self.assertEqual(list(events.dropped), [])

    def test_a_green_pull_request_awaiting_a_code_owner_is_one_owner_ask(self):
        url = 'https://github.com/org/app/pull/7'
        waiting = dict(requested_reviewers=('boss',), title='Pin the tool', url=url, updated_at=ago(1))
        _, events = self.collect(Reader(), changes=[review(7, 4, role='control', checks='SUCCESS',
                                                           **waiting)])
        self.assertEqual(events.awaiting, {'org/app#7'})
        self.assertEqual([(a.owners, a.scope, a.ref, a.receipt, a.age_s) for a in events.asks],
                         [(('owner',), 'lane:alpha', 'org/app#7', url, 4 * 3600)])
        self.assertEqual(dict(events.reviews), {'org/app#7': 'waiting_on_owner'})
        _, events = self.collect(Reader(), changes=[review(7, 4, checks='FAILURE', **waiting)])
        self.assertEqual((events.awaiting, events.asks), (frozenset(), ()))

    def test_only_an_exact_statement_supersedes_a_pull_request(self):
        said = ('`#58` stays superseded/unmerged until `#60` lands.\n'
                '`#60` is not superseded; its asks are superseded by the ruling.\n'
                'Closed superseded conflicting `app#61`. **#62** cleanly closed as superseded.\n'
                'If `#63` is superseded we re-scope. `#65` superseded `#64`.')
        changes = [review(n, 4, checks='SUCCESS', requested_reviewers=('boss',), updated_at=ago(1))
                   for n in range(58, 66)]
        comment = dict(body='`#59` superseded by #65', created_at=stamp(ago(1)),
                       user={'login': 'boss'}, author_association='MEMBER')
        _, events = self.collect(Reader({10: [post(1, 3, said)]}, comments=[comment]), changes=changes)
        superseded = {key for key, state in events.reviews if state == 'superseded'}
        self.assertEqual(superseded, {f'org/app#{n}' for n in (58, 59, 61, 62, 64)})
        self.assertEqual(events.awaiting, {f'org/app#{n}' for n in (60, 63, 65)})

    def test_where_a_card_stands_does_not_depend_on_the_window(self):
        boards = {10: [post(1, 36, message('alpha-orchestrator', 'GO', 'task: A-2'))]}
        scope_graph, events = self.collect(Reader(boards), since=END - STATE_LOOKBACK)
        for window in ('1h', '24h'):
            with self.subTest(window=window):
                result = build_pulse(scope_graph, window, end=END, events=events)
                self.assertEqual(rows(result)['lane:alpha'].in_progress_card_ids, ('task:a/A-2',))
                self.assertEqual(rows(result)['lane:alpha'].windows[0].cards_started, 0)
                self.assertFalse(result.started_known)
                evidence = [p.evidence for p in result.checkpoints if p.card == 'A-2']
                self.assertEqual(evidence, ['GO on #10'])
        self.assertIsNone(rows(result)['lane:beta'].in_progress_cards)

    def test_a_ticked_card_with_an_open_pull_request_is_in_review_not_landed(self):
        scope_graph, events = self.collect(Reader(), changes=[review(260, 100, updated_at=ago(1))])
        result = build_pulse(scope_graph, '1h', end=END, events=events,
                             changes=[review(260, 100, updated_at=ago(1))])
        card = next(card for card in result.cards if card.id == 'task:a/A-1')
        self.assertEqual((card.state, card.ticked), ('in_review', True))
        self.assertEqual([p.evidence for p in result.checkpoints if p.card == 'A-1' and p.state != 'ticked'],
                         ['open PR #260'])

    def test_an_old_unanswered_request_parks_its_lane_with_its_age(self):
        asked = message('alpha-orchestrator', 'REQUEST', 'Pick the adoption release for SW-9',
                        message_id='r1').replace('to: otto-lead', 'to: @boss; otto-lead')
        boards = {10: [post(1, 24 * 12, asked)]}
        scope_graph, events = self.collect(Reader(boards), since=END - STATE_LOOKBACK)
        result = build_pulse(scope_graph, end=END, events=events)
        [asked_of_owner] = result.asks
        self.assertEqual((asked_of_owner.lead, asked_of_owner.watchers, asked_of_owner.subject,
                          asked_of_owner.age_s, asked_of_owner.scope),
                         ('owner', ('otto-lead',), 'Pick the adoption release for SW-9', 12 * 86400,
                          'lane:alpha'))
        self.assertEqual(rows(result)['lane:alpha'].state, 'NEEDS YOU')
        other = build_pulse(scope_graph, end=END, events=events, viewer='chairman')
        self.assertEqual(rows(other)['lane:alpha'].state, 'GATED')
        answer = post(2, 24, message('owner', 'DECISION', 'Release 20', reply_to='r1'),
                      author='boss', association='MEMBER')
        _, events = self.collect(Reader({10: [*boards[10], answer]}), since=END - STATE_LOOKBACK)
        self.assertEqual(events.asks, ())

    def test_a_written_wait_parks_a_project_that_merged_nothing(self):
        plan = self.root / 'projects/b/plan.md'
        plan.write_text('# B\n\n**Status:** active\n\n**Waiting on:** the owner\'s ruling on D1.\n')
        git(self.root, 'commit', '-qam', 'wait', at=ago(24 * 5))
        scope_graph, events = self.collect(Reader())
        [wait] = events.asks
        self.assertEqual((wait.lead, wait.scope, wait.age_s), ('owner', 'project:b', 5 * 86400))
        result = build_pulse(scope_graph, end=END, events=events)
        self.assertEqual(rows(result)['lane:beta'].state, 'NEEDS YOU')
        _, events = self.collect(Reader(), changes=[merged(1, 2, 'task:b/B-1')])
        self.assertEqual(events.asks, ())
        plan.write_text('# B\n\n**Status:** active\n\n**Waiting on:** the P1 release.\n')
        heard = post(1, 1, message('beta-orchestrator', 'STATUS', 'check-in: ok | blocked=0'))
        scope_graph, events = self.collect(Reader({20: [heard]}))
        lane = rows(build_pulse(scope_graph, end=END, events=events))['lane:beta']
        self.assertEqual((lane.state, lane.action.split(':')[0]), ('GATED', 'waiting on beta-orchestrator'))
        self.assertEqual((lane.waiting_projects_count, lane.heard_read), (1, True))
        # Parked only on its own orchestrator, which a board read whole never shows.
        dispatched = post(1, 1, message('beta-dispatcher', 'STATUS', 'check-in: ok | blocked=0'))
        for boards in ({}, {20: [dispatched]}):
            with self.subTest(boards=boards):
                scope_graph, events = self.collect(Reader(boards))
                lane = rows(build_pulse(scope_graph, end=END, events=events))['lane:beta']
                self.assertEqual((lane.state, lane.heard_read), ('SILENT', True))
        # A board cut short proves nothing about who was heard.
        full_page = [post(n, 1, 'CLAIM orchestrator@i-1 lane=alpha;') for n in range(100)]
        scope_graph, events = self.collect(Reader({20: full_page}))
        lane = rows(build_pulse(scope_graph, end=END, events=events))['lane:beta']
        self.assertEqual((lane.state, lane.heard_read), ('UNKNOWN', False))
        self.assertNotIn('heard_read', json.loads(build_pulse(
            scope_graph, end=END, events=events, scope='lane:beta').to_json())['summary'])

    def test_a_wait_on_a_merged_pull_request_is_stale(self):
        _, events = self.collect(Reader())
        self.assertEqual([(w.scope, w.ref, w.source) for w in events.stale_waits],
                         [('project:a', 'org/app#5', 'projects/a/plan.md')])

    def test_ticks_come_from_history_and_a_shallow_clone_reports_them_unknown(self):
        git(self.temp, 'clone', '-q', str(self.root), 'full')
        scope_graph, events = self.collect(Reader(), root=self.temp / 'full')
        self.assertEqual([(p.card, p.state, p.evidence) for p in events.checkpoints],
                         [('A-1', 'ticked', '#3')])
        self.assertIn('task-event refs not on remote for 2 projects: '
                      'card custody is unread for a, b', events.gaps)
        counts = rows(build_pulse(scope_graph, end=END, events=events))['lane:alpha'].windows
        self.assertEqual([(c.cards_started, c.cards_ticked) for c in counts],
                         [(0, 0), (0, 1), (0, 1)])

        git(self.temp, 'clone', '-q', '--depth', '1', f'file://{self.root}', 'shallow')
        scope_graph, events = self.collect(Reader(), root=self.temp / 'shallow')
        self.assertEqual(events.ticks_unread, {'project:a', 'project:b'})
        result = build_pulse(scope_graph, end=END, events=events)
        self.assertEqual({c.cards_ticked for c in rows(result)['workspace:w'].windows} or {None}, {None})


HUB = MINIMAL.replace('[workspace]', 'repos=["org/app"]\n[workspace]') + '''
[kinds.project]
name = "projects"
folder = "projects"
[role.lead]
lines = []
[bindings.lead]
role = "lead"
board = "org/app#10"
trusted = ["agent-bot"]
'''


class WorkspaceBoard(unittest.TestCase):
    def test_a_workspace_without_lanes_reads_the_board_its_binding_declares(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'otto.toml').write_text(HUB)
            (root / 'projects/a').mkdir(parents=True)
            (root / 'projects/a/plan.md').write_text('# A\n\n**Status:** active\n')
            git(root, 'init', '-q', '-b', 'main')
            git(root, 'add', '-A')
            git(root, 'commit', '-qm', 'base', at=ago(48))
            record = ('on: project:a\nstall: silent\ndo: restart it\nexpect: pr:org/app#5\n'
                      'deadline: 2026-12-10T15:00Z')
            posts = [post(1, 1, 'CLAIM lead@i-1 lane=none;'),
                     post(2, 2, message('lead', 'REQUEST', 'Approve the spend', message_id='r1')
                          .replace('to: otto-lead', 'to: owner')),
                     post(3, 1, message('lead', 'INTERVENTION', record, message_id='i1'),
                          author='boss', association='MEMBER')]
            for index, row in enumerate(posts, 1):
                row['html_url'] = f'https://github.com/org/app/issues/10#issuecomment-{index}'
            workspace = load_workspace(root)
            scope_graph, records, _ = workspace_scope_graph(workspace)
            events = collect_pulse_events(
                workspace, graph=scope_graph, changes=[], since=SINCE, end=END,
                read=Reader({10: posts}), records=records, board_codec=_board_codec(workspace))
        self.assertEqual(events.boards_unread, 0)
        self.assertEqual([scope for scope, _ in events.wakes], [scope_graph.workspace])
        self.assertEqual([(a.lead, a.subject) for a in events.asks], [('owner', 'Approve the spend')])
        self.assertEqual([item.on_scopes for item in events.interventions], [('project:a',)])
        self.assertFalse([gap for gap in events.gaps if 'board' in gap])


def intervention_body(*, do='restart it', origin=None, expect='pr:org/app#5',
                      deadline='2026-12-10T15:00Z'):
    lines = ['on: project:a', 'stall: silent', f'do: {do}', f'expect: {expect}',
             f'deadline: {deadline}']
    if origin is not None:
        lines.append(f'origin: {origin}')
    return '\n'.join(lines)


class InterventionLineage(unittest.TestCase):
    """A repeated INTERVENTION is judged from the attempt it replaces."""

    BOARD = 'https://github.com/org/app/issues/10#issuecomment-{}'

    def collect(self, posts, *, changes=()):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'otto.toml').write_text(HUB)
            (root / 'projects/a').mkdir(parents=True)
            (root / 'projects/a/plan.md').write_text('# A\n\n**Status:** active\n')
            git(root, 'init', '-q', '-b', 'main')
            git(root, 'add', '-A')
            git(root, 'commit', '-qm', 'base', at=ago(48))
            workspace = load_workspace(root)
            scope_graph, records, _ = workspace_scope_graph(workspace)
            return collect_pulse_events(
                workspace, graph=scope_graph, changes=list(changes), since=SINCE, end=END,
                read=Reader({10: posts}), records=records, board_codec=_board_codec(workspace))

    def test_a_replaced_attempt_is_proved_from_the_origin_attempts_time(self):
        # Attempt 1 posts at T-6h; its replacement at T-2h names it as origin and
        # the proof PR merges at T-4h — after the origin attempt, before the
        # replacement. Judged from the origin, the proof is met.
        first = intervention_body(deadline='2026-12-10T15:00Z')
        posts = [dict(post(1, 6, message('lead', 'INTERVENTION', first, message_id='i1'),
                           author='boss', association='MEMBER'), html_url=self.BOARD.format(1)),
                 dict(post(2, 2, message('lead', 'INTERVENTION',
                                         intervention_body(origin=self.BOARD.format(1)),
                                         message_id='i2'),
                           author='boss', association='MEMBER'), html_url=self.BOARD.format(2))]
        events = self.collect(posts, changes=[merged(5, 4)])
        rows = events.interventions
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.origin, self.BOARD.format(1))
        self.assertEqual(row.attempt, 2)
        self.assertFalse(row.lineage_unknown)
        self.assertEqual(row.proofs[0].met, True)
        self.assertEqual(row.fixed_ago_s, 4 * 3600)

    def test_a_replacement_with_unknown_lineage_keeps_the_replacement_time(self):
        # The named origin cannot be read, so lineage is unknown and the proof is
        # still judged from the replacement's own post: the merge at T-4h is
        # earlier than the T-3h post, so it does not count.
        posts = [dict(post(1, 3, message('lead', 'INTERVENTION',
                                         intervention_body(origin=self.BOARD.format(99)),
                                         message_id='i1'),
                           author='boss', association='MEMBER'), html_url=self.BOARD.format(1))]
        events = self.collect(posts, changes=[merged(5, 4)])
        rows = events.interventions
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row.origin, self.BOARD.format(99))
        self.assertTrue(row.lineage_unknown)
        self.assertEqual(row.proofs[0].met, False)

    def test_a_malformed_attempt_superseded_by_a_read_replacement_is_not_a_gap(self):
        # Attempt 1 is malformed (`expect:` names nothing verifiable); attempt 2
        # is a valid replacement that names it. Once the replacement is read, the
        # superseded malformed record is no longer reported as a gap.
        bad = intervention_body(expect='it recovers')
        posts = [dict(post(1, 5, message('lead', 'INTERVENTION', bad, message_id='i1'),
                           author='boss', association='MEMBER'), html_url=self.BOARD.format(1)),
                 dict(post(2, 2, message('lead', 'INTERVENTION',
                                         intervention_body(origin=self.BOARD.format(1)),
                                         message_id='i2'),
                           author='boss', association='MEMBER'), html_url=self.BOARD.format(2))]
        events = self.collect(posts)
        self.assertEqual([gap for gap in events.gaps
                          if gap.startswith(f'intervention {self.BOARD.format(1)}:')], [])
        self.assertEqual([item.origin for item in events.interventions], [self.BOARD.format(1)])


class EveryZoom(unittest.TestCase):
    """Documents read end to end obey the contract the renderer builds against."""

    def test_a_host_that_refuses_graphql_says_conflicts_are_unread_once(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root)
            workspace = load_workspace(root)
            with mock.patch.object(gh, '_NO_GRAPHQL', {gh._run}):
                result = read_pulse(workspace, end=END, sources=workspace_scope_graph(workspace),
                                    invoke=None, read=Reader(), dates=lambda _, shas: {},
                                    adherence=adherence, contracts=dispatch_types, control_dir=tmp,
                                    board_codec=CODEC)
        self.assertEqual([gap for gap in result.gaps if 'REST' in gap],
                         ['REST fallback: PR merge-conflict state unread'])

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
        self.assertFalse([gap for gap in documents['workspace']['gaps'] if 'REST' in gap])
        self.assertEqual({path.split('since=')[1].split('&')[0] for path in reader.paths if 'since=' in path},
                         {stamp(END - STATE_LOOKBACK)})
        workspace_row = documents['workspace']['summary']
        self.assertEqual([c['merged_product'] for c in workspace_row['windows']], [1, 2, 2])
        self.assertEqual(documents['workspace']['workspace'], 'workspace:sample')
        self.assertEqual(documents['project']['summary']['in_progress_card_ids'], ['task:a/A-2'])
        with mock.patch.object(contract, 'SAMPLE', documents):
            checks = unittest.defaultTestLoader.loadTestsFromTestCase(contract.PulseV2Contract)
            outcome = unittest.TestResult()
            checks.run(outcome)
        self.assertEqual([text for _, text in (*outcome.errors, *outcome.failures)], [])


#: One integration base, declared as the workspace's own branch policy declares it.
PROMOTION_POLICY = '''schema = 1
trunk = "main"

[default]
kind = "release-train"
pattern = "release/*/main"
'''


class SettledRecords(unittest.TestCase):
    """A gap names a record this read left unread, never one it already settled (RM#22)."""

    def read_pulls(self, pulls):
        """One ``otto.pulse/2`` read of a workspace whose policy declares an integration base."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        fixture(root)
        (root / '.otto').mkdir()
        (root / '.otto/branch-policy.toml').write_text(PROMOTION_POLICY)
        git(root, 'add', '-A')
        git(root, 'commit', '-qm', 'branch policy', at=ago(47))
        git(root, 'update-ref', 'refs/remotes/origin/main', 'refs/heads/main')
        self.reader = Reader({}, pulls)
        workspace = load_workspace(root)
        return read_pulse(workspace, end=END, sources=workspace_scope_graph(workspace),
                          invoke=None, read=self.reader, dates=lambda _, shas: {},
                          adherence=adherence, contracts=dispatch_types, control_dir=temp.name,
                          board_codec=CODEC)

    def pull_row(self, number, branch, *, merged=None):
        """One REST pull row; ``updated_at`` never moves, so the listing's own window shows."""
        at = None if merged is None else stamp(ago(merged))
        return dict(number=number, head={'ref': branch, 'sha': f'h{number}'}, base={'ref': 'main'},
                    created_at=stamp(ago(30)), merged_at=at, closed_at=at, updated_at=stamp(ago(30)))

    def test_a_promotion_of_a_merged_pull_request_is_not_counted_as_unread(self):
        """``banodoco/astrid-dev#6464``: a closed pull request must not read as unread.

        The pull list reaches past the window (one full page whose rows all predate it), so
        the read reports the promotion's pre-window constituents as unknown on the base.
        """
        dormant = [self.pull_row(100 + n, f'x{n}') for n in range(99)]
        result = self.read_pulls([self.pull_row(1, 'release/19/main', merged=2), *dormant])
        self.assertTrue(any('state=all' in path for path in self.reader.paths))
        self.assertEqual([gap for gap in result.gaps if 'promotion of' in gap], [])
        self.assertIn('no adherence record', result.gaps)


ASTRID_TABLE = (
    '| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n'
    '| --- | --- | --- | --- | --- | --- |\n'
    '| B-1 build | worker | — | x | proof | [x] merged on release/19 @ a368effed (PR org/app#7) |\n'
    '| B-2 review stop | worker | B-1 | x | proof | [ ] [HOLD 1/1](https://example.invalid/report) |\n'
    '| B-2.1 fix | worker | B-2 | x | proof | [x] merged on release/19 @ b479fffe (PR org/app#8) |\n'
    '| B-3 next | worker | B-2 | x | proof | [ ] |\n')


class TaskProgress(unittest.TestCase):
    """``progress`` is cards accepted of all cards, from either table format, once in Pulse."""

    def read(self, scope=None, astrid_table=ASTRID_TABLE):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        fixture(root)
        (root / 'projects/b/tasks.md').write_text(astrid_table)
        git(root, 'commit', '-qam', 'astrid table', at=ago(1))
        workspace = load_workspace(root)
        return read_pulse(workspace, scope=scope, end=END, sources=workspace_scope_graph(workspace),
                          invoke=None, read=Reader({}, []), dates=lambda _, shas: {},
                          adherence=adherence, contracts=dispatch_types, control_dir=temp.name,
                          board_codec=CODEC)

    def test_a_card_that_only_releases_its_dependents_is_not_accepted(self):
        summary = self.read('project:b').summary
        # B-1 and the fix B-2.1 are ticked. The held review stop B-2 releases B-3 through its
        # ticked fix row but its own box is still open, so it is in the total and not done.
        self.assertEqual(summary.progress, CardProgress(2, 4, 50.0))
        self.assertEqual(json.loads(self.read('project:b').to_json())['summary']['progress'],
                         {'done': 2, 'total': 4, 'pct': 50.0, 'partial': False})

    def test_otto_checkboxes_and_astrid_progress_cells_roll_up_once_to_every_scope(self):
        # Project a is the Otto table (A-1 ticked, A-2 open); project b the Astrid one.
        self.assertEqual(self.read('project:a').summary.progress, CardProgress(1, 2, 50.0))
        result = self.read()
        self.assertEqual(result.summary.progress, CardProgress(3, 6, 50.0))
        self.assertEqual({scope: row.progress for scope, row in rows(result).items()
                          if scope.startswith('lane:')},
                         {'lane:alpha': CardProgress(1, 2, 50.0), 'lane:beta': CardProgress(2, 4, 50.0)})
        self.assertRegex(render_pulse(result, full=True),
                         r'Progress\s+3/6 \(50\.0%\) \u00b7 completed 1h/3h/24h ')

    def test_tasks_completed_read_one_figure_per_window(self):
        # A-1 was ticked two hours ago; B-1 and B-2.1 an hour ago; the held B-2 is not accepted.
        self.assertEqual([w.cards_ticked for w in self.read('project:a').summary.windows], [0, 1, 1])
        summary = self.read('project:b').summary
        self.assertEqual([w.cards_ticked for w in summary.windows], [2, 2, 2])
        self.assertRegex(render_pulse(self.read('project:b'), full=True),
                         r'Progress\s+2/4 \(50\.0%\) \u00b7 completed 1h/3h/24h 2/2/2')

    def test_an_unreadable_table_leaves_progress_unread_and_the_rest_partial(self):
        # A blank line cuts the header from its rows: the table is refused, not read as empty.
        cut = ASTRID_TABLE.replace('| --- | --- | --- | --- | --- | --- |\n',
                                   '| --- | --- | --- | --- | --- | --- |\n\n', 1)
        self.assertIsNone(self.read('project:b', astrid_table=cut).summary.progress)
        partial = self.read(astrid_table=cut).summary.progress
        self.assertEqual(partial, CardProgress(1, 2, 50.0, partial=True))
        self.assertEqual(progress_text(partial), '\u22651/2 (50.0%)')


class HolderIdentity(unittest.TestCase):
    """RM#22/8294355333: one host is one holder, however its ``from_session`` is spelled.

    A legacy label names its host in prose beside the instance id; the canonical label is
    the bare id. Custody the board shows is the host, so the two spellings of one instance
    must read as one holder, while another host, a label naming two hosts or a session that
    names no EC2 host at all is a different holder.
    """

    LEGACY = 'omp-fleet worker i-0a04cbb936d0732fe (no public session URL)'
    CANONICAL = 'i-0a04cbb936d0732fe'
    RIVAL = 'i-0b1e795f122534611'

    def stale(self, held, claimed, *, held_generation='', claimed_generation=''):
        return _is_stale_holder(mock.Mock(session=claimed, generation=claimed_generation),
                                {'session': held, 'generation': held_generation})

    def test_one_host_spelled_as_legacy_prose_and_as_its_instance_id_is_one_holder(self):
        for held, claimed in ((self.LEGACY, self.CANONICAL), (self.CANONICAL, self.LEGACY),
                              (self.CANONICAL.upper(), self.CANONICAL),
                              (f'{self.CANONICAL}\n', self.CANONICAL)):
            with self.subTest(held=held, claimed=claimed):
                self.assertFalse(self.stale(held, claimed))

    def test_another_host_or_a_session_naming_no_instance_id_is_another_holder(self):
        for held, claimed in ((self.CANONICAL, self.RIVAL),
                              (f'{self.CANONICAL} and {self.RIVAL}', self.CANONICAL),
                              (self.CANONICAL, f'{self.CANONICAL} and {self.RIVAL}'),
                              ('s-2', 's-3'), ('omp-fleet worker', self.CANONICAL)):
            with self.subTest(held=held, claimed=claimed):
                self.assertTrue(self.stale(held, claimed))

    def test_a_stated_generation_still_decides_before_the_session_does(self):
        # A holder's older generation is past whatever session speaks for it, and a newer
        # one is not, however the sessions compare.
        self.assertTrue(self.stale(self.CANONICAL, self.RIVAL,
                                   held_generation='9', claimed_generation='7'))
        self.assertFalse(self.stale(self.CANONICAL, self.RIVAL,
                                    held_generation='5', claimed_generation='7'))
        # Equal generations state no move, so the session decides -- as one host, not two.
        self.assertTrue(self.stale(self.CANONICAL, self.RIVAL,
                                   held_generation='7', claimed_generation='7'))
        self.assertFalse(self.stale(self.LEGACY, self.CANONICAL,
                                    held_generation='7', claimed_generation='7'))

    def test_a_side_naming_no_session_at_all_is_no_holder_to_be_stale_against(self):
        for held, claimed in (('', self.CANONICAL), (self.CANONICAL, ''), ('', '')):
            with self.subTest(held=held, claimed=claimed):
                self.assertFalse(self.stale(held, claimed))


if __name__ == '__main__':
    unittest.main()
