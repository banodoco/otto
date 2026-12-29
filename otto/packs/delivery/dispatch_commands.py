"""TD-3 consumer composition for DT's declared task commands.

The workspace supplies authenticated input records, ref/evidence observations
and registered effects. The only task reader is TD-7. The only custody writer
boundary is TD-2b; the command never opens its index or a second send store.
Each confirmed reservation, release and acceptance is then recorded on the
plan's task event ref (``refs/otto/tasks/<plan>``), never in ``tasks.md``.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from hashlib import sha256
import json
import re

from ...core.board_codec import parse_message
from ...declarations import RuleRegistry, RuleEntry, StateRead, DecisionEvidence, _canonical_role_word
from .dispatch_admission import (AdmissionContext, OperationIds, PostBinding,
    card_admission, checked_post_spec, commit_admission, evaluate_admission,
    reservation_note)
from .dispatch_capacity import (CapacityStore, CapacityRefusal, PromotionTarget,
    acceptance_event_id, chatless_event_id, release_event_id)
from .dispatch_decisions import (SUBJECTS, decision_rule, exact_run, forward_subject,
    match_decision, no_new_failures_subject, claims_digest)
from .dispatch_events import FormError, plain
from .dispatch_known_red import KnownRedObservation, known_red_decision
from .dispatch_ports import (DecisionAuthorityPort, PromotionPort, ProofPortAdapter,
    command_port, read_wire_payload, resolve_actor, resolve_sender)
from .dispatch_state import read_dispatch
from .dispatch_types import ActorKey, DispatchSnapshot, EventRef, CapacityReceipt, canonical_task, frozen
from ...task_events import (TaskEventError, TaskEventRefusedError, TaskEventStore, new_event,
                            project_task_states, workspace_remote)
from ...transitions import Effect, Gate, Decision
from ...send import SendSpec, Destination, content_digest

SOURCE = "dispatch command"
COMMANDS = {"task-claim", "task-accept", "task-release"}
#: The task event each confirmed custody move records.
_TASK_EVENTS = {"reserved": "claim", "released": "release", "merged": "tick"}
_BOARD_EVENTS = {task_kind: board_kind for board_kind, task_kind in _TASK_EVENTS.items()}


def require(test, code, detail):
    if not test:
        raise CapacityRefusal(code, detail)


def valid_token(value):
    return isinstance(value, str) and bool(value) and value == value.strip() and not any(c.isspace() for c in value)


def role(actor):
    if not isinstance(actor, ActorKey):
        return None
    return _canonical_role_word(actor.role_ref.rsplit("/", 1)[-1])


def role_pair(actor):
    return (role(actor), actor.ref) if isinstance(actor, ActorKey) else None


def gate(code, detail, owner="dispatcher", step="repair exact command inputs"):
    return Gate(code, str(detail).replace("\n", " "), SOURCE, role=owner, step=step)


def ruling_gate(code, detail, owner="orchestrator"):
    return Decision(code, detail, SOURCE, deciding_role=owner, step="record exact scoped evidence")


@dataclass(frozen=True)
class CommandInputs:
    """Trusted invocation-local binding; never parse permissions from argv.

    A workspace supplies the currently authenticated actor, slot observation
    and exact release/closure evidence. Projection is a separately registered
    effect. No field here is a proof-pass or permission-override switch.
    """
    actor: ActorKey
    admission: AdmissionContext | None = None
    board: str | None = None
    stop_receipt: str | None = None
    branches: tuple = ()
    notes: tuple = ()
    closure_ref: str | None = None
    accepted_claims: tuple = ()
    removed_dispatcher: ActorKey | None = None
    claim_responsibilities: Mapping = field(default_factory=dict)

    def __post_init__(self):
        if not isinstance(self.actor, ActorKey):
            raise ValueError("authenticated command actor required")
        for key in ("branches", "notes", "accepted_claims", "claim_responsibilities"):
            object.__setattr__(self, key, frozen(getattr(self, key)))


@dataclass(frozen=True)
class ProofReceipt:
    """Independently observed original proof and exact hosted-run identity.

    The workspace adapter verifies the receipt; this consumer checks all
    subject fields against the authoritative current and original events.
    """
    reference: str
    event: EventRef
    repository: str
    branch: str
    head: str
    base: str
    run: str
    run_attempt: int
    workflow: str
    run_head: str
    run_parents: tuple = ()
    source_equal: bool = False
    transfer: EventRef | None = None


@dataclass(frozen=True)
class PromotionSelection:
    """Read-only facts for one pre-existing selected ref, not a merge recipe."""
    target: PromotionTarget
    task_tip: str
    task_contains_proof: bool
    plan_ancestor: bool
    parents: tuple
    run: str
    run_attempt: int
    workflow: str
    run_head: str
    base_run: str | None = None
    base_attempt: int | None = None


@dataclass(frozen=True)
class Session:
    invocation: object
    snapshot: DispatchSnapshot
    ports: object
    inputs: CommandInputs
    store: CapacityStore

    @property
    def task(self):
        return canonical_task(self.invocation.arguments["task"])

    @property
    def args(self):
        return self.invocation.arguments

    @property
    def state(self):
        return self.snapshot.tasks.get(self.task)

    @property
    def project(self):
        return self.snapshot.scope.project_of(self.task)

    def fresh(self):
        ports = self.ports.fresh_for(self.invocation)
        snapshot = read_dispatch(self.invocation, ports)
        inputs = command_port(ports, self.invocation, "command_inputs", CommandInputs)
        store = command_port(ports, self.invocation, "command_store", CapacityStore)
        require(store.binding == self.store.binding and inputs.actor == self.inputs.actor,
                "custody-coverage-unknown", "command coordinator or authenticated actor changed")
        return Session(self.invocation, snapshot, ports, inputs, self.store)


@dataclass(frozen=True)
class Plan:
    findings: tuple = ()
    holder: ActorKey | None = None
    worker: object = None
    request: object = None
    targets: tuple = ()
    recovery: object = None
    replay: object = None


def actor_for(session, label):
    return resolve_actor(session.snapshot.actors, label, session.project) if session.project else None


def allowed_actors(session):
    state = session.state
    if state is None:
        return ()
    card = state.card
    if card is None:
        return tuple(a for a in (session.inputs.removed_dispatcher,
                    state.reservation.actor if state.reservation else None) if a is not None)
    if session.invocation.command == "task-accept":
        return tuple(a for a in (card.proof_decider, card.dispatcher) if a is not None)
    return tuple(a for a in (card.dispatcher, card.proof_decider) if a is not None)


def base_findings(session):
    findings = []
    actual = actor_for(session, session.args.get("session"))
    if actual != session.inputs.actor or actual is None or actual not in allowed_actors(session):
        findings.append(gate("actor-not-allowed", "authenticated actor is not the current scoped command actor"))
    if session.state is None:
        findings.append(gate("task-unresolved", "no authoritative task or retained reservation"))
    elif session.state.possible_writer:
        findings.append(gate("custody-coverage-unknown", "possible writer remains unresolved"))
    for f in session.snapshot.findings:
        if f.blocking and f.task == session.task:
            findings.append(gate(f.code, f.detail, f.owner, f.action))
    return findings


def by_binding(session, actor):
    matches = [a for a in session.snapshot.actors
               if a.key == actor and session.project in a.scopes]
    require(len(matches) == 1, "actor-unresolved", "no unique current scoped actor binding")
    return matches[0]


def board_binding(session, name):
    matches = [b for b in session.ports.read_boards(session.invocation)
               if b.logical_board == name and b.run == session.snapshot.identity.run and
               session.project in (b.scope, *b.allowed_descendants)]
    coverage = session.snapshot.coverage.get(name)
    require(len(matches) == 1 and coverage is not None and coverage.complete and
            not any(f.blocking and f.board == name and f.task in (None, session.task)
                    for f in session.snapshot.findings),
            "board-incomplete", "exact board scope/frontier unavailable")
    return matches[0]


def binding_for(session, board, holder, actor=None):
    return PostBinding(session.ports, board_binding(session, board),
                       by_binding(session, actor or session.inputs.actor), by_binding(session, holder))


def event_form(ports, payload):
    matches = []
    for name in sorted(ports.manifest.forms.board_types):
        try:
            ports.manifest.forms.validate(name, payload)
        except FormError:
            continue
        matches.append(name)
    require(len(matches) == 1, "event-form-mismatch", "no unique typed event form")
    return matches[0]


def checked_request(session, board, holder, payload, *, note="", reply=None, actor=None):
    binding = binding_for(session, board, holder, actor)
    effect, spec, body = checked_post_spec(binding, event_form(session.ports, payload),
                                           payload, reply_to=reply, note=note)
    return (binding, payload, effect, spec, body)


def wire_event(session, event_id, kind, holder, attempt, data, causes=()):
    return {"version": 1, "event_id": event_id, "kind": kind,
            "run": session.snapshot.identity.run, "actor": session.inputs.actor.ref,
            "subject": holder.ref, "task": session.task, "attempt": attempt,
            "causes": list(causes), "data": data}


def event_by_id(session, event_id, kind=None):
    matches = [e for e in session.snapshot.events if e.task == session.task and
               e.event_id == event_id and (kind is None or e.kind == kind)]
    require(len(matches) <= 1, "event-identity-conflict", "ambiguous exact event identity")
    return matches[0] if matches else None


def claim_plan(session):
    state, args = session.state, session.args
    findings = base_findings(session)
    holder = actor_for(session, args.get("holder"))
    if holder is None:
        findings.append(gate("holder-mismatch", "requested holder is not a current scoped actor"))
    if not valid_token(args.get("operation")):
        findings.append(gate("operation-identity", "claim requires exact operation identity"))
    if state is None or state.card is None:
        return Plan(tuple(findings + [gate("task-unresolved", "claim requires an existing open card")]))
    card = state.card
    if state.lifecycle != "open" or card.progress_closed:
        findings.append(gate("task-closed", "card is closed in records or on its authoritative board"))
    if card.location == "owner-computer" or card.fields.get("execution_location") == "owner-computer":
        findings.append(gate("execution-location", "owner-held work is not claimable"))
    actor = session.inputs.actor
    self_claim = (actor == holder == card.proof_decider and role(actor) == "orchestrator")
    chatless = (holder is not None and ((holder == card.proof_decider and role(holder) == "orchestrator")
                or (holder == card.dispatcher and role(holder) in {"dispatcher", "manager", "orchestrator"})))
    if actor != card.dispatcher and not self_claim:
        findings.append(gate("actor-not-allowed", "only the bound dispatcher or scoped orchestrator's own claim is allowed"))
    try:
        facts = card_admission(card, session.ports.manifest)
        if not facts.project_active:
            findings.append(gate("project-not-active", "project awaits activation"))
        board_binding(session, facts.board)
    except (ValueError, KeyError) as exc:
        findings.append(gate("card-binding-unresolved", str(exc)))
        return Plan(tuple(findings), holder)
    if facts.work == "review" and actor == card.dispatcher and not self_claim:
        findings.append(gate("actor-not-allowed", "review start belongs to the separately declared review command"))
    if holder is None or not valid_token(args.get("operation")):
        return Plan(tuple(findings), holder)
    operation = args["operation"]
    event_id = (chatless_event_id(session.snapshot.scope.workspace, session.task, operation)
                if chatless else OperationIds.for_operation(session.snapshot.scope.workspace,
                                      session.task, operation, "start").event_id)
    existing = event_by_id(session, event_id, "reserved")
    receipts = [r for obs in session.snapshot.capacity.values() for r in obs.receipts
                if r.task == session.task and r.operation_id == operation and r.expected_event_id == event_id]
    if len(receipts) > 1:
        findings.append(gate("operation-collision", "multiple matching allocation receipts"))
    replay = existing or (receipts[0] if len(receipts) == 1 else None)
    if existing is not None and (actor_for(session, existing.subject) != holder or existing.actor != actor):
        findings.append(gate("operation-collision", "existing claim has different actor or holder"))
    if not replay:
        if state.holder is not None or state.phase not in {"unheld", "released"}:
            prior = state.reservation
            detail = ("another attempt retains custody; reservation " + prior.event_id +
                      " on " + prior.ref.logical_board if prior is not None else
                      "another attempt retains custody")
            findings.append(gate("custody-conflict", detail))
        if state.readiness != "READY":
            findings.append(gate("task-not-ready", "shared readiness is " + state.readiness))
    if chatless:
        payload = wire_event(session, event_id, "reserved", holder, event_id,
             {"holder": holder.ref, "base": facts.bases[facts.repositories[0]],
              "repository": facts.repositories[0], "route": facts.route, "binding": None,
              "operation_id": event_id, "chatless_role": holder.role_ref})
        return Plan(tuple(findings), holder, request=(facts.board, payload), replay=replay)
    if not isinstance(session.inputs.admission, AdmissionContext):
        findings.append(gate("slot-unverified", "verified dispatcher slot unavailable"))
        return Plan(tuple(findings), holder, replay=replay)
    plan = evaluate_admission(session.snapshot, session.inputs.admission, session.snapshot.scope.owner(session.task))
    if not replay:
        try:
            choice = plan.choice(session.task)
            require(choice.kind == "start" and choice.holder == holder,
                    "holder-mismatch", "requested worker differs from selected admission")
        except CapacityRefusal as exc:
            reasons = plan.refusals.get(session.task, (exc.code,))
            findings.extend(gate(code, "shared admission refuses selected task") for code in reasons)
    return Plan(tuple(findings), holder, worker=plan, replay=replay)


def release_plan(session):
    state, args = session.state, session.args
    findings = base_findings(session)
    holder = actor_for(session, args.get("holder"))
    attempt, reason = args.get("attempt"), args.get("reason")
    if holder is None:
        findings.append(gate("holder-mismatch", "release holder is not a current scoped actor"))
    if not valid_token(attempt):
        findings.append(gate("stale-attempt", "release requires exact reservation attempt"))
    if not isinstance(reason, str) or not reason.strip() or reason != reason.strip() or "\n" in reason or "\r" in reason:
        findings.append(gate("release-reason", "release reason must be nonempty single-line text"))
    if state is None or not valid_token(attempt) or holder is None:
        return Plan(tuple(findings), holder)
    eid = release_event_id(session.snapshot.scope.workspace, session.snapshot.identity.run, session.task, attempt)
    replay = event_by_id(session, eid, "released")
    if replay:
        if (actor_for(session, replay.subject) != holder or replay.attempt != attempt or
            replay.data["reason"] != reason or replay.actor != session.inputs.actor):
            findings.append(gate("operation-collision", "release replay names another immutable request"))
        return Plan(tuple(findings), holder, replay=replay)
    if state.lifecycle == "done":
        findings.append(gate("task-closed", "closed task cannot be released"))
    if state.holder != holder or state.attempt != attempt or state.reservation is None:
        findings.append(gate("stale-attempt", "release must name exact current holder and reservation"))
    if args.get("transfer") and state.lifecycle != "open":
        findings.append(gate("task-unresolved", "removed row cannot transfer"))
    if not valid_token(session.inputs.stop_receipt):
        findings.append(gate("stop-evidence-missing", "verified stop or transfer evidence required"))
    if state.reservation is None:
        return Plan(tuple(findings), holder)
    try:
        branches = tuple(session.inputs.branches)
        repos = {b["repository"].lower() for b in branches}
        required = {state.reservation.data["repository"].lower()}
        if state.card is not None:
            required = set(card_admission(state.card, session.ports.manifest).repositories)
        require(len(branches) == len(repos) and repos == required,
                "repository-binding-unresolved", "release must name all exact repository heads or explicit none")
        # Prior release notes remain in the authoritative event stream.
        # Preserve the current holder's notes exactly, including repetitions.
        notes = tuple(session.inputs.notes)
        payload = wire_event(session, eid, "released", holder, attempt,
                  {"holder": holder.ref, "reason": reason, "branches": list(branches),
                   "notes": notes, "stop_receipt": session.inputs.stop_receipt},
                   [state.reservation.event_id])
        board = session.inputs.board or state.reservation.ref.logical_board
        event_form(session.ports, payload)
        board_binding(session, board)
        return Plan(tuple(findings), holder, request=(board, payload))
    except (ValueError, KeyError, TypeError) as exc:
        return Plan(tuple(findings + [gate("release-inputs", str(exc))]), holder)


def repository_gate(prefix, repository):
    return prefix + "/" + repository


def decision_for(session, kind, subject, authority, decisions=None):
    if authority is None:
        return False
    references = (session.args.get("decision", ()) or ()) if decisions is None else decisions
    result = match_decision(kind, subject, references,
              invocation=session.invocation, snapshot=session.snapshot,
              manifest=session.ports.manifest, authority=authority)
    return isinstance(result, DecisionEvidence) and result.found


def proof_receipt(session, port, row):
    reference = row.get("receipt", row["run"])
    receipt = port.proof(session.invocation, reference, session.snapshot)
    require(isinstance(receipt, ProofReceipt) and receipt.reference == reference,
            "proof-receipt-missing", "exact independent proof receipt unavailable")
    proof = next((e for e in session.snapshot.events if e.ref == receipt.event and
                  e.kind == "proof" and e.task == session.task), None)
    require(proof is not None, "proof-binding", "original proof event is not covered for this task")
    original = [r for r in proof.data["repositories"] if r["repository"].lower() == receipt.repository]
    require(len(original) == 1 and
            (original[0].get("receipt", original[0]["run"]), original[0]["branch"], original[0]["head"],
             original[0]["base"], original[0]["run"], original[0]["attempt"]) ==
            (receipt.reference, receipt.branch, receipt.head, receipt.base, receipt.run, receipt.run_attempt) and
            (row["repository"].lower(), row["branch"], row["head"], row["base"], row["run"], row["attempt"]) ==
            (receipt.repository, receipt.branch, receipt.head, receipt.base, receipt.run, receipt.run_attempt) and
            (not row.get("workflow") or row["workflow"] == receipt.workflow) and
            (not original[0].get("workflow") or original[0]["workflow"] == receipt.workflow),
            "proof-binding", "receipt does not bind this repository, proof and current referenced subject")
    reservation = next((e for e in session.snapshot.events if e.kind == "reserved" and
                        e.task == session.task and e.attempt == proof.attempt), None)
    require(reservation is not None, "proof-binding", "original reservation evidence unavailable")
    if reservation.data["repository"].lower() == receipt.repository:
        require(reservation.data["base"] == receipt.base,
                "proof-binding", "proof base differs from original reservation")
    if proof.attempt == session.state.attempt:
        facts = card_admission(session.state.card, session.ports.manifest)
        require(facts.bases.get(receipt.repository) == receipt.base,
                "proof-binding", "proof base differs from declared repository base")
    return receipt, proof


def holder_chain(session, receipt, proof, authority, decisions=None, holder=None):
    state = session.state
    current = state.holder if holder is None else holder
    attempt = state.attempt
    if attempt is None and state.reservation is not None:
        attempt = state.reservation.attempt
    if proof.attempt == attempt and proof.actor == current:
        return True
    release = next((e for e in session.snapshot.events if e.ref == receipt.transfer and
                  e.kind == "released" and e.task == session.task and e.attempt == proof.attempt), None)
    old = next((e for e in session.snapshot.events if e.kind == "reserved" and
                e.task == session.task and e.attempt == proof.attempt), None)
    if (release is None or old is None or old.ref not in release.causes or
        actor_for(session, release.subject) != proof.actor or
        release.evidence.created_at > state.reservation.evidence.created_at or
        not release.data.get("stop_receipt")):
        return False
    subject = {"task": session.task, "gate": repository_gate("proof-author", receipt.repository),
               "repository": receipt.repository, "attempt": attempt,
               "candidate_sha": receipt.head, "run": receipt.run, "run_attempt": receipt.run_attempt,
               "proof": receipt.reference, "old_attempt": proof.attempt, "new_attempt": attempt,
               "old_holder": proof.actor.ref, "new_holder": current.ref,
               "transfer": release.event_id}
    return decision_for(session, "holder-chain", subject, authority, decisions)


def accepted_red(session, run, selection, proof, authority):
    state = session.state
    gid = repository_gate("proof-result", run.repository)
    if selection.base_run and selection.base_attempt:
        try:
            base = proof.run(session.invocation, run.repository, selection.base_run, selection.base_attempt)
            if (base is not None and base.head == selection.target.expected_head and
                base.run == selection.base_run and base.attempt == selection.base_attempt):
                subject = no_new_failures_subject(session.task, gid, state.attempt, run, base)
                if decision_for(session, "no-new-failures", subject, authority):
                    return True
        except (ValueError, TypeError, AttributeError):
            pass
    declaration = session.ports.manifest.known_red
    kind = session.ports.manifest.decision_kinds.get("known-red")
    if declaration is None or kind is None or gid not in kind.allowed_gate_ids or not run.red:
        return False
    try:
        raw = session.ports.rules[declaration.record_binding](session.invocation)
        if not isinstance(raw, Mapping):
            return False
        for subject in ({"candidate_sha": run.head}, {"run": run.run, "attempt": run.attempt}):
            observation = KnownRedObservation(run.repository, run.check_id, run.failures,
                run.failure_signature, session.task, gid, run_completed=True, **subject)
            result = known_red_decision(None, {"entries": raw["entries"], "observation": observation,
                    "now": session.snapshot.identity.observed_at, "steward": declaration.steward,
                    "authorized_deciders": raw["authorized_deciders"]})
            if isinstance(result, DecisionEvidence) and result.found:
                return True
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    return False


def claims_accepted(session, claims, receipt, run, authority):
    if not claims or all(c in session.inputs.accepted_claims for c in claims):
        return True
    policy = session.inputs.claim_responsibilities.get(receipt.repository)
    if not isinstance(policy, Mapping) or set(policy) != {"claim_ids", "receiving_owner", "responsibility"}:
        return False
    owner = actor_for(session, policy["receiving_owner"])
    ids = policy["claim_ids"]
    if (owner is None or not policy["responsibility"] or
            not isinstance(ids, (tuple, list)) or len(ids) != len(claims) or
            not all(valid_token(i) for i in ids) or len(set(ids)) != len(ids)):
        return False
    return decision_for(session, "claims-carried",
        {"task": session.task, "gate": repository_gate("claims", receipt.repository),
         "repository": receipt.repository, "attempt": session.state.attempt,
         "candidate_sha": run.head if run else receipt.head, "run": run.run if run else receipt.run,
         "run_attempt": run.attempt if run else receipt.run_attempt,
         "claims_digest": claims_digest(claims), "claim_ids": list(policy["claim_ids"]),
         "receiving_owner": owner.ref, "responsibility": policy["responsibility"]}, authority)


def acceptance_recovery(session, guard):
    intents = guard.observe_acceptances(session.task, session.snapshot,
                                         invocation=session.invocation, ports=session.ports)
    found = [i for i in intents if i.record["attempt"] == session.args.get("attempt")]
    require(len(found) <= 1, "custody-conflict", "ambiguous acceptance operation")
    if not found:
        return None
    require("retirement" not in found[0].record, "custody-conflict", "acceptance was retired")
    return guard.recover_acceptance(session.task, session.snapshot, attempt=session.args["attempt"],
                                    invocation=session.invocation, ports=session.ports)


def accept_plan(session, recovery=None):
    findings = base_findings(session)
    state = session.state
    if state is None or state.card is None:
        return Plan(tuple(findings + [gate("task-unresolved", "accept requires exact task")]))
    if recovery is not None and state.lifecycle == "done":
        if recovery.holder.ref != recovery.intent.record["holder"] or recovery.sender.key != session.inputs.actor:
            findings.append(gate("actor-not-allowed", "recovery must use original authenticated sender"))
        return Plan(tuple(findings), recovery.holder, targets=recovery.promotions, recovery=recovery)
    if state.lifecycle != "open" or state.phase != "proof" or state.proof is None or state.holder is None:
        findings.append(gate("proof-missing", "no current held proof attempt"))
        return Plan(tuple(findings))
    if session.args.get("attempt") != state.attempt:
        findings.append(gate("stale-attempt", "accept must name exact current attempt"))
    if state.card.progress_closed:
        findings.append(gate("task-closed", "record already closes this card"))
    if state.card.gate_owner is not None:
        owner = role(state.card.gate_owner) or "owner"
        findings.append(ruling_gate("owner-permission" if owner == "owner" else "permission-unresolved",
            "current task retains an unsatisfied permission gate", owner))
    if state.card.location == "owner-computer" or state.card.fields.get("owner_held"):
        findings.append(ruling_gate("owner-permission", "owner-held resource requires its own recorded authorization", "owner"))
    for dep in state.card.dependencies:
        dependency = session.snapshot.tasks.get(dep)
        if dependency is None:
            findings.append(gate("dependency-unresolved", dep))
            continue
        fields = dependency.card.fields if dependency.card is not None else {}
        admission = fields.get("admission", {})
        review = fields.get("review_required") or fields.get("work") == "review" or (
            isinstance(admission, Mapping) and admission.get("work") == "review")
        if review:
            if fields.get("review_verdict") != "ACCEPT":
                findings.append(gate("review-open", dep + ": required verdict not accepted"))
        elif dependency.lifecycle != "done":
            findings.append(gate("dependency-open", dep + ": required task is not closed"))
    if state.card.fields.get("review_stop") or state.card.fields.get("review_verdict") in {"HOLD", "pending"}:
        findings.append(gate("review-open", "required review verdict has not cleared"))
    if state.card.fields.get("review_required") and state.card.fields.get("review_verdict") != "ACCEPT":
        findings.append(gate("review-open", "required review verdict unavailable"))
    try:
        proof = session.ports.read_proofs(session.invocation)
        require(isinstance(proof, ProofPortAdapter), "proof-port-unavailable", "registered exact proof adapter required")
        promotion = command_port(session.ports, session.invocation, "promotion", PromotionPort)
    except (ValueError, TypeError) as exc:
        return Plan(tuple(findings + [gate("proof-port-unavailable", str(exc))]), state.holder)
    try:
        authority = command_port(session.ports, session.invocation, "decision_authority", DecisionAuthorityPort)
    except ValueError:
        authority = None
    try:
        required = set(card_admission(state.card, session.ports.manifest).repositories)
    except ValueError as exc:
        required = set()
        findings.append(gate("repository-binding-unresolved", str(exc)))
    rows = state.proof.data["repositories"]
    if {r["repository"].lower() for r in rows} != required or len(rows) != len(required):
        findings.append(gate("proof-repositories", "one exact receipt is required for every declared repository"))
    targets = []
    original_targets = {t.repository: t for t in recovery.promotions} if recovery else {}
    for row in rows:
        repo = row["repository"].lower()
        receipt, original, selected, run = None, None, None, None
        try:
            receipt, original = proof_receipt(session, proof, row)
        except (ValueError, KeyError, TypeError) as exc:
            findings.append(gate("proof-receipt-missing", repo + ": " + str(exc), "holder", "supply original receipt"))
        try:
            selected = promotion.select(session.invocation, session.snapshot, row, original_targets.get(repo))
            require(isinstance(selected, PromotionSelection) and isinstance(selected.target, PromotionTarget)
                    and selected.target.repository == repo,
                    "plan-ref-missing", "no exact promotion target")
            require(recovery is None or selected.target == original_targets.get(repo),
                    "custody-conflict", "recovery changed selected target")
            require(selected.plan_ancestor is True and selected.task_contains_proof is True,
                    "plan-ref-behind", "selected head is not a non-forced forward descendant")
            targets.append(selected.target)
        except (ValueError, TypeError, KeyError) as exc:
            findings.append(gate("plan-ref-missing", repo + ": " + str(exc), "orchestrator", "select exact plan and proof head"))
            selected = None
        # The run and residual claims checks do not depend on promotion
        # selection being available. Keep all independent refusal findings.
        try:
            run_id, attempt = ((selected.run, selected.run_attempt) if selected else
                               (row["run"], row["attempt"]))
            run = proof.run(session.invocation, repo, run_id, attempt)
            head = selected.run_head if selected else (receipt.run_head if receipt else row["head"])
            workflow = selected.workflow if selected else (receipt.workflow if receipt else row.get("workflow"))
            require(exact_run(run, repo, head, run_id, attempt, workflow),
                    "proof-run-missing", "completed exact run or workflow unavailable")
        except (ValueError, KeyError, TypeError) as exc:
            findings.append(gate("proof-run-missing", repo + ": " + str(exc), "holder", "supply exact completed run"))
            findings.append(gate("run-conclusion", repo + ": not evaluable (proof-run-missing)"))
            run = None
        if receipt is not None:
            if not holder_chain(session, receipt, original, authority):
                findings.append(ruling_gate("holder-chain-unverified", repo + ": earlier proof needs explicit verified transfer"))
            if not claims_accepted(session, state.proof.data["claims_left"], receipt, run, authority):
                findings.append(ruling_gate("claims-unassigned", repo + ": residual claims need exact receiving owner and ruling"))
        elif state.proof.data["claims_left"]:
            findings.append(ruling_gate("claims-unassigned", repo + ": residual claims lack a verified subject"))
        if receipt is not None and selected is not None and run is not None:
            if selected.target.head == receipt.head:
                alternate = (receipt.run_head != receipt.head)
                if (selected.task_tip != receipt.head or selected.run_head != receipt.run_head or
                    (selected.run, selected.run_attempt, selected.workflow) !=
                    (receipt.run, receipt.run_attempt, receipt.workflow) or
                    run.conclusion != row["conclusion"] or
                    (alternate and not (receipt.source_equal is True and
                                       tuple(receipt.run_parents) == (receipt.head,)))):
                    findings.append(gate("proof-binding", repo + ": exact task tip and proof-only child do not match"))
            else:
                subject = forward_subject(session.task, repository_gate("proof-binding", repo),
                    state.attempt, repo, run, selected.target.expected_head, receipt.head,
                    selected.parents, receipt.reference)
                if run.head != selected.target.head or not decision_for(session, "forward-proof", subject, authority):
                    findings.append(ruling_gate("forward-proof-unverified", repo + ": exact forward proof ruling required"))
        if run is not None and not run.green:
            if selected is None or not accepted_red(session, run, selected, proof, authority):
                findings.append(ruling_gate("proof-result", repo + ": red or non-successful run lacks a named exact ruling"))
    if not valid_token(session.inputs.closure_ref):
        findings.append(gate("closure-unverified", "registered closure receipt reference required"))
    if findings:
        return Plan(tuple(findings), state.holder)
    if recovery is not None:
        if recovery.sender.key != session.inputs.actor:
            return Plan((gate("actor-not-allowed", "recovery sender changed"),), state.holder)
        return Plan((), state.holder, targets=tuple(targets), recovery=recovery)
    primary = state.reservation.data["repository"].lower()
    event_id = acceptance_event_id(session.snapshot.scope.workspace, session.snapshot.identity.run,
                                  session.task, state.attempt)
    payload = wire_event(session, event_id, "merged", state.holder, state.attempt,
              {"head": next(t.head for t in targets if t.repository == primary),
               "verified_closure_receipt": session.inputs.closure_ref,
               "repositories": [{"repository": t.repository, "branch": t.branch, "head": t.head}
                                for t in sorted(targets, key=lambda x: x.repository)]},
              [state.reservation.event_id, state.proof.event_id])
    board = session.inputs.board or state.proof.ref.logical_board
    return Plan((), state.holder, request=(board, payload), targets=tuple(targets))


def session_plan(session):
    if session.invocation.command == "task-claim":
        return claim_plan(session)
    if session.invocation.command == "task-release":
        return release_plan(session)
    try:
        with session.store.guard(session.task) as guard:
            recovery = acceptance_recovery(session, guard)
    except (ValueError, TypeError) as exc:
        independent = accept_plan(session)
        return replace(independent, findings=(*independent.findings,
                                               gate("custody-coverage-unknown", str(exc))))
    return accept_plan(session, recovery)


def check_plan(plan):
    require(not plan.findings, "command-refused",
            "; ".join(f.code + ": " + f.message for f in plan.findings))


def preflight(effect):
    require(isinstance(effect, Effect), "effect-unavailable", "registered effect unavailable")
    needed = effect.needed()
    require(type(needed) is bool, "effect-unavailable", "effect has no valid read-only preflight")
    return needed


def observed_request(session, event):
    """Reuse the original verified board bytes; never generate a second POST."""
    require(event.evidence.provenance == "verified_original" and
            sha256(event.evidence.body.encode("utf-8")).hexdigest() == event.evidence.digest,
            "custody-coverage-unknown", "original event bytes not verified")
    msg = parse_message(event.evidence.body, extra_types=session.ports.extra_types)
    payload = read_wire_payload(session.ports.manifest.forms, msg, session.ports.extra_types)
    board = board_binding(session, event.ref.logical_board)
    sender = resolve_sender(session.snapshot.actors, msg, event.evidence.provider_author,
                            payload["actor"], session.project)
    require(sender is not None and sender.key == session.inputs.actor,
            "actor-not-allowed", "reconciliation requires the exact original sender")
    spec = SendSpec("message_id: " + event.event_id, board.repository.lower(),
                    "message_id: " + event.event_id,
                    Destination("github", f"/repos/{board.repository.lower()}/issues/{board.root_issue}/comments",
                                sender.provider_author.lower(), sender.provider_author.lower()),
                    content_digest(json.dumps({"body": event.evidence.body}, sort_keys=True,
                        separators=(",", ":"), ensure_ascii=True).encode("ascii")),
                    "message_id: " + event.event_id)
    effect = session.ports.prepare_board_post(board, msg, sender)
    return effect, spec


def reconcile_post(session, effect, spec):
    row = session.store.safe_send.read(spec.operation_id)
    require(row is not None and row.spec == spec and row.state in {"attempted", "confirmed"},
            "custody-conflict", "no exact attempted or confirmed original send to reconcile")
    preflight(effect)
    effect.apply()
    row = session.store.safe_send.read(spec.operation_id)
    require(row is not None and row.spec == spec and row.state == "confirmed",
            "custody-conflict", "original send outcome remains unknown")


def visible_event(session, eid, kind):
    current = session.fresh()
    event = event_by_id(current, eid, kind)
    require(event is not None, "custody-conflict", "await exact authoritative event; never resend")
    return current, event


def worker_request(session, holder, receipt):
    facts = card_admission(session.state.card, session.ports.manifest)
    require(receipt.route == facts.route and receipt.worker_binding == facts.worker_binding and
            receipt.expected_board == facts.board, "operation-collision", "original admission binding changed")
    payload = wire_event(session, receipt.expected_event_id, "reserved", holder,
              receipt.expected_event_id, {"holder": holder.ref,
              "base": facts.bases[facts.repositories[0]], "repository": facts.repositories[0],
              "route": facts.route, "binding": facts.worker_binding, "operation_id": receipt.operation_id,
              "admission_ticket": receipt.admission_ticket})
    return checked_request(session, facts.board, holder, payload, note=reservation_note(session.state.card))


def finish_worker_claim(session, plan, receipt):
    with session.store.guard(session.task) as guard:
        current = session.fresh()
        event = event_by_id(current, receipt.expected_event_id, "reserved")
        if event is not None:
            effect, spec = observed_request(current, event)
        else:
            _, _, effect, spec, _ = worker_request(current, plan.holder, receipt)
        reconcile_post(current, effect, spec)
        current, event = visible_event(current, receipt.expected_event_id, "reserved")
        observation = current.snapshot.capacity.get(receipt.pool)
        require(observation is not None, "custody-coverage-unknown", "allocation store is not covered")
        exact = [r for r in observation.receipts if r.operation_id == receipt.operation_id]
        require(len(exact) == 1, "custody-coverage-unknown", "original allocation receipt is unavailable")
        current.store.reconcile(guard, exact[0], current.snapshot)
        return event


def claim_effects(session, plan):
    args = session.args
    note = reservation_note(session.state.card)
    if plan.worker is not None:
        ids = OperationIds.for_operation(session.snapshot.scope.workspace, session.task, args["operation"], "start")
        eid = ids.event_id
        if plan.replay is not None and hasattr(plan.replay, "evidence"):
            preview, _ = observed_request(session, plan.replay)
        else:
            rows = [r for o in session.snapshot.capacity.values() for r in o.receipts
                    if r.task == session.task and r.operation_id == args["operation"] and r.expected_event_id == eid]
            if rows:
                require(len(rows) == 1, "operation-collision", "ambiguous prior allocation")
                receipt = rows[0]
            else:
                choice = plan.worker.choice(session.task)
                receipt = CapacityReceipt(args["operation"], ids.allocation_id, session.task,
                    choice.pool, choice.lane, choice.route, choice.worker_binding,
                    ids.admission_ticket, ids.event_id, "unknown", ids.event_id,
                    expected_board=choice.board)
            _, _, preview, _, _ = worker_request(session, plan.holder, receipt)
        def apply():
            current = session.fresh()
            fresh_plan = claim_plan(current)
            check_plan(fresh_plan)
            if fresh_plan.replay is not None:
                rows = [r for o in current.snapshot.capacity.values() for r in o.receipts
                        if r.task == current.task and r.operation_id == args["operation"] and r.expected_event_id == eid]
                require(len(rows) == 1, "custody-coverage-unknown", "exact existing allocation unavailable")
                finish_worker_claim(current, fresh_plan, rows[0])
                return None
            require_recordable(current, "reserved", eid, fresh_plan.holder)
            # Preserve the initial proposal: commit_admission performs its
            # own exact fresh-plan comparison under TaskRef then pool lock.
            # Keep the invocation-local ports that produced the exact
            # guarded fresh snapshot, not another clock/board read.
            fresh_session = None
            def refresh():
                nonlocal fresh_session
                fresh_session = current.fresh()
                check_plan(claim_plan(fresh_session))
                return fresh_session.snapshot, fresh_session.inputs.admission
            def post_for(snapshot, choice):
                require(fresh_session is not None and fresh_session.snapshot is snapshot,
                        "stale-admission-plan", "post must use guarded fresh bindings")
                return binding_for(fresh_session, choice.board, choice.holder)
            result = commit_admission(plan.worker, args["operation"], current.store, task=current.task,
                                      ids=ids, refresh=refresh, post_for=post_for)
            require(result.receipt.outcome != "refused", "admission-refused", result.detail)
            event = finish_worker_claim(current, fresh_plan, result.receipt)
            return "reservation " + event.event_id if not result.replay else None
        effect = Effect("guarded worker reservation", "post", lambda: preflight(preview) or True, apply)
    else:
        board, payload = plan.request
        eid = payload["event_id"]
        initial = checked_request(session, board, plan.holder, payload, note=note)
        preview = (observed_request(session, plan.replay)[0]
                   if plan.replay is not None and hasattr(plan.replay, "evidence") else initial[2])
        def apply():
            with session.store.guard(session.task) as guard:
                current = session.fresh()
                fresh_plan = claim_plan(current)
                check_plan(fresh_plan)
                binding, event_payload, prepared, spec, body = checked_request(current,
                    fresh_plan.request[0], fresh_plan.holder, fresh_plan.request[1],
                    note=reservation_note(current.state.card))
                if fresh_plan.replay is not None and hasattr(fresh_plan.replay, "evidence"):
                    prepared, spec = observed_request(current, fresh_plan.replay)
                    reconcile_post(current, prepared, spec)
                    return None
                require(spec == initial[3] and body == initial[4],
                        "stale-admission-plan", "claim request changed after preflight")
                preflight(prepared)
                require_recordable(current, "reserved", eid, fresh_plan.holder)
                first = guard.register_chatless(current.task, current.snapshot, (),
                    event_payload, spec, body=body, board=binding.board, sender=binding.sender)
                if first:
                    prepared.apply()
                else:
                    reconcile_post(current, prepared, spec)
                fresh, event = visible_event(current, eid, "reserved")
                receipts = guard.observe_chatless(current.task, fresh.snapshot)
                require(any(i.operation_id == spec.operation_id and i.resolved for i in receipts),
                        "custody-conflict", "chatless reservation remains unresolved")
                return "reservation " + event.event_id if first else None
        effect = Effect("guarded chatless reservation", "post", lambda: preflight(preview), apply)
    return (effect, *task_event_effects(session, "reserved", eid, note, holder=plan.holder))


def task_event_store(session):
    """``(store, task id)`` for the card a custody move records, or ``None``."""
    if session.state is None or session.state.card is None:
        return None
    project, task_id = session.task.removeprefix("task:").split("/")
    remote = workspace_remote(session.invocation.workspace)
    return TaskEventStore(session.invocation.root, project, remote=remote), task_id


def board_move(session, record):
    """The authenticated board event a task event record mirrors, or ``None``."""
    kind, meta = _BOARD_EVENTS.get(record.kind), record.meta or {}
    for event in session.snapshot.events:
        if (event.task == session.task and event.kind == kind
                and event.attempt == meta.get("attempt") and record.actor == event.actor.ref
                and record.event_id == f"dispatch:{kind}:{event.event_id}"):
            if kind != "reserved":
                return event
            holder = actor_for(session, event.subject)
            if holder is not None and meta.get("holder") == holder.ref:
                return event
    return None


def custody_conflict(session, card_events, kind, attempt, holder, *, posting):
    """Why the card's recorded custody cannot take a board move, or ``None``.

    ``card_events`` are the card's records without the move's own. The ref may
    trail the board but never contradict it: a standing claim is the move's
    predecessor only when authenticated board history accounts for it (this
    attempt, or one since released or merged), or it is ``holder``'s own claim
    naming no attempt. Anything else is a competing writer's and is never
    replaced. ``posting`` says the move is not on the board yet, so a held card
    refuses a reservation or a closure.
    """
    state = next(iter(project_task_states(card_events).values()), None)
    if state is None:
        return None
    if posting and state.held and kind != "released":
        return "the card is held" + (f" ({state.hold_reason})" if state.hold_reason else "")
    if kind == "reserved" and state.done:
        return "the card is recorded complete"
    claim = None
    for event in card_events:
        if event.kind in {"claim", "release"}:
            claim = event if event.kind == "claim" else None
    if claim is None:
        return None
    meta = claim.meta or {}
    claimer = meta.get("holder") or claim.actor
    move = board_move(session, claim)
    if move is not None:
        if move.attempt == attempt or any(
                e.task == session.task and e.attempt == move.attempt
                and e.kind in {"released", "merged"} for e in session.snapshot.events):
            return None
    elif (meta.get("attempt") is None and holder is not None
            and (claimer == holder.ref or actor_for(session, claimer) == holder)):
        return None
    return f"the card is claimed by {claimer} and the board does not account for it"


def require_recordable(session, kind, eid, holder):
    """Refuse, before an irreversible effect, a custody move the ref could not record.

    A move the board does not hold yet is also refused over recorded custody it
    does not follow (:func:`custody_conflict`), before anything is posted.
    """
    ledger = task_event_store(session)
    if ledger is None:
        return
    store, task_id = ledger
    store.preflight()
    if event_by_id(session, eid, kind) is not None:
        return
    tip = store.tip()
    events = [e for e in (store.read(tip) if tip else [])
              if e.task_id == task_id and e.event_id != f"dispatch:{kind}:{eid}"]
    attempt = eid if kind == "reserved" else session.args["attempt"]
    if reason := custody_conflict(session, events, kind, attempt, holder, posting=True):
        raise TaskEventRefusedError(f"{store.ref}: {task_id}: {reason}; nothing was posted")


def task_event_effects(session, kind, eid, note="", holder=None):
    """Record one confirmed custody move on the plan's task event ref.

    Composing the effect preflights the ref and the card's recorded custody, so
    a move that could not be recorded refuses before anything is posted. A move
    that was confirmed and could not be recorded is recovered by the same command
    under a new ``--request``: it verifies the original board evidence, posts
    nothing and appends the one missing event, unless the card meanwhile records
    custody the board does not account for.
    """
    ledger = task_event_store(session)
    if ledger is None:
        return ()
    store, task_id = ledger
    require_recordable(session, kind, eid, holder)
    event_id = f"dispatch:{kind}:{eid}"
    text = ("notes before claim on reservation " + eid + "; holder: " + holder.ref
            if kind == "reserved" and note else "")
    if kind == "released" and note:
        text = "notes on release " + eid
    def recorded():
        tip = store.tip()
        return store.read(tip) if tip else []
    observed = frozenset(e.event_id for e in recorded())
    def move_record(event):
        """The one task event that mirrors the authenticated board ``event``."""
        meta = {"attempt": event.attempt}
        commit = reason = None
        if kind == "reserved":
            meta["holder"] = holder.ref
        elif kind == "released":
            reason = event.data["reason"]
        else:
            commit = event.data["head"]
            meta["status"] = f"[x] [MERGED]({event.data['verified_closure_receipt']})"
        if text:
            meta["note"] = text
        return new_event(store.plan, task_id, _TASK_EVENTS[kind], event.actor.ref, commit=commit,
                         reason=reason, meta=meta, event_id=event_id,
                         ts=event.evidence.created_at.isoformat())
    def custody(record):
        # The note points at a card field that may change after the move.
        meta = {key: value for key, value in (record.meta or {}).items() if key != "note"}
        return replace(record, ts="", meta=meta)
    def needed():
        existing = next((e for e in recorded() if e.event_id == event_id), None)
        if existing is None:
            return True
        # An id proves nothing: only the record this board move writes counts.
        event = event_by_id(session.fresh(), eid, kind)
        if event is None or custody(existing) != custody(move_record(event)):
            raise TaskEventRefusedError(
                f"{store.ref}: {event_id} already records a {existing.kind} of "
                f"{existing.task_id} by {existing.actor} that the board does not account for; "
                "inspect before recording")
        return False
    def current_move(events):
        """Whether the board, re-read for this attempt, still holds this move."""
        current, event = visible_event(session, eid, kind)
        state = current.state
        if state is None or state.card is None:
            return False
        if kind == "reserved":
            # Only the authenticated board supersedes a reservation; a release
            # that exists on the ref alone does not.
            if state.attempt != event.attempt:
                return False
        elif kind == "released" and (state.holder is not None or state.lifecycle == "done"
                or state.reservation is None or state.reservation.attempt != event.attempt):
            return False
        elif kind == "merged" and state.lifecycle != "done":
            return False
        card_events = [e for e in events if e.task_id == task_id and e.event_id != event_id]
        # A write the board does not account for is not covered by the board read.
        foreign = [e for e in card_events if e.event_id not in observed
                   and e.kind in {"claim", "release", "tick", "untick"}
                   and board_move(current, e) is None]
        if foreign:
            raise TaskEventRefusedError(
                f"{store.ref}: {foreign[-1].kind} of {task_id} by {foreign[-1].actor} landed "
                "since preflight; inspect before recording")
        if reason := custody_conflict(current, card_events, kind, event.attempt,
                                      actor_for(current, event.subject), posting=False):
            raise TaskEventRefusedError(f"{store.ref}: {task_id}: {reason}; "
                                        "inspect before recording")
        return True
    def apply():
        with session.store.guard(session.task):
            _, event = visible_event(session, eid, kind)
            record = move_record(event)
            try:
                written = store.append_with_retry([record], check=current_move)
            except TaskEventError as exc:
                raise TaskEventError(
                    f"{exc}; the board already holds {eid}: rerun this command with a new "
                    "--request to record it, which posts nothing again") from exc
            return None if written is None else store.ref
    return (Effect(f"record {_TASK_EVENTS[kind]} on {store.ref}", "change", needed, apply),)


def release_effects(session, plan):
    args = session.args
    if plan.replay is not None:
        effect, spec = observed_request(session, plan.replay)
        def reconcile():
            with session.store.guard(session.task) as guard:
                current = session.fresh()
                fresh = release_plan(current)
                check_plan(fresh)
                guard.observe_releases(current.task, current.snapshot)
                reconcile_post(current, effect, spec)
                return None
        return (Effect("reconcile original release", "post", lambda: preflight(effect), reconcile),
                *task_event_effects(session, "released", plan.replay.event_id,
                                    note=bool(plan.replay.data["notes"]), holder=plan.holder))
    board, payload = plan.request
    eid = payload["event_id"]
    initial = checked_request(session, board, plan.holder, payload, reply=payload["causes"][0])
    def apply():
        with session.store.guard(session.task) as guard:
            current = session.fresh()
            fresh_plan = release_plan(current)
            check_plan(fresh_plan)
            if fresh_plan.replay:
                e, s = observed_request(current, fresh_plan.replay)
                reconcile_post(current, e, s)
                return None
            binding, p, e, spec, body = checked_request(current, fresh_plan.request[0],
                    fresh_plan.holder, fresh_plan.request[1], reply=payload["causes"][0])
            require(spec == initial[3], "operation-collision", "prepared release request changed")
            preflight(e)
            require_recordable(current, "released", eid, fresh_plan.holder)
            intents = guard.observe_releases(current.task, current.snapshot)
            old = next((i for i in intents if i.operation_id == spec.operation_id), None)
            if old is not None and old.receipt.state in {"attempted", "confirmed"}:
                reconcile_post(current, e, spec)
            else:
                if args.get("retirement-decision"):
                    guard.retire_acceptance(current.task, current.snapshot, (),
                        holder=fresh_plan.holder, attempt=args["attempt"], dispatcher=current.inputs.actor,
                        decision_ref=args["retirement-decision"], invocation=current.invocation, ports=current.ports)
                    current = current.fresh()
                verify = guard.verify_transfer if args.get("transfer") else guard.verify_release
                verify(current.task, current.snapshot, (), holder=fresh_plan.holder, attempt=args["attempt"],
                    payload=p, spec=spec, body=body, board=binding.board, sender=binding.sender,
                    invocation=current.invocation, ports=current.ports)
                e.apply()
            fresh, event = visible_event(current, eid, "released")
            require(any(i.operation_id == spec.operation_id and i.resolved for i in
                        guard.observe_releases(current.task, fresh.snapshot)),
                    "custody-conflict", "release result not confirmed")
            return "release " + event.event_id if old is None else None
    return (Effect("guarded release", "post", lambda: preflight(initial[2]), apply),
            *task_event_effects(session, "released", eid, note=bool(payload["data"]["notes"]),
                                holder=plan.holder))


def acceptance_request(session, plan):
    if plan.recovery is not None:
        r = plan.recovery
        return (r.board, r.sender, r.payload, session.ports.prepare_board_post(r.board, r.message, r.sender),
                r.spec, r.body)
    board, payload = plan.request
    binding, p, effect, spec, body = checked_request(session, board, plan.holder, payload,
                                                     reply=payload["causes"][0])
    return binding.board, binding.sender, p, effect, spec, body


def acceptance_effects(session, plan):
    original = acceptance_request(session, plan)
    eid = original[2]["event_id"]
    def prepare(current, targets):
        venue = command_port(current.ports, current.invocation, "promotion", PromotionPort)
        effects = {t.repository: venue.prepare(current.invocation, t, eid) for t in targets}
        return venue, effects
    _, initial = prepare(session, plan.targets) if session.state.lifecycle != "done" else (None, {})
    def advance(repository=None, close=False):
        with session.store.guard(session.task) as guard:
            current = session.fresh()
            recovered = acceptance_recovery(current, guard)
            selected = accept_plan(current, recovered)
            check_plan(selected)
            board, sender, payload, post, spec, body = acceptance_request(current, selected)
            require(spec == original[4] and body == original[5] and
                    set(selected.targets) == set(plan.targets), "operation-collision",
                    "fresh acceptance differs from exact original plan")
            if recovered is not None and recovered.intent.record["closing"]:
                require(close or repository in recovered.intent.record["confirmed"],
                        "custody-conflict", "closing acceptance has no new ref permission")
                if not close:
                    return None
                row = recovered.intent.receipt
                require(row is not None, "custody-conflict", "closure was authorized but original send outcome unavailable")
                if row.state in {"attempted", "confirmed"}:
                    reconcile_post(current, post, spec)
                    fresh, _ = visible_event(current, eid, "merged")
                    require(any(i.operation_id == spec.operation_id and i.resolved for i in
                        guard.observe_acceptances(current.task, fresh.snapshot,
                            invocation=fresh.invocation, ports=fresh.ports)),
                        "custody-conflict", "original closure not confirmed")
                    return None
            venue, effects = prepare(current, selected.targets)
            # All effects (including closure transport) preflight before
            # granting any first-effect capability. Preflight itself is read-only.
            for effect in effects.values():
                preflight(effect)
            preflight(post)
            require_recordable(current, "merged", eid, current.state.holder)
            kw = dict(holder=selected.holder, attempt=current.args["attempt"], payload=payload,
                      spec=spec, body=body, board=board, sender=sender, invocation=current.invocation,
                      ports=current.ports, promotions=selected.targets, readback=venue.readback)
            intent = guard.verify_acceptance(current.task, current.snapshot, (),
                                               promote=repository, close=close, **kw)
            if repository is not None:
                if intent.promotion_to_apply is None:
                    return None
                require(intent.promotion_to_apply.repository == repository,
                        "custody-conflict", "guard returned a different promotion")
                result = effects[repository].apply()
                # Persist the exact confirmed readback; unknown outcome
                # refuses rather than allowing a subsequent promotion/post.
                guard.verify_acceptance(current.task, current.snapshot, (), **kw)
                return result
            require(intent.closure_to_post, "custody-conflict", "closure not authorized")
            result = post.apply()
            fresh, _ = visible_event(current, eid, "merged")
            require(any(i.operation_id == spec.operation_id and i.resolved for i in
                    guard.observe_acceptances(current.task, fresh.snapshot,
                        invocation=fresh.invocation, ports=fresh.ports)),
                    "custody-conflict", "closure not confirmed")
            return result
    promotions = tuple(Effect("promote " + repo, "change",
                      lambda r=repo: (preflight(initial[r]) or True),
                      lambda r=repo: advance(repository=r)) for repo in sorted(initial))
    return (*promotions, Effect("guarded MERGED", "post",
                              lambda: preflight(original[3]) or True, lambda: advance(close=True)),
            *task_event_effects(session, "merged", eid, holder=session.state.holder))


def register_command_decisions(registry):
    """Register before bind_dispatch_rules resolves manifest decision names."""
    decisions = dict(registry.decisions)
    for kind in SUBJECTS:
        name = "dispatch." + kind
        if name in decisions:
            raise ValueError("duplicate command decision registration " + name)
        decisions[name] = RuleEntry(decision_rule(kind), source=SOURCE)
    if "dispatch.known-red" not in decisions:
        decisions["dispatch.known-red"] = RuleEntry(known_red_decision, source=SOURCE)
    return RuleRegistry(registry.readers, registry.predicates, registry.effects, frozen(decisions))


def bind_command_rules(registry):
    """Compose the existing snapshot reader and DT declarations, not a runner."""
    readers, predicates, effects = map(dict, (registry.readers, registry.predicates, registry.effects))
    snapshot_reader = readers["dispatch.snapshot"].func
    def read(invocation):
        value = snapshot_reader(invocation)
        snapshot, ports = value.values["snapshot"], value.values["dispatch_ports"]
        session = Session(invocation, snapshot, ports,
            command_port(ports, invocation, "command_inputs", CommandInputs),
            command_port(ports, invocation, "command_store", CapacityStore))
        plan = session_plan(session)
        return StateRead(frozen({**value.values, "session": session, "plan": plan,
                  "actor": role_pair(session.inputs.actor),
                  "allowed": tuple(role_pair(a) for a in allowed_actors(session))}), value.findings)
    def guards(context, inputs):
        return list(context.state["plan"].findings)
    def compose(context, inputs):
        session, plan = context.state["session"], context.state["plan"]
        check_plan(plan)
        if session.invocation.command == "task-claim":
            return claim_effects(session, plan)
        if session.invocation.command == "task-release":
            return release_effects(session, plan)
        return acceptance_effects(session, plan)
    for collection, name, func in ((readers, "dispatch.command", read),
                 (predicates, "dispatch.command-gates", guards),
                 (effects, "dispatch.command-effects", compose)):
        if name in collection:
            raise ValueError("duplicate command registration " + name)
        collection[name] = RuleEntry(func, source=SOURCE)
    return RuleRegistry(frozen(readers), frozen(predicates), frozen(effects), registry.decisions)
