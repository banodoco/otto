"""Focused proof for ``deploy/aws/deploy_lambda_code.py`` and its workflow.

Everything is offline: the AWS CLI is replaced by a scripted runner, so the
proof checks what the deploy would send and what it refuses, not AWS itself.
"""

from __future__ import annotations

import io
import json
import re
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "aws"))

import deploy_lambda_code as dl  # noqa: E402  (imported from the deploy tree)

WORKFLOW = (ROOT / ".github" / "workflows" / "deploy-aws.yml").read_text(encoding="utf-8")
TEMPLATES = {
    "github-lead-broker": ROOT / "deploy/aws/github_lead_broker/template.yaml",
    "host-ops": ROOT / "deploy/aws/host-ops/template.yaml",
}


class FakeLambda:
    """A one-function Lambda that records calls and answers like the CLI."""

    def __init__(self, target: dl.Target, *, sha: str, env: dict, runtime: str | None = None,
                 mutate_env_on_update: bool = False) -> None:
        self.config = {
            "Runtime": runtime or target.runtime,
            "Handler": target.handler,
            "CodeSha256": sha,
            "LastUpdateStatus": "Successful",
            "Environment": {"Variables": dict(env)},
        }
        self.mutate_env_on_update = mutate_env_on_update
        self.uploaded: bytes | None = None
        self.calls: list[str] = []

    def __call__(self, argv) -> str:
        verb = argv[2]
        self.calls.append(verb)
        if verb == "update-function-code":
            path = argv[argv.index("--zip-file") + 1].removeprefix("fileb://")
            self.uploaded = Path(path).read_bytes()
            self.config["CodeSha256"] = dl.code_sha256(self.uploaded)
            if self.mutate_env_on_update:
                self.config["Environment"]["Variables"]["EXTRA"] = "1"
            return self.config["CodeSha256"]
        if verb == "get-function-configuration":
            return json.dumps(self.config)
        return ""


class PackageTests(unittest.TestCase):
    def test_zip_is_deterministic_and_holds_only_the_entry_point(self) -> None:
        for name, target in dl.TARGETS.items():
            first = dl.build_zip(target.directory, target.files)
            self.assertEqual(first, dl.build_zip(target.directory, target.files), name)
            with zipfile.ZipFile(io.BytesIO(first)) as archive:
                self.assertEqual(archive.namelist(), list(target.files), name)

    def test_declared_runtime_and_handler_match_each_template(self) -> None:
        for name, target in dl.TARGETS.items():
            text = TEMPLATES[name].read_text(encoding="utf-8")
            self.assertRegex(text, rf"(?m)^\s+Handler: {re.escape(target.handler)}$", name)
            self.assertRegex(text, rf"(?m)^\s+Runtime: {re.escape(target.runtime)}$", name)
            self.assertRegex(text, rf"(?m)^\s+FunctionName: (!Ref FunctionName|{re.escape(target.function)})$", name)
            self.assertTrue((target.directory / target.files[0]).is_file(), name)


class DeployTests(unittest.TestCase):
    def deploy(self, fake: FakeLambda, name: str = "host-ops") -> str:
        return dl.deploy_target(name, apply=True, run=fake, log=lambda _line: None)

    def test_check_mode_makes_no_aws_call(self) -> None:
        def boom(argv):
            raise AssertionError("AWS called in --check mode")

        digest = dl.deploy_target("host-ops", apply=False, run=boom, log=lambda _l: None)
        self.assertTrue(digest)

    def test_uploads_the_built_zip_and_keeps_environment(self) -> None:
        target = dl.TARGETS["host-ops"]
        fake = FakeLambda(target, sha="old", env={"KEEP": "me"})
        digest = self.deploy(fake)
        self.assertEqual(fake.uploaded, dl.build_zip(target.directory, target.files))
        self.assertEqual(fake.config["CodeSha256"], digest)
        self.assertEqual(fake.config["Environment"]["Variables"], {"KEEP": "me"})
        self.assertNotIn("update-function-configuration", fake.calls)

    def test_identical_code_is_not_uploaded_again(self) -> None:
        target = dl.TARGETS["github-lead-broker"]
        live = dl.code_sha256(dl.build_zip(target.directory, target.files))
        fake = FakeLambda(target, sha=live, env={})
        self.deploy(fake, "github-lead-broker")
        self.assertNotIn("update-function-code", fake.calls)

    def test_refuses_a_function_with_another_runtime(self) -> None:
        fake = FakeLambda(dl.TARGETS["host-ops"], sha="old", env={}, runtime="python3.9")
        with self.assertRaises(dl.DeployError):
            self.deploy(fake)
        self.assertNotIn("update-function-code", fake.calls)

    def test_fails_when_environment_changes_during_the_update(self) -> None:
        fake = FakeLambda(dl.TARGETS["host-ops"], sha="old", env={"A": "1"}, mutate_env_on_update=True)
        with self.assertRaises(dl.DeployError):
            self.deploy(fake)


class WorkflowTests(unittest.TestCase):
    def test_every_action_is_pinned_to_a_full_commit_sha(self) -> None:
        uses = re.findall(r"(?m)^\s*-?\s*uses:\s*(\S+)", WORKFLOW)
        self.assertGreaterEqual(len(uses), 3)
        for ref in uses:
            self.assertRegex(ref, r"@[0-9a-f]{40}$", ref)

    def test_only_the_deploy_job_can_mint_aws_credentials(self) -> None:
        self.assertEqual(len(re.findall(r"(?m)^\s+id-token: write$", WORKFLOW)), 1)
        deploy_job = WORKFLOW[WORKFLOW.index("\n  deploy:"):]
        self.assertRegex(deploy_job, r"(?m)^\s+id-token: write$")
        self.assertIn("github.ref == 'refs/heads/main'", deploy_job)
        self.assertIn("cancel-in-progress: false", deploy_job)
        self.assertNotIn("pull_request_target", WORKFLOW)


if __name__ == "__main__":
    unittest.main()
