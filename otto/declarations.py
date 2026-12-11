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
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from .config import DeclarationSourceMap, Workspace, _path_reason, read_declaration
from .ids import LocatedError, SourceLocation
from .records import _live_lines, load_records
from .templates import _cells, _separator, _tables, _task_cell
from .transitions import Decision, Effect, Gate, Guard, Receipt

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_RULE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_STATE_PATH = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*")
TOP_KEYS = {"version", "name", "description", "arguments", "state",
            "bindings", "authority", "guards", "effects"}
GUARD_BUILTINS = {"field-in", "field-present", "actor-allowed"}
EFFECT_BUILTINS = {"set-field", "update-row", "append-row", "tick-row",
                   "record-template", "board-issue", "board-comment",
                   "refresh-views"}
BUILTIN_RESULTS = {
    "board-issue": ("url", "number", "operation_id"),
    "board-comment": ("url", "operation_id"),
}
_MISSING = object()


def _loc(source: DeclarationSourceMap, key) -> SourceLocation:
    return SourceLocation(source.path, source.line(key))


def _err(source: DeclarationSourceMap, key, message: str) -> LocatedError:
    return LocatedError(_loc(source, key), message)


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


class _Validator:
    def __init__(self, source: DeclarationSourceMap, stem: str):
        self.source = source
        self.stem = stem
        self.errors: list[LocatedError] = []

    def fail(self, key, message: str):
        self.errors.append(_err(self.source, key, message))

    def table(self, value, key, allowed, required=()):
        if not isinstance(value, dict):
            self.fail(key, f"{key[-1] if key else 'declaration'} must be a table")
            return {}
        for name in value:
            if name not in allowed:
                self.fail(key + (name,), f"unknown key {name!r}")
        for name in required:
            if name not in value:
                self.fail(key, f"missing required key {name!r}")
        return value

    def string(self, value, key, *, line=False) -> str:
        if not isinstance(value, str) or not value.strip():
            self.fail(key, "must be a nonempty string")
            return ""
        if line and any(c in value for c in "\r\n"):
            self.fail(key, "must be one line")
        return value

    def strings(self, value, key) -> tuple:
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            self.fail(key, "must be an array of nonempty strings")
            return ()
        return tuple(value)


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


def _validate_inputs(inputs, key, fail, **ctx):
    if inputs is None:
        return {}
    if not isinstance(inputs, dict):
        fail(key, "inputs must be a table")
        return {}
    for name, value in inputs.items():
        _validate_valueref(value, key + (name,), fail, **ctx)
    return inputs


def _parse_declaration(data, source: DeclarationSourceMap, stem: str, rel: str):
    v = _Validator(source, stem)
    fail = v.fail
    if not isinstance(data, dict):
        fail((), "declaration must be a table")
        return None, v.errors
    for name in data:
        if name not in TOP_KEYS:
            fail((name,), f"unknown key {name!r}")
    for name in ("version", "name", "description", "arguments"):
        if name not in data:
            fail((), f"missing required key {name!r}")
    if type(data.get("version")) is not int or data.get("version") != 1:
        fail(("version",), "unsupported declaration version; expected 1")
    name = data.get("name") if isinstance(data.get("name"), str) else ""
    if not _NAME.fullmatch(name or ""):
        fail(("name",), f"invalid command name {name!r}")
    elif name != stem:
        fail(("name",), f"command name {name!r} must equal file stem {stem!r}")
    description = v.string(data.get("description", ""), ("description",), line=True)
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
        entry = v.table(entry, key, {"name", "type", "position", "flags", "required",
                                     "repeat", "choices", "default", "help"},
                        ("name", "type"))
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
            flags = v.strings(entry.get("flags"), key + ("flags",))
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
            choices = v.strings(entry["choices"], key + ("choices",)) if atype == "string" else entry["choices"]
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
    # state
    reader = None
    if "state" in data:
        state = v.table(data["state"], ("state",), {"reader"}, ("reader",))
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
            entry = v.table(entry, key, {"name", "kind", "record_kind", "id"},
                            ("name", "kind", "record_kind", "id"))
            v.string(entry.get("record_kind", ""), key + ("record_kind",))
            _validate_valueref(entry.get("id"), key + ("id",), fail,
                               args=arg_names, bindings=set(binding_names),
                               allow_result=False)
        elif kind == "row":
            entry = v.table(entry, key, {"name", "kind", "owner", "file", "section",
                                         "header", "key_columns", "key", "key_mode"},
                            ("name", "kind", "owner", "header", "key_columns", "key"))
            owner = entry.get("owner")
            if not isinstance(owner, str) or owner not in binding_by_name or binding_by_name[owner].get("kind") != "record":
                fail(key + ("owner",), f"row owner {owner!r} must name an earlier record binding")
            if "file" in entry:
                fval = entry["file"]
                if not isinstance(fval, str) or _path_reason(fval, allow_dot=False):
                    fail(key + ("file",), f"invalid contained sibling file {fval!r}")
            if "section" in entry:
                v.string(entry.get("section", ""), key + ("section",))
            header = v.strings(entry.get("header"), key + ("header",))
            if header and len(set(header)) != len(header):
                fail(key + ("header",), "header columns must be unique")
            key_columns = v.strings(entry.get("key_columns"), key + ("key_columns",))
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
            entry = v.table(entry, key, {"name", "kind"})
        if isinstance(bname, str):
            binding_names.add(bname)
            binding_by_name[bname] = entry
        bindings.append(entry)
    # authority
    authority = None
    if "authority" in data:
        akey = ("authority",)
        authority = v.table(data["authority"], akey, {"actor", "allowed", "roles", "source"},
                            ("actor", "allowed", "roles", "source"))
        _validate_valueref(authority.get("actor"), akey + ("actor",), fail,
                           args=arg_names, bindings=binding_names, allow_result=False)
        _validate_valueref(authority.get("allowed"), akey + ("allowed",), fail,
                           args=arg_names, bindings=binding_names, allow_result=False)
        roles = v.strings(authority.get("roles"), akey + ("roles",))
        if not roles:
            fail(akey + ("roles",), "roles must be nonempty")
        v.string(authority.get("source", ""), akey + ("source",))
    # guards
    raw_guards = data.get("guards", [])
    guards = []
    guard_ids: set[str] = set()
    if not isinstance(raw_guards, list):
        fail(("guards",), "guards must be an array")
        raw_guards = []
    for i, entry in enumerate(raw_guards):
        key = ("guards", i)
        entry = v.table(entry, key, {"id", "builtin", "rule", "check", "inputs",
                                     "context", "source", "satisfied_by"}, ("id", "source"))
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
            for nm in v.strings(entry["satisfied_by"], key + ("satisfied_by",)):
                if not _RULE_NAME.fullmatch(nm):
                    fail(key + ("satisfied_by",), f"invalid decision reader name {nm!r}")
        _validate_inputs(entry.get("inputs"), key + ("inputs",), fail, args=arg_names,
                         bindings=binding_names, allow_result=False)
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
        entry = v.table(entry, key, {"id", "builtin", "rule", "inputs", "purpose",
                                     "record", "requires"}, ("id",))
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
            record = v.table(entry["record"], rkey, {"target", "values"}, ("target", "values"))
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
    if v.errors:
        return None, v.errors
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


def load_rule_registry(workspace: Workspace) -> RuleRegistry:
    reg = workspace.config.transitions
    if reg is None or not reg.rules:
        return RuleRegistry()
    factory = workspace.export(reg.rules, declaration=("transitions", "rules"))
    try:
        result = factory(workspace)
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


def validate_declarations(workspace: Workspace, declarations) -> tuple:
    """Registry/collision validation. Loads trusted factories, runs no rule."""
    errors: list[LocatedError] = []
    reg = workspace.config.transitions
    try:
        registry = load_rule_registry(workspace)
    except LocatedError as exc:
        return (exc,)
    check_ids = None
    kinds = {k.name for k in workspace.record_kinds}
    for decl in declarations:
        smap = decl.source_map
        def fail(key, msg, _s=smap):
            errors.append(_err(_s, key, msg))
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
                        from .cli import _workspace_registry
                        check_ids = {e.id for e in _workspace_registry(workspace)}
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
            def check_refs(value, k):
                if isinstance(value, dict) and set(value) == {"result"}:
                    ref = value["result"]
                    if isinstance(ref, str) and "." in ref:
                        eid, fld = ref.split(".", 1)
                        if fld not in _result_fields_for(decl, eid, registry):
                            fail(k, f"effect {eid!r} declares no result field {fld!r}")
                elif isinstance(value, dict):
                    for kk, vv in value.items():
                        check_refs(vv, k + (kk,))
                elif isinstance(value, list):
                    for j, vv in enumerate(value):
                        check_refs(vv, k + (j,))
            check_refs(e.get("inputs") or {}, key + ("inputs",))
            if "record" in e:
                check_refs(e["record"].get("values") or {}, key + ("record", "values"))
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


class _GateFailure(Exception):
    def __init__(self, gate):
        self.gate = gate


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


def _actor(value):
    if value is _MISSING or value is None:
        return None
    if isinstance(value, Mapping):
        role = value.get("role")
        session = value.get("session", "")
        if role is None:
            return None
        return (str(role), str(session or ""))
    if isinstance(value, (list, tuple)):
        if not value:
            return None
        return (str(value[0]), str(value[1]) if len(value) > 1 else "")
    if isinstance(value, str):
        if ":" in value:
            role, session = value.split(":", 1)
            return (role, session)
        return (value, "")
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
    live = _live_lines(text)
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
            found = _find_tables(text, header, spec.get("section"))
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
            key_idx = [header.index(c) for c in spec["key_columns"]]
            matches = []
            for _line_no, cells in rows:
                if len(cells) != len(header):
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
            handles[spec["name"]] = RowHandle(
                spec["name"], owner, rel, header, tuple(spec["key_columns"]),
                tuple(key_vals), MappingProxyType(dict(zip(header, matches[0]))),
                spec.get("section"), rel_file, spec.get("key_mode"))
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


def _row_transform_effect(root, handle: RowHandle, updates: dict, description: str):
    from .effects import _file_effect
    header = handle.header
    key_idx = [header.index(c) for c in handle.key_columns]
    def transform(old):
        if old is None:
            raise ValueError("table file does not exist")
        text = old.decode("utf-8")
        lines = text.splitlines(keepends=True)
        found = _find_tables(text, header, handle.section)
        if not found or len(found) != 1:
            raise ValueError("expected exactly one matching table")
        _hline, rows = found[0]
        if handle.key_mode == "task-id":
            matches = [(ln, cells) for ln, cells in rows
                       if len(cells) == len(header)
                       and _task_cell(cells[0])[0] == handle.key[0]]
        else:
            matches = [(ln, cells) for ln, cells in rows
                       if len(cells) == len(header)
                       and all(cells[key_idx[j]] == handle.key[j] for j in range(len(key_idx)))]
        if len(matches) != 1:
            raise ValueError("expected exactly one matching row")
        line_no, cells = matches[0]
        body = lines[line_no - 1].rstrip("\r\n")
        ending = lines[line_no - 1][len(body):]
        parts = body.split("|")
        offset = int(body.lstrip().startswith("|"))
        for col, val in updates.items():
            raw = parts[offset + header.index(col)]
            if raw.strip() == val:
                continue
            if raw.strip():
                left = raw[:len(raw) - len(raw.lstrip())]
                right = raw[len(raw.rstrip()):]
            else:
                left, right = raw[:1], raw[1:]
            parts[offset + header.index(col)] = left + val + right
        lines[line_no - 1] = "|".join(parts) + ending
        return "".join(lines).encode("utf-8")
    return _file_effect(root, handle.path, description, transform)


def _set_record_field(root, handle: RecordHandle, field: str, value: str):
    from .effects import _file_effect
    def transform(old):
        if old is None:
            raise ValueError("record file does not exist")
        text = old.decode("utf-8")
        lines = text.splitlines(keepends=True)
        # Frontmatter block
        if lines and lines[0].strip() == "---":
            for idx in range(1, len(lines)):
                if lines[idx].strip() == "---":
                    break
                m = re.match(r"^([^:\n]+):([ \t].*)?$", lines[idx].rstrip("\r\n"))
                if m and m.group(1).strip().lower() == field.lower():
                    ending = "\n" if lines[idx].endswith("\n") else ""
                    lines[idx] = f"{m.group(1)}: {value}{ending}"
                    return "".join(lines).encode("utf-8")
            raise ValueError(f"field {field!r} does not exist in {handle.source_path}")
        for idx, line in enumerate(lines):
            if re.match(r"^##\s", line):
                break
            m = re.match(r"^(\s*\*\*)(.+?)(:\*\*[ \t]*)(.*)$", line.rstrip("\r\n"))
            if m and m.group(2).strip().lower() == field.lower():
                ending = "\n" if line.endswith("\n") else ""
                lines[idx] = f"{m.group(1)}{m.group(2)}{m.group(3)}{value}{ending}"
                return "".join(lines).encode("utf-8")
            # Plain "Field: value" header lines before first heading.
            m2 = re.match(r"^([^:\n#][^:\n]*):[ \t]+(.*)$", line.rstrip("\r\n"))
            if m2 and m2.group(1).strip().lower() == field.lower():
                ending = "\n" if line.endswith("\n") else ""
                lines[idx] = f"{m2.group(1)}: {value}{ending}"
                return "".join(lines).encode("utf-8")
        raise ValueError(f"field {field!r} does not exist in {handle.source_path}")
    return _file_effect(root, handle.source_path, f"set-field {field} on", transform)


def _append_resolve(root, owner: RecordHandle, inputs: dict, source: str):
    rel_file = inputs.get("file")
    if rel_file:
        base = Path(owner.source_path).parent
        rel = (base / rel_file).as_posix()
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        rel = "/".join(parts)
    else:
        rel = owner.source_path
    target = Path(root) / rel
    if _contained_file(root, rel) is None or target.is_symlink() or not target.is_file():
        raise _GateFailure(Gate("append-target-missing",
                                f"append-row file {rel!r} does not exist", source))
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise _GateFailure(Gate("append-target-missing",
                                f"append-row file cannot be read: {exc}", source))
    header = tuple(inputs["header"])
    found = _find_tables(text, header, inputs.get("section"))
    if found is None:
        raise _GateFailure(Gate("append-target-missing",
                                f"append-row section {inputs.get('section')!r} not found", source))
    if len(found) != 1:
        raise _GateFailure(Gate("append-duplicate-table",
                                f"append-row matched {len(found)} tables", source))
    _hline, rows = found[0]
    return rel, target, text, rows


def _append_effect(root, owner: RecordHandle, inputs: dict, source: str):
    from .effects import _file_effect
    rel, _target, _text, rows0 = _append_resolve(root, owner, inputs, source)
    header = tuple(inputs["header"])
    key_columns = tuple(inputs["key_columns"])
    key_idx = [header.index(c) for c in key_columns]
    row = inputs["row"]
    if set(row) != set(header):
        raise _GateFailure(Gate("append-row-shape",
                                "append-row row must supply every header column exactly", source))
    for col in key_columns:
        if col not in header:
            raise _GateFailure(Gate("append-row-shape",
                                    f"append-row key column {col!r} not in header", source))
    key_tuple = tuple(str(row[c]) for c in key_columns)
    snapshot_rows = tuple(tuple(c) for _ln, c in rows0)
    matches = [cells for _ln, cells in rows0
               if len(cells) == len(header)
               and tuple(cells[j] for j in key_idx) == key_tuple]
    if len(matches) > 1:
        raise _GateFailure(Gate("append-duplicate-key",
                                "append-row key matches multiple rows", source))
    if len(matches) == 1:
        existing = dict(zip(header, matches[0]))
        if any(str(existing[c]) != str(row[c]) for c in header):
            raise _GateFailure(Gate("append-conflict",
                                    "append-row key already exists with different content", source))
    def transform(old):
        if old is None:
            raise ValueError("append-row file does not exist")
        text = old.decode("utf-8")
        found = _find_tables(text, header, inputs.get("section"))
        if not found or len(found) != 1:
            raise ValueError("append-row table changed; inspect before retry")
        _hline, rows = found[0]
        if tuple(tuple(c) for _ln, c in rows) != snapshot_rows:
            raise ValueError("append-row target changed during application; inspect before retry")
        current = [cells for _ln, cells in rows
                   if len(cells) == len(header)
                   and tuple(cells[j] for j in key_idx) == key_tuple]
        if current:
            return old
        lines = text.splitlines(keepends=True)
        if rows:
            insert_at = rows[-1][0]  # 1-based last row line; insert after it
        else:
            insert_at = _hline + 1  # after separator line (header line +1 in 1-based)
        ending = "\n"
        probe = lines[insert_at - 1] if 1 <= insert_at <= len(lines) else ""
        if probe.endswith("\r\n"):
            ending = "\r\n"
        new_line = "| " + " | ".join(str(row[c]) for c in header) + " |" + ending
        lines.insert(insert_at, new_line)
        return "".join(lines).encode("utf-8")
    return _file_effect(root, rel, "append-row", transform)


def _builtin_effects(workspace, decl, entry, bound, env, source):
    from . import effects as fx
    root = workspace.root
    name = entry["builtin"]
    if name == "set-field":
        target = bound.get("target")
        fld = bound.get("field")
        val = bound.get("value")
        if target is _MISSING or fld is _MISSING or val is _MISSING:
            raise ValueError("set-field requires target, field and value")
        if isinstance(target, RowHandle):
            if fld in target.key_columns:
                raise _GateFailure(Gate("set-field-key",
                                        f"set-field cannot update key column {fld!r}", source))
            return [_row_transform_effect(root, target, {str(fld): str(val)}, "set-field")], True
        return [_set_record_field(root, target, str(fld), str(val))], True
    if name == "update-row":
        target = bound.get("target")
        values = bound.get("values")
        if not isinstance(target, RowHandle) or not isinstance(values, Mapping) or not values:
            raise ValueError("update-row requires a row target and values")
        for col in values:
            if col in target.key_columns:
                raise _GateFailure(Gate("update-row-key",
                                        f"update-row cannot update key column {col!r}", source))
        return [_row_transform_effect(root, target,
                                      {str(k): str(v) for k, v in values.items()},
                                      "update-row")], True
    if name == "tick-row":
        target = bound.get("target")
        if not isinstance(target, RowHandle):
            raise ValueError("tick-row requires a row target")
        spec = next((b for b in decl.bindings if b.get("name") == target.name), {})
        return [fx.tick_table_row(root, target.path, target.header, target.key[0],
                                  column=str(bound.get("column", "Progress")),
                                  suffix=(None if bound.get("suffix") is _MISSING
                                          else str(bound.get("suffix"))),
                                  key_column=target.key_columns[0],
                                  task_id=spec.get("key_mode") == "task-id")], True
    if name == "append-row":
        owner = bound.get("owner")
        if not isinstance(owner, RecordHandle):
            raise ValueError("append-row requires an owner record binding")
        inputs = {"file": bound.get("file"), "section": bound.get("section"),
                  "header": bound.get("header"), "key_columns": bound.get("key_columns"),
                  "row": bound.get("row")}
        if inputs["file"] is _MISSING:
            inputs["file"] = None
        if inputs["section"] is _MISSING:
            inputs["section"] = None
        return [_append_effect(root, owner, inputs, source)], True
    if name == "record-template":
        path = bound.get("path")
        template = bound.get("template")
        if path is _MISSING or template is _MISSING:
            raise ValueError("record-template requires path and template")
        repl = bound.get("replacements") or {}
        return [fx.record_from_template(root, str(path), str(template),
                                        {str(k): str(v) for k, v in repl.items()},
                                        previous=bound.get("previous"))], True
    if name == "board-issue":
        return [fx.create_issue(str(bound["repo"]), str(bound["title"]),
                                str(bound["body"]), str(bound["marker"]),
                                labels=tuple(bound.get("labels") or ()))], True
    if name == "board-comment":
        return [fx.comment_issue(str(bound["repo"]), int(bound["number"]),
                                 str(bound["body"]), str(bound["marker"]))], True
    if name == "refresh-views":
        from . import views as _views
        declared, errors = _views.load_views(workspace)
        if errors:
            raise ValueError("; ".join(errors))
        wanted = bound.get("views", "all")
        if isinstance(wanted, (list, tuple)):
            declared = tuple(v for v in declared if v.id in wanted)
        def needed(_d=declared):
            return bool(_views.check(root, _d))
        def apply(_d=declared):
            targets = _views.sync(root, _d)
            return "refreshed views" if targets else None
        eff = Effect("refresh views", "change", needed, apply)
        return [eff], True
    raise ValueError(f"unknown builtin {name!r}")


def _confirmed_values(effect, result_fields, applied_item=None):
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
    if applied_item is not None and "url" in result_fields and "url" not in values:
        values["url"] = applied_item
        if "number" in result_fields:
            m = re.search(r"/issues/(\d+)", applied_item)
            if m:
                values["number"] = m.group(1)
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


def _resolve_inputs(inputs, env):
    out = {}
    for key, ref in (inputs or {}).items():
        if isinstance(ref, dict) and len(ref) == 1 and next(iter(ref)) in (
                "literal", "arg", "binding", "state", "result"):
            val = _resolve(ref, env)
        elif isinstance(ref, dict):
            val = _resolve_map(ref, env)
        elif isinstance(ref, list):
            val = [_resolve(x, env) if isinstance(x, dict) and len(x) == 1 else x
                   for x in ref]
        else:
            val = ref
        if val is not _MISSING:
            out[key] = val
    return out


def _finding_text(finding):
    return f"{finding.kind}:{finding.code}: {finding.message}"


def invoke_declared(workspace: Workspace, decl: Declaration, argv=(), *,
                    dry_run=False) -> Receipt:
    """Run one declared command through the fixed contract order."""
    from .checks import Context as CheckContext
    args, is_dry = _parse_declared_args(decl, argv, dry_run)
    # Registry validation before any callback beyond record loading.
    reg_errors = validate_declarations(workspace, (decl,))
    # Filter to this declaration's own names/collisions or otto.toml rules errors.
    own = [e for e in reg_errors]
    if own:
        return Receipt(decl.name, is_dry, errors=tuple(str(e) for e in own))
    registry = load_rule_registry(workspace)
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
    actor = None
    if decl.authority is not None:
        checked.append("authority")
        auth = decl.authority
        src = str(auth.get("source", ""))
        actor_val = _resolve(auth.get("actor"), env)
        allowed_val = _resolve(auth.get("allowed"), env)
        actor = _actor(actor_val)
        allowed = _allowed(allowed_val, actor)
        roles = list(auth.get("roles") or [])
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
    # Guards: all independent findings in one pass.
    for gi, guard in enumerate(decl.guards):
        checked.append(str(guard.get("id")))
        gsrc = str(guard.get("source", ""))
        raw_inputs = guard.get("inputs") or {}
        bound = _resolve_inputs(raw_inputs, env)
        if "builtin" in guard:
            try:
                gf = _builtin_guard(guard["builtin"], bound, gsrc, actor)
                findings.extend(gf)
            except Exception as exc:
                findings.append(Gate("guard-error", str(exc), gsrc))
        elif "rule" in guard:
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
            guard_obj = Guard.from_check(guard["check"], context=_factory)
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
                       tuple(_finding_text(f) for f in findings), findings=tuple(findings))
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
        except _GateFailure as gf:
            prep_gates.append(gf.gate)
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
                       findings=all_findings)
    if errors:
        return Receipt(decl.name, is_dry, tuple(checked), errors=tuple(errors))
    # Preflight every effect before applying any.
    pending_by_id: dict[str, list] = {}
    skipped: list[str] = []
    results: dict[str, dict] = {}
    for item in prepared:
        pending = []
        for eff in item["effects"]:
            try:
                needed = eff.needed()
                if type(needed) is not bool:
                    raise ValueError("effect probe must return a bool")
            except Exception as exc:
                errors.append(f"{eff.name}: cannot inspect effect: {exc}")
                continue
            if needed:
                pending.append(eff)
            else:
                skipped.append(eff.name)
                vals = _confirmed_values(eff, item["result_fields"])
                if vals:
                    results[item["id"]] = vals
        pending_by_id[item["id"]] = pending
    if errors:
        return Receipt(decl.name, is_dry, tuple(checked), skipped=tuple(skipped),
                       errors=tuple(errors))
    if is_dry:
        planned_changes, planned_posts = [], []
        for item in prepared:
            for eff in pending_by_id[item["id"]]:
                (planned_changes if eff.kind == "change" else planned_posts).append(eff.name)
            if "record" in item["spec"] and pending_by_id[item["id"]]:
                planned_changes.append(f"{item['id']}.record")
        return Receipt(decl.name, True, tuple(checked), planned_changes=tuple(planned_changes),
                       planned_posts=tuple(planned_posts), skipped=tuple(skipped))
    # Apply in declared order; record sub-effects follow their producer.
    changed: list[str] = []
    posted: list[str] = []
    completed: set[str] = set(results.keys())
    recorded: set[str] = set()
    env["results"] = results
    for item in prepared:
        for req in item["spec"].get("requires") or []:
            if req.endswith(".record"):
                if req[:-len(".record")] not in recorded:
                    errors.append(f"{item['id']}: required effect {req!r} did not complete")
            elif req not in completed:
                # Producer skipped-without-confirmation cannot satisfy requires.
                if req not in results:
                    errors.append(f"{item['id']}: required effect {req!r} did not complete")
        if errors:
            break
        applied_item = None
        failed = False
        for eff in pending_by_id[item["id"]]:
            try:
                got = eff.apply()
            except Exception as exc:
                errors.append(f"{eff.name}: application failed; inspect its target before retry "
                              f"(it may have changed): {exc}")
                failed = True
                break
            if got is None:
                skipped.append(eff.name)
                vals = _confirmed_values(eff, item["result_fields"])
                if vals:
                    results[item["id"]] = vals
                    completed.add(item["id"])
                continue
            if not isinstance(got, str) or not got.strip():
                errors.append(f"{eff.name}: effect must return a nonempty receipt item or None")
                failed = True
                break
            (changed if eff.kind == "change" else posted).append(got)
            applied_item = got
            vals = _confirmed_values(eff, item["result_fields"], applied_item=got)
            if vals:
                results[item["id"]] = vals
            completed.add(item["id"])
        if failed:
            break
        if not pending_by_id[item["id"]]:
            vals = results.get(item["id"])
            if vals:
                completed.add(item["id"])
        # Record confirmed result into its target binding.
        if "record" in item["spec"]:
            rec = item["spec"]["record"]
            vals_env = dict(env)
            vals_env["results"] = results
            resolved_values = {}
            missing_ref = False
            for fname, fref in (rec.get("values") or {}).items():
                fval = _resolve(fref, vals_env)
                if fval is _MISSING:
                    missing_ref = True
                else:
                    resolved_values[fname] = fval
            if missing_ref:
                errors.append(f"{item['id']}.record: confirmed result could not be resolved; "
                              "inspect the producer outcome before retry")
                break
            target = handles.get(rec.get("target"))
            try:
                record_effects = _record_effects(workspace, target, resolved_values,
                                                 f"{item['id']}.record")
            except Exception as exc:
                errors.append(f"{item['id']}.record: cannot record result: {exc}")
                break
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
                break
            recorded.add(item["id"])
            completed.add(item["id"])
    return Receipt(decl.name, False, tuple(checked), changed=tuple(changed),
                   posted=tuple(posted), skipped=tuple(skipped), errors=tuple(errors))


def _record_effects(workspace, target, values, description):
    if isinstance(target, RowHandle):
        for col in values:
            if col in target.key_columns:
                raise ValueError(f"record field {col!r} is a key column")
            if col not in target.header:
                raise ValueError(f"record field {col!r} is not in the row header")
        return [_row_transform_effect(workspace.root, target,
                                      {str(k): str(v) for k, v in values.items()}, description)]
    if isinstance(target, RecordHandle):
        return [_set_record_field(workspace.root, target, str(k), str(v))
                for k, v in values.items()]
    raise ValueError("record target binding is unresolved")


def _builtin_guard(name, bound, source, actor):
    if name == "field-in":
        handle = bound.get("record")
        field = bound.get("field")
        values = bound.get("values")
        if handle is _MISSING or field is _MISSING or values is _MISSING:
            return [Gate("field-in-unresolved", "field-in inputs could not be resolved", source)]
        actual = _field_value(handle, str(field))
        if actual is _MISSING or actual is None:
            return [Gate("field-missing", f"field {field!r} is missing", source)]
        if str(actual) not in [str(v) for v in values]:
            return [Gate("field-in-denied",
                         f"field {field!r} value {actual!r} is not allowed", source)]
        return []
    if name == "field-present":
        handle = bound.get("record")
        field = bound.get("field")
        if handle is _MISSING or field is _MISSING:
            return [Gate("field-present-unresolved",
                         "field-present inputs could not be resolved", source)]
        actual = _field_value(handle, str(field))
        if actual is _MISSING or actual is None or str(actual).strip() == "":
            return [Gate("field-missing", f"field {field!r} is missing", source)]
        return []
    if name == "actor-allowed":
        a = _actor(bound.get("actor"))
        allowed = _allowed(bound.get("allowed"), a)
        roles = bound.get("roles")
        if a is None or allowed is None:
            return [Gate("authority-unresolved", "actor could not be resolved", source)]
        if a not in allowed or (roles and a[0] not in roles):
            return [Gate("authority-denied", f"actor {a[0]} is not permitted", source)]
        return []
    return [Gate("guard-unknown", f"unknown builtin guard {name!r}", source)]
