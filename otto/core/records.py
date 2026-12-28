"""The pure record model: one located record and one authored relationship row.

These are the values the record reader produces and every consumer of the read
model passes around. They are plain frozen data — a record identity, its source
location and its authored fields — so they sit in ``core`` and a module that
only needs the shape imports no reader and no declaration grammar.

``otto/records.py`` keeps the readers (``read_record``, ``load_records``) and
the ``RecordBatch`` aggregate they return, so a consumer of a located record
imports the record's shape from here and never the reader that produced it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from otto.ids import RecordRef, SourceLocation


@dataclass(frozen=True)
class Record:
    ref: RecordRef
    source: SourceLocation
    title: str | None = None
    status: str | None = None
    fields: Mapping[str, str] = field(default_factory=dict)
    field_locations: Mapping[str, SourceLocation] = field(default_factory=dict)
    empty_occurrences: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self):
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))
        object.__setattr__(self, "field_locations", MappingProxyType(dict(self.field_locations)))
        object.__setattr__(self, "empty_occurrences", frozenset(self.empty_occurrences))

    @property
    def status_location(self) -> SourceLocation | None:
        if self.status is None:
            return None
        return self.field_locations.get("status", self.field_locations.get("Status", self.source))

    @property
    def template_location(self) -> SourceLocation | None:
        return self.field_locations.get("Template")


@dataclass(frozen=True)
class RelationshipRow:
    """An authored row, before OT's configured graph semantics are applied."""

    source: RecordRef
    kind: str
    target: RecordRef
    role: str
    source_path: str
    source_line: int
    # Only the validated declared-row emission seam sets this marker.
    # An authored header/relationship edge keeps its ordinary pair identity.
    declared_membership: bool = field(default=False, kw_only=True)
