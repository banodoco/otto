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
import re
import tempfile
import threading
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from otto import cli
from otto.runtime import launch as launch_mod
from otto.runtime.brief import classify_lane_run_mode
from otto.runtime.launch import (
    APPOINTMENT_SCHEMA_VERSION,
    LAUNCH_SCHEMA_VERSION,
    ROLE_APPOINTMENTS_JOIN,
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
    declared_roles,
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


class DryRunAppointmentTests(LaunchCase):
    """``--dry-run`` plans the delivery and mints no appointment.

    The appointment store is the one durable record a launch leaves behind, so a
    dry run that wrote it would hand the operator a claimable id for a job that
    never ran (RM#22). Live authority is never consulted either: the pinned
    executor host already skips it under ``request.dry_run``.
    """

    def test_dry_run_writes_no_appointment_into_an_empty_state_dir(self):
        self.write_profile()
        payload = self.launch(backend="local", dry_run=True)
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["delivery"]["status"], "dry-run")
        self.assertFalse((self.state / "appointments.json").exists())
        self.assertEqual(AppointmentStore(self.state).all(), [])

    def test_dry_run_leaves_preexisting_appointments_untouched(self):
        self.write_profile()
        self.launch(backend="manual")
        before = AppointmentStore(self.state).all()
        self.assertEqual(len(before), 1)
        payload = self.launch(backend="local", dry_run=True)
        self.assertEqual(payload["delivery"]["status"], "dry-run")
        self.assertEqual(AppointmentStore(self.state).all(), before)

    def test_a_real_launch_still_persists_its_appointment(self):
        self.write_profile(local_command=f'["tee", "{self.tee}"]')
        payload = self.launch(backend="local")
        self.assertEqual(payload["delivery"]["status"], "delivered")
        stored = AppointmentStore(self.state).get(payload["appointment"]["appointment_id"])
        self.assertIsNotNone(stored)
        self.assertEqual(stored.appointment_id, payload["appointment"]["appointment_id"])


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

    def test_the_receipt_is_a_board_ready_redemption_record(self):
        result = self.claim(self.launch()["appointment"]["appointment_id"])
        receipt = result["receipt_markdown"]
        lines = receipt.splitlines()

        # The machine-readable marker is the first line and the only contract
        # a board parser needs to find this redemption.
        self.assertEqual(lines[0], f"<!-- otto:claim:{result['appointment_id']} -->")
        self.assertTrue(receipt.endswith("\n") and not receipt.endswith("\n\n"))

        # No standalone CLAIM survives — not as bold prose, not as a bare line.
        self.assertEqual(
            [line for line in lines if re.match(r"^\s*(?:\*\*)?CLAIM\b", line)], [])

        # Every line below the marker is a `- key: value` record line, and the
        # record still parses back to the appointment facts.
        record: dict[str, str] = {}
        for line in lines[1:]:
            self.assertTrue(line.startswith("- "), f"unstructured line: {line!r}")
            key, sep, value = line[2:].partition(":")
            self.assertTrue(sep, f"record line has no key: {line!r}")
            record[key.strip()] = value.strip().strip("`")
        self.assertEqual(record["role"], "orchestrator")
        self.assertEqual(record["workspace"], "astrid-dev")
        self.assertEqual(record["target"], "timeline-fit")
        self.assertEqual(record["appointment"], result["appointment_id"])
        self.assertEqual(record["claimant"], "orchestrator-agent")
        self.assertEqual(record["state"], "redeemed")
        self.assertEqual(record["receipt"], result["receipt_id"])
        self.assertIn("- epoch: `1` (was `0`)", receipt)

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
        task = next(action for action in launch._actions if action.dest == "task")
        self.assertEqual(task.option_strings, ["--task"])
        self.assertIsNone(task.default)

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
# the declared role — `otto launch --role` validates against the workspace
# --------------------------------------------------------------------------- #
#: A workspace that declares its own role from its own ``otto.toml`` (URS-D2).
CUSTOM_ROLE_WORKSPACE = '''version = 1

[workspace]
name = "fixture"
skill_namespace = "fixture-"

[role.curator]
lines = []

[role.curator.check_ins.pulse]
workstream = "check-in"
message = "check-ins/curator-pulse.md"
cron = "5 * * * *"

[bindings.catalogue]
role = "curator"
'''


class DeclaredRoleTests(LaunchCase):
    """URS-1/URS-D2: a launch names a declared role, or is refused by name.

    The shipped ladder is the vocabulary of a workspace that declares no role of
    its own; a workspace that declares one (``[role.curator]``) may launch it, and
    a role nobody declares is refused with its file and field rather than rendered
    as the **default** role's brief. A declared role is resolved through the
    workspace's own role capability, which ``role-appointments`` owns: the launch
    reports exactly that one join ``waiting`` and claims nothing more.
    """

    def declare(self):
        (self.workspace / "otto.toml").write_text(CUSTOM_ROLE_WORKSPACE, encoding="utf-8")
        return self.workspace / "otto.toml"

    def test_the_shipped_ladder_is_the_vocabulary_of_a_workspace_that_declares_none(self):
        self.assertIn("orchestrator", declared_roles(self.workspace))
        self.assertNotIn("curator", declared_roles(self.workspace))

    def test_a_declared_role_joins_the_vocabulary(self):
        self.declare()
        self.assertIn("curator", declared_roles(self.workspace))

    def test_an_undeclared_role_is_refused_naming_its_file_and_field(self):
        payload = self.launch(role="nosuchrole", target="catalogue")
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["reasons"][0].split(":")[0], "otto.toml")
        self.assertIn("role 'nosuchrole' is not declared", payload["reasons"][0])
        self.assertIn("[role.nosuchrole]", payload["reasons"][0])
        # Nothing was minted, and no other role's instructions were rendered.
        self.assertIsNone(payload["appointment"])
        self.assertIsNone(payload["launch_text"])

    def test_the_cli_refuses_an_undeclared_role_with_the_same_message(self):
        self.declare()
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(["--root", str(self.workspace), "launch",
                             "--role", "nosuchrole", "--target", "catalogue",
                             "--backend", "manual", "--state-dir", str(self.state)])
        self.assertEqual(code, 1)
        self.assertIn("otto.toml", stderr.getvalue())
        self.assertIn("role 'nosuchrole' is not declared", stderr.getvalue())

    def test_a_declared_role_launches_with_its_own_brief(self):
        self.declare()
        self.write_profile()
        payload = self.launch(role="curator", target="catalogue")

        self.assertTrue(payload["ok"], payload["reasons"])
        # A real role: the workspace's own declaration, never the default role's
        # instructions.
        self.assertIn("Role `curator`", payload["launch_text"])
        self.assertIn("| `pulse` | `catalogue` | `check-in` | `check-ins/curator-pulse.md` "
                      "| `cron 5 * * * *` | yes |", payload["launch_text"])
        from otto.runtime.context import fallback_role_prose

        borrowed = fallback_role_prose("curator").strip()
        self.assertTrue(borrowed, "the ladder must otherwise substitute its default prose")
        self.assertNotIn(borrowed, payload["launch_text"])
        # ...and a real launch path: an appointment, a claim command, a delivery.
        self.assertTrue(payload["appointment"]["appointment_id"].startswith("apt-"))
        self.assertIn(f"otto claim --appointment {payload['appointment']['appointment_id']}",
                      payload["launch_text"])
        self.assertEqual(payload["delivery"]["backend"], "manual")
        self.assertEqual(payload["delivery"]["status"], "printed")

    def test_a_declared_role_reports_only_the_role_appointments_join_waiting(self):
        self.declare()
        self.write_profile()
        payload = self.launch(role="curator", target="catalogue")

        self.assertEqual(sorted(payload["joins"]), [ROLE_APPOINTMENTS_JOIN])
        self.assertEqual(payload["joins"][ROLE_APPOINTMENTS_JOIN]["state"], "waiting")
        self.assertIn("role-appointments", payload["joins"][ROLE_APPOINTMENTS_JOIN]["reason"])
        self.assertIn("has not landed", payload["joins"][ROLE_APPOINTMENTS_JOIN]["reason"])

    def test_a_shipped_ladder_role_reports_nothing_waiting(self):
        self.write_profile()
        payload = self.launch()
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertEqual(payload["joins"], {})


# --------------------------------------------------------------------------- #
# card scope — `--task` names the one card a worker/reviewer launch works
# --------------------------------------------------------------------------- #
class CardScopeLaunchTests(LaunchCase):
    """A card-scoped role renders the named card, and refuses a guessed scope.

    ``--task`` is the one card the role works and its single project is named by
    ``--project``. An incomplete or ambiguous card scope refuses rather than
    silently rendering the wrong scope, and a bare (no-project) launch by a
    card-scoped role keeps the reference-scope behaviour it has always had.
    """

    #: The canonical card table, as `dev/projects/<project>/tasks.md` ships it.
    CARD_TABLE = ("| Task | Route | Depends on | Scope | Proof | Progress |\n"
                  "| --- | --- | --- | --- | --- | --- |\n"
                  "| {card} | N | — | alpha | focused | [ ] |\n")

    def write_card(self, project="timeline-fit", card="TF-1", *, under="dev"):
        """Write one project's card table under ``<workspace>/<under>/projects``."""
        directory = self.workspace / under / "projects" / project
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "tasks.md").write_text(self.CARD_TABLE.format(card=card),
                                            encoding="utf-8")
        return project, card

    def test_a_worker_launch_renders_exactly_the_named_card(self):
        project, card = self.write_card()

        payload = self.launch(role="worker", target="banodoco/otto#175",
                              projects=[project], task=card)

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertIn(f"- **Card:** `{card}`", payload["launch_text"])
        self.assertIn(f"dev/projects/{project}/tasks.md", payload["launch_text"])
        self.assertNotIn("(no lane and no project/task given)", payload["launch_text"])

    def test_a_reviewer_launch_renders_the_card_from_the_projects_layout(self):
        project, card = self.write_card(under="")

        payload = self.launch(role="reviewer", target="banodoco/otto#175",
                              projects=[project], task=card)

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertIn(f"- **Card:** `{card}`", payload["launch_text"])
        self.assertIn(f"projects/{project}/tasks.md", payload["launch_text"])

    def test_the_cli_launch_takes_project_and_task_and_renders_the_card(self):
        project, card = self.write_card()
        self.write_profile()
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main([
                "--root", str(self.workspace), "launch", "--role", "reviewer",
                "--target", "banodoco/otto#175", "--project", project, "--task", card,
                "--workspace-name", "astrid-dev", "--backend", "manual",
                "--profile", str(self.profile_path), "--state-dir", str(self.state),
                "--json"])
        self.assertEqual(code, 0, stderr.getvalue())
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertIn(f"- **Card:** `{card}`", payload["launch_text"])

    def test_a_card_scoped_role_naming_a_project_without_a_task_refuses(self):
        self.write_card()

        payload = self.launch(role="worker", target="banodoco/otto#175",
                              projects=["timeline-fit"])

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertIsNone(payload["appointment"])
        self.assertIn("--task", payload["reasons"][0])

    def test_a_card_scope_naming_several_projects_refuses(self):
        payload = self.launch(role="worker", target="banodoco/otto#175",
                              projects=["timeline-fit", "loop"], task="TF-1")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertIn("ambiguous", payload["reasons"][0])

    def test_a_card_scope_naming_no_project_refuses(self):
        payload = self.launch(role="reviewer", target="banodoco/otto#175",
                              projects=[], task="TF-1")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertIn("exactly one --project", payload["reasons"][0])

    def test_a_card_that_is_not_in_the_project_refuses(self):
        self.write_card()

        payload = self.launch(role="worker", target="banodoco/otto#175",
                              projects=["timeline-fit"], task="ghost")

        self.assertFalse(payload["ok"])
        self.assertTrue(payload["refused"])
        self.assertIn("not found in tasks.md", payload["reasons"][0])

    def test_a_bare_card_scoped_launch_still_renders_a_reference_scope(self):
        payload = self.launch(role="worker", target="banodoco/otto#175", projects=[])

        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertIn("Documents (read from disk", payload["launch_text"])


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



# --------------------------------------------------------------------------- #
# the Lead Launch Rubric — all six items, from the records
# --------------------------------------------------------------------------- #
REPO_ROOT = Path(__file__).resolve().parents[1]

RELEASE_PAGE = """# Release — Fixture

**Status:** active

**Release:** fixture

**Owner:** the owner

## Lanes

| Lane | Projects, in order | Brief | Board | Orchestrator |
| --- | --- | --- | --- | --- |
| alpha | the alpha project | [briefs/alpha.md](fixture/briefs/alpha.md) | [#1](https://example.invalid/1) | `alpha-orchestrator` with `alpha-dispatcher` |
| beta | the beta project | [briefs/beta.md](fixture/briefs/beta.md) | [#2](https://example.invalid/2) | `beta-orchestrator`, a local OMP session |
| Lead | — | this page | [#9](https://example.invalid/9) | `fixture-lead` |

## Cut line

- **Never slips:** the fixture contract.
- **Slips first:** the fixture polish.
- The Lead reorders work within scope.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:alpha | delivery |
| has-lane | lane:beta | delivery |
| has-lane | lane:gamma | delivery |
"""

LANE_ALPHA = """# Lane brief — Alpha

**Lane:** alpha

**Status:** active

**Orchestrator:** `alpha-orchestrator` on [#1](https://example.invalid/1).

**Dispatcher:** `alpha-dispatcher` operates the alpha board; the dispatcher
alone launches workers.
"""

LANE_BETA = """# Lane brief — Beta

**Lane:** beta

**Status:** active

**Orchestrator:** `beta-orchestrator`, the owner-started local OMP session.
"""


class LeadLaunchRubricTests(LaunchCase):
    """Every Lead launch states all six Lead Launch Rubric items."""

    def write_release_fixture(self):
        """A release page with a programmatic lane, a direct lane, a frozen lane."""
        releases = self.workspace / "releases"
        briefs = releases / "fixture" / "briefs"
        briefs.mkdir(parents=True)
        (releases / "fixture.md").write_text(RELEASE_PAGE, encoding="utf-8")
        (briefs / "alpha.md").write_text(LANE_ALPHA, encoding="utf-8")
        (briefs / "beta.md").write_text(LANE_BETA, encoding="utf-8")
        return self.write_profile()

    def launch_lead(self, **overrides):
        kwargs = dict(role="lead", target="fixture", release="fixture",
                      projects=[], owner_holds=["owner hold: no migration"],
                      stream=io.StringIO())
        kwargs.update(overrides)
        return self.launch(**kwargs)

    def test_a_rubric_launch_states_the_recommended_machine_class(self):
        self.write_release_fixture()
        payload = self.launch_lead()
        self.assertTrue(payload["ok"], payload["reasons"])
        text = payload["launch_text"]
        self.assertIn("Machine:     small — `t3.small`", text)
        self.assertIn("$0.50/day running 24/7", text)
        self.assertIn("$0 stopped", text)
        self.assertIn("~16s wake", text)
        self.assertEqual(payload["lead_rubric"]["machine_class"], "small")
        self.assertEqual(payload["lead_rubric"]["machine_type"], "t3.small")

    def test_a_rubric_launch_names_the_canonical_overall_brief_path(self):
        self.write_release_fixture()
        payload = self.launch_lead()
        text = payload["launch_text"]
        self.assertIn("Brief:       releases/fixture.md", text)
        self.assertIn("**(e) Overall brief:** `releases/fixture.md`", text)
        self.assertEqual(payload["lead_rubric"]["brief_path"], "releases/fixture.md")

    def test_a_rubric_launch_lists_every_lane_with_how_it_runs(self):
        self.write_release_fixture()
        payload = self.launch_lead()
        text = payload["launch_text"]
        # The release page's own lanes, in its order, with their real modes.
        self.assertIn("`alpha`", text)
        self.assertIn("`beta`", text)
        self.assertIn("`gamma`", text)
        self.assertNotIn("| `Lead` |", text)
        modes = {lane["lane"]: lane["run_mode"] for lane in payload["lead_rubric"]["lanes"]}
        self.assertEqual(modes, {"alpha": "programmatic-dispatcher",
                                 "beta": "direct-worktree",
                                 "gamma": "frozen/read-only"})
        self.assertIn("| `alpha` | the alpha project | `programmatic-dispatcher` | "
                      "`releases/fixture/briefs/alpha.md` |", text)
        self.assertIn("| `beta` | the beta project | `direct-worktree` |", text)
        self.assertIn("| `gamma` | — | `frozen/read-only` |", text)

    def test_a_rubric_launch_keeps_the_four_bias_to_action_questions(self):
        self.write_release_fixture()
        payload = self.launch_lead()
        text = payload["launch_text"]
        self.assertIn("**(c) Check-in policy:**", text)
        self.assertIn("Check-in — role `leader`, cadence `3h`", text)
        for fragment in ("What concrete progress shipped in the last 3h?",
                         "What are the current blockers or slowdowns?",
                         "What could be done to move faster or unblock them?",
                         "Why aren't we doing that right now?"):
            self.assertIn(fragment, text)

    def test_a_rubric_launch_lists_the_special_holds_and_conditions(self):
        self.write_release_fixture()
        payload = self.launch_lead()
        text = payload["launch_text"]
        self.assertIn("**(d) Special holds and conditions:**", text)
        self.assertIn("owner hold: no migration", text)
        self.assertIn("release status: active", text)
        self.assertIn("the fixture contract.", text)
        self.assertIn("the fixture polish.", text)
        self.assertIn("release status: active", payload["lead_rubric"]["conditions"][0])

    def test_a_rubric_launch_prints_the_durable_schedule_and_no_in_session_schedule(self):
        self.write_release_fixture()
        payload = self.launch_lead()
        text = payload["launch_text"]
        self.assertIn("**(f) Durable check-in:**", text)
        self.assertIn(
            "relay-cli schedule add --name astrid-dev-fixture-lead-3h --type interval "
            "--schedule 3h --action shell", text)
        self.assertIn("--workspace astrid-dev --hours 3 --sync", text)
        self.assertIn("--no-session --no-extensions", text)
        self.assertIn("do NOT support the in-session `/schedule`", text)
        self.assertIn("MUST live on the central scheduler", text)
        self.assertEqual(payload["lead_rubric"]["schedule_name"],
                         "astrid-dev-fixture-lead-3h")


    def test_a_lead_launch_defaults_the_machine_to_the_recommended_class(self):
        self.write_release_fixture()
        planned = self.launch_lead(backend="aws", dry_run=True, fallback="deny")
        self.assertTrue(planned["ok"], planned["reasons"])
        self.assertIn("size small → t3.small", planned["delivery"]["detail"])
        pinned = self.launch_lead(backend="aws", dry_run=True, fallback="deny",
                                  size="compute")
        self.assertIn("size compute → t3.2xlarge", pinned["delivery"]["detail"])
        # A non-lead launch is unchanged: no size is imposed on it.
        other = self.launch(role="orchestrator", target="fixture", release="fixture",
                            backend="aws", dry_run=True, fallback="deny")
        self.assertIn("size default →", other["delivery"]["detail"])

    def test_a_non_lead_launch_carries_no_rubric(self):
        self.write_release_fixture()
        payload = self.launch(role="orchestrator", target="fixture", release="fixture")
        self.assertTrue(payload["ok"], payload["reasons"])
        self.assertIsNone(payload["lead_rubric"])
        self.assertNotIn("Lead Launch Rubric", payload["launch_text"])
        self.assertNotIn("Machine:     small", payload["launch_text"])

    def test_lane_run_mode_classification_reads_the_brief_then_the_table(self):
        self.assertEqual(
            classify_lane_run_mode(brief_text=LANE_ALPHA,
                                   orchestrator_cell="`alpha-orchestrator`"),
            "programmatic-dispatcher")
        self.assertEqual(
            classify_lane_run_mode(brief_text=LANE_BETA,
                                   orchestrator_cell="`beta-orchestrator`"),
            "direct-worktree")
        self.assertEqual(classify_lane_run_mode(brief_text=None, orchestrator_cell=None),
                         "frozen/read-only")
        self.assertEqual(
            classify_lane_run_mode(brief_text="**Status:** frozen\n", orchestrator_cell=None),
            "frozen/read-only")
        self.assertEqual(classify_lane_run_mode(brief_text=None, orchestrator_cell="—"),
                         "frozen/read-only")
        self.assertEqual(
            classify_lane_run_mode(brief_text=None, orchestrator_cell="`x` with `d-dispatcher`"),
            "programmatic-dispatcher")

    def test_the_real_organisations_release_resolves_all_six_rubric_items(self):
        from tests.dev_candidate import candidate_dev

        release_page = (REPO_ROOT / "dev" / "releases" / "organisations.md")
        self.assertTrue(release_page.is_file(), release_page)
        root = candidate_dev(self)
        self.assertEqual((root / "releases/organisations.md").read_bytes(),
                         release_page.read_bytes())
        self.write_profile()
        payload = launch_role(
            role="lead", target="organisations", release="organisations",
            workspace=root, workspace_name="otto", backend="manual",
            profile_path=self.profile_path, state_dir=self.state,
            owner_holds=["owner hold: no migration"], stream=io.StringIO())
        self.assertTrue(payload["ok"], payload["reasons"])
        rubric = payload["lead_rubric"]
        text = payload["launch_text"]
        self.assertEqual(rubric["brief_path"], "releases/organisations.md")
        self.assertEqual(rubric["machine_type"], "t3.small")
        self.assertEqual({lane["lane"] for lane in rubric["lanes"]},
                         {"templates", "workspace-practices", "multi-repo-delivery",
                          "runtime-and-allocation", "wr-pilot"})
        self.assertEqual(
            {lane["lane"]: lane["run_mode"] for lane in rubric["lanes"]},
            {"templates": "programmatic-dispatcher",
             "workspace-practices": "programmatic-dispatcher",
             "multi-repo-delivery": "frozen/read-only",
             "runtime-and-allocation": "programmatic-dispatcher",
             "wr-pilot": "programmatic-dispatcher"})
        self.assertIn("`releases/organisations/briefs/templates.md`", text)
        # Dispatch mode describes future routing. Check the start decision and pending state on this lane.
        practices, = (line for line in text.splitlines()
                      if line.startswith("| `workspace-practices` |"))
        self.assertIn("queued, start authorised", practices)
        self.assertIn("`releases/organisations/briefs/workspace-practices.md`", practices)
        self.assertIn("declared; not started yet", practices)
        self.assertIn("owner hold: no migration", text)
        self.assertIn("the template model, inheritance and upgrade", text)
        self.assertIn("otto-organisations-lead-3h", text)
        self.assertIn("do NOT support the in-session `/schedule`", text)
        self.assertEqual(payload["credentials_found"], 0)



if __name__ == "__main__":
    unittest.main()
