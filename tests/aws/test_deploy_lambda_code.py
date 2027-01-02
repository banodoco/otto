"""Focused proof for ``deploy/aws/deploy_lambda_code.py`` and its workflow.

Everything is offline: the AWS CLI is replaced by a scripted runner, so the
proof checks what the deploy would send and what it refuses, not AWS itself.
"""

from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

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

    def __init__(self, target: dl.Target, *, live_zip: bytes, env: dict, runtime: str | None = None,
                 mutate_env_on_update: bool = False, stale_revision: bool = False) -> None:
        self.live_zip = live_zip
        self.config = {
            "Runtime": runtime or target.runtime,
            "Handler": target.handler,
            "CodeSha256": dl.code_sha256(live_zip),
            "RevisionId": "rev-1",
            "LastUpdateStatus": "Successful",
            "Environment": {"Variables": dict(env)},
        }
        self.mutate_env_on_update = mutate_env_on_update
        self.stale_revision = stale_revision
        self.uploaded: bytes | None = None
        self.calls: list[list[str]] = []

    def __call__(self, argv) -> str:
        verb = argv[2]
        self.calls.append(list(argv))
        if verb == "update-function-code":
            if self.stale_revision or argv[argv.index("--revision-id") + 1] != self.config["RevisionId"]:
                raise dl.DeployError("PreconditionFailedException")
            path = argv[argv.index("--zip-file") + 1].removeprefix("fileb://")
            self.uploaded = Path(path).read_bytes()
            self.config["CodeSha256"] = dl.code_sha256(self.uploaded)
            if self.mutate_env_on_update:
                self.config["Environment"]["Variables"]["EXTRA"] = "1"
            return self.config["CodeSha256"]
        if verb == "get-function":
            return json.dumps({"Configuration": self.config, "Code": {"Location": "https://example.invalid/code"}})
        if verb == "get-function-configuration":
            return json.dumps(self.config)
        return ""

    def verbs(self) -> list[str]:
        return [call[2] for call in self.calls]


class BuildTests(unittest.TestCase):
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

    def test_build_makes_no_aws_call_and_writes_a_self_contained_dist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("subprocess.run", side_effect=AssertionError("AWS called by build")):
                manifest = dl.build(Path(tmp), list(dl.TARGETS), log=lambda _l: None)
            for name, entry in manifest.items():
                self.assertEqual(dl.code_sha256((Path(tmp) / entry["zip"]).read_bytes()), entry["code_sha256"])
            self.assertTrue((Path(tmp) / "deploy_lambda_code.py").is_file())
            self.assertEqual(json.loads((Path(tmp) / "manifest.json").read_text()), manifest)


class DeployTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.manifest = dl.build(self.tmp / "dist", list(dl.TARGETS), log=lambda _l: None)

    def deploy(self, fake: FakeLambda, name: str = "host-ops", old: bytes = b"old-code") -> str:
        return dl.deploy_target(name, self.manifest[name], self.tmp / "dist", self.tmp / "backup",
                                run=fake, download=lambda _url: old, log=lambda _line: None)

    def test_uploads_pinned_to_the_read_revision_keeps_env_and_saves_backup(self) -> None:
        target = dl.TARGETS["host-ops"]
        fake = FakeLambda(target, live_zip=b"old-code", env={"KEEP": "me"})
        digest = self.deploy(fake)
        self.assertEqual(fake.uploaded, dl.build_zip(target.directory, target.files))
        self.assertEqual(fake.config["CodeSha256"], digest)
        self.assertEqual(fake.config["Environment"]["Variables"], {"KEEP": "me"})
        self.assertNotIn("update-function-configuration", fake.verbs())
        self.assertEqual([p.read_bytes() for p in (self.tmp / "backup").iterdir()], [b"old-code"])

    def test_identical_code_is_not_uploaded_again(self) -> None:
        target = dl.TARGETS["github-lead-broker"]
        fake = FakeLambda(target, live_zip=dl.build_zip(target.directory, target.files), env={})
        self.deploy(fake, "github-lead-broker")
        self.assertNotIn("update-function-code", fake.verbs())

    def test_refuses_a_function_with_another_runtime(self) -> None:
        fake = FakeLambda(dl.TARGETS["host-ops"], live_zip=b"old-code", env={}, runtime="python3.9")
        with self.assertRaises(dl.DeployError):
            self.deploy(fake)
        self.assertNotIn("update-function-code", fake.verbs())

    def test_refuses_when_the_function_changed_after_it_was_read(self) -> None:
        fake = FakeLambda(dl.TARGETS["host-ops"], live_zip=b"old-code", env={}, stale_revision=True)
        with self.assertRaises(dl.DeployError):
            self.deploy(fake)

    def test_refuses_a_backup_that_is_not_the_live_code(self) -> None:
        fake = FakeLambda(dl.TARGETS["host-ops"], live_zip=b"old-code", env={})
        with self.assertRaises(dl.DeployError):
            self.deploy(fake, old=b"something else")
        self.assertNotIn("update-function-code", fake.verbs())

    def test_refuses_a_tampered_zip(self) -> None:
        (self.tmp / "dist" / "host-ops.zip").write_bytes(b"tampered")
        fake = FakeLambda(dl.TARGETS["host-ops"], live_zip=b"old-code", env={})
        with self.assertRaises(dl.DeployError):
            self.deploy(fake)
        self.assertEqual(fake.calls, [])

    def test_fails_when_environment_changes_during_the_update(self) -> None:
        fake = FakeLambda(dl.TARGETS["host-ops"], live_zip=b"old-code", env={"A": "1"}, mutate_env_on_update=True)
        with self.assertRaises(dl.DeployError):
            self.deploy(fake)


class WorkflowTests(unittest.TestCase):
    def test_every_action_is_pinned_to_a_full_commit_sha(self) -> None:
        uses = re.findall(r"(?m)^\s*-?\s*uses:\s*(\S+)", WORKFLOW)
        self.assertGreaterEqual(len(uses), 5)
        for ref in uses:
            self.assertRegex(ref, r"@[0-9a-f]{40}$", ref)

    def test_only_the_main_gated_deploy_job_can_mint_aws_credentials(self) -> None:
        self.assertEqual(len(re.findall(r"(?m)^\s+id-token: write$", WORKFLOW)), 1)
        build_job, deploy_job = WORKFLOW[WORKFLOW.index("\n  build:"):].split("\n  deploy:")
        self.assertNotIn("id-token", build_job)
        self.assertRegex(deploy_job, r"(?m)^\s+id-token: write$")
        self.assertIn("github.ref == 'refs/heads/main'", deploy_job)
        self.assertIn("cancel-in-progress: false", deploy_job)
        self.assertNotRegex(deploy_job, r"(?m)^\s+environment:")
        self.assertNotIn("actions/checkout", deploy_job)
        self.assertNotIn("pull_request_target", WORKFLOW)

    def test_dispatch_inputs_are_one_bounded_choice(self) -> None:
        inputs = WORKFLOW[WORKFLOW.index("workflow_dispatch:"):WORKFLOW.index("\npermissions:")]
        self.assertEqual(re.findall(r"(?m)^      (\w+):$", inputs), ["target"])
        self.assertIn("type: choice", inputs)


if __name__ == "__main__":
    unittest.main()
