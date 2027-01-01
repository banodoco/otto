"""RS4 F5: live replay and reconciliation report the truth.

Before the fix the live path ignored the operator mode entirely: ``--reconcile``
and ``--replay-since`` both fell through to ``serve(...)`` — the ordinary service
admission — which collapses every missed occurrence of a schedule onto one
``owed`` slot, admits it through the control ref, and prints the service's
receipts. Nothing scanned the requested horizon, nothing said whether it had been
visited, and a request to reconcile was silently answered with a request to tick.

This module proves the three live shapes apart, against the real CLI:

* **ordinary tick** (``--once``/``--window-seconds``) still coalesces — one owed
  occurrence per schedule, admitted through the control ref, reported as a plain
  list of receipts with no window at all;
* **``--replay-since``** scans the whole requested window in canonical order,
  attempts one bounded page of the unclaimed occurrences, and reports
  ``complete=false`` when the page did not finish the window;
* **``--reconcile``** scans the same window and retries only the unclaimed slots,
  newest first, never re-running a spent one and never becoming ordinary
  admission.

Every mode stops at the handoff's frozen cut line, a killed pass publishes no
completeness claim and is never retried as a second launch, and a rerun needs no
local state: the fence is the only memory.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.controller.cas import ControllerGit, ControllerRefused  # noqa: E402
from otto.controller.fence import (  # noqa: E402
    AMBIGUOUS,
    COMPLETED,
    DEFERRED_NO_LAUNCH,
    FAILED,
    RESERVED,
    SPENT_STATES,
    GitCasScheduleFence,
    ScheduleSlotKey,
    ScheduleStore,
)
from otto.controller.runner import ControllerRunner, ScheduleSpec, ShellLauncher  # noqa: E402
from otto.controller.service import CONTROL_REF  # noqa: E402
from otto.controller.shadow import ShadowLedger  # noqa: E402

SCHEDULE = "hourly"
CADENCE = "1h"
#: A reviewed invocation. Offline it refuses before submit (exit 4, ``failed``),
#: so every attempt lands a deterministic terminal row without a network.
COMMAND = ("python -m deploy.aws.controller.tick --host i-0123456789abcdef0 "
           "--role lead --target owner/repo#1")
HOLDER = "relay"

IDENTITY = {
    "GIT_AUTHOR_NAME": "Controller Test",
    "GIT_AUTHOR_EMAIL": "controller@example.test",
    "GIT_COMMITTER_NAME": "Controller Test",
    "GIT_COMMITTER_EMAIL": "controller@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def _clean_env(**extra: str) -> dict[str, str]:
    """The ambient environment minus any controller override, plus ``extra``."""
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("OTTO_CONTROLLER_")}
    env.update(extra)
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True,
                          check=True, env={**os.environ, **IDENTITY})


def _at(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Fenced(unittest.TestCase):
    """A disposable bare remote, one hourly schedule, and the shared helpers."""

    #: How far back the window opens. The pass's own window ends at its clock,
    #: which is always this hour's top or later, so the window always holds these
    #: occurrences and never the ones after them.
    WINDOW_HOURS = 8

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        _git(self.root, "init", "--bare", "--quiet", str(self.remote))
        self.stores: list[ScheduleStore] = []
        self.handoff = self.root / "cut.json"
        self.schedules = self.root / "schedules.json"
        self.schedules.write_text(json.dumps({"schedules": [
            {"id": SCHEDULE, "kind": "interval", "schedule": CADENCE, "owner": "otto-lead",
             "command": COMMAND}]}), encoding="utf-8")
        self.pulse = self.root / "pulse.sh"
        self.pulse.write_text("#!/bin/sh\necho '{}'\n", encoding="utf-8")
        self.pulse.chmod(0o755)
        self.top = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        self.since = self.top - timedelta(hours=self.WINDOW_HOURS)
        self.freeze(self.since)

    def freeze(self, moment: datetime) -> None:
        """Write the cutover handoff, with ``moment`` as the frozen cut line."""
        self.handoff.write_text(json.dumps(dict(
            frozen_at=_iso(moment), adopted=[], held_hosts=[], owed=[])), encoding="utf-8")

    def spec(self) -> ScheduleSpec:
        return ScheduleSpec.from_mapping({"id": SCHEDULE, "kind": "interval", "schedule": CADENCE})

    def store(self, *ids: str) -> ScheduleStore:
        store = ScheduleStore(str(self.remote), list(ids) or [SCHEDULE])
        self.addCleanup(store.close)
        self.stores.append(store)
        return store

    def bound_store(self, holder: str) -> ScheduleStore:
        """One bound store already owning the schedule, as an earlier pass left it."""
        store = self.store()
        store.bind(SCHEDULE)
        store.claim_ownership(holder)
        return store

    def fence(self, schedule_id: str = SCHEDULE) -> GitCasScheduleFence:
        fence = GitCasScheduleFence(str(self.remote), schedule_id)
        self.addCleanup(fence.close)
        return fence

    def rows(self) -> dict[str, dict]:
        """Every slot row on the schedule's ref, by canonical slot."""
        rows = {}
        for name, row in (self.fence().read().get("slots") or {}).items():
            rows[name.rpartition("@")[2]] = row
        return rows

    def seed(self, store: ScheduleStore, slot: str, state: str, *, evidence=None) -> str:
        """Write one row for ``slot`` the way an earlier pass would have."""
        intent = f"intent-{slot}"
        key = ScheduleSlotKey.of(SCHEDULE, slot)
        store.reserve_slot(key, HOLDER, 1, intent)
        if state != RESERVED:
            store.record_outcome(key, HOLDER, 1, state, {"status": state},
                                 no_launch_evidence=evidence, intent_id=intent)
        return intent

    def cli_env(self) -> dict[str, str]:
        env = _clean_env(**IDENTITY, OTTO_CONTROLLER_STATE_DIR=str(self.root),
                         OTTO_CONTROLLER_HANDOFF=str(self.handoff),
                         OTTO_CONTROLLER_LEDGER=str(self.root / "shadow.jsonl"))
        env.pop("OMP_RELEASE_PREFIX", None)
        return env

    def cli(self, *args, page: int | None = None) -> subprocess.CompletedProcess[str]:
        argv = [sys.executable, "-B", "-m", "otto.controller", "--mode", "live",
                "--repo", str(self.remote), "--schedules", str(self.schedules),
                "--pulse-cmd", str(self.pulse), "--json", "--holder", HOLDER]
        if page is not None:
            argv += ["--max-ticks", str(page)]
        return subprocess.run(argv + list(args), cwd=str(_REPO_ROOT), env=self.cli_env(),
                              capture_output=True, text=True)

    def report(self, result: subprocess.CompletedProcess[str]) -> dict:
        """Parse a recovery report and check the exit code it earned.

        Every attempt runs the real refuse-before-submit child, so a pass that
        attempted anything exits non-zero and says why; a pass with nothing left
        to do exits zero.
        """
        try:
            report = json.loads(result.stdout)
        except ValueError:
            self.fail(f"no recovery report on stdout (exit {result.returncode}): {result.stderr}")
        self.assertEqual(int(bool(report["results"])), result.returncode, result.stderr)
        if report["results"]:
            self.assertIn("did not complete cleanly", result.stderr)
        return report


class OrdinaryTickTest(_Fenced):
    """The tick path is untouched: one owed occurrence, no window, no report."""

    def test_a_windowed_pass_admits_the_single_owed_occurrence_and_publishes_no_window(self):
        result = self.cli("--once", "--window-seconds", str(self.WINDOW_HOURS * 3600))
        self.assertEqual(1, result.returncode, result.stderr)
        self.assertIn("did not complete cleanly", result.stderr)
        receipts = json.loads(result.stdout)
        # The ordinary path answers with the service's receipts, not a report: it
        # has no window to be complete about.
        self.assertIsInstance(receipts, list)
        self.assertEqual(1, len(receipts), receipts)
        self.assertEqual(SCHEDULE, receipts[0]["schedule_id"])
        self.assertEqual("failed", receipts[0]["status"])

        # One occurrence — the newest owed — was admitted. Every older occurrence
        # the same window covers was left alone: that is the coalescing the
        # ordinary tick is allowed to do and the operator modes must not silently
        # become.
        rows = self.rows()
        self.assertEqual(1, len(rows), rows)
        owed = next(iter(rows))
        eligible = self.spec().due_slots(self.since, _at(owed))
        self.assertEqual(owed, eligible[-1], "the newest owed occurrence is the one admitted")
        self.assertGreaterEqual(len(eligible), self.WINDOW_HOURS, eligible)
        self.assertEqual(FAILED, rows[owed]["state"])
        for slot in eligible[:-1]:
            self.assertNotIn(slot, rows, f"{slot} must not have been visited")


class ReplayAndReconcileTest(_Fenced):
    """Replay and reconciliation scan the whole window and never become a tick."""

    def setUp(self) -> None:
        super().setUp()
        self.cut = self.since + timedelta(hours=2)
        self.freeze(self.cut)
        self.owner = self.bound_store(HOLDER)
        #: written by the previous pass, none of them re-runnable except a
        #: deferral that carries its own no-launch proof.
        self.spent = self.offset(3)
        self.unknown = self.offset(4)
        self.held = self.offset(5)
        self.deferred = [self.offset(6), self.offset(7)]
        self.spare = self.offset(8)

    def offset(self, hours: float) -> str:
        return _iso(self.since + timedelta(hours=hours))

    def prepare(self) -> dict[str, str]:
        store = self.owner
        intents = {
            self.spent: self.seed(store, self.spent, COMPLETED),
            self.unknown: self.seed(store, self.unknown, AMBIGUOUS),
            self.held: self.seed(store, self.held, RESERVED),
        }
        for slot in self.deferred:
            intents[slot] = self.seed(store, slot, DEFERRED_NO_LAUNCH,
                                      evidence={"reason": "host lock busy"})
        return intents

    def unclaimed(self, window: list[str]) -> list[str]:
        """The occurrences of ``window`` past the cut line that nothing holds.

        Recomputed from the fence rather than remembered, because the pass's own
        window ends at its clock: an occurrence the previous call spent is no
        longer unclaimed, and one appearing later is.
        """
        rows = self.rows()
        free = []
        for slot in window:
            if _at(slot) <= self.cut:
                continue
            row = rows.get(slot)
            if row is None or (row["state"] == DEFERRED_NO_LAUNCH
                               and row.get("no_launch_evidence")):
                free.append(slot)
        return free

    def window(self, report: dict) -> list[str]:
        return self.spec().due_slots(_at(report["since"]), _at(report["until"]))

    def test_replay_scans_the_whole_window_and_attempts_it_in_canonical_order(self):
        self.prepare()
        result = self.cli("--replay-since", _iso(self.since), page=2)
        report = self.report(result)

        self.assertEqual("replay", report["mode"])
        self.assertEqual(_iso(self.since), report["since"])
        self.assertEqual(_iso(self.cut), report["cut_line"])
        window = self.window(report)
        pre_cut = [slot for slot in window if _at(slot) <= self.cut]
        self.assertEqual(2, len(pre_cut))
        # The page is the two *oldest* unclaimed occurrences — canonical order,
        # not newest first — and the scan behind it covers the whole window: the
        # three occurrences the previous pass spent or left held are reported,
        # never re-run.
        self.assertEqual([self.deferred[0], self.deferred[1]],
                         [r["canonical_utc_slot"] for r in report["results"]])
        self.assertEqual(len(window) - len(pre_cut) - 3, report["scanned"])
        self.assertEqual(2, report["attempted"])
        self.assertGreater(report["scanned"], report["attempted"])
        self.assertFalse(report["complete"], "a page short of the window is never complete")
        self.assertEqual({COMPLETED: 1, AMBIGUOUS: 1, RESERVED: 1}, report["skipped"])
        # The cut line is absolute: pre-cut-line occurrences are named as such
        # and never touched.
        self.assertEqual([f"{SCHEDULE}@{slot}" for slot in pre_cut], report["before_cut_line"])

        rows = self.rows()
        # A deferral carrying its own no-launch proof is retryable, and the retry
        # is visible: both deferred rows moved on to a terminal outcome.
        for slot in self.deferred:
            self.assertEqual(FAILED, rows[slot]["state"], slot)
        self.assertEqual(COMPLETED, rows[self.spent]["state"])
        self.assertEqual(AMBIGUOUS, rows[self.unknown]["state"])
        self.assertEqual(RESERVED, rows[self.held]["state"])
        for slot in pre_cut + [self.spare]:
            self.assertNotIn(slot, rows, f"{slot} must not have been visited")
        self.assertEqual({}, controller_state(self.remote),
                         "a recovery pass must not create control-ref state")

    def test_reconcile_drains_the_window_newest_first_without_ever_rerunning_a_slot(self):
        intents = self.prepare()
        args = ("--replay-since", _iso(self.since), "--reconcile")

        pages: list[list[str]] = []
        while True:
            page = self.report(self.cli(*args, page=2))
            window = self.window(page)
            attempted = [r["canonical_utc_slot"] for r in page["results"]]
            # What the fence still owes, read after the pass: the scan counted
            # exactly these plus what it attempted, and it attempted newest
            # first, so nothing it left behind is newer than what it ran.
            left = self.unclaimed(window)
            if not pages:
                self.assertEqual("reconcile", page["mode"])
                # Newest first — the opposite end of the window from the replay
                # page, which took the oldest two.
                self.assertEqual([self.spare, self.deferred[1]], attempted)
                self.assertEqual({COMPLETED: 1, AMBIGUOUS: 1, RESERVED: 1}, page["skipped"])
            self.assertEqual([], [slot for slot in left if slot in attempted])
            self.assertEqual(len(left) + len(attempted), page["scanned"])
            # Completeness is exactly "the window was fully attempted", never
            # "this page did something".
            self.assertEqual(page["scanned"] == page["attempted"], page["complete"])
            if not attempted:
                self.assertEqual(0, page["scanned"])
                self.assertTrue(page["complete"])
                break
            if left:
                self.assertGreater(min(attempted), max(left))
            pages.append(attempted)
        # Every unclaimed occurrence was attempted exactly once, newest first,
        # and no page ever re-ran one an earlier page had spent.
        self.assertEqual([[self.spare, self.deferred[1]], [self.deferred[0]]], pages)

        # A pass with no page bound of its own takes the default and still finds
        # nothing left; it is idempotent, not a second attempt at anything.
        clean = self.report(self.cli(*args))
        self.assertEqual([], clean["results"])
        self.assertEqual(0, clean["scanned"])
        self.assertTrue(clean["complete"])

        # Nothing was ever re-run: what the earlier passes spent stays spent —
        # same state, same attempt identity — while every occurrence this drain
        # attempted exactly once carries its own new outcome.
        rows = self.rows()
        for slot in (self.spent, self.unknown, self.held):
            self.assertEqual(intents[slot], rows[slot]["intent_id"], slot)
        self.assertEqual(RESERVED, rows[self.held]["state"])
        self.assertEqual(COMPLETED, rows[self.spent]["state"])
        self.assertEqual(AMBIGUOUS, rows[self.unknown]["state"])
        for slot in (*self.deferred, self.spare):
            self.assertEqual(FAILED, rows[slot]["state"], slot)

    def test_reconcile_over_a_seconds_window_is_the_same_operation(self):
        # ``--window-seconds`` is how the installed timer spells its window; with
        # ``--reconcile`` it is the same bounded retry, not a wider tick.
        self.prepare()
        report = self.report(self.cli("--window-seconds", str(self.WINDOW_HOURS * 3600),
                                      "--reconcile", page=2))
        self.assertEqual("reconcile", report["mode"])
        self.assertEqual(_iso(self.cut), report["cut_line"])
        self.assertEqual(2, report["attempted"])
        self.assertEqual(report["scanned"] == report["attempted"], report["complete"])
        self.assertIsNotNone(_at(report["since"]))

    def test_reconcile_without_a_window_is_refused_rather_than_guessed(self):
        result = self.cli("--once", "--reconcile")
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertIn("--replay-since", result.stderr)


class InterruptedRecoveryTest(_Fenced):
    """A killed pass claims nothing, and its attempt is never made twice."""

    def setUp(self) -> None:
        super().setUp()
        self.bound_store(HOLDER)

    def argv(self) -> list[str]:
        return [sys.executable, "-B", "-m", "otto.controller", "--mode", "live",
                "--repo", str(self.remote), "--schedules", str(self.schedules),
                "--pulse-cmd", str(self.pulse), "--json", "--holder", HOLDER,
                "--replay-since", _iso(self.since), "--max-ticks", "2"]

    def run_cli(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(self.argv(), cwd=str(_REPO_ROOT), env=self.cli_env(),
                              capture_output=True, text=True)

    def kill_midway(self) -> tuple[subprocess.CompletedProcess[str], dict[str, dict]]:
        """Start a pass and kill it once its first attempt is on the record."""
        process = subprocess.Popen(self.argv(), cwd=str(_REPO_ROOT), env=self.cli_env(),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not self.rows():
            time.sleep(0.02)
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        stdout, stderr = process.communicate(timeout=60)
        self.assertEqual(-signal.SIGKILL, process.returncode)
        return (subprocess.CompletedProcess(self.argv(), process.returncode, stdout, stderr),
                self.rows())

    def test_a_killed_pass_claims_nothing_and_its_attempt_is_never_repeated(self):
        killed, rows = self.kill_midway()
        self.assertTrue(rows, "the killed pass must have an attempt on the record")
        # The pass publishes its report only when it finishes, so a killed scan
        # can never be read as a finished one.
        self.assertEqual("", killed.stdout.strip())
        spent = {slot: row for slot, row in rows.items() if row["state"] in SPENT_STATES}
        self.assertTrue(spent, rows)
        self.assertLessEqual(len(spent), 2, "a bounded page attempts at most its page")

        # Clean local state: everything the controller wrote outside the fence is
        # disposable, and the fence alone must carry the recovery forward.
        shutil.rmtree(self.root / "receipts", ignore_errors=True)
        for leftover in self.root.glob("shadow.jsonl*"):
            leftover.unlink()
        self.assertEqual({}, controller_state(self.remote),
                         "recovery keeps its memory in the fence, not in the control ref")

        resumed = self.run_cli()
        report = json.loads(resumed.stdout)
        window = self.spec().due_slots(_at(report["since"]), _at(report["until"]))
        self.assertEqual(1, resumed.returncode, resumed.stderr)
        # The killed occurrence is reported as spent, never attempted a second
        # time, and its row still names the attempt that made it.
        self.assertEqual([], [r["canonical_utc_slot"] for r in report["results"]
                              if r["canonical_utc_slot"] in spent])
        after = self.rows()
        for slot, row in spent.items():
            self.assertEqual(row["state"], after[slot]["state"], slot)
            self.assertEqual(row["intent_id"], after[slot]["intent_id"], slot)
        self.assertEqual(len(spent), sum(count for state, count in report["skipped"].items()
                                         if state in SPENT_STATES))
        # The scan still reaches the boundary, and one page does not finish it.
        self.assertEqual(len(window) - len(spent), report["scanned"])
        self.assertEqual(2, report["attempted"])
        self.assertFalse(report["complete"])
        # The page is the two oldest occurrences the killed pass did not spend,
        # and everything it did spend is reported as spent.
        self.assertEqual([slot for slot in window if slot not in spent][:2],
                         [r["canonical_utc_slot"] for r in report["results"]])


class RecoveryScanUnitTest(_Fenced):
    """The runner-level rules behind the CLI: bounded attempts, honest scan."""

    def launcher(self, **kwargs) -> ShellLauncher:
        kwargs.setdefault("receipts_dir", self.root / "receipts")
        kwargs.setdefault("host_lock", self.root / "host.lock")
        launcher = ShellLauncher(**kwargs)
        self.addCleanup(launcher.close)
        return launcher

    def runner(self, store: ScheduleStore, *, holder: str) -> ControllerRunner:
        runner = ControllerRunner([{"id": SCHEDULE, "kind": "interval", "schedule": "1h",
                                    "owner": "o", "command": "true"}],
                                  fence=store, mode="live", launcher=self.launcher(),
                                  ledger=ShadowLedger(self.root / "shadow.jsonl"), holder=holder)
        runner.bind_pulse_runner(lambda argv: subprocess.CompletedProcess(argv, 0, "{}", ""))
        return runner

    def build(self, owner: str = "host-a") -> tuple[ScheduleStore, ControllerRunner]:
        """A store the schedule is bound to, owned by ``owner``, and its runner."""
        store = self.bound_store(owner)
        return store, self.runner(store, holder=owner)

    def setUp(self) -> None:
        super().setUp()
        self.since = _at("2026-02-01T00:00:00Z")
        self.now = _at("2026-02-01T06:00:00Z")
        self.slots = [f"2026-02-01T0{hour}:00:00Z" for hour in range(1, 7)]

    def test_the_scan_reaches_the_boundary_while_the_page_stays_bounded(self):
        _store, runner = self.build()
        self.assertEqual(self.slots, self.spec().due_slots(self.since, self.now))

        newest = runner.recovery_plan(self.since, self.now, max_slots=2)
        self.assertEqual(6, newest.scanned)
        self.assertEqual(self.slots[-2:][::-1], [slot for _sid, slot in newest.page])
        self.assertFalse(newest.complete)

        oldest = runner.recovery_plan(self.since, self.now, max_slots=2, order="oldest")
        self.assertEqual(self.slots[:2], [slot for _sid, slot in oldest.page])
        self.assertFalse(oldest.complete)
        with self.assertRaises(ControllerRefused):
            runner.recovery_plan(self.since, self.now, max_slots=0)

    def test_a_spent_or_held_occurrence_is_reported_never_attempted(self):
        # Every row below was written by the *previous* owner; the pass that runs
        # now owns the ref at a later generation and must still leave them alone.
        store, _previous = self.build(owner="relay")
        store.reserve_slot(ScheduleSlotKey.of(SCHEDULE, self.slots[0]), "relay", 1, "i1")
        store.record_outcome(ScheduleSlotKey.of(SCHEDULE, self.slots[0]), "relay", 1,
                             COMPLETED, {"status": "ok"}, intent_id="i1")
        store.reserve_slot(ScheduleSlotKey.of(SCHEDULE, self.slots[1]), "relay", 1, "i2")
        store.record_outcome(ScheduleSlotKey.of(SCHEDULE, self.slots[1]), "relay", 1,
                             AMBIGUOUS, {"status": "unknown"}, intent_id="i2")
        store.reserve_slot(ScheduleSlotKey.of(SCHEDULE, self.slots[2]), "relay", 1, "i3")
        deferred = ScheduleSlotKey.of(SCHEDULE, self.slots[3])
        store.reserve_slot(deferred, "relay", 1, "i4")
        store.record_outcome(deferred, "relay", 1, DEFERRED_NO_LAUNCH, {"rc": 75},
                             no_launch_evidence={"reason": "busy"}, intent_id="i4")
        store.claim_ownership("host-a")

        run = self.runner(store, holder="host-a").run_recovery(
            self.since, self.now, max_slots=10, order="oldest", mode="replay")
        self.assertEqual(self.slots[3:], [decision.canonical_utc_slot for decision in run.decisions])
        self.assertEqual({"reserve"}, {decision.action for decision in run.decisions})
        self.assertEqual({COMPLETED: 1, AMBIGUOUS: 1, RESERVED: 1}, run.plan.skipped)
        self.assertEqual(3, run.plan.scanned)
        self.assertEqual(3, run.attempted)
        self.assertTrue(run.plan.complete)
        # The retried deferral moved on; the spent and held rows were not touched.
        self.assertEqual(COMPLETED, store.fence_for(SCHEDULE).reservation(deferred).state)
        self.assertEqual("i1", store.fence_for(SCHEDULE).reservation(
            ScheduleSlotKey.of(SCHEDULE, self.slots[0])).intent_id)
        self.assertEqual(AMBIGUOUS, store.fence_for(SCHEDULE).reservation(
            ScheduleSlotKey.of(SCHEDULE, self.slots[1])).state)
        self.assertEqual("i3", store.fence_for(SCHEDULE).reservation(
            ScheduleSlotKey.of(SCHEDULE, self.slots[2])).intent_id)

    def test_the_cut_line_is_absolute_even_when_the_window_predates_it(self):
        _store, runner = self.build()
        cut = _at("2026-02-01T03:00:00Z")
        plan = runner.recovery_plan(self.since, self.now, cut_line=cut, max_slots=10,
                                    order="oldest")
        self.assertEqual([(SCHEDULE, slot) for slot in self.slots[:3]], list(plan.before_cut_line))
        self.assertEqual(self.slots[3:], [slot for _sid, slot in plan.unclaimed])
        self.assertEqual(_iso(cut), plan.cut_line)
        self.assertTrue(plan.complete)

    def test_a_live_job_is_left_to_its_holder(self):
        _store, runner = self.build()
        run = runner.run_recovery(self.since, self.now, max_slots=10,
                                  live_jobs=(f"{SCHEDULE}@{self.slots[5]}",))
        self.assertEqual(5, run.plan.scanned)
        self.assertEqual(1, run.plan.skipped.get("live"))
        self.assertEqual(6, len(run.plan.unclaimed) + run.plan.skipped["live"])

    def test_a_schedule_outside_the_selection_is_never_scanned(self):
        _store, runner = self.build()
        plan = runner.recovery_plan(self.since, self.now, max_slots=10, selected=set())
        self.assertEqual(0, plan.scanned)
        self.assertEqual((), plan.before_cut_line)
        self.assertTrue(plan.complete)


def controller_state(remote: Path) -> dict:
    """The control ref's tree, read-only: ``{}`` when the ref does not exist."""
    control = ControllerGit(str(remote), ref=CONTROL_REF)
    try:
        sha, blobs = control.read_tree()
    finally:
        control.close()
    if sha is None:
        return {}
    return {name: len(payload) for name, payload in blobs.items()}


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
