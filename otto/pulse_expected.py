"""Read-only comparison of admitted dispatches with independent execution evidence.

The dispatcher source owns the inventory and its completeness. It keeps an
admitted expectation's ID, issuance and original due time through retries,
handoffs and revised estimates. A binding identifies one current attempt. The
source retains missed obligations and their verified recovery evidence, even
when a receipt leaves the active inventory.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
from typing import Literal

from .core import tool_readiness
from .core.dispatch_vocabulary import canonical_task
from .core.tool_readiness import MAX_TEXT, TOOL_READINESS_MAX_AGE, ToolReadiness


DispatchBlocker = Literal['admission_busy', 'missing_grant', 'no_worker', 'schedule_disabled', 'permit_expired', 'dirty_checkout',
                          'missed_handoff', 'stale_reservation', 'retained_receipt']
DispatchState = Literal['pending', 'held', 'unknown', 'open', 'running', 'recovered']

_BLOCKERS: dict[DispatchBlocker, tuple[str, str]] = {
    'admission_busy': ('The expected pass deferred on a busy admission lock',
                       'Check the owning pass and verify that the expected task starts and progresses'),
    'missing_grant': ('Eligible work lacks a dispatch grant',
                      'Confirm eligibility and request the appropriate authorization'),
    'no_worker': ('No worker is assigned', 'Arrange a worker and verify the start and progress'),
    'schedule_disabled': ('The dispatch schedule is disabled',
                          'Restore or replace the schedule and verify the start and progress'),
    'permit_expired': ('The launch permit has expired',
                       'Resolve the permit and verify the start and progress'),
    'dirty_checkout': ('The dispatch checkout is dirty',
                       'Reconcile the checkout and verify the start and progress'),
    'missed_handoff': ('The dispatch handoff was missed',
                       'Complete the handoff and verify the start and progress'),
    'stale_reservation': ('A stale reservation prevents dispatch',
                          'Reconcile the reservation and verify the start and progress'),
    'retained_receipt': ('A retained receipt prevents retry',
                         'Reconcile and archive the receipt, then verify the retry and progress'),
}


def _time(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def _check_identity(expectation_id, scope, run, repo):
    canonical_task(scope)
    if not expectation_id.strip() or not run.strip() or not re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
        raise ValueError('expected a dispatch ID, run and qualified repository')


@dataclass(frozen=True)
class ExpectedDispatch:
    expectation_id: str
    scope: str
    run: str
    repo: str
    dispatcher: str
    issued_at: datetime
    due_at: datetime
    binding: str = ''
    eligible: bool = True
    hold_reason: str = ''
    blocker: DispatchBlocker | None = None
    refs: tuple[str, ...] = ()
    hold_until: datetime | None = None
    dispatcher_actor: str = ''
    binding_actor: str = ''
    missed_at: datetime | None = None
    # Recorder-only state. Recheck both immutable receipts on every read.
    settled: bool = False
    observed: bool = True

    def __post_init__(self):
        _check_identity(self.expectation_id, self.scope, self.run, self.repo)
        if not self.dispatcher.strip():
            raise ValueError('expected a named dispatcher')
        if not _time(self.issued_at) or not _time(self.due_at) or self.due_at < self.issued_at:
            raise ValueError('expected timezone-aware issuance and original due time in order')
        if self.hold_until is not None and (not _time(self.hold_until)
                                            or self.hold_until <= self.issued_at):
            raise ValueError('expected a timezone-aware hold expiry after issuance')
        if self.missed_at is not None and (not _time(self.missed_at) or self.missed_at < self.due_at):
            raise ValueError('expected a timezone-aware missed-dispatch observation on or after the due time')
        if self.blocker is not None and self.blocker not in _BLOCKERS:
            raise ValueError('unknown dispatch blocker')


@dataclass(frozen=True)
class DispatchEvidence:
    """An authenticated observation of a concrete start or progress event."""

    expectation_id: str
    scope: str
    run: str
    repo: str
    binding: str
    actor: str
    observed_at: datetime
    kind: Literal['start', 'progress']
    ref: str

    def __post_init__(self):
        _check_identity(self.expectation_id, self.scope, self.run, self.repo)
        if (not self.binding.strip() or not self.actor.strip() or not self.ref.strip()
                or not _time(self.observed_at) or self.kind not in ('start', 'progress')):
            raise ValueError('expected the attempt, observer, time, kind and receipt of dispatch evidence')


@dataclass(frozen=True)
class HostObservation:
    """The dispatcher's host, observed by the source itself: reachable and running, and
    nothing more. It says nothing about any task, so it never recovers one.

    ``tool_readiness`` is the *other* question about the same host — whether the
    worker tooling on it was usable — carried beside it and never inside it:
    :func:`host_healthy` reads reachability alone, :func:`tool_ready` reads the
    record alone, and neither one can answer for the other.
    """

    host: str
    observed_at: datetime
    reachable: bool | None
    running: bool | None
    tool_readiness: ToolReadiness | None = None

    def __post_init__(self):
        if (not self.host.strip() or not _time(self.observed_at)
                or not all(value is None or isinstance(value, bool)
                           for value in (self.reachable, self.running))):
            raise ValueError('expected a named host, a timezone-aware time and boolean or unobserved '
                             'reachable and running')
        if self.tool_readiness is not None and not isinstance(self.tool_readiness, ToolReadiness):
            raise ValueError('expected the host\'s tool readiness as its bounded record, or nothing')


@dataclass(frozen=True)
class HostState:
    """The two independent answers about one host, at one instant.

    ``reachable`` is the host being up; ``tool_ready`` is its worker tooling
    being usable — ``True``, ``False`` for a proven fault, ``None`` when the
    proof is missing or stale. A reachable host with unusable tooling reads
    ``(True, False)`` and carries the ``fault`` that names what to fix.
    """

    reachable: bool | None
    tool_ready: bool | None
    fault: str | None
    checked_at: datetime | None


@dataclass(frozen=True)
class ExpectedDispatchSnapshot:
    """The source attests coverage through observed_at and a freshness bound.

    Completeness includes both expected dispatches and visibility into actual
    execution. The caller supplies verifier identities from a trusted binding,
    separately from the contents of the dispatcher's status and receipts.
    """

    observed_at: datetime
    valid_until: datetime
    complete: bool
    expectations: tuple[ExpectedDispatch, ...] = ()
    evidence: tuple[DispatchEvidence, ...] = ()
    trusted_verifiers: frozenset[str] = frozenset()
    host: HostObservation | None = None

    def __post_init__(self):
        if not _time(self.observed_at) or not _time(self.valid_until) or self.valid_until < self.observed_at:
            raise ValueError('expected timezone-aware snapshot observation and expiry times in order')


@dataclass(frozen=True)
class ExpectedDispatchFinding:
    expectation_id: str
    scope: str
    run: str
    repo: str
    dispatcher: str
    binding: str
    issued_at: datetime
    due_at: datetime
    state: DispatchState
    reason: str
    action: str
    refs: tuple[str, ...]
    open: bool
    progress_ref: str = ''
    progress_at: datetime | None = None
    missed_at: datetime | None = None
    hold_until: datetime | None = None
    #: The independently witnessed start, even while a blocker is still active.
    start_ref: str = ''


def _identity(item):
    return item.repo.casefold(), item.run, item.scope, item.expectation_id


def _covered(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime) -> bool:
    """A missing, incomplete, stale or contradictory read cannot warrant absence."""
    if snapshot is None or snapshot.complete is not True:
        return False
    if not snapshot.observed_at <= end <= snapshot.valid_until:
        return False
    identities = {_identity(item) for item in snapshot.expectations}
    return len(identities) == len(snapshot.expectations) and all(
        item.issued_at <= snapshot.observed_at
        and (item.missed_at is None or item.missed_at <= snapshot.observed_at)
        for item in snapshot.expectations)


def _observed_host(snapshot: ExpectedDispatchSnapshot | None, end: datetime) -> HostObservation | None:
    """The host observation, while it still holds at ``end``."""
    host = snapshot.host if snapshot else None
    if host is None or not host.observed_at <= end <= snapshot.valid_until:
        return None
    return host


def host_reachable(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime) -> bool | None:
    """Whether the host the source observed was reachable and running at ``end``.

    ``None`` when no host was observed, the observation came after ``end`` or the
    snapshot no longer holds at ``end``: an unknown host is not a healthy one.
    Reachability says nothing about the host's tooling — that is
    :func:`tool_ready` — and nothing about any task.
    """
    host = _observed_host(snapshot, end)
    return None if host is None else _up(host)


def _up(host: HostObservation) -> bool | None:
    """Up only when both facts were observed true; down on any observed false.

    A fact the source did not observe (``None``) is unknown, never inherited from an
    earlier pass: ``True`` needs both, ``False`` needs only one observed false.
    """
    if host.reachable is False or host.running is False:
        return False
    return True if host.reachable is True and host.running is True else None


def host_healthy(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime) -> bool | None:
    """The reachability answer, under the name the Pulse document already carries.

    Untouched by tool readiness: a healthy host with a stalled or missed dispatch
    is still stalled or missed, and a healthy host whose tooling failed is still
    a healthy host with a *separate* fault :func:`host_tooling_fault` names.
    """
    return host_reachable(snapshot, end=end)


def tool_ready(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime,
               max_age: timedelta = TOOL_READINESS_MAX_AGE) -> bool | None:
    """Whether the host's worker tooling was *proven* usable at ``end``.

    ``True`` only for a ``ready`` record whose sender is not unready and whose
    observed pin matches the declared one. ``False`` for an explicit failure —
    ``status == "failed"`` or ``sender_ready is False`` — which no reachable host
    and no green launch may clear. ``None`` for a missing, stale, future-dated or
    undated record: absent proof is unknown, never healthy.
    """
    return host_state(snapshot, end=end, max_age=max_age).tool_ready


def host_tooling(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime,
                 max_age: timedelta = TOOL_READINESS_MAX_AGE) -> str | None:
    """The tooling on the observed host as one word: ``ready``, ``failed`` or
    ``unknown``, and ``None`` when the observation carried no readiness record.

    ``None`` is not ``unknown``: a host nobody asked about is one no reader may call
    unready, while an asked-about host with a missing, stale or undated record is
    ``unknown`` and never ``ready``. Reachability is a different question, answered
    by :func:`host_healthy`; a ``failed`` word here leaves it ``True``.
    """
    host = _observed_host(snapshot, end)
    if host is None or host.tool_readiness is None:
        return None
    return tool_readiness.classify(host.tool_readiness, end=end, max_age=max_age)


def host_tooling_fault(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime,
                       max_age: timedelta = TOOL_READINESS_MAX_AGE) -> str | None:
    """The bounded, actionable fault on the host's tooling, or ``None``.

    Only a *proven* failure produces one, so the fault survives every later
    observation that carries no fresh readiness proof of its own.
    """
    return host_state(snapshot, end=end, max_age=max_age).fault


def host_state(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime,
               max_age: timedelta = TOOL_READINESS_MAX_AGE) -> HostState:
    """Both host answers at once, so no caller can read one as the other."""
    host = _observed_host(snapshot, end)
    if host is None:
        return HostState(None, None, None, None)
    record = host.tool_readiness
    state = tool_readiness.classify(record, end=end, max_age=max_age)
    return HostState(
        _up(host),
        True if state == 'ready' else False if state == 'failed' else None,
        tool_readiness.fault_message(record, host=host.host) if state == 'failed' else None,
        record.checked_at if record is not None else None)


def expected_dispatch_visibility(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime) -> bool:
    return _covered(snapshot, end=end) and all(
        item.observed or item.settled for item in snapshot.expectations)


def _principal(actor):
    return actor.strip().casefold().removeprefix('@').removeprefix('app/').removesuffix('[bot]')


def _execution(item, evidence, *, trusted, observed_at):
    principals = {_principal(actor) for actor in
                  (item.dispatcher, item.dispatcher_actor, item.binding, item.binding_actor)}
    verifiers = trusted - principals
    matching = [event for event in evidence
                if event.binding == item.binding
                and _principal(event.actor) in verifiers
                and item.issued_at <= event.observed_at <= observed_at]
    starts = sorted((event for event in matching if event.kind == 'start'),
                    key=lambda event: (event.observed_at, event.ref))
    if not starts:
        return None, None
    progress_events = sorted((event for event in matching if event.kind == 'progress'),
                             key=lambda event: (event.observed_at, event.ref))
    for progress in progress_events:
        for start in starts:
            if (start.observed_at <= progress.observed_at and start.ref != progress.ref
                    and (not item.missed_at or progress.observed_at >= item.missed_at)):
                return start, progress
    return starts[0], None


def _finding(item, *, state, reason, action='', open=False, start=None, progress=None, missed_at=None):
    refs = tuple(dict.fromkeys((*item.refs, *(event.ref for event in (start, progress) if event))))
    return ExpectedDispatchFinding(
        item.expectation_id, item.scope, item.run, item.repo, item.dispatcher, item.binding,
        item.issued_at, item.due_at, state, reason, action, refs, open,
        progress.ref if progress else '', progress.observed_at if progress else None,
        item.missed_at or missed_at, item.hold_until if state == 'held' else None,
        start.ref if start else '')


def _tooling(action, fault):
    """The action a caller can actually take first, when the host's tooling is the cause."""
    return action if not fault else f'{fault.rstrip(".")}. {action}'[:MAX_TEXT]


def _assess(item, *, end, observed_at, visible, evidence, trusted, tooling=None):
    due = item.due_at <= end
    start, progress = (None, None)
    visible = visible and item.observed
    if visible or item.settled:
        start, progress = _execution(item, evidence, trusted=trusted, observed_at=observed_at)
    if progress:
        late = item.due_at if start.observed_at > item.due_at else None
        return _finding(item, state='recovered', reason='Verified start and progress for the expected dispatch',
                        start=start, progress=progress, missed_at=late)
    if visible and item.hold_reason.strip() and item.refs and item.hold_until and end < item.hold_until:
        return _finding(item, state='held', reason=item.hold_reason,
                        action=f'Recheck the intentional hold at {item.hold_until.isoformat()}', open=due,
                        start=start)
    if not due:
        return _finding(item, state='pending', reason='The expected start is still in the future',
                        start=start)
    if not visible or observed_at < item.due_at:
        cause = f'. Last observed: {_BLOCKERS[item.blocker][0]}' if item.blocker else ''
        return _finding(item, state='unknown', reason='Current dispatch or execution evidence is missing' + cause,
                        action=_tooling('Verify the expected dispatch and its execution evidence', tooling),
                        open=True, start=start)
    missed_at = observed_at if start is None else item.due_at if start.observed_at > item.due_at else None
    if start and not item.blocker:
        return _finding(item, state='running', reason='Verified start is awaiting verified progress',
                        action=_tooling('Verify progress on the current attempt', tooling), start=start,
                        open=item.missed_at is not None or missed_at is not None, missed_at=missed_at)
    blocker = item.blocker or ('no_worker' if not item.binding else None)
    reason, action = (_BLOCKERS[blocker] if blocker else
                      ('No verified start for the expected dispatch', 'Verify the start and progress'))
    return _finding(item, state='open', reason=reason, action=_tooling(action, tooling), open=True,
                    start=start, missed_at=missed_at or observed_at)


def reduce_expected_dispatches(snapshot: ExpectedDispatchSnapshot | None, *,
                               end: datetime) -> tuple[ExpectedDispatchFinding, ...]:
    """Project durable, task-scoped expectations at the given instant."""
    if snapshot is None or snapshot.observed_at > end:
        return ()
    visible = _covered(snapshot, end=end)
    trusted = {_principal(actor) for actor in snapshot.trusted_verifiers} - {''}
    tooling = host_tooling_fault(snapshot, end=end)
    evidence = defaultdict(list)
    for event in snapshot.evidence:
        evidence[_identity(event)].append(event)
    findings = []
    shown = set()
    for item in sorted(snapshot.expectations, key=lambda item: (item.due_at, _identity(item))):
        ident = _identity(item)
        if not item.eligible or item.issued_at > end or ident in shown:
            continue
        shown.add(ident)
        findings.append(_assess(item, end=end, observed_at=snapshot.observed_at,
                                visible=visible, tooling=tooling,
                                evidence=evidence[ident], trusted=trusted))
    return tuple(findings)
