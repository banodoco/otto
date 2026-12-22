"""CL-2 -- the comms verb's send-side read, honest receipts and the one
persisted ``@line``/``@interrupt`` witness.

The declared line policy is ``otto.correspondence`` (CL-1): a role's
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
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .correspondence import CorrespondenceError, resolve_declared_line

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


def parse_witness(text: str) -> tuple[str | None, str]:
    """Read ``(@line, @interrupt)`` from a posted body, failing **closed**.

    An absent, unknown or malformed decision reads as ``queue`` (the safe
    default: a post is always delivered, a queued one never wakes), and a body
    with no witness yields ``(None, queue)``. Only the last well-formed marker
    of each kind is read, so a quoted or echoed copy earlier in the body cannot
    shadow the real one."""
    line_name, decision = None, QUEUE
    for raw in (text or "").splitlines():
        match = _MARKER.match(raw.strip())
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if key == "line" and value:
            line_name = value
        elif key == "interrupt":
            decision = value if value in DECISIONS else QUEUE
    return line_name, decision


def effective_wake(persisted_decision: str) -> bool:
    """Whether a delivered post may wake its recipient, from the persisted field
    alone. The wake path reads this and never the board type, so it fails
    closed: anything but ``interrupt`` is ``queue``."""
    return persisted_decision == INTERRUPT


def parse_field_block(body: str) -> dict[str, str]:
    """The leading ``name: value`` block of a posted body, ignoring markers.

    Mirrors ``otto.boards.validate_body_form``: the block ends at the first
    blank line, an ``@``-prefixed line is a reserved marker (the witness, or the
    declared ``@body-fields`` form), and only the first occurrence of a name is
    kept."""
    fields: dict[str, str] = {}
    for line in (body or "").splitlines():
        if not line.strip():
            break
        name, sep, value = line.partition(":")
        name = name.strip()
        if not sep or name.startswith("@"):
            continue
        fields.setdefault(name, value.strip())
    return fields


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
    composed = witness + "\n" + body
    deadline = reply_deadline(posted_at, resolved.reply_within) if posted_at else None
    return SendPlan(
        line_name=resolved.name, recipient=resolved.recipient,
        destination=resolved.destination, kind=kind, interrupt=interrupt,
        message_id=message_id, body=composed, reply_due_by=deadline,
        line=resolved)
