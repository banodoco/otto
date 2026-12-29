"""The ``FLOW:`` line's grammar: the two decisions and the parser every pack reads.

P3-F1c lifted the FEED/DRAIN vocabulary out of the ``boards`` pack into ``core``.
It is a pure ``re`` + ``datetime`` grammar that the ``boards`` pack (its
``FLOW:`` lint) *and* the ``delivery`` pack (``work_supply``'s ``flow_decision``)
both read, so philosophy §2 gives it one home in ``core`` -- the leaf primitive
more than one pack needs.  Nothing here imports the wider ``otto`` package, so
every stratum can reach it.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone


#: The two flow decisions a Chairman prompt carries: feed a lane or drain it.
FLOW_DECISIONS = ("FEED", "DRAIN")
#: The ``FLOW:`` line, anchored to a whole line (``re.M``). It is one physical
#: line: ``FEED|DRAIN``, then ``evidence=``, ``ask=`` and a ``reply-by=`` naming
#: a UTC instant. ``evidence`` and ``ask`` are captured opaquely -- policy over
#: their content is prose, not this grammar.
FLOW = re.compile(
    r"^FLOW: (FEED|DRAIN) \| evidence=(.+?) \| ask=(.+?) \| "
    r"reply-by=(\d{4}-\d\d-\d\dT\d\d:\d\dZ)$", re.M)
#: The fields :func:`parse_flow` returns, in order.
FLOW_FIELDS = ("decision", "evidence", "ask", "reply_by")
#: The ``reply-by`` instant's shape, checked as a whole line so a whitespace-only
#: or impossible timestamp is refused rather than captured opaquely.
_REPLY_BY = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\dZ$")


def _valid_reply_by(value: str) -> bool:
    """Whether ``value`` is a real UTC instant ``YYYY-MM-DDTHH:MMZ``.

    The shape alone is not enough: ``2026-13-99T00:00Z`` matches the pattern
    ``\\d{4}-\\d\\d-\\d\\dT\\d\\d:\\d\\dZ`` but names no instant, so the field is
    re-derived through :class:`datetime` and a calendar-invalid month or day is
    refused. ``HH`` 24 and ``MM`` 60 are rejected too (``datetime`` would roll
    them over), so an impossible timestamp never parses as a UTC instant.
    """
    if not _REPLY_BY.match(value or ""):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return True


def parse_flow(line: str) -> dict | None:
    """The first ``FLOW:`` line in ``line``, parsed -- ``None`` when absent.

    Returns ``{"decision", "evidence", "ask", "reply_by"}``. A malformed line
    (unknown decision, a whitespace-only ``evidence``/``ask``, or a ``reply-by``
    that is not a real UTC instant ``YYYY-MM-DDTHH:MMZ``) returns ``None``, so a
    caller can refuse it rather than read a half-parsed prompt.
    """
    match = FLOW.search(str(line or ""))
    if not match:
        return None
    decision, evidence, ask, reply_by = match.groups()
    if not evidence.strip() or not ask.strip():
        return None
    if not _valid_reply_by(reply_by):
        return None
    return {"decision": decision, "evidence": evidence.strip(),
            "ask": ask.strip(), "reply_by": reply_by}
