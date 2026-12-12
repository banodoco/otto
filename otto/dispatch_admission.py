"""TD-2b pure admission proposal and serialized single-pool commit.

Preview consumes only the immutable dispatch snapshot and declared slot/card
bindings. The dispatcher supplies fresh registered reads and the checked HB
post binding at commit; there is no transport or worker launch here.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from .dispatch_capacity import (CapacityRefusal, CapacityStore, _require, _hash, _json,
                                _lane, _token)
from .dispatch_holders import OWNER_LOCATION, project_holder, route_admits_start
from .dispatch_ports import SlotFact, prepare_dispatch_post, resolve_actor
from .dispatch_selection import selection_wait
from .dispatch_types import CapacityReceipt, ActorKey, canonical_scope, frozen, utc
from .send import SendSpec, Destination, content_digest


@dataclass(frozen=True)
class ServedTick:
    """Exact verified current HB tick receipt supplied by the workspace.

    It is not a wall-clock window. The workspace's HB binding resolver supplies
    the current receipt (not a previous receipt or a fabricated catch-up).
    """
    binding_id: str
    generation: int
    slot_id: str
    schedule_version: str
    scheduled_for: object
    started_at: object
    dispatcher: ActorKey
    scope: str
    evidence: str


@dataclass(frozen=True)
class AdmissionContext:
    manifest: object
    slot: SlotFact
    tick: ServedTick

    def validate(self, snapshot, scope):
        slot, tick = self.slot, self.tick
        _require(isinstance(slot, SlotFact) and isinstance(tick, ServedTick) and
                 all(_token(x) for x in (tick.binding_id, tick.slot_id,
                                         tick.schedule_version, tick.evidence)) and
                 isinstance(tick.dispatcher, ActorKey) and type(tick.generation) is int and
                 tick.generation > 0 and
                 (slot.binding_id, slot.generation, slot.slot_id, slot.schedule_version,
                  utc(slot.scheduled_for)) ==
                 (tick.binding_id, tick.generation, tick.slot_id, tick.schedule_version,
                  utc(tick.scheduled_for)) and
                 utc(slot.scheduled_for) <= utc(tick.started_at) <= snapshot.identity.observed_at,
                 "slot-unverified", "invocation is not serving the exact declared HB slot")
        _require(canonical_scope(tick.scope) in snapshot.scope.scopes and
                 scope in snapshot.scope.descendants(tick.scope) and
                 self.manifest.scope["workspace"] == snapshot.scope.workspace,
                 "slot-unverified", "slot does not authorize the selected workspace/scope")
        _require("cadence" in self.manifest.other,
                 "slot-unverified", "no declared HB cadence reference")

    def budget_key(self, lane):
        return _json([_lane(lane), f"{self.slot.binding_id}/g{self.slot.generation}",
                      self.slot.slot_id, self.slot.schedule_version])


@dataclass(frozen=True)
class CardAdmission:
    """Closed execution facts from the authoritative Card port, not row prose."""
    route: str
    routes: tuple
    work: str
    repositories: tuple
    bases: Mapping
    holder: str
    worker_binding: str
    board: str
    priority: int
    row_order: int
    project_active: bool

    def __post_init__(self):
        object.__setattr__(self, "routes", tuple(self.routes))
        object.__setattr__(self, "repositories", tuple(self.repositories))
        object.__setattr__(self, "bases", frozen(self.bases))


def card_admission(card, manifest):
    """Validate the typed execution binding embedded in the shared Card."""
    raw = card.fields.get("admission")
    keys = {"route", "routes", "work", "repositories", "bases", "holder",
            "worker_binding", "board", "priority", "row_order", "project_active"}
    _require(isinstance(raw, Mapping) and set(raw) == keys,
             "card-binding-unresolved", "missing/foreign typed card admission fields")
    _require(all(_token(raw[k]) for k in ("route", "work", "holder", "worker_binding", "board"))
             and type(raw["priority"]) is int and type(raw["row_order"]) is int and
             raw["row_order"] >= 0 and type(raw["project_active"]) is bool,
             "card-binding-unresolved", "invalid execution binding")
    routes, repos, bases = raw["routes"], raw["repositories"], raw["bases"]
    _require(isinstance(routes, (tuple, list)) and routes and
             all(isinstance(r, str) and r in manifest.routes for r in routes) and
             len(set(routes)) == len(routes) and raw["route"] in routes,
             "route-binding-unresolved", "explicit primary/possible routes required")
    _require(isinstance(repos, (tuple, list)) and repos and
             all(isinstance(r, str) and re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", r)
                 for r in repos) and len(set(repos)) == len(repos) and isinstance(bases, Mapping) and
             set(bases) == set(repos) and all(isinstance(v, str) and re.fullmatch("[0-9a-f]{40}", v)
                                             for v in bases.values()),
             "repository-binding-unresolved", "exact repositories and full per-repository bases required")
    return CardAdmission(**raw)


def _pool_for(manifest, route):
    found = [key for key, pool in manifest.pools.items() if route in pool.routes]
    _require(len(found) == 1, "route-binding-unresolved", "route must belong to exactly one pool")
    return found[0]


def _limit(limits, lane):
    entries = [v for k, v in limits.items() if _lane(k) == lane]
    _require(len(entries) == 1, "lane-limit-unresolved", f"no exact pool-local budget for {lane}")
    return entries[0]


def _full(used, limit):
    return limit != "unlimited" and used >= limit


@dataclass(frozen=True)
class AdmissionChoice:
    task: str
    kind: str
    lane: str
    route: str
    pool: str
    holder: ActorKey
    worker_binding: str
    board: str
    repositories: tuple
    bases: Mapping
    attempt: str | None
    instruction: object
    card_digest: str
    source_digest: str
    priority: int
    row_order: int
    relevant_pools: tuple

    def __post_init__(self):
        object.__setattr__(self, "bases", frozen(self.bases))


@dataclass(frozen=True)
class AdmissionPlan:
    snapshot: object
    context: AdmissionContext
    scope: str
    admitted: tuple
    refusals: Mapping
    usage: Mapping
    slot_error: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "refusals", frozen(self.refusals))
        object.__setattr__(self, "usage", frozen(self.usage))

    def choice(self, task=None):
        selected = self.admitted[:1] if task is None else tuple(c for c in self.admitted if c.task == task)
        _require(len(selected) == 1, "admission-refused",
                 "select exactly one admitted task for a single-pool commit")
        choice = selected[0]
        _require(next(c for c in self.admitted if c.pool == choice.pool) == choice,
                 "admission-order", "commit the first proposal in the selected pool")
        return choice


def _candidate(snapshot, context, task):
    state = snapshot.tasks[task]
    card = state.card
    manifest = context.manifest
    if card is None or state.lifecycle != "open":
        raise CapacityRefusal("task-not-open", "no open card")
    if card.location == OWNER_LOCATION or card.fields.get("execution_location") == OWNER_LOCATION:
        raise CapacityRefusal("execution-location", "owner-computer work is not worker-admitted")
    projection = project_holder(state, now=snapshot.identity.observed_at)
    resume = state.phase == "resume-waiting"
    _require(not state.possible_writer and not any(f.blocking and f.task == task for f in snapshot.findings),
             "custody-coverage-unknown", "task has unresolved evidence")
    _require(not any(c.task == task for p in snapshot.allocations.values() for c in p.charges),
             "custody-conflict", "task has a retained allocation charge")
    source_digest = card.source_digest
    if not resume and state.holder is None and ("dispatch_not_before" in card.fields or "dispatch_selection" in card.fields):
        wait = selection_wait(card, snapshot.identity.observed_at)
        _require(wait is None, "selection-wait", wait)
        # Bind the policy to exact replay without changing legacy fingerprints
        # or the source evidence used by condition confirmations.
        source_digest = _hash([source_digest, card.fields.get("dispatch_not_before"),
                               card.fields.get("dispatch_selection")])
    # A released chatless reservation is historical, not a current
    # chatless holder. For a new start the shared READY/unheld facts decide;
    # for resumption use the holder interface's worker eligibility.
    eligible = (projection.worker_eligible and projection.startable and state.readiness == "HELD"
                if resume else state.phase in {"unheld", "released"} and
                state.holder is None and state.readiness == "READY" and card.gate_owner is None)
    _require(eligible, "task-not-ready", state.readiness)
    _require(card.dispatcher == context.tick.dispatcher,
             "dispatcher-binding-unresolved", "task belongs to another dispatcher")
    lane = snapshot.scope.owner(task)
    _require(lane is not None, "scope-owner-ambiguous", "no unique operational lane")
    facts = card_admission(card, manifest)
    _require(facts.project_active, "project-not-active", "project awaits activation")
    if resume:
        _require(state.reservation is not None and state.reservation.data["binding"] is not None
                 and state.holder is not None and state.current_stop is not None and
                 state.instruction is not None and state.attempt is not None,
                 "custody-coverage-unknown", "no exact current resume instruction/worker")
        route_id = state.reservation.data["route"]
        holder, worker_binding = state.holder, state.reservation.data["binding"]
        board = state.instruction.logical_board
        _require(board == facts.board, "custody-coverage-unknown", "instruction/board binding changed")
    else:
        route_id, worker_binding, board = facts.route, facts.worker_binding, facts.board
        holder = resolve_actor(snapshot.actors, facts.holder, snapshot.scope.project_of(task))
        _require(holder is not None and holder != card.dispatcher,
                 "worker-binding-unresolved", "no unique intended worker actor")
    _require(route_id in facts.routes, "route-binding-unresolved", "current route not authorized")
    route = manifest.routes[route_id]
    pool = _pool_for(manifest, route_id)
    _require(route.state != "limited" and route_admits_start(route, snapshot.identity.observed_at),
             "route-unavailable", "route temporarily limited or held")
    requirements = {"write", *("repository:" + r for r in facts.repositories)}
    if len(facts.repositories) > 1:
        requirements.add("multi-repository")
    _require(facts.work in route.allowed_work and requirements <= set(route.capabilities),
             "route-capability", "route cannot perform this exact work/repository set")
    cov = snapshot.coverage.get(board)
    _require(cov is not None and cov.complete,
             "custody-coverage-unknown", "exact task board is not completely observed")
    relevant = tuple(sorted({_pool_for(manifest, r) for r in facts.routes}))
    return AdmissionChoice(task, "resume" if resume else "start", lane, route_id, pool, holder,
                           worker_binding, board, facts.repositories, facts.bases,
                           state.attempt if resume else None, state.instruction if resume else None,
                           card.card_digest, source_digest, facts.priority, facts.row_order, relevant)


def _order(snapshot, choice):
    if choice.kind == "resume":
        event = next((e for e in snapshot.events if e.ref == choice.instruction), None)
        _require(event is not None and event.task == choice.task and event.attempt == choice.attempt,
                 "custody-coverage-unknown", "current instruction not in verified event stream")
        return (0, event.evidence.created_at, event.evidence.native.repository,
                event.evidence.native.issue, event.evidence.native.comment, choice.task)
    policy = snapshot.tasks[choice.task].card.fields.get("dispatch_selection")
    return (1, choice.priority, policy.rank if policy is not None else 0, choice.row_order, choice.task)


def _usage(snapshot, context):
    result = {}
    for key, pool in context.manifest.pools.items():
        observation, projection = snapshot.capacity.get(key), snapshot.allocations.get(key)
        routes = {route: 0 for route in pool.routes}
        lanes = {_lane(lane): 0 for lane in pool.lane_limits}
        complete = (observation is not None and observation.verified and
                    observation.coordinator == pool.coordinator_binding and
                    set(observation.routes) == set(pool.routes) and
                    set(map(_lane, observation.lanes)) == set(lanes) and
                    projection is not None and projection.coverage == "complete")
        total = projection.total_charge if projection is not None else None
        if projection is not None:
            for charge in projection.charges:
                lane = _lane(charge.lane) if charge.lane is not None else None
                if charge.route not in routes or lane not in lanes or charge.pool != key:
                    complete = False
                else:
                    routes[charge.route] += 1
                    lanes[lane] += 1
        used = {lane: (projection.used_starts.get(context.budget_key(lane), 0)
                       if projection is not None and complete else None) for lane in lanes}
        if any(v is not None and (type(v) is not int or v < 0) for v in used.values()):
            complete = False
        result[key] = {"coverage": "complete" if complete else "unknown",
                       "before": total, "projected": total,
                       "active": projection.active if projection is not None else None,
                       "reserved": projection.reserved if projection is not None else None,
                       "unknown": projection.unknown if projection is not None else None,
                       "routes": routes, "lanes": lanes, "starts": used}
    return result


def evaluate_admission(snapshot, slot, scope=None):
    """Pure proposal over TD-7's allocation union, never a new capacity read.

    'slot' is the typed AdmissionContext (manifest plus actual HB slot receipt).
    The proposal is scoped to the verified dispatcher's slot. It can cover
    several lanes if that scope and actor are bound for them.
    """
    context = slot
    scope = canonical_scope(scope or context.tick.scope)
    tasks = snapshot.scope.tasks_for(scope)
    usage = _usage(snapshot, context)
    try:
        context.validate(snapshot, scope)
    except CapacityRefusal as exc:
        return AdmissionPlan(snapshot, context, scope, (), {t: (exc.code,) for t in tasks}, usage, str(exc))
    refused, candidates, admitted = {}, [], []
    for task in sorted(tasks):
        try:
            choice = _candidate(snapshot, context, task)
            candidates.append((_order(snapshot, choice), choice))
        except CapacityRefusal as exc:
            refused[task] = (exc.code,)
    for _, choice in sorted(candidates, key=lambda x: x[0]):
        use = usage[choice.pool]
        pool = context.manifest.pools[choice.pool]
        route = context.manifest.routes[choice.route]
        errors = []
        if use["coverage"] != "complete":
            errors.append("capacity-coverage-unknown")
        if any(snapshot.capacity.get(p) is None or not snapshot.capacity[p].verified
               for p in choice.relevant_pools):
            errors.append("custody-coverage-unknown")
        try:
            lane_limit = _limit(pool.lane_limits, choice.lane)
            start_limit = _limit(pool.new_starts_per_slot, choice.lane)
            if choice.kind == "start" and use["starts"][choice.lane] is not None and _full(
                    use["starts"][choice.lane], start_limit):
                errors.append("new-start-limit")
            if use["projected"] is not None and _full(use["projected"], pool.limit):
                errors.append("shared-cap")
            if _full(use["routes"][choice.route], route.limit):
                errors.append("route-cap")
            if _full(use["lanes"][choice.lane], lane_limit):
                errors.append("lane-cap")
        except (KeyError, CapacityRefusal):
            errors.append("lane-limit-unresolved")
        if errors:
            refused[choice.task] = tuple(dict.fromkeys(errors))
            continue
        admitted.append(choice)
        use["projected"] += 1
        use["routes"][choice.route] += 1
        use["lanes"][choice.lane] += 1
        if choice.kind == "start":
            use["starts"][choice.lane] += 1
    return AdmissionPlan(snapshot, context, scope, tuple(admitted), refused, usage)


def _config_key(manifest):
    return _hash({"path": manifest.path, "routes": manifest.routes, "pools": manifest.pools,
                  "scope": manifest.scope, "bindings": manifest.bindings,
                  "statuses": manifest.statuses, "moves": manifest.moves,
                  "readiness": manifest.readiness, "decision_kinds": manifest.decision_kinds,
                  "forms": sorted((f.board_type, f.event_kind, f.schema, f.formatter)
                                  for f in manifest.forms._forms.values()),
                  "cadence": manifest.other.get("cadence")})


def _slot_key(context):
    return (context.slot.binding_id, context.slot.generation, context.slot.slot_id,
            context.slot.schedule_version, utc(context.slot.scheduled_for),
            context.tick.dispatcher, context.tick.scope, context.tick.evidence,
            utc(context.tick.started_at))


def _plan_key(plan, choice):
    """Exact live selected-pool, task/source, config and frontier preconditions."""
    snap = plan.snapshot
    obs = snap.capacity[choice.pool]
    ident = snap.identity
    return (ident.workspace, ident.repository, ident.run, ident.source_sha, ident.digests,
            _config_key(plan.context.manifest), _slot_key(plan.context), plan.scope,
            obs, snap.allocations[choice.pool], snap.coverage.get(choice.board),
            snap.tasks[choice.task], choice)


@dataclass(frozen=True)
class OperationIds:
    allocation_id: str
    admission_ticket: str
    event_id: str

    @classmethod
    def for_operation(cls, workspace, task, operation_id, kind):
        key = _hash([workspace, task, operation_id])
        return cls("alloc-" + key, "ticket-" + key,
                   ("reserve-" if kind == "start" else "admit-") + key)

    def __post_init__(self):
        _require(all(_token(x) and not any(c.isspace() for c in x) for x in
                     (self.allocation_id, self.admission_ticket, self.event_id)),
                 "operation-identity", "invalid allocation/ticket/event identity")


@dataclass(frozen=True)
class PostBinding:
    """Fresh trusted TD/HB bindings for the one checked event, no raw POST."""
    ports: object
    board: object
    sender: object
    recipient: object


def reservation_note(card):
    """Opaque full note supplied by the authoritative workspace card adapter."""
    note = card.fields.get("claim_note", "") if card is not None else ""
    _require(isinstance(note, str), "card-binding-unresolved", "claim note must be exact text")
    return note


def checked_post_spec(binding, message_type, payload, *, reply_to=None, note=""):
    """Prepare via TD-7's typed port and HB; expose exact safe-send identity.

    The body uses the existing form formatter and HB envelope formatter.
    This is request identity for safe-send's public API, not a board parser.
    """
    from . import boards
    ports, board, sender, to = binding.ports, binding.board, binding.sender, binding.recipient
    from .dispatch_ports import render_dispatch_body
    effect = prepare_dispatch_post(ports, board, message_type, payload, sender,
                    to_role=to.header_role, to_session=to.header_session, reply_to=reply_to,
                    note=note)
    body = render_dispatch_body(ports, message_type, payload, note=note)
    message = boards.BoardMessage(run=board.run, message_id=payload["event_id"],
                  from_role=sender.header_role, from_session=sender.header_session,
                  to_role=to.header_role, to_session=to.header_session,
                  message_type=message_type, reply_to=reply_to, body=body)
    body = boards.format_message(message, extra_types=ports.extra_types)
    marker = "message_id: " + payload["event_id"]
    repo = board.repository.lower()
    poster = sender.provider_author.lower()
    destination = Destination("github", f"/repos/{repo}/issues/{board.root_issue}/comments", poster, poster)
    spec = SendSpec(marker, repo, marker, destination,
                    content_digest(_json({"body": body}).encode("ascii")), marker)
    return effect, spec, body


def _post(plan, choice, receipt, binding):
    state = plan.snapshot.tasks[choice.task]
    _require(isinstance(binding, PostBinding) and binding.board.logical_board == choice.board
             and binding.board.run == plan.snapshot.identity.run and
             binding.sender.key == state.card.dispatcher and binding.recipient.key == choice.holder
             and _config_key(binding.ports.manifest) == _config_key(plan.context.manifest),
             "authority-unresolved", "fresh typed board/sender/recipient binding required")
    if choice.kind == "start":
        kind = "reserved"
        primary = choice.repositories[0]
        data = {"holder": choice.holder.ref, "base": choice.bases[primary], "repository": primary,
                "route": choice.route, "binding": choice.worker_binding,
                "operation_id": receipt.operation_id, "admission_ticket": receipt.admission_ticket}
        attempt, causes, reply = receipt.expected_event_id, [], None
    else:
        kind = "resume-admitted"
        data = {"ticket": receipt.admission_ticket, "operation_id": receipt.operation_id,
                "allocation_id": receipt.allocation_id}
        attempt, reply = choice.attempt, choice.instruction.event_id
        causes = [reply]
    payload = {"version": 1, "event_id": receipt.expected_event_id, "kind": kind,
               "run": plan.snapshot.identity.run, "actor": binding.sender.key.ref,
               "subject": choice.holder.ref, "task": choice.task, "attempt": attempt,
               "causes": causes, "data": data}
    # Forms has no mutable alternate kind registry. Select the unique declared
    # type by its existing public validator; no payload parser is introduced.
    matches = []
    for message_type in sorted(binding.ports.manifest.forms.board_types):
        from .dispatch_events import FormError
        try:
            binding.ports.manifest.forms.validate(message_type, payload)
        except FormError:
            continue
        matches.append(message_type)
    _require(len(matches) == 1, "authority-unresolved", "no unique registered event form")
    note = reservation_note(state.card) if choice.kind == "start" else ""
    return checked_post_spec(binding, matches[0], payload, reply_to=reply, note=note)


@dataclass(frozen=True)
class CommitResult:
    receipt: CapacityReceipt
    replay: bool
    detail: str


def commit_admission(plan, operation_id, capacity_store, *, task=None, ids=None,
                     refresh=None, post_for=None):
    """Serialize a single choice. Never start a worker or resend an old operation.

    refresh() must return a fresh shared DispatchSnapshot and AdmissionContext
    from their trusted registered readers, not the original preview. post_for
    resolves its typed HB binding on that fresh read. TD-3 composes this API
    and the common guard for claims; preview alone confers no authority.
    """
    _require(isinstance(capacity_store, CapacityStore) and callable(refresh) and callable(post_for),
             "capacity-coordinator-unavailable", "verified coordinator and fresh read/post bindings required")
    _require(_token(operation_id) and not any(c.isspace() for c in operation_id),
             "operation-identity", "exact operation ID required")
    choice = plan.choice(task)
    store = capacity_store
    _require(_config_key(plan.context.manifest) == _config_key(store.manifest) and
             plan.snapshot.scope.workspace == store.binding.workspace,
             "stale-admission-plan", "coordinator configuration differs from preview")
    ids = ids or OperationIds.for_operation(store.binding.workspace, choice.task, operation_id, choice.kind)
    _require(isinstance(ids, OperationIds), "operation-identity", "invalid operation identity")
    receipt = CapacityReceipt(operation_id, ids.allocation_id, choice.task, choice.pool, choice.lane,
                choice.route, choice.worker_binding, ids.admission_ticket, ids.event_id, "unknown",
                choice.attempt if choice.kind == "resume" else ids.event_id, expected_board=choice.board)
    budget = plan.context.budget_key(choice.lane)
    identity = {"workspace": store.binding.workspace, "run": plan.snapshot.identity.run,
                "choice": choice, "receipt": receipt, "slot": budget,
                "config": _config_key(plan.context.manifest)}
    note = reservation_note(plan.snapshot.tasks[choice.task].card) if choice.kind == "start" else ""
    if note:
        identity["claim_note"] = note
    fingerprint = _hash(identity)
    with store.guard(choice.task) as guard:
        with store.pool_lock(guard, choice.pool, choice.task):
            existing = store.operation(guard, choice.pool, choice.task, operation_id)
            if existing is not None:
                _require(existing["fingerprint"] == fingerprint, "operation-collision",
                         "same operation has a different immutable request")
                # An exact retry is a read of the durable receipt. Reconciliation
                # is explicit and never calls apply() again here.
                return CommitResult(CapacityReceipt(**existing["receipt"]), True, "existing operation")
            snapshot, context = refresh()
            _require(_config_key(context.manifest) == _config_key(store.manifest),
                     "stale-admission-plan", "fresh coordinator configuration changed")
            fresh = evaluate_admission(snapshot, context, plan.scope)
            new = next((c for c in fresh.admitted if c.task == choice.task), None)
            _require(new is not None and
                     next(c for c in fresh.admitted if c.pool == new.pool) == new and
                     _plan_key(plan, choice) == _plan_key(fresh, new),
                     "stale-admission-plan", "fresh source, slot, frontier, capacity or eligibility changed")
            # Refuse a new operation if task-relevant custody remains uncertain,
            # even if its other route or chatless operation has no visible board event.
            guard.verify(choice.task, snapshot, choice.relevant_pools, resume=choice.kind == "resume")
            for pool, obs in snapshot.capacity.items():
                _require(not any(r.operation_id == operation_id or r.allocation_id == ids.allocation_id
                                 or r.expected_event_id == ids.event_id for r in obs.receipts),
                         "operation-collision", f"identity already exists in {pool}")
            binding = post_for(snapshot, new)
            prepared, spec, _ = _post(fresh, new, receipt, binding)
            # All validation and HB preflight occur before durable intent and POST.
            _require(prepared.needed() is True, "admission-refused", "HB preflight refused")
            _require(store._safe_row(spec.operation_id) is None,
                     "operation-collision", "safe-send operation already exists")
            # Before the first effect there is no positive outcome evidence.
            # Persist the conservative unknown fence at the one allocation
            # revision; exact board visibility/reconciliation moves the charge.
            store._persist(guard, choice.pool, receipt, fingerprint=fingerprint,
                          kind=choice.kind, slot=budget, revision=snapshot.capacity[choice.pool].revision)
            try:
                prepared.apply()
            except Exception:
                # A timeout, exception or missing receipt is never absence.
                # Only safe-send's exact durable no-effect state releases it.
                try:
                    receipt = store.definite_no_effect(guard, receipt, spec)
                except CapacityRefusal:
                    return CommitResult(receipt, False, "POST outcome unknown; reconcile exact operation")
                return CommitResult(receipt, False, "definite no-effect refusal")
            return CommitResult(receipt, False, "POST attempted; await exact event reconciliation")


def plan_to_dict(plan):
    import json
    return {"scope": plan.scope,
            "slot": {"binding": plan.context.slot.binding_id, "slot_id": plan.context.slot.slot_id,
                     "schedule_version": plan.context.slot.schedule_version},
            "admitted": [{"task": c.task, "kind": c.kind, "pool": c.pool, "lane": c.lane,
                          "route": c.route} for c in plan.admitted],
            "refusals": {task: list(reasons) for task, reasons in plan.refusals.items()},
            "usage": {pool: json.loads(_json(use)) for pool, use in plan.usage.items()},
            "slot_error": plan.slot_error}


def render_admission(plan):
    lines = ["Admission preview (no allocation)"]
    for c in plan.admitted:
        lines.append(f"{c.kind.upper()} {c.task} {c.route} ({c.pool})")
    for task, reasons in sorted(plan.refusals.items()):
        lines.append(f"REFUSED {task}: {', '.join(reasons)}")
    for pool, use in sorted(plan.usage.items()):
        before, projected = use["before"], use["projected"]
        if use["coverage"] != "complete":
            lines.append(f"{pool}: capacity unknown (known charge lower bound: {before})")
        else:
            lines.append(f"{pool}: charge {before} -> {projected}")
    return "\n".join(lines) + "\n"
