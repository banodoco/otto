"""Offline regression tests for worker lifetime budgets and next-wake recovery (#646).

Covers the R19 25-minute SIGTERM recurrence (RM#22/8150545159, 8151513897,
8151615280, 8151648108, 8152509768):
- outer supervisor deadline shorter than inner tool budget, including setup
  delays leaving less than the minimum safe worker time (refused early, never
  rounded up past the supervisor deadline);
- pre-proof checkpoint gate requiring both a durable checkpoint and remaining
  supervisor time covering proof plus drain reserve;
- authorized pickup vs first tool output and silent model-mismatch rejection;
- normal parent disposal with outstanding unawaited child tasks;
- supervisor-side terminal timeout/abort capture when the worker cannot upload;
- single-writer fresh-session recovery on the next wake with preserved
  checkpoint and zero overlapping launches or duplicate posts.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
DEPLOY_AWS = ROOT / "deploy" / "aws"
if str(DEPLOY_AWS) not in sys.path:
    sys.path.insert(0, str(DEPLOY_AWS))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from driver import ec2_cli  # noqa: E402
from driver import ec2_fleet_transport as fleet  # noqa: E402
from driver.ec2_task_driver import Ec2TaskDriverTransport  # noqa: E402
from driver.errors import InvalidIntent  # noqa: E402
from driver.job_store import JobRecord, JobStore  # noqa: E402

INSTANCE_ID = "i-0329d7a543e566939"
JOB_1 = "ec8a17bd7159448ebab8e6f65c81bd04"
JOB_2 = "8f0b2100000000000000000000000002"
CMD_1 = "11111111-2222-3333-4444-555555555555"
CMD_2 = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


class _StubFleet:
    """Minimal offline Ec2FleetTransport double for CLI and driver tests."""

    def __init__(self, *, submit_replies: list[Mapping[str, Any]] | None = None,
                 poll_replies: list[Mapping[str, Any]] | None = None) -> None:
        self.submit_replies = list(submit_replies or [])
        self.poll_replies = list(poll_replies or [])
        self.submitted: list[dict[str, Any]] = []
        self.polled: list[tuple[str, str, str]] = []

    def submit_job(self, **kwargs: Any) -> Mapping[str, Any]:
        self.submitted.append(dict(kwargs))
        if self.submit_replies:
            return self.submit_replies.pop(0)
        return {"job_id": kwargs.get("job_id") or JOB_1, "command_id": CMD_1, "status": "Pending"}

    def poll_result(self, job_id: str, instance_id: str, command_id: str) -> Mapping[str, Any]:
        self.polled.append((job_id, instance_id, command_id))
        if self.poll_replies:
            return self.poll_replies.pop(0)
        return {"job_id": job_id, "status": "InProgress"}


class RemainingBudgetTests(unittest.TestCase):
    """Outer timeout vs inner tool budget and setup-delay refusal (#646)."""

    def test_outer_25m_lease_clamps_longer_inner_budget(self):
        # 25m lease = 1500s; 15% reserve = 225s -> 1275s worker budget even when
        # the inner tool requests 1800s (the Motion 1,499.948s failure mode).
        remaining = fleet.compute_remaining_job_timeout(25, 0.0, requested_timeout=1800.0)
        self.assertEqual(remaining, 1275.0)

    def test_setup_delay_deducts_from_worker_budget_and_exports_env(self):
        # 25m lease, 632s setup/pickup delay (matching PG 125/R1.14 10m32s pickup):
        # 1500 - 225 reserve - 632 setup = 643s (< 1500s outer deadline).
        env = fleet.worker_deadline_env(25, started_epoch=1_700_000_000, setup_elapsed_seconds=632.0)
        self.assertEqual(env["OMP_JOB_TIMEOUT"], "643")
        self.assertEqual(env["OMP_JOB_OUTER_DEADLINE_EPOCH"], str(1_700_000_000 + 1500))
        self.assertEqual(env["OMP_JOB_DEADLINE_EPOCH"], str(1_700_000_000 + 632 + 643))
        self.assertLess(int(env["OMP_JOB_DEADLINE_EPOCH"]), int(env["OMP_JOB_OUTER_DEADLINE_EPOCH"]))

    def test_setup_delay_leaving_below_min_safe_refuses_never_rounds_up(self):
        # 10m lease = 600s; 15% reserve = 90s -> 510s usable. A 460s setup delay
        # leaves only 50s (< 60s safe floor) and must refuse rather than round up.
        with self.assertRaises(fleet.ValidationError) as ctx:
            fleet.worker_deadline_env(10, started_epoch=1_700_000_000, setup_elapsed_seconds=460.0)
        self.assertIn("refuse or hand off early", str(ctx.exception))

    def test_pre_proof_gate_requires_checkpoint_and_budget_for_proof_plus_drain(self):
        no_ckpt = fleet.check_pre_proof_budget(900.0, 400.0, drain_reserve_seconds=120.0, checkpoint_ref="")
        self.assertFalse(no_ckpt["proceed"])
        self.assertEqual(no_ckpt["action"], "checkpoint_required")

        tight = fleet.check_pre_proof_budget(480.0, 400.0, drain_reserve_seconds=120.0, checkpoint_ref="task/142/R1.14@abc1234")
        self.assertFalse(tight["proceed"])
        self.assertEqual(tight["action"], "handoff")
        self.assertEqual(tight["checkpoint_ref"], "task/142/R1.14@abc1234")

        ok = fleet.check_pre_proof_budget(600.0, 400.0, drain_reserve_seconds=120.0, checkpoint_ref="task/142/R1.14@abc1234")
        self.assertTrue(ok["proceed"])
        self.assertEqual(ok["action"], "proceed")

    def test_task_driver_refuses_starved_launch_before_calling_fleet(self):
        stub = _StubFleet()
        adapter = Ec2TaskDriverTransport(stub)  # type: ignore[arg-type]
        with self.assertRaises(InvalidIntent):
            adapter.run_task(
                cluster=INSTANCE_ID,
                task_definition="worker",
                client_token="tok-1",
                count=1,
                launch_type="EC2",
                started_by="supervisor",
                tags={},
                overrides={
                    "model": "anthropic/claude-sonnet-4-6",
                    "prompt": "do bounded work",
                    "minutes": 10,
                    "setup_elapsed": 480.0,
                },
            )
        self.assertEqual(stub.submitted, [])


class SupervisorRecoveryTests(unittest.TestCase):
    """Durable checkpoint, model check, parent disposal, and single-writer recovery (#646)."""

    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.store_path = Path(self._dir.name) / "jobs.json"
        self.store = JobStore(self.store_path)

    def test_v1_minimal_record_roundtrip_remains_compatible(self):
        raw = JobRecord(job_id=JOB_1, model="m", provider="omp")
        self.assertEqual(
            raw.to_dict(),
            {"job_id": JOB_1, "model": "m", "provider": "omp", "instance_id": "", "workspace": "", "started": ""},
        )
        self.store.record(raw)
        loaded = self.store.get(JOB_1)
        self.assertEqual(loaded, raw)

    def test_first_tool_output_rejects_silent_model_mismatch(self):
        self.store.record(JobRecord(
            job_id=JOB_1,
            model="anthropic/claude-sonnet-4-6",
            provider="omp",
            instance_id=INSTANCE_ID,
            task_id="125/R1.14",
            writer_id="pg-writer-1",
            started="2026-12-28T13:14:56Z",
            deadline_epoch=1_798_465_196,
        ))
        with self.assertRaises(ValueError) as ctx:
            self.store.record_first_output(
                JOB_1,
                at="2026-12-28T13:25:28Z",
                actual_model="modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216:high",
            )
        self.assertIn("model mismatch", str(ctx.exception))

        ok = self.store.record_first_output(
            JOB_1,
            at="2026-12-28T13:25:28Z",
            actual_model="anthropic/claude-sonnet-4-6",
            log_ref="s3://bucket/jobs/ec8a/messages.jsonl",
            remaining_budget_s=643.0,
        )
        self.assertEqual(ok.first_tool_output_at, "2026-12-28T13:25:28Z")
        self.assertEqual(ok.actual_model, "anthropic/claude-sonnet-4-6")

    def test_parent_disposed_with_outstanding_children_captures_terminal_and_recovers(self):
        # Motion 11:50Z pattern: parent disposed normally while child tasks aborted
        # without any tool calls.
        self.store.record(JobRecord(
            job_id=JOB_1,
            model="anthropic/claude-sonnet-4-6",
            provider="omp",
            instance_id=INSTANCE_ID,
            command_id=CMD_1,
            task_id="142/R1.14a",
            writer_id="motion-w1",
            started="2026-12-28T11:50:20Z",
            deadline_epoch=1_798_460_120,
        ))
        self.store.record_terminal(
            JOB_1,
            status="ParentDisposed",
            reason="parent disposed normally while child tasks were unawaited",
            at="2026-12-28T11:50:30Z",
            upload_failed=True,
            log_ref="redacted://motion/115030.log",
        )
        verdict = self.store.reconcile_for_wake("142/R1.14a", next_writer_id="motion-w2")
        self.assertEqual(verdict["action"], "recover")
        self.assertTrue(verdict["allow_launch"])
        self.assertEqual(verdict["terminal_status"], "ParentDisposed")
        self.assertTrue(verdict["upload_failed"])
        self.assertEqual(verdict["first_tool_output_at"], "")
        self.assertEqual(verdict["writer_id"], "motion-w2")

    def test_timeout_without_upload_blocks_overlap_while_live_then_recovers_checkpoint(self):
        self.store.record(JobRecord(
            job_id=JOB_1,
            model="anthropic/claude-sonnet-4-6",
            provider="omp",
            instance_id=INSTANCE_ID,
            command_id=CMD_1,
            task_id="142/R1.11",
            writer_id="motion-w1",
            started="2026-12-28T11:16:26Z",
            deadline_epoch=1_798_458_086,
            remaining_budget_s=1275.0,
        ))
        self.store.record_first_output(
            JOB_1,
            at="2026-12-28T11:17:10Z",
            actual_model="anthropic/claude-sonnet-4-6",
            log_ref="redacted://motion/ec8a.log",
        )
        self.store.record_checkpoint(
            JOB_1,
            checkpoint_ref="task/142/R1.11@deadbeef",
            at="2026-12-28T11:33:05Z",
            remaining_budget_s=310.0,
        )

        # 1) Start-only/running receipt with no poll confirmation -> unresolved (no overlap).
        unresolved = self.store.reconcile_for_wake("142/R1.11", next_writer_id="motion-w2")
        self.assertEqual(unresolved["action"], "unresolved")
        self.assertFalse(unresolved["allow_launch"])

        # 2) Live InProgress poll before outer deadline -> wait (single writer holds lock).
        waiting = self.store.reconcile_for_wake(
            "142/R1.11",
            poll_result={"status": "InProgress"},
            now_epoch=1_798_457_500,
            next_writer_id="motion-w2",
        )
        self.assertEqual(waiting["action"], "wait")
        self.assertFalse(waiting["allow_launch"])

        # 3) Outer supervisor deadline elapses while worker SIGTERM prevented upload ->
        # supervisor captures TimedOut + upload_failed=True and preserves checkpoint.
        recover = self.store.reconcile_for_wake(
            "142/R1.11",
            poll_result=None,
            now_epoch=1_798_458_087,
            next_writer_id="motion-w2",
            at="2026-12-28T11:41:27Z",
        )
        self.assertEqual(recover["action"], "recover")
        self.assertTrue(recover["allow_launch"])
        self.assertEqual(recover["terminal_status"], "TimedOut")
        self.assertTrue(recover["upload_failed"])
        self.assertEqual(recover["checkpoint_ref"], "task/142/R1.11@deadbeef")
        self.assertEqual(recover["writer_id"], "motion-w2")

        # 4) Fresh-session writer launches JOB_2 and finishes Success -> subsequent wake
        # sees completed and refuses duplicate launch / post.
        self.store.record(JobRecord(
            job_id=JOB_2,
            model="anthropic/claude-sonnet-4-6",
            provider="omp",
            instance_id=INSTANCE_ID,
            command_id=CMD_2,
            task_id="142/R1.11",
            writer_id="motion-w2",
            started="2026-12-28T11:42:00Z",
            deadline_epoch=1_798_459_620,
            checkpoint_ref=recover["checkpoint_ref"],
        ))
        self.store.record_terminal(JOB_2, status="Success", at="2026-12-28T11:51:00Z")
        done = self.store.reconcile_for_wake("142/R1.11", next_writer_id="motion-w3")
        self.assertEqual(done["action"], "completed")
        self.assertFalse(done["allow_launch"])


class CliSingleWriterAndTerminalCaptureTests(unittest.TestCase):
    """End-to-end offline CLI checks for single-writer guard and terminal capture."""

    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.jobs_file = Path(self._dir.name) / "jobs.json"

    def _run_cli(self, argv: list[str], stub: _StubFleet | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ec2_cli.main(argv, transport=stub)  # type: ignore[arg-type]
        return code, out.getvalue(), err.getvalue()

    def test_cli_run_records_terminal_timeout_and_blocks_overlap_while_active(self):
        # First run finishes TimedOut with no output -> supervisor records upload_failed=True.
        stub1 = _StubFleet(
            submit_replies=[{"job_id": JOB_1, "command_id": CMD_1, "status": "Pending"}],
            poll_replies=[{"job_id": JOB_1, "status": "TimedOut"}],
        )
        code, stdout, stderr = self._run_cli([
            "run", "--instance-id", INSTANCE_ID, "--prompt", "bounded work",
            "--model", "anthropic/claude-sonnet-4-6", "--minutes", "25",
            "--workspace", "astrid", "--interval", "0", "--jobs-file", str(self.jobs_file),
            "--task-id", "142/R1.11", "--writer-id", "w1",
        ], stub1)
        self.assertEqual(code, 0, stderr)
        rec = JobStore(self.jobs_file).get(JOB_1)
        assert rec is not None
        self.assertEqual(rec.terminal_status, "TimedOut")
        self.assertTrue(rec.upload_failed)
        self.assertEqual(rec.remaining_budget_s, 1275.0)

        # Next wake reconciles cleanly via CLI -> recover allowed.
        code_r, out_r, err_r = self._run_cli([
            "reconcile-task", "--task-id", "142/R1.11", "--writer-id", "w2",
            "--jobs-file", str(self.jobs_file),
        ])
        self.assertEqual(code_r, 0, err_r)
        self.assertEqual(json.loads(out_r)["action"], "recover")

        # Launch second writer detached, then attempt overlapping third launch while
        # JOB_2 polls InProgress -> refused before calling submit_job.
        stub2 = _StubFleet(
            submit_replies=[{"job_id": JOB_2, "command_id": CMD_2, "status": "Pending"}],
            poll_replies=[{"job_id": JOB_2, "status": "InProgress"}],
        )
        code2, _, err2 = self._run_cli([
            "run", "--instance-id", INSTANCE_ID, "--prompt", "recover work",
            "--model", "anthropic/claude-sonnet-4-6", "--minutes", "25",
            "--workspace", "astrid", "--detach", "--detach-wait", "0",
            "--jobs-file", str(self.jobs_file), "--task-id", "142/R1.11", "--writer-id", "w2",
        ], stub2)
        self.assertEqual(code2, 0, err2)
        self.assertEqual(len(stub2.submitted), 1)

        code3, _, err3 = self._run_cli([
            "run", "--instance-id", INSTANCE_ID, "--prompt", "duplicate wake",
            "--model", "anthropic/claude-sonnet-4-6", "--minutes", "25",
            "--workspace", "astrid", "--detach", "--detach-wait", "0",
            "--jobs-file", str(self.jobs_file), "--task-id", "142/R1.11", "--writer-id", "w3",
        ], stub2)
        self.assertEqual(code3, 2)
        self.assertIn("refusing overlapping launch", err3)
        self.assertEqual(len(stub2.submitted), 1)

    def test_cli_run_refuses_starved_setup_delay_before_submit(self):
        stub = _StubFleet()
        code, _, err = self._run_cli([
            "run", "--instance-id", INSTANCE_ID, "--prompt", "late start",
            "--model", "anthropic/claude-sonnet-4-6", "--minutes", "10",
            "--setup-elapsed", "470", "--workspace", "astrid",
            "--detach", "--detach-wait", "0", "--jobs-file", str(self.jobs_file),
        ], stub)
        self.assertEqual(code, 2)
        self.assertIn("refuse or hand off early", err)
        self.assertEqual(stub.submitted, [])


if __name__ == "__main__":
    unittest.main()
