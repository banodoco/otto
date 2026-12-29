"""Otto's GitHub reads: one cached REST path and one batched checks rollup.

`gh` is always the fake below; no test touches GitHub, and the fake rejects every
command shape the module is not allowed to build.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from functools import partial
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from otto import gh
from otto.cli import main
from otto.pulse_events import _board_comments

ETAG = 'W/"etag-v1"'
ENDPOINT = "/repos/example/scratch/pulls/1"
REPOSITORY = "example/scratch"
TOKEN = "test-token"
# The reset GitHub reports in the scripted rollups below.
RESET_EPOCH = datetime.fromisoformat("2026-12-10T12:00:00+00:00").timestamp()

FAKE_GH = r'''#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

path = Path(os.environ["OTTO_FAKE_GH_STATE"])
state = json.loads(path.read_text())
args = sys.argv[1:]
state["calls"].append(args)


def save():
    path.write_text(json.dumps(state))


def reject():
    save()
    sys.exit(91)


if args[:3] != ["api", "--hostname", "github.com"]:
    reject()
rest = args[3:]

if rest == ["--input", "-", "graphql"]:
    payload = json.load(sys.stdin)
    save()
    if state.get("graphql_exit"):
        # A host whose ``gh`` will not send a query at all refuses it before
        # looking at it, exactly as the fleet wrapper does.
        sys.exit(state["graphql_exit"])
    if set(payload) != {"query", "variables"} or payload["variables"].keys() != {"owner", "name", "number"}:
        reject()
    if "statusCheckRollup" not in payload["query"]:
        reject()
    state["queries"].append(payload["variables"])
    queue = state.get("graphql") or []
    if not queue:
        reject()
    answer = queue.pop(0)
    state["graphql"] = queue
    save()
    print(json.dumps(answer))
    sys.exit(0)

if rest[:1] == ["--include"]:
    tail = rest[1:]
    condition = None
    if tail[:1] == ["-H"]:
        condition = tail[1]
        tail = tail[2:]
        if not condition.startswith("If-None-Match: "):
            reject()
    if len(tail) != 1 or not tail[0].startswith("/"):
        reject()
    save()
    if state.get("read_exit"):
        sys.exit(state["read_exit"])
    if condition == "If-None-Match: " + state["etag"]:
        print("HTTP/2.0 304 Not Modified\netag: " + state["etag"] + "\n\n")
        sys.exit(1)
    print("HTTP/2.0 200 OK\netag: " + state["etag"] + "\n\n" + json.dumps(state["body"]))
    sys.exit(0)

reject()
'''


def rollup_response(rollup_state, contexts, *, total=None, remaining=4953):
    """One GraphQL answer: the rollup GitHub reports for a pull request's checks."""
    rollup = {"state": rollup_state,
              "contexts": {"totalCount": len(contexts) if total is None else total,
                           "nodes": list(contexts)}}
    pull = {"number": 7,
            "headRefOid": "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432",
            "state": "OPEN",
            "merged": False,
            "commits": {"nodes": [{"commit": {"statusCheckRollup": rollup}}]}}
    return {"data": {"rateLimit": {"cost": 1, "remaining": remaining,
                                   "resetAt": "2026-12-10T12:00:00Z"},
                     "repository": {"pullRequest": pull}}}


CHECK = {"__typename": "CheckRun", "name": "unit-fast", "status": "COMPLETED", "conclusion": "SUCCESS"}
RUNNING = {"__typename": "CheckRun", "name": "docs-lint", "status": "IN_PROGRESS", "conclusion": None}
FAILED = {"__typename": "CheckRun", "name": "unit-fast", "status": "COMPLETED", "conclusion": "FAILURE"}
STATUS_OK = {"__typename": "StatusContext", "context": "cla", "state": "SUCCESS"}


class GhTestCase(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        binary = self.root / "gh"
        binary.write_text(FAKE_GH, encoding="utf-8")
        binary.chmod(0o755)
        self.state_path = self.root / "state.json"
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.save({"calls": [], "queries": [], "graphql": [],
                   "etag": ETAG, "body": {"number": 1, "state": "open"}})
        environment = patch.dict(os.environ, {
            "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
            "OTTO_FAKE_GH_STATE": str(self.state_path),
            "XDG_CACHE_HOME": str(self.cache),
            # The cache is keyed by credential, so a fixed raw token pins one
            # deterministic partition and no gh-CLI probe runs mid-test.
            "GH_TOKEN": TOKEN,
        })
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("OTTO_GH_CACHE", None)
        gh.STATS.update({"304": 0, "200": 0})
        # One probe per credential partition is remembered for the process, which
        # is the point; each test starts from no verdict of its own.
        for table in (gh._GRAPHQL_PROBED, gh._GRAPHQL_PROBES, gh._NO_GRAPHQL):
            table.clear()
            self.addCleanup(table.clear)

    def save(self, data):
        self.state_path.write_text(json.dumps(data), encoding="utf-8")

    def seed(self, **values):
        self.save(dict(self.state(), **values))

    def state(self):
        return json.loads(self.state_path.read_text())

    def calls(self):
        return self.state()["calls"]

    def entry(self, endpoint=ENDPOINT):
        loaded = gh._load(gh._cache_scope(None), endpoint)
        assert loaded is not None, "expected a cached entry"
        return loaded

    def cache_entries(self):
        return sorted(path.name for path in gh.cache_dir().glob("*.json"))

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = main(list(args))
        return status, stdout.getvalue(), stderr.getvalue()


class CachedReadTests(GhTestCase):
    def test_first_read_stores_the_etag_and_the_second_is_free(self):
        self.assertEqual(gh.read(ENDPOINT), {"number": 1, "state": "open"})
        self.assertEqual(self.calls(), [["api", "--hostname", "github.com", "--include", ENDPOINT]])
        self.assertEqual(self.cache_entries(),
                         [gh._entry_path(gh._cache_scope(None), ENDPOINT).name])

        self.assertEqual(gh.read(ENDPOINT), {"number": 1, "state": "open"})
        self.assertEqual(self.calls()[1], ["api", "--hostname", "github.com", "--include",
                                           "-H", "If-None-Match: " + ETAG, ENDPOINT])
        # The 304 kept the stored identity and did not overwrite it.
        self.assertEqual(self.entry()["etag"], ETAG)
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (1, 1))

    def test_a_changed_resource_replaces_the_cached_body_and_etag(self):
        gh.read(ENDPOINT)
        self.seed(etag='W/"etag-v2"', body={"number": 1, "state": "closed"})
        self.assertEqual(gh.read(ENDPOINT), {"number": 1, "state": "closed"})
        self.assertEqual(self.entry(), {"scope": gh._cache_scope(None), "endpoint": ENDPOINT,
                                        "etag": 'W/"etag-v2"',
                                        "body": {"number": 1, "state": "closed"}})

    def test_a_corrupt_entry_is_ignored_and_refetched(self):
        gh.cache_dir().mkdir(parents=True, exist_ok=True)
        gh._entry_path(gh._cache_scope(None), ENDPOINT).write_text("{not json", encoding="utf-8")
        self.assertEqual(gh.read(ENDPOINT), {"number": 1, "state": "open"})
        self.assertNotIn("-H", self.calls()[0])
        self.assertEqual(self.entry()["etag"], ETAG)

    def test_the_cache_can_be_turned_off(self):
        with patch.dict(os.environ, {"OTTO_GH_CACHE": "0"}):
            gh.read(ENDPOINT)
            gh.read(ENDPOINT)
        for call in self.calls():
            self.assertNotIn("-H", call)
        self.assertEqual(self.cache_entries(), [])

    def test_a_failed_or_unauthenticated_read_refuses_without_caching(self):
        self.seed(read_exit=4)
        with self.assertRaisesRegex(ValueError, r"failed \(exit 4\)$"):
            gh.read(ENDPOINT)
        self.assertEqual(self.cache_entries(), [])

    def test_a_malformed_endpoint_is_refused_before_any_gh_call(self):
        for endpoint in ("repos/example/scratch", "", "/repos/exa mple/scratch", "/r\n" + "epos"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                gh.read(endpoint)
        self.assertEqual(self.calls(), [])

    def test_the_cli_prints_the_read_as_json(self):
        status, stdout, stderr = self.invoke("gh", "read", ENDPOINT)
        self.assertEqual((status, stderr), (0, ""))
        self.assertEqual(json.loads(stdout), {"number": 1, "state": "open"})


class BoardWalkTests(GhTestCase):
    """Simulate the broker's gh with an HTTP envelope per --include response."""

    def walk(self, *, count=315, last=True, broken=False, remaining=4900, throttle=False):
        self.calls = []
        self.rows = [{"id": i, "body": "HTTP/2 200 OK\n\n[]"} for i in range(count)]

        def response(page):
            final = (count + 99) // 100
            links = []
            if page < final:
                root = "https://api.github.com/repositories/123/issues/42/comments?per_page=100"
                links.append(f'<{root}&page={page + 1}>; rel="next"')
                if last:
                    links.append(f'<{root}&page={final}>; rel="last"')
            headers = (f"HTTP/2 200 OK\r\nX-RateLimit-Remaining: {remaining}\r\n"
                       f"Link: {', '.join(links)}\r\n\r\n")
            return headers + json.dumps(self.rows[(page - 1) * 100:page * 100])

        def run(command):
            self.calls.append(command)
            page = int(command[-1].split("&page=")[1])
            if "--paginate" in command:
                self.assertEqual(page, 2)
                self.assertIn("--include", command)
                if throttle:
                    output = "HTTP/2 429 Too Many Requests\nRetry-After: 80\n\n{}"
                else:
                    pages = range(page, (count + 99) // 100 + 1)
                    output = "\n".join(map(response, pages))
                    if broken:
                        output = output[:-1]
            else:
                output = response(page)
            return subprocess.CompletedProcess(command, 0, stdout=output)

        scope = self.id()
        reader = partial(gh.read, operation="pulse", run=run, scope=scope)
        return _board_comments(reader, "example/scratch#42", "2026-12-26T04:50:00Z")

    def test_many_pages_use_two_processes_and_charge_every_page(self):
        rows, gap = self.walk()
        self.assertEqual((rows, gap), (self.rows, None))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(gh._credential(self.id()).deltas()["pulse"]["requests"], 4)

    def test_a_partial_cli_reply_resumes_after_the_first_page(self):
        rows, gap = self.walk(broken=True)
        self.assertEqual((rows, gap), (self.rows, None))
        self.assertEqual(sum(cmd[-1].endswith("&page=1") for cmd in self.calls), 1)

    def test_unknown_length_does_not_start_an_unbounded_walk(self):
        rows, gap = self.walk(last=False)
        self.assertEqual((rows, gap), (self.rows, None))
        self.assertFalse(any("--paginate" in cmd for cmd in self.calls))

    def test_over_cap_keeps_a_partial_read_with_a_gap(self):
        rows, gap = self.walk(count=1100)
        self.assertIn("truncated", gap)
        self.assertEqual(rows, self.rows[:1000])
        self.assertFalse(any("--paginate" in cmd for cmd in self.calls))

    def test_throttled_tail_never_claims_an_answered_board(self):
        rows, gap = self.walk(throttle=True)
        self.assertEqual(rows, self.rows[:100])
        self.assertIn("throttled", gap)
        self.assertEqual(len(self.calls), 2)

    def test_a_shared_reserve_blocks_the_whole_tail(self):
        rows, gap = self.walk(remaining=100)
        self.assertIn("reserve", gap)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(rows, self.rows[:100])

    def test_stats_disclose_only_fixed_operation_labels(self):
        error = io.StringIO()
        with patch.object(gh, "_MEASURE", True), patch.object(gh, "_TIMINGS", {}), \
                patch.object(subprocess, "run"), redirect_stderr(error):
            gh._run(["gh", "api", "/repos/private/name/issues/42/comments?since=private"])
            gh._report()
        self.assertIn("issues=1 calls/", error.getvalue())
        self.assertNotIn("private", error.getvalue())


class ChecksRollupTests(GhTestCase):
    def test_one_batched_query_carries_every_check(self):
        self.seed(graphql=[rollup_response("SUCCESS", [CHECK, STATUS_OK])])
        result = gh.checks(REPOSITORY, 7)
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(self.state()["queries"],
                         [{"owner": "example", "name": "scratch", "number": 7}])
        self.assertEqual(result["state"], "success")
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["failing"], ())
        self.assertEqual(result["sha"], "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432")
        self.assertEqual(result["rate_limit"]["remaining"], 4953)

    def test_failure_names_the_failing_checks(self):
        self.seed(graphql=[rollup_response("FAILURE", [CHECK, FAILED])])
        result = gh.checks(REPOSITORY, 7)
        self.assertEqual(result["state"], "failure")
        self.assertEqual(result["failing"], ("unit-fast",))
        self.assertEqual(gh.STATES[result["state"]], 1)

    def test_a_running_check_run_is_pending_and_not_failing(self):
        self.seed(graphql=[rollup_response("PENDING", [CHECK, RUNNING])])
        result = gh.checks(REPOSITORY, 7)
        self.assertEqual(result["state"], "pending")
        self.assertEqual(result["failing"], ())
        self.assertEqual(gh.STATES[result["state"]], 3)

    def test_no_checks_yet_is_pending_and_an_error_is_not_green(self):
        self.seed(graphql=[rollup_response("SUCCESS", [], total=0),
                           {"errors": [{"message": "secret API text"}]}])
        self.assertEqual(gh.checks(REPOSITORY, 7)["state"], "pending")
        with self.assertRaises(ValueError) as caught:
            gh.checks(REPOSITORY, 7)
        # The refusal is fixed text: raw API output never reaches the reader.
        self.assertNotIn("secret API text", str(caught.exception))

    def test_a_missing_pull_request_refuses_with_fixed_text(self):
        self.seed(graphql=[{"data": {"repository": {"pullRequest": None}}}])
        with self.assertRaisesRegex(ValueError, "example/scratch#7 was not found"):
            gh.checks(REPOSITORY, 7)

    def test_bad_arguments_are_refused_before_any_gh_call(self):
        for repository in ("../bad", "example/scratch/extra", ""):
            with self.subTest(repository=repository), self.assertRaises(ValueError):
                gh.checks(repository, 7)
        for number in (0, -1, True, "7", None):
            with self.subTest(number=number), self.assertRaises(ValueError):
                gh.checks(REPOSITORY, number)  # type: ignore[arg-type]
        self.assertEqual(self.calls(), [])

    def test_the_cli_prints_one_line_and_maps_the_exit_code(self):
        self.seed(graphql=[rollup_response("SUCCESS", [CHECK]),
                           rollup_response("FAILURE", [FAILED])])
        status, stdout, stderr = self.invoke("gh", "checks", REPOSITORY, "7")
        self.assertEqual((status, stderr), (0, ""))
        self.assertEqual(stdout, "example/scratch#7 9f8e7d6c success  1 checks\n")
        status, stdout, _ = self.invoke("gh", "checks", REPOSITORY, "7", "--json")
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(stdout)["failing"], ["unit-fast"])


class WatchTests(GhTestCase):
    def run_watch(self, start=1000.0, **arguments):
        slept, clock = [], [start]

        def sleep(seconds):
            slept.append(seconds)
            clock[0] += seconds

        rollup = gh.watch(REPOSITORY, 7, sleep=sleep, clock=lambda: clock[0], **arguments)
        return rollup, slept

    def test_watch_polls_at_the_interval_and_stops_on_a_terminal_state(self):
        self.seed(graphql=[rollup_response("PENDING", [RUNNING]),
                           rollup_response("PENDING", [RUNNING]),
                           rollup_response("SUCCESS", [CHECK])])
        rollup, slept = self.run_watch()
        self.assertEqual(rollup["state"], "success")
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(slept, [60.0, 60.0])

    def test_watch_stops_at_the_timeout_without_a_tight_loop(self):
        self.seed(graphql=[rollup_response("PENDING", [RUNNING]) for _ in range(6)])
        rollup, slept = self.run_watch(timeout=150.0)
        self.assertEqual(rollup["state"], "pending")
        self.assertEqual(len(self.calls()), 4)  # 0 s, 60 s, 120 s, then the 150 s deadline
        self.assertEqual(slept, [60.0, 60.0, 30.0])
        self.assertTrue(all(seconds >= 30 for seconds in slept))

    def test_an_exhausted_rate_limit_waits_for_the_reported_reset(self):
        self.seed(graphql=[rollup_response("PENDING", [RUNNING], remaining=0),
                           rollup_response("SUCCESS", [CHECK])])
        _, slept = self.run_watch(start=RESET_EPOCH - 900)
        # resetAt is 900 s after the injected clock, so the wait is the reset, not the interval.
        self.assertEqual(slept, [900.0])

    def test_a_long_reset_is_bounded_by_the_timeout(self):
        self.seed(graphql=[rollup_response("PENDING", [RUNNING], remaining=0)] * 3)
        rollup, slept = self.run_watch(start=RESET_EPOCH - 3600, timeout=300.0)
        self.assertEqual(rollup["state"], "pending")
        self.assertEqual(slept, [300.0])
        self.assertEqual(len(self.calls()), 2)

    def test_watch_refuses_a_nonfinite_or_nonpositive_interval_or_timeout_before_any_gh_call(self):
        for arguments in ({"interval": 0}, {"interval": -1}, {"timeout": 0}, {"interval": True},
                          {"interval": float("nan")}, {"interval": float("inf")},
                          {"timeout": float("nan")}, {"timeout": float("inf")}):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                gh.watch(REPOSITORY, 7, sleep=lambda _seconds: None, clock=lambda: 0.0,
                         **arguments)  # type: ignore[arg-type]
        self.assertEqual(self.calls(), [])


class RefusingSeam:
    """A ``gh`` that will not send GraphQL (exit 4) and answers REST with one empty page."""

    def __init__(self):
        self.calls = []

    def __call__(self, command, text=""):
        self.calls.append(list(command))
        if command[-1] == "graphql":
            return subprocess.CompletedProcess(command, 4, "",
                                               "gh: set the GH_TOKEN environment variable.\n")
        return subprocess.CompletedProcess(command, 0, "HTTP/2.0 200\n\n[]", "")

    def graphql(self):
        return sum(call[-1] == "graphql" for call in self.calls)


class GraphQLProbeTests(GhTestCase):
    def test_after_a_successful_probe_queries_can_run_together(self):
        gate = threading.Barrier(2, timeout=3)
        calls = []

        def send(command, text):
            calls.append(text)
            if len(calls) > 1:
                gate.wait()
            return subprocess.CompletedProcess(command, 0, stdout='{"data":{}}')

        def query(_):
            return gh._graphql("query { __typename }", {}, "test", run=None, operation=None,
                               control=False, scope=self.id())

        with patch.object(gh, "_run", send), ThreadPoolExecutor(max_workers=2) as pool:
            query(0)
            self.assertEqual(len(list(pool.map(query, (1, 2)))), 2)

    """A ``gh`` that refuses GraphQL is probed once, never once per reader."""

    def test_a_probe_with_a_custom_seam_still_never_repeats(self):
        seam = RefusingSeam()
        batch = gh.RepositoryBatch(REPOSITORY, run=seam)
        with self.assertRaises(gh.GraphQLRefused):
            batch._query("query { viewer { login } }", {}, "label")
        self.assertTrue(batch._graphql_refused)
        gh._NO_GRAPHQL.clear()  # even with no memory of the seam, this batch has its own
        with self.assertRaises(gh.GraphQLRefused):
            batch._query("query { viewer { login } }", {}, "label")
        self.assertEqual(seam.graphql(), 1)

    def test_one_probe_answers_every_batch_and_commit_date_of_the_process(self):
        seam = RefusingSeam()
        since = datetime.fromisoformat("2026-12-10T00:00:00+00:00")
        with patch.object(gh, "_run", seam):
            for _ in range(2):
                batch = gh.RepositoryBatch(REPOSITORY)
                batch.pulls(since, 1)
                batch.open_pulls(1)
                batch.files([1, 2], 1)
            gh.commit_dates(REPOSITORY, ["a" * 40])
        self.assertEqual(seam.graphql(), 1)
        self.assertTrue(gh._GRAPHQL_PROBED[gh._cache_scope(None)])

    def test_readers_that_start_together_still_probe_once(self):
        seam = RefusingSeam()
        since = datetime.fromisoformat("2026-12-10T00:00:00+00:00")
        with patch.object(gh, "_run", seam):
            batches = [gh.RepositoryBatch(REPOSITORY) for _ in range(4)]
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda batch: batch.pulls(since, 1), batches))
        self.assertEqual(seam.graphql(), 1)


class ImmutableReadTests(GhTestCase):
    """A content-addressed read is answered from the cache, with no round trip at all."""

    SHA = "a" * 40

    def endpoint(self):
        return f"/repos/{REPOSITORY}/git/commits/{self.SHA}"

    def test_a_cached_commit_is_served_without_a_revalidation(self):
        self.assertEqual(gh.read(self.endpoint()), {"number": 1, "state": "open"})
        spent = len(self.calls())
        self.assertEqual(gh.read(self.endpoint()), {"number": 1, "state": "open"})
        self.assertEqual(len(self.calls()), spent)
        self.assertEqual(gh.STATS["304"], 1)

    def test_a_commit_never_read_before_is_still_fetched(self):
        self.assertEqual(gh.read(self.endpoint()), {"number": 1, "state": "open"})
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(gh.STATS["200"], 1)

    def test_a_mutable_endpoint_still_revalidates(self):
        gh.read(ENDPOINT)
        spent = len(self.calls())
        gh.read(ENDPOINT)
        self.assertEqual(len(self.calls()), spent + 1)

    def test_a_merged_pull_requests_files_are_final_and_read_once(self):
        # A GraphQL-refusing host falls back to the file pages, which are final
        # for a merged pull request and so never asked for a second time.
        self.seed(body=[{"filename": "src/a.py"}], graphql=[], graphql_exit=4)
        listing = {7: ([{"filename": "src/a.py"}], True)}
        self.assertEqual(gh.RepositoryBatch(REPOSITORY).files([7], 1, immutable={7}), listing)
        spent = len(self.calls())
        self.assertEqual(gh.RepositoryBatch(REPOSITORY).files([7], 1, immutable={7}), listing)
        self.assertEqual(len(self.calls()), spent)

    def test_an_open_pull_requests_files_are_still_revalidated(self):
        self.seed(body=[{"filename": "src/a.py"}], graphql=[], graphql_exit=4)
        gh.RepositoryBatch(REPOSITORY).files([7], 1)
        spent = len(self.calls())
        gh.RepositoryBatch(REPOSITORY).files([7], 1)
        self.assertEqual(len(self.calls()), spent + 1)


class CheckSeam:
    """A ``gh`` answering one GraphQL check query, or refusing it and answering REST."""

    def __init__(self, graphql=None, *, rest=None, hang=0.0):
        self.graphql, self.rest, self.hang = graphql, rest, hang
        self.queries, self.gets = [], []
        self.lock = threading.Lock()

    def __call__(self, command, text=""):
        if command[-1] == "graphql":
            with self.lock:
                self.queries.append(json.loads(text)["query"])
            if self.graphql is None:
                return subprocess.CompletedProcess(command, 4, "", "refused")
            body = self.graphql
            return subprocess.CompletedProcess(command, int("errors" in body), json.dumps(body), "")
        with self.lock:
            self.gets.append(command[-1])
        time.sleep(self.hang)
        return subprocess.CompletedProcess(
            command, 0, "HTTP/2.0 200\n\n" + json.dumps(self.rest(command[-1])), "")


def check_run(name, conclusion, *, at="2026-12-10T10:00:00Z", status="COMPLETED", workflow=11):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion,
            "startedAt": at, "completedAt": at if status == "COMPLETED" else None,
            "checkSuite": {"app": {"slug": "github-actions"},
                           "workflowRun": {"workflow": {"databaseId": workflow, "name": "Tests"}}}}


def checked_commit(sha, state, *nodes, more=False):
    return {"oid": sha, "statusCheckRollup": {
        "state": state, "contexts": {"pageInfo": {"hasNextPage": more}, "nodes": list(nodes)}}}


class BranchCheckTests(GhTestCase):
    SHA, OTHER = "a" * 40, "b" * 40

    def read_checks(self, refs, seam, seconds=30.0):
        # A budget is kept per credential scope for the process, so each test has its own.
        return gh.branch_checks(refs, deadline=time.monotonic() + seconds, run=seam,
                                scope=self.id())

    def test_one_query_reads_every_repository_and_a_failed_alias_leaves_the_rest(self):
        legacy = {"__typename": "StatusContext", "context": "cla", "state": "SUCCESS",
                  "createdAt": "2026-12-10T09:00:00Z"}
        commit = checked_commit(self.SHA, "SUCCESS", check_run("unit", "SUCCESS"), legacy)
        seam = CheckSeam({"data": {"rateLimit": {"cost": 1, "remaining": 4999},
                                   "r0": {"c0": {"target": commit}, "c1": None}, "r1": None},
                          "errors": [{"path": ["r1"], "message": "not found"}]})
        answers = self.read_checks([("org/app", "main"), ("org/app", "release/1/gone"),
                                    ("org/private", self.OTHER), ("not a repo", "main")], seam)
        self.assertEqual(len(seam.queries), 1)
        main_head = answers["org/app", "main"]
        self.assertEqual((main_head.sha, main_head.state, main_head.complete),
                         (self.SHA, "SUCCESS", True))
        self.assertEqual([(c.kind, c.app_slug, c.workflow_id, c.name) for c in main_head.contexts],
                         [("check_run", "github-actions", "11", "unit"), ("status", "", "", "cla")])
        for key in (("org/app", "release/1/gone"), ("org/private", self.OTHER),
                    ("not a repo", "main")):
            with self.subTest(key=key):
                self.assertEqual((answers[key].state, answers[key].complete), (None, False))
        self.assertEqual((answers["org/private", self.OTHER].branch,
                          answers["org/private", self.OTHER].sha), ("", self.OTHER))

    def test_a_truncated_or_partly_denied_list_proves_red_but_never_green(self):
        green, red = check_run("unit", "SUCCESS"), check_run("lint", "FAILURE")
        seam = CheckSeam({"data": {"r0": {
            "c0": checked_commit(self.SHA, "SUCCESS", green, more=True),
            "c1": checked_commit(self.OTHER, "FAILURE", red, more=True),
            "c2": checked_commit("c" * 40, "SUCCESS", green, None)}},
            "errors": [{"path": ["r0", "c2", "statusCheckRollup"], "message": "denied"}]})
        answers = self.read_checks(
            [("org/app", self.SHA), ("org/app", self.OTHER), ("org/app", "c" * 40)], seam)
        self.assertEqual([(a.state, a.complete) for a in answers.values()],
                         [(None, False), ("FAILURE", False), (None, False)])

    def test_cancelled_and_stale_runs_are_neither_red_nor_green(self):
        cancelled, stale = check_run("e2e", "CANCELLED"), check_run("docs", "STALE")
        seam = CheckSeam({"data": {"r0": {
            "c0": checked_commit(self.SHA, "FAILURE", cancelled, stale,
                                 check_run("skipped", "SKIPPED")),
            "c1": checked_commit(self.OTHER, "FAILURE", cancelled,
                                 check_run("unit", "TIMED_OUT", at="2026-12-10T11:00:00Z"),
                                 check_run("lint", "FAILURE", at="2026-12-10T08:00:00Z"))}}})
        answers = self.read_checks([("org/app", self.SHA), ("org/app", self.OTHER)], seam)
        quiet, red = answers.values()
        self.assertEqual((quiet.state, quiet.failing, quiet.observed_red_at), (None, (), None))
        self.assertEqual([c.state for c in quiet.contexts], [None, None, "SUCCESS"])
        self.assertEqual((red.state, red.failing, red.observed_red_at),
                         ("FAILURE", ("unit", "lint"), "2026-12-10T08:00:00Z"))

    def rest(self, endpoint):
        path = endpoint.split("?")[0]
        sha = self.SHA if "/heads/" in path else path.split("/")[-2]
        if path.endswith("/status"):
            return {"sha": sha, "state": "failure", "total_count": 1,
                    "statuses": [{"context": "deploy", "state": "failure",
                                  "updated_at": "2026-12-10T09:00:00Z"}]}
        return {"total_count": 1, "check_runs": [
            {"name": "unit", "status": "completed", "conclusion": "success",
             "app": {"slug": "github-actions"}, "completed_at": "2026-12-10T10:00:00Z"}]}

    def test_a_refused_host_reads_both_surfaces_of_one_sha_under_a_hard_cap(self):
        seam = CheckSeam(rest=self.rest)
        refs = [("org/app", "release/1/main")] + [("org/app", f"{n:040x}") for n in range(1, 10)]
        answers = self.read_checks(refs, seam)
        self.assertEqual((len(seam.queries), len(seam.gets)), (1, 12))
        base = answers["org/app", "release/1/main"]
        self.assertEqual((base.sha, base.branch, base.state, base.complete, base.failing),
                         (self.SHA, "release/1/main", "FAILURE", True, ("deploy",)))
        self.assertIn(f"/repos/org/app/commits/{self.SHA}/check-runs?per_page=100", seam.gets)
        self.assertEqual(sum(answer.complete for answer in answers.values()), 6)
        self.assertEqual([answers[key].state for key in refs[6:]], [None] * 4)

    def test_a_hung_read_answers_unread_at_the_deadline(self):
        seam = CheckSeam(rest=self.rest, hang=20)
        started = time.monotonic()
        answers = self.read_checks([("org/app", n * 40) for n in "abcde"], seam, seconds=1.5)
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual({(a.state, a.complete) for a in answers.values()}, {(None, False)})
        self.assertEqual(len(seam.gets), 2)  # the two in flight; none is queued behind them

    def test_no_gh_process_outlives_the_deadline(self):
        (self.root / "gh").write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
        gh._DEADLINE.at = time.monotonic() + 1.5
        self.addCleanup(delattr, gh._DEADLINE, "at")
        started = time.monotonic()
        with self.assertRaisesRegex(ValueError, "could not complete"):
            gh._run(["gh", "api", "--hostname", "github.com", "/x"])
        self.assertLess(time.monotonic() - started, 5)


class ActivityTests(GhTestCase):
    SINCE = datetime.fromisoformat("2026-12-10T00:00:00+00:00")

    def pages(self, *pages):
        """A ``gh`` serving ``pages`` of the activity log, each linking the next."""
        calls = []

        def run(command, text=""):
            calls.append(command[-1])
            at = int(command[-1].partition("after=")[2] or 0)
            link = (f'Link: <https://api.github.com/repositories/1/activity?after={at + 1}>; '
                    'rel="next"\n' if at + 1 < len(pages) else "")
            if pages[at] is None:
                return subprocess.CompletedProcess(command, 1, "HTTP/2.0 502\n\n{}", "")
            return subprocess.CompletedProcess(
                command, 0, f"HTTP/2.0 200\n{link}\n{json.dumps(pages[at])}", "")
        return run, calls

    def event(self, number, ref="refs/heads/task/x", at="10:00", day=10, kind="push"):
        return {"id": number, "ref": ref, "before": "0" * 40, "after": f"{number:040x}",
                "activity_type": kind, "timestamp": f"2026-12-{day:02}T{at}:00Z"}

    def test_pages_are_read_back_to_the_window_and_answered_oldest_first(self):
        run, calls = self.pages(
            [self.event(5, at="12:00", kind="force_push"), self.event(4, "refs/tags/v1")],
            [self.event(3, "refs/heads/release/1/main", kind="pr_merge"), self.event(2, day=9)],
            [self.event(1, day=8)])
        batch = gh.RepositoryBatch(REPOSITORY, run=run, scope="test")
        snapshot = batch.activity(self.SINCE, 5)
        self.assertTrue(snapshot.complete)
        self.assertEqual([(r.event_id, r.ref, r.activity_type) for r in snapshot.records],
                         [("3", "release/1/main", "pr_merge"), ("5", "task/x", "force_push")])
        self.assertEqual(len(calls), 2)
        # The branch listing reads the same log, and spends nothing more on it.
        batch.branches(self.SINCE, 5)
        self.assertEqual(len(calls), 2)

    def test_a_cut_or_failed_log_is_incomplete_and_keeps_what_was_read(self):
        for pages, cap, expected in (
                (([self.event(2)], [self.event(1)]), 1, ["2"]),
                (([self.event(2)], None), 5, ["2"]),
                ((None,), 5, [])):
            with self.subTest(cap=cap, expected=expected):
                run, _ = self.pages(*pages)
                snapshot = gh.RepositoryBatch(REPOSITORY, run=run, scope="test").activity(
                    self.SINCE, cap)
                self.assertFalse(snapshot.complete)
                self.assertEqual([r.event_id for r in snapshot.records], expected)


class ReviewReadTests(GhTestCase):
    """A review list is complete only when GitHub says nobody is missing from it."""

    def test_teams_are_kept_and_a_cut_or_unnamed_request_list_is_incomplete(self):
        def node(asked, more):
            return {"mergeable": "MERGEABLE", "reviewDecision": None, "commits": {"nodes": []},
                    "reviewRequests": {"pageInfo": {"hasNextPage": more},
                                       "nodes": [{"requestedReviewer": who} for who in asked]}}

        for label, asked, more, expected in (
                ("a person and a team", [{"login": "bob"}, {"slug": "core"}], False,
                 (["bob"], ["core"], True)),
                ("more pages", [{"login": "bob"}], True, (["bob"], [], False)),
                ("a team the token cannot see", [{"login": "bob"}, None], False,
                 (["bob"], [], False))):
            with self.subTest(label):
                row = gh._review_fields(node(asked, more))
                self.assertEqual(([who["login"] for who in row["requested_reviewers"]],
                                  [team["slug"] for team in row["requested_teams"]],
                                  row["reviewers_complete"]), expected)

    def test_an_unread_open_listing_raises_rather_than_answering_no_reviews(self):
        def run(command, text=""):
            return subprocess.CompletedProcess(command, 1, "", "boom")

        with self.assertRaises(ValueError):
            gh.RepositoryBatch(REPOSITORY, run=run, scope="test").review_states(1, [1])


class PullHeadTests(GhTestCase):
    def test_graphql_rows_date_their_head_and_name_their_merge_commit(self):
        node = {"number": 7, "title": "t", "url": "u", "isDraft": False,
                "createdAt": "2026-12-10T09:00:00Z", "updatedAt": "2026-12-10T10:00:00Z",
                "closedAt": None, "mergedAt": None, "mergeCommit": {"oid": "c" * 40},
                "headRefName": "b", "headRefOid": "a" * 40, "baseRefName": "main",
                "headRepository": None, "author": None, "mergedBy": None, "mergeable": "UNKNOWN",
                "reviewDecision": None, "reviewRequests": {"nodes": []},
                "commits": {"nodes": [{"commit": {"committedDate": "2026-12-09T08:00:00Z",
                                                  "statusCheckRollup": None}}]}}
        row = gh._pull_row(node)
        self.assertEqual((row["head_committed_at"], row["head"]["sha"], row["merge_commit_sha"]),
                         ("2026-12-09T08:00:00Z", "a" * 40, "c" * 40))

    def test_rest_checks_are_read_failure_first_and_only_for_recently_active_pulls(self):
        rows = [{"number": number, "head": {"sha": letter * 40, "ref": letter},
                 "updated_at": f"2026-12-{day:02}T10:00:00Z",
                 "requested_reviewers": [{"login": "owner"}]}
                for number, letter, day in ((1, "a", 20), (2, "b", 13), (3, "c", 12))]
        calls = []

        def run(command, text=""):
            if command[-1] == "graphql":
                return subprocess.CompletedProcess(command, 4, "", "refused")
            calls.append(command[-1])
            body = rows if "/pulls?" in command[-1] else {"total_count": 1, "check_runs": [
                {"status": "completed", "conclusion": "failure"}]}
            return subprocess.CompletedProcess(command, 0, f"HTTP/2.0 200\n\n{json.dumps(body)}", "")

        found = gh.RepositoryBatch(REPOSITORY, run=run, scope="test").review_states(1, [1, 2, 3])
        self.assertEqual([found[n].get("check_state") for n in (1, 2, 3)],
                         ["FAILURE", "FAILURE", None])
        self.assertEqual(sorted(path.split("/commits/")[1] for path in calls if "/commits/" in path),
                         [f"{letter * 40}/check-runs?per_page=100" for letter in "ab"])


if __name__ == "__main__":
    unittest.main()
