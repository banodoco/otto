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
``(repo, issue, comment_id)`` record stays with the controller (``CT-3``); the
one store touched here is ``BindingStore``'s own ``hosts.json``.

The **discovery selector** (CL-5, :func:`discover_intake`) is the other
read-only reader here, and the smaller one: an assignment's declared
``intake = [{repo, label}]`` rows are a *query*, resolved to the immutable
``repo_id`` and filtered by label so an assignment's issues are discoverable —
never a subscription. It holds no cursor, ACK, wake owner or approval, writes no
store and cannot wake or approve; the transport and its durable inbox remain
``CT-3``/``CT-7``'s, and no second poller is added.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from typing import Mapping

from .boards import INTERRUPT_TYPES
from .comms import RESOLUTION_MESSAGE_TYPES, parse_witness, reply_deadline
from ...repos import REF_PATTERN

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
#: The one authoritative home is :mod:`otto.packs.boards.boards` (reliability architecture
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
    (``answered_request`` false) is refused **however** ``reply_to`` is spelled,
    because the posted answer is the board's own record and a local field cannot
    stand in for it.  Only a caller that has read that answer off the board (the
    CLI's ``_answer_posted``) passes ``answered_request=True``."""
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
        if target == RESOLVED and not answered_request:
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
    """One inbox row: the message, its recipient, its observed state, age and due.

    ``due_at`` is the ask's own ``reply_within`` deadline (UTC ISO-8601), when
    the caller can derive it from the line; a row with no ``due_at`` but which
    still ``needs_action`` is treated as an unanswered interrupt past its
    escalation window, so the renderer escalates it rather than softening it."""

    message_id: str
    message_type: str
    sender: str
    posted_at: str | None
    state: str = UNREAD
    due_at: str | None = None

    @property
    def needs_action(self) -> bool:
        return self.message_type in INTERRUPT_TYPES and self.state != RESOLVED


def _overdue(row, *, now) -> bool:
    """Whether ``row`` has reached or passed its escalation deadline.

    An unanswered interrupt carrying an explicit ``due_at`` is overdue at or
    past that instant; one with no declared deadline falls back to the
    ``STALE_INTERRUPT_AFTER`` window measured from its own ``posted_at``, so
    the same cutoff that used to soften the row now escalates it."""
    if not row.needs_action:
        return False
    if row.due_at:
        try:
            due = _utc(datetime.fromisoformat(str(row.due_at).replace("Z", "+00:00")))
        except ValueError:
            return False
        return _utc(now) >= due
    age = _age(row.posted_at, now=now)
    return age is not None and age >= STALE_INTERRUPT_AFTER


def _answered_ids(messages) -> set:
    """The message ids a later comment **resolves** (links the ask via ``reply_to``).

    A ``REQUEST`` is resolved only by a posted comment whose type is a
    resolution (:data:`otto.packs.boards.comms.RESOLUTION_MESSAGE_TYPES`:
    ``ANSWER``/``DECISION``/``RULING``/``NACK``) and which names it. That link is
    the board's own record of a resolution, so it survives a deleted store. An
    ``ACK``/``NOTE``/``STATUS`` carrying a ``reply_to`` only acknowledges receipt
    or reports progress and never resolves the ask -- counting it would let the
    very chatter this inbox watches for close a live interrupt."""
    return {message.reply_to for message, _created in messages
            if message.reply_to
            and getattr(message, "message_type", None) in RESOLUTION_MESSAGE_TYPES}


def project_inbox(messages, store, *, role: str, session: str, generation: int,
                  now=None, reply_windows: Mapping[str, str] | None = None
                  ) -> list[InboxRow]:
    """Rebuild the Turn-1 inbox from the board alone, overlaying the local cache.

    ``messages`` is the transport's own ``(BoardMessage, created_at)`` stream, as
    :func:`otto.packs.boards.boards.read_messages` returns it.  Every message addressed to
    ``role`` (or ``all``) and to ``session`` (or a broadcast) becomes a row; its
    state is the board's own truth -- a message a *resolution* links is
    ``resolved`` -- with the local ``hosts.json`` row used only as the cache for
    the ``acknowledged`` step the board does not itself record. A row the board
    resolves (or that the local store already resolved) is **dropped**: resolved
    mail is history, not open mail, and rendering it would re-open a closed ask.

    ``reply_windows`` maps a declared line name to its ``reply_within`` window
    (the config's own ``[[lines]]`` declarations). When given, each row's
    ``due_at`` is the ask's **own** deadline -- ``posted_at + reply_within``,
    derived by :func:`otto.packs.boards.comms.reply_deadline` from the authoritative posted
    timestamp, never a local clock -- so :func:`_overdue` and :func:`render_inbox`
    escalate an unanswered interrupt at its declared deadline rather than falling
    back to the generic stale window. A message whose ``@line`` is unknown, or a
    caller that passes no windows, leaves ``due_at`` ``None`` and the row falls
    back to :data:`STALE_INTERRUPT_AFTER`.

    The store is a disposable projection, never the truth: deleting it mid-run
    loses no ask (every ask comes from the board) and no resolution (a resolution
    is a posted answer).  The next read rebuilds every ``unread ->
    acknowledged -> resolved`` row from the comments it was derived from."""
    answered = _answered_ids(messages)
    windows = reply_windows or {}
    rows: list[InboxRow] = []
    for message, created in messages:
        if message.to_role not in (role, "all"):
            continue
        if message.to_session is not None and message.to_session != session:
            continue
        cached = read_row(store, message.message_id, generation)
        state = RESOLVED if message.message_id in answered else cached.state
        if state == RESOLVED:
            continue
        line_name, _decision = parse_witness(getattr(message, "body", "") or "")
        window = windows.get(line_name) if line_name else None
        due_at = reply_deadline(created, window) if (window and created) else None
        rows.append(InboxRow(message_id=message.message_id,
                             message_type=message.message_type,
                             sender=message.from_role, posted_at=created,
                             state=state, due_at=due_at))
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


def _age_seconds(posted_at, *, now):
    """Whole seconds of age, or ``None``; the one ordering key's raw value."""
    age = _age(posted_at, now=now)
    return None if age is None else int(age.total_seconds())


def render_inbox(rows, *, board_url: str, readable: bool = True, now=None) -> str:
    """Render the Turn-1 inbox at the top of the envelope layer.

    Ordering is **overdue first, then oldest first**: overdue rows (an
    unanswered interrupt at or past its deadline) come before new ones, and
    within each group the oldest ``posted_at`` comes first. The order is a
    function of the row's own deadline and timestamp only -- it is deliberately
    **never** the transport ``message_id``, whose UUID order is unrelated to age
    and would let a new alarm hide behind a stale one.

    Exactly one line when empty; at most ``INBOX_LIMIT`` rows with overflow named
    (``+N more: otto comms --all``); the age on every row. An unanswered
    interrupt at or past its deadline is escalated **louder** (``⚠ OVERDUE``),
    never softened: the old ``verify still true`` phrasing is gone, because
    telling a reader to doubt a live alarm is exactly how a real one is missed.
    A distinct ``could not read <board>`` line (never an empty inbox) renders
    when the board could not be read; and one raw board URL still prints when
    ``otto comms`` itself fails."""
    if not readable:
        return (f"**Inbox** — could not read {board_url}\n"
                f"_(raw board: {board_url})_\n")
    # Overdue first, then oldest first; ``_age_seconds`` is ``None`` for an
    # unreadable timestamp, which sorts last within its group (never a UUID).
    ordered = sorted(
        rows,
        key=lambda row: (not _overdue(row, now=now),
                         -(_age_seconds(row.posted_at, now=now) or 0),
                         not row.needs_action))
    lines = [f"**Inbox** — {len(ordered)} open message(s)" if ordered
             else "**Inbox** — no open mail"]
    for row in ordered[:INBOX_LIMIT]:
        age = _age(row.posted_at, now=now)
        detail = f"age {int(age.total_seconds())}s" if age is not None else "age unknown"
        if _overdue(row, now=now):
            due = f" (due {row.due_at})" if row.due_at else ""
            lines.append(f"  - ⚠ OVERDUE `{row.message_id}` {row.message_type} from "
                         f"`{row.sender}` [{row.state}] — {detail}{due}; escalate now")
        else:
            lines.append(f"  - `{row.message_id}` {row.message_type} from "
                         f"`{row.sender}` [{row.state}] — {detail}")
    overflow = len(ordered) - INBOX_LIMIT
    if overflow > 0:
        lines.append(f"  - +{overflow} more: otto comms --all")
    lines.append(f"  - raw board: {board_url}")
    return "\n".join(lines) + "\n"


def inbox_view(messages, store, *, role: str, session: str, generation: int,
               board_url: str, now=None, reply_windows: Mapping[str, str] | None = None
               ) -> str:
    """The Turn-1 inbox block for one role, from the board read and the store.

    The one entrypoint a caller needs: it :func:`project_inbox`\\ s the live
    ``(BoardMessage, created_at)`` stream -- dropping resolved mail, overlaying
    the disposable ``hosts.json`` cache and deriving each ask's own ``due_at``
    from ``reply_windows`` -- and :func:`render_inbox`\\ s the result (overdue
    first, then oldest). It is what the brief, the wake prompt builder and
    ``otto comms inbox`` all call, so the projection is never dead code and never
    re-derived at a second call site."""
    rows = project_inbox(messages, store, role=role, session=session,
                         generation=generation, now=now, reply_windows=reply_windows)
    return render_inbox(rows, board_url=board_url, now=now)


# --------------------------------------------------------------------------- #
# CL-5: the read-only discovery selector -- a query, never a subscription.
# --------------------------------------------------------------------------- #

class IntakeError(ValueError):
    """A discovery selection refused before it returns anything, naming why."""


@dataclass(frozen=True)
class DiscoveredIssue:
    """One issue as the transport observed it, read-only.

    ``repo_id`` is the immutable identity a selector resolves by; ``repo`` is
    only what a reader is shown, so a rename or a name reused by another
    repository moves nothing.  A discovered issue carries discovery facts and
    nothing else: no cursor, no ACK, no wake decision and no approval.
    """

    repo_id: int
    repo: str
    number: int
    labels: tuple[str, ...] = ()


def _selector_facts(selector) -> tuple[str, str]:
    """One declared selector's ``(repo, label)``, or a refusal naming it."""
    if isinstance(selector, (tuple, list)) and len(selector) == 2:
        repo, label = selector
    else:
        repo, label = getattr(selector, "repo", None), getattr(selector, "label", None)
    if not isinstance(repo, str) or not REF_PATTERN.fullmatch(repo):
        raise IntakeError(f"selector names no repository ref: {selector!r}")
    if not isinstance(label, str) or not label.strip():
        raise IntakeError(f"selector names no label: {selector!r}")
    return repo, label


def _observed(issue) -> DiscoveredIssue:
    """One observed issue's immutable identity and labels, or a located refusal.

    An observation without an immutable ``repo_id``, without an issue number, or
    whose ``repo`` is not an ``owner/name`` ref is refused rather than admitted
    on its name alone.
    """
    def field(name, default=None):
        if isinstance(issue, Mapping):
            return issue.get(name, default)
        return getattr(issue, name, default)

    repo_id = field("repo_id")
    if type(repo_id) is not int or repo_id < 1:
        raise IntakeError(f"observed issue has no immutable repo_id: {issue!r}")
    repo = field("repo")
    if not isinstance(repo, str) or not REF_PATTERN.fullmatch(repo):
        raise IntakeError(f"observed issue names no repository ref: {issue!r}")
    number = field("number")
    if type(number) is not int or number < 1:
        raise IntakeError(f"observed issue has no issue number: {issue!r}")
    labels = field("labels", ())
    if (isinstance(labels, (str, bytes))
            or not isinstance(labels, (list, tuple, set, frozenset))):
        raise IntakeError(f"observed issue labels must be a collection: {issue!r}")
    return DiscoveredIssue(repo_id=repo_id, repo=repo, number=number,
                           labels=tuple(labels))


def resolve_intake(selector, *, repositories) -> int:
    """The immutable ``repo_id`` a declared selector names.

    ``repositories`` is the transport's observed read-only ``repo -> repo_id``
    directory (``CT-3``/``CT-7`` own it and its cursor; this module only reads
    it).  A name the directory does not resolve to a positive id is **refused**,
    never matched by name alone: a selector that cannot name an immutable
    identity discovers nothing rather than guessing at one.
    """
    repo, _label = _selector_facts(selector)
    if not isinstance(repositories, Mapping):
        raise IntakeError("repositories must be a repo -> repo_id mapping")
    found = repositories.get(repo)
    if type(found) is not int or found < 1:
        raise IntakeError(
            f"selector names repository {repo!r}, which resolves to no immutable "
            "repo_id in the directory")
    return found


def discover_intake(selectors, issues, *, repositories) -> list[DiscoveredIssue]:
    """The issues an assignment's read-only selectors discover, in observed order.

    A row is a *query*, never a subscription: the selection resolves each
    selector's immutable ``repo_id`` and keeps an observed issue only when its
    ``repo_id`` is that resolved identity **and** it carries the row's label, so
    a name that merely matches, another repository's ``#N`` and an issue the
    directory cannot place are all isolated rather than admitted.  Labels are
    matched exactly.  Identical rows are deduplicated, so a row declared twice
    selects its issues once.

    Discovery is read-only in the strong sense: it moves no lifecycle row, writes
    no store, and its result carries no cursor, ACK, wake decision or approval --
    it can neither wake a session nor approve anything.  The selection is a pure
    function of ``selectors``, ``issues`` and ``repositories``.
    """
    resolved: list[tuple[int, str]] = []
    for selector in selectors:
        _repo, label = _selector_facts(selector)
        target = (resolve_intake(selector, repositories=repositories), label)
        if target not in resolved:
            resolved.append(target)
    discovered: list[DiscoveredIssue] = []
    for issue in issues:
        facts = _observed(issue)
        for repo_id, label in resolved:
            if facts.repo_id == repo_id and label in facts.labels:
                discovered.append(facts)
                break
    return discovered


def activate() -> None:
    """Hand the turn-1 inbox renderers to :mod:`otto.views`.

    §2 forbids a pack importing a *sibling* pack: the inbox block is rendered
    for ``otto.runtime.brief``, which is the ``runtime`` pack, so the engine
    carries the seam between the two.  Importing this module registers nothing:
    the composition root calls this once the boards pack is in the effective
    PK-S selection (``otto.bootstrap.composition.compose_boards``).
    """
    from ...views import register_inbox_view
    register_inbox_view(inbox_view, render_inbox)
