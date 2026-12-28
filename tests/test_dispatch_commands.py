"""TD-3 through the real DT entry point, shared reader and durable custody.

Only external observations/ref effects and board provider transport are
fixtures. All acceptance/custody and safe-send decisions are production code.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import patch

from otto.packs.boards import boards
from otto.config import load_workspace
from otto.declarations import Invocation, RuleRegistry, RuleEntry, StateRead, ConfirmedResult
from otto.packs.delivery.dispatch_admission import PostBinding, OperationIds, checked_post_spec
from otto.packs.delivery.dispatch_capacity import CapacityStore, CapacityRefusal, PromotionTarget, acceptance_event_id, chatless_event_id, release_event_id
from otto.packs.delivery.dispatch_commands import CommandInputs, ProofReceipt, PromotionSelection, bind_command_rules, register_command_decisions, Session, claim_plan, checked_request, wire_event, repository_gate
from otto.packs.delivery.dispatch_decisions import SUBJECTS, GATE_PREFIX, RunObservation, no_new_failures_subject, forward_subject, claims_digest
from otto.packs.delivery.dispatch_events import FormError, plain, validate_payload
from otto.packs.delivery.dispatch_ports import AuthorityGrant, DecisionAuthorityPort, PromotionPort, ProofPortAdapter, bind_capacity_store, read_wire_payload
from otto.packs.delivery.dispatch_state import read_dispatch
from otto.packs.delivery.dispatch_types import ActorBinding, ActorKey, EventRef, frozen
from otto.send import (Confirmation, Credentials, Destination, SendSpec,
    NotSent, safe_send, content_digest)
from otto.task_events import TaskEventError, TaskEventStore, new_event, project_task_states
from otto.transitions import Effect, invoke
from test_dispatch_admission import (Rig, card, raw_manifest, FakeHBTransport,
    FakePromotionVenue, POOL, OTHER_POOL, DISPATCHER, HOLDER, ORCH, WORKER2,
    BASE, S, charge_tuple)
from test_dispatch_events import (CASES, BOARD, RUN, EXTRA, TASK, SRC,
    actor_key, FakeProofs, capacity_receipt, FakeAuthority, fixture_card)

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = "focused"
ORCHESTRATOR = actor_key(ORCH)
HOLDER_KEY = actor_key(HOLDER)
FIXTURES = {}
STOP = CASES["E04"]["input"]["events"][-1]
BRANCHES = tuple(STOP["data"]["branches"])
RULING_TIME = "2026-12-10T10:00:00Z"
EXPIRY = "2026-12-10T12:00:00Z"


def raw_commands(*, multi=False, **kwargs):
    """The fixture manifest with every command port bound."""
    raw = raw_manifest(multi=multi, **kwargs)
    raw["bindings"].update({key: "fixture." + key for key in
        ("command_store", "command_inputs", "promotion", "decision_authority")})
    repos = ("fixture/one", "fixture/two")
    for kind, prefix in GATE_PREFIX.items():
        raw["decision_kinds"].append({"id": kind, "source": SRC, "resolver": "dispatch." + kind,
            "allowed_gate_ids": [prefix + repo for repo in repos],
            "authority": "fixture.command-authority"})
    return raw


class Authority(FakeAuthority):
    """External role/event grant fixture, not a command success callback."""
    def __init__(self, actors, cards=lambda: ()):
        super().__init__(actors)
        self.cards = cards

    def authorize(self, inv, event, scope):
        binding = self.actors.get(event.actor)
        if binding is not None and scope in binding.scopes:
            if event.kind == "reserved" and any(c.task == event.task and c.dispatcher == event.actor
                                                for c in self.cards()):
                return AuthorityGrant(event.actor, scope, event.kind, event.subject, binding.authority_ref,
                                      event.task, event.attempt, event.ref, event.evidence.digest)
            if (binding.header_role == "orchestrator" and
                (event.kind in {"released", "merged"} or
                 event.kind == "reserved" and event.data["binding"] is None and
                 event.actor.ref == event.subject == event.data["holder"])):
                return AuthorityGrant(event.actor, scope, event.kind, event.subject, binding.authority_ref,
                                      event.task, event.attempt, event.ref, event.evidence.digest)
            if binding.header_role == "manager" and event.kind in {"reserved", "released", "merged"}:
                return AuthorityGrant(event.actor, scope, event.kind, event.subject, binding.authority_ref,
                                      event.task, event.attempt, event.ref, event.evidence.digest)
        return super().authorize(inv, event, scope)


class NativePosts(FakeHBTransport):
    def send(self, spec, attempt_id, payload, credentials, *, follow_redirects):
        self.rig.sent.append(spec.operation_id)
        mode = self.rig.command_fixture.post_mode
        if mode == "not-sent":
            return NotSent(spec.operation_id, spec.binding_digest, attempt_id, "fixture-not-sent")
        native = self.rig.command_fixture.make_native(spec, self.body)
        if mode == "unknown":
            self.rig.command_fixture.pending.append(native)
            return None
        self.rig.world.native.append(native)
        if mode == "lost":
            return None
        provider = str(native["id"])
        return Confirmation(spec.operation_id, spec.binding_digest, attempt_id, provider,
                            f"https://github.com/{spec.workspace}/issues/177#issuecomment-{provider}")


def fixture_registry(workspace):
    return FIXTURES[str(workspace.root)].registry()


def init_event_repository(root):
    """Hold the task event refs without making ``root`` a checkout.

    A bare repository leaves each invocation its own in-process commit journal,
    as the rig always had.
    """
    subprocess.run(["git", "init", "-q", "--bare", str(root)], check=True)


class Fixture:
    def __init__(self, test, *, cards=None, raw=None, multi=False, events="bare"):
        """``events``: a ``bare`` local-only event repository, a ``checkout``
        publishing to its own origin, or ``none``: not a repository at all."""
        self.test = test
        self.events = events
        self.request = "fixture"
        self.raw = raw or raw_commands(multi=multi)
        self.rig = Rig(test, cards=cards or [card(repos=("fixture/one", "fixture/two") if multi else ("fixture/one",)),
                                           card(S, row_order=1)], raw=self.raw)
        self.rig.command_fixture = self
        self.rig.world.authority = Authority(self.rig.world.actors, lambda: self.rig.world.cards)
        self.actor = DISPATCHER
        self.post_mode = "confirmed"
        self.pending = []
        self.preparations = 0
        self.reader_calls = 0
        self.preview = None
        self.preview_barrier = None
        self.preview_wait = None
        self.proof_refs = {}
        self.runs = {}
        self.selections = {}
        self.rulings = {}
        self.evidence = set()
        self.denied_decisions = set()
        self.venue = FakePromotionVenue(())
        self.fail_preflight = set()
        self.fail_before = set()
        self.fail_after = set()
        self.fail_unknown = set()
        self.notes = ()
        self.stop_receipt = "stopped-1"
        self.branches = BRANCHES + (({"repository": "fixture/two", "branch": "task/alpha/A-1",
                                     "head": "d"*40},) if multi else ())
        self.accepted_claims = ()
        self.known_red = {"entries": (), "authorized_deciders": ()}
        self.claim_responsibilities = {}
        self.closure = "close-1"
        self._write_workspace()
        test.addCleanup(lambda: FIXTURES.pop(str(self.rig.root), None))

    def task_events(self):
        """The fixture card's recorded task events, in log order."""
        return TaskEventStore(self.rig.root, TASK.removeprefix("task:").split("/")[0]).read()

    def _write_workspace(self):
        root = self.rig.root
        if self.events == "bare":
            init_event_repository(root)
        elif self.events == "checkout":
            temp = TemporaryDirectory()
            self.test.addCleanup(temp.cleanup)
            self.origin = Path(temp.name) / "origin.git"
            init_event_repository(self.origin)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "remote", "add", "origin",
                            str(self.origin)], check=True)
        (root / "transitions").mkdir()
        for name in ("task-claim", "task-accept", "task-release"):
            (root / "transitions" / (name + ".toml")).write_text(
                (ROOT / "templates/dispatch" / (name + ".toml")).read_text(), encoding="utf-8")
        (root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "fixture"\nskill_namespace = "fixture-"\n'
            '[adapters]\nmodule = "reader.py"\n[transitions]\ndirectory = "transitions"\nrules = "rules"\n'
            + ('[task_events]\nlocal = true\n' if self.events == "bare" else ""),
            encoding="utf-8")
        (root / "reader.py").write_text(
            "from test_dispatch_commands import fixture_registry\n"
            "def rules(workspace):\n    return fixture_registry(workspace)\n", encoding="utf-8")
        FIXTURES[str(root)] = self
        self.workspace = load_workspace(root)

    def inputs(self, inv):
        return CommandInputs(self.actor, self.rig.context(), BOARD,
            self.stop_receipt, self.branches, self.notes, self.closure,
            self.accepted_claims, DISPATCHER, self.claim_responsibilities)

    def decision_port(self, inv):
        return DecisionAuthorityPort(
            lambda invocation, ref, snap: self.rulings.get(ref),
            lambda invocation, row, snap, actor: (
                row["id"] not in self.denied_decisions and row["decider"] == actor.ref
                and actor in {ORCHESTRATOR, snap.tasks[TASK].holder}),
            lambda invocation, ref, row, snap: ref in self.evidence,
            lambda invocation, cond, row, snap: cond == "fixture-satisfied")

    def proof_port(self, inv):
        original = self.rig.world.proofs
        return ProofPortAdapter(original.evidence, original.closure,
            lambda invocation, repository, run, attempt: self.runs.get((repository, run, attempt)),
            lambda invocation, reference, snap: self.proof_refs.get(reference))

    def promotion_port(self, inv):
        def select(invocation, snapshot, row, original):
            selected = self.selections.get(row["repository"].lower())
            if selected is not None and original is not None and original != selected.target:
                raise ValueError("fixture selection changed from original")
            return selected
        def prepare(invocation, target, event_id):
            base = self.venue.effect(target, event_id)
            def needed():
                if target.repository in self.fail_preflight or self.venue.heads[target.repository] not in (
                    target.expected_head, target.head):
                    raise ValueError("fixture ref preflight failed")
                return base.needed()
            def apply():
                if target.repository in self.fail_before:
                    raise ValueError("fixture definitive no-effect refusal")
                if target.repository in self.fail_unknown:
                    self.venue.unknown.add(target.repository)
                    raise ValueError("fixture unknown ref outcome")
                result = base.apply()
                if target.repository in self.fail_after:
                    raise ValueError("fixture lost ref acknowledgment")
                return result
            return Effect(base.name, "change", needed, apply)
        def post_no_effect(invocation, request, snap):
            spec = request.spec
            if (spec.operation_id in self.rig.sent or self.rig.store.safe_send.read(spec.operation_id)
                    is not None or request.intent.record["closing"]):
                return None
            return ConfirmedResult(spec.operation_id, spec.content_digest, spec.destination.target,
                {"outcome": "no-effect", "binding_digest": spec.binding_digest,
                 "closure_permitted": False}, "fixture-post-no-effect:" + spec.operation_id)
        return PromotionPort(select, prepare, self.venue.readback, post_no_effect)

    def ports_for(self, inv):
        registry = bind_capacity_store(RuleRegistry(), self.rig.store, name="fixture.capacity",
                                       context_for=lambda _: self.rig.context())
        observer = registry.readers["fixture.capacity"].func(inv)
        current = self.rig.world.make_ports()
        rules = {**current.rules, "fixture.command_store": lambda _: self.rig.store,
                 "fixture.command_inputs": self.inputs,
                 "fixture.promotion": self.promotion_port, "fixture.decision_authority": self.decision_port,
                 "fixture.command-authority": lambda *args: True,
                 "fixture.known-red": lambda inv: self.known_red}
        return replace(current, capacity_observer=observer, read_proofs=self.proof_port,
                       prepare_board_post=self.prepare, rules=rules,
                       fresh_factory=self.ports_for)

    def registry(self):
        def snapshot(inv):
            self.reader_calls += 1
            ports = self.ports_for(inv)
            snap = read_dispatch(inv, ports)
            self.preview = snap
            if self.preview_barrier:
                self.preview_barrier.wait(timeout=10)
                if self.preview_wait:
                    if not self.preview_wait.wait(timeout=10):
                        raise RuntimeError("fixture first claimant did not finish")
            return StateRead(frozen({"snapshot": snap, "dispatch": snap, "dispatch_ports": ports}))
        registry = register_command_decisions(RuleRegistry(readers={"dispatch.snapshot": RuleEntry(snapshot)}))
        return bind_command_rules(registry)

    def prepare(self, board, msg, sender):
        self.preparations += 1
        body = boards.format_message(msg, extra_types=EXTRA)
        data = json.dumps({"body": body}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        marker = "message_id: " + msg.message_id
        repo, poster = board.repository.lower(), sender.provider_author.lower()
        spec = SendSpec(marker, repo, marker,
            Destination("github", f"/repos/{repo}/issues/{board.root_issue}/comments", poster, poster),
            content_digest(data), marker)
        return safe_send(spec, data, store=self.rig.store.safe_send, transport=NativePosts(self.rig, body),
            authorize_send=lambda actual, payload: actual == spec and payload == data,
            authorize_lookup=lambda actual, _: actual == spec,
            credentials=lambda dest: Credentials(dest))

    def make_native(self, spec, body):
        ids = [c["id"] for c in self.rig.world.native + self.pending]
        return {"id": max(ids, default=1000) + 1, "body": body,
                "user": {"login": spec.destination.poster},
                "created_at": "2026-12-10T11:00:00Z", "updated_at": "2026-12-10T11:00:00Z"}

    def publish_pending(self):
        self.rig.world.native.extend(self.pending)
        self.pending.clear()

    def snapshot(self):
        inv = Invocation("fixture", self.rig.root, {})
        return read_dispatch(inv, self.ports_for(inv))

    def session(self, command, **args):
        arguments = {"task": TASK, "session": self.actor.ref, "request": "fixture", **args}
        inv = Invocation(command, self.rig.root, arguments)
        ports = self.ports_for(inv)
        return Session(inv, read_dispatch(inv, ports), ports, self.inputs(inv), self.rig.store)

    def call(self, command, *args, session=None, dry_run=False):
        return invoke(self.workspace, command, (TASK, "--session", session or self.actor.ref,
                        "--request", self.request, *args), dry_run=dry_run)

    def claim(self, holder=HOLDER, operation="claim-one", *, session=None, dry_run=False):
        return self.call("task-claim", "--holder", holder, "--operation", operation,
                         session=session, dry_run=dry_run)

    def release(self, holder=HOLDER, attempt=None, *, reason="holder exited", transfer=False,
                retirement=None, session=None, dry_run=False):
        attempt = attempt or self.snapshot().tasks[TASK].attempt
        args = ["--holder", holder, "--attempt", attempt, "--reason", reason]
        if transfer:
            args.append("--transfer")
        if retirement:
            args.extend(("--retirement-decision", retirement))
        # Bind evidence to the real current attempt and actual holder;
        # never grant evidence merely because the caller names a holder.
        current = self.snapshot().tasks[TASK]
        if current.attempt == attempt and current.holder is not None:
            self.rig.world.proofs.records.setdefault(("released", self.stop_receipt), []).append(
                (TASK, attempt, current.holder.ref))
        return self.call("task-release", *args, session=session, dry_run=dry_run)

    def accept(self, attempt="reserve-a1", decisions=(), *, session=None, dry_run=False):
        args = ["--attempt", attempt]
        for ref in decisions:
            args.extend(("--decision", ref))
        return self.call("task-accept", *args, session=session, dry_run=dry_run)

    def set_dispatcher(self, actor):
        if not any(a.key == actor for a in self.rig.world.actors):
            binding = ActorBinding(actor, (actor.session_ref,), "fixture-manager",
                    "manager", actor.session_ref, ("project:alpha",), "authority:manager")
            self.rig.world.actors += (binding,)
            self.rig.world.binding = replace(self.rig.world.binding,
                trusted_authors=(*self.rig.world.binding.trusted_authors, binding.provider_author))
            self.rig.world.authority = Authority(self.rig.world.actors, lambda: self.rig.world.cards)
        self.update_card(dispatcher=actor)
        self.rig.tick = replace(self.rig.tick, dispatcher=actor)

    def update_card(self, **changes):
        old = next(c for c in self.rig.world.cards if c.task == TASK)
        self.set_card(replace(old, **changes))

    def set_card(self, card_value):
        self.rig.world.cards = tuple(card_value if c.task == TASK else c for c in self.rig.world.cards)
        self.rig.world.observation = replace(self.rig.world.observation, cards=self.rig.world.cards)

    def remove_card(self):
        self.rig.world.cards = tuple(c for c in self.rig.world.cards if c.task != TASK)
        graph = replace(self.rig.world.graph, project_tasks={"project:alpha": (S,)})
        self.rig.world.graph = graph
        self.rig.world.observation = replace(self.rig.world.observation, cards=self.rig.world.cards, scope=graph)

    def history(self, *, multi=False, claims=(), closed=False, red=False, removed=False):
        events = deepcopy(CASES["E03"]["input"]["events"][:4 if closed else 3])
        if red:
            events[2]["data"]["repositories"][0]["conclusion"] = "failure"
        if multi:
            second = deepcopy(events[2]["data"]["repositories"][0])
            second.update(repository="fixture/two", head="d"*40, run="two-run",
                          receipt="receipt-two", conclusion="success")
            events[2]["data"]["repositories"].append(second)
        events[2]["data"]["claims_left"] = list(claims)
        receipt = capacity_receipt(CASES["A08"]["input"]["cap_one_trace"]["durable_commit"],
                                   outcome="unknown", attempt="reserve-a1")
        self.rig.seed(receipt)
        self.rig.world.proofs = FakeProofs(extra=events)
        self.rig.set_events(events)
        if removed:
            self.remove_card()
        self.bind_proof_rows(events[2])
        return events

    def bind_proof_rows(self, proof):
        targets = []
        for row in proof["data"]["repositories"]:
            repo, head = row["repository"], row["head"]
            ref = row.get("receipt", row["run"])
            receipt = ProofReceipt(ref, EventRef(BOARD, proof["event_id"]), repo, row["branch"],
                head, row["base"], row["run"], row["attempt"], WORKFLOW, head)
            self.proof_refs[ref] = receipt
            run = RunObservation(repo, row["run"], row["attempt"], WORKFLOW, head, True,
                     row["conclusion"], ("test_old",) if row["conclusion"] == "failure" else ())
            self.runs[(repo, run.run, run.attempt)] = run
            target = PromotionTarget(repo, "project/alpha", row["base"], head)
            self.selections[repo] = PromotionSelection(target, head, True, True, (), run.run,
                                                       run.attempt, WORKFLOW, head)
            targets.append(target)
        self.venue = FakePromotionVenue(targets)

    def replace_proof(self, proof):
        self.rig.world.native = [c for c in self.rig.world.native if
            boards.parse_message(c["body"], extra_types=EXTRA).message_id != proof["event_id"]]
        n = self.rig.world.native_comments([proof])[0]
        n["id"] = max((c["id"] for c in self.rig.world.native), default=1000) + 1
        self.rig.world.native.append(n)
        self.rig.world.proofs = FakeProofs(extra=[proof])
        self.bind_proof_rows(proof)

    def ruling(self, kind, subject, name=None, **changes):
        name = name or "ruling-" + str(len(self.rulings) + 1)
        evidence = "fixture-evidence-" + name
        self.evidence.add(evidence)
        row = {"id": name, "kind": kind, "version": 1, "decider": ORCH,
               "authority_source": "fixture-authority", "issued_at": RULING_TIME,
               "expires_at": EXPIRY, "evidence_refs": [evidence], "conditions": [],
               "revoked": False, "supersedes": None, **subject, **changes}
        self.rulings[name] = row
        return name

    def forward(self, repo="fixture/one", *, workflow=WORKFLOW, parents=None, red=False):
        selection = self.selections[repo]
        old = selection.target
        candidate = "c"*40 if repo == "fixture/one" else "f"*40
        moved = "e"*40 if repo == "fixture/one" else "9"*40
        target = PromotionTarget(repo, old.branch, moved, candidate)
        run = RunObservation(repo, "forward-" + repo, 1, workflow, candidate, True,
                             "failure" if red else "success", ("test_old",) if red else ())
        self.runs[(repo, run.run, run.attempt)] = run
        self.selections[repo] = PromotionSelection(target, old.head, True, True,
            tuple(parents or (moved, old.head)), run.run, run.attempt, workflow, candidate)
        self.venue = FakePromotionVenue([s.target for s in self.selections.values()])
        reference = next(r.reference for r in self.proof_refs.values() if r.repository == repo)
        subject = forward_subject(TASK, repository_gate("proof-binding", repo), "reserve-a1", repo, run,
                                  moved, old.head, (moved, old.head), reference)
        return self.ruling("forward-proof", subject)

    def inherited_red(self, repo="fixture/one", *, failures=("test_old",), candidate_failures=None):
        s = self.selections[repo]
        key = (repo, s.run, s.run_attempt)
        run = self.runs[key]
        if candidate_failures is not None:
            run = replace(run, failures=tuple(candidate_failures), conclusion="failure")
            self.runs[key] = run
        base = RunObservation(repo, "base-" + repo, 1, run.workflow, s.target.expected_head,
                              True, "failure", tuple(failures))
        self.runs[(repo, base.run, base.attempt)] = base
        self.selections[repo] = replace(s, base_run=base.run, base_attempt=base.attempt)
        subject = no_new_failures_subject(TASK, repository_gate("proof-result", repo),
                                          "reserve-a1", run, base)
        if subject is None:
            # Deliberately stale comparison; authority alone cannot change
            # the observed test-ID set comparison.
            old = replace(run, failures=("test_old",))
            subject = no_new_failures_subject(TASK, repository_gate("proof-result", repo),
                                               "reserve-a1", old, base)
        return self.ruling("no-new-failures", subject)

    def carried(self, claims, repo="fixture/one"):
        s = self.selections[repo]
        ids = ["claim-" + str(i) for i in range(len(claims))]
        self.claim_responsibilities[repo] = {"claim_ids": ids, "receiving_owner": ORCH,
                                            "responsibility": "later-proof"}
        subject = {"task": TASK, "gate": repository_gate("claims", repo),
            "repository": repo, "attempt": "reserve-a1", "candidate_sha": s.run_head,
            "run": s.run, "run_attempt": s.run_attempt, "claims_digest": claims_digest(claims),
            "claim_ids": ids, "receiving_owner": ORCH, "responsibility": "later-proof"}
        return self.ruling("claims-carried", subject)

    def retirement(self, *, attempt="reserve-a1"):
        s = self.session("task-accept", attempt=attempt, decision=[])
        with self.rig.store.guard(TASK) as guard:
            request = guard.recover_acceptance(TASK, s.snapshot, attempt=attempt,
                                               invocation=s.invocation, ports=s.ports)
        record = plain(request.intent.record)
        digest = sha256(json.dumps(record, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=True).encode("ascii")).hexdigest()
        revisions = {pool: {"store": o.store_identity, "coordinator": o.coordinator,
                            "generation": o.binding_generation, "revision": o.revision}
                     for pool, o in s.snapshot.capacity.items()}
        evidence = ["fixture-ref-readback:" + t.repository for t in request.promotions]
        evidence.append("fixture-post-no-effect:" + request.spec.operation_id)
        self.evidence.update(evidence)
        name = "retire-" + attempt
        row = {"id": name, "kind": "acceptance-retired", "task": TASK, "holder": request.holder.ref,
                "attempt": attempt, "operation_id": request.spec.operation_id, "record_digest": digest,
                "revisions": revisions, "decider": ORCH, "authority_source": "board-decision",
                "issued_at": RULING_TIME, "expires_at": EXPIRY, "evidence_refs": evidence,
                "revoked": False, "supersedes": None}
        self.rulings[name] = row
        return name, record

    def messages(self, kind=None):
        messages = [boards.parse_message(c["body"], extra_types=EXTRA) for c in self.rig.world.native]
        return [m for m in messages if kind is None or m.message_type == kind]


class CommandAssertions:
    def accepted(self, receipt):
        self.assertTrue(receipt.ok, receipt.render())
        return receipt

    def refused(self, receipt, code=None):
        self.assertFalse(receipt.ok, receipt.render())
        if code:
            self.assertIn(code, receipt.render())
        return receipt

    def fixture(self, **kw):
        return Fixture(self, **kw)

    def proof(self, *, multi=False, claims=(), red=False):
        f = self.fixture(multi=multi)
        f.history(multi=multi, claims=claims, red=red)
        return f

    def assert_custody(self, f, holder, phase=None):
        state = f.snapshot().tasks[TASK]
        self.assertEqual(state.holder, actor_key(holder) if isinstance(holder, str) else holder)
        if phase:
            self.assertEqual(state.phase, phase)
        return state

    def assert_done(self, f):
        state = self.assert_custody(f, None, "done")
        self.assertEqual(state.lifecycle, "done")
        self.assertEqual(state.writer_charge, 0)
        self.assertEqual(len(f.messages("MERGED")), 1)
        return state

    def assert_no_promotion(self, f):
        self.assertEqual(f.venue.applied, [])
        self.assertEqual(f.messages("MERGED"), [])

    def adopted_earlier(self, *, stale=False):
        f = self.proof()
        original = f.snapshot().tasks[TASK].proof
        old_ref = original.data["repositories"][0].get("receipt", original.data["repositories"][0]["run"])
        old_receipt = f.proof_refs[old_ref]
        self.accepted(f.release(attempt=original.attempt, transfer=True))
        transfer = next(e for e in f.snapshot().events if e.kind == "released" and e.attempt == original.attempt)
        f.set_card(card(holder=WORKER2, binding="worker-2/g1"))
        self.accepted(f.claim(WORKER2, "replacement"))
        current = self.assert_custody(f, WORKER2)
        holder = WORKER2
        if stale:
            f.actor = ORCHESTRATOR
            self.refused(f.accept(attempt=current.attempt), "proof-missing")
            self.refused(f.release(HOLDER, current.attempt), "stale-attempt")
            self.accepted(f.release(WORKER2, current.attempt))
            self.assertIsNone(f.snapshot().tasks[TASK].holder)
            self.accepted(f.claim(ORCH, "orchestrator-adoption"))
            current = self.assert_custody(f, ORCH)
            holder = ORCH
        # The current holder explicitly adopts the exact earlier receipt.
        # This is external, authorized proof evidence, not a second reservation
        # or a fabricated successful accept. The reducer verifies it normally.
        data = plain(original.data)
        p = {"version": 1, "event_id": "adopted-proof", "kind": "proof", "run": RUN,
             "task": TASK, "attempt": current.attempt, "actor": holder, "subject": holder,
             "causes": [], "data": data,
             "observed_source": {"created_at": "2026-12-10T11:00:00Z"}}
        native = f.rig.world.native_comments([p])[0]
        native["id"] = max(c["id"] for c in f.rig.world.native) + 1
        f.rig.world.native.append(native)
        f.rig.world.proofs.records.setdefault(("proof", old_ref), []).append(
            (TASK, current.attempt, holder))
        f.proof_refs[old_ref] = replace(old_receipt, transfer=transfer.ref)
        f.actor = ORCHESTRATOR
        self.assert_custody(f, holder, "proof")
        subject = {"task": TASK, "gate": repository_gate("proof-author", old_receipt.repository),
            "repository": old_receipt.repository, "attempt": current.attempt,
            "candidate_sha": old_receipt.head, "run": old_receipt.run,
            "run_attempt": old_receipt.run_attempt, "proof": old_ref,
            "old_attempt": original.attempt, "new_attempt": current.attempt,
            "old_holder": original.actor.ref, "new_holder": holder, "transfer": transfer.event_id}
        ruling = f.ruling("holder-chain", subject)
        return f, current.attempt, ruling, original.ref


class ContractFixtures(CommandAssertions, unittest.TestCase):
    def test_C01(self):
        f = self.proof(claims=["not-owned"])
        f.actor = HOLDER_KEY
        f.runs.clear()
        f.selections.clear()
        receipt = self.refused(f.accept())
        codes = {g.code for g in receipt.findings}
        self.assertTrue({"actor-not-allowed", "proof-run-missing", "claims-unassigned",
                         "plan-ref-missing", "run-conclusion"} <= codes, receipt.render())
        self.assertEqual(f.reader_calls, 1)
        self.assertEqual(f.preparations, 0)
        self.assert_no_promotion(f)

    def test_C02(self):
        f = self.fixture()
        self.accepted(f.claim())
        first = self.assert_custody(f, HOLDER).attempt
        f.notes = ("note 1", "note 2")
        self.accepted(f.release(attempt=first))
        f.set_card(card(holder=WORKER2, binding="worker-2/g1"))
        self.accepted(f.claim(WORKER2, "second"))
        second = self.assert_custody(f, WORKER2).attempt
        self.assertNotEqual(first, second)
        f.notes = ("note 3",)
        self.accepted(f.release(WORKER2, second))
        releases = [e for e in f.snapshot().events if e.kind == "released"]
        self.assertEqual([e.data["notes"] for e in releases], [("note 1", "note 2"), ("note 3",)])
        self.assertEqual([e.data["branches"] for e in releases], [BRANCHES, BRANCHES])
        before = len(f.rig.sent)
        self.accepted(f.release(attempt=first))
        self.assertEqual(len(f.rig.sent), before)
        self.assertEqual(len(releases), 2)

    def test_C03(self):
        for first_route, first_mode in (("web", "confirmed"), ("ember", "confirmed"), ("web", "unknown")):
            with self.subTest(first_route=first_route, mode=first_mode):
                raw = raw_commands(disjoint=True, cap=1, starts=1)
                a = self.fixture(cards=[card(routes=("web", "ember"), route="web")], raw=raw)
                b = self.fixture(cards=[card(routes=("web", "ember"), route="ember",
                                             holder=WORKER2, binding="worker-2/g1")], raw=raw)
                # Independent caller/store instances, same verified coordinator
                # and physical per-pool stores, same external board history.
                b.rig.binding = a.rig.binding
                b.rig.store = CapacityStore(b.rig.manifest, a.rig.binding, extra_types=EXTRA)
                b.rig.world.native = a.rig.world.native
                self.assertIsNot(a.rig.store, b.rig.store)
                self.assertNotEqual(a.rig.store.paths[POOL], a.rig.store.paths[OTHER_POOL])
                first, second = (a, b) if first_route == "web" else (b, a)
                fh, sh = (HOLDER, WORKER2) if first_route == "web" else (WORKER2, HOLDER)
                first.post_mode = first_mode
                first.preview_barrier = second.preview_barrier = Barrier(2)
                finished = Event()
                second.preview_wait = finished
                def run_first():
                    try:
                        return first.claim(fh, "first")
                    finally:
                        finished.set()
                with ThreadPoolExecutor(max_workers=2) as pool:
                    r1 = pool.submit(run_first)
                    r2 = pool.submit(second.claim, sh, "second")
                    one, two = r1.result(timeout=30), r2.result(timeout=30)
                first.preview_barrier = second.preview_barrier = second.preview_wait = None
                self.assertIsNone(first.preview.tasks[TASK].holder)
                self.assertIsNone(second.preview.tasks[TASK].holder)
                self.refused(two)
                if first_mode == "confirmed":
                    self.accepted(one)
                    self.assert_custody(first, fh, "unstarted")
                else:
                    self.refused(one)
                    self.assertIsNone(first.snapshot().tasks[TASK].holder)
                    self.assertEqual(first.snapshot().allocations[POOL].unknown, 1)
                    self.assertEqual(first.messages("RESERVE"), [])
                    first.publish_pending()
                    self.accepted(first.claim(fh, "first"))
                    self.assert_custody(first, fh, "unstarted")
                    self.assertEqual(first.snapshot().allocations[POOL].unknown, 0)
                snap = first.snapshot()
                winner = POOL if first_route == "web" else OTHER_POOL
                loser = OTHER_POOL if winner == POOL else POOL
                self.assertEqual(snap.allocations[winner].total_charge, 1)
                self.assertEqual(snap.allocations[loser].total_charge, 0)
                self.assertEqual(len(snap.capacity[winner].receipts), 1)
                self.assertEqual(len(snap.capacity[loser].receipts), 0)
                self.assertEqual(sum(snap.capacity[winner].used_starts.values()), 1)
                self.assertEqual(sum(snap.capacity[loser].used_starts.values()), 0)
                self.assertEqual(len(first.rig.sent), 1)
                self.assertEqual(second.rig.sent, [])
                self.assertEqual(len(first.messages("RESERVE")), 1)
                self.refused(second.claim(sh, "second"))
                self.assertEqual(second.rig.sent, [])
        missing = self.fixture(cards=[card(routes=("web", "ember"), route="ember")],
                               raw=raw_commands(disjoint=True))
        path = missing.rig.store.paths[POOL]
        path.rename(path.with_suffix(".missing"))
        self.refused(missing.claim(), "coverage")
        self.assertEqual(missing.rig.sent, [])
        self.assertEqual(missing.snapshot().capacity[OTHER_POOL].receipts, ())
        self.assertEqual(sum(missing.snapshot().capacity[OTHER_POOL].used_starts.values()), 0)

    def test_C04(self):
        f = self.fixture()
        f.history(closed=True)
        self.refused(f.claim(), "task-closed")
        self.assertEqual(f.rig.sent, [])
        g = self.proof()
        g.rig.world.native.extend(g.rig.world.native_comments([deepcopy(STOP)]))
        g.rig.world.native[-1]["id"] = 1004
        self.assertIsNone(g.snapshot().tasks[TASK].holder)
        self.accepted(g.claim(operation="after-external-release"))

    def test_C05(self):
        f = self.proof(multi=True)
        f.fail_before.add("fixture/two")
        receipt = self.refused(f.accept())
        self.assertIn("fixture/one:project/alpha", receipt.changed)
        self.assertEqual(len(f.venue.applied), 1)
        self.assert_custody(f, HOLDER, "proof")
        self.assertEqual(f.messages("MERGED"), [])
        f.fail_before.clear()
        f.rig.restart()
        self.accepted(f.accept())
        self.assert_done(f)
        self.assertEqual(len(f.venue.applied), 2)
        self.assertEqual(len(f.rig.sent), 1)

    def test_C06(self):
        f = self.proof()
        f.post_mode = "unknown"
        self.refused(f.accept())
        self.assert_custody(f, HOLDER, "proof")
        self.refused(f.accept())
        self.assertEqual(len(f.rig.sent), 1)
        self.assertEqual(len(f.venue.applied), 1)
        f.publish_pending()
        f.rig.restart()
        self.accepted(f.accept())
        self.assert_done(f)
        self.assertEqual(len(f.rig.sent), 1)
        self.assertEqual(len(f.venue.applied), 1)

    def test_C07(self):
        f = self.proof(multi=True)
        receipt = self.accepted(f.accept(dry_run=True))
        self.assertEqual(receipt.status, "dry-run")
        self.assert_no_promotion(f)
        self.assertEqual(f.rig.sent, [])
        self.assertEqual(f.task_events(), [])
        f.fail_preflight.add("fixture/two")
        self.refused(f.accept(), "preflight")
        self.assert_no_promotion(f)
        self.assertEqual(f.rig.sent, [])

    def test_114_exact_scoped_orchestrator_self_claim(self):
        f = self.fixture()
        for actor in (replace(ORCHESTRATOR, binding_generation=2),
                      actor_key("actor:beta/orchestrator/session-orch-b/g1")):
            f.actor = actor
            self.refused(f.claim(actor.ref, "foreign"), "actor-not-allowed")
            self.assertIsNone(f.snapshot().tasks[TASK].holder)
        f.actor = ORCHESTRATOR
        self.refused(f.claim(HOLDER), "actor-not-allowed")
        self.assertIsNone(f.snapshot().tasks[TASK].holder)
        self.assertEqual(f.rig.sent, [])
        self.accepted(f.claim(ORCH, "own"))
        state = self.assert_custody(f, ORCH, "chatless")
        self.assertEqual(state.card.dispatcher, DISPATCHER)
        self.assertEqual(state.reservation.actor, ORCHESTRATOR)
        self.assertEqual(state.reservation.subject, ORCH)
        self.assertEqual(state.reservation.data["holder"], ORCH)
        self.assertIsNone(state.reservation.data["binding"])
        self.assertEqual(state.writer_charge, 0)
        self.assertEqual(sum(f.snapshot().capacity[POOL].used_starts.values()), 0)
        self.accepted(f.claim(ORCH, "own"))
        self.refused(f.claim(ORCH, "other"))
        self.assertEqual(len(f.rig.sent), 1)
        for actor in (replace(ORCHESTRATOR, binding_generation=2),
                      actor_key("actor:beta/orchestrator/session-orch-b/g1")):
            f.actor = actor
            self.refused(f.claim(actor.ref, "foreign"))
            self.assertEqual(len(f.rig.sent), 1)

    def test_114_guard_itself_refuses_other_holder_and_stale_scope(self):
        f = self.fixture()
        f.actor = ORCHESTRATOR
        s = f.session("task-claim", holder=ORCH, operation="direct")
        eid = chatless_event_id(s.snapshot.scope.workspace, TASK, "direct")
        for holder in (HOLDER_KEY,):
            p = wire_event(s, eid, "reserved", holder, eid,
                {"holder": holder.ref, "base": BASE, "repository": "fixture/one", "route": "web",
                 "binding": None, "operation_id": eid, "chatless_role": holder.role_ref})
            binding, payload, effect, spec, body = checked_request(s, BOARD, holder, p)
            with f.rig.store.guard(TASK) as guard:
                with self.assertRaises(CapacityRefusal):
                    guard.register_chatless(TASK, s.snapshot, (), payload, spec, body=body,
                                            board=binding.board, sender=binding.sender)
        p = wire_event(s, eid, "reserved", ORCHESTRATOR, eid,
            {"holder": ORCH, "base": BASE, "repository": "fixture/one", "route": "web",
             "binding": None, "operation_id": eid, "chatless_role": ORCHESTRATOR.role_ref})
        binding, payload, _, spec, body = checked_request(s, BOARD, ORCHESTRATOR, p)
        for bad_sender in (replace(binding.sender, key=replace(ORCHESTRATOR, binding_generation=2)),
                           replace(binding.sender, scopes=("project:beta",))):
            with f.rig.store.guard(TASK) as guard:
                with self.assertRaises(CapacityRefusal):
                    guard.register_chatless(TASK, s.snapshot, (), payload, spec, body=body,
                                            board=binding.board, sender=bad_sender)
        self.assertEqual(f.rig.sent, [])
        self.assertEqual(f.snapshot().capacity[POOL].receipts, ())

    def test_166_note_roundtrip_worker_and_chatless_and_no_note_bytes(self):
        note = "R17 cut: ordered presses unqualified; " + "step one only, claims left carried; " * 24
        self.assertGreater(len(note), 600)
        for chatless in (False, True):
            with self.subTest(chatless=chatless):
                f = self.fixture(cards=[card(claim_note=note)])
                f.actor = ORCHESTRATOR if chatless else DISPATCHER
                who = ORCH if chatless else HOLDER
                self.accepted(f.claim(who))
                event = self.assert_custody(f, who).reservation
                msg = f.messages("RESERVE")[0]
                self.assertTrue(msg.body.endswith("\n\n" + note))
                payload = read_wire_payload(f.rig.manifest.forms, msg, EXTRA)
                self.assertEqual(payload["event_id"], event.event_id)
                self.assertNotIn("note", payload["data"])
                self.assertNotIn("notes", payload["data"])
                recorded = f.task_events()[-1]
                self.assertIn(event.event_id, recorded.meta["note"])
                self.assertNotIn(note, recorded.meta["note"])
                self.assertIn(who, recorded.meta["note"])
                row = f.rig.store.safe_send.read("message_id: " + event.event_id)
                data = json.dumps({"body": event.evidence.body}, sort_keys=True,
                    separators=(",", ":"), ensure_ascii=True).encode("ascii")
                self.assertEqual(row.spec.content_digest, content_digest(data))
                f.notes = ()
                self.accepted(f.release(who))
                self.assertTrue(f.messages("RESERVE")[0].body.endswith(note))
        f = self.fixture()
        s = f.session("task-claim", holder=ORCH, operation="bytes")
        p = wire_event(s, "bytes", "reserved", ORCHESTRATOR, "bytes",
                {"holder": ORCH, "base": BASE, "repository": "fixture/one", "route": "web",
                 "binding": None, "operation_id": "bytes", "chatless_role": ORCHESTRATOR.role_ref})
        binding = f.rig.post_binding(s.snapshot, ORCHESTRATOR)
        _, _, body = checked_post_spec(binding, "RESERVE", p)
        msg = boards.parse_message(body, extra_types=EXTRA)
        self.assertEqual(msg.body, "payload: " + f.rig.manifest.forms.render("RESERVE", p))

    def test_removed_row_release_and_transfer(self):
        f = self.fixture()
        f.rig.seed(capacity_receipt(CASES["A08"]["input"]["cap_one_trace"]["durable_commit"],
                                  outcome="unknown", attempt="reserve-a1"))
        f.rig.set_events(deepcopy(CASES["E04"]["input"]["events"][:2]))
        f.remove_card()
        self.accepted(f.release(attempt="reserve-a1"))
        state = f.snapshot().tasks[TASK]
        self.assertEqual(state.lifecycle, "removed")
        self.assertIsNone(state.holder)
        self.assertEqual(f.task_events(), [])
        g = self.fixture()
        self.accepted(g.claim())
        first = g.snapshot().tasks[TASK].attempt
        self.accepted(g.release(attempt=first, transfer=True))
        g.set_card(card(holder=WORKER2, binding="worker-2/g1"))
        self.accepted(g.claim(WORKER2, "transfer"))
        self.assertNotEqual(self.assert_custody(g, WORKER2).attempt, first)

    def test_retirement_no_effect_survives_restart_and_replay_refuses(self):
        f = self.proof()
        f.fail_before.add("fixture/one")
        self.refused(f.accept())
        name, original = f.retirement()
        self.refused(f.release(attempt="reserve-a1"))
        f.rig.restart()
        self.accepted(f.release(attempt="reserve-a1", retirement=name))
        state = self.assert_custody(f, None, "released")
        self.assertEqual(state.lifecycle, "open")
        self.assertEqual(f.messages("MERGED"), [])
        self.assertEqual(f.venue.applied, [])
        f.rig.restart()
        s = f.session("task-release", holder=HOLDER, attempt="reserve-a1", reason="holder exited")
        with f.rig.store.guard(TASK) as guard:
            intents = guard.observe_acceptances(TASK, s.snapshot, invocation=s.invocation, ports=s.ports)
            self.assertEqual(len(intents), 1)
            self.assertTrue(intents[0].resolved)
            record = plain(intents[0].record)
            audit = record.pop("retirement")
            self.assertEqual(record, original)
            self.assertEqual(audit["decision"]["id"], name)
            with self.assertRaises(CapacityRefusal):
                guard.retire_acceptance(TASK, s.snapshot, (), holder=HOLDER_KEY,
                    attempt="reserve-a1", dispatcher=DISPATCHER, decision_ref=name,
                    invocation=s.invocation, ports=s.ports)
        self.assertEqual(len(f.messages("RELEASE")), 1)

    def test_retirement_refuses_stale_authority_partial_unknown_and_confirmed_effects(self):
        for mode in ("expired", "wrong-generation", "stale-revision", "revoked",
                     "partial", "unknown-ref", "unknown-post", "confirmed"):
            with self.subTest(mode=mode):
                f = self.proof(multi=mode == "partial")
                if mode == "partial":
                    f.fail_before.add("fixture/two")
                elif mode == "unknown-ref":
                    f.fail_unknown.add("fixture/one")
                elif mode == "unknown-post":
                    f.post_mode = "unknown"
                elif mode != "confirmed":
                    f.fail_before.add("fixture/one")
                result = f.accept()
                if mode == "confirmed":
                    self.accepted(result)
                else:
                    self.refused(result)
                name, original = f.retirement()
                row = f.rulings[name]
                if mode == "expired":
                    row["expires_at"] = RULING_TIME
                elif mode == "wrong-generation":
                    row["holder"] = HOLDER.replace("/g1", "/g2")
                elif mode == "stale-revision":
                    row["revisions"][POOL]["revision"] += 1
                elif mode == "revoked":
                    row["revoked"] = True
                before = list(f.rig.sent)
                s = f.session("task-release", holder=HOLDER, attempt="reserve-a1", reason="holder exited")
                with f.rig.store.guard(TASK) as guard:
                    with self.assertRaises(CapacityRefusal):
                        guard.retire_acceptance(TASK, s.snapshot, (), holder=HOLDER_KEY,
                            attempt="reserve-a1", dispatcher=DISPATCHER, decision_ref=name,
                            invocation=s.invocation, ports=s.ports)
                self.assertEqual(f.rig.sent, before)
                self.assertEqual(f.messages("RELEASE"), [])
                if mode != "confirmed":
                    self.assert_custody(f, HOLDER, "proof")
                    self.refused(f.release(attempt="reserve-a1"))
                    self.assertEqual(f.rig.sent, before)



class ImportedBehaviorTests(CommandAssertions, unittest.TestCase):
    """Pinned source selectors; legacy prose syntax is not reproduced."""

    def test_claim_accepts_an_open_card_with_a_note(self):
        f = self.fixture(cards=[card(claim_note="ordinary open note")])
        self.accepted(f.claim())
        state = self.assert_custody(f, HOLDER, "unstarted")
        self.assertTrue(state.reservation.evidence.body.endswith("ordinary open note"))

    def test_an_open_note_naming_a_merge_without_the_dash_names_the_dash(self):
        f = self.fixture(cards=[card(claim_note="consider merge when ready")])
        self.assertEqual(f.snapshot().tasks[TASK].lifecycle, "open")
        self.accepted(f.claim())
        self.assertTrue(f.messages("RESERVE")[0].body.endswith("consider merge when ready"))

    def test_claim_still_refuses_an_open_cell_that_records_a_merge(self):
        f = self.fixture(cards=[replace(card(), progress_closed=True)])
        self.refused(f.claim(), "task-closed")
        self.assertEqual(f.rig.sent, [])

    def test_a_board_reservation_progress_no_longer_names_is_released_then_claimed_by_progress_holder(self):
        f = self.fixture()
        self.accepted(f.claim())
        old = self.assert_custody(f, HOLDER).attempt
        f.set_card(card(holder=WORKER2, binding="worker-2/g1"))
        self.refused(f.claim(WORKER2, "replacement"))
        self.accepted(f.release(HOLDER, old, transfer=True))
        self.accepted(f.claim(WORKER2, "replacement"))
        self.assertNotEqual(self.assert_custody(f, WORKER2).attempt, old)

    def test_dispatcher_claims_only_its_plans_cards_and_cannot_start_a_review(self):
        f = self.fixture()
        for actor in (ORCHESTRATOR, HOLDER_KEY):
            f.actor = actor
            self.refused(f.claim(HOLDER), "actor-not-allowed")
        f.actor = DISPATCHER
        self.accepted(f.claim())
        self.assert_custody(f, HOLDER)
        g = self.fixture()
        current = g.snapshot().tasks[TASK].card
        fields = plain(current.fields)
        fields["admission"]["work"] = "review"
        g.update_card(fields=fields)
        self.refused(g.claim(), "review start")
        self.assertEqual(g.rig.sent, [])

    def test_old_spelling_dispatcher_actor_keeps_the_chatless_claim(self):
        # An actor recorded under the pre-rename role spelling is still the
        # card's dispatcher for its own chatless claim.
        f = self.fixture()
        old = actor_key("actor:alpha/deployer/session-dispatch-old/g1")
        f.set_dispatcher(old)
        f.actor = old
        self.accepted(f.claim(old.ref, "old-spelling"))
        self.assert_custody(f, old, "chatless")

    def test_orchestrator_claims_a_dispatcher_plan_card_only_as_its_own_holder(self):
        ContractFixtures.test_114_exact_scoped_orchestrator_self_claim(self)

    def test_dispatcher_line_for_other_plans_leaves_this_plan_with_the_orchestrator(self):
        f = self.fixture()
        f.set_dispatcher(ORCHESTRATOR)
        f.actor = DISPATCHER
        self.refused(f.claim(), "actor-not-allowed")
        f.actor = ORCHESTRATOR
        self.accepted(f.claim(HOLDER))
        self.assertEqual(self.assert_custody(f, HOLDER).reservation.actor, ORCHESTRATOR)

    def test_accept_fast_forwards_closes_and_replies_to_the_reservation(self):
        f = self.proof()
        receipt = self.accepted(f.accept())
        self.assert_done(f)
        self.assertEqual(f.venue.heads["fixture/one"], "a"*40)
        self.assertIn("fixture/one:project/alpha", receipt.changed)
        merged = f.messages("MERGED")[0]
        self.assertEqual(merged.reply_to, "reserve-a1")
        payload = read_wire_payload(f.rig.manifest.forms, merged, EXTRA)
        self.assertIn("proof-p2", payload["causes"])
        self.assertEqual(payload["data"]["head"], "a"*40)

    def test_accept_is_allowed_to_the_orchestrator_and_refuses_other_sessions(self):
        f = self.proof()
        f.actor = HOLDER_KEY
        self.refused(f.accept(), "actor-not-allowed")
        f.actor = ActorKey("role:alpha/manager", "other-manager", 1)
        self.refused(f.accept(), "actor-not-allowed")
        f.actor = ORCHESTRATOR
        self.accepted(f.accept(session=ORCHESTRATOR.session_ref))
        self.assert_done(f)

    def test_accept_refuses_when_behind_and_when_another_card_moved_the_branch_first(self):
        f = self.proof()
        f.venue.heads["fixture/one"] = "e"*40
        self.refused(f.accept(), "preflight")
        self.assertEqual(f.venue.heads["fixture/one"], "e"*40)
        self.assert_no_promotion(f)

    def test_accept_refuses_a_red_or_missing_run_and_a_wrong_tip(self):
        f = self.proof(red=True)
        self.refused(f.accept(), "proof-result")
        key = ("fixture/one", "c7", 1)
        f.runs.pop(key)
        self.refused(f.accept(), "proof-run-missing")
        f.runs[key] = RunObservation("fixture/one", "c7", 1, WORKFLOW, BASE, True, "success", ())
        self.refused(f.accept(), "proof-run-missing")
        self.assert_no_promotion(f)

    def test_accept_takes_a_run_on_a_proof_only_child_the_ready_proof_names(self):
        f = self.proof()
        ref = f.proof_refs["c7"]
        child = "c"*40
        f.proof_refs["c7"] = replace(ref, run_head=child, run_parents=(ref.head,), source_equal=False)
        f.runs[("fixture/one", "c7", 1)] = replace(f.runs[("fixture/one", "c7", 1)], head=child)
        f.selections["fixture/one"] = replace(f.selections["fixture/one"], run_head=child)
        self.refused(f.accept(), "proof-binding")
        f.proof_refs["c7"] = replace(f.proof_refs["c7"], source_equal=True)
        self.accepted(f.accept())
        self.assert_done(f)
        self.assertEqual(f.venue.heads["fixture/one"], ref.head)

    def test_accept_lists_a_red_run_and_claims_left_together_each_with_who_acts(self):
        f = self.proof(red=True, claims=("Windows not run",))
        result = self.refused(f.accept())
        by_code = {g.code: g for g in result.findings}
        self.assertEqual(by_code["proof-result"].deciding_role, "orchestrator")
        self.assertEqual(by_code["claims-unassigned"].deciding_role, "orchestrator")
        self.assert_no_promotion(f)

    def test_accept_takes_an_earlier_holders_proof_the_current_holder_or_orchestrator_accepts(self):
        f, attempt, decision, original = self.adopted_earlier()
        self.refused(f.accept(attempt=attempt), "holder-chain-unverified")
        self.accepted(f.accept(attempt=attempt, decisions=[decision]))
        self.assert_done(f)
        self.assertTrue(any(e.ref == original for e in f.snapshot().events))
        self.assertNotEqual(attempt, "reserve-a1")

    def test_accept_takes_a_green_run_on_the_forward_merge_of_the_proof_onto_the_moved_plan_head(self):
        f = self.proof()
        ruling = f.forward()
        self.accepted(f.accept(decisions=[ruling]))
        self.assert_done(f)
        self.assertEqual(f.venue.heads["fixture/one"], "c"*40)

    def test_accept_takes_a_forward_merge_while_the_task_branch_holds_a_misordered_merge_of_the_tip(self):
        f = self.proof()
        ruling = f.forward()
        f.selections["fixture/one"] = replace(f.selections["fixture/one"], task_tip="7"*40)
        self.accepted(f.accept(decisions=[ruling]))
        self.assert_done(f)
        self.assertEqual(f.venue.heads["fixture/one"], "c"*40)

    def test_accept_takes_a_red_proof_the_orchestrators_forward_merge_repaired(self):
        f = self.proof(red=True)
        ruling = f.forward()
        self.refused(f.accept(), "forward-proof-unverified")
        self.accepted(f.accept(decisions=[ruling]))
        self.assert_done(f)
        self.assertEqual(f.venue.heads["fixture/one"], "c"*40)

    def test_accept_takes_a_proof_run_on_another_commit_the_orchestrators_forward_merge_repaired(self):
        f = self.proof(red=True)
        f.runs[("fixture/one", "c7", 1)] = replace(f.runs[("fixture/one", "c7", 1)], head="9"*40)
        self.refused(f.accept(), "proof-run-missing")
        ruling = f.forward()
        self.accepted(f.accept(decisions=[ruling]))
        self.assert_done(f)

    def test_accept_takes_a_red_forward_merge_run_ruled_with_no_new_failures_by_id(self):
        f = self.proof()
        forward = f.forward(red=True)
        inherited = f.inherited_red()
        self.refused(f.accept(decisions=[forward]), "proof-result")
        self.accepted(f.accept(decisions=[forward, inherited]))
        self.assert_done(f)

    def test_accept_refuses_a_forward_merge_run_from_another_workflow(self):
        f = self.proof()
        f.forward(workflow="other-workflow")
        self.refused(f.accept(), "forward-proof-unverified")
        self.assert_no_promotion(f)

    def test_accept_takes_a_forward_merge_run_from_another_workflow_the_ruling_names(self):
        f = self.proof()
        decision = f.forward(workflow="other-workflow")
        original = deepcopy(f.rulings[decision])
        f.rulings[decision]["workflow"] = WORKFLOW
        self.refused(f.accept(decisions=[decision]), "forward-proof-unverified")
        f.rulings[decision] = original
        self.accepted(f.accept(decisions=[decision]))
        self.assert_done(f)

    def test_accept_refuses_a_forward_merge_whose_second_parent_is_not_the_proven_tip(self):
        f = self.proof()
        decision = f.forward(parents=("e"*40, "9"*40))
        self.refused(f.accept(decisions=[decision]), "forward-proof-unverified")
        self.assert_no_promotion(f)

    def test_accept_claims_left_needs_none_a_listed_phrase_or_a_ruling(self):
        none = self.proof()
        self.accepted(none.accept())
        self.assert_done(none)
        listed = self.proof(claims=("Windows not run",))
        listed.accepted_claims = ("Windows not run",)
        self.accepted(listed.accept())
        self.assert_done(listed)
        carried = self.proof(claims=("Windows not run",))
        self.refused(carried.accept(), "claims-unassigned")
        ruling = carried.carried(("Windows not run",))
        self.accepted(carried.accept(decisions=[ruling]))
        self.assert_done(carried)

    def test_accept_takes_a_red_run_the_orchestrator_ruled_has_no_new_failures_by_id(self):
        f = self.proof(red=True)
        ruling = f.inherited_red()
        key = ("fixture/one", "c7", 1)
        old = f.runs[key]
        f.runs[key] = replace(old, failures=("test_old", "test_new"))
        self.refused(f.accept(decisions=[ruling]), "proof-result")
        f.runs[key] = old
        self.accepted(f.accept(decisions=[ruling]))
        self.assert_done(f)
        self.assertTrue(f.runs[key].red)

    def test_accept_reads_a_ready_proof_whose_tests_and_claims_left_follow_on_later_lines(self):
        f = self.proof(claims=("Windows not run\nruntime proof later",))
        f.accepted_claims = ("Windows not run\nruntime proof later",)
        observed = f.snapshot().tasks[TASK].proof
        self.assertEqual(observed.data["claims_left"], f.accepted_claims)
        self.assertEqual(observed.data["repositories"][0]["run"], "c7")
        self.accepted(f.accept())
        self.assert_done(f)

    def test_accept_reads_claims_left_that_start_on_the_next_line(self):
        f = self.proof(claims=("runtime\nexact handoff",))
        f.accepted_claims = ("runtime",)
        self.refused(f.accept(), "claims-unassigned")
        f.accepted_claims = ("runtime\nexact handoff",)
        self.accepted(f.accept())
        self.assert_done(f)

    def test_accept_reads_a_ready_proof_that_names_its_card_first_and_ends_the_sha_sentence(self):
        f = self.proof()
        event = deepcopy(CASES["E03"]["input"]["events"][2])
        event.pop("observed_source")
        event["data"]["repositories"][0]["head"] += "."
        with self.assertRaises(FormError):
            validate_payload(event)
        self.accepted(f.accept())
        self.assert_done(f)

    def test_accept_reads_claims_left_on_their_line_and_not_the_line_under_it(self):
        f = self.proof(claims=("one explicit claim",))
        msg = f.messages("READY-PROOF")[0]
        with self.assertRaises(FormError):
            read_wire_payload(f.rig.manifest.forms, replace(msg, body=msg.body + "\n\nanother claim"), EXTRA)
        f.accepted_claims = ("one explicit claim",)
        self.assertEqual(f.snapshot().tasks[TASK].proof.data["claims_left"], ("one explicit claim",))
        self.accepted(f.accept())
        self.assert_done(f)

    def test_accept_refuses_a_ready_proof_that_names_another_card_first(self):
        f = self.proof()
        f.proof_refs["c7"] = replace(f.proof_refs["c7"], event=EventRef(BOARD, "foreign-proof"))
        self.refused(f.accept(), "proof-receipt-missing")
        self.assert_no_promotion(f)

    def test_accept_takes_an_exact_proof_with_another_run_label_or_the_branch_in_another_case(self):
        f = self.proof()
        exact = f.proof_refs["c7"]
        f.proof_refs["c7"] = replace(exact, branch=exact.branch.upper())
        self.refused(f.accept(), "proof-receipt-missing")
        # A trusted migration adapter supplies the exact normalized receipt,
        # not a second case-insensitive branch parser in this command.
        f.proof_refs["c7"] = exact
        self.accepted(f.accept())
        self.assert_done(f)

    def test_accept_takes_a_claims_left_phrase_the_lane_brief_lists(self):
        f = self.proof(claims=("checked later by manager",))
        f.accepted_claims = ("checked later",)
        self.refused(f.accept(), "claims-unassigned")
        f.accepted_claims = ("checked later by manager",)
        self.accepted(f.accept())
        self.assert_done(f)

    def test_accept_refuses_while_a_review_stop_is_open(self):
        f = self.proof()
        fields = plain(f.snapshot().tasks[TASK].card.fields)
        fields.update(review_required=True, review_verdict="HOLD")
        f.update_card(fields=fields)
        self.refused(f.accept(), "review-open")
        self.assert_no_promotion(f)

    def test_accept_completes_a_pushed_but_not_closed_card_on_rerun(self):
        f = self.proof()
        f.fail_after.add("fixture/one")
        self.refused(f.accept())
        self.assertEqual(f.venue.heads["fixture/one"], "a"*40)
        self.assertEqual(f.messages("MERGED"), [])
        f.fail_after.clear()
        f.rig.restart()
        self.accepted(f.accept())
        self.assert_done(f)
        self.assertEqual(len(f.venue.applied), 1)

    def test_accept_refuses_a_released_holder_that_progress_still_names(self):
        f = self.proof()
        self.accepted(f.release(attempt="reserve-a1"))
        TaskEventStore(f.rig.root, "alpha").append_with_retry(
            [new_event("alpha", "A-1", "claim", HOLDER)])
        self.refused(f.accept(), "proof-missing")
        self.assert_no_promotion(f)

    def test_accept_rerun_posts_a_merged_reply_that_failed_after_the_record(self):
        f = self.proof()
        f.post_mode = "lost"
        self.refused(f.accept())
        self.assertEqual(len(f.rig.sent), 1)
        self.assertEqual(len(f.messages("MERGED")), 1)
        f.rig.restart()
        self.accepted(f.accept())
        self.assert_done(f)
        self.assertEqual(len(f.rig.sent), 1)
        self.assertEqual(len(f.venue.applied), 1)

    def test_a_directory_that_cannot_record_events_posts_nothing(self):
        for events, message in (("none", "not a git repository"),
                                ("checkout", "unavailable")):
            with self.subTest(events=events):
                f = self.fixture(events=events)
                if events == "checkout":
                    f.origin.rename(f.origin.with_name("gone.git"))
                native = list(f.rig.world.native)
                receipt = self.refused(f.claim(), message)
                self.assertEqual((receipt.posted, f.rig.sent, f.rig.world.native),
                                 ((), [], native))

    def test_a_confirmed_reservation_is_recorded_after_restart_without_a_second_post(self):
        f = self.fixture(events="checkout")
        hook = f.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'fixture rejects the event push' >&2\nexit 1\n")
        hook.chmod(0o755)
        failed = self.refused(f.claim(), "rerun this command with a new --request")
        self.assertIn("fixture rejects the event push", failed.render())
        self.assertEqual((len(f.rig.sent), len(f.messages("RESERVE"))), (1, 1))
        self.assertIsNone(TaskEventStore(f.rig.root, "alpha", remote="origin").remote_head())

        hook.unlink()
        f.rig.restart()
        f.workspace = load_workspace(f.rig.root)
        self.refused(f.claim(), "lost-ack")  # the journal still protects that request
        f.request = "recover"
        self.accepted(f.claim())
        self.accepted(f.claim())  # replaying the recovery records nothing more

        published = TaskEventStore(f.rig.root, "alpha", remote="origin")
        (claim,) = published.read(published.remote_head())
        self.assertEqual((claim.kind, claim.meta["holder"]), ("claim", HOLDER_KEY.ref))
        self.assertEqual((len(f.rig.sent), len(f.messages("RESERVE"))), (1, 1))
        self.assert_custody(f, HOLDER)

    def test_an_unverified_release_never_supersedes_a_confirmed_reservation(self):
        card_id = TASK.rsplit("/", 1)[1]
        f = self.fixture(events="checkout")
        hook = f.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        self.refused(f.claim(), "rerun this command with a new --request")
        attempt = self.assert_custody(f, HOLDER).attempt
        hook.unlink()
        ledger = TaskEventStore(f.rig.root, "alpha", remote="origin")
        ledger.append_with_retry([new_event("alpha", card_id, "release", "someone-else",
                                            meta={"attempt": attempt})])

        f.rig.restart()
        f.workspace = load_workspace(f.rig.root)
        f.request = "recover"
        self.accepted(f.claim())

        log = ledger.read(ledger.remote_head())
        self.assertEqual([(e.kind, e.actor) for e in log],
                         [("release", "someone-else"), ("claim", DISPATCHER.ref)])
        self.assertEqual(project_task_states(log)[card_id].claimer, HOLDER_KEY.ref)
        self.assertEqual((len(f.rig.sent), len(f.messages("RESERVE"))), (1, 1))

    def test_an_event_id_alone_never_counts_as_the_recorded_reservation(self):
        card_id = TASK.rsplit("/", 1)[1]
        for kind, actor in (("release", "someone-else"), ("claim", "someone-else"),
                            ("claim", DISPATCHER.ref)):
            with self.subTest(kind=kind, actor=actor):
                f = self.fixture(events="checkout")
                hook = f.origin / "hooks" / "pre-receive"
                hook.write_text("#!/bin/sh\nexit 1\n")
                hook.chmod(0o755)
                self.refused(f.claim(), "rerun this command with a new --request")
                attempt = self.assert_custody(f, HOLDER).attempt
                hook.unlink()
                ledger = TaskEventStore(f.rig.root, "alpha", remote="origin")
                ledger.append_with_retry([new_event(
                    "alpha", card_id, kind, actor, event_id=f"dispatch:reserved:{attempt}",
                    meta={"attempt": attempt, "holder": "someone-else"})])
                published = ledger.remote_head()

                f.rig.restart()
                f.workspace = load_workspace(f.rig.root)
                f.request = "recover"
                self.refused(f.claim(), "the board does not account for")

                self.assertEqual(ledger.remote_head(), published)
                self.assertEqual((len(f.rig.sent), len(f.messages("RESERVE"))), (1, 1))

    def test_a_release_recorded_late_never_clears_the_newer_holder(self):
        f = self.fixture()
        self.accepted(f.claim())
        first = self.assert_custody(f, HOLDER).attempt
        append = TaskEventStore.append

        def fail_release(store, events, *, expected):
            if any(e.kind == "release" for e in events):
                raise TaskEventError("fixture lost the release record")
            return append(store, events, expected=expected)

        with patch.object(TaskEventStore, "append", fail_release):
            self.refused(f.release(attempt=first), "fixture lost the release record")
        f.set_card(card(holder=WORKER2, binding="worker-2/g1"))
        self.accepted(f.claim(WORKER2, "second"))
        second = self.assert_custody(f, WORKER2).attempt
        self.accepted(f.release(HOLDER, first))  # replays the confirmed release
        self.assertEqual([(e.kind, e.meta["attempt"]) for e in f.task_events()],
                         [("claim", first), ("claim", second)])
        self.assert_custody(f, WORKER2)

    def test_a_write_on_the_card_during_the_record_refuses_it_and_others_do_not(self):
        card_id, other = TASK.rsplit("/", 1)[1], S.rsplit("/", 1)[1]
        forged = {"attempt": "forged", "holder": HOLDER_KEY.ref}
        for moved, meta, lands in ((other, None, True), (card_id, None, False),
                                   (card_id, forged, False)):
            with self.subTest(moved=moved, meta=meta):
                f = self.fixture()
                update, raced = TaskEventStore._update_local, []
                ledger = TaskEventStore(f.rig.root, "alpha")

                def lose_the_race(store, new, expected):
                    if not raced:
                        raced.append(True)
                        ledger.append_with_retry(
                            [new_event("alpha", moved, "claim", "someone-else", meta=meta)])
                    update(store, new, expected)

                with patch.object(TaskEventStore, "_update_local", lose_the_race):
                    receipt = f.claim()
                recorded = [(e.task_id, e.actor) for e in f.task_events()]
                if lands:
                    self.accepted(receipt)
                    self.assertEqual(recorded, [(moved, "someone-else"),
                                                (card_id, DISPATCHER.ref)])
                    continue
                self.refused(receipt, "landed since preflight")
                self.assertEqual(recorded, [(moved, "someone-else")])

                # A restarted recovery sees the same write and still cannot replace it.
                f.rig.restart()
                f.workspace = load_workspace(f.rig.root)
                f.request = "recover"
                ledger.append_with_retry([new_event("alpha", other, "claim", "bystander")])
                claimer = meta["holder"] if meta else "someone-else"
                self.refused(f.claim(), "claimed by " + claimer)
                self.assertEqual([(e.task_id, e.actor) for e in f.task_events()],
                                 [(card_id, "someone-else"), (other, "bystander")])
                self.assertEqual((len(f.rig.sent), len(f.messages("RESERVE"))), (1, 1))

                # Once the competing claim is released, the record lands without a post.
                ledger.append_with_retry(
                    [new_event("alpha", card_id, "release", "someone-else")])
                f.request = "resolved"
                self.accepted(f.claim())
                self.assertEqual([(e.task_id, e.kind, e.actor) for e in f.task_events()][-1],
                                 (card_id, "claim", DISPATCHER.ref))
                self.assertEqual((len(f.rig.sent), len(f.messages("RESERVE"))), (1, 1))

    def test_recorded_custody_the_board_does_not_hold_is_refused_before_posting(self):
        card_id = TASK.rsplit("/", 1)[1]
        for kind, fields, message in (
                ("hold", {"reason": "owner"}, "the card is held (owner)"),
                ("claim", {}, "claimed by someone-else"),
                ("claim", {"meta": {"attempt": "forged", "holder": HOLDER_KEY.ref}},
                 "claimed by " + HOLDER_KEY.ref),
                ("tick", {"meta": {"status": "[x] [MERGED](url)"}}, "recorded complete")):
            with self.subTest(kind=kind, fields=fields):
                f = self.fixture()
                TaskEventStore(f.rig.root, "alpha").append_with_retry(
                    [new_event("alpha", card_id, kind, "someone-else", **fields)])
                self.refused(f.claim(), message)
                self.assertEqual((f.rig.sent, f.messages("RESERVE")), ([], []))
                self.assertEqual(len(f.task_events()), 1)

    def test_a_release_over_a_competing_recorded_claim_posts_nothing(self):
        f = self.fixture()
        self.accepted(f.claim())
        attempt = self.assert_custody(f, HOLDER).attempt
        TaskEventStore(f.rig.root, "alpha").append_with_retry(
            [new_event("alpha", TASK.rsplit("/", 1)[1], "claim", "someone-else")])
        self.refused(f.release(HOLDER, attempt), "claimed by someone-else")
        self.assertEqual((len(f.rig.sent), len(f.messages("RELEASE"))), (1, 0))
        self.assertEqual([e.kind for e in f.task_events()], ["claim", "claim"])

    def test_confirmed_custody_moves_are_recorded_once_on_the_task_event_ref(self):
        f = self.proof()
        self.accepted(f.accept())
        merged = next(e for e in f.snapshot().events if e.kind == "merged")
        (tick,) = f.task_events()
        self.assertEqual((tick.kind, tick.commit, tick.meta["status"]),
                         ("tick", merged.data["head"], "[x] [MERGED](close-1)"))
        g = self.fixture()
        self.accepted(g.claim())
        attempt = self.assert_custody(g, HOLDER).attempt
        self.accepted(g.release(HOLDER, attempt))
        self.accepted(g.release(HOLDER, attempt))  # a replay records nothing new
        claim, release = g.task_events()
        self.assertEqual((claim.kind, claim.meta["holder"], release.kind),
                         ("claim", HOLDER_KEY.ref, "release"))

    def test_accept_with_a_ruling_keeps_long_claims_left_out_of_the_progress_cell(self):
        claims = (("Long residual claim " + "not yet reviewed; " * 60).strip(),)
        f = self.proof(claims=claims)
        decision = f.carried(claims)
        self.accepted(f.accept(decisions=[decision]))
        self.assert_done(f)
        proof = next(e for e in f.snapshot().events if e.kind == "proof")
        self.assertEqual(proof.data["claims_left"], claims)
        self.assertNotIn(claims[0], json.dumps(f.task_events()[-1].to_dict()))

    def test_accept_closes_a_two_repository_card_with_one_ready_proof_per_repository(self):
        f = self.proof(multi=True)
        second = f.proof_refs.pop("receipt-two")
        self.refused(f.accept(), "proof-receipt-missing")
        self.assert_no_promotion(f)
        f.proof_refs["receipt-two"] = second
        self.accepted(f.accept())
        self.assert_done(f)
        self.assertEqual(set(f.venue.heads.values()), {"a"*40, "d"*40})

    def test_accept_lands_each_repository_of_a_two_repository_card_on_its_own_forward_merge(self):
        f = self.proof(multi=True)
        one, two = f.forward(), f.forward("fixture/two")
        self.refused(f.accept(decisions=[one]), "forward-proof-unverified")
        self.assert_no_promotion(f)
        self.accepted(f.accept(decisions=[one, two]))
        self.assert_done(f)
        self.assertEqual(f.venue.heads, {"fixture/one": "c"*40, "fixture/two": "f"*40})

    def test_accept_says_when_this_session_cannot_push_the_plan_branch(self):
        f = self.proof()
        f.fail_preflight.add("fixture/one")
        self.refused(f.accept(), "ref preflight failed")
        self.assert_custody(f, HOLDER, "proof")
        self.assert_no_promotion(f)

    def test_accept_takes_a_ruling_that_replies_by_the_proof_comment_id(self):
        f = self.proof()
        decision = f.forward()
        proof = f.snapshot().tasks[TASK].proof
        native = "proof-comment:" + str(proof.evidence.native.comment)
        f.rulings[decision]["evidence_refs"] = [native]
        self.refused(f.accept(decisions=[decision]), "forward-proof-unverified")
        f.evidence.add(native)
        self.accepted(f.accept(decisions=[decision]))
        self.assert_done(f)

    def test_lane_without_a_dispatcher_line_keeps_the_manager_guards(self):
        f = self.fixture()
        manager = ActorKey("role:alpha/manager", "manager-a", 1)
        f.set_dispatcher(manager)
        f.actor = DISPATCHER
        self.refused(f.claim(), "actor-not-allowed")
        f.actor = ORCHESTRATOR
        self.refused(f.claim(HOLDER), "actor-not-allowed")
        f.actor = manager
        self.accepted(f.claim())
        self.assertEqual(self.assert_custody(f, HOLDER).reservation.actor, manager)

    def test_a_dispatcher_named_session_on_a_manager_line_is_not_a_manager(self):
        f = self.fixture()
        manager = ActorKey("role:alpha/manager", "dispatcher-named-manager", 1)
        f.set_dispatcher(manager)
        f.actor = DISPATCHER
        self.refused(f.claim(session=manager.session_ref), "actor-not-allowed")
        f.actor = manager
        self.accepted(f.claim(session=manager.session_ref))
        self.assertEqual(self.assert_custody(f, HOLDER).reservation.actor, manager)

    def test_two_overlapping_claims_give_one_winner_and_cite_the_board_reservation(self):
        f = self.fixture()
        self.accepted(f.claim())
        eid = self.assert_custody(f, HOLDER).attempt
        f.set_card(card(holder=WORKER2, binding="worker-2/g1"))
        lost = self.refused(f.claim(WORKER2, "second"), "custody-conflict")
        self.assertIn(eid, lost.render())
        self.accepted(f.claim(HOLDER))
        self.assertEqual(self.assert_custody(f, HOLDER).attempt, eid)
        self.assertEqual(len(f.messages("RESERVE")), 1)

    def test_a_released_holder_can_claim_the_card_again(self):
        f = self.fixture()
        self.accepted(f.claim())
        first = self.assert_custody(f, HOLDER).attempt
        self.accepted(f.release(attempt=first))
        self.accepted(f.claim(operation="new-attempt"))
        self.assertNotEqual(self.assert_custody(f, HOLDER).attempt, first)

    def test_two_holders_released_at_the_same_head_each_get_a_release(self):
        ContractFixtures.test_C02(self)

    def test_release_returns_a_held_card_to_ready_with_its_head_posted(self):
        f = self.fixture()
        self.accepted(f.claim())
        self.accepted(f.release())
        state = self.assert_custody(f, None, "released")
        self.assertEqual(state.readiness, "READY")
        event = next(e for e in f.snapshot().events if e.kind == "released")
        self.assertEqual(event.data["branches"], BRANCHES)

    def test_release_keeps_the_notes_written_after_the_holder(self):
        f = self.fixture()
        self.accepted(f.claim())
        f.notes = ("one exact note", "another; note")
        self.accepted(f.release())
        self.assertEqual(self.assert_custody(f, None, "released").notes, f.notes)

    def test_release_moves_notes_too_long_for_the_cell_onto_the_release_post(self):
        f = self.fixture()
        self.accepted(f.claim())
        f.notes = (("Lead ruling; " + "measured target accepted; " * 35).strip(),)
        self.assertGreater(len(f.notes[0]), 600)
        self.accepted(f.release())
        event = next(e for e in f.snapshot().events if e.kind == "released")
        self.assertEqual(event.data["notes"], f.notes)
        recorded = f.task_events()[-1]
        self.assertEqual((recorded.kind, recorded.reason), ("release", event.data["reason"]))
        self.assertNotIn(f.notes[0], json.dumps(recorded.to_dict()))
        self.assertIn(event.event_id, recorded.meta["note"])

    def test_claim_moves_notes_too_long_for_the_cell_onto_the_reservation_post(self):
        ContractFixtures.test_166_note_roundtrip_worker_and_chatless_and_no_note_bytes(self)

    def test_release_frees_a_card_held_only_by_its_board_reservation(self):
        f = self.fixture()
        self.accepted(f.claim())
        attempt = self.assert_custody(f, HOLDER).attempt
        self.refused(f.release(WORKER2, attempt), "stale-attempt")
        self.accepted(f.release(HOLDER, attempt))
        self.assertEqual([e.kind for e in f.task_events()], ["claim", "release"])
        self.assertIsNone(f.snapshot().tasks[TASK].holder)
        f.set_card(card(holder=WORKER2, binding="worker-2/g1"))
        self.accepted(f.claim(WORKER2, "after-release"))

    def test_release_of_a_reservation_only_stale_hold_unblocks_accept(self):
        f, attempt, ruling, original = self.adopted_earlier(stale=True)
        self.refused(f.accept(attempt=attempt), "holder-chain-unverified")
        self.accepted(f.accept(attempt=attempt, decisions=[ruling]))
        self.assert_done(f)
        self.assertTrue(any(e.ref == original for e in f.snapshot().events))
        self.assertEqual(len([e for e in f.snapshot().events if e.kind == "released"]), 2)

    def test_release_frees_a_reservation_whose_row_no_longer_exists(self):
        f = self.fixture()
        self.accepted(f.claim())
        attempt = self.assert_custody(f, HOLDER).attempt
        f.remove_card()
        self.accepted(f.release(attempt=attempt))
        state = self.assert_custody(f, None, "released")
        self.assertEqual(state.lifecycle, "removed")
        self.assertEqual([e.kind for e in f.task_events()], ["claim"])  # no guessed removed row

    def test_release_refuses_an_unlisted_session_a_closed_card_and_a_multiline_reason(self):
        f = self.fixture()
        f.history(closed=True)
        f.actor = HOLDER_KEY
        result = self.refused(f.release(attempt="reserve-a1", reason="a\nb"))
        codes = {g.code for g in result.findings}
        self.assertTrue({"actor-not-allowed", "task-closed", "release-reason"} <= codes, result.render())
        self.assertEqual(f.rig.sent, [])

    def test_accept_review_dependency_uses_verdict_not_merge(self):
        main = replace(card(), dependencies=(S,))
        review = card(S, review_required=True, review_verdict="HOLD", work="review")
        f = self.fixture(cards=[main, review])
        f.history()
        self.refused(f.accept(), "review-open")
        review = replace(review, fields={**plain(review.fields), "review_verdict": "ACCEPT"})
        f.rig.world.cards = (main, review)
        f.rig.world.observation = replace(f.rig.world.observation, cards=f.rig.world.cards)
        self.assertEqual(f.snapshot().tasks[S].lifecycle, "open")
        self.accepted(f.accept())
        self.assert_done(f)
