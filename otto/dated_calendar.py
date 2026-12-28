"""Read-only, private comparison of dated records and calendar observations.

A calendar item belongs to a typed record, never to the task with a similar
name. A trusted caller supplies the Git revision for both local reads. The
dated-work digest describes a selection of bytes, not a Git commit.
"""
from __future__ import annotations

from collections import defaultdict
import re
from zoneinfo import ZoneInfo

from . import dated_source
from .core.calendar_text import STATUSES, day, period_bounds
from .core.task_text import NAME
from .ids import RecordRef

SCHEMA = "otto.dated-calendar.v1"
_SCOPE = {"kinds", "stale_days"}
_FEED = {"schema", "workspace", "as_of", "revision", "read_parameters", "items", "undated_records"}
_DATES = ("start", "due", "review", "progress", "completed")
_DISPLAY = ("id", "kind", "source", "start", "due", "review", "period")
_MILESTONE = {"id", "outcome", "kind", "state", "status", "holder", "next_actor", "action",
              "evidence", "source", "goals", "prerequisites", "alerts", "coverage", *_DATES}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _scope(value):
    _require(isinstance(value, dict) and value.keys() == _SCOPE,
             "expected kinds and stale_days")
    kinds, stale = value["kinds"], value["stale_days"]
    _require(isinstance(kinds, list) and kinds and
             all(isinstance(k, str) and NAME.fullmatch(k) for k in kinds)
             and len(kinds) == len(set(kinds)), "expected unique record kinds")
    _require(type(stale) is int and stale > 0, "expected positive stale_days")
    return dict(kinds=sorted(kinds), stale_days=stale)


def _selection(view, revision):
    """Require the unfiltered local snapshot, never a parent projection."""
    _require(isinstance(view, dict) and view.get("schema") == "otto.dated-work.v1"
             and view.get("private") is True and view.get("dispatch") is False,
             "expected a private dated-work snapshot")
    workspace, digest = view.get("workspace"), view.get("revision")
    _require(isinstance(workspace, str) and NAME.fullmatch(workspace), "invalid workspace")
    _require(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest),
             "expected a dated-work input digest")
    _require(isinstance(revision, str) and re.fullmatch("(?:[0-9a-f]{40}|[0-9a-f]{64})", revision)
             and revision != digest and revision.strip("0"), "supply a verified full Git revision")
    try:
        display = ZoneInfo(view["zone"])
        as_of = dated_source.instant(view["at"]).astimezone(display).date().isoformat()
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("invalid view clock") from exc
    _require(as_of == view.get("day"), "view day disagrees with observation")
    sources = view.get("coverage")
    _require(isinstance(sources, dict) and sources and isinstance(view.get("items"), list),
             "expected sources and dated items")
    owners = set()
    for path, record in sources.items():
        _require(dated_source._path(path).name == "commitments.toml" and
                 dated_source._record(record) not in owners, "ambiguous source identity")
        owners.add(record)
    seen, covered = set(), set()
    for row in view["items"]:
        _require(isinstance(row, dict) and isinstance(row.get("companion"), str),
                 "invalid dated item")
        owner = sources.get(row["companion"])
        _require(owner and owner == row.get("record"), "item outside declared coverage")
        if row.get("kind") == "record":
            _require(row.get("id") == owner, "inconsistent dated identity")
            ref = f"{workspace}::{owner}"
        else:
            key = dated_source._id(row.get("id"))
            ref = f"{workspace}::{owner}::{key}"
        _require(ref == row.get("ref") and ref not in seen, "inconsistent dated identity")
        seen.add(ref)
        covered.add(owner)
    _require(covered == owners, "use the full dated snapshot before filtering")
    return sorted(owners)


def _owner(value, kinds):
    _require(isinstance(value, str) and value.isprintable(), "invalid calendar owner")
    owner = RecordRef.parse(value)
    _require(owner.kind in kinds, "calendar row outside declared scope")
    return str(owner)


def _milestone(row, kinds, as_of):
    """Validate the producer's owner prefix and return timing fields only."""
    _require(isinstance(row, dict) and _MILESTONE <= row.keys() <= _MILESTONE | {"period"},
             "incomplete calendar row")
    _require(row["status"] in STATUSES, "invalid calendar status")
    for field in ("outcome", "state", "holder", "next_actor", "action", "evidence", "coverage"):
        _require(isinstance(row[field], str), "invalid calendar field")
    for field in ("goals", "prerequisites", "alerts"):
        _require(isinstance(row[field], list) and all(isinstance(s, str) for s in row[field]),
                 "invalid calendar list")
    for field in ("id", "kind", "source"):
        dated_source._text(row.get(field), field)
    # MilestoneIdentity.__str__ is "<typed owner> <table>:<key>".
    # A key may itself contain colons. The kind field is a *milestone* type.
    owner, _, suffix = row["id"].partition(" ")
    table, _, key = suffix.partition(":")
    _require(table and table == table.strip() and key and key == key.strip(),
             "invalid milestone identity")
    owner = _owner(owner, kinds)
    path, _, line = row["source"].rpartition("#L")
    _require(re.fullmatch("[1-9][0-9]*", line), "missing calendar location")
    dated_source._path(path)
    for field in _DATES:
        if row[field] is not None:
            day(row[field])
            if field in ("progress", "completed"):
                _require(row[field] <= as_of, "future calendar evidence")
    if row["start"] and row["due"]:
        _require(row["start"] <= row["due"], "invalid calendar range")
    if row["kind"] == "window":
        _require(bool(row["start"]) == bool(row["due"]), "incomplete calendar window")
    if row["completed"]:
        _require(row["status"] == "done" and row["evidence"].strip(), "unsupported completion")
    if "period" in row:
        _require(isinstance(row["period"], str), "invalid calendar period")
        period_bounds(row["period"])
    return owner, {k: row[k] for k in _DISPLAY if k in row}


def _observe(view, feed, revision, scope):
    """A failed or ambiguous feed cannot establish even a negative observation."""
    if not isinstance(feed, dict) or feed.get("schema") != "otto.time.v1":
        return {}, set(), "missing or incompatible calendar"
    if feed.get("workspace") != view["workspace"]:
        return {}, set(), "workspace mismatch"
    if feed.get("revision") != revision:
        return {}, set(), "revision mismatch"
    if feed.get("as_of") != view["day"]:
        return {}, set(), "as-of day mismatch"
    try:
        if _scope(feed.get("read_parameters")) != scope:
            return {}, set(), "read scope mismatch"
    except ValueError:
        return {}, set(), "missing or invalid read scope"
    try:
        _require(feed.keys() == _FEED and isinstance(feed["items"], list)
                 and isinstance(feed["undated_records"], list), "incomplete calendar")
        rows, seen, empty = defaultdict(list), set(), set()
        for row in feed["items"]:
            owner, projected = _milestone(row, scope["kinds"], feed["as_of"])
            _require(projected["id"] not in seen, "duplicate calendar item")
            seen.add(projected["id"])
            rows[owner].append(projected)
        for record in feed["undated_records"]:
            owner = _owner(record, scope["kinds"])
            _require(owner not in rows and owner not in empty, "ambiguous calendar inventory")
            empty.add(owner)
        return rows, empty, None
    except ValueError:
        # Never pass text, paths or identities from an incompatible feed to the caller.
        return {}, set(), "incomplete or ambiguous calendar"


def compare_calendar(view, feed, *, revision, scope):
    """Compare by exact record in the selected workspace on one civil day.

    Invalid caller expectations are errors. An absent, legacy or mismatched
    observation produces unknown coverage, without erasing any local work.
    """
    owners = _selection(view, revision)
    expected = _scope(scope)
    rows, empty, issue = _observe(view, feed, revision, expected)
    coverage, matches, unmatched = {}, [], []
    for owner in owners:
        if owner in rows:
            coverage[owner] = "matched"
            milestones = sorted(rows[owner], key=lambda row: row["id"])
            matches.append(dict(record=owner, milestones=milestones))
        elif owner in empty:
            coverage[owner] = "no_milestones"
        else:
            coverage[owner] = "unknown"
            outside = RecordRef.parse(owner).kind not in expected["kinds"]
            reason = "kind outside read scope" if outside else "record absent from inventory"
            unmatched.append(dict(record=owner, reason=issue or reason))
    return dict(schema=SCHEMA, private=True, dispatch=False, workspace=view["workspace"],
                as_of=view["day"], zone=view["zone"], revision=revision, input_revision=view["revision"],
                scope=expected, partial=bool(unmatched), coverage=coverage,
                matches=matches, unmatched=unmatched)


def render_calendar(report):
    """Render only the private calendar comparison, never a list of obligations."""
    scope = report["scope"]
    lines = [f"Private calendar comparison · {report['workspace']} · {report['as_of']} · {report['zone']}",
             f"Git {report['revision']} · dated inputs {report['input_revision']}",
             f"Expected kinds {', '.join(scope['kinds'])} · stale threshold {scope['stale_days']} days",
             "Calendar observations only. Task dates and decisions are unchanged."]
    if report["partial"]:
        lines.append("Partial coverage. Unknown records may still have milestones.")
    for group in report["matches"]:
        for row in group["milestones"]:
            dates = [f"{k} {row[k]}" for k in ("period", "start", "due", "review") if row.get(k)]
            lines.append(" · ".join([row["id"], row["kind"], *(dates or ["undated"]), row["source"]]))
    for record, state in report["coverage"].items():
        if state == "no_milestones":
            lines.append(f"{record} · no timed outcomes supplied")
    for row in report["unmatched"]:
        lines.append(f"{row['record']} · unknown · {row['reason']}")
    return "\n".join(lines)
