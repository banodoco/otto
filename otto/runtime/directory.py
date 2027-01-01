"""HC-4b.6/HC-3 -- the one generated Contact Directory the Hub app renders.

A contact list is not an authority and must not become one.  Otto already knows
five separate things about a role, and each has exactly one source:

* **who exists and where they are reached** -- the declared CL-4a comms lines,
  projected from ``[bindings.<assignment>]`` (``otto.runtime.schedules``), or the
  Hub's own channel records;
* **who holds the role now** -- the accepted assignment for that role;
* **is that still the board** -- the verified continuation chain read from GitHub
  (``otto.core.board_reader``), so a handoff is followed to the current board and
  a closed board is refused instead of posted to;
* **are they awake** -- a timestamped, *redacted* observation the personal relay
  publishes (never ``ledger.sqlite3``, which belongs to one local controller);
* **who is appointed, and may they act** -- the one read-only appointment
  projection (:mod:`otto.runtime.appointments`, AP-2/RS1.10), read as its own
  published document.  Where it is supplied, its row for a role *is* the
  contact's holder, reason, permission and cleanup: the directory consumes
  ``appointments``/``ROW_FIELDS``/``SCHEMA`` and re-derives none of those rules
  (RS1.10).

:func:`build_directory` joins the first, second and fourth of those (the declared
address, exactly as before); :func:`resolve_contacts` is the **one** resolver and
joins all four, keyed by ``(repo, root_board, run, role)`` (D7); the fifth arrives
as ``appointments=`` -- the projection's own document -- on either.  All produce
the same pinned document the Hub app consumes, so the app only renders what Otto
generated and never infers a contact from Markdown:

.. code-block:: json

    {"version": 2, "generated_at": "<iso>", "contacts": [
      {"id": "...", "kind": "chairman|initiative|release_lead|lane|project",
       "role": "...", "parent": "..." | null, "repo": "owner/name" | null,
       "root_board": "owner/name#N" | null, "run": "..." | null,
       "board": "owner/name#N" | null, "holder": "..." | null, "vacant": true,
       "address_valid": true, "address_error": null, "appointment": null | {...},
       "liveness": {"state": "awake|asleep|unknown", "last_seen_at": "<iso>" | null}}]}

``(repo, root_board, run, role)`` -- :func:`contact_key` -- is one conversation.
``root_board`` is the verified root of the board's continuation chain and
``board`` the current segment a message is posted to; one row means the board is
its own root.  One role may hold several conversations (simultaneous releases),
so ``id`` is the role's label, never its identity.

``appointment`` is the appointment projection's own row, published verbatim
(RS1.10): its slot is the identity, its ``reason``/``permission``/``cleanup``/
``next_action`` are the projection's own words, and its restricted identifiers
are already opaque references (RS1.6).  Where a projection row is read, the
contact's ``holder`` is that row's custody claimant -- the current holder, again
opaque -- so a credential-shaped claimant is never published by this path.

Address and liveness are separate questions.  A **vacant** role is visible (not
deleted) and an **asleep** holder is still sendable -- the app says "will wake".
Only an invalid, closed, unverified or conflicting *address* blocks Send, so
:func:`sendable` reads ``address_valid`` and nothing else.

**Precedence, conflict and refusal (D7, D10).**  A live accepted assignment beats
a summary that may lag, fact by fact; two sources of *equal* standing that
disagree are competing routes, so the contact is listed with
``address_valid: false`` and Send disabled rather than one route being guessed.
A row that names no run, a board that cannot be verified within the reader's own
bound, an unknown kind or state, and an unparseable channel document are all
refused -- never a partial, sendable contact.  Standard library plus
``otto.core.board_reader`` only.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from ..core.board_reader import BoardReadError, resolve_plan_segments

#: The directory document's schema, refused when it is anything else.  Version 2
#: adds the ``run`` and ``root_board`` components of the D7 conversation key.
VERSION = 2

#: The contact kinds, in the order the app groups them.  ``kind`` is explicit --
#: never inferred from a role name or a ``roles/*.md`` scope -- so a role classed
#: ``project`` with no manager is a visible vacancy, not a disabled contact.
KINDS = ("chairman", "initiative", "release_lead", "lane", "project")

#: The three liveness states.  ``unknown`` is a real answer, never a guess.
LIVENESS_STATES = ("awake", "asleep", "unknown")

#: The relay's redacted liveness snapshot schema and version.
LIVENESS_VERSION = 1

#: HC-3: the two states one source row can be in, most authoritative first.  An
#: ``accepted`` row is a live accepted assignment; a ``summary`` row is a channel
#: record or workspace summary that may lag.
STATE_ACCEPTED = "accepted"
STATE_SUMMARY = "summary"
STATES = (STATE_ACCEPTED, STATE_SUMMARY)

#: The exact field set of one contact and one liveness record.
#: ``appointment`` is the one appointment projection's own row for the contact's role
#: (RS1.10), or ``None`` when no projection was read or it names no such role: the
#: document is version 2 either way, and the key is present in every contact so a
#: reader never has to guess whether a holder fact was looked for.
CONTACT_FIELDS = frozenset({"id", "kind", "role", "parent", "repo", "root_board", "run",
                            "board", "holder", "vacant", "address_valid", "address_error",
                            "appointment", "liveness"})
LIVENESS_FIELDS = frozenset({"state", "last_seen_at"})
DOCUMENT_FIELDS = frozenset({"version", "generated_at", "contacts"})
SNAPSHOT_FIELDS = frozenset({"version", "published_at", "roles"})

#: HC-3: the Hub's channel-record document -- the pinned shape of the records a
#: resolver is handed.  A record is a portfolio contact the Hub already keeps; its
#: ``state`` says whether it is live or a summary that may lag, and it carries no
#: prose, so nothing here can be mistaken for an instruction.
CHANNEL_VERSION = 1
CHANNEL_DOCUMENT_FIELDS = frozenset({"version", "channels"})
CHANNEL_FIELDS = frozenset({"channel", "role", "kind", "parent", "repo", "board",
                            "run", "state", "holder"})


class DirectoryRefused(ValueError):
    """A directory or snapshot the evidence does not authorise.  Nothing follows it."""


@dataclass(frozen=True)
class Liveness:
    """One role's redacted liveness: its state, last observation and open asks."""

    state: str = "unknown"
    last_seen_at: str | None = None
    open_asks: int = 0

    def __post_init__(self) -> None:
        if self.state not in LIVENESS_STATES:
            raise DirectoryRefused(
                f"unknown liveness state {self.state!r}; expected one of "
                + ", ".join(LIVENESS_STATES))

    def to_dict(self) -> dict[str, Any]:
        return {"state": self.state, "last_seen_at": self.last_seen_at}


@dataclass(frozen=True)
class Assignment:
    """One source row a contact is derived from: the role, its holder and its place.

    A row is an **accepted assignment** (authoritative) or a declared channel
    record/binding (a summary that may lag); which one it is, is ``state``.  A
    field a row does not declare is ``None``, so precedence can tell "this source
    says nothing about the run" apart from "this source says the run is ``x``".
    """

    role: str
    holder: str | None = None
    assignment: str = ""
    kind: str | None = None
    parent: str | None = None
    board: str | None = None
    repo: str | None = None
    #: HC-3: the run this row is reached in -- the third component of the D7 key.
    run: str | None = None
    #: HC-3: :data:`STATE_ACCEPTED` or :data:`STATE_SUMMARY`.
    state: str = STATE_ACCEPTED

    def __post_init__(self) -> None:
        if not str(self.role or "").strip():
            raise DirectoryRefused("a contact source must name a role")
        if self.kind is not None and self.kind not in KINDS:
            raise DirectoryRefused(
                f"unknown contact kind {self.kind!r}; expected one of " + ", ".join(KINDS))
        if self.state not in STATES:
            raise DirectoryRefused(
                f"unknown contact state {self.state!r}; expected one of " + ", ".join(STATES))


def parse_channel_records(data: Any) -> list[dict[str, Any]]:
    """Read the Hub's channel-record document into rows, or refuse (fail closed).

    The document is ``{"version": 1, "channels": [record, ...]}``.  Every record
    names the ``channel`` it is and the ``role`` it reaches and may declare the
    ``kind``, ``parent``, ``repo``, ``board``, ``run``, ``state`` and ``holder``
    the Hub last knew -- no prose, so a record can never smuggle an instruction
    into the directory.  An unexpected key, version, kind, state or field type
    refuses the whole document rather than half-reading it.
    """
    if not isinstance(data, Mapping):
        raise DirectoryRefused("a channel document must be a mapping")
    unknown = sorted(set(data) - CHANNEL_DOCUMENT_FIELDS)
    if unknown:
        raise DirectoryRefused("the channel document carries unexpected keys: "
                               + ", ".join(unknown))
    if data.get("version") != CHANNEL_VERSION:
        raise DirectoryRefused(f"unsupported channel document version "
                               f"{data.get('version')!r}; expected {CHANNEL_VERSION}")
    channels = data.get("channels")
    if not isinstance(channels, list):
        raise DirectoryRefused("a channel document's channels must be a list")
    rows: list[dict[str, Any]] = []
    for record in channels:
        if not isinstance(record, Mapping):
            raise DirectoryRefused("a channel record must be a mapping")
        extra = sorted(set(record) - CHANNEL_FIELDS)
        if extra:
            raise DirectoryRefused("a channel record carries unexpected keys: "
                                   + ", ".join(extra))
        missing = [name for name in ("channel", "role") if not _text(record.get(name))]
        if missing:
            raise DirectoryRefused("a channel record must name " + " and ".join(missing))
        for name, vocabulary in (("kind", KINDS), ("state", STATES)):
            if record.get(name) is not None and _text(record.get(name)) not in vocabulary:
                raise DirectoryRefused(
                    f"a channel record's {name} must be one of " + ", ".join(vocabulary))
        for name in ("parent", "repo", "board", "run", "holder", "kind", "state"):
            value = record.get(name)
            if value is not None and not isinstance(value, str):
                raise DirectoryRefused(
                    f"a channel record's {name} must be a string or null")
        row = {name: _text(record.get(name)) for name in CHANNEL_FIELDS}
        row["role"] = _text(record["role"])
        row["state"] = _text(record.get("state")) or STATE_SUMMARY
        rows.append(row)
    return rows


def parse_liveness_snapshot(data: Any) -> dict[str, Liveness]:
    """Read the relay's redacted snapshot into ``{role_id: Liveness}``, or refuse.

    Zero secrets, zero transcripts: only ``state``, ``last_seen_at`` and
    ``open_asks`` per role, validated against the pinned schema so a newer or
    malformed snapshot is refused rather than half-believed.
    """
    if not isinstance(data, Mapping):
        raise DirectoryRefused("a liveness snapshot must be a mapping")
    unknown = sorted(set(data) - SNAPSHOT_FIELDS)
    if unknown:
        raise DirectoryRefused("a liveness snapshot carries unexpected keys: "
                               + ", ".join(unknown))
    if data.get("version") != LIVENESS_VERSION:
        raise DirectoryRefused(f"unsupported liveness snapshot version "
                               f"{data.get('version')!r}; expected {LIVENESS_VERSION}")
    roles = data.get("roles") or {}
    if not isinstance(roles, Mapping):
        raise DirectoryRefused("a liveness snapshot's roles must be a mapping")
    parsed: dict[str, Liveness] = {}
    for role_id, record in roles.items():
        if not isinstance(record, Mapping):
            raise DirectoryRefused(f"liveness for {role_id!r} must be a mapping")
        extra = sorted(set(record) - (LIVENESS_FIELDS | {"open_asks"}))
        if extra:
            raise DirectoryRefused(f"liveness for {role_id!r} carries unexpected keys: "
                                   + ", ".join(extra))
        state = str(record.get("state") or "unknown")
        last_seen = record.get("last_seen_at")
        open_asks = record.get("open_asks") or 0
        if type(open_asks) is not int or open_asks < 0:
            raise DirectoryRefused(f"open_asks for {role_id!r} must be a non-negative integer")
        parsed[str(role_id)] = Liveness(
            state=state,
            last_seen_at=None if last_seen is None else str(last_seen),
            open_asks=open_asks)
    return parsed


def _row_value(row: Any, name: str) -> Any:
    if isinstance(row, Mapping):
        return row.get(name)
    return getattr(row, name, None)


def _text(value: Any) -> str | None:
    """One declared name: its stripped text, or ``None`` when it is not one."""
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _source(row: Any, *, state: str) -> Assignment:
    """Normalise one row (a mapping or an object) into an :class:`Assignment`.

    ``state`` is the row's own default -- a channel record is a summary, an
    accepted assignment is authoritative -- and a row may declare its own.
    """
    declared = _row_value(row, "state")
    return Assignment(
        role=_text(_row_value(row, "role")) or "",
        holder=_text(_row_value(row, "holder")),
        assignment=str(_row_value(row, "assignment") or ""),
        kind=_text(_row_value(row, "kind")),
        parent=_text(_row_value(row, "parent")),
        board=_row_value(row, "board"),
        repo=_text(_row_value(row, "repo")),
        run=_text(_row_value(row, "run")),
        state=state if declared is None else str(declared))


#: The one shape a contact's board may take: strict ``owner/repo#issue``.
#:
#: The owner and repo are single nonempty path segments (``[A-Za-z0-9._-]``
#: each, starting alphanumeric) and the issue is a positive integer with no
#: leading zero.  This is the same shape a :class:`otto.wake.WakeRoute` enforces,
#: so a directory entry and a route never disagree about what a board is.
_BOARD = re.compile(r"^(?P<repository>[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+)"
                    r"#(?P<issue>[1-9][0-9]*)$")


def _address(role: str, board: Any) -> tuple[bool, str | None, str | None]:
    """The address validity of one contact: ``(valid, error, repo)``.

    Only the *address* is judged here -- a missing or malformed board, or a
    conflicting one for the same role.  Liveness is never consulted, so a role
    whose holder is asleep is still sendable.

    The board must be a strict ``owner/repo#issue``: exactly one ``#``, exactly
    one ``/`` in the repository part, and a positive integer issue.  An arbitrary
    string that merely contains ``/`` (a path, a URL, a ``../`` traversal or a
    third path segment) is refused, so an address can never be smuggled through
    as a repository or an issue.
    """
    if not role:
        return False, "the contact names no role", None
    if not isinstance(board, str) or not board.strip():
        return False, "the contact declares no reachable board", None
    value = board.strip()
    match = _BOARD.match(value)
    if match is None:
        return False, f"the board {value!r} is not an owner/repo#issue link", None
    return True, None, match.group("repository")


def _board_parts(board: Any) -> tuple[str, int] | None:
    """The ``(repository, issue)`` a declared board names, or ``None``."""
    if not isinstance(board, str):
        return None
    match = _BOARD.match(board.strip())
    if match is None:
        return None
    return match.group("repository"), int(match.group("issue"))


def _declared(rows: Iterable[Assignment], name: str, *,
              fallback: bool = True) -> tuple[Any, list[Any]]:
    """One routing fact, from the most authoritative rows that declare it.

    Returns ``(value, rivals)``: the value the highest-precedence state declares,
    and -- when that state is itself divided -- the values that compete, which is a
    conflict rather than a guess.  With ``fallback`` a state that declares nothing
    defers to the next one down, so a live accepted assignment that names no board
    still reaches the declared route.  The holder is read without fallback: a stale
    summary may not appoint a holder the live source did not.
    """
    for state in STATES:
        group = [row for row in rows if row.state == state]
        if not group:
            continue
        values: list[Any] = []
        for row in group:
            value = getattr(row, name)
            if value in (None, ""):
                continue
            if value not in values:
                values.append(value)
        if len(values) > 1:
            return None, values
        if values:
            return values[0], []
        if not fallback:
            return None, []
    return None, []


def _conflict(role: str, name: str, rivals: list[Any]) -> str:
    """The routing-unavailable message for one divided fact."""
    if name == "board":
        return (f"role {role!r} is bound to {len(rivals)} boards; "
                "a conflicting address blocks Send")
    if name == "appointment":
        # The rivals are slots, and a slot names a live scope: it is never echoed
        # here, because a slot of unread provenance can carry a private value.
        return (f"role {role!r} is appointed in {len(rivals)} scopes at once; "
                "competing appointments block Send until one of them is reconciled")
    return (f"role {role!r} has {len(rivals)} competing {name} values; routing is "
            "unavailable until one source is retracted")


# --------------------------------------------------------------------------- #
# the appointment projection this directory consumes (RS1.10)
# --------------------------------------------------------------------------- #
def _projection():
    """The one appointment projection module, imported where it is read.

    The directory consumes ``otto.runtime.appointments``' published document -- its
    ``SCHEMA``, ``VERSION`` and ``ROW_FIELDS`` -- so a holder, a permission or a
    cleanup fact has exactly one home and no rule is re-implemented here (RS1.10).
    """
    from . import appointments as module
    return module


def _read_appointment(row: Any) -> dict[str, Any]:
    """One projection row, exactly as the projection published it, or refuse.

    The row must **be** the projection's own field set (``ROW_FIELDS``): anything else
    is another reader's document, and half-reading it would invent a fact -- a row
    that names only a ``slot`` says nothing about a holder, a permission or a cleanup
    fact, and this reader never fills one in.  The refusal names no key and no value
    -- either can be a private identifier (RS1.6).
    """
    if not isinstance(row, Mapping):
        raise DirectoryRefused("an appointment projection row must be a mapping")
    if set(row) != _projection().ROW_FIELDS:
        raise DirectoryRefused("an appointment row is not the projection's own field "
                               "set; this directory reads one projection, not another")
    return dict(row)


def appointment_rows(payload: Any) -> list[dict[str, Any]]:
    """The rows of one appointment projection document, or refuse (fail closed).

    ``payload`` is exactly what
    :func:`otto.runtime.appointments.list_appointments` published: this reader
    accepts the projection's own document and nothing that merely resembles it, so a
    holder, a permission or a cleanup rule is never re-derived from raw state here
    (RS1.10).
    """
    module = _projection()
    if not isinstance(payload, Mapping):
        raise DirectoryRefused("an appointment projection must be a mapping")
    if payload.get("schema") != module.SCHEMA or payload.get("version") != module.VERSION:
        raise DirectoryRefused("the appointment projection is not a " + module.SCHEMA
                               + " document")
    rows = payload.get("appointments")
    if not isinstance(rows, list):
        raise DirectoryRefused("an appointment projection's appointments must be a list")
    return [_read_appointment(row) for row in rows]


def _assignment_of(row: Mapping[str, Any]) -> Mapping[str, Any]:
    """One projection row's own assignment component, or an empty mapping."""
    block = row.get("assignment")
    return block if isinstance(block, Mapping) else {}


def _appointment_for(role: str, run: str | None,
                     rows: Iterable[Mapping[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    """``(row, rivals)``: the projection row that answers for one conversation.

    A row answers for the role it assigns.  A conversation that names a run is
    answered only by the row whose scope *is* that run, so a role reached in two
    releases keeps the appointment of its own release and never adopts another's:
    a row appointed in another scope is a different appointment, not a fallback,
    and with no row of its own the conversation is unanswered.  Two rows for one
    role and scope are competing appointments: neither is chosen, and both are
    named as the conflict (RS1.1).
    """
    named = [row for row in rows if _assignment_of(row).get("role") == role]
    if run:
        named = [row for row in named if _assignment_of(row).get("scope") == run]
    if len(named) == 1:
        return dict(named[0]), []
    if not named:
        return None, []
    return None, [str(row.get("slot") or "") for row in named]


def _appointment_holder(row: Mapping[str, Any]) -> str | None:
    """The current holder one projection row publishes, opaquely.

    Custody is the holder (RS1.2): an appointment alone installs none, and the
    claimant the projection publishes is already an opaque reference (RS1.6).
    """
    custody = row.get("custody")
    if not isinstance(custody, Mapping):
        return None
    claimant = custody.get("claimant")
    return str(claimant) if claimant else None


def _github_route(reader: Any, *, repository: str, issue: int,
                  run: str) -> tuple[str | None, str | None, str | None]:
    """Follow a declared board's verified continuation chain to the current board.

    Returns ``(current board, root board, error)``.  The walk is the board reader's
    own (:func:`otto.core.board_reader.resolve_plan_segments`), so it is bounded by
    that reader's cap and refuses -- a cycle, an unverifiable link, a chain at the
    cap, a page it cannot read -- rather than looping or truncating.  A current
    segment that is not open is a closed board: routing is unavailable, never a
    post to a closed issue, and ``root`` is still reported for the record.
    """
    try:
        segments = resolve_plan_segments(reader, repository=repository, root_issue=issue,
                                         run=run)
    except BoardReadError as exc:
        return None, None, (f"the current board for {repository}#{issue} could not be "
                            f"verified: {exc}")
    number, current = segments[-1]
    root = f"{repository}#{segments[0][0]}"
    state = current.get("state")
    if state != "open":
        return None, root, (f"the board {repository}#{number} is not open "
                            f"(state {state!r}); routing is unavailable")
    return f"{repository}#{number}", root, None


def _slots(rows: Iterable[Assignment]) -> list[list[Assignment]]:
    """Group rows into routing slots: one role, in one run.

    Rows that name one role declare one conversation unless they name different
    runs -- simultaneous releases are their own conversations, each with its own
    board.  A row that names no run joins the single run its role declares; where a
    role declares several runs, a run-less row cannot be placed, so it keeps its own
    slot, which :func:`_contact` then refuses rather than guessing which release it
    belongs to.
    """
    groups: dict[str, list[Assignment]] = {}
    for row in rows:
        groups.setdefault(row.role, []).append(row)
    slots: list[list[Assignment]] = []
    for members in groups.values():
        runs = [run for run in dict.fromkeys(row.run for row in members) if run]
        if len(runs) < 2:
            slots.append(members)
            continue
        for run in runs:
            slots.append([row for row in members if row.run == run])
        loose = [row for row in members if row.run is None]
        if loose:
            slots.append(loose)
    return slots


def _contact(rows: list[Assignment], *, seen: Mapping[str, Liveness],
             boards: Any = None,
             appointments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """One conversation: every row that claims it, joined into one contact."""
    role = rows[0].role
    board, board_rivals = _declared(rows, "board")
    declared_repo, repo_rivals = _declared(rows, "repo")
    parent, parent_rivals = _declared(rows, "parent")
    kind, kind_rivals = _declared(rows, "kind")
    holder, holder_rivals = _declared(rows, "holder", fallback=False)
    run, run_rivals = _declared(rows, "run")
    appointment, appointment_rivals = ((None, []) if appointments is None
                                       else _appointment_for(role, run, appointments))
    if appointment is not None:
        # The projection is the one holder authority where it speaks: its row is
        # published as it stands, and the holder it names (custody, opaquely) beats
        # a declared row -- a binding is not an appointment (RS1.10).
        holder, holder_rivals = _appointment_holder(appointment), []
    valid, error, board_repo = _address(role, board)
    for name, rivals in (("board", board_rivals), ("repo", repo_rivals), ("run", run_rivals),
                         ("parent", parent_rivals), ("kind", kind_rivals),
                         ("holder", holder_rivals), ("appointment", appointment_rivals)):
        if rivals:
            valid, error = False, _conflict(role, name, rivals)
            break
    repo = declared_repo or board_repo
    if valid and declared_repo and board_repo and declared_repo != board_repo:
        valid, error = False, (f"role {role!r} declares repository {declared_repo!r} but "
                               f"its board {board!r} lives in {board_repo!r}")
    root_board = board
    if valid and boards is not None:
        repository, issue = _board_parts(board)
        if run is None:
            valid, error = False, f"role {role!r} names no run; the route cannot be resolved"
        else:
            current, root, failure = _github_route(boards, repository=repository,
                                                   issue=issue, run=run)
            if failure:
                valid, error = False, failure
            else:
                board, root_board = current, root
    return {
        "id": role,
        "kind": kind or "lane",
        "role": role,
        "parent": parent,
        "repo": repo,
        "root_board": root_board,
        "run": run,
        "board": board,
        "holder": holder,
        "vacant": holder is None,
        "address_valid": bool(valid),
        "address_error": error,
        "appointment": appointment,
        "liveness": (seen.get(role) or Liveness()).to_dict(),
    }


#: The one sentinel that means *no appointment projection was supplied* (RS1.10).
#: It is deliberately not ``None``: a caller that hands this reader a document --
#: ``None`` among them -- gets the projection's own contract or a typed refusal,
#: never a silent empty join that would look like "this role is unappointed".
NO_PROJECTION = object()


def _directory(rows: Iterable[Assignment], *, liveness: Mapping[str, Liveness] | None = None,
               generated_at: str | None = None, boards: Any = None,
               appointments: Any = NO_PROJECTION) -> dict[str, Any]:
    """The one join: normalised rows -> the pinned directory document."""
    generated_at = generated_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    seen = dict(liveness or {})
    read = None if appointments is NO_PROJECTION else appointment_rows(appointments)
    contacts = [_contact(slot, seen=seen, boards=boards, appointments=read) for slot in _slots(rows)]
    contacts.sort(key=lambda contact: (KINDS.index(contact["kind"]), contact["role"],
                                       contact["run"] or "", contact["root_board"] or ""))
    return {"version": VERSION, "generated_at": generated_at, "contacts": contacts}


def contact_key(contact: Mapping[str, Any]) -> tuple[str | None, str | None, str | None, str]:
    """One contact's conversation identity, D7's ``(repo, root_board, run, role)``."""
    return (contact.get("repo"), contact.get("root_board"), contact.get("run"),
            str(contact.get("role") or ""))


def build_directory(*, bindings: Iterable[Any] = (), assignments: Iterable[Any] = (),
                    liveness: Mapping[str, Liveness] | None = None,
                    generated_at: str | None = None,
                    appointments: Any = NO_PROJECTION) -> dict[str, Any]:
    """Join comms lines, accepted assignments and optional liveness into the contract.

    ``bindings`` is the CL-4a comms-line projection (rows or ``CommsBinding``s) --
    *who exists and where to reach them*; ``assignments`` is the accepted
    assignments -- *who holds the role now*; ``liveness`` is
    :func:`parse_liveness_snapshot`'s result, or ``None`` for an all-``unknown``
    directory.  A role with a binding but no accepted holder is **vacant** and stays
    visible; a role with a holder but no binding is still listed (its address may be
    valid via the assignment's own board).  Two bindings that give one role
    different boards are a **conflict** and mark the address invalid rather than
    picking one.  The address is the one declared here; :func:`resolve_contacts`
    additionally verifies it against the current GitHub board.

    ``appointments`` is the one appointment projection
    (:func:`otto.runtime.appointments.list_appointments`' payload, RS1.10).  Where
    it names a role, that row *is* the contact's holder, reason, permission and
    cleanup -- nothing about them is recomputed here -- and a role the projection
    lists in two scopes is a competing appointment that disables Send rather than
    one of them being chosen.  A role the projection does not name at all keeps the
    holder its declared rows give it, because the projection's silence about a role
    outside the appointment system proves nothing about it.

    Supplying nothing reads no projection (every contact carries ``appointment:
    null``); supplying anything that is not that one document -- ``None``, another
    schema, a row that is not the projection's own field set -- is a typed
    :class:`DirectoryRefused`, so a caller that means to hand over the projection can
    never be handed a silent empty join instead.
    """
    rows = [_source(binding, state=STATE_SUMMARY) for binding in bindings]
    rows += [_source(assignment, state=STATE_ACCEPTED) for assignment in assignments]
    return _directory(rows, liveness=liveness, generated_at=generated_at,
                      appointments=appointments)


def resolve_contacts(*, boards: Any, channels: Iterable[Any] = (),
                     assignments: Iterable[Any] = (),
                     liveness: Mapping[str, Liveness] | None = None,
                     generated_at: str | None = None,
                     appointments: Any = NO_PROJECTION) -> dict[str, Any]:
    """HC-3: the one resolver -- channel records, accepted assignments, current
    GitHub boards and observed reach, joined into the pinned directory contract.

    ``channels`` is the Hub's own channel records (rows, or
    :func:`parse_channel_records`' result) and is a **summary** that may lag;
    ``assignments`` is the accepted assignments and is **authoritative** -- a live
    accepted assignment beats a stale summary, fact by fact (D7).  ``boards`` is the
    injected board reader (``otto.core.board_reader.ConditionalBoardReader``-shaped)
    whose verified continuation chain decides the *current* board, ``liveness``
    is the relay's redacted snapshot and ``appointments`` is the one appointment
    projection (RS1.10, as :func:`build_directory` reads it).

    Each row that names one role and one run is one conversation, keyed
    ``(repo, root_board, run, role)``; rows that name different runs are different
    conversations (simultaneous releases).  A contact is sendable only when its
    address is well formed, its run resolves, every source of equal standing agrees
    on it and the current board is open -- otherwise it is listed with
    ``address_valid: false`` and Send disabled, never guessed.

    The only paginated read here is the board reader's own verified continuation
    walk, bounded by that reader's cap (D10); no comment page is ever read, so
    there is no unread count, presence or body search to get stale (D12).
    """
    if boards is None:
        raise DirectoryRefused("a contact resolver needs the board reader it joins GitHub with")
    rows = [_source(record, state=STATE_SUMMARY) for record in channels]
    rows += [_source(assignment, state=STATE_ACCEPTED) for assignment in assignments]
    return _directory(rows, liveness=liveness, generated_at=generated_at, boards=boards,
                      appointments=appointments)


def sendable(contact: Mapping[str, Any]) -> bool:
    """Whether one contact may be sent to: address validity only, never liveness."""
    return bool(contact.get("address_valid"))


def parse_directory(data: Any) -> dict[str, Any]:
    """Read a generated directory against its pinned schema, or refuse (fail closed)."""
    if not isinstance(data, Mapping):
        raise DirectoryRefused("a contact directory must be a mapping")
    unknown = sorted(set(data) - DOCUMENT_FIELDS)
    if unknown:
        raise DirectoryRefused("the contact directory carries unexpected keys: "
                               + ", ".join(unknown))
    if data.get("version") != VERSION:
        raise DirectoryRefused(f"unsupported contact directory version "
                               f"{data.get('version')!r}; expected {VERSION}")
    if not isinstance(data.get("generated_at"), str):
        raise DirectoryRefused("the contact directory needs a generated_at timestamp")
    contacts = data.get("contacts")
    if not isinstance(contacts, list):
        raise DirectoryRefused("the contact directory's contacts must be a list")
    for contact in contacts:
        if not isinstance(contact, Mapping) or set(contact) != CONTACT_FIELDS:
            raise DirectoryRefused("a contact is not exactly the pinned field set")
        if contact["kind"] not in KINDS:
            raise DirectoryRefused(f"unknown contact kind {contact['kind']!r}")
        run = contact["run"]
        if run is not None and (not isinstance(run, str) or not run.strip()):
            raise DirectoryRefused("a contact's run must be a nonempty string or null")
        root_board = contact["root_board"]
        if root_board is not None and _board_parts(root_board) is None:
            raise DirectoryRefused("a contact's root_board must be an owner/repo#issue link")
        seen = contact.get("liveness")
        if not isinstance(seen, Mapping) or set(seen) != LIVENESS_FIELDS:
            raise DirectoryRefused("a contact's liveness is not exactly "
                                   "{state, last_seen_at}")
        if seen["state"] not in LIVENESS_STATES:
            raise DirectoryRefused(f"unknown liveness state {seen['state']!r}")
        if contact["appointment"] is not None:
            _read_appointment(contact["appointment"])
    return data


def render_directory(directory: Mapping[str, Any]) -> str:
    """One text rendering of a generated directory: the app's own read, offline."""
    lines = [f"contact directory: {len(directory['contacts'])} contact(s)"]
    for contact in directory["contacts"]:
        holder = contact["holder"] or "vacant"
        state = contact["liveness"]["state"]
        flag = "" if contact["address_valid"] else f" [UNSENDABLE: {contact['address_error']}]"
        # The appointment's own reason, when a projection was read: the read a
        # contact list cannot show otherwise ("holding", "cleanup-pending", ...).
        reason = (contact.get("appointment") or {}).get("reason")
        lines.append(f"- {contact['kind']} {contact['role']} -> {holder} "
                     f"[{state}] {contact['board'] or 'no board'}{flag}"
                     + (f" ({reason})" if reason else ""))
    return "\n".join(lines) + "\n"


def directory_json(directory: Mapping[str, Any]) -> str:
    """The exact JSON the Hub app consumes, deterministically ordered."""
    return json.dumps(directory, sort_keys=True, indent=2) + "\n"
