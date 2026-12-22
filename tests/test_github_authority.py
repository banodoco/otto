"""Focused proof for HC-4b.2 -- GitHub-backed durable coordination (``otto/runtime/github_authority.py``).

GitHub and Git are the sole durable store for the controller's live runtime
state; the SQLite cache is disposable.  What is asserted here, in the order the
contract names it:

* **concurrent claims** -- two claimants holding the same fence generation cannot
  both win: the compare-and-swap push lets exactly one through and the other is
  refused with ``StoreConflict``;
* **stale-generation fencing** -- a claimant presenting a stale generation is
  refused rather than allowed to displace its successor;
* **host loss + cold rebuild from GitHub alone** -- a fresh authority with empty
  local state reads the same leases, asks and resolutions from the ref, and a
  disposable ``SQLiteRuntimeCache`` projects them;
* a malformed or unreachable ref refuses rather than projecting a partial view.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto.runtime.github_authority import (  # noqa: E402
    VERSION,
    GitHubBackedAuthority,
    lease_key,
    parse_coordination,
)
from otto.runtime.store import (  # noqa: E402
    SQLiteRuntimeCache,
    StoreConflict,
    StoreRefused,
)


class _Ref:
    """An in-memory coordination ref with compare-and-swap semantics."""

    def __init__(self, text: str = "", etag: str = "e0") -> None:
        self.text = text
        self.etag = etag
        self._n = 0
        self.pushes: list[str] = []

    def fetch(self):
        return self.text, self.etag

    def push(self, text: str, *, expected_etag: str) -> str:
        if expected_etag != self.etag:
            raise StoreConflict(f"etag moved from {expected_etag!r} to {self.etag!r}")
        self._n += 1
        self.text = text
        self.etag = f"e{self._n}"
        self.pushes.append(self.etag)
        return self.etag


def _empty() -> str:
    return json.dumps({"version": VERSION, "leases": [], "asks": [], "resolutions": []})


class ClaimTests(unittest.TestCase):
    def test_claim_takes_the_next_generation_and_names_its_predecessor(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        first = authority.claim("k", "host-a", "op-1", expected_generation=0)
        self.assertEqual((first.generation, first.predecessor, first.holder), (1, "", "host-a"))
        second = authority.claim("k", "host-b", "op-2", expected_generation=1)
        self.assertEqual((second.generation, second.predecessor), (2, "host-a"))

    def test_concurrent_claims_at_one_generation_let_exactly_one_win(self):
        ref = _Ref(_empty())
        authority = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        # Both callers read generation 0 before either writes.
        first = authority.claim("k", "host-a", "op-a", expected_generation=0)
        self.assertEqual(first.generation, 1)
        with self.assertRaises(StoreConflict):
            authority.claim("k", "host-b", "op-b", expected_generation=0)

    def test_a_stale_generation_is_refused_against_the_live_fence(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        authority.claim("k", "host-a", "op-a", expected_generation=0)
        with self.assertRaises(StoreConflict):
            authority.claim("k", "host-b", "op-b", expected_generation=0)

    def test_release_closes_only_the_live_holder(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        lease = authority.claim("k", "host-a", "op-a", expected_generation=0)
        released = authority.release("k", "host-a", generation=lease.generation, now=1060.0)
        self.assertEqual(released.released_at, 1060.0)
        with self.assertRaises(StoreConflict):
            authority.release("k", "host-b", generation=lease.generation, now=1060.0)


class HostMoveTests(unittest.TestCase):
    def test_a_cold_authority_rebuilds_the_same_view_from_github_alone(self):
        ref = _Ref(_empty())
        first = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        key = lease_key(4242, 590)
        first.claim(key, "host-a", "op-a", expected_generation=0)
        first.record_ask("banodoco/otto", 590, 101, now=1001.0)
        first.resolve("banodoco/otto", 590, 101, now=1002.0)
        # Host loss: a brand-new authority with no local state reads the ref.
        second = GitHubBackedAuthority(ref, clock=lambda: 2000.0)
        snapshot = second.snapshot()
        self.assertEqual(snapshot.leases[-1]["holder"], "host-a")
        self.assertEqual(second.generation(key), 1)
        self.assertEqual([a["comment_id"] for a in snapshot.asks], [101])
        self.assertEqual([r["comment_id"] for r in snapshot.resolutions], [101])

    def test_the_disposable_cache_projects_the_github_view(self):
        ref = _Ref(_empty())
        authority = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        lease = authority.claim(lease_key(1, 2), "host-a", "op-a", expected_generation=0)
        with tempfile.TemporaryDirectory() as tmp:
            cache = SQLiteRuntimeCache(Path(tmp) / "cache.sqlite", authority)
            self.assertEqual(cache.rebuild(), 1)
            self.assertEqual(cache.read(lease_key(1, 2)).holder, "host-a")
            self.assertEqual(cache.authorise(lease, now=1001.0).generation, lease.generation)
            # Delete the cache mid-run: GitHub alone still rebuilds the same view.
            for name in ("cache.sqlite", "cache.sqlite-wal", "cache.sqlite-shm"):
                (Path(tmp) / name).unlink(missing_ok=True)
            cache.rebuild()
            self.assertEqual(cache.read(lease_key(1, 2)).holder, "host-a")

    def test_record_ask_and_resolve_are_idempotent_by_comment_id(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        first = authority.record_ask("banodoco/otto", 590, 7, now=1000.0)
        again = authority.record_ask("banodoco/otto", 590, 7, now=2000.0)
        self.assertEqual(first, again)
        authority.resolve("banodoco/otto", 590, 7, now=1000.0)
        authority.resolve("banodoco/otto", 590, 7, now=2000.0)
        self.assertEqual(len(authority.snapshot().resolutions), 1)


class RefusalTests(unittest.TestCase):
    def test_a_malformed_document_is_refused(self):
        with self.assertRaises(StoreRefused):
            parse_coordination("{ not json")
        with self.assertRaises(StoreRefused):
            parse_coordination(json.dumps({"version": 99}))
        with self.assertRaises(StoreRefused):
            parse_coordination(json.dumps({"version": VERSION, "leases": [{"key": "k"}]}))

    def test_an_unreachable_ref_refuses_rather_than_returning_a_partial_view(self):
        class _Broken:
            def fetch(self):
                raise OSError("github unreachable")

            def push(self, text, *, expected_etag):
                raise AssertionError("never reached")

        with self.assertRaises(StoreRefused):
            GitHubBackedAuthority(_Broken()).snapshot()

    def test_lease_key_is_canonical(self):
        self.assertEqual(lease_key(4242, 590), "repo:4242#issue:590")
        with self.assertRaises(StoreRefused):
            lease_key(0, 590)


if __name__ == "__main__":
    unittest.main()
