"""Admitted built-ins for declared transitions (DT-3a).

Every factory here only adapts a resolved declaration (bound handles and
inputs) to the existing writers in ``otto/effects.py``. Row selection and
cell splicing stay in the one shared writer there (``update_table_row`` over
``_row_effect``, extended under RS1.2 with ``section``, ``compound_key`` and
``expected``); this module contains no second row writer for updates.
``append-row`` has no counterpart in ``effects.py``, so its target
resolution and insertion live here over the existing file-effect seam and
table parsing. Factories and probes are read-only; only ``apply()`` writes.
"""
from collections.abc import Mapping
from pathlib import Path

from . import effects as fx
from .declarations import (RecordHandle, RowHandle, _MISSING, _actor,
                           _allowed, _canonical_role_word, _field_value,
                           _find_tables)
from .effects import _cell_value
from .transitions import Effect, Gate

GUARD_BUILTINS = frozenset({"field-in", "field-present", "actor-allowed"})
EFFECT_BUILTINS = frozenset({
    "set-field", "update-row", "append-row", "tick-row",
    "record-template", "board-issue", "board-comment", "refresh-views",
})


class Refusal(Exception):
    """A built-in precondition failed; carries the refusal Gate."""

    def __init__(self, gate: Gate):
        super().__init__(gate.message)
        self.gate = gate


def _present(bound, *names):
    return all(name in bound and bound[name] is not _MISSING for name in names)


def guard(name, bound, source, actor=None):
    """Evaluate one guard built-in over resolved inputs; [] means pass."""
    if name == "field-in":
        if not _present(bound, "record", "field", "values"):
            return [Gate("field-in-unresolved",
                         "field-in inputs could not be resolved", source)]
        actual = _field_value(bound["record"], str(bound["field"]))
        if actual is _MISSING or actual is None:
            return [Gate("field-missing",
                         f"field {bound['field']!r} is missing", source)]
        if str(actual) not in [str(v) for v in bound["values"]]:
            return [Gate("field-in-denied",
                         f"field {bound['field']!r} value {actual!r} is not allowed",
                         source)]
        return []
    if name == "field-present":
        if not _present(bound, "record", "field"):
            return [Gate("field-present-unresolved",
                         "field-present inputs could not be resolved", source)]
        actual = _field_value(bound["record"], str(bound["field"]))
        if actual is _MISSING or actual is None or str(actual).strip() == "":
            return [Gate("field-missing",
                         f"field {bound['field']!r} is missing", source)]
        return []
    if name == "actor-allowed":
        who = _actor(bound.get("actor"))
        allowed = _allowed(bound.get("allowed"), who)
        roles = bound.get("roles")
        if roles:
            roles = [_canonical_role_word(r) for r in roles]
        if who is None or allowed is None:
            return [Gate("authority-unresolved",
                         "actor could not be resolved", source)]
        if who not in allowed or (roles and who[0] not in roles):
            return [Gate("authority-denied", f"actor {who[0]} is not permitted",
                         source)]
        return []
    return [Gate("guard-unknown", f"unknown builtin guard {name!r}", source)]


def _expected_snapshot(target: RowHandle, updates):
    columns = list(target.key_columns) + [c for c in updates
                                          if c not in target.key_columns]
    return {column: str(target.cells[column]) for column in columns
            if column in target.cells}


def update_row(root, target: RowHandle, values, source=""):
    """Adapt a row binding to the shared writer in ``otto/effects.py``."""
    if not isinstance(target, RowHandle):
        raise ValueError("update-row requires a row target")
    if not isinstance(values, Mapping) or not values:
        raise ValueError("update-row requires a nonempty values mapping")
    updates = {str(k): str(v) for k, v in values.items()}
    for column in updates:
        if column in target.key_columns:
            raise Refusal(Gate("update-row-key",
                               f"update-row cannot update key column {column!r}",
                               source))
        if column not in target.header:
            raise ValueError(f"update-row column {column!r} is not in the header")
    expected = _expected_snapshot(target, updates)
    if target.key_mode == "task-id":
        return fx.update_table_row(
            root, target.path, target.header, target.key[0], updates,
            key_column=target.key_columns[0], task_id=True,
            section=target.section, expected=expected)
    return fx.update_table_row(
        root, target.path, target.header, None, updates,
        section=target.section,
        compound_key=tuple(zip(target.key_columns, target.key)),
        expected=expected)


def set_field(root, target, field, value, source=""):
    """Set an existing record field, or a non-key row cell via the writer."""
    if isinstance(target, RowHandle):
        return update_row(root, target, {str(field): str(value)}, source)
    if isinstance(target, RecordHandle):
        return _set_record_field(root, target, str(field), str(value))
    raise ValueError("set-field requires a record or row target")


def _set_record_field(root, handle: RecordHandle, field: str, value: str):
    if not field or "\n" in value or "\r" in value:
        raise ValueError("set-field needs a field name and one-line value")
    import re

    def transform(old):
        if old is None:
            raise ValueError("record file does not exist")
        text = old.decode("utf-8")
        lines = text.splitlines(keepends=True)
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
            m2 = re.match(r"^([^:\n#][^:\n]*):[ \t]+(.*)$", line.rstrip("\r\n"))
            if m2 and m2.group(1).strip().lower() == field.lower():
                ending = "\n" if line.endswith("\n") else ""
                lines[idx] = f"{m2.group(1)}: {value}{ending}"
                return "".join(lines).encode("utf-8")
        raise ValueError(f"field {field!r} does not exist in {handle.source_path}")

    return fx._file_effect(root, handle.source_path, f"set-field {field} on", transform)


def tick_row(root, target: RowHandle, column="Progress", suffix=None, source=""):
    """Tick the bound row through the existing ``tick_table_row`` writer."""
    if not isinstance(target, RowHandle):
        raise ValueError("tick-row requires a row target")
    return fx.tick_table_row(
        root, target.path, target.header, target.key[0],
        column=str(column),
        suffix=None if suffix is None else str(suffix),
        key_column=target.key_columns[0],
        task_id=target.key_mode == "task-id")


def record_template(root, path, template, replacements=None, previous=None):
    return fx.record_from_template(
        root, str(path), str(template),
        {str(k): str(v) for k, v in (replacements or {}).items()},
        previous=previous)


def board_issue(repo, title, body, marker, labels=()):
    return fx.create_issue(str(repo), str(title), str(body), str(marker),
                           labels=tuple(labels or ()))


def board_comment(repo, number, body, marker):
    return fx.comment_issue(str(repo), int(number), str(body), str(marker))


def record_result(root, target, values, description="record"):
    """Record confirmed values into a row (via the writer) or record fields."""
    if isinstance(target, RowHandle):
        return [update_row(root, target, values, description)]
    if isinstance(target, RecordHandle):
        return [set_field(root, target, str(k), str(v))
                for k, v in dict(values).items()]
    raise ValueError("record target binding is unresolved")


def refresh_views(workspace, views="all"):
    """Refresh selected registered views, preflighting projected inputs."""
    from . import views as views_module

    declared, errors = views_module.load_views(workspace)
    if errors:
        raise ValueError("; ".join(errors))
    if views is None or views == "all":
        selected = tuple(declared)
    elif isinstance(views, (list, tuple)):
        unknown = [name for name in views if name not in {v.id for v in declared}]
        if unknown:
            raise ValueError(f"unknown views: {', '.join(str(u) for u in unknown)}")
        selected = tuple(v for v in declared if v.id in views)
    else:
        raise ValueError("refresh-views needs 'all' or a list of view ids")
    root = workspace.root

    def needed():
        return bool(views_module.check(root, selected))

    def apply():
        targets = views_module.sync(root, selected)
        return "refreshed views" if targets else None

    return Effect("refresh views", "change", needed, apply)


def _append_rel(root, owner: RecordHandle, file_value, source):
    if file_value:
        base = Path(owner.source_path).parent
        raw = (base / str(file_value)).as_posix()
        parts = []
        escaped = False
        for part in raw.split("/"):
            if part == "..":
                if parts:
                    parts.pop()
                else:
                    escaped = True
            elif part not in ("", "."):
                parts.append(part)
        rel = "/".join(parts)
        if escaped:
            raise Refusal(Gate("append-target-missing",
                               f"append-row file {file_value!r} escapes the workspace",
                               source))
    else:
        rel = owner.source_path
    try:
        return fx._target(Path(root), rel)[1]
    except ValueError as exc:
        raise Refusal(Gate("append-target-missing", str(exc), source)) from exc


def append_row(root, owner: RecordHandle, inputs, source=""):
    """Append one fully supplied row to a uniquely selected table (RS1.6).

    The key tuple must be absent (insert), present with identical values
    (no-op), or the effect refuses before any write: conflicting content,
    duplicate table or duplicate key. At apply the selected table's rows
    must still equal the preflight snapshot; otherwise the append stops as
    a changed target and a fresh invocation re-resolves.
    """
    if not isinstance(owner, RecordHandle):
        raise ValueError("append-row requires an owner record binding")
    if not isinstance(inputs, Mapping):
        raise ValueError("append-row requires inputs")
    header = tuple(str(c) for c in (inputs.get("header") or ()))
    key_columns = tuple(str(c) for c in (inputs.get("key_columns") or ()))
    row_in = inputs.get("row")
    section = inputs.get("section")
    if section is _MISSING:
        section = None
    if (len(header) < 2 or len(set(header)) != len(header)
            or not all(header) or not key_columns
            or len(set(key_columns)) != len(key_columns)
            or any(c not in header for c in key_columns)):
        raise Refusal(Gate("append-row-shape",
                           "append-row header and key_columns are invalid", source))
    if not isinstance(row_in, Mapping) or set(row_in) != set(header):
        raise Refusal(Gate("append-row-shape",
                           "append-row row must supply every header column exactly",
                           source))
    row = {}
    for column in header:
        value = row_in[column]
        if value is _MISSING or not isinstance(value, str):
            raise Refusal(Gate("append-row-shape",
                               f"append-row cell {column!r} must be text", source))
        try:
            _cell_value(value)
        except ValueError as exc:
            raise Refusal(Gate("append-row-shape", str(exc), source)) from exc
        row[column] = value
    rel = _append_rel(root, owner, inputs.get("file"), source)
    target_path = Path(root) / rel
    if target_path.is_symlink() or not target_path.is_file():
        raise Refusal(Gate("append-target-missing",
                           f"append-row file {rel!r} does not exist", source))
    try:
        text = target_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise Refusal(Gate("append-target-missing",
                           f"append-row file cannot be read: {exc}", source)) from exc
    found = _find_tables(text, header, section)
    if found is None:
        raise Refusal(Gate("append-target-missing",
                           f"append-row section {section!r} not found", source))
    if len(found) != 1:
        raise Refusal(Gate("append-duplicate-table",
                           f"append-row matched {len(found)} tables", source))
    header_line, rows0 = found[0]
    key_indexes = [header.index(c) for c in key_columns]
    key_tuple = tuple(row[c] for c in key_columns)
    snapshot_rows = tuple(tuple(c) for _ln, c in rows0)
    matches = [cells for _ln, cells in rows0
               if len(cells) == len(header)
               and tuple(cells[j] for j in key_indexes) == key_tuple]
    if len(matches) > 1:
        raise Refusal(Gate("append-duplicate-key",
                           "append-row key matches multiple rows", source))
    if len(matches) == 1 and dict(zip(header, matches[0])) != row:
        raise Refusal(Gate("append-conflict",
                           "append-row key already exists with different content",
                           source))

    def transform(old):
        if old is None:
            raise ValueError("append-row file does not exist")
        current_text = old.decode("utf-8")
        current_found = _find_tables(current_text, header, section)
        if not current_found or len(current_found) != 1:
            raise ValueError("append-row table changed; inspect before retry")
        current_header, current_rows = current_found[0]
        if tuple(tuple(c) for _ln, c in current_rows) != snapshot_rows:
            raise ValueError(
                "append-row target changed during application; inspect before retry")
        current = [cells for _ln, cells in current_rows
                   if len(cells) == len(header)
                   and tuple(cells[j] for j in key_indexes) == key_tuple]
        if current:
            return old
        lines = current_text.splitlines(keepends=True)
        insert_at = current_rows[-1][0] if current_rows else current_header + 1
        probe = lines[insert_at - 1] if 1 <= insert_at <= len(lines) else ""
        ending = "\r\n" if probe.endswith("\r\n") else "\n"
        new_line = "| " + " | ".join(row[c] for c in header) + " |" + ending
        lines.insert(insert_at, new_line)
        return "".join(lines).encode("utf-8")

    return fx._file_effect(root, rel, "append-row", transform)


def effect_for(name, *, root, workspace=None, bound, source=""):
    """Build the effect list for one admitted effect built-in."""
    if name == "set-field":
        if not _present(bound, "target", "field", "value"):
            raise ValueError("set-field requires target, field and value")
        return [set_field(root, bound["target"], bound["field"], bound["value"],
                          source)]
    if name == "update-row":
        if not _present(bound, "target", "values"):
            raise ValueError("update-row requires a row target and values")
        return [update_row(root, bound["target"], bound["values"], source)]
    if name == "tick-row":
        if not _present(bound, "target"):
            raise ValueError("tick-row requires a row target")
        suffix = bound.get("suffix")
        return [tick_row(root, bound["target"],
                         column=bound.get("column", "Progress"),
                         suffix=None if suffix is _MISSING else suffix,
                         source=source)]
    if name == "append-row":
        if not _present(bound, "owner", "header", "key_columns", "row"):
            raise ValueError("append-row requires owner, header, key_columns and row")
        return [append_row(root, bound["owner"], bound, source)]
    if name == "record-template":
        if not _present(bound, "path", "template"):
            raise ValueError("record-template requires path and template")
        return [record_template(root, bound["path"], bound["template"],
                                bound.get("replacements") or {},
                                previous=bound.get("previous"))]
    if name == "board-issue":
        return [board_issue(bound["repo"], bound["title"], bound["body"],
                            bound["marker"], labels=bound.get("labels") or ())]
    if name == "board-comment":
        return [board_comment(bound["repo"], bound["number"], bound["body"],
                              bound["marker"])]
    if name == "refresh-views":
        if workspace is None:
            raise ValueError("refresh-views requires a workspace")
        return [refresh_views(workspace, bound.get("views", "all"))]
    raise ValueError(f"unknown builtin {name!r}")
