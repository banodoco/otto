"""SW-8 source rehearsal. Disposable workspaces, fixture transports, no host."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
import re
from runpy import run_path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

from otto import boards, cli, delivery
from otto.config import load_workspace
from otto.declarations import StateRead
from otto.hosts.schedule import plan_schedule
from otto.skills.documents import read_document
from otto.transitions import invoke
from otto.views import load_views
from test_boards import comment
from test_delivery_qualification import PUBLICATION, coverage
from test_dispatch_admission import DISPATCHER, HOLDER, ORCH, WORKER2, admitted, card
from test_dispatch_commands import Fixture, FIXTURES, ORCHESTRATOR
from test_dispatch_events import (CASES, EXTRA, FakeProofs, NativeTransport, REPO, RUN, TASK,
                                  capacity_receipt)
import test_sw5_release as software

SOURCE = Path(__file__).resolve().parents[1]
PROJECTS = ("organisation-templates", "software-development-template")
SIBLING = "task:beta/B-1"


class AdoptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Path(cls.enterClassContext(TemporaryDirectory())).resolve()
        cls.root = cls.repo / "dev"
        # Include the targets of Otto dev's relative links. Never inherit
        # ignored skills, host state or an untracked supporting document.
        paths = subprocess.check_output(
            ["git", "ls-files", "-z", "dev", "guidance", "otto", "templates",
             "docs", "scripts", "tests", ".github/workflows", "*.md"], cwd=SOURCE, text=True)
        for name in paths.rstrip("\0").split("\0"):
            src = SOURCE / name
            if name == "dev/delivery.py" and not src.exists():
                continue
            dst = cls.repo / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        subprocess.run(["git", "init", "-q", str(cls.repo)], check=True)
        cls.skills = cls.root / ".generated/skills"
        cls.before = cls.records()
        cls.otto("skills", "build")

    @classmethod
    def records(cls):
        return {p.relative_to(cls.root): p.read_bytes() for p in cls.root.rglob("*")
                if p.is_file() and ".generated" not in p.parts}

    @classmethod
    def otto(cls, *args, expected=0):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = cli.main(["--root", str(cls.root), *args])
        if code != expected:
            raise AssertionError(f"otto {args} exited {code}\n{output.getvalue()}")
        return output.getvalue()

    def role(self, name):
        return (self.skills / f"otto-{name}/SKILL.md").read_text()

    def guide(self, identity):
        return read_document(self.root, load_workspace(self.root).skill_config, identity).body

    def test_setup_preview_and_repeat_leave_no_record_or_view_changes(self):
        self.assertFalse((SOURCE / "dev/delivery.py").exists())
        workspace = load_workspace(self.root)
        self.assertIsNone(workspace.config.adapters)
        self.assertTrue(all("delivery.py" not in p.read_text()
                            for p in self.skills.glob("*/SKILL.md")))
        config = tomllib.loads((self.root / "otto.toml").read_text())
        self.assertFalse({"adapters", "checks", "views", "transitions"} & config.keys())
        self.assertEqual(config["delivery"], {
            "planning_ref": "refs/heads/main",
            "planning_origins": ["https://github.com/banodoco/otto.git", "https://github.com/banodoco/otto"]})
        # The dev pin can advance independently of the archived M2 publication.
        # Check the disposable copy and the offline preview against the checkout.
        pin = tomllib.loads((SOURCE / "dev/otto.toml").read_text())["otto"]
        self.assertEqual(config["otto"], pin)
        with patch.object(cli, "_verify_release_pin") as verify:
            preview = delivery.delivery_setup(
                self.repo, self.root, release="organisations", lane="templates", projects=PROJECTS,
                owner="README.md", intake="agent/triage.md", candidate=True, **config["delivery"])
        # Delivery observes the package and setup rechecks it before previewing.
        self.assertEqual(verify.call_args_list, [call(pin["commit"], pin["tag"])] * 2)
        self.assertEqual(preview["refusals"], [])
        self.assertEqual(preview["effects"], [])
        self.assertEqual(preview["package"]["declared_pin"], pin)
        self.assertEqual(preview["package"]["verified_tag_commit"], pin["commit"])
        self.assertEqual(preview["package"]["qualification"], "candidate")
        views, errors = load_views(workspace)
        self.assertEqual(errors, [])
        self.assertEqual([v.name for v in views], ["now"])
        for _ in range(2):
            self.otto("views", "generate")
            self.otto("check")
            self.assertEqual(self.records(), self.before)

    def test_refuse_missing_claims_on_the_copy(self):
        release = self.root / "releases/workspace-delivery.md"
        original = release.read_text()
        try:
            # Reproduce RD-7's loss on the actual master. The repository
            # coverage check also requires the two Otto publication claims.
            for gate, claim in PUBLICATION.items():
                release.write_text(re.sub(rf"(?m)^\| {gate} \| {claim} .*\n", "", original))
                with self.assertRaisesRegex(ValueError, "missing required " + claim):
                    coverage(release.read_text())
            release.write_text(re.sub(r"(?m)^\| M2 \| candidate-build .*\n", "", original))
            output = self.otto("check", expected=1)
            self.assertIn("delivery-qualification-policy", output)
            self.assertIn("missing required candidate-build", output)
        finally:
            release.write_text(original)

    def test_software_release_and_separate_publication_receipt(self):
        # Reuse SW-5's two releases, project, authority and receipt venue.
        # Add the populated dev records and use its actual relations and pin.
        # Only this sandbox opts into the candidate's new release headers.
        demo = software.ReleaseTests()
        self.addCleanup(demo.doCleanups)
        demo.setUp()
        shutil.copytree(self.root, demo.root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".generated"))
        schema = (delivery.RESOURCES / "declarations.toml").read_text()
        fields = schema.split("[kinds.release.fields]")[1].split("[kinds.lane]")[0]
        with (demo.root / "otto.toml").open("a") as declaration:
            declaration.write("\n[kinds.release.fields]" + fields)
            declaration.write("\n[adapters]\nmodule = \"binding.py\"\n"
                              "[transitions]\nregister = \"commands\"\n[checks]\nregister = \"checks\"\n")
        demo.workspace = load_workspace(demo.root)
        demo.workspace._module.decisions[software.REF] = StateRead(demo.values)
        demo.base = demo.snapshot()
        preview = demo.invoke(dry_run=True)
        self.assertTrue(preview.ok, preview.render())
        self.assertEqual(preview.planned_changes, ("record releases/winter.md",))
        demo.finalize()
        self.assertEqual(demo.check(), [])
        demo.base = demo.snapshot()
        refused = demo.invoke("release-publication")
        self.assertIn("verify the publication receipt", refused.render())
        self.assertFalse(refused.ok)
        demo.workspace._module.published[software.REF, software.CUT, software.RECEIPT] = (
            "artifact-22", "installed-22")
        self.assertEqual(demo.invoke("release-publication").status, "no-op")
        self.assertEqual(demo.release.read_text(), demo.final)
        for path, content in self.before.items():
            if path != Path("otto.toml"):
                self.assertEqual((demo.root / path).read_bytes(), content, path)

    def test_generated_cadence_override_cannot_schedule_or_grant(self):
        role = self.role("orchestrator")
        self.assertIn("(otto:settings#check-in-cadence)", role)
        self.assertIn("Hourly.", self.guide("otto:settings").split("## Check-in cadence")[1].split("##")[0])
        self.assertNotIn("(workspace override)", role)
        brief = (self.root / "releases/organisations/briefs/templates.md").read_text()
        row, = [line for line in brief.splitlines() if line.startswith("| `templates-orchestrator`")]
        cadence = row.split("|")[2].strip()
        self.assertEqual(cadence, ":04 and :34")
        slots = self.root / "hosts/slots.json"
        table = json.loads(slots.read_text())
        lead, = [s for s in table["slots"] if s["role"] == "otto-lead"]
        binding = SimpleNamespace(actor=lead["role"], run=lead["run"], session=lead["session"],
                                  generation=lead["generation"], binding_id=lead["binding_id"])
        plan = plan_schedule(binding, table)
        self.assertEqual(plan.due_minutes, (52,))
        settings = self.root / "agent/settings.md"
        self.assertFalse(settings.exists())
        try:
            settings.write_text("---\ndescription: Check-in guidance for the disposable rehearsal.\n---\n"
                                "\n# Settings\n\n## Check-in cadence\n"
                                f"The Templates orchestrator reports at {cadence} under the accepted brief.\n")
            self.otto("skills", "build")
            changed = self.role("orchestrator")
            settings_section = changed.split("## Settings you use\n", 1)[1]
            self.assertCountEqual(
                [line for line in settings_section.splitlines() if "#check-in-cadence)" in line],
                ["- [Check-in cadence](otto:settings#check-in-cadence) (default)",
                 "- [Check-in cadence](workspace:otto-dev:settings#check-in-cadence) (workspace override)"],
            )
            self.assertIn(cadence, self.guide("workspace:otto-dev:settings"))
            self.assertEqual(plan_schedule(binding, json.loads(slots.read_text())), plan)
            self.assertEqual(plan.to_dict()["native_installation"], "unsupported")
            # No local authority was bound by the report format or cadence.
            self.assertIsNone(load_workspace(self.root).config.dispatch)
        finally:
            settings.unlink()
            self.otto("skills", "build")
        self.assertEqual(self.role("orchestrator"), role)

    def lane_thread(self, client):
        """Read each fixture message once through its recipient's board cursor."""
        thread = []
        sessions = {"client-orchestrator": client, "data-orchestrator": "session-data",
                    "lead": "session-lead"}

        def exchange(message):
            reader_route = dict(repository=REPO, root_issue=178, run=RUN,
                                recipient_role=message.to_role, recipient_session=sessions[message.to_role],
                                trusted_authors=set(sessions))
            thread.append(comment(len(thread) + 1, boards.format_message(message), message.from_role))
            reader = boards.ConditionalBoardReader(NativeTransport(thread, 178), scope="fixture")
            read = boards.read_board(reader, scan={178: len(thread) - 1}, **reader_route)
            item, = read.messages
            self.assertEqual(item.classification, boards.ACTIONABLE)
            self.assertEqual(item.message.from_session, sessions[item.author])
            self.assertEqual(boards.read_board(reader, scan=read.proposed_scan, **reader_route).messages, ())
            return item.message

        return exchange

    def test_generated_lane_handoff_and_competing_clone(self):
        for role, anchor in (("orchestrator", "lane-check-in"), ("leader", "lead-check-in")):
            skill = self.role(role)
            self.assertIn(f"(repo/guidance/workstreams/release-lane-delivery.md#{anchor})", skill)
            self.assertIn("(otto:workstreams/release-lane-delivery)", skill)
            self.assertIn("(otto:workstreams/coordination)", skill)
        guide = self.guide("otto:workstreams/release-lane-delivery")
        self.assertIn("(coordination.md#message-routing)", guide)
        self.assertIn("(check-in.md#report-by-role)", guide)
        self.assertIn("one addressee", self.guide("otto:workstreams/coordination"))
        self.assertIn("(hand-over.md)", self.guide("otto:workstreams/check-in"))

        parse = run_path(str(self.repo / "scripts/check_review_limits.py"))["parse"]

        def rounds(root):
            return {pack.name: parse((pack / "inputs.md").read_text(), (pack / "tasks.md").read_text())
                    for pack in (root / "projects" / name for name in PROJECTS)}

        budget = rounds(self.root)
        self.assertEqual([b["RS1"] for b in budget.values()], [(1, 1), (1, 1)])
        self.assertEqual(budget["software-development-template"]["R"], (1, 1))
        # SW-7's stopped import and independent documentation project. TD-3
        # supplies the actual claim, shared store, guard and reservation receipt.
        fixture = Fixture(self, cards=[card(), card(SIBLING, row_order=1, holder=WORKER2,
                                                   binding="worker-2/g1")])
        rig = fixture.rig
        reserve, start, block, resume, _, proof = deepcopy(CASES["E01"]["input"]["events"][:6])
        attempt = reserve["event_id"]
        request_id = "664138a6-17a6-4d93-b697-60193b94a258"
        dependency = {"task": TASK, "attempt": attempt, "dependency": "schema", "revision": 2}
        client = ORCHESTRATOR.session_ref
        exchange = self.lane_thread(client)
        original = exchange(boards.BoardMessage(
            RUN, request_id, "client-orchestrator", "data-orchestrator", "REQUEST", None,
            json.dumps(dependency), client, "session-data"))
        block["data"].update(gate="schema-v2", needed_action="verify-schema-compatibility",
                             evidence_refs=[original.message_id])
        rig.world.proofs = FakeProofs(extra=[block])
        trace = CASES["A08"]["input"]["cap_one_trace"]["durable_commit"]
        rig.seed(capacity_receipt(trace, outcome="unknown", attempt=attempt))
        rig.set_events([reserve, start, block])
        first = fixture.snapshot()
        self.assertEqual(first.tasks[TASK].state, "blocked")
        self.assertEqual(admitted(rig.plan(snapshot=first)), [SIBLING])
        self.assertIsNone(first.tasks[SIBLING].holder)

        # Bind only the disposable copies to the TD-3 fixture ports. Both
        # readers use the same authority outside their workspace directories.
        sandbox = Path(self.enterContext(TemporaryDirectory())).resolve()
        primary, clone = sandbox / "primary/dev", sandbox / "other/dev"
        shutil.copytree(self.root, primary, ignore=shutil.ignore_patterns(".generated"))
        with (primary / "otto.toml").open("a") as declaration:
            declaration.write('\n[adapters]\nmodule = "reader.py"\n[transitions]\n'
                              'directory = "transitions"\nrules = "rules"\n')
        shutil.copyfile(rig.root / "reader.py", primary / "reader.py")
        shutil.copytree(rig.root / "transitions", primary / "transitions")
        shutil.copytree(primary, clone)
        self.enterContext(patch.dict(FIXTURES, {str(primary): fixture, str(clone): fixture}))
        dispatcher, competitor = load_workspace(primary), load_workspace(clone)

        def claim(workspace, operation):
            return invoke(workspace, "task-claim", (SIBLING, "--session", DISPATCHER.ref,
                          "--request", "fixture", "--holder", WORKER2, "--operation", operation))

        result = claim(dispatcher, "sibling-grant")
        self.assertTrue(result.ok, result.render())
        self.assertEqual(len(result.posted), 1)
        # Read the actual formatted send through the recipient's board cursor.
        reader = boards.ConditionalBoardReader(NativeTransport(rig.world.native, 177), scope="fixture")
        route = dict(repository=REPO, root_issue=177, run=RUN, recipient_role="worker-2",
                     recipient_session="session-worker-2", extra_types=EXTRA,
                     actionable_types={"RESERVE"})
        received = boards.read_board(reader, **route)
        handoff, = [c for c in received.messages if c.classification == boards.ACTIONABLE]
        self.assertEqual(handoff.message.message_type, "RESERVE")
        self.assertEqual(handoff.message.from_session, DISPATCHER.session_ref)
        self.assertIn(SIBLING, handoff.message.body)
        self.assertEqual(boards.read_board(reader, scan=received.proposed_scan, **route).messages, ())
        rig.restart()
        refused = claim(competitor, "competing-grant")
        self.assertFalse(refused.ok)
        self.assertIn("custody-conflict", refused.render())
        self.assertEqual((refused.changed, refused.posted), ((), ()))

        def check_grants(snapshot, state):
            task = snapshot.tasks[TASK]
            sibling = snapshot.tasks[SIBLING]
            self.assertEqual(set(snapshot.tasks), {TASK, SIBLING})
            self.assertEqual(snapshot.identity.run, RUN)
            self.assertEqual((task.state, task.holder.ref, task.attempt), (state, HOLDER, "reserve-a1"))
            self.assertEqual(task.reservation, first.tasks[TASK].reservation)
            self.assertEqual((sibling.state, sibling.holder.ref, sibling.attempt, sibling.next_mover.ref),
                             ("unstarted", WORKER2, handoff.logical_id, WORKER2))
            self.assertEqual([e.event_id for e in snapshot.events if e.kind == "reserved"],
                             [attempt, handoff.logical_id])
            self.assertEqual(len(fixture.projections), 1)
            for root in (self.root, primary, clone):
                self.assertEqual(rounds(root), budget)
            return task

        # Use the generated reminder on the lane thread for this exact stop.
        # The dispatch board and lane board share the run and request reference.
        stopped = first.tasks[TASK]
        stop, = [e for e in first.events if e.ref == stopped.current_stop]
        self.assertEqual((stop.data["gate"], stop.data["evidence_refs"]), ("schema-v2", (request_id,)))
        self.assertEqual(stopped.next_mover.ref, ORCH)
        self.assertEqual(stopped.next_mover.session_ref, original.from_session)
        example = guide.split("#### Overdue dependency")[1].split("####")[0]
        body, = re.findall(r"```text\n(.*?)```", example, re.S)
        template = boards.parse_message(body)
        self.assertEqual((template.run, template.from_session, template.to_session),
                         ("example", "example-client", "example-data"))
        self.assertEqual((template.from_role, template.to_role, template.message_type, template.reply_to),
                         (original.from_role, original.to_role, "REQUEST", original.message_id))
        reminder = exchange(replace(template, run=RUN, from_session=client, to_session=original.to_session))
        self.assertIn("revision 2", reminder.body)
        self.assertIn("compatibility result", reminder.body)
        self.assertIn("without sending a second reminder", example)
        self.assertIn("Lead verifies", example)
        self.assertNotEqual(reminder.message_id, original.message_id)
        for _ in range(2):
            snapshot = fixture.snapshot()
            task = check_grants(snapshot, "blocked")
            self.assertEqual((task.current_stop, task.next_mover.ref), (stop.ref, ORCH))
            self.assertIsNone(task.proof)
            self.assertEqual(admitted(rig.plan(snapshot=snapshot)), [])
            self.assertEqual(len(rig.sent), 1)

        escalation = exchange(boards.BoardMessage(
            RUN, "settle-order", original.from_role, "lead", "REQUEST", reminder.message_id,
            original.body, client, "session-lead"))
        order = exchange(boards.BoardMessage(
            RUN, "data-first", "lead", original.from_role, "DECISION", escalation.message_id,
            json.dumps(dict(dependency, request=request_id, action="hold-for-compatibility")),
            "session-lead", client))
        self.assertEqual((order.from_role, order.reply_to, json.loads(order.body)),
                         ("lead", escalation.message_id,
                          dict(json.loads(original.body), request=original.message_id,
                               action="hold-for-compatibility")))

        def landing(revision, head, compatibility="success"):
            return exchange(boards.BoardMessage(
                RUN, f"schema-{revision}-{compatibility}", original.to_role, original.from_role, "DONE",
                reminder.message_id, json.dumps(dict(dependency, revision=revision, head=head,
                                                     compatibility=compatibility, request=request_id)),
                original.to_session, client))

        # The fixture evidence reader sees the supplier's integrated result
        # and the schema actually imported at the client check's exact head.
        # A successful CI run alone cannot satisfy this receipt.
        old, integrated = "c" * 40, "d" * 40
        stale_client, reconciled = "e" * 40, "a" * 40
        imports = {stale_client: old, reconciled: integrated}
        repo, = proof["data"]["repositories"]
        repo["receipt"] = f"{request_id}/schema-v2/{integrated}/{repo['head']}/{repo['run']}"
        repo["evidence_refs"] = [original.message_id, reminder.message_id, order.message_id]
        requirement = json.loads(original.body)

        def observe_result(reply, client_head):
            if reply is None:
                return None
            result = json.loads(reply.body)
            if (reply.reply_to != reminder.message_id or result["request"] != original.message_id
                    or any(result[k] != v for k, v in requirement.items())
                    or result["compatibility"] != "success" or result["head"] != imports[client_head]):
                return None
            receipt = (f"{result['request']}/{result['dependency']}-v{result['revision']}/"
                       f"{result['head']}/{client_head}/c7")
            rig.world.proofs.records["proof", receipt] = [(result["task"], result["attempt"], HOLDER)]
            return receipt

        def native(event, time):
            item, = rig.world.native_comments([event])
            return dict(item, id=rig.world.native[-1]["id"] + 1, created_at=time, updated_at=time)

        def still_blocked(reply, client_head):
            self.assertIsNone(observe_result(reply, client_head))
            # Present the same success claim against the current evidence
            # without adding a rejected probe to the durable board history.
            probe = native(dict(proof, causes=[stop.event_id]), "2026-12-10T11:00:00Z")
            with patch.object(rig.world, "native", [*rig.world.native, probe]):
                snapshot = fixture.snapshot()
            self.assertIn(("evidence-unverified", proof["event_id"]),
                          [(f.code, f.event_id) for f in snapshot.findings])
            task = check_grants(snapshot, "blocked")
            self.assertEqual((task.current_stop, task.next_mover.ref, task.proof), (stop.ref, ORCH, None))
            self.assertEqual(admitted(rig.plan(snapshot=snapshot)), [])
            self.assertEqual(len(rig.sent), 1)

        still_blocked(None, stale_client)
        still_blocked(landing(1, old), stale_client)
        failed = landing(2, integrated, "failure")
        still_blocked(failed, stale_client)
        matched = landing(2, integrated)
        still_blocked(matched, stale_client)
        # Even on the reconciled client, the earlier failed check is insufficient.
        still_blocked(failed, reconciled)
        receipt = observe_result(matched, reconciled)
        self.assertEqual(receipt, repo["receipt"])

        # Only the existing holder resumes, with the dispatcher issuing a
        # real admission receipt in the same store as the sibling grant.
        resume["data"].update(decision_id=order.message_id, permitted_scope=matched.message_id)
        rig.world.native.append(native(resume, "2026-12-10T11:00:00Z"))
        waiting = fixture.snapshot()
        self.assertIsNone(check_grants(waiting, "resume-waiting").proof)
        plan = rig.plan(snapshot=waiting)
        self.assertEqual(admitted(plan), [TASK])
        with patch.object(rig, "prepare", fixture.prepare):
            admission = rig.commit(plan, "resume-import", task=TASK)
        admitted_task = check_grants(fixture.snapshot(), "resume-admitted")
        self.assertIsNone(admitted_task.proof)
        self.assertEqual(admitted_task.admission.event_id, admission.receipt.expected_event_id)
        proof["causes"] = [admitted_task.admission.event_id]
        repo["evidence_refs"].append(matched.message_id)
        rig.world.native.append(native(proof, "2026-12-10T11:01:00Z"))

        after = fixture.snapshot()
        self.assertEqual(after.findings, ())
        task = check_grants(after, "proof")
        self.assertEqual(task.proof.actor, task.holder)
        self.assertEqual(task.proof.attempt, task.attempt)
        self.assertEqual(task.proof.causes, (admitted_task.admission,))
        result, = task.proof.data["repositories"]
        self.assertEqual((result["branch"], result["head"], result["run"], result["conclusion"]),
                         ("task/alpha/A-1", "a" * 40, "c7", "success"))
        self.assertEqual(result["evidence_refs"], (request_id, reminder.message_id,
                                                   order.message_id, matched.message_id))
        self.assertEqual(result["receipt"], receipt)
        self.assertEqual(imports[result["head"]], json.loads(matched.body)["head"])
        disposition = exchange(replace(
            order, message_id="import-cleared", reply_to=matched.message_id,
            body=json.dumps(dict(json.loads(matched.body), action="dependency-cleared",
                                 holder=task.holder.ref, proof=task.proof.event_id,
                                 client_head=result["head"], check=result["run"]))))
        self.assertEqual((disposition.from_role, disposition.from_session, disposition.to_session,
                          disposition.message_type, disposition.reply_to),
                         ("lead", "session-lead", client, "DECISION", matched.message_id))
        self.assertEqual(json.loads(disposition.body), dict(
            dependency, request=request_id, head=integrated, compatibility="success",
            action="dependency-cleared", holder=HOLDER, proof="proof-p2", client_head="a" * 40, check="c7"))
        self.assertEqual(check_grants(fixture.snapshot(), "proof").proof, task.proof)
        self.assertEqual(rig.sent, [f"message_id: {handoff.logical_id}",
                                    f"message_id: {admitted_task.admission.event_id}"])
        self.assertEqual(self.records(), self.before)
