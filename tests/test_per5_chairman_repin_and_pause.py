"""PER-5 — the narrow Chairman repin actuator and the canonical lane pause.

Two surfaces, one increment, one file.

**The actuator.** ``deploy/aws/host-ops/handler.py`` gains exactly one action,
``host-repin``, whose caller surface is ``{action, host_id?}``: the pin, the
pinned document and the command it runs all live in the module, an unknown
field is refused in full, and the action reads its pin from the trusted
parameter ``/otto/fleet/approved-pin`` — a full 40-hex commit SHA, never a ref
a caller supplies — on the owners document's ``chairman`` host and no other.
The service's own offline suite (``deploy/aws/host-ops/tests/test_host_ops.py``)
proves that behaviour against in-memory clients; this file runs it and requires
a clean result rather than restating its cases, and adds the part no Python
service test can see: that ``template.yaml`` actually deploys the pinned repin
document, the permission to read the approved pin, and nothing wider.

A repin is also proved *live*: ``RepinDocumentScriptTests`` runs the deployed
document's own shell script against a real git checkout and a real interpreter
(only ``runuser`` is stubbed), so a dirty checkout, a runtime that resolves
elsewhere and a host that is already at the pin are decided by the script a host
would actually run, not by a fake's say-so.

**The pause.** ``otto/runtime/schedules.py`` — the one schedule source — now
owns the single read that decides a lane's pause, retry and resume
(:func:`otto.runtime.schedules.lane_schedule_verdict`), and
``otto.runtime.supervisor`` resolves its own pause decision through it. So a
paused lane is suppressed until a resume clears it, a stalled lane is retried
and never read as a pause, a deliberate stand-down is neither, and an
unreadable brief fails closed. Every check here is offline: no account, no
credential, no network, and no clock.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import venv
from datetime import datetime, timezone
from pathlib import Path

from otto.runtime import schedules
from otto.runtime.supervisor import LaneRun, Supervisor

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "deploy" / "aws" / "host-ops"
TEMPLATE = PACKAGE / "template.yaml"
SERVICE_SUITE = "tests.test_host_ops"

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

#: One running lane brief, in the module's own declaration shape.
BRIEF_RUNNING = '''**State:** running

```otto-schedule
role = "orchestrator"
run = "per-5"
binding_id = "lane:per-5/orchestrator"
generation = 1
session = "per-5-orchestrator"
timezone = "Europe/London"
due_minutes = [0, 30]
scope = "lane:per-5"
resource_policy = "offline-only"
```
'''

SOURCE = "lanes/per-5.md"


def _load_handler():
    """Load the broker module by path, exactly as its own suite does."""
    spec = importlib.util.spec_from_file_location("per5_host_ops_handler",
                                                  PACKAGE / "handler.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


handler = _load_handler()


# --------------------------------------------------------------------------- #
# the actuator: the service suite, green, plus the deployment that wires it
# --------------------------------------------------------------------------- #

class HostOpsRepinProofTests(unittest.TestCase):
    def test_the_service_suite_runs_clean(self):
        proc = subprocess.run([sys.executable, "-m", "unittest", SERVICE_SUITE],
                              cwd=str(PACKAGE), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        summary = re.search(r"Ran (\d+) tests", proc.stderr)
        self.assertIsNotNone(summary, proc.stderr)
        # A suite that silently stopped discovering (or was emptied) is a
        # failure here, not a pass by absence.
        self.assertGreaterEqual(int(summary.group(1)), 80)

    def test_the_deployment_pins_one_repin_document(self):
        text = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn("Name: OttoHostRepin", text)
        # The document constrains its own only parameter, and proves the head
        # it landed on, so a repin cannot silently take a different pin.
        self.assertIn('allowedPattern: "^[0-9a-f]{40}$"', text)
        self.assertIn('checkout --quiet --detach "$pin"', text)
        self.assertIn('[ "$head" = "$pin" ]', text)
        self.assertIn("RepinDocumentName:", text)
        # The document writes as ec2-user, never root, and prints the pin and
        # the head it landed on, which is what the broker reads back.
        self.assertIn('as_user git -C "$repo"', text)
        self.assertIn("runuser -u ec2-user -- \"$@\"", text)

    def test_the_broker_may_run_exactly_three_pinned_documents(self):
        text = TEMPLATE.read_text(encoding="utf-8")
        block = text.split("OnlyPinnedDocuments", 1)[1].split("- Sid:", 1)[0]
        self.assertEqual(re.findall(r"document/\$\{(\w+)\}", block),
                         ["ProbeDocument", "GrowDocument", "RepinDocument"])
        # The kill switch and the approved pin are the only parameters read, and
        # the shell-script document stays denied.
        self.assertIn("OnlyAstridTargets", text)
        self.assertIn("document/AWS-RunShellScript", text)

    def test_the_approved_pin_source_is_one_trusted_name(self):
        text = TEMPLATE.read_text(encoding="utf-8")
        self.assertEqual(handler.APPROVED_PIN_PARAMETER, "/otto/fleet/approved-pin")
        self.assertIn(handler.APPROVED_PIN_PARAMETER, text)
        self.assertIn("ApprovedPinParameter:", text)
        self.assertIn("ReadApprovedPin", text)

    def test_the_caller_surface_carries_no_pin_field(self):
        required, optional = handler.ACTION_SPEC["host-repin"]
        self.assertEqual((required, optional), (frozenset({"host_id"}), frozenset()))
        self.assertIn("host-repin", handler.MUTATING_ACTIONS)
        for field in ("pin", "sha", "commit", "ref", "branch", "tag", "revision"):
            self.assertIn(field, handler.FORBIDDEN_FIELDS)


# --------------------------------------------------------------------------- #
# the canonical pause: one source, read by pause, retry and resume
# --------------------------------------------------------------------------- #

class CanonicalPauseTests(unittest.TestCase):
    def _table(self, text=BRIEF_RUNNING, source=SOURCE):
        return schedules.derive_slots([(source, text)], default_check_in="3h")

    def test_a_running_lane_with_no_record_is_active(self):
        verdict = schedules.lane_schedule_verdict(BRIEF_RUNNING)
        self.assertEqual(verdict["state"], schedules.LANE_ACTIVE)
        self.assertFalse(verdict["suppressed"])
        self.assertFalse(verdict["retry"])
        self.assertFalse(verdict["resume_required"])
        # The brief is scheduled at all: the verdict and the derivation agree.
        self.assertEqual([row["source"] for row in self._table()["slots"]], [SOURCE])

    def test_a_paused_lane_is_suppressed_and_only_a_resume_clears_it(self):
        table = self._table()
        recorded = {"state": "paused",
                    "breaker": {"pause_reason": "[repeat-failure] 3 identical failures"}}
        paused = schedules.suppress_paused_slots(table, {SOURCE: recorded})
        self.assertEqual(paused["slots"], [])
        self.assertEqual([row["state"] for row in paused["suppressed"]],
                         [schedules.LANE_PAUSED])
        self.assertIn("repeat-failure", paused["suppressed"][0]["reason"])

        verdict = schedules.lane_schedule_verdict(recorded=recorded)
        self.assertTrue(verdict["suppressed"])
        self.assertTrue(verdict["resume_required"])
        self.assertFalse(verdict["retry"])

        resumed = schedules.suppress_paused_slots(table, {SOURCE: recorded}, resume=True)
        self.assertEqual([row["source"] for row in resumed["slots"]], [SOURCE])
        self.assertEqual(resumed["suppressed"], [])

    def test_a_stalled_lane_is_retried_and_never_read_as_a_pause(self):
        recorded = {"state": "failed", "failureHash": "abc123"}
        verdict = schedules.lane_schedule_verdict(recorded=recorded)
        self.assertEqual(verdict["state"], schedules.LANE_STALLED)
        self.assertFalse(verdict["suppressed"])
        self.assertTrue(verdict["retry"])
        self.assertFalse(verdict["resume_required"])
        self.assertIn("abc123", verdict["reason"])
        kept = schedules.suppress_paused_slots(self._table(), {SOURCE: recorded})
        self.assertEqual([row["source"] for row in kept["slots"]], [SOURCE])
        self.assertEqual(kept["suppressed"], [])

    def test_a_stand_down_brief_is_neither_a_pause_nor_a_stall(self):
        stood_down = BRIEF_RUNNING.replace("**State:** running", "**State:** retired")
        opted_out = BRIEF_RUNNING.replace("role = ", 'schedule = "none"\nrole = ', 1)
        for text in (stood_down, opted_out):
            with self.subTest(text=text.splitlines()[0]):
                verdict = schedules.lane_schedule_verdict(text)
                self.assertEqual(verdict["state"], schedules.LANE_STOOD_DOWN)
                self.assertTrue(verdict["suppressed"])
                self.assertFalse(verdict["retry"])
                self.assertFalse(verdict["resume_required"])
                # A resume schedules nothing: the brief stood itself down.
                self.assertTrue(
                    schedules.lane_schedule_verdict(text, resume=True)["suppressed"])

    def test_an_unreadable_brief_fails_closed(self):
        text = BRIEF_RUNNING.replace("resource_policy = ", "unknown_key = 1\nresource_policy = ")
        verdict = schedules.lane_schedule_verdict(text)
        self.assertEqual(verdict["state"], schedules.LANE_UNREADABLE)
        self.assertTrue(verdict["suppressed"])
        # The derivation agrees: one unreadable declaration empties the table.
        self.assertEqual(self._table(text=text)["slots"], [])

    def test_an_unknown_record_invents_no_suppression(self):
        for recorded in (None, {}, "paused", {"state": "deferred"}, {"state": "running"},
                         {"state": "ran"}):
            with self.subTest(recorded=recorded):
                verdict = schedules.lane_schedule_verdict(recorded=recorded)
                self.assertEqual(verdict["state"], schedules.LANE_ACTIVE)
                self.assertFalse(verdict["suppressed"])
                self.assertFalse(verdict["retry"])

    def test_the_verdict_vocabulary_is_closed(self):
        unreadable = '```otto-schedule\nrole = "orchestrator"\n'
        observed = {
            schedules.lane_schedule_verdict(BRIEF_RUNNING)["state"],
            schedules.lane_schedule_verdict("**State:** retired\n")["state"],
            schedules.lane_schedule_verdict(unreadable)["state"],
            schedules.lane_schedule_verdict(recorded={"state": "paused"})["state"],
            schedules.lane_schedule_verdict(recorded={"state": "failed"})["state"],
        }
        self.assertEqual(set(schedules.LANE_VERDICTS), observed)
        self.assertEqual(observed, {schedules.LANE_ACTIVE, schedules.LANE_STOOD_DOWN,
                                     schedules.LANE_UNREADABLE, schedules.LANE_PAUSED,
                                     schedules.LANE_STALLED})

    def test_the_verdict_never_mutates_the_record(self):
        recorded = {"state": "paused", "breaker": {"pause_reason": "x"}}
        before = copy.deepcopy(recorded)
        schedules.lane_schedule_verdict(BRIEF_RUNNING, recorded=recorded, resume=True)
        schedules.lane_schedule_verdict(recorded=recorded)
        self.assertEqual(recorded, before)

    def test_a_malformed_table_is_refused_closed(self):
        for table in (None, {}, {"slots": "none"}, []):
            with self.subTest(table=table):
                self.assertEqual(schedules.suppress_paused_slots(table, {}),
                                 {"version": 1, "slots": [], "suppressed": []})


class PauseRetryResumeRoundTripTests(unittest.TestCase):
    """The supervisor's own pause, retry and resume read the one source."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.control = self.root / "control"
        self.brief = self.root / "lanes" / "per-5.md"
        self.brief.parent.mkdir(parents=True)
        self.brief.write_text(BRIEF_RUNNING, encoding="utf-8")
        self.status = self.control / "lane-status.json"
        self.calls: list[str] = []
        self.supervisor = Supervisor(
            {"lanes": [{"name": "per-5", "brief": str(self.brief)}],
             "budget": {"usd_per_hour": 3.0, "repeat_fail_limit": 1, "mode": "enforce"}},
            launch=self._launch, control_dir=self.control,
            session_root=self.root / "sessions")

    def _launch(self, config):
        self.calls.append(config.name)
        return LaneRun()

    def _record(self, **row):
        self.control.mkdir(exist_ok=True)
        self.status.write_text(json.dumps({"state": "ran", "lanes": {"per-5": row}}),
                               encoding="utf-8")

    def _row(self):
        return json.loads(self.status.read_text(encoding="utf-8"))["lanes"]["per-5"]

    def _schedule(self, row):
        table = schedules.derive_slots([(str(self.brief), BRIEF_RUNNING)],
                                       default_check_in="3h")
        return schedules.suppress_paused_slots(table, {str(self.brief): row})

    def test_a_paused_lane_is_suppressed_by_the_same_source(self):
        self._record(state="paused", breaker={"pause_reason": "[budget] over"})
        self.supervisor.run_once(now=NOW)
        self.assertEqual(self.calls, [])
        row = self._row()
        self.assertEqual(row["state"], "paused")
        # The row the pass wrote is exactly what the canonical verdict reads back,
        # and the schedule it suppresses is the derived one.
        self.assertEqual(schedules.lane_schedule_verdict(recorded=row)["state"],
                         schedules.LANE_PAUSED)
        self.assertEqual(self._schedule(row)["slots"], [])

    def test_a_resume_launches_the_lane_and_the_schedule_returns(self):
        self._record(state="paused")
        self.supervisor.run_once(resume=True, now=NOW)
        self.assertEqual(self.calls, ["per-5"])
        row = self._row()
        self.assertEqual(row["state"], "ran")
        self.assertEqual(schedules.lane_schedule_verdict(recorded=row)["state"],
                         schedules.LANE_ACTIVE)
        self.assertEqual([r["source"] for r in self._schedule(row)["slots"]],
                         [str(self.brief)])

    def test_a_stalled_lane_is_retried_not_suppressed(self):
        self._record(state="failed", failureHash="abc123")
        self.supervisor.run_once(now=NOW)
        self.assertEqual(self.calls, ["per-5"])
        verdict = schedules.lane_schedule_verdict(
            recorded={"state": "failed", "failureHash": "abc123"})
        self.assertEqual(verdict["state"], schedules.LANE_STALLED)
        self.assertFalse(verdict["suppressed"])
        self.assertTrue(verdict["retry"])


# --------------------------------------------------------------------------- #
# the deployed repin document, executed
# --------------------------------------------------------------------------- #

def _repin_script() -> str:
    """The ``OttoHostRepin`` shell script exactly as ``template.yaml`` deploys it."""
    lines = TEMPLATE.read_text(encoding="utf-8").splitlines()
    start = lines.index("            name: Repin")
    marker = next(i for i in range(start, len(lines)) if lines[i].strip() == "- |")
    indent = len(lines[marker + 1]) - len(lines[marker + 1].lstrip())
    body = []
    for line in lines[marker + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        body.append(line)
    return textwrap.dedent("\n".join(body))


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


@unittest.skipUnless(shutil.which("git") and shutil.which("bash"),
                     "git and bash are required to run the repin document")
class RepinDocumentScriptTests(unittest.TestCase):
    """The document's script, run against a real checkout and a real runtime.

    ``runuser`` is the only stub (it drops the user switch); git, the shell and
    the interpreter the script inspects are the real ones. The runtime is a venv
    whose ``otto`` is whatever a ``.pth`` file says, which is how a host's
    install is steered at a checkout or at some other tree.
    """

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.base = Path(cls._tmp.name)
        cls.bin = cls.base / "bin"
        cls.bin.mkdir()
        stub = cls.bin / "runuser"
        stub.write_text('#!/bin/sh\n'
                        'if [ "$1" = "-u" ]; then shift 3; exec "$@"; fi\n'
                        'if [ "$1" = "-l" ]; then exec sh -c "$4"; fi\n'
                        'exit 99\n', encoding="utf-8")
        stub.chmod(0o755)
        venv.create(cls.base / "venv", with_pip=False)
        python = cls.base / "venv" / "bin" / "python"
        cls.pth = Path(subprocess.run(
            [str(python), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
            check=True, capture_output=True, text=True).stdout.strip()) / "otto.pth"
        home = cls.base / "home" / "bin"
        home.mkdir(parents=True)
        otto = home / "otto"
        otto.write_text(f"#!{python}\nprint('otto')\n", encoding="utf-8")
        otto.chmod(0o755)
        cls.path = os.pathsep.join([str(cls.bin), str(home), os.environ["PATH"]])

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(dir=self.base))
        origin = self.work / "origin"
        origin.mkdir()
        _git(origin, "init", "-q")
        for key, value in (("user.email", "t@example.invalid"), ("user.name", "t")):
            _git(origin, "config", key, value)
        (origin / "otto").mkdir()
        (origin / "otto" / "__init__.py").write_text("", encoding="utf-8")
        _git(origin, "add", "-A")
        _git(origin, "commit", "-qm", "one")
        self.first = _git(origin, "rev-parse", "HEAD")
        (origin / "otto" / "__init__.py").write_text("# two\n", encoding="utf-8")
        _git(origin, "commit", "-qam", "two")
        self.pin = _git(origin, "rev-parse", "HEAD")
        self.repo = self.work / "srv-otto"
        subprocess.run(["git", "clone", "-q", str(origin), str(self.repo)], check=True,
                       capture_output=True)
        self.pth.write_text(f"{self.repo}\n", encoding="utf-8")

    def _run(self, *, pin=None, path=None):
        script = _repin_script().replace("{{ pin }}", pin or self.pin)
        script = script.replace("repo=/srv/otto", f"repo={self.repo}")
        env = {**os.environ, "PATH": path or self.path}
        return subprocess.run(["bash", "-c", script], env=env, capture_output=True,
                              text=True, timeout=60)

    def _result(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_a_host_already_at_the_pin_reads_back_live_and_changes_nothing(self):
        _git(self.repo, "checkout", "-q", "--detach", self.pin)
        result = self._result(self._run())
        self.assertEqual(result["head"], self.pin)
        self.assertEqual(result["previous_head"], self.pin)
        self.assertEqual(result["runtime_pin"], self.pin)
        self.assertEqual(result["runtime_source"], "checkout")
        self.assertIs(result["clean"], True)

    def test_a_host_on_another_commit_is_moved_onto_the_pin(self):
        _git(self.repo, "checkout", "-q", "--detach", self.first)
        result = self._result(self._run())
        self.assertEqual(result["previous_head"], self.first)
        self.assertEqual(result["head"], self.pin)
        self.assertEqual(result["runtime_pin"], self.pin)
        self.assertEqual(_git(self.repo, "rev-parse", "HEAD"), self.pin)

    def test_a_dirty_checkout_is_refused_before_it_is_moved(self):
        _git(self.repo, "checkout", "-q", "--detach", self.first)
        for dirty in ("untracked", "modified"):
            with self.subTest(dirty=dirty):
                if dirty == "untracked":
                    (self.repo / "stray.txt").write_text("x", encoding="utf-8")
                else:
                    (self.repo / "otto" / "__init__.py").write_text("# edited\n",
                                                                    encoding="utf-8")
                proc = self._run()
                self.assertEqual(proc.returncode, 4, proc.stdout + proc.stderr)
                self.assertEqual(_git(self.repo, "rev-parse", "HEAD"), self.first)
                _git(self.repo, "checkout", "-q", "--", ".")
                _git(self.repo, "clean", "-fdq")

    def test_a_runtime_that_does_not_resolve_to_the_checkout_is_refused(self):
        _git(self.repo, "checkout", "-q", "--detach", self.pin)
        elsewhere = self.work / "elsewhere"
        (elsewhere / "otto").mkdir(parents=True)
        (elsewhere / "otto" / "__init__.py").write_text("", encoding="utf-8")
        self.pth.write_text(f"{elsewhere}\n", encoding="utf-8")
        proc = self._run()
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn(self.pin, proc.stdout)

    def test_a_runtime_refusal_after_the_move_restores_the_previous_head(self):
        _git(self.repo, "checkout", "-q", "--detach", self.first)
        elsewhere = self.work / "elsewhere"
        (elsewhere / "otto").mkdir(parents=True)
        (elsewhere / "otto" / "__init__.py").write_text("", encoding="utf-8")
        self.pth.write_text(f"{elsewhere}\n", encoding="utf-8")
        proc = self._run()
        # Refused (non-zero), and the restore itself did not fail (not 6).
        self.assertNotIn(proc.returncode, (0, 6), proc.stdout + proc.stderr)
        self.assertNotIn(self.pin, proc.stdout)
        self.assertEqual(_git(self.repo, "rev-parse", "HEAD"), self.first)
        self.assertEqual(_git(self.repo, "status", "--porcelain", "--untracked-files=all"), "")
        self.assertIn(f"restored {self.repo} to {self.first}", proc.stderr)

    def test_a_host_with_no_otto_command_is_refused(self):
        _git(self.repo, "checkout", "-q", "--detach", self.pin)
        bare = self.work / "bare"
        bare.mkdir()
        shutil.copy(self.bin / "runuser", bare / "runuser")
        proc = self._run(path=os.pathsep.join([str(bare), "/usr/bin", "/bin"]))
        self.assertEqual(proc.returncode, 5, proc.stdout + proc.stderr)


# --------------------------------------------------------------------------- #
# a targeted run never touches a lane it did not name; the brief gates launch
# --------------------------------------------------------------------------- #

class _SupervisorCase(unittest.TestCase):
    BUDGET = {"usd_per_hour": 3.0, "repeat_fail_limit": 1, "mode": "enforce"}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.control = self.root / "control"
        self.status = self.control / "lane-status.json"
        self.calls: list[str] = []
        self.on_launch = None
        self.failing: set[str] = set()

    def brief(self, name, text=BRIEF_RUNNING):
        path = self.root / f"{name}.md"
        path.write_text(text, encoding="utf-8")
        return path

    def supervisor(self, *lanes):
        return Supervisor({"lanes": [dict(lane) for lane in lanes], "budget": self.BUDGET},
                          launch=self._launch, control_dir=self.control,
                          session_root=self.root / "sessions", workspace=self.root)

    def _launch(self, config):
        self.calls.append(config.name)
        if self.on_launch is not None:
            self.on_launch(config.name)
        return (LaneRun(exit_code=1, stderr_tail="boom") if config.name in self.failing
                else LaneRun())

    def rows(self):
        return json.loads(self.status.read_text(encoding="utf-8"))["lanes"]


class TargetedRunPreservesPauseTests(_SupervisorCase):
    def _two_lanes(self):
        return self.supervisor({"name": "a", "brief": str(self.brief("a"))},
                               {"name": "b", "brief": str(self.brief("b"))})

    def test_pause_a_run_b_only_then_run_all_keeps_a_paused(self):
        supervisor = self._two_lanes()
        self.failing = {"a"}
        supervisor.run_once(lane="a", now=NOW)
        paused = self.rows()["a"]
        self.assertEqual(paused["state"], "paused")
        self.failing = set()
        self.calls.clear()

        seen_mid_pass: list[dict] = []
        self.on_launch = lambda name: seen_mid_pass.append(self.rows())
        supervisor.run_once(lane="b", now=NOW)
        # Both status writes of the targeted pass carry A through untouched: the
        # mid-pass "running" record (read from inside B's launch) and the final one.
        self.assertEqual(self.calls, ["b"])
        self.assertEqual(seen_mid_pass[0]["a"], paused)
        self.assertEqual(seen_mid_pass[0]["b"]["state"], "running")
        self.assertEqual(self.rows()["a"], paused)
        self.assertEqual(self.rows()["b"]["state"], "ran")

        self.on_launch = None
        document = supervisor.run_once(now=NOW)
        # Running everything neither launches A nor resumes it.
        self.assertEqual(self.calls, ["b", "b"])
        self.assertEqual(document["lanes"]["a"]["state"], "paused")
        self.assertEqual(document["lanes"]["a"]["breaker"], paused["breaker"])
        self.assertEqual(self.rows()["a"]["state"], "paused")

    def test_only_an_explicit_resume_of_a_names_a_and_launches_it(self):
        supervisor = self._two_lanes()
        self.failing = {"a"}
        supervisor.run_once(lane="a", now=NOW)
        self.failing = set()
        self.calls.clear()
        supervisor.run_once(lane="b", resume=True, now=NOW)
        self.assertEqual(self.calls, ["b"])
        self.assertEqual(self.rows()["a"]["state"], "paused")
        supervisor.run_once(lane="a", resume=True, now=NOW)
        self.assertEqual(self.calls, ["b", "a"])
        self.assertEqual(self.rows()["a"]["state"], "ran")

    def test_a_targeted_run_keeps_every_other_recorded_row_including_a_disabled_lane(self):
        supervisor = self.supervisor({"name": "a"}, {"name": "b"}, {"name": "c"})
        supervisor.run_once(now=NOW)
        before = self.rows()
        supervisor = self.supervisor({"name": "a"}, {"name": "b"},
                                     {"name": "c", "enabled": False})
        supervisor.run_once(lane="a", now=NOW)
        rows = self.rows()
        self.assertEqual(rows["b"], before["b"])
        self.assertEqual(rows["c"], before["c"])


class BriefGatesLaunchTests(_SupervisorCase):
    def _lane(self, text=None, *, relative=False):
        path = self.brief("lane") if text is None else self.brief("lane", text)
        return {"name": "lane", "brief": path.name if relative else str(path)}

    def _suppressed(self, expected_state):
        self.assertEqual(self.calls, [])
        row = self.rows()["lane"]
        self.assertEqual(row["schedule"]["state"], expected_state)
        return row

    def test_a_running_brief_launches_and_a_relative_brief_resolves_from_the_workspace(self):
        document = self.supervisor(self._lane(relative=True)).run_once(now=NOW)
        self.assertEqual(self.calls, ["lane"])
        self.assertEqual(document["lanes"]["lane"]["state"], "ran")
        self.assertNotIn("schedule", document["lanes"]["lane"])

    def test_a_disabled_brief_is_a_stand_down_that_a_resume_cannot_override(self):
        disabled = BRIEF_RUNNING.replace("**State:** running", "**State:** deactivated")
        supervisor = self.supervisor(self._lane(disabled))
        for resume in (False, True):
            supervisor.run_once(resume=resume, now=NOW)
            self._suppressed(schedules.LANE_STOOD_DOWN)

    def test_an_opted_out_or_unscheduled_brief_launches_nothing(self):
        for text in (BRIEF_RUNNING.replace('role = "orchestrator"',
                                           'role = "orchestrator"\nschedule = "none"'),
                     "**State:** running\n\njust a prompt, no declaration\n"):
            with self.subTest(text=text[:40]):
                self.supervisor(self._lane(text)).run_once(now=NOW)
                self._suppressed(schedules.LANE_STOOD_DOWN)

    def test_a_malformed_brief_fails_closed(self):
        for text in (BRIEF_RUNNING.rsplit("```", 1)[0],          # fence never closed
                     BRIEF_RUNNING + BRIEF_RUNNING,                # two declarations
                     BRIEF_RUNNING.replace('role = "orchestrator"',
                                           'role = "orchestrator"\nbogus = 1')):  # unknown field
            with self.subTest(text=text[-40:]):
                self.supervisor(self._lane(text)).run_once(resume=True, now=NOW)
                self._suppressed(schedules.LANE_UNREADABLE)

    def test_an_unreadable_brief_fails_closed(self):
        lane = self._lane()
        Path(lane["brief"]).unlink()
        self.supervisor(lane).run_once(resume=True, now=NOW)
        row = self._suppressed(schedules.LANE_UNREADABLE)
        self.assertIn("unreadable brief", row["schedule"]["reason"])
        # Bytes that are not text read the same way.
        Path(lane["brief"]).write_bytes(b"\xff\xfe\x00 not utf-8 \xc3\x28")
        self.supervisor(lane).run_once(now=NOW)
        self._suppressed(schedules.LANE_UNREADABLE)

    def test_a_lane_stood_down_while_paused_stays_paused_when_the_brief_returns(self):
        lane = self._lane()
        supervisor = self.supervisor(lane)
        self.failing = {"lane"}
        supervisor.run_once(now=NOW)
        self.assertEqual(self.rows()["lane"]["state"], "paused")
        self.failing = set()
        self.calls.clear()
        Path(lane["brief"]).write_text(
            BRIEF_RUNNING.replace("**State:** running", "**State:** deactivated"),
            encoding="utf-8")
        supervisor.run_once(now=NOW)
        row = self._suppressed(schedules.LANE_STOOD_DOWN)
        self.assertEqual(row["state"], "paused")
        # Re-enabling the brief must not resume the pause it never cleared.
        Path(lane["brief"]).write_text(BRIEF_RUNNING, encoding="utf-8")
        supervisor.run_once(now=NOW)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.rows()["lane"]["state"], "paused")

    def test_a_brief_stood_down_after_the_pass_began_still_stops_its_launch(self):
        first, second = self.brief("first"), self.brief("second")
        supervisor = self.supervisor({"name": "first", "brief": str(first)},
                                     {"name": "second", "brief": str(second)})
        self.on_launch = lambda name: second.write_text(
            BRIEF_RUNNING.replace("**State:** running", "**State:** deactivated"),
            encoding="utf-8")
        supervisor.run_once(now=NOW)
        self.assertEqual(self.calls, ["first"])
        self.assertEqual(self.rows()["second"]["schedule"]["state"],
                         schedules.LANE_STOOD_DOWN)

    def test_a_lane_that_names_no_brief_is_governed_by_its_record_alone(self):
        self.supervisor({"name": "lane"}).run_once(now=NOW)
        self.assertEqual(self.calls, ["lane"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)
