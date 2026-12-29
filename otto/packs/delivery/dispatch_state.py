"""One read-only dispatch snapshot and its reducers (TD-7).

Transport, provider identity, card parsing and evidence verification remain
in their registered ports. State, capacity and readiness are computed once.
"""
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from ...core.board_codec import BoardFormatError, parse_message
from ...core.board_vocabulary import FILTERED_MALFORMED
from ...declarations import DecisionEvidence, MissingDecision, Gate
from .dispatch_events import FormError, SCOPE_KINDS, validate_condition_stamp
from .dispatch_ports import (
    AuthorityGrant, EvidenceGrant, CardObservation, resolve_actor, resolve_sender,
    resolve_addressee, read_wire_payload, observe_board, original_evidence,
    read_retained_evidence,
)
from .dispatch_types import (
    ActorKey, ActorBinding, AllocationCharge, BoardBinding, CapacityObservation,
    CapacityProjection, DispatchEvent, DispatchSnapshot, EventRef, NativeRef,
    Finding, ScopeSignal, TaskState, EventEvidence, canonical_task, frozen, utc,
)
from ...outcomes import Refused


def require(test, code, detail):
    if not test:
        raise Refused(code, detail)


def _finding(code, detail, binding, event_id=None, task=None, *, blocking=True, owner=None, action="reconcile"):
    return Finding(code, binding.logical_board, str(detail), owner or binding.resolver,
                   action, task, binding.logical_board, event_id, blocking)


def _scope_for(payload, graph):
    if "scope" in payload:
        return payload["scope"]
    return graph.project_of(payload["task"])


def _scope_ok(scope, binding, graph):
    if scope is None or scope not in graph.scopes or binding.scope not in graph.scopes:
        return False
    return (scope == binding.scope or
            (scope in binding.allowed_descendants and scope in graph.descendants(binding.scope)))


def _requested_scope(invocation, graph):
    """The single scope this invocation asked to observe, when it named one.

    ``task ready <scope>`` reads one scope's cards; every other caller reads the
    workspace. An unrecognised scope is not a narrowing request: the caller
    refuses it with its own located error rather than silently observing nothing.
    """
    arguments = getattr(invocation, "arguments", None)
    scope = arguments.get("scope") if isinstance(arguments, Mapping) else None
    return scope if scope in graph.scopes else None


def _binding_relevant(scope, binding, graph):
    """Whether ``binding`` can carry evidence for ``scope`` or anything under it.

    Membership is the workspace's own declaration (``ScopeGraph``): a binding
    speaks for the scope it is declared for and for the scopes the record graph
    places beneath it. This is exactly the comparability ``_scope_ok`` applies
    per card, so narrowing to ``scope`` drops no binding any card of ``scope``
    could consume. A binding whose declared scope is not in this graph is kept so
    ``read_dispatch`` still reports the declaration conflict.
    """
    if binding.scope not in graph.scopes:
        return True
    return (scope == binding.scope or scope in graph.descendants(binding.scope)
            or binding.scope in graph.descendants(scope))


def _collect_candidates(ports, graph, identity, observations, retained, findings):
    """Retain immutable verified bytes, never authenticate an edit.

    Return one candidate per logical message, plus exact native aliases.
    A first-seen edited body cannot establish even a reservation subject.
    """
    candidates, aliases, disputed = {}, {}, set()
    retained_map = {}
    observed_native = {}
    for evidence in retained:
        if not isinstance(evidence, EventEvidence):
            continue
        matching = [b for b, _, _ in observations if b.logical_board == evidence.ref.logical_board]
        if len(matching) == 1 and read_retained_evidence(matching[0], evidence, ports.extra_types):
            retained_map[evidence.native] = evidence
    for binding, comments, coverage in observations:
        for comment in comments:
            native = NativeRef(binding.repository, comment.segment_issue, comment.comment_id)
            msg = comment.message
            prior = retained_map.get(native)
            prior_msg = read_retained_evidence(binding, prior, ports.extra_types) if prior else None
            if msg is None:
                if prior_msg is not None and prior_msg.message_type in ports.manifest.forms.board_types:
                    msg = prior_msg  # only to identify the disputed original, never the edited bytes
                elif comment.author in binding.trusted_authors and comment.classification == FILTERED_MALFORMED:
                    findings.append(_finding("event-form-mismatch", comment.reason, binding))
                    continue
                else:
                    continue
            if msg.run != identity.run and prior_msg is None:
                continue
            relevant = msg.message_type in ports.manifest.forms.board_types or (
                prior_msg is not None and prior_msg.message_type in ports.manifest.forms.board_types)
            if not relevant:
                continue
            ev = original_evidence(binding, comment)
            if ev is not None:
                try:
                    parsed = parse_message(ev.body, extra_types=ports.extra_types)
                except BoardFormatError:
                    ev = None
                else:
                    if parsed != msg or ev.native.issue not in coverage.segments:
                        ev = None
            if prior_msg is not None and (ev is None or ev.digest != prior.digest):
                ref = prior.ref
                disputed.add(ref)
                observed_native[native] = prior.digest
                findings.append(_finding("event-identity-conflict", "same native ID changed or lost verified provenance",
                                         binding, ref.event_id))
                # Evidence is retained by TD, never recovered from the edit.
                ev, msg = prior, prior_msg
            elif ev is None:
                ref = EventRef(binding.logical_board, msg.message_id)
                disputed.add(ref)
                if ref in candidates:
                    code = "event-identity-conflict"
                else:
                    code = "event-provenance-unknown"
                findings.append(_finding(code, "no verified original observation for this body",
                                         binding, ref.event_id))
                continue
            else:
                if native in observed_native and observed_native[native] != ev.digest:
                    disputed.add(ev.ref)
                    findings.append(_finding("event-identity-conflict", "native identity has two digests",
                                             binding, ev.ref.event_id))
                    continue
                observed_native[native] = ev.digest
            if ev.ref in candidates:
                existing = candidates[ev.ref][2]
                if existing.digest != ev.digest or existing.provider_author != ev.provider_author:
                    disputed.add(ev.ref)
                    findings.append(_finding("event-identity-conflict", "logical message ID has conflicting content",
                                             binding, ev.ref.event_id))
                    continue
                aliases[ev.native] = ev.ref
                continue
            # A fresh reader must not let a later message claim a disputed
            # identity for which no original has been retained.
            if ev.ref in disputed and prior_msg is None:
                continue
            try:
                payload = read_wire_payload(ports.manifest.forms, msg, ports.extra_types)
                if payload["event_id"] != msg.message_id or payload["run"] != msg.run:
                    raise FormError("/event_id", "typed identity/run must match the HB envelope")
            except (FormError, BoardFormatError) as exc:
                findings.append(_finding("event-form-mismatch", exc, binding, ev.ref.event_id))
                continue
            retained_map[ev.native] = ev
            aliases[ev.native] = ev.ref
            candidates[ev.ref] = (binding, msg, ev, payload)
    result = sorted(candidates.values(), key=lambda c: (c[2].created_at,
                    c[2].native.repository, c[2].native.comment, c[2].ref.logical_board))
    return result, aliases, disputed, tuple(sorted(retained_map.values(),
        key=lambda e: (e.created_at, e.native.repository, e.native.comment)))


def _resolve_ref(value, board, aliases):
    if isinstance(value, str):
        return EventRef(board, value)
    if "logical_board" in value:
        return EventRef(value["logical_board"], value["event_id"])
    return aliases.get(NativeRef(value["repository"], value["issue"], value["comment"]))


def _reply_ref(value, event, aliases):
    if not value:
        return None
    if value.isdecimal():
        matches = {ref for native, ref in aliases.items()
                   if native.repository == event.evidence.native.repository
                   and native.comment == int(value)
                   and ref.logical_board == event.ref.logical_board}
        return next(iter(matches)) if len(matches) == 1 else None
    m = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/issues/([0-9]+)#issuecomment-([0-9]+)", value)
    if m:
        return aliases.get(NativeRef(m[1], int(m[2]), int(m[3])))
    return EventRef(event.ref.logical_board, value)


def _event(candidate, identity, graph, actors, authority, invocation, accepted, aliases, disputed):
    binding, msg, evidence, payload = candidate
    scope = _scope_for(payload, graph)
    require(_scope_ok(scope, binding, graph), "scope-mismatch", "board does not authorize this exact scope")
    sender = resolve_sender(actors, msg, evidence.provider_author, payload["actor"], scope)
    require(sender is not None, "actor-unresolved", "sender is not the unique trusted provider/session binding")
    causes = tuple(_resolve_ref(cause, binding.logical_board, aliases) for cause in payload["causes"])
    require(None not in causes and len(set(causes)) == len(causes), "cause-unresolved", "ambiguous or missing cause")
    for cause in causes:
        predecessor = accepted.get(cause)
        require(predecessor is not None, "cause-unresolved", f"missing or later cause {cause}")
        require(cause not in disputed, "event-identity-conflict", "dependent cause has disputed identity")
        require(predecessor.workspace == identity.workspace and predecessor.run == identity.run,
                "cause-unresolved", "cause belongs to a different workspace/run")
        if "task" in payload:
            require(predecessor.task == payload["task"] and predecessor.attempt == payload.get("attempt"),
                    "cause-unresolved", "cause belongs to a different task/attempt")
        else:
            require(predecessor.scope == scope, "scope-mismatch", "cause belongs to another scope")
    event = DispatchEvent(identity.workspace, identity.run, payload["kind"], sender.key,
                          payload["subject"], causes, payload["data"], evidence,
                          payload.get("task"), payload.get("attempt"), payload.get("scope"))
    grant = authority.authorize(invocation, event, scope)
    require(isinstance(grant, AuthorityGrant) and grant.actor == event.actor
            and grant.scope == scope and grant.kind == event.kind and grant.subject == event.subject
            and grant.task == event.task and grant.attempt == event.attempt
            and grant.event_ref == event.ref and grant.payload_digest == event.evidence.digest
            and grant.authority_ref == sender.authority_ref,
            "authority-mismatch", "no verified grant for exact actor/kind/subject/scope")
    return event, scope, grant


def _evidence(proofs, invocation, event, scope, refs, purpose=None):
    purpose = purpose or event.kind
    for ref in refs:
        grant = proofs.evidence(invocation, ref, purpose, event, scope)
        require(isinstance(grant, EvidenceGrant) and grant.ref == ref and grant.purpose == purpose
                and grant.scope == scope and grant.subject == event.subject
                and grant.actor in (None, event.actor) and grant.task == event.task
                and grant.attempt == event.attempt and grant.event_ref == event.ref
                and grant.payload_digest == event.evidence.digest, "evidence-unverified",
                f"no verified evidence {ref!r} for exact {purpose} subject")


def _scope_signal(event, scope, grant, msg, binding, actors, proofs, invocation, aliases, signals, coverage):
    root_ref = EventRef(event.subject["logical_board"], event.subject["event_id"])
    if event.kind.endswith("-opened"):
        require(root_ref == event.ref and not event.causes, "scope-subject-mismatch",
                "opening subject must name itself with no cause")
        owner = resolve_addressee(actors, msg, event.data["owner_role"], scope)
        require(owner is not None and bool(owner.authority_ref), "authority-mismatch",
                "addressed responsible role/session is not uniquely bound")
        refs = event.data.get("evidence_refs", ())
        _evidence(proofs, invocation, event, scope, refs)
        kind = "unanswered-ask" if event.kind == "scope-ask-opened" else "tool-fault"
        signal = ScopeSignal((event.workspace, event.run, scope, kind,
                              event.ref.logical_board, event.event_id), kind, scope,
                             root_ref, event.evidence.native, owner.key.role_ref,
                             owner.authority_ref, event.actor, grant.authority_ref,
                             tuple(refs), "answer-ask" if kind == "unanswered-ask" else "repair-fault",
                             event, coverage="complete" if coverage.complete else "unknown")
        signals[root_ref] = signal
        return
    root = signals.get(root_ref)
    require(root is not None and root.resolution is None, "scope-subject-mismatch", "unknown or already resolved root")
    require(root.scope == scope and event.causes == (root_ref,)
            and _reply_ref(event.evidence.reply_to, event, aliases) == root_ref,
            "scope-subject-mismatch", "subject, cause and reply_to must name the same exact root")
    ask = event.kind == "scope-ask-resolved"
    require(ask == (root.signal_kind == "unanswered-ask"), "scope-subject-mismatch", "wrong root kind")
    disposition = event.data["disposition"]
    if disposition in {"withdraw", "supersede"}:
        require(event.actor.role_ref == root.opening_actor.role_ref, "authority-mismatch", "only authorized asker may withdraw")
    else:
        require(event.actor.role_ref == root.owner_role, "authority-mismatch", "only current responsible role may resolve")
    if disposition == "supersede":
        replacement = event.data["replacement"]
        ref = EventRef(replacement["logical_board"], replacement["event_id"])
        other = signals.get(ref)
        require(ref != root_ref and other is not None and other.scope == scope
                and other.signal_kind == "unanswered-ask" and other.resolution is None,
                "scope-subject-mismatch", "supersession requires a distinct verified replacement ask")
    _evidence(proofs, invocation, event, scope, event.data["evidence_refs"])
    signals[root_ref] = replace(root, resolution=event, resolution_authority=grant.authority_ref)


def _pool_for(manifest, route):
    matches = [pid for pid, row in manifest.pools.items() if route in row["routes"]]
    return matches[0] if len(matches) == 1 else None


def _scope_lane(graph, task):
    owner = graph.owner(task)
    return owner


def _lane_equal(lane, canonical):
    # Lanes from trusted ports must be canonical. A simple declared ID is
    # accepted only when it names that exact canonical lane, not a prefix.
    return canonical is not None and (lane == canonical or "lane:" + lane == canonical)


def _receipt_matches(receipt, event, reservation, pool, graph):
    if event.task != receipt.task or receipt.pool != pool or not _lane_equal(receipt.lane, _scope_lane(graph, event.task)):
        return False
    if receipt.expected_event_id != event.event_id or receipt.expected_board != event.ref.logical_board:
        return False
    if receipt.attempt is not None and receipt.attempt != event.attempt:
        return False
    if receipt.outcome == "refused" or reservation is None:
        return False
    if receipt.route != reservation.data["route"] or receipt.worker_binding != reservation.data["binding"]:
        return False
    if event.kind == "reserved":
        if (receipt.operation_id != event.data["operation_id"] or
                receipt.admission_ticket != event.data.get("admission_ticket")):
            return False
    elif event.kind == "resume-admitted":
        if receipt.attempt != event.attempt or receipt.admission_ticket != event.data["ticket"]:
            return False
        if "operation_id" in event.data and receipt.operation_id != event.data["operation_id"]:
            return False
        if "allocation_id" in event.data and receipt.allocation_id != event.data["allocation_id"]:
            return False
    else:
        return False
    link = receipt.verified_event_link
    if link is not None and (link.get("operation_id") != receipt.operation_id
            or link.get("allocation_id") != receipt.allocation_id
            or link.get("event_id") != event.event_id or link.get("attempt") != event.attempt
            or ("logical_board" in link and link["logical_board"] != event.ref.logical_board)):
        return False
    if receipt.outcome == "confirmed" and link is None:
        return False
    return True


def _resume_receipt(event, state, graph, manifest, observations):
    route = state.reservation.data["route"]
    pool = _pool_for(manifest, route)
    if pool is None:
        return None
    obs = observations.get(pool)
    if obs is None or not obs.verified:
        return None
    matches = [r for r in obs.receipts if _receipt_matches(r, event, state.reservation, pool, graph)]
    return matches[0] if len(matches) == 1 else None


def _base_mover(state):
    if state.lifecycle == "done":
        return None
    if state.phase in {"unheld", "released", "resume-waiting"}:
        return ((state.card.gate_owner or state.card.dispatcher) if state.card else None)
    if state.phase == "proof":
        return state.card.proof_decider if state.card else state.next_mover
    if state.phase == "blocked":
        return state.next_mover
    return state.holder


def _component(state):
    if state.lifecycle == "done" or state.holder is None or state.reservation is None:
        return None
    if state.reservation.data.get("binding") is None:
        return None
    if state.possible_writer:
        return "unknown"
    if state.phase in {"unstarted", "resume-admitted"}:
        return "reserved"
    if state.phase in {"active", "nudged", "stale"}:
        return "active"
    return None


def default_rules():
    """Declared rules available to a workspace; semantic invariants still
    apply before and after the selected move. No expression interpreter."""
    return {
        "dispatch.move-authorized": lambda old, new, event: True,
        "dispatch.reserve-worker": lambda old, new, event: bool(event.data.get("binding")),
        "dispatch.reserve-chatless": lambda old, new, event: not event.data.get("binding"),
        "dispatch.context-mover": _base_mover,
        "dispatch.worker": lambda state: state.holder,
        "dispatch.dispatcher": lambda state: state.card.dispatcher if state.card else None,
        "dispatch.proof-decider": lambda state: state.card.proof_decider if state.card else None,
        "dispatch.no-mover": lambda state: None,
        "dispatch.worker-charge": lambda state: int(_component(state) is not None),
        "dispatch.no-worker-charge": lambda state: 0,
        "dispatch.context-charge": lambda state: int(_component(state) is not None),
        "dispatch.condition-authority": lambda authority, invocation, condition: authority.condition_authority(invocation, condition),
    }


def _rules(ports):
    return {**default_rules(), **ports.rules}


def _status(ports, old, new, event):
    manifest = ports.manifest
    rules = _rules(ports)
    if event is not None:
        matches = []
        for move in manifest.moves:
            if move.event != event.kind or old.state not in move.from_statuses:
                continue
            decision = rules[move.guard](old, new, event)
            if decision is True or (isinstance(decision, list) and not decision):
                matches.append(move)
        require(len(matches) <= 1, "move-conflict", "multiple declared moves match")
        if matches:
            new = replace(new, state=matches[0].to)
        elif old.phase != new.phase or old.lifecycle != new.lifecycle:
            raise Refused("move-refused", "no declared moving rule for current state")
    status = manifest.statuses.get(new.state)
    require(status is not None and status.terminal == (new.lifecycle == "done"),
            "status-unresolved", "declared status does not match lifecycle")
    mover = rules[status.next_mover](new)
    expected = _base_mover(new)
    require(mover == expected, "mover-conflict", "declared next mover contradicts custody/gate context")
    component = _component(new)
    charge = rules[status.charge](new)
    # A possible writer is a conservative evidence charge even when the
    # normal stopped-state charge rule is zero.
    require(type(charge) is int and charge in (0, 1)
            and (new.possible_writer or charge == int(component is not None)),
            "charge-conflict", "declared charge contradicts verified allocation")
    return replace(new, next_mover=mover, writer_charge=int(component is not None), charge_component=component)


def _terminal(ports, state, event, proofs, invocation, scope):
    grant = proofs.closure(invocation, state.card, event)
    expected = event.data["verified_closure_receipt"] if event else (
        state.card.terminal_evidence.get("verified_closure_receipt")
        if isinstance(state.card.terminal_evidence, Mapping) else state.card.terminal_evidence)
    require(isinstance(grant, EvidenceGrant) and grant.purpose == "terminal-closure"
            and grant.scope == scope and grant.subject == state.task and grant.ref == expected
            and grant.task == state.task and grant.event_ref == (event.ref if event else None)
            and grant.payload_digest == (event.evidence.digest if event else None),
            "closure-unverified", "registered closure rule did not verify exact task/evidence")
    new = replace(state, lifecycle="done", phase="done", holder=None, attempt=None,
                  current_stop=None, instruction=None, admission=None, proof=None,
                  possible_writer=False, allocation_unknown_reason=None, terminal_evidence=grant.ref)
    if event is None:
        terminal = [s.id for s in ports.manifest.statuses.values() if s.terminal]
        require(len(terminal) == 1, "status-unresolved", "historical closure needs unique terminal status")
        new = replace(new, state=terminal[0])
    return _status(ports, state, new, event)


def _task_event(ports, state, event, scope, actors, proofs, invocation, accepted, aliases, graph, capacity):
    kind, data = event.kind, event.data
    if kind in {"decision-recorded", "decision-revoked"}:
        _evidence(proofs, invocation, event, scope, data["evidence_refs"])
        if event.attempt is not None:
            require(state.attempt == event.attempt, "stale-attempt", "decision attempt is not current")
        return state, None
    if kind == "reserved":
        require(state.lifecycle != "done", "task-closed", "terminal task cannot be reserved")
        require(state.lifecycle == "open" and state.card is not None, "task-unresolved", "cannot reserve a removed row")
        require(state.holder is None, "custody-conflict", "another attempt retains custody")
        holder = resolve_actor(actors, data["holder"], scope)
        subject = resolve_actor(actors, event.subject, scope)
        require(holder is not None and holder == subject, "holder-mismatch", "holder or subject not exactly bound")
        new = replace(state, phase="unstarted" if data["binding"] is not None else "chatless",
                      holder=holder, attempt=event.attempt, reservation=event, started=None,
                      proof=None, current_stop=None, instruction=None, admission=None,
                      possible_writer=False, allocation_unknown_reason=None, allocation_event=event.ref)
        return _status(ports, state, new, event), None
    if kind == "terminal-record-confirmed":
        return _terminal(ports, state, event, proofs, invocation, scope), None
    require(state.lifecycle != "done", "task-closed", "terminal task cannot move")
    require(state.attempt is not None and state.attempt == event.attempt,
            "stale-attempt", "event is not for the current attempt")
    require(resolve_actor(actors, event.subject, scope) == state.holder,
            "holder-mismatch", "event subject is not the current holder")
    if kind in {"proof", "progress", "blocked"}:
        require(event.actor == state.holder, "holder-mismatch", "only current holder may report substantive work")
    if kind == "started":
        require(event.actor == state.holder or (state.card and event.actor == state.card.dispatcher),
                "authority-mismatch", "start must be holder or dispatcher")
        require(state.started is None and state.phase == "unstarted", "start-conflict", "attempt already started")
        require(event.causes == (state.reservation.ref,) and data["binding"] == state.reservation.data["binding"]
                and data["base"] == state.reservation.data["base"], "start-mismatch", "start does not match reservation")
        _evidence(proofs, invocation, event, scope, (data["launch_receipt"],))
        new = replace(state, phase="active", started=event.ref)
    elif kind == "blocked":
        decider = resolve_actor(actors, data["decider"], scope)
        require(decider is not None, "authority-mismatch", "stop has no resolved decider")
        _evidence(proofs, invocation, event, scope, data["evidence_refs"])
        new = replace(state, phase="blocked", current_stop=event.ref, next_mover=decider,
                      proof=None, instruction=None, admission=None, possible_writer=False,
                      allocation_unknown_reason=None)
    elif kind == "proof":
        for repo in data["repositories"]:
            _evidence(proofs, invocation, event, scope, (repo.get("receipt", repo["run"]),))
        require(state.card is not None and state.card.proof_decider is not None,
                "authority-mismatch", "proof has no declared decider")
        new = replace(state, phase="proof", current_stop=event.ref, proof=event,
                      next_mover=state.card.proof_decider, instruction=None, admission=None,
                      possible_writer=False, allocation_unknown_reason=None)
    elif kind in {"answered", "resume-requested"}:
        require(state.current_stop is not None and data["stop_cause"] == state.current_stop.event_id
                and state.current_stop in event.causes, "cause-unresolved", "answer must name the exact current stop")
        require(resolve_actor(actors, data["decider"], scope) == event.actor == state.next_mover,
                "authority-mismatch", "not the substantive decider for this stop")
        new = replace(state, phase="resume-waiting", instruction=event.ref, admission=None)
    elif kind == "resume-admitted":
        require(state.phase == "resume-waiting" and state.instruction is not None
                and event.causes == (state.instruction,), "cause-unresolved", "resume must admit the current instruction")
        require(state.card is not None and event.actor == state.card.dispatcher,
                "authority-mismatch", "resume admission requires dispatcher")
        if _pool_for(ports.manifest, state.reservation.data["route"]) is not None:
            require(_resume_receipt(event, state, graph, ports.manifest, capacity) is not None,
                    "allocation-unknown", "no current committed resume allocation receipt")
        else:
            _evidence(proofs, invocation, event, scope, (data["ticket"],), "resume-admission")
        new = replace(state, phase="resume-admitted", admission=event.ref,
                      allocation_event=event.ref)
    elif kind == "progress":
        _evidence(proofs, invocation, event, scope, data["evidence_refs"])
        require(data.get("binding", state.reservation.data["binding"]) == state.reservation.data["binding"],
                "holder-mismatch", "activity binding changed")
        if state.current_stop is None:
            require(state.phase in {"active", "chatless", "nudged", "stale"},
                    "move-refused", "progress cannot imply a start")
            new = replace(state, phase="chatless" if state.reservation.data["binding"] is None else "active")
        else:
            exact_stop = data.get("resumes") == state.current_stop.event_id and state.current_stop in event.causes
            if state.reservation.data["binding"] is None:
                require(exact_stop and state.instruction is not None,
                        "move-refused", "chatless resumption requires the exact authorized instruction")
                new = replace(state, phase="chatless", current_stop=None)
            else:
                admit = accepted.get(state.admission)
                ticket = data.get("admission_ticket")
                valid = (exact_stop and state.phase == "resume-admitted" and admit is not None
                         and state.admission in event.causes and ticket == admit.data["ticket"])
                if valid and _pool_for(ports.manifest, state.reservation.data["route"]) is not None:
                    valid = _resume_receipt(admit, state, graph, ports.manifest, capacity) is not None
                if not valid:
                    reason = "missing-ticket" if not ticket else (
                        "stale-ticket" if ticket == state.reservation.data.get("admission_ticket") else
                        "wrong-attempt" if any(r.admission_ticket == ticket and r.attempt not in (None, state.attempt)
                            for o in capacity.values() for r in o.receipts) else "unverified-ticket")
                    unknown = replace(state, possible_writer=True, allocation_unknown_reason=reason,
                                      writer_charge=1, charge_component="unknown")
                    return unknown, Refused("allocation-unknown", "resume-without-current-admission: " + reason)
                new = replace(state, phase="active", current_stop=None, possible_writer=False,
                              allocation_unknown_reason=None)
    elif kind == "delivery-observed":
        require(len(event.causes) == 1, "cause-unresolved", "delivery must identify one instruction")
        instruction = accepted.get(event.causes[0])
        require(instruction is not None and instruction.kind in {"answered", "resume-requested"}
                and data["binding"] == state.reservation.data["binding"], "delivery-mismatch", "unmatched instruction/binding")
        _evidence(proofs, invocation, event, scope, (data["receipt"],))
        delivery = dict(state.delivery)
        delivery[instruction.event_id] = data
        # A delivery receipt updates its own instruction only. In particular
        # it cannot erase a new proof/stop or claim work actually resumed.
        return replace(state, delivery=delivery), None
    elif kind == "nudge":
        require(state.phase in {"active", "stale", "nudged"}, "move-refused", "nudge requires active custody")
        new = replace(state, phase="nudged")
    elif kind == "released":
        require(resolve_actor(actors, data["holder"], scope) == state.holder,
                "holder-mismatch", "release holder differs from current holder")
        require(state.reservation.ref in event.causes
                and _reply_ref(event.evidence.reply_to, event, aliases) == state.reservation.ref,
                "cause-unresolved", "release must reference the exact reservation")
        _evidence(proofs, invocation, event, scope, (data["stop_receipt"],))
        new = replace(state, phase="released", holder=None, attempt=None,
                      current_stop=None, instruction=None, admission=None, proof=None,
                      possible_writer=False, allocation_unknown_reason=None,
                      notes=state.notes + tuple(data["notes"]))
    elif kind == "merged":
        return _terminal(ports, state, event, proofs, invocation, scope), None
    else:
        raise Refused("move-refused", "event has no task reduction")
    return _status(ports, state, new, event), None


def condition_confirmation(condition, stamp, *, card, actors, authority, invocation, manifest, rules, now, allow_revoked=False):
    """Preclaim condition check; exact subject, checker, evidence and UTC interval."""
    try:
        validate_condition_stamp(stamp)
        declared = manifest.decision_kinds.get("condition-confirmed")
        require(declared is not None and stamp["gate"] in declared.allowed_gate_ids,
                "condition-gate", "gate is not declared for condition-confirmed")
        require(condition["task"] == card.task == stamp["task"] and condition["gate"] == stamp["gate"]
                and condition["id"] == stamp["condition_id"] and condition["digest"] == stamp["condition_digest"]
                and condition["card_digest"] == card.card_digest == stamp["card_digest"]
                and condition["source_digest"] == card.source_digest == stamp["source_digest"],
                "condition-subject", "current task/gate/clause/card/source differs")
        require((allow_revoked or not stamp["revoked"]) and utc(stamp["issued_at"]) <= now < utc(stamp["expires_at"]),
                "condition-validity", "stamp revoked or outside validity")
        scope = "project:" + card.task.split("/", 1)[0][5:]
        checker = resolve_actor(actors, stamp["decider"], scope)
        require(checker is not None, "condition-checker", "checker is not uniquely bound")
        observed = rules[declared.authority](authority, invocation, condition)
        require(isinstance(observed, Mapping) and observed.get("task") == card.task
                and observed.get("gate") == stamp["gate"] and observed.get("condition_id") == stamp["condition_id"]
                and observed.get("authority_source") == stamp["authority_source"]
                and observed.get("provider_verified") is True and observed.get("current") is True
                and resolve_actor(actors, observed.get("checker"), scope) == checker,
                "condition-authority", "no current exact checker/authority observation")
        for ref in stamp["evidence_refs"]:
            e = authority.condition_evidence(invocation, ref)
            require(isinstance(e, Mapping) and e.get("id") == ref and e.get("verified") is True
                    and all(e.get(key) == stamp[key] for key in ("task", "gate", "condition_id",
                        "condition_digest", "card_digest", "source_digest"))
                    and resolve_actor(actors, e.get("checker"), scope) == checker
                    and utc(e.get("checked_at")) <= utc(stamp["issued_at"]),
                    "condition-evidence", "unverified or foreign condition evidence")
        require(all(authority.condition_predicate(invocation, name, condition) is True
                    for name in stamp["conditions"]), "condition-predicate", "decision conditions not met")
    except (FormError, ValueError, TypeError, KeyError) as exc:
        return None, str(exc)
    return stamp["id"], None


def _cycle_tasks(cards):
    seen, active, cycles = set(), [], set()
    def visit(task):
        if task in active:
            cycles.update(active[active.index(task):])
            return
        if task in seen or task not in cards:
            return
        active.append(task)
        for dep in cards[task].dependencies:
            visit(dep)
        active.pop()
        seen.add(task)
    for task in cards:
        visit(task)
    return cycles


def _pool_boards(row, graph, bindings):
    lanes = {lane if lane.startswith("lane:") else "lane:" + lane for lane in row["lane_limits"]}
    projects = {p for lane in lanes for p in graph.lane_projects.get(lane, ())}
    # If a configured lane cannot be resolved, coverage is conservative.
    if not lanes or any(lane not in graph.lane_projects for lane in lanes):
        return {b.logical_board for b in bindings}
    result = set()
    for b in bindings:
        permitted = {b.scope, *b.allowed_descendants}
        if projects & permitted:
            result.add(b.logical_board)
        elif any(p.startswith("project:") and not graph.operational_owners.get(p)
                 for p in permitted):
            result.add(b.logical_board)
    return result


def _capacity_inputs(ports, invocation, graph, board_coverage, bindings, findings):
    manifest = ports.manifest
    observations = {}
    for pool, row in manifest.pools.items():
        relevant = _pool_boards(row, graph, bindings)
        frontiers = frozen({name: cov.frontier for name, cov in board_coverage.items()
                            if name in relevant})
        try:
            if ports.capacity_observer is None:
                raise ValueError("capacity observer is not bound")
            obs = ports.capacity_observer.observe_capacity(invocation, pool, frontiers)
            if not isinstance(obs, CapacityObservation) or obs.pool != pool:
                raise ValueError("capacity observation names a different pool")
            required_lanes = set(row["lane_limits"])
            if (not obs.verified or obs.coordinator != row["coordinator_binding"]
                    or set(row["routes"]) - set(obs.routes)
                    or required_lanes - set(obs.lanes) or obs.board_frontiers != frontiers
                    or any(receipt.pool != pool or receipt.route not in row["routes"]
                           for receipt in obs.receipts)):
                obs = replace(obs, coverage="partial", errors=obs.errors + ("incomplete/unverified identity or frontier",))
        except (ValueError, OSError, TypeError, AttributeError) as exc:
            obs = CapacityObservation(pool, None, None, None, None, "unavailable", errors=(str(exc),))
        observations[pool] = obs
        if not obs.verified:
            findings.append(Finding("capacity-coverage-unknown", pool, "; ".join(obs.errors) or obs.coverage,
                                    row["coordinator_binding"], "observe-capacity"))
    return observations


def _capacity_projection(ports, states, events, graph, capacity, uncertain, bindings, findings):
    manifest = ports.manifest
    projections = {}
    for pool, row in manifest.pools.items():
        obs = capacity[pool]
        uncertain_boards = uncertain & _pool_boards(row, graph, bindings)
        complete = obs.verified
        charges = {}
        linked = set()
        by_id = {}
        for receipt in obs.receipts:
            by_id.setdefault(receipt.allocation_id, []).append(receipt)
        for allocation, receipts in by_id.items():
            r = receipts[0]
            if any(other != r for other in receipts[1:]):
                complete = False
                charges[allocation] = AllocationCharge(allocation, r.task, r.attempt, pool, r.lane,
                                                       r.route, "unknown", tuple(receipts))
                findings.append(Finding("allocation-identity-conflict", pool, "conflicting allocation receipts",
                                        row["coordinator_binding"], "reconcile-allocation", r.task))
                continue
            if r.outcome == "refused":
                continue
            matches = []
            for event in events:
                if event.kind not in {"reserved", "resume-admitted"}:
                    continue
                reservation = event if event.kind == "reserved" else next(
                    (e for e in events if e.kind == "reserved" and e.task == event.task and e.attempt == event.attempt), None)
                if _receipt_matches(r, event, reservation, pool, graph):
                    matches.append(event)
            if len(matches) == 1 and r.uncertainty in {"post", "launch"} and obs.verified:
                event = matches[0]
                state = states.get(event.task)
                if r.uncertainty == "launch":
                    # The verified reservation still links to this allocation.
                    # Its unsettled execution retains one charge until verified STARTED.
                    component = "unknown"
                elif state is not None and event.ref == state.allocation_event:
                    component = state.charge_component
                else:
                    # An earlier allocation remains historical only when
                    # current lifecycle/attempt evidence is available.
                    component = None if state is not None else "unknown"
                if event.ref.logical_board in uncertain_boards:
                    component = "unknown"
                if event.ref in linked:
                    complete = False
                    component = "unknown"
                    findings.append(Finding("allocation-identity-conflict", pool,
                        "multiple allocation IDs claim one event", row["coordinator_binding"],
                        "reconcile-allocation", r.task))
                linked.add(event.ref)
            else:
                component = "reserved" if r.outcome == "pending" and r.uncertainty == "post" else "unknown"
                if len(matches) > 1 or any(e.event_id == r.expected_event_id for e in events):
                    complete = False
                    component = "unknown"
                    findings.append(Finding("allocation-identity-conflict", pool,
                        "expected event does not match exact operation/ticket/binding", row["coordinator_binding"],
                        "reconcile-allocation", r.task))
            if component:
                charges[allocation] = AllocationCharge(allocation, r.task, r.attempt, pool, r.lane,
                                                       r.route, component, (r,))
        for state in states.values():
            if state.reservation is None or not state.charge_component:
                continue
            route = state.reservation.data["route"]
            if route not in row["routes"] or state.allocation_event in linked:
                continue
            complete = False
            ref = state.allocation_event or state.reservation.ref
            allocation = "observed:" + ref.logical_board + ":" + ref.event_id
            charges[allocation] = AllocationCharge(allocation, state.task, state.attempt, pool,
                _scope_lane(graph, state.task), route, state.charge_component, (state.reservation,))
            findings.append(Finding("allocation-unknown", pool, "board custody has no exact allocation receipt",
                                    row["coordinator_binding"], "reconcile-allocation", state.task))
        if uncertain_boards:
            complete = False
        projections[pool] = CapacityProjection(pool, "complete" if complete else "unknown",
                                               tuple(charges.values()), row["limit"], obs.used_starts)
    return projections


def _readiness(ports, invocation, observation, states, actors, authority, findings, stamps, coverage):
    graph = observation.scope
    cards = {c.task: c for c in observation.cards}
    cycles = _cycle_tasks(cards)
    decisions = {}
    rules = _rules(ports)
    for task, state in list(states.items()):
        card = state.card
        if state.lifecycle == "done":
            states[task] = replace(state, readiness="DONE", next_mover=None)
            if card is not None and not card.progress_closed:
                findings.append(Finding("projection-stale", card.source, "terminal evidence precedes record tick",
                                        "records-owner", "regenerate-projection", task, blocking=False))
            continue
        if card is None:
            states[task] = replace(state, readiness="HELD" if state.holder else "CHECK")
            continue
        def add(code, detail, owner="records-owner", action="repair-card"):
            findings.append(Finding(code, card.source, detail, owner, action, task))
        if task in cycles:
            add("dependency-cycle", "exact task dependency cycle")
        for dep in card.dependencies:
            if dep not in states or states[dep].card is None and states[dep].lifecycle != "done":
                add("dependency-unresolved", f"unknown dependency {dep}")
        if len(graph.operational_owners.get(graph.project_of(task), ())) > 1:
            add("scope-owner-ambiguous", "multiple operational owners", "orchestrator", "resolve-owner")
        if not card.location or not card.source or not card.card_digest or not card.source_digest:
            add("card-source-unresolved", "missing executable location/card/source identity")
        if card.dispatcher is None or resolve_actor(actors, card.dispatcher.ref, graph.project_of(task)) != card.dispatcher:
            add("authority-unresolved", "no trusted dispatcher for the card")
        for detail in card.readiness_errors:
            add("card-check", detail)
        for condition in card.conditions:
            valid = []
            revoked, superseded = set(), set()
            reason = "no matching condition confirmation"
            for stamp in stamps:
                if not isinstance(stamp, Mapping) or stamp.get("kind") != "condition-confirmed":
                    continue
                ident, failure = condition_confirmation(condition, stamp, card=card, actors=actors,
                    authority=authority, invocation=invocation, manifest=ports.manifest,
                    rules=rules, now=observation.identity.observed_at, allow_revoked=True)
                if ident:
                    if stamp["revoked"]:
                        revoked.add(ident)
                    else:
                        valid.append(ident)
                        if stamp.get("supersedes"):
                            superseded.add(stamp["supersedes"])
                elif stamp.get("task") == task:
                    reason = failure
            valid = set(valid) - revoked - superseded
            if len(valid) == 1:
                decisions[(task, condition["gate"], condition["id"])] = next(iter(valid))
            else:
                add("condition-unconfirmed", reason, "orchestrator", "confirm-condition")
        for name in ports.manifest.readiness["rules"]:
            result = rules[name](invocation, state)
            if not isinstance(result, (tuple, list)):
                add("readiness-rule-error", f"{name} returned no typed finding list")
            else:
                for detail in result:
                    if isinstance(detail, Finding) and detail.task == task:
                        findings.append(detail)
                    else:
                        add("readiness-rule-error", str(detail))
        # Board-level uncertainty cannot be narrowed using untrusted edit text.
        relevant = [binding for binding, cov in coverage if _scope_ok(graph.project_of(task), binding, graph)]
        if not relevant:
            add("board-incomplete", "no authoritative board binding for card", "transport-owner", "observe-board")
        board_names = {b.logical_board for b in relevant}
        blocked = any(f.blocking and (f.task == task or (f.task is None and f.board in board_names))
                      for f in findings)
        if blocked:
            readiness = "CHECK"
        elif state.holder is not None:
            readiness = "HELD"
        elif card.gate_owner is not None or any(states[d].lifecycle != "done" for d in card.dependencies):
            readiness = "WAITING"
        else:
            readiness = "READY"
        states[task] = replace(state, readiness=readiness)
    return decisions


def read_dispatch(invocation, ports):
    """Read each registered input once, and return a deeply immutable snapshot.

    A caller that names one scope observes only the boards that can carry that
    scope's (or its descendants') evidence, never every board in the workspace.
    """
    observation = ports.read_cards(invocation)
    if not isinstance(observation, CardObservation):
        raise ValueError("card port did not return CardObservation")
    identity, graph = observation.identity, observation.scope
    if not identity.workspace or graph.workspace != ports.manifest.scope["workspace"]:
        raise ValueError("card observation workspace does not match manifest")
    actors = tuple(ports.read_actors(invocation))
    requested = _requested_scope(invocation, graph)
    bindings = tuple(binding for binding in ports.read_boards(invocation)
                     if requested is None or _binding_relevant(requested, binding, graph))
    if any(not isinstance(a, ActorBinding) for a in actors) or any(not isinstance(b, BoardBinding) for b in bindings):
        raise ValueError("invalid actor/board binding observation")
    authority, proofs = ports.read_authority(invocation), ports.read_proofs(invocation)
    retained = tuple(ports.read_retained(invocation))
    findings, observed, coverage = [], [], {}
    for binding in bindings:
        if binding.logical_board in coverage or any(b.repository == binding.repository and b.root_issue == binding.root_issue for b, _, _ in observed):
            findings.append(_finding("board-binding-conflict", "duplicate logical/native board binding", binding))
            continue
        if binding.run != identity.run or binding.scope not in graph.scopes:
            findings.append(_finding("board-binding-conflict", "board run/scope is not in this invocation", binding))
            continue
        comments, cov, error = observe_board(ports, binding)
        observed.append((binding, comments, cov))
        coverage[binding.logical_board] = cov
        if not cov.complete:
            findings.append(_finding("board-incomplete", error or "incomplete board coverage", binding))
    capacity = _capacity_inputs(ports, invocation, graph, coverage, bindings, findings)
    candidates, aliases, disputed, retained = _collect_candidates(
        ports, graph, identity, observed, retained, findings)
    states, accepted, signals = {}, {}, {}
    workspace_tasks = graph.tasks_for(graph.workspace)
    for card in observation.cards:
        if card.task in states or card.task not in workspace_tasks:
            raise ValueError(f"duplicate or unbound card {card.task}")
        state = TaskState(card.task, card, state=observation.initial_status)
        states[card.task] = _status(ports, state, state, None)
    for candidate in candidates:
        binding, msg, evidence, payload = candidate
        if evidence.created_at > identity.observed_at:
            continue
        try:
            event, scope, grant = _event(candidate, identity, graph, actors, authority,
                                         invocation, accepted, aliases, disputed)
            if event.kind in SCOPE_KINDS:
                _scope_signal(event, scope, grant, msg, binding, actors, proofs, invocation,
                              aliases, signals, coverage[binding.logical_board])
            else:
                if event.task not in states:
                    # Removed row may retain historical custody. A reservation
                    # for it is read only as historical/tombstone evidence.
                    state = TaskState(event.task, state=observation.initial_status, lifecycle="removed")
                    states[event.task] = state
                    if event.kind == "reserved":
                        holder = resolve_actor(actors, event.data["holder"], scope)
                        require(holder is not None and resolve_actor(actors, event.subject, scope) == holder,
                                "holder-mismatch", "unbound tombstone holder")
                        state = replace(state, phase="unstarted" if event.data["binding"] else "chatless",
                                        holder=holder, attempt=event.attempt, reservation=event,
                                        allocation_event=event.ref)
                        states[event.task] = _status(ports, states[event.task], state, event)
                        accepted[event.ref] = event
                        continue
                state = states[event.task]
                require(state.reservation is None or state.reservation.ref not in disputed,
                        "event-identity-conflict", "current reservation has disputed identity")
                result, refusal = _task_event(ports, state, event, scope, actors, proofs,
                                              invocation, accepted, aliases, graph, capacity)
                states[event.task] = result
                if refusal:
                    findings.append(_finding(refusal.code, refusal, binding, event.event_id, event.task,
                                             owner="admission-coordinator", action="reconcile-allocation"))
                    continue
            accepted[event.ref] = event
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            code = exc.code if isinstance(exc, Refused) else "event-unresolved"
            findings.append(_finding(code, exc, binding, evidence.ref.event_id, payload.get("task")))
    for task, state in list(states.items()):
        if state.card and state.card.terminal_evidence is not None and state.lifecycle != "done":
            try:
                states[task] = _terminal(ports, state, None, proofs, invocation, graph.project_of(task))
            except Refused as exc:
                findings.append(Finding(exc.code, state.card.source, str(exc), "records-owner", "verify-closure", task))
    stamps = list(observation.decision_stamps)
    stamps.extend(e.data for e in accepted.values() if e.kind in {"decision-recorded", "decision-revoked"}
                  and e.data.get("kind") == "condition-confirmed")
    uncertain = {f.board for f in findings if f.board and f.blocking and f.code in {
        "board-incomplete", "board-binding-conflict", "event-identity-conflict", "event-provenance-unknown",
        "event-form-mismatch", "custody-conflict"}}
    projections = _capacity_projection(ports, states, tuple(accepted.values()), graph, capacity, uncertain, bindings, findings)
    decisions = _readiness(ports, invocation, observation, states, actors, authority, findings, stamps,
                           [(b, c) for b, _, c in observed])
    for key, signal in list(signals.items()):
        if key.logical_board in uncertain:
            signals[key] = replace(signal, coverage="unknown")
    board_scopes = defaultdict(set)
    for binding in bindings:
        board_scopes[binding.logical_board].update(
            scope for scope in graph.scopes if _scope_ok(scope, binding, graph))
    return DispatchSnapshot(identity, coverage, capacity, projections, graph, actors,
                            tuple(accepted.values()), tuple(signals.values()), states, decisions,
                            tuple(findings), retained, dict(board_scopes))


def _snapshot(context):
    return context.state.get("snapshot")


def task_ready_predicate(context, inputs):
    snapshot = _snapshot(context)
    task = inputs.get("task")
    state = snapshot.tasks.get(task) if snapshot else None
    if state is None:
        return [Gate("task-unresolved", "exact task not found in dispatch snapshot", "dispatch.snapshot")]
    if state.readiness == "READY":
        return []
    return [Gate("task-closed" if state.readiness == "DONE" else "task-not-ready",
                 f"{task}: {state.readiness}", state.card.source if state.card else "dispatch.snapshot")]


def actor_predicate(context, inputs):
    snapshot = _snapshot(context)
    if snapshot:
        a = resolve_actor(snapshot.actors, inputs.get("actor"), inputs.get("scope"))
        b = resolve_actor(snapshot.actors, inputs.get("expected"), inputs.get("scope"))
        if a is not None and a == b:
            return []
    return [Gate("actor-unresolved", "actor is not the exact trusted binding", "dispatch.snapshot")]


def capacity_predicate(context, inputs):
    snapshot = _snapshot(context)
    pool = snapshot.allocations.get(inputs.get("pool")) if snapshot else None
    if pool is None or pool.coverage != "complete":
        return [Gate("capacity-coverage-unknown", "capacity observation incomplete", "dispatch.snapshot")]
    if pool.free == 0:
        return [Gate("shared-cap", "pool has no uncharged slot", "dispatch.snapshot")]
    if any(c.component == "unknown" and c.task == inputs.get("task") for c in pool.charges):
        return [Gate("allocation-unknown", "task allocation is unresolved", "dispatch.snapshot")]
    return []


def condition_decision(context, inputs):
    snapshot = _snapshot(context)
    key = (inputs.get("task"), inputs.get("gate"), inputs.get("condition_id"))
    ident = snapshot.decisions.get(key) if snapshot else None
    return DecisionEvidence(ident) if ident else MissingDecision("no current exact condition confirmation")
