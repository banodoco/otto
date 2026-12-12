"""Optional selection for the existing dispatch cards reader.

Rules are trusted workspace functions, never expressions from task prose.
Selection can defer and order new starts. It cannot confer authority.
"""
from dataclasses import dataclass, replace
import re

from .dispatch_ports import CardObservation
from .dispatch_types import utc


@dataclass(frozen=True)
class _Selection:
    version: str
    rules: tuple[str, ...]
    waits: tuple[str, ...]
    rank: int


def selection_reader(read_cards, *, version, eligibility=None, priority=None):
    """Wrap the existing registered cards reader. Keep every observed task.

    Each named predicate takes a Card and returns a bool. Priority returns
    an integer, lower first within the same admission priority. Use a new
    version for each policy change. Select on immutable source facts, never
    on a moving wall clock. dispatch_not_before uses the observation clock.
    """
    rules = tuple((eligibility if eligibility is not None else {}).items())
    if (not callable(read_cards) or not isinstance(version, str) or not version.strip()
            or any(not isinstance(k, str) or not re.fullmatch(r"[a-z][a-z0-9_-]*", k)
                   or not callable(fn) for k, fn in rules)
            or priority is not None and not callable(priority)):
        raise ValueError("invalid dispatch selection policy")

    def select(card):
        if "dispatch_selection" in card.fields:
            raise ValueError("dispatch selection already bound")
        waits = []
        for name, predicate in rules:
            value = predicate(card)
            if type(value) is not bool:
                raise ValueError(f"{card.task}: {name} must return a boolean")
            if not value:
                waits.append(name)
        rank = priority(card) if priority is not None else 0
        if type(rank) is not int:
            raise ValueError(f"{card.task}: expected integer priority")
        policy = _Selection(version, tuple(k for k, _ in rules), tuple(waits), rank)
        return replace(card, fields={**card.fields, "dispatch_selection": policy})

    def read(invocation):
        observation = read_cards(invocation)
        if not isinstance(observation, CardObservation):
            raise ValueError("selection requires a complete CardObservation")
        return replace(observation, cards=tuple(select(c) for c in observation.cards))
    return read


def selection_wait(card, observed_at):
    """Explain a deferral without filtering the graph or inferring completion."""
    if "dispatch_not_before" in card.fields:
        value = card.fields["dispatch_not_before"]
        if not isinstance(value, str):
            raise ValueError(f"{card.task}: expected explicit UTC dispatch_not_before")
        due = utc(value)
        if observed_at < due:
            return f"not due until {due.isoformat()}"
    if "dispatch_selection" in card.fields:
        policy = card.fields["dispatch_selection"]
        if not isinstance(policy, _Selection):
            raise ValueError(f"{card.task}: selection must come from the registered reader")
        if policy.waits:
            return "waiting for " + ", ".join(policy.waits)
    return None
