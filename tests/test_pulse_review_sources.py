"""Production source adapter against the sanitized Hub Chat recovery."""
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from otto.packs.boards.boards import BoardMessage, format_message
from otto.pulse_events import _Post
from otto.pulse_review_sources import collect_sources
from otto.pulse_reviews import ReviewActor, ReviewResponse, reconcile_reviews
from otto.surfaces import instant

CASE = json.loads((Path(__file__).parent / 'fixtures/pulse_recovery/hub_chat.json').read_text())
NOW = '2026-12-29T04:00:00Z'
RUN = 'test-run'
OWNER = CASE['owner_role']
TARGET = CASE['after_membership_repair']['outstanding_instruction']['target']
SCOPE = CASE['project']
INSTRUCTION = 'https://github.com/acme/otto/issues/590#issuecomment-1'

CONFIG = f'''workspace = "otto"
[bindings.{OWNER}]
scope = "{CASE['lane']}"
run = "{RUN}"
[bindings.lead]
scope = "workspace:otto"
run = "{RUN}"
board = "acme/otto#174"
session = "lead-session"
trusted = ["lead-user"]
[[instructions]]
run = "{RUN}"
condition = "implementation"
scope = "{SCOPE}"
target = "{TARGET}"
outcome = "implementation-started"
assignment = "{OWNER}"
role = "{OWNER}"
authority = "{INSTRUCTION}"
instruction = "{INSTRUCTION}"
issued_at = "2026-12-29T00:50:00Z"
action = "start the authorized implementation"
success_test = "substantive implementation"
future_work = true
proof_repo = "acme/otto"
implementation_paths = ["otto/runtime/"]
implementation_authors = ["worker[bot]"]
hold_board = "acme/otto#174"
hold_roles = ["lead"]
hold_authors = ["lead-user"]
'''


def reader(kind='implementation', *, changed=False):
    sha = 'a' * 40
    count = 0
    def read(path):
        nonlocal count
        if path.endswith('/pulls/1154'):
            count += 1
            return {'user': {'login': 'worker[bot]'}, 'created_at': '2026-12-29T01:00:00Z',
                    'body': f'HC-4c.1 per {INSTRUCTION}',
                    'head': {'sha': 'b' * 40 if changed and count > 1 else sha,
                             'repo': {'full_name': 'acme/otto'}}, 'base': {'sha': 'c' * 40}}
        if '/commits?' in path:
            return [{'sha': sha, 'author': None,
                     'commit': {'author': {'date': '2026-12-29T01:01:00Z'}}}]
        if '/files?' in path:
            return [{'filename': 'otto/runtime/chat.py' if kind == 'implementation' else 'dev/tasks.md',
                     'status': 'modified', 'additions': 3, 'patch': '@@\n+implementation'}]
        raise ValueError(path)
    return read


class SourcesTest(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        Path(self.tmp.name, 'pulse-reviews.toml').write_text(CONFIG)
        self.workspace = SimpleNamespace(root=Path(self.tmp.name))
        self.document = {'workspace': CASE['workspace'], 'scope': 'workspace:otto',
                         'generated_at': NOW, 'concerns': [], 'accountability': {},
                         'accountability_evidence': {}}
        self.assignments = {OWNER: OWNER, '': 'lead'}

    def collect(self, **kw):
        args = dict(run=RUN, assignments=self.assignments, records=[], posts=[], responses=[])
        args.update(kw)
        return collect_sources(self.workspace, self.document, **args)

    def test_instruction_survives_membership_repair_and_only_code_proves_start(self):
        self.document['concerns'] = [{'id': 'ownership:' + SCOPE, 'scope': SCOPE,
                                     'reason': 'lane omits project', 'owner': OWNER,
                                     'action': 'repair placement', 'refs': ['plan.md']}]
        specs, evidence, _, _ = self.collect()
        placement = next(s for s in specs if s.condition == 'ownership')
        start = next(s for s in specs if s.condition == 'implementation')
        receipt = {'binding': {'workspace': CASE['workspace'], 'run': RUN},
                   'receipt': {'at': NOW, 'items': [{'spec': asdict(placement), 'id': placement.id,
                                                      'occurrence': '1', 'revision': 'v1'}]}}
        self.document['concerns'] = []
        self.document['accountability'] = {SCOPE: 'unknown'}
        self.document['accountability_evidence'] = {SCOPE: {'owner': OWNER, 'refs': ['plan.md'],
                                                            'reason': 'Task starts are unread'}}
        graph = SimpleNamespace(lane_projects={CASE['lane']: [SCOPE]})
        with patch('otto.pulse_review_sources.workspace_scope_graph', return_value=(graph, {}, ())):
            specs, evidence, _, custody = self.collect(records=[receipt])
        self.assertIn(placement, specs)
        self.assertIn(start, specs)
        self.assertEqual([(e.target, e.met) for e in evidence], [(placement.target, True)])
        self.assertFalse(custody)
        self.document['open_prs'] = [{'id': 'acme/otto#1154', 'scope': TARGET}]
        for kind, changed, expected in [('records', False, False), ('implementation', True, False),
                                        ('implementation', False, True)]:
            with self.subTest(kind=kind, changed=changed):
                _, evidence, _, _ = self.collect(read=reader(kind, changed=changed))
                self.assertEqual(any(e.target == TARGET and e.met for e in evidence), expected)
        self.document['open_prs'][0]['scope'] = 'task:unrelated/HC-4c.1'
        self.assertFalse(self.collect(read=reader())[1])

    def test_exact_independent_bounded_hold_and_late_release(self):
        specs, _, _, _ = self.collect()
        spec = next(s for s in specs if s.condition == 'implementation')
        actor = ReviewActor(CASE['workspace'], RUN, OWNER, OWNER, SCOPE, 'session', 1, 'slot')
        proof = 'https://github.com/acme/otto/issues/174#issuecomment-42'
        answer = ReviewResponse(actor, spec.id, '1', 'v1', 'explained', '2026-12-29T01:10:00Z',
                                proof=proof, because='lease conflict', recheck='2026-12-29T03:00:00Z')
        fact = dict(instruction=INSTRUCTION, scope=SCOPE, target=TARGET, outcome=spec.outcome,
                    status='held', reason='lease conflict', next_actor='dispatcher',
                    recheck='2026-12-29T03:00:00Z')
        def post(data, when, url=proof, edited=False):
            body = format_message(BoardMessage(RUN, 'msg', 'lead', OWNER, 'STATUS', None,
                                  'pulse-review-hold-v1: ' + json.dumps(data),
                                  from_session='lead-session', to_session='owner-session'))
            return _Post('acme/otto#174', 42, url, instant(when), 'lead', OWNER, 'STATUS', '',
                         'msg', '', body, 'lead-user', edited, RUN, False)
        hold = post(fact, '2026-12-29T01:00:00Z')
        _, _, holds, _ = self.collect(posts=[hold], responses=[answer])
        self.assertEqual(len(holds), 1)
        self.assertTrue(holds[0].verified)
        finding, = reconcile_reviews([spec], [], now='2026-12-29T02:00:00Z', holds=holds)
        self.assertEqual(finding.state, 'unknown')
        self.assertIsNotNone(finding.hold)
        self.assertFalse(finding.dispatch_ready)
        lift = post(dict(fact, status='lifted'), '2026-12-29T02:15:00Z', proof + '-lift')
        _, _, holds, _ = self.collect(posts=[hold, lift], responses=[answer])
        finding, = reconcile_reviews([spec], [], now='2026-12-29T02:30:00Z', holds=holds)
        self.assertIsNone(finding.hold)
        self.assertFalse(self.collect(posts=[post(fact, '2026-12-29T01:00:00Z', edited=True)],
                                      responses=[answer])[2])
        self.assertFalse(self.collect(posts=[post(dict(fact, target='task:other/X'),
                                                   '2026-12-29T01:00:00Z')], responses=[answer])[2])

    def test_instruction_other_run_and_reassignment_fail_closed(self):
        path = Path(self.tmp.name, 'pulse-reviews.toml')
        path.write_text(CONFIG + '''
[[instructions]]
run = "other-run"
condition = "implementation"
scope = "project:other"
target = "task:other/X"
outcome = "implementation-started"
assignment = "other"
role = "other"
authority = "owner"
instruction = "ruling"
issued_at = "2026-12-29T00:50:00Z"
success_test = "code"
''')
        specs, _, _, _ = self.collect()
        self.assertEqual(len([s for s in specs if s.instruction]), 1)
        self.document['open_prs'] = [{'id': 'acme/otto#1154', 'scope': TARGET}]
        specs, evidence, _, _ = self.collect(assignments={OWNER: 'replacement'}, read=reader())
        self.assertTrue(any(s.target == TARGET for s in specs))
        self.assertFalse(any(e.target == TARGET and e.met for e in evidence))

    def test_wrong_repository_missing_files_and_service_errors_cannot_prove_work(self):
        self.document['open_prs'] = [{'id': 'acme/otto#1154', 'scope': TARGET}]
        for variant in ('wrong_repo', 'missing_files', 'old_commit', 'comment_only', 'error'):
            base = reader()
            def read(path, variant=variant):
                if variant == 'error':
                    raise ValueError('incomplete read')
                data = base(path)
                if variant == 'wrong_repo' and path.endswith('/pulls/1154'):
                    data['head']['repo']['full_name'] = 'fork/otto'
                if variant == 'missing_files' and '/files?' in path:
                    return None
                if variant == 'old_commit' and '/commits?' in path:
                    data[0]['commit']['author']['date'] = '2026-12-29T00:00:00Z'
                if variant == 'comment_only' and '/files?' in path:
                    data[0]['patch'] = '@@\n+# only a comment'
                return data
            with self.subTest(variant=variant):
                self.assertFalse(any(e.target == TARGET and e.met
                                     for e in self.collect(read=read)[1]))

    def test_generic_concern_hold_requires_unique_independent_binding(self):
        self.document['concerns'] = [{'id': 'ownership:' + SCOPE, 'scope': SCOPE,
                                     'reason': 'lane omits project', 'owner': OWNER,
                                     'action': 'repair placement', 'refs': ['plan.md']}]
        spec = next(s for s in self.collect()[0] if s.condition == 'ownership')
        actor = ReviewActor(CASE['workspace'], RUN, OWNER, OWNER, SCOPE, 'session', 1, 'slot')
        proof = 'https://github.com/acme/otto/issues/174#issuecomment-43'
        answer = ReviewResponse(actor, spec.id, '1', 'v1', 'explained', '2026-12-29T04:30:00Z',
                                proof=proof, because='waiting for source access',
                                recheck='2026-12-29T06:00:00Z')
        fact = dict(instruction=spec.id, scope=SCOPE, target=spec.target, outcome=spec.outcome,
                    status='held', reason='waiting for source access', next_actor='lead',
                    recheck='2026-12-29T06:00:00Z')
        body = format_message(BoardMessage(RUN, 'msg', 'lead', OWNER, 'STATUS', None,
                              'pulse-review-hold-v1: ' + json.dumps(fact),
                              from_session='lead-session', to_session='owner-session'))
        post = _Post('acme/otto#174', 43, proof, instant('2026-12-29T04:10:00Z'), 'lead', OWNER,
                     'STATUS', '', 'msg', '', body, 'lead-user', False, RUN, False)
        self.assertEqual(len(self.collect(posts=[post], responses=[answer])[2]), 1)
        # The same login serving two routes cannot authenticate the named role.
        with Path(self.tmp.name, 'pulse-reviews.toml').open('a') as out:
            out.write('\n[bindings.other]\ntrusted = ["lead-user"]\n')
        self.assertFalse(self.collect(posts=[post], responses=[answer])[2])

    def test_prefixed_pr_proof_is_read_and_canonicalized(self):
        spec = next(s for s in self.collect()[0] if s.condition == 'implementation')
        response = SimpleNamespace(finding_id=spec.id, kind='fixed', proof='pr:acme/otto#1154')
        _, evidence, _, _ = self.collect(read=reader(), responses=[response])
        result, = [e for e in evidence if e.target == TARGET]
        self.assertEqual(result.source, 'https://github.com/acme/otto/pull/1154')

    def test_workspace_comms_bindings_override_pilot_routes(self):
        from otto.core.workspace import CommsBinding
        self.document['concerns'] = [{'id': 'ownership:' + SCOPE, 'scope': SCOPE,
                                     'reason': 'lane omits project', 'owner': OWNER,
                                     'action': 'repair placement', 'refs': ['plan.md']}]
        spec = next(s for s in self.collect()[0] if s.condition == 'ownership')
        receipt = {'binding': {'workspace': CASE['workspace'], 'run': RUN},
                   'receipt': {'at': NOW, 'items': [{'spec': asdict(spec), 'id': spec.id,
                                                      'occurrence': '1', 'revision': 'v1'}]}}
        self.document['concerns'] = []
        self.document['accountability'] = {SCOPE: 'unknown'}
        self.document['accountability_evidence'] = {SCOPE: {'owner': OWNER, 'refs': ['plan.md']}}
        self.workspace.config = SimpleNamespace(comms=SimpleNamespace(bindings={
            OWNER: CommsBinding(OWNER, 'orchestrator', scope='lane:other')}))
        graph = SimpleNamespace(lane_projects={CASE['lane']: [SCOPE], 'lane:other': []})
        with patch('otto.pulse_review_sources.workspace_scope_graph', return_value=(graph, {}, ())):
            self.assertFalse(any(e.target == spec.target and e.met
                                 for e in self.collect(records=[receipt])[1]))
