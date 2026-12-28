"""A dated plan for one private reader or one explicitly granted audience.

Only the source reader sees private task data. A day indexes visible clock
values, not occurrences of work. Opening a future day cannot advance a receipt.
"""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import dated_source, dated_work
from .dated_portfolio import portfolio
from .plan_dates import moments, period


SCHEMA = "otto.plan.v1"
SORTS = ("date", "priority", "unblocks")
GROUPS = ("none", "day", "org", "initiative", "project", "block", "actor", "status", "priority")
VIEWS = ("all", "chairman", "lead", "ready", "waiting", "proposed", "unscheduled", "done")
_WAITING = {"waiting", "held", "unknown", "declined", "refused"}
_ACTIONS = {"task", "request"}
_PRIVATE = (
    "kind", "summary", "id", "state", "intent", "action", "actor", "holder", "follow_up",
    "source", "companion", "line", "priority", "priority_source", "initiative", "reasons",
    "blocking", "releases", "requires", "successors", "members", "checked", "source_held",
    "ambiguous", "unresolved", "source_zone", "date_flags", *dated_source.TIMES,
)


def _memberships(rows):
    """Include nested members in each enclosing block. Never multiply a row."""
    parents = defaultdict(set)
    by_ref = {r["ref"]: r for r in rows}
    for block in rows:
        if block["kind"] != "block":
            continue
        pending = [block["ref"]]
        while pending:
            ref = pending.pop()
            if block["ref"] not in parents[ref]:
                parents[ref].add(block["ref"])
                pending.extend(by_ref[ref]["members"])
    return parents


def _private_rows(view):
    parents = _memberships(view["items"])
    for row in view["items"]:
        fields = {k: row[k] for k in _PRIVATE if k in row}
        if "requested_by" in row:
            fields.update(requested_by=row["requested_by"], request_ref=row["subject"])
        yield dict(fields, key=row["ref"], workspace=view["workspace"], project=row["record"],
                   blocks=sorted(parents[row["ref"]]), starts=row["starts"])


def _read(roots, *, collection, audience, actor, paths, at, zone, observed):
    if collection is not None:
        if roots or paths or not audience:
            raise ValueError("use --collection with --audience alone, without private inputs")
        result = portfolio(collection, at=at, zone=zone, audience=audience, actor=actor)
        # Never fill a withheld label, actor, priority or prerequisite by reading the source.
        rows = [dict(r, key=r["workspace"] + "::" + r["id"]) for r in result["items"]]
        return rows, dict(private=False, audience=audience, partial=result["partial"],
                          observed_at=result["observed_at"])
    if not roots or audience is not None or (paths and len(roots) != 1):
        raise ValueError("choose private workspace roots or one audience registry")
    rows, revisions = [], {}
    for root in roots:
        view = dated_work.snapshot(Path(root), paths, at=at, zone=zone, observed_at=observed)
        name = view["workspace"]
        if name in revisions:
            raise ValueError("a private workspace can appear only once")
        revisions[name] = dict(revision=view["revision"], records=len(view["coverage"]))
        rows.extend(_private_rows(view))
    return rows, dict(private=True, partial=False, observed_at=observed, sources=revisions, actor=actor)


def _matches(row, *, orgs, initiative, project, block):
    if orgs and row["workspace"] not in orgs:
        return False
    if initiative and row.get("initiative") != initiative:
        return False
    label = row.get("project", "")
    if project and project not in (label, label.partition(":")[2], row["workspace"] + "::" + label):
        return False
    if block:
        labels = row.get("blocks", ())
        if row.get("block") != block and not any(
                block in (key, key.rsplit("::", 1)[-1]) for key in labels):
            return False
    return True


def _in_view(row, view, actor):
    if row["state"] == "done" and view != "done":
        return False
    if view == "lead":
        return (row.get("follow_up") == actor if actor else
                bool(row.get("follow_up") or (row.get("actor") or "").startswith("agent:")))
    if actor and row.get("actor") != actor:
        return False
    if view == "chairman":
        return (row.get("actor") or "").startswith("person:")
    if view == "waiting":
        return row["state"] in _WAITING or bool(row.get("blocking"))
    return view in ("all", "unscheduled") or view == row["state"]


def _category(row, selected):
    if row["state"] == "done":
        return "done"
    if any(m["unresolved"] for m in selected) and all(m["unresolved"] for m in selected):
        return "unresolved"
    if row["state"] == "proposed":
        if row.get("requested_by") and any(
                m["field"] == "deadline" and not m["unresolved"] for m in selected):
            return "requested"
        return "proposed"
    if row.get("kind") in ("record", "block") or row["state"] in ("record", "block"):
        return "milestone"
    fields = {m["field"] for m in selected if not m["unresolved"]}
    if "deadline" in fields:
        return "due" if row.get("kind") in _ACTIONS else "deadline"
    for field, name in (("check_at", "check"), ("target", "target"),
                        ("plan_day", "planned"), ("not_before", "start")):
        if field in fields:
            return name
    return "unscheduled"


def primary_moment(dates):
    """Choose one headline clock for both the ordering and the display."""
    order = ("deadline", "check_at", "target", "plan_day", "not_before")
    return min(dates, key=lambda m: (m["unresolved"], order.index(m["field"]),
                                     m["day"], m["instant"] or "~"), default={})


def _order(row, sort, day=None):
    priority = row.get("priority", 6)
    releases = -len(row.get("releases", ()))
    dates = (m for m in row["matches"] if day is None or m["day"] == day)
    first = primary_moment(dates)
    date = (first.get("day", "~"), first.get("instant") or "~")
    rank = {"date": (date, priority, releases), "priority": (priority, date, releases),
            "unblocks": (releases, priority, date)}[sort]
    return (*rank, row["key"])


def _groups(items, by, sort):
    """Group keys only. One item may appear on several days or in several blocks."""
    result = defaultdict(list)
    for row in items:
        if by == "day":
            labels = list(dict.fromkeys(m["day"] for m in row["matches"])) or ["Undated"]
        elif by == "block" and "blocks" in row:
            labels = row["blocks"] or ["Outside a block"]
        elif by in ("project", "initiative", "block"):
            value = row.get(by)
            labels = [row["workspace"] + "::" + value if value else "Ungrouped"]
        elif by == "priority":
            labels = ["P" + str(row["priority"]) if "priority" in row else "Unranked"]
        else:
            field = {"org": "workspace", "status": "state"}.get(by, by)
            labels = [row.get(field) or "Unassigned"]
        for label in labels:
            result[label].append(row)
    groups = []
    for label, members in sorted(result.items()):
        if by == "day" and label != "Undated":
            members.sort(key=lambda r: _order(r, sort, label))
        groups.append(dict(label=label, keys=[r["key"] for r in members]))
    return groups


def build(roots=(), *, when="tomorrow", day=None, week=None, zone="UTC", at=None,
          actor=None, collection=None, audience=None, paths=None, orgs=(), initiative=None,
          project=None, block=None, item=None, view="all", sort="date", group_by="none",
          due_only=False, overdue=False):
    """Build the same deduplicated plan for people and agents. No write path."""
    if sort not in SORTS or group_by not in GROUPS or view not in VIEWS:
        raise ValueError("unknown plan sort, grouping or view")
    if actor is not None:
        dated_source.actor(actor)
    for name in orgs or ():
        dated_source._text(name, "org")
    for field, value in (("initiative", initiative), ("project", project),
                         ("block", block), ("item", item)):
        if value is not None:
            dated_source._text(value, field)
    if collection is not None and (view in ("lead", "chairman") or group_by == "actor"
                                   or sort == "unblocks"):
        raise ValueError("actor roles and dependencies are private to each source")
    observed = datetime.now(timezone.utc).isoformat()
    at = observed if at is None else at
    start, end = period(when, now=dated_source.instant(at), zone=zone, day=day, week=week)
    rows, context = _read(roots, collection=collection, audience=audience, actor=actor,
                          paths=paths, at=at, zone=zone, observed=observed)
    selected = [r for r in rows if _matches(r, orgs=orgs, project=project,
                                           initiative=initiative, block=block)]
    if item is not None:
        selected = [r for r in selected if item in (r["id"], r["key"])]
        if len(selected) != 1:
            raise ValueError("select one visible item by its qualified key")
    scope = dict(orgs=orgs, initiative=initiative, project=project, block=block, item=item)
    if context["private"]:
        context["filters"] = {k: v for k, v in scope.items() if v}
        context["workspaces"] = sorted({r["workspace"] for r in selected})
    items, suggestions = [], []
    counts = Counter()
    for row in selected:
        # The grant has already constrained the collection's actor, if requested.
        if not _in_view(row, view, actor if context["private"] else None):
            continue
        dates = moments(row, zone=zone)
        row.pop("starts", None)
        if view == "unscheduled" and dates:
            continue
        counts["matched_scope"] += 1
        late = "overdue" in row["date_flags"] and row["state"] not in ("proposed", "done")
        counts["overdue"] += int(late)
        missed = ("overdue" in row["date_flags"] and row["state"] == "proposed"
                  and "requested_by" in row)
        counts["past_requests"] += int(missed)
        counts["undated"] += int(not dates)
        if not dates and context["private"] and actor and row.get("actor") == actor and (
                row.get("kind") in _ACTIONS and row["state"] in ("ready", "proposed")
                and not row["blocking"] and not row["checked"] and not row["source_held"]
                and not row["ambiguous"] and not set(row["reasons"]) - {"proposal only"}):
            suggestions.append(row)
        relevant = [m for m in dates if start is None or start <= m["day"] <= end]
        if any(m["field"] == "deadline" and m["unresolved"] for m in relevant):
            counts["unresolved_deadlines"] += 1
        if overdue and not (late or missed):
            continue
        if start is not None and not relevant:
            continue
        if due_only or overdue:
            relevant = [m for m in relevant if m["field"] == "deadline" and not m["unresolved"]]
            if not relevant:
                continue
        category = _category(row, relevant)
        if due_only and category not in ("due", "deadline"):
            continue
        row.update(dates=dates, matches=relevant, category=category)
        items.append(row)
    items.sort(key=lambda r: _order(r, sort))
    if (items or not start or start != end or due_only or overdue or view != "all"
            or counts["overdue"] or counts["past_requests"]
            or item is not None or context["partial"]):
        suggestions = []
    suggestions.sort(key=lambda r: (-len(r["releases"]), r.get("priority", 6), r["key"]))
    summary = {k: counts[k] for k in ("matched_scope", "undated", "overdue",
                                       "past_requests", "unresolved_deadlines")}
    categories = Counter(r["category"] for r in items)
    summary.update(listed=len(items), due=categories["due"], requested=categories["requested"],
                   by_category=dict(categories))
    if context["private"]:
        keys = {k for r in items for k in r["blocking"] + r["releases"]}
        context["related"] = {r["key"]: r["summary"] for r in rows if r["key"] in keys}
    return dict(schema=SCHEMA, **context, dispatch=False, at=at, zone=zone,
                overdue_only=overdue, due_only=due_only,
                start=start, end=end, sort=sort, group_by=group_by, view=view,
                summary=summary, items=items, suggestions=suggestions[:3],
                groups=_groups(items, group_by, sort) if group_by != "none" else [])
