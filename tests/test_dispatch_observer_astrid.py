"""Exercise the observational Astrid adapter with the real reader's data shapes."""
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch


PATH = Path(__file__).resolve().parents[1] / 'examples' / 'dispatch-observer' / 'astrid.py'
SPEC = importlib.util.spec_from_file_location('astrid_dispatch_observer', PATH)
observer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(observer)

REPO = 'banodoco/astrid-dev'
LANE = 'steerable-motion'
RUN = 'release-19'
OLD = 'steerable-motion-142-R1.12-1'
SIBLING = 'steerable-motion-107-R1.6'
BRIEF = Path('releases/18/briefs/steerable-motion.md')
RECEIPT = 'https://github.com/banodoco/astrid-dev/issues/4871#issuecomment-8198243301'
BRIEF_TEXT = 'current lane brief'


def at(hour, minute, second=0):
    return datetime(2026, 12, 29, hour, minute, second, tzinfo=timezone.utc)


def attempt(plan, card, holder, status, **fields):
    return dict(plan=plan, card=card, holder=holder, status=status, lane=LANE, repo=REPO,
                paths=['plans/142-pack-relationships/tasks.md'], board=RECEIPT, **fields)


class AstridDispatchObserverTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.args = SimpleNamespace(
            lane=LANE, run=RUN, state_dir=root / 'never-created', permit=root / 'permit.json',
            schedules=root / 'schedules.json', schedule_id='sm-lane-dispatch',
            native_schedule_id='sm-native-parent', dispatch_checkout=root, valid_for=300,
            start_within=120, dispatcher='steerable-motion-orchestrator')
        self.ready = [(142, 'R1.12', 'X')]
        self.held = []
        self.attention = []
        self.receipts = []
        self.rules = {'state': 'running', 'go': 'owner release activation'}
        self.permit = dict(session='steerable-motion-deployer', activation=RECEIPT,
                           expires=at(21, 0).isoformat(),
                           brief_sha256=hashlib.sha256(BRIEF_TEXT.encode()).hexdigest(),
                           cards={'142/R1.12': dict(repo=REPO, paths=['plans/142-pack-relationships'],
                                                     retry_after=OLD)})
        self.dispatch = SimpleNamespace(
            ROOT=root, scope=lambda args: (BRIEF, BRIEF_TEXT, self.rules),
            lane_dispatcher=lambda text: {'session': 'steerable-motion-deployer'},
            dispatch_mode=lambda text, dispatcher: 'programmatic',
            permit_cards=lambda permit: permit.get('cards', {}),
            check_routes=lambda permit: None, check_grant_ready=lambda permit: None,
            permit_identity=lambda permit: {k: v for k, v in permit.items() if k != 'expires'},
            repository_identity=lambda path: REPO, runner=SimpleNamespace(RECORDS_PROOF_REPO=REPO),
            load_workspace=lambda *a, **k: object(), receipts=lambda state_dir: self.receipts,
            ACTIVE={'CLAIMED', 'RUNNING', 'RECONCILE'}, attempt_rows=lambda row: (row,),
            runner_state=lambda row: row.get('runner_state', 'alive'),
            modal=SimpleNamespace(liveness=lambda runner: 'alive', GONE='gone'),
            spent_deliveries=lambda rows: {},
            landing_card=lambda *a: False, pushes_nothing_card=lambda *a: False,
            card_route=lambda workspace, plan, card: 'N', context=lambda plan: plan,
            dispatcher_claim=lambda *a: False, ready_grant=lambda *a: self.permit['grant_defaults'],
            other_repositories=lambda grant: grant.get('also', {}),
            native_handoff=lambda row, now: row['native'], transport=lambda permit, route: 'native',
            grant_paths=lambda part: part['paths'],
            overlaps=lambda left, right: any(
                a == b or a in Path(b).parents or Path(b) in Path(a).parents
                for a in map(Path, left) for b in map(Path, right)),
            dev=SimpleNamespace(_dev_reads_once=nullcontext, _dev_task_ready_lines=self._read_ready))

    def _read_ready(self, workspace, args):
        args.attention.extend(self.attention)
        for plan, card, route in self.ready:
            self.assertFalse(args.dispatch_filter(plan, card, route))
        return self.held + ['2 held, 0 admitted']

    def _observe(self, now, *, enabled=True, native_enabled=True, dirty=False):
        self.args.permit.write_text(json.dumps(self.permit))
        self.args.schedules.write_text(json.dumps({'schedules': [
            dict(id='sm-lane-dispatch', enabled=enabled),
            dict(id='sm-native-parent', enabled=native_enabled)]}))
        with patch.object(observer, '_dirty', return_value=dirty):
            return observer.observe(self.dispatch, self.args, now=now)

    def test_retained_steerable_motion_retry_and_healthy_sibling(self):
        self.receipts[:] = [
            attempt(142, 'R1.12', OLD, 'RECONCILE', waiting_since=at(16, 40, 43).isoformat(),
                    prompt='/state/prompt.txt', transport='native',
                    native=dict(state='timed-out', take_deadline=at(16, 50, 45).isoformat())),
            attempt(107, 'R1.6', SIBLING, 'RUNNING')]
        self.permit['cards']['107/R1.6'] = dict(repo=REPO, paths=['plans/107-other'])
        self.held += [f'HELD [107] R1.6 by {SIBLING} chat: native base: abc state: active act-on: {RECEIPT}']
        refused = self._observe(at(19, 54, 57))
        self.assertTrue(refused['complete'])
        by_scope = {row['scope']: row for row in refused['expectations']}
        bad, sibling = by_scope['task:142/R1.12'], by_scope['task:107/R1.6']
        self.assertTrue(bad['retained_receipt'])
        self.assertEqual(bad['binding'], OLD)
        self.assertEqual(bad['due_at'], at(16, 50, 45).isoformat())
        self.assertEqual(bad['dispatcher'], 'steerable-motion-orchestrator')
        self.assertFalse(sibling['retained_receipt'])
        self.assertEqual(sibling['binding'], SIBLING)

        self.receipts.pop(0)
        after_archive = self._observe(at(20, 3, 45))
        still_expected = next(row for row in after_archive['expectations'] if row['scope'] == 'task:142/R1.12')
        self.assertEqual(still_expected['expectation_id'], bad['expectation_id'])
        self.assertEqual(still_expected['binding'], '')
        self.assertFalse(still_expected['retained_receipt'])
        self.assertNotIn('evidence', after_archive)

    def test_never_run_capacity_and_disabled_native_schedule_do_not_hide_frontier(self):
        self.ready += [(141, 'EX-3', 'N')]
        self.permit['cards']['141/EX-3'] = dict(repo='banodoco/astrid-app', paths=['src'])
        result = self._observe(at(20, 4), native_enabled=False, dirty=True)
        self.assertTrue(result['complete'])
        self.assertFalse(self.args.state_dir.exists())
        steady, native = result['expectations']
        self.assertEqual((steady['scope'], native['scope']), ('task:141/EX-3', 'task:142/R1.12'))
        self.assertTrue(steady['schedule_enabled'])
        self.assertFalse(native['schedule_enabled'])
        self.assertTrue(native['dirty_checkout'])
        self.assertEqual(native['binding'], '')
        self.assertEqual(native['due_at'], at(20, 6).isoformat())

    def test_missed_native_take_and_stale_cross_card_path_reservation(self):
        self.receipts[:] = [
            attempt(142, 'R1.12', OLD, 'RUNNING', waiting_since=at(16, 40, 43).isoformat(),
                    prompt='/state/prompt.txt', transport='native',
                    native=dict(state='timed-out', take_deadline=at(16, 50, 45).isoformat())),
            attempt(107, 'R1.6', SIBLING, 'RUNNING', runner_state='gone')]
        del self.permit['cards']['142/R1.12']['retry_after']
        self.permit['expires'] = at(19, 0).isoformat()
        result = self._observe(at(20, 0))['expectations'][0]
        self.assertTrue(result['handoff_missed'])
        self.assertTrue(result['stale_reservation'])
        self.assertEqual(result['permit_expires_at'], at(19, 0).isoformat())

    def test_native_parent_admission_deferred_only_on_the_matching_schedule(self):
        self.permit['first'] = '142/R1.12'
        passes = self.args.state_dir / 'passes'
        passes.mkdir(parents=True)
        self.args.latest_pass = passes / 'lane-steerable-motion-20261229T201604858284Z.log'
        self.args.latest_pass.write_text('{"deferred": "admission busy, retry next pass", "lock_holder_pid": 2385032}')
        self.args.pass_schedule_id = 'sm-lane-dispatch'
        self.assertFalse(self._observe(at(20, 17))['expectations'][0]['admission_busy'])
        self.args.pass_schedule_id = 'sm-native-parent'
        observed = self._observe(at(20, 17))['expectations'][0]
        self.assertTrue(observed['admission_busy'])
        self.assertNotIn(str(self.args.state_dir.parent), json.dumps(observed))
        self.assertIn('dispatch-pass:' + self.args.latest_pass.name, observed['refs'])
        self.assertFalse(self._observe(at(20, 30))['expectations'][0]['admission_busy'])

    def test_ready_card_uncovered_by_permit_remains_visible(self):
        self.permit['cards'].clear()
        self.dispatch.dev._dev_task_row = lambda ctx, card: {}
        self.dispatch.card_repositories = lambda ctx, row: ['astrid-dev']
        row, = self._observe(at(20, 4))['expectations']
        self.assertEqual(row['repo'], REPO)
        self.assertFalse(row['grant_present'])
        self.assertEqual(row['binding'], '')

    def test_same_holder_recovery_has_distinct_evidence_identity(self):
        self.receipts[:] = [attempt(142, 'R1.12', OLD, 'RUNNING', recovery=1)]
        row, = self._observe(at(20, 4))['expectations']
        self.assertEqual(row['binding'], OLD + ':recovery:1')

    def test_paused_or_incomplete_inventory_is_explicit(self):
        self.rules['release_hold'] = 'Release paused'
        self.assertEqual(self._observe(at(20, 4))['expectations'], [])
        del self.rules['release_hold']
        self.attention.append('CHECK [107] R1.6: GitHub REST refused HTTP 403')
        self.assertFalse(self._observe(at(20, 4))['complete'])

    def test_attempt_projection_is_optional_and_separate_from_frontier_coverage(self):
        # A retained failure can be absent from READY. A sibling with no
        # worker is still present, including when a receipt is unreadable.
        self.ready[:] = [(141, 'EX-3', 'N')]
        self.permit['cards']['141/EX-3'] = dict(repo='banodoco/astrid-app', paths=['src'])
        receipt = attempt(142, 'R1.12', OLD, 'RECONCILE', transport='native')
        self.receipts[:] = [receipt]
        self.assertNotIn('native_attempts', self._observe(at(20, 20)))
        self.args.include_attempts = True
        unavailable = self._observe(at(20, 20))
        self.assertFalse(unavailable['native_attempts']['complete'])
        self.assertTrue(unavailable['complete'])
        self.assertEqual(unavailable['expectations'][0]['scope'], 'task:141/EX-3')

        def inspect(folder, item, **scope):
            self.assertEqual(folder, self.args.state_dir)
            self.assertIs(item, receipt)
            self.assertEqual(scope, dict(lane=LANE, run=RUN, observed_at=at(20, 20), valid_until=at(20, 25)))
            payload = Path(__file__).parent / 'fixtures/pulse_recovery/native-exit-v1.json'
            raw = payload.read_bytes().rstrip(b'\n')
            return dict(source_digest=hashlib.sha256(raw).hexdigest(), observation=json.loads(raw))

        self.dispatch.observe_attempt = inspect
        result = self._observe(at(20, 20))
        self.assertTrue(result['native_attempts']['complete'])
        exported, = result['native_attempts']['rows']
        self.assertEqual(exported['source_digest'], '23ec88a2df973d6eaf3acb0bbeac1d3fa481b29959153dba5d6c6b60489c4336')
        self.assertNotIn('evidence', result)
        self.receipts.append(dict(receipt))
        self.assertFalse(self._observe(at(20, 20))['native_attempts']['complete'])
        self.receipts.pop()

        def lost(*args, **kwargs):
            raise ValueError('/private/never-export')

        self.dispatch.observe_attempt = lost
        failed = self._observe(at(20, 20))
        self.assertFalse(failed['native_attempts']['complete'])
        self.assertNotIn('private', json.dumps(failed))
        self.assertTrue(failed['complete'])
