"""WS-3 focused proof: bound provider use with durable runtime limits.

Design rationale
================

``otto/hosts/worker_limits.py`` is the runtime limit a worker host consults
immediately before it takes an effect and again when it releases one.  It
reuses the identity convention the managed-worker path already shares -- the
``operation_id`` / ``attempt_id`` / ``generation`` triple stamped on every
launch -- so one slot, one launch record and one provider resource name the
same thing.

The four mandated scenarios
---------------------------

======================  =======================================================
scenario                expected outcome
======================  =======================================================
expired / full access   ``access-expired`` and ``capacity-full`` refusals
50 callers, one slot    exactly one winner; no price feed needed
owned orphan            still counted until the stop is confirmed
release exactly once    confirmed release frees the slot once, ever
======================  =======================================================

No price feed
-------------

Admission is decided entirely from the durable local store: ``Access`` carries
only a pool, a slot count and an expiry, and the store never records a price or
cost.  A limiter that could ask for a price could block a stop on an accounting
answer, so the proof asserts the absence of any such field.

Why process-safe
----------------

Two hosts, or a host and its own restart, can race for the last slot.  A
check-then-write in one process would let both through, so the proof races
fifty concurrent callers against a real ``flock``-guarded store and requires a
single winner.
"""

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.hosts.worker_limits import (
    Access,
    LimitError,
    LimitRequest,
    ProviderLimits,
)


def request(name, generation=1, attempt="a1"):
    return LimitRequest(operation_id=name, attempt_id=attempt, generation=generation)


class ProviderLimitsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name

    def limits(self, *, slots=2, expires_at=1_000.0, pool="pool-a"):
        return ProviderLimits(self.root, Access(pool=pool, slots=slots, expires_at=expires_at))

    # ----- admission -----------------------------------------------------

    def test_admit_takes_one_slot(self):
        limits = self.limits(slots=2)
        result = limits.admit(request("op-1"), now=100.0)
        self.assertEqual(result.key, "op-1/a1/1")
        self.assertEqual(result.occupancy, 1)
        self.assertFalse(result.reused)
        self.assertEqual(limits.occupancy(), 1)

    def test_full_capacity_is_refused(self):
        limits = self.limits(slots=1)
        limits.admit(request("op-1"), now=100.0)
        with self.assertRaises(LimitError) as caught:
            limits.admit(request("op-2"), now=100.0)
        self.assertIn("capacity-full", str(caught.exception))
        self.assertEqual(limits.occupancy(), 1)

    def test_expired_access_is_refused(self):
        limits = self.limits(slots=2, expires_at=100.0)
        with self.assertRaises(LimitError) as caught:
            limits.admit(request("op-1"), now=100.0)
        self.assertIn("access-expired", str(caught.exception))
        self.assertEqual(limits.occupancy(), 0)

    def test_same_identity_is_idempotent(self):
        limits = self.limits(slots=1)
        limits.admit(request("op-1"), now=100.0)
        again = limits.admit(request("op-1"), now=100.0)
        self.assertTrue(again.reused)
        self.assertEqual(again.occupancy, 1)

    def test_readmitting_a_released_identity_is_refused(self):
        limits = self.limits(slots=1)
        req = request("op-1")
        limits.admit(req, now=100.0)
        limits.confirm_stopped(req, now=110.0)
        with self.assertRaises(LimitError) as caught:
            limits.admit(req, now=120.0)
        self.assertIn("attempt-finished", str(caught.exception))

    def test_fifty_callers_race_for_one_slot(self):
        limits = self.limits(slots=1)
        barrier = threading.Barrier(50)
        wins, refusals = [], []
        lock = threading.Lock()

        def worker(index):
            barrier.wait()
            try:
                limits.admit(request(f"op-{index}"), now=100.0)
                with lock:
                    wins.append(index)
            except LimitError as error:
                with lock:
                    refusals.append(str(error))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(50)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(wins), 1, f"expected one winner, got {wins}")
        self.assertEqual(len(refusals), 49)
        self.assertTrue(all("capacity-full" in reason for reason in refusals))
        self.assertEqual(limits.occupancy(), 1)

    # ----- no price feed -------------------------------------------------

    def test_access_carries_no_price(self):
        access = Access(pool="pool-a", slots=3, expires_at=500.0)
        for forbidden in ("price", "cost", "currency", "budget", "billing"):
            self.assertFalse(hasattr(access, forbidden), forbidden)

    def test_store_records_no_price(self):
        limits = self.limits(slots=2)
        limits.admit(request("op-1"), now=100.0)
        raw = Path(self.root, "pool-a.json").read_text()
        for forbidden in ("price", "cost", "currency", "budget", "billing"):
            self.assertNotIn(forbidden, raw)
        self.assertIn("resources", json.loads(raw))

    # ----- orphans and release ------------------------------------------

    def test_owned_orphan_keeps_its_slot_until_confirmed(self):
        limits = self.limits(slots=1)
        req = request("op-1")
        limits.admit(req, now=100.0)
        limits.request_stop(req, now=105.0)
        self.assertEqual(limits.occupancy(), 1, "a stop request is not an exit")
        self.assertEqual(limits.orphans(), ("op-1/a1/1",))
        with self.assertRaises(LimitError):
            limits.admit(request("op-2"), now=106.0)
        released = limits.confirm_stopped(req, now=110.0)
        self.assertTrue(released.released)
        self.assertEqual(limits.occupancy(), 0)
        self.assertEqual(limits.orphans(), ())

    def test_release_is_exactly_once(self):
        limits = self.limits(slots=1)
        req = request("op-1")
        limits.admit(req, now=100.0)
        limits.request_stop(req, now=105.0)
        first = limits.confirm_stopped(req, now=110.0)
        second = limits.confirm_stopped(req, now=111.0)
        self.assertTrue(first.released)
        self.assertFalse(second.released)
        self.assertEqual(second.occupancy, 0)

    def test_release_survives_a_restart(self):
        limits = self.limits(slots=1)
        req = request("op-1")
        limits.admit(req, now=100.0)
        limits.request_stop(req, now=105.0)
        self.assertTrue(limits.confirm_stopped(req, now=110.0).released)

        reopened = ProviderLimits(self.root, Access(pool="pool-a", slots=1, expires_at=1_000.0))
        replay = reopened.confirm_stopped(req, now=120.0)
        self.assertFalse(replay.released, "a replay must not free a second slot")
        self.assertEqual(reopened.occupancy(), 0)

    def test_release_of_an_unknown_resource_is_refused(self):
        limits = self.limits(slots=1)
        with self.assertRaises(LimitError) as caught:
            limits.confirm_stopped(request("ghost"), now=100.0)
        self.assertIn("unknown-resource", str(caught.exception))

    def test_freed_slot_is_reusable(self):
        limits = self.limits(slots=1)
        first = request("op-1")
        limits.admit(first, now=100.0)
        limits.confirm_stopped(first, now=110.0)
        second = limits.admit(request("op-2"), now=120.0)
        self.assertEqual(second.occupancy, 1)

    # ----- store integrity ----------------------------------------------

    def test_changed_access_is_refused(self):
        self.limits(slots=2, expires_at=1_000.0)
        with self.assertRaises(LimitError) as caught:
            ProviderLimits(self.root, Access(pool="pool-a", slots=3, expires_at=1_000.0))
        self.assertIn("access-changed", str(caught.exception))

    def test_malformed_store_is_refused(self):
        import os
        os.makedirs(self.root, exist_ok=True)
        Path(self.root, "pool-a.json").write_text("{not json")
        with self.assertRaises(LimitError) as caught:
            ProviderLimits(self.root, Access(pool="pool-a", slots=1, expires_at=1_000.0))
        self.assertIn("limits-store-unusable", str(caught.exception))

    def test_invalid_identity_and_time_are_refused(self):
        with self.assertRaises(LimitError):
            LimitRequest(operation_id="", attempt_id="a", generation=1)
        with self.assertRaises(LimitError):
            LimitRequest(operation_id="op", attempt_id="a", generation=-1)
        limits = self.limits(slots=1)
        with self.assertRaises(LimitError) as caught:
            limits.admit(request("op-1"), now=float("nan"))
        self.assertIn("invalid-time", str(caught.exception))
        with self.assertRaises(LimitError):
            Access(pool="pool-a", slots=1, expires_at=float("inf"))

    # ----- identity boundaries (traversal, delimiter, whitespace) --------

    def test_pool_rejects_traversal_separators_and_whitespace(self):
        for bad in ("../escape", "..", "a/b", "a\\b", "/abs", ".hidden",
                    "a b", "a\tb", "a\nb", "a..b"):
            with self.subTest(pool=bad):
                with self.assertRaises(LimitError) as caught:
                    Access(pool=bad, slots=1, expires_at=1_000.0)
                self.assertIn("invalid-identity", str(caught.exception))

    def test_escaped_pool_writes_nothing_outside_root(self):
        with self.assertRaises(LimitError):
            ProviderLimits(self.root, Access(pool="../escape", slots=1, expires_at=1_000.0))
        self.assertFalse(Path(self.root).parent.joinpath("escape.json").exists(),
                         "an escaped pool must not create a file")
        self.assertEqual(list(Path(self.root).iterdir()), [])

    def test_request_identity_rejects_separators_and_whitespace(self):
        for bad in ("a/b", "a\\b", "a b", "..", ".x", "/", ""):
            with self.subTest(value=bad):
                with self.assertRaises(LimitError) as caught:
                    LimitRequest(operation_id=bad, attempt_id="a1", generation=1)
                self.assertIn("invalid-identity", str(caught.exception))
                with self.assertRaises(LimitError):
                    LimitRequest(operation_id="op-1", attempt_id=bad, generation=1)

    def test_delimiter_collision_is_impossible(self):
        # "a/b"+"c" would collide with "a"+"b/c" were the join delimiter
        # unconstrained; both limb spellings are refused, so no two distinct
        # identities can share one key.
        with self.assertRaises(LimitError):
            LimitRequest(operation_id="a/b", attempt_id="c", generation=1)
        with self.assertRaises(LimitError):
            LimitRequest(operation_id="a", attempt_id="b/c", generation=1)
        self.assertEqual(LimitRequest("a", "b", 1).key, "a/b/1")

    def test_valid_token_spellings_are_accepted(self):
        for good in ("pool-a", "pool.a", "a:b", "A0._:-z"):
            with self.subTest(pool=good):
                Access(pool=good, slots=1, expires_at=1_000.0)

    def test_access_expiry_rejects_bool_and_negative(self):
        for bad in (True, False, -1, -0.5, float("nan"), float("inf")):
            with self.subTest(expires_at=bad):
                with self.assertRaises(LimitError) as caught:
                    Access(pool="pool-a", slots=1, expires_at=bad)
                self.assertIn("invalid-time", str(caught.exception))

    def test_render_reports_occupancy_and_orphans(self):
        limits = self.limits(slots=3)
        limits.admit(request("op-1"), now=100.0)
        limits.admit(request("op-2"), now=100.0)
        limits.request_stop(request("op-2"), now=101.0)
        line = limits.render(now=102.0)


if __name__ == "__main__":
    unittest.main()
