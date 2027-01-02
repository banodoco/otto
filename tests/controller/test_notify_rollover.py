"""The GitHub alert inbox rolls to one successor issue before the 2,500-comment cap.

Hermetic: a fake ``gh`` over an in-memory GitHub (issues, comments, the cap) and a
temporary state directory. No network and no sleep.
"""

from __future__ import annotations

import importlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def _load_notify():
    """``deploy/aws/controller/notify.py`` under the private package name the sibling suites use."""
    name = "otto_controller_adapters"
    package = sys.modules.get(name)
    if package is None:
        package = types.ModuleType(name)
        package.__path__ = [str(_REPO_ROOT / "deploy" / "aws" / "controller")]
        sys.modules[name] = package
    return importlib.import_module(f"{name}.notify")


notify = _load_notify()
REPO = "o/r"


class FakeGitHub:
    """Just enough of ``gh`` over one private repository, including the comment cap."""

    def __init__(self, genesis_comments: int = 0):
        self.lock = threading.Lock()
        self.issues = {1: {"title": "Otto controller alerts", "body": "", "comments": []}}
        self.issues[1]["comments"] = [f"filler {i}" for i in range(genesis_comments)]
        self.created: list[int] = []
        self.lose_create_reply = False
        self.lose_post_reply_once = False
        self.hide_comment_counts = False
        self.stale_count: int | None = None
        self.limit_message = "HTTP 422: Validation Failed (https://api.github.com/repos/o/r/issues/1/comments)"
        self.post_attempts: list[int] = []
        self.facts_barrier: threading.Barrier | None = None

    def runner(self, argv, **kw):
        argv = list(argv)
        ok = lambda out="": subprocess.CompletedProcess(argv, 0, out, "")  # noqa: E731
        if argv[1] == "api":
            path = argv[2]
            if path == f"repos/{REPO}":
                return ok("true\n")
            if path.startswith(f"repos/{REPO}/issues?"):
                with self.lock:
                    rows = [{"number": n, "body": i["body"]} for n, i in sorted(self.issues.items(), reverse=True)]
                return ok("".join(json.dumps(r) + "\n" for r in rows))
            if path == f"repos/{REPO}/issues":
                fields = dict(a.split("=", 1) for a in argv if a.startswith(("title=", "body=")))
                with self.lock:
                    number = max(self.issues) + 1
                    self.issues[number] = {"title": fields["title"], "body": fields["body"], "comments": []}
                    self.created.append(number)
                    lost = self.lose_create_reply
                    self.lose_create_reply = False
                if lost:
                    raise subprocess.TimeoutExpired(argv, 1)
                return ok(f"{number}\n")
            number = int(path.split("/")[4])
            if path.endswith("/comments"):
                with self.lock:
                    rows = [{"id": n, "html_url": f"https://github.com/{REPO}/issues/{number}#issuecomment-{n}",
                             "body": body} for n, body in enumerate(self.issues[number]["comments"])]
                return ok("".join(json.dumps(r) + "\n" for r in rows))
            if self.hide_comment_counts:
                return subprocess.CompletedProcess(argv, 1, "", "boom")
            if self.facts_barrier is not None:
                self.facts_barrier.wait(timeout=10)
            with self.lock:
                issue = self.issues[number]
                count = len(issue["comments"]) if self.stale_count is None else self.stale_count
                return ok(json.dumps({"comments": count, "title": issue["title"]}))
        if argv[1:3] == ["issue", "comment"]:
            number = int(argv[3])
            with self.lock:
                self.post_attempts.append(number)
                comments = self.issues[number]["comments"]
                if len(comments) >= notify.GITHUB_COMMENT_CAP:
                    return subprocess.CompletedProcess(argv, 1, "", self.limit_message)
                comments.append(kw.get("input") or "")
                url = f"https://github.com/{REPO}/issues/{number}#issuecomment-{len(comments) - 1}\n"
                if self.lose_post_reply_once:
                    self.lose_post_reply_once = False
                    raise subprocess.TimeoutExpired(argv, 1)
            return ok(url)
        raise AssertionError(f"unexpected gh call {argv}")

    def alert_copies(self, key: str) -> list[int]:
        """Every issue number that holds a comment for alert ``key`` (one entry per copy)."""
        marker = f"key:{key} -->"
        return [n for n, i in self.issues.items() for c in i["comments"] if marker in c]

    def links_on(self, number: int) -> int:
        return sum(1 for c in self.issues[number]["comments"] if f"{notify.MACHINE_MARKER}-link" in c)


def alert(key: str) -> dict:
    return {"key": key, "kind": "k", "source": "s", "title": "t", "body": "b", "severity": "warn",
            "source_url": ""}


class RolloverCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def transport(self, hub: FakeGitHub) -> notify.GithubTransport:
        return notify.GithubTransport(REPO, 1, runner=hub.runner, state_dir=self.dir)


class RolloverTests(RolloverCase):
    def test_below_the_threshold_it_posts_to_the_configured_issue_and_creates_nothing(self):
        hub = FakeGitHub(notify.ROLLOVER_COMMENTS - 1)
        transport = self.transport(hub)
        self.assertEqual(transport.send(alert("a1")).outcome, notify.CONFIRMED)
        self.assertEqual(hub.created, [])
        self.assertEqual(hub.alert_copies("a1"), [1])

    def test_two_concurrent_rotators_at_the_threshold_create_exactly_one_successor(self):
        hub = FakeGitHub(notify.ROLLOVER_COMMENTS)
        hub.facts_barrier = threading.Barrier(2)  # both see the full count before either rotates
        results: dict[str, notify.SendResult] = {}

        def run(key):
            results[key] = self.transport(hub).send(alert(key))

        threads = [threading.Thread(target=run, args=(key,)) for key in ("a1", "a2")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(len(hub.created), 1, "at most one successor, whoever wins")
        self.assertEqual({r.outcome for r in results.values()}, {notify.CONFIRMED})
        for key in ("a1", "a2"):
            self.assertEqual(len(hub.alert_copies(key)), 1, f"{key} delivered exactly once")
        self.assertEqual(self.transport(hub).active_issue, hub.created[0])
        self.assertEqual(hub.links_on(1), 1, "old issue links forward once while it has headroom")
        successor = hub.issues[hub.created[0]]
        self.assertIn("Continues #1", successor["body"])
        self.assertIn("part 2", successor["title"])

    def test_a_full_issue_is_never_written_again_and_the_alert_lands_once_on_the_successor(self):
        hub = FakeGitHub(notify.GITHUB_COMMENT_CAP)
        transport = self.transport(hub)
        self.assertEqual(transport.send(alert("a1")).outcome, notify.CONFIRMED)
        self.assertEqual(hub.created, [2])
        self.assertEqual(hub.alert_copies("a1"), [2])
        self.assertEqual(hub.post_attempts, [2], "the full issue was not even tried")
        self.assertEqual(len(hub.issues[1]["comments"]), notify.GITHUB_COMMENT_CAP)
        self.assertEqual(hub.links_on(1), 0, "no headroom, so the forward link is the pointer and the back-link")
        # A second alert, and a restarted process, keep using the one successor.
        self.assertEqual(self.transport(hub).send(alert("a2")).outcome, notify.CONFIRMED)
        self.assertEqual(hub.created, [2])
        self.assertEqual(hub.alert_copies("a2"), [2])

    def test_a_cap_rejection_with_an_unreadable_count_rotates_and_delivers_once(self):
        hub = FakeGitHub(notify.GITHUB_COMMENT_CAP)
        hub.hide_comment_counts = True
        transport = self.transport(hub)
        result = transport.send(alert("a1"))
        self.assertEqual(result.outcome, notify.CONFIRMED)
        self.assertEqual(hub.alert_copies("a1"), [2])
        self.assertEqual(hub.created, [2])

    def test_a_validation_failure_unrelated_to_the_cap_does_not_create_an_issue(self):
        hub = FakeGitHub(10)
        hub.limit_message = "HTTP 422: Validation Failed: body is too long"
        hub.issues[1]["comments"] = [f"c{i}" for i in range(10)]
        hub.stale_count = 10
        original = hub.runner

        def always_reject(argv, **kw):
            if list(argv)[1:3] == ["issue", "comment"]:
                return subprocess.CompletedProcess(argv, 1, "", hub.limit_message)
            return original(argv, **kw)

        transport = notify.GithubTransport(REPO, 1, runner=always_reject, state_dir=self.dir)
        self.assertEqual(transport.send(alert("a1")).outcome, notify.REJECTED)
        self.assertEqual(hub.created, [])

    def test_a_lost_create_reply_is_recovered_by_its_marker_not_recreated(self):
        hub = FakeGitHub(notify.ROLLOVER_COMMENTS)
        hub.lose_create_reply = True
        transport = self.transport(hub)
        self.assertEqual(transport.send(alert("a1")).outcome, notify.CONFIRMED)
        self.assertEqual(hub.created, [2], "the reply was lost, the issue exists, nothing else was created")
        self.assertEqual(hub.alert_copies("a1"), [2])
        self.assertEqual(self.transport(hub).send(alert("a2")).outcome, notify.CONFIRMED)
        self.assertEqual(hub.created, [2])

    def test_a_crashed_rotator_is_recovered_after_its_lease_without_a_second_successor(self):
        hub = FakeGitHub(notify.ROLLOVER_COMMENTS)
        destination = notify.Destination(self.dir, REPO, 1)
        self.assertEqual(destination.claim(1), ("won", None))  # the winner crashed after creating
        hub.runner(["gh", "api", f"repos/{REPO}/issues", "-f", "title=x",
                    "-f", f"body={notify.MACHINE_MARKER}-successor from={REPO}#1 genesis=1 -->"])
        self.assertEqual(destination.claim(1), ("held", None))
        with sqlite3.connect(self.dir / notify.OUTBOX_NAME) as c:
            c.execute("UPDATE rotations SET lease_until = 0")
        hub.created.clear()
        transport = self.transport(hub)
        self.assertEqual(transport.send(alert("a1")).outcome, notify.CONFIRMED)
        self.assertEqual(hub.created, [], "the existing successor was adopted")
        self.assertEqual(hub.alert_copies("a1"), [2])

    def test_a_lost_post_reply_is_reconciled_across_the_chain_and_never_posted_twice(self):
        hub = FakeGitHub(notify.GITHUB_COMMENT_CAP)
        hub.lose_post_reply_once = True
        transport = self.transport(hub)
        notify.enqueue("a1", "k", "s", title="t", body="b", state_dir=self.dir)
        first = notify.drain(directory=self.dir, transport=transport)
        self.assertEqual(first["delivered"][0]["receipt"]["remote_id"].split("#")[0],
                         f"https://github.com/{REPO}/issues/2", "found by lookup on the successor")
        self.assertEqual(hub.alert_copies("a1"), [2])
        again = notify.drain(directory=self.dir, transport=self.transport(hub))
        self.assertEqual(again["attempted"], 0)
        self.assertEqual(hub.alert_copies("a1"), [2])
        self.assertEqual(hub.created, [2])

    def test_the_lookup_spans_the_old_issue_so_an_alert_posted_before_the_roll_is_found(self):
        hub = FakeGitHub(notify.ROLLOVER_COMMENTS)
        transport = self.transport(hub)
        hub.issues[1]["comments"].append(notify.github_body(alert("early")))
        self.assertEqual(transport.find(alert("early")).status, "found")
        transport.send(alert("late"))  # rolls to #2
        self.assertEqual(transport.find(alert("early")).status, "found")
        self.assertEqual(transport.find(alert("late")).status, "found")
        self.assertEqual(transport.find(alert("never")).status, "absent")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
