"""Offline coverage for the opt-in local executor host profile."""
import hashlib
from dataclasses import replace
from pathlib import Path

import unittest
import tempfile
from unittest.mock import patch

from otto.executor_host import deliver, load_profile
from otto.executor_manifest import ExecutorManifestError
from otto.runtime.launch import (Appointment, HostProfile, LaunchRequest, LocalBackend,
                                 _deliver, load_host_profile, supported_local_executors)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def configured(tmp_path):
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    binary = tmp_path / "toy"
    binary.write_text("#!/bin/sh\ncat >/dev/null\nprintf 'done\\n'\n")
    binary.chmod(0o700)
    artifact = digest(binary.read_bytes())
    manifest = tmp_path / "executor.toml"
    manifest.write_text(f'''schema = "otto-cli-executor/1"
id = "toy"
binary = "toy"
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
artifact_sha256 = "{artifact}"
''')
    spec = {"manifest": str(manifest), "binary": str(binary),
            "manifest_sha256": digest(manifest.read_bytes()), "artifact_sha256": artifact,
            "home": str(home), "scope": "read-only"}
    binding = {"model": "acme/toy-model", "transport": "cli",
               "effort": "high", "read_only": True}
    selection = {"executor": "toy"}
    appointment = Appointment(appointment_id="appt-123", workspace="w", role="worker",
                              target="t", expected_epoch=0, expires_at="2099-01-01T00:00:00Z",
                              created_at="2025-01-01T00:00:00Z",
                              workspace_root=str(tmp_path), model=binding["model"], allocation=selection,
                              allocation_permit={"binding": binding, "selection": selection})
    request = LaunchRequest(appointment=appointment, text="hello", brief="hello",
                            workspace_root=str(tmp_path), model=binding["model"], executor="toy",
                            transport="cli", effort="high", read_only=True, allocation=selection,
                            authorize=lambda: True)
    return spec, request


class HostTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.configured = configured(self.root)

    def test_pinned_offline_executor_dispatches(self):
        spec, request = self.configured
        outcome = LocalBackend({"executors": {"toy": spec}}).deliver(request)
        assert outcome.status == "delivered"
        self.assertTrue(outcome.identity["cleanup_complete"])
        self.assertEqual(outcome.identity["executor_receipt"]["classification"], "success")
        self.assertNotIn("hello", str(outcome.identity))

    def test_dry_run_does_not_invoke(self):
        spec, request = self.configured
        self.enterContext(patch("otto.executor_host.run_executor",
                                side_effect=AssertionError("dry run dispatched")))
        assert LocalBackend({"executors": {"toy": spec}}).deliver(
            replace(request, dry_run=True)).status == "dry-run"

    def test_wrong_pins_and_nonprivate_home_are_refused(self):
        spec, request = self.configured
        with self.assertRaises(ExecutorManifestError):
            load_profile("toy", {**spec, "manifest_sha256": "0" * 64})
        Path(spec["binary"]).write_text("#!/bin/sh\nexit 0\n")
        with self.assertRaises(ExecutorManifestError):
            load_profile("toy", spec)
        Path(spec["home"]).chmod(0o755)
        with self.assertRaises(ExecutorManifestError):
            load_profile("toy", spec)

    def test_scope_and_route_are_frozen(self):
        spec, request = self.configured
        with self.assertRaises(ExecutorManifestError):
            deliver(replace(request, read_only=False), spec)
        with self.assertRaises(ExecutorManifestError):
            deliver(replace(request, model="acme/other"), spec)
        with self.assertRaises(ExecutorManifestError):
            deliver(replace(request, effort="low"), spec)
        with self.assertRaises(ExecutorManifestError):
            deliver(replace(request, workspace_root=str(self.root.parent)), spec)

    def test_missing_or_lost_authority_never_dispatches(self):
        spec, request = self.configured
        with self.assertRaises(ExecutorManifestError):
            deliver(replace(request, authorize=None), spec)
        outcome = LocalBackend({"executors": {"toy": spec}}).deliver(
            replace(request, authorize=lambda: False))
        assert outcome.status != "delivered"

    def test_selection_loads_only_explicit_pinned_profiles(self):
        spec, _ = self.configured
        profile = HostProfile(backends={"local": {"executors": {"toy": spec}}})
        assert supported_local_executors(which=lambda _: None, profile=profile) == {"omp", "toy"}
        bad = HostProfile(backends={"local": {"executors": {
            "toy": {**spec, "artifact_sha256": "0" * 64}}}})
        with self.assertRaises(ExecutorManifestError):
            supported_local_executors(which=lambda _: None, profile=bad)

    def test_uncertain_execution_never_falls_back_to_manual(self):
        from io import StringIO
        spec, request = self.configured
        profile = HostProfile(backends={"local": {"executors": {"toy": spec}}})
        def fail(*args, **kwargs):
            raise OSError("outcome unknown")
        self.enterContext(patch("otto.executor_host.run_executor", fail))
        output = StringIO()
        result, _ = _deliver(request, ["local", "manual"], profile, stream=output)
        assert result.status == "uncertain_after_start"
        assert output.getvalue() == ""

    def test_executor_host_profile_must_be_private(self):
        profile = self.root / "host.toml"
        profile.write_text('[backends.local.executors.toy]\nmanifest = "x"\n')
        profile.chmod(0o644)
        with self.assertRaises(ValueError):
            load_host_profile(profile)
        profile.chmod(0o600)
        assert "toy" in load_host_profile(profile).backend_config("local")["executors"]
