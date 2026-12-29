"""GH-3: one shared budget bounds the three GitHub read meters.

Every caller here is a fake transport, so the module is exercised offline: no
test opens a connection or touches a real token. The four dashboard callers
(task flow, pulse, readiness and the pull-request checks rollup) share one
``GitHubBudget``; the tests pin its three jobs — distinguish the budgets,
reserve control capacity, and never report an incomplete read as empty.
"""
from __future__ import annotations

import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from otto import github_budget as gb
from otto.github_budget import CORE, GRAPHQL, SEARCH, GitHubBudget, Outcome, Reply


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


class Scripted:
    """A transport returning scripted replies; the last reply repeats.

    Counts every call, so a test can prove a read was refused before any
    request, or that bounded retries stopped at the cap.
    """

    def __init__(self, *replies):
        self._replies = list(replies)
        self.calls = 0
        self._lock = threading.Lock()

    def __call__(self):
        with self._lock:
            self.calls += 1
            index = min(self.calls - 1, len(self._replies) - 1)
        return self._replies[index]


def ok(remaining=None):
    headers = {} if remaining is None else {"x-ratelimit-remaining": str(remaining)}
    return Reply(200, headers, {"value": "body"})


class ReplyTests(unittest.TestCase):
    def test_parses_the_three_metering_headers_case_insensitively(self):
        reply = Reply(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1005",
                            "Retry-After": "30"})
        self.assertEqual(reply.remaining, 0)
        self.assertEqual(reply.reset_at, 1005.0)
        self.assertEqual(reply.retry_after, 30.0)

    def test_absent_or_malformed_headers_are_none_not_zero(self):
        self.assertIsNone(Reply(200, {}).remaining)
        self.assertIsNone(Reply(200, {"x-ratelimit-remaining": "n/a"}).remaining)
        self.assertIsNone(Reply(429, {"retry-after": "later"}).retry_after)

    def test_the_message_is_the_provider_text_only(self):
        self.assertEqual(Reply(403, {}, {"message": "API rate limit exceeded"}).message,
                         "API rate limit exceeded")
        self.assertEqual(Reply(403, {}).message, "")


class ClassifyTests(unittest.TestCase):
    def test_statuses_map_to_one_disposition(self):
        cases = [
            (Reply(200), gb.OK),
            (Reply(304), gb.OK),
            (Reply(403, {"x-ratelimit-remaining": "0"}), gb.EXHAUSTED),
            (Reply(403, {}, {"message": "You have exceeded a secondary rate limit"}), gb.THROTTLED),
            (Reply(403, {}, {"message": "API rate limit exceeded"}), gb.EXHAUSTED),
            (Reply(403, {}, {"message": "Resource not accessible by integration"}), gb.REFUSED),
            (Reply(429), gb.THROTTLED),
            (Reply(401), gb.REFUSED),
            (Reply(404), gb.REFUSED),
            (Reply(422), gb.REFUSED),
            (Reply(500), gb.TRANSIENT),
            (Reply(502), gb.TRANSIENT),
        ]
        for reply, expected in cases:
            with self.subTest(status=reply.status, expected=expected):
                self.assertEqual(gb.classify(reply), expected)

    def test_an_unrecognised_status_is_a_refusal_never_retried_on_a_hunch(self):
        self.assertEqual(gb.classify(Reply(418)), gb.REFUSED)


class BoundedRetryTests(unittest.TestCase):
    def test_a_429_honours_retry_after_then_succeeds(self):
        clock, sleep, slept = clocked()
        transport = Scripted(Reply(429, {"retry-after": "3"}), ok(4999))
        budget = GitHubBudget(sleep=sleep, clock=clock)
        result = budget.read(CORE, transport)
        self.assertTrue(result.known)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(slept, [3.0])
        self.assertEqual(transport.calls, 2)

    def test_a_secondary_throttle_without_retry_after_uses_the_backoff(self):
        clock, sleep, slept = clocked()
        reply = Reply(403, {}, {"message": "secondary rate limit; please slow down"})
        budget = GitHubBudget(sleep=sleep, clock=clock, secondary_backoff=45.0)
        result = budget.read(CORE, Scripted(reply, ok()))
        self.assertTrue(result.known)
        self.assertEqual(slept, [45.0])

    def test_retries_are_bounded_and_then_the_read_is_unknown(self):
        clock, sleep, slept = clocked()
        transport = Scripted(Reply(429, {"retry-after": "1"}))
        budget = GitHubBudget(sleep=sleep, clock=clock, max_attempts=3)
        result = budget.read(CORE, transport)
        self.assertEqual(result.status, gb.UNKNOWN)
        self.assertEqual(result.reason, gb.THROTTLED)
        self.assertEqual(result.attempts, 3)
        self.assertEqual(transport.calls, 3)
        self.assertEqual(slept, [1.0, 1.0])  # no sleep after the final attempt

    def test_the_default_secondary_backoff_is_reported_at_once_not_slept(self):
        clock, sleep, slept = clocked()
        transport = Scripted(Reply(403, {}, {"message": "secondary rate limit; please slow down"}))
        result = GitHubBudget(sleep=sleep, clock=clock).read(CORE, transport)
        self.assertEqual((result.status, result.reason), (gb.UNKNOWN, gb.THROTTLED))
        self.assertEqual((transport.calls, slept), (1, []))

    def test_the_waits_of_one_read_add_up_to_less_than_the_bound(self):
        clock, sleep, slept = clocked()
        transport = Scripted(Reply(429, {"retry-after": "40"}))
        result = GitHubBudget(sleep=sleep, clock=clock, max_wait=60.0).read(CORE, transport)
        self.assertEqual(result.status, gb.UNKNOWN)
        self.assertEqual((transport.calls, slept), (2, [40.0]))

    def test_a_transient_server_error_retries_then_gives_up(self):
        clock, sleep, slept = clocked()
        budget = GitHubBudget(sleep=sleep, clock=clock, max_attempts=2, transient_backoff=5.0)
        result = budget.read(CORE, Scripted(Reply(503)))
        self.assertEqual((result.status, result.reason), (gb.UNKNOWN, gb.TRANSIENT))
        self.assertEqual(slept, [5.0])


class ResetTests(unittest.TestCase):
    def test_only_one_probe_and_late_reply_cannot_replenish_a_window(self):
        now = [1000]
        budget = GitHubBudget(clock=lambda: now[0], max_attempts=1)
        def metered(left, reset):
            return Reply(200, {"x-ratelimit-remaining": str(left),
                               "x-ratelimit-reset": str(reset)})
        budget.read(CORE, lambda: metered(0, 1050))
        denied = lambda: self.fail("unexpected request")
        self.assertFalse(budget.read(CORE, denied).known)
        now[0] = 1050
        self.assertFalse(budget.read(CORE, denied, pages=2).known)
        def probe():
            self.assertFalse(budget.read(CORE, denied).known)
            return metered(4900, 2050)
        self.assertTrue(budget.read(CORE, probe).known)
        self.assertEqual(budget.snapshot()[CORE]["remaining"], 4900)
        budget.read(CORE, lambda: metered(4999, 2050))
        budget.read(CORE, lambda: metered(0, 1050))
        self.assertEqual(budget.snapshot()[CORE],
                         {"remaining": 4900, "reset_at": 2050, "inflight": 0})

    def test_failed_probe_is_throttled_and_other_buckets_stay_open(self):
        now = [1000]
        budget = GitHubBudget(clock=lambda: now[0])
        budget.read(CORE, lambda: Reply(200, {"x-ratelimit-remaining": "0",
                                              "x-ratelimit-reset": "1005"}))
        now[0] = 1005
        self.assertEqual(budget.read(CORE, lambda: Reply(503)).attempts, 1)
        self.assertFalse(budget.read(CORE, lambda: self.fail("second probe")).known)
        self.assertTrue(budget.read(SEARCH, lambda: ok(25)).known)
        now[0] += 60
        self.assertTrue(budget.read(CORE, lambda: ok(4500)).known)
        self.assertTrue(budget.read(CORE, lambda: ok(4499)).known)

    def test_an_exhausted_primary_limit_waits_for_the_reported_reset(self):
        clock, sleep, slept = clocked(1000.0)
        exhausted = Reply(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1005"})
        budget = GitHubBudget(sleep=sleep, clock=clock, max_wait=60.0)
        result = budget.read(CORE, Scripted(exhausted, ok(4999)))
        self.assertTrue(result.known)
        self.assertEqual(slept, [5.0])

    def test_a_reset_beyond_the_bound_is_unknown_without_sleeping(self):
        clock, sleep, slept = clocked(1000.0)
        exhausted = Reply(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "100000"})
        budget = GitHubBudget(sleep=sleep, clock=clock, max_wait=60.0)
        result = budget.read(CORE, Scripted(exhausted))
        self.assertEqual((result.status, result.reason), (gb.UNKNOWN, gb.EXHAUSTED))
        self.assertEqual(result.attempts, 1)
        self.assertEqual(slept, [])

    def test_an_exhaustion_without_a_reset_header_is_unknown(self):
        clock, sleep, slept = clocked()
        budget = GitHubBudget(sleep=sleep, clock=clock)
        result = budget.read(CORE, Scripted(Reply(403, {"x-ratelimit-remaining": "0"})))
        self.assertEqual((result.status, result.reason), (gb.UNKNOWN, gb.EXHAUSTED))
        self.assertEqual(slept, [])


class ReserveTests(unittest.TestCase):
    def test_a_walk_admits_all_pages_or_none_and_releases_them_on_error(self):
        budget = GitHubBudget(remaining={CORE: 103})

        def walk():
            self.assertEqual(budget.snapshot()[CORE]["inflight"], 3)
            self.assertEqual(budget.read(CORE, Scripted(ok())).reason, "reserve")
            raise ValueError("cut short")

        self.assertEqual(budget.read(CORE, walk, pages=4).reason, "reserve")
        with self.assertRaisesRegex(ValueError, "cut short"):
            budget.read(CORE, walk, pages=3)
        self.assertEqual(budget.snapshot()[CORE]["inflight"], 0)
        self.assertTrue(budget.read(CORE, Scripted(ok(100)), pages=3).known)

    def test_a_routine_read_stops_at_the_reserve_without_a_request(self):
        transport = Scripted(ok())
        budget = GitHubBudget(reserve={CORE: 100, SEARCH: 2, GRAPHQL: 100},
                              remaining={CORE: 100})
        result = budget.read(CORE, transport)
        self.assertEqual((result.status, result.reason), (gb.UNKNOWN, "reserve"))
        self.assertEqual(transport.calls, 0)

    def test_a_control_read_may_spend_the_reserve(self):
        transport = Scripted(ok(99))
        budget = GitHubBudget(reserve={CORE: 100, SEARCH: 2, GRAPHQL: 100},
                              remaining={CORE: 100})
        result = budget.read(CORE, transport, control=True)
        self.assertTrue(result.known)
        self.assertEqual(transport.calls, 1)

    def test_a_routine_read_just_above_the_reserve_proceeds(self):
        budget = GitHubBudget(reserve={CORE: 100, SEARCH: 2, GRAPHQL: 100},
                              remaining={CORE: 101})
        result = budget.read(CORE, Scripted(ok(100)))
        self.assertTrue(result.known)

    def test_zero_remaining_is_named_exhausted_even_for_a_routine_read(self):
        budget = GitHubBudget(remaining={CORE: 0})
        result = budget.read(CORE, Scripted(ok()))
        self.assertEqual((result.status, result.reason), (gb.UNKNOWN, gb.EXHAUSTED))


class ConcurrentCallerTests(unittest.TestCase):
    def test_simultaneous_callers_cannot_spend_past_the_reserve(self):
        # Five remaining, a reserve of two: at most three routine reads may be
        # in flight, and the four remaining callers are refused before any
        # request. The first three block in the transport, so the bound holds
        # whatever the scheduler does.
        entered = threading.Semaphore(0)
        release = threading.Event()

        def transport():
            entered.release()
            release.wait(timeout=5)
            return ok(5)

        budget = GitHubBudget(reserve={CORE: 2, SEARCH: 2, GRAPHQL: 2}, remaining={CORE: 5})
        with ThreadPoolExecutor(max_workers=50) as pool:
            futures = [pool.submit(budget.read, CORE, transport) for _ in range(50)]
            for _ in range(3):
                self.assertTrue(entered.acquire(timeout=5), "fewer than three readers were admitted")
            # The admitted readers have not returned, so their slots are still
            # held: a fourth cannot slip through.
            self.assertFalse(entered.acquire(timeout=0.3), "a fourth reader was admitted")
            release.set()
            results = [future.result() for future in futures]
        self.assertEqual(sum(1 for r in results if r.known), 3)
        self.assertEqual(sum(1 for r in results if not r.known), 47)
        self.assertTrue(all(r.reason == "reserve" for r in results if not r.known))


class DistinctBudgetTests(unittest.TestCase):
    def test_a_search_exhaustion_does_not_pause_a_core_read(self):
        budget = GitHubBudget(remaining={SEARCH: 0, CORE: 5000})
        search = budget.read(SEARCH, Scripted(ok()))
        self.assertEqual((search.status, search.reason), (gb.UNKNOWN, gb.EXHAUSTED))
        core = budget.read(CORE, Scripted(ok(4999)))
        self.assertTrue(core.known)

    def test_the_three_budgets_are_tracked_separately(self):
        budget = GitHubBudget()
        self.assertEqual(budget.read(CORE, Scripted(ok(5000))).payload, {"value": "body"})
        self.assertEqual(budget.read(SEARCH, Scripted(ok(25))).payload, {"value": "body"})
        self.assertEqual(budget.read(GRAPHQL, Scripted(ok(4900))).payload, {"value": "body"})
        snapshot = budget.snapshot()
        self.assertEqual(snapshot[CORE]["remaining"], 5000)
        self.assertEqual(snapshot[SEARCH]["remaining"], 25)
        self.assertEqual(snapshot[GRAPHQL]["remaining"], 4900)

    def test_a_graphql_budget_is_not_the_core_budget(self):
        budget = GitHubBudget(remaining={GRAPHQL: 0, CORE: 5000})
        self.assertEqual(budget.read(GRAPHQL, Scripted(ok())).status, gb.UNKNOWN)
        self.assertTrue(budget.read(CORE, Scripted(ok(4999))).known)


class UnknownNotTests(unittest.TestCase):
    def test_an_incomplete_read_is_unknown_and_never_an_empty_result(self):
        clock, sleep, _ = clocked()
        budget = GitHubBudget(sleep=sleep, clock=clock, max_attempts=2)
        result = budget.read(CORE, Scripted(Reply(500)))
        self.assertEqual(result.status, gb.UNKNOWN)
        self.assertFalse(result.known)
        self.assertIsNone(result.payload)
        self.assertNotIsInstance(result.payload, list)
        self.assertEqual(result.reason, gb.TRANSIENT)

    def test_a_definite_refusal_raises_rather_than_returning_unknown(self):
        transport = Scripted(Reply(404, {}, {"message": "Not Found"}))
        budget = GitHubBudget()
        with self.assertRaises(gb.GitHubBudgetError) as caught:
            budget.read(CORE, transport)
        self.assertIn("404", str(caught.exception))
        self.assertEqual(transport.calls, 1)  # a refusal is never retried


class ValidationTests(unittest.TestCase):
    def test_an_unknown_budget_or_bad_request_is_refused(self):
        budget = GitHubBudget()
        with self.assertRaises(gb.GitHubBudgetError):
            budget.read("issues", Scripted(ok()))
        with self.assertRaises(gb.GitHubBudgetError):
            budget.read(CORE, None)
        with self.assertRaises(gb.GitHubBudgetError):
            budget.read(CORE, lambda: "not a reply")

    def test_the_constructor_rejects_unusable_limits(self):
        with self.assertRaises(gb.GitHubBudgetError):
            GitHubBudget(limits={CORE: 5000})
        with self.assertRaises(gb.GitHubBudgetError):
            GitHubBudget(reserve={CORE: 99999, SEARCH: 2, GRAPHQL: 100})
        with self.assertRaises(gb.GitHubBudgetError):
            GitHubBudget(max_attempts=0)
        with self.assertRaises(gb.GitHubBudgetError):
            GitHubBudget(remaining={"issues": 5})

    def test_the_operation_map_names_one_budget_per_dashboard_caller(self):
        self.assertEqual(gb.budget_for("task-flow"), CORE)
        self.assertEqual(gb.budget_for("pulse"), CORE)
        self.assertEqual(gb.budget_for("ready"), CORE)
        self.assertEqual(gb.budget_for("pr-checks"), GRAPHQL)
        self.assertEqual(gb.budget_for("search"), SEARCH)
        with self.assertRaises(gb.GitHubBudgetError):
            gb.budget_for("teleport")


class SharedTests(unittest.TestCase):
    def test_the_process_shares_one_budget_object(self):
        original = gb._SHARED
        gb._SHARED = None
        self.addCleanup(setattr, gb, "_SHARED", original)
        first = gb.shared()
        self.assertIs(first, gb.shared())
        self.assertIsInstance(first, GitHubBudget)
        self.assertEqual(set(first.snapshot()), set(gb.BUDGETS))


class BrokerReserveTests(unittest.TestCase):
    def test_routine_and_control_have_independent_concurrency_bounds(self):
        entered = threading.Semaphore(0)
        release = threading.Event()
        ledger = GitHubBudget(broker=True, remaining={CORE: 1000}, max_attempts=1)

        def transport():
            entered.release()
            if not release.wait(5):
                raise AssertionError("fixture did not release its request")
            return ok(999)

        def should_not_run():
            self.fail("another request reached a full lane")

        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = [pool.submit(ledger.read, CORE, transport) for _ in range(7)]
            try:
                for _ in jobs:
                    self.assertTrue(entered.acquire(timeout=5))
                self.assertEqual(ledger.read(CORE, should_not_run).reason, "routine-busy")
                jobs.append(pool.submit(ledger.read, CORE, transport, control=True))
                self.assertTrue(entered.acquire(timeout=5))
                self.assertEqual(ledger.read(CORE, should_not_run, control=True).reason,
                                 "control-busy")
            finally:
                release.set()
            self.assertTrue(all(job.result(timeout=5).known for job in jobs))

    def test_an_active_reset_probe_also_excludes_control_traffic(self):
        now = [101]
        ledger = GitHubBudget(broker=True, clock=lambda: now[0], max_attempts=1)
        ledger.read(CORE, Scripted(Reply(200, {"x-ratelimit-remaining": "100",
                                             "x-ratelimit-reset": "102"})))
        ledger.read(CORE, Scripted(Reply(200, {"x-ratelimit-remaining": "4999",
                                             "x-ratelimit-reset": "3702"})), control=True)
        self.assertEqual(ledger.snapshot()[CORE]["reset_at"], 102)
        now[0] = 102

        def probe():
            def should_not_run():
                self.fail("interleaved request during reset probe")

            self.assertEqual(ledger.read(CORE, should_not_run, control=True).reason,
                             gb.EXHAUSTED)
            return Reply(200, {"x-ratelimit-remaining": "4900",
                               "x-ratelimit-reset": "3702"})

        self.assertTrue(ledger.read(CORE, probe).known)
        self.assertEqual(ledger.snapshot()[CORE]["remaining"], 4900)

    def test_missing_metering_cannot_extend_the_routine_allowance(self):
        ledger = GitHubBudget(broker=True, remaining={CORE: 102})
        transport = Scripted(ok())
        self.assertTrue(ledger.read(CORE, transport).known)
        self.assertTrue(ledger.read(CORE, transport).known)
        self.assertEqual(ledger.read(CORE, transport).reason, "reserve")
        self.assertTrue(ledger.read(CORE, transport, control=True).known)
        self.assertEqual(ledger.snapshot()[CORE]["remaining"], 99)


if __name__ == "__main__":
    unittest.main()
