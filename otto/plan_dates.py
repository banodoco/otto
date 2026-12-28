"""Calendar windows and display dates for private and permission-filtered plans."""

from datetime import date, datetime, timedelta, timezone

from .dated_source import TIMES, parse_date
from .dated_work import _local, _zone, civil_instant


def period(when, *, now, zone, day=None, week=None):
    """Return inclusive ISO days in the viewer's zone, or no bounds for all work."""
    display = _zone(zone)
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("the planning clock requires a UTC offset")
    if day is not None and week is not None:
        raise ValueError("choose either --day or --week")
    try:
        if day is not None or week is not None:
            first = parse_date(day if day is not None else week)
            if type(first) is not date:
                raise ValueError("specify a civil day as YYYY-MM-DD")
            when = "week" if week is not None else "today"
        elif when == "all":
            return None, None
        else:
            first = _local(now, display).date()
            if when == "tomorrow":
                first += timedelta(days=1)
            elif when == "week":
                first -= timedelta(days=first.weekday())
            elif when != "today":
                raise ValueError("expected today, tomorrow, week or all")
        # Match the weekly reader even with no rows. A midnight gap is fine,
        # but a whole skipped day must never be reported as a free day.
        for offset in range(7 if when == "week" else 1):
            last = first + timedelta(days=offset)
            civil_instant(last, display, "not_before")
    except OverflowError:
        raise ValueError("planning period outside supported date range") from None
    return first.isoformat(), last.isoformat()


def _moment(row, field, value, display):
    stamp = parse_date(value)
    civil = type(stamp) is date
    if field == "plan_day" and not civil:
        raise ValueError("plan_day must be a civil date")
    if civil:
        # Plan days float with the viewer. Other civil labels need the
        # source's explicitly visible zone before they can become instants.
        if field == "plan_day" or not row.get("source_zone"):
            return dict(field=field, value=value, day=value, time=None, instant=None,
                        unresolved=field != "plan_day")
        stamp = civil_instant(stamp, _zone(row["source_zone"]), field)
    local = _local(stamp, display)
    # Avoid inventing an appointment for a date-only value. A different
    # offset does need a clock so the viewer can see when the source day ends.
    show_time = not civil or local.utcoffset() != stamp.utcoffset()
    precision = "auto" if local.second or local.microsecond else "minutes"
    return dict(field=field, value=value, day=local.date().isoformat(),
                time=local.time().isoformat(timespec=precision) if show_time else None,
                instant=stamp.astimezone(timezone.utc).isoformat(timespec="microseconds"),
                unresolved=False)


def moments(row, *, zone):
    """Project only visible dates, including effective block starts on private rows."""
    display = _zone(zone)
    fields = [(field, row[field]) for field in TIMES if field in row]
    entries = [_moment(row, field, value, display) for field, value in fields]
    for start in dict.fromkeys(row.get("starts", ())):
        if start != row.get("not_before"):
            entries.append(dict(_moment(row, "not_before", start, display), inherited=True))
    # UTC order within the display day preserves both occurrences of a repeated hour.
    return sorted(entries, key=lambda m: (m["day"], m["instant"] or ""))
