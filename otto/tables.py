"""Located table selection shared by reads and row effects (DS-3).

One selector resolves a declared logical table and its rows in a document.
Reads and row-effect writes call the same selector, so a write can never
land in the wrong section. Physical table parsing reuses the frozen
readers in ``otto/core/task_text.py`` (``_tables``, ``_cells``, ``_task_cell``)
read-only; their semantics are preserved, not forked.

The located result always carries provenance independent of row count: the
canonical resolved document path, the declared scope, the logical table
identity, and every matched and omitted physical-header location. Every
refusal is a ``LocatedError`` at its owning or offending location and names
the related locations (both headers, both rows, the containing header, or
the owning record/scope) in its message.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import Mapping

from .core.records import Record
from .core.task_text import _cells, _tables, _task_cell, live_lines
from .ids import LocatedError, RecordRef, SourceLocation
from .markdown import markdown_heading_anchors


@dataclass(frozen=True)
class RowAddress:
    """One addressed row: owner record, logical table and row key."""

    owner: RecordRef
    table: str
    key: str


@dataclass(frozen=True)
class LocatedRow:
    """One selected row with its cells, key and exact locations."""

    owner: RecordRef
    table: str
    key: str | None
    cells: Mapping[str, str]
    source: SourceLocation
    header: SourceLocation
    well_formed: bool
    holder: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "cells", MappingProxyType(dict(self.cells)))

    @property
    def address(self) -> RowAddress | None:
        return None if self.key is None else RowAddress(self.owner, self.table, self.key)


def _at(location: SourceLocation) -> str:
    return f"{location.path}:{location.line}"


@dataclass(frozen=True)
class LocatedTable:
    """A selected logical table with matched/omitted header provenance."""

    owner: RecordRef
    owner_source: SourceLocation
    table: str
    document: str
    scope_heading: str | None
    scope_location: SourceLocation | None
    header: tuple[str, ...]
    matched_headers: tuple[SourceLocation, ...]
    omitted_headers: tuple[SourceLocation, ...]
    rows: tuple[LocatedRow, ...]
    key_column: str | None = None

    @property
    def count(self) -> int:
        """Selected row count; unkeyed rows are counted, never dropped."""
        return len(self.rows)

    def _scope_text(self) -> str:
        if self.scope_heading is None:
            return f"whole document {self.document}"
        return (f"heading {self.scope_heading!r} at "
                f"{_at(self.scope_location) if self.scope_location else self.document}")

    def _context_location(self) -> SourceLocation:
        if self.scope_location is not None:
            return self.scope_location
        if self.matched_headers:
            return self.matched_headers[0]
        return SourceLocation(self.document, self.owner_source.line)

    def row(self, key: str) -> LocatedRow:
        """Resolve one keyed row; ambiguity names both rows and headers."""
        if self.key_column is None:
            raise ValueError(f"table {self.table!r} is unkeyed; read its rows directly")
        matches = [row for row in self.rows if row.key == key]
        if len(matches) == 1:
            return matches[0]
        context = self._context_location()
        if matches:
            first, later = matches[0], matches[1]
            raise LocatedError(
                later.source,
                f"ambiguous key {key!r} in table {self.table!r}: rows at "
                f"{_at(first.source)} (header {_at(first.header)}) and "
                f"{_at(later.source)} (header {_at(later.header)}); "
                f"document {self.document}, scope {self._scope_text()}")
        matched = (f"; matched header at {_at(self.matched_headers[0])}"
                   if self.matched_headers else "")
        raise LocatedError(
            context,
            f"no row with key {key!r} in {self.document} "
            f"(scope {self._scope_text()}, table {self.table!r}){matched}")

    def row_matching(self, pairs) -> LocatedRow:
        """Resolve one row by (column, value) pairs, as compound row effects do."""
        wanted = tuple((column, value) for column, value in pairs)
        for column, _ in wanted:
            if column not in self.header:
                raise ValueError(f"unknown table column {column!r}")
        matches = [row for row in self.rows
                   if all(row.cells.get(column) == value for column, value in wanted)]
        if len(matches) == 1:
            return matches[0]
        context = self._context_location()
        sought = ", ".join(f"{column}={value!r}" for column, value in wanted)
        if matches:
            first, later = matches[0], matches[1]
            raise LocatedError(
                later.source,
                f"ambiguous row ({sought}) in table {self.table!r}: rows at "
                f"{_at(first.source)} (header {_at(first.header)}) and "
                f"{_at(later.source)} (header {_at(later.header)}); "
                f"document {self.document}, scope {self._scope_text()}")
        matched = (f"; matched header at {_at(self.matched_headers[0])}"
                   if self.matched_headers else "")
        raise LocatedError(
            context,
            f"no row ({sought}) in {self.document} "
            f"(scope {self._scope_text()}, table {self.table!r}){matched}")


def resolve_document(owner_path: str, document: str) -> str:
    """Resolve a declared document to its canonical workspace-relative path.

    ``"."`` is the owner's own document. Any other value is owner-relative
    and resolves against the owner's directory, never as a bare filename.
    """
    if not isinstance(document, str) or not document or document != document.strip():
        raise ValueError("table document must be '.' or a relative path")
    if document == ".":
        return owner_path
    declared = PurePosixPath(document)
    if declared.is_absolute():
        raise ValueError("table document must be relative to the owner document")
    resolved = PurePosixPath(owner_path).parent / declared
    parts = []
    for part in resolved.parts:
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise ValueError("table document escapes the workspace")
            parts.pop()
        else:
            parts.append(part)
    if not parts:
        raise ValueError("table document must name a document")
    return "/".join(parts)


def _scope_span(live, heading, heading_level, document, owner_source, table):
    """(start, stop, scope_location) for the declared scope over live lines."""
    if heading is None:
        return 0, len(live), None
    headings = [(i, level) for i, line in enumerate(live)
                for level, title, _ in markdown_heading_anchors(line)
                if level == heading_level and title == heading]
    if not headings:
        raise LocatedError(
            SourceLocation(document, owner_source.line),
            f"no heading {heading!r} for table {table!r} in {document}; "
            f"owner at {_at(owner_source)}")
    if len(headings) > 1:
        lines_text = ", ".join(f"{document}:{i + 1}" for i, _ in headings)
        raise LocatedError(
            SourceLocation(document, headings[1][0] + 1),
            f"ambiguous heading {heading!r} for table {table!r} in {document}: {lines_text}")
    start = headings[0][0]
    stop = next((i for i, line in enumerate(live)
                 if i > start and any(level <= heading_level
                                      for level, _, _ in markdown_heading_anchors(line))),
                len(live))
    return start + 1, stop, SourceLocation(document, start + 1)


def _holds_key(item, header, key_column, leading_token, key_value) -> bool:
    """Whether one physical ``(header, location, rows)`` table carries ``key_value``.

    The key is read exactly as :func:`_build_rows` reads it: the leading token
    of ``key_column`` under ``leading_token``, otherwise the trimmed cell. A
    malformed or scaffold row carries no key and never selects a table.
    """
    index = header.index(key_column)
    for _line, cells in item[2]:
        if len(cells) != len(header) or not any(cells):
            continue
        raw = cells[index]
        key = _task_cell(raw)[0] if leading_token else (raw or None)
        if key is not None and key == key_value:
            return True
    return False


def select_table(text: str, *, owner, table: str, header: tuple[str, ...],
                 document: str = ".", heading: str | None = None,
                 heading_level: int = 2, match: str = "one",
                 layout: str = "exclusive", key_column: str | None = None,
                 leading_token: bool = False, holder_column: str | None = None,
                 owner_source: SourceLocation | None = None,
                 key_value: str | None = None) -> LocatedTable:
    """Select one declared logical table from ``text`` with full provenance.

    ``owner`` is a ``Record`` or a ``RecordRef`` (with ``owner_source``).
    ``document`` is ``"."`` for the owner's own document or an
    owner-relative sibling such as ``"tasks.md"``. ``heading`` scopes the
    selection to one exact heading section (whole document when omitted).
    ``match="one"`` refuses a second exact-header table naming both
    headers, unless ``key_value`` scopes the search to the one table that
    carries that key: several identical-header tables then resolve to the
    single one holding the key (zero is "no row", more than one is an
    ambiguous key). ``match="all"`` combines matched tables in document
    order. ``layout="exclusive"`` refuses any other well-formed table in
    scope at its header; ``layout="omit"`` returns those headers as
    omitted and attributes their rows to them. Keys come from an explicit
    ``key_column`` or, with ``leading_token``, from the leading token of
    that column through the frozen task-cell reader. No key column means
    read-only rows whose count is preserved.
    """
    if isinstance(owner, Record):
        if owner_source is not None:
            raise ValueError("owner_source is derived from a Record owner")
        ref, source = owner.ref, owner.source
    elif isinstance(owner, RecordRef):
        if owner_source is None:
            raise ValueError("a RecordRef owner needs its owner_source location")
        ref, source = owner, owner_source
    else:
        raise ValueError("owner must be a Record or a RecordRef with owner_source")
    if not isinstance(table, str) or not table or table != table.strip():
        raise ValueError("table name must be a nonempty string")
    if (not isinstance(header, tuple) or not header
            or not all(isinstance(value, str) and value for value in header)
            or len(set(header)) != len(header)):
        raise ValueError("table header must be a tuple of unique nonempty columns")
    if match not in ("one", "all"):
        raise ValueError("table match must be 'one' or 'all'")
    if layout not in ("exclusive", "omit"):
        raise ValueError("table layout must be 'exclusive' or 'omit'")
    if heading is not None and (not isinstance(heading, str) or not heading
                                or heading != heading.strip() or "\n" in heading):
        raise ValueError("table heading must be a nonempty literal heading title")
    if not isinstance(heading_level, int) or not 1 <= heading_level <= 6:
        raise ValueError("table heading level must be between 1 and 6")
    if leading_token and key_column is None:
        key_column = header[0]
    if key_column is not None and key_column not in header:
        raise ValueError(f"unknown table key column {key_column!r}")
    if holder_column is not None and holder_column not in header:
        raise ValueError(f"unknown table holder column {holder_column!r}")
    canonical = resolve_document(source.path, document)
    live = live_lines(text)
    start, stop, scope_location = _scope_span(live, heading, heading_level,
                                              canonical, source, table)
    scope_text = (f"heading {heading!r} at {_at(scope_location)}" if heading
                  else f"whole document {canonical}")
    physical = [(found, SourceLocation(canonical, line), rows)
                for found, line, rows in _tables(text)
                if start < line <= stop]
    matched = [item for item in physical if item[0] == header]
    omitted = [item for item in physical if item[0] != header]
    if layout == "exclusive" and omitted:
        found, location, _ = omitted[0]
        matched_text = (f"; declared header matched at {_at(matched[0][1])}"
                        if matched else "; no table with the declared header is present")
        raise LocatedError(
            location,
            f"unexpected table header {found!r} in {canonical} "
            f"(scope {scope_text}, table {table!r}); expected header "
            f"{header!r}{matched_text}")
    if not matched:
        where = scope_location or SourceLocation(canonical, source.line)
        raise LocatedError(
            where,
            f"no {table!r} table with header {header!r} in {canonical} "
            f"(scope {scope_text}); owner at {_at(source)}")
    if match == "one" and len(matched) > 1:
        if key_value is None or key_column is None:
            locations = ", ".join(_at(item[1]) for item in matched)
            raise LocatedError(
                matched[1][1],
                f"ambiguous {table!r} tables in {canonical} (scope {scope_text}): "
                f"exact header at {locations}")
        # The key scopes the search to the one table that actually holds it.
        locations = ", ".join(_at(item[1]) for item in matched)
        holding = [item for item in matched
                   if _holds_key(item, header, key_column, leading_token, key_value)]
        if len(holding) == 1:
            matched = holding
        elif not holding:
            raise LocatedError(
                scope_location or SourceLocation(canonical, source.line),
                f"no row with key {key_value!r} in {canonical} (scope {scope_text}, "
                f"table {table!r}): {len(matched)} tables share the exact header at {locations}")
        else:
            raise LocatedError(
                holding[1][1],
                f"ambiguous key {key_value!r} in {canonical} (scope {scope_text}, "
                f"table {table!r}): {len(holding)} tables sharing the exact header "
                f"carry it, at {', '.join(_at(item[1]) for item in holding)}")
    return _build_rows(ref, source, table, canonical, heading, scope_location,
                       scope_text, header, physical, matched, omitted, start, stop,
                       live, key_column, leading_token, holder_column)


def _build_rows(ref, source, table, canonical, heading, scope_location,
                scope_text, header, physical, matched, omitted, start, stop,
                live, key_column, leading_token, holder_column) -> LocatedTable:
    rows = []
    seen_keys = {}
    for _, header_location, found_rows in matched:
        for line, cells in found_rows:
            row_source = SourceLocation(canonical, line)
            if len(cells) != len(header):
                raise LocatedError(
                    row_source,
                    f"malformed row width in {canonical} (scope {scope_text}, "
                    f"table {table!r}): {len(cells)} cells for "
                    f"{len(header)} columns; containing header at {_at(header_location)}")
            if not any(cells):
                # Correctly sized scaffold rows are not rows, exactly as in
                # the frozen task reader; they never affect counts or keys.
                continue
            values = dict(zip(header, cells))
            key = None
            if key_column is not None:
                raw = values[key_column]
                if leading_token:
                    key = _task_cell(raw)[0]
                    if key is None:
                        raise LocatedError(
                            row_source,
                            f"malformed row key {raw!r} in {canonical} "
                            f"(scope {scope_text}, table {table!r}); "
                            f"containing header at {_at(header_location)}")
                else:
                    key = raw or None
                    if key is None:
                        raise LocatedError(
                            row_source,
                            f"blank row key in {canonical} "
                            f"(scope {scope_text}, table {table!r}); "
                            f"containing header at {_at(header_location)}")
                previous = seen_keys.get(key)
                if previous is not None:
                    raise LocatedError(
                        row_source,
                        f"duplicate key {key!r} for table {table!r}: first at "
                        f"{_at(previous.source)} (header {_at(previous.header)}), "
                        f"again at {_at(row_source)} (header {_at(header_location)})")
            row = LocatedRow(
                ref, table, key, values, row_source, header_location, True,
                values.get(holder_column) if holder_column is not None else None)
            if key is not None:
                seen_keys[key] = row
            rows.append(row)
    consumed = set()
    header_context = {}
    matched_lines = {item[1].line for item in matched}
    for _, header_location, found_rows in physical:
        index = header_location.line - 1
        header_context[index] = header_location.line in matched_lines
        consumed.update((index, index + 1))
        consumed.update(line - 1 for line, _ in found_rows)
    context = None
    for index in range(start, stop):
        if index in header_context:
            context = header_context[index]
            continue
        if markdown_heading_anchors(live[index]):
            context = None
            continue
        if (index not in consumed and context is not False
                and live[index].lstrip().startswith("|")
                and _cells(live[index]) is not None):
            # A prose break ends selected-table contiguity; a continuation
            # of an omitted table stays attributed to that omitted table
            # until a heading resets context. Prose lines with inline pipes
            # (for example union types or CLI choices) do not start with '|'.
            raise LocatedError(
                SourceLocation(canonical, index + 1),
                f"orphan table row in {canonical} (scope {scope_text}, "
                f"table {table!r}); matched header at {_at(matched[0][1])}")
    return LocatedTable(
        ref, source, table, canonical, heading, scope_location, header,
        tuple(item[1] for item in matched), tuple(item[1] for item in omitted),
        tuple(rows), key_column)
