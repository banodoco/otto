"""Source exercise of the selected software declarations, using TD's offline ports.

The workspace supplies authenticated observations through its DT state reader.
These fixtures stand in for local evidence, never for a guard or a writer.
Catalogue installation and verification of external receipts are separate proof.
"""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import io
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

from otto import cli
from otto.config import load_workspace
from otto.declarations import ConfirmedResult, discover, validate_declarations
from otto.packs.delivery.delivery import RESOURCES
from otto.packs.delivery.delivery_guards import MergedProof, SoftwareBinding
from otto.packs.delivery.dispatch_capacity import PromotionTarget
from otto.packs.delivery.dispatch_decisions import RunObservation
from otto.packs.delivery.dispatch_review import ReviewReport, ReviewRequest
from otto.packs.delivery.dispatch_views import readiness_view
from otto.records import load_records
from otto.packs.delivery.software_lifecycle import pack_revision
from otto.task_events import TaskEventStore, live_task_states, new_event, overlay_task_rows
from otto.templates import create_project, read_task_rows
from otto.packs.delivery.dispatch_ports import HBPort
from otto.packs.delivery.dispatch_types import ActorBinding
from otto.transitions import invoke
from test_dispatch_admission import DISPATCHER, HOLDER, card
from test_dispatch_commands import (FIXTURES, Authority, Fixture, HOLDER_KEY, ORCHESTRATOR,
                                    init_event_repository)
from test_dispatch_events import TASK


SOFTWARE = (
    "project-new", "project-ready", "project-claim", "project-complete",
    "project-move", "review-start", "review-verdict", "task-new",
    "task-ready", "task-close",
)
CUSTODY = ("task-claim", "task-accept", "task-release")
TABLE = "| Relation | Target | Role |\n| --- | --- | --- |\n"
REASON = "No intermediate stop applies under the accepted plan"
HEAD = "a" * 40

# The workspace review ledger owns the pack's counted representation. Read the
# protected checker itself (never edited here) so the scenarios assert the real
# acceptance rule the shipped ``review-limits`` CI gate applies.
_LIMITS_SPEC = spec_from_file_location(
    "check_review_limits", Path(__file__).resolve().parents[1] / "scripts/check_review_limits.py")
review_limits = module_from_spec(_LIMITS_SPEC)
_LIMITS_SPEC.loader.exec_module(review_limits)
with patch.object(sys, "path",
                  [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import fleet_tasks
    import review_budget
COUNTED = {"stops": ("RS1", "R"), "routes": ("S", "S"), "counters": True}
#: Otto's own counted open projection (``scripts/review-stops.toml``
#: ``counters = true``), the form every real ``dev/projects`` review row uses.
COUNTED_OPEN = "[ ] rounds used: 0 of 1"

REPO = "fixture/one"
ORIGIN = "https://example.test/fixture/one.git"
BASE, TIP, TREE = "b" * 40, "e" * 40, "f" * 40
BRANCH = "task/alpha/A-1"
TARGET = "project/alpha"
CHECKS = ("test_old", "test_new")
WORKFLOW = "focused"


STARTER_PACK = RESOURCES.parent / "project"


def _doc(name, **values):
    """The packaged starter document, with each named ``**Label:**`` filled in.

    A label the starter already carries is replaced in place; a label it does
    not carry is appended, so a scenario can author the pack-local facts the
    installed manifests guard without editing the shipped starter.
    """
    text = (STARTER_PACK / name).read_text(encoding="utf-8")
    extra = []
    for label, value in values.items():
        pattern = rf"(\*\*{re.escape(label)}:\*\*)[^\n]*"
        replaced, count = re.subn(pattern, lambda m: f"{m.group(1)} {value}", text, count=1)
        if count:
            text = replaced
        else:
            extra.append(f"\n**{label}:** {value}\n")
    return text + "".join(extra)


def _tasks(row="| A-1 Build | N | — | lib | test build |"):
    text = _doc("tasks.md", **{"Critical path": "A-1", "Test inventory": "unit tests"})
    return text.replace("| | | | | |", row)


def _historical_tasks(row):
    """A pack that still commits the status column, read until an event overrides it."""
    return ("# Tasks — Alpha\n\n**Critical path:** R\n\n**Test inventory:** unit tests\n\n"
            "| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
            f"| --- | --- | --- | --- | --- | --- |\n{row}\n")


OWNER_DECISION = "Scope awaits the owner's choice"


def _open_decision(text, item):
    """Add one unchecked ``- [ ]`` decision under ``## Owner decisions``.

    ``owner_decision_findings`` reads the section, so surfacing an unresolved
    decision is authoring the pack, not injecting a fixture finding.
    """
    return text.replace("## Owner decisions\n",
                        f"## Owner decisions\n\n- [ ] {item}\n", 1)


def _toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f'"{key}" = {_toml_value(item)}'
                               for key, item in value.items()) + "}"
    raise TypeError(f"cannot serialise {value!r}")


def manifest_toml(manifest):
    """The rig's TD manifest dict as the nested TOML ``load_manifest`` reads.

    A workspace that declares ``[dispatch] manifest`` names a file, so the
    rig's in-memory manifest the packaged rules factory resolves must be dumped
    to disk. Scalars stay at top level; every other mapping is one table and
    every list of mappings one array of tables, matching ``MANIFEST`` in
    ``tests/test_dispatch_config.py``.
    """
    lines = [f"{key} = {_toml_value(value)}"
             for key, value in manifest.items() if not isinstance(value, (dict, list))]
    for key, value in manifest.items():
        if isinstance(value, dict):
            lines.append(f"\n[{key}]")
            lines += [f"{name} = {_toml_value(item)}" for name, item in value.items()]
        elif isinstance(value, list):
            for entry in value:
                lines.append(f"\n[[{key}]]")
                lines += [f"{name} = {_toml_value(item)}" for name, item in entry.items()]
    return "\n".join(lines) + "\n"


class SoftwareWorkspace(Fixture):
    """The rig whose raw TD manifest D1 serialises to a loadable TOML.

    SW R1.1 item (d) D5 deleted the ``observe()``/``registry()`` fixture and
    ``LifecycleTests``: every lifecycle scenario now runs on the packaged
    ``packaged:software`` selection (:class:`PackagedWorkspace`), so this rig
    only supplies the raw manifest ``ManifestSerialisationTests`` parses.
    """
    def __init__(self, test):
        super().__init__(test, cards=[card()])
        self.root = self.rig.root
        self.refresh()

    def refresh(self):
        self.workspace = load_workspace(self.root)


class ManifestSerialisationTests(unittest.TestCase):
    """SW R1.1 item (d) D1: the rig's TD manifest serialises to a loadable TOML.

    A workspace that declares ``[dispatch] manifest`` names a file, so the
    rig's in-memory manifest must reach disk before the packaged rules factory
    can resolve the ``fixture.*`` bindings against it. This pins the serialiser
    to ``load_manifest`` so D2-D5 can stand the factory up over the rig.
    """

    def test_the_dumped_manifest_parses_to_the_same_declarations(self):
        from otto.config import DeclarationSourceMap
        from otto.packs.delivery.dispatch_config import load_manifest, parse_manifest
        fx = SoftwareWorkspace(self)
        raw = fx.raw
        path = fx.root / "transitions/dispatch/manifest.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(manifest_toml(raw), encoding="utf-8")
        loaded = load_manifest(path, display_path="transitions/dispatch/manifest.toml")
        expected = parse_manifest(raw, DeclarationSourceMap(raw["bindings"]["source"], {}))
        self.assertEqual(loaded.bindings, expected.bindings)
        self.assertEqual(loaded.forms.board_types, expected.forms.board_types)
        self.assertEqual(set(loaded.statuses), set(expected.statuses))
        self.assertEqual([move.id for move in loaded.moves],
                         [move.id for move in expected.moves])
        self.assertEqual(set(loaded.decision_kinds), set(expected.decision_kinds))


READER_MODULE = '''\
"""Packaged-selection rig adapter (SW R1.1 item (d) D2).

A workspace that declares ``rules = "packaged:software"`` needs no lifecycle
reader of its own: the packaged factory binds ``software.lifecycle``. It only
supplies the rig's domain ports -- the manifest's ``fixture.*`` bindings and
the HB board reader -- so the packaged dispatch composition resolves over the
rig without a per-workspace adapter reader.
"""
from otto.packs.boards import boards
from otto.declarations import RuleRegistry
from otto.packs.delivery.dispatch_ports import bind_capacity_store
from test_dispatch_commands import FIXTURES
from test_dispatch_events import NativeTransport

_HOLDER = {}


def _fx(workspace):
    return FIXTURES[str(workspace.root)]


def software_dispatch_rules(workspace):
    _HOLDER["workspace"] = workspace
    fx = _fx(workspace)
    world = fx.rig.world
    capacity = bind_capacity_store(RuleRegistry(), fx.rig.store, name="fixture.capacity",
                                   context_for=lambda _: fx.rig.context())
    return RuleRegistry(readers={
        "fixture.cards": lambda inv: world._count("cards", world.observation),
        "fixture.actors": lambda inv: world._count("actors", world.actors),
        "fixture.boards": lambda inv: world._count("boards", (world.binding,)),
        "fixture.authority": lambda inv: world._count("authority", world.authority),
        "fixture.proofs": fx.proof_port,
        "fixture.capacity": capacity.readers["fixture.capacity"].func,
        "fixture.command_store": lambda _: fx.rig.store,
        "fixture.command_inputs": fx.inputs,
        "fixture.promotion": fx.promotion_port,
        "fixture.decision_authority": fx.decision_port,
        "fixture.command-authority": lambda *args: True,
        "fixture.known-red": lambda inv: fx.known_red,
    })


def software_board_reader():
    world = _fx(_HOLDER["workspace"]).rig.world
    return boards.ConditionalBoardReader(
        NativeTransport(world.native, world.root, world.fail_page), scope="fixture")


def software_policy(invocation, session):
    fx = _fx(invocation.workspace)
    return {"required_review": fx.required_review, "open_progress": fx.open_progress,
            "review_reason": __REASON__, "head": fx.head, "request": fx.request,
            "report": fx.report, "source": fx.facts.get("source")}


def software_proofs(invocation, session):
    return _fx(invocation.workspace).packaged_proofs(invocation, session)
'''.replace("__REASON__", repr(REASON))


class PackagedWorkspace(Fixture):
    """The TD rig with a packaged ``software`` selection and no adapter reader.

    SW R1.1 item (d) D2: ``rules = "packaged:software"`` and a declared
    ``[dispatch]`` manifest, so ``software.lifecycle`` is bound by packaged code
    and the adapter exports only the rig's domain ports.
    """

    def __init__(self, test):
        super().__init__(test, cards=[card()])
        self.root = self.rig.root
        self.pack = self.root / "projects/alpha"
        self.tasks = self.pack / "tasks.md"
        self.facts = {}
        self.required_review = "no-review"
        self.open_progress = "[ ]"
        self.request = None
        self.report = None
        self.head = HEAD
        (self.root / "projects").mkdir()
        (self.root / "pipelines").mkdir()
        (self.root / "pipelines/delivery.toml").write_bytes(
            (RESOURCES / "delivery.toml").read_bytes())
        (self.root / "releases").mkdir()
        with (self.root / "otto.toml").open("a") as config:
            config.write('[kinds.project]\nname = "projects"\nfolder = "projects"\n')
            config.write((RESOURCES / "declarations.toml").read_text())
        self.refresh()

    def _write_workspace(self):
        import json
        from test_dispatch_events import EXTRA, SRC
        root = self.rig.root
        init_event_repository(root)
        # ``Rig`` parsed its in-memory manifest from ``SRC``, and the declared
        # manifest path is part of the dispatch config identity the capacity
        # store compares, so the authored workspace declares the same
        # directory and file. Transition commands live beside it.
        declared = Path(SRC)
        directory = declared.parent.parent
        (root / declared.parent).mkdir(parents=True, exist_ok=True)
        for name in CUSTODY:
            (root / directory / (name + ".toml")).write_bytes(
                (RESOURCES.parent / "dispatch" / (name + ".toml")).read_bytes())
        (root / declared).write_text(manifest_toml(self.raw), encoding="utf-8")
        types = "".join(f"{name} = {json.dumps(value)}\n"
                        for name, value in sorted(EXTRA.items()))
        (root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "fixture"\nskill_namespace = "fixture-"\n'
            '[adapters]\nmodule = "reader.py"\n'
            '[boards.types]\n' + types +
            f'[transitions]\ndirectory = "{directory.as_posix()}"\nrules = "packaged:software"\n'
            f'[dispatch]\nmanifest = "{declared.as_posix()}"\n'
            '[task_events]\nlocal = true\n',
            encoding="utf-8")
        (root / "reader.py").write_text(READER_MODULE, encoding="utf-8")
        FIXTURES[str(root)] = self
        self.workspace = load_workspace(root)

    def select(self):
        for name in SOFTWARE:
            path = Path("fixture", name + ".toml")
            (self.root / path).write_bytes(
                (RESOURCES.parent / "dispatch" / path.name).read_bytes())
        self.refresh()

    def revision(self):
        return pack_revision(self.pack)

    def task_rows(self):
        """The pack's cards with the task event ref overlaid."""
        return overlay_task_rows(read_task_rows(self.tasks.read_text()),
                                 live_task_states(self.root, "alpha") or {}, "alpha")

    def author_pack(self, plan=None, inputs=None, tasks=None, attest=True):
        """Author ``projects/alpha/{plan,inputs,tasks}.md`` and attest the read.

        The packaged ``software.lifecycle`` reader composes its evidence record
        from these documents alone, so a scenario states the pack it authored
        rather than injecting state. ``attest`` records the revision this
        fixture read the pack at -- the value ``#current-source`` compares
        against the live revision. A scenario that authors without attesting
        is refused exactly as a stale workspace would be.
        """
        self.pack.mkdir(parents=True, exist_ok=True)
        (self.pack / "plan.md").write_text(plan if plan is not None else
            "# Alpha\n\n**Status:** active\n**Review:** no-review\n"
            f"**Reason:** {REASON}\n", encoding="utf-8")
        (self.pack / "inputs.md").write_text(
            inputs if inputs is not None else "# Inputs\n\n**Scope decision:** lib\n",
            encoding="utf-8")
        (self.pack / "tasks.md").write_text(tasks if tasks is not None else
            "# Tasks — Alpha\n\n"
            "| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| A-1 Build | N | — | lib | test build | [ ] |\n", encoding="utf-8")
        if attest:
            self.facts["source"] = self.revision()
        self.refresh()

    def packaged_proofs(self, invocation, session):
        target = PromotionTarget(REPO, TARGET, BASE, HEAD)
        binding = SoftwareBinding(self.root, ORIGIN, BRANCH, target, "local", WORKFLOW, CHECKS)
        integrated = RunObservation(REPO, "integrated-8", 2, WORKFLOW, HEAD, True, "success", ())
        self.runs[(REPO, integrated.run, integrated.attempt)] = integrated
        receipt = MergedProof(
            "close-1", TASK, "reserve-a1", "c7", "local",
            ConfirmedResult(target.operation_id("merge-a1"), target.payload_digest("merge-a1"),
                            target.target_identity, target.result_values("confirmed"), "ref-readback"),
            integrated, "manager", ())

        def read_receipt(closure, repository):
            return receipt

        def read_results(venue, run):
            return run, [(test, "pass") for test in CHECKS]

        return (binding,), read_receipt, read_results

    def governing_lane(self, release, lane, status, project):
        """Author one release+lane record pair the record graph resolves."""
        folder = self.root / "releases" / release / "briefs"
        folder.mkdir(parents=True, exist_ok=True)
        (self.root / f"releases/{release}.md").write_text(
            f"# Release\n\n**Status:** {status}\n\n## Relationships\n\n"
            f"{TABLE}| has-lane | lane:{lane} | delivery |\n")
        path = folder / f"{lane}.md"
        path.write_text(f"# Lane\n\n**Status:** {status}\n\n## Relationships\n\n"
                        f"{TABLE}| includes-project | project:{project} | included |\n")
        self.refresh()
        return path

    def add_role(self, key, role_name):
        """Bind an actor of ``role_name`` scoped to the project (SW R1.1 item (d)).

        The packaged reader resolves ``allowed`` from the dispatch snapshot's
        actor bindings, so a scenario needing a non-dispatcher authority authors
        the binding rather than the old fixture's ``allowed`` list.
        """
        binding = ActorBinding(key, (key.session_ref,), "fixture-" + role_name, role_name,
                               key.session_ref, ("project:alpha",), "authority:" + role_name)
        self.rig.world.actors += (binding,)
        self.rig.world.binding = replace(self.rig.world.binding,
            trusted_authors=(*self.rig.world.binding.trusted_authors, binding.provider_author))
        self.rig.world.authority = Authority(self.rig.world.actors, lambda: self.rig.world.cards)
        self.actor = key
        return binding

    def unbound(self):
        """Rewrite the workspace to an adapter binding no ``software.lifecycle``.

        SW R1.1 item (d): a workspace that selects the software declarations but
        declares no reader for them must fail with ``unknown state reader``
        rather than inherit an implicit one.
        """
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "fixture"\nskill_namespace = "fixture-"\n'
            '[adapters]\nmodule = "reader.py"\n[transitions]\ndirectory = "fixture"\n'
            'rules = "rules"\n[task_events]\nlocal = true\n', encoding="utf-8")
        (self.root / "reader.py").write_text(
            "from test_dispatch_commands import fixture_registry\n"
            "def rules(workspace):\n    return fixture_registry(workspace)\n", encoding="utf-8")
        self.refresh()

    def author_inputs(self, **labels):
        """Rewrite only ``inputs.md``, preserving the claimed ``plan.md`` and rows.

        A scenario that advances one authored field -- an amendment, a verdict --
        must not reset the progress the declared effect already wrote into
        ``tasks.md``, so it states just the pack's ``inputs.md`` and re-attests.
        """
        self.pack.mkdir(parents=True, exist_ok=True)
        (self.pack / "inputs.md").write_text(_doc("inputs.md", **labels), encoding="utf-8")
        self.facts["source"] = self.revision()
        self.refresh()

    def brief_revision(self):
        release = self.root / "releases/current.md"
        lane = self.root / "releases/current/briefs/alpha.md"
        return sha256(release.read_bytes() + b"\0" + lane.read_bytes()).hexdigest()

    def refresh(self):
        self.workspace = load_workspace(self.root)


class PackagedCompositionTests(unittest.TestCase):
    """SW R1.1 item (d) D2: the packaged factory binds the real reader over the rig."""

    def setUp(self):
        self.fx = PackagedWorkspace(self)
        self.fx.select()

    def run_command(self, name, *args, dry_run=False):
        self.fx.refresh()
        return invoke(self.fx.workspace, name, args, dry_run=dry_run)

    def test_the_installed_reader_is_bound_by_packaged_code_not_a_fixture(self):
        from otto.declarations import rule_factory
        registry = rule_factory(self.fx.workspace)(self.fx.workspace)
        self.assertEqual(registry.readers["software.lifecycle"].source, "packaged:software")

    def test_project_new_draft_resolves_the_packaged_reader_and_writes_a_pack(self):
        f = self.fx
        preview = self.run_command("project-new", "alpha", "A test project", dry_run=True)
        self.assertTrue(preview.ok, preview.render())
        self.assertEqual(len(preview.planned_changes), 3)
        self.assertFalse(f.pack.exists())
        receipt = self.run_command("project-new", "alpha", "A test project")
        self.assertTrue(receipt.ok, receipt.render())
        self.assertIn("**Status:** queued", (f.pack / "plan.md").read_text())

    def test_project_ready_refuses_the_unedited_starter_pack(self):
        f = self.fx
        self.assertTrue(self.run_command("project-new", "alpha", "A test project").ok)
        f.refresh()
        refused = self.run_command("project-ready", "alpha")
        self.assertFalse(refused.ok, refused.render())
        self.assertIn("field-missing", {g.code for g in refused.findings}, refused.render())


def _read_git(root, *args):
    if args == ("remote", "get-url", "origin"):
        return ORIGIN.encode()
    if args == ("check-ref-format", "refs/heads/" + TARGET):
        return b""
    if args == ("rev-parse", "--verify", "refs/heads/" + TARGET + "^{commit}"):
        return TIP.encode()
    if args[:2] == ("merge-base", "--is-ancestor"):
        if tuple(args[2:]) in {(BASE, HEAD), (HEAD, HEAD), (HEAD, TIP)}:
            return b""
        raise ValueError("unrelated commits")
    if args[:2] == ("rev-parse", "--verify") and args[2].endswith("^{tree}"):
        return TREE.encode()
    raise AssertionError(args)


class PackagedTaskCloseJoinTests(unittest.TestCase):
    """SW R1.1 item (d) D4: the packaged factory joins the TD landing proof.

    The packaged ``task-close`` declaration resolves ``software.lifecycle``,
    which composes ``software_close_state`` over the workspace's
    ``software_proofs`` export. This drives the whole join through ``invoke``
    on the packaged rig -- declarations, reader, proof export and effect --
    rather than calling ``software_close_state`` directly, so the integrated
    selection, not the function in isolation, is what the proof exercises.
    """

    def setUp(self):
        self.fx = PackagedWorkspace(self)
        self.fx.select()

    def test_task_close_writes_the_verified_projection(self):
        f = self.fx
        f.history(closed=True)
        f.author_pack()
        with patch("otto.packs.delivery.delivery_guards._git", side_effect=_read_git):
            receipt = invoke(f.workspace, "task-close", ("alpha", "A-1"))
        self.assertTrue(receipt.ok, receipt.render())
        self.assertFalse(receipt.findings, receipt.render())
        row = f.task_rows()[0]
        self.assertTrue(row.progress.startswith("[x] [MERGED](close-1)"), row.progress)
        self.assertNotIn("[x]", f.tasks.read_text())


class PackagedLifecycleTests(unittest.TestCase):
    """SW R1.1 item (d) D5: the lifecycle scenarios run on packaged code.

    Each scenario authors a real pack and drives the installed
    ``rules = "packaged:software"`` selection through ``invoke``: the
    ``software.lifecycle`` reader is the shipped composition, and no
    ``observe()`` or ``registry()`` fixture stands in for it.
    """

    def setUp(self):
        self.fx = PackagedWorkspace(self)
        self.fx.select()
        self.fx.set_dispatcher(DISPATCHER)
        # The packaged dispatch composition posts through HB's own transport.
        # Point it at the rig's recorded transport, exactly as the adapter
        # rules rig does through ``prepare_board_post=fixture.prepare``.
        patcher = patch.object(
            HBPort, "prepare",
            lambda hb, binding, message, sender: self.fx.prepare(binding, message, sender))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_command(self, name, *args, dry_run=False):
        self.fx.refresh()
        return invoke(self.fx.workspace, name, args, dry_run=dry_run)

    def success(self, receipt):
        self.assertTrue(receipt.ok, receipt.render())
        return receipt

    def refused(self, receipt, code, source=None):
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertFalse(receipt.changed or receipt.posted or receipt.errors)
        self.assertIn(code, {g.code for g in receipt.findings}, receipt.render())
        for finding in receipt.findings:
            self.assertTrue(finding.source, receipt.render())
            self.assertIn(finding.source, receipt.render())
        if source:
            if source.startswith("#"):
                source = f"templates/dispatch/{receipt.transition}.toml{source}"
            self.assertIn((code, source), {(g.code, g.source) for g in receipt.findings},
                          receipt.render())

    def author(self, owner_decisions=None, **overrides):
        """Author the populated pack the installed manifests read."""
        fields = {"Scope decision": "lib", "Prior art": "existing interface",
                  "Approach": "the packaged reader", "Challenge": "no material risk",
                  "Taste / UX check": "no user-visible surface",
                  "Proof and limits": "consumer loads the pack",
                  "Review rounds": "one final round"}
        fields.update(overrides)
        inputs = _doc("inputs.md", **fields)
        if owner_decisions:
            inputs = _open_decision(inputs, owner_decisions)
        self.fx.author_pack(plan=_doc("plan.md", Status="queued", Owner="Unassigned",
                                      Estimate="one window"),
                            inputs=inputs, tasks=_tasks())

    def started(self, **overrides):
        """Author the pack with the custody facts ``project-claim`` reads."""
        self.author(**{"Run start": "start-1", "Board": "board:alpha",
                       "Holder": "manager-1", **overrides})

    def draft(self):
        self.success(self.run_command("project-new", "alpha", "A test project"))
        self.fx.refresh()

    def test_draft_is_discoverable_and_conflicts_are_located(self):
        f = self.fx
        preview = self.success(self.run_command("project-new", "alpha", "Draft", dry_run=True))
        self.assertEqual(len(preview.planned_changes), 3)
        self.assertFalse(f.pack.exists())
        self.draft()
        records = load_records(f.workspace).records
        self.assertEqual(records[0].fields["Owner"], "Unassigned")
        self.assertEqual([(str(r.ref), r.status) for r in records],
                         [("project:alpha", "queued")])
        before = f.revision()
        self.refused(self.run_command("project-new", "alpha", "Replace"), "field-in-denied")
        self.refused(self.run_command("project-ready", "alpha"), "field-missing")
        self.assertEqual(before, f.revision())
        self.assertFalse(f.rig.sent)

    def test_completion_cannot_hide_open_work(self):
        f = self.fx
        self.draft()
        self.started(**{"Landing": HEAD, "Scope accounted": "all accepted",
                        "Review disposition": REASON})
        self.success(self.run_command("project-ready", "alpha"))
        self.success(self.run_command("project-claim", "alpha"))
        f.facts["source"] = f.revision()
        self.refused(self.run_command("project-complete", "alpha"), "field-in-denied",
                     "#remaining-work")
        self.assertIn("**Status:** active", (f.pack / "plan.md").read_text())

    def test_readiness_is_current_and_cannot_grant_a_start(self):
        f = self.fx
        self.draft()
        self.author()
        self.success(self.run_command("project-ready", "alpha"))
        # The pack carries no custody facts yet, so the claim is refused.
        self.refused(self.run_command("project-claim", "alpha"), "field-missing")
        # An unresolved owner decision is surfaced by the reader, never treated
        # as evidence: the ready transition refuses at the pending scope.
        self.author(owner_decisions=OWNER_DECISION)
        self.refused(self.run_command("project-ready", "alpha"), "pending-scope",
                     "projects/alpha/inputs.md#owner-decisions")
        self.started()
        self.success(self.run_command("project-ready", "alpha"))
        before = f.revision()
        # With no actor bound to the project there is no authorised claimer.
        f.rig.world.actors = tuple(
            a for a in f.rig.world.actors if "project:alpha" not in a.scopes)
        f.rig.world.authority = Authority(f.rig.world.actors, lambda: f.rig.world.cards)
        self.refused(self.run_command("project-claim", "alpha"), "authority-denied")
        self.assertEqual(before, f.revision())
        f.set_dispatcher(DISPATCHER)
        # An edit to an authored document makes the attested pack non-current.
        f.tasks.write_text(f.tasks.read_text().replace("test build", "test upgrade"))
        for name in ("project-ready", "project-claim"):
            self.refused(self.run_command(name, "alpha"), "field-in-denied", "#current-source")
        f.facts["source"] = f.revision()
        self.success(self.run_command("project-claim", "alpha"))
        self.assertIn("**Owner:** manager-1", (f.pack / "plan.md").read_text())
        f.facts["source"] = f.revision()
        self.refused(self.run_command("project-claim", "alpha"), "field-in-denied", "#project-state")
        self.assertFalse(f.rig.sent)

    def test_explicit_selection_and_missing_local_reader(self):
        f = PackagedWorkspace(self)
        self.assertEqual({d.name for d in discover(f.workspace)[0]}, set(CUSTODY))
        f.select()
        declarations, errors = discover(f.workspace)
        self.assertFalse(errors)
        self.assertEqual({d.name for d in declarations}, set(SOFTWARE + CUSTODY))
        self.assertFalse(validate_declarations(f.workspace, declarations))
        # A guard ID stays locatable across edits to the surrounding TOML.
        for declaration in declarations:
            if declaration.state_reader == "software.lifecycle":
                path = f"templates/dispatch/{declaration.name}.toml"
                for guard in declaration.guards:
                    self.assertEqual(guard["source"], f"{path}#{guard['id']}")
                if declaration.effects:
                    self.assertEqual(declaration.authority["source"], f"{path}#authority")
        # A workspace selecting the software declarations but binding no reader
        # for them has no implicit software authority or fallback.
        f.unbound()
        result = invoke(f.workspace, "project-new", ("alpha", "Example"))
        self.assertIn("fixture/project-new.toml:", result.errors[0])
        self.assertIn("unknown state reader", result.errors[0])
        self.assertFalse(f.pack.exists())

    def test_move_needs_a_receiving_decision_and_preserves_history(self):
        f = self.fx
        create_project(f.workspace, "sibling")
        old = f.governing_lane("previous", "old", "historical", "alpha")
        active = f.governing_lane("current", "next", "active", "sibling")
        move = {"From": "old", "To": "next", "Move decision": "carry-1",
                "Remaining work": "A-1", "Continuation": HEAD}
        plan = _doc("plan.md", Status="active", Owner="manager-1")
        f.author_pack(plan=plan, inputs=_doc("inputs.md", **move), tasks=_tasks())
        args = ("project-move", "alpha", "old", "next")
        # A dispatcher holds no move authority; only a lead or orchestrator may
        # relocate a project out of a historical lane.
        self.refused(self.run_command(*args), "authority-denied")
        self.assertNotIn("project:alpha", active.read_text())
        f.add_role(ORCHESTRATOR, "orchestrator")
        # ``add_role`` binds the orchestrator to the project and switches the
        # acting actor; a dispatcher that is still in ``allowed`` is not
        # permitted to move the project, so restore the dispatcher and confirm
        # the refusal stands before the orchestrator is allowed through.
        f.actor = DISPATCHER
        self.refused(self.run_command(*args), "authority-denied")
        f.actor = ORCHESTRATOR
        self.refused(self.run_command(*args), "field-missing")
        f.author_pack(plan=plan, inputs=_doc("inputs.md", **move, Received="accepted carry-1"),
                      tasks=_tasks())
        original = old.read_bytes(), f.revision()
        self.success(self.run_command(*args))
        self.assertEqual((old.read_bytes(), f.revision()), original)
        self.assertEqual(active.read_text().count("project:alpha"), 1)
        self.assertIn("project:sibling", active.read_text())
        self.assertEqual({str(edge.source) for edge in load_records(f.workspace).relationships
                          if str(edge.target) == "project:alpha"}, {"lane:old", "lane:next"})
        other = f.governing_lane("later", "other", "active", "sibling")
        f.author_pack(plan=plan, inputs=_doc("inputs.md", **{**move, "To": "other",
                      "Received": "accepted carry-1"}), tasks=_tasks())
        self.refused(self.run_command("project-move", "alpha", "old", "other"),
                     "field-in-denied", "#unallocated")
        self.assertNotIn("project:alpha", other.read_text())

    def insert_task(self):
        """Insert ``A-2`` through the installed ``task-new``, then wire its card.

        The accepted amendment is authored prose: the manifests read the pack's
        ``**Amendment:**`` and ``**Brief:**`` fields, and the reader resolves the
        governing brief from the project's live lane.
        """
        f = self.fx
        self.started()
        self.success(self.run_command("project-ready", "alpha"))
        self.success(self.run_command("project-claim", "alpha"))
        lane = f.governing_lane("current", "alpha", "active", "alpha")
        labels = {"Scope decision": "lib", "Prior art": "existing interface",
                  "Approach": "the packaged reader", "Challenge": "no material risk",
                  "Taste / UX check": "no user-visible surface",
                  "Proof and limits": "consumer loads the pack",
                  "Review rounds": "one final round", "Run start": "start-1",
                  "Board": "board:alpha", "Holder": "manager-1", "Task": "A-2",
                  "Lane": "alpha", "Outcome": "A-2 Check consumers", "Route": "N",
                  "Depends": "A-1", "Proof": "test import", "Brief": f.brief_revision()}
        f.author_pack(plan=_doc("plan.md", Status="active", Owner="manager-1"),
                      inputs=_doc("inputs.md", **labels), tasks=_tasks())
        args = ("task-new", "alpha", "A-2", "alpha")
        self.refused(self.run_command(*args), "field-missing", "#amendment")
        release = f.root / "releases/current.md"
        release.write_text(release.read_text() + "\n## Rulings\n\nRuling 2 adds alpha/A-2.\n")
        lane.write_text(lane.read_text() + "\n## Scope\n\nInclude alpha/A-2 under ruling 2.\n")
        amended = {**labels, "Amendment": "release and lane ruling 2"}
        f.author_inputs(**amended)
        self.refused(self.run_command(*args), "field-in-denied", "#accepted-brief")
        f.author_inputs(**{**amended, "Brief": f.brief_revision()})
        membership = lane.read_bytes()
        self.success(self.run_command(*args))
        f.author_inputs(**{**amended, "Brief": f.brief_revision(),
                           "Outcome": "A-2 Duplicate under a new title"})
        self.refused(self.run_command(*args), "field-in-denied", "#unused-id")
        self.assertEqual(membership, lane.read_bytes())
        rows = f.task_rows()
        self.assertEqual([(r.task_id, r.progress) for r in rows], [("A-1", "[ ]"), ("A-2", "[ ]")])
        self.assertFalse(f.rig.sent)

        # Feed the actual inserted row and dependency to TD's existing card port.
        added = rows[1]
        new = "task:alpha/" + added.task_id
        world = f.rig.world
        world.cards += (replace(card(new, row_order=1),
            source=f"projects/alpha/tasks.md:{added.line}",
            dependencies=("task:alpha/" + added.depends_on,)),)
        world.graph = replace(world.graph, project_tasks={"project:alpha": (TASK, new)})
        world.observation = replace(world.observation, cards=world.cards, scope=world.graph)
        return new, added.line

    def test_amendment_keeps_the_ordinary_readiness_and_custody_gates(self):
        new, line = self.insert_task()
        f = self.fx
        snap = f.snapshot()
        for scope in ("project:alpha", "lane:alpha"):
            self.assertEqual([(r.task, r.readiness) for r in readiness_view(snap, scope)],
                             [(TASK, "READY"), (new, "WAITING")])
        self.assertIsNone(snap.tasks[new].holder)
        self.refused(self.run_command("task-ready", new), "task-not-ready",
                     f"projects/alpha/tasks.md:{line}")
        self.refused(self.run_command("task-claim", new, "--session", DISPATCHER.ref,
                     "--holder", HOLDER, "--request", "fixture", "--operation", "added"),
                     "task-not-ready")
        self.success(self.run_command("task-ready", TASK))
        f.actor = HOLDER_KEY
        self.refused(f.claim(), "actor-not-allowed")
        self.assertFalse(f.rig.sent)
        f.actor = DISPATCHER
        self.success(f.claim())
        state = f.snapshot().tasks[TASK]
        self.assertEqual(state.holder, HOLDER_KEY)
        self.refused(f.claim(operation="another"), "custody-conflict")
        self.refused(f.release(attempt="another"), "stale-attempt")
        self.success(f.release(attempt=state.attempt))
        self.assertIsNone(f.snapshot().tasks[TASK].holder)

    def test_inserted_work_is_claimable_after_its_dependency_lands(self):
        new, _ = self.insert_task()
        f = self.fx
        f.history()
        self.success(f.accept())
        self.success(self.run_command("task-ready", new))
        self.success(self.run_command("task-claim", new, "--session", DISPATCHER.ref,
                     "--holder", HOLDER, "--request", "fixture", "--operation", "added"))
        self.assertEqual(f.snapshot().tasks[new].holder, HOLDER_KEY)

    def test_exact_review_stop_retains_hold_and_consumed_round(self):
        """A reserved review stop keeps its hold, report and consumed round.

        The workspace review ledger owns the reservation; the manifests read
        the pack's ``Task``/``Reviewer``/``Round``/``Base``/``Head``/
        ``Reservation`` prose and the ``software_policy`` export's
        ``ReviewRequest``/``ReviewReport``, so a mismatch against either is
        refused at its own guard and the consumed round survives the verdict.
        """
        f = self.fx
        reservation = f"[ ] reserved 1/1 reviewer-2 {'b' * 40}..{HEAD}"
        f.request = ReviewRequest("alpha", "R", 1, "reviewer-2", "b" * 40, HEAD)
        labels = {"Task": "R", "Reviewer": "reviewer-2", "Round": "1",
                  "Base": "b" * 40, "Head": HEAD, "Reservation": reservation}
        f.author_pack(plan=_doc("plan.md", Status="active", Owner="manager-1"),
                      inputs=_doc("inputs.md", **labels),
                      tasks=_tasks("| R Final review | S | — | R | independent verdict |"))
        start = ("review-start", "alpha", "R")
        verdict = ("review-verdict", "alpha", "R")
        # The stop names one exact head; a workspace that has advanced refuses.
        f.head = "c" * 40
        self.refused(self.run_command(*start), "field-in-denied", "#current-head")
        f.head = HEAD
        self.success(self.run_command(*start))
        self.assertEqual(f.task_rows()[0].progress, reservation)
        f.report = ReviewReport(f.request, "HOLD", "report.md")
        progress = f"[ ] [HOLD 1/1](report.md) fix R.1 {reservation[4:]}"
        hold = {**labels, "Verdict": "HOLD", "Report": "report.md",
                "Dispositions": "fix R.1", "Progress": progress}
        # A reservation the projection cannot match is refused, not rewritten.
        f.author_inputs(**{**hold, "Reservation": reservation.replace("reviewer-2", "other")})
        self.refused(self.run_command(*verdict), "field-in-denied", "#same-reservation")
        f.author_inputs(**hold)
        # The verdict belongs to the reserved row, not another review stop.
        f.report = replace(f.report, request=replace(f.request, row="RS1"))
        self.refused(self.run_command(*verdict), "field-in-denied", "#reserved-task")
        f.report = replace(f.report, request=f.request)
        f.author_inputs(**{**hold, "Verdict": "ACCEPT"})
        self.refused(self.run_command(*verdict), "field-in-denied", "#same-result")
        f.author_inputs(**hold)
        self.success(self.run_command(*verdict))
        self.assertEqual(f.task_rows()[0].progress, progress)
        # A consumed HOLD is recorded as review evidence: it completes nothing.
        self.assertIsNone(live_task_states(f.root, "alpha")["R"].done)
        # The consumed round stays spent: neither a repeat verdict nor another
        # start of the same stop is admitted.
        f.author_inputs(**{**hold, "Verdict": "ACCEPT",
                           "Progress": "[x] [ACCEPT](other.md)"})
        self.refused(self.run_command(*verdict), "field-in-denied", "#same-reservation")
        self.refused(self.run_command(*start), "field-in-denied", "#unspent")
        self.assertIn("[HOLD 1/1](report.md) fix R.1", f.task_rows()[0].progress)
        self.assertFalse(f.rig.sent)

    def test_a_hold_recorded_with_only_a_verdict_spends_the_review_stop(self):
        f = self.fx
        f.request = ReviewRequest("alpha", "R", 1, "reviewer-2", "b" * 40, HEAD)
        reservation = f"[ ] reserved 1/1 reviewer-2 {'b' * 40}..{HEAD}"
        f.author_pack(plan=_doc("plan.md", Status="active", Owner="manager-1"),
                      inputs=_doc("inputs.md", Task="R", Reviewer="reviewer-2", Round="1",
                                  Base="b" * 40, Head=HEAD, Reservation=reservation),
                      tasks=_tasks("| R Final review | S | — | R | independent verdict |"))
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as error:
            status = cli.main(["--root", str(f.root), "task-events", "emit", "--plan", "alpha",
                               "--task", "R", "--kind", "evidence", "--actor", "reviewer-2",
                               "--meta", '{"verdict": "HOLD"}'])
        self.assertEqual(status, 0, error.getvalue())
        self.refused(self.run_command("review-start", "alpha", "R"),
                     "field-in-denied", "#unspent")
        self.assertEqual(f.task_rows()[0].progress, "[ ] [HOLD 1/1]")
        # Replacement wording reads open again; the round stays spent.
        TaskEventStore(f.root, "alpha").append_with_retry(
            [new_event("alpha", "R", "evidence", "worker", meta={"status": "[ ]"})])
        self.assertEqual(f.task_rows()[0].progress, "[ ]")
        self.refused(self.run_command("review-start", "alpha", "R"),
                     "field-in-denied", "#round-unspent")
        self.assertIn("R", review_limits.recorded_reviews("alpha", f.root).rounds)
        self.assertEqual(f.task_rows()[0].progress, "[ ]")

    def test_counted_review_stop_keeps_the_ledger_counter(self):
        """A counted pack's real review row starts, recovers and verifies.

        Otto's own packs record an unspent stop as ``[ ] rounds used: 0 of 1``
        (``scripts/review-stops.toml`` ``counters = true``). ``#unspent`` reads
        the workspace's accepted open projection from its ``software_policy``
        export, so the declared ``review-start`` admits that real row instead of
        refusing it; the reservation the workspace authors keeps the counter,
        and the verdict restores the spent one.
        """
        f = self.fx
        f.open_progress = COUNTED_OPEN
        receipt = "https://github.com/banodoco/otto/issues/135#issuecomment-7760110837"
        reservation = f"{COUNTED_OPEN} reserved 1/1 reviewer-2 {'b' * 40}..{HEAD}"
        f.request = ReviewRequest("alpha", "R", 1, "reviewer-2", "b" * 40, HEAD)
        labels = {"Task": "R", "Reviewer": "reviewer-2", "Round": "1",
                  "Base": "b" * 40, "Head": HEAD, "Reservation": reservation}
        plan = _doc("plan.md", Status="active", Owner="manager-1")
        start = ("review-start", "alpha", "R")
        verdict = ("review-verdict", "alpha", "R")
        # The protected checker reads the counted forms: the row this workspace
        # declares open is unspent, and the uncounted starter row is not it.
        self.assertEqual(review_limits.progress(COUNTED_OPEN, "R", COUNTED), (0, None))
        f.author_pack(plan=plan, inputs=_doc("inputs.md", **labels),
                      tasks=_tasks("| R Final review | S | — | R | independent verdict |"))
        self.refused(self.run_command(*start), "field-in-denied", "#unspent")
        # The real row starts, and the reservation preserves its counter.
        f.author_pack(plan=plan, inputs=_doc("inputs.md", **labels),
                      tasks=_historical_tasks(
                          f"| R Final review | S | — | R | independent verdict | {COUNTED_OPEN} |"))
        self.success(self.run_command(*start))
        reserved = f.task_rows()[0].progress
        self.assertEqual(reserved, reservation)
        self.assertTrue(reserved.startswith(COUNTED_OPEN))
        # Recovery re-reads the same reservation: a repeat start is refused and
        # a projection the reservation cannot match is refused, not rewritten.
        self.refused(self.run_command(*start), "field-in-denied", "#unspent")
        f.report = ReviewReport(f.request, "HOLD", receipt)
        progress = f"[ ] [HOLD 1/1]({receipt}) rounds used: 1 of 1"
        hold = {**labels, "Verdict": "HOLD", "Report": receipt,
                "Dispositions": "fix R.1", "Progress": progress}
        f.author_inputs(**{**hold, "Reservation": reservation.replace("reviewer-2", "other")})
        self.refused(self.run_command(*verdict), "field-in-denied", "#same-reservation")
        f.author_inputs(**hold)
        self.success(self.run_command(*verdict))
        self.assertEqual(f.task_rows()[0].progress, progress)
        # The counter survives the round, on a card the HOLD did not complete.
        self.assertIsNone(live_task_states(f.root, "alpha")["R"].done)
        f.author_inputs(**{**hold, "Verdict": "ACCEPT", "Progress": "[x] [ACCEPT](other.md)"})
        self.refused(self.run_command(*verdict), "field-in-denied", "#same-reservation")
        self.refused(self.run_command(*start), "field-in-denied", "#unspent")
        self.assertEqual(f.task_rows()[0].progress, progress)
        self.assertFalse(f.rig.sent)

    def test_five_column_counted_stop_agrees_across_every_reader(self):
        """One round, seen identically by the transition and all three scripts."""
        f = self.fx
        receipt = "https://github.com/banodoco/otto/issues/135#issuecomment-7760110837"
        reservation = f"[ ] reserved 1/1 reviewer-2 {'b' * 40}..{HEAD}"
        f.request = ReviewRequest("alpha", "R", 1, "reviewer-2", "b" * 40, HEAD)
        labels = {"Task": "R", "Reviewer": "reviewer-2", "Round": "1",
                  "Base": "b" * 40, "Head": HEAD, "Reservation": reservation}
        inputs = _doc("inputs.md", **labels,
                      **{"Review rounds": "RS1 and R, one round each (owner, recorded)."})
        tasks = _tasks("| R Final review, one round | S | — | R | independent verdict |")
        f.author_pack(plan=_doc("plan.md", Status="active", Owner="manager-1"),
                      inputs=inputs, tasks=tasks)
        spec = {"stops": ("R",), "routes": ("S",), "counters": True}
        # The fleet reader takes the same rows and event ref from its own layout.
        projects = ["alpha", *(f"other-{n}" for n in range(6))]
        brief = f.root / fleet_tasks.BRIEF
        brief.parent.mkdir(parents=True)
        brief.write_text(
            f"**Lane:** {fleet_tasks.LANE}\n\n## Relationships\n\n" + TABLE + "".join(
                f"| includes-project | project:{name} | included |\n" for name in projects))
        for name in projects:
            path = f.root / "dev/projects" / name / "tasks.md"
            path.parent.mkdir(parents=True)
            path.write_text(
                "**Task ids:** R.\n\n| Task / outcome | Route | Depends on | Scope | Focused proof |\n"
                "| --- | --- | --- | --- | --- |\n| R Final review, one round | S | — | R | verdict |\n")

        def readers():
            # The ledger counts the spent round; the fleet reader separates the
            # spent round (``review_consumed``) from dependency satisfaction
            # (``done``). A HOLD spends the one round and releases nothing.
            reviews = review_limits.recorded_reviews("alpha", f.root)
            used = review_limits.parse(inputs, tasks, spec, reviews)["R"][0]
            card = fleet_tasks.inventory(f.root)[0]
            return used, card["review_consumed"], card["done"]

        def git(command, *args):
            if command == "show":
                if args[0].endswith("review-stops.toml"):
                    return ('[projects]\n"alpha" = { stops = ["R"], routes = ["S"], '
                            'counters = true }\n')
                return inputs if args[0].endswith("inputs.md") else tasks
            if command == "merge-base":
                return ""
            if args[-1] == "--git-common-dir":
                return str(f.root)  # the rig keeps its refs in a bare repository
            return HEAD

        request = dict(project="alpha", row="R", round=1, reviewer="reviewer-3",
                       base="b" * 40, head=HEAD)
        self.assertEqual(readers(), (0, False, False))
        self.success(self.run_command("review-start", "alpha", "R"))
        self.assertEqual(readers(), (0, False, False))
        f.report = ReviewReport(f.request, "HOLD", receipt)
        f.author_pack(plan=_doc("plan.md", Status="active", Owner="manager-1"), tasks=tasks,
                      inputs=_doc("inputs.md", **labels, Verdict="HOLD", Report=receipt,
                                  Dispositions="fix R.1",
                                  Progress=f"[ ] [HOLD 1/1]({receipt})"))
        self.success(self.run_command("review-verdict", "alpha", "R"))
        self.assertEqual(readers(), (1, True, False))
        with patch.object(review_budget, "git", side_effect=git):
            with self.assertRaisesRegex(ValueError, "used 1 of 1"):
                review_budget.authority(request, fresh=True)
        self.refused(self.run_command("review-start", "alpha", "R"),
                     "field-in-denied", "#unspent")

    # ``task-close`` joins the authored pack to the TD terminal receipt. The
    # ``SoftwareWorkspace.observe()`` fixture used to inject the join's
    # ``task``/``merged`` state and the landing proof; on the packaged rig the
    # accepted TD snapshot and the ``software_proofs`` export supply both, so a
    # scenario seeds ``history(closed=True)`` and the ``software_policy`` export
    # and authors the rest as pack prose.
    CLOSE_FACTS = {"Status": "active", "Owner": "manager-1", "Review": "no-review",
                   "Reason": REASON, "Landing": HEAD, "Closure": "close-1",
                   "Attempt": "reserve-a1", "Task": "A-1", "Proof head": HEAD,
                   "Remaining claims": "none"}

    def close_pack(self, tasks=None, **overrides):
        """Author ``projects/alpha`` with the ``task-close`` pack facts.

        ``tasks`` defaults to a fresh unchecked row; a scenario that has
        already closed the task passes the repaired row so a later
        ``project-complete`` reads the same authored progress.
        """
        fields = {**self.CLOSE_FACTS, **overrides}
        self.fx.author_pack(plan=_doc("plan.md", **fields),
                            inputs=_doc("inputs.md", **{"Scope decision": "lib"}),
                            tasks=_tasks() if tasks is None else tasks)

    def test_close_is_refused_until_the_terminal_acceptance_lands(self):
        """A TD snapshot with no MERGED event refuses the close."""
        f = self.fx
        f.history()
        with patch("otto.packs.delivery.delivery_guards._git", side_effect=_read_git):
            self.close_pack()
            # The packaged reader refuses at the accepted-terminal guard over an
            # unaccepted snapshot. The legacy fixture reached the same guard by
            # leaving ``task`` unset.
            self.refused(self.run_command("task-close", "alpha", "A-1"),
                         "field-in-denied", "#accepted-terminal")

    def test_close_only_repairs_the_accepted_projection_and_keeps_the_reason(self):
        """Every ``task-close`` guard refuses a pack that disagrees with TD."""
        f = self.fx
        f.history(closed=True)
        with patch("otto.packs.delivery.delivery_guards._git", side_effect=_read_git):
            self.close_pack()
            before = f.tasks.read_bytes()
            for label, bad, code, source in (
                    ("Reason", " ", "field-missing", "#reason"),
                    ("Reason", "not recorded", "field-in-denied", "#recorded-reason"),
                    ("Attempt", "old-attempt", "field-in-denied", "#same-attempt"),
                    ("Review", "not recorded", "field-in-denied", "#disposition"),
                    ("Proof head", "c" * 40, "field-in-denied", "#integrated-proof"),
                    ("Closure", "another", "field-in-denied", "#accepted-terminal"),
                    ("Landing", "d" * 40, "field-in-denied", "#landing")):
                with self.subTest(label=label):
                    self.close_pack(**{label: bad})
                    self.refused(self.run_command("task-close", "alpha", "A-1"), code, source)
            self.assertEqual(before, f.tasks.read_bytes())
            self.close_pack()
            # A review policy that demands an exact reviewed head refuses a
            # disposition the pack has not recorded.
            f.required_review = "ACCEPT"
            self.refused(self.run_command("task-close", "alpha", "A-1"),
                         "field-in-denied", "#review-policy")
            f.required_review = "no-review"
            self.success(self.run_command("task-close", "alpha", "A-1"))
            row = f.task_rows()[0]
            self.assertTrue(row.progress.startswith(
                f"[x] [MERGED](close-1) no-review — {REASON}"), row.progress)
            self.assertIn("remaining claims none", row.progress)
            # The repaired row is no longer an open projection.
            self.refused(self.run_command("task-close", "alpha", "A-1"),
                         "field-in-denied", "#open-projection")
            # ``project-complete`` is reachable here: the ``software_policy``
            # export supplies the verified landing ``head`` for it
            # (``_POLICY_COMMANDS``), so a pack whose ``Landing`` disagrees is
            # refused at ``#landing`` and a matching pack completes. Completion
            # reads the status ``task-close`` recorded on the event ref.
            complete = {"Scope accounted": "all accepted", "Review disposition": REASON}
            self.close_pack(**{"Landing": "d" * 40, **complete})
            self.refused(self.run_command("project-complete", "alpha"),
                         "field-in-denied", "#landing")
            self.close_pack(**complete)
            self.success(self.run_command("project-complete", "alpha"))
            self.assertIn("**Status:** done", (f.pack / "plan.md").read_text())


#: LS-2: the declarative base a bounded delegation amends. It resolves ``go``
#: for nobody on its own, so the grant below is what carries the lead's
#: programme authority -- and its canonical content hash is what binds the grant
#: to the exact base rule it was authored against.
LEAD_LEDGER_BASE = """\
schema = 1
default = "ask_lead"

[[rules]]
id = "lead-core"
actor = "lead"
action = "*"
decision = "ask_lead"
notify = "silent"
"""
LEAD_LEDGER_PATH = ".otto/permissions.toml"
LEAD_ROW = ("[actor: lead, blocks: project:alpha, status: open] Place A-1 in the "
            "current lane")
CREDENTIAL_ROW = ("[actor: owner, blocks: task:alpha/A-2, status: open] Rotate the "
                  "deployment credential")
PROJECT_OWNER_ROW = ("[actor: owner, blocks: project:alpha, status: open] Confirm the "
                     "published scope")


def delegation_ledger(*, expires='2099-01-01T00:00:00Z') -> str:
    """The witness ledger with one explicit, bounded grant for the lead's actions.

    The grant is bound to the base rule's canonical content hash, as
    ``otto.permissions`` requires of a grant, and bounded by ``expires``: an
    absent, expired, revoked (hash-mismatched) or unbounded grant is no
    delegation, so the lead's own decisions resolve only while the workspace's
    trusted effective ledger carries this one.
    """
    from otto.permissions import parse_source, rule_content_hash

    bound = rule_content_hash(parse_source(LEAD_LEDGER_BASE).rules[0])
    lines = [LEAD_LEDGER_BASE, "", "[[rules]]", 'id = "lead-delegation"',
             'actor = "lead"', 'action = "*"', 'decision = "go"',
             'notify = "silent"']
    if expires is not None:
        lines.append(f'expires = "{expires}"')
    lines += [f'supersedes = "lead-core"', f'supersedes_hash = "{bound}"',
              "revision = 1"]
    return "\n".join(lines) + "\n"


class PackagedDecisionAuthorityTests(unittest.TestCase):
    """LS-2 (c): the matched ready/claim templates scope decision authority.

    The packaged ``software.lifecycle`` reader supplies the deciding role of the
    hold that applies to the invocation, and the two manifests' declared
    ``decision-authority`` guard refuses anything but the lead's own. A lead
    decision is acted on under the witness declaration's **explicit, bounded**
    delegation (the permission ledger's own grant); an owner decision still
    needs the owner. The witness enrols its own ledger and never the real
    ``dev/otto.toml``, whose enrollment stays a deferred pin-change item.
    """

    def setUp(self):
        self.fx = PackagedWorkspace(self)
        self.fx.select()
        self.fx.set_dispatcher(DISPATCHER)
        patcher = patch.object(
            HBPort, "prepare",
            lambda hb, binding, message, sender: self.fx.prepare(binding, message, sender))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_command(self, name, *args, dry_run=False):
        self.fx.refresh()
        return invoke(self.fx.workspace, name, args, dry_run=dry_run)

    def success(self, name, *args):
        receipt = self.run_command(name, *args)
        self.assertTrue(receipt.ok, receipt.render())
        return receipt

    def refused(self, name, *args):
        receipt = self.run_command(name, *args)
        self.assertEqual(receipt.status, "refused", receipt.render())
        return receipt

    def enroll(self, ledger):
        """Enrol this isolated witness's declaration in its own ledger."""
        path = self.fx.root / "otto.toml"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "version = 1\n", f'version = 1\npermissions = "{LEAD_LEDGER_PATH}"\n', 1),
            encoding="utf-8")
        folder = self.fx.root / ".otto"
        folder.mkdir(exist_ok=True)
        (folder / "permissions.toml").write_text(ledger, encoding="utf-8")

    def author(self, *rows, **overrides):
        """Author the pack the installed manifests read, with ``rows`` decided."""
        fields = {"Scope decision": "lib", "Prior art": "existing interface",
                  "Approach": "the packaged reader", "Challenge": "no material risk",
                  "Taste / UX check": "no user-visible surface",
                  "Proof and limits": "consumer loads the pack",
                  "Review rounds": "one final round"}
        fields.update(overrides)
        inputs = _doc("inputs.md", **fields)
        inputs = inputs.replace(
            "## Owner decisions",
            "## Owner decisions\n\n" + "".join(f"- [ ] {row}\n" for row in rows), 1)
        self.fx.author_pack(plan=_doc("plan.md", Status="queued", Owner="Unassigned",
                                      Estimate="one window"),
                            inputs=inputs, tasks=_tasks())

    def started(self, *rows):
        """Author the pack with the custody facts ``project-claim`` reads."""
        self.author(*rows, **{"Run start": "start-1", "Board": "board:alpha",
                              "Holder": "manager-1"})

    def test_a_delegated_lead_decision_starts_the_project_without_an_owner_turn(self):
        f = self.fx
        self.enroll(delegation_ledger())
        self.started(LEAD_ROW, CREDENTIAL_ROW)
        # The early phase is authorized and proceeds; the later credential hold
        # is scoped to the card it names and does not refuse the project.
        self.success("project-ready", "alpha")
        self.success("project-claim", "alpha")
        self.assertIn("**Owner:** manager-1", (f.pack / "plan.md").read_text())

    def test_an_undelegated_lead_decision_refuses_the_start(self):
        # No enrolment: the trusted effective ledger is the packaged defaults,
        # which carry no grant, so the lead's decision is not authorized to act.
        self.started(LEAD_ROW)
        refused = self.refused("project-claim", "alpha")
        self.assertIn("delegation-refused", {g.code for g in refused.findings},
                      refused.render())
        self.assertIn("projects/alpha/inputs.md#owner-decisions", refused.render())

    def test_an_owner_hold_is_refused_by_the_declared_claim_guard(self):
        self.enroll(delegation_ledger())
        self.started(PROJECT_OWNER_ROW)
        refused = self.refused("project-claim", "alpha")
        self.assertIn(("field-in-denied",
                       "templates/dispatch/project-claim.toml#decision-authority"),
                      {(g.code, g.source) for g in refused.findings}, refused.render())
        self.assertIn("pending-scope", {g.code for g in refused.findings},
                      refused.render())

    def test_an_expired_delegation_refuses_the_start(self):
        self.enroll(delegation_ledger(expires="2000-01-01T00:00:00Z"))
        self.started(LEAD_ROW)
        refused = self.refused("project-claim", "alpha")
        self.assertIn("delegation-refused", {g.code for g in refused.findings},
                      refused.render())
