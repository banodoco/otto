"""GH-1 — reproduce and count the shared GitHub read paths.

First task of the *Shared GitHub reads* project
(``dev/projects/shared-github-reads``). It is a measurement, not a fix: it
reproduces the thundering herd the project exists to remove and records which
transports already share a read and which bypass sharing entirely.

Everything here is offline. No test can reach GitHub: the board reader is
driven by an in-process fake transport and the ``gh`` CLI seam is replaced
with a counting callable. The one subprocess seam that is exercised (the
credential lookup) is patched.

Transport inventory
===================

"Shares" means two readers with the same effective access observe one upstream
fetch (or, when warm, one free conditional revalidation). "Bypasses" means a
fresh upstream request per call no matter what is cached.

Otto
----

* ``otto/boards.py`` ``ConditionalBoardReader`` — per-invocation memo plus a
  scoped conditional-GET disk cache under ``~/.cache/otto/board-read``. The
  key is ``sha256(github.com/vnd.github+json\\0<scope>\\0<endpoint>)``, so it
  shares across processes for one ``(scope, endpoint)`` and never across
  scopes. Warm reads send ``If-None-Match``; a 304 is free.
* ``otto/boards.py`` ``_gh_transport`` — the raw ``gh api --include``
  conditional GET; no cache of its own.
* ``otto/boards.py`` ``board_credential_scope`` — ``GH_TOKEN`` /
  ``GITHUB_TOKEN`` / ``gh auth token`` folded to ``ctx-<sha256[:16]>``; the
  token itself is never stored. This is the scope that partitions the cache.
* ``otto/gh.py`` ``read`` — endpoint-only ETag cache under
  ``~/.cache/otto/gh-etag``. Shares across processes for one exact endpoint,
  but is *not* scoped to a credential context.
* ``otto/gh.py`` ``checks`` / ``watch`` — the batched GraphQL rollup. There is
  no cache: every call is a fresh ``POST``. BYPASSES sharing.
* ``otto/effects.py`` ``_api`` — fixed-authority ``http.client`` HTTPS with a
  Bearer token, used for board send/readback. No cache. BYPASSES sharing.

Astrid (``astrid-dev``; inventoried read-only, not imported here)
----------------------------------------------------------------

* ``scripts/gh_cache.py`` ``get`` — endpoint-only ETag cache under
  ``~/.cache/astrid-dev/gh-etag``. Same shape as ``otto/gh.py``: shares per
  exact endpoint, not scoped to a credential.
* ``scripts/boards.py`` ``api`` — ``GH_TOKEN`` set (or ``gh`` missing) routes
  to ``contribution_api.request``, a direct HTTPS read with no cache, so the
  token path BYPASSES ``gh_cache``; otherwise ``gh_cache.get``.
* ``scripts/boards.py`` ``comments`` — paginates
  ``/repos/.../issues/N/comments?per_page=100&page=P``; every page is its own
  endpoint, shared only per exact page.
* ``scripts/boards.py`` ``search_boards`` — ``/search/issues?q=...`` through
  the same cache, but search has its own rate-limit bucket.
* ``scripts/otto_dev.py`` ``_dev_api_send`` — a GET with no payload goes
  through ``gh_cache.get`` when the cache is enabled and Otto's transport is
  intact; otherwise Otto's ``_api``.
* ``scripts/otto_dev.py`` ``_dev_reads_once`` / ``_dev_read_one`` — dedupes
  identical GETs within one command with a shared ``Future``, and
  ``_dev_concurrently`` overlaps independent reads (at most 16). Shares only
  inside a single command.
* ``scripts/otto_dev.py`` ``_dev_job_log`` — a direct
  ``gh api .../actions/jobs/{id}/logs`` call with no cache. BYPASSES sharing.

What bypasses sharing, in one line: the GraphQL rollup (``gh.checks`` /
``gh.watch``), the direct HTTPS ``effects._api`` send/readback, and every
``GH_TOKEN`` path that leaves ``gh_cache`` for ``contribution_api``. The REST
paths (``otto/gh.py read``, the ``otto/boards.py`` reader, ``astrid
gh_cache``) share per exact endpoint; only the board reader also partitions by
credential scope.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from otto import boards, gh
from otto.boards import ConditionalBoardReader, FetchResult

# The scale GH-1 asks for: fifty workers observing the same page at once.
READERS = 50
REPOSITORY = "example/scratch"
ISSUE = 1
ISSUE_ENDPOINT = f"/repos/{REPOSITORY}/issues/{ISSUE}"
ETAG = '"v1"'


def _issue(number, comments=0, body="board"):
    return {"number": number, "comments": comments, "body": body}


def _comment(comment_id, body="note"):
    return {"id": comment_id, "body": body, "created_at": "2026-12-10T12:00:00Z",
            "user": {"login": "author"}}


def _rollup_response():
    contexts = [{"__typename": "CheckRun", "name": "unit", "status": "COMPLETED",
                 "conclusion": "SUCCESS"}]
    rollup = {"state": "SUCCESS", "contexts": {"totalCount": 1, "nodes": contexts}}
    pull = {"number": 7, "headRefOid": "abcdef", "state": "OPEN", "merged": False,
            "commits": {"nodes": [{"commit": {"statusCheckRollup": rollup}}]}}
    return {"data": {"rateLimit": {"cost": 1, "remaining": 4953,
                                   "resetAt": "2026-12-10T12:00:00Z"},
                     "repository": {"pullRequest": pull}}}


class CountingTransport:
    """In-process GitHub-shaped conditional GETs; counts every upstream call.

    ``parties`` releases one wave of concurrent readers together, so a cold
    read reproduces the thundering herd deterministically instead of racing
    the first writer to the cache.
    """

    def __init__(self, payloads, *, parties=None, etag=ETAG):
        self.payloads = dict(payloads)
        self.etag = etag
        self.calls = []
        self._lock = threading.Lock()
        self._barrier = threading.Barrier(parties) if parties else None

    def __call__(self, endpoint, etag):
        self._wait()
        with self._lock:
            self.calls.append((endpoint, etag))
        if etag is not None and etag == self.etag:
            return FetchResult(304, self.etag, None)
        return FetchResult(200, self.etag, self.payloads[endpoint])

    def _wait(self):
        if self._barrier is not None:
            try:
                self._barrier.wait(timeout=30)
            except threading.BrokenBarrierError:
                pass

    def endpoints(self):
        return [endpoint for endpoint, _etag in self.calls]


class FakeGhRun:
    """The ``gh`` subprocess seam for ``otto/gh.py``; records every command.

    REST commands answer 200 with ``ETAG`` then 304 to a matching
    ``If-None-Match``. GraphQL commands pop one scripted rollup each.
    """

    def __init__(self, payloads, *, graphql=(), parties=None, etag=ETAG):
        self.payloads = dict(payloads)
        self.graphql = list(graphql)
        self.etag = etag
        self.calls = []
        self._lock = threading.Lock()
        self._barrier = threading.Barrier(parties) if parties else None

    def __call__(self, command, text=""):
        self._wait()
        with self._lock:
            self.calls.append(list(command))
            answer = self.graphql.pop(0) if command[-1] == "graphql" else None
        if command[-1] == "graphql":
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(answer), stderr="")
        endpoint = command[-1]
        condition = next((command[index + 1] for index, arg in enumerate(command)
                          if arg == "-H" and index + 1 < len(command)
                          and command[index + 1].startswith("If-None-Match: ")), None)
        if condition == "If-None-Match: " + self.etag:
            return subprocess.CompletedProcess(
                command, 1, stdout=f"HTTP/2.0 304 Not Modified\netag: {self.etag}\n\n", stderr="")
        return subprocess.CompletedProcess(
            command, 0, stdout=f"HTTP/2.0 200 OK\netag: {self.etag}\n\n"
            + json.dumps(self.payloads[endpoint]), stderr="")

    def _wait(self):
        if self._barrier is not None:
            try:
                self._barrier.wait(timeout=30)
            except threading.BrokenBarrierError:
                pass


def run_readers(transport, cache_dir, scope, endpoint, *, count=READERS):
    """``count`` independent board readers share one cache dir and one scope."""
    def one(_index):
        reader = ConditionalBoardReader(transport, scope=scope, cache_dir=cache_dir)
        return reader, reader.get_json(endpoint)
    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(one, range(count)))


def totals(readers):
    return {key: sum(reader.stats[key] for reader, _payload in readers)
            for key in ("requests", "cache_hits", "cache_misses")}


class SharedReadsTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache = self.root / "cache"
        environment = patch.dict(os.environ, {
            "XDG_CACHE_HOME": str(self.cache),
            "OTTO_GH_CACHE": "1",
            "OTTO_BOARD_CACHE": "1",
        })
        environment.start()
        self.addCleanup(environment.stop)
        for name in ("GH_TOKEN", "GITHUB_TOKEN"):
            os.environ.pop(name, None)
        gh.STATS.update({"304": 0, "200": 0})


class BoardReaderHerdTests(SharedReadsTestCase):
    """Fifty workers on one board page: cold fetch count and warm revalidation."""

    def test_fifty_concurrent_cold_readers_each_fetch(self):
        transport = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE)}, parties=READERS)
        readers = run_readers(transport, self.cache / "cold", "scope-a", ISSUE_ENDPOINT)
        # The gap GH-2 closes: 50 simultaneous cold readers make 50 fetches.
        self.assertEqual(len(transport.calls), READERS)
        self.assertEqual(transport.endpoints(), [ISSUE_ENDPOINT] * READERS)
        self.assertEqual(totals(readers),
                         {"requests": READERS, "cache_hits": 0, "cache_misses": READERS})
        self.assertTrue(all(payload == _issue(ISSUE) for _reader, payload in readers))

    def test_fifty_concurrent_warm_readers_revalidate_but_do_not_redownload(self):
        cache = self.cache / "warm"
        seed = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE)})
        ConditionalBoardReader(seed, scope="scope-a", cache_dir=cache).get_json(ISSUE_ENDPOINT)
        transport = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE)}, parties=READERS)
        readers = run_readers(transport, cache, "scope-a", ISSUE_ENDPOINT)
        # Warm sharing avoids the body download but still sends 50 conditional GETs.
        self.assertEqual(len(transport.calls), READERS)
        self.assertTrue(all(etag == ETAG for _endpoint, etag in transport.calls))
        self.assertEqual(totals(readers),
                         {"requests": READERS, "cache_hits": READERS, "cache_misses": 0})

    def test_one_reader_memoizes_within_a_command(self):
        transport = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE)})
        reader = ConditionalBoardReader(transport, scope="scope-a", cache_dir=self.cache / "memo")
        for _ in range(READERS):
            reader.get_json(ISSUE_ENDPOINT)
        # The per-invocation memo already collapses repeats inside one command.
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(reader.stats, {"requests": 1, "cache_hits": 0, "cache_misses": 1})

    def test_separate_scopes_never_reuse_each_others_bodies(self):
        cache = self.cache / "scopes"
        seed = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE, body="owner-a")})
        ConditionalBoardReader(seed, scope="scope-a", cache_dir=cache).get_json(ISSUE_ENDPOINT)
        # A different scope is a cold read even though scope-a is warm.
        transport = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE, body="owner-b")},
                                      parties=READERS)
        readers = run_readers(transport, cache, "scope-b", ISSUE_ENDPOINT)
        self.assertEqual(len(transport.calls), READERS)
        self.assertTrue(all(etag is None for _endpoint, etag in transport.calls))
        self.assertEqual(totals(readers)["cache_hits"], 0)
        self.assertTrue(all(payload["body"] == "owner-b" for _reader, payload in readers))
        # Two scopes, two cache files; neither can serve the other.
        self.assertEqual(len(list(cache.glob("*.json"))), 2)

    def test_the_board_cache_key_is_partitioned_by_scope(self):
        reader_a = ConditionalBoardReader(lambda endpoint, etag: None, scope="ctx-a",
                                          cache_dir=self.cache)
        reader_b = ConditionalBoardReader(lambda endpoint, etag: None, scope="ctx-b",
                                          cache_dir=self.cache)
        self.assertNotEqual(reader_a._cache_path(ISSUE_ENDPOINT),
                            reader_b._cache_path(ISSUE_ENDPOINT))
        self.assertEqual(reader_a._cache_path(ISSUE_ENDPOINT),
                         reader_a._cache_path(ISSUE_ENDPOINT))


class PaginationTests(SharedReadsTestCase):
    """A multi-page board shares per exact page, cold and warm."""

    PAGES = {
        f"{ISSUE_ENDPOINT}/comments?per_page=100&page=1": [_comment(i) for i in range(1, 101)],
        f"{ISSUE_ENDPOINT}/comments?per_page=100&page=2": [_comment(i) for i in range(101, 201)],
        f"{ISSUE_ENDPOINT}/comments?per_page=100&page=3": [_comment(i) for i in range(201, 251)],
    }

    def _read_every_page(self, transport, cache):
        def one(_index):
            reader = ConditionalBoardReader(transport, scope="scope-a", cache_dir=cache)
            return reader, [reader.get_comments_page(REPOSITORY, ISSUE, page)
                            for page in (1, 2, 3)]
        with ThreadPoolExecutor(max_workers=READERS) as pool:
            return list(pool.map(one, range(READERS)))

    def test_pagination_shares_per_exact_page(self):
        cache = self.cache / "pages-cold"
        transport = CountingTransport(self.PAGES, parties=READERS)
        readers = self._read_every_page(transport, cache)
        # 50 readers x 3 pages = 150 fetches, but only 3 distinct endpoints.
        self.assertEqual(len(transport.calls), READERS * 3)
        self.assertEqual(sorted(set(transport.endpoints())), sorted(self.PAGES))
        self.assertEqual(len(list(cache.glob("*.json"))), 3)
        self.assertTrue(all(len(pages) == 3 for _reader, pages in readers))
        self.assertEqual([len(page) for page in readers[0][1]], [100, 100, 50])

    def test_warm_pagination_revalidates_every_page(self):
        cache = self.cache / "pages-warm"
        seed = CountingTransport(self.PAGES)
        reader = ConditionalBoardReader(seed, scope="scope-a", cache_dir=cache)
        for page in (1, 2, 3):
            reader.get_comments_page(REPOSITORY, ISSUE, page)
        transport = CountingTransport(self.PAGES, parties=READERS)
        readers = self._read_every_page(transport, cache)
        self.assertEqual(len(transport.calls), READERS * 3)
        self.assertTrue(all(etag == ETAG for _endpoint, etag in transport.calls))
        self.assertEqual(sum(reader.stats["cache_hits"] for reader, _pages in readers),
                         READERS * 3)


class DirectGhReadTests(SharedReadsTestCase):
    """``otto/gh.py read``: endpoint-only ETag cache, no credential scope."""

    ENDPOINT = "/repos/example/scratch/pulls/1"

    def test_fifty_concurrent_cold_readers_each_call_gh(self):
        run = FakeGhRun({self.ENDPOINT: {"number": 1}}, parties=READERS)
        with ThreadPoolExecutor(max_workers=READERS) as pool:
            results = list(pool.map(lambda _index: gh.read(self.ENDPOINT, run=run),
                                    range(READERS)))
        self.assertEqual(len(run.calls), READERS)
        self.assertTrue(all(result == {"number": 1} for result in results))
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (0, READERS))

    def test_fifty_concurrent_warm_readers_revalidate(self):
        gh.read(self.ENDPOINT, run=FakeGhRun({self.ENDPOINT: {"number": 1}}))
        run = FakeGhRun({self.ENDPOINT: {"number": 1}}, parties=READERS)
        with ThreadPoolExecutor(max_workers=READERS) as pool:
            list(pool.map(lambda _index: gh.read(self.ENDPOINT, run=run), range(READERS)))
        self.assertEqual(len(run.calls), READERS)
        self.assertTrue(all("If-None-Match" in " ".join(call) for call in run.calls))
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (READERS, 1))

    def test_the_gh_cache_is_endpoint_only_not_credential_scoped(self):
        run = FakeGhRun({self.ENDPOINT: {"number": 1}})
        with patch.dict(os.environ, {"GH_TOKEN": "token-a"}):
            gh.read(self.ENDPOINT, run=run)
        with patch.dict(os.environ, {"GH_TOKEN": "token-b"}):
            gh.read(self.ENDPOINT, run=run)  # revalidates token-a's entry
        self.assertEqual(len(run.calls), 2)
        self.assertIn("If-None-Match", " ".join(run.calls[1]))


class SearchTests(SharedReadsTestCase):
    """Search rides the REST cache per exact query, on its own rate-limit bucket."""

    QUERY_A = "/search/issues?q=repo%3Aexample%2Fscratch+is%3Aissue+board"
    QUERY_B = "/search/issues?q=repo%3Aexample%2Fscratch+is%3Aissue+task"

    def test_search_is_cached_per_exact_query(self):
        run = FakeGhRun({self.QUERY_A: {"items": [{"number": 1}]},
                         self.QUERY_B: {"items": [{"number": 2}]}})
        gh.read(self.QUERY_A, run=run)
        gh.read(self.QUERY_A, run=run)  # free conditional revalidation
        gh.read(self.QUERY_B, run=run)  # a distinct query is a distinct endpoint
        self.assertEqual(len(run.calls), 3)
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (1, 2))

    def test_fifty_concurrent_cold_search_readers_each_call_gh(self):
        run = FakeGhRun({self.QUERY_A: {"items": [{"number": 1}]}}, parties=READERS)
        with ThreadPoolExecutor(max_workers=READERS) as pool:
            list(pool.map(lambda _index: gh.read(self.QUERY_A, run=run), range(READERS)))
        self.assertEqual(len(run.calls), READERS)


class GraphQLTests(SharedReadsTestCase):
    """``otto/gh.py checks``: the rollup has no cache and never revalidates."""

    def test_fifty_concurrent_graphql_readers_each_post(self):
        run = FakeGhRun({}, graphql=[_rollup_response() for _ in range(READERS)],
                        parties=READERS)
        with ThreadPoolExecutor(max_workers=READERS) as pool:
            results = list(pool.map(lambda _index: gh.checks(REPOSITORY, 7, run=run),
                                    range(READERS)))
        self.assertEqual(len(run.calls), READERS)
        self.assertTrue(all(call[-1] == "graphql" for call in run.calls))
        self.assertTrue(all(result["state"] == "success" for result in results))
        # No REST cache file is written by the GraphQL path.
        self.assertEqual(list(gh.cache_dir().glob("*.json")) if gh.cache_dir().exists() else [], [])

    def test_repeating_a_rollup_is_never_free(self):
        run = FakeGhRun({}, graphql=[_rollup_response(), _rollup_response()])
        gh.checks(REPOSITORY, 7, run=run)
        gh.checks(REPOSITORY, 7, run=run)
        self.assertEqual(len(run.calls), 2)
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (0, 0))


class TokenScopeTests(SharedReadsTestCase):
    """The ``GH_TOKEN`` / ``GITHUB_TOKEN`` path and the scope it produces."""

    def test_scope_changes_with_the_token(self):
        with patch.dict(os.environ, {"GH_TOKEN": "token-a"}):
            first = boards.board_credential_scope()
        with patch.dict(os.environ, {"GH_TOKEN": "token-b"}):
            second = boards.board_credential_scope()
        self.assertTrue(first.startswith("ctx-"))
        self.assertNotEqual(first, second)

    def test_github_token_is_used_when_gh_token_is_absent(self):
        os.environ.pop("GH_TOKEN", None)
        with patch.dict(os.environ, {"GITHUB_TOKEN": "fallback"}):
            from_github = boards.board_credential_scope()
        os.environ.pop("GITHUB_TOKEN", None)
        with patch.dict(os.environ, {"GH_TOKEN": "fallback"}):
            from_gh = boards.board_credential_scope()
        self.assertEqual(from_github, from_gh)

    def test_missing_token_falls_back_to_gh_auth_token(self):
        os.environ.pop("GH_TOKEN", None)
        os.environ.pop("GITHUB_TOKEN", None)
        completed = subprocess.CompletedProcess([], 0, stdout="cli-token\n", stderr="")
        with patch.object(boards.subprocess, "run", return_value=completed):
            scope = boards.board_credential_scope()
        self.assertTrue(scope.startswith("ctx-"))

    def test_two_tokens_never_share_a_cached_body(self):
        cache = self.cache / "token-scopes"
        with patch.dict(os.environ, {"GH_TOKEN": "token-a"}):
            scope_a = boards.board_credential_scope()
        with patch.dict(os.environ, {"GH_TOKEN": "token-b"}):
            scope_b = boards.board_credential_scope()
        self.assertNotEqual(scope_a, scope_b)
        seed = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE, body="owner-a")})
        ConditionalBoardReader(seed, scope=scope_a, cache_dir=cache).get_json(ISSUE_ENDPOINT)
        transport = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE, body="owner-b")})
        reader = ConditionalBoardReader(transport, scope=scope_b, cache_dir=cache)
        self.assertEqual(reader.get_json(ISSUE_ENDPOINT)["body"], "owner-b")
        self.assertEqual(reader.stats["cache_hits"], 0)
        self.assertEqual(reader.stats["cache_misses"], 1)


if __name__ == "__main__":
    unittest.main()
