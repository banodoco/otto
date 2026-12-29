"""C5a: ``otto ready`` — the 0-token actionability gate.

A lane that has nothing to do must cost nothing, but an unreadable lane must
never be mistaken for an idle one. This module is the pure decision behind
``otto ready``: before a turn is spent it answers *is this lane actionable?*
from the GH-2 shared read the caller already holds (:mod:`otto.shared_reads`).

Contracts, all enforced here rather than asserted:

* Actionable only with at least one unblocked card, one new trusted comment or
  one green pull request.
* Fail-closed: a read that failed or is stale returns ``unknown`` — never
  ``sleep`` — so an unreadable lane is escalated, not silently skipped. The
  same holds for a read shape this module does not recognise.
* A blocker is deduplicated by state *transition*: one line per new state,
  not one per pass.
* An unchanged green pull request is not re-woken: identity plus head, not
  mere presence, decides.

Nothing here calls a model, spends, writes, reads upstream, polls or
schedules. It is a function of the observation and the caller's prior
:class:`GateState`; the caller keeps the state, prints :func:`render` and
decides whether to wake.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .core.board_vocabulary import ACTIONABLE

__all__ = [
    "ACTIONABLE", "IDLE", "UNKNOWN",
    "READ_OK", "READ_FAILED", "READ_STALE",
    "WAKE", "ESCALATE", "SLEEP_NOT_A_DECISION",
    "EXIT_OK", "EXIT_UNKNOWN",
    "Card", "TrustedComment", "GreenPullRequest", "LaneObservation",
    "GateState", "GateDecision",
    "evaluate", "evaluate_many", "render", "observation_from_shared_read",
]

# Outcomes. `unknown` is the fail-closed answer; `sleep` is deliberately not
# among them and never will be: an unreadable lane is escalated, not skipped.
IDLE = "idle"
UNKNOWN = "unknown"

SLEEP_NOT_A_DECISION = ("the gate never returns 'sleep'; an unreadable lane is "
                        "'unknown' and is escalated")

# What the read says about itself. A caller that cannot say the read succeeded
# must not claim it did.
READ_OK = "ok"
READ_FAILED = "failed"
READ_STALE = "stale"

# What the caller does next.
WAKE = "wake"          # a turn is worth spending
ESCALATE = "escalate"  # the read is unusable; a human/owner decides

EXIT_OK = 0
EXIT_UNKNOWN = 1

_OBSERVATION_STATUSES = (READ_OK, READ_FAILED, READ_STALE)


@dataclass(frozen=True)
class Card:
    """One unit of lane work. A card is actionable when nothing blocks it."""

    id: str
    blocked_by: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("a card needs a nonempty id")
        object.__setattr__(self, "blocked_by",
                           tuple(str(reason) for reason in self.blocked_by))

    @property
    def unblocked(self) -> bool:
        return not self.blocked_by


@dataclass(frozen=True)
class TrustedComment:
    """One comment the caller's read already vouched for.

    ``trusted`` is the caller's verdict from its own reader; an untrusted
    comment is carried for the record and never makes a lane actionable.
    """

    id: str
    trusted: bool = True


@dataclass(frozen=True)
class GreenPullRequest:
    """A pull request whose checks/merge state is green, at one head.

    Wake-worthiness is decided by ``(id, head)``: an unchanged green head is
    not a new reason to spend a turn.
    """

    id: str
    head: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("a pull request needs a nonempty id")


@dataclass(frozen=True)
class LaneObservation:
    """The already-held read of one lane.

    The caller builds this from the observation it holds — ``READ_FAILED`` /
    ``READ_STALE`` with a reason, or ``READ_OK`` with what was seen. Building
    it fetches nothing.
    """

    lane: str
    status: str = READ_OK
    reason: str | None = None
    cards: tuple[Card, ...] = ()
    comments: tuple[TrustedComment, ...] = ()
    green_pull_requests: tuple[GreenPullRequest, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.lane, str) or not self.lane:
            raise ValueError("an observation needs a nonempty lane")
        object.__setattr__(self, "cards", tuple(self.cards))
        object.__setattr__(self, "comments", tuple(self.comments))
        object.__setattr__(self, "green_pull_requests",
                           tuple(self.green_pull_requests))

    @property
    def unreadable(self) -> bool:
        """True unless the read is known-good; anything unusual is unusable."""
        return self.status != READ_OK


@dataclass(frozen=True)
class GateState:
    """The caller's memory between passes: dedupe by transition, not by pass.

    ``blockers`` maps a blocker identity to the exact line last emitted, so a
    pass re-emits only when the blocker's state actually changed.
    ``green_heads`` maps a green pull request to the head last woken for.
    """

    blockers: Mapping[str, str] = field(default_factory=dict)
    green_heads: Mapping[str, str] = field(default_factory=dict)

    def with_blocker(self, key: str, line: str) -> "GateState":
        return GateState(blockers={**self.blockers, key: line},
                         green_heads=dict(self.green_heads))

    def with_green(self, pr_id: str, head: str) -> "GateState":
        return GateState(blockers=dict(self.blockers),
                         green_heads={**self.green_heads, pr_id: head})


@dataclass(frozen=True)
class GateDecision:
    """One pass's answer. The caller prints ``blocker_lines`` and keeps ``state``."""

    lane: str
    outcome: str
    action: str
    reason: str
    blocker_lines: tuple[str, ...] = ()
    turn_spent: bool = False
    exit_code: int = EXIT_OK
    state: GateState = field(default_factory=GateState)

    @property
    def actionable(self) -> bool:
        return self.outcome == ACTIONABLE

    @property
    def unknown(self) -> bool:
        return self.outcome == UNKNOWN

    @property
    def sleeps(self) -> bool:
        """Always False: the gate never decides to sleep."""
        return False


def _blocker_lines(lane: str, cards: Iterable[Card], state: GateState,
                   ) -> tuple[tuple[str, ...], GateState]:
    """Emit one line per blocked card whose state is new; dedupe otherwise."""
    lines: list[str] = []
    current = state
    for card in cards:
        if card.unblocked:
            continue
        line = f"{lane}: {card.id} blocked by {', '.join(card.blocked_by)}"
        key = f"{lane}:{card.id}"
        if current.blockers.get(key) == line:
            continue  # the same state as last pass: nothing new to say
        lines.append(line)
        current = current.with_blocker(key, line)
    return tuple(lines), current


def evaluate(observation: LaneObservation, *, state: GateState | None = None,
             ) -> GateDecision:
    """Decide one lane's actionability from the read the caller already holds.

    Pure: no model call, no spend, no write, no reader. A failed, stale or
    unrecognised read is ``unknown`` (exit 1, no turn); an idle lane prints its
    new blocker lines once and exits 0 with no turn spent.
    """
    state = GateState() if state is None else state
    lane = getattr(observation, "lane", None)
    status = getattr(observation, "status", None)
    if not isinstance(lane, str) or not lane or status not in _OBSERVATION_STATUSES:
        return GateDecision(
            lane=lane if isinstance(lane, str) else "<unnamed>",
            outcome=UNKNOWN, action=ESCALATE,
            reason=("read is unusable: expected one of "
                    f"{', '.join(_OBSERVATION_STATUSES)}, got {status!r}"),
            exit_code=EXIT_UNKNOWN, state=state)
    if observation.unreadable:
        reason = observation.reason or f"read reported {status}"
        return GateDecision(lane=lane, outcome=UNKNOWN, action=ESCALATE,
                            reason=reason, exit_code=EXIT_UNKNOWN, state=state)

    new_comments = tuple(c for c in observation.comments
                         if getattr(c, "trusted", False))
    new_green = tuple(pr for pr in observation.green_pull_requests
                      if state.green_heads.get(pr.id) != pr.head)
    unblocked = tuple(card for card in observation.cards if card.unblocked)

    if unblocked or new_comments or new_green:
        sources = []
        if unblocked:
            sources.append(f"{len(unblocked)} unblocked card(s)")
        if new_comments:
            sources.append(f"{len(new_comments)} new trusted comment(s)")
        if new_green:
            sources.append(f"{len(new_green)} green pull request(s)")
        current = state
        for pr in observation.green_pull_requests:
            current = current.with_green(pr.id, pr.head)
        blockers, current = _blocker_lines(lane, observation.cards, current)
        return GateDecision(
            lane=lane, outcome=ACTIONABLE, action=WAKE,
            reason="actionable: " + ", ".join(sources),
            blocker_lines=blockers, turn_spent=True, exit_code=EXIT_OK,
            state=current)

    # Idle: nothing to wake for. Report only genuinely new blockers; a green
    # head an earlier pass recorded stays recorded and quiet.
    blockers, current = _blocker_lines(lane, observation.cards, state)
    return GateDecision(
        lane=lane, outcome=IDLE, action="idle",
        reason="idle: no unblocked card, no new trusted comment, no green pull request",
        blocker_lines=blockers, turn_spent=False, exit_code=EXIT_OK, state=current)


def evaluate_many(observations: Iterable[LaneObservation], *,
                  state: GateState | None = None,
                  ) -> tuple[GateDecision, ...]:
    """One pass over several lanes, threading dedupe state through them."""
    current = GateState() if state is None else state
    decisions = []
    for observation in observations:
        decision = evaluate(observation, state=current)
        current = decision.state
        decisions.append(decision)
    return tuple(decisions)


def render(decision: GateDecision) -> str:
    """The gate's one-line-per-new-state report, for stdout."""
    head = f"{decision.lane}: {decision.outcome} ({decision.reason})"
    return "\n".join((head, *decision.blocker_lines))


def observation_from_shared_read(read: Any, *, lane: str,
                                 cards: Iterable[Card] = (),
                                 green_pull_requests: Iterable[GreenPullRequest] = (),
                                 ) -> LaneObservation:
    """Adapt the GH-2 shared read the caller already holds into an observation.

    Consumes the object in hand — a ``PollResult`` or ``WatchResult`` — and
    fetches nothing. A stale read and a read with no observation both come
    back ``unknown``: neither may be laundered into an idle lane. Trusted
    comments are the actionable entries of the read's batch.
    """
    if read is None:
        return LaneObservation(lane=lane, status=READ_FAILED,
                               reason="no shared read was supplied")
    if getattr(read, "stale", False):
        return LaneObservation(
            lane=lane, status=READ_STALE,
            reason=getattr(read, "reason", None) or "shared read is stale",
            cards=tuple(cards), green_pull_requests=tuple(green_pull_requests))
    watch = getattr(read, "watch", None)
    batch = getattr(watch, "batch", None)
    if batch is None:
        batch = getattr(read, "batch", None)
    if batch is None:
        return LaneObservation(
            lane=lane, status=READ_FAILED,
            reason="shared read carried no observation",
            cards=tuple(cards), green_pull_requests=tuple(green_pull_requests))
    comments = tuple(TrustedComment(str(comment_id))
                     for comment_id in _actionable_ids(batch))
    return LaneObservation(
        lane=lane, status=READ_OK, cards=tuple(cards), comments=comments,
        green_pull_requests=tuple(green_pull_requests))


def _actionable_ids(batch: Iterable[Any]) -> list[Any]:
    ids = []
    for entry in batch:
        if getattr(entry, "classification", None) != ACTIONABLE:
            continue
        logical = getattr(entry, "logical_id", None)
        ids.append(logical if logical else getattr(entry, "comment_id", None))
    return [value for value in ids if value is not None]
