"""The one structural ``otto.toml`` grammar: ``F`` leaves, ``Shape`` tables, ``check``.

``otto.declarations`` owns this grammar -- the data (:class:`F`,
:class:`Shape`, :data:`GRAMMAR_WILDCARD`) and its single walker
(:func:`check`) -- but ``otto.config`` (workspace) walks the ``otto.toml`` it
reads against grammars it builds here, and §2 keeps ``workspace`` from importing
``engine``.  P3-F1n lifted the grammar to ``core`` so both read the same objects;
``otto.declarations`` re-exports every name unchanged, so ``import otto.declarations``
callers are untouched.

A field is data and :func:`check` is its only reader, so a grammar edit is a
declaration edit and never a second code path.
"""
from __future__ import annotations

from dataclasses import dataclass

from .declaration_text import DeclarationSourceMap
from ..ids import LocatedError, SourceLocation


#: A field named ``"*"`` in a :class:`Shape` is the open wildcard: every other
#: key of that table takes the wildcard's spec instead of being refused.
GRAMMAR_WILDCARD = "*"


def _loc(source: DeclarationSourceMap, key) -> SourceLocation:
    return SourceLocation(source.path, source.line(key))


def _err(source: DeclarationSourceMap, key, message: str) -> LocatedError:
    return LocatedError(_loc(source, key), message)


_VALID_KINDS = frozenset({"value", "str", "int", "bool", "array"})


@dataclass(frozen=True)
class F:
    """One field of a structural grammar.

    ``kind`` is the TOML shape the field must take: ``"value"`` (unconstrained),
    ``"str"``, ``"int"``, ``"bool"`` or ``"array"``. ``nonempty`` and ``line``
    tighten a string (or every string in an array); ``items`` (only on an
    ``"array"``) is the spec for every element, so an array of tables is data
    too. An unknown ``kind``, or ``items`` off an array, is refused at
    construction. A field is data — the one walker in :func:`check` is its only
    reader — so a grammar edit is a declaration edit and never a second code
    path.
    """

    kind: str = "value"
    nonempty: bool = True
    line: bool = False
    items: object = None

    def __post_init__(self):
        if self.kind not in _VALID_KINDS:
            raise ValueError(f"unknown field kind {self.kind!r}")
        if self.items is not None and self.kind != "array":
            raise ValueError("items is only valid for an array field")


@dataclass(frozen=True)
class Shape:
    """A closed table grammar: each field's name and its typed spec.

    ``fields`` is an ordered sequence of ``(name, spec)`` pairs, ``spec`` an
    :class:`F` leaf or a nested :class:`Shape`; a bare ``str`` name is carried
    as the unconstrained ``F("value")``. ``required`` names the fields that must
    be present. The walker reads only the names (for the unknown/missing
    envelope); the specs are the grammar's own per-field description, which a
    generator reads — no second code path.
    """

    fields: tuple = ()
    required: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "fields", tuple(
            (entry, F("value")) if isinstance(entry, str) else (entry[0], entry[1])
            for entry in self.fields))
        object.__setattr__(self, "required", tuple(self.required))


def _label(key) -> str:
    return str(key[-1]) if key else "declaration"


def check(data, grammar, *, key=(), source=None, errors=None, label=None):
    """The one structural ``otto.toml`` walker.

    Walks ``data`` against ``grammar`` — a :class:`Shape` for a table or an
    :class:`F` for a leaf — appending located errors to ``errors`` and returning
    ``(value, errors)``, where ``value`` is the structurally usable value
    (``{}``, ``()``, ``""``, ``0`` or ``False`` where the shape refused).
    ``check`` is strictly structural: the ordered semantic passes run once over
    its result, never here, so the ``(declaration_or_None, located_errors)``
    order, wording and source keys are preserved.

    ``label`` is the workspace reader's key-to-name function. Given it, every
    refusal is qualified by the named table or field and an array is refused at
    the element that breaks it — the wording ``otto.toml`` readers have always
    reported. Without it the walker speaks the bare declaration wording.
    """
    errs = [] if errors is None else errors
    if isinstance(grammar, Shape):
        name_of = label or _label
        if not isinstance(data, dict):
            errs.append(_err(source, key, f"{name_of(key)} must be a table"))
            return {}, errs
        specs = dict(grammar.fields)
        wildcard = specs.get(GRAMMAR_WILDCARD)
        for name, value in data.items():
            spec = specs.get(name, wildcard)
            if spec is None:
                where = f" in {name_of(key)}" if label else ""
                errs.append(_err(source, key + (name,), f"unknown key {name!r}{where}"))
                continue
            check(value, spec, key=key + (name,), source=source, errors=errs,
                  label=label)
        for name in grammar.required:
            if name not in data:
                where = f" in {name_of(key)}" if label else ""
                errs.append(_err(source, key, f"missing required key {name!r}{where}"))
        return data, errs
    prefix = f"{label(key)} " if label else ""
    if grammar.kind == "str":
        if label and not isinstance(data, str):
            errs.append(_err(source, key, f"{prefix}must be a string"))
            return "", errs
        if not isinstance(data, str) or (grammar.nonempty and not data.strip()):
            errs.append(_err(source, key, f"{prefix}must be a nonempty string"))
            return "", errs
        if grammar.line and any(c in data for c in "\r\n"):
            errs.append(_err(source, key, f"{prefix}must be one line"))
        return data, errs
    if grammar.kind == "int":
        if not isinstance(data, int) or isinstance(data, bool):
            errs.append(_err(source, key, f"{prefix}must be an integer"))
            return 0, errs
        return data, errs
    if grammar.kind == "bool":
        if not isinstance(data, bool):
            errs.append(_err(source, key, f"{prefix}must be a boolean"))
            return False, errs
        return data, errs
    if grammar.kind == "array":
        tables = isinstance(grammar.items, Shape)
        if not isinstance(data, list):
            noun = "tables" if tables else "strings"
            errs.append(_err(source, key,
                             f"{prefix}must be an array of {noun}" if label
                             else "must be an array"))
            return (), errs
        if grammar.items is not None:
            out = []
            for index, item in enumerate(data):
                if label and tables and not isinstance(item, dict):
                    errs.append(_err(source, key + (index,),
                                     f"{prefix}must be an array of tables"))
                    out.append({})
                    continue
                value, _ = check(item, grammar.items, key=key + (index,),
                                 source=source, errors=errs, label=label)
                out.append(value)
            return tuple(out), errs
        if label:
            for index, item in enumerate(data):
                if not isinstance(item, str):
                    errs.append(_err(source, key + (index,),
                                     f"{prefix}must be an array of strings"))
                    return (), errs
                if grammar.nonempty and not item.strip():
                    errs.append(_err(source, key + (index,),
                                     f"{prefix}must be a nonempty string"))
                    return (), errs
            return tuple(data), errs
        if grammar.nonempty and not all(
                isinstance(item, str) and item.strip() for item in data):
            errs.append(_err(source, key, "must be an array of nonempty strings"))
            return (), errs
        return tuple(data), errs
    return data, errs
