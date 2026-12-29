"""``otto.runtime.sweep`` — the fleet's 10-minute board sweep.

WR-4. One sweep, run by a fleet controller on its declared cadence, performs
three checks over the board messages it already reads:

1. **Fault dedup and routing.** A repeated ``TOOL-FAULT`` sharing one
   ``fault_key`` posts once and routes to the Chairman (machinery); a
   ``BLOCKED`` data or holder stall routes to the lane's Lead board.
2. **Custody timeout.** An expired 60-minute Lead custody lease is reverted
   to the fallback Lead, with the durable ref's rendered handoff.
3. **Receipt verification.** A ``DECISION`` that declares ``expect:`` must be
   answered by exactly one ``ACK``/``NACK`` naming it in ``reply_to`` within
   one tick; a ``NACK``, a duplicated receipt, or silence auto-escalates.

This module is pure over its inputs: it writes no comment, wakes nothing and
holds no timer. The controller that calls it owns delivery, the clock and the
trust decision about which messages it hands in. The event-driven wakes and
the ``STATUS``-on-``READY=0`` ceremony are deliberately absent (WR-4
amendment): those belong to WR-5–WR-7.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..core.board_codec import (
    BoardFormatError,
    BoardMessage,
    EXPECT_MESSAGE_TYPES,
    FAULT_MESSAGE_TYPE,
)

#: The machinery owner: a typed ``TOOL-FAULT`` is routed here.
CHAIRMAN = "chairman"
#: The lane's board: a data/holder stall, a custody timeout or a bad receipt routes here.
LEAD = "lead"

FAULT = "tool-fault"
STALL = "blocked-stall"
CUSTODY_TIMEOUT = "custody-timeout"
NACK = "nack"
DUPLICATE = "duplicate-receipt"
SILENT = "no-receipt"

_RECEIPT_TYPES = ("ACK", "NACK")


@dataclass(frozen=True)
class SweepAction:
    """One routed board action the controller must deliver.

    ``target`` names the recipient role (never a session or machine); ``kind``
    is the sweep's own disposition; ``key`` is the dedup/identity key; and
    ``body`` is the exact text to post. A ``SweepAction`` is a proposal only:
    the controller posts it under its own authority.
    """

    target: str
    kind: str
    key: str
    message_id: str
    body: str

    def to_dict(self) -> dict:
        return {"target": self.target, "kind": self.kind, "key": self.key,
                "message_id": self.message_id, "body": self.body}


def route_faults(messages: Iterable[BoardMessage]) -> tuple[SweepAction, ...]:
    """Deduplicate ``TOOL-FAULT`` by ``fault_key`` and route typed stalls.

    A repeated ``TOOL-FAULT`` with one ``fault_key`` yields exactly one action,
    addressed to the Chairman. Every ``BLOCKED`` message (a data or holder
    stall) yields its own action, addressed to the Lead. ``TOOL-FAULT`` must
    carry ``fault_key`` (the board vocabulary refuses one that does not).
    """
    actions: list[SweepAction] = []
    seen: set[str] = set()
    for message in messages:
        if message.message_type == FAULT_MESSAGE_TYPE:
            key = message.fault_key
            if key is None:
                raise BoardFormatError(
                    "a TOOL-FAULT must carry fault_key so repeats deduplicate")
            if key in seen:
                continue
            seen.add(key)
            actions.append(SweepAction(target=CHAIRMAN, kind=FAULT, key=key,
                                       message_id=message.message_id, body=message.body))
        elif message.message_type == "BLOCKED":
            actions.append(SweepAction(target=LEAD, kind=STALL, key=message.message_id,
                                       message_id=message.message_id, body=message.body))
    return tuple(actions)


def verify_receipts(decisions: Iterable[BoardMessage],
                    receipts: Iterable[BoardMessage]) -> tuple[SweepAction, ...]:
    """Require one ``ACK``/``NACK`` per ``DECISION`` that declares ``expect:``.

    A ``NACK`` escalates; a missing receipt (silence) escalates; a duplicated
    receipt also escalates, because two answers to one decision leave its
    outcome ambiguous. A decision with no ``expect:`` is not checked.
    """
    answered: dict[str, list[BoardMessage]] = {}
    for receipt in receipts:
        if receipt.message_type in _RECEIPT_TYPES and receipt.reply_to is not None:
            answered.setdefault(receipt.reply_to, []).append(receipt)
    actions: list[SweepAction] = []
    for decision in decisions:
        if decision.message_type not in EXPECT_MESSAGE_TYPES or decision.expect is None:
            continue
        got = answered.get(decision.message_id, [])
        if any(receipt.message_type == "NACK" for receipt in got):
            kind = NACK
        elif not got:
            kind = SILENT
        elif len(got) > 1:
            kind = DUPLICATE
        else:
            continue
        actions.append(SweepAction(
            target=LEAD, kind=kind, key=decision.message_id, message_id=decision.message_id,
            body=f"{kind} for {decision.message_type} {decision.message_id}: expect: {decision.expect}"))
    return tuple(actions)


def custody_timeout(store, *, now: float, fallback: str,
                    board: str | None = None) -> SweepAction | None:
    """Revert an expired 60-minute Lead custody lease to the fallback Lead.

    Delegates the CAS write and the handoff rendering to the durable
    coordination ref (WR-2) and returns the routed action, or ``None`` while
    custody is live, absent or already released.
    """
    revert = store.sweep_expired_custody(now=now, fallback=fallback, board=board)
    if revert is None:
        return None
    return SweepAction(target=LEAD, kind=CUSTODY_TIMEOUT, key=revert.holder,
                       message_id=f"custody:{revert.holder}", body=revert.handoff)


def sweep(messages: Sequence[BoardMessage], *, store=None, now: float | None = None,
          fallback: str | None = None, board: str | None = None) -> tuple[SweepAction, ...]:
    """Run all three checks over one board read and return the routed actions.

    ``messages`` is every message the controller read this tick. ``store`` is a
    :class:`otto.coordination.CoordinationStore`; when supplied with ``now`` and
    ``fallback`` the custody-timeout check runs too.
    """
    messages = tuple(messages)
    actions = list(route_faults(messages))
    actions += list(verify_receipts(
        (m for m in messages if m.message_type in EXPECT_MESSAGE_TYPES),
        (m for m in messages if m.message_type in _RECEIPT_TYPES)))
    if store is not None:
        if now is None or fallback is None:
            raise ValueError("a custody sweep requires now and fallback")
        revert = custody_timeout(store, now=now, fallback=fallback, board=board)
        if revert is not None:
            actions.append(revert)
    return tuple(actions)
