"""P2-6 (F5): the lifecycle's trusted state, exact head equality and dry plans.

``values = [{arg = "head"}, {state = "head"}]`` names the requested head *and*
the independently verified one: the recorded field must equal **both**, never
either, so a mismatch refuses instead of passing on membership. The packaged
``software.lifecycle`` reader reads the workspace's trusted ``software_policy``
export for its own policy-command allowlist; the engine composes that same
channel for the rest of the delivery lifecycle (``task-accept``, ``task-claim``,
``task-release``, ``submit``), which reads the same trusted facts, and stays
fail-closed when the workspace exports none.

The second half is the consumer rig: a workspace that declares ``[dispatch]``
and selects ``packaged:software`` but installs no lifecycle declaration of its
own, so all seven packaged declarations resolve from
``templates/delivery/transitions/`` while their ``actor``/``allowed``/
``holder``/``round``/``board`` facts resolve through the declared dispatch
binding and the workspace's own ``software_policy`` export.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from otto import builtins
from otto.config import load_workspace
from otto.bootstrap.packaged_rules import _trusted_lifecycle_state
from otto.declarations import (EveryValue, Invocation, LIFECYCLE_COMMANDS, StateRead,
                               _resolve_inputs, declaration_stems, load_rule_registry)
from otto.packs.delivery.delivery_guards import delivery_selected
from otto.task_events import TaskEventStore, new_event
from otto.transitions import DELIVERY_LIFECYCLE, invoke, resolve_packed

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
HEAD = "a" * 40
OTHER = "b" * 40

# The repo's dispatch test rigs are imported by name under the suite's own
# discovery (and CI's shard runner), both of which put ``tests/`` on
# ``sys.path``; ``python -m unittest tests.test_p2_6_lifecycle_state`` imports
# this module by package path, where it is not. Reuse the rigs rather than
# copying them.
if str(PACKAGE_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT / "tests"))

from test_dispatch_commands import ORCHESTRATOR  # noqa: E402
from test_dispatch_events import SRC, actor_key  # noqa: E402
from test_sw2_lifecycle import (CUSTODY, REASON, READER_MODULE,  # noqa: E402
                                PackagedWorkspace, _read_git)


def _offline_board_api(method, endpoint, payload=None, *, credentials):
    """The board REST seam, offline: the two identity reads a dry plan makes.

    A dry plan resolves credentials (``GET /user``) and lists the destination
    for the marker, and never writes: any other request would be a post, which
    a dry plan must not make.
    """
    if method == "GET" and endpoint == "/user":
        return {"login": "fixture-poster"}
    if method == "GET":
        return []
    raise AssertionError(f"a dry plan must not write to the board: {method} {endpoint}")

TOML = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[adapters]
module = "adapter.py"
[kinds.project]
name = "projects"
files = ["projects/*/plan.md"]
[transitions]
directory = "transitions"
rules = "packaged:software"

''' + (PACKAGE_ROOT / "templates/delivery/declarations.toml").read_text(encoding="utf-8") + '''
[delivery]
planning_origins = ["https://github.com/example/example.git"]
planning_ref = "refs/heads/main"
'''

ADAPTER = '''\
def software_policy(invocation, session):
    return {
        "head": "a" * 40,
        "holder": "manager-1",
        "claimable_progress": "[ ]",
        "open_progress": "[ ]",
        "board": {"repository": "example/plan", "number": 61},
    }
'''


def _handle(fields):
    record = SimpleNamespace(fields=fields, status="active")
    return builtins.RecordHandle("evidence", SimpleNamespace(kind="evidence", id="alpha"),
                                 "plan.md", "identity", record)


class ExactHeadEqualityTests(unittest.TestCase):
    def test_a_multi_value_candidate_list_is_an_equality_not_a_membership(self):
        env = {"args": {"head": OTHER}, "state": {"head": HEAD}}
        bound = _resolve_inputs({"values": [{"arg": "head"}, {"state": "head"}]}, env)
        self.assertIsInstance(bound["values"], EveryValue)
        refused = builtins.guard("field-in",
                                 {**bound, "record": _handle({"head": OTHER}), "field": "head"},
                                 "src")
        self.assertEqual([finding.code for finding in refused], ["field-in-denied"])
        # Membership would have passed the requested value alone; equality holds
        # only when the field equals the requested *and* the verified value.
        both = _resolve_inputs({"values": [{"arg": "head"}, {"state": "head"}]},
                               {"args": {"head": HEAD}, "state": {"head": HEAD}})
        self.assertEqual(builtins.guard(
            "field-in", {**both, "record": _handle({"head": HEAD}), "field": "head"}, "src"), [])

    def test_an_absent_verified_value_fails_closed(self):
        env = {"args": {"head": HEAD}, "state": {}}
        bound = _resolve_inputs({"values": [{"arg": "head"}, {"state": "head"}]}, env)
        refused = builtins.guard("field-in",
                                 {**bound, "record": _handle({"head": HEAD}), "field": "head"},
                                 "src")
        self.assertEqual([finding.code for finding in refused], ["field-in-denied"])

    def test_a_literal_value_list_stays_a_membership_set(self):
        bound = _resolve_inputs({"values": {"literal": ["ACCEPT", "no-review"]}}, {})
        self.assertNotIsInstance(bound["values"], EveryValue)
        self.assertEqual(builtins.guard(
            "field-in", {**bound, "record": _handle({"review": "ACCEPT"}), "field": "review"},
            "src"), [])


class TrustedLifecycleStateTests(unittest.TestCase):
    """The engine composes the one existing trusted channel for the lifecycle."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="otto-p2-6-lifecycle-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "transitions").mkdir()
        (self.root / "pipelines").mkdir()
        (self.root / "pipelines/delivery.toml").write_bytes(
            (PACKAGE_ROOT / "templates/delivery/delivery.toml").read_bytes())
        (self.root / "otto.toml").write_text(TOML, encoding="utf-8")
        (self.root / "adapter.py").write_text(ADAPTER, encoding="utf-8")
        (self.root / "projects/alpha").mkdir(parents=True)
        (self.root / "projects/alpha/plan.md").write_text("# Alpha\n\n**Status:** active\n",
                                                          encoding="utf-8")
        (self.root / "projects/alpha/tasks.md").write_text("# Tasks\n", encoding="utf-8")
        self.workspace = load_workspace(self.root, validate_registrations=False)

    def reader(self):
        base = lambda invocation: StateRead({"source": "rev-1"})  # noqa: E731
        return _trusted_lifecycle_state(self.workspace, None, base)

    def test_the_lifecycle_reads_the_trusted_policy_state(self):
        for name in sorted(LIFECYCLE_COMMANDS):
            with self.subTest(command=name):
                invocation = SimpleNamespace(command=name, workspace=self.workspace,
                                             root=self.root)
                values = self.reader()(invocation).values
                self.assertEqual(values["head"], HEAD)
                self.assertEqual(values["board"], {"repository": "example/plan", "number": 61})
                # The pack reader's own values still win where both name a key.
                self.assertEqual(values["source"], "rev-1")

    def test_a_command_outside_the_lifecycle_is_left_alone(self):
        invocation = SimpleNamespace(command="project-new", workspace=self.workspace,
                                     root=self.root)
        self.assertEqual(dict(self.reader()(invocation).values), {"source": "rev-1"})

    def test_a_workspace_without_the_export_is_left_alone(self):
        (self.root / "adapter.py").write_text("VALUE = 1\n", encoding="utf-8")
        workspace = load_workspace(self.root, validate_registrations=False)
        reader = _trusted_lifecycle_state(
            workspace, None, lambda invocation: StateRead({"source": "rev-1"}))
        invocation = SimpleNamespace(command="task-accept", workspace=workspace, root=self.root)
        self.assertEqual(dict(reader(invocation).values), {"source": "rev-1"})

    def test_an_export_that_raises_or_returns_a_non_mapping_fails_closed(self):
        for body in ("def software_policy(invocation, session):\n    raise ValueError('no')\n",
                     "def software_policy(invocation, session):\n    return 7\n"):
            with self.subTest(body=body):
                (self.root / "adapter.py").write_text(body, encoding="utf-8")
                workspace = load_workspace(self.root, validate_registrations=False)
                reader = _trusted_lifecycle_state(
                    workspace, None, lambda invocation: StateRead({"source": "rev-1"}))
                invocation = SimpleNamespace(command="task-accept", workspace=workspace,
                                             root=self.root)
                self.assertEqual(dict(reader(invocation).values), {"source": "rev-1"})

# ---------------------------------------------------------------------------
# F5: the seven packaged lifecycle declarations over a real ``[dispatch]``
# ---------------------------------------------------------------------------

#: The reservation text this rig's task row carries. The packaged
#: ``task-claim`` guards the row twice -- ``reservable-row`` against the
#: workspace's ``claimable_progress`` and ``holder`` against both the
#: ``--holder`` argument and the trusted ``holder`` -- so the rig's claimable
#: text, its trusted holder and the row it reads are one value. A workspace
#: whose claimable text named something else would (correctly) refuse.
ROW_HOLDER = "manager-1"

#: The progress text the pack records for the row. Every row-writing
#: declaration reconciles the row to the pack's ``**Progress:**`` text, which
#: must agree with the event the declaration records: only the two ticking
#: declarations and an ``ACCEPT`` verdict carry a ticked terminal receipt. A row
#: that already carried the text would plan no write at all.
PACK_PROGRESS = "[ ] reserved manager-1"
ACCEPTED_PROGRESS = {
    "task-close": "[x] [MERGED](close-1)",
    "task-accept": "[x] [MERGED](close-1)",
    "review-verdict": "[x] [ACCEPT](report.md)",
}

_POLICY_ANCHOR = '"report": fx.report, "source": fx.facts.get("source")}'
assert _POLICY_ANCHOR in READER_MODULE, "the SW rig's policy export moved"

#: The SW rig's adapter, extended with the four trusted facts the *delivery*
#: declarations read from the same ``software_policy`` channel: the row's
#: ``holder`` and its ``claimable_progress`` (``task-claim``/``task-release``),
#: the round under review (``review-verdict``) and the plan board every posting
#: section addresses.
DISPATCH_READER = READER_MODULE.replace(_POLICY_ANCHOR, _POLICY_ANCHOR[:-1] + ''',
            "holder": fx.holder, "claimable_progress": fx.claimable_progress,
            "review_round": fx.review_round,
            "board": {"repository": "fixture/one", "number": 61}}''')


class DispatchLifecycleRig(PackagedWorkspace):
    """The SW rig declaring ``[dispatch]``, with **no** lifecycle installed.

    ``PackagedWorkspace`` installs TD's own ``templates/dispatch/{task-claim,
    task-accept,task-release}.toml`` into the workspace, and an authored
    declaration always wins over packaged code, so those three names would be
    answered by the workspace instead of by the pack. This rig installs none of
    them: the workspace declares ``[dispatch]`` and selects
    ``packaged:software``, and all seven lifecycle names resolve from
    ``templates/delivery/transitions/``. Its adapter is the SW rig's, extended
    with the extra trusted facts the delivery declarations read
    (:data:`DISPATCH_READER`).
    """

    def __init__(self, test):
        super().__init__(test)
        self.holder = ROW_HOLDER
        self.claimable_progress = ROW_HOLDER
        self.review_round = "R1"
        # ``review-verdict``'s ``open-round`` guard reads the pack's recorded
        # disposition ``review`` and requires it to equal this workspace's
        # accepted-open text; the rig records ``ACCEPT``, so it names it here.
        self.open_progress = "ACCEPT"
        self.request = "review-request-1"
        self.report = "# Review verdict\n\n**Verdict:** ACCEPT\n"

    def _write_workspace(self):
        super()._write_workspace()
        (self.rig.root / "reader.py").write_text(DISPATCH_READER, encoding="utf-8")
        directory = Path(SRC).parent.parent
        for name in CUSTODY:
            (self.rig.root / directory / (name + ".toml")).unlink()
        self.workspace = load_workspace(self.rig.root)

    def author_lifecycle_pack(self, progress=PACK_PROGRESS):
        """Author ``projects/alpha`` as the pack the seven declarations read.

        Every label is a fact one of the seven guards reads, not a placeholder:
        identity (``Task``), the row's reservation text (``Progress``), the
        recorded review facts (``Review``/``Review round``/``Review range``/
        ``Review request``/``Reason``) and the terminal receipt the ``task-close``
        join reconciles against the accepted TD snapshot (``Landing``/
        ``Closure``/``Attempt``/``Proof head``/``Remaining claims``/
        ``Reservation``/``Release``/``Merge``).
        """
        self.pack.mkdir(parents=True, exist_ok=True)
        fields = {"Task": "A-1", "Status": "active", "Owner": ROW_HOLDER,
                  "Review": self.open_progress, "Reason": REASON, "Head": self.head,
                  "Landing": self.head, "Closure": self.closure, "Attempt": "reserve-a1",
                  "Proof head": self.head, "Remaining claims": "none",
                  "Reservation": "reserve-a1", "Release": "release-1", "Merge": "merge-1",
                  "Progress": progress, "Review round": self.review_round,
                  "Review range": "b..c", "Review request": self.request,
                  "Document": "the board document", "Format": "board", "Sender": "worker"}
        (self.pack / "plan.md").write_text(
            "# Alpha\n\n" + "".join(f"**{name}:** {value}\n" for name, value in fields.items()),
            encoding="utf-8")
        (self.pack / "inputs.md").write_text(
            "# Inputs\n\n**Scope decision:** lib\n", encoding="utf-8")
        (self.pack / "tasks.md").write_text(
            "# Tasks — Alpha\n\n"
            "| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            f"| A-1 Build | N | — | lib | test build | {ROW_HOLDER} |\n", encoding="utf-8")
        self.facts["source"] = self.revision()
        self.refresh()


class PackagedLifecycleDryPlanTests(unittest.TestCase):
    """F5: the seven packaged declarations dry-plan over a ``[dispatch]`` consumer.

    The consumer declares ``[dispatch]`` and exports the trusted
    ``software_policy``/``software_proofs`` facts and the rig's ``fixture.*``
    ports; the seven declarations are the packaged ones, unmodified. Each is
    dry-planned: every guard reads the declared dispatch authority and the
    workspace's own pack, each plans exactly the row write and the board post it
    declares, and nothing is written. The mismatched-head case is the one
    refusal that must survive F5: ``--head`` is bound to the requested *and* the
    verified head, so a head the pack does not record refuses instead of passing
    on membership.
    """

    #: ``(command, argv, planned changes, planned posts)``, one row per
    #: packaged declaration, in the order the receipt reports them.
    DRY_PLANS = (
        ("task-claim", ("alpha", "A-1", "--session", "s", "--holder", ROW_HOLDER),
         ("record claim of A-1 on refs/otto/tasks/alpha",),
         ("comment on fixture/one#61: alpha",)),
        ("task-release", ("alpha", "A-1", "--session", "s", "--holder", ROW_HOLDER),
         ("record release of A-1 on refs/otto/tasks/alpha",),
         ("comment on fixture/one#61: reserve-a1",)),
        ("task-close", ("alpha", "A-1", "--session", "s"),
         ("record tick of A-1 on refs/otto/tasks/alpha",),
         ("comment on fixture/one#61: close-1",)),
        ("task-accept", ("alpha", "A-1", "--session", "s", "--head", HEAD),
         ("record tick of A-1 on refs/otto/tasks/alpha",),
         ("comment on fixture/one#61: ACCEPT",)),
        ("review-start", ("alpha", "A-1"),
         ("record evidence of A-1 on refs/otto/tasks/alpha",), ()),
        ("review-verdict", ("alpha", "A-1", "--verdict", "ACCEPT", "--round", "R1"),
         ("record tick of A-1 on refs/otto/tasks/alpha",),
         ("comment on fixture/one#61: review-request-1",)),
        ("submit", ("board", "doc.md", "--project", "alpha", "--session", "s",
                    "--as", "worker"),
         (), ("comment on fixture/one#61: alpha",)),
    )

    def setUp(self):
        self.fx = DispatchLifecycleRig(self)
        self.fx.author_lifecycle_pack()
        (self.fx.root / "doc.md").write_text("body\n", encoding="utf-8")
        self.fx.history(closed=True)
        self.fx.actor = ORCHESTRATOR
        self.fx.set_dispatcher(ORCHESTRATOR)
        env = patch.dict(os.environ, {
            "OTTO_BOARD_SEND_STORE": str(self.fx.root / "shared-send.sqlite"),
            "OTTO_BOARD_POSTER": "fixture-poster", "GH_TOKEN": "fake-board-token"})
        env.start()
        self.addCleanup(env.stop)
        for target, kwargs in (("otto.packs.delivery.delivery_guards._git", {"side_effect": _read_git}),
                               # P3-F1b moved the completion/qualification reads
                               # (and their git calls) into the engine.
                               ("otto.transitions._git", {"side_effect": _read_git}),
                               ("otto.effects.github_api",
                                {"side_effect": _offline_board_api})):
            patcher = patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def dry(self, command, argv):
        self.fx.refresh()
        return invoke(self.fx.workspace, command, argv, dry_run=True)

    def lifecycle_state(self, command, **arguments):
        registry = load_rule_registry(self.fx.workspace)
        invocation = Invocation(command, self.fx.root,
                                {"project": "alpha", "task": "A-1", **arguments},
                                workspace=self.fx.workspace)
        return dict(registry.readers["software.lifecycle"].func(invocation).values)

    def snapshot(self):
        """Every authored file, apart from the send store a plan may create."""
        root = self.fx.root
        return {path.relative_to(root).as_posix(): path.read_bytes()
                for path in sorted(root.rglob("*"))
                if path.is_file() and "shared-send" not in path.name}

    def test_the_workspace_declares_dispatch_and_shadows_no_lifecycle_name(self):
        self.assertTrue(delivery_selected(self.fx.workspace))
        self.assertEqual(declaration_stems(self.fx.root, Path(SRC).parent.parent.as_posix()),
                         set())
        for name in sorted(LIFECYCLE_COMMANDS):
            with self.subTest(command=name):
                resolution = resolve_packed(self.fx.workspace, name)
                self.assertIsNotNone(resolution, f"{name} is not declared by the pack")
                declaration, error = resolution
                self.assertIsNone(error)
                self.assertEqual(declaration.path, f"{DELIVERY_LIFECYCLE}/{name}.toml")

    def test_all_seven_dry_plan_their_own_edits_and_posts_without_writing(self):
        self.assertEqual({command for command, _, _, _ in self.DRY_PLANS},
                         set(LIFECYCLE_COMMANDS))
        for command, argv, changes, posts in self.DRY_PLANS:
            with self.subTest(command=command):
                self.fx.author_lifecycle_pack(
                    ACCEPTED_PROGRESS.get(command, PACK_PROGRESS))
                before = self.snapshot()
                receipt = self.dry(command, argv)
                self.assertEqual(receipt.status, "dry-run", receipt.render())
                self.assertEqual(receipt.findings, ())
                self.assertEqual(receipt.errors, ())
                self.assertEqual(tuple(receipt.planned_changes), changes)
                self.assertEqual(tuple(receipt.planned_posts), posts)
                self.assertEqual(self.snapshot(), before)

    def test_a_status_that_contradicts_its_event_refuses_before_the_board_post(self):
        for command, argv, progress in (
                ("task-claim", ("alpha", "A-1", "--session", "s", "--holder", ROW_HOLDER),
                 "[x] [MERGED](close-1)"),
                ("task-accept", ("alpha", "A-1", "--session", "s", "--head", HEAD),
                 "[x] [PR](report.md)"),
                ("review-verdict", ("alpha", "A-1", "--verdict", "REJECT", "--round", "R1"),
                 "[x] [ACCEPT](report.md)")):
            with self.subTest(command=command):
                self.fx.author_lifecycle_pack(progress)
                receipt = self.dry(command, argv)
                self.assertEqual(receipt.status, "refused", receipt.render())
                self.assertEqual([finding.code for finding in receipt.findings], ["task-event"])
                self.assertEqual(tuple(receipt.planned_posts), ())

    def test_a_consumed_review_round_is_never_started_again(self):
        self.fx.author_lifecycle_pack()
        TaskEventStore(self.fx.root, "alpha").append_with_retry(
            [new_event("alpha", "A-1", "evidence", "reviewer", meta={"verdict": "HOLD"}),
             new_event("alpha", "A-1", "evidence", "worker", meta={"status": "[ ]"})])
        receipt = self.dry("review-start", ("alpha", "A-1"))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertEqual([finding.source for finding in receipt.findings],
                         [f"{DELIVERY_LIFECYCLE}/review-start.toml#round-unspent"])

    def test_the_authority_and_policy_facts_resolve_through_the_declaration(self):
        values = self.lifecycle_state("task-claim", session="s", holder=ROW_HOLDER)
        self.assertEqual(values["actor"], ("orchestrator", ORCHESTRATOR.ref))
        self.assertIn(("orchestrator", ORCHESTRATOR.ref), values["allowed"])
        self.assertEqual(values["holder"], ROW_HOLDER)
        self.assertEqual(values["board"], {"repository": "fixture/one", "number": 61})

    def test_an_actor_the_declared_roles_do_not_allow_is_refused(self):
        self.fx.actor = actor_key("actor:workspace/owner/session-owner/g1")
        receipt = self.dry("task-claim", ("alpha", "A-1", "--session", "s",
                                         "--holder", ROW_HOLDER))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertEqual([finding.code for finding in receipt.findings], ["authority-denied"])
        self.assertEqual([finding.source for finding in receipt.findings],
                         [f"{DELIVERY_LIFECYCLE}/task-claim.toml#authority"])

    def test_a_requested_head_that_is_not_the_recorded_head_is_refused(self):
        receipt = self.dry("task-accept", ("alpha", "A-1", "--session", "s",
                                          "--head", OTHER))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertEqual([finding.code for finding in receipt.findings], ["field-in-denied"])
        self.assertEqual([finding.source for finding in receipt.findings],
                         [f"{DELIVERY_LIFECYCLE}/task-accept.toml#head"])
