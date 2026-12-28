"""Read selected dated-work sources as data, without loading workspace code.

The bundle is private. It contains exact file contents for edit comparison and
the dependency graph, but no judgement about permissions or dispatch.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from datetime import date, datetime, timezone
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tomllib
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .core.task_text import (
    NAME, TASK_ID, _TASK_HEADERS, _cells, _has_evidence_link, _tables, live_lines, read_task_rows,
)
from .ids import LocatedError, RecordRef, SourceLocation
from .markdown import markdown_heading_anchors
from .task_events import (STATUS_COLUMN, TaskEventError, TaskEventStore,
                          overlay_task_rows, project_task_states)

SCHEMA = "otto.commitments.v1"
TIMES = ("plan_day", "not_before", "target", "deadline", "check_at")
LOWEST_PRIORITY = 5
_HEADER = {"schema", "workspace", "record", "source"}
_TIMING = {"intent", "follow_up", *TIMES}
_COMMON = {"id", "kind", "needs", "hold", "priority", *_TIMING}
_ACTION = _COMMON | {"assignee", "next_actor", "action", "subject", "holder", "generation"}
_FIELDS = {"task": _ACTION, "request": _ACTION | {"section", "summary", "requested_by"},
           "block": _COMMON | {"summary", "members"}}
_EVENT = {"id", "item", "kind", "actor", "subject", "at", "evidence", "holder",
          "generation", "recorded_at"}
_EVENTS = {"accept", "decline", "reopen", "offer", "acknowledge", "refuse", "complete"}
_SKIP = {"__pycache__", "node_modules", "vendor", "venv", "site-packages", "target",
         "dist", "build"}
_NEGATIVE = re.compile(
    r"\b(?:hold|held|rejected|refused|superseded|cancelled|canceled|declined|blocked|deferred|"
    r"incomplete|withdrawn|reopened|invalidated|denied|revoked|rescinded|reverted|"
    r"fail(?:ed|ing|ure)?|not(?: yet)? (?:approved|accepted|completed?|done|passed))\b",
    re.IGNORECASE)
_PENDING = re.compile(r"\b(?:pending|awaiting|unfinished|unverified|unapproved|tbd|wip|in progress)\b",
                      re.IGNORECASE)
#: A task table's columns; a current pack omits ``Progress`` (task event ref).
_TASK_COLUMNS = {"Route", "Depends on", "Scope", "Focused proof", STATUS_COLUMN}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _text(value, label):
    _require(isinstance(value, str) and value and value.strip() == value and value.isprintable(),
             f"expected nonempty text for {label}")
    return value


def instant(value):
    """Parse an ISO instant. Never allow an implicit or unknown UTC offset."""
    _text(value, "instant")
    _require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
                          r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-][0-9]{2}:[0-9]{2})",
                          value), "expected ISO instant with offset")
    if not value.endswith("Z"):
        _require(int(value[-2:]) < 60 and int(value[-5:-3]) < 24 and not value.endswith("-00:00"),
                 "invalid or unknown UTC offset")
    parsed = datetime.fromisoformat(value)
    try:
        parsed.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("instant outside supported UTC range") from exc
    return parsed


def parse_date(value):
    """Parse a quoted civil date or offset-aware ISO instant."""
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", _text(value, "date")):
        return date.fromisoformat(value)
    return instant(value)


def actor(value):
    """Return a typed actor, with no inference about the actor's authority."""
    _require(re.fullmatch(r"(?:person|agent|role):[a-z0-9]+(?:[./-][a-z0-9]+)*",
                          _text(value, "actor")), "invalid actor")
    return value


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")).hexdigest()


def _record(value):
    ref = RecordRef.parse(_text(value, "record"))
    _require(re.fullmatch(r"[A-Za-z0-9]+(?:[._/-][A-Za-z0-9]+)*", ref.id),
             "invalid record identity")
    return str(ref)


def _id(value):
    _require(TASK_ID.fullmatch(_text(value, "ID")), "invalid ID")
    return value


def _qualified(workspace, record, key):
    parts = _text(key, "item reference").split("::")
    if len(parts) == 3:
        workspace, record, key = parts
        _require(NAME.fullmatch(workspace), "invalid reference workspace")
        _record(record)
    return f"{workspace}::{record}::{_id(key)}"


def _refs(item, field, workspace, record):
    raw = item.get(field, [])
    _require(isinstance(raw, list), f"{field} must be a list")
    refs = [_qualified(workspace, record, value) for value in raw]
    _require(len(refs) == len(set(refs)), f"duplicate {field}")
    return sorted(refs)


def _path(value):
    path = PurePosixPath(_text(value, "workspace-relative path"))
    _require(path.parts and not path.is_absolute() and str(path) == value
             and "\\" not in value and ":" not in value and not value.startswith("~")
             and all(not part.startswith(".") and part.strip() == part for part in path.parts),
             "invalid workspace-relative path")
    return path


def _workspace_marker(fd):
    """Any entry with this name is a boundary, even a dangling link or bad TOML."""
    try:
        os.stat("otto.toml", dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


@contextmanager
def _directory(root, *, relative_to=None, workspace=True):
    # Open each component relative to the already pinned parent. A symlink
    # swapped in between discovery and the read can never redirect this walk.
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise ValueError("this platform cannot open dated sources without following links")
    path = Path(root)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    if relative_to is None:
        fd = os.open(path.anchor or ".", flags)
    else:
        _require(not path.anchor and ".." not in path.parts, "directory escapes workspace")
        fd = os.dup(relative_to)
    try:
        for part in path.parts[1:] if path.anchor else path.parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            if relative_to is not None and workspace:
                _require(not _workspace_marker(fd), "source crosses a nested workspace")
        yield fd
    finally:
        os.close(fd)


def _discover(root_fd):
    def fail(error):
        raise error

    for folder, dirs, names, fd in os.fwalk(".", dir_fd=root_fd, follow_symlinks=False,
                                            onerror=fail):
        if folder != "." and _workspace_marker(fd):
            dirs.clear()
            continue
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in _SKIP)
        if "commitments.toml" in names:
            yield str(PurePosixPath(folder) / "commitments.toml")


def _read(root_fd, path, *, workspace=False):
    """Read by descriptor. Registry/control files have no workspace-relative root."""
    path = PurePosixPath(path)
    _require(path.name and path.name != "..", "expected file name")
    with _directory(path.parent, relative_to=root_fd, workspace=workspace) as folder:
        old = os.stat(path.name, dir_fd=folder, follow_symlinks=False)
        _require(stat.S_ISREG(old.st_mode) and old.st_nlink == 1,
                 f"{path}: expected a single regular file, not a symlink")
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            _require(os.path.samestat(old, info) and info.st_nlink == 1,
                     f"{path}: file replaced during read")
            # A marker or directory substitution may have appeared while opening
            # the leaf. Re-walk from the pinned root before reading any bytes.
            if workspace and path.parent.parts:
                with _directory(path.parent, relative_to=root_fd) as current:
                    _require(os.path.samestat(os.fstat(folder), os.fstat(current)),
                             "source directory changed during read")
            raw = stream.read()
            _require(info.st_ctime_ns == os.fstat(fd).st_ctime_ns and len(raw) == info.st_size,
                     f"{path}: file changed during read")
            return raw.decode("utf-8")


def _visible(body):
    """Keep row and heading locations but mask examples and HTML comments."""
    lines = live_lines(body)
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            lines[:end + 1] = [""] * (end + 1)
    return re.sub(r"<!--.*?(?:-->|\Z)", lambda m: "\n" * m[0].count("\n"),
                  "\n".join(lines), flags=re.S)


def _section(body, visible, section):
    lines = visible.split("\n")
    hits = [n for n, line in enumerate(lines) if line.rstrip() == "## " + section]
    _require(len(hits) == 1, "section missing or ambiguous")
    start = hits[0]
    end = next((n for n in range(start + 1, len(lines))
                if re.match(r"^ {0,3}#{1,2}(?:[ \t]|$)", lines[n])), len(lines))
    return start + 1, _digest("\n".join(body.splitlines()[start:end]).rstrip("\n"))


def _task(row, workspace, record, node, task_ids, state=None):
    _require(row.outcome, f"line {row.line}: empty task outcome")
    progress = row.progress
    checked = progress.startswith("[x]")
    # A proof URL may contain a status word. Read the label and surrounding
    # evidence text, never the path, when deciding whether the proof is usable.
    label = re.sub(r"\]\([^)]*\)", "]", progress)
    negative = bool(_NEGATIVE.search(label))
    ambiguous = (not re.match(r"^\[[ x]\](?:\s|$)", progress)
                 or (checked and (negative or _PENDING.search(label)
                                  or not _has_evidence_link(progress))))
    needs = set(node["needs"])
    if row.depends_on not in ("", "-", "—"):
        for entry in row.depends_on.split(","):
            key = entry.strip()
            if TASK_ID.fullmatch(key):
                _require(key in task_ids, f"line {row.line}: unknown task prerequisite {key}")
                needs.add(_qualified(workspace, record, key))
            else:
                ambiguous = True  # A legacy prose wait must not become a free edge.
    node.update(line=row.line, summary=row.outcome, progress=progress, checked=checked,
                ambiguous=bool(ambiguous), source_held=negative, route=row.route,
                scope=row.scope, proof=row.proof, needs=sorted(needs),
                source_subject=_digest([row.task_id, row.outcome, row.route, row.scope,
                                        row.proof, row.depends_on]))
    # A typed hold from the event ref is authoritative: the card stays held even
    # when its status prose names no reason at all.
    if state is not None:
        node["event_held"] = state.held
        node["event_hold_reason"] = state.hold_reason


def _binding(item):
    _require(("holder" in item) == ("generation" in item),
             "holder and generation must be supplied together")
    if "holder" in item:
        actor(item["holder"])
        n = item["generation"]
        _require(type(n) is int and n > 0, "generation must be a positive integer")


def _task_inventory(visible, source):
    # The legacy report reader considers any Progress column a potential task
    # table. A document can also have Timed outcomes with its own Progress.
    # Select exact task headers without changing that shared reader's defaults.
    headers, consumed, selected = {}, set(), set()
    for header, line, rows in _tables(visible):
        headers[line] = header[0] in _TASK_HEADERS or _TASK_COLUMNS.issubset(header)
        if headers[line]:
            columns = set(header[1:])
            _require(header[0] in _TASK_HEADERS and len(columns) == len(header) - 1
                     and columns in (_TASK_COLUMNS, _TASK_COLUMNS - {STATUS_COLUMN}),
                     f"{source}:{line}: incomplete or ambiguous task header")
            selected.add(header)
        consumed.add(line + 1)  # separator
        consumed.update(n for n, _ in rows)

    # The shared reader checks header-to-row blank lines with _table_break.
    tasks = {}
    for header in sorted(selected):
        for row in read_task_rows(visible, header, path=source):
            _require(row.well_formed and row.task_id and row.task_id not in tasks,
                     f"{source}:{row.line}: malformed or duplicate task row")
            tasks[row.task_id] = row
    # Also refuse orphan rows before a task table or beyond a break in its
    # body. An unrelated table owns its continuations up to the next heading.
    if selected:
        in_tasks = None
        for line, value in enumerate(live_lines(visible), 1):
            if line in headers:
                in_tasks = headers[line]
            elif markdown_heading_anchors(value):
                in_tasks = None
            elif (line not in consumed and in_tasks is not False
                  and (value.lstrip().startswith("|")
                       or len(_cells(value) or ()) in {len(header) for header in selected})):
                raise LocatedError(SourceLocation(source, line), f"orphan table row in {source}")
    return tasks


def _check_priority(entry, location):
    if "priority" in entry:
        value = entry["priority"]
        _require(type(value) is int and 1 <= value <= LOWEST_PRIORITY,
                 f"{location}: priority must be an integer from 1 to {LOWEST_PRIORITY}")


def _entries(data):
    # Only the owning record can supply this identity. It is never a work ID
    # that another item, block or event can name.
    if "timing" in data:
        timing = data["timing"]
        _require(isinstance(timing, dict) and timing.keys() <= _TIMING,
                 "expected a timing table with only dates, intent and follow_up")
        yield dict(timing, kind="record", id=data["record"], summary=data["record"])
    if "item" not in data:
        return
    _require(isinstance(data["item"], list) and data["item"], "empty or invalid item list")
    for item in data["item"]:
        _require(isinstance(item, dict), "expected item table")
        kind = _text(item.get("kind"), "kind")
        _require(kind in _FIELDS and item.keys() <= _FIELDS[kind],
                 f"unknown kind or fields for {kind}")
        yield item


def _items(data, companion, body, states):
    workspace, record, source = data["workspace"], data["record"], data["source"]
    _check_priority(data, record)
    if "initiative" in data:
        _require(NAME.fullmatch(_text(data["initiative"], "initiative")), "invalid initiative")
    visible = _visible(body)
    tasks = _task_inventory(visible, source)
    if states:
        plan = PurePosixPath(source).parent.name
        tasks = {row.task_id: row
                 for row in overlay_task_rows(tuple(tasks.values()), states, plan)}
    task_ids = set(tasks)
    for item in _entries(data):
        kind = item["kind"]
        if kind == "record":
            ref = f"{workspace}::{record}"
        else:
            key = _id(item.get("id"))
            ref = _qualified(workspace, record, key)
            _check_priority(item, ref)
        intent = item.get("intent", "proposed")
        _require(intent in ("proposed", "confirmed"), f"{ref}: invalid intent")
        for field in ("assignee", "next_actor", "follow_up"):
            if field in item:
                actor(item[field])
        if "requested_by" in item:
            actor(item["requested_by"])
            _require({"assignee", "deadline", "subject"} <= item.keys(),
                     f"{ref}: a reply request needs an assignee, deadline and source subject")
        _binding(item)
        if intent == "confirmed":
            _require("follow_up" in item and (kind in ("block", "record") or "assignee" in item),
                     f"{ref}: confirmed item needs accountable roles")
        _require(item.get("action", "work") in ("work", "input", "review", "approval"),
                 f"{ref}: invalid action")
        for field in ("hold", "subject"):
            if field in item:
                _text(item[field], field)
        for field in TIMES:
            if field in item:
                when = parse_date(item[field])
                if field == "plan_day":
                    _require(type(when) is date, "plan_day must be a civil date")
        node = dict(item, ref=ref, record=record, source=source, companion=companion,
                    line=None, intent=intent, progress="", checked=False, ambiguous=False,
                    source_held=False, scope="", proof="", route="",
                    needs=_refs(item, "needs", workspace, record),
                    members=_refs(item, "members", workspace, record),
                    starts=[item["not_before"]] if "not_before" in item else [],
                    inherited_holds=[])
        if "initiative" in data:
            node["initiative"] = data["initiative"]
        # Only the owning record supplies a default. Blocks can overlap.
        if "priority" in item:
            node["priority_source"] = "item"
        elif "priority" in data:
            node.update(priority=data["priority"], priority_source="record")
        if kind == "task":
            _require(key in tasks, f"{ref}: missing or duplicate task row")
            _task(tasks.pop(key), workspace, record, node, task_ids,
                  states.get(key) if states else None)
        else:
            title = _text(item.get("summary"), "summary")
            if kind == "request":
                node["line"], node["source_subject"] = _section(
                    body, visible, _text(item.get("section"), "section"))
            else:
                if kind == "block":
                    _require(node["members"], f"{ref}: expected nonempty members")
                node["source_subject"] = _digest(title)
        yield ref, node
    _require(not tasks, f"{source}: incomplete task inventory")


def _events(data, nodes):
    events = data.get("event", [])
    _require(isinstance(events, list), "expected event list")
    for event in events:
        _require(isinstance(event, dict) and _EVENT <= event.keys() <= _EVENT | {"offer"},
                 "missing or unknown event fields")
        _id(event["id"])
        ref = _qualified(data["workspace"], data["record"], _id(event["item"]))
        _require(ref in nodes and nodes[ref]["kind"] in ("task", "request"), "unknown event item")
        kind = _text(event["kind"], "event kind")
        _require(kind in _EVENTS, "invalid event kind")
        _require(("offer" in event) == (kind in ("acknowledge", "refuse")),
                 "offer reference required only for acknowledgement or refusal")
        if "offer" in event:
            _id(event["offer"])
        actor(event["actor"])
        _binding(event)
        _text(event["evidence"], "evidence")
        _require(re.fullmatch("[0-9a-f]{64}", _text(event["subject"], "event subject")),
                 "invalid event subject")
        _require(instant(event["at"]) <= instant(event["recorded_at"]),
                 "event recorded before occurrence")
        yield dict(event, ref=ref)


def _order(graph):
    try:
        # Sort both the keys and each edge list for reproducible graph output.
        return list(TopologicalSorter({k: sorted(graph[k]) for k in sorted(graph)}).static_order())
    except CycleError as exc:
        raise ValueError(f"dependency cycle: {exc.args[1]}") from exc


def _validate_bounds(node, zone):
    if "deadline" not in node:
        return
    deadline = parse_date(node["deadline"])
    for value in node["starts"]:
        start = parse_date(value)
        if type(start) is type(deadline):
            # Fixed-offset datetimes compare by instant, including a repeated hour.
            valid = start <= deadline
        elif zone is None:
            continue  # Unresolved civil zone is held by the evaluator.
        elif isinstance(start, datetime):
            valid = start.astimezone(zone).date() <= deadline
        else:
            valid = start <= deadline.astimezone(zone).date()
        _require(valid, f"{node['ref']}: earliest start after deadline")


def _expand(nodes, workspace, zone):
    graph = {}
    entries = {}
    for key, node in nodes.items():
        entries[key] = set(node["needs"])
        members = set(node["members"])
        _require(not (entries[key] & members), f"{key}: member is also a prerequisite")
        # A member must retain its gates even when its companion is selected
        # alone. Cross-record dependencies remain available through needs.
        _require(all(m in nodes and nodes[m]["companion"] == node["companion"] for m in members),
                 f"{key}: block members must be local to the same companion")
        graph[key] = entries[key] | members
        for ref in graph[key]:
            if ref.startswith(workspace + "::"):
                _require(ref in nodes, f"{key}: unknown local prerequisite {ref}")
    # Visit outer blocks before inner blocks. Entry conditions constrain every
    # member, but membership is a join and never orders siblings.
    for key in reversed(_order(graph)):
        if key not in nodes:
            continue
        node = nodes[key]
        for member in node["members"]:
            target = nodes[member]
            graph[member].update(entries[key])
            entries[member].update(entries[key])
            target["starts"] = sorted(set(target["starts"] + node["starts"]))
            holds = target["inherited_holds"] + node["inherited_holds"]
            if "hold" in node:
                holds.append(node["hold"])
            target["inherited_holds"] = sorted(set(holds))
    order = [key for key in _order(graph) if key in nodes]
    for key in order:
        node = nodes[key]
        node["source_zone"] = zone.key if zone else None
        node["requires"] = sorted(graph[key])
        _validate_bounds(node, zone)
    return order


#: A plan whose authoritative event ref is missing binds here, so the exact
#: absence, and any later creation, move or deletion, still changes the digest.
_ABSENT = "absent"


def _event_refs(scopes):
    """The exact ``refs/otto/tasks/<plan>`` OIDs for every source in scope.

    ``scopes`` maps each selected companion's Markdown source to ``(plan,
    directory)``. The OIDs join the file inputs in the observation revision, so
    an event-only hold or tick between preview and apply is caught as stale.

    This reads the **local** ref only: a snapshot observes the events this
    checkout already holds, and remote freshness is a separate step, ``otto
    task-events sync --plan <plan>``, run before the read. One call captures the
    OIDs; :func:`_bundle` folds exactly those commits and calls back here once
    more to refuse a read whose ref moved while it ran.
    """
    refs = {}
    for source, (plan, directory) in scopes.items():
        try:
            refs[source] = TaskEventStore(directory, plan).head() or _ABSENT
        except (OSError, TaskEventError):
            refs[source] = _ABSENT
    return refs


def _event_states(directory, plan, oid):
    """Fold one captured ref ``oid`` into card states (``_ABSENT``: no ref).

    Reading the events at the captured commit, never through the mutable ref
    again, keeps a plan's nodes and the observation revision on the same OID.
    """
    if oid == _ABSENT:
        return None
    return project_task_states(TaskEventStore(directory, plan).read(oid))


def _bundle(root, fd, paths, overrides):
    files, nodes, events = {}, {}, []
    records, seen = set(), set()
    parsed = []
    zone = None

    def capture(path):
        _require(str(path) not in files, f"duplicate input {path}")
        original = _read(fd, path, workspace=True)
        text = overrides.pop(str(path), original)
        _require(isinstance(text, str), f"{path}: expected text override")
        files[str(path)] = text
        return text

    config = tomllib.loads(capture(PurePosixPath("otto.toml")))
    meta = config.get("workspace")
    _require(isinstance(meta, dict), "missing workspace identity")
    workspace = _text(meta.get("name"), "workspace name")
    _require(NAME.fullmatch(workspace), "invalid workspace name")
    selection = [_path(p) for p in (paths or _discover(fd))]
    _require(selection, "no dated work sources selected")
    for path in sorted(selection):
        _require(path.name == "commitments.toml", "expected a commitments.toml path")
        try:
            data = tomllib.loads(capture(path))
            _require(_HEADER <= data.keys() <= _HEADER | {
                         "event", "zone", "item", "timing", "priority", "initiative"}
                     and ("item" in data or "timing" in data)
                     and data["schema"] == SCHEMA, "invalid header or schema")
            _require(data["workspace"] == workspace, "workspace mismatch")
            record = _record(data["record"])
            _require(record not in records, "duplicate record")
            records.add(record)
            if "zone" in data:
                name = _text(data["zone"], "source zone")
                _require(zone is None or zone.key == name, "conflicting source zones")
                zone = ZoneInfo(name)
            source = _path(data["source"])
            _require(source.parent == path.parent and source.suffix == ".md",
                     "expected Markdown source in the companion folder")
            if (len(source.parts) == 3 and source.parts[0] == "projects"
                    and record.startswith(("project:", "piece:"))):
                _require(record.partition(":")[2] == source.parts[1],
                         "record and project folder disagree")
            parsed.append((path, data, source, capture(source)))
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    _require(not overrides, "override outside selected inputs")
    scopes = {str(source): (source.parent.name, root / source.parent)
              for _, _, source, _ in parsed}
    # Capture each plan's ref OID once, then fold exactly that captured commit.
    # The revision binds the same OIDs, and the recheck after the read refuses
    # an observation whose ref moved underneath it.
    refs = _event_refs(scopes)
    for path, data, source, body in parsed:
        plan, directory = scopes[str(source)]
        try:
            states = _event_states(directory, plan, refs[str(source)])
            for ref, node in _items(data, str(path), body, states):
                _require(ref not in nodes, f"duplicate item {ref}")
                nodes[ref] = node
            for event in _events(data, nodes):
                _require(event["id"] not in seen, "duplicate event ID")
                seen.add(event["id"])
                events.append(event)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    order = _expand(nodes, workspace, zone)
    # Each source shares its companion's directory. Check all of them again
    # after processing siblings, even when the grant's content digest matches.
    for path in selection:
        with _directory(path.parent, relative_to=fd):
            pass
    _require(_event_refs(scopes) == refs,
             "a task event ref moved while the dated work was read; retry for one observation")
    return dict(workspace=workspace, revision=_digest(dict(files=files, events=refs)),
                files=files, refs=refs,
                nodes={key: nodes[key] for key in sorted(nodes)}, order=order, events=events)


def read_sources(root, paths=None, *, overrides=None):
    """Read an explicit set of companions or discover the local workspace's set.

    Overrides are in-memory replacements of selected existing sources only.
    Revision covers every selected path and its exact UTF-8 bytes, including CRLF,
    together with the authoritative ``refs/otto/tasks/<plan>`` OIDs for the plans
    in scope (``"absent"`` for a plan without a ref).

    A snapshot observes the **local** refs this checkout already holds; sync them
    first (``otto task-events sync --plan <plan>``) to see remote freshness. Each
    plan's OID is captured once and its events are folded at that exact commit, so
    the nodes and the revision always describe one observation. If a ref moves
    between capture and return, the read is refused rather than mixed.
    """
    _require(isinstance(root, (str, os.PathLike)) and root, "expected workspace root")
    _require(paths is None or isinstance(paths, Sequence) and not isinstance(paths, (str, bytes)),
             "expected a sequence of companion paths")
    _require(overrides is None or isinstance(overrides, Mapping), "expected mapping of overrides")
    replacements = dict(overrides or {})
    _require("otto.toml" not in replacements, "workspace override forbidden")
    try:
        with _directory(Path(root)) as fd:
            return _bundle(Path(root), fd, paths, replacements)
    except (OSError, OverflowError, RecursionError) as exc:
        raise ValueError(f"cannot read dated work source: {exc}") from exc
