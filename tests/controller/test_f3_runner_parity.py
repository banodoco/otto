"""P4-5a F3 proof: the launcher is execution-parity with the relay's executor.

``ControllerRunner._default_launch`` no longer runs ``subprocess.run(shell=True)``
with no bound. It delegates to :class:`otto.controller.runner.ShellLauncher`,
which this module proves keeps the executor contract:

* **bounded admission** — at most :data:`MAX_IN_FLIGHT` jobs run at once, and a
  full host defers (exit 75) instead of queueing without bound;
* **shared per-host exclusion** — a second launcher on one host dispatches
  nothing;
* **a wedged child** is killed with its whole process group, bounded, and is
  never a success;
* **a non-zero child exit** leaves a terminal ``failed`` row — never
  ``dispatched`` — and reaches the CLI as a non-zero exit;
* **the obligation envelope** (``OTTO_SCHEDULE`` / ``OTTO_OWNER`` /
  ``OTTO_SLOT_OB``), ``cwd``, a persisted receipt and ``notify_on`` parity;
* **47/47 schedule coverage** at production cadence.
"""

from __future__ import annotations

import hashlib
import json
import os
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter
from unittest import mock
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto.controller.fence import (  # noqa: E402
    AMBIGUOUS,
    COMPLETED,
    DEFERRED_NO_LAUNCH,
    FAILED,
    GitCasScheduleFence,
    ReservationRefused,
    ScheduleSlotKey,
    ScheduleStore,
)
from otto.controller.runner import (  # noqa: E402
    MAX_IN_FLIGHT,
    ControllerRunner,
    ScheduleSpec,
    ShellLauncher,
    _notify_wanted,
)
from otto.controller.relay_fence import RelayFenceAdapter  # noqa: E402
from otto.controller.service import ControllerService  # noqa: E402
from otto.controller.shadow import ShadowLedger  # noqa: E402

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


def _clean_env(**extra: str) -> dict[str, str]:
    """The ambient environment minus any controller override, plus ``extra``.

    A developer shell or CI runner that happens to export ``OTTO_CONTROLLER_*``
    must not change what a spawned ``python -m otto.controller`` reads.
    """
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


def _sleep_command(seconds: float) -> str:
    return f'{sys.executable} -c "import time;time.sleep({seconds})"'


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        _git(self.root, "init", "--bare", "--quiet", str(self.remote))
        self.receipts = self.root / "receipts"
        self.host_lock = self.root / "host.lock"
        self.stores: list[ScheduleStore] = []

    def launcher(self, **kwargs) -> ShellLauncher:
        kwargs.setdefault("receipts_dir", self.receipts)
        kwargs.setdefault("host_lock", self.host_lock)
        launcher = ShellLauncher(**kwargs)
        self.addCleanup(launcher.close)
        return launcher

    def store(self, *ids: str) -> ScheduleStore:
        store = ScheduleStore(str(self.remote), list(ids) or [SCHEDULE])
        self.addCleanup(store.close)
        self.stores.append(store)
        return store

    def runner(self, rows, store, launcher, **kwargs) -> ControllerRunner:
        runner = ControllerRunner(
            rows, fence=store, mode=kwargs.pop("mode", "live"), launcher=launcher,
            ledger=ShadowLedger(self.root / "shadow.jsonl"), **kwargs)
        runner.bind_pulse_runner(
            lambda argv: subprocess.CompletedProcess(argv, 0, "{}", ""))
        return runner

    @staticmethod
    def spec(**row) -> ScheduleSpec:
        row.setdefault("id", SCHEDULE)
        row.setdefault("kind", "once")
        row.setdefault("schedule", SLOT)
        return ScheduleSpec.from_mapping(row)


class EnvelopeAndReceiptTest(_Base):
    def test_the_obligation_envelope_cwd_and_receipt_are_real(self):
        workdir = self.root / "workdir"
        workdir.mkdir()
        command = (f'printf "%s|%s|%s" "$OTTO_SCHEDULE" "$OTTO_OWNER" "$OTTO_SLOT_OB" '
                   f'> env.txt; pwd > pwd.txt')
        spec = self.spec(owner="otto-lead", cwd=str(workdir), command=command)
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        receipt = self.launcher()(spec, key, "intent-xyz")

        self.assertEqual("ok", receipt["status"])
        self.assertEqual(0, receipt["returncode"])
        self.assertEqual(f"{SCHEDULE}|otto-lead|{SCHEDULE}@{SLOT}",
                         (workdir / "env.txt").read_text(encoding="utf-8"))
        self.assertTrue(workdir.samefile((workdir / "pwd.txt").read_text(encoding="utf-8").strip()))
        # A real receipt is persisted, and it is the same object the caller saw.
        saved = json.loads(Path(receipt["receipt_path"]).read_text(encoding="utf-8"))
        self.assertEqual(receipt["job_id"], saved["job_id"])
        self.assertEqual("intent-xyz", saved["intent_id"])
        self.assertEqual(0, saved["returncode"])
        self.assertEqual("failure", saved["notify_on"])
        self.assertFalse(saved["notify_requested"])
        self.assertFalse(saved["queued"])
        self.assertIsNone(saved["delivered"])

    def test_notify_on_parity(self):
        self.assertTrue(_notify_wanted(None, 1))
        self.assertFalse(_notify_wanted(None, 0))
        self.assertFalse(_notify_wanted("never", 1))
        self.assertTrue(_notify_wanted("always", 0))
        self.assertTrue(_notify_wanted([2, 3], 3))
        self.assertFalse(_notify_wanted([2, 3], 1))

    def test_a_failing_command_queues_a_redacted_event_without_claiming_delivery(self):
        receipt = self.launcher()(self.spec(command="echo private; false"),
                                  ScheduleSlotKey.of(SCHEDULE, SLOT), "intent-f")
        self.assertEqual("failed", receipt["status"])
        saved = Path(receipt["receipt_path"]).read_text()
        self.assertNotIn("private", saved)
        self.assertTrue(receipt["notify_requested"])
        self.assertTrue(receipt["queued"])
        self.assertIsNone(receipt["delivered"])
        self.assertEqual(receipt["job_id"], json.loads(saved)["pending_notify"]["job_id"])


class AdmissionTest(_Base):
    def test_admission_is_bounded_at_max_in_flight(self):
        launcher = self.launcher(max_in_flight=3, admission_wait_s=30.0)
        spec = self.spec(command=_sleep_command(0.4))
        threads = []
        for index in range(8):
            key = ScheduleSlotKey.of(SCHEDULE, _iso(_at(SLOT) + timedelta(seconds=index)))
            threads.append(threading.Thread(target=launcher, args=(spec, key, f"i{index}")))
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertLessEqual(launcher._inflight_peak, 3)
        self.assertGreaterEqual(launcher._inflight_peak, 2, "jobs should overlap")

    def test_a_full_host_defers_rather_than_queueing(self):
        launcher = self.launcher(max_in_flight=1, admission_wait_s=0.2)
        blocker = threading.Thread(
            target=launcher, args=(self.spec(command=_sleep_command(2.0)),
                                   ScheduleSlotKey.of(SCHEDULE, SLOT), "i-block"))
        blocker.start()
        try:
            deadline = time.monotonic() + 10
            while launcher._inflight < 1 and time.monotonic() < deadline:
                time.sleep(0.01)
            receipt = launcher(self.spec(command="true"),
                               ScheduleSlotKey.of(SCHEDULE, "2026-01-01T05:00:00Z"), "i-next")
        finally:
            blocker.join(timeout=30)
        self.assertEqual("deferred", receipt["status"])
        self.assertEqual(75, receipt["returncode"])
        self.assertIn("in flight", receipt["reason"])

    def test_a_second_launcher_on_the_same_host_dispatches_nothing(self):
        holder = self.launcher()
        self.assertTrue(holder._acquire_host_lock())
        loser = self.launcher()
        receipt = loser(self.spec(command="true"), ScheduleSlotKey.of(SCHEDULE, SLOT), "i-l")
        self.assertEqual("deferred", receipt["status"])
        self.assertEqual(75, receipt["returncode"])
        self.assertIn("host lock", receipt["reason"])


class WedgedChildTest(_Base):
    def test_a_wedged_child_is_killed_and_is_not_a_success(self):
        launcher = self.launcher(timeout_s=0.5)
        spec = self.spec(command=_sleep_command(30))
        started = time.monotonic()
        receipt = launcher(spec, ScheduleSlotKey.of(SCHEDULE, SLOT), "i-wedge")
        elapsed = time.monotonic() - started

        self.assertEqual("timeout", receipt["status"])
        self.assertTrue(receipt["timed_out"])
        self.assertNotEqual(0, receipt["returncode"])
        self.assertLess(elapsed, 10, "the timeout, not the child, bounds the attempt")
        with self.assertRaises(ProcessLookupError):
            os.kill(receipt["pid"], 0)


class DeferralProofTest(_Base):
    """RS4 F3 (controller half): a bare exit 75 is never proof of non-launch.

    The production adapters (``deploy/aws/controller/{tick,intake}.py``) report
    ``launched``/``woke`` explicitly — ``deploy/aws/controller/{convert,intake}``
    already refuse a bare ``deferred``. The runner must hold the same line: an
    adapter deferral is retry authority only with an affirmative
    ``woke``/``launched`` of ``False``; missing or contradictory launch
    information is an ``unknown`` outcome, never evidence it may manufacture
    from the local intent, return code and clock.
    """

    #: A deferred adapter, stood in for by a one-liner that prints ``payload``
    #: and exits 75. ``adapter_argv`` is patched so the real AWS module is not
    #: spawned; the command's shape still marks the schedule as a tick adapter.
    _TICK = "python3 -m deploy.aws.controller.tick --host host-a"

    def _deferring(self, payload: dict):
        script = f"import json,sys;print(json.dumps({payload!r}));sys.exit(75)"
        patch = mock.patch.object(ScheduleSpec, "adapter_argv",
                                  lambda self: [sys.executable, "-c", script])
        return patch

    def test_a_bare_deferral_without_a_launch_indicator_is_unknown(self):
        with self._deferring({"status": "deferred"}):
            receipt = self.launcher()(self.spec(target_instance="host-a",
                                                command=self._TICK),
                                      ScheduleSlotKey.of(SCHEDULE, SLOT), "intent-f3")
        self.assertEqual("unknown", receipt["status"])
        self.assertEqual(1, receipt["returncode"])

    def test_an_affirmative_non_launch_deferral_is_kept(self):
        with self._deferring({"status": "deferred", "launched": False}):
            receipt = self.launcher()(self.spec(target_instance="host-a",
                                                command=self._TICK),
                                      ScheduleSlotKey.of(SCHEDULE, SLOT), "intent-f3")
        self.assertEqual("deferred", receipt["status"])
        self.assertEqual(75, receipt["returncode"])

    def test_a_contradictory_woke_false_launched_true_is_unknown(self):
        # ``woke=False`` alone is not proof when ``launched=True`` contradicts
        # it: a tick schedule (whose ``confirmed`` never reads the indicator)
        # must still collapse the pair.
        with self._deferring({"status": "deferred", "woke": False, "launched": True}):
            receipt = self.launcher()(self.spec(target_instance="host-a",
                                                command=self._TICK),
                                      ScheduleSlotKey.of(SCHEDULE, SLOT), "intent-f3")
        self.assertEqual("unknown", receipt["status"])
        self.assertEqual(1, receipt["returncode"])

    def test_a_contradictory_woke_true_launched_false_is_unknown(self):
        with self._deferring({"status": "deferred", "woke": True, "launched": False}):
            receipt = self.launcher()(self.spec(target_instance="host-a",
                                                command=self._TICK),
                                      ScheduleSlotKey.of(SCHEDULE, SLOT), "intent-f3")
        self.assertEqual("unknown", receipt["status"])
        self.assertEqual(1, receipt["returncode"])

    def test_a_bare_deferral_grants_no_retry_authority(self):
        store = self.store(SCHEDULE)
        runner = self.runner(
            [{"id": SCHEDULE, "kind": "once", "schedule": SLOT, "owner": "o",
              "target_instance": "host-a", "command": self._TICK}],
            store, self.launcher(), holder="host-a")
        with self._deferring({"status": "deferred"}):
            decisions = runner.run_once(_at(SLOT), since=_at("2026-01-01T02:59:00Z"))
        self.assertEqual(["ambiguous"], [decision.action for decision in decisions])
        row = store.fence_for(SCHEDULE).reservation(ScheduleSlotKey.of(SCHEDULE, SLOT))
        self.assertEqual(AMBIGUOUS, row.state)
        self.assertNotEqual(DEFERRED_NO_LAUNCH, row.state)


class NonZeroExitTest(_Base):
    def test_a_nonzero_child_exit_leaves_a_failed_row_never_dispatched(self):
        store = self.store(SCHEDULE)
        runner = self.runner([{"id": SCHEDULE, "kind": "once", "schedule": SLOT,
                               "owner": "o", "command": "false"}], store, self.launcher(),
                             holder="host-a")
        decisions = runner.run_once(_at(SLOT), since=_at("2026-01-01T02:59:00Z"))
        self.assertEqual(["failed"], [decision.action for decision in decisions])
        row = store.fence_for(SCHEDULE).reservation(ScheduleSlotKey.of(SCHEDULE, SLOT))
        self.assertEqual(FAILED, row.state)
        self.assertNotEqual("dispatched", row.state)

    def live_cli(self, *args):
        pulse = self.root / "pulse.sh"
        pulse.write_text("#!/bin/sh\necho '{}'\n", encoding="utf-8")
        pulse.chmod(0o755)
        schedules = self.root / "schedules.json"
        schedules.write_text(json.dumps({"schedules": [
            {"id": SCHEDULE, "kind": "once", "schedule": SLOT, "owner": "o",
             "command": "python -m deploy.aws.controller.tick --host i-0123456789abcdef0 "
                        "--role lead --target owner/repo#1"}]}), encoding="utf-8")
        env = _clean_env(**IDENTITY, OTTO_CONTROLLER_STATE_DIR=str(self.root),
                         OTTO_CONTROLLER_HANDOFF=str(self.root / "cut.json"),
                         OTTO_CONTROLLER_LEDGER=str(self.root / "shadow.jsonl"))
        env.pop("OMP_RELEASE_PREFIX", None)  # real pre-submit refusal, no network
        return subprocess.run(
            [sys.executable, "-B", "-m", "otto.controller", "--mode", "live",
             "--repo", str(self.remote), "--schedules", str(schedules),
             "--pulse-cmd", str(pulse), "--replay-since", "2026-01-01T02:59:00Z", "--json", *args],
            cwd=str(_REPO_ROOT), env=env, capture_output=True, text=True)

    def test_finite_live_cannot_bypass_handoff_even_with_explicit_replay_or_reconcile(self):
        missing = self.live_cli("--once")
        self.assertNotEqual(0, missing.returncode)
        self.assertIn("cut.json", missing.stderr)
        (self.root / "cut.json").write_text(json.dumps(dict(frozen_at=SLOT, adopted=[], held_hosts=[], owed=[])))
        # Both operator modes report what they scanned. The one occurrence in the
        # window sits exactly on the frozen cut line, so it is reported as
        # pre-cut-line and never attempted — and the run is honestly complete.
        for args, mode in ((["--once"], "replay"), (["--max-ticks", "2", "--reconcile"], "reconcile")):
            result = self.live_cli(*args)
            self.assertEqual(0, result.returncode, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(mode, report["mode"])
            self.assertEqual([], report["results"])
            self.assertEqual(0, report["scanned"])
            self.assertTrue(report["complete"])
            self.assertEqual([f"{SCHEDULE}@{SLOT}"], report["before_cut_line"])
        self.assertIsNone(self.store().fence_for(SCHEDULE).reservation(SCHEDULE, SLOT))
        self.assertFalse(self.receipts.exists())

    def test_the_cli_exits_nonzero_on_a_failed_child_and_leaves_no_dispatched_row(self):
        (self.root / "cut.json").write_text(json.dumps(dict(
            frozen_at="2026-01-01T02:59:30Z", adopted=[], held_hosts=[], owed=[])))
        result = self.live_cli("--once")
        self.assertEqual(1, result.returncode, result.stderr)
        self.assertIn("did not complete cleanly", result.stderr)
        fence = GitCasScheduleFence(str(self.remote), SCHEDULE)
        self.addCleanup(fence.close)
        row = fence.reservation(ScheduleSlotKey.of(SCHEDULE, SLOT))
        self.assertEqual(FAILED, row.state)


class ClockAndReplayTest(_Base):
    def test_a_clock_jump_never_launches_a_slot_twice(self):
        store = self.store(SCHEDULE)
        runner = self.runner([{"id": SCHEDULE, "kind": "interval", "schedule": "1h",
                               "owner": "o", "command": "true"}], store, self.launcher(),
                             holder="host-a")
        first = runner.run_once(_at("2026-02-01T02:00:00Z"), since=_at("2026-02-01T00:00:00Z"))
        self.assertEqual(["reserve", "reserve"], [decision.action for decision in first])
        # The clock jumps forward and the same window is replayed: the spent slots
        # are refused, never launched again.
        again = runner.run_once(_at("2026-02-01T02:00:00Z"), since=_at("2026-02-01T00:00:00Z"))
        self.assertEqual(["skip_spent", "skip_spent"], [decision.action for decision in again])
        later = runner.run_once(_at("2026-02-01T04:00:00Z"), since=_at("2026-02-01T02:00:00Z"))
        self.assertEqual(["reserve", "reserve"], [decision.action for decision in later])

    def test_a_deferred_slot_re_arms_once_and_never_duplicates(self):
        store = self.store(SCHEDULE)
        store.bind(SCHEDULE)
        store.claim_ownership("host-a")
        key = ScheduleSlotKey.of(SCHEDULE, SLOT)
        store.reserve_slot(key, "host-a", 1, "intent-a")
        store.record_outcome(key, "host-a", 1, DEFERRED_NO_LAUNCH, {"rc": 75},
                             no_launch_evidence={"reason": "host lock busy"},
                             intent_id="intent-a")
        runner = self.runner([{"id": SCHEDULE, "kind": "once", "schedule": SLOT,
                               "owner": "o", "command": "true"}], store, self.launcher(),
                             holder="host-a")
        page = runner.reconcile_unclaimed_slots(_at("2026-01-01T00:00:00Z"),
                                                _at("2026-01-01T04:00:00Z"), max_slots=5)
        self.assertEqual(["reserve"], [decision.action for decision in page])
        self.assertEqual(COMPLETED, store.fence_for(SCHEDULE).reservation(key).state)
        self.assertEqual([], runner.reconcile_unclaimed_slots(
            _at("2026-01-01T00:00:00Z"), _at("2026-01-01T04:00:00Z"), max_slots=5))

    def test_git_alone_rebuilds_the_state_after_local_state_is_deleted(self):
        store = self.store(SCHEDULE)
        runner = self.runner([{"id": SCHEDULE, "kind": "once", "schedule": SLOT,
                               "owner": "o", "command": "true"}], store, self.launcher(),
                             holder="host-a")
        runner.run_once(_at(SLOT), since=_at("2026-01-01T02:59:00Z"))
        # Delete every local artefact the controller wrote: the shadow ledger and
        # the receipts. The fence itself lives only in Git.
        ledger = self.root / "shadow.jsonl"
        if ledger.exists():
            ledger.unlink()
        shutil.rmtree(self.receipts, ignore_errors=True)
        # A brand-new fence, a brand-new mirror, reads the same remote and sees
        # the same terminal row — Git alone is the authority.
        fresh = GitCasScheduleFence(str(self.remote), SCHEDULE)
        self.addCleanup(fresh.close)
        self.assertEqual(COMPLETED,
                         fresh.reservation(ScheduleSlotKey.of(SCHEDULE, SLOT)).state)
        # And no SQLite store was ever written: there is no local database to lose.
        self.assertEqual([], [p for p in self.root.rglob("*")
                              if p.suffix in (".db", ".sqlite", ".sqlite3")])

    def test_drain_fence_midflight_archive_loss_recovery_and_reversal(self):
        now = _at(SLOT)
        clock = lambda: now
        legacy = self.root / "relay"
        legacy.mkdir(mode=0o700)
        archive = self.root / "archive"
        archive.mkdir(mode=0o700)
        ledgers = ("ledger.sqlite3", "claims.sqlite3")
        with closing(sqlite3.connect(legacy / ledgers[0])) as db, db:
            db.execute("CREATE TABLE obligation(ob, owner, opened_at, due_at, ref, closed_at)")
            db.execute("INSERT INTO obligation VALUES ('ask-coordinator:123:1:42','lead',?,NULL,NULL,NULL)", (SLOT,))
        with closing(sqlite3.connect(legacy / ledgers[1])) as db, db:
            db.execute("CREATE TABLE pending(slot PRIMARY KEY)")
            db.execute("INSERT INTO pending VALUES (?)", (SLOT,))
        (legacy / "cursor.json").write_text('{"last_comment_id":42}')
        (legacy / "registry.json").write_text('{"monitors":[{"id":"mon-a"}]}')
        (legacy / "monitor.json").write_text('{"mon-a":{"last_seen":42}}')
        (legacy / "relay.service").write_text("[Service]\nExecStart=/opt/relay\n")
        # The writer has drained and closed both ledgers. Hash the source,
        # not the copy whose completeness we are about to check.
        manifest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in legacy.iterdir()}
        for name in manifest:
            shutil.copyfile(legacy / name, archive / name)
            (archive / name).chmod(0o600)

        def verify(folder):
            for name, digest in manifest.items():
                path = folder / name
                if path.stat().st_mode & 0o077 or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError(f"unsafe archive: {name}")
                if name in ledgers:
                    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
                        self.assertEqual([("ok",)], db.execute("PRAGMA integrity_check").fetchall())

        # A corrupt readback must stop *before* deletion or ownership transfer.
        cursor = archive / "cursor.json"
        cursor.write_text("{}")
        with self.assertRaisesRegex(ValueError, "unsafe archive"):
            verify(archive)
        shutil.copyfile(legacy / cursor.name, cursor)
        (archive / ledgers[0]).chmod(0o644)
        with self.assertRaisesRegex(ValueError, "unsafe archive"):
            verify(archive)
        (archive / ledgers[0]).chmod(0o600)
        verify(archive)
        read_asks = runpy.run_path(str(_REPO_ROOT / "deploy/aws/controller/convert.py"))["read_open_asks"]
        self.assertEqual([42], [ask["comment_id"] for ask in read_asks(archive / ledgers[0])])

        def relay():
            adapter = RelayFenceAdapter(str(self.remote), [SCHEDULE], holder="relay", clock=clock)
            self.addCleanup(adapter.close)
            return adapter

        old = relay()
        spec = self.spec(kind="interval", schedule="1h", last_run_at=SLOT, notify_on="always",
                         command="python -m deploy.aws.controller.tick --host h")
        previous = old.reserve_due(spec, now, ttl_s=30)
        old.complete(SLOT, "relay", previous.generation, {"status": "ok"},
                     intent_id=previous.intent_id)
        store = ScheduleStore(str(self.remote), [SCHEDULE], clock=clock)
        self.addCleanup(store.close)
        with self.assertRaises(ReservationRefused):
            store.fence_for(SCHEDULE).take_over("otto")
        old.close()  # drained and stopped; the old lease must expire before takeover
        now += timedelta(hours=1)
        key = ScheduleSlotKey(SCHEDULE, _iso(now))
        handoff = dict(frozen_at=SLOT, adopted=[], held_hosts=[], owed=[])
        started, finish = threading.Event(), threading.Event()
        dispatches = []

        def launch(spec, slot, intent):
            dispatches.append(slot.name)
            started.set()
            if not finish.wait(timeout=20):
                raise TimeoutError("drain stalled")
            return {"status": "ok", "returncode": 0, "woke": True}

        def start(store):
            runner = self.runner([spec], store, self.launcher(), holder="otto", clock=clock, launch=launch)
            service = ControllerService(runner, handoff, adapter=lambda *args: {})
            self.addCleanup(service.close)
            return service

        service = start(store)
        self.addCleanup(finish.set)
        service.tick()
        self.assertTrue(started.wait(timeout=10))
        self.assertEqual([key.name], dispatches)
        verify(archive)
        shutil.rmtree(legacy)  # both databases, cursor, registry and unit, while the new job is live
        with self.assertRaises(ReservationRefused):
            relay().reserve_due(spec, now)
        finish.set()
        service.jobs[SCHEDULE].result(timeout=10)
        service.close()  # stop between the terminal schedule CAS and control CAS
        store.close()
        (self.root / "shadow.jsonl").unlink()
        shutil.rmtree(self.receipts, ignore_errors=True)
        fresh = ScheduleStore(str(self.remote), [SCHEDULE], clock=clock)
        self.addCleanup(fresh.close)
        resumed = start(fresh)
        self.assertEqual("ok", resumed.replay(1)[0]["status"])
        state = json.loads(resumed.control.read_tree()[1]["control.json"])
        self.assertEqual({}, state["active"])
        self.assertEqual([key.name], dispatches)
        self.assertEqual(COMPLETED, fresh.fence_for(SCHEDULE).reservation(key).state)
        self.assertEqual(1, len(state["pending"]))  # the operator's delivery debt survived the crash
        generation = fresh.fence_for(SCHEDULE).ownership().generation
        resumed.close()
        verify(archive)
        shutil.copytree(archive, legacy)
        verify(legacy)
        self.assertEqual(42, json.loads((legacy / "cursor.json").read_text())["last_comment_id"])
        with closing(sqlite3.connect(legacy / ledgers[1])) as db:
            self.assertEqual([(SLOT,)], db.execute("SELECT slot FROM pending").fetchall())
        now += timedelta(minutes=31)
        restored = relay()
        restored.take_over_expired(SCHEDULE, "relay")
        with self.assertRaises(ReservationRefused):
            restored.reserve_due(spec, now)
        now += timedelta(minutes=29)
        with self.assertRaises(ReservationRefused):
            fresh.fence_for(SCHEDULE).reserve_slot(ScheduleSlotKey(SCHEDULE, _iso(now)), "otto", generation, "stale")
        self.assertEqual(_iso(now), restored.reserve_due(spec, now).canonical_utc_slot)
        self.assertEqual([key.name], dispatches)

    def test_paginated_recovery_reaches_the_boundary_without_a_false_watermark(self):
        store = self.store(SCHEDULE)
        runner = self.runner([{"id": SCHEDULE, "kind": "interval", "schedule": "1h",
                               "owner": "o", "command": "true"}], store, self.launcher(),
                             holder="host-a")
        since, now = _at("2026-02-01T00:00:00Z"), _at("2026-02-01T05:00:00Z")
        plan = runner.recovery_plan(since, now, max_slots=2)
        self.assertEqual(5, plan.scanned, "the scan reaches the window boundary")
        self.assertEqual(2, len(plan.page))
        self.assertFalse(plan.complete, "a partial scan advances no completeness watermark")
        self.assertEqual("2026-02-01T05:00:00Z", plan.page[0][1], "newest first")

        drained = []
        while True:
            page = runner.reconcile_unclaimed_slots(since, now, max_slots=2)
            if not page:
                break
            drained.extend(page)
        self.assertEqual(5, len(drained))
        final = runner.recovery_plan(since, now, max_slots=2)
        self.assertEqual(0, final.scanned)
        self.assertTrue(final.complete)


class ProductionCadenceTest(_Base):
    """47 enabled schedules at production cadence: every one is covered."""

    COUNT = 47
    BASE = "2026-03-02T09:00:00Z"

    def _rows(self) -> list[dict]:
        rows = [{"id": f"prod-{index:02d}", "kind": "cron", "schedule": "* * * * *",
                 "owner": f"owner-{index % 5}", "command": "true"}
                for index in range(self.COUNT)]
        rows[-1]["command"] = _sleep_command(30)  # one wedged child
        return rows

    def _window(self) -> tuple[datetime, datetime]:
        since = _at(self.BASE)
        return since, since + timedelta(seconds=60)

    def test_all_47_schedules_are_covered_including_a_wedged_child(self):
        rows = self._rows()
        store = self.store(*[row["id"] for row in rows])
        launcher = self.launcher(max_in_flight=MAX_IN_FLIGHT, timeout_s=0.5)
        runner = self.runner(rows, store, launcher, holder="host-a")
        since, now = self._window()
        decisions = runner.run_once(now, since=since)

        self.assertEqual(self.COUNT, len(decisions))
        self.assertEqual({row["id"] for row in rows}, {d.schedule_id for d in decisions})
        actions = Counter(decision.action for decision in decisions)
        self.assertEqual(1, actions["failed"], "the wedged child is a bounded failure")
        self.assertEqual(self.COUNT - 1, actions["reserve"])
        # Every wedged/most timeouts left a terminal row, none `dispatched`.
        row = store.fence_for("prod-46").reservation(ScheduleSlotKey.of("prod-46", "2026-03-02T09:01:00Z"))
        self.assertEqual(FAILED, row.state)

    def test_all_47_schedules_are_covered_when_the_host_is_busy(self):
        rows = self._rows()
        store = self.store(*[row["id"] for row in rows])
        holder = self.launcher()
        self.assertTrue(holder._acquire_host_lock())
        launcher = self.launcher()
        runner = self.runner(rows, store, launcher, holder="host-a")
        since, now = self._window()
        decisions = runner.run_once(now, since=since)

        self.assertEqual(self.COUNT, len(decisions))
        self.assertEqual({"defer"}, {decision.action for decision in decisions})
        self.assertEqual([], list(self.receipts.glob("*.json")),
                         "a busy host launches nothing and writes no receipt")


class UnfencedRefusalTest(_Base):
    def test_the_cli_refuses_a_missing_schedule_document(self):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "otto.controller", "--mode", "shadow",
             "--repo", str(self.remote)],
            cwd=str(_REPO_ROOT), capture_output=True, text=True, env=_clean_env())
        self.assertEqual(2, result.returncode)
        self.assertIn("schedule document is required", result.stderr)

    def test_the_cli_help_exits_zero(self):
        result = subprocess.run([sys.executable, "-B", "-m", "otto.controller", "--help"],
                                cwd=str(_REPO_ROOT), capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
