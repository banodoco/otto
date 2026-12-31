"""RS1.4 — RT-2's inventory as the read-only observation source for role inspection.

``otto.runtime.appointments`` joins three sources: the appointment document, the
workspace record and *independent host observations*.  This module is the live
half of that third source, and it speaks **RT-2's existing contract** rather than
a protocol of its own:

* it is handed the aggregate the approved inventory reader already returns
  (``deploy/aws/driver/client.TaskDriver.list_tasks``:
  ``{"tasks", "missing", "pages", "complete"}``) plus the durable
  ``OperationLedger`` rows, and
* it hands both to :func:`otto.hosts.worker_inventory.reconcile`, so the join is
  the same **bidirectional** reconciliation the retirement policy already runs —
  ledger → provider (a retained unresolved operation is never re-sent and never
  dropped) and provider → ledger (owned orphans, foreign resources and ambiguous
  matches, using the driver's one identity convention).

Coverage stays first-class.  A listing that stopped early (``complete`` false)
or that could not describe a handle (``missing``) is **incomplete**, and an
incomplete sweep renders ``unknown``: the reader publishes no machine rows from a
scan that cannot be trusted, because absence from an incomplete provider list
proves nothing.

**Read-only.**  Only :func:`~otto.hosts.worker_inventory.reconcile` is called:
no :class:`~otto.hosts.worker_inventory.SweepLedger` is constructed, no sweep
state is persisted, and nothing here can start, stop, drain or terminate
anything.  A provider resource is evidence about a *resource*, not about a role
binding, so the adapter reports the workspace the resource's own ``startedBy``
marker names and never guesses a role or a target: an unattributable resource
arrives unattributed instead of being attributed to a plausible-looking role.

The observation it produces is the mapping ``otto.runtime.appointments`` already
reads — ``{"state", "reason", "pages", "machines", "references"}`` — where each
machine carries its provider state, its RT-2 disposition and, when the resource
names them, its ``operation``/``attempt``/``generation`` identity, so the reader
can join a machine to a row by the exact identity it proves (RS1.5).
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping, Sequence

# ``worker_inventory`` puts ``deploy/aws`` on the import path before this line
# runs, exactly as ``worker_drain`` relies on it: the tree is data read by path,
# not an installed package.
from .worker_inventory import Coverage, Disposition, Report, reconcile  # noqa: E402
from driver.model import (  # noqa: E402
    TAG_ATTEMPT,
    TAG_GENERATION,
    TAG_OPERATION,
    Status,
    TaskView,
    identity_matches,
    provider_tag,
)

#: What a live read concluded.  The reader's own two words: ``known`` is a
#: complete listing it may draw a census from, ``unknown`` is everything else.
KNOWN = "known"
UNKNOWN = "unknown"

#: The default owner marker; a resource outside it is foreign, never ours.
OWNER_PREFIX = "otto/"


def _coverage_reason(report: Report) -> str:
    """One safe sentence for an incomplete sweep — counts only, never an identity."""
    parts = ["the provider listing is incomplete, so no machine may be called absent"]
    if report.missing:
        parts.append(f"{len(report.missing)} handle(s) could not be described")
    if report.unresolved:
        parts.append(f"{len(report.unresolved)} operation(s) still owe an outcome")
    if not report.missing and not report.unresolved:
        parts.append("the listing stopped before the provider ran out of pages")
    return "; ".join(parts)


def _counts(report: Report) -> dict[str, int]:
    """The sweep's shape as counts: never a resource id, never an operation id."""
    return {
        "pages": report.pages,
        "scanned": report.scanned,
        "missing": len(report.missing),
        "reconciled": len(report.reconciled),
        "unresolved": len(report.unresolved),
        "ambiguous": len(report.ambiguous),
        "owned_orphans": len(report.owned_orphans),
        "candidate_orphans": len(report.candidate_orphans),
        "foreign": len(report.foreign),
    }


def _as_view(task: Any) -> TaskView:
    """One provider task as the driver's own view, so one parser reads it."""
    return task if isinstance(task, TaskView) else TaskView.from_provider(task)


def _claims(view: TaskView, record: Any) -> bool:
    """True when one ledger row claims one provider resource, by RT-2's own rule."""
    if getattr(record, "resource_id", "") and record.resource_id == view.resource_id:
        return True
    return identity_matches(view, record)


def _workspace_of(started_by: str, owner_prefix: str) -> str:
    """The workspace a resource's own ``startedBy`` marker names, or ``""``.

    The marker is ``<owner>/<workspace>/<operation id>`` (the driver stamps it on
    launch).  Only the workspace segment is read: the operation identity is
    carried as its own field, and a resource whose marker is not ours yields
    nothing rather than a guess.
    """
    text = str(started_by or "")
    parts = text.split("/")
    if text.startswith(owner_prefix) and len(parts) >= 3:
        return parts[1]
    return ""


class Rt2Inventory:
    """RT-2's paginated inventory, reconciled to the ledger, as a read-only source.

    ``listing`` is the read-only listing callable (``TaskDriver.list_tasks``);
    ``records`` are the durable :class:`~driver.OperationRecord` rows.  One
    :meth:`observe` call makes **one** listing call and writes nothing.
    """

    #: Reading this source reaches a provider, so an offline read must never call
    #: it -- not even when a caller injects one (RS1.4's zero-call rule).
    live_capable = True

    def __init__(self, listing: Callable[[], Mapping[str, Any]], *, records: Iterable[Any] = (),
                 owner_prefix: str = OWNER_PREFIX, sweep_id: str = "role-inspection") -> None:
        self.listing = listing
        self.records = tuple(records)
        self.owner_prefix = owner_prefix
        self.sweep_id = sweep_id

    # -- the observation seam ---------------------------------------------
    def observe(self, references: Sequence[str]) -> Mapping[str, Any]:
        """One reconciled read of the provider inventory, or an explicit ``unknown``."""
        try:
            listing = self.listing()
        except Exception as exc:  # a failed read is unknown, never an empty inventory
            return self._unknown(f"the provider listing could not be read "
                                 f"({type(exc).__name__})", references)
        if not isinstance(listing, Mapping):
            return self._unknown("the provider listing is not a listing object", references)
        report, _state = reconcile(listing, self.records, sweep_id=self.sweep_id,
                                   owner_prefix=self.owner_prefix)
        machines = [self._machine(_as_view(task), report) for task in listing.get("tasks") or ()]
        if report.coverage != Coverage.COMPLETE:
            return self._unknown(_coverage_reason(report), references, report=report,
                                 machines=machines)
        return {"state": KNOWN, "reason": None, "pages": report.pages,
                "coverage": report.coverage, "counts": _counts(report),
                "machines": machines, "references": [str(item) for item in references]}

    def _unknown(self, reason: str, references: Sequence[str], *,
                 report: Report | None = None,
                 machines: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
        """One ``unknown`` observation: the reason rides with whatever was collected."""
        return {"state": UNKNOWN, "reason": reason,
                "pages": report.pages if report is not None else 0,
                "coverage": report.coverage if report is not None else Coverage.INCOMPLETE,
                "counts": _counts(report) if report is not None else {},
                "machines": [dict(machine) for machine in machines],
                "references": [str(item) for item in references]}

    # -- one machine ------------------------------------------------------
    def _machine(self, view: TaskView, report: Report) -> dict[str, Any]:
        """One provider resource as an observation: its own state and identity."""
        status = str(view.last_status or "").lower()
        machine: dict[str, Any] = {
            "machine": view.resource_id,
            "state": status,
            # The provider reports the *task*; a stopped task is a completed job,
            # never proof that a host was released (RS1.5).
            "job": "complete" if view.last_status == Status.STOPPED else status,
            "disposition": self._disposition(view, report),
            "operation": provider_tag(view, TAG_OPERATION),
            "attempt": provider_tag(view, TAG_ATTEMPT),
            "generation": provider_tag(view, TAG_GENERATION),
        }
        workspace = _workspace_of(view.started_by, self.owner_prefix)
        if workspace:
            machine["workspace"] = workspace
        return machine

    def _disposition(self, view: TaskView, report: Report) -> str:
        """RT-2's own word for how this resource was resolved.

        The report keys orphans by resource id and matches by operation id, so the
        claiming rows are found with RT-2's own ``identity_matches``: this is a
        reading of the sweep, not a second identity convention beside it (RS1.5).
        """
        resource_id = view.resource_id
        if resource_id in report.foreign:
            return Disposition.FOREIGN
        if resource_id in report.owned_orphans:
            return Disposition.OWNED_ORPHAN
        if resource_id in report.candidate_orphans:
            return Disposition.CANDIDATE_ORPHAN
        owners = [record for record in self.records if _claims(view, record)]
        if len(owners) > 1 or any(record.operation_id in report.ambiguous for record in owners):
            return Disposition.AMBIGUOUS
        if owners:
            # A launch row claims this resource: either it is the one the sweep
            # matched, or it is a row the provider itself reports gone.
            return Disposition.RECONCILED
        # An incomplete sweep can reach here; under a complete one every unowned
        # resource is filed as an orphan or as foreign.  No resolution is stated.
        return Disposition.UNRESOLVED


class Unavailable:
    """A configured live read that could not be built: explicit, and inert.

    The composition root returns this instead of ``None`` when a workspace *did*
    configure an inventory but the read-only adapter could not be constructed.
    The reason names the failure type only: a provider binding, an endpoint or a
    credential never reaches a public payload (RS1.6).
    """

    live_capable = True

    def __init__(self, failure: str) -> None:
        self.failure = str(failure or "unavailable")
        self.reason = (f"the configured read-only inventory adapter is unavailable "
                       f"({self.failure}); reconcile the provider configuration before acting")

    def observe(self, references: Sequence[str]) -> Mapping[str, Any]:
        return {"state": UNKNOWN, "reason": self.reason, "machines": [],
                "references": [str(item) for item in references]}


__all__ = ["KNOWN", "OWNER_PREFIX", "UNKNOWN", "Rt2Inventory", "Unavailable"]
