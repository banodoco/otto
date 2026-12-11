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
from threading import Barrier, Event
import unittest

from otto import boards
from otto.config import load_workspace
from otto.declarations import Invocation, RuleRegistry, RuleEntry, StateRead, ConfirmedResult
from otto.dispatch_admission import PostBinding, OperationIds, checked_post_spec
from otto.dispatch_capacity import (CapacityStore, CapacityRefusal, PromotionTarget,
    acceptance_event_id, chatless_event_id, release_event_id)
from otto.dispatch_commands import (CommandInputs, ProofReceipt, PromotionSelection,
    bind_command_rules, register_command_decisions, Session, claim_plan,
    checked_request, wire_event, repository_gate)
from otto.dispatch_decisions import (SUBJECTS, GATE_PREFIX, RunObservation,
    no_new_failures_subject, forward_subject, claims_digest)
from otto.dispatch_events import plain
from otto.dispatch_ports import (AuthorityGrant, DecisionAuthorityPort, PromotionPort,
    ProofPortAdapter, bind_capacity_store, read_wire_payload)
from otto.dispatch_state import read_dispatch
from otto.dispatch_types import EventRef, frozen
from otto.send import (Confirmation, Credentials, Destination, SendSpec,
    NotSent, safe_send, content_digest)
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
    raw = raw_manifest(multi=multi, **kwargs)
    raw["bindings"].update({key: "fixture." + key for key in
        ("command_store", "command_inputs", "projection", "promotion", "decision_authority")})
    repos = ("fixture/one", "fixture/two")
    for kind, prefix in GATE_PREFIX.items():
        raw["decision_kinds"].append({"id": kind, "source": SRC, "resolver": "dispatch." + kind,
            "allowed_gate_ids": [prefix + repo for repo in repos],
            "authority": "fixture.command-authority"})
    return raw


class Authority(FakeAuthority):
    """External role/event grant fixture, not a command success callback."""
    def authorize(self, inv, event, scope):
        binding = self.actors.get(event.actor)
        if binding is not None and scope in binding.scopes:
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


class Fixture:
    def __init__(self, test, *, cards=None, raw=None, multi=False):
        self.test = test
        self.raw = raw or raw_commands(multi=multi)
        self.rig = Rig(test, cards=cards or [card(repos=("fixture/one", "fixture/two") if multi else ("fixture/one",)),
                                           card(S, row_order=1)], raw=self.raw)
        self.rig.command_fixture = self
        self.rig.world.authority = Authority(self.rig.world.actors)
        self.actor = DISPATCHER
        self.post_mode = "confirmed"
        self.pending = []
        self.preparations = 0
        self.reader_calls = 0
        self.preview = None
        self.preview_barrier = None
        self.preview_wait = None
        self.progress = {}
        self.projections = []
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
        self.projection_unheld = False
        self.claim_responsibilities = {}
        self.closure = "close-1"
        self._write_workspace()
        test.addCleanup(lambda: FIXTURES.pop(str(self.rig.root), None))

    def _write_workspace(self):
        root = self.rig.root
        (root / "transitions").mkdir()
        for name in ("task-claim", "task-accept", "task-release"):
            (root / "transitions" / (name + ".toml")).write_text(
                (ROOT / "templates/dispatch" / (name + ".toml")).read_text(), encoding="utf-8")
        (root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "fixture"\nskill_namespace = "fixture-"\n'
            '[adapters]\nmodule = "reader.py"\n[transitions]\ndirectory = "transitions"\nrules = "rules"\n',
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

    def prepare_projection(self, inv, task, kind, event_id, text):
        value = (kind, event_id, text)
        def apply():
            self.progress[task] = value
            self.projections.append(value)
            return "projection " + task
        return Effect("fixture projection " + kind, "change",
                      lambda: self.progress.get(task) != value and
                      not (kind == "released" and self.projection_unheld and not text), apply)

    def ports_for(self, inv):
        registry = bind_capacity_store(RuleRegistry(), self.rig.store, name="fixture.capacity",
                                       context_for=lambda _: self.rig.context())
        observer = registry.readers["fixture.capacity"].func(inv)
        current = self.rig.world.make_ports()
        rules = {**current.rules, "fixture.command_store": lambda _: self.rig.store,
                 "fixture.command_inputs": self.inputs, "fixture.projection": lambda _: self.prepare_projection,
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
                        "--request", "fixture", *args), dry_run=dry_run)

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
        self.assertEqual(f.projections, [])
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
                self.assertIn(event.event_id, f.progress[TASK][2])
                self.assertNotIn(note, f.progress[TASK][2])
                self.assertIn(who, f.progress[TASK][2])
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
        self.assertEqual(f.projections, [])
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
