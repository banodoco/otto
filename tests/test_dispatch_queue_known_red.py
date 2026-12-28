"""R.1: an expired known-red entry reaches the repair owner's queue
through the ordinary `otto task queue` command path.

Acceptance reads the workspace-declared known-red register through its
registered rule. The ordinary queue must read the same register the
same way: nothing is supplied to the queue builder by hand here.
Run: python3 -m unittest discover -s tests -p test_dispatch_queue_known_red.py
"""
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import replace

from otto.cli import _parser, _task_queue_dispatch
from otto.config import load_workspace
from otto.packs.delivery.dispatch_known_red import KnownRedObservation, entry_from_mapping, evaluate_known_red
from test_dispatch_commands import Fixture, raw_commands
from test_dispatch_events import CASES, TASK

STEWARD = "actor:alpha/orchestrator/session-orch-a/g1"
REPAIR_OWNER = "role:build-owner"

MANIFEST = """
version = 1
[bindings]
source = "transitions/dispatch/manifest.toml"
cards = "fixture.cards"
actors = "fixture.actors"
authority = "fixture.authority"
boards = "fixture.boards"
proofs = "fixture.proofs"
[scope]
source = "transitions/dispatch/manifest.toml"
workspace = "workspace:fixture"
release_lane_relation = "includes-lane"
lane_project_relation = "includes-project"
task_owner_binding = "fixture.owner"
[[forms]]
id = "reserved"
source = "transitions/dispatch/manifest.toml"
board_type = "RESERVE"
event_kind = "reserved"
schema = "dispatch.reserved-form"
formatter = "dispatch.reserved-format"
[[statuses]]
id = "unheld"
source = "transitions/dispatch/manifest.toml"
terminal = false
next_mover = "dispatch.context-mover"
charge = "dispatch.context-charge"
[[statuses]]
id = "unstarted"
source = "transitions/dispatch/manifest.toml"
terminal = false
next_mover = "dispatch.context-mover"
charge = "dispatch.context-charge"
[[moves]]
id = "reserve"
source = "transitions/dispatch/manifest.toml"
event = "reserved"
from = ["unheld"]
to = "unstarted"
guard = "dispatch.move-authorized"
[readiness]
source = "transitions/dispatch/manifest.toml"
rules = []
condition_decision = "condition-confirmed"
[[decision_kinds]]
id = "condition-confirmed"
source = "transitions/dispatch/manifest.toml"
resolver = "dispatch.condition-confirmed"
allowed_gate_ids = ["readiness/manual-1"]
authority = "dispatch.condition-authority"
[[decision_kinds]]
id = "known-red"
source = "transitions/dispatch/manifest.toml"
resolver = "dispatch.known-red"
allowed_gate_ids = ["proof-result/fixture/one"]
authority = "fixture.command-authority"
[known_red]
source = "transitions/dispatch/manifest.toml"
record_binding = "fixture.known-red"
steward = "actor:alpha/orchestrator/session-orch-a/g1"
matcher = "dispatch.known-red"
[[signals]]
id = "known-red-expired"
source = "transitions/dispatch/manifest.toml"
predicate = "dispatch.known-red-expired-predicate"
subject_key = "dispatch.task-subject"
owner = "role:build-owner"
clear = "dispatch.known-red-repaired"
action = "repair-known-red"
[signals.due]
seconds = 3600
[[signals]]
id = "projection-stale"
source = "transitions/dispatch/manifest.toml"
predicate = "dispatch.projection-stale-predicate"
subject_key = "dispatch.task-subject"
owner = "records-owner"
clear = "dispatch.projection-regenerated"
action = "regenerate-projection"
[signals.due]
seconds = 3600
[[signals]]
id = "task-start"
source = "transitions/dispatch/manifest.toml"
predicate = "dispatch.task-start-predicate"
subject_key = "dispatch.task-subject"
owner = "dispatcher"
clear = "dispatch.task-started"
action = "admit-ready-work"
[signals.due]
seconds = 3600
[[signals]]
id = "owner-task-start"
source = "transitions/dispatch/manifest.toml"
predicate = "dispatch.owner-task-start-predicate"
subject_key = "dispatch.task-subject"
owner = "owner"
clear = "dispatch.owner-task-started"
action = "start-owner-task"
[signals.due]
seconds = 3600
[[obligations]]
id = "known-red-expiry-duty"
source = "transitions/dispatch/manifest.toml"
signal = "known-red-expired"
owner = "role:build-owner"
clear = "dispatch.known-red-repaired"
action = "repair-known-red"
escalation = []
[obligations.due]
seconds = 3600
[[obligations]]
id = "projection-stale-duty"
source = "transitions/dispatch/manifest.toml"
signal = "projection-stale"
owner = "records-owner"
clear = "dispatch.projection-regenerated"
action = "regenerate-projection"
escalation = []
[obligations.due]
seconds = 3600
[[obligations]]
id = "task-start-duty"
source = "transitions/dispatch/manifest.toml"
signal = "task-start"
owner = "dispatcher"
clear = "dispatch.task-started"
action = "admit-ready-work"
escalation = []
[obligations.due]
seconds = 3600
[[obligations]]
id = "owner-task-start-duty"
source = "transitions/dispatch/manifest.toml"
signal = "owner-task-start"
owner = "owner"
clear = "dispatch.owner-task-started"
action = "start-owner-task"
escalation = []
[obligations.due]
seconds = 3600
"""


class OrdinaryQueueKnownRedTests(unittest.TestCase):
    def accepted_fixture(self):
        """Real accept under a covering known-red entry (test order as J02).

        Returns (fixture, entry, run_key). The entry reaches acceptance
        only through the fixture's registered `fixture.known-red` rule,
        exactly as a workspace register reader supplies it.
        """
        case = CASES["J02"]
        raw = raw_commands()
        raw["decision_kinds"].append({
            "id": "known-red", "source": "fixture/dispatch/manifest.toml",
            "resolver": "dispatch.known-red",
            "allowed_gate_ids": ["proof-result/fixture/one"],
            "authority": "fixture.command-authority"})
        raw["known_red"] = {
            "source": "fixture/dispatch/manifest.toml",
            "record_binding": "fixture.known-red",
            "steward": STEWARD, "matcher": "dispatch.known-red"}
        fixture = Fixture(self, raw=raw)
        fixture.history(red=True)
        refused = fixture.accept()
        self.assertFalse(refused.ok)
        self.assertEqual([g.code for g in refused.findings], ["proof-result"])
        entry_raw = deepcopy(case["input"]["entry"])
        entry_raw["bindings"] = [{"task": TASK,
                                  "gate": "proof-result/fixture/one",
                                  "candidate_sha": "a" * 40}]
        entry = entry_from_mapping(entry_raw)
        run_key = ("fixture/one", "c7", 1)
        fixture.runs[run_key] = replace(
            fixture.runs[run_key], check_id="windows-install",
            failure_signature="install-old-signature",
            failures=("test_install_old",))
        fixture.known_red = {"entries": (entry,),
                             "authorized_deciders": (entry.decider,)}
        accepted = fixture.accept()
        self.assertTrue(accepted.ok, accepted.missing)
        self.assertEqual(accepted.findings, ())
        return fixture, entry, run_key

    def queue_workspace(self, fixture):
        """Declare the same register binding on disk for the ordinary
        command path (`otto task queue` loads it from the workspace)."""
        root = fixture.rig.root
        manifest_path = root / "transitions/dispatch/manifest.toml"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(MANIFEST)
        config_path = root / "otto.toml"
        config_path.write_text(
            config_path.read_text()
            + '[boards.types]\nRESERVE = "Reserve an attempt.\\n@body-fields: payload"\n'
            + '[dispatch]\nmanifest = "transitions/dispatch/manifest.toml"\n')
        return load_workspace(root)

    def queue_json(self, workspace, at, owed_by=REPAIR_OWNER):
        args = _parser().parse_args(
            ["task", "queue", "--at", at, "--owed-by", owed_by, "--json"])
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = _task_queue_dispatch(args, workspace)
        return code, out.getvalue(), err.getvalue()

    def test_expired_entry_opens_repair_owner_duty_on_ordinary_queue(self):
        case = CASES["J02"]
        before_at, expiry_at = case["input"]["times"]
        fixture, entry, run_key = self.accepted_fixture()
        workspace = self.queue_workspace(fixture)

        # The observed test result itself stays red; the covering entry
        # passes only its named gate before expiry.
        self.assertTrue(fixture.runs[run_key].red)
        observation = KnownRedObservation(
            "fixture/one", "windows-install", ("test_install_old",),
            "install-old-signature", TASK, "proof-result/fixture/one",
            candidate_sha="a" * 40)
        before = evaluate_known_red(
            (entry,), observation, now=before_at, steward=entry.steward,
            authorized_deciders=(entry.decider,))
        self.assertTrue(before.satisfied)
        self.assertEqual(before.entry_ids, ("KR-1",))
        self.assertEqual(before.test_result, "red")

        # Advance the clock to the exact expiry instant and read the
        # repair owner's queue through the ordinary command path. No
        # entry is supplied to the queue builder by hand.
        code, out, err = self.queue_json(workspace, expiry_at)
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        entries = payload["entries"]
        self.assertEqual(len(entries), 1)
        duty = entries[0]
        self.assertEqual(duty["obligation_id"], "known-red:KR-1:expired")
        self.assertEqual(duty["owner_role"], REPAIR_OWNER)
        self.assertEqual(duty["owner_role"], entry.repair_owner)
        self.assertNotEqual(duty["owner_role"], STEWARD)
        self.assertEqual(duty["opened_at"], entry.expires_at.isoformat())
        self.assertIsNone(duty["escalated_from"])

    def test_invalid_register_is_refused_never_treated_as_empty(self):
        fixture, entry, _run_key = self.accepted_fixture()
        workspace = self.queue_workspace(fixture)
        # The registered rule now returns a register without its
        # verified deciders: unknown/invalid, so the queue refuses.
        fixture.known_red = {"entries": (entry,)}
        code, out, err = self.queue_json(
            workspace, CASES["J02"]["input"]["times"][1])
        self.assertEqual(code, 1)
        self.assertIn("known-red", err)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
