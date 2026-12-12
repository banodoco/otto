"""Read-only draft convergence after a verified clean refresh."""
from dataclasses import replace
import unittest
from unittest.mock import Mock, call

from otto.dispatch_draft import Draft, DraftError, wait_for_draft


BEFORE = Draft("example/records", 1, "task/129/A", "main", "a" * 40, "b" * 40, "open", True)
DESTINATION = "c" * 40
AFTER = replace(BEFORE, head_sha="d" * 40)


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.read = Mock()
        self.sleep = Mock()
        self.clock = Mock(return_value=100)

    def wait(self, before=BEFORE, head=AFTER.head_sha, *, delays=(2, 5), deadline=145):
        return wait_for_draft(before, head, read=self.read, deadline=deadline,
                              delays=delays, clock=self.clock, sleep=self.sleep)

    def test_exact_old_head_can_lag_twice_and_keep_original_pr_base(self):
        self.read.side_effect = [[BEFORE], (BEFORE,), [AFTER]]
        result = self.wait()
        self.assertIs(result, AFTER)
        self.assertNotEqual(result.base_sha, DESTINATION)
        self.assertEqual(self.read.call_args_list, [call(145)] * 3)
        self.assertEqual(self.sleep.call_args_list, [call(2), call(5)])

    def test_immediate_success_and_strict_proof_recheck(self):
        self.read.side_effect = [[AFTER], [BEFORE]]
        self.assertEqual(self.wait(), AFTER)
        with self.assertRaises(DraftError):
            wait_for_draft(BEFORE, AFTER.head_sha, read=self.read, deadline=145,
                           clock=self.clock, sleep=self.sleep)
        self.assertEqual(self.read.call_count, 2)
        self.sleep.assert_not_called()

    def test_never_retry_missing_ambiguous_malformed_or_changed_draft(self):
        changes = (dict(number=2), dict(number=True), dict(repo="fork/records"),
                   dict(branch="task/129/B"), dict(base_branch="release"),
                   dict(base_sha=DESTINATION), dict(state="closed"),
                   dict(draft=False), dict(draft=1), dict(head_sha="e" * 40))
        invalid = [[], None, [AFTER, AFTER], [None], AFTER, [BEFORE, AFTER]]
        invalid.extend([replace(row, **change)] for change in changes for row in (BEFORE, AFTER))
        for rows in invalid:
            with self.subTest(rows=rows), self.assertRaises(DraftError):
                self.read.reset_mock()
                self.read.side_effect = [rows, [AFTER]]
                self.wait()
            self.read.assert_called_once_with(145)
        self.sleep.assert_not_called()

    def test_transport_failure_stops_after_first_stale_read(self):
        self.read.side_effect = [[BEFORE], OSError("offline"), [AFTER]]
        with self.assertRaises(OSError):
            self.wait()
        self.assertEqual(self.read.call_count, 2)
        self.sleep.assert_called_once_with(2)

    def test_count_bound_even_with_stopped_clock(self):
        self.read.return_value = [BEFORE]
        with self.assertRaisesRegex(DraftError, "pre-push"):
            self.wait(delays=(5,) * 6)
        self.assertEqual(self.read.call_count, 7)
        self.assertEqual(self.sleep.call_args_list, [call(5)] * 6)

    def test_deadline_before_read_after_read_and_across_shortened_sleep(self):
        with self.assertRaisesRegex(DraftError, "expired"):
            self.wait(deadline=100)
        self.read.assert_not_called()
        self.clock.side_effect = [100, 145]
        self.read.return_value = [AFTER]
        with self.assertRaisesRegex(DraftError, "expired"):
            self.wait()
        self.sleep.assert_not_called()
        self.clock.side_effect = [100, 144, 145]
        self.read.return_value = [BEFORE]
        with self.assertRaisesRegex(DraftError, "expired"):
            self.wait()
        self.sleep.assert_called_once_with(1)
        self.assertEqual(self.read.call_count, 2)

    def test_invalid_prior_observation_head_or_budget_never_reads(self):
        for changes in (dict(state="closed"), dict(draft=False), dict(number=0),
                        dict(repo="records"), dict(base_sha=""), dict(head_sha="abcd"),
                        dict(branch="main"), dict(base_branch="")):
            with self.subTest(changes=changes), self.assertRaises(DraftError):
                self.wait(before=replace(BEFORE, **changes))
        for kw in (dict(head=BEFORE.head_sha), dict(head="deadbeef"), dict(head=None),
                   dict(deadline=float("inf")), dict(deadline=True), dict(delays=(-1,)),
                   dict(delays=(float("nan"),)), dict(delays=iter([1]))):
            with self.subTest(kw=kw), self.assertRaises(DraftError):
                self.wait(**kw)
        self.read.assert_not_called()
        self.sleep.assert_not_called()
