"""P4-5a: the bilateral ``(schedule_id, canonical_utc_slot)`` fence.

Two rules, and the difference between them is the whole point of this module:

* **Uniqueness** is ``(schedule_id, canonical_utc_slot)``. A slot that has been
  reserved, dispatched, completed or left ``ambiguous`` is spent *for ever*, by
  every holder at every generation. A takeover can never launch the same slot
  twice; only a ``deferred_no_launch`` slot carrying explicit
  ``no_launch_evidence`` may be retried, because only then is there proof that
  nothing ran.
* **Ownership** is ``generation``. ``claim_ownership`` bumps it atomically, and
  every reservation and every outcome is validated against the current
  ``(holder, generation)`` pair. A stale holder is refused, never silently
  merged.

The fence is Git CAS over ``refs/otto/coordination/schedules/<schedule_id>`` —
no SQLite, no ``flock``, no S3, so two hosts with no shared filesystem fence
each other exactly. ``git push --force-with-lease`` is the atomic step: the
remote refuses a push whose base moved, so the read-validate-write below is
linearisable without a lock, and a lost race changes nothing.

Fenced states and what each means for a later attempt:

======================  =============================================
state                   may this ``(schedule_id, slot)`` run again?
======================  =============================================
``reserved``            no — the slot is spent, dispatch may yet happen
``dispatched``          no
``completed``           no
``deferred_no_launch``  only with ``no_launch_evidence``
``ambiguous``           no — fail closed pending reconciliation
======================  =============================================

``reconcile_ambiguous`` returns :data:`REQUIRES_RECONCILIATION` and never
launches: an ambiguous crash outcome is a human decision, not a retry.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from .cas import (
    DEFAULT_BLOB,
    REF_ROOT,
    SCHEMA,
    ControllerRefused,
    FenceConflict,
    GitCas,
    canonical_utc_slot,
    schedule_ref,
)

__all__ = [
    "DEFAULT_BLOB",
    "REF_ROOT",
    "SCHEMA",
    "RESERVED",
    "DISPATCHED",
    "COMPLETED",
    "DEFERRED_NO_LAUNCH",
    "AMBIGUOUS",
    "SPENT_STATES",
    "SLOT_STATES",
    "REQUIRES_RECONCILIATION",
    "ReservationRefused",
    "ScheduleSlotKey",
    "ControllerOwnership",
    "SlotReservation",
    "GitCasScheduleFence",
]

RESERVED = "reserved"
DISPATCHED = "dispatched"
COMPLETED = "completed"
DEFERRED_NO_LAUNCH = "deferred_no_launch"
AMBIGUOUS = "ambiguous"

#: The states a slot never leaves once it is touched, whatever the generation.
#: ``deferred_no_launch`` is deliberately absent: it is the one state that
#: carries proof nothing ran, and it still needs the evidence to be retried.
SPENT_STATES = frozenset({RESERVED, DISPATCHED, COMPLETED, AMBIGUOUS})

SLOT_STATES = frozenset({RESERVED, DISPATCHED, COMPLETED, DEFERRED_NO_LAUNCH, AMBIGUOUS})

#: What an ambiguous slot returns: a reconciliation, never a relaunch.
REQUIRES_RECONCILIATION = "REQUIRES_RECONCILIATION"

#: How many times one logical write re-reads and retries after losing a race.
CAS_ATTEMPTS = 8


class ReservationRefused(ControllerRefused):
    """A reservation or outcome was refused; nothing was written."""

    def __init__(self, reason: str, *, slot: str | None = None, state: str | None = None,
                 holder: str | None = None, generation: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.slot = slot
        self.state = state
        self.holder = holder
        self.generation = generation


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class ScheduleSlotKey:
    """The uniqueness key: one schedule, one canonical UTC slot.

    Nothing else is part of it — not the holder, not the generation. That is the
    invariant, and it is the reason a takeover cannot re-launch a spent slot.
    """

    schedule_id: str
    canonical_utc_slot: str

    def __post_init__(self) -> None:
        if not self.schedule_id:
            raise ReservationRefused("a slot key needs a schedule id")
        # Normalised on construction: the canonical spelling is the key, so a
        # second spelling of one instant can never open a second slot.
        object.__setattr__(self, "canonical_utc_slot", canonical_utc_slot(self.canonical_utc_slot))

    @classmethod
    def of(cls, schedule_id: str, moment: datetime | str) -> "ScheduleSlotKey":
        return cls(schedule_id=schedule_id, canonical_utc_slot=canonical_utc_slot(moment))

    @property
    def name(self) -> str:
        """``<schedule_id>@<canonical_utc_slot>`` — the human spelling of the key."""
        return f"{self.schedule_id}@{self.canonical_utc_slot}"

    def to_dict(self) -> dict[str, str]:
        return {"schedule_id": self.schedule_id, "canonical_utc_slot": self.canonical_utc_slot}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ScheduleSlotKey":
        return cls(schedule_id=str(data["schedule_id"]),
                   canonical_utc_slot=str(data["canonical_utc_slot"]))


@dataclass(frozen=True)
class ControllerOwnership:
    """Who holds a schedule, at which generation, until when.

    ``generation`` fences *ownership*: it rises monotonically on every claim, so
    a holder that lost the ref to another host can no longer write. It is not
    part of the slot key and never makes a spent slot claimable again.
    """

    holder: str
    generation: int
    lease_until_utc: str
    acquired_at_utc: str | None = None

    def expired(self, now: datetime | str | None = None) -> bool:
        moment = now if isinstance(now, str) else _iso(now or datetime.now(timezone.utc))
        return moment > self.lease_until_utc

    def to_dict(self) -> dict[str, Any]:
        return {
            "holder": self.holder,
            "generation": self.generation,
            "lease_until_utc": self.lease_until_utc,
            "acquired_at_utc": self.acquired_at_utc,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ControllerOwnership":
        return cls(
            holder=str(data["holder"]),
            generation=int(data["generation"]),
            lease_until_utc=str(data["lease_until_utc"]),
            acquired_at_utc=data.get("acquired_at_utc"),
        )


@dataclass(frozen=True)
class SlotReservation:
    """One ``(schedule_id, canonical_utc_slot)`` and everything known about it.

    ``intent_id`` is minted before the launch and does not change; ``receipt``
    is the launcher's own evidence of what it did. A row that is ``reserved``
    with no receipt is the crash-at-dispatch case, and it is *not* retryable —
    absence of a receipt is not evidence that no launch happened.
    """

    schedule_id: str
    canonical_utc_slot: str
    holder: str
    generation: int
    state: str
    intent_id: str
    receipt: dict[str, Any] | None = None
    no_launch_evidence: dict[str, Any] | None = None
    updated_at: str = field(default="")

    def __post_init__(self) -> None:
        if self.state not in SLOT_STATES:
            raise ReservationRefused(
                f"{self.state!r} is not a slot state; expected one of {sorted(SLOT_STATES)}")
        canonical_utc_slot(self.canonical_utc_slot)

    @property
    def key(self) -> ScheduleSlotKey:
        return ScheduleSlotKey(self.schedule_id, self.canonical_utc_slot)

    @property
    def spent(self) -> bool:
        """Is this slot finished with, whatever a later generation would like?"""
        return self.state in SPENT_STATES

    def to_dict(self) -> dict[str, Any]:
        return {
            "schedule_id": self.schedule_id,
            "canonical_utc_slot": self.canonical_utc_slot,
            "holder": self.holder,
            "generation": self.generation,
            "state": self.state,
            "intent_id": self.intent_id,
            "receipt": self.receipt,
            "no_launch_evidence": self.no_launch_evidence,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SlotReservation":
        return cls(
            schedule_id=str(data["schedule_id"]),
            canonical_utc_slot=str(data["canonical_utc_slot"]),
            holder=str(data["holder"]),
            generation=int(data["generation"]),
            state=str(data["state"]),
            intent_id=str(data.get("intent_id") or ""),
            receipt=data.get("receipt"),
            no_launch_evidence=data.get("no_launch_evidence"),
            updated_at=str(data.get("updated_at") or ""),
        )


def _same_document(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    """Is a proposed write identical to what is already at the ref?

    Compared on the *content* that matters — the owner and every slot row — with
    ``updated_at`` excluded, since a claim that renews nothing still stamps the
    time. A write that changes neither must not happen.
    """
    def body(document: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "schema": document.get("schema"),
            "generation": document.get("generation"),
            "ownership": document.get("ownership"),
            "slots": document.get("slots") or {},
        }

    return body(left) == body(right)


class GitCasScheduleFence:
    """The fence over one schedule's ref: ownership CAS plus spent-slot uniqueness.

    Every method takes the ref, validates it against the remote's current sha and
    pushes conditionally on that sha. A lost race is retried from a fresh read
    (the *decision* is re-validated against the winner's document, not replayed),
    and a genuine refusal raises :class:`ReservationRefused` with nothing
    written.
    """

    def __init__(self, remote: str, schedule_id: str, *, ref: str | None = None,
                 cas: GitCas | None = None, clock=None) -> None:
        self.schedule_id = str(schedule_id)
        self.ref = ref or schedule_ref(self.schedule_id)
        self._cas = cas or GitCas(remote, ref=self.ref)
        # Free-running by default: a test drives time explicitly.
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    # -- plumbing -------------------------------------------------------- #
    @property
    def cas(self) -> GitCas:
        return self._cas

    def close(self) -> None:
        self._cas.close()

    def _now(self) -> datetime:
        return self._clock()

    def _write(self, mutate) -> dict[str, Any]:
        """One read-validate-CAS-push cycle, re-read and retried on a lost race.

        ``mutate(sha, document)`` returns the document to write, or raises to
        refuse. A :class:`FenceConflict` means another host won; the decision is
        re-made against *their* document on the next pass, which is what keeps
        the winner's write authoritative.
        """
        last: Exception | None = None
        for _ in range(CAS_ATTEMPTS):
            sha, document = self._cas.read()
            proposed = mutate(sha, document)
            if sha is not None and _same_document(proposed, document):
                # A re-validation that changes nothing writes nothing: an
                # idempotent renewal must not bump the ref's sha, or the shadow
                # gate's per-slot diff would report a write where there was only
                # a read.
                return proposed
            try:
                self._cas.compare_and_swap(proposed, expected=sha)
            except FenceConflict as exc:
                last = exc
                time.sleep(0)
                continue
            return proposed
        raise ReservationRefused(
            f"{self.ref} moved under this writer {CAS_ATTEMPTS} times; giving up "
            f"({last if last else 'no detail'})")

    @staticmethod
    def _ownership_of(document: Mapping[str, Any]) -> ControllerOwnership | None:
        raw = document.get("ownership")
        return ControllerOwnership.from_dict(raw) if isinstance(raw, Mapping) else None

    @staticmethod
    def _slots_of(document: Mapping[str, Any]) -> dict[str, SlotReservation]:
        return {name: SlotReservation.from_dict(row)
                for name, row in (document.get("slots") or {}).items()}

    @staticmethod
    def _render(document: Mapping[str, Any], *, ownership, slots, updated_at: str) -> dict[str, Any]:
        return {
            "schema": 1,
            "generation": ownership.generation if ownership else 0,
            "ownership": ownership.to_dict() if ownership else None,
            "slots": {name: row.to_dict() for name, row in sorted(slots.items())},
            "updated_at": updated_at,
        }

    # -- reads ----------------------------------------------------------- #
    def read(self) -> dict[str, Any]:
        """The schedule's document as the remote currently has it."""
        return self._cas.read()[1]

    def ownership(self) -> ControllerOwnership | None:
        return self._ownership_of(self.read())

    def reservation(self, key: ScheduleSlotKey | str, slot: str | None = None) -> SlotReservation | None:
        """This slot's row, or ``None`` if the slot was never touched."""
        if not isinstance(key, ScheduleSlotKey):
            key = ScheduleSlotKey(str(key), str(slot))
        return self._slots_of(self.read()).get(key.name)

    # -- ownership ------------------------------------------------------- #
    def claim_ownership(self, holder: str, expected_generation: int | None = None,
                        ttl_s: float = 900.0) -> ControllerOwnership:
        """Take or renew the schedule, bumping ``generation`` atomically.

        ``expected_generation`` (when given) is checked *inside* the CAS cycle, so
        two hosts claiming from ``gen=1`` cannot both reach ``gen=2``: the loser's
        push is refused and its decision is re-made against the winner.
        """
        holder = str(holder or "").strip()
        if not holder:
            raise ReservationRefused("a claim needs a holder")
        if ttl_s <= 0:
            raise ReservationRefused("a claim needs a positive ttl_s")

        def mutate(sha, document):
            current = self._ownership_of(document)
            generation = (current.generation if current else 0) + 1
            if expected_generation is not None and generation - 1 != int(expected_generation):
                raise ReservationRefused(
                    f"{self.ref} is at generation {generation - 1}, not the expected "
                    f"{expected_generation}",
                    holder=current.holder if current else None,
                    generation=generation - 1)
            now = self._now()
            lease = ControllerOwnership(
                holder=holder, generation=generation,
                lease_until_utc=_iso(now + timedelta(seconds=float(ttl_s))),
                acquired_at_utc=_iso(now))
            return self._render(document, ownership=lease,
                                slots=self._slots_of(document), updated_at=_iso(now))

        return ControllerOwnership.from_dict(self._write(mutate)["ownership"])

    def _validate_holder(self, document: Mapping[str, Any], holder: str, generation: int) -> None:
        current = self._ownership_of(document)
        if current is None:
            raise ReservationRefused(
                f"{self.ref} has no owner; {holder} must claim_ownership first", holder=holder)
        if current.holder != holder or current.generation != int(generation):
            raise ReservationRefused(
                f"{self.ref} is held by {current.holder} at generation {current.generation}, "
                f"not {holder} at {generation}",
                holder=current.holder, generation=current.generation)

    # -- slots ----------------------------------------------------------- #
    def reserve_slot(self, key: ScheduleSlotKey, holder: str, generation: int,
                     intent_id: str, *, no_launch_evidence: Mapping[str, Any] | None = None,
                     ) -> SlotReservation:
        """Atomically validate owner/generation and reserve the slot.

        The owner/vintage check and the spent-slot check happen inside one CAS
        cycle, so a reservation can never be the thing that lets a takeover
        re-run a spent slot. A slot already in ``reserved``/``dispatched``/
        ``completed``/``ambiguous`` is refused *even at a newer generation*; only
        ``deferred_no_launch`` with ``no_launch_evidence`` may be re-reserved,
        and the evidence is recorded on the retry.
        """
        if not isinstance(key, ScheduleSlotKey):
            raise ReservationRefused("reserve_slot needs a ScheduleSlotKey")
        intent_id = str(intent_id or "").strip()
        if not intent_id:
            raise ReservationRefused("a reservation needs an intent_id")

        def mutate(sha, document):
            self._validate_holder(document, holder, generation)
            slots = self._slots_of(document)
            existing = slots.get(key.name)
            if existing is not None:
                if existing.state in SPENT_STATES:
                    raise ReservationRefused(
                        f"slot {key.name} is already {existing.state} "
                        f"(holder {existing.holder}, generation {existing.generation}); "
                        f"a spent slot is never re-launched",
                        slot=key.name, state=existing.state, holder=existing.holder,
                        generation=existing.generation)
                # deferred_no_launch: only proof that nothing ran reopens the slot.
                if no_launch_evidence is None:
                    raise ReservationRefused(
                        f"slot {key.name} was deferred ({existing.holder} @ "
                        f"{existing.generation}) and no no_launch_evidence was supplied",
                        slot=key.name, state=existing.state, holder=existing.holder,
                        generation=existing.generation)
            now = self._now()
            row = SlotReservation(
                schedule_id=key.schedule_id, canonical_utc_slot=key.canonical_utc_slot,
                holder=holder, generation=int(generation), state=RESERVED,
                intent_id=intent_id,
                no_launch_evidence=dict(no_launch_evidence) if no_launch_evidence else None,
                updated_at=_iso(now))
            slots[key.name] = row
            return self._render(document, ownership=self._ownership_of(document), slots=slots,
                                updated_at=_iso(now))

        return SlotReservation.from_dict(self._write(mutate)["slots"][key.name])

    def _advance(self, key: ScheduleSlotKey, holder: str, generation: int, state: str,
                 *, receipt: Mapping[str, Any] | None = None,
                 no_launch_evidence: Mapping[str, Any] | None = None,
                 require_intent: str | None = None) -> SlotReservation:
        def mutate(sha, document):
            self._validate_holder(document, holder, generation)
            slots = self._slots_of(document)
            existing = slots.get(key.name)
            if existing is None:
                raise ReservationRefused(
                    f"slot {key.name} was never reserved; nothing to advance",
                    slot=key.name)
            if existing.holder != holder or existing.generation != int(generation):
                raise ReservationRefused(
                    f"slot {key.name} belongs to {existing.holder} @ {existing.generation}, "
                    f"not {holder} @ {generation}",
                    slot=key.name, state=existing.state, holder=existing.holder,
                    generation=existing.generation)
            if require_intent is not None and existing.intent_id != require_intent:
                raise ReservationRefused(
                    f"slot {key.name} carries intent {existing.intent_id!r}, not "
                    f"{require_intent!r}", slot=key.name, state=existing.state,
                    holder=existing.holder, generation=existing.generation)
            if existing.state == COMPLETED:
                raise ReservationRefused(
                    f"slot {key.name} is already completed; a completed slot is terminal",
                    slot=key.name, state=existing.state, holder=existing.holder,
                    generation=existing.generation)
            now = self._now()
            row = replace(
                existing, state=state,
                receipt=dict(receipt) if receipt is not None else existing.receipt,
                no_launch_evidence=(dict(no_launch_evidence) if no_launch_evidence is not None
                                    else existing.no_launch_evidence),
                updated_at=_iso(now))
            slots[key.name] = row
            return self._render(document, ownership=self._ownership_of(document), slots=slots,
                                updated_at=_iso(now))

        return SlotReservation.from_dict(self._write(mutate)["slots"][key.name])

    def record_dispatch(self, key: ScheduleSlotKey, holder: str, generation: int,
                        launch_receipt: Mapping[str, Any]) -> SlotReservation:
        """Record that this holder dispatched this slot, with the launcher's receipt.

        A reservation that is never advanced to ``dispatched`` is the crash-at-
        dispatch case, and it stays ``reserved``: an unproven dispatch is never
        turned into a retry.
        """
        return self._advance(key, holder, generation, DISPATCHED, receipt=launch_receipt)

    def record_outcome(self, key: ScheduleSlotKey, holder: str, generation: int, state: str,
                       receipt: Mapping[str, Any] | None = None, *,
                       no_launch_evidence: Mapping[str, Any] | None = None,
                       intent_id: str | None = None) -> SlotReservation:
        """Record the slot's outcome.

        ``deferred_no_launch`` requires ``no_launch_evidence`` — the record of
        *why* nothing ran — because that row is the only one a later attempt may
        reopen. ``ambiguous`` is how a crash is recorded: it fails closed.
        """
        if state == DEFERRED_NO_LAUNCH and not no_launch_evidence:
            raise ReservationRefused(
                "deferred_no_launch needs no_launch_evidence; a deferral without proof "
                "nothing ran is recorded as ambiguous")
        return self._advance(key, holder, generation, state, receipt=receipt,
                             no_launch_evidence=no_launch_evidence, require_intent=intent_id)

    def mark_ambiguous(self, key: ScheduleSlotKey, holder: str, generation: int,
                       receipt: Mapping[str, Any] | None = None) -> SlotReservation:
        """Record an unknown launch outcome. The slot is spent and needs a human."""
        return self._advance(key, holder, generation, AMBIGUOUS, receipt=receipt)

    def reconcile_ambiguous(self, key: ScheduleSlotKey, holder: str, generation: int, *,
                            resolution: str | None = None) -> str:
        """Resolve an ambiguous slot by hand — never by relaunching it.

        Returns :data:`REQUIRES_RECONCILIATION` for a slot that is still
        ambiguous. A slot recorded ``ambiguous`` is not auto-relaunched, and
        this method refuses to invent a verdict for it: an operator reconciles it
        with :meth:`record_outcome` after finding out what happened.
        """
        row = self.reservation(key)
        if row is None:
            return "UNKNOWN_SLOT"
        if row.state != AMBIGUOUS:
            return f"NO_RECONCILIATION_NEEDED:{row.state}"
        return REQUIRES_RECONCILIATION
