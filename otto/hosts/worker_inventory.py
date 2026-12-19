"""RT-2: reconcile every managed-worker resource against its launch ledger.

The retirement policy (``dev/releases/managed-workers/retirement.md``) requires
one durable operation identity per provider resource and generation, intent
stored *before* the effect, and a sweep -- on startup and on a schedule -- that
compares the launch ledger against *all* inventory pages *in both directions*.
This module owns that comparison.  It never stops, starts or reassigns
anything; it returns an explained reconciliation a later card (RT-3/RT-4) acts
on.

Design rules:

* **Intent before effect.** A :class:`LaunchRecord` is written and fsynced
  before the provider is asked to create the resource.  A lost create reply
  therefore leaves a durable ``intended`` record, and the sweep binds it to the
  real resource on readback -- the effect is never inferred from a missing
  reply, and never re-issued.
* **Both directions.** The sweep reports records with no resource
  (``unresolved``: a lost reply or a not-yet-visible resource) *and* owned
  resources with no record (``orphan_candidates``).  Neither is guessed from
  the other.
* **Coverage is explicit.** A page that fails to read leaves the sweep
  ``complete = False``.  An incomplete sweep never confirms an orphan and never
  authorises a stop; orphan *candidates* are carried until a complete sweep
  reproduces them ("report owned orphans by the next complete sweep").
* **Ownership is scoped; foreign work is quarantined.** A resource whose scope
  does not match is ``foreign``: reported, never touched.
* **Duplicates and generation conflicts are unknown, never a silent pick.**
* **Reuse, not a second identity.** Operation identity is the same
  ``operation_id`` token carried by the admission, checkpoint and provider
  records; redaction reuses SR-2's
  :class:`~otto.hosts.worker_checkpoint.Redactor`.

The ledger is durable and restart-safe: a new :class:`Ledger` over the same
root sees every intent a previous process wrote, so a sweep after a crash
reconciles the same set.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable, Sequence

from .worker_checkpoint import DEFAULT_REDACTOR, Redactor, _atomic_write


SCHEMA = 1
INTENDED = "intended"
BOUND = "bound"
MAX_PAGES = 1000


class InventoryError(ValueError):
    """A malformed record/resource, an unusable ledger or a refused write."""


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise InventoryError(f"{name} must be a non-empty string")
    if any(ord(char) < 32 for char in value):
        raise InventoryError(f"{name} contains control characters")
    return value


def _token(value, name):
    """A single whitespace-free token, matching the admission identity rules."""
    value = _text(value, name)
    if any(char.isspace() for char in value):
        raise InventoryError(f"{name} must not contain whitespace")
    return value


def _identity_key(record):
    return (record.workspace, record.run, record.task, record.attempt,
            record.generation, record.operation_id, record.provider)


@dataclass(frozen=True)
class LaunchRecord:
    """Durable launch intent, written before the provider effect.

    ``resource_id`` is empty while the intent is only an intent -- which is
    exactly the state left behind by a lost create reply.  It is filled in by
    readback, never invented.
    """

    workspace: str
    run: str
    task: str
    attempt: str
    generation: int
    operation_id: str
    provider: str = "aws"
    resource_id: str | None = None
    created_at: str = ""
    cleanup_deadline: str | None = None

    def __post_init__(self):
        _text(self.workspace, "workspace")
        _text(self.run, "run")
        _text(self.task, "task")
        _text(self.attempt, "attempt")
        _token(self.operation_id, "operation_id")
        _text(self.provider, "provider")
        if isinstance(self.generation, bool) or not isinstance(self.generation, int) \
                or self.generation < 0:
            raise InventoryError("generation must be an integer >= 0")
        if self.resource_id is not None:
            _token(self.resource_id, "resource_id")
        if not isinstance(self.created_at, str):
            raise InventoryError("created_at must be a string")
        if self.cleanup_deadline is not None:
            _text(self.cleanup_deadline, "cleanup_deadline")

    @property
    def state(self) -> str:
        return BOUND if self.resource_id is not None else INTENDED

    def bind(self, resource_id: str) -> "LaunchRecord":
        """Return a copy bound to ``resource_id``; idempotent, never a rebind."""
        _token(resource_id, "resource_id")
        if self.resource_id is not None and self.resource_id != resource_id:
            raise InventoryError(
                f"operation {self.operation_id} is already bound to "
                f"{self.resource_id}; refusing to rebind a live intent to {resource_id}")
        if self.resource_id == resource_id:
            return self
        return replace(self, resource_id=resource_id)

    def to_dict(self):
        return {"schema": SCHEMA, "workspace": self.workspace, "run": self.run,
                "task": self.task, "attempt": self.attempt,
                "generation": self.generation, "operation_id": self.operation_id,
                "provider": self.provider, "resource_id": self.resource_id,
                "created_at": self.created_at, "cleanup_deadline": self.cleanup_deadline}

    @classmethod
    def from_dict(cls, payload):
        if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
            raise InventoryError("unrecognized launch record schema")
        try:
            return cls(workspace=payload["workspace"], run=payload["run"],
                       task=payload["task"], attempt=payload["attempt"],
                       generation=payload["generation"],
                       operation_id=payload["operation_id"],
                       provider=payload.get("provider", "aws"),
                       resource_id=payload.get("resource_id"),
                       created_at=payload.get("created_at", ""),
                       cleanup_deadline=payload.get("cleanup_deadline"))
        except KeyError as exc:
            raise InventoryError(f"launch record missing {exc.args[0]}") from None


@dataclass(frozen=True)
class Resource:
    """One provider resource as the inventory reports it, with its scope tags."""

    provider: str
    resource_id: str
    workspace: str
    run: str
    task: str
    attempt: str
    generation: int
    operation_id: str
    state: str = "running"

    def __post_init__(self):
        _text(self.provider, "provider")
        _token(self.resource_id, "resource_id")
        _text(self.workspace, "workspace")
        _text(self.run, "run")
        _text(self.task, "task")
        _text(self.attempt, "attempt")
        _token(self.operation_id, "operation_id")
        _text(self.state, "state")
        if isinstance(self.generation, bool) or not isinstance(self.generation, int) \
                or self.generation < 0:
            raise InventoryError("generation must be an integer >= 0")


@dataclass(frozen=True)
class Page:
    """One page of a provider inventory read.

    ``error`` is set when the page could not be read; the cursor is then
    unavailable and any later page is unknown.
    """

    provider: str
    cursor: str | None
    resources: tuple = ()
    next_cursor: str | None = None
    error: str | None = None

    def __post_init__(self):
        _text(self.provider, "provider")
        if self.cursor is not None:
            _text(self.cursor, "cursor")
        if self.next_cursor is not None:
            _text(self.next_cursor, "next_cursor")
        if self.error is not None:
            _text(self.error, "error")
        if not all(isinstance(item, Resource) for item in self.resources):
            raise InventoryError("page resources must be Resource values")


class Reader:
    """Anything that can read one page of a provider inventory by cursor."""

    def read_page(self, provider: str, cursor: str | None) -> Page:  # pragma: no cover
        raise NotImplementedError


@dataclass(frozen=True)
class Inventory:
    """The full result of reading every reachable inventory page once."""

    provider: str
    resources: tuple
    pages_read: int
    unread: tuple
    complete: bool


def read_inventory(reader: Reader, provider: str, *, max_pages: int = MAX_PAGES) -> Inventory:
    """Read every page from ``reader`` once, recording any page that fails.

    A failed page, a page cap or a cursor loop leaves ``complete = False``: the
    sweep is a partial view and says so.
    """
    if not isinstance(max_pages, int) or isinstance(max_pages, bool) or max_pages < 1:
        raise InventoryError("max_pages must be a positive integer")
    resources: list[Resource] = []
    unread: list[Page] = []
    pages = 0
    cursor: str | None = None
    seen: set = set()
    while True:
        if pages >= max_pages:
            unread.append(Page(provider, cursor, error="page cap reached"))
            return Inventory(provider, tuple(resources), pages, tuple(unread), False)
        if cursor in seen:
            unread.append(Page(provider, cursor, error="cursor loop"))
            return Inventory(provider, tuple(resources), pages, tuple(unread), False)
        seen.add(cursor)
        page = reader.read_page(provider, cursor)
        if not isinstance(page, Page):
            raise InventoryError("reader did not return a Page")
        if page.error is not None:
            unread.append(page)
            return Inventory(provider, tuple(resources), pages, tuple(unread), False)
        pages += 1
        resources.extend(page.resources)
        cursor = page.next_cursor
        if cursor is None:
            return Inventory(provider, tuple(resources), pages, tuple(unread), True)


@dataclass(frozen=True)
class Ownership:
    """The scope that decides whether a provider resource is ours to manage."""

    workspace: str
    run: str
    provider: str = "aws"

    def __post_init__(self):
        _text(self.workspace, "workspace")
        _text(self.run, "run")
        _text(self.provider, "provider")

    def owns(self, resource: Resource) -> bool:
        return (resource.provider == self.provider
                and resource.workspace == self.workspace
                and resource.run == self.run)


@dataclass(frozen=True)
class Conflict:
    """A reconciliation that must not be resolved by guessing."""

    kind: str
    operation_id: str
    resource_ids: tuple
    detail: str

    def to_dict(self):
        return {"kind": self.kind, "operation_id": self.operation_id,
                "resource_ids": list(self.resource_ids), "detail": self.detail}


@dataclass(frozen=True)
class SweepReport:
    """The explained result of one sweep, in both directions."""

    complete: bool
    matched: tuple
    orphans: tuple
    orphan_candidates: tuple
    unresolved: tuple
    conflicts: tuple
    foreign: tuple
    unread: tuple
    bindings: tuple = ()
    pages_read: int = 0
    resources_seen: int = 0

    @property
    def unaccounted(self) -> tuple:
        """Intents with no resource at all: a lost reply or a never-created job.

        A *bound* record whose resource is absent is accounted for (the provider
        confirms it is gone); an *unbound* record with no resource is not.
        """
        return tuple(record for record in self.unresolved if record.resource_id is None)

    @property
    def actionable(self) -> bool:
        """Only a complete, conflict-free, fully accounted sweep may act."""
        return self.complete and not self.conflicts and not self.unaccounted

    @property
    def unresolved_operation_ids(self) -> tuple:
        return tuple(record.operation_id for record in self.unresolved)

    @property
    def unaccounted_operation_ids(self) -> tuple:
        return tuple(record.operation_id for record in self.unaccounted)

    def to_dict(self):
        return {
            "complete": self.complete,
            "actionable": self.actionable,
            "pages_read": self.pages_read,
            "resources_seen": self.resources_seen,
            "matched": [{"operation_id": r.operation_id, "resource_id": s.resource_id}
                        for r, s in self.matched],
            "orphans": [s.resource_id for s in self.orphans],
            "orphan_candidates": [s.resource_id for s in self.orphan_candidates],
            "unresolved": [r.operation_id for r in self.unresolved],
            "conflicts": [c.to_dict() for c in self.conflicts],
            "foreign": [s.resource_id for s in self.foreign],
            "unread": [{"cursor": p.cursor, "error": p.error} for p in self.unread],
        }


def _dedupe_resources(resources: Sequence[Resource], conflicts: list) -> list:
    """Collapse a resource id repeated across pages; a repeat that disagrees on
    any field is an identity conflict, never a silent pick.

    Deduplicating *every* inventory resource -- across the owned/foreign
    boundary -- means a single id that reports both scopes is caught here too.
    """
    seen: dict = {}
    for resource in resources:
        previous = seen.get(resource.resource_id)
        if previous is None:
            seen[resource.resource_id] = resource
        elif previous != resource:
            conflicts.append(Conflict(
                "identity", resource.operation_id, (resource.resource_id,),
                "one resource id reports conflicting fields across pages"))
    return list(seen.values())


def _record_in_scope(record: LaunchRecord, ownership: Ownership) -> bool:
    """True when a launch record belongs to the sweep's ownership scope."""
    return (record.provider == ownership.provider
            and record.workspace == ownership.workspace
            and record.run == ownership.run)


def _identity_matches(record: LaunchRecord, resource: Resource) -> bool:
    """Exact identity parity: provider, workspace, run, task, attempt and
    generation must all agree before a record may claim a provider resource."""
    return (record.provider == resource.provider
            and record.workspace == resource.workspace
            and record.run == resource.run
            and record.task == resource.task
            and record.attempt == resource.attempt
            and record.generation == resource.generation)


def reconcile(records: Iterable[LaunchRecord], inventory: Inventory,
              ownership: Ownership) -> SweepReport:
    """Join durable launch records to a provider inventory in both directions."""
    records = list(records)
    for record in records:
        if not isinstance(record, LaunchRecord):
            raise InventoryError("records must be LaunchRecord values")

    conflicts: list = []
    # Collapse duplicate resource ids *before* partitioning, so a single id
    # that reports both owned and foreign fields is one conflict rather than
    # two records.  A conflicted id is then excluded from matching, binding and
    # orphaning alike: a resource we cannot identify is never actioned.
    resources = _dedupe_resources(inventory.resources, conflicts)
    conflicted_ids: set = {rid for c in conflicts for rid in c.resource_ids}

    owned = [r for r in resources
             if ownership.owns(r) and r.resource_id not in conflicted_ids]
    foreign = tuple(r for r in resources if not ownership.owns(r))

    by_op: dict = {}
    by_id: dict = {}
    for resource in owned:
        by_op.setdefault(resource.operation_id, []).append(resource)
        by_id.setdefault(resource.resource_id, []).append(resource)

    # A ledger that names one operation or one resource twice is unknown, never
    # a silent pick: only the first record for an identity is considered.
    seen_ops: set = set()
    seen_ids: dict = {}
    unique_records: list = []
    for record in records:
        if record.operation_id in seen_ops:
            conflicts.append(Conflict(
                "duplicate", record.operation_id, (),
                "one operation id appears in several launch records"))
            continue
        seen_ops.add(record.operation_id)
        if record.resource_id is not None:
            prior = seen_ids.get(record.resource_id)
            if prior is not None:
                conflicts.append(Conflict(
                    "duplicate", record.operation_id, (record.resource_id,),
                    f"resource {record.resource_id} is bound to more than one "
                    f"operation ({prior} and {record.operation_id})"))
                continue
            seen_ids[record.resource_id] = record.operation_id
        unique_records.append(record)

    matched: list = []
    unresolved: list = []
    bindings: list = []
    claimed: set = set()

    for record in unique_records:
        if not _record_in_scope(record, ownership):
            conflicts.append(Conflict(
                "scope", record.operation_id, (),
                "launch record is outside the sweep ownership scope"))
            continue
        hits = list(by_op.get(record.operation_id, []))
        pending_binding = None
        if record.resource_id is not None:
            named = [r for r in hits if r.resource_id == record.resource_id]
            extra = [r for r in hits if r.resource_id != record.resource_id]
            if extra:
                conflicts.append(Conflict(
                    "duplicate", record.operation_id,
                    tuple(sorted(r.resource_id for r in hits)),
                    "one operation identity maps to several provider resources"))
            if not named:
                # The named resource may exist under a *different* operation id
                # (tag drift or a reused id): that is a conflict, not our
                # orphan, and must never authorise a stop.
                drifted = sorted({r.operation_id
                                  for r in by_id.get(record.resource_id, [])})
                if drifted:
                    conflicts.append(Conflict(
                        "identity", record.operation_id, (record.resource_id,),
                        f"resource {record.resource_id} is bound to operation "
                        f"{record.operation_id} but the provider reports it "
                        f"under {', '.join(drifted)}"))
                    conflicted_ids.add(record.resource_id)
                unresolved.append(record)
                continue
            target = named[0]
        else:
            if not hits:
                unresolved.append(record)
                continue
            if len(hits) > 1:
                conflicts.append(Conflict(
                    "duplicate", record.operation_id,
                    tuple(sorted(r.resource_id for r in hits)),
                    "lost reply then two creates: refusing a silent pick"))
                continue
            target = hits[0]
            pending_binding = (record.operation_id, target.resource_id)

        if target.generation != record.generation:
            conflicts.append(Conflict(
                "generation", record.operation_id, (target.resource_id,),
                f"record generation {record.generation} != provider "
                f"generation {target.generation}"))
            conflicted_ids.add(target.resource_id)
            continue
        if not _identity_matches(record, target):
            conflicts.append(Conflict(
                "identity", record.operation_id, (target.resource_id,),
                "launch record identity does not match the provider resource"))
            conflicted_ids.add(target.resource_id)
            continue

        claimed.add(target.resource_id)
        matched.append((record, target))
        if pending_binding is not None:
            bindings.append(pending_binding)

    orphan_candidates = tuple(
        resource for resource in owned
        if resource.resource_id not in claimed
        and resource.resource_id not in conflicted_ids)

    complete = inventory.complete
    unaccounted = tuple(r for r in unresolved if r.resource_id is None)
    confirmed = orphan_candidates if (complete and not conflicts and not unaccounted) else ()

    return SweepReport(
        complete=complete,
        matched=tuple(matched),
        orphans=tuple(confirmed),
        orphan_candidates=orphan_candidates,
        unresolved=tuple(unresolved),
        conflicts=tuple(conflicts),
        foreign=foreign,
        unread=inventory.unread,
        # A partial view never writes a binding: only a complete sweep may
        # persist the readback that resolves a lost create reply.
        bindings=tuple(bindings) if complete else (),
        pages_read=inventory.pages_read,
        resources_seen=len(inventory.resources),
    )


def render_report(report: SweepReport, *, redactor: Redactor = DEFAULT_REDACTOR) -> str:
    """A short, redacted summary safe for a board or an operator log."""
    lines = [
        f"inventory sweep — {'complete' if report.complete else 'INCOMPLETE'}"
        f" ({report.pages_read} page(s), {report.resources_seen} resource(s))",
        f"matched={len(report.matched)} orphans={len(report.orphans)}"
        f" candidates={len(report.orphan_candidates)}"
        f" unresolved={len(report.unresolved)} conflicts={len(report.conflicts)}"
        f" foreign={len(report.foreign)}",
    ]
    if report.orphans:
        lines.append("owned orphans: " + ", ".join(s.resource_id for s in report.orphans))
    if report.orphan_candidates and not report.orphans:
        lines.append("orphan candidates (awaiting a complete sweep): "
                     + ", ".join(s.resource_id for s in report.orphan_candidates))
    if report.unresolved_operation_ids:
        lines.append("unresolved operations: " + ", ".join(report.unresolved_operation_ids))
    for conflict in report.conflicts:
        lines.append(f"conflict [{conflict.kind}] {conflict.operation_id}: {conflict.detail}")
    for page in report.unread:
        lines.append(f"unread page at cursor {page.cursor!r}: {page.error}")
    if report.foreign:
        lines.append("foreign (quarantined): " + ", ".join(s.resource_id for s in report.foreign))
    return redactor.redact("\n".join(lines))


class Ledger:
    """A durable, restart-safe store of launch intents.

    Layout::

        intents/<sha256(operation_id)>.json   one fsynced intent per operation
        orphans.json                          last confirmed owned-orphan set
    """

    def __init__(self, root):
        self.root = Path(root)
        self.intents = self.root / "intents"
        self.orphans_path = self.root / "orphans.json"

    def _path(self, operation_id):
        key = hashlib.sha256(_token(operation_id, "operation_id").encode("utf-8")).hexdigest()
        return self.intents / f"{key}.json"

    def record(self, record: LaunchRecord) -> LaunchRecord:
        """Store intent *before* the provider effect; idempotent for one intent."""
        if not isinstance(record, LaunchRecord):
            raise InventoryError("record needs a LaunchRecord")
        path = self._path(record.operation_id)
        existing = self.get(record.operation_id)
        if existing is not None:
            if _identity_key(existing) != _identity_key(record):
                raise InventoryError(
                    f"operation {record.operation_id} already names a different intent")
            if existing.resource_id != record.resource_id and existing.resource_id is not None:
                raise InventoryError(
                    f"operation {record.operation_id} is already bound to "
                    f"{existing.resource_id}; use bind() to read back")
            return existing
        _atomic_write(path, json.dumps(record.to_dict(), sort_keys=True).encode("utf-8"))
        return record

    def bind(self, operation_id: str, resource_id: str) -> LaunchRecord:
        """Persist the readback binding; idempotent, never a rebind to a live id."""
        record = self.get(operation_id)
        if record is None:
            raise InventoryError(f"no launch intent for operation {operation_id}")
        bound = record.bind(resource_id)
        if bound is not record:
            _atomic_write(self._path(operation_id),
                          json.dumps(bound.to_dict(), sort_keys=True).encode("utf-8"))
        return bound

    def get(self, operation_id: str) -> LaunchRecord | None:
        path = self._path(operation_id)
        try:
            payload = json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise InventoryError(f"unreadable launch intent {operation_id}: {exc}") from None
        return LaunchRecord.from_dict(payload)

    def records(self) -> tuple:
        if not self.intents.is_dir():
            return ()
        found = []
        for path in sorted(self.intents.glob("*.json")):
            try:
                found.append(LaunchRecord.from_dict(json.loads(path.read_bytes())))
            except (OSError, ValueError) as exc:
                raise InventoryError(f"unreadable launch intent {path.name}: {exc}") from None
        return tuple(found)

    def read_orphans(self) -> tuple:
        try:
            payload = json.loads(self.orphans_path.read_bytes())
        except FileNotFoundError:
            return ()
        except (OSError, ValueError) as exc:
            raise InventoryError(f"unreadable orphan set: {exc}") from None
        if not isinstance(payload, list) or any(not isinstance(i, str) for i in payload):
            raise InventoryError("orphan set must be a list of resource ids")
        return tuple(payload)

    def write_orphans(self, resource_ids: Iterable[str]) -> tuple:
        ids = tuple(sorted(set(resource_ids)))
        _atomic_write(self.orphans_path,
                      json.dumps(list(ids), sort_keys=True).encode("utf-8"))
        return ids


class Sweeper:
    """Read the provider inventory and reconcile it against one ledger."""

    def __init__(self, ledger: Ledger, reader: Reader, ownership: Ownership, *,
                 redactor: Redactor = DEFAULT_REDACTOR):
        self.ledger = ledger
        self.reader = reader
        self.ownership = ownership
        self.redactor = redactor

    def sweep(self, *, max_pages: int = MAX_PAGES) -> SweepReport:
        """Run one sweep: read every page, reconcile, persist bindings/orphans.

        A binding is written only by a *complete* sweep -- a partial view may
        be missing the second resource a silent pick would hide, and a binding
        is irreversible.  Confirmed orphans are likewise written only by a
        complete, conflict-free sweep.  Both are idempotent, so a lost create
        reply is resolved by readback once and never re-issued.
        """
        inventory = read_inventory(self.reader, self.ownership.provider, max_pages=max_pages)
        report = reconcile(self.ledger.records(), inventory, self.ownership)
        if report.complete:
            for operation_id, resource_id in report.bindings:
                self.ledger.bind(operation_id, resource_id)
        if report.actionable:
            self.ledger.write_orphans(s.resource_id for s in report.orphans)
        return report

    def render(self, report: SweepReport) -> str:
        return render_report(report, redactor=self.redactor)


__all__ = [
    "BOUND", "Conflict", "INTENDED", "Inventory", "InventoryError", "LaunchRecord",
    "Ledger", "Ownership", "Page", "Reader", "Resource", "SCHEMA", "SweepReport",
    "Sweeper", "read_inventory", "reconcile", "render_report",
]
