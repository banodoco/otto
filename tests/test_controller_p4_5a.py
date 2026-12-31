"""P4-5a focused proof: the leaf controller and its bilateral slot fence.

The subject is ``otto/controller/**`` — a package that must stay a *leaf*: it
may import nothing from ``otto.runtime`` or ``otto.cli``, because it is pinned
and deployed separately from the Otto it supervises. Every remote read below is
a real ``git ls-remote``/``fetch``/``push`` against a disposable local bare
repository in ``tmp_path``: no network, no credential, no AWS call.

What is asserted, in the order the card names it:

* **import closure** — importing ``otto.controller`` (and its submodules) in a
  fresh interpreter leaves zero ``otto.runtime.*`` and no ``otto.cli`` in
  ``sys.modules``; the check also records that ``otto.coordination`` does *not*
  hold that property, which is why the CAS primitive is re-implemented here;
* **two-host contention** — two fences race one ``(schedule_id, slot)``: exactly
  one wins and the loser is refused, cleanly, without touching the winner's row;
* **takeover uniqueness** — a new holder at a new generation is refused the same
  slot, proving ``generation`` fences *ownership* and never uniqueness;
* **crash boundaries** — a crash after reservation, after dispatch and after the
  receipt each fail closed; ``ambiguous`` never relaunches, and only a
  ``deferred_no_launch`` row carrying ``no_launch_evidence`` may be retried;
* **simulated clock replay** — weekly, ``once`` and deferred slots replay in
  ``shadow`` mode without touching production refs, and the parity diff detects
  both exact parity and an unexplained difference;
* **one role per agent** — a document whose clock and board-wake canary name the
  same agent with two different ``--role`` values is refused at load, and the
  refusal names both schedule ids and both roles (Chairman item 2, #174).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.controller.cas import (  # noqa: E402
    ControllerRefused,
    FenceConflict,
    GitCas,
    canonical_utc_slot,
    schedule_ref,
)
from otto.controller.fence import (  # noqa: E402
    AMBIGUOUS,
    COMPLETED,
    DEFERRED_NO_LAUNCH,
    DISPATCHED,
    REQUIRES_RECONCILIATION,
    RESERVED,
    GitCasScheduleFence,
    ReservationRefused,
    ScheduleSlotKey,
    SlotReservation,
)
from otto.controller.runner import (  # noqa: E402
    ScheduleSpec,
    check_wake_role_consistency,
    load_schedules,
    wake_role_conflicts,
)
from otto.controller.config import load_controller_config  # noqa: E402
from otto.controller.shadow import Decision, ShadowLedger, diff_shadow_decisions  # noqa: E402

SCHEDULE = "nightly-orchestrator"
SLOT = "2026-01-01T03:00:00Z"

IDENTITY = {
    "GIT_AUTHOR_NAME": "Controller Test",
    "GIT_AUTHOR_EMAIL": "controller@example.test",
    "GIT_COMMITTER_NAME": "Controller Test",
    "GIT_COMMITTER_EMAIL": "controller@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True,
                          check=True, env={**os.environ, **IDENTITY})


class FenceTestCase(unittest.TestCase):
    """A real bare remote, one fence per holder, no shared filesystem fencing."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        _git(self.root, "init", "--bare", "--quiet", str(self.remote))
        self.fences: list[GitCasScheduleFence] = []

    def fence(self, schedule_id: str = SCHEDULE) -> GitCasScheduleFence:
        """A *new* fence, reading the ref fresh — i.e. a different host."""
        fence = GitCasScheduleFence(str(self.remote), schedule_id)
        self.addCleanup(fence.close)
        self.fences.append(fence)
        return fence

    def ref_sha(self, schedule_id: str = SCHEDULE) -> str | None:
        result = subprocess.run(["git", "ls-remote", str(self.remote), schedule_ref(schedule_id)],
                                text=True, capture_output=True, check=True,
                                env={**os.environ, **IDENTITY})
        for line in result.stdout.splitlines():
            sha, _, name = line.partition("\t")
            if name == schedule_ref(schedule_id):
                return sha
        return None

    def claim(self, holder: str, ttl_s: float = 900.0):
        return self.fence().claim_ownership(holder, ttl_s=ttl_s)


class ImportClosureTest(unittest.TestCase):
    """The leaf property, proved in a fresh interpreter rather than asserted."""

    PROBE = r"""
import json, sys
before = set(sys.modules)
import otto.controller
import otto.controller.cas, otto.controller.fence, otto.controller.shadow
import otto.controller.runner
import otto.controller.__main__
after = set(sys.modules)
new = after - before
runtime = sorted(m for m in new if m == "otto.runtime" or m.startswith("otto.runtime."))
cli = sorted(m for m in new if m == "otto.cli" or m.startswith("otto.cli."))
print(json.dumps({"runtime": runtime, "cli": cli}))
"""

    COORDINATION_PROBE = r"""
import json, sys
import otto.coordination
new = set(sys.modules)
runtime = sorted(m for m in new if m == "otto.runtime" or m.startswith("otto.runtime."))
cli = sorted(m for m in new if m == "otto.cli" or m.startswith("otto.cli."))
print(json.dumps({"runtime": runtime, "cli": cli}))
"""

    #: Each shared leaf on its own: its whole import closure must add nothing
    #: beyond itself (and the package parents), so delegating to it cannot smuggle
    #: ``otto.runtime`` or ``otto.cli`` back into the controller's closure.
    LEAF_PROBES = (
        ("otto.core.git_cas", r"""
import json, sys
before = set(sys.modules)
import otto.core.git_cas
new = set(sys.modules) - before
print(json.dumps({"otto": sorted(m for m in new if m.startswith("otto"))}))
"""),
        # ``otto.core.tool_readiness`` is the bounded, non-secret record the tick's
        # receipt carries; the runner reads it into the execution receipt so the
        # service and the published documents can tell a reachable host from a
        # host whose tooling is unusable.
        ("otto.core.tool_readiness", r"""
import json, sys
before = set(sys.modules)
import otto.core.tool_readiness
new = set(sys.modules) - before
print(json.dumps({"otto": sorted(m for m in new if m.startswith("otto"))}))
"""),
        # ``otto.core.cron_weekdays`` is the one reader of a cron weekday field, shared
        # with the schedule-collision audit so both name the same day for ``1``.
        ("otto.core.cron_weekdays", r"""
import json, sys
before = set(sys.modules)
import otto.core.cron_weekdays
new = set(sys.modules) - before
print(json.dumps({"otto": sorted(m for m in new if m.startswith("otto"))}))
"""),
    )

    def _probe(self, source: str) -> dict:
        result = subprocess.run([sys.executable, "-c", source], capture_output=True, text=True,
                                cwd=str(_REPO_ROOT), check=True)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def test_the_controller_leaf_pulls_in_no_runtime_and_no_cli(self):
        seen = self._probe(self.PROBE)
        self.assertEqual([], seen["runtime"],
                         "otto.controller must not import otto.runtime.*")
        self.assertEqual([], seen["cli"], "otto.controller must not import otto.cli")

    def test_the_controller_leaf_reaches_nothing_but_the_standard_library(self):
        source = self.PROBE.replace(
            'print(json.dumps({"runtime": runtime, "cli": cli}))',
            'print(json.dumps({"otto": sorted(m for m in new if m.startswith("otto"))}))')
        seen = self._probe(source)
        # The leaf's own modules, the shared dependency-free CAS leaf it delegates
        # its Git transport to (``otto.core.git_cas``), and nothing else: no
        # otto.wake, no otto.hosts, no otto.coordination, no otto.runtime, no
        # otto.cli. ``otto`` itself is the three-line package header
        # (``__version__``) and nothing more.
        allowed = ("otto", "otto.core", "otto.core.git_cas", "otto.core.tool_readiness",
                   "otto.core.cron_weekdays", "otto.controller")
        unexpected = [m for m in seen["otto"] if not (
            m in allowed or m.startswith("otto.controller."))]
        self.assertEqual([], unexpected, f"the leaf reached outside itself: {unexpected}")
        # Delegation is only safe while each shared leaf is itself a leaf: prove the
        # transitive closure of each adds nothing beyond itself (and the package
        # parents), so neither can carry runtime or cli into the controller.
        for name, probe in self.LEAF_PROBES:
            self.assertEqual(["otto", "otto.core", name], self._probe(probe)["otto"],
                             f"{name} is not a leaf")

    def test_otto_coordination_is_not_dependency_isolated_which_is_why_cas_is_local(self):
        # The recorded reason this package carries its own CAS primitive: the
        # shared one imports otto.wake, which imports otto.runtime.*, so reusing
        # it would break the leaf property above. If this ever stops being true
        # the leaf could delegate — until then it must not.
        seen = self._probe(self.COORDINATION_PROBE)
        self.assertTrue(seen["runtime"],
                        "otto.coordination no longer drags otto.runtime in; the local CAS "
                        "primitive could be revisited")


class CasPrimitiveTest(FenceTestCase):
    def test_a_fence_ref_is_dedicated_and_never_a_branch(self):
        self.assertEqual("refs/otto/coordination/schedules/nightly-orchestrator",
                         schedule_ref(SCHEDULE))
        self.assertFalse(schedule_ref(SCHEDULE).startswith("refs/heads/"))

    def test_a_slot_is_canonicalised_to_the_one_utc_spelling(self):
        aware = datetime(2026, 1, 1, 5, 0, 0, tzinfo=timezone(timedelta(hours=2)))
        self.assertEqual("2026-01-01T03:00:00Z", canonical_utc_slot(aware))
        self.assertEqual("2026-01-01T03:00:00Z", canonical_utc_slot("2026-01-01T03:00:00Z"))
        naive = datetime(2026, 1, 1, 3, 0, 0)
        self.assertEqual("2026-01-01T03:00:00Z", canonical_utc_slot(naive))

    def test_a_non_canonical_slot_is_refused_not_guessed(self):
        for bad in ("2026-01-01T03:00:00+00:00", "2026-01-01 03:00:00", "2026-13-01T03:00:00Z"):
            with self.assertRaises(ControllerRefused, msg=bad):
                canonical_utc_slot(bad)

    def test_an_absent_ref_reads_as_an_empty_document(self):
        sha, document = GitCas(str(self.remote), ref=schedule_ref(SCHEDULE)).read()
        self.assertIsNone(sha)
        self.assertEqual(0, document["generation"])
        self.assertEqual({}, document["slots"])
        self.assertIsNone(self.ref_sha())

    def test_a_lost_cas_push_refuses_rather_than_overwrites(self):
        cas = GitCas(str(self.remote), ref=schedule_ref(SCHEDULE))
        self.addCleanup(cas.close)
        sha, document = cas.read()
        first = dict(document, generation=1, slots={}, updated_at="2026-01-01T00:00:00Z")
        cas.compare_and_swap(first, expected=sha)
        # A second writer that based itself on the absent ref lost its race.
        with self.assertRaises(FenceConflict):
            cas.compare_and_swap(dict(document, generation=99), expected=None)
        self.assertEqual(1, cas.read()[1]["generation"])

    def test_a_claim_bumps_the_generation_atomically(self):
        first = self.claim("host-a")
        self.assertEqual(1, first.generation)
        second = self.fence().claim_ownership("host-b")
        self.assertEqual(2, second.generation)
        self.assertEqual("host-b", self.fence().ownership().holder)


class TwoHostContentionTest(FenceTestCase):
    def test_exactly_one_of_two_racing_hosts_gets_the_slot(self):
        self.claim("host-a")
        a, b = self.fence(), self.fence()
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        barrier = threading.Barrier(2)
        outcomes: list[tuple[str, object]] = []
        guard = threading.Lock()

        def attempt(holder: str, fence) -> None:
            barrier.wait(timeout=5)
            try:
                result = fence.reserve_slot(key, holder, 1, f"intent-{holder}")
            except ReservationRefused as exc:
                result = exc
            with guard:
                outcomes.append((holder, result))

        threads = [threading.Thread(target=attempt, args=(holder, fence))
                   for holder, fence in (("host-a", a), ("host-b", b))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        winners = [row for _holder, row in outcomes if isinstance(row, SlotReservation)]
        losers = [row for _holder, row in outcomes if isinstance(row, ReservationRefused)]
        self.assertEqual(1, len(winners), f"expected one winner, saw {outcomes}")
        self.assertEqual(1, len(losers), f"expected one loser, saw {outcomes}")
        self.assertEqual(RESERVED, winners[0].state)
        # The loser lost on the *slot*, not on the owner: one of the two racing
        # hosts holds generation 1, and the other is refused the same slot.
        self.assertIn(losers[0].state, (RESERVED, None))
        # The winner's row survived the loser's attempt untouched.
        stored = self.fence().reservation(key)
        self.assertEqual(winners[0].intent_id, stored.intent_id)
        self.assertEqual(winners[0].holder, stored.holder)

    def test_a_loser_never_overwrites_the_winners_holder(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        with self.assertRaises(ReservationRefused):
            self.fence().reserve_slot(key, "host-b", 1, "intent-b")
        self.assertEqual("host-a", self.fence().reservation(key).holder)


class TakeoverUniquenessTest(FenceTestCase):
    def test_a_takeover_cannot_launch_a_spent_slot_again(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        self.fence().record_dispatch(key, "host-a", 1, {"pid": 1}, intent_id="intent-a")
        self.fence().record_outcome(key, "host-a", 1, COMPLETED, {"exit": 0}, intent_id="intent-a")

        takeover = self.fence().claim_ownership("host-b")
        self.assertEqual(2, takeover.generation)
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().reserve_slot(key, "host-b", 2, "intent-b")
        self.assertEqual(COMPLETED, caught.exception.state)
        self.assertIn("spent slot is never re-launched", str(caught.exception))
        row = self.fence().reservation(key)
        self.assertEqual("host-a", row.holder)
        self.assertEqual(1, row.generation, "the slot row's vintage is not rewritten by a takeover")

    def test_generation_fences_ownership_not_uniqueness(self):
        # The two rules are independent: a *new* generation is refused a *spent*
        # slot, and a *stale* generation is refused a free one. Neither is the
        # other's guard.
        self.claim("host-a")
        self.fence().claim_ownership("host-b")
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().reserve_slot(ScheduleSlotKey.of(SCHEDULE, "2026-01-02T03:00:00Z"),
                                      "host-a", 1, "intent-stale")
        self.assertIn("not host-a at 1", str(caught.exception))
        # host-b, at the live generation, gets a genuinely untouched slot.
        fresh = self.fence().reserve_slot(ScheduleSlotKey.of(SCHEDULE, "2026-01-02T03:00:00Z"),
                                           "host-b", 2, "intent-fresh")
        self.assertEqual(RESERVED, fresh.state)

    def test_a_deferred_slot_with_no_launch_evidence_is_still_refused(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        with self.assertRaises(ReservationRefused):
            self.fence().record_outcome(key, "host-a", 1, DEFERRED_NO_LAUNCH, {"rc": 75},
                                        intent_id="intent-a")
        self.fence().record_outcome(key, "host-a", 1, DEFERRED_NO_LAUNCH, {"rc": 75},
                                    no_launch_evidence={"reason": "host lock busy"},
                                    intent_id="intent-a")
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().reserve_slot(key, "host-a", 1, "intent-retry")
        self.assertEqual(DEFERRED_NO_LAUNCH, caught.exception.state)

    def test_a_deferred_slot_is_re_armed_by_evidence_even_after_a_takeover(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        self.fence().record_outcome(key, "host-a", 1, DEFERRED_NO_LAUNCH, {"rc": 75},
                                    no_launch_evidence={"reason": "host lock busy"},
                                    intent_id="intent-a")
        self.fence().claim_ownership("host-b")
        retried = self.fence().reserve_slot(key, "host-b", 2, "intent-b",
                                            no_launch_evidence={"reason": "host lock busy"})
        self.assertEqual(RESERVED, retried.state)
        self.assertEqual(2, retried.generation)
        self.assertEqual({"reason": "host lock busy"}, retried.no_launch_evidence)

    def test_two_schedules_do_not_fence_each_other(self):
        self.claim("host-a")
        other = self.fence("weekly-report")
        self.assertIsNone(other.ownership())
        other.claim_ownership("host-a")
        self.assertEqual(1, other.ownership().generation)
        self.assertEqual(1, self.fence().ownership().generation)


class CrashBoundaryTest(FenceTestCase):
    def test_a_crash_after_reservation_fails_closed(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        # The "crash": nothing was dispatched and nothing was recorded. A later
        # attempt — same holder, same generation — is refused, because an
        # unproven dispatch is not proof that nothing ran.
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().reserve_slot(key, "host-a", 1, "intent-a2")
        self.assertEqual(RESERVED, caught.exception.state)
        self.assertTrue(self.fence().reservation(key).spent)

    def test_a_crash_after_dispatch_is_recorded_ambiguous_and_never_relaunched(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        self.fence().record_dispatch(key, "host-a", 1, {"launcher": "omp", "pid": 42},
                                     intent_id="intent-a")
        self.fence().mark_ambiguous(key, "host-a", 1, {"note": "died before receipt"},
                                    intent_id="intent-a")
        self.assertEqual(REQUIRES_RECONCILIATION, self.fence().reconcile_ambiguous(key, "host-a", 1))
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().reserve_slot(key, "host-a", 1, "intent-relaunch")
        self.assertEqual(AMBIGUOUS, caught.exception.state)
        # Even a takeover at a fresh generation may not relaunch it.
        self.fence().claim_ownership("host-b")
        with self.assertRaises(ReservationRefused) as taken:
            self.fence().reserve_slot(key, "host-b", 2, "intent-b")
        self.assertEqual(AMBIGUOUS, taken.exception.state)
        self.assertEqual(REQUIRES_RECONCILIATION, self.fence().reconcile_ambiguous(key, "host-b", 2))

    def test_a_crash_after_the_receipt_leaves_a_terminal_row(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        self.fence().record_dispatch(key, "host-a", 1, {"pid": 7}, intent_id="intent-a")
        self.fence().record_outcome(key, "host-a", 1, COMPLETED, {"exit": 0}, intent_id="intent-a")
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().record_outcome(key, "host-a", 1, DISPATCHED, {"exit": 0},
                                        intent_id="intent-a")
        self.assertIn("completed", str(caught.exception))
        self.assertEqual("NO_RECONCILIATION_NEEDED:completed",
                         self.fence().reconcile_ambiguous(key, "host-a", 1))

    def test_a_stale_holder_cannot_record_an_outcome(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        self.fence().claim_ownership("host-b")
        with self.assertRaises(ReservationRefused):
            self.fence().record_outcome(key, "host-a", 1, COMPLETED, {"exit": 0},
                                        intent_id="intent-a")
        self.assertEqual(RESERVED, self.fence().reservation(key).state)

    def test_an_unknown_slot_has_no_reconciliation(self):
        self.claim("host-a")
        self.assertEqual("UNKNOWN_SLOT",
                         self.fence().reconcile_ambiguous(
                             ScheduleSlotKey.of(SCHEDULE, SLOT), "host-a", 1))


class ReplayAndShadowTest(FenceTestCase):
    """Every test here asserts production refs are untouched: shadow writes none."""

    def runner(self, schedules, mode="shadow", clock=None, pulse=None, ledger=None):
        from otto.controller.runner import ControllerRunner

        calls: list[list[str]] = []

        def fake_pulse(argv):
            calls.append(list(argv))
            payload = (pulse if pulse is not None else {"ok": True, "lanes": []})
            return subprocess.CompletedProcess(argv, 0, json.dumps(payload), "")

        ledger_path = ledger or (self.root / "shadow.jsonl")
        controller = ControllerRunner(
            schedules, fence=_SingleFence(self.fence()), pulse_cmd=["otto", "task", "pulse"],
            mode=mode, ledger=ShadowLedger(ledger_path), clock=clock or _FixedClock())
        controller.bind_pulse_runner(fake_pulse)
        return controller, ledger_path, calls

    def test_due_slots_are_computed_for_every_kind(self):
        spec_cron = ScheduleSpec.from_mapping({"id": "c", "kind": "cron", "schedule": "0 3 * * *"})
        self.assertEqual(["2026-01-02T03:00:00Z"],
                         spec_cron.due_slots(_at("2026-01-02T00:00:00Z"), _at("2026-01-03T00:00:00Z")))
        spec_weekly = ScheduleSpec.from_mapping({"id": "w", "kind": "weekly", "schedule": "mon 09:30"})
        self.assertEqual(["2026-01-05T09:30:00Z"],
                         spec_weekly.due_slots(_at("2026-01-04T00:00:00Z"), _at("2026-01-06T00:00:00Z")))
        spec_once = ScheduleSpec.from_mapping({"id": "o", "kind": "once",
                                               "schedule": "2026-01-01T03:00:00Z"})
        self.assertEqual(["2026-01-01T03:00:00Z"],
                         spec_once.due_slots(_at("2026-01-01T00:00:00Z"), _at("2026-01-02T00:00:00Z")))
        spec_interval = ScheduleSpec.from_mapping({"id": "i", "kind": "interval", "schedule": "30m"})
        self.assertEqual(["2026-01-01T01:00:00Z", "2026-01-01T01:30:00Z"],
                         spec_interval.due_slots(_at("2026-01-01T00:31:00Z"),
                                                 _at("2026-01-01T01:45:00Z")))

    def test_an_interval_phase_is_measured_from_midnight_not_the_hour(self):
        # A window in the evening, not just after midnight: the phase must be
        # midnight + k*interval, or every 30m/1h slot but the first lands hours
        # late and a periodic tick silently evaluates nothing.
        half_hourly = ScheduleSpec.from_mapping({"id": "i", "kind": "interval",
                                                 "schedule": "30m"})
        self.assertEqual(
            ["2026-01-01T23:00:00Z", "2026-01-01T23:30:00Z"],
            half_hourly.due_slots(_at("2026-01-01T22:31:00Z"), _at("2026-01-01T23:45:00Z")))
        hourly = ScheduleSpec.from_mapping({"id": "h", "kind": "interval", "schedule": "1h"})
        self.assertEqual(
            ["2026-01-01T23:00:00Z"],
            hourly.due_slots(_at("2026-01-01T22:31:00Z"), _at("2026-01-01T23:45:00Z")))

    def test_shadow_mode_records_decisions_and_touches_no_production_ref(self):
        controller, ledger, _calls = self.runner(
            [{"id": SCHEDULE, "kind": "cron", "schedule": "0 3 * * *"}])
        decisions = controller.run_once("2026-01-03T00:00:00Z", since="2026-01-02T00:00:00Z")
        self.assertEqual(["2026-01-02T03:00:00Z"], [d.canonical_utc_slot for d in decisions])
        self.assertEqual("reserve", decisions[0].action)
        self.assertEqual("shadow", decisions[0].mode)
        self.assertIsNone(self.ref_sha(), "shadow mode must not write a production ref")
        self.assertEqual(1, len(ShadowLedger(ledger).decisions()))

    def test_a_replayed_window_is_deterministic(self):
        schedule = [{"id": SCHEDULE, "kind": "cron", "schedule": "0 3 * * *"}]
        first, _l1, _c1 = self.runner(schedule)
        second, _l2, _c2 = self.runner(schedule)
        one = first.run_once("2026-01-05T00:00:00Z", since="2026-01-01T00:00:00Z")
        two = second.run_once("2026-01-05T00:00:00Z", since="2026-01-01T00:00:00Z")
        self.assertEqual([d.to_dict() for d in one], [d.to_dict() for d in two])
        self.assertEqual(4, len(one))

    def test_shadow_notices_a_spent_slot_without_claiming_anything(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        before = self.ref_sha()
        # A different host's shadow pass sees host-a's live lease first, and
        # declines on that — the spent-slot check is what a *free* generation
        # still has to pass, which the holder's own pass exercises below.
        controller, _ledger, _calls = self.runner(
            [{"id": SCHEDULE, "kind": "once", "schedule": SLOT}])
        decisions = controller.run_once("2026-01-02T00:00:00Z", since="2026-01-01T00:00:00Z")
        self.assertEqual("skip_taken_over", decisions[0].action)
        self.assertEqual(before, self.ref_sha())

    def test_shadow_reports_a_spent_slot_as_spent_to_its_own_holder(self):
        self.claim("shadow-host")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "shadow-host", 1, "intent-a")
        before = self.ref_sha()
        controller, _ledger, _calls = self.runner(
            [{"id": SCHEDULE, "kind": "once", "schedule": SLOT}])
        controller.holder = "shadow-host"
        decisions = controller.run_once("2026-01-02T00:00:00Z", since="2026-01-01T00:00:00Z")
        self.assertEqual("skip_spent", decisions[0].action)
        self.assertIn("reserved", decisions[0].reason)
        self.assertEqual(before, self.ref_sha())

    def test_the_pulse_contract_is_a_real_subprocess_over_argv(self):
        """The contract is the process boundary, so it is proved across one.

        The runner must invoke ``<pulse_cmd> --window-seconds=<n>`` as a real
        subprocess and read its JSON stdout — not call into Otto in-process,
        which is what keeps the leaf pinnable while Otto moves.
        """
        script = self.root / "pulse.sh"
        script.write_text(
            "#!/bin/sh\n"
            "case \"$*\" in *--window-seconds=*) ;;\n"
            "  *) echo 'no window flag' >&2; exit 3 ;;\nesac\n"
            "echo '{\"scope\":\"workspace:fixture\",\"counts\":{\"starts\":7}}'\n")
        script.chmod(0o755)

        from otto.controller.runner import ControllerRunner

        controller = ControllerRunner(
            [{"id": SCHEDULE, "kind": "once", "schedule": SLOT}], fence=_SingleFence(self.fence()),
            pulse_cmd=[str(script)], mode="shadow",
            ledger=ShadowLedger(self.root / "shadow.jsonl"), clock=_FixedClock())
        decisions = controller.run_once("2026-01-02T00:00:00Z", since="2026-01-01T00:00:00Z")
        self.assertEqual("reserve", decisions[0].action)
        self.assertTrue(decisions[0].otto_view["ok"])
        self.assertIn("starts", decisions[0].otto_view["fingerprint"])
        self.assertIsNone(self.ref_sha(), "shadow mode never writes the fence ref")

    def test_a_pulse_contract_that_exits_nonzero_is_an_unresolved_decision(self):
        script = self.root / "pulse-fail.sh"
        script.write_text("#!/bin/sh\necho 'no dispatch-opted workspace' >&2\nexit 1\n")
        script.chmod(0o755)

        from otto.controller.runner import ControllerRunner

        controller = ControllerRunner(
            [{"id": SCHEDULE, "kind": "once", "schedule": SLOT}], fence=_SingleFence(self.fence()),
            pulse_cmd=[str(script)], mode="shadow",
            ledger=ShadowLedger(self.root / "shadow.jsonl"), clock=_FixedClock())
        decisions = controller.run_once("2026-01-02T00:00:00Z", since="2026-01-01T00:00:00Z")
        self.assertEqual("unresolved", decisions[0].action)
        self.assertFalse(decisions[0].otto_view["ok"])
        self.assertIn("dispatch-opted", decisions[0].otto_view["detail"])

    def test_a_failed_pulse_contract_is_recorded_unresolved_not_guessed(self):
        controller, _ledger, _calls = self.runner(
            [{"id": SCHEDULE, "kind": "once", "schedule": SLOT}])
        controller.bind_pulse_runner(
            lambda argv: subprocess.CompletedProcess(argv, 2, "", "no dispatch-opted workspace"))
        decisions = controller.run_once("2026-01-02T00:00:00Z", since="2026-01-01T00:00:00Z")
        self.assertEqual("unresolved", decisions[0].action)
        self.assertIn("contract failed", decisions[0].reason)
        self.assertIsNone(self.ref_sha())


class ParityDiffTest(unittest.TestCase):
    """The shadow gate: what ``diff_shadow_decisions`` must and must not explain."""

    def decision(self, slot=SLOT, action="reserve", view=None):
        return Decision(schedule_id=SCHEDULE, canonical_utc_slot=slot, action=action,
                        reason="r", otto_view=view or {"ok": True, "fingerprint": "abc"})

    def test_exact_parity_reports_no_difference(self):
        production = [{"schedule_id": SCHEDULE, "canonical_utc_slot": SLOT, "action": "reserve",
                       "otto_view": {"ok": True, "fingerprint": "abc"}}]
        result = diff_shadow_decisions([self.decision()], production)
        self.assertTrue(result["parity"])
        for key in ("missing_in_production", "missing_in_shadow", "action_mismatch",
                    "otto_view_mismatch", "unresolved", "duplicate_shadow_keys",
                    "duplicate_production_keys"):
            self.assertEqual([], result[key])

    def test_an_unexplained_missing_run_breaks_parity(self):
        result = diff_shadow_decisions([self.decision()], [])
        self.assertFalse(result["parity"])
        self.assertEqual(f"{SCHEDULE}@{SLOT}", result["missing_in_production"][0]["key"])

    def test_a_disagreed_action_is_reported_with_both_sides(self):
        production = [{"schedule_id": SCHEDULE, "canonical_utc_slot": SLOT,
                       "action": "skip_spent"}]
        result = diff_shadow_decisions([self.decision()], production)
        self.assertFalse(result["parity"])
        self.assertEqual("reserve", result["action_mismatch"][0]["shadow_action"])
        self.assertEqual("skip_spent", result["action_mismatch"][0]["production_action"])

    def test_a_differing_pulse_view_is_reported(self):
        production = [{"schedule_id": SCHEDULE, "canonical_utc_slot": SLOT, "action": "reserve",
                       "otto_view": {"ok": True, "fingerprint": "zzz"}}]
        result = diff_shadow_decisions([self.decision()], production)
        self.assertFalse(result["parity"])
        self.assertEqual(1, len(result["otto_view_mismatch"]))

    def test_production_running_a_slot_shadow_never_saw_breaks_parity(self):
        production = [{"schedule_id": SCHEDULE, "canonical_utc_slot": "2026-01-09T03:00:00Z",
                       "action": "reserve"}]
        result = diff_shadow_decisions([], production)
        self.assertFalse(result["parity"])
        self.assertEqual(1, len(result["missing_in_shadow"]))

    def test_an_unresolved_decision_is_surfaced_and_never_a_false_pass(self):
        # Owner Finding 4.3: the diff must **not** drop an unresolved evaluation.
        # An empty (or unresolved-only) pair of inputs must never read as parity.
        unresolved = Decision(schedule_id=SCHEDULE, canonical_utc_slot=SLOT,
                              action="unresolved", reason="pulse contract failed")
        result = diff_shadow_decisions([unresolved], [])
        self.assertFalse(result["parity"], "an unresolved evaluation cannot prove parity")
        self.assertEqual([], result["missing_in_production"])
        self.assertEqual(f"{SCHEDULE}@{SLOT}", result["unresolved"][0]["key"])
        self.assertEqual("pulse contract failed", result["unresolved"][0]["shadow_reason"])

    def test_a_duplicate_shadow_key_is_reported_and_breaks_parity(self):
        # Two shadow decisions for one slot are self-contradictory; the diff
        # surfaces the duplicate rather than collapsing it last-write-wins.
        production = [{"schedule_id": SCHEDULE, "canonical_utc_slot": SLOT, "action": "reserve"}]
        result = diff_shadow_decisions([self.decision(), self.decision(action="skip_spent")],
                                       production)
        self.assertFalse(result["parity"])
        self.assertEqual([f"{SCHEDULE}@{SLOT}"], result["duplicate_shadow_keys"])

    def test_a_duplicate_production_key_is_reported_and_breaks_parity(self):
        production = [
            {"schedule_id": SCHEDULE, "canonical_utc_slot": SLOT, "action": "reserve"},
            {"schedule_id": SCHEDULE, "canonical_utc_slot": SLOT, "action": "skip_spent"},
        ]
        result = diff_shadow_decisions([self.decision()], production)
        self.assertFalse(result["parity"])
        self.assertEqual([f"{SCHEDULE}@{SLOT}"], result["duplicate_production_keys"])


class WakeRoleConsistencyTest(unittest.TestCase):
    """Chairman item 2 (#174): a role's clock and canary must name the same role.

    The relay launches each agent on two paths — its hourly *clock*
    (``relay-cli aws-tick --role <r>``) and its event-driven *board-wake canary*
    (``otto_tools.board_wake --wake <agent> --role <r>``). Whichever path wakes
    the agent, it must get the same brief, so both must carry the same
    ``--role``. ``wake_role_conflicts`` is the pure rule; ``load_schedules``
    refuses a whole document that breaks it. The fixtures are the two real
    mismatches the Chairman named (the qualifier and the Initiative Lead), plus
    a matching lane that must keep loading.
    """

    RELAY_CLI = "/opt/personal-relay/bin/relay-cli"
    BOARD_WAKE = "cd /opt/personal-relay && python3 -m otto_tools.board_wake"

    def clock(self, name: str, owner: str, role: str) -> dict:
        return {"name": name, "kind": "cron", "schedule": "0 * * * *", "owner": owner,
                "reports_to": "otto-lead", "action": "shell",
                "command": f"{self.RELAY_CLI} aws-tick --host i-abc --role {role} "
                           f"--workspace astro --target astro#1 --minutes 30"}

    def canary(self, name: str, wake: str, role: str) -> dict:
        return {"name": name, "kind": "cron", "schedule": "* * * * *", "action": "shell",
                "command": f"{self.BOARD_WAKE} --board astro#1 --wake {wake} --host i-abc "
                           f"--role {role} --workspace astro --target astro#1 "
                           f"--state-file ~/.local/state/astro-{wake}.json --minutes 30"}

    def specs(self, rows):
        return [ScheduleSpec.from_mapping(row) for row in rows]

    def document(self, rows) -> Path:
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"schema": 1, "schedules": rows}, handle)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return Path(handle.name)

    def test_a_clock_and_canary_that_name_the_same_role_pass(self):
        specs = self.specs([self.clock("lane-1h", "lane-orchestrator", "orchestrator"),
                            self.canary("lane-canary", "lane-orchestrator", "orchestrator")])
        self.assertEqual([], wake_role_conflicts(specs))
        check_wake_role_consistency(specs)  # must not raise

    def test_the_qualifier_canary_naming_a_different_role_is_refused(self):
        specs = self.specs([
            self.clock("astrid-r18-qualifier-2h", "astrid-r18-qualifier", "qualifier"),
            self.canary("astrid-r18-qualifier-board-wake-canary",
                        "astrid-r18-qualifier", "lead"),
        ])
        conflicts = wake_role_conflicts(specs)
        self.assertEqual(1, len(conflicts))
        # Both schedule ids and both roles are named, so the operator sees what
        # to correct without re-reading the command lines.
        for fragment in ("astrid-r18-qualifier-2h", "astrid-r18-qualifier-board-wake-canary",
                         "--role qualifier", "--role lead"):
            self.assertIn(fragment, conflicts[0])
        with self.assertRaises(ControllerRefused) as caught:
            check_wake_role_consistency(specs)
        self.assertEqual(conflicts[0], str(caught.exception))

    def test_the_initiative_lead_pair_is_refused_too(self):
        specs = self.specs([
            self.clock("astrid-initiative-lead-2h", "astrid-initiative-lead", "initiative-lead"),
            self.canary("astrid-initiative-lead-board-wake-canary",
                        "astrid-initiative-lead", "lead"),
        ])
        conflicts = wake_role_conflicts(specs)
        self.assertEqual(1, len(conflicts))
        self.assertIn("--role initiative-lead", conflicts[0])
        self.assertIn("--role lead", conflicts[0])

    def test_load_schedules_refuses_the_document_before_any_slot_runs(self):
        path = self.document([
            self.clock("astrid-r18-qualifier-2h", "astrid-r18-qualifier", "qualifier"),
            self.canary("astrid-r18-qualifier-board-wake-canary",
                        "astrid-r18-qualifier", "lead"),
        ])
        with self.assertRaises(ControllerRefused) as caught:
            load_schedules(path)
        self.assertIn("astrid-r18-qualifier", str(caught.exception))
        self.assertIn("different roles", str(caught.exception))

    def test_a_matching_document_loads_every_schedule(self):
        path = self.document([self.clock("lane-1h", "lane-orchestrator", "orchestrator"),
                              self.canary("lane-canary", "lane-orchestrator", "orchestrator")])
        specs = load_schedules(path)
        self.assertEqual(["lane-1h", "lane-canary"], [spec.schedule_id for spec in specs])

    def test_a_wake_path_that_names_no_role_is_a_disagreement(self):
        # A canary that omits --role launches the agent with a default role, not
        # the clock's — so the pair is refused rather than read as a match.
        specs = self.specs([
            self.clock("lane-1h", "lane-orchestrator", "orchestrator"),
            {"name": "lane-canary", "kind": "cron", "schedule": "* * * * *", "action": "shell",
             "command": f"{self.BOARD_WAKE} --board astro#1 --wake lane-orchestrator"},
        ])
        conflicts = wake_role_conflicts(specs)
        self.assertEqual(1, len(conflicts))
        self.assertIn("--role orchestrator", conflicts[0])
        self.assertIn("--role (none)", conflicts[0])

    def test_an_entry_that_names_no_agent_is_never_compared(self):
        # The bookkeeping schedules (a lead digest, an idle check) carry a role
        # but no agent, so they can never be another path's disagreement.
        specs = self.specs([
            {"name": "digest", "command": f"{self.RELAY_CLI} lead-digest --role lead"},
            {"name": "idle", "command": f"{self.RELAY_CLI} fleet list --role qualifier"},
        ])
        self.assertEqual([], wake_role_conflicts(specs))

    def test_the_role_flag_is_read_in_both_spellings_and_quoted(self):
        spaced = ScheduleSpec.from_mapping({"id": "a", "command": "x aws-tick --role orchestrator"})
        inline = ScheduleSpec.from_mapping({"id": "b", "command": "x aws-tick --role=orchestrator"})
        quoted = ScheduleSpec.from_mapping({"id": "c", "command": 'x aws-tick --role "initiative-lead"'})
        self.assertEqual("orchestrator", spaced.role)
        self.assertEqual("orchestrator", inline.role)
        self.assertEqual("initiative-lead", quoted.role)

    def test_a_longer_flag_is_not_mistaken_for_the_role(self):
        # ``--role-name`` is a different flag, and a path is not a flag either —
        # neither may be read as this schedule's role.
        spec = ScheduleSpec.from_mapping({"id": "a", "command": "x aws-tick --role-name owner"})
        self.assertIsNone(spec.role)
        self.assertIsNone(ScheduleSpec.from_mapping(
            {"id": "b", "command": "x /opt/--role/aws-tick"}).role)

    def test_the_shipped_example_document_still_loads(self):
        specs = load_schedules(_REPO_ROOT / "otto" / "controller" / "deploy" / "schedules.example.json")
        self.assertEqual(["example-shadow-observer"], [spec.schedule_id for spec in specs])


class DeploymentSurfaceTest(unittest.TestCase):
    """The leaf's host plumbing: ``systemd --user`` on Linux, observer-only ``launchd``.

    ``otto/controller/deploy/install.sh`` is the one home for it. It renders the
    platform surface (``--print``) and installs it idempotently (``--no-apply``
    into a private dir). Both surfaces run ``--mode shadow`` and carry only
    paths and an identity — never a credential. macOS is pinned harder: a
    ``launchd`` agent that could run ``--mode live`` would be a second writer on
    the same fence ref, so the installer refuses it.
    """

    DEPLOY = _REPO_ROOT / "otto" / "controller" / "deploy"
    INSTALL = DEPLOY / "install.sh"

    def _render(self, platform: str, *extra: str) -> str:
        result = subprocess.run(
            ["bash", str(self.INSTALL), "--print", "--platform", platform, *extra],
            capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)
        return result.stdout

    def _files(self, platform: str, *extra: str) -> dict[str, str]:
        """The ``--print`` output, split back into ``{path: body}``."""
        files: dict[str, str] = {}
        for chunk in self._render(platform, *extra).split("# === ")[1:]:
            header, _, body = chunk.partition(" ===\n")
            files[header] = body
        self.assertTrue(files, "the installer rendered nothing")
        return files

    def test_the_linux_surface_runs_the_leaf_once_in_shadow_mode(self):
        files = self._files("linux")
        service = next(body for path, body in files.items() if path.endswith(".service"))
        timer = next(body for path, body in files.items() if path.endswith(".timer"))
        self.assertIn("-m otto.controller --once --mode shadow", service)
        self.assertIn("Type=oneshot", service)
        self.assertIn("OTTO_CONTROLLER_FENCE_REPO=", service)
        # ``--once`` evaluates one instant, so the tick must replay the interval
        # it slept through — a zero-width window would be empty and nothing due.
        self.assertRegex(service, r"--window-seconds [1-9][0-9]*")
        # A late wake must never fire an overdue catch-up beside the controller.
        self.assertIn("Persistent=false", timer)
        self.assertIn("WantedBy=timers.target", timer)

    def test_the_linux_surface_installs_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = ["bash", str(self.INSTALL), "--platform", "linux", "--no-apply",
                    "--mode", "shadow", "--unit-dir", tmp]
            first = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(0, first.returncode, first.stderr)
            names = sorted(p.name for p in Path(tmp).iterdir())
            self.assertEqual(["otto-controller.service", "otto-controller.timer"], names)
            before = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
            second = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(0, second.returncode, second.stderr)
            after = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
            self.assertEqual(before, after)
            # The second run rewrote nothing, and left no scratch file behind.
            self.assertIn("unchanged:", second.stderr)
            self.assertNotIn("wrote:", second.stderr)

    def test_the_linux_surface_binds_the_pulse_workspace_and_config(self):
        # Owner Finding 4.2: ``otto task pulse`` reads a *dispatch-enabled*
        # workspace (``dev/otto.toml``), never the checkout root, and the leaf
        # loads the strict 0600 host-local config.
        files = self._files("linux")
        service = next(body for path, body in files.items() if path.endswith(".service"))
        self.assertRegex(service, r"Environment=OTTO_CONTROLLER_WORKSPACE=\S*/dev\b")
        self.assertIn("Environment=OTTO_CONTROLLER_CONFIG=", service)

    def test_the_macos_surface_binds_the_pulse_workspace_and_config(self):
        import plistlib

        files = self._files("darwin")
        (path, body), = files.items()
        env = plistlib.loads(body.encode("utf-8"))["EnvironmentVariables"]
        self.assertTrue(env["OTTO_CONTROLLER_WORKSPACE"].endswith("/dev"),
                        env["OTTO_CONTROLLER_WORKSPACE"])
        self.assertIn("OTTO_CONTROLLER_CONFIG", env)

    def test_the_installer_refuses_a_config_that_is_not_mode_0600(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "controller.toml"
            config.write_text("holder = 'host-a'\n", encoding="utf-8")
            config.chmod(0o644)
            result = subprocess.run(
                ["bash", str(self.INSTALL), "--print", "--platform", "linux",
                 "--config", str(config)], capture_output=True, text=True)
            self.assertNotEqual(0, result.returncode)
            self.assertIn("0600", result.stderr)

    def test_the_installer_accepts_a_0600_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "controller.toml"
            config.write_text("holder = 'host-a'\n", encoding="utf-8")
            config.chmod(0o600)
            rendered = self._render("linux", "--config", str(config))
            self.assertIn("OTTO_CONTROLLER_CONFIG=" + str(config), rendered)

    def test_the_installer_refuses_a_workspace_without_an_otto_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["bash", str(self.INSTALL), "--print", "--platform", "linux",
                 "--workspace", tmp], capture_output=True, text=True)
            self.assertNotEqual(0, result.returncode)
            self.assertIn("otto.toml", result.stderr)

    def test_the_macos_surface_is_observer_only(self):
        import plistlib

        files = self._files("darwin")
        (path, body), = files.items()
        self.assertTrue(path.endswith("com.otto.controller.plist"), path)
        plist = plistlib.loads(body.encode("utf-8"))
        self.assertEqual("com.otto.controller", plist["Label"])
        argv = plist["ProgramArguments"]
        self.assertIn("--once", argv)
        mode_at = argv.index("--mode")
        self.assertEqual("shadow", argv[mode_at + 1])
        window_at = argv.index("--window-seconds")
        self.assertGreater(int(argv[window_at + 1]), 0)
        self.assertTrue(plist["RunAtLoad"])

    def test_macos_refuses_a_live_writer(self):
        result = subprocess.run(
            ["bash", str(self.INSTALL), "--print", "--platform", "darwin", "--mode", "live"],
            capture_output=True, text=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("observer-only", result.stderr)

    def test_the_rendered_surface_carries_no_credential(self):
        for platform in ("linux", "darwin"):
            rendered = self._render(platform).lower()
            for marker in ("aws_", "secret", "password", "token", "api_key"):
                self.assertNotIn(marker, rendered, f"{platform} surface names {marker!r}")


class ControllerConfigTest(unittest.TestCase):
    """P4-6b: the leaf reads host-local authority strictly (0600, known keys).

    ``controller.toml`` is the one place machine bindings live; it is never a
    credential, never committed, and never silently accepted when malformed.
    """

    def _config(self, tmp: str, text: str = "holder = 'host-a'\n", mode: int = 0o600) -> Path:
        path = Path(tmp) / "controller.toml"
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path

    def test_a_missing_config_is_an_empty_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual({}, load_controller_config(Path(tmp) / "absent.toml"))

    def test_a_0600_config_loads_its_known_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._config(tmp, "holder = 'host-a'\nworkspace = '/srv/dev'\n")
            self.assertEqual({"holder": "host-a", "workspace": "/srv/dev"},
                             load_controller_config(path))

    def test_a_config_that_is_not_0600_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ControllerRefused) as caught:
                load_controller_config(self._config(tmp, mode=0o644))
            self.assertIn("0600", str(caught.exception))

    def test_an_unknown_key_is_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ControllerRefused) as caught:
                load_controller_config(self._config(tmp, "holder = 'host-a'\nbogus = 1\n"))
            self.assertIn("bogus", str(caught.exception))

    def test_a_config_tracked_by_git_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, **IDENTITY}
            subprocess.run(["git", "init", "-q", tmp], check=True, env=env)
            path = self._config(tmp)
            subprocess.run(["git", "-C", tmp, "add", "controller.toml"], check=True, env=env)
            with self.assertRaises(ControllerRefused) as caught:
                load_controller_config(path)
            self.assertIn("git", str(caught.exception))

    def test_indeterminate_git_tracking_is_refused_not_read_as_untracked(self):
        """Git unavailable is not the same answer as git saying "untracked"."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._config(tmp)
            saved = os.environ.get("PATH", "")
            os.environ["PATH"] = ""
            try:
                with self.assertRaises(ControllerRefused) as caught:
                    load_controller_config(path)
            finally:
                os.environ["PATH"] = saved
            self.assertIn("indeterminate", str(caught.exception))

    def test_a_symlinked_alias_cannot_mask_a_tracked_file(self):
        """The real file, not the alias directory, decides whether git tracks it."""
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, **IDENTITY}
            repo = Path(tmp) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
            real = repo / "controller.toml"
            real.write_text("holder = 'host-a'\n", encoding="utf-8")
            real.chmod(0o600)
            subprocess.run(["git", "-C", str(repo), "add", "controller.toml"], check=True, env=env)
            alias_dir = Path(tmp) / "alias"
            alias_dir.mkdir()
            alias = alias_dir / "controller.toml"
            alias.symlink_to(real)
            with self.assertRaises(ControllerRefused) as caught:
                load_controller_config(alias)
            self.assertIn("git", str(caught.exception))


class _FixedClock:
    def __init__(self, moment="2026-01-10T00:00:00Z"):
        self.moment = _at(moment)

    def __call__(self):
        return self.moment


class _SingleFence:
    """One schedule's fence, in the shape the group-of-fences wiring presents."""

    def __init__(self, fence):
        self._fence = fence

    def bind(self, schedule_id):
        return None

    def __getattr__(self, item):
        return getattr(self._fence, item)


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


class StaleOutcomeIntentTest(FenceTestCase):
    """F2: a late callback never reopens a possibly-launched attempt.

    Every reservation transition is bound to the exact ``(holder, generation,
    intent_id)`` attempt, and to a permitted predecessor state, so a delayed or
    duplicated outcome for attempt A cannot displace attempt B — and the generic
    writer can never turn a possibly-launched attempt into a retryable one.
    """

    def test_a_callback_for_another_attempt_is_refused(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        with self.assertRaises(ReservationRefused) as caught:
            self.fence().record_outcome(key, "host-a", 1, COMPLETED, {"exit": 0},
                                        intent_id="intent-of-another-attempt")
        self.assertIn("intent", str(caught.exception))
        self.assertEqual(RESERVED, self.fence().reservation(key).state)

    def test_a_transition_without_an_intent_is_refused(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        with self.assertRaises(ReservationRefused):
            self.fence().record_outcome(key, "host-a", 1, COMPLETED, {"exit": 0}, intent_id="")
        self.assertEqual(RESERVED, self.fence().reservation(key).state)

    def test_the_generic_surface_cannot_defer_a_possibly_launched_attempt(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        self.fence().record_dispatch(key, "host-a", 1, {"pid": 1}, intent_id="intent-a")
        for state in (DISPATCHED, AMBIGUOUS):
            if state == AMBIGUOUS:
                self.fence().mark_ambiguous(key, "host-a", 1, {"note": "died"},
                                            intent_id="intent-a")
            with self.assertRaises(ReservationRefused) as caught:
                self.fence().record_outcome(key, "host-a", 1, DEFERRED_NO_LAUNCH, {"rc": 75},
                                            no_launch_evidence={"reason": "late callback"},
                                            intent_id="intent-a")
            self.assertIn("deferred_no_launch", str(caught.exception))
            self.assertEqual(state, self.fence().reservation(key).state)

    def test_a_fresh_reservation_is_still_deferrable_with_evidence(self):
        self.claim("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        self.fence().reserve_slot(key, "host-a", 1, "intent-a")
        row = self.fence().record_outcome(key, "host-a", 1, DEFERRED_NO_LAUNCH, {"rc": 75},
                                          no_launch_evidence={"reason": "host lock busy"},
                                          intent_id="intent-a")
        self.assertEqual(DEFERRED_NO_LAUNCH, row.state)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
