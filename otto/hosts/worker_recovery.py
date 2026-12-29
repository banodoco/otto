"""SR-3: recover an unfinished assignment.

A recovery is the step after a worker is lost: the last complete checkpoint
(SR-2, ``otto/hosts/worker_checkpoint.py``) is restored on the surviving host
and the work continues -- either as a restart of the *same* attempt on the same
holder, or as a *replacement* attempt admitted for a new holder.  This module
owns that decision and the idempotency of its effect.  It reads durable
evidence and never performs a send, a claim, an admission or a stop itself.

Sources (durable evidence, consumed read-only):

* SR-2 (``otto/hosts/worker_checkpoint.py``) -- the last complete checkpoint,
  restored for the recovering attempt.  The identity a checkpoint is written
  for and restored against is SR-2's
  :class:`~otto.hosts.worker_checkpoint.Assignment`; this module reuses it
  rather than defining a second identity convention.
* SR-1 (``otto/hosts/session_index.py``) -- the same attempt records, so a
  recovered attempt still resolves a board URL, run and task.
* The release/transfer readback and the fresh admission the capacity boundary
  (``otto/dispatch_capacity.py``) already requires for a successor, and the
  original delivery receipt (``otto/send.py``) for the lost attempt's last
  STATUS or result.

Design decisions:

* **Hold on silence.** Recovery advances only on readback from the source of
  truth.  No observation of the previous holder, a newest observation that is
  not a confirmed exit, an unconfirmed release/transfer or a missing fresh
  admission all return ``hold``: absence of evidence is unknown, never
  "stopped", and no precedent is inferred from a card, a label or a message.
* **A restart is not a replacement.** The same attempt on the same holder is a
  ``resume``: the holder already owns custody, so no transfer and no second
  admission are needed.  A different attempt is a ``replace``: it requires a
  *confirmed* transfer naming the successor holder and a *fresh* admission (a
  strictly newer generation) for that attempt.  A missing half of either is a
  hold, never an implicit fallback.
* **The checkpoint is scoped to the assignment.** A successor may only be
  handed the checkpoint of the assignment it is recovering: the previous and
  successor assignments must name the same workspace, task, repository and
  issue, and the stored manifest's identity is re-checked against the request
  on restore.  A checkpoint whose assignment differs is refused, not restored.
* **One accepted effect per attempt.** Every decision names a deterministic
  :func:`recovery_event_id`.  :class:`RecoveryLedger` records the first
  accepted recovery and returns the same receipt for a duplicate delivery,
  serialising the whole read/check/write under one enduring store lock so two
  callers cannot both win.  A decision names the *authorized* attempt -- the
  admitted successor for a replacement, the previous attempt for a restart --
  and only a result from that attempt is accepted; one from a superseded
  attempt is refused, and a lost acknowledgement is reconciled from the
  recorded operation id, never by performing a second first effect.
* **Shared surfaces are whitelisted and redacted.** A decision carries
  identity, counts, digests and the redacted next step -- never a payload
  object -- and free text passes through SR-2's ``Redactor``, so a registered
  secret or provider token shape never reaches a board fragment or a metric.

Inventory and design rationale live in ``tests/test_worker_recovery.py``.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import worker_checkpoint


SCHEMA = 1
LEDGER_VERSION = 1
SUPPORTED_LEDGER_VERSIONS = (1,)

EVENT_PREFIX = "recover-"
_EVENT = re.compile(r"^recover-[0-9a-f]{64}$")


class RecoveryError(ValueError):
    """A malformed request, an unusable evidence store or an unusable ledger."""


class RecoveryRefused(RecoveryError):
    """A recovery step the evidence does not authorise.  Nothing follows it."""

    def __init__(self, code, detail):
        self.code = code
        super().__init__(f"{code}: {detail}")


class Outcome:
    """What a recovery decision authorises."""

    RESUME = "resume"      # the same attempt continues on the same holder
    REPLACE = "replace"    # a new attempt is admitted for a new holder
    HOLD = "hold"          # the evidence is not sufficient; nothing starts


class State:
    """What the reader saw of the previous holder at one instant."""

    LIVE = "live"          # an incumbent is still writing
    EXITED = "exited"      # the holder was positively observed to have exited
    UNKNOWN = "unknown"    # no usable verdict


#: Refusal and hold codes; each is a stable, greppable reason.
SILENCE = "no-observation"
LIVE_INCUMBENT = "live-incumbent"
UNKNOWN_OBSERVATION = "unknown-observation"
NO_SUCCESSOR = "no-successor"
IDENTITY_MISMATCH = "identity-mismatch"
UNCONFIRMED_TRANSFER = "unconfirmed-transfer"
STALE_SUCCESSOR = "stale-successor"
NO_FRESH_ADMISSION = "no-fresh-admission"
CROSS_ASSIGNMENT = "cross-assignment"
SECOND_EFFECT = "second-effect"
LATE_RESULT = "late-result"
UNKNOWN_OPERATION = "unknown-operation"
UNREADABLE_LEDGER = "unreadable-ledger"
MISSING_GENERATION = "missing-generation"
STALE_CHECKPOINT = "stale-checkpoint"


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")


def _hash(value):
    return _sha256(_canonical(value))


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise RecoveryError(f"{name} must be a non-empty string")
    return value.strip()


def _optional_text(value, name):
    if value is None:
        return None
    return _text(value, name)


def _generation(value, name):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RecoveryError(f"{name} must be an integer >= 0")
    return value


def _atomic_write(path, data):
    """Write ``data`` so a reader sees the old file or the new one, never both."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".tmp-{os.getpid()}-{path.name}")
    with open(temporary, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


@contextmanager
def _lock(path):
    """Hold an exclusive advisory lock on an enduring sibling lock file.

    The lock file endures -- it is created once and never replaced -- and the
    ledger entry is published atomically, so a reader sees either the old entry
    or the new one.  Serialising the whole read -> check -> write of one
    acceptance and one result record under this lock is what makes exactly one
    accepted recovery win a race; a check-then-write in one process would let
    two callers both report acceptance and both append a result.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(descriptor)
        if not (stat.S_ISREG(info.st_mode) and info.st_nlink == 1):
            raise RecoveryRefused(
                UNREADABLE_LEDGER, "aliased or non-regular lock file")
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _recovery_exclusion_id(previous):
    """Keep the original per-attempt claim namespace across custody changes."""
    return EVENT_PREFIX + _hash([previous.workspace or "", previous.run,
                                 previous.task, previous.attempt_id])


def recovery_event_id(previous, *, board_run=None):
    """Bind the operation and its grants to the exact predecessor custody."""
    if not isinstance(previous, worker_checkpoint.Assignment):
        raise RecoveryError("recovery_event_id needs an Assignment")
    return EVENT_PREFIX + _hash([previous.workspace, previous.run, board_run,
                                 previous.repo, previous.issue, previous.task,
                                 previous.attempt_id, previous.holder, previous.generation])


@dataclass(frozen=True)
class Observation:
    """One independent readback of the previous holder."""

    observed_at: str
    state: str = State.UNKNOWN

    def __post_init__(self):
        _text(self.observed_at, "observed_at")
        if self.state not in (State.LIVE, State.EXITED, State.UNKNOWN):
            raise RecoveryError(f"unknown observation state {self.state!r}")

    def to_dict(self):
        return {"observed_at": self.observed_at, "state": self.state}


@dataclass(frozen=True)
class ReleaseEvidence:
    """Trusted readback that the previous reservation was released/transferred.

    ``confirmed`` is the source of truth, not the presence of a URL or a
    comment: a row that merely *names* a transfer is not a confirmed release.
    """

    confirmed: bool = False
    operation_id: str | None = None
    successor: str | None = None
    released_at: str | None = None

    def __post_init__(self):
        if not isinstance(self.confirmed, bool):
            raise RecoveryError("release confirmed must be a boolean")
        _optional_text(self.operation_id, "release operation_id")
        _optional_text(self.successor, "release successor")
        _optional_text(self.released_at, "release released_at")

    @property
    def usable(self):
        return self.confirmed and bool(self.operation_id)


@dataclass(frozen=True)
class AdmissionEvidence:
    """Trusted readback of a *fresh* admission for the successor attempt."""

    admitted: bool = False
    holder: str | None = None
    attempt: str | None = None
    generation: int | None = None
    operation_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.admitted, bool):
            raise RecoveryError("admitted must be a boolean")
        _optional_text(self.holder, "admission holder")
        _optional_text(self.attempt, "admission attempt")
        _optional_text(self.operation_id, "admission operation_id")
        _generation(self.generation, "admission generation")

    @property
    def usable(self):
        return self.admitted and bool(self.holder and self.attempt)


@dataclass(frozen=True)
class DeliveryReceipt:
    """The original delivery receipt for the lost attempt's last effect.

    Reconciliation adopts a confirmed receipt as the effect already made; an
    unconfirmed receipt names the operation id to re-read.  Neither is a reason
    to perform a second first effect.
    """

    operation_id: str
    attempt: str
    confirmed: bool = False
    comment_id: int | None = None
    url: str | None = None

    def __post_init__(self):
        _text(self.operation_id, "receipt operation_id")
        _text(self.attempt, "receipt attempt")
        if not isinstance(self.confirmed, bool):
            raise RecoveryError("receipt confirmed must be a boolean")
        if self.comment_id is not None and (
                isinstance(self.comment_id, bool) or not isinstance(self.comment_id, int)
                or self.comment_id <= 0):
            raise RecoveryError("receipt comment_id must be a positive integer")
        _optional_text(self.url, "receipt url")

    def to_dict(self):
        return {"operation_id": self.operation_id, "attempt": self.attempt,
                "confirmed": self.confirmed, "comment_id": self.comment_id,
                "url": self.url}


@dataclass(frozen=True)
class RecoveryRequest:
    """The durable evidence one recovery decision is made from."""

    previous: worker_checkpoint.Assignment
    now: str
    successor: worker_checkpoint.Assignment | None = None
    observations: tuple = ()
    release: ReleaseEvidence | None = None
    admission: AdmissionEvidence | None = None
    receipt: DeliveryReceipt | None = None
    checkpoints: object | None = None
    checkpoint_digest: str | None = None
    checked_identity: bool = False
    board_run: str | None = None

    def __post_init__(self):
        import_now = _text(self.now, "now")
        object.__setattr__(self, "now", import_now)
        if not isinstance(self.previous, worker_checkpoint.Assignment):
            raise RecoveryError("previous must be an Assignment")
        if self.successor is not None and not isinstance(
                self.successor, worker_checkpoint.Assignment):
            raise RecoveryError("successor must be an Assignment")
        if self.observations is None:
            object.__setattr__(self, "observations", ())
        else:
            items = tuple(self.observations)
            for item in items:
                if not isinstance(item, Observation):
                    raise RecoveryError("observations must be Observation values")
            object.__setattr__(self, "observations", items)
        if self.release is not None and not isinstance(self.release, ReleaseEvidence):
            raise RecoveryError("release must be ReleaseEvidence")
        if self.admission is not None and not isinstance(self.admission, AdmissionEvidence):
            raise RecoveryError("admission must be AdmissionEvidence")
        if self.receipt is not None and not isinstance(self.receipt, DeliveryReceipt):
            raise RecoveryError("receipt must be a DeliveryReceipt")
        if self.checkpoint_digest is not None and (
                not isinstance(self.checkpoint_digest, str)
                or not re.fullmatch(r"[0-9a-f]{64}", self.checkpoint_digest)):
            raise RecoveryError("expected an exact checkpoint digest")
        if not isinstance(self.checked_identity, bool):
            raise RecoveryError("checked_identity must be a boolean")
        _optional_text(self.board_run, "board_run")


@dataclass(frozen=True)
class RecoveryDecision:
    """One recovery verdict: what is authorised, and the gaps that remain."""

    outcome: str
    event_id: str
    reason: str
    attempt: str
    holder: str | None
    generation: int | None
    restored: dict | None
    receipt: dict | None
    gaps: tuple
    evidence: dict
    authorized_attempt: str | None = None
    checked_identity: bool = False
    exclusion_id: str | None = None

    def to_dict(self):
        return {
            "schema": SCHEMA,
            "outcome": self.outcome,
            "event_id": self.event_id,
            "reason": self.reason,
            "attempt": self.attempt,
            "holder": self.holder,
            "authorized_attempt": self.authorized_attempt or self.attempt,
            "generation": self.generation,
            "restored": self.restored,
            "receipt": self.receipt,
            "gaps": list(self.gaps),
            "evidence": dict(self.evidence),
        }


def _newest(observations):
    if not observations:
        return None
    return max(observations, key=lambda item: item.observed_at)


def _same_assignment(previous, successor):
    return (previous.workspace == successor.workspace
            and previous.run == successor.run
            and previous.task == successor.task
            and previous.repo == successor.repo
            and previous.issue == successor.issue)


def _restored_matches(request, result):
    """True when a restored checkpoint is the assignment this request names.

    The store scopes a read to ``manifests/<attempt_id>/``, but a manifest
    filed under that directory could still describe another workspace, task,
    repository or issue.  The stored identity must match the previous
    assignment exactly before its checkpoint is handed to the successor.
    """
    previous = request.previous
    if getattr(result, "attempt_id", None) != previous.attempt_id:
        return False
    if getattr(result, "task", None) != previous.task:
        return False
    if getattr(result, "workspace", None) != previous.workspace:
        return False
    return (getattr(result, "repo", None) == previous.repo
            and getattr(result, "issue", None) == previous.issue
            and getattr(result, "run", None) == previous.run)


def _restore(request, gaps):
    """Read the last complete SR-2 checkpoint for the previous attempt."""
    store = request.checkpoints
    if store is None:
        if request.checkpoint_digest is not None:
            raise RecoveryRefused(STALE_CHECKPOINT, "checkpoint store unavailable")
        return None, gaps + ("no checkpoint store supplied",)
    if request.checkpoint_digest is None and (
            request.checked_identity or request.successor.attempt_id != request.previous.attempt_id):
        return None, gaps + ("no verified checkpoint digest",)
    result = store.restore(request.previous.attempt_id)
    if not getattr(result, "found", False):
        if request.checkpoint_digest is not None:
            raise RecoveryRefused(STALE_CHECKPOINT, "observed checkpoint cannot be restored")
        reason = getattr(result, "reason", "") or "no complete checkpoint"
        return None, gaps + (f"no complete checkpoint: {reason}",)
    if not _restored_matches(request, result):
        raise RecoveryRefused(
            CROSS_ASSIGNMENT,
            "the stored checkpoint belongs to another assignment; not restored")
    if request.checkpoint_digest is not None and (
            getattr(result, "manifest_digest", None) != request.checkpoint_digest
            or getattr(result, "generation", None) != request.previous.generation
            or getattr(result, "holder", None) != request.previous.holder
            or not getattr(result, "complete", False)):
        raise RecoveryRefused(STALE_CHECKPOINT, "checkpoint revision or generation changed")
    redactor = getattr(store, "redactor", None) or worker_checkpoint.DEFAULT_REDACTOR
    payload = getattr(result, "unpushed_patch", b"") or b""
    summary = {
        "attempt": result.attempt_id,
        "sequence": result.sequence,
        "base_revision": result.base_revision,
        "next_step": redactor.redact(result.next_step or ""),
        "ranges": len(result.ranges),
        "pushed": len(result.pushed),
        "unpushed_sha256": _sha256(payload),
        "unpushed_bytes": len(payload),
        "evidence": redactor.redact_list(list(result.evidence)),
        "receipts": redactor.redact_list(list(result.receipts)),
        "gaps": [redactor.redact(item) for item in result.gaps],
    }
    return summary, gaps + tuple(result.gaps)


def _decision(request, event_id, outcome, reason, *, holder, generation,
              restored, gaps, authorized_attempt=None):
    receipt = None
    if request.receipt is not None:
        receipt = request.receipt.to_dict()
    newest = _newest(request.observations)
    evidence = {
        "observations": len(request.observations),
        "newest_observation": newest.to_dict() if newest else None,
        "release_confirmed": bool(request.release and request.release.usable),
        "release_operation": request.release.operation_id if request.release else None,
        "admitted": bool(request.admission and request.admission.usable),
        "admission_operation": request.admission.operation_id if request.admission else None,
        "now": request.now,
    }
    return RecoveryDecision(
        outcome=outcome, event_id=event_id, reason=reason,
        attempt=request.previous.attempt_id, holder=holder, generation=generation,
        restored=restored, receipt=receipt, gaps=tuple(gaps), evidence=evidence,
        authorized_attempt=authorized_attempt or request.previous.attempt_id,
        checked_identity=request.checked_identity,
        exclusion_id=_recovery_exclusion_id(request.previous))


def plan_recovery(request):
    """Decide how (or whether) an unfinished assignment is recovered.

    Pure: it reads the supplied evidence and the SR-2 store and returns a
    :class:`RecoveryDecision`.  It never writes, sends, claims or stops.
    """
    if not isinstance(request, RecoveryRequest):
        raise RecoveryError("plan_recovery needs a RecoveryRequest")
    previous = request.previous
    event_id = recovery_event_id(previous, board_run=request.board_run)

    newest = _newest(request.observations)
    if newest is None:
        return _decision(request, event_id, Outcome.HOLD, SILENCE,
                         holder=None, generation=None, restored=None, gaps=())
    if newest.state == State.LIVE:
        return _decision(request, event_id, Outcome.HOLD, LIVE_INCUMBENT,
                         holder=previous.holder, generation=previous.generation,
                         restored=None, gaps=())
    if newest.state != State.EXITED:
        return _decision(request, event_id, Outcome.HOLD, UNKNOWN_OBSERVATION,
                         holder=previous.holder, generation=previous.generation,
                         restored=None, gaps=())
    if request.receipt is not None and (
            request.receipt.attempt != previous.attempt_id
            or request.checked_identity and request.receipt.operation_id != event_id):
        raise RecoveryRefused(IDENTITY_MISMATCH,
                              "the receipt does not match the predecessor operation")
    if request.successor is None:
        return _decision(request, event_id, Outcome.HOLD, NO_SUCCESSOR,
                         holder=None, generation=None, restored=None, gaps=())
    successor = request.successor
    if request.checked_identity and (
            previous.generation is None or successor.generation is None
            or not previous.holder or not successor.holder):
        return _decision(request, event_id, Outcome.HOLD, MISSING_GENERATION,
                         holder=None, generation=None, restored=None, gaps=())
    if not _same_assignment(previous, successor):
        raise RecoveryRefused(
            CROSS_ASSIGNMENT,
            "the successor belongs to another assignment; its checkpoint is not restored")

    if successor.attempt_id == previous.attempt_id:
        if successor.holder != previous.holder or successor.generation != previous.generation:
            raise RecoveryRefused(
                IDENTITY_MISMATCH, "one attempt cannot change holder or generation")
        restored, gaps = _restore(request, ())
        return _decision(request, event_id, Outcome.RESUME, "same-holder restart",
                         holder=successor.holder, generation=successor.generation,
                         restored=restored, gaps=gaps,
                         authorized_attempt=successor.attempt_id)

    # A replacement: a new attempt needs a confirmed transfer and fresh admission.
    release = request.release
    if (release is None or not release.usable or release.successor != successor.holder
            or request.checked_identity and release.operation_id != event_id):
        return _decision(request, event_id, Outcome.HOLD, UNCONFIRMED_TRANSFER,
                         holder=successor.holder, generation=successor.generation,
                         restored=None, gaps=())
    admission = request.admission
    if (admission is None or not admission.usable or admission.holder != successor.holder
            or admission.attempt != successor.attempt_id
            or request.checked_identity and admission.operation_id != event_id):
        return _decision(request, event_id, Outcome.HOLD, NO_FRESH_ADMISSION,
                         holder=successor.holder, generation=successor.generation,
                         restored=None, gaps=())
    previous_generation = previous.generation
    if (admission.generation != successor.generation
            or previous_generation is not None and (
                admission.generation is None or admission.generation <= previous_generation)):
        return _decision(request, event_id, Outcome.HOLD, STALE_SUCCESSOR,
                         holder=successor.holder, generation=admission.generation,
                         restored=None, gaps=())
    restored, gaps = _restore(request, ())
    return _decision(request, event_id, Outcome.REPLACE, "confirmed transfer and fresh admission",
                     holder=successor.holder, generation=admission.generation,
                     restored=restored, gaps=gaps,
                     authorized_attempt=successor.attempt_id)


class RecoveryLedger:
    """A durable, atomic, idempotent record of accepted recoveries.

    Layout::

        events/<event_id>.json   one accepted recovery and its returned results

    ``accept`` is the single effect: the first call records the receipt, every
    later call returns that same receipt instead of a second effect.  A result
    may be recorded once per accepted recovery; a result from a superseded
    attempt is refused.  A lost acknowledgement is read back with
    ``reconcile``, never retried as a new operation.
    """

    def __init__(self, root):
        self.root = Path(root)
        self.events = self.root / "events"
        self.lock_path = self.root / ".lock"

    # -- reads -----------------------------------------------------------
    def _path(self, event_id):
        if not isinstance(event_id, str) or not _EVENT.fullmatch(event_id):
            raise RecoveryError(f"invalid recovery event id {event_id!r}")
        return self.events / f"{event_id}.json"

    def _load(self, event_id):
        path = self._path(event_id)
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError) as exc:
            raise RecoveryRefused(UNREADABLE_LEDGER, "cannot read recovery entry") from exc
        try:
            entry = json.loads(text)
        except ValueError as exc:
            raise RecoveryRefused(UNREADABLE_LEDGER, f"{path.name}: {exc}") from exc
        if not isinstance(entry, dict) or entry.get("schema") != SCHEMA:
            raise RecoveryRefused(UNREADABLE_LEDGER, f"{path.name}: not a ledger entry")
        if entry.get("ledger_version") not in SUPPORTED_LEDGER_VERSIONS:
            raise RecoveryRefused(UNREADABLE_LEDGER, f"{path.name}: unknown ledger version")
        if entry.get("event_id") != event_id:
            raise RecoveryRefused(UNREADABLE_LEDGER, f"{path.name}: event id mismatch")
        return entry

    def accepted(self, event_id):
        """The recorded receipt for one operation, or ``None``."""
        return self._load(event_id)

    def reconcile(self, event_id):
        """Re-read one operation after a lost acknowledgement; never re-perform."""
        return self._load(event_id)

    def entries(self):
        """Every accepted recovery, ordered by event id."""
        if not self.events.is_dir():
            return ()
        found = []
        for path in sorted(self.events.glob("*.json")):
            entry = self._load(path.stem)
            if entry is not None:
                found.append(entry)
        return tuple(found)

    # -- the single effect ----------------------------------------------
    def accept(self, decision):
        """Record one recovery decision; a duplicate returns the same receipt."""
        receipt, _ = self.claim(decision)
        return receipt

    def claim(self, decision):
        """Return the receipt and whether this call recorded it first.

        Reconcile after an interrupted effect using the same operation ID.
        The claim alone provides no proof of a launch or task result.
        """
        if not isinstance(decision, RecoveryDecision):
            raise RecoveryError("accept needs a RecoveryDecision")
        if decision.outcome not in (Outcome.RESUME, Outcome.REPLACE):
            raise RecoveryRefused(
                decision.reason or SILENCE,
                "only a resume or a replace is an accepted recovery")
        event_id = decision.event_id
        with _lock(self.lock_path):
            existing = self._load(event_id)
            if existing is not None:
                if existing.get("attempt") != decision.attempt:
                    raise RecoveryRefused(
                        IDENTITY_MISMATCH,
                        "the recorded operation belongs to another attempt")
                if decision.checked_identity or existing.get("checked_identity"):
                    old = tuple(existing.get(key) for key in
                                ("outcome", "authorized_attempt", "holder", "generation"))
                    new = (decision.outcome, decision.authorized_attempt or decision.attempt,
                           decision.holder, decision.generation)
                    if old != new or not existing.get("checked_identity"):
                        raise RecoveryRefused(SECOND_EFFECT, "operation already claimed")
                return existing, False
            exclusion_id = decision.exclusion_id
            if exclusion_id and any(
                    entry.get("exclusion_id", entry["event_id"]) == exclusion_id
                    for entry in self.entries()):
                raise RecoveryRefused(SECOND_EFFECT, "predecessor attempt already claimed")
            entry = {
                "schema": SCHEMA,
                "ledger_version": LEDGER_VERSION,
                "event_id": event_id,
                "exclusion_id": exclusion_id or event_id,
                "outcome": decision.outcome,
                "attempt": decision.attempt,
                "authorized_attempt": decision.authorized_attempt or decision.attempt,
                "holder": decision.holder,
                "generation": decision.generation,
                "accepted_at": decision.evidence.get("now"),
                "restored_sequence": (decision.restored or {}).get("sequence"),
                "gaps": list(decision.gaps),
                "results": [],
            }
            if decision.checked_identity:
                entry["checked_identity"] = True
            _atomic_write(self._path(event_id),
                          json.dumps(entry, sort_keys=True, indent=2).encode("utf-8"))
            return entry, True

    def record_result(self, event_id, *, attempt, result_id, holder=None, generation=None):
        """Record one returned result; dedupe a duplicate, refuse a late one."""
        _text(attempt, "attempt")
        _text(result_id, "result_id")
        with _lock(self.lock_path):
            entry = self._load(event_id)
            if entry is None:
                raise RecoveryRefused(
                    UNKNOWN_OPERATION, "no accepted recovery to reconcile")
            authorized = entry.get("authorized_attempt") or entry.get("attempt")
            if (attempt != authorized or entry.get("checked_identity") and (
                    holder != entry.get("holder") or type(generation) is not int
                    or generation != entry.get("generation"))):
                raise RecoveryRefused(
                    LATE_RESULT,
                    "the result does not match the authorized attempt, holder and generation")
            results = entry.setdefault("results", [])
            if result_id in results:
                return entry
            if results:
                raise RecoveryRefused(
                    SECOND_EFFECT,
                    "the recovered attempt already returned a result")
            results.append(result_id)
            _atomic_write(self._path(event_id),
                          json.dumps(entry, sort_keys=True, indent=2).encode("utf-8"))
            return entry


def render_recovery(decision, *, redactor=None):
    """A short, redacted board fragment for one recovery decision."""
    if not isinstance(decision, RecoveryDecision):
        raise RecoveryError("render_recovery needs a RecoveryDecision")
    r = redactor or worker_checkpoint.DEFAULT_REDACTOR
    lines = [
        f"Recovery {decision.outcome} for attempt {decision.attempt} "
        f"({decision.reason}).",
    ]
    if decision.holder:
        lines.append(f"Holder {decision.holder}; generation {decision.generation}.")
    restored = decision.restored
    if restored:
        lines.append(
            f"Restored checkpoint {restored.get('sequence')} from "
            f"{restored.get('base_revision')}; next step: "
            f"{r.redact(str(restored.get('next_step') or ''))}.")
    else:
        lines.append("No checkpoint restored.")
    if decision.receipt:
        state = "confirmed" if decision.receipt.get("confirmed") else "unconfirmed"
        # The fragment is a shared surface: identity is redacted too, so a token
        # smuggled into an operation id never reaches the board.
        operation = r.redact(str(decision.receipt.get("operation_id") or ""))
        lines.append(
            f"Original delivery receipt {operation} "
            f"is {state}; reconcile it, never re-post.")
    if decision.gaps:
        lines.append("Gaps: " + "; ".join(r.redact(str(gap)) for gap in decision.gaps) + ".")
    return "\n".join(lines)


__all__ = [
    "AdmissionEvidence",
    "CROSS_ASSIGNMENT",
    "DeliveryReceipt",
    "IDENTITY_MISMATCH",
    "LATE_RESULT",
    "LIVE_INCUMBENT",
    "MISSING_GENERATION",
    "NO_FRESH_ADMISSION",
    "NO_SUCCESSOR",
    "Observation",
    "Outcome",
    "RecoveryDecision",
    "RecoveryError",
    "RecoveryLedger",
    "RecoveryRefused",
    "RecoveryRequest",
    "ReleaseEvidence",
    "SCHEMA",
    "SECOND_EFFECT",
    "SILENCE",
    "STALE_CHECKPOINT",
    "STALE_SUCCESSOR",
    "State",
    "UNCONFIRMED_TRANSFER",
    "UNKNOWN_OBSERVATION",
    "UNKNOWN_OPERATION",
    "UNREADABLE_LEDGER",
    "plan_recovery",
    "recovery_event_id",
    "render_recovery",
]
