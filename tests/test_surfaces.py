"""Output evidence: records, PRs and push-only work all use change identity."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from otto.config import load_workspace
from otto.ids import LocatedError
from otto.policies import BranchPolicy, BranchPolicySet
from otto.cli import _read_pulse as read_pulse
from otto.pulse import build_pulse
from otto.repos import Repository
from otto.surfaces import PAGE_CAP, classify, repository_changes
from test_config import MINIMAL
from test_dispatch_views import WINDOW, graph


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
        return read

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
        changes, errors = repository_changes(Repository('org/app'), read, since=WINDOW.start,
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
        self.assertEqual(report['verdict'], 'MOVING')
        self.assertFalse(report['coverage']['complete'])
        self.assertEqual(report['output']['in_review'], ['org/good#7'])
        earlier = read_pulse(workspace, read=read, at=WINDOW.start, window='3h')
        self.assertEqual(earlier['verdict'], 'UNKNOWN')
        self.assertEqual(earlier['output']['in_review'], [])
