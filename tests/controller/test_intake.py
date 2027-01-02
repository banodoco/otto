"""Controller intake against disposable Git, real Otto readers and fenced claims."""
from __future__ import annotations

from datetime import datetime, timezone
from contextlib import redirect_stdout
from importlib import import_module
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

from otto import shared_reads, wake
from otto.controller.__main__ import main as controller_main
from otto.controller.fence import AMBIGUOUS, COMPLETED, DEFERRED_NO_LAUNCH, FAILED, ScheduleStore
from otto.controller.runner import ControllerRunner, ShellLauncher, _iso
from otto.controller.service import ControllerService
from otto.core import board_codec, board_reader
from otto.core import tool_readiness as readiness
from otto.core.git_cas import GitCasRefused
from otto.packs.boards import comms
from otto.runtime import allocation, github_authority, routing

# Like the other provider suites, load source-only adapters outside `deploy`
# without evicting any Otto modules (including host exception types).
_aws = ModuleType('_intake_test_aws')
_aws.__path__ = [str(Path(__file__).resolve().parents[2] / 'deploy' / 'aws')]
sys.modules[_aws.__name__] = _aws
intake = import_module('.controller.intake', _aws.__name__)
from _intake_test_aws.controller.journal import BLOB, Journal, State, Work, digest

REPO = 'example/private'
ROOT = f'/repos/{REPO}'
TRUSTED = 'worker[bot]'
OWNER = 42
SELF = 73
NOW = 1770000000
JOB = 'a' * 32
COMMAND = 'e12515ad-07d4-4174-ac35-b1d26e840ce6'
ENV = {'OTTO_CONTROLLER_INTENT_ID': 'b' * 32, 'OTTO_SLOT_OB': 'slot', 'OTTO_CONTROLLER_JOB_ID': JOB}
ROUTE = wake.WakeRoute('lead', 'round', 'seat', 1, 'lead-seat', f'{REPO}#8',
                       trusted=(TRUSTED, 'alice', 'controller'), wake_owner='controller')
INBOX = {'repository': REPO, 'repo_id': 123, 'issue': 1, 'issue_id': 201, 'fresh': True}
STREAM = 'inbox:123:1'
EVENT = 'board:lead'
MACHINE_ALERT = '<!-- otto-controller-alert key:incident -->\nOwner decision needed'


def envelope(cid, *, kind='REQUEST', sender='peer', to='lead', session='lead-seat',
             witness='interrupt', reply_to=None, from_session=None, **extra):
    body = 'sensitive text'
    if witness:
        body = comms.render_witness('escalate', witness) + '\n' + body
    msg = board_codec.BoardMessage('round', f'm-{cid}', sender, to, kind, reply_to, body,
                                   from_session=from_session or (f'{sender}-seat' if session else None), to_session=session, **extra)
    return board_codec.format_message(msg, extra_types=intake.EXTRA_TYPES)


class GitHub:
    def __init__(self):
        self.issues = {}
        self.requests = []
        self.closed = set()
        self.fail_page = None

    def add(self, issue, cid, body, login='alice', uid=OWNER, user_type='User'):
        self.issues.setdefault(issue, []).append({
            'id': cid, 'body': body, 'user': {'login': login, 'id': uid, 'type': user_type},
            'created_at': '2026-01-02T03:04:05Z', 'updated_at': '2026-01-02T03:04:05Z',
            'issue_url': f'https://api.github.com{ROOT}/issues/{issue}'})

    def get(self, endpoint, etag):
        self.requests.append((endpoint, etag))
        if endpoint == ROOT:
            data = {'full_name': REPO, 'id': 123}
        else:
            prefix, rest = endpoint.split('/issues/')
            if prefix != ROOT:
                raise AssertionError('unexpected repository')
            n = int(rest.split('/')[0])
            rows = self.issues.get(n, [])
            if '/comments?' in endpoint:
                page = int(endpoint.split('&page=')[1])
                if page == self.fail_page:
                    raise board_reader.BoardReadError('page failed')
                data = rows[(page - 1) * 100:page * 100]
            else:
                data = {'number': n, 'id': 200 + n, 'comments': len(rows), 'body': '',
                        'state': 'closed' if n in self.closed else 'open',
                        'repository_url': 'https://api.github.com' + ROOT}
        token = digest(data)
        if token == etag:
            return board_reader.FetchResult(304, token)
        return board_reader.FetchResult(200, token, data)


class IntakeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / 'cache'
        self.remote = str(self.root / 'private.git')
        subprocess.run(['git', 'init', '--quiet', '--bare', self.remote], check=True)
        self.journal = self.open_journal()
        self.gh = GitHub()
        self.cfg = {'owner_id': OWNER, 'self_id': SELF, 'self_login': 'controller',
                    'allowed_repos': {REPO: 123}, 'inbox': dict(INBOX), 'threads': [],
                    'adoptions': [], 'model_route': 'test'}

    def executable(self, name, body):
        path = self.root / name
        path.write_text(f'#!{sys.executable}\n' + body)
        path.chmod(0o700)
        return path

    def bindings(self):
        config = self.root / 'controller.toml'
        config.write_text(f'fence_repo = "{self.remote}"\nledger = "{self.root}/ledger"\nholder = "test"\n')
        config.chmod(0o600)
        bindings = self.root / 'intake.json'
        bindings.write_text(json.dumps(self.cfg))
        bindings.chmod(0o600)
        routing = self.root / 'model-routing.yaml'
        routing.write_text('default_route: test\nroutes:\n  test:\n    model: local/test\n    effort: low\n')
        env = patch.dict(os.environ, OTTO_CONTROLLER_CONFIG=str(config), OTTO_CONTROLLER_STATE_DIR=str(self.root),
                         OTTO_MODEL_ROUTING=str(routing), PATH=f"{self.root}:{os.environ['PATH']}")
        env.start()
        self.addCleanup(env.stop)
        return config

    def open_journal(self):
        journal = Journal(self.remote)
        self.addCleanup(journal.close)
        return journal

    def reader(self):
        return board_reader.ConditionalBoardReader(self.gh.get, scope='app', cache_dir=self.cache,
                                                   coordinator=shared_reads.SharedReadCoordinator())

    def restart(self):
        self.journal.close()
        self.journal = self.open_journal()
        shutil.rmtree(self.cache)


class JournalTest(IntakeCase):
    def test_refusal_is_not_an_empty_queue(self):
        with self.assertRaises(GitCasRefused):
            self.journal.read()
        self.journal.initialize({EVENT: 27})
        self.journal.update(lambda state: state.advance(EVENT, 32))
        self.journal.initialize({EVENT: 27})
        self.assertEqual(self.journal.read().cursors[EVENT], 32)
        with self.assertRaises(GitCasRefused):
            self.journal.initialize({EVENT: 0})
        Path(self.remote).rename(self.root / 'offline')
        with self.assertRaises(GitCasRefused):
            self.journal.read()

    def test_malformed_ref_or_unredacted_handoff_refused(self):
        with self.assertRaises(TypeError):
            self.journal.initialize({STREAM: 8}, pending=[dict(stream=STREAM, kind='owner',
                comment_id=8, digest=digest('secret'), body='secret')])
        with self.assertRaises(GitCasRefused):
            Work(STREAM, 'owner', 8, 'secret')
        self.journal.cas.write_tree({BLOB: '{}'}, expected=None)
        with self.assertRaises(GitCasRefused):
            self.journal.read()

    def test_concurrent_scan_never_erases_other_debt(self):
        self.journal.initialize({STREAM: 1, EVENT: 2})
        rival = self.open_journal()
        pushed = False

        def scan(state):
            nonlocal pushed
            if not pushed:
                pushed = True
                rival.update(lambda other: other.offer(Work(EVENT, 'wake', 5, digest('ask'))))
            state.offer(Work(STREAM, 'owner', 6, digest('request')))
            state.advance(STREAM, 6)

        self.journal.update(scan)
        latest = rival.read()
        self.assertEqual({5, 6}, {w.comment_id for w in latest.pending.values()})
        self.assertEqual(latest.cursors, {STREAM: 6, EVENT: 2})


class BoardTest(IntakeCase):
    def setUp(self):
        super().setUp()
        self.journal.initialize({EVENT: 4})
        self.launches = []
        self.now = NOW

    def run_board(self, code=0, env=ENV, launch=None):
        def tick(args, batch, adopting, submitted):
            self.launches.append([work.comment_id for work in batch])
            return code, None
        return intake.board(self.journal, self.reader(), ROUTE, 'controller', [], env=env,
                            clock=lambda: self.now, launch=launch or tick)

    def test_to_session_may_be_a_mapped_instance_id_never_an_unmapped_one(self):
        mapped, other = 'i-0aaaaaaaaaaaaaaaa', 'i-0bbbbbbbbbbbbbbbb'
        route = wake.WakeRoute('lead', 'round', 'seat', 1, 'lead-seat', f'{REPO}#8',
                               trusted=(TRUSTED, 'alice', 'controller'), wake_owner='controller',
                               session_aliases=(mapped,))
        self.gh.add(8, 11, envelope(11, session=mapped))
        self.gh.add(8, 12, envelope(12, session=other))
        self.gh.add(8, 13, envelope(13, session='lead-seat'))
        # A mapped id on the wrong role never crosses roles.
        self.gh.add(8, 14, envelope(14, session=mapped, to='other'))
        # The route's own machine writing to itself is a self-loop, not a wake.
        self.gh.add(8, 15, envelope(15, session=mapped, from_session=mapped))
        self.gh.add(8, 16, envelope(16, session='lead-seat', from_session=mapped))
        intake.board(self.journal, self.reader(), route, 'controller', [], env=ENV,
                     clock=lambda: self.now, launch=lambda a, b, c, d: self.launches.append(
                         [work.comment_id for work in b]) or (0, None))
        self.assertEqual([[11, 13]], self.launches)

    def test_an_unmapped_route_still_ignores_an_instance_addressed_ask(self):
        self.gh.add(8, 11, envelope(11, session='i-0aaaaaaaaaaaaaaaa'))
        self.assertFalse(self.run_board()[1]['woke'])
        self.assertEqual([], self.launches)

    def test_board_wake_forwards_route_binding_as_tick_assignment(self):
        seen = []
        self.journal.update(lambda state: state.cursors.setdefault('board:otto-lead', 4))
        self.gh.add(8, 11, envelope(11))
        route = wake.WakeRoute('otto-lead', 'round', 'seat', 1, 'lead-seat', f'{REPO}#8',
                               trusted=(TRUSTED, 'alice', 'controller'), wake_owner='controller')
        self.gh.issues[8][-1]['body'] = envelope(11, to='otto-lead', session='lead-seat')
        intake.board(self.journal, self.reader(), route, 'controller', ['--host', 'i-0abc', '--role', 'lead'],
                     env=ENV, clock=lambda: self.now,
                     launch=lambda a, b, c, d: seen.append(a) or (0, None))
        self.assertEqual(seen, [['--assignment', 'otto-lead', '--host', 'i-0abc', '--role', 'lead']])

    def test_controller_alert_embedded_in_trusted_interrupt_is_not_a_wake(self):
        self.gh.add(8, 5, envelope(5).replace('sensitive text', MACHINE_ALERT))
        self.gh.add(8, 6, envelope(6))
        self.run_board()
        self.assertEqual(self.launches, [[6]])

    def test_only_exact_trusted_target_with_witness_wakes_once_across_pages(self):
        for cid in range(1, 101):
            self.gh.add(8, cid, envelope(cid, kind='STATUS'))
        for cid, opts in enumerate([{'witness': ''}, {'witness': 'queue'}, {'session': 'other'},
                                    {'sender': 'lead'}, {'to': 'other'}, {'session': None}], 101):
            self.gh.add(8, cid, envelope(cid, **opts))
        self.gh.add(8, 107, envelope(107), 'intruder', 3)
        self.gh.add(8, 108, envelope(108), 'controller', SELF)
        self.gh.add(8, 109, envelope(109).replace('@line: escalate\n', ''))
        self.gh.add(8, 110, envelope(110), TRUSTED, 500, 'Bot')
        self.gh.add(8, 111, envelope(110), TRUSTED, 500, 'Bot')
        self.gh.add(8, 112, envelope(112))
        self.gh.issues[8][-1]['updated_at'] = '2026-01-03T03:04:05Z'
        self.assertTrue(self.run_board()[1]['woke'])
        self.restart()
        self.now += 400
        self.assertFalse(self.run_board(env={})[1]['woke'])
        self.assertEqual([[110]], self.launches)
        self.assertEqual(self.journal.read().cursors[EVENT], 112)

    def test_cli_defer_on_failed_board_read_never_advances_or_marks_a_wake(self):
        config = self.root / 'controller.toml'
        with os.fdopen(os.open(config, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as stream:
            stream.write(f'fence_repo = "{self.remote}"\nledger = "{self.root}/ledger"\n')
        bindings = self.root / 'intake.json'
        with os.fdopen(os.open(bindings, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as stream:
            json.dump({'owner_id': 1, 'self_id': 2, 'self_login': 'controller', 'inbox': {'repository': REPO},
                       'routes': [{'role': 'lead', 'board': f'{REPO}#8', 'generation': 1, 'session': 'seat',
                                   'run': 'round', 'binding_id': 'example', 'trusted': ['alice'],
                                   'wake_owner': 'controller'}]}, stream)
        self.gh.fail_page = 1
        output = io.StringIO()
        with patch.object(shared_reads, 'shared_board_reader', return_value=self.reader()), redirect_stdout(output):
            code = intake.main(['board', '--config', str(config), '--board', ROUTE.board,
                                '--wake', ROUTE.role, '--host', 'host'])
        self.assertEqual(code, 75)
        self.assertEqual(json.loads(output.getvalue())['status'], 'deferred')
        self.assertFalse(json.loads(output.getvalue())['woke'])
        self.assertEqual(self.journal.read().cursors[EVENT], 4)

    def test_partial_read_never_spends_earlier_page(self):
        for cid in range(5, 106):
            self.gh.add(8, cid, envelope(cid))
        self.gh.fail_page = 2
        with self.assertRaises(board_reader.BoardReadError):
            self.run_board()
        self.assertEqual(self.journal.read().cursors[EVENT], 4)
        self.assertFalse(self.launches)

    def test_busy_and_cooldown_retain_unpaid_ids(self):
        self.gh.add(8, 5, envelope(5))
        self.assertEqual(self.run_board(75)[0], 75)
        self.assertEqual([w.comment_id for w in self.journal.read().pending.values()], [5])
        self.restart()
        self.now += 60
        self.run_board(env=dict(ENV, OTTO_CONTROLLER_INTENT_ID='1' * 32, OTTO_CONTROLLER_JOB_ID='2' * 32))
        self.gh.add(8, 6, envelope(6))
        self.now += 179
        self.assertEqual(self.run_board(env={})[0], 75)
        self.now += 1
        self.run_board(3, env=dict(ENV, OTTO_CONTROLLER_INTENT_ID='e' * 32, OTTO_CONTROLLER_JOB_ID='f' * 32))
        self.assertEqual(self.launches, [[5], [5], [6]])
        self.assertFalse(self.journal.read().pending)

    def test_tick_refusal_releases_the_claim_and_stays_loud(self):
        self.gh.add(8, 5, envelope(5))
        code, result = self.run_board(4)
        self.assertEqual((code, result['outcome'], result['woke']), (4, 'refused', False))
        (work,) = self.journal.read().pending.values()
        self.assertEqual((work.comment_id, work.phase, work.job_id, work.intent_id), (5, 'queued', '', ''))
        self.restart()
        self.run_board(env=dict(ENV, OTTO_CONTROLLER_INTENT_ID='e' * 32, OTTO_CONTROLLER_JOB_ID='f' * 32))
        self.assertEqual(self.launches, [[5], [5]])
        self.assertFalse(self.journal.read().pending)

    def test_reconciling_spent_slot_cannot_attach_next_ask_to_previous_job(self):
        self.gh.add(8, 5, envelope(5))
        self.run_board()
        self.now += 300
        self.gh.add(8, 6, envelope(6))
        code, result = self.run_board(env=dict(ENV, OTTO_CONTROLLER_ADOPT_ONLY='1'))
        self.assertEqual((code, result['job_id']), (0, JOB))
        self.assertEqual(self.launches, [[5]])
        self.run_board(env=dict(ENV, OTTO_CONTROLLER_INTENT_ID='e' * 32, OTTO_CONTROLLER_JOB_ID='f' * 32))
        self.assertEqual(self.launches, [[5], [6]])

    def test_clock_collision_requires_exact_ack_not_just_success(self):
        env = dict(ENV, OTTO_CONTROLLER_LAST_CLOCK_JOB_ID='c' * 32,
                   OTTO_CONTROLLER_LAST_CLOCK_SLOT=datetime.fromtimestamp(
                       self.now, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
        self.gh.add(8, 5, envelope(5))
        self.gh.add(8, 6, envelope(6))
        self.assertEqual(self.run_board(env=env)[0], 75)
        self.gh.add(8, 7, envelope(7, kind='ACK', sender='lead', to='peer',
                                    session='peer-seat', reply_to='m-5'))
        self.gh.add(8, 8, envelope(8, kind='ACK', sender='lead', to='peer',
                                    session='peer-seat', reply_to='m-6'), 'intruder', 3)
        self.now += 180
        self.run_board(env=env)
        self.assertEqual(self.launches, [[6]])

    def test_crash_after_submit_adopts_same_job_and_excludes_later_asks(self):
        self.gh.add(8, 5, envelope(5))

        def crash(args, batch, adopting, submitted):
            self.assertFalse(adopting)
            submitted(COMMAND)
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            self.run_board(launch=crash)
        self.restart()
        self.gh.add(8, 6, envelope(6))

        def recover(args, batch, adopting, submitted):
            self.assertTrue(adopting)
            self.assertEqual([(w.comment_id, w.job_id, w.command_id) for w in batch], [(5, JOB, COMMAND)])
            return 0, None

        self.run_board(launch=recover, env={})
        self.assertEqual([w.comment_id for w in self.journal.read().pending.values()], [6])


class AdoptedToolingTest(IntakeCase):
    def setUp(self):
        super().setUp()
        self.journal.initialize({EVENT: 4})
        self.now = NOW

    def run_board(self, launch, env=ENV):
        return intake.board(self.journal, self.reader(), ROUTE, 'controller', [], env=env,
                            clock=lambda: self.now, launch=launch)

    FAILED = readiness.record(status='failed', host='i-0123456789abcdef0', fault='PIN_DRIFT',
                              declared_pin='a' * 40, observed_pin='b' * 40,
                              checked_at='2026-12-31T00:00:00Z')

    def adopt(self, job=JOB):
        env = {**ENV, 'OTTO_CONTROLLER_ADOPT_ONLY': '1', 'OTTO_CONTROLLER_JOB_ID': job}
        return intake.board(self.journal, self.reader(), ROUTE, 'controller', [], env=env,
                            clock=lambda: self.now, launch=lambda *args: self.fail('relaunched'))

    def test_an_adopted_wake_keeps_the_tool_readiness_its_original_run_proved(self):
        self.gh.add(8, 5, envelope(5))
        code, result = self.run_board(launch=lambda *args: (0, self.FAILED))
        self.assertEqual(result['tool_readiness'], self.FAILED)
        # The receipt was lost after the journal settled; the same job is adopted.
        code, adopted = self.adopt()
        self.assertEqual((code, adopted['adopted'], adopted['woke']), (0, True, False))
        self.assertEqual(adopted['tool_readiness'], self.FAILED, 'failed stays failed')
        self.assertEqual(self.journal.read().tooling[f'board:{ROUTE.role}']['job_id'], JOB)

    def test_adoption_never_invents_readiness_for_a_job_that_proved_none_or_another_job(self):
        self.gh.add(8, 5, envelope(5))
        self.run_board(launch=lambda *args: (0, None))
        self.assertNotIn('tool_readiness', self.adopt()[1])
        self.restart()
        self.now += 400
        self.gh.add(8, 6, envelope(6))
        self.run_board(launch=lambda *args: (3, self.FAILED), env={**ENV, 'OTTO_CONTROLLER_JOB_ID': 'c' * 32})
        self.assertNotIn('tool_readiness', self.adopt()[1], 'the earlier job is not the recorded one')
        self.assertEqual(self.adopt('c' * 32)[1]['tool_readiness'], self.FAILED)

    def test_a_ledger_written_before_tooling_existed_reads_and_hashes_as_it_did(self):
        state = self.journal.read()
        self.assertNotIn(b'tooling', state.encode())
        self.assertEqual(State.decode(state.encode()).tooling, {})
        state.tooling[f'board:{ROUTE.role}'] = {'job_id': JOB, 'tool_readiness': self.FAILED}
        self.assertEqual(State.decode(state.encode()).tooling, state.tooling)
        state.tooling[f'board:{ROUTE.role}']['tool_readiness'] = {**self.FAILED, 'fault': 'x' * 400}
        with self.assertRaises(Exception):
            state.encode()


class BoardAdapterTest(IntakeCase):
    """Actual service → intake → tick subprocesses. Only gh and AWS are offline."""

    def setUp(self):
        super().setUp()
        self.journal.initialize({EVENT: 4})
        self.cfg['routes'] = [dict(role='lead', board=ROUTE.board, generation=1, session='lead-seat',
                                   run='round', binding_id='seat', trusted=['alice'], wake=True,
                                   wake_owner='controller')]
        self.config = self.bindings()
        self.gh.add(8, 5, envelope(5))
        self.executable('gh', f'''
import sys, json
if sys.argv[1] == "auth":
    print("fixture")
else:
    print("HTTP/1.1 200 OK\\n")
    print(json.dumps({self.gh.issues[8]!r} if "/comments?" in sys.argv[-1] else
                     {{"number": 8, "comments": 1, "body": "", "state": "open"}}))
''')
        aws = self.executable('aws', f'''
import sys, json, os
from pathlib import Path
request = json.loads(Path(sys.argv[-2].removeprefix("fileb://")).read_text())
action = request["action"]
with Path(__file__).with_name("calls").open("a") as out:
    print(json.dumps([action, request.get("job_id"), request.get("command_id")]), file=out)
mode = os.environ.get("TEST_FLEET")
if action == "run" or (mode == "busy" and action == "status"):
    sys.exit(1)  # reply lost
if action == "result":
    reply = dict(ok=True, instance_id=request["instance_id"], job_id=request["job_id"])
    if mode == "legacy" and not request.get("command_id"):
        reply = dict(error="Unknown action or incorrect fields")
    elif mode in ("absent", "unconfirmed"):
        reply.update(lookup=mode, command_id=None)
    else:
        failed = mode == "red"
        reply.update(lookup="terminal", status="Failed" if failed else "Success",
                     command_id="{COMMAND}", exit_code=int(failed),
                     stdout=os.environ.get("TEST_FLEET_STDOUT", ""))
else:
    reply = {{"status": {{"instance": {{"state": "running"}}}}, "ready": {{"ready": True}},
             "messages": {{"messages": []}}}}[action]
Path(sys.argv[-1]).write_text(json.dumps(reply))
''')
        self.host = 'i-0123456789abcdef0'
        os.environ.update(OTTO_AWS_BIN=str(aws), OTTO_AWS_FLEET_FUNCTION='fixture',
                          OTTO_CONTROLLER_ALLOWED_HOSTS=self.host,
                          OMP_RELEASE_PREFIX='s3://fixture/workspace/otto-controller/releases/' + 'a' * 40)
        os.environ.pop('OTTO_AWS_BEARER_FILE', None)
        self.now = NOW
        self.clock = lambda: datetime.fromtimestamp(self.now, timezone.utc)
        self.slot = _iso(self.clock())
        self.rows = [dict(id='wake', kind='once', schedule=self.slot, command=(
            f'python -m deploy.aws.controller.intake board --board {ROUTE.board} --wake lead '
            f'--host {self.host} --role lead --workspace otto --target {ROUTE.board}'))]
        self.handoff = dict(frozen_at=_iso(datetime.fromtimestamp(NOW - 1, timezone.utc)),
                            held_hosts=[], adopted=[], owed=[])
        (self.root / 'handoff.json').write_text(json.dumps(self.handoff))
        self.store = ScheduleStore(self.remote, ['wake'], clock=self.clock)
        self.addCleanup(self.store.close)
        self.start()

    def start(self):
        launcher = ShellLauncher(host_lock=self.root / 'controller.lock', receipts_dir=self.root / 'receipts',
                                 clock=self.clock)
        runner = ControllerRunner(self.rows, self.store, mode='live', holder='test', clock=self.clock,
                                  launcher=launcher, ledger=self.root / 'ledger')
        runner.bind_pulse_runner(lambda argv: {'ok': True})
        self.service = ControllerService(runner, self.handoff, adapter=lambda *args: {})
        self.addCleanup(self.service.close)

    def run_pass(self, mode):
        os.environ['TEST_FLEET'] = mode
        result, = self.service.replay(1)
        return result

    @property
    def state(self):
        return json.loads(self.service.control.read_tree()[1]['control.json'])

    @property
    def fence(self):
        return self.store.fence_for('wake').reservation('wake', self.slot)

    @property
    def calls(self):
        return [json.loads(row) for row in (self.root / 'calls').read_text().splitlines()]

    def test_refusal_spends_slot_but_releases_ask_and_never_adopts(self):
        os.environ['OTTO_CONTROLLER_ALLOWED_HOSTS'] = ''
        result = self.run_pass('refused')
        self.assertEqual((result['status'], result['returncode'], result['woke']), ('failed', 4, False))
        self.assertEqual(self.fence.state, FAILED)
        self.assertEqual(self.state['active'], {})
        self.assertEqual([w.phase for w in self.journal.read().pending.values()], ['queued'])
        self.now += 60
        self.assertEqual(self.service.replay(1), [])
        self.assertFalse((self.root / 'calls').exists())

    def test_restart_after_journal_deferral_before_fence_outcome(self):
        fence = self.store.fence_for('wake')
        with patch.object(fence, 'record_outcome', side_effect=GitCasRefused('crash')):
            with self.assertRaisesRegex(GitCasRefused, 'crash'):
                self.run_pass('busy')
        job = self.state['active']['wake']['job_id']
        state = self.journal.read()
        self.assertEqual(state.progress[digest(EVENT, 'terminal', job)], 75)
        self.assertEqual([w.phase for w in state.pending.values()], ['queued'])
        self.assertIsNone(self.fence.receipt)
        self._recover_without_launch()

    def test_restart_before_journal_claim_seals_out_a_late_writer_after_lease_expiry(self):
        with patch.object(self.service.runner.launcher, '_run', side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.run_pass('lost')
        self.assertFalse(self.journal.read().pending)
        self.assertIsNone(self.fence.receipt)
        self.now += 7200
        self._recover_without_launch()

    def _recover_without_launch(self):
        old = self.state['active']['wake']
        self.service.close()
        self.start()
        self.assertEqual(self.run_pass('green')['returncode'], 75)
        self.assertEqual(self.fence.state, DEFERRED_NO_LAUNCH)
        self.assertEqual(self.fence.no_launch_evidence['intent_id'], old['intent_id'])
        self.assertEqual(self.state['active'], {})
        self.assertEqual(self.state['schedules']['wake']['owed'], self.slot)
        self.assertFalse(self.state['held_hosts'])
        env = dict(ENV, OTTO_CONTROLLER_INTENT_ID=old['intent_id'], OTTO_CONTROLLER_JOB_ID=old['job_id'])
        with self.assertRaisesRegex(ValueError, 'already settled'):
            intake.board(self.journal, self.reader(), ROUTE, 'controller', [], env=env,
                         launch=lambda *args: self.fail('late original submitted'))
        self.now += 60
        result = self.run_pass('lost')
        self.assertNotEqual(result['job_id'], old['job_id'])
        self.assertEqual(result['status'], 'unknown')
        self.now += 60
        self.assertEqual(self.run_pass('unconfirmed')['status'], 'unknown')
        self.assertEqual(self.state['active']['wake']['job_id'], result['job_id'])
        self.now += 60
        self.assertTrue(self.run_pass('green')['adopted'])
        self.assertEqual(self.state['active'], {})
        self.assertEqual(self.fence.state, COMPLETED)
        self.assertFalse(self.journal.read().pending)
        self.assertEqual([c for c in self.calls if c[0] == 'run'], [['run', result['job_id'], None]])

    def test_deferral_rearms_then_ambiguous_submission_recovers_without_second_run(self):
        self.assertEqual(self.run_pass('busy')['returncode'], 75)
        self.assertEqual(self.fence.state, DEFERRED_NO_LAUNCH)
        self.assertEqual(self.state['schedules']['wake']['owed'], self.slot)
        self.assertEqual([w.phase for w in self.journal.read().pending.values()], ['queued'])
        self.now += 60
        result = self.run_pass('lost')
        self.assertEqual(self.fence.state, AMBIGUOUS)
        self.assertEqual(result['status'], 'unknown')
        job = result['job_id']
        self.service.close()
        self.start()
        self.now += 60
        self.assertEqual(self.run_pass('unconfirmed')['status'], 'unknown')
        self.assertEqual(self.state['active']['wake']['job_id'], job)
        self.assertEqual([w.phase for w in self.journal.read().pending.values()], ['invoking'])
        self.now += 60
        result = self.run_pass('green')
        self.assertEqual((result['status'], result['adopted'], result['woke']), ('ok', True, False))
        self.assertEqual(self.fence.state, COMPLETED)
        self.assertEqual(self.state['active'], {})
        self.assertFalse(self.journal.read().pending)
        self.assertEqual([c for c in self.calls if c[0] in ('run', 'result')],
                         [['run', job, None], ['result', job, None], ['result', job, None]])

    def marker(self, **fields):
        """The gate's readiness marker as the wake's own ``eval`` prints it: job stdout."""
        body = {"status": "ready", "declared_pin": "a" * 40, "observed_pin": "a" * 40,
                "executable": "/home/u/otto.env/otto-active/bin/otto", "workspace_root": "/home/u/otto/dev",
                "sender_ready": True, "fault": None, "checked_at": datetime.now(timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"), **fields}
        return "tick-prelude: TOOL_READINESS_JSON " + json.dumps(body, separators=(",", ":")) + "\n"

    def settle_exit_zero(self, stdout):
        """A wake that runs to ``exit 0`` and returns only ``stdout``, as the real fleet does."""
        self.run_pass('lost')
        self.now += 60
        with patch.dict(os.environ, {'TEST_FLEET_STDOUT': stdout}):
            result = self.run_pass('green')
        self.assertEqual((result['returncode'], result['status'], result['adopted']), (0, 'ok', True))
        return result

    def test_an_exit_zero_stale_tool_receipt_reaches_the_runner_as_a_tool_fault(self):
        result = self.settle_exit_zero(self.marker(
            status='failed', observed_pin='b' * 40, fault='PIN_DRIFT,PULSE_UNAVAILABLE'))
        for record in (result['tool_readiness'], self.state['schedules']['wake']['tool_readiness'],
                       self.fence.receipt['tool_readiness']):
            self.assertEqual((record['status'], record['fault'], record['host']),
                             ('failed', 'PIN_DRIFT,PULSE_UNAVAILABLE', self.host))
        self.assertTrue(readiness.is_failed(self.state['schedules']['wake']['tool_readiness']))

    def test_a_prelude_that_never_ran_verified_is_a_tool_fault_even_on_exit_zero(self):
        result = self.settle_exit_zero(self.marker() + 'prelude-missing-or-drifted-report-a-TOOL-FAULT\n')
        record = self.state['schedules']['wake']['tool_readiness']
        self.assertEqual((result['tool_readiness']['status'], record['status'], record['fault']),
                         ('failed', 'failed', 'PRELUDE_MISSING_OR_DRIFTED'))

    def test_an_exit_zero_wake_that_returned_no_marker_is_unknown_never_healthy(self):
        result = self.settle_exit_zero('check-in: ok\n')
        self.assertEqual((result['tool_readiness']['status'], result['tool_readiness']['fault']),
                         ('unknown', 'TOOL_READINESS_ABSENT'))
        self.assertFalse(readiness.is_ready(self.state['schedules']['wake']['tool_readiness']))

    def test_failed_adoption_settles_original_batch(self):
        self.run_pass('lost')
        self.now += 60
        result = self.run_pass('red')
        self.assertEqual((result['returncode'], result['adopted'], result['woke']), (3, True, False))
        self.assertEqual(self.fence.state, FAILED)
        self.assertFalse(self.journal.read().pending)
        self.assertEqual(self.state['active'], {})
        self.assertEqual(sum(call[0] == 'run' for call in self.calls), 1)

    def test_fleet_absence_spends_the_slot_without_spending_the_ask(self):
        self.run_pass('lost')
        self.now += 60
        result = self.run_pass('absent')
        self.assertEqual((result['returncode'], result['outcome']), (4, 'absent'))
        self.assertEqual(self.fence.state, FAILED)
        self.assertEqual(self.state['active'], {})
        self.assertEqual([w.phase for w in self.journal.read().pending.values()], ['queued'])
        self.assertEqual(sum(call[0] == 'run' for call in self.calls), 1)

    def legacy(self):
        job = self.run_pass('lost')['job_id']
        self.now += 60
        self.assertEqual(self.run_pass('legacy')['status'], 'unknown')
        report = self.service.tick()
        self.assertIn('lookup unsupported', report['errors'][0])
        self.assertEqual(report['held_hosts'], [self.host])
        self.assertTrue(self.state['pending'])
        self.service.close()
        return job

    def operator(self, *args):
        path = self.root / 'schedules.json'
        path.write_text(json.dumps({'schedules': self.rows}))
        pulse = self.executable('pulse', 'print("{}")')
        out = io.StringIO()
        with redirect_stdout(out):
            rc = controller_main(['--mode', 'live', '--config', str(self.config), '--schedules', str(path),
                                  '--pulse-cmd', str(pulse), '--once', '--json', *args])
        return rc, json.loads(out.getvalue() or '[]')

    def test_legacy_lambda_manual_command_is_poll_only(self):
        job = self.legacy()
        code, results = self.operator('--reconcile-command-id', f'{job}={COMMAND}')
        self.assertEqual((code, results[0]['adopted']), (0, True))
        self.assertFalse(self.journal.read().pending)
        self.assertIn(['result', job, COMMAND], self.calls)
        self.assertEqual(sum(call[0] == 'run' for call in self.calls), 1)

    def test_legacy_lambda_manual_absence_is_job_bound_and_never_relaunches(self):
        job = self.legacy()
        self.assertEqual(self.operator('--confirm-absent', 'f' * 32), (1, []))
        self.assertEqual([w.phase for w in self.journal.read().pending.values()], ['invoking'])
        before = self.calls
        code, results = self.operator('--confirm-absent', job)
        self.assertEqual((code, results[0]['reason']), (1, 'operator_confirmed_absent'))
        self.assertEqual([w.phase for w in self.journal.read().pending.values()], ['queued'])
        self.assertEqual(self.calls, before)


class InboxTest(IntakeCase):
    ROUTE = 'lead'
    NEON = 'gcp/google/gemini-4-neon'
    OPUS = 'aws/us.anthropic.claude-opus-5-6'

    def setUp(self):
        super().setUp()
        self.journal.initialize({STREAM: 2, 'inbox:123:3': 0, 'inbox:123:4': 0})
        ref = github_authority.FileCoordinationRef(self.root / 'authority.json')
        self.authority = github_authority.GitHubBackedAuthority(ref)
        self.invocations = []
        self.posts = []
        self.references = []
        # The reply model is admitted by the shared allocator, so every reply needs
        # one routing document and one isolated state file — never the operator's.
        self.routing_file = self.root / 'model-routing.yaml'
        self.state_file = self.root / 'routing-state.json'
        self.routing_file.write_text('default_route: test\nroutes:\n  test:\n    model: local/test\n')
        env = patch.dict(os.environ, OTTO_MODEL_ROUTING=str(self.routing_file),
                         OTTO_ROUTING_STATE=str(self.state_file))
        env.start()
        self.addCleanup(env.stop)

    def poll(self):
        return intake.poll_inbox(self.journal, self.reader(), self.cfg)

    def dev_policy(self, route=ROUTE):
        """Admit replies through the real dev routing and allocation documents.

        Both files are copied beside this test's throw-away ``$OTTO_ROUTING_STATE``,
        so the adapter and the assertions read exactly the policy under test.
        """
        for name in ('model-routing.yaml', 'model-allocation.yaml'):
            shutil.copy(Path(__file__).resolve().parents[2] / 'dev' / name, self.root / name)
        self.cfg['model_route'] = route

    def override(self, target='opus', route=ROUTE):
        allocation.set_override(route, target, duration='30m', reason='owner override',
                                scope=allocation.scope_key(routing.load_routing(path=self.routing_file)),
                                state_path=self.state_file)

    def test_human_forward_of_controller_alert_is_not_an_owner_instruction(self):
        self.gh.add(1, 3, MACHINE_ALERT)
        self.poll()
        self.assertFalse(self.journal.read().pending)
        self.assertEqual(self.journal.read().cursors[STREAM], 3)

    def serve(self, *, lost=False, crash=None, reply=True):
        def invoke(options, model, comment, op):
            binding = f'repo:{comment.repo_id}#issue:{comment.issue}'
            self.assertEqual(self.authority.current(binding).operation_id, op)
            self.assertEqual(self.journal.read().pending[op].phase, 'invoking')
            self.invocations.append((options, model, comment.comment_id))
            self.references.append(self.journal.read().pending[op].decision)
            if options[0] == '--resume':
                log = Path(options[1])
            else:
                log = Path(options[1]) / (options[3] + '.jsonl')
                log.write_text(json.dumps({'type': 'session', 'id': options[3], 'cwd': str(self.root)}) + '\n')
            turns = [('user', f'Owner request {op} for this thread')]
            if reply:
                turns.append(('assistant', 'private answer'))
            with log.open('a') as session:
                for role, text in turns:
                    session.write(json.dumps({'type': 'message', 'id': op + role,
                                              'message': {'role': role, 'content': text}}) + '\n')
            if crash is not None:
                raise crash('interrupted mid-invocation')  # the process dies here

        def post(target, body):
            self.posts.append(body)
            self.gh.add(target['issue'], 100, body, 'controller', SELF, 'Bot')
            if lost:
                raise TimeoutError

        return intake.serve_inbox(self.journal, self.reader(), self.cfg, self.authority,
                                  self.root, 'controller', invoke=invoke, post=post)

    def test_private_rendered_binding_runs_one_verified_native_turn_and_confirms_reply(self):
        sid = 'a4d30a9f-d5a4-4216-9ff7-5845d16407a1'
        path = self.root / 'prior.jsonl'
        path.write_text(json.dumps({'type': 'session', 'id': sid, 'cwd': str(self.root)}) + '\n')
        target = self.cfg['inbox']
        target.pop('fresh')
        target.update(session='owner-seat', binding_id='seat', run='round', generation=1,
                      trusted=['alice'], wake=True, wake_owner='controller',
                      handoff=dict(session=sid, native_id=sid, native_url=path.resolve().as_uri(),
                                   trusted=True, predecessor_stopped=False, session_compatible=True))
        config = self.bindings()
        self.gh.add(1, 3, 'verified owner question')
        self.executable('omp', '''
import json, sys
prompt = sys.stdin.read()
assert "verified owner question" in prompt
with open(sys.argv[sys.argv.index("--resume") + 1], "a") as log:
    for role, text in [("user", prompt), ("assistant", "verified private answer")]:
        print(json.dumps(dict(type="message", id=role, message=dict(role=role, content=text))), file=log)
''')
        self.executable('gh', '''
import sys
from pathlib import Path
assert sys.argv[1:4] == ["issue", "comment", "1"]
Path(__file__).with_name("reply").write_text(sys.stdin.read())
''')
        reply = self.root / 'reply'
        original = self.gh.get

        def get(endpoint, etag):
            if reply.exists() and not self.posts:
                self.posts.append(reply.read_text())
                self.gh.add(1, 100, self.posts[0], 'controller', SELF, 'Bot')
            return original(endpoint, etag)

        self.gh.get = get

        def run():
            output = io.StringIO()
            with patch.object(shared_reads, 'shared_board_reader', return_value=self.reader()), redirect_stdout(output):
                self.assertEqual(intake.main(['inbox', '--config', str(config)]), 0, output.getvalue())
            return json.loads(output.getvalue())

        self.assertEqual(run()['status'], 'held')
        self.assertFalse(reply.exists())
        target['handoff']['predecessor_stopped'] = True
        (self.root / 'intake.json').write_text(json.dumps(self.cfg))
        receipt = run()
        self.assertEqual((receipt['status'], receipt['receipt_id']), ('ok', 100))
        self.assertEqual(self.posts, [f"<!-- otto:intake:{receipt['operation_id']} -->\nverified private answer"])
        self.assertFalse(self.journal.read().pending)
        self.assertEqual(run()['status'], 'idle')
        self.assertEqual(path.read_text().count('verified owner question'), 1)

    def test_adoption_requires_owner_exact_first_line_and_allowlisted_identity(self):
        candidate = dict(INBOX, issue=3, issue_id=203)
        self.cfg['adoptions'] = [candidate]
        self.cfg['threads'] = [dict(INBOX, issue=4, issue_id=204)]
        self.gh.add(1, 3, 'act', 'alice', 88)
        self.gh.add(1, 4, '<!-- issue-channel:bot --> act')
        self.gh.add(1, 5, 'reply', 'controller', SELF)
        self.gh.add(3, 10, '/otto', 'alice', 88)
        self.gh.add(3, 11, '/otto', user_type='Bot')
        for cid, body in enumerate(['request', '/otto extra', '\n/otto', ' /otto', 'please\n/otto'], 12):
            self.gh.add(3, cid, body)
        self.assertEqual(self.poll(), 0)
        self.gh.add(3, 17, '/otto\nquestion', 'renamed', OWNER)
        self.gh.add(3, 18, 'owner follow-up')
        self.gh.add(4, 19, 'bound request')
        self.cfg['allowed_repos'] = {'other/repo': 123}
        with self.assertRaises(KeyError):
            self.poll()
        self.cfg['allowed_repos'] = {REPO: 123}
        self.assertEqual(self.poll(), 3)
        self.assertEqual({w.comment_id for w in self.journal.read().pending.values()}, {17, 18, 19})

    def test_wrong_immutable_ids_and_misdirected_page_fail_closed(self):
        self.gh.add(1, 3, 'question')
        for field in ('repo_id', 'issue_id'):
            self.cfg['inbox'] = dict(INBOX, **{field: 222})
            with self.assertRaises(ValueError):
                self.poll()
        self.cfg['inbox'] = dict(INBOX)
        self.gh.issues[1][0]['issue_url'] += '1'
        with self.assertRaises(ValueError):
            self.poll()
        self.assertEqual(self.journal.read().cursors[STREAM], 2)

    def test_restart_after_enqueue_and_lost_reply_does_not_repeat_effect(self):
        self.gh.add(1, 3, 'confidential question')
        self.poll()
        self.restart()
        self.assertEqual(self.poll(), 1)
        with self.assertRaises(TimeoutError):
            self.serve(lost=True)
        self.assertEqual(next(iter(self.journal.read().pending.values())).phase, 'sending')
        self.restart()
        self.assertEqual(self.serve()['receipt_id'], 100)
        self.assertEqual(len(self.invocations), 1)
        self.assertEqual(len(self.posts), 1)
        self.assertFalse(self.journal.read().pending)
        raw = self.journal.cas.read_tree()[1][BLOB]
        self.assertNotIn(b'confidential question', raw)
        self.assertNotIn(b'private answer', raw)
        self.assertIsNotNone(self.authority.current('repo:123#issue:1').released_at)

    def test_unsent_native_reply_resumes_after_read_failure_without_another_session(self):
        self.gh.add(1, 3, 'request')
        self.poll()
        original = intake._readback
        calls = 0

        def readback(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise board_reader.BoardReadError('offline before POST')
            return original(*args)

        with patch.object(intake, '_readback', readback), self.assertRaises(board_reader.BoardReadError):
            self.serve()
        self.assertFalse(self.posts)
        self.restart()
        self.serve()
        self.assertEqual(len(self.invocations), 1)
        self.assertEqual(len(self.posts), 1)
        self.assertTrue(self.posts[0].endswith('private answer'))
        self.assertFalse(self.journal.read().pending)

    def test_edited_request_never_runs(self):
        self.gh.add(1, 3, 'question')
        self.poll()
        self.gh.issues[1][0]['body'] = 'changed'
        with self.assertRaises(ValueError):
            self.serve()
        self.assertFalse(self.invocations)
        self.assertTrue(self.journal.read().pending)

    def test_only_one_request_and_only_with_proven_stopped_compatible_native_session(self):
        self.gh.add(1, 3, 'first')
        self.gh.add(1, 4, 'second')
        self.poll()
        sid = 'a4d30a9f-d5a4-4216-9ff7-5845d16407a1'
        path = self.root / 'prior.jsonl'
        path.write_text(json.dumps({'type': 'session', 'id': sid, 'cwd': str(self.root)}) + '\n')
        handoff = dict(session=sid, native_id=sid, trusted=True, native_url=path.resolve().as_uri(),
                       predecessor_stopped=False, session_compatible=True)
        self.cfg['inbox']['handoff'] = handoff
        self.assertEqual(self.serve()['status'], 'held')
        handoff.update(predecessor_stopped=True, session_compatible=False)
        self.assertEqual(self.serve()['status'], 'held')
        handoff.update(session_compatible=True)
        self.serve()
        self.assertEqual(self.invocations, [(['--resume', str(path.resolve())], 'local/test', 3)])
        self.assertEqual([w.comment_id for w in self.journal.read().pending.values()], [4])

    def test_a_new_reply_takes_the_decision_in_force(self):
        self.dev_policy()
        self.cfg['threads'] = [dict(INBOX, issue=4, issue_id=204)]
        self.gh.add(1, 3, 'first question')
        self.gh.add(4, 3, 'second question')
        self.poll()
        self.assertEqual(self.serve()['receipt_id'], 100)
        self.override()
        self.assertEqual(self.serve()['receipt_id'], 100)
        self.assertEqual([model for _, model, _ in self.invocations], [self.NEON, self.OPUS])
        # Only the safe digest of each admission is written down, and the override moved it.
        self.assertEqual(len(set(self.references)), 2)
        self.assertTrue(all(re.fullmatch('[0-9a-f]{64}', ref) for ref in self.references))

    def test_a_crash_between_invoke_and_reply_never_runs_or_replies_twice(self):
        self.dev_policy()
        self.gh.add(1, 3, 'question')
        self.poll()
        with self.assertRaises(TimeoutError):
            self.serve(crash=TimeoutError)
        self.restart()
        (record,) = self.journal.read().pending.values()
        self.assertEqual((record.phase, bool(record.decision)), ('invoking', True))
        self.assertEqual(self.serve()['receipt_id'], 100)
        self.assertEqual([model for _, model, _ in self.invocations], [self.NEON])
        self.assertEqual(len(self.posts), 1)
        self.assertTrue(self.posts[0].endswith('private answer'))
        self.assertFalse(self.journal.read().pending)

    def test_an_invocation_that_left_no_reply_is_never_run_again(self):
        self.dev_policy()
        self.gh.add(1, 3, 'question')
        self.poll()
        with self.assertRaises(TimeoutError):
            self.serve(crash=TimeoutError, reply=False)
        self.restart()
        with self.assertRaises(ValueError):  # nothing to reconcile: refuse, never replay
            self.serve()
        self.assertEqual(len(self.invocations), 1)
        self.assertFalse(self.posts)
        self.assertEqual(next(iter(self.journal.read().pending.values())).phase, 'invoking')

    def test_a_resumed_reply_holds_when_the_policy_moved(self):
        self.dev_policy()
        self.gh.add(1, 3, 'question')
        self.poll()
        with self.assertRaises(TimeoutError):
            self.serve(crash=TimeoutError)
        self.restart()
        self.override()
        self.assertEqual(self.serve(), {'held': 1, 'status': 'held'})
        self.assertEqual(len(self.invocations), 1)
        self.assertFalse(self.posts)
        self.assertEqual(next(iter(self.journal.read().pending.values())).phase, 'invoking')

    def test_a_crash_at_send_reconciles_without_a_second_reply(self):
        self.dev_policy()
        self.gh.add(1, 3, 'question')
        self.poll()
        with self.assertRaises(TimeoutError):
            self.serve(lost=True)
        self.restart()
        self.override()  # the posted reply is reconciled even though policy has moved
        self.assertEqual(self.serve()['receipt_id'], 100)
        self.assertEqual((len(self.invocations), len(self.posts)), (1, 1))
        self.assertFalse(self.journal.read().pending)

    def test_an_unusable_decision_refuses_rather_than_falling_back(self):
        self.dev_policy()
        allocation.pause_billing('gcp', duration='1h', state_path=self.state_file)
        self.gh.add(1, 3, 'question')
        self.poll()
        with self.assertRaises(allocation.AllocationUnavailableError):
            self.serve()
        self.assertFalse(self.invocations)
        self.assertFalse(self.posts)
        self.assertEqual(next(iter(self.journal.read().pending.values())).phase, 'queued')


class Outbox:
    def __init__(self):
        self.rows = {}
        self.confirmed = set()

    def delivered(self, key):
        return key in self.confirmed

    def enqueue(self, key, kind, source, **payload):
        self.rows.setdefault(key, (kind, source, payload))


class RenderedSessionTest(IntakeCase):
    def test_archived_registry_and_active_fleet_observations_reach_confirmed_delivery(self):
        convert = import_module('.controller.convert', _aws.__name__)
        notify = import_module('.controller.notify', _aws.__name__)
        fixtures = Path(__file__).parent / 'fixtures' / 'cutover'
        registry = json.loads((fixtures / 'registry-live.json').read_text())
        bindings = json.loads((fixtures / 'bindings.json').read_text())
        conversion = convert.load_conversion(fixtures / 'schedules-live.json', owners=bindings['owners'])
        self.journal.initialize(convert.journal_cursors(conversion, bindings, registry=registry))
        cfg = convert.build_intake(conversion, bindings, registry)
        self.assertEqual(len(cfg['monitors']), 12)
        calls, sent = [], []

        def invoke(request):
            payload = json.loads(request.payload)
            calls.append(payload)
            return {'status': 'TimedOut'} if payload['action'] == 'result' else {'files': []}

        class Destination(notify.Transport):
            def send(self, alert):
                sent.append(alert)
                return notify.SendResult(notify.CONFIRMED, remote_id=str(len(sent)))

        class EmptyBoards:
            def get_issue(self, repo, number):
                return {'comments': 0}

            def get_comments_page(self, repo, number, page):
                return []

        fleet = intake.Ec2FleetTransport(intake.Ec2FleetConfig('fixture'), invoker=invoke)
        destination = Destination()

        def sweep_and_confirm(expected):
            result = intake.monitor(self.journal, EmptyBoards(), cfg, fleet, notify)
            self.assertEqual(result['flags'], len(expected))
            pending = self.journal.read().pending
            self.assertCountEqual([w.kind for w in pending.values()], expected)
            receipts = notify.drain(transport=destination)['delivered']
            self.assertCountEqual([r['id'] for r in receipts], pending)
            self.assertEqual(intake.monitor(self.journal, EmptyBoards(), cfg, fleet, notify)['flags'], 0)
            self.assertFalse(self.journal.read().pending)
            self.assertTrue(pending.keys() <= self.journal.read().done.keys())

        with patch.dict(os.environ, OTTO_CONTROLLER_STATE_DIR=str(self.root)):
            sweep_and_confirm(['complete', 'crash'])
            self.assertFalse(calls)
            self.assertCountEqual([a['body'].split()[-1] for a in sent],
                                  [s['session_id'] for s in registry['sessions']])
            ec2 = next(s for s in registry['sessions'] if s['kind'] == 'ec2')
            ec2.update(status='running', job_id=JOB, command_id=COMMAND)
            binding = bindings['monitors']['mon-aa39563fc2c5']
            binding.update(target='ec2', job_id=JOB, command_id=COMMAND)
            cfg = convert.build_intake(conversion, bindings, registry)
            sweep_and_confirm(['timeout'])
            self.assertEqual(calls, [dict(action='result', instance_id=ec2['instance_id'], job_id=JOB,
                                          command_id=COMMAND), dict(action='outputs', job_id=JOB)])
            self.assertIn(JOB, sent[-1]['body'])


class MonitorTest(IntakeCase):
    def setUp(self):
        super().setUp()
        self.journal.initialize({'mon-a': 10, 'mon-b': 12, 'mon-c': 0})
        base = dict(kind='board', repository=REPO, issue=8, run='round', trusted=['alice'])
        self.cfg['monitors'] = [dict(base, id='mon-a'), dict(base, id='mon-b'),
                                dict(id='mon-c', kind='session', instance_id='host', job_id=JOB,
                                     command_id=COMMAND)]
        self.outbox = Outbox()
        self.status = 'InProgress'
        self.outputs_read = []

    def poll_result(self, job, host, command):
        self.assertEqual((job, host, command), (JOB, 'host', COMMAND))
        return {'status': self.status, 'stdout': 'sensitive output'}

    def outputs(self, job):
        self.outputs_read.append(job)
        return {'files': ['sensitive file name']}

    def monitor(self):
        return intake.monitor(self.journal, self.reader(), self.cfg, self, self.outbox)

    def test_forwarded_controller_alert_is_not_reflagged(self):
        self.gh.add(8, 15, MACHINE_ALERT)
        self.monitor()
        self.assertFalse(self.outbox.rows)
        self.assertEqual(self.journal.read().cursors['mon-a'], 15)

    def test_sweep_shared_conditional_pages_distinct_cursors_and_rebuild_outbox(self):
        for cid, text in enumerate(['historic HOLD', 'P0 outage', 'handover', 'milestone', 'STATUS',
                                    'thanks', '<!-- otto:alert --> HOLD'], 10):
            self.gh.add(8, cid, text, 'outsider', 2)
        self.gh.add(8, 17, 'BLOCKED', 'controller', SELF)
        self.gh.add(8, 18, 'HOLD', TRUSTED, 3, 'Bot')
        self.status = 'TimedOut'
        self.monitor()
        self.assertEqual(len(self.gh.requests), 2)
        self.assertCountEqual([row[0] for row in self.outbox.rows.values()], ['urgent', 'info', 'timeout'])
        info = next(row[2] for row in self.outbox.rows.values() if row[0] == 'info')
        self.assertEqual(info['body'].count('#issuecomment-'), 3)
        self.assertEqual(self.outputs_read, [JOB])
        self.assertNotIn('sensitive', self.journal.cas.read_tree()[1][BLOB].decode())
        self.assertEqual(self.journal.read().cursors['mon-a'], 18)
        ids = set(self.outbox.rows)
        self.outbox = Outbox()
        self.monitor()
        self.assertEqual(ids, set(self.outbox.rows))
        self.assertTrue(all(etag for _, etag in self.gh.requests[2:]))
        self.outbox.confirmed.update(ids)
        self.monitor()
        self.assertFalse(self.journal.read().pending)
        self.assertEqual(self.outputs_read, [JOB])

    def test_rejected_enqueue_keeps_original_cursor_and_pending_debt(self):
        self.gh.add(8, 11, 'OWNER DECISION')
        with patch.object(self.outbox, 'enqueue', side_effect=OSError):
            with self.assertRaises(OSError):
                self.monitor()
        self.assertEqual(self.journal.read().cursors['mon-a'], 10)
        self.assertTrue(self.journal.read().pending)
        self.restart()
        self.monitor()
        self.assertEqual(len(self.outbox.rows), 1)

    def test_failed_page_leaves_cursors_but_cannot_mask_a_timed_out_session(self):
        self.gh.fail_page = 1
        self.status = 'TimedOut'
        with self.assertRaises(board_reader.BoardReadError):
            self.monitor()
        self.assertEqual([row[0] for row in self.outbox.rows.values()], ['timeout'])
        self.assertEqual(self.journal.read().cursors, {'mon-a': 10, 'mon-b': 12, 'mon-c': 0})

    def test_trusted_receipts_have_one_sweep_to_arrive_and_crashes_page(self):
        self.gh.add(8, 11, envelope(11, kind='DECISION', expect='result'))
        self.status = 'Failed'
        self.monitor()
        self.assertEqual([row[0] for row in self.outbox.rows.values()], ['crash'])
        self.gh.add(8, 12, envelope(12, kind='ACK', reply_to='m-11'), 'outsider', 5)
        self.monitor()
        self.assertCountEqual([row[0] for row in self.outbox.rows.values()], ['crash', 'receipt'])


if __name__ == '__main__':
    unittest.main()
