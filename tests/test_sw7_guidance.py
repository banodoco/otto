"""Source-only delivery examples. All messages and dispatch observations are fixtures."""
from dataclasses import replace
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from otto.packs.boards import boards
from otto.packs.delivery import delivery
from otto.config import load_skill_config, load_workspace
from otto.ids import RecordRef
from otto.records import load_records
from otto.skills.builder import expected_packages
from otto.skills.documents import read_document
from otto.templates import create_project
from test_boards import FakeTransport, comment, issue
from test_dispatch_admission import Rig, admitted, card
from test_dispatch_events import CASES, TASK


with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    from check_review_limits import parse as review_limits


PROCEDURE = "otto:workstreams/release-lane-delivery"
DECLARATION = """version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[kinds.project]
name = "projects"
folder = "projects"
"""


class DeliveryGuidanceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        (self.root / "projects").mkdir()
        declarations = (delivery.RESOURCES / "declarations.toml").read_text()
        (self.root / "otto.toml").write_text(DECLARATION + declarations)
        # No organisation is declared here, so name the roles this fixture builds.
        self.config = replace(load_skill_config(self.root), activation=frozenset({
            "otto:roles/leader", "otto:roles/orchestrator"}))
        self.guide = read_document(self.root, self.config, PROCEDURE).body

    def test_generated_roles_reach_the_shared_checks(self):
        packages = expected_packages(self.root, self.config)
        for role, anchor in (("leader", "lead-check-in"), ("orchestrator", "lane-check-in")):
            skill, _ = packages[f"otto-{role}"]
            self.assertIn(f"(repo/guidance/workstreams/release-lane-delivery.md#{anchor})", skill)
            self.assertIn(f"({PROCEDURE})", skill)
        for target in ("check-in.md#report-by-role", "coordination.md#message-routing",
                       "packet-dispatch.md#check-the-assignment-before-dispatch"):
            self.assertIn(f"({target})", self.guide)

    def test_generated_records_and_repeat_preserve_authority_boundaries(self):
        workspace = load_workspace(self.root)
        projects = ("import", "docs")
        for project in projects:
            create_project(workspace, project)
        pack = self.root / "projects/import"
        inputs, tasks = pack / "inputs.md", pack / "tasks.md"
        inputs.write_text("**Review rounds:** RS1 and R, one round each (owner decision).\n")
        tasks.write_text(
            "| RS1 Contract, one round | S | — | Read | Report | [x] [HOLD 1/1]"
            "(https://github.com/banodoco/otto/issues/1#issuecomment-2) rounds used: 1 of 1 |\n"
            "| R Final, one round | S | RS1 | Read | Report | [ ] rounds used: 0 of 1 |\n")
        before = {p: p.read_bytes() for p in pack.iterdir() if p.is_file()}

        # Exercise the composer's actual substitutions and Markdown reader without
        # applying setup, changing a workspace pin or creating a Git repository.
        def render():
            current = load_workspace(self.root)
            return delivery._new_records(
                current, load_records(current), self.root / "stage",
                RecordRef("release", "next"), RecordRef("lane", "client"),
                tuple(RecordRef("project", p) for p in projects))

        batch, files = render()
        self.assertEqual(set(files), {"releases/next.md", "releases/next/briefs/client.md"})
        records = {str(r.ref): r for r in batch.records}
        self.assertEqual(records["release:next"].fields, {
            "Release": "next", "Status": "queued", "Owner": "not assigned",
            "Release lead": "not assigned"})
        self.assertEqual(records["lane:client"].fields, {
            "Lane": "client", "Release": "release:next", "Status": "queued",
            "Orchestrator": "not assigned", "Dispatcher": "not assigned"})
        self.assertEqual([(str(r.source), r.kind, str(r.target), r.role) for r in batch.relationships], [
            ("release:next", "has-lane", "lane:client", "delivery"),
            ("lane:client", "includes-project", "project:import", "included"),
            ("lane:client", "includes-project", "project:docs", "included")])
        self.assertIn(b"No owner GO, active custody or publication authority", files["releases/next.md"])
        self.assertIn(b"No active assignment, owner GO, host, board or custody",
                      files["releases/next/briefs/client.md"])
        for path, data in files.items():
            text = data.decode()
            self.assertNotIn("$", text)
            self.assertIn(f"otto guidance show {PROCEDURE}", text)
            self.assertIn("no schedule", text)
            self.assertNotRegex(text, r"(?im)rrule=|^\s*(?:cron|checkin|schedule)\s*[:=]")
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        _, repeat = render()
        self.assertEqual(repeat, files)
        self.assertEqual({p: p.read_bytes() for p in pack.iterdir() if p.is_file()}, before)
        self.assertEqual(review_limits(inputs.read_text(), tasks.read_text()),
                         {"RS1": (1, 1), "R": (0, 1)})

    def test_quiet_lane_keeps_the_running_attempt(self):
        self.assertIn("Send no request", self.guide.split("#### Quiet lane")[1].split("####")[0])
        rig = Rig(self, [card()])
        rig.set_events(CASES["E01"]["input"]["events"][:2])
        for _ in range(2):
            snapshot = rig.snapshot()
            task = snapshot.tasks[TASK]
            self.assertEqual((task.state, task.attempt), ("active", "reserve-a1"))
            self.assertEqual(admitted(rig.plan(snapshot=snapshot)), [])
        self.assertEqual(rig.world.posts, [])
        self.assertEqual(rig.sent, [])

    def test_overdue_reply_is_addressed_once_and_reread_is_quiet(self):
        example = self.guide.split("#### Overdue dependency")[1].split("####")[0]
        reply, = re.findall(r"```text\n(.*?)```", example, re.S)
        original = boards.BoardMessage(
            "example", "664138a6-17a6-4d93-b697-60193b94a258",
            "client-orchestrator", "data-orchestrator", "REQUEST", None,
            "Please supply the schema landing.", "example-client", "example-data")
        comments = [comment(10, boards.format_message(original)), comment(11, reply)]
        transport = FakeTransport({1: issue(1, 2)}, {1: comments})
        reader = boards.ConditionalBoardReader(transport, scope="fixture")
        route = dict(repository="fixture/example", root_issue=1, run="example",
                     recipient_role="data-orchestrator", recipient_session="example-data")
        first = boards.read_board(reader, scan={1: 10}, **route)
        follow_up, = first.messages
        self.assertEqual(follow_up.classification, boards.ACTIONABLE)
        self.assertEqual(follow_up.message.message_type, "REQUEST")
        self.assertEqual(follow_up.message.from_session, original.from_session)
        self.assertEqual(follow_up.message.reply_to, original.message_id)
        self.assertNotEqual(follow_up.logical_id, original.message_id)
        again = boards.read_board(reader, scan=first.proposed_scan, **route)
        self.assertEqual(again.messages, ())
        self.assertIn("still no answer", example)
        self.assertIn("independent documentation project under its existing grant", example)
        self.assertIn("the wait remains", example)
        self.assertIn("Lead verifies", example)

    def test_blocked_holder_and_ready_sibling_survive_reconciliation(self):
        sibling = "task:beta/B-1"
        rig = Rig(self, [card(), card(sibling, row_order=1)])
        events = CASES["E01"]["input"]["events"][:3]
        rig.set_events(events)
        for _ in range(2):
            snapshot = rig.snapshot()
            held = snapshot.tasks[TASK]
            self.assertEqual((held.state, held.attempt, held.holder.ref),
                             ("blocked", "reserve-a1", events[0]["data"]["holder"]))
            self.assertEqual(admitted(rig.plan(snapshot=snapshot)), [sibling])
            self.assertIsNone(snapshot.tasks[sibling].holder)
            self.assertEqual([e.kind for e in snapshot.events], ["reserved", "started", "blocked"])
        self.assertEqual(rig.world.posts, [])
        self.assertEqual(rig.sent, [])
