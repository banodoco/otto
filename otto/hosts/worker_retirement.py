"""RT-4: verify a stop, release capacity once, and account for what remains.

The retirement policy (``dev/releases/managed-workers/retirement.md``) ends the
stop story where RT-3 leaves it.  RT-3 issues *one* stop for one exact attempt
(``otto/hosts/worker_drain.py``); a stop reply can be lost, and a provider can
keep charging after it.  This module owns the four acts that turn an issued stop
into an accounted-for resource:

* **Confirm the exit, never infer it.**  "Provider confirms stopped" is a
  distinct row from "issue the stop": exit is read back from the provider, and
  "Never infer task release, machine exit or remote job completion from the
  others."  A driver reply that accepted the stop is a request, not an exit.
* **A lost reply is reconciled, never re-issued.**  "Store intent before the
  effect.  On a lost response read the provider first."  Once an attempt record
  exists, every later pass -- including a restart -- reads the provider instead
  of sending a second stop.
* **Release the slot exactly once.**  The slot is released only on a confirmed
  exit, and the release itself is durable, so replaying the startup and
  scheduled sweeps after a restart cannot release a second slot.
* **Keep the unproven visible.**  "A failed cleanup stays visible until
  reconciled by the named owner."  A failed readback, a still-running resource
  or an identity that moved on stays ``UNKNOWN``/``RUNNING``/``REFUSED`` --
  unresolved and escalating -- and is never reported as stopped.

The reconciliation runs outside the coordinator's failure domain: ``sweep`` is
the same read-only pass on startup and on a schedule, driven from the durable
store, so a coordinator restart loses no stop and duplicates none.  No billing
reply is required to stop or release confirmed capacity.

The module owns no provider API of its own: it drives the same AW-3
:class:`~otto.hosts.worker_drain.StopDriver` slice RT-3 uses (``inspect``,
``reconcile`` and ``stop``), so there is one stop implementation and one
identity convention in the tree.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import stat
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Protocol, Sequence

from .worker_checkpoint import DEFAULT_REDACTOR, Redactor, _atomic_write
from .worker_drain import DrainCoordinator, DrainStore, Identity, Intent, StopDriver
from .worker_drain import Outcome as DrainOutcome

# The identity convention and the durable operation record live in the AW-3
# driver, reached the same way ``worker_drain`` reaches them.
_ROOT = Path(__file__).resolve().parents[2]
_DEPLOY = _ROOT / "deploy" / "aws"
if _DEPLOY.is_dir() and str(_DEPLOY) not in sys.path:
    sys.path.insert(0, str(_DEPLOY))

from driver import OperationRecord, State  # noqa: E402
from driver.errors import DriverError  # noqa: E402

SCHEMA = 1

STARTUP = "startup"
SCHEDULED = "scheduled"
SWEEP_KINDS = (STARTUP, SCHEDULED)


class RetirementError(ValueError):
    """A refused retirement act: a malformed record, a duplicate effect."""


class ReadbackError(RetirementError):
    """The provider read failed: the evidence is incomplete, not negative."""


class StopLostReply(RetirementError):
    """The stop was transmitted but no reply arrived.

    This is *not* a failure to act: the request may have landed.  A later pass
    reconciles it by reading the provider -- it is never re-issued.
    """


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RetirementError(f"{name} must be a non-empty string")
    if any(ord(char) < 32 for char in value):
        raise RetirementError(f"{name} contains control characters")
    return value


def _token(value: Any, name: str) -> str:
    value = _text(value, name)
    if any(char.isspace() for char in value):
        raise RetirementError(f"{name} must not contain whitespace")
    return value


def _epoch(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RetirementError(f"{name} must be a number")
    if not math.isfinite(value):
        raise RetirementError(f"{name} must be finite")
    return float(value)


def _slot(identity: Identity) -> str:
    """The durable slot key for one exact attempt identity."""

    return hashlib.sha256(
        f"{identity.operation_id}\x00{identity.attempt_id}\x00{identity.generation}"
        .encode("utf-8")).hexdigest()


@contextmanager
def _lock(path: str | os.PathLike[str]) -> Iterator[None]:
    """Hold the unified lock on an enduring ``<path>.lock`` sibling file.

    Opened ``O_CREAT | O_RDWR | O_NOFOLLOW`` and verified a single-link regular
    file, exactly as ``otto/hosts/worker_limits.py`` does: an aliased or
    non-regular file is refused rather than locked, and an atomically replaced
    data file is never itself locked.
    """

    lock = Path(str(path) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(str(lock), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
            raise RetirementError(
                f"retirement-store-lock-unusable: aliased or non-regular lock "
                f"file: {lock}")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


class RetirementState(str, Enum):
    """What the provider readback proved about one attempt."""

    STOPPED = "stopped"      # the provider confirms the resource is gone
    RUNNING = "running"      # the provider still reports this exact resource
    UNKNOWN = "unknown"      # readback failed or the state is unrecognized
    REFUSED = "refused"      # identity moved on; nothing may be read as ours


# --- durable records ------------------------------------------------------

@dataclass(frozen=True)
class StopAttempt:
    """One stop attempt, written *before* the provider effect.

    The record exists so a restart can tell "never asked" from "asked, reply
    lost": presence of the attempt with no reply is the lost-reply case, which
    is reconciled by readback rather than re-sent.
    """

    identity: Identity
    resource_id: str
    workspace: str
    run: str
    task: str
    reason: str
    eligible_at: float
    requested_at: float
    deadline: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.identity, Identity):
            raise RetirementError("a stop attempt needs a worker_drain.Identity")
        _token(self.resource_id, "resource_id")
        _text(self.workspace, "workspace")
        _text(self.run, "run")
        _text(self.task, "task")
        _text(self.reason, "reason")
        _epoch(self.eligible_at, "eligible_at")
        _epoch(self.requested_at, "requested_at")
        if self.deadline is not None:
            _epoch(self.deadline, "deadline")

    @property
    def slot(self) -> str:
        return _slot(self.identity)

    @classmethod
    def from_record(cls, record: OperationRecord, *, reason: str,
                    requested_at: float, eligible_at: float,
                    deadline: float | None = None) -> "StopAttempt":
        """Build the attempt from the driver's durable record -- one identity."""

        if not isinstance(record, OperationRecord):
            raise RetirementError("from_record needs a driver.OperationRecord")
        if not record.resource_id:
            raise RetirementError(
                "a stop needs a bound resource_id; an unbound operation is "
                "reconciled by the inventory sweep, not stopped")
        return cls(identity=Identity.from_record(record), resource_id=record.resource_id,
                   workspace=record.workspace, run=record.run, task=record.task,
                   reason=reason, eligible_at=eligible_at, requested_at=requested_at,
                   deadline=deadline)

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "identity": self.identity.to_dict(),
                "resource_id": self.resource_id, "workspace": self.workspace,
                "run": self.run, "task": self.task, "reason": self.reason,
                "eligible_at": self.eligible_at, "requested_at": self.requested_at,
                "deadline": self.deadline}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "StopAttempt":
        if not isinstance(payload, Mapping) or payload.get("schema") != SCHEMA:
            raise RetirementError("unrecognized stop attempt schema")
        try:
            return cls(identity=Identity.from_dict(payload["identity"]),
                       resource_id=payload["resource_id"], workspace=payload["workspace"],
                       run=payload["run"], task=payload["task"], reason=payload["reason"],
                       eligible_at=payload["eligible_at"], requested_at=payload["requested_at"],
                       deadline=payload.get("deadline"))
        except KeyError as exc:
            raise RetirementError(f"stop attempt missing {exc.args[0]}") from None


@dataclass(frozen=True)
class Receipt:
    """The private, operator-readable account of one retired attempt.

    ``stopped_at`` is evidence, not assertion: it is set only on a confirmed
    provider exit.  While the exit is unproven the receipt carries the ``state``
    and an ``escalates`` reason so the gap stays visible.
    """

    intent_id: str
    identity: Identity
    state: RetirementState
    resource_id: str
    workspace: str
    run: str
    task: str
    eligible_at: float
    requested_at: float
    observed_at: float
    stopped_at: float | None = None
    idle_seconds: float | None = None
    stop_delay_seconds: float | None = None
    retained: tuple[str, ...] = ()
    children: tuple[str, ...] = ()
    remote_ops: tuple[str, ...] = ()
    released: bool = False
    escalates: str = ""
    detail: str = ""
    sweeps: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _text(self.intent_id, "intent_id")
        if not isinstance(self.identity, Identity):
            raise RetirementError("a receipt needs a worker_drain.Identity")
        _token(self.resource_id, "resource_id")
        _text(self.workspace, "workspace")
        _text(self.run, "run")
        _text(self.task, "task")
        if not isinstance(self.state, RetirementState):
            raise RetirementError("state must be a RetirementState")
        if self.stopped_at is not None and self.state is not RetirementState.STOPPED:
            raise RetirementError("only a confirmed exit may carry stopped_at")
        if self.released and self.state is not RetirementState.STOPPED:
            raise RetirementError("only a confirmed exit may release the slot")
        if not isinstance(self.released, bool):
            raise RetirementError("released must be a bool")
        _epoch(self.eligible_at, "eligible_at")
        _epoch(self.requested_at, "requested_at")
        _epoch(self.observed_at, "observed_at")
        for value, name in ((self.stopped_at, "stopped_at"),
                            (self.idle_seconds, "idle_seconds"),
                            (self.stop_delay_seconds, "stop_delay_seconds")):
            if value is not None:
                _epoch(value, name)
        for value in self.retained:
            _token(value, "retained resource id")
        for value in self.children:
            _token(value, "child identity")
        for value in self.remote_ops:
            _token(value, "remote operation id")
        if any(kind not in SWEEP_KINDS for kind in self.sweeps):
            raise RetirementError(f"sweeps must be drawn from {SWEEP_KINDS}")

    @property
    def slot(self) -> str:
        return _slot(self.identity)

    @property
    def resolved(self) -> bool:
        return self.state is RetirementState.STOPPED and self.released

    def with_sweep(self, kind: str) -> "Receipt":
        if kind not in SWEEP_KINDS:
            raise RetirementError(f"unknown sweep kind {kind!r}")
        if kind in self.sweeps:
            return self
        return replace(self, sweeps=tuple(self.sweeps) + (kind,))

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "intent_id": self.intent_id,
                "identity": self.identity.to_dict(), "state": self.state.value,
                "resource_id": self.resource_id, "workspace": self.workspace,
                "run": self.run, "task": self.task, "eligible_at": self.eligible_at,
                "requested_at": self.requested_at, "observed_at": self.observed_at,
                "stopped_at": self.stopped_at, "idle_seconds": self.idle_seconds,
                "stop_delay_seconds": self.stop_delay_seconds,
                "retained": list(self.retained), "released": self.released,
                "children": list(self.children), "remote_ops": list(self.remote_ops),
                "escalates": self.escalates, "detail": self.detail,
                "sweeps": list(self.sweeps)}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "Receipt":
        if not isinstance(payload, Mapping) or payload.get("schema") != SCHEMA:
            raise RetirementError("unrecognized receipt schema")
        try:
            return cls(intent_id=payload["intent_id"],
                       identity=Identity.from_dict(payload["identity"]),
                       state=RetirementState(payload["state"]),
                       resource_id=payload["resource_id"], workspace=payload["workspace"],
                       run=payload["run"], task=payload["task"],
                       eligible_at=payload["eligible_at"], requested_at=payload["requested_at"],
                       observed_at=payload["observed_at"],
                       stopped_at=payload.get("stopped_at"),
                       idle_seconds=payload.get("idle_seconds"),
                       stop_delay_seconds=payload.get("stop_delay_seconds"),
                       retained=tuple(payload.get("retained", ())),
                       children=tuple(payload.get("children", ())),
                       remote_ops=tuple(payload.get("remote_ops", ())),
                       released=payload.get("released", False),
                       escalates=payload.get("escalates", ""),
                       detail=payload.get("detail", ""),
                       sweeps=tuple(payload.get("sweeps", ())))
        except KeyError as exc:
            raise RetirementError(f"receipt missing {exc.args[0]}") from None


# --- ports ----------------------------------------------------------------

class CapacityPort(Protocol):
    """Release exactly one reserved slot for ``(operation_id, generation)``.

    The release must be idempotent: the ledger calls it once per confirmed
    exit, and the durable ``released`` set means a replay never calls it twice.
    """

    def release(self, operation_id: str, generation: int) -> None: ...


# --- durable store --------------------------------------------------------

class RetirementStore:
    """A durable, restart-safe record of stop attempts, receipts and releases.

    Layout::

        attempts/<slot>.json   intent, written before the stop
        sent/<slot>            marker: the stop was transmitted
        receipts/<slot>.json   last observed verdict
        released.json          slots already released (durable)

    A new store over the same root sees every attempt a previous process wrote,
    so the startup sweep reconciles the same set and re-issues nothing.
    """

    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(os.path.realpath(root))
        self.attempts_dir = self.root / "attempts"
        self.receipts_dir = self.root / "receipts"
        self.released_path = self.root / "released.json"

    # -- attempts ----------------------------------------------------------
    def _attempt_path(self, slot: str) -> Path:
        return self.attempts_dir / f"{_token(slot, 'slot')}.json"

    def write_attempt(self, attempt: StopAttempt) -> StopAttempt:
        """Persist the intent before the effect; idempotent, never rewritten."""
        if not isinstance(attempt, StopAttempt):
            raise RetirementError("write_attempt needs a StopAttempt")
        with _lock(self.attempts_dir):
            existing = self.get_attempt(attempt.slot)
            if existing is not None:
                if existing.identity != attempt.identity:
                    raise RetirementError(
                        f"operation {attempt.identity.operation_id} generation "
                        f"{attempt.identity.generation} already names another attempt")
                return existing
            _atomic_write(self._attempt_path(attempt.slot),
                          json.dumps(attempt.to_dict(), sort_keys=True,
                                     allow_nan=False).encode("utf-8"))
            return attempt

    def get_attempt(self, slot: str) -> StopAttempt | None:
        path = self._attempt_path(slot)
        try:
            payload = json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise RetirementError(f"unreadable stop attempt: {exc}") from None
        return StopAttempt.from_dict(payload)

    def attempts(self) -> tuple[StopAttempt, ...]:
        return self._read_all(self.attempts_dir, StopAttempt.from_dict)

    # -- receipts ----------------------------------------------------------
    def _receipt_path(self, slot: str) -> Path:
        return self.receipts_dir / f"{_token(slot, 'slot')}.json"

    def write_receipt(self, receipt: Receipt) -> Receipt:
        """Persist one verdict; a confirmation may only move *forward*.

        ``UNKNOWN``/``RUNNING``/``REFUSED`` may become ``STOPPED`` (a late
        readback arrives), but a confirmed exit is terminal and is never
        downgraded, ``released`` never returns to ``False``, and retained
        resource ids are unioned so a later sweep never wipes earlier evidence.
        """
        if not isinstance(receipt, Receipt):
            raise RetirementError("write_receipt needs a Receipt")
        with _lock(self.receipts_dir):
            existing = self.get_receipt(receipt.slot)
            if existing is not None:
                if existing.resolved and not receipt.resolved:
                    raise RetirementError(
                        f"operation {receipt.identity.operation_id} generation "
                        f"{receipt.identity.generation} is already confirmed stopped; "
                        f"refusing to downgrade to {receipt.state.value}")
                if existing.released and not receipt.released:
                    raise RetirementError("a released slot is never re-held")
                merged = replace(
                    receipt,
                    retained=tuple(sorted(set(existing.retained) | set(receipt.retained))),
                    children=tuple(sorted(set(existing.children) | set(receipt.children))),
                    remote_ops=tuple(sorted(set(existing.remote_ops) | set(receipt.remote_ops))),
                    sweeps=tuple(dict.fromkeys(existing.sweeps + receipt.sweeps)))
            else:
                merged = receipt
            _atomic_write(self._receipt_path(receipt.slot),
                          json.dumps(merged.to_dict(), sort_keys=True,
                                     allow_nan=False).encode("utf-8"))
            return merged

    def get_receipt(self, slot: str) -> Receipt | None:
        path = self._receipt_path(slot)
        try:
            payload = json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise RetirementError(f"unreadable receipt: {exc}") from None
        return Receipt.from_dict(payload)

    def receipts(self) -> tuple[Receipt, ...]:
        return self._read_all(self.receipts_dir, Receipt.from_dict)

    # -- releases ----------------------------------------------------------
    def read_released(self) -> tuple[str, ...]:
        try:
            payload = json.loads(self.released_path.read_bytes())
        except FileNotFoundError:
            return ()
        except (OSError, ValueError) as exc:
            raise RetirementError(f"unreadable released set: {exc}") from None
        if not isinstance(payload, list) or any(not isinstance(item, str) for item in payload):
            raise RetirementError("released set must be a list of slots")
        return tuple(payload)

    def is_released(self, slot: str) -> bool:
        """Whether this attempt's slot has already been released."""
        return _token(slot, "slot") in self.read_released()

    def release_once(self, slot: str, release: Callable[[], None]) -> bool:
        """Perform ``release`` and durably mark the slot under one lock.

        The whole check-release-mark sequence is serialized on the enduring
        sibling lock, so two concurrent sweeps can never both invoke the
        capacity release for one confirmed exit.  The marker is written only
        after ``release`` returns, so a transient failure is retried next pass
        rather than recorded as done and the slot leaked.
        """
        slot = _token(slot, "slot")
        with _lock(self.released_path):
            released = set(self.read_released())
            if slot in released:
                return False
            release()
            released.add(slot)
            _atomic_write(self.released_path,
                          json.dumps(sorted(released), sort_keys=True,
                                     allow_nan=False).encode("utf-8"))
            return True

    def _read_all(self, directory: Path, loader) -> tuple:
        if not directory.is_dir():
            return ()
        found = []
        for path in sorted(directory.glob("*.json")):
            try:
                found.append(loader(json.loads(path.read_bytes())))
            except (OSError, ValueError) as exc:
                raise RetirementError(f"unreadable record {path.name}: {exc}") from None
        return tuple(found)


# --- the sweep ------------------------------------------------------------

@dataclass(frozen=True)
class SweepReport:
    """The explained result of one startup or scheduled reconciliation sweep."""

    kind: str
    receipts: tuple[Receipt, ...] = ()
    released: tuple[str, ...] = ()
    unresolved: tuple[Receipt, ...] = ()
    escalations: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in SWEEP_KINDS:
            raise RetirementError(f"unknown sweep kind {self.kind!r}")

    @property
    def stopped(self) -> tuple[Receipt, ...]:
        return tuple(r for r in self.receipts if r.resolved)

    @property
    def complete(self) -> bool:
        """A sweep is complete only when nothing is left unresolved."""
        return not self.unresolved

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "complete": self.complete,
                "stopped": [r.identity.key() for r in self.stopped],
                "released": list(self.released),
                "unresolved": [{"identity": r.identity.key(), "state": r.state.value,
                                "detail": r.detail, "escalates": r.escalates}
                               for r in self.unresolved],
                "escalations": [f"{key}: {why}" for key, why in self.escalations]}


class Retirer:
    """Turn one stop attempt into a confirmed exit and one slot release."""

    def __init__(self, store: RetirementStore, driver: StopDriver,
                 capacity: CapacityPort, *, drain: DrainCoordinator | None = None,
                 clock: Callable[[], float] = time.time,
                 redactor: Redactor = DEFAULT_REDACTOR) -> None:
        self.store = store
        self.driver = driver
        self.capacity = capacity
        # RT-3 owns the stop decision: RT-4 drives the same coordinator (and so
        # the same durable pre-send stop marker) rather than transmitting a stop
        # itself, so the activity, checkpoint and delivery gates always apply.
        self.drain = drain or DrainCoordinator(DrainStore(store.root / "drain.json"))
        self.clock = clock
        self.redactor = redactor

    # -- one attempt -------------------------------------------------------
    def retire(self, intent: Intent, *, now: float | None = None,
               retained: Iterable[str] = (), children: Iterable[str] = (),
               remote_ops: Iterable[str] = (), controller_epoch: int = 0,
               observation: Any = None, new_activity: bool = False,
               pending_effects: Iterable[str] = (),
               sweep: str | None = None) -> Receipt:
        """Stop one exact attempt (at most once) and account for what remains.

        Ordering is the policy's: intent first, then a readback that proves the
        exact binding, then at most one stop, then a readback that confirms the
        exit.  The stop decision itself is RT-3's: this method drives the shared
        :class:`~otto.hosts.worker_drain.DrainCoordinator`, so the activity,
        checkpoint and delivery gates apply and a second stop is impossible.
        Capacity is released only once the exit is confirmed *and* no child or
        remote operation remains outstanding.
        """
        if not isinstance(intent, Intent):
            raise RetirementError("retire needs a worker_drain.Intent")
        when = _epoch(self.clock() if now is None else now, "now")
        retained = tuple(sorted(set(retained)))
        kids = tuple(sorted(set(str(child) for child in children)))
        remotes = tuple(sorted(set(str(op) for op in remote_ops)))
        if sweep is not None and sweep not in SWEEP_KINDS:
            raise RetirementError(f"unknown sweep kind {sweep!r}")

        record = self._record(intent.identity, reconcile=False)
        if record is None:
            return self.store.write_receipt(self._unresolved_receipt(
                intent, when, retained, RetirementState.UNKNOWN,
                escalates="no durable operation record for this attempt",
                detail="awaiting readback"))
        if Identity.from_record(record) != intent.identity:
            return self.store.write_receipt(self._unresolved_receipt(
                intent, when, retained, RetirementState.REFUSED,
                escalates="the durable record is a different attempt/generation",
                detail="identity moved on; nothing was stopped for this attempt"))
        if not record.resource_id:
            return self.store.write_receipt(self._unresolved_receipt(
                intent, when, retained, RetirementState.UNKNOWN,
                escalates="the attempt owns no provider resource yet",
                detail="awaiting readback"))

        attempt = self.store.write_attempt(StopAttempt.from_record(
            record, reason=intent.reason, requested_at=when,
            eligible_at=intent.created_at or when, deadline=intent.deadline or None))
        existing = self.store.get_receipt(attempt.slot)
        if existing is not None and existing.resolved:
            # A confirmed exit is terminal: a replay re-affirms it and never
            # re-sends a stop or releases a second slot.
            if sweep is not None:
                existing = self.store.write_receipt(existing.with_sweep(sweep))
            return existing

        # RT-3 owns the stop: it enforces the activity, checkpoint and delivery
        # gates and records the durable pre-send marker shared with this module,
        # so a concurrent caller or a crash after transmission cannot stop twice.
        sent_detail = self._transmit(
            intent, when, controller_epoch=controller_epoch,
            observation=observation, new_activity=new_activity,
            pending_effects=pending_effects, children=kids)
        receipt = self._readback(attempt, when, retained=retained, children=kids,
                                 remote_ops=remotes, sent_detail=sent_detail)
        if sweep is not None:
            receipt = receipt.with_sweep(sweep)
        return self.store.write_receipt(receipt)

    def _transmit(self, intent: Intent, when: float, *,
                  controller_epoch: int, observation: Any,
                  new_activity: bool, pending_effects: Iterable[str],
                  children: Iterable[str]) -> str:
        """Ask RT-3 for the one gated stop; never transmit an ungated stop."""

        result = self.drain.run(
            intent, self.driver, controller_epoch=controller_epoch,
            observation=observation, new_activity=new_activity,
            pending_effects=tuple(pending_effects), children=tuple(children), now=when)
        if result.outcome == DrainOutcome.REFUSED:
            return f"stop withheld by RT-3 ({result.code})"
        if result.outcome == DrainOutcome.UNRESOLVED:
            return "stop transmitted; awaiting provider readback"
        return "provider confirmed the resource is gone"

    def _base(self, attempt: StopAttempt, when: float,
              retained: Iterable[str]) -> dict[str, Any]:
        return dict(intent_id=f"drain-{attempt.identity.key()}",
                    identity=attempt.identity, resource_id=attempt.resource_id,
                    workspace=attempt.workspace, run=attempt.run, task=attempt.task,
                    eligible_at=attempt.eligible_at, requested_at=attempt.requested_at,
                    observed_at=when, retained=tuple(sorted(set(retained))))

    def _unresolved_receipt(self, intent: Intent, when: float, retained: Iterable[str],
                            state: RetirementState, *, escalates: str,
                            detail: str) -> Receipt:
        identity = intent.identity
        return Receipt(intent_id=intent.intent_id, identity=identity, state=state,
                       resource_id="no-resource", workspace="unknown", run="unknown",
                       task="unknown", eligible_at=intent.created_at or when,
                       requested_at=when, observed_at=when,
                       retained=tuple(sorted(set(retained))), escalates=escalates,
                       detail=detail)

    def _readback(self, attempt: StopAttempt, when: float,
                  *, retained: Iterable[str], sent_detail: str,
                  children: Iterable[str] = (),
                  remote_ops: Iterable[str] = ()) -> Receipt:
        """Classify one attempt after any stop; never transmits an effect."""
        base = self._base(attempt, when, retained)
        record = self._record(attempt.identity, reconcile=True)
        if record is None:
            return Receipt(state=RetirementState.UNKNOWN,
                           escalates="provider readback failed",
                           detail=sent_detail or "awaiting readback", **base)
        if Identity.from_record(record) != attempt.identity or (
                record.resource_id and record.resource_id != attempt.resource_id):
            return Receipt(state=RetirementState.REFUSED,
                           escalates=(f"resource {attempt.resource_id} no longer matches "
                                      f"operation {attempt.identity.operation_id}"),
                           detail=(sent_detail or "awaiting readback"), **base)
        if record.state == State.STOPPED:
            return self._confirm_exit(
                attempt, when, retained, children=children, remote_ops=remote_ops,
                detail=sent_detail or "provider confirmed the resource is gone")
        if record.state in State.UNRESOLVED:
            return Receipt(state=RetirementState.RUNNING,
                           escalates=(f"provider still reports {record.state} at {when:.0f}; "
                                      f"cleanup is unproven"),
                           detail=sent_detail or "awaiting readback", **base)
        return Receipt(state=RetirementState.UNKNOWN,
                       escalates=f"unrecognized provider state {record.state!r}",
                       detail=sent_detail or "awaiting readback", **base)

    def _confirm_exit(self, attempt: StopAttempt, when: float, retained: Iterable[str], *,
                      children: Iterable[str] = (), remote_ops: Iterable[str] = (),
                      detail: str) -> Receipt:
        """A confirmed exit: release the slot once, then record the durations.

        Exit alone never releases task custody: while a child or a remote
        operation remains outstanding the slot is held and the receipt stays
        unresolved, so the gap stays visible.  The release itself is one
        check-release-mark sequence under the store lock, and ``released.json``
        is written only after ``capacity.release`` returns, so a transient
        failure is retried on the next pass instead of leaking the slot.
        """
        kids = tuple(sorted(set(str(child) for child in children)))
        remotes = tuple(sorted(set(str(op) for op in remote_ops)))
        common = dict(state=RetirementState.STOPPED, stopped_at=when,
                      idle_seconds=max(0.0, round(when - attempt.eligible_at, 6)),
                      stop_delay_seconds=max(0.0, round(when - attempt.requested_at, 6)),
                      children=kids, remote_ops=remotes, detail=detail,
                      **self._base(attempt, when, retained))
        if kids or remotes:
            return Receipt(
                escalates=(f"{len(kids) + len(remotes)} outstanding child/remote "
                           f"operation(s) not reconciled; capacity stays held"),
                released=False, **common)
        self.store.release_once(
            attempt.slot,
            lambda: self.capacity.release(attempt.identity.operation_id,
                                          attempt.identity.generation))
        return Receipt(released=True, **common)

    # -- sweeps ------------------------------------------------------------
    def sweep(self, *, kind: str, now: float | None = None,
              retained: Iterable[str] = (), children: Iterable[str] = (),
              remote_ops: Iterable[str] = ()) -> SweepReport:
        """Reconcile every recorded attempt -- on startup and on a schedule.

        Both sweeps are the same read-only reconciliation: replaying them is
        idempotent, so a coordinator restart re-reads the same set, releases
        nothing twice and never re-fires a stop.  Anything the provider cannot
        confirm stays ``unresolved`` with an ``escalates`` reason for the owner,
        and a receipt-only inspection failure -- one recorded before any attempt
        existed -- is enumerated too, so a later sweep never reports complete
        while such a failure remains unresolved.
        """
        if kind not in SWEEP_KINDS:
            raise RetirementError(f"unknown sweep kind {kind!r}")
        retained = tuple(sorted(set(retained)))
        attempts = self.store.attempts()
        attempt_slots = {attempt.slot for attempt in attempts}
        receipts = [self._reconcile_attempt(attempt, kind, now, retained, children,
                                            remote_ops)
                    for attempt in attempts]
        for receipt in self.store.receipts():
            if receipt.slot in attempt_slots or receipt.resolved:
                continue
            receipts.append(self.store.write_receipt(receipt.with_sweep(kind)))
        released: list[str] = []
        unresolved: list[Receipt] = []
        escalations: list[tuple[str, str]] = []
        for receipt in receipts:
            if receipt.resolved:
                released.append(receipt.slot)
            else:
                unresolved.append(receipt)
                escalations.append((receipt.identity.key(),
                                    receipt.escalates or receipt.detail))
        return SweepReport(kind=kind, receipts=tuple(receipts), released=tuple(released),
                           unresolved=tuple(unresolved), escalations=tuple(escalations))

    def _reconcile_attempt(self, attempt: StopAttempt, kind: str, now: float | None,
                           retained: Iterable[str], children: Iterable[str] = (),
                           remote_ops: Iterable[str] = ()) -> Receipt:
        when = _epoch(self.clock() if now is None else now, "now")
        existing = self.store.get_receipt(attempt.slot)
        if existing is not None and existing.resolved:
            # A confirmed exit is terminal: a replay re-affirms it, never a
            # second stop and never a second release.
            return self.store.write_receipt(existing.with_sweep(kind))
        # Failed cleanups stay visible: outstanding children or remote operations
        # recorded by an earlier pass are carried forward so a later sweep cannot
        # release custody that was never reconciled.
        kids = tuple(sorted(set(str(c) for c in children)
                            | set(existing.children if existing else ())))
        remotes = tuple(sorted(set(str(op) for op in remote_ops)
                               | set(existing.remote_ops if existing else ())))
        sent_detail = ("stop transmitted"
                       if self.drain.store.stop_sent(attempt.identity.key())
                       else "stop never transmitted")
        receipt = self._readback(attempt, when, retained=retained, children=kids,
                                 remote_ops=remotes, sent_detail=sent_detail)
        return self.store.write_receipt(receipt.with_sweep(kind))

    def render(self, report: SweepReport) -> str:
        """A short, redacted receipt line for an operator log or the board."""
        lines = [
            f"retirement sweep [{report.kind}] — "
            f"{'complete' if report.complete else 'UNRESOLVED'} "
            f"({len(report.stopped)} stopped, {len(report.unresolved)} unresolved)",
        ]
        for receipt in report.stopped:
            lines.append(
                f"stopped {receipt.resource_id} (operation {receipt.identity.operation_id} "
                f"generation {receipt.identity.generation}) "
                f"idle={receipt.idle_seconds:.0f}s "
                f"stop_delay={receipt.stop_delay_seconds:.0f}s "
                f"released={receipt.released} "
                f"retained={', '.join(receipt.retained) or 'none'}")
        for receipt in report.unresolved:
            lines.append(f"unresolved [{receipt.state.value}] {receipt.resource_id} "
                         f"(operation {receipt.identity.operation_id}): "
                         f"{receipt.escalates or receipt.detail}")
        return self.redactor.redact("\n".join(lines))

    # -- internals ---------------------------------------------------------
    def _record(self, identity: Identity, *, reconcile: bool) -> OperationRecord | None:
        try:
            payload = (self.driver.reconcile(identity.operation_id) if reconcile
                       else self.driver.inspect(identity.operation_id))
        except DriverError:
            return None
        if not isinstance(payload, Mapping):
            return None
        try:
            return OperationRecord.from_dict(payload)
        except (KeyError, ValueError, TypeError):
            return None


__all__ = [
    "CapacityPort", "ReadbackError", "Receipt", "Retirer", "RetirementError",
    "RetirementState", "RetirementStore", "SCHEMA", "SCHEDULED", "STARTUP",
    "StopAttempt", "StopLostReply", "SweepReport", "SWEEP_KINDS",
]
