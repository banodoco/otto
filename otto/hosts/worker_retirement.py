"""RT-4: verify a stop, release capacity once, and account for what remains.

The retirement policy (``dev/releases/managed-workers/retirement.md``) ends the
stop story where RT-3 leaves it.  RT-3 issues *one* stop for one exact attempt;
a stop reply can be lost, and a provider can keep charging after it.  This
module owns the four acts that turn a stop request into an accounted-for
resource:

* **Confirm the exit, never infer it.**  "Provider confirms stopped" is a
  distinct row from "issue the stop": exit is read back from the provider, and
  "Never infer task release, machine exit or remote job completion from the
  others."  A ``StopReceipt(accepted=True)`` is a request, not an exit.
* **A lost reply is reconciled, never re-issued.**  "Store intent before the
  effect.  On a lost response read the provider first."  Once an attempt
  record exists, every later pass -- including a restart -- reads the provider
  instead of sending a second stop.
* **Release the slot exactly once.**  The slot is released only on a confirmed
  exit, and the release itself is durable, so replaying the startup and
  scheduled sweeps after a restart cannot release a second slot.
* **Keep the unproven visible.**  "A failed cleanup stays visible until
  reconciled by the named owner."  A failed readback, a still-running
  resource or an identity that moved on stays ``UNKNOWN``/``RUNNING``/
  ``REFUSED`` -- unresolved and escalating -- and is never reported as stopped.

The independent deadline handler (``sweep(kind="startup"|"scheduled")``) runs
outside the coordinator's failure domain: a replay reconciles the same set from
the durable store, so a coordinator restart loses no stop and duplicates none.
No billing reply is required to stop or release confirmed capacity.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable, Protocol, Sequence

from .worker_checkpoint import DEFAULT_REDACTOR, Redactor, _atomic_write
from .worker_drain import Intent, StopReceipt, _exclusive
from .worker_inventory import Resource


SCHEMA = 1

#: Provider lifecycle words that prove the resource is gone.
STOPPED_STATES = ("stopped", "terminated", "exited", "deleted", "absent")
#: Provider lifecycle words that prove the resource is still live.
RUNNING_STATES = ("running", "pending", "starting", "stopping", "shutting-down",
                  "provisioning")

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


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise RetirementError(f"{name} must be a non-empty string")
    if any(ord(char) < 32 for char in value):
        raise RetirementError(f"{name} contains control characters")
    return value


def _token(value, name):
    value = _text(value, name)
    if any(char.isspace() for char in value):
        raise RetirementError(f"{name} must not contain whitespace")
    return value


def _epoch(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RetirementError(f"{name} must be a number")
    if not math.isfinite(value):
        raise RetirementError(f"{name} must be finite")
    return float(value)


def _key(operation_id, generation):
    _token(operation_id, "operation_id")
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        raise RetirementError("generation must be an integer >= 0")
    return hashlib.sha256(
        f"{operation_id}\x00{generation}".encode("utf-8")).hexdigest()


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

    operation_id: str
    generation: int
    provider: str
    resource_id: str
    workspace: str
    run: str
    task: str
    attempt: str
    eligible_at: float
    requested_at: float
    deadline: float | None = None

    def __post_init__(self):
        _token(self.operation_id, "operation_id")
        _token(self.resource_id, "resource_id")
        _text(self.provider, "provider")
        _text(self.workspace, "workspace")
        _text(self.run, "run")
        _text(self.task, "task")
        _text(self.attempt, "attempt")
        if isinstance(self.generation, bool) or not isinstance(self.generation, int) \
                or self.generation < 0:
            raise RetirementError("generation must be an integer >= 0")
        _epoch(self.eligible_at, "eligible_at")
        _epoch(self.requested_at, "requested_at")
        if self.deadline is not None:
            _epoch(self.deadline, "deadline")

    @property
    def key(self) -> tuple:
        return (self.operation_id, self.generation)

    @property
    def identity(self) -> tuple:
        return (self.provider, self.workspace, self.run, self.task, self.attempt,
                self.generation, self.operation_id, self.resource_id)

    @classmethod
    def from_intent(cls, intent: Intent, *, requested_at):
        """Build the attempt from RT-3's drain intent -- one shared identity."""
        if not isinstance(intent, Intent):
            raise RetirementError("from_intent needs a worker_drain.Intent")
        if intent.resource_id is None:
            raise RetirementError(
                "a stop needs a bound resource_id; an unbound intent is "
                "reconciled by the inventory sweep, not stopped")
        return cls(operation_id=intent.operation_id, generation=intent.generation,
                   provider=intent.provider, resource_id=intent.resource_id,
                   workspace=intent.workspace, run=intent.run, task=intent.task,
                   attempt=intent.attempt, eligible_at=intent.decided_at,
                   requested_at=requested_at, deadline=intent.deadline)

    def to_dict(self):
        return {"schema": SCHEMA, "operation_id": self.operation_id,
                "generation": self.generation, "provider": self.provider,
                "resource_id": self.resource_id, "workspace": self.workspace,
                "run": self.run, "task": self.task, "attempt": self.attempt,
                "eligible_at": self.eligible_at, "requested_at": self.requested_at,
                "deadline": self.deadline}

    @classmethod
    def from_dict(cls, payload):
        if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
            raise RetirementError("unrecognized stop attempt schema")
        try:
            return cls(operation_id=payload["operation_id"],
                       generation=payload["generation"], provider=payload["provider"],
                       resource_id=payload["resource_id"], workspace=payload["workspace"],
                       run=payload["run"], task=payload["task"], attempt=payload["attempt"],
                       eligible_at=payload["eligible_at"],
                       requested_at=payload["requested_at"],
                       deadline=payload.get("deadline"))
        except KeyError as exc:
            raise RetirementError(f"stop attempt missing {exc.args[0]}") from None


@dataclass(frozen=True)
class Receipt:
    """The private, operator-readable account of one retired attempt.

    ``stopped_at`` is evidence, not assertion: it is set only on a confirmed
    provider exit.  While the exit is unproven the receipt carries the
    ``state`` and an ``escalates`` reason so the gap stays visible.
    """

    operation_id: str
    generation: int
    provider: str
    resource_id: str
    state: RetirementState
    eligible_at: float
    requested_at: float
    observed_at: float
    stopped_at: float | None = None
    idle_seconds: float | None = None
    stop_delay_seconds: float | None = None
    retained: tuple = ()
    released: bool = False
    escalates: str = ""
    detail: str = ""
    sweeps: tuple = ()

    def __post_init__(self):
        _token(self.operation_id, "operation_id")
        _token(self.resource_id, "resource_id")
        _text(self.provider, "provider")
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
        if any(kind not in SWEEP_KINDS for kind in self.sweeps):
            raise RetirementError(f"sweeps must be drawn from {SWEEP_KINDS}")

    @property
    def key(self) -> tuple:
        return (self.operation_id, self.generation)

    @property
    def resolved(self) -> bool:
        return self.state is RetirementState.STOPPED

    def with_sweep(self, kind: str) -> "Receipt":
        if kind not in SWEEP_KINDS:
            raise RetirementError(f"unknown sweep kind {kind!r}")
        if kind in self.sweeps:
            return self
        return replace(self, sweeps=tuple(self.sweeps) + (kind,))

    def to_dict(self):
        return {"schema": SCHEMA, "operation_id": self.operation_id,
                "generation": self.generation, "provider": self.provider,
                "resource_id": self.resource_id, "state": self.state.value,
                "eligible_at": self.eligible_at, "requested_at": self.requested_at,
                "observed_at": self.observed_at, "stopped_at": self.stopped_at,
                "idle_seconds": self.idle_seconds,
                "stop_delay_seconds": self.stop_delay_seconds,
                "retained": list(self.retained), "released": self.released,
                "escalates": self.escalates, "detail": self.detail,
                "sweeps": list(self.sweeps)}

    @classmethod
    def from_dict(cls, payload):
        if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
            raise RetirementError("unrecognized receipt schema")
        try:
            return cls(**{**{k: payload[k] for k in (
                "operation_id", "generation", "provider", "resource_id",
                "eligible_at", "requested_at", "observed_at")},
                "state": RetirementState(payload["state"]),
                "stopped_at": payload.get("stopped_at"),
                "idle_seconds": payload.get("idle_seconds"),
                "stop_delay_seconds": payload.get("stop_delay_seconds"),
                "retained": tuple(payload.get("retained", ())),
                "released": payload.get("released", False),
                "escalates": payload.get("escalates", ""),
                "detail": payload.get("detail", ""),
                "sweeps": tuple(payload.get("sweeps", ()))})
        except KeyError as exc:
            raise RetirementError(f"receipt missing {exc.args[0]}") from None


# --- ports ----------------------------------------------------------------

class ProviderPort(Protocol):
    """A fresh read of one provider resource.

    ``describe`` returns the live :class:`~otto.hosts.worker_inventory.Resource`
    or ``None`` when the provider positively confirms it is gone; it raises
    :class:`ReadbackError` when the read could not be made.
    """

    def describe(self, provider: str, resource_id: str) -> "Resource | None": ...


class CapacityPort(Protocol):
    """Release exactly one reserved slot for ``(operation_id, generation)``.

    The release must be idempotent: the ledger calls it once per confirmed
    exit, but a durable ``released`` set means a replay never calls it twice.
    """

    def release(self, operation_id: str, generation: int) -> None: ...


# --- durable store --------------------------------------------------------

class RetirementStore:
    """A durable, restart-safe record of stop attempts, receipts and releases.

    Layout::

        attempts/<sha256(op \\x00 gen)>.json   intent, written before the stop
        sent/<sha256(op \\x00 gen)>            marker: the stop was transmitted
        receipts/<sha256(op \\x00 gen)>.json   last observed verdict
        released.json                          slots already released (durable)

    A new store over the same root sees every attempt a previous process wrote,
    so the startup sweep reconciles the same set and re-issues nothing.
    """

    def __init__(self, root):
        self.root = Path(os.path.realpath(root))
        self.attempts_dir = self.root / "attempts"
        self.sent_dir = self.root / "sent"
        self.receipts_dir = self.root / "receipts"
        self.released_path = self.root / "released.json"

    # -- attempts ----------------------------------------------------------
    def _attempt_path(self, operation_id, generation):
        return self.attempts_dir / f"{_key(operation_id, generation)}.json"

    def write_attempt(self, attempt: StopAttempt) -> StopAttempt:
        """Persist the intent before the effect; idempotent, never rewritten."""
        if not isinstance(attempt, StopAttempt):
            raise RetirementError("write_attempt needs a StopAttempt")
        with _exclusive(self.attempts_dir):
            existing = self.get_attempt(*attempt.key)
            if existing is not None:
                if existing.identity != attempt.identity:
                    raise RetirementError(
                        f"operation {attempt.operation_id} generation "
                        f"{attempt.generation} already names another attempt")
                return existing
            _atomic_write(self._attempt_path(*attempt.key),
                          json.dumps(attempt.to_dict(), sort_keys=True,
                                     allow_nan=False).encode("utf-8"))
            return attempt

    def get_attempt(self, operation_id, generation):
        path = self._attempt_path(operation_id, generation)
        try:
            payload = json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise RetirementError(f"unreadable stop attempt: {exc}") from None
        return StopAttempt.from_dict(payload)

    def attempts(self) -> tuple:
        return self._read_all(self.attempts_dir, StopAttempt.from_dict)

    # -- stop-sent marker --------------------------------------------------
    def _sent_path(self, operation_id, generation):
        return self.sent_dir / _key(operation_id, generation)

    def mark_stop_sent(self, attempt: StopAttempt, *, at: float) -> bool:
        """Record that the stop was transmitted; ``True`` if this is the first."""
        _epoch(at, "at")
        with _exclusive(self.sent_dir):
            path = self._sent_path(*attempt.key)
            if path.exists():
                return False
            _atomic_write(path, json.dumps({"at": at}, sort_keys=True,
                                           allow_nan=False).encode("utf-8"))
            return True

    def stop_sent(self, operation_id, generation) -> bool:
        return self._sent_path(operation_id, generation).exists()

    # -- receipts ----------------------------------------------------------
    def _receipt_path(self, operation_id, generation):
        return self.receipts_dir / f"{_key(operation_id, generation)}.json"

    def write_receipt(self, receipt: Receipt) -> Receipt:
        """Persist one verdict; a confirmation may only move *forward*.

        ``UNKNOWN``/``RUNNING``/``REFUSED`` may become ``STOPPED`` (a late
        readback arrives), but a confirmed exit is terminal and is never
        downgraded, and ``released`` never returns to ``False``.
        """
        if not isinstance(receipt, Receipt):
            raise RetirementError("write_receipt needs a Receipt")
        with _exclusive(self.receipts_dir):
            existing = self.get_receipt(*receipt.key)
            if existing is not None:
                if existing.resolved and not receipt.resolved:
                    raise RetirementError(
                        f"operation {receipt.operation_id} generation "
                        f"{receipt.generation} is already confirmed stopped; "
                        f"refusing to downgrade to {receipt.state.value}")
                if existing.released and not receipt.released:
                    raise RetirementError("a released slot is never re-held")
                merged = replace(
                    receipt,
                    retained=tuple(sorted(set(existing.retained) | set(receipt.retained))),
                    sweeps=tuple(dict.fromkeys(existing.sweeps + receipt.sweeps)))
            else:
                merged = receipt
            _atomic_write(self._receipt_path(*receipt.key),
                          json.dumps(merged.to_dict(), sort_keys=True,
                                     allow_nan=False).encode("utf-8"))
            return merged

    def get_receipt(self, operation_id, generation):
        path = self._receipt_path(operation_id, generation)
        try:
            payload = json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise RetirementError(f"unreadable receipt: {exc}") from None
        return Receipt.from_dict(payload)

    def receipts(self) -> tuple:
        return self._read_all(self.receipts_dir, Receipt.from_dict)

    # -- releases ----------------------------------------------------------
    def read_released(self) -> tuple:
        try:
            payload = json.loads(self.released_path.read_bytes())
        except FileNotFoundError:
            return ()
        except (OSError, ValueError) as exc:
            raise RetirementError(f"unreadable released set: {exc}") from None
        if not isinstance(payload, list) or any(not isinstance(item, str) for item in payload):
            raise RetirementError("released set must be a list of keys")
        return tuple(payload)

    def is_released(self, operation_id, generation) -> bool:
        """Whether this (operation, generation) slot has already been released."""
        return f"{operation_id}\x00{generation}" in self.read_released()

    def mark_released(self, operation_id, generation) -> bool:
        """Release one slot; ``True`` only for the call that released it."""
        key = f"{operation_id}\x00{generation}"
        with _exclusive(self.released_path):
            released = set(self.read_released())
            if key in released:
                return False
            released.add(key)
            _atomic_write(self.released_path,
                          json.dumps(sorted(released), sort_keys=True,
                                     allow_nan=False).encode("utf-8"))
            return True

    def _read_all(self, directory, loader):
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
    receipts: tuple = ()
    released: tuple = ()
    unresolved: tuple = ()
    escalations: tuple = ()

    def __post_init__(self):
        if self.kind not in SWEEP_KINDS:
            raise RetirementError(f"unknown sweep kind {self.kind!r}")

    @property
    def stopped(self) -> tuple:
        return tuple(r for r in self.receipts if r.resolved)

    @property
    def complete(self) -> bool:
        """A sweep is complete only when nothing is left unresolved."""
        return not self.unresolved

    def to_dict(self):
        return {"kind": self.kind, "complete": self.complete,
                "stopped": [r.operation_id for r in self.stopped],
                "released": [f"{op}\x00{gen}" for op, gen in self.released],
                "unresolved": [{"operation_id": r.operation_id,
                                "generation": r.generation, "state": r.state.value,
                                "detail": r.detail} for r in self.unresolved],
                "escalations": [f"{op}: {why}" for op, why in self.escalations]}


class Retirer:
    """Turn one stop attempt into a confirmed exit and one slot release."""

    def __init__(self, store: RetirementStore, stop_port, provider: ProviderPort,
                 capacity: CapacityPort, *, clock: Callable[[], float] = time.time,
                 redactor: Redactor = DEFAULT_REDACTOR):
        self.store = store
        self.stop_port = stop_port
        self.provider = provider
        self.capacity = capacity
        self.clock = clock
        self.redactor = redactor

    # -- one attempt -------------------------------------------------------
    def retire(self, intent: Intent, *, now: float | None = None,
               retained: Iterable[str] = (), sweep: str | None = None) -> Receipt:
        """Stop one exact attempt (at most once) and account for what remains.

        Ordering is the policy's: intent first, then a readback that proves the
        exact binding, then at most one stop, then a readback that confirms the
        exit.  A stop is transmitted only when no attempt record exists; a later
        call -- a retry, a restart, either sweep -- reconciles by readback and
        never sends a second stop.
        """
        when = _epoch(self.clock() if now is None else now, "now")
        retained = tuple(retained)
        if sweep is not None and sweep not in SWEEP_KINDS:
            raise RetirementError(f"unknown sweep kind {sweep!r}")
        attempt = self.store.write_attempt(StopAttempt.from_intent(intent, requested_at=when))
        existing = self.store.get_receipt(*attempt.key)
        if existing is not None and existing.resolved:
            # A confirmed exit is terminal: a replay re-affirms it and never
            # re-sends a stop or downgrades an earlier verdict.
            if sweep is not None:
                existing = self.store.write_receipt(existing.with_sweep(sweep))
            return existing

        # Prove *this* binding before any effect.  A stop is transmitted only
        # once the provider read shows our exact attempt is still present; a
        # failed read, a moved-on identity or an already-gone resource resolves
        # with no stop, so a stale cancellation can never reach a replacement.
        observation = self._observe(attempt, self._base(attempt, when, retained))
        if isinstance(observation, Receipt):
            receipt = observation
        else:
            sent_detail = ""
            if not self.store.stop_sent(*attempt.key):
                sent_detail = self._send_stop(intent, attempt, when)
            receipt = self._readback(attempt, when, retained=retained,
                                     sent_detail=sent_detail)
        if sweep is not None:
            receipt = receipt.with_sweep(sweep)
        return self.store.write_receipt(receipt)

    def _send_stop(self, intent: Intent, attempt: StopAttempt, when: float) -> str:
        """Transmit exactly one stop; return a detail string, never raise.

        A transported-but-unanswered request still counts as sent: marking it
        is what stops a later pass from issuing a second stop.  A failure
        *before* transmission leaves no marker, so the attempt stays purely
        un-sent for the next pass.
        """
        try:
            receipt = self.stop_port.stop(intent)
        except StopLostReply as exc:
            self.store.mark_stop_sent(attempt, at=when)
            return f"lost stop reply; reconciling by readback ({exc})"
        except Exception as exc:                       # nothing was transmitted
            return f"stop not sent ({exc.__class__.__name__}: {exc})"
        self.store.mark_stop_sent(attempt, at=when)
        if not isinstance(receipt, StopReceipt):
            return "stop returned an unrecognized receipt; reconciling by readback"
        if not receipt.accepted:
            return f"stop not accepted ({receipt.detail or 'no detail'}); reconciling by readback"
        return "stop accepted; awaiting provider readback"

    def _base(self, attempt: StopAttempt, when: float, retained: Iterable[str]) -> dict:
        return dict(operation_id=attempt.operation_id, generation=attempt.generation,
                    provider=attempt.provider, resource_id=attempt.resource_id,
                    eligible_at=attempt.eligible_at, requested_at=attempt.requested_at,
                    observed_at=when, retained=tuple(sorted(set(retained))))

    def _observe(self, attempt: StopAttempt, base: dict, sent_detail: str = ""):
        """Read the provider once and validate the binding.

        Returns a terminal :class:`Receipt` when the attempt is resolved or
        cannot be proven without an effect -- a failed read, an unusable port,
        a moved-on identity or an already-gone resource -- or the live matching
        :class:`Resource`, the only outcome a stop may follow.
        """
        try:
            resource = self.provider.describe(attempt.provider, attempt.resource_id)
        except ReadbackError as exc:
            return Receipt(state=RetirementState.UNKNOWN,
                           escalates=f"provider readback failed: {exc}",
                           detail=sent_detail or "awaiting readback", **base)
        except Exception as exc:                       # an unusable port is unknown
            return Receipt(state=RetirementState.UNKNOWN,
                           escalates=f"provider readback errored: {exc.__class__.__name__}",
                           detail=sent_detail or "awaiting readback", **base)
        if resource is None:
            return self._confirm_exit(attempt, base, sent_detail)
        if not isinstance(resource, Resource):
            return Receipt(state=RetirementState.UNKNOWN,
                           escalates="provider readback returned an unusable resource",
                           detail=sent_detail or "awaiting readback", **base)

        observed = (resource.provider, resource.workspace, resource.run, resource.task,
                    resource.attempt, resource.generation, resource.operation_id,
                    resource.resource_id)
        if observed != attempt.identity:
            # The id now belongs to a newer binding: a stale cancellation must
            # not follow it, and we must not report the replacement as stopped.
            return Receipt(state=RetirementState.REFUSED,
                           escalates=(f"resource {attempt.resource_id} no longer matches "
                                      f"operation {attempt.operation_id} attempt "
                                      f"{attempt.attempt} generation {attempt.generation}"),
                           detail=("identity moved on; nothing was stopped for this attempt "
                                   "and the replacement was left untouched"), **base)
        if resource.state in STOPPED_STATES:
            return self._confirm_exit(attempt, base, sent_detail)
        return resource

    def _readback(self, attempt: StopAttempt, when: float,
                  *, retained: Iterable[str], sent_detail: str) -> Receipt:
        """Classify one attempt after any stop; never transmits an effect."""
        base = self._base(attempt, when, retained)
        observed = self._observe(attempt, base, sent_detail)
        if isinstance(observed, Receipt):
            return observed
        resource = observed
        if resource.state in RUNNING_STATES:
            return Receipt(state=RetirementState.RUNNING,
                           escalates=(f"provider still reports {resource.state} at "
                                      f"{when:.0f}; cleanup is unproven"),
                           detail=sent_detail or "awaiting readback", **base)
        return Receipt(state=RetirementState.UNKNOWN,
                       escalates=f"unrecognized provider state {resource.state!r}",
                       detail=sent_detail or "awaiting readback", **base)

    def _confirm_exit(self, attempt: StopAttempt, base: dict, sent_detail: str) -> Receipt:
        """A confirmed exit: release the slot once, then record the durations.

        The release is idempotent, and ``released.json`` is written only after
        ``capacity.release`` returns, so a transient failure is retried on the
        next pass instead of being recorded as done and the slot leaked.
        """
        when = base["observed_at"]
        if not self.store.is_released(*attempt.key):
            self.capacity.release(*attempt.key)
            self.store.mark_released(*attempt.key)
        return Receipt(state=RetirementState.STOPPED,
                       stopped_at=when,
                       idle_seconds=max(0.0, round(when - attempt.eligible_at, 6)),
                       stop_delay_seconds=max(0.0, round(when - attempt.requested_at, 6)),
                       released=True,
                       detail=sent_detail or "provider confirmed the resource is gone",
                       **base)

    # -- sweeps ------------------------------------------------------------
    def sweep(self, *, kind: str, now: float | None = None,
              retained: Iterable[str] = ()) -> SweepReport:
        """Reconcile every recorded attempt -- on startup and on a schedule.

        Both sweeps are the same reconciliation: replaying them is idempotent,
        so a coordinator restart re-reads the same set, releases nothing twice
        and never re-fires a stop.  Anything the provider cannot confirm stays
        ``unresolved`` with an ``escalates`` reason for the named owner.
        """
        if kind not in SWEEP_KINDS:
            raise RetirementError(f"unknown sweep kind {kind!r}")
        retained = tuple(retained)
        receipts = []
        for attempt in self.store.attempts():
            receipts.append(self._reconcile_attempt(attempt, kind, now, retained))
        released = []
        unresolved = []
        escalations = []
        for receipt in receipts:
            if receipt.resolved:
                released.append(receipt.key)
            else:
                unresolved.append(receipt)
                escalations.append((receipt.operation_id, receipt.escalates or receipt.detail))
        return SweepReport(kind=kind, receipts=tuple(receipts),
                           released=tuple(released), unresolved=tuple(unresolved),
                           escalations=tuple(escalations))

    def _reconcile_attempt(self, attempt: StopAttempt, kind: str, now: float | None,
                           retained: Iterable[str]) -> Receipt:
        when = _epoch(self.clock() if now is None else now, "now")
        existing = self.store.get_receipt(*attempt.key)
        if existing is not None and existing.resolved:
            # A confirmed exit is terminal: a replay re-affirms it, never a
            # second stop and never a second release.
            return self.store.write_receipt(existing.with_sweep(kind))
        sent_detail = "" if self.store.stop_sent(*attempt.key) else "stop never transmitted"
        receipt = self._readback(attempt, when, retained=retained, sent_detail=sent_detail)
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
                f"stopped {receipt.resource_id} (operation {receipt.operation_id} "
                f"generation {receipt.generation}) idle={receipt.idle_seconds:.0f}s "
                f"stop_delay={receipt.stop_delay_seconds:.0f}s "
                f"released={receipt.released} "
                f"retained={', '.join(receipt.retained) or 'none'}")
        for receipt in report.unresolved:
            lines.append(f"unresolved [{receipt.state.value}] {receipt.resource_id} "
                         f"(operation {receipt.operation_id}): "
                         f"{receipt.escalates or receipt.detail}")
        return self.redactor.redact("\n".join(lines))


__all__ = [
    "CapacityPort", "ProviderPort", "ReadbackError", "Receipt", "Retirer",
    "RetirementError", "RetirementState", "RetirementStore", "RUNNING_STATES",
    "SCHEMA", "SCHEDULED", "STARTUP", "STOPPED_STATES", "StopAttempt",
    "StopLostReply", "SweepReport",
]
