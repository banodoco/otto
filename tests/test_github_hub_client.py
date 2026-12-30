"""MQ live adapter proof: the register publishes to a real-shaped GitHub through ``GitHubHubClient``.

The real :class:`MachineAllocationsPublisher`, :class:`FleetQuotaWriter` and :class:`GitHubHubClient`
run unmodified against :class:`FakeGh`, an in-memory stand-in for the ``gh`` executable: it parses the
very argv the client builds, serves GitHub's REST shapes (paged comments, ``--paginate --slurp``,
``--input -`` bodies, ``(HTTP nnn)`` failures) and records every process it was asked to run.
"""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import test_quota_register as t
from otto.hosts.github_hub_client import GitHubHubClient
from otto.hosts.quota_register import (
    AudiencePolicy,
    HubComment,
    HubError,
    HubIssue,
    HubOutageError,
    HubReplyLost,
    PrivacyViolation,
    RegisterRefused,
    SUMMARY_END,
    SUMMARY_START,
    redact_allocation,
)

REPO, ISSUE, BOT = t.REPO, t.ISSUE, t.BOT
PRIVATE = "private"
MUTATING = ("POST", "PATCH", "DELETE")
_COMMENT = re.compile(r"^repos/([^/]+/[^/]+)/issues/comments/(\d+)$")
_THREAD = re.compile(r"^repos/([^/]+/[^/]+)/issues/(\d+)(/comments)?$")
_REPO = re.compile(r"^repos/([^/]+/[^/]+)$")


class FakeGh:
    """The ``gh`` executable and the GitHub behind it, with deterministic faults."""

    def __init__(self, *, login, repository, issue, private=True, body="Machine Allocations register."):
        self.login = login
        self.processes = []           # (argv, stdin) of every run
        self.private = {repository: private}
        self.issues = {(repository, issue): {"body": body, "comments": []}}
        self._next_id = 1000
        self._faults = []             # [remaining, predicate, kind]

    # ----- the executable ------------------------------------------------------------

    def __call__(self, argv, *, input, env, timeout):
        self.processes.append((tuple(argv), input))
        assert argv[:2] == ["gh", "api"], argv
        args = list(argv[2:])
        method, paginate, slurp, uses_stdin, jq = "GET", False, False, False, None
        path = None
        while args:
            arg = args.pop(0)
            if arg == "--method":
                method = args.pop(0)
            elif arg == "--paginate":
                paginate = True
            elif arg == "--slurp":
                slurp = True
            elif arg == "--input":
                assert args.pop(0) == "-"
                uses_stdin = True
                method = method if method != "GET" else "POST"
            elif arg == "--jq":
                jq = args.pop(0)
            else:
                assert path is None, f"two paths in {argv}"
                path = arg
        assert uses_stdin == (input is not None), "a body travels on stdin, and only a body"
        assert (method in MUTATING and uses_stdin) or not uses_stdin or method == "POST"
        for fault in self._faults:
            if fault[0] > 0 and fault[1](method, path):
                fault[0] -= 1
                return self._fail(fault[2], timeout)
        payload = json.loads(input) if input is not None else None
        return self._serve(method, path, payload, paginate and slurp, jq)

    @staticmethod
    def _ok(value, text=False):
        return SimpleNamespace(returncode=0, stdout=value if text else json.dumps(value), stderr="")

    @staticmethod
    def _http(code, message):
        return SimpleNamespace(returncode=1, stdout=json.dumps({"message": message}),
                               stderr=f"gh: {message} (HTTP {code})\n")

    def _fail(self, kind, timeout):
        if kind == "timeout":
            raise subprocess.TimeoutExpired("gh", timeout)
        if kind == "unreachable":
            return SimpleNamespace(returncode=1, stdout="", stderr="error connecting to api.github.com\n")
        if kind == "garbage":
            return self._ok("<html>bad gateway</html>", text=True)
        return self._http(*kind)

    def _comment_json(self, repository, issue, comment):
        return {"id": comment["id"], "body": comment["body"], "user": {"login": comment["author"]},
                "html_url": f"https://github.com/{repository}/issues/{issue}#issuecomment-{comment['id']}",
                "created_at": "2026-12-30T00:00:00Z", "updated_at": "2026-12-30T00:00:00Z"}

    def _serve(self, method, path, payload, slurped, jq):
        route = urlsplit(path)
        if route.path == "user":
            assert jq == ".login"
            return self._ok(self.login + "\n", text=True)
        found = _REPO.match(route.path)
        if found:
            private = self.private[found.group(1)]
            return self._ok({"private": private, "visibility": "private" if private else "public"})
        found = _COMMENT.match(route.path)
        if found:
            repository, comment_id = found.group(1), int(found.group(2))
            for (repo, issue), thread in self.issues.items():
                for comment in thread["comments"]:
                    if repo == repository and comment["id"] == comment_id:
                        if method == "DELETE":
                            thread["comments"].remove(comment)
                            return self._ok("", text=True)
                        assert method == "PATCH"
                        comment["body"] = payload["body"]
                        return self._ok(self._comment_json(repo, issue, comment))
            return self._http(404, "Not Found")
        found = _THREAD.match(route.path)
        assert found, path
        repository, issue = found.group(1), int(found.group(2))
        thread = self.issues.get((repository, issue))
        if thread is None:
            return self._http(404, "Not Found")
        if found.group(3):
            if method == "POST":
                return self._ok(self._comment_json(repository, issue, self._store(repository, issue, self.login,
                                                                                  payload["body"])))
            assert method == "GET" and slurped, "comments are read paginated and slurped"
            size = int(parse_qs(route.query)["per_page"][0])
            rows = [self._comment_json(repository, issue, c) for c in thread["comments"]]
            return self._ok([rows[i:i + size] for i in range(0, len(rows), size)] or [[]])
        if method == "PATCH":
            thread["body"] = payload["body"]
        return self._ok({"number": issue, "body": thread["body"]})

    def _store(self, repository, issue, author, body):
        self._next_id += 1
        comment = {"id": self._next_id, "author": author, "body": body}
        self.issues[(repository, issue)]["comments"].append(comment)
        return comment

    # ----- the world outside the client ----------------------------------------------

    def fail(self, kind, *, times=10 ** 6, on=lambda method, path: True):
        """Make matching calls fail: ``timeout``, ``unreachable``, ``garbage`` or ``(http status, message)``."""

        self._faults.append([times, on, kind])

    def recover(self):
        self._faults.clear()

    def post_as(self, author, repository, issue, body):
        stored = self._store(repository, issue, author, body)
        return HubComment(stored["id"], author, body, "")

    def comments_of(self, repository, issue):
        return tuple(HubComment(c["id"], c["author"], c["body"],
                                f"https://github.com/{repository}/issues/{issue}#issuecomment-{c['id']}")
                     for c in self.issues[(repository, issue)]["comments"])

    def body_of(self, repository, issue):
        return self.issues[(repository, issue)]["body"]

    def dump(self):
        return "\n".join(part for thread in self.issues.values()
                         for part in (thread["body"], *(c["body"] for c in thread["comments"])))

    def api_calls(self, *, mutating=None):
        """``(method, path)`` of every ``gh api`` run, optionally only writes (True) or reads (False)."""

        calls = []
        for argv, _ in self.processes:
            method = argv[argv.index("--method") + 1] if "--method" in argv else "GET"
            if mutating is None or (method in MUTATING) == mutating:
                calls.append((method, next(a for a in argv[2:] if a.startswith(("repos/", "user")))))
        return calls


class Live(t.Register):
    """Every Register scenario, with the GitHub client in place of the in-memory Hub."""

    def start(self, ceilings):
        self.gh = FakeGh(login=BOT, repository=REPO, issue=ISSUE)
        self.client = GitHubHubClient(runner=self.gh)
        super().start(ceilings)
        self.hub = self.gh                    # the Register helpers read the world through it
        self.dest = t.destination(approved_audience=PRIVATE)
        self.audience = AudiencePolicy(role_aliases={"lead": "Lead", "orchestrator-b": "Orchestrator B"},
                                       private_scopes=self.PRIVATE)
        self.audience.verify(self.dest, observed_visibility=self.client.read_issue(REPO, ISSUE).visibility,
                             verified_by="hub-owner")
        self.publisher = self.make_publisher()

    def make_publisher(self, **changes):
        return super().make_publisher(**{"hub": self.client, **changes})


class Publication(Live):
    def test_summary_and_one_comment_per_allocation_round_trip(self):
        kept = self.launch("p1")
        ghost = self.launch("p2", t.LANE_B)

        report = self.publisher.sync()
        self.assertTrue(report.ok and report.current, report)
        self.assertEqual(len(report.created), 2)
        self.assertOneCommentEach()
        body = self.gh.body_of(REPO, ISSUE)
        self.assertIn(SUMMARY_START, body)
        self.assertIn(SUMMARY_END, body)
        self.assertIn("| Status | running", self.comment_for(kept).body)

        # The same comments are edited, never duplicated, through stop and release.
        ids = {c.comment_id for c in self.ours()}
        self.stop(kept)
        self.release(ghost)
        report = self.publisher.sync()
        self.assertTrue(report.ok and report.current)
        self.assertEqual(len(report.edited), 2)
        self.assertEqual({c.comment_id for c in self.ours()}, ids)
        self.assertIn("| Status | held (stopped) |", self.comment_for(kept).body)
        self.assertIn("| Status | released (terminated) |", self.comment_for(ghost).body)
        self.assertEqual({method for method, _ in self.gh.api_calls(mutating=True)}, {"POST", "PATCH"})
        writes = [call for call in self.gh.api_calls(mutating=True) if "/comments" in call[1]]
        self.assertTrue(self.publisher.sync().current)
        self.assertEqual([call for call in self.gh.api_calls(mutating=True) if "/comments" in call[1]], writes,
                         "a settled register rewrites no comment")
        self.assertNoLeak()

    def test_a_repeated_delivery_is_removed_with_a_delete(self):
        allocation = self.launch("p1")
        self.assertTrue(self.publisher.sync().current)
        original = self.comment_for(allocation)
        copy = self.gh.post_as(BOT, REPO, ISSUE, original.body)

        report = self.publisher.sync()
        self.assertTrue(report.current)
        self.assertEqual(len(report.deduplicated), 1)
        self.assertEqual(self.comment_for(allocation).comment_id, original.comment_id)
        self.assertIn(("DELETE", f"repos/{REPO}/issues/comments/{copy.comment_id}"), self.gh.api_calls())

    def test_more_than_one_page_of_comments_is_read_whole(self):
        for number in range(230):
            self.gh.post_as("some-human", REPO, ISSUE, f"chatter {number}")
        allocation = self.launch("p1")

        listed = self.client.list_comments(REPO, ISSUE)
        self.assertEqual([c.body for c in listed], [f"chatter {n}" for n in range(230)])
        self.assertTrue(self.publisher.sync().current)
        self.assertEqual(len(self.client.list_comments(REPO, ISSUE)), 231)
        self.assertEqual(self.comment_for(allocation).author, BOT)
        listing = next(argv for argv, _ in self.gh.processes if "--paginate" in argv)
        self.assertIn("--slurp", listing)
        self.assertEqual(listing[-1], f"repos/{REPO}/issues/{ISSUE}/comments?per_page=100")

    def test_a_deleted_comment_is_rebuilt_from_fleet(self):
        allocation = self.launch("p1")
        self.publisher.sync()
        gone = self.comment_for(allocation)
        self.gh.issues[(REPO, ISSUE)]["comments"].clear()

        report = self.publisher.sync()
        self.assertTrue(report.current)
        self.assertNotEqual(self.comment_for(allocation).comment_id, gone.comment_id)


class Safety(Live):
    def test_a_foreign_identity_is_refused_before_any_write(self):
        self.launch("p1")
        self.gh.login = "mallory"
        before = self.fingerprint()
        asked = len(self.gh.processes)

        with self.assertRaises(RegisterRefused) as refused:
            self.publisher.sync()
        self.assertEqual(refused.exception.code, "unauthorized-writer")
        with self.assertRaises(RegisterRefused):
            self.publisher.publish(self.publisher_entry())
        self.assertEqual(self.gh.api_calls()[asked:], [("GET", "user")], "nothing else was even read")
        self.assertEqual(self.fingerprint(), before)

    def publisher_entry(self):
        allocation = self.store.allocations()[0]
        return redact_allocation(allocation, revision=self.store.history(allocation.allocation_id)[-1].sequence,
                                 events=("reserve",), now=self.clock(), audience=self.audience)

    def test_a_visibility_change_stops_all_writes(self):
        self.launch("p1")
        self.assertTrue(self.publisher.sync().current)
        writes = len(self.gh.api_calls(mutating=True))
        self.gh.private[REPO] = False

        self.launch("p2", t.LANE_B)
        with self.assertRaises(RegisterRefused) as refused:
            self.publisher.sync()
        self.assertIn("audience", refused.exception.code)
        self.assertEqual(len(self.gh.api_calls(mutating=True)), writes)

    def test_visibility_is_read_from_the_repository_not_the_issue(self):
        self.assertEqual(self.client.read_issue(REPO, ISSUE), HubIssue("Machine Allocations register.", "private"))
        self.gh.private[REPO] = False
        self.assertEqual(self.client.read_issue(REPO, ISSUE).visibility, "public")
        legacy = GitHubHubClient(runner=lambda argv, **_: SimpleNamespace(
            returncode=0, stderr="", stdout=json.dumps({"private": True, "body": None})))
        self.assertEqual(legacy.read_issue(REPO, ISSUE), HubIssue("", "private"))

    def test_the_writer_is_asked_once_per_client(self):
        self.launch("p1")
        for _ in range(3):
            self.assertTrue(self.publisher.sync().ok)
        self.assertEqual(self.gh.api_calls().count(("GET", "user")), 1)

    def test_no_register_text_or_credential_is_ever_in_argv(self):
        self.launch("p1")
        allocation = self.launch("p2", t.LANE_B)
        self.publisher.sync()
        self.stop(allocation)
        self.publisher.sync()
        writes = [(argv, stdin) for argv, stdin in self.gh.processes if stdin is not None]
        self.assertGreaterEqual(len(writes), 4)
        bodies = []
        for argv, stdin in writes:
            self.assertEqual(argv[argv.index("--input") + 1], "-")
            self.assertEqual(list(json.loads(stdin)), ["body"])
            bodies.append(json.loads(stdin)["body"])
            for word in argv:
                self.assertTrue(len(word) < 120 and "message_id" not in word and "\n" not in word, word)
        self.assertTrue(any(SUMMARY_START in body for body in bodies))
        self.assertTrue(any("message_id: alloc-reg-" in body for body in bodies))

    def test_redaction_still_guards_every_write(self):
        allocation = self.launch("p1")
        self.assertTrue(self.publisher.sync().current)
        entry = self.publisher_entry()
        secret = allocation.provider_host_id
        writes = len(self.gh.api_calls(mutating=True))
        with self.assertRaises(PrivacyViolation):
            self.publisher.publish(self.publisher_entry(), secrets=[entry.marker_id])
        self.assertEqual(len(self.gh.api_calls(mutating=True)), writes)
        self.assertNoLeak()
        for argv, stdin in self.gh.processes:
            self.assertNotIn(secret, " ".join(argv) + (stdin or ""))


class Outage(Live):
    def test_any_failure_to_reach_github_is_an_outage_and_backfills_cleanly(self):
        kept = self.launch("p1")
        self.assertTrue(self.publisher.sync().current)
        self.stop(kept)
        ghost = self.launch("p2", t.LANE_B)
        self.release(ghost)
        fleet = self.fingerprint()

        for kind in ("unreachable", (502, "Bad Gateway"), (429, "rate limit"), "timeout", "garbage"):
            self.gh.recover()
            self.gh.fail(kind)
            report = self.publisher.sync()
            self.assertFalse(report.ok, kind)
            self.assertIn(report.fault, ("HubOutageError", "HubReplyLost"), kind)
            self.assertEqual(len(self.publisher.pending()), 2, kind)
        self.assertEqual(len(self.ours()), 1)
        self.assertEqual(len(self.publisher.escalations), 1, "one repair record, not one per retry")
        self.assertEqual(self.fingerprint(), fleet)

        self.gh.recover()
        report = self.publisher.sync()
        self.assertTrue(report.ok and report.current)
        self.assertEqual(self.publisher.pending(), ())
        self.assertIn("| Status | released (terminated) |", self.comment_for(ghost).body)
        self.assertIn("| Status | held (stopped) |", self.comment_for(kept).body)
        self.assertOneCommentEach()
        self.assertEqual(self.fingerprint(), fleet)
        self.assertNoLeak()

    def test_a_write_whose_reply_was_lost_is_not_posted_twice(self):
        allocation = self.launch("p1")
        real = self.gh._serve

        def lose_reply(method, path, payload, slurped, jq):
            reply = real(method, path, payload, slurped, jq)
            if method == "POST" and not self.gh._faults:
                self.gh.fail("timeout", times=1, on=lambda m, p: False)
                raise subprocess.TimeoutExpired("gh", 1)
            return reply

        self.gh._serve = lose_reply
        report = self.publisher.sync()
        self.gh._serve = real
        self.assertTrue(report.ok and report.current, report)
        self.assertEqual(len(self.ours()), 1)
        self.comment_for(allocation)

    def test_error_classes_follow_the_port_contract(self):
        gh, client = self.gh, self.client
        gh.fail("unreachable", on=lambda m, p: p == "user")
        with self.assertRaises(HubOutageError):
            client.authenticated_writer()
        gh.recover()
        self.assertEqual(client.authenticated_writer(), BOT)

        for kind in ("timeout", "garbage", (500, "boom"), (503, "down"), (429, "slow down"), "unreachable"):
            gh.recover()
            gh.fail(kind)
            for call in (lambda: client.read_issue(REPO, ISSUE), lambda: client.list_comments(REPO, ISSUE)):
                with self.assertRaises(HubOutageError, msg=str(kind)):
                    call()
            if kind in ("timeout", "garbage"):          # a write may have landed
                for call in (lambda: client.create_comment(REPO, ISSUE, "x"),
                             lambda: client.edit_comment(REPO, ISSUE, 1, "x")):
                    with self.assertRaises(HubReplyLost, msg=str(kind)):
                        call()
            else:                                       # the server said no, or nothing was sent
                with self.assertRaises(HubOutageError, msg=str(kind)):
                    client.create_comment(REPO, ISSUE, "x")
            if kind != "garbage":                       # the body update's reply is not read
                with self.assertRaises(HubError, msg=str(kind)):
                    client.write_issue_body(REPO, ISSUE, "x")
        self.assertEqual(gh.comments_of(REPO, ISSUE), ())

        gh.recover()
        gh.fail((403, "Forbidden"))
        with self.assertRaises(HubError) as refused:
            client.read_issue(REPO, ISSUE)
        self.assertNotIsInstance(refused.exception, HubOutageError)
        gh.recover()
        with self.assertRaises(HubError) as missing:
            client.edit_comment(REPO, ISSUE, 424242, "x")
        self.assertNotIsInstance(missing.exception, HubOutageError)
        client.delete_comment(REPO, ISSUE, 424242)             # already gone is what deletion wants
        gh.fail((403, "Forbidden"), on=lambda m, p: m == "DELETE")
        with self.assertRaises(HubError):
            client.delete_comment(REPO, ISSUE, 424242)

    def test_a_missing_gh_binary_is_an_outage(self):
        client = GitHubHubClient(gh_bin="/nonexistent/gh")
        with self.assertRaises(HubOutageError):
            client.authenticated_writer()


class Process(unittest.TestCase):
    def test_the_default_runner_passes_stdin_env_and_timeout_to_the_process(self):
        seen = []

        class Child:
            returncode, stdout, stderr = 0, json.dumps({"id": 5, "body": "b", "html_url": "u", "user": None}), ""

        original = subprocess.run
        subprocess.run = lambda argv, **kwargs: (seen.append((argv, kwargs)), Child)[1]
        try:
            client = GitHubHubClient(gh_bin="/opt/gh", env={"GH_TOKEN": "tok"}, timeout=7)
            comment = client.create_comment(REPO, 3, "hello")
        finally:
            subprocess.run = original
        argv, kwargs = seen[0]
        self.assertEqual(argv, ["/opt/gh", "api", "--method", "POST", f"repos/{REPO}/issues/3/comments",
                                "--input", "-"])
        self.assertEqual((json.loads(kwargs["input"]), kwargs["env"], kwargs["timeout"], kwargs["text"]),
                         ({"body": "hello"}, {"GH_TOKEN": "tok"}, 7, True))
        self.assertEqual(comment, HubComment(5, "", "b", "u"))


if __name__ == "__main__":
    unittest.main()
