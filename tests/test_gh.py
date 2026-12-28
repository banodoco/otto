"""Otto's GitHub reads: one cached REST path and one batched checks rollup.

`gh` is always the fake below; no test touches GitHub, and the fake rejects every
command shape the module is not allowed to build.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto import gh
from otto.cli import main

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


if __name__ == "__main__":
    unittest.main()
