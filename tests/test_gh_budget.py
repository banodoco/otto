"""R finding 3: the dashboard reads are admitted against one shared budget.

``otto/gh.py`` is the production GitHub read seam — the REST ``read`` (task
flow, pulse, readiness, a search) and the GraphQL ``checks`` rollup (the
pull-request checks). These tests prove that seam routes through
``otto/github_budget.py``, credential-partitioned so one token never spends
another's quota, and that:

* every named dashboard operation is admitted against its own budget and its
  reads and upstream requests are counted per operation;
* a routine read stops at the reserve without spending, and a control read may
  spend it;
* an incomplete read is :class:`otto.gh.GitHubUnavailable` — never an empty
  body, and never cached;
* distinct issues are distinct measured requests; and
* the direct verified send lookup never consults the budget (proved where it
  lives, in ``tests/test_send.py``).

Every caller here is a scripted ``gh`` subprocess seam or an in-process budget,
so no test opens a connection or reads a real token.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from otto import gh, github_budget as gb

ETAG = '"v1"'
SCOPE_A = "ctx-token-a"
SCOPE_B = "ctx-token-b"
ENDPOINT = "/repos/example/scratch/issues/1"
REPOSITORY = "example/scratch"


def clocked(start=1000.0):
    """A fake clock and sleep; sleeping advances time instead of waiting."""
    now = [start]
    slept: list[float] = []

    def clock():
        return now[0]

    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds

    return clock, sleep, slept


def _completed(stdout, returncode=0):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr="")


def rest(payload=None, *, status=200, etag=ETAG, remaining=None, reset=None):
    """One `gh api -i` REST reply, with GitHub's metering headers."""
    lines = [f"HTTP/2.0 {status}"]
    if remaining is not None:
        lines.append(f"x-ratelimit-remaining: {remaining}")
    if reset is not None:
        lines.append(f"x-ratelimit-reset: {reset}")
    if etag:
        lines.append(f"etag: {etag}")
    body = "" if payload is None else json.dumps(payload)
    return _completed("\n".join(lines) + "\n\n" + body, 0 if status == 200 else 1)


def rollup_response(remaining=4953):
    """One GraphQL answer carrying the rollup and the reported point budget."""
    contexts = [{"__typename": "CheckRun", "name": "unit", "status": "COMPLETED",
                 "conclusion": "SUCCESS"}]
    rollup = {"state": "SUCCESS", "contexts": {"totalCount": 1, "nodes": contexts}}
    pull = {"number": 7, "headRefOid": "abcdef", "state": "OPEN", "merged": False,
            "commits": {"nodes": [{"commit": {"statusCheckRollup": rollup}}]}}
    return {"data": {"rateLimit": {"cost": 1, "remaining": remaining,
                                   "resetAt": "2026-12-10T12:00:00Z"},
                     "repository": {"pullRequest": pull}}}


class GhRun:
    """The ``gh`` subprocess seam: a queue of scripted REST and GraphQL answers."""

    def __init__(self, rest_replies=(), graphql=()):
        self.rest = list(rest_replies)
        self.graphql = list(graphql)
        self.calls: list[list[str]] = []

    def __call__(self, command, text=""):
        self.calls.append(list(command))
        if command[-1] == "graphql":
            return _completed(json.dumps(self.graphql.pop(0)))
        return self.rest.pop(0)


class GhBudgetTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        environment = patch.dict(os.environ, {
            "XDG_CACHE_HOME": str(Path(self.tmp.name) / "cache"),
            "OTTO_GH_CACHE": "1",
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.enterContext(patch.dict(gh.STATS, {"304": 0, "200": 0}))
        self._saved = dict(gb._CREDENTIALS)
        gb._CREDENTIALS.clear()
        self.addCleanup(self._restore_credentials)

    def _restore_credentials(self):
        gb._CREDENTIALS.clear()
        gb._CREDENTIALS.update(self._saved)

    def ledger(self, scope, **budget_kwargs):
        """Install one scripted budget for ``scope`` in the process registry."""
        ledger = gb.CredentialBudget(scope, budget=gb.GitHubBudget(**budget_kwargs))
        gb._CREDENTIALS[scope] = ledger
        return ledger

    def cache_entries(self):
        directory = gh.cache_dir()
        return sorted(path.name for path in directory.glob("*.json")) if directory.exists() else []


class CredentialPartitionTests(GhBudgetTestCase):
    def test_one_budget_per_credential_never_shared(self):
        first = self.ledger(SCOPE_A, remaining={gb.CORE: 5000})
        second = self.ledger(SCOPE_B, remaining={gb.CORE: 5000})
        self.assertIs(gh._credential(SCOPE_A), first)
        self.assertIs(gh._credential(SCOPE_B), second)
        self.assertIsNot(first, second)

    def test_a_read_under_one_token_never_spends_another_tokens_bucket(self):
        first = self.ledger(SCOPE_A, remaining={gb.CORE: 5000})
        second = self.ledger(SCOPE_B, remaining={gb.CORE: 5000})
        run = GhRun(rest_replies=[rest({"n": 1}, remaining=2)])
        self.assertEqual(gh.read(ENDPOINT, run=run, operation="pulse", scope=SCOPE_A),
                         {"n": 1})
        self.assertEqual(first.budget.snapshot()[gb.CORE]["remaining"], 2)
        self.assertEqual(second.budget.snapshot()[gb.CORE]["remaining"], 5000)
        self.assertEqual(second.deltas()["pulse"]["reads"], 0)


class CallerRoutingTests(GhBudgetTestCase):
    def test_each_dashboard_operation_routes_through_its_budget(self):
        ledger = self.ledger(SCOPE_A, remaining={gb.CORE: 5000, gb.GRAPHQL: 5000})
        run = GhRun(
            rest_replies=[rest({"n": 1}, remaining=4999),
                          rest({"n": 2}, remaining=4998),
                          rest({"n": 3}, remaining=4997)],
            graphql=[rollup_response(remaining=4949)])
        for operation in ("task-flow", "pulse", "ready"):
            gh.read(ENDPOINT, run=run, operation=operation, scope=SCOPE_A)
        rollup = gh.checks(REPOSITORY, 7, run=run, operation="pr-checks", scope=SCOPE_A)
        self.assertEqual(rollup["state"], "success")
        deltas = ledger.deltas()
        self.assertEqual({name: deltas[name]["reads"] for name in gb.OPERATION_BUDGET},
                         {"task-flow": 1, "pulse": 1, "ready": 1, "pr-checks": 1,
                          "branch-tips": 0, "pulse-graphql": 0, "search": 0})
        self.assertEqual(deltas["pulse"]["requests"], 1)
        # The three REST operations spend the core budget, the rollup GraphQL.
        snapshot = ledger.budget.snapshot()
        self.assertEqual(snapshot[gb.CORE]["remaining"], 4997)
        self.assertEqual(snapshot[gb.GRAPHQL]["remaining"], 4949)

    def test_search_spends_the_search_bucket_not_core(self):
        ledger = self.ledger(SCOPE_A, remaining={gb.CORE: 5000, gb.SEARCH: 500})
        run = GhRun(rest_replies=[rest({"items": []}, remaining=499)])
        gh.read("/search/issues?q=repo%3Aexample%2Fscratch", run=run,
                operation="search", scope=SCOPE_A)
        snapshot = ledger.budget.snapshot()
        self.assertEqual(snapshot[gb.SEARCH]["remaining"], 499)
        self.assertEqual(snapshot[gb.CORE]["remaining"], 5000)

    def test_the_dashboard_operations_are_exactly_the_graded_label_set(self):
        self.assertEqual(tuple(gh.DASHBOARD_OPERATIONS),
                         ("task-flow", "pulse", "ready", "pr-checks", "branch-tips",
                          "pulse-graphql", "search"))
        run = GhRun(rest_replies=[rest({"n": 1})])
        with self.assertRaises(gb.GitHubBudgetError):
            gh.read(ENDPOINT, run=run, operation="teleport", scope=SCOPE_A)


class ReserveTests(GhBudgetTestCase):
    def test_a_routine_read_stops_at_the_reserve_without_calling_gh(self):
        self.ledger(SCOPE_A, remaining={gb.CORE: gb.DEFAULT_RESERVE[gb.CORE]})
        run = GhRun()
        with self.assertRaises(gh.GitHubUnavailable) as caught:
            gh.read(ENDPOINT, run=run, operation="ready", scope=SCOPE_A)
        self.assertIn("reserve", str(caught.exception))
        self.assertEqual(run.calls, [])

    def test_a_control_read_may_spend_the_reserve(self):
        self.ledger(SCOPE_A, remaining={gb.CORE: gb.DEFAULT_RESERVE[gb.CORE]})
        run = GhRun(rest_replies=[rest({"n": 1}, remaining=99)])
        self.assertEqual(
            gh.read(ENDPOINT, run=run, operation="ready", control=True, scope=SCOPE_A),
            {"n": 1})
        self.assertEqual(len(run.calls), 1)


class UnknownNotTests(GhBudgetTestCase):
    def test_an_incomplete_read_is_unavailable_never_empty_and_never_cached(self):
        clock, sleep, _slept = clocked()
        self.ledger(SCOPE_A, remaining={gb.CORE: 5000}, sleep=sleep, clock=clock,
                    max_attempts=1)
        run = GhRun(rest_replies=[rest({"message": "API rate limit exceeded"},
                                       status=403, remaining=0)])
        with self.assertRaises(gh.GitHubUnavailable) as caught:
            gh.read(ENDPOINT, run=run, operation="task-flow", scope=SCOPE_A)
        self.assertIn("exhausted", str(caught.exception))
        self.assertEqual(self.cache_entries(), [])

    def test_a_bounded_out_rollup_is_unavailable_not_an_empty_rollup(self):
        clock, sleep, _slept = clocked()
        self.ledger(SCOPE_A, remaining={gb.GRAPHQL: 5000}, sleep=sleep, clock=clock,
                    max_attempts=1)

        def run(command, text=""):
            # A failed `gh` (non-zero exit) is transient; one bounded attempt
            # gives up rather than returning an empty rollup.
            return _completed("", 91)

        with self.assertRaises(gh.GitHubUnavailable):
            gh.checks(REPOSITORY, 7, run=run, operation="pr-checks", scope=SCOPE_A)


class CommitDateTests(GhBudgetTestCase):
    @staticmethod
    def answer(found, remaining=4900):
        return {"data": {"rateLimit": {"cost": 1, "remaining": remaining,
                                       "resetAt": "2026-12-10T12:00:00Z"},
                         "repository": found}}

    def test_a_hundred_commits_cost_one_graphql_request(self):
        shas = [f"{number:040x}" for number in range(101)]
        ledger = self.ledger(SCOPE_A, remaining={gb.CORE: 5000, gb.GRAPHQL: 5000})
        run = GhRun(graphql=[
            self.answer({f"c{index}": {"committedDate": "2026-12-10T10:00:00Z"} for index in range(100)}),
            self.answer({"c0": None}, remaining=4899)])
        dates = gh.commit_dates(REPOSITORY, shas, run=run, operation="branch-tips", scope=SCOPE_A)
        self.assertEqual(len(run.calls), 2)
        # A commit the repository no longer holds is absent, never dated by guess.
        self.assertEqual(sorted(dates), shas[:100])
        snapshot = ledger.budget.snapshot()
        self.assertEqual((snapshot[gb.CORE]["remaining"], snapshot[gb.GRAPHQL]["remaining"]), (5000, 4899))

    def test_a_rejected_query_and_a_non_sha_are_refused(self):
        run = GhRun(graphql=[{"errors": [{"message": "no"}]}])
        with self.assertRaisesRegex(ValueError, "rejected"):
            gh.commit_dates(REPOSITORY, ["a" * 40], run=run)
        with self.assertRaisesRegex(ValueError, "not a commit sha"):
            gh.commit_dates(REPOSITORY, ['x") { id }'], run=run)
        self.assertEqual(len(run.calls), 1)


class DeltaTests(GhBudgetTestCase):
    def test_distinct_issues_are_distinct_measured_requests(self):
        ledger = self.ledger(SCOPE_A, remaining={gb.CORE: 5000})
        run = GhRun(rest_replies=[rest({"n": n}, remaining=4999 - n) for n in range(3)])
        for n in range(3):
            gh.read(f"/repos/example/scratch/issues/{n + 1}", run=run,
                    operation="pulse", scope=SCOPE_A)
        deltas = ledger.deltas()["pulse"]
        self.assertEqual((deltas["reads"], deltas["requests"]), (3, 3))
        self.assertEqual(len(run.calls), 3)
        self.assertEqual(ledger.budget.snapshot()[gb.CORE]["remaining"], 4997)

    def test_a_repeated_warm_read_revalidates_for_free(self):
        ledger = self.ledger(SCOPE_A, remaining={gb.CORE: 5000})
        seed = GhRun(rest_replies=[rest({"n": 1}, remaining=4999)])
        gh.read(ENDPOINT, run=seed, operation="ready", scope=SCOPE_A)
        warm = GhRun(rest_replies=[rest(status=304, etag=ETAG)])
        self.assertEqual(gh.read(ENDPOINT, run=warm, operation="ready", scope=SCOPE_A),
                         {"n": 1})
        self.assertIn("If-None-Match: " + ETAG, warm.calls[0])
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (1, 1))
        # The revalidation is one measured request and did not redownload.
        self.assertEqual(ledger.deltas()["ready"], {"reads": 2, "requests": 2})


class PlainPathTests(GhBudgetTestCase):
    def test_without_an_operation_the_read_is_unbudgeted(self):
        run = GhRun(rest_replies=[rest({"n": 1})])
        self.assertEqual(gh.read(ENDPOINT, run=run), {"n": 1})
        self.assertEqual(gb._CREDENTIALS, {})
        self.assertEqual(run.calls[0][-1], ENDPOINT)


class CrossTokenCacheTests(GhBudgetTestCase):
    def test_a_second_credential_never_reuses_the_first_validator_or_body(self):
        self.ledger(SCOPE_A, remaining={gb.CORE: 5000})
        self.ledger(SCOPE_B, remaining={gb.CORE: 5000})
        seed = GhRun(rest_replies=[rest({"who": "a"}, remaining=4999)])
        self.assertEqual(
            gh.read(ENDPOINT, run=seed, operation="task-flow", scope=SCOPE_A),
            {"who": "a"})
        # token-b holds no validator of its own, so it must send none: a real
        # server answers the cold read 200, never scope A's cached body.
        warm = GhRun(rest_replies=[rest({"who": "b"}, etag='"b"', remaining=4999)])
        self.assertEqual(
            gh.read(ENDPOINT, run=warm, operation="task-flow", scope=SCOPE_B),
            {"who": "b"})
        self.assertNotIn("If-None-Match", " ".join(warm.calls[0]))
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (0, 2))
        # One cache partition per credential.
        self.assertEqual(len(self.cache_entries()), 2)

    def test_the_same_credential_still_revalidates_its_own_entry(self):
        self.ledger(SCOPE_A, remaining={gb.CORE: 5000})
        seed = GhRun(rest_replies=[rest({"n": 1}, remaining=4999)])
        gh.read(ENDPOINT, run=seed, operation="pulse", scope=SCOPE_A)
        warm = GhRun(rest_replies=[rest(status=304, etag=ETAG)])
        self.assertEqual(gh.read(ENDPOINT, run=warm, operation="pulse", scope=SCOPE_A),
                         {"n": 1})
        self.assertIn("If-None-Match: " + ETAG, warm.calls[0])
        self.assertEqual((gh.STATS["304"], gh.STATS["200"]), (1, 1))
        self.assertEqual(len(self.cache_entries()), 1)


if __name__ == "__main__":
    unittest.main()
