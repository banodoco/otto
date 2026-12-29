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
``@`` marker: :mod:`otto.packs.boards.correspondence` reserves ``@line``/``@interrupt`` for
values the *system* writes, and this line is written by the sender, while an
``@word`` in a GitHub comment can notify a real user of that name.

The grammar and the render/parse pair are byte-for-byte the ones already live in
``personal-relay`` (``otto_tools/aws_tick.py``'s :data:`CHECK_IN`,
``render_check_in`` and ``parse_check_in``), so a line the relay writes parses
here and a line Otto writes parses there -- one spelling, tested against the
same examples on both sides. Otto owns the language; the relay runs the clocks.

Two things ride **below** that line without changing it (BC-3). Structured
evidence is written as optional ``did-ref:``/``gate:``/``ask:`` lines, so the
first line stays byte-compatible and numeric and a legacy line with nothing
under it parses unchanged, its coverage reading **incomplete** rather than
inventing what no reader saw. And the pulse comparison is **semantic**: an
unchanged pulse is silent even when only its ``slot`` and its wording moved,
while a new failure, a newly discovered blocker, an acknowledgement, a first
observation or a terminal outcome still posts. :func:`lint_checkin` states the
structural rules an authored body must satisfy -- its callers decide whether a
problem refuses the message or is only warned about.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

__all__ = [
    "CHECK_IN", "CHECK_IN_FIELDS", "DEEP_FIELDS", "EVIDENCE_FIELDS", "EVIDENCE_LINE",
    "FLOW", "FLOW_DECISIONS", "INTERVENTION_DEADLINE_MAX", "INTERVENTION_FIELDS",
    "blocker_identities", "is_unchanged", "lint_checkin", "lint_flow_lines",
    "lint_intervention", "normalize_identity", "parse_checkin", "parse_evidence",
    "parse_flow", "parse_intervention", "parse_pulse", "render_checkin",
    "render_dive_brief", "render_flow",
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


#: The optional evidence lines a check-in carries *below* its machine line. The
#: first line stays byte-compatible and numeric, so nothing migrates.
EVIDENCE_FIELDS = ("did-ref", "gate", "ask")
#: One evidence line: ``<field>: <value>``. The value is read opaquely -- policy
#: over its content is prose, not this grammar -- and a bare line is no evidence.
EVIDENCE_LINE = re.compile(r"^(did-ref|gate|ask):[ \t]*(\S.*?)[ \t]*$", re.M)


def parse_evidence(text: Any) -> dict:
    """The evidence lines below a check-in line, in written order.

    Returns ``{"did-ref": [...], "gate": [...], "ask": [...]}``, each a list of
    values; a field with no line is an empty list. The literal ``none`` (in any
    case) declares **no** evidence: a ``none`` blocker is not an identity
    spelled "none".
    """
    found: dict = {key: [] for key in EVIDENCE_FIELDS}
    for key, value in EVIDENCE_LINE.findall(str(text or "")):
        value = value.strip()
        if value and value.lower() != "none":
            found[key].append(value)
    return found


def normalize_identity(value: Any) -> str:
    """One blocker identity, normalized: NFC, single-spaced and case-folded.

    So the same ``gate:`` re-typed with different spacing or case is the **same**
    blocker and does not defeat an unchanged pulse, while a different gate is a
    delta however it is typed.
    """
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(value))).strip().casefold()


def blocker_identities(text: Any) -> tuple:
    """The normalized blocker identities a check-in's evidence names.

    Each ``gate:`` or ``ask:`` line names one blocking item, in written order;
    ``did-ref:`` evidences work **done** and is never a blocker.
    """
    evidence = parse_evidence(text)
    return tuple(normalize_identity(value) for value in evidence["gate"] + evidence["ask"])


def parse_pulse(text: Any) -> dict | None:
    """A check-in line plus the blocker identities its evidence names.

    Add blocker identities and any explanation lines to the six fields from
    :func:`parse_checkin`. Leave evidence and expiry checks to the Pulse reader.
    """
    pulse = parse_checkin(text)
    if pulse is None:
        return None
    result = {**pulse, "blockers": blocker_identities(text)}
    # Like gate evidence, compare the authored values without a second parser.
    # Preserve case-sensitive receipt paths. Pulse also accepts Markdown code spans.
    explanations = {tuple(part.strip() for part in value.split("|"))
                    for value in re.findall(r"^[ \t]*EXPLAINED:[ \t]*(\S.*)$",
                                            str(text).replace("`", ""), re.I | re.M)}
    if explanations:
        result["explained"] = tuple(sorted(explanations))
    return result


#: The pulse fields a silent pulse shares with the last one on the board.
#: ``slot`` is deliberately **not** among them: consecutive scheduled slots
#: always differ, so comparing it would post a pulse that moved nothing.
_UNCHANGED_KEYS = ("state", "blocked")


def is_unchanged(previous: dict | None, current: dict) -> bool:
    """Whether ``current`` adds nothing to ``previous`` -- so a pulse stays silent.

    A missing ``previous`` (no prior line on the board, or an unreadable read)
    is **changed**: silence is never inferred from an absent record, so a first
    pulse always posts. A pulse is unchanged only when it declares nothing new:
    ``did`` zero, ``ack`` empty, the same ``state`` and ``blocked`` count, the
    same normalized blocker identities, and the same promise to report again
    (``next`` is compared as *promised* vs *finished*, never as a timestamp, for
    the same reason ``slot`` is excluded).

    The comparison reads the declared fields and their evidence only, never the
    prose around them, so an unchanged pulse is silent even when only its
    ``slot`` and its wording changed -- while a new failure, a newly discovered
    blocker, an acknowledgement, a first observation or a terminal outcome still
    posts.
    """
    if not previous:
        return False
    if int(current.get("did") or 0) != 0:
        return False
    if current.get("ack"):
        return False
    if bool(previous.get("next")) != bool(current.get("next")):
        return False
    if any(previous.get(key) != current.get(key) for key in _UNCHANGED_KEYS):
        return False
    # Only new or changed declarations post. Omission does not withdraw a wait.
    if any(entry not in (previous.get("explained") or ()) for entry in current.get("explained") or ()):
        return False
    return tuple(previous.get("blockers") or ()) == tuple(current.get("blockers") or ())


#: Every line that opens a check-in, matched loosely and at column one: a
#: *malformed* claim is seen -- and refused -- rather than silently ignored.
_CHECKIN_OPEN = re.compile(r"^check-in:[ \t]*(.*)$", re.M)
#: One declared count: a nonnegative integer, and nothing else.
_COUNT = re.compile(r"[0-9]+")
#: The declared ``ack`` spelling: ``none``, or comma-separated integer ids.
_ACK = re.compile(r"\d+(?:,\d+)*")


def _checkin_fields(head: str) -> dict:
    """The ``key=value`` fields of one check-in line; the first spelling wins."""
    fields: dict = {}
    for part in head.split("|"):
        key, sep, value = part.strip().partition("=")
        if sep:
            fields.setdefault(key.strip(), value.strip())
    return fields


def _first_body_line(text: str) -> str:
    """The first non-blank line of a body, unmodified (the line anchor is column one)."""
    for line in text.split("\n"):
        if line.strip():
            return line
    return ""


def lint_checkin(text: Any) -> list[str]:
    """Structural problems in an authored check-in body, or an empty list.

    The rules the machine line cannot state for itself: the line is written at
    the **top** of the body, so a body that does not open with one carries no
    check-in to lint and a quoted example below prose is never one; every count
    is a nonnegative integer and ``ack`` is ``none`` or integer comment ids; the
    line is the declared grammar, so its slot can settle; a ``blocked=N`` names N
    ``gate:``/``ask:`` evidence lines below it; and one message claims one slot
    once. Problems are returned, never raised -- the caller decides what they
    mean for its message type (a routine ``STATUS`` refuses, an interrupt warns).
    """
    text = str(text or "")
    if not _first_body_line(text).startswith("check-in:"):
        return []
    opens = _CHECKIN_OPEN.findall(text)
    problems: list[str] = []
    for head in opens:
        fields = _checkin_fields(head)
        for key in ("did", "blocked"):
            value = fields.get(key, "")
            if not _COUNT.fullmatch(value):
                problems.append(
                    f"check-in {key}={value or '<missing>'} is not a nonnegative integer")
        ack = fields.get("ack", "")
        if ack != "none" and not _ACK.fullmatch(ack):
            problems.append(
                f"check-in ack={ack or '<missing>'} is not 'none' or integer comment ids")
    pulse = parse_checkin(text)
    if pulse is None:
        problems.append("the check-in line is not the declared grammar: state, slot, did, "
                        "blocked, ack and next in that order, next a minute-precision "
                        "UTC instant or none")
    else:
        named = len(blocker_identities(text))
        if pulse["blocked"] > named:
            problems.append(
                f"check-in blocked={pulse['blocked']} names {named} gate/ask evidence "
                "line(s); one is required per blocked item")
    claims: dict = {}
    for head in opens:
        slot = _checkin_fields(head).get("slot", "")
        claims[slot] = claims.get(slot, 0) + 1
    for slot in sorted(slot for slot, count in claims.items() if count > 1):
        problems.append(f"check-in slot {slot!r} is claimed twice in one message")
    return problems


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


# --- INTERVENTION: an action launched on a stall, with the proof it expects ---

#: The fields an ``INTERVENTION`` body must carry; ``owner``, ``ref``, ``receipt``,
#: ``request`` and ``origin`` are optional.
INTERVENTION_FIELDS = ("on", "stall", "do", "expect", "deadline")
#: How far ahead of its post a deadline may be set.
INTERVENTION_DEADLINE_MAX = timedelta(hours=12)
#: Scopes and proofs one record may name.
_INTERVENTION_LIST_MAX = 5
_SCOPE = re.compile(r"(?:workspace|release|lane|project):[\w.-]+|task:[\w.-]+/[\w.-]+")
#: The proofs a reader can check independently of whoever posted the record.
_PROOF = re.compile(r"(pr|closed):([\w.-]+/[\w.-]+#[1-9]\d*)|card:([\w.-]+/[\w.-]*\w)")
_DEFERRED_PROOF = re.compile(r"(ci|placed|tag):")


def _tokens_of(value: str) -> list[str]:
    return [token for token in re.split(r"[,\s]+", value.strip()) if token]


def parse_intervention(fields: Mapping[str, str], posted_at: datetime, *,
                       skew: timedelta = timedelta()) -> dict:
    """One ``INTERVENTION`` field block, typed, or ``ValueError`` saying why not.

    ``on`` is one or more scopes; ``expect`` one or more of
    ``pr:<owner/repo#N>`` (that pull request merges),
    ``closed:<owner/repo#N>`` (it is closed without merging, and stays closed) and
    ``card:<project>/<card>`` (that card starts or lands), all of which must
    come true; ``deadline`` an instant with an offset, after ``posted_at`` and
    within :data:`INTERVENTION_DEADLINE_MAX` of it (``skew`` forgives a reader
    whose clock differs from the writer's).
    """
    missing = [name for name in INTERVENTION_FIELDS if not fields.get(name, "").strip()]
    if missing:
        raise ValueError("missing " + ", ".join(f"{name}:" for name in missing))
    scopes = _tokens_of(fields["on"])
    if not 0 < len(scopes) <= _INTERVENTION_LIST_MAX or not all(map(_SCOPE.fullmatch, scopes)):
        raise ValueError(f"on: {fields['on']!r} must name up to {_INTERVENTION_LIST_MAX} scopes "
                         "(lane:x, project:y, task:y/Z)")
    proofs = []
    for token in _tokens_of(fields["expect"]):
        match = _PROOF.fullmatch(token)
        if match is None:
            if _DEFERRED_PROOF.match(token):
                raise ValueError(f"expect: {token!r}: ci:, placed: and tag: proofs are not "
                                 "verified yet; use pr:, closed: or card:")
            raise ValueError(f"expect: {token!r} is not pr:<owner/repo#N>, "
                             "closed:<owner/repo#N> or card:<project>/<card>")
        proofs.append((match[1], match[2]) if match[1] else ("card", match[3]))
    if not 0 < len(proofs) <= _INTERVENTION_LIST_MAX:
        raise ValueError(f"expect: must name 1 to {_INTERVENTION_LIST_MAX} proofs")
    text = fields["deadline"].strip()
    try:
        deadline = datetime.fromisoformat(text)
    except ValueError:
        deadline = None
    if deadline is None or deadline.tzinfo is None:
        raise ValueError(f"deadline: {text!r} is not an instant with an offset "
                         "(YYYY-MM-DDTHH:MMZ)")
    deadline = deadline.astimezone(timezone.utc)
    if deadline <= posted_at - skew:
        raise ValueError(f"deadline: {text} is not after the post")
    if deadline - posted_at > INTERVENTION_DEADLINE_MAX + skew:
        hours = int(INTERVENTION_DEADLINE_MAX.total_seconds() // 3600)
        raise ValueError(f"deadline: {text} is more than {hours}h ahead")
    optional = {name: fields.get(name, "").strip().strip("`<>")
                for name in ("owner", "ref", "receipt", "request", "origin")}
    return {"on": tuple(dict.fromkeys(scopes)), "stall": fields["stall"].strip(),
            "do": fields["do"].strip(), "proofs": tuple(dict.fromkeys(proofs)),
            "deadline": deadline, **optional}


def lint_intervention(fields: Mapping[str, str], *, now: datetime,
                      prior: Sequence[Mapping] = ()) -> tuple[list[str], list[str]]:
    """``(problems, warnings)`` for an ``INTERVENTION`` about to be posted at ``now``.

    ``prior`` holds the parsed records already on the board for the same run and
    ``origin``, oldest first. Once one has passed its deadline, a repeat must
    change ``do:`` or ``owner:``; the third attempt is warned about. Attempts are
    counted from those records, never from anything the author declares.
    """
    try:
        record = parse_intervention(fields, now)
    except ValueError as exc:
        return [str(exc)], []
    problems, warnings = [], []
    if prior:
        last = prior[-1]
        same = all(normalize_identity(record[key]) == normalize_identity(last[key])
                   for key in ("do", "owner"))
        if same and last["deadline"] < now:
            problems.append("the last attempt missed its deadline: change do: or owner: "
                            "instead of repeating it")
    if len(prior) >= 2:
        warnings.append(f"attempt {len(prior) + 1} on this stall: consider escalating it")
    return problems, warnings
