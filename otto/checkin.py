"""The one ``check-in:`` line every role writes (reliability architecture §6.2).

Before this module each role reported its liveness in its own dialect: the
worker's free-form milestones, the manager's line-bounded digest, the
orchestrator's four relay questions, the Lead's differently-shaped digest and
the Chairman's ``PASSIVE-FLAG`` line. No parser validated any of them, so
nothing could tell a role that was alive-and-quiet from one that was simply
gone. This is the single machine-readable line that closes a scheduled slot
(``slot:<owner>@<time>``) and carries cadence, counts and the next promise:

    check-in: ok | slot=timeline-fit@2026-12-22T18:10Z | did=3 | blocked=1 | ack=7889332493,7889332501 | next=2026-12-22T19:10Z

It goes at the **top of the message body** and is a plain field, never an
``@`` marker: :mod:`otto.correspondence` reserves ``@line``/``@interrupt`` for
values the *system* writes, and this line is written by the sender, while an
``@word`` in a GitHub comment can notify a real user of that name.

The grammar and the render/parse pair are byte-for-byte the ones already live in
``personal-relay`` (``otto_tools/aws_tick.py``'s :data:`CHECK_IN`,
``render_check_in`` and ``parse_check_in``), so a line the relay writes parses
here and a line Otto writes parses there -- one spelling, tested against the
same examples on both sides. Otto owns the language; the relay runs the clocks.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

__all__ = ["CHECK_IN", "CHECK_IN_FIELDS", "parse_checkin", "render_checkin"]

#: The one line, anchored to a whole line (``re.M``) so it is read off the top
#: of a message body and never matched inside prose. ``state`` is one of the
#: four declared words; ``slot`` is the obligation key it answers; ``did`` and
#: ``blocked`` are counts (zero is a valid answer); ``ack`` is every ask it
#: handled, or ``none``; ``next`` is when it will next report (``none`` once
#: finished). Field order is fixed -- two spellings is how the fleet drifted.
CHECK_IN = re.compile(
    r"^check-in: (ok|idle|blocked|failed) \| slot=(\S+) \| did=(\d+) \| blocked=(\d+)"
    r" \| ack=(none|\d+(?:,\d+)*) \| next=(none|\d{4}-\d\d-\d\dT\d\d:\d\dZ)$", re.M)
#: The field order and spelling a rendered line uses.
CHECK_IN_FIELDS = ("state", "slot", "did", "blocked", "ack", "next")


def parse_checkin(text: Any) -> dict | None:
    """The first ``check-in:`` line in ``text``, parsed -- ``None`` when absent.

    Returns ``{"state", "slot", "did", "blocked", "ack", "next"}`` with ``ack`` a
    list of ints (empty for ``none``) and ``next`` an ISO-8601 string or ``None``.
    Reads the top of a message body, which is where the line is written; the
    prose a role writes below it is untouched.
    """
    match = CHECK_IN.search(str(text or ""))
    if not match:
        return None
    state, slot, did, blocked, ack, next_at = match.groups()
    return {
        "state": state,
        "slot": slot,
        "did": int(did),
        "blocked": int(blocked),
        "ack": [] if ack == "none" else [int(item) for item in ack.split(",")],
        "next": None if next_at == "none" else next_at,
    }


def render_checkin(*, state: str, slot: str, did: int = 0, blocked: int = 0,
                   ack: Sequence[int] | str = "none", next_at: str | None = None) -> str:
    """The one ``check-in:`` line, rendered from its fields (never hand-typed).

    ``ack`` accepts a sequence of ask comment ids, or the literal ``"none"``.
    ``next_at`` is the ISO-8601 promise (``YYYY-MM-DDTHH:MMZ``) or ``None`` to
    write ``next=none``. The result round-trips through :func:`parse_checkin`.
    """
    ack_text = "none" if ack in (None, "none", (), []) else (
        ack if isinstance(ack, str) else ",".join(str(int(item)) for item in ack))
    return (f"check-in: {str(state).strip().lower()} | slot={slot} | did={int(did)} | "
            f"blocked={int(blocked)} | ack={ack_text} | next={next_at or 'none'}")
