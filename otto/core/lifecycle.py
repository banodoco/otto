"""The project's lifecycle vocabulary and the requirements for entering it.

P3-F1a lifted this module out of the ``delivery`` pack.  It is a pure
vocabulary (``dataclasses`` and ``re`` only) that the ``core``/``workspace``/
``engine`` strata *and* every pack read, so philosophy §2 gives it one home in
``core`` — the leaf primitive more than one stratum needs.
"""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Status:
    name: str
    terminal: bool
    meaning: str
    needs: tuple[str, ...] = ()


NAMED_OWNER = "named-owner"
COMPLETION_ASSESSMENT = "completion-assessment"
NEEDS = (NAMED_OWNER, COMPLETION_ASSESSMENT)


STATUSES = (
    Status("queued", False, "planned, not started"),
    Status("active", False, "explicitly started", (NAMED_OWNER,)),
    Status("blocked", False, "known impediment"),
    Status("paused", False, "deliberately stopped"),
    Status("done", True, "accepted completion evidence", (COMPLETION_ASSESSMENT,)),
    Status("cancelled", True, "intentionally abandoned, with reason in the plan"),
)


def names():
    return tuple(status.name for status in STATUSES)


def terminal():
    return tuple(status.name for status in STATUSES if status.terminal)


def phrase():
    values = names()
    return ", ".join(values[:-1]) + " or " + values[-1]


def route_pattern():
    return r"(?i)\b(" + "|".join(re.escape(name) for name in names()) + r")\b"


def requiring(need):
    if need not in NEEDS:
        known = ", ".join(NEEDS)
        raise ValueError(f"unknown lifecycle need {need!r}; known needs: {known}")
    return tuple(status.name for status in STATUSES if need in status.needs)


def definitions():
    return "; ".join(f"`{status.name}` = {status.meaning}" for status in STATUSES) + "."


# --- Declared vocabulary (DS-2) -------------------------------------------------
# The symbols above stay the fixed default vocabulary. The symbols below are
# the declared surface: a workspace maps its own state words onto the five
# shared categories and declares what each date field means. Nothing here
# changes the default vocabulary or the default Now rendering.

CATEGORIES = ("waiting", "active", "blocked", "done", "cancelled")

DATE_ROLES = ("due", "starts", "ends", "happens")


def category_of(word, mapping):
    """Return the declared category for one authored word, or None."""
    return mapping.get(word)


@dataclass(frozen=True)
class DeclaredDate:
    """One validated authored date value with its declared role(s)."""

    raw: str
    roles: tuple[str, ...]
    unset: bool = False
    start: object = None
    end: object = None
    is_range: bool = False


_DATE_ONLY = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_DATETIME = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?"
    r"(Z|[+-]\d{2}:\d{2}|[+-]\d{4})?")
_IANA_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:/[A-Za-z0-9_+\-]+)+")


def _calendar_date(year, month, day, raw):
    import datetime as _dt
    try:
        return _dt.date(int(year), int(month), int(day))
    except ValueError:
        raise ValueError(f"impossible date {raw!r}") from None


def _parse_instant_parts(text):
    """Parse one endpoint, returning (value, sub-microsecond fraction).

    A datetime must carry an explicit UTC offset or IANA zone; no host
    timezone is inferred, and ambiguous/nonexistent zone-local times are
    refused so the author can supply an explicit offset.

    Fractional seconds are preserved to microsecond precision in the
    returned datetime. Digits beyond six cannot be stored in a datetime,
    so they are truncated there deterministically; they are returned
    separately as a fraction of a second so range ordering can still
    use them instead of silently treating distinct instants as equal.
    """
    import datetime as _dt
    from fractions import Fraction
    text = text.strip()
    match = _DATE_ONLY.fullmatch(text)
    if match:
        return _calendar_date(*match.groups(), text), Fraction(0)
    zone_name = None
    bracket = re.search(r"\[([^\]]+)\]\s*$", text)
    if bracket:
        zone_name = bracket.group(1).strip()
        text = text[:bracket.start()].strip()
    tokens = text.rsplit(None, 1)
    if len(tokens) == 2 and (tokens[1] in {"UTC", "GMT"} or _IANA_TOKEN.fullmatch(tokens[1])):
        if zone_name is None:
            zone_name = tokens[1]
        text = tokens[0]
    match = _DATETIME.fullmatch(text.strip())
    if not match:
        raise ValueError(f"invalid date or datetime {text!r}")
    year, month, day, hour, minute, second, fraction, offset = match.groups()
    microsecond = int(fraction[:6].ljust(6, "0")) if fraction else 0
    extra = (Fraction(int(fraction[6:]), 10 ** (6 + len(fraction[6:])))
             if fraction and len(fraction) > 6 else Fraction(0))
    base = _calendar_date(year, month, day, text)
    try:
        naive = _dt.datetime(base.year, base.month, base.day, int(hour), int(minute),
                             int(second or 0), microsecond)
    except ValueError:
        raise ValueError(f"impossible date or time {text!r}") from None
    tz = None
    if offset:
        if offset == "Z":
            tz = _dt.timezone.utc
        else:
            digits = offset.replace(":", "")
            sign = 1 if digits[0] == "+" else -1
            hours, minutes = int(digits[1:3]), int(digits[3:5])
            if hours > 23 or minutes > 59:
                raise ValueError(f"invalid UTC offset in {text!r}")
            tz = _dt.timezone(sign * _dt.timedelta(hours=hours, minutes=minutes))
    if zone_name is not None:
        try:
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            zone = ZoneInfo(zone_name)
        except (ValueError, ZoneInfoNotFoundError, KeyError):
            raise ValueError(f"unknown time zone {zone_name!r}") from None
        if tz is not None:
            aware = naive.replace(tzinfo=tz)
        else:
            first = naive.replace(tzinfo=zone, fold=0)
            second = naive.replace(tzinfo=zone, fold=1)
            if first.utcoffset() != second.utcoffset():
                raise ValueError(
                    f"ambiguous local time {text!r} in {zone_name}; add an explicit UTC offset")
            roundtrip = first.astimezone(_dt.timezone.utc).astimezone(zone)
            if roundtrip.replace(tzinfo=None) != naive:
                raise ValueError(
                    f"nonexistent local time {text!r} in {zone_name}; add an explicit UTC offset")
            aware = first
        # An IANA zone and an offset must describe the same instant.
        if tz is not None and aware.astimezone(zone).replace(tzinfo=None) != naive:
            raise ValueError(f"time zone {zone_name!r} disagrees with the offset in {text!r}")
        return aware, extra
    if tz is None:
        raise ValueError(f"datetime {text!r} requires an explicit UTC offset or IANA zone")
    return naive.replace(tzinfo=tz), extra


def _parse_instant(text):
    """Parse one endpoint: a real ISO date, or a zoned datetime."""
    return _parse_instant_parts(text)[0]


def parse_declared_date(value, *, roles, unset=None):
    """Validate one authored `date` value and return its DeclaredDate."""
    raw = value.strip()
    if unset is not None and raw == unset:
        return DeclaredDate(raw, tuple(roles), unset=True)
    return DeclaredDate(raw, tuple(roles), start=_parse_instant(raw))


def parse_declared_date_range(value, *, unset=None):
    """Validate one authored `date-range` value (`start..end`).

    Endpoints must be of the same kind (both dates or both datetimes) and
    the range must not run backwards. A range provides starts and ends.
    """
    raw = value.strip()
    if unset is not None and raw == unset:
        return DeclaredDate(raw, ("starts", "ends"), unset=True, is_range=True)
    parts = raw.split("..")
    if len(parts) != 2 or not all(part.strip() for part in parts):
        raise ValueError(f"invalid date range {value!r}; expected '<start>..<end>'")
    start, start_extra = _parse_instant_parts(parts[0])
    end, end_extra = _parse_instant_parts(parts[1])
    if type(start) is not type(end):
        raise ValueError(f"date range {value!r} mixes date and datetime endpoints")
    if (end, end_extra) < (start, start_extra):
        raise ValueError(f"date range {value!r} ends before it starts")
    return DeclaredDate(raw, ("starts", "ends"), start=start, end=end, is_range=True)
