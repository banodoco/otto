"""P4-6b: the supervisor's tick cadence, generated from the declared schedule.

The unit that wakes the leaf — a ``systemd`` timer on Linux, a ``launchd``
``StartInterval`` on macOS — is *generated from the declared schedule*, never
from a machine binding committed in git. Nothing here reads the host: it takes
the same schedule list the runner will evaluate and returns the finest cadence
the declaration needs, so the installed unit is a function of what the host
declared rather than a constant someone typed into the installer.

The rule is deliberately simple and conservative:

* a schedule's **period** is the smallest gap between two consecutive slot
  instants the declaration produces (``interval`` ``30m`` → 1800 s, ``cron``
  ``0 9 * * *`` → 86400 s, ``weekly`` ``mon 09:30`` → 7 d, ``once`` → none);
* the **tick** also accounts for the phase of a cron row — five-minute
  polls staggered across minutes 0–4 require minute resolution;
* the tick is **rounded down** to the nearest cadence ``systemd`` can express
  exactly (and ``launchd`` can hold as an integer), so the rendered unit never
  asks for an interval the supervisor cannot keep.

``shadow`` mode claims no production slot, so an over-fine tick costs wake-ups
and nothing else; a tick coarser than a declared cadence would be the missed-slot
bug this module exists to prevent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import gcd
from typing import Any, Iterable, Protocol

__all__ = [
    "DEFAULT_TICK_SECONDS",
    "MIN_TICK_SECONDS",
    "REPRESENTABLE_TICKS",
    "Tick",
    "on_calendar",
    "schedule_period_seconds",
    "tick_for",
]

#: The finest tick the supervisor will ask for; a declared cadence tighter than
#: this is served by a one-minute wake-up, not a sub-minute one.
MIN_TICK_SECONDS = 60

#: The tick used when a host declares no schedule at all — the 5-minute timer
#: the fleet already ran, so a workspace that declares nothing keeps today's
#: behaviour.
DEFAULT_TICK_SECONDS = 300

#: Every tick expressible exactly by ``systemd`` (as an ``OnCalendar``) and by
#: ``launchd`` (as an integer ``StartInterval``). A derived period is rounded
#: down to the largest of these it can afford.
REPRESENTABLE_TICKS = (60, 120, 180, 300, 600, 900, 1200, 1800,
                       3600, 7200, 10800, 21600, 43200, 86400)

#: The horizon a schedule's slots are sampled over to read off its period: long
#: enough that a weekly declaration contributes two slots, bounded so reading the
#: period never walks an unbounded timeline.
_HORIZON = timedelta(days=15)

#: A cap on the sampled slots, so a one-minute declaration is read from its first
#: few hundred occurrences rather than its first fifteen thousand.
_SAMPLE_CAP = 512

#: A fixed anchor the sample is taken from, so the derived period — and therefore
#: the rendered unit — is deterministic and never depends on when the installer ran.
_ANCHOR = datetime(2026, 1, 1, tzinfo=timezone.utc)


class _Scheduled(Protocol):
    """The one method :func:`tick_for` needs from a declared schedule."""

    def due_slots(self, since: datetime, until: datetime) -> list[str]:  # pragma: no cover
        ...


@dataclass(frozen=True)
class Tick:
    """One generated cadence: the wake-up interval and its ``systemd`` spelling."""

    seconds: int
    on_calendar: str


def _instant(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def schedule_period_seconds(spec: _Scheduled) -> int | None:
    """The smallest gap between two consecutive slots of ``spec``, or ``None``.

    ``None`` means the declaration produces no recurring cadence inside the
    horizon — a ``once`` instant, a disabled schedule, or an empty one. Such a
    schedule constrains nothing and never forces the tick finer.
    """
    slots = spec.due_slots(_ANCHOR, _ANCHOR + _HORIZON)[:_SAMPLE_CAP]
    instants = [_instant(slot) for slot in slots]
    gaps = [(later - earlier).total_seconds()
            for earlier, later in zip(instants, instants[1:])]
    if not gaps:
        return None
    return int(min(gaps))


def _round_down(seconds: int) -> int:
    """The largest representable tick not coarser than ``seconds``."""
    for value in reversed(REPRESENTABLE_TICKS):
        if value <= seconds:
            return value
    return MIN_TICK_SECONDS


def on_calendar(seconds: int) -> str:
    """``seconds`` as an exact ``systemd`` ``OnCalendar`` expression.

    Every value in :data:`REPRESENTABLE_TICKS` renders to a form ``systemd``
    parses into that same cadence; anything else falls back to a one-minute
    expression, which is finer and so still never misses a declared slot.
    """
    if seconds == 60:
        return "*-*-* *:*:00"
    if seconds == 3600:
        return "*-*-* *:00:00"
    if seconds == 86400:
        return "*-*-* 00:00:00"
    if seconds < 3600 and seconds % 60 == 0 and 60 % (seconds // 60) == 0:
        return f"*:0/{seconds // 60}"
    if seconds % 3600 == 0 and 1 <= seconds // 3600 <= 23:
        return f"*-*-* 00/{seconds // 3600}:00:00"
    return "*-*-* *:*:00"


def tick_for(specs: Iterable[Any]) -> Tick:
    """The cadence the declared ``specs`` need, generated rather than assumed."""
    periods = []
    for spec in specs:
        period = schedule_period_seconds(spec)
        if period is None:
            continue
        if getattr(spec, "kind", None) == "cron":
            first = spec.next_slot(_ANCHOR)
            phase = int((_instant(first) - _ANCHOR).total_seconds())
            period = gcd(period, phase)
        periods.append(period)
    raw = min(periods) if periods else DEFAULT_TICK_SECONDS
    seconds = _round_down(max(raw, MIN_TICK_SECONDS))
    return Tick(seconds=seconds, on_calendar=on_calendar(seconds))
