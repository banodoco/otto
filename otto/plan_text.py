"""Compact terminal view. Use only fields present in the planning response."""

from datetime import date, datetime, timedelta
from textwrap import wrap
from zoneinfo import ZoneInfo

from .plan import _category, primary_moment


_KIND = {"due": "Due", "requested": "Reply by", "milestone": "Milestone",
         "planned": "Planned", "check": "Check in",
         "target": "Target", "start": "Earliest", "deadline": "Deadline", "proposed": "Proposed",
         "done": "Done", "unscheduled": "Undated", "unresolved": "Check zone"}
_CLOCK = {"deadline": "due", "check_at": "check", "plan_day": "plan",
          "target": "target", "not_before": "earliest start"}


def _day(value):
    return date.fromisoformat(value).strftime("%a %d %b %Y")


def _title(report):
    first, last = report["start"], report["end"]
    if not first:
        return "Overdue" if report["overdue_only"] else "All dates"
    if first != last:
        return f"{_day(first)} – {_day(last)}"
    now = datetime.fromisoformat(report["at"]).astimezone(ZoneInfo(report["zone"])).date()
    gap = date.fromisoformat(first) - now
    lead = {timedelta(days=1): "Tomorrow  ·  ", timedelta(): "Today  ·  "}
    return lead.get(gap, "") + _day(first)


def _words(token):
    return token.split(":", 1)[-1].replace("-", " ").capitalize()


def _label(row):
    return row["summary"].strip().removeprefix("— ")


def _ref_name(ref, row):
    return ref.rsplit("::", 1)[-1] if ref.rsplit("::", 1)[0] == row["key"].rsplit("::", 1)[0] else ref


def _links(row, field, report, verbose):
    if verbose:
        return ", ".join(row[field])
    names = []
    for key in row[field][:2]:
        title = report.get("related", {}).get(key)
        names.append(title if title else _ref_name(key, row))
    if len(row[field]) > 2:
        names.append(f"+{len(row[field]) - 2} more")
    return " · ".join(names)


def _time(moment):
    value = moment.get("time")
    if value and len(moment["value"]) == 10 and value.endswith(":59.999999"):
        return value[:5]
    return value


def _row(row, report, *, verbose=False, day=None):
    dates = [m for m in row["matches"] if day is None or day == m["day"]]
    primary = primary_moment(dates)
    label = _KIND[_category(row, dates)]
    if not report["private"] and not dates:
        label = "No date"
    stamp = _time(primary) or ("Day" if dates else "—")
    if primary.get("unresolved"):
        stamp = "?"
    if dates and not day and (report["start"] != report["end"] or not report["start"]):
        stamp = primary["day"] + "  " + stamp
    rank = f"P{row['priority']}" if "priority" in row else ""
    headline = f"{stamp:<5}  {label:<10}  {rank:<2}  "
    title = _label(row) if report["private"] else row["summary"]
    if row.get("kind") == "record":
        title = (_words(title) if report["private"] else title) + " · whole record"
    yield from wrap(title, width=92, initial_indent=headline, subsequent_indent=" " * len(headline))
    detail = [row["workspace"]]
    if row.get("project"):
        detail.append(row["project"].split(":", 1)[-1])
    if row.get("kind") != "record":
        detail.append(row["id"])
    if row.get("actor") and row["actor"] != report.get("actor"):
        detail.append(row["actor"])
    if row.get("requested_by"):
        detail.append("from " + row["requested_by"])
    if row["state"] not in ("ready", "record", "block", "proposed", "done"):
        detail.append(row["state"])
    if row.get("source_held") and row["state"] != "held":
        detail.append("source hold")
    if row.get("checked") and row["state"] != "done":
        detail.append("prior check mark")
    if "overdue" in row.get("date_flags", ()) and row["state"] not in ("proposed", "done"):
        detail.append("overdue")
    yield "       " + "  /  ".join(detail)
    if row.get("request_ref"):
        yield "       " + row["request_ref"]
    stamps = []
    for m in dates:
        shifted = len(m["value"]) == 10 and m["time"]
        if (len(dates) == 1 and not shifted and not m["unresolved"] and not m.get("inherited")
                and row["category"] not in ("milestone", "proposed", "done")):
            continue
        tag = ("inherited " if m.get("inherited") else "") + _CLOCK[m["field"]]
        if m["field"] == "deadline" and row.get("requested_by") and row["state"] == "proposed":
            tag = "reply by"
        text = f"{tag} {m['day']}"
        if m["time"]:
            text += " " + _time(m)
        if shifted:
            text += f"  ({m['value']} in {row['source_zone']})"
        if m["unresolved"]:
            text += " (source zone unavailable)"
        stamps.append(text)
    if stamps:
        yield "       " + "  ·  ".join(stamps)
    for field, name in (("blocking", "Waiting for"), ("releases", "Would unblock")):
        if row.get(field):
            yield from wrap(name + "  " + _links(row, field, report, verbose), width=92,
                            initial_indent="       ", subsequent_indent="         ")
    if verbose:
        for field in ("requires", "members", "successors", "reasons"):
            if row.get(field):
                yield f"       {field.capitalize()}  " + ", ".join(row[field])
        if row.get("follow_up"):
            yield "       Follow-up  " + row["follow_up"]
        if "source" in row:
            path = row["companion"] if row.get("kind") in ("block", "record") else row["source"]
            line = "#" + str(row["line"]) if row.get("line") else ""
            yield f"       {row['key']}  ·  {path}{line}"


def render(report, *, dependencies=False):
    """Render the canonical rows or an explicitly requested index of those rows."""
    actor = report.get("actor")
    if report["private"]:
        n = len(report["workspaces"])
        scope = f"Private  ·  {n} workspace" + ("s" if n != 1 else "")
        if actor:
            scope = (_words(actor) if actor.startswith("person:") else actor) + "  ·  " + scope
    else:
        scope = "Shared with " + report["audience"] + "  ·  approved fields only"
    summary = report["summary"]
    lines = [_title(report) + "  ·  " + report["zone"], scope]
    filters = [f"{k} {', '.join(v) if isinstance(v, list) else v}"
               for k, v in report.get("filters", {}).items()]
    if report["view"] != "all":
        filters.append("view " + report["view"])
    if report["sort"] != "date":
        filters.append("sort " + report["sort"])
    if report["due_only"]:
        filters.append("confirmed deadlines only")
    if filters:
        lines.append("  ·  ".join(filters))
    if report["partial"]:
        lines.append("Partial coverage. Unavailable sources could contain more work.")
    parts = [f"{summary['due']} due"]
    if summary["requested"]:
        n = summary["requested"]
        parts.append(f"{n} requested " + ("reply" if n == 1 else "replies"))
    for key, label in (("deadline", "other deadline"), ("check", "check-in"), ("planned", "planned"),
                       ("target", "target"), ("start", "start"), ("milestone", "milestone"),
                       ("proposed", "proposal"), ("unresolved", "unknown time"), ("done", "done")):
        n = summary["by_category"].get(key, 0)
        if n:
            suffix = "s" if n != 1 and key not in ("planned", "done") else ""
            parts.append(f"{n} {label}{suffix}")
    lines.append("  ·  ".join(parts))
    if summary["requested"]:
        lines.append("Reply times are requests. They do not establish an accepted commitment.")
    if summary["unresolved_deadlines"]:
        lines.append(f"Deadlines without a visible source time zone: {summary['unresolved_deadlines']}. "
                     "Check the original dates before relying on this list.")
    if not report["overdue_only"] and (summary["overdue"] or summary["past_requests"]):
        lines.append(f"Earlier  ·  {summary['overdue']} overdue  ·  "
                     f"{summary['past_requests']} past reply times  ·  see plan --overdue")
    rows = {r["key"]: r for r in report["items"]}
    if not rows:
        lines.extend(["", "No matching dates in this selection." if summary["matched_scope"]
                      else "No entries match the selected scope and filters."])
    groups = report["groups"] or [dict(label="", keys=list(rows))]
    for group in groups:
        label = group["label"]
        day = label if report["group_by"] == "day" and label and label != "Undated" else None
        if label:
            lines.extend(["", _day(label) if day else label])
        for key in group["keys"]:
            lines.append("")
            lines.extend(_row(rows[key], report, verbose=dependencies, day=day))
    if report["suggestions"]:
        lines.extend(["", "Worth scheduling  ·  undated, outside the day’s list"])
        for row in report["suggestions"]:
            tag = row["workspace"] + " / " + row["project"].split(":", 1)[-1]
            n = len(row["releases"])
            impact = f"  ·  could unblock {n}" if n else ""
            lines.extend(wrap(_label(row), width=92, initial_indent="  • ", subsequent_indent="    "))
            lines.append(f"    {tag}  ·  {row['id']}  ·  {row['state']}{impact}")
    if summary["undated"]:
        undated = "undated" if report["private"] else "without a visible date"
        lines.extend(["", f"Across this selection  ·  {summary['undated']} {undated}"])
    # Terminal output may contain user-authored text. Retain line boundaries we add only.
    return "\n".join("".join(c if c.isprintable() else " " for c in line) for line in lines)
