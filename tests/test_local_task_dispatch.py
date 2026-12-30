"""Offline foreground dispatch with the real profile and Linux executor runner."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from tools import local_task_dispatch as cli
from otto import executor_runner

WORKER = r'''
import json
import os
from pathlib import Path
import sys

home = Path(os.environ["HOME"])
assert "OPENAI_API_KEY" not in os.environ and "CODEX_HOME" not in os.environ
args = sys.argv[1:]
with (home / "calls").open("a") as calls:
    calls.write(("login" if args[-2:] == ["login", "status"] else args[0]) + "\n")

if args[-2:] == ["login", "status"]:
    assert 'forced_login_method="chatgpt"' in args
    assert 'cli_auth_credentials_store="file"' in args
    if (home / "deny-login").exists():
        print("API key configured - private-fixture-secret", file=sys.stderr)
    else:
        print("Logged in using ChatGPT", file=sys.stderr)
elif args == ["--version"]:
    print("codex-cli offline-fixture")
else:
    assert args[0] == "exec" and args[-1] == "-"
    assert args[args.index("--sandbox") + 1] == "read-only"
    assert args[args.index("--model") + 1] == "test-model"
    assert 'forced_login_method="chatgpt"' in args
    assert 'model_provider="openai"' in args
    assert 'model_reasoning_effort="high"' in args
    assert "fixture-approval-question" in sys.stdin.read()
    assert Path("src/policy.txt").read_text() == "approval requires one reviewer\n"
    print(json.dumps({"type": "item.completed", "item": {
        "type": "agent_message", "phase": "final_answer",
        "text": "src/policy.txt:1 requires one reviewer."}}))
    print(json.dumps({"type": "turn.completed", "model": "test-model"}))
'''


@unittest.skipUnless(sys.platform == "linux", "requires Linux child supervision")
class LocalTaskDispatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.checkout = base / "checkout"
        self.checkout.mkdir()
        (self.checkout / "src").mkdir()
        source = self.checkout / "src/policy.txt"
        source.write_text("approval requires one reviewer\n", encoding="utf-8")
        self.git("init", "--quiet")
        self.git("add", "src/policy.txt")
        self.git("-c", "user.name=Offline test", "-c", "user.email=offline@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Add policy witness")

        self.home = base / "home"
        self.home.mkdir(mode=0o700)
        auth = self.home / ".codex"
        auth.mkdir(mode=0o700)
        # The offline process only checks metadata. Never write credential data.
        (auth / "auth.json").touch(mode=0o600, exist_ok=False)
        self.calls = self.home / "calls"
        binary = base / "codex"
        self.write(binary, "#!" + sys.executable + "\n" + WORKER)
        binary.chmod(0o700)
        artifact = cli.digest(binary.read_bytes())
        manifest = base / "executor.toml"
        rendered = cli.TEMPLATE.read_text().replace("@VERSION@", '"codex-cli offline-fixture"')
        self.write(manifest, rendered.replace("@ARTIFACT_SHA256@", artifact))
        self.profile = base / "host.toml"
        self.profile_fields = {
            "manifest": str(manifest), "binary": str(binary), "artifact_sha256": artifact,
            "manifest_sha256": cli.digest(manifest.read_bytes()), "home": str(self.home),
            "scope": "read-only",
        }
        self.write(self.profile, "[backends.local.executors.codex]\n" + self.toml(self.profile_fields))
        self.grant = base / "grant.toml"
        self.fields = {
            "schema": "otto-local-task/1", "task": "example/project/CARD-1",
            "checkout": str(self.checkout), "commit": self.git("rev-parse", "HEAD").strip(),
            "source": "src/policy.txt", "source_sha256": cli.digest(source.read_bytes()),
            "instruction": "Inspect the approval rule. fixture-approval-question",
            "profile": str(self.profile), "profile_sha256": cli.digest(self.profile.read_bytes()),
            "provider": "openai", "model": "test-model", "effort": "high",
            "scope": cli.SCOPE, "billing": cli.BILLING, "owner_decision": "fixture/1",
            "expires_at": (cli.now() + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timeout_seconds": 10,
        }
        self.write(self.grant, self.toml(self.fields))
        self.state = base / "state"
        self.attempt = self.state / cli.digest(self.fields["task"].encode())
        self.enterContext(patch.object(cli, "state_root", return_value=self.state))
        self.enterContext(patch.dict(os.environ, {"OPENAI_API_KEY": "private-fixture-secret",
                                                  "CODEX_HOME": "/wrong-home"}))

    @staticmethod
    def write(path, text):
        # Restrict the fixture from creation, including during setup.
        with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600),
                       "w", encoding="utf-8") as stream:
            stream.write(text)

    @staticmethod
    def toml(fields):
        return "".join(f"{key} = {json.dumps(value)}\n" for key, value in fields.items())

    def git(self, *args):
        return cli.git(self.checkout, *args).decode()

    def invoke(self, mode, grant=None):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main([mode, "--grant", str(grant or self.grant)])
        self.assertNotIn("private-fixture", output.getvalue())
        self.assertNotIn("fixture-approval-question", output.getvalue())
        return code, json.loads(output.getvalue())["status"]

    def receipt(self):
        path = self.attempt / "receipt.json"
        value = path.read_text(encoding="utf-8")
        self.assertNotIn("private-fixture", value)
        self.assertNotIn("fixture-approval-question", value)
        return json.loads(value)

    def test_inspect_skips_all_cli_processes_then_real_run_claims_once(self):
        self.assertEqual(self.invoke("inspect"), (0, "ready_for_login_check"))
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.state.exists())
        self.assertEqual(self.invoke("run"), (0, "reply_received_unverified"))
        self.assertEqual(self.calls.read_text().splitlines(), ["login", "--version", "exec"])
        receipt = self.receipt()
        self.assertEqual(receipt["source_sha256"], self.fields["source_sha256"])
        self.assertEqual(receipt["executor_receipt"]["classification"], "success")
        self.assertEqual(receipt["status"], "reply_received_unverified")
        answer = self.attempt / "answer.txt"
        self.assertEqual(answer.read_text(), "src/policy.txt:1 requires one reviewer.")
        self.assertEqual(answer.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.invoke("run"), (1, "task_already_has_attempt_receipt"))
        self.assertEqual(self.calls.read_text().splitlines(), ["login", "--version", "exec"])

    def test_version_probe_consuming_grant_window_blocks_model_spawn(self):
        expiry = cli.read_grant(self.grant)[2]
        clock = [cli.now()]
        real_run_process = executor_runner.run_process

        def probe_then_advance(argv, **kwargs):
            result = real_run_process(argv, **kwargs)
            if argv[1:] == ["--version"]:
                clock[0] = expiry - timedelta(seconds=self.fields["timeout_seconds"] + 10)
            return result

        with patch.object(cli, "now", side_effect=lambda: clock[0]), \
             patch.object(executor_runner, "run_process", side_effect=probe_then_advance):
            self.assertEqual(self.invoke("run"), (1, "uncertain_after_claim"))
        self.assertEqual(self.calls.read_text().splitlines(), ["login", "--version"])
        self.assertEqual(self.receipt()["status"], "uncertain_after_claim")
        self.assertFalse((self.attempt / "answer.txt").exists())
        self.assertEqual(self.invoke("run"), (1, "task_already_has_attempt_receipt"))

    def test_non_chatgpt_login_never_launches_model_or_exposes_status_output(self):
        (self.home / "deny-login").touch()
        self.assertEqual(self.invoke("run"), (1, "blocked_chatgpt_login"))
        self.assertEqual(self.calls.read_text().splitlines(), ["login"])
        self.assertEqual(self.receipt()["status"], "blocked_chatgpt_login")
        self.assertFalse((self.attempt / "answer.txt").exists())

    def test_unenrolled_profile_and_wrong_witness_fail_without_process_or_claim(self):
        self.write(self.profile, "[backends.local]\n")
        fields = {**self.fields, "profile_sha256": cli.digest(self.profile.read_bytes())}
        self.write(self.grant, self.toml(fields))
        self.assertEqual(self.invoke("run"), (1, "read_only_codex_profile_required"))
        self.write(self.grant, self.toml({**fields, "source_sha256": "0" * 64}))
        self.assertEqual(self.invoke("run"), (1, "source_does_not_match_grant"))
        self.assertFalse(self.calls.exists())
        self.assertFalse(self.state.exists())

    def test_claim_without_receipt_fences_a_restart(self):
        self.state.mkdir(mode=0o700)
        self.attempt.mkdir(mode=0o700)
        self.assertEqual(self.invoke("run"), (1, "task_already_claimed_outcome_uncertain"))
        self.assertFalse(self.calls.exists())

    def test_repo_grant_and_dirty_checkout_refuse(self):
        local = self.checkout / "grant.toml"
        self.write(local, self.toml(self.fields))
        self.assertEqual(self.invoke("run", local), (1, "operator_paths_must_be_outside_checkout"))
        self.assertEqual(self.invoke("run"), (1, "checkout_must_be_clean_at_granted_commit"))
        self.assertFalse(self.calls.exists())
