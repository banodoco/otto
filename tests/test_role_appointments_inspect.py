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
  RT-2 adapter, the composition-root port and a socket that refuses to open; an
  unavailable or incomplete source renders ``unknown``.
* **The live half is RT-2's contract.**  ``otto.hosts.role_inventory`` is
  exercised over a counting listing: a complete listing reconciles both ways, an
  incomplete one (a stopped walk, or a handle that could not be described), a
  retained unresolved operation, a foreign resource and an ambiguous match are
  read exactly as the retirement policy reads them (RS1.4).
* **Allocation identity, carried and joined.**  A machine is attributed to a row
  by the exact ``(workspace, canonical role, target)`` triple plus the
  ``allocation``/``operation``/``attempt``/``generation`` identity it names; a
  conflicting identity is never attributed, and never disappears (RS1.5).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
# ``otto.hosts.worker_inventory`` reads the AW-3 tree by path, exactly as its own
# proof does; the adapter reuses that one identity convention.
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "deploy" / "aws"))

from driver import OperationRecord, State  # noqa: E402
from driver.model import (  # noqa: E402
    TAG_ATTEMPT,
    TAG_GENERATION,
    TAG_OPERATION,
    Status,
    TaskView,
)

from otto.bootstrap import ports  # noqa: E402
from otto.cli import appointments as appointments_cli  # noqa: E402
from otto.cli import main as otto_main  # noqa: E402
from otto.hosts.role_inventory import Rt2Inventory, Unavailable  # noqa: E402
from otto.hosts.worker_inventory import Coverage, Disposition  # noqa: E402
from otto.runtime import appointments  # noqa: E402
from otto.runtime.launch import claim_role, launch_role  # noqa: E402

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


class CountingListing:
    """RT-2's listing contract, with every call it is asked to make recorded."""

    def __init__(self, tasks=(), *, missing=(), pages=1, complete=True, failure=None):
        self.calls = 0
        self.tasks = list(tasks)
        self.missing = list(missing)
        self.pages = pages
        self.complete = complete
        self.failure = failure

    def __call__(self):
        self.calls += 1
        if self.failure is not None:
            raise self.failure
        return {"tasks": list(self.tasks), "missing": list(self.missing),
                "pages": self.pages, "complete": self.complete}


class CountingObserver:
    """A live-capable observation source that records whether it was called."""

    live_capable = True

    def __init__(self, facts=None):
        self.calls = 0
        self.facts = facts or {"state": "known", "reason": None, "machines": []}

    def observe(self, references):
        self.calls += 1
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

    def run_main(self, *argv):
        """The shipped console path: parser, dispatch, handler and port.

        ``argv`` names the appointments sub-command and its own flags; the
        fixture's state directory, workspace and workspace name are inserted where
        that sub-parser declares them, so the real parser resolves them.
        """
        command, rest = list(argv[:2]), list(argv[2:])
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = otto_main([*command, "--state-dir", str(self.state),
                                    "--workspace", str(self.workspace),
                                    "--workspace-name", "demo-ws", *rest])
            except SystemExit as exc:  # a parser refusal is a status, not a traceback
                status = exc.code
        return status, stdout.getvalue()

    def task(self, resource_id, *, operation_id="", attempt="a1", generation=1,
             status=Status.RUNNING, workspace="demo-ws", started_by=None, tags=None):
        """One provider readback in RT-2's ``TaskView`` shape."""
        recorded = {}
        if operation_id:
            recorded.update({TAG_OPERATION: operation_id, TAG_ATTEMPT: attempt,
                             TAG_GENERATION: str(generation)})
        recorded.update(tags or {})
        return TaskView(resource_id=resource_id, cluster="otto-cluster",
                        task_definition="td", last_status=status,
                        started_by=(started_by if started_by is not None
                                    else f"otto/{workspace}/{operation_id or 'none'}"),
                        tags=recorded)

    def record(self, operation_id, *, attempt="a1", generation=1, workspace="demo-ws",
               task="manager", run="demo-role", task_definition="td", started_by=None,
               state=State.RUNNING, resource_id=""):
        """One durable ledger row in RT-2's ``OperationRecord`` shape."""
        return OperationRecord(
            operation_id=operation_id, attempt_id=attempt, generation=generation,
            workspace=workspace, task=task, run=run, cluster="otto-cluster",
            task_definition=task_definition, fingerprint="fp-" + operation_id,
            client_token="ot-" + operation_id,
            started_by=started_by or f"otto/{workspace}/{operation_id}",
            state=state, resource_id=resource_id)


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
        listing = CountingListing()

        payload = appointments.list_appointments(state_dir=self.state, workspace=self.workspace,
                                                 transport=Rt2Inventory(listing))
        inspected = appointments.inspect_appointment(
            appointment_id, state_dir=self.state, workspace=self.workspace,
            transport=Rt2Inventory(listing))

        self.assertEqual(listing.calls, 0)
        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)
        self.assertEqual(payload["appointments"][0]["host"]["state"], appointments.UNKNOWN)
        self.assertEqual(inspected["row"]["host"]["state"], appointments.UNKNOWN)
        self.assertIn("no host observation source", payload["appointments"][0]["host"]["reason"])

    def test_a_live_capable_source_is_never_called_offline(self):
        self.claim(self.launch())
        observer = CountingObserver({"state": "known", "reason": None, "machines": []})

        payload = self.list(observations=observer)

        self.assertEqual(observer.calls, 0)
        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)
        self.assertIsNone(payload["inventory"]["coverage"])

    def test_the_cli_never_builds_the_adapter_offline(self):
        self.claim(self.launch())
        driver = FakeDriver([self.task("res-1", operation_id="op-1")])
        env = {ports.APPOINTMENTS_CLUSTER_ENV: "cluster-1",
               ports.APPOINTMENTS_LEDGER_ENV: "/tmp/operations.json"}

        with unittest.mock.patch.dict(os.environ, env), \
                unittest.mock.patch("otto.wake.load_ec2_task_driver",
                                    return_value=driver) as load:
            status, output = self.run_main("appointments", "list", "--json")

        self.assertEqual(status, 0)
        # The port is asked for the adapter, which is built -- and never reached,
        # because the caller asked for an offline read (RS1.4).
        load.assert_called_once()
        self.assertEqual(driver.listing.calls, 0)
        self.assertEqual(json.loads(output)["inventory"]["state"], appointments.UNKNOWN)

    def test_no_socket_is_opened_by_an_offline_read(self):
        self.claim(self.launch())

        with unittest.mock.patch("socket.socket", side_effect=AssertionError("a socket was opened")):
            payload = self.list()
            self.inspect(payload["appointments"][0]["appointment_id"])
            self.run_cli(json=True)

        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)

    def test_the_adapter_is_reached_only_when_live_is_asked_for(self):
        appointment_id = self.launch()
        self.claim(appointment_id)
        listing = CountingListing([self.task("res-1")])

        offline = self.list(transport=Rt2Inventory(listing))
        self.assertEqual(listing.calls, 0)
        self.assertEqual(offline["inventory"]["coverage"], None)

        live = self.list(transport=Rt2Inventory(listing), live=True)

        self.assertEqual(listing.calls, 1)
        self.assertEqual(live["inventory"]["state"], "known")
        self.assertEqual(live["inventory"]["coverage"], Coverage.COMPLETE)
        self.assertTrue(live["inventory"]["live"])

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


class LivePortTests(Fixture):
    """The composition root's port: the only thing ``--live`` reaches (RS1.4)."""

    def test_an_unconfigured_inventory_is_none_not_a_silent_success(self):
        self.assertIsNone(ports.runtime_appointments_transport(env={}))
        # A partial configuration is no configuration: no half-wired provider path.
        self.assertIsNone(ports.runtime_appointments_transport(
            env={ports.APPOINTMENTS_CLUSTER_ENV: "cluster-1"}))

    def test_a_configured_inventory_is_the_rt2_adapter_over_the_approved_driver(self):
        driver = FakeDriver([self.task("res-1", operation_id="op-1")])
        env = {ports.APPOINTMENTS_CLUSTER_ENV: "cluster-1",
               ports.APPOINTMENTS_LEDGER_ENV: "/tmp/operations.json",
               ports.APPOINTMENTS_DEPLOY_ROOT_ENV: "/tmp/deploy"}

        with unittest.mock.patch("otto.wake.load_ec2_task_driver", return_value=driver) as load:
            adapter = ports.runtime_appointments_transport(env=env)

        self.assertIsInstance(adapter, Rt2Inventory)
        load.assert_called_once_with(deploy_root="/tmp/deploy",
                                     ledger="/tmp/operations.json",
                                     cluster="cluster-1", env=env)
        facts = adapter.observe([SLOT])
        self.assertEqual(facts["state"], "known")
        self.assertEqual(driver.listing.calls, 1)

    def test_a_driver_that_cannot_be_built_is_explicit_and_names_no_binding(self):
        env = {ports.APPOINTMENTS_CLUSTER_ENV: "cluster-1",
               ports.APPOINTMENTS_LEDGER_ENV: "/tmp/operations.json"}

        with unittest.mock.patch("otto.wake.load_ec2_task_driver",
                                 side_effect=RuntimeError("arn:aws:lambda:eu-west-1:1234:function:fleet")):
            adapter = ports.runtime_appointments_transport(env=env)

        # A configured read that cannot be built is an explicit source, not
        # ``None``: ``--live`` may not read as offline success (RS1.4).
        self.assertIsInstance(adapter, Unavailable)
        facts = adapter.observe([SLOT])
        self.assertEqual(facts["state"], appointments.UNKNOWN)
        self.assertEqual(facts["machines"], [])
        self.assertIn("unavailable", facts["reason"])
        self.assertIn("RuntimeError", facts["reason"])
        self.assertNotIn("arn:aws", facts["reason"])

    def test_the_shipped_cli_reaches_the_configured_adapter_on_live(self):
        self.claim(self.launch())
        driver = FakeDriver([self.task("res-1", operation_id="op-1")],
                            records=[self.record("op-1", resource_id="res-1")])
        env = {ports.APPOINTMENTS_CLUSTER_ENV: "cluster-1",
               ports.APPOINTMENTS_LEDGER_ENV: "/tmp/operations.json"}

        with unittest.mock.patch.dict(os.environ, env), \
                unittest.mock.patch("otto.wake.load_ec2_task_driver", return_value=driver):
            status, output = self.run_main("appointments", "list", "--live", "--json")

        self.assertEqual(status, 0)
        payload = json.loads(output)
        self.assertEqual(driver.listing.calls, 1)
        self.assertEqual(payload["inventory"]["state"], "known")
        self.assertEqual(payload["inventory"]["coverage"], Coverage.COMPLETE)
        self.assertEqual(len(payload["machines"]), 1)
        self.assertEqual(payload["machines"][0]["disposition"], Disposition.RECONCILED)

    def test_the_shipped_cli_makes_no_provider_call_without_live(self):
        self.claim(self.launch())
        driver = FakeDriver([self.task("res-1", operation_id="op-1")])
        env = {ports.APPOINTMENTS_CLUSTER_ENV: "cluster-1",
               ports.APPOINTMENTS_LEDGER_ENV: "/tmp/operations.json"}

        with unittest.mock.patch.dict(os.environ, env), \
                unittest.mock.patch("otto.wake.load_ec2_task_driver", return_value=driver):
            status, output = self.run_main("appointments", "list", "--json")

        payload = json.loads(output)
        self.assertEqual(status, 0)
        self.assertEqual(driver.listing.calls, 0)
        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)
        self.assertFalse(payload["inventory"]["live"])


# --------------------------------------------------------------------------- #
# RT-2's listing contract: the live half, exercised on counting fixtures
# --------------------------------------------------------------------------- #
MACHINE_A = {"machine": "i-0a", "state": "running", "workspace": "w", "role": "manager",
             "target": "a"}
MACHINE_B = {"machine": "i-0b", "state": "running", "workspace": "w", "role": "manager",
             "target": "b"}


class FakeLedger:
    """The durable operation ledger, read-only, over injected rows."""

    def __init__(self, records=()):
        self._records = tuple(records)

    def rows(self):
        return self._records


class FakeDriver:
    """The approved RT-2 readback seam: one listing callable and its ledger."""

    def __init__(self, tasks=(), *, records=(), missing=(), pages=1, complete=True,
                 failure=None):
        self.listing = CountingListing(tasks, missing=missing, pages=pages,
                                       complete=complete, failure=failure)
        self.ledger = FakeLedger(records)

    def list_tasks(self):
        return self.listing()


class Rt2InventoryTests(Fixture):
    """The read-only adapter over RT-2's own listing and ledger (RS1.4)."""

    def test_a_complete_listing_reconciles_both_directions(self):
        listing = CountingListing([self.task("res-1", operation_id="op-1")],
                                  pages=5)
        adapter = Rt2Inventory(listing, records=[self.record("op-1", resource_id="res-1")])

        facts = adapter.observe([SLOT])

        self.assertEqual(listing.calls, 1)
        self.assertEqual(facts["state"], "known")
        self.assertIsNone(facts["reason"])
        self.assertEqual(facts["coverage"], Coverage.COMPLETE)
        self.assertEqual(facts["pages"], 5)
        self.assertEqual(facts["references"], [SLOT])
        machine = facts["machines"][0]
        self.assertEqual(machine["machine"], "res-1")
        self.assertEqual(machine["state"], "running")
        self.assertEqual(machine["disposition"], Disposition.RECONCILED)
        # The workspace comes from the resource's own marker; role and target are
        # never invented for a resource that does not name them (RS1.5).
        self.assertEqual(machine["workspace"], "demo-ws")
        self.assertNotIn("role", machine)

    def test_a_listing_that_stopped_early_is_incomplete_not_short(self):
        adapter = Rt2Inventory(CountingListing([self.task("res-1")], complete=False))

        facts = adapter.observe([SLOT])

        self.assertEqual(facts["state"], appointments.UNKNOWN)
        self.assertEqual(facts["coverage"], Coverage.INCOMPLETE)
        self.assertIn("no machine may be called absent", facts["reason"])
        self.assertIn("stopped before the provider ran out of pages", facts["reason"])

    def test_a_handle_that_could_not_be_described_is_incomplete(self):
        adapter = Rt2Inventory(CountingListing([self.task("res-1")],
                                               missing=["arn:aws:ecs:task/undescribed"]))

        facts = adapter.observe([SLOT])

        self.assertEqual(facts["state"], appointments.UNKNOWN)
        self.assertIn("1 handle(s) could not be described", facts["reason"])
        # The handle itself never reaches a payload: counts only.
        self.assertNotIn("undescribed", facts["reason"])

    def test_a_retained_unresolved_operation_is_surfaced_and_never_resent(self):
        listing = CountingListing([], pages=2)
        adapter = Rt2Inventory(listing, records=[self.record("op-lost", state=State.INTENT)])

        facts = adapter.observe([SLOT])

        self.assertEqual(facts["state"], "known")
        self.assertEqual(facts["counts"]["unresolved"], 1)
        self.assertEqual(listing.calls, 1)  # never re-sent, never re-read

    def test_a_foreign_resource_is_quarantined_and_an_orphan_is_named(self):
        foreign = self.task("res-foreign", started_by="someone-else/job")
        orphan = self.task("res-orphan", operation_id="op-gone")

        facts = Rt2Inventory(CountingListing([foreign, orphan])).observe([SLOT])

        dispositions = {machine["machine"]: machine["disposition"]
                        for machine in facts["machines"]}
        self.assertEqual(dispositions["res-foreign"], Disposition.FOREIGN)
        self.assertEqual(dispositions["res-orphan"], Disposition.CANDIDATE_ORPHAN)
        self.assertEqual(facts["counts"]["foreign"], 1)
        self.assertEqual(facts["counts"]["candidate_orphans"], 1)

    def test_a_row_the_provider_reports_gone_is_reconciled_not_an_orphan(self):
        task = self.task("res-1", operation_id="op-1", status=Status.STOPPED)
        record = self.record("op-1", resource_id="res-1", state=State.STOPPED)

        facts = Rt2Inventory(CountingListing([task]), records=[record]).observe([SLOT])

        machine = facts["machines"][0]
        self.assertEqual(facts["counts"]["candidate_orphans"], 0)
        self.assertEqual(machine["disposition"], Disposition.RECONCILED)
        self.assertEqual(machine["job"], "complete")

    def test_two_resources_for_one_identity_are_ambiguous_not_a_pick(self):
        first = self.task("res-1", operation_id="op-1")
        second = self.task("res-2", operation_id="op-1")
        record = self.record("op-1", resource_id="")

        facts = Rt2Inventory(CountingListing([first, second]), records=[record]).observe([SLOT])

        self.assertEqual(facts["state"], "known")
        self.assertEqual(sorted(machine["machine"] for machine in facts["machines"]),
                         ["res-1", "res-2"])
        self.assertEqual(facts["counts"]["ambiguous"], 1)

    def test_a_listing_that_cannot_be_read_is_unknown_never_empty(self):
        adapter = Rt2Inventory(CountingListing(failure=RuntimeError("no credentials")))

        facts = adapter.observe([SLOT])

        self.assertEqual(facts["state"], appointments.UNKNOWN)
        self.assertIn("RuntimeError", facts["reason"])
        self.assertIn("could not be read", facts["reason"])

    def test_a_listing_that_is_not_a_listing_is_unknown(self):
        facts = Rt2Inventory(lambda: ["not", "a", "listing"]).observe([SLOT])

        self.assertEqual(facts["state"], appointments.UNKNOWN)
        self.assertIn("not a listing object", facts["reason"])

    def test_the_adapter_satisfies_the_observation_seam_and_writes_nothing(self):
        listing = CountingListing([self.task("res-1", operation_id="op-1")])
        adapter = Rt2Inventory(listing, records=[self.record("op-1", resource_id="res-1")])

        before = snapshot(self.state)
        facts = adapter.observe([SLOT])

        self.assertIsInstance(adapter, appointments.HostObservations)
        self.assertEqual(facts["references"], [SLOT])
        # No sweep state is persisted: the adapter is a reader, not a coordinator.
        self.assertEqual(snapshot(self.state), before)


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

    def write_identity(self, **fields):
        """Rewrite the record with exactly the identity fields a test declares.

        The base record declares an attempt (``**Attempt:** 1``) the projection
        reads as the attempt identity; a test about one identity field starts from
        a record that declares none, so the field under test is the only claim.
        """
        self.write_record(RECORD.replace("**Attempt:** 1\n", "") +
                          "".join(f"**{name.title()}:** {value}\n"
                                  for name, value in fields.items()))

    def machine(self, **identity):
        """One machine for this fixture's slot, carrying ``identity``."""
        return {"machine": "i-0abc1234def56789a", "state": "running", "workspace": "demo-ws",
                "role": "manager", "target": "demo-role", "job": "running", **identity}

    def test_a_machine_is_joined_by_its_operation_identity(self):
        self.claim(self.launch())
        self.write_identity(operation="op-1")

        payload = self.list(observations=Fixed(
            state="known", machines=[self.machine(operation="op-1")]))
        row = payload["appointments"][0]

        self.assertEqual(row["host"]["state"], "running")
        self.assertEqual(payload["machines"], [])  # attributed, so not provider-only
        # The identity travels opaquely, on the row and on its host (RS1.6), and a
        # machine observation with no RT-2 disposition is an unknown disposition.
        self.assertEqual(row["identity"]["operation"],
                         appointments.opaque_reference("operation", "op-1"))
        self.assertEqual(row["host"]["identity"], row["identity"])
        self.assertNotIn("op-1", appointments.appointments_json(payload))
        self.assertNotIn("op-1", appointments.render_list(payload))

    def test_a_machine_whose_operation_differs_is_not_attributed_and_stays_visible(self):
        self.claim(self.launch())
        self.write_identity(operation="op-1")
        other = self.machine(operation="op-2")

        payload = self.list(observations=Fixed(state="known", machines=[other]))
        row = payload["appointments"][0]

        # Not this row's machine -- but it never disappears.
        self.assertEqual(row["host"]["state"], appointments.ABSENT)
        self.assertIsNone(row["host"]["identity"])
        self.assertEqual(len(payload["machines"]), 1)
        observed = payload["machines"][0]
        self.assertEqual(observed["identity"]["operation"],
                         appointments.opaque_reference("operation", "op-2"))
        self.assertEqual(observed["disposition"], appointments.UNKNOWN)
        self.assertNotIn("op-2", appointments.render_list(payload))

    def test_a_predecessor_generation_is_not_the_successor_s_machine(self):
        self.claim(self.launch())
        self.write_identity(generation=2)
        predecessor = self.machine(generation=1)

        payload = self.list(observations=Fixed(state="known", machines=[predecessor]))
        row = payload["appointments"][0]

        self.assertEqual(row["identity"]["generation"], 2)
        self.assertEqual(row["host"]["state"], appointments.ABSENT)
        # The predecessor's machine never disappears: it is provider-only evidence.
        self.assertEqual(len(payload["machines"]), 1)
        self.assertEqual(payload["machines"][0]["identity"]["generation"], 1)

    def test_a_machine_of_the_declared_generation_is_attributed(self):
        self.claim(self.launch())
        self.write_identity(generation=2)

        payload = self.list(observations=Fixed(
            state="known", machines=[self.machine(generation=2)]))
        row = payload["appointments"][0]

        self.assertEqual(row["host"]["state"], "running")
        self.assertEqual(payload["machines"], [])
        self.assertEqual(row["host"]["identity"]["generation"], 2)

    def test_the_custody_generation_is_not_compared_with_a_launch_generation(self):
        appointment_id = self.launch()
        self.claim(appointment_id)  # custody generation 1

        # The record declares no launch generation, so the machine's own
        # generation is evidence, not a conflict: the two count different fences.
        payload = self.list(observations=Fixed(
            state="known", machines=[self.machine(generation=7)]))
        row = payload["appointments"][0]

        self.assertEqual(row["custody"]["generation"], 1)
        self.assertEqual(row["host"]["state"], "running")
        self.assertIsNone(row["identity"]["generation"])

    def test_an_identity_only_one_side_names_is_not_a_conflict(self):
        self.claim(self.launch())
        self.write_identity()  # the record declares no identity at all

        # The machine names one: the triple still joins them, exactly as before
        # this revision -- an unnamed field is not a wildcard, and not a refusal.
        payload = self.list(observations=Fixed(
            state="known", machines=[self.machine(operation="op-1", attempt="a9",
                                                 generation=7, allocation={"route": "aws"})]))
        row = payload["appointments"][0]

        self.assertEqual(row["host"]["state"], "running")
        self.assertEqual(payload["machines"], [])
        self.assertIsNone(row["identity"]["operation"])
        self.assertEqual(row["host"]["identity"]["operation"],
                         appointments.opaque_reference("operation", "op-1"))
        self.assertEqual(row["host"]["identity"]["generation"], 7)
        self.assertEqual(row["host"]["identity"]["allocation"],
                         appointments.opaque_reference(
                             "alloc", json.dumps({"route": "aws"}, sort_keys=True)))

    def test_the_allocation_reference_is_the_identity_both_sides_compare(self):
        self.claim(self.launch())
        document = json.loads((self.state / "appointments.json").read_text(encoding="utf-8"))
        allocation = {"route": "aws", "model": "m"}
        for record in document["appointments"].values():
            record["allocation"] = allocation
        (self.state / "appointments.json").write_text(json.dumps(document), encoding="utf-8")

        payload = self.list(observations=Fixed(
            state="known", machines=[self.machine(allocation=allocation)]))
        row = payload["appointments"][0]

        self.assertEqual(row["host"]["state"], "running")
        self.assertEqual(row["identity"]["allocation"],
                         appointments.opaque_reference(
                             "alloc", json.dumps(allocation, sort_keys=True)))
        self.assertEqual(row["host"]["identity"]["allocation"],
                         row["identity"]["allocation"])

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
        listing = CountingListing([self.task("res-1")])

        payload = self.list(observations=Rt2Inventory(listing))

        self.assertEqual(listing.calls, 0)
        self.assertEqual(payload["inventory"]["state"], appointments.UNKNOWN)
        self.assertEqual(payload["machines"], [])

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
