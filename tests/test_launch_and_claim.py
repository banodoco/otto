"""`otto launch` + `otto claim`: the pending-appointment custody pipeline.

The pipeline is proved on the behaviour that keeps one slot to one holder, not
on a happy path:

* **One custody act.** A launch renders exactly one self-contained copy-paste
  block whose Step 1 is `otto claim --appointment <id>`; nothing else in it
  grants authority, and it carries no schedule claim Otto has not verified.
* **A monotonic epoch fences every redemption.** The epoch for a slot only
  increases: a claim minted at an older epoch is refused even though it has not
  expired, and two concurrent claimers cannot both succeed.
* **Replay is idempotent, competition is not.** Re-claiming as the same
  claimant returns the *original* receipt; a different claimant, a pinned
  mismatch, an expired window, a stale epoch and an unknown id all fail closed
  with a machine-readable reason.
* **Backends are dumb plugs.** `manual` prints, `local` pipes the brief to a
  configured command, `aws-ec2` delegates to the fleet driver and maps
  `--size`, and any *other* name is a plugin declared in `host-profile.toml`.
* **Zero permanent credentials.** A rendered launch that carries anything
  credential-shaped is refused before it is stored or delivered.

Standard library only; every test writes into a throwaway directory.
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from otto import cli
from otto.runtime import launch as launch_mod
from otto.runtime.launch import (
    APPOINTMENT_SCHEMA_VERSION,
    LAUNCH_SCHEMA_VERSION,
    SCHEDULE_OPERATOR_MANAGED,
    Appointment,
    AppointmentStore,
    AwsEc2Backend,
    CredentialLeakError,
    LocalBackend,
    ManualBackend,
    PluginBackend,
    active_holder,
    assert_no_credentials,
    claim_command,
    claim_role,
    custody_epoch,
    default_state_dir,
    discover_reference_docs,
    find_credentials,
    launch_role,
    load_host_profile,
    resolve_backend,
    slot_key,
)

PROFILE_TEMPLATE = """schema = "otto-host-profile/1"
default_backend = "{default}"
fallback = "{fallback}"

[backends.local]
command = {local_command}

[backends.aws]
instance_id = "i-0123456789abcdef0"
minutes = 30
workspace = "home"
tools = "on"
sizes = {{ small = "t3.small", compute = "t3.2xlarge" }}

[backends.gcp]
command = ["tee", "{tee_path}"]
"""


class LaunchCase(unittest.TestCase):
    """Shared fixture: a throwaway workspace, state dir and profile."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.state = self.root / "state"
        self.tee = self.root / "delivered-brief.md"
        self.profile_path = self.root / "host-profile.toml"
        self._env = unittest.mock.patch.dict(
            os.environ, {"OTTO_HOME": str(self.root / "otto-home")}, clear=False)
        self._env.start()
        self.addCleanup(self._env.stop)
        self.addCleanup(self._tmp.cleanup)

    def write_profile(self, *, default="manual", fallback="allow", local_command=None):
        """Write a profile whose proc-capable backends never touch the real host.

        Every command here is a local ``tee`` into the fixture directory, so a
        test proves the brief travelled on stdin without launching anything.
        """
        command = local_command if local_command is not None \
            else f'["tee", "{self.tee}"]'
        self.profile_path.write_text(
            PROFILE_TEMPLATE.format(default=default, fallback=fallback,
                                    local_command=command, tee_path=self.tee),
            encoding="utf-8")
        return self.profile_path

    def launch(self, **overrides):
        """One launch against the throwaway fixtures; the manual brief is captured."""
        kwargs = dict(role="orchestrator", target="timeline-fit", release="18",
                      workspace=self.workspace, workspace_name="astrid-dev",
                      backend="manual", profile_path=self.profile_path,
                      state_dir=self.state, projects=["timeline-fit"],
                      stream=io.StringIO())
        kwargs.update(overrides)
        return launch_role(**kwargs)

    def claim(self, appointment_id, claimant="orchestrator-agent", **overrides):
        kwargs = dict(appointment_id=appointment_id, claimant=claimant,
                      state_dir=self.state)
        kwargs.update(overrides)
        return claim_role(**kwargs)


# --------------------------------------------------------------------------- #
# the copy-paste brief and its one custody act
# --------------------------------------------------------------------------- #
class ManualLaunchTests(LaunchCase):
    def test_manual_launch_prints_one_self_contained_copy_paste_block(self):
        stream = io.StringIO()
        payload = self.launch(stream=stream)

        self.assertTrue(payload["ok"], payload["reasons"])
        printed = stream.getvalue()
        self.assertEqual(printed, payload["launch_text"])
        self.assertEqual(printed.count("OTTO LAUNCH — copy all of this block"), 1)
        self.assertIn("Step 1 — claim this appointment", printed)
        self.assertIn(f"otto claim --appointment {payload['appointment']['appointment_id']}",
                      printed)
        # The brief itself follows the header, and the whole thing is one block.
        self.assertIn("# Role & posture (layer 1)", printed)
        self.assertIn("# Proof & stop contract (layer 4)", printed)
        self.assertEqual(payload["credentials_found"], 0)
        self.assertEqual(find_credentials(printed), ())

    def test_launch_reports_the_schedule_as_operator_managed(self):
        payload = self.launch()
        self.assertEqual(payload["schedule_status"], SCHEDULE_OPERATOR_MANAGED)
        self.assertEqual(payload["delivery"]["schedule_status"], SCHEDULE_OPERATOR_MANAGED)
        self.assertIn("Schedule:    operator-managed", payload["launch_text"])
        self.assertNotIn("verified", payload["launch_text"].split("Step 1")[0])

    def test_launch_records_a_pending_appointment_at_the_live_epoch(self):
        payload = self.launch()
        appointment = Appointment.from_dict(payload["appointment"])
        self.assertEqual(appointment.state, "pending")
        self.assertEqual(appointment.schema, APPOINTMENT_SCHEMA_VERSION)
        self.assertEqual(appointment.slot,
                         slot_key("astrid-dev", "orchestrator", "timeline-fit"))
        self.assertEqual(appointment.expected_epoch, 0)
        self.assertIsNone(appointment.redeemed_by)
        stored = AppointmentStore(self.state).get(appointment.appointment_id)
        self.assertEqual(stored, appointment)

    def test_a_second_launch_of_the_same_slot_stays_at_the_same_epoch(self):
        first = self.launch()
        second = self.launch()
        self.assertEqual(first["appointment"]["expected_epoch"], 0)
        self.assertEqual(second["appointment"]["expected_epoch"], 0)
        self.assertNotEqual(first["appointment"]["appointment_id"],
                            second["appointment"]["appointment_id"])

    def test_lead_brief_carries_its_check_in_contract(self):
        payload = self.launch(role="lead", target="organisations", release="organisations")
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["check_in"]["role"], "leader")
        self.assertEqual(payload["check_in"]["cadence"], "3h")
        self.assertFalse(payload["check_in"]["schedule_verified"])
        self.assertIn("Check-in — role `leader`, cadence `3h`", payload["launch_text"])
        self.assertIn("UNVERIFIED — prove the wake path", payload["launch_text"])

    def test_declared_cadence_narrows_every_continuing_role(self):
        payload = self.launch(cadence="45m")
        self.assertEqual(payload["check_in"]["cadence"], "45m")
        self.assertIn("cadence `45m`", payload["launch_text"])

    def test_manager_brief_carries_its_own_check_in_contract(self):
        payload = self.launch(role="manager", target="timeline-format", lane="timeline-format")
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["check_in"]["role"], "manager")
        self.assertIn("Check-in — role `manager`, cadence `1h`", payload["launch_text"])

    def test_mixed_lane_orchestrator_brief_names_every_project_mode(self):
        payload = self.launch(
            projects=["timeline-fit", "timeline-format", "loop"],
            project_modes=["timeline-fit=programmatic"],
            dispatcher_command="otto dispatch --lane {lane}",
            focus=["cut the release"], owner_holds=["owner hold: no migration"])
        self.assertTrue(payload["ok"], payload["reasons"])
        context = payload["execution_context"]
        self.assertEqual(context["projects"]["timeline-fit"]["dispatch_mode"], "programmatic")
        self.assertEqual(context["projects"]["timeline-format"]["dispatch_mode"], "manual")
        self.assertEqual(context["projects"]["loop"]["dispatch_mode"], "manual")
        brief = payload["launch_text"]
        self.assertIn("| `timeline-fit` | `programmatic` (trusted dispatcher)", brief)
        self.assertIn("| `timeline-format` | `manual` |", brief)
        self.assertIn("otto dispatch --lane timeline-fit", brief)
        self.assertIn("owner hold: no migration", brief)

    def test_a_programmatic_lane_without_a_dispatcher_refuses(self):
        payload = self.launch(lane_mode="programmatic",
                              projects=["timeline-fit"],
                              project_modes=["timeline-fit=programmatic"])
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertIn("missing_dispatcher_command", payload["reasons"])
        self.assertIsNone(payload["appointment"])
        self.assertIsNone(payload["launch_text"])

    def test_a_credential_shaped_brief_refuses_before_it_is_stored(self):
        secret = "ghp_" + "A" * 30
        with self.assertRaises(CredentialLeakError) as caught:
            self.launch(assignment=f"token {secret}")
        self.assertNotIn(secret, str(caught.exception))
        self.assertEqual(AppointmentStore(self.state).all(), [])

    def test_role_words_are_used_verbatim_when_supplied(self):
        payload = self.launch(role_text="# Role: orchestrator\n\nCut and carry.\n")
        self.assertIn("Cut and carry.", payload["launch_text"])


# --------------------------------------------------------------------------- #
# backends
# --------------------------------------------------------------------------- #
class BackendTests(LaunchCase):
    def test_local_dry_run_plans_the_configured_command_and_runs_nothing(self):
        self.write_profile(local_command='["tee", "should-not-exist.md"]')
        payload = self.launch(backend="local", dry_run=True)
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["delivery"]["status"], "dry-run")
        self.assertEqual(payload["delivery"]["backend"], "local")
        self.assertIn("would pipe", payload["delivery"]["detail"])
        self.assertFalse((self.root / "should-not-exist.md").exists())

    def test_local_defaults_to_omp_when_the_profile_configures_nothing(self):
        backend = resolve_backend("local", profile=load_host_profile(self.profile_path))
        self.assertIsInstance(backend, LocalBackend)
        self.assertEqual(backend.command(), ("omp",))

    def test_local_delivers_the_brief_on_stdin(self):
        self.write_profile(local_command=f'["tee", "{self.tee}"]')
        payload = self.launch(backend="local")
        self.assertEqual(payload["delivery"]["status"], "delivered")
        self.assertEqual(self.tee.read_text(encoding="utf-8"), payload["launch_text"])

    def test_aws_dry_run_maps_the_size_and_reports_the_fleet_limit(self):
        self.write_profile()
        payload = self.launch(backend="aws", dry_run=True, size="compute")
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["delivery"]["backend"], "aws-ec2")
        self.assertIn("size compute → t3.2xlarge", payload["delivery"]["detail"])
        self.assertIn("limit 3000", payload["delivery"]["detail"])
        command = payload["delivery"]["command"]
        self.assertIn("deploy.aws.driver.ec2_cli", command)
        self.assertIn("--job-id", command)
        self.assertEqual(command[command.index("--minutes") + 1], "30")

    def test_aws_accepts_its_short_alias(self):
        payload = self.launch(backend="aws", dry_run=True)
        self.assertEqual(payload["delivery"]["backend"], "aws-ec2")

    def test_aws_refuses_without_an_instance(self):
        self.write_profile()
        self.profile_path.write_text(
            self.profile_path.read_text(encoding="utf-8").replace(
                'instance_id = "i-0123456789abcdef0"', 'instance_id = ""'),
            encoding="utf-8")
        payload = self.launch(backend="aws", fallback="deny")
        self.assertFalse(payload["ok"])
        self.assertIn("no instance", payload["delivery"]["detail"])

    def test_a_plugin_backend_declared_in_the_profile_delivers(self):
        self.write_profile()
        payload = self.launch(backend="gcp")
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["delivery"]["backend"], "gcp")
        self.assertEqual(payload["delivery"]["status"], "delivered")
        self.assertIn("gcp", launch_mod.backend_names(load_host_profile(self.profile_path)))
        self.assertEqual(self.tee.read_text(encoding="utf-8"), payload["launch_text"])

    def test_a_plugin_backend_is_built_from_its_profile_command(self):
        self.write_profile()
        backend = resolve_backend("gcp", profile=load_host_profile(self.profile_path))
        self.assertIsInstance(backend, PluginBackend)
        self.assertEqual(backend.command(), ("tee", str(self.tee)))

    def test_the_profile_default_backend_is_used_when_none_is_named(self):
        self.write_profile(default="local")
        payload = self.launch(backend=None)
        self.assertEqual(payload["delivery"]["backend"], "local")

    def test_an_unknown_backend_falls_back_to_local_then_manual(self):
        self.write_profile(local_command='["false"]')
        stream = io.StringIO()
        payload = self.launch(backend="nope", stream=stream)
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual([step["backend"] for step in payload["fallbacks"]],
                         ["nope", "local"])
        self.assertEqual(payload["delivery"]["backend"], "manual")
        self.assertEqual(stream.getvalue(), payload["launch_text"])

    def test_fallback_deny_refuses_an_unknown_backend_instead(self):
        self.write_profile(fallback="deny")
        payload = self.launch(backend="nope")
        self.assertFalse(payload["ok"])
        self.assertIn("unknown backend", payload["delivery"]["detail"])

    def test_an_absent_profile_is_empty_not_an_error(self):
        profile = load_host_profile(self.root / "missing.toml")
        self.assertEqual(profile.default_backend, "local")
        self.assertEqual(profile.backends, {})
        self.assertEqual(profile.declared_plugins(), ())

    def test_an_unsupported_profile_schema_is_refused(self):
        self.profile_path.write_text('schema = "otto-host-profile/99"\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            load_host_profile(self.profile_path)

    def test_manual_backend_prints_and_reports_printed(self):
        appointment = Appointment("apt-x", "ws", "lead", "rel", 0, "2999-01-01T00:00:00Z",
                                  "2026-01-01T00:00:00Z")
        request = launch_mod.LaunchRequest(appointment=appointment, text="hello\n",
                                           brief="hello\n", workspace_root=".")
        stream = io.StringIO()
        outcome = ManualBackend(stream=stream).deliver(request)
        self.assertEqual(outcome.status, "printed")
        self.assertEqual(stream.getvalue(), "hello\n")
        self.assertTrue(outcome.ok)

    def test_aws_backend_refuses_a_brief_over_the_fleet_limit(self):
        backend = AwsEc2Backend({"instance_id": "i-0123456789abcdef0"})
        appointment = Appointment("apt-x", "ws", "lead", "rel", 0, "2999-01-01T00:00:00Z",
                                  "2026-01-01T00:00:00Z")
        request = launch_mod.LaunchRequest(appointment=appointment, text="x" * 4000,
                                           brief="x" * 4000, workspace_root=".")
        outcome = backend.deliver(request)
        self.assertEqual(outcome.status, "refused")
        self.assertIn("the fleet accepts 3000 bytes", outcome.detail)


# --------------------------------------------------------------------------- #
# claim — the fence
# --------------------------------------------------------------------------- #
class ClaimTests(LaunchCase):
    def test_launch_claim_happy_path_bumps_the_epoch_once(self):
        payload = self.launch()
        appointment_id = payload["appointment"]["appointment_id"]
        result = self.claim(appointment_id)

        self.assertTrue(result["ok"], result["reasons"])
        self.assertEqual(result["state"], "redeemed")
        self.assertEqual(result["previous_epoch"], 0)
        self.assertEqual(result["epoch"], 1)
        self.assertFalse(result["idempotent"])
        self.assertEqual(result["holder"]["claimant"], "orchestrator-agent")
        self.assertEqual(result["slot"], "astrid-dev::orchestrator::timeline-fit")

        # Both stores agree, and the slot's epoch is durable.
        stored = AppointmentStore(self.state).get(appointment_id)
        self.assertEqual(stored.state, "redeemed")
        self.assertEqual(stored.redeemed_by, "orchestrator-agent")
        self.assertEqual(stored.claim_receipt_id, result["receipt_id"])

    def test_replayed_claim_by_the_same_claimant_returns_the_original_receipt(self):
        appointment_id = self.launch()["appointment"]["appointment_id"]
        first = self.claim(appointment_id)
        replay = self.claim(appointment_id)

        self.assertTrue(replay["ok"])
        self.assertTrue(replay["idempotent"])
        self.assertEqual(replay["receipt_id"], first["receipt_id"])
        self.assertEqual(replay["receipt_markdown"], first["receipt_markdown"])
        self.assertEqual(replay["epoch"], first["epoch"])

    def test_a_competing_claimant_is_refused(self):
        appointment_id = self.launch()["appointment"]["appointment_id"]
        self.claim(appointment_id, claimant="first")
        rival = self.claim(appointment_id, claimant="rival")

        self.assertFalse(rival["ok"])
        self.assertEqual(rival["reason"], "appointment_already_redeemed")
        self.assertIsNone(rival["receipt_id"])
        self.assertEqual(active_holder(self.binding_store(), "astrid-dev::orchestrator::timeline-fit")
                         ["claimant"], "first")

    def test_a_stale_epoch_claim_is_refused_even_though_it_has_not_expired(self):
        first = self.launch()
        second = self.launch()
        self.claim(second["appointment"]["appointment_id"], claimant="newer")

        stale = self.claim(first["appointment"]["appointment_id"], claimant="older")
        self.assertFalse(stale["ok"])
        self.assertEqual(stale["reason"], "stale_epoch")
        self.assertIn("a newer holder exists", stale["detail"])
        # The holder the newer appointment installed is untouched.
        self.assertEqual(
            custody_epoch(self.binding_store(), "astrid-dev::orchestrator::timeline-fit"), 1)

    def test_an_expired_appointment_is_refused(self):
        payload = self.launch(ttl_seconds=1)
        appointment_id = payload["appointment"]["appointment_id"]
        expired = self.claim(appointment_id, now="2999-01-01T00:00:00Z")
        self.assertFalse(expired["ok"])
        self.assertEqual(expired["reason"], "appointment_expired")
        self.assertEqual(
            AppointmentStore(self.state).get(appointment_id).state, "pending")

    def test_an_appointment_pinned_to_one_claimant_refuses_another(self):
        appointment_id = self.launch(claimant="pinned-agent")["appointment"]["appointment_id"]
        wrong = self.claim(appointment_id, claimant="someone-else")
        self.assertFalse(wrong["ok"])
        self.assertEqual(wrong["reason"], "claimant_mismatch")
        self.assertTrue(self.claim(appointment_id, claimant="pinned-agent")["ok"])

    def test_an_unknown_appointment_is_refused(self):
        result = self.claim("apt-nope")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "unknown_appointment")
        self.assertEqual(
            custody_epoch(self.binding_store(), "astrid-dev::orchestrator::timeline-fit"), 0)

    def test_the_receipt_is_a_board_ready_claim_fragment(self):
        result = self.claim(self.launch()["appointment"]["appointment_id"])
        receipt = result["receipt_markdown"]
        self.assertTrue(receipt.startswith(f"<!-- otto:claim:{result['appointment_id']} -->"))
        self.assertIn("**CLAIM** — role `orchestrator`", receipt)
        self.assertIn("- epoch: `1` (was `0`)", receipt)
        self.assertIn(f"- receipt: `{result['receipt_id']}`", receipt)
        self.assertIn("- state: `redeemed`", receipt)

    def test_the_receipt_can_be_written_for_posting(self):
        target = self.root / "receipts" / "claim.md"
        result = self.claim(self.launch()["appointment"]["appointment_id"],
                            receipt_path=target)
        self.assertEqual(target.read_text(encoding="utf-8"), result["receipt_markdown"])
        self.assertEqual(result["receipt_path"], str(target))

    def test_epochs_advance_monotonically_across_successive_holders(self):
        seen = []
        for index in range(3):
            appointment_id = self.launch()["appointment"]["appointment_id"]
            seen.append(self.claim(appointment_id, claimant=f"holder-{index}")["epoch"])
        self.assertEqual(seen, [1, 2, 3])
        entry = self.binding_store().transact(
            lambda data: data["launch_custody"]["astrid-dev::orchestrator::timeline-fit"],
            save=False)
        self.assertEqual([item["epoch"] for item in entry["history"]], [1, 2, 3])

    def test_two_concurrent_claimers_cannot_both_win(self):
        appointment_id = self.launch()["appointment"]["appointment_id"]
        results: list[dict] = []
        start = threading.Barrier(2)

        def race(claimant: str) -> None:
            start.wait(timeout=10)
            results.append(self.claim(appointment_id, claimant=claimant))

        threads = [threading.Thread(target=race, args=(name,))
                   for name in ("alpha", "beta")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        self.assertEqual(len(results), 2)
        winners = [item for item in results if item["ok"]]
        losers = [item for item in results if not item["ok"]]
        self.assertEqual(len(winners), 1, results)
        self.assertEqual(len(losers), 1, results)
        self.assertEqual(winners[0]["epoch"], 1)
        self.assertIn(losers[0]["reason"],
                      ("appointment_already_redeemed", "stale_epoch"))
        self.assertEqual(
            custody_epoch(self.binding_store(), "astrid-dev::orchestrator::timeline-fit"), 1)

    def binding_store(self):
        from otto.hosts.base import BindingStore
        return BindingStore(self.state / "custody")

    def test_claim_command_is_self_contained_without_a_credential(self):
        appointment_id = self.launch()["appointment"]["appointment_id"]
        line = claim_command(AppointmentStore(self.state).get(appointment_id),
                             state_dir=self.state, default_state_dir_path=self.state)
        self.assertEqual(line, f"otto claim --appointment {appointment_id}")
        self.assertNotIn("token", line.lower())


# --------------------------------------------------------------------------- #
# the store itself
# --------------------------------------------------------------------------- #
class AppointmentStoreTests(LaunchCase):
    def test_a_store_round_trips_every_recorded_field(self):
        appointment = Appointment(
            appointment_id="apt-1", workspace="ws", workspace_root="/w", role="lead",
            target="rel", expected_epoch=3, expires_at="2030-01-01T00:00:00Z",
            created_at="2026-01-01T00:00:00Z", authorized_claimant="pinned",
            redeemed_at="2026-01-02T00:00:00Z", redeemed_by="pinned", state="redeemed",
            claim_receipt_id="claim-1", backend="local", model="m", brief_sha256="sha",
            release="rel", lane="lane")
        store = AppointmentStore(self.state)
        store.put(appointment)
        self.assertEqual(store.get("apt-1"), appointment)
        self.assertEqual(store.all(), [appointment])

    def test_an_absent_store_is_empty_not_an_error(self):
        store = AppointmentStore(self.root / "fresh")
        self.assertEqual(store.all(), [])
        self.assertIsNone(store.get("apt-nope"))

    def test_the_document_is_refused_when_it_is_not_an_object(self):
        store = AppointmentStore(self.state)
        store.path.write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            store.all()

    def test_a_second_store_instance_sees_the_first_writers_state(self):
        store = AppointmentStore(self.state)
        store.put(Appointment("apt-1", "ws", "lead", "rel", 0, "2030-01-01T00:00:00Z",
                             "2026-01-01T00:00:00Z"))
        self.assertIsNotNone(AppointmentStore(self.state).get("apt-1"))


# --------------------------------------------------------------------------- #
# the zero-credential guard
# --------------------------------------------------------------------------- #
class CredentialGuardTests(unittest.TestCase):
    def test_common_credential_shapes_are_detected(self):
        for sample in ("ghp_" + "a" * 30,
                       "github_pat_" + "b" * 30,
                       "AKIA" + "C" * 16,
                       "sk-" + "d" * 30,
                       "xoxb-" + "1" * 12,
                       "-----BEGIN RSA PRIVATE KEY-----",
                       "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0." + "e" * 20):
            self.assertTrue(find_credentials(f"prefix {sample} suffix"), sample)

    def test_ordinary_prose_is_clean(self):
        self.assertEqual(find_credentials(
            "Step 1: otto claim --appointment apt-1234; schedule: operator-managed"), ())

    def test_the_refusal_never_echoes_the_secret(self):
        secret = "ghp_" + "f" * 30
        with self.assertRaises(CredentialLeakError) as caught:
            assert_no_credentials(f"token={secret}")
        self.assertNotIn(secret, str(caught.exception))


# --------------------------------------------------------------------------- #
# the CLI verbs
# --------------------------------------------------------------------------- #
class CliTests(LaunchCase):
    def test_the_launch_and_claim_verbs_are_registered(self):
        subcommands = next(action for action in cli._parser()._actions
                           if hasattr(action, "choices") and action.choices
                           and "launch" in action.choices)
        self.assertIn("launch", subcommands.choices)
        self.assertIn("claim", subcommands.choices)
        launch = subcommands.choices["launch"]
        self.assertEqual({action.dest for action in launch._actions
                          if action.required}, {"role", "target"})

    def test_a_cli_launch_then_claim_round_trip(self):
        self.write_profile()
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main([
                "--root", str(self.workspace), "launch", "--role", "orchestrator",
                "--target", "timeline-fit", "--release", "18",
                "--workspace-name", "astrid-dev", "--backend", "manual",
                "--profile", str(self.profile_path), "--state-dir", str(self.state),
                "--project", "timeline-fit", "--json"])
        self.assertEqual(code, 0, stderr.getvalue())
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["schema"], LAUNCH_SCHEMA_VERSION)
        # The copy-paste block went to stderr, so stdout stayed parseable.
        self.assertIn("Step 1 — claim this appointment", stderr.getvalue())

        appointment_id = payload["appointment"]["appointment_id"]
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(["claim", "--appointment", appointment_id,
                             "--claimant", "orchestrator-agent",
                             "--state-dir", str(self.state), "--json"])
        self.assertEqual(code, 0, stderr.getvalue())
        claimed = json.loads(stdout.getvalue())
        self.assertTrue(claimed["ok"])
        self.assertEqual(claimed["epoch"], 1)

    def test_the_human_launch_and_claim_output_is_the_rendered_summary(self):
        self.write_profile()
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main([
                "--root", str(self.workspace), "launch", "--role", "orchestrator",
                "--target", "timeline-fit", "--release", "18",
                "--workspace-name", "astrid-dev", "--backend", "manual",
                "--profile", str(self.profile_path), "--state-dir", str(self.state),
                "--project", "timeline-fit"])
        self.assertEqual(code, 0, stderr.getvalue())
        self.assertIn("appointment: apt-", stdout.getvalue())
        self.assertIn("slot: astrid-dev::orchestrator::timeline-fit at epoch 0",
                      stdout.getvalue())
        self.assertIn("schedule: operator-managed", stdout.getvalue())
        self.assertIn("next: otto claim --appointment apt-", stdout.getvalue())
        self.assertIn("backend: manual — printed", stdout.getvalue())

    def test_a_refused_cli_claim_exits_non_zero(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(["claim", "--appointment", "apt-nope", "--claimant", "x",
                             "--state-dir", str(self.state)])
        self.assertEqual(code, 1)
        self.assertIn("unknown_appointment", stderr.getvalue())

    def test_the_default_state_dir_lives_under_the_otto_home(self):
        self.assertEqual(default_state_dir(), self.root / "otto-home" / "launch")


# --------------------------------------------------------------------------- #
# no operator path is baked in, and the reference discovery is real
# --------------------------------------------------------------------------- #
class LaunchHygieneTests(LaunchCase):
    def test_reference_documents_are_only_paths_that_exist(self):
        releases = self.workspace / "releases" / "18"
        (releases / "briefs").mkdir(parents=True)
        (self.workspace / "releases" / "18.md").write_text("# 18\n", encoding="utf-8")
        (releases / "briefs" / "timeline-fit.md").write_text("# lane\n", encoding="utf-8")
        (self.workspace / "vision.md").write_text("# vision\n", encoding="utf-8")

        found = discover_reference_docs(self.workspace, release="18", lane="timeline-fit")
        self.assertEqual(found, ("releases/18.md", "releases/18/briefs/timeline-fit.md",
                                 "vision.md"))
        self.assertNotIn("README.md", found)

    def test_a_lane_less_lead_brief_renders_a_bare_reference_scope(self):
        payload = self.launch(role="lead", target="18", release="18")
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertIsNone(payload["lane"])
        self.assertIn("Documents (read from disk, no prose pasted here)", payload["launch_text"])

    def test_the_module_names_no_operator_path_or_workspace(self):
        source = Path(launch_mod.__file__).read_text(encoding="utf-8")
        for needle in ("/Users/", "~/Documents", "personal-relay", "astrid-dev",
                       "dispatch-1213", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            self.assertNotIn(needle, source, needle)

    def test_the_package_exports_every_launch_symbol_it_advertises(self):
        import otto.runtime as runtime
        for name in runtime.__all__:
            self.assertTrue(hasattr(runtime, name), name)


if __name__ == "__main__":
    unittest.main()
