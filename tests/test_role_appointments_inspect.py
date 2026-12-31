"""AP-2 -- the read-only appointment projection.

Proved on the behaviour the card names, not on a happy path:

* **One payload, every identity separated.**  A row carries the assignment and
  its revision, the appointment, the custody generation, the native session, the
  host and the attempt -- as distinct facts, so a reader cannot confuse "a
  receipt exists" with "this holder may act".
* **Before a role exists.**  A declared but unbound role renders its blocker, the
  project owner, the pending PR and the run state beside a **null** appointment --
  never an empty holder.
* **Opaque references only.**  A credential-shaped string anywhere in the state
  directory or the record never reaches the output, and a machine is named by a
  digest rather than by its provider identity.
* **Zero writes.**  A read leaves the state directory byte- and mtime-identical,
  and reading a directory that does not exist does not create one.
* **Zero provider calls offline.**  The read path is proved against a counting
  transport, a patched adapter and a socket that refuses to open; an unavailable
  or incomplete source renders ``unknown``.
* **The live half is an injected seam.**  RT-2's paginated inventory is exercised
  only over a fake transport: a complete walk reconciles both ways, and an
  incomplete page -- or one that moved under the walk -- is ``unknown``.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from otto.cli import appointments as appointments_cli
from otto.runtime import appointments
from otto.runtime.launch import claim_role, launch_role

#: A record with every line the projection reads, so the join is proved.
RECORD = """# Demo role

**Project:** Demo role
**Status:** active
**Owner:** the-owner
**Pending PR:** banodoco/otto#1234
**Revision:** 3
**Session:** active
**Attempt:** 1
**Lease:** held
**First status:** posted
**First status at:** 2026-12-31T09:00:00Z
**First status reference:** banodoco/otto#175
**Board:** banodoco/otto#175
**Board delivery:** confirmed
**Cleanup:** none
"""

PROFILE = """schema = "otto-host-profile/1"
default_backend = "manual"
fallback = "allow"
"""

#: A GitHub-token-shaped string: one of the shapes the launcher refuses.
PLANTED = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"

STAMP = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$"

SLOT = "demo-ws::manager::demo-role"


class Fixed:
    """An injected observation source: the only seam host facts arrive through."""

    def __init__(self, **facts):
        self.facts = facts

    def observe(self, references):
        return dict(self.facts)


class CountingTransport:
    """A provider transport that records every call it is asked to make."""

    def __init__(self, pages=None):
        self.calls: list[str | None] = []
        self.pages = pages or {}

    def fetch_page(self, cursor):
        self.calls.append(cursor)
        return self.pages.get(cursor, {"machines": [], "next": None, "complete": True})


def snapshot(root: Path) -> dict[str, tuple[int, str]]:
    """Every path under ``root`` with its mtime and content digest."""
    if not root.exists():
        return {}
    state = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            state[str(path.relative_to(root))] = (
                path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            state[str(path.relative_to(root))] = (path.stat().st_mtime_ns, "dir")
    return state


class Fixture(unittest.TestCase):
    """A throwaway workspace, state directory and host profile."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.workspace = self.root / "workspace"
        self.write_record(RECORD)
        self.state = self.root / "state"
        self.profile = self.root / "host-profile.toml"
        self.profile.write_text(PROFILE, encoding="utf-8")
        self._env = unittest.mock.patch.dict(
            os.environ, {"OTTO_HOME": str(self.root / "otto-home")}, clear=False)
        self._env.start()
        self.addCleanup(self._env.stop)

    def write_record(self, text, name="demo-role"):
        directory = self.workspace / "dev" / "projects" / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "plan.md").write_text(text, encoding="utf-8")

    def launch(self, **overrides):
        kwargs = dict(role="manager", target="demo-role", workspace=self.workspace,
                      workspace_name="demo-ws", backend="manual", state_dir=self.state,
                      profile_path=self.profile, stream=io.StringIO())
        kwargs.update(overrides)
        payload = launch_role(**kwargs)
        self.assertTrue(payload["ok"], payload.get("reasons"))
        return payload["appointment"]["appointment_id"]

    def claim(self, appointment_id, claimant="manager-agent"):
        payload = claim_role(appointment_id=appointment_id, claimant=claimant,
                             state_dir=self.state)
        self.assertTrue(payload["ok"], payload)
        return payload

    def list(self, **overrides):
        kwargs = dict(state_dir=self.state, workspace=self.workspace,
                      workspace_name="demo-ws")
        kwargs.update(overrides)
        return appointments.list_appointments(**kwargs)

    def inspect(self, reference, **overrides):
        kwargs = dict(state_dir=self.state, workspace=self.workspace,
                      workspace_name="demo-ws")
        kwargs.update(overrides)
        return appointments.inspect_appointment(reference, **kwargs)

    def args(self, **overrides):
        values = dict(appointments_command="list", appointment=None, state_dir=self.state,
                      workspace=self.workspace, workspace_name="demo-ws", project=(),
                      json=False, live=False)
        values.update(overrides)
        return argparse.Namespace(**values)

    def run_cli(self, args=None, **overrides):
        """One CLI call, returning ``(status, output)``."""
        written: list[str] = []
        status = appointments_cli.run(args or self.args(**overrides),
                                      out=lambda text, end="": written.append(text),
                                      projection=appointments)
        return status, "".join(written)


# --------------------------------------------------------------------------- #
# one payload, every identity separated
# --------------------------------------------------------------------------- #
class ProjectionShapeTests(Fixture):
    def test_a_redeemed_appointment_carries_every_field_the_card_names(self):
        appointment_id = self.launch()
        self.claim(appointment_id)

        payload = self.inspect(appointment_id)
        row = payload["row"]

        self.assertEqual(set(row), set(appointments.ROW_FIELDS))
        self.assertRegex(payload["generated_at"], STAMP)
        self.assertEqual(row["appointment_id"], appointment_id)
        self.assertEqual(row["operation_id"], appointment_id)
        self.assertEqual(set(row["appointment"]), set(appointments.APPOINTMENT_FIELDS))
        self.assertRegex(row["appointment"]["created_at"], STAMP)
        self.assertRegex(row["appointment"]["expires_at"], STAMP)
        # assignment, custody generation, native session, host and attempt: five
        # identities, five fields.
        self.assertEqual(row["assignment"], {"workspace": "demo-ws", "role": "manager",
                                            "scope": "demo-role", "scope_kind": None,
                                            "revision": "3",
                                            "binding": None})
        self.assertEqual(row["custody"]["generation"], 1)
        # A restricted identifier: the holder is referenced, never copied (RS1.6).
        self.assertEqual(row["custody"]["claimant"],
                         appointments.opaque_reference("claimant", "manager-agent"))
        self.assertTrue(row["custody"]["receipt"])
        self.assertEqual(row["session"], {"state": "active", "reference": None, "reason": None})
        self.assertEqual(row["attempt"], {"state": "1", "reference": None, "reason": None})
        # Offline the host is unknown -- not absent, and never a guess.
        self.assertEqual(row["host"]["state"], appointments.UNKNOWN)
        self.assertIsNone(row["host"]["reference"])
        # The record-declared facts travel through the same projection.
        self.assertEqual(row["first_status"]["state"], "posted")
        self.assertEqual(row["first_status"]["at"], "2026-12-31T09:00:00Z")
        self.assertEqual(row["first_status"]["reference"], "banodoco/otto#175")
        self.assertEqual(row["board"], {"state": "confirmed", "reference": "banodoco/otto#175",
                                        "reason": None})
        self.assertEqual(row["lease"]["state"], "held")
        self.assertEqual(row["next_wake"]["state"], appointments.ABSENT)
        self.assertEqual(row["cleanup"]["state"], "none")
        self.assertEqual(row["project"], {"owner": "the-owner",
                                          "pending_pr": "banodoco/otto#1234",
                                          "run_state": "active"})
        self.assertTrue(row["permission"]["allowed"])
        self.assertEqual(row["reason"], "holding")
        self.assertIsNone(row["blocker"])
        self.assertEqual(row["next_action"], "continue the assignment")

    def test_a_scheduled_wake_and_a_cleanup_pending_host_are_reported(self):
        self.write_record(RECORD + "\n**Wake:** 2026-12-31T12:00:00Z\n")
        appointment_id = self.launch()
        self.claim(appointment_id)
        machine = {"machine": "i-0d1e2f3a4b5c6d7e8", "state": "running", "workspace": "demo-ws",
                   "role": "manager", "target": "demo-role", "job": "complete"}

        payload = self.inspect(appointment_id, observations=Fixed(
            state="known", pages=1, reason=None, machines=[machine]))
        row = payload["row"]

        self.assertEqual(row["next_wake"], {"state": "scheduled", "at": "2026-12-31T12:00:00Z",
                                           "reference": "2026-12-31T12:00:00Z", "reason": None})
        self.assertEqual(row["host"]["state"], "running")
        self.assertEqual(row["cleanup"], {"state": "pending",
                                          "reason": "the job is complete and the host is "
                                                    "still running",
                                          "next_action": "read the host back and dispose of it "
                                                         "(AP-6) after confirming its policy"})
        self.assertEqual(row["reason"], "cleanup-pending")
        self.assertIn("dispose", row["next_action"])
        # The machine is named opaquely: its provider identity never appears.
        self.assertNotIn("i-0d1e2f3a4b5c6d7e8", appointments.appointments_json(payload))

    def test_before_a_role_exists_the_row_names_the_owner_and_a_null_appointment(self):
        payload = self.list(declared=["manager@project:demo-role"])

        self.assertEqual(payload["count"], 1)
        row = payload["appointments"][0]
        self.assertIsNone(row["appointment"])
        self.assertIsNone(row["appointment_id"])
        self.assertIsNone(row["custody"])
        self.assertEqual(row["slot"], SLOT)
        self.assertEqual(row["project"], {"owner": "the-owner",
                                          "pending_pr": "banodoco/otto#1234",
                                          "run_state": "active"})
        self.assertEqual(row["reason"], "declared-unbound")
        self.assertIn("no appointment exists", row["blocker"])
        self.assertFalse(row["permission"]["allowed"])
        self.assertEqual(row["permission"]["reason"], "no_appointment")
        self.assertIn("bind the declared role", row["next_action"])

    def test_a_pending_appointment_is_not_yet_permission_to_act(self):
        appointment_id = self.launch()

        row = self.inspect(appointment_id)["row"]

        self.assertEqual(row["appointment"]["state"], "pending")
        self.assertIsNone(row["custody"])
        self.assertFalse(row["permission"]["allowed"])
        self.assertEqual(row["permission"]["reason"], "unredeemed")
        self.assertEqual(row["permission"]["next_action"],
                         f"otto claim --appointment {appointment_id}")

    def test_a_superseded_holder_loses_the_permission_to_act(self):
        first = self.launch()
        self.claim(first)
        second = self.launch()
        self.claim(second, claimant="successor")

        self.assertFalse(self.inspect(first)["row"]["permission"]["allowed"])
        self.assertEqual(self.inspect(first)["row"]["permission"]["reason"], "superseded")
        successor = self.inspect(second)["row"]
        self.assertTrue(successor["permission"]["allowed"])
        self.assertEqual(successor["custody"]["generation"], 2)
        self.assertEqual(successor["custody"]["claimant"],
                         appointments.opaque_reference("claimant", "successor"))

    def test_inspecting_a_slot_returns_the_holder_and_names_its_siblings(self):
        holder = self.launch()
        self.claim(holder)
        pending = self.launch()

        payload = self.inspect(SLOT)

        self.assertEqual(payload["row"]["appointment_id"], holder)
        self.assertEqual(payload["siblings"], [pending])
        self.assertEqual([item["generation"] for item in payload["history"]], [1])
        self.assertEqual(payload["history"][0]["claimant"],
                         appointments.opaque_reference("claimant", "manager-agent"))

    def test_list_counts_the_rows_and_the_permitted_holders(self):
        self.claim(self.launch())
        self.launch()

        payload = self.list()

        self.assertEqual(payload["schema"], appointments.SCHEMA)
        self.assertEqual(payload["version"], appointments.VERSION)
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["held"], 1)
        self.assertEqual(payload["sources"]["appointments"], "present")
        self.assertEqual(payload["sources"]["custody"], "present")
        self.assertEqual(payload["machines"], [])
        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)

    def test_an_empty_state_directory_is_an_empty_projection(self):
        payload = self.list()

        self.assertEqual(payload["count"], 0)
        self.assertEqual(payload["reason"], "no_appointments")
        self.assertEqual(payload["sources"]["appointments"], appointments.ABSENT)
        self.assertIn("launch a role", payload["next_action"])

    def test_one_projection_renders_list_inspect_and_json(self):
        appointment_id = self.launch()
        self.claim(appointment_id)

        listing = self.list()
        inspected = self.inspect(appointment_id)
        document = appointments.appointments_json(listing)

        self.assertEqual(json.loads(document), listing)
        self.assertTrue(document.endswith("\n"))
        text = appointments.render_list(listing)
        self.assertIn(SLOT, text)
        self.assertIn("permission: yes (ok)", text)
        self.assertIn("next wake: absent", text)
        self.assertIn("host: unknown", text)
        single = appointments.render_inspect(inspected)
        self.assertIn(f"appointment: {appointment_id}", single)
        self.assertIn("history: generation 1 claimant-", single)


# --------------------------------------------------------------------------- #
# opaque references and redaction
# --------------------------------------------------------------------------- #
class RedactionTests(Fixture):
    def write_secret_into_the_state_dir(self, appointment_id):
        """Put the credential shape inside both authority documents on disk."""
        path = self.state / "appointments.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["appointments"][appointment_id]["authorized_claimant"] = PLANTED
        path.write_text(json.dumps(document), encoding="utf-8")
        custody_path = self.state / "custody" / "hosts.json"
        custody = json.loads(custody_path.read_text(encoding="utf-8"))
        custody["launch_custody"][SLOT]["holder"]["claimant"] = PLANTED
        custody_path.write_text(json.dumps(custody), encoding="utf-8")

    def test_a_credential_in_the_state_dir_never_appears_in_the_output(self):
        appointment_id = self.launch()
        self.claim(appointment_id)
        self.write_secret_into_the_state_dir(appointment_id)

        listing = self.list()
        inspected = self.inspect(appointment_id)
        rendered = "".join((appointments.appointments_json(listing),
                            appointments.appointments_json(inspected),
                            appointments.render_list(listing),
                            appointments.render_inspect(inspected)))

        self.assertIn(PLANTED, (self.state / "appointments.json").read_text(encoding="utf-8"))
        self.assertIn(PLANTED, (self.state / "custody" / "hosts.json").read_text(encoding="utf-8"))
        self.assertNotIn(PLANTED, rendered)
        # The restricted fields publish an opaque reference, never the value.
        self.assertIn(appointments.opaque_reference("claimant", PLANTED), rendered)

    def test_a_credential_in_a_workspace_record_never_appears_in_the_output(self):
        self.write_record(RECORD.replace("**Lease:** held", f"**Lease:** {PLANTED}"))
        appointment_id = self.launch()
        self.claim(appointment_id)

        payload = self.inspect(appointment_id)

        self.assertNotIn(PLANTED, appointments.appointments_json(payload))
        # Arbitrary record prose is validated, not copied: a value that is not a
        # status word is reported as unknown rather than echoed (RS1.6).
        self.assertEqual(payload["row"]["lease"]["state"], appointments.UNKNOWN)

    def test_a_machine_is_named_by_a_digest_not_by_its_identity(self):
        appointment_id = self.launch()
        self.claim(appointment_id)
        machine = {"machine": "i-0deadbeefcafe0001", "state": "running", "workspace": "demo-ws",
                   "role": "manager", "target": "demo-role", "job": "running"}

        payload = self.list(observations=Fixed(state="known", pages=1, reason=None,
                                               machines=[machine]))

        self.assertEqual(payload["appointments"][0]["host"]["reference"],
                         appointments.opaque_reference("host", "i-0deadbeefcafe0001"))
        self.assertNotIn("i-0deadbeefcafe0001", appointments.appointments_json(payload))


# --------------------------------------------------------------------------- #
# malformed state refuses, by type
# --------------------------------------------------------------------------- #
class RefusalTests(Fixture):
    def write_appointments(self, document):
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "appointments.json").write_text(
            document if isinstance(document, str) else json.dumps(document), encoding="utf-8")

    def appointment(self, **overrides):
        record = {"appointment_id": "apt-1", "workspace": "demo-ws", "role": "manager",
                  "target": "demo-role", "expected_epoch": 0, "state": "pending",
                  "created_at": "2026-12-31T08:00:00Z", "expires_at": "2026-12-31T14:00:00Z"}
        record.update(overrides)
        return {"schema": "appointment/1", "appointments": {"apt-1": record}}

    def test_it_refuses_state_that_is_not_json(self):
        self.write_appointments("{not json")
        with self.assertRaises(appointments.AppointmentsRefused) as caught:
            self.list()
        self.assertIn("not valid JSON", str(caught.exception))

    def test_it_refuses_another_schema(self):
        self.write_appointments({"schema": "appointment/2", "appointments": {}})
        with self.assertRaises(appointments.AppointmentsRefused) as caught:
            self.list()
        self.assertIn("appointment/1", str(caught.exception))

    def test_it_refuses_an_appointments_section_that_is_not_an_object(self):
        self.write_appointments({"schema": "appointment/1", "appointments": []})
        with self.assertRaises(appointments.AppointmentsRefused):
            self.list()

    def test_it_refuses_a_record_missing_a_required_field(self):
        document = self.appointment()
        del document["appointments"]["apt-1"]["expires_at"]
        self.write_appointments(document)
        with self.assertRaises(appointments.AppointmentsRefused) as caught:
            self.list()
        self.assertIn("expires_at", str(caught.exception))

    def test_it_refuses_a_record_whose_key_disagrees_with_its_id(self):
        document = self.appointment()
        document["appointments"]["apt-1"]["appointment_id"] = "apt-2"
        self.write_appointments(document)
        with self.assertRaises(appointments.AppointmentsRefused):
            self.list()

    def test_it_refuses_an_epoch_that_is_not_a_non_negative_integer(self):
        self.write_appointments(self.appointment(expected_epoch="0"))
        with self.assertRaises(appointments.AppointmentsRefused):
            self.list()

    def test_it_refuses_an_unknown_appointment_state(self):
        self.write_appointments(self.appointment(state="paused"))
        with self.assertRaises(appointments.AppointmentsRefused):
            self.list()

    def test_it_refuses_an_unreadable_timestamp_in_the_authority(self):
        self.write_appointments(self.appointment(expires_at="soon"))
        with self.assertRaises(appointments.AppointmentsRefused):
            self.list()

    def test_it_refuses_a_custody_epoch_that_is_not_an_integer(self):
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "custody").mkdir(exist_ok=True)
        (self.state / "custody" / "hosts.json").write_text(json.dumps(
            {"launch_custody": {SLOT: {"epoch": "one"}}}), encoding="utf-8")
        with self.assertRaises(appointments.AppointmentsRefused):
            self.list()

    def test_it_refuses_a_reference_that_names_nothing(self):
        with self.assertRaises(appointments.AppointmentsRefused) as caught:
            self.inspect("apt-missing")
        self.assertIn("no appointment", str(caught.exception))

    def test_it_refuses_a_malformed_declared_reference(self):
        with self.assertRaises(appointments.AppointmentsRefused):
            self.list(declared=["manager"])

    def test_the_cli_reports_a_typed_refusal_as_a_status(self):
        self.write_appointments("{not json")

        status, output = self.run_cli()

        self.assertEqual(status, 1)
        self.assertIn("appointments refused", output)


# --------------------------------------------------------------------------- #
# zero writes
# --------------------------------------------------------------------------- #
class ZeroWriteTests(Fixture):
    def test_a_read_leaves_the_state_directory_identical(self):
        appointment_id = self.launch()
        self.claim(appointment_id)
        before = snapshot(self.state)

        self.list()
        self.inspect(appointment_id)
        self.run_cli()
        self.run_cli(appointments_command="inspect", appointment=appointment_id, json=True)
        self.list(declared=["manager@project:demo-role"])
        self.inspect(SLOT)

        self.assertEqual(snapshot(self.state), before)

    def test_reading_a_state_directory_that_does_not_exist_does_not_create_one(self):
        missing = self.root / "absent-state"

        payload = appointments.list_appointments(state_dir=missing, workspace=self.workspace)

        self.assertFalse(missing.exists())
        self.assertEqual(payload["sources"]["appointments"], appointments.ABSENT)
        self.assertEqual(payload["sources"]["state_dir"], appointments.ABSENT)

    def test_a_read_adds_no_file_to_the_state_directory(self):
        self.claim(self.launch())
        before = sorted(path.name for path in self.state.rglob("*"))

        self.list()
        self.inspect(SLOT)
        self.run_cli(json=True)

        self.assertEqual(sorted(path.name for path in self.state.rglob("*")), before)


# --------------------------------------------------------------------------- #
# offline: zero provider calls
# --------------------------------------------------------------------------- #
class OfflineTests(Fixture):
    def test_the_read_path_makes_zero_provider_calls(self):
        appointment_id = self.launch()
        self.claim(appointment_id)
        transport = CountingTransport()

        listing = appointments.list_appointments(state_dir=self.state, workspace=self.workspace,
                                                 transport=transport)
        inspected = appointments.inspect_appointment(appointment_id, state_dir=self.state,
                                                     workspace=self.workspace,
                                                     transport=transport)

        self.assertEqual(transport.calls, [])
        self.assertEqual(listing["inventory"]["state"], appointments.UNKNOWN)
        self.assertEqual(listing["appointments"][0]["host"]["state"], appointments.UNKNOWN)
        self.assertEqual(inspected["row"]["host"]["state"], appointments.UNKNOWN)
        self.assertIn("no host observation source", listing["appointments"][0]["host"]["reason"])

    def test_the_cli_never_constructs_the_provider_adapter_offline(self):
        self.claim(self.launch())

        with unittest.mock.patch.object(appointments, "ProviderInventory") as adapter:
            status, _ = self.run_cli(json=True)
            self.assertEqual(status, 0)

        adapter.assert_not_called()

    def test_no_socket_is_opened_by_an_offline_read(self):
        self.claim(self.launch())

        with unittest.mock.patch("socket.socket", side_effect=AssertionError("a socket was opened")):
            payload = self.list()
            self.inspect(payload["appointments"][0]["appointment_id"])
            self.run_cli(json=True)

        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)

    def test_an_injected_transport_is_reached_only_when_live_is_asked_for(self):
        appointment_id = self.launch()
        self.claim(appointment_id)
        transport = CountingTransport()

        payload = self.list(transport=transport, live=True)

        self.assertTrue(transport.calls)
        self.assertEqual(payload["inventory"]["state"], "known")

    def test_provider_only_machines_are_shown_and_a_failed_page_is_unknown(self):
        self.claim(self.launch())
        engine = {"machine": "i-0aaaa1111bbbb2222", "state": "running", "workspace": "other",
                  "role": "lead", "target": "release:1", "job": "complete"}

        payload = self.list(observations=Fixed(state="known", pages=1, reason=None,
                                              machines=[engine]))

        self.assertEqual(len(payload["machines"]), 1)
        row = payload["machines"][0]
        self.assertEqual(set(row), set(appointments.MACHINE_FIELDS))
        self.assertEqual(row["state"], "running")
        self.assertEqual(row["job"], "complete")
        self.assertEqual(row["cleanup"]["state"], "pending")
        self.assertNotIn("i-0aaaa1111bbbb2222", appointments.appointments_json(payload))

        incomplete = self.list(observations=Fixed(
            state="unknown", pages=2, machines=[engine],
            reason="inventory-incomplete: absence from the provider's list proves nothing"))
        self.assertEqual(incomplete["machines"], [])
        self.assertEqual(incomplete["appointments"][0]["host"]["state"], appointments.UNKNOWN)
        self.assertIn("proves nothing", incomplete["inventory"]["reason"])


# --------------------------------------------------------------------------- #
# the RT-2 paginated inventory: the live half, exercised on a fake transport
# --------------------------------------------------------------------------- #
MACHINE_A = {"machine": "i-0a", "state": "running", "workspace": "w", "role": "manager",
             "target": "a"}
MACHINE_B = {"machine": "i-0b", "state": "running", "workspace": "w", "role": "manager",
             "target": "b"}


class ProviderInventoryTests(unittest.TestCase):
    def test_a_complete_walk_covers_both_directions(self):
        transport = CountingTransport({
            None: {"machines": [MACHINE_A], "next": "page-2", "complete": True},
            "page-2": {"machines": [MACHINE_B], "next": None, "complete": True},
        })

        inventory = appointments.ProviderInventory(transport).inventory()

        self.assertEqual(inventory["state"], "known")
        self.assertEqual([machine["machine"] for machine in inventory["machines"]],
                         ["i-0a", "i-0b"])
        # Forward over both pages, then back over the page the walk ended on.
        self.assertEqual(transport.calls, [None, "page-2", "page-2"])
        self.assertIsNone(inventory["reason"])

    def test_a_page_the_provider_calls_incomplete_is_unknown(self):
        transport = CountingTransport({
            None: {"machines": [MACHINE_A], "next": None, "complete": False}})

        inventory = appointments.ProviderInventory(transport).inventory()

        self.assertEqual(inventory["state"], appointments.UNKNOWN)
        self.assertIn("incomplete page", inventory["reason"])

    def test_a_listing_that_moves_under_the_walk_is_unknown(self):
        seen = []

        class Mover(CountingTransport):
            def fetch_page(self, cursor):
                self.calls.append(cursor)
                seen.append(cursor)
                if len(seen) > 1:
                    return {"machines": [], "next": None, "complete": True}
                return {"machines": [MACHINE_B], "next": None,
                        "complete": True}

        inventory = appointments.ProviderInventory(Mover()).inventory()

        self.assertEqual(inventory["state"], appointments.UNKNOWN)
        self.assertIn("moved", inventory["reason"])
        self.assertEqual(inventory["machines"], [MACHINE_B])

    def test_a_walk_past_the_page_limit_is_unknown(self):
        transport = CountingTransport({
            None: {"machines": [MACHINE_A], "next": "c1", "complete": True},
            "c1": {"machines": [MACHINE_B], "next": "c2", "complete": True},
            "c2": {"machines": [], "next": "c3", "complete": True},
        })

        inventory = appointments.ProviderInventory(transport, page_limit=2).inventory()

        self.assertEqual(inventory["state"], appointments.UNKNOWN)
        self.assertIn("exceeded 2 pages", inventory["reason"])

    def test_a_repeated_cursor_is_unknown(self):
        transport = CountingTransport({
            None: {"machines": [], "next": "loop", "complete": True},
            "loop": {"machines": [], "next": "loop", "complete": True},
        })

        inventory = appointments.ProviderInventory(transport).inventory()

        self.assertEqual(inventory["state"], appointments.UNKNOWN)
        self.assertIn("repeated a page cursor", inventory["reason"])

    def test_a_page_that_is_not_an_object_is_a_typed_refusal(self):
        class Broken(CountingTransport):
            def fetch_page(self, cursor):
                self.calls.append(cursor)
                return ["not", "a", "page"]

        with self.assertRaises(appointments.AppointmentsRefused):
            appointments.ProviderInventory(Broken()).inventory()

    def test_the_adapter_satisfies_the_observation_seam(self):
        transport = CountingTransport({None: {"machines": [MACHINE_A], "next": None,
                                             "complete": True}})

        facts = appointments.ProviderInventory(transport).observe([SLOT])

        self.assertIsInstance(appointments.ProviderInventory(transport),
                              appointments.HostObservations)
        self.assertEqual(facts["state"], "known")
        self.assertEqual(facts["references"], [SLOT])


# --------------------------------------------------------------------------- #
# RS1.1, RS1.2, RS1.4 and RS1.5 -- the reader hardening this revision adds
# --------------------------------------------------------------------------- #
class HardeningTests(Fixture):
    def write_custody(self, entry):
        (self.state / "custody").mkdir(parents=True, exist_ok=True)
        (self.state / "custody" / "hosts.json").write_text(
            json.dumps({"launch_custody": {SLOT: entry}}), encoding="utf-8")

    def test_a_stored_slot_that_disagrees_with_its_own_record_is_refused(self):
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "appointments.json").write_text(json.dumps({
            "schema": "appointment/1",
            "appointments": {"apt-1": {
                "appointment_id": "apt-1", "workspace": "demo-ws", "role": "manager",
                "target": "demo-role", "slot": "other::manager::elsewhere",
                "expected_epoch": 0, "state": "pending",
                "created_at": "2026-12-31T08:00:00Z",
                "expires_at": "2026-12-31T20:00:00Z"}}}), encoding="utf-8")

        with self.assertRaises(appointments.AppointmentsRefused) as caught:
            self.list()

        self.assertIn("disagrees with its own", str(caught.exception))

    def test_declared_list_and_inspect_agree_on_one_identity_and_blocker(self):
        listing = self.list(declared=["manager@project:demo-role"])["appointments"][0]
        inspected = self.inspect("manager@project:demo-role")["row"]

        self.assertEqual(listing["slot"], inspected["slot"])
        self.assertEqual(listing["assignment"], inspected["assignment"])
        self.assertEqual(listing["reason"], inspected["reason"])
        self.assertEqual(listing["next_action"], inspected["next_action"])
        self.assertEqual(listing["assignment"]["scope_kind"], "project")

    def test_two_scope_kinds_of_one_name_are_not_conflated(self):
        project = self.list(declared=["manager@project:demo-role"])["appointments"][0]
        lane = self.list(declared=["manager@lane:demo-role"])["appointments"][0]

        self.assertEqual(project["assignment"]["scope_kind"], "project")
        self.assertEqual(lane["assignment"]["scope_kind"], "lane")

    def test_a_custody_entry_with_no_holder_does_not_crash_the_reader(self):
        self.write_custody({"epoch": 4})

        row = self.list()["appointments"][0]

        self.assertEqual(row["custody"]["generation"], 4)
        self.assertIsNone(row["custody"]["claimant"])
        self.assertFalse(row["permission"]["allowed"])
        self.assertEqual(row["reason"], "custody-only")
        self.assertIn("reconcile", row["next_action"])

    def test_missing_receipt_ids_never_compare_equal(self):
        appointment_id = self.launch()
        self.claim(appointment_id)
        path = self.state / "appointments.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["appointments"][appointment_id].pop("claim_receipt_id", None)
        path.write_text(json.dumps(document), encoding="utf-8")
        custody_path = self.state / "custody" / "hosts.json"
        custody = json.loads(custody_path.read_text(encoding="utf-8"))
        custody["launch_custody"][SLOT]["holder"].pop("receipt_id", None)
        custody_path.write_text(json.dumps(custody), encoding="utf-8")

        row = self.inspect(appointment_id)["row"]

        self.assertFalse(row["permission"]["allowed"])
        self.assertEqual(row["permission"]["reason"], "receipt_missing")

    def test_a_stopped_host_retains_its_storage(self):
        self.claim(self.launch())
        machine = {"machine": "i-0abc1234def56789a", "state": "stopped", "workspace": "demo-ws",
                   "role": "manager", "target": "demo-role", "job": "complete"}

        row = self.list(observations=Fixed(state="known", pages=1, reason=None,
                                           machines=[machine]))["appointments"][0]

        self.assertEqual(row["cleanup"]["state"], "pending")
        self.assertIn("storage is retained", row["cleanup"]["reason"])

    def test_two_machines_for_one_slot_are_ambiguous_not_a_winner(self):
        self.claim(self.launch())
        machines = [{"machine": f"i-0{n:016x}", "state": "running", "workspace": "demo-ws",
                     "role": "manager", "target": "demo-role", "job": "running"} for n in (1, 2)]

        payload = self.list(observations=Fixed(state="known", pages=1, reason=None,
                                               machines=machines))

        row = payload["appointments"][0]
        self.assertEqual(row["host"]["state"], "ambiguous")
        self.assertIsNone(row["host"]["reference"])
        # Neither machine disappears: both stay visible for reconciliation.
        self.assertEqual(len(payload["machines"]), 2)

    def test_an_empty_role_never_wildcard_matches_a_machine(self):
        self.claim(self.launch())
        machine = {"machine": "i-0c1d2e3f4a5b6c7d8", "state": "running", "workspace": "demo-ws",
                   "role": "", "target": "demo-role", "job": "running"}

        payload = self.list(observations=Fixed(state="known", pages=1, reason=None,
                                               machines=[machine]))

        self.assertEqual(payload["appointments"][0]["host"]["state"], appointments.ABSENT)
        self.assertEqual(len(payload["machines"]), 1)

    def test_an_offline_read_never_calls_a_live_capable_source(self):
        self.claim(self.launch())
        transport = CountingTransport()

        payload = self.list(observations=appointments.ProviderInventory(transport))

        self.assertEqual(transport.calls, [])
        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)

    def test_live_without_a_configured_adapter_is_an_explicit_unknown(self):
        self.claim(self.launch())

        payload = self.list(live=True)

        self.assertTrue(payload["inventory"]["live"])
        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)
        self.assertIn("no read-only inventory adapter", payload["inventory"]["reason"])
        self.assertIn("before acting", payload["appointments"][0]["host"]["next_action"])

    def test_a_refusal_never_echoes_the_offending_value(self):
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "appointments.json").write_text(json.dumps({
            "schema": "appointment/1",
            "appointments": {"apt-1": {
                "appointment_id": "apt-1", "workspace": "demo-ws", "role": "manager",
                "target": "demo-role", "expected_epoch": 0, "state": "pending",
                "created_at": PLANTED, "expires_at": "2026-12-31T20:00:00Z"}}}),
            encoding="utf-8")

        status, refused = self.run_cli()

        self.assertEqual(status, 1)
        self.assertNotIn(PLANTED, refused)


# --------------------------------------------------------------------------- #
# the CLI surface
# --------------------------------------------------------------------------- #
class CliTests(Fixture):
    def test_list_renders_one_human_document_and_json_renders_the_contract(self):
        appointment_id = self.launch()
        self.claim(appointment_id)

        status, text = self.run_cli()
        self.assertEqual(status, 0)
        self.assertIn("appointments: 1 recorded, 1 permitted to act", text)
        self.assertIn(SLOT, text)

        status, document = self.run_cli(json=True)
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(document)["count"], 1)

    def test_inspect_renders_the_row_and_refuses_an_unknown_reference(self):
        appointment_id = self.launch()

        status, text = self.run_cli(appointments_command="inspect", appointment=appointment_id)
        self.assertEqual(status, 0)
        self.assertIn(f"appointment: {appointment_id}", text)
        self.assertIn("permission: no (unredeemed)", text)

        status, refused = self.run_cli(appointments_command="inspect", appointment="apt-missing")
        self.assertEqual(status, 1)
        self.assertIn("appointments refused", refused)

    def test_inspect_without_a_reference_and_an_unknown_command_refuse(self):
        status, text = self.run_cli(appointments_command="inspect")
        self.assertEqual(status, 1)
        self.assertIn("needs an appointment", text)

        status, text = self.run_cli(appointments_command="digest")
        self.assertEqual(status, 1)
        self.assertIn("unknown appointments command", text)

    def test_a_json_refusal_stays_parseable(self):
        status, document = self.run_cli(appointments_command="inspect", appointment="apt-missing",
                                        json=True)

        self.assertEqual(status, 1)
        self.assertEqual(json.loads(document), {"ok": False,
                                                "reason": "no appointment, slot or declared "
                                                          "role matches 'apt-missing'"})

    def test_a_declared_project_is_shown_through_the_cli(self):
        status, text = self.run_cli(project=["manager@project:demo-role"])

        self.assertEqual(status, 0)
        self.assertIn("appointment: none (declared-unbound)", text)
        self.assertIn("owner=the-owner", text)
        self.assertIn("pending PR=banodoco/otto#1234", text)

    def test_the_handler_imports_nothing_from_otto(self):
        """The §2 ``cli`` stratum rule: the projection arrives as an injected port."""
        source = Path(appointments_cli.__file__).read_text(encoding="utf-8")
        for forbidden in ("from ..runtime", "from otto", "import otto"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
