"""UP-5: one live pulse read over declared repositories, at every zoom level.

The declarations under ``[[repos]]`` decide what counts as product output: a
``control`` repository never advances the deliverable lifecycle, a workspace that
declares no deliverable source reads ``UNKNOWN`` rather than a fabricated verdict,
and the same read renders at initiative, release, lane, project and card zoom.
"""
import io
import json
from contextlib import redirect_stdout
from dataclasses import fields
from datetime import timedelta
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from otto import cli
from otto.config import load_workspace
from otto.pulse import render_pulse
from otto.pulse_events import OPTIONAL_DOCUMENT_KEYS, PulseV2
from otto.repos import Repository
from otto.surfaces import Change, RestSource, classify
from test_config import MINIMAL
from test_dispatch_views import WINDOW
from test_pulse import pulse, read_report as read_pulse, state, world
from test_pulse_events import END, Reader, ago, fixture, stamp


class MultiRepoDeclarationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def load(self, declarations):
        (self.root / 'otto.toml').write_text(
            MINIMAL.replace('[workspace]', declarations + '\n[workspace]'))
        return load_workspace(self.root)

    def test_a_declared_control_repository_never_advances_output(self):
        workspace = self.load('repos = [{ref="org/app"}, {ref="org/plan", role="control"}]')

        def read(path):
            if '/branches?' in path:
                return []
            if 'org/plan' in path:
                return [dict(number=1, head=dict(ref='plan-1', sha='p1'), base=dict(ref='main'),
                             created_at='2026-12-10T10:00:00Z', merged_at='2026-12-10T10:30:00Z')]
            return [dict(number=7, head=dict(ref='app-7', sha='a7'), base=dict(ref='main'),
                         created_at='2026-12-10T10:00:00Z', merged_at='2026-12-10T10:30:00Z')]

        report = read_pulse(workspace, read=read, at=WINDOW.end, window='3h')
        self.assertIn('org/app#7', report['output']['live'])
        self.assertNotIn('org/plan#1',
                         [change for step in report['output'].values() for change in step])
        self.assertEqual(report['effort']['control_accepted'], 1)

    def test_an_unknown_scope_is_refused_before_anything_is_read(self):
        workspace = self.load('repos = [{ref="org/app"}]')

        def read(path):
            raise AssertionError(f'read spent on an unknown scope: {path}')

        with self.assertRaises(ValueError) as caught:
            read_pulse(workspace, read=read, scope='lane:nope', at=WINDOW.end, window='3h')
        self.assertEqual(str(caught.exception), 'unknown scope lane:nope')

    def test_a_source_without_an_activity_log_never_claims_to_have_read_it(self):
        snapshot = RestSource('org/app', lambda path: []).activity(WINDOW.start, 1)
        self.assertEqual((snapshot.records, snapshot.complete), ((), False))

    def test_control_role_wins_even_when_its_paths_look_like_product(self):
        repo = Repository('org/plan', role='control', control=())
        self.assertEqual(classify(repo, ['src/feature.py', 'dev/plan.md']), 'control')

    def test_a_workspace_with_no_deliverable_source_reads_unknown(self):
        report = read_pulse(self.load(''), at=WINDOW.end, window='3h')
        self.assertEqual(report['verdict'], 'UNKNOWN')
        self.assertFalse(report['coverage']['flow'])
        self.assertIn('no deliverable source declared', report['coverage']['errors'])

    def test_plain_read_has_no_changed_alert_but_an_explicit_at_diff_does(self):
        (self.root / 'film.md').write_text(
            '# Film\n\n**Status:** published\n\n**Updated:** 2026-12-10T08:00:00Z\n')
        workspace = self.load('''[kinds.film]
name = "films"
files = ["film.md"]
[[surfaces]]
kind = "film"
steps = { published = "live" }
''')
        env = dict(os.environ, GIT_COMMITTER_DATE='2026-12-10T08:00:00Z')
        for args in (('init', '-q'), ('add', '-A'),
                     ('-c', 'user.name=F', '-c', 'user.email=f@example.invalid', 'commit', '-qm', 'x')):
            subprocess.run(['git', *args], cwd=self.root, env=env, check=True, capture_output=True)
        plain = read_pulse(workspace, window='3h', at=None)
        self.assertNotIn('Changed', [alert['name'] for alert in plain['alerts']])
        compared = read_pulse(workspace, window='3h', at=WINDOW.end)
        self.assertIn('Changed', [alert['name'] for alert in compared['alerts']])


class ZoomLevelTests(unittest.TestCase):
    def test_one_read_renders_at_all_five_zooms_and_rolls_up(self):
        tasks = [f'task:alpha/{letter}' for letter in 'ABC']
        snap = world(*(state(task, ready='READY') for task in tasks))
        scopes = ('workspace:w', 'release:r', 'lane:a', 'project:alpha', tasks[0])
        for scope in scopes:
            with self.subTest(scope=scope):
                report = pulse(snap, scope=scope)
                self.assertEqual(report['scope'], scope)
                self.assertIn(report['verdict'], (
                    'JAMMED', 'MOVING', 'GATED', 'DRY', 'DARK', 'SPINNING', 'QUIET', 'UNKNOWN'))
                self.assertEqual(set(report['output']),
                                 {'in_progress', 'in_review', 'accepted', 'live', 'unattributed'})
        self.assertEqual([child['scope'] for child in pulse(snap)['children']],
                         ['release:r'])
        self.assertEqual({child['scope'] for child in pulse(snap, scope='release:r')['children']},
                         {'lane:a', 'lane:b'})
        self.assertEqual(pulse(snap, scope='lane:a')['children'][0]['scope'], 'project:alpha')

    def test_the_human_render_discloses_unattributed_output(self):
        snap = world(state('task:alpha/A'))
        change = Change('org/app:new', 'in-progress', WINDOW.start, scope=None)
        report = pulse(snap, changes=[change])
        self.assertEqual(report['output']['unattributed'], ['org/app:new'])
        self.assertIn('(1 unattributed)', render_pulse(report))

    def test_a_closed_pull_request_is_neither_output_nor_standing_review(self):
        snap = world(state('task:alpha/A'))
        closed = Change('app#2', 'in-review', WINDOW.start, 'task:alpha/A',
                        closed_at=WINDOW.start + timedelta(hours=1))
        report = pulse(snap, changes=[Change('app#1', 'in-review', WINDOW.start, 'task:alpha/A'),
                                      closed])
        self.assertEqual(report['output']['in_review'], ['app#1'])
        self.assertEqual(report['output']['unattributed'], [])
        self.assertEqual([row['id'] for row in report['reviews']], ['app#1'])

    def test_a_wide_window_bounds_coverage_errors_and_reviews(self):
        snap = world(state('task:alpha/A'))
        report = pulse(snap, errors=[f'repo {index}: offline' for index in range(40)],
                       changes=[Change(f'app#{index}', 'in-review', WINDOW.start, 'task:alpha/A')
                                for index in range(9)])
        text = render_pulse(report)
        self.assertIn('Partial coverage: repo 0: offline; repo 1: offline; repo 2: offline '
                      '(+37 more)', text)
        self.assertIn('+4 more in review', text)
        self.assertEqual(sum(1 for line in text.splitlines() if 'accept or return' in line), 5)

    def test_a_wide_changed_diff_is_bounded_in_the_human_render(self):
        tasks = [f'task:alpha/{letter}' for letter in 'ABCDEF']
        snap = world(*(state(task) for task in tasks))
        before = pulse(snap, waits=[(task, f'gap:{index}') for index, task in enumerate(tasks)])
        self.assertEqual(len(before['roots']), 6)
        after = pulse(snap, waits=[(tasks[0], 'gap:keep')], previous=before)
        changed = next(alert for alert in after['alerts'] if alert['name'] == 'Changed')
        self.assertEqual(len(changed['cleared']), 6)
        text = render_pulse(after)
        self.assertIn('cleared=6 [gap:', text)
        self.assertIn('+2 more]', text)
        self.assertNotIn('gap:5', text)


class PulseJsonSchemaTests(unittest.TestCase):
    def test_the_json_document_exposes_the_one_schema_and_window(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'otto.toml').write_text(MINIMAL + '''
[kinds.project]
name = "projects"
files = ["*.md"]
[[surfaces]]
kind = "project"
steps = { approved = "accepted" }
''')
            (root / 'first.md').write_text(
                '# First\n\n**Status:** approved\n**Updated:** 2026-12-10T10:00:00Z\n')
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.main(['--root', str(root), 'pulse', 'project:first', '--window', '3h',
                                 '--at', WINDOW.end.isoformat(), '--json'])
            self.assertEqual(code, 0)
            report = json.loads(out.getvalue())
        self.assertEqual(report['schema'], 'otto.pulse/2')
        # Optional keys are emitted only when they say something, so a read with
        # nothing new to say is the document older readers already know.
        self.assertEqual(set(report), {'schema', *(field.name for field in fields(PulseV2))}
                         - set(OPTIONAL_DOCUMENT_KEYS))
        self.assertFalse({'flow', 'bottleneck_ids'} & set(report['summary']))
        self.assertNotIn('merged_direct', report['summary']['windows'][0])
        self.assertEqual((report['scope'], report['windows']), ('project:first', ['3h']))
        self.assertEqual(report['summary']['windows'][0]['merged_product'], 1)


if __name__ == '__main__':
    unittest.main()


class StaleReviewConflicts(unittest.TestCase):
    """A listing never says whether an old review conflicts; the live read asks for it."""

    OLD = dict(number=50, title='old', head={'ref': 'task/a/A-2', 'sha': 'f' * 40}, base={'ref': 'main'},
               created_at=stamp(ago(30)), updated_at=stamp(ago(30)), user={'login': 'dev'}, draft=False,
               html_url='https://github.com/org/app/pull/50')

    class Source:
        def __init__(self, word):
            self.word, self.asked = word, []

        def merge_states(self, numbers):
            self.asked.append(list(numbers))
            return {number: {'merge_state': self.word} for number in numbers}

    def read(self, source, *, at=None):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            with mock.patch('otto.pulse.repository_source', return_value=source):
                return cli._read_pulse(load_workspace(root), windows=('24h',), at=at,
                                       read=Reader(pulls=[self.OLD]), dates=lambda repo, shas: {},
                                       end=END)

    def review_state(self, source, **kwargs):
        rows = [row for row in self.read(source, **kwargs).open_prs if row['id'] == 'org/app#50']
        return rows[0]['review_state'] if rows else None

    def test_a_conflict_the_read_found_reaches_the_open_review(self):
        source = self.Source('conflicting')
        self.assertEqual(self.review_state(source), 'conflicts')
        self.assertEqual(source.asked, [[50]])

    def test_an_unknown_answer_never_reads_as_a_conflict_or_as_clean(self):
        self.assertNotEqual(self.review_state(self.Source('unknown')), 'conflicts')

    def test_a_past_instant_asks_nothing_of_today(self):
        source = self.Source('conflicting')
        self.assertNotEqual(self.review_state(source, at=END.isoformat()), 'conflicts')
        self.assertEqual(source.asked, [])
