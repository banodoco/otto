"""Declared milestone tables and readiness on a frozen clock (DS-7).

A milestone is one keyed row of a declared table on its owning record
(the DS-3 located selector reads it, so reads and row effects share one
selector). Authors write the outcome, type, state word, due value and
prerequisites once; readiness is derived, never stored: a milestone is
``ready`` when its own declared category is waiting or active and every
prerequisite is done, ``waiting`` while any prerequisite is not done,
and its own category otherwise (``blocked``, ``cancelled``, ``done``).

Due and overdue always compare against an explicit ``as_of`` value the
caller supplies — never the wall clock — on DS-5's single normalized
chronological axis (``otto.views.chronological_key``): zoned values by
absolute instant, date-only values anchored at 00:00 UTC for mixed
comparison only, and a valid unset due value undated (ordered after set
values, never due and never overdue). No second lexical ordering exists
here. Unknown state words, types and prerequisite references, invalid
due values, ambiguous owner references, competing prerequisite
interpretations (colon-bearing owner IDs or keys) and prerequisite
cycles are located refusals at the milestone's own row.
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from ...core.calendar_text import STATUSES as STATUSES
from ...ids import LocatedError, RecordRef
from ...core.lifecycle import CATEGORIES
from ...markdown import read_text
from ...tables import LocatedRow, resolve_document, select_table
from ...views import View, chronological_key

_UNSET_KEY = (1, _dt.datetime.max.replace(tzinfo=_dt.timezone.utc))
_PREREQUISITE_SPLIT = re.compile(r"[,;]")


@dataclass(frozen=True)
class MilestoneTable:
    """Declaration of one milestone table on records of ``owner_kind``.

    Column names default to the milestone template vocabulary. ``categories``
    maps each authored state word onto one shared category (waiting, active,
    blocked, done, cancelled); ``types``, when given, is the closed type
    vocabulary. ``unset`` is the declared unset word for the due column and
    ``allow_empty_due`` permits a blank due cell as an undated occurrence.
    Read/selector keys (``document``, ``heading``, ``match``, ``layout``,
    ``leading_token``, ``holder_column``) mean exactly what they mean for a
    DS-3 located table and a DS-4a ``DeclaredTable``.
    """

    name: str
    owner_kind: str
    header: tuple[str, ...]
    categories: Mapping[str, str]
    key_column: str = "Milestone"
    outcome_column: str | None = "Outcome"
    type_column: str | None = "Type"
    state_column: str = "State"
    due_column: str | None = "Due"
    prerequisites_column: str | None = "Prerequisites"
    evidence_column: str | None = "Evidence"
    types: tuple[str, ...] = ()
    unset: str | None = None
    allow_empty_due: bool = False
    document: str = "."
    heading: str | None = None
    heading_level: int = 2
    match: str = "one"
    layout: str = "exclusive"
    leading_token: bool = False
    holder_column: str | None = None

    def __post_init__(self):
        for label, value in (("name", self.name), ("owner_kind", self.owner_kind)):
            if not isinstance(value, str) or not value or value != value.strip():
                raise ValueError(f"milestone table {label} must be a nonempty string")
        header = tuple(self.header)
        if (not header or not all(isinstance(c, str) and c for c in header)
                or len(set(header)) != len(header)):
            raise ValueError("milestone table header must be unique nonempty columns")
        object.__setattr__(self, "header", header)
        for label, column in (("key_column", self.key_column),
                              ("outcome_column", self.outcome_column),
                              ("type_column", self.type_column),
                              ("state_column", self.state_column),
                              ("due_column", self.due_column),
                              ("prerequisites_column", self.prerequisites_column),
                              ("evidence_column", self.evidence_column),
                              ("holder_column", self.holder_column)):
            if column is not None and column not in header:
                raise ValueError(f"unknown milestone table {label} {column!r}")
        if self.key_column is None:
            raise ValueError("milestone table key_column is required")
        if self.state_column is None:
            raise ValueError("milestone table state_column is required")
        categories = dict(self.categories)
        if not categories or not all(isinstance(w, str) and w for w in categories):
            raise ValueError("milestone table categories must map authored state words")
        unknown = sorted(set(categories.values()) - set(CATEGORIES))
        if unknown:
            known = ", ".join(CATEGORIES)
            raise ValueError(
                f"milestone table categories map to unknown categories {unknown!r}; "
                f"known categories: {known}")
        object.__setattr__(self, "categories", MappingProxyType(categories))
        types = tuple(self.types)
        if len(set(types)) != len(types) or not all(
                isinstance(t, str) and t for t in types):
            raise ValueError("milestone table types must be unique nonempty words")
        if types and self.type_column is None:
            raise ValueError("milestone table types require a type_column")
        object.__setattr__(self, "types", types)
        if self.unset is not None and (not isinstance(self.unset, str)
                                       or not self.unset or self.unset != self.unset.strip()):
            raise ValueError("milestone table unset must be one nonempty word or phrase")
        if self.match not in ("one", "all"):
            raise ValueError("milestone table match must be 'one' or 'all'")
        if self.layout not in ("exclusive", "omit"):
            raise ValueError("milestone table layout must be 'exclusive' or 'omit'")


@dataclass(frozen=True)
class MilestoneIdentity:
    """One milestone: owning typed record, logical table and row key."""

    owner: RecordRef
    table: str
    key: str

    def __str__(self):
        return f"{self.owner} {self.table}:{self.key}"


@dataclass(frozen=True)
class Milestone:
    """One located milestone row with validated state, due and prerequisites."""

    identity: MilestoneIdentity
    category: str
    state_word: str
    outcome: str = ""
    type_word: str | None = None
    due_raw: str | None = None
    due_key: tuple | None = None
    prerequisite_refs: tuple[str, ...] = ()
    prerequisites: tuple[MilestoneIdentity, ...] = ()
    evidence: str = ""
    holder: str | None = None
    row: LocatedRow | None = None
    declaration: MilestoneTable | None = None


@dataclass(frozen=True)
class MilestoneAssessment:
    """Readiness for one milestone as of a frozen explicit instant."""

    milestone: Milestone
    status: str
    due: bool
    overdue: bool
    as_of_key: tuple

    @property
    def identity(self):
        return self.milestone.identity


def _prerequisite_tokens(raw):
    return tuple(token.strip() for token in _PREREQUISITE_SPLIT.split(raw) if token.strip())


def _resolve_prerequisite(token, milestone, written, owner_refs=()):
    """Resolve one authored prerequisite reference to exactly one milestone.

    Canonical owner IDs and milestone keys may both contain colons, so a
    token is never split at a fixed position. Every grammatically valid
    interpretation is enumerated — a same-owner key (the whole token), a
    bare ``owner-id:key`` reference at any colon, and a typed
    ``kind:owner-id:key`` reference at any later colon — against the
    milestones actually written. Exactly one distinct matching milestone
    binds; two or more distinct matches are competing interpretations
    and are refused at the dependent's row rather than silently picked.
    A bare interpretation whose owner ID is shared by several read
    owners is ambiguous in its own right, even when only one of them
    carries the named key, and stays ambiguous through the final
    decision even when another split yields the sole matching milestone.
    """
    location = milestone.row.source
    known_owners = set(owner_refs) | {identity.owner for identity in written}
    matches: dict = {}
    ambiguous_bare: list = []

    def note(identity, via_ambiguous_bare=False):
        matches.setdefault(identity, False)
        if via_ambiguous_bare:
            matches[identity] = True

    # Same-owner interpretation: the whole token is this table's key,
    # which may itself contain colons.
    same_owner = MilestoneIdentity(milestone.identity.owner,
                                   milestone.identity.table, token)
    if same_owner in written:
        note(same_owner)

    colon_at = [index for index, char in enumerate(token) if char == ":"]

    # Bare-owner interpretations: owner ID is everything before a colon,
    # the key everything after it; both may contain further colons.
    for index in colon_at:
        owner_id, key = token[:index], token[index + 1:]
        if not owner_id or not key:
            continue
        owners = {owner for owner in known_owners if owner.id == owner_id}
        if len(owners) > 1:
            ambiguous_bare.append(owners)
        for identity in written:
            if identity.owner in owners and identity.key == key:
                note(identity, via_ambiguous_bare=len(owners) > 1)

    # Typed interpretations: the kind is everything before the first
    # colon and any later colon separates owner ID from key.
    if len(colon_at) >= 2:
        kind = token[:colon_at[0]]
        rest = token[colon_at[0] + 1:]
        for offset, char in enumerate(rest):
            if char != ":":
                continue
            owner_id, key = rest[:offset], rest[offset + 1:]
            if not owner_id or not key:
                continue
            try:
                owner = RecordRef(kind, owner_id)
            except ValueError:
                continue
            for identity in written:
                if identity.owner == owner and identity.key == key:
                    note(identity)

    if len(matches) > 1:
        names = ", ".join(str(match) for match in sorted(matches, key=str))
        raise LocatedError(
            location,
            f"ambiguous milestone prerequisite {token!r} for "
            f"{milestone.identity}: competing matches {names}")
    if len(matches) == 1:
        identity, via_ambiguous_bare = next(iter(matches.items()))
        if not via_ambiguous_bare and not ambiguous_bare:
            return identity
        # The sole match arrived through an ambiguous bare split, or a
        # competing bare split's owner ID is shared by several read
        # owners even though it contributed no match; name that split's
        # owners (every read owner sharing the bare ID).
        owners = next((group for group in ambiguous_bare
                       if identity.owner in group),
                      ambiguous_bare[0] if ambiguous_bare else {identity.owner})
        names = ", ".join(str(owner) for owner in sorted(owners, key=str))
        raise LocatedError(
            location,
            f"ambiguous milestone prerequisite {token!r} for "
            f"{milestone.identity}: owners {names}")
    if ambiguous_bare:
        owners = ambiguous_bare[0]
        names = ", ".join(str(owner) for owner in sorted(owners, key=str))
        raise LocatedError(
            location,
            f"ambiguous milestone prerequisite {token!r} for "
            f"{milestone.identity}: owners {names}")
    parts = token.split(":")
    if len(parts) >= 3:
        try:
            RecordRef.parse(":".join(parts[:-1]))
        except ValueError:
            raise LocatedError(
                location,
                f"malformed milestone prerequisite {token!r} for "
                f"{milestone.identity}") from None
    if len(parts) == 1:
        raise LocatedError(
            location,
            f"unknown milestone prerequisite {token!r} for {milestone.identity}: "
            f"no milestone with key {parts[0]!r} in table "
            f"{milestone.identity.table!r} of {milestone.identity.owner}")
    raise LocatedError(
        location,
        f"unknown milestone prerequisite {token!r} for {milestone.identity}")


def _check_cycles(milestones):
    """Refuse a prerequisite cycle, naming the cycle and a member's row."""
    by_identity = {milestone.identity: milestone for milestone in milestones}
    visiting, visited = [], set()

    def visit(identity):
        if identity in visited:
            return
        if identity in visiting:
            cycle = visiting[visiting.index(identity):] + [identity]
            route = " -> ".join(f"{item.key} ({item.owner})" for item in cycle)
            raise LocatedError(
                by_identity[identity].row.source,
                f"milestone prerequisite cycle: {route}")
        visiting.append(identity)
        for prerequisite in by_identity[identity].prerequisites:
            visit(prerequisite)
        visiting.remove(identity)
        visited.add(identity)

    for milestone in milestones:
        visit(milestone.identity)


def read_milestones(workspace, batch, tables) -> tuple[Milestone, ...]:
    """Read every declared milestone table on the bound batch.

    Rows come through the one DS-3 selector; unknown state words, unknown
    types, invalid due values, unknown or ambiguous prerequisites and
    cycles are located refusals at the milestone row. Milestones keep
    their located sequence (declaration order, then owner/document order).
    """
    tables = tuple(tables)
    for table in tables:
        if not isinstance(table, MilestoneTable):
            raise ValueError("milestone tables must be MilestoneTable values")
    written: list[Milestone] = []
    seen: dict[MilestoneIdentity, Milestone] = {}
    owner_refs: set[RecordRef] = set()
    for table in tables:
        for owner in batch.records:
            if owner.ref.kind != table.owner_kind:
                continue
            owner_refs.add(owner.ref)
            try:
                document = resolve_document(owner.source.path, table.document)
                text = read_text(workspace.root, Path(document))
            except (OSError, UnicodeError, ValueError) as exc:
                raise LocatedError(
                    owner.source,
                    f"cannot read milestone table document for {table.name!r}: {exc}") from exc
            located = select_table(
                text, owner=owner, table=table.name, header=table.header,
                document=table.document, heading=table.heading,
                heading_level=table.heading_level, match=table.match,
                layout=table.layout, key_column=table.key_column,
                leading_token=table.leading_token,
                holder_column=table.holder_column)
            for row in located.rows:
                identity = MilestoneIdentity(owner.ref, table.name, row.key)
                if identity in seen:
                    first = seen[identity]
                    raise LocatedError(
                        row.source,
                        f"duplicate milestone {identity}: first at "
                        f"{first.row.source.path}:{first.row.source.line}, "
                        f"again at {row.source.path}:{row.source.line}")
                state_word = row.cells.get(table.state_column, "").strip()
                category = table.categories.get(state_word)
                if category is None:
                    known = ", ".join(sorted(table.categories))
                    raise LocatedError(
                        row.source,
                        f"unknown milestone state {state_word!r} for {identity}; "
                        f"known states: {known}")
                type_word = None
                if table.type_column is not None:
                    type_word = row.cells.get(table.type_column, "").strip()
                    if table.types and type_word not in table.types:
                        known = ", ".join(table.types)
                        raise LocatedError(
                            row.source,
                            f"unknown milestone type {type_word!r} for {identity}; "
                            f"known types: {known}")
                    if not type_word:
                        raise LocatedError(
                            row.source,
                            f"blank milestone type for {identity} in column "
                            f"{table.type_column!r}")
                due_raw = due_key = None
                if table.due_column is not None:
                    due_raw = row.cells.get(table.due_column, "")
                    due_key = chronological_key(
                        due_raw, unset=table.unset,
                        allow_empty_unset=table.allow_empty_due, location=row.source)
                milestone = Milestone(
                    identity, category, state_word,
                    outcome=(row.cells.get(table.outcome_column, "")
                             if table.outcome_column else ""),
                    type_word=type_word, due_raw=due_raw, due_key=due_key,
                    prerequisite_refs=(_prerequisite_tokens(
                        row.cells.get(table.prerequisites_column, ""))
                        if table.prerequisites_column else ()),
                    evidence=(row.cells.get(table.evidence_column, "")
                              if table.evidence_column else ""),
                    holder=row.holder, row=row, declaration=table)
                seen[identity] = milestone
                written.append(milestone)
    resolved = []
    for milestone in written:
        prerequisites = tuple(
            _resolve_prerequisite(token, milestone, seen, owner_refs)
            for token in milestone.prerequisite_refs)
        resolved.append(replace(milestone, prerequisites=prerequisites))
    _check_cycles(resolved)
    return tuple(resolved)


def assess_milestones(milestones, *, as_of) -> tuple[MilestoneAssessment, ...]:
    """Assess readiness and due/overdue against the explicit ``as_of``.

    ``as_of`` is required and is the only clock: a date-only value anchors
    at 00:00 UTC on the shared axis and a zoned value compares by absolute
    instant, exactly as due values do. A milestone is due when its set due
    key is at or before ``as_of``; overdue when it is strictly before
    ``as_of`` and the milestone is neither done nor cancelled. An unset due
    value is undated — never due, never overdue. Assessments return in
    chronological order on that axis (unset last), ties retaining the
    input located sequence with every tied milestone kept.
    """
    milestones = tuple(milestones)
    if not isinstance(as_of, str) or not as_of.strip():
        raise ValueError("milestone assessment requires an explicit as-of date")
    try:
        as_of_key = chronological_key(as_of.strip())
    except ValueError as exc:
        raise ValueError(f"invalid as-of date {as_of!r}: {exc}") from exc
    by_identity = {}
    for milestone in milestones:
        if milestone.identity in by_identity:
            raise ValueError(f"duplicate milestone {milestone.identity}")
        by_identity[milestone.identity] = milestone
    assessments = []
    for milestone in milestones:
        if milestone.category == "cancelled":
            status = "cancelled"
        elif milestone.category == "blocked":
            status = "blocked"
        elif milestone.category == "done":
            status = "done"
        else:
            satisfied = True
            for prerequisite in milestone.prerequisites:
                target = by_identity.get(prerequisite)
                if target is None:
                    raise ValueError(
                        f"milestone {milestone.identity} prerequisite "
                        f"{prerequisite} was not supplied for assessment")
                if target.category != "done":
                    satisfied = False
            status = "ready" if satisfied else "waiting"
        due_key = milestone.due_key
        is_due = bool(due_key is not None and due_key[0] == 0
                      and due_key <= as_of_key)
        is_overdue = bool(due_key is not None and due_key[0] == 0
                          and due_key < as_of_key
                          and milestone.category not in ("done", "cancelled"))
        assessments.append(MilestoneAssessment(milestone, status, is_due,
                                               is_overdue, as_of_key))
    assessments.sort(key=lambda assessment: (
        assessment.milestone.due_key
        if assessment.milestone.due_key is not None else _UNSET_KEY))
    return tuple(assessments)


def milestone_view(workspace, name, target, tables, *, as_of, region=None):
    """A ``View`` rendering milestone readiness as of the declared ``as_of``.

    The as-of value is fixed when the view is declared and validated here;
    rendering never reads the wall clock, so repeated generation of the
    same workspace is byte-identical until the declaration changes.
    """
    from ...records import load_records

    tables = tuple(tables)
    for table in tables:
        if not isinstance(table, MilestoneTable):
            raise ValueError("milestone tables must be MilestoneTable values")
    if not isinstance(as_of, str) or not as_of.strip():
        raise ValueError("milestone view requires an explicit as-of date")
    chronological_key(as_of.strip())  # fail at the declaration, not mid-render

    def render(root):
        batch = load_records(workspace)
        lines = []
        for assessment in assess_milestones(
                read_milestones(workspace, batch, tables), as_of=as_of):
            milestone = assessment.milestone
            flag = "; overdue" if assessment.overdue else (
                "; due" if assessment.due else "")
            due = milestone.due_raw if milestone.due_raw is not None else "undated"
            label = milestone.outcome or milestone.identity.key
            lines.append(
                f"- {due} — {milestone.identity}: {label} "
                f"[{assessment.status}{flag}]")
        return "\n".join(lines) + ("\n" if lines else "")

    return View(name, ("otto.toml",), target, render, region=region)
