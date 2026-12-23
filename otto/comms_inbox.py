"""CL-3 -- the comms lifecycle (``unread -> acknowledged -> resolved``) and the
Turn-1 inbox that cannot alarm.

GitHub comments and their links are the **sole record**: a ``REQUEST`` is
answered only by a posted comment that links it (``reply_to``), and the local
rows this module keeps in ``BindingStore``'s locked ``hosts.json`` are a
*disposable projection* of that record.  Deleting the store mid-run loses no ask
and no resolution: the next read rebuilds every row from the comments it was
derived from.

The lifecycle is keyed by the transport's own ``message_id`` **and** the
binding **generation**, authenticated by the addressed role **and** session, so
a resolution written under generation ``N`` is never inherited by ``N+1``, and a
caller that is neither the addressed role nor the addressed session is refused
rather than allowed to close mail that is not theirs.

This module writes no second inbox: the transport's durable
``(repo, issue, comment_id)`` record stays with the controller (the absorbed
``CT-3``, homed on the headless-runtime pack ``P4``); the one store touched here
is ``BindingStore``'s own ``hosts.json``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .boards import INTERRUPT_TYPES

#: The three lifecycle states, in order.
UNREAD = "unread"
ACKNOWLEDGED = "acknowledged"
RESOLVED = "resolved"
LIFECYCLE_STATES = (UNREAD, ACKNOWLEDGED, RESOLVED)

#: A live interrupt older than this reads ``verify still true`` instead of
#: staying a live alarm.  Pinned in the card's evidence: four hours.
STALE_INTERRUPT_AFTER = timedelta(hours=4)

#: The Turn-1 inbox renders at most this many rows before naming its overflow.
INBOX_LIMIT = 5

#: The top-level ``hosts.json`` key the lifecycle projection lives under.
STORE_KEY = "inbox_lifecycle"

#: Board types that interrupt a live, off-turn session when addressed to it.
#: The one authoritative home is :mod:`otto.boards` (reliability architecture
#: §6.1); importing it here is what keeps the vocabulary from drifting.


class InboxError(ValueError):
    """A lifecycle move refused before it is written, naming the reason."""


def _utc(now=None):
    moment = now or datetime.now(timezone.utc)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def lifecycle_key(message_id: str, generation: int) -> str:
    """The store key: the transport's ``message_id`` **and** the generation.

    The generation is part of the key, so the same ``message_id`` re-delivered
    under a new binding generation is a fresh ``unread`` row rather than
    inheriting the previous holder's resolution."""
    if not message_id or not isinstance(message_id, str):
        raise InboxError("lifecycle_key: message_id must be nonempty text")
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        raise InboxError("lifecycle_key: generation must be a nonnegative integer")
    return f"{message_id}#g{generation}"


@dataclass(frozen=True)
class LifecycleRow:
    """One message's lifecycle projection: its state, note and identity."""

    key: str
    state: str = UNREAD
    note: str | None = None
    reply_to: str | None = None
    role: str | None = None
    session: str | None = None
    acknowledged_at: str | None = None
    resolved_at: str | None = None

    def to_dict(self) -> dict:
        return {"key": self.key, "state": self.state, "note": self.note,
                "reply_to": self.reply_to, "role": self.role, "session": self.session,
                "acknowledged_at": self.acknowledged_at, "resolved_at": self.resolved_at}


def _row_from(key: str, raw) -> LifecycleRow:
    if not isinstance(raw, dict):
        return LifecycleRow(key=key)
    state = raw.get("state") if raw.get("state") in LIFECYCLE_STATES else UNREAD
    return LifecycleRow(
        key=key, state=state, note=raw.get("note"), reply_to=raw.get("reply_to"),
        role=raw.get("role"), session=raw.get("session"),
        acknowledged_at=raw.get("acknowledged_at"), resolved_at=raw.get("resolved_at"))


def read_row(store, message_id: str, generation: int) -> LifecycleRow:
    """The row as currently projected, or a fresh ``unread`` row for an absent key."""
    key = lifecycle_key(message_id, generation)
    return _row_from(key, (store.data.get(STORE_KEY) or {}).get(key))


def _identity_refusal(row: LifecycleRow, *, role: str, session: str):
    """Refuse a move by a caller that is not the addressed role **and** session."""
    if row.role is None and row.session is None:
        return  # first writer: the identity is recorded from this call
    if row.role != role:
        return (f"this message is addressed to role {row.role!r}, not {role!r}")
    if row.session != session:
        return (f"this message is addressed to session {row.session!r}, not {session!r}")
    return None


def move(store, *, message_id: str, generation: int, target: str, role: str,
         session: str, note: str | None = None, reply_to: str | None = None,
         answered_request: bool = True, now=None) -> LifecycleRow:
    """Move one message's lifecycle row, or refuse before writing.

    ``target`` is ``acknowledged`` or ``resolved``.  A move by a caller that is
    neither the addressed role nor the addressed session is refused; a replayed
    ``ack`` after a ``resolve`` re-reads ``resolved`` and never regresses it; and
    a local-only close is refused: ``resolved`` on an unanswered ``REQUEST``
    (``answered_request`` false) requires the posted answer linked with
    ``reply_to``."""
    if target not in (ACKNOWLEDGED, RESOLVED):
        raise InboxError(f"move: unknown lifecycle target {target!r}")
    key = lifecycle_key(message_id, generation)
    stamp = _utc(now).isoformat().replace("+00:00", "Z")

    def mutate(data):
        table = data.setdefault(STORE_KEY, {})
        row = _row_from(key, table.get(key))
        if row.state == RESOLVED and target == ACKNOWLEDGED:
            # A raced ``ack`` that arrives after the ``resolve`` reloads the
            # current state; it never regresses ``resolved`` back to ``acknowledged``.
            return row.to_dict()
        refusal = _identity_refusal(row, role=role, session=session)
        if refusal is not None:
            raise InboxError(f"move: refusing lifecycle move on {message_id!r}: {refusal}")
        if (target == RESOLVED and not answered_request and not reply_to):
            raise InboxError(
                f"move: refusing a local-only close of unanswered REQUEST "
                f"{message_id!r}; link the posted answer with --reply-to")
        row = LifecycleRow(
            key=key, state=target,
            note=note if note is not None else row.note,
            reply_to=reply_to if reply_to is not None else row.reply_to,
            role=role, session=session,
            acknowledged_at=(row.acknowledged_at
                             or (stamp if target == ACKNOWLEDGED else row.acknowledged_at)),
            resolved_at=(stamp if target == RESOLVED else row.resolved_at))
        table[key] = row.to_dict()
        return row.to_dict()

    return _row_from(key, store.transact(mutate))


def acknowledge(store, *, message_id, generation, role, session, now=None):
    """Move one message to ``acknowledged``."""
    return move(store, message_id=message_id, generation=generation,
                target=ACKNOWLEDGED, role=role, session=session, now=now)


def resolve(store, *, message_id, generation, role, session, note=None,
            reply_to=None, answered_request=True, now=None):
    """Move one message to ``resolved``, retaining the note; refuse a local-only
    close of an unanswered ``REQUEST``."""
    return move(store, message_id=message_id, generation=generation,
                target=RESOLVED, role=role, session=session, note=note,
                reply_to=reply_to, answered_request=answered_request, now=now)


# --------------------------------------------------------------------------- #
# The Turn-1 inbox: a projection of the board, capped and honest.
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class InboxRow:
    """One inbox row: the message, its recipient, its observed state and age."""

    message_id: str
    message_type: str
    sender: str
    posted_at: str | None
    state: str = UNREAD

    @property
    def needs_action(self) -> bool:
        return self.message_type in INTERRUPT_TYPES and self.state != RESOLVED


def _answered_ids(messages) -> set:
    """The message ids a later comment answers (links the ask via ``reply_to``).

    A ``REQUEST`` is answered only by a posted comment that names it; that link
    is the board's own record of a resolution, so it survives a deleted store."""
    return {message.reply_to for message, _created in messages if message.reply_to}


def project_inbox(messages, store, *, role: str, session: str, generation: int,
                  now=None) -> list[InboxRow]:
    """Rebuild the Turn-1 inbox from the board alone, overlaying the local cache.

    ``messages`` is the transport's own ``(BoardMessage, created_at)`` stream, as
    :func:`otto.boards.read_messages` returns it.  Every message addressed to
    ``role`` (or ``all``) and to ``session`` (or a broadcast) becomes a row; its
    state is the board's own truth -- a message an answer links is ``resolved`` --
    with the local ``hosts.json`` row used only as the cache for the
    ``acknowledged`` step the board does not itself record.

    The store is a disposable projection, never the truth: deleting it mid-run
    loses no ask (every ask comes from the board) and no resolution (a resolution
    is a posted answer).  The next read rebuilds every ``unread ->
    acknowledged -> resolved`` row from the comments it was derived from."""
    answered = _answered_ids(messages)
    rows: list[InboxRow] = []
    for message, created in messages:
        if message.to_role not in (role, "all"):
            continue
        if message.to_session is not None and message.to_session != session:
            continue
        cached = read_row(store, message.message_id, generation)
        state = RESOLVED if message.message_id in answered else cached.state
        rows.append(InboxRow(message_id=message.message_id,
                             message_type=message.message_type,
                             sender=message.from_role, posted_at=created,
                             state=state))
    return rows


def _age(posted_at, *, now):
    """Whole-seconds age of ``posted_at``, or ``None`` when it is unreadable."""
    if not posted_at:
        return None
    try:
        when = datetime.fromisoformat(str(posted_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    return _utc(now) - (when if when.tzinfo else when.replace(tzinfo=timezone.utc))


def render_inbox(rows, *, board_url: str, readable: bool = True, now=None) -> str:
    """Render the Turn-1 inbox at the top of the envelope layer.

    Exactly one line when empty; action-needed rows first; at most
    ``INBOX_LIMIT`` rows with overflow named (``+N more: otto comms --all``); the
    age on every row, with an interrupt at or past ``STALE_INTERRUPT_AFTER``
    rendered ``verify still true`` rather than as a live alarm; a distinct
    ``could not read <board>`` line (never an empty inbox) when the board could
    not be read; and one raw board URL that still prints when ``otto comms``
    itself fails."""
    if not readable:
        return (f"**Inbox** — could not read {board_url}\n"
                f"_(raw board: {board_url})_\n")
    ordered = sorted(rows, key=lambda row: (not row.needs_action,
                                            row.message_id))
    lines = [f"**Inbox** — {len(ordered)} open message(s)" if ordered
             else "**Inbox** — no open mail"]
    for row in ordered[:INBOX_LIMIT]:
        age = _age(row.posted_at, now=now)
        stale = (row.needs_action and age is not None
                 and age >= STALE_INTERRUPT_AFTER)
        if stale:
            detail = "verify still true"
        elif age is not None:
            detail = f"age {int(age.total_seconds())}s"
        else:
            detail = "age unknown"
        lines.append(f"  - `{row.message_id}` {row.message_type} from "
                     f"`{row.sender}` [{row.state}] — {detail}")
    overflow = len(ordered) - INBOX_LIMIT
    if overflow > 0:
        lines.append(f"  - +{overflow} more: otto comms --all")
    lines.append(f"  - raw board: {board_url}")
    return "\n".join(lines) + "\n"
