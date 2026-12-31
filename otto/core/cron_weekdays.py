"""The weekday field of a five-field cron expression, read once for every reader.

Standard cron (``cron(8)``, and what ``10 0 * * 1`` in the packaged Monday synthesis row
means) numbers the week from Sunday: ``0`` and ``7`` are Sunday, ``1`` Monday, up to ``6``
Saturday. Python's ``datetime.weekday()`` numbers it from Monday. Every reader that matches
a cron weekday against a date goes through :func:`cron_weekdays`, so a controller slot and
a schedule-collision check can never disagree about which day ``1`` is. Nothing here
imports the wider ``otto`` package, so every stratum can reach it.
"""
from __future__ import annotations

#: Cron's own order, Sunday first: a name's index is its cron number.
CRON_WEEKDAY_NAMES = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
_FULL_NAMES = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")


def _number(text: str) -> int:
    token = text.strip().lower()
    if token.isdigit():
        number = int(token)
        if number > 7:
            raise ValueError(f"cron weekday {text!r} is out of range 0..7")
        return number
    for names in (CRON_WEEKDAY_NAMES, _FULL_NAMES):
        if token in names:
            return names.index(token)
    raise ValueError(f"cron weekday {text!r} is not a number 0..7 or a day name")


def cron_weekdays(field: str) -> frozenset[int]:
    """The days a cron weekday field names, as Python weekdays (Monday is ``0``).

    A list of numbers (``0``-``7``, both ends Sunday) or day names, each optionally a range
    (``1-5``, ``mon-fri``, ``5-7``) with an optional step (``*/2``, ``1-5/2``); ``*`` is
    every day. Anything else raises ``ValueError``: an unreadable field is never a day.
    """
    days: set[int] = set()
    for part in str(field).split(","):
        body, slash, step_text = part.partition("/")
        if slash and not step_text.strip().isdigit():
            raise ValueError(f"cron weekday step in {part!r} is not a number")
        step = int(step_text) if slash else 1
        if step < 1:
            raise ValueError(f"cron weekday step in {part!r} must be positive")
        if body.strip() == "*":
            start, stop = 0, 6
        else:
            first, dash, last = body.partition("-")
            start = _number(first)
            stop = _number(last) if dash else (7 if slash else start)
            if start > stop:
                raise ValueError(f"cron weekday range {part!r} runs backwards")
        days.update((number + 6) % 7 for number in range(start, stop + 1, step))
    if not days:
        raise ValueError(f"cron weekday field {field!r} names no day")
    return frozenset(days)
