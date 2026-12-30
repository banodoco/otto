"""Expected work keeps its debt until the exact attempt has verified progress."""
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import unittest

from otto.pulse_render import _expected_dispatch_lines
from otto.pulse_expected import (DispatchEvidence, ExpectedDispatch, ExpectedDispatchSnapshot,
                                 expected_dispatch_visibility, reduce_expected_dispatches)


def at(hour, minute, second=0):
    return datetime(2026, 12, 29, hour, minute, second, tzinfo=timezone.utc)


REPO = 'banodoco/astrid-dev'
RUN = 'release-19'
SCOPE = 'task:142/R1.12'
DISPATCHER = 'steerable-motion-orchestrator'
RELEASE = 'https://github.com/banodoco/astrid-dev/issues/4871#issuecomment-8195015788'
INCIDENT = 'https://github.com/banodoco/astrid-dev/issues/4871#issuecomment-8198243301'
ACK = 'https://github.com/banodoco/astrid-dev/issues/4871#issuecomment-8192592609'
OLD = 'steerable-motion-142-R1.12-1'
NEW = 'steerable-motion-142-R1.12-2'
MISSED = at(16, 50, 45)
REFUSED = at(19, 54, 57)
ARCHIVED = at(20, 3, 45)
ISSUED = at(16, 39, 52)
INCIDENT_EXPECTATION = ExpectedDispatch(
    '142/R1.12-installed-journey', SCOPE, RUN, REPO, DISPATCHER, ISSUED, MISSED,
    binding=OLD, blocker='retained_receipt', refs=(RELEASE, INCIDENT), missed_at=MISSED)


def observation(item, kind, when, ref, actor='runner-monitor'):
    return DispatchEvidence(item.expectation_id, item.scope, item.run, item.repo,
                            item.binding, actor, when, kind, ref)


def read(when, *items, evidence=(), complete=True, ttl=timedelta(minutes=5)):
    return ExpectedDispatchSnapshot(when, when + ttl, complete, items, evidence,
                                    frozenset({'runner-monitor', '@evidence-reviewer',
                                               '@dispatcher-login', 'worker-login'}))


def finding(snapshot, *, end=None):
    item, = reduce_expected_dispatches(snapshot, end=end or snapshot.observed_at)
    return item


class ExpectedDispatchTests(unittest.TestCase):
    def test_steerable_motion_142_r112_remains_open_across_archive_and_retry(self):
        # The 19:54:57Z first-in-permit refusal and 20:03:45Z receipt archive
        # are both recorded in #4871/8198243301. The released -1 handoff was
        # never taken by its 16:50:45Z deadline (#4871/8195015788).
        refused = finding(read(REFUSED, INCIDENT_EXPECTATION))
        self.assertEqual(refused.state, 'open')
        self.assertEqual(refused.reason, 'A retained receipt prevents retry')
        self.assertTrue(refused.open)
        self.assertEqual(refused.dispatcher, DISPATCHER)
        self.assertIn(INCIDENT, refused.refs)

        archived = replace(INCIDENT_EXPECTATION, binding='', blocker=None)
        released = finding(read(ARCHIVED, archived))
        self.assertEqual(released.reason, 'No worker is assigned')
        self.assertTrue(released.open)
        self.assertEqual(released.expectation_id, refused.expectation_id)
        self.assertEqual(released.due_at, MISSED)
        self.assertEqual(released.missed_at, MISSED)

        # The note expected a retry at 20:12Z or 20:16Z. Admission, start and
        # progress below are hypothetical to test the transition after that note.
        retried = replace(archived, binding=NEW, refs=(RELEASE, INCIDENT, ACK))
        sibling = replace(retried, expectation_id='107/R1.6',
                          scope='task:107/R1.6', binding='steerable-motion-107-R1.6')
        sibling_start = observation(sibling, 'start', at(20, 5), '107 runtime proof')
        sibling_progress = observation(sibling, 'progress', at(20, 11), '107 progress proof')
        wrong_holder = observation(INCIDENT_EXPECTATION, 'start', at(20, 12), 'previous holder')
        at_retry = read(at(20, 12), retried, evidence=(wrong_holder, sibling_start, sibling_progress))
        still_open = finding(at_retry)
        self.assertEqual(still_open.state, 'open')
        self.assertEqual(still_open.due_at, MISSED)
        self.assertEqual(still_open.binding, NEW)
        self.assertTrue(still_open.open)

        start = observation(retried, 'start', at(20, 13), '142 runtime proof')
        running = finding(replace(at_retry, observed_at=at(20, 13), evidence=(start, sibling_progress)))
        self.assertEqual(running.state, 'running')
        self.assertTrue(running.open)
        self.assertEqual(running.progress_ref, '')

        progress = observation(retried, 'progress', at(20, 14), '142 progress proof', 'app/evidence-reviewer')
        recovered = finding(read(at(20, 15), retried, evidence=(start, progress)))
        self.assertEqual(recovered.state, 'recovered')
        self.assertFalse(recovered.open)
        self.assertEqual(recovered.expectation_id, refused.expectation_id)
        self.assertEqual(recovered.missed_at, MISSED)
        self.assertEqual(recovered.progress_ref, '142 progress proof')
        self.assertEqual(recovered.progress_at, at(20, 14))
        self.assertIn('142 runtime proof', recovered.refs)

    def test_fresh_no_start_distinguishes_each_limiting_check(self):
        for blocker, text in {
            'no_worker': 'No worker is assigned',
            'schedule_disabled': 'The dispatch schedule is disabled',
            'permit_expired': 'The launch permit has expired',
            'dirty_checkout': 'The dispatch checkout is dirty',
            'missed_handoff': 'The dispatch handoff was missed',
            'stale_reservation': 'A stale reservation prevents dispatch',
        }.items():
            with self.subTest(blocker=blocker):
                item = replace(INCIDENT_EXPECTATION, binding='', blocker=blocker)
                result = finding(read(REFUSED, item))
                self.assertEqual((result.open, result.reason), (True, text))
                self.assertTrue(result.action)

    def test_incomplete_stale_and_pre_deadline_observations_hold_unknown(self):
        item = replace(INCIDENT_EXPECTATION, missed_at=None)
        for snapshot, end in (
            (read(REFUSED, item, complete=False), REFUSED),
            (read(REFUSED, item), at(20, 2)),
            (read(at(16, 50), item), at(16, 51)),
        ):
            with self.subTest(snapshot=snapshot, end=end):
                result = finding(snapshot, end=end)
                self.assertEqual(result.state, 'unknown')
                self.assertTrue(result.open)
                self.assertIsNone(result.missed_at)
                self.assertIn('evidence is missing', result.reason)
        self.assertFalse(expected_dispatch_visibility(None, end=REFUSED))
        self.assertFalse(expected_dispatch_visibility(read(REFUSED, item, item), end=REFUSED))
        self.assertEqual(finding(read(REFUSED, item, item)).state, 'unknown')
        self.assertEqual(reduce_expected_dispatches(read(REFUSED, item), end=at(17, 0)), ())

    def test_future_ineligible_and_bounded_intentional_holds_are_not_misses(self):
        item = replace(INCIDENT_EXPECTATION, missed_at=None)
        self.assertEqual(reduce_expected_dispatches(read(REFUSED), end=REFUSED), ())
        ineligible = replace(item, eligible=False)
        self.assertEqual(reduce_expected_dispatches(read(REFUSED, ineligible), end=REFUSED), ())
        future = replace(item, due_at=at(20, 12))
        pending = finding(read(REFUSED, future))
        self.assertEqual(pending.state, 'pending')
        self.assertFalse(pending.open)
        held = replace(item, hold_reason='Independent approval is pending', hold_until=at(20, 5))
        self.assertEqual(finding(read(REFUSED, held)).state, 'held')
        self.assertEqual(finding(read(at(20, 5), held)).state, 'open')
        self.assertEqual(finding(read(REFUSED, replace(held, refs=()))).state, 'open')

    def test_start_and_progress_must_match_current_scope_binding_and_verifiers(self):
        item = replace(INCIDENT_EXPECTATION, binding=NEW, blocker=None,
                       dispatcher_actor='dispatcher-login', binding_actor='worker-login')
        start = observation(item, 'start', at(20, 12), 'runtime receipt')
        progress = observation(item, 'progress', at(20, 13), 'scoped progress receipt')
        changes = (
            {'scope': 'task:107/R1.6'}, {'run': 'r19-steerable-motion'}, {'repo': 'banodoco/otto'},
            {'expectation_id': 'a different expectation'}, {'binding': OLD},
            {'actor': 'untrusted'}, {'actor': 'app/dispatcher-login[bot]'}, {'actor': '@worker-login'},
            {'observed_at': at(20, 11)}, {'observed_at': at(20, 15)}, {'ref': start.ref},
        )
        for changeset in changes:
            with self.subTest(changeset=changeset):
                result = finding(read(at(20, 14), item, evidence=(start, replace(progress, **changeset))))
                self.assertEqual(result.state, 'running')
                self.assertTrue(result.open)
                self.assertEqual(result.progress_ref, '')
        no_start = finding(read(at(20, 14), item, evidence=(progress,)))
        self.assertEqual(no_start.state, 'open')
        prior_start = replace(start, observed_at=at(16, 38))
        self.assertEqual(finding(read(at(20, 14), item, evidence=(prior_start, progress))).state, 'open')

    def test_on_time_execution_does_not_create_missed_history(self):
        item = replace(INCIDENT_EXPECTATION, binding=OLD, blocker=None, missed_at=None)
        start = observation(item, 'start', at(16, 40), 'runtime receipt')
        progress = observation(item, 'progress', at(16, 44), 'scoped progress receipt')
        running = finding(read(REFUSED, item, evidence=(start,)))
        self.assertEqual(running.state, 'running')
        self.assertFalse(running.open)
        result = finding(read(REFUSED, item, evidence=(start, progress)))
        self.assertEqual(result.state, 'recovered')
        self.assertIsNone(result.missed_at)

    def test_checked_temporal_and_task_identity_contract(self):
        with self.assertRaises(ValueError):
            replace(INCIDENT_EXPECTATION, scope='project:142')
        with self.assertRaises(ValueError):
            replace(INCIDENT_EXPECTATION, due_at=at(16, 20))
        with self.assertRaises(ValueError):
            replace(INCIDENT_EXPECTATION, issued_at=ISSUED.replace(tzinfo=None))


def row(result):
    """The finding as the Pulse document carries it."""
    data = asdict(result)
    for key in ('issued_at', 'due_at', 'missed_at', 'progress_at', 'hold_until'):
        data[key] = data[key].isoformat() if data[key] is not None else None
    return data


def render(*findings, checkpoints=()):
    document = {'expected_dispatch_coverage': 'complete', 'omitted': {},
                'expected_dispatches': [row(item) for item in findings],
                'checkpoints': list(checkpoints)}
    return '\n'.join(_expected_dispatch_lines(document, False))


class FrontierRenderTests(unittest.TestCase):
    def test_a_never_taken_handoff_is_bound_but_neither_accepted_nor_started(self):
        text = render(finding(read(REFUSED, INCIDENT_EXPECTATION)))
        self.assertRegex(text, r'frontier\s+1 eligible · 0 accepted · 0 verified starts · 1 bound')

    def test_a_witnessed_start_counts_while_a_blocker_is_still_active(self):
        blocked = replace(INCIDENT_EXPECTATION, binding=NEW, blocker='dirty_checkout')
        start = observation(blocked, 'start', at(19, 40), '142 runtime proof')
        result = finding(read(REFUSED, blocked, evidence=(start,)))
        self.assertEqual((result.state, result.open, result.start_ref),
                         ('open', True, '142 runtime proof'))
        self.assertRegex(render(result), r'1 eligible · 0 accepted · 1 verified starts · 1 bound')

    def test_only_a_landed_merged_card_is_an_acceptance(self):
        taken = replace(INCIDENT_EXPECTATION, binding=NEW, blocker=None)
        start = observation(taken, 'start', at(19, 40), 'start proof')
        progress = observation(taken, 'progress', at(19, 45), 'progress proof')
        recovered = finding(read(REFUSED, taken, evidence=(start, progress)))
        landed = {'card': 'R1.12', 'project': 'project:142', 'state': 'landed', 'pr': 'acme/otto#9'}
        other = replace_state(landed, card='R1.13')
        for points, accepted in (((), 0), ((replace_state(landed, state='started'),), 0),
                                 ((replace_state(landed, pr=None),), 0), ((other,), 0),
                                 ((landed,), 1), ((replace_state(landed, card='142/R1.12'),), 1)):
            with self.subTest(points=points):
                self.assertRegex(render(recovered, checkpoints=points),
                                 rf'1 eligible · {accepted} accepted · 1 verified starts')

    def test_a_start_witnessed_before_the_deadline_or_during_a_hold_is_kept(self):
        early = replace(INCIDENT_EXPECTATION, binding=NEW, blocker=None, missed_at=None,
                        due_at=REFUSED + timedelta(hours=1))
        held = replace(early, hold_reason='Waiting for the lease', refs=('lease:42',),
                       hold_until=REFUSED + timedelta(hours=2), due_at=ISSUED + timedelta(minutes=5))
        for item, state in ((early, 'pending'), (held, 'held')):
            with self.subTest(state):
                start = observation(item, 'start', at(19, 40), 'early start proof')
                result = finding(read(REFUSED, item, evidence=(start,)))
                self.assertEqual((result.state, result.start_ref), (state, 'early start proof'))
                self.assertRegex(render(result), r'1 eligible · 0 accepted · 1 verified starts')
        # Observed before the deadline but read after it: unknown, yet the start stands.
        soon = replace(early, due_at=REFUSED + timedelta(minutes=1))
        start = observation(soon, 'start', at(19, 40), 'early start proof')
        result = finding(read(REFUSED, soon, evidence=(start,)), end=REFUSED + timedelta(minutes=2))
        self.assertEqual((result.state, result.start_ref), ('unknown', 'early start proof'))
        # Missing coverage cannot witness a start, so an unreadable inventory reports none.
        stale = read(REFUSED, replace(early, due_at=ISSUED + timedelta(minutes=5), missed_at=None),
                     complete=False, evidence=(observation(early, 'start', at(19, 40), 'p'),))
        self.assertEqual(finding(stale).start_ref, '')

    def test_the_oldest_actionable_row_skips_holds_and_scope_labels(self):
        held = replace(INCIDENT_EXPECTATION, expectation_id='old-held', scope='task:142/R1.1',
                       binding='', blocker=None, hold_reason='Waiting for the lease', refs=('lease:42',),
                       hold_until=REFUSED + timedelta(hours=2), missed_at=None,
                       due_at=ISSUED + timedelta(minutes=5))
        newer = replace(INCIDENT_EXPECTATION, expectation_id='newer', scope='task:142/R1.2',
                        binding='', blocker=None, missed_at=None, due_at=ISSUED + timedelta(hours=1),
                        refs=('lane:steerable-motion', 'permit:abc', 'schedule:sm-lane-dispatch', RELEASE))
        snapshot = read(REFUSED, held, newer)
        results = reduce_expected_dispatches(snapshot, end=REFUSED)
        self.assertEqual({item.expectation_id: item.state for item in results},
                         {'old-held': 'held', 'newer': 'open'})
        self.assertIn(f'oldest 142/R1.2 · expected by 29 Dec 17:39Z · proof {RELEASE}',
                      ' '.join(render(*results).split()))


def replace_state(point, **changes):
    return {**point, **changes}
