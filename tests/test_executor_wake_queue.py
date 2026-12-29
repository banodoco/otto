import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "codex-dispatch" / "wake_queue.py"
SPEC = spec_from_file_location("executor_example_wake_queue", EXAMPLE)
MODULE = module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

Evidence = MODULE.Evidence
RoleBinding = MODULE.RoleBinding
Wake = MODULE.Wake
WakeQueue = MODULE.WakeQueue

NOW = "2026-12-29T10:00:00Z"
LATER = "2026-12-29T10:10:00Z"
EXPIRES = "2026-12-29T10:15:00Z"


class WakeQueueTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "wakes.sqlite"
        self.queue = WakeQueue(self.path)
        self.binding = RoleBinding("workspace/lead", 1)
        self.assertTrue(self.queue.bind(self.binding))

    def test_concurrent_starts_share_one_turn_and_duplicate_delivery(self):
        clock = Wake.schedule(self.binding, "lead-check-in", NOW)
        self.queue.enqueue(clock, trusted=True, now=NOW)
        barrier = Barrier(2)

        def contend(repository):
            connection = WakeQueue(self.path)
            comment = Wake.github(self.binding, repository, 41)
            barrier.wait(timeout=5)
            connection.enqueue(comment, trusted=True, now=NOW)
            barrier.wait(timeout=5)
            return connection.claim(self.binding, now=NOW)

        with ThreadPoolExecutor(max_workers=2) as pool:
            contenders = [pool.submit(contend, name) for name in ("Owner/Repo", "owner/repo")]
            turns = [future.result(timeout=10) for future in contenders]
        winners = [turn for turn in turns if turn is not None]
        self.assertEqual(len(winners), 1)
        turn, = winners
        self.assertEqual(len(turn.wakes), 2)
        self.assertEqual({wake.key for wake in turn.wakes}, {clock.key, "github:owner/repo:41"})
        self.assertEqual({receipt.turn_id for receipt in self.queue.receipts(self.binding.role)},
                         {turn.id})

    def test_stop_and_settlement_are_independent_and_late_arrival_is_retained(self):
        clock = Wake.schedule(self.binding, "lead-check-in", NOW)
        comment = Wake.github(self.binding, "owner/repo", 41)
        for wake in (clock, comment):
            self.queue.enqueue(wake, trusted=True, now=NOW)
        turn = self.queue.claim(self.binding, now=NOW)
        late = Wake.github(self.binding, "owner/repo", 42)
        self.queue.enqueue(late, trusted=True, now=NOW)
        self.assertIsNone(self.queue.claim(self.binding, now=NOW))
        self.queue.finish(turn, stopped=True, receipt="executor exited")
        self.assertEqual(
            {receipt.key: receipt.status for receipt in self.queue.receipts(self.binding.role)},
            {clock.key: "unsettled", comment.key: "unsettled", late.key: "pending"},
        )

        check_in = Evidence("check-in", "check-in record 90")
        result = Evidence("result", "linked result 43")

        def verify(wake, evidence):
            return (wake.key, evidence) in {(clock.key, check_in), (comment.key, result)}

        with self.assertRaisesRegex(ValueError, "wrong kind"):
            self.queue.settle(turn, clock, result, verify=verify)
        with self.assertRaisesRegex(ValueError, "could not be verified"):
            self.queue.settle(turn, comment, Evidence("result", "unrelated"), verify=verify)
        with self.assertRaisesRegex(ValueError, "recorded turn"):
            self.queue.settle(turn, late, result, verify=verify)

        self.assertEqual(self.queue.settle(turn, clock, check_in, verify=verify).evidence,
                         check_in)
        self.assertEqual(self.queue.enqueue(comment, trusted=True, now=NOW).status, "unsettled")
        self.assertEqual(self.queue.settle(turn, comment, result, verify=verify).evidence, result)
        self.assertEqual(self.queue.claim(self.binding, now=NOW).wakes, (late,))

    def test_reopened_journal_holds_uncertain_turn_across_generation_change(self):
        clock = Wake.schedule(self.binding, "lead-check-in", NOW)
        self.queue.enqueue(clock, trusted=True, now=NOW)
        turn = self.queue.claim(self.binding, now=NOW)
        reopened = WakeQueue(self.path)
        successor = RoleBinding(self.binding.role, 2)
        self.assertTrue(reopened.bind(successor))
        new_wake = Wake.github(successor, "owner/repo", 42)
        reopened.enqueue(new_wake, trusted=True, now=LATER)
        replay = Wake.schedule(successor, "lead-check-in", "2026-12-29T05:00:00-05:00")
        self.assertEqual(replay.key, clock.key)
        self.assertEqual(reopened.enqueue(replay, trusted=True, now=LATER).turn_id, turn.id)
        self.assertIsNone(reopened.claim(successor, now=LATER))
        reopened.finish(turn, stopped=False, receipt="lost executor connection")
        self.assertIsNone(reopened.claim(successor, now=LATER))
        self.assertEqual(reopened.enqueue(replay, trusted=True, now=LATER).status, "uncertain")

        reopened.finish(turn, stopped=True, receipt="operator confirmed process stopped")
        self.assertEqual(reopened.claim(successor, now=LATER).wakes, (new_wake,))
        replay_receipt = reopened.enqueue(replay, trusted=True, now=LATER)
        self.assertEqual(replay_receipt.status, "unsettled")
        self.assertEqual(replay_receipt.turn_id, turn.id)

    def test_untrusted_inactive_and_stale_sources_are_refused(self):
        wake = Wake.github(self.binding, "owner/repo", 41)
        self.assertEqual(self.queue.enqueue(wake, trusted=False, now=NOW).status, "rejected")
        self.assertEqual(self.queue.receipts(self.binding.role), ())
        self.assertTrue(self.queue.bind(RoleBinding(self.binding.role, 1, active=False)))
        self.assertFalse(self.queue.bind(self.binding))
        self.assertIn("active binding", self.queue.enqueue(wake, trusted=True, now=NOW).reason)
        self.assertIsNone(self.queue.claim(self.binding, now=NOW))

        successor = RoleBinding(self.binding.role, 2)
        self.assertTrue(self.queue.bind(successor))
        self.assertIn("generation", self.queue.enqueue(wake, trusted=True, now=NOW).reason)
        self.assertIsNone(self.queue.claim(self.binding, now=NOW))
        current = Wake.github(successor, "owner/repo", 41)
        self.assertEqual(self.queue.enqueue(current, trusted=True, now=NOW).status, "pending")
        self.assertEqual(self.queue.claim(successor, now=NOW).wakes, (current,))

    def test_pause_fences_start_and_replacement_waits_for_confirmed_stop(self):
        wake = Wake.github(self.binding, "owner/repo", 41)
        self.queue.enqueue(wake, trusted=True, now=NOW)
        turn = self.queue.claim(self.binding, now=NOW)
        self.assertTrue(self.queue.current(turn))

        self.assertTrue(self.queue.bind(RoleBinding(self.binding.role, 1, active=False)))
        self.assertFalse(self.queue.current(turn))
        successor = RoleBinding(self.binding.role, 2)
        self.assertTrue(self.queue.bind(successor))
        new_wake = Wake.github(successor, "owner/repo", 42)
        self.queue.enqueue(new_wake, trusted=True, now=LATER)
        self.assertFalse(self.queue.current(turn))
        self.assertIsNone(self.queue.claim(successor, now=LATER))

        self.queue.finish(turn, stopped=True, receipt="pre-start authorization refused")
        next_turn = self.queue.claim(successor, now=LATER)
        self.assertEqual(next_turn.wakes, (new_wake,))
        self.assertTrue(self.queue.current(next_turn))
        self.queue.finish(next_turn, stopped=True, receipt="executor exited")
        self.assertFalse(self.queue.current(next_turn))

    def test_unclaimed_wake_cannot_transfer_without_current_authorization(self):
        self.queue.enqueue(Wake.github(self.binding, "owner/repo", 41), trusted=True, now=NOW)
        next_role = RoleBinding(self.binding.role, 2)
        self.queue.bind(next_role)
        fresh = Wake.github(next_role, "owner/repo", 41)
        self.assertIsNone(self.queue.claim(next_role, now=NOW))
        self.queue.enqueue(fresh, trusted=False, now=NOW)
        self.assertIsNone(self.queue.claim(next_role, now=NOW))
        self.queue.enqueue(fresh, trusted=True, now=NOW)
        self.assertEqual(self.queue.claim(next_role, now=NOW).wakes, (fresh,))
        self.assertEqual(len(self.queue.receipts(next_role.role)), 1)

    def test_due_and_missed_occurrences_keep_separate_receipts(self):
        missed_clock = Wake.schedule(self.binding, "lead-check-in", NOW, expires_at=LATER)
        missed_reminder = Wake.github(self.binding, "owner/repo", 41, reminder=True,
                                      deliver_at=NOW, expires_at=LATER)
        future_reminder = Wake.github(self.binding, "owner/repo", 42, reminder=True,
                                      deliver_at=LATER, expires_at=EXPIRES)
        for wake in (missed_clock, missed_reminder, future_reminder):
            self.queue.enqueue(wake, trusted=True, now=NOW)

        turn = self.queue.claim(self.binding, now=LATER)
        self.assertEqual(turn.wakes, (future_reminder,))
        receipts = {receipt.key: receipt for receipt in self.queue.receipts(self.binding.role)}
        for wake in (missed_clock, missed_reminder):
            self.assertEqual(receipts[wake.key].status, "missed")
            self.assertIn("expired", receipts[wake.key].reason)
            self.assertIsNone(receipts[wake.key].turn_id)
        self.assertEqual(receipts[future_reminder.key].turn_id, turn.id)
