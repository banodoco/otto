"""``otto.runtime.occurrences`` — compile a declared wake into one typed occurrence (URS-1).

A workspace declares its wakes once: ``[role.<id>.check_ins.<name>]`` carries the
inherited defaults, ``[[schedules]]`` moves exactly one ``(binding, id)``, and the
resolved row names **one** atomic clock — ``cron``, ``interval`` or ``at``. Two
older producers describe the *same* wake in other words: a pack's
``[[contributes.obligations]]`` row names how often (``due = "daily" | "weekly"``)
and an ``otto-host`` block names the wall clock (``cadence_cron = "50 */3 * * *"``).
This module compiles all three into one typed :class:`Occurrence` — the UTC instant
a check-in will fire — so no declaration owns a second scheduler and no reader has
to re-derive a due time from prose.

The cron matcher is built on the shared weekday reader
:func:`otto.core.cron_weekdays.cron_weekdays` (the same one the controller's slot
reader uses), and its numeric dialect is the one ``otto.config`` already validates.
A parity suite pins this reader against ``otto.config._cron_error`` (validation) and
``otto.controller.runner._cron_next`` (the next instant), the same way
``tests/controller/test_cron_weekdays.py`` pinned the weekday reader, so the three
readers can never silently disagree.

It also renders the **shadow next-slot comparison**: today's rendered
``otto-schedule`` rows (``due_minutes`` in a declared timezone) compiled to the same
:class:`Occurrence`, so a migration can name every difference before any timer
moves. The module authors no schedule, installs nothing, reads no host and calls no
model. Standard library only (Python 3.11+).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol
from zoneinfo import ZoneInfo

from ..core.cron_weekdays import cron_weekdays

#: The pack-obligation ``due`` vocabulary and the period each names, in days.
#: It is the closed set ``packs/*/pack.toml`` writes today; an unknown word is
#: refused rather than read as "some period".
DUE_PERIOD_DAYS = {"daily": 1, "weekly": 7}

#: A duration as a declaration writes it — ``30m``, ``6h``, ``1d``.
_DURATION = re.compile(r"^([1-9]\d*)([smhd])$")
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

#: How far a cron search may run before it admits there is no next instant
#: (four years, so a Feb-29-only expression is still reachable).
CRON_HORIZON_DAYS = 366 * 4


class _Clock(Protocol):
    """The duck type of :class:`otto.core.workspace.Clock` — ``kind`` and ``value``."""

    kind: str
    value: str


class _Schedule(Protocol):
    """The duck type of :class:`otto.core.workspace.Schedule`."""

    binding: str
    id: str
    workstream: str
    message: str
    clock: _Clock | None
    enabled: bool


@dataclass(frozen=True)
class Occurrence:
    """One typed wake: which check-in fires, and the UTC instant it fires.

    ``id`` is the check-in name for a workspace declaration and the obligation
    ``id`` for a pack row. ``binding``/``role``/``workstream``/``message`` are the
    provenance the producer could name — empty when that producer has no such fact
    (a rendered ``otto-schedule`` row names a binding and a minute, never a check-in
    name), never invented.
    """

    due: datetime
    id: str = ""
    binding: str = ""
    role: str = ""
    workstream: str = ""
    message: str = ""


def _utc(moment: datetime) -> datetime:
    """``moment`` as an aware UTC instant, refusing a naive one."""
    if moment.tzinfo is None:
        raise ValueError("an occurrence is compiled from an aware UTC instant")
    return moment.astimezone(timezone.utc)


def duration_seconds(value: object) -> int:
    """The seconds a declared duration names, or raise (``30m`` → ``1800``)."""
    match = _DURATION.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError(f"interval {value!r} is not a duration such as '30m' or '6h'")
    return int(match.group(1)) * _UNITS[match.group(2)]


def _cron_sets(expression: str) -> tuple[frozenset[int], frozenset[int], frozenset[int],
                                          frozenset[int], frozenset[int]]:
    """The minute/hour/day/month/weekday sets a five-field cron names, or raise.

    The numeric dialect is the one ``otto.config._cron_error`` accepts (``*``,
    ``N``, ``N-M``, ``N,M`` with an optional ``/S``); the weekday field is read by
    the shared :func:`otto.core.cron_weekdays.cron_weekdays`. A malformed
    expression is unreadable, never a silently-zeroed run.
    """
    if not isinstance(expression, str) or len(expression.split()) != 5:
        raise ValueError(f"cron {expression!r} is not five fields")

    def values(field_text: str, low: int, high: int) -> frozenset[int]:
        allowed: set[int] = set()
        for part in field_text.split(","):
            if not part:
                raise ValueError(f"cron field {field_text!r} has an empty term")
            body, slash, step_text = part.partition("/")
            if slash and (not step_text.isdigit() or int(step_text) < 1):
                raise ValueError(f"cron step in {part!r} is not a positive number")
            step = int(step_text) if slash else 1
            if body == "*":
                start, stop = low, high
            else:
                first, dash, last = body.partition("-")
                if not first.isdigit() or (dash and not last.isdigit()):
                    raise ValueError(f"cron field {field_text!r} names a non-number")
                start = int(first)
                stop = int(last) if dash else (high if step > 1 else start)
            if start < low or stop > high or start > stop:
                raise ValueError(f"cron field {field_text!r} is out of range")
            allowed.update(range(start, stop + 1, step))
        if not allowed:
            raise ValueError(f"cron field {field_text!r} names no value")
        return frozenset(allowed)

    fields = expression.split()
    return (values(fields[0], 0, 59), values(fields[1], 0, 23), values(fields[2], 1, 31),
            values(fields[3], 1, 12), cron_weekdays(fields[4]))


def cron_instants(expression: str, after: datetime, *, count: int = 1,
                  horizon_days: int = CRON_HORIZON_DAYS) -> tuple[datetime, ...]:
    """The first ``count`` minutes matching a five-field cron, strictly after ``after``.

    The search walks days, then the declared hours and minutes in order, so it
    never steps minute-by-minute across empty months.
    """
    after = _utc(after)
    minutes, hours, days, months, weekdays = _cron_sets(expression)
    start = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    times = sorted((hour, minute) for hour in hours for minute in minutes)
    found: list[datetime] = []
    day = start.replace(hour=0, minute=0)
    horizon = day + timedelta(days=horizon_days)
    while day < horizon and len(found) < count:
        if day.month in months and day.day in days and day.weekday() in weekdays:
            for hour, minute in times:
                moment = day.replace(hour=hour, minute=minute)
                if moment >= start:
                    found.append(moment)
                    if len(found) >= count:
                        break
        day += timedelta(days=1)
    return tuple(found)


def interval_instants(value: str, after: datetime, *, count: int = 1) -> tuple[datetime, ...]:
    """The first ``count`` instants of a fixed interval strictly after ``after``.

    The phase is anchored to the Unix epoch, so it never shifts with the reader's
    ``after``: ``6h`` fires at ``00:00``/``06:00``/``12:00``/``18:00`` UTC and
    ``30m`` at ``:00``/``:30``, whatever second the caller asks at.
    """
    after = _utc(after)
    seconds = duration_seconds(value)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    elapsed = (after - epoch).total_seconds()
    step = int(elapsed // seconds) + 1
    first = epoch + timedelta(seconds=step * seconds)
    return tuple(first + timedelta(seconds=index * seconds) for index in range(count))


def _parse_instant(value: str) -> datetime:
    """A declared ``at`` value as an aware UTC instant, or raise."""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"at {value!r} is not an ISO-8601 instant") from exc
    if moment.tzinfo is None or moment.utcoffset() != timedelta(0):
        raise ValueError(f"at {value!r} must name UTC, as a trailing 'Z' or '+00:00'")
    return moment


def clock_instants(clock: _Clock, after: datetime, *, count: int = 1) -> tuple[datetime, ...]:
    """The next ``count`` instants one atomic clock fires, strictly after ``after``."""
    after = _utc(after)
    if clock.kind == "cron":
        return cron_instants(clock.value, after, count=count)
    if clock.kind == "interval":
        return interval_instants(clock.value, after, count=count)
    if clock.kind == "at":
        moment = _parse_instant(clock.value)
        return (moment,) if moment > after else ()
    raise ValueError(f"unknown clock kind {clock.kind!r}")


def occurrences(schedule: _Schedule, after: datetime, *, count: int = 1) -> tuple[Occurrence, ...]:
    """One resolved ``Schedule`` compiled to its typed occurrences.

    A row that is off, or that names no clock, yields nothing — a parked check-in
    is not a wake.
    """
    if not schedule.enabled or schedule.clock is None:
        return ()
    return tuple(
        Occurrence(id=schedule.id, due=moment, binding=schedule.binding,
                   workstream=schedule.workstream, message=schedule.message)
        for moment in clock_instants(schedule.clock, after, count=count))


def compile_declaration(schedules, after: datetime, *, count: int = 1) -> tuple[Occurrence, ...]:
    """Every resolved schedule of a workspace declaration, compiled in ``(binding, id)`` order."""
    rows: list[Occurrence] = []
    for key in sorted(schedules.resolved):
        rows.extend(occurrences(schedules.resolved[key], after, count=count))
    return tuple(rows)


def obligation_instants(obligation: Mapping[str, object], *, cadence_cron: str,
                        after: datetime, count: int = 1) -> tuple[Occurrence, ...]:
    """One pack ``[[contributes.obligations]]`` row compiled to its typed occurrences.

    The obligation names *how often* (``due`` — ``daily`` or ``weekly``); the
    ``otto-host`` block's ``cadence_cron`` names *when in the day*. A ``weekly``
    row fires on the weekday its host cron names, or on ``after``'s weekday when
    that field is ``*``; ``daily`` fires every day. The instant is the earliest
    declared ``hour:minute`` grid point strictly after ``after``.
    """
    after = _utc(after)
    due = obligation.get("due")
    if not isinstance(due, str) or due not in DUE_PERIOD_DAYS:
        raise ValueError(
            f"obligation due {due!r} is not one of {', '.join(sorted(DUE_PERIOD_DAYS))}")
    minutes, hours, _, _, weekdays = _cron_sets(cadence_cron)
    if due == "weekly" and len(weekdays) < 7:
        allowed_days = weekdays
    elif due == "weekly":
        allowed_days = frozenset({after.weekday()})
    else:
        allowed_days = frozenset(range(7))
    times = sorted((hour, minute) for hour in hours for minute in minutes)
    role = obligation.get("role")
    found: list[Occurrence] = []
    day = after.replace(hour=0, minute=0, second=0, microsecond=0)
    horizon = day + timedelta(days=CRON_HORIZON_DAYS)
    while day < horizon and len(found) < count:
        if day.weekday() in allowed_days:
            for hour, minute in times:
                moment = day.replace(hour=hour, minute=minute)
                if moment > after:
                    found.append(Occurrence(id=str(obligation.get("id", "")), due=moment,
                                            role=str(role) if isinstance(role, str) else ""))
                    if len(found) >= count:
                        break
        day += timedelta(days=1)
    return tuple(found)


def rendered_row_occurrences(row: Mapping[str, object], after: datetime, *,
                             count: int = 1) -> tuple[Occurrence, ...]:
    """Today's rendered ``otto-schedule`` row compiled to the same typed occurrence.

    The row names ``due_minutes`` in a declared ``timezone`` and recurs hourly, so
    the shadow side is the next ``count`` minute-of-hour hits in that zone,
    converted to UTC.
    """
    after = _utc(after)
    zone = ZoneInfo(str(row["timezone"]))
    minutes = {int(value) for value in row["due_minutes"]}  # type: ignore[union-attr]
    moment = after.astimezone(zone).replace(second=0, microsecond=0) + timedelta(minutes=1)
    found: list[Occurrence] = []
    horizon = moment + timedelta(days=366)
    while moment < horizon and len(found) < count:
        if moment.minute in minutes:
            found.append(Occurrence(due=moment.astimezone(timezone.utc),
                                    role=str(row.get("role", "")),
                                    binding=str(row.get("binding_id", "")),
                                    workstream=str(row.get("check_in", "")),
                                    message=str(row.get("session", ""))))
        moment += timedelta(minutes=1)
    return tuple(found)


def shadow_differences(declared: Iterable[Occurrence],
                       rendered: Iterable[Occurrence]) -> list[str]:
    """Every difference between a declaration and today's rows, each explained.

    The comparison is by ``(binding, due)`` — one wake at one instant — because a
    rendered ``otto-schedule`` row names a binding and a minute, never a check-in
    name. Both sides are the same :class:`Occurrence`, so a migration reads exactly
    which instants the new declaration adds and which the rendered rows still
    carry, never a silent swap.
    """
    def key(occurrence: Occurrence) -> tuple[str, datetime]:
        return (occurrence.binding, occurrence.due)

    def describe(side: str, occurrence: Occurrence) -> str:
        name = f"id={occurrence.id!r} " if occurrence.id else ""
        return f"{side}: binding={occurrence.binding!r} {name}due={occurrence.due.isoformat()}"

    left = {key(item): item for item in declared}
    right = {key(item): item for item in rendered}
    differences: list[str] = []
    for missing in sorted(left.keys() - right.keys()):
        differences.append(describe("declared-only", left[missing]))
    for extra in sorted(right.keys() - left.keys()):
        differences.append(describe("rendered-only", right[extra]))
    return differences
