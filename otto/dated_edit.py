"""Preview changes to local dated work. Never schedule, dispatch or publish.

Writers cooperate through one workspace lock, even when they edit different
companions. Events, record timing and item edits use the same read/preview/CAS path.
A reviewed patch is the only output for wider source changes.

The read observes this checkout's local ``refs/otto/tasks/<plan>`` events and the
exact commit each was captured at, so preview and apply compare one consistent
observation. Sync those refs first (``otto task-events sync --plan <plan>``) when
a remote writer may have moved them; a ref that moves mid-read is refused.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tomllib
from zoneinfo import ZoneInfo

from .core.declaration_text import parse_declaration
from .dated_source import (
    TIMES as _DATES, _directory, _discover, _path, _read, _visible, actor as _actor, instant,
    parse_date, read_sources,
)

_CONTROLS = {*_DATES, "needs", "members", "action", "hold", "summary", "section", "subject", "priority"}
_PROTECTED = ("id", "kind", "initiative", "requested_by", "source", "companion", "intent", "assignee", "next_actor",
              "follow_up", "holder", "generation", "progress", "scope", "proof", "route")
_LOCK = ".otto-dated-work.lock"


def preview(root, paths=None, *, at, zone, change, apply=None, observed_at=None):
    """Validate an edit. A trusted host may cap receipts independently of the display clock."""
    return _run(root, paths, at, zone, apply, change=change, observed_at=observed_at)


def record_event(root, paths=None, *, at, zone, item, kind, actor, evidence, event_id,
                 subject, offer=None, recorded_at=None, apply=None):
    """Preview or append a receipt. The local caller supplies the actor identity."""
    if recorded_at is not None:
        instant(recorded_at)
    event = dict(item=item, kind=kind, actor=actor, evidence=evidence, event_id=event_id,
                 subject=subject, offer=offer, recorded_at=recorded_at)
    return _run(root, paths, at, zone, apply, event=event)


def _literal(value):
    # JSON's scalar string syntax is a subset of TOML, except for raw DEL.
    if not (isinstance(value, str) or type(value) is int or
            isinstance(value, list) and all(isinstance(s, str) for s in value)):
        raise ValueError("use quoted text, an integer or a list of strings")
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _append(text, table, row):
    if not isinstance(row, dict) or not row or any(
            not isinstance(k, str) or not re.fullmatch("[a-z_]+", k) for k in row):
        raise ValueError(f"invalid {table} fields")
    newline = "\r\n" if "\r\n" in text else "\n"
    header = "[timing]" if table == "timing" else f"[[{table}]]"
    body = [header, *(f"{k} = {_literal(row[k])}" for k in sorted(row))]
    return text + (newline if text.endswith("\n") else newline * 2) + newline.join(body) + newline


def _span(text, start):
    """Find a whole assignment, including multiline arrays, without eating its comment."""
    prefix = re.compile(r"[ \t]*(?:[a-z_]+|'[^'\n]+'|\"[^\"\n]+\")[ \t]*=[ \t]*").match(text, start)
    if not prefix:
        raise ValueError("targeted edits need one item field per assignment")
    # Only tomllib decides if a candidate delimiter is outside a value.
    for stop in re.compile(r"#|\n|\Z").finditer(text, prefix.end()):
        end = stop.start()
        value = text[prefix.end():end].rstrip(" \t\r")
        try:
            tomllib.loads("v=" + value)
        except tomllib.TOMLDecodeError:
            continue
        return prefix.end(), prefix.end() + len(value)
    raise ValueError("cannot locate the end of the item field")


def _set_fields(text, item, fields):
    """Edit one [[item]], or the owning [timing] table when item is None."""
    if not isinstance(fields, dict) or not fields or set(fields) - _CONTROLS:
        raise ValueError("set requires planning fields only, never identity or assignment")
    if item is None and set(fields).difference(_DATES):
        raise ValueError("record timing accepts date fields only")
    doc, lines = parse_declaration(text, "commitments.toml")
    if item is None:
        if "timing" not in doc:
            if None in fields.values():
                raise ValueError("cannot remove an absent timing field")
            return _append(text, "timing", fields)
        row, branch = doc["timing"], ("timing",)
    else:
        index = next(i for i, row in enumerate(doc["item"]) if row["id"] == item)
        row, branch = doc["item"][index], ("item", index)
    offsets = [0, *(m.end() for m in re.finditer("\n", text))]
    header = offsets[lines.line(branch) - 1]
    if not text[header:].lstrip(" \t").startswith("[" if item is None else "[["):
        raise ValueError("use a proposal patch for inline TOML tables")
    newline = "\r\n" if "\r\n" in text else "\n"
    changes, additions = [], []
    for key, value in sorted(fields.items()):
        if key in row:
            start = offsets[lines.line((*branch, key)) - 1]
            left, right = _span(text, start)
            if value is None:
                # A trailing comment survives as its own comment line.
                stop = text.find("\n", right)
                stop = stop + 1 if stop >= 0 else len(text)
                trailing = text[right:stop]
                changes.append((start, stop, trailing if "#" in trailing else ""))
                del row[key]
                continue
            # JSON true and 1.0 compare equal to 1 but are invalid priorities.
            if row[key] != value or type(row[key]) is not type(value):
                changes.append((left, right, _literal(value)))
        elif value is None:
            raise ValueError(f"cannot remove absent field {key}")
        else:
            additions.append(f"{key} = {_literal(value)}{newline}")
        row[key] = value
    if additions:
        start = text.find("\n", header) + 1
        if start:
            changes.append((start, start, "".join(additions)))
        else:
            # An empty [timing] table can end at its header without a newline.
            changes.append((len(text), len(text), newline + "".join(additions).removesuffix(newline)))
    for left, right, value in sorted(changes, reverse=True):
        text = text[:left] + value + text[right:]
    if tomllib.loads(text) != doc:
        raise ValueError("cannot edit this layout safely, use a proposal patch")
    return text


def _changes(bundle, change):
    if not isinstance(change, dict):
        raise ValueError("expected an edit object")
    nodes, files = bundle["nodes"], bundle["files"]
    companions = {n["companion"] for n in nodes.values()}
    if set(change) == {"replace"}:
        updates = change["replace"]
        allowed = companions | {n["source"] for n in nodes.values()}
        if (not isinstance(updates, dict) or not updates or set(updates) - allowed
                or any(not isinstance(s, str) for s in updates.values())):
            raise ValueError("replace accepts only selected Markdown and companion text")
        return updates, ["whole-source changes require a reviewed patch"]
    if set(change) == {"companion", "add"}:
        path = change["companion"]
        if not isinstance(path, str) or path not in companions:
            raise ValueError("add requires a selected companion")
        return {path: _append(files[path], "item", change["add"])}, ["new items require a reviewed patch"]
    if set(change) not in ({"ref", "set"}, {"ref", "set", "actor"}):
        raise ValueError("expected ref/set with optional actor, companion/add or replace")
    ref = change["ref"]
    if "actor" in change:
        _actor(change["actor"])
    if not isinstance(ref, str):
        raise ValueError("expected a selected qualified item or record ref")
    if ref not in nodes:
        # A first [timing] proposal has no accountable role yet. An actor
        # named on a task or supplied by the caller cannot confer that role.
        for node in nodes.values():
            if ref == f"{bundle['workspace']}::{node['record']}":
                path = node["companion"]
                return {path: _set_fields(files[path], None, change["set"])}, [
                    "first record timing requires a reviewed patch"]
        raise ValueError("expected a selected qualified item or record ref")
    node = nodes[ref]
    if node.get("follow_up") and "actor" in change and change["actor"] != node["follow_up"]:
        raise ValueError("only the current follow_up may apply a targeted edit")
    reasons = []
    if not node.get("follow_up") or not change.get("actor"):
        reasons.append("no matching follow_up supplied")
    path = node["companion"]
    item = None if node["kind"] == "record" else node["id"]
    return {path: _set_fields(files[path], item, change["set"])}, reasons


def _outside_mapping(bundle, path):
    """Keep Markdown outside the mapped rows and questions byte-identical."""
    nodes = [n for n in bundle["nodes"].values() if n["source"] == path]
    rows = {n["line"] for n in nodes if n["kind"] == "task"}
    sections = {n["line"] for n in nodes if n["kind"] == "request"}
    source = bundle["files"][path]
    outside, inside = [], False
    for line, (plain, raw) in enumerate(zip(_visible(source).split("\n"), source.splitlines(True)), 1):
        if re.match(r"^ {0,3}#{1,2}(?:[ \t]|$)", plain):
            inside = line in sections
        if not inside and line not in rows:
            outside.append(raw)
    return "".join(outside)


def _verify_plan(old, new):
    """A proposal can insert rows and edit dependencies, never rewrite evidence."""
    if old["events"] != new["events"]:
        raise ValueError("event history is append-only, use record_event")
    for path, text in old["files"].items():
        if (path.endswith(".md") and text != new["files"][path] and
                _outside_mapping(old, path) != _outside_mapping(new, path)):
            raise ValueError(f"{path}: unrelated edit outside selected rows or sections")
    for ref, node in old["nodes"].items():
        other = new["nodes"].get(ref)
        if other is None or any(other.get(k) != node.get(k) for k in _PROTECTED):
            raise ValueError(f"{ref}: cannot remove or change identity, custody, intent or task evidence")
        if node["kind"] == "task" and node["summary"] != other["summary"]:
            raise ValueError(f"{ref}: task outcomes belong to the owning table")
    for ref in new["nodes"].keys() - old["nodes"].keys():
        node = new["nodes"][ref]
        if (node["intent"] != "proposed" or node.get("checked") or node.get("holder")
                or node["kind"] == "task" and node["ambiguous"]):
            raise ValueError("new items must be proposed, without assigned custody or progress")


def _patch(original, updated):
    parts = []
    for path in sorted(updated):
        left = original[path].splitlines(keepends=True)
        right = updated[path].splitlines(keepends=True)
        for line in unified_diff(left, right, "a/" + path, "b/" + path):
            parts.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(parts)


def _coverage(bundle):
    nodes = bundle["nodes"]
    return dict(workspace=bundle["workspace"], revision=bundle["revision"],
                files=sorted(bundle["files"]), items=len(nodes),
                sources=sorted({n["companion"] for n in nodes.values()}),
                unresolved=sorted({k for n in nodes.values() for k in n["requires"] if k not in nodes}))


def _complete(fd, bundle):
    """Partial selections cannot establish custody or unique event IDs across the workspace."""
    return {n["companion"] for n in bundle["nodes"].values()} == set(_discover(fd))


def _critical_path(bundle):
    """Longest structural chain in the selected graph, independent of durations."""
    lengths, previous = {}, {}
    for ref in bundle["order"]:
        if bundle["nodes"][ref]["kind"] == "record":
            continue
        known = (k for k in bundle["nodes"][ref]["requires"] if k in lengths)
        parent = max(known, key=lengths.get, default=None)
        previous[ref] = parent
        lengths[ref] = lengths.get(parent, 0) + 1
    ref = max(lengths, key=lengths.get, default=None)
    chain = []
    while ref is not None:
        chain.append(ref)
        ref = previous[ref]
    return chain[::-1]


def _conflicts(bundle, display):
    """Warnings only. Hard start/deadline contradictions fail source validation."""
    from .dated_work import civil_instant

    def bound(value, zone, end=False):
        if not value:
            return None
        parsed = parse_date(value)
        if isinstance(parsed, datetime):
            return parsed.astimezone(timezone.utc)
        if zone:
            local = civil_instant(parsed, ZoneInfo(zone), "deadline" if end else "not_before")
            return local.astimezone(timezone.utc)
        return None

    # A record deadline is a warning boundary for this companion only. It
    # neither shifts its children's dates nor creates a dependency edge.
    deadlines = {n["companion"]: (key, bound(n["deadline"], n["source_zone"], True))
                 for key, n in bundle["nodes"].items() if n["kind"] == "record" and "deadline" in n}
    conflicts, dates, earliest = [], {}, {}
    for ref in bundle["order"]:
        n = bundle["nodes"][ref]
        zone = n["source_zone"]
        due = bound(n.get("deadline"), zone, True)
        target = bound(n.get("target"), zone, True)
        dates[ref] = min((t for t in (target, due) if t), default=None)
        starts = [bound(x, zone) for x in n["starts"]]
        earliest[ref] = max((x for x in starts + [earliest.get(k) for k in n["requires"]]
                             if x is not None), default=None)
        if not zone and any(len(x) == 10 for x in [
                *n["starts"], *(n[k] for k in ("deadline", "target", "check_at") if k in n)]):
            conflicts.append(dict(ref=ref, reason="unresolved source time zone"))
        schedule = (("target", target), ("check_at", bound(n.get("check_at"), zone)),
                    ("plan_day", bound(n.get("plan_day"), display)))
        for field, stamp in schedule:
            if due and stamp and stamp > due:
                conflicts.append(dict(ref=ref, reason=f"{field} after deadline"))
        if n["kind"] != "record" and n["companion"] in deadlines:
            record, limit = deadlines[n["companion"]]
            start = max((s for s in starts if s is not None), default=None)
            for field, stamp in (*schedule, ("not_before", start), ("deadline", due)):
                if limit and stamp and stamp > limit:
                    conflicts.append(dict(ref=ref, record=record, reason=f"{field} after record deadline"))
        if target and any(start and start > target for start in starts):
            conflicts.append(dict(ref=ref, reason="earliest start after target"))
        for key in n["requires"]:
            if dates[ref] and earliest.get(key) and earliest[key] > dates[ref]:
                conflicts.append(dict(ref=ref, predecessor=key,
                                      reason="prerequisite cannot start before dependent is due"))
            elif dates.get(key) and dates[ref] and dates[key] > dates[ref]:
                conflicts.append(dict(ref=ref, predecessor=key,
                                      reason="prerequisite planned after dependent"))
    return conflicts


def _index(view):
    # A decision receipt's evidence stays at the source. Carry only the state
    # needed to review this edit, with no second tracker of source progress.
    fields = (*_DATES, "priority", "priority_source", "kind", "line", "source", "summary",
              "section", "action", "intent",
              "subject", "source_zone", "starts", "needs", "members", "requires", "hold",
              "inherited_holds", "source_held", "state", "blocking", "reasons", "releases",
              "successors", "actor", "assignee", "next_actor", "holder", "generation",
              "follow_up", "date_flags", "fingerprint", "history", "eligible", "completed",
              "pending_events", "stale_events", "receipt", "occurrence", "handoff")
    return {i["ref"]: {k: i[k] for k in fields if k in i} for i in view["items"]}


def _impact(old, new, before, after):
    changed, blocked, unblocked, ready, invalidated = [], [], [], [], []
    for key in sorted(before.keys() | after.keys()):
        left, right = before.get(key), after.get(key)
        # A previous row insertion moves line numbers without changing the
        # work, its evidence or its holder's obligations.
        if left and right and {**left, "line": right["line"]} == right:
            continue
        changed.append(dict(ref=key, before=left, after=right))
        if right and right["eligible"] and not (left and left["eligible"]):
            ready.append(key)
        if not left or not right:
            continue
        if ((not left["blocking"] and right["blocking"]) or
                (left["eligible"] and right["state"] in {"held", "unknown", "later", "waiting"})):
            blocked.append(key)
        elif left["blocking"] and not right["blocking"]:
            unblocked.append(key)
        if ((left["completed"] and not right["completed"]) or
                ((left["history"] or left["completed"]) and
                 left["fingerprint"] != right["fingerprint"])):
            invalidated.append(key)
    holders = {item[field] for row in changed for item in (row["before"], row["after"]) if item
               for field in ("actor", "holder", "follow_up") if item.get(field)}
    return dict(changed=changed, affected_holders=sorted(holders), newly_blocked=blocked,
                newly_unblocked=unblocked, newly_ready=ready, invalidated=invalidated,
                critical_path=dict(before=_critical_path(old), after=_critical_path(new)),
                coverage=dict(before=_coverage(old), after=_coverage(new)))


def _guards(impact, *, event_ref=None):
    """Don't silently disturb in-flight assignments or lift source restrictions."""
    for change in impact["changed"]:
        old, new = change["before"], change["after"]
        if not old or not new or change["ref"] == event_ref:
            continue
        if ((old.get("hold") and old.get("hold") != new.get("hold")) or
                set(old["inherited_holds"]) - set(new["inherited_holds"])):
            yield "an existing hold requires source review"
        if (old["intent"] == "confirmed" and old.get("action", "work") != new.get("action", "work")):
            yield "a confirmed action change requires source review"
        if (new["kind"] == "task" and new["completed"] and not new["history"]
                and old["fingerprint"] != new["fingerprint"]):
            yield "binding checked source proof to a different result requires source review"
        if set(old["stale_events"]) - set(new["stale_events"]):
            yield "reinstating historical evidence requires source review"
        if (old.get("receipt") in {"offer", "acknowledge"} or old.get("pending_events")) and any(
                old.get(k) != new.get(k) for k in
                (*_DATES, "fingerprint", "requires", "members", "state", "starts",
                 "inherited_holds", "hold")):
            yield "active handoff requires source review"


def _prepare(root, fd, paths, at, zone, change, event, observed_at):
    from .dated_work import evaluate, event_record

    old = read_sources(root, paths)
    replay = False
    if event is not None:
        row = event_record(old, at=at, zone=zone, **event)
        replay = row is None
        reasons = ["event already recorded"] if replay else []
        updates = {}
        if not replay:
            at = row["recorded_at"]
            path = old["nodes"][event["item"]]["companion"]
            updates[path] = _append(old["files"][path], "event", row)
    else:
        updates, reasons = _changes(old, change)
    new = read_sources(root, paths, overrides=updates) if updates else old
    if new["files"] != {**old["files"], **updates} or new["refs"] != old["refs"]:
        raise ValueError("selected sources changed during preview")
    if event is None:
        _verify_plan(old, new)
    before = _index(evaluate(old, at=at, zone=zone, observed_at=observed_at))
    after = _index(evaluate(new, at=at, zone=zone, observed_at=observed_at)) if new is not old else before
    impact = _impact(old, new, before, after)
    patch = _patch(old["files"], updates)
    # The addressed holder may respond to their own offer. An upstream
    # receipt cannot silently withdraw another holder's active assignment.
    reasons.extend(_guards(impact, event_ref=event["item"] if event else None))
    if event is None and not patch:
        reasons.append("no change")
    complete = _complete(fd, old)
    if not complete:
        reasons.append("applying requires all local companions to check custody and event IDs")
    for selection in impact["coverage"].values():
        selection["complete"] = complete
    # Hash the actual operation and both projections. Pure scheduling edits can
    # tolerate clock drift only while *all* readback states stay the same.
    token = dict(schema="otto.dated-edit.v1", root=str(root), zone=zone,
                 selection=sorted(paths or ()), complete=complete,
                 operation=row if event is not None else change,
                 old=old["revision"], new=new["revision"], before=before, after=after)
    digest = sha256(json.dumps(token, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    result = dict(preview_id=digest, can_apply=not reasons, applied=False, replay=replay,
                  reasons=sorted(set(reasons)), private=True, dispatch=False, patch=patch,
                  observed_at=observed_at or at, zone=zone,
                  revision=old["revision"], before_revision=old["revision"],
                  after_revision=new["revision"], **impact,
                  conflicts=dict(before=_conflicts(old, zone), after=_conflicts(new, zone)))
    if observed_at is not None:
        result["at"] = at
    return result, old, updates


@contextmanager
def _lock(fd, name):
    """The directory is an exclusive, cooperative lock. Never steal an existing one."""
    try:
        os.mkdir(name, mode=0o700, dir_fd=fd)
    except FileExistsError as exc:
        raise ValueError(f"dated work is locked ({name}), inspect before retrying") from exc
    try:
        yield
    finally:
        os.rmdir(name, dir_fd=fd)


def _publish(root, root_fd, paths, old, relative, text):
    """Stage next to the file, recheck all inputs, publish by pinned descriptor.

    Use the same target lock name as otto.effects, plus the workspace lock.
    An editor outside the lock protocol must not race the final check/rename.
    """
    path = _path(relative)
    if path.name != "commitments.toml":
        raise ValueError("only a single companion may be published")
    with (_directory(path.parent, relative_to=root_fd) as folder,
          _lock(folder, f".{path.name}.otto-effect-lock")):
        previous = os.stat(path.name, dir_fd=folder, follow_symlinks=False)
        if not stat.S_ISREG(previous.st_mode) or previous.st_nlink != 1:
            raise ValueError("expected an unaliased regular companion")
        temp = ".otto-edit-" + secrets.token_hex(16)
        fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=folder)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(text.encode("utf-8"))
                stream.flush()
                os.fchmod(fd, stat.S_IMODE(previous.st_mode))
                os.fsync(fd)
            current = read_sources(root, paths)
            if current["revision"] != old["revision"] or not _complete(root_fd, current):
                raise ValueError("stale preview, source changed before publication")
            with _directory(root) as check, _directory(path.parent, relative_to=check) as parent:
                if (not os.path.samestat(os.fstat(check), os.fstat(root_fd)) or
                        not os.path.samestat(os.fstat(parent), os.fstat(folder)) or
                        _read(folder, temp) != text or
                        _read(check, path) != old["files"][relative] or
                        os.stat(path.name, dir_fd=folder, follow_symlinks=False).st_ctime_ns
                        != previous.st_ctime_ns):
                    raise ValueError("source changed during application")
            os.replace(temp, path.name, src_dir_fd=folder, dst_dir_fd=folder)
        finally:
            try:
                os.unlink(temp, dir_fd=folder)
            except FileNotFoundError:
                pass


def _run(root, paths, at, zone, apply, *, change=None, event=None, observed_at=None):
    if apply is not None and (not isinstance(apply, str) or not re.fullmatch("[0-9a-f]{64}", apply)):
        raise ValueError("apply requires the retained preview_id")
    if not isinstance(root, (str, os.PathLike)) or not root:
        raise ValueError("a workspace root is required")
    root = Path(root).absolute()
    try:
        with _directory(root) as fd, (_lock(fd, _LOCK) if apply is not None else nullcontext()):
            result, old, updates = _prepare(root, fd, paths, at, zone, change, event, observed_at)
            if apply is None or result["replay"]:
                return result
            if result["preview_id"] != apply:
                raise ValueError("stale or different preview, inspect the current sources")
            if not result["can_apply"] or len(updates) != 1:
                raise ValueError("proposal only: " + ", ".join(result["reasons"]))
            relative, text = next(iter(updates.items()))
            _publish(root, fd, paths, old, relative, text)
            return dict(result, applied=True, revision=result["after_revision"])
    except (OSError, OverflowError, RecursionError) as exc:
        raise ValueError(f"dated work edit failed: {exc}") from exc
