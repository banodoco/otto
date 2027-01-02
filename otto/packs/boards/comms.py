"""CL-2 -- the comms verb's send-side read, honest receipts and the one
persisted ``@line``/``@interrupt`` witness.

The declared line policy is ``otto.packs.boards.correspondence`` (CL-1): a role's
``[[role.<abstract>.lines]]`` resolved over ``[bindings.<assignment>]``. This
module is the *sender's* half of that policy, and it is deliberately small and
pure -- no store, no network, no timer -- so the send path and the wake path
read **one** decision and cannot disagree:

* ``line_interrupt`` derives the single ``(line, kind)`` interrupt decision.
  There is no ``--interrupt`` and no ``--queue`` flag: a sender cannot choose
  urgency, only the line and the kind can.
* ``render_witness`` writes that decision into the posted comment's own field
  block beside the existing ``@body-fields`` marker (``@line: <name>``,
  ``@interrupt: interrupt|queue``); ``parse_witness`` reads it back and fails
  **closed** -- absent, unknown or malformed reads as ``queue`` -- so the wake
  path consumes the persisted field and never the board type, and two lines to
  one recipient that disagree on urgency cannot falsely wake.
* ``validate_escalation`` is the escalation friction: an ``escalation`` line
  needs the structured body (``blocked``, ``tried``, ``consequence``) and a
  line bound to the owner needs one decision, its options, a recommendation and
  the default if unanswered, with **every** missing field reported at once.
* ``reply_deadline`` computes the ``reply due by`` instant from the ask's
  authoritative posted timestamp and the line's ``reply_within`` window.
* ``render_receipt`` prints the **observed** outcome -- never a bare ``Sent``
  and never a wake the post cannot prove.

Part 2 (the board reader that builds the ``--for-ask`` index and the wake-path
call site) is tracked in the card; this module exports the seams it consumes.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .boards import parse_message
from .checkin import (DEEP_FIELDS, DEEP_MAX_LINES, INTERVENTION_DEADLINE_MAX, is_unchanged,
                      lint_checkin, lint_flow_lines, lint_intervention, normalize_identity,
                      parse_checkin, parse_evidence, parse_intervention, parse_pulse, render_checkin,
                      render_dive_brief as render_dive_brief)
from .correspondence import CorrespondenceError as CorrespondenceError
from .correspondence import resolve_declared_line

#: The two persisted interrupt decisions. The sender never sets this directly;
#: ``line_interrupt`` derives it from the line's declaration and the kind.
INTERRUPT = "interrupt"
QUEUE = "queue"
DECISIONS = (INTERRUPT, QUEUE)
#: The persisted field markers the send path writes and the wake path reads.
LINE_FIELD = "@line"
INTERRUPT_FIELD = "@interrupt"
_MARKER = re.compile(r"^@(line|interrupt)\s*:\s*(.*)$")

#: The structured body an ``escalation`` line requires: what is blocked, what
#: was tried and the consequence of waiting.
ESCALATION_FIELDS = ("blocked", "tried", "consequence")

#: The board message types that **resolve** a ``REQUEST``: each records a
#: decision or a disposition the asker waited for. This is deliberately a
#: subset of :data:`otto.packs.boards.boards.INTERRUPT_TYPES` and never includes ``ACK``,
#: ``NOTE`` or ``STATUS`` -- those may carry a ``reply_to`` but they only
#: acknowledge receipt or report progress, so they must never mark an ask
#: answered nor disable :func:`check_silence_escalation`. Uppercase: the board
#: vocabulary (``otto.packs.boards.boards.DEFAULT_BOARD_TYPES``) is uppercase, so the match
#: is exact and a lowercase ``status`` is not silently admitted.
RESOLUTION_MESSAGE_TYPES = ("ANSWER", "DECISION", "RULING", "NACK")
#: The role a line addresses when it asks the owner for a decision.
OWNER_ROLE = "owner"
#: The four fields a line bound to the owner requires.
OWNER_FIELDS = ("decision", "options", "recommendation", "default")

_DURATION = re.compile(r"^([1-9]\d*)([smhd])$")
_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


class CommsError(ValueError):
    """A send is refused before any post, naming the missing or wrong value."""


def line_interrupt(line, kind: str) -> str:
    """The one ``(line, kind)`` interrupt decision: ``interrupt`` or ``queue``.

    ``line`` carries the declared ``interrupt_kinds`` (a ``CommsLine`` or a
    ``LineResolution``, both expose ``interrupt_kinds``). A kind the line does
    not list -- including ``REQUEST`` on a line that excludes it, and every
    ``STATUS`` -- is ``queue``: the promotion gate alone is not that
    enforcement, and no sender flag can override it.
    """
    return INTERRUPT if kind in tuple(getattr(line, "interrupt_kinds", ())) else QUEUE


def render_witness(line_name: str, decision: str) -> str:
    """The two persisted marker lines, exactly as the reader parses them."""
    if decision not in DECISIONS:
        raise CommsError(f"interrupt decision {decision!r} is not one of {', '.join(DECISIONS)}")
    return f"{LINE_FIELD}: {line_name}\n{INTERRUPT_FIELD}: {decision}"


def _split_header_block(body: str) -> tuple[list[str], list[str]]:
    """The leading ``name: value`` block and the remainder, split at the first
    blank line exactly as :func:`parse_field_block` and the board form reader do."""
    lines = (body or "").split("\n")
    for index, line in enumerate(lines):
        if not line.strip():
            return lines[:index], lines[index:]
    return lines, []


def strip_sender_markers(body: str) -> str:
    """Drop sender-supplied ``@line``/``@interrupt`` markers from the leading
    field block, keeping every other line and all prose after the blank line.

    The send path owns the persisted witness: ``@line``/``@interrupt`` are
    reserved markers, so a body that carries its own is stripped before the
    authoritative witness is prepended. A sender therefore cannot set urgency
    (``@interrupt: interrupt``) or retarget the line, and prose that merely
    quotes a marker after the blank line is left verbatim and never parsed."""
    header, rest = _split_header_block(body)
    kept = [line for line in header if not _MARKER.match(line.strip())]
    return "\n".join(kept + rest)


def parse_witness(text: str) -> tuple[str | None, str]:
    """Read ``(@line, @interrupt)`` from the **leading header block**, failing closed.

    Only the leading field block (up to the first blank line) is read, and only
    the **first** well-formed ``@line``/``@interrupt`` marker decides: the send
    path prepends the authoritative witness, so a later sender-supplied marker
    (in the header block or after the blank line) can never shadow it. An absent,
    unknown or malformed decision reads as ``queue`` (the safe default: a post is
    always delivered, a queued one never wakes); a body with no witness yields
    ``(None, queue)``."""
    header, _rest = _split_header_block(text)
    line_name, decision = None, QUEUE
    line_seen = interrupt_seen = False
    for raw in header:
        match = _MARKER.match(raw.strip())
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if key == "line":
            if not line_seen:
                line_seen = True
                line_name = value or None
        elif not interrupt_seen:
            interrupt_seen = True
            decision = value if value in DECISIONS else QUEUE
    return line_name, decision


def effective_wake(persisted_decision: str) -> bool:
    """Whether a delivered post may wake its recipient, from the persisted field
    alone. The wake path reads this and never the board type, so it fails
    closed: anything but ``interrupt`` is ``queue``."""
    return persisted_decision == INTERRUPT


#: The opening line of a check-in preface: the terminal machine line, at column one.
_CHECK_IN_PREFACE = re.compile(r"^check-in:[ \t]")
#: The fields that make a paragraph the message envelope rather than a preface,
#: read by ``otto.pulse_events`` on the same rule to find the body after it.
_ENVELOPE_FIELDS = frozenset({"from", "to", "type"})


def _field_block(lines: Iterable[str]) -> dict[str, str]:
    """The leading ``name: value`` block of ``lines``, ending at the first blank line.

    An ``@``-prefixed line is a reserved marker (the witness, or the declared
    ``@body-fields`` form) and only the first occurrence of a name is kept, on the
    same rule as ``otto.packs.boards.boards.validate_body_form``."""
    fields: dict[str, str] = {}
    for line in lines:
        if not line.strip():
            break
        name, sep, value = line.partition(":")
        name = name.strip()
        if not sep or name.startswith("@"):
            continue
        fields.setdefault(name, value.strip())
    return fields


def checkin_preface_end(body: str) -> int:
    """How many lines of ``body`` a leading ``check-in:`` preface runs to; ``0`` without one.

    A posted body may open with the terminal check-in line -- with the
    ``subagents:`` count and its ``- role=...`` bullets beside it -- as a
    paragraph of its own, ahead of the message envelope (RM#22). That paragraph
    is a check-in, not a message header, so the envelope readers start after it
    while :func:`otto.packs.boards.checkin.parse_checkin` still reads the line
    itself. Prose is never a preface: the first line must be a ``check-in:``
    line at column one, and the paragraph must be closed by the blank line that
    opens the envelope.

    A post may also carry that line and its envelope in **one** paragraph, with
    no blank line between them -- the shape a terminal check-in is posted in. The
    opening paragraph then *is* the envelope, so ``0`` is returned and the block
    is read from the top, exactly as an unprefaced post's is. A run of blank
    lines closes the preface and opens the envelope at once, and ``0`` is
    likewise returned when the remainder is blank: there, as on an unprefaced
    post, the opening paragraph is the block and nothing follows it."""
    lines = (body or "").splitlines()
    if not lines or not _CHECK_IN_PREFACE.match(lines[0]):
        return 0
    end = next((index for index, line in enumerate(lines[1:], 1) if not line.strip()), None)
    if end is None or _ENVELOPE_FIELDS <= _field_block(lines[1:end]).keys():
        return 0
    start = next((index for index in range(end, len(lines)) if lines[index].strip()), None)
    return start if start is not None else 0


def parse_field_block(body: str) -> dict[str, str]:
    """The leading ``name: value`` block of a posted body, ignoring markers.

    Mirrors ``otto.packs.boards.boards.validate_body_form``: the block ends at the first
    blank line, an ``@``-prefixed line is a reserved marker (the witness, or the
    declared ``@body-fields`` form), and only the first occurrence of a name is
    kept. A ``check-in:`` preface ahead of the block (:func:`checkin_preface_end`)
    is skipped, so the envelope it precedes is read as the message header it is."""
    text = body or ""
    return _field_block(text.splitlines()[checkin_preface_end(text):])


def validate_escalation(line, *, fields, owner_role: str = OWNER_ROLE) -> list[str]:
    """Every missing escalation/owner field at once, or an empty list.

    An ``escalation`` line needs the structured body; a line whose resolved
    recipient is the owner needs one decision, its options, a recommendation and
    the default if unanswered. ``line`` may be a ``CommsLine`` (whose ``to`` is
    the declared term) or a ``LineResolution`` (whose ``recipient`` is the
    resolved role). The checks compose, so an escalation *to* the owner reports
    all seven missing fields in one refusal rather than one per send."""
    missing: list[str] = []
    recipient = getattr(line, "recipient", None) or getattr(line, "to", None)
    if getattr(line, "tier", None) == "escalation":
        missing.extend(name for name in ESCALATION_FIELDS if not fields.get(name))
    if recipient == owner_role:
        missing.extend(name for name in OWNER_FIELDS if not fields.get(name))
    return missing


def escalation_skeleton(line, *, owner_role: str = OWNER_ROLE) -> str:
    """A paste-ready body skeleton for a line that needs structured fields."""
    names = []
    recipient = getattr(line, "recipient", None) or getattr(line, "to", None)
    if getattr(line, "tier", None) == "escalation":
        names.extend(ESCALATION_FIELDS)
    if recipient == owner_role:
        names.extend(OWNER_FIELDS)
    return "\n".join(f"{name}: <value>" for name in names)


def _parse_duration(window: str) -> timedelta:
    match = _DURATION.fullmatch(window or "")
    if not match:
        raise CommsError(
            f"reply_within {window!r} is not a positive duration like '3h' or '30m'")
    amount, unit = int(match.group(1)), match.group(2)
    return timedelta(**{_UNITS[unit]: amount})



def _parse_timestamp(value: str) -> datetime:
    text = (value or "").strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        when = datetime.fromisoformat(text)
    except ValueError as exc:
        raise CommsError(f"posted timestamp {value!r} is not ISO-8601") from exc
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def reply_deadline(posted_at: str, reply_within: str | None) -> str | None:
    """``posted_at + reply_within`` as UTC ISO-8601, or ``None`` without a window.

    The window is measured from the ask's **authoritative posted timestamp**,
    never from a local clock: a deadline computed anywhere re-derives the same
    instant from the same post."""
    if not reply_within:
        return None
    when = _parse_timestamp(posted_at) + _parse_duration(reply_within)
    return when.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


#: One ask the ``--for-ask`` index is built from: the parsed board message's
#: routing labels, its ``@line`` witness and the provider's ``created_at``.
@dataclass(frozen=True)
class AskRecord:
    message_id: str
    line: str | None
    recipient: str | None
    run: str | None
    posted_at: str | None
    answered: bool


def build_ask_index(records) -> dict:
    """Index parsed board records by ``message_id`` for ``--for-ask``.

    ``records`` is an iterable of ``(message, created_at)`` -- the recipient-
    unfiltered board read (``otto.packs.boards.boards.read_messages``). Each ``message``
    exposes ``message_id``, ``run``, ``to_role``, ``message_type``, ``reply_to``
    and a ``@line``/``@interrupt`` witness in its ``body``. ``answered`` is true
    only when some record of a **resolution** type (:data:`RESOLUTION_MESSAGE_TYPES`:
    ``ANSWER``/``DECISION``/``RULING``/``NACK``) replies to the id
    (``reply_to == message_id``). A ``reply_to``-carrying ``ACK``/``NOTE``/
    ``STATUS`` only acknowledges or reports, so it is never the record of a
    resolution -- which is what makes a silence escalation refuse only on a
    genuinely-answered ask."""
    parsed: dict = {}
    replies: set = set()
    for message, created_at in records:
        message_id = getattr(message, "message_id", None)
        if not message_id:
            continue
        reply_to = getattr(message, "reply_to", None)
        if reply_to and reply_to != "none" \
                and getattr(message, "message_type", None) in RESOLUTION_MESSAGE_TYPES:
            replies.add(reply_to)
        line_name, _decision = parse_witness(getattr(message, "body", "") or "")
        parsed.setdefault(message_id, (
            line_name, getattr(message, "to_role", None),
            getattr(message, "run", None), created_at))
    return {message_id: AskRecord(message_id, line, recipient, run, posted_at,
                                  message_id in replies)
            for message_id, (line, recipient, run, posted_at) in parsed.items()}


@dataclass(frozen=True)
class Readback:
    """One posted message re-read by its stable id: its persisted line witness.

    ``found`` is false when no message on the board carries the id; ``line`` is
    the ``@line`` name (``None`` when the witness is absent) and ``interrupt``
    is the persisted ``@interrupt`` decision, failing closed to ``queue``."""

    message_id: str
    found: bool
    line: str | None = None
    interrupt: str = QUEUE


def readback(records, message_id: str) -> Readback:
    """Re-read one posted message by its stable ``message_id`` and never resend.

    ``records`` is the same recipient-unfiltered board read
    (:func:`otto.packs.boards.boards.read_messages`) the ask index uses. The sender's
    reconciliation reads the persisted post back through this id -- its ``@line``
    name and its ``@interrupt`` decision -- and never a resend and never the
    recipient-only ``resolve`` (a lifecycle mutation, CL-3)."""
    for message, _created_at in records:
        if getattr(message, "message_id", None) != message_id:
            continue
        line, decision = parse_witness(getattr(message, "body", "") or "")
        return Readback(message_id=message_id, found=True, line=line,
                        interrupt=decision)
    return Readback(message_id=message_id, found=False)


def canonical_issue_ref(value: str) -> str | None:
    """The canonical ``owner/repo#N`` form of an issue reference, lowercased.

    GitHub issue references reach a command in more than one spelling that names
    the *same* issue: ``Banodoco/Otto#839`` differs from the configured
    ``banodoco/otto#839`` only in case, and a full URL
    (``https://github.com/banodoco/otto/issues/839``) names it too. A caller
    that compares a reference against a configured address must compare these
    canonical forms, or a differently-spelled reference slips past the
    comparison (CL-4 Pass 1 exclusion). Returns ``None`` for anything that is
    not a recognisable issue reference, so an operational board name that is not
    an issue reference is never mistaken for one.
    """
    text = str(value or "").strip()
    if not text:
        return None
    url = re.fullmatch(
        r"https?://github\.com/([^/\s]+)/([^/\s]+)/issues/(\d+)/?(?:[#?].*)?",
        text, re.IGNORECASE)
    if url:
        owner, repo, number = url.groups()
        return f"{owner}/{repo}#{number}".lower()
    short = re.fullmatch(r"([^/\s#]+)/([^/\s#]+)#(\d+)", text)
    if short:
        owner, repo, number = short.groups()
        return f"{owner}/{repo}#{number}".lower()
    return None


def normalize_reconcile_text(text: str) -> str:
    """The comparison form of a message body: line endings unified, trailing
    whitespace and blank lines beside the content dropped.

    Reconciliation must compare *content*, not byte layout: GitHub round-trips
    ``\\r\\n`` and a re-render may differ only in trailing blank lines, neither
    of which is a changed body. Interior blank lines and indentation are kept,
    so two genuinely different bodies never normalize to the same string.
    """
    lines = [line.rstrip() for line in str(text or "").replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return "\n".join(lines)


def reconcile_posted(records, message_id: str, intended_body: str) -> "ReconcileResult":
    """Reconcile an intended post against the record that already carries its id.

    The deterministic ``message_id`` is namespaced by scope, so a retry after a
    crash or a reassignment reuses the same id -- but the **content** may differ:
    a check-in whose counts moved, or a dive record whose five fields changed,
    reuses the id while the body is a genuinely new record. This reads the
    comment already on the board back and compares its normalized body against
    the body the caller was about to post:

    * ``found`` is false when no record carries the id -- the caller posts;
    * ``found`` with ``same`` true is an **idempotent replay** -- the caller
      returns its receipt and posts nothing;
    * ``found`` with ``same`` false is a **conflict** -- the caller must refuse
      (non-zero exit), never silently discard the new body and never print an
      unposted line.

    ``records`` is the same recipient-unfiltered board read the ask index uses;
    a failed read must be raised by the caller, never passed here as an empty
    tuple."""
    for message, _created_at in records:
        if getattr(message, "message_id", None) != message_id:
            continue
        posted = normalize_reconcile_text(getattr(message, "body", "") or "")
        return ReconcileResult(message_id=message_id, found=True,
                               same=posted == normalize_reconcile_text(intended_body))
    return ReconcileResult(message_id=message_id, found=False, same=False)


@dataclass(frozen=True)
class ReconcileResult:
    """One posted record reconciled against an intended body (§CL-4)."""

    message_id: str
    found: bool
    same: bool


def check_silence_escalation(ask, *, now, line: str, recipient: str, run: str,
                             reply_within: str | None) -> None:
    """Refuse a ``--for-ask`` escalation that is unrelated, answered or early.

    The named ask must sit on this escalation's own **line, recipient and run**
    (a different one is unrelated); it must not already be answered; and its
    declared ``reply_within`` window, measured from the ask's authoritative
    posted timestamp, must have elapsed at ``now``. A send **at** the deadline
    (``== reply_within``) is allowed; one instant before it (``< reply_within``)
    is refused, so silence is never treated as escalation early."""
    if ask.run != run or ask.recipient != recipient or ask.line != line:
        raise CommsError(
            f"--for-ask {ask.message_id!r} names an unrelated ask "
            f"(line {ask.line!r}, recipient {ask.recipient!r}, run {ask.run!r}); "
            f"this escalation is line {line!r}, recipient {recipient!r}, run {run!r}")
    if ask.answered:
        raise CommsError(
            f"--for-ask {ask.message_id!r} is already answered; the ask is settled")
    if not reply_within:
        raise CommsError(
            f"--for-ask {ask.message_id!r}: the ask's line declares no "
            "reply_within window, so silence is not a deadline")
    deadline = _parse_timestamp(ask.posted_at) + _parse_duration(reply_within)
    moment = _parse_timestamp(now) if isinstance(now, str) else now
    if moment < deadline:
        due = deadline.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        raise CommsError(
            f"--for-ask {ask.message_id!r}: the reply window has not elapsed "
            f"(due {due}); silence is not yet escalation")


def render_receipt(status: str, *, message_id: str | None = None,
                   url: str | None = None, reason: str | None = None,
                   role: str | None = None, reply_due_by: str | None = None) -> str:
    """One honesty-checked receipt line for a send.

    ``POSTED <url>`` proves a post and nothing more (a confirmed post is not a
    request); ``QUEUED: <reason>`` is a paused recipient *or* an already live
    holder; ``REROUTED -> <role>`` is a confirmed forwarding post; ``REFUSED``
    and ``UNKNOWN`` keep their reason. The ``message_id`` is always printed so a
    sender reads back by that stable id and never resends."""
    if status == "POSTED":
        head = f"POSTED {url}"
    elif status == "REROUTED":
        head = f"REROUTED -> {role}"
    else:
        head = f"{status}: {reason}"
    parts = [head]
    if message_id:
        parts.append(f"message_id={message_id}")
    if reply_due_by:
        parts.append(f"reply due by {reply_due_by}")
    return " ".join(parts)


@dataclass(frozen=True)
class SendPlan:
    """Everything the post needs, resolved and validated before any network call."""

    line_name: str
    recipient: str
    destination: str
    kind: str
    interrupt: str
    message_id: str
    body: str
    reply_due_by: str | None
    line: object


def plan_send(name: str, *, kind: str, body: str, config, role: str,
              message_id: str, binding=None, scope=None, candidates=(),
              posted_at: str | None = None, owner_role: str = OWNER_ROLE) -> SendPlan:
    """Resolve one declared line and validate the send, or refuse before posting.

    Raises ``CorrespondenceError`` for an unresolved/ambiguous line (CL-1) and
    ``CommsError`` for a missing structured field; both happen **before** any
    post, so a refused send is a silent, side-effect-free act."""
    resolved = resolve_declared_line(
        name, config=config, role=role, binding=binding, scope=scope,
        candidates=candidates)
    fields = parse_field_block(body)
    missing = validate_escalation(resolved, fields=fields, owner_role=owner_role)
    if missing:
        skeleton = escalation_skeleton(resolved, owner_role=owner_role)
        raise CommsError(
            f"line {name!r} needs fields: {', '.join(missing)}\n"
            f"Required form:\n{skeleton}")
    interrupt = line_interrupt(resolved, kind)
    witness = render_witness(resolved.name, interrupt)
    composed = witness + "\n" + strip_sender_markers(body)
    deadline = reply_deadline(posted_at, resolved.reply_within) if posted_at else None
    return SendPlan(
        line_name=resolved.name, recipient=resolved.recipient,
        destination=resolved.destination, kind=kind, interrupt=interrupt,
        message_id=message_id, body=composed, reply_due_by=deadline,
        line=resolved)


#: The board type of a Deep Dive record. It is posted to the workspace's one
#: declared Deep Dive log and never to a role board.
DEEP_TYPE = "DEEP"
#: The board type an authored ``REQUEST`` carries; only this type's body is
#: linted for ``FLOW:`` lines (a typed dispatch payload that merely mentions
#: ``FLOW`` is a value, not an authored prompt).
REQUEST_TYPE = "REQUEST"
#: The board type a **routine** check-in carries: the terminal ``STATUS`` line.
#: Only its structural problems are refused at the authored seam; every other
#: type -- each interrupt type and a scheduled ``DEEP`` -- is warned about and
#: still posted, so the advisory lint can never hide an emergency.
ROUTINE_TYPE = "STATUS"


def require_log_home(kind: str, target: str, log: str | None) -> None:
    """Refuse a ``DEEP`` record that is not going to the configured Deep Dive log.

    A Deep Dive has exactly one home: the workspace's declared
    ``[boards] deep_dive_log``. ``comms send`` and ``board post`` both call this
    before writing, so a ``DEEP`` record cannot be scattered onto a role board
    and an absent declaration refuses (naming the key) rather than guessing one.
    A non-``DEEP`` kind is always allowed and never inspected.
    """
    if kind != DEEP_TYPE:
        return
    if not log:
        raise CommsError(
            f"a {DEEP_TYPE} record needs the workspace Deep Dive log; declare "
            "[boards] deep_dive_log = \"owner/repo#number\"")
    if target != log:
        raise CommsError(
            f"a {DEEP_TYPE} record belongs to the workspace Deep Dive log {log!r}, "
            f"never {target!r}")


def lint_authored_request(kind: str, body: str) -> list[str]:
    """``FLOW:`` problems in an **authored** ``REQUEST`` body, or an empty list.

    Only the ``REQUEST`` type is linted, and only at the authored-write seams
    (``comms send`` and ``board post`` of a human-authored ``REQUEST``); typed
    dispatch payloads and every other kind are returned untouched, so a payload
    that merely carries a ``FLOW`` value is never rewritten or refused.
    """
    return lint_flow_lines(body) if kind == REQUEST_TYPE else []


INTERVENTION_TYPE = "INTERVENTION"


def intervention_history(comments, *, run: str, origin: str, extra_types=None) -> list[dict]:
    """The parsed ``INTERVENTION`` records of ``run`` sharing ``origin``, oldest first.

    ``comments`` are ``(body, url, created_at)``; the first record of a loop is
    the one whose own URL is ``origin``, its repeats name it in ``origin:``.
    """
    found = {}
    for body, url, created_at in sorted(comments, key=lambda row: row[2]):
        try:
            message = parse_message(body, extra_types=extra_types)
            if message.message_type != INTERVENTION_TYPE or message.run != run:
                continue
            fields = parse_field_block(message.body)
            record = parse_intervention(fields, created_at, skew=INTERVENTION_DEADLINE_MAX)
        except ValueError:
            continue
        if origin in (url, record["origin"]):
            found[message.message_id] = record
    return list(found.values())


def lint_authored_intervention(message, *, now, prior=()) -> tuple[list[str], list[str]]:
    """``(problems, warnings)`` for an authored message; other types pass untouched."""
    if message.message_type != INTERVENTION_TYPE:
        return [], []
    return lint_intervention(parse_field_block(message.body), now=now, prior=prior)


#: Where a ``gate:`` line's correlation key ends and its own fields begin.
_GATE_DETAIL = re.compile(r" \| | \u2014 ")


def post_evidence(body: str) -> dict:
    """What one board post says beyond its header, as ``PostEvidence`` fields.

    ``gates`` are the ``gate:`` correlation keys, the text before the first
    ``" | "`` or ``" \u2014 "``, normalised as blocker identities are. A
    ``TOOL-FAULT`` post counts once, under its ``fault_key`` (host and error).
    """
    fields = parse_field_block((body or "").lstrip("\n"))
    evidence = parse_evidence(body)
    fault = fields.get("type") == "TOOL-FAULT"
    return dict(
        check_in=parse_checkin(body) is not None,
        gates=tuple(dict.fromkeys(filter(None, (normalize_identity(_GATE_DETAIL.split(value, 1)[0])
                                                 for value in evidence["gate"])))),
        did_refs=tuple(evidence["did-ref"]),
        tool_faults=int(fault), fault_key=fields.get("fault_key", "") if fault else "")


def lint_authored_checkin(body: str) -> list[str]:
    """Structural problems in an **authored** check-in body, or an empty list.

    The check-in lint (:func:`otto.packs.boards.checkin.lint_checkin`) lives in the same
    stratum as this module, so the authored-write seams reach it here rather
    than importing a pack from above their own layer. Like
    :func:`lint_authored_request`, it only inspects; the caller decides what a
    problem means for its message type (a routine ``STATUS`` refuses, an
    interrupt warns).
    """
    return lint_checkin(body)


# --------------------------------------------------------------------------- #
# BC-4a -- gate facts from the one shared predicate contract.
#
# A ``gate:`` evidence line (``otto.packs.boards.checkin.parse_evidence``) records the
# **prerequisite** a role is waiting on, repository-qualified
# (``banodoco/otto#935``). At posting time that recorded gate is evaluated
# against the provider's authoritative state and reported with an honest
# three-way verdict:
#
# * ``cleared`` -- a **merged** prerequisite, carrying its authoritative merge
#   time and its repository-qualified evidence. It removes the justification for
#   waiting, so the next action is ``due``; it never claims the downstream task
#   complete.
# * ``pending`` -- open, or **closed but not merged** (a merge is the one thing
#   that clears a gate).
# * ``unknown`` -- an API failure, a missing page or insufficient permission.
#   There is no fallback to a cached or guessed answer, so ``unknown`` is never
#   reported as ``cleared``.
#
# The evaluation reads only the gate facts *already recorded* on the role's
# prior board record (``recorded_gates_for``), so a refused post is never
# required for the obligation to exist. Asks are read through
# ``otto.packs.boards.correspondence.outstanding`` -- the one correspondence reader -- and
# this module adds no second outstanding view, request scanner or ledger.
# --------------------------------------------------------------------------- #

GATE_PENDING = "pending"
GATE_CLEARED = "cleared"
GATE_UNKNOWN = "unknown"
GATE_VERDICTS = (GATE_PENDING, GATE_CLEARED, GATE_UNKNOWN)

#: ``owner/repo#number`` -- the repository-qualified prerequisite a ``gate:``
#: line records. ``number`` is GitHub's own positive integer.
GATE_REFERENCE = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*)#([1-9][0-9]*)$")


@dataclass(frozen=True)
class GateReference:
    """One repository-qualified prerequisite, parsed from a ``gate:`` line."""

    repository: str
    number: int

    @property
    def reference(self) -> str:
        return f"{self.repository}#{self.number}"


def parse_gate_reference(value) -> GateReference | None:
    """Parse ``owner/repo#number`` into a :class:`GateReference` (``None`` otherwise)."""
    if isinstance(value, GateReference):
        return value
    match = GATE_REFERENCE.match(str(value or "").strip())
    if match is None:
        return None
    return GateReference(repository=match.group(1), number=int(match.group(2)))


@dataclass(frozen=True)
class GateObservation:
    """The authoritative observation of one prerequisite at evaluation time.

    ``found`` is ``False`` when the provider has no such page; ``merged``,
    ``state`` and ``merged_at`` come from the provider's own payload; ``error``
    names a read that could not complete (an API failure, a missing page or
    insufficient permission). An observation that is not ``found``, or that
    carries an ``error``, is ``unknown`` and can never be ``cleared``.
    """

    found: bool = True
    merged: bool = False
    state: str = "open"
    merged_at: str | None = None
    error: str | None = None


def gate_observation(payload=None, *, error: str | None = None) -> GateObservation:
    """Normalize one provider read into a :class:`GateObservation`.

    ``payload`` is the provider's own page JSON -- a pull request (``merged`` /
    ``merged_at``) or an issue carrying a ``pull_request`` sub-object -- an
    already built :class:`GateObservation`, ``None`` for a missing page, or an
    exception for a read that could not complete. Anything unrecognised is
    ``unknown`` rather than guessed, so a malformed read is never mistaken for a
    merge.
    """
    if isinstance(payload, GateObservation):
        return payload
    if error is not None:
        return GateObservation(found=False, error=error)
    if payload is None:
        return GateObservation(found=False, error="missing page")
    if isinstance(payload, BaseException):
        return GateObservation(found=False, error=f"{type(payload).__name__}: {payload}")
    if not isinstance(payload, Mapping):
        return GateObservation(
            found=False, error=f"unreadable provider payload ({type(payload).__name__})")
    pull = payload.get("pull_request")
    merged_at = payload.get("merged_at") or payload.get("mergedAt")
    if isinstance(pull, Mapping):
        merged_at = merged_at or pull.get("merged_at") or pull.get("mergedAt")
    merged_at = str(merged_at) if merged_at else None
    merged = bool(payload.get("merged")) or merged_at is not None
    state = str(payload.get("state") or ("closed" if merged else "open")).strip().lower()
    return GateObservation(found=True, merged=merged, state=state or "open",
                           merged_at=merged_at)


@dataclass(frozen=True)
class GateVerdict:
    """One prerequisite's honest three-way verdict at evaluation time."""

    reference: str
    verdict: str                    # pending | cleared | unknown
    merged_at: str | None = None    # the authoritative merge time, when cleared
    evidence: str | None = None     # the repository-qualified evidence, when cleared
    reason: str | None = None       # why pending or unknown

    @property
    def cleared(self) -> bool:
        """Whether the prerequisite is **merged** -- the one thing that clears a gate."""
        return self.verdict == GATE_CLEARED

    @property
    def due(self) -> bool:
        """A cleared gate removes the justification for waiting, so the next action is due.

        It never proves the downstream task complete.
        """
        return self.cleared

    def to_dict(self) -> dict:
        return {"reference": self.reference, "verdict": self.verdict,
                "merged_at": self.merged_at, "evidence": self.evidence,
                "reason": self.reason, "due": self.due}

    def render(self) -> str:
        """The one honest report line for this verdict."""
        if self.verdict == GATE_CLEARED:
            merged = self.merged_at or "merge time not reported"
            return (f"gate {self.reference}: cleared — merged ({merged}); "
                    f"evidence {self.evidence}; the next action is due")
        if self.verdict == GATE_PENDING:
            return f"gate {self.reference}: pending — {self.reason}"
        return f"gate {self.reference}: unknown — {self.reason}; not cleared"


def evaluate_gate(reference, observation) -> GateVerdict:
    """The honest three-way verdict for one prerequisite, at evaluation time.

    A **merged** prerequisite is ``cleared`` and carries its authoritative merge
    time and its repository-qualified evidence (the reference itself). A
    **closed-but-unmerged** -- or still open -- prerequisite is ``pending``. An
    API failure, a missing page or insufficient permission is ``unknown`` and is
    **never** ``cleared``.
    """
    parsed = parse_gate_reference(reference)
    label = parsed.reference if parsed is not None else str(reference)
    observed = gate_observation(observation)
    if observed.error:
        return GateVerdict(label, GATE_UNKNOWN, reason=observed.error)
    if not observed.found:
        return GateVerdict(label, GATE_UNKNOWN, reason="missing page")
    if observed.merged:
        return GateVerdict(label, GATE_CLEARED, merged_at=observed.merged_at,
                           evidence=label)
    if observed.state == "closed":
        return GateVerdict(label, GATE_PENDING, reason="closed but not merged")
    return GateVerdict(label, GATE_PENDING,
                       reason=f"{observed.state or 'open'}; not merged")


def evaluate_recorded_gates(facts, *, observe=None) -> tuple[GateVerdict, ...]:
    """Evaluate the gate facts **already recorded** on a prior board record.

    ``facts`` are raw ``gate:`` values in written order (``recorded_gates_for``);
    ``observe`` is the caller's one reader of a prerequisite's authoritative
    state, ``parse_gate_reference(value) -> observation``. A reader that raises,
    or a caller with no reader at all, yields ``unknown`` -- never ``cleared`` --
    so nothing is cached or guessed and the obligation is derived from the
    recorded gate rather than from a refusal.
    """
    verdicts = []
    for value in facts or ():
        parsed = parse_gate_reference(value)
        if parsed is None:
            verdicts.append(GateVerdict(str(value), GATE_UNKNOWN,
                                        reason="not a repository-qualified prerequisite"))
            continue
        if observe is None:
            verdicts.append(GateVerdict(parsed.reference, GATE_UNKNOWN,
                                        reason="no reader configured"))
            continue
        try:
            observed = observe(parsed)
        except Exception as exc:  # a failed read is unknown, never a cached answer
            verdicts.append(GateVerdict(parsed.reference, GATE_UNKNOWN,
                                        reason=f"{type(exc).__name__}: {exc}"))
            continue
        verdicts.append(evaluate_gate(parsed, observed))
    return tuple(verdicts)


def render_gate_report(verdicts) -> tuple[str, ...]:
    """The honest report lines for a set of gate verdicts (empty when none)."""
    return tuple(verdict.render() for verdict in verdicts or ())


def gate_report(facts, *, observe=None) -> tuple[str, ...]:
    """Evaluate recorded gate facts and render their honest verdict lines."""
    return render_gate_report(evaluate_recorded_gates(facts, observe=observe))


def recorded_gate_facts(text) -> tuple[str, ...]:
    """The ``gate:`` facts one body records, in written order (never inferred)."""
    return tuple(parse_evidence(text)["gate"])


def recorded_gates_for(records, *, role: str, run: str | None = None,
                       identity: str | None = None) -> tuple[str, ...]:
    """The gate facts already recorded on the identity's latest routine check-in.

    The obligation is read from the record that is **already on the board**, so
    no refused post is required for it to exist; an absent prior line records no
    gate and evaluates to nothing rather than to a guess.

    ``role`` names this check-in's own scope; ``identity`` is the resolved
    assignment identity the record is authored under (its ``from_role``) and
    falls back to ``role``; ``run`` is the authorized run. The facts come from
    the **latest** applicable routine ``STATUS`` in that chain, never from an
    older line of it and never from another run's.
    """
    message = _previous_checkin_record(records, identity or role, run=run)
    if message is None:
        return ()
    return recorded_gate_facts(getattr(message, "body", "") or "")


@dataclass(frozen=True)
class CheckinPlan:
    """A check-in line and the post it closes, resolved before any network call."""

    post: bool           # False when an unchanged pulse stays silent
    line: str            # the parseable ``check-in:`` line, always printable
    body: str
    message_id: str
    reason: str | None = None
    #: The gate facts already recorded on the role's prior record (BC-4a); the
    #: caller evaluates them at posting time through the one shared predicate.
    gate_facts: tuple[str, ...] = ()


def strip_redundant_checkin_line(body: str, line: str) -> str:
    """``body`` without one **leading duplicate** of ``line``, or ``body`` unchanged.

    A caller composes the message as ``<line>\\n\\n<body>``, so a body that
    already opens with the very line the flags render -- the shape produced by
    pasting the printed receipt back in -- would carry the line twice and be
    refused by :func:`otto.packs.boards.checkin.lint_checkin` as
    ``slot ... is claimed twice in one message``. That duplicate is the one
    thing this drops.

    The match is exact and structural: the first non-blank line must be a
    ``check-in:`` line at column one whose parsed fields
    (:func:`otto.packs.boards.checkin.parse_checkin`) are **equal** to the
    rendered line's. A malformed line, a line whose ``state``/``slot``/``did``/
    ``blocked``/``ack``/``next`` contradicts the flags, or a second ``check-in:``
    line further down is left in the body, so the lint still refuses the
    contradiction rather than the author's text being silently rewritten. The
    blank lines immediately after a stripped line go with it, so the composed
    body keeps clean spacing.
    """
    if not body:
        return body
    lines = str(body).split("\n")
    index = next((n for n, candidate in enumerate(lines) if candidate.strip()), None)
    if index is None:
        return body
    expected = parse_checkin(line)
    if expected is None or parse_checkin(lines[index]) != expected:
        return body
    rest = lines[index + 1:]
    while rest and not rest[0].strip():
        rest.pop(0)
    return "\n".join(rest)


def plan_checkin(records, *, workspace: str, role: str, slot: str, fields: dict,
                 body: str, run: str | None = None,
                 identity: str | None = None) -> CheckinPlan:
    """Plan one role's check-in: the line, its deterministic id, and whether it posts.

    The message id is namespaced by **workspace, role and slot**
    (``checkin:<workspace>:<role>:<slot>``), so one host per slot is not assumed
    and a retry after a reassignment or a crash reuses the same id rather than
    posting a second record. The line is **always** returned -- a silent pulse
    still prints it, so silence can close the slot.

    ``records`` is the recipient-unfiltered board read (``otto.packs.boards.boards.read_messages``);
    the role's previous ``check-in:`` line is found among the records it authored
    -- the **latest** applicable routine ``STATUS`` of the **authorized run**
    (``run``) and the resolved identity (``identity``, the record's ``from_role``,
    defaulting to ``role``). A predecessor line from another run is never
    compared. A read that **failed** must be raised by the caller, never passed
    here as an empty tuple: an empty tuple means "no prior line", which posts.

    ``body`` is the authored prose and its ``did-ref:``/``gate:``/``ask:`` evidence
    below the line, and it is composed **below** the line, so a body that already
    opens with that very line -- the printed receipt pasted back in -- is not
    written twice: one leading exact duplicate is dropped
    (:func:`strip_redundant_checkin_line`) rather than claimed as a second slot.
    The decision is **semantic** (BC-3): the pulse posts when
    it declares a delta -- a non-zero ``did``, an ``ack``, a different ``state``,
    ``blocked`` count or normalized blocker identity, no prior line, or a finished
    promise -- and stays silent when the only thing that moved is the ``slot`` or
    the wording. A silent pulse still returns its line, so silence closes the slot
    and the receipt carries the current slot.

    The plan also carries the gate facts **already recorded** on the role's prior
    record (``gate_facts``, BC-4a). The caller evaluates them at posting time
    through the one shared predicate (:func:`evaluate_recorded_gates`), so the
    obligation is derived from the recorded gate rather than from a refusal.
    """
    # The identity the record is authored under; a caller that resolves no
    # separate assignment identity compares within the role's own chain.
    identity = identity or role
    line_name = f"checkin:{workspace}:{role}:{slot}"
    line = render_checkin_line(fields)
    # A body that already opens with this very line is the same check-in written
    # once by hand; composing it again would claim the slot twice.
    body = strip_redundant_checkin_line(body, line)
    composed = line if not body else f"{line}\n\n{body}"
    current = parse_pulse(composed) or fields
    previous = _previous_checkin(records, identity, run=run)
    post = not is_unchanged(previous, current)
    # A ledger declaration or resolved receipt is a semantic delta, even when
    # the pulse counters did not move. Quoted examples never open a control.
    def loop_lines(text):
        return {re.sub(r"\s+", " ", line.strip()).casefold()
                for line in text.splitlines()
                if re.match(r"^(?:- )?(?:LOOP|resolved):\s*\S", line, re.I)}
    prior_record = _previous_checkin_record(records, identity, run=run)
    prior_lines = loop_lines(getattr(prior_record, "body", "") or "")
    if loop_lines(composed) - prior_lines:
        post = True
    reason = None if post else f"unchanged since {previous.get('slot')}"
    return CheckinPlan(post=post, line=line, body=composed,
                       message_id=line_name, reason=reason,
                       gate_facts=recorded_gates_for(records, role=role, run=run,
                                                     identity=identity))


def render_checkin_line(fields: dict) -> str:
    """Render the ``check-in:`` line from a parsed field mapping."""
    ack = fields.get("ack") or "none"
    return render_checkin(
        state=fields.get("state", "ok"), slot=fields.get("slot", ""),
        did=fields.get("did", 0), blocked=fields.get("blocked", 0), ack=ack,
        next_at=fields.get("next"))


def _previous_checkin_record(records, identity: str, *, run: str | None):
    """The identity's **latest applicable routine ``STATUS``** record on ``run``.

    ``identity`` is the resolved assignment identity the record is authored under
    (its ``from_role``); ``run`` is the authorized run this check-in is posted
    under, so a predecessor line from **another run** is never compared. Only a
    routine ``STATUS`` (:data:`ROUTINE_TYPE`) carrying a parseable ``check-in:``
    line is a predecessor -- an ``ACK`` or ``REQUEST`` whose body happens to
    parse is not -- and a malformed line yields no comparison rather than a crash
    or an empty tuple. The **last** match in chain order wins, so the comparison
    and the gate evaluation read the latest record rather than an older one.

    The record itself is returned (not only its fields) so callers can read the
    evidence lines beneath the line -- the pulse comparison reads the blocker
    identities, and the gate evaluation reads the recorded ``gate:`` facts.

    ``run`` is required, so a caller cannot silently omit the run it holds; an
    explicit ``None`` states that it resolved no authorized run and compares
    within the identity's chain alone. A read that **failed** is raised by the
    caller, never passed here as an empty tuple: an empty tuple means "no prior
    line", which would post.
    """
    latest = None
    for message, _created_at in records:
        if getattr(message, "from_role", None) != identity:
            continue
        if run is not None and getattr(message, "run", None) != run:
            continue
        if getattr(message, "message_type", None) != ROUTINE_TYPE:
            continue
        if parse_pulse(getattr(message, "body", "") or ""):
            latest = message
    return latest


def _previous_checkin(records, identity: str, *, run: str | None) -> dict | None:
    """The identity's latest routine ``check-in:`` line on the authorized run.

    The pulse is read with its evidence, so the comparison sees the previous
    blocker identities rather than only the previous count.
    """
    message = _previous_checkin_record(records, identity, run=run)
    return None if message is None else parse_pulse(getattr(message, "body", "") or "")


@dataclass(frozen=True)
class DivePlan:
    """One Deep Dive record, resolved to its one home before any network call."""

    repo: str
    issue: int
    message_id: str
    body: str


def plan_dive_record(body: str, *, workspace: str, role: str, slot: str,
                     log: str | None) -> DivePlan:
    """Plan one ``DEEP`` record: its five fields in order, and its one log home.

    ``log`` is the workspace's declared ``[boards] deep_dive_log``; a missing
    declaration **refuses** and names the key rather than falling back to a role
    board (``require_log_home`` refuses the same way at the write seam -- naming
    the configured log is never a substitute for the declaration). The record
    must carry the five ``DEEP`` fields, in this order, one per line, in at most
    ten lines. The message id is namespaced by workspace, role and slot
    (``deep:<workspace>:<role>:<slot>``) and derived, so a retry reuses it.
    """
    require_log_home(DEEP_TYPE, log, log)
    repo, _, number = str(log).partition("#")
    try:
        issue = int(number)
    except ValueError as exc:
        raise CommsError(
            f"[boards] deep_dive_log {log!r} must end in 'owner/repo#number'") from exc
    lines = [line for line in str(body or "").splitlines() if line.strip()]
    if not lines:
        raise CommsError(f"a {DEEP_TYPE} record must carry its five fields")
    if len(lines) > DEEP_MAX_LINES:
        raise CommsError(
            f"a {DEEP_TYPE} record runs to at most {DEEP_MAX_LINES} lines, got {len(lines)}")
    names = [line.partition(":")[0].strip() for line in lines[:len(DEEP_FIELDS)]]
    if tuple(names) != DEEP_FIELDS:
        raise CommsError(
            "a DEEP record's fields must appear in this order: "
            + ", ".join(DEEP_FIELDS))
    missing = [name for name, line in zip(DEEP_FIELDS, lines)
               if not line.partition(":")[2].strip()]
    if missing:
        raise CommsError(f"a DEEP record needs nonempty fields: {', '.join(missing)}")
    return DivePlan(repo=repo, issue=issue,
                    message_id=f"deep:{workspace}:{role}:{slot}", body=str(body))
