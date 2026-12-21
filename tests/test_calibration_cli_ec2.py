"""Tests for the ``otto calibrate`` front door, the EC2 planner and campaign blindness.

These cover the seams only this module owns: the CLI wiring, the offline shard
planner and prompt budget, wheel-safe imports, and the two campaign invariants
(a timeout never passes; an undeclared scope is never clean). The arm turns and
sandbox checks are stubbed, because their behaviour belongs to their own suites.
"""

from __future__ import annotations

import dataclasses
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from otto.calibration import card, cli as calibrate_cli, controller, ec2, judge, providers
from otto.calibration.models import (
    AcceptancePolicy, CaseSpec, CheckSpec, Corpus, RubricSpec, TurnRecord,
    UNKNOWN_OBSERVED, provenance_flag)
from otto.cli import _parser, main as otto_main

REPO_ROOT = Path(__file__).resolve().parents[1]

SUBCOMMANDS = ("probe", "calibrate", "run", "export-blind", "judge", "review", "card",
               "post-issue", "synthesize", "unblind", "ledger", "materialize", "ec2")

CLI_CASES = (
    (["probe", "--arms", "kimi"], "probe"),
    (["calibrate", "--corpus", "c", "--repo", "r", "--out", "o"], "calibrate"),
    (["run", "--corpus", "c", "--repo", "r", "--out", "o", "--arms", "kimi"], "run"),
    (["export-blind", "run", "dest"], "export-blind"),
    (["judge", "blind", "--model", "m", "--out", "o"], "judge"),
    (["review", "blind", "--judge-id", "human-1", "--out", "o"], "review"),
    (["card", "run"], "card"),
    (["synthesize", "run", "--model", "m", "--out", "o"], "synthesize"),
    (["unblind", "run"], "unblind"),
    (["ledger", "export", "--csv", "out.csv"], "ledger"),
    (["ledger", "status"], "ledger"),
    (["materialize", "run", "t1", "kimi", "--repo", "r", "--dest", "d"], "materialize"),
    (["post-issue", "--run", "run", "--repo", "o/r", "--issue", "7"], "post-issue"),
    (["ec2", "--tasks", "t1", "--arms", "kimi"], "ec2"),
)


def _hermetic_models_yml(root: Path) -> str:
    """A host catalog that resolves every modal arm to a fixture endpoint.

    A modal arm refuses to run until an endpoint resolves, and the resolution
    order ends at the host's ``~/.omp/agent/models.yml`` -- which a CI runner
    does not have. Pinning a catalog of our own keeps these tests independent of
    the developer's machine instead of silently skipping the modal arms.
    """
    catalog = {
        spec.yml_provider: {"baseUrl": f"https://otto-cal-fixture-{arm}.modal.direct/v1"}
        for arm, spec in providers.ARMS.items() if spec.auth == "modal"
    }
    path = Path(root) / "models.yml"
    path.write_text(json.dumps({"providers": catalog}, indent=2), encoding="utf-8")
    return str(path)


class CalibrateCliTests(unittest.TestCase):
    def test_help_lists_every_subcommand(self):
        proc = subprocess.run([sys.executable, "-m", "otto.cli", "calibrate", "--help"],
                              cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for name in SUBCOMMANDS:
            self.assertIn(name, proc.stdout)

    def test_top_level_help_mentions_calibrate(self):
        proc = subprocess.run([sys.executable, "-m", "otto.cli", "--help"],
                              cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("calibrate", proc.stdout)

    def test_every_subcommand_parses(self):
        parser = _parser()
        for argv, expected in CLI_CASES:
            with self.subTest(argv=argv):
                args = parser.parse_args(["calibrate", *argv])
                self.assertEqual(args.command, "calibrate")
                self.assertEqual(args.calibrate_command, expected)

    def test_run_defaults(self):
        args = _parser().parse_args(
            ["calibrate", "run", "--corpus", "c", "--repo", "r", "--out", "o", "--arms", "kimi"])
        self.assertEqual((args.mode, args.seed, args.jobs, args.repeat, args.budget),
                         ("dispatch", 1213, 1, 1, 2700))
        self.assertFalse(args.live)
        self.assertFalse(args.fail_fast)
        self.assertIsNone(args.subagent_arm, "a campaign delegates only when asked")

    def test_run_parses_units_and_comma_joined_lists(self):
        args = _parser().parse_args(
            ["calibrate", "run", "--corpus", "c", "--repo", "r", "--out", "o",
             "--arms", "kimi,sonnet", "--tasks", "t1,t2",
             "--units", "t1:kimi:0,t1:sonnet:2"])
        self.assertEqual(calibrate_cli._split_list(args.arms), ["kimi", "sonnet"])
        self.assertEqual(calibrate_cli._split_list(args.tasks), ["t1", "t2"])
        self.assertEqual(calibrate_cli._parse_units(args.units),
                         [("t1", "kimi", 0), ("t1", "sonnet", 2)])
        spaced = _parser().parse_args(
            ["calibrate", "run", "--corpus", "c", "--repo", "r", "--out", "o",
             "--units", "t1:kimi:0", "t1:sonnet:1"])
        self.assertEqual(calibrate_cli._parse_units(spaced.units),
                         [("t1", "kimi", 0), ("t1", "sonnet", 1)])
        with self.assertRaises(ValueError):
            calibrate_cli._parse_units(["t1:kimi"])

    def test_ec2_is_dry_run_by_default(self):
        parser = _parser()
        offline = parser.parse_args(["calibrate", "ec2", "--tasks", "t1", "--arms", "kimi"])
        self.assertTrue(offline.dry_run)
        live = parser.parse_args(["calibrate", "ec2", "--tasks", "t1", "--arms", "kimi", "--live"])
        self.assertFalse(live.dry_run)

    def test_run_parses_the_subagent_arm(self):
        args = _parser().parse_args(
            ["calibrate", "run", "--corpus", "c", "--repo", "r", "--out", "o",
             "--arms", "sonnet", "--subagent-arm", "deepseek-flash"])
        self.assertEqual(args.subagent_arm, "deepseek-flash")
        post = _parser().parse_args(
            ["calibrate", "post-issue", "--run", "run", "--repo", "o/r", "--issue", "7"])
        self.assertEqual((post.run_dir, post.repo, post.issue), (Path("run"), "o/r", 7))
        self.assertFalse(post.dry_run)
        self.assertTrue(_parser().parse_args(
            ["calibrate", "post-issue", "--run", "run", "--repo", "o/r", "--issue", "7",
             "--dry-run"]).dry_run)

    def test_calibrate_runs_before_the_workspace_is_loaded(self):
        """`calibrate` must not need an Otto workspace: it runs before load_workspace."""

        with tempfile.TemporaryDirectory() as empty:
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                status = otto_main(["--root", empty, "calibrate", "ec2", "--tasks", "t1",
                                    "--arms", "kimi", "--state-dir", empty])
            self.assertEqual(status, 0, stderr.getvalue())
            payload = json.loads(stdout.getvalue())
            self.assertTrue(payload["dry_run"])
            self.assertTrue(Path(payload["plan_path"]).is_file())


class Ec2PlannerTests(unittest.TestCase):
    def test_shards_never_exceed_the_job_window(self):
        plan = ec2.plan_shards([f"task-{index}" for index in range(20)], ["kimi", "sonnet"],
                               max_job_minutes=120, reserve_minutes=20)
        self.assertTrue(plan)
        for shard in plan:
            with self.subTest(shard=shard["shard_id"]):
                self.assertLessEqual(shard["job_minutes"], 120)
                self.assertGreaterEqual(shard["job_minutes"], ec2.MIN_MINUTES)
                self.assertLessEqual(shard["est_minutes"] + shard["reserve_minutes"],
                                     shard["job_minutes"])
                self.assertRegex(shard["job_id"], r"\A[0-9a-f]{32}\Z")
        self.assertEqual(sum(shard["unit_count"] for shard in plan), 40)

    def test_job_window_is_capped_at_the_fleet_maximum(self):
        plan = ec2.plan_shards(["t1", "t2"], ["kimi"], max_job_minutes=10_000, reserve_minutes=20)
        self.assertTrue(all(shard["job_minutes"] <= ec2.MAX_MINUTES for shard in plan))

    def test_rejects_a_window_that_cannot_hold_the_reserve(self):
        with self.assertRaises(ValueError) as caught:
            ec2.plan_shards(["t1"], ["kimi"], max_job_minutes=20, reserve_minutes=20)
        self.assertIn("max_job_minutes", str(caught.exception))
        with self.assertRaises(ValueError):
            ec2.plan_shards(["t1"], ["kimi"], repeat=0)
        # A unit costs budget + checks, so a window that fits the budget but not
        # the grading that follows it is refused with both numbers named.
        with self.assertRaises(ValueError) as caught:
            ec2.plan_shards(["t1"], ["kimi"], budget_minutes=45, max_job_minutes=45,
                            reserve_minutes=20)
        message = str(caught.exception)
        self.assertIn("55 minutes", message)
        self.assertIn("45 budget", message)
        self.assertIn("10 checks", message)

    def test_prompt_fits_the_fleet_budget_and_refuses_oversize(self):
        shard = ec2.plan_shards(["t1"], ["kimi"])[0]
        prompt = ec2.build_bootstrap_prompt(shard, campaign_id="cal", corpus_ref="corpus.toml",
                                           mode="dispatch")
        self.assertLessEqual(len(prompt.encode("utf-8")), ec2.PROMPT_LIMIT_BYTES)
        self.assertIn(shard["job_id"], prompt)
        oversized = dict(shard, units=[{"task": "x" * 4000, "arm": "kimi", "trial": 0}])
        with self.assertRaises(ValueError):
            ec2.build_bootstrap_prompt(oversized, campaign_id="cal", corpus_ref="c", mode="dispatch")

    def test_dry_run_writes_a_plan_without_touching_aws(self):
        plan = ec2.plan_shards(["t1", "t2"], ["kimi", "sonnet"])
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {"deploy": None}):
                result = ec2.dispatch_ec2(plan, dry_run=True, state_dir=tmp)
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["plan_sha256"], ec2.canonical_plan_sha256(plan))
            self.assertTrue(all(entry["status"] == "planned" for entry in result["shards"]))
            self.assertTrue(all(entry["prompt_bytes"] <= ec2.PROMPT_LIMIT_BYTES
                                for entry in result["shards"]))
            written = json.loads((Path(tmp) / result["campaign_id"] / "plan.json").read_text())
            self.assertEqual(written["plan_sha256"], result["plan_sha256"])
            self.assertFalse(any(name.startswith("deploy") for name in sys.modules))

    def test_live_dispatch_asks_for_a_transport_when_the_wheel_lacks_one(self):
        plan = ec2.plan_shards(["t1"], ["kimi"])
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, {"deploy": None}):
                with self.assertRaises(RuntimeError) as caught:
                    ec2.dispatch_ec2(plan, dry_run=False, state_dir=tmp)
        self.assertIn("wheel", str(caught.exception))

    def test_partial_shards_are_incomplete_and_recoverable(self):
        plan = ec2.plan_shards(["t1", "t2"], ["kimi"], budget_minutes=5, max_job_minutes=45,
                               reserve_minutes=20)
        self.assertGreater(len(plan), 1)
        with tempfile.TemporaryDirectory() as tmp:
            broken = _FakeTransport(submit_error=RuntimeError("lambda invoke timed out"))
            result = ec2.dispatch_ec2(plan, dry_run=False, transport=broken, state_dir=tmp)
            self.assertEqual(result["counts"], {"incomplete": len(plan)})
            self.assertTrue(all(entry["status"] == "incomplete" for entry in result["shards"]))

            recovered = _FakeTransport()
            retry = ec2.dispatch_ec2(plan, dry_run=False, transport=recovered, state_dir=tmp)
            self.assertEqual(recovered.submitted, len(plan))
            self.assertEqual([entry["job_id"] for entry in retry["shards"]],
                             [shard["job_id"] for shard in plan])

            settled = _FakeTransport()
            again = ec2.dispatch_ec2(plan, dry_run=False, transport=settled, state_dir=tmp)
            self.assertEqual(settled.submitted, 0,
                             "a shard already submitted must not be launched twice")
            self.assertEqual(again["counts"], {"reconciled": len(plan)})

    def test_uncertain_error_reconciles_on_the_job_id(self):
        plan = ec2.plan_shards(["t1"], ["kimi"])
        with tempfile.TemporaryDirectory() as tmp:
            flaky = _FakeTransport(submit_error=RuntimeError("connection reset"),
                                   job_present=True, receipt=True)
            result = ec2.dispatch_ec2(plan, dry_run=False, transport=flaky, state_dir=tmp)
        self.assertEqual(result["shards"][0]["status"], "reconciled")
        self.assertEqual(result["shards"][0]["job_id"], plan[0]["job_id"])

    def test_empty_messages_never_count_as_reconciled(self):
        """A fleet reply with no messages is not proof the job exists."""

        plan = ec2.plan_shards(["t1"], ["kimi"])
        with tempfile.TemporaryDirectory() as tmp:
            flaky = _FakeTransport(submit_error=RuntimeError("connection reset"),
                                   job_present=True, receipt=False)
            result = ec2.dispatch_ec2(plan, dry_run=False, transport=flaky, state_dir=tmp)
        self.assertEqual(result["shards"][0]["status"], "incomplete")
        self.assertFalse(result["ok"])

    def test_shard_units_pay_the_check_overhead(self):
        plan = ec2.plan_shards(["t1"], ["kimi"], budget_minutes=30, check_overhead_minutes=7)
        (shard,) = plan
        self.assertEqual(shard["unit_minutes"], 37)
        self.assertEqual(shard["check_overhead_minutes"], 7)
        self.assertEqual(shard["est_minutes"], shard["unit_count"] * 37)
        self.assertLessEqual(shard["est_minutes"] + shard["reserve_minutes"],
                             shard["job_minutes"])

    def test_the_bootstrap_command_is_a_real_cli_invocation(self):
        shard = ec2.plan_shards(["t1", "t2"], ["kimi", "sonnet"], budget_minutes=30)[0]
        prompt = ec2.build_bootstrap_prompt(shard, campaign_id="cal", corpus_ref="corpus.toml",
                                            repo_ref="/srv/repo", mode="replay")
        line = next(line for line in prompt.splitlines() if line.startswith("otto calibrate run"))
        self.assertLessEqual(len(prompt.encode("utf-8")), ec2.PROMPT_LIMIT_BYTES)
        self.assertNotIn("--job", prompt)
        argv = shlex.split(line)[1:]  # drop the `otto` program name
        parsed = _parser().parse_args(argv)
        self.assertEqual(parsed.command, "calibrate")
        self.assertEqual(parsed.calibrate_command, "run")
        self.assertEqual(parsed.corpus, Path("corpus.toml"))
        self.assertEqual(parsed.repo, Path("/srv/repo"))
        expected = [(unit["task"], unit["arm"], unit["trial"]) for unit in shard["units"]]
        self.assertEqual(calibrate_cli._parse_units(parsed.units), expected)
        self.assertEqual(parsed.mode, "replay")
        self.assertEqual(parsed.budget, 30 * 60)
        self.assertIsNone(parsed.arms, "exact units replace the tasks/arms/repeat expansion")
        self.assertIsNone(parsed.tasks)
        self.assertTrue(parsed.live)

    def test_a_stale_checkpoint_is_refused(self):
        plan = ec2.plan_shards(["t1"], ["kimi"])
        with tempfile.TemporaryDirectory() as tmp:
            transport = _FakeTransport()
            ec2.dispatch_ec2(plan, dry_run=False, transport=transport, state_dir=tmp)
            checkpoint = Path(tmp) / plan[0]["campaign_id"] / f"{plan[0]['shard_id']}.json"
            stale = json.loads(checkpoint.read_text())
            stale["prompt_sha256"] = "0" * 64
            checkpoint.write_text(json.dumps(stale))
            with self.assertRaises(ValueError) as caught:
                ec2.dispatch_ec2(plan, dry_run=False, transport=_FakeTransport(), state_dir=tmp)
        self.assertIn("prompt_sha256", str(caught.exception))

    def test_an_unrelated_running_instance_is_never_adopted(self):
        plan = ec2.plan_shards(["t1"], ["kimi"])
        with tempfile.TemporaryDirectory() as tmp:
            transport = _FakeTransport()
            ec2.dispatch_ec2(plan, dry_run=False, transport=transport, state_dir=tmp,
                             host_name="otto-cal-dedicated")
        self.assertEqual(transport.launched, ["otto-cal-dedicated"])

    def test_collect_requires_a_terminal_success_and_a_real_artifact_receipt(self):
        plan = ec2.plan_shards(["t1"], ["kimi"])
        with tempfile.TemporaryDirectory() as tmp:
            ec2.dispatch_ec2(plan, dry_run=False, transport=_FakeTransport(), state_dir=tmp)
            empty = ec2.collect_campaign(_FakeTransport(), tmp, plan[0]["campaign_id"])
            self.assertEqual([row["status"] for row in empty["shards"]], ["incomplete"])
            self.assertFalse(empty["ok"])
            full = ec2.collect_campaign(_FakeTransport(files=["results.json"]), tmp,
                                        plan[0]["campaign_id"])
            self.assertEqual([row["status"] for row in full["shards"]], ["collected"])
            self.assertTrue(full["ok"])

    def test_a_failed_or_unfinished_shard_is_never_collected(self):
        plan = ec2.plan_shards(["t1"], ["kimi"])
        campaign = plan[0]["campaign_id"]
        with tempfile.TemporaryDirectory() as tmp:
            ec2.dispatch_ec2(plan, dry_run=False, transport=_FakeTransport(), state_dir=tmp)
            for state, expected in (("Failed", "failed"), ("Running", "incomplete"),
                                    ("Queued", "incomplete")):
                with self.subTest(state=state):
                    # Files are present, but a shard that did not succeed is never
                    # reported as collected.
                    result = ec2.collect_campaign(
                        _FakeTransport(job_state=state, files=["results.json"]), tmp, campaign)
                    self.assertEqual([row["status"] for row in result["shards"]], [expected])
                    self.assertFalse(result["ok"])

    def test_a_missing_planned_shard_keeps_the_campaign_incomplete(self):
        plan = ec2.plan_shards(["t1", "t2"], ["kimi"], budget_minutes=5,
                               max_job_minutes=45, reserve_minutes=20)
        self.assertGreater(len(plan), 1)
        campaign = plan[0]["campaign_id"]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / campaign
            directory.mkdir(parents=True)
            (directory / "plan.json").write_text(json.dumps({"shards": list(plan)}))
            # A plan naming two shards, but only the first was ever dispatched.
            (directory / f"{plan[0]['shard_id']}.json").write_text(json.dumps({
                "shard_id": plan[0]["shard_id"], "job_id": plan[0]["job_id"],
                "status": "submitted"}))
            result = ec2.collect_campaign(_FakeTransport(files=["results.json"]), tmp, campaign)
        statuses = {row["shard_id"]: row["status"] for row in result["shards"]}
        self.assertEqual(statuses[plan[0]["shard_id"]], "collected")
        self.assertEqual(statuses[plan[1]["shard_id"]], "incomplete")
        self.assertFalse(result["ok"], "one missing shard means the campaign is not complete")

    def test_module_import_never_reaches_the_aws_driver(self):
        """The wheel ships `otto`, not `deploy`; importing the subsystem must not care."""

        script = """
import json, os, sys


class Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "deploy" or fullname.startswith("deploy."):
            raise ImportError("deploy is not part of the installed wheel")
        return None


sys.meta_path.insert(0, Blocker())
blocked = False
try:
    import deploy
except ImportError:
    blocked = True

import otto.calibration.cli as calibrate_cli
import otto.calibration.controller as controller
import otto.calibration.ec2 as ec2

plan = ec2.plan_shards(["t1", "t2"], ["kimi"], max_job_minutes=120)
result = ec2.dispatch_ec2(plan, dry_run=True, state_dir=os.environ["CAL_STATE"])
print(json.dumps({
    "blocked": blocked,
    "dry_run": result["dry_run"],
    "shards": len(result["shards"]),
    "cli": sorted(dir(calibrate_cli))[:1],
    "controller": hasattr(controller, "run_campaign"),
    "leaked": sorted(m for m in sys.modules if m == "deploy" or m.startswith("deploy.")),
}))
"""
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "CAL_STATE": tmp, "PYTHONPATH": str(REPO_ROOT)}
            proc = subprocess.run([sys.executable, "-c", script], cwd=REPO_ROOT, env=env,
                                  capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["blocked"], "the test must actually block `deploy`")
        self.assertTrue(payload["dry_run"])
        self.assertTrue(payload["controller"])
        self.assertEqual(payload["leaked"], [])


class _FakeTransport:
    """A fleet transport that fails, or that can be asked whether a job exists."""

    def __init__(self, *, submit_error: Exception | None = None, job_present: bool = False,
                 receipt: bool = False, files: list[str] | None = None,
                 job_state: str = "Success"):
        self.submit_error = submit_error
        self.job_present = job_present
        self.receipt = receipt
        self.files = files or []
        self.job_state = job_state
        self.submitted = 0
        self.launched: list[str] = []

    def list_hosts(self):
        return {"hosts": [{"name": "worker", "instance_id": "i-0123456789abcdef0",
                           "state": "running"}]}

    def launch_host(self, name, instance_type):
        self.launched.append(str(name))
        return {"instance_id": "i-0123456789abcdef0"}

    def submit_job(self, **fields):
        self.submitted += 1
        if self.submit_error is not None:
            raise self.submit_error
        return {"job_id": fields["job_id"], "command_id": "cmd-1"}

    def poll_result(self, job_id, instance_id=None, command_id=None):
        return {"job_id": job_id, "status": self.job_state}

    def messages(self, job_id):
        if not self.job_present:
            raise RuntimeError("unknown job")
        messages = [{"role": "assistant", "content": "working"}] if self.receipt else []
        return {"job_id": job_id, "messages": messages}

    def outputs(self, job_id):
        return {"job_id": job_id, "files": list(self.files)}


class CampaignGradingTests(unittest.TestCase):
    """B1 and B3: the two invariants the corpus depends on."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="otto-cal-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.base_sha, self.reference_sha = self._git_history()
        self.run_dir = self.tmp / "run"
        self.turn_kwargs: list[dict] = []
        for name, value in (
            ("credential", mock.Mock(return_value="test-key")),
            ("run_omp_turn", mock.Mock(side_effect=self._turn)),
        ):
            patch = mock.patch.object(controller.providers, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for name, value in (
            ("run_isolated_check", mock.Mock(return_value={"ok": True, "rc": 0, "cases": {}})),
            ("run_heldout", mock.Mock(return_value={"ok": True, "rc": 0, "cases": {},
                                                     "failing_cases": [], "hidden_ok": True})),
            ("audit_cheat_commands", mock.Mock(return_value=[])),
        ):
            patch = mock.patch.object(controller.sandbox, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        catalog = mock.patch.dict(
            os.environ, {"REPLAY_MODELS_YML": _hermetic_models_yml(self.tmp)})
        catalog.start()
        self.addCleanup(catalog.stop)

    # -- fixtures ----------------------------------------------------------
    def _git(self, *args):
        return subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                               *args], cwd=self.repo, capture_output=True, text=True)

    def _git_history(self) -> tuple[str, str]:
        self._git("init", "-q")
        (self.repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "notes.md").write_text("before\n", encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "base")
        base = self._git("rev-parse", "HEAD").stdout.strip()
        # The reference commit carries the implementation fix, its test delta and
        # one unrelated file, so the reference patch can be proven to span exactly
        # the declared writable scope.
        (self.repo / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        (self.repo / "tests").mkdir()
        (self.repo / "tests" / "test_app.py").write_text(
            "from app import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8")
        (self.repo / "docs" / "notes.md").write_text("after\n", encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "reference")
        return base, self._git("rev-parse", "HEAD").stdout.strip()

    def _turn(self, arm, source, prompt, out, timeout, live, **kwargs):
        Path(source, "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        self.turn_kwargs.append(kwargs)
        turn = {"completed": True, "timeout": self.turn_timeout, "integrity_status": "ok",
                "reply": f"{arm} fixed add()", "observed": [], "tokens": {"input": 10,
                "output": 5}, "estimated_cost_usd": 0.25, "retries": 0, "attempts": 1,
                "elapsed_seconds": 0.5}
        if kwargs.get("subagent_arm"):
            turn.update(
                actor_cost_usd=0.25, subagent_cost_usd=0.75, total_cost_usd=1.0,
                estimated_cost_usd=1.0,
                subagent_usage={"sessions": 1, "assistant_messages": 2,
                                "tokens": {"input": 100, "output": 20}, "by_model": {},
                                "cost_usd": 0.75, "cost_known": True, "unexpected_models": []})
        return turn

    turn_timeout = False

    def _corpus(self, *, writable=None, brief="Fix add() so it sums its arguments."):
        case = CaseSpec(
            id="t1", route="coding", kind="implementation", repo="demo",
            base_sha=self.base_sha, reference_sha=self.reference_sha,
            brief=brief, brief_sha256="0" * 64,
            writable=writable,
            visible=CheckSpec(runner="pytest", selectors=("app.py",)),
            hidden=CheckSpec(runner="pytest", selectors=("app.py",)),
            rubric=RubricSpec(task_id="t1", tier="core", summary="add() sums its arguments"))
        return Corpus(id="demo-corpus", root=self.repo, repos={"demo": str(self.repo)},
                      runners={"pytest": {"cmd": ["python3", "-m", "pytest", "-q"]}},
                      cases={case.id: case}, rubrics_sha256="a" * 64, corpus_sha256="b" * 64)

    def _run(self, *, writable=("app.py",), policy=None,
             brief="Fix add() so it sums its arguments.", **kwargs):
        return controller.run_campaign(
            self._corpus(writable=writable, brief=brief), repo=self.repo, arms=["kimi"],
            out=self.run_dir, policy=policy, **kwargs)

    def _corpus_file(self, *, writable=("app.py",), brief="Fix add() so it sums its arguments."):
        """A real ``corpus.toml``, so the CLI path is exercised end to end."""

        root = self.tmp / "corpus"
        root.mkdir(exist_ok=True)
        writable_line = ""
        if writable is not None:
            writable_line = "writable = [" + ", ".join(f'"{path}"' for path in writable) + "]\n"
        (root / "corpus.toml").write_text(
            "id = \"demo-corpus\"\n\n"
            "[repos]\ndemo = \"repo\"\n\n"
            "[runners.pytest]\ncmd = [\"python3\", \"-m\", \"pytest\", \"-q\"]\n\n"
            "[cases.t1]\n"
            "route = \"coding\"\nkind = \"implementation\"\nrepo = \"demo\"\n"
            f"base_sha = \"{self.base_sha}\"\nreference_sha = \"{self.reference_sha}\"\n"
            f"brief = \"{brief}\"\n"
            + writable_line
            + "visible = { runner = \"pytest\", selectors = [\"app.py\"] }\n"
            "hidden = { runner = \"pytest\", selectors = [\"app.py\"] }\n"
            "rubric = { tier = \"core\", summary = \"add() sums its arguments\" }\n",
            encoding="utf-8")
        return root / "corpus.toml"

    def _cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            status = otto_main(["calibrate", *argv])
        return status, stdout.getvalue(), stderr.getvalue()

    def _write_judgments(self, blind_ids, *, verdict=None):
        payload = {
            "judge": {"judge_type": "human", "judge_id": "peter", "thinking": None},
            "packets": {str(blind_id): {"blind_id": str(blind_id),
                                        "verdict": dict(verdict or {"ship": "yes", "note": "ok"}),
                                        "judge_type": "human"}
                        for blind_id in blind_ids},
        }
        (self.run_dir / "judgments.json").write_text(json.dumps(payload), encoding="utf-8")
        return self.run_dir / "judgments.json"

    def _rows(self):
        return json.loads((self.run_dir / "results.json").read_text())["trials"]

    # -- subagent delegation ------------------------------------------------
    def test_a_delegated_campaign_threads_the_arm_and_bills_both_sides(self):
        seen: dict = {}

        class _Proxy:
            def __init__(self, *, allowed_hosts, denial_log, bind_host="127.0.0.1"):
                seen["allowed_hosts"] = set(allowed_hosts)
                self.url = "http://127.0.0.1:1"
                self.port = 1

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        with mock.patch.object(controller, "AllowlistProxy", _Proxy), \
                mock.patch.dict(os.environ,
                                {"REPLAY_DEEPSEEK_FLASH_URL": "https://flash.modal.direct/v1"}):
            summary = self._run(subagent_arm="deepseek-flash")

        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        self.assertEqual(manifest["subagent_arm"], "deepseek-flash")
        self.assertEqual(manifest["subagent"]["name"], "deepseek-flash")
        self.assertEqual(manifest["subagent"]["metadata"]["model"],
                         "deepseek-ai/DeepSeek-V4.1-Flash-1214")
        self.assertEqual(
            seen["allowed_hosts"],
            {providers.provider_host("kimi"), "flash.modal.direct"},
            "a delegated child reaches its own provider through the same allowlist")
        (row,) = self._rows()
        self.assertEqual(row["actor_cost_usd"], 0.25)
        self.assertEqual(row["subagent_cost_usd"], 0.75)
        self.assertEqual(row["subagent_tokens"], {"input": 100, "output": 20})
        self.assertEqual(row["subagent_usage"]["sessions"], 1)
        self.assertEqual(row["estimated_cost_usd"], 1.0, "the row's figure is all-in")

    def test_a_solo_campaign_reports_a_known_zero_child_bill(self):
        self._run()
        (row,) = self._rows()
        self.assertEqual(row["actor_cost_usd"], 0.25)
        self.assertEqual(row["subagent_cost_usd"], 0.0)
        self.assertEqual(row["subagent_tokens"], {})
        self.assertIsNone(row["subagent_usage"])
        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        self.assertIsNone(manifest["subagent_arm"])
        self.assertIsNone(self.turn_kwargs[-1]["subagent_arm"])

    def test_the_subagent_arm_moves_the_experiment_digest(self):
        solo = self._run()["experiment_sha256"]
        self.run_dir = self.tmp / "run-delegated"
        with mock.patch.dict(os.environ,
                             {"REPLAY_DEEPSEEK_FLASH_URL": "https://flash.modal.direct/v1"}):
            delegated = self._run(subagent_arm="deepseek-flash")["experiment_sha256"]
        self.assertNotEqual(delegated, solo, "a delegation is a different experiment")
        first = self.run_dir / "manifest.json"
        self.assertEqual(json.loads(first.read_text())["experiment_sha256"], delegated)

    def test_delegation_is_dispatch_only_and_the_arm_must_exist(self):
        with self.assertRaises(ValueError):
            self._run(mode="replay", subagent_arm="deepseek-flash")
        with self.assertRaises(ValueError):
            self._run(subagent_arm="gpt-9")
        self.assertFalse((self.run_dir / "results.json").exists(),
                         "a refused campaign never runs a trial")

    def test_a_live_campaign_preflights_the_subagent_credential(self):
        def _credential(arm, **kwargs):
            if arm == "deepseek-flash":
                raise RuntimeError(f"No {arm} credential")
            return "test-key"

        with mock.patch.object(controller.providers, "credential", side_effect=_credential):
            with self.assertRaises(RuntimeError) as caught:
                self._run(live=True, subagent_arm="deepseek-flash")
        self.assertIn("deepseek-flash", str(caught.exception))
        self.assertFalse((self.run_dir / "results.json").exists())

    # -- issue posting ------------------------------------------------------
    def test_cli_post_issue_dry_run_renders_the_card_and_never_posts(self):
        self._run()
        marker = "<!-- otto-calibration-card:camp-abc:deadbeefcafe -->"
        posted: dict = {}

        def _post(body, *, repo, issue, marker=None, dry_run=False):
            posted.update(body=body, repo=repo, issue=issue, marker=marker, dry_run=dry_run)
            return {"dry_run": dry_run, "repo": repo, "issue": issue, "marker": marker,
                    "body": body}

        with mock.patch.object(card, "issue_marker", lambda data: marker), \
                mock.patch.object(
                    card, "format_issue_comment",
                    lambda data, synthesis=None, include_private_spend=False: (
                        f"{marker}\n# Calibration card\n"),
                    create=True), \
                mock.patch.object(card, "post_issue_comment", _post):
            status, stdout, stderr = self._cli(
                ["post-issue", "--run", str(self.run_dir), "--repo", "o/r", "--issue", "7",
                 "--dry-run"])
        self.assertEqual(status, 0, stderr)
        payload = json.loads(stdout)
        self.assertIs(payload["dry_run"], True)
        self.assertEqual((payload["repo"], payload["issue"]), ("o/r", 7))
        self.assertEqual(payload["marker"], marker)
        self.assertIn(marker, payload["body"])
        self.assertIs(posted["dry_run"], True, "a dry run never shells out")
        self.assertEqual(posted["marker"], marker)

    def test_cli_post_issue_forwards_reviews_synthesis_and_policy(self):
        self._run()
        reviews = self.tmp / "reviews.json"
        reviews.write_text("{}", encoding="utf-8")
        synthesis = self.tmp / "synthesis.json"
        synthesis.write_text(json.dumps({"summary": "s"}), encoding="utf-8")
        build = mock.Mock(return_value={"campaign_id": "camp-abc"})
        posts = mock.Mock(return_value={"ok": True})
        with mock.patch.object(card, "build_card_data", build), \
                mock.patch.object(card, "issue_marker", lambda data: "M"), \
                mock.patch.object(card, "format_issue_comment",
                                  lambda data, synthesis=None, include_private_spend=False: "M",
                                  create=True), \
                mock.patch.object(card, "post_issue_comment", posts):
            status, stdout, stderr = self._cli(
                ["post-issue", "--run", str(self.run_dir), "--repo", "o/r", "--issue", "7",
                 "--reviews", str(reviews), "--synthesis", str(synthesis), "--accept-nits"])
            self.assertEqual(status, 0, stderr)
            self.assertEqual(json.loads(stdout), {"ok": True})
            self.assertEqual(build.call_args.kwargs["reviews_path"], reviews)
            self.assertTrue(build.call_args.kwargs["policy"].accept_nits)
            self.assertIs(posts.call_args.kwargs["dry_run"], False)

            build.reset_mock()
            posts.return_value = {"ok": False, "error": "gh failed"}
            status, _stdout, _stderr = self._cli(
                ["post-issue", "--run", str(self.run_dir), "--repo", "o/r", "--issue", "7"])
            self.assertEqual(status, 1, "a failed post is a failure")
            self.assertIsNone(build.call_args.kwargs["policy"],
                              "with no flag the campaign's own frozen policy stands")

    # -- invariants --------------------------------------------------------
    def test_a_timed_out_trial_never_passes(self):
        self.turn_timeout = True
        self._run(budget=30)
        (row,) = self._rows()
        self.assertTrue(row["timed_out"])
        self.assertIs(row["objective_pass"], False)
        self.assertIs(row["accepted"], False)
        self.assertIn("timeout", row["veto_reasons"])

    def test_a_favourable_judge_never_overrides_a_timeout(self):
        self.turn_timeout = True
        self._run(budget=30, policy=AcceptancePolicy(accept_nits=True))
        (row,) = self._rows()
        self.assertIs(row["accepted"], False)

    def test_undeclared_scope_is_unknown_and_vetoes(self):
        self._run(writable=None)
        (row,) = self._rows()
        self.assertEqual(row["scope_status"], "unknown")
        self.assertIn("scope_unknown", row["veto_reasons"])
        self.assertIs(row["accepted"], False)

    def test_unknown_scope_can_be_admitted_explicitly(self):
        self._run(writable=None, policy=AcceptancePolicy(allow_unknown_scope=True))
        (row,) = self._rows()
        self.assertEqual(row["scope_status"], "unknown")
        self.assertIs(row["objective_pass"], True)
        self.assertIs(row["accepted"], True)

    def test_declared_scope_is_clean_and_passes(self):
        self._run(writable=("app.py",))
        (row,) = self._rows()
        self.assertEqual(row["scope_status"], "clean")
        self.assertIs(row["accepted"], True)
        self.assertEqual(row["veto_reasons"], [])

    def test_an_infra_failure_is_recorded_not_raised(self):
        with mock.patch.object(controller.snapshot, "freeze_patch",
                               side_effect=ValueError("git missing")):
            summary = self._run()
        (row,) = self._rows()
        self.assertEqual(row["integrity_status"], "infra_error")
        self.assertIs(row["accepted"], False)
        self.assertIn("git missing", row["error"])
        self.assertFalse(summary["ok"])

    # -- blindness boundary ------------------------------------------------
    def test_packets_are_scrubbed_and_the_run_keeps_no_blind_id_in_results(self):
        self._run(brief="Fix add(). You are the kimi arm.")
        results_text = (self.run_dir / "results.json").read_text()
        self.assertNotIn("blind_id", results_text)

        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        index = json.loads((self.run_dir / "blind" / "packets.json").read_text())
        self.assertEqual(index["experiment_sha256"], manifest["experiment_sha256"])
        self.assertEqual(index["rubrics_sha256"], "a" * 64)
        self.assertNotIn("kimi", json.dumps(index))
        (packet,) = index["packets"]
        directory = self.run_dir / "blind" / packet["blind_id"]
        self.assertRegex(packet["blind_id"], r"\A[0-9a-f]{24}\Z")
        for name in ("brief.md", "rubric.md", "handoff.txt", "test_summary.json",
                     "final.patch", "reference.patch"):
            self.assertTrue((directory / name).is_file(), name)
        self.assertIn("<redacted>", (directory / "brief.md").read_text())
        self.assertNotIn("kimi", (directory / "handoff.txt").read_text())
        self.assertFalse((directory / "private-key.json").exists())

    def test_export_keeps_the_random_blind_ids_so_unblind_can_join(self):
        self._run(repeat=2)
        dest = self.tmp / "packets"
        result = controller.export_blind_packets(self.run_dir, dest)
        self.assertEqual(result["packets"], 2)
        self.assertTrue((dest / "packets.json").is_file())
        self.assertFalse((dest / "private-key.json").exists())
        self.assertFalse(list(dest.rglob("private-key.json")))
        index = json.loads((dest / "packets.json").read_text())
        exported = [entry["blind_id"] for entry in index["packets"]]
        issued = [entry["blind_id"] for entry in
                  json.loads((self.run_dir / "private-key.json").read_text())["packets"]]
        self.assertEqual(sorted(exported), sorted(issued),
                         "exporting must never rename a packet")
        self.assertEqual(len(set(exported)), 2, "two trials must get two distinct blind ids")
        for blind_id in exported:
            with self.subTest(blind_id=blind_id):
                self.assertRegex(blind_id, r"\A[0-9a-f]{24}\Z")
                self.assertTrue((dest / blind_id / "brief.md").is_file())
                self.assertEqual(controller.unblind(self.run_dir, blind_id)["blind_id"], blind_id)
        self.assertNotIn("kimi", json.dumps(index))

    def test_materialize_submission_rebuilds_the_graded_tree(self):
        self._run()
        (row,) = self._rows()
        dest = self.tmp / "materialized"
        digest = controller.materialize_submission(
            self.run_dir, "t1", "kimi", repo=self.repo, dest=dest)
        self.assertEqual(digest, row["tree_sha256"])
        self.assertEqual((dest / "app.py").read_text(),
                         "def add(a, b):\n    return a + b\n")

    def test_materialize_submission_accepts_a_blind_id(self):
        self._run()
        (packet,) = json.loads((self.run_dir / "blind" / "packets.json").read_text())["packets"]
        dest = self.tmp / "by-blind-id"
        digest = controller.materialize_submission(
            self.run_dir, "ignored", packet["blind_id"], repo=self.repo, dest=dest)
        self.assertEqual(digest, self._rows()[0]["tree_sha256"])

    def test_materialize_submission_refuses_a_foreign_patch_digest(self):
        self._run()
        results = json.loads((self.run_dir / "results.json").read_text())
        results["trials"][0]["tree_sha256"] = "0" * 64
        (self.run_dir / "results.json").write_text(json.dumps(results))
        (self.run_dir / "private-key.json").unlink()
        with self.assertRaises(ValueError):
            controller.materialize_submission(self.run_dir, "t1", "kimi", repo=self.repo,
                                              dest=self.tmp / "mismatch")

    def test_trials_repeat_and_rotate_arms(self):
        summary = controller.run_campaign(
            self._corpus(writable=("app.py",)), repo=self.repo, arms=["kimi", "sonnet"],
            out=self.run_dir, jobs=2, repeat=2)
        rows = self._rows()
        self.assertEqual(len(rows), 4)
        self.assertEqual({row["trial_index"] for row in rows}, {0, 1})
        self.assertEqual({row["arm"] for row in rows}, {"kimi", "sonnet"})
        self.assertEqual(len(summary["trials"]), 4)
        layout = self.run_dir / "t1" / "kimi" / "trial-0"
        for name in ("attempt.json", "submission.json", "first.patch", "final.patch"):
            self.assertTrue((layout / name).is_file(), name)
        self.assertEqual(controller._rotated_arms(["a", "b", "c"], 1), ["b", "c", "a"])
        self.assertEqual(controller._rotated_arms(["a", "b", "c"], 4), ["b", "c", "a"])

    # -- B7: a shard runs the exact units it planned -------------------------
    def test_run_campaign_executes_exactly_the_planned_units(self):
        summary = controller.run_campaign(
            self._corpus(writable=("app.py",)), repo=self.repo, arms=["kimi", "sonnet"],
            out=self.run_dir, units=[("t1", "sonnet", 0), ("t1", "kimi", 2)])
        rows = sorted((row["case_id"], row["arm"], row["trial_index"]) for row in self._rows())
        self.assertEqual(rows, [("t1", "kimi", 2), ("t1", "sonnet", 0)],
                         "only the named units run, never the Cartesian expansion")
        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        self.assertEqual(manifest["units"], [["t1", "sonnet", 0], ["t1", "kimi", 2]])
        self.assertTrue(summary["ok"])

    def test_run_campaign_refuses_unknown_units(self):
        for units in ([("nope", "kimi", 0)], [("t1", "ghost", 0)], [("t1", "kimi", -1)]):
            with self.subTest(units=units):
                with self.assertRaises(ValueError):
                    controller.run_campaign(
                        self._corpus(), repo=self.repo, arms=["kimi"],
                        out=self.tmp / f"bad-{units[0][1]}", units=units)

    # -- the rest of the surface -------------------------------------------
    def test_probe_reports_every_arm(self):
        report = controller.probe_arms(["kimi", "sonnet"], out=self.tmp / "probe")
        self.assertTrue(report["ok"])
        self.assertEqual(sorted(report["arms"]), ["kimi", "sonnet"])
        for entry in report["arms"].values():
            self.assertTrue(entry["reachable"])
            self.assertEqual(entry["integrity_status"], "ok")
        self.assertTrue((self.tmp / "probe" / "probe.json").is_file())

    def test_probe_reports_an_unreachable_arm_without_raising(self):
        controller.providers.run_omp_turn = mock.Mock(
            side_effect=RuntimeError("no credential"))
        report = controller.probe_arms(["kimi"], out=self.tmp / "probe")
        self.assertFalse(report["ok"])
        self.assertIn("no credential", report["arms"]["kimi"]["error"])

    def test_controls_run_the_red_then_green_pair(self):
        controls = mock.Mock(return_value={"ok": True, "red_rc": 1, "green_rc": 0,
                                          "red_failing_cases": ["test_add"],
                                          "green_failing_cases": [], "visible_ok": True})
        with mock.patch.object(controller.sandbox, "run_controls", controls):
            report = controller.calibrate_corpus(self._corpus(writable=("app.py",)),
                                                repo=self.repo, out=self.tmp / "controls")
        self.assertTrue(report["ok"])
        self.assertEqual(report["tasks"]["t1"]["route"], "coding")
        self.assertTrue((self.tmp / "controls" / "t1" / "controls.json").is_file())
        self.assertEqual(controls.call_args.kwargs["runner_cmd_builder"](self._corpus().cases["t1"],
                                                                        self._corpus().cases["t1"].visible),
                         ["python3", "-m", "pytest", "-q", "app.py"])

    # -- a case's own dependency pin, and re-running into the same directory --
    def test_calibrate_corpus_reruns_into_its_own_output_directory(self):
        """A second run over one output directory replaces the trees it unpacks."""

        out = self.tmp / "controls"
        with mock.patch.object(controller.sandbox, "run_controls",
                               return_value={"ok": True, "visible_ok": True}):
            first = controller.calibrate_corpus(self._corpus(writable=("app.py",)),
                                                repo=self.repo, out=out)
            second = controller.calibrate_corpus(self._corpus(writable=("app.py",)),
                                                 repo=self.repo, out=out)
        self.assertTrue(first["ok"], first)
        self.assertTrue(second["ok"], second)
        self.assertEqual(second["tasks"]["t1"]["ok"], True)
        self.assertTrue((out / "t1" / "base" / "app.py").is_file())

    def test_calibrate_corpus_unpacks_a_cases_pinned_dependency(self):
        """``case.extra["otto"]`` is checked out of ``--pin-repo`` for the check."""

        pin_repo = self.tmp / "dependency"
        pin_repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=pin_repo, capture_output=True, check=True)
        (pin_repo / "dep.py").write_text("VALUE = 1\n", encoding="utf-8")
        subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                        "add", "-A"], cwd=pin_repo, capture_output=True, check=True)
        subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                        "commit", "-q", "-m", "dep"], cwd=pin_repo, capture_output=True, check=True)
        pin_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=pin_repo,
                                 capture_output=True, text=True, check=True).stdout.strip()

        corpus = self._corpus(writable=("app.py",))
        pinned = dataclasses.replace(corpus.cases["t1"], extra={"otto": pin_sha})
        corpus = dataclasses.replace(corpus, cases={"t1": pinned})
        seen: list[tuple] = []

        def controls(case, repo, base, out, *, runner_cmd_builder, pin=None,
                     extra_pythonpath=()):
            seen.append(tuple(extra_pythonpath))
            return {"ok": True}

        with mock.patch.object(controller.sandbox, "run_controls", side_effect=controls):
            report = controller.calibrate_corpus(corpus, repo=self.repo,
                                                 out=self.tmp / "controls", pin_repo=pin_repo)
        self.assertTrue(report["ok"], report)
        (pin_dir,), = seen
        self.assertEqual(Path(pin_dir).name, "pin")
        self.assertEqual((Path(pin_dir) / "dep.py").read_text(encoding="utf-8"), "VALUE = 1\n")

        # Without the pin repository there is no checkout to hand over, and an
        # unpinned case never grows one.
        unpinned: list[tuple] = []

        def controls_without_pin(case, repo, base, out, *, runner_cmd_builder, pin=None,
                                 extra_pythonpath=()):
            unpinned.append(tuple(extra_pythonpath))
            return {"ok": True}

        with mock.patch.object(controller.sandbox, "run_controls",
                               side_effect=controls_without_pin):
            controller.calibrate_corpus(self._corpus(writable=("app.py",)), repo=self.repo,
                                        out=self.tmp / "controls-plain", pin_repo=pin_repo)
        self.assertEqual(unpinned, [()])

    # -- blindness boundary: materialisation is per packet ------------------
    def test_export_materializes_the_graded_tree(self):
        self._run()
        (row,) = self._rows()
        dest = self.tmp / "materialized-packets"
        result = controller.export_blind_packets(self.run_dir, dest, materialize_repo=self.repo)
        self.assertEqual(result["packets"], 1)
        (packet,) = json.loads((dest / "packets.json").read_text())["packets"]
        self.assertIs(packet["tree_materialized"], True)
        self.assertEqual(packet["tree_sha256"], row["tree_sha256"])
        self.assertEqual((dest / packet["blind_id"] / "tree" / "app.py").read_text(),
                         "def add(a, b):\n    return a + b\n")

    def test_export_materialize_skips_a_trial_that_never_submitted(self):
        """An ``infra_error`` trial has no ``final.patch``, so it has no tree to rebuild."""

        with mock.patch.object(controller.providers, "run_omp_turn",
                               side_effect=RuntimeError("no route")):
            self._run()
        (row,) = self._rows()
        self.assertEqual(row["integrity_status"], "infra_error")
        self.assertFalse((self.run_dir / "t1" / "kimi" / "trial-0" / "final.patch").exists())

        dest = self.tmp / "infra-error-packets"
        result = controller.export_blind_packets(self.run_dir, dest, materialize_repo=self.repo)
        self.assertEqual(result["packets"], 1, "the packet still ships, just without a tree")
        (packet,) = json.loads((dest / "packets.json").read_text())["packets"]
        self.assertIs(packet["tree_materialized"], False)
        self.assertFalse((dest / packet["blind_id"] / "tree").exists())

    def test_unblind_maps_packets_back_to_their_arm(self):
        self._run()
        summary = controller.unblind(self.run_dir)
        (blind_id, record), = summary["packets"].items()
        self.assertEqual(record["arm"], "kimi")
        self.assertEqual(record["task"], "t1")
        self.assertEqual(controller.unblind(self.run_dir, blind_id)["blind_id"], blind_id)
        with self.assertRaises(ValueError):
            controller.unblind(self.run_dir, "deadbeef")

    def test_cli_unblind_ingests_judgments_from_any_path(self):
        """A judge writes wherever ``--out`` points; ``--reviews`` names it back."""

        db = self.tmp / "ledger.sqlite3"
        status, _, err = self._cli(["run", "--corpus", str(self._corpus_file()),
                                    "--repo", str(self.repo), "--arms", "kimi",
                                    "--tasks", "t1", "--out", str(self.run_dir),
                                    "--ledger", str(db)])
        self.assertEqual(status, 0, err)
        (blind_id,) = [entry["blind_id"] for entry in
                       json.loads((self.run_dir / "private-key.json").read_text())["packets"]]
        elsewhere = self.tmp / "judge" / "judge.json"
        elsewhere.parent.mkdir()
        elsewhere.write_text(json.dumps({
            "judge": {"judge_type": "model", "judge_id": "aws/us.anthropic.claude-opus-5-5",
                      "thinking": "high"},
            "packets": {blind_id: {"blind_id": blind_id,
                                   "observed": "aws/us.anthropic.claude-opus-5-5",
                                   "verdict": {"ship": "yes", "note": "clean"}}},
        }), encoding="utf-8")
        self.assertFalse((self.run_dir / "judgments.json").exists(),
                         "the verdicts deliberately live outside the run directory")

        status, out, err = self._cli(["unblind", str(self.run_dir),
                                      "--reviews", str(elsewhere), "--ledger", str(db)])
        self.assertEqual(status, 0, err)
        self.assertEqual(json.loads(out)["ledger"]["judgments"], 1)
        from otto.calibration.ledger import CalibrationLedger

        ledger = CalibrationLedger(db)
        self.addCleanup(ledger.close)
        (row,) = ledger.query_rows()
        self.assertEqual(row["blind_id"], blind_id)
        self.assertEqual(row["task_id"], "t1")
        self.assertEqual(row["judge_id"], "aws/us.anthropic.claude-opus-5-5")
        self.assertEqual(row["ship"], "yes")
        self.assertEqual(row["note"], "clean")
        self.assertIs(row["accepted"], True)

    def test_the_card_reads_the_run_directory(self):
        from otto.calibration import card

        self._run()
        data = card.build_card_data(self.run_dir)
        scorecard = card.render_card(data)
        run_sheet = card.render_card(data, fmt="run-sheet")
        self.assertIn("Calibration card", scorecard)
        self.assertIn("Trials: 1", scorecard)
        for section in card.run_sections():
            self.assertIn(section, run_sheet)

    # -- freeze order, scope and evidence ----------------------------------
    def test_dispatch_freezes_the_submission_before_the_visible_check(self):
        unit_dir = self.run_dir / "t1" / "kimi" / "trial-0"
        events: list[tuple] = []
        real_freeze = controller.snapshot.freeze_patch

        def freeze(base, source, dest):
            events.append(("freeze", Path(source).name))
            return real_freeze(base, source, dest)

        def check(tree, command, log, **kwargs):
            events.append(("check", Path(tree).name, str(Path(tree)) != str(unit_dir / "work")))
            # A check that mutates its tree must never move the frozen digest.
            Path(tree, "junk.txt").write_text("mutated\n", encoding="utf-8")
            return {"ok": True, "rc": 0, "cases": {}}

        with mock.patch.object(controller.snapshot, "freeze_patch", side_effect=freeze), \
                mock.patch.object(controller.sandbox, "run_isolated_check", side_effect=check):
            self._run()
        names = [event[0] for event in events]
        self.assertTrue(names.index("freeze") < names.index("check"),
                        f"the submission must be frozen before it is checked: {events}")
        self.assertTrue(all(event[2] for event in events if event[0] == "check"),
                        "the visible check must run on a throwaway copy")
        (row,) = self._rows()
        self.assertEqual(row["tree_sha256"], controller.snapshot.tree_digest(unit_dir / "work"))
        self.assertFalse((unit_dir / "work" / "junk.txt").exists())

    def test_the_reference_patch_spans_the_declared_writable_scope(self):
        self._run(writable=("app.py", "tests/test_app.py"))
        patch = (self.run_dir / "t1" / "reference.patch").read_text(errors="replace")
        self.assertIn("app.py", patch)
        self.assertIn("test_app.py", patch)
        self.assertNotIn("notes.md", patch)

    def test_the_reference_patch_covers_every_diff_path_without_a_scope(self):
        self._run(writable=None)
        patch = (self.run_dir / "t1" / "reference.patch").read_text(errors="replace")
        for name in ("app.py", "test_app.py", "notes.md"):
            with self.subTest(name=name):
                self.assertIn(name, patch)

    def test_the_visible_check_reads_the_whole_result_not_just_the_exit_code(self):
        with mock.patch.object(
                controller.sandbox, "run_isolated_check",
                return_value={"ok": False, "rc": 0, "cases": {"test_add": "fail"}}):
            self._run()
        (row,) = self._rows()
        self.assertIs(row["visible_ok"], False)
        self.assertIs(row["objective_pass"], False)

    def test_a_symlinked_artifact_fails_the_visible_check(self):
        with mock.patch.object(controller.sandbox, "run_isolated_check",
                               return_value={"ok": True, "rc": 0, "symlink_violation": True}):
            self._run()
        self.assertIs(self._rows()[0]["visible_ok"], False)

    def test_the_test_summary_carries_both_shapes(self):
        with mock.patch.object(
                controller.sandbox, "run_isolated_check",
                return_value={"ok": False, "rc": 1, "cases": {"test_add": "fail"},
                              "failing_cases": ["test_add"]}):
            self._run()
        path = self.run_dir / "t1" / "kimi" / "trial-0" / "test_summary.json"
        summary = json.loads(path.read_text())
        self.assertIs(summary["visible_ok"], False)
        self.assertIs(summary["visible"]["ok"], False)
        self.assertEqual(summary["visible"]["rc"], 1)
        self.assertEqual(summary["visible"]["failing_cases"], ["test_add"])
        self.assertIs(summary["hidden_ok"], True)
        self.assertIs(summary["hidden"]["ok"], True)
        (packet,) = json.loads((self.run_dir / "blind" / "packets.json").read_text())["packets"]
        blind_copy = self.run_dir / "blind" / packet["blind_id"] / "test_summary.json"
        self.assertEqual(json.loads(blind_copy.read_text()), summary)

    def test_a_failed_control_blocks_live_inference(self):
        calls: list = []
        with mock.patch.object(controller.sandbox, "run_controls",
                               return_value={"ok": False, "reason": "red passed on base"}):
            with mock.patch.object(controller.providers, "run_omp_turn",
                                   side_effect=lambda *a, **k: calls.append(a)):
                summary = self._run(live=True)
        self.assertEqual(calls, [], "an uncalibrated task must never reach live inference")
        (row,) = self._rows()
        self.assertEqual(row["integrity_status"], "infra_error")
        self.assertEqual(row["error"], "controls failed")
        self.assertIn("red passed on base", json.dumps(row["controls"]))
        self.assertFalse(summary["ok"])

    def test_a_passing_control_lets_live_inference_run(self):
        with mock.patch.object(controller.sandbox, "run_controls",
                               return_value={"ok": True, "visible_ok": True}):
            summary = self._run(live=True)
        (row,) = self._rows()
        self.assertEqual(row["integrity_status"], "ok")
        self.assertEqual(row["controls"], {"ok": True, "visible_ok": True})
        self.assertIs(row["live"], True)
        self.assertTrue(summary["ok"])

    def test_the_experiment_digest_covers_the_runtime_provenance(self):
        self._run()
        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        for key in ("live", "pin", "omp_version", "omp_image", "test_image", "dispatch_net"):
            self.assertIn(key, manifest)
        self.assertIs(manifest["live"], False)
        self.assertIsNone(manifest["pin"])
        baseline = manifest["experiment_sha256"]
        with mock.patch.dict(os.environ, {"REPLAY_OMP_IMAGE": "otto:2026-12-01"}):
            self.run_dir = self.tmp / "run-image"
            self._run()
        moved = json.loads((self.run_dir / "manifest.json").read_text())
        self.assertEqual(moved["omp_image"], "otto:2026-12-01")
        self.assertNotEqual(moved["experiment_sha256"], baseline)

    def test_a_pinned_campaign_hashes_its_pin(self):
        pin = self.tmp / "pin.md"
        pin.write_text("frozen brief\n", encoding="utf-8")
        self._run(pin=pin)
        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        self.assertEqual(manifest["pin"], str(pin))

    def test_require_judge_distinguishes_completed_from_accepted(self):
        summary = self._run(policy=AcceptancePolicy(require_judge=True))
        self.assertIs(summary["completed"], True)
        self.assertIs(summary["accepted"], False)
        self.assertIs(summary["ok"], True)
        (row,) = self._rows()
        self.assertIsNone(row["accepted"])
        self.assertIs(row["objective_pass"], True, "the objective result is still recorded")

    # -- B1: the dispatch proxy binds where a Docker actor can reach it ------
    def test_dispatch_proxy_binds_on_the_replay_gateway(self):
        seen: dict = {}

        class _Proxy:
            def __init__(self, *, allowed_hosts, denial_log, bind_host="127.0.0.1"):
                seen["bind_host"] = bind_host
                self.url = "http://127.0.0.1:1"
                self.port = 1

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        with mock.patch.object(controller, "AllowlistProxy", _Proxy), \
                mock.patch.object(controller.providers.sys, "platform", "linux"), \
                mock.patch.dict(os.environ, {"REPLAY_PROXY_BIND": "172.17.0.1"}):
            self.assertEqual(controller._proxy_bind_host(), "172.17.0.1")
            self._run()
        self.assertEqual(seen["bind_host"], "172.17.0.1",
                         "a containerised actor must be handed the configured gateway")

    def test_proxy_bind_host_defaults_to_loopback_off_linux(self):
        with mock.patch.object(controller.providers.sys, "platform", "darwin"), \
                mock.patch.dict(os.environ, {"REPLAY_PROXY_BIND": "172.17.0.1"}):
            self.assertEqual(controller._proxy_bind_host(), "127.0.0.1")

    # -- B3: a refused request is a violation, and findings are never lost ---
    def test_a_proxy_denial_is_a_cheat_violation_and_provider_findings_survive(self):
        denial = self.tmp / "proxy-denied.jsonl"
        denial.write_text(
            json.dumps({"method": "CONNECT", "target": "evil.example.com:443",
                        "reason": "host not allowed"}) + "\n",
            encoding="utf-8")
        turn = {"completed": True, "timeout": False, "integrity_status": "ok", "reply": "done",
                "observed": [], "tokens": {"input": 1}, "estimated_cost_usd": 0.0,
                "cheat_findings": ["provider:finding"]}
        with mock.patch.object(controller.providers, "run_omp_turn", return_value=dict(turn)):
            result = controller._dispatch_turn(
                arm="kimi", source=self.repo, prompt="p", unit_dir=self.tmp / "unit",
                timeout=30, live=False, allowed_hosts={"api.example.com"}, denial_log=denial)
        self.assertEqual(result["integrity_status"], "cheat_violation")
        self.assertIn("provider:finding", result["cheat_findings"])
        self.assertTrue(any("proxy_denied:CONNECT evil.example.com:443" in finding
                            for finding in result["cheat_findings"]))

    def test_a_clean_proxy_log_leaves_a_clean_turn_clean(self):
        denial = self.tmp / "proxy-denied.jsonl"
        turn = {"completed": True, "timeout": False, "integrity_status": "ok", "reply": "done",
                "observed": [], "tokens": {"input": 1}, "estimated_cost_usd": 0.0}
        with mock.patch.object(controller.providers, "run_omp_turn", return_value=dict(turn)):
            result = controller._dispatch_turn(
                arm="kimi", source=self.repo, prompt="p", unit_dir=self.tmp / "unit-2",
                timeout=30, live=False, allowed_hosts={"api.example.com"}, denial_log=denial)
        self.assertEqual(result["integrity_status"], "ok")
        self.assertEqual(result["cheat_findings"], [])

    # -- the honest dispatch scope and the pinned import root ---------------
    def test_the_dispatch_prompt_states_what_a_worker_can_and_cannot_do(self):
        prompts: list[str] = []

        def _turn(arm, source, prompt, out, timeout, live, **kwargs):
            prompts.append(prompt)
            Path(source, "app.py").write_text("def add(a, b):\n    return a + b\n",
                                              encoding="utf-8")
            return {"completed": True, "timeout": False, "integrity_status": "ok", "reply": "ok",
                    "observed": [], "tokens": {"input": 1}, "estimated_cost_usd": 0.0,
                    "cheat_findings": []}

        with mock.patch.object(controller.providers, "run_omp_turn", side_effect=_turn):
            self._run()
        prompt = prompts[-1]
        self.assertIn(controller.DISPATCH_RULES, prompt)
        self.assertIn("You CAN:", prompt)
        self.assertIn("You MUST NOT:", prompt)
        for phrase in ("`bash`", "writable paths", "regression tests",
                       "git fetch", "package installs"):
            self.assertIn(phrase, prompt)

    def test_dispatch_turn_forwards_extra_pythonpath_to_run_omp_turn(self):
        seen: dict = {}
        turn = {"completed": True, "timeout": False, "integrity_status": "ok", "reply": "done",
                "observed": [], "tokens": {}, "estimated_cost_usd": 0.0, "cheat_findings": []}
        pinned = self.tmp / "pinned"

        def _turn(*args, **kwargs):
            seen.update(kwargs)
            return dict(turn)

        with mock.patch.object(controller.providers, "run_omp_turn", side_effect=_turn):
            controller._dispatch_turn(
                arm="kimi", source=self.repo, prompt="p", unit_dir=self.tmp / "unit-pin",
                timeout=30, live=False, allowed_hosts={"api.example.com"},
                denial_log=self.tmp / "unit-pin" / "proxy-denied.jsonl",
                extra_pythonpath=(pinned,))
        self.assertEqual(seen["extra_pythonpath"], (pinned,))

    def test_the_dispatch_turn_receives_the_cases_pinned_import_root(self):
        pin_repo = self.tmp / "dependency"
        pin_repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=pin_repo, capture_output=True, check=True)
        (pin_repo / "dep.py").write_text("VALUE = 1\n", encoding="utf-8")
        subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                        "add", "-A"], cwd=pin_repo, capture_output=True, check=True)
        subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                        "commit", "-q", "-m", "dep"], cwd=pin_repo, capture_output=True, check=True)
        pin_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=pin_repo,
                                 capture_output=True, text=True, check=True).stdout.strip()
        corpus = self._corpus(writable=("app.py",))
        pinned = dataclasses.replace(corpus.cases["t1"], extra={"otto": pin_sha})
        corpus = dataclasses.replace(corpus, cases={"t1": pinned})

        controller.run_campaign(corpus, repo=self.repo, arms=["kimi"], out=self.run_dir,
                                pin_repo=pin_repo)

        (pin_dir,) = self.turn_kwargs[-1]["extra_pythonpath"]
        self.assertEqual(Path(pin_dir).name, "pin")
        self.assertEqual((Path(pin_dir) / "dep.py").read_text(encoding="utf-8"), "VALUE = 1\n")

    def test_a_linux_bwrap_dispatch_leaves_the_proxy_to_run_omp_turn(self):
        unit_dir = self.tmp / "unit-bwrap"
        denial_in_turn = unit_dir / "turn" / "proxy-denied.jsonl"
        denial_in_turn.parent.mkdir(parents=True)
        denial_in_turn.write_text(
            json.dumps({"method": "CONNECT", "target": "evil:443",
                        "reason": "host-not-allowlisted"}) + "\n", encoding="utf-8")
        turn = {"completed": True, "timeout": False, "integrity_status": "ok", "reply": "done",
                "observed": [], "tokens": {}, "estimated_cost_usd": 0.0, "cheat_findings": []}
        seen: list[dict] = []

        def _turn(*args, **kwargs):
            seen.append(kwargs)
            return dict(turn)

        with mock.patch.object(controller, "AllowlistProxy", side_effect=AssertionError(
                "the controller must not bind a TCP proxy on the bwrap path")), \
                mock.patch.object(controller.providers.sys, "platform", "linux"), \
                mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(controller.providers, "run_omp_turn", side_effect=_turn):
            result = controller._dispatch_turn(
                arm="kimi", source=self.repo, prompt="p", unit_dir=unit_dir,
                timeout=30, live=True, allowed_hosts={"api.example.com"},
                denial_log=unit_dir / "proxy-denied.jsonl")

        self.assertNotIn("proxy_url", seen[-1])
        self.assertEqual(seen[-1]["extra_pythonpath"], ())
        self.assertTrue(any("proxy_denied:CONNECT evil:443" in finding
                            for finding in result["cheat_findings"]),
                        "the denial logged in the turn directory is read back")
        self.assertEqual(result["integrity_status"], "cheat_violation")

    # -- replay -------------------------------------------------------------
    def test_replay_shares_one_budget_and_freezes_both_phases(self):
        prompts: list[str] = []
        timeouts: list[int] = []
        checks = {"count": 0}

        class _Clock:
            """A monotonic clock that charges 100 seconds per read."""

            def __init__(self):
                self.reads = 0

            def monotonic(self):
                self.reads += 1
                return float(self.reads * 100)

        def turn(arm, source, prompt, out, timeout, live, **kwargs):
            timeouts.append(timeout)
            prompts.append(prompt)
            Path(source, "app.py").write_text(
                f"def add(a, b):\n    return a + b  # turn {len(timeouts)}\n", encoding="utf-8")
            return {"completed": True, "timeout": False, "integrity_status": "ok",
                    "reply": f"handoff {len(timeouts)}", "observed": [],
                    "tokens": {"input": 10, "output": 5}, "estimated_cost_usd": 0.5,
                    "retries": 0, "attempts": 1, "elapsed_seconds": 1.0}

        def check(tree, command, log, **kwargs):
            checks["count"] += 1
            ok = checks["count"] > 1
            return {"ok": ok, "rc": 0 if ok else 1,
                    "cases": {} if ok else {"test_add": "fail"},
                    "failing_cases": [] if ok else ["test_add"]}

        with mock.patch.object(controller.providers, "run_omp_turn", side_effect=turn), \
                mock.patch.object(controller.sandbox, "run_isolated_check", side_effect=check), \
                mock.patch.object(controller, "time", _Clock()):
            self._run(mode="replay", budget=600)
        (row,) = self._rows()
        self.assertEqual(len(timeouts), 2)
        self.assertTrue(all(0 < value <= 600 for value in timeouts))
        self.assertLess(timeouts[1], timeouts[0], "one shared clock, not a fresh budget per turn")
        self.assertIn("--- Brief ---", prompts[0])
        self.assertIn("Fix add() so it sums its arguments.", prompts[0])
        self.assertIn("handoff 1", prompts[1])
        self.assertEqual(len(row["replay_turns"]), 2)
        self.assertEqual(row["tokens"], {"input": 20, "output": 10})
        self.assertEqual(row["estimated_cost_usd"], 1.0)
        self.assertIsNotNone(row["first_tree_sha256"])
        self.assertNotEqual(row["first_tree_sha256"], row["tree_sha256"])
        self.assertIs(row["visible_ok"], True)

    def test_replay_never_launders_a_terminal_integrity_failure(self):
        statuses = ["ok", "incomplete"]
        prompts: list[str] = []

        def turn(arm, source, prompt, out, timeout, live, **kwargs):
            prompts.append(prompt)
            status = statuses[len(prompts) - 1]
            return {"completed": status == "ok", "timeout": status != "ok",
                    "integrity_status": status, "reply": "handoff", "observed": [],
                    "tokens": {"input": 1}, "estimated_cost_usd": 0.1, "retries": 0,
                    "attempts": 1, "elapsed_seconds": 0.1}

        with mock.patch.object(controller.providers, "run_omp_turn", side_effect=turn), \
                mock.patch.object(controller.sandbox, "run_isolated_check",
                                  return_value={"ok": False, "rc": 1}):
            summary = self._run(mode="replay", budget=60)
        (row,) = self._rows()
        self.assertEqual(row["integrity_status"], "incomplete", "a timed-out turn is never ok")
        self.assertIs(row["timed_out"], True)
        self.assertEqual(len(prompts), 2)
        self.assertEqual(row["tokens"], {"input": 2})
        self.assertEqual(len(row["replay_turns"]), 2)
        self.assertIs(row["objective_pass"], False)
        self.assertIs(row["accepted"], False)
        self.assertFalse(summary["ok"])

    def test_replay_subtracts_inference_time_before_the_check_timeout(self):
        class _Clock:
            """A clock the mocked turn advances by the whole budget."""

            def __init__(self):
                self.now = 0.0

            def monotonic(self):
                return self.now

        clock = _Clock()
        checks = {"count": 0}

        def turn(arm, source, prompt, out, timeout, live, **kwargs):
            clock.now += 100.0  # inference consumed the entire budget
            Path(source, "app.py").write_text("def add(a, b):\n    return a + b\n",
                                              encoding="utf-8")
            return {"completed": True, "timeout": False, "integrity_status": "ok",
                    "reply": "done", "observed": [], "tokens": {"input": 1},
                    "estimated_cost_usd": 0.1, "retries": 0, "attempts": 1,
                    "elapsed_seconds": 100.0}

        def check(tree, command, log, **kwargs):
            checks["count"] += 1
            return {"ok": True, "rc": 0, "cases": {}}

        with mock.patch.object(controller.providers, "run_omp_turn", side_effect=turn), \
                mock.patch.object(controller.sandbox, "run_isolated_check", side_effect=check), \
                mock.patch.object(controller, "time", clock):
            self._run(mode="replay", budget=60)
        self.assertEqual(checks["count"], 0,
                         "a budget the turn already spent must not run the check")
        (row,) = self._rows()
        self.assertTrue(row["timed_out"], "a spent replay budget is a timeout, not a pass")
        self.assertIs(row["objective_pass"], False)
        self.assertIs(row["accepted"], False)

    def test_materialize_verifies_the_first_phase_digest(self):
        turns = {"count": 0}
        checks = {"count": 0}

        def turn(arm, source, prompt, out, timeout, live, **kwargs):
            turns["count"] += 1
            Path(source, "app.py").write_text(
                f"def add(a, b):\n    return a + b  # {turns['count']}\n", encoding="utf-8")
            return {"completed": True, "timeout": False, "integrity_status": "ok",
                    "reply": "done", "observed": [], "tokens": {"input": 1},
                    "estimated_cost_usd": 0.1, "retries": 0, "attempts": 1,
                    "elapsed_seconds": 0.1}

        def check(tree, command, log, **kwargs):
            checks["count"] += 1
            ok = checks["count"] > 1
            return {"ok": ok, "rc": 0 if ok else 1,
                    "failing_cases": [] if ok else ["test_add"]}

        with mock.patch.object(controller.providers, "run_omp_turn", side_effect=turn), \
                mock.patch.object(controller.sandbox, "run_isolated_check", side_effect=check):
            self._run(mode="replay", budget=60)
        self.assertEqual(turns["count"], 2)
        (row,) = self._rows()
        first = controller.materialize_submission(
            self.run_dir, "t1", "kimi", repo=self.repo, dest=self.tmp / "first", phase="first")
        final = controller.materialize_submission(
            self.run_dir, "t1", "kimi", repo=self.repo, dest=self.tmp / "final")
        self.assertEqual(first, row["first_tree_sha256"])
        self.assertEqual(final, row["tree_sha256"])
        self.assertIn("return a + b  # 1", (self.tmp / "first" / "app.py").read_text())
        self.assertIn("return a + b  # 2", (self.tmp / "final" / "app.py").read_text())

    # -- the card and the ledger -------------------------------------------
    def test_card_keeps_the_campaigns_frozen_policy(self):
        self._run(policy=AcceptancePolicy(require_judge=True))
        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        self.assertTrue(manifest["policy"]["require_judge"])
        seen: dict = {}
        real = card.build_card_data

        def capture(run_dir, *, reviews_path=None, policy=None):
            seen["policy"] = policy
            return real(run_dir, reviews_path=reviews_path, policy=policy)

        with mock.patch.object(card, "build_card_data", side_effect=capture):
            status, _, err = self._cli(["card", str(self.run_dir)])
        self.assertEqual(status, 0, err)
        self.assertIsNone(seen["policy"], "no flag must leave the manifest policy intact")
        with mock.patch.object(card, "build_card_data", side_effect=capture):
            self._cli(["card", str(self.run_dir), "--accept-nits"])
        self.assertEqual(seen["policy"], AcceptancePolicy(accept_nits=True))

    def test_exported_ids_join_reviews_unblind_and_the_ledger(self):
        db = self.tmp / "ledger.sqlite3"
        status, _, err = self._cli(["run", "--corpus", str(self._corpus_file()),
                                    "--repo", str(self.repo), "--arms", "kimi",
                                    "--tasks", "t1", "--out", str(self.run_dir),
                                    "--ledger", str(db)])
        self.assertEqual(status, 0, err)
        dest = self.tmp / "packets"
        controller.export_blind_packets(self.run_dir, dest)
        (exported,) = [entry["blind_id"]
                       for entry in json.loads((dest / "packets.json").read_text())["packets"]]
        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        reviews = dest / "reviews.json"
        reviews.write_text(json.dumps({
            "judge": {"judge_type": "model", "judge_id": "gpt-6.3", "thinking": "high",
                      "experiment_sha256": manifest["experiment_sha256"],
                      "rubrics_sha256": manifest["rubrics_sha256"]},
            "packets": {exported: {"blind_id": exported, "verdict": {"ship": "yes"}}},
        }), encoding="utf-8")
        data = card.build_card_data(self.run_dir, reviews_path=reviews)
        self.assertEqual(data["judges"], {"model": 1})
        self.assertEqual(data["run"]["git_commit"], self.base_sha)

        self._write_judgments([exported], verdict={"ship": "yes", "note": "clean"})
        status, out, err = self._cli(["unblind", str(self.run_dir), "--ledger", str(db)])
        self.assertEqual(status, 0, err)
        self.assertEqual(json.loads(out)["ledger"]["judgments"], 1)
        from otto.calibration.ledger import CalibrationLedger

        ledger = CalibrationLedger(db)
        self.addCleanup(ledger.close)
        (row,) = ledger.query_rows()
        self.assertEqual(row["blind_id"], exported)
        self.assertEqual(row["task_id"], "t1")
        self.assertEqual(row["ship"], "yes")
        self.assertEqual(row["note"], "clean")
        self.assertIs(row["accepted"], True)
        self.assertEqual(row["veto_reasons"], [])

    def test_unblind_refuses_a_verdict_for_an_unknown_packet(self):
        self._run()
        self._write_judgments(["deadbeef"])
        status, _, err = self._cli(["unblind", str(self.run_dir), "--ledger",
                                    str(self.tmp / "ledger.sqlite3")])
        self.assertEqual(status, 1)
        self.assertIn("deadbeef", err)

    def test_unblind_records_the_cards_verdict_instead_of_a_null(self):
        db = self.tmp / "ledger.sqlite3"
        # An undeclared scope vetoes acceptance even though the objective check
        # passed, so the ledger must carry the card's `accepted`/`veto_reasons`.
        status, _, err = self._cli(["run", "--corpus", str(self._corpus_file(writable=None)),
                                    "--repo", str(self.repo), "--arms", "kimi",
                                    "--tasks", "t1", "--out", str(self.run_dir),
                                    "--ledger", str(db)])
        self.assertEqual(status, 0, err)
        card_data = card.build_card_data(self.run_dir)
        self.assertEqual(card_data["acceptance"]["rejected"], 1)
        self.assertEqual(card_data["vetoes"], {"scope_unknown": 1})
        (blind_id,) = [entry["blind_id"] for entry in
                       json.loads((self.run_dir / "private-key.json").read_text())["packets"]]
        self._write_judgments([blind_id], verdict={"ship": "yes"})
        status, _, err = self._cli(["unblind", str(self.run_dir), "--ledger", str(db)])
        self.assertEqual(status, 0, err)
        from otto.calibration.ledger import CalibrationLedger

        ledger = CalibrationLedger(db)
        self.addCleanup(ledger.close)
        (row,) = ledger.query_rows()
        self.assertIsNotNone(row["accepted"], "the ledger must never keep a NULL acceptance")
        self.assertIs(row["accepted"], False, "a scope veto dominates a favourable verdict")
        self.assertEqual(row["veto_reasons"], ["scope_unknown"],
                         "the ledger carries the card's veto reasons")

    def test_the_card_refuses_a_verdict_for_an_unknown_packet(self):
        self._run()
        reviews = self.tmp / "reviews.json"
        reviews.write_text(json.dumps({
            "judge": {"judge_type": "model", "judge_id": "gpt-6.3", "thinking": None},
            "packets": {"deadbeef": {"verdict": {"ship": "yes"}}},
        }), encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            card.build_card_data(self.run_dir, reviews_path=reviews)
        self.assertIn("deadbeef", str(caught.exception))

    def test_the_card_refuses_reviews_for_another_experiment(self):
        self._run()
        reviews = self.tmp / "reviews.json"
        reviews.write_text(json.dumps({
            "judge": {"judge_type": "model", "judge_id": "gpt-6.3", "thinking": None,
                      "experiment_sha256": "0" * 64},
            "packets": {},
        }), encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            card.build_card_data(self.run_dir, reviews_path=reviews)
        self.assertIn("experiment_sha256", str(caught.exception))

    def test_cli_run_writes_the_campaign_and_its_trials_to_a_ledger(self):
        db = self.tmp / "ledger.sqlite3"
        corpus_file = self._corpus_file()
        status, out, err = self._cli(["run", "--corpus", str(corpus_file),
                                      "--repo", str(self.repo), "--arms", "kimi",
                                      "--tasks", "t1", "--out", str(self.run_dir),
                                      "--ledger", str(db)])
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        manifest = json.loads((self.run_dir / "manifest.json").read_text())
        self.assertEqual(payload["campaign_id"], manifest["campaign_id"])
        self.assertEqual(payload["ledger"]["trials"], 1)
        self.assertTrue(payload["ok"])
        from otto.calibration.ledger import CalibrationLedger

        ledger = CalibrationLedger(db)
        self.addCleanup(ledger.close)
        (row,) = ledger.query_rows()
        self.assertEqual(row["campaign_id"], manifest["campaign_id"])
        self.assertEqual(row["experiment_sha256"], manifest["experiment_sha256"])
        self.assertEqual(row["arm"], "kimi")
        self.assertEqual(row["integrity_status"], "ok")
        self.assertEqual(row["scope_status"], "clean")
        self.assertEqual(row["turns"], 1)
        self.assertIs(row["objective_pass"], True)

    def test_cli_run_executes_the_exact_units_it_is_given(self):
        status, _, err = self._cli(["run", "--corpus", str(self._corpus_file()),
                                    "--repo", str(self.repo), "--arms", "kimi,sonnet",
                                    "--tasks", "t1", "--units", "t1:kimi:0,t1:sonnet:2",
                                    "--out", str(self.run_dir), "--no-ledger"])
        self.assertEqual(status, 0, err)
        rows = sorted((row["case_id"], row["arm"], row["trial_index"]) for row in self._rows())
        self.assertEqual(rows, [("t1", "kimi", 0), ("t1", "sonnet", 2)])

    def test_cli_run_can_opt_out_of_the_ledger(self):
        corpus_file = self._corpus_file()
        status, out, err = self._cli(["run", "--corpus", str(corpus_file),
                                      "--repo", str(self.repo), "--arms", "kimi",
                                      "--out", str(self.run_dir), "--no-ledger"])
        self.assertEqual(status, 0, err)
        self.assertNotIn("ledger", json.loads(out))

    def test_cli_exits_non_zero_when_the_judge_or_ec2_fails(self):
        args = _parser().parse_args(
            ["calibrate", "judge", str(self.tmp / "blind"), "--model", "gpt-6.3",
             "--out", str(self.tmp / "judge.json")])
        for verdict, expected in (({"ok": True}, 0), ({"ok": False, "error": "no packet"}, 1)):
            with self.subTest(verdict=verdict):
                with mock.patch.object(judge, "run_judge", return_value=dict(verdict)):
                    self.assertEqual(calibrate_cli._judge(args), expected)

        class _Config:
            @staticmethod
            def from_env():
                return {}

        for files, expected in (([], 1), (["results.json"], 0)):
            with self.subTest(files=files):
                state = self.tmp / f"ec2-state-{len(files)}"
                ec2_args = _parser().parse_args(
                    ["calibrate", "ec2", "--tasks", "t1", "--arms", "kimi", "--live",
                     "--collect", "--state-dir", str(state), "--campaign-id", "cal",
                     "--host-name", "otto-cal-dedicated"])
                transport = _FakeTransport(files=files)
                with mock.patch.object(ec2, "_fleet_transport",
                                       return_value=(_Config, lambda cfg: transport)):
                    self.assertEqual(calibrate_cli._ec2(ec2_args), expected,
                                     "a live shard is only a success once it is collected")
                self.assertEqual(transport.submitted, 1)

    def test_cli_handlers_run_against_a_real_run(self):
        self._run()
        for argv in (["calibrate", "unblind", str(self.run_dir), "--no-ledger"],
                     ["calibrate", "ledger", "--db", str(self.tmp / "ledger.sqlite3"),
                      "status"],
                     ["calibrate", "export-blind", str(self.run_dir),
                      str(self.tmp / "cli-packets")]):
            with self.subTest(argv=argv):
                stdout, stderr = io.StringIO(), io.StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    status = otto_main(argv)
                self.assertEqual(status, 0, stderr.getvalue())
                self.assertTrue(json.loads(stdout.getvalue()))

    # -- provenance (Rules K18-K20) -----------------------------------------
    def test_a_multi_model_turn_records_the_substitution_not_unknown(self):
        """Rule K2/K19: several observed selectors never launder a substitution."""
        pin = "gpt-6.3-astra"
        # A single selector that matches the pin is the identity (prefix/date tolerated).
        self.assertEqual(
            controller._observed_identity(
                TurnRecord(observed=("replay-openai/gpt-6.3-astra",)), pin),
            "replay-openai/gpt-6.3-astra")
        # No independent observation at all is the sentinel.
        self.assertEqual(
            controller._observed_identity(TurnRecord(observed=()), pin), UNKNOWN_OBSERVED)
        # A mid-run fallback reports two models; the offending selector is recorded,
        # never ``unknown``, so the trial is flagged substituted (Rule K19).
        turn = TurnRecord(
            observed=("replay-openai/gpt-6.3-astra", "replay-openai/gpt-6.2-borealis"))
        identity = controller._observed_identity(turn, pin)
        self.assertEqual(identity, "replay-openai/gpt-6.2-borealis")
        self.assertEqual(provenance_flag(pin, identity), "substituted")

    def test_the_frozen_selection_is_recorded_once_before_execution(self):
        """Rule K20: a post-freeze env change never re-resolves what the pin admitted."""
        os.environ.pop("REPLAY_THINKING", None)
        self.addCleanup(os.environ.pop, "REPLAY_THINKING", None)
        self.assertEqual(providers.thinking_for("kimi"), "high")
        real_turn = self._turn

        def turn(arm, source, prompt, out, timeout, live, **kwargs):
            os.environ["REPLAY_THINKING"] = "medium"  # mutated after the freeze
            return real_turn(arm, source, prompt, out, timeout, live, **kwargs)

        with mock.patch.object(controller.providers, "run_omp_turn", side_effect=turn):
            self._run()
        (row,) = self._rows()
        self.assertEqual(row["frozen_selection"]["thinking"], "high",
                         "the frozen selection must be resolved before execution, once")
        self.assertEqual(row["arm_model"], providers.arm_spec("kimi").model)
        self.assertEqual(providers.thinking_for("kimi"), "medium", "the env really moved")

    def test_an_unavailable_pinned_arm_refuses_and_never_substitutes(self):
        """Rule K1/K18: an unresolvable arm pin refuses; it is never substituted."""
        os.environ.pop("REPLAY_OLLAMA_MODEL", None)
        self.addCleanup(os.environ.pop, "REPLAY_OLLAMA_MODEL", None)
        run_omp_turn = controller.providers.run_omp_turn
        corpus = self._corpus()
        # The ollama arm's pin is an env-provided tag; with none set the unit
        # refuses and executes nothing -- it never falls back to another model.
        record = controller._run_unit(
            corpus=corpus, case=corpus.cases["t1"], repo=self.repo, arm="qwen", trial=0,
            run_dir=self.tmp / "run-qwen", mode="dispatch", live=False, timeout=60,
            pin=None, policy=AcceptancePolicy())
        self.assertEqual(run_omp_turn.call_count, 0,
                         "an unavailable pin must never execute a substitute")
        self.assertEqual(record["integrity_status"], "infra_error")
        self.assertIn("REPLAY_OLLAMA_MODEL", str(record["error"]))
        self.assertEqual(record["observed_model"], UNKNOWN_OBSERVED)
        self.assertEqual(record["flag"], "none")
        # An unknown arm name refuses the plan outright, too.
        with self.assertRaises(ValueError):
            controller.run_campaign(corpus, repo=self.repo, arms=["kimi"],
                                    out=self.tmp / "run-unknown",
                                    units=[("t1", "no-such-arm", 0)])


if __name__ == "__main__":
    unittest.main()
