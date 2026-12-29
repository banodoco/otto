"""TD-5a: Otto-dev adoption through the real dev workspace and runner.

The workspace under test is a copy of this repository's own ``dev/``
configuration: its manifest, command templates and ``dispatch_rules.py`` rules
factory (``bind_dispatch_rules`` over readers bound to this repo's real
records). Only external ports are faked: the board transport behind
``boards.post_message``, the capacity store's provisioned fixture, native
board comments, proof runs and the promotion venue. Every guard, snapshot
reduction and command effect is production code reached through
``otto.transitions.invoke``.

Run: python3 -m unittest discover -s tests -p test_dispatch_dev_adoption.py
"""
import json
import os
import shutil
import subprocess
import unittest
from copy import deepcopy
from tests.dev_candidate import prepare_candidate_dev
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from otto import effects
from otto.packs.boards import boards
from otto.config import load_workspace
from otto.declarations import Invocation, RuleRegistry
from otto.packs.delivery.dispatch_capacity import CapacityStore, PromotionTarget
from otto.packs.delivery.dispatch_commands import CommandInputs, ProofReceipt, PromotionSelection
from otto.packs.delivery.dispatch_config import load_manifest
from otto.packs.delivery.dispatch_decisions import RunObservation
from otto.packs.delivery.dispatch_ports import CardObservation, DecisionAuthorityPort, ProofPortAdapter, PromotionPort, bind_capacity_store
from otto.packs.delivery.dispatch_types import ActorBinding, ActorKey, BoardBinding, Card, DispatchEvent, DispatchIdentity, EventEvidence, EventRef, NativeRef, ScopeGraph, utc
from otto.send import (
    Confirmation, Credentials, Destination, SendSpec, safe_send, content_digest,
)
from otto.task_events import TaskEventStore, new_event
from otto.transitions import invoke
from test_dispatch_admission import FakePromotionVenue, verified_binding
from test_dispatch_commands import Authority
from test_dispatch_events import CASES, FakeProofs, capacity_receipt

ROOT = Path(__file__).resolve().parents[1]
RUN = "otto-organisations-2026-12"
BOARD = "board:task-dispatch-and-flow"
TASK = "task:task-dispatch-and-flow/TD-5a"
PROJECT = "project:task-dispatch-and-flow"
LANE = "lane:transitions-and-dispatch"
REPO = "banodoco/otto"
BASE = "b" * 40
HEAD = "c" * 40
WORKFLOW = "focused"


def actor_key(ref):
    scope, role, session, generation = ref[6:].split("/")
    return ActorKey("role:" + scope + "/" + role, session, int(generation[1:]))



class DevTransport:
    """NativeTransport shape, serving banodoco/otto issue 177."""

    def __init__(self, comments, root):
        self.comments = sorted(comments, key=lambda x: x["id"])
        self.root = root

    def __call__(self, endpoint, etag):
        from otto.packs.boards import boards as _boards
        if endpoint == f"/repos/banodoco/otto/issues/{self.root}":
            return _boards.FetchResult(200, None, {"number": self.root, "body": "", "comments": len(self.comments)})
        import re as _re
        match = _re.fullmatch(rf"/repos/banodoco/otto/issues/{self.root}/comments\?per_page=100&page=(\d+)", endpoint)
        if not match:
            raise ValueError(endpoint)
        page = int(match.group(1))
        return _boards.FetchResult(200, None, self.comments[(page-1)*100:page*100])

class FakePostTransport:
    """Board write transport only: appends the exact native comment."""

    def __init__(self, state, body):
        self.state, self.body = state, body

    def send(self, spec, attempt_id, payload, credentials, *, follow_redirects):
        self.state.next_id += 1
        native_id = self.state.next_id
        self.state.native.append({
            "id": native_id, "body": self.body,
            "user": {"login": spec.destination.poster},
            "created_at": "2026-12-10T11:00:00Z",
            "updated_at": "2026-12-10T11:00:00Z"})
        return Confirmation(
            spec.operation_id, spec.binding_digest, attempt_id, str(native_id),
            f"https://github.com/{spec.workspace}/issues/177#issuecomment-{native_id}")

    def lookup(self, spec, attempt_id, credentials, *, known_id, reconciliation,
               follow_redirects):
        matches = [c for c in self.state.native if c["body"] == self.body]
        if len(matches) != 1:
            return None
        native = str(matches[0]["id"])
        return Confirmation(
            spec.operation_id, spec.binding_digest, attempt_id, native,
            f"https://github.com/{spec.workspace}/issues/177#issuecomment-{native}")


class State:
    """One faked external world behind the dev workspace's real factory."""

    def __init__(self, test, workspace, manifest):
        self.test, self.workspace, self.manifest = test, workspace, manifest
        self.extra = workspace.config.board_type_extensions
        self.forms = {kind: board_type
                      for (board_type, kind) in manifest.forms._forms}
        keys = workspace._module._dispatch_actor_keys(workspace)
        self.manager, self.orchestrator = keys["manager"], keys["orchestrator"]
        self.holder = ActorKey("role:transitions-dispatch/worker", "session-worker-dev", 1)
        scopes = (LANE, PROJECT, "project:declared-transitions", "release:dispatch-mechanism")
        self.actors = (
            ActorBinding(self.manager, (self.manager.session_ref,), "dev-manager",
                         "manager", self.manager.session_ref, scopes, "authority:manager"),
            ActorBinding(self.orchestrator, (self.orchestrator.session_ref,), "dev-orchestrator",
                         "orchestrator", self.orchestrator.session_ref, scopes, "authority:orchestrator"),
            ActorBinding(self.holder, (self.holder.session_ref,), "dev-worker",
                         "worker-1", self.holder.session_ref, scopes, "authority:worker-1"),
        )
        self.identity = DispatchIdentity(REPO, REPO, BASE, RUN,
                                         utc("2026-12-10T11:59:00Z"), "fixture-clock")
        self.native, self.next_id = [], 1000
        self.cards = (self.card(),)
        self.graph = self.make_graph()
        self.proofs = FakeProofs()
        self.proofs.closure_records.add((TASK, "close-1"))
        self.runs, self.proof_refs, self.selections = {}, {}, {}
        self.rulings, self.evidence = {}, set()
        self.venue = FakePromotionVenue(())
        self.stop_receipt, self.closure = "stopped-1", "close-1"
        self.branches = ({"repository": REPO, "branch": "task/task-dispatch-and-flow/TD-5a",
                          "head": HEAD},)
        self.make_store()

    def card(self, *, proof_decider=None, note=""):
        return Card(
            TASK, "projects/task-dispatch-and-flow/tasks.md", "card-v1", "source-v1",
            self.manager, proof_decider or self.manager, (), (), (), False, None, None,
            "connector",
            {"admission": {"route": "ember", "routes": ["ember"], "work": "build",
                           "repositories": [REPO], "bases": {REPO: BASE},
                           "holder": self.holder.ref, "worker_binding": "worker-dev/g1",
                           "board": BOARD, "priority": 0, "row_order": 0,
                           "project_active": True},
             "claim_note": note})

    def make_graph(self, *, with_card=True):
        # Only tasks with a faked card are listed: the state reader's
        # admission evaluation looks up every graph-listed task, so a
        # card-less DT-2 listing raised KeyError instead of a refusal.
        tasks = {PROJECT: [TASK] if with_card else [],
                 "project:declared-transitions": []}
        return ScopeGraph("workspace:otto-dev",
                          {"release:dispatch-mechanism": [LANE]},
                          {LANE: [PROJECT, "project:declared-transitions"]},
                          tasks,
                          {PROJECT: [LANE], "project:declared-transitions": [LANE]})

    def make_store(self):
        from otto.packs.delivery.dispatch_capacity import CoordinatorBinding
        root = self.workspace.root
        guard = root / "state/dispatch-custody"
        guard.mkdir(parents=True, exist_ok=True)
        stat = guard.stat()
        binding = CoordinatorBinding(
            "workspace:otto-dev", "otto-dev.coordinator", 1, "otto-dev-owner",
            root, guard, (stat.st_dev, stat.st_ino), root / "state/safe.sqlite3",
            {pool: "otto-dev-store:" + pool for pool in self.manifest.pools},
            {route: "canonical:" + route for route in self.manifest.routes},
            {route.account: "canonical:" + route.account
             for route in self.manifest.routes.values()})
        self.store = CapacityStore(self.manifest, binding, extra_types=self.extra)
        self.store.provision()

    def board_binding(self):
        return BoardBinding(BOARD, REPO, 177, RUN, PROJECT, "manager",
                            self.manager.session_ref,
                            tuple(a.provider_author for a in self.actors), ())

    # -- external readers -------------------------------------------------
    # Named read_* so the instance attributes cards/actors/proofs (the
    # faked records themselves) do not shadow these methods; dispatch_rules.py's
    # _external() only honours a port value that is callable.
    def read_cards(self, invocation):
        return CardObservation(self.identity, self.graph, self.cards)

    def read_actors(self, invocation):
        return self.actors

    def board_readers(self, invocation):
        return (self.board_binding(),)

    def authority(self, invocation):
        return Authority(self.actors, lambda: self.cards)

    def read_proofs(self, invocation):
        return ProofPortAdapter(
            self.proofs.evidence, self.proofs.closure,
            lambda inv, repository, run, attempt: self.runs.get((repository, run, attempt)),
            lambda inv, reference, snap: self.proof_refs.get(reference))

    def capacity(self, invocation):
        from otto.packs.delivery.dispatch_admission import AdmissionContext, ServedTick
        from otto.packs.delivery.dispatch_ports import SlotFact
        slot = SlotFact("manager", 1, "td5a-slot-1", utc("2026-12-10T10:12:00Z"),
                        None, "schedule-v1")
        tick = ServedTick("manager", 1, "td5a-slot-1", "schedule-v1",
                          utc("2026-12-10T10:12:00Z"), utc("2026-12-10T10:22:00Z"),
                          self.manager, LANE, "td5a-tick-1")
        context = AdmissionContext(self.manifest, slot, tick)
        self.context = context
        registry = bind_capacity_store(RuleRegistry(), self.store,
                                       name="otto-dev.capacity",
                                       context_for=lambda _: context)
        return {name: entry.func for name, entry in registry.readers.items()}[
            "otto-dev.capacity"](invocation)

    def inputs(self, invocation):
        actor = actor_key(invocation.arguments["session"])
        return CommandInputs(actor, self.context, BOARD, self.stop_receipt,
                             self.branches, (), self.closure, (), self.manager, {})

    def store_port(self, invocation):
        return self.store

    def decision_authority(self, invocation):
        return DecisionAuthorityPort(
            lambda inv, ref, snap: self.rulings.get(ref),
            lambda inv, row, snap, actor: (
                row["decider"] == actor.ref
                and actor in {self.orchestrator, snap.tasks[TASK].holder}),
            lambda inv, ref, row, snap: ref in self.evidence,
            lambda inv, cond, row, snap: cond == "fixture-satisfied")

    def promotion(self, invocation):
        def select(inv, snapshot, row, original):
            selected = self.selections.get(row["repository"].lower())
            if selected is not None and original is not None and original != selected.target:
                raise ValueError("fixture selection changed from original")
            return selected

        def prepare(inv, target, event_id):
            return self.venue.effect(target, event_id)

        def post_no_effect(inv, request, snap):
            return None

        return PromotionPort(select, prepare, self.venue.readback, post_no_effect)

    def known_red(self, invocation):
        return {"entries": (), "authorized_deciders": (self.orchestrator.ref,)}

    def slots(self, invocation):
        return json.loads((self.workspace.root / "hosts" / "slots.json").read_text())

    def hb_reader(self):
        return boards.ConditionalBoardReader(
            DevTransport(list(self.native), 177), scope="td5a-test")

    def external(self):
        return {"cards": self.read_cards, "actors": self.read_actors, "boards": self.board_readers,
                "authority": self.authority, "proofs": self.read_proofs,
                "capacity": self.capacity, "command_store": self.store_port,
                "command_inputs": self.inputs,
                "promotion": self.promotion, "decision_authority": self.decision_authority,
                "known_red": self.known_red, "slots": self.slots,
                "hb_reader": self.hb_reader}

    # -- faked board write port (boards.post_message boundary) ----------
    def post_message(self, repository, root_issue, message, **kwargs):
        sender = next(a for a in self.actors
                      if a.header_role == message.from_role
                      and a.header_session == message.from_session)
        body = boards.format_message(message, extra_types=self.extra)
        data = json.dumps({"body": body}, sort_keys=True,
                          separators=(",", ":")).encode("ascii")
        marker = "message_id: " + message.message_id
        repo, poster = repository.lower(), sender.provider_author.lower()
        spec = SendSpec(marker, repo, marker,
                        Destination("github", f"/repos/{repo}/issues/{root_issue}/comments",
                                    poster, poster),
                        content_digest(data), marker)
        return safe_send(spec, data, store=self.store.safe_send,
                         transport=FakePostTransport(self, body),
                         authorize_send=lambda actual, payload: actual == spec and payload == data,
                         authorize_lookup=lambda actual, _: actual == spec,
                         credentials=lambda dest: Credentials(dest))

    # -- history ----------------------------------------------------------
    def remap(self, value):
        replacements = [
            ("actor:alpha/dispatcher/session-dispatch-a/g1", self.manager.ref),
            ("actor:alpha/worker-1/session-worker-1/g1", self.holder.ref),
            ("actor:alpha/orchestrator/session-orch-a/g1", self.orchestrator.ref),
            ("task:alpha/A-1", TASK),
            ("project:alpha", PROJECT),
            ("board:alpha", BOARD),
            ("fixture/one", REPO),
            ("fixture-run", RUN),
            ("worker-1/g1", "worker-dev/g1"),
            ("task/alpha/A-1", "task/task-dispatch-and-flow/TD-5a"),
            ('"web"', '"ember"'),
        ]
        if isinstance(value, str):
            for old, new in replacements:
                value = value.replace(old, new)
            return value
        if isinstance(value, list):
            return [self.remap(v) for v in value]
        if isinstance(value, dict):
            return {k: self.remap(v) for k, v in value.items()}
        return value

    def native_comments(self, events):
        result = []
        for event in events:
            result.append(self.native_comment(event))
        return result

    def native_comment(self, event):
        self.next_id += 1
        payload = {k: deepcopy(v) for k, v in event.items() if k != "observed_source"}
        actor = next(a for a in self.actors if a.key.ref == payload["actor"])
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        reply_to = payload["causes"][0] if payload["causes"] else None
        msg = boards.BoardMessage(RUN, payload["event_id"], actor.header_role, "manager",
                                  self.forms[payload["kind"]], reply_to, body,
                                  actor.header_session, self.manager.session_ref)
        time = event["observed_source"]["created_at"]
        return {"id": self.next_id, "body": boards.format_message(msg, extra_types=self.extra),
                "user": {"login": actor.provider_author}, "created_at": time, "updated_at": time}

    def history(self):
        events = self.remap(deepcopy(CASES["E03"]["input"]["events"][:3]))
        events[0]["data"]["route"] = "ember"
        self.native = self.native_comments(events)
        self.proofs = FakeProofs(extra=events)
        self.proofs.closure_records.add((TASK, "close-1"))
        raw = CASES["A08"]["input"]["cap_one_trace"]["durable_commit"]
        receipt = replace(capacity_receipt(raw, outcome="unknown", attempt="reserve-a1"),
                          task=TASK, pool="pool:ember", lane=LANE, route="ember",
                          worker_binding="worker-dev/g1", expected_board=BOARD)
        slot = json.dumps([LANE, "manager/g1", "prior-slot", "schedule-v1"],
                          separators=(",", ":"))
        with self.store.guard(TASK) as guard:
            with self.store.pool_lock(guard, "pool:ember", TASK):
                revision = self.store.observe_capacity(None, "pool:ember", {}).revision
                self.store._persist(guard, "pool:ember", receipt,
                                    fingerprint="td5a-history", kind="start",
                                    slot=slot, revision=revision)
        self.bind_proof_rows(events[2])
        return events

    def bind_proof_rows(self, proof):
        targets = []
        for row in proof["data"]["repositories"]:
            repo, head = row["repository"], row["head"]
            ref = row.get("receipt", row["run"])
            self.proof_refs[ref] = ProofReceipt(
                ref, EventRef(BOARD, proof["event_id"]), repo, row["branch"],
                head, row["base"], row["run"], row["attempt"], WORKFLOW, head)
            run = RunObservation(repo, row["run"], row["attempt"], WORKFLOW, head, True,
                                 row["conclusion"], ())
            self.runs[(repo, run.run, run.attempt)] = run
            target = PromotionTarget(repo, "task/task-dispatch-and-flow/TD-5a",
                                     row["base"], head)
            self.selections[repo] = PromotionSelection(
                target, head, True, True, (), run.run, run.attempt, WORKFLOW, head)
            targets.append(target)
        self.venue = FakePromotionVenue(targets)

    def snapshot(self):
        invocation = Invocation("fixture", self.workspace.root, {})
        from otto.packs.delivery.dispatch_state import read_dispatch
        from otto.packs.delivery.dispatch_ports import DispatchPorts
        ports = DispatchPorts(
            self.manifest, self.read_cards, self.read_actors, self.board_readers,
            self.authority, self.read_proofs, self.observe, self.prepare,
            self.capacity_observer(), lambda inv: (), {}, self.extra)
        return read_dispatch(invocation, ports)

    def observe(self, binding):
        from otto.packs.delivery.dispatch_ports import HBPort
        hb = HBPort(self.hb_reader(), self.extra, self.manifest.forms)
        return hb.observe(binding)

    def prepare(self, board, message, sender):
        return self.post_message(board.repository, board.root_issue, message)

    def capacity_observer(self):
        return self.capacity(Invocation("fixture", self.workspace.root, {}))

    def messages(self, kind=None):
        result = []
        for comment in self.native:
            message = boards.parse_message(comment["body"], extra_types=self.extra)
            if kind is None or message.message_type == kind:
                result.append(message)
        return result


class DevAdoptionTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        # ``otto skills build`` leaves ``dev/.generated/skills/<name>/repo``
        # symlinked back to the workspace root (``dev/.gitignore`` ignores
        # ``.generated/``). A plain ``copytree`` follows that link and
        # recurses through it without bound, so the suite hangs on any
        # machine that has built skills in this workspace. The test only
        # needs the authored ``dev/`` config, so skip the generated tree.
        shutil.copytree(ROOT / "dev", self.root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".generated"))
        prepare_candidate_dev(self.root)
        # The closure verifier reads receipts from the advertised planning
        # source (the committed record at ``otto.toml``'s ``[delivery]`` ref),
        # never from the working tree the card reader parsed. The real ``dev/``
        # workspace is a checkout, so the fixture is one too: commit the
        # authored configuration and declare the planning origin it names.
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", "https://github.com/banodoco/otto.git")
        # The origin is only the trusted planning identity here; task events stay
        # in this scratch checkout.
        with (self.root / "otto.toml").open("a", encoding="utf-8") as config:
            config.write("\n[task_events]\nlocal = true\n")
        self.commit_workspace("fixture workspace")
        self.workspace = load_workspace(self.root)
        self.manifest = load_manifest(
            self.root / "transitions/dispatch/manifest.toml",
            display_path="transitions/dispatch/manifest.toml")
        self.state = State(self, self.workspace, self.manifest)
        self.workspace._module.DISPATCH_EXTERNAL = self.state.external()
        self.addCleanup(setattr, self.workspace._module, "DISPATCH_EXTERNAL", None)

    def git(self, *args):
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
        return subprocess.run(["git", "-C", str(self.root), *args], env=env, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def commit_workspace(self, message):
        self.git("add", "-A")
        self.git("-c", "user.email=dev@otto.invalid", "-c", "user.name=Otto Dev",
                 "-c", "commit.gpgsign=false", "commit", "-q", "-m", message)

    def call(self, command, *args, session):
        with patch.object(effects, "post_message", self.state.post_message):
            return invoke(self.workspace, command,
                          (TASK, "--session", session.ref, "--request", "td5a-test", *args))

    def claim(self, holder=None, operation="claim-one", session=None):
        holder = holder or self.state.holder
        session = session or self.state.manager
        return self.call("task-claim", "--holder", holder.ref, "--operation", operation,
                         session=session)

    def accepted(self, receipt):
        self.assertTrue(receipt.ok, receipt.render())
        return receipt

    def test_real_records_are_bound_not_fixtures(self):
        module = self.workspace._module
        module.DISPATCH_EXTERNAL = None
        self.assertEqual(self.workspace.config.dispatch.manifest,
                         "transitions/dispatch/manifest.toml")
        for name, binding in self.manifest.bindings.items():
            if name != "source":
                self.assertTrue(binding.startswith("otto-dev."), (name, binding))
                self.assertNotIn("fixture", binding)
        self.assertEqual(self.manifest.scope["workspace"], "workspace:otto-dev")
        self.assertEqual(self.manifest.scope["release_lane_relation"], "has-lane")
        self.assertEqual(self.manifest.scope["lane_project_relation"], "includes-project")

        observation = module._dispatch_cards(self.workspace)
        tasks = {card.task for card in observation.cards}
        self.assertIn("task:task-dispatch-and-flow/TD-5a", tasks)
        self.assertIn("task:declared-transitions/DT-2", tasks)
        td5a = next(c for c in observation.cards if c.task.endswith("/TD-5a"))
        self.assertEqual(td5a.dispatcher.binding_generation, 1)
        self.assertEqual(td5a.proof_decider, td5a.dispatcher)

        actors = module._dispatch_actors(self.workspace)
        slots = {row["role"]: row for row in
                 json.loads((self.root / "hosts" / "slots.json").read_text())["slots"]}
        by_role = {a.key.role_ref.rsplit("/", 1)[-1]: a for a in actors}
        self.assertEqual(by_role["orchestrator"].key.session_ref,
                         slots["transitions-dispatch-orchestrator"]["session"])
        self.assertEqual(by_role["manager"].key.session_ref,
                         slots["transitions-dispatch-manager"]["session"])
        self.assertTrue(all(a.key.binding_generation == 1 for a in actors))

        boards_by_root = {b.root_issue: b for b in module._dispatch_boards(self.workspace)}
        self.assertEqual(set(boards_by_root), {175, 131, 177, 174})
        self.assertEqual(boards_by_root[175].scope, "lane:transitions-and-dispatch")

        proofs = module._DispatchProofs(self.workspace)
        self.assertIn("task:task-dispatch-and-flow/TD-7", proofs.records)

        duties = self.manifest.other["obligations"]
        self.assertEqual(duties["task-start-duty"].owner, "dispatcher")
        self.assertEqual(duties["owner-task-start-duty"].owner, "owner")
        self.assertEqual(duties["task-start-duty"].signal, "task-start")
        self.assertEqual(duties["owner-task-start-duty"].signal, "owner-task-start")
        self.assertEqual(self.manifest.other["cadence"].slot_table, "otto-dev.slots")
        self.assertEqual(self.manifest.known_red.steward, by_role["orchestrator"].key.ref)
        self.assertEqual(self.manifest.known_red.record_binding, "otto-dev.known-red")
        self.assertEqual(self.manifest.known_red.matcher, "dispatch.known-red")

    def test_claim_then_release_through_shared_guard(self):
        self.accepted(self.claim())
        reserved = self.state.messages("RESERVED")
        self.assertEqual(len(reserved), 1)
        snapshot = self.state.snapshot()
        state = snapshot.tasks[TASK]
        self.assertEqual(state.holder, self.state.holder)
        attempt = state.attempt
        self.state.proofs.records.setdefault(("released", self.state.stop_receipt), []).append(
            (TASK, attempt, self.state.holder.ref))
        receipt = self.call("task-release", "--holder", self.state.holder.ref,
                            "--attempt", attempt, "--reason", "holder exited",
                            session=self.state.manager)
        self.accepted(receipt)
        self.assertEqual(len(self.state.messages("RELEASED")), 1)
        released = self.state.snapshot().tasks[TASK]
        self.assertIsNone(released.holder)

    def test_acceptance_through_shared_guard(self):
        self.state.history()
        receipt = self.call("task-accept", "--attempt", "reserve-a1",
                            session=self.state.manager)
        self.accepted(receipt)
        self.assertEqual(len(self.state.messages("TASK-MERGED")), 1)
        done = self.state.snapshot().tasks[TASK]
        self.assertEqual(done.lifecycle, "done")
        self.assertIsNone(done.holder)

    def test_release_frees_removed_rows_reservation(self):
        self.accepted(self.claim())
        attempt = self.state.snapshot().tasks[TASK].attempt
        self.state.cards = ()
        self.state.graph = self.state.make_graph(with_card=False)
        self.state.proofs.records.setdefault(("released", self.state.stop_receipt), []).append(
            (TASK, attempt, self.state.holder.ref))
        receipt = self.call("task-release", "--holder", self.state.holder.ref,
                            "--attempt", attempt, "--reason", "row removed",
                            session=self.state.manager)
        self.accepted(receipt)
        self.assertEqual(len(self.state.messages("RELEASED")), 1)

    def test_orchestrator_may_claim_a_card_for_itself(self):
        self.state.cards = (self.state.card(proof_decider=self.state.orchestrator),)
        receipt = self.claim(holder=self.state.orchestrator, operation="own",
                             session=self.state.orchestrator)
        self.accepted(receipt)
        reserved = self.state.messages("RESERVED")
        self.assertEqual(len(reserved), 1)
        payload = json.loads(reserved[0].body.partition("\n\n")[0].removeprefix("payload: "))
        self.assertIsNone(payload["data"]["binding"])
        self.assertEqual(payload["data"]["holder"], self.state.orchestrator.ref)

    def test_claim_note_is_kept_whole_on_the_reservation_post(self):
        note = ("TD-5a adoption note: " + "exact words preserved; " * 40).strip()
        self.assertGreater(len(note), 600)
        self.state.cards = (self.state.card(note=note),)
        self.accepted(self.claim())
        reserved = self.state.messages("RESERVED")
        self.assertEqual(len(reserved), 1)
        self.assertTrue(reserved[0].body.endswith("\n\n" + note), reserved[0].body[-200:])

    def test_a_hold_review_stop_gates_dependent_work_until_it_is_accepted(self):
        self.state.history()
        review_task = "task:task-dispatch-and-flow/RS1"
        review = replace(self.state.card(), task=review_task, fields={
            "review_required": True, "review_stop": True,
            "review_verdict": "HOLD", "closure_fact": "review-finished"})
        dependent = replace(self.state.card(), dependencies=(review_task,))
        self.state.cards = (dependent, review)
        self.state.graph = replace(self.state.graph, project_tasks={
            PROJECT: [TASK, review_task], "project:declared-transitions": []})

        # A consumed HOLD finishes the review; it never stands in for the
        # resolved blocking verdict, so this dependent work stays refused.
        refused = self.call("task-accept", "--attempt", "reserve-a1", session=self.state.manager)
        self.assertFalse(refused.ok, refused.render())
        self.assertIn("review-open", refused.render())

        self.state.cards = (dependent, replace(review, fields={
            "review_required": True, "review_stop": True,
            "review_verdict": "ACCEPT", "closure_fact": "resolved-blocking"}))
        self.accepted(self.call("task-accept", "--attempt", "reserve-a1",
                                session=self.state.manager))

    def test_historical_closed_rows_resolve_done_in_real_snapshot_and_fail_closed(self):
        from dataclasses import replace
        from datetime import datetime, timedelta, timezone
        from otto.declarations import Invocation
        from otto.packs.delivery.dispatch_ports import DispatchPorts, HBPort
        from otto.packs.delivery.dispatch_state import read_dispatch
        from otto.packs.delivery.dispatch_views import Window, executive_lanes

        module = self.workspace._module
        module.DISPATCH_EXTERNAL = None
        observation = module._dispatch_cards(self.workspace)
        actors = module._dispatch_actors(self.workspace)
        boards_list = module._dispatch_boards(self.workspace)
        proofs = module._DispatchProofs(self.workspace)

        def empty_observe(binding):
            reader = boards.ConditionalBoardReader(
                DevTransport([], binding.root_issue), scope="td5a-empty"
            )
            return HBPort(reader, self.state.extra, self.manifest.forms).observe(binding)

        ports = DispatchPorts(
            self.manifest,
            lambda inv: observation,
            lambda inv: actors,
            lambda inv: boards_list,
            lambda inv: module._DispatchAuthority(actors),
            lambda inv: proofs,
            empty_observe,
            lambda board, msg, sender: None,
            module._UnavailableCapacity(),
            lambda inv: (),
            {},
            self.state.extra,
        )
        inv = Invocation("task-pulse", self.root, {}, workspace=self.workspace)
        snap = read_dispatch(inv, ports)

        # Historically closed rows (DT-1, TD-1a, etc.) resolve DONE, never READY.
        for closed_task in ("task:declared-transitions/DT-1", "task:task-dispatch-and-flow/TD-1a"):
            self.assertEqual(snap.tasks[closed_task].lifecycle, "done")
            self.assertEqual(snap.tasks[closed_task].readiness, "DONE")

        # Outside the original two projects a bare tick is not a trusted closure.
        expected_open = {c.task for c in observation.cards if not c.terminal_evidence}
        actual_open = {t for t, s in snap.tasks.items() if s.lifecycle != "done"}
        self.assertEqual(actual_open, expected_open)
        now = datetime.now(timezone.utc)
        lanes = executive_lanes(snap, Window(now - timedelta(hours=3), now))
        self.assertEqual({f"lane:{lane.name}" for lane in lanes}, set(snap.scope.lane_projects))
        for lane in lanes:
            members = snap.scope.tasks_for(f"lane:{lane.name}")
            self.assertEqual(lane.open_cards, len(expected_open & members))

        # Fail-closed checks: bare [x] without receipt URL is not closed; forged URL
        # or progress_closed=False is refused by _DispatchProofs.closure(..., None).
        self.assertIsNone(module._closed_receipt_url("[x] done without link"))
        self.assertIsNone(module._closed_receipt_url("[ ] [MERGED](https://github.com/banodoco/otto/pull/1)"))
        td5a = next(c for c in observation.cards if c.task.endswith("/TD-5a"))
        self.assertIsNotNone(proofs.closure(inv, td5a, None))
        forged = replace(td5a, terminal_evidence={"verified_closure_receipt": "https://github.com/banodoco/otto/issues/177#issuecomment-0"})
        self.assertIsNone(proofs.closure(inv, forged, None))
        unchecked = replace(td5a, progress_closed=False)
        self.assertIsNone(proofs.closure(inv, unchecked, None))


class ClosureReceiptTests(unittest.TestCase):
    """The separated closure facts and their independent verification.

    The fixture is the real ``dev/`` configuration committed to a scratch git
    repository, so the advertised planning source (``otto.toml`` ``[delivery]``
    at ``refs/heads/main``) is the authority and the working tree is the claim.
    """

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        shutil.copytree(ROOT / "dev", self.root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".generated"))
        prepare_candidate_dev(self.root)
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", "https://github.com/banodoco/otto.git")
        # The origin is only the trusted planning identity here; task events stay
        # in this scratch checkout.
        with (self.root / "otto.toml").open("a", encoding="utf-8") as config:
            config.write("\n[task_events]\nlocal = true\n")
        self.commit_workspace("fixture workspace")
        self.workspace = load_workspace(self.root)
        self.module = self.workspace._module
        self.addCleanup(setattr, self.module, "DISPATCH_EXTERNAL", None)
        self.module.DISPATCH_EXTERNAL = None
        self.invocation = Invocation("task-pulse", self.root, {}, workspace=self.workspace)

    def git(self, *args):
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
        return subprocess.run(["git", "-C", str(self.root), *args], env=env, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def commit_workspace(self, message):
        self.git("add", "-A")
        self.git("-c", "user.email=dev@otto.invalid", "-c", "user.name=Otto Dev",
                 "-c", "commit.gpgsign=false", "commit", "-q", "-m", message)

    def cards(self):
        return {card.task: card for card in self.module._dispatch_cards(self.workspace).cards}

    def receipts(self):
        return self.module._DispatchProofs(self.workspace).receipts

    def edit(self, project, replacements):
        path = self.root / "projects" / project / "tasks.md"
        text = path.read_text(encoding="utf-8")
        for old, new in replacements:
            self.assertIn(old, text)
            text = text.replace(old, new, 1)
        path.write_text(text, encoding="utf-8")
        return path

    def test_each_closure_badge_records_its_own_fact(self):
        cards = self.cards()
        facts = {task: card.fields.get("closure_fact") for task, card in cards.items()}
        # Integration, a recorded amendment, publication authority and a review
        # verdict are separate facts, not one collapsed "closed" badge.
        self.assertEqual(facts["task:task-dispatch-and-flow/TD-5a"], "merged")
        self.assertEqual(facts["task:declared-transitions/R1.10"], "amended")
        self.assertEqual(facts["task:declared-transitions/DT-5"], "publication")
        self.assertEqual(facts["task:declared-transitions/DT-7"], "publication")
        self.assertEqual(facts["task:declared-transitions/R1.1"], "resolved-blocking")
        # A non-review row carries no review verdict at all.
        self.assertNotIn("review_verdict", cards["task:task-dispatch-and-flow/TD-5a"].fields)

    def test_remediated_hold_stops_gating_and_its_fix_rows_are_not_deadlocked(self):
        # RS1's fix rows have all landed, so the consumed HOLD is remediated:
        # the verdict no longer gates dependent work, while the fact it records
        # is still the finished review, not an acceptance.
        stop = self.cards()["task:task-dispatch-and-flow/RS1"].fields
        self.assertEqual(stop["closure_fact"], "review-finished")
        self.assertEqual(stop["review_verdict"], "ACCEPT")
        self.assertTrue(stop["review_remediated"])
        # The fix rows name their review stop and are never gated by its verdict.
        cards = self.cards()
        fix = cards["task:task-dispatch-and-flow/RS1.1"]
        self.assertEqual(fix.fields["remediation_of"], "task:task-dispatch-and-flow/RS1")
        self.assertEqual(fix.fields["review_report"], self.receipts()["task:task-dispatch-and-flow/RS1"])
        self.assertNotIn("task:task-dispatch-and-flow/RS1", fix.dependencies)

    def test_a_consumed_hold_that_is_not_remediated_gates_dependent_work(self):
        self.edit("declared-transitions", [
            ("[x] [MERGED](https://github.com/banodoco/otto/pull/489) 9293bc4", "[ ]"),
        ])
        self.commit_workspace("fixture: R1.11 reopened")
        cards = self.cards()
        stop = cards["task:declared-transitions/R"].fields
        self.assertEqual(stop["review_verdict"], "HOLD")
        self.assertFalse(stop["review_remediated"])
        # Its own fix rows stay workable: the stop is not one of their gates.
        fix = cards["task:declared-transitions/R1.1"]
        self.assertEqual(fix.fields["review_report"], self.receipts()["task:declared-transitions/R"])
        self.assertNotIn("task:declared-transitions/R", fix.dependencies)

    def test_historical_closure_is_verified_against_the_planning_source(self):
        proofs = self.module._DispatchProofs(self.workspace)
        self.assertIsNone(proofs.unverified)
        task = "task:task-dispatch-and-flow/TD-5a"
        recorded = proofs.receipts[task]
        self.assertIsNotNone(proofs.closure(self.invocation, self.cards()[task], None))

        # A receipt that exists only in the working tree the card was parsed
        # from is refused, and the card reader really does report the forgery.
        forged = "https://github.com/banodoco/otto/issues/177#issuecomment-1"
        original = (self.root / "projects/task-dispatch-and-flow/tasks.md").read_text(encoding="utf-8")
        self.edit("task-dispatch-and-flow", [(recorded, forged)])
        claim = self.cards()[task]
        self.assertEqual(claim.terminal_evidence["verified_closure_receipt"], forged)
        self.assertIsNone(self.module._DispatchProofs(self.workspace).closure(self.invocation, claim, None))

        # Committing the same bytes makes them the planning source's record.
        self.commit_workspace("fixture: forged receipt")
        committed = self.module._DispatchProofs(self.workspace)
        self.assertEqual(committed.receipts[task], forged)
        self.assertIsNotNone(committed.closure(self.invocation, claim, None))

        (self.root / "projects/task-dispatch-and-flow/tasks.md").write_text(original, encoding="utf-8")
        self.commit_workspace("fixture: restore")

    def test_live_closure_is_verified_against_the_planning_source(self):
        proofs = self.module._DispatchProofs(self.workspace)
        card = self.cards()["task:task-dispatch-and-flow/TD-5a"]
        recorded = proofs.receipts[card.task]

        def merged(receipt):
            return DispatchEvent(
                workspace="workspace:otto-dev", run=RUN, kind="merged", actor=self.state_manager(),
                subject=card.task, causes=(), evidence=EventEvidence(
                    EventRef(BOARD, "merged-1"), NativeRef(REPO, 177, 9001),
                    utc("2026-12-27T00:00:00Z"), "banodoco-otto-lead[bot]", "d" * 64,
                    "{}", "native", None),
                data={"head": "c" * 40, "verified_closure_receipt": receipt}, task=card.task)

        granted = proofs.closure(self.invocation, card, merged(recorded))
        self.assertIsNotNone(granted)
        self.assertEqual((granted.ref, granted.event_ref), (recorded, EventRef(BOARD, "merged-1")))

        # The event's receipt is checked against the planning source, never a
        # substring of the working-tree row the card was parsed from.
        forged = "https://github.com/banodoco/otto/issues/177#issuecomment-1"
        self.edit("task-dispatch-and-flow", [(f"({recorded})", f"({recorded}) {forged}")])
        self.assertIn(forged, (self.root / "projects/task-dispatch-and-flow/tasks.md").read_text(encoding="utf-8"))
        self.assertEqual(self.cards()[card.task].terminal_evidence["verified_closure_receipt"], recorded)
        reread = self.module._DispatchProofs(self.workspace)
        self.assertIsNotNone(reread.closure(self.invocation, card, merged(recorded)))
        self.assertIsNone(reread.closure(self.invocation, card, merged(forged)))
        self.assertIsNone(reread.closure(self.invocation, card, merged("")))

    FLOW = "task-dispatch-and-flow"
    PULL = "https://github.com/banodoco/otto/pull/9999"

    def add_rows(self, *rows):
        """Commit fixture rows at the head of the flow pack's task table."""
        path = self.root / "projects" / self.FLOW / "tasks.md"
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        header = next(i for i, line in enumerate(lines) if line.rstrip().endswith("| Progress |"))
        lines[header + 2:header + 2] = [
            f"| {task} fixture. | N | {depends} | fixture/{task} | focused | {progress} |\n"
            for task, depends, progress in rows]
        path.write_text("".join(lines), encoding="utf-8")
        self.commit_workspace("fixture: rows")

    def emit(self, task, status):
        TaskEventStore(self.root, self.FLOW).append_with_retry(
            [new_event(self.FLOW, task, "tick", "worker", meta={"status": status})])

    def snapshot(self):
        from otto.packs.delivery.dispatch_ports import DispatchPorts, HBPort
        from otto.packs.delivery.dispatch_state import read_dispatch

        manifest = load_manifest(self.root / self.workspace.config.dispatch.manifest)
        extra = self.workspace.config.board_type_extensions
        actors = self.module._dispatch_actors(self.workspace)

        def observe(binding):
            reader = boards.ConditionalBoardReader(
                DevTransport([], binding.root_issue), scope="closure-empty")
            return HBPort(reader, extra, manifest.forms).observe(binding)

        ports = DispatchPorts(
            manifest, lambda inv: self.module._dispatch_cards(self.workspace),
            lambda inv: actors, lambda inv: self.module._dispatch_boards(self.workspace),
            lambda inv: self.module._DispatchAuthority(actors),
            lambda inv: self.module._DispatchProofs(self.workspace), observe,
            lambda board, msg, sender: None, self.module._UnavailableCapacity(),
            lambda inv: (), {}, extra)
        return read_dispatch(self.invocation, ports)

    def test_a_fabricated_tick_closes_nothing_and_releases_no_dependent(self):
        self.add_rows(("ZZ-1", "—", "[ ]"), ("ZZ-2", "ZZ-1", "[ ]"))
        root, leaf = f"task:{self.FLOW}/ZZ-1", f"task:{self.FLOW}/ZZ-2"
        self.emit("ZZ-1", f"[x] [MERGED]({self.PULL})")

        claim = self.cards()[root]
        self.assertTrue(claim.progress_closed)
        proofs = self.module._DispatchProofs(self.workspace)
        self.assertNotIn(root, proofs.receipts)
        self.assertIsNone(proofs.closure(self.invocation, claim, None))
        snapshot = self.snapshot()
        self.assertNotEqual(snapshot.tasks[root].lifecycle, "done")
        self.assertNotEqual(snapshot.tasks[leaf].readiness, "READY")

        # The same receipt on the committed planning source is independent evidence.
        self.edit(self.FLOW, [("| fixture/ZZ-1 | focused | [ ] |",
                               f"| fixture/ZZ-1 | focused | [x] [MERGED]({self.PULL}) |")])
        self.commit_workspace("fixture: ZZ-1 merged")
        snapshot = self.snapshot()
        self.assertEqual(snapshot.tasks[root].lifecycle, "done")
        self.assertEqual(snapshot.tasks[leaf].readiness, "READY")

    def test_task_events_cannot_clear_a_committed_review_hold(self):
        report = "https://github.com/banodoco/otto/issues/177#issuecomment-1"
        self.add_rows(("ZR", "—", f"[x] [HOLD 1/1]({report})"), ("ZR.1", "ZR", "[ ]"))
        stop = f"task:{self.FLOW}/ZR"
        for task, status in (("ZR.1", f"[x] [MERGED]({self.PULL})"),
                             ("ZR", f"[x] [ACCEPT]({report})")):
            self.emit(task, status)
            with self.subTest(claimed=task):
                card = self.cards()[stop]
                self.assertEqual(card.fields["review_verdict"], "pending")
        # The claimed receipt URL matches, but the committed fact does not.
        proofs = self.module._DispatchProofs(self.workspace)
        self.assertIsNone(proofs.closure(self.invocation, self.cards()[stop], None))

    def test_a_live_closure_needs_an_attestation_for_that_attempt_and_head(self):
        self.add_rows(("ZZ-1", "—", "[ ]"))
        task = f"task:{self.FLOW}/ZZ-1"
        card = self.cards()[task]

        def merged(attempt, head="c" * 40):
            return DispatchEvent(
                workspace="workspace:otto-dev", run=RUN, kind="merged", actor=self.state_manager(),
                subject=task, causes=(), evidence=EventEvidence(
                    EventRef(BOARD, "merged-1"), NativeRef(REPO, 177, 9001),
                    utc("2026-12-27T00:00:00Z"), "banodoco-otto-lead[bot]", "d" * 64,
                    "{}", "native", None),
                data={"head": head, "verified_closure_receipt": self.PULL},
                task=task, attempt=attempt)

        closure = lambda event: self.module._DispatchProofs(self.workspace).closure(
            self.invocation, card, event)
        self.assertIsNone(closure(merged("reserve-a2")))
        attestation = self.module.ClosureAttestation(self.PULL, task, "reserve-a2", REPO, "c" * 40)
        self.module.DISPATCH_EXTERNAL = {"closure_attestations": lambda inv: (attestation,)}
        self.assertEqual(closure(merged("reserve-a2")).ref, self.PULL)
        self.assertIsNone(closure(merged("reserve-a3")))
        self.assertIsNone(closure(merged("reserve-a2", head="e" * 40)))
        self.module.DISPATCH_EXTERNAL = {"closure_attestations": lambda inv: (
            replace(attestation, attempt="reserve-a1"),)}
        self.assertIsNone(closure(merged("reserve-a2")))

    def test_closure_refuses_when_the_planning_source_is_unavailable(self):
        path = self.root / "otto.toml"
        path.write_text(path.read_text(encoding="utf-8").replace("[delivery]", "[delivery-removed]", 1),
                        encoding="utf-8")
        proofs = self.module._DispatchProofs(self.workspace)
        self.assertIsNotNone(proofs.unverified)
        self.assertEqual((proofs.records, proofs.receipts), ({}, {}))
        card = self.cards()["task:task-dispatch-and-flow/TD-5a"]
        self.assertIsNone(proofs.closure(self.invocation, card, None))

    def state_manager(self):
        return self.module._dispatch_actor_keys(self.workspace)["manager"]


if __name__ == "__main__":
    unittest.main()
