"""Output evidence: records, PRs and push-only work all use change identity."""
from functools import partial, wraps
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest import mock
from urllib.parse import unquote

from otto import gh
from otto.config import load_workspace
from otto.core.observations import ActivityRecord, ActivitySnapshot
from otto.git_mirror import GitMirror
from otto.ids import LocatedError
from otto.policies import BranchPolicy, BranchPolicySet, parse_policy
from otto.packs.delivery.dispatch_types import ScopeGraph
from otto.pulse import _PR_ERROR, _local_files, _proof_changes, build_pulse
from otto.repos import Repository, RepositoryRegistry
from otto.surfaces import (PAGE_CAP, Inspections, RestSource, classify, instant,
                           repository_changes)
from test_gh import SpendingClock
from test_pulse import logged, read_report as read_pulse
from test_config import MINIMAL
from test_dispatch_views import WINDOW, graph
from test_policies import POLICY_PATH, _commit, _git


def pull(number, head, base='main', merged=None, updated=None, closed=None):
    """One REST pull row; ``merged``/``closed`` are times today or full instants."""
    def instant(value):
        return value if value is None or 'T' in value else f'2026-12-10T{value}:00Z'
    return dict(number=number, head=dict(ref=head, sha=f'h{number}'), base=dict(ref=base),
                created_at='2026-12-01T09:00:00Z', merged_at=instant(merged),
                closed_at=instant(closed or merged),
                updated_at=instant(updated or merged or closed or '09:30'))


def read_pages(pulls=(), branches=(), files=(), ahead=None):
    """A paged reader: ``files[number]`` and ``branches`` are whole lists, cut into pages."""
    def read(path):
        number = int(path.rsplit('page=', 1)[1]) if '&page=' in path or '?page=' in path else 1
        def paged(rows):
            return list(rows)[100 * (number - 1):100 * number]
        if '/files?' in path:
            return paged(dict(filename=name) for name in files[int(path.split('/pulls/')[1].split('/')[0])])
        if '/branches?' in path:
            return paged(dict(name=name, commit={'sha': sha}) for name, sha in branches)
        if '/compare/' in path:
            head = path.rsplit('...', 1)[1]
            return {'ahead_by': int(head in (ahead or ())), 'files': [],
                    'commits': [{'commit': {'committer': {'date': '2026-12-10T10:30:00Z'}}}]}
        if 'state=open' in path:
            return paged(row for row in pulls if not row['closed_at'])
        return paged(pulls)
    return read


def tips(repository, shas):
    """Every branch tip was committed at 10:30, inside the window."""
    return dict.fromkeys(shas, '2026-12-10T10:30:00Z')


def observe(read, *, repository=Repository('org/app'), policies=None, proofs=None, dates=tips,
            scope=None, local_files=None):
    return repository_changes(repository, read, dates=dates, since=WINDOW.start, end=WINDOW.end,
                              graph=graph(), proofs=proofs or {}, policies=policies, scope=scope,
                              local_files=local_files)


def output(changes, scope=None):
    return build_pulse(graph(), WINDOW, changes=changes, scope=scope)


class Pagination(unittest.TestCase):
    def test_only_complete_unambiguous_closed_rows_can_answer_later_proof_reads(self):
        first = dict(pull(1, 'closed', closed='09:00'), state='closed')
        missing = dict(first, number=2)
        del missing['merged_at']
        repeated = dict(first, number=3)
        data = [first, missing, repeated, dict(repeated, state='open', closed_at=None),
                dict(first, number=4, closed_at='2027-01-01T10:00:00Z')]
        evidence = {}
        repository_changes(Repository('org/app'), read_pages(data), dates=tips,
                           since=WINDOW.start, end=WINDOW.end, graph=graph(), proofs={},
                           closed_pulls=evidence)
        self.assertEqual(evidence, {'/repos/org/app/pulls/1': first})

    def test_exactly_one_full_page_of_branches_is_complete(self):
        branches = [(f'b{i}', f's{i}') for i in range(100)]
        changes, errors = observe(read_pages(branches=branches, ahead={'s99'}))
        self.assertEqual(errors, [])
        self.assertEqual([c.branch for c in changes], ['b99'])

    def test_the_hundred_and_first_branch_is_read(self):
        branches = [(f'b{i}', f's{i}') for i in range(101)]
        changes, errors = observe(read_pages(branches=branches, ahead={'s100'}))
        self.assertEqual(errors, [])
        self.assertEqual([c.branch for c in changes], ['b100'])

    def test_branches_truncate_only_when_rows_remain_beyond_the_cap(self):
        with mock.patch('otto.surfaces.BRANCH_PAGE_CAP', 2):
            _, errors = observe(read_pages(branches=[(f'b{i}', f's{i}') for i in range(200)]))
            self.assertEqual(errors, [])
            _, errors = observe(read_pages(branches=[(f'b{i}', f's{i}') for i in range(201)]))
        self.assertEqual(errors, ['org/app: branches truncated at 2 pages'])

    def test_a_deliverable_on_the_second_page_of_files_is_not_control(self):
        app = Repository('org/app', control=('dev/**',))
        files = [f'dev/{i}' for i in range(100)] + ['src/product.py']
        changes, errors = observe(read_pages([pull(1, 'x', merged='10:00')], files={1: files}),
                                  repository=app)
        self.assertEqual(errors, [])
        self.assertEqual({c.role for c in changes}, {'deliverable'})
        self.assertEqual(output(changes)['output']['live'], ['org/app#1'])
        changes, errors = observe(read_pages([pull(1, 'x', merged='10:00')], files={1: files[:100]}),
                                  repository=app)
        self.assertEqual((errors, {c.role for c in changes}), ([], {'control'}))

    def test_a_truncated_file_list_is_never_proof_of_control_only(self):
        app = Repository('org/app', control=('dev/**',))
        files = [f'dev/{i}' for i in range(101)]
        with mock.patch('otto.surfaces.PAGE_CAP', 1):
            changes, errors = observe(read_pages([pull(1, 'x', merged='10:00')], files={1: files}),
                                      repository=app)
        self.assertEqual({c.role for c in changes}, {'deliverable'})
        self.assertEqual(errors, ['org/app#1: files truncated at 1 pages; counted as deliverable'])


class BranchCompareCost(unittest.TestCase):
    """A comparison costs a REST call, so only branches that can be in the window get one."""

    def compared(self, branches, committed, *, ahead=()):
        calls = []
        pages = read_pages(branches=branches, ahead=set(ahead))

        def read(path):
            calls.append(path)
            return pages(path)
        changes, errors = observe(read, dates=lambda _, shas: {s: committed[s] for s in shas if s in committed})
        return [path.rsplit('...', 1)[1] for path in calls if '/compare/' in path], changes, errors

    def test_only_tips_committed_since_the_window_opened_are_compared(self):
        compared, changes, errors = self.compared(
            [('stale', 'a'), ('fresh', 'b'), ('later', 'c')],
            {'a': '2026-12-01T10:00:00Z', 'b': '2026-12-10T10:00:00Z', 'c': '2026-12-10T13:00:00Z'},
            ahead='abc')
        self.assertEqual(errors, [])
        self.assertEqual(compared, ['b', 'c'])
        self.assertEqual([c.branch for c in changes], ['fresh'])

    def test_comparisons_are_capped_newest_in_window_first_and_reported(self):
        with mock.patch('otto.surfaces.COMPARE_CAP', 2):
            compared, _, errors = self.compared(
                [('one', 'a'), ('two', 'b'), ('three', 'c'), ('later', 'd')],
                {'a': '2026-12-10T09:10:00Z', 'b': '2026-12-10T11:00:00Z',
                 'c': '2026-12-10T10:00:00Z', 'd': '2026-12-10T13:00:00Z'})
        self.assertEqual(compared, ['b', 'c'])
        self.assertEqual(errors, ['org/app: 2 of 4 branches pushed since the window opened were not compared'])

    def test_an_undatable_tip_is_missing_coverage_not_a_comparison(self):
        compared, _, errors = self.compared([('gone', 'a')], {})
        self.assertEqual((compared, errors), ([], ['org/app@gone: tip commit date unavailable']))

        def offline(repository, shas):
            raise OSError('offline')
        changes, errors = observe(read_pages(branches=[('one', 'a')], ahead={'a'}), dates=offline)
        self.assertEqual((changes, errors), ([], ['offline']))


DEDICATED = BranchPolicySet('main', None, {'alpha': BranchPolicy('project-branch', 'project/alpha',
                                                                slug='alpha')})


class Attribution(unittest.TestCase):
    def test_a_pull_closed_unmerged_never_contaminates_attribution(self):
        changes, errors = observe(read_pages([pull(1, 'junk/x', closed='10:00')],
                                             branches=[('junk/x', 'h1')], ahead={'h1'}))
        self.assertEqual((changes, errors), ([], []))
        self.assertTrue(output(changes, 'project:alpha')['coverage']['attribution'])

    def test_a_proof_binds_a_feature_branch_to_its_card_project_and_workspace(self):
        read = read_pages([pull(1, 'feat/unified-otto-pulse', merged='10:00')])
        changes, errors = observe(read, proofs={('org/app', 'h1'): 'task:alpha/A'})
        self.assertEqual(errors, [])
        for scope in (None, 'project:alpha', 'task:alpha/A'):
            with self.subTest(scope=scope):
                report = output(changes, scope)
                self.assertEqual(report['output']['live'], ['org/app#1'])
                self.assertEqual(report['output']['unattributed'], [])
                self.assertTrue(report['coverage']['attribution'])
        self.assertEqual(output(changes, 'project:beta')['output']['live'], [])

    def test_a_proved_branch_stays_bound_after_its_head_moves(self):
        def proof(task, head, branch):
            row = dict(repository='org/app', head=head, branch=branch)
            return SimpleNamespace(kind='proof', task=task, data={'repositories': [row]},
                                   evidence=SimpleNamespace(created_at=WINDOW.start))
        snapshot = SimpleNamespace(events=[proof('task:alpha/A', 'old', 'feat/one'),
                                           proof('task:alpha/A', 'a', 'feat/reused'),
                                           proof('task:alpha/B', 'b', 'feat/reused')])
        proofs, _ = _proof_changes(snapshot, RepositoryRegistry(('org/app',)), WINDOW.end)
        fork = pull(3, 'feat/one', merged='10:00')
        fork['head']['repo'] = {'full_name': 'someone/app'}
        changes, _ = observe(read_pages([pull(1, 'feat/one', merged='10:00'),
                                         pull(2, 'feat/reused', merged='10:00'), fork]), proofs=proofs)
        live = {c.id: c.scope for c in changes if c.step == 'live'}
        self.assertEqual(live, {'org/app#1': 'task:alpha/A', 'org/app#2': None, 'org/app#3': None})

    def test_a_named_branch_is_read_as_its_own_scope_and_still_rolls_up(self):
        read = read_pages([pull(1, 'task/alpha/B', merged='10:00'),
                           pull(2, 'records/beta/rs1', merged='10:00')])
        changes, errors = observe(read)
        self.assertEqual(errors, [])
        self.assertEqual({c.id: c.scope for c in changes if c.step == 'live'},
                         {'org/app#1': 'task:alpha/B', 'org/app#2': 'project:beta'})
        for scope, seen in (('task:alpha/B', ['org/app#1']),
                            ('project:alpha', ['org/app#1']),
                            ('lane:alpha', ['org/app#1']),
                            ('release:fixture', ['org/app#1']),
                            ('task:beta/X', []),
                            ('project:beta', ['org/app#2'])):
            with self.subTest(scope=scope):
                report = output(changes, scope)
                self.assertEqual(report['output']['live'], seen)
                self.assertEqual(report['output']['unattributed'], [])
                self.assertTrue(report['coverage']['attribution'])
        self.assertEqual(output(changes)['output']['live'],
                         ['org/app#1', 'org/app#2'])

    def test_an_unlabelled_branch_is_disclosed_rather_than_guessed_into_a_scope(self):
        read = read_pages([pull(1, 'task/alpha/B', merged='10:00'),
                           pull(2, 'feat/unlabelled', merged='10:00')])
        changes, _ = observe(read)
        self.assertEqual(output(changes)['output']['unattributed'], ['org/app#2'])
        report = output(changes, 'project:alpha')
        self.assertEqual(report['output']['live'], ['org/app#1'])
        # The unlabelled branch could be anyone's, so a scoped read keeps saying so
        # rather than claiming coverage it cannot prove.
        self.assertFalse(report['coverage']['attribution'])

    def test_unassigned_trunk_work_does_not_poison_a_project_with_its_own_base(self):
        changes, _ = observe(read_pages([pull(1, 'feat/other', merged='10:00')]), policies=DEDICATED)
        self.assertEqual(output(changes)['output']['unattributed'], ['org/app#1'])
        self.assertTrue(output(changes, 'project:alpha')['coverage']['attribution'])
        self.assertTrue(output(changes, 'task:alpha/A')['coverage']['attribution'])
        self.assertFalse(output(changes, 'project:beta')['coverage']['attribution'])
        # With nothing declared, the same pull could be anyone's.
        changes, _ = observe(read_pages([pull(1, 'feat/other', merged='10:00')]))
        self.assertFalse(output(changes, 'project:alpha')['coverage']['attribution'])


def shared_trains():
    train = {'kind': 'release-train', 'pattern': 'release/19/main'}
    return parse_policy({'trunk': 'trunk', 'projects': {
        'alpha': train, 'beta': train,
        'gamma': {'kind': 'release-train', 'release': 19, 'plan': 4}}})


class Integration(unittest.TestCase):
    OLD = pull(1, 'x/old', 'release/19/main', merged='2026-12-08T09:00:00Z')
    NEW = pull(2, 'feat/new', 'release/19/main', merged='10:00')
    PROMOTION = pull(3, 'release/19/main', 'trunk', merged='11:00')

    def test_a_shared_base_is_accepted_and_unattributed_not_undeclared(self):
        changes, errors = observe(read_pages([self.NEW, pull(4, 'feat/y', 'feat/stack', merged='10:10'),
                                              pull(5, 'beta/fix', 'release/19/main', merged='10:20')]),
                                  policies=shared_trains())
        self.assertEqual(errors, ['org/app#4: undeclared integration base feat/stack'])
        accepted = {c.id: (c.scope, c.candidates) for c in changes if c.step == 'accepted'}
        self.assertEqual(accepted, {
            'org/app#2': (None, frozenset({'project:alpha', 'project:beta'})),
            'org/app#5': ('project:beta', None)})
        self.assertEqual(output(changes)['output']['accepted'], ['org/app#2', 'org/app#5'])
        self.assertFalse(output(changes, 'task:beta/X')['coverage']['attribution'])

    def test_an_undeclared_base_merged_before_the_window_costs_no_coverage(self):
        old = pull(6, 'int/r1', 'feat/stack', merged='2026-12-08T09:00:00Z', updated='09:30')
        changes, errors = observe(read_pages([old]), policies=shared_trains())
        self.assertEqual(errors, [])
        self.assertEqual([c.id for c in changes if c.step != 'in-review'], [])
        self.assertEqual(output(changes)['reviews'], [])

    def test_promotion_makes_pre_window_acceptances_live_once(self):
        changes, errors = observe(read_pages([self.PROMOTION, self.NEW, self.OLD]),
                                  policies=shared_trains())
        self.assertEqual(errors, [])
        self.assertCountEqual(output(changes)['output']['live'], ['org/app#1', 'org/app#2'])
        self.assertEqual(output(changes)['output']['accepted'], [])

    def test_an_earlier_promotion_keeps_what_it_already_shipped(self):
        earlier = pull(6, 'release/19/main', 'trunk', merged='2026-12-09T09:00:00Z')
        changes, errors = observe(read_pages([self.PROMOTION, self.NEW, earlier, self.OLD]),
                                  policies=shared_trains())
        self.assertEqual(errors, [])
        self.assertEqual(output(changes)['output']['live'], ['org/app#2'])

    def test_unread_constituents_of_a_promotion_are_marked_unknown(self):
        dormant = [pull(100 + i, f'z{i}', 'trunk', closed='2026-12-01T09:00:00Z') for i in range(100)]
        recent = [pull(300 + i, f'y{i}', 'trunk', closed='09:30') for i in range(98)]
        changes, errors = observe(read_pages([self.PROMOTION, self.NEW, *recent, *dormant]),
                                  policies=shared_trains())
        self.assertEqual(errors, ['org/app#3: promotion of release/19/main: '
                                  'constituents accepted before the window are unknown'])
        self.assertEqual(output(changes)['output']['live'], ['org/app#2'])


class TrustedPolicy(unittest.TestCase):
    def test_a_working_tree_policy_edit_cannot_widen_the_integration_bases(self):
        declared = 'trunk = "trunk"\n[default]\nkind = "release-train"\npattern = "release/19/main"\n'
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / 'otto.toml').write_text(MINIMAL.replace('[workspace]', 'repos=["org/app"]\n[workspace]'))
            (root / '.otto').mkdir()
            (root / POLICY_PATH).write_text(declared)
            _git(root, 'init', '-q', '-b', 'trunk')
            _commit(root, 'policy')
            _git(root, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
            (root / POLICY_PATH).write_text(declared.replace('release/19/main', 'feat/stack'))
            read = read_pages([pull(1, 'x', 'feat/stack', merged='10:00'),
                               pull(2, 'y', 'release/19/main', merged='10:10')])
            report = read_pulse(load_workspace(root), read=read, at=WINDOW.end, window='3h')
        self.assertEqual(report['output']['accepted'], ['org/app#2'])
        self.assertEqual([e for e in report['coverage']['errors'] if 'integration base' in e],
                         ['org/app#1: undeclared integration base feat/stack'])


class Surfaces(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def load(self, declarations):
        (self.root / 'otto.toml').write_text(MINIMAL.replace('[workspace]', declarations + '\n[workspace]'))
        return load_workspace(self.root)

    def test_control_repository_and_mixed_change(self):
        workspace = self.load('''repos = ["org/lib", {ref="org/plan", role="control"},
                           {ref="org/app", control=["dev/**", "*.md"]}]''')
        lib, plan, app = workspace.repositories.entries
        self.assertEqual(classify(lib, ['dev/a']), 'deliverable')
        self.assertEqual(classify(plan, ['source.py']), 'control')
        self.assertEqual(classify(app, ['dev/plans/p/x', 'README.md']), 'control')
        self.assertEqual(classify(app, ['dev/a', 'src/dev/a']), 'deliverable')
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            classify(app)

    def test_rejects_bad_roles_paths_and_steps(self):
        for declaration in ('[[repos]]\nref="org/app"\nrole="paperwork"',
                            '[[repos]]\nref="org/app"\ncontrol=["../other"]',
                            '[[surfaces]]\nkind="film"\nsteps={draft="done"}'):
            with self.subTest(declaration=declaration), self.assertRaises(LocatedError):
                self.load(declaration)

    def test_record_product_needs_no_repository_or_dispatch(self):
        (self.root / 'film.md').write_text('# Film\n\n**Status:** published\n\n**Updated:** 2026-12-10T10:00:00Z\n')
        workspace = self.load('''[kinds.film]
name = "films"
files = ["film.md"]
[[surfaces]]
kind = "film"
steps = { draft = "in-progress", submitted = "in-review", approved = "accepted", published = "live" }
''')
        report = read_pulse(workspace, at=WINDOW.end, window='3h')
        self.assertEqual(report['verdict'], 'MOVING')
        self.assertEqual(report['output']['live'], ['film:film'])
        self.assertFalse(report['coverage']['flow'])

    def pull_reader(self, calls, window_page, open_rows):
        """A reader whose ``state=all`` pages come from ``window_page(number)``."""
        def read(path):
            calls.append(path)
            if '/branches?' in path:
                return []
            if 'state=open' in path:
                return open_rows
            return window_page(int(path.rsplit('page=', 1)[1]))
        return logged(read)

    def test_pull_read_follows_every_page_the_window_reaches(self):
        workspace = self.load('repos=["org/app"]')
        calls = []

        def window_page(number):
            if number == 1:
                return [dict(number=i, head=dict(ref=f'p{i}', sha=f'h{i}'), base=dict(ref='main'),
                             created_at='2026-12-10T09:10:00Z', updated_at='2026-12-10T09:40:00Z')
                        for i in range(100)]
            if number == 2:
                return [dict(number=100 + i, head=dict(ref=f'p{i}', sha=f'h{i}'),
                             base=dict(ref='main'), created_at='2026-12-10T09:10:00Z',
                             updated_at='2026-12-10T09:20:00Z') for i in range(100)]
            return [dict(number=300, head=dict(ref='p300', sha='h300'), base=dict(ref='main'),
                         created_at='2026-12-10T09:10:00Z', updated_at='2026-12-10T09:11:00Z')]
        read = self.pull_reader(calls, window_page, [])
        report = read_pulse(workspace, read=read, at=WINDOW.end, window='3h')
        self.assertEqual(report['coverage']['errors'], [])
        self.assertIn('org/app#100', report['output']['in_review'])
        self.assertIn('org/app#300', report['output']['in_review'])
        self.assertIn('/repos/org/app/pulls?state=all&sort=updated&direction=desc&per_page=100&page=3',
                      calls)

    def test_pull_read_stops_once_a_whole_page_predates_the_window(self):
        workspace = self.load('repos=["org/app"]')
        calls = []
        dormant = dict(number=900, head=dict(ref='p900', sha='h900'), base=dict(ref='main'),
                       created_at='2026-12-01T09:10:00Z', updated_at='2026-12-01T09:10:00Z')

        def window_page(number):
            updated = '2026-12-10T09:40:00Z' if number == 1 else '2026-12-01T09:40:00Z'
            return [dict(number=100 * number + i, head=dict(ref=f'p{i}', sha=f'h{i}'),
                         base=dict(ref='main'), created_at='2026-12-10T09:10:00Z', updated_at=updated)
                    for i in range(100)]
        read = self.pull_reader(calls, window_page, [dormant])
        report = read_pulse(workspace, read=read, at=WINDOW.end, window='3h')
        self.assertEqual([path for path in calls if 'page=2' in path],
                         ['/repos/org/app/pulls?state=all&sort=updated&direction=desc&per_page=100&page=2'])
        self.assertEqual(report['coverage']['errors'], [])
        # A review that has waited since December is still a standing review.
        self.assertIn('org/app#900', [row['id'] for row in report['reviews']])

    def test_only_the_safety_cap_truncates_a_pull_read(self):
        workspace = self.load('repos=["org/app"]')
        calls = []

        def window_page(number):
            return [dict(number=100 * number + i, head=dict(ref=f'p{i}', sha=f'h{i}'),
                         base=dict(ref='main'), created_at='2026-12-10T09:10:00Z',
                         updated_at='2026-12-10T09:40:00Z') for i in range(100)]
        read = self.pull_reader(calls, window_page, [])
        report = read_pulse(workspace, read=read, at=WINDOW.end, window='3h')
        self.assertEqual(len([path for path in calls if 'state=all' in path]), PAGE_CAP)
        self.assertIn(f'pulls?state=all truncated at {PAGE_CAP} pages', report['coverage']['errors'][0])

    def test_missing_registered_reader_does_not_assert_quiet(self):
        workspace = self.load('[[surfaces]]\nreader="studio.renders"')
        report = read_pulse(workspace, at=WINDOW.end)
        self.assertEqual(report['verdict'], 'UNKNOWN')
        self.assertIn('studio.renders', report['coverage']['errors'][0])

    def test_branch_and_pr_are_one_change_and_promotion_is_not_a_new_change(self):
        policy = BranchPolicy('release-train', 'release/19/plan-04', slug='alpha')
        policies = BranchPolicySet('main', None, {'alpha': policy})

        def pull(number, branch, base, merged):
            return dict(number=number, head=dict(ref=branch, sha=f'h{number}'), base=dict(ref=base),
                        created_at='2026-12-10T09:10:00Z', merged_at=f'2026-12-10T{merged}:00Z')
        first = pull(1, 'alpha/fix', policy.base, '10:00')
        promotion = pull(2, policy.base, 'main', '11:00')
        def read(path):
            if '/pulls?' in path:
                return [promotion, first]
            if '/branches?' in path:
                return [dict(name='alpha/fix', commit={'sha': 'h1'}),
                        dict(name='new', commit={'sha': 'h3'})]
            self.assertTrue(path.endswith('compare/main...h3'))
            return {'ahead_by': 3, 'commits': [{'commit': {'committer': {'date': '2026-12-10T10:30:00Z'}}}]}
        changes, errors = repository_changes(Repository('org/app'), read, dates=tips, since=WINDOW.start,
                                              end=WINDOW.end, graph=graph(), proofs={}, policies=policies)
        self.assertEqual(errors, [])
        report = build_pulse(graph(), WINDOW, changes=changes)
        self.assertEqual(report['output']['live'], ['org/app#1'])
        self.assertEqual(report['output']['in_progress'], ['org/app:new'])
        self.assertEqual(report['output']['accepted'], [])
        self.assertEqual(report['output']['in_review'], [])
        self.assertEqual(report['output']['unattributed'], ['org/app:new'])

    def test_missing_repo_keeps_positive_evidence_but_cannot_prove_absence(self):
        workspace = self.load('repos=["org/good", "org/down"]')
        def read(path):
            if 'org/down' in path:
                raise ValueError('offline')
            if '/branches?' in path:
                return []
            return [dict(number=7, head=dict(ref='p', sha='a'), base=dict(ref='main'),
                         created_at='2026-12-10T10:00:00Z')]
        report = read_pulse(workspace, read=read, at=WINDOW.end, window='3h')
        self.assertEqual(report['verdict'], 'UNKNOWN')
        self.assertFalse(report['coverage']['output'])
        self.assertEqual(report['output']['in_review'], ['org/good#7'])
        self.assertIn(('output', 'unavailable', 'offline'),
                      [(r['axis'], r['code'], r['detail']) for r in report['coverage']['reasons']])
        earlier = read_pulse(workspace, read=read, at=WINDOW.start, window='3h')
        self.assertEqual(earlier['verdict'], 'UNKNOWN')
        self.assertEqual(earlier['output']['in_review'], [])


def tier_graph():
    """Numbered and named projects, a card id two projects share, and a pack lane."""
    return ScopeGraph(
        'workspace:fixture', {}, {'lane:pack-integration': ['project:packs']},
        {'project:packs': ['task:packs/PK-15', 'task:packs/RT1', 'task:packs/F-6'],
         'project:pulse': ['task:pulse/UP-5'],
         'project:strata': ['task:strata/P3-3', 'task:strata/RT1'],
         'project:09': ['task:09/1']},
        {'project:packs': ['lane:pack-integration']})


class AttributionTiers(unittest.TestCase):
    POLICIES = parse_policy({'aliases': {'feat/pulse-*': 'pulse', 'feat/shared-*': 'pulse',
                                         'feat/*-all': 'strata'}})

    def placed(self, branch, *, base='main', title='', files=(), proofs=None, repository=Repository('org/app')):
        row = pull(1, branch, base=base)
        row['title'] = title
        changes, errors = repository_changes(
            repository, read_pages([row], files={1: files}), dates=tips, since=WINDOW.start,
            end=WINDOW.end, graph=tier_graph(), proofs=proofs or {}, policies=self.POLICIES)
        self.assertEqual(errors, [])
        change, = changes
        return change.scope, change.attribution_basis

    def test_branch_evidence_places_a_change_in_precedence_order(self):
        cases = {
            'release/19/plan-09': ('project:09', 'release-plan-branch'),
            'release/19/plan-09-fix-up5': ('project:09', 'release-plan-branch'),
            'fix/PK-15-engine': ('task:packs/PK-15', 'card-id'),
            'feat/up5-live': ('task:pulse/UP-5', 'card-id'),
            'feat/up-5-live': ('task:pulse/UP-5', 'card-id'),
            'lane/p3-3a-lift': ('project:strata', 'card-id'),
            'feat/pulse-render': ('project:pulse', 'alias'),
            'feat/pulse-p3-3': ('task:strata/P3-3', 'card-id'),
            'task/pulse/pk-15': ('project:pulse', 'scope-branch'),
            # A lane is not a project: a card may name one, otherwise the lane stands.
            'pack-integration/pk-15-pin': ('task:packs/PK-15', 'card-id'),
            'pack-integration/rt1-fixes': ('lane:pack-integration', 'scope-branch'),
            # Nothing names exactly one owner.
            'fix/rt1-taste': (None, 'unplaced'),
            'fix/pk-15-and-up5': (None, 'unplaced'),
            'records/p4-f6-cadence': (None, 'unplaced'),
            'feat/shared-all': (None, 'unplaced'),
        }
        for branch, expected in cases.items():
            with self.subTest(branch=branch):
                self.assertEqual(self.placed(branch), expected)

    def test_a_merge_base_names_the_plan_and_a_proof_outranks_every_name(self):
        self.assertEqual(self.placed('feat/x', base='release/19/plan-09'),
                         ('project:09', 'release-plan-branch'))
        self.assertEqual(self.placed('fix/pk-15', proofs={('org/app', 'h1'): 'task:pulse/UP-5'}),
                         ('task:pulse/UP-5', 'proof'))

    def test_a_title_never_places_a_change(self):
        self.assertEqual(self.placed('feat/unlabelled', title='PK-15: pulse engine'), (None, 'unplaced'))

    def test_files_place_only_a_change_touching_exactly_one_project_folder(self):
        app = Repository('org/app', control=('dev/**',))
        one = ['dev/projects/packs/tasks.md', 'src/x.py']
        self.assertEqual(self.placed('feat/x', files=one, repository=app),
                         ('project:packs', 'single-project-files'))
        self.assertEqual(self.placed('feat/x', files=['plans/09-install/plan.md'],
                                     repository=Repository('org/plan', role='control')),
                         ('project:09', 'single-project-files'))
        for files in ([*one, 'dev/projects/pulse/plan.md'], [*one, 'dev/projects/gone/plan.md'],
                      ['src/x.py', 'dev/projects/README.md']):
            with self.subTest(files=files):
                self.assertEqual(self.placed('feat/x', files=files, repository=app), (None, 'unplaced'))
        # A product repository's own projects/ folder is not a workspace record.
        self.assertEqual(self.placed('feat/x', files=['projects/packs/a.py']), (None, 'unplaced'))


class SharedReleaseBase(unittest.TestCase):
    """Plan 91 has its own branch policy; 53 other plans inherit the shared release base."""

    POLICIES = parse_policy({'default': {'kind': 'release-train', 'pattern': 'release/*/main'},
                             'projects': {'91': {'kind': 'release-train',
                                                 'pattern': 'release/*/plan-91'}}})
    SHARED = [f'project:{number}' for number in range(20, 73)]
    GRAPH = ScopeGraph('workspace:fixture', {'release:19': []}, {},
                       {**{project: [] for project in SHARED}, 'project:91': []})

    def placed(self, branch, *, base='release/19/main', fork=False):
        row = pull(212, branch, base)
        if fork:
            row['head']['repo'] = {'full_name': 'someone/app'}
        changes, errors = repository_changes(
            Repository('org/app'), read_pages([row]), dates=tips, since=WINDOW.start,
            end=WINDOW.end, graph=self.GRAPH, proofs={}, policies=self.POLICIES)
        self.assertEqual(errors, [])
        change, = changes
        return change.scope, change.attribution_basis, change.candidates

    def test_a_numbered_plan_head_beats_the_base_other_plans_share(self):
        self.assertEqual(len(self.SHARED), 53)
        self.assertEqual(self.placed('release/19/plan-91-parcel-wrap'),
                         ('project:91', 'release-plan-branch', None))
        # The plan's exact declared branch was always its own.
        self.assertEqual(self.placed('release/19/plan-91'), ('project:91', 'declared-base', None))
        self.assertEqual(self.placed('release/19/plan-44-fix'),
                         ('project:44', 'release-plan-branch', None))

    def test_a_head_naming_no_one_plan_stays_unplaced_on_the_shared_base(self):
        for branch in ('fix/parcel-wrap', 'release/19/parcel-wrap', 'release/19/plan-999-x'):
            with self.subTest(branch=branch):
                self.assertEqual(self.placed(branch), (None, 'unplaced', frozenset(self.SHARED)))
        # A fork's branch name binds nothing, whatever plan it claims.
        self.assertEqual(self.placed('release/19/plan-91-parcel-wrap', fork=True),
                         (None, 'unplaced', frozenset(self.SHARED)))


class FakeGh:
    """The ``gh`` subprocess seam for one repository read in bulk."""

    def __init__(self, *, open_fails=False):
        self.calls = []
        self.open_fails = open_fails

    def __call__(self, command, text=''):
        endpoint = command[-1]
        if endpoint != 'graphql':
            self.calls.append(endpoint)
            return self.rest(endpoint)
        query = json.loads(text)
        kind, data, code = self.graphql(query['query'], query['variables'])
        self.calls.append(kind)
        payload = {'data': {'repository': data}}
        if code:
            payload['errors'] = [{'message': 'could not resolve'}]
        return subprocess.CompletedProcess(command, code, json.dumps(payload), '')

    def rest(self, endpoint):
        headers = ''
        if '/activity' in endpoint:
            def event(branch, sha, kind='push', at='10:30'):
                return dict(ref=f'refs/heads/{branch}', after=sha, activity_type=kind,
                            timestamp=f'2026-12-10T{at}:00Z')
            if 'after=' in endpoint:
                body = [event('old', 'old', at='01:00')]
            else:
                body = [event('gone', '0', 'branch_deletion'), event('pushed', 'new'),
                        event('gone', 'dead'), event('pushed', 'earlier'), event('lost', 'lost')]
                headers = 'Link: <https://api.github.com/repositories/1/activity?after=2>; rel="next"\n'
        elif '/pulls/2/files' in endpoint:
            body = [dict(filename='dev/moved.py', previous_filename='src/moved.py')]
        elif '/compare/main...new' in endpoint:
            body = {'files': [dict(filename='src/new.py')]}
        else:
            raise AssertionError(endpoint)
        return subprocess.CompletedProcess([], 0, f'HTTP/2.0 200\n{headers}\n{json.dumps(body)}', '')

    def graphql(self, query, variables):
        if 'pullRequests(' in query:
            def node(number, draft, merged):
                return dict(number=number, title=f'Title {number}', url=f'https://example/{number}',
                            isDraft=draft, createdAt='2026-12-10T09:10:00Z', updatedAt='2026-12-10T10:00:00Z',
                            closedAt=merged, mergedAt=merged, headRefName=f'b{number}', headRefOid=f'h{number}',
                            baseRefName='main', headRepository={'nameWithOwner': 'org/app'},
                            author={'login': 'ada'}, mergedBy={'login': 'lin'} if merged else None)
            nodes = [node(1, True, None), node(2, False, '2026-12-10T10:00:00Z')]
            open_only = variables['states'] == ['OPEN']
            if 'reviewRequests' in query:
                # A requested team has no login, only a slug.
                asked = {'pageInfo': {'hasNextPage': False}, 'nodes': [
                    {'requestedReviewer': {'login': 'owner'}}, {'requestedReviewer': {'slug': 'core'}}]}
                rollup = {'statusCheckRollup': {'state': 'ERROR'}}
                nodes[0].update(mergeable='CONFLICTING', reviewDecision='REVIEW_REQUIRED',
                                reviewRequests=asked, commits={'nodes': [{'commit': rollup}]})
            if open_only and self.open_fails:
                return 'open', None, 1
            return ('open' if open_only else 'pulls',
                    {'pullRequests': {'nodes': nodes[:1] if open_only else nodes,
                                      'pageInfo': {'hasNextPage': False, 'endCursor': None}}}, 0)
        if 'compare(' in query:
            # The second head is gone: GraphQL answers the others beside an error.
            return 'compare', {'c0': {'compare': {'aheadBy': 2}}, 'c1': {'compare': None}}, 1

        def files(path, change='MODIFIED'):
            return {'files': {'pageInfo': {'hasNextPage': False},
                              'nodes': [{'path': path, 'changeType': change}]}}
        return 'files', {'p1': files('dev/only.md'), 'p2': files('dev/moved.py', 'RENAMED')}, 0


class BrokeredGh(FakeGh):
    """A fleet host's ``gh-overlay.sh`` wrapper: REST reads only, exit 4 for a request body."""

    SHA = {'pushed': 'a' * 40, 'open': 'b' * 40}

    def __call__(self, command, text=''):
        if command[-1] == 'graphql':
            self.calls.append('graphql')
            return subprocess.CompletedProcess(
                command, 4, '', 'gh: To use GitHub CLI in automation, set the GH_TOKEN environment variable.\n')
        return super().__call__(command, text)

    def rest(self, endpoint):
        def row(number, merged):
            return dict(number=number, head=dict(ref=f'b{number}', sha=self.SHA['open']),
                        base=dict(ref='main'), created_at='2026-12-10T09:10:00Z', merged_at=merged,
                        closed_at=merged, updated_at='2026-12-10T10:00:00Z',
                        requested_reviewers=[] if merged else [{'login': 'owner'}])
        if '/pulls?state=' in endpoint:
            body = [row(1, None), row(2, '2026-12-10T10:00:00Z')]
            body = body[:1] if 'state=open' in endpoint else body
        elif '/activity' in endpoint:
            body = [dict(ref='refs/heads/pushed', after=self.SHA['pushed'], activity_type='push',
                         timestamp='2026-12-10T10:30:00Z')]
        elif '/files?' in endpoint:
            body = [dict(filename='src/a.py')]
        elif '/check-runs' in endpoint:
            body = {'total_count': 1, 'check_runs': [{'status': 'completed', 'conclusion': 'success'}]}
        elif '/status?' in endpoint:
            body = {'state': 'pending', 'total_count': 0, 'statuses': []}
        elif '/git/commits/' in endpoint:
            body = {'committer': {'date': '2026-12-10T10:30:00Z'}}
        elif '/compare/' in endpoint:
            body = {'ahead_by': 1, 'files': [{'filename': 'src/new.py'}]}
        else:
            raise AssertionError(endpoint)
        return subprocess.CompletedProcess([], 0, f'HTTP/2.0 200\n\n{json.dumps(body)}', '')


class BrokerHost(unittest.TestCase):
    APP = Repository('org/app', control=('dev/**',))

    def setUp(self):
        cache = TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        patched = mock.patch.dict(os.environ, {'XDG_CACHE_HOME': cache.name})
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_refused_graphql_read_is_answered_over_rest(self):
        run = BrokeredGh()
        changes, errors = repository_changes(
            self.APP, partial(gh.read, run=run, scope='test', operation='pulse'),
            dates=partial(gh.commit_dates, run=run, scope='test', operation='branch-tips'),
            since=WINDOW.start, end=WINDOW.end, graph=graph(), proofs={})
        self.assertEqual(errors, [])
        rows = {(c.id, c.step): c for c in changes}
        review = rows['org/app#1', 'in-review']
        self.assertEqual((review.requested_reviewers, review.checks, review.conflicted),
                         (('owner',), 'SUCCESS', None))
        self.assertIn(('org/app#2', 'live'), rows)
        self.assertEqual([c.branch for c in changes if c.step == 'in-progress'], ['pushed'])
        self.assertEqual(sum('/compare/' in call for call in run.calls), 1)

    def test_a_refusal_is_never_retried(self):
        run = BrokeredGh()
        with mock.patch('time.sleep') as sleep:
            for _ in range(2):
                dates = gh.commit_dates('org/app', [BrokeredGh.SHA['pushed']], run=run,
                                        scope='test', operation='branch-tips')
        self.assertEqual(dates, {BrokeredGh.SHA['pushed']: '2026-12-10T10:30:00Z'})
        self.assertEqual(run.calls.count('graphql'), 1)
        sleep.assert_not_called()


class PushedBranches:
    """A ``gh`` that refuses GraphQL, opens no pull request, and prices each comparison.

    Every ``/compare/`` read advances the clock the comparison pass is measured on
    (see :class:`test_gh.SpendingClock`), which is how a test spends a comparison
    budget exactly.
    """

    def __init__(self, branches, *, step=0.0):
        self.branches = tuple(branches)
        self.step = step
        self.spent = 0.0
        self.calls = []

    def __call__(self, command, text=''):
        if command[-1] == 'graphql':
            self.calls.append('graphql')
            return subprocess.CompletedProcess(command, 4, '', 'request bodies are not served')
        self.calls.append(command[-1])
        if '/compare/' in command[-1]:
            self.spent += self.step
        return subprocess.CompletedProcess(
            [], 0, f'HTTP/2.0 200\n\n{json.dumps(self.rest(command[-1]))}', '')

    def rest(self, endpoint):
        if '/activity' in endpoint:
            return [dict(ref=f'refs/heads/{branch}', after=f'{number:040x}', activity_type='push',
                         timestamp='2026-12-10T10:30:00Z')
                    for number, branch in enumerate(self.branches, 1)]
        if '/pulls?state=' in endpoint:
            return []
        if '/compare/' in endpoint:
            return {'ahead_by': 1, 'files': [dict(filename='dev/one.py')]}
        raise AssertionError(endpoint)


class SpentComparisonBudget(unittest.TestCase):
    """A comparison pass that spends its budget is a gap per branch, never a hang."""

    APP = Repository('org/app', control=('dev/**',))
    BRANCHES = ('pushed1', 'pushed2', 'pushed3', 'pushed4', 'pushed5')

    def setUp(self):
        cache = TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        patched = mock.patch.dict(os.environ, {'XDG_CACHE_HOME': cache.name})
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_spent_budget_gaps_each_uncompared_branch_and_keeps_the_compared_one(self):
        run = PushedBranches(self.BRANCHES, step=60.0)
        with mock.patch.object(gh, 'time', SpendingClock(run)), \
                mock.patch.object(gh, 'MAX_CONCURRENCY', 1):
            changes, errors = repository_changes(
                self.APP, partial(gh.read, run=run, scope='test', compare_budget=60.0),
                dates=tips, since=WINDOW.start, end=WINDOW.end, graph=graph(), proofs={})
        # The first comparison spent the whole budget; the rest are unread, not hung on.
        self.assertEqual([(change.branch, change.step) for change in changes],
                         [('pushed1', 'in-progress')])
        self.assertEqual([error.split(':', 1)[0] for error in errors],
                         [f'org/app@{branch}' for branch in self.BRANCHES[1:]])
        for error in errors:
            self.assertIn('comparison unread: branch comparison budget exceeded (60s)', error)
            self.assertIn('scope=', error)


class LocalCheckoutReads(unittest.TestCase):
    """A merged pull request's commit is read from the workspace's own checkout."""

    APP = Repository('org/app', role='control')

    def test_one_diff_tree_batch_matches_individual_merges_and_renames(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _git(root, 'init', '-q', '-b', 'main')
            _git(root, 'remote', 'add', 'origin', 'https://github.com/org/app.git')
            (root / 'first').write_text('one')
            _commit(root, 'initial')
            _git(root, 'checkout', '-qb', 'side')
            (root / 'first').rename(root / 'second')
            _commit(root, 'rename')
            rename = _git(root, 'rev-parse', 'HEAD')
            _git(root, 'checkout', '-q', 'main')
            (root / 'other').write_text('two')
            _commit(root, 'other')
            _git(root, '-c', 'user.name=Fixture', '-c', 'user.email=test@example.com',
                 'merge', '-qm', 'merge', 'side')
            merge = _git(root, 'rev-parse', 'HEAD')
            changed = _local_files(root, 'org/app')
            expected = {sha: changed(sha) for sha in (rename, merge)}
            self.assertEqual(expected[rename], ['first', 'second'])
            self.assertEqual(changed.many([rename, 'f' * 40, merge]), expected)

    def merged(self, number, *, commit='m1', base='main'):
        row = pull(number, f'work/{number}', base=base, merged='10:00')
        row['merge_commit_sha'] = commit
        return row

    def observation(self, local_files):
        asked = []
        pages = read_pages([self.merged(1)])

        def read(path):
            asked.append(path)
            return pages(path)

        changes, errors = observe(read, repository=self.APP, local_files=local_files)
        return changes, errors, asked

    def test_a_merged_pull_requests_files_come_from_the_checkout(self):
        asked = []

        def checkout(sha):
            asked.append(sha)
            return ['dev/one.py']

        changes, errors, spent = self.observation(checkout)
        self.assertEqual(errors, [])
        self.assertEqual([c.id for c in changes], ['org/app#1', 'org/app#1'])
        self.assertEqual(asked, ['m1'])
        self.assertEqual([path for path in spent if '/files' in path], [])

    def test_a_commit_the_checkout_lacks_is_read_from_the_source(self):
        read = []
        pages = read_pages([self.merged(1)], files={1: ['dev/one.py']})

        def source(path):
            read.append(path)
            return pages(path)

        changes, errors = observe(source, repository=self.APP, local_files=lambda sha: None)
        self.assertEqual(errors, [])
        self.assertEqual([path for path in read if '/files' in path],
                         ['/repos/org/app/pulls/1/files?per_page=100&page=1'])
        self.assertEqual([c.role for c in changes], ['control', 'control'])

    def test_the_checkout_answer_and_the_source_answer_agree(self):
        local, errors, _ = self.observation(lambda sha: ['dev/projects/one/plan.md'])
        self.assertEqual(errors, [])
        remote, errors = observe(read_pages([self.merged(1)],
                                            files={1: ['dev/projects/one/plan.md']}),
                                 repository=self.APP)
        self.assertEqual(errors, [])
        self.assertEqual([(c.id, c.step, c.scope, c.role) for c in local],
                         [(c.id, c.step, c.scope, c.role) for c in remote])


class ChangedPathGapsAreScoped(unittest.TestCase):
    """An unreadable diff names the pull request or branch, never the repository.

    ``otto.pulse`` reads a gap matching no ``owner/repo#N`` as an unread *repository*,
    which marks every row's output unread and makes ``JAMMED`` unreachable document
    wide: one diff that could not be read must not cost the workspace its state.
    """

    APP = Repository('org/app', control=('dev/**',))

    def merged(self, number, *, commit='m1', base='main'):
        row = pull(number, f'work/{number}', base=base, merged='10:00')
        row['merge_commit_sha'] = commit
        return row

    def refusing(self, pages, marker):
        """``pages``, with every read whose path holds ``marker`` refused."""
        def read(path):
            if marker in path:
                raise OSError('rate limited')
            return pages(path)
        return read

    def test_an_empty_checkout_answer_falls_back_to_the_source(self):
        asked, pages = [], read_pages([self.merged(1)], files={1: ['dev/one.py']})

        def read(path):
            asked.append(path)
            return pages(path)

        changes, errors = observe(read, repository=self.APP, local_files=lambda sha: [])
        self.assertEqual(errors, [])
        self.assertEqual([path for path in asked if '/files' in path],
                         ['/repos/org/app/pulls/1/files?per_page=100&page=1'])
        self.assertEqual({c.role for c in changes}, {'control'})

    def test_an_unread_file_list_is_reported_against_its_pull_request(self):
        changes, errors = observe(self.refusing(read_pages([self.merged(1)]), '/pulls/1/files'),
                                  repository=self.APP)
        self.assertEqual([c.id for c in changes], ['org/app#1', 'org/app#1'])
        self.assertEqual({c.role for c in changes}, {'deliverable'})
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith('org/app#1: changed paths unavailable'), errors)
        self.assertIn('files stage', errors[0])
        self.assertIn('scope=unplaced', errors[0])
        self.assertIsNotNone(_PR_ERROR.match(errors[0]))

    def test_a_checkout_that_answers_nothing_still_names_the_pull_request(self):
        read = self.refusing(read_pages([self.merged(1)]), '/pulls/1/files')
        changes, errors = observe(read, repository=self.APP, local_files=lambda sha: [])
        self.assertEqual([c.id for c in changes], ['org/app#1', 'org/app#1'])
        self.assertEqual({c.role for c in changes}, {'deliverable'})
        self.assertEqual([error.split(':', 1)[0] for error in errors], ['org/app#1'])

    def test_no_answer_at_all_is_unread_rather_than_an_empty_change(self):
        with mock.patch.object(RestSource, 'files', lambda self, numbers, page_cap, **kw: {}):
            changes, errors = observe(read_pages([self.merged(1)]), repository=self.APP)
        self.assertEqual([c.id for c in changes], ['org/app#1', 'org/app#1'])
        self.assertEqual({c.role for c in changes}, {'deliverable'})
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith('org/app#1: changed paths unavailable'), errors)
        self.assertIn('no answer', errors[0])

    def test_a_verified_empty_file_list_is_a_deliverable_not_a_gap(self):
        changes, errors = observe(read_pages([pull(1, 'x', merged='10:00')], files={1: []}),
                                  repository=self.APP)
        self.assertEqual(errors, [])
        self.assertEqual([(c.id, c.role) for c in changes],
                         [('org/app#1', 'deliverable'), ('org/app#1', 'deliverable')])

    def test_a_partial_failure_leaves_every_other_pull_request_readable(self):
        rows = [pull(number, f'work/{number}', merged='10:00') for number in (1, 2, 3)]
        pages = read_pages(rows, files={2: ['dev/two.py'], 3: ['src/three.py']})

        def read(path):
            if '/pulls/1/files' in path:
                raise OSError('rate limited')
            return pages(path)

        changes, errors = observe(read, repository=self.APP)
        self.assertEqual({c.id: c.role for c in changes},
                         {'org/app#1': 'deliverable', 'org/app#2': 'control',
                          'org/app#3': 'deliverable'})
        self.assertEqual([error.split(':', 1)[0] for error in errors], ['org/app#1'])

    def test_a_branch_whose_comparison_is_unread_is_reported_against_the_branch(self):
        read = self.refusing(read_pages(branches=[('b1', 'a')], ahead={'a'}), '/compare/')
        changes, errors = observe(read, repository=self.APP)
        self.assertEqual(changes, [])
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith('org/app@b1: comparison unread:'), errors)
        self.assertIn('scope=', errors[0])


class ImmutableFileLists(unittest.TestCase):
    """A merged pull request's file list can never change, so the source is told which can."""

    APP = Repository('org/app', role='control')

    def test_merged_pull_requests_are_asked_for_as_immutable(self):
        seen = []
        pages = read_pages([pull(1, 'work/a', merged='10:00'), pull(2, 'work/b')],
                           files={1: ['dev/one.py'], 2: ['dev/two.py']})

        def read(endpoint, *, immutable=False):
            seen.append((endpoint, immutable))
            return pages(endpoint)

        changes, errors = repository_changes(self.APP, read, dates=tips, since=WINDOW.start,
                                            end=WINDOW.end, graph=graph(), proofs={})
        self.assertEqual(errors, [])
        self.assertEqual(sorted(c.id for c in changes), ['org/app#1', 'org/app#1', 'org/app#2'])
        self.assertEqual({endpoint: flag for endpoint, flag in seen if '/files' in endpoint},
                         {'/repos/org/app/pulls/1/files?per_page=100&page=1': True,
                          '/repos/org/app/pulls/2/files?per_page=100&page=1': False})


class BatchedReads(unittest.TestCase):
    APP = Repository('org/app', control=('dev/**',))

    def setUp(self):
        cache = TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        patched = mock.patch.dict(os.environ, {'XDG_CACHE_HOME': cache.name})
        patched.start()
        self.addCleanup(patched.stop)

    def observe(self, gh_run, source=None):
        return repository_changes(self.APP, partial(gh.read, run=gh_run, scope='test'), dates=tips,
                                  since=WINDOW.start, end=WINDOW.end, graph=graph(), proofs={}, source=source)

    def test_the_live_reader_reads_drafts_people_renames_and_pushed_branches(self):
        run = FakeGh()
        changes, errors = self.observe(run)
        rows = {(c.id, c.step): c for c in changes}
        draft = rows['org/app#1', 'in-review']
        self.assertEqual((draft.draft, draft.title, draft.url, draft.author, draft.merger, draft.pr_number),
                         (True, 'Title 1', 'https://example/1', 'ada', '', 1))
        self.assertEqual(draft.role, 'control')
        landed = rows['org/app#2', 'live']
        # Renaming product code into control paths still ships product.
        self.assertEqual((landed.draft, landed.merger, landed.role), (False, 'lin', 'deliverable'))
        self.assertEqual([c.branch for c in changes if c.step == 'in-progress'], ['pushed'])
        self.assertEqual(
            errors,
            ['org/app@lost: comparison unread: cannot compare main...lost; '
             'scope=unplaced basis=unplaced'])
        self.assertFalse([call for call in run.calls if '/branches' in call])

    def test_workspaces_sharing_a_source_read_its_listings_once(self):
        run = FakeGh()
        source = gh.RepositoryBatch('org/app', run=run, scope='test')
        first, second = self.observe(run, source), self.observe(run, source)
        self.assertEqual(first, second)
        self.assertEqual([run.calls.count(kind) for kind in ('pulls', 'open', 'files', 'compare')],
                         [1, 1, 1, 1])
        self.assertEqual(sum('/activity' in call for call in run.calls), 2)  # two pages, once
        self.assertEqual(sum('/compare/' in call for call in run.calls), 1)

    def test_an_open_pull_carries_its_reviewers_checks_and_conflict(self):
        changes, _ = self.observe(FakeGh())
        states = {c.id: (c.requested_reviewers, c.checks, c.conflicted, c.review_decision,
                         c.updated_at.isoformat())
                  for c in changes if '#' in c.id}
        updated = '2026-12-10T10:00:00+00:00'
        self.assertEqual(states, {
            'org/app#1': (('owner',), 'FAILURE', True, 'REVIEW_REQUIRED', updated),
            'org/app#2': (None, None, None, None, updated)})
        asked, = [c for c in changes if c.id == 'org/app#1']
        self.assertEqual((asked.requested_teams, asked.reviewers_complete), (('core',), True))

    def test_review_state_is_unread_not_empty_when_the_open_listing_fails(self):
        changes, errors = self.observe(FakeGh(open_fails=True))
        draft, = [c for c in changes if c.id == 'org/app#1']
        self.assertEqual((draft.requested_reviewers, draft.checks, draft.conflicted,
                          draft.reviewers_complete), (None, None, None, False))
        self.assertTrue([e for e in errors if e.startswith('org/app: open review state unread: ')],
                        errors)

    def test_a_rest_row_keeps_the_teams_beside_the_people_asked(self):
        rows = [dict(pull(1, 'x'), requested_reviewers=[{'login': 'bob'}],
                     requested_teams=[{'slug': 'core'}]),
                pull(2, 'y')]
        changes, errors = observe(read_pages(rows))
        self.assertEqual(errors, [])
        self.assertEqual(
            {c.id: (c.requested_reviewers, c.requested_teams, c.reviewers_complete) for c in changes},
            {'org/app#1': (('bob',), ('core',), True), 'org/app#2': (None, (), False)})

    def test_later_callers_read_only_what_no_earlier_caller_asked_for(self):
        run = FakeGh()
        source = gh.RepositoryBatch('org/app', run=run, scope='test')
        source.files([1], 1)
        self.assertEqual(sorted(source.files([1, 2], 1)), [1, 2])
        self.assertEqual(run.calls.count('files'), 2)
        source.files([2, 1], 1)
        self.assertEqual(run.calls.count('files'), 2)

        unread, = source.compare([('main', 'new', False)])
        self.assertEqual(unread, {'ahead_by': 2, 'files': [], 'truncated': False})
        for _ in range(2):  # another workspace wants the files of the same comparison
            answer, = source.compare([('main', 'new', True)])
            self.assertEqual(answer, {'ahead_by': 2, 'files': [{'filename': 'src/new.py'}],
                                      'truncated': False})
        self.assertEqual(run.calls.count('compare'), 1)
        self.assertEqual(sum('/compare/' in call for call in run.calls), 1)


class FilesAreReadOnlyWhenTheyCanMatter(unittest.TestCase):
    """A repository of one role needs files only to name an unplaced pull request's project."""

    def test_placed_or_pure_deliverable_pull_requests_read_no_files(self):
        rows = [pull(1, 'x', merged='10:00'), pull(2, 'y')]
        placed = {('org/dev', 'h1'): 'task:alpha/A', ('org/dev', 'h2'): 'task:beta/X'}
        for repository, proofs in ((Repository('org/dev', role='control'), placed),
                                   (Repository('org/app'), {})):
            with self.subTest(role=repository.role):
                calls, pages = [], read_pages(rows)

                def read(path):
                    calls.append(path)
                    return pages(path)

                changes, errors = observe(read, repository=repository, proofs=proofs)
                self.assertEqual(errors, [])
                self.assertEqual({c.role for c in changes}, {repository.role})
                self.assertFalse([path for path in calls if '/files' in path])


class ScopedReviewChecks(unittest.TestCase):
    """Over REST each head's checks are a read of their own, spent only on what a zoom shows."""

    HEADS = {1: 'a' * 40, 2: 'b' * 40}

    def setUp(self):
        cache = TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        patched = mock.patch.dict(os.environ, {'XDG_CACHE_HOME': cache.name})
        patched.start()
        self.addCleanup(patched.stop)

    def read_checks(self, scope):
        rows = [dict(pull(number, f'b{number}'), head=dict(ref=f'b{number}', sha=sha),
                     requested_reviewers=[{'login': 'owner'}])
                for number, sha in self.HEADS.items()]
        checked = []

        def run(command, text=''):
            path = command[-1]
            if path == 'graphql':
                return subprocess.CompletedProcess(command, 4, '', 'refused')
            if '/pulls?state=' in path:
                body = rows
            elif '/activity' in path:
                body = []
            elif '/check-runs' in path:
                checked.append(path.split('/commits/')[1].split('/')[0])
                body = {'total_count': 1,
                        'check_runs': [{'status': 'completed', 'conclusion': 'success'}]}
            elif '/status?' in path:
                body = {'state': 'pending', 'total_count': 0, 'statuses': []}
            else:
                raise AssertionError(path)
            return subprocess.CompletedProcess(command, 0, f'HTTP/2.0 200\n\n{json.dumps(body)}', '')

        repository = Repository('org/app')
        changes, errors = repository_changes(
            repository, partial(gh.read, run=run, scope='test'), dates=tips, since=WINDOW.start,
            end=WINDOW.end, graph=graph(), zoom=scope,
            proofs={('org/app', self.HEADS[1]): 'task:alpha/A',
                    ('org/app', self.HEADS[2]): 'task:beta/X'})
        self.assertEqual(errors, [])
        return sorted(checked), {c.pr_number: c.checks for c in changes}

    def test_a_zoom_reads_no_checks_of_another_scope(self):
        for scope in ('lane:alpha', 'release:fixture', 'project:alpha', 'task:alpha/A'):
            with self.subTest(scope=scope):
                self.assertEqual(self.read_checks(scope),
                                 ([self.HEADS[1]], {1: 'SUCCESS', 2: None}))

    def test_the_workspace_reads_every_head(self):
        self.assertEqual(self.read_checks(None),
                         (sorted(self.HEADS.values()), {1: 'SUCCESS', 2: 'SUCCESS'}))


class RestReviewChecks(unittest.TestCase):
    """Over REST a head is green only when its check runs and its commit statuses say so."""

    def state(self, *, runs=('success',), status=None, total=None):
        def run(command, text=''):
            path = command[-1]
            if '/check-runs' in path:
                found = [{'status': 'completed' if value else 'queued', 'conclusion': value}
                         for value in runs]
                body = {'total_count': total or len(found), 'check_runs': found}
            elif '/status?' in path:
                if status == 'unreadable':
                    return subprocess.CompletedProcess(command, 1, 'HTTP/2.0 502\n\n{}', '')
                body = {'state': status or 'pending', 'total_count': int(bool(status))}
            else:
                raise AssertionError(path)
            return subprocess.CompletedProcess(command, 0, f'HTTP/2.0 200\n\n{json.dumps(body)}', '')

        source = gh.RepositoryBatch('org/app', run=run, scope='test')
        row = source._with_checks(dict(head={'sha': 'a' * 40},
                                       requested_reviewers=[{'login': 'owner'}]))
        return row.get('check_state')

    def test_a_failing_or_pending_legacy_status_outweighs_green_check_runs(self):
        with mock.patch.dict(os.environ, {'OTTO_GH_CACHE': '0'}):
            for given, expected in (
                    ({'status': 'failure'}, 'FAILURE'), ({'status': 'pending'}, 'PENDING'),
                    ({'status': 'success'}, 'SUCCESS'), ({}, 'SUCCESS'),
                    ({'runs': (), 'status': 'success'}, 'SUCCESS'),
                    ({'runs': ('failure',), 'status': 'success'}, 'FAILURE')):
                with self.subTest(given=given):
                    self.assertEqual(self.state(**given), expected)

    def test_what_was_not_read_whole_is_never_green(self):
        with mock.patch.dict(os.environ, {'OTTO_GH_CACHE': '0'}):
            for given in ({'status': 'unreadable'}, {'runs': ()},
                          {'status': 'success', 'total': 101}):
                with self.subTest(given=given):
                    self.assertIsNone(self.state(**given))


class ComparisonCompleteness(unittest.TestCase):
    """GitHub's REST comparison stops at 300 files; a mirror's lists every one."""

    APP = Repository('org/app', control=('dev/**',))

    def test_a_rest_comparison_of_300_files_is_truncated(self):
        def read(path):
            if '/compare/' in path:
                return {'ahead_by': 1, 'files': [{'filename': f'src/{n}.py'} for n in range(300)]}
            if '/branches?' in path:
                return [{'name': 'wide', 'commit': {'sha': 'w'}}]
            return []

        changes, errors = repository_changes(
            self.APP, read, dates=tips, since=WINDOW.start, end=WINDOW.end, graph=graph(), proofs={})
        self.assertEqual(changes, [])
        self.assertEqual(
            errors,
            ['org/app@wide: compare file list truncated at 300 files; not counted, '
             'scope=unplaced basis=unplaced'])


class MirroredBrokerHost(unittest.TestCase):
    """Where GraphQL is refused, git answers branches, comparisons and files."""

    APP = Repository('org/app', control=('dev/**',))

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        patched = mock.patch.dict(os.environ, {'XDG_CACHE_HOME': str(self.root / 'cache')})
        patched.start()
        self.addCleanup(patched.stop)
        self.remote = self.root / 'remote'
        self.remote.mkdir()
        _git(self.remote, 'init', '-q', '-b', 'main')
        self.base = self.commit('src/moved.py', 'product\n', at='01:00')
        self.heads = {
            'docs': self.branch('docs', lambda: self.commit('dev/only.md', 'record\n')),
            'move': self.branch('move', self.rename),
            'pushed': self.branch('pushed', lambda: self.commit('src/new.py', 'new\n')),
            'stale': self.branch('stale', lambda: self.commit('src/old.py', 'old\n', at='02:00')),
        }
        _git(self.remote, 'branch', 'landed', 'main')  # holds nothing main lacks
        for number, branch in ((1, 'docs'), (2, 'move')):
            _git(self.remote, 'update-ref', f'refs/pull/{number}/head', self.heads[branch])
        _git(self.remote, 'branch', '-D', 'docs', 'move')  # as after a merge

    def commit(self, path, text, *, at='10:30'):
        target = self.remote / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
        with mock.patch.dict(os.environ, {'GIT_COMMITTER_DATE': f'2026-12-10T{at}:00Z'}):
            _commit(self.remote, path)
        return _git(self.remote, 'rev-parse', 'HEAD')

    def rename(self):
        (self.remote / 'dev').mkdir(exist_ok=True)
        _git(self.remote, 'mv', 'src/moved.py', 'dev/moved.py')
        with mock.patch.dict(os.environ, {'GIT_COMMITTER_DATE': '2026-12-10T09:30:00Z'}):
            _commit(self.remote, 'move')
        return _git(self.remote, 'rev-parse', 'HEAD')

    def branch(self, name, write):
        _git(self.remote, 'checkout', '-q', '-b', name, self.base)
        sha = write()
        _git(self.remote, 'checkout', '-q', 'main')
        return sha

    def test_no_branch_comparison_or_file_list_is_read_over_rest(self):
        def row(number, branch, merged):
            return dict(number=number, head=dict(ref=branch, sha=self.heads[branch]),
                        base=dict(ref='main', sha=self.base), created_at='2026-12-10T09:10:00Z',
                        updated_at='2026-12-10T10:00:00Z', merged_at=merged, closed_at=merged,
                        merge_commit_sha=None)
        rows = [row(1, 'docs', None), row(2, 'move', '2026-12-10T10:00:00Z')]
        read = []

        def run(command, text=''):
            path = command[-1]
            if path == 'graphql':
                return subprocess.CompletedProcess(command, 4, '', 'refused')
            read.append(path)
            if '/activity' in path:  # a mirror records no pushes
                body = []
            elif '/pulls?state=' in path:
                body = rows[:1] if 'state=open' in path else rows
            else:
                raise AssertionError(path)
            return subprocess.CompletedProcess(command, 0, f'HTTP/2.0 200\n\n{json.dumps(body)}', '')

        def no_dates(repository, shas):
            raise AssertionError(shas)

        source = gh.RepositoryBatch('org/app', run=run, scope='test',
                                    mirror=GitMirror('org/app', remote=str(self.remote)))
        changes, errors = repository_changes(
            self.APP, partial(gh.read, run=run, scope='test'), dates=no_dates, since=WINDOW.start,
            end=WINDOW.end, graph=graph(), proofs={}, source=source)
        self.assertEqual(errors, [])
        self.assertEqual({(c.id, c.step): c.role for c in changes},
                         {('org/app#1', 'in-review'): 'control',
                          ('org/app#2', 'in-review'): 'deliverable',
                          ('org/app#2', 'live'): 'deliverable',
                          ('org/app:pushed', 'in-progress'): 'deliverable'})
        self.assertEqual(len(read), 1 + 1 + 1)  # the two pull request listings and the activity log

    def test_a_mirrored_comparison_of_300_files_is_complete(self):
        def write():
            (self.remote / 'src' / 'wide').mkdir()
            for number in range(301):
                (self.remote / 'src' / 'wide' / f'{number}.py').write_text('x\n', encoding='utf-8')
            with mock.patch.dict(os.environ, {'GIT_COMMITTER_DATE': '2026-12-10T10:30:00Z'}):
                _commit(self.remote, 'wide')
            return _git(self.remote, 'rev-parse', 'HEAD')

        head = self.branch('wide', write)
        source = gh.RepositoryBatch('org/app', run=lambda command, text='': subprocess.CompletedProcess(
            command, 4, '', 'refused'), scope='test', mirror=GitMirror('org/app', remote=str(self.remote)))
        answer, = source.compare([('main', head, True)])
        self.assertEqual((len(answer['files']), answer['truncated']), (301, False))

    def test_an_unreachable_repository_is_still_read_over_rest(self):
        run = BrokeredGh()
        source = gh.RepositoryBatch('org/app', run=run, scope='test',
                                    mirror=GitMirror('org/app', remote=str(self.root / 'absent')))
        changes, errors = repository_changes(
            self.APP, partial(gh.read, run=run, scope='test'),
            dates=partial(gh.commit_dates, run=run, scope='test'), since=WINDOW.start,
            end=WINDOW.end, graph=graph(), proofs={}, source=source)
        self.assertEqual(errors, [])
        self.assertEqual([c.branch for c in changes if c.step == 'in-progress'], ['pushed'])
        self.assertTrue([path for path in run.calls if '/activity' in path])


def oid(name):
    """A stable 40-hex commit id for a named commit of a fixture graph."""
    return hashlib.sha1(name.encode()).hexdigest()


def event(number, ref, before, after, kind='push', at='10:30'):
    """One activity record; ``None`` for ``before`` or ``after`` is an absent branch."""
    return ActivityRecord(str(number), 'org/app', ref, oid(before) if before else '0' * 40,
                          oid(after) if after else '0' * 40, kind, instant(f'2026-12-10T{at}:00Z'))


class Repo(RestSource):
    """A repository as a commit graph, its branch heads, pull rows and activity log.

    ``commits`` maps a name to its parents' names, parents first; ``files`` to the
    paths it changes. ``dated`` gives branch rows the commit date a mirror has.
    """

    def __init__(self, commits, events=(), *, refs=(), pulls=(), files=None, complete=True,
                 dated=False, name='org/app', listed=250):
        self.listed = listed  # how many of its oldest commits a comparison lists
        self.commits = {oid(key): [oid(p) for p in parents] for key, parents in commits.items()}
        self.files = {oid(key): paths for key, paths in (files or {}).items()}
        self.refs = {branch: oid(head) for branch, head in dict(refs).items()}
        self.log = ActivitySnapshot(tuple(events), complete)
        self.pull_rows, self.dated, self.compared = list(pulls), dated, []
        super().__init__(name, self.read)

    def activity(self, since, page_cap):
        return self.log

    def ancestors(self, sha):
        found, pending = set(), [sha]
        while pending:
            if (sha := pending.pop()) not in found:
                found.add(sha)
                pending.extend(self.commits[sha])
        return found

    def read(self, path):
        if '/git/commits/' in path:
            self.compared.append(path)
            sha = path.rsplit('/', 1)[1]
            return {'parents': [{'sha': p} for p in self.commits[sha]],
                    'committer': {'date': '2026-12-10T10:20:00Z'}}
        if '/compare/' in path:
            self.compared.append(path)
            base, head = (unquote(part) for part in path.split('/compare/')[1].split('...'))
            held = self.ancestors(self.refs.get(base, base))
            reached = self.ancestors(head)
            ahead = sorted(reached - held, key=lambda sha: len(self.ancestors(sha)))
            total, ahead = len(ahead), ahead[:self.listed]
            return {'ahead_by': total, 'total_commits': total, 'behind_by': len(held - reached),
                    'files': [{'filename': name} for sha in ahead
                              for name in self.files.get(sha, ['src/a.py'])],
                    'commits': [{'sha': sha, 'parents': [{'sha': p} for p in self.commits[sha]],
                                 'commit': {'committer': {'date': '2026-12-10T10:20:00Z'}}}
                                for sha in ahead]}
        if '/branches?' in path:
            return [{'name': branch, 'commit': {'sha': sha, **(
                {'date': '2026-12-10T10:20:00Z'} if self.dated else {})}}
                    for branch, sha in self.refs.items()]
        if 'state=open' in path:
            return [row for row in self.pull_rows if not row['closed_at']]
        if '/pulls?' in path:
            return self.pull_rows
        return []


TRAINS = parse_policy({
    'default': {'kind': 'release-train', 'pattern': 'release/*/main'},
    'projects': {'alpha': {'kind': 'release-train', 'release': 19, 'plan': 4},
                 'beta': {'kind': 'release-train', 'release': 19, 'plan': 5}}})
PLAN = 'release/19/plan-04'


def landings(source, *, repository=Repository('org/app'), inspections=None):
    """``(changes, joins, errors)`` of one read of ``source``."""
    joins = []
    changes, errors = repository_changes(
        repository, source.read, source=source, dates=tips, since=WINDOW.start, end=WINDOW.end,
        graph=graph(), proofs={}, policies=TRAINS, joins=joins, inspections=inspections)
    return changes, joins, errors


def pushed(changes):
    return [change for change in changes if change.landing == 'push']


class DirectLandings(unittest.TestCase):
    #: ``T`` is work on the trunk tip ``M0``.
    WORK = {'M0': [], 'T': ['M0']}

    def test_a_push_is_one_landing_on_the_card_whose_branch_held_it_first(self):
        source = Repo(self.WORK, [event(1, 'task/alpha/B', None, 'T', 'branch_creation', '10:00'),
                                  event(2, PLAN, 'M0', 'T')],
                      refs={'main': 'M0', PLAN: 'T', 'task/alpha/B': 'T'})
        changes, joins, errors = landings(source)
        self.assertEqual((joins, errors), ([], []))
        found, = changes  # the landed task branch is not also work in progress
        self.assertEqual(
            (found.id, found.step, found.scope, found.landing, found.branch, found.base,
             found.at.isoformat(), found.head_sha, found.role, found.pr_number),
            (f'org/app@{oid("T")[:12]}', 'accepted', 'task:alpha/B', 'push', 'task/alpha/B', PLAN,
             '2026-12-10T10:30:00+00:00', oid('T'), 'deliverable', None))

    def test_a_branch_cut_from_the_tip_after_the_push_names_no_card(self):
        source = Repo(self.WORK, [event(1, PLAN, 'M0', 'T', at='10:00'),
                                  event(2, 'task/alpha/B', None, 'T', 'branch_creation')],
                      refs={'main': 'M0', PLAN: 'T', 'task/alpha/B': 'T'})
        found, = pushed(landings(source)[0])
        self.assertEqual((found.scope, found.branch), ('project:alpha', ''))

    def test_two_cards_holding_the_commit_leave_it_unplaced(self):
        source = Repo(self.WORK, [event(1, 'task/alpha/A', None, 'T', 'branch_creation', '10:00'),
                                  event(2, 'task/alpha/B', None, 'T', 'branch_creation', '10:10'),
                                  event(3, PLAN, 'M0', 'T')], refs={'main': 'M0'})
        found, = landings(source)[0]
        self.assertEqual((found.scope, found.attribution_basis, found.candidates),
                         (None, 'unplaced', frozenset({'project:alpha'})))

    def test_only_a_forward_push_to_an_integration_branch_lands(self):
        source = Repo(self.WORK, [
            event(1, PLAN, 'M0', 'T', 'force_push'), event(2, PLAN, None, 'T', 'branch_creation'),
            event(3, PLAN, 'T', None, 'branch_deletion'), event(4, PLAN, 'M0', 'T', 'pr_merge'),
            event(5, PLAN, 'M0', 'T', 'merge_queue_merge'), event(6, PLAN, None, 'T'),
            event(7, 'main', 'T', None), event(8, 'feat/x', 'M0', 'T')])
        changes, joins, errors = landings(source)
        self.assertEqual((changes, joins, errors, source.compared), ([], [], [], []))

    def test_a_replayed_event_or_a_commit_the_branch_already_held_lands_once(self):
        push = event(1, PLAN, 'M0', 'T', at='10:00')
        source = Repo(self.WORK, [push, push, event(2, PLAN, 'T', 'M0', 'force_push', '10:10'),
                                  event(3, PLAN, 'M0', 'T')], refs={'main': 'M0'})
        found, = landings(source)[0]
        self.assertEqual(found.at.isoformat(), '2026-12-10T10:00:00+00:00')

    def test_a_pull_requests_own_commit_is_never_counted_again(self):
        row = dict(pull(1, 'task/alpha/B', PLAN, merged='10:30'), merge_commit_sha=oid('S'))
        row['head']['sha'] = oid('T')
        for after in ('S', 'T'):  # the squashed commit, and the head pushed to the base
            with self.subTest(after=after):
                source = Repo({**self.WORK, 'S': ['M0']}, [event(1, PLAN, 'M0', after)], pulls=[row])
                changes, joins, errors = landings(source)
                self.assertEqual((errors, joins, pushed(changes)), ([], [], []))
                self.assertEqual([c.id for c in changes if c.step == 'accepted'], ['org/app#1'])

    def test_a_later_promotion_carries_a_landing_to_the_trunk(self):
        upward = dict(pull(1, PLAN, 'release/19/main', merged='10:40'), merge_commit_sha=oid('U'))
        upward['head']['sha'] = oid('T')  # the pushed commit is also the promotion's head
        onward = pull(2, 'release/19/main', merged='11:00')
        source = Repo(self.WORK, [event(1, PLAN, 'M0', 'T')], refs={'main': 'M0'},
                      pulls=[onward, upward])
        changes, joins, errors = landings(source)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(j.id for j in joins), ['org/app#1', 'org/app#2'])
        self.assertEqual([(c.step, c.promoted) for c in changes], [('accepted', False), ('live', True)])
        self.assertEqual(output(changes)['output']['live'], [f'org/app@{oid("T")[:12]}'])

    def test_a_back_merge_from_the_trunk_is_a_join(self):
        commits = {'M0': [], 'M1': ['M0'], 'P': ['M0'], 'B': ['P', 'M1']}
        for label, events in (('trunk moved', [event(1, 'main', 'M0', 'M1', 'pr_merge', '10:00'),
                                               event(2, PLAN, 'P', 'B')]),
                              ('trunk still', [event(2, PLAN, 'P', 'B')])):
            with self.subTest(label):
                source = Repo(commits, events, refs={'main': 'M1', PLAN: 'B'})
                changes, joins, errors = landings(source)
                self.assertEqual((pushed(changes), errors), ([], []))
                self.assertEqual([(j.id, j.branch, j.base, j.scope) for j in joins],
                                 [(f'join:org/app@{oid("B")[:12]}:{PLAN}', 'main', PLAN,
                                   'project:alpha')])

    def test_a_branch_refreshed_to_the_trunk_is_a_join_not_the_fresh_branches_card(self):
        source = Repo({'M0': [], 'M1': ['M0']},
                      [event(1, 'task/alpha/B', None, 'M1', 'branch_creation', '10:00'),
                       event(2, PLAN, 'M0', 'M1')],
                      refs={'main': 'M1', PLAN: 'M1', 'task/alpha/B': 'M1'})
        changes, joins, errors = landings(source)
        self.assertEqual((pushed(changes), errors), ([], []))
        self.assertEqual([(j.branch, j.base) for j in joins], [('main', PLAN)])

    def test_a_branch_far_ahead_of_the_trunk_is_still_judged_by_its_tips_parents(self):
        # ``P1``..``P3`` are unpromoted work, so the comparison stops short of the tip.
        commits = {'M0': [], 'M1': ['M0'], 'P1': ['M0'], 'P2': ['P1'], 'P3': ['P2']}
        for label, parents, landed in (('work', ['P3'], 1), ('back-merge', ['P3', 'M1'], 0)):
            with self.subTest(label):
                source = Repo({**commits, 'B': parents}, [event(1, PLAN, 'P3', 'B')],
                              refs={'main': 'M1'}, listed=2)
                changes, joins, errors = landings(source)
                self.assertEqual(errors, [])
                self.assertEqual((len(pushed(changes)), len(joins)), (landed, 1 - landed))

    def test_a_merge_of_work_into_the_branch_is_a_landing(self):
        source = Repo({'M0': [], 'P': ['M0'], 'W': ['M0'], 'B': ['P', 'W']}, [event(1, PLAN, 'P', 'B')],
                      refs={'main': 'M0'})
        changes, joins, errors = landings(source)
        self.assertEqual((joins, errors), ([], []))
        self.assertEqual([c.head_sha for c in pushed(changes)], [oid('B')])

    def test_a_tip_with_no_activity_log_is_disclosed_and_never_counted(self):
        source = Repo(self.WORK, refs={PLAN: 'T'}, complete=False, dated=True)
        changes, joins, errors = landings(source)
        self.assertEqual((pushed(changes), joins), ([], []))
        self.assertEqual(errors, [f'org/app:{PLAN}: moved with no activity log; direct pushes unread'])

    def test_a_cut_log_counts_what_it_holds_as_a_lower_bound(self):
        source = Repo(self.WORK, [event(1, PLAN, 'M0', 'T')], refs={'main': 'M0'}, complete=False)
        changes, _, errors = landings(source)
        self.assertEqual(len(pushed(changes)), 1)
        self.assertEqual(errors, ['org/app: activity log incomplete; direct pushes are a lower bound'])

    def chain(self, length, name='org/app'):
        """``length`` pushes to the trunk, one commit each."""
        commits = {f'C{n}': [f'C{n - 1}'] if n else [] for n in range(length + 1)}
        return Repo(commits, [event(n, 'main', f'C{n - 1}', f'C{n}') for n in range(1, length + 1)],
                    name=name)

    def test_one_read_compares_at_most_ten_commits_across_its_repositories(self):
        alone = self.chain(12)
        changes, _, errors = landings(alone)
        self.assertEqual((len(pushed(changes)), len(alone.compared)), (10, 10))
        self.assertTrue(errors[0].startswith('org/app: 2 direct pushes not inspected'), errors)

        shared = Inspections()
        first, second = self.chain(7), self.chain(7, 'org/lib')
        found = [pushed(landings(source, repository=Repository(source.repository),
                                 inspections=shared)[0]) for source in (first, second)]
        self.assertEqual([len(rows) for rows in found], [7, 3])
        self.assertEqual(len(first.compared) + len(second.compared), 10)

    def test_a_task_branch_that_left_the_commit_before_the_push_names_no_card(self):
        commits = {**self.WORK, 'U': ['M0']}
        card = 'task/alpha/B'
        created = event(1, card, None, 'T', 'branch_creation', '10:00')
        for label, moves in (
                ('moved on', [event(2, card, 'T', 'U', at='10:10')]),
                ('reset', [event(2, card, 'T', 'M0', 'force_push', '10:10')]),
                ('moved and back', [event(2, card, 'T', 'U', at='10:10'),
                                    event(3, card, 'U', 'T', 'force_push', '10:20')]),
                ('deleted and recreated', [event(2, card, 'T', None, 'branch_deletion', '10:10'),
                                           event(3, card, None, 'T', 'branch_creation', '10:20')]),
                ('a move is missing', [event(2, card, 'U', 'T', at='10:10')])):
            with self.subTest(label):
                source = Repo(commits, [created, *moves, event(9, PLAN, 'M0', 'T')], refs={'main': 'M0'})
                found, = pushed(landings(source)[0])
                self.assertEqual((found.scope, found.branch), ('project:alpha', ''))
        with self.subTest('moved on only after the push'):
            source = Repo(commits, [created, event(2, PLAN, 'M0', 'T', at='10:10'),
                                    event(3, card, 'T', 'U')], refs={'main': 'M0'})
            found, = pushed(landings(source)[0])
            self.assertEqual((found.scope, found.branch), ('task:alpha/B', card))

    def test_a_push_that_does_not_advance_its_branch_lands_nothing(self):
        commits = {'M0': [], 'P': ['M0'], 'W': ['M0']}
        for ref, before, after in ((PLAN, 'P', 'W'), ('main', 'P', 'M0')):
            with self.subTest(ref=ref):
                source = Repo(commits, [event(1, ref, before, after)], refs={'main': 'M0', ref: after})
                changes, joins, errors = landings(source)
                self.assertEqual((pushed(changes), joins), ([], []))
                self.assertEqual(errors, [f'org/app:{ref}: push {oid(after)[:12]} does not advance '
                                          f'{oid(before)[:12]}; not counted'])

    def test_a_commit_already_known_does_not_vouch_for_a_divergent_destination(self):
        # ``T`` is the plan's or the trunk's; its sibling ``P`` was never part of it.
        refused = lambda ref: [f'org/app:{ref}: push {oid("T")[:12]} does not advance '  # noqa: E731
                               f'{oid("P")[:12]}; not counted']
        siblings = {'M0': [], 'P': ['M0'], 'T': ['M0']}
        for ref in ('main', 'release/19/main'):
            with self.subTest('an integration branch held it', ref=ref):
                source = Repo(siblings, [event(1, PLAN, 'M0', 'T', at='10:00'),
                                         event(2, ref, 'P', 'T', at='10:10')],
                              refs={'main': 'M0', PLAN: 'T', ref: 'T'})
                changes, joins, errors = landings(source)
                self.assertEqual((joins, errors), ([], refused(ref)))
                self.assertEqual([(c.step, c.promoted) for c in changes], [('accepted', False)])
        with self.subTest('only the trunk\'s history holds it'):
            source = Repo({**siblings, 'M1': ['T']}, [event(1, 'release/19/main', 'P', 'T')],
                          refs={'main': 'M1', 'release/19/main': 'T'})
            changes, joins, errors = landings(source)
            self.assertEqual((changes, joins, errors), ([], [], refused('release/19/main')))

    def test_a_mixed_repository_classifies_the_push_by_its_own_paths(self):
        app = Repository('org/app', control=('dev/**',))
        for paths, role in ((['dev/plan.md'], 'control'), (['dev/plan.md', 'src/a.py'], 'deliverable')):
            with self.subTest(paths=paths):
                # The trunk moved apart, so only the push's own range may decide the role.
                source = Repo({'M0': [], 'P': ['M0'], 'T': ['P']}, [event(1, PLAN, 'P', 'T')],
                              refs={'main': 'M0'}, files={'P': ['src/earlier.py'], 'T': paths})
                changes, _, errors = landings(source, repository=app)
                self.assertEqual(errors, [])
                self.assertEqual([c.role for c in pushed(changes)], [role])


class HistoricalDirectLandings(unittest.TestCase):
    """A read of a past instant answers as the live read did then."""

    COMMITS = {'M0': [], 'T': ['M0'], 'U': ['T']}
    EVENTS = [event(1, 'task/alpha/B', None, 'T', 'branch_creation', '10:00'),
              event(2, PLAN, 'M0', 'T')]

    def test_movement_after_the_instant_changes_nothing_about_it(self):
        opened = pull(7, 'task/alpha/B', PLAN)
        opened['head']['sha'] = oid('T')
        live = Repo(self.COMMITS, self.EVENTS, refs={'main': 'M0', PLAN: 'T'}, pulls=[opened])
        # Since then the task branch moved, the trunk and the plan took more, and the pull merged.
        merged = dict(pull(7, 'task/alpha/B', PLAN, merged='13:30'), head=opened['head'])
        later = [event(3, 'task/alpha/B', 'T', 'U', at='13:00'), event(4, 'main', 'M0', 'T', at='13:00'),
                 event(5, PLAN, 'T', 'U', at='13:10')]
        past = Repo(self.COMMITS, self.EVENTS + later, refs={'main': 'T', PLAN: 'U'}, pulls=[merged])
        then, _, errors = landings(live)
        self.assertEqual(errors, [])
        now, _, errors = landings(past)
        self.assertEqual(errors, [])
        self.assertEqual(pushed(now), pushed(then))
        self.assertEqual([(c.scope, c.step) for c in pushed(then)], [('task:alpha/B', 'accepted')])

    def test_a_past_instant_without_an_activity_log_is_disclosed_over_undated_listings(self):
        changes, errors = repository_changes(
            Repository('org/app'), read_pages(branches=[(PLAN, 'x')]), dates=tips,
            since=WINDOW.start, end=WINDOW.end, graph=graph(), proofs={}, policies=TRAINS,
            historical=True)
        self.assertEqual((changes, errors),
                         ([], ['org/app: no activity log for this instant; direct pushes unread']))

    def test_a_wrapping_reader_borrows_the_wrapped_readers_activity_log(self):
        source = Repo({'M0': [], 'T': ['M0']}, [event(1, PLAN, 'M0', 'T')], refs={'main': 'M0'})

        def reader(path):
            return source.read(path)

        reader.batched = lambda repository, read: source
        seen = []

        @wraps(reader)
        def recorded(path):
            seen.append(path)
            return reader(path)

        changes, errors = repository_changes(
            Repository('org/app'), recorded, dates=tips, since=WINDOW.start, end=WINDOW.end,
            graph=graph(), proofs={}, policies=TRAINS, historical=True)
        self.assertEqual(errors, [])
        self.assertEqual([c.head_sha for c in pushed(changes)], [oid('T')])
        # The wrapper still sees the comparisons it wraps the reader to see.
        self.assertTrue([path for path in seen if '/compare/' in path])


class PullHead(unittest.TestCase):
    def test_a_pull_change_carries_its_head_and_the_commit_time_where_read(self):
        opened = dict(pull(1, 'x'), head_committed_at='2026-12-10T08:00:00Z')
        changes, errors = observe(read_pages([opened, pull(2, 'y', merged='10:00')]))
        self.assertEqual(errors, [])
        self.assertEqual(
            {(c.id, c.step): (c.head_sha, c.head_committed_at and c.head_committed_at.isoformat())
             for c in changes},
            {('org/app#1', 'in-review'): ('h1', '2026-12-10T08:00:00+00:00'),
             ('org/app#2', 'in-review'): ('h2', None),
             ('org/app#2', 'live'): ('h2', None)})


if __name__ == '__main__':
    unittest.main()
