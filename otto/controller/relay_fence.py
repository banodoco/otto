"""P4-5a: the personal-relay fence adapter — canonical due-slot identity.

The relay daemon this leaf replaces fenced nothing and, where it fenced, keyed a
slot on the *poll* instant rather than the schedule's own *scheduled due*
instant. A ``12:00:17`` poll and the ``12:00:00`` cron occurrence therefore
minted two different keys, and the fence was never operationally bilateral.
:class:`RelayFenceAdapter` closes that gap: it maps a poll instant to the
schedule's canonical due slot **before** any ref is touched, so both sides of a
``(schedule_id, canonical_utc_slot)`` fence name the same slot.

Two invariants, and only two, are relied on:

* **uniqueness on the slot key** — the key is ``(schedule_id,
  canonical_utc_slot)`` and nothing else. ``generation`` is not part of it, so a
  takeover that advances ownership can never re-launch a spent slot.
* **ownership on the generation** — ``generation`` rises monotonically on every
  claim, so a host that lost the ref to another writer can no longer write.

The adapter is deliberately thin: it owns no runtime semantics, imports only the
standard library plus :mod:`otto.controller.cas`, :mod:`otto.controller.fence`
and (for typing) :mod:`otto.controller.runner`, and writes the **same
``schema=1`` document at the same ``refs/otto/coordination/schedules/<id>``
ref** as :class:`otto.controller.fence.GitCasScheduleFence` — the relay's half
reads it back with a plain :class:`otto.controller.cas.GitCas`.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Iterable, Mapping

from .cas import REF_ROOT, GitCas, canonical_utc_slot, ref_namespace_collisions
from .fence import (
    AMBIGUOUS,
    COMPLETED,
    DEFERRED_NO_LAUNCH,
    DISPATCHED,
    FAILED,
    RESERVED,
    SPENT_STATES,
    GitCasScheduleFence,
    ReservationRefused,
    ScheduleSlotKey,
    SlotReservation,
)

if TYPE_CHECKING:  # pragma: no cover - typing only, never imported at runtime
    from .runner import ScheduleSpec

__all__ = [
    "RelayFenceRefused",
    "RelayFenceAdapter",
    "RESERVED",
    "DISPATCHED",
    "COMPLETED",
    "FAILED",
    "DEFERRED_NO_LAUNCH",
    "AMBIGUOUS",
    "SPENT_STATES",
]

#: The windows a due-slot search widens through, smallest first, so the common
#: case (a poll moments after its occurrence) scans a minute rather than a year,
#: while a sparse cron (a weekly or a yearly one) is still resolved. Each window
#: is a lookback from the poll instant; the *latest* occurrence at or before the
#: poll is the due slot, whatever the schedule's period.
_LOOKBACK_WINDOWS = (
    timedelta(minutes=1),
    timedelta(hours=1),
    timedelta(days=1),
    timedelta(days=8),
    timedelta(days=366),
)


class RelayFenceRefused(ReservationRefused):
    """The adapter refused an operation; nothing was written.

    A :class:`otto.controller.fence.ReservationRefused` (itself a
    :class:`otto.controller.cas.ControllerRefused`) so a relay caller may catch
    the broad base while still reading the structured ``state``/``holder``/
    ``generation`` a spent-slot refusal carries.
    """


def _instant(polled_at: datetime | str) -> datetime:
    """``polled_at`` as an aware UTC ``datetime``, refusing a loose spelling.

    A canonical string is parsed exactly; a non-canonical or unparseable instant
    is refused rather than normalised, so two spellings of one slot can never
    reach the fence as two keys.
    """
    text = canonical_utc_slot(polled_at)
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


class RelayFenceAdapter:
    """The relay-facing fence: canonical due-slot identity over the shared refs.

    One real :class:`~otto.controller.fence.GitCasScheduleFence` per schedule —
    never ``None`` — over the *same* refs, schema and document shape the
    controller writes, so a relay host and a controller host contend for one
    ``(schedule_id, canonical_utc_slot)`` key bilaterally.
    """

    def __init__(self, remote: str | None, schedule_ids: Iterable[Any], *, holder: str,
                 ref_root: str = REF_ROOT, clock=None,
                 fences: Mapping[str, GitCasScheduleFence] | None = None) -> None:
        if not remote:
            raise RelayFenceRefused(
                "a relay fence adapter needs a git remote; an unfenced dispatch path is refused")
        self.remote = str(remote)
        self.ref_root = str(ref_root)
        self.holder = str(holder or "").strip()
        if not self.holder:
            raise RelayFenceRefused("a relay fence adapter needs a holder")
        ids: list[str] = []
        for item in schedule_ids:
            schedule_id = getattr(item, "schedule_id", None) or str(item)
            if not schedule_id:
                raise RelayFenceRefused(f"schedule {item!r} carries no id")
            ids.append(str(schedule_id))
        if not ids:
            raise RelayFenceRefused("a relay fence adapter needs at least one schedule")
        if len(set(ids)) != len(ids):
            raise RelayFenceRefused("a relay fence adapter was given a duplicate schedule id")
        self._ids = tuple(ids)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        # The collision check runs *before* any fence is built or written: a
        # namespace collision must be a refusal with nothing written, never a
        # first write that silently makes the second ref impossible.
        self._assert_ref_namespace_free()
        if fences is None:
            self._fences: dict[str, GitCasScheduleFence] = {
                schedule_id: GitCasScheduleFence(self.remote, schedule_id,
                                                 ref=f"{self.ref_root}/{schedule_id}",
                                                 clock=self._clock)
                for schedule_id in self._ids}
        else:
            self._fences = {}
            for schedule_id in self._ids:
                fence = fences.get(schedule_id) if hasattr(fences, "get") else None
                if fence is None:
                    raise RelayFenceRefused(
                        f"the injected fences carry no fence for {schedule_id!r}; a "
                        f"dispatch path is never handed None")
                self._fences[schedule_id] = fence

    # -- plumbing -------------------------------------------------------- #
    def _assert_ref_namespace_free(self) -> None:
        """Refuse a planned ref that collides with one already on the remote.

        One ``git ls-remote`` over the whole advertisement, so the bare
        ``refs/otto/coordination`` ancestor and every sibling ref are seen at
        once, before the first write.
        """
        probe = GitCas(self.remote, ref=f"{self.ref_root}/{self._ids[0]}")
        try:
            existing = probe.list_refs()
        finally:
            probe.close()
        for schedule_id in self._ids:
            ref = f"{self.ref_root}/{schedule_id}"
            collisions = ref_namespace_collisions(ref, existing)
            if collisions:
                rendered = ", ".join(f"{a} <-> {b}" for a, b in collisions)
                raise RelayFenceRefused(
                    f"{ref} collides with an existing ref on a conventional Git ref "
                    f"store ({rendered}); refs/otto/coordination and its children "
                    f"cannot coexist")

    @property
    def schedule_ids(self) -> tuple[str, ...]:
        return self._ids

    def ref_for(self, schedule_id: str) -> str:
        """The one ref this adapter's schedule fences on."""
        self.fence_for(schedule_id)
        return f"{self.ref_root}/{schedule_id}"

    def fence_for(self, schedule_id: str) -> GitCasScheduleFence:
        """This schedule's own fence — never ``None``."""
        fence = self._fences.get(str(schedule_id))
        if fence is None:
            raise RelayFenceRefused(f"{schedule_id!r} is not one of this adapter's schedules")
        return fence

    def _now(self) -> datetime:
        return self._clock()

    def _schedule_id(self, spec: Any) -> str:
        schedule_id = (getattr(spec, "schedule_id", None) or getattr(spec, "id", None)
                       or getattr(spec, "name", None))
        if not schedule_id:
            raise RelayFenceRefused(f"schedule {spec!r} carries no id")
        return str(schedule_id)

    def _key(self, key: ScheduleSlotKey | str, schedule_id: str | None = None) -> ScheduleSlotKey:
        """Coerce ``key`` to a :class:`ScheduleSlotKey` for its own schedule."""
        if isinstance(key, ScheduleSlotKey):
            return key
        if schedule_id is None:
            if len(self._ids) != 1:
                raise RelayFenceRefused(
                    "a bare slot string needs an explicit schedule_id on a multi-schedule adapter")
            schedule_id = self._ids[0]
        return ScheduleSlotKey.of(str(schedule_id), str(key))

    def close(self) -> None:
        for fence in self._fences.values():
            fence.close()

    # -- the core fix: poll instant -> scheduled due slot ---------------- #
    def due_slot(self, spec: "ScheduleSpec", polled_at: datetime | str) -> str | None:
        """The schedule's own canonical due slot at or before ``polled_at``.

        This is the whole point of the adapter: a ``12:00:17`` poll and the
        ``12:00:00`` occurrence it services resolve to the *same* canonical key,
        because the slot is read from the schedule's own cadence
        (``spec.due_slots``) rather than from the poll instant. ``None`` means
        nothing is due yet (a ``once`` still in the future, an interval whose
        phase has not arrived); an instant that is not canonical UTC is refused.
        """
        moment = _instant(polled_at)
        for window in _LOOKBACK_WINDOWS:
            slots = spec.due_slots(moment - window, moment)
            if slots:
                return slots[-1]
        return None

    def reserve_due(self, spec: "ScheduleSpec", polled_at: datetime | str, *,
                    ttl_s: float = 900.0,
                    no_launch_evidence: Mapping[str, Any] | None = None
                    ) -> SlotReservation | None:
        """Reserve the due slot for ``polled_at``: ownership, then the slot.

        ``None`` means nothing was due. Otherwise the ref is claimed or taken
        over (an absent or expired holder only — a live foreign holder is
        refused) and the canonical due slot is reserved **before** any dispatch,
        so a crash can never produce a second launch of it. A spent slot raises
        rather than overwriting the winner's row.

        ``no_launch_evidence`` re-arms a ``deferred_no_launch`` row, the one
        state that carries proof nothing ran.
        """
        slot = self.due_slot(spec, polled_at)
        if slot is None:
            return None
        schedule_id = self._schedule_id(spec)
        fence = self.fence_for(schedule_id)
        key = ScheduleSlotKey.of(schedule_id, slot)
        ownership = fence.ownership()
        if ownership is None:
            ownership = fence.claim_ownership(self.holder, expected_generation=0, ttl_s=ttl_s)
        elif ownership.holder != self.holder or ownership.expired(self._now()):
            # Adopt an absent or expired foreign holder; a *live* foreign holder
            # is refused here rather than started alongside.
            ownership = fence.take_over(self.holder, ttl_s=ttl_s)
        intent_id = uuid.uuid4().hex
        return fence.reserve_slot(key, self.holder, ownership.generation, intent_id,
                                  no_launch_evidence=no_launch_evidence)

    # -- ownership ------------------------------------------------------- #
    def take_over_expired(self, schedule_id: str, holder: str, *, now: datetime | str | None = None,
                          ttl_s: float = 900.0):
        """Adopt an **expired foreign** holder of ``schedule_id`` by takeover.

        Refuses (``RelayFenceRefused``) while the incumbent is still fresh: a
        host loop may not leave a live writer in place and start a second one.
        The takeover advances ``generation`` — ownership moves — but the slot
        keys it inherits are unchanged, so **every spent slot it inherits stays
        spent** and cannot be re-launched by the new holder.
        """
        fence = self.fence_for(schedule_id)
        moment = self._now() if now is None else _instant(now)
        current = fence.ownership()
        if current is not None and current.holder != holder and not current.expired(moment):
            raise RelayFenceRefused(
                f"{self.ref_for(schedule_id)} is held by {current.holder} until "
                f"{current.lease_until_utc}; refusing to displace a live holder",
                holder=current.holder, generation=current.generation)
        return fence.take_over(str(holder), ttl_s=ttl_s)

    # -- outcomes: thin, honest wrappers over the fence ------------------ #
    def record_outcome(self, key: ScheduleSlotKey | str, holder: str, generation: int, state: str,
                       receipt: Mapping[str, Any] | None = None, *,
                       no_launch_evidence: Mapping[str, Any] | None = None,
                       intent_id: str,
                       schedule_id: str | None = None) -> SlotReservation:
        """Record ``state`` for the slot; delegate straight to the fence.

        ``deferred_no_launch`` requires ``no_launch_evidence`` — the fence
        refuses a deferral without proof nothing ran, exactly as it would record
        an ``ambiguous`` row instead. ``intent_id`` binds the callback to the
        reservation it resolves.
        """
        resolved = self._key(key, schedule_id)
        return self.fence_for(resolved.schedule_id).record_outcome(
            resolved, str(holder), int(generation), state, receipt,
            no_launch_evidence=no_launch_evidence, intent_id=intent_id)

    def defer_no_launch(self, key: ScheduleSlotKey | str, holder: str, generation: int, *,
                        intent_id: str,
                        no_launch_evidence: Mapping[str, Any] | None = None,
                        schedule_id: str | None = None) -> SlotReservation:
        """Record an exit-75 deferral — ``deferred_no_launch``, evidence required.

        Without ``no_launch_evidence`` the fence refuses; a deferral that cannot
        prove nothing ran is not a deferral a later attempt may reopen.
        """
        if not no_launch_evidence:
            raise RelayFenceRefused(
                "deferred_no_launch needs no_launch_evidence; a deferral without proof "
                "nothing ran is recorded as ambiguous")
        return self.record_outcome(key, holder, generation, DEFERRED_NO_LAUNCH,
                                   no_launch_evidence=no_launch_evidence,
                                   intent_id=intent_id, schedule_id=schedule_id)

    def complete(self, key: ScheduleSlotKey | str, holder: str, generation: int,
                 receipt: Mapping[str, Any] | None = None, *, intent_id: str,
                 schedule_id: str | None = None) -> SlotReservation:
        """Record a known successful outcome — terminal and spent."""
        return self.record_outcome(key, holder, generation, COMPLETED, receipt,
                                   intent_id=intent_id, schedule_id=schedule_id)

    def fail(self, key: ScheduleSlotKey | str, holder: str, generation: int,
             receipt: Mapping[str, Any] | None = None, *, intent_id: str,
             schedule_id: str | None = None) -> SlotReservation:
        """Record a known non-zero outcome — terminal and spent, never relaunched."""
        return self.record_outcome(key, holder, generation, FAILED, receipt,
                                   intent_id=intent_id, schedule_id=schedule_id)

    def mark_ambiguous(self, key: ScheduleSlotKey | str, holder: str, generation: int,
                       receipt: Mapping[str, Any] | None = None, *, intent_id: str,
                       schedule_id: str | None = None) -> SlotReservation:
        """Record an unknown launch outcome: fail closed, never auto-relaunch.

        The slot is spent; :meth:`~otto.controller.fence.GitCasScheduleFence.
        reconcile_ambiguous` returns ``REQUIRES_RECONCILIATION`` and only an
        operator resolves it.
        """
        resolved = self._key(key, schedule_id)
        return self.fence_for(resolved.schedule_id).mark_ambiguous(
            resolved, str(holder), int(generation), receipt, intent_id=intent_id)
