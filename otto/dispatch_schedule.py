"""Represent a workspace's explicit recurring work in the existing task graph."""
from dataclasses import replace

from .dispatch_types import Card, canonical_task, utc


def scheduled_cards(series, occurrences, *, bind) -> tuple[Card, ...]:
    """Bind one stable card per UTC occurrence, in chronological order.

    Supply the complete authoritative series, including prior and held work.
    The host owns the calendar and must preserve occurrence identities. Its
    bind(task, due, previous_task) supplies the usual trusted execution facts
    and dependency on the preceding occurrence. Admission checks the resulting
    dispatch_not_before field. Reading the schedule never starts or closes work.
    """
    canonical_task(series)
    instants = sorted(utc(value) for value in occurrences)
    if len(set(instants)) != len(instants):
        raise ValueError("duplicate occurrence in scheduled series")

    cards = []
    previous = None
    for due in instants:
        stamp = due.isoformat(timespec="microseconds").replace("+00:00", "Z")
        task = series + "-" + stamp.replace("-", "").replace(":", "").replace(".", "")
        card = bind(task, due, previous)
        if not isinstance(card, Card) or card.task != task:
            raise ValueError("scheduled card must match the exact occurrence")
        if previous is not None and previous not in card.dependencies:
            raise ValueError("scheduled card must depend on its previous occurrence")
        if "dispatch_not_before" in card.fields and utc(card.fields["dispatch_not_before"]) != due:
            raise ValueError("conflicting scheduled due time")
        cards.append(replace(card, fields={**card.fields, "dispatch_not_before": stamp}))
        previous = task
    return tuple(cards)
