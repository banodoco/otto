"""Focused proof for the in-repo AWS EC2 fleet launcher.

The launcher lives in ``deploy/aws/driver/ec2_fleet_transport.py`` and
``deploy/aws/driver/ec2_cli.py``; the procedure that uses it is
``guidance/workstreams/farm-worker-tasks.md``. The proof drives the transport
with an injected ``invoker`` (and a fake ``aws`` for one end-to-end pass), so no
account, credential, socket, network or real fleet is involved:

- the request body is written to a ``0600`` file and handed to the CLI with
  ``fileb://``, so no prompt fragment reaches ``argv``;
- a bearer token is passed through the child environment, never the command line;
- prompts are bounded to 3000 UTF-8 bytes, runtimes to 10-120 minutes and job
  identities to a 32-hex idempotency token;
- a fleet error is surfaced as a refusal with its reason code;
- ``reconcile_branch`` reads the remote with ``git ls-remote`` so pushed work is
  found even when the worker never uploaded its output;
- the command line refuses cleanly and prints one JSON object per success;
- no file under the driver carries an account identifier, ARN or secret.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "aws"))

from driver import ec2_cli  # noqa: E402  (imported from the deploy tree)
from driver import ec2_fleet_transport as fleet  # noqa: E402
from driver.job_store import JobRecord, JobStore, default_jobs_path  # noqa: E402
from otto.runtime import allocation as allocation_mod  # noqa: E402

LAUNCHER_DIR = ROOT / "deploy" / "aws" / "driver"
INSTANCE_ID = "i-" + "0123456789abcdef0"
JOB_ID = "0f" * 16
COMMAND_ID = "1a2b3c4d" + "-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
REPO_URL = "https://example.invalid/otto.git"

# The ARN prefix and the documentation placeholder account are assembled from
# parts so this scanner's own source does not resemble a committed ARN or
# account id when the repository is grepped.
ARN_PREFIX = "arn:" + "aws:"
DOC_PLACEHOLDER_ACCOUNT = "123456" + "789012"

#: The files this change owns; they must carry no ARN literal at all. The
#: adapter hands the driver a decoded ``otto-ec2`` handle, never an ARN.
LAUNCHER_FILES = ("__init__.py", "ec2_cli.py", "ec2_fleet_transport.py",
                  "ec2_task_driver.py", "job_store.py", "README.md")

FORBIDDEN_LITERALS = (
    ("private key block", re.compile("-----" + "BEGIN")),
    ("AWS access key id", re.compile("AKIA" + "[0-9A-Z]{16}")),
    ("quoted secret", re.compile(
        r"(?i)\b(secret|token|bearer|password|passwd|api[_-]?key)\b\s*[:=]\s*"
        r"[\"'][A-Za-z0-9+/_=.-]{16,}[\"']")),
    ("ARN embedding an account id",
     re.compile(re.escape(ARN_PREFIX) + r"[^\s\"'`]*:\d{12}")),
)
ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
ANY_ARN = re.compile(re.escape(ARN_PREFIX))


def config(**overrides) -> fleet.Ec2FleetConfig:
    values = {"function_arn": "fleet-function", "region": "eu-west-1"}
    values.update(overrides)
    return fleet.Ec2FleetConfig(**values)


class Recorder:
    """An injected ``invoker`` that records each planned command."""

    def __init__(self, response: object = None) -> None:
        self.invocations: list[fleet.Invocation] = []
        self.response = {"ok": True} if response is None else response

    def __call__(self, invocation: fleet.Invocation):
        self.invocations.append(invocation)
        return self.response

    @property
    def last_payload(self) -> dict:
        return json.loads(self.invocations[-1].payload)


class ConfigTests(unittest.TestCase):
    def test_missing_function_arn_is_refused(self):
        with self.assertRaises(fleet.ConfigError) as caught:
            fleet.Ec2FleetConfig()
        self.assertIn("OTTO_AWS_FLEET_FUNCTION", str(caught.exception))

    def test_blank_function_arn_is_refused(self):
        with self.assertRaises(fleet.ConfigError):
            fleet.Ec2FleetConfig(function_arn="   ")

    def test_from_env_reads_every_documented_variable(self):
        built = fleet.Ec2FleetConfig.from_env({
            "OTTO_AWS_FLEET_FUNCTION": "fleet-function",
            "OTTO_AWS_REGION": "ap-south-1",
            "OTTO_AWS_PROFILE": "worker",
            "OTTO_AWS_BEARER_FILE": "/tmp/bearer",
            "OTTO_AWS_BIN": "/custom/aws",
        })
        self.assertEqual(built.function_arn, "fleet-function")
        self.assertEqual(built.region, "ap-south-1")
        self.assertEqual(built.profile, "worker")
        self.assertEqual(built.bearer_file, "/tmp/bearer")
        self.assertEqual(built.aws_bin, "/custom/aws")

    def test_from_env_defaults_region_and_refuses_without_function(self):
        self.assertEqual(fleet.Ec2FleetConfig.from_env(
            {"OTTO_AWS_FLEET_FUNCTION": "fn"}).region, fleet.DEFAULT_REGION)
        with self.assertRaises(fleet.ConfigError):
            fleet.Ec2FleetConfig.from_env({})

    def test_aws_bin_detection_prefers_the_override_then_a_real_path(self):
        self.assertEqual(fleet.detect_aws_bin({"OTTO_AWS_BIN": "/opt/aws"}), "/opt/aws")
        local = os.path.expanduser("~/.local/opt/omp-aws-cli/aws")
        with patch.object(fleet.os.path, "exists", side_effect=lambda p: p == local):
            self.assertEqual(fleet.detect_aws_bin({}), local)
        with patch.object(fleet.os.path, "exists", return_value=False), \
                patch.object(fleet.shutil, "which", return_value="/usr/bin/aws"):
            self.assertEqual(fleet.detect_aws_bin({}), "aws")
        with patch.object(fleet.os.path, "exists", return_value=False), \
                patch.object(fleet.shutil, "which", return_value=None):
            self.assertEqual(fleet.detect_aws_bin({}), "aws")


class InvocationTests(unittest.TestCase):
    def test_payload_is_a_0600_file_and_the_prompt_never_reaches_argv(self):
        seen: dict = {}
        secret = "PROMPT-SECRET-" + "x" * 40

        def invoker(invocation):
            seen["mode"] = stat.S_IMODE(os.stat(invocation.payload_path).st_mode)
            seen["body"] = invocation.payload_path.read_bytes()
            seen["argv"] = list(invocation.argv)
            return {"ok": True}

        transport = fleet.Ec2FleetTransport(config(), invoker=invoker)
        transport.submit_job(instance_id=INSTANCE_ID, prompt=secret, model="X",
                             minutes=30, workspace="home")
        self.assertEqual(seen["mode"], fleet.PAYLOAD_FILE_MODE)
        self.assertNotIn(secret, " ".join(seen["argv"]))
        self.assertIn(secret.encode(), seen["body"])

    def test_argv_names_the_function_region_and_payload_file(self):
        recorder = Recorder()
        fleet.Ec2FleetTransport(config(profile="worker"), invoker=recorder).list_hosts()
        argv = list(recorder.invocations[-1].argv)
        self.assertEqual(argv[0], "aws")
        self.assertEqual(argv[1:3], ["lambda", "invoke"])
        self.assertEqual(argv[argv.index("--function-name") + 1], "fleet-function")
        self.assertEqual(argv[argv.index("--region") + 1], "eu-west-1")
        self.assertEqual(argv[argv.index("--profile") + 1], "worker")
        payload = argv[argv.index("--payload") + 1]
        self.assertTrue(payload.startswith("fileb://"), payload)
        self.assertTrue(payload.endswith("request.json"), payload)

    def test_bearer_token_travels_in_the_child_environment_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            token_file = Path(tmp) / "bearer"
            token_file.write_text("s3cr3t-token\n", encoding="utf-8")
            recorder = Recorder()
            transport = fleet.Ec2FleetTransport(
                config(bearer_file=str(token_file)), invoker=recorder)
            transport.list_hosts()
            invocation = recorder.invocations[-1]
            self.assertEqual(invocation.env, {"OTTO_FLEET_BEARER": "s3cr3t-token"})
            self.assertNotIn("s3cr3t-token", " ".join(invocation.argv))

    def test_missing_bearer_file_is_a_config_error(self):
        transport = fleet.Ec2FleetTransport(
            config(bearer_file="/no/such/bearer"), invoker=Recorder())
        with self.assertRaises(fleet.ConfigError):
            transport.list_hosts()

    def test_repeated_calls_serialise_identically_for_a_given_payload(self):
        payload = {"action": "status", "instance_id": INSTANCE_ID}
        with tempfile.TemporaryDirectory() as tmp:
            first = fleet.build_invocation(config(), payload, tmp)
            second = fleet.build_invocation(config(), payload, tmp)
        self.assertEqual(first.payload, second.payload)
        self.assertEqual(fleet.canonical_payload(payload), first.payload)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.recorder = Recorder()
        self.transport = fleet.Ec2FleetTransport(config(), invoker=self.recorder)
        self.base = dict(instance_id=INSTANCE_ID, model="X", minutes=30, workspace="home")

    def submit(self, **overrides):
        fields = dict(self.base)
        fields["prompt"] = "hello"
        fields.update(overrides)
        return self.transport.submit_job(**fields)

    def test_prompt_at_the_byte_limit_is_accepted_and_one_byte_over_is_refused(self):
        self.submit(prompt="a" * fleet.PROMPT_LIMIT_BYTES)
        with self.assertRaises(fleet.ValidationError):
            self.submit(prompt="a" * (fleet.PROMPT_LIMIT_BYTES + 1))

    def test_multibyte_prompt_is_measured_in_bytes(self):
        # Two-byte characters: 1500 of them are exactly 3000 bytes.
        self.submit(prompt="\u00e9" * 1500)
        with self.assertRaises(fleet.ValidationError):
            self.submit(prompt="\u00e9" * 1501)

    def test_minutes_are_bounded_to_the_window(self):
        self.submit(minutes=fleet.MIN_MINUTES)
        self.submit(minutes=fleet.MAX_MINUTES)
        for value in (fleet.MIN_MINUTES - 1, fleet.MAX_MINUTES + 1, True, 30.0, "30", None):
            with self.assertRaises(fleet.ValidationError):
                self.submit(minutes=value)

    def test_job_id_is_a_32_hex_idempotency_token(self):
        result = self.submit()
        self.assertRegex(result["job_id"], fleet.JOB_ID_PATTERN)
        self.assertEqual(result["job_id"], self.recorder.last_payload["job_id"])
        self.submit(job_id=JOB_ID)
        self.assertEqual(self.recorder.last_payload["job_id"], JOB_ID)
        for bad in ("", "ABC", "0f" * 15, "0f" * 17, "ZZ" * 16, JOB_ID.upper()):
            with self.assertRaises(fleet.ValidationError):
                self.submit(job_id=bad)

    def test_resume_job_prepends_a_directive_to_the_prompt(self):
        self.submit(resume_job=JOB_ID)
        self.assertEqual(self.recorder.last_payload["prompt"],
                         f"{fleet.RESUME_JOB_HEADER}{JOB_ID}\nhello")
        self.submit()
        self.assertEqual(self.recorder.last_payload["prompt"], "hello")
        for bad in ("", "ABC", "0f" * 15, "0f" * 17, "ZZ" * 16, JOB_ID.upper()):
            with self.subTest(resume_job=bad):
                with self.assertRaises(fleet.ValidationError):
                    self.submit(resume_job=bad)

    def test_the_resume_directive_counts_against_the_prompt_limit(self):
        header = f"{fleet.RESUME_JOB_HEADER}{JOB_ID}\n"
        self.submit(resume_job=JOB_ID, prompt="a" * (fleet.PROMPT_LIMIT_BYTES - len(header)))
        with self.assertRaises(fleet.ValidationError):
            self.submit(resume_job=JOB_ID,
                        prompt="a" * (fleet.PROMPT_LIMIT_BYTES - len(header) + 1))

    def test_a_malformed_resume_job_is_refused_before_any_request(self):
        before = len(self.recorder.invocations)
        with self.assertRaises(fleet.ValidationError):
            self.submit(resume_job="nope")
        self.assertEqual(len(self.recorder.invocations), before)

    def test_required_text_fields_reject_empty_values(self):
        for field in ("instance_id", "model", "workspace"):
            with self.assertRaises(fleet.ValidationError):
                self.submit(**{field: "  "})
        with self.assertRaises(fleet.ValidationError):
            self.submit(prompt="   ")

    def test_instance_ids_must_be_well_formed(self):
        for bad in ("i-1", "i-0dccd17a02fdcf57", "i-0dccd17a02fdcf5766", "0dccd17a02fdcf576", ""):
            with self.assertRaises(fleet.ValidationError):
                self.submit(instance_id=bad)
        self.submit(instance_id=INSTANCE_ID)
        self.assertEqual(self.recorder.last_payload["instance_id"], INSTANCE_ID)

    def test_workspace_and_tool_mode_are_closed_sets(self):
        for workspace in fleet.WORKSPACES:
            self.submit(workspace=workspace)
            self.assertEqual(self.recorder.last_payload["workspace"], workspace)
        for tools in fleet.TOOL_MODES:
            self.submit(tools=tools)
            self.assertEqual(self.recorder.last_payload["tools"], tools)
        for bad in ("/work", "HOME", "astrid ", ""):
            with self.assertRaises(fleet.ValidationError):
                self.submit(workspace=bad)
        for bad in ("git,python", "true", "ON", "", ["git"]):
            with self.assertRaises(fleet.ValidationError):
                self.submit(tools=bad)

    def test_minutes_are_sent_as_text_because_the_function_parses_them(self):
        self.submit(minutes=90)
        self.assertEqual(self.recorder.last_payload["minutes"], "90")

    def test_a_budget_over_1800_seconds_is_accepted_and_sent_as_minutes(self):
        # 1800s is exactly 30 minutes, the elapsed budget a job is timed on; a
        # longer budget must still reach the worker as an integer of minutes.
        for minutes in (fleet.MIN_MINUTES, 30, 31, 90, fleet.MAX_MINUTES):
            with self.subTest(minutes=minutes):
                self.submit(minutes=minutes)
                self.assertEqual(self.recorder.last_payload["minutes"], str(minutes))

    def test_run_owner_is_threaded_when_given_and_omitted_when_absent(self):
        self.submit(owner="otto-a")
        self.assertEqual(self.recorder.last_payload["owner"], "otto-a")
        self.submit()
        self.assertNotIn("owner", self.recorder.last_payload)
        with self.assertRaises(fleet.ValidationError):
            self.submit(owner="Otto_A")


class DeadlineTests(unittest.TestCase):
    """H1: ``--minutes`` drives the run poll deadline, not a fixed 1800s."""

    def setUp(self):
        # Keep model resolution hermetic: no operator routing file is consulted.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = patch.object(Path, "home", staticmethod(lambda: Path(directory.name)))
        home.start()
        self.addCleanup(home.stop)

    def args(self, minutes, timeout=None):
        return argparse.Namespace(
            instance_id=INSTANCE_ID, prompt="hi", prompt_file=None, model="vendor/model-x",
            route=None, routing_file=None, minutes=minutes, workspace="home", tools="on",
            job_id=None, resume_job=None, owner=None, detach=False, command_id=None,
            interval=600.0, timeout=timeout, detach_wait=0.0, inner_timeout=None)

    def test_the_deadline_is_the_budget_plus_a_drain_margin(self):
        self.assertEqual(ec2_cli.poll_deadline_seconds(90, None),
                         5400.0 + ec2_cli.DRAIN_MARGIN_SECONDS)
        self.assertEqual(ec2_cli.poll_deadline_seconds(fleet.MIN_MINUTES, None),
                         600.0 + ec2_cli.DRAIN_MARGIN_SECONDS)
        # An explicit --timeout still wins, unchanged.
        self.assertEqual(ec2_cli.poll_deadline_seconds(90, 42.0), 42.0)

    def test_a_run_over_1800s_polls_until_the_job_is_terminal(self):
        class Clock:
            def __init__(self):
                self.t = 0.0

            def monotonic(self):
                return self.t

            def sleep(self, seconds):
                self.t += seconds

        clock = Clock()

        class Fleet:
            def submit_job(self, **kwargs):
                return {"job_id": JOB_ID, "command_id": COMMAND_ID}

            def poll_result(self, *args):
                return {"status": "Success" if clock.t >= 2000.0 else "InProgress"}

        with patch.object(ec2_cli, "time", clock):
            result = ec2_cli._run(self.args(minutes=90), Fleet())
        self.assertEqual(result["status"], "Success")
        self.assertGreaterEqual(clock.t, 2000.0)


class OperationTests(unittest.TestCase):
    def setUp(self):
        self.recorder = Recorder()
        self.transport = fleet.Ec2FleetTransport(config(), invoker=self.recorder)

    def test_every_method_maps_to_one_named_action(self):
        self.transport.list_hosts()
        self.transport.launch_host("otto-a", "t3.large")
        self.transport.start_host(INSTANCE_ID)
        self.transport.stop_host(INSTANCE_ID)
        self.transport.terminate_host(INSTANCE_ID, INSTANCE_ID)
        self.transport.status(INSTANCE_ID)
        self.transport.ready(INSTANCE_ID)
        self.transport.extend_host(INSTANCE_ID, 60)
        self.transport.submit_job(instance_id=INSTANCE_ID, prompt="hi", model="X",
                                  minutes=30, workspace="home", tools="on")
        self.transport.poll_result(JOB_ID, INSTANCE_ID, COMMAND_ID)
        self.transport.messages(JOB_ID)
        self.transport.outputs(JOB_ID)
        payloads = [json.loads(inv.payload) for inv in self.recorder.invocations]
        self.assertEqual([item["action"] for item in payloads], [
            "list", "launch", "start", "stop", "terminate", "status", "ready",
            "extend", "run", "result", "messages", "outputs",
        ])
        self.assertEqual(payloads[1], {"action": "launch", "name": "otto-a",
                                       "instance_type": "t3.large"})
        self.assertEqual(payloads[4], {"action": "terminate",
                                       "instance_id": INSTANCE_ID,
                                       "confirm": INSTANCE_ID})
        self.assertEqual(payloads[7], {"action": "extend", "instance_id": INSTANCE_ID,
                                       "minutes": "60"})
        self.assertEqual(payloads[8]["workspace"], "home")
        self.assertEqual(payloads[9]["command_id"], COMMAND_ID)

    def test_launch_refuses_an_unknown_size_or_a_bad_name(self):
        with self.assertRaises(fleet.ValidationError):
            self.transport.launch_host("otto-a", "g6.xlarge")
        with self.assertRaises(fleet.ValidationError):
            self.transport.launch_host("", "t3.large")
        with self.assertRaises(fleet.ValidationError):
            self.transport.launch_host("Otto_A", "t3.large")

    def test_terminate_refuses_a_confirmation_that_does_not_match(self):
        with self.assertRaises(fleet.ValidationError):
            self.transport.terminate_host(INSTANCE_ID, "i-00000000000000000")
        self.assertEqual(self.recorder.invocations, [])

    def test_owner_is_threaded_when_given_and_omitted_when_absent(self):
        self.transport.launch_host("otto-a", "t3.large", owner="otto-a")
        self.assertEqual(self.recorder.last_payload["owner"], "otto-a")
        self.transport.launch_host("otto-a", "t3.large")
        self.assertNotIn("owner", self.recorder.last_payload)
        self.transport.extend_host(INSTANCE_ID, 60, owner="otto-a")
        self.assertEqual(self.recorder.last_payload["owner"], "otto-a")
        self.transport.extend_host(INSTANCE_ID, 60)
        self.assertNotIn("owner", self.recorder.last_payload)

    def test_extend_minutes_are_bounded_to_the_window(self):
        self.transport.extend_host(INSTANCE_ID, fleet.MIN_MINUTES)
        self.transport.extend_host(INSTANCE_ID, fleet.MAX_EXTEND_MINUTES)
        for value in (fleet.MIN_MINUTES - 1, fleet.MAX_EXTEND_MINUTES + 1,
                      True, 30.0, "30", None):
            with self.assertRaises(fleet.ValidationError):
                self.transport.extend_host(INSTANCE_ID, value)

    def test_extend_sends_minutes_as_text_like_the_function_parses_them(self):
        self.transport.extend_host(INSTANCE_ID, 90)
        self.assertEqual(self.recorder.last_payload["minutes"], "90")

    def test_a_malformed_owner_is_refused_before_any_request(self):
        for bad in ("", "Otto_A", "1otto", "otto a", "a" * 41, "-otto", "otto."):
            with self.subTest(owner=bad):
                with self.assertRaises(fleet.ValidationError):
                    self.transport.extend_host(INSTANCE_ID, 60, owner=bad)
                with self.assertRaises(fleet.ValidationError):
                    self.transport.launch_host("otto-a", "t3.large", owner=bad)

    def test_extend_refuses_a_malformed_instance_id(self):
        with self.assertRaises(fleet.ValidationError):
            self.transport.extend_host("i-1", 60)
        self.assertEqual(self.recorder.invocations, [])


class ErrorTests(unittest.TestCase):
    def test_a_fleet_error_becomes_a_refusal_with_its_reason_code(self):
        recorder = Recorder({"error": {"code": "busy", "message": "no free host"}})
        transport = fleet.Ec2FleetTransport(
            config(), invoker=recorder, retry=fleet.RetryPolicy(max_attempts=1))
        with self.assertRaises(fleet.FleetRefused) as caught:
            transport.status(INSTANCE_ID)
        self.assertEqual(caught.exception.reason_code, "busy")
        self.assertIn("no free host", str(caught.exception))

    def test_a_non_object_response_is_an_invocation_error(self):
        transport = fleet.Ec2FleetTransport(config(), invoker=Recorder(["not", "an", "object"]))
        with self.assertRaises(fleet.InvocationError):
            transport.list_hosts()


class ReconcileTests(unittest.TestCase):
    def test_a_pushed_branch_is_reported_with_its_head(self):
        sha = "b" * 40
        seen: dict = {}

        def git_runner(argv):
            seen["argv"] = list(argv)
            return 0, f"{sha}\trefs/heads/otto/task-1\n"

        transport = fleet.Ec2FleetTransport(config(), git_runner=git_runner)
        result = transport.reconcile_branch(REPO_URL, "otto/task-1")
        self.assertEqual(result, {"repo": REPO_URL, "branch": "otto/task-1",
                                  "ref": "refs/heads/otto/task-1", "sha": sha, "present": True})
        self.assertEqual(seen["argv"], ["git", "ls-remote", "--heads", REPO_URL,
                                        "refs/heads/otto/task-1"])

    def test_an_unpushed_branch_is_reported_absent(self):
        transport = fleet.Ec2FleetTransport(config(), git_runner=lambda argv: (0, ""))
        result = transport.reconcile_branch(REPO_URL, "otto/missing")
        self.assertFalse(result["present"])
        self.assertIsNone(result["sha"])

    def test_a_failed_git_call_is_an_invocation_error(self):
        transport = fleet.Ec2FleetTransport(config(), git_runner=lambda argv: (128, ""))
        with self.assertRaises(fleet.InvocationError):
            transport.reconcile_branch(REPO_URL, "otto/task-1")


class SubprocessTests(unittest.TestCase):
    def test_the_default_invoker_runs_the_cli_without_the_prompt_in_argv(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            script = tmp / "aws"
            capture = tmp / "argv.txt"
            script.write_text(
                "#!/bin/sh\n"
                ': > "$OTTO_AWS_ARGV_CAPTURE"\n'
                'for a in "$@"; do printf \'%s\\n\' "$a" >> "$OTTO_AWS_ARGV_CAPTURE"; done\n'
                'for last in "$@"; do :; done\n'
                "printf '%s' '{\"ok\": true, \"hosts\": []}' > \"$last\"\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
            transport = fleet.Ec2FleetTransport(
                config(aws_bin=str(script)), env={"OTTO_AWS_ARGV_CAPTURE": str(capture)})
            prompt = "PROMPT-IN-ARGV-CHECK"
            result = transport.submit_job(instance_id=INSTANCE_ID, prompt=prompt, model="X",
                                          minutes=20, workspace="home")
            self.assertTrue(result["ok"])
            argv = capture.read_text(encoding="utf-8")
            self.assertNotIn(prompt, argv)
            self.assertIn("lambda\n", argv)
            self.assertIn("--function-name\n", argv)


class CliTests(unittest.TestCase):
    def setUp(self):
        # A model that names no route must not resolve against the operator's own
        # ``~/.omp/agent/model-routing.yaml``; the driver is hermetic here.
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = patch.object(Path, "home", staticmethod(lambda: Path(directory.name)))
        home.start()
        self.addCleanup(home.stop)

    def run_cli(self, argv, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ec2_cli.main(argv, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def transport(self, response=None, git_output=""):
        recorder = Recorder(response)
        return fleet.Ec2FleetTransport(
            config(), invoker=recorder, git_runner=lambda argv: (0, git_output))

    def test_help_exits_zero_for_the_program_and_every_subcommand(self):
        parser = ec2_cli.build_parser()
        subparsers = next(a for a in parser._actions
                          if isinstance(a, argparse._SubParsersAction))
        self.assertEqual(set(subparsers.choices), {
            "list", "launch", "start", "stop", "terminate", "status", "ready",
            "extend", "run", "collect", "messages", "outputs", "result",
            "reconcile-branch", "reconcile-task"})
        for argv in (["--help"], *[[name, "--help"] for name in subparsers.choices]):
            with self.assertRaises(SystemExit) as caught:
                with contextlib.redirect_stdout(io.StringIO()):
                    ec2_cli.main(argv)
            self.assertEqual(caught.exception.code, 0)

    def test_each_command_dispatches_to_its_operation(self):
        cases = [
            (["list"], "list", None),
            (["launch", "--name", "otto-loop-mgr", "--size", "t3.large",
              "--owner", "otto-loop-mgr"], "launch", None),
            (["start", "--instance-id", INSTANCE_ID], "start", None),
            (["stop", "--instance-id", INSTANCE_ID], "stop", None),
            (["terminate", "--instance-id", INSTANCE_ID, "--confirm", INSTANCE_ID],
             "terminate", None),
            (["status", "--instance-id", INSTANCE_ID], "status", None),
            (["ready", "--instance-id", INSTANCE_ID], "ready", None),
            (["extend", "--instance-id", INSTANCE_ID, "--minutes", "60",
              "--owner", "otto-loop-mgr"], "extend", None),
            (["messages", "--job-id", JOB_ID], "messages", None),
            (["outputs", "--job-id", JOB_ID], "outputs", None),
            (["result", "--job-id", JOB_ID, "--instance-id", INSTANCE_ID, "--command-id", COMMAND_ID],
             "result", None),
            (["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
              "--minutes", "30", "--workspace", "home", "--tools", "on", "--detach", "--detach-wait", "0"],
             "run", None),
            (["reconcile-branch", "--repo-url", REPO_URL, "--branch", "otto/task-1"],
             None, "refs/heads/otto/task-1"),
        ]
        for argv, action, git_output in cases:
            with self.subTest(argv=argv):
                transport = self.transport({"ok": True, "status": "Success"},
                                           git_output=f"{'c' * 40}\t{git_output}\n" if git_output else "")
                code, out, err = self.run_cli(argv, transport=transport)
                self.assertEqual(code, 0, err)
                payload = json.loads(out)
                if action is None:  # reconcile-branch reads git, not the function
                    self.assertTrue(payload["present"])
                    self.assertEqual(payload["ref"], git_output)
                    continue
                self.assertTrue(payload["ok"])
                self.assertEqual(json.loads(transport._invoker.invocations[-1].payload)["action"],
                                 action)

    def test_extend_and_the_owner_flag_reach_the_request(self):
        transport = self.transport({"ok": True})
        code, out, err = self.run_cli(
            ["extend", "--instance-id", INSTANCE_ID, "--minutes", "60",
             "--owner", "otto-loop-mgr"], transport=transport)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["ok"], True)
        self.assertEqual(transport._invoker.last_payload, {
            "action": "extend", "instance_id": INSTANCE_ID,
            "minutes": "60", "owner": "otto-loop-mgr"})
        for argv in (
            ["launch", "--name", "otto-loop-mgr", "--size", "t3.large", "--owner", "otto-loop-mgr"],
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--owner", "otto-loop-mgr", "--detach", "--detach-wait", "0"],
        ):
            with self.subTest(argv=argv):
                code, _, err = self.run_cli(argv, transport=transport)
                self.assertEqual(code, 0, err)
                self.assertEqual(transport._invoker.last_payload["owner"], "otto-loop-mgr")

    def test_extend_without_owner_omits_it_from_the_request(self):
        transport = self.transport({"ok": True})
        code, _, err = self.run_cli(
            ["extend", "--instance-id", INSTANCE_ID, "--minutes", "60"], transport=transport)
        self.assertEqual(code, 0, err)
        self.assertEqual(transport._invoker.last_payload,
                         {"action": "extend", "instance_id": INSTANCE_ID, "minutes": "60"})

    def test_run_detach_returns_the_job_identity(self):
        transport = self.transport({"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID})
        code, out, _ = self.run_cli(
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--tools", "on", "--detach", "--detach-wait", "0"],
            transport=transport)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["job_id"], JOB_ID)
        self.assertEqual(json.loads(out)["command_id"], COMMAND_ID)

    def test_run_minutes_reaches_the_request_payload(self):
        transport = self.transport({"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID})
        code, out, err = self.run_cli(
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "90", "--workspace", "home", "--tools", "on", "--detach", "--detach-wait", "0"],
            transport=transport)
        self.assertEqual(code, 0, err)
        self.assertEqual(transport._invoker.last_payload["minutes"], "90")
        self.assertEqual(json.loads(out)["job_id"], JOB_ID)

    def test_run_resume_job_prepends_a_single_directive_line(self):
        transport = self.transport({"ok": True})
        code, out, err = self.run_cli(
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "carry on", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--resume-job", JOB_ID, "--detach", "--detach-wait", "0"],
            transport=transport)
        self.assertEqual(code, 0, err)
        prompt = transport._invoker.last_payload["prompt"]
        self.assertEqual(prompt, f"{fleet.RESUME_JOB_HEADER}{JOB_ID}\ncarry on")
        self.assertEqual(prompt.splitlines()[0], f"{fleet.RESUME_JOB_HEADER}{JOB_ID}")

    def test_run_refuses_a_malformed_resume_job_before_any_request(self):
        transport = self.transport({"ok": True})
        code, _, err = self.run_cli(
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--resume-job", "nope", "--detach", "--detach-wait", "0"],
            transport=transport)
        self.assertEqual(code, 2)
        self.assertIn("resume_job", err)
        self.assertEqual(transport._invoker.invocations, [])

    def test_run_help_lists_the_resume_job_flag(self):
        parser = ec2_cli.build_parser()
        subparsers = next(action for action in parser._actions
                          if isinstance(action, argparse._SubParsersAction))
        options = {opt for action in subparsers.choices["run"]._actions
                   for opt in action.option_strings}
        self.assertIn("--resume-job", options)

    def test_run_without_detach_polls_until_a_terminal_status(self):
        transport = self.transport({"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID,
                                    "status": "Success"})
        code, out, _ = self.run_cli(
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--tools", "on"],
            transport=transport)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "Success")
        self.assertEqual(json.loads(transport._invoker.invocations[-1].payload)["action"], "result")

    # A workspace-shaped routing file: routes are data, so nothing here is a
    # vendor id and nothing in the driver hardcodes one.
    ROUTING_YAML = (
        "default_route: fast\n"
        "defaults_by_role:\n"
        "  worker: fast\n"
        "aliases:\n"
        "  shortcut: local/alias-model\n"
        "routes:\n"
        "  fast:\n"
        "    model: local/fast-model\n"
        "    effort: low\n"
        "  big:\n"
        "    model: local/big-model\n"
        "    effort: high\n")

    def route_file(self, tmp) -> Path:
        path = Path(tmp) / "model-routing.yaml"
        path.write_text(self.ROUTING_YAML, encoding="utf-8")
        return path

    def run_detached(self, model_args, routing_file=None):
        argv = ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", *model_args,
                "--minutes", "30", "--workspace", "home", "--tools", "on", "--detach", "--detach-wait", "0"]
        if routing_file is not None:
            argv += ["--routing-file", str(routing_file)]
        transport = self.transport({"ok": True, "job_id": JOB_ID, "command_id": COMMAND_ID})
        code, out, err = self.run_cli(argv, transport=transport)
        return code, out, err, transport

    def test_a_route_resolves_through_a_routing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err, transport = self.run_detached(["--route", "big"],
                                                          self.route_file(tmp))
            self.assertEqual(code, 0, err)
            self.assertEqual(transport._invoker.last_payload["model"], "local/big-model")

    def test_a_model_that_names_a_route_or_alias_resolves_through_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.route_file(tmp)
            for name, expected in (("fast", "local/fast-model"),
                                   ("shortcut", "local/alias-model")):
                with self.subTest(name=name):
                    code, _, err, transport = self.run_detached(["--model", name], path)
                    self.assertEqual(code, 0, err)
                    self.assertEqual(transport._invoker.last_payload["model"], expected)

    def test_a_concrete_model_id_needs_no_routing_file(self):
        with patch.dict(os.environ, {"OTTO_MODEL_ROUTING": ""}), \
                patch.object(Path, "home", staticmethod(lambda: Path("/nonexistent-home"))):
            code, _, err, transport = self.run_detached(["--model", "provider/exact-model-id"])
            self.assertEqual(code, 0, err)
            self.assertEqual(transport._invoker.last_payload["model"], "provider/exact-model-id")

    def test_an_unknown_route_or_a_missing_file_is_a_clean_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.route_file(tmp)
            outside = Path(tmp) / "elsewhere" / "model-routing.yaml"
            cases = [["--route", "absent", "--routing-file", str(path)],
                     ["--route", "fast", "--routing-file", str(outside)]]
            for extra in cases:
                with self.subTest(extra=extra):
                    code, out, err = self.run_cli(
                        ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", *extra,
                         "--minutes", "30", "--workspace", "home", "--detach", "--detach-wait", "0"],
                        transport=self.transport())
                    self.assertEqual(code, 2)
                    self.assertEqual(out, "")
                    self.assertTrue(err.startswith("error:"), err)

    def test_a_route_with_no_routing_file_anywhere_fails_closed(self):
        with patch.dict(os.environ, {"OTTO_MODEL_ROUTING": ""}), \
                patch.object(Path, "home", staticmethod(lambda: Path("/nonexistent-home"))):
            code, out, err = self.run_cli(
                ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--route", "fast",
                 "--minutes", "30", "--workspace", "home", "--detach", "--detach-wait", "0"],
                transport=self.transport())
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("error:"), err)
        self.assertIn("model-routing.yaml", err)

    def test_model_and_route_are_mutually_exclusive_and_one_is_required(self):
        parser = ec2_cli.build_parser()
        base = ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi",
                "--minutes", "30", "--workspace", "home"]
        for extra in ([], ["--model", "provider/exact-model-id", "--route", "fast"]):
            with self.subTest(extra=extra):
                with self.assertRaises(SystemExit) as caught:
                    with contextlib.redirect_stderr(io.StringIO()):
                        parser.parse_args(base + extra)
                self.assertEqual(caught.exception.code, 2)

    def test_missing_configuration_is_a_clean_refusal(self):
        code, out, err = self.run_cli(["list"], env={})
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("OTTO_AWS_FLEET_FUNCTION", err)

    def test_a_refused_request_exits_two(self):
        transport = fleet.Ec2FleetTransport(
            config(), invoker=Recorder({"error": {"code": "busy", "message": "no host"}}),
            retry=fleet.RetryPolicy(max_attempts=1))
        code, out, err = self.run_cli(["status", "--instance-id", INSTANCE_ID], transport=transport)
        self.assertEqual(code, 2)
        self.assertIn("no host", err)

    def test_transport_validation_failures_exit_two(self):
        transport = self.transport()
        cases = [
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "5", "--workspace", "home", "--detach", "--detach-wait", "0"],
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--job-id", "not-hex", "--detach",
             "--detach-wait", "0"],
            ["run", "--instance-id", INSTANCE_ID, "--prompt-file", "/no/such/prompt",
             "--model", "X", "--minutes", "30", "--workspace", "home", "--detach", "--detach-wait", "0"],
            ["run", "--instance-id", "i-1", "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--detach", "--detach-wait", "0"],
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--prompt", "   ", "--detach"],
            ["terminate", "--instance-id", INSTANCE_ID, "--confirm", "i-00000000000000000"],
            ["extend", "--instance-id", INSTANCE_ID, "--minutes", "5"],
            ["extend", "--instance-id", INSTANCE_ID, "--minutes", "600"],
            ["extend", "--instance-id", "i-1", "--minutes", "60"],
            ["extend", "--instance-id", INSTANCE_ID, "--minutes", "60", "--owner", "Bad_Owner"],
            ["launch", "--name", "otto-loop-mgr", "--size", "t3.large", "--owner", "1bad"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                code, _, err = self.run_cli(argv, transport=transport)
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith("error:"), err)

    def test_arguments_outside_a_closed_set_are_refused_by_the_parser(self):
        parser = ec2_cli.build_parser()
        cases = [
            ["launch", "--name", "otto-loop-mgr", "--size", "g6.xlarge"],
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "/work", "--detach", "--detach-wait", "0"],
            ["run", "--instance-id", INSTANCE_ID, "--prompt", "hi", "--model", "X",
             "--minutes", "30", "--workspace", "home", "--tools", "git,python", "--detach",
             "--detach-wait", "0"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                with self.assertRaises(SystemExit) as caught:
                    with contextlib.redirect_stderr(io.StringIO()):
                        parser.parse_args(argv)
                self.assertEqual(caught.exception.code, 2)


class SecretHygieneTests(unittest.TestCase):
    """The launcher is published: prove it carries no credential or identifier.

    The whole driver directory is scanned. Two shapes are allowed because they
    are provably synthetic, not committed values: ``DOC_PLACEHOLDER_ACCOUNT`` is
    AWS's published documentation placeholder account, and ``ARN_PREFIX``
    appears only as the identity prefix the AW-3 ``SimulatedEcsTransport``
    assembles at run time from its ``region``/``account`` inputs (see
    ``tests/aws/test_driver.py``). Everything else — a concrete ARN that embeds
    an account, any other 12-digit id, an access key id, a private key block or a
    quoted secret — must be absent. The launcher's own files additionally carry
    no ARN literal of any kind.
    """

    def files(self):
        for path in sorted(LAUNCHER_DIR.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                yield path

    def test_no_secret_literals_or_account_ids_anywhere_in_the_driver(self):
        offenders = []
        for path in self.files():
            text = path.read_text(encoding="utf-8", errors="replace")
            for label, pattern in FORBIDDEN_LITERALS:
                offenders += [f"{path.name}: {label}: {hit.group()!r}"
                              for hit in pattern.finditer(text)]
            offenders += [f"{path.name}: 12-digit account id: {hit.group()!r}"
                          for hit in ACCOUNT_ID.finditer(text)
                          if hit.group() != DOC_PLACEHOLDER_ACCOUNT]
        self.assertEqual(offenders, [])

    def test_the_launcher_surface_has_no_arn_or_identifier_at_all(self):
        offenders = []
        for path in self.files():
            if path.name not in LAUNCHER_FILES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            offenders += [f"{path.name}: ARN literal: {hit.group()!r}"
                          for hit in ANY_ARN.finditer(text)]
            offenders += [f"{path.name}: 12-digit id: {hit.group()!r}"
                          for hit in ACCOUNT_ID.finditer(text)]
        self.assertEqual(offenders, [])

    def test_no_credential_files_are_present(self):
        bad = [path.name for path in self.files()
               if path.suffix in {".pem", ".key"} or path.name.startswith(".env")]
        self.assertEqual(bad, [])

    def test_the_launcher_directory_names_every_file_it_scans(self):
        self.assertEqual({path.name for path in self.files()},
                         {"__init__.py", "client.py", "ec2_cli.py",
                          "ec2_parity.py", "ec2_fleet_transport.py",
                          "ec2_task_driver.py", "errors.py", "job_store.py",
                          "ledger.py", "model.py", "omp-job.py", "omp_setup.py", "README.md",
                          "transport.py"})


class CollectTests(unittest.TestCase):
    """MA-5 Rule O2: ``collect`` folds one job's terminal outcome exactly once."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name) / "state.json"
        home = patch.object(Path, "home", staticmethod(lambda: Path(directory.name)))
        home.start()
        self.addCleanup(home.stop)

    def run_cli(self, argv, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ec2_cli.main(argv, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def until(self):
        cooldowns = allocation_mod.load_state(state_path=self.state)["cooldowns"]
        return cooldowns.get("codex-subscription", {}).get("until")

    def collect(self, output, *, status="Success", job_id=JOB_ID):
        transport = fleet.Ec2FleetTransport(
            config(), invoker=Recorder({"ok": True, "status": status, "output": output}))
        code, out, err = self.run_cli([
            "collect", "--job-id", job_id, "--instance-id", INSTANCE_ID,
            "--command-id", COMMAND_ID, "--billing", "codex-subscription",
            "--requested", "gpt-6.3-astra", "--executor", "codex",
            "--interval", "0", "--timeout", "0", "--state", str(self.state)],
            transport=transport)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_a_typed_exhaustion_cools_once_and_a_repeat_is_a_no_op(self):
        first = self.collect('{"type":"error","code":"quota_exceeded"}')
        self.assertEqual((first["action"], first["collected"]), ("cooldown", True))
        self.assertEqual(self.until(), first["until"])

        again = self.collect('{"type":"error","code":"quota_exceeded"}')
        self.assertFalse(again["collected"])
        self.assertEqual(again["action"], "cooldown")
        # The cooldown is the first collection's, never extended or re-added.
        self.assertEqual(self.until(), first["until"])

    def test_free_text_output_cools_nothing(self):
        result = self.collect("the rail reported: quota exhausted")
        self.assertEqual(result["action"], "unknown")
        self.assertEqual(allocation_mod.load_state(state_path=self.state)["cooldowns"], {})

    def test_a_non_terminal_job_collects_nothing(self):
        result = self.collect("still running", status="InProgress")
        self.assertFalse(result["collected"])
        self.assertEqual(result["reason"], "job is not terminal")
        self.assertEqual(allocation_mod.load_state(state_path=self.state)["cooldowns"], {})

    def test_a_non_utf8_output_file_is_a_refusal_not_a_traceback(self):
        bad = self.state.parent / "output.bin"
        bad.write_bytes(b"\xff\xfe\x00\x01")
        transport = fleet.Ec2FleetTransport(
            config(), invoker=Recorder({"ok": True, "status": "Success"}))
        code, out, err = self.run_cli([
            "collect", "--job-id", JOB_ID, "--instance-id", INSTANCE_ID,
            "--command-id", COMMAND_ID, "--billing", "codex-subscription",
            "--requested", "gpt-6.3-astra", "--executor", "codex",
            "--output-file", str(bad),
            "--interval", "0", "--timeout", "0", "--state", str(self.state)],
            transport=transport)
        self.assertEqual(code, 2, err)
        self.assertIn("cannot read captured output", err)

    def test_the_first_non_empty_capture_wins(self):
        self.assertEqual(
            ec2_cli._captured_output({"stdout": "", "output": "x", "messages": "y"}), "x")
        self.assertEqual(ec2_cli._captured_output({"stdout": "", "output": ""}), "")
        self.assertEqual(ec2_cli._captured_output({"messages": "m"}), "m")


class Sequenced:
    """An injected ``invoker`` that returns a script of responses, then repeats."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.invocations: list[fleet.Invocation] = []

    def __call__(self, invocation):
        self.invocations.append(invocation)
        return self.responses[min(len(self.invocations) - 1, len(self.responses) - 1)]


class Clock:
    """A deterministic ``sleeper``/``random_source`` pair for retry proofs."""

    def __init__(self, random_value: float = 0.5) -> None:
        self.slept: list[float] = []
        self.random_value = random_value

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def random(self) -> float:
        return self.random_value


#: The fleet function's own words for a lost DynamoDB lock: one global lock
#: serialises every action, so 4-5 parallel project lanes meet it by design.
BUSY_STRING = {"ok": False, "error": fleet.BUSY_MESSAGE}


class SessionProviderTests(unittest.TestCase):
    """The client family that writes a job's session is not interchangeable."""

    def test_the_codex_models_are_the_codex_client_family(self):
        for model in ("codex-modal", "codex-bedrock", "codex-astra"):
            self.assertEqual(fleet.session_provider(model), "codex")
        for model in ("gcp/google/gemini-3.5-flash-lite", "provider/model-x", "codex"):
            self.assertEqual(fleet.session_provider(model), "omp")

    def test_the_codex_set_is_the_built_in_models_plus_any_named_in_the_environment(self):
        self.assertEqual(fleet.codex_models(env={}), fleet.CODEX_MODELS)
        self.assertIn("codex-astra", fleet.codex_models(env={}))
        extended = fleet.codex_models(env={"OTTO_AWS_CODEX_MODELS": "vendor/codex-x, codex-astra"})
        self.assertIn("vendor/codex-x", extended)
        self.assertIn("codex-astra", extended)
        self.assertEqual(fleet.session_provider("vendor/codex-x", codex=extended), "codex")


class RetryPolicyTests(unittest.TestCase):
    def test_attempts_count_the_first_try_and_disable_retries_at_one(self):
        self.assertTrue(fleet.RetryPolicy().enabled)
        self.assertFalse(fleet.RetryPolicy(max_attempts=1).enabled)

    def test_the_backoff_doubles_up_to_the_ceiling_and_is_jittered(self):
        policy = fleet.RetryPolicy(max_attempts=9, base_delay=1.0, max_delay=8.0, jitter=0.5)
        self.assertEqual([policy.delay(n, lambda: 0.5) for n in range(6)],
                         [1.0, 2.0, 4.0, 8.0, 8.0, 8.0])
        capped = fleet.RetryPolicy(max_attempts=2, base_delay=4.0, max_delay=4.0, jitter=0.5)
        self.assertEqual(capped.delay(0, lambda: 0.0), 2.0)
        self.assertEqual(capped.delay(0, lambda: 1.0), 6.0)

    def test_an_invalid_policy_is_refused(self):
        for bad in (0, -1, True, 1.5, "3"):
            with self.subTest(max_attempts=bad):
                with self.assertRaises(fleet.ValidationError):
                    fleet.RetryPolicy(max_attempts=bad)
        with self.assertRaises(fleet.ValidationError):
            fleet.RetryPolicy(base_delay=10.0, max_delay=1.0)
        with self.assertRaises(fleet.ValidationError):
            fleet.RetryPolicy(jitter=-0.1)


class TransientRetryTests(unittest.TestCase):
    """A transient ``Fleet busy`` refusal changed nothing, so it is retried."""

    def test_a_transient_string_refusal_is_retried_then_succeeds(self):
        clock = Clock()
        invoker = Sequenced([BUSY_STRING, BUSY_STRING, {"ok": True, "hosts": []}])
        transport = fleet.Ec2FleetTransport(config(), invoker=invoker,
                                            sleeper=clock.sleep, random_source=clock.random)
        self.assertEqual(transport.list_hosts(), {"ok": True, "hosts": []})
        self.assertEqual(len(invoker.invocations), 3)
        self.assertEqual(len(clock.slept), 2)
        # Identical payload each attempt: a retry can never start a second job.
        self.assertEqual(len({inv.payload for inv in invoker.invocations}), 1)

    def test_a_persistent_transient_refusal_stops_after_the_cap(self):
        clock = Clock()
        invoker = Sequenced([BUSY_STRING])
        transport = fleet.Ec2FleetTransport(
            config(), invoker=invoker, sleeper=clock.sleep, random_source=clock.random,
            retry=fleet.RetryPolicy(max_attempts=4, base_delay=0.0))
        with self.assertRaises(fleet.FleetRefused) as caught:
            transport.list_hosts()
        self.assertTrue(caught.exception.transient)
        self.assertEqual(len(invoker.invocations), 4)
        self.assertEqual(len(clock.slept), 3)

    def test_a_non_transient_refusal_is_never_retried(self):
        clock = Clock()
        invoker = Sequenced([{"error": {"code": "validation-error", "message": "bad"}}])
        transport = fleet.Ec2FleetTransport(config(), invoker=invoker, sleeper=clock.sleep)
        with self.assertRaises(fleet.FleetRefused):
            transport.list_hosts()
        self.assertEqual(len(invoker.invocations), 1)
        self.assertEqual(clock.slept, [])

    def test_a_busy_refusal_is_transient_however_it_is_spelled(self):
        cases = ({"error": {"code": "busy", "message": "no free host"}},
                 {"error": {"code": "ConditionalCheckFailedException", "message": "x"}},
                 BUSY_STRING,
                 {"error": "SSM not online. Retry shortly"})
        for payload in cases:
            with self.subTest(payload=payload):
                transport = fleet.Ec2FleetTransport(
                    config(), invoker=Sequenced([payload]),
                    retry=fleet.RetryPolicy(max_attempts=1))
                with self.assertRaises(fleet.FleetRefused) as caught:
                    transport.status(INSTANCE_ID)
                self.assertTrue(caught.exception.transient, payload)

    def test_a_plain_message_refusal_carries_an_inferred_reason_code(self):
        transport = fleet.Ec2FleetTransport(
            config(), invoker=Sequenced([BUSY_STRING]),
            retry=fleet.RetryPolicy(max_attempts=1))
        with self.assertRaises(fleet.FleetRefused) as caught:
            transport.list_hosts()
        self.assertEqual(caught.exception.reason_code, "fleet-busy")
        self.assertIn("Fleet busy", str(caught.exception))


class JobStoreTests(unittest.TestCase):
    def test_rows_round_trip_and_a_repeat_replaces_the_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            store = JobStore(path)
            self.assertIsNone(store.get(JOB_ID))
            store.record(JobRecord(job_id=JOB_ID, model="m", provider="omp"))
            store.record(JobRecord(job_id=JOB_ID, model="m2", provider="codex"))
            self.assertEqual([row.provider for row in store.rows()], ["codex"])
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_a_malformed_store_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            path.write_text('{"version": 99, "jobs": {}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                JobStore(path).rows()

    def test_the_default_path_honours_the_environment(self):
        self.assertEqual(default_jobs_path(env={"OTTO_AWS_JOBS_FILE": "/tmp/x.json"}),
                         Path("/tmp/x.json"))
        self.assertTrue(str(default_jobs_path(env={})).endswith("jobs.json"))


class ResumeGuardTests(unittest.TestCase):
    """A ``--resume-job`` whose session came from another client is refused.

    A standalone case, not a ``CliTests`` subclass: the guard is proved through
    the real command line with only the transport and the local store injected.
    """

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.jobs_file = Path(directory.name) / "jobs.json"

    def run_cli(self, argv, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ec2_cli.main(argv, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def run_detached(self, model, extra=()):
        argv = ["run", "--instance-id", INSTANCE_ID, "--prompt", "carry on",
                "--model", model, "--minutes", "30", "--workspace", "home",
                "--jobs-file", str(self.jobs_file), "--detach", "--detach-wait", "0", *extra]
        transport = fleet.Ec2FleetTransport(
            config(), invoker=Recorder({"ok": True, "job_id": JOB_ID,
                                        "command_id": COMMAND_ID}))
        code, out, err = self.run_cli(argv, transport=transport)
        return code, out, err, transport

    def test_a_launch_records_the_client_family_of_the_job(self):
        code, _, err, _ = self.run_detached("codex-astra")
        self.assertEqual(code, 0, err)
        record = JobStore(self.jobs_file).get(JOB_ID)
        self.assertEqual((record.provider, record.model), ("codex", "codex-astra"))

    def test_resuming_within_the_same_client_family_is_allowed(self):
        self.run_detached("codex-astra")
        code, _, err, transport = self.run_detached("codex-bedrock", ["--resume-job", JOB_ID])
        self.assertEqual(code, 0, err)
        self.assertEqual(transport._invoker.last_payload["prompt"],
                         f"{fleet.RESUME_JOB_HEADER}{JOB_ID}\ncarry on")

    def test_resuming_across_client_families_is_refused_before_any_request(self):
        self.run_detached("codex-astra")
        code, out, err, transport = self.run_detached("provider/omp-model", ["--resume-job", JOB_ID])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("not interchangeable", err)
        self.assertEqual(transport._invoker.invocations, [])

    def test_the_override_permits_a_cross_client_resume_with_a_warning(self):
        self.run_detached("codex-astra")
        code, _, err, transport = self.run_detached(
            "provider/omp-model", ["--resume-job", JOB_ID, "--allow-cross-provider-resume"])
        self.assertEqual(code, 0)
        self.assertIn("not interchangeable", err)
        self.assertEqual(transport._invoker.last_payload["prompt"].splitlines()[0],
                         f"{fleet.RESUME_JOB_HEADER}{JOB_ID}")

    def test_a_declared_resume_provider_is_checked_without_a_local_row(self):
        code, _, err, transport = self.run_detached(
            "provider/omp-model", ["--resume-job", JOB_ID, "--resume-provider", "codex"])
        self.assertEqual(code, 2)
        self.assertIn("not interchangeable", err)
        self.assertEqual(transport._invoker.invocations, [])

    def test_an_unknown_resume_job_warns_but_proceeds(self):
        code, _, err, transport = self.run_detached("provider/omp-model", ["--resume-job", JOB_ID])
        self.assertEqual(code, 0)
        self.assertIn("not in the local job store", err)

    def test_run_help_lists_the_retry_and_resume_flags(self):
        parser = ec2_cli.build_parser()
        subparsers = next(a for a in parser._actions
                          if isinstance(a, argparse._SubParsersAction))
        run_options = {opt for action in subparsers.choices["run"]._actions
                       for opt in action.option_strings}
        for flag in ("--resume-provider", "--allow-cross-provider-resume", "--jobs-file",
                     "--no-retry", "--retry-attempts", "--retry-base-delay"):
            self.assertIn(flag, run_options)

    def test_the_retry_flags_and_environment_resolve_a_policy(self):
        parser = ec2_cli.build_parser()
        self.assertEqual(
            ec2_cli.retry_policy_from_args(parser.parse_args(["list"])).max_attempts,
            fleet.DEFAULT_RETRY_ATTEMPTS)
        self.assertEqual(
            ec2_cli.retry_policy_from_args(parser.parse_args(["list", "--no-retry"])).max_attempts, 1)
        self.assertEqual(
            ec2_cli.retry_policy_from_args(
                parser.parse_args(["list", "--retry-attempts", "9"])).max_attempts, 9)
        self.assertEqual(
            ec2_cli.retry_policy_from_args(
                parser.parse_args(["list"]), {"OTTO_AWS_RETRY_ATTEMPTS": "7"}).max_attempts, 7)


if __name__ == "__main__":
    unittest.main()
