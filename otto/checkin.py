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
from datetime import datetime, timezone
from typing import Any

__all__ = [
    "CARRY_OVER_STATES", "CHECK_IN", "CHECK_IN_FIELDS", "DEEP_FIELDS", "FLOW",
    "FLOW_DECISIONS", "carry_over", "lint_flow_lines", "is_unchanged",
    "parse_checkin", "parse_flow", "render_checkin", "render_dive_brief",
    "render_flow",
]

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


#: The unchanged-pulse comparison: the fields a silent pulse shares with the last
#: one on the board. ``ack`` is deliberately *not* among them -- a pulse that
#: handled no ask is silent, and one that handled an ask has changed.
_UNCHANGED_KEYS = ("state", "slot", "blocked")


def is_unchanged(previous: dict | None, current: dict) -> bool:
    """Whether ``current`` adds nothing to ``previous`` -- so a pulse stays silent.

    A missing ``previous`` (no prior line on the board, or an unreadable read)
    is **changed**: silence is never inferred from an absent record, so a first
    pulse always posts. ``did`` must be zero and ``ack`` empty for a pulse to be
    unchanged; a real count or a handled ask is a delta. ``state``, ``slot`` and
    ``blocked`` must match the previous line exactly. The comparison is over
    counts and declared words only, so swapping one blocker for another of the
    same count reads as unchanged -- a genuinely *new* blocker must go out as
    its own ``BLOCKED`` message (the pulse is not the vehicle for it).
    """
    if not previous:
        return False
    if int(current.get("did") or 0) != 0:
        return False
    if current.get("ack"):
        return False
    return all(previous.get(key) == current.get(key) for key in _UNCHANGED_KEYS)


#: The four carry-over states a Lead's ``LAST`` block settles each tracked item
#: into -- the mechanical vocabulary behind ``LAST / WRONG / NOW / RIGHT``.
CARRY_OVER_STATES = ("VERIFIED_MOVING", "PENDING", "RE_STALLED", "DROPPED")

#: The label that opens an item line inside a check-in body. Item lines are
#: ``LAST:``/``NOW:``/``RIGHT:`` rows; each names one item by its stable id.
_ITEM_LINE = re.compile(
    r"^(LAST|WRONG|NOW|RIGHT):\s*(?P<body>.*)$", re.I | re.M)
#: A stable item id: ``repo#N`` or a bare ``#N`` -- the id a board comment
#: carries, so two readers of the same item agree on its key.
_ITEM_ID = re.compile(r"(?:[\w.-]+/[\w.-]+)?#\d+")
#: The ``expect`` instant an item promises its next movement by (UTC, minute or
#: second precision), read off the ``NOW:`` line that first declared it.
_EXPECT = re.compile(r"expect[=:]?\s*(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?Z)")
#: A receipt proves movement: a merge/commit/card-close reference -- a 7+ hex
#: commit, a merged-PR phrase, or an explicit close word. A bare comment id or a
#: nudge word is *not* a receipt.
_RECEIPT = re.compile(
    r"(?:\b[0-9a-f]{7,40}\b|\bmerged?\b|\bmerge\b|\bcommit\b|\bclosed\b|\bclose[sd]?\b"
    r"|\blanded\b|\bsha\b)", re.I)
#: Words that a comment or nudge carries without proving movement. A line that
#: offers only these (or a bare comment id) is rejected as ``VERIFIED_MOVING``.
_NUDGE_ONLY = re.compile(r"\b(?:commented|nudged?|pinged?|bumped?|asked|posted)\b", re.I)
#: An explicit stall marker inside a ``LAST:`` line.
_RE_STALLED_WORD = re.compile(r"\bRE_?STALLED\b", re.I)
#: An explicit pending marker, or a move word, inside a ``LAST:`` line.
_PENDING_WORD = re.compile(r"\bPENDING\b", re.I)
_MOVED_WORD = re.compile(r"\b(?:VERIFIED_MOVING|MOVED)\b", re.I)


def _item_ids(text: str) -> list[str]:
    """Every distinct ``repo#N``/``#N`` item id in ``text``, in first-seen order."""
    seen: list[str] = []
    for match in _ITEM_ID.finditer(text or ""):
        if match.group(0) not in seen:
            seen.append(match.group(0))
    return seen


def _expected_at(text: str) -> str | None:
    """The ``expect <UTC>`` instant named on an item line, or ``None``."""
    match = _EXPECT.search(text or "")
    return match.group(1) if match else None


def _receipt_is_movement(line: str) -> bool:
    """Whether an item line carries a real movement receipt -- not a nudge.

    A merge, commit, card close or landed SHA counts. A comment id, or a line
    that only says ``commented``/``nudged``/``pinged``, does **not**: a nudge is
    not movement, and a receipt the reviewer cannot distinguish from a nudge is
    refused rather than credited.
    """
    if _NUDGE_ONLY.search(line) and not re.search(
            r"\b(?:merged?|commit|closed|close[sd]?|landed|sha)\b", line, re.I):
        # A pure nudge/comment line -- no movement word beside it.
        if not re.search(r"\b[0-9a-f]{7,40}\b", line):
            return False
    return bool(_RECEIPT.search(line))


def _aware(stamp: str | None) -> datetime | None:
    """``stamp`` as an aware UTC :class:`datetime`, or ``None`` if unreadable."""
    if not stamp:
        return None
    text = str(stamp).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%MZ"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def carry_over(prev_body: Any, cur_body: Any, *, now: str | datetime | None = None) -> dict:
    """Mechanically settle each prior check-in item into one of four states.

    The board is the only store -- there is no second database. This is a **pure
    function**: it reads the prior check-in body and the current one and returns
    the settlement, so two readers of the same two comments agree exactly.

    It tracks every item named in the prior body's ``NOW`` block, plus anything
    that block marked ``PENDING`` or ``RE_STALLED``. Each is then classified in
    ``cur_body``:

    * ``VERIFIED_MOVING`` -- ``cur`` names it with a real receipt (a merge,
      commit, card close or landed SHA). A comment or a nudge alone is **not**
      movement, and a line whose receipt is indistinguishable from a nudge is
      refused rather than credited.
    * ``PENDING`` -- ``cur`` marks it pending and its ``expect`` instant has not
      passed. Once ``expect`` is at or before ``now`` a ``PENDING`` item is
      **automatically promoted to ``RE_STALLED``** -- a promise kept past its
      deadline is a stall.
    * ``RE_STALLED`` -- ``cur`` marks it stalled, or a ``PENDING`` item's
      ``expect`` has elapsed.
    * ``DROPPED`` -- the item is missing from ``cur`` entirely (no mis-move is
      imputed: a missing prior history yields an empty result, never misconduct).

    Returns ``{"verified_moving", "pending", "re_stalled", "dropped"}`` -- each a
    list of item ids -- plus ``"items"``, the per-item state map, and
    ``"known"``: ``False`` when no prior item could be read, so a caller reports
    *unknown* rather than inventing movement or a drop.
    """
    previous = str(prev_body or "")
    current = str(cur_body or "")
    when = _aware(now) if isinstance(now, str) else (
        now if isinstance(now, datetime) else None)
    if when is not None and when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)

    # Prior items: whatever the prior ``NOW`` tracked, plus the state the prior
    # body left them in. ``WRONG``/``RIGHT``/``LAST`` are read too, so an item
    # that only appears under one of those is still carried.
    tracked: dict[str, dict] = {}
    for match in _ITEM_LINE.finditer(previous):
        label = match.group(1).upper()
        body = match.group("body")
        for item in _item_ids(body):
            record = tracked.setdefault(item, {"expect": None, "state": None})
            expected = _expected_at(body)
            if expected and not record["expect"]:
                record["expect"] = expected
            if label == "NOW":
                # A new NOW item is pending by default until ``cur`` moves it.
                record["state"] = record["state"] or "PENDING"
            elif _RE_STALLED_WORD.search(body):
                record["state"] = "RE_STALLED"
            elif _PENDING_WORD.search(body) and not record["state"]:
                record["state"] = "PENDING"

    result: dict[str, Any] = {
        "verified_moving": [], "pending": [], "re_stalled": [], "dropped": [],
        "items": {}, "known": bool(tracked),
    }
    if not tracked:
        return result

    # Current body: what each item is now, read line-by-line so an item's own
    # receipt is judged against the line that names it (never another item's).
    cur_seen: set[str] = set()
    for match in _ITEM_LINE.finditer(current):
        line = match.group(0)
        for item in _item_ids(line):
            cur_seen.add(item)
            if item not in tracked:
                continue
            if _RE_STALLED_WORD.search(line):
                result["items"][item] = "RE_STALLED"
            elif _PENDING_WORD.search(line) and not _MOVED_WORD.search(line):
                result["items"][item] = "PENDING"
            elif _receipt_is_movement(line):
                result["items"][item] = "VERIFIED_MOVING"
            elif _MOVED_WORD.search(line) or _NUDGE_ONLY.search(line):
                # Claims movement (or offers only a nudge) with no receipt --
                # refused, not credited, and read as still stalled.
                result["items"][item] = "RE_STALLED"
            else:
                result["items"][item] = "PENDING"

    for item, record in tracked.items():
        state = result["items"].get(item)
        if state is None:
            result["items"][item] = "DROPPED"
        elif state == "PENDING":
            expected = _aware(record["expect"])
            # A promise kept past its deadline is a stall -- promote on the clock.
            if expected is not None and when is not None and expected <= when:
                result["items"][item] = "RE_STALLED"

    for item, state in result["items"].items():
        result[state.lower()].append(item)
    return result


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


def render_flow(*, decision: str, evidence: str, ask: str, reply_by: str) -> str:
    """The one ``FLOW:`` line, rendered from its fields (never hand-typed).

    ``decision`` is ``FEED`` or ``DRAIN``; ``evidence`` and ``ask`` are nonempty
    prose; ``reply_by`` is a UTC instant ``YYYY-MM-DDTHH:MMZ``. The result
    round-trips through :func:`parse_flow`.
    """
    word = str(decision).strip().upper()
    if word not in FLOW_DECISIONS:
        raise ValueError(f"FLOW decision {decision!r} is not one of {', '.join(FLOW_DECISIONS)}")
    line = (f"FLOW: {word} | evidence={str(evidence).strip()} | "
            f"ask={str(ask).strip()} | reply-by={str(reply_by).strip()}")
    if parse_flow(line) is None:
        raise ValueError(
            "FLOW evidence/ask must be nonempty and reply-by a real UTC instant "
            "YYYY-MM-DDTHH:MMZ")
    return line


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


def lint_flow_lines(body: str) -> list[str]:
    """Every ``FLOW:`` line in ``body`` that is malformed, each with its reason.

    A body is an *authored* ``REQUEST`` when a caller runs this over it; the
    lint never fires from inside the generic board writer, so typed dispatch
    payloads that merely mention ``FLOW`` are never rewritten or refused. A
    well-formed line parses; a line beginning ``FLOW:`` that does not is
    reported with its line number and why, so the author fixes it before posting.
    """
    problems: list[str] = []
    for number, raw in enumerate((body or "").splitlines(), 1):
        if not raw.startswith("FLOW:"):
            continue
        if parse_flow(raw) is None:
            problems.append(
                f"line {number}: FLOW must be 'FLOW: FEED|DRAIN | evidence=<...> | "
                f"ask=<...> | reply-by=<UTC instant>'")
    return problems


#: The five fields a ``DEEP`` record carries, in fixed order (never reordered by
#: a caller: two spellings is how the fleet drifted).
DEEP_FIELDS = ("window", "pattern", "evidence", "change made", "escalation")
#: The most lines one ``DEEP`` record may run to.
DEEP_MAX_LINES = 10


def render_dive_brief(*, pass_no: int, scope: str, boards, window: str,
                      log: str | None = None) -> str:
    """One Deep Dive brief, rendered for its pass -- blind Pass 1, history Pass 2.

    **Pass 1 is blind**: it is given only its scope and operational boards, and
    it raises ``ValueError`` if a ``log`` address is passed at all, so the
    Deep Dive log can never be handed to the pass that must not read it. **Pass
    2** re-reads the provisional facts against history and *links* the log
    (``log`` is then required). No state file, no digest and no ``provisional:``
    field is part of this contract: a digest proves neither independent reasoning
    nor pass ordering, so the provisional notes stay in the workflow guidance.
    """
    number = int(pass_no)
    if number not in (1, 2):
        raise ValueError(f"dive pass_no {pass_no!r} is not 1 or 2")
    board_list = [str(board).strip() for board in boards if str(board).strip()]
    if number == 1:
        if log:
            raise ValueError(
                "Pass 1 is blind and must not be given the Deep Dive log address "
                f"({log!r}); the log is a Pass 2 only link")
        lines = [
            "Deep Dive brief (Pass 1 — blind raw facts)",
            f"scope: {str(scope).strip()}",
            f"window: {str(window).strip()}",
            "boards:",
            *(f"- {board}" for board in board_list),
            "",
            "Collect the raw facts from the scope and these operational boards alone.",
            "Do not open any prior DEEP record or decision line in this pass; the",
            "Deep Dive log is a Pass 2 only link and Pass 1 skips any older dive",
            "comments still sitting on these boards.",
        ]
    else:
        if not log:
            raise ValueError("Pass 2 needs the Deep Dive log address to overlay history")
        lines = [
            "Deep Dive brief (Pass 2 — history overlay)",
            f"scope: {str(scope).strip()}",
            f"window: {str(window).strip()}",
            f"deep dive log: {str(log).strip()}",
            "boards:",
            *(f"- {board}" for board in board_list),
            "",
            "Test the provisional facts saved in Pass 1 against the prior DEEP records",
            "and decision lines above, then verify one random claim against the raw",
            "Git/GitHub record before writing the one DEEP record.",
        ]
    return "\n".join(lines)
