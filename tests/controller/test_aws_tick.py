"""Focused proof for ``python -m deploy.aws.controller.tick`` and its pinned Step 0 bundle.

No AWS account, network, real clock or sleep is used: the fleet is a stateful fake
that follows the real fleet function's job rules (idempotent on job id +
byte-identical request, ``Unconfirmed submission`` for a reserved id with no
command), the clock is injected, and the shell scripts are run only against a
throw-away ``HOME`` with every scratch path redirected.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import importlib.util
import io
import json
import os
import re
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from otto import adherence  # noqa: E402

# ``deploy.*`` is imported for the duration of this module only. Other suites assert
# that no ``deploy`` module is loaded in the shared test process (they model a wheel
# without it), so the import happens in ``setUpModule`` and is purged afterwards.
tick = Ec2FleetConfig = Ec2FleetTransport = FleetRefused = InvocationError = RetryPolicy = None


def setUpModule() -> None:
    global tick, Ec2FleetConfig, Ec2FleetTransport, FleetRefused, InvocationError, RetryPolicy
    tick = importlib.import_module("deploy.aws.controller.tick")
    transport = importlib.import_module("deploy.aws.driver.ec2_fleet_transport")
    Ec2FleetConfig = transport.Ec2FleetConfig
    Ec2FleetTransport = transport.Ec2FleetTransport
    FleetRefused = transport.FleetRefused
    InvocationError = transport.InvocationError
    RetryPolicy = transport.RetryPolicy


def tearDownModule() -> None:
    for name in [name for name in sys.modules if name == "deploy" or name.startswith("deploy.")]:
        del sys.modules[name]


BUNDLE = _REPO_ROOT / "deploy" / "aws" / "controller"
HOST = "i-0123456789abcdef0"
OTHER_HOST = "i-0fedcba9876543210"
PREFIX = ("s3://omp-astrid-storage-example/workspace/otto-controller/releases/"
          + "a" * 40)
ROUTING = "default_route: fast\nroutes:\n  fast:\n    model: local/fast-model\n    effort: low\n"
SLOT = "lead@2026-12-30T10:00Z"
INTENT = "intent-lead-174-20261230T1000Z"
COMMAND = "11111111-2222-3333-4444-555555555555"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stdout_lines(done: subprocess.CompletedProcess) -> list[str]:
    """The gate's stdout with its one readiness marker (a `printf` for the wake's eval) named."""
    marker = "printf '%s\\n' 'tick-prelude: TOOL_READINESS_JSON {"
    return ["marker" if line.startswith(marker) else line for line in done.stdout.splitlines()]


def evaluated(done: subprocess.CompletedProcess) -> str:
    """What the wake's own ``eval "$E"`` of the gate's stdout prints.

    That is the only stream the real fleet hands back to the controller (its job
    stdout and assistant/status messages; never stderr).
    """
    ran = subprocess.run(["bash", "-c", 'eval "$1"', "_", done.stdout], capture_output=True,
                         text=True, timeout=60, cwd=tempfile.gettempdir())
    return ran.stdout


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class FakeFleet:
    """The fleet function's job rules, in memory, with fault injection."""

    def __init__(self, state_dir: Path | None = None, *, state: str = "running") -> None:
        self.state_dir = state_dir
        self.state = state
        self.ready_after = 0          # ``ready`` answers False this many times first
        self.calls: list[str] = []
        self.jobs: dict[str, dict] = {}
        self.submits: list[dict] = []
        self.refuse: str | None = None          # raise FleetRefused on the first send
        self.fault: str | None = None           # lost_before_command | lost_after_command
        self.start_error: str | None = None
        self.poll_script: list[dict] = [{"status": "Pending"},
                                        {"status": "Success", "exit_code": 0, "stdout": ""}]
        self.poll_error = False
        self.message_texts: list[tuple[str, str]] = []
        self.intent_durable_at_submit: bool | None = None
        self.artifacts: list[dict] = []

    # -- host ----------------------------------------------------------------
    def status(self, instance_id):
        self.calls.append("status")
        return {"instance": {"name": "w", "instance_id": instance_id, "state": self.state}}

    def start_host(self, instance_id):
        self.calls.append("start")
        if self.start_error:
            raise FleetRefused(self.start_error)
        self.state = "running"
        return {"instance": {"state": "pending"}}

    def ready(self, instance_id):
        self.calls.append("ready")
        if self.ready_after > 0:
            self.ready_after -= 1
            return {"instance_id": instance_id, "ready": False}
        return {"instance_id": instance_id, "ready": True}

    def stop_host(self, instance_id):
        self.calls.append("stop")
        self.state = "stopped"
        return {"instance": {"state": "stopping"}}

    # -- jobs ----------------------------------------------------------------
    def submit_job(self, *, instance_id, prompt, model, minutes, workspace, tools="on",
                   job_id=None, owner=None, resume_job=None):
        self.calls.append("submit")
        request = {"instance_id": instance_id, "job_id": job_id, "prompt": prompt, "model": model,
                   "minutes": minutes, "workspace": workspace, "tools": tools}
        self.submits.append(request)
        if self.state_dir is not None:
            durable = [p.read_text() for p in (self.state_dir / "intents").glob("host-*.json")]
            self.intent_durable_at_submit = any(job_id in text for text in durable)
        digest = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        row = self.jobs.get(job_id)
        if row is not None:
            if row["digest"] != digest:
                raise FleetRefused("Job ID already reserved for another request")
            if not row.get("command_id"):
                raise FleetRefused("Unconfirmed submission. Check with administrator before retrying")
            return {"job_id": job_id, "command_id": row["command_id"], "status": "Pending"}
        if self.refuse:
            raise FleetRefused(self.refuse)
        row = self.jobs[job_id] = {"digest": digest, "command_id": None, "polls": 0}
        if self.fault == "lost_before_command":
            raise InvocationError("aws lambda invoke failed (255): timed out")
        row["command_id"] = COMMAND
        if self.fault == "lost_after_command":
            raise InvocationError("fleet function returned an empty response")
        return {"job_id": job_id, "command_id": COMMAND, "status": "Pending"}

    def poll_result(self, job_id, instance_id, command_id):
        self.calls.append("poll")
        if self.poll_error:
            raise InvocationError("aws lambda invoke failed (255): throttled")
        row = self.jobs.get(job_id)
        if row is None or row["command_id"] != command_id:
            raise FleetRefused("Unknown job or command")
        index = min(row["polls"], len(self.poll_script) - 1)
        row["polls"] += 1
        return {"job_id": job_id, "command_id": command_id, **self.poll_script[index]}

    def lookup_result(self, job_id, instance_id):
        self.calls.append("lookup")
        row = self.jobs.get(job_id)
        if not row or not row["command_id"]:
            return {"lookup": "unconfirmed" if row else "absent"}
        return {"lookup": "in_progress", "command_id": row["command_id"]}

    def outputs(self, job_id):
        self.calls.append("outputs")
        return {"files": self.artifacts}

    def messages(self, job_id):
        self.calls.append("messages")
        return {"messages": [{"time": "2026-12-30T10:05:00Z", "role": role, "text": text}
                             for role, text in self.message_texts]}


class TickCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.state = self.tmp / "state"
        self.routing = self.tmp / "model-routing.yaml"
        self.routing.write_text(ROUTING, encoding="utf-8")
        self.clock = Clock()
        self.logs: list[str] = []

    def args(self, *extra: str, host: str = HOST, workspace: str = "otto") -> list[str]:
        return ["--host", host, "--role", "lead", "--target", "banodoco/otto#174",
                "--workspace", workspace, "--routing-file", str(self.routing),
                "--state-dir", str(self.state), "--release-prefix", PREFIX,
                "--allowed-host", host, "--poll-interval", "1", *extra]

    def env(self, **extra: str) -> dict[str, str]:
        base = {"OTTO_SLOT_OB": SLOT, "OTTO_CONTROLLER_INTENT_ID": INTENT,
                "OTTO_CONTROLLER_TIMEOUT_SECONDS": "900"}
        base.update(extra)
        return base

    def run_tick(self, fleet, *extra: str, env=None, host: str = HOST, workspace: str = "otto"):
        out = io.StringIO()
        code = tick.main(self.args(*extra, host=host, workspace=workspace),
                         env=self.env() if env is None else env, fleet=fleet,
                         sleep=self.clock.sleep, monotonic=self.clock.monotonic, out=out, log=self.logs.append)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 1, "exactly one receipt line on stdout")
        return code, json.loads(lines[0])

    def fleet(self, **kwargs) -> FakeFleet:
        return FakeFleet(self.state, **kwargs)

    def green_output(self, slot: str = SLOT) -> dict:
        return {"status": "Success", "exit_code": 0, "stdout": (
            f"tick-prelude: disk free=20000MiB (pruned=no)\n"
            f"check-in: ok | slot={slot} | did=2 | blocked=0 | ack=none | next=none\n")}


# --------------------------------------------------------------------------- #
class BundleTests(TickCase):
    def test_pins_match_the_shipped_files_and_agree_with_each_other(self):
        digests = tick.verify_bundle(BUNDLE)
        self.assertEqual(tick.TICK_PRELUDE_SHA256, _sha(BUNDLE / "tick-prelude.sh"))
        pinned = (BUNDLE / "gh-overlay.sh.sha256").read_text().split()[0]
        self.assertEqual(pinned, _sha(BUNDLE / "gh-overlay.sh"))
        self.assertEqual(digests["overlay_sha256"], pinned)
        self.assertIn(f"\nG={pinned}\n", (BUNDLE / "tick-prelude.sh").read_text())

    def test_missing_or_drifted_files_refuse(self):
        for victim, how, reason in (
                ("tick-prelude.sh", "drift", "bundle_drift"),
                ("gh-overlay.sh", "drift", "bundle_drift"),
                ("gh-overlay.sh.sha256", "drift", "bundle_drift"),
                ("tick-prelude.sh", "missing", "bundle_missing"),
                ("gh-overlay.sh", "missing", "bundle_missing"),
                ("gh-overlay.sh.sha256", "missing", "bundle_missing")):
            with self.subTest(victim=victim, how=how):
                work = self.tmp / f"{victim}-{how}"
                shutil.copytree(BUNDLE, work, ignore=shutil.ignore_patterns("__pycache__"))
                if how == "missing":
                    (work / victim).unlink()
                elif victim.endswith(".sha256"):
                    (work / victim).write_text("0" * 64 + "  gh-overlay.sh\n")
                else:
                    with (work / victim).open("a") as handle:
                        handle.write("# drift\n")
                with self.assertRaises(tick.Refused) as caught:
                    tick.verify_bundle(work)
                self.assertEqual(caught.exception.reason, reason)

    def test_a_drifted_bundle_launches_nothing(self):
        fleet = self.fleet()
        real = tick.verify_bundle
        try:
            tick.verify_bundle = lambda directory=None: (_ for _ in ()).throw(
                tick.Refused("bundle_drift", "tick-prelude.sh does not match its pin"))
            code, receipt = self.run_tick(fleet)
        finally:
            tick.verify_bundle = real
        self.assertEqual((code, receipt["status"], receipt["reason"]), (4, "failed", "bundle_drift"))
        self.assertFalse(receipt["launched"])
        self.assertEqual(fleet.calls, [])

    def test_scripts_parse_under_every_available_bash(self):
        shells = [shutil.which("bash")]
        if Path("/bin/bash").exists():
            shells.append("/bin/bash")
        for shell in {item for item in shells if item}:
            for name in ("tick-prelude.sh", "gh-overlay.sh"):
                with self.subTest(shell=shell, script=name):
                    done = subprocess.run([shell, "-n", str(BUNDLE / name)],
                                          capture_output=True, text=True)
                    self.assertEqual(done.returncode, 0, done.stderr)

    def test_no_legacy_paths_and_no_floating_main(self):
        for name in ("tick-prelude.sh", "gh-overlay.sh", "tick.py"):
            text = (BUNDLE / name).read_text().lower()
            with self.subTest(file=name):
                for banned in ("personal-relay", "/opt/personal", "relay-cli", "otto_float",
                               "otto_canary_ref", "float_bin", "otto_tools"):
                    self.assertNotIn(banned, text)
        prelude = (BUNDLE / "tick-prelude.sh").read_text()
        # Hygiene thresholds and the never-force cleanup survive the cutover.
        self.assertIn("DISK_WARN_PCT=\"${TICK_PRELUDE_DISK_WARN_PCT:-70}\"", prelude)
        self.assertIn("DISK_STOP_PCT=\"${TICK_PRELUDE_DISK_STOP_PCT:-90}\"", prelude)
        self.assertIn("-mindepth 1 -maxdepth 1", prelude)
        self.assertNotIn("worktree remove --force", prelude)
        self.assertNotIn("worktree remove -f", prelude)
        self.assertIn("tomllib", prelude)


# --------------------------------------------------------------------------- #
class Step0Tests(TickCase):
    def test_both_files_come_from_the_one_release_prefix_and_are_verified_before_running(self):
        for workspace, mode in (("astrid-dev", "astrid"), ("astrid", "astrid"),
                                ("otto", "repo otto"), ("home", "repo"), (None, "repo")):
            with self.subTest(workspace=workspace):
                line = tick.step0_lines(workspace=workspace, release_prefix=PREFIX)[1]
                self.assertEqual(tick.prelude_mode(workspace), mode)
                self.assertIn(f"bash $P/tick-prelude.sh {mode})", line)
                self.assertIn(f"R={PREFIX};", line)
                self.assertIn(f"S={tick.TICK_PRELUDE_SHA256}", line)
                self.assertIn("$R/tick-prelude.sh", line)
                self.assertIn("$R/gh-overlay.sh", line)
                self.assertNotIn("/opt/", line)
                # The verifier runs before the only `bash $P/...`.
                self.assertLess(line.index("if v;then"), line.index("bash $P/"))
                self.assertIn(tick.PRELUDE_FAULT_MARKER, line)

    def test_the_wake_assignment_reaches_the_gate_so_its_own_sender_is_judged(self):
        line = tick.step0_lines(workspace="otto", release_prefix=PREFIX, role="otto-lead")[1]
        self.assertIn("E=$(OTTO_LANE_ROLE=otto-lead bash $P/tick-prelude.sh repo otto)", line)
        # Anything that is not a plain assignment name never reaches the shell.
        hostile = tick.step0_lines(workspace="otto", release_prefix=PREFIX, role="x; rm -rf ~")[1]
        self.assertNotIn("OTTO_LANE_ROLE", hostile)

    def test_render_wake_prompt_and_request_prefer_concrete_board_assignment_over_generic_role(self):
        prompt = tick.render_wake_prompt(
            role="orchestrator", assignment="portable-generation-orchestrator",
            target="banodoco/astrid-dev#4080", host=HOST, workspace="astrid-dev",
            lane="portable-generation", slot=SLOT, model="m/x", route=None,
            brief_sha256="b" * 64, reference_docs=[], event_comment_ids=[],
            deep=False, minutes=25, fault_board="banodoco/astrid-dev#4080",
            release_prefix=PREFIX)
        self.assertIn("OTTO_LANE_ROLE=portable-generation-orchestrator bash $P/tick-prelude.sh astrid", prompt)
        self.assertIn("# Wake: orchestrator on banodoco/astrid-dev#4080", prompt)
        # Request resolves --assignment > $OTTO_OWNER > --role.
        base = ["--host", HOST, "--role", "lead", "--target", "banodoco/otto#174"]
        from_env = tick.Request(tick.build_parser().parse_args(base), {"OTTO_OWNER": "otto-lead"})
        self.assertEqual((from_env.role, from_env.assignment), ("lead", "otto-lead"))
        from_flag = tick.Request(
            tick.build_parser().parse_args([*base, "--assignment", "release-19-lead"]),
            {"OTTO_OWNER": "otto-lead"})
        self.assertEqual((from_flag.role, from_flag.assignment), ("lead", "release-19-lead"))
        fallback = tick.Request(tick.build_parser().parse_args(base), {})
        self.assertEqual((fallback.role, fallback.assignment), ("lead", "lead"))

    def test_a_floating_or_foreign_prefix_is_refused(self):
        for bad in ("s3://b/workspace/otto-controller/releases/latest",
                    "s3://b/workspace/otto-controller/releases/main",
                    "s3://b/workspace/personal-relay/release",
                    "https://example.com/releases/" + "a" * 40,
                    PREFIX + "/", ""):
            with self.subTest(prefix=bad), self.assertRaises(tick.Refused):
                tick.step0_lines(workspace="otto", release_prefix=bad)

    def test_worst_case_prompt_fits_the_fleet_cap_without_elision(self):
        for workspace in ("astrid-dev", "a-very-long-workspace-name-for-otto-repo-mode"):
            with self.subTest(workspace=workspace):
                prompt = tick.render_wake_prompt(
                    role="initiative-lead", target="peteromallet/2nd-Renaissance-Man#1",
                    host=HOST, workspace=workspace, lane="a-long-lane-name-x" * 2,
                    slot="astrid-initiative-lead-deep-12h@2026-12-30T10:00Z", model="vendor/model-id",
                    route="thorough", brief_sha256="b" * 64,
                    reference_docs=["releases/r1.md", "vision.md", "README.md"],
                    event_comment_ids=list(range(100, 130)), deep=True, minutes=120,
                    fault_board="peteromallet/2nd-Renaissance-Man#1", release_prefix=PREFIX)
                self.assertLessEqual(len(prompt.encode()), tick.PROMPT_LIMIT_BYTES)
                for marker in ("Post-launch actions", "**1.", "**2.", "**3.", "**4.", "check-in:"):
                    self.assertIn(marker, prompt)

    def test_step_2_sends_the_check_in_line_below_the_run_header_block(self):
        """The directive says *body after the ``run:`` header*, never line 1 of the comment.

        ``#590``, ``#422``, ``#175``, ``#863``: wakes that read "first line" put
        ``check-in:`` above the opening header block, where envelope readers stop at the
        first blank line and never see it.
        """
        prompt = tick.render_wake_prompt(
            role="lead", target="banodoco/otto#174", host=HOST, workspace="otto", lane=None,
            slot=SLOT, model="m/x", route=None, brief_sha256="b" * 64, reference_docs=[],
            event_comment_ids=[], deep=False, minutes=60, fault_board="banodoco/otto#174",
            release_prefix=PREFIX)
        self.assertIn("First line of the message body (after the run:… header block and one "
                      "blank line)", prompt)
        self.assertNotIn("First line of your final comment", prompt)
        # The whole directive stays one contract line, so the marker and the body order
        # are read together rather than split across the section.
        step = next(line for line in prompt.splitlines() if line.startswith("**2. Check-in.**"))
        self.assertIn(f"check-in: <ok|idle|blocked|failed> | slot={SLOT} | did=<n> | "
                      "blocked=<n> | ack=<ids|none> | next=<UTC|none>", step)

    def test_a_prompt_that_cannot_fit_refuses_instead_of_truncating(self):
        with self.assertRaises(tick.Refused) as caught:
            tick.render_wake_prompt(
                role="lead", target="banodoco/otto#174", host=HOST, workspace="otto", lane=None,
                slot=SLOT, model="m/x", route=None, brief_sha256="b" * 64,
                reference_docs=["docs/" + "x" * 3000 + ".md"], event_comment_ids=[], deep=False,
                minutes=60, fault_board="banodoco/otto#174", release_prefix=PREFIX)
        self.assertEqual(caught.exception.reason, "prompt_too_large")


# --------------------------------------------------------------------------- #
class LifecycleTests(TickCase):
    def test_green_run_both_workspace_modes_submit_home_and_persist_before_submit(self):
        for workspace, mode in (("astrid-dev", "astrid"), ("otto", "repo otto")):
            with self.subTest(workspace=workspace):
                self.state = self.tmp / f"state-{workspace}"
                fleet = self.fleet(state="stopped")
                fleet.poll_script = [{"status": "Pending"}, self.green_output()]
                code, receipt = self.run_tick(fleet, workspace=workspace)
                self.assertEqual((code, receipt["status"], receipt["outcome"]), (0, "ok", "green"))
                self.assertEqual(fleet.calls[:4], ["status", "start", "ready", "submit"])
                sent = fleet.submits[0]
                self.assertEqual(sent["workspace"], "home")       # never fleet workspace=astrid
                self.assertEqual(sent["job_id"], tick.derive_job_id(INTENT))
                self.assertTrue(fleet.intent_durable_at_submit)    # job id persisted BEFORE submit
                self.assertIn(f"bash $P/tick-prelude.sh {mode})", sent["prompt"])
                self.assertLessEqual(len(sent["prompt"].encode()), tick.PROMPT_LIMIT_BYTES)
                self.assertTrue(receipt["launched"])
                self.assertEqual(receipt["fleet_workspace"], "home")
                self.assertEqual(receipt["slot_ob"], SLOT)
                self.assertEqual(receipt["intent_id"], INTENT)
                self.assertEqual(receipt["adherence"]["verdict"], "GREEN")
                self.assertEqual(receipt["adherence"]["checkin_state"], "ok")
                self.assertEqual(receipt["stopped"], {"ok": True, "kept_warm": True})
                self.assertNotIn("stop", fleet.calls)

    def test_adherence_is_recorded_once_through_otto_adherence(self):
        fleet = self.fleet()
        fleet.poll_script = [self.green_output()]
        self.run_tick(fleet)
        ticks, error = adherence.read_ticks(self.state)
        self.assertIsNone(error)
        self.assertEqual(len(ticks), 1)
        self.assertEqual((ticks[0].outcome, ticks[0].ok, ticks[0].window), ("ran", True, SLOT))
        self.assertEqual(ticks[0].model_id, "local/fast-model")
        self.assertEqual(set(ticks[0].markers), set(adherence.REQUIRED_MARKERS))
        detail = json.loads(ticks[0].detail)
        self.assertEqual(detail["job_id"], tick.derive_job_id(INTENT))
        # Replaying the same intent after the terminal record adds nothing.
        code, replay = self.run_tick(fleet)
        self.assertEqual((code, replay["status"]), (0, "ok"))
        self.assertEqual(len(adherence.read_ticks(self.state)[0]), 1)
        self.assertEqual(len(fleet.submits), 1)

    def test_a_running_host_is_not_started_and_a_job_id_from_the_controller_is_used(self):
        fleet = self.fleet(state="running")
        fleet.poll_script = [self.green_output()]
        job = "c" * 32
        code, receipt = self.run_tick(fleet, env=self.env(OTTO_CONTROLLER_JOB_ID=job))
        self.assertEqual(code, 0)
        self.assertNotIn("start", fleet.calls)
        self.assertEqual(fleet.submits[0]["job_id"], job)
        self.assertEqual(receipt["job_id"], job)

    def test_only_an_allowed_target_is_ever_started(self):
        fleet = self.fleet(state="stopped")
        out = io.StringIO()
        code = tick.main(["--host", OTHER_HOST, "--role", "lead", "--target", "banodoco/otto#174",
                          "--routing-file", str(self.routing), "--state-dir", str(self.state),
                          "--release-prefix", PREFIX, "--allowed-host", HOST],
                         env=self.env(), fleet=fleet, sleep=self.clock.sleep,
                         monotonic=self.clock.monotonic, out=out,
                         log=lambda line: None)
        receipt = json.loads(out.getvalue())
        self.assertEqual((code, receipt["reason"], receipt["launched"]), (4, "host_not_allowed", False))
        self.assertEqual(fleet.calls, [])
        # No allow-list at all is a refusal too, never an open door.
        out = io.StringIO()
        code = tick.main(["--host", HOST, "--role", "lead", "--target", "banodoco/otto#174",
                          "--routing-file", str(self.routing), "--state-dir", str(self.state),
                          "--release-prefix", PREFIX],
                         env=self.env(), fleet=fleet, sleep=self.clock.sleep,
                         monotonic=self.clock.monotonic, out=out,
                         log=lambda line: None)
        self.assertEqual((code, json.loads(out.getvalue())["reason"]), (4, "no_allowed_hosts"))
        self.assertEqual(fleet.calls, [])

    def test_allowed_hosts_may_come_from_the_environment(self):
        fleet = self.fleet()
        fleet.poll_script = [self.green_output()]
        out = io.StringIO()
        code = tick.main(["--host", HOST, "--role", "lead", "--target", "banodoco/otto#174",
                          "--routing-file", str(self.routing), "--state-dir", str(self.state),
                          "--release-prefix", PREFIX],
                         env=self.env(OTTO_CONTROLLER_ALLOWED_HOSTS=f"{OTHER_HOST}, {HOST}"),
                         fleet=fleet, sleep=self.clock.sleep, monotonic=self.clock.monotonic, out=out, log=lambda line: None)
        self.assertEqual(code, 0)

    def test_host_that_never_becomes_ready_defers_without_a_submit(self):
        fleet = self.fleet(state="stopped")
        fleet.ready_after = 10 ** 6
        code, receipt = self.run_tick(fleet, "--ready-timeout", "60")
        self.assertEqual((code, receipt["status"], receipt["reason"]), (75, "deferred", "not_ready"))
        self.assertFalse(receipt["launched"])
        self.assertNotIn("submit", fleet.calls)
        self.assertLessEqual(sum(self.clock.slept), 60 + 5)

    def test_start_failure_defers_without_a_submit(self):
        fleet = self.fleet(state="stopped")
        fleet.start_error = "Instance not visible in this fleet"
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["reason"]), (75, "start_failed"))
        self.assertNotIn("submit", fleet.calls)

    def test_transition_refusal_is_retried_then_succeeds(self):
        fleet = self.fleet(state="stopped")
        attempts = {"n": 0}
        real = fleet.start_host

        def flaky(instance_id):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise FleetRefused("Wait for the current state transition before retrying")
            return real(instance_id)

        fleet.start_host = flaky
        fleet.poll_script = [self.green_output()]
        code, _ = self.run_tick(fleet)
        self.assertEqual((code, attempts["n"]), (0, 3))
        self.assertEqual(self.clock.slept.count(tick.TRANSITION_SLEEP), 2)

    def test_dry_run_makes_no_fleet_call_and_writes_nothing(self):
        fleet = self.fleet()
        code, receipt = self.run_tick(fleet, "--dry-run")
        self.assertEqual((code, receipt["status"], receipt["outcome"]), (0, "ok", "dry-run"))
        self.assertEqual(fleet.calls, [])
        self.assertFalse(receipt["launched"])
        self.assertEqual(receipt["would_run"]["prelude_mode"], "repo otto")
        self.assertFalse(self.state.exists())


# --------------------------------------------------------------------------- #
class SubmittedPromptAdherenceTests(TickCase):
    """Adherence attests the prompt the fleet was handed, never the unsubmitted brief.

    ``_plan`` renders the canonical four-layer brief and a separate pointer-first
    wake prompt; only the prompt is submitted. Adherence therefore records the
    *prompt* digest, byte count and layer markers, and ``_record_adherence``
    re-derives all three from the submitted bytes so any divergence fails closed.
    """

    def intent_path(self) -> Path:
        return self.state / "intents" / f"host-{HOST}.json"

    def rewrite_intent(self, mutate) -> None:
        document = json.loads(self.intent_path().read_text(encoding="utf-8"))
        for record in document["intents"]:
            mutate(record)
        self.intent_path().write_text(json.dumps(document, sort_keys=True), encoding="utf-8")

    def run_once_green(self, fleet) -> str:
        """One green wake, returning the exact prompt submitted; drops the first tick."""
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["status"], receipt["outcome"]), (0, "ok", "green"))
        (self.state / "adherence.jsonl").unlink(missing_ok=True)
        return fleet.submits[0]["prompt"]

    @staticmethod
    def drop_layer(prompt: str, name: str) -> str:
        """``prompt`` with the whole ``## <name>`` section removed."""
        kept, skipping = [], False
        for line in prompt.splitlines():
            if line.strip() == f"## {name}":
                skipping = True
                continue
            if skipping and line.startswith("## "):
                skipping = False
            if not skipping:
                kept.append(line)
        return "\n".join(kept) + "\n"

    def recover(self, fleet, mutate) -> dict:
        """Corrupt the persisted intent and replay it through the adoption path."""
        self.rewrite_intent(mutate)
        (self.state / "adherence.jsonl").unlink(missing_ok=True)
        code, receipt = self.run_tick(fleet)
        self.assertEqual(code, 0)
        return receipt

    def test_markers_come_from_the_prompt_bytes_and_name_only_present_layers(self):
        prompt = tick.render_wake_prompt(
            role="lead", target="banodoco/otto#174", host=HOST, workspace="otto", lane=None,
            slot=SLOT, model="m/x", route=None, brief_sha256="b" * 64, reference_docs=[],
            event_comment_ids=[], deep=False, minutes=60, fault_board="banodoco/otto#174",
            release_prefix=PREFIX)
        self.assertEqual(tick.submitted_prompt_markers(prompt), tuple(adherence.REQUIRED_MARKERS))
        for dropped in adherence.REQUIRED_MARKERS:
            with self.subTest(dropped=dropped):
                markers = tick.submitted_prompt_markers(self.drop_layer(prompt, dropped))
                self.assertEqual(set(markers), set(adherence.REQUIRED_MARKERS) - {dropped})
        self.assertEqual(tick.submitted_prompt_markers(""), ())

    def test_a_green_run_attests_the_submitted_prompt_not_the_unsubmitted_brief(self):
        fleet = self.fleet(state="running")
        fleet.poll_script = [self.green_output()]
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["status"], receipt["outcome"]), (0, "ok", "green"))
        submitted = fleet.submits[0]["prompt"]
        digest = hashlib.sha256(submitted.encode("utf-8")).hexdigest()
        for name in adherence.REQUIRED_MARKERS:
            self.assertIn(f"## {name}", submitted)

        ticks, error = adherence.read_ticks(self.state)
        self.assertIsNone(error)
        self.assertEqual(len(ticks), 1)
        record = ticks[0]
        self.assertTrue(record.ok)
        self.assertEqual(record.prompt_sha256, digest)
        self.assertEqual(record.prompt_bytes, len(submitted.encode("utf-8")))
        self.assertEqual(record.markers, tuple(adherence.REQUIRED_MARKERS))
        detail = json.loads(record.detail)
        self.assertEqual(detail["sent_prompt_sha256"], digest)
        self.assertEqual(receipt["prompt_sha256"], digest)
        self.assertEqual(receipt["prompt_bytes"], len(submitted.encode("utf-8")))
        # The brief was rendered but never submitted: it is named for traceability
        # only, and can never be what the tick attests.
        self.assertEqual(detail["brief_sha256"], receipt["brief_sha256"])
        self.assertNotEqual(record.prompt_sha256, receipt["brief_sha256"])

    def test_a_record_naming_the_brief_digest_fails_closed_against_the_submitted_prompt(self):
        fleet = self.fleet(state="running")
        fleet.poll_script = [self.green_output()]
        self.run_once_green(fleet)

        def corrupt(record):
            # The old bug: the digest and byte count named the brief, never the prompt.
            record["prompt_sha256"] = record["brief_sha256"]
            record["prompt_bytes"] = record["brief_bytes"]
            record["adherence_recorded"] = False

        receipt = self.recover(fleet, corrupt)
        ticks, _ = adherence.read_ticks(self.state)
        self.assertEqual(len(ticks), 1)
        record = ticks[0]
        self.assertFalse(record.ok)
        self.assertIn("prompt_sha256_mismatch", record.reasons)
        self.assertIn("prompt_bytes_mismatch", record.reasons)
        self.assertTrue(any("adherence_invalid" in reason for reason in receipt["reasons"]))

    def test_a_submitted_prompt_missing_a_layer_fails_closed_with_markers_missing(self):
        fleet = self.fleet(state="running")
        fleet.poll_script = [self.green_output()]
        full = self.run_once_green(fleet)
        self.assertEqual(json.loads(self.intent_path().read_text())["intents"][0]["markers"],
                         list(adherence.REQUIRED_MARKERS))
        edited = self.drop_layer(full, "scope")
        self.assertNotIn("## scope", edited)

        def corrupt(record):
            record["submit"]["prompt"] = edited
            record["prompt_sha256"] = hashlib.sha256(edited.encode("utf-8")).hexdigest()
            record["prompt_bytes"] = len(edited.encode("utf-8"))
            record["adherence_recorded"] = False

        receipt = self.recover(fleet, corrupt)
        ticks, _ = adherence.read_ticks(self.state)
        self.assertEqual(len(ticks), 1)
        record = ticks[0]
        self.assertFalse(record.ok)
        self.assertIn("markers_missing:scope", record.reasons)
        self.assertNotIn("scope", record.markers)
        self.assertTrue(any("adherence_invalid" in reason for reason in receipt["reasons"]))


# --------------------------------------------------------------------------- #
class RecoveryTests(TickCase):
    def test_same_job_is_resumed_after_a_poll_deadline_never_resubmitted(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "InProgress"}]
        code, first = self.run_tick(fleet)
        self.assertEqual((code, first["status"], first["reason"]), (1, "unknown", "deadline"))
        job_id, command_id = first["job_id"], first["command_id"]
        self.assertEqual(command_id, COMMAND)
        self.assertTrue(first["launched"])
        self.assertEqual(len(fleet.submits), 1)
        # The restart: same intent, the job has meanwhile finished.
        fleet.poll_script = [self.green_output()]
        fleet.jobs[job_id]["polls"] = 0
        code, second = self.run_tick(fleet)
        self.assertEqual((code, second["status"]), (0, "ok"))
        self.assertEqual((second["job_id"], second["command_id"]), (job_id, command_id))
        self.assertTrue(second["adopted"])
        self.assertEqual(len(fleet.submits), 1, "recovery must not submit a second time")

    def test_lost_reply_after_the_fleet_stored_the_command_reattaches_read_only(self):
        fleet = self.fleet()
        fleet.fault = "lost_after_command"
        code, first = self.run_tick(fleet)
        self.assertEqual((code, first["status"], first["reason"]), (1, "unknown", "submission_unconfirmed"))
        self.assertIsNone(first["command_id"])
        fleet.fault = None
        fleet.poll_script = [self.green_output()]
        code, second = self.run_tick(fleet)
        self.assertEqual((code, second["status"]), (0, "ok"))
        self.assertEqual(len(fleet.jobs), 1, "one job, ever")
        self.assertEqual(len(fleet.submits), 1)
        self.assertTrue(second["adopted"])
        self.assertFalse(second["launched"])
        self.assertEqual(fleet.calls[-4:], ["lookup", "poll", "messages", "outputs"])

    def test_unknown_submission_is_never_launched_a_second_time(self):
        fleet = self.fleet()
        fleet.fault = "lost_before_command"
        code, first = self.run_tick(fleet)
        self.assertEqual((code, first["status"]), (1, "unknown"))
        fleet.fault = None
        code, second = self.run_tick(fleet)
        self.assertEqual(len(fleet.submits), 1)
        self.assertEqual(fleet.calls[-1], "lookup")
        self.assertEqual((code, second["status"], second["reason"]), (1, "unknown", "submission_unconfirmed"))
        self.assertEqual(len(fleet.jobs), 1)
        self.assertEqual(second["job_id"], first["job_id"])

    def test_transport_refusal_before_reservation_is_a_proven_no_launch(self):
        for message in ("Fleet busy. Retry shortly", "SSM not online. Retry shortly",
                        "Instance must be running", "Instance not visible in this fleet"):
            with self.subTest(message=message):
                self.state = self.tmp / ("s-" + re.sub(r"\W", "", message)[:12])
                fleet = self.fleet()
                fleet.refuse = message
                code, receipt = self.run_tick(fleet)
                self.assertEqual((code, receipt["status"], receipt["reason"]),
                                 (75, "deferred", "submit_refused"))
                self.assertFalse(receipt["launched"])
                self.assertEqual(fleet.jobs, {})
                # Nothing is left behind to block the retry, which then simply succeeds.
                fleet.refuse = None
                fleet.poll_script = [self.green_output()]
                code, retry = self.run_tick(fleet)
                self.assertEqual((code, retry["status"]), (0, "ok"))

    def test_other_refusals_are_unknown_not_a_proof_of_no_launch(self):
        fleet = self.fleet()
        fleet.refuse = "fleet function errored: Unhandled"
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["status"]), (1, "unknown"))

    def test_a_job_in_flight_on_the_host_defers_a_different_obligation(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "InProgress"}]
        self.run_tick(fleet)                                   # leaves intent A running
        other = self.env(OTTO_CONTROLLER_INTENT_ID="intent-other", OTTO_SLOT_OB="other@2026-12-30T11:00Z")
        code, receipt = self.run_tick(fleet, env=other)
        self.assertEqual((code, receipt["status"], receipt["reason"]), (75, "deferred", "job_in_flight"))
        self.assertEqual(len(fleet.submits), 1)
        # Once A is terminal the other obligation proceeds.
        job = next(iter(fleet.jobs))
        fleet.jobs[job]["polls"] = 0
        fleet.poll_script = [self.green_output()]
        code, receipt = self.run_tick(fleet, env=other)
        self.assertEqual((code, receipt["status"]), (0, "ok"))
        self.assertEqual(len(fleet.submits), 2)

    def test_host_lock_defers_without_touching_the_fleet(self):
        fleet = self.fleet()
        held = tick.HostLock(self.state, HOST)
        self.assertTrue(held.acquire())
        self.addCleanup(held.release)
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["status"], receipt["reason"]), (75, "deferred", "host_locked"))
        self.assertEqual(fleet.calls, [])

    def test_an_unreadable_intent_store_refuses_rather_than_risking_a_second_job(self):
        path = self.state / "intents" / f"host-{HOST}.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json")
        fleet = self.fleet()
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["reason"]), (4, "intent_store_unreadable"))
        self.assertNotIn("submit", fleet.calls)

    def test_a_crash_is_always_a_receipt_and_is_classified_by_what_could_have_been_sent(self):
        real_put = tick.IntentStore.put
        try:
            # Before the intent is durable nothing can have been sent: a refusal.
            def never_durable(self, record):
                raise OSError("disk full")

            tick.IntentStore.put = never_durable
            fleet = self.fleet()
            code, receipt = self.run_tick(fleet)
            self.assertEqual((code, receipt["status"], receipt["reason"]), (4, "failed", "internal_error"))
            self.assertNotIn("submit", fleet.calls)

            # After the submit the job may exist: unknown, and its identity is kept.
            self.state = self.tmp / "later"
            calls = {"n": 0}

            def dies_after_submit(self, record):
                calls["n"] += 1
                if calls["n"] > 1:
                    raise OSError("disk full")
                return real_put(self, record)

            tick.IntentStore.put = dies_after_submit
            fleet = self.fleet()
            code, receipt = self.run_tick(fleet)
            self.assertEqual((code, receipt["status"], receipt["reason"]), (1, "unknown", "internal_error"))
            self.assertEqual(receipt["job_id"], tick.derive_job_id(INTENT))
        finally:
            tick.IntentStore.put = real_put

    def test_poll_errors_end_the_poll_as_unknown_and_keep_the_job(self):
        fleet = self.fleet()
        fleet.poll_error = True
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["status"], receipt["reason"]), (1, "unknown", "poll_failed"))
        self.assertEqual(receipt["command_id"], COMMAND)


# --------------------------------------------------------------------------- #
class RealTransportTests(TickCase):
    """The adapter over the real ``Ec2FleetTransport``, with only the AWS call faked."""

    def transport(self, handler):
        config = Ec2FleetConfig(function_arn="fleet-fn", aws_bin="aws")

        def invoker(invocation):
            return handler(json.loads(invocation.payload))

        return Ec2FleetTransport(config, invoker=invoker, sleeper=lambda s: None,
                                 retry=RetryPolicy(max_attempts=2, base_delay=0, max_delay=0, jitter=0))

    def test_result_patch_resolves_only_the_bound_fleet_record_and_never_issues_a_command(self):
        # Apply the deployment delta to a private copy, never the captured baseline.
        source = self.tmp / "index.py"
        shutil.copyfile(BUNDLE.parent / "fleet-baseline/controller/index.py", source)
        subprocess.run(["git", "apply", str(BUNDLE / "fleet-result.patch")], cwd=self.tmp, check=True)
        aws = mock.MagicMock()
        modules = {"boto3": aws, "botocore.config": mock.MagicMock(),
                   "botocore.exceptions": mock.MagicMock(ClientError=OSError, BotoCoreError=RuntimeError)}
        env = dict(TEMPLATE="t", DOCUMENT="v1", DOCUMENT_V2="v2", BUCKET="b", TABLE="jobs")
        with mock.patch.dict(os.environ, env), mock.patch.dict(sys.modules, modules):
            handler = runpy.run_path(str(source))["handler"]
        table = aws.resource.return_value.Table.return_value
        ssm = aws.client.return_value
        job = "e" * 32
        fleet = self.transport(lambda request: handler(request, None))
        table.get_item.return_value = {}
        self.assertEqual(fleet.lookup_result(job, HOST)["lookup"], "absent")
        table.get_item.assert_called_once_with(Key={"key": "job#" + job}, ConsistentRead=True)
        row = {"instance_id": HOST}
        table.get_item.return_value = {"Item": row}
        self.assertEqual(fleet.lookup_result(job, HOST)["lookup"], "unconfirmed")
        with self.assertRaises(FleetRefused):
            fleet.lookup_result(job, OTHER_HOST)
        ssm.get_command_invocation.assert_not_called()
        row["command_id"] = COMMAND
        invocation = dict(DocumentName="v2", DocumentVersion="1", InstanceId=HOST,
                          CommandId=COMMAND, Status="InProgress")
        ssm.get_command_invocation.return_value = invocation
        pending = fleet.lookup_result(job, HOST)
        self.assertEqual((pending["lookup"], pending["command_id"]), ("in_progress", COMMAND))
        invocation.update(Status="Success", ResponseCode=0)
        final = fleet.lookup_result(job, HOST)
        self.assertEqual((final["lookup"], final["status"], final["command_id"]), ("terminal", "Success", COMMAND))
        ssm.get_command_invocation.assert_called_with(CommandId=COMMAND, InstanceId=HOST, PluginName="RunJob")
        ssm.send_command.assert_not_called()
        self.assertTrue(all(call.kwargs["Item"]["key"] == "lock" for call in table.put_item.call_args_list))

    def test_legacy_or_unbound_lookup_is_not_absence(self):
        for response, reason in [
                ({"error": "Unknown action or incorrect fields"}, "lookup_unsupported"),
                ({"error": "command_id required"}, "lookup_unsupported"),
                ({"ok": True, "lookup": "absent", "instance_id": OTHER_HOST, "job_id": "e" * 32}, "lookup_failed"),
                ({"ok": True, "lookup": "absent", "instance_id": HOST, "job_id": "f" * 32}, "lookup_failed"),
                ({"ok": True, "lookup": "absent", "instance_id": HOST, "job_id": "e" * 32,
                  "command_id": COMMAND}, "lookup_failed")]:
            with self.subTest(response=response):
                calls = []
                transport = self.transport(lambda req: calls.append(req) or response)
                code, receipt = self.run_tick(transport, "--adopt-only", env=self.env(OTTO_CONTROLLER_JOB_ID="e" * 32))
                self.assertEqual((code, receipt["status"], receipt["reason"]), (1, "unknown", reason))
                self.assertEqual(calls, [{"action": "result", "instance_id": HOST, "job_id": "e" * 32}])

    def test_full_lifecycle_over_the_real_transport(self):
        seen: list[dict] = []

        def handler(request):
            seen.append(request)
            action = request["action"]
            if action == "status":
                return {"instance": {"state": "stopped"}}
            if action == "start":
                return {"instance": {"state": "pending"}}
            if action == "ready":
                return {"instance_id": request["instance_id"], "ready": True}
            if action == "run":
                return {"instance_id": request["instance_id"], "job_id": request["job_id"],
                        "command_id": COMMAND, "status": "Pending"}
            if action == "result":
                return {"status": "Success", "exit_code": 0, "stdout": self.green_output()["stdout"]}
            if action == "messages":
                return {"messages": []}
            raise AssertionError(action)

        code, receipt = self.run_tick(self.transport(handler))
        self.assertEqual((code, receipt["status"]), (0, "ok"))
        self.assertEqual([r["action"] for r in seen if r["action"] != "result"],
                         ["status", "start", "ready", "run", "messages", "outputs"])
        run = next(r for r in seen if r["action"] == "run")
        self.assertEqual((run["workspace"], run["tools"], run["job_id"]),
                         ("home", "on", tick.derive_job_id(INTENT)))
        self.assertLessEqual(len(run["prompt"].encode()), tick.PROMPT_LIMIT_BYTES)

    def test_fleet_error_replies_are_classified_by_what_they_prove(self):
        for error, status, code_expected in (
                ("Fleet busy. Retry shortly", "deferred", 75),
                ("SSM not online. Retry shortly", "deferred", 75),
                ("Unconfirmed submission. Check with administrator before retrying", "unknown", 1),
                ("Job ID already reserved for another request", "unknown", 1)):
            with self.subTest(error=error):
                self.state = self.tmp / ("t-" + re.sub(r"\W", "", error)[:10])

                def handler(request, error=error):
                    if request["action"] == "status":
                        return {"instance": {"state": "running"}}
                    if request["action"] == "ready":
                        return {"ready": True}
                    return {"error": error}

                code, receipt = self.run_tick(self.transport(handler))
                self.assertEqual((code, receipt["status"]), (code_expected, status))


# --------------------------------------------------------------------------- #
class AdoptOnlyTests(TickCase):
    def test_adopt_only_polls_a_known_job_and_never_submits_or_starts(self):
        fleet = self.fleet(state="stopped")
        job = "d" * 32
        fleet.jobs[job] = {"digest": "x", "command_id": COMMAND, "polls": 0}
        fleet.poll_script = [self.green_output()]
        code, receipt = self.run_tick(
            fleet, "--command-id", COMMAND,
            env=self.env(OTTO_CONTROLLER_ADOPT_ONLY="1", OTTO_CONTROLLER_JOB_ID=job))
        self.assertEqual((code, receipt["status"]), (0, "ok"))
        self.assertTrue(receipt["adopted"])
        self.assertFalse(receipt["launched"])
        self.assertEqual(set(fleet.calls) - {"poll", "messages", "outputs"}, set())

    def test_adopt_only_reports_a_failed_terminal_job(self):
        fleet = self.fleet()
        job = "d" * 32
        fleet.jobs[job] = {"digest": "x", "command_id": COMMAND, "polls": 0}
        fleet.poll_script = [{"status": "Failed", "exit_code": 1, "error_code": "job_failed"}]
        code, receipt = self.run_tick(
            fleet, "--command-id", COMMAND,
            env=self.env(OTTO_CONTROLLER_ADOPT_ONLY="1", OTTO_CONTROLLER_JOB_ID=job))
        self.assertEqual((code, receipt["status"], receipt["outcome"]), (3, "failed", "red"))

    def test_adopt_only_without_a_command_id_requires_explicit_absence(self):
        fleet = self.fleet()
        code, receipt = self.run_tick(
            fleet, env=self.env(OTTO_CONTROLLER_ADOPT_ONLY="1", OTTO_CONTROLLER_JOB_ID="e" * 32))
        self.assertEqual((code, receipt["status"], receipt["outcome"]), (4, "failed", "absent"))
        self.assertFalse(receipt["launched"])
        self.assertEqual(fleet.calls, ["lookup"])

    def test_adopt_only_finds_the_command_in_the_local_intent(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "InProgress"}]
        _, first = self.run_tick(fleet)
        fleet.jobs[first["job_id"]]["polls"] = 0
        fleet.poll_script = [self.green_output()]
        code, receipt = self.run_tick(fleet, env=self.env(OTTO_CONTROLLER_ADOPT_ONLY="1"))
        self.assertEqual((code, receipt["status"]), (0, "ok"))
        self.assertEqual(len(fleet.submits), 1)


class FleetReceiptTests(unittest.TestCase):
    """The fleet function hands back the job's bounded ``OMP_JOB_RECEIPT`` on every terminal exit."""

    @classmethod
    def setUpClass(cls) -> None:
        aws = mock.MagicMock()
        modules = {"boto3": aws, "botocore.config": mock.MagicMock(),
                   "botocore.exceptions": mock.MagicMock(ClientError=OSError, BotoCoreError=RuntimeError)}
        env = dict(TEMPLATE="t", DOCUMENT="v1", DOCUMENT_V2="v2", BUCKET="b", TABLE="jobs")
        with mock.patch.dict(os.environ, env), mock.patch.dict(sys.modules, modules):
            cls.namespace = runpy.run_path(str(BUNDLE / "fleet_quota_index.py"))
        cls.ssm = aws.client.return_value

    RAW = {"schema": 1, "job": "e" * 32, "outcome": "budget", "exit": 75, "budget_seconds": 0,
           "elapsed_seconds": 1, "stderr": "no budget left", "unexpected": "dropped",
           "artifacts": {"count": 2, "bytes": 30, "names": ["a.txt", "b.txt"], "leak": "x"}}

    def line(self, raw=None) -> str:
        return "OMP_JOB_RECEIPT " + json.dumps(self.RAW if raw is None else raw) + "\n"

    def test_the_last_receipt_line_is_cut_down_to_its_safe_bounded_fields(self):
        receipt = self.namespace["receipt"]
        out = "chatter\n" + self.line({**self.RAW, "exit": 1}) + "more\n" + self.line()
        self.assertEqual(receipt(out), {
            "exit_code": 75, "outcome": "budget", "budget_s": 0, "elapsed_s": 1,
            "stderr_tail": "no budget left",
            "artifacts": {"count": 2, "bytes": 30, "names": ["a.txt", "b.txt"]}})
        hostile = {**self.RAW, "exit": 9999, "outcome": "rm -rf", "budget_seconds": "soon",
                   "stderr": "token: " + "s" * 40, "artifacts": "everything"}
        self.assertEqual(receipt(self.line(hostile)), {
            "exit_code": None, "outcome": None, "budget_s": None, "elapsed_s": 1,
            "stderr_tail": "[Sensitive output withheld]", "artifacts": None})
        self.assertIsNone(receipt("OMP_JOB_RECEIPT {not json\n"))
        self.assertIsNone(receipt("no receipt at all\n"))

    def test_a_failed_invocation_returns_its_receipt_though_it_returns_no_stdout(self):
        glob = self.namespace["result"].__globals__
        row = {"instance_id": HOST, "command_id": COMMAND}
        for status, code, expect_stdout in (("Failed", 75, False), ("Success", 0, True)):
            with self.subTest(status=status), mock.patch.dict(glob, load_job=lambda jid: row):
                self.ssm.get_command_invocation.return_value = {
                    "DocumentName": "v2", "DocumentVersion": "1", "InstanceId": HOST, "CommandId": COMMAND,
                    "Status": status, "ResponseCode": code, "StandardOutputContent": "hi\n" + self.line()}
                answer = self.namespace["result"]({"instance_id": HOST, "job_id": "e" * 32,
                                                   "command_id": COMMAND})
                self.assertEqual(answer["receipt"]["outcome"], "budget")
                self.assertEqual("stdout" in answer, expect_stdout)


class ToolReadinessTests(TickCase):
    """The gate's ``tool_readiness`` line is bound to the wake and never read as healthy by default."""

    PIN = "a" * 40

    def marker(self, **fields) -> str:
        body = {"status": "ready", "declared_pin": self.PIN, "observed_pin": self.PIN,
                "executable": "/home/u/otto.env/otto-active/bin/otto",
                "workspace_root": "/home/u/otto/dev", "sender_ready": True, "fault": None,
                "checked_at": utc_now(), **fields}
        return "tick-prelude: TOOL_READINESS_JSON " + json.dumps(body, separators=(",", ":")) + "\n"

    def wake(self, text: str, **env) -> dict:
        fleet = self.fleet()
        out = self.green_output()
        out["stdout"] = text + out["stdout"]
        fleet.poll_script = [out]
        code, receipt = self.run_tick(fleet, env=self.env(**env))
        self.assertEqual((code, receipt["status"]), (0, "ok"))
        return receipt

    def test_a_proven_ready_marker_is_bound_to_this_host_and_slot_and_is_healthy(self):
        receipt = self.wake(self.marker())
        ready = receipt["tool_readiness"]
        self.assertEqual((ready["status"], ready["host"], ready["slot"]), ("ready", HOST, SLOT))
        self.assertEqual(ready["observed_pin"], self.PIN)
        self.assertEqual(set(ready), {"status", "host", "slot", "declared_pin", "observed_pin",
                                      "executable", "workspace_root", "sender_ready", "fault",
                                      "checked_at", "otto_skills_revision",
                                      "astrid_skills_revision", "omp_job_sha256"})
        self.assertEqual(receipt["adherence"]["delivery"], "healthy")
        self.assertTrue(receipt["adherence"]["tool_ready"])
        ticks, _ = adherence.read_ticks(self.state)
        detail = json.loads(ticks[0].detail)
        self.assertEqual(detail["tool_readiness"], ready)
        self.assertEqual(detail["delivery"], "healthy")

    RUN_ON = {"otto_skills_revision": "1" * 40, "astrid_skills_revision": "2" * 40,
              "omp_job_sha256": "3" * 64}

    def published_row(self, receipt: dict) -> dict:
        """The schedule row a wake's receipt becomes in the ``status.json`` put to S3."""
        from otto.controller.runner import _iso, tool_readiness_of
        from otto.controller.service import ControllerService
        observe = importlib.import_module("deploy.aws.controller.observe")
        finished = datetime.now(timezone.utc)
        held = tool_readiness_of(receipt, host=HOST, slot=SLOT, checked_at=finished)
        state = {"pending": {}, "delivered": {}, "schedules": {"otto-lead-1h": {}}}
        ControllerService._record_status(state, "otto-lead-1h", {
            "status": "ok", "finished_at": _iso(finished), "tool_readiness": held})
        puts = []
        with tempfile.TemporaryDirectory() as directory:
            observe.publish({
                "complete": True, "tick_at": _iso(finished), "holder": "controller",
                "schedules": [{"name": "otto-lead-1h", "enabled": True, "role": "lead", "host": HOST,
                               "last_run_at": _iso(finished), "last_status": "ok",
                               "tool_readiness": state["schedules"]["otto-lead-1h"].get("tool_readiness")}]},
                directory=directory, env={}, now=finished,
                put=lambda key, body, timeout: puts.append((key, json.loads(body))))
        (key, status), = [put for put in puts if put[0].endswith("status/status.json")]
        return status["schedules"][0]["tool_readiness"]

    def test_the_prelude_marker_keys_are_exactly_what_the_test_marker_emits(self):
        prelude = (BUNDLE / "tick-prelude.sh").read_text()
        emitted = re.search(r"json=\"\$\(printf '(\{.*?\})' \\", prelude).group(1)
        self.assertEqual(set(re.findall(r'"(\w+)":', emitted)),
                         set(json.loads(self.marker().split("JSON ", 1)[1])) | set(self.RUN_ON))

    def test_what_the_wake_ran_on_survives_from_the_worker_line_to_the_s3_status(self):
        receipt = self.wake(self.marker(**self.RUN_ON))
        self.assertEqual({key: receipt["tool_readiness"][key] for key in self.RUN_ON}, self.RUN_ON)
        published = self.published_row(receipt)
        self.assertEqual({key: published[key] for key in self.RUN_ON}, self.RUN_ON)
        self.assertEqual((published["status"], published["host"]), ("ready", HOST))

    def test_malformed_or_oversized_run_on_values_are_dropped_and_never_demote_the_wake(self):
        for bad in ("not-a-hash", "3" * 63, "3" * 65, "g" * 64, "3" * 5000, 12, ["3" * 64],
                    "ghp_" + "z" * 36):
            with self.subTest(bad=bad if len(str(bad)) < 80 else "oversized"):
                self.state = self.tmp / f"state-{abs(hash(str(bad)))}"   # a fresh wake each time
                receipt = self.wake(self.marker(**{key: bad for key in self.RUN_ON}))
                published = self.published_row(receipt)
                for held in (receipt["tool_readiness"], published):
                    self.assertEqual(held["status"], "ready")
                    self.assertEqual([held[key] for key in self.RUN_ON], [None] * 3)
                self.assertEqual(receipt["adherence"]["delivery"], "healthy")

    def test_an_older_worker_that_omits_them_is_still_a_valid_ready_proof(self):
        receipt = self.wake(self.marker())
        self.assertEqual(receipt["tool_readiness"]["status"], "ready")
        published = self.published_row(receipt)
        self.assertEqual(published["status"], "ready")
        self.assertEqual([published[key] for key in self.RUN_ON], [None] * 3)

    def test_a_green_exit_never_recovers_a_failed_proof(self):
        receipt = self.wake(self.marker(status="failed", observed_pin=None, fault="PIN_DRIFT,PULSE_UNAVAILABLE"))
        self.assertEqual(receipt["tool_readiness"]["status"], "failed")
        self.assertEqual(receipt["tool_readiness"]["fault"], "PIN_DRIFT,PULSE_UNAVAILABLE")
        self.assertEqual(receipt["adherence"]["verdict"], "GREEN")       # observation never crashes or flips
        self.assertEqual(receipt["adherence"]["delivery"], "tool_fault")
        self.assertFalse(receipt["adherence"]["tool_ready"])
        self.assertIn("tool_fault: PIN_DRIFT,PULSE_UNAVAILABLE", " ".join(receipt["reasons"]))

    def test_a_sender_that_cannot_write_is_never_ready_even_if_the_line_says_ready(self):
        receipt = self.wake(self.marker(sender_ready=False))
        self.assertEqual(receipt["tool_readiness"]["status"], "failed")
        self.assertIs(receipt["tool_readiness"]["sender_ready"], False)
        self.assertEqual(receipt["adherence"]["delivery"], "tool_fault")
        self.assertFalse(receipt["adherence"]["tool_ready"])

    def test_a_missing_stale_forged_or_contradictory_line_is_unknown_never_ready(self):
        stale = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        cases = {
            "TOOL_READINESS_ABSENT": "",
            "TOOL_READINESS_STALE": self.marker(checked_at=stale),
            "TOOL_READINESS_INVALID": "tick-prelude: TOOL_READINESS_JSON {not json}\n",
            "TOOL_READINESS_INVALID ": self.marker(executable="x" * 201),
            "TOOL_READINESS_INCONSISTENT": self.marker(observed_pin="b" * 40),
        }
        for fault, text in cases.items():
            with self.subTest(fault=fault):
                self.setUp()
                receipt = self.wake(text)
                ready = receipt["tool_readiness"]
                self.assertEqual((ready["status"], ready["fault"]), ("unknown", fault.strip()))
                self.assertEqual((ready["host"], ready["slot"]), (HOST, SLOT))
                self.assertFalse(receipt["adherence"]["tool_ready"])
                self.assertEqual(receipt["adherence"]["delivery"], "unverified")

    def test_the_window_a_proof_is_believed_for_is_the_one_every_layer_shares(self):
        from otto.core import tool_readiness
        self.assertEqual(tick.TOOL_READINESS_MAX_AGE, tool_readiness.TOOL_READINESS_MAX_AGE)
        for name, delta in (("two hours old", timedelta(hours=-2)), ("from the future", timedelta(minutes=3))):
            with self.subTest(name):
                self.setUp()
                stamp = (datetime.now(timezone.utc) + delta).strftime("%Y-%m-%dT%H:%M:%SZ")
                receipt = self.wake(self.marker(checked_at=stamp))
                self.assertEqual(receipt["tool_readiness"]["fault"], "TOOL_READINESS_STALE")
                self.assertEqual(receipt["adherence"]["delivery"], "unverified")

    JOB_RECEIPT = {"exit_code": 75, "outcome": "budget", "budget_s": 0, "elapsed_s": 1,
                   "stderr_tail": "no budget left after the margin",
                   "artifacts": {"count": 0, "bytes": 0, "names": []}}

    def failed_wake(self, **terminal) -> dict:
        fleet = self.fleet()
        fleet.poll_script = [{"status": "Failed", "exit_code": 75, **terminal}]
        code, receipt = self.run_tick(fleet, env=self.env())
        self.assertEqual((code, receipt["status"]), (3, "failed"))
        return receipt

    def test_a_failed_exit_keeps_the_jobs_own_receipt_instead_of_reading_as_an_absent_marker(self):
        receipt = self.failed_wake(receipt=dict(self.JOB_RECEIPT))
        self.assertEqual(receipt["terminal"]["receipt"], self.JOB_RECEIPT)
        self.assertEqual((receipt["tool_readiness"]["status"], receipt["tool_readiness"]["fault"]),
                         ("unknown", "JOB_BUDGET"))

    def test_a_failed_exit_with_no_receipt_is_still_an_absent_marker(self):
        receipt = self.failed_wake()
        self.assertNotIn("receipt", receipt["terminal"])
        self.assertEqual(receipt["tool_readiness"]["fault"], "TOOL_READINESS_ABSENT")

    def test_a_job_receipt_never_replaces_a_fault_the_gate_itself_reported(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "Failed", "exit_code": 1, "receipt": dict(self.JOB_RECEIPT),
                              "stdout": self.marker(status="failed", observed_pin=None, fault="PIN_DRIFT")}]
        code, receipt = self.run_tick(fleet, env=self.env())
        self.assertEqual(receipt["tool_readiness"]["fault"], "PIN_DRIFT")

    URL = "https://bucket.s3.amazonaws.com/workspace/jobs/j/tool-readiness.json?X-Amz-Signature=x"

    def long_job(self, body: str, *, files=None, fetch=None, line=None) -> tuple[dict, FakeFleet]:
        """A wake whose agent printed 20 KB after Step 0, so the fleet's 6,000-byte tail lost the line."""
        fleet = self.fleet()
        stdout = ((line if line is not None else self.marker()) + "agent chatter\n" * 1400)[-6000:]
        self.assertNotIn("TOOL_READINESS_JSON", stdout)
        fleet.poll_script = [{"status": "Success", "exit_code": 0, "stdout": stdout}]
        fleet.artifacts = files if files is not None else [
            {"name": "tool-readiness.json", "size": len(body), "url": self.URL}]
        with mock.patch.object(tick, "fetch_artifact", fetch or (lambda url: body + "\n")):
            code, receipt = self.run_tick(fleet, env=self.env())
        self.assertEqual((code, receipt["status"]), (0, "ok"))
        return receipt, fleet

    def artifact(self, **fields) -> str:
        return self.marker(**fields).removeprefix("tick-prelude: TOOL_READINESS_JSON ").strip()

    def test_readiness_survives_the_fleets_6000_byte_stdout_tail_through_the_artifact(self):
        from otto.controller.runner import tool_readiness_of
        failed = self.artifact(status="failed", observed_pin=None, fault="PIN_DRIFT,PULSE_UNAVAILABLE")
        receipt, fleet = self.long_job(failed)
        self.assertIn("outputs", fleet.calls)
        ready = receipt["tool_readiness"]
        self.assertEqual((ready["status"], ready["fault"], ready["host"]),
                         ("failed", "PIN_DRIFT,PULSE_UNAVAILABLE", HOST))
        self.assertEqual(receipt["adherence"]["delivery"], "tool_fault")
        # ...and into the runner, as a fault, never a healthy launch.
        held = tool_readiness_of(receipt, host=HOST, slot=SLOT, checked_at=datetime.now(timezone.utc))
        self.assertEqual((held["status"], held["fault"]), ("failed", "PIN_DRIFT,PULSE_UNAVAILABLE"))
        # A proven-ready artifact is still healthy.
        receipt, _ = self.long_job(self.artifact())
        self.assertEqual((receipt["tool_readiness"]["status"], receipt["adherence"]["delivery"]),
                         ("ready", "healthy"))

    def test_a_marker_still_in_the_tail_never_asks_the_fleet_for_artifacts(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "Success", "exit_code": 0, "stdout": self.marker() + "short job\n"}]
        code, receipt = self.run_tick(fleet, env=self.env())
        self.assertEqual(receipt["tool_readiness"]["status"], "ready")
        self.assertNotIn("outputs", fleet.calls)

    def test_a_missing_foreign_oversized_or_unfetchable_artifact_is_unknown_never_ready(self):
        body = self.artifact()
        cases = {
            "no artifact": dict(files=[]),
            "another file": dict(files=[{"name": "other.json", "size": 5, "url": self.URL}]),
            "a foreign host": dict(files=[{"name": "tool-readiness.json", "size": len(body),
                                           "url": "https://evil.example/tool-readiness.json"}]),
            "oversized": dict(files=[{"name": "tool-readiness.json", "size": 1 << 20, "url": self.URL}]),
            "an unfetchable file": dict(fetch=lambda url: (_ for _ in ()).throw(OSError("denied"))),
            "a multi-line body": dict(fetch=lambda url: body + "\n" + body),
            "forged but stale": dict(fetch=lambda url: self.artifact(checked_at="2020-01-01T00:00:00Z")),
        }
        for name, extra in cases.items():
            with self.subTest(name):
                self.setUp()
                receipt, _ = self.long_job(body, **extra)
                self.assertEqual(receipt["tool_readiness"]["status"], "unknown")
                self.assertEqual(receipt["adherence"]["delivery"], "unverified")

    def test_age_demotes_a_proof_of_health_but_never_an_explicit_failure(self):
        # A 120-minute job ends with a verdict written 95 minutes earlier, at Step 0.
        old = (datetime.now(timezone.utc) - timedelta(minutes=95)).strftime("%Y-%m-%dT%H:%M:%SZ")
        failed = self.wake(self.marker(status="failed", observed_pin=None, fault="PIN_DRIFT", checked_at=old))
        self.assertEqual((failed["tool_readiness"]["status"], failed["tool_readiness"]["fault"]),
                         ("failed", "PIN_DRIFT"))
        self.assertEqual(failed["adherence"]["delivery"], "tool_fault")
        self.setUp()
        sender = self.wake(self.marker(sender_ready=False, checked_at=old))
        self.assertEqual(sender["tool_readiness"]["status"], "failed")
        self.setUp()
        ready = self.wake(self.marker(checked_at=old))
        self.assertEqual((ready["tool_readiness"]["status"], ready["tool_readiness"]["fault"]),
                         ("unknown", "TOOL_READINESS_STALE"))
        # The same holds for the artifact a long job leaves behind.
        self.setUp()
        long_failed, _ = self.long_job(self.artifact(status="failed", observed_pin=None,
                                                     fault="PIN_DRIFT", checked_at=old))
        self.assertEqual(long_failed["tool_readiness"]["status"], "failed")
        self.setUp()
        long_ready, _ = self.long_job(self.artifact(checked_at=old))
        self.assertEqual(long_ready["tool_readiness"]["status"], "unknown")
        # A failure dated in the future is still not believed.
        self.setUp()
        future = (datetime.now(timezone.utc) + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(self.wake(self.marker(status="failed", observed_pin=None, checked_at=future)
                                   )["tool_readiness"]["fault"], "TOOL_READINESS_STALE")

    def test_a_ready_line_beside_the_prelude_fault_marker_is_still_a_tool_fault(self):
        receipt = self.wake(self.marker() + tick.PRELUDE_FAULT_MARKER + "\n")
        ready = receipt["tool_readiness"]
        self.assertEqual((ready["status"], ready["fault"]), ("failed", "PRELUDE_MISSING_OR_DRIFTED"))
        self.assertEqual((ready["host"], ready["slot"]), (HOST, SLOT))
        self.assertEqual(receipt["adherence"]["verdict"], "GREEN")
        self.assertEqual(receipt["adherence"]["delivery"], "tool_fault")
        self.assertFalse(receipt["adherence"]["tool_ready"])

    def test_a_recovered_second_wake_reports_ready(self):
        first = self.wake(self.marker(status="failed", fault="PIN_DRIFT"))
        self.assertEqual(first["adherence"]["delivery"], "tool_fault")
        self.setUp()
        second = self.wake(self.marker(), OTTO_CONTROLLER_INTENT_ID="intent-lead-174-20261230T1100Z",
                           OTTO_SLOT_OB="lead@2026-12-30T11:00Z")
        self.assertEqual(second["tool_readiness"]["status"], "ready")
        self.assertEqual(second["adherence"]["delivery"], "healthy")

    def test_a_dry_run_or_unsettled_receipt_still_carries_an_unknown_readiness(self):
        code, receipt = self.run_tick(self.fleet(), "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(receipt["tool_readiness"]["status"], "unknown")
        self.assertEqual(receipt["tool_readiness"]["host"], HOST)


# --------------------------------------------------------------------------- #
class VerdictTests(TickCase):
    def test_a_failed_job_is_red_exit_3(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "Failed", "exit_code": 1, "error_code": "job_failed"}]
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["status"], receipt["outcome"]), (3, "failed", "red"))
        self.assertTrue(receipt["launched"])
        self.assertEqual(receipt["adherence"]["verdict"], "RED")
        ticks, _ = adherence.read_ticks(self.state)
        self.assertEqual(ticks[0].outcome, "failed")

    def test_a_job_killed_on_its_deadline_is_a_timeout(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "TimedOut", "exit_code": 124, "error_code": "timeout"}]
        _, receipt = self.run_tick(fleet)
        self.assertEqual(receipt["adherence"]["red_reason"], "timeout")

    def test_missing_receipt_never_flips_an_exit_zero_run_to_red(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "Success", "exit_code": 0, "stdout": "all done"}]
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["adherence"]["verdict"]), (0, "GREEN"))
        self.assertFalse(receipt["adherence"]["reporting_complete"])
        self.assertTrue(receipt["adherence"]["missing_receipt"])

    def test_only_the_workers_own_checkin_for_this_slot_counts(self):
        fleet = self.fleet()
        wrong = "check-in: ok | slot=someone@2026-12-30T10:00Z | did=1 | blocked=0 | ack=none | next=none"
        right = f"check-in: blocked | slot={SLOT} | did=0 | blocked=2 | ack=none | next=none"
        fleet.poll_script = [{"status": "Success", "exit_code": 0, "stdout": wrong}]
        fleet.message_texts = [("user", right), ("assistant", right)]
        _, receipt = self.run_tick(fleet)
        self.assertEqual(receipt["check_in"]["slot"], SLOT)
        self.assertEqual(receipt["adherence"]["checkin_state"], "blocked")
        self.assertTrue(receipt["adherence"]["blocked"])

        self.state = self.tmp / "state2"
        fleet = self.fleet()
        fleet.poll_script = [{"status": "Success", "exit_code": 0, "stdout": wrong}]
        fleet.message_texts = [("user", right)]       # the prompt side never counts
        _, receipt = self.run_tick(fleet)
        self.assertIsNone(receipt["check_in"])

    def test_host_evidence_from_the_gate_is_parsed_into_the_receipt(self):
        fleet = self.fleet()
        out = (
            "tick-prelude: astrid-setup-state status=failed stage=apt exit=100 rev=abc\n"
            "tick-prelude: DISK_HYGIENE_CRITICAL used=95%\n"
            "tick-prelude: readback prelude=aa overlay=bb wrapper=cc gh_path=/home/u/.local/bin/gh helper=omp-git-credential\n"
            "OTTO_ACTIVE_WORKERS=2\n")
        fleet.poll_script = [{"status": "Success", "exit_code": 0, "stdout": out}]
        _, receipt = self.run_tick(fleet)
        facts = receipt["host_evidence"]
        self.assertEqual(facts["setup_state"]["status"], "failed")
        self.assertEqual(facts["disk_hygiene"], "critical")
        self.assertEqual(facts["readback"]["helper"], "omp-git-credential")
        self.assertEqual(receipt["adherence"]["active_workers"], 2)
        self.assertIn("host_setup_failed", " ".join(receipt["reasons"]))

    def test_stay_warm_by_default_and_stop_only_on_request_with_no_detached_worker(self):
        fleet = self.fleet()
        fleet.poll_script = [self.green_output()]
        self.run_tick(fleet, "--stop-after-tick")
        self.assertEqual(fleet.calls.count("stop"), 1)

        self.state = self.tmp / "busy"
        fleet = self.fleet()
        out = self.green_output()
        out["stdout"] += "OTTO_ACTIVE_WORKERS=1\n"
        fleet.poll_script = [out]
        _, receipt = self.run_tick(fleet, "--stop-after-tick")
        self.assertEqual(fleet.calls.count("stop"), 0)
        self.assertEqual(receipt["stopped"]["deferred"], "active_workers")

    def test_a_stop_failure_never_changes_the_jobs_verdict(self):
        fleet = self.fleet()
        fleet.poll_script = [self.green_output()]
        fleet.stop_host = lambda instance_id: (_ for _ in ()).throw(InvocationError("boom"))
        code, receipt = self.run_tick(fleet, "--stop-after-tick")
        self.assertEqual((code, receipt["stopped"]["ok"]), (0, False))


# --------------------------------------------------------------------------- #
class InputTests(TickCase):
    def test_usage_errors_exit_2_with_a_receipt_and_no_fleet_call(self):
        fleet = self.fleet()
        cases = (
            (["--host", "nope", "--role", "lead", "--target", "banodoco/otto#1"], {}),
            (["--host", HOST, "--role", "lead", "--target", "not-a-board"], {}),
            (["--host", HOST, "--role", "Lead!", "--target", "banodoco/otto#1"], {}),
            (["--host", HOST, "--role", "lead", "--target", "banodoco/otto#1"],
             {"OTTO_CONTROLLER_JOB_ID": "XYZ"}),
            (["--host", HOST, "--role", "lead", "--target", "banodoco/otto#1", "--minutes", "5"], {}),
            (["--role", "lead"], {}),
        )
        for argv, env in cases:
            with self.subTest(argv=argv, env=env):
                out = io.StringIO()
                code = tick.main(argv, env=env, fleet=fleet, out=out)
                receipt = json.loads(out.getvalue())
                self.assertEqual((code, receipt["outcome"], receipt["launched"]), (2, "usage", False))
        self.assertEqual(fleet.calls, [])

    def test_unknown_route_and_missing_routing_refuse_before_any_fleet_call(self):
        fleet = self.fleet()
        code, receipt = self.run_tick(fleet, "--route", "nope")
        self.assertEqual((code, receipt["reason"]), (4, "unknown_route"))
        self.routing.unlink()
        code, receipt = self.run_tick(fleet)
        self.assertEqual((code, receipt["reason"]), (4, "no_routing_file"))
        self.assertEqual(fleet.calls, [])

    def test_a_model_override_needs_no_routing_file(self):
        self.routing.unlink()
        fleet = self.fleet()
        fleet.poll_script = [self.green_output()]
        code, receipt = self.run_tick(fleet, "--model", "vendor/exact-model")
        self.assertEqual(code, 0)
        self.assertEqual(fleet.submits[0]["model"], "vendor/exact-model")
        self.assertIsNone(receipt["route"])

    def test_timeout_budget_sets_the_fleet_window_and_the_poll_deadline(self):
        fleet = self.fleet()
        fleet.poll_script = [{"status": "InProgress"}]
        code, receipt = self.run_tick(fleet, env=self.env(OTTO_CONTROLLER_TIMEOUT_SECONDS="5400"))
        self.assertEqual((code, receipt["reason"]), (1, "deadline"))
        self.assertEqual(fleet.submits[0]["minutes"], 85)
        self.assertEqual(receipt["timeout_seconds"], 5400.0)
        self.assertGreaterEqual(sum(self.clock.slept), 5390)
        self.assertLessEqual(sum(self.clock.slept), 5400 + 5)

    def test_event_comment_ids_ride_in_the_prompt_and_the_receipt(self):
        fleet = self.fleet()
        fleet.poll_script = [self.green_output()]
        _, receipt = self.run_tick(fleet, "--event-comment-id", "42", "--event-comment-id", "41", "--deep")
        self.assertEqual(receipt["event_comment_ids"], [41, 42])
        prompt = fleet.submits[0]["prompt"]
        self.assertTrue(prompt.startswith(
            "Event wake: read & answer #174 comments 41, 42 first (reply_to each)."))
        self.assertIn("DEEP DIVE", prompt)

    def test_receipts_never_carry_secrets_or_control_characters(self):
        fleet = self.fleet()
        fleet.refuse = "Fleet busy ghp_abcdefghijklmnopqrstuvwxyz0123456789 \x1b[31m AKIAABCDEFGHIJKLMNOP"
        _, receipt = self.run_tick(fleet)
        text = json.dumps(receipt)
        self.assertNotIn("ghp_", text)
        self.assertNotIn("AKIA", text)
        self.assertNotIn("\\u001b", text)


# --------------------------------------------------------------------------- #
class SharedAllocatorTests(TickCase):
    """A scheduled launch resolves its model through the shared allocator.

    The real ``dev/model-routing.yaml`` and ``dev/model-allocation.yaml`` are copied
    into the throw-away directory, and one isolated ``$OTTO_ROUTING_STATE`` file is
    handed to both the allocator and the controller; nothing reads the operator's own
    state and the fake fleet is never called.
    """

    NEON = "gcp/google/gemini-4-neon"
    OPUS = "aws/us.anthropic.claude-opus-5-6"
    SET_AT = datetime(2026, 12, 30, 17, 14, tzinfo=timezone.utc)

    def setUp(self) -> None:
        super().setUp()
        for name in ("model-routing.yaml", "model-allocation.yaml"):
            shutil.copy(_REPO_ROOT / "dev" / name, self.tmp / name)
        self.state_file = self.tmp / "routing-state.json"
        self.offline_env = {"OTTO_ROUTING_STATE": str(self.state_file)}

    def scope(self) -> str:
        """The state scope the routing file owns: both paths read overrides from it."""
        from otto.runtime import allocation, routing
        return allocation.scope_key(routing.load_routing(path=self.routing))

    def allocator_model(self, moment: datetime) -> str:
        from otto.runtime import allocation
        decision = allocation.select_route(
            role="lead", target="ec2", routing_path=self.routing, env=self.offline_env,
            state_path=self.state_file, now=moment)
        return decision["binding"]["model"]

    def controller_model(self, fleet: FakeFleet, moment: datetime) -> str:
        out = io.StringIO()
        code = tick.main(self.args("--dry-run"), env=self.env(**self.offline_env), fleet=fleet,
                         sleep=self.clock.sleep, monotonic=self.clock.monotonic,
                         now=lambda: moment, out=out, log=self.logs.append)
        receipt = json.loads(out.getvalue())
        self.assertEqual((code, receipt["outcome"]), (0, "dry-run"), receipt)
        return receipt["model"]

    def test_a_workspace_override_steers_the_controller_and_expires_with_the_allocator(self):
        from otto.runtime import allocation
        fleet = self.fleet()

        before = self.SET_AT - timedelta(minutes=1)
        self.assertEqual(self.allocator_model(before), self.NEON)
        self.assertEqual(self.controller_model(fleet, before), self.NEON)

        allocation.set_override("lead", "opus", duration=timedelta(minutes=30),
                                reason="Lead override", scope=self.scope(), state_path=self.state_file,
                                env=self.offline_env, now=self.SET_AT)
        inside = self.SET_AT + timedelta(minutes=29)
        self.assertEqual(self.allocator_model(inside), self.OPUS)
        self.assertEqual(self.controller_model(fleet, inside), self.OPUS)

        after = self.SET_AT + timedelta(minutes=30)
        self.assertEqual(self.allocator_model(after), self.NEON)
        self.assertEqual(self.controller_model(fleet, after), self.NEON)

        self.assertEqual(fleet.calls, [], "the regression makes no fleet call")

    def test_an_explicit_model_pin_still_beats_an_active_override(self):
        from otto.runtime import allocation
        allocation.set_override("lead", "opus", duration=timedelta(minutes=30),
                                scope=self.scope(), state_path=self.state_file,
                                env=self.offline_env, now=self.SET_AT)
        out = io.StringIO()
        code = tick.main(self.args("--dry-run", "--model", "vendor/exact-model"),
                         env=self.env(**self.offline_env), fleet=self.fleet(),
                         sleep=self.clock.sleep, monotonic=self.clock.monotonic,
                         now=lambda: self.SET_AT + timedelta(minutes=1), out=out,
                         log=self.logs.append)
        receipt = json.loads(out.getvalue())
        self.assertEqual((code, receipt["model"], receipt["route"]), (0, "vendor/exact-model", None))


# --------------------------------------------------------------------------- #
@unittest.skipUnless(shutil.which("bash") and hasattr(os, "geteuid") and os.geteuid() != 0,
                     "needs bash and an unprivileged user")
class ShellTests(unittest.TestCase):
    """The shipped scripts, run for real against a throw-away HOME."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(self.home), "LANG": "C.UTF-8",
            "TICK_PRELUDE_SCRATCH_ROOT": str(self.scratch),
            "TICK_PRELUDE_MIN_FREE_KIB": "0",       # never prune the machine running the test
            "AWS_REGION": "us-east-1", "GIT_TERMINAL_PROMPT": "0",
            "AWS_EC2_METADATA_DISABLED": "true", "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
        }

    def prelude(self, bundle: Path = BUNDLE, **extra: str) -> subprocess.CompletedProcess:
        env = {**self.env, **extra}
        return subprocess.run(["bash", str(bundle / "tick-prelude.sh"), "repo", "otto"],
                              cwd=self.home, env=env, capture_output=True, text=True, timeout=120)

    def test_overlay_sha_flag_prints_the_wrapper_digest_and_installs_nothing(self):
        done = subprocess.run(["bash", str(BUNDLE / "gh-overlay.sh"), "--sha256"], env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout.strip(), r"^[0-9a-f]{64}$")
        self.assertFalse((self.home / ".local" / "bin" / "gh").exists())

    def test_overlay_refuses_a_global_git_config_this_user_does_not_own_outright(self):
        link = self.tmp / "elsewhere.gitconfig"
        link.write_text("[user]\n\tname = x\n")
        (self.home / ".gitconfig").symlink_to(link)
        done = subprocess.run(["bash", str(BUNDLE / "gh-overlay.sh")], env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 1)
        self.assertIn("nothing changed", done.stderr)
        self.assertFalse((self.home / ".local" / "bin" / "gh").exists())
        self.assertEqual(link.read_text(), "[user]\n\tname = x\n")

    def test_prelude_runs_clean_to_stdout_and_reads_its_state_back(self):
        done = self.prelude()
        # stdout is eval'd by the wake: nothing but env lines and the one readiness
        # marker (itself a `printf` the eval runs) may ever be written to it.
        self.assertEqual(stdout_lines(done), ["marker"])
        self.assertIn("tick-prelude: disk free=", done.stderr)
        match = re.search(r"tick-prelude: readback (.+)", done.stderr)
        self.assertIsNotNone(match, done.stderr)
        facts = dict(item.partition("=")[::2] for item in match.group(1).split())
        self.assertEqual(facts["prelude"], tick.TICK_PRELUDE_SHA256)
        self.assertEqual(facts["overlay"], _sha(BUNDLE / "gh-overlay.sh"))
        # The overlay really installed from the verified sibling: three identical wrappers.
        wrapper = facts["wrapper"]
        self.assertRegex(wrapper, r"^[0-9a-f]{64}$")
        for name, key in (("github-worker.py", "worker_py"), ("gh", "gh_wrapper"),
                          ("omp-git-credential", "credential_wrapper")):
            self.assertEqual(facts[key], wrapper, name)
            self.assertEqual(_sha(self.home / ".local" / "bin" / name), wrapper)
        self.assertEqual(facts["helper"], "omp-git-credential")

    def test_a_drifted_overlay_is_never_executed(self):
        work = self.tmp / "bundle"
        shutil.copytree(BUNDLE, work, ignore=shutil.ignore_patterns("__pycache__"))
        with (work / "gh-overlay.sh").open("a") as handle:
            handle.write("\ntouch \"$HOME/pwned\"\n")
        done = self.prelude(work)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertFalse((self.home / "pwned").exists())
        self.assertFalse((self.home / ".local" / "bin" / "gh").exists())
        self.assertIn("gh is not authenticated", done.stderr)

    def test_a_previously_working_wrapper_survives_a_failed_install(self):
        work = self.tmp / "bundle"
        shutil.copytree(BUNDLE, work, ignore=shutil.ignore_patterns("__pycache__"))
        (work / "gh-overlay.sh").write_text("#!/bin/sh\nexit 1\n")     # drifted: must not run
        bin_dir = self.home / ".local" / "bin"
        bin_dir.mkdir(parents=True)
        previous = "#!/bin/sh\n# omp-astrid-github previous working wrapper\nexit 0\n"
        for name in ("github-worker.py", "gh", "omp-git-credential"):
            (bin_dir / name).write_text(previous)
            (bin_dir / name).chmod(0o700)
        done = self.prelude(work)
        self.assertIn("kept the installed wrapper", done.stderr)
        for name in ("github-worker.py", "gh", "omp-git-credential"):
            self.assertEqual((bin_dir / name).read_text(), previous)

    def test_prelude_leaves_a_git_config_it_cannot_own_untouched(self):
        link = self.tmp / "foreign.gitconfig"
        link.write_text("[user]\n\tname = x\n")
        (self.home / ".gitconfig").symlink_to(link)
        done = self.prelude()
        self.assertEqual(done.returncode, 1)
        self.assertIn("is not owned by this user", done.stderr)
        self.assertEqual(link.read_text(), "[user]\n\tname = x\n")
        self.assertFalse((self.home / ".local" / "bin" / "gh").exists())

    def test_scratch_cleanup_never_touches_a_dirty_checkout(self):
        # Force the prune path: MIN_FREE far above any real disk.
        stale = self.scratch / "astrid-stale"
        (stale / "work").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(stale / "work")], check=True)
        (stale / "work" / "dirty.txt").write_text("unpushed work")
        old = 1_000_000_000
        os.utime(stale, (old, old))
        plain = self.scratch / "pytest-old"
        plain.mkdir()
        os.utime(plain, (old, old))
        done = self.prelude(TICK_PRELUDE_MIN_FREE_KIB=str(1 << 40))
        self.assertIn("pruned=yes", done.stderr)
        self.assertTrue((stale / "work" / "dirty.txt").exists(), "a checkout is never pruned")
        self.assertFalse(plain.exists(), "plain stale scratch is")
        self.assertTrue(self.scratch.exists(), "the scratch root itself is never removed")


FAKE_UV = r"""#!/bin/sh
echo "$@" >> "$FAKE_UV_LOG"
case "$1" in
--version)
    echo "uv 0.5.9" ;;
venv)
    for a; do d="$a"; done
    mkdir -p "$d/bin"
    cat > "$d/bin/python3" <<PY
#!/bin/sh
# The pinned interpreter this fixture builds: a real python for everything the gate
# runs, except the -m pip protocol, which goes to the same fake installer the uv
# path uses — so the gate's installed-check fallback is exercised offline too.
case "\$1 \$2 \$3" in
"-m pip install") shift 3; exec "$(command -v uv)" pip install --python "$d/bin/python3" "\$@" ;;
"-m pip --version" | "-m ensurepip") exit 0 ;;
esac
exec "$FAKE_PY" "\$@"
PY
    chmod 700 "$d/bin/python3" ;;
pip)
    [ -n "$FAKE_UV_FAIL" ] && { echo "simulated install failure" >&2; exit 1; }
    sleep "${FAKE_UV_SLEEP:-0}"
    for a; do spec="$a"; done
    prev=""
    for a; do [ "$prev" = --python ] && py="$a"; prev="$a"; done
    env="$(dirname "$(dirname "$py")")"
    dist="$env/lib/python3/site-packages/banodoco_otto-0.8.0.dist-info"
    mkdir -p "$dist"
    printf '{"url":"x","vcs_info":{"vcs":"git","commit_id":"%s"}}' "${spec##*@}" > "$dist/direct_url.json"
    cat > "$env/bin/otto" <<'OTTO'
#!/bin/sh
root=""
if [ "$1" = --root ]; then root="$2"; shift 2; fi
case "$1" in
    settings) [ "$2" = --help ] && exit 0; [ -n "$root" ] && grep -q 'workspace = "ok"' "$root/otto.toml" 2>/dev/null ;;
    pulse) [ -z "$FAKE_OTTO_NO_PULSE" ] ;;
    *) exit 0 ;;
esac
OTTO
    chmod +x "$env/bin/otto" ;;
esac
"""

#: What a stale `0.5.0` host holds: an `otto` with neither `settings` nor `pulse`.
STALE_OTTO = "#!/bin/sh\n[ \"$1\" = --version ] && echo 'otto 0.5.0' && exit 0\nexit 2\n"


@unittest.skipUnless(shutil.which("bash") and hasattr(os, "geteuid") and os.geteuid() != 0,
                     "needs bash and an unprivileged user")
class ToolReadinessShellTests(unittest.TestCase):
    """The gate converges, proves and reports the worker's Otto, against a fake installer."""

    PIN_A = "a" * 40
    PIN_B = "b" * 40

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.checkout = self.home / "otto"
        (self.checkout / "dev").mkdir(parents=True)
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        self.fake_bin = self.tmp / "fake-bin"
        self.fake_bin.mkdir()
        (self.fake_bin / "uv").write_text(FAKE_UV)
        (self.fake_bin / "uv").chmod(0o755)
        self.uv_log = self.tmp / "uv.log"
        self.store = self.tmp / "store"
        self.store.mkdir()
        # A host whose GitHub wrapper already works, with a drifted overlay that is
        # never run: the gate faults on nothing but the tooling under test, so a
        # `ready` verdict here is not withdrawn by an unrelated gate fault.
        self.bundle = self.tmp / "bundle"
        shutil.copytree(BUNDLE, self.bundle, ignore=shutil.ignore_patterns("__pycache__"))
        (self.bundle / "gh-overlay.sh").write_text("#!/bin/sh\nexit 1\n")
        self.gh = self.home / ".local" / "bin" / "gh"
        self.gh.parent.mkdir(parents=True)
        for name in ("github-worker.py", "gh", "omp-git-credential"):
            (self.gh.parent / name).write_text("#!/bin/sh\n# omp-astrid-github previous working wrapper\nexit 0\n")
            (self.gh.parent / name).chmod(0o700)
        self.env = {
            "PATH": f"{self.fake_bin}:{os.environ['PATH']}", "HOME": str(self.home), "LANG": "C.UTF-8",
            "TICK_PRELUDE_SCRATCH_ROOT": str(self.scratch), "TICK_PRELUDE_MIN_FREE_KIB": "0",
            "AWS_REGION": "us-east-1", "GIT_TERMINAL_PROMPT": "0",
            "AWS_EC2_METADATA_DISABLED": "true", "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "FAKE_UV_LOG": str(self.uv_log), "FAKE_PY": os.path.realpath(sys.executable),
            "OTTO_BOARD_SEND_STORE": str(self.store / "send.sqlite3"),
        }
        self.declare(self.PIN_A)

    def declare(self, pin: str, *, valid: bool = True) -> None:
        (self.checkout / "dev" / "otto.toml").write_text(
            ('workspace = "ok"\n' if valid else "") + f'[otto]\ncommit = "{pin}"\n')

    def prelude(self, **extra: str) -> subprocess.CompletedProcess:
        env = {**self.env, **extra}
        env = {key: value for key, value in env.items() if value is not None}
        return subprocess.run(["bash", str(self.bundle / "tick-prelude.sh"), "repo", "otto"],
                              cwd=self.home, env=env, capture_output=True, text=True, timeout=120)

    @staticmethod
    def readiness(done: subprocess.CompletedProcess) -> dict:
        found = re.findall(r"tick-prelude: TOOL_READINESS_JSON (\{.*\})", evaluated(done))
        assert found, done.stdout
        # The same bytes never travel on stderr, which the fleet does not return.
        assert "TOOL_READINESS_JSON" not in done.stderr, done.stderr
        return json.loads(found[-1])

    @property
    def base(self) -> Path:
        return Path(str(self.checkout) + ".env")

    def installs(self) -> int:
        lines = self.uv_log.read_text().splitlines() if self.uv_log.exists() else []
        return sum(1 for line in lines if line.startswith("pip "))

    def test_a_converged_host_reports_ready_bound_to_the_pin_and_the_active_link(self):
        done = self.prelude()
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"], ready["sender_ready"]), ("ready", None, True))
        self.assertEqual((ready["declared_pin"], ready["observed_pin"]), (self.PIN_A, self.PIN_A))
        self.assertEqual(ready["workspace_root"], str(self.checkout / "dev"))
        active = self.base / "otto-active"
        self.assertTrue(active.is_symlink())
        self.assertEqual(ready["executable"], str(active / "bin" / "otto"))
        self.assertIn(f"export PATH={active}/bin", done.stdout)
        self.assertTrue(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", ready["checked_at"]))
        # A settled host re-proves the pin without installing again.
        self.assertEqual(self.readiness(self.prelude())["status"], "ready")
        self.assertEqual(self.installs(), 1)

    def test_a_stale_fallback_is_refused_and_flagged_never_put_on_path(self):
        stale = self.base / "otto-pinned" / "bin"
        stale.mkdir(parents=True)
        (stale / "otto").write_text(STALE_OTTO)
        (stale / "otto").chmod(0o755)
        done = self.prelude(FAKE_UV_FAIL="1")
        ready = self.readiness(done)
        self.assertEqual(ready["status"], "failed")
        self.assertIsNone(ready["observed_pin"])
        self.assertEqual(ready["executable"], str(stale / "otto"))
        self.assertIn("PIN_DRIFT,INSTALL_FAILED", ready["fault"])
        self.assertIn("SETTINGS_UNAVAILABLE", ready["fault"])
        self.assertIn("PULSE_UNAVAILABLE", ready["fault"])
        self.assertNotIn(f"export PATH={stale}", done.stdout)
        self.assertNotIn("export PATH", done.stdout)
        self.assertEqual(done.returncode, 1)
        self.assertIn("TOOL-FAULT", done.stderr)
        self.assertFalse((self.base / "otto-active").exists())

    def test_a_wrong_workspace_root_is_refused_and_never_activated(self):
        self.declare(self.PIN_A, valid=False)
        done = self.prelude()
        ready = self.readiness(done)
        self.assertEqual(ready["status"], "failed")
        self.assertEqual(ready["fault"], "PIN_DRIFT,WORKSPACE_REJECTED,OTTO_MISSING")
        self.assertEqual(ready["workspace_root"], str(self.checkout / "dev"))
        self.assertFalse((self.base / "otto-active").exists())
        self.assertNotIn("export PATH", done.stdout)
        built = [entry for entry in (self.base / "otto-pins").iterdir() if entry.is_dir()]
        self.assertEqual(built, [], "a rejected build is deleted, not left behind")

    def test_a_failed_install_leaves_the_prior_working_environment_intact(self):
        self.assertEqual(self.readiness(self.prelude())["status"], "ready")
        prior = (self.base / "otto-active").resolve()
        self.declare(self.PIN_B)
        done = self.prelude(FAKE_UV_FAIL="1")
        ready = self.readiness(done)
        self.assertEqual(ready["status"], "failed")
        self.assertEqual(ready["fault"], "PIN_DRIFT,INSTALL_FAILED")
        self.assertEqual((ready["declared_pin"], ready["observed_pin"]), (self.PIN_B, self.PIN_A))
        self.assertEqual((self.base / "otto-active").resolve(), prior)
        self.assertTrue((prior / "bin" / "otto").exists())
        self.assertEqual([entry.resolve() for entry in (self.base / "otto-pins").iterdir() if entry.is_dir()], [prior])
        # The previous environment still works, so it stays usable — flagged, never silent.
        self.assertIn(f"export PATH={self.base}/otto-active/bin", done.stdout)
        self.assertIn("which is NOT the pin", done.stderr)

    def test_a_second_wake_after_recovery_reports_ready_and_keeps_the_previous_env(self):
        self.prelude()
        first = (self.base / "otto-active").resolve()
        self.declare(self.PIN_B)
        self.assertEqual(self.readiness(self.prelude(FAKE_UV_FAIL="1"))["status"], "failed")
        done = self.prelude()
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["observed_pin"]), ("ready", self.PIN_B))
        self.assertNotEqual((self.base / "otto-active").resolve(), first)
        self.assertEqual((self.base / "otto-prev").resolve(), first)
        self.assertTrue((first / "bin" / "otto").exists())

    def test_concurrent_wakes_serialize_on_the_per_pin_lock_and_install_once(self):
        env = {**self.env, "FAKE_UV_SLEEP": "2"}
        procs = [subprocess.Popen(["bash", str(self.bundle / "tick-prelude.sh"), "repo", "otto"],
                                  cwd=self.home, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) for _ in range(2)]
        results = [proc.communicate(timeout=120) for proc in procs]
        for stdout, stderr in results:
            found = json.loads(re.findall(r"TOOL_READINESS_JSON (\{.*\})", stdout)[-1])
            # Both converged on the one pin. The two wakes also race for `~/.gitconfig`,
            # and the loser's FAULT withdraws its ready verdict (never its pins).
            self.assertEqual((found["declared_pin"], found["observed_pin"]),
                             (self.PIN_A, self.PIN_A), stderr)
            self.assertIn(found["fault"], (None, "PRELUDE_FAULT"), stderr)
        self.assertEqual(self.installs(), 1)
        built = [entry for entry in (self.base / "otto-pins").iterdir() if entry.is_dir()]
        self.assertEqual(len(built), 1)

    def test_a_fault_anywhere_in_the_gate_withdraws_a_ready_verdict_and_it_survives_the_transport(self):
        clean = self.prelude()
        self.assertEqual(self.readiness(clean)["status"], "ready")
        self.assertEqual(clean.returncode, 0, clean.stderr)
        # The same converged host, but the GitHub wrapper is gone: the gate FAULTs
        # *after* tooling proved ready, and a ready marker must not outlive that.
        for name in ("github-worker.py", "gh", "omp-git-credential"):
            (self.gh.parent / name).unlink()
        done = self.prelude()
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAULT gh is not authenticated", done.stderr)
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"]), ("failed", "PRELUDE_FAULT"))
        self.assertEqual((ready["declared_pin"], ready["observed_pin"]), (self.PIN_A, self.PIN_A))
        # ...and what the controller parses from the stream the fleet returns is a
        # fault, whatever the job's own exit code was.
        parsed = tick.parse_tool_readiness(evaluated(done), host=HOST, slot=SLOT,
                                           now=datetime.now(timezone.utc))
        self.assertEqual((parsed["status"], parsed["fault"]), ("failed", "PRELUDE_FAULT"))
        self.assertFalse(tick.tool_ready(parsed))

    def test_the_gate_writes_the_same_marker_to_the_artifact_directory_the_fleet_returns(self):
        out = self.tmp / "omp-out"
        out.mkdir()
        done = self.prelude(OMP_OUT=str(out))
        written = json.loads((out / "tool-readiness.json").read_text())
        self.assertEqual(written, self.readiness(done))
        self.assertFalse((out / "tool-readiness.json.tmp").exists())
        # With 20 KB of agent output after Step 0 the fleet's last 6,000 bytes hold none
        # of the stdout marker, and the controller still proves the verdict from the file.
        stdout = (evaluated(done) + "agent chatter\n" * 1400)[-6000:]
        self.assertEqual(tick.parse_tool_readiness(stdout, host=HOST, slot=SLOT,
                                                   now=datetime.now(timezone.utc))["fault"],
                         "TOOL_READINESS_ABSENT")
        fleet = mock.Mock(outputs=lambda job: {"files": [{
            "name": "tool-readiness.json", "size": (out / "tool-readiness.json").stat().st_size,
            "url": "https://bucket.s3.amazonaws.com/x"}]})
        with mock.patch.object(tick, "fetch_artifact", lambda url: (out / "tool-readiness.json").read_text()):
            line = tick.readiness_artifact(fleet, "j" * 32)
        parsed = tick.parse_tool_readiness(line, host=HOST, slot=SLOT, now=datetime.now(timezone.utc))
        self.assertEqual((parsed["status"], parsed["fault"]), (written["status"], written["fault"]))
        self.assertEqual(parsed["status"], "ready")
        # No artifact directory: the stdout marker is untouched and nothing breaks.
        self.assertEqual(self.readiness(self.prelude())["status"], "ready")

    def test_a_marker_on_stderr_alone_is_not_evidence_the_fleet_would_ever_return(self):
        done = self.prelude()
        carried = f"tick-prelude: TOOL_READINESS_JSON {json.dumps(self.readiness(done))}"
        parsed = tick.parse_tool_readiness(done.stderr, host=HOST, slot=SLOT,
                                           now=datetime.now(timezone.utc))
        self.assertNotIn(carried, done.stderr)
        self.assertEqual((parsed["status"], parsed["fault"]), ("unknown", "TOOL_READINESS_ABSENT"))
        self.assertEqual(tick.parse_tool_readiness(evaluated(done), host=HOST, slot=SLOT,
                                                   now=datetime.now(timezone.utc))["status"], "ready")

    def test_a_missing_board_send_store_is_a_sender_fault_not_a_crash(self):
        done = self.prelude(OTTO_BOARD_SEND_STORE=None)
        ready = self.readiness(done)
        self.assertEqual(ready["status"], "failed")
        self.assertIs(ready["sender_ready"], False)
        self.assertEqual(ready["fault"], "OTTO_BOARD_SEND_STORE_MISSING")
        self.assertEqual((ready["declared_pin"], ready["observed_pin"]), (self.PIN_A, self.PIN_A))
        # The environment itself is fine, so fallback reporting keeps its otto.
        self.assertIn("export PATH", done.stdout)
        self.assertEqual(done.returncode, 1)
        unwritable = self.prelude(OTTO_BOARD_SEND_STORE=str(self.tmp / "nope" / "send.sqlite3"))
        self.assertEqual(self.readiness(unwritable)["fault"], "SEND_STORE_UNWRITABLE")
        relative = self.prelude(OTTO_BOARD_SEND_STORE="send.sqlite3")
        self.assertEqual(self.readiness(relative)["fault"], "SEND_STORE_NOT_ABSOLUTE")

    def enrol(self, name: str, *, session: str = "i-0abc", store: Path | None = None,
              mode: int = 0o600, journal: bool = True) -> Path:
        """A host sender profile for assignment `name`, bound to a real journal."""
        store = store or self.store / "journal.sqlite3"
        if journal and not store.exists():
            with contextlib.closing(sqlite3.connect(store)) as db:
                db.execute("CREATE TABLE sends (operation_id, binding, state, attempt_id,"
                           " confirmation, evidence)")
                db.commit()
        folder = self.home / ".config" / "otto" / "board-senders"
        folder.mkdir(parents=True, exist_ok=True)
        for parent in (folder, folder.parent, folder.parent.parent):
            parent.chmod(0o700)
        profile = folder / f"{name}.toml"
        profile.write_text(f'version = 1\nsession = "{session}"\nrepo = "banodoco/otto"\n'
                           f'poster = "otto-bot[bot]"\nstore = "{store}"\n')
        profile.chmod(mode)
        return profile

    def sender_env(self, assignment: str = "otto-lead", **extra: str) -> dict:
        instance = self.tmp / "instance-id"
        instance.write_text("i-0abc\n")
        return {"OTTO_BOARD_SEND_STORE": None, "OTTO_LANE_ROLE": assignment,
                "TICK_PRELUDE_INSTANCE_ID_FILE": str(instance), **extra}

    def test_a_stray_other_assignment_profile_no_longer_passes_the_sender_preflight(self):
        self.enrol("other-assignment")
        done = self.prelude(**self.sender_env("otto-lead"))
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"]), ("failed", "SENDER_PROFILE_MISSING"))
        self.assertIs(ready["sender_ready"], False)
        self.assertEqual(done.returncode, 1)
        refusal = json.loads(re.search(r"PRELAUNCH_REFUSAL (\{.*\})", done.stderr).group(1))
        self.assertEqual((refusal["kind"], refusal["binding"], refusal["reason"]),
                         ("board_sender", "otto-lead", "SENDER_PROFILE_MISSING"))
        self.assertTrue(refusal["host"])

    def test_the_exact_matching_profile_passes_the_sender_preflight_cleanly(self):
        self.enrol("other-assignment")
        self.enrol("otto-lead")
        done = self.prelude(**self.sender_env("otto-lead"))
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"], ready["sender_ready"]), ("ready", None, True))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("PRELAUNCH_REFUSAL", done.stderr)

    def test_pulse_reviews_binding_resolves_host_profile_for_generic_role_or_lane_owner_alias(self):
        (self.checkout / "dev" / "pulse-reviews.toml").write_text(
            '[bindings.fleet-orchestrator]\n'
            'role = "orchestrator"\n'
            'scope = "lane:fleet-operations"\n'
            'session = "i-0abc"\n'
        )
        self.enrol("other-assignment")
        self.enrol("fleet-orchestrator")
        for token in ("orchestrator", "fleet-operations-orchestrator"):
            with self.subTest(token=token):
                done = self.prelude(**self.sender_env(token))
                ready = self.readiness(done)
                self.assertEqual((ready["status"], ready["fault"], ready["sender_ready"]),
                                 ("ready", None, True))
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertNotIn("PRELAUNCH_REFUSAL", done.stderr)
        # An unrelated assignment still fails closed even with pulse-reviews.toml present.
        denied = self.prelude(**self.sender_env("lead"))
        self.assertEqual(self.readiness(denied)["fault"], "SENDER_PROFILE_MISSING")
        self.assertEqual(denied.returncode, 1)

    def test_a_profile_that_is_unsafe_foreign_or_without_its_journal_is_refused_at_second_zero(self):
        cases = {
            "SENDER_PROFILE_UNSAFE": lambda: self.enrol("otto-lead", mode=0o640),
            "SENDER_PROFILE_WRONG_HOST": lambda: self.enrol("otto-lead", session="i-0other"),
            "SENDER_STORE_UNAVAILABLE": lambda: self.enrol("otto-lead", journal=False,
                                                           store=self.store / "absent.sqlite3"),
        }
        for reason, enrol in cases.items():
            with self.subTest(reason=reason):
                enrol()
                done = self.prelude(**self.sender_env("otto-lead"))
                self.assertEqual(self.readiness(done)["fault"], reason)
                self.assertEqual(done.returncode, 1)
                self.assertIn(f'"reason":"{reason}"', done.stderr)

    def test_a_profile_bound_to_a_different_actor_session_is_refused(self):
        self.enrol("otto-lead", session="actor-session-1")
        done = self.prelude(**self.sender_env("otto-lead", OTTO_BOARD_SESSION="actor-session-2"))
        self.assertEqual(self.readiness(done)["fault"], "SENDER_PROFILE_SESSION_MISMATCH")
        ok = self.prelude(**self.sender_env("otto-lead", OTTO_BOARD_SESSION="actor-session-1"))
        self.assertEqual(self.readiness(ok)["sender_ready"], True)

    def test_an_environment_store_still_serves_an_assignment_with_no_profile(self):
        done = self.prelude(**self.sender_env("otto-lead",
                                              OTTO_BOARD_SEND_STORE=str(self.store / "send.sqlite3")))
        self.assertEqual(self.readiness(done)["sender_ready"], True)
        self.assertNotIn("PRELAUNCH_REFUSAL", done.stderr)

    def test_a_host_that_writes_no_board_is_not_held_to_a_sender_profile(self):
        done = self.prelude(**self.sender_env("otto-lead", TICK_PRELUDE_BOARD_WRITES="0"))
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["sender_ready"]), ("ready", None))
        self.assertNotIn("PRELAUNCH_REFUSAL", done.stderr)

    def test_no_workspace_root_is_unknown_and_never_ready(self):
        shutil.rmtree(self.checkout)
        done = self.prelude()
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"]), ("unknown", "NO_WORKSPACE_ROOT"))
        self.assertEqual(stdout_lines(done), ["marker"])


# --------------------------------------------------------------------------- #
# `repo` mode moves its own checkout onto the pin before it converges and probes.
# A `banodoco/otto` push carries ``[otto].commit`` and the ``dev/`` workspace files
# in the *same* commit, so a host that is merely *behind* resolves the new pin,
# installs it, and is then judged against the old workspace still on its disk: the
# gate reports ``PIN_DRIFT,WORKSPACE_REJECTED`` for a host that is only one commit
# back. Proved over a real bare origin and a real clone of it, with the same fake
# installer the gate tests above use.
# --------------------------------------------------------------------------- #
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
           "GIT_AUTHOR_NAME": "otto test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
           "GIT_COMMITTER_NAME": "otto test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}


def git_do(*args: str) -> None:
    """`git <args>` as the test author: a fixed identity, no user or system config."""
    subprocess.run(["git", *args], env=GIT_ENV, capture_output=True, text=True,
                   check=True, timeout=60)


def git_run(repo: Path, *args: str) -> str:
    """`git -C <repo> <args>`, stdout stripped."""
    done = subprocess.run(["git", "-C", str(repo), *args], env=GIT_ENV, capture_output=True,
                          text=True, check=True, timeout=60)
    return done.stdout.strip()


@unittest.skipUnless(shutil.which("bash") and shutil.which("git") and hasattr(os, "geteuid")
                     and os.geteuid() != 0, "needs bash, git and an unprivileged user")
class RepoModeFastForwardShellTests(unittest.TestCase):
    """The gate fast-forwards a clean `main` checkout onto the pin, and moves nothing else."""

    PIN_A = "a" * 40
    PIN_B = "b" * 40

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        self.fake_bin = self.tmp / "fake-bin"
        self.fake_bin.mkdir()
        (self.fake_bin / "uv").write_text(FAKE_UV)
        (self.fake_bin / "uv").chmod(0o755)
        self.uv_log = self.tmp / "uv.log"
        self.store = self.tmp / "store"
        self.store.mkdir()
        # A host whose GitHub wrapper already works, over a bundle whose overlay is
        # never run: the gate faults on nothing but the checkout under test.
        self.bundle = self.tmp / "bundle"
        shutil.copytree(BUNDLE, self.bundle, ignore=shutil.ignore_patterns("__pycache__"))
        (self.bundle / "gh-overlay.sh").write_text("#!/bin/sh\nexit 1\n")
        self.gh = self.home / ".local" / "bin" / "gh"
        self.gh.parent.mkdir(parents=True)
        for name in ("github-worker.py", "gh", "omp-git-credential"):
            (self.gh.parent / name).write_text("#!/bin/sh\n# omp-astrid-github previous working wrapper\nexit 0\n")
            (self.gh.parent / name).chmod(0o700)
        self.env = {
            "PATH": f"{self.fake_bin}:{os.environ['PATH']}", "HOME": str(self.home), "LANG": "C.UTF-8",
            "TICK_PRELUDE_SCRATCH_ROOT": str(self.scratch), "TICK_PRELUDE_MIN_FREE_KIB": "0",
            "AWS_REGION": "us-east-1", "GIT_TERMINAL_PROMPT": "0",
            "AWS_EC2_METADATA_DISABLED": "true", "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "FAKE_UV_LOG": str(self.uv_log), "FAKE_PY": os.path.realpath(sys.executable),
            "OTTO_BOARD_SEND_STORE": str(self.store / "send.sqlite3"),
        }
        # An `otto`-shaped origin: `dev/otto.toml` is the workspace's own pin file, and
        # the `workspace = "ok"` line is what the *new* otto accepts and the old
        # workspace does not — the fixture's model of the gate's own `settings` probe.
        self.origin = self.tmp / "origin.git"
        git_do("init", "--quiet", "--bare", "--initial-branch", "main", str(self.origin))
        self.seed = self.tmp / "seed"
        git_do("clone", "--quiet", str(self.origin), str(self.seed))
        self.write_workspace(self.seed, self.PIN_A, accepted=False)
        git_run(self.seed, "add", "-A")
        git_run(self.seed, "commit", "--quiet", "-m", "otto: pin A")
        git_run(self.seed, "push", "--quiet", "origin", "main")
        # The host's own checkout, one commit behind the origin it will be judged against.
        self.checkout = self.home / "otto"
        git_do("clone", "--quiet", str(self.origin), str(self.checkout))
        self.behind = git_run(self.checkout, "rev-parse", "HEAD")
        # The push that moves the pin and the workspace files together.
        self.write_workspace(self.seed, self.PIN_B, accepted=True)
        git_run(self.seed, "add", "-A")
        git_run(self.seed, "commit", "--quiet", "-m", "otto: pin B")
        git_run(self.seed, "push", "--quiet", "origin", "main")
        self.ahead = git_run(self.seed, "rev-parse", "HEAD")
        self.assertNotEqual(self.behind, self.ahead)

    @staticmethod
    def write_workspace(repo: Path, pin: str, *, accepted: bool) -> None:
        """One `dev/` workspace state, whose pin file names ``pin``."""
        (repo / "dev" / "agent").mkdir(parents=True, exist_ok=True)
        (repo / "dev" / "otto.toml").write_text(
            ('workspace = "ok"\n' if accepted else "") + f'[otto]\ncommit = "{pin}"\n')
        (repo / "dev" / "agent" / "start.md").write_text(f"the workspace of pin {pin}\n")

    def prelude(self, **extra: str) -> subprocess.CompletedProcess:
        env = {**self.env, **extra}
        env = {key: value for key, value in env.items() if value is not None}
        return subprocess.run(["bash", str(self.bundle / "tick-prelude.sh"), "repo", "otto"],
                              cwd=self.home, env=env, capture_output=True, text=True, timeout=120)

    @staticmethod
    def readiness(done: subprocess.CompletedProcess) -> dict:
        found = re.findall(r"tick-prelude: TOOL_READINESS_JSON (\{.*\})", evaluated(done))
        assert found, done.stdout
        return json.loads(found[-1])

    def installs(self) -> int:
        lines = self.uv_log.read_text().splitlines() if self.uv_log.exists() else []
        return sum(1 for line in lines if line.startswith("pip "))

    def test_a_clean_main_checkout_behind_origin_is_fast_forwarded_onto_the_pin(self):
        done = self.prelude()
        # It really moved, and it moved onto the commit `origin/main` declares.
        self.assertIn(f"fast-forwarded {self.checkout} to origin/main", done.stderr)
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), self.ahead)
        self.assertEqual(git_run(self.checkout, "symbolic-ref", "--short", "HEAD"), "main")
        # The workspace files came with the pin, so the probe judges what origin/main carries.
        self.assertIn('workspace = "ok"', (self.checkout / "dev" / "otto.toml").read_text())
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"]), ("ready", None), done.stderr)
        self.assertEqual((ready["declared_pin"], ready["observed_pin"]), (self.PIN_B, self.PIN_B))
        self.assertEqual(ready["workspace_root"], str(self.checkout / "dev"))
        for code in ("PIN_DRIFT", "WORKSPACE_REJECTED"):
            self.assertNotIn(code, done.stdout + done.stderr)
        self.assertEqual(done.returncode, 0, done.stderr)
        # A settled host is already at the pin: the next wake moves nothing, installs nothing.
        again = self.prelude()
        self.assertIn(f"{self.checkout} is already at origin/main", again.stderr)
        self.assertNotIn("fast-forwarded", again.stderr)
        self.assertEqual(self.readiness(again)["status"], "ready")
        self.assertEqual(self.installs(), 1)

    def test_a_dirty_checkout_is_left_as_it_is_and_its_work_survives(self):
        # The fast-forward must never be bought with a host's uncommitted work.
        (self.checkout / "dev" / "agent" / "start.md").write_text("wip the worker must keep\n")
        done = self.prelude()
        self.assertIn(f"left {self.checkout} as it is", done.stderr)
        self.assertNotIn("fast-forwarded", done.stderr)
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), self.behind)
        self.assertEqual((self.checkout / "dev" / "agent" / "start.md").read_text(),
                         "wip the worker must keep\n")
        # ...and the stale workspace it kept is exactly what the probe rejects, which is
        # the fleet's `PIN_DRIFT,WORKSPACE_REJECTED` — here because nothing was moved.
        fault = self.readiness(done)["fault"]
        self.assertIn("PIN_DRIFT", fault)
        self.assertIn("WORKSPACE_REJECTED", fault)
        self.assertEqual(done.returncode, 1)

    def test_a_checkout_on_another_branch_is_left_as_it_is(self):
        # A checkout on any branch but `main` — a wake's own feature branch — is never moved.
        git_run(self.checkout, "checkout", "--quiet", "-b", "wip")
        done = self.prelude()
        self.assertIn(f"left {self.checkout} as it is (it is on wip, not main)", done.stderr)
        self.assertNotIn("fast-forwarded", done.stderr)
        self.assertEqual(git_run(self.checkout, "symbolic-ref", "--short", "HEAD"), "wip")
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), self.behind)
        self.assertEqual(git_run(self.checkout, "rev-parse", "main"), self.behind,
                         "and the branch it is not on is untouched too")
        self.assertEqual(self.readiness(done)["status"], "failed")
        self.assertEqual(done.returncode, 1)


# --------------------------------------------------------------------------- #
# `astrid` mode's shared checkout, parked on the residue of a merged records PR.
# The fleet opens its own records PRs from `$HOME/astrid/astrid-dev`, so the next
# wake often finds that checkout clean and still checked out on `records/<...>` —
# and `pull --ff-only origin main` then acts on *that* branch, so a branch whose
# commits `origin/main` already contains is reported as a stale checkout
# (`CHECKOUT_STALE` / `WORKSPACE_REJECTED`, `peteromallet/2nd-Renaissance-Man#22`).
# Proved over a real bare origin and a real clone of it, with the gate's own
# `astrid_checkout` step, against the pinned interpreter it already holds.
# --------------------------------------------------------------------------- #
#: The pinned interpreter's `otto`, as the gate's own probe runs it: `settings
#: --help` always answers, and `--root <workspace> settings` accepts exactly the
#: workspace `origin/main` carries — the fixture's model of `WORKSPACE_REJECTED`.
FAKE_ASTRID_OTTO = r"""#!/bin/sh
root=""
if [ "$1" = --root ]; then root="$2"; shift 2; fi
case "$1" in
    settings) [ "$2" = --help ] && exit 0
              [ -n "$root" ] && grep -q 'workspace = "ok"' "$root/otto.toml" 2>/dev/null ;;
    *) exit 0 ;;
esac
"""


@unittest.skipUnless(shutil.which("bash") and shutil.which("git") and hasattr(os, "geteuid")
                     and os.geteuid() != 0, "needs bash, git and an unprivileged user")
class AstridCheckoutShellTests(unittest.TestCase):
    """A merged records branch is recovered; a dirty or unmerged one is never forced."""

    PIN_A = "a" * 40
    PIN_B = "b" * 40
    BRANCH = "records/149-mod5b-agent-hosted-proof"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        self.store = self.tmp / "store"
        self.store.mkdir()
        # A host whose GitHub wrapper already works, over a bundle whose overlay is
        # never run: the gate faults on nothing but the checkout under test.
        self.bundle = self.tmp / "bundle"
        shutil.copytree(BUNDLE, self.bundle, ignore=shutil.ignore_patterns("__pycache__"))
        (self.bundle / "gh-overlay.sh").write_text("#!/bin/sh\nexit 1\n")
        wrapper = self.home / ".local" / "bin"
        wrapper.mkdir(parents=True)
        for name in ("github-worker.py", "gh", "omp-git-credential"):
            (wrapper / name).write_text("#!/bin/sh\n# omp-astrid-github previous working wrapper\nexit 0\n")
            (wrapper / name).chmod(0o700)
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(self.home), "LANG": "C.UTF-8",
            "TICK_PRELUDE_SCRATCH_ROOT": str(self.scratch), "TICK_PRELUDE_MIN_FREE_KIB": "0",
            "AWS_REGION": "us-east-1", "GIT_TERMINAL_PROMPT": "0",
            "AWS_EC2_METADATA_DISABLED": "true", "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "OTTO_BOARD_SEND_STORE": str(self.store / "send.sqlite3"),
        }
        # An astrid-dev-shaped origin: `otto.toml` **at the root** is astrid's own pin
        # file, and `workspace = "ok"` is what the new otto accepts and the old
        # workspace does not — the fixture's model of the gate's own `settings` probe.
        self.origin = self.tmp / "astrid-dev.git"
        git_do("init", "--quiet", "--bare", "--initial-branch", "main", str(self.origin))
        self.seed = self.tmp / "seed"
        git_do("clone", "--quiet", str(self.origin), str(self.seed))
        self.write_pin(self.seed, self.PIN_A, accepted=False)
        (self.seed / "README.md").write_text("banodoco/astrid-dev\n")
        git_run(self.seed, "add", "-A")
        git_run(self.seed, "commit", "--quiet", "-m", "astrid-dev: pin A")
        git_run(self.seed, "push", "--quiet", "origin", "main")
        # The host's shared checkout, one commit behind the origin it will be judged by.
        self.checkout = self.home / "astrid" / "astrid-dev"
        git_do("clone", "--quiet", str(self.origin), str(self.checkout))
        self.behind = git_run(self.checkout, "rev-parse", "HEAD")
        # The push that moves the pin and the workspace files together.
        self.write_pin(self.seed, self.PIN_B, accepted=True)
        git_run(self.seed, "add", "-A")
        git_run(self.seed, "commit", "--quiet", "-m", "astrid-dev: pin B")
        git_run(self.seed, "push", "--quiet", "origin", "main")
        self.ahead = git_run(self.seed, "rev-parse", "HEAD")
        self.assertNotEqual(self.behind, self.ahead)
        self.install_pin(self.PIN_B)

    @staticmethod
    def write_pin(repo: Path, pin: str, *, accepted: bool) -> None:
        """One `otto.toml` pin state, whose workspace the new otto accepts or not."""
        (repo / "otto.toml").write_text(
            ('workspace = "ok"\n' if accepted else "") + f'[otto]\ncommit = "{pin}"\n')

    def install_pin(self, pin: str) -> None:
        """The shared interpreter, already holding ``pin``: this run installs nothing."""
        dist = (self.home / "astrid" / "astrid-dev.env" / "otto-pinned" / "lib" / "python3"
                / "site-packages" / "banodoco_otto-0.8.0.dist-info")
        dist.mkdir(parents=True)
        (dist / "direct_url.json").write_text(
            json.dumps({"url": "x", "vcs_info": {"vcs": "git", "commit_id": pin}}))
        otto = self.home / "astrid" / "astrid-dev.env" / "otto-pinned" / "bin" / "otto"
        otto.parent.mkdir(parents=True, exist_ok=True)
        otto.write_text(FAKE_ASTRID_OTTO)
        otto.chmod(0o700)

    def prelude(self, **extra: str) -> subprocess.CompletedProcess:
        env = {**self.env, **extra}
        env = {key: value for key, value in env.items() if value is not None}
        return subprocess.run(["bash", str(self.bundle / "tick-prelude.sh"), "astrid"],
                              cwd=self.home, env=env, capture_output=True, text=True, timeout=120)

    @staticmethod
    def readiness(done: subprocess.CompletedProcess) -> dict:
        found = re.findall(r"tick-prelude: TOOL_READINESS_JSON (\{.*\})", evaluated(done))
        assert found, done.stdout
        return json.loads(found[-1])

    def otto_checkout(self) -> tuple[Path, str, str]:
        """A clean Otto checkout of ``main`` one commit behind its origin: ``(path, behind, ahead)``."""
        origin = self.tmp / "otto.git"
        git_do("init", "--quiet", "--bare", "--initial-branch", "main", str(origin))
        seed = self.tmp / "otto-seed"
        git_do("clone", "--quiet", str(origin), str(seed))
        (seed / "dev").mkdir()
        (seed / "dev" / "otto.toml").write_text("[otto]\n")
        git_run(seed, "add", "-A")
        git_run(seed, "commit", "--quiet", "-m", "otto: skills v1")
        git_run(seed, "push", "--quiet", "origin", "main")
        checkout = self.tmp / "otto-checkout"
        git_do("clone", "--quiet", str(origin), str(checkout))
        behind = git_run(checkout, "rev-parse", "HEAD")
        (seed / "dev" / "skill.txt").write_text("a newer skill\n")
        git_run(seed, "add", "-A")
        git_run(seed, "commit", "--quiet", "-m", "otto: skills v2")
        git_run(seed, "push", "--quiet", "origin", "main")
        return checkout, behind, git_run(seed, "rev-parse", "HEAD")

    def skills_wake(self, checkout: Path) -> tuple[subprocess.CompletedProcess, dict]:
        omp_job = self.home / ".local" / "bin" / "omp-job"
        omp_job.write_bytes(b"#!/bin/sh\necho the reviewed job runner\n")
        done = self.prelude(TICK_PRELUDE_OTTO_ROOT=str(checkout),
                            TICK_PRELUDE_SKILLS_DEST=str(self.home / "skills"),
                            TICK_PRELUDE_SKILLS_STATE=str(self.home / "skills-state"))
        return done, self.readiness(done)

    def test_an_astrid_wake_moves_the_otto_checkout_before_building_its_skills_and_reports_both_digests(self):
        checkout, behind, ahead = self.otto_checkout()
        self.assertEqual(git_run(checkout, "rev-parse", "HEAD"), behind)
        done, ready = self.skills_wake(checkout)
        self.assertEqual(git_run(checkout, "rev-parse", "HEAD"), ahead)
        self.assertEqual((self.home / "skills-state" / "otto-skills.sha").read_text().strip(), ahead)
        self.assertEqual(ready["otto_skills_revision"], ahead)
        self.assertEqual(ready["omp_job_sha256"],
                         hashlib.sha256((self.home / ".local" / "bin" / "omp-job").read_bytes()).hexdigest())

    def test_a_dirty_otto_checkout_keeps_its_work_and_the_record_names_the_revision_it_really_built(self):
        checkout, behind, ahead = self.otto_checkout()
        (checkout / "dev" / "otto.toml").write_text("[otto]\n# wip\n")
        done, ready = self.skills_wake(checkout)
        self.assertEqual(git_run(checkout, "rev-parse", "HEAD"), behind)
        self.assertIn("# wip", (checkout / "dev" / "otto.toml").read_text())
        self.assertEqual(ready["otto_skills_revision"], behind)

    def park_on_records_branch(self) -> None:
        git_run(self.checkout, "checkout", "--quiet", "-b", self.BRANCH)

    def test_a_clean_checkout_parked_on_a_merged_records_branch_returns_to_main(self):
        self.park_on_records_branch()
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), self.behind)
        done = self.prelude()
        # The residue is named, the checkout ends up on `main` at the commit
        # `origin/main` declares, and the pin it runs is the one that commit declares.
        self.assertIn(f"moved {self.checkout} from {self.BRANCH} "
                      "(already in origin/main) back to main", done.stderr)
        self.assertEqual(git_run(self.checkout, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), self.ahead)
        self.assertIn('workspace = "ok"', (self.checkout / "otto.toml").read_text())
        self.assertEqual(git_run(self.checkout, "rev-parse", self.BRANCH), self.behind,
                         "the merged branch itself is left exactly where it was")
        self.assertNotIn("CHECKOUT_STALE", done.stdout + done.stderr)
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"]), ("ready", None), done.stderr)
        self.assertEqual((ready["declared_pin"], ready["observed_pin"]), (self.PIN_B, self.PIN_B))
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_dirty_checkout_on_a_merged_branch_is_left_alone_and_still_faults(self):
        self.park_on_records_branch()
        # Uncommitted work on the very file the incoming commit rewrites: the move is
        # never bought with a host's work, and the drift check still reports the host.
        with (self.checkout / "otto.toml").open("a") as handle:
            handle.write("# wip the wake must keep\n")
        done = self.prelude()
        self.assertNotIn(f"moved {self.checkout} from", done.stderr)
        self.assertIn(f"left {self.checkout} as it is", done.stderr)
        self.assertEqual(git_run(self.checkout, "symbolic-ref", "--short", "HEAD"), self.BRANCH)
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), self.behind)
        self.assertEqual(git_run(self.checkout, "rev-parse", "main"), self.behind)
        self.assertIn("# wip the wake must keep", (self.checkout / "otto.toml").read_text())
        self.assertIn("CHECKOUT_STALE", done.stderr)
        self.assertEqual(done.returncode, 1, done.stderr)

    def test_a_clean_checkout_on_an_unmerged_branch_is_left_alone_and_still_faults(self):
        self.park_on_records_branch()
        (self.checkout / "unmerged.txt").write_text("work origin/main does not have\n")
        git_run(self.checkout, "add", "-A")
        git_run(self.checkout, "commit", "--quiet", "-m", "records: work origin/main does not have")
        local = git_run(self.checkout, "rev-parse", "HEAD")
        done = self.prelude()
        # A clean tree is not enough: a commit origin/main does not have is never
        # abandoned, and the drift check reports the checkout exactly as before.
        self.assertNotIn(f"moved {self.checkout} from", done.stderr)
        self.assertEqual(git_run(self.checkout, "symbolic-ref", "--short", "HEAD"), self.BRANCH)
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), local)
        self.assertEqual(git_run(self.checkout, "rev-parse", "main"), self.behind)
        self.assertTrue((self.checkout / "unmerged.txt").exists())
        self.assertIn("CHECKOUT_STALE", done.stderr)
        self.assertEqual(done.returncode, 1, done.stderr)


# --------------------------------------------------------------------------- #
# `astrid` mode's pin *order*: a checkout parked on a diverged `records/*` branch is
# converged onto the pin `origin/main` names **first**, and its interpreter is judged
# only afterwards. The gate used to raise `PIN_DRIFT` from the drift check that ran
# *before* that install, so a host that the very next lines converged reported
# `PIN_DRIFT` and had its proven `ready` verdict withdrawn as `PRELUDE_FAULT`
# (`banodoco/astrid-dev#5141`, `#5678`, `peteromallet/2nd-Renaissance-Man#22`). The
# same run proves astrid-dev's own `env/otto-setup.sh` — which installs whatever pin
# the checkout's *local* `otto.toml` names — is never spent on a stale file.
# --------------------------------------------------------------------------- #
#: astrid-dev's own installer, reduced to the one thing that matters here: it
#: installs the pin **the checkout's own `otto.toml` names** and reads no pin of its
#: own — the shape that made a diverged host pay a whole pip install for the wrong
#: commit and then repeat it for the right one.
FAKE_OTTO_SETUP = r"""#!/bin/bash
echo "setup" >> "$FAKE_SETUP_LOG"
env="$PWD.env/otto-pinned"
pin="$(sed -n 's/^commit = "\([0-9a-f]\{40\}\)"$/\1/p' otto.toml | head -n 1)"
uv="$(command -v uv)"
[ -x "$env/bin/python3" ] || "$uv" venv --quiet --seed --python '>=3.11' "$env" || exit 1
exec "$uv" pip install --python "$env/bin/python3" "banodoco-otto @ git+file://$PWD@$pin"
"""


@unittest.skipUnless(shutil.which("bash") and shutil.which("git") and hasattr(os, "geteuid")
                     and os.geteuid() != 0, "needs bash, git and an unprivileged user")
class AstridPinOrderShellTests(unittest.TestCase):
    """A diverged astrid checkout is converged first and is only then judged."""

    PIN_A = "a" * 40
    PIN_B = "b" * 40
    BRANCH = "records/149-mod5b-agent-hosted-proof"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        self.store = self.tmp / "store"
        self.store.mkdir()
        self.fake_bin = self.tmp / "fake-bin"
        self.fake_bin.mkdir()
        (self.fake_bin / "uv").write_text(FAKE_UV)
        (self.fake_bin / "uv").chmod(0o755)
        self.uv_log = self.tmp / "uv.log"
        self.setup_log = self.tmp / "otto-setup.log"
        # A host whose GitHub wrapper already works, over a bundle whose overlay is
        # never run: the gate faults on nothing but the checkout under test.
        self.bundle = self.tmp / "bundle"
        shutil.copytree(BUNDLE, self.bundle, ignore=shutil.ignore_patterns("__pycache__"))
        (self.bundle / "gh-overlay.sh").write_text("#!/bin/sh\nexit 1\n")
        wrapper = self.home / ".local" / "bin"
        wrapper.mkdir(parents=True)
        for name in ("github-worker.py", "gh", "omp-git-credential"):
            (wrapper / name).write_text("#!/bin/sh\n# omp-astrid-github previous working wrapper\nexit 0\n")
            (wrapper / name).chmod(0o700)
        self.env = {
            "PATH": f"{self.fake_bin}:{os.environ['PATH']}", "HOME": str(self.home), "LANG": "C.UTF-8",
            "TICK_PRELUDE_SCRATCH_ROOT": str(self.scratch), "TICK_PRELUDE_MIN_FREE_KIB": "0",
            "AWS_REGION": "us-east-1", "GIT_TERMINAL_PROMPT": "0",
            "AWS_EC2_METADATA_DISABLED": "true", "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "FAKE_UV_LOG": str(self.uv_log), "FAKE_PY": os.path.realpath(sys.executable),
            "FAKE_SETUP_LOG": str(self.setup_log),
            "OTTO_BOARD_SEND_STORE": str(self.store / "send.sqlite3"),
        }
        # An astrid-dev-shaped origin: `otto.toml` at the root is astrid's own pin
        # file, and `workspace = "ok"` is what the new otto accepts and the old
        # workspace does not — the fixture's model of the gate's own `settings` probe.
        self.origin = self.tmp / "astrid-dev.git"
        git_do("init", "--quiet", "--bare", "--initial-branch", "main", str(self.origin))
        self.seed = self.tmp / "seed"
        git_do("clone", "--quiet", str(self.origin), str(self.seed))
        self.write_pin(self.seed, self.PIN_A, accepted=False)
        (self.seed / "README.md").write_text("banodoco/astrid-dev\n")
        git_run(self.seed, "add", "-A")
        git_run(self.seed, "commit", "--quiet", "-m", "astrid-dev: pin A")
        git_run(self.seed, "push", "--quiet", "origin", "main")
        # The host's shared checkout, one commit behind the origin it is judged by.
        self.checkout = self.home / "astrid" / "astrid-dev"
        git_do("clone", "--quiet", str(self.origin), str(self.checkout))
        self.behind = git_run(self.checkout, "rev-parse", "HEAD")
        # The push that moves the pin and the workspace files together.
        self.write_pin(self.seed, self.PIN_B, accepted=True)
        git_run(self.seed, "add", "-A")
        git_run(self.seed, "commit", "--quiet", "-m", "astrid-dev: pin B")
        git_run(self.seed, "push", "--quiet", "origin", "main")
        self.ahead = git_run(self.seed, "rev-parse", "HEAD")
        self.assertNotEqual(self.behind, self.ahead)
        # astrid-dev ships its own installer; here it is the fixture's, which installs
        # whatever pin the checkout's local `otto.toml` names.
        (self.checkout / "env").mkdir()
        setup = self.checkout / "env" / "otto-setup.sh"
        setup.write_text(FAKE_OTTO_SETUP)
        setup.chmod(0o755)

    @property
    def pinned(self) -> Path:
        """The checkout's own ``otto-pinned`` interpreter directory."""
        return Path(str(self.checkout) + ".env") / "otto-pinned"

    @staticmethod
    def write_pin(repo: Path, pin: str, *, accepted: bool) -> None:
        """One `otto.toml` pin state, whose workspace the new otto accepts or not."""
        (repo / "otto.toml").write_text(
            ('workspace = "ok"\n' if accepted else "") + f'[otto]\ncommit = "{pin}"\n')

    def park_on_diverged_records_branch(self, *, local_pin: str, accepted: bool) -> str:
        """A clean `records/*` branch `origin/main` does not contain, whose own
        `otto.toml` pins ``local_pin``; returns its commit."""
        git_run(self.checkout, "checkout", "--quiet", "-b", self.BRANCH)
        self.write_pin(self.checkout, local_pin, accepted=accepted)
        (self.checkout / "unmerged.txt").write_text("work origin/main does not have\n")
        git_run(self.checkout, "add", "-A")
        git_run(self.checkout, "commit", "--quiet", "-m", "records: work origin/main does not have")
        local = git_run(self.checkout, "rev-parse", "HEAD")
        self.assertNotEqual(local, self.ahead)
        return local

    def preinstall(self, pin: str) -> None:
        """What a host holds before it converges: the record of the pin it ran."""
        dist = self.pinned / "lib" / "python3" / "site-packages" / "banodoco_otto-0.8.0.dist-info"
        dist.mkdir(parents=True)
        (dist / "direct_url.json").write_text(
            json.dumps({"url": "x", "vcs_info": {"vcs": "git", "commit_id": pin}}))

    def prelude(self, **extra: str) -> subprocess.CompletedProcess:
        env = {**self.env, **extra}
        env = {key: value for key, value in env.items() if value is not None}
        return subprocess.run(["bash", str(self.bundle / "tick-prelude.sh"), "astrid"],
                              cwd=self.home, env=env, capture_output=True, text=True, timeout=120)

    @staticmethod
    def readiness(done: subprocess.CompletedProcess) -> dict:
        found = re.findall(r"tick-prelude: TOOL_READINESS_JSON (\{.*\})", evaluated(done))
        assert found, done.stdout
        return json.loads(found[-1])

    def installs(self) -> int:
        lines = self.uv_log.read_text().splitlines() if self.uv_log.exists() else []
        return sum(1 for line in lines if line.startswith("pip "))

    def test_a_diverged_records_branch_already_pinning_origin_main_converges_and_is_ready(self):
        # The molten-workspace shape: a clean `records/*` branch whose own `otto.toml`
        # already names origin/main's pin, on a host whose interpreter has not had it
        # installed yet. The checkout is not stale (its file and origin/main agree) and
        # the interpreter must not be accused of drift once the install lands it.
        local = self.park_on_diverged_records_branch(local_pin=self.PIN_B, accepted=True)
        done = self.prelude()
        self.assertIn(f"left {self.checkout} as it is (dirty or diverged)", done.stderr)
        self.assertEqual(git_run(self.checkout, "symbolic-ref", "--short", "HEAD"), self.BRANCH)
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), local)
        self.assertNotIn("CHECKOUT_STALE", done.stdout + done.stderr)
        # astrid-dev's own setup installs this pin — the local file names it — and no
        # `PIN_DRIFT` is left behind for an interpreter that was behind a moment ago.
        self.assertIn("re-pinned the otto interpreter", done.stderr)
        self.assertNotIn("re-pinned the otto interpreter directly", done.stderr)
        self.assertTrue(self.setup_log.exists(), "the checkout's own installer is preferred")
        self.assertNotIn("PIN_DRIFT", done.stdout + done.stderr)
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"]), ("ready", None), done.stderr)
        self.assertEqual((ready["declared_pin"], ready["observed_pin"]), (self.PIN_B, self.PIN_B))
        self.assertEqual(ready["workspace_root"], str(self.checkout))
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_stale_local_pin_faults_the_checkout_alone_and_never_runs_the_setup_script(self):
        # The host that really was 8 commits behind: its local `otto.toml` names the old
        # pin, so the checkout is `CHECKOUT_STALE` — but astrid-dev's setup installs
        # *that* stale file's pin, so it is skipped instead of being spent on the wrong
        # commit, and the interpreter is judged only after the direct install.
        local = self.park_on_diverged_records_branch(local_pin=self.PIN_A, accepted=True)
        self.preinstall(self.PIN_A)
        done = self.prelude()
        self.assertIn(f"left {self.checkout} as it is (dirty or diverged)", done.stderr)
        self.assertEqual(git_run(self.checkout, "rev-parse", "HEAD"), local)
        self.assertIn("CHECKOUT_STALE", done.stderr)
        self.assertIn(f"not running {self.checkout}/env/otto-setup.sh", done.stderr)
        self.assertFalse(self.setup_log.exists(), "the stale pin is never installed")
        self.assertNotIn("PIN_DRIFT", done.stdout + done.stderr)
        self.assertIn("re-pinned the otto interpreter directly", done.stderr)
        self.assertEqual(self.installs(), 1, "one install, for the pin origin/main names")
        ready = self.readiness(done)
        self.assertEqual((ready["declared_pin"], ready["observed_pin"]), (self.PIN_B, self.PIN_B))
        # ...and `CHECKOUT_STALE` is a fault of its own, so the gate still fails closed.
        self.assertEqual((ready["status"], ready["fault"]), ("failed", "PRELUDE_FAULT"))
        self.assertEqual(done.returncode, 1, done.stderr)

    def test_a_re_pin_that_cannot_land_still_faults_pin_drift(self):
        self.park_on_diverged_records_branch(local_pin=self.PIN_A, accepted=True)
        self.preinstall(self.PIN_A)
        done = self.prelude(FAKE_UV_FAIL="1")
        self.assertIn(f"FAULT PIN_DRIFT: origin/main pins {self.PIN_B}", done.stderr)
        self.assertIn(f"could not install the otto pin {self.PIN_B}", done.stderr)
        ready = self.readiness(done)
        self.assertEqual((ready["status"], ready["fault"]), ("failed", "PIN_DRIFT,OTTO_MISSING"))
        self.assertIsNone(ready["observed_pin"], "nothing was installed, and the marker says so")
        self.assertEqual(done.returncode, 1, done.stderr)


# --------------------------------------------------------------------------- #
# The release's `github-worker.py`, lifted out of the `gh-overlay.sh` heredoc that
# installs it, so every refusal below is proved against the bytes a host runs.
# --------------------------------------------------------------------------- #
def worker_wrapper(destination: Path):
    """Import the wrapper `gh-overlay.sh` installs, from the release file itself."""
    text = (BUNDLE / "gh-overlay.sh").read_text()
    begin, end = "cat <<'GITHUB_WORKER'\n", "\nGITHUB_WORKER\n"
    start = text.index(begin) + len(begin)
    destination.write_text(text[start:text.index(end, start)] + "\n")
    spec = importlib.util.spec_from_file_location("github_worker_under_test", destination)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GitHubWrapperTests(unittest.TestCase):
    """`gh issue comment --edit-last` is refused before a token or `/usr/bin/gh` runs."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def invoke(self, args: list[str]):
        """`run(args)` with its side effects watched, never stubbed out of the way."""
        module = worker_wrapper(self.tmp / "github-worker.py")
        side_effects = mock.Mock(run=mock.Mock(return_value=mock.Mock(returncode=0)))
        stderr = io.StringIO()
        with mock.patch.object(module, "token") as minted, \
                mock.patch.object(module, "subprocess", side_effects), \
                mock.patch.object(module, "origin_repository", return_value="banodoco/otto"), \
                contextlib.redirect_stderr(stderr):
            code = module.run(args)
        return code, stderr.getvalue(), minted, side_effects

    def test_edit_last_is_refused_before_a_token_is_minted_or_gh_is_run(self):
        for args in (["issue", "comment", "590", "--edit-last", "-b", "oops"],
                     ["issue", "comment", "banodoco/otto#590", "--edit-last=true", "-b", "oops"],
                     ["issue", "comment", "banodoco/otto#590", "-b", "oops", "--edit-last"],
                     ["--repo", "banodoco/otto", "issue", "comment", "590", "--edit-last"]):
            with self.subTest(args=args):
                code, stderr, minted, side_effects = self.invoke(args)
                self.assertEqual(code, 4, "an unauthenticated gh exit: callers fall back")
                self.assertIn("--edit-last", stderr)
                self.assertIn("CORRECTION", stderr, "the caller is told what to do instead")
                self.assertEqual(stderr.count("\n"), 1, "exactly one line")
                self.assertEqual(minted.call_count, 0, "no installation token may be minted")
                self.assertEqual(side_effects.run.call_count, 0, "/usr/bin/gh may not run")
                self.assertEqual(side_effects.check_output.call_count, 0, "no git or broker call")

    def test_a_body_that_quotes_the_flag_still_reaches_gh_as_text(self):
        for args, quoted in (
                (["issue", "comment", "590", "-b", "never use --edit-last"],
                 "never use --edit-last"),
                (["issue", "comment", "590", "--body=--edit-last is banned"],
                 "--edit-last is banned"),
                (["issue", "comment", "590", "--body-file", "--edit-last.md"],
                 "--edit-last.md"),
                (["issue", "comment", "590", "-b", "text", "--", "--edit-last"],
                 "--edit-last")):
            with self.subTest(args=args):
                code, stderr, minted, side_effects = self.invoke(args)
                self.assertEqual((code, stderr), (0, ""), "not a refusal")
                minted.assert_called_once_with("banodoco/otto")
                self.assertEqual(side_effects.run.call_count, 1)
                argv = side_effects.run.call_args.args[0]
                self.assertEqual(argv[0], "/usr/bin/gh")
                self.assertTrue(any(quoted in arg for arg in argv), argv)
                self.assertEqual(argv[-2:], ["--repo", "banodoco/otto"])


# --------------------------------------------------------------------------- #
# The gate's installer, proved against the functions `tick-prelude.sh` ships: the
# ones under test are lifted out of it and sourced, so a host's `uv` — a 0-byte
# file, a silent stub — is simulated without running a gate or reaching a network.
# --------------------------------------------------------------------------- #
def gate_functions(*names: str) -> str:
    """The literal source of the named top-level functions of ``tick-prelude.sh``."""
    text = (BUNDLE / "tick-prelude.sh").read_text()
    found = []
    for name in names:
        match = re.search(rf"^{name}\(\)\s*\{{.*?^\}}$", text, re.S | re.M)
        assert match, f"{name}() is not a top-level function of tick-prelude.sh"
        found.append(match.group(0))
    return "\n\n".join(found)


#: A `python3` standing in for the host's: `-m venv <dir>` builds the pinned
#: interpreter, whose own `-m pip install` records the pin — or refuses, on request.
FAKE_PYTHON = r"""#!/bin/sh
case "$*" in
"-m venv "*)
    dir="${3:?}"
    mkdir -p "$dir/bin"
    cp "$0" "$dir/bin/python3"
    chmod 700 "$dir/bin/python3" ;;
*"-m pip install"*)
    [ -n "$FAKE_PIP_FAIL" ] && { echo "simulated pip failure" >&2; exit 1; }
    echo "pip $*" >> "$FAKE_PIP_LOG"
    for a; do spec="$a"; done
    env="$(dirname "$(dirname "$0")")"
    dist="$env/lib/python3/site-packages/banodoco_otto-0.8.0.dist-info"
    mkdir -p "$dist"
    printf '{"url":"x","vcs_info":{"vcs":"git","commit_id":"%s"}}' "${spec##*@}" > "$dist/direct_url.json" ;;
esac
exit 0
"""

#: A `uv` that is what it claims to be: it answers `--version` with its banner and
#: really builds and installs, through the same stand-in interpreter.
GOOD_UV = r"""#!/bin/sh
[ "$1" = "--version" ] && { echo "uv 0.5.9"; exit 0; }
echo "$@" >> "$FAKE_UV_LOG"
case "$1" in
venv)
    for a; do d="$a"; done
    mkdir -p "$d/bin"
    cp "$FAKE_PYTHON" "$d/bin/python3"
    chmod 700 "$d/bin/python3" ;;
pip)
    prev=""
    for a; do [ "$prev" = --python ] && py="$a"; prev="$a"; done
    for a; do spec="$a"; done
    exec "$py" -m pip install "$spec" ;;
esac
"""

#: A `uv` that exits 0 on everything and prints nothing: the silent no-op that made
#: a convergence read as installed while the pin never landed.
SILENT_UV = r"""#!/bin/sh
echo "invoked: $*" >> "$FAKE_UV_LOG"
exit 0
"""

#: A `uv` that proves itself and then does nothing at all: every invocation "succeeds"
#: and nothing is ever built or installed.
NOOP_UV = r"""#!/bin/sh
[ "$1" = "--version" ] && { echo "uv 0.5.9"; exit 0; }
echo "$@" >> "$FAKE_UV_LOG"
exit 0
"""


@unittest.skipUnless(shutil.which("bash") and hasattr(os, "geteuid") and os.geteuid() != 0,
                     "needs bash and an unprivileged user")
class InstallPinFallbackTests(unittest.TestCase):
    """`otto_install_pin` steps over an installer that cannot install the pin."""

    PIN = "b" * 40

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.fake_bin = self.tmp / "fake-bin"
        self.fake_bin.mkdir()
        (self.fake_bin / "python3").write_text(FAKE_PYTHON)
        (self.fake_bin / "python3").chmod(0o755)
        self.uv_log = self.tmp / "uv.log"
        self.pip_log = self.tmp / "pip.log"
        self.checkout = self.tmp / "otto"
        self.checkout.mkdir()
        self.pinned = self.tmp / "otto-pinned"
        self.env = {
            "PATH": f"{self.fake_bin}:{os.environ['PATH']}", "HOME": str(self.home),
            "LANG": "C.UTF-8", "FAKE_UV_LOG": str(self.uv_log), "FAKE_PIP_LOG": str(self.pip_log),
            "FAKE_PYTHON": str(self.fake_bin / "python3"),
        }

    def invent_uv(self, source: str | None) -> None:
        """Put a `uv` on `PATH` first: ``None`` is the 0-byte executable."""
        (self.fake_bin / "uv").write_text("" if source is None else source)
        (self.fake_bin / "uv").chmod(0o755)

    def invoke(self, function: str, *args: str, **extra: str) -> subprocess.CompletedProcess:
        harness = self.tmp / "harness.sh"
        harness.write_text(
            "#!/bin/bash\n"
            "set -uo pipefail\n"
            "say() { printf 'tick-prelude: %s\\n' \"$*\" >&2; }\n"
            "OTTO_GIT_URL=https://example.invalid/otto.git\n"
            + gate_functions("bounded", "otto_pin_installed", "otto_usable_uv", "otto_install_pin")
            + '\n"$@"\n')
        return subprocess.run(["bash", str(harness), function, *args],
                              cwd=self.home, env={**self.env, **extra},
                              capture_output=True, text=True, timeout=120)

    def recorded_pin(self) -> str | None:
        """What the pinned interpreter's own PEP 610 record says was installed."""
        record = next(self.pinned.glob("lib/*/*/banodoco_otto-*.dist-info/direct_url.json"), None)
        return json.loads(record.read_text())["vcs_info"]["commit_id"] if record else None

    def test_otto_usable_uv_answers_with_the_path_or_nothing(self):
        self.invent_uv(GOOD_UV)
        usable = self.invoke("otto_usable_uv")
        self.assertEqual((usable.returncode, usable.stdout.strip()), (0, str(self.fake_bin / "uv")))
        self.assertEqual(usable.stderr, "")
        self.invent_uv(None)                                    # the 0-byte executable
        silent = self.invoke("otto_usable_uv")
        self.assertEqual(silent.returncode, 1)
        self.assertEqual(silent.stdout, "", "an unusable uv is never handed back to a caller")
        self.assertIn(f"uv at {self.fake_bin}/uv is unusable; falling back to python3/pip",
                      silent.stderr)

    def test_a_zero_byte_uv_cannot_defeat_convergence(self):
        self.invent_uv(None)
        done = self.invoke("otto_install_pin", str(self.checkout), str(self.pinned), self.PIN)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("is unusable; falling back to python3/pip", done.stderr)
        self.assertIn("falling back to python3 -m venv", done.stderr)
        self.assertEqual((self.fake_bin / "uv").read_bytes(), b"", "nothing was installed with it")
        self.assertEqual(self.recorded_pin(), self.PIN, "the pin really landed, via python3/pip")
        self.assertTrue(self.pip_log.exists(), "the python3 -m pip path did the work")
        checked = self.invoke("otto_pin_installed", str(self.pinned), self.PIN)
        self.assertEqual(checked.returncode, 0, "and the gate's own installed-check agrees")

    def test_a_silent_uv_stub_is_rejected_and_never_asked_to_install(self):
        self.invent_uv(SILENT_UV)
        done = self.invoke("otto_install_pin", str(self.checkout), str(self.pinned), self.PIN)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("is unusable; falling back to python3/pip", done.stderr)
        self.assertEqual(self.recorded_pin(), self.PIN, "the pin really landed, via python3/pip")
        logged = self.uv_log.read_text()
        self.assertIn("--version", logged)
        self.assertNotIn("pip", logged, "a uv that cannot prove itself is never trusted to install")

    def test_a_uv_that_installs_nothing_is_stepped_over_for_pip(self):
        # The installer that answers `--version` and then does nothing at all: its
        # exit code is 0 everywhere, so only a proof that the pin landed can refuse it.
        self.invent_uv(NOOP_UV)
        done = self.invoke("otto_install_pin", str(self.checkout), str(self.pinned), self.PIN)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("uv did not build", done.stderr)
        self.assertIn(f"uv did not install {self.PIN} into {self.pinned}", done.stderr)
        self.assertEqual(self.recorded_pin(), self.PIN, "the fallback really installed the pin")
        attempted = self.uv_log.read_text().splitlines()
        self.assertTrue(any(line.startswith("pip install ") for line in attempted), attempted)

    def test_no_installer_ever_reads_as_installed_without_the_pin(self):
        self.invent_uv(NOOP_UV)
        done = self.invoke("otto_install_pin", str(self.checkout), str(self.pinned), self.PIN,
                           FAKE_PIP_FAIL="1")
        self.assertNotEqual(done.returncode, 0, "a silent installer is never a success")
        self.assertIsNone(self.recorded_pin())

    def test_a_usable_uv_is_still_preferred_over_the_python3_fallback(self):
        self.invent_uv(GOOD_UV)
        done = self.invoke("otto_install_pin", str(self.checkout), str(self.pinned), self.PIN)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.recorded_pin(), self.PIN)
        logged = self.uv_log.read_text().splitlines()
        self.assertTrue(any(line.startswith("venv ") for line in logged), logged)
        self.assertTrue(any(line.startswith("pip install ") for line in logged), logged)
        self.assertNotIn("falling back", done.stderr, "a working uv is never stepped over")


if __name__ == "__main__":
    unittest.main()
