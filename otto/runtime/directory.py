"""HC-4b.6 -- the one generated Contact Directory the Hub app renders.

A contact list is not an authority and must not become one.  Otto already knows
three separate things about a role, and each has exactly one source:

* **who exists and where they are reached** -- the declared CL-4a comms lines,
  projected from ``[bindings.<assignment>]`` (``otto.runtime.schedules``);
* **who holds the role now** -- the accepted assignment for that role;
* **are they awake** -- a timestamped, *redacted* observation the personal relay
  publishes (never ``ledger.sqlite3``, which belongs to one local controller).

:func:`build_directory` joins those three into the exact JSON contract the Hub app
consumes, so the app only renders what Otto generated and never infers a contact
from Markdown:

.. code-block:: json

    {"version": 1, "generated_at": "<iso>", "contacts": [
      {"id": "...", "kind": "chairman|initiative|release_lead|lane|project",
       "role": "...", "parent": "..." | null, "repo": "owner/name" | null,
       "board": "owner/name#N" | null, "holder": "..." | null, "vacant": true,
       "address_valid": true, "address_error": null,
       "liveness": {"state": "awake|asleep|unknown", "last_seen_at": "<iso>" | null}}]}

Address and liveness are separate questions.  A **vacant** role is visible (not
deleted) and an **asleep** holder is still sendable -- the app says "will wake".
Only an invalid, closed, unverified or conflicting *address* blocks Send, so
:func:`sendable` reads ``address_valid`` and nothing else.  Standard library only.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

#: The directory document's schema, refused when it is anything else.
VERSION = 1

#: The contact kinds, in the order the app groups them.  ``kind`` is explicit --
#: never inferred from a role name or a ``roles/*.md`` scope -- so a role classed
#: ``project`` with no manager is a visible vacancy, not a disabled contact.
KINDS = ("chairman", "initiative", "release_lead", "lane", "project")

#: The three liveness states.  ``unknown`` is a real answer, never a guess.
LIVENESS_STATES = ("awake", "asleep", "unknown")

#: The relay's redacted liveness snapshot schema and version.
LIVENESS_VERSION = 1

#: The exact field set of one contact and one liveness record.
CONTACT_FIELDS = frozenset({"id", "kind", "role", "parent", "repo", "board", "holder",
                            "vacant", "address_valid", "address_error", "liveness"})
LIVENESS_FIELDS = frozenset({"state", "last_seen_at"})
DOCUMENT_FIELDS = frozenset({"version", "generated_at", "contacts"})
SNAPSHOT_FIELDS = frozenset({"version", "published_at", "roles"})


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
    """One accepted assignment: the role it fills, who holds it and its place."""

    role: str
    holder: str | None = None
    assignment: str = ""
    kind: str = "lane"
    parent: str | None = None
    board: str | None = None
    repo: str | None = None

    def __post_init__(self) -> None:
        if not str(self.role or "").strip():
            raise DirectoryRefused("an assignment must name a role")
        if self.kind not in KINDS:
            raise DirectoryRefused(
                f"unknown contact kind {self.kind!r}; expected one of " + ", ".join(KINDS))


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


def _contact_kind(row: Any) -> str:
    kind = _row_value(row, "kind")
    return "lane" if kind is None else str(kind)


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


def build_directory(*, bindings: Iterable[Any] = (), assignments: Iterable[Any] = (),
                    liveness: Mapping[str, Liveness] | None = None,
                    generated_at: str | None = None) -> dict[str, Any]:
    """Join comms lines, accepted assignments and optional liveness into the contract.

    ``bindings`` is the CL-4a comms-line projection (rows or ``CommsBinding``s) --
    *who exists and where to reach them*; ``assignments`` is the accepted
    assignments -- *who holds the role now*; ``liveness`` is
    :func:`parse_liveness_snapshot`'s result, or ``None`` for an all-``unknown``
    directory.  A role with a binding but no accepted holder is **vacant** and stays
    visible; a role with a holder but no binding is still listed (its address may be
    valid via the assignment's own board).  Two bindings that give one role
    different boards are a **conflict** and mark the address invalid rather than
    picking one.
    """
    generated_at = generated_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    liveness = dict(liveness or {})

    holders: dict[str, Assignment] = {}
    for assignment in assignments:
        role = str(_row_value(assignment, "role") or "")
        if role:
            holders.setdefault(role, assignment)

    boards: dict[str, set[str]] = {}
    order: list[str] = []
    for binding in bindings:
        role = str(_row_value(binding, "role") or "")
        if not role:
            continue
        if role not in order:
            order.append(role)
        board = _row_value(binding, "board")
        boards.setdefault(role, set())
        if board:
            boards[role].add(str(board).strip())
    for role in holders:
        if role not in order:
            order.append(role)

    contacts: list[dict[str, Any]] = []
    for role in order:
        assignment = holders.get(role)
        declared = sorted(boards.get(role, ()))
        conflict = len(declared) > 1
        board = declared[0] if len(declared) == 1 else (None if conflict else
                                                        _row_value(assignment, "board"))
        kind = _contact_kind(assignment) if assignment is not None else "lane"
        repo_declared = _row_value(assignment, "repo") if assignment is not None else None
        valid, error, repo_from_board = _address(role, board)
        if conflict:
            valid, error = False, (f"role {role!r} is bound to {len(declared)} boards; "
                                   "a conflicting address blocks Send")
        repo = repo_from_board or (str(repo_declared) if repo_declared else None)
        holder = None if assignment is None else _row_value(assignment, "holder")
        holder = str(holder) if holder else None
        seen = liveness.get(role) or Liveness()
        contacts.append({
            "id": role,
            "kind": kind,
            "role": role,
            "parent": None if assignment is None or not _row_value(assignment, "parent")
            else str(_row_value(assignment, "parent")),
            "repo": repo,
            "board": board,
            "holder": holder,
            "vacant": holder is None,
            "address_valid": bool(valid),
            "address_error": error,
            "liveness": seen.to_dict(),
        })
    contacts.sort(key=lambda contact: (KINDS.index(contact["kind"]), contact["role"]))
    return {"version": VERSION, "generated_at": generated_at, "contacts": contacts}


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
        seen = contact.get("liveness")
        if not isinstance(seen, Mapping) or set(seen) != LIVENESS_FIELDS:
            raise DirectoryRefused("a contact's liveness is not exactly "
                                   "{state, last_seen_at}")
        if seen["state"] not in LIVENESS_STATES:
            raise DirectoryRefused(f"unknown liveness state {seen['state']!r}")
    return data


def render_directory(directory: Mapping[str, Any]) -> str:
    """One text rendering of a generated directory: the app's own read, offline."""
    lines = [f"contact directory: {len(directory['contacts'])} contact(s)"]
    for contact in directory["contacts"]:
        holder = contact["holder"] or "vacant"
        state = contact["liveness"]["state"]
        flag = "" if contact["address_valid"] else f" [UNSENDABLE: {contact['address_error']}]"
        lines.append(f"- {contact['kind']} {contact['role']} -> {holder} "
                     f"[{state}] {contact['board'] or 'no board'}{flag}")
    return "\n".join(lines) + "\n"


def directory_json(directory: Mapping[str, Any]) -> str:
    """The exact JSON the Hub app consumes, deterministically ordered."""
    return json.dumps(directory, sort_keys=True, indent=2) + "\n"
