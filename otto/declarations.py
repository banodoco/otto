"""TOML-declared transitions: opt-in discovery, binding and invocation.

Structural discovery parses only the configured declaration folder. It
loads no trusted module, runs no callback and writes nothing. Registry
validation (named rules, signatures, collisions) is a separate step that
may load the workspace adapter, as ordinary ``otto check`` discovery does.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import re
import stat
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Mapping

from .config import DeclarationSourceMap, Workspace, _path_reason, read_declaration
from .ids import LocatedError, SourceLocation
from .records import live_lines, load_records
from .task_events import (STATUS_COLUMN, TaskEventStore, card_status, project_task_states,
                          review_spent,
                          workspace_remote)
from .templates import _tables, _task_cell
from .transitions import (AuthorityMap, ChangeSet, Decision, Effect, Gate, Guard,
                          OverrideRecord, Receipt, ResourceKey, _argument_items, apply,
                          workspace_authority, workspace_journal)

_REGISTRY_FACTORY = None


def register_registry_factory(factory) -> None:
    """Declare the workspace check registry the guard ids are validated against.

    §2 forbids ``engine`` from importing ``bootstrap``, which composes the
    packs the registry needs, so the composition root hands it over at import.
    """
    global _REGISTRY_FACTORY
    _REGISTRY_FACTORY = factory


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_RULE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_STATE_PATH = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*")
TOP_KEYS = {"version", "name", "description", "arguments", "state",
            "bindings", "authority", "guards", "effects"}
GUARD_BUILTINS = {"field-in", "field-present", "actor-allowed", "path-exists"}
EFFECT_BUILTINS = {"set-field", "update-row", "append-row", "tick-row",
                   "record-template", "board-issue", "board-comment",
                   "refresh-views"}
BUILTIN_RESULTS = {
    "board-issue": ("url", "number", "operation_id"),
    "board-comment": ("url", "operation_id"),
}
_MISSING = object()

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


_STRING = F("str")
_DESCRIPTION = F("str", line=True)
_STRING_ARRAY = F("array")
_DECLARATION_TYPED = {"version": F("int"), "name": _STRING,
                      "description": _DESCRIPTION}
DECLARATION = Shape(
    tuple((name, _DECLARATION_TYPED.get(name, F("value")))
          for name in sorted(TOP_KEYS)),
    ("version", "name", "description", "arguments"))
_BINDING_ANY = Shape(("name", "kind"))

# --- The workspace ``otto.toml`` structural grammar (P1-7a Part 2a) ---------
# Data only. :func:`check` is its one reader; :func:`grammar_tables_markdown`
# renders it into ``docs/contract.md`` between the two delimiters below, so a
# grammar edit is a declaration edit and never a second code path. It is
# strictly structural: the ordered semantic passes and ``config.WorkspaceReader``
# are untouched by this grammar until Part 2b routes them through it.

_W_PIN = Shape((("commit", _STRING), ("tag", _STRING)))
_W_WORKSPACE = Shape((("name", _STRING), ("skill_namespace", _STRING)),
                     required=("name",))
_W_ID_POLICY = Shape((("policy", _STRING), ("source", _STRING), ("pattern", _STRING)),
                     required=("policy", "source"))
_W_IDS = Shape(((GRAMMAR_WILDCARD, _W_ID_POLICY),))
_W_RECORD_KIND = Shape((("name", _STRING), ("root", _STRING), ("files", _STRING_ARRAY),
                        ("reader", _STRING), ("pack", F("bool")), ("fields", F("value")),
                        ("unset", F("bool"))),
                       required=("name", "root", "files", "reader"))
_W_COMPACT_KIND = Shape((("name", _STRING), ("files", _STRING_ARRAY), ("folder", _STRING),
                         ("pack", _STRING), ("fields", F("value")),
                         ("identity", F("value"))))
_W_KINDS = Shape(((GRAMMAR_WILDCARD, _W_COMPACT_KIND),))
_W_RELATION_KIND = Shape((("name", _STRING), ("sources", _STRING_ARRAY),
                          ("targets", _STRING_ARRAY), ("roles", _STRING_ARRAY),
                          ("per_source", _STRING), ("per_target", _STRING)),
                         required=("name", "sources", "targets"))
_W_ADAPTERS = Shape((("module", _STRING), ("tables", _STRING), ("config", F("value"))))
_W_TRANSITIONS = Shape((("directory", _STRING), ("rules", _STRING),
                        ("register", _STRING_ARRAY)))
_W_CHECKS = Shape((("register", _STRING),))
_W_VIEWS = Shape((("register", _STRING), ("marker_prefix", _STRING), ("hint", _STRING)))
_W_SKILLS = Shape(((GRAMMAR_WILDCARD, F("value")),))
_W_LINK_ANCHORS = Shape((("target_pattern", _STRING),))
_W_TYPES_TABLE = Shape(((GRAMMAR_WILDCARD, _STRING),))
_W_GUIDANCE = Shape((("replacements", Shape(((GRAMMAR_WILDCARD, _STRING),))),
                     ("overlays", F("value"))))
_W_DELIVERY = Shape((("planning_origins", _STRING_ARRAY), ("planning_ref", _STRING)))
_W_DISPATCH = Shape((("manifest", _STRING),))

WORKSPACE = Shape(
    (("version", F("int")),
     ("otto", _W_PIN),
     ("workspace", _W_WORKSPACE),
     ("paths", F("value")),
     ("ids", _W_IDS),
     ("record_kinds", F("array", items=_W_RECORD_KIND)),
     ("kinds", _W_KINDS),
     ("relation_kinds", F("array", items=_W_RELATION_KIND)),
     ("adapters", _W_ADAPTERS),
     ("checks", _W_CHECKS),
     ("views", _W_VIEWS),
     ("transitions", _W_TRANSITIONS),
     ("skills", _W_SKILLS),
     ("link_anchors", _W_LINK_ANCHORS),
     ("issues", Shape((("types", _W_TYPES_TABLE),))),
     ("boards", Shape((("types", _W_TYPES_TABLE),))),
     ("check_policies", F("value")),
     ("guidance", _W_GUIDANCE),
     ("delivery", _W_DELIVERY),
     ("dispatch", _W_DISPATCH),
     ("organisation", F("value")),
     ("runtime", F("value")),
     ("orchestration", F("value")),
     ("repos", F("value")),
     ("role", F("value")),
     ("bindings", F("value")),
     ("contribution", F("value"))),
    required=("version", "workspace"))

#: The delimiters that fence the generated grammar tables in ``docs/contract.md``.
GRAMMAR_BLOCK_BEGIN = "<!-- block:otto-toml-grammar:start -->"
GRAMMAR_BLOCK_END = "<!-- block:otto-toml-grammar:end -->"

_KIND_WORDS = {"value": "any", "str": "string", "int": "integer",
               "bool": "boolean", "array": "array of strings"}


def _spec_kind(spec) -> str:
    if isinstance(spec, Shape):
        return "table"
    if spec.items is not None:
        return "array of tables"
    return _KIND_WORDS[spec.kind]


def _iter_shapes(shape, label, out):
    """Flatten a grammar tree to ``(label, shape)`` pairs in declaration order."""
    out.append((label, shape))
    for name, spec in shape.fields:
        child = spec.items if isinstance(spec, F) and spec.items is not None else spec
        if isinstance(child, Shape):
            _iter_shapes(child, name if label is None else f"{label}.{name}", out)


def grammar_tables_markdown() -> str:
    """Deterministically render the workspace grammar as delimited markdown.

    One table per :class:`Shape` reachable from :data:`WORKSPACE`, in
    declaration order. Two calls are byte-identical, so ``otto docs grammar
    --check`` proves the committed block in ``docs/contract.md`` is regenerated.
    """
    sections = []
    _iter_shapes(WORKSPACE, None, sections)
    lines = [GRAMMAR_BLOCK_BEGIN,
             "<!-- Generated from otto.declarations.WORKSPACE by "
             "`otto docs grammar --write`; edit the grammar, not this block. -->",
             ""]
    for label, shape in sections:
        lines.append("**`otto.toml`**" if label is None else f"**`{label}`**")
        lines.append("")
        lines.append("| Key | Kind | Required |")
        lines.append("| --- | --- | --- |")
        for name, spec in shape.fields:
            shown = "`*` (any key)" if name == GRAMMAR_WILDCARD else f"`{name}`"
            required = "yes" if name in shape.required else "no"
            lines.append(f"| {shown} | {_spec_kind(spec)} | {required} |")
        lines.append("")
    lines.append(GRAMMAR_BLOCK_END)
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class Declaration:
    name: str
    description: str
    path: str
    source_map: DeclarationSourceMap
    data: Mapping
    arguments: tuple = ()
    state_reader: str | None = None
    bindings: tuple = ()
    authority: Mapping | None = None
    guards: tuple = ()
    effects: tuple = ()
    pack: "PackTransition | None" = None


@dataclass(frozen=True)
class PackTransition:
    """One ``[[contributes.transitions]]`` entry plus the bytes it points at.

    ``path`` is the pack's declaration file (``<id>.toml``, the ordinary
    declaration grammar), ``display`` the name diagnostics carry, and the
    ``requires_*`` tuples are the manifest's ``requires.rules`` and
    ``requires.capabilities``. Nothing here activates a pack: the caller
    supplies only the transitions of packs the inventory already selected.
    """
    pack: str
    id: str
    path: Path
    display: str
    actor: str
    guarded: bool = False
    requires_rules: tuple = ()
    requires_capabilities: tuple = ()


@dataclass(frozen=True)
class RecordHandle:
    name: str
    ref: object
    source_path: str
    source_identity: str
    record: object = None


@dataclass(frozen=True)
class RowHandle:
    name: str
    owner: RecordHandle
    path: str
    header: tuple
    key_columns: tuple
    key: tuple
    cells: Mapping
    section: str | None = None
    file: str | None = None
    key_mode: str | None = None
    #: Set for a ``tasks.md`` task card: ``(plan, task id, committed status or
    #: None, observed event ref commit or None)``. Its ``Progress`` cell is
    #: projected from the plan's authoritative task event ref and written there,
    #: bound to that commit; the file may not carry the column at all.
    card: tuple | None = None


@dataclass(frozen=True)
class ConfirmedResult:
    operation_id: str
    payload_digest: str = ""
    target_identity: str = ""
    values: Mapping = field(default_factory=dict)
    evidence: str = ""


@dataclass(frozen=True)
class StateRead:
    values: Mapping = field(default_factory=lambda: MappingProxyType({}))
    findings: tuple = ()


@dataclass(frozen=True)
class DecisionEvidence:
    evidence: str = ""
    found: bool = True


@dataclass(frozen=True)
class MissingDecision:
    reason: str = ""


@dataclass(frozen=True)
class RuleEntry:
    func: object
    result_fields: tuple = ()
    source: str = ""


@dataclass(frozen=True)
class RuleRegistry:
    readers: Mapping = field(default_factory=lambda: MappingProxyType({}))
    predicates: Mapping = field(default_factory=lambda: MappingProxyType({}))
    effects: Mapping = field(default_factory=lambda: MappingProxyType({}))
    decisions: Mapping = field(default_factory=lambda: MappingProxyType({}))


@dataclass(frozen=True)
class Invocation:
    command: str
    root: Path
    arguments: Mapping
    records: tuple = ()
    workspace: object = None


@dataclass(frozen=True)
class Context:
    root: Path
    command: str
    arguments: Mapping
    state: Mapping
    bindings: Mapping
    actor: tuple | None = None
    invocation: object = None


def declaration_stems(root: Path, directory: str) -> set[str]:
    """Filename identities only; reads no declaration and loads nothing."""
    folder = Path(root).joinpath(*directory.split("/"))
    try:
        if folder.is_symlink() or not folder.is_dir():
            return set()
        return {child.stem for child in folder.iterdir()
                if child.name.endswith(".toml")}
    except OSError:
        return set()


def _contained_file(root: Path, relative: str) -> Path | None:
    if _path_reason(relative, allow_dot=False):
        return None
    path = root.joinpath(*relative.split("/"))
    current = root
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            return None
    if not path.resolve().is_relative_to(root):
        return None
    return path


def load_declaration_workspace(root):
    """Resolve workspace config without importing the adapter module."""
    from .config import Workspace as _Workspace, _read_validator
    validator = _read_validator(root)
    config, _authored, _adapter_path = validator.declaration()
    return _Workspace(Path(root).resolve(), config, validator.source,
                      MappingProxyType({}))




def _validate_valueref(v, key, fail, *, args, bindings, effects=(), allow_result=True,
                       self_effect=None):
    if not isinstance(v, dict) or len(v) != 1:
        fail(key, "value reference must be a table with exactly one of literal, arg, binding, state, result")
        return
    kind, value = next(iter(v.items()))
    if kind == "literal":
        if isinstance(value, float):
            fail(key, "literal must be ordinary TOML data without floats")
        return
    if kind == "arg":
        if not isinstance(value, str) or value not in args:
            fail(key, f"unknown argument {value!r}")
        return
    if kind == "binding":
        if not isinstance(value, str) or value not in bindings:
            fail(key, f"unknown binding {value!r}")
        return
    if kind == "state":
        if not isinstance(value, str) or not _STATE_PATH.fullmatch(value):
            fail(key, f"invalid state field path {value!r}")
        return
    if kind == "result":
        if not allow_result:
            fail(key, "result references are not allowed here")
            return
        if not isinstance(value, str) or "." not in value:
            fail(key, f"invalid result reference {value!r}; expected effect-id.field")
            return
        effect_id, field_name = value.split(".", 1)
        allowed = set(effects) | ({self_effect} if self_effect else set())
        if effect_id not in allowed:
            fail(key, f"result reference {value!r} does not name an earlier effect")
        if not _STATE_PATH.fullmatch(field_name):
            fail(key, f"invalid result field {field_name!r}")
        return
    fail(key, f"unknown value reference kind {kind!r}")


def _validate_input_value(value, key, fail, **ctx):
    # Nested inputs/row-update maps are field-name-to-ValueRef maps (§3.2);
    # only a one-key map naming a reference kind is itself a ValueRef.
    if isinstance(value, dict):
        if len(value) == 1 and next(iter(value)) in (
                "literal", "arg", "binding", "state", "result"):
            _validate_valueref(value, key, fail, **ctx)
            return
        for name, item in value.items():
            _validate_input_value(item, key + (name,), fail, **ctx)
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_input_value(item, key + (index,), fail, **ctx)
        return
    _validate_valueref(value, key, fail, **ctx)


def _validate_inputs(inputs, key, fail, **ctx):
    if inputs is None:
        return {}
    if not isinstance(inputs, dict):
        fail(key, "inputs must be a table")
        return {}
    for name, value in inputs.items():
        _validate_input_value(value, key + (name,), fail, **ctx)
    return inputs


def _parse_declaration(data, source: DeclarationSourceMap, stem: str, rel: str):
    from . import builtins as _builtins

    errors: list[LocatedError] = []

    def fail(key, message: str):
        errors.append(_err(source, key, message))

    if not isinstance(data, dict):
        fail((), "declaration must be a table")
        return None, errors
    data, errors = check(data, DECLARATION, source=source, errors=errors)
    if type(data.get("version")) is not int or data.get("version") != 1:
        fail(("version",), "unsupported declaration version; expected 1")
    name = data.get("name") if isinstance(data.get("name"), str) else ""
    if not _NAME.fullmatch(name or ""):
        fail(("name",), f"invalid command name {name!r}")
    elif name != stem:
        fail(("name",), f"command name {name!r} must equal file stem {stem!r}")
    description, errors = check(data.get("description", ""), _DESCRIPTION,
                                key=("description",), source=source, errors=errors)
    # arguments
    raw_args = data.get("arguments", [])
    arguments = []
    arg_names: set[str] = set()
    flags_seen: set[str] = set()
    positions: list[int] = []
    if not isinstance(raw_args, list):
        fail(("arguments",), "arguments must be an array")
        raw_args = []
    for i, entry in enumerate(raw_args):
        key = ("arguments", i)
        entry, errors = check(
            entry, Shape(("name", "type", "position", "flags", "required",
                          "repeat", "choices", "default", "help"), ("name", "type")),
            key=key, source=source, errors=errors)
        aname = entry.get("name")
        if not isinstance(aname, str) or not _NAME.fullmatch(aname or ""):
            fail(key + ("name",), f"invalid argument name {aname!r}")
        elif aname in arg_names:
            fail(key + ("name",), f"duplicate argument name {aname!r}")
        arg_names.add(aname if isinstance(aname, str) else "")
        atype = entry.get("type")
        if atype not in ("string", "integer", "boolean"):
            fail(key + ("type",), f"invalid argument type {atype!r}")
        has_pos = "position" in entry
        has_flags = "flags" in entry
        if has_pos == has_flags:
            fail(key, "argument requires exactly one of position or flags")
        if has_pos:
            pos = entry["position"]
            if type(pos) is not int or pos < 1:
                fail(key + ("position",), "position must be a positive integer")
            else:
                positions.append(pos)
            if atype == "boolean":
                fail(key, "boolean arguments must be flags")
        if has_flags:
            flags, errors = check(entry.get("flags"), _STRING_ARRAY,
                                  key=key + ("flags",), source=source, errors=errors)
            for fl in flags:
                if not fl.startswith("--") or len(fl) < 3 or any(c.isspace() for c in fl):
                    fail(key + ("flags",), f"invalid flag {fl!r}")
                if fl == "--dry-run":
                    fail(key + ("flags",), "--dry-run is reserved to the runner")
                if fl in flags_seen:
                    fail(key + ("flags",), f"duplicate flag {fl!r}")
                flags_seen.add(fl)
            if len(set(flags)) != len(flags):
                fail(key + ("flags",), "duplicate flag in argument")
        if "required" in entry and not isinstance(entry["required"], bool):
            fail(key + ("required",), "required must be a boolean")
        if "repeat" in entry:
            if not isinstance(entry["repeat"], bool):
                fail(key + ("repeat",), "repeat must be a boolean")
            elif entry["repeat"] and not has_flags:
                fail(key + ("repeat",), "repeat arguments must be flags")
        if "choices" in entry:
            choices = (check(entry["choices"], _STRING_ARRAY, key=key + ("choices",),
                             source=source, errors=errors)[0]
                       if atype == "string" else entry["choices"])
            if atype == "integer":
                if not isinstance(choices, list) or not choices or not all(type(c) is int for c in choices):
                    fail(key + ("choices",), "integer choices must be a nonempty array of integers")
            elif "default" in entry and entry["default"] is not None and choices and entry["default"] not in choices:
                fail(key + ("default",), "default must be one of choices")
        if "default" in entry and atype in ("string", "integer", "boolean"):
            default = entry["default"]
            ok = ((atype == "string" and isinstance(default, str))
                  or (atype == "integer" and type(default) is int)
                  or (atype == "boolean" and isinstance(default, bool))
                  or (entry.get("repeat") and isinstance(default, list)))
            if not ok:
                fail(key + ("default",), f"default must match type {atype}")
        if "help" in entry and not isinstance(entry["help"], str):
            fail(key + ("help",), "help must be a string")
        arguments.append(entry)
    if sorted(positions) != list(range(1, len(positions) + 1)):
        fail(("arguments",), "positional arguments must be contiguous from 1")
    arg_specs = {a["name"]: a for a in arguments
                 if isinstance(a.get("name"), str)}
    # state
    reader = None
    if "state" in data:
        state, errors = check(data["state"], Shape(("reader",), ("reader",)),
                              key=("state",), source=source, errors=errors)
        reader = state.get("reader")
        if not isinstance(reader, str) or not _RULE_NAME.fullmatch(reader or "") or ".." in (reader or ""):
            fail(("state", "reader"), f"invalid state reader name {reader!r}")
            reader = None
    # bindings
    raw_bindings = data.get("bindings", [])
    bindings = []
    binding_names: set[str] = set()
    binding_by_name: dict[str, dict] = {}
    if not isinstance(raw_bindings, list):
        fail(("bindings",), "bindings must be an array")
        raw_bindings = []
    for i, entry in enumerate(raw_bindings):
        key = ("bindings", i)
        if not isinstance(entry, dict):
            fail(key, "binding must be a table")
            continue
        bname = entry.get("name")
        kind = entry.get("kind")
        if not isinstance(bname, str) or not _NAME.fullmatch(bname or ""):
            fail(key + ("name",), f"invalid binding name {bname!r}")
        elif bname in binding_names:
            fail(key + ("name",), f"duplicate binding name {bname!r}")
        if kind == "record":
            entry, errors = check(
                entry, Shape(("name", "kind", "record_kind", "id"),
                             ("name", "kind", "record_kind", "id")),
                key=key, source=source, errors=errors)
            check(entry.get("record_kind", ""), _STRING, key=key + ("record_kind",),
                  source=source, errors=errors)
            _validate_valueref(entry.get("id"), key + ("id",), fail,
                               args=arg_names, bindings=set(binding_names),
                               allow_result=False)
        elif kind == "row":
            entry, errors = check(
                entry, Shape(("name", "kind", "owner", "file", "section",
                              "header", "key_columns", "key", "key_mode"),
                             ("name", "kind", "owner", "header", "key_columns", "key")),
                key=key, source=source, errors=errors)
            owner = entry.get("owner")
            if not isinstance(owner, str) or owner not in binding_by_name or binding_by_name[owner].get("kind") != "record":
                fail(key + ("owner",), f"row owner {owner!r} must name an earlier record binding")
            if "file" in entry:
                fval = entry["file"]
                if not isinstance(fval, str) or _path_reason(fval, allow_dot=False):
                    fail(key + ("file",), f"invalid contained sibling file {fval!r}")
            if "section" in entry:
                check(entry.get("section", ""), _STRING, key=key + ("section",),
                      source=source, errors=errors)
            header, errors = check(entry.get("header"), _STRING_ARRAY,
                                   key=key + ("header",), source=source, errors=errors)
            if header and len(set(header)) != len(header):
                fail(key + ("header",), "header columns must be unique")
            key_columns, errors = check(entry.get("key_columns"), _STRING_ARRAY,
                                        key=key + ("key_columns",), source=source, errors=errors)
            if not key_columns:
                fail(key + ("key_columns",), "key_columns must be nonempty")
            for col in key_columns:
                if header and col not in header:
                    fail(key + ("key_columns",), f"key column {col!r} is not in header")
            if len(set(key_columns)) != len(key_columns):
                fail(key + ("key_columns",), "key_columns must be unique")
            if "key_mode" in entry and entry["key_mode"] != "task-id":
                fail(key + ("key_mode",), f"unsupported key_mode {entry['key_mode']!r}")
            klist = entry.get("key")
            if not isinstance(klist, list) or len(klist) != len(key_columns):
                fail(key + ("key",), "key must supply one value per key column")
            else:
                for j, kval in enumerate(klist):
                    _validate_valueref(kval, key + ("key", j), fail, args=arg_names,
                                       bindings=set(binding_names), allow_result=False)
        else:
            fail(key + ("kind",), f"invalid binding kind {kind!r}; expected record or row")
            entry, errors = check(entry, _BINDING_ANY, key=key, source=source, errors=errors)
        if isinstance(bname, str):
            binding_names.add(bname)
            binding_by_name[bname] = entry
        bindings.append(entry)
    # authority
    authority = None
    if "authority" in data:
        akey = ("authority",)
        authority, errors = check(
            data["authority"], Shape(("actor", "allowed", "roles", "source"),
                                     ("actor", "allowed", "roles", "source")),
            key=akey, source=source, errors=errors)
        _validate_valueref(authority.get("actor"), akey + ("actor",), fail,
                           args=arg_names, bindings=binding_names, allow_result=False)
        _validate_valueref(authority.get("allowed"), akey + ("allowed",), fail,
                           args=arg_names, bindings=binding_names, allow_result=False)
        roles, errors = check(authority.get("roles"), _STRING_ARRAY,
                              key=akey + ("roles",), source=source, errors=errors)
        if not roles:
            fail(akey + ("roles",), "roles must be nonempty")
        check(authority.get("source", ""), _STRING, key=akey + ("source",),
              source=source, errors=errors)
    # guards
    raw_guards = data.get("guards", [])
    guards = []
    guard_ids: set[str] = set()
    override_args: set[str] = set()
    if not isinstance(raw_guards, list):
        fail(("guards",), "guards must be an array")
        raw_guards = []
    for i, entry in enumerate(raw_guards):
        key = ("guards", i)
        entry, errors = check(
            entry, Shape(("id", "builtin", "rule", "check", "inputs", "context",
                          "source", "satisfied_by", "override"), ("id", "source")),
            key=key, source=source, errors=errors)
        gid = entry.get("id")
        if not isinstance(gid, str) or not _NAME.fullmatch(gid or ""):
            fail(key + ("id",), f"invalid guard id {gid!r}")
        elif gid in guard_ids:
            fail(key + ("id",), f"duplicate guard id {gid!r}")
        guard_ids.add(gid if isinstance(gid, str) else "")
        kinds = [k for k in ("builtin", "rule", "check") if k in entry]
        if len(kinds) != 1:
            fail(key, "guard requires exactly one of builtin, rule or check")
        if "builtin" in entry and entry["builtin"] not in GUARD_BUILTINS:
            fail(key + ("builtin",), f"unknown guard builtin {entry['builtin']!r}")
        if "rule" in entry and (not isinstance(entry["rule"], str) or not _RULE_NAME.fullmatch(entry["rule"])):
            fail(key + ("rule",), f"invalid rule name {entry['rule']!r}")
        if "check" in entry and (not isinstance(entry["check"], str) or not entry["check"].strip()):
            fail(key + ("check",), "check must name a registered check")
        if "context" in entry and "check" not in entry:
            fail(key + ("context",), "context is allowed only for check guards")
        if "satisfied_by" in entry:
            if "rule" not in entry:
                fail(key + ("satisfied_by",), "satisfied_by is allowed only for rule guards")
            names, errors = check(entry["satisfied_by"], _STRING_ARRAY,
                                  key=key + ("satisfied_by",), source=source, errors=errors)
            for nm in names:
                if not _RULE_NAME.fullmatch(nm):
                    fail(key + ("satisfied_by",), f"invalid decision reader name {nm!r}")
        _validate_inputs(entry.get("inputs"), key + ("inputs",), fail, args=arg_names,
                         bindings=binding_names, allow_result=False)
        if entry.get("builtin") == "path-exists":
            _validate_path_exists_inputs(entry.get("inputs"), key + ("inputs",),
                                         fail, binding_by_name)
        if "override" in entry:
            _validate_guard_override(entry, key, arg_specs, override_args, _builtins,
                                     fail, source, errors)
        if "context" in entry and isinstance(entry["context"], dict):
            for cname, cval in entry["context"].items():
                if cname not in ("base", "event", "body_file"):
                    fail(key + ("context", cname), f"unknown check context key {cname!r}")
                _validate_valueref(cval, key + ("context", cname), fail, args=arg_names,
                                   bindings=binding_names, allow_result=False)
        elif "context" in entry:
            fail(key + ("context",), "context must be a table")
        guards.append(entry)
    # effects
    raw_effects = data.get("effects", [])
    effects = []
    effect_ids: list[str] = []
    if not isinstance(raw_effects, list):
        fail(("effects",), "effects must be an array")
        raw_effects = []
    if raw_effects and "authority" not in data:
        fail(("effects", 0), "missing-authority: effectful declaration must declare [authority]")
    for i, entry in enumerate(raw_effects):
        key = ("effects", i)
        entry, errors = check(
            entry, Shape(("id", "builtin", "rule", "inputs", "purpose", "record",
                          "requires", "list_join"), ("id",)),
            key=key, source=source, errors=errors)
        eid = entry.get("id")
        if not isinstance(eid, str) or not _NAME.fullmatch(eid or ""):
            fail(key + ("id",), f"invalid effect id {eid!r}")
        elif eid in effect_ids:
            fail(key + ("id",), f"duplicate effect id {eid!r}")
        kinds = [k for k in ("builtin", "rule") if k in entry]
        if len(kinds) != 1:
            fail(key, "effect requires exactly one of builtin or rule")
        if "builtin" in entry and entry["builtin"] not in EFFECT_BUILTINS:
            fail(key + ("builtin",), f"unknown effect builtin {entry['builtin']!r}")
        if "list_join" in entry:
            lj = entry["list_join"]
            if entry.get("builtin") not in _builtins.LIST_JOIN_EFFECTS:
                fail(key + ("list_join",),
                     "list_join is allowed only on a data-writing builtin")
            elif not isinstance(lj, str) or lj not in _builtins.LIST_JOIN_POLICIES:
                fail(key + ("list_join",), f"unknown list_join policy {lj!r}")
            elif lj == "newline" and entry.get("builtin") != "record-template":
                fail(key + ("list_join",),
                     "the 'newline' policy is allowed only on record-template")
        if "rule" in entry and (not isinstance(entry["rule"], str) or not _RULE_NAME.fullmatch(entry["rule"])):
            fail(key + ("rule",), f"invalid rule name {entry['rule']!r}")
        if "purpose" in entry and entry["purpose"] != "fix":
            fail(key + ("purpose",), f"invalid effect purpose {entry['purpose']!r}")
        req = entry.get("requires", [])
        if not isinstance(req, list) or not all(isinstance(r, str) for r in req):
            fail(key + ("requires",), "requires must be an array of earlier effect ids")
        else:
            for r in req:
                base_id = r[:-len(".record")] if r.endswith(".record") else r
                if base_id not in effect_ids:
                    fail(key + ("requires",), f"requires {r!r} does not name an earlier effect")
        ctx = dict(args=arg_names, bindings=binding_names, effects=tuple(effect_ids),
                   allow_result=True, self_effect=eid if isinstance(eid, str) else None)
        if entry.get("builtin") == "append-row":
            _validate_append_inputs(entry.get("inputs"), key + ("inputs",), fail,
                                    binding_by_name, ctx)
        else:
            _validate_inputs(entry.get("inputs"), key + ("inputs",), fail,
                             args=arg_names, bindings=binding_names,
                             effects=tuple(effect_ids), allow_result=True)
        if "record" in entry:
            rkey = key + ("record",)
            record, errors = check(entry["record"], Shape(("target", "values"),
                                                          ("target", "values")),
                                   key=rkey, source=source, errors=errors)
            target = record.get("target")
            if not isinstance(target, str) or target not in binding_by_name:
                fail(rkey + ("target",), f"record target {target!r} is not a declared binding")
            elif binding_by_name[target].get("kind") == "row":
                for fname in (record.get("values") or {}):
                    if fname in (binding_by_name[target].get("key_columns") or []):
                        fail(rkey + ("values", fname), f"record field {fname!r} is a key column")
            values = record.get("values")
            if not isinstance(values, dict) or not values:
                fail(rkey + ("values",), "record values must be a nonempty table")
            else:
                for fname, fval in values.items():
                    _validate_valueref(fval, rkey + ("values", fname), fail,
                                       args=arg_names, bindings=binding_names,
                                       effects=tuple(effect_ids), allow_result=True,
                                       self_effect=eid if isinstance(eid, str) else None)
        if isinstance(eid, str):
            effect_ids.append(eid)
        effects.append(entry)
    if errors:
        return None, errors
    decl = Declaration(name, description, rel, source,
                       MappingProxyType(dict(data)),
                       tuple(arguments), reader, tuple(bindings),
                       authority, tuple(guards), tuple(effects))
    return decl, []


def _validate_append_inputs(inputs, key, fail, binding_by_name, ctx):
    if not isinstance(inputs, dict):
        fail(key, "append-row inputs must be a table")
        return
    allowed = {"owner", "file", "section", "header", "key_columns", "row"}
    for nm in inputs:
        if nm not in allowed:
            fail(key + (nm,), f"unknown append-row input {nm!r}")
    for nm in ("owner", "header", "key_columns", "row"):
        if nm not in inputs:
            fail(key, f"append-row missing required input {nm!r}")
    owner = inputs.get("owner")
    if owner is not None:
        _validate_valueref(owner, key + ("owner",), fail, args=ctx["args"],
                           bindings=set(ctx["bindings"]), allow_result=False)
        if isinstance(owner, dict) and set(owner) == {"binding"}:
            target = binding_by_name.get(owner["binding"])
            if target is None or target.get("kind") != "record":
                fail(key + ("owner",), "append-row owner must name an earlier record binding")
    if "file" in inputs:
        fval = inputs["file"]
        _validate_valueref(fval, key + ("file",), fail, args=ctx["args"],
                           bindings=set(ctx["bindings"]), allow_result=False)
        if isinstance(fval, dict) and set(fval) == {"literal"}:
            lit = fval["literal"]
            if not isinstance(lit, str) or _path_reason(lit, allow_dot=False):
                fail(key + ("file",), f"invalid append-row file {lit!r}")
    if "section" in inputs:
        _validate_valueref(inputs["section"], key + ("section",), fail, args=ctx["args"],
                           bindings=set(ctx["bindings"]), allow_result=False)
    header = None
    header_ref = inputs.get("header")
    if isinstance(header_ref, dict) and set(header_ref) == {"literal"}:
        header = header_ref["literal"]
        if not isinstance(header, list) or not header or not all(isinstance(x, str) and x for x in header):
            fail(key + ("header",), "append-row header must be a nonempty literal array of strings")
            header = None
        elif len(set(header)) != len(header):
            fail(key + ("header",), "append-row header columns must be unique")
    elif header_ref is not None:
        _validate_valueref(header_ref, key + ("header",), fail, args=ctx["args"],
                           bindings=set(ctx["bindings"]), allow_result=False)
    kc_ref = inputs.get("key_columns")
    if isinstance(kc_ref, dict) and set(kc_ref) == {"literal"}:
        kc = kc_ref["literal"]
        if not isinstance(kc, list) or not kc or not all(isinstance(x, str) and x for x in kc):
            fail(key + ("key_columns",), "append-row key_columns must be a nonempty literal array")
        else:
            if len(set(kc)) != len(kc):
                fail(key + ("key_columns",), "append-row key_columns must be unique")
            if header is not None:
                for col in kc:
                    if col not in header:
                        fail(key + ("key_columns",), f"key column {col!r} is not in append-row header")
    elif kc_ref is not None:
        _validate_valueref(kc_ref, key + ("key_columns",), fail, args=ctx["args"],
                           bindings=set(ctx["bindings"]), allow_result=False)
    row = inputs.get("row")
    if not isinstance(row, dict):
        fail(key + ("row",), "append-row row must be a fully supplied field map")
    else:
        if header is not None and set(row) != set(header):
            fail(key + ("row",), "append-row row must supply every header column exactly")
        for fname, fval in row.items():
            _validate_valueref(fval, key + ("row", fname), fail, args=ctx["args"],
                               bindings=set(ctx["bindings"]), effects=(), allow_result=False)


def _validate_path_exists_inputs(inputs, key, fail, binding_by_name):
    """Path-exists-specific shape on top of the generic input validation."""
    if not isinstance(inputs, dict):
        fail(key, "path-exists inputs must be a table")
        return
    for nm in inputs:
        if nm not in {"path", "base", "record", "allow_dir"}:
            fail(key + (nm,), f"unknown path-exists input {nm!r}")
    if "path" not in inputs:
        fail(key, "path-exists requires input 'path'")
    base = inputs.get("base")
    base_value = (base.get("literal")
                  if isinstance(base, dict) and set(base) == {"literal"} else None)
    if base is not None and base_value not in ("root", "record"):
        fail(key + ("base",), "path-exists base must be the literal 'root' or 'record'")
    if base_value == "record":
        if "record" not in inputs:
            fail(key, "path-exists base 'record' requires input 'record'")
    elif "record" in inputs:
        fail(key + ("record",), "path-exists record is allowed only when base is 'record'")
    if "record" in inputs:
        rec = inputs["record"]
        if isinstance(rec, dict) and set(rec) == {"binding"}:
            target = binding_by_name.get(rec["binding"])
            if target is None or target.get("kind") != "record":
                fail(key + ("record",), "path-exists record must name a record binding")
        else:
            fail(key + ("record",), "path-exists record must be a binding reference")
    if "allow_dir" in inputs:
        ad = inputs["allow_dir"]
        if not (isinstance(ad, dict) and set(ad) == {"literal"}
                and isinstance(ad["literal"], bool)):
            fail(key + ("allow_dir",), "path-exists allow_dir must be a literal boolean")


def _validate_guard_override(entry, key, arg_specs, override_args, builtins_module,
                             fail, source, errors):
    """Validate one optional ``[guards.override]`` against its guard and args."""
    okey = key + ("override",)
    ov, errors = check(entry["override"], Shape(("arg", "min_length", "codes"),
                                                ("arg", "min_length", "codes")),
                       key=okey, source=source, errors=errors)
    builtin = entry.get("builtin")
    overridable = builtins_module.OVERRIDABLE_GUARD_CODES
    if builtin not in overridable:
        label = builtin or entry.get("rule") or entry.get("check")
        fail(okey, f"override is not allowed on guard {label!r}")
        return
    allowed_codes = overridable[builtin]
    arg = ov.get("arg")
    if isinstance(arg, str):
        if arg in override_args:
            fail(okey + ("arg",), f"override argument {arg!r} already backs another guard")
        override_args.add(arg)
    if not isinstance(arg, str) or not _NAME.fullmatch(arg or ""):
        fail(okey + ("arg",), f"invalid override argument name {arg!r}")
    elif arg not in arg_specs:
        fail(okey + ("arg",), f"unknown argument {arg!r}")
    else:
        spec = arg_specs[arg]
        if spec.get("type") != "string":
            fail(okey + ("arg",), "override argument must be a string argument")
        if spec.get("required"):
            fail(okey + ("arg",), "override argument must be optional")
        if spec.get("repeat"):
            fail(okey + ("arg",), "override argument must not repeat")
        if "default" in spec:
            fail(okey + ("arg",), "override argument must not have a default")
    min_length = ov.get("min_length")
    if type(min_length) is not int or not 1 <= min_length <= 1024:
        fail(okey + ("min_length",), "min_length must be an integer between 1 and 1024")
    codes = ov.get("codes")
    if (not isinstance(codes, list) or not codes
            or not all(isinstance(c, str) and c.strip() for c in codes)):
        fail(okey + ("codes",), "codes must be a nonempty array of strings")
    elif len(set(codes)) != len(codes):
        fail(okey + ("codes",), "codes must be unique")
    else:
        for code in codes:
            if code not in allowed_codes:
                fail(okey + ("codes",),
                     f"code {code!r} is not overridable for {builtin!r}")


def discover_declarations(root: Path, directory: str | None, *,
                          config_source: DeclarationSourceMap | None = None):
    """Module-free structural discovery. Returns (declarations, errors)."""
    if not directory:
        return (), ()
    root = Path(root)
    errors: list[LocatedError] = []
    source = config_source or DeclarationSourceMap(
        "otto.toml", MappingProxyType({(): 1}))
    if _path_reason(directory, allow_dot=False):
        errors.append(_err(source, ("transitions", "directory"),
                           f"invalid transitions directory {directory!r}"))
        return (), tuple(errors)
    folder = root
    for part in directory.split("/"):
        folder = folder / part
        if folder.is_symlink():
            errors.append(_err(source, ("transitions", "directory"),
                               "transitions directory must not traverse symlinks"))
            return (), tuple(errors)
    if not folder.exists():
        return (), ()
    if not folder.is_dir():
        errors.append(_err(source, ("transitions", "directory"),
                           "transitions directory must name a directory"))
        return (), tuple(errors)
    try:
        children = sorted(folder.iterdir(), key=lambda p: p.name)
    except OSError as exc:
        errors.append(_err(source, ("transitions", "directory"),
                           f"cannot read transitions directory: {exc}"))
        return (), tuple(errors)
    declarations = []
    seen: dict[str, str] = {}
    for child in children:
        if not child.name.endswith(".toml"):
            continue
        rel = child.relative_to(root).as_posix()
        if child.is_symlink():
            errors.append(LocatedError(SourceLocation(rel, 1),
                                       "declaration must not be a symlink"))
            continue
        try:
            mode = child.stat().st_mode
        except OSError as exc:
            errors.append(LocatedError(SourceLocation(rel, 1),
                                       f"cannot read declaration: {exc}"))
            continue
        if not stat.S_ISREG(mode):
            errors.append(LocatedError(SourceLocation(rel, 1),
                                       "declaration must be a regular file"))
            continue
        if not child.resolve().is_relative_to(root):
            errors.append(LocatedError(SourceLocation(rel, 1),
                                       "declaration must resolve inside the workspace root"))
            continue
        try:
            data, smap = read_declaration(child, display_path=rel)
        except LocatedError as exc:
            errors.append(exc)
            continue
        decl, ferrs = _parse_declaration(data, smap, child.stem, rel)
        errors.extend(ferrs)
        if decl is not None:
            if decl.name in seen:
                errors.append(_err(smap, ("name",),
                                   f"duplicate declaration name {decl.name!r}"))
            else:
                seen[decl.name] = rel
                declarations.append(decl)
    declarations.sort(key=lambda d: d.path)
    return tuple(declarations), tuple(errors)


def discover(workspace: Workspace):
    reg = workspace.config.transitions
    if reg is None or not reg.directory:
        return (), ()
    return discover_declarations(workspace.root, reg.directory,
                                 config_source=workspace.source_map)


def resolve_declared(workspace: Workspace, name: str):
    """Return (declaration, None), (None, error), or None when not declared."""
    reg = workspace.config.transitions
    if reg is None or not reg.directory:
        return None
    if name not in declaration_stems(workspace.root, reg.directory):
        return None
    declarations, errors = discover(workspace)
    for decl in declarations:
        if decl.name == name:
            # Legacy collision is an invoke-time error, never fallback.
            if reg.register is not None:
                from .transitions import workspace_registry as _legacy
                try:
                    legacy = _legacy(workspace)
                except Exception as exc:
                    return None, str(exc)
                if any(entry.name == name for entry in legacy):
                    return None, (f"transition {name!r} is both declared and "
                                  "legacy-registered; remove one registration")
            return decl, None
    rel_errors = [e for e in errors
                  if e.source.path.endswith(f"/{name}.toml") or e.source.path == f"{reg.directory}/{name}.toml"]
    if rel_errors:
        return None, "; ".join(str(e) for e in rel_errors)
    return None, f"declaration for {name!r} is malformed"


#: Effect builtins that write a row of a record's table. A pack may reach them
#: only through its one guarded finding-intake transition.
ROW_WRITERS = frozenset({"set-field", "update-row", "append-row", "tick-row"})
_PROTECTED_PREFIXES = (".otto/", "otto.toml")


def _pack_refusals(decl: Declaration):
    """Static refusals for a pack transition, yielded as (key, message).

    Runs before any rule is loaded or any effect is built, so a refused pack
    transition never spawns anything.
    """
    pack = decl.pack
    for i, g in enumerate(decl.guards):
        if "override" in g:
            yield (("guards", i, "override"),
                   f"pack {pack.pack!r} transition {decl.name!r}: a guard override "
                   "is not available to a pack transition")
    for i, e in enumerate(decl.effects):
        builtin = e.get("builtin")
        if builtin in ROW_WRITERS and not pack.guarded:
            yield (("effects", i, "builtin"),
                   f"pack {pack.pack!r} transition {decl.name!r}: direct mutator "
                   f"{builtin!r} is refused; only a guarded finding-intake "
                   "transition writes the task table")
        if builtin == "record-template":
            ref = (e.get("inputs") or {}).get("path")
            literal = ref.get("literal") if isinstance(ref, dict) and set(ref) == {"literal"} else None
            if not isinstance(literal, str):
                yield (("effects", i, "inputs", "path"),
                       f"pack {pack.pack!r} transition {decl.name!r}: a pack "
                       "record-template path must be a literal")
            else:
                normal = literal.replace("\\", "/")
                while normal.startswith("./"):
                    normal = normal[2:]
                if any(normal == p.rstrip("/") or normal.startswith(p)
                       for p in _PROTECTED_PREFIXES):
                    yield (("effects", i, "inputs", "path"),
                           f"pack {pack.pack!r} transition {decl.name!r}: config write "
                           f"to {literal!r} is refused")


def _declared_rule_names(decl: Declaration) -> set[str]:
    names = {decl.state_reader} if decl.state_reader else set()
    for g in decl.guards:
        if "rule" in g:
            names.add(g["rule"])
        names.update(g.get("satisfied_by", []) or [])
    names.update(e["rule"] for e in decl.effects if "rule" in e)
    return names


def discover_pack_declarations(transitions, *, existing_names=(), host_capabilities=()):
    """Parse pack-contributed transitions. Returns (declarations, errors).

    Same module-free structural contract as :func:`discover_declarations`:
    nothing is loaded or run. Refused here, each at the declaration's own
    line: a name already declared (by the workspace, a legacy registration
    or another pack), an actor the declaration's ``[authority]`` does not
    confine itself to, and a ``requires.capabilities`` entry the host
    template does not provide. ``transitions`` order is irrelevant: the
    result sorts by ``(pack, id)``.
    """
    host = set(host_capabilities)
    seen = set(existing_names)
    declarations: list[Declaration] = []
    errors: list[LocatedError] = []
    for pt in sorted(transitions, key=lambda t: (t.pack, t.id)):
        try:
            data, smap = read_declaration(pt.path, display_path=pt.display)
        except LocatedError as exc:
            errors.append(exc)
            continue
        decl, ferrs = _parse_declaration(data, smap, pt.id, pt.display)
        errors.extend(ferrs)
        if decl is None:
            continue
        decl = replace(decl, pack=pt)
        if decl.name in seen:
            errors.append(_err(smap, ("name",),
                               f"pack {pt.pack!r} transition {decl.name!r} collides with "
                               "an already declared transition name"))
            continue
        local: list[LocatedError] = []
        roles = list((decl.authority or {}).get("roles") or [])
        if [_canonical_role_word(r) for r in roles] != [_canonical_role_word(pt.actor)]:
            local.append(_err(smap, ("authority", "roles") if decl.authority else ("name",),
                              f"pack {pt.pack!r} transition {decl.name!r}: [authority] roles "
                              f"must be exactly the manifest actor {pt.actor!r}"))
        missing = sorted(set(pt.requires_capabilities) - host)
        if missing:
            local.append(_err(smap, ("name",),
                              f"pack {pt.pack!r} transition {decl.name!r}: host template "
                              f"does not provide requires.capabilities {', '.join(missing)}"))
        if local:
            errors.extend(local)
            continue
        seen.add(decl.name)
        declarations.append(decl)
    return tuple(declarations), tuple(errors)


def discover_composed(workspace: Workspace, transitions, *, host_capabilities=()):
    """Workspace declarations plus the selected packs' transitions.

    A workspace or legacy name always wins a collision; the pack side is the
    one refused, so a pack can never shadow a workspace transition.
    """
    own, own_errors = discover(workspace)
    names = {d.name for d in own}
    reg = workspace.config.transitions
    if reg is not None and reg.register is not None:
        from .transitions import workspace_registry as _legacy
        try:
            names.update(entry.name for entry in _legacy(workspace))
        except Exception as exc:
            own_errors = tuple(own_errors) + (workspace.source_map.error(
                ("transitions", "register"), str(exc)),)
    packed, pack_errors = discover_pack_declarations(
        transitions, existing_names=names, host_capabilities=host_capabilities)
    return (tuple(own) + packed, tuple(own_errors) + pack_errors)


def _entry(value):
    if isinstance(value, RuleEntry):
        return value
    func = getattr(value, "func", value)
    fields = tuple(getattr(value, "result_fields", ()) or ())
    return RuleEntry(func, fields, str(getattr(value, "source", "") or ""))


def _arity(func, expected: int) -> bool:
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):
        return True
    params = [p for p in sig.parameters.values()
              if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    if any(p.kind == p.VAR_POSITIONAL for p in sig.parameters.values()):
        return True
    return len(params) == expected


def _packaged_dispatch_rules(workspace: Workspace) -> RuleRegistry:
    """The packaged dispatch rules factory: `[dispatch]` needs no dev module.

    Named as `rules = "packaged:dispatch"`. It composes the packaged dispatch
    machinery over the workspace's declared manifest, so a workspace can
    declare dispatch without an adapter module of its own.
    """
    from .packs.delivery.dispatch_commands import bind_command_rules, register_command_decisions
    from .packs.delivery.dispatch_ports import bind_dispatch_rules

    if workspace.config.dispatch is None:
        return RuleRegistry()
    return bind_command_rules(
        bind_dispatch_rules(workspace, register_command_decisions(RuleRegistry())))


#: The optional workspace-adapter export that supplies the ``[dispatch]`` domain
#: ports (``cards``/``actors``/``boards``/``authority``/``proofs``/…) for a
#: workspace whose ``rules = "packaged:software"``. Its registry is merged
#: beneath the packaged dispatch composition, so the manifest's ``[bindings]``
#: resolve through the same lookup a workspace adapter uses. Absent, a
#: ``[dispatch]`` workspace resolves only the packaged defaults and fails closed
#: on any binding it cannot provide.
SOFTWARE_DISPATCH_EXPORT = "software_dispatch_rules"

#: The optional workspace-adapter export that supplies the ``[dispatch]`` board
#: reader -- the invocation-local ``hb_reader`` factory ``bind_dispatch_rules``
#: memoizes -- for a workspace whose ``rules = "packaged:software"``. It lets a
#: workspace (or a test rig) point the packaged dispatch composition at a
#: non-``gh`` transport without an edit to ``otto/dispatch_ports.py``. Absent,
#: the packaged factory keeps ``boards.default_board_reader()``.
SOFTWARE_BOARD_READER_EXPORT = "software_board_reader"

#: The delivery lifecycle's declarations. ``software.lifecycle`` reads the
#: policy export for its own allowlist (task-close, review-start, review-verdict,
#: project-complete); the engine composes the same channel for the rest of the
#: lifecycle, which reads the same trusted facts.
LIFECYCLE_COMMANDS = frozenset({
    "task-claim", "task-release", "task-close", "task-accept",
    "review-start", "review-verdict", "submit",
})


def _adapter_dispatch_registry(workspace: Workspace) -> RuleRegistry:
    """The workspace adapter's optional ``[dispatch]`` port registry, or empty."""
    if workspace.config.adapters is None or workspace._module is None:
        return RuleRegistry()
    export = getattr(workspace._module, SOFTWARE_DISPATCH_EXPORT, None)
    if not callable(export):
        return RuleRegistry()
    supplied = export(workspace)
    if isinstance(supplied, RuleRegistry):
        return supplied
    if isinstance(supplied, Mapping):
        return RuleRegistry(supplied.get("readers", {}), supplied.get("predicates", {}),
                            supplied.get("effects", {}), supplied.get("decisions", {}))
    raise workspace.source_map.error(
        ("adapters", "module"),
        f"export {SOFTWARE_DISPATCH_EXPORT!r} must return a rule registry")


def _adapter_board_reader(workspace: Workspace):
    """The workspace adapter's optional ``software_board_reader`` factory, or None."""
    if workspace.config.adapters is None or workspace._module is None:
        return None
    export = getattr(workspace._module, SOFTWARE_BOARD_READER_EXPORT, None)
    if export is None:
        return None
    if not callable(export):
        raise workspace.source_map.error(
            ("adapters", "module"),
            f"export {SOFTWARE_BOARD_READER_EXPORT!r} must be an invocation-local reader factory")
    return export


def _packaged_software_rules(workspace: Workspace, composed=None, *,
                             dispatch: RuleRegistry | None = None) -> RuleRegistry:
    """The packaged software rules factory: `software.lifecycle` needs no adapter.

    Named as `rules = "packaged:software"`. It supplies the lifecycle reader the
    selected software workspace's dispatch manifests declare (``[state] reader =
    "software.lifecycle"``). For ``task-close`` the reader joins the authored
    pack to the workspace's declared ``[dispatch]`` snapshot and its
    ``software_proofs`` export through ``software_close_state``; every other
    command is the pack reader alone. Without the declared dispatch binding the
    join fails closed, so a plain selected workspace needs no adapter module of
    its own.

    A workspace that declares ``[dispatch]`` supplies its domain ports through
    the optional ``software_dispatch_rules`` adapter export (mirroring
    ``[transitions].rules``); the packaged factory only composes them. A
    caller may pass the ``[dispatch]`` machinery already composed as
    ``dispatch``; the packaged lifecycle reader is then bound to that
    registry's snapshot instead of a second composition.
    """
    from .packs.delivery.software_lifecycle import POLICY_EXPORT, software_lifecycle_reader

    if dispatch is None:
        dispatch = RuleRegistry()
        if workspace.config.dispatch is not None:
            from .packs.delivery.dispatch_commands import bind_command_rules, register_command_decisions
            from .packs.delivery.dispatch_ports import bind_dispatch_rules
            supplied = _adapter_dispatch_registry(workspace)
            dispatch = bind_command_rules(
                bind_dispatch_rules(workspace, register_command_decisions(supplied),
                                    hb_reader=_adapter_board_reader(workspace)))
    snapshot = dispatch.readers.get("dispatch.snapshot")
    readers = dict(dispatch.readers)
    readers["software.lifecycle"] = RuleEntry(
        _trusted_lifecycle_state(
            workspace, snapshot.func if snapshot else None,
            software_lifecycle_reader(workspace, snapshot.func if snapshot else None,
                                      composed=composed)),
        source="packaged:software")
    return RuleRegistry(readers, dict(dispatch.predicates),
                        dict(dispatch.effects), dict(dispatch.decisions))


def _trusted_lifecycle_state(workspace: Workspace, snapshot_reader, base):
    """Compose the workspace's trusted ``software_policy`` for the whole lifecycle.

    ``software.lifecycle`` reads that one trusted channel for its own
    policy-command allowlist; the delivery lifecycle's other declarations
    (``task-accept``, ``task-claim``, ``task-release``, ``submit``) also read the
    trusted ``head`` and ``board.repository``/``board.number`` it supplies, and
    had no source for them on the packaged path. The engine composes the same
    channel for every lifecycle command and stays fail-closed: with no export, no
    snapshot or an unreadable one it fabricates nothing, so a declaration that
    needs trusted state refuses on the absent value rather than passing.
    """
    from .packs.delivery.software_lifecycle import POLICY_EXPORT
    module = getattr(workspace, "_module", None)
    export = getattr(module, POLICY_EXPORT, None) if module is not None else None
    if not callable(export):
        return base

    def session_for(invocation):
        # The export's ``session`` is the TD one when the workspace composes a
        # ``[dispatch]`` snapshot and ``None`` otherwise; an export that needs a
        # session it did not get raises, and the read above fails closed.
        if snapshot_reader is None:
            return None
        from .packs.delivery.dispatch_commands import CapacityStore, CommandInputs, Session, command_port
        value = snapshot_reader(invocation)
        ports = value.values["dispatch_ports"]
        inputs = command_port(ports, invocation, "command_inputs", CommandInputs)
        store = command_port(ports, invocation, "command_store", CapacityStore)
        return Session(invocation, value.values["snapshot"], ports, inputs, store)

    def reader(invocation):
        state = base(invocation)
        if not isinstance(state, StateRead) or invocation.command not in LIFECYCLE_COMMANDS:
            return state
        try:
            mapping = export(invocation, session_for(invocation))
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            return state
        if not isinstance(mapping, Mapping):
            return state
        return StateRead({**dict(mapping), **dict(state.values)}, state.findings)
    return reader


PACKAGED_RULES = MappingProxyType({"dispatch": _packaged_dispatch_rules,
                                   "software": _packaged_software_rules})


def packaged_rule_fallback(workspace: Workspace, *, composed=None) -> RuleRegistry:
    """Packaged rules filling the names a workspace's own ``[transitions] rules`` omits.

    Offered only for a declaration resolved from packaged code, and always
    merged *beneath* the workspace's own registry: a workspace rule wins, and a
    workspace-authored declaration naming an unknown rule is still refused. A
    workspace whose registry already composed its ``[dispatch]`` machinery
    supplies that side, so the packaged ``software.lifecycle`` reader is bound
    over the snapshot it resolved.
    """
    try:
        dispatch: RuleRegistry | None = load_rule_registry(workspace, composed=composed)
    except Exception:
        dispatch = None
    return _packaged_software_rules(workspace, composed, dispatch=dispatch)


def _merge_registries(primary: RuleRegistry, fallback: RuleRegistry | None) -> RuleRegistry:
    """``primary``, with ``fallback`` supplying only the names ``primary`` omits."""
    if fallback is None:
        return primary
    return RuleRegistry(
        {**dict(fallback.readers), **dict(primary.readers)},
        {**dict(fallback.predicates), **dict(primary.predicates)},
        {**dict(fallback.effects), **dict(primary.effects)},
        {**dict(fallback.decisions), **dict(primary.decisions)})


def rule_factory(workspace: Workspace) -> Callable:
    """Resolve the declared transition rules factory without executing it.

    A bare `[transitions].rules` name is an export of the loaded workspace
    adapter module, unchanged. A `packaged:<name>` value names a factory
    shipped in the otto package and needs no workspace adapter.
    """
    reg = workspace.config.transitions
    if reg is None:
        raise workspace.source_map.error(("transitions", "rules"), "no transitions declaration")
    if reg.packaged is None:
        return workspace.export(reg.rules, declaration=("transitions", "rules"))
    factory = PACKAGED_RULES.get(reg.packaged)
    if factory is None:
        raise workspace.source_map.error(
            ("transitions", "rules"),
            f"unknown packaged rules factory {reg.packaged!r}; expected "
            + ", ".join(sorted(PACKAGED_RULES)))
    return factory


def load_rule_registry(workspace: Workspace, *, composed=None) -> RuleRegistry:
    reg = workspace.config.transitions
    if reg is None or not (reg.rules or reg.packaged):
        return RuleRegistry()
    factory = rule_factory(workspace)
    try:
        result = (factory(workspace, composed=composed)
                  if factory is _packaged_software_rules else factory(workspace))
    except Exception as exc:
        raise workspace.source_map.error(
            ("transitions", "rules"), f"cannot load transition rules: {exc}") from exc
    if isinstance(result, RuleRegistry):
        raw = result
    elif isinstance(result, Mapping):
        raw = RuleRegistry(result.get("readers", {}), result.get("predicates", {}),
                           result.get("effects", {}), result.get("decisions", {}))
    elif all(hasattr(result, k) for k in ("readers", "predicates", "effects", "decisions")):
        raw = RuleRegistry(result.readers, result.predicates, result.effects, result.decisions)
    else:
        raise workspace.source_map.error(
            ("transitions", "rules"),
            "transition rules export must return a RuleRegistry")
    normalized = {}
    for kind in ("readers", "predicates", "effects", "decisions"):
        coll = getattr(raw, kind)
        if not isinstance(coll, Mapping):
            raise workspace.source_map.error(
                ("transitions", "rules"), f"rule collection {kind!r} must be a mapping")
        entries = {}
        for nm, val in coll.items():
            if not isinstance(nm, str) or not _RULE_NAME.fullmatch(nm) or ".." in nm:
                raise workspace.source_map.error(
                    ("transitions", "rules"), f"invalid {kind} rule name {nm!r}")
            entry = _entry(val)
            if not callable(entry.func):
                raise workspace.source_map.error(
                    ("transitions", "rules"), f"{kind} rule {nm!r} is not callable")
            entries[nm] = entry
        normalized[kind] = MappingProxyType(entries)
    seen: dict[str, str] = {}
    for kind, entries in normalized.items():
        for nm in entries:
            if nm in seen:
                raise workspace.source_map.error(
                    ("transitions", "rules"),
                    f"rule name {nm!r} is registered as both {seen[nm]} and {kind}")
            seen[nm] = kind
    return RuleRegistry(**normalized)


def _result_fields_for(decl: Declaration, effect_id: str, registry: RuleRegistry):
    for entry in decl.effects:
        if entry.get("id") != effect_id:
            continue
        if "builtin" in entry:
            return tuple(BUILTIN_RESULTS.get(entry["builtin"], ()))
        rule = registry.effects.get(entry.get("rule", ""))
        return tuple(rule.result_fields) if rule else ()
    return ()


def _result_refs(value, key=()):
    if isinstance(value, dict):
        if set(value) == {"result"} and isinstance(value["result"], str):
            yield value, key
        elif set(value) != {"literal"}:
            for name, child in value.items():
                yield from _result_refs(child, key + (name,))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _result_refs(child, key + (index,))


def validate_declarations(workspace: Workspace, declarations, *,
                          fallback_rules: RuleRegistry | None = None) -> tuple:
    """Registry/collision validation. Loads trusted factories, runs no rule.

    ``fallback_rules`` (``packaged_rule_fallback``) only fills names the
    workspace's own ``[transitions] rules`` registry omits, never overriding
    one, so a workspace-authored declaration naming an unknown rule is refused.
    """
    errors: list[LocatedError] = []
    reg = workspace.config.transitions
    try:
        registry = _merge_registries(load_rule_registry(workspace), fallback_rules)
    except LocatedError as exc:
        return (exc,)
    check_ids = None
    kinds = {k.name for k in workspace.record_kinds}
    for decl in declarations:
        smap = decl.source_map
        def fail(key, msg, _s=smap):
            errors.append(_err(_s, key, msg))
        if decl.pack is not None:
            before = len(errors)
            for key, msg in _pack_refusals(decl):
                fail(key, msg)
            known = (set(registry.readers) | set(registry.predicates)
                     | set(registry.effects) | set(registry.decisions))
            for nm in decl.pack.requires_rules:
                if nm not in known:
                    fail(("name",), f"pack {decl.pack.pack!r} requires.rules names "
                                    f"unknown rule {nm!r}")
            for nm in sorted(_declared_rule_names(decl) - set(decl.pack.requires_rules)):
                fail(("name",), f"pack {decl.pack.pack!r} transition {decl.name!r} "
                                f"uses rule {nm!r} that requires.rules does not declare")
            if len(errors) > before:
                continue
        if decl.state_reader and decl.state_reader not in registry.readers:
            fail(("state", "reader"), f"unknown state reader {decl.state_reader!r}")
        if decl.state_reader and decl.state_reader in registry.readers:
            if not _arity(registry.readers[decl.state_reader].func, 1):
                fail(("state", "reader"), f"state reader {decl.state_reader!r} must accept one argument")
        for i, b in enumerate(decl.bindings):
            if b.get("kind") == "record" and kinds and b.get("record_kind") not in kinds:
                fail(("bindings", i, "record_kind"), f"unknown record kind {b.get('record_kind')!r}")
        for i, g in enumerate(decl.guards):
            key = ("guards", i)
            if "rule" in g:
                nm = g["rule"]
                if nm not in registry.predicates:
                    fail(key + ("rule",), f"unknown predicate rule {nm!r}")
                elif not _arity(registry.predicates[nm].func, 2):
                    fail(key + ("rule",), f"predicate rule {nm!r} must accept (context, inputs)")
            if "check" in g:
                if check_ids is None:
                    try:
                        if _REGISTRY_FACTORY is None:
                            raise RuntimeError("no workspace check registry is registered")
                        check_ids = {e.id for e in _REGISTRY_FACTORY(workspace)}
                    except Exception as exc:
                        check_ids = set()
                        errors.append(workspace.source_map.error(
                            ("transitions",), f"cannot load registered checks: {exc}"))
                if g["check"] not in check_ids:
                    fail(key + ("check",), f"unknown registered check {g['check']!r}")
            for nm in g.get("satisfied_by", []) or []:
                if nm not in registry.decisions:
                    fail(key + ("satisfied_by",), f"unknown decision reader {nm!r}")
                elif not _arity(registry.decisions[nm].func, 2):
                    fail(key + ("satisfied_by",), f"decision reader {nm!r} must accept (context, inputs)")
        for i, e in enumerate(decl.effects):
            key = ("effects", i)
            if "rule" in e:
                nm = e["rule"]
                if nm not in registry.effects:
                    fail(key + ("rule",), f"unknown effect rule {nm!r}")
                elif not _arity(registry.effects[nm].func, 2):
                    fail(key + ("rule",), f"effect rule {nm!r} must accept (context, inputs)")
            # result references must name declared result fields
            for value, k in _result_refs(e, key):
                ref = value["result"]
                if "." in ref:
                    eid, fld = ref.split(".", 1)
                    if fld not in _result_fields_for(decl, eid, registry):
                        fail(k, f"effect {eid!r} declares no result field {fld!r}")
    if reg is not None and reg.register is not None:
        try:
            from .transitions import workspace_registry as _legacy
            legacy = _legacy(workspace)
        except LocatedError as exc:
            errors.append(exc)
            legacy = ()
        except Exception as exc:
            errors.append(workspace.source_map.error(
                ("transitions", "register"), str(exc)))
            legacy = ()
        legacy_names = {entry.name for entry in legacy}
        for decl in declarations:
            if decl.name in legacy_names:
                errors.append(_err(decl.source_map, ("name",),
                                   f"transition {decl.name!r} is both declared and legacy-registered"))
    return tuple(errors)


def check_diagnostics(workspace: Workspace) -> list[str]:
    declarations, errors = discover(workspace)
    out = [str(e) for e in errors]
    out.extend(str(e) for e in validate_declarations(workspace, declarations))
    return out


def _get_state(values, path: str):
    current = values
    for part in path.split("."):
        if isinstance(current, Mapping):
            if part not in current:
                return _MISSING
            current = current[part]
        elif isinstance(current, (list, tuple)):
            return _MISSING
        elif hasattr(current, part) and not callable(getattr(current, part)):
            current = getattr(current, part)
        else:
            return _MISSING
    return current


def _resolve(ref, env):
    if not isinstance(ref, dict) or len(ref) != 1:
        return ref
    kind, value = next(iter(ref.items()))
    if kind == "literal":
        return value
    if kind == "arg":
        return env["args"].get(value, _MISSING)
    if kind == "binding":
        return env["bindings"].get(value, _MISSING)
    if kind == "state":
        return _get_state(env["state"], value)
    if kind == "result":
        eid, fld = value.split(".", 1)
        results = env.get("results") or {}
        if eid in results and isinstance(results[eid], Mapping) and fld in results[eid]:
            return results[eid][fld]
        return _MISSING
    return _MISSING


def _resolve_map(mapping, env):
    out = {}
    for key, ref in (mapping or {}).items():
        val = _resolve(ref, env)
        if val is not _MISSING:
            out[key] = val
    return out


def _canonical_role_word(value):
    """Map the pre-rename role spelling to the current one when reading."""
    word = str(value)
    return "dispatcher" if word.strip().lower() == "deployer" else word


def _actor(value):
    if value is _MISSING or value is None:
        return None
    if isinstance(value, Mapping):
        role = value.get("role")
        session = value.get("session", "")
        if role is None:
            return None
        return (_canonical_role_word(role), str(session or ""))
    if isinstance(value, (list, tuple)):
        if not value:
            return None
        return (_canonical_role_word(value[0]),
                str(value[1]) if len(value) > 1 else "")
    if isinstance(value, str):
        if ":" in value:
            role, session = value.split(":", 1)
            return (_canonical_role_word(role), session)
        return (_canonical_role_word(value), "")
    return None


def _allowed(value, actor):
    if value is _MISSING or value is None:
        return None
    if isinstance(value, (list, tuple, set)) and value and not isinstance(value, str):
        # A single actor encoded as a 2-tuple of strings is one actor.
        if (isinstance(value, tuple) and len(value) == 2
                and all(isinstance(x, str) for x in value)):
            return {_actor(value)}
        result = set()
        for item in value:
            a = _actor(item)
            if a is not None:
                result.add(a)
        return result
    a = _actor(value)
    return {a} if a is not None else set()


def _section_span(lines, section):
    if section is None:
        return 0, len(lines)
    from .markdown import markdown_heading_anchors
    starts = [i for i, line in enumerate(lines)
              for level, title, _ in markdown_heading_anchors(line)
              if level == 2 and title == section]
    if len(starts) != 1:
        return None
    start = starts[0]
    stop = next((i for i in range(start + 1, len(lines))
                 if any(level <= 2 for level, _, _ in markdown_heading_anchors(lines[i]))),
                len(lines))
    return start, stop


def _find_tables(text: str, header, section=None):
    lines = text.splitlines()
    live = live_lines(text)
    span = _section_span(live, section)
    if span is None:
        return None
    start, stop = span
    sub = "\n".join(lines[start:stop])
    found = []
    for hdr, hline, rows in _tables(sub):
        if tuple(hdr) == tuple(header):
            found.append((hline + start,
                          [(ln + start, cells) for ln, cells in rows]))
    return found


def _identity(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _resolve_bindings(workspace, decl, env, records):
    handles: dict[str, object] = {}
    gates: list[Gate] = []
    root = workspace.root
    for spec in decl.bindings:
        key = ("bindings", decl.bindings.index(spec))
        src = f"{decl.path}:{decl.source_map.line(key)}"
        if spec.get("kind") == "record":
            rid = _resolve(spec.get("id"), env)
            if rid is _MISSING or rid is None:
                gates.append(Gate("binding-unresolved",
                                  f"binding {spec['name']!r} id could not be resolved",
                                  src))
                continue
            matches = [r for r in records
                       if r.ref.kind == spec.get("record_kind") and r.ref.id == str(rid)]
            if len(matches) != 1:
                gates.append(Gate("binding-missing" if not matches else "binding-ambiguous",
                                  f"binding {spec['name']!r} matched {len(matches)} records",
                                  src, step="resolve exactly one record"))
                continue
            rec = matches[0]
            handles[spec["name"]] = RecordHandle(
                spec["name"], rec.ref, rec.source.path,
                _identity(root / rec.source.path), rec)
        elif spec.get("kind") == "row":
            owner = handles.get(spec.get("owner"))
            if owner is None:
                gates.append(Gate("unevaluable",
                                  f"binding {spec['name']!r} owner is unresolved", src))
                continue
            rel_file = spec.get("file")
            if rel_file:
                base = Path(owner.source_path).parent
                rel = (base / rel_file).as_posix()
                # Normalize without allowing escapes.
                parts = []
                escaped = False
                for part in rel.split("/"):
                    if part == "..":
                        if parts:
                            parts.pop()
                        else:
                            escaped = True
                    elif part not in ("", "."):
                        parts.append(part)
                rel = "/".join(parts)
                if escaped or _contained_file(root, rel) is None:
                    gates.append(Gate("binding-unresolved",
                                      f"binding {spec['name']!r} file escapes the workspace", src))
                    continue
            else:
                rel = owner.source_path
            target = root / rel
            if target.is_symlink() or not target.is_file():
                gates.append(Gate("binding-missing",
                                  f"binding {spec['name']!r} file {rel!r} does not exist", src))
                continue
            try:
                text = target.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                gates.append(Gate("binding-unresolved",
                                  f"binding {spec['name']!r} cannot be read: {exc}", src))
                continue
            header = tuple(spec["header"])
            # A task card's status column is execution state on the event ref;
            # current packs commit the table without it.
            card_table = (Path(rel).name == "tasks.md" and STATUS_COLUMN in header
                          and header[0] in ("Task / outcome", "Task", "Unit / outcome", "Unit"))
            physical = header
            found = _find_tables(text, header, spec.get("section"))
            if card_table and found == []:
                physical = tuple(c for c in header if c != STATUS_COLUMN)
                found = _find_tables(text, physical, spec.get("section"))
            if found is None:
                gates.append(Gate("binding-missing",
                                  f"binding {spec['name']!r} section {spec.get('section')!r} not found", src))
                continue
            if len(found) != 1:
                gates.append(Gate("binding-ambiguous",
                                  f"binding {spec['name']!r} matched {len(found)} tables", src))
                continue
            _hline, rows = found[0]
            key_vals = []
            bad = False
            for kref in spec["key"]:
                kval = _resolve(kref, env)
                if kval is _MISSING or kval is None:
                    bad = True
                    break
                key_vals.append(str(kval))
            if bad:
                gates.append(Gate("binding-unresolved",
                                  f"binding {spec['name']!r} key could not be resolved", src))
                continue
            key_idx = [physical.index(c) for c in spec["key_columns"]]
            matches = []
            for _line_no, cells in rows:
                if len(cells) != len(physical):
                    continue
                if spec.get("key_mode") == "task-id":
                    if _task_cell(cells[0])[0] == key_vals[0]:
                        matches.append(cells)
                elif all(cells[key_idx[j]] == key_vals[j] for j in range(len(key_idx))):
                    matches.append(cells)
            if len(matches) != 1:
                gates.append(Gate("binding-missing" if not matches else "binding-ambiguous",
                                  f"binding {spec['name']!r} matched {len(matches)} rows", src,
                                  step="resolve exactly one row"))
                continue
            values = dict(zip(physical, matches[0]))
            card = None
            if card_table and (task_id := _task_cell(matches[0][0])[0]) is not None:
                plan = Path(rel).parent.name
                try:
                    store = TaskEventStore(root, plan, remote=workspace_remote(workspace))
                    observed = store.tip() if store.in_repository() else None
                    states = project_task_states(store.read(observed)) if observed else {}
                except (OSError, ValueError) as exc:
                    gates.append(Gate("binding-unresolved",
                                      f"binding {spec['name']!r} task events unreadable: {exc}", src))
                    continue
                card = (plan, task_id, values.get(STATUS_COLUMN), observed)
                state = states.get(task_id)
                values[STATUS_COLUMN] = card_status(card[2], state, plan)
                # Guards read the spent round here, never from the status wording.
                values["review_consumed"] = "true" if review_spent(card[2], state) else "false"
            handles[spec["name"]] = RowHandle(
                spec["name"], owner, rel, header, tuple(spec["key_columns"]),
                tuple(key_vals), MappingProxyType(values),
                spec.get("section"), rel_file, spec.get("key_mode"), card)
    return handles, gates


def _field_value(handle, field):
    if isinstance(handle, RecordHandle) and handle.record is not None:
        rec = handle.record
        if field in rec.fields:
            return rec.fields[field]
        if field.lower() == "status":
            return rec.status
        for k, val in rec.fields.items():
            if k.lower() == field.lower():
                return val
    if isinstance(handle, RowHandle):
        return handle.cells.get(field, _MISSING)
    return _MISSING


def _builtin_effects(workspace, decl, entry, bound, env, source):
    from . import builtins as _builtins
    authority = None if decl is None else decl.authority
    who = None if authority is None else _actor(_resolve(authority.get("actor"), env))
    effects = _builtins.effect_for(
        entry["builtin"], root=workspace.root, workspace=workspace,
        bound=bound, source=source, list_join=entry.get("list_join"),
        actor=":".join(part for part in who or () if part) or "otto")
    return effects, True


def _effect_needed(effect: Effect) -> bool:
    needed = effect.needed()
    if type(needed) is not bool:
        raise ValueError("effect probe must return a bool")
    return needed


class _Outcome(Enum):
    VERIFIED = auto()
    CONFIRMED = auto()
    UNNEEDED = auto()
    INCOMPLETE = auto()


def _confirmed_values(effect, result_fields):
    # An apply receipt is for display only, never evidence of confirmation.
    getter = getattr(effect, "confirmed_result", None)
    values = {}
    if callable(getter):
        try:
            got = getter()
        except Exception:
            got = None
        if isinstance(got, ConfirmedResult):
            values.update(dict(got.values))
        elif isinstance(got, Mapping):
            values.update(dict(got))
        elif isinstance(got, str) and "url" in result_fields:
            values["url"] = got
    return values or None


def _parse_declared_args(decl: Declaration, argv, dry_run=False):
    parser = argparse.ArgumentParser(prog=f"otto transition {decl.name}",
                                     description=decl.description, allow_abbrev=False)
    parser.add_argument("--dry-run", action="store_true",
                        help="show edits and posts without applying")
    specs = sorted([a for a in decl.arguments if "position" in a],
                   key=lambda a: a["position"])
    for spec in specs:
        kwargs = {"help": spec.get("help", "")}
        if spec.get("type") == "integer":
            kwargs["type"] = int
        if spec.get("choices"):
            kwargs["choices"] = spec["choices"]
        if not spec.get("required", False):
            kwargs["nargs"] = "?"
            kwargs["default"] = spec.get("default", None)
        parser.add_argument(spec["name"], **kwargs)
    for spec in decl.arguments:
        if "flags" not in spec:
            continue
        kwargs = {"dest": spec["name"], "help": spec.get("help", "")}
        if spec.get("choices"):
            kwargs["choices"] = spec["choices"]
        if spec.get("type") == "boolean":
            kwargs["action"] = "store_true"
            kwargs["default"] = spec.get("default", False)
        elif spec.get("repeat"):
            kwargs["action"] = "append"
            kwargs["default"] = list(spec.get("default") or [])
        else:
            if spec.get("type") == "integer":
                kwargs["type"] = int
            if "default" in spec:
                kwargs["default"] = spec["default"]
            if spec.get("required"):
                kwargs["required"] = True
        parser.add_argument(*spec["flags"], **kwargs)
    ns = parser.parse_args(argv)
    values = {}
    for spec in decl.arguments:
        val = getattr(ns, spec["name"], None)
        if val is None and "default" not in spec and "position" not in spec:
            continue
        if spec.get("repeat"):
            values[spec["name"]] = list(val or [])
        else:
            values[spec["name"]] = val
    return values, bool(dry_run or ns.dry_run)


class EveryValue(tuple):
    """A guard's required values, **all** of which must hold (equality).

    ``values = [{arg = "head"}, {state = "head"}]`` names the requested and the
    independently verified head: the recorded field must equal *both*, not fall
    in either one, so a mismatch refuses rather than passing on membership. A
    value that does not resolve (an absent ``state.head``) is retained as
    :data:`_MISSING`, which no recorded field can equal, so absent trusted state
    fails closed. A ``values = {literal = [...]}`` list stays an ordinary
    membership set, since it names alternatives rather than evidence to bind.
    """


def _is_candidate_refs(ref) -> bool:
    return bool(ref) and all(isinstance(x, dict) and len(x) == 1 for x in ref)


def _resolve_inputs(inputs, env):
    out = {}
    for key, ref in (inputs or {}).items():
        if isinstance(ref, dict) and len(ref) == 1 and next(iter(ref)) in (
                "literal", "arg", "binding", "state", "result"):
            val = _resolve(ref, env)
        elif isinstance(ref, dict):
            val = _resolve_map(ref, env)
        elif isinstance(ref, list):
            resolved = [_resolve(x, env) if isinstance(x, dict) and len(x) == 1 else x
                        for x in ref]
            # A list of refs names values the field must all equal; a bare list
            # of literals is a membership set (and is written as ``{literal=…}``).
            val = EveryValue(resolved) if _is_candidate_refs(ref) else resolved
        else:
            val = ref
        if val is not _MISSING:
            out[key] = val
    return out


def _finding_text(finding):
    return f"{finding.kind}:{finding.code}: {finding.message}"


def invoke_declared(workspace: Workspace, decl: Declaration, argv=(), *,
                    dry_run=False, composed=None,
                    fallback_rules: RuleRegistry | None = None) -> Receipt:
    """Run one declared command through the fixed contract order.

    ``composed`` is the invoking command's one pack composition (PK-5b).
    ``fallback_rules`` is the packaged registry offered beneath the workspace's
    own for a declaration resolved from packaged code; see
    :func:`validate_declarations`.
    """
    from . import builtins as _builtins
    from .checks import Context as CheckContext
    args, is_dry = _parse_declared_args(decl, argv, dry_run)
    # Registry validation before any callback beyond record loading.
    reg_errors = validate_declarations(workspace, (decl,), fallback_rules=fallback_rules)
    # Filter to this declaration's own names/collisions or otto.toml rules errors.
    own = [e for e in reg_errors]
    if own:
        return Receipt(decl.name, is_dry, errors=tuple(str(e) for e in own))
    registry = _merge_registries(load_rule_registry(workspace, composed=composed),
                                 fallback_rules)
    try:
        batch = load_records(workspace)
        records = batch.records
    except Exception as exc:
        gate = Gate("records-unreadable", str(exc), decl.path)
        return Receipt(decl.name, is_dry, missing=(_finding_text(gate),), findings=(gate,))
    invocation = Invocation(decl.name, workspace.root, MappingProxyType(dict(args)),
                            tuple(records), workspace)
    env = {"args": args, "bindings": {}, "state": {}, "results": {}}
    findings: list = []
    state_values: dict = {}
    if decl.state_reader:
        entry = registry.readers[decl.state_reader]
        try:
            result = entry.func(invocation)
        except Exception as exc:
            gate = Gate("state-error", f"state reader failed: {exc}", decl.path)
            return Receipt(decl.name, is_dry, missing=(_finding_text(gate),),
                           findings=(gate,))
        if isinstance(result, StateRead):
            state_values = dict(result.values)
            for item in result.findings:
                if isinstance(item, (Gate, Decision)):
                    findings.append(item)
                elif isinstance(item, str) and item.strip():
                    findings.append(Gate("state-finding", item, decl.path))
                else:
                    findings.append(Gate("state-shape",
                                         "state reader returned an invalid finding", decl.path))
        elif isinstance(result, Mapping):
            state_values = dict(result)
        else:
            gate = Gate("state-shape",
                        "state reader must return StateRead or a mapping", decl.path)
            return Receipt(decl.name, is_dry, missing=(_finding_text(gate),),
                           findings=(gate,))
    env["state"] = state_values
    handles, binding_gates = _resolve_bindings(workspace, decl, env, records)
    findings.extend(binding_gates)
    env["bindings"] = handles
    # Authority (present block always evaluated; effectful absence is structural).
    checked: list[str] = []
    overridden: list[OverrideRecord] = []
    actor = None
    if decl.authority is not None:
        checked.append("authority")
        auth = decl.authority
        src = str(auth.get("source", ""))
        actor_val = _resolve(auth.get("actor"), env)
        allowed_val = _resolve(auth.get("allowed"), env)
        actor = _actor(actor_val)
        allowed = _allowed(allowed_val, actor)
        roles = [_canonical_role_word(r) for r in list(auth.get("roles") or [])]
        if actor is None or allowed is None:
            findings.append(Gate("authority-unresolved",
                                 "authority actor or allowed set could not be resolved",
                                 src, step="record the acting actor and permitted actors"))
        elif actor not in allowed or actor[0] not in roles:
            findings.append(Gate("authority-denied",
                                 f"actor {actor[0]} is not in the recorded permission",
                                 src, step="record an authorized actor"))
    context = Context(workspace.root, decl.name, MappingProxyType(dict(args)),
                      MappingProxyType(dict(state_values)),
                      MappingProxyType(dict(handles)), actor, invocation)
    # Guards: all independent findings in one pass. A guard that declares an
    # override is cleared only when its own waivable gates arrive with a valid
    # reason through its one argument; otherwise it is checked normally.
    for gi, guard in enumerate(decl.guards):
        gid = str(guard.get("id"))
        gsrc = str(guard.get("source", ""))
        raw_inputs = guard.get("inputs") or {}
        bound = _resolve_inputs(raw_inputs, env)
        override = guard.get("override")
        if "builtin" in guard:
            try:
                gf = _builtin_guard(guard["builtin"], bound, gsrc, actor,
                                    root=workspace.root)
            except Exception as exc:
                gf = [Gate("guard-error", str(exc), gsrc)]
            if override:
                _apply_guard_override(gid, gsrc, override, gf, args, checked,
                                      findings, overridden)
            else:
                checked.append(gid)
                findings.extend(gf)
        elif "rule" in guard:
            checked.append(gid)
            entry = registry.predicates[guard["rule"]]
            try:
                out = entry.func(context, bound)
            except Exception as exc:
                findings.append(Gate("predicate-error",
                                     f"{guard['rule']}: {exc}", gsrc))
                continue
            if not isinstance(out, list):
                findings.append(Gate("predicate-shape",
                                     f"{guard['rule']} must return a list of findings", gsrc))
                continue
            for item in out:
                if isinstance(item, (Gate, Decision)):
                    finding = item
                elif isinstance(item, str) and item.strip():
                    finding = Gate("gate", item, gsrc,
                                   role=actor[0] if actor else None)
                else:
                    findings.append(Gate("predicate-shape",
                                         f"{guard['rule']} returned an invalid finding", gsrc))
                    continue
                satisfied = False
                if isinstance(finding, Gate) and guard.get("satisfied_by"):
                    for dname in guard["satisfied_by"]:
                        dentry = registry.decisions[dname]
                        try:
                            dout = dentry.func(context, bound)
                        except Exception:
                            continue
                        if isinstance(dout, DecisionEvidence) and dout.found:
                            satisfied = True
                            break
                if not satisfied:
                    # Deduplicate by identity (kind, code, message, source).
                    key = (finding.kind, finding.code, finding.message, finding.source)
                    if not any((f.kind, f.code, f.message, f.source) == key for f in findings):
                        findings.append(finding)
        elif "check" in guard:
            checked.append(gid)
            ctx_map = {}
            for cname, cref in (guard.get("context") or {}).items():
                cval = _resolve(cref, env)
                if cval is not _MISSING:
                    ctx_map[cname] = cval
            def _factory(_w, _a, _map=ctx_map):
                event = _map.get("event")
                body = _map.get("body_file")
                return CheckContext(workspace.root, _map.get("base"),
                                    Path(event) if isinstance(event, str) else event,
                                    Path(body) if isinstance(body, str) else body)
            guard_obj = Guard.from_check(guard["check"], context=_factory,
                                         composed=composed)
            try:
                messages = guard_obj.run(workspace, argparse.Namespace())
            except Exception as exc:
                findings.append(Gate("check-error", f"{guard['check']}: {exc}", gsrc))
                continue
            for msg in messages:
                findings.append(Gate("check", f"{guard['check']}: {msg}", gsrc,
                                     role=actor[0] if actor else None))
    if findings:
        return Receipt(decl.name, is_dry, tuple(checked),
                       tuple(_finding_text(f) for f in findings),
                       findings=tuple(findings), overridden=tuple(overridden))
    # Prepare effects (factories/probes read-only; nothing applied yet).
    prepared = []  # dicts: id, effects, entry, bound, source, record, requires, purpose
    prep_gates: list[Gate] = []
    errors: list[str] = []
    for ei, entry_spec in enumerate(decl.effects):
        esrc = f"{decl.path}:{decl.source_map.line(('effects', ei))}"
        bound = _resolve_inputs(entry_spec.get("inputs") or {}, env)
        # append-row nested row map arrives resolved one level; ensure cells resolved.
        if entry_spec.get("builtin") == "append-row" and isinstance(bound.get("row"), dict):
            bound["row"] = {k: v for k, v in bound["row"].items() if v is not _MISSING}
        try:
            if "builtin" in entry_spec:
                effs, _ = _builtin_effects(workspace, decl, entry_spec, bound, env, esrc)
                rfields = tuple(BUILTIN_RESULTS.get(entry_spec["builtin"], ()))
            else:
                rentry = registry.effects[entry_spec["rule"]]
                made = rentry.func(context, bound)
                if isinstance(made, Effect):
                    effs = [made]
                elif isinstance(made, tuple) and all(isinstance(x, Effect) for x in made):
                    effs = list(made)
                else:
                    raise ValueError(
                        f"effect rule {entry_spec['rule']!r} must return an Effect or tuple of Effects")
                rfields = tuple(rentry.result_fields)
                # A result-capable wrapper may declare fields on the effect itself.
                declared_fields = tuple(getattr(made, "result_fields", ()) or ()) if not isinstance(made, tuple) else ()
                if declared_fields:
                    rfields = declared_fields
            if len({e.name for e in effs}) != len(effs):
                raise ValueError("duplicate effect name")
        except _builtins.Refusal as exc:
            prep_gates.append(exc.gate)
            continue
        except Exception as exc:
            errors.append(f"{entry_spec.get('id')}: cannot prepare effect: {exc}")
            continue
        prepared.append({"id": entry_spec.get("id"), "effects": effs, "spec": entry_spec,
                         "bound": bound, "source": esrc, "result_fields": rfields})
    if prep_gates:
        all_findings = tuple(findings + prep_gates)
        return Receipt(decl.name, is_dry, tuple(checked),
                       tuple(_finding_text(f) for f in all_findings),
                       findings=all_findings, overridden=tuple(overridden))
    if errors:
        return Receipt(decl.name, is_dry, tuple(checked), errors=tuple(errors),
                       overridden=tuple(overridden))
    # Preflight every effect before applying any. This snapshot is only a preview.
    planned_changes, planned_posts = [], []
    preview_skipped: list[str] = []
    for item in prepared:
        pending = False
        for eff in item["effects"]:
            try:
                needed = _effect_needed(eff)
            except Exception as exc:
                errors.append(f"{eff.name}: cannot inspect effect: {exc}")
                continue
            if needed:
                pending = True
                (planned_changes if eff.kind == "change" else planned_posts).append(eff.name)
            else:
                preview_skipped.append(eff.name)
        if "record" in item["spec"] and pending:
            planned_changes.append(f"{item['id']}.record")
    if errors:
        return Receipt(decl.name, is_dry, tuple(checked), skipped=tuple(preview_skipped),
                       errors=tuple(errors), overridden=tuple(overridden))
    if is_dry:
        return Receipt(decl.name, True, tuple(checked), planned_changes=tuple(planned_changes),
                       planned_posts=tuple(planned_posts), skipped=tuple(preview_skipped),
                       overridden=tuple(overridden))
    # Apply in declared order through the one commit authority (``apply`` in
    # the engine): it resolves the journal, fences every affected key, checks
    # the authority and revision, and invokes each item exactly once. This
    # module supplies only the per-item step -- its effects, their
    # confirmations and the record sub-effect that follows its producer.
    changed: list[str] = []
    posted: list[str] = []
    skipped: list[str] = []
    results: dict[str, dict] = {}
    outcomes: dict[str, _Outcome] = {}
    env["results"] = results

    def _step(item):
        def run():
            for req in item["spec"].get("requires") or []:
                if outcomes.get(req) not in (_Outcome.VERIFIED, _Outcome.CONFIRMED):
                    errors.append(f"{item['id']}: required effect {req!r} did not complete")
            for ref, _ in _result_refs(item["spec"].get("inputs")):
                if _resolve(ref, env) is _MISSING:
                    errors.append(f"{item['id']}: confirmed result {ref['result']!r} unavailable")
            if errors:
                raise _StepFailure
            return _run_effects(item, workspace, handles, env, changed, posted, skipped,
                                results, outcomes, errors)
        return run

    change_set = ChangeSet(
        decl.name,
        tuple(Effect(item["id"], "change", lambda: True, _step(item),
                     **_declared_binding(item, workspace))
              for item in prepared),
        _argument_items(args),
        pending=tuple(item["id"] for item in prepared))
    authority = workspace_authority(workspace, change_set)
    journal = workspace_journal(workspace)
    result = apply(change_set, authority, journal.revision(authority.key),
                   journal=journal)
    if result.findings:
        all_findings = tuple(findings + list(result.findings))
        return Receipt(decl.name, is_dry, tuple(checked),
                       tuple(_finding_text(f) for f in result.findings),
                       findings=all_findings, overridden=tuple(overridden))
    return Receipt(decl.name, False, tuple(checked), changed=tuple(changed),
                   posted=tuple(posted), skipped=tuple(skipped),
                   errors=tuple(errors) or tuple(result.errors),
                   overridden=tuple(overridden))


class _StepFailure(Exception):
    """One declaration effect item failed; the commit authority stops there."""


def _declared_binding(item, workspace) -> dict:
    """The canonical ``target``/``payload`` one prepared item commits.

    ``transitions.change_identity`` names an intent by its transition, its
    resolved arguments and each bound effect's canonical ``target`` and
    ``payload`` content -- never by a label alone. A declaration's effects are
    built by name and carry neither, so, exactly as the registered runner
    passes its plan's bound effects through, this reuses a real effect's
    ``target``/``payload`` where an effect binds one and otherwise derives the
    resource the resolved inputs name (a record/row edit or a board post) and a
    content identity over those inputs. Two distinct invocations of one
    declaration are therefore two intents, while a genuine replay of one intent
    keeps one identity and still reconciles under the durable journal.
    """
    effects = item["effects"]
    payload = next((eff.payload for eff in effects if eff.payload is not None), None)
    if payload is None:
        payload = _content_identity(item["bound"])
    target = next((eff.target for eff in effects if eff.target is not None), None)
    if target is None:
        target = _declared_target(item["bound"], workspace)
    binding = {"payload": payload}
    if target is not None:
        binding["target"] = target
    return binding


def _content_identity(bound) -> str:
    """A deterministic content identity over one item's resolved inputs.

    Only the intent's own data is hashed: a bound record/row names its resource
    by path, kind and key, never by its current bytes, so replanning one
    unchanged intent still yields the same identity after it was applied.
    """
    encoded = json.dumps(_canonical_content(bound), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _canonical_content(value):
    """Resolved input data as a stable, JSON-able content identity."""
    if value is _MISSING:
        return {"unresolved": True}
    if isinstance(value, RecordHandle):
        return {"record": value.source_path, "kind": str(value.ref.kind),
                "id": str(value.ref.id)}
    if isinstance(value, RowHandle):
        return {"row": value.path, "key": [str(part) for part in value.key],
                "columns": [str(column) for column in value.key_columns],
                "section": value.section, "mode": value.key_mode}
    if isinstance(value, Mapping):
        return {str(name): _canonical_content(child) for name, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical_content(child) for child in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return f"{type(value).__name__}:{value}"


def _declared_target(bound, workspace):
    """The canonical resource key one item's resolved inputs commit, or ``None``.

    Names the record or row an item edits (``record-md-v1``) or the board post
    it addresses (``board-post-v1``). ``None`` leaves the commit on its own key,
    exactly as a plan whose effects bind no target does.
    """
    home = getattr(workspace, "name", None) or "workspace"
    for value in _walk_inputs(bound):
        if isinstance(value, RowHandle):
            return _resource_key(home, value.path, value.section or "",
                                 AuthorityMap.RECORD_SCHEMA)
        if isinstance(value, RecordHandle):
            return _resource_key(home, value.source_path, "",
                                 AuthorityMap.RECORD_SCHEMA)
    repo = bound.get("repo") if isinstance(bound, Mapping) else None
    if isinstance(repo, str) and repo:
        number = bound.get("number")
        label = repo if number is None else f"{repo}#{number}"
        return _resource_key(home, label, "", AuthorityMap.POST_SCHEMA)
    return None


def _walk_inputs(value):
    """Every resolved input beneath ``value``, in a deterministic order."""
    yield value
    if isinstance(value, Mapping):
        for child in value.values():
            yield from _walk_inputs(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _walk_inputs(child)


def _resource_key(home, resource, span, schema):
    """One canonical ``(workspace, resource, span, schema)`` tuple, or ``None``.

    A resolved input is workspace-authored data, so its path is admitted only
    when it is a canonical resource for the key grammar; anything else leaves
    the commit on its own key rather than refusing an edit the declaration
    could make.
    """
    try:
        return ResourceKey(home, resource, span, schema).as_tuple()
    except ValueError:
        return None


def _run_effects(item, workspace, handles, env, changed, posted, skipped, results,
                 outcomes, errors):
    """Apply one prepared item's effects, their confirmation and its record.

    Returns the item id, a nonempty receipt item, and raises
    :class:`_StepFailure` when the item did not complete, so the commit
    authority stops at the first failing item rather than continuing.
    """
    outcome = _Outcome.VERIFIED if item["effects"] else _Outcome.UNNEEDED
    confirmed = None
    for eff in item["effects"]:
        # Earlier writes can make an initially current target stale or vice versa.
        try:
            needed = _effect_needed(eff)
            got = eff.apply() if needed else None
        except Exception as exc:
            errors.append(f"{eff.name}: application failed; inspect its target before retry "
                          f"(it may have changed): {exc}")
            break
        if got is None:
            skipped.append(eff.name)
        elif not isinstance(got, str) or not got.strip():
            errors.append(f"{eff.name}: effect must return a nonempty receipt item or None")
            break
        vals = _confirmed_values(eff, item["result_fields"])
        if vals:
            confirmed = vals
        elif callable(getattr(eff, "confirmed_result", None)):
            # Reconciliation can be a change. It still needs confirmation.
            outcome = _Outcome.INCOMPLETE
            if got is not None:
                errors.append(f"{eff.name}: outbound operation returned no confirmed result")
            break
        elif eff.kind == "post":
            # Legacy posts report receipts but expose no confirmed values.
            outcome = _Outcome.INCOMPLETE
        elif needed and got is None and outcome is _Outcome.VERIFIED:
            # A bare no-op is weaker than a probe verifying the target.
            outcome = _Outcome.UNNEEDED
        if got is not None:
            (changed if eff.kind == "change" else posted).append(got)
    if errors:
        raise _StepFailure
    # A tuple publishes completion and results only if every member finished.
    if outcome is _Outcome.VERIFIED and confirmed:
        outcome = _Outcome.CONFIRMED
        results[item["id"]] = confirmed
    outcomes[item["id"]] = outcome
    # Record confirmed result into its target binding.
    if "record" in item["spec"]:
        rec = item["spec"]["record"]
        resolved_values = {}
        missing_ref = False
        for fname, fref in (rec.get("values") or {}).items():
            fval = _resolve(fref, env)
            if fval is _MISSING:
                missing_ref = True
            else:
                resolved_values[fname] = fval
        if missing_ref or outcome is not _Outcome.CONFIRMED:
            errors.append(f"{item['id']}.record: confirmed result could not be resolved; "
                          "inspect the producer outcome before retry")
            raise _StepFailure
        target = handles.get(rec.get("target"))
        try:
            record_effects = _record_effects(workspace, target, resolved_values,
                                             f"{item['id']}.record")
        except Exception as exc:
            errors.append(f"{item['id']}.record: cannot record result: {exc}")
            raise _StepFailure
        rec_failed = False
        for reff in record_effects:
            try:
                if not reff.needed():
                    continue
                got = reff.apply()
            except Exception as exc:
                errors.append(f"{item['id']}.record: application failed: {exc}")
                rec_failed = True
                break
            if got is not None:
                (changed if reff.kind == "change" else posted).append(got)
        if rec_failed:
            raise _StepFailure
        outcomes[f"{item['id']}.record"] = _Outcome.VERIFIED
    return str(item["id"])


def _record_effects(workspace, target, values, description):
    from . import builtins as _builtins
    return _builtins.record_result(workspace.root, target, values, description)


def _builtin_guard(name, bound, source, actor=None, root=None):
    from . import builtins as _builtins
    return _builtins.guard(name, bound, source, actor, root=root)


def _apply_guard_override(gid, gsrc, override, gates, args, checked, findings,
                          overridden):
    """Clear a guard's own waivable gates through its one override argument.

    The argument is optional: absent means the guard is checked normally. When
    supplied, the guard is cleared only if every gate it raised is on the
    guard's allowlist and the argument carries a valid one-line reason of at
    least ``min_length`` characters. A pass with a supplied argument is the
    ``override-unused`` refusal; an exception never clears a pass.
    """
    oarg = override["arg"]
    raw = args.get(oarg)
    if not gates:
        checked.append(gid)
        if raw is not None:
            findings.append(Gate(
                "override-unused",
                f"override argument {oarg!r} was supplied for guard {gid!r}, "
                "which already passed", gsrc))
        return
    ocodes = frozenset(override["codes"])
    if raw is None or not all(g.code in ocodes for g in gates):
        checked.append(gid)
        findings.extend(gates)
        return
    if not isinstance(raw, str) or (raw != "" and not raw.isprintable()) \
            or len(raw) > 1024:
        checked.append(gid)
        findings.extend(gates)
        findings.append(Gate(
            "override-invalid",
            f"override argument {oarg!r} must be one printable line of at "
            "most 1024 characters", gsrc))
        return
    trimmed = raw.strip()
    if len(trimmed) < override["min_length"]:
        checked.append(gid)
        findings.extend(gates)
        findings.append(Gate(
            "override-too-short",
            f"override argument {oarg!r} must be at least "
            f"{override['min_length']} characters", gsrc))
        return
    # The exception stands: the guard is cleared and recorded apart from the
    # ordinary checked findings, and its own gates are not refusals.
    overridden.append(OverrideRecord(gid, tuple(g.code for g in gates),
                                     oarg, trimmed))
