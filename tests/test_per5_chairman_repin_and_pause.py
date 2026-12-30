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
import re
import subprocess
import sys
import tempfile
import unittest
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
        self.assertIn('runuser -u ec2-user -- git -C "$repo"', text)
        self.assertIn('printf \'{"pin": "%s", "head": "%s"}\\n\'', text)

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


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)
