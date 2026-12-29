"""Routing status recognizes operator-pinned local CLIs outside PATH."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from otto import cli


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PinnedRoutingStatusTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.routing = self.root / "model-routing.yaml"
        self.routing.write_text("""\
default_route: review
defaults_by_role:
  worker: review
routes:
  review:
    model: acme/native
    effort: high
    read_only: true
""")
        self.allocation = self.root / "model-allocation.yaml"
        self.allocation.write_text("""\
rails:
  external:
    model: acme/toy-model
    transport: cli
    executor: otto-outside-path-toy
    billing: toy-plan
preferences:
  review: external
""")
        home = self.root / "home"
        home.mkdir(mode=0o700)
        binary = self.root / "otto-outside-path-toy"
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o700)
        manifest = self.root / "executor.toml"
        manifest.write_text(f'''schema = "otto-cli-executor/1"
id = "otto-outside-path-toy"
binary = "otto-outside-path-toy"
argv = ["--provider", "{{provider}}", "--model", "{{model}}", "--effort", "{{effort}}", "--read-only"]
prompt = "stdin"
[models]
acme = "acme"
[effort]
high = "high"
[install]
source = "offline"
version = "1"
artifact_sha256 = "{sha(binary)}"
''')
        self.profile = self.root / "host.toml"
        self.profile.write_text(f'''[backends.local.executors.otto-outside-path-toy]
manifest = "{manifest}"
binary = "{binary}"
manifest_sha256 = "{sha(manifest)}"
artifact_sha256 = "{sha(binary)}"
home = "{home}"
scope = "read-only"
''')
        self.profile.chmod(0o600)
        self.enterContext(patch.dict(os.environ, {"OTTO_HOST_PROFILE": str(self.profile),
                                                 "PATH": os.defpath}))

    def status(self, target="local"):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main(["routing", "status", "--routing", str(self.routing),
                                 "--allocation", str(self.allocation), "--workspace", str(self.root),
                                 "--state", str(self.root / "state.json"), "--target", target, "--json"])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_local_reports_pinned_cli_but_ec2_does_not(self):
        code, out, err = self.status()
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertIn("otto-outside-path-toy", report["capabilities"]["executors"])
        self.assertEqual(report["routes"]["review"]["selection"]["executor"], "otto-outside-path-toy")
        code, out, err = self.status("ec2")
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertNotIn("otto-outside-path-toy", report["capabilities"]["executors"])
        self.assertEqual(report["routes"]["review"]["selection"]["executor"], "omp")

    def test_invalid_pin_is_refused_and_never_advertised(self):
        self.profile.write_text(self.profile.read_text().replace(
            'manifest_sha256 = "', 'manifest_sha256 = "0'))
        code, out, err = self.status()
        self.assertNotEqual(code, 0)
        self.assertNotIn('"executor": "otto-outside-path-toy"', out)

    def test_no_profile_preserves_legacy_detection(self):
        self.profile.unlink()
        code, out, err = self.status()
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertNotIn("otto-outside-path-toy", report["capabilities"]["executors"])
        self.assertEqual(report["routes"]["review"]["selection"]["executor"], "omp")
