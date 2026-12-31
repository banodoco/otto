"""Release and card zooms read what the branches name, not only lane membership."""
import unittest

from otto.core.observations import JoinRecord
from otto.dispatch_types import ScopeGraph
from otto.policies import parse_policy
from otto.pulse import build_pulse
from otto.repos import Repository
from otto.surfaces import repository_changes
from test_dispatch_views import WINDOW
from test_surfaces import Repo, event, oid, pull, read_pages, tips

# One lane spans Releases 18 and 19: project 55 is in 19, project 32 only in 18.
GRAPH = ScopeGraph('workspace:w',
                   {'release:18': ['lane:gen'], 'release:19': ['lane:gen']},
                   {'lane:gen': ['project:55', 'project:32']},
                   {'project:55': ['task:55/LS-20', 'task:55/LS-20.1'], 'project:32': ['task:32/A']},
                   release_projects={'release:18': ['project:32'], 'release:19': ['project:55']})
POLICIES = parse_policy({
    'default': {'kind': 'release-train', 'pattern': 'release/*/main'},
    'projects': {n: {'kind': 'release-train', 'pattern': f'release/*/plan-{n}'} for n in ('55', '32')},
})


def observe(pulls=(), branches=()):
    ahead = {sha for _, sha in branches}
    changes, errors = repository_changes(
        Repository('org/app'), read_pages(pulls, branches=branches, ahead=ahead), dates=tips,
        since=WINDOW.start, end=WINDOW.end, graph=GRAPH, proofs={}, policies=POLICIES)
    assert not errors, errors
    return changes


def zoom(changes, scope):
    return build_pulse(GRAPH, WINDOW, changes=changes, scope=scope)


def reads(pulls=(), branches=(), *, scope=None, repository=None, files=()):
    """The observation plus the reads it spent: which tips were dated, what was compared."""
    pages = read_pages(pulls, branches=branches, ahead={sha for _, sha in branches}, files=files)
    spent = []

    def read(path):
        spent.append(path)
        return pages(path)

    def dates(name, shas):
        spent.extend(f'date:{sha}' for sha in shas)
        return tips(name, shas)

    changes, errors = repository_changes(
        repository or Repository('org/app'), read, dates=dates, since=WINDOW.start, end=WINDOW.end,
        graph=GRAPH, proofs={}, policies=POLICIES, scope=scope)
    assert not errors, errors
    return changes, spent


class ReleaseAndCardZooms(unittest.TestCase):
    def test_a_release_holds_its_own_branches_and_members_only(self):
        changes = observe(
            [pull(1, 'work/a', base='release/19/plan-55', merged='10:00'),
             pull(2, 'release/19/fixtures', base='release/19/main', merged='10:00'),
             pull(3, 'work/c', base='release/18/plan-55', merged='10:00')],
            branches=[('task/55/LS-20', 'b1'), ('task/32/A', 'b2')])
        nineteen = zoom(changes, 'release:19')
        self.assertEqual(sorted(nineteen['output']['accepted']), ['org/app#1', 'org/app#2'])
        self.assertEqual(nineteen['output']['in_progress'], ['org/app:task/55/LS-20'])
        self.assertEqual(nineteen['output']['unattributed'], ['org/app#2'])
        self.assertEqual(sorted(child['scope'] for child in nineteen['children']), ['lane:gen'])
        self.assertEqual(zoom(changes, 'release:18')['output']['accepted'], ['org/app#3'])
        # The project keeps its work across releases.
        self.assertEqual(sorted(zoom(changes, 'project:55')['output']['accepted']),
                         ['org/app#1', 'org/app#3'])

    def test_a_task_branch_names_its_card_even_on_a_shared_release_base(self):
        changes = observe(
            [pull(1, 'task/55/LS-20-port', base='release/19/main', merged='10:00')],
            branches=[('task/55/LS-20.1', 'b1'), ('task/55/LS-20.2', 'b2')])
        self.assertEqual(zoom(changes, 'task:55/LS-20')['output']['accepted'], ['org/app#1'])
        self.assertEqual(zoom(changes, 'task:55/LS-20')['output']['in_progress'], [])
        self.assertEqual(zoom(changes, 'task:55/LS-20.1')['output']['in_progress'],
                         ['org/app:task/55/LS-20.1'])
        # LS-20.2 is no card: the project keeps it rather than a look-alike card taking it.
        self.assertEqual(sorted(zoom(changes, 'project:55')['output']['in_progress']),
                         ['org/app:task/55/LS-20.1', 'org/app:task/55/LS-20.2'])


PULLS = [pull(1, 'work/a', base='release/19/plan-55', merged='10:00'),
         pull(3, 'work/c', base='release/18/plan-32', merged='10:00')]
BRANCHES = [('task/55/LS-20', 'b1'), ('task/32/A', 'b2'), ('release/18/fixtures', 'b3'),
            ('work/x', 'b4')]


class NarrowedReads(unittest.TestCase):
    """A read narrowed to one scope spends nothing on what the names prove is elsewhere."""

    def test_a_project_read_never_dates_or_compares_a_branch_another_project_names(self):
        _, spent = reads(branches=BRANCHES, scope='project:32')
        self.assertNotIn('date:b1', spent)  # a card of project 55, which project 32 is not
        self.assertEqual(sorted(sha for sha in spent if sha.startswith('date:')),
                         ['date:b2', 'date:b3', 'date:b4'])
        self.assertEqual(sorted(path for path in spent if '/compare/' in path),
                         ['/repos/org/app/compare/main...b2', '/repos/org/app/compare/main...b3',
                          '/repos/org/app/compare/main...b4'])

    def test_a_branch_the_names_do_not_place_is_read_whatever_the_scope(self):
        everything, _ = reads(branches=BRANCHES)
        narrowed, _ = reads(branches=BRANCHES, scope='project:32')
        self.assertEqual([c.branch for c in narrowed if c.branch == 'work/x'], ['work/x'])
        self.assertEqual([c.step for c in narrowed if c.branch == 'release/18/fixtures'],
                         [c.step for c in everything if c.branch == 'release/18/fixtures'])

    def test_a_narrowed_read_answers_its_scope_exactly_as_the_whole_read_does(self):
        everything, _ = reads(PULLS, BRANCHES)
        for scope in ('release:18', 'release:19', 'project:32', 'project:55'):
            narrowed, _ = reads(PULLS, BRANCHES, scope=scope)
            self.assertEqual(zoom(narrowed, scope)['output'], zoom(everything, scope)['output'],
                             f'{scope} reads a different answer when narrowed')

    def test_narrowed_read_bounds_unplaced_compares_prioritizes_placed_and_reports_gap(self):
        from unittest import mock

        branches = [
            ('task/32/A', 'p1'),
            ('work/u1', 'u1'),
            ('work/u2', 'u2'),
            ('work/u3', 'u3'),
        ]
        stamps = {
            'p1': '2026-12-10T09:10:00Z',
            'u1': '2026-12-10T09:30:00Z',
            'u2': '2026-12-10T10:00:00Z',
            'u3': '2026-12-10T11:30:00Z',
        }
        spent = []
        base_read = read_pages(branches=branches, ahead={'p1', 'u1', 'u2', 'u3'})

        def recording_read(path):
            spent.append(path)
            return base_read(path)

        with mock.patch('otto.surfaces.NARROWED_UNPLACED_COMPARE_CAP', 1):
            changes, errors = repository_changes(
                Repository('org/app'), recording_read,
                dates=lambda _repo, shas: {sha: stamps[sha] for sha in shas},
                since=WINDOW.start, end=WINDOW.end,
                graph=GRAPH, proofs={}, policies=POLICIES, scope='project:32')
        compared = [path.rsplit('...', 1)[1] for path in spent if '/compare/' in path]
        self.assertEqual(compared, ['p1', 'u3'])
        self.assertEqual([c.branch for c in changes], ['task/32/A', 'work/u3'])
        self.assertEqual(
            errors,
            ['org/app: 2 of 3 unplaced branches pushed since the window opened '
             'were not compared on narrowed read'])
        # Unnarrowed reads keep existing COMPARE_CAP behavior without triggering the narrowed cap.
        spent_all = []
        with mock.patch('otto.surfaces.NARROWED_UNPLACED_COMPARE_CAP', 1):
            changes_all, errors_all = repository_changes(
                Repository('org/app'), lambda path: (spent_all.append(path), base_read(path))[1],
                dates=lambda _repo, shas: {sha: stamps[sha] for sha in shas},
                since=WINDOW.start, end=WINDOW.end,
                graph=GRAPH, proofs={}, policies=POLICIES, scope=None)
        self.assertEqual(errors_all, [])
        self.assertEqual(sorted(c.branch for c in changes_all),
                         ['task/32/A', 'work/u1', 'work/u2', 'work/u3'])


class MaintenanceJoins(unittest.TestCase):
    """An integration branch merged onward moves its release and counts as nothing new."""

    CARD = pull(1, 'task/55/LS-20', base='release/19/plan-55', merged='2026-12-09T10:00:00Z',
                updated='09:30')
    PLAN = pull(2, 'release/19/plan-55', base='release/19/main', merged='10:00')
    TRUNK = pull(3, 'release/19/main', base='main', merged='11:00')

    def observe(self, rows, joins):
        changes, errors = repository_changes(
            Repository('org/app'), read_pages(rows), dates=tips, since=WINDOW.start, end=WINDOW.end,
            graph=GRAPH, proofs={}, policies=POLICIES, joins=joins)
        self.assertEqual(errors, [])
        return changes

    def merged(self, changes):
        counts = build_pulse(GRAPH, end=WINDOW.end, windows=('3h',), changes=changes).summary.windows[0]
        return counts.merged_product, counts.merged_release, counts.merged_main

    def test_a_window_of_joins_alone_merges_nothing(self):
        joins = []
        changes = self.observe([self.PLAN, self.CARD], joins)
        self.assertEqual(joins, [JoinRecord('org/app#2', 'org/app', '2026-12-10T10:00:00+00:00',
                                            'release/19/plan-55', 'release/19/main', 'project:55')])
        self.assertEqual([c.id for c in changes], ['org/app#1', 'org/app#1'])
        self.assertEqual(self.merged(changes), (0, 0, 0))
        self.assertEqual(changes, self.observe([self.PLAN, self.CARD], None))

    def test_a_later_trunk_promotion_moves_the_constituent_and_adds_no_other(self):
        joins = []
        changes = self.observe([self.TRUNK, self.PLAN, self.CARD], joins)
        self.assertEqual([(j.id, j.base, j.scope) for j in sorted(joins, key=lambda j: j.id)],
                         [('org/app#2', 'release/19/main', 'project:55'),
                          ('org/app#3', 'main', 'release:19')])
        self.assertEqual([(c.id, c.step, c.promoted) for c in changes if c.step == 'live'],
                         [('org/app#1', 'live', True)])
        self.assertEqual({c.id for c in changes}, {'org/app#1'})


class PushPromotions(unittest.TestCase):
    """Work landed by push moves plan to release to trunk by push, and counts once."""

    PLAN, RELEASE = 'release/19/plan-55', 'release/19/main'
    COMMITS = {'M0': [], 'T1': ['M0'], 'T2': ['T1'], 'R': ['M0']}

    def observe(self, events, *, pulls=()):
        heads = {'main': 'M0'}
        for record in events:
            if not record.ref.startswith('task/'):
                heads[record.ref] = next(n for n in self.COMMITS if oid(n) == record.after)
        source = Repo(self.COMMITS, events, refs=heads, pulls=pulls)
        joins = []
        changes, errors = repository_changes(
            Repository('org/app'), source.read, source=source, dates=tips, since=WINDOW.start,
            end=WINDOW.end, graph=GRAPH, proofs={}, policies=POLICIES, joins=joins)
        self.assertEqual(errors, [])
        document = build_pulse(GRAPH, end=WINDOW.end, windows=('3h',), changes=changes, joins=joins)
        counts = document.summary.windows[0]
        self.assertEqual(counts.merged_main + counts.merged_release, counts.merged_product)
        live = sorted(c.id for c in changes if c.step == 'live')
        return ((counts.merged_product, counts.merged_release, counts.merged_main), live,
                sorted(join.id for join in document.joins))

    def change(self, name):
        return f'org/app@{oid(name)[:12]}'

    def joined(self, name, base):
        return f'join:{self.change(name)}:{base}'

    def test_the_same_commit_pushed_up_each_branch_is_one_change_that_goes_live(self):
        counts, live, joins = self.observe([
            event(1, self.PLAN, 'M0', 'T1', at='10:00'),
            event(2, self.RELEASE, 'M0', 'T1', at='10:10'),
            event(3, 'main', 'M0', 'T1', at='10:20')])
        self.assertEqual((counts, live), ((1, 0, 1), [self.change('T1')]))
        self.assertEqual(joins, sorted([self.joined('T1', self.RELEASE), self.joined('T1', 'main')]))

    def test_a_promotion_carries_only_what_its_commit_holds(self):
        counts, live, _ = self.observe([
            event(1, self.PLAN, 'M0', 'T1', at='10:00'),
            event(2, self.PLAN, 'T1', 'T2', at='10:05'),
            event(3, self.RELEASE, 'M0', 'T1', at='10:10'),
            event(4, 'main', 'M0', 'T1', at='10:20')])
        self.assertEqual((counts, live), ((2, 1, 1), [self.change('T1')]))

    def test_pushes_sharing_one_timestamp_keep_the_logs_order(self):
        counts, live, _ = self.observe([
            event(1, self.PLAN, 'M0', 'T1', at='10:00'),
            event(2, self.PLAN, 'T1', 'T2', at='10:00'),
            event(3, self.RELEASE, 'M0', 'T1', at='10:10'),
            event(4, 'main', 'M0', 'T1', at='10:20')])
        self.assertEqual((counts, live), ((2, 1, 1), [self.change('T1')]))

    def test_work_a_force_push_dropped_is_not_carried(self):
        counts, live, _ = self.observe([
            event(1, self.PLAN, 'M0', 'T1', at='10:00'),
            event(2, self.PLAN, 'T1', 'M0', 'force_push', '10:05'),
            event(3, self.PLAN, 'M0', 'R', at='10:10'),
            event(4, self.RELEASE, 'M0', 'R', at='10:20'),
            event(5, 'main', 'M0', 'R', at='10:30')])
        self.assertEqual((counts, live), ((2, 1, 1), [self.change('R')]))

    def test_a_window_of_push_joins_alone_moves_the_work_and_merges_nothing(self):
        row = dict(pull(1, 'task/55/LS-20', base=self.PLAN, merged='2026-12-09T10:00:00Z',
                        updated='09:30'), merge_commit_sha=oid('T1'))
        events = [event(1, self.RELEASE, 'M0', 'T1', at='10:10'),
                  event(2, 'main', 'M0', 'T1', at='10:20')]
        source_heads = [event(0, self.PLAN, 'M0', 'T1', 'pr_merge', '09:05')]
        for label, history in (('the plan moved earlier today', source_heads + events),
                               ('the log never saw the plan move', events)):
            with self.subTest(label):
                counts, live, joins = self.observe(history, pulls=[row])
                self.assertEqual((counts, live), ((0, 0, 0), ['org/app#1']))
                self.assertEqual(len(joins), 2)

    def test_a_card_is_named_by_its_task_branch_never_by_a_look_alike_name(self):
        for branch, scope in (('work/LS-20-port', 'project:55'),
                              ('task/55/LS-20-port', 'task:55/LS-20')):
            with self.subTest(branch=branch):
                source = Repo(self.COMMITS,
                              [event(1, branch, None, 'T1', 'branch_creation', '10:00'),
                               event(2, self.PLAN, 'M0', 'T1')], refs={'main': 'M0'})
                changes, errors = repository_changes(
                    Repository('org/app'), source.read, source=source, dates=tips,
                    since=WINDOW.start, end=WINDOW.end, graph=GRAPH, proofs={}, policies=POLICIES)
                self.assertEqual(errors, [])
                self.assertEqual([c.scope for c in changes if c.landing == 'push'], [scope])


#: Only project 32 declares a release train of its own, so a pull request on the
#: trunk is placed by the names in project 55 alone.
DEDICATED = parse_policy({'projects': {'32': {'kind': 'release-train',
                                              'pattern': 'release/*/plan-32'}}})


class NarrowedFileReads(unittest.TestCase):
    """A narrowed read never lists files of a pull request the candidates rule out."""

    def spent(self, scope):
        spent = []
        pages = read_pages([pull(1, 'work/a', base='main', merged='10:00')], files={1: ['dev/x.py']})

        def read(path):
            spent.append(path)
            return pages(path)

        changes, errors = repository_changes(
            Repository('org/app', role='control'), read, dates=tips, since=WINDOW.start,
            end=WINDOW.end, graph=GRAPH, proofs={}, policies=DEDICATED, scope=scope)
        self.assertEqual(errors, [])
        return spent, changes

    def test_a_scope_the_candidates_rule_out_never_lists_its_files(self):
        spent, changes = self.spent('task:32/A')
        self.assertEqual([path for path in spent if '/files' in path], [])
        self.assertEqual(sorted(c.candidates for c in changes), [frozenset(('project:55',))] * 2)

    def test_a_scope_the_candidates_allow_still_lists_its_files(self):
        spent, _ = self.spent('task:55/LS-20')
        self.assertEqual([path for path in spent if '/files' in path],
                         ['/repos/org/app/pulls/1/files?per_page=100&page=1'])


if __name__ == '__main__':
    unittest.main()
