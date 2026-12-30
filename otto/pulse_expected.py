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
from datetime import datetime
import re
from typing import Literal

from .core.dispatch_vocabulary import canonical_task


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
    nothing more. It says nothing about any task, so it never recovers one."""

    host: str
    observed_at: datetime
    reachable: bool
    running: bool

    def __post_init__(self):
        if (not self.host.strip() or not _time(self.observed_at)
                or not isinstance(self.reachable, bool) or not isinstance(self.running, bool)):
            raise ValueError('expected a named host, a timezone-aware time and boolean reachable and running')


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


def host_healthy(snapshot: ExpectedDispatchSnapshot | None, *, end: datetime) -> bool | None:
    """Whether the host the source observed was reachable and running at ``end``.

    ``None`` when no host was observed, the observation came after ``end`` or the
    snapshot no longer holds at ``end``: an unknown host is not a healthy one. This reads
    no task, finding or evidence, and no task, finding or evidence reads it: a healthy
    host with a stalled or missed dispatch is still stalled or missed.
    """
    host = snapshot.host if snapshot else None
    if host is None or not host.observed_at <= end <= snapshot.valid_until:
        return None
    return host.reachable and host.running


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


def _assess(item, *, end, observed_at, visible, evidence, trusted):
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
                        action='Verify the expected dispatch and its execution evidence', open=True,
                        start=start)
    missed_at = observed_at if start is None else item.due_at if start.observed_at > item.due_at else None
    if start and not item.blocker:
        return _finding(item, state='running', reason='Verified start is awaiting verified progress',
                        action='Verify progress on the current attempt', start=start,
                        open=item.missed_at is not None or missed_at is not None, missed_at=missed_at)
    blocker = item.blocker or ('no_worker' if not item.binding else None)
    reason, action = (_BLOCKERS[blocker] if blocker else
                      ('No verified start for the expected dispatch', 'Verify the start and progress'))
    return _finding(item, state='open', reason=reason, action=action, open=True, start=start,
                    missed_at=missed_at or observed_at)


def reduce_expected_dispatches(snapshot: ExpectedDispatchSnapshot | None, *,
                               end: datetime) -> tuple[ExpectedDispatchFinding, ...]:
    """Project durable, task-scoped expectations at the given instant."""
    if snapshot is None or snapshot.observed_at > end:
        return ()
    visible = _covered(snapshot, end=end)
    trusted = {_principal(actor) for actor in snapshot.trusted_verifiers} - {''}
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
                                visible=visible,
                                evidence=evidence[ident], trusted=trusted))
    return tuple(findings)
