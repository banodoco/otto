"""The declared-table grammar: one owner's table, and the relation a column emits.

These are the DS-2/DS-3 values ``otto.checks`` validates every matching owner
against and ``otto.records`` only types its ``accepted_rows`` with. They are
pure frozen data — a table's columns, its owner restriction and the relations
its ref columns emit — so they sit in ``core`` and a module that only names the
shape imports no check engine.

P3-F1n lifted them here from ``otto.checks``; ``otto.checks`` re-exports both
names unchanged, so every existing importer (``otto.records``, the workspace
adapter proofs, the test fixtures) is untouched and ``otto.records`` (workspace)
no longer needs an ``engine`` import just to annotate one field.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RowRelation:
    """One named direction a declared row column may emit.

    ``direction="out"`` emits owner -> target; ``direction="in"`` emits
    target -> owner (for example an issue row of a release ledger).
    ``ref`` overrides the column binding's target kind when given.
    """

    column: str
    relation: str
    role: str
    direction: str = "out"
    ref: str | None = None

    def __post_init__(self):
        for label, value in (("column", self.column), ("relation", self.relation)):
            if not isinstance(value, str) or not value or value != value.strip():
                raise ValueError(f"row relation {label} must be a nonempty string")
        if not isinstance(self.role, str) or not self.role or self.role != self.role.strip():
            raise ValueError("row relation role must be a nonempty string")
        if self.direction not in ("out", "in"):
            raise ValueError("row relation direction must be 'out' or 'in'")
        if self.ref is not None and (not isinstance(self.ref, str) or not self.ref):
            raise ValueError("row relation ref must be a nonempty kind name")


@dataclass(frozen=True)
class DeclaredTable:
    """Declaration of one logical table checked on every matching owner.

    ``columns`` are DS-2 ``FieldBinding`` objects naming the authored cell
    shapes; a ``ref`` column without a matching ``RowRelation`` is
    validation-only. ``owner_when`` pairs of (field, value) restrict the
    declaration to owners whose authored fields match (the witnessed
    series field choosing between Posts layouts). Emission additionally
    requires, when declared, the owner's status in
    ``owner_emit_states``, the row's ``row_state_column`` value in
    ``row_emit_states``, and a truthy ``gate`` hook result. ``gate`` is a
    ``local:<name>`` declaration resolved through DS-6's lookup.
    """

    name: str
    header: tuple[str, ...]
    owner_kind: str
    document: str = "."
    heading: str | None = None
    heading_level: int = 2
    match: str = "one"
    layout: str = "exclusive"
    key_column: str | None = None
    leading_token: bool = False
    holder_column: str | None = None
    columns: tuple = ()
    relations: tuple = ()
    unset: str | None = None
    owner_emit_states: tuple[str, ...] | None = None
    row_state_column: str | None = None
    row_emit_states: tuple[str, ...] | None = None
    owner_when: tuple = ()
    gate: str | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name or self.name != self.name.strip():
            raise ValueError("declared table name must be a nonempty string")
        if not isinstance(self.owner_kind, str) or not self.owner_kind:
            raise ValueError("declared table owner_kind must be a nonempty string")
        header = tuple(self.header)
        if (not header or not all(isinstance(c, str) and c for c in header)
                or len(set(header)) != len(header)):
            raise ValueError("declared table header must be unique nonempty columns")
        object.__setattr__(self, "header", header)
        if self.match not in ("one", "all"):
            raise ValueError("declared table match must be 'one' or 'all'")
        if self.layout not in ("exclusive", "omit"):
            raise ValueError("declared table layout must be 'exclusive' or 'omit'")
        columns = tuple(self.columns)
        names = [column.name for column in columns]
        if len(set(names)) != len(names):
            raise ValueError("declared table column names must be unique")
        unknown = [name for name in names if name not in header]
        if unknown:
            raise ValueError(f"declared table columns not in header: {unknown!r}")
        object.__setattr__(self, "columns", columns)
        relations = tuple(self.relations)
        by_name = {column.name: column for column in columns}
        for relation in relations:
            if not isinstance(relation, RowRelation):
                raise ValueError("declared table relations must be RowRelation values")
            column = by_name.get(relation.column)
            if column is None or column.type != "ref":
                raise ValueError(
                    f"row relation column {relation.column!r} must name a declared ref column")
        object.__setattr__(self, "relations", relations)
        if self.key_column is not None and self.key_column not in header:
            raise ValueError(f"unknown table key column {self.key_column!r}")
        if self.holder_column is not None and self.holder_column not in header:
            raise ValueError(f"unknown table holder column {self.holder_column!r}")
        if self.row_state_column is not None and self.row_state_column not in header:
            raise ValueError(f"unknown table state column {self.row_state_column!r}")
        if (self.row_state_column is None) != (self.row_emit_states is None):
            raise ValueError("row_state_column and row_emit_states must be declared together")
        for label, values in (("owner_emit_states", self.owner_emit_states),
                              ("row_emit_states", self.row_emit_states)):
            if values is not None:
                values = tuple(values)
                if not values or not all(isinstance(v, str) and v for v in values):
                    raise ValueError(f"{label} must be nonempty declared state words")
                object.__setattr__(self, label, values)
        pairs = []
        for pair in self.owner_when:
            field_name, value = pair
            if not isinstance(field_name, str) or not field_name or not isinstance(value, str):
                raise ValueError("owner_when pairs must be (field, value) strings")
            pairs.append((field_name, value))
        object.__setattr__(self, "owner_when", tuple(pairs))

    def applies_to(self, record) -> bool:
        return (record.ref.kind == self.owner_kind
                and all(record.fields.get(field) == value
                        for field, value in self.owner_when))
