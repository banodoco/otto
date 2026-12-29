"""Exact-page isolation, availability and expiry at the broker boundary."""
from dataclasses import replace
import unittest
import threading
import time
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from otto.github_budget import GitHubBudgetError, for_quota_owner
from otto.shared_reads import (
    AuthorizedPages, BoardReadError, PageAccess, REPRESENTATION, SharedReadCoordinator, StaleRead, UpstreamPage,
)


PAGE = "repos/example/work/issues/58/comments?per_page=100&page=1"


class VerifiedPageTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.grant = PageAccess("alice", "dev", "grant-1", "app-11", 10000)
        self.calls = []
        self.after = None

        def fetch(endpoint, media, owner):
            self.calls.append((endpoint, media, for_quota_owner(owner)))
            if self.after:
                self.after()
            return UpstreamPage(200, True, self.now, [{"id": len(self.calls)}])

        self.pages = AuthorizedPages(
            authorize=lambda path, media: self.grant, fetch=fetch, clock=lambda: self.now)

    def test_group_scope_and_quota_are_independent(self):
        first = self.pages.read(PAGE)
        first[0]["delivered"] = True
        self.grant = replace(self.grant, principal="bob")
        self.assertEqual(self.pages.read(PAGE), [{"id": 1}])
        self.grant = replace(self.grant, visibility="ops")
        self.assertEqual(self.pages.read(PAGE), [{"id": 2}])
        self.assertIs(self.calls[0][-1], self.calls[1][-1])
        self.grant = replace(self.grant, revision="changed")
        self.assertEqual(self.pages.read(PAGE), [{"id": 3}])
        self.pages.read(PAGE + "0")
        self.pages.read(PAGE, representation="different")
        self.assertEqual(len(self.calls), 5)

    def test_no_default_or_expired_scope_even_on_cache_hit(self):
        self.pages.read(PAGE)
        grant = self.grant
        for invalid in (None, replace(grant, principal=""), replace(grant, expires_at=self.now),
                        replace(grant, visibility="ctx-gh-cli"), replace(grant, revision="unknown"),
                        replace(grant, expires_at=float("nan")), replace(grant, quota_owner="anonymous")):
            self.grant = invalid
            with self.assertRaises(BoardReadError):
                self.pages.read(PAGE)
        self.assertEqual(len(self.calls), 1)
        with self.assertRaises(GitHubBudgetError):
            for_quota_owner("ctx-gh-cli")

    def test_invalidations_and_sweep_supersede_warm_pages(self):
        scope = self.grant.partition()
        self.pages.read(PAGE)
        self.now += 59
        self.assertEqual(self.pages.read(PAGE), [{"id": 1}])
        self.now += 1
        self.assertEqual(self.pages.read(PAGE), [{"id": 2}])
        self.assertEqual(self.pages.coordinator.generation(scope, PAGE), 0)
        self.pages.coordinator.invalidate(scope, PAGE, REPRESENTATION)
        self.assertEqual(self.pages.coordinator.generation(scope, PAGE), 1)
        self.assertEqual(self.pages.read(PAGE), [{"id": 3}])
        self.pages.coordinator.reconcile(scope)
        self.assertEqual(self.pages.read(PAGE), [{"id": 4}])

    def test_revoke_or_invalidate_mid_fetch_discards_reply(self):
        valid = self.grant
        self.after = lambda: setattr(self, "grant", None)
        with self.assertRaises(BoardReadError):
            self.pages.read(PAGE)
        self.grant = valid
        self.after = lambda: self.pages.coordinator.invalidate(valid.partition(), PAGE)
        with self.assertRaises(StaleRead):
            self.pages.read(PAGE)
        self.after = None
        self.assertEqual(self.pages.read(PAGE), [{"id": 3}])

    def test_require_exact_page_evidence(self):
        for result in ([], {}, UpstreamPage(403, True, 100, []),
                       UpstreamPage(200, False, 100, []), UpstreamPage(200, True, 40, []),
                       UpstreamPage(200, True, 101, []), UpstreamPage(200, True, 100, {"message": "no"}),
                       UpstreamPage(200, True, 100, {"incomplete_results": True})):
            with self.subTest(result=result):
                self.pages._fetch = lambda *a: result
                with self.assertRaisesRegex(BoardReadError, "unknown"):
                    self.pages.read(PAGE)
                self.assertFalse(self.pages.coordinator._cache)

    def test_cutoff_freshness_and_authority_checked_after_decoding(self):
        self.pages._fetch = lambda *a: UpstreamPage(200, True, 80, [])
        self.assertEqual(self.pages.observe(PAGE).observed_at, 80)
        load = json.loads

        def revoked(data):
            self.grant = None
            return load(data)

        def stale(data):
            self.now = 140
            return load(data)

        with patch("otto.shared_reads.json.loads", side_effect=stale):
            with self.assertRaises(BoardReadError):
                self.pages.observe(PAGE)
        self.now = 100
        with patch("otto.shared_reads.json.loads", side_effect=revoked):
            with self.assertRaises(BoardReadError):
                self.pages.read(PAGE)

    def test_no_later_read_needed_to_evict_old_partitions(self):
        pages = AuthorizedPages(authorize=lambda *a: self.grant, fetch=self.pages._fetch,
                                clock=lambda: self.now, max_age=0.1)
        pages.read(PAGE)
        self.grant = replace(self.grant, revision="revoked")
        until = time.monotonic() + 3
        while pages.coordinator._cache and time.monotonic() < until:
            time.sleep(0.01)
        self.assertFalse(pages.coordinator._cache)
        self.assertFalse(pages.coordinator._page_deadlines)

    def test_full_horizon_includes_forced_sweep(self):
        with self.assertRaises(ValueError):
            AuthorizedPages(authorize=None, fetch=None, max_age=901)
        pages = AuthorizedPages(authorize=lambda *a: self.grant, fetch=self.pages._fetch,
                                clock=lambda: self.now, max_age=900)
        pages.read(PAGE)
        self.now += 899
        self.assertEqual(pages.observe(PAGE).observed_at, 100)
        self.now += 1
        self.assertEqual(pages.observe(PAGE).observed_at, 1000)
        pages.coordinator.reconcile(self.grant.partition())
        pages.read(PAGE)
        self.assertEqual(len(self.calls), 3)

    def test_followers_do_not_inherit_results_or_failures_after_revocation(self):
        for mode in ("revoked", "timeout", "error"):
            with self.subTest(mode=mode), ThreadPoolExecutor(max_workers=2) as pool:
                leader_started = threading.Event()
                resume = threading.Event()
                shared = SharedReadCoordinator(wait_timeout=0.1 if mode == "timeout" else 5)
                grants = {name: replace(self.grant, principal=name) for name in ("alice", "bob")}

                def fetch(*args):
                    leader_started.set()
                    if not resume.wait(5):
                        raise RuntimeError("no release")
                    if mode == "error":
                        raise RuntimeError("alice diagnostic")
                    return UpstreamPage(200, True, 100, [{"id": 1}])

                def read(name):
                    return AuthorizedPages(authorize=lambda *a: grants[name], fetch=fetch,
                                           coordinator=shared, clock=lambda: self.now).read(PAGE)

                leader = pool.submit(read, "alice")
                try:
                    self.assertTrue(leader_started.wait(3))
                    follower = pool.submit(read, "bob")
                    deadline = time.monotonic() + 3
                    while not shared.coalesced and time.monotonic() < deadline:
                        time.sleep(0.001)
                    self.assertEqual(shared.coalesced, 1)
                    if mode == "revoked":
                        grants["bob"] = None
                    if mode != "timeout":
                        resume.set()
                    with self.assertRaisesRegex(BoardReadError, "unknown") as caught:
                        follower.result(timeout=3)
                    self.assertIsNone(caught.exception.__context__)
                    self.assertNotIn("alice", str(caught.exception))
                finally:
                    resume.set()
                if mode == "error":
                    with self.assertRaisesRegex(BoardReadError, "unknown"):
                        leader.result(timeout=3)
                else:
                    self.assertEqual(leader.result(timeout=3), [{"id": 1}])
                self.assertEqual(shared.fetches, 1)
