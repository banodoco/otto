"""The opt-in GitHub observation adapter against offline broker fixtures."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import multiprocessing
from multiprocessing.managers import BaseManager
import secrets
import subprocess
import threading
import time
import unittest
from unittest.mock import patch

from otto import gh, github_budget as gb
from otto.shared_reads import BoardReadError, PageAccess, REPRESENTATION, SharedReadCoordinator


ISSUE = "/repos/example/otto/issues/58"
PAGE = ISSUE + "/comments?per_page=100&page="
PAGES = tuple(PAGE + str(page) for page in range(1, 4))
OWNER = "installation-58"


def reply(payload=None, *, status=200, **headers):
    fields = {"content-type": "application/json; charset=utf-8",
              "x-ratelimit-resource": "core", **headers}
    head = "\n".join(f"{key}: {value}" for key, value in fields.items())
    stdout = f"HTTP/2 {status}\n{head}\n\n{json.dumps(payload)}"
    return subprocess.CompletedProcess([], int(status != 200), stdout, "private diagnostic")


class ObservationAdapterTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.grant = PageAccess("alice", "dev", "grant-1", OWNER, 1000)
        self.shared = SharedReadCoordinator(wait_timeout=0.1)
        self.calls = []
        self.answers = []
        self.slept = []
        self.on_sleep = None

        def sleep(seconds):
            self.slept.append(seconds)
            self.now += seconds
            if self.on_sleep:
                self.on_sleep()

        self.window = gb.GitHubBudget(broker=True, clock=lambda: self.now, sleep=sleep)
        self.ledger = gb.CredentialBudget(OWNER, budget=self.window)
        registry = patch.object(gb, "for_quota_owner", return_value=self.ledger)
        self.quota = registry.start()
        self.addCleanup(registry.stop)
        self.reader = gh.ObservationReader(
            authorize=lambda *args: self.grant, run=self.run_page,
            coordinator=self.shared, clock=lambda: self.now)

    def run_page(self, grant, command, *, timeout):
        self.assertEqual(grant, self.grant)
        self.assertGreater(timeout, 0)
        self.assertEqual(command[:-1], ["gh", "api", "--hostname", "github.com", "--include",
                                        "--method", "GET", "-H", f"Accept: {REPRESENTATION}"])
        self.calls.append((grant, command[-1]))
        return self.answers.pop(0)

    def test_exact_pages_and_visibility_are_separate_from_quota(self):
        self.answers = [reply([{"id": index}]) for index in range(1, 5)]
        with patch.object(gh, "_load", side_effect=AssertionError("disk cache consulted")), \
                patch.object(gh, "_run", side_effect=AssertionError("ambient gh consulted")):
            page = self.reader.observe(PAGES[0])
            self.now += 1
            self.grant = replace(self.grant, principal="bob")
            page.value[0]["id"] = 42
            self.assertEqual(self.reader.observe(PAGES[0]).value, [{"id": 1}])
            self.assertEqual(self.reader.observe(PAGES[0]).observed_at, 100)
            self.grant = replace(self.grant, visibility="operations")
            self.assertEqual(self.reader(PAGES[0]), [{"id": 2}])
            self.assertEqual(self.reader(PAGES[1]), [{"id": 3}])
            self.grant = replace(self.grant, revision="grant-2")
            self.assertEqual(self.reader(PAGES[1]), [{"id": 4}])
        self.assertEqual([path for _, path in self.calls], [PAGES[0]] * 2 + [PAGES[1]] * 2)
        self.assertEqual([call.args for call in self.quota.call_args_list], [(OWNER,)] * 4)
        self.grant = None
        with self.assertRaisesRegex(BoardReadError, "unknown"):
            self.reader(PAGES[1])
        for bad in (PAGES[0] + "&page=2", PAGES[0] + "#fragment",
                    ISSUE.replace("/otto/", "/../") + "/comments", "/rate_limit"):
            with self.assertRaises(BoardReadError):
                self.reader(bad)
        with self.assertRaises(BoardReadError):
            self.reader.observe(PAGES[0], representation="application/octet-stream")

    def test_refused_or_incomplete_page_never_warms_coordinator(self):
        cases = [
            reply({"message": "private permission detail"}, status=403),
            reply(None, status=304),
            reply({"id": 1}),
            reply([{"id": 1}], link='<https://api.github.com/next>; rel="next"'),
            reply([], **{"content-type": "text/plain"}),
            reply([], **{"x-ratelimit-resource": "search"}),
            replace_result(reply([]), returncode=1),
        ]
        for response in cases:
            with self.subTest(response=response.stdout.splitlines()[0]):
                self.answers.append(response)
                with self.assertRaisesRegex(BoardReadError, "unknown") as caught:
                    self.reader(PAGES[0])
                self.assertIsNone(caught.exception.__context__)
                self.assertNotIn("private", str(caught.exception))
                self.assertFalse(self.shared._cache)
        self.answers = [reply([])]
        self.assertEqual(self.reader(PAGES[0]), [])
        self.assertEqual(len(self.calls), len(cases) + 1)

    def test_retry_rechecks_grant_and_a_429_limits_the_owner(self):
        throttled = reply({"message": "fixture throttle"}, status=429, **{"retry-after": 3})
        self.answers = [throttled, reply([{"id": 7}])]
        self.assertEqual(self.reader(PAGES[0]), [{"id": 7}])
        self.assertEqual(self.slept, [3])
        self.assertEqual(len(self.calls), 2)
        self.answers = [throttled, reply([{"id": 99}])]
        self.on_sleep = lambda: setattr(self, "grant", replace(self.grant, quota_owner="other"))
        with self.assertRaisesRegex(BoardReadError, "unknown"):
            self.reader(PAGES[1])
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(len(self.answers), 1)
        self.assertEqual(self.slept, [3, 3])
        self.assertEqual(self.window.snapshot()[gb.CORE]["inflight"], 0)

    def test_secondary_403_cooldown_applies_to_other_pages_and_control(self):
        self.answers = [reply({"message": "secondary rate limit"}, status=403)]
        with self.assertRaisesRegex(BoardReadError, "unknown"):
            self.reader(PAGES[0])
        with self.assertRaisesRegex(BoardReadError, "unknown"):
            self.reader(PAGES[1])
        with self.assertRaisesRegex(BoardReadError, "unknown"):
            self.reader.read_control(PAGES[0])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.slept, [])

    def test_control_reads_are_independent_and_preserve_the_observation(self):
        self.answers = [
            reply({"number": 58, "comments": 1}, **{"x-ratelimit-remaining": 100}),
            reply({"number": 58, "comments": 2}, **{"x-ratelimit-remaining": 99}),
            reply({"number": 58, "comments": 3}, **{"x-ratelimit-remaining": 98}),
        ]
        self.assertEqual(self.reader(ISSUE)["comments"], 1)
        with self.assertRaisesRegex(BoardReadError, "unknown"):
            self.reader(PAGES[0])
        self.assertEqual(self.reader.read_control(ISSUE)["comments"], 2)
        self.assertEqual(self.reader.read_control(ISSUE)["comments"], 3)
        self.assertEqual(self.reader(ISSUE)["comments"], 1)
        self.assertEqual(len(self.calls), 3)

    def test_follower_timeout_does_not_spend_quota_or_clear_coverage(self):
        entered = threading.Event()
        release = threading.Event()

        def run(grant, command, *, timeout):
            entered.set()
            if not release.wait(5):
                raise subprocess.TimeoutExpired(command, timeout)
            return self.run_page(grant, command, timeout=timeout)

        self.answers = [reply([{"id": 1}])]
        leader = gh.ObservationReader(authorize=lambda *args: self.grant, run=run,
                                      coordinator=self.shared, clock=lambda: self.now)
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(leader, PAGES[0])
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaisesRegex(BoardReadError, "unknown"):
                    self.reader(PAGES[0])
                self.assertEqual(len(self.calls), 0)
                self.assertEqual(self.shared.coalesced, 1)
            finally:
                release.set()
            self.assertEqual(result.result(timeout=5), [{"id": 1}])
        self.assertEqual(len(self.calls), 1)


def replace_result(result, *, returncode):
    return subprocess.CompletedProcess(result.args, returncode, result.stdout, result.stderr)


class _FixtureBroker:
    def __init__(self, sessions):
        self.shared = SharedReadCoordinator(wait_timeout=15)
        self.sessions = sessions
        self.calls = []
        self.barriers = {page: threading.Barrier(len(sessions), timeout=15) for page in PAGES}

    def observe(self, session, path):
        # The client supplies a session proof and URL. The broker derives the
        # effective actor, visibility and charge owner from its own records.
        principal = self.sessions.get(session)
        if principal is None or path not in self.barriers:
            raise BoardReadError("fixture request refused")
        grant = PageAccess(principal, "dev", "grant-1", "fixture-installation", 1e12)

        def authorize(endpoint, media):
            if (endpoint, media) == (path, REPRESENTATION):
                return grant
            return None

        def run(access, command, *, timeout):
            if access != grant or command[-1] != path:
                raise BoardReadError("fixture transport binding mismatch")
            self.calls.append(path)
            index = PAGES.index(path)
            end = time.monotonic() + min(timeout, 5)
            while self.shared.coalesced <= index and time.monotonic() < end:
                time.sleep(0.001)
            return reply([{"id": index + 1}])

        reader = gh.ObservationReader(authorize=authorize, run=run, coordinator=self.shared)
        self.barriers[path].wait()
        return reader(path)


class _ClientManager(BaseManager):
    pass


_ClientManager.register("broker")


def _observe_in_process(address, key, sessions, results):
    manager = _ClientManager(address=address, authkey=key)
    manager.connect()
    broker = manager.broker()

    def observe(session):
        return [broker.observe(session, page) for page in PAGES]

    with ThreadPoolExecutor(max_workers=len(sessions)) as pool:
        results.put(list(pool.map(observe, sessions)))


class BrokeredMergeStateTests(unittest.TestCase):
    """A fleet host's wrapper serves REST only: a conflict must survive, and stay bounded."""

    REPO = "example/otto"

    def setUp(self):
        # A broker refuses a request body, and an ETag cache would hide the reads.
        for name, replacement in (("_load", lambda *args: None),
                                  ("_store", lambda *args: None)):
            patcher = patch.object(gh, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        # The refusal verdict is remembered per seam for the process.
        for table in (gh._NO_GRAPHQL, gh._GRAPHQL_SERVED):
            table.clear()
            self.addCleanup(table.clear)

    def wrapper(self, *, mergeable, state):
        """A ``gh-overlay.sh``-shaped wrapper: exit 4 for a body, REST for a read."""
        calls = []

        def run(command, text=""):
            calls.append(command[-1])
            if command[-1] == "graphql":
                return subprocess.CompletedProcess(command, 4, "", "request bodies are not served")
            number = int(command[-1].rsplit("/", 1)[-1])
            return reply({"number": number, "mergeable": mergeable(number),
                          "mergeable_state": state(number)})
        return run, calls

    def test_a_brokered_host_still_reads_a_conflict_and_never_a_guess(self):
        run, calls = self.wrapper(mergeable=lambda number: number % 2 == 0,
                                  state=lambda number: "clean" if number % 2 == 0 else "dirty")
        found = gh.RepositoryBatch(self.REPO, run=run, scope="test").merge_states([1, 2, 3])
        self.assertEqual({number: row["merge_state"] for number, row in found.items()},
                         {1: "conflicting", 2: "mergeable", 3: "conflicting"})
        # One refusal, then one read of each pull request: no per-page guessing.
        self.assertEqual(calls.count("graphql"), 1)
        self.assertEqual(sorted(call for call in calls if call != "graphql"),
                         [f"/repos/{self.REPO}/pulls/{number}" for number in (1, 2, 3)])

    def test_the_brokered_fallback_is_bounded_and_unread_stays_unknown(self):
        run, calls = self.wrapper(mergeable=lambda number: True, state=lambda number: "clean")
        numbers = list(range(1, 80))
        found = gh.RepositoryBatch(self.REPO, run=run, scope="test").merge_states(numbers)
        reads = [call for call in calls if call != "graphql"]
        self.assertEqual(len(reads), gh._REST_MERGE_GETS)
        self.assertEqual({found[number]["merge_state"] for number in numbers[:len(reads)]},
                         {"mergeable"})
        self.assertEqual({found[number]["merge_state"] for number in numbers[len(reads):]},
                         {"unknown"})


class BrokerProcessTests(unittest.TestCase):
    def test_fifty_readers_in_five_processes_use_three_upstream_pages(self):
        context = multiprocessing.get_context("spawn")
        sessions = {secrets.token_urlsafe(16): f"reader-{index}" for index in range(50)}
        broker = _FixtureBroker(sessions)
        key = secrets.token_bytes(32)

        class ServerManager(BaseManager):
            pass

        ServerManager.register("broker", callable=lambda: broker, exposed=("observe",))
        manager = ServerManager(address=("127.0.0.1", 0), authkey=key)
        server = manager.get_server()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        results = context.Queue()
        session_ids = list(sessions)
        processes = [context.Process(target=_observe_in_process,
                                     args=(server.address, key, session_ids[start:start + 10], results))
                     for start in range(0, 50, 10)]
        try:
            for process in processes:
                process.start()
            for _ in processes:
                expected = [[{"id": page}] for page in range(1, 4)]
                self.assertEqual(results.get(timeout=30), [expected] * 10)
            for process in processes:
                process.join(5)
                self.assertEqual(process.exitcode, 0)
            self.assertEqual(broker.calls, list(PAGES))
            self.assertGreater(broker.shared.coalesced, 0)
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                    process.join(5)
            server.stop_event.set()
            server.listener.close()
            thread.join(5)
            results.close()


if __name__ == "__main__":
    unittest.main()
