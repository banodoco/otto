"""RT-3: drain and fence one managed-worker attempt.

The retirement policy (``dev/releases/managed-workers/retirement.md``) allows a
stop only for *one exact* attempt: "A previously authorized ordinary drain for
this exact resource", "Recheck under the lifecycle lock", "Fence writes, record
any missing work or ambiguous delivery, and stop the authorized disposable task
even if its process is wedged", and "No action targets the replacement".

This module owns the *drain act* -- the step between RT-1's health verdict and
RT-2's sweep: given one eligible attempt, (a) write one durable drain intent,
(b) take the lifecycle fence so the drain serializes with new work admission
and with a replacement, (c) recheck the *exact* identity against a fresh
provider read immediately before stopping, (d) persist a checkpoint, or an
explicit loss record when no checkpoint is possible, and (e) issue exactly one
stop.  It never decides *whether* to drain (RT-1) and never reconciles the
whole fleet (RT-2); it acts on one attempt.

Design rules (each is a test in ``tests/test_worker_drain.py``):

* **One intent per attempt and generation.** The intent is fsynced *before* the
  stop effect, so a lost stop reply leaves durable intent that RT-4 reconciles
  by readback -- it is never re-issued.  A second, *different* intent for the
  same ``(operation_id, generation)`` is refused, not silently overwritten.
* **The fence serializes admission, replacement and the drain.** A stale
  controller (lower generation than the stored holder) cannot acquire; a
  replacement (higher generation) supersedes; a peer at the same generation is
  refused while the fence is held.  A stale release is refused, so a late
  caller cannot drop a lock a newer holder owns.
* **Exact identity before the effect.** The identity checked immediately before
  the stop is the full tuple (provider, workspace, run, task, attempt,
  generation, operation_id, resource_id).  Any mismatch *refuses* the stop --
  in particular, a resource whose generation moved on is the replacement, and
  no action may target it.
* **Races refuse; they never guess.** New activity seen after the decision
  (a fresh assignment, a queued delivery, a child starting), a still-running
  authorised child, or a withdrawal of the cancellation terms *supersedes* the
  drain.  A drain only proceeds when the evidence says the attempt is finished,
  idle beyond grace, or cancellation was explicitly authorised at launch.
* **A checkpoint or an explicit loss.** Work state is persisted before the
  stop.  When no checkpoint can be written the loss is recorded explicitly, so
  a replacement always knows what it is missing -- never a silent gap.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import threading
from contextlib import contextmanager
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable, Protocol, Sequence

from .worker_checkpoint import DEFAULT_REDACTOR, Redactor, _atomic_write
from .worker_inventory import LaunchRecord, Resource


SCHEMA = 1


class DrainError(ValueError):
    """A refused drain: a stale controller, a foreign identity, a lost race."""


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise DrainError(f"{name} must be a non-empty string")
    return value


def _token(value, name):
    text = _text(value, name)
    if any(ch.isspace() for ch in text):
        raise DrainError(f"{name} must not contain whitespace")
    return text


def _epoch(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DrainError(f"{name} must be a number")
    return float(value)


# --- process and thread exclusion -----------------------------------------

#: One lock per absolute path, shared by every :class:`Fence` and
#: :class:`IntentStore` in this process; ``depth`` makes the lock reentrant so
#: a nested acquisition never deadlocks against itself.
_LOCKS: dict = {}
_LOCKS_GUARD = threading.Lock()


@contextmanager
def _exclusive(path):
    """Serialize a read-modify-write across threads *and* processes.

    A fence acquire/release and an intent write are read-check-write sequences;
    without a lock two writers can both observe the same prior state and both
    win.  The in-process :class:`threading.RLock` orders threads and lets a
    nested acquisition reuse the same file lock; the ``flock`` on the sibling
    ``*.lock`` file orders separate processes.

    The path is canonicalized with :func:`os.path.realpath` first, so two
    callers that reach the same underlying file through different spellings
    (a symlinked directory, a relative alias) share *one* ``RLock`` and *one*
    ``flock``.  Without that, aliased spellings would take distinct locks and
    two writers could both win -- or, on one thread, deadlock on a second
    ``flock`` of the same file.
    """
    key = os.path.realpath(str(path))
    with _LOCKS_GUARD:
        entry = _LOCKS.setdefault(key, {"rlock": threading.RLock(), "depth": 0, "fh": None})
    with entry["rlock"]:
        first = entry["depth"] == 0
        if first:
            lock_path = Path(f"{key}.lock")
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            fh = open(lock_path, "a+")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            except OSError:
                fh.close()          # never leak the descriptor if the lock is refused
                raise
            entry["fh"] = fh
        entry["depth"] += 1
        try:
            yield
        finally:
            entry["depth"] -= 1
            if entry["depth"] == 0 and entry["fh"] is not None:
                fcntl.flock(entry["fh"].fileno(), fcntl.LOCK_UN)
                entry["fh"].close()
                entry["fh"] = None


# --- vocabulary -----------------------------------------------------------

class Reason:
    """Why a drain is proposed; every value maps to a policy row."""

    IDLE = "idle"                  # task finished / confirmed idle beyond grace
    DEADLINE = "deadline"          # absolute cancellation deadline reached
    ORPHAN = "orphan"              # verified owned resource, orphan policy
    WARNING = "warning"            # lifetime warning threshold reached

    ALL = (IDLE, DEADLINE, ORPHAN, WARNING)
    #: A lifetime warning is a *bounded* drain -- stop new work and drain once
    #: the attempt is confirmed finished/idle beyond grace -- never an
    #: unconditional immediate stop with no evidence (retirement.md, warning row).
    IDLE_GATED = (IDLE, WARNING)


class DrainState(str, Enum):
    STOPPED = "stopped"            # one stop was issued for the exact attempt
    SUPERSEDED = "superseded"      # newer activity or a replacement won the race
    REFUSED = "refused"            # identity/fence/custody refused; nothing sent
    UNKNOWN = "unknown"            # incomplete evidence; act later, never guess


class Activity:
    """Kinds of concurrent event that can race the drain decision."""

    NEW_ASSIGNMENT = "new-assignment"
    QUEUED_DELIVERY = "queued-delivery"
    CHILD_STARTUP = "child-startup"
    TASK_FINISHED = "task-finished"
    CANCELLATION = "cancellation"
    FRESH_PROGRESS = "fresh-progress"

    ALL = (NEW_ASSIGNMENT, QUEUED_DELIVERY, CHILD_STARTUP, TASK_FINISHED,
           CANCELLATION, FRESH_PROGRESS)

    #: Activity that revives the attempt: it must supersede a pending drain.
    REVIVING = (NEW_ASSIGNMENT, QUEUED_DELIVERY, CHILD_STARTUP, FRESH_PROGRESS)


@dataclass(frozen=True)
class Event:
    """One timestamped observation relevant to the drain race."""

    kind: str
    at: float
    source: str = ""
    detail: str = ""

    def __post_init__(self):
        if self.kind not in Activity.ALL:
            raise DrainError(f"unknown activity kind {self.kind!r}")
        _epoch(self.at, "at")
        if not isinstance(self.source, str) or not isinstance(self.detail, str):
            raise DrainError("source and detail must be strings")

    def to_dict(self):
        return {"kind": self.kind, "at": self.at, "source": self.source,
                "detail": self.detail}


@dataclass(frozen=True)
class Thresholds:
    """Numbers from the policy's fake-clock rehearsal (retirement.md §operating)."""

    idle_grace: float = 120.0          # two minutes
    revocation_window: float = 0.0     # activity at/after ``decided_at`` revives

    @classmethod
    def default(cls):
        return cls()


DEFAULT_THRESHOLDS = Thresholds.default()


# --- durable intent -------------------------------------------------------

@dataclass(frozen=True)
class Intent:
    """One durable drain intent, identified by ``(operation_id, generation)``.

    Identity is the *same* tuple carried by :class:`~otto.hosts.worker_inventory.LaunchRecord`;
    the intent is written before the stop so a lost reply is reconciled, not retried.
    """

    workspace: str
    run: str
    task: str
    attempt: str
    generation: int
    operation_id: str
    provider: str
    resource_id: str | None
    reason: str
    decided_at: float
    deadline: float | None = None
    authorized_cancellation: bool = False

    def __post_init__(self):
        _text(self.workspace, "workspace")
        _text(self.run, "run")
        _text(self.task, "task")
        _text(self.attempt, "attempt")
        _token(self.operation_id, "operation_id")
        _text(self.provider, "provider")
        _text(self.reason, "reason")
        if self.reason not in Reason.ALL:
            raise DrainError(
                f"unknown drain reason {self.reason!r}; expected one of {Reason.ALL}")
        if isinstance(self.generation, bool) or not isinstance(self.generation, int) \
                or self.generation < 0:
            raise DrainError("generation must be an integer >= 0")
        if self.resource_id is not None:
            _token(self.resource_id, "resource_id")
        _epoch(self.decided_at, "decided_at")
        if self.deadline is not None:
            _epoch(self.deadline, "deadline")
        if not isinstance(self.authorized_cancellation, bool):
            raise DrainError("authorized_cancellation must be a bool")
        if self.reason == Reason.DEADLINE and not self.authorized_cancellation:
            raise DrainError(
                "an absolute-deadline stop requires explicit cancellation terms "
                "accepted at launch; a worker cannot extend its own deadline")

    @property
    def key(self) -> tuple:
        return (self.operation_id, self.generation)

    def identity(self) -> tuple:
        return (self.provider, self.workspace, self.run, self.task, self.attempt,
                self.generation, self.operation_id, self.resource_id)

    @classmethod
    def from_record(cls, record: LaunchRecord, *, reason, decided_at,
                    deadline=None, authorized_cancellation=False):
        return cls(workspace=record.workspace, run=record.run, task=record.task,
                   attempt=record.attempt, generation=record.generation,
                   operation_id=record.operation_id, provider=record.provider,
                   resource_id=record.resource_id, reason=reason,
                   decided_at=decided_at, deadline=deadline,
                   authorized_cancellation=authorized_cancellation)

    def to_dict(self):
        return {"schema": SCHEMA, "workspace": self.workspace, "run": self.run,
                "task": self.task, "attempt": self.attempt,
                "generation": self.generation, "operation_id": self.operation_id,
                "provider": self.provider, "resource_id": self.resource_id,
                "reason": self.reason, "decided_at": self.decided_at,
                "deadline": self.deadline,
                "authorized_cancellation": self.authorized_cancellation}

    @classmethod
    def from_dict(cls, payload):
        if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
            raise DrainError("unrecognized drain intent schema")
        try:
            return cls(workspace=payload["workspace"], run=payload["run"],
                       task=payload["task"], attempt=payload["attempt"],
                       generation=payload["generation"],
                       operation_id=payload["operation_id"],
                       provider=payload["provider"],
                       resource_id=payload.get("resource_id"),
                       reason=payload["reason"], decided_at=payload["decided_at"],
                       deadline=payload.get("deadline"),
                       authorized_cancellation=payload.get("authorized_cancellation", False))
        except KeyError as exc:
            raise DrainError(f"drain intent missing {exc.args[0]}") from None


class IntentStore:
    """A durable, restart-safe store of drain intents -- one per attempt+generation."""

    def __init__(self, root):
        self.root = Path(root)
        self.intents = self.root / "drains"
        self.outcomes = self.root / "outcomes"

    def _path(self, operation_id, generation):
        digest = hashlib.sha256(
            f"{operation_id}\x00{generation}".encode("utf-8")).hexdigest()
        return self.intents / f"{digest}.json"

    def get(self, operation_id, generation):
        path = self._path(operation_id, generation)
        try:
            payload = json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise DrainError(f"unreadable drain intent: {exc}") from None
        return Intent.from_dict(payload)

    def write(self, intent: Intent) -> Intent:
        """Persist one intent before the effect; idempotent, never overwritten."""
        if not isinstance(intent, Intent):
            raise DrainError("write needs an Intent")
        with _exclusive(self.root / "drains"):    # read-check-write under one lock
            existing = self.get(*intent.key)
            if existing is not None:
                if existing.identity() != intent.identity() or existing.reason != intent.reason:
                    raise DrainError(
                        f"operation {intent.operation_id} generation {intent.generation} "
                        f"already names a different drain intent")
                return existing
            _atomic_write(self._path(*intent.key),
                          json.dumps(intent.to_dict(), sort_keys=True).encode("utf-8"))
            return intent

    def all_intents(self) -> tuple:
        if not self.intents.is_dir():
            return ()
        found = []
        for path in sorted(self.intents.glob("*.json")):
            try:
                found.append(Intent.from_dict(json.loads(path.read_bytes())))
            except (OSError, ValueError) as exc:
                raise DrainError(f"unreadable drain intent {path.name}: {exc}") from None
        return tuple(found)

    def _outcome_path(self, operation_id, generation):
        digest = hashlib.sha256(
            f"{operation_id}\x00{generation}".encode("utf-8")).hexdigest()
        return self.outcomes / f"{digest}.json"

    def write_outcome(self, intent: Intent, *, checkpoint_ref, loss) -> None:
        """Persist the checkpoint ref or explicit loss for one drained attempt.

        Written before the stop, so a replacement after a restart never sees a
        silent gap: for the exact ``(operation_id, generation)`` it reads whether
        work was checkpointed or explicitly lost.
        """
        if not isinstance(intent, Intent):
            raise DrainError("write_outcome needs an Intent")
        if checkpoint_ref is None and loss is None:
            raise DrainError("an outcome is a checkpoint ref or an explicit loss")
        if loss is not None and not isinstance(loss, LossRecord):
            raise DrainError("loss must be a LossRecord")
        payload = {"schema": SCHEMA, "operation_id": intent.operation_id,
                   "generation": intent.generation, "checkpoint_ref": checkpoint_ref,
                   "loss": loss.to_dict() if loss is not None else None}
        _atomic_write(self._outcome_path(intent.operation_id, intent.generation),
                      json.dumps(payload, sort_keys=True).encode("utf-8"))

    def get_outcome(self, operation_id, generation):
        """The persisted ``{checkpoint_ref, loss}`` for one attempt, or ``None``."""
        path = self._outcome_path(operation_id, generation)
        try:
            payload = json.loads(path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise DrainError(f"unreadable drain outcome: {exc}") from None
        stored_loss = payload.get("loss")
        return {"checkpoint_ref": payload.get("checkpoint_ref"),
                "loss": LossRecord.from_dict(stored_loss) if stored_loss is not None else None}


# --- lifecycle fence ------------------------------------------------------

@dataclass(frozen=True)
class FenceToken:
    operation_id: str
    generation: int
    holder: str
    epoch: int
    at: float
    released: bool = False

    def to_dict(self):
        return {"operation_id": self.operation_id, "generation": self.generation,
                "holder": self.holder, "epoch": self.epoch, "at": self.at,
                "released": self.released}

    @classmethod
    def from_dict(cls, payload):
        try:
            return cls(operation_id=payload["operation_id"],
                       generation=payload["generation"], holder=payload["holder"],
                       epoch=payload["epoch"], at=payload["at"],
                       released=bool(payload.get("released", False)))
        except (KeyError, TypeError) as exc:
            raise DrainError(f"unreadable fence token: {exc}") from None


class Fence:
    """The lifecycle lock that serializes admission, replacement and the drain.

    The fence is per ``operation_id`` and holds the *current* ``generation``.

    * A caller whose generation is *below* the stored one is stale: refused.
    * A caller whose generation is *above* supersedes the holder (a replacement
      always wins).
    * A peer at the same generation is refused while the fence is held, so two
      writers cannot both act on one attempt.
    """

    def __init__(self, path):
        # Canonicalize once, so every read, write and lock for this fence resolves
        # to the *same* underlying file.  A fence reached through a symlink alias
        # must not become a second fence: writing the token through the alias with
        # ``os.replace`` would otherwise replace the link itself with a regular
        # file, after which the alias and its former target hold the fence
        # separately -- two live holders at one generation and two distinct locks.
        self.path = Path(os.path.realpath(str(path)))

    def read(self) -> FenceToken | None:
        try:
            payload = json.loads(self.path.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise DrainError(f"unreadable fence: {exc}") from None
        return FenceToken.from_dict(payload)

    def acquire(self, holder: str, *, operation_id: str, generation: int,
                now: float) -> FenceToken:
        """Take the fence and return its token; see :meth:`_acquire` for ``created``."""
        return self._acquire(holder, operation_id=operation_id, generation=generation,
                             now=now)[0]

    def _acquire(self, holder: str, *, operation_id: str, generation: int,
                 now: float, reentrant: bool = True) -> tuple[FenceToken, bool]:
        """Read-check-write the fence under one lock; returns ``(token, created)``.

        ``created`` is ``False`` only for an idempotent re-entry by the holder
        that already owns ``generation``, so the caller can tell whether *this*
        call took the fence (and must release it) or merely re-entered one it
        already holds.  A caller that must not share a token with a concurrent
        act of its own -- the drain -- passes ``reentrant=False``: then a fence
        already held at the same generation is refused even for the same holder
        name, so two concurrent drains of one attempt cannot both proceed.
        """
        _token(operation_id, "operation_id")
        _text(holder, "holder")
        _epoch(now, "now")
        with _exclusive(self.path):                 # read-check-write under one lock
            current = self.read()
            if current is not None and current.operation_id != operation_id:
                raise DrainError(
                    f"fence names operation {current.operation_id}; "
                    f"{operation_id} cannot take it")
            if current is not None:
                if generation < current.generation:
                    raise DrainError(
                        f"stale controller: generation {generation} is below the held "
                        f"generation {current.generation}")
                if generation == current.generation and not current.released:
                    if current.holder == holder and reentrant:
                        return current, False    # idempotent re-acquire while held
                    raise DrainError(
                        f"fence for operation {operation_id} generation {generation} "
                        f"is held by {current.holder}")
                # generation above the holder, or the same generation after a
                # release: a replacement (or a fresh holder) supersedes.
            token = FenceToken(operation_id=operation_id, generation=generation,
                               holder=holder, epoch=(current.epoch + 1) if current else 1,
                               at=float(now))
            _atomic_write(self.path, json.dumps(token.to_dict(), sort_keys=True).encode("utf-8"))
            return token, True

    def release(self, token: FenceToken) -> None:
        """Release the exact token, persisting an explicit released state.

        The released state keeps ``operation_id`` and ``generation``, so a stale
        controller (lower generation) stays refused and a stale ``release`` is
        still refused -- while a fresh holder at ``>= generation`` may acquire.
        """
        if not isinstance(token, FenceToken):
            raise DrainError("release needs a FenceToken")
        with _exclusive(self.path):                 # read-check-write under one lock
            current = self.read()
            if current is None or current.released or (
                    (current.operation_id, current.generation, current.epoch, current.holder)
                    != (token.operation_id, token.generation, token.epoch, token.holder)):
                raise DrainError("release refused: the fence moved to a newer holder")
            released = replace(current, released=True)
            _atomic_write(self.path, json.dumps(released.to_dict(), sort_keys=True).encode("utf-8"))


# --- checkpoint / loss ----------------------------------------------------

@dataclass(frozen=True)
class LossRecord:
    """An explicit, never-silent record of work that could not be checkpointed."""

    operation_id: str
    attempt: str
    generation: int
    reason: str
    at: float

    def to_dict(self):
        return {"operation_id": self.operation_id, "attempt": self.attempt,
                "generation": self.generation, "reason": self.reason, "at": self.at}

    @classmethod
    def from_dict(cls, payload):
        try:
            return cls(operation_id=payload["operation_id"], attempt=payload["attempt"],
                       generation=payload["generation"], reason=payload["reason"],
                       at=payload["at"])
        except (KeyError, TypeError) as exc:
            raise DrainError(f"unreadable loss record: {exc}") from None


class CheckpointPort(Protocol):
    """Persist work state for an attempt; returns a checkpoint ref or ``None``."""

    def save(self, intent: Intent) -> str | None: ...


class StopPort(Protocol):
    """Issue one provider stop for the exact resource; returns a receipt."""

    def stop(self, intent: Intent) -> "StopReceipt": ...


@dataclass(frozen=True)
class StopReceipt:
    accepted: bool
    provider: str
    resource_id: str | None
    operation_id: str
    at: float
    detail: str = ""

    def to_dict(self):
        return {"accepted": self.accepted, "provider": self.provider,
                "resource_id": self.resource_id, "operation_id": self.operation_id,
                "at": self.at, "detail": self.detail}


@dataclass(frozen=True)
class Outcome:
    """The explained result of one drain act."""

    state: DrainState
    reason: str
    intent: Intent | None = None
    checkpoint_ref: str | None = None
    loss: LossRecord | None = None
    receipt: StopReceipt | None = None
    detail: str = ""

    def to_dict(self):
        return {"state": self.state.value, "reason": self.reason,
                "checkpoint_ref": self.checkpoint_ref,
                "loss": self.loss.to_dict() if self.loss else None,
                "receipt": self.receipt.to_dict() if self.receipt else None,
                "detail": self.detail}


# --- identity recheck -----------------------------------------------------

def recheck_identity(intent: Intent, resource: Resource) -> None:
    """Refuse unless the live resource is the *exact* attempt the intent names.

    This is the check run immediately before the stop.  A resource whose
    generation (or any other identity field) moved on is the replacement, and
    no action may target it.
    """
    if not isinstance(resource, Resource):
        raise DrainError("recheck needs a Resource")
    expected = intent.identity()
    observed = (resource.provider, resource.workspace, resource.run, resource.task,
                resource.attempt, resource.generation, resource.operation_id,
                resource.resource_id)
    if observed != expected:
        raise DrainError(
            f"identity mismatch for operation {intent.operation_id}: "
            f"expected {expected!r}, observed {observed!r}; refusing to target a "
            f"different resource")


# --- the drain act --------------------------------------------------------

class Drainer:
    """Serialise and perform one drain: fence, recheck, checkpoint, stop."""

    def __init__(self, store: IntentStore, fence: Fence, stop_port: StopPort, *,
                 checkpoint: CheckpointPort | None = None,
                 thresholds: Thresholds = DEFAULT_THRESHOLDS,
                 redactor: Redactor = DEFAULT_REDACTOR):
        self.store = store
        self.fence = fence
        self.stop_port = stop_port
        self.checkpoint = checkpoint
        self.thresholds = thresholds
        self.redactor = redactor

    # -- race evaluation ---------------------------------------------------

    def _superseded_by(self, intent: Intent, events: Sequence[Event], *,
                       since: float | None = None) -> Event | None:
        """The first reviving event at/after ``since`` (default: the decision)."""
        threshold = intent.decided_at if since is None else since
        for event in sorted(events, key=lambda e: e.at):
            if event.kind in Activity.REVIVING and event.at >= threshold:
                return event
        return None

    def evaluate(self, intent: Intent, *, events: Sequence[Event] = (),
                 now: float | None = None) -> Outcome:
        """Decide, before touching the fence, whether the drain may proceed."""
        when = now if now is not None else intent.decided_at
        revoked = self._superseded_by(intent, events)
        if revoked is not None:
            return Outcome(DrainState.SUPERSEDED, reason=intent.reason, intent=intent,
                           detail=f"{revoked.kind} at {revoked.at} revives the attempt")
        if intent.reason == Reason.DEADLINE:
            if intent.deadline is None:
                return Outcome(DrainState.REFUSED, reason=intent.reason, intent=intent,
                               detail="deadline stop without a deadline")
            if when < intent.deadline:
                return Outcome(DrainState.REFUSED, reason=intent.reason, intent=intent,
                               detail="absolute deadline has not arrived")
        if intent.reason in Reason.IDLE_GATED:
            finished = [e for e in events if e.kind == Activity.TASK_FINISHED]
            if not finished:
                return Outcome(DrainState.UNKNOWN, reason=intent.reason, intent=intent,
                               detail="no finished/idle evidence; refusing to guess")
            settled = max(e.at for e in finished)
            revived = self._superseded_by(intent, events, since=settled)
            if revived is not None:
                return Outcome(DrainState.SUPERSEDED, reason=intent.reason, intent=intent,
                               detail=(f"{revived.kind} at {revived.at} revives the "
                                       f"attempt after it finished"))
            idle = when - settled
            if idle < self.thresholds.idle_grace:
                return Outcome(DrainState.UNKNOWN, reason=intent.reason, intent=intent,
                               detail=f"idle {idle:.0f}s is inside the "
                                      f"{self.thresholds.idle_grace:.0f}s grace")
        return Outcome(DrainState.STOPPED, reason=intent.reason, intent=intent,
                       detail="eligible")

    # -- the act -----------------------------------------------------------

    def _owns(self, token: FenceToken) -> bool:
        """True while ``token`` is still the exact, un-released fence holder."""
        current = self.fence.read()
        return current is not None and not current.released and (
            (current.operation_id, current.generation, current.epoch, current.holder)
            == (token.operation_id, token.generation, token.epoch, token.holder))

    def drain(self, intent: Intent, *, resource: Resource | None = None,
              events: Sequence[Event] = (), now: float | None = None,
              holder: str = "") -> Outcome:
        """Drain one attempt: fence -> recheck -> checkpoint -> intent -> one stop.

        Every refusal path returns an explained :class:`Outcome` and issues no
        stop; only a fully eligible, identity-checked attempt reaches
        ``stop_port.stop`` -- exactly once.  A lost stop reply leaves durable
        intent, so a retry reconciles by readback (RT-4), never a second stop.
        """
        holder = holder or intent.operation_id
        when = now if now is not None else intent.decided_at
        verdict = self.evaluate(intent, events=events, now=now)
        if verdict.state is not DrainState.STOPPED:
            return verdict

        # Fail closed without a bound, live resource: identity is rechecked
        # against a fresh provider read, so a missing read or an unbound
        # resource_id stops nothing.
        if resource is None:
            return Outcome(DrainState.UNKNOWN, reason=intent.reason, intent=intent,
                           detail="no live provider read; refusing to stop without identity")
        if intent.resource_id is None:
            return Outcome(DrainState.REFUSED, reason=intent.reason, intent=intent,
                           detail="intent has no bound resource_id; refusing to target "
                                  "an unbound resource")

        try:
            # Non-reentrant: a *second* concurrent drain of this attempt -- even
            # under the same holder name -- is refused rather than handed the same
            # token, so only one drain runs the backup and neither can clobber the
            # other's recorded outcome.
            token, took_fence = self.fence._acquire(
                holder, operation_id=intent.operation_id,
                generation=intent.generation, now=when, reentrant=False)
        except DrainError as exc:
            return Outcome(DrainState.REFUSED, reason=intent.reason, intent=intent,
                           detail=str(exc))
        try:
            # Critical section 1 (short): the one-stop guard and the exact identity
            # are read *under* the fence, before the backup.  The lock is released
            # for the backup itself, so a slow checkpoint never blocks a
            # replacement from superseding the fence.
            with _exclusive(self.fence.path):
                if not self._owns(token):
                    return Outcome(DrainState.SUPERSEDED, reason=intent.reason, intent=intent,
                                   detail="a replacement superseded the fence before the backup")
                try:
                    existing = self.store.get(intent.operation_id, intent.generation)
                except DrainError as exc:
                    return Outcome(DrainState.UNKNOWN, reason=intent.reason, intent=intent,
                                   detail=str(exc))
                if existing is not None:
                    return Outcome(DrainState.UNKNOWN, reason=existing.reason, intent=existing,
                                   detail=f"a drain intent for operation {existing.operation_id} "
                                          f"generation {existing.generation} already exists; "
                                          f"reconcile by readback (no second stop)")
                try:
                    recheck_identity(intent, resource)    # exact identity under the fence
                except DrainError as exc:
                    return Outcome(DrainState.REFUSED, reason=intent.reason, intent=intent,
                                   detail=str(exc))

            # The backup runs *outside* the fence lock: a long checkpoint save must
            # never hold the fence across a provider call.
            checkpoint_ref = None
            loss = None
            if self.checkpoint is not None:
                try:
                    checkpoint_ref = self.checkpoint.save(intent)
                except Exception as exc:          # backup failure is a loss, not a crash
                    loss = LossRecord(
                        operation_id=intent.operation_id, attempt=intent.attempt,
                        generation=intent.generation,
                        reason=f"checkpoint failed: {type(exc).__name__}: {exc}", at=when)
                    if intent.reason != Reason.DEADLINE:
                        # Ordinary cleanup holds: record the loss, persist *no*
                        # stop intent, leave the attempt retryable -- so a later
                        # authorized deadline stop is not blocked.  The write is
                        # guarded by the fence: a replacement that superseded during
                        # the backup records nothing, and a concurrent drain's
                        # already-recorded outcome is never clobbered with a loss.
                        with _exclusive(self.fence.path):
                            if not self._owns(token):
                                return Outcome(DrainState.SUPERSEDED, reason=intent.reason,
                                               intent=intent,
                                               detail="a replacement superseded the fence "
                                                      "before the loss was recorded")
                            try:
                                existing = self.store.get(intent.operation_id,
                                                          intent.generation)
                            except DrainError as exc:
                                return Outcome(DrainState.UNKNOWN, reason=intent.reason,
                                               intent=intent, detail=str(exc))
                            if existing is not None:
                                return Outcome(DrainState.UNKNOWN, reason=existing.reason,
                                               intent=existing,
                                               detail="this attempt is already recorded; "
                                                      "reconcile by readback (no second stop)")
                            self.store.write_outcome(intent, checkpoint_ref=None, loss=loss)
                        return Outcome(DrainState.UNKNOWN, reason=intent.reason, intent=intent,
                                       loss=loss,
                                       detail="checkpoint failed; holding ordinary cleanup (no stop)")
            if checkpoint_ref is None and loss is None:
                loss = LossRecord(operation_id=intent.operation_id, attempt=intent.attempt,
                                  generation=intent.generation, reason="no checkpoint written",
                                  at=when)

            # Critical section 2 (short): re-verify ownership and re-read the
            # one-stop guard *under* the fence, then persist the durable intent
            # immediately before the effect.  A replacement that won during the
            # backup leaves nothing persisted here and stops nothing.
            with _exclusive(self.fence.path):
                if not self._owns(token):
                    return Outcome(DrainState.SUPERSEDED, reason=intent.reason, intent=intent,
                                   detail="a replacement superseded the fence before the stop")
                try:
                    existing = self.store.get(intent.operation_id, intent.generation)
                except DrainError as exc:
                    return Outcome(DrainState.UNKNOWN, reason=intent.reason, intent=intent,
                                   detail=str(exc))
                if existing is not None:
                    return Outcome(DrainState.UNKNOWN, reason=existing.reason, intent=existing,
                                   detail=f"a drain intent for operation {existing.operation_id} "
                                          f"generation {existing.generation} already exists; "
                                          f"reconcile by readback (no second stop)")
                try:
                    stored = self.store.write(intent)  # durable intent immediately before the effect
                except DrainError as exc:
                    return Outcome(DrainState.REFUSED, reason=intent.reason, intent=intent,
                                   detail=str(exc))
                self.store.write_outcome(stored, checkpoint_ref=checkpoint_ref, loss=loss)
            # The stop runs outside the fence lock; the durable intent just
            # written already guarantees exactly one stop for this
            # (operation_id, generation) even if a replacement supersedes now.
            receipt = self.stop_port.stop(stored)      # exactly one stop
            return Outcome(DrainState.STOPPED, reason=stored.reason, intent=stored,
                           checkpoint_ref=checkpoint_ref, loss=loss, receipt=receipt,
                           detail="stopped")
        finally:
            if took_fence:
                try:
                    self.fence.release(token)
                except DrainError:
                    pass        # a superseded token must not crash the drain

    def render(self, outcome: Outcome) -> str:
        lines = [f"drain: {outcome.state.value} ({outcome.reason})"]
        if outcome.intent is not None:
            lines.append(f"operation: {outcome.intent.operation_id} "
                         f"generation {outcome.intent.generation}")
        if outcome.checkpoint_ref:
            lines.append(f"checkpoint: {outcome.checkpoint_ref}")
        if outcome.loss is not None:
            lines.append(f"loss: no checkpoint for {outcome.loss.operation_id}")
        if outcome.receipt is not None:
            lines.append(f"stop: accepted={outcome.receipt.accepted} "
                         f"resource={outcome.receipt.resource_id}")
        if outcome.detail:
            lines.append(f"detail: {outcome.detail}")
        return self.redactor.redact("\n".join(lines))


__all__ = [
    "Activity", "CheckpointPort", "DEFAULT_THRESHOLDS", "DrainError", "DrainState",
    "Drainer", "Event", "Fence", "FenceToken", "Intent", "IntentStore", "LossRecord",
    "Outcome", "Reason", "SCHEMA", "StopPort", "StopReceipt", "Thresholds",
    "recheck_identity",
]
