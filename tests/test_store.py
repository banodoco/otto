"""P4 focused proof: the durable runtime store and its fencing interface.

The module is ``otto/runtime/store.py``.  It puts the controller's live runtime
state -- a generation-fenced TTL lease per key, exactly-once scheduled-occurrence
claims, and a per-repository delivery inbox -- behind one :class:`FenceStore`
surface, with :class:`SQLiteRuntimeStore` as the first implementation.  What is
asserted here, in the order the contract names it:

* the *fence* is monotonic and store-owned: every accepted write is the previous
  generation plus one, a compare-and-swap at a stale generation refuses rather
  than overwriting, and a superseded or expired lease is never authorised to act;
* a live holder is never displaced, a lapsed one is taken over at the next
  generation with its predecessor recorded, and a renewal or release advances
  the generation so the prior holder is fenced out;
* an occurrence is claimed exactly once -- the second claim, from any holder, is
  a lock skip;
* the delivery inbox keeps the ingestion *cursor* and the delivery *ACK* apart,
  so a re-read never re-delivers and the cursor never moves backwards;
* state is durable: a fresh store over the same path reads what the first wrote,
  and a read never creates the database.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from otto.runtime.store import (
    DEFAULT_TTL_SECONDS,
    LEASE_FIELDS,
    FenceStore,
    FencedLease,
    SQLiteRuntimeStore,
    StoreConflict,
    StoreRefused,
)

KEY = "workspace:otto/release/lane:runtime-and-allocation"
HOLDER = "session:holder-one"
OTHER = "session:holder-two"
OPERATION = "op-0001"


class StoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="otto-store-")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "runtime.sqlite"
        self.store = SQLiteRuntimeStore(self.path)


class FenceTests(StoreTestCase):
    """The fence is monotonic and store-owned; a stale writer never overwrites."""

    def test_the_store_is_a_fence_store(self):
        self.assertIsInstance(self.store, FenceStore)

    def test_a_first_claim_is_generation_one(self):
        lease = self.store.acquire(KEY, HOLDER, OPERATION, now=100.0)
        self.assertEqual(lease.generation, 1)
        self.assertEqual(lease.predecessor, "")
        self.assertEqual(self.store.generation(KEY), 1)
        self.assertTrue(lease.is_current(self.store.read(KEY)))

    def test_a_rejoin_by_the_same_holder_advances_the_generation(self):
        first = self.store.acquire(KEY, HOLDER, OPERATION, now=100.0)
        second = self.store.acquire(KEY, HOLDER, OPERATION, now=110.0)
        self.assertEqual(second.generation, first.generation + 1)
        self.assertEqual(second.predecessor, "")
        # The superseded first lease may never act again.
        with self.assertRaises(StoreRefused):
            self.store.authorise(first, now=120.0)

    def test_a_live_holder_is_never_displaced(self):
        self.store.acquire(KEY, HOLDER, OPERATION, now=100.0, ttl_seconds=3600.0)
        with self.assertRaises(StoreRefused):
            self.store.acquire(KEY, OTHER, "op-0002", now=110.0)
        self.assertEqual(self.store.read(KEY).holder, HOLDER)

    def test_a_lapsed_holder_is_taken_over_at_the_next_generation(self):
        self.store.acquire(KEY, HOLDER, OPERATION, now=100.0, ttl_seconds=10.0)
        takeover = self.store.acquire(KEY, OTHER, "op-0002", now=200.0, ttl_seconds=10.0)
        self.assertEqual(takeover.generation, 2)
        self.assertEqual(takeover.predecessor, HOLDER)
        self.assertEqual(self.store.read(KEY).holder, OTHER)

    def test_a_superseded_lease_is_refused_by_authorise(self):
        first = self.store.acquire(KEY, HOLDER, OPERATION, now=100.0, ttl_seconds=10.0)
        self.store.acquire(KEY, OTHER, "op-0002", now=200.0, ttl_seconds=10.0)
        with self.assertRaises(StoreRefused):
            self.store.authorise(first, now=210.0)

    def test_an_expired_lease_is_refused_by_authorise(self):
        lease = self.store.acquire(KEY, HOLDER, OPERATION, now=100.0, ttl_seconds=10.0)
        with self.assertRaises(StoreRefused):
            self.store.authorise(lease, now=111.0)

    def test_renew_advances_the_generation_and_release_ends_the_lease(self):
        lease = self.store.acquire(KEY, HOLDER, OPERATION, now=100.0)
        renewed = self.store.renew(lease, now=200.0, ttl_seconds=DEFAULT_TTL_SECONDS)
        self.assertEqual(renewed.generation, lease.generation + 1)
        self.assertTrue(renewed.live(200.0))
        released = self.store.release(renewed, now=300.0)
        self.assertEqual(released.generation, renewed.generation + 1)
        self.assertFalse(released.live(300.0))
        # A released key can be taken over at the next generation.
        next_holder = self.store.acquire(KEY, OTHER, "op-0002", now=400.0)
        self.assertEqual(next_holder.generation, released.generation + 1)

    def test_compare_and_swap_applies_only_at_the_named_generation(self):
        leased = FencedLease(key=KEY, holder=HOLDER, operation_id=OPERATION,
                             generation=1, acquired_at=100.0)
        stored = self.store.compare_and_swap(KEY, 0, leased)
        self.assertEqual(stored.generation, 1)
        # A second write that still expects generation 0 is refused, not applied.
        stale = FencedLease(key=KEY, holder=OTHER, operation_id="op-0002",
                            generation=1, acquired_at=200.0)
        with self.assertRaises(StoreConflict):
            self.store.compare_and_swap(KEY, 0, stale)
        self.assertEqual(self.store.read(KEY).holder, HOLDER)

    def test_compare_and_swap_refuses_a_write_that_does_not_advance_by_one(self):
        wrong = FencedLease(key=KEY, holder=HOLDER, operation_id=OPERATION,
                            generation=5, acquired_at=100.0)
        with self.assertRaises(StoreRefused):
            self.store.compare_and_swap(KEY, 0, wrong)

    def test_a_malformed_lease_is_refused(self):
        with self.assertRaises(StoreRefused):
            FencedLease(key=" ", holder=HOLDER, operation_id=OPERATION,
                        generation=1, acquired_at=1.0)
        with self.assertRaises(StoreRefused):
            FencedLease(key=KEY, holder=HOLDER, operation_id=OPERATION,
                        generation=1, acquired_at=1.0, ttl_seconds=0.0)
        with self.assertRaises(StoreRefused):
            FencedLease.from_dict({"key": KEY, "host_id": "i-0", "generation": 1})
        self.assertEqual(len(LEASE_FIELDS), len(set(LEASE_FIELDS)))


class DurabilityTests(StoreTestCase):
    """State survives a reopen, and a read never creates the database."""

    def test_state_is_durable_across_a_reopen(self):
        self.store.acquire(KEY, HOLDER, OPERATION, now=100.0)
        reopened = SQLiteRuntimeStore(self.path)
        self.assertEqual(reopened.read(KEY).holder, HOLDER)
        self.assertEqual(reopened.generation(KEY), 1)

    def test_a_read_does_not_create_the_database(self):
        absent = SQLiteRuntimeStore(self.path)
        self.assertIsNone(absent.read(KEY))
        self.assertEqual(absent.generation(KEY), 0)
        self.assertFalse(self.path.exists())


class OccurrenceTests(StoreTestCase):
    """One scheduled occurrence is claimed exactly once."""

    def test_a_second_claim_is_a_lock_skip(self):
        self.assertTrue(self.store.claim_occurrence("slot:2026-12-22T00:45", HOLDER, now=100.0))
        self.assertFalse(self.store.claim_occurrence("slot:2026-12-22T00:45", HOLDER, now=101.0))
        self.assertFalse(self.store.claim_occurrence("slot:2026-12-22T00:45", OTHER, now=102.0))

    def test_distinct_occurrences_are_independent(self):
        self.assertTrue(self.store.claim_occurrence("slot:a", HOLDER, now=100.0))
        self.assertTrue(self.store.claim_occurrence("slot:b", HOLDER, now=100.0))


class InboxTests(StoreTestCase):
    """The ingestion cursor and the delivery ACK stay apart."""

    def test_a_delivery_is_recorded_once_and_pending_until_acked(self):
        self.assertTrue(self.store.record_delivery("banodoco/otto", 590, 11, ingested_at=100.0))
        self.assertFalse(self.store.record_delivery("banodoco/otto", 590, 11, ingested_at=100.0))
        self.assertTrue(self.store.record_delivery("banodoco/otto", 590, 12, ingested_at=100.0))
        self.assertEqual(self.store.pending_deliveries("banodoco/otto", 590), (11, 12))
        self.assertTrue(self.store.ack_delivery("banodoco/otto", 590, 11, now=110.0))
        self.assertEqual(self.store.pending_deliveries("banodoco/otto", 590), (12,))
        self.assertFalse(self.store.ack_delivery("banodoco/otto", 590, 99, now=110.0))

    def test_the_cursor_is_kept_apart_from_the_ack_and_never_moves_back(self):
        self.store.record_delivery("banodoco/otto", 590, 11, ingested_at=100.0)
        self.assertEqual(self.store.read_cursor("banodoco/otto", 590), 0)
        self.assertEqual(self.store.put_cursor("banodoco/otto", 590, 11), 11)
        # Advancing the cursor does not ack the delivery.
        self.assertEqual(self.store.pending_deliveries("banodoco/otto", 590), (11,))
        self.assertEqual(self.store.put_cursor("banodoco/otto", 590, 12), 12)
        with self.assertRaises(StoreRefused):
            self.store.put_cursor("banodoco/otto", 590, 11)

    def test_boards_are_independent(self):
        self.store.record_delivery("banodoco/otto", 590, 11, ingested_at=100.0)
        self.store.record_delivery("banodoco/otto", 174, 22, ingested_at=100.0)
        self.assertEqual(self.store.pending_deliveries("banodoco/otto", 174), (22,))
        self.assertEqual(self.store.read_cursor("banodoco/otto", 174), 0)


if __name__ == "__main__":
    unittest.main()
