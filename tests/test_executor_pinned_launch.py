"""Launch a pinned third-party CLI installed outside PATH."""
import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from otto.runtime.launch import launch_role


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PinnedLaunchTest(unittest.TestCase):
    def test_absolute_executable_is_selected_and_dispatched(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = root / "workspace"
            workspace.mkdir()
            (workspace / "model-routing.yaml").write_text("""\
default_route: review
defaults_by_role:
  worker: review
routes:
  review:
    model: acme/native
    effort: high
    read_only: true
""")
            (workspace / "model-allocation.yaml").write_text("""\
rails:
  external:
    model: acme/toy-model
    transport: cli
    executor: otto-outside-path-toy
    billing: toy-plan
preferences:
  review: external
""")
            home = root / "private-home"
            home.mkdir(mode=0o700)
            binary = root / "otto-outside-path-toy"
            marker = root / "executed"
            binary.write_text("#!/bin/sh\ncat >/dev/null\nprintf done > " + str(marker) +
                              "\nprintf 'done\\n'\n")
            binary.chmod(0o700)
            manifest = root / "executor.toml"
            manifest.write_text(f'''schema = "otto-cli-executor/1"
id = "otto-outside-path-toy"
binary = "otto-outside-path-toy"
argv = ["--provider", "{{provider}}", "--model", "{{model}}", "--effort", "{{effort}}", "--read-only"]
prompt = "stdin"
[models]
acme = "acme"
[effort]
high = "high"
[process.exit]
"0" = "success"
[install]
source = "offline"
version = "1"
artifact_sha256 = "{sha(binary)}"
''')
            profile = root / "host.toml"
            profile.write_text(f'''fallback = "deny"
[backends.local.executors.otto-outside-path-toy]
manifest = "{manifest}"
binary = "{binary}"
manifest_sha256 = "{sha(manifest)}"
artifact_sha256 = "{sha(binary)}"
home = "{home}"
scope = "read-only"
''')
            profile.chmod(0o600)
            kwargs = dict(role="worker", target="fixture", workspace=workspace,
                          backend="local", profile_path=profile,
                          state_dir=root / "state", state_path=root / "allocation-state.json",
                          route="review", release="1", reference_docs=(),
                          role_text="Work on the assigned task.",
                          posture_text="Work carefully.", stream=io.StringIO())
            # The absolute binary directory is deliberately absent from PATH.
            with patch.dict(os.environ, {"PATH": os.defpath, "OTTO_MODEL_ROUTING": str(workspace / "model-routing.yaml"),
                                         "OTTO_MODEL_ALLOCATION": str(workspace / "model-allocation.yaml")}):
                preview = launch_role(**kwargs, dry_run=True)
                self.assertTrue(preview["ok"], preview.get("reasons"))
                self.assertEqual(preview["allocation"]["executor"], "otto-outside-path-toy")
                self.assertFalse(marker.exists())
                result = launch_role(**kwargs)
            self.assertTrue(result["ok"], result.get("reasons"))
            self.assertEqual(result["allocation"]["executor"], "otto-outside-path-toy")
            self.assertEqual(result["model"], "acme/toy-model")
            self.assertEqual(result["delivery"]["status"], "delivered")
            identity = result["delivery"]["identity"]
            self.assertTrue(identity["cleanup_complete"])
            self.assertEqual(identity["executor_receipt"]["classification"], "success")
            self.assertTrue(marker.exists())
