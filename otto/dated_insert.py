"""Insert a reusable group as a single reviewable table and companion patch.

The block id names this instance. Task ids and their internal dependencies
are local to the recipe. A successor selects "*" or one recipe task id.
The two files must be reviewed together. There is deliberately no apply mode.
"""
from __future__ import annotations

import tomllib

from . import dated_edit
from .core.task_text import _tables
from .dated_source import TIMES, _id, _require, _text, _visible, read_sources

_FIELDS = {"companion", "block", "after", "tasks", "before"}
_SCHEDULE = {"id", "follow_up", "intent", "hold", "priority", *TIMES}
_COLUMNS = {"outcome", "route", "scope", "proof"}
_ALLOWED = _SCHEDULE | _COLUMNS | {"assignee", "next_actor", "action", "needs", "subject"}


def _ids(values, label):
    _require(isinstance(values, list), f"expected a list of {label}")
    _require(not any(isinstance(v, str) and "::" in v for v in values),
             "table requires local IDs, keep external prerequisites on hold at source")
    keys = [_id(value) for value in values]
    _require(len(keys) == len(set(keys)), f"duplicate {label}")
    return keys


def _validate(spec):
    _require(isinstance(spec, dict) and spec.keys() == _FIELDS,
             "expected companion, block, after, tasks and before")
    _text(spec["companion"], "companion")
    block = spec["block"]
    _require(isinstance(block, dict) and block.keys() <= _SCHEDULE | {"summary"},
             "invalid block fields")
    prefix = _id(block.get("id"))
    _text(block.get("summary"), "block summary")
    _require(block.get("intent", "proposed") == "proposed", "insert only proposed blocks")
    _require(_ids(spec["after"], "predecessors"), "name at least one prerequisite")
    tasks = spec["tasks"]
    _require(isinstance(tasks, list) and tasks, "expected nonempty tasks")
    names = {}
    for task in tasks:
        _require(isinstance(task, dict) and task.keys() <= _ALLOWED, "invalid task fields")
        key = _id(task.get("id"))
        _require(key not in names, "duplicate recipe task")
        names[key] = f"{prefix}-{key}"
        _require(task.get("intent", "proposed") == "proposed", "insert only proposed tasks")
        for field in sorted(_COLUMNS):
            value = _text(task.get(field), field)
            _require("|" not in value and "<!--" not in value and "-->" not in value,
                     f"unsafe Markdown cell in {field}")
    for task in tasks:
        deps = _ids(task.get("needs", []), "recipe dependencies")
        _require(all(d in names for d in deps), "task needs must use recipe task IDs")
    _require(isinstance(spec["before"], dict) and spec["before"], "expected named successors")
    for successor, selection in spec["before"].items():
        _id(successor)
        _require(isinstance(selection, str) and (selection == "*" or selection in names),
                 "successor must select '*' or one recipe task")
    return names


def _local_predecessors(local, after):
    """Return local task gates and whether the table needs a separate hold."""
    by_ref = {node["ref"]: node for node in local.values()}
    pending = []
    for key in after:
        _require(key in local and local[key]["kind"] in ("task", "block"),
                 "after must name local tasks or blocks")
        pending.append(local[key]["ref"])
    tasks, seen = [], set()
    held = False
    while pending:
        ref = pending.pop()
        if ref in seen:
            continue
        seen.add(ref)
        node = by_ref.get(ref)
        if not node or node["kind"] == "request":
            # A nested block can require a decision from another record.
            held = True
            continue
        if node.get("hold") or node["inherited_holds"] or node["starts"]:
            held = True
        if node["kind"] == "task":
            tasks.append(node["id"])
            if any(k not in by_ref or by_ref[k]["kind"] != "task" for k in node["requires"]):
                held = True
        else:
            # Include entry conditions and inherited gates, not just members.
            pending.extend(node["requires"])
    _require(tasks, "table cannot express these predecessors, keep the work on hold at source")
    return sorted(tasks), held


def _extend_row(line, column, additions):
    """Splice only the requested dependency cell, retaining all other bytes."""
    _require("<!--" not in line and "-->" not in line,
             "review a commented prerequisite manually")
    cells = line.split("|")
    index = column + int(line.lstrip().startswith("|"))
    cell = cells[index]
    old = cell.strip()
    prefix = "" if old in ("", "-", "—") else old + ", "
    left = cell[:len(cell) - len(cell.lstrip())]
    right = cell[len(cell.rstrip()):] if old else ""
    cells[index] = left + prefix + ", ".join(additions) + right
    return "|".join(cells)


def _replacements(bundle, spec, names):
    path = spec["companion"]
    local = {n["id"]: n for n in bundle["nodes"].values() if n["companion"] == path}
    _require(local, "expected a selected companion")
    block_id = spec["block"]["id"]
    _require(not (local.keys() & {block_id, *names.values()}), "use a fresh block ID and task IDs")
    deps, entry_hold = _local_predecessors(local, spec["after"])
    successors = spec["before"]
    history = {event["ref"] for event in bundle["events"]}
    for key in successors:
        node = local.get(key)
        _require(node and node["kind"] == "task", "before must name existing local tasks")
        _require(not node["checked"] and node["ref"] not in history,
                 "preserve existing results and handoffs, propose a new successor instead")

    source = next(iter(local.values()))["source"]
    document, companion = bundle["files"][source], bundle["files"][path]
    authored = {item["id"]: item for item in tomllib.loads(companion)["item"]}
    lines = document.splitlines(keepends=True)
    # Use located rows from the same frozen table reader as read_sources.
    headers = {n: header for header, _, rows in _tables(_visible(document)) for n, _ in rows}
    first = min(local[key]["line"] for key in successors)
    header = headers[first]
    newline = "\r\n" if "\r\n" in document else "\n"
    members = list(names.values())
    for key, selection in sorted(successors.items()):
        n = local[key]["line"]
        if selection == "*":
            additions = members
            needs = [*authored[key].get("needs", []), block_id]
            companion = dated_edit._set_fields(companion, key, {"needs": needs})
        else:
            additions = [names[selection]]
        lines[n - 1] = _extend_row(lines[n - 1], headers[n].index("Depends on"), additions)

    block = dict(spec["block"], kind="block", intent="proposed", members=members,
                 needs=spec["after"])
    companion = dated_edit._append(companion, "item", block)
    rows = []
    for recipe in spec["tasks"]:
        key = names[recipe["id"]]
        internal = [names[d] for d in recipe.get("needs", [])]
        fields = {k: v for k, v in recipe.items() if k not in _COLUMNS}
        fields.update(id=key, kind="task", intent="proposed")
        if internal:
            fields["needs"] = internal
        companion = dated_edit._append(companion, "item", fields)
        # A legacy table can enforce task IDs only. Keep new non-table
        # admission conditions explicit even on a reviewed source patch.
        held = entry_hold or any("hold" in item or "not_before" in item for item in (block, fields))
        row = {header[0]: f"{key} {recipe['outcome']}", "Route": recipe["route"],
               "Depends on": ", ".join(deps + internal), "Scope": recipe["scope"],
               "Focused proof": recipe["proof"],
               "Progress": "[ ] Held for source entry conditions" if held else "[ ]"}
        rows.append("| " + " | ".join(row[k] for k in header) + " |" + newline)
    lines[first - 1:first - 1] = rows
    return {path: companion, source: "".join(lines)}


def insert(root, paths=None, *, at, zone, spec):
    """Preview a fresh reusable task group, preserving the original graph and proof."""
    names = _validate(spec)
    bundle = read_sources(root, paths)
    updated = _replacements(bundle, spec, names)
    result = dated_edit.preview(root, paths, at=at, zone=zone, change={"replace": updated})
    _require(result["before_revision"] == bundle["revision"], "source changed during insertion")
    result["reasons"].append(
        "retain source holds and keep work outside dispatch for gates the table cannot enforce")
    return result
