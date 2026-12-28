"""Civil days, planning periods and readiness vocabulary shared by calendar readers."""
from __future__ import annotations

from calendar import monthrange
from datetime import date

STATUSES = ("ready", "waiting", "blocked", "cancelled", "done")


def day(value):
    """The exchange format is a civil day. Never silently truncate an instant."""
    try:
        result = date.fromisoformat(value)
        if result.isoformat() == value:
            return result
    except (TypeError, ValueError):
        pass
    raise ValueError(f"expected YYYY-MM-DD, got {value!r}")


def period_bounds(period):
    """Inclusive endpoints for a loose planning horizon, never an implied due date."""
    if len(period) == 4:
        return day(period + "-01-01"), day(period + "-12-31")
    start = day(period + "-01")
    return start, start.replace(day=monthrange(start.year, start.month)[1])
