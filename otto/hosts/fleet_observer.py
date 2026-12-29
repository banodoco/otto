"""HC-4b.1 -- a real fleet-job observer for ``otto.wake.LaunchOnWake``.

``LaunchOnWake`` never starts a second holder for a slot it cannot see, so its
default :class:`otto.wake.UnobservedJobs` answers ``unknown`` to everything and
blocks every launch.  This module is the *real* observation that lets a wake
proceed when the fleet is genuinely quiet -- without ever risking a duplicate
holder.

Two independent reads answer the two questions the ``JobObservation`` protocol
asks, and each fails closed on its own:

* :meth:`FleetJobObserver.running_job` -- *which job holds this route's slot
  now?*  By default it reads the durable
  ``deploy.aws.driver.ledger.OperationLedger`` (one record per operation,
  written before the effect and never deleted) and keeps the rows still
  ``unresolved`` for the route's ``run`` and fence ``generation``.  A Quick-chat
  thread shares its ``run`` with every sibling thread, so a matching row is only
  attributed to the thread it **positively names** (its ``binding_id``/``session``
  slot identity, or the driver's ``task_id``/``writer_id`` logical identity); a
  matching row that names no thread is unscoped, and with no fleet read to settle
  it -- it can neither be shown to be this thread's holder nor shown not to be it
  -- the answer is ``JOB_UNKNOWN``, never a pick and never a free slot.  No
  matching row means the slot is unheld (``None``);
  exactly one attributed row means that operation holds it; **two** live rows at
  one generation are a contradiction, not a choice, so the answer is
  ``JOB_UNKNOWN`` rather than a pick; and **one** unresolved **lost-reply** row
  for the route is likewise ``JOB_UNKNOWN`` -- that launch may or may not have
  started, so it is never read as a free slot.  When a fleet probe is bound, the
  fleet is the shared truth: the observer asks it who holds the route's slot and
  refuses (``unknown``) if the fleet and the local ledger disagree, or if a probe
  cannot be reached at all.
* :meth:`FleetJobObserver.job_state` -- *is this one job running, gone or
  unknown?*  It asks the injected probe first; only a probe that answers settles
  the state, and a probe that raises (the fleet is unreachable) leaves the state
  ``unknown``.  With no probe the durable ledger answers for a job this
  controller launched.

Fail closed
-----------

Every failure -- an unreadable or partial ledger, a probe that raises, a
disagreement between the fleet and the ledger -- becomes
:data:`otto.wake.JOB_UNKNOWN`, and ``LaunchOnWake`` then blocks with a named
next mover instead of starting a second holder.  The observer imports
``otto.wake`` for those constants but never imports ``deploy.aws.driver``: a
wheel without the fleet tree still imports this module, and both the ledger and
the probe are injected.  The ledger rows are duck-typed to the
``deploy.aws.driver.model.OperationRecord`` shape
(``operation_id``/``run``/``generation``/``workspace``/``state`` and its
``unresolved`` property), so no second record kind is introduced.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from ..wake import JOB_ABSENT, JOB_RUNNING, JOB_UNKNOWN

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..wake import WakeRoute

__all__ = ["FleetJobObserver", "FleetProbe"]

#: The three states a probe may report for one job.  Anything else -- and any
#: job the probe does not name -- is ``unknown``, never a guess.
_REPORTED = frozenset({JOB_RUNNING, JOB_ABSENT, JOB_UNKNOWN})

#: The durable operation state (``deploy.aws.driver.model.State``) that means a
#: lost reply: the operation may or may not have started, so it is never read as
#: a live holder.  Its siblings are read through the row's own ``unresolved``
#: property, so this module carries no second copy of the state vocabulary.
_LOST_REPLY = "unknown"
_ENDED = frozenset({"stopped", "refused"})


def _thread_identities(route: "WakeRoute") -> frozenset[str]:
    """The slot identities that name ``route``'s thread, or an empty set.

    A route that names a ``repo_id`` is one Quick-chat thread among the many
    that share a single run, so only a job that names the thread can be
    attributed to it; a thread is named by its ``binding_id`` (one assignment is
    one custody slot, keyed by ``binding_id``) or by its ``session`` mailbox
    label.  A role route names no ``repo_id`` and is the run's only slot, so it
    needs no further identity and returns the empty set.
    """
    if getattr(route, "repo_id", None) is None:
        return frozenset()
    return frozenset(value for name in ("binding_id", "session")
                     if (value := str(getattr(route, name, "") or "").strip()))


def _row_thread_identity(row: object) -> str:
    """The thread a job row positively names, or "" when it names none.

    A row names its thread through a slot-identity attribute -- its
    ``binding_id`` or ``session`` mailbox label, or the driver's
    ``task_id``/``writer_id`` logical identity.  An operation record keeps only
    the role it ran as in ``task`` (never a thread identity), so a legacy row
    names no thread and is never attributed to one.
    """
    for name in ("binding_id", "session", "task_id", "writer_id"):
        value = str(getattr(row, name, "") or "").strip()
        if value:
            return value
    return ""


@runtime_checkable
class FleetProbe(Protocol):
    """The live fleet read.  A probe that cannot reach the fleet raises.

    ``holder`` names the one job holding a route's slot at the fleet right now
    (``None`` if the slot is free); ``state`` reports one job.  A probe that
    raises is turned into ``unknown`` for every question, never read as silence.
    """

    def holder(self, route: "WakeRoute") -> str | None: ...

    def state(self, job_id: str) -> str: ...


class FleetJobObserver:
    """A :class:`otto.wake.JobObservation` over the durable ledger and a probe.

    ``ledger`` is any object exposing ``rows()`` -> an iterable of
    ``OperationRecord``-shaped rows (the real ``OperationLedger``, or a test
    double).  ``probe`` is optional: with no probe the durable ledger is the
    observation, and because it is written before the effect and never deleted,
    it never under-reports a launch this controller made.
    """

    def __init__(self, ledger: object, *, workspace: str = "",
                 probe: FleetProbe | None = None) -> None:
        self.ledger = ledger
        self.workspace = str(workspace or "")
        self.probe = probe

    # -- JobObservation ----------------------------------------------------
    def running_job(self, route: "WakeRoute") -> str | None:
        """The job id holding ``route``'s slot, ``None`` if free, or ``unknown``.

        A Quick-chat thread (a route naming a ``repo_id``) is one of many
        threads that share a single ``run``, so a run-and-generation match in
        the local ledger never identifies *its* holder: the row must name the
        thread (:meth:`_row_thread_identity`).  A matching row that names no
        thread is unscoped -- it might be this thread's holder -- so, with no
        fleet read to settle it, it is never read as a free slot either: the
        answer is ``JOB_UNKNOWN``.  With a probe bound the fleet is the shared
        truth for this route's slot, so run-level unscoped noise cannot outvote
        it (and two sibling threads stay independently launchable).
        """
        read = self._route_read(route)
        if read is None:
            # The ledger itself could not be read: never read that as idle.
            return JOB_UNKNOWN
        local, unscoped, uncertain = read
        if uncertain:
            # An unresolved lost reply may or may not have started: it is never
            # a live holder, and it is never proof the slot is free, so a second
            # holder is never started on the strength of it.
            return JOB_UNKNOWN
        if len(local) > 1:
            # Two live rows at one run and generation is a corrupt fence, not a
            # choice: never pick one, because either could be the real holder.
            return JOB_UNKNOWN
        if self.probe is None:
            # No fleet read: an unscoped row cannot be attributed to this thread
            # (nor shown not to be it), so the slot is never read as free.
            if unscoped:
                return JOB_UNKNOWN
            return local[0] if local else None
        try:
            fleet = self.probe.holder(route)
        except Exception:
            return JOB_UNKNOWN
        if fleet is None:
            # The fleet sees nobody; the local ledger must agree -- no attributed
            # holder -- or the two views disagree and the honest answer is
            # ``unknown``.
            return JOB_UNKNOWN if local else None
        if not isinstance(fleet, str) or not fleet:
            return JOB_UNKNOWN
        if local and local[0] != fleet:
            return JOB_UNKNOWN
        return fleet

    def job_state(self, job_id: str) -> str:
        """One job's observed state: ``running``, ``absent`` or ``unknown``."""
        if not isinstance(job_id, str) or not job_id:
            return JOB_UNKNOWN
        if self.probe is not None:
            try:
                reported = self.probe.state(job_id)
            except Exception:
                return JOB_UNKNOWN
            return reported if reported in _REPORTED else JOB_UNKNOWN
        return self._ledger_state(job_id)

    # -- internals ---------------------------------------------------------
    def _rows(self) -> tuple[object, ...]:
        """The ledger rows, or an exception the caller turns into ``unknown``."""
        return tuple(getattr(self.ledger, "rows")())

    def _route_read(self, route: "WakeRoute") -> "tuple[list[str], list[str], bool] | None":
        """The live operation ids for this route, the unscoped ones, and a lost reply.

        Returns ``(operations, unscoped, uncertain)``.

        ``operations`` are the live operation ids the ledger **positively**
        attributes to this route.  A role route names no ``repo_id`` and is the
        run's only slot, so a run-and-generation match is its identity; a
        Quick-chat thread shares its ``run`` with every sibling thread, so a row
        must name the thread (:meth:`_row_thread_identity`) to be attributed, and
        a matching row that names no thread is returned in ``unscoped`` instead
        -- it cannot be shown to be this thread's holder, nor shown not to be it.
        ``uncertain`` is true when the durable ledger holds an unresolved
        lost-reply row for this route's run and fence: that launch may or may not
        have started, so it is never read as a live holder -- and never as proof
        the slot is free.  ``None`` means the ledger could not be read (a partial
        or corrupt file, or no ledger at all): the honest answer is ``unknown``,
        never "idle".
        """
        try:
            rows = self._rows()
        except Exception:
            return None
        identity = _thread_identities(route)
        operations: list[str] = []
        unscoped: list[str] = []
        uncertain = False
        for row in rows:
            if str(getattr(row, "run", "") or "") != str(route.run):
                continue
            if getattr(row, "generation", None) != route.generation:
                continue
            if self.workspace and str(getattr(row, "workspace", "") or "") != self.workspace:
                continue
            if not getattr(row, "unresolved", False):
                continue
            if str(getattr(row, "state", "") or "") == _LOST_REPLY:
                # A lost reply may or may not have started: it is never a live
                # holder, but it is never proof the slot is free either.
                uncertain = True
                continue
            operation_id = str(getattr(row, "operation_id", "") or "")
            if not operation_id:
                continue
            if identity:
                named = _row_thread_identity(row)
                if not named:
                    # The row names no thread: it may or may not be this
                    # thread's holder, so it is never attributed here.
                    unscoped.append(operation_id)
                    continue
                if named not in identity:
                    # The row positively names another thread: not this route's
                    # candidate at all.
                    continue
            operations.append(operation_id)
        return operations, unscoped, uncertain

    def _ledger_state(self, operation_id: str) -> str:
        """Read one operation's state from the durable ledger (no probe bound)."""
        try:
            rows = self._rows()
        except Exception:
            return JOB_UNKNOWN
        for row in rows:
            if str(getattr(row, "operation_id", "") or "") != operation_id:
                continue
            state = str(getattr(row, "state", "") or "")
            if state == _LOST_REPLY:
                return JOB_UNKNOWN
            if getattr(row, "unresolved", False):
                return JOB_RUNNING
            if state in _ENDED:
                return JOB_ABSENT
            return JOB_UNKNOWN
        # No row for this id: we cannot claim it ran, and we cannot claim it did
        # not -- the honest answer is ``unknown``.
        return JOB_UNKNOWN
