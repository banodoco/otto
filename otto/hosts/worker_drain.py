"""Drain and fence one managed-worker attempt (RT-3).

The retirement policy (``dev/releases/managed-workers/retirement.md``) allows a
stop only through one narrow, fenced path. This module is that path for a
*single* attempt: it turns an authorised stop decision into exactly one durable
intent, serialises it against new work admission and against a replacement,
rechecks the exact provider identity immediately before the stop, and records a
checkpoint -- or, when a checkpoint cannot be confirmed, an explicit loss. Its
first rule is the policy's own sentence: **no action targets the replacement.**

Design rules, taken from the retirement decision table:

* **One durable intent per attempt.** The intent is written before any effect.
  A second request for the same attempt returns the first intent unchanged; a
  request for a *different* attempt is a replacement, never a rewrite.
* **Serialise with admission and replacement.** A drain holds one per-attempt
  fence (an exclusive lock) and acts only at the attempt's current fence
  generation. A controller whose generation is older than the fence is stale
  and is refused with no effect, so a late cancellation can never follow a new
  binding.
* **Recheck the exact identity before stopping.** The intent is bound to one
  ``operation/attempt/generation`` identity. Immediately before the stop the
  coordinator re-reads the durable record and refuses if the identity has been
  replaced; the stop itself is addressed to the *exact* resource id, so a stale
  holder can never redirect it at the successor.
* **Checkpoint, or an explicit loss.** An ordinary drain with no confirmed
  checkpoint is *held* (backup failure holds cleanup). A cancellation is the one
  reason that may stop a wedged attempt; it then records the loss explicitly.
* **Races are named, not raced.** New activity, a queued (unconfirmed)
  delivery, a still-starting child, a stale controller and an absolute
  cancellation deadline are each an explicit input with a defined outcome.

The coordinator owns no provider API of its own: it drives the existing AW-3
:class:`~deploy.aws.driver.client.TaskDriver` (``inspect``, ``reconcile``,
``drain`` and ``stop``) behind the :class:`StopDriver` protocol, so there is one
stop implementation and one identity convention in the tree.
"""

from __future__ import annotations

import fcntl
import json
import os
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Protocol, Sequence

# The identity convention and the durable operation record live in the AW-3
# driver.  Reuse them rather than defining a second drain vocabulary -- the same
# reason ``worker_inventory`` imports the driver.  ``deploy`` is not an
# installed package, so the tree is put on the import path as the AW-3 proofs do.
_ROOT = Path(__file__).resolve().parents[2]
_DEPLOY = _ROOT / "deploy" / "aws"
if _DEPLOY.is_dir() and str(_DEPLOY) not in sys.path:
    sys.path.insert(0, str(_DEPLOY))

from driver import OperationRecord, State  # noqa: E402
from driver.errors import DriverError, NotOwner  # noqa: E402
from driver.model import TaskView, identity_matches  # noqa: E402


class Reason:
    """Why an attempt is being drained; only one spells its own stop authority.

    The reason decides the stop authority exactly as the retirement table does:
    a terminal task, an idle child beyond grace and a lifetime-threshold drain
    are *ordinary* -- they need a confirmed checkpoint to proceed. Only the
    absolute cancellation deadline may stop an attempt whose checkpoint was
    never confirmed, and it must record that loss.
    """

    TASK_FINISHED = "task-finished"
    IDLE_BEYOND_GRACE = "idle-beyond-grace"
    LIFETIME_THRESHOLD = "lifetime-threshold"
    CANCELLATION = "cancellation-deadline"

    ALL = (TASK_FINISHED, IDLE_BEYOND_GRACE, LIFETIME_THRESHOLD, CANCELLATION)

    #: The reasons that may stop a wedged attempt without a confirmed checkpoint.
    FORCED = frozenset({CANCELLATION})


class Outcome:
    """The terminal state of one drain attempt."""

    STOPPED = "stopped"        # provider read the exact resource back as stopped
    UNRESOLVED = "unresolved"  # stop requested, but the provider has not confirmed
    REFUSED = "refused"        # a precondition failed; no effect was taken


class Code:
    """Why a drain was refused *before* any effect was taken."""

    NO_RESOURCE = "no-resource"            # the attempt owns no provider resource yet
    REPLACED = "replaced"                  # this attempt is already superseded
    STALE_CONTROLLER = "stale-controller"  # this controller's fence is superseded
    PENDING_DELIVERY = "pending-delivery"  # a queued effect is not yet confirmed
    LIVE_CHILD = "live-child"              # a child of this attempt is still running
    NEW_ACTIVITY = "new-activity"          # fresh work activity; an ordinary drain waits
    CHECKPOINT_LOST = "checkpoint-lost"    # ordinary drain needs a checkpoint; none
    ALREADY_STOPPED = "already-stopped"    # idempotent: the resource is already gone
    NOT_OWNER = "not-owner"                # the stop target is not this operation's
    UNKNOWN = "unknown"                    # the record could not be read


@dataclass(frozen=True)
class Identity:
    """The exact, provider-stable identity of one launch attempt."""

    operation_id: str
    attempt_id: str
    generation: int

    def __post_init__(self) -> None:
        for name in ("operation_id", "attempt_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"an identity needs a non-empty {name}")
        if type(self.generation) is not int or self.generation <= 0:
            raise ValueError("an identity generation is a positive integer")

    def key(self) -> str:
        """Return the durable key: one row per exact attempt."""

        return f"{self.operation_id}/{self.attempt_id}/g{self.generation}"

    def to_dict(self) -> dict[str, Any]:
        return {"operation_id": self.operation_id, "attempt_id": self.attempt_id,
                "generation": self.generation}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Identity":
        return cls(str(data["operation_id"]), str(data["attempt_id"]),
                   int(data["generation"]))

    @classmethod
    def from_record(cls, record: OperationRecord) -> "Identity":
        return cls(record.operation_id, record.attempt_id, record.generation)


@dataclass(frozen=True)
class Intent:
    """The one durable record of an authorised drain decision.

    ``checkpoint_ref`` names the checkpoint that must precede the stop;
    ``loss_reason`` is the explicit loss record written instead when no
    checkpoint could be confirmed. At least one of the two is always set, so
    every intent carries either a checkpoint or a stated loss.
    """

    intent_id: str
    identity: Identity
    reason: str
    requested_by: str
    deadline: float = 0.0
    checkpoint_ref: str = ""
    loss_reason: str = ""
    created_at: float = 0.0
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.reason not in Reason.ALL:
            raise ValueError(f"unknown drain reason {self.reason!r}")
        if not self.checkpoint_ref and not self.loss_reason:
            raise ValueError("an intent must carry a checkpoint or an explicit loss record")

    @property
    def forced(self) -> bool:
        """True for a reason that may stop an attempt without a checkpoint."""

        return self.reason in Reason.FORCED

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent_id": self.intent_id,
            "identity": self.identity.to_dict(),
            "reason": self.reason,
            "requested_by": self.requested_by,
            "deadline": self.deadline,
            "checkpoint_ref": self.checkpoint_ref,
            "loss_reason": self.loss_reason,
            "created_at": self.created_at,
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Intent":
        return cls(
            intent_id=str(data["intent_id"]),
            identity=Identity.from_dict(data["identity"]),
            reason=str(data["reason"]),
            requested_by=str(data["requested_by"]),
            deadline=float(data.get("deadline") or 0.0),
            checkpoint_ref=str(data.get("checkpoint_ref") or ""),
            loss_reason=str(data.get("loss_reason") or ""),
            created_at=float(data.get("created_at") or 0.0),
            notes=tuple(str(note) for note in data.get("notes") or ()),
        )


@dataclass(frozen=True)
class Receipt:
    """The explained outcome of one drain attempt, safe to retain and report."""

    intent_id: str
    identity: Identity
    outcome: str
    code: str = ""
    reason: str = ""
    resource_id: str = ""
    checkpoint_ref: str = ""
    loss_reason: str = ""
    pending_effects: tuple[str, ...] = ()
    children: tuple[str, ...] = ()
    activity: str = ""
    controller_epoch: int = 0
    stopped_at: str = ""
    at: float = 0.0
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent_id": self.intent_id,
            "identity": self.identity.to_dict(),
            "outcome": self.outcome,
            "code": self.code,
            "reason": self.reason,
            "resource_id": self.resource_id,
            "checkpoint_ref": self.checkpoint_ref,
            "loss_reason": self.loss_reason,
            "pending_effects": list(self.pending_effects),
            "children": list(self.children),
            "activity": self.activity,
            "controller_epoch": self.controller_epoch,
            "stopped_at": self.stopped_at,
            "at": self.at,
            "notes": list(self.notes),
        }


class StopDriver(Protocol):
    """The narrow AW-3 slice a drain needs.

    ``deploy.aws.driver.client.TaskDriver`` satisfies this structurally: a
    drain never lists or describes the provider itself, it drives the one
    operation the driver already owns.
    """

    def inspect(self, operation_id: str) -> Mapping[str, Any]:
        """Return the retained operation record without contacting the provider."""

    def reconcile(self, operation_id: str) -> Mapping[str, Any]:
        """Read the provider first, then return the exact operation record."""

    def drain(self, operation_id: str, *, checkpoint_ref: str) -> Mapping[str, Any]:
        """Record the checkpoint that must precede ``StopTask``."""

    def stop(self, operation_id: str, *, reason: str,
             expected_resource_id: str = "") -> Mapping[str, Any]:
        """Stop the one task this operation owns, or refuse the wrong target."""


class DrainStore:
    """A single-file, durable store for intents and fence generations.

    Layout::

        {"version": 1,
         "intents": {attempt-key: intent},
         "fences":  {attempt-key: {"epoch": n, "holder": "...", "at": t}}}

    One intent per attempt key, written atomically and never rewritten in place
    by a later request. The fence epoch is the monotonic generation admission
    and replacement share, so a superseded holder is always told apart from its
    successor.
    """

    VERSION = 1

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    # -- reads -------------------------------------------------------------
    def intent(self, key: str) -> Intent | None:
        row = self._load()["intents"].get(str(key))
        return Intent.from_dict(row) if isinstance(row, Mapping) else None

    def fence_epoch(self, key: str) -> int:
        row = self._load()["fences"].get(str(key))
        return int(row.get("epoch") or 0) if isinstance(row, Mapping) else 0

    # -- writes ------------------------------------------------------------
    def put_intent(self, intent: Intent) -> Intent:
        """Persist ``intent`` at its attempt key. Refuses to rewrite a different one."""

        key = intent.identity.key()
        document = self._load_document()
        existing = document["intents"].get(key)
        if existing is not None and existing != intent.to_dict():
            raise ValueError(f"an intent already exists for {key}")
        document["intents"][key] = intent.to_dict()
        self._write(document)
        return intent

    def advance_fence(self, key: str, *, epoch: int, holder: str) -> int:
        """Set the attempt's fence generation to ``epoch`` when it moves forward."""

        document = self._load_document()
        current = int((document["fences"].get(key) or {}).get("epoch") or 0)
        if epoch > current:
            document["fences"][key] = {"epoch": epoch, "holder": holder,
                                       "at": time.time()}
            self._write(document)
        return max(epoch, current)

    # -- storage -----------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        return self._load_document()

    def _load_document(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"version": self.VERSION, "intents": {}, "fences": {}}
        text = self.path.read_text(encoding="utf-8").strip()
        if not text:
            return {"version": self.VERSION, "intents": {}, "fences": {}}
        document = json.loads(text)
        if not isinstance(document, Mapping) or document.get("version") != self.VERSION:
            raise ValueError(f"unsupported drain store at {self.path}")
        return {"version": self.VERSION,
                "intents": dict(document.get("intents") or {}),
                "fences": dict(document.get("fences") or {})}

    def _write(self, document: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)


class DrainCoordinator:
    """Authorise, serialize and run the drain of exactly one attempt."""

    def __init__(self, store: DrainStore, *, clock=None) -> None:
        self.store = store
        self._clock = clock if clock is not None else time.time

    # -- authorise one intent ---------------------------------------------
    def request(self, *, identity: Identity, reason: str, requested_by: str,
                checkpoint_ref: str = "", loss_reason: str = "",
                deadline: float = 0.0, now: float | None = None,
                notes: Sequence[str] = ()) -> Intent:
        """Persist exactly one intent for ``identity`` and return it.

        A repeated request for the same attempt returns the first intent
        unchanged; the caller may not silently rewrite a recorded decision. A
        request that carries neither a checkpoint nor a stated loss is refused
        by :class:`Intent` itself: every authorised drain states one or the
        other.
        """

        when = self._clock() if now is None else now
        intent = Intent(
            intent_id=f"drain-{identity.key()}",
            identity=identity,
            reason=reason,
            requested_by=requested_by,
            deadline=deadline,
            checkpoint_ref=checkpoint_ref,
            loss_reason=loss_reason,
            created_at=when,
            notes=tuple(str(note) for note in notes),
        )
        # Serialise the read-modify-write with :meth:`run` and with any
        # concurrent request: the first intent recorded for an attempt is the
        # durable decision and is never clobbered by a second writer.
        with self.serialized(identity.key()):
            existing = self.store.intent(identity.key())
            if existing is not None:
                return existing
            return self.store.put_intent(intent)

    # -- serialize ---------------------------------------------------------
    @contextmanager
    def serialized(self, key: str) -> Iterator[None]:
        """Hold the per-attempt exclusive fence for the whole drain.

        Work admission and replacement take the same lock, so a drain never
        interleaves with a new admission or a takeover. The lock is a real
        ``flock`` on a sibling file; the durable fence generation, not the lock
        lifetime, is what refuses a stale holder after a restart.
        """

        lock_path = self.store.path.with_name(self.store.path.name + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(lock_path, "w", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    # -- run one attempt ---------------------------------------------------
    def run(self, intent: Intent, driver: StopDriver, *, controller_epoch: int = 0,
            observation: "TaskView | None" = None,
            new_activity: bool = False,
            pending_effects: Iterable[str] = (), children: Iterable[str] = (),
            now: float | None = None) -> Receipt:
        """Drain one attempt under its fence, rechecking identity before stop.

        The parameters name the races the policy calls out:

        ``controller_epoch``
            This controller's fence generation. Older than the attempt's fence
            is stale and is refused with no effect.
        ``observation``
            A fresh provider readback seen while draining. A readback for a
            different resource than the intent's is a replacement and refuses.
        ``new_activity``
            An observed work-activity signal for this attempt. An ordinary
            drain is refused while the attempt is doing fresh work; only a
            cancellation proceeds, and it records the activity.
        ``pending_effects``
            Queued but unconfirmed deliveries. An ordinary drain is held until
            they are reconciled; a cancellation proceeds and records them.
        ``children``
            Child identities still running under this attempt. An ordinary
            drain waits for them; a cancellation fences and records them.
        """

        key = intent.identity.key()
        when = self._clock() if now is None else now
        pending = tuple(str(effect) for effect in pending_effects)
        kids = tuple(str(child) for child in children)

        with self.serialized(key):
            epoch = self.store.fence_epoch(key)
            if controller_epoch < epoch:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.STALE_CONTROLLER, at=when,
                    controller_epoch=controller_epoch, notes=(
                        f"fence epoch {epoch} is ahead of this controller's "
                        f"{controller_epoch}",))
            if controller_epoch > epoch:
                self.store.advance_fence(key, epoch=controller_epoch, holder=intent.requested_by)

            record = self._read_record(driver, intent)
            if record is None:
                return self._receipt(intent, Outcome.REFUSED, code=Code.NO_RESOURCE,
                                     at=when, controller_epoch=controller_epoch,
                                     notes=("no durable operation record for this attempt",))

            # Recheck the exact identity before anything else: a newer attempt
            # that shares the operation id is a replacement, never this drain's.
            if Identity.from_record(record) != intent.identity:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.REPLACED, at=when,
                    resource_id=record.resource_id, controller_epoch=controller_epoch,
                    notes=("the current record is a different attempt/generation",))

            if record.state == State.STOPPED:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.ALREADY_STOPPED, at=when,
                    resource_id=record.resource_id, stopped_at=record.stopped_at,
                    controller_epoch=controller_epoch,
                    notes=("the provider has already read this resource back as stopped",))

            if not record.resource_id:
                return self._receipt(intent, Outcome.REFUSED, code=Code.NO_RESOURCE,
                                     at=when, controller_epoch=controller_epoch,
                                     notes=("the attempt owns no provider resource yet",))

            activity = ""
            if observation is not None:
                activity = self._classify_activity(observation, record, intent)
                if activity == Code.REPLACED:
                    return self._receipt(
                        intent, Outcome.REFUSED, code=Code.REPLACED, at=when,
                        resource_id=record.resource_id, controller_epoch=controller_epoch,
                        notes=("a fresh observation belongs to a replacement resource",))

            if not intent.forced and new_activity:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.NEW_ACTIVITY, at=when,
                    resource_id=record.resource_id, controller_epoch=controller_epoch,
                    activity=activity,
                    notes=("fresh work activity observed for this attempt; an "
                           "ordinary drain waits for it to fall idle",))

            # Queued delivery and a starting child hold an ordinary drain.
            if not intent.forced and pending:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.PENDING_DELIVERY, at=when,
                    resource_id=record.resource_id, pending_effects=pending,
                    controller_epoch=controller_epoch,
                    notes=("queued effects must be confirmed before an ordinary drain",))
            if not intent.forced and kids:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.LIVE_CHILD, at=when,
                    resource_id=record.resource_id, children=kids,
                    controller_epoch=controller_epoch,
                    notes=("a child of this attempt is still running",))

            notes: list[str] = []
            if activity:
                notes.append(activity)
            if intent.forced and pending:
                notes.append(f"cancellation proceeds with {len(pending)} unconfirmed effect(s)")
            if intent.forced and kids:
                notes.append(f"cancellation fences {len(kids)} running child(ren)")
            if intent.forced and new_activity:
                notes.append("cancellation proceeds despite fresh work activity")

            checkpoint_ref = intent.checkpoint_ref
            loss_reason = intent.loss_reason
            if checkpoint_ref:
                try:
                    driver.drain(intent.identity.operation_id, checkpoint_ref=checkpoint_ref)
                except DriverError as error:
                    # A checkpoint that the durable store refuses is a loss. An
                    # ordinary drain is then held; a cancellation proceeds and
                    # records it.
                    loss_reason = f"checkpoint {checkpoint_ref!r} refused: {error}"
                    checkpoint_ref = ""
                    notes.append(loss_reason)
                    if not intent.forced:
                        return self._receipt(
                            intent, Outcome.REFUSED, code=Code.CHECKPOINT_LOST, at=when,
                            resource_id=record.resource_id, loss_reason=loss_reason,
                            pending_effects=pending, children=kids,
                            controller_epoch=controller_epoch, activity=activity,
                            notes=tuple(notes))
            elif not intent.forced:
                # An ordinary drain with no checkpoint holds cleanup (backup
                # failure holds ordinary idle cleanup). Cancellation is the one
                # reason authorised to stop without one.
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.CHECKPOINT_LOST, at=when,
                    resource_id=record.resource_id, loss_reason=loss_reason,
                    pending_effects=pending, children=kids,
                    controller_epoch=controller_epoch, activity=activity,
                    notes=tuple(notes))

            # Recheck the exact identity one last time, then stop the *exact*
            # resource. A stale holder can never redirect the stop.
            current = self._read_record(driver, intent, reconcile=True)
            if current is None or Identity.from_record(current) != intent.identity \
                    or current.resource_id != record.resource_id:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.REPLACED, at=when,
                    resource_id=record.resource_id, checkpoint_ref=checkpoint_ref,
                    loss_reason=loss_reason, pending_effects=pending, children=kids,
                    controller_epoch=controller_epoch, activity=activity,
                    notes=tuple(notes) + ("identity changed between checkpoint and stop",))
            if current.state == State.STOPPED:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.ALREADY_STOPPED, at=when,
                    resource_id=current.resource_id, stopped_at=current.stopped_at,
                    checkpoint_ref=checkpoint_ref, loss_reason=loss_reason,
                    pending_effects=pending, children=kids,
                    controller_epoch=controller_epoch, activity=activity,
                    notes=tuple(notes) + ("the provider already read this resource "
                                          "back as stopped",))

            try:
                stopped = driver.stop(intent.identity.operation_id,
                                      reason=intent.reason,
                                      expected_resource_id=record.resource_id)
            except NotOwner as error:
                return self._receipt(
                    intent, Outcome.REFUSED, code=Code.NOT_OWNER, at=when,
                    resource_id=record.resource_id, checkpoint_ref=checkpoint_ref,
                    loss_reason=loss_reason, pending_effects=pending, children=kids,
                    controller_epoch=controller_epoch, activity=activity,
                    notes=tuple(notes) + (str(error),))
            except DriverError as error:
                # The stop was requested but not confirmed: leave it unresolved
                # for readback rather than report a clean stop.
                return self._receipt(
                    intent, Outcome.UNRESOLVED, at=when, resource_id=record.resource_id,
                    checkpoint_ref=checkpoint_ref, loss_reason=loss_reason,
                    pending_effects=pending, children=kids,
                    controller_epoch=controller_epoch, activity=activity,
                    notes=tuple(notes) + (f"stop not confirmed: {error}",))

            outcome = (Outcome.STOPPED if str(stopped.get("state")) == State.STOPPED
                       else Outcome.UNRESOLVED)
            if outcome == Outcome.UNRESOLVED:
                notes.append("provider has not read the resource back as stopped")
            return self._receipt(
                intent, outcome, at=when, resource_id=record.resource_id,
                checkpoint_ref=checkpoint_ref, loss_reason=loss_reason,
                pending_effects=pending, children=kids,
                controller_epoch=controller_epoch, activity=activity,
                stopped_at=str(stopped.get("stopped_at") or ""), notes=tuple(notes))

    # -- internals ---------------------------------------------------------
    def _read_record(self, driver: StopDriver, intent: Intent,
                     *, reconcile: bool = False) -> OperationRecord | None:
        try:
            receipt = (driver.reconcile(intent.identity.operation_id) if reconcile
                       else driver.inspect(intent.identity.operation_id))
        except DriverError:
            return None
        if not isinstance(receipt, Mapping):
            return None
        return OperationRecord.from_dict(receipt)

    def _classify_activity(self, observation: TaskView, record: OperationRecord,
                           intent: Intent) -> str:
        """Return an activity note, or :data:`Code.REPLACED` for a replacement.

        The observation must match the retained record's exact identity *and*
        name the same resource: a readback for any other resource is a
        replacement, and the drain refuses rather than act on it.
        """

        if not identity_matches(observation, record) or (
                observation.resource_id and observation.resource_id != record.resource_id):
            return Code.REPLACED
        status = observation.last_status or "unknown"
        return f"fresh activity for this attempt: {status}"

    def _receipt(self, intent: Intent, outcome: str, **fields: Any) -> Receipt:
        # An effect is only echoed when it was actually applied: a refusal that
        # took no action records neither a checkpoint nor a loss.
        fields.setdefault("checkpoint_ref", "")
        fields.setdefault("loss_reason", "")
        return Receipt(intent_id=intent.intent_id, identity=intent.identity,
                       outcome=outcome, reason=intent.reason, **fields)


__all__ = [
    "Code",
    "DrainCoordinator",
    "DrainStore",
    "Identity",
    "Intent",
    "Outcome",
    "Reason",
    "Receipt",
    "StopDriver",
]
