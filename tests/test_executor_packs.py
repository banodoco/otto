"""A contributor needs just the installed starter and two data files."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from otto import executor_conformance as kit
from otto.executor_manifest import ExecutorManifestError, load_executor_manifest


class ContributorTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.home / "extra-cli"
        self.template = self.folder / "executor.toml.in"
        self.fixture = self.folder / "conformance.json"

    def run_kit(self, *args, success=True):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = kit.main(list(map(str, args)))
        self.assertEqual(status == 0, success, out.getvalue() + err.getvalue())
        if not success:
            self.assertEqual(len(err.getvalue().splitlines()), 1)
        return out.getvalue() if success else err.getvalue()

    @unittest.skipUnless(sys.platform == "linux", "the supervisor uses Linux child subreaping")
    def test_examples_are_real_two_file_starters(self):
        for example in ("cli-starter", "codex", "claude-code"):
            with self.subTest(example=example):
                folder = self.home / ("sample-" + example)
                self.run_kit("init", folder, "--from", example)
                self.assertEqual({p.name for p in folder.iterdir()}, set(kit.FILES))
                output = self.run_kit("check", folder)
                self.assertIn(f"PASS {folder.name} offline", output)
                self.assertIn("disabled", output)
                self.assertEqual({p.name for p in folder.iterdir()}, set(kit.FILES))

    @unittest.skipUnless(sys.platform == "linux", "requires Linux child supervision")
    def test_public_module_reports_the_bad_rule_without_echoing_worker_output(self):
        self.run_kit("init", self.folder, "--from", "claude-code")
        data = json.loads(self.fixture.read_text())
        data["reject"] = [data["success"]]
        self.fixture.write_text(json.dumps(data))
        command = [sys.executable, "-B", "-m", "otto.executor_conformance", "check", str(self.folder)]
        result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, timeout=30, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.strip(), "FAIL reject-0 was incorrectly accepted as a final answer")
        self.assertNotIn("RECEIVED", result.stdout + result.stderr)

    def test_fixed_provider_is_exact_and_exclusive(self):
        self.run_kit("init", self.folder, "--from", "claude-code")
        template = self.template.read_text()
        pack, _ = kit._render(template, "example", "0" * 64)
        self.assertEqual(pack.fixed_provider, "anthropic")
        self.assertFalse(pack.enabled)
        for invalid in (
            template.replace('anthropic = "anthropic"', 'other = "other"'),
            template.replace('anthropic = "anthropic"', 'anthropic = "anthropic"\nother = "other"'),
            template.replace('"-p",', '"-p", "{provider}",'),
        ):
            with self.assertRaisesRegex(ExecutorManifestError, "fixed_provider"):
                kit._render(invalid, "example", "0" * 64)

    @unittest.skipUnless(sys.platform == "linux", "requires Linux child supervision")
    def test_wrong_provider_and_missing_binding_are_refused(self):
        self.run_kit("init", self.folder, "--from", "claude-code")
        data = json.loads(self.fixture.read_text())
        data["provider"] = "other"
        self.fixture.write_text(json.dumps(data))
        self.assertIn("provider", self.run_kit("check", self.folder, success=False))
        self.template.write_text(self.template.read_text().replace('fixed_provider = "anthropic"', ''))
        self.assertIn("bind provider", self.run_kit("check", self.folder, success=False))

    def test_render_hashes_exact_bytes_without_execution_or_approval(self):
        self.run_kit("init", self.folder, "--from", "claude-code")
        marker = self.home / "ran"
        binary = self.home / "claude"
        binary.write_text(f"#!/bin/sh\ntouch {marker}\n")
        binary.chmod(0o700)
        target = self.home / "review.toml"
        args = ("render", self.folder, "--binary", binary, "--version-line", "1.2.3", "--out", target)
        review = json.loads(self.run_kit(*args))
        self.assertFalse(review["enabled"])
        self.assertFalse(load_executor_manifest(target).enabled)
        self.assertEqual(review["manifest_sha256"], hashlib.sha256(target.read_bytes()).hexdigest())
        self.assertEqual(review["artifact_sha256"], hashlib.sha256(binary.read_bytes()).hexdigest())
        self.assertIn("already exists", self.run_kit(*args, success=False))
        self.assertFalse(marker.exists())

    def test_does_not_overwrite_or_follow_executable_paths(self):
        self.run_kit("init", self.folder, "--binary", "tool")
        before = self.template.read_bytes()
        self.assertIn("already exists", self.run_kit("init", self.folder, success=False))
        self.assertEqual(self.template.read_bytes(), before)
        self.assertIn("bare executable", self.run_kit(
            "init", self.home / "other", "--binary", "../tool", success=False))
        self.assertIn("pack id", self.run_kit(
            "init", self.home / "other", "--from", "../test", success=False))

    @unittest.skipUnless(sys.platform == "linux", "requires Linux child supervision")
    def test_file_prompt_maps_the_real_temporary_path(self):
        self.run_kit("init", self.folder)
        self.template.write_text(self.template.read_text().replace('prompt = "stdin"', 'prompt = "file"')
                                 .replace('"--json"]', '"--json", "{prompt_file}"]'))
        data = json.loads(self.fixture.read_text())
        data["argv"].append("{prompt_file}")
        self.fixture.write_text(json.dumps(data))
        self.assertIn("PASS", self.run_kit("check", self.folder))
        data["argv"][0] = "different"
        self.fixture.write_text(json.dumps(data))
        self.assertIn("argv", self.run_kit("check", self.folder, success=False))

    @unittest.skipUnless(sys.platform == "linux", "local CLI profile")
    def test_operator_guide_selects_the_same_pack_without_executing_it(self):
        from otto import cli

        workspace = self.home / "scratch"
        workspace.mkdir()
        guide = self.run_kit("guide", "--host")
        routing, allocation = workspace / "model-routing.yaml", workspace / "model-allocation.yaml"
        snippets = guide.split("```yaml\n")[1:]
        self.assertEqual(len(snippets), 2)
        for path, snippet in zip((routing, allocation), snippets):
            path.write_text(snippet.split("```")[0].replace("REPLACE-ME", "model-a"))

        folder = self.home / "claude-code"
        self.run_kit("init", folder, "--from", "claude-code")
        binary, marker = self.home / "claude", self.home / "executed"
        binary.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 1\n')
        binary.chmod(0o700)
        manifest = self.home / "executor.toml"
        pins = json.loads(self.run_kit("render", folder, "--binary", binary,
                                       "--version-line", "offline", "--out", manifest))
        profile, private = self.home / "host.toml", self.home / "private"
        private.mkdir(mode=0o700)
        profile.write_text(f'''[backends.local.executors.claude-code]
manifest = "{manifest}"
binary = "{binary}"
manifest_sha256 = "{pins["manifest_sha256"]}"
artifact_sha256 = "{pins["artifact_sha256"]}"
home = "{private}"
scope = "read-only"
''')
        profile.chmod(0o600)
        self.enterContext(patch.dict(os.environ, {
            "OTTO_HOST_PROFILE": str(profile), "OTTO_MODEL_ROUTING": str(routing),
            "OTTO_MODEL_ALLOCATION": str(allocation), "OTTO_HOME": str(self.home / "otto"),
            "OTTO_ROUTING_STATE": str(self.home / "state.json"),
        }))

        def report(*args):
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(list(map(str, args)))
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            return json.loads(out.getvalue())

        status = report("routing", "status", "--routing", routing, "--allocation", allocation,
                        "--workspace", workspace, "--target", "local", "--json")
        self.assertEqual(status["routes"]["review"]["selection"]["executor"], "claude-code")
        preview = report("launch", "--workspace", workspace, "--role", "worker",
                         "--target", "cli-preview", "--release", "1", "--route", "review",
                         "--backend", "local", "--fallback", "deny", "--profile", profile,
                         "--state-dir", self.home / "appointments", "--dry-run", "--json")
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["delivery"]["status"], "dry-run")
        self.assertEqual(preview["allocation"]["executor"], "claude-code")
        self.assertEqual(preview["model"], "anthropic/model-a")
        self.assertFalse(marker.exists())
