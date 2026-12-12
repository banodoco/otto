"""Recheck a committed worker admission at launch and before permitting edits."""
from contextlib import contextmanager
from dataclasses import replace

from .dispatch_admission import (
    AdmissionContext, AdmissionPlan, _config_key, OperationIds, commit_admission, evaluate_admission,
)
from .dispatch_capacity import CapacityRefusal, CapacityStore, _exact_board_receipt, _require, _token
from .dispatch_types import AllocationCharge, CapacityReceipt, DispatchSnapshot


def _committed_choice(store, plan, receipt):
    choice = plan.choice(receipt.task)
    _require(choice.kind == "start" and receipt.outcome == "confirmed" and
             receipt.attempt == receipt.expected_event_id and receipt.verified_event_link and
             plan.snapshot.scope.workspace == store.binding.workspace and
             plan == evaluate_admission(plan.snapshot, plan.context, plan.scope),
             "admission-refused", "expected the original plan and a confirmed start")
    # Admission owns the exact operation fingerprint, including any optional
    # claim notes. Only its durable replay path is allowed here. A missing
    # operation calls refresh before any intent or POST and must fail closed.
    def refuse_new(*_):
        raise CapacityRefusal("stale-admission-plan", "no committed worker claim")

    ids = OperationIds(receipt.allocation_id, receipt.admission_ticket, receipt.expected_event_id)
    result = commit_admission(plan, receipt.operation_id, store, task=choice.task, ids=ids,
                              refresh=refuse_new, post_for=refuse_new)
    _require(result.replay and result.receipt == receipt,
             "stale-admission-plan", "no exact confirmed admission for this worker")
    return choice


def _current_worker(store, plan, choice, receipt, snapshot, context, started, launch_receipt):
    task, prior = choice.task, plan.snapshot
    context.validate(snapshot, plan.scope)
    _require(context.slot == plan.context.slot and context.tick == plan.context.tick and
             _config_key(context.manifest) == _config_key(plan.context.manifest) ==
             _config_key(store.manifest) and
             snapshot.identity.observed_at >= prior.identity.observed_at and
             replace(snapshot.identity, observed_at=prior.identity.observed_at) == prior.identity and
             snapshot.scope.owner(task) == choice.lane and task in snapshot.scope.tasks_for(plan.scope),
             "stale-admission-plan", "source, configuration, dispatcher slot or scope changed")

    project = snapshot.scope.project_of(task)
    for key in (context.tick.dispatcher, choice.holder):
        original = [a for a in prior.actors if a.key == key and project in a.scopes]
        current = [a for a in snapshot.actors if a.key == key and project in a.scopes]
        _require(len(current) == 1 and current == original,
                 "authority-unresolved", "dispatcher or worker binding changed")
    state = store._held_state(task, snapshot, choice.holder, receipt.attempt, transfer=False)
    reservation = state.reservation
    _, _, events = store._held_coverage(task, snapshot, state, choice.relevant_pools, reservation.ref)
    primary = choice.repositories[0]
    _require(state.lifecycle == "open" and state.readiness == "HELD" and
             state.card == prior.tasks[task].card and
             all(d in snapshot.tasks and snapshot.tasks[d].lifecycle == "done"
                 for d in state.card.dependencies) and
             not any(f.blocking and f.task is None and f.board is None for f in snapshot.findings) and
             reservation.actor == state.card.dispatcher == context.tick.dispatcher and
             reservation.ref.logical_board == choice.board and
             reservation.data["repository"] == primary and
             reservation.data["base"] == choice.bases[primary] and
             reservation.data["route"] == choice.route and
             reservation.data["binding"] == choice.worker_binding and
             state.allocation_event == reservation.ref,
             "custody-conflict", "worker reservation no longer matches the admitted card")
    send = store._safe_row("message_id: " + reservation.event_id)
    _require(send is not None and send.state in {"attempted", "confirmed"} and
             _exact_board_receipt(send, reservation),
             "custody-conflict", "reservation differs from the original checked board post")

    component = "active" if started else "reserved"
    charges = [c for pool in snapshot.allocations.values() for c in pool.charges if c.task == task]
    _require(all(p in snapshot.allocations and snapshot.allocations[p].coverage == "complete"
                 for p in choice.relevant_pools) and
             charges == [AllocationCharge(receipt.allocation_id, task, receipt.attempt, choice.pool,
                                          choice.lane, choice.route, component, (receipt,))] and
             state.phase == ("active" if started else "unstarted") and
             state.writer_charge == 1 and state.charge_component == component,
             "custody-conflict", "expected one current " + component + " worker charge")
    starts = [e for e in events if e.kind == "started" and e.attempt == receipt.attempt]
    if started:
        _require(len(starts) == 1 and starts[0].ref == state.started and
                 starts[0].ref.logical_board == choice.board and
                 starts[0].causes == (reservation.ref,) and
                 starts[0].data["binding"] == choice.worker_binding and
                 starts[0].data["base"] == choice.bases[primary] and
                 starts[0].data["launch_receipt"] == launch_receipt,
                 "start-mismatch", "no matching verified start for this launch")
    else:
        _require(not starts and state.started is None, "start-conflict", "attempt already started")


@contextmanager
def confirmed_worker(store, plan, receipt, *, refresh, started=False, launch_receipt=None):
    """Hold shared task custody through one launch or post-start authorization.

    Supply the original trusted admission plan. As for commit_admission,
    refresh must read the trusted current snapshot and served tick.
    The caller owns durable launch deduplication and must not
    reacquire this task guard inside the block. Resume admission does not prove
    a new launch and cannot be used here.
    """
    _require(isinstance(store, CapacityStore) and isinstance(plan, AdmissionPlan) and
             isinstance(plan.snapshot, DispatchSnapshot) and isinstance(plan.context, AdmissionContext) and
             isinstance(receipt, CapacityReceipt) and callable(refresh) and type(started) is bool and
             (_token(launch_receipt) if started else launch_receipt is None),
             "admission-refused", "verified coordinator, admission and launch phase required")
    choice = _committed_choice(store, plan, receipt)
    with store.guard(receipt.task) as guard:
        # Recheck the allocation under the guard that spans the handoff.
        with store.pool_lock(guard, choice.pool, choice.task):
            row = store.operation(guard, choice.pool, choice.task, receipt.operation_id)
            _require(row is not None and row["kind"] == choice.kind and
                     row["slot"] == plan.context.budget_key(choice.lane) and
                     CapacityReceipt(**row["receipt"]) == receipt,
                     "custody-conflict", "allocation changed after replay")
        snapshot, context = refresh()
        _require(isinstance(snapshot, DispatchSnapshot) and isinstance(context, AdmissionContext),
                 "custody-coverage-unknown", "fresh dispatch snapshot and context required")
        _current_worker(store, plan, choice, receipt, snapshot, context, started, launch_receipt)
        yield choice
