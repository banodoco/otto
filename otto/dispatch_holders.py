"""Holder-state, route and cadence projections over the TD-7 snapshot (TD-2a).

This module owns the actual next-mover, worker-charge and slot/route
projections: each holder state names its substantive next mover, every
role's slot comes from HB-3's one slot table by reference, a route held
until a time admits no start, and a role-held card with no worker
binding charges zero. It performs no event reduction (TD-7), no
admission ordering or commit (TD-2b) and no schedule installation
(HB-3); it only projects already-reduced task states and refuses to
invent cadence facts HB-3 has not measured.
"""
from dataclasses import dataclass, replace
from datetime import datetime

from .dispatch_types import EventRef, utc

OWNER_LOCATION = "owner-computer"


def _field(row, name, default=None):
    if row is None:
        return default
    if isinstance(row, dict):
        return row.get(name, default)
    return getattr(row, name, default)


def _instant(value):
    return utc(value) if value is not None else None


@dataclass(frozen=True)
class WriterReceipt:
    """Display metadata only. Execution binds to the original reservation."""
    started: EventRef
    started_at: datetime
    last_activity_at: datetime
    chat: str
    reported_base: str
    corrected_by: EventRef | None = None


@dataclass(frozen=True)
class HolderProjection:
    task: str
    state: str
    lifecycle: str
    holder: object | None
    attempt: str | None
    next_mover: object | None
    writer_charge: int
    charge_component: str | None
    worker_eligible: bool
    startable: bool
    permitted_worker_action: bool = False
    route_held_until: object | None = None
    allocation_unknown_reason: str | None = None
    writer_receipt: WriterReceipt | None = None


def route_admits_start(route, now):
    """A route held until an exact UTC instant admits no start before it."""
    if route is None:
        return True
    if _field(route, "state") == "held-until":
        until = _instant(_field(route, "until"))
        return until is None or _instant(now) >= until
    return True


def pool_lane_limit(pool, lane):
    """Explicit pool-local lane limit; a missing entry is a parser error upstream."""
    return _lane_entry(pool, "lane_limits", lane)


def pool_new_starts(pool, lane):
    """Explicit pool-local per-slot new-start limit for one canonical lane."""
    return _lane_entry(pool, "new_starts_per_slot", lane)


def _lane_entry(pool, name, lane):
    entries = _field(pool, name, {}) or {}
    for key in (lane, lane if lane.startswith("lane:") else "lane:" + lane):
        if key in entries:
            return entries[key]
    raise KeyError(f"pool {_field(pool, 'id')!r} declares no {name} entry for lane {lane!r}")


def is_stale(*, last_activity_at, now, stale_after_seconds,
             last_push_at=None, push_repositories=(), recorded_repositories=()):
    """Quiet-worker classification from a configured threshold, never a constant.

    A verified recent push in a recorded code repository keeps a quiet
    chat active; activity or push evidence older than the configured
    threshold (or a push outside every recorded repository) does not.
    """
    from datetime import timedelta
    now = _instant(now)
    threshold = timedelta(seconds=stale_after_seconds)
    activity = _instant(last_activity_at)
    if activity is not None and now - activity <= threshold:
        return False
    push = _instant(last_push_at)
    if push is not None and now - push <= threshold:
        recorded = set(recorded_repositories)
        if not recorded or recorded.intersection(push_repositories):
            return False
    return True


def project_holder(state, *, route=None, now=None, quiet=None):
    """Project one TD-7 ``TaskState`` to its TD-2a holder projection.

    ``holder`` is custody with its attempt; ``next_mover`` is the
    substantive mover. A release ends custody (holder clears, charge
    falls to zero) while the open task keeps the dispatcher, or its
    explicit gate owner, as next mover; only a terminal task has no
    mover. ``quiet`` optionally carries HB-4-style activity evidence
    (``last_activity_at``, ``stale_after_seconds``, push fields) for the
    stale reclassification.
    """
    card = state.card
    lifecycle = state.lifecycle
    phase = state.phase
    binding = None
    if state.reservation is not None:
        binding = state.reservation.data.get("binding")
    chatless = state.reservation is not None and binding is None
    location = getattr(card, "location", None) if card else None
    if card is not None and not location:
        location = (card.fields or {}).get("execution_location")
    owner_only = location == OWNER_LOCATION
    gate_owner = getattr(card, "gate_owner", None) if card else None
    dispatcher = getattr(card, "dispatcher", None) if card else None

    if lifecycle == "done":
        return HolderProjection(state.task, "done", lifecycle, None, None, None,
                                0, None, False, False)
    held_until = None
    admits = True
    if route is not None and _field(route, "state") == "held-until":
        held_until = _instant(_field(route, "until"))
        admits = now is None or _instant(now) >= held_until

    shown = phase
    if quiet and phase == "active" and is_stale(
            last_activity_at=quiet.get("last_activity_at"), now=quiet.get("now", now),
            stale_after_seconds=quiet["stale_after_seconds"],
            last_push_at=quiet.get("last_push_at"),
            push_repositories=quiet.get("push_repositories", ()),
            recorded_repositories=quiet.get("recorded_repositories", ())):
        shown = "stale"

    if owner_only:
        mover = gate_owner or state.next_mover
        return HolderProjection(state.task, shown, lifecycle, state.holder, state.attempt,
                                mover, 0, None, False, False,
                                route_held_until=held_until)
    if chatless:
        return HolderProjection(state.task, shown, lifecycle, state.holder, state.attempt,
                                state.holder, 0, None, False, False,
                                route_held_until=held_until)
    if phase in ("unheld", "released", "resume-waiting"):
        mover = gate_owner or dispatcher or state.next_mover
        startable = gate_owner is None and admits and lifecycle == "open"
        # Resume-waiting retains the worker's custody; unheld/released hold none.
        holder = state.holder if phase == "resume-waiting" else None
        attempt = state.attempt if phase == "resume-waiting" else None
        return HolderProjection(state.task, shown, lifecycle, holder, attempt, mover,
                                0, None, startable and gate_owner is None, startable,
                                route_held_until=held_until)
    if phase in ("blocked", "proof"):
        mover = state.next_mover
        if state.possible_writer:
            return HolderProjection(state.task, shown, lifecycle, state.holder,
                                    state.attempt, mover, 1, "unknown", False, False,
                                    route_held_until=held_until,
                                    allocation_unknown_reason=state.allocation_unknown_reason)
        return HolderProjection(state.task, shown, lifecycle, state.holder, state.attempt,
                                mover, 0, None, False, False, route_held_until=held_until)
    if phase == "resume-admitted":
        return HolderProjection(state.task, shown, lifecycle, state.holder, state.attempt,
                                state.holder, 1, "reserved", False, False,
                                permitted_worker_action=True, route_held_until=held_until)
    if phase in ("unstarted", "active", "stale", "nudged"):
        component = "reserved" if phase == "unstarted" else "active"
        return HolderProjection(state.task, shown, lifecycle, state.holder, state.attempt,
                                state.holder, 1, component, False, False,
                                permitted_worker_action=phase != "unstarted",
                                route_held_until=held_until)
    return HolderProjection(state.task, shown, lifecycle, state.holder, state.attempt,
                            state.next_mover, state.writer_charge, state.charge_component,
                            False, False, route_held_until=held_until,
                            allocation_unknown_reason=state.allocation_unknown_reason)


def _writer_receipts(snapshot):
    """Use only the first verified start and accepted progress for activity."""
    receipts = {}
    for event in snapshot.events:
        state = snapshot.tasks.get(event.task)
        if (state is None or state.lifecycle != "open" or state.holder is None
                or state.attempt != event.attempt):
            continue
        if event.kind == "started" and event.ref == state.started:
            correction = state.writer_correction
            display = correction or event
            receipts[event.task] = WriterReceipt(
                event.ref, event.evidence.created_at, event.evidence.created_at,
                display.data["chat"], display.data["base"], correction.ref if correction else None)
        elif event.kind == "progress" and event.task in receipts:
            receipts[event.task] = replace(receipts[event.task], last_activity_at=event.evidence.created_at)
    return receipts


def project_snapshot(snapshot, *, routes=None, now=None, quiet_by_task=None):
    """Project every snapshot task; consumers share this one charge read."""
    routes = routes or {}
    quiet_by_task = quiet_by_task or {}
    projections = []
    receipts = _writer_receipts(snapshot)
    for task in sorted(snapshot.tasks):
        state = snapshot.tasks[task]
        route = None
        if state.reservation is not None:
            route = routes.get(state.reservation.data.get("route"))
        receipt = receipts.get(task)
        quiet = quiet_by_task.get(task)
        if quiet and receipt:
            prior = _instant(quiet.get("last_activity_at"))
            if prior is None or prior < receipt.last_activity_at:
                quiet = {**quiet, "last_activity_at": receipt.last_activity_at}
        projection = project_holder(state, route=route, now=now, quiet=quiet)
        projections.append(replace(projection, writer_receipt=receipt))
    return tuple(projections)


def charge_totals(projections):
    totals = {"active": 0, "reserved": 0, "unknown": 0}
    for projection in projections:
        if projection.charge_component in totals and projection.writer_charge:
            totals[projection.charge_component] += 1
    totals["total"] = sum(totals.values())
    return totals


@dataclass(frozen=True)
class ReplacementDecision:
    action: str
    replacement_started: bool
    reason: str | None
    old_charge_retained: bool


class LimitedStreak:
    """Consecutive *served* limited ticks on distinct declared slots.

    An unserved slot advances no streak: only the first receipt for one
    ``(binding, slot_id, schedule_version)`` identity counts, and elapsed
    time alone never does. One served limit waits one tick; the second
    consecutive served limit proposes replacement, which starts only
    with confirmed custody transfer onto a declared compatible fallback
    route that admits starts.
    """

    def __init__(self):
        self._seen = set()
        self.streak = 0

    def observe(self, identity, *, limited):
        if identity in self._seen:
            return self.decision()
        self._seen.add(identity)
        self.streak = self.streak + 1 if limited else 0
        return self.decision()

    def decision(self):
        if self.streak >= 2:
            return "replacement-decision"
        if self.streak == 1:
            return "wait-one-tick"
        return "serve"

    def replacement(self, *, fallback_route, work, custody_transfer, now):
        if self.streak < 2:
            return ReplacementDecision(self.decision(), False, None, True)
        compatible = fallback_route is not None and work in (
            _field(fallback_route, "allowed_work") or ())
        if not custody_transfer:
            return ReplacementDecision("replacement-decision", False,
                                       "custody-unconfirmed", True)
        if not compatible:
            return ReplacementDecision("replacement-decision", False,
                                       "fallback-incompatible", True)
        if not route_admits_start(fallback_route, now):
            return ReplacementDecision("replacement-decision", False,
                                       "fallback-held", True)
        return ReplacementDecision("replacement-decision", True, None, True)


def _slot_identity(slot):
    binding = _field(slot, "binding_id") or _field(slot, "binding")
    slot_id = _field(slot, "slot_id")
    version = _field(slot, "schedule_version")
    if slot_id is not None:
        return (binding, slot_id, version)
    return (binding, _field(slot, "scheduled_for"), version)


def count_served_slots(receipts):
    """Distinct served ``(binding, slot_id, schedule_version)`` receipts.

    A late tick serves its declared slot (wall-clock matching never
    discards it) and a duplicate receipt for the same identity adds
    nothing. This is receipt evidence only; it never satisfies a due
    rule (see ``elapsed_opportunities``).
    """
    return len({_slot_identity(receipt) for receipt in receipts})


def elapsed_opportunities(slots, *, since, observe_at):
    """Distinct declared slots elapsed after ``since`` by ``observe_at``.

    A slot counts once its ``latest_expected`` (scheduled start plus
    HB-3's measured expected delay) is at or before the observation
    time, whether or not any tick was served. Unknown schedule evidence
    (a slot with no ``latest_expected``) leaves the count unknown
    (``None``), never zero-as-healthy.
    """
    since, observe_at = _instant(since), _instant(observe_at)
    counted, seen = 0, set()
    for slot in slots:
        scheduled = _instant(_field(slot, "scheduled_for") or _field(slot, "due"))
        if scheduled is None or scheduled <= since:
            continue
        latest = _field(slot, "latest_expected")
        if latest is None:
            return None
        identity = _slot_identity(slot)
        if identity in seen:
            continue
        seen.add(identity)
        if _instant(latest) <= observe_at:
            counted += 1
    return counted


def two_slot_obligation_open(elapsed, *, required=2):
    """Whether a ``required``-opportunity due rule is met; unknown stays unknown."""
    if elapsed is None:
        return None
    return elapsed >= required
