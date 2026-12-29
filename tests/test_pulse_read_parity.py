"""Exact-page isolation, availability and expiry at the broker boundary."""
from dataclasses import replace
import unittest

from otto.github_budget import GitHubBudgetError, for_quota_owner
from otto.shared_reads import (
    AuthorizedPages, BoardReadError, PageAccess, REPRESENTATION, StaleRead,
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
            return [{"id": len(self.calls)}]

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
        self.pages.coordinator.invalidate(scope, PAGE, REPRESENTATION)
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
