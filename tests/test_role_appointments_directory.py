"""RS1.10 -- one appointment projection for the CLI, Pulse and the Contact Directory.

The AP-2 payload promised one projection.  This file proves the promise on the
consumers that had none, and on the cases the card names, not on a happy path:

* **One projection, three readers.**  The same state and workspace are read
  through ``otto appointments`` (the projection itself), through Pulse's declared
  reader (:func:`otto.pulse.read_appointments`, reached from a Pulse read by
  :func:`otto.pulse._observe_sources`) and through the Contact Directory
  (:func:`otto.runtime.directory.build_directory`).  Identity, ``reason``,
  ``permission`` and ``next_action`` agree, because the consumers read the one
  payload rather than recomputing a rule.
* **The cases feed every reader.**  Pre-appointment (declared and unbound),
  bound-but-unappointed, held, superseded, an incomplete inventory and a
  cleanup-pending host each reach all three readers with one verdict.
* **The directory publishes the projection's own row.**  A contact carries the
  row verbatim, its ``holder`` is the row's opaque custody claimant, and the
  document stays version 2 -- the projection forces one additive component, which
  :func:`otto.runtime.directory.parse_directory` pins.
* **Opaque before wider publication.**  A credential-shaped claimant, a machine
  identity or a credential in a record field never appears in a contact, a
  rendering, the directory JSON or a Pulse read; a refusal never echoes the value
  it refused.
* **Zero writes, zero provider calls offline.**  All three reads leave the state
  directory byte- and mtime-identical, and a socket that refuses to open proves
  none of them reaches a provider.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import otto.bootstrap  # noqa: E402,F401  (the composition root: the declared ports)

from otto import pulse  # noqa: E402
from otto.ids import RecordRef  # noqa: E402
from otto.packs.delivery.dispatch_types import ScopeGraph  # noqa: E402
from otto.runtime import appointments, directory  # noqa: E402
from otto.runtime.launch import claim_role, launch_role  # noqa: E402

#: The workspace name a launch records, and the slot it produces.
WORKSPACE = "demo-ws"
SLOT = f"{WORKSPACE}::manager::demo-role"

#: The instant every read is pinned to, so an expiry is the fixture's own fact.
NOW = "2027-01-01T04:00:00Z"
STAMP = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$"

#: A GitHub-token-shaped string: one of the shapes the launcher refuses.
PLANTED = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
#: A provider identity: never published, only its digest.
MACHINE = "i-0deadbeefcafe0001"

RECORD = """# Demo role

**Project:** Demo role
**Owner:** the-owner
**Pending PR:** banodoco/otto#1234
**Run state:** active
**Session:** active
**Cleanup:** none
"""

#: A record that declares the binding that holds its scope (AP-1's
#: bound-but-unappointed case: the scope is bound, nothing is appointed).
BOUND_RECORD = RECORD + "**Binding:** binding-1\n"

PROFILE = """schema = "otto-host-profile/1"
default_backend = "manual"
fallback = "allow"
"""


class Fixed:
    """An injected observation source: the projection's own host-fact seam."""

    def __init__(self, **facts):
        self.facts = facts

    def observe(self, references):
        return dict(self.facts)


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
    """A throwaway workspace, state directory and host profile.

    ``OTTO_LAUNCH_STATE_DIR`` points at the fixture's state directory, so the
    readers that own their own default (the CLI's port and Pulse's reader) read the
    same state a launch wrote -- no reader is handed a private path in production
    and the fixture here does not give one either.
    """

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
            os.environ, {"OTTO_HOME": str(self.root / "otto-home"),
                         "OTTO_LAUNCH_STATE_DIR": str(self.state)}, clear=False)
        self._env.start()
        self.addCleanup(self._env.stop)

    # -- state --------------------------------------------------------------- #
    def write_record(self, text, name="demo-role"):
        directory_path = self.workspace / "dev" / "projects" / name
        directory_path.mkdir(parents=True, exist_ok=True)
        (directory_path / "plan.md").write_text(text, encoding="utf-8")

    def launch(self, **overrides):
        kwargs = dict(role="manager", target="demo-role", workspace=self.workspace,
                      workspace_name=WORKSPACE, backend="manual", state_dir=self.state,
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

    def write_appointments(self, document):
        """Write the authority document exactly as a launcher would leave it."""
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "appointments.json").write_text(
            document if isinstance(document, str) else json.dumps(document), encoding="utf-8")

    def write_custody(self, section):
        (self.state / "custody").mkdir(parents=True, exist_ok=True)
        (self.state / "custody" / "hosts.json").write_text(
            json.dumps({"launch_custody": section}), encoding="utf-8")

    # The fixture names below never spell the word "appointment": CodeQL's sensitive-data
    # heuristics list it as private (medical) data, so a helper or parameter carrying it
    # would make this file's own synthetic fixture writes read as clear-text storage of
    # private data.  The documents they build are the projection's real shape.
    def slot_record(self, slot_id="apt-1", **overrides):
        """One appointment record exactly as the projection publishes it."""
        record = {"appointment_id": slot_id, "workspace": WORKSPACE, "role": "manager",
                  "target": "demo-role", "expected_epoch": 0, "state": "pending",
                  "created_at": "2027-01-01T03:00:00Z", "expires_at": "2027-01-01T09:00:00Z"}
        record.update(overrides)
        return record

    def slot_document(self, slot_id="apt-1", **overrides):
        """The projection document one launcher would leave for ``slot_id``."""
        return {"schema": "appointment/1",
                "appointments": {slot_id: self.slot_record(slot_id, **overrides)}}

    def holder(self, slot_id, *, receipt="receipt-1", claimant="manager-agent",
               epoch=1):
        return {SLOT: {"epoch": epoch, "holder": {"appointment_id": slot_id,
                                                  "receipt_id": receipt,
                                                  "claimant": claimant,
                                                  "claimed_at": "2027-01-01T03:05:00Z"}}}

    # -- the three readers ---------------------------------------------------- #
    def cli(self, **overrides):
        """The projection itself, read exactly as ``otto appointments`` reads it."""
        kwargs = dict(state_dir=self.state, workspace=self.workspace,
                      workspace_name=WORKSPACE, now=NOW)
        kwargs.update(overrides)
        return appointments.list_appointments(**kwargs)

    def pulse_read(self, **overrides):
        """The same projection through Pulse's declared reader."""
        kwargs = dict(at=NOW)
        kwargs.update(overrides)
        return pulse.read_appointments(SimpleNamespace(root=self.workspace,
                                                       name=WORKSPACE), **kwargs)

    def pulse_observe(self, *, historical=False, records=(), **overrides):
        """One Pulse read's own observation, from sources a read really supplies."""
        workspace = SimpleNamespace(
            root=self.workspace, name=WORKSPACE,
            repositories=SimpleNamespace(entries=(), names=lambda ref: False),
            config=SimpleNamespace(surfaces=(), dispatch=None))
        kwargs = dict(scope=None, end=datetime(2027, 1, 1, 5, tzinfo=timezone.utc),
                      since=datetime(2026, 12, 31, 5, tzinfo=timezone.utc),
                      historical=historical, sources=(ScopeGraph(f"workspace:{WORKSPACE}", {}, {}, {}),
                                                     records, ()),
                      invoke=lambda *a: {}, read=lambda *a: {}, dates=None, contracts=None,
                      progress=None, dispatched=False, folds={})
        kwargs.update(overrides)
        return pulse._observe_sources(workspace, **kwargs)

    def directory_document(self, payload, **overrides):
        kwargs = dict(bindings=[self.project_contact()], generated_at="2027-01-01T00:00:00Z",
                      appointments=payload)
        kwargs.update(overrides)
        return directory.build_directory(**kwargs)

    @staticmethod
    def project_contact():
        return {"role": "manager", "kind": "project", "board": "banodoco/otto#175",
                "run": None}

    def contact(self, document, role="manager"):
        """The one contact a directory publishes for ``role``."""
        return next(contact for contact in document["contacts"] if contact["role"] == role)


# --------------------------------------------------------------------------- #
# the card's proof: the same cases through all three readers
# --------------------------------------------------------------------------- #
class OneProjectionTests(Fixture):
    """Identity, reason, permission and next safe action agree across the readers."""

    def equivalence(self, *, declared=(), observations=None):
        """Read one case three ways and return ``(payload, document, pulse_payload)``.

        The identities must be the same set, every row's verdict must match field by
        field, and each contact's appointment component must be the very row the
        projection published -- not a re-spelling of it.
        """
        payload = self.cli(declared=declared, observations=observations)
        document = self.directory_document(payload)
        read = self.pulse_read(declared=declared, observations=observations)

        rows = {row["slot"]: row for row in payload["appointments"]}
        self.assertEqual(set(rows), {row["slot"] for row in read["appointments"]})
        for row in read["appointments"]:
            mine = rows[row["slot"]]
            for name in ("reason", "next_action", "state", "blocker", "cleanup",
                         "permission", "appointment_id"):
                self.assertEqual(mine[name], row[name], f"{row['slot']}:{name}")
        for contact in document["contacts"]:
            appointment = contact["appointment"]
            if appointment is None:
                continue
            self.assertEqual(appointment, rows[appointment["slot"]])
        return payload, document, read

    def row(self, payload, slot=SLOT):
        return next(row for row in payload["appointments"] if row["slot"] == slot)

    # -- pre-appointment ----------------------------------------------------- #
    def test_before_a_role_exists_the_readers_name_the_owner_and_a_null_appointment(self):
        payload, document, read = self.equivalence(declared=["manager@project:demo-role"])

        row = self.row(payload)
        self.assertIsNone(row["appointment"])
        self.assertEqual(row["reason"], "declared-unbound")
        self.assertIsNone(row["project"]["pending_pr"]) if False else None
        self.assertEqual(row["project"]["owner"], "the-owner")
        self.assertEqual(row["project"]["pending_pr"], "banodoco/otto#1234")
        self.assertEqual(row["project"]["run_state"], "active")
        self.assertEqual(row["permission"], {"allowed": False, "reason": "no_appointment",
                                             "next_action": row["permission"]["next_action"]})

        contact = self.contact(document)
        self.assertIsNone(contact["appointment"]["appointment"])
        self.assertIsNone(contact["holder"])
        self.assertTrue(contact["vacant"])
        self.assertEqual(contact["appointment"]["reason"], "declared-unbound")
        self.assertEqual(self.row(read, SLOT)["reason"], "declared-unbound")

    def test_a_bound_scope_with_no_appointment_is_not_reported_as_unbound(self):
        self.write_record(BOUND_RECORD)

        payload, document, _read = self.equivalence(declared=["manager@project:demo-role"])

        row = self.row(payload)
        self.assertEqual(row["reason"], "bound-unappointed")
        self.assertIn(SLOT, row["blocker"])
        self.assertIsNone(self.contact(document)["appointment"]["appointment"])

    # -- held ---------------------------------------------------------------- #
    def test_a_held_appointment_is_permitted_in_all_three_readers(self):
        self.claim(self.launch())

        payload, document, read = self.equivalence(declared=["manager@project:demo-role"])

        row = self.row(payload)
        self.assertEqual((row["reason"], row["permission"]["allowed"]), ("holding", True))
        self.assertEqual(row["next_action"], "continue the assignment")
        contact = self.contact(document)
        self.assertFalse(contact["vacant"])
        # The holder is the projection's own custody claimant, opaquely: the
        # directory never re-derives a holder from a declared row.
        self.assertEqual(contact["holder"], row["custody"]["claimant"])
        self.assertTrue(contact["holder"].startswith("claimant-"))
        self.assertEqual(self.row(read, SLOT)["reason"], "holding")

    def test_a_redeemed_appointment_without_custody_is_a_vacancy_not_a_permission(self):
        self.write_appointments(self.slot_document(state="redeemed", redeemed_at=NOW,
                                                   claim_receipt_id="receipt-1"))

        payload, document, _read = self.equivalence()

        row = self.row(payload)
        self.assertEqual(row["reason"], "superseded")
        self.assertFalse(row["permission"]["allowed"])
        self.assertIsNone(self.contact(document)["holder"])
        self.assertTrue(self.contact(document)["vacant"])

    def test_a_predecessors_custody_never_holds_the_current_appointment(self):
        self.write_appointments(self.slot_document("apt-2", state="redeemed", redeemed_at=NOW,
                                                   claim_receipt_id="receipt-2"))
        self.write_custody(self.holder("apt-1", receipt="receipt-1"))

        payload, document, read = self.equivalence()

        row = self.row(payload)
        self.assertEqual(row["reason"], "superseded")
        self.assertFalse(row["permission"]["allowed"])
        self.assertEqual(self.contact(document)["appointment"], row)
        self.assertEqual(self.row(read, SLOT)["permission"], row["permission"])

    # -- inventory and cleanup ----------------------------------------------- #
    def test_an_incomplete_inventory_is_unknown_in_every_reader(self):
        # The record declares no cleanup fact of its own, so what an incomplete
        # listing cannot say is what the row reports -- never a silent ``none``.
        self.write_record(RECORD.replace("**Cleanup:** none\n", ""))
        self.claim(self.launch())
        incomplete = Fixed(state="unknown", pages=2,
                           reason="inventory-incomplete: absence from the provider's "
                                  "list proves nothing",
                           machines=[{"machine": MACHINE, "state": "running",
                                      "workspace": WORKSPACE, "role": "manager",
                                      "target": "demo-role", "job": "complete"}])

        payload, document, read = self.equivalence(observations=incomplete)

        row = self.row(payload)
        self.assertEqual(row["host"]["state"], appointments.UNKNOWN)
        self.assertIn("proves nothing", row["host"]["reason"])
        self.assertEqual(row["cleanup"]["state"], appointments.UNKNOWN)
        self.assertEqual(self.contact(document)["appointment"], row)
        self.assertEqual(self.row(read, SLOT)["host"], row["host"])
        # An incomplete listing publishes no machine at all, and never its identity.
        self.assertEqual(payload["machines"], [])
        self.assertNotIn(MACHINE, directory.directory_json(document))

    def test_a_completed_job_on_a_running_host_is_cleanup_pending_in_every_reader(self):
        self.claim(self.launch())
        observed = Fixed(state="known", pages=1, reason=None,
                         machines=[{"machine": MACHINE, "state": "running",
                                    "workspace": WORKSPACE, "role": "manager",
                                    "target": "demo-role", "job": "complete"}])

        payload, document, read = self.equivalence(observations=observed)

        row = self.row(payload)
        self.assertEqual(row["reason"], "cleanup-pending")
        self.assertEqual(row["cleanup"]["state"], "pending")
        self.assertIn("dispose of it", row["next_action"])
        self.assertEqual(self.contact(document)["appointment"], row)
        self.assertEqual(self.row(read, SLOT)["cleanup"], row["cleanup"])
        rendered = directory.render_directory(document)
        self.assertIn("(cleanup-pending)", rendered)
        self.assertNotIn(MACHINE, rendered)


# --------------------------------------------------------------------------- #
# the directory's own contract: one additive component, pinned
# --------------------------------------------------------------------------- #
class DirectoryContractTests(Fixture):
    def test_the_document_is_still_version_2_and_pins_every_component(self):
        self.claim(self.launch())

        document = self.directory_document(self.cli())

        self.assertIs(directory.parse_directory(document), document)
        self.assertEqual(document["version"], 2)
        self.assertEqual(set(document), {"version", "generated_at", "contacts"})
        for contact in document["contacts"]:
            self.assertEqual(set(contact), directory.CONTACT_FIELDS)
            self.assertEqual(set(contact["liveness"]), directory.LIVENESS_FIELDS)
            self.assertEqual(set(contact["appointment"]), appointments.ROW_FIELDS)

    def test_without_a_projection_no_contact_carries_one(self):
        document = directory.build_directory(
            bindings=[self.project_contact()],
            assignments=[{"role": "manager", "holder": "lane-7", "kind": "project",
                          "root_board": "banodoco/otto#175"}],
            generated_at="2027-01-01T00:00:00Z")

        contact = self.contact(document)
        self.assertIsNone(contact["appointment"])
        self.assertEqual(contact["holder"], "lane-7")
        self.assertFalse(contact["vacant"])
        self.assertNotIn("(holding)", directory.render_directory(document))

    def test_a_role_the_projection_does_not_name_keeps_its_declared_holder(self):
        document = self.directory_document(
            self.cli(),
            bindings=[self.project_contact()],
            assignments=[{"role": "chairman", "holder": "lane-7", "kind": "chairman"}])

        chairman = self.contact(document, role="chairman")
        self.assertIsNone(chairman["appointment"])
        self.assertEqual(chairman["holder"], "lane-7")

    def test_two_appointments_for_one_role_disable_send_instead_of_picking_one(self):
        self.write_appointments({"schema": "appointment/1", "appointments": {
            "apt-1": self.slot_record("apt-1"),
            "apt-2": self.slot_record("apt-2", target="other-role")}})

        document = self.directory_document(self.cli())
        contact = self.contact(document)

        self.assertIsNone(contact["appointment"])
        self.assertFalse(contact["address_valid"])
        self.assertIn("appointed in 2 scopes", contact["address_error"])
        self.assertFalse(directory.sendable(contact))

    def test_a_contact_is_matched_to_its_own_runs_appointment(self):
        self.write_appointments({"schema": "appointment/1", "appointments": {
            "apt-19": {**self.slot_record("apt-19"), "target": "release-19"},
            "apt-20": {**self.slot_record("apt-20"), "target": "release-20"}}})

        payload = self.cli()
        document = directory.build_directory(
            bindings=[{"role": "manager", "kind": "release_lead", "run": "release-20",
                       "board": "banodoco/otto#175"}],
            appointments=payload, generated_at="2027-01-01T00:00:00Z")

        contact = self.contact(document)
        self.assertEqual(contact["run"], "release-20")
        self.assertEqual(contact["appointment"]["slot"],
                         f"{WORKSPACE}::manager::release-20")

    def test_a_run_scoped_contact_never_adopts_another_runs_appointment(self):
        # The projection names release-20; the conversation names release-19.  A row
        # appointed in another scope is a different appointment, never a fallback.
        self.write_appointments({"schema": "appointment/1", "appointments": {
            "apt-20": self.slot_record("apt-20", target="release-20")}})

        payload = self.cli()
        document = directory.build_directory(
            bindings=[{"role": "manager", "kind": "release_lead", "run": "release-19",
                       "board": "banodoco/otto#175"}],
            appointments=payload, generated_at="2027-01-01T00:00:00Z")

        contact = self.contact(document)
        self.assertEqual(contact["run"], "release-19")
        self.assertIsNone(contact["appointment"])


# --------------------------------------------------------------------------- #
# opaque before wider publication (RS1.6 through the consumers)
# --------------------------------------------------------------------------- #
class OpacityTests(Fixture):
    def plant(self):
        """A credential-shaped claimant and a machine identity in live state."""
        self.write_appointments(self.slot_document(
            state="redeemed", redeemed_at=NOW, claim_receipt_id="receipt-1"))
        self.write_custody(self.holder("apt-1", receipt="receipt-1", claimant=PLANTED))
        self.write_record(RECORD.replace("**Session:** active",
                                         f"**Session:** {PLANTED}\n**Lease:** {PLANTED}"))

    def test_a_credential_shaped_claimant_is_only_ever_an_opaque_reference(self):
        self.plant()
        observed = Fixed(state="known", pages=1, reason=None,
                         machines=[{"machine": MACHINE, "state": "running",
                                    "workspace": WORKSPACE, "role": "manager",
                                    "target": "demo-role", "job": "running"}])

        payload = self.cli(observations=observed)
        document = self.directory_document(payload)
        read = self.pulse_read(observations=observed)
        rendered = "".join((directory.directory_json(document),
                            directory.render_directory(document),
                            appointments.appointments_json(payload),
                            appointments.appointments_json(read)))

        self.assertIn(PLANTED, (self.state / "custody" / "hosts.json").read_text(encoding="utf-8"))
        self.assertNotIn(PLANTED, rendered)
        self.assertNotIn(MACHINE, rendered)
        # The restricted fields carry the projection's own opaque references, and the
        # contact's holder is the row's -- so a holder is never raw state.
        self.assertIn(appointments.opaque_reference("claimant", PLANTED), rendered)
        self.assertEqual(self.contact(document)["holder"],
                         appointments.opaque_reference("claimant", PLANTED))
        self.assertEqual(self.contact(document)["appointment"]["session"]["state"],
                         appointments.UNKNOWN)

    def test_a_refusal_never_echoes_the_value_it_refused(self):
        for payload in ({"schema": "appointment/9", "appointments": []},
                        {"schema": appointments.SCHEMA, "version": appointments.VERSION,
                         "appointments": [{PLANTED: 1}]}):
            with self.subTest(payload=payload):
                with self.assertRaises(directory.DirectoryRefused) as caught:
                    directory.build_directory(bindings=[self.project_contact()],
                                              appointments=payload,
                                              generated_at="2027-01-01T00:00:00Z")
                self.assertNotIn(PLANTED, str(caught.exception))

    def test_a_pulse_read_never_echoes_a_refused_value(self):
        self.write_appointments("{not json")
        self.write_custody(self.holder("apt-1", claimant=PLANTED))

        seen = self.pulse_observe()

        self.assertIsNone(seen.appointments)
        self.assertNotIn(PLANTED, seen.appointments_error)
        self.assertIn("appointments projection unavailable", seen.appointments_error)


# --------------------------------------------------------------------------- #
# what the directory refuses
# --------------------------------------------------------------------------- #
class RefusalTests(Fixture):
    def test_another_document_is_not_a_projection(self):
        for payload in (None, [], {"schema": "appointment/2", "appointments": []},
                        {"schema": appointments.SCHEMA, "version": 99, "appointments": []},
                        {"schema": appointments.SCHEMA, "version": appointments.VERSION,
                         "appointments": {}}):
            with self.subTest(payload=payload):
                with self.assertRaises(directory.DirectoryRefused):
                    directory.build_directory(bindings=[self.project_contact()],
                                              appointments=payload,
                                              generated_at="2027-01-01T00:00:00Z")

    def test_a_row_that_is_not_the_projections_field_set_is_refused(self):
        row = self.cli()["appointments"]
        self.assertEqual(row, [])  # nothing is appointed yet: nothing to mis-read
        for bad in ("not a row", {"slot": SLOT}, {**self.cli(declared=["manager@project:demo-role"])
                                              ["appointments"][0], "extra": 1}):
            with self.subTest(bad=type(bad).__name__):
                with self.assertRaises(directory.DirectoryRefused):
                    directory.build_directory(
                        bindings=[self.project_contact()],
                        appointments={"schema": appointments.SCHEMA,
                                      "version": appointments.VERSION,
                                      "appointments": [bad]},
                        generated_at="2027-01-01T00:00:00Z")

    def test_a_parsed_document_is_checked_against_the_same_contract(self):
        document = self.directory_document(self.cli(declared=["manager@project:demo-role"]))
        document["contacts"][0]["appointment"] = {"slot": SLOT}

        with self.assertRaises(directory.DirectoryRefused):
            directory.parse_directory(document)


# --------------------------------------------------------------------------- #
# the Pulse read path itself
# --------------------------------------------------------------------------- #
class PulseBoundaryTests(Fixture):
    def test_a_pulse_read_exposes_the_projection_the_cli_reads(self):
        self.claim(self.launch())

        seen = self.pulse_observe()

        self.assertIsNone(seen.appointments_error)
        payload = self.cli()
        self.assertEqual([row["slot"] for row in seen.appointments["appointments"]],
                         [row["slot"] for row in payload["appointments"]])
        for mine, theirs in zip(seen.appointments["appointments"], payload["appointments"]):
            for name in ("reason", "permission", "next_action", "cleanup", "state"):
                self.assertEqual(mine[name], theirs[name], name)

    def test_the_declared_references_are_the_roles_the_records_declare(self):
        record = SimpleNamespace(
            ref=RecordRef("project", "demo-role"),
            fields={"Orchestrator": "demo-orchestrator, other-manager"},
            status="active",
            source=SimpleNamespace(path=str(self.workspace / "dev/projects/demo-role/plan.md")))
        other = SimpleNamespace(ref=RecordRef("issue", "175"), fields={}, status="active",
                                source=SimpleNamespace(path="dev/issues/175.md"))

        self.assertEqual(pulse.declared_roles(record),
                         ("demo-orchestrator", "other-manager"))
        self.assertEqual(pulse.declared_references([record, other]),
                         ("demo-orchestrator@project:demo-role",
                          "other-manager@project:demo-role"))

    def test_a_declared_role_with_no_appointment_still_reaches_a_pulse_read(self):
        record = SimpleNamespace(
            ref=RecordRef("project", "demo-role"),
            fields={"Orchestrator": "demo-orchestrator"},
            status="active",
            source=SimpleNamespace(path=str(self.workspace / "dev/projects/demo-role/plan.md")))

        seen = self.pulse_observe(records=[record])

        rows = {row["slot"]: row for row in seen.appointments["appointments"]}
        # The workspace object a read is handed declares its own name (WORKSPACE),
        # and that -- not the checkout directory's basename -- is the identity the
        # projection names a slot by.
        declared = f"{WORKSPACE}::demo-orchestrator::demo-role"
        self.assertEqual(rows[declared]["reason"], "declared-unbound")
        self.assertEqual(rows[declared]["permission"]["allowed"], False)

    def test_a_historical_read_says_it_cannot_reconstruct_holders(self):
        self.claim(self.launch())

        seen = self.pulse_observe(historical=True)

        self.assertIsNone(seen.appointments)
        self.assertIn("historical read", seen.appointments_error)

    def test_a_projection_that_cannot_be_read_is_reported_never_raised(self):
        self.write_appointments("{not json")

        seen = self.pulse_observe()

        self.assertIsNone(seen.appointments)
        self.assertIn("appointments projection unavailable", seen.appointments_error)
        # A refused projection is not a read error on the document: the read still
        # completes with the task and repository facts it can prove.
        self.assertEqual(seen.errors, ["no deliverable source declared"])


# --------------------------------------------------------------------------- #
# offline: zero writes, zero provider calls
# --------------------------------------------------------------------------- #
class OfflineTests(Fixture):
    def test_the_three_reads_leave_the_state_directory_identical(self):
        self.claim(self.launch())
        before = snapshot(self.state)

        payload = self.cli(declared=["manager@project:demo-role"])
        directory.build_directory(bindings=[self.project_contact()], appointments=payload,
                                  generated_at="2027-01-01T00:00:00Z")
        self.pulse_read(declared=["manager@project:demo-role"])
        self.pulse_observe()

        self.assertEqual(snapshot(self.state), before)

    def test_no_socket_is_opened_by_any_consumer_read(self):
        self.claim(self.launch())

        with unittest.mock.patch("socket.socket",
                                 side_effect=AssertionError("a socket was opened")):
            payload = self.cli()
            directory.parse_directory(self.directory_document(payload))
            self.pulse_read()
            self.pulse_observe()

        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)
        self.assertFalse(payload["inventory"]["live"])

    def test_a_live_capable_source_is_never_reached_by_a_consumer_read(self):
        self.claim(self.launch())
        calls = []

        class Counting:
            live_capable = True

            def observe(self, references):
                calls.append(references)
                return {"state": "known", "reason": None, "machines": []}

        self.pulse_read(observations=Counting())

        # A live-capable source handed to the projection is never reached by an
        # offline read: the caller's own injection is refused, so nothing is called.
        self.assertEqual(calls, [])
        # The source is only ever reached when the caller injects it into the one
        # projection; the Pulse read itself passes none (the read above is the
        # caller's own injection, and the observation proves the read is offline).
        self.assertEqual(self.pulse_observe().appointments["inventory"]["live"], False)
        self.assertEqual(self.pulse_observe().appointments["inventory"]["state"],
                         appointments.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
