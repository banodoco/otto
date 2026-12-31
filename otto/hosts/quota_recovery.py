"""MQ-5: protect work through release and recovery.

``fleet_quota_writer`` reserves, buys and releases one machine against one
protected store; ``worker_checkpoint``, ``worker_drain``, ``worker_retirement``
and ``worker_recovery`` save, stop, account for and resume work. This module is
the join, and the four rules it adds are the ones those modules cannot enforce
alone.

Every host mutation passes one gate
-----------------------------------

:class:`HostMutationGuard` wraps the provider the writer is built with, and the
task driver the retirer is built with, so a stop, a termination, the AW-3 task
adapter's host-wide ``stop_task`` and a disk growth all reach the same decision.
Only a host registered ``EXCLUSIVE_DISPOSABLE``, with a recorded disposal
authority whose evidence is a verified checkpoint (or an explicit statement that
no work ever ran on it), and with no other live assignment, may be stopped or
terminated. A host no one registered is presumed pre-existing. A refused call
never reaches the provider, and an allowed destructive call reaches it once: the
claim is written before the effect, so a retry reads the provider back instead of
repeating it.

A job that ended is not a machine that left
-------------------------------------------

The EC2 task adapter reports the job as ``stopped`` when the command exits and
also when it stops the host. :class:`DispositionVerdict` keeps the two apart. The
retirer's capacity release here only records that the *job* exited
(:class:`JobExitCapacity`); the machine's quota slot comes back only through
:meth:`QuotaRecoveryCoordinator.confirm_verified_release`, which reads the
provider. A stop alone frees nothing.

One close, one release
----------------------

:meth:`QuotaRecoveryCoordinator.close_assignment` authenticates the caller against
the appointment authority before it adopts a host, writes an assignment or a
disposal authority, or lets the retirer near the task adapter. It then fences on
the allocation's exact ``operation/attempt/generation``, ends only the named
assignment, drains and verifies a checkpoint before any stop, and frees the slot
at most once. The work whose checkpoint is the evidence is the one the work
source says *this project* claimed, and only a checkpoint whose whole identity
(workspace, run, task, repo, issue, holder, generation, attempt) matches it is
evidence; a request's own assignment must equal it. A forced-loss close needs the
cancellation authority and an arrived deadline whether or not a job is retired. An
assignment that is ``active`` *or* ``draining`` is live work: neither a close nor
the gate disposes of a host that still carries one. A replay of an old close, or
a retry carrying a terminated predecessor's identity, changes nothing and
revives nothing. :meth:`~QuotaRecoveryCoordinator.reopen` admits a new attempt
only at a strictly newer generation than any terminated one, as recorded by the
Fleet store itself in the same transaction as the release.

Disk growth is budgeted before it is bought
-------------------------------------------

The provider is asked to grow a disk only against a ``DiskGrowth`` the Fleet
writer reserved for an authorised actor, in the same transaction that charged the
storage budget. :meth:`QuotaRecoveryCoordinator.grow_disk` reserves, grows,
and then confirms the growth on a provider readback, or cancels it when the
the guard positively refused it before submission; :meth:`HostMutationGuard.grow_disk`
refuses a call that carries no live reservation. A provider call that failed after
it may have been submitted (a lost reply to an asynchronous growth) never refunds the
charge: it stays reserved and escalated until a readback shows the disk.

The watcher does not need new starts
------------------------------------

:class:`CleanupWatcher` never calls ``reserve_and_launch``. Under a paused,
expired or cleanup-only configuration it still settles unclaimed machines,
confirms releases the provider already shows, reconciles storage and disposes of
expired exclusive machines that are drained. Expiry blocks grants; it never
authorises touching a shared host or work that is not off the machine, and each
such item is returned as an :class:`Escalation` for the cleanup owner. A claimed
machine whose launch is still unsettled when its lease or lifetime ends is
escalated too: no pause hides it.
"""

from __future__ import annotations

import inspect
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Iterator, Mapping, Protocol

from ..core.machine_quotas import (
    CLOSED_STATES,
    InventoryReading,
    ProviderHost,
    QuotaError,
)
from .fleet_quota_writer import (
    AppointmentAuthority,
    AuthorityQuery,
    DiskGrowth,
    FleetAllocation,
    FleetDecision,
    FleetQuotaRefused,
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    StorageReading,
)
from .worker_checkpoint import Assignment, CheckpointStore
from .worker_drain import Code as DrainCode
from .worker_drain import DrainCoordinator, Identity, Reason, StopDriver
# ``worker_drain`` puts ``deploy/aws`` on the import path before this line runs.
from driver.errors import NotOwner  # noqa: E402
from .worker_limits import LimitRequest
from .worker_recovery import (
    AdmissionEvidence,
    Observation,
    RecoveryDecision,
    RecoveryLedger,
    RecoveryRequest,
    ReleaseEvidence,
    State as ObservedState,
    plan_recovery,
)
from .worker_recovery import Outcome as RecoveryOutcomeKind
from .worker_retirement import Receipt as RetirementReceipt
from .worker_retirement import Retirer, RetirementStore

GONE = ("terminated", "pooled")
"""Provider states that mean the machine has left: the only evidence that frees a slot."""

UNSETTLED = ("reserved", "booting", "uncertain")

CLAIM_GRACE_SECONDS = 900
"""How long after reservation a machine may stay unclaimed before the watcher settles it."""


# --------------------------------------------------------------------------- #
# Ownership classes and refusals
# --------------------------------------------------------------------------- #

class HostOwnershipClass(str, Enum):
    """Whose machine this is. Only the first may ever be stopped or destroyed here."""

    EXCLUSIVE_DISPOSABLE = "exclusive-disposable"
    SHARED = "shared"
    LOCAL = "local"
    PRE_EXISTING = "pre-existing"
    INDEPENDENT = "independent"


class Mutation(str, Enum):
    """Every way this module can change a host. A new one must be added here."""

    STOP = "stop"
    STOP_TASK = "stop_task"
    TERMINATE = "terminate"
    GROW_DISK = "grow_disk"


_DESTRUCTIVE = (Mutation.STOP, Mutation.STOP_TASK, Mutation.TERMINATE)
_FAMILY = {Mutation.STOP: "stop", Mutation.STOP_TASK: "stop", Mutation.TERMINATE: "terminate"}
"""A task adapter's stop and a host stop are one effect, so they share one claim."""

EVIDENCE_KINDS = ("checkpoint", "no-work", "forced-loss")


class HostMutationRefused(QuotaError):
    """The gate refused a host mutation. The provider was not called."""


# --------------------------------------------------------------------------- #
# The durable book: ownership, authority, once-only claims, assignments, fences
# --------------------------------------------------------------------------- #

_SCHEMA = """
CREATE TABLE IF NOT EXISTS hosts (
    host_id TEXT PRIMARY KEY, ownership TEXT NOT NULL, allocation_id TEXT, registered_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS disposals (
    host_id TEXT PRIMARY KEY, allocation_id TEXT, authorized_by TEXT NOT NULL,
    evidence_kind TEXT NOT NULL, evidence_ref TEXT NOT NULL, at REAL NOT NULL, project TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS sent (
    allocation_id TEXT NOT NULL, host_id TEXT NOT NULL, family TEXT NOT NULL, at REAL NOT NULL,
    PRIMARY KEY (allocation_id, host_id, family));
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, host_id TEXT NOT NULL, mutation TEXT NOT NULL,
    outcome TEXT NOT NULL, code TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assignments (
    allocation_id TEXT NOT NULL, project TEXT NOT NULL, holder TEXT NOT NULL, state TEXT NOT NULL,
    opened_at REAL NOT NULL, closed_at REAL, PRIMARY KEY (allocation_id, project));
CREATE TABLE IF NOT EXISTS terminated (
    demand_key TEXT NOT NULL, operation_id TEXT NOT NULL, attempt_id TEXT NOT NULL, generation INTEGER NOT NULL,
    allocation_id TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (demand_key, operation_id, attempt_id, generation));
CREATE TABLE IF NOT EXISTS job_exits (
    operation_id TEXT NOT NULL, generation INTEGER NOT NULL, at REAL NOT NULL, PRIMARY KEY (operation_id, generation));
CREATE TRIGGER IF NOT EXISTS audit_is_never_edited BEFORE UPDATE ON audit
    BEGIN SELECT RAISE(ABORT, 'the mutation audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_is_never_deleted BEFORE DELETE ON audit
    BEGIN SELECT RAISE(ABORT, 'the mutation audit is append-only'); END;
"""


@dataclass(frozen=True)
class HostRecord:
    host_id: str
    ownership: HostOwnershipClass
    allocation_id: str | None


@dataclass(frozen=True)
class DisposalAuthority:
    """Who may destroy this host and why that is safe: the evidence the work is off it."""

    host_id: str
    allocation_id: str | None
    authorized_by: str
    evidence_kind: str
    evidence_ref: str


@dataclass(frozen=True)
class Gate:
    """One decision. ``first`` is true for the call that owns the effect."""

    allowed: bool
    code: str = ""
    detail: str = ""
    first: bool = False


@dataclass(frozen=True)
class AuditEntry:
    sequence: int
    host_id: str
    mutation: str
    outcome: str
    code: str


@dataclass(frozen=True)
class Effect:
    """What a guarded call did: ``sent`` is false when an earlier call already owns the effect."""

    sent: bool
    value: Any = None


class RecoveryBook:
    """One SQLite file shared by every controller and the watcher.

    Each call is one ``BEGIN IMMEDIATE`` transaction, so a claim, a registration
    and a gate decision are never torn apart by a second process.
    """

    def __init__(self, path: str | os.PathLike) -> None:
        self.path = os.fspath(path)
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.executescript(_SCHEMA)
        finally:
            db.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    # ----- ownership --------------------------------------------------------------

    @staticmethod
    def _record(row: sqlite3.Row | None) -> HostRecord | None:
        return None if row is None else HostRecord(
            row["host_id"], HostOwnershipClass(row["ownership"]), row["allocation_id"])

    def host(self, host_id: str) -> HostRecord | None:
        with self._tx() as db:
            return self._record(db.execute("SELECT * FROM hosts WHERE host_id = ?", (host_id,)).fetchone())

    def register(self, host_id: str, ownership: HostOwnershipClass, allocation_id: str | None, now: float
                 ) -> HostRecord:
        """Classify a host. A protected host is never silently promoted to disposable."""

        ownership = HostOwnershipClass(ownership)
        with self._tx() as db:
            current = self._record(db.execute("SELECT * FROM hosts WHERE host_id = ?", (host_id,)).fetchone())
            if (current is not None and current.ownership is not HostOwnershipClass.EXCLUSIVE_DISPOSABLE
                    and ownership is HostOwnershipClass.EXCLUSIVE_DISPOSABLE):
                raise HostMutationRefused(
                    "ownership-conflict", f"{host_id} is registered {current.ownership.value}; "
                                          "it cannot become disposable here")
            db.execute("INSERT INTO hosts VALUES (?, ?, ?, ?) ON CONFLICT (host_id) DO UPDATE SET "
                       "ownership = excluded.ownership, allocation_id = excluded.allocation_id",
                       (host_id, ownership.value, allocation_id, now))
            return HostRecord(host_id, ownership, allocation_id)

    def authorize_disposal(self, host_id: str, authorized_by: str, kind: str, ref: str, now: float,
                           project: str = "") -> DisposalAuthority:
        """Record why this exclusive host may be destroyed. The first record stands.

        ``project`` is the assignment whose close is disposing of the host: the one
        live assignment the gate does not count against the disposal. A later
        closer takes it over only once the earlier one is no longer live.
        """

        if kind not in EVIDENCE_KINDS or not ref:
            raise QuotaError("invalid-value", f"disposal evidence must be one of {EVIDENCE_KINDS} with a reference")
        with self._tx() as db:
            record = self._record(db.execute("SELECT * FROM hosts WHERE host_id = ?", (host_id,)).fetchone())
            if record is None or record.ownership is not HostOwnershipClass.EXCLUSIVE_DISPOSABLE:
                held = "unregistered (presumed pre-existing)" if record is None else record.ownership.value
                self._audit(db, host_id, "authorize", "refused", "disposal-unauthorised",
                            f"host is {held}", now)
                raise HostMutationRefused("disposal-unauthorised", f"{host_id} is {held}; nothing may dispose of it")
            db.execute("INSERT OR IGNORE INTO disposals VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (host_id, record.allocation_id, authorized_by, kind, ref, now, project))
            db.execute("UPDATE disposals SET project = ? WHERE host_id = ? AND project != ? AND NOT EXISTS ("
                       "SELECT 1 FROM assignments a WHERE a.allocation_id IS disposals.allocation_id "
                       "AND a.project = disposals.project AND a.state IN ('active', 'draining'))",
                       (project, host_id, project))
            row = db.execute("SELECT * FROM disposals WHERE host_id = ?", (host_id,)).fetchone()
            return DisposalAuthority(host_id, row["allocation_id"], row["authorized_by"], row["evidence_kind"],
                                     row["evidence_ref"])

    # ----- the gate -------------------------------------------------------------------

    @staticmethod
    def _audit(db: sqlite3.Connection, host_id: str, mutation: str, outcome: str, code: str, detail: str,
               now: float) -> None:
        db.execute("INSERT INTO audit (at, host_id, mutation, outcome, code, detail) VALUES (?, ?, ?, ?, ?, ?)",
                   (now, host_id, mutation, outcome, code, detail))

    def gate(self, host_id: str, mutation: Mutation, family: str | None, now: float, *, claim: bool) -> Gate:
        """Decide one mutation. With ``claim`` the first allowed caller owns the effect."""

        with self._tx() as db:
            record = self._record(db.execute("SELECT * FROM hosts WHERE host_id = ?", (host_id,)).fetchone())
            ownership = record.ownership if record else HostOwnershipClass.PRE_EXISTING
            refusal: tuple[str, str] | None = None
            if ownership is not HostOwnershipClass.EXCLUSIVE_DISPOSABLE:
                refusal = (f"{ownership.value}-host-protected",
                           f"{host_id} is {ownership.value}"
                           + ("" if record else " by default: no one registered it as disposable")
                           + f"; {mutation.value} is not allowed")
            elif mutation in _DESTRUCTIVE:
                # A draining assignment's work is not yet shown to be off the host; only the assignment
                # whose close is disposing of it (recorded with the disposal authority) is not counted.
                live = db.execute(
                    "SELECT COUNT(*) FROM assignments WHERE allocation_id IS ? AND (state = 'active' OR "
                    "(state = 'draining' AND project NOT IN (SELECT project FROM disposals WHERE host_id = ?)))",
                    (record.allocation_id, host_id)).fetchone()[0]
                authority = db.execute("SELECT allocation_id FROM disposals WHERE host_id = ?",
                                       (host_id,)).fetchone()
                if live:
                    refusal = ("assignments-active", f"{host_id} still runs {live} other assignment(s)")
                elif authority is None or authority["allocation_id"] != record.allocation_id:
                    refusal = ("disposal-unauthorised",
                               f"{host_id} has no recorded disposal authority with verified drain evidence")
            if refusal is not None:
                self._audit(db, host_id, mutation.value, "refused", *refusal, now)
                return Gate(False, *refusal)
            if not claim:
                return Gate(True)
            first = db.execute("INSERT OR IGNORE INTO sent VALUES (?, ?, ?, ?)",
                               (record.allocation_id or "", host_id, family or _FAMILY.get(mutation, mutation.value),
                                now)).rowcount == 1
            self._audit(db, host_id, mutation.value, "sent" if first else "suppressed",
                        "" if first else "already-requested", "", now)
            return Gate(True, first=first)

    def audit(self) -> tuple[AuditEntry, ...]:
        with self._tx() as db:
            return tuple(AuditEntry(row["seq"], row["host_id"], row["mutation"], row["outcome"], row["code"])
                         for row in db.execute("SELECT * FROM audit ORDER BY seq"))

    # ----- assignments ----------------------------------------------------------------------

    def open_assignment(self, allocation_id: str, project: str, holder: str, now: float) -> None:
        with self._tx() as db:
            db.execute("INSERT OR IGNORE INTO assignments VALUES (?, ?, ?, 'active', ?, NULL)",
                       (allocation_id, project, holder, now))

    def begin_close(self, allocation_id: str, project: str, holder: str, now: float) -> tuple[str, ...]:
        """Mark this assignment draining and return every *other* live one, active or still draining."""

        with self._tx() as db:
            db.execute("INSERT OR IGNORE INTO assignments VALUES (?, ?, ?, 'active', ?, NULL)",
                       (allocation_id, project, holder, now))
            db.execute("UPDATE assignments SET state = 'draining' WHERE allocation_id = ? AND project = ? "
                       "AND state = 'active'", (allocation_id, project))
            return tuple(row["project"] for row in db.execute(
                "SELECT project FROM assignments WHERE allocation_id = ? AND project != ? "
                "AND state IN ('active', 'draining') ORDER BY project", (allocation_id, project)))

    def finish_close(self, allocation_id: str, project: str, now: float) -> None:
        with self._tx() as db:
            db.execute("UPDATE assignments SET state = 'closed', closed_at = ? WHERE allocation_id = ? "
                       "AND project = ? AND state != 'closed'", (now, allocation_id, project))

    def assignments(self, allocation_id: str) -> dict[str, str]:
        """``{project: state}``."""

        with self._tx() as db:
            return {row["project"]: row["state"] for row in db.execute(
                "SELECT project, state FROM assignments WHERE allocation_id = ? ORDER BY project", (allocation_id,))}

    # ----- fences and job exits -----------------------------------------------------------------

    def record_terminated(self, allocation: FleetAllocation, now: float) -> None:
        identity = allocation.identity
        with self._tx() as db:
            db.execute("INSERT OR IGNORE INTO terminated VALUES (?, ?, ?, ?, ?, ?)",
                       (str(allocation.demand), identity.operation_id, identity.attempt_id, identity.generation,
                        allocation.allocation_id, now))

    def terminated(self, demand: object) -> tuple[LimitRequest, ...]:
        with self._tx() as db:
            return tuple(LimitRequest(row["operation_id"], row["attempt_id"], row["generation"])
                         for row in db.execute("SELECT * FROM terminated WHERE demand_key = ? ORDER BY generation",
                                               (str(demand),)))

    def record_job_exit(self, operation_id: str, generation: int, now: float) -> None:
        with self._tx() as db:
            db.execute("INSERT OR IGNORE INTO job_exits VALUES (?, ?, ?)", (operation_id, generation, now))

    def job_exited(self, operation_id: str, generation: int) -> bool:
        with self._tx() as db:
            return db.execute("SELECT 1 FROM job_exits WHERE operation_id = ? AND generation = ?",
                              (operation_id, generation)).fetchone() is not None


# --------------------------------------------------------------------------- #
# The guard
# --------------------------------------------------------------------------- #

class HostMutationGuard:
    """The one gate in front of the provider and the task adapter.

    Build the :class:`~otto.hosts.fleet_quota_writer.FleetQuotaWriter` with the
    guard as its provider. The read methods pass straight through; a stop or a
    release is decided by :meth:`perform` before the provider hears of it.
    """

    def __init__(self, provider: object, book: RecoveryBook, *, clock: Callable[[], float]) -> None:
        self._provider = provider
        self.book = book
        self._clock = clock

    @property
    def fixture(self) -> bool:
        return getattr(self._provider, "fixture", False)

    @property
    def contract_version(self) -> str:
        return self._provider.contract_version

    # ----- reads and purchases pass through ---------------------------------------------------------

    def provision(self, client_token: str, host_class: str, lease_seconds: int,
                  metadata: Mapping[str, str]) -> ProviderHost:
        return self._provider.provision(client_token, host_class, lease_seconds, metadata)

    def describe_by_token(self, client_token: str) -> ProviderHost | None:
        return self._provider.describe_by_token(client_token)

    def list_inventory(self) -> InventoryReading:
        return self._provider.list_inventory()

    def reconcile_storage(self, host_id: str) -> StorageReading:
        return self._provider.reconcile_storage(host_id)

    # ----- classification and authority --------------------------------------------------------------

    def register(self, host_id: str, ownership: HostOwnershipClass, *, allocation_id: str | None = None
                 ) -> HostRecord:
        return self.book.register(host_id, ownership, allocation_id, self._clock())

    def record(self, host_id: str) -> HostRecord | None:
        return self.book.host(host_id)

    def ownership_of(self, host_id: str) -> HostOwnershipClass:
        """Unregistered hosts are presumed pre-existing, never disposable."""

        record = self.book.host(host_id)
        return record.ownership if record else HostOwnershipClass.PRE_EXISTING

    def authorize_disposal(self, host_id: str, *, authorized_by: str, evidence_kind: str, evidence_ref: str,
                           project: str = "") -> DisposalAuthority:
        return self.book.authorize_disposal(host_id, authorized_by, evidence_kind, evidence_ref, self._clock(),
                                            project)

    def audit(self) -> tuple[AuditEntry, ...]:
        return self.book.audit()

    # ----- the gate ---------------------------------------------------------------------------------------

    def preflight(self, mutation: Mutation, host_id: str) -> Gate:
        """Would this be allowed? Writes nothing and claims nothing."""

        return self.book.gate(host_id, mutation, None, self._clock(), claim=False)

    def perform(self, mutation: Mutation, host_id: str, effect: Callable[[], Any], *, family: str | None = None
                ) -> Effect:
        """Run ``effect`` only if the gate allows it and no earlier call already owns it.

        ``HostMutationRefused`` is raised before ``effect`` is touched. The claim
        is committed before the effect, so a crash or a lost reply leaves the
        mutation claimed and a retry returns ``Effect(sent=False)`` for the
        caller to read back.
        """

        gate = self.book.gate(host_id, mutation, family, self._clock(), claim=True)
        if not gate.allowed:
            raise HostMutationRefused(gate.code, gate.detail)
        if not gate.first:
            return Effect(False)
        return Effect(True, effect())

    def stop_host(self, host_id: str) -> None:
        self.perform(Mutation.STOP, host_id, lambda: self._provider.stop_host(host_id))

    def release_host(self, host_id: str) -> None:
        self.perform(Mutation.TERMINATE, host_id, lambda: self._provider.release_host(host_id))

    def grow_disk(self, host_id: str, growth: DiskGrowth, *, store: FleetQuotaStore | None = None,
                  submit: Callable[[str], Any] | None = None) -> Effect:
        """Grow ``host_id``'s disk to ``growth.target_gib``, only against a live Fleet reservation.

        ``growth`` must be a disk growth the Fleet writer reserved for this host, and
        it is read back from ``store`` here: a made-up or settled one, one for another
        host, or none at all is refused before the provider is reached. The claim is
        per growth, so a retry reads the disk back instead of growing it twice.
        ``submit`` is the writer's ``mark_disk_growth_submitted``: it runs after the
        claim and immediately before the provider call, so from then on the growth is
        recorded as possibly sent and its charge can no longer be returned unseen.
        """

        if not isinstance(growth, DiskGrowth) or store is None or submit is None:
            raise HostMutationRefused(
                "growth-unbudgeted", f"{host_id} may grow only against a Fleet storage reservation; none was given")
        try:
            reserved = store.disk_growth(growth.growth_id)
            allocation = store.allocation(reserved.allocation_id)
        except FleetQuotaRefused as refusal:
            raise HostMutationRefused("growth-unbudgeted", f"no Fleet reservation {growth.growth_id}: "
                                                           f"{refusal.detail}") from refusal
        if reserved != growth or reserved.state != "reserved":
            raise HostMutationRefused("growth-unbudgeted",
                                      f"{growth.growth_id} is {reserved.state}, not a live reservation of {growth}")
        if allocation.provider_host_id != host_id or not allocation.counted:
            raise HostMutationRefused("growth-unbudgeted",
                                      f"{growth.growth_id} was reserved for {allocation.allocation_id}, not {host_id}")
        if not hasattr(self._provider, "grow_disk"):
            raise HostMutationRefused("mutation-unsupported", "the provider has no disk growth operation")

        def effect() -> Any:
            submit(growth.growth_id)
            return self._provider.grow_disk(host_id, growth.target_gib)

        return self.perform(Mutation.GROW_DISK, host_id, effect, family=f"grow:{growth.growth_id}")

    def guard_driver(self, driver: StopDriver, host_of: Callable[[str, str], str]) -> "GuardedTaskDriver":
        return GuardedTaskDriver(driver, self, host_of)


class GuardedTaskDriver:
    """A :class:`~otto.hosts.worker_drain.StopDriver` whose ``stop`` passes the gate.

    The EC2 task adapter's ``stop_task`` stops the whole host, so a stop for a job
    on a host that is not exclusive and drained is refused as ``NotOwner``: the
    drain coordinator reads that as "nothing was transmitted". ``host_of`` maps
    ``(operation_id, resource_id)`` to the provider host id the job runs on.
    """

    def __init__(self, driver: StopDriver, guard: HostMutationGuard, host_of: Callable[[str, str], str]) -> None:
        self._driver, self._guard, self._host_of = driver, guard, host_of

    def inspect(self, operation_id: str) -> Mapping[str, Any]:
        return self._driver.inspect(operation_id)

    def reconcile(self, operation_id: str) -> Mapping[str, Any]:
        return self._driver.reconcile(operation_id)

    def drain(self, operation_id: str, *, checkpoint_ref: str) -> Mapping[str, Any]:
        return self._driver.drain(operation_id, checkpoint_ref=checkpoint_ref)

    def stop(self, operation_id: str, *, reason: str, expected_resource_id: str = "") -> Mapping[str, Any]:
        host_id = self._host_of(operation_id, expected_resource_id)
        try:
            effect = self._guard.perform(
                Mutation.STOP_TASK, host_id,
                lambda: self._driver.stop(operation_id, reason=reason, expected_resource_id=expected_resource_id))
        except HostMutationRefused as refused:
            raise NotOwner(f"{refused.code}: {refused.detail}", operation_id=operation_id, host_id=host_id) from refused
        return effect.value if effect.sent else self._driver.reconcile(operation_id)


class JobExitCapacity:
    """The retirer's capacity port: it records that a *job* exited and frees no machine slot."""

    def __init__(self, book: RecoveryBook, clock: Callable[[], float]) -> None:
        self._book, self._clock = book, clock

    def release(self, operation_id: str, generation: int) -> None:
        self._book.record_job_exit(operation_id, generation, self._clock())


# --------------------------------------------------------------------------- #
# Job completion versus machine disposition
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class DispositionVerdict:
    """What is true of the job, and separately of the machine and its slot.

    ``slot_free`` is true only once the quota store has recorded a release the
    provider confirmed. A completed job never makes it true.
    """

    allocation_id: str
    job_state: str | None
    job_completed: bool
    machine_state: str
    machine_released: bool
    slot_state: str
    slot_free: bool
    retained_storage_gib: int
    storage_verified: bool
    code: str
    detail: str


def verify_machine_disposition(provider: object, store: FleetQuotaStore, allocation_id: str, *,
                               job_state: str | None = None) -> DispositionVerdict:
    """Read the provider and the store and say where the machine and the slot stand.

    ``job_state`` is the task adapter's word (``"stopped"`` when the command
    exited, and also when the host was stopped). It only fills the job half.
    """

    allocation = store.allocation(allocation_id)
    host = provider.describe_by_token(allocation.provider_token)
    machine = "missing" if host is None else host.state
    released = host is not None and host.state in GONE and allocation.provider_host_id in (None, host.host_id)
    storage = provider.reconcile_storage(host.host_id) if released else None
    free = allocation.state in CLOSED_STATES
    job_done = job_state == "stopped"
    if free:
        code, detail = "released", "the slot was freed on a provider readback"
    elif released:
        code, detail = "release-unrecorded", f"the provider shows the machine {machine}; confirm the release to free the slot"
    elif host is None:
        code, detail = "machine-unverified", "the provider reports no machine; absence is not evidence"
    elif host.state == "stopped":
        code, detail = "machine-stopped-held", "the host is stopped but still assigned; its slot and disk stay charged"
    elif job_done:
        code, detail = "job-done-machine-held", "the job ended but the machine is still running; its slot stays held"
    else:
        code, detail = "machine-held", f"the machine is {machine}"
    return DispositionVerdict(
        allocation_id, job_state, job_done, machine, released, allocation.state, free, allocation.retained_storage_gib,
        storage is not None and storage.verified is True, code, detail)


# --------------------------------------------------------------------------- #
# Requests and results
# --------------------------------------------------------------------------- #

class Disposition(str, Enum):
    """What a close asks of the machine."""

    STOP = "stop"          # park it: the slot and disk stay held
    RELEASE = "release"    # terminate or pool it, then free the slot on evidence


@dataclass(frozen=True)
class CloseRequest:
    """End one assignment on one allocation.

    ``identity`` is the exact ``operation/attempt/generation`` the caller believes
    is live: a close for any other identity is stale and does nothing.
    ``assignment`` names the checkpointed work; omit it for a machine nothing
    ever claimed. The last four fields are the forced-cancellation terms of
    :mod:`~otto.hosts.worker_drain`.
    """

    allocation_id: str
    identity: LimitRequest
    project: str
    actor: str
    authority_token: str = field(repr=False)
    assignment: Assignment | None = None
    reason: str = Reason.TASK_FINISHED
    disposition: Disposition = Disposition.RELEASE
    with_job: bool = True
    children: tuple[str, ...] = ()
    pending_effects: tuple[str, ...] = ()
    new_activity: bool = False
    controller_epoch: int = 0
    authority: str = ""
    deadline: float = 0.0
    loss_reason: str = ""


@dataclass(frozen=True)
class CloseResult:
    """``freed`` is true only for the one call that returned the slot."""

    status: str
    allocation: FleetAllocation | None
    freed: bool = False
    host_action: str = "none"
    drain: RetirementReceipt | None = None
    verdict: DispositionVerdict | None = None
    survivors: tuple[str, ...] = ()
    code: str = ""
    detail: str = ""
    escalation: str = ""


@dataclass(frozen=True)
class ReleaseResult:
    freed: bool
    allocation: FleetAllocation
    verdict: DispositionVerdict
    code: str = ""
    detail: str = ""


@dataclass(frozen=True)
class StorageResult:
    allocation: FleetAllocation
    verified: bool
    retained_storage_gib: int
    code: str = ""


@dataclass(frozen=True)
class GrowthResult:
    """What a budgeted disk growth did. ``grown`` means the provider showed the disk and the charge stands.

    ``pending`` keeps the reserved charge until the provider shows the disk (a retry
    with the same ``growth_id`` settles it); ``cancelled`` returned the charge;
    ``refused`` reserved and changed nothing.
    """

    status: str
    allocation: FleetAllocation | None
    growth: DiskGrowth | None = None
    code: str = ""
    detail: str = ""
    escalation: str = ""


@dataclass(frozen=True)
class ReopenResult:
    status: str
    decision: FleetDecision | None = None
    code: str = ""
    detail: str = ""


@dataclass(frozen=True)
class RecoveryResult:
    """A recovery decision, and the one accepted ledger entry if it authorised work."""

    decision: RecoveryDecision
    entry: Mapping[str, Any] | None


@dataclass(frozen=True)
class Escalation:
    """Cleanup nobody has finished, addressed to the person who must."""

    code: str
    owner: str
    detail: str
    allocation_id: str | None = None
    host_id: str | None = None


@dataclass(frozen=True)
class CleanupReport:
    actions: tuple[tuple[str, str], ...] = ()
    escalations: tuple[Escalation, ...] = ()

    @property
    def complete(self) -> bool:
        return not self.escalations


class WorkSource(Protocol):
    """Who, if anyone, has claimed work on a machine. ``None`` means no one did.

    A shared machine carries one claim per ``(allocation_id, project)``: with a
    ``project`` the answer is that project's own work and never a sibling's; without
    one it is any work claimed on the machine. A source whose method takes no
    ``project`` can only answer for the whole machine.
    """

    def claimed_work(self, allocation_id: str, project: str | None = None) -> Assignment | None: ...


def claimed_work(work: WorkSource, allocation_id: str, project: str | None = None) -> Assignment | None:
    """Ask ``work`` for one project's claim when it can tell projects apart, else for the machine's."""

    if project is not None:
        try:
            parameters = inspect.signature(work.claimed_work).parameters
        except (TypeError, ValueError):
            parameters = {}
        if "project" in parameters or any(item.kind is inspect.Parameter.VAR_KEYWORD
                                          for item in parameters.values()):
            return work.claimed_work(allocation_id, project=project)
    return work.claimed_work(allocation_id)


@dataclass(frozen=True)
class _Evidence:
    kind: str
    ref: str


# --------------------------------------------------------------------------- #
# The coordinator
# --------------------------------------------------------------------------- #

class QuotaRecoveryCoordinator:
    """Join the writer, checkpoints, drain, retirement and recovery into one close.

    ``writer`` must have been built with ``guard`` as its provider. The
    coordinator keeps no state of its own: the quota store, the book, the drain
    and retirement stores and the recovery ledger are durable, so a restart or a
    second controller repeats nothing.
    """

    def __init__(self, *, writer: FleetQuotaWriter, store: FleetQuotaStore, guard: HostMutationGuard,
                 authority: AppointmentAuthority, checkpoints: CheckpointStore, drains: DrainCoordinator,
                 retirements: RetirementStore, recoveries: RecoveryLedger, work: WorkSource,
                 clock: Callable[[], float], task_driver: StopDriver | None = None,
                 host_of: Callable[[str, str], str] | None = None) -> None:
        self._writer, self._store, self._guard = writer, store, guard
        self._authority, self._checkpoints, self._drains = authority, checkpoints, drains
        self._recoveries, self._work, self._clock = recoveries, work, clock
        self._book = guard.book
        self._retirer: Retirer | None = None
        if task_driver is not None:
            if host_of is None:
                raise QuotaError("invalid-value", "a task driver needs host_of to find the host a stop would hit")
            self._retirer = Retirer(retirements, guard.guard_driver(task_driver, host_of),
                                    JobExitCapacity(self._book, clock), drain=drains, clock=clock)

    # ----- classification -----------------------------------------------------------------------------------

    def attach_project(self, allocation_id: str, project: str, holder: str) -> None:
        """Record one project's assignment on a machine. Two live ones make it shared."""

        self._book.open_assignment(allocation_id, project, holder, self._clock())

    def assignments(self, allocation_id: str) -> dict[str, str]:
        """``{project: state}`` for every assignment recorded on this machine."""

        return self._book.assignments(allocation_id)

    def classify(self, host_id: str, ownership: HostOwnershipClass, *, allocation_id: str | None = None
                 ) -> HostRecord:
        """Mark a host shared, local, pre-existing or independent. Nothing here will touch it."""

        return self._guard.register(host_id, ownership, allocation_id=allocation_id)

    def adopt(self, allocation: FleetAllocation) -> HostRecord | None:
        """Register a machine this writer bought as disposable, unless it was classified already."""

        host = self._guard.describe_by_token(allocation.provider_token)
        if host is None:
            return None
        record = self._guard.record(host.host_id)
        if record is None or (record.ownership is HostOwnershipClass.EXCLUSIVE_DISPOSABLE
                              and record.allocation_id != allocation.allocation_id):
            return self._guard.register(host.host_id, HostOwnershipClass.EXCLUSIVE_DISPOSABLE,
                                        allocation_id=allocation.allocation_id)
        return record

    # ----- verification -------------------------------------------------------------------------------------------

    def verdict(self, allocation_id: str, *, job_state: str | None = None) -> DispositionVerdict:
        return verify_machine_disposition(self._guard, self._store, allocation_id, job_state=job_state)

    def confirm_verified_release(self, allocation_id: str) -> ReleaseResult:
        """Free the slot once, on a provider readback of terminated or pooled. Anything else frees nothing."""

        try:
            release = self._writer.confirm_released(allocation_id, verified_by_provider=True)
        except FleetQuotaRefused as refusal:
            return ReleaseResult(False, self._store.allocation(allocation_id), self.verdict(allocation_id),
                                 refusal.code, refusal.detail)
        if release.freed:
            self._book.record_terminated(release.allocation, self._clock())
        return ReleaseResult(release.freed, release.allocation, self.verdict(allocation_id))

    def _authorised(self, allocation: FleetAllocation, action: str, actor: str, authority_token: str) -> bool:
        """Does the appointment authority let ``actor`` do ``action`` at this allocation's own scope?"""

        return bool(actor) and bool(authority_token) and self._authority.authorizes(AuthorityQuery(
            action, actor, authority_token, allocation.demand, allocation.scope, allocation.allocation_id)) is True

    def grow_disk(self, allocation_id: str, extra_gib: int, *, actor: str, authority_token: str,
                  growth_id: str | None = None) -> GrowthResult:
        """Grow a machine's disk by ``extra_gib``: charge the budget, grow it, then confirm it on a readback.

        Nothing reaches the provider unless the actor is authorised and the Fleet
        writer reserved the storage first; an oversized, unauthorised, concurrent or
        protected-host request therefore makes no provider call and, having been
        refused before submission, returns its charge. A provider call that fails
        after it may have been sent keeps the charge as ``pending`` (code
        ``disk-growth-uncertain``): an accepted asynchronous growth with a lost reply
        is still spent. Name ``growth_id`` to make a retry resume the same growth.
        """

        try:
            allocation = self._store.allocation(allocation_id)
        except FleetQuotaRefused as refusal:
            return GrowthResult("unknown", None, code=refusal.code, detail=refusal.detail)
        if not self._authorised(allocation, "grow_disk", actor, authority_token):
            return GrowthResult("refused", allocation, code="not-authorised",
                                detail=f"{actor} may not grow the disk at {allocation.scope.key}")
        record = self.adopt(allocation)
        if record is None:
            return GrowthResult("refused", allocation, code="machine-unverified",
                                detail="the provider reports no machine for this allocation")
        gate = self._guard.preflight(Mutation.GROW_DISK, record.host_id)
        if not gate.allowed:
            return GrowthResult("refused", allocation, code=gate.code, detail=gate.detail)
        try:
            growth = self._writer.reserve_disk_growth(allocation_id, extra_gib, authority_token, actor=actor,
                                                      growth_id=growth_id, now=self._clock())
        except FleetQuotaRefused as refusal:
            return GrowthResult("refused", self._store.allocation(allocation_id), code=refusal.code,
                                detail=refusal.detail)
        if growth.state == "reserved":
            try:
                self._guard.grow_disk(record.host_id, growth, store=self._store,
                                      submit=lambda growth_id: self._writer.mark_disk_growth_submitted(
                                          growth_id, now=self._clock()))
            except (HostMutationRefused, FleetQuotaRefused) as refused:
                # Refused at the gate, or by the writer's last look before the spend: the provider was never
                # called, so the charge can go back.
                return self._cancel_growth(allocation, growth, actor, authority_token, refused.code, refused.detail)
            except Exception as failure:   # noqa: BLE001  the provider boundary
                # The writer marked the growth submitted before the call, so it is charged and stays so: the
                # request may have been accepted with only the reply lost, and an asynchronous growth can still
                # land. A retry with the same ``growth_id`` reads it back.
                return GrowthResult(
                    "pending", self._store.allocation(allocation_id), self._store.disk_growth(growth.growth_id),
                    "disk-growth-uncertain",
                    f"{type(failure).__name__}: {failure}; the growth may have been accepted, so its "
                    f"{growth.extra_gib} GiB stays charged",
                    f"{allocation.cleanup_owner}: disk-growth-uncertain: settle disk growth {growth.growth_id} on a "
                    f"provider readback of {growth.target_gib} GiB")
        try:
            growth = self._writer.confirm_disk_growth(growth.growth_id, now=self._clock())
        except FleetQuotaRefused as refusal:
            return GrowthResult(
                "pending", self._store.allocation(allocation_id), self._store.disk_growth(growth.growth_id),
                refusal.code, refusal.detail,
                f"{allocation.cleanup_owner}: {growth.growth_id} is charged but the provider does not show "
                f"{growth.target_gib} GiB yet")
        return GrowthResult("grown", self._store.allocation(allocation_id), growth)

    def _cancel_growth(self, allocation: FleetAllocation, growth: DiskGrowth, actor: str, authority_token: str,
                       code: str, detail: str) -> GrowthResult:
        """Return a charge for a growth refused before submission; keep it, and say so, when that cannot be shown."""

        try:
            cancelled = self._writer.cancel_disk_growth(growth.growth_id, authority_token, actor=actor,
                                                        now=self._clock())
        except FleetQuotaRefused as refusal:
            return GrowthResult(
                "pending", self._store.allocation(allocation.allocation_id), growth, code,
                f"{detail}; the charge stays: {refusal.detail}",
                f"{allocation.cleanup_owner}: settle disk growth {growth.growth_id} on a provider readback")
        return GrowthResult("cancelled", self._store.allocation(allocation.allocation_id), cancelled, code, detail)

    def settle_storage(self, allocation_id: str) -> StorageResult:
        """Charge what the provider verifiably still bills for. Retained disk follows the reading down."""

        try:
            allocation = self._writer.reconcile_storage(allocation_id)
        except FleetQuotaRefused as refusal:
            allocation = self._store.allocation(allocation_id)
            return StorageResult(allocation, False, allocation.retained_storage_gib, refusal.code)
        return StorageResult(allocation, True, allocation.retained_storage_gib)

    # ----- close ------------------------------------------------------------------------------------------------------

    def close_assignment(self, request: CloseRequest) -> CloseResult:
        """End one assignment and, if it was the machine's last, drain and dispose of the machine.

        Safe to repeat after any failure: the drain intent, the stop claim and
        the release are each recorded once.
        """

        try:
            allocation = self._store.allocation(request.allocation_id)
        except FleetQuotaRefused as refusal:
            return CloseResult("unknown", None, code=refusal.code, detail=refusal.detail)
        survivors = self._survivors(allocation)
        # Nothing below writes an assignment, a disposal authority or reaches the task adapter until this passes.
        action = "stop" if request.disposition is Disposition.STOP else "release"
        if not self._authorised(allocation, action, request.actor, request.authority_token):
            return CloseResult("refused", allocation, survivors=survivors, code="not-authorised",
                               detail=f"{request.actor} may not {action} {allocation.allocation_id}")
        claimed = claimed_work(self._work, allocation.allocation_id, request.project)
        if request.assignment is not None and request.assignment != claimed:
            return CloseResult(
                "refused", allocation, survivors=survivors, code="assignment-mismatch",
                detail=f"{request.assignment.attempt_id} is not the work claimed on {allocation.allocation_id}")
        if allocation.identity != request.identity:
            return CloseResult("stale", allocation, survivors=survivors, code="stale-identity",
                               detail=f"{request.identity.key} is not the live {allocation.identity.key}")
        if allocation.state in CLOSED_STATES:
            self._book.record_terminated(allocation, self._clock())
            return CloseResult("already-closed", allocation, survivors=survivors, code="already-closed",
                               verdict=self.verdict(allocation.allocation_id))
        if allocation.state in UNSETTLED:
            allocation = self._writer.recover(allocation.allocation_id)
            if allocation.provider_host_id is None:
                return self._held("unsettled", allocation, survivors, "launch-unsettled",
                                  "no machine is recorded yet; settle the launch before closing")
        record = self.adopt(allocation)
        now = self._clock()
        others = self._book.begin_close(allocation.allocation_id, request.project, allocation.holder, now)
        if others:
            self._book.finish_close(allocation.allocation_id, request.project, now)
            return CloseResult("assignment-closed", allocation, survivors=survivors, code="siblings-remain",
                               detail=f"{', '.join(others)} still run here; the machine is untouched",
                               verdict=self.verdict(allocation.allocation_id))
        if record is None or record.ownership is not HostOwnershipClass.EXCLUSIVE_DISPOSABLE:
            held = record.ownership.value if record else "unverified"
            self._book.finish_close(allocation.allocation_id, request.project, now)
            return CloseResult(
                "assignment-closed", allocation, host_action="protected", survivors=survivors,
                code=f"{held}-host-protected", verdict=self.verdict(allocation.allocation_id),
                detail="the assignment ended; the host is not disposable here, so its slot stays held until its "
                       "owner returns it and the provider confirms",
                escalation=f"{allocation.cleanup_owner}: return {allocation.provider_host_id}; its slot is held")
        evidence = self._evidence(allocation, request, claimed)
        if evidence is None:
            gap = self._cancellation_gap(request, now) if request.reason in Reason.FORCED and request.loss_reason \
                else None
            if gap is not None:
                return self._held("drain-held", allocation, survivors, gap,
                                  f"a forced cancellation of {request.project} needs explicit launch terms and an "
                                  "arrived absolute deadline; nothing was stopped")
            return self._held("drain-held", allocation, survivors, "no-verified-checkpoint",
                              f"no complete checkpoint for {claimed.attempt_id if claimed else 'its work'} "
                              "is stored off the host; nothing was stopped")
        return self._dispose(allocation, request, evidence, survivors)

    def _survivors(self, allocation: FleetAllocation) -> tuple[str, ...]:
        return tuple(other.allocation_id for other in self._store.allocations()
                     if other.counted and other.allocation_id != allocation.allocation_id
                     and other.scope == allocation.scope)

    @staticmethod
    def _held(status: str, allocation: FleetAllocation, survivors: tuple[str, ...], code: str, detail: str, **fields
              ) -> CloseResult:
        return CloseResult(status, allocation, survivors=survivors, code=code, detail=detail,
                           escalation=f"{allocation.cleanup_owner}: {detail}", **fields)

    @staticmethod
    def _cancellation_gap(request: CloseRequest, now: float) -> str | None:
        """Why a forced cancellation may not proceed yet: the drain's own rule, applied with or without a job."""

        if not request.authority.strip() or request.deadline <= 0:
            return DrainCode.NO_AUTHORITY
        if now < request.deadline:
            return DrainCode.DEADLINE_NOT_REACHED
        return None

    def _evidence(self, allocation: FleetAllocation, request: CloseRequest, work: Assignment | None
                  ) -> _Evidence | None:
        """What shows the claimed ``work`` is off the machine, or ``None`` if nothing yet does.

        A checkpoint is evidence only if the store holds it for this very assignment. A loss
        is evidence only for a cancellation whose authority and deadline the drain would accept.
        """

        if work is None:
            return _Evidence("no-work", f"no work was claimed by {request.project} on {allocation.allocation_id}")
        restored = self._checkpoints.restore(work.attempt_id)
        if (restored.found and restored.complete and restored.attempt_id == work.attempt_id
                and restored.task == work.task and restored.workspace == work.workspace
                and restored.run == work.run and restored.repo == work.repo and restored.issue == work.issue
                and restored.holder == work.holder and restored.generation == work.generation):
            return _Evidence("checkpoint", f"{work.attempt_id}#{restored.sequence}")
        if (request.reason in Reason.FORCED and request.loss_reason
                and self._cancellation_gap(request, self._clock()) is None):
            return _Evidence("forced-loss", request.loss_reason)
        return None

    def _dispose(self, allocation: FleetAllocation, request: CloseRequest, evidence: _Evidence,
                 survivors: tuple[str, ...]) -> CloseResult:
        now, ident = self._clock(), request.identity
        identity = Identity(ident.operation_id, ident.attempt_id, ident.generation)
        intent = self._drains.request(
            identity=identity, reason=request.reason, requested_by=request.actor, authority=request.authority,
            checkpoint_ref=f"checkpoint:{evidence.ref}" if evidence.kind == "checkpoint" else "",
            loss_reason="" if evidence.kind == "checkpoint" else evidence.ref, deadline=request.deadline, now=now)
        host_id = allocation.provider_host_id
        try:
            self._guard.authorize_disposal(host_id, authorized_by=request.actor, evidence_kind=evidence.kind,
                                           evidence_ref=evidence.ref, project=request.project)
        except HostMutationRefused as refused:
            return self._protected(allocation, survivors, refused)
        receipt = None
        if request.with_job and self._retirer is not None:
            receipt = self._retirer.retire(
                intent, now=now, children=request.children, pending_effects=request.pending_effects,
                new_activity=request.new_activity, controller_epoch=request.controller_epoch)
            if not receipt.resolved:
                detail = receipt.escalates or receipt.detail or "the job's exit is not confirmed"
                return self._held("drain-held", allocation, survivors, "job-exit-unconfirmed", detail, drain=receipt,
                                  verdict=self.verdict(allocation.allocation_id))
        if request.disposition is Disposition.STOP:
            return self._stop(allocation, request, survivors, receipt)
        return self._release(allocation, request, survivors, receipt)

    def _protected(self, allocation: FleetAllocation, survivors: tuple[str, ...], refused: HostMutationRefused
                   ) -> CloseResult:
        return CloseResult("protected", allocation, host_action="protected", survivors=survivors, code=refused.code,
                           detail=refused.detail, escalation=f"{allocation.cleanup_owner}: {refused.detail}")

    def _stop(self, allocation: FleetAllocation, request: CloseRequest, survivors: tuple[str, ...],
              receipt: RetirementReceipt | None) -> CloseResult:
        now = self._clock()
        try:
            self._writer.stop_host(allocation.allocation_id, actor=request.actor,
                                   authority_token=request.authority_token)
            stopped = self._writer.mark_stopped(allocation.allocation_id)
        except HostMutationRefused as refused:
            return self._protected(allocation, survivors, refused)
        except FleetQuotaRefused as refusal:
            return self._held("stop-pending", self._store.allocation(allocation.allocation_id), survivors,
                              refusal.code, refusal.detail, drain=receipt, host_action="stop",
                              verdict=self.verdict(allocation.allocation_id))
        self._book.finish_close(allocation.allocation_id, request.project, now)
        return CloseResult("stopped", stopped, host_action="stop", drain=receipt, survivors=survivors,
                           verdict=self.verdict(stopped.allocation_id),
                           detail="stopped and still assigned: the slot and its disk stay charged until released")

    def _release(self, allocation: FleetAllocation, request: CloseRequest, survivors: tuple[str, ...],
                 receipt: RetirementReceipt | None) -> CloseResult:
        gate = self._guard.preflight(Mutation.TERMINATE, allocation.provider_host_id)
        if not gate.allowed:
            return self._protected(allocation, survivors, HostMutationRefused(gate.code, gate.detail))
        try:
            self._writer.release_host(allocation.allocation_id, actor=request.actor,
                                      authority_token=request.authority_token)
        except FleetQuotaRefused as refusal:
            return self._held("refused", self._store.allocation(allocation.allocation_id), survivors, refusal.code,
                              refusal.detail, drain=receipt, verdict=self.verdict(allocation.allocation_id))
        released = self.confirm_verified_release(allocation.allocation_id)
        if released.allocation.state not in CLOSED_STATES:
            return self._held(
                "release-pending", released.allocation, survivors, released.code or "machine-still-held",
                released.code and released.detail or released.verdict.detail, drain=receipt,
                host_action="terminate", verdict=released.verdict)
        self._book.finish_close(allocation.allocation_id, request.project, self._clock())
        return CloseResult("closed", released.allocation, freed=released.freed, host_action="terminate",
                           drain=receipt, survivors=survivors, verdict=released.verdict)

    # ----- a machine that booted and was never claimed ----------------------------------------------------------------------

    def settle_unclaimed(self, allocation_id: str, *, actor: str, authority_token: str) -> CloseResult:
        """Settle a machine nobody claimed: read the provider by its saved token, never buy again, then dispose.

        A machine whose work was claimed is left alone.
        """

        allocation = self._store.allocation(allocation_id)
        survivors = self._survivors(allocation)
        if allocation.state in CLOSED_STATES:
            return CloseResult("already-closed", allocation, survivors=survivors, code="already-closed",
                               verdict=self.verdict(allocation_id))
        if claimed_work(self._work, allocation_id) is not None:
            return CloseResult("claimed", allocation, survivors=survivors, code="claimed",
                               detail="its work was claimed; this is not an unclaimed machine")
        if allocation.state in UNSETTLED:
            allocation = self._writer.recover(allocation_id)
        if allocation.provider_host_id is None:
            if allocation.state == "reserved" and allocation.launch_tries == 0:
                cancelled = self._writer.cancel_before_launch(allocation_id, actor=actor,
                                                              authority_token=authority_token)
                return CloseResult("cancelled", cancelled, survivors=survivors,
                                   detail="nothing had been launched; the reservation is withdrawn")
            return self._held("unsettled", allocation, survivors, "launch-unsettled",
                              "the launch may have landed but the provider cannot name its machine yet; "
                              "the slot stays held and nothing was bought again")
        if not self._authorised(allocation, "release", actor, authority_token):
            return CloseResult("refused", allocation, survivors=survivors, code="not-authorised",
                               detail=f"{actor} may not release {allocation_id}")
        self.adopt(allocation)
        request = CloseRequest(allocation_id, allocation.identity, project="unclaimed", actor=actor,
                               authority_token=authority_token, with_job=False)
        evidence = _Evidence("no-work", f"no work was ever claimed on {allocation_id}")
        self._book.begin_close(allocation_id, request.project, allocation.holder, self._clock())
        return self._dispose(allocation, request, evidence, survivors)

    def dispose_orphan(self, allocation_id: str, *, actor: str, authority_token: str) -> CloseResult:
        """Terminate a machine that carries a cancelled reservation's token: a launch that landed late.

        The allocation is closed, so the writer cannot release it; the owner's
        authority is asked directly and the same gate applies.
        """

        allocation = self._store.allocation(allocation_id)
        survivors = self._survivors(allocation)
        host = self._guard.describe_by_token(allocation.provider_token)
        if allocation.state != "cancelled_before_launch" or host is None or host.state in GONE:
            return CloseResult("no-orphan", allocation, survivors=survivors, code="no-orphan")
        if self._authority.authorizes(AuthorityQuery("release", actor, authority_token, allocation.demand,
                                                     allocation.scope, allocation_id)) is not True:
            return CloseResult("refused", allocation, survivors=survivors, code="not-authorised",
                               detail=f"{actor} may not release {allocation_id}")
        try:
            self._guard.register(host.host_id, HostOwnershipClass.EXCLUSIVE_DISPOSABLE, allocation_id=allocation_id)
            self._guard.authorize_disposal(host.host_id, authorized_by=actor, evidence_kind="no-work",
                                           evidence_ref=f"launch landed after {allocation_id} was cancelled")
            self._guard.release_host(host.host_id)
        except HostMutationRefused as refused:
            return self._protected(allocation, survivors, refused)
        after = self._guard.describe_by_token(allocation.provider_token)
        gone = after is not None and after.state in GONE
        return CloseResult("orphan-terminated" if gone else "orphan-pending", allocation, host_action="terminate",
                           survivors=survivors, code="orphan",
                           detail="a machine bought after its reservation was withdrawn; its cost is not in the store",
                           escalation=f"{allocation.cleanup_owner}: reconcile the unrecorded cost of {host.host_id}")

    # ----- reopen and recover ----------------------------------------------------------------------------------------------------

    def reopen(self, request: FleetRequest) -> ReopenResult:
        """Admit a new attempt for a demand whose earlier attempt was terminated.

        The request must carry a generation above every terminated one, and no
        earlier attempt may still hold a slot. A retry that repeats a terminated
        identity is refused without touching the writer.
        """

        terminated = self._book.terminated(request.demand)
        identity = request.identity
        if any((old.operation_id, old.attempt_id, old.generation) == (identity.operation_id, identity.attempt_id,
                                                                       identity.generation) for old in terminated):
            return ReopenResult("refused", None, "revival-refused",
                                f"{identity.key} was terminated; reopening needs a new attempt")
        # The Fleet store retires a generation in the transaction that releases it, so it still knows one that a
        # crash kept this book from recording.
        newest = max((old.generation for old in terminated), default=-1)
        newest = max(newest, self._store.terminated_generation(request.demand))
        if identity.generation <= newest:
            return ReopenResult("refused", None, "stale-generation",
                                f"generation {identity.generation} is not above terminated generation {newest}")
        for other in self._store.allocations():
            if other.demand == request.demand and other.counted and other.identity != identity:
                return ReopenResult("refused", None, "predecessor-not-released",
                                    f"{other.allocation_id} is {other.state}; release it before reopening")
        decision = self._writer.reserve_and_launch(request)
        status = {"granted": "reopened", "existing": "existing"}.get(decision.outcome, decision.outcome)
        return ReopenResult(status, decision, decision.code or "", decision.detail)

    def recover_work(self, *, previous: Assignment, successor: Assignment, predecessor_allocation_id: str,
                     reopened: ReopenResult, observed_at: float, require_checkpoint: bool = True
                     ) -> RecoveryResult:
        """Plan and record the one recovery that moves unfinished work to the successor.

        Evidence comes from the stores, never from the caller: the previous
        holder has exited only if its machine was verifiably released, the
        successor is admitted only if the Fleet store shows the reopened
        allocation held by that successor attempt at a newer generation, and the
        resumed checkpoint is the revision the store actually holds. Unfinished
        work (``require_checkpoint``) is held, and nothing is recorded, while no
        complete checkpoint is stored.
        """

        stamp = datetime.fromtimestamp(observed_at, timezone.utc).isoformat()
        predecessor = self._store.allocation(predecessor_allocation_id)
        gone = (predecessor.state == "released" and predecessor.identity.attempt_id == previous.attempt_id
                and previous.generation in (None, predecessor.identity.generation))
        decision = plan_recovery(RecoveryRequest(
            previous=previous, now=stamp, successor=successor,
            observations=(Observation(stamp, ObservedState.EXITED if gone else ObservedState.LIVE),),
            release=ReleaseEvidence(gone, predecessor.identity.operation_id, successor.holder, stamp if gone else None),
            admission=self._admission(predecessor, successor, reopened),
            checkpoints=self._checkpoints, checkpoint_digest=self._stored_checkpoint(previous)))
        if (require_checkpoint and decision.restored is None
                and decision.outcome in (RecoveryOutcomeKind.RESUME, RecoveryOutcomeKind.REPLACE)):
            decision = replace(decision, outcome=RecoveryOutcomeKind.HOLD, reason="checkpoint-missing",
                               gaps=decision.gaps + ("checkpoint-missing: no complete checkpoint is stored off-host",))
        entry = None
        if decision.outcome in (RecoveryOutcomeKind.RESUME, RecoveryOutcomeKind.REPLACE):
            entry = self._recoveries.accept(decision)
        return RecoveryResult(decision, entry)

    def _admission(self, predecessor: FleetAllocation, successor: Assignment, reopened: ReopenResult
                   ) -> AdmissionEvidence:
        """Read the successor's admission off the reopened Fleet allocation itself, not off the caller's arguments.

        It counts only if the store holds that allocation live, for the predecessor's demand and scope, in
        the successor's name and attempt, at a generation above the predecessor's.
        """

        granted = reopened.decision.allocation if reopened.decision else None
        if reopened.status not in ("reopened", "existing") or granted is None:
            return AdmissionEvidence(False)
        try:
            live = self._store.allocation(granted.allocation_id)
        except FleetQuotaRefused:
            return AdmissionEvidence(False)
        identity = live.identity
        admitted = (live.counted and live.allocation_id != predecessor.allocation_id
                    and live.demand == predecessor.demand and live.scope == predecessor.scope
                    and identity.generation > predecessor.identity.generation)
        return AdmissionEvidence(admitted, live.holder, identity.attempt_id, identity.generation, identity.operation_id)

    def _stored_checkpoint(self, previous: Assignment) -> str | None:
        """The revision of the complete checkpoint off-host, or ``None`` when none is stored.

        The planner hands a checkpoint to a *different* attempt only against the
        exact revision it was told about, so the digest is read from the store
        here rather than asserted by the caller.  With nothing stored the answer
        stays ``None``: the planner then holds with a gap instead of resuming.
        """

        restored = self._checkpoints.restore(previous.attempt_id)
        return restored.manifest_digest if restored.found and restored.complete else None

    def record_result(self, event_id: str, *, attempt: str, result_id: str) -> Mapping[str, Any]:
        """Record a recovered attempt's result. A superseded attempt's is refused."""

        return self._recoveries.record_result(event_id, attempt=attempt, result_id=result_id)


# --------------------------------------------------------------------------- #
# The independent cleanup watcher
# --------------------------------------------------------------------------- #

class CleanupWatcher:
    """Sweep for what is expired, orphaned or mismatched, whether or not starts are allowed.

    It uses only the coordinator's evidence-and-disposal paths and the provider's
    reads. A writer built for cleanup only, or under an expired or disabled
    policy, drives it unchanged.
    """

    def __init__(self, *, coordinator: QuotaRecoveryCoordinator, store: FleetQuotaStore, guard: HostMutationGuard,
                 work: WorkSource, clock: Callable[[], float], actor: str, authority_token: str,
                 claim_grace_seconds: float = CLAIM_GRACE_SECONDS) -> None:
        self._coordinator, self._store, self._guard, self._work = coordinator, store, guard, work
        self._clock, self._actor, self._token = clock, actor, authority_token
        self._grace = claim_grace_seconds

    def sweep(self) -> CleanupReport:
        actions: list[tuple[str, str]] = []
        escalations: list[Escalation] = []
        now, known = self._clock(), set()
        inventory = self._guard.list_inventory()
        for allocation in self._store.allocations():
            known.add(allocation.provider_token)
            try:
                self._visit(allocation, now, actions, escalations)
            except QuotaError as error:
                escalations.append(Escalation(getattr(error, "code", "sweep-error"), allocation.cleanup_owner,
                                              str(error), allocation.allocation_id, allocation.provider_host_id))
        if not inventory.complete:
            escalations.append(Escalation("inventory-incomplete", "operator",
                                          "the provider inventory is missing pages; absence proves nothing"))
        for host in inventory.hosts:
            if host.token not in known and host.state not in GONE:
                escalations.append(Escalation(
                    "unmanaged-host", "operator",
                    f"{host.host_id} is not in the quota store; it is never touched from here", None, host.host_id))
        return CleanupReport(tuple(actions), tuple(escalations))

    def _escalate(self, escalations: list[Escalation], allocation: FleetAllocation, code: str, detail: str) -> None:
        escalations.append(Escalation(code, allocation.cleanup_owner, detail, allocation.allocation_id,
                                      allocation.provider_host_id))

    def _visit(self, allocation: FleetAllocation, now: float, actions: list, escalations: list) -> None:
        coordinator = self._coordinator
        if allocation.state in CLOSED_STATES:
            self._visit_closed(allocation, actions, escalations)
            return
        host = self._guard.describe_by_token(allocation.provider_token)
        if host is not None and host.state in GONE:
            released = coordinator.confirm_verified_release(allocation.allocation_id)
            if released.freed:
                actions.append((allocation.allocation_id, "release-confirmed"))
            if released.allocation.state in CLOSED_STATES:
                self._visit_closed(released.allocation, actions, escalations)
            else:
                self._escalate(escalations, allocation, released.code or "release-unconfirmed", released.detail)
            return
        work = claimed_work(self._work, allocation.allocation_id)
        lease_over = allocation.lease_expires_at is not None and now >= allocation.lease_expires_at
        expired = lease_over or now >= allocation.lifetime_expires_at
        if allocation.state in UNSETTLED:
            if work is None:
                if expired or now >= allocation.created_at + self._grace:
                    self._finish(coordinator.settle_unclaimed(allocation.allocation_id, actor=self._actor,
                                                              authority_token=self._token), actions, escalations)
            elif expired:
                self._claimed_unsettled_expired(allocation, work, actions, escalations)
            return
        if allocation.state == "draining":
            self._escalate(escalations, allocation, "release-unconfirmed",
                           "a release was requested and the provider does not show the machine gone")
        if host is None:
            self._escalate(escalations, allocation, "machine-missing",
                           "the provider reports no machine for this allocation; absence is not evidence")
            return
        if not expired:
            return
        record = coordinator.adopt(allocation)
        if record is None or record.ownership is not HostOwnershipClass.EXCLUSIVE_DISPOSABLE:
            held = record.ownership.value if record else "unverified"
            self._escalate(escalations, allocation, "expired-protected-host",
                           f"{host.host_id} is {held}; expiry blocks renewal but gives no right to touch it")
            return
        live = [project for project, state in coordinator.assignments(allocation.allocation_id).items()
                if state in ("active", "draining")]
        if len(live) > 1:
            self._escalate(escalations, allocation, "expired-with-siblings",
                           f"{', '.join(live)} still share {host.host_id}; none was drained")
            return
        if work is None and not live:
            result = coordinator.settle_unclaimed(allocation.allocation_id, actor=self._actor,
                                                  authority_token=self._token)
        else:
            project = live[0] if live else work.task
            result = coordinator.close_assignment(CloseRequest(
                allocation.allocation_id, allocation.identity, project, self._actor, self._token,
                assignment=claimed_work(self._work, allocation.allocation_id, project),
                reason=Reason.LIFETIME_THRESHOLD))
        self._finish(result, actions, escalations)

    def _claimed_unsettled_expired(self, allocation: FleetAllocation, work: Assignment, actions: list,
                                   escalations: list) -> None:
        """A claimed machine whose launch never settled has outlived its lease or lifetime.

        The close path settles it by provider readback and disposes of it only on a
        verified checkpoint; whatever it cannot finish is escalated by name to the
        cleanup owner, so a pause on new starts never hides it.
        """

        result = self._coordinator.close_assignment(CloseRequest(
            allocation.allocation_id, allocation.identity, work.task, self._actor, self._token,
            assignment=claimed_work(self._work, allocation.allocation_id, work.task),
            reason=Reason.LIFETIME_THRESHOLD))
        if result.status in ("closed", "cancelled", "already-closed"):
            actions.append((allocation.allocation_id, result.status))
            return
        settled = result.allocation or allocation
        escalations.append(Escalation(
            "claimed-unsettled-expired", allocation.cleanup_owner,
            f"{allocation.allocation_id} is {settled.state} and claimed, and its lease or lifetime has ended; "
            f"{result.detail or result.status}", allocation.allocation_id, settled.provider_host_id))

    def _finish(self, result: CloseResult, actions: list, escalations: list) -> None:
        allocation = result.allocation
        if result.status in ("closed", "cancelled", "already-closed"):
            actions.append((allocation.allocation_id, result.status))
            return
        escalations.append(Escalation(result.code or result.status, allocation.cleanup_owner,
                                      result.detail or result.status, allocation.allocation_id,
                                      allocation.provider_host_id))

    def _visit_closed(self, allocation: FleetAllocation, actions: list, escalations: list) -> None:
        coordinator = self._coordinator
        if allocation.state == "cancelled_before_launch":
            orphan = coordinator.dispose_orphan(allocation.allocation_id, actor=self._actor,
                                                authority_token=self._token)
            if orphan.status in ("orphan-terminated", "orphan-pending"):
                actions.append((allocation.allocation_id, orphan.status))
            if orphan.escalation:
                escalations.append(Escalation("orphan-machine", allocation.cleanup_owner, orphan.escalation,
                                              allocation.allocation_id, allocation.provider_host_id))
            elif orphan.code == "not-authorised":
                self._escalate(escalations, allocation, "orphan-machine", orphan.detail)
            return
        if allocation.retained_storage_gib:
            storage = coordinator.settle_storage(allocation.allocation_id)
            if storage.verified and storage.retained_storage_gib != allocation.retained_storage_gib:
                actions.append((allocation.allocation_id, "storage-reconciled"))
            if not storage.verified:
                self._escalate(escalations, allocation, "storage-unverified",
                               "the provider could not establish the disk still billed")
            elif storage.retained_storage_gib:
                self._escalate(escalations, allocation, "retained-storage",
                               f"{storage.retained_storage_gib} GiB is still billed after release")


__all__ = ["AuditEntry", "CLAIM_GRACE_SECONDS", "CleanupReport", "CleanupWatcher", "CloseRequest", "CloseResult",
           "DisposalAuthority", "Disposition", "DispositionVerdict", "Effect", "Escalation", "GONE", "Gate",
           "GrowthResult", "GuardedTaskDriver", "HostMutationGuard", "HostMutationRefused", "HostOwnershipClass",
           "HostRecord",
           "JobExitCapacity", "Mutation", "QuotaRecoveryCoordinator", "RecoveryBook", "RecoveryResult",
           "ReleaseResult", "ReopenResult", "StorageResult", "WorkSource", "claimed_work",
           "verify_machine_disposition"]
