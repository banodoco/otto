"""GH-1 measures concurrent GitHub reads; GH-2 shares and routes them.

GH-1 (below) counts the upstream requests fifty independent readers make
against offline transports. GH-2 adds the layer that collapses them: one
coordinated reader behind ``ConditionalBoardReader``, signed invalidations
that order refreshes, and a receiver that wakes a logical message once per
account.

The GH-1 inventory that follows counts upstream requests separately from
body downloads. Each warm conditional GET can save a download while still
costing one request.

Otto
----

* ``otto/boards.py`` memoizes reads per invocation. The disk cache keys
  bodies by credential scope and exact endpoint, including the page.
  Independent readers still revalidate each cached body via the gh CLI.
* ``otto/gh.py`` keys its REST cache by ``(credential, endpoint)``. Each call
  revalidates; two tokens on one host never share an ETag or a cached body.
  Its GraphQL rollup sends a fresh POST and bypasses that cache.
* ``otto/effects.py`` uses direct HTTPS for authoritative writes and
  readback. These requests bypass both caches.

Astrid Dev at 18931474058ced5bf290249859b89d5d80b3e76b
-----------------------------------------------------

* ``scripts/boards.py`` sends reads through ``contribution_api.request``
  when GH_TOKEN is set or gh is absent. Otherwise ``api`` uses
  ``gh_cache.get`` or calls gh directly when caching is disabled.
  ``comments`` requests each page separately. ``search_boards`` uses
  the same adapter with a distinct search rate limit.
* ``scripts/gh_cache.py`` caches ETags and bodies by exact endpoint.
  Independent callers each send a conditional request on a warm read.
* ``scripts/otto_dev.py`` routes ordinary GETs without a payload through
  ``gh_cache`` when enabled and using the default Otto transport.
  ``_dev_reads_once`` and ``_dev_read_once`` share a Future for identical
  GETs within one command. ``_dev_concurrently`` uses up to eight threads
  per executor. The shared ``_DEV_SENDS`` semaphore permits up to 16
  concurrent sends in the process. ``_dev_job_log`` bypasses this cache.

In an offline exercise of the pinned Astrid code with fake transports,
50 simultaneous board readers sent 50 cold requests and 50 warm
revalidations. With GH_TOKEN set, 50 readers went directly to the HTTPS
adapter. In a single dashboard context, 50 identical GETs required just
one revalidation.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from otto import gh, shared_reads
from otto.packs.boards import boards
from otto.packs.boards.boards import FILTERED_BROADCAST, FILTERED_WRONG_RECIPIENT, BoardMessage, ConditionalBoardReader, DeliveryOutcome, FetchResult, format_message
from otto.shared_reads import (
    EventRejected, ReadKey, SharedBoardReceiver, SharedReadCoordinator, StaleRead,
    sign_event, verify_event,
)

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
            self._barrier.wait(timeout=30)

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
            self._barrier.wait(timeout=30)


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
        self.enterContext(patch.dict(gh.STATS, {"304": 0, "200": 0}))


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
    """``otto/gh.py read``: an ETag cache partitioned by credential."""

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

    def test_the_gh_cache_is_credential_scoped_across_tokens(self):
        run = FakeGhRun({self.ENDPOINT: {"number": 1}})
        with patch.dict(os.environ, {"GH_TOKEN": "token-a"}):
            self.assertEqual(gh.read(self.ENDPOINT, run=run), {"number": 1})
        with patch.dict(os.environ, {"GH_TOKEN": "token-b"}):
            self.assertEqual(gh.read(self.ENDPOINT, run=run), {"number": 1})
        self.assertEqual(len(run.calls), 2)
        # token-b is a different credential: it never sends token-a's validator
        # and never receives token-a's cached body, so its read is a cold 200.
        self.assertNotIn("If-None-Match", " ".join(run.calls[1]))
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (0, 2))
        # Two credentials, two partitions of the same endpoint.
        self.assertEqual(len(list(gh.cache_dir().glob("*.json"))), 2)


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


# --- GH-2: one shared reader, signed invalidations, deduplicated wakes ------

ACCOUNT = "ctx-shared"
BOARD_REPO = "example/board-repo"
BOARD_ISSUE = 1
BOARD_ISSUE_ENDPOINT = f"/repos/{BOARD_REPO}/issues/{BOARD_ISSUE}"
COMMENTS_PAGE = f"{BOARD_ISSUE_ENDPOINT}/comments?per_page=100&page=1"
EVENT_SECRET = "shared-reads-secret"
NATIVE_TIME = "2026-12-10T12:30:02Z"


def _board_message(message_id, *, run="run-1", to_role="manager", to_session="mgr-1",
                   message_type="REQUEST", body="Please act.\n", author="author",
                   from_session="auth-1"):
    return format_message(BoardMessage(run, message_id, author, to_role, message_type,
                                       None, body, from_session=from_session,
                                       to_session=to_session))


def _native(comment_id, message_id, *, author="author", **kwargs):
    return {"id": comment_id, "body": _board_message(message_id, author=author, **kwargs),
            "user": {"login": author}, "html_url": f"https://example.test/c/{comment_id}",
            "created_at": NATIVE_TIME, "updated_at": NATIVE_TIME}


class BoardTransport:
    """Board-shaped conditional GETs; ``version`` makes any change visible.

    A changed version is what a real ETag change looks like, so a reader with
    a warm cache revalidates and downloads again exactly once.
    """

    def __init__(self, comments=()):
        self.comments = list(comments)
        self.version = 1
        self.calls = []
        self._lock = threading.Lock()

    def add(self, *comments):
        self.comments.extend(comments)
        self.version += 1

    def touch(self):
        self.version += 1

    def __call__(self, endpoint, etag):
        with self._lock:
            self.calls.append((endpoint, etag))
        current = f'"{self.version}"'
        if etag is not None and etag == current:
            return FetchResult(304, current, None)
        return FetchResult(200, current, self._payload(endpoint))

    def endpoints(self):
        return [endpoint for endpoint, _etag in self.calls]

    def _payload(self, endpoint):
        if re.fullmatch(re.escape(BOARD_ISSUE_ENDPOINT), endpoint):
            return {"number": BOARD_ISSUE, "comments": len(self.comments), "body": "board"}
        match = re.fullmatch(
            re.escape(f"{BOARD_ISSUE_ENDPOINT}/comments") + r"\?per_page=\d+&page=(\d+)",
            endpoint)
        if match:
            page = int(match.group(1))
            return [dict(item) for item in self.comments[(page - 1) * 100:page * 100]]
        raise AssertionError(f"unexpected endpoint {endpoint}")


class WakeAdapter:
    """Records one turn per admitted identity; the receiver admits one at a time."""

    def __init__(self, *, outcome=None):
        self.calls = []
        self.delivered = []
        self._outcome = outcome

    def deliver_one(self, comment):
        self.calls.append(comment.logical_id)
        if self._outcome is not None:
            return self._outcome
        self.delivered.append(comment.logical_id)
        return DeliveryOutcome("woken", receipt=f"turn-{len(self.delivered)}")


class SharedReadTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "cache"

    def reader(self, transport, coordinator, *, scope=ACCOUNT, cache_dir=None):
        return ConditionalBoardReader(transport, scope=scope,
                                      cache_dir=cache_dir or self.cache,
                                      coordinator=coordinator)


class SharedReadCoalescingTests(SharedReadTestCase):
    """Throttle and coalesce equal reads: N equal requests, one cold fetch."""

    def test_fifty_equal_requests_join_one_in_flight_fetch(self):
        coordinator = SharedReadCoordinator()
        release = threading.Event()
        started = threading.Event()
        fetched = []

        def fetch(generation):
            fetched.append(generation)
            started.set()
            release.wait(timeout=30)
            return _issue(ISSUE)

        def one(_index):
            return coordinator.read(ACCOUNT, ISSUE_ENDPOINT, fetch)

        with ThreadPoolExecutor(max_workers=READERS) as pool:
            futures = [pool.submit(one, index) for index in range(READERS)]
            # The single owner blocks in fetch until every other caller has
            # joined it, so this is one cold fetch, not a raced cache write.
            self.assertTrue(started.wait(timeout=30))
            deadline = time.monotonic() + 30
            while coordinator.coalesced < READERS - 1 and time.monotonic() < deadline:
                time.sleep(0.001)
            release.set()
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual(fetched, [0])
        self.assertEqual(coordinator.fetches, 1)
        self.assertEqual(coordinator.coalesced, READERS - 1)
        self.assertTrue(all(payload == _issue(ISSUE) for payload in results))

    def test_fifty_readers_on_one_coordinator_make_one_cold_fetch(self):
        coordinator = SharedReadCoordinator()
        transport = CountingTransport({ISSUE_ENDPOINT: _issue(ISSUE)})

        def one(_index):
            reader = self.reader(transport, coordinator, cache_dir=self.cache / "herd")
            return reader.get_json(ISSUE_ENDPOINT)

        with ThreadPoolExecutor(max_workers=READERS) as pool:
            payloads = list(pool.map(one, range(READERS)))
        self.assertEqual(transport.calls, [(ISSUE_ENDPOINT, None)])
        self.assertEqual(coordinator.fetches, 1)
        self.assertTrue(all(payload == _issue(ISSUE) for payload in payloads))

    def test_distinct_scopes_pages_and_representations_are_never_shared(self):
        coordinator = SharedReadCoordinator()
        transport = BoardTransport([_comment(1)])
        first = self.reader(transport, coordinator, scope="ctx-a", cache_dir=self.cache / "a")
        second = self.reader(transport, coordinator, scope="ctx-b", cache_dir=self.cache / "b")
        first.get_json(BOARD_ISSUE_ENDPOINT)
        second.get_json(BOARD_ISSUE_ENDPOINT)  # another scope is another read
        first.get_json(COMMENTS_PAGE)
        first.get_json(COMMENTS_PAGE)  # the same page again is free
        self.assertEqual(transport.endpoints(),
                         [BOARD_ISSUE_ENDPOINT, BOARD_ISSUE_ENDPOINT, COMMENTS_PAGE])
        key = ReadKey("ctx-a", BOARD_ISSUE_ENDPOINT)
        self.assertNotEqual(key, ReadKey("ctx-b", BOARD_ISSUE_ENDPOINT))
        self.assertNotEqual(key, ReadKey("ctx-a", COMMENTS_PAGE))
        self.assertNotEqual(key, ReadKey("ctx-a", BOARD_ISSUE_ENDPOINT, "application/json"))
        with self.assertRaises(boards.BoardReadError):
            ReadKey("", BOARD_ISSUE_ENDPOINT)


class InvalidationOrderingTests(SharedReadTestCase):
    """Order refreshes against invalidation; reject an older response."""

    def test_an_older_response_after_invalidation_is_rejected(self):
        coordinator = SharedReadCoordinator()
        release = threading.Event()
        started = threading.Event()
        outcome = {}

        def stale_fetch(_generation):
            started.set()
            release.wait(timeout=30)
            return {"body": "old"}

        def read_before_the_invalidation():
            try:
                outcome["value"] = coordinator.read(ACCOUNT, ISSUE_ENDPOINT, stale_fetch)
            except BaseException as exc:  # the rejection is the point
                outcome["error"] = exc

        thread = threading.Thread(target=read_before_the_invalidation)
        thread.start()
        self.assertTrue(started.wait(timeout=30))
        self.assertEqual(coordinator.invalidate(ACCOUNT, ISSUE_ENDPOINT), 1)
        self.assertEqual(coordinator.read(ACCOUNT, ISSUE_ENDPOINT,
                                          lambda _generation: {"body": "new"}),
                         {"body": "new"})
        release.set()
        thread.join(timeout=30)
        self.assertIsInstance(outcome.get("error"), StaleRead)
        self.assertNotIn("value", outcome)  # the older response was never served
        # The current generation is served from the shared value; no new fetch.
        self.assertEqual(coordinator.read(ACCOUNT, ISSUE_ENDPOINT,
                                          lambda _generation: {"body": "extra"}),
                         {"body": "new"})
        self.assertEqual(coordinator.fetches, 2)

    def test_invalidation_forces_a_fresh_conditional_get(self):
        coordinator = SharedReadCoordinator()
        transport = BoardTransport([_comment(1)])
        reader = self.reader(transport, coordinator)
        reader.get_json(COMMENTS_PAGE)
        self.assertEqual(reader.invalidate_endpoint(COMMENTS_PAGE), 1)
        reader.get_json(COMMENTS_PAGE)
        self.assertEqual(transport.endpoints(), [COMMENTS_PAGE, COMMENTS_PAGE])
        self.assertIsNotNone(transport.calls[1][1])  # revalidated, not blind
        self.assertEqual(coordinator.invalidations, 1)
        self.assertEqual(coordinator.fetches, 2)


class CrossReaderInvalidationTests(SharedReadTestCase):
    """An invalidation or sweep reaches every reader sharing the coordinator.

    Two long-lived readers on one account share one coordinator (the receiver
    model: one shared read, many sessions). When one reader sees a signed
    invalidation, or a receiver runs its staggered sweep, the other must not
    keep serving a page the coordinator has already dropped -- clearing only
    the caller's own memo would leave a sibling on a stale page.
    """

    def _pair(self, transport):
        coordinator = SharedReadCoordinator()
        cache = self.cache / "pair"
        first = self.reader(transport, coordinator, cache_dir=cache)
        second = self.reader(transport, coordinator, cache_dir=cache)
        return coordinator, first, second

    def test_a_signed_invalidation_reaches_every_reader(self):
        transport = BoardTransport([_comment(1)])
        coordinator, first, second = self._pair(transport)
        self.assertEqual(len(first.get_json(COMMENTS_PAGE)), 1)
        self.assertEqual(len(second.get_json(COMMENTS_PAGE)), 1)
        # one shared observation so far: the second reader cost no request
        self.assertEqual(transport.endpoints(), [COMMENTS_PAGE])

        transport.add(_comment(2))                 # the board changed
        first.invalidate_endpoint(COMMENTS_PAGE)   # a signed event names it
        # the second reader never cleared its own memo, yet must observe it
        self.assertEqual(len(second.get_json(COMMENTS_PAGE)), 2)
        self.assertEqual(transport.endpoints(), [COMMENTS_PAGE, COMMENTS_PAGE])
        self.assertEqual(coordinator.fetches, 2)

    def test_a_receiver_sweep_reaches_a_sibling_reader(self):
        coordinator = SharedReadCoordinator()
        transport = BoardTransport([_comment(1)])
        cache = self.cache / "sweep"
        reader = self.reader(transport, coordinator, cache_dir=cache)
        receiver = SharedBoardReceiver(reader, account=ACCOUNT, repository=BOARD_REPO,
                                       root_issue=BOARD_ISSUE, run="run-1")
        receiver.bind("mgr-1", role="manager")
        sibling = self.reader(transport, coordinator, cache_dir=cache)
        self.assertEqual(len(sibling.get_json(COMMENTS_PAGE)), 1)

        transport.add(_comment(2))   # a change whose event never arrived
        receiver.reconcile()         # the staggered sweep
        self.assertEqual(len(sibling.get_json(COMMENTS_PAGE)), 2)
        self.assertEqual(coordinator.sweeps, 1)
        self.assertEqual(coordinator.fetches, 2)


class SignedEventTests(SharedReadTestCase):
    """A signed event invalidates exactly its read; a forgery is refused."""

    def setUp(self):
        super().setUp()
        self.transport = BoardTransport([_native(1, "m-1")])
        self.coordinator = SharedReadCoordinator()
        self.reader = self.reader(self.transport, self.coordinator)
        self.receiver = SharedBoardReceiver(
            self.reader, account=ACCOUNT, repository=BOARD_REPO, root_issue=BOARD_ISSUE,
            run="run-1", secret=EVENT_SECRET, trusted_senders={"session-a"})

    def envelope(self, **overrides):
        fields = {"account": ACCOUNT, "endpoint": COMMENTS_PAGE, "sender": "session-a",
                  "delivery_id": "d-1", "generation": 1}
        fields.update(overrides)
        return sign_event(EVENT_SECRET, **fields)

    def test_a_signed_event_verifies_and_round_trips(self):
        event = verify_event(self.envelope(), secret=EVENT_SECRET,
                             trusted_senders={"session-a"})
        self.assertEqual((event.account, event.endpoint, event.sender, event.generation),
                         (ACCOUNT, COMMENTS_PAGE, "session-a", 1))
        self.assertEqual(shared_reads.REPRESENTATION, event.representation)

    def test_a_forged_sender_is_rejected(self):
        forged = self.envelope()
        forged["signature"] = sign_event("not-the-secret", account=ACCOUNT,
                                         endpoint=COMMENTS_PAGE, sender="session-a",
                                         delivery_id="d-1", generation=1)["signature"]
        with self.assertRaisesRegex(EventRejected, "forged or tampered"):
            self.receiver.consume(forged)
        self.assertEqual(self.receiver.events, [])
        self.assertEqual(len(self.receiver.refused), 1)
        self.assertEqual(self.coordinator.generation(ACCOUNT, COMMENTS_PAGE), 0)

    def test_a_tampered_envelope_is_rejected(self):
        tampered = self.envelope()
        tampered["endpoint"] = f"/repos/other/repo/issues/{BOARD_ISSUE}/comments"
        with self.assertRaisesRegex(EventRejected, "forged or tampered"):
            self.receiver.consume(tampered)
        self.assertEqual(self.receiver.events, [])

    def test_a_valid_signature_from_an_untrusted_sender_is_rejected(self):
        envelope = self.envelope(sender="stranger")
        with self.assertRaisesRegex(EventRejected, "not trusted"):
            self.receiver.consume(envelope)
        self.assertEqual(self.coordinator.invalidations, 0)

    def test_a_verified_event_invalidates_exactly_its_read(self):
        self.reader.get_json(COMMENTS_PAGE)
        event = self.receiver.consume(self.envelope())
        self.assertEqual(event.delivery_id, "d-1")
        self.reader.get_json(COMMENTS_PAGE)
        self.assertEqual(self.transport.endpoints(), [COMMENTS_PAGE, COMMENTS_PAGE])
        self.assertEqual(self.coordinator.generation(ACCOUNT, BOARD_ISSUE_ENDPOINT), 0)

    def test_a_replayed_event_invalidates_once(self):
        envelope = self.envelope()
        self.receiver.consume(envelope)
        self.receiver.consume(envelope)  # a replay changes nothing
        self.assertEqual(len(self.receiver.events), 1)
        self.assertEqual(self.coordinator.invalidations, 1)

    def test_an_event_for_another_account_is_rejected(self):
        with self.assertRaisesRegex(EventRejected, "is for account"):
            self.receiver.consume(self.envelope(account="ctx-other"))
        self.assertEqual(self.coordinator.invalidations, 0)

    def test_a_forged_event_never_invalidates_or_wakes(self):
        self.receiver.bind("mgr-1", role="manager")
        forged = self.envelope()
        forged["signature"] = "0" * 64
        with self.assertRaises(EventRejected):
            self.receiver.consume(forged)
        adapter = WakeAdapter()
        self.assertEqual(self.receiver.poll("mgr-1", adapter=adapter).turns, 1)
        self.assertEqual(self.coordinator.invalidations, 0)


class WakeRoutingTests(SharedReadTestCase):
    """One account, one shared read, one wake per logical message."""

    def setUp(self):
        super().setUp()
        self.transport = BoardTransport()
        self.coordinator = SharedReadCoordinator()
        self.reader = self.reader(self.transport, self.coordinator)
        self.receiver = SharedBoardReceiver(
            self.reader, account=ACCOUNT, repository=BOARD_REPO, root_issue=BOARD_ISSUE,
            run="run-1", secret=EVENT_SECRET)

    def states(self, session="mgr-1"):
        return [entry.state for entry in self.receiver.binding(session).journal]

    def test_a_trusted_request_wakes_once_and_advances_the_cursor(self):
        self.transport.add(_native(1, "m-1"))
        self.receiver.bind("mgr-1", role="manager")
        adapter = WakeAdapter()
        first = self.receiver.poll("mgr-1", adapter=adapter)
        self.assertEqual((first.turns, adapter.delivered), (1, ["m-1"]))
        self.assertEqual(first.scan, {BOARD_ISSUE: 1})
        self.assertEqual(self.states(), ["woken"])
        second = self.receiver.poll("mgr-1", adapter=adapter)
        self.assertEqual((second.turns, adapter.calls, adapter.delivered), (0, ["m-1"], ["m-1"]))
        self.assertEqual(second.scan, {BOARD_ISSUE: 1})  # the cursor never goes backward

    def test_wrong_recipient_costs_no_turn(self):
        self.transport.add(_native(1, "m-other", to_role="lead"))
        self.receiver.bind("mgr-1", role="manager")
        adapter = WakeAdapter()
        result = self.receiver.poll("mgr-1", adapter=adapter)
        self.assertEqual((result.turns, adapter.calls), (0, []))
        self.assertEqual(self.receiver.binding("mgr-1").journal[0].classification,
                         FILTERED_WRONG_RECIPIENT)

    def test_a_stale_holder_costs_no_turn_and_never_moves_the_cursor(self):
        self.transport.add(_native(1, "m-1"))
        self.receiver.bind("mgr-1", role="manager")
        adapter = WakeAdapter()
        self.assertEqual(self.receiver.poll("mgr-1", adapter=adapter).turns, 1)
        self.assertEqual(self.receiver.handover("mgr-1"), 2)
        self.transport.add(_native(2, "m-2"))
        stale = self.receiver.poll("mgr-1", adapter=adapter)
        self.assertTrue(stale.stale)
        self.assertEqual((stale.turns, adapter.calls), (0, ["m-1"]))
        self.assertEqual(stale.scan, {BOARD_ISSUE: 1})  # the successor owns the envelope
        self.assertIn("generation 1 is stale", stale.reason)

    def test_a_successor_binding_does_not_rewake_the_old_envelope(self):
        self.transport.add(_native(1, "m-1"))
        self.receiver.bind("mgr-1", role="manager")
        self.assertEqual(self.receiver.poll("mgr-1", adapter=WakeAdapter()).turns, 1)
        self.assertEqual(self.receiver.handover("mgr-1"), 2)
        self.receiver.bind("mgr-1", role="manager")
        successor = WakeAdapter()
        result = self.receiver.poll("mgr-1", adapter=successor)
        self.assertEqual((result.turns, successor.calls), (0, []))
        self.assertEqual(self.states(), ["duplicate"])

    def test_a_duplicate_costs_no_extra_turn(self):
        self.transport.add(_native(1, "m-1"), _native(2, "m-1"))
        self.receiver.bind("mgr-1", role="manager")
        adapter = WakeAdapter()
        result = self.receiver.poll("mgr-1", adapter=adapter)
        self.assertEqual((result.turns, adapter.delivered), (1, ["m-1"]))
        self.assertEqual(self.states(), ["woken", "duplicate"])

    def test_a_status_and_its_replay_never_wake(self):
        self.transport.add(_native(1, "m-s", message_type="STATUS"),
                           _native(2, "m-s", message_type="STATUS"))
        self.receiver.bind("mgr-1", role="manager")
        adapter = WakeAdapter()
        result = self.receiver.poll("mgr-1", adapter=adapter)
        self.assertEqual((result.turns, adapter.calls), (0, []))
        self.assertEqual(self.states(), ["informational", "duplicate"])

    def test_a_broad_subscription_consumes_a_status_and_replay_without_waking(self):
        self.transport.add(_native(1, "m-s", to_role="all", to_session="all",
                                   message_type="STATUS"),
                           _native(2, "m-s", to_role="all", to_session="all",
                                   message_type="STATUS"))
        self.receiver.bind("broad", role="all")
        adapter = WakeAdapter()
        result = self.receiver.poll("broad", adapter=adapter)
        self.assertEqual((result.turns, adapter.calls), (0, []))
        self.assertEqual([entry.classification for entry
                          in self.receiver.binding("broad").journal],
                         [FILTERED_BROADCAST, FILTERED_BROADCAST])
        self.assertEqual(result.scan, {BOARD_ISSUE: 2})  # consumed, not woken

    def test_a_missed_delivery_is_reconciled_by_a_sweep(self):
        self.transport.add(_native(1, "m-1"))
        self.receiver.bind("mgr-1", role="manager")
        adapter = WakeAdapter()
        self.assertEqual(self.receiver.poll("mgr-1", adapter=adapter).turns, 1)
        self.transport.add(_native(2, "m-2"))  # the event announcing this is dropped
        self.assertEqual(self.receiver.reconcile(), 1)
        result = self.receiver.poll("mgr-1", adapter=adapter)
        self.assertEqual((result.turns, adapter.delivered), (1, ["m-1", "m-2"]))
        self.assertEqual(result.scan, {BOARD_ISSUE: 2})
        # The drop cost one revalidation, not a resend of what was already woken.
        self.assertEqual(self.receiver.poll("mgr-1", adapter=adapter).turns, 0)

    def test_a_lost_receipt_is_reconciled_without_a_resend(self):
        self.transport.add(_native(1, "m-1"))
        self.receiver.bind("mgr-1", role="manager")
        lost = WakeAdapter(outcome=DeliveryOutcome("unknown", reason="lost ack"))
        first = self.receiver.poll("mgr-1", adapter=lost)
        self.assertEqual(first.turns, 0)
        self.assertEqual([entry.state for entry in first.watch.pending], ["unknown"])

        class Reconciling(WakeAdapter):
            def __init__(self):
                super().__init__()
                self.reconciled = []

            def deliver_one(self, comment):
                raise AssertionError("a journalled message must never be resent")

            def reconcile(self, entry):
                self.reconciled.append(entry.logical_id)
                return DeliveryOutcome("woken", receipt="reconciled-1")

        reconciling = Reconciling()
        second = self.receiver.poll("mgr-1", adapter=reconciling)
        self.assertEqual((second.turns, reconciling.reconciled), (1, ["m-1"]))
        self.assertEqual(self.states(), ["woken"])

    def test_a_request_for_a_sibling_session_wakes_exactly_once(self):
        self.transport.add(_native(1, "m-1", to_session="mgr-2"))
        self.receiver.bind("mgr-1", role="manager")
        self.receiver.bind("mgr-2", role="manager")
        wrong, right = WakeAdapter(), WakeAdapter()
        self.assertEqual(self.receiver.poll("mgr-1", adapter=wrong).turns, 0)
        self.assertEqual(self.receiver.poll("mgr-2", adapter=right).turns, 1)
        self.assertEqual(right.delivered, ["m-1"])
        calls = list(self.transport.calls)
        # Both sessions shared one fetch of the board; a re-poll wakes nobody.
        self.assertEqual(self.receiver.poll("mgr-2", adapter=right).turns, 0)
        self.assertEqual(self.receiver.poll("mgr-1", adapter=wrong).turns, 0)
        self.assertEqual(self.transport.calls, calls)

    def test_fifty_sessions_on_one_account_still_make_one_cold_fetch(self):
        self.transport.add(_native(1, "m-1"))
        sessions = [f"mgr-{index}" for index in range(1, READERS + 1)]
        for session in sessions:
            self.receiver.bind(session, role="manager")
        adapters = {session: WakeAdapter() for session in sessions}
        results = {session: self.receiver.poll(session, adapter=adapters[session])
                   for session in sessions}
        # One issue read and one comments page, shared by all fifty sessions.
        self.assertEqual(sorted(set(self.transport.endpoints())),
                         sorted({BOARD_ISSUE_ENDPOINT, COMMENTS_PAGE}))
        self.assertEqual(len(self.transport.calls), 2)
        self.assertEqual(sum(result.turns for result in results.values()), 1)
        self.assertEqual(adapters["mgr-1"].delivered, ["m-1"])
        self.assertTrue(all(adapters[session].delivered == []
                            for session in sessions if session != "mgr-1"))


if __name__ == "__main__":
    unittest.main()
