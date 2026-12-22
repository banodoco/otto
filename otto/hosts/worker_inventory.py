"""Reconcile every managed-worker resource against the launch ledger (RT-2).

The retirement policy (``dev/releases/managed-workers/retirement.md``) asks for
one sweep, run on startup and on a schedule, that compares the durable launch
ledger against *all* inventory pages **in both directions** and survives a
coordinator restart:

* **ledger -> provider.**  Every durable operation that still owes an outcome
  is matched to its provider resource.  An operation whose create reply was
  lost (state ``intent``/``unknown``) and whose resource is not readable is
  *retained unresolved* -- it is never re-sent as a second launch and never
  silently dropped.
* **provider -> ledger.**  Every provider resource in the inventory is matched
  back to a launch record.  A resource we own with no launch record is an
  **owned orphan**; it is reported only once a *second complete* sweep still
  sees it.  A resource we do not own is **foreign**: quarantined, never
  drained.  A resource that matches more than one identity (or one identity
  that matches more than one resource) is **ambiguous**: surfaced for a human,
  never resolved by picking one.

Coverage is first-class.  A listing that stopped early (a missing page) or a
batch whose handles could not be described leaves the sweep **incomplete**: an
incomplete sweep may *carry forward* what earlier complete sweeps already
confirmed, but it can neither confirm a new orphan nor clear an existing one.
Missing telemetry is unknown, never a clean sweep.

**No second reader.**  The provider inventory is walk-paginated-and-described
by the existing AW-3 reader (``deploy/aws/driver/client.TaskDriver.list_tasks``),
which already returns ``{"tasks", "missing", "pages", "complete"}``.  This
module never lists or describes the provider itself; it *joins* that listing to
the durable :class:`OperationLedger` rows, reusing the driver's own
:class:`TaskView`, :class:`OperationRecord` and :func:`identity_matches` so
there is exactly one identity convention in the tree.

The join is pure: :func:`reconcile` takes the current listing, the ledger rows
and the retained sweep state, and returns a report plus the next state.  The
:class:`SweepLedger` persists that state atomically, so a restart resumes the
same orphan confirmation instead of restarting the count.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence, Tuple

# The provider readback values, the durable operation ledger and the one
# identity convention live in the AW-3 driver.  Reuse them rather than defining
# a second inventory vocabulary.  ``deploy`` is not an installed package, so the
# tree is put on the import path the same way the AW-3 proofs do.
_ROOT = Path(__file__).resolve().parents[2]
_DEPLOY = _ROOT / "deploy" / "aws"
if _DEPLOY.is_dir() and str(_DEPLOY) not in sys.path:
    sys.path.insert(0, str(_DEPLOY))

from driver import OperationLedger, OperationRecord, State, TaskView  # noqa: E402
from driver.model import (  # noqa: E402
    TAG_ATTEMPT,
    TAG_GENERATION,
    TAG_OPERATION,
    Status,
    identity_matches,
    provider_tag,
)


class Coverage:
    """Whether a sweep saw the whole inventory."""

    COMPLETE = "complete"
    INCOMPLETE = "incomplete"


class Disposition:
    """How one identity or resource was resolved by a sweep."""

    RECONCILED = "reconciled"          # ledger row matched its provider resource
    UNRESOLVED = "unresolved"          # ledger row with no provider resource yet
    AMBIGUOUS = "ambiguous"            # >1 resource for one row, or >1 row for one resource
    OWNED_ORPHAN = "owned-orphan"      # owned resource, no row, confirmed across two complete sweeps
    CANDIDATE_ORPHAN = "candidate-orphan"  # first complete sighting; awaiting the next
    FOREIGN = "foreign"                # resource we do not own; quarantined


def _identity(record: OperationRecord) -> tuple[str, str, str]:
    """Return the exact, provider-stable identity tuple of one launch record."""

    return (record.started_by, record.task_definition, f"{record.operation_id}/{record.attempt_id}/{record.generation}")


def _view_identity(view: TaskView) -> tuple[str, str, str]:
    return (view.started_by, view.task_definition,
            "%s/%s/%s" % (provider_tag(view, TAG_OPERATION),
                          provider_tag(view, TAG_ATTEMPT),
                          provider_tag(view, TAG_GENERATION)))


def owned_by(view: TaskView, owner_prefix: str) -> bool:
    """True when a provider resource carries this deployment's owner marker.

    Ownership is read from the resource itself (its ``startedBy`` marker and its
    operation tag), never inferred from cluster membership: a foreign job in the
    same cluster is not ours to stop.
    """

    started_by = view.started_by or ""
    operation = provider_tag(view, TAG_OPERATION)
    return started_by.startswith(owner_prefix) or operation.startswith(owner_prefix)
_PROVIDER_TERMINAL = frozenset({Status.STOPPED})


def _provider_terminal(view: TaskView) -> bool:
    """True when the provider readback itself reports the resource gone.

    Only a terminal provider status accounts for a terminal ledger row: a row
    that says "stopped" while the provider still reports the resource running is
    an unaccounted-for resource, never a silent cleanup.
    """

    return view.last_status in _PROVIDER_TERMINAL


@dataclass(frozen=True)
class Report:
    """The explained outcome of one reconciliation sweep."""

    sweep_id: str
    coverage: str
    pages: int
    scanned: int
    missing: Tuple[str, ...] = ()
    reconciled: Tuple[str, ...] = ()
    unresolved: Tuple[str, ...] = ()
    ambiguous: Tuple[str, ...] = ()
    owned_orphans: Tuple[str, ...] = ()
    candidate_orphans: Tuple[str, ...] = ()
    foreign: Tuple[str, ...] = ()
    notes: Tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "sweep_id": self.sweep_id,
            "coverage": self.coverage,
            "pages": self.pages,
            "scanned": self.scanned,
            "missing": list(self.missing),
            "reconciled": list(self.reconciled),
            "unresolved": list(self.unresolved),
            "ambiguous": list(self.ambiguous),
            "owned_orphans": list(self.owned_orphans),
            "candidate_orphans": list(self.candidate_orphans),
            "foreign": list(self.foreign),
            "notes": list(self.notes),
        }


@dataclass
class SweepState:
    """The durable state a restart resumes from.

    ``candidates`` maps a resource id to the sweep id that first saw it, so an
    owned resource becomes a confirmed orphan only on the *next complete*
    sweep.  ``unresolved`` retains every operation id that still owes an
    outcome, keyed to the sweep that last saw it outstanding.
    """

    last_complete_sweep: str = ""
    sweeps: int = 0
    candidates: dict[str, str] = field(default_factory=dict)
    confirmed_orphans: dict[str, str] = field(default_factory=dict)
    unresolved: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "last_complete_sweep": self.last_complete_sweep,
            "sweeps": self.sweeps,
            "candidates": dict(self.candidates),
            "confirmed_orphans": dict(self.confirmed_orphans),
            "unresolved": dict(self.unresolved),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SweepState":
        return cls(
            last_complete_sweep=str(data.get("last_complete_sweep") or ""),
            sweeps=int(data.get("sweeps") or 0),
            candidates={str(k): str(v) for k, v in (data.get("candidates") or {}).items()},
            confirmed_orphans={str(k): str(v) for k, v in (data.get("confirmed_orphans") or {}).items()},
            unresolved={str(k): str(v) for k, v in (data.get("unresolved") or {}).items()},
        )


def reconcile(listing: Mapping[str, Any], records: Sequence[OperationRecord], *,
              state: SweepState | None = None, sweep_id: str,
              owner_prefix: str = "otto/") -> Tuple[Report, SweepState]:
    """Join one provider listing to the ledger in both directions.

    ``listing`` is the aggregate of the existing inventory reader
    (``TaskDriver.list_tasks``): ``{"tasks": [TaskView], "missing": [...],
    "pages": n, "complete": bool}``.  ``records`` is ``OperationLedger.rows()``.
    The function is pure; the returned :class:`SweepState` is what a caller
    persists.
    """

    if not isinstance(listing, Mapping):
        raise ValueError("a provider listing mapping is required")
    state = SweepState.from_dict(state.to_dict()) if state is not None else SweepState()
    state.sweeps += 1

    tasks: list[TaskView] = [t if isinstance(t, TaskView) else TaskView.from_provider(t)
                             for t in listing.get("tasks") or ()]
    missing = tuple(sorted(str(m) for m in listing.get("missing") or () if m))
    pages = int(listing.get("pages") or 0)
    complete = bool(listing.get("complete", True)) and not missing

    # -- provider -> ledger: exact identity match, one resource per identity --
    by_identity: dict[tuple[str, str, str], list[TaskView]] = {}
    for view in tasks:
        by_identity.setdefault(_view_identity(view), []).append(view)

    matched_resources: set[str] = set()
    matched: list[str] = []
    ambiguous: list[str] = []
    unresolved: list[str] = []
    for record in sorted(records, key=lambda r: r.operation_id):
        if record.state not in State.UNRESOLVED and not record.unresolved:
            # A refused row created nothing; a stopped row is already accounted
            # for.  Neither owes the operator a resource.
            continue
        candidates = [view for view in by_identity.get(_identity(record), ())
                      if identity_matches(view, record)]
        if not candidates and record.resource_id:
            candidates = [view for view in tasks if view.resource_id == record.resource_id]
        if not candidates:
            # Ledger -> provider: intent with no readable resource.  Retain it.
            unresolved.append(record.operation_id)
            state.unresolved[record.operation_id] = sweep_id
            continue
        if len(candidates) > 1:
            ambiguous.append(record.operation_id)
            state.unresolved[record.operation_id] = sweep_id
            continue
        matched.append(record.operation_id)
        matched_resources.add(candidates[0].resource_id)
        state.unresolved.pop(record.operation_id, None)

    # A resource identity claimed by more than one ledger row is ambiguous too.
    for identity, views in by_identity.items():
        owners = [r.operation_id for r in records if _identity(r) == identity]
        if len(views) == 1 and len(owners) > 1:
            for op in owners:
                if op not in ambiguous:
                    ambiguous.append(op)
                state.unresolved[op] = sweep_id

    # A resource matching *any* launch record is accounted for -- but a terminal
    # ledger row only accounts for a resource the provider itself reports gone.
    # A still-live resource under a stopped or refused row is unaccounted for, so
    # it is left to the orphan reconciliation below instead of being hidden.
    stale_live: list[str] = []
    for record in records:
        terminal_row = record.state not in State.UNRESOLVED and not record.unresolved
        for view in by_identity.get(_identity(record), ()):
            if not identity_matches(view, record):
                continue
            if terminal_row and not _provider_terminal(view):
                stale_live.append(view.resource_id)
                continue
            matched_resources.add(view.resource_id)
        if record.resource_id and not terminal_row:
            matched_resources.add(record.resource_id)


    # -- provider -> ledger: anything left over --------------------------------
    present = {view.resource_id for view in tasks}
    if complete:
        # A complete sweep is authoritative: a candidate or confirmed orphan no
        # longer present, or now reconciled, is not an orphan.
        state.last_complete_sweep = sweep_id
        for resource_id in list(state.candidates):
            if resource_id not in present:
                state.candidates.pop(resource_id, None)
        for resource_id in list(state.confirmed_orphans):
            if resource_id not in present:
                state.confirmed_orphans.pop(resource_id, None)

    candidate_orphans: list[str] = []
    owned_orphans: list[str] = []
    foreign: list[str] = []
    for view in sorted(tasks, key=lambda v: v.resource_id):
        resource_id = view.resource_id
        if resource_id in matched_resources:
            # Reconciled to a launch record: not an orphan in any sense.
            state.candidates.pop(resource_id, None)
            state.confirmed_orphans.pop(resource_id, None)
            continue
        if not owned_by(view, owner_prefix):
            foreign.append(resource_id)
            continue
        if resource_id in state.confirmed_orphans:
            owned_orphans.append(resource_id)
            continue
        first_seen = state.candidates.get(resource_id)
        if first_seen is None:
            # First complete sighting of an owned resource with no launch
            # record: a candidate, awaiting the next complete sweep.
            state.candidates[resource_id] = sweep_id
            candidate_orphans.append(resource_id)
        elif complete:
            # Second complete sighting: the orphan is confirmed.
            state.candidates.pop(resource_id, None)
            state.confirmed_orphans[resource_id] = first_seen
            owned_orphans.append(resource_id)
        else:
            candidate_orphans.append(resource_id)

    notes: list[str] = []
    if not complete:
        # An incomplete sweep can neither confirm a new orphan nor clear one an
        # earlier complete sweep already confirmed.
        notes.append("coverage incomplete: owned orphans are not confirmed until a complete sweep")
        if missing:
            notes.append(f"{len(missing)} handle(s) could not be described")
        candidate_orphans = sorted(set(candidate_orphans) | set(state.candidates))
        owned_orphans = sorted(set(owned_orphans) | set(state.confirmed_orphans))
    if stale_live:
        notes.append(f"{len(set(stale_live))} resource(s) still live under a terminal "
                     f"ledger row; reported as orphans until reconciled")

    report = Report(
        sweep_id=sweep_id,
        coverage=Coverage.COMPLETE if complete else Coverage.INCOMPLETE,
        pages=pages,
        scanned=len(tasks),
        missing=missing,
        reconciled=tuple(sorted(matched)),
        unresolved=tuple(sorted(unresolved)),
        ambiguous=tuple(sorted(set(ambiguous))),
        owned_orphans=tuple(sorted(set(owned_orphans))),
        candidate_orphans=tuple(sorted(set(candidate_orphans))),
        foreign=tuple(sorted(set(foreign))),
        notes=tuple(notes),
    )
    return report, state


class SweepLedger:
    """A single-file durable store for the reconciliation sweep state."""

    VERSION = 1

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    def load(self) -> SweepState:
        if not self.path.exists():
            return SweepState()
        text = self.path.read_text(encoding="utf-8").strip()
        if not text:
            return SweepState()
        document = json.loads(text)
        if not isinstance(document, Mapping) or document.get("version") != self.VERSION:
            raise ValueError(f"unsupported sweep ledger at {self.path}")
        return SweepState.from_dict(document.get("state") or {})

    def save(self, state: SweepState) -> SweepState:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        document = {"version": self.VERSION, "state": state.to_dict()}
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)
        return state

    def sweep(self, listing: Mapping[str, Any], records: Sequence[OperationRecord], *,
              sweep_id: str, owner_prefix: str = "otto/") -> Report:
        """Run one sweep against the durable state and persist the result."""

        report, state = reconcile(listing, records, state=self.load(),
                                  sweep_id=sweep_id, owner_prefix=owner_prefix)
        self.save(state)
        return report


def reconcile_ledger(ledger: OperationLedger, listing: Mapping[str, Any], *,
                     state: SweepState | None = None, sweep_id: str,
                     owner_prefix: str = "otto/") -> Tuple[Report, SweepState]:
    """Reconcile a durable :class:`OperationLedger` against one listing."""

    return reconcile(listing, ledger.rows(), state=state, sweep_id=sweep_id,
                     owner_prefix=owner_prefix)


__all__ = [
    "Coverage",
    "Disposition",
    "Report",
    "SweepLedger",
    "SweepState",
    "owned_by",
    "reconcile",
    "reconcile_ledger",
]
