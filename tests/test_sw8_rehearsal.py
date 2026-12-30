"""SW-8 source rehearsal. Disposable workspaces, fixture transports, no host."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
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
from unittest.mock import patch

from otto import cli
from otto.packs.boards import boards
from otto.packs.delivery import delivery
from otto.config import load_workspace
from otto.declarations import StateRead
from otto.hosts.schedule import plan_schedule
from otto.skills.documents import discover_documents, qualified_source_target, read_document
from otto.task_events import TaskEventStore
from otto.transitions import invoke
from otto.views import load_views
from tests.dev_candidate import prepare_candidate_dev
from test_boards import comment
from test_delivery_qualification import PUBLICATION, coverage
from test_dispatch_admission import DISPATCHER, HOLDER, ORCH, WORKER2, admitted, card
from test_dispatch_commands import Fixture, FIXTURES, init_event_repository
from test_dispatch_events import CASES, EXTRA, NativeTransport, REPO, RUN, TASK
import test_sw5_release as software

SOURCE = Path(__file__).resolve().parents[1]
LANE_PROJECTS = {
    "templates": ("organisation-templates", "software-development-template",
                  "structured-sense-checks", "lead-work-supply"),
    "workspace-practices": ("workspace-operating-practices",),
}
# Setup checks both lanes, including queued projects. The budget assertions
# below exercise only the two original template projects. SC-D4 and WOP-D3
# remain separate owner decisions.
REVIEWED_PROJECTS = ("organisation-templates", "software-development-template")
SIBLING = "task:beta/B-1"


def strip_sections(text, headings):
    """Drop each named TOML table, as the qualification fixture drops one."""
    kept, skipping = [], False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped in headings:
            skipping = True
            continue
        if skipping and stripped.startswith("["):
            skipping = False
        if not skipping:
            kept.append(line)
    return "".join(kept)


class PlainWorkspace:
    """A rehearsal workspace with no dispatch registration."""

    def __init__(self, test, root):
        self.test = test
        self.root = root
        self.skills = root / ".generated/skills"
        self.before = test.records(root)

    def otto(self, *args, **kwargs):
        return self.test.otto(*args, root=self.root, **kwargs)

    def role(self, name):
        return self.test.role(name, root=self.root)

    def guide(self, identity):
        return self.test.guide(identity, root=self.root)

    def records(self):
        return self.test.records(self.root)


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
        prepare_candidate_dev(cls.root)
        cls.skills = cls.root / ".generated/skills"
        cls.before = cls.records()
        cls.otto("skills", "build")
        cls.plain = cls.without_dispatch()

    @classmethod
    def records(cls, root=None):
        root = cls.root if root is None else root
        return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
                if p.is_file() and ".generated" not in p.parts}

    @classmethod
    def otto(cls, *args, expected=0, root=None):
        root = cls.root if root is None else root
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = cli.main(["--root", str(root), *args])
        if code != expected:
            raise AssertionError(f"otto {args} exited {code}\n{output.getvalue()}")
        return output.getvalue()

    @classmethod
    def without_dispatch(cls):
        """Copy the rehearsal workspace and unregister dispatch in the copy.

        The shipped workspace declares a dispatch-only adapter, transition rules
        and a dispatch manifest. Tests that assert a workspace carries none, or
        that install their own fixture adapter, rehearse this copy. The adapter
        module file stays but is unregistered and therefore inert; the dispatch
        rules directory goes with the declaration.
        """
        plain = Path(cls.enterClassContext(TemporaryDirectory())).resolve() / "dev"
        shutil.copytree(cls.root, plain, ignore=shutil.ignore_patterns(".generated"))
        config = plain / "otto.toml"
        text = strip_sections(config.read_text(encoding="utf-8"),
                              {"[adapters]", "[transitions]", "[dispatch]"})
        config.write_text(text, encoding="utf-8")
        for section in ("[adapters]", "[transitions]", "[dispatch]"):
            if section in text:
                raise AssertionError(f"rehearsal fixture left {section}")
        if (plain / "transitions").exists():
            shutil.rmtree(plain / "transitions")
        cls.otto("skills", "build", root=plain)
        return PlainWorkspace(cls, plain)

    @classmethod
    def role(cls, name, root=None):
        root = cls.root if root is None else root
        return (root / ".generated/skills" / f"otto-dev-{name}/SKILL.md").read_text()

    @classmethod
    def guide(cls, identity, root=None):
        root = cls.root if root is None else root
        return read_document(root, load_workspace(root).skill_config, identity).body

    def test_workspace_skills_and_role_discovery(self):
        # Keep the Astrid entry points usable without an Astrid checkout.
        roles = {"leader", "orchestrator", "manager", "worker", "planner", "optimiser"}
        procedures = {
            "bugfix", "create-an-agent-test", "create-or-update-role",
            "create-or-update-workstream", "gap", "gpu-validate", "green",
            "land", "merge",
            "prepare-a-development-environment", "release", "scope-release",
            "sense-check", "start-session", "take-a-role", "triage",
        }
        for name in roles | procedures | {"start", "stand-up"}:
            with self.subTest(skill=name):
                self.assertIn(f"name: otto-dev-{name}\n", self.role(name))
        inherited_markers = {
            "improve": "Which layer",
            "iterate": "Prove and hand off",
            "plan": "Define the project",
            "hand-over": "Freeze the boundary",
            "release-qualification": "Collect the actual join",
        }
        config = load_workspace(self.root).skill_config
        inventory = discover_documents(self.root, config, include_replaced=True)
        for name, marker in inherited_markers.items():
            with self.subTest(inherited=name):
                identity = "otto:workstreams/" + name
                self.assertFalse((self.root / "agent/shared/workstreams" / (name + ".md")).exists())
                overlay = (self.root / "overlays" / (name + ".md")).read_text().strip()
                texts = [self.otto("guidance", "show", identity)]
                if name in {"improve", "iterate", "plan"}:
                    self.assertFalse((self.skills / ("otto-dev-" + name)).exists())
                    texts.append((self.skills / ("otto-" + name) / "SKILL.md").read_text())
                for text in texts:
                    self.assertIn(marker, text)
                    self.assertEqual(text.count(overlay), 1)
                    self.assertNotIn("Whole-document replacement", text)
                for target in re.findall(r"\]\(((?:otto|workspace):[^)#]+)(?:#[^)]*)?\)", overlay):
                    qualified_source_target(inventory, target,
                                            workspace=("workspace:otto-dev", self.root))
        self.assertEqual(qualified_source_target(
            inventory, "workspace:otto-dev:resource/otto.toml",
            workspace=("workspace:otto-dev", self.root)), self.root / "otto.toml")
        self.assertFalse((self.skills / "otto-dev-dispatcher").exists())
        shared = "workspace:otto-dev:shared/workstreams/"
        for role in roles | {"dispatcher"}:
            with self.subTest(role=role):
                rows = json.loads(self.otto("workstreams", "--role", role, "--json"))["workstreams"]
                found = {row["canonical_id"] for row in rows}
                self.assertTrue({shared + name for name in procedures} <= found)
                self.assertTrue({"otto:workstreams/" + name for name in inherited_markers} <= found)
                self.assertFalse({shared + name for name in inherited_markers} & found)
                self.assertEqual({row["owner"] for row in rows}, {None, role})
                for source in (self.root / "agent/roles" / role).glob("*.md"):
                    self.assertIn(f"workspace:otto-dev:roles/{role}/{source.stem}", found)
        self.assertIn(shared + "assess-task-difficulty", self.role("planner"))
        self.assertNotIn("workspace:otto-dev:roles/planner/", self.role("worker"))

    def test_setup_preview_and_repeat_leave_no_record_or_view_changes(self):
        self.assertFalse((SOURCE / "dev/delivery.py").exists())
        workspace = load_workspace(self.root)
        self.assertEqual(workspace.config.adapters.module, "dispatch_rules.py")
        self.assertTrue(all("delivery.py" not in p.read_text()
                            for p in self.skills.glob("*/SKILL.md")))
        config = tomllib.loads((self.root / "otto.toml").read_text())
        self.assertEqual({name: config[name] for name in ("adapters", "transitions", "dispatch")},
                         {"adapters": {"module": "dispatch_rules.py"},
                          "transitions": {"directory": "transitions", "rules": "register_rules"},
                          "dispatch": {"manifest": "transitions/dispatch/manifest.toml"}})
        self.assertFalse({"checks", "views"} & config.keys())
        self.assertEqual(config["delivery"], {
            "planning_ref": "refs/heads/main",
            "planning_origins": ["https://github.com/banodoco/otto.git", "https://github.com/banodoco/otto"]})
        # M2 attests the historical publication. Otto dev subsequently moved past
        # v0.6.0, whose Otto refuses the [[repos]] declaration the workspace now
        # carries, so its pin is the commit-only local form. Keep both identities
        # independently pinned in this offline rehearsal. CI resolves the live pin
        # against the canonical repository.
        closure = json.loads((self.root / "releases/workspace-delivery/evidence/closure.json").read_text())
        published, = [c["publication"] for c in closure["claims"] if "publication" in c]
        self.assertEqual((published["tag"], published["tag_commit"]),
                         ("v0.4.0", "6587318bf07f201d215f6ca859b29c3777e3d076"))
        # The pin is the commit-only local form, and its value is the known-good
        # fallback: assert that shape and the absence of a release tag rather
        # than a literal commit, so adopting a new fallback never edits a
        # rehearsal.
        pin = config["otto"]
        self.assertEqual(sorted(pin), ["commit"])
        self.assertRegex(pin["commit"], r"\A[0-9a-f]{40}\Z")
        with patch.object(cli, "_verify_release_pin",
                          side_effect=lambda commit, tag: self.assertEqual(
                              (commit, tag), (pin["commit"], None))):
            for lane, projects in LANE_PROJECTS.items():
                with self.subTest(lane=lane):
                    preview = delivery.delivery_setup(
                        self.repo, self.root, release="organisations", lane=lane, projects=projects,
                        owner="README.md", intake="agent/shared/workstreams/triage.md",
                        candidate=True, **config["delivery"])
                    self.assertEqual(preview["refusals"], [])
                    self.assertEqual(preview["effects"], [])
                    self.assertEqual(preview["package"]["qualification"], "candidate")
        paths = self.otto("pipeline", "show", "delivery",
                          "project:workspace-operating-practices").splitlines()
        self.assertEqual(len(paths), 1)
        self.assertIn("lane:workspace-practices", paths[0])
        views, errors = load_views(workspace)
        self.assertEqual(errors, [])
        # Navigation is built in. There is still no local view adapter.
        self.assertEqual([v.name for v in views if v.region != "block:delivery-links"],
                         ["now", "delivery-map-strategy", "delivery-map-index", "delivery-projects-index"])
        self.assertEqual({v.target for v in views if v.region == "block:delivery-links"},
                         {path.relative_to(self.root).as_posix()
                          for pattern in ("projects/*/plan.md", "releases/[a-z]*.md",
                                          "releases/*/briefs/*.md")
                          for path in self.root.glob(pattern)
                          if path.name != "README.md"})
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
        shutil.copytree(self.plain.root, demo.root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".generated"))
        schema = (delivery.RESOURCES / "declarations.toml").read_text()
        fields = schema.split("[kinds.release.fields]")[1].split("[kinds.lane]")[0]
        with (demo.root / "otto.toml").open("a") as declaration:
            declaration.write("\n[kinds.release.fields]" + fields)
            declaration.write("\n[adapters]\nmodule = \"binding.py\"\n"
                              "[transitions]\nregister = \"commands\"\n[checks]\nregister = \"checks\"\n")
        # DS-12's dev shapes require headers the SW-5 template records
        # predate. Supply them only to this sandbox's fixture records;
        # winter's approved Final bytes follow its supplied Draft.
        def supplied(path, anchor, replacement):
            content = path.read_text()
            self.assertIn(anchor, content)
            path.write_text(content.replace(anchor, replacement, 1))
            return path.read_text()

        demo.draft = supplied(
            demo.release, "**Release lead:** not assigned\n",
            "**Release lead:** not assigned\n\n**Board:** not assigned\n\n"
            "**Package version:** not selected\n")
        demo.final = demo.draft.replace("**Record state:** Draft", "**Record state:** Final")
        demo.values["approved_sha256"] = sha256(demo.final.encode()).hexdigest()
        supplied(
            demo.next, "**Status:** queued\n\n**Record state:** Draft\n",
            "**Release:** 17\n\n**Status:** queued\n\n**Owner:** not assigned\n\n"
            "**Release lead:** not assigned\n\n**Board:** not assigned\n\n"
            "**Package version:** not selected\n\n**Record state:** Draft\n")
        supplied(
            demo.root / "releases/winter/briefs/apps.md",
            "**Status:** closed\n\n**Orchestrator:** not assigned\n\n"
            "**Dispatcher:** not assigned\n",
            "**Status:** closed\n\n**State:** closed\n\n**Go:** not given\n\n"
            "**Orchestrator:** not assigned\n\n**Dispatcher:** not assigned\n\n"
            "**Board:** not assigned\n")
        demo.workspace = load_workspace(demo.root)
        demo.workspace._module.decisions[software.REF] = StateRead(demo.values)
        demo.workspace._module.expected.update(software.EXPECTED)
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
        key = (software.REF, software.CUT, software.RECEIPT)
        demo.workspace._module.published[key] = dict(software.PUBLISHED)
        self.assertEqual(demo.invoke("release-publication").status, "no-op")
        # Otto's named checker verifies the exact tag, artifact and installed
        # identity; a receipt that disagrees on any is refused, not accepted.
        for field, wrong in (("tag", "v9.9.9"), ("artifact", "d" * 64),
                             ("installed", "e" * 64)):
            demo.workspace._module.published[key] = dict(software.PUBLISHED, **{field: wrong})
            mismatch = demo.invoke("release-publication")
            self.assertFalse(mismatch.ok, field)
            self.assertIn("verify the publication receipt", mismatch.render())
        self.assertEqual(demo.release.read_text(), demo.final)
        for path, content in self.plain.before.items():
            if path != Path("otto.toml"):
                self.assertEqual((demo.root / path).read_bytes(), content, path)

    def test_generated_cadence_override_cannot_schedule_or_grant(self):
        plain = self.plain
        role = plain.role("orchestrator")
        self.assertIn("(otto:settings#check-in-cadence)", role)
        self.assertIn("Two depths govern every continuing role",
                      plain.guide("otto:settings").split("## Check-in cadence")[1].split("##")[0])
        self.assertNotIn("workspace:otto-dev:settings#check-in-cadence", role)
        self.assertIn("(otto:settings#check-in-cadence) (default and effective)", role)
        brief = (plain.root / "releases/organisations/briefs/templates.md").read_text()
        row, = [line for line in brief.splitlines() if line.startswith("| `templates-orchestrator`")]
        cadence = row.split("|")[2].strip()
        self.assertEqual(cadence, ":04 and :34")
        slots = plain.root / "hosts/slots.json"
        table = json.loads(slots.read_text())
        lead, = [s for s in table["slots"] if s["role"] == "otto-lead"]
        binding = SimpleNamespace(actor=lead["role"], run=lead["run"], session=lead["session"],
                                  generation=lead["generation"], binding_id=lead["binding_id"])
        plan = plan_schedule(binding, table)
        self.assertEqual(plan.due_minutes, (52,))
        settings = plain.root / "agent/settings.md"
        self.assertFalse(settings.exists())
        try:
            settings.write_text("---\ndescription: Check-in guidance for the disposable rehearsal.\n---\n"
                                "\n# Settings\n\n## Check-in cadence\n"
                                f"The Templates orchestrator reports at {cadence} under the accepted brief.\n")
            plain.otto("skills", "build")
            changed = plain.role("orchestrator")
            # Software selects the packaged setting. Local prose remains
            # readable but cannot override a selected default or grant a slot.
            self.assertIn("(otto:settings#check-in-cadence) (default and effective)", changed)
            self.assertIn("(workspace:otto-dev:settings#check-in-cadence) "
                          "(not admitted by the selected organisation)", changed)
            self.assertNotIn("(effective workspace override)", changed)
            self.assertIn(cadence, plain.guide("workspace:otto-dev:settings"))
            self.assertEqual(plan_schedule(binding, json.loads(slots.read_text())), plan)
            self.assertEqual(plan.to_dict()["native_installation"], "unsupported")
            # No local authority was bound by the report format or cadence.
            self.assertIsNone(load_workspace(plain.root).config.dispatch)
        finally:
            settings.unlink()
            plain.otto("skills", "build")
        self.assertEqual(plain.role("orchestrator"), role)

    def test_generated_lane_handoff_and_competing_clone(self):
        plain = self.plain
        guide = plain.guide("otto:workstreams/release-lane-delivery")
        # Local skills link by package identity. The pinned release predates
        # these subsections, so verify their named targets against source.
        for role, section, procedure in (
                ("orchestrator", "Lane check-in", "lane-orchestrator"),
                ("leader", "Lead check-in", "run-a-lead-check-in")):
            skill = plain.role(role)
            self.assertIn(f"**{section}** in [Release and lane delivery](otto:workstreams/release-lane-delivery)", skill)
            self.assertIn(f"#### {section}\n", guide)
            self.assertIn(f"(repo/agent/roles/{role}/{procedure}.md)", skill)
            self.assertIn("(otto:workstreams/release-lane-delivery)", skill)
            self.assertIn("(otto:workstreams/coordination)", skill)
        self.assertIn("(coordination.md#message-routing)", guide)
        self.assertIn("(check-in.md#report-by-role)", guide)
        self.assertIn("one addressee", plain.guide("otto:workstreams/coordination"))
        self.assertIn("(hand-over.md)", plain.guide("otto:workstreams/check-in"))

        parse = run_path(str(self.repo / "scripts/check_review_limits.py"))["parse"]

        def rounds():
            return [parse((pack / "inputs.md").read_text(), (pack / "tasks.md").read_text())
                    for pack in (plain.root / "projects" / name for name in REVIEWED_PROJECTS)]

        budget = rounds()
        self.assertEqual([b["RS1"] for b in budget], [(1, 1), (1, 1)])
        # SW-7's stopped import and independent documentation project. TD-3
        # supplies the actual claim, shared store, guard and reservation receipt.
        fixture = Fixture(self, cards=[card(), card(SIBLING, row_order=1, holder=WORKER2,
                                                   binding="worker-2/g1")])
        rig = fixture.rig
        events = CASES["E01"]["input"]["events"]
        rig.set_events(events[:3])
        first = fixture.snapshot()
        self.assertEqual(first.tasks[TASK].state, "blocked")
        self.assertEqual(admitted(rig.plan(snapshot=first)), [SIBLING])
        self.assertIsNone(first.tasks[SIBLING].holder)

        # Bind only the disposable copies to the TD-3 fixture ports. Both
        # readers use the same authority outside their workspace directories.
        sandbox = Path(self.enterContext(TemporaryDirectory())).resolve()
        # A real disposable bare remote the two competing clones share, so a
        # claim lands as a durable commit on the plan's task event ref rather
        # than an in-memory projection.
        origin = sandbox / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
        primary, clone = sandbox / "primary/dev", sandbox / "other/dev"
        shutil.copytree(plain.root, primary, ignore=shutil.ignore_patterns(".generated"))
        with (primary / "otto.toml").open("a") as declaration:
            declaration.write('\n[adapters]\nmodule = "reader.py"\n[transitions]\n'
                              'directory = "transitions"\nrules = "rules"\n')
        shutil.copyfile(rig.root / "reader.py", primary / "reader.py")
        shutil.copytree(rig.root / "transitions", primary / "transitions")
        init_event_repository(primary)
        subprocess.run(["git", "-C", str(primary), "remote", "add", "origin", str(origin)],
                       check=True)
        shutil.copytree(primary, clone)
        self.enterContext(patch.dict(FIXTURES, {str(primary): fixture, str(clone): fixture}))
        dispatcher, competitor = load_workspace(primary), load_workspace(clone)
        event_store = TaskEventStore(primary, "beta")
        self.assertEqual(event_store.ref, "refs/otto/tasks/beta")
        self.assertEqual(event_store.read(), [])
        self.assertEqual(TaskEventStore(clone, "beta").read(), [])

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

        self.follow_up(guide)
        for _ in range(2):
            snapshot = fixture.snapshot()
            self.assertEqual({key: (t.state, t.holder.ref, t.attempt, t.next_mover.ref)
                              for key, t in snapshot.tasks.items()}, {
                TASK: ("blocked", HOLDER, "reserve-a1", ORCH),
                SIBLING: ("unstarted", WORKER2, handoff.logical_id, WORKER2)})
            self.assertEqual(admitted(rig.plan(snapshot=snapshot)), [])
            self.assertEqual(rounds(), budget)
            self.assertEqual(len(rig.sent), 1)
            # The claim is durable on the plan's task event ref in the claiming
            # clone, and the refused competing clone wrote nothing there.
            self.assertEqual([event.kind for event in event_store.read()], ["claim"])
            self.assertEqual(TaskEventStore(clone, "beta").read(), [])

        # The Lead checks the resulting proof against the original reservation.
        # A request or an admission alone must leave the evidence outstanding.
        for comment in rig.world.native_comments(events[:6])[3:]:
            self.assertIsNone(fixture.snapshot().tasks[TASK].proof)
            rig.world.native.append(dict(comment, id=rig.world.native[-1]["id"] + 1))
        after = fixture.snapshot()
        task = after.tasks[TASK]
        self.assertEqual((task.state, task.holder.ref, task.attempt), ("proof", HOLDER, "reserve-a1"))
        self.assertEqual(task.proof.actor, task.holder)
        self.assertEqual(task.proof.attempt, task.attempt)
        result, = task.proof.data["repositories"]
        self.assertEqual((result["branch"], result["head"], result["run"], result["conclusion"]),
                         ("task/alpha/A-1", "a" * 40, "c7", "success"))
        self.assertEqual(after.tasks[SIBLING].attempt, handoff.logical_id)
        self.assertEqual(len(rig.sent), 1)
        self.assertEqual(rounds(), budget)
        self.assertEqual(plain.records(), plain.before)

    def follow_up(self, guide):
        example = guide.split("#### Overdue dependency")[1].split("####")[0]
        body, = re.findall(r"```text\n(.*?)```", example, re.S)
        original = boards.BoardMessage("example", "664138a6-17a6-4d93-b697-60193b94a258",
                                       "client-orchestrator", "data-orchestrator", "REQUEST", None,
                                       "Please supply the schema landing.", "example-client", "example-data")
        comments = [comment(1, boards.format_message(original)), comment(2, body)]
        reader = boards.ConditionalBoardReader(NativeTransport(comments, 177), scope="fixture")
        route = dict(repository=REPO, root_issue=177, run=original.run,
                     recipient_role=original.to_role, recipient_session=original.to_session)
        follow_up = boards.read_board(reader, scan={177: 1}, **route)
        reply, = follow_up.messages
        self.assertEqual(reply.classification, boards.ACTIONABLE)
        self.assertEqual(boards.read_board(reader, scan=follow_up.proposed_scan, **route).messages, ())
        message = reply.message
        self.assertEqual((message.from_role, message.to_role, message.message_type),
                         ("client-orchestrator", "data-orchestrator", "REQUEST"))
        self.assertEqual(message.reply_to, original.message_id)
        self.assertIn("without sending a second reminder", example)
        self.assertIn("Lead verifies", example)
