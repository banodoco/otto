"""`otto routing` and the launch/allocation seam.

Two contracts share this file:

* the ``otto routing`` verbs read and write the durable allocation state
  (overrides, credit windows and billing cooldowns) through the real CLI entry
  point, against the shipped ``dev/model-routing.yaml`` and its sidecar;
* :func:`otto.runtime.launch.launch_role` freezes exactly **one** allocation
  decision before it renders the brief, so the rendered brief, the appointment
  and the delivered command can never disagree about the model, executor,
  billing rail or transport.

The shipped sidecar prefers ``codex-astra`` (``gpt-6.3-astra``, ``cli``,
``codex``, ``codex-subscription``) for the judgment routes and falls back to the
canonical ``aws/us.openai.gpt-6.3-astra`` binding. A test therefore supplies a
``codex`` on ``PATH`` to stand in for a Codex-capable local host, and relies on
``--target ec2`` (or a cooldown) to reach the canonical rail.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from pathlib import Path

from otto import cli
from otto.runtime import allocation as allocation_runtime
from otto.runtime import launch as launch_mod
from otto.runtime.launch import (
    Appointment,
    AppointmentStore,
    LaunchRequest,
    launch_role,
)

REPO = Path(__file__).resolve().parents[1]
DEV_ROUTING = REPO / "dev" / "model-routing.yaml"
DEV_ALLOCATION = REPO / "dev" / "model-allocation.yaml"

#: The rail's model: the bare id the ``codex`` CLI is invoked with.
CODEX_MODEL = "gpt-6.3-astra"
#: The canonical binding ``model-routing.yaml`` declares for route ``S``.
CANONICAL_ASTRA = "aws/us.openai.gpt-6.3-astra"
#: The model the canonical binding declares for the native route ``N``.
NATIVE_MODEL = "modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216"

PROFILE = """schema = "otto-host-profile/1"
default_backend = "local"
fallback = "allow"

[backends.aws]
instance_id = "i-0123456789abcdef0"
minutes = 30
workspace = "home"
tools = "on"
"""


#: A workspace whose own routing file adds a custom ``video_qa`` route beside a
#: read-only ``review``, so a launch can freeze a decision for a route this repo
#: never names in code.
CONTRACT_ROUTING = """\
default_route: N

defaults_by_role:
  worker: N
  orchestrator: video_qa
  reviewer: review
  lead: lead

aliases:
  astra: aws/us.openai.gpt-6.3-astra

routes:
  N:
    model: astra
  video_qa:
    model: astra
    read_only: true
    use_for: Video QA sweeps
  S:
    model: astra
  review:
    model: astra
    read_only: true
    independent: true
  lead:
    model: astra
"""

#: Its sidecar: one real ``codex`` rail, one installed CLI (``agent-cli``) that
#: has no delivery adapter, and a native rail. ``video_qa`` prefers the
#: adapter-less rail on purpose, so the selector must skip it rather than run
#: the brief under a model nothing can reach.
CONTRACT_ALLOCATION = """\
name: contract

rails:
  codex-rail:
    model: gpt-6.3-astra
    transport: cli
    executor: codex
    billing: codex-subscription
  agent-rail:
    model: gpt-6.3-astra
    transport: cli
    executor: agent-cli
    billing: agent-cli-plan
  native-rail:
    model: astra
    transport: native
    executor: omp

preferences:
  S: codex-rail
  review: codex-rail
  video_qa: agent-rail
"""


def _invoke(*args):
    """Run the CLI in-process, exactly as ``otto`` would."""
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = cli.main(list(args))
        except SystemExit as exc:
            code = exc.code
    return code, stdout.getvalue(), stderr.getvalue()


def _appointment(**overrides) -> Appointment:
    fields = dict(appointment_id="apt-test", workspace="ws", role="worker",
                  target="lane", expected_epoch=0, expires_at="2027-01-01T00:00:00Z",
                  created_at="2026-12-19T00:00:00Z", model=CODEX_MODEL)
    fields.update(overrides)
    return Appointment(**fields)


class RoutingCliCase(unittest.TestCase):
    """A throwaway state file and a ``codex`` on ``PATH`` the rails declare."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / "state.json"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        codex = self.bin / "codex"
        codex.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        codex.chmod(0o755)
        path = f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"
        patcher = unittest.mock.patch.dict(os.environ, {"PATH": path}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        # An operator's own routing file or state must never decide a test.
        for name in ("OTTO_MODEL_ROUTING", "OTTO_MODEL_ALLOCATION", "OTTO_ROUTING_STATE"):
            self.addCleanup(os.environ.pop, name, None)
            os.environ.pop(name, None)

    def routing_args(self):
        return ("--routing", str(DEV_ROUTING), "--allocation", str(DEV_ALLOCATION),
                "--state", str(self.state))

    def status(self, *extra):
        code, out, err = _invoke("routing", "status", *self.routing_args(), *extra)
        self.assertEqual(code, 0, err)
        return json.loads(out)


# --------------------------------------------------------------------------- #
# `otto routing status`
# --------------------------------------------------------------------------- #
class RoutingStatusTests(RoutingCliCase):
    def test_local_prefers_the_declared_codex_rail_and_ec2_falls_back_to_canonical(self):
        local = self.status("--target", "local", "--json")
        self.assertEqual(local["target"], "local")
        self.assertIn("codex", local["capabilities"]["executors"])
        self.assertEqual(local["capabilities"]["transports"], ["cli", "native"])
        chosen = local["routes"]["S"]["selection"]
        self.assertEqual(chosen["source"], "configured_preference")
        self.assertEqual(chosen["chosen"], "codex-astra")
        self.assertEqual((chosen["executor"], chosen["billing"]),
                         ("codex", "codex-subscription"))
        self.assertEqual(local["routes"]["S"]["binding"]["model"], CODEX_MODEL)
        self.assertEqual(local["routes"]["review"]["binding"]["transport"], "cli")
        self.assertEqual(local["routes"]["N"]["selection"]["source"], "canonical")
        self.assertEqual(chosen["routing_sha256"], local["routing_sha256"])
        self.assertIsNotNone(local["allocation_sha256"])

        ec2 = self.status("--target", "ec2", "--json")
        self.assertEqual(ec2["target"], "ec2")
        self.assertEqual(ec2["capabilities"],
                         {"executors": ["omp"], "transports": ["native"]})
        fallback = ec2["routes"]["S"]["selection"]
        self.assertEqual(fallback["source"], "canonical")
        self.assertEqual(fallback["billing"], "aws")
        self.assertEqual(ec2["routes"]["S"]["binding"]["model"], CANONICAL_ASTRA)
        self.assertEqual(fallback["skipped"][0]["rail"], "codex-astra")
        self.assertIn("cli", fallback["skipped"][0]["reason"])

    def test_the_default_status_is_a_compact_table(self):
        code, out, err = _invoke("routing", "status", *self.routing_args(),
                                 "--target", "local")
        self.assertEqual(code, 0, err)
        self.assertIn("Route", out)
        self.assertIn("Selected", out)
        self.assertIn("codex-astra", out)
        self.assertIn("configured_preference", out)

    def test_a_route_with_no_canonical_reach_is_reported_not_raised(self):
        report = self.status("--target", "local", "--json")
        self.assertEqual(sorted(report["routes"]),
                         ["N", "S", "T", "X", "advisor", "lead", "plan_judgment",
                          "review", "triage"])
        self.assertTrue(all("selection" in decision for decision in report["routes"].values()))


# --------------------------------------------------------------------------- #
# `otto routing override | prefer | pause | resume | clear | record-outcome`
# --------------------------------------------------------------------------- #
class RoutingStateTests(RoutingCliCase):
    def test_an_override_pins_a_route_and_clear_releases_it(self):
        code, out, err = _invoke("routing", "override", "N", "sonnet", "--for", "2h",
                                 "--reason", "spill",
                                 "--routing", str(DEV_ROUTING),
                                 "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        entry = json.loads(out)
        self.assertEqual((entry["target"], entry["source"], entry["reason"]),
                         ("sonnet", "owner", "spill"))
        self.assertTrue(entry["expires_at"].endswith("Z"))

        report = self.status("--target", "local", "--json")
        self.assertIn("N", report["overrides"])
        self.assertEqual(report["routes"]["N"]["selection"]["source"], "owner_override")
        self.assertEqual(report["routes"]["N"]["selection"]["reason"], "spill")
        self.assertEqual(report["routes"]["N"]["binding"]["model"],
                         "aws/us.anthropic.claude-sonnet-5-5")

        code, out, err = _invoke("routing", "clear", "override", "N",
                                 "--routing", str(DEV_ROUTING),
                                 "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["cleared"])
        self.assertEqual(
            self.status("--target", "local", "--json")["routes"]["N"]["selection"]["source"],
            "canonical")

        code, out, _ = _invoke("routing", "clear", "override", "N",
                               "--routing", str(DEV_ROUTING),
                               "--state", str(self.state), "--json")
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["cleared"])

    def test_a_preference_window_steers_a_route_until_it_expires(self):
        until = allocation_runtime.format_time(
            allocation_runtime.utcnow() + timedelta(hours=2))
        code, out, err = _invoke("routing", "prefer", "codex-week", "N=codex-astra",
                                 "--until", until, "--reason", "trial",
                                 "--routing", str(DEV_ROUTING),
                                 "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        window = json.loads(out)
        self.assertEqual(window["routes"], {"N": "codex-astra"})
        self.assertEqual(window["until"], until)

        report = self.status("--target", "local", "--json")
        self.assertIn("codex-week", report["windows"])
        chosen = report["routes"]["N"]["selection"]
        self.assertEqual(chosen["source"], "credit_window")
        self.assertEqual(chosen["reason"], "trial")
        self.assertEqual(report["routes"]["N"]["binding"]["model"], CODEX_MODEL)

        code, _, _ = _invoke("routing", "clear", "window", "codex-week",
                             "--routing", str(DEV_ROUTING),
                             "--state", str(self.state), "--json")
        self.assertEqual(code, 0)
        self.assertNotIn("codex-week",
                         self.status("--target", "local", "--json")["windows"])

    def test_a_window_target_that_names_nothing_is_refused(self):
        # A live window, not a fixed calendar instant: this assertion is about the
        # typo'd target being refused, and a hardcoded ``--until`` turns red the
        # moment wall-clock passes it, failing every shard that carries this case.
        until = allocation_runtime.format_time(
            allocation_runtime.utcnow() + timedelta(hours=2))
        code, out, err = _invoke("routing", "prefer", "typo", "S=codex-asrta",
                                 "--until", until,
                                 "--routing", str(DEV_ROUTING),
                                 "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        report = self.status("--target", "local", "--json")
        self.assertIn("error", report["routes"]["S"])

    def test_pause_skips_the_rail_and_resume_brings_it_back(self):
        code, out, err = _invoke("routing", "pause", "codex-subscription", "--for", "6h",
                                 "--reason", "quota", "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["reason"], "quota")

        report = self.status("--target", "local", "--json")
        self.assertIn("codex-subscription", report["cooldowns"])
        fallback = report["routes"]["S"]["selection"]
        self.assertEqual(fallback["source"], "canonical")
        self.assertEqual(fallback["skipped"][0]["billing"], "codex-subscription")
        self.assertEqual(report["routes"]["S"]["binding"]["model"], CANONICAL_ASTRA)

        code, out, err = _invoke("routing", "resume", "codex-subscription",
                                 "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["resumed"])
        self.assertEqual(
            self.status("--target", "local", "--json")["routes"]["S"]["selection"]["source"],
            "configured_preference")

        code, out, _ = _invoke("routing", "resume", "codex-subscription",
                               "--state", str(self.state), "--json")
        self.assertEqual(code, 0)
        self.assertFalse(json.loads(out)["resumed"])

    def test_record_outcome_pauses_only_on_real_evidence(self):
        ok = self.record("--requested", CANONICAL_ASTRA,
                         "--observed", "us.openai.gpt-6.3-astra")
        self.assertEqual(ok, {"version": allocation_runtime.OUTCOME_VERSION,
                              "action": "ok", "billing": "aws",
                              "observed": "us.openai.gpt-6.3-astra"})
        self.assertNotIn("aws", self.status("--target", "ec2", "--json")["cooldowns"])

        mismatch = self.record("--requested", CANONICAL_ASTRA, "--observed", "gpt-6.2")
        self.assertEqual(mismatch["action"], "cooldown_mismatch")
        self.assertEqual(mismatch["requested"], CANONICAL_ASTRA)
        self.assertIn("aws", self.status("--target", "ec2", "--json")["cooldowns"])

        code, out, _ = _invoke("routing", "clear", "cooldown", "aws",
                               "--routing", str(DEV_ROUTING),
                               "--state", str(self.state), "--json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["cleared"])

        # No observation at all is not evidence of a substitution.
        self.assertEqual(self.record(), {"version": allocation_runtime.OUTCOME_VERSION,
                                         "action": "unknown", "billing": "aws"})
        self.assertNotIn("aws", self.status("--target", "ec2", "--json")["cooldowns"])

        exhausted = self.record("--quota-exhausted", "--for", "3h")
        self.assertEqual(exhausted["action"], "cooldown")
        self.assertEqual(exhausted["reason"], "quota_exhausted")
        self.assertIn("aws", self.status("--target", "ec2", "--json")["cooldowns"])

    def test_a_project_override_beats_the_workspace_override_without_leaking(self):
        self.pin("S", "sonnet")
        self.pin("S", "codex-astra", "--project", "alpha")

        alpha = self.status("--target", "local", "--project", "alpha", "--json")
        self.assertEqual(alpha["routes"]["S"]["selection"]["source"], "project_override")
        self.assertEqual(alpha["routes"]["S"]["selection"]["chosen"], "codex-astra")
        self.assertEqual(alpha["routes"]["S"]["binding"]["model"], CODEX_MODEL)
        self.assertIn("alpha", alpha["project_overrides"])

        beta = self.status("--target", "local", "--project", "beta", "--json")
        self.assertEqual(beta["routes"]["S"]["selection"]["source"], "owner_override")
        self.assertEqual(beta["routes"]["S"]["binding"]["model"],
                         "aws/us.anthropic.claude-sonnet-5-5")

        default = self.status("--target", "local", "--json")
        self.assertEqual(default["routes"]["S"]["selection"]["source"], "owner_override")
        self.assertNotIn("beta", default["project_overrides"])

        code, out, err = _invoke("routing", "clear", "project-override", "S",
                                 "--project", "alpha", "--routing", str(DEV_ROUTING),
                                 "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["cleared"])
        after = self.status("--target", "local", "--project", "alpha", "--json")
        self.assertEqual(after["routes"]["S"]["selection"]["source"], "owner_override")
        self.assertNotIn("alpha", after["project_overrides"])

    def test_a_project_override_at_a_paused_rail_is_reported_as_an_error(self):
        self.pin("S", "codex-astra", "--project", "alpha")
        code, _, err = _invoke("routing", "pause", "codex-subscription", "--for", "6h",
                               "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)

        report = self.status("--target", "local", "--project", "alpha", "--json")

        self.assertIn("project override for 'S' in 'alpha' names 'codex-astra'",
                      report["routes"]["S"]["error"])
        self.assertIn("is paused until", report["routes"]["S"]["error"])

    def pin(self, route, target, *extra):
        code, out, err = _invoke("routing", "override", route, target, "--for", "2h",
                                 *extra, "--routing", str(DEV_ROUTING),
                                 "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def record(self, *extra):
        code, out, err = _invoke("routing", "record-outcome", "--billing", "aws",
                                 *extra, "--state", str(self.state), "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)


# --------------------------------------------------------------------------- #
# the launch seam — one frozen decision
# --------------------------------------------------------------------------- #
class LaunchAllocationCase(unittest.TestCase):
    """A throwaway workspace, launch state, allocation state and host profile."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.launch_state = self.root / "launch-state"
        self.state = self.root / "allocation-state.json"
        self.profile = self.root / "host-profile.toml"
        self.profile.write_text(PROFILE, encoding="utf-8")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        codex = self.bin / "codex"
        codex.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        codex.chmod(0o755)
        patcher = unittest.mock.patch.dict(
            os.environ,
            {"PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
             "OTTO_HOME": str(self.root / "otto-home"),
             "OTTO_MODEL_ROUTING": str(DEV_ROUTING)},
            clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("OTTO_MODEL_ALLOCATION", "OTTO_ROUTING_STATE"):
            self.addCleanup(os.environ.pop, name, None)
            os.environ.pop(name, None)

    def launch(self, **overrides):
        kwargs = dict(role="orchestrator", target="timeline-fit", release="18",
                      workspace=self.workspace, workspace_name="astrid-dev",
                      profile_path=self.profile, state_dir=self.launch_state,
                      state_path=self.state, projects=["timeline-fit"],
                      dry_run=True, stream=io.StringIO())
        kwargs.update(overrides)
        return launch_role(**kwargs)


class LaunchAllocationTests(LaunchAllocationCase):
    def test_a_codex_host_freezes_the_rail_into_the_brief_appointment_and_command(self):
        payload = self.launch(route="S", backend="local")

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["allocation"]["source"], "configured_preference")
        self.assertEqual(payload["allocation"]["chosen"], "codex-astra")
        self.assertEqual((payload["allocation"]["executor"],
                          payload["allocation"]["billing"],
                          payload["allocation"]["target"]),
                         ("codex", "codex-subscription", "local"))
        # One model, three records, no disagreement.
        self.assertEqual(payload["model"], CODEX_MODEL)
        self.assertIn(f"**Model:** `{CODEX_MODEL}`", payload["launch_text"])
        appointment = Appointment.from_dict(payload["appointment"])
        self.assertEqual(appointment.model, CODEX_MODEL)
        # A dry run plans the delivery and mints nothing: the frozen decision
        # lives in the payload, and no appointment is persisted (RM#22).
        self.assertIsNone(
            AppointmentStore(self.launch_state).get(appointment.appointment_id))
        # And the delivered command really carries that decision.
        command = payload["delivery"]["command"]
        self.assertEqual(command[:4], ["codex", "exec", "--json", "--model"])
        self.assertEqual(command[command.index("--model") + 1], CODEX_MODEL)
        self.assertEqual(command[command.index("--sandbox") + 1], "workspace-write")
        self.assertEqual(command[-1], "-")
        self.assertNotIn("-c", command)

    def test_a_read_only_route_is_delivered_read_only(self):
        payload = self.launch(route="review", backend="local")

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["allocation"]["executor"], "codex")
        self.assertEqual(payload["model"], CODEX_MODEL)
        command = payload["delivery"]["command"]
        self.assertEqual(command[command.index("--sandbox") + 1], "read-only")

    def test_an_explicit_native_command_must_name_the_frozen_model(self):
        """RS1 MA finding 3 (P02): a configured native command that names no model
        cannot prove it runs the admitted one, so it is refused before it spawns."""
        tee = self.root / "delivered.md"
        self.profile.write_text(
            PROFILE + f'\n[backends.local]\ncommand = ["tee", "{tee}"]\n',
            encoding="utf-8")

        payload = self.launch(route="N", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["allocation"]["source"], "canonical")
        self.assertEqual(payload["delivery"]["status"], "refused")
        self.assertIn(f"the frozen decision names model {NATIVE_MODEL!r}",
                      payload["delivery"]["detail"])
        self.assertIn("names none", payload["delivery"]["detail"])
        self.assertFalse(tee.exists(), "the brief must not run under another model")

    def test_an_explicit_native_command_naming_the_frozen_model_is_honoured(self):
        out = self.root / "delivered.md"
        runner = self.root / "runner.py"
        runner.write_text("import sys, pathlib\n"
                          "pathlib.Path(sys.argv[1]).write_text(sys.stdin.read())\n",
                          encoding="utf-8")
        command = [sys.executable, str(runner), str(out), "--model", NATIVE_MODEL]
        self.profile.write_text(
            PROFILE + "\n[backends.local]\ncommand = " + json.dumps(command) + "\n",
            encoding="utf-8")

        payload = self.launch(route="N", backend="local", dry_run=False)

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["delivery"]["command"], command)
        self.assertEqual(out.read_text(encoding="utf-8"), payload["launch_text"])

    def test_a_configured_codex_command_that_overrides_the_frozen_model_is_refused(self):
        """The card's exact case: ``codex exec --model other`` may not run the brief."""
        self.profile.write_text(
            PROFILE + '\n[backends.local]\ncommand = '
            '["codex", "exec", "--json", "--model", "other", '
            '"--sandbox", "workspace-write", "-"]\n',
            encoding="utf-8")

        payload = self.launch(route="S", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["allocation"]["executor"], "codex")
        self.assertEqual(payload["delivery"]["status"], "refused")
        self.assertIn("names 'other'", payload["delivery"]["detail"])
        self.assertIn(f"the frozen decision names model {CODEX_MODEL!r}",
                      payload["delivery"]["detail"])

    def test_a_configured_codex_command_that_preserves_the_freeze_is_honoured(self):
        command = ["codex", "exec", "--json", "--model", CODEX_MODEL,
                   "--sandbox", "read-only", "--ephemeral", "-"]
        self.profile.write_text(
            PROFILE + "\n[backends.local]\ncommand = " + json.dumps(command) + "\n",
            encoding="utf-8")

        payload = self.launch(route="review", backend="local", dry_run=False)

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["delivery"]["status"], "delivered")
        self.assertEqual(payload["delivery"]["command"], command)

    def test_a_configured_codex_command_widening_the_sandbox_is_refused(self):
        self.profile.write_text(
            PROFILE + '\n[backends.local]\ncommand = '
            f'["codex", "exec", "--json", "--model", "{CODEX_MODEL}", '
            '"--sandbox", "workspace-write", "-"]\n',
            encoding="utf-8")

        payload = self.launch(route="review", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["delivery"]["status"], "refused")
        self.assertIn("wider than the frozen 'read-only'", payload["delivery"]["detail"])

    def test_a_configured_codex_command_without_the_json_protocol_is_refused(self):
        self.profile.write_text(
            PROFILE + '\n[backends.local]\ncommand = '
            f'["codex", "exec", "--model", "{CODEX_MODEL}", '
            '"--sandbox", "workspace-write", "-"]\n',
            encoding="utf-8")

        payload = self.launch(route="S", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["delivery"]["status"], "refused")
        self.assertIn("omits the codex '--json' protocol",
                      payload["delivery"]["detail"])

    def test_a_configured_codex_command_naming_a_second_model_is_refused(self):
        """A repeated ``--model`` cannot smuggle a second model past the freeze: every
        value the argv names must be the frozen one (RS1 finding 3, P02)."""
        self.profile.write_text(
            PROFILE + '\n[backends.local]\ncommand = ["codex", "exec", "--json", '
            f'"--model", "{CODEX_MODEL}", "--model", "other", '
            '"--sandbox", "workspace-write", "-"]\n',
            encoding="utf-8")

        payload = self.launch(route="S", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["delivery"]["status"], "refused")
        self.assertIn("names 'other'", payload["delivery"]["detail"])

    def test_a_configured_native_command_naming_a_second_model_is_refused(self):
        """The same repeated-flag bypass on the native rail: ``--model NATIVE --model
        other`` may not run, because only one model can execute the brief."""
        self.profile.write_text(
            PROFILE + '\n[backends.local]\ncommand = ["tee", "/dev/null", '
            f'"--model", "{NATIVE_MODEL}", "--model", "other"]\n',
            encoding="utf-8")

        payload = self.launch(route="N", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["delivery"]["status"], "refused")
        self.assertIn("names 'other'", payload["delivery"]["detail"])

    def test_a_configured_codex_command_repeating_the_sandbox_is_refused(self):
        """``--sandbox read-only --sandbox danger-full-access`` runs wider than the
        freeze: the last value wins, so every named sandbox is checked."""
        self.profile.write_text(
            PROFILE + '\n[backends.local]\ncommand = '
            f'["codex", "exec", "--json", "--model", "{CODEX_MODEL}", '
            '"--sandbox", "read-only", "--sandbox", "danger-full-access", "-"]\n',
            encoding="utf-8")

        payload = self.launch(route="review", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertIn("wider than the frozen 'read-only'",
                      payload["delivery"]["detail"])

    def test_a_configured_codex_command_bypassing_the_sandbox_is_refused(self):
        """``--dangerously-bypass-approvals-and-sandbox`` / ``--yolo`` run unsandboxed,
        so they are refused whatever the decision froze (here a writable ``S``)."""
        for flag in ("--dangerously-bypass-approvals-and-sandbox", "--yolo"):
            with self.subTest(flag=flag):
                command = ["codex", "exec", "--json", "--model", CODEX_MODEL,
                           "--sandbox", "workspace-write", flag, "-"]
                self.profile.write_text(
                    PROFILE + "\n[backends.local]\ncommand = "
                    + json.dumps(command) + "\n",
                    encoding="utf-8")

                payload = self.launch(route="S", backend="local", fallback="deny")

                self.assertFalse(payload["ok"], flag)
                self.assertTrue(payload["refused"], flag)
                self.assertIn("turns the sandbox off entirely",
                              payload["delivery"]["detail"])

    def test_a_configured_codex_command_widening_a_read_only_freeze_is_refused(self):
        """``--full-auto`` / ``--approve-for-me`` select ``workspace-write``, so they
        may not run a decision frozen ``read-only``."""
        for flag in ("--full-auto", "--approve-for-me"):
            with self.subTest(flag=flag):
                command = ["codex", "exec", "--json", "--model", CODEX_MODEL,
                           "--sandbox", "read-only", flag, "-"]
                self.profile.write_text(
                    PROFILE + "\n[backends.local]\ncommand = "
                    + json.dumps(command) + "\n",
                    encoding="utf-8")

                payload = self.launch(route="review", backend="local", fallback="deny")

                self.assertFalse(payload["ok"], flag)
                self.assertTrue(payload["refused"], flag)
                self.assertIn("widens the frozen 'read-only' sandbox",
                              payload["delivery"]["detail"])

    def test_flags_after_the_end_of_options_marker_do_not_take_effect(self):
        """Everything after ``--`` is positional, so a flag spelled there is not
        honoured: the command that really runs names no model and is refused."""
        self.profile.write_text(
            PROFILE + '\n[backends.local]\ncommand = '
            '["codex", "exec", "--", "--json", '
            f'"--model", "{CODEX_MODEL}", "--sandbox", "read-only"]\n',
            encoding="utf-8")

        payload = self.launch(route="S", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertIn("names none", payload["delivery"]["detail"])

    def test_an_end_of_options_marker_after_the_flags_still_runs(self):
        """The boundary is the marker, not its presence: flags named before ``--``
        are honoured and a trailing ``-- -`` prompt is delivered unchanged."""
        command = ["codex", "exec", "--json", "--model", CODEX_MODEL,
                   "--sandbox", "read-only", "--", "-"]
        self.profile.write_text(
            PROFILE + "\n[backends.local]\ncommand = " + json.dumps(command) + "\n",
            encoding="utf-8")

        payload = self.launch(route="review", backend="local", dry_run=False)

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["delivery"]["status"], "delivered")
        self.assertEqual(payload["delivery"]["command"], command)

    def test_an_incompatible_local_command_is_refused_for_a_frozen_cli_rail(self):
        tee = self.root / "delivered.md"
        self.profile.write_text(
            PROFILE + f'\n[backends.local]\ncommand = ["tee", "{tee}"]\n',
            encoding="utf-8")

        payload = self.launch(route="S", backend="local", fallback="deny")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["allocation"]["executor"], "codex")
        self.assertEqual(payload["delivery"]["status"], "refused")
        self.assertIn("is not the 'codex' CLI the frozen rail names",
                      payload["delivery"]["detail"])
        self.assertFalse(tee.exists())

    def test_a_paused_rail_falls_back_to_the_canonical_binding_everywhere(self):
        allocation_runtime.pause_billing("codex-subscription", duration="6h",
                                        state_path=self.state)

        payload = self.launch(route="S", backend="local")

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["allocation"]["source"], "canonical")
        self.assertEqual(payload["allocation"]["skipped"][0]["rail"], "codex-astra")
        self.assertEqual(payload["model"], CANONICAL_ASTRA)
        self.assertIn(f"**Model:** `{CANONICAL_ASTRA}`", payload["launch_text"])
        self.assertEqual(Appointment.from_dict(payload["appointment"]).model,
                         CANONICAL_ASTRA)
        self.assertEqual(payload["delivery"]["command"],
                         ["omp", "--model", CANONICAL_ASTRA])

    def test_an_ec2_target_freezes_the_canonical_aws_binding_and_model_flag(self):
        payload = self.launch(route="S", backend="aws-ec2")

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["allocation"]["target"], "ec2")
        self.assertEqual(payload["allocation"]["source"], "canonical")
        self.assertEqual(payload["allocation"]["executor"], "omp")
        self.assertEqual(payload["model"], CANONICAL_ASTRA)
        self.assertEqual(Appointment.from_dict(payload["appointment"]).model,
                         CANONICAL_ASTRA)
        command = payload["delivery"]["command"]
        self.assertEqual(payload["delivery"]["backend"], "aws-ec2")
        self.assertEqual(command[command.index("--model") + 1], CANONICAL_ASTRA)

    def test_a_backend_on_another_target_is_refused_before_it_spawns(self):
        """RS1 MA finding 2 (N08): the frozen ``selection.target`` fences the
        fallback chain, so an ``ec2`` decision never drifts to the local or
        manual rail -- even with fallback allowed -- and spawns nothing there."""
        profile = launch_mod.load_host_profile(self.profile)
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace),
                                model=CANONICAL_ASTRA, dry_run=False, executor="omp",
                                transport="native",
                                allocation={"target": "ec2", "executor": "omp"})

        class Recorded(launch_mod.HostBackend):
            name = "local"
            calls = 0

            def deliver(self, request):
                Recorded.calls += 1
                return launch_mod.DeliveryOutcome("local", "printed", detail="ran")

        def resolve(name, *, profile, stream=None):
            return Recorded()

        with unittest.mock.patch.object(launch_mod, "resolve_backend", resolve):
            outcome, fallbacks = launch_mod._deliver(
                request, ["local", "manual"], profile, stream=io.StringIO())

        self.assertEqual(Recorded.calls, 0, "a mismatched target must not spawn")
        self.assertEqual([(item["backend"], item["status"]) for item in fallbacks],
                         [("local", "incompatible"), ("manual", "incompatible")])
        self.assertEqual(outcome.status, "refused")
        self.assertIn("was admitted for target 'ec2'", fallbacks[0]["detail"])
        self.assertIn("executes on 'local'", fallbacks[0]["detail"])

    def test_a_native_ec2_decision_with_no_instance_never_runs_locally(self):
        """The N08 defect seen end to end: a decision frozen for ``ec2`` whose
        fleet has no instance used to fall through to ``local`` and run the
        brief there, on a target nobody admitted. It refuses instead."""
        tee = self.root / "delivered.md"
        # No ``[backends.aws]``: the fleet backend refuses "no instance", so the
        # chain would reach ``local`` -- where this command would really run.
        self.profile.write_text(
            'schema = "otto-host-profile/1"\n'
            'default_backend = "local"\n'
            'fallback = "allow"\n'
            f'\n[backends.local]\ncommand = ["tee", "{tee}"]\n',
            encoding="utf-8")

        payload = self.launch(route="N", backend="aws-ec2", dry_run=False)

        self.assertEqual(payload["allocation"]["target"], "ec2")
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["delivery"]["status"], "refused")
        self.assertIn("was admitted for target 'ec2'", payload["delivery"]["detail"])
        self.assertEqual([(item["backend"], item["status"]) for item in payload["fallbacks"]],
                         [("aws-ec2", "refused"), ("local", "incompatible"),
                          ("manual", "incompatible")])
        self.assertFalse(tee.exists(), "the brief must not run on the local rail")

    def test_an_owner_override_at_a_paused_rail_refuses_without_writing(self):
        allocation_runtime.set_override("S", "codex-astra", scope=str(DEV_ROUTING),
                                       state_path=self.state)
        allocation_runtime.pause_billing("codex-subscription", duration="6h",
                                        state_path=self.state)

        payload = self.launch(route="S", backend="local")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertIsNone(payload["appointment"])
        self.assertIsNone(payload["launch_text"])
        self.assertIsNone(payload["allocation"])
        self.assertEqual(payload["reasons"], [
            "owner override for 'S' names 'codex-astra', which is unusable: "
            "billing 'codex-subscription' is paused until "
            + _until(self.state, "codex-subscription")])
        self.assertEqual(AppointmentStore(self.launch_state).all(), [])

    def test_a_native_only_fallback_refuses_a_frozen_cli_decision(self):
        """The guard in ``_deliver`` is exercised directly: no launch path can
        reach it, because an ``ec2`` target can never freeze a ``cli`` rail."""
        profile = launch_mod.load_host_profile(self.profile)
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace),
                                model=CODEX_MODEL, dry_run=True, executor="codex",
                                transport="cli")

        outcome, fallbacks = launch_mod._deliver(request, ["aws-ec2", "manual"], profile,
                                                stream=io.StringIO())

        self.assertEqual(fallbacks[0], {
            "backend": "aws-ec2", "status": "incompatible",
            "detail": "backend aws-ec2 cannot execute frozen cli/codex decision"})
        self.assertEqual(outcome.backend, "manual")
        self.assertTrue(outcome.ok)

    def test_a_failed_backend_keeps_its_classification_for_the_caller(self):
        """A backend that classified a confirmed exhaustion keeps that reading on
        the fallback entry, so it is never lost when delivery then falls through
        to ``manual`` (Rule O4)."""
        profile = launch_mod.load_host_profile(self.profile)
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace),
                                executor="codex")

        class Exhausted(launch_mod.HostBackend):
            name = "local"

            def deliver(self, request):
                return launch_mod.DeliveryOutcome(
                    "local", "refused", detail="codex exec exited 1",
                    classification=launch_mod.ExecutorClassification(
                        quota_exhausted=True, observed_model=CODEX_MODEL, source="codex"))

        class Printed(launch_mod.HostBackend):
            name = "manual"

            def deliver(self, request):
                return launch_mod.DeliveryOutcome("manual", "printed", detail="printed")

        backends = {"local": Exhausted(), "manual": Printed()}

        def resolve(name, *, profile, stream=None):
            return backends[launch_mod.resolve_backend_name(name)]

        with unittest.mock.patch.object(launch_mod, "resolve_backend", resolve):
            outcome, fallbacks = launch_mod._deliver(request, ["local", "manual"], profile,
                                                    stream=io.StringIO())

        self.assertEqual(outcome.backend, "manual")
        self.assertTrue(outcome.ok)
        self.assertEqual(fallbacks[0]["classification"],
                         {"quota_exhausted": True, "observed_model": CODEX_MODEL,
                          "source": "codex"})

    def test_a_post_start_timeout_is_terminal_and_never_replayed(self):
        """A started-but-unfinished delivery is ``uncertain_after_start`` and the
        fallback chain stops: no second backend may replay it (Rule O3)."""
        profile = launch_mod.load_host_profile(self.profile)
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace),
                                timeout_seconds=1)

        class Uncertain(launch_mod.HostBackend):
            name = "local"

            def deliver(self, request):
                return launch_mod.DeliveryOutcome(
                    "local", launch_mod.UNCERTAIN_AFTER_START, detail="did not finish")

        class Replay(launch_mod.HostBackend):
            name = "manual"

            def deliver(self, request):  # pragma: no cover - must never run
                raise AssertionError("a fallback ran after an uncertain delivery")

        backends = {"local": Uncertain(), "manual": Replay()}

        def resolve(name, *, profile, stream=None):
            return backends[launch_mod.resolve_backend_name(name)]

        with unittest.mock.patch.object(launch_mod, "resolve_backend", resolve):
            outcome, fallbacks = launch_mod._deliver(request, ["local", "manual"], profile,
                                                    stream=io.StringIO())

        self.assertEqual(outcome.backend, "local")
        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertFalse(outcome.ok)
        self.assertEqual([item["backend"] for item in fallbacks], ["local"])

    def test_exec_backend_reports_a_post_start_timeout_as_uncertain(self):
        backend = launch_mod.ExecBackend(
            {"command": [sys.executable, "-c", "import time; time.sleep(5)"]})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace),
                                timeout_seconds=1)

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertFalse(outcome.ok)

    def test_exec_backend_reports_a_missing_binary_as_a_replayable_refusal(self):
        backend = launch_mod.ExecBackend(
            {"command": ["/nonexistent/otto-no-such-binary"]})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, "refused")

    def test_exec_backend_reports_a_signal_death_as_uncertain(self):
        """A local executor killed by a signal returned no verdict of its own,
        so it is ``uncertain_after_start`` and never replayed (Rule O3)."""
        kill = "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
        backend = launch_mod.ExecBackend({"command": [sys.executable, "-c", kill]})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertIn("killed by signal", outcome.detail)
        self.assertFalse(outcome.ok)

    def test_a_signal_killed_local_executor_never_falls_back(self):
        """The signal death reaches ``_deliver`` as terminal, so no later
        backend replays the interrupted execution (Rule O3)."""
        profile = launch_mod.load_host_profile(self.profile)
        kill = "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
        backend = launch_mod.ExecBackend({"command": [sys.executable, "-c", kill]})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        class Replay(launch_mod.HostBackend):
            name = "manual"

            def deliver(self, request):  # pragma: no cover - must never run
                raise AssertionError("a fallback ran after an uncertain delivery")

        def resolve(name, *, profile, stream=None):
            return backend if launch_mod.resolve_backend_name(name) == "local" else Replay()

        with unittest.mock.patch.object(launch_mod, "resolve_backend", resolve):
            outcome, fallbacks = launch_mod._deliver(request, ["local", "manual"], profile,
                                                    stream=io.StringIO())

        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertEqual([item["backend"] for item in fallbacks], ["local"])

    def test_a_local_executor_clean_failure_is_a_known_refusal(self):
        """A clean nonzero exit is the executor's own reported failure — a known
        outcome — so it stays a replayable refusal (contrast the signal death)."""
        backend = launch_mod.ExecBackend(
            {"command": [sys.executable, "-c", "import sys; sys.exit(3)"]})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, "refused")
        self.assertIn("exited 3", outcome.detail)

    def test_aws_backend_reports_a_signal_death_as_uncertain(self):
        """A fleet driver killed after it may have submitted is terminal: the
        launch must not fall back to a second, local execution (Rule O3)."""
        kill = "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
        backend = launch_mod.AwsEc2Backend({
            "cli": [sys.executable, "-c", kill], "instance_id": "i-test"})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertIn("killed by signal", outcome.detail)

    def test_a_nonzero_fleet_driver_exit_is_uncertain_not_replayed(self):
        """The driver is a control plane: a nonzero exit never proves the fleet
        job was not submitted, so it is terminal and never replayed (Rule O3)."""
        profile = launch_mod.load_host_profile(self.profile)
        backend = launch_mod.AwsEc2Backend({
            "cli": [sys.executable, "-c", "import sys; sys.exit(2)"],
            "instance_id": "i-test"})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        class Replay(launch_mod.HostBackend):
            name = "local"

            def deliver(self, request):  # pragma: no cover - must never run
                raise AssertionError("a fallback ran after an uncertain fleet delivery")

        def resolve(name, *, profile, stream=None):
            return backend if launch_mod.resolve_backend_name(name) == "aws-ec2" else Replay()

        with unittest.mock.patch.object(launch_mod, "resolve_backend", resolve):
            outcome, fallbacks = launch_mod._deliver(request, ["aws-ec2", "local"], profile,
                                                     stream=io.StringIO())

        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertEqual([item["backend"] for item in fallbacks], ["aws-ec2"])

    def test_a_lost_fleet_receipt_is_uncertain_not_delivered(self):
        """A driver that reports success without a usable job receipt is a lost
        acknowledgement: uncertain, never a delivery and never a replay (Rule O3)."""
        backend = launch_mod.AwsEc2Backend({
            "cli": [sys.executable, "-c", "print('not json')"],
            "instance_id": "i-test"})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertIn("no usable job receipt", outcome.detail)

    def test_a_fleet_driver_with_a_job_receipt_delivers(self):
        """A parseable receipt naming the job is a delivery, carrying its identity."""
        script = ("import json; "
                  "print(json.dumps({'job_id': 'abc', 'instance_id': 'i-test'}))")
        backend = launch_mod.AwsEc2Backend({
            "cli": [sys.executable, "-c", script], "instance_id": "i-test"})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, "delivered")
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.identity.get("job_id"), "abc")

    def test_aws_backend_still_refuses_a_pre_run_missing_instance(self):
        """A refusal the backend proves before it runs anything stays replayable,
        so fallback is reserved for genuine non-starts (Rule O3)."""
        backend = launch_mod.AwsEc2Backend({"cli": [sys.executable, "-c", "pass"]})
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, "refused")
        self.assertIn("no instance", outcome.detail)

    def test_aws_backend_resolves_an_on_demand_host_when_it_pins_none(self):
        """Beyond a static host: with no ``--host``/``instance_id`` an injected
        resolver names the host, so a worker is started on demand (HC-4b.4)."""
        script = ("import json; "
                  "print(json.dumps({'job_id': 'abc', 'instance_id': 'i-warm'}))")
        seen = []
        backend = launch_mod.AwsEc2Backend(
            {"cli": [sys.executable, "-c", script]},
            on_demand=lambda request: seen.append(request.appointment.appointment_id)
            or "i-warm")
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, "delivered")
        self.assertEqual(seen, [request.appointment.appointment_id])
        self.assertIn("i-warm", outcome.command)

    def test_aws_backend_reports_a_failed_on_demand_resolution_as_a_refusal(self):
        """A resolver that cannot name a host refuses (replayable), never runs."""
        def unavailable(request):
            raise RuntimeError("no warm instance is available")

        backend = launch_mod.AwsEc2Backend(
            {"cli": [sys.executable, "-c", "pass"]}, on_demand=unavailable)
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace))

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, "refused")
        self.assertIn("on-demand host resolution failed", outcome.detail)

    def test_aws_backend_reports_a_post_start_timeout_as_uncertain(self):
        """A fleet driver that overruns its deadline is ``uncertain_after_start``,
        not a replayable ``refused`` (Rule O3 on the highest-cost backend)."""
        backend = launch_mod.AwsEc2Backend({
            "cli": [sys.executable, "-c", "import time; time.sleep(5)"],
            "instance_id": "i-test",
        })
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace),
                                timeout_seconds=1)

        outcome = backend.deliver(request)

        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertFalse(outcome.ok)

    def test_an_aws_post_start_timeout_is_terminal_and_never_replayed(self):
        """The ``aws-ec2`` timeout reaches ``_deliver`` as terminal, so the chain
        stops instead of silently resubmitting the job to ``manual`` (Rule O3)."""
        profile = launch_mod.load_host_profile(self.profile)
        request = LaunchRequest(appointment=_appointment(), text="brief\n",
                                brief="brief\n", workspace_root=str(self.workspace),
                                host="i-test", timeout_seconds=1)
        backend = launch_mod.AwsEc2Backend({
            "cli": [sys.executable, "-c", "import time; time.sleep(5)"],
            "instance_id": "i-test",
        })

        class Replay(launch_mod.HostBackend):
            name = "manual"

            def deliver(self, request):  # pragma: no cover - must never run
                raise AssertionError("a fallback ran after an uncertain fleet delivery")

        def resolve(name, *, profile, stream=None):
            key = launch_mod.resolve_backend_name(name)
            return backend if key == "aws-ec2" else Replay()

        with unittest.mock.patch.object(launch_mod, "resolve_backend", resolve):
            outcome, fallbacks = launch_mod._deliver(request, ["aws-ec2", "manual"], profile,
                                                    stream=io.StringIO())

        self.assertEqual(outcome.backend, "aws-ec2")
        self.assertEqual(outcome.status, launch_mod.UNCERTAIN_AFTER_START)
        self.assertEqual([item["backend"] for item in fallbacks], ["aws-ec2"])

    def test_a_project_override_freezes_its_own_decision_for_that_project_only(self):
        allocation_runtime.set_override("S", "codex-astra", project="alpha",
                                       scope=str(DEV_ROUTING), state_path=self.state)

        alpha = self.launch(route="S", backend="local", project="alpha")

        self.assertTrue(alpha["ok"], alpha["reasons"])
        self.assertEqual(alpha["allocation"]["source"], "project_override")
        self.assertEqual(alpha["allocation"]["chosen"], "codex-astra")
        self.assertEqual(alpha["model"], CODEX_MODEL)
        self.assertEqual(alpha["appointment"]["allocation"], alpha["allocation"])
        self.assertIn(f"**Model:** `{CODEX_MODEL}`", alpha["launch_text"])

        beta = self.launch(route="S", backend="local", project="beta")
        self.assertEqual(beta["allocation"]["source"], "configured_preference")

    def test_a_project_override_at_a_paused_rail_refuses_the_launch(self):
        allocation_runtime.set_override("S", "codex-astra", project="alpha",
                                       scope=str(DEV_ROUTING), state_path=self.state)
        allocation_runtime.pause_billing("codex-subscription", duration="6h",
                                        state_path=self.state)

        payload = self.launch(route="S", backend="local", project="alpha")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertEqual(payload["reasons"], [
            "project override for 'S' in 'alpha' names 'codex-astra', which is "
            "unusable: billing 'codex-subscription' is paused until "
            + _until(self.state, "codex-subscription")])

    def test_with_no_routing_document_the_launch_behaviour_is_unchanged(self):
        with unittest.mock.patch.dict(os.environ,
                                      {"HOME": str(self.root / "empty-home")},
                                      clear=False):
            os.environ.pop("OTTO_MODEL_ROUTING", None)
            payload = self.launch(backend="local")

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertIsNone(payload["allocation"])
        self.assertEqual(payload["model"], "")
        self.assertEqual(payload["delivery"]["command"], ["omp"])


# --------------------------------------------------------------------------- #
# the execution contract — one decision, every artefact
# --------------------------------------------------------------------------- #
class LaunchContractCase(unittest.TestCase):
    """A workspace declaring its own routes and rails, on a real ``codex``.

    Both ``codex`` and ``agent-cli`` are installed on ``PATH``, but only
    ``codex`` has a delivery adapter, so the selector must never freeze the
    adapter-less rail into a decision (and never run its brief under ``omp``).
    """

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "model-routing.yaml").write_text(CONTRACT_ROUTING,
                                                          encoding="utf-8")
        (self.workspace / "model-allocation.yaml").write_text(CONTRACT_ALLOCATION,
                                                             encoding="utf-8")
        self.launch_state = self.root / "launch-state"
        self.state = self.root / "allocation-state.json"
        self.profile = self.root / "host-profile.toml"
        self.profile.write_text(PROFILE, encoding="utf-8")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for name in ("codex", "agent-cli"):
            tool = self.bin / name
            tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            tool.chmod(0o755)
        patcher = unittest.mock.patch.dict(
            os.environ,
            {"PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
             "OTTO_HOME": str(self.root / "otto-home")},
            clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("OTTO_MODEL_ROUTING", "OTTO_MODEL_ALLOCATION", "OTTO_ROUTING_STATE"):
            self.addCleanup(os.environ.pop, name, None)
            os.environ.pop(name, None)

    def launch(self, **overrides):
        kwargs = dict(role="worker", target="qa-lane", workspace=self.workspace,
                      workspace_name="contract", profile_path=self.profile,
                      state_dir=self.launch_state, state_path=self.state,
                      reference_docs=(), dry_run=True, stream=io.StringIO())
        kwargs.update(overrides)
        return launch_role(**kwargs)

    def test_a_custom_route_runs_on_the_rail_it_actually_names(self):
        payload = self.launch(route="S", backend="local")

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["route"], "S")
        self.assertIn("**Route:** `S`", payload["launch_text"])
        self.assertIn(f"**Model:** `{CODEX_MODEL}`", payload["launch_text"])
        self.assertEqual(payload["allocation"]["chosen"], "codex-rail")
        self.assertEqual(payload["allocation"]["executor"], "codex")
        self.assertEqual(payload["allocation"]["billing"], "codex-subscription")
        self.assertEqual(payload["model"], CODEX_MODEL)
        self.assertEqual(Appointment.from_dict(payload["appointment"]).model, CODEX_MODEL)
        self.assertEqual(Appointment.from_dict(payload["appointment"]).allocation,
                         payload["allocation"])
        command = payload["delivery"]["command"]
        self.assertEqual(command[:4], ["codex", "exec", "--json", "--model"])
        self.assertEqual(command[command.index("--model") + 1], CODEX_MODEL)

    def test_an_installed_executor_with_no_adapter_is_never_dispatched_to_omp(self):
        payload = self.launch(route="video_qa", backend="local")

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["route"], "video_qa")
        self.assertEqual(payload["allocation"]["skipped"][0]["rail"], "agent-rail")
        self.assertEqual(payload["allocation"]["source"], "canonical")
        self.assertEqual(payload["allocation"]["executor"], "omp")
        self.assertEqual(payload["delivery"]["command"],
                         ["omp", "--model", CANONICAL_ASTRA])
        self.assertEqual(Appointment.from_dict(payload["appointment"]).allocation,
                         payload["allocation"])

    def test_a_read_only_independent_route_agrees_across_every_artefact(self):
        payload = self.launch(route="review", role="reviewer", backend="local")

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["route"], "review")
        self.assertIn("**Route:** `review`", payload["launch_text"])
        self.assertIn(f"**Model:** `{CODEX_MODEL}`", payload["launch_text"])
        self.assertEqual(payload["allocation"]["chosen"], "codex-rail")
        self.assertEqual(payload["allocation"]["executor"], "codex")
        appointment = Appointment.from_dict(payload["appointment"])
        self.assertEqual(appointment.model, CODEX_MODEL)
        self.assertEqual(appointment.allocation, payload["allocation"])
        command = payload["delivery"]["command"]
        self.assertEqual(command[command.index("--sandbox") + 1], "read-only")

    def test_the_claim_receipt_carries_the_same_frozen_decision(self):
        # A claim needs a persisted appointment, so this launch is not a dry run.
        payload = self.launch(route="S", backend="local", dry_run=False)

        claimed = launch_mod.claim_role(
            appointment_id=payload["appointment"]["appointment_id"],
            claimant="worker-1", state_dir=self.launch_state)

        self.assertTrue(claimed["ok"], claimed)
        self.assertIn(f"- model: `{CODEX_MODEL}`", claimed["receipt_markdown"])
        self.assertEqual(AppointmentStore(self.launch_state).get(
            payload["appointment"]["appointment_id"]).allocation,
            payload["allocation"])

    def test_status_and_launch_agree_on_the_deliverable_executors(self):
        report = allocation_runtime.status_report(
            routing_path=self.workspace / "model-routing.yaml", workspace=self.workspace,
            state_path=self.state, target="local",
            supported_executors=launch_mod.supported_local_executors())

        self.assertEqual(report["capabilities"]["executors"], ["codex", "omp"])
        for route, role in (("S", "worker"), ("review", "reviewer"), ("video_qa", "worker")):
            with self.subTest(route=route):
                payload = self.launch(route=route, role=role, backend="local")
                frozen = payload["allocation"]
                self.assertEqual(report["routes"][route]["selection"], frozen)
                self.assertEqual(report["routes"][route]["binding"]["model"], payload["model"])
                self.assertNotEqual(frozen["executor"], "agent-cli")


# --------------------------------------------------------------------------- #
# Executor output classification (MA-5 Rule O4)
# --------------------------------------------------------------------------- #
class ExecutorClassificationTests(unittest.TestCase):
    """Only the adapter's own structured reading is a signal; free text is not."""

    def test_free_text_never_sets_quota_exhausted(self):
        for text in ("quota exhausted",
                     "Error: rate limit exceeded\nquota exhausted",
                     "429 too many requests",
                     '{"quota_exhausted": true}',
                     '"quota exhausted"'):
            with self.subTest(text=text):
                result = launch_mod.classify_executor_output("codex", text)
                self.assertFalse(result.quota_exhausted)
                self.assertIsNone(result.observed_model)

    def test_a_typed_exhaustion_code_cools_and_a_transient_one_does_not(self):
        for code in ("quota_exceeded", "api_spend_limit_exceeded", "usage_not_included"):
            with self.subTest(code=code):
                self.assertTrue(launch_mod.classify_executor_output(
                    "codex", f'{{"type":"error","code":"{code}"}}').quota_exhausted)
        for code in ("response_stream_failed", "connection_failed", "retry_limit",
                     "internal_server_error"):
            with self.subTest(code=code):
                self.assertFalse(launch_mod.classify_executor_output(
                    "codex", f'{{"type":"error","code":"{code}"}}').quota_exhausted)

    def test_the_model_is_read_only_from_a_typed_event(self):
        stdout = "\n".join([
            '{"type":"turn.started","model":"gpt-6.3-astra"}',
            '{"type":"item.completed","item":{"text":"a downgraded model gpt-9 ran"}}',
        ])
        result = launch_mod.classify_executor_output("codex", stdout)
        self.assertEqual(result.observed_model, "gpt-6.3-astra")

    def test_a_typed_event_naming_the_unknown_sentinel_reports_no_model(self):
        # Rule O1: an event that names the sentinel names no concrete model, so
        # the rail is never cooled for a substitution against it.
        for model in ("unknown", " Unknown "):
            with self.subTest(model=model):
                result = launch_mod.classify_executor_output(
                    "codex", f'{{"type":"session.created","model":"{model}"}}')
                self.assertIsNone(result.observed_model)

    def test_an_executor_with_no_adapter_contributes_no_signal(self):
        result = launch_mod.classify_executor_output("omp", "quota_exceeded")
        self.assertEqual(result.to_dict(),
                         {"quota_exhausted": False, "observed_model": None, "source": "none"})


class LocalBackendClassificationTests(unittest.TestCase):
    """``LocalBackend`` hands the executor's own reading to the reader (Rule O4)."""

    class _Completed:
        def __init__(self, stdout, returncode=0, stderr=""):
            self.stdout, self.returncode, self.stderr = stdout, returncode, stderr

    def _request(self, executor):
        return LaunchRequest(appointment=_appointment(), text="brief\n", brief="brief\n",
                             workspace_root=".", executor=executor)

    def test_the_adapter_classifies_its_own_executor_output(self):
        backend = launch_mod.LocalBackend({})
        classification = backend.classify(
            self._request("codex"),
            self._Completed('{"type":"error","code":"api_spend_limit_exceeded"}'))
        self.assertTrue(classification.quota_exhausted)
        self.assertEqual(classification.source, "codex")

    def test_the_native_harness_contributes_no_classification(self):
        backend = launch_mod.LocalBackend({})
        classification = backend.classify(self._request("omp"),
                                          self._Completed("quota exhausted"))
        self.assertEqual(classification.to_dict(),
                         {"quota_exhausted": False, "observed_model": None, "source": "none"})



def _until(state_path: Path, billing: str) -> str:
    entry = allocation_runtime.load_state(state_path=state_path)["cooldowns"][billing]
    return entry["until"]


class RoutingChangeCliTests(RoutingCliCase):
    """``otto routing preview`` -> ``apply --expect`` -> ``undo`` end to end."""

    def setUp(self):
        super().setUp()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "otto.toml").write_text(
            'version = 1\n\n[workspace]\nname = "routing-change-fixture"\n'
            'skill_namespace = "routing-change-fixture-"\n\n'
            '[organisation]\nname = "software"\n', encoding="utf-8")
        self.document = self.workspace / "model-routing.yaml"

    def change_args(self, *extra):
        return ("--workspace", str(self.workspace), "--template", "software", *extra)

    def preview(self, *extra) -> dict:
        code, out, err = _invoke("routing", "preview", *self.change_args("--json"), *extra)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertFalse(payload["applies"])
        return payload

    def apply(self, token, *extra):
        return _invoke("routing", "apply", *self.change_args("--json", "--expect", token), *extra)

    def test_the_pin_move_round_trips_through_preview_apply_and_undo(self):
        first = self.preview()
        self.assertTrue(first["changed"])
        self.assertEqual([first["source"]["pack"], first["source"]["template"]],
                         ["delivery", "software"])
        self.assertEqual(sorted(first["targets"]), ["ec2", "local"])
        code, out, err = self.apply(first["preview"])
        self.assertEqual(code, 0, err)
        applied = json.loads(out)
        self.assertTrue(applied["applied"])
        written = self.document.read_bytes()
        self.assertIn(b"pack: delivery", written)
        self.assertIn(b"template: software", written)
        # The same plan, reviewed again over the bytes it wrote, changes nothing.
        self.assertFalse(self.preview()["changed"])
        # A token cannot be replayed once the plan has moved on.
        code, out, err = self.apply(first["preview"])
        self.assertEqual(code, 1)
        self.assertIn("changed since that preview", err)
        self.assertEqual(self.document.read_bytes(), written)
        # Undo restores the bytes the apply replaced — here, no document at all.
        code, out, err = _invoke("routing", "undo", "--workspace", str(self.workspace), "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["status"], "restored")
        self.assertFalse(self.document.exists())
        code, out, err = _invoke("routing", "undo", "--workspace", str(self.workspace), "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["status"], "already-restored")

    def candidate_pack(self) -> Path:
        """A copy of the delivery pack whose declared ``S`` default moved on."""
        import shutil

        from otto.core.resources import PACKS_ROOT
        from otto.runtime import routing as routing_mod

        candidate = self.root / "delivery"
        shutil.copytree(PACKS_ROOT / "delivery", candidate)
        declared = candidate / "routing" / "software-model-routing.yaml"
        table = routing_mod.parse_routing_yaml(declared.read_text(encoding="utf-8"))
        table["routes"]["S"]["model"] = "sonnet"
        declared.write_text(routing_mod.render_routing_yaml(table), encoding="utf-8")
        return candidate

    def test_a_candidate_pack_tree_is_previewed_before_it_is_installed(self):
        candidate = self.candidate_pack()
        code, out, err = _invoke("routing", "preview", *self.change_args("--candidate",
                                                                        str(candidate), "--json"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["changed"])
        local = {row["route"]: row for row in payload["targets"]["local"]}
        self.assertIsNone(local["S"]["before"])
        self.assertIn("sonnet", local["S"]["after"]["model"])
        self.assertEqual(payload["source"]["pack"], "delivery")
        self.assertFalse(self.document.exists(), "a preview writes nothing")
        # Applying writes the reviewed bytes, and undo takes them back out again.
        code, out, err = self.apply(payload["preview"], "--candidate", str(candidate))
        self.assertEqual(code, 0, err)
        self.assertIn("sonnet", self.document.read_text(encoding="utf-8"))
        code, out, err = _invoke("routing", "undo", "--workspace", str(self.workspace), "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["status"], "restored")
        self.assertFalse(self.document.exists())

    def test_a_masked_preference_needs_the_route_named_before_applying(self):
        self.assertEqual(self.apply(self.preview()["preview"])[0], 0)
        (self.workspace / "model-allocation.yaml").write_text(
            "name: local\n\nrails:\n  astra-rail:\n"
            "    model: gpt-6.3-astra\n    transport: cli\n    executor: codex\n"
            "    billing: codex-subscription\n\npreferences:\n  S: astra-rail\n",
            encoding="utf-8")
        candidate = self.candidate_pack()
        # The blocked plan is still reported, and the review's own status says so.
        code, out, err = _invoke("routing", "preview",
                                 *self.change_args("--candidate", str(candidate), "--json"))
        self.assertEqual(code, 1, err)
        review = json.loads(out)
        self.assertIn("masked-billing-preference", [item["code"] for item in review["findings"]])
        before = self.document.read_bytes()
        code, out, err = self.apply(review["preview"], "--candidate", str(candidate))
        self.assertEqual(code, 1)
        self.assertIn("--explicit", err)
        self.assertEqual(self.document.read_bytes(), before)
        # Naming the route is the choice the mask asks for.
        code, out, err = _invoke(
            "routing", "preview", *self.change_args("--candidate", str(candidate), "--json",
                                                    "--intent", "customize",
                                                    "--explicit", "routes.S.model=sonnet"))
        self.assertEqual(code, 0, err)
        chosen = json.loads(out)
        self.assertEqual(chosen["blockers"], [])
        code, out, err = self.apply(chosen["preview"], "--candidate", str(candidate),
                                    "--intent", "customize", "--explicit", "routes.S.model=sonnet")
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["applied"])


if __name__ == "__main__":
    unittest.main()
