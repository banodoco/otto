"""Controller cutover: fake time, real fences and a two-process Git race."""

from __future__ import annotations

import json
import multiprocessing
import runpy
import subprocess
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from otto.controller.cas import ControllerRefused, FenceConflict
from otto.controller.fence import (AMBIGUOUS, COMPLETED, DEFERRED_NO_LAUNCH, GitCasScheduleFence,
                                   ScheduleSlotKey, ScheduleStore)
from otto.controller.__main__ import build_parser, main as controller_main
from otto.controller.runner import (DEFAULT_MAX_IN_FLIGHT, MAX_IN_FLIGHT, ControllerRunner, ScheduleSpec,
                                    ShellLauncher, _iso, job_id_for, pulse_command)
from otto.controller.service import ControllerService, _resolution, _seed, loaded_release

NOW = datetime(2026, 5, 1, tzinfo=timezone.utc)
SLOT = _iso(NOW)
FROZEN = _iso(NOW - timedelta(seconds=30))
COMMAND = "e12515ad-07d4-4174-ac35-b1d26e840ce6"


def handoff(**changes):
    return {"frozen_at": FROZEN, "adopted": [], "held_hosts": [], "owed": [], **changes}


def clock_row(sid, target, **changes):
    return {"id": sid, "kind": "once", "schedule": SLOT,
            "command": f"python -m deploy.aws.controller.tick --host={target}", **changes}


def board(sid, target, **changes):
    return clock_row(sid, target, command=f"python -m deploy.aws.controller.intake board --host {target}",
                     **changes)


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


class MemoryRef:
    """In-memory transport for exercising the real fence without spawning Git per tick."""

    def __init__(self):
        self.sha = None
        self.blobs = {}

    def read_tree(self):
        return self.sha, self.blobs

    def write_tree(self, blobs, *, expected, message):
        if expected != self.sha:
            raise FenceConflict("stale ref")
        self.sha = (self.sha or 0) + 1
        self.blobs = blobs
        return self.sha

    def read(self):
        return self.sha, json.loads(self.blobs.get("schedule.json", '{"slots": {}}'))

    def compare_and_swap(self, document, *, expected):
        return self.write_tree({"schedule.json": json.dumps(document)}, expected=expected, message="")

    def close(self):
        self.blobs = dict(self.blobs)


class ServiceCase(unittest.TestCase):
    """The shared harness: fake time, real fences, one in-memory control ref."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.clock = Clock()
        self.control = MemoryRef()
        self.fences = {}
        self.launched = []
        self.calls = []
        self.pulse_ok = True
        self.pulses = []

    @property
    def state(self):
        return json.loads(self.control.blobs["control.json"])

    def launch(self, spec, key, intent):
        self.launched.append(key.name)
        return {"status": "ok", "returncode": 0, "woke": spec.adapter == "tick"}

    def hook(self, module, action, payload, timeout, env):
        self.calls.append((action, payload, env))
        return {}

    def service(self, rows, *, seed=None, launch=None, hook=None, popen=None, cap=4):
        for row in rows:
            sid = row["id"]
            if sid not in self.fences:
                self.fences[sid] = GitCasScheduleFence("local", sid, cas=MemoryRef(), clock=self.clock)
        store = SimpleNamespace(remote="local", fence_for=self.fences.__getitem__)
        launcher = ShellLauncher(host_lock=self.root / "lock", receipts_dir=self.root / "receipts",
                                 clock=self.clock, max_in_flight=cap, popen=popen or subprocess.Popen)
        runner = ControllerRunner(rows, store, mode="live", holder="test", clock=self.clock,
                                  pulse_cmd=pulse_command("/dispatch"), ledger=self.root / "ledger",
                                  launcher=launcher, launch=None if popen else launch or self.launch)
        runner.bind_pulse_runner(lambda argv: self.pulses.append(argv) or {"ok": self.pulse_ok})
        service = ControllerService(runner, seed or handoff(), adapter=hook or self.hook)
        service.control = self.control
        self.addCleanup(service.close)
        return service

    def finish(self, service):
        for future in [*service.jobs.values(), *service.hooks.values()]:
            future.result(timeout=5)


class ServiceTest(ServiceCase):
    def test_four_live_jobs_fifth_debt_and_another_control_pass_while_full(self):
        barrier = threading.Barrier(5)
        release = threading.Event()

        def hold(spec, key, intent):
            self.launched.append(spec.schedule_id)
            if spec.schedule_id != "s4":
                barrier.wait(timeout=5)
                release.wait(timeout=5)
            return {"status": "ok", "returncode": 0}

        service = self.service([clock_row(f"s{i}", f"h{i}") for i in range(5)], launch=hold)
        self.addCleanup(release.set)
        service.tick()
        barrier.wait(timeout=5)
        self.assertCountEqual(["s0", "s1", "s2", "s3"], self.launched)
        self.clock.advance(30)
        report = service.tick()
        self.assertEqual(4, report["backlog"]["active"])
        self.assertEqual(SLOT, self.state["schedules"]["s4"]["owed"])
        self.assertEqual(_iso(self.clock()), report["tick_at"])
        self.assertEqual([["otto", "--root", "/dispatch", "task", "pulse", "--json",
                           "--window-seconds=60"]] * 2, self.pulses)
        release.set()
        self.finish(service)
        service.tick()
        self.finish(service)
        self.assertEqual("s4", self.launched[-1])
        self.assertEqual(5, len(self.launched))
        self.assertIn("publish", [c[0] for c in self.calls])

    def test_the_report_names_the_release_loaded_at_startup_even_after_current_is_swapped(self):
        root = self.root / "opt-otto"
        for name, digest in (("one", "1" * 64), ("two", "2" * 64)):
            (root / "releases" / name).mkdir(parents=True)
            (root / "releases" / name / ".bundle.sha256").write_text(digest + "\n")
        current = root / "current"
        current.symlink_to(root / "releases" / "one")
        with patch("otto.controller.service.loaded_release", lambda: loaded_release(current)):
            service = self.service([clock_row("s", "h", schedule=_iso(NOW + timedelta(seconds=30)))])
        first = service.tick()
        self.assertEqual({"name": "one", "bundle_sha256": "1" * 64}, first["release"])
        # install.sh swaps the symlink without restarting the unit.
        swap = root / ".current.tmp"
        swap.symlink_to(root / "releases" / "two")
        swap.replace(current)
        self.clock.advance(30)
        self.assertEqual("two", loaded_release(current)["name"])
        self.assertEqual({"name": "one", "bundle_sha256": "1" * 64}, service.tick()["release"])

    def test_a_process_not_started_from_a_staged_release_reports_none(self):
        self.assertIsNone(loaded_release(self.root))
        self.assertNotIn("release", self.service([clock_row("s", "h", schedule=_iso(NOW + timedelta(seconds=30)))]).tick())

    def test_clock_deep_and_board_share_host_and_empty_poll_is_not_a_wake(self):
        service = self.service([board("a", "host"), clock_row("b", "host"),
                                clock_row("c", "host", target_instance="host", name="otto-c-clock")])
        service.tick()
        self.finish(service)
        self.assertEqual([f"b@{SLOT}"], self.launched)
        self.assertEqual(SLOT, self.state["schedules"]["a"]["owed"])
        service.tick()
        self.finish(service)
        self.assertEqual(f"c@{SLOT}", self.launched[-1])
        service.tick()
        self.clock.advance(179)
        service.tick()
        self.assertEqual(2, len(self.launched))
        self.clock.advance(1)
        service.tick()
        self.finish(service)
        report = service.tick()
        self.assertEqual(f"a@{SLOT}", self.launched[-1])
        # observe.py resolves a launch to its role by the schedule *name* it publishes.
        self.assertEqual({"b", "otto-c-clock"}, {j["schedule_id"] for j in report["launches"]})

    def test_board_wakes_take_free_slots_ahead_of_cron_ticks(self):
        # The ids sort the clocks first, so only the class decides who runs.
        rows = [clock_row("a0", "h0"), clock_row("a1", "h1"), board("z0", "h2"), board("z1", "h3")]
        service = self.service(rows, cap=2)
        service.tick()
        self.finish(service)
        self.assertCountEqual([f"z0@{SLOT}", f"z1@{SLOT}"], self.launched)
        service.tick()
        self.finish(service)
        self.assertCountEqual([f"a0@{SLOT}", f"a1@{SLOT}"], self.launched[2:])

    def test_a_due_clock_still_holds_its_host_against_a_board_wake(self):
        service = self.service([board("a", "host"), clock_row("b", "host")], cap=4)
        service.tick()
        self.finish(service)
        self.assertEqual([f"b@{SLOT}"], self.launched)

    def test_a_higher_cap_never_puts_two_jobs_on_one_target(self):
        rows = [clock_row(f"s{i}", "same") for i in range(6)] + [clock_row("o1", "other1"),
                                                                  clock_row("o2", "other2")]
        service = self.service(rows, cap=MAX_IN_FLIGHT)
        service.tick()
        self.finish(service)
        self.assertEqual(3, len(self.launched), self.launched)
        self.assertEqual(1, len([key for key in self.launched if key.startswith("s")]))

    def test_the_in_flight_cap_is_configurable_from_one_to_sixteen(self):
        self.assertEqual(16, MAX_IN_FLIGHT)
        self.assertEqual(12, DEFAULT_MAX_IN_FLIGHT)
        self.assertEqual(12, ShellLauncher().max_in_flight)
        for cap in (1, 12, 16):
            self.assertEqual(cap, ShellLauncher(max_in_flight=cap).max_in_flight)
        for cap in (0, -1, 17, True):
            with self.subTest(cap=cap), self.assertRaises(ControllerRefused):
                ShellLauncher(max_in_flight=cap)
        with patch.dict("os.environ", {"OTTO_CONTROLLER_MAX_IN_FLIGHT": ""}):
            self.assertEqual(12, build_parser().parse_args([]).max_in_flight)
        with patch.dict("os.environ", {"OTTO_CONTROLLER_MAX_IN_FLIGHT": "16"}):
            self.assertEqual(16, build_parser().parse_args([]).max_in_flight)
            self.assertEqual(3, build_parser().parse_args(["--max-in-flight", "3"]).max_in_flight)
        for bad in ("0", "17"):
            with self.subTest(bad=bad), patch("sys.stderr"):
                self.assertEqual(2, controller_main(["--max-in-flight", bad]))

    def test_adoption_occupies_capacity_and_only_polls_original_job(self):
        seen = []
        job_id = "a" * 32

        def popen(argv, **kwargs):
            seen.append(kwargs["env"])
            result = json.dumps({"status": "ok", "job_id": job_id, "adopted": True, "launched": False})
            return SimpleNamespace(pid=12, communicate=lambda timeout: (result, ""), returncode=0)

        adopted = dict(schedule_id="s", canonical_utc_slot=FROZEN, target_instance="h",
                       job_id=job_id, command_id=COMMAND, intent_id="old")
        service = self.service([clock_row("s", "h", schedule=FROZEN), clock_row("new", "other")],
                               seed=handoff(adopted=[adopted]), popen=popen, cap=1)
        service.tick()
        self.finish(service)
        self.assertEqual(SLOT, self.state["schedules"]["new"]["owed"])
        self.assertEqual([("1", job_id, COMMAND)], [(e["OTTO_CONTROLLER_ADOPT_ONLY"],
                          e["OTTO_CONTROLLER_JOB_ID"], e["OTTO_CONTROLLER_COMMAND_ID"]) for e in seen])
        self.assertIsNone(self.fences["s"].reservation("s", FROZEN))

    def test_converted_host_waits_for_every_imported_job_then_recovers_capacity(self):
        target = "i-0123456789abcdef0"
        build = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                                   "deploy/aws/controller/convert.py"))["build_handoff"]
        conversion = SimpleNamespace(rows=[SimpleNamespace(schedule_id="old", name="old", host=target)])
        frozen = [{"name": "old", "inflight": {"state": "running", "slot": FROZEN}}]
        intent = {"schedule": "old", "host": target, "job_id": "a" * 32,
                  "obligation": f"slot:old@{FROZEN}", "command_id": None, "terminal": None}
        seed = build(conversion, frozen, cut_line=FROZEN, intents=[intent])
        self.assertEqual(seed["held_hosts"], [target])
        seed["adopted"].append(dict(schedule_id="other", target_instance=target,
                                    canonical_utc_slot=FROZEN, intent_id="b" * 32,
                                    command_id=COMMAND, job_id="b" * 32))
        calls = []

        def poll(argv, env, **kwargs):
            job = env["OTTO_CONTROLLER_JOB_ID"]
            adopting = env.get("OTTO_CONTROLLER_ADOPT_ONLY") == "1"
            calls.append((job, adopting))
            if job == "a" * 32 and calls.count((job, True)) == 1:
                code, status = 1, "unknown"
            elif job == "a" * 32:
                code, status = 3, "failed"
            else:
                code, status = 0, "ok"
            result = json.dumps(dict(status=status, job_id=job, adopted=adopting, launched=not adopting))
            return SimpleNamespace(pid=12, communicate=lambda timeout: (result, ""), returncode=code)

        rows = [clock_row(sid, target, schedule=FROZEN) for sid in ("old", "other")]
        rows.extend([clock_row("new", target), clock_row("free", "other-target")])
        service = self.service(rows, seed=seed, popen=poll, cap=2)
        service.tick()
        self.finish(service)
        service.tick()
        self.finish(service)
        self.assertEqual([target], self.state["held_hosts"])
        self.assertEqual(SLOT, self.state["schedules"]["new"]["owed"])
        self.assertEqual({"free", "old"}, set(self.state["active"]))
        self.clock.advance(60)
        service.tick()
        self.finish(service)
        service.tick()
        self.finish(service)
        self.assertEqual([], self.state["held_hosts"])
        self.assertEqual("failed", self.state["schedules"]["old"]["last_status"])
        self.assertEqual({"new"}, set(self.state["active"]))
        self.assertCountEqual([job for job, adopt in calls if adopt], ["a" * 32, "b" * 32, "a" * 32])
        self.assertEqual(2, sum(not adopt for _, adopt in calls))

    def test_imported_board_without_a_clock_polls_the_original_target(self):
        job = "a" * 32
        seed = handoff(held_hosts=["h"], adopted=[dict(schedule_id="old", target_instance="h",
                       canonical_utc_slot=FROZEN, intent_id="old", job_id=job, command_id=None)])
        row = board("old", "h", schedule=FROZEN)
        row["command"] += " --target org/repo#1 --board org/repo#2 --wake lead"
        calls = []

        def poll(argv, env, **kwargs):
            calls.append((argv, env))
            result = json.dumps(dict(status="ok", job_id=job, adopted=True, launched=False))
            return SimpleNamespace(pid=12, communicate=lambda timeout: (result, ""), returncode=0)

        service = self.service([row], seed=seed, popen=poll)
        self.assertEqual(service.replay(1)[0]["status"], "ok")
        (argv, env), = calls
        self.assertEqual(argv[2:], ["deploy.aws.controller.tick", "--host", "h", "--target", "org/repo#1"])
        self.assertEqual((env["OTTO_CONTROLLER_ADOPT_ONLY"], env["OTTO_CONTROLLER_JOB_ID"]), ("1", job))
        self.assertEqual([], self.state["held_hosts"])

    def test_refused_or_mismatched_adoption_does_not_clear_a_hold(self):
        job = "a" * 32
        seed = handoff(held_hosts=["h"], adopted=[dict(schedule_id="old", target_instance="h",
                       canonical_utc_slot=FROZEN, intent_id="old", job_id=job, command_id=None)])
        replies = iter([(4, dict(status="failed", job_id=job, adopted=True, launched=False, outcome="refused")),
                        (0, dict(status="ok", job_id="b" * 32, adopted=True, launched=False))])

        def poll(*args, **kwargs):
            code, result = next(replies)
            return SimpleNamespace(pid=12, communicate=lambda timeout: (json.dumps(result), ""), returncode=code)

        service = self.service([clock_row("old", "h", schedule=FROZEN), clock_row("new", "h")],
                               seed=seed, popen=poll)
        for _ in range(2):
            self.assertEqual("unknown", service.replay(1)[0]["status"])
            self.assertEqual(["h"], self.state["held_hosts"])
            self.assertEqual({"old"}, set(self.state["active"]))
            self.clock.advance(60)

    def test_unidentified_handoff_is_refused_before_control_transfer(self):
        adopted = dict(schedule_id="old", canonical_utc_slot=FROZEN, target_instance="h",
                       job_id=None, command_id=None, intent_id=None)
        service = self.service([clock_row("old", "h", schedule=FROZEN), board("a", "h"),
                                clock_row("new", "other")], seed=handoff(adopted=[adopted]), cap=1)
        with self.assertRaisesRegex(ControllerRefused, "resolve reservation"):
            service.tick()
        self.assertIsNone(self.control.sha)
        self.assertFalse(self.launched)

    def test_four_legacy_imports_stay_exclusive_until_verified_then_restore_every_slot(self):
        fixtures = Path(__file__).parent / "fixtures" / "cutover"
        convert = runpy.run_path(str(Path(__file__).resolve().parents[2] / "deploy/aws/controller/convert.py"))
        owners = json.loads((fixtures / "bindings.json").read_text())["owners"]
        source = fixtures / "schedules-live.json"
        conversion = convert["load_conversion"](source, owners=owners)
        frozen = json.loads(source.read_text())["tasks"]
        slots = {r["id"]: r["inflight"]["original_slot_at"] for r in frozen if r.get("inflight")}
        self.assertEqual(len(slots), 4)
        cut = "2026-12-30T14:30:00Z"
        self.clock.now = datetime.fromisoformat(cut)
        rows = [row.document() for row in conversion.rows if row.schedule_id in slots]
        rows.extend(clock_row(f"new{i}", row["host"], schedule=cut) for i, row in enumerate(rows[:4]))
        polls = []

        def poll(argv, env, **kwargs):
            job = env["OTTO_CONTROLLER_JOB_ID"]
            polls.append((env.get("OTTO_CONTROLLER_ADOPT_ONLY"), job, env["OTTO_CONTROLLER_COMMAND_ID"]))
            result = dict(status="ok", job_id="f" * 32 if len(polls) == 1 else job,
                          adopted=True, launched=False)
            return SimpleNamespace(pid=12, communicate=lambda timeout: (json.dumps(result), ""), returncode=0)

        seed = handoff(frozen_at=cut)
        service = self.service(rows, seed=seed, popen=poll)
        # Reconstruct the old control ref, not a new identity-less handoff.
        _, state = service._read(self.clock())
        for row in rows[:4]:
            sid, host = row["id"], row["host"]
            intent = job_id_for(f"{sid}@{slots[sid]}")
            state["active"][sid] = dict(slot=slots[sid], target=host, intent_id=intent,
                                         job_id=None, command_id=None, imported=True)
            state["held_hosts"].append(host)
        for row in rows[4:]:
            state["schedules"][row["id"]]["owed"] = cut
        service._commit(None, state, self.clock(), [])
        self.assertEqual([r["reason"] for r in service.replay(1)], ["unidentified_job"] * 4)
        self.assertEqual(len(self.state["active"]), 4)
        self.assertFalse(polls)
        sid, *rest = slots
        with self.assertRaises(ControllerRefused):
            service.replay(1, resolution=_resolution(None, f"{sid}@{cut}"))
        command = _resolution(f"{sid}@{slots[sid]}={'a' * 32}:{COMMAND}", None)
        self.assertEqual(service.replay(1, resolution=command)[0]["status"], "unknown")
        self.assertEqual(len(self.state["held_hosts"]), 4)
        self.assertIsNone(self.state["active"][sid]["job_id"])
        self.assertEqual(service.replay(1, resolution=command)[0]["status"], "ok")
        self.assertEqual(self.state["schedules"][sid]["launch"]["job_id"], "a" * 32)
        self.assertEqual(len(self.state["held_hosts"]), 3)
        for index, sid in enumerate(rest):
            selector = f"{sid}@{slots[sid]}" if index else "intent:" + self.state["active"][sid]["intent_id"]
            resolution = _resolution(None, selector)
            result, = service.replay(1, resolution=resolution)
            self.assertEqual(result["reason"], "operator_confirmed_absent")
            self.assertEqual(self.state["schedules"][sid]["absence"]["canonical_utc_slot"], slots[sid])
            with self.assertRaises(ControllerRefused):
                service.replay(1, resolution=resolution)
        self.assertEqual(polls, [("1", "a" * 32, COMMAND)] * 2)
        self.assertFalse(self.state["held_hosts"])
        self.assertFalse(self.state["active"])
        service.close()
        resumed = self.service(rows, seed=seed)
        resumed.replay(1)
        self.assertCountEqual(self.launched, [f"new{i}@{cut}" for i in range(4)])

    def test_reserved_job_after_restart_is_polled_never_resubmitted(self):
        rows = [clock_row("s", "h"), board("wake", "h")]
        service = self.service(rows)
        with patch.object(service, "_work", side_effect=ControllerRefused("interrupted")):
            service.tick()
            with self.assertRaises(ControllerRefused):
                self.finish(service)
        service.close()
        intent = self.state["active"]["s"]["intent_id"]
        fence = self.fences["s"]
        owner = fence.claim_ownership("test")
        fence.reserve_slot(ScheduleSlotKey("s", SLOT), "test", owner.generation, intent)
        seen = []

        def poll(argv, **kwargs):
            seen.append(kwargs["env"])
            result = json.dumps({"status": "unknown", "job_id": job_id_for(intent)})
            return SimpleNamespace(pid=12, communicate=lambda timeout: (result, ""), returncode=1)

        resumed = self.service(rows, popen=poll)
        resumed.tick()
        self.finish(resumed)
        report = resumed.tick()
        self.assertEqual(["h"], report["held_hosts"])
        self.assertEqual(["1"], [e["OTTO_CONTROLLER_ADOPT_ONLY"] for e in seen])
        self.assertEqual(job_id_for(intent), seen[0]["OTTO_CONTROLLER_JOB_ID"])
        self.assertEqual(SLOT, self.state["schedules"]["wake"]["owed"])

    def test_long_job_renews_a_nearly_expired_generation_through_final_cas(self):
        budgets = []

        def popen(argv, **kwargs):
            def run(timeout):
                budgets.append(timeout)
                self.clock.advance(5401)
                return '{"status":"ok","launched":true}', ""
            return SimpleNamespace(pid=123, returncode=0, communicate=run)

        service = self.service([clock_row("a", "host", timeout_seconds=5500)], popen=popen)
        fence = self.fences["a"]
        first = fence.claim_ownership("test", ttl_s=900)
        self.clock.advance(899)
        service.tick()
        self.finish(service)
        self.assertEqual([5500], budgets)
        self.assertEqual(COMPLETED, fence.reservation("a", SLOT).state)
        self.assertEqual(first.generation, fence.ownership().generation)
        self.assertFalse(fence.ownership().expired(self.clock()))

    def test_timeout_after_remote_submission_is_unknown_even_on_late_75(self):
        def communicate(timeout):
            if timeout == 5400:
                self.clock.advance(timeout)
                raise subprocess.TimeoutExpired("tick", timeout)
            return '{"status":"deferred"}', ""

        proc = SimpleNamespace(pid=123, returncode=75, communicate=communicate)
        service = self.service([clock_row("s", "h", timeout_seconds=5400), board("wake", "h")],
                               popen=lambda *a, **k: proc)
        with patch.object(ShellLauncher, "_kill_group") as kill:
            service.tick()
            self.finish(service)
            kill.assert_called_once_with(proc)
        report = service.tick()
        self.assertEqual(["h"], report["held_hosts"])
        row = self.fences["s"].reservation("s", SLOT)
        self.assertEqual(AMBIGUOUS, row.state)
        self.assertIsNone(row.no_launch_evidence)
        self.assertNotEqual(75, row.receipt["returncode"])

    def test_only_a_proven_deferral_can_rearm_after_sixty_seconds(self):
        def launch(spec, key, intent):
            if not self.launched:
                self.launched.append(intent)
                return {"status": "deferred", "returncode": 75}
            return self.launch(spec, key, intent)

        service = self.service([clock_row("s", "h")], launch=launch)
        service.tick()
        self.finish(service)
        service.tick()
        row = self.fences["s"].reservation("s", SLOT)
        self.assertEqual(DEFERRED_NO_LAUNCH, row.state)
        self.clock.advance(59)
        service.tick()
        self.assertEqual(1, len(self.launched))
        self.clock.advance(1)
        service.tick()
        self.finish(service)
        final = self.fences["s"].reservation("s", SLOT)
        self.assertEqual(COMPLETED, final.state)
        self.assertEqual(row.no_launch_evidence, final.no_launch_evidence)
        self.assertEqual(2, len(self.launched))

    def test_cut_line_offsets_clock_jump_coalescing_and_no_backward_replay(self):
        rows = [board(f"b{i}", f"t{i}", kind="cron", schedule=f"{i}-59/5 * * * *")
                for i in range(5)]
        service = self.service(rows, seed=handoff(frozen_at=SLOT))
        service.tick()
        self.assertFalse(service.jobs)
        for i in range(1, 6):
            self.clock.advance(60)
            service.tick()
            self.finish(service)
            self.assertEqual(f"b{i % 5}@{_iso(self.clock())}", self.launched[-1])
        self.clock.advance(900)
        service.tick()
        self.finish(service)
        row = self.state["schedules"]["b0"]
        self.assertEqual(2, row["missed"]["count"])
        self.assertEqual("2026-05-01T00:15:00Z", row["missed"]["last"])
        self.clock.advance(-900)
        service.tick()
        self.assertEqual(row["last_classified_utc"], self.state["schedules"]["b0"]["last_classified_utc"])
        self.assertEqual(len(self.launched), len(set(self.launched)))

    def test_failed_pulse_and_ref_reads_never_advance_or_publish(self):
        service = self.service([clock_row("s", "h", schedule=_iso(NOW + timedelta(seconds=30)))])
        service.tick()
        self.finish(service)
        before = self.state
        self.clock.advance(30)
        self.pulse_ok = False
        with self.assertRaises(ControllerRefused):
            service.tick()
        self.pulse_ok = True
        for ref, method in [(self.control, "read_tree"), (self.fences["s"], "reservation")]:
            with patch.object(ref, method, side_effect=ControllerRefused("unreadable")):
                with self.assertRaises(ControllerRefused):
                    service.tick()
        self.assertEqual(before, self.state)
        self.assertEqual(1, sum(action == "publish" for action, *_ in self.calls))
        self.assertEqual([], self.launched)
        service.tick()
        self.finish(service)
        self.assertEqual([f"s@{_iso(self.clock())}"], self.launched)

    def test_crash_after_terminal_cas_then_lost_delivery_reply_never_relaunches(self):
        sent = []
        rows = [clock_row("s", "h", notify_on="always")]
        first = self.service(rows)
        first.tick()
        self.finish(first)
        first.close()  # job CAS landed, control ref still says active
        receipt = self.fences["s"].reservation("s", SLOT).receipt
        event = receipt["pending_notify"]
        self.assertIsNone(receipt["delivered"])

        def notifier(module, action, payload, timeout, env):
            if action != "drain" or not payload["pending"]:
                return {}
            sent.append(payload["pending"])
            if len(sent) == 1:
                raise OSError("caller lost reply")
            return {"delivered": [{"id": event["id"], "receipt": {
                "transport": "private", "remote_id": "42", "delivered_at": SLOT}}]}

        service = self.service(rows, hook=notifier)
        service.tick()
        self.finish(service)
        service.tick()
        with self.assertRaisesRegex(OSError, "lost reply"):
            self.finish(service)
        service.tick()
        self.finish(service)
        self.assertEqual({event["id"]: event}, self.state["pending"])
        self.assertEqual({}, self.state["delivered"])
        service.tick()
        self.assertEqual([[event], [event]], sent)
        self.assertEqual({}, self.state["pending"])
        self.assertEqual("42", self.state["delivered"][event["id"]]["remote_id"])
        self.assertEqual(COMPLETED, self.fences["s"].reservation("s", SLOT).state)
        self.assertEqual([f"s@{SLOT}"], self.launched)

    def test_inbox_invocation_counts_against_cap_while_polling_continues(self):
        release = threading.Event()
        started = threading.Event()

        def hook(module, action, payload, timeout, env):
            if action == "inbox":
                if env["OTTO_CONTROLLER_AVAILABLE_SLOTS"] == "1":
                    started.set()
                    release.wait(timeout=5)
                else:
                    self.calls.append(action)
                    return {"pending": 1}
            return {}

        service = self.service([clock_row("s", "h", schedule=_iso(NOW + timedelta(seconds=30)))],
                               hook=hook, cap=1)
        self.addCleanup(release.set)
        service.tick()
        self.finish(service)
        service.tick()
        self.assertTrue(started.wait(timeout=5))
        self.clock.advance(30)
        service.tick()
        self.finish(service)
        self.assertFalse(self.launched)
        self.assertEqual(_iso(self.clock()), self.state["schedules"]["s"]["owed"])
        self.assertGreaterEqual(len(self.calls), 2)
        release.set()
        service.invocation.result(timeout=5)
        service.tick()
        self.finish(service)
        self.assertEqual([f"s@{_iso(self.clock())}"], self.launched)

    def test_once_without_explicit_replay_sees_the_last_minute(self):
        service = self.service([clock_row("s", "h")])
        self.assertEqual(["reserve"], [d.action for d in service.runner.run_once()])
        self.assertEqual([f"s@{SLOT}"], self.launched)

    def test_refuses_bad_budget_empty_command_and_conflicting_hosts(self):
        for timeout in (0, -1, True, None, float("nan")):
            with self.subTest(timeout=timeout), self.assertRaises(ControllerRefused):
                self.service([clock_row("s", "h", timeout_seconds=timeout)])
        for command in ("", "   ", "python -m deploy.aws.controller.tick --host wrong"):
            with self.subTest(command=command), self.assertRaises(ControllerRefused):
                self.service([clock_row("s", "h", target_instance="h", command=command)])
        spec = ScheduleSpec.from_mapping(clock_row("s", "h", timeout_seconds=5400))
        self.assertEqual(1800, ShellLauncher(timeout_s=1800).timeout_for(spec))


def _contend(root, barrier, holder):
    def launch(spec, key, intent):
        with (root / "dispatches").open("a") as out:
            out.write(f"{key.name}\n")
        return {"status": "ok", "returncode": 0}

    clock = Clock()
    store = ScheduleStore(str(root / "remote.git"), ["s"], clock=clock)
    launcher = ShellLauncher(host_lock=root / f"{holder}.lock")
    runner = ControllerRunner([clock_row("s", "h")], store, mode="live", clock=clock, holder=holder,
                              launcher=launcher, launch=launch, ledger=root / f"{holder}.jsonl")
    runner.bind_pulse_runner(lambda argv: {"ok": True})
    service = ControllerService(runner, handoff(), adapter=lambda *args: {})
    try:
        barrier.wait(timeout=15)
        try:
            service.tick()
        except FenceConflict:
            return
        except ControllerRefused as exc:
            if "another controller holds" not in str(exc):
                raise
        for future in service.jobs.values():
            future.result(timeout=15)
    finally:
        service.close()
        store.close()


PINS = {"declared_pin": "a" * 40, "observed_pin": "a" * 40}


class LaunchRecordTest(ServiceCase):
    """A launch is published with the run's own start, finish and exit code."""

    def launch_of(self, reply, returncode):
        def popen(argv, **kwargs):
            return SimpleNamespace(pid=12, communicate=lambda timeout: (json.dumps(reply), ""),
                                   returncode=returncode)
        service = self.service([clock_row("s", "h")], popen=popen)
        service.tick()
        self.finish(service)
        report = service.tick()
        launch, = report["launches"]
        return launch

    def test_a_green_launch_carries_its_run_clock_and_a_zero_exit(self):
        launch = self.launch_of({"status": "ok", "launched": True}, 0)
        self.assertEqual(("ok", 0), (launch["status"], launch["returncode"]))
        self.assertEqual(launch["at"], launch["finished_at"])
        self.assertLessEqual(launch["started_at"], launch["finished_at"])

    def test_a_red_launch_carries_its_exit_code(self):
        launch = self.launch_of({"status": "failed", "launched": True}, 3)
        self.assertEqual(("failed", 3), (launch["status"], launch["returncode"]))
        self.assertLessEqual(launch["started_at"], launch["finished_at"])

    def test_a_timed_out_or_refused_run_is_not_published_as_a_launch_at_all(self):
        # Neither woke anything: no launch row, so nothing to attach an exit code to.
        for reply, code in (({"status": "failed", "launched": False, "outcome": "refused"}, 4),
                            ({}, 124)):
            with self.subTest(returncode=code):
                self.setUp()

                def popen(argv, code=code, reply=reply, **kwargs):
                    def communicate(timeout):
                        if code == 124 and timeout:
                            raise subprocess.TimeoutExpired(argv, timeout)
                        return json.dumps(reply), ""
                    return SimpleNamespace(pid=999999, communicate=communicate, returncode=code,
                                           kill=lambda: None)
                service = self.service([clock_row("s", "h")], popen=popen)
                service.tick()
                self.finish(service)
                self.assertEqual([], service.tick()["launches"])


class ToolReadinessTest(ServiceCase):
    """Wave 3 / N4: a launch never speaks for the tooling on the host it ran on."""

    def popen_from(self, replies):
        """One scripted tick receipt per launch; the payload is the adapter's JSON."""
        remaining = iter(replies)
        launched = []

        def popen(argv, **kwargs):
            result = next(remaining)
            launched.append(result)
            return SimpleNamespace(pid=12, communicate=lambda timeout: (json.dumps(result), ""),
                                   returncode=0)
        popen.launched = launched
        return popen

    def readiness(self):
        return self.state["schedules"]["s"]["tool_readiness"]

    def test_a_green_launch_never_clears_a_failure_and_only_a_ready_proof_recovers_it(self):
        failed = {"status": "failed", "sender_ready": False, "fault": "omp_missing"} | PINS
        recovery = {"status": "ready", "sender_ready": True, "host": "h",
                    "checked_at": _iso(NOW + timedelta(seconds=61))} | PINS
        popen = self.popen_from([
            {"status": "ok", "launched": True, "tool_readiness": failed},
            {"status": "ok", "launched": True},                                  # exit 0, no proof
            {"status": "ok", "launched": True, "adherence": {"tool_readiness": {"status": "unknown"}}},
            {"status": "ok", "launched": True, "tool_readiness": recovery},
        ])
        service = self.service([clock_row("s", "h", kind="cron", schedule="* * * * *")], popen=popen)
        states, reports = [], []
        for _ in range(5):
            reports.append(service.tick())
            self.finish(service)
            row = self.state["schedules"]["s"]
            states.append(row["tool_readiness"]["status"] if "tool_readiness" in row else None)
            self.clock.advance(60)
        # A failed record, then two green launches that prove nothing about the
        # tooling, then the one record that does.
        self.assertEqual([None, "failed", "failed", "failed", "ready"], states)
        failed_report = next(report for report in reports if report["tooling"]["status"] == "failed")
        self.assertEqual("failed", failed_report["schedules"][0]["tool_readiness"]["status"])
        self.assertEqual(["omp_missing"], [fault["fault"] for fault in failed_report["tooling"]["faults"]])
        self.assertTrue([error for error in failed_report["errors"] if error.startswith("tooling s:")],
                        failed_report["errors"])
        self.assertEqual("ready", reports[-1]["tooling"]["status"])

    def sticky_failure(self, *replies):
        """A recorded fault, then one launch per ``replies`` entry; the last ``tool_readiness`` held."""
        failed = {"status": "failed", "sender_ready": False, "fault": "omp_missing", "host": "h",
                  "checked_at": _iso(NOW + timedelta(seconds=30))} | PINS
        popen = self.popen_from([{"status": "ok", "launched": True, "tool_readiness": failed},
                                 *({"status": "ok", "launched": True, "tool_readiness": reply}
                                   for reply in replies)])
        service = self.service([clock_row("s", "h", kind="cron", schedule="* * * * *")], popen=popen)
        for _ in range(len(replies) + 2):
            service.tick()
            self.finish(service)
            self.clock.advance(60)
        return self.readiness()

    def test_an_older_undated_stale_or_other_host_ready_never_clears_a_recorded_failure(self):
        ready = {"status": "ready", "sender_ready": True} | PINS
        cases = {
            "reordered older proof": ready | {"host": "h", "checked_at": _iso(NOW + timedelta(seconds=10))},
            "same instant": ready | {"host": "h", "checked_at": _iso(NOW + timedelta(seconds=30))},
            "undated proof": ready | {"host": "h"},
            "another host": ready | {"host": "other", "checked_at": _iso(NOW + timedelta(seconds=45))},
        }
        for name, proof in cases.items():
            with self.subTest(name):
                self.setUp()
                held = self.sticky_failure(proof)
                self.assertEqual(("failed", "omp_missing"), (held["status"], held["fault"]))

    def test_a_strictly_newer_dated_proof_for_the_same_host_clears_the_failure(self):
        proof = {"status": "ready", "sender_ready": True, "host": "h",
                 "checked_at": _iso(NOW + timedelta(seconds=45))} | PINS
        held = self.sticky_failure(proof)
        self.assertEqual(("ready", "h"), (held["status"], held["host"]))

    def test_the_execution_receipt_carries_the_bounded_record(self):
        popen = self.popen_from([{"status": "ok", "launched": True, "tool_readiness": {
            "status": "failed", "sender_ready": False, "fault": "ghp_" + "z" * 30,
            "executable": "/" + "x" * 400} | PINS}])
        service = self.service([clock_row("s", "h")], popen=popen)
        service.tick()
        self.finish(service)
        record = self.fences["s"].reservation("s", SLOT).receipt["tool_readiness"]
        # Bound to the schedule's target (the worker host), never the controller's own name.
        self.assertEqual(("failed", False, SLOT, "h"),
                         (record["status"], record["sender_ready"], record["slot"], record["host"]))
        self.assertIsNone(record["fault"], "a credential-shaped fault is dropped, never published")
        self.assertEqual(200, len(record["executable"]))
        self.assertEqual({"status", "host", "slot", "declared_pin", "observed_pin", "executable",
                          "workspace_root", "sender_ready", "fault", "checked_at", "otto_skills_revision",
                          "astrid_skills_revision", "omp_job_sha256"}, set(record))

    def test_an_older_tick_that_reports_nothing_reads_unknown_never_ready(self):
        popen = self.popen_from([{"status": "ok", "launched": True}, {"status": "ok", "launched": True}])
        service = self.service([clock_row("s", "h", kind="cron", schedule="* * * * *")], popen=popen)
        service.tick()
        self.finish(service)
        self.clock.advance(60)
        report = service.tick()
        self.finish(service)
        self.assertEqual(("unknown", None), (self.readiness()["status"], self.readiness()["sender_ready"]))
        self.assertEqual({"status": "unknown", "checked": 1, "faults": []}, report["tooling"])
        self.assertEqual([], [error for error in report["errors"] if error.startswith("tooling ")],
                         "absent proof is not a proven fault")

    def test_an_adoption_poll_that_reports_nothing_invents_no_readiness(self):
        job = "a" * 32
        seed = handoff(held_hosts=["h"], adopted=[dict(schedule_id="old", target_instance="h",
                       canonical_utc_slot=FROZEN, intent_id="old", job_id=job, command_id=None)])

        def popen(argv, **kwargs):
            result = json.dumps({"status": "ok", "job_id": job, "adopted": True, "launched": False})
            return SimpleNamespace(pid=12, communicate=lambda timeout: (result, ""), returncode=0)

        service = self.service([clock_row("old", "h", schedule=FROZEN)], seed=seed, popen=popen)
        service.tick()
        self.finish(service)
        service.tick()
        self.finish(service)
        row = self.state["schedules"]["old"]
        self.assertEqual("unknown", row["tool_readiness"]["status"])
        self.assertIsNotNone(row["tool_readiness"]["fault"])
        self.assertEqual("ok", row["last_status"], "the poll itself still succeeded")

    def test_an_adoption_poll_that_reports_failed_tooling_surfaces_it(self):
        job = "b" * 32
        seed = handoff(held_hosts=["h"], adopted=[dict(schedule_id="old", target_instance="h",
                       canonical_utc_slot=FROZEN, intent_id="old", job_id=job, command_id=None)])

        def popen(argv, **kwargs):
            result = json.dumps({"status": "ok", "job_id": job, "adopted": True, "launched": False,
                                 "tool_readiness": {"status": "failed", "sender_ready": False,
                                                    "fault": "workspace_root_missing"} | PINS})
            return SimpleNamespace(pid=12, communicate=lambda timeout: (result, ""), returncode=0)

        service = self.service([clock_row("old", "h", schedule=FROZEN)], seed=seed, popen=popen)
        report = service.tick()
        self.finish(service)
        report = service.tick()
        self.assertEqual("failed", self.state["schedules"]["old"]["tool_readiness"]["status"])
        self.assertEqual(["workspace_root_missing"],
                         [fault["fault"] for fault in report["tooling"]["faults"]])


class ProcessRaceTest(unittest.TestCase):
    def test_two_processes_separate_locks_one_git_remote_one_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "--bare", "--quiet", str(root / "remote.git")], check=True)
            ctx = multiprocessing.get_context("spawn")
            barrier = ctx.Barrier(2)
            workers = [ctx.Process(target=_contend, args=(root, barrier, holder)) for holder in ("a", "b")]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=40)
                self.assertEqual(0, worker.exitcode)
            self.assertEqual([f"s@{SLOT}"], (root / "dispatches").read_text().splitlines())
            fence = GitCasScheduleFence(str(root / "remote.git"), "s")
            try:
                self.assertEqual(COMPLETED, fence.reservation("s", SLOT).state)
            finally:
                fence.close()


def _deferred_evidence(**changes):
    """The relay's own non-launch record for one deferred attempt."""
    return {"outcome": "deferred_no_launch", "intent_id": "intent-1", "woke": False,
            "adopted": False, "source": "relay-board-deferral",
            "observed_at": "2026-12-30T14:00:12Z", **changes}


class ImportedDebtProofTest(unittest.TestCase):
    """RS4 F3 (service half): imported debt is retry authority only with its proof.

    ``_seed`` used to accept an ``owed`` entry on its slot alone. An occurrence
    the relay deferred — possibly lacking a durable non-launch witness — could
    then become new launch authority after the cutover. The service now holds
    the fence's own line: ``deferred_no_launch`` needs ``no_launch_evidence``.
    """

    def setUp(self):
        self.specs = {"s": ScheduleSpec.from_mapping(clock_row("s", "host"))}

    def _seed(self, **owed):
        entry = {"schedule_id": "s", "canonical_utc_slot": FROZEN, **owed}
        return _seed(handoff(owed=[entry]), self.specs)

    def test_a_proven_deferral_is_admitted_as_debt(self):
        state = self._seed(intent_id="intent-1", no_launch_evidence=_deferred_evidence())
        self.assertEqual(FROZEN, state["schedules"]["s"]["owed"])

    def test_debt_without_a_named_attempt_or_proof_is_refused(self):
        # Red before the fix: each of these seeded a launchable occurrence.
        for owed in ({},
                     {"intent_id": "intent-1"},
                     {"no_launch_evidence": _deferred_evidence()},
                     {"intent_id": "", "no_launch_evidence": _deferred_evidence()}):
            with self.assertRaises(ControllerRefused):
                self._seed(**owed)

    def test_a_contradictory_or_mismatched_proof_is_refused(self):
        for evidence in (_deferred_evidence(woke=True),
                         _deferred_evidence(adopted=True),
                         _deferred_evidence(intent_id="other-attempt"),
                         _deferred_evidence(outcome="launched")):
            with self.assertRaises(ControllerRefused):
                self._seed(intent_id="intent-1", no_launch_evidence=evidence)
