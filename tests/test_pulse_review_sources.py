"""Production source adapter against the sanitized Hub Chat recovery."""
import base64
import hashlib
import json
from dataclasses import asdict, replace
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
implementation_terms = ["implementation"]
hold_board = "acme/otto#174"
hold_roles = ["lead"]
hold_authors = ["lead-user"]
'''


def _blob(path, text):
    content = text.encode()
    return {'path': path, 'type': 'file', 'encoding': 'base64', 'size': len(content),
            'sha': hashlib.sha1(b'blob ' + str(len(content)).encode() + b'\0' + content).hexdigest(),
            'content': base64.b64encode(content).decode()}


def reader(kind='implementation', *, changed=False):
    sha, base_sha = 'a' * 40, 'c' * 40
    path = 'otto/runtime/chat.py' if kind == 'implementation' else 'dev/tasks.md'
    old, new = 'value = 1\n', 'value = 1\nimplementation = 2\n'
    count = 0
    def read(endpoint):
        nonlocal count
        if endpoint.endswith('/pulls/1154'):
            count += 1
            return {'user': {'login': 'worker[bot]'}, 'created_at': '2026-12-29T01:00:00Z',
                    'body': f'HC-4c.1 per {INSTRUCTION}', 'changed_files': 1, 'commits': 1,
                    'additions': 1, 'deletions': 0,
                    'head': {'sha': 'b' * 40 if changed and count > 1 else sha,
                             'repo': {'full_name': 'acme/otto'}}, 'base': {'sha': base_sha}}
        if '/commits?' in endpoint:
            return [{'sha': sha, 'author': None,
                     'commit': {'author': {'date': '2026-12-29T01:01:00Z'}}}]
        if '/files?' in endpoint:
            return [{'filename': path, 'status': 'modified', 'sha': _blob(path, new)['sha'],
                     'additions': 1, 'deletions': 0,
                     'patch': '@@ -1,1 +1,2 @@\n value = 1\n+implementation = 2'}]
        if '/contents/' in endpoint:
            return _blob(path, old if endpoint.endswith(base_sha) else new)
        raise ValueError(endpoint)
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

    def test_only_exact_substantive_added_code_can_prove_the_start(self):
        import difflib
        self.document['open_prs'] = [{'id': 'acme/otto#1154', 'scope': TARGET}]
        variants = [
            ('value = 1\n', 'value = 1\n"""implementation"""\n', False),
            ('"""\nnotes\n"""\nvalue = 1\n', '"""\nnotes\nimplementation = 2\n"""\nvalue = 1\n', False),
            ('value = 1\n', 'value = 1\n# implementation = 2\n', False),
            ('implementation = 1\n', 'implementation  =  1\n', False),
            ('implementation = 1\n', 'implementation = 1\nunrelated = 2\n', False),
            ('value = 1\n', 'value = 1\nimplementation\n', False),
            ('value = 1\n', 'value = 1\nf"{implementation}"\n', False),
            ('value = 1\n', 'value = 1\nimplementation = implementation\n', False),
            ('value = 1\n', 'value = 1\ngeneration = generation\n', False),
            ('value = 1\n', 'value = 1\nlogger.info(generation)\n', False),
            ('value = 1\n', 'value = 1\nlogger.info(implementation)\n', False),
            ('value = 1\n', 'value = 1\nlogging.getLogger(__name__).info(implementation)\n', False),
            ('value = 1\n', 'value = 1\nself.implementation = self.implementation\n', False),
            ('value = 1\n', 'value = 1\nif implementation:\n    logger.info(implementation)\n', False),
            ('value = 1\n', 'value = 1\nimplementation = 2\n', True),
        ]
        for old, new, expected in variants:
            path, head, base = 'otto/runtime/chat.py', 'a' * 40, 'c' * 40
            patch = '\n'.join(list(difflib.unified_diff(old.splitlines(), new.splitlines(), n=3, lineterm=''))[2:])
            additions = sum(x.startswith('+') for x in patch.splitlines())
            deletions = sum(x.startswith('-') for x in patch.splitlines())
            def read(endpoint):
                if endpoint.endswith('/pulls/1154'):
                    return {'user': {'login': 'WORKER[bot]'}, 'created_at': '2026-12-29T01:00:00Z',
                            'body': f'HC-4c.1 per {INSTRUCTION}', 'changed_files': 1, 'commits': 1,
                            'additions': additions, 'deletions': deletions,
                            'head': {'sha': head, 'repo': {'full_name': 'acme/otto'}},
                            'base': {'sha': base}}
                if '/commits?' in endpoint:
                    return [{'sha': head, 'commit': {'author': {'date': '2026-12-29T01:01:00Z'}}}]
                if '/files?' in endpoint:
                    return [{'filename': path, 'status': 'modified', 'sha': _blob(path, new)['sha'],
                             'additions': additions, 'deletions': deletions, 'patch': patch}]
                if '/contents/' in endpoint:
                    return _blob(path, old if endpoint.endswith(base) else new)
                raise ValueError(endpoint)
            for pinned in (False, True):
                declaration = (f'\nimplementation_blobs = {{ "{path}" = ["{_blob(path, new)["sha"]}"] }}\n'
                               if pinned else '')
                config = CONFIG.replace('implementation_terms = ["implementation"]',
                                        'implementation_terms = ["generation"]') if 'generation' in new else CONFIG
                Path(self.tmp.name, 'pulse-reviews.toml').write_text(config + declaration)
                with self.subTest(old=old, new=new, pinned=pinned):
                    _, evidence, _, _ = self.collect(read=read)
                    self.assertEqual(any(e.target == TARGET and e.met for e in evidence), expected)

    def test_incomplete_or_unstable_diff_cannot_prove_start(self):
        self.document['open_prs'] = [{'id': 'acme/otto#1154', 'scope': TARGET}]
        for variant in ('file_count', 'commit_count', 'additions_total', 'truncated_patch', 'bad_blob', 'base_changed', 'body_changed', 'bot_impostor'):
            upstream = reader()
            calls = 0
            def read(endpoint, variant=variant):
                nonlocal calls
                data = upstream(endpoint)
                if endpoint.endswith('/pulls/1154'):
                    calls += 1
                    if variant == 'file_count': data['changed_files'] = 2
                    if variant == 'commit_count': data['commits'] = 2
                    if variant == 'additions_total': data['additions'] = 2
                    if variant == 'base_changed' and calls == 2: data['base']['sha'] = 'd' * 40
                    if variant == 'body_changed' and calls == 2: data['body'] = 'different'
                    if variant == 'bot_impostor': data['user']['login'] = 'worker'
                if '/files?' in endpoint and variant == 'truncated_patch': data[0]['patch'] = '@@ -1 +1,2 @@\n value = 1'
                if '/contents/' in endpoint and variant == 'bad_blob': data['content'] = 'YQ=='
                return data
            with self.subTest(variant=variant):
                self.assertFalse(any(e.target == TARGET and e.met for e in self.collect(read=read)[1]))

    def test_owner_ruling_and_rejected_untrusted_owner_claims(self):
        path = Path(self.tmp.name, 'pulse-reviews.toml')
        path.write_text(CONFIG.replace('hold_roles = ["lead"]', 'hold_roles = ["owner"]')
                        .replace('hold_authors = ["lead-user"]', 'hold_authors = ["@PeterOwner"]'))
        spec = next(s for s in self.collect()[0] if s.condition == 'implementation')
        actor = ReviewActor(CASE['workspace'], RUN, OWNER, OWNER, SCOPE, 'session', 1, 'slot')
        proof = 'https://github.com/acme/otto/issues/174#issuecomment-99'
        answer = ReviewResponse(actor, spec.id, '1', 'v1', 'explained', '2026-12-29T01:10:00Z',
                                proof=proof, because='lease conflict', recheck='2026-12-29T03:00:00Z')
        data = dict(instruction=INSTRUCTION, scope=SCOPE, target=TARGET, outcome=spec.outcome,
                    status='held', reason='lease conflict', next_actor='dispatcher',
                    recheck='2026-12-29T03:00:00Z')
        body = format_message(BoardMessage(RUN, 'msg', 'peterowner', OWNER, 'RULING', None,
                              'pulse-review-hold-v1: ' + json.dumps(data)),
                              extra_types={'RULING': 'Owner ruling'})
        post = _Post('acme/otto#174', 99, proof, instant('2026-12-29T01:00:00Z'), 'owner', OWNER,
                     'RULING', '', 'msg', '', body, 'PETEROWNER', False, RUN, False)
        self.assertEqual(len(self.collect(posts=[post], responses=[answer])[2]), 1)
        for bad in (post._replace(bot=True), post._replace(author='impostor'),
                    post._replace(edited=True), post._replace(type='STATUS'),
                    post._replace(run='another-run'), post._replace(board='acme/otto#999')):
            with self.subTest(bad=bad):
                self.assertFalse(self.collect(posts=[bad], responses=[answer])[2])

    def test_repeated_finding_keeps_earliest_hold_eligibility(self):
        self.document['concerns'] = [{'id': 'ownership:' + SCOPE, 'scope': SCOPE,
                                     'reason': 'lane omits project', 'owner': OWNER,
                                     'action': 'repair placement', 'refs': ['plan.md']}]
        spec = next(s for s in self.collect()[0] if s.condition == 'ownership')
        receipt = {'binding': {'workspace': CASE['workspace'], 'run': RUN},
                   'receipt': {'at': NOW, 'items': [{'spec': asdict(spec), 'id': spec.id,
                                                      'occurrence': '1', 'revision': 'v1'}]}}
        actor = ReviewActor(CASE['workspace'], RUN, OWNER, OWNER, SCOPE, 'session', 1, 'slot')
        proof = 'https://github.com/acme/otto/issues/174#issuecomment-43'
        answer = ReviewResponse(actor, spec.id, '1', 'v1', 'explained', '2026-12-29T04:30:00Z',
                                proof=proof, because='waiting', recheck='2026-12-29T06:00:00Z')
        fact = dict(instruction=spec.id, scope=SCOPE, target=spec.target, outcome=spec.outcome,
                    status='held', reason='waiting', next_actor='lead', recheck='2026-12-29T06:00:00Z')
        body = format_message(BoardMessage(RUN, 'msg', 'lead', OWNER, 'STATUS', None,
                              'pulse-review-hold-v1: ' + json.dumps(fact),
                              from_session='lead-session', to_session='owner-session'))
        post = _Post('acme/otto#174', 43, proof, instant('2026-12-29T04:10:00Z'), 'lead', OWNER,
                     'STATUS', '', 'msg', '', body, 'lead-user', False, RUN, False)
        self.document['generated_at'] = '2026-12-29T05:00:00Z'
        self.assertEqual(len(self.collect(records=[receipt], posts=[post], responses=[answer])[2]), 1)

    def test_cli_reconciles_old_hold_after_same_finding_reappears(self):
        from otto.pulse_review_cli import _findings
        self.document['concerns'] = [{'id': 'ownership:' + SCOPE, 'scope': SCOPE,
                                     'reason': 'lane omits project', 'owner': OWNER,
                                     'action': 'repair placement', 'refs': ['plan.md']}]
        owner = SimpleNamespace(assignment=OWNER, scope=CASE['lane'], run=RUN, repo='acme/otto', issue=590)
        lead = SimpleNamespace(assignment='lead', scope=CASE['workspace'], run=RUN, repo='acme/otto', issue=174)
        routes = {OWNER: owner, 'lead': lead}
        observations = SimpleNamespace(gaps=[], whole={'acme/otto#590', 'acme/otto#174'},
                                       routes=routes, posts=[], local=[])
        first = _findings(self.workspace, self.document, routes, owner, [], observations, None)[0]
        finding = next(f for f in first if f.spec.condition == 'ownership')
        spec = finding.spec
        proof = 'https://github.com/acme/otto/issues/174#issuecomment-43'
        fact = dict(instruction=spec.id, scope=SCOPE, target=spec.target, outcome=spec.outcome,
                    status='held', reason='waiting', next_actor='lead', recheck='2026-12-29T06:00:00Z')
        body = format_message(BoardMessage(RUN, 'msg', 'lead', OWNER, 'STATUS', None,
                              'pulse-review-hold-v1: ' + json.dumps(fact),
                              from_session='lead-session', to_session='owner-session'))
        observations.posts = [_Post('acme/otto#174', 43, proof, instant('2026-12-29T04:10:00Z'),
                                    'lead', OWNER, 'STATUS', '', 'msg', '', body, 'lead-user',
                                    False, RUN, False)]
        binding = dict(workspace=CASE['workspace'], run=RUN, assignment=OWNER, role=OWNER,
                       scope=CASE['lane'], session='owner-session', slot='slot', actor=OWNER,
                       repo='acme/otto', issue=590, generation=1)
        item = dict(spec=asdict(spec), id=spec.id, occurrence=finding.occurrence,
                    revision=finding.revision, required=True)
        record = dict(binding=binding, receipt=dict(id='pass', at=NOW, items=[item], complete=True),
                      url='https://github.com/acme/otto/issues/590#issuecomment-1', completed=True,
                      completed_at='2026-12-29T04:31:00Z', responses=[dict(
                          id=spec.id, occurrence=finding.occurrence, revision=finding.revision,
                          kind='explained', at='2026-12-29T04:30:00Z', pass_id='pass', proof=proof,
                          because='waiting', recheck='2026-12-29T06:00:00Z')])
        self.document['generated_at'] = '2026-12-29T05:00:00Z'
        findings, _, answers = _findings(self.workspace, self.document, routes, owner, [record], observations, None)
        repeated = next(f for f in findings if f.id == spec.id)
        self.assertEqual(len(answers), 1)
        self.assertIsNotNone(repeated.hold)
        self.assertEqual(repeated.response_state, 'explained')

    def test_reviewed_blob_pin_checks_path_and_source_bytes(self):
        path = Path(self.tmp.name, 'pulse-reviews.toml')
        self.document['open_prs'] = [{'id': 'acme/otto#1154', 'scope': TARGET}]
        blob = _blob('otto/runtime/chat.py', 'value = 1\nimplementation = 2\n')['sha']
        variants = [
            (f'implementation_blobs = {{ "otto/runtime/chat.py" = ["{blob}"] }}', False, True),
            (f'implementation_blobs = {{ "otto/runtime/chat.py" = ["{blob}"] }}', True, False),
            (f'implementation_blobs = {{ "otto/runtime/other.py" = ["{blob}"] }}', False, False),
            (f'implementation_blobs = {{ "otto/runtime/chat.py" = ["{"0" * 40}"] }}', False, False),
            ('implementation_blobs = {}', False, False),
            ('implementation_blobs = { "otto/runtime/chat.py" = ["invalid"] }', False, False),
        ]
        for declaration, corrupt_source, expected in variants:
            path.write_text(CONFIG + '\n' + declaration + '\n')
            upstream = reader()
            def read(endpoint):
                result = upstream(endpoint)
                if corrupt_source and '/contents/' in endpoint and endpoint.endswith('a' * 40):
                    # Metadata can claim the approved SHA; bytes must still match it.
                    result['content'] = base64.b64encode(b'unreviewed').decode()
                return result
            with self.subTest(declaration=declaration, corrupt_source=corrupt_source):
                self.assertEqual(any(e.target == TARGET and e.met
                                     for e in self.collect(read=read)[1]), expected)


class DispatchCollectorTest(TestCase):
    """The actual collector consumes isolated provider inputs, without effects."""

    def setUp(self):
        from otto.hosts.attempt_observation import AttemptIdentity
        from otto.pulse_review_dispatch import DispatchReviewSource
        from otto.pulse_reviews import ATTEMPT_OUTCOME_CONDITION, ReviewCustody, ReviewSpec

        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = SimpleNamespace(root=Path(self.tmp.name))
        self.now = '2026-12-29T20:20:30Z'
        self.document = {'workspace': 'astrid-dev', 'scope': 'astrid-dev',
                         'generated_at': self.now, 'concerns': []}
        self.run = 'release-19'
        self.assignments = {'dispatcher': 'dispatcher'}
        examples = json.loads((Path(__file__).parent /
                               'fixtures/pulse_recovery/attempts.json').read_text())['examples']
        self.examples = examples
        sample = examples['untaken-expiry']
        identity = AttemptIdentity(**sample['observation']['identity'])
        spec = ReviewSpec(identity.workspace, identity.run, ATTEMPT_OUTCOME_CONDITION,
                          identity.target, 'task:' + identity.task, 'matching-progress',
                          'dispatcher', 'fixture:authority', '2026-12-29T19:54:57Z',
                          deadline=sample['observation']['deadline'], role='dispatcher',
                          dispatch=True, future_work=True)
        custody = ReviewCustody(spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                                spec.assignment, '2026-12-29T20:20:00Z', 'fixture:custody',
                                authorized=True, complete=True, ready=False, held=False,
                                lease_conflict=False, attempt=identity.attempt, revision='fixture-v1')
        self.source = DispatchReviewSource(
            spec, identity, self.raw(sample['observation']), sample['source_ref'],
            sample['source_digest'], custody, instant('2026-12-29T20:25:00Z'))

    @staticmethod
    def raw(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()

    def collect(self, rows):
        return collect_sources(self.workspace, self.document, run=self.run,
                               assignments=self.assignments, records=[], posts=[], responses=[],
                               dispatch_rows=rows)

    def test_registered_provider_distinguishes_empty_from_missing(self):
        from otto.pulse_review_dispatch import read_dispatch_reviews

        workspace = SimpleNamespace(config=SimpleNamespace(name='astrid-dev'))
        def collect(provider):
            return read_dispatch_reviews(provider, workspace, run=self.run,
                                         assignment='dispatcher', cutoff=instant(self.now))

        def offline(*a, **kw):
            raise TimeoutError('independent source unavailable')

        self.assertIsNone(collect(offline))
        self.assertIsNone(collect(lambda *a, **kw: None))
        self.assertIsNone(collect(lambda *a, **kw: [{}]))
        self.assertEqual(collect(lambda *a, **kw: []), ())
        self.document['workspace'] = 'workspace:astrid-dev'
        spec = replace(self.source.spec, workspace=self.document['workspace'])
        custody = replace(self.source.custody, workspace=spec.workspace)
        registered = replace(self.source, spec=spec, custody=custody)
        rows = collect(lambda *a, **kw: [registered])
        self.assertEqual(rows, (registered,))
        _, evidence, _, _ = self.collect(rows)
        self.assertEqual(evidence[0].workspace, spec.workspace)
        self.assertIs(evidence[0].met, False)
        self.assertIsNone(collect(lambda *a, **kw: [self.source]))

    def test_astrid_native_exit_joins_independent_registration_and_current_custody(self):
        from otto.hosts.attempt_observation import AttemptIdentity
        from otto.pulse_review_dispatch import read_dispatch_reviews, resolve_attempt_export

        # Golden bytes produced by Astrid's real dispatcher inspection. A fresh
        # reader has its own expected address, attempt and duty, not a worker DB.
        raw = (Path(__file__).parent / 'fixtures/pulse_recovery/native-exit-v1.json').read_bytes().rstrip(b'\n')
        digest = '23ec88a2df973d6eaf3acb0bbeac1d3fa481b29959153dba5d6c6b60489c4336'
        binding = replace(self.source.binding, attempt='cb82b9f663b645ce88bdac560cb50bc1', generation=101)
        self.assertIsInstance(binding, AttemptIdentity)
        registered = replace(self.source, source_ref='fixture:registered/native-exit-101',
                             raw=None, binding=binding, source_digest=digest,
                             custody=replace(self.source.custody, attempt=binding.attempt))
        spec = replace(registered.spec, workspace='workspace:astrid-dev')
        registered = replace(registered, spec=spec, custody=replace(registered.custody, workspace=spec.workspace))
        self.document['workspace'] = spec.workspace
        sample = dict(observation=json.loads(raw), source_digest=digest)
        package = dict(schema=1, complete=True, rows=[sample])
        report = dict(complete=True, native_attempts=package)
        workspace = SimpleNamespace(config=SimpleNamespace(name='astrid-dev'))

        def read(bundle, expected=registered):
            return read_dispatch_reviews(
                lambda *a, **kw: [resolve_attempt_export(expected, bundle)], workspace,
                run=self.run, assignment='dispatcher', cutoff=instant(self.now))

        rows = read(report)
        self.assertEqual(rows[0].raw, raw)
        specs, evidence, _, custody = self.collect(rows)
        self.assertIs(evidence[0].met, False)
        self.assertEqual(evidence[0].operation_id, binding.recovery_operation())
        finding, = reconcile_reviews(specs, evidence, custody=custody, now=self.now)
        self.assertEqual(finding.state, 'still-failing')
        changed = dict(sample, observation=dict(sample['observation'], head='d' * 40))
        for bad in (dict(package, rows=[changed]), dict(package, rows=[sample, sample]),
                    dict(package, rows=[]), dict(package, complete=False), dict(package, schema=True)):
            self.assertIsNone(read(dict(report, native_attempts=bad)))
        self.assertIsNone(read(dict(report, complete=False)))
        self.assertIsNone(read(report, replace(registered, source_digest='')))
        self.assertIsNone(read(report, replace(registered, source_ref='')))
        for other in (replace(binding, board_run='release-19'), replace(binding, generation=102)):
            _, invalid, _, _ = self.collect(read(report, replace(registered, binding=other)))
            self.assertEqual(invalid[0].source, 'gap:unavailable-or-invalid-attempt-observation')

    def test_silent_expiry_is_joined_without_a_worker_post(self):
        specs, evidence, holds, custody = self.collect([self.source])
        self.assertEqual(specs, (self.source.spec,))
        self.assertEqual(custody, (self.source.custody,))
        self.assertFalse(holds)
        self.assertEqual(len(evidence), 1)
        self.assertIs(evidence[0].met, False)
        finding, = reconcile_reviews(specs, evidence, custody=custody, now=self.now)
        self.assertEqual(finding.state, 'still-failing')
        self.assertEqual(finding.reason, 'in-custody')

    def test_verified_successor_needs_separate_matching_execution(self):
        from otto.hosts.attempt_observation import AttemptExecution, AttemptIdentity

        sample = self.examples['late-predecessor']
        identity = AttemptIdentity(**sample['observation']['identity'])
        source = replace(self.source, binding=identity, raw=self.raw(sample['observation']),
                         source_ref=sample['source_ref'], source_digest=sample['source_digest'],
                         custody=replace(self.source.custody, attempt=identity.attempt))
        execution = AttemptExecution(identity, sample['observation']['head'], 'independent-monitor',
                                     instant('2026-12-29T20:17:00Z'), 'fixture:start',
                                     instant('2026-12-29T20:19:00Z'), 'fixture:progress')
        for change in (
                {'execution': None},
                {'execution': replace(execution, identity=AttemptIdentity(
                    **sample['observation']['predecessor']))},
                {'execution': execution, 'trusted_verifiers': ()},
                {'execution': execution, 'trusted_verifiers': ('independent-monitor',),
                 'worker_actors': ('independent-monitor',)}):
            with self.subTest(change=change):
                _, evidence, _, _ = self.collect([replace(source, **change)])
                self.assertFalse(any(item.met is True for item in evidence))
        source = replace(source, execution=execution, trusted_verifiers=('independent-monitor',))
        specs, evidence, _, custody = self.collect([source])
        verified, = [item for item in evidence if item.met is True]
        self.assertEqual((verified.source, verified.start_ref), ('fixture:progress', 'fixture:start'))
        self.assertEqual((verified.observation_ref, verified.revision),
                         (sample['source_ref'], sample['source_digest']))
        finding, = reconcile_reviews(specs, evidence, custody=custody, now=self.now)
        self.assertEqual(finding.state, 'verified')

    def test_documented_reply_is_not_execution_progress(self):
        from otto.hosts.attempt_observation import AttemptIdentity

        sample = self.examples['live-reply']
        observation = dict(sample['observation'])
        observation['facts'] = dict(observation['facts'], relay='replied')
        raw = self.raw(observation)
        identity = AttemptIdentity(**observation['identity'])
        source = replace(self.source, binding=identity, raw=raw,
                         source_ref=sample['source_ref'], source_digest=hashlib.sha256(raw).hexdigest(),
                         custody=replace(self.source.custody, attempt=identity.attempt))
        specs, evidence, _, custody = self.collect([source])
        self.assertTrue(any(item.met is None for item in evidence))
        self.assertFalse(any(item.met is True for item in evidence))
        finding, = reconcile_reviews(specs, evidence, custody=custody, now=self.now)
        self.assertNotEqual(finding.state, 'verified')

    def test_missing_or_untrusted_inputs_leave_specific_gaps(self):
        cases = (
            (replace(self.source, spec=replace(self.source.spec, authority='')),
             'missing-dispatch-authority'),
            (replace(self.source, binding=None), 'missing-attempt-binding'),
            (replace(self.source, raw=b'edited'), 'unavailable-or-invalid-attempt-observation'),
            (replace(self.source, custody=None), 'missing-or-stale-dispatch-custody'),
            (replace(self.source, custody=replace(self.source.custody, authorized=False)),
             'missing-dispatch-authority'),
            (replace(self.source, custody_valid_until=instant(self.now)),
             'missing-or-stale-dispatch-custody'),
        )
        for source, code in cases:
            with self.subTest(code=code):
                specs, evidence, _, custody = self.collect([source])
                self.assertIn('gap:' + code, {item.source for item in evidence})
                finding, = reconcile_reviews(specs, evidence, custody=custody, now=self.now)
                self.assertNotEqual(finding.state, 'verified')
        specs, evidence, _, custody = self.collect([self.source, self.source])
        self.assertFalse(custody)
        self.assertIn('gap:ambiguous-dispatch-provider', {item.source for item in evidence})

    def test_expected_empty_slot_in_a_nonsoftware_workspace(self):
        from otto.pulse_review_dispatch import DispatchReviewSource
        from otto.pulse_reviews import ReviewCustody, review_specs

        self.document = {'workspace': 'workspace:garden', 'scope': 'workspace:garden',
                         'generated_at': self.now, 'concerns': [], 'expected_dispatches': [{
                             'run': self.run, 'expectation_id': 'spring-planting',
                             'scope': 'task:garden/plant', 'repo': 'acme/garden',
                             'issued_at': '2026-12-29T19:00:00Z',
                             'due_at': '2026-12-29T20:00:00Z',
                             'dispatcher': 'dispatcher', 'open': True, 'state': 'open',
                             'binding': '', 'refs': ['fixture:inventory']}]}
        original, = review_specs(self.document, run=self.run, assignments=self.assignments)
        spec = replace(original, authority='fixture:authority', dispatch=True)
        item = ReviewCustody(spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                             spec.assignment, '2026-12-29T20:20:00Z', 'fixture:custody',
                             authorized=True, complete=True, ready=False, held=False,
                             lease_conflict=False, attempt='', revision='inventory-v1')
        source = DispatchReviewSource(spec, custody=item,
                                      custody_valid_until=instant('2026-12-29T20:25:00Z'))
        specs, evidence, _, custody = self.collect([source])
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0].deadline, original.deadline)
        self.assertTrue(specs[0].dispatch)
        self.assertEqual(custody, (item,))
        self.assertTrue(any(e.met is False for e in evidence))
        findings = reconcile_reviews(specs, evidence, custody=custody, now=self.now)
        self.assertEqual(findings[0].reason, 'blocked')
        specs, evidence, _, custody = self.collect([replace(source, custody=replace(item, attempt='other'))])
        self.assertFalse(custody)
        self.assertIn('gap:missing-or-stale-dispatch-custody', {e.source for e in evidence})

    def test_a_rerun_keeps_the_same_duty_when_a_delivered_copy_shares_its_id(self):
        from otto.pulse_review_dispatch import DispatchReviewSource
        from otto.pulse_reviews import ReviewCustody, review_specs

        self.document = {'workspace': 'workspace:garden', 'scope': 'workspace:garden',
                         'generated_at': self.now, 'concerns': [], 'expected_dispatches': [{
                             'run': self.run, 'expectation_id': 'spring-planting',
                             'scope': 'task:garden/plant', 'repo': 'acme/garden',
                             'issued_at': '2026-12-29T19:00:00Z',
                             'due_at': '2026-12-29T20:00:00Z',
                             'dispatcher': 'dispatcher', 'open': True, 'state': 'open',
                             'binding': '', 'refs': ['fixture:inventory']}]}
        original, = review_specs(self.document, run=self.run, assignments=self.assignments)
        spec = replace(original, authority='fixture:authority', dispatch=True)
        item = ReviewCustody(spec.workspace, spec.run, spec.scope, spec.target, spec.outcome,
                             spec.assignment, '2026-12-29T20:20:00Z', 'fixture:custody',
                             authorized=True, complete=True, ready=False, held=False,
                             lease_conflict=False, attempt='', revision='inventory-v1')
        source = DispatchReviewSource(spec, custody=item,
                                      custody_valid_until=instant('2026-12-29T20:25:00Z'))
        first = self.collect([source])
        # The first managed pass delivered the authorized spec; today's read also derives the
        # ordinary one from the document, so two specs share the ID.
        delivered = {'binding': {'workspace': spec.workspace, 'run': spec.run},
                     'receipt': {'at': '2026-12-29T20:21:00Z', 'items': [{
                         'spec': asdict(first[0][0]), 'id': spec.id, 'revision': 'r1',
                         'occurrence': '1'}]}}
        second = collect_sources(self.workspace, self.document, run=self.run,
                                 assignments=self.assignments, records=[delivered], posts=[],
                                 responses=[], dispatch_rows=[source])
        self.assertEqual(len(second[0]), 1)
        self.assertEqual((second[0][0].deadline, second[0][0].authority, second[0][0].dispatch),
                         (original.deadline, 'fixture:authority', True))
        self.assertEqual(second[3], (item,))
        self.assertNotIn('gap:ambiguous-dispatch-provider', {e.source for e in second[1]})

    def test_missing_provider_preserves_existing_empty_contract(self):
        self.assertEqual(self.collect(None), ((), (), (), ()))
