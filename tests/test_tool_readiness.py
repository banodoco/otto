"""``otto.core.tool_readiness``: only dated, fresh, newer, same-host proof clears a failure."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from otto.core import tool_readiness as readiness

PIN = "a" * 40
HOST = "i-0123456789abcdef0"
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)


def stamp(minutes: float) -> str:
    return (NOW + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def proof(status="ready", *, at=0, host=HOST, **fields) -> dict:
    return readiness.record(
        status=status, host=host, declared_pin=PIN, observed_pin=PIN, sender_ready=True,
        checked_at=None if at is None else stamp(at), **fields)


FAILED = proof("failed", at=-30, fault="PIN_DRIFT")


class OnlyProofClearsAFailure(unittest.TestCase):
    def test_a_strictly_newer_fresh_same_host_ready_recovers(self):
        held = readiness.merge(FAILED, proof(at=-5), end=stamp(0))
        self.assertEqual(("ready", stamp(-5)), (held["status"], held["checked_at"]))

    def test_a_reordered_older_or_equal_ready_never_clears_it(self):
        for name, at in (("older", -45), ("same instant", -30)):
            with self.subTest(name):
                self.assertEqual(FAILED, readiness.merge(FAILED, proof(at=at), end=stamp(0)))

    def test_an_undated_ready_is_never_given_a_time_and_never_clears_it(self):
        self.assertEqual(FAILED, readiness.merge(FAILED, proof(at=None), end=stamp(0)))
        # Not even when the caller does not ask for an age check.
        self.assertEqual(FAILED, readiness.merge(FAILED, proof(at=None)))

    def test_a_ready_for_another_host_or_no_host_never_clears_it(self):
        for name, host in (("another host", "i-0fedcba9876543210"), ("no host", None)):
            with self.subTest(name):
                self.assertEqual(FAILED, readiness.merge(FAILED, proof(at=-5, host=host), end=stamp(0)))

    def test_a_stale_or_future_ready_never_clears_it(self):
        for name, at in (("older than the window", -90), ("from the future", 10)):
            with self.subTest(name):
                self.assertEqual(FAILED, readiness.merge(FAILED, proof(at=at), end=stamp(0)))

    def test_nothing_unready_clears_it(self):
        for name, incoming in (("nothing", None), ("unknown", proof("unknown", at=-1)),
                               ("an unready sender", proof(at=-1) | {"sender_ready": False}
                                | {"status": "ready"}), ("a pin conflict", proof(at=-1) | {"observed_pin": "b" * 40})):
            with self.subTest(name):
                held = readiness.merge(FAILED, incoming, end=stamp(0))
                self.assertTrue(readiness.is_failed(held))

    def test_a_newer_failure_replaces_an_older_one_and_a_ready_replaces_a_non_failure(self):
        newer = proof("failed", at=-1, fault="SENDER")
        self.assertEqual(newer, readiness.merge(FAILED, newer, end=stamp(0)))
        self.assertEqual(proof(at=-1), readiness.merge(proof("unknown", at=-20), proof(at=-1)))

    def test_a_failure_that_never_named_its_host_is_cleared_by_any_named_host(self):
        unbound = proof("failed", at=-30, host=None)
        self.assertEqual("ready", readiness.merge(unbound, proof(at=-5), end=stamp(0))["status"])
        self.assertTrue(readiness.recovers(unbound, proof(at=-5), end=stamp(0)))
        self.assertFalse(readiness.recovers(unbound, proof(at=-5, host=None), end=stamp(0)))


if __name__ == "__main__":
    unittest.main()
