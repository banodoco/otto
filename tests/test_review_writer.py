import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from otto.packs.boards.reviews import (active_pass, checkpoint, decode_reviews, freeze, history,
                                      response_deferred, settle, stage_pass, stage_response)


def findings(tag, count, size):
    """One pass's findings, sized through a field the board compact keeps."""
    return [{'id': f'{tag}-{index}', 'occurrence': 'o', 'revision': tag,
             'spec': {'target': 'task:' + 'x' * size}} for index in range(count)]


class ReviewWriterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict(os.environ, {'XDG_STATE_HOME': str(self.root / 'state')})
        env.start()
        self.addCleanup(env.stop)
        self.binding = dict(workspace='w', run='r', role='worker', actor='worker',
                            session='s', slot='slot-1', repo='acme/repo', issue=1,
                            assignment='worker', scope='lane', generation=1, parent='lead')

    def test_frozen_batch_retry_and_late_answer(self):
        b, root = self.binding, self.root
        receipt = {'id': 'pass', 'at': '2026-01-01T00:00:00Z', 'complete': False,
                   'items': [{'id': 'f', 'occurrence': 'o', 'revision': 'v', 'evidence': 'large'}]}
        self.assertEqual(history(root, b), [])
        self.assertFalse((root / 'state').exists())
        stage_pass(root, b, receipt)
        stage_response(root, b, {'id': 'f', 'did': 'fixed\nREQUEST: inject'})
        self.assertEqual(active_pass(root, b), receipt)
        snapshot = freeze(root, b, 'check-in: line')
        self.assertEqual(decode_reviews(snapshot['body'])['receipt']['items'],
                         [{'id': 'f', 'occurrence': 'o', 'revision': 'v'}])
        self.assertNotIn('\nREQUEST: inject', snapshot['body'])
        stage_response(root, b, {'id': 'f', 'did': 'later'})
        self.assertEqual(freeze(root, b, 'check-in: line'), snapshot)
        with self.assertRaisesRegex(ValueError, 'different content'):
            freeze(root, b, 'check-in: changed')
        settle(root, b, 'https://github.com/acme/repo/issues/1#issuecomment-2')
        next_batch = freeze(root, dict(b, slot='slot-2'), 'check-in: next')
        self.assertEqual(decode_reviews(next_batch['body'])['responses'], [{'id': 'f', 'did': 'later'}])
        self.assertTrue(history(root, b)[0]['completed'])
        self.assertFalse(history(root, b)[0]['receipt']['complete'])
        ledger = next((root / 'state').rglob('ledger.json'))
        self.assertEqual(ledger.stat().st_mode & 0o077, 0)

    def test_pending_scope_and_reservation(self):
        b, root = self.binding, self.root
        stage_response(root, b, {'id': 'f', 'kind': 'fixed'})
        snapshot = freeze(root, b, 'body')
        with self.assertRaisesRegex(ValueError, 'URL'):
            settle(root, b, '')
        self.assertEqual(freeze(root, b, 'body'), snapshot)
        self.assertIsNone(freeze(root, dict(b, role='other', actor='other'), 'body'))
        self.assertIsNone(freeze(root, dict(b, slot='next'), 'body'))

    def test_malformed_and_oversize(self):
        self.assertIsNone(decode_reviews('pulse-reviews-v1: !!!'))
        self.assertIsNone(decode_reviews('pulse-reviews-v1: e30\npulse-reviews-v1: e30'))
        stage_response(self.root, self.binding, {'text': 'x' * 60000})
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, 'size budget'):
                freeze(self.root, self.binding, 'body')

    def test_published_same_pass_is_quiet(self):
        b, root = self.binding, self.root
        p = {'id': 'p', 'at': 'now', 'complete': True, 'items': [{'id': 'f', 'revision': '1'}]}
        stage_pass(root, b, p)
        freeze(root, b, 'body')
        settle(root, b, 'https://example.test/1')
        b2 = dict(b, slot='two')
        stage_pass(root, b2, dict(p, id='p2'))
        self.assertIsNone(freeze(root, b2, 'body'))
        stage_pass(root, b2, dict(p, id='p3', items=[{'id': 'f', 'revision': '2'}]))
        self.assertIsNotNone(freeze(root, b2, 'body'))

class HistoryBudgetTests(ReviewWriterTests):
    def test_anchored_history_travels_by_reference_and_still_carries_its_answers(self):
        b, root = self.binding, self.root
        published = []
        for index, slot in enumerate(('slot-1', 'slot-2', 'slot-3')):
            binding = dict(b, slot=slot)
            stage_pass(root, binding, {'id': f'p{index}', 'at': '2026-01-01T00:00:00Z',
                                       'complete': True, 'items': findings(f'p{index}', 20, 900)})
            opened = freeze(root, binding, 'body')
            self.assertLessEqual(len(opened['body'].encode()), 60_000)
            anchor = f'https://github.com/acme/repo/issues/1#issuecomment-{index}'
            settle(root, binding, anchor)
            published.append((opened, anchor, f'p{index}'))
        # Each published pass is answered only after every earlier slot stopped
        # accepting work, so the answers are still owed to the board.
        for index, ident in enumerate(('p0', 'p1', 'p2')):
            stage_response(root, dict(b, slot=f'slot-{index + 1}'),
                           {'id': f'f{index}', 'occurrence': 'o', 'revision': ident,
                            'pass_id': ident, 'did': 'checked'})
        # One earlier pass never reached the board, so its findings travel with it.
        local = dict(b, slot='slot-local')
        stage_pass(root, local, {'id': 'plocal', 'at': '2026-01-01T00:00:00Z', 'complete': True,
                                 'items': findings('plocal', 2, 20)})
        stage_response(root, local, {'id': 'flocal', 'occurrence': 'o', 'revision': 'plocal',
                                     'pass_id': 'plocal', 'did': 'checked'})
        current = dict(b, slot='slot-current')
        stage_pass(root, current, {'id': 'pcurrent', 'at': '2026-01-01T00:00:00Z', 'complete': True,
                                   'items': findings('pcurrent', 2, 20)})
        frozen = freeze(root, current, 'body')
        decoded = decode_reviews(frozen['body'])
        self.assertLessEqual(len(frozen['body'].encode()), 60_000)
        self.assertEqual(decoded['receipt']['id'], 'pcurrent')
        self.assertNotIn('history_gap', decoded['receipt'])
        self.assertEqual([answer['pass_id'] for answer in decoded['responses']],
                         ['p0', 'p1', 'p2', 'plocal'])
        prior = {entry['id']: entry for entry in decoded['receipt']['prior']}
        self.assertEqual(sorted(prior), ['p0', 'p1', 'p2', 'plocal'])
        for opened, anchor, ident in published:
            self.assertEqual(prior[ident]['items'], [])
            self.assertEqual(prior[ident]['delivery_ref'],
                             checkpoint(dict(decode_reviews(opened['body']), url=anchor)))
            # The findings themselves are still on the anchored post alone.
            self.assertEqual(len(decode_reviews(opened['body'])['receipt']['items']), 20)
        self.assertEqual(len(prior['plocal']['items']), 2)

    def test_oversized_history_still_publishes_the_read_and_the_answers_that_fit(self):
        b, root = self.binding, self.root
        stage_pass(root, b, {'id': 'first', 'at': '2026-01-01T00:00:00Z', 'complete': True,
                             'items': findings('first', 30, 1200)})
        stage_response(root, b, {'id': 'first-0', 'occurrence': 'o', 'revision': 'first',
                                 'pass_id': 'first', 'did': 'older'})
        stage_pass(root, b, {'id': 'second', 'at': '2026-01-01T01:00:00Z', 'complete': True,
                             'items': findings('second', 1, 20)})
        oversized = {'id': 'second-huge', 'occurrence': 'o', 'revision': 'second',
                     'pass_id': 'second', 'did': 'x' * 60_000}
        fitted = {'id': 'second-0', 'occurrence': 'o', 'revision': 'second',
                  'pass_id': 'second', 'did': 'checked'}
        stage_response(root, b, oversized)
        stage_response(root, b, fitted)
        frozen = freeze(root, b, 'body')
        decoded = decode_reviews(frozen['body'])
        self.assertLessEqual(len(frozen['body'].encode()), 60_000)
        self.assertEqual(decoded['receipt']['id'], 'second')
        self.assertEqual(decoded['receipt']['history_gap'],
                         'review history exceeds the board size budget')
        self.assertNotIn('prior', decoded['receipt'])
        self.assertEqual(decoded['responses'], [fitted])
        settle(root, b, 'https://example.test/1')
        # The read and its fitting answer are delivered; everything else retries.
        rows = {row['receipt'].get('id'): row for row in history(root, b)}
        self.assertTrue(rows['second']['completed'])
        self.assertFalse(rows['first']['completed'])
        self.assertTrue(response_deferred(root, b, oversized))
        self.assertFalse(response_deferred(root, b, fitted))


class CheckedCheckinTests(unittest.TestCase):
    def test_checked_send_crash_reconciles_permalink_and_late_answer(self):
        import contextlib
        import io
        from types import SimpleNamespace
        from otto import cli
        from otto.packs.boards.boards import BoardMessage, parse_message
        from otto.packs.boards.checkin import render_checkin
        from tests.test_comms_receipts import _CheckinArgs, BASE, ROLES, STANDARD, load_workspace

        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'XDG_STATE_HOME': temp + '/state'}):
            root = Path(temp)
            (root / 'otto.toml').write_text(BASE + ROLES + STANDARD)
            workspace = load_workspace(root)
            args = _CheckinArgs(root)
            args.did = 0
            binding = dict(workspace='workspace:sample', run=args.run, role=args.role,
                           actor=args.actor, session=args.actor_session, slot=args.slot,
                           repo=args.repo, issue=args.issue, assignment=args.role,
                           scope='lane', generation=1, parent='lead')
            stage_pass(root, binding, {'id': 'p', 'at': 'now', 'complete': True,
                                       'items': [{'id': 'f', 'revision': 'v'}]})
            stage_response(root, binding, {'id': 'f', 'did': 'fixed'})
            previous = BoardMessage(run=args.run, message_id='older', from_role=args.role,
                                    to_role='self', message_type='STATUS', reply_to=None,
                                    body=render_checkin(state='ok', slot='older'))
            records = [(previous, '2026-01-01T00:00:00Z')]
            calls = []
            class Effect:
                def __init__(self, body, reconcile):
                    self.body, self.reconcile = body, reconcile
                def needed(self):
                    return True
                def apply(self):
                    if not self.reconcile:
                        records.insert(0, (parse_message(self.body), '2026-01-02T00:00:00Z'))
                        raise RuntimeError('lost acknowledgement')
                    return None
                def confirmed_result(self):
                    return {'url': 'https://github.com/acme/repo/issues/1#issuecomment-1'}
            def checked(repo, issue, body, marker, *, run, logical_board=None, reconcile=False):
                calls.append((body, reconcile))
                return Effect(body, reconcile)
            with patch.object(cli, '_comms_records', side_effect=lambda _: tuple(records)), \
                    patch('otto.pulse_review_cli.review_binding', return_value=binding), \
                    patch('otto.effects.logical_board_comment', side_effect=checked), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(RuntimeError, 'lost acknowledgement'):
                    cli._comms_check_in(args, workspace, workspace.config.comms)
                stage_response(root, binding, {'id': 'f', 'did': 'late'})
                self.assertEqual(cli._comms_check_in(args, workspace, workspace.config.comms), 0)
            self.assertEqual([x[1] for x in calls], [False, True])
            self.assertEqual(calls[0][0], calls[1][0])
            self.assertEqual(len(records), 2)
            self.assertTrue(history(root, binding)[0]['completed'])
            pending = freeze(root, dict(binding, slot='next'), 'next')
            self.assertEqual(decode_reviews(pending['body'])['responses'], [{'id': 'f', 'did': 'late'}])

class ReviewReceiptTests(ReviewWriterTests):
    def test_new_findings_cancel_silence_for_the_whole_slot(self):
        from otto.packs.boards.reviews import settle_silent
        root, binding = self.root, self.binding
        original = dict(id='original', complete=True, items=[])
        stage_pass(root, binding, original)
        freeze(root, binding, 'body')
        settle(root, binding, 'https://example.test/1')
        second = dict(binding, slot='second')
        stage_pass(root, second, dict(original, id='quiet'))
        self.assertIsNone(freeze(root, second, 'body'))
        stage_pass(root, second, dict(original, id='changed', items=[{'id': 'new'}]))
        with self.assertRaisesRegex(ValueError, 'changed'):
            settle_silent(root, second)
        self.assertFalse(any(row['completed'] for row in history(root, second)[1:]))
        receipt = decode_reviews(freeze(root, second, 'body')['body'])['receipt']
        self.assertEqual(receipt['id'], 'changed')

    def test_silence_rechecks_pending_answers_before_closing_the_slot(self):
        from otto.packs.boards.reviews import settle_silent
        root, binding = self.root, self.binding
        original = dict(id='original', complete=True, items=[{'id': 'f'}])
        stage_pass(root, binding, original)
        freeze(root, binding, 'body')
        settle(root, binding, 'https://example.test/1')
        second = dict(binding, slot='second')
        stage_pass(root, second, dict(original, id='second'))
        self.assertIsNone(freeze(root, second, 'body'))
        answer = dict(id='f', pass_id='original', did='fixed')
        stage_response(root, binding, answer)
        with self.assertRaisesRegex(ValueError, 'answer'):
            settle_silent(root, second)
        self.assertFalse(history(root, second)[-1]['completed'])
        frozen = freeze(root, second, 'body')
        self.assertEqual(decode_reviews(frozen['body'])['responses'], [answer])
        with self.assertRaisesRegex(ValueError, 'frozen'):
            settle_silent(root, second)
        # A reserved answer and another holder's answer cannot reopen a later quiet slot.
        third = dict(binding, slot='third')
        stage_response(root, dict(binding, generation=2), answer)
        stage_pass(root, third, dict(original, id='third'))
        self.assertIsNone(freeze(root, third, 'body'))
        settle_silent(root, third)
        self.assertTrue(history(root, third)[-1]['completed'])

    def test_latest_read_is_primary_whichever_pass_the_answer_names(self):
        root = self.root
        for latest_full in (False, True):
            for answer_latest in (False, True):
                with self.subTest(latest_full=latest_full, answer_latest=answer_latest):
                    slot = f'{latest_full}-{answer_latest}'
                    binding = dict(self.binding, slot=slot, board_run='carried')
                    first = dict(id=slot + '-first', complete=not latest_full, items=[{'id': 'f'}])
                    latest = dict(id=slot + '-latest', complete=latest_full, items=[{'id': 'f'}])
                    stage_pass(root, binding, first)
                    stage_pass(root, binding, latest)
                    source = latest if answer_latest else first
                    answer = dict(id='f', pass_id=source['id'], did='checked')
                    stage_response(root, binding, answer)
                    frozen = freeze(root, binding, 'body')
                    decoded = decode_reviews(frozen['body'])
                    self.assertEqual(decoded['responses'], [answer])
                    receipt = decoded['receipt']
                    self.assertEqual((receipt['id'], receipt['complete']), (latest['id'], latest_full))
                    prior, = receipt['prior']
                    self.assertEqual(prior['id'], first['id'])
                    self.assertEqual((receipt if answer_latest else prior)['binding'], binding)
                    self.assertEqual(freeze(root, binding, 'body'), frozen)

    def test_quiet_latest_read_stays_current_when_an_earlier_change_posts(self):
        root, binding = self.root, self.binding
        original = dict(id='first', complete=True, items=[])
        stage_pass(root, binding, original)
        freeze(root, binding, 'body')
        settle(root, binding, 'https://example.test/1')
        second = dict(binding, slot='second')
        stage_pass(root, second, dict(original, id='partial', complete=False))
        stage_pass(root, second, dict(original, id='latest'))
        receipt = decode_reviews(freeze(root, second, 'body')['body'])['receipt']
        self.assertEqual(receipt['id'], 'latest')
        self.assertEqual([p['id'] for p in receipt['prior']], ['partial'])
        # A low-resolution clock can stamp both receipts at the same instant.
        with patch('otto.packs.boards.reviews.datetime') as clock:
            clock.now.return_value.isoformat.return_value = '2099-01-01T00:00:00+00:00'
            settle(root, second, 'https://example.test/2')
        third = dict(binding, slot='third')
        stage_pass(root, third, dict(original, id='unchanged'))
        self.assertIsNone(freeze(root, third, 'body'))

    def test_silent_slots_stay_closed_to_late_answers_even_on_retry(self):
        from otto.packs.boards.reviews import settle_silent
        root, binding = self.root, self.binding
        original = dict(id='original', complete=True, items=[{'id': 'f'}])
        stage_pass(root, binding, original)
        freeze(root, binding, 'body')
        settle(root, binding, 'https://example.test/1')
        for slot in ('S1', 'S2'):
            quiet = dict(binding, slot=slot)
            stage_pass(root, quiet, dict(original, id=slot))
            self.assertIsNone(freeze(root, quiet, 'body'))
            settle_silent(root, quiet)
            self.assertTrue(history(root, quiet)[-1]['completed'])

        answer = dict(id='f', pass_id='S1', did='fixed')
        stage_response(root, dict(binding, slot='S1'), answer)
        for slot in ('S2', 'S1'):
            quiet = dict(binding, slot=slot)
            self.assertIsNone(freeze(root, quiet, 'body'))
            with self.assertRaisesRegex(ValueError, 'closed silently'):
                freeze(root, quiet, 'body', force=True)
        next_slot = dict(binding, slot='S3')
        stage_pass(root, next_slot, dict(original, id='S3'))
        decoded = decode_reviews(freeze(root, next_slot, 'body')['body'])
        self.assertEqual(decoded['receipt']['id'], 'S3')
        self.assertEqual(decoded['receipt']['prior'][0]['binding']['slot'], 'S1')
        self.assertEqual(decoded['responses'], [answer])

    def test_silent_and_rollover_preserve_matching_receipt(self):
        from otto.packs.boards.reviews import response_deferred, settle_silent
        b, root = self.binding, self.root
        item = {'id': 'f', 'occurrence': 'o', 'revision': 'v'}
        p = {'id': 'p', 'at': 'now', 'complete': True, 'items': [item]}
        stage_pass(root, b, p)
        first = freeze(root, b, 'body')
        self.assertIn('Pulse reviews: 1 findings, 0 responses.', first['body'])
        self.assertIn('<!-- pulse-reviews-v1: ', first['body'])
        settle(root, b, 'https://example.test/1')
        stage_response(root, b, {'id': 'f', 'pass_id': 'p', 'did': 'fixed', 'at': 'one'})
        self.assertEqual(stage_response(root, b, {'id': 'f', 'pass_id': 'p', 'did': 'fixed', 'at': 'two'}),
                         stage_response(root, b, {'id': 'f', 'pass_id': 'p', 'did': 'fixed', 'at': 'three'}))
        with self.assertRaisesRegex(ValueError, 'different response'):
            stage_response(root, b, {'id': 'f', 'pass_id': 'p', 'did': 'changed', 'at': 'four'})
        next_b = dict(b, slot='two')
        stage_pass(root, next_b, dict(p, id='p2'))
        frozen = freeze(root, next_b, 'body')
        decoded = decode_reviews(frozen['body'])
        self.assertEqual(decoded['receipt']['id'], 'p2')
        self.assertEqual(decoded['receipt']['prior'][0]['id'], 'p')
        settle(root, next_b, 'https://example.test/2')
        third_b = dict(b, slot='three')
        stage_pass(root, third_b, dict(p, id='p3'))
        self.assertIsNone(freeze(root, third_b, 'body'))
        settle_silent(root, third_b)
        row = history(root, b)[-1]
        self.assertTrue(row['completed'])
        self.assertIsNone(row['url'])
        late = dict(id='f', pass_id='p3', did='fixed')
        stage_response(root, third_b, late)
        self.assertTrue(response_deferred(root, third_b, late))

    def test_interrupted_prior_slot_is_not_promoted(self):
        b, root = self.binding, self.root
        p = {'id': 'p', 'at': 'now', 'complete': True, 'items': [{'id': 'f', 'revision': '1'}]}
        stage_pass(root, b, p)
        self.assertIsNone(freeze(root, dict(b, slot='two'), 'body'))
        self.assertFalse(history(root, b)[0]['completed'])

class ReviewRegressionTests(unittest.TestCase):
    def test_loop_and_resolved_deltas_are_posted_and_repeats_are_quiet(self):
        from otto.packs.boards.boards import BoardMessage
        from otto.packs.boards.checkin import render_checkin
        from otto.packs.boards.comms import plan_checkin
        fields = dict(state='ok', slot='two', did=0, blocked=0, ack='none', next=None)
        old = BoardMessage(run='r', message_id='m', from_role='a', to_role='all',
                           message_type='STATUS', reply_to=None,
                           body=render_checkin(state='ok', slot='one'))
        plan = lambda records, body: plan_checkin(records, workspace='w', role='a', slot='two', fields=fields, body=body)
        self.assertTrue(plan(((old, 't'),), 'resolved: org/app#40').post)
        self.assertTrue(plan(((old, 't'),), 'LOOP: org/app#40 | PENDING | x').post)
        self.assertFalse(plan(((old, 't'),), '> resolved: org/app#40').post)
        repeated = BoardMessage(**{**old.__dict__, 'body': old.body + '\n\nresolved: org/app#40'})
        self.assertFalse(plan(((repeated, 't'),), 'resolved: org/app#40').post)

    def test_invalid_managed_checkin_does_not_reserve_slot(self):
        import contextlib
        import io
        from otto import cli
        from otto.packs.boards.reviews import frozen_slot
        from tests.test_comms_receipts import _CheckinArgs, BASE, ROLES, STANDARD, load_workspace
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'XDG_STATE_HOME': temp + '/state'}):
            root = Path(temp)
            (root / 'otto.toml').write_text(BASE + ROLES + STANDARD)
            workspace = load_workspace(root)
            args = _CheckinArgs(root)
            b = dict(workspace='workspace:sample', run=args.run, role=args.role, actor=args.actor,
                     session=args.actor_session, slot=args.slot, repo=args.repo, issue=args.issue,
                     assignment=args.role, scope='lane', generation=1, parent='lead')
            stage_pass(root, b, {'id': 'p', 'at': 'now', 'complete': True, 'items': []})
            stage_response(root, b, {'id': 'f', 'did': 'fixed'})
            args.next_at = '2026-12-22T19:00:30Z'
            with patch.object(cli, '_comms_records', return_value=()), \
                    patch('otto.pulse_review_cli.review_binding', return_value=b), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, 'malformed check-in'):
                    cli._comms_check_in(args, workspace, workspace.config.comms)
            self.assertIsNone(frozen_slot(root, b))
            args.next_at = '2026-12-22T19:00Z'
            self.assertIsNotNone(freeze(root, b, 'corrected'))
