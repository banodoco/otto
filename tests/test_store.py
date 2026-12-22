"""P4 focused proof: the disposable runtime cache and its GitHub/Git rebuild seam.

The module is ``otto/runtime/store.py``.  GitHub and Git are the sole source of
truth for the controller's live runtime state; ``SQLiteRuntimeCache`` is a
*disposable* cache of it.  What is asserted here, in the order the contract names
it:

* the cache carries only a **projection** of the GitHub/Git-authoritative leases,
  asks and resolutions, plus local-disposable dedupe, cursors and occurrence
  claims -- never a SQLite-authoritative decision: :meth:`authorise` refuses a
  superseded or expired lease, and :meth:`is_resolved` is true only because
  GitHub/Git records a resolution, never because a local write said so;
* the **rebuild litmus**: hydrate from GitHub/Git records, delete the local
  SQLite file -- including its ``-wal`` and ``-shm`` files -- mid-run, rebuild
  from GitHub/Git, and lose *nothing but speed*: zero lost asks, resolutions or
  leases, and at most one re-read;
* the local-disposable state (the dedupe seen-set, the ingestion cursor and the
  occurrence claims) is exactly what a lost cache may drop;
* a ``NaN``/``±inf`` number never reaches a TTL comparison: ``_number`` refuses
  it, so a non-finite ``ttl_seconds``, ``acquired_at`` or ``now`` is refused.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from otto.runtime.store import (
    DEFAULT_TTL_SECONDS,
    LEASE_FIELDS,
    AuthoritySnapshot,
    FencedLease,
    RuntimeAuthority,
    SQLiteRuntimeCache,
    StoreConflict,
    StoreRefused,
)

REPO = "banodoco/otto"
ISSUE = 590
KEY = "workspace:otto/release/lane:runtime-and-allocation"
HOLDER = "session:holder-one"
OTHER = "session:holder-two"
OPERATION = "op-0001"


def lease(key: str, holder: str, generation: int, *, acquired_at: float,
          ttl_seconds: float = DEFAULT_TTL_SECONDS, released_at: float | None = None,
          predecessor: str = "", operation_id: str = OPERATION) -> dict:
    return {"key": key, "holder": holder, "operation_id": operation_id,
            "generation": generation, "acquired_at": acquired_at, "ttl_seconds": ttl_seconds,
            "released_at": released_at, "predecessor": predecessor}


def ask(repo: str, issue: int, comment_id: int, asked_at: float) -> dict:
    return {"repo": repo, "issue": issue, "comment_id": comment_id, "asked_at": asked_at}


def resolution(repo: str, issue: int, comment_id: int, resolved_at: float) -> dict:
    return {"repo": repo, "issue": issue, "comment_id": comment_id, "resolved_at": resolved_at}


class RecordingAuthority:
    """A GitHub/Git authority over a fixed record log, counting how often it is read."""

    def __init__(self, snapshot: AuthoritySnapshot) -> None:
        self.snapshot_value = snapshot
        self.reads = 0

    def snapshot(self) -> AuthoritySnapshot:
        self.reads += 1
        return self.snapshot_value


class CacheTestCase(unittest.TestCase):
    def make(self, snapshot: AuthoritySnapshot) -> tuple[SQLiteRuntimeCache, RecordingAuthority]:
        temp = tempfile.TemporaryDirectory(prefix="otto-cache-")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "runtime.sqlite"
        authority = RecordingAuthority(snapshot)
        return SQLiteRuntimeCache(self.path, authority), authority

    def delete_database(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            Path(str(self.path) + suffix).unlink(missing_ok=True)


# --- the rebuild litmus ---------------------------------------------------


class RebuildLitmusTests(CacheTestCase):
    """Hydrate from GitHub/Git, lose the file, rebuild: nothing is lost but speed."""

    def setUp(self) -> None:
        self.cache, self.authority = self.make(AuthoritySnapshot(
            leases=(
                lease(KEY, HOLDER, 1, acquired_at=100.0, ttl_seconds=10.0),
                lease(KEY, OTHER, 2, acquired_at=200.0, ttl_seconds=3600.0, predecessor=HOLDER),
                lease("board:other", HOLDER, 1, acquired_at=100.0),
            ),
            asks=(ask(REPO, ISSUE, 11, 100.0), ask(REPO, ISSUE, 12, 101.0)),
            resolutions=(resolution(REPO, ISSUE, 11, 110.0),),
        ))

    def test_a_rebuild_reads_github_once_and_materialises_the_projection(self):
        self.assertEqual(self.cache.rebuild(), 1)
        self.assertEqual(self.authority.reads, 1)
        self.assertEqual(self.cache.generation(KEY), 2)
        self.assertEqual(self.cache.read(KEY).holder, OTHER)
        self.assertEqual(self.cache.read(KEY).predecessor, HOLDER)
        self.assertEqual(self.cache.pending_asks(REPO, ISSUE), (12,))
        self.assertTrue(self.cache.is_resolved(REPO, ISSUE, 11))
        self.assertFalse(self.cache.is_resolved(REPO, ISSUE, 12))
        self.assertEqual(self.cache.digest(), self.authority.snapshot_value.etag())

    def test_deleting_the_database_mid_run_loses_only_speed(self):
        self.cache.rebuild()
        # Local-disposable state a running controller would hold at the moment it dies.
        self.assertTrue(self.cache.claim_occurrence("slot:2026-12-22T00:45", HOLDER, now=1.0))
        self.assertTrue(self.cache.record_delivery(REPO, ISSUE, 99, ingested_at=1.0))
        self.assertEqual(self.cache.put_cursor(REPO, ISSUE, 99), 99)

        # The machine loses the cache mid-run: the database, its write-ahead log
        # and its shared-memory file all go.
        self.delete_database()
        self.assertEqual(self.authority.reads, 1)

        # One rebuild, one further read, and zero lost asks, resolutions or leases.
        self.assertEqual(self.cache.rebuild(), 1)
        self.assertEqual(self.authority.reads, 2)
        self.assertEqual(self.cache.generation(KEY), 2)
        self.assertEqual(self.cache.read(KEY).holder, OTHER)
        self.assertEqual(self.cache.pending_asks(REPO, ISSUE), (12,))
        self.assertTrue(self.cache.is_resolved(REPO, ISSUE, 11))

        # What is gone is exactly the local-disposable state: it can be re-taken.
        self.assertTrue(self.cache.claim_occurrence("slot:2026-12-22T00:45", HOLDER, now=2.0))
        self.assertTrue(self.cache.record_delivery(REPO, ISSUE, 99, ingested_at=2.0))
        self.assertEqual(self.cache.read_cursor(REPO, ISSUE), 0)

    def test_rebuilding_twice_is_idempotent(self):
        self.cache.rebuild()
        self.cache.rebuild()
        self.assertEqual(self.authority.reads, 2)
        self.assertEqual(self.cache.read(KEY).holder, OTHER)
        self.assertEqual(self.cache.pending_asks(REPO, ISSUE), (12,))

    def test_a_read_never_creates_the_database(self):
        self.assertIsNone(self.cache.read(KEY))
        self.assertEqual(self.cache.generation(KEY), 0)
        self.assertEqual(self.cache.pending_asks(REPO, ISSUE), ())
        self.assertFalse(self.cache.is_resolved(REPO, ISSUE, 11))
        self.assertEqual(self.cache.digest(), "")
        self.assertFalse(self.path.exists())

    def test_the_authority_is_a_runtime_authority(self):
        self.assertIsInstance(self.authority, RuntimeAuthority)


# --- the projection is a cache of GitHub/Git, never a decision ------------


class ProjectionTests(CacheTestCase):
    def test_a_superseded_lease_is_refused_by_authorise(self):
        cache, _ = self.make(AuthoritySnapshot(leases=(
            lease(KEY, HOLDER, 1, acquired_at=100.0, ttl_seconds=3600.0),
            lease(KEY, OTHER, 2, acquired_at=200.0, ttl_seconds=3600.0, predecessor=HOLDER),
        )))
        cache.rebuild()
        superseded = FencedLease(key=KEY, holder=HOLDER, operation_id=OPERATION,
                                 generation=1, acquired_at=100.0, ttl_seconds=3600.0)
        with self.assertRaises(StoreConflict):
            cache.authorise(superseded, now=210.0)
        current = cache.read(KEY)
        self.assertEqual(cache.authorise(current, now=210.0), current)

    def test_an_expired_lease_is_refused_by_authorise(self):
        cache, _ = self.make(AuthoritySnapshot(leases=(
            lease(KEY, HOLDER, 1, acquired_at=100.0, ttl_seconds=10.0),
        )))
        cache.rebuild()
        with self.assertRaises(StoreRefused):
            cache.authorise(cache.read(KEY), now=111.0)

    def test_a_released_lease_is_not_live(self):
        cache, _ = self.make(AuthoritySnapshot(leases=(
            lease(KEY, HOLDER, 1, acquired_at=100.0, released_at=150.0),
        )))
        cache.rebuild()
        self.assertFalse(cache.read(KEY).live(200.0))
        with self.assertRaises(StoreRefused):
            cache.authorise(cache.read(KEY), now=200.0)

    def test_a_malformed_lease_record_is_refused_rather_than_projected(self):
        with self.assertRaises(StoreRefused):
            FencedLease(key=" ", holder=HOLDER, operation_id=OPERATION, generation=1, acquired_at=1.0)
        with self.assertRaises(StoreRefused):
            FencedLease(key=KEY, holder=HOLDER, operation_id=OPERATION, generation=1,
                        acquired_at=1.0, ttl_seconds=0.0)
        # A record that carries an extra field -- a host id, say -- is refused.
        with self.assertRaises(StoreRefused):
            FencedLease.from_dict({"key": KEY, "host_id": "i-0", "generation": 1})
        self.assertEqual(len(LEASE_FIELDS), len(set(LEASE_FIELDS)))


# --- the local-disposable state -------------------------------------------


class LocalDisposableTests(CacheTestCase):
    def setUp(self) -> None:
        self.cache, _ = self.make(AuthoritySnapshot())

    def test_an_occurrence_is_claimed_exactly_once(self):
        self.assertTrue(self.cache.claim_occurrence("slot:2026-12-22T00:45", HOLDER, now=100.0))
        self.assertFalse(self.cache.claim_occurrence("slot:2026-12-22T00:45", HOLDER, now=101.0))
        self.assertFalse(self.cache.claim_occurrence("slot:2026-12-22T00:45", OTHER, now=102.0))
        self.assertTrue(self.cache.claim_occurrence("slot:2026-12-22T01:45", HOLDER, now=103.0))

    def test_a_delivery_is_recorded_once_in_the_dedupe_seen_set(self):
        self.assertTrue(self.cache.record_delivery(REPO, ISSUE, 11, ingested_at=100.0))
        self.assertFalse(self.cache.record_delivery(REPO, ISSUE, 11, ingested_at=100.0))
        self.assertTrue(self.cache.record_delivery(REPO, ISSUE, 12, ingested_at=100.0))

    def test_the_cursor_never_moves_backwards(self):
        self.assertEqual(self.cache.read_cursor(REPO, ISSUE), 0)
        self.assertEqual(self.cache.put_cursor(REPO, ISSUE, 11), 11)
        self.assertEqual(self.cache.put_cursor(REPO, ISSUE, 12), 12)
        with self.assertRaises(StoreRefused):
            self.cache.put_cursor(REPO, ISSUE, 11)


# --- the inbox is GitHub/Git-authoritative --------------------------------


class InboxTests(CacheTestCase):
    def test_a_local_delivery_never_resolves_an_ask(self):
        cache, authority = self.make(AuthoritySnapshot(asks=(ask(REPO, ISSUE, 11, 100.0),)))
        cache.rebuild()
        self.assertEqual(cache.pending_asks(REPO, ISSUE), (11,))
        # A local delivery is only a dedupe entry: it cannot resolve the ask.
        self.assertTrue(cache.record_delivery(REPO, ISSUE, 11, ingested_at=100.0))
        self.assertFalse(cache.is_resolved(REPO, ISSUE, 11))
        self.assertEqual(cache.pending_asks(REPO, ISSUE), (11,))
        # A resolution appears only once GitHub/Git records it and the cache rebuilds.
        authority.snapshot_value = AuthoritySnapshot(
            asks=(ask(REPO, ISSUE, 11, 100.0),),
            resolutions=(resolution(REPO, ISSUE, 11, 110.0),))
        cache.rebuild()
        self.assertTrue(cache.is_resolved(REPO, ISSUE, 11))
        self.assertEqual(cache.pending_asks(REPO, ISSUE), ())

    def test_boards_are_independent(self):
        cache, _ = self.make(AuthoritySnapshot(asks=(
            ask(REPO, ISSUE, 11, 100.0), ask(REPO, 174, 22, 100.0))))
        cache.rebuild()
        self.assertEqual(cache.pending_asks(REPO, ISSUE), (11,))
        self.assertEqual(cache.pending_asks(REPO, 174), (22,))


# --- a non-finite number never reaches a TTL comparison -------------------


class FiniteNumberTests(CacheTestCase):
    def test_a_non_finite_lease_number_is_refused(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(StoreRefused):
                FencedLease(key=KEY, holder=HOLDER, operation_id=OPERATION, generation=1,
                            acquired_at=bad)
            with self.assertRaises(StoreRefused):
                FencedLease(key=KEY, holder=HOLDER, operation_id=OPERATION, generation=1,
                            acquired_at=100.0, ttl_seconds=bad)
            with self.assertRaises(StoreRefused):
                FencedLease(key=KEY, holder=HOLDER, operation_id=OPERATION, generation=1,
                            acquired_at=100.0, released_at=bad)

    def test_a_non_finite_record_is_refused_at_rebuild(self):
        cache, _ = self.make(AuthoritySnapshot(leases=(
            lease(KEY, HOLDER, 1, acquired_at=100.0, ttl_seconds=float("nan")),
        )))
        with self.assertRaises(StoreRefused):
            cache.rebuild()

    def test_a_non_finite_now_is_refused(self):
        cache, _ = self.make(AuthoritySnapshot(leases=(
            lease(KEY, HOLDER, 1, acquired_at=100.0, ttl_seconds=3600.0),
        )))
        cache.rebuild()
        with self.assertRaises(StoreRefused):
            cache.authorise(cache.read(KEY), now=float("nan"))
        with self.assertRaises(StoreRefused):
            cache.claim_occurrence("slot:x", HOLDER, now=float("inf"))


if __name__ == "__main__":
    unittest.main()
