"""Admitted built-ins for declared transitions (DT-3a).

Every factory here only adapts a resolved declaration (bound handles and
inputs) to the existing writers in ``otto/effects.py``. Row selection and
cell splicing stay in the one shared writer there (``update_table_row`` over
``_row_effect``, extended under RS1.2 with ``section``, ``compound_key`` and
``expected``); this module contains no second row writer for updates.
``append-row`` has no counterpart in ``effects.py``, so its target
resolution and insertion live here over the existing file-effect seam and
table parsing. Factories and probes are read-only; only ``apply()`` writes.

A task card's ``Progress`` is execution state: writing it appends an event to
``refs/otto/tasks/<plan>`` (``otto/task_events.py``) and never edits
``tasks.md``.
"""
import errno
import hashlib
import json
import os
import re
import stat
from collections.abc import Mapping
from pathlib import Path

from . import effects as fx
from .declarations import (EveryValue, RecordHandle, RowHandle, _MISSING, _actor,
                           _allowed, _canonical_role_word, _field_value,
                           _find_tables)
from .effects import _cell_value, _ticked_cell
from .task_events import (DEFAULT_REMOTE, KINDS, STATUS_COLUMN, TaskEventError,
                          TaskEventStore, card_generation, card_status, custody_refusal,
                          new_event, project_task_states, workspace_remote)
from .transitions import Effect, Gate
from .outcomes import Refused

GUARD_BUILTINS = frozenset({"field-in", "field-present", "actor-allowed",
                            "path-exists"})
EFFECT_BUILTINS = frozenset({
    "set-field", "update-row", "append-row", "tick-row",
    "record-template", "board-issue", "board-comment", "refresh-views",
})
#: List formatting is presentation only: the joined text is not the list and
#: no reader reverses it. ``"newline"`` is permitted on ``record-template``
#: alone, where authored template text is the natural sink.
LIST_JOIN_POLICIES = {"comma-space": ", ", "newline": "\n"}
LIST_JOIN_EFFECTS = frozenset({"set-field", "update-row", "append-row",
                               "tick-row", "record-template"})
#: Per-guard overrides may clear only these core-allowlisted business codes.
OVERRIDABLE_GUARD_CODES = {
    "path-exists": frozenset({"path-missing"}),
    "field-present": frozenset({"field-missing"}),
    "field-in": frozenset({"field-in-denied"}),
}


class Refusal(Refused):
    """A built-in precondition failed; carries the refusal Gate (P1-0b).

    This is the named built-in carrier on the one outcome channel: it is a
    ``Refused`` (and so a ``ValueError``) carrying its ``Gate``, raised by the
    guard and effect factories and caught as itself by the effect-prep path —
    the caller holds the same object, so no boundary translation is needed and
    an intervening ``except ValueError`` cannot silently lose it. ``str()`` is
    the gate message.
    """

    def __init__(self, gate: Gate):
        self.gate = gate
        super().__init__(gate.code, gate.message)


def _present(bound, *names):
    return all(name in bound and bound[name] is not _MISSING for name in names)


def _format_scalar_sink(value, list_join, sink_name, source=""):
    """Join a resolved list into the text at one data sink, or pass a scalar.

    A list is presentation, not an encoding: it must carry an explicit
    effect-local ``list_join`` policy, be nonempty, and hold only nonempty
    strings. Anything else refuses before any destination validation runs.
    """
    if isinstance(value, (list, tuple)):
        if list_join is None:
            raise Refusal(Gate(
                "list-unformatted",
                f"{sink_name} received a list without list_join", source))
        if len(value) == 0:
            raise Refusal(Gate("list-empty",
                               f"{sink_name} received an empty list", source))
        if not all(isinstance(el, str) and el.strip() for el in value):
            raise Refusal(Gate(
                "list-invalid-element",
                f"{sink_name} list elements must be nonempty strings", source))
        return LIST_JOIN_POLICIES[list_join].join(value)
    return value


def _path_syntax_gate(item, source):
    """Phase 1 lexical/safety refusal for one path, or ``None`` when safe."""
    if not isinstance(item, str):
        return Gate("path-invalid", "path-exists paths must be strings", source)
    if not item.strip():
        return Gate("path-empty", "path-exists received a blank path", source)
    if any(ord(c) < 32 for c in item):
        return Gate("path-invalid",
                    "path-exists paths must not contain control characters", source)
    if item.startswith("~"):
        return Gate("path-escape",
                    "path-exists paths must not use a home shortcut", source)
    if item.startswith(("/", "\\")):
        return Gate("path-escape",
                    "path-exists paths must be workspace-relative", source)
    if re.match(r"^[A-Za-z]:", item):
        return Gate("path-escape", "path-exists paths must not name a drive", source)
    if "\\" in item:
        return Gate("path-escape",
                    "path-exists paths must not use backslashes", source)
    parts = item.split("/")
    if ".." in parts:
        return Gate("path-escape",
                    "path-exists paths must not traverse upward", source)
    if "" in parts or "." in parts:
        return Gate("path-invalid",
                    "path-exists paths must not contain empty or dot components",
                    source)
    return None


def _open_component(cur_fd, part):
    """Open one directory component under ``cur_fd`` without following links."""
    return os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                   dir_fd=cur_fd)


def _component_is_symlink(cur_fd, part):
    """Whether ``part`` under ``cur_fd`` is itself a symlink (no follow).

    ``O_NOFOLLOW | O_DIRECTORY`` reports ``ELOOP`` for a symlink component on
    Linux but ``ENOTDIR`` on Darwin; ``lstat`` disambiguates the two so a
    symlink is always a ``path-escape`` and only a real non-directory is a
    ``path-wrong-type``.
    """
    try:
        mode = os.stat(part, dir_fd=cur_fd, follow_symlinks=False).st_mode
    except OSError:
        return False
    return stat.S_ISLNK(mode)


def _walk_gate(exc, cur_fd, part, item, source):
    """Map an intermediate-component walk error to ``(Gate, waivable)``."""
    if exc.errno == errno.ELOOP or (exc.errno == errno.ENOTDIR
                                    and _component_is_symlink(cur_fd, part)):
        return Gate("path-escape",
                    f"path {item!r} passes through a symlink", source), False
    if exc.errno == errno.ENOTDIR:
        return Gate("path-wrong-type",
                    f"path {item!r} passes through a non-directory",
                    source), False
    if exc.errno in (errno.EACCES, errno.EPERM):
        return Gate("path-inaccessible",
                    f"path {item!r} could not be read", source), False
    if exc.errno == errno.ENOENT:
        return Gate("path-missing",
                    f"path {item!r} does not exist", source), True
    return Gate("path-resolution-failed",
                f"path {item!r} could not be resolved", source), False


def _probe_path(item, base_fd, allow_dir, source):
    """Descriptor-relative existence and type probe for one safe relative path.

    Each intermediate component is opened ``O_DIRECTORY | O_NOFOLLOW`` from
    the confinement descriptor and the leaf is ``stat``-ed with
    ``follow_symlinks=False``, so no path component or leaf is ever followed
    and there is no check/open gap. Returns ``(gate, waivable)``: ``gate`` is
    ``None`` when the path resolves to an allowed entry, and ``waivable``
    marks ``path-missing`` so the caller emits it only when the whole list
    carries no non-waivable refusal.
    """
    parts = item.split("/")
    cur = base_fd
    opened = []
    try:
        for part in parts[:-1]:
            try:
                nxt = _open_component(cur, part)
            except OSError as exc:
                return _walk_gate(exc, cur, part, item, source)
            opened.append(nxt)
            cur = nxt
        leaf = parts[-1]
        try:
            mode = os.stat(leaf, dir_fd=cur, follow_symlinks=False).st_mode
        except FileNotFoundError:
            return Gate("path-missing",
                        f"path {item!r} does not exist", source), True
        except PermissionError:
            return Gate("path-inaccessible",
                        f"path {item!r} could not be read", source), False
        except OSError:
            return Gate("path-resolution-failed",
                        f"path {item!r} could not be resolved", source), False
        if stat.S_ISLNK(mode):
            return Gate("path-escape",
                        f"path {item!r} is a symlink", source), False
        if stat.S_ISDIR(mode):
            if not allow_dir:
                return Gate("path-wrong-type",
                            f"path {item!r} is a directory", source), False
        elif not stat.S_ISREG(mode):
            return Gate("path-wrong-type",
                        f"path {item!r} is not a regular file", source), False
        return None, False
    finally:
        for fd in reversed(opened):
            try:
                os.close(fd)
            except OSError:
                pass


def _record_base_fd(root_fd, handle, opened, source):
    """Open ``base = "record"``'s confinement directory from ``root_fd``.

    Every component of the record's containing directory is opened with
    ``O_DIRECTORY | O_NOFOLLOW`` so no component may be a symlink and the
    base cannot leave the workspace or reach a sibling record. Each opened
    descriptor is appended to ``opened`` for the caller to close. Returns
    ``(fd, None)`` on success or ``(None, Gate)`` on refusal.
    """
    rel = getattr(handle, "source_path", None)
    if not isinstance(rel, str) or not rel:
        return None, Gate("path-invalid",
                          "path-exists base 'record' requires a record binding",
                          source)
    record_path = Path(rel)
    if (record_path.anchor or record_path.is_absolute() or "\\" in rel
            or re.match(r"^[A-Za-z]:", rel)):
        return None, Gate("path-escape",
                          "path-exists record binding must be workspace-relative",
                          source)
    cur = root_fd
    for part in record_path.parent.parts:
        if part in ("", ".", ".."):
            return None, Gate("path-escape",
                              "path-exists record binding escapes the workspace",
                              source)
        try:
            nxt = _open_component(cur, part)
        except OSError as exc:
            if exc.errno == errno.ELOOP or (
                    exc.errno == errno.ENOTDIR
                    and _component_is_symlink(cur, part)):
                return None, Gate(
                    "path-escape",
                    "path-exists record binding passes through a symlink",
                    source)
            return None, Gate(
                "path-resolution-failed",
                "path-exists record binding could not be resolved", source)
        opened.append(nxt)
        cur = nxt
    return cur, None


def _guard_path_exists(bound, source, root):
    """Two-phase ``path-exists``: safety for every path before any existence.

    Traversal is descriptor-relative: each component is opened with
    ``O_DIRECTORY | O_NOFOLLOW`` from a workspace-root descriptor and the
    leaf is ``stat``-ed with ``follow_symlinks=False``. No path is ever
    resolved or followed, so a symlink anywhere — inside the workspace,
    outside it or dangling — refuses as ``path-escape``, and there is no
    path-based check/open gap (TOCTOU).
    """
    if root is None:
        return [Gate("path-resolution-failed",
                     "path-exists requires a workspace root", source)]
    if not (hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW")):
        return [Gate("path-resolution-failed",
                     "path-exists requires descriptor-relative traversal",
                     source)]
    root_canon = Path(root).resolve()
    raw = bound.get("path", _MISSING)
    if raw is _MISSING or raw is None:
        return [Gate("path-empty", "path-exists received no path", source)]
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        return [Gate("path-invalid",
                     "path-exists path must be a string or an array of strings",
                     source)]
    if not items:
        return [Gate("path-empty", "path-exists received an empty list", source)]
    try:
        root_fd = os.open(str(root_canon), os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        return [Gate("path-resolution-failed",
                     "path-exists workspace root could not be opened", source)]
    opened = [root_fd]
    try:
        base_fd = root_fd
        if bound.get("base", "root") == "record":
            base_fd, gate = _record_base_fd(root_fd, bound.get("record"),
                                            opened, source)
            if gate is not None:
                return [gate]
        allow_dir = bound.get("allow_dir") is True
        non_waivable = []
        missing = []
        for item in items:
            syntax = _path_syntax_gate(item, source)
            if syntax is not None:
                non_waivable.append(syntax)
                continue
            gate, waivable = _probe_path(item, base_fd, allow_dir, source)
            if gate is None:
                continue
            (missing if waivable else non_waivable).append(gate)
        # A non-waivable refusal anywhere refuses the whole guard, in input
        # order, regardless of any waivable miss elsewhere in the list.
        return non_waivable if non_waivable else missing
    finally:
        for fd in reversed(opened):
            try:
                os.close(fd)
            except OSError:
                pass


def guard(name, bound, source, actor=None, root=None):
    """Evaluate one guard built-in over resolved inputs; [] means pass."""
    if name == "field-in":
        if not _present(bound, "record", "field", "values"):
            return [Gate("field-in-unresolved",
                         "field-in inputs could not be resolved", source)]
        actual = _field_value(bound["record"], str(bound["field"]))
        if actual is _MISSING or actual is None:
            return [Gate("field-missing",
                         f"field {bound['field']!r} is missing", source)]
        values = bound["values"]
        if isinstance(values, EveryValue):
            # Every named value must hold: the requested and the verified head
            # (say) must both equal the recorded field, never either alone.
            if not values or not all(str(actual) == str(v) for v in values):
                return [Gate("field-in-denied",
                             f"field {bound['field']!r} value {actual!r} does not "
                             f"match every required value", source)]
            return []
        if str(actual) not in [str(v) for v in values]:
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
    if name == "path-exists":
        return _guard_path_exists(bound, source, root)
    return [Gate("guard-unknown", f"unknown builtin guard {name!r}", source)]


def _expected_snapshot(target: RowHandle, updates):
    columns = list(target.key_columns) + [c for c in updates
                                          if c not in target.key_columns]
    return {column: str(target.cells[column]) for column in columns
            if column in target.cells}


#: The event a typed review verdict records. Only a cleared review completes.
_VERDICT_EVENTS = {"ACCEPT": "tick", "HOLD": "evidence", "REJECT": "evidence"}


def _status_effect(root, target: RowHandle, status, kind=None, actor="otto", holder=None,
                   verdict=None, source="", remote=DEFAULT_REMOTE):
    """Append one card status to the plan's task event ref, compare-and-swap.

    The event is declared, never read from the checkbox: ``kind``, or a typed
    review ``verdict``. A kind that contradicts the status, a claim or release
    the recorded custody does not allow, and a ref that cannot be written all
    refuse at preflight, before any effect of the transition can land. The write
    is bound to the card as the row binding observed it: any other write on this
    card since refuses it, while other cards may move. A write that changes
    nothing (the same status, and for a claim or release the same claimer) is
    not needed.
    """
    _cell_value(status)
    plan, task_id, committed, observed = target.card
    if verdict is not None:
        verdict = str(verdict)
        if kind is not None or verdict not in _VERDICT_EVENTS:
            raise Refusal(Gate("task-event", "declare one event, or one of the verdicts "
                               + ", ".join(_VERDICT_EVENTS), source))
        kind = _VERDICT_EVENTS[verdict]
    if kind is None:
        raise Refusal(Gate("task-event", f"writing the status of task {task_id} needs an "
                           "explicit event or verdict", source))
    if kind not in KINDS:
        raise ValueError(f"unknown task event kind {kind!r}")
    store = TaskEventStore(root, plan, remote=remote)
    holder = None if holder is None else str(holder)
    meta = {"status": status}
    if holder is not None:
        meta["holder"] = holder
    if verdict is not None:
        meta["verdict"] = verdict
    try:
        new_event(plan, task_id, kind, actor, meta=meta)
    except TaskEventError as exc:
        raise Refusal(Gate("task-event", str(exc), source)) from exc
    try:
        store.preflight()
        events = store.read(observed) if observed else []
    except TaskEventError as exc:
        raise Refusal(Gate("task-event-authority", str(exc), source)) from exc

    def state_of(events):
        return project_task_states(events).get(task_id)

    def current():
        tip = store.tip()
        return state_of(store.read(tip)) if tip else None

    seen = str(target.cells[STATUS_COLUMN])
    claimant = holder or (actor if kind in ("claim", "release") else None)

    def done(state):
        if card_status(committed, state, plan) != status:
            return False
        claimer = state.claimer if state else None
        if kind == "claim":
            return claimer == claimant
        return kind != "release" or claimer is None

    state = state_of(events)
    if not done(state) and (reason := custody_refusal(state, kind, claimant)):
        raise Refusal(Gate("task-custody", reason, source))

    # The card state this write builds on names one intent: the commit journal
    # and the event log recognise its retry, and a re-claim after a release is a
    # new one. Other cards' events never change it.
    intent = (actor, kind, meta)
    generation = card_generation(events, task_id, intent)
    payload = hashlib.sha256(json.dumps([plan, task_id, actor, kind, meta, generation],
                                        sort_keys=True).encode()).hexdigest()

    def check(events):
        state = state_of(events)
        if done(state):
            return False
        if (card_generation(events, task_id, intent) != generation
                or card_status(committed, state, plan) != seen):
            raise ValueError(f"task {task_id} status changed since preflight; "
                             "inspect before retry")
        return True

    def apply():
        event = new_event(plan, task_id, kind, actor, meta=meta,
                          event_id=f"{kind}:{payload}")
        return store.ref if store.append_with_retry([event], check=check) else None

    return Effect(f"record {kind} of {task_id} on {store.ref}", "change",
                  lambda: not done(current()), apply, payload=payload)


def update_row(root, target: RowHandle, values, source="", list_join=None,
               event=None, actor="otto", holder=None, verdict=None,
               remote=DEFAULT_REMOTE):
    """Adapt a row binding to the shared writer in ``otto/effects.py``.

    On a task card ``Progress`` goes to the task event ref (published to
    ``remote``) as ``event``, or as the event of a review ``verdict``, by
    ``actor`` (for ``holder``); other cells still edit ``tasks.md``.
    """
    if not isinstance(target, RowHandle):
        raise ValueError("update-row requires a row target")
    if not isinstance(values, Mapping) or not values:
        raise ValueError("update-row requires a nonempty values mapping")
    updates = {str(k): str(_format_scalar_sink(
        v, list_join, f"update-row cell {k!r}", source))
        for k, v in values.items()}
    if target.card is None or STATUS_COLUMN not in updates:
        return _cell_update(root, target, updates, source)
    status = _status_effect(root, target, updates.pop(STATUS_COLUMN), event, actor, holder,
                            verdict, source, remote)
    if not updates:
        return status
    cells = _cell_update(root, target, updates, source)
    return Effect(f"{cells.name}; {status.name}", "change",
                  lambda: cells.needed() or status.needed(),
                  lambda: ", ".join(filter(None, (cells.apply(), status.apply()))) or None,
                  payload=f"{cells.payload}:{status.payload}")


def _cell_update(root, target: RowHandle, updates, source):
    header = target.header
    if target.card is not None and target.card[2] is None:
        header = tuple(c for c in header if c != STATUS_COLUMN)
    for column in updates:
        if column in target.key_columns:
            raise Refusal(Gate("update-row-key",
                               f"update-row cannot update key column {column!r}",
                               source))
        if column not in header:
            raise ValueError(f"update-row column {column!r} is not in the header")
    expected = _expected_snapshot(target, updates)
    if target.key_mode == "task-id":
        return fx.update_table_row(
            root, target.path, header, target.key[0], updates,
            key_column=target.key_columns[0], task_id=True,
            section=target.section, expected=expected)
    return fx.update_table_row(
        root, target.path, header, None, updates,
        section=target.section,
        compound_key=tuple(zip(target.key_columns, target.key)),
        expected=expected)


def set_field(root, target, field, value, source="", list_join=None, actor="otto",
              remote=DEFAULT_REMOTE):
    """Set an existing record field, or a non-key row cell via the writer."""
    value = _format_scalar_sink(value, list_join, f"set-field {str(field)!r}", source)
    if isinstance(target, RowHandle):
        return update_row(root, target, {str(field): value}, source, actor=actor,
                          remote=remote)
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


def tick_row(root, target: RowHandle, column=STATUS_COLUMN, suffix=None, source="",
             list_join=None, actor="otto", remote=DEFAULT_REMOTE):
    """Tick the bound row: a task card on its event ref, else ``tick_table_row``."""
    if not isinstance(target, RowHandle):
        raise ValueError("tick-row requires a row target")
    if suffix is not None:
        suffix = _format_scalar_sink(suffix, list_join, "tick-row suffix", source)
    if target.card is not None and str(column) == STATUS_COLUMN:
        status = _ticked_cell(str(target.cells[STATUS_COLUMN]),
                              None if suffix is None else str(suffix))
        return _status_effect(root, target, status, "tick", actor, source=source,
                              remote=remote)
    return fx.tick_table_row(
        root, target.path, target.header, target.key[0],
        column=str(column),
        suffix=None if suffix is None else str(suffix),
        key_column=target.key_columns[0],
        task_id=target.key_mode == "task-id")


def record_template(root, path, template, replacements=None, previous=None,
                    list_join=None, source=""):
    joined = {str(k): str(_format_scalar_sink(
        v, list_join, f"record-template replacement {k!r}", source))
        for k, v in (replacements or {}).items()}
    return fx.record_from_template(
        root, str(path), str(template), joined, previous=previous)


def board_issue(repo, title, body, marker, labels=()):
    return fx.create_issue(str(repo), str(title), str(body), str(marker),
                           labels=tuple(labels or ()))


def board_comment(repo, number, body, marker, run=None, logical_board=None):
    repo, number = str(repo), int(number)
    body, marker = str(body), str(marker)
    if run is None:
        return fx.comment_issue(repo, number, body, marker)
    return fx.logical_board_comment(repo, number, body, marker, run=str(run),
                                    logical_board=None if logical_board is None
                                    else str(logical_board))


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


def append_row(root, owner: RecordHandle, inputs, source="", list_join=None):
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
        if value is _MISSING:
            raise Refusal(Gate("append-row-shape",
                               f"append-row cell {column!r} must be text", source))
        # Key columns stay scalar strings; only data cells take the join.
        policy = None if column in key_columns else list_join
        value = _format_scalar_sink(value, policy, f"append-row cell {column!r}", source)
        if not isinstance(value, str):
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
    if found == [] and Path(rel).name == "tasks.md" and STATUS_COLUMN in header:
        # A current pack has no status column: a new card is open by default.
        if row.pop(STATUS_COLUMN) != "[ ]" or STATUS_COLUMN in key_columns:
            raise Refusal(Gate("append-row-shape",
                               f"{rel} has no {STATUS_COLUMN} column: execution state "
                               "lives on the task event ref", source))
        header = tuple(c for c in header if c != STATUS_COLUMN)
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


def effect_for(name, *, root, workspace=None, bound, source="", list_join=None,
               actor="otto"):
    """Build the effect list for one admitted effect built-in."""
    remote = workspace_remote(workspace)
    if name == "set-field":
        if not _present(bound, "target", "field", "value"):
            raise ValueError("set-field requires target, field and value")
        return [set_field(root, bound["target"], bound["field"], bound["value"],
                          source, list_join, actor, remote)]
    if name == "update-row":
        if not _present(bound, "target", "values"):
            raise ValueError("update-row requires a row target and values")
        optional = {key: bound[key] for key in ("event", "holder", "verdict")
                    if bound.get(key, _MISSING) is not _MISSING}
        return [update_row(root, bound["target"], bound["values"], source, list_join,
                           actor=actor, remote=remote, **optional)]
    if name == "tick-row":
        if not _present(bound, "target"):
            raise ValueError("tick-row requires a row target")
        suffix = bound.get("suffix")
        return [tick_row(root, bound["target"],
                         column=bound.get("column", STATUS_COLUMN),
                         suffix=None if suffix is _MISSING else suffix,
                         source=source, list_join=list_join, actor=actor, remote=remote)]
    if name == "append-row":
        if not _present(bound, "owner", "header", "key_columns", "row"):
            raise ValueError("append-row requires owner, header, key_columns and row")
        return [append_row(root, bound["owner"], bound, source, list_join)]
    if name == "record-template":
        if not _present(bound, "path", "template"):
            raise ValueError("record-template requires path and template")
        return [record_template(root, bound["path"], bound["template"],
                                bound.get("replacements") or {},
                                previous=bound.get("previous"),
                                list_join=list_join, source=source)]
    if name == "board-issue":
        return [board_issue(bound["repo"], bound["title"], bound["body"],
                            bound["marker"], labels=bound.get("labels") or ())]
    if name == "board-comment":
        return [board_comment(bound["repo"], bound["number"], bound["body"],
                              bound["marker"], bound.get("run"),
                              bound.get("logical_board"))]
    if name == "refresh-views":
        if workspace is None:
            raise ValueError("refresh-views requires a workspace")
        return [refresh_views(workspace, bound.get("views", "all"))]
    raise ValueError(f"unknown builtin {name!r}")


def _register_engine_module() -> None:
    """Hand this module to the engine's declared seam.

    ``declarations`` guards and materialises declared builtin effects through
    ``guard`` / ``effect_for`` / ``record_result`` / ``Refusal`` /
    ``LIST_JOIN_*`` and ``checks`` reads ``guard``.  §2 keeps the ``engine``
    stratum one-directional, so these arrive over the seam in
    :mod:`otto.core.engine_seams` instead of a ``checks → builtins`` /
    ``declarations → builtins`` import.  The module itself is handed over, not
    the individual callables: those call sites resolve the name at call time.
    The composition root reconciles it on first use; see ``otto.bootstrap.composition``.
    """
    import sys
    from .core.engine_seams import register_builtins_module
    register_builtins_module(sys.modules[__name__])


_register_engine_module()
