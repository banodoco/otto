"""Focused proof for the AWS driver's receipt and readiness behaviours.

These are Astra §1 and §2, implemented in ``deploy/aws/driver/ec2_cli.py`` and
``deploy/aws/driver/ec2_fleet_transport.py``. The proof drives the command line
and the pure helpers with only the transport injected, so no account,
credential, socket or real fleet is involved:

- ``compute_inner_job_timeout`` derives the worker-side deadline from the **outer
  lease**, reserving ``min(600s, 15% of lease)`` for finalization, so a 10-minute
  job reserves 90s and never a fixed 600s; an explicit shorter budget wins;
- ``run --detach`` waits at most ``--detach-wait`` seconds for an ``ACCEPTED`` /
  ``STARTED`` / ``WAITING_FOR_SETUP`` receipt; a ``SETUP_FAILED`` exits non-zero
  with the exact stage; an elapsed window returns the ``job_id`` with
  ``"receipt": "UNCONFIRMED"`` and never implies submission failed or resubmits;
- ``ready --workspace <home|astrid>`` reports transport readiness **unchanged**
  and adds a workspace verdict of ``READY`` / ``NOT_READY`` / ``UNKNOWN``; a
  legacy host answers ``UNKNOWN`` without a Lambda/CFN redeploy.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy" / "aws"))

from driver import ec2_cli  # noqa: E402  (imported from the deploy tree)
from driver import ec2_fleet_transport as fleet  # noqa: E402

INSTANCE_ID = "i-" + "0123456789abcdef0"
JOB_ID = "0f" * 16
COMMAND_ID = "1a2b3c4d" + "-5e6f-4a7b-8c9d-0e1f2a3b4c5d"


def config(**overrides) -> fleet.Ec2FleetConfig:
    values = {"function_arn": "fleet-function", "region": "eu-west-1"}
    values.update(overrides)
    return fleet.Ec2FleetConfig(**values)


class Scripted:
    """An injected ``invoker`` returning a script of replies, then the last one."""

    def __init__(self, responses) -> None:
        self.responses = list(responses)
        self.invocations: list[fleet.Invocation] = []

    def __call__(self, invocation):
        self.invocations.append(invocation)
        return self.responses[min(len(self.invocations) - 1, len(self.responses) - 1)]

    @property
    def payloads(self) -> list[dict]:
        return [json.loads(i.payload) for i in self.invocations]


class FakeClock:
    """A deterministic ``time`` stand-in: monotonic never advances unless slept."""

    def __init__(self) -> None:
        self.t = 0.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += max(0.0, seconds)


# -- Finding #1: inner deadline derived from the outer lease ----------------


class InnerTimeoutTests(unittest.TestCase):
    def test_a_ten_minute_job_reserves_ninety_seconds_not_six_hundred(self):
        # 600s lease, 15% = 90s reserve -> 510s inner deadline.
        self.assertEqual(600.0 - fleet.compute_inner_job_timeout(10), 90.0)
        self.assertEqual(fleet.compute_inner_job_timeout(10), 510.0)

    def test_a_long_lease_reserves_the_capped_fifteen_percent(self):
        # 120m = 7200s, 15% = 1080s > 600s cap, so the reserve is capped at 600s.
        self.assertEqual(fleet.compute_inner_job_timeout(120), 7200.0 - 600.0)
        # 60m = 3600s, 15% = 540s < 600s, so the full fraction is reserved.
        self.assertEqual(fleet.compute_inner_job_timeout(60), 3600.0 - 540.0)

    def test_an_explicit_shorter_budget_wins(self):
        self.assertEqual(fleet.compute_inner_job_timeout(30, 100), 100.0)

    def test_an_explicit_longer_budget_never_exceeds_the_derived_deadline(self):
        # Requesting more than the lease allows is clamped to the derived value.
        self.assertEqual(fleet.compute_inner_job_timeout(30, 100_000),
                         fleet.compute_inner_job_timeout(30))

    def test_the_lease_is_bounded_and_an_invalid_budget_is_refused(self):
        for bad in (9, 121, 0, True, "30", None):
            with self.subTest(bad=bad):
                with self.assertRaises(fleet.ValidationError):
                    fleet.compute_inner_job_timeout(bad)
        for bad in (0, -1, True, "x"):
            with self.subTest(bad=bad):
                with self.assertRaises(fleet.ValidationError):
                    fleet.compute_inner_job_timeout(30, bad)


# -- Finding #1: the detach receipt window ---------------------------------


class DetachReceiptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        patcher = patch.object(ec2_cli, "time", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, argv, transport):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ec2_cli.main(argv, transport=transport)
        return code, out.getvalue(), err.getvalue()

    def transport(self, *responses):
        recorder = Scripted(responses)
        return fleet.Ec2FleetTransport(config(), invoker=recorder), recorder

    def base(self, *, wait="10", extra=()):
        return ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
                "--minutes", "30", "--workspace", "home", "--tools", "on", "--detach",
                "--detach-wait", wait, *extra]

    def test_an_accepted_receipt_returns_immediately(self):
        transport, recorder = self.transport({"ok": True, "job_id": JOB_ID,
                                              "command_id": COMMAND_ID, "receipt": "ACCEPTED"})
        code, out, err = self.run_cli(self.base(), transport)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["receipt"], "ACCEPTED")
        self.assertEqual(self.clock.slept, [], "an immediate receipt must not wait")

    def test_a_started_receipt_is_accepted(self):
        for state in ("STARTED", "WAITING_FOR_SETUP"):
            with self.subTest(state=state):
                transport, _ = self.transport(
                    {"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID}, 
                    {"status": state})
                code, out, err = self.run_cli(self.base(), transport)
                self.assertEqual(code, 0, err)
                self.assertEqual(json.loads(out)["receipt"], state)

    def test_a_receipt_arriving_within_the_window_is_reported(self):
        # First poll has no receipt; the second returns ACCEPTED before expiry.
        transport, _ = self.transport(
            {"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID, "status": "PENDING"},
            {"status": "ACCEPTED"})
        code, out, _ = self.run_cli(self.base(wait="10", extra=["--interval", "1"]), transport)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["receipt"], "ACCEPTED")
        self.assertLessEqual(sum(self.clock.slept), 10.0)

    def test_setup_failed_exits_non_zero_and_names_the_stage(self):
        transport, _ = self.transport(
            {"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID,
             "receipt": "SETUP_FAILED", "stage": "astrid-setup"})
        code, out, err = self.run_cli(self.base(), transport)
        self.assertEqual(code, 2)
        self.assertIn("astrid-setup", err)
        self.assertIn("SETUP_FAILED", err)
        self.assertEqual(out.strip(), "", "a failure prints no success object")

    def test_the_window_expiring_returns_the_job_id_as_unconfirmed(self):
        transport, recorder = self.transport(
            {"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID, "status": "PENDING"})
        code, out, err = self.run_cli(self.base(wait="10", extra=["--interval", "1"]), transport)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["job_id"], JOB_ID)
        self.assertEqual(payload["receipt"], "UNCONFIRMED")
        # Submission happened exactly once: an unconfirmed receipt never resubmits.
        self.assertEqual(sum(1 for p in recorder.payloads if p["action"] == "run"), 1)

    def test_a_zero_wait_skips_the_check_without_polling(self):
        transport, recorder = self.transport({"ok": True, "job_id": JOB_ID,
                                              "command_id": COMMAND_ID})
        code, out, _ = self.run_cli(self.base(wait="0"), transport)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["receipt"], "UNCONFIRMED")
        self.assertEqual(self.clock.slept, [])
        self.assertEqual([p["action"] for p in recorder.payloads], ["run"])

    def test_the_wait_never_exceeds_the_requested_seconds(self):
        transport, _ = self.transport(
            {"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID, "status": "PENDING"})
        self.run_cli(self.base(wait="10", extra=["--interval", "3"]), transport)
        self.assertLessEqual(sum(self.clock.slept), 10.0 + 1e-9)
        self.assertGreater(len(self.clock.slept), 0)

    def test_the_detach_wait_default_is_ten_seconds(self):
        parser = ec2_cli.build_parser()
        subparsers = next(a for a in parser._actions
                          if isinstance(a, argparse._SubParsersAction))
        run = subparsers.choices["run"]
        action = next(a for a in run._actions if "--detach-wait" in a.option_strings)
        self.assertEqual(action.default, 10.0)
        self.assertEqual(ec2_cli.DETACH_WAIT_SECONDS, 10.0)


# -- Finding #2: workspace-aware readiness ---------------------------------


class WorkspaceReadinessTests(unittest.TestCase):
    def test_a_legacy_host_reports_unknown_for_both_workspaces(self):
        for workspace in ("home", "astrid"):
            with self.subTest(workspace=workspace):
                verdict = fleet.workspace_readiness(INSTANCE_ID, workspace, {"ok": True})
                self.assertEqual(verdict["state"], "UNKNOWN")
                self.assertEqual(verdict["workspace"], workspace)

    def test_a_missing_or_non_mapping_reply_is_unknown(self):
        for reply in (None, "not-a-mapping", []):
            with self.subTest(reply=reply):
                self.assertEqual(fleet.workspace_readiness(INSTANCE_ID, "astrid", reply)["state"],
                                 "UNKNOWN")

    def test_workspace_evidence_is_normalised(self):
        cases = [
            ({"workspaces": {"astrid": "READY"}}, "READY"),
            ({"workspaces": {"astrid": "not_ready"}}, "NOT_READY"),
            ({"workspaces": {"astrid": {"state": "READY", "stage": "checkout"}}}, "READY"),
            ({"workspace": "astrid", "readiness": "READY"}, "READY"),
            ({"readiness": True}, "READY"),
            ({"readiness": False}, "NOT_READY"),
        ]
        for reply, expected in cases:
            with self.subTest(reply=reply):
                self.assertEqual(fleet.workspace_readiness(INSTANCE_ID, "astrid", reply)["state"],
                                 expected)

    def test_transport_readiness_is_never_read_as_workspace_evidence(self):
        # ``ready`` is whether the *host* can take a job, not whether the
        # astrid checkout is present: a transport-ready host is not proof the
        # workspace exists, so the verdict stays UNKNOWN.
        for reply in ({"ready": True}, {"ready": False}):
            with self.subTest(reply=reply):
                self.assertEqual(fleet.workspace_readiness(INSTANCE_ID, "astrid", reply)["state"],
                                 "UNKNOWN")

    def test_evidence_for_another_workspace_does_not_leak(self):
        reply = {"workspaces": {"home": "READY"}}
        self.assertEqual(fleet.workspace_readiness(INSTANCE_ID, "astrid", reply)["state"],
                         "UNKNOWN")
        self.assertEqual(fleet.workspace_readiness(INSTANCE_ID, "home", reply)["state"], "READY")

    def test_an_unknown_workspace_name_is_refused(self):
        with self.assertRaises(fleet.ValidationError):
            fleet.workspace_readiness(INSTANCE_ID, "/work", {"ok": True})

    def test_ready_workspace_reports_beside_unchanged_transport_readiness(self):
        transport = fleet.Ec2FleetTransport(config(), invoker=Scripted([
            {"ok": True, "ready": True, "workspaces": {"astrid": "READY"}}]))
        result = transport.ready_workspace(INSTANCE_ID, "astrid")
        self.assertEqual(result["state"], "READY")
        # Transport readiness itself is untouched by the workspace probe.
        self.assertTrue(transport.ready(INSTANCE_ID)["ready"])

    def test_the_cli_ready_command_reports_workspace_readiness_beside_transport(self):
        # A transport-ready host with no workspace evidence: the transport verdict
        # is unchanged and the workspace verdict is UNKNOWN, no redeploy needed.
        recorder = Scripted([{"ok": True, "ready": True}])
        transport = fleet.Ec2FleetTransport(config(), invoker=recorder)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ec2_cli.main(["ready", "--instance-id", INSTANCE_ID,
                                 "--workspace", "astrid"], transport=transport)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ready"])
        self.assertEqual(payload["workspace_readiness"]["state"], "UNKNOWN")

    def test_the_cli_ready_command_without_a_workspace_is_unchanged(self):
        recorder = Scripted([{"ok": True, "ready": True}])
        transport = fleet.Ec2FleetTransport(config(), invoker=recorder)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ec2_cli.main(["ready", "--instance-id", INSTANCE_ID], transport=transport)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), {"ok": True, "ready": True})


# -- Finding #1: the launcher surface never carries execution authority -----


class NoResubmitTests(unittest.TestCase):
    def test_an_unconfirmed_receipt_sends_exactly_one_run(self):
        recorder = Scripted([{"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID}])
        transport = fleet.Ec2FleetTransport(config(), invoker=recorder)
        clock = FakeClock()
        with patch.object(ec2_cli, "time", clock), contextlib.redirect_stdout(io.StringIO()):
            ec2_cli.main(["run", "--instance-id", INSTANCE_ID, "--prompt", "hi",
                          "--model", "X", "--minutes", "30", "--workspace", "home",
                          "--detach", "--detach-wait", "10", "--interval", "1"], transport=transport)
        self.assertEqual(sum(1 for p in recorder.payloads if p["action"] == "run"), 1)


if __name__ == "__main__":  # pragma: no cover - run through unittest
    unittest.main()
