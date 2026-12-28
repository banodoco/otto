"""Release and card zooms read what the branches name, not only lane membership."""
import unittest

from otto.dispatch_types import ScopeGraph
from otto.policies import parse_policy
from otto.pulse import build_pulse
from otto.repos import Repository
from otto.surfaces import repository_changes
from test_dispatch_views import WINDOW
from test_surfaces import pull, read_pages, tips

# One lane spans Releases 18 and 19: project 55 is in 19, project 32 only in 18.
GRAPH = ScopeGraph('workspace:w',
                   {'release:18': ['lane:gen'], 'release:19': ['lane:gen']},
                   {'lane:gen': ['project:55', 'project:32']},
                   {'project:55': ['task:55/LS-20', 'task:55/LS-20.1'], 'project:32': ['task:32/A']},
                   release_projects={'release:18': ['project:32'], 'release:19': ['project:55']})
POLICIES = parse_policy({
    'default': {'kind': 'release-train', 'pattern': 'release/*/main'},
    'projects': {n: {'kind': 'release-train', 'pattern': f'release/*/plan-{n}'} for n in ('55', '32')},
    'integration': ['cand/*'],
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

    def test_a_declared_integration_base_accepts_merges_for_no_project(self):
        changes = observe([pull(1, 'codex/fix', base='cand/darwin', merged='10:00')])
        report = zoom(changes, None)
        self.assertEqual(report['output']['accepted'], ['org/app#1'])
        self.assertEqual(report['output']['unattributed'], ['org/app#1'])
        self.assertTrue(zoom(changes, 'project:55')['coverage']['attribution'])


if __name__ == '__main__':
    unittest.main()
