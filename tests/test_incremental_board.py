"""Offline PRP-5 proof through gh.read and the real board walk."""
from datetime import datetime, timezone
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from otto import gh
from otto.core.board_reader import BoardReadError
from otto.pulse_events import IncrementalBoardReader
from otto.shared_reads import AuthorizedPages, PageAccess, UpstreamPage, sign_event


def at(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def comment(number, updated=1000):
    return {"id": number, "body": "ordinary " + str(number),
            "user": {"login": "author"}, "created_at": at(1000),
            "updated_at": at(updated)}


class IncrementalBoardTests(unittest.TestCase):
    def setUp(self):
        self.now = 1100
        self.rows = [comment(i) for i in range(1, 202)]
        self.grant = PageAccess("alice", "team", "rev1", "app1", 100000)
        self.calls = []
        self.hole = False
        self.on_fetch = None

        def run(command):
            endpoint = command[-1]
            self.calls.append(endpoint)
            parts = urlsplit(endpoint)
            query = parse_qs(parts.query)
            if parts.path.endswith("/comments"):
                found = list(self.rows)
                if "since" in query:
                    since = query["since"][0]
                    found = [row for row in found if row["updated_at"] >= since]
                page = int(query["page"][0])
                found = found[(page - 1) * 100:page * 100]
                if self.hole and page == 2:
                    found = []
                body = found
            else:
                body = {"number": 7, "body": "", "comments": len(self.rows)}
            return SimpleNamespace(returncode=0, stdout="HTTP/1.1 200 OK\\r\\n\\r\\n" + json.dumps(body))

        def fetch(endpoint, media, owner):
            value = gh.read(endpoint, run=run)
            if self.on_fetch:
                self.on_fetch(endpoint)
            return UpstreamPage(200, True, self.now, value)

        self.patcher = patch("otto.gh.enabled", return_value=False)
        self.patcher.start()
        self.pages = AuthorizedPages(authorize=lambda *args: self.grant, fetch=fetch,
                                     clock=lambda: self.now)
        self.reader = IncrementalBoardReader(self.pages, clock=lambda: self.now)

    def tearDown(self):
        self.reader.clear()
        self.patcher.stop()

    def read(self):
        return self.reader.read(repository="example/work", root_issue=7,
                                run="run", recipient_role="worker")

    def test_grant_bound_github_adapter_drives_full_then_delta_walk(self):
        from otto.shared_reads import SharedReadCoordinator
        def transport(grant, command, *, timeout):
            self.assertEqual(grant, self.grant)
            self.assertGreater(timeout, 0)
            endpoint = command[-1]
            self.calls.append(endpoint)
            if "/comments?" in endpoint:
                payload = [] if "since=" in endpoint else [comment(7)]
            else:
                payload = {"number": 7, "body": "", "comments": 1}
            return SimpleNamespace(returncode=0, stdout=(
                "HTTP/2 200 OK\nContent-Type: application/json\n\n" + json.dumps(payload)))

        reader = gh.ObservationReader(authorize=lambda *args: self.grant, run=transport,
                                      coordinator=SharedReadCoordinator(), clock=lambda: self.now)
        self.reader = IncrementalBoardReader(reader.pages, clock=lambda: self.now)
        self.assertEqual([m.comment_id for m in self.read().messages], [7])
        self.now += 61
        self.assertEqual([m.comment_id for m in self.read().messages], [7])
        self.assertTrue(any("since=" in endpoint for endpoint in self.calls))
        self.grant = None
        with self.assertRaises(BoardReadError):
            self.read()

    def test_overlap_tail_edit_late_arrival_and_timed_sweep(self):
        first = self.read()
        self.assertEqual(len(first.messages), 201)
        first_count = len(self.calls)
        # Same timestamp on the overlap boundary and an edit in the last page.
        self.now = 1161
        self.rows[-1] = {**self.rows[-1], "body": "edited", "updated_at": at(1100)}
        self.rows.append(comment(202, 1100))
        second = self.read()
        self.assertEqual(len(second.messages), 202)
        self.assertEqual(second.messages[-2].body, "edited")
        incremental = self.calls[first_count:]
        self.assertTrue(any("since=" in path for path in incremental))
        self.assertFalse(any("since=" not in path and "comments?" in path
                             for path in incremental))
        # No hint: periodic reconciliation catches a deletion.
        self.rows.pop(0)
        self.now = 2000
        third = self.read()
        self.assertEqual([x.comment_id for x in third.messages], list(range(2, 203)))
        self.assertTrue(any("since=" not in path and "comments?" in path
                            for path in self.calls[first_count:]))

    def test_hole_and_revoked_access_never_advance(self):
        self.read()
        self.reader.clear()
        self.hole = True
        with self.assertRaises(BoardReadError):
            self.read()
        self.assertIsNone(self.reader._snapshot)
        self.hole = False
        self.read()
        self.grant = None
        with self.assertRaises(BoardReadError):
            self.read()
        self.assertIsNone(self.reader._snapshot)

    def test_invalidation_rebuilds_and_stale_during_fetch_fails_closed(self):
        self.read()
        count = len(self.calls)
        endpoint = "/repos/example/work/issues/7/comments?per_page=100&page=3"
        self.pages.coordinator.invalidate(self.grant.partition(), endpoint)
        self.now += 1
        self.read()
        self.assertTrue(any(endpoint == path for path in self.calls[count:]))
        self.reader.clear()
        def invalidate(path):
            self.pages.coordinator.invalidate(self.grant.partition(), path)
        self.on_fetch = invalidate
        with self.assertRaises(BoardReadError):
            self.read()
        self.assertIsNone(self.reader._snapshot)

    def test_same_page_followers_share_the_real_walk(self):
        started = threading.Event()
        release = threading.Event()
        def block_first(path):
            if path.endswith("/issues/7") and not started.is_set():
                started.set()
                if not release.wait(5):
                    raise RuntimeError("leader was not released")
        self.on_fetch = block_first
        follower = IncrementalBoardReader(self.pages, clock=lambda: self.now)
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                leader_result = pool.submit(self.read)
                self.assertTrue(started.wait(3))
                follower_result = pool.submit(
                    follower.read, repository="example/work", root_issue=7,
                    run="run", recipient_role="worker")
                deadline = time.monotonic() + 3
                while self.pages.coordinator.coalesced == 0 and time.monotonic() < deadline:
                    threading.Event().wait(0.01)
                self.assertGreater(self.pages.coordinator.coalesced, 0)
                release.set()
                self.assertEqual(len(leader_result.result(timeout=3).messages), 201)
                self.assertEqual(len(follower_result.result(timeout=3).messages), 201)
                self.assertEqual(self.calls.count("/repos/example/work/issues/7"), 1)
        finally:
            release.set()
            follower.clear()

    def test_signed_hints_and_duplicate_force_full_walk(self):
        self.read()
        endpoint = "/repos/example/work/issues/7/comments?per_page=100&page=3"
        event = sign_event("secret", account=self.grant.partition(), endpoint=endpoint,
                           sender="broker", delivery_id="delivery", generation=1)
        self.reader.consume(event, secret="secret", trusted_senders={"broker"})
        self.reader.consume(event, secret="secret", trusted_senders={"broker"})
        self.assertIsNone(self.reader._snapshot)
        count = len(self.calls)
        self.read()
        self.assertIn(endpoint, self.calls[count:])

    def test_new_reader_and_scope_change_rebuild(self):
        self.read()
        self.grant = PageAccess("alice", "other", "rev2", "app1", 100000)
        with self.assertRaises(BoardReadError):
            self.read()
        self.assertIsNone(self.reader._snapshot)
        self.read()
        self.reader.clear()
        self.assertEqual(len(self.read().messages), 201)


if __name__ == "__main__":
    unittest.main()
