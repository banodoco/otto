"""Dated work commands. Print from one private or audience-filtered projection."""

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import dated_source, exits
from .dated_work import DATES, civil_instant

_VIEWS = ("all", "day", "ready", "waiting", "later", "unscheduled", "proposed",
          "done", "lead", "chairman")
_DUE = {"today", "overdue", "missed_target", "check_due"}
_WAITING = {"waiting", "unknown", "held", "declined", "refused"}


def _clock(parser, *, local=True):
    parser.add_argument("--zone", default="UTC", help="IANA display zone (default UTC)")
    parser.add_argument("--at", help="ISO observation with offset, e.g. 2027-01-11T09:00:00Z")
    parser.add_argument("--json", action="store_true", help="emit structured data")
    if local:
        parser.add_argument("--source", action="append", metavar="PATH",
                            help="workspace-relative commitments.toml (repeat to select records)")


def _day(parser):
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--day", metavar="YYYY-MM-DD", help="view from midnight on this local day")
    select.add_argument("--week", metavar="YYYY-MM-DD", help="seven days starting on this date")


def add_commands(commands):
    """Extend the main parser without changing the legacy task commands."""
    today = commands.add_parser("today", help="show private dated work, decisions and dependencies")
    _clock(today)
    _day(today)
    who = today.add_mutually_exclusive_group()
    who.add_argument("--actor", help="typed next actor, holder, or accountable holder in lead view")
    who.add_argument("--next-actor", help="only work whose next step belongs to this typed actor")
    today.add_argument("--view", choices=_VIEWS, default="all", help="narrow the private list")

    work = commands.add_parser("work", help="edit dated work or read an authorised portfolio")
    verbs = work.add_subparsers(dest="work_command", required=True)
    for name, help_text in (("edit", "preview an edit to existing source records"),
                            ("insert", "propose a reusable group of tasks and their table edges")):
        edit = verbs.add_parser(name, help=help_text)
        _clock(edit)
        edit.add_argument("change", help="JSON object, @file, or - for standard input")
        if name == "edit":
            edit.add_argument("--apply", metavar="PREVIEW_ID", help="apply one permitted local edit")

    event = verbs.add_parser("event", help="preview a version-bound local response or pickup")
    _clock(event)
    event.add_argument("item", help="workspace::record::id")
    event.add_argument("kind", choices=("accept", "decline", "offer", "acknowledge", "refuse",
                                        "complete", "reopen"))
    event.add_argument("--actor", required=True, help="authorised holder making the record")
    event.add_argument("--event-id", required=True, help="workspace-unique idempotency key")
    event.add_argument("--evidence", required=True, help="answer, reason or exact evidence reference")
    event.add_argument("--subject", required=True, help="fingerprint from the current private item")
    event.add_argument("--offer", help="event id for a pickup acknowledgement or refusal")
    event.add_argument("--recorded-at", help="recording instant if later than the event")
    event.add_argument("--apply", metavar="PREVIEW_ID", help="record a reviewed local receipt")

    calendar = verbs.add_parser("calendar", help="compare a private calendar observation by record")
    _clock(calendar)
    calendar.add_argument("feed", help="calendar JSON, @file, or - for standard input")
    calendar.add_argument("--revision", required=True, help="independently verified full Git revision")
    calendar.add_argument("--kind", required=True, action="append", help="expected kind (repeatable)")
    calendar.add_argument("--stale-days", required=True, type=int, help="expected producer threshold")

    portfolio = verbs.add_parser("portfolio", help="read a source-granted, audience-specific list")
    portfolio.add_argument("manifest", type=Path, help="trusted private registry path")
    portfolio.add_argument("--audience", required=True)
    _clock(portfolio, local=False)
    _day(portfolio)


def _civil(value):
    parsed = dated_source.parse_date(value)
    if type(parsed) is not date:
        raise ValueError("specify a civil day as YYYY-MM-DD")
    return parsed


def _begin(day, display):
    start = civil_instant(day, display, "not_before")
    # Historical IANA offsets can include seconds, outside the input grammar.
    if start.utcoffset().total_seconds() % 60:
        start = start.astimezone(timezone.utc)
    return start.isoformat()


def _clock_args(args):
    try:
        display = ZoneInfo(args.zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("expected an IANA display zone") from None
    at = args.at if args.at is not None else datetime.now(timezone.utc).isoformat(timespec="seconds")
    if getattr(args, "day", None) is not None:
        if args.at is not None:
            raise ValueError("choose either --day or --at")
        at = _begin(_civil(args.day), display)
    if getattr(args, "week", None) is not None:
        _civil(args.week)
    return at, display


def _dates(row):
    """Include effective block starts without copying them onto the source item."""
    for field in DATES:
        if field in row:
            yield field, row[field]
        if field == "not_before":
            for start in row.get("starts", ()):
                if start != row.get(field):
                    yield field, start


def _date_details(row):
    details = []
    for field, stamp in _dates(row):
        prefix = "inherited " if row.get(field) != stamp else ""
        details.append(f"{prefix}{field} {stamp}")
    if details and row.get("source_zone"):
        details.append(row["source_zone"])
    return details


def _select(row, view, actor):
    if view == "lead":
        if actor and row.get("follow_up") != actor:
            return False
        return not row["completed"] and (
            row.get("follow_up") is not None or (row.get("actor") or "").startswith("agent:"))
    if actor and actor not in (row.get("actor"), row.get("holder")):
        return False
    state = row["state"]
    if view == "chairman":
        return not row["completed"] and any(
            (row.get(k) or "").startswith("person:") for k in ("actor", "holder"))
    if view == "day":
        return not row["completed"] and bool(_DUE.intersection(row["date_flags"]))
    if view == "unscheduled":
        return not row["completed"] and not any(_dates(row))
    if view == "waiting":
        return state in _WAITING or bool(row["blocking"])
    if view == "later":
        return state == "later" or (not row["completed"] and _section(row) == "Later")
    return view == "all" or view == state


def _section(row):
    state = row["state"]
    if state == "done":
        return "Done"
    if state == "proposed":
        return "Proposals"
    if state in ("refused", "declined") or "check_due" in row["date_flags"]:
        return "Follow up"
    if state in _WAITING:
        return "Waiting"
    if state in ("offered", "acknowledged"):
        return "Agent pickup"
    if state == "later":
        return "Later"
    if _DUE.intersection(row["date_flags"]):
        return "Today and overdue"
    return "Later" if any(_dates(row)) else "Unscheduled"


def _stamp(row, field, value):
    """Keep plan days and projected civil labels without a granted zone literal."""
    stamp = dated_source.parse_date(value)
    if type(stamp) is date and field != "plan_day" and row.get("source_zone"):
        return civil_instant(stamp, ZoneInfo(row["source_zone"]), field)
    return stamp


def _when(row, field):
    """Order resolved instants first, then civil labels, then missing dates."""
    if field not in row:
        return (2,)
    when = _stamp(row, field, row[field])
    if type(when) is date:
        return (1, when)
    return (0, when.astimezone(timezone.utc))


def _priority(row):
    return ("overdue" not in row["date_flags"], _when(row, "deadline"),
            row.get("priority", dated_source.LOWEST_PRIORITY),
            -len(row.get("releases", ())), _when(row, "target"),
            row.get("ref", ""), row.get("workspace", ""), row["id"])


def _week(view, first, display):
    """Index the same items by each actual date, with a single canonical task."""
    try:
        days = []
        for n in range(7):
            day = first + timedelta(days=n)
            _begin(day, display)  # Reject a skipped display day, even for an empty list.
            days.append(day.isoformat())
    except OverflowError:
        raise ValueError("week outside supported date range") from None
    calendar = {day: [] for day in days}
    carry, undated, outside = [], [], []
    for row in view["items"]:
        if row["state"] == "done":
            continue
        key = row.get("ref") or row["workspace"] + "::" + row["id"]
        by_day = {}
        for field, value in _dates(row):
            stamp = _stamp(row, field, value)
            if type(stamp) is not date:
                stamp = stamp.astimezone(display).date()
            fields = by_day.setdefault(stamp.isoformat(), [])
            if field not in fields:
                fields.append(field)
        if not by_day:
            undated.append(key)
        elif any(day < days[0] and set(fields).intersection(("deadline", "target", "check_at"))
                 for day, fields in by_day.items()):
            carry.append(key)
        elif not set(calendar).intersection(by_day):
            outside.append(key)
        for day, fields in by_day.items():
            if day in calendar:
                calendar[day].append({"key": key, "fields": fields})
    return dict(days=calendar, carry_in=carry, undated=undated, outside=outside)


def _report(args, at, display):
    if args.command == "today":
        from .dated_work import snapshot
        if args.actor is not None or args.next_actor is not None:
            dated_source.actor(args.actor if args.actor is not None else args.next_actor)
        report = snapshot(args.root, args.source, at=at, zone=args.zone,
                          observed_at=datetime.now(timezone.utc).isoformat())
        report["view"] = args.view
        report["items"] = [i for i in report["items"]
                           if (args.next_actor is None or i["actor"] == args.next_actor)
                           and _select(i, args.view, args.actor)]
    else:
        from .dated_portfolio import portfolio
        report = portfolio(args.manifest, at=at, zone=args.zone, audience=args.audience)
    report["items"].sort(key=_priority)
    if args.week:
        report["week"] = _week(report, _civil(args.week), display)
    return report


def _planning_details(item):
    details = _date_details(item)
    if "priority" in item:
        origin = " from record" if item["priority_source"] == "record" else ""
        details.insert(0, f"P{item['priority']}{origin}")
    return details


def _line(item):
    key = item.get("ref") or item["workspace"] + "::" + item["id"]
    details = _planning_details(item)
    details.extend(flag.replace("_", " ") for flag in item["date_flags"] if flag != "today")
    line = f"- [{item['state']}] {item['summary']}  ·  {key}"
    if details:
        line += "\n  " + "  ·  ".join(details)
    if "ref" not in item:
        return line
    holder = f"holder {item['holder']} (generation {item['generation']})" if item.get("holder") else ""
    line += "\n  " + "  ·  ".join(filter(None, (
        item.get("actor"), holder, "follow up " + item["follow_up"] if item.get("follow_up") else "",
        item["source"] + (f"#{item['line']}" if item.get("line") else ""),
    )))
    if item["blocking"]:
        line += "\n  Waiting on " + ", ".join(item["blocking"])
    if item["releases"]:
        line += "\n  Unlocks " + ", ".join(item["releases"])
    if item["reasons"]:
        line += "\n  " + " · ".join(item["reasons"])
    return line


def _print_read(report, out):
    if report.get("private"):
        out(f"Private · {report['workspace']} · {report['revision'][:12]} · "
              f"{len(report['coverage'])} selected records")
    else:
        out("Permitted view · " + report["audience"])
    out(f"{report['day']} · {report['zone']} · observed {report['observed_at']} · no dispatch")
    if report.get("partial"):
        out("Partial coverage. Unavailable sources could contain more work.")
    if "week" in report:
        rows = {r.get("ref") or r["workspace"] + "::" + r["id"]: r for r in report["items"]}
        week = report["week"]
        if week["carry_in"]:
            out("\nDue before this week")
            for key in week["carry_in"]:
                out(_line(rows[key]))
        for day, entries in week["days"].items():
            out("\n" + day + " · " + date.fromisoformat(day).strftime("%A"))
            for entry in entries:
                out(_line(rows[entry["key"]]))
            if not entries:
                out("  No listed dates")
        if week["undated"]:
            out("\nUnscheduled")
            for key in week["undated"]:
                out(_line(rows[key]))
        return
    if not report["items"]:
        out("No matching work in the visible selection.")
    for title in ("Today and overdue", "Follow up", "Agent pickup", "Waiting",
                  "Unscheduled", "Later", "Proposals", "Done"):
        matches = [r for r in report["items"] if _section(r) == title]
        if matches:
            out("\n" + title)
            for item in matches:
                out(_line(item))


def _unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON key {key!r}")
        data[key] = value
    return data


def _change(value):
    if value == "-":
        value = sys.stdin.read()
    elif value.startswith("@"):
        value = Path(value[1:]).read_text(encoding="utf-8")
    result = json.loads(value, object_pairs_hook=_unique)
    if not isinstance(result, dict):
        raise ValueError("expected a JSON object")
    return result


def _write(args, at):
    from . import dated_edit
    if args.work_command == "event":
        if not args.at:
            raise ValueError("specify --at for a reproducible receipt and preview")
        return dated_edit.record_event(
            args.root, args.source, item=args.item, kind=args.kind, at=at, zone=args.zone,
            recorded_at=args.recorded_at, actor=args.actor, evidence=args.evidence,
            event_id=args.event_id, subject=args.subject, offer=args.offer, apply=args.apply)
    if args.work_command == "insert":
        from .dated_insert import insert
        return insert(args.root, args.source, at=at, zone=args.zone, spec=_change(args.change))
    return dated_edit.preview(args.root, args.source, at=at, zone=args.zone,
                              change=_change(args.change), apply=args.apply)


def _print_edit(report, out):
    if report["replay"]:
        out("Already recorded. No second effect.")
        return
    if report["applied"]:
        out("Applied · " + report["after_revision"])
    elif report["can_apply"]:
        out("Preview only · repeat the same command with --apply " + report["preview_id"])
    else:
        out("Proposal patch only · " + " · ".join(report["reasons"]))
    for change in report["changed"]:
        out("Changed", change["ref"])
        for label in ("before", "after"):
            item = change[label]
            if item is None:
                out(f"  {label.capitalize()} · absent")
                continue
            needs = ", ".join(item["requires"]) or "none"
            details = " · ".join(_planning_details(item)) or "undated"
            out(f"  {label.capitalize()} · {item['state']} · requires {needs} · {details}")
    for label in ("newly_blocked", "newly_unblocked", "newly_ready", "invalidated", "affected_holders"):
        if report[label]:
            out(label.replace("_", " ").capitalize(), " · ", ", ".join(report[label]))
    for label in ("critical_path", "conflicts"):
        if report[label]["before"] != report[label]["after"] or report[label]["after"]:
            out(label.replace("_", " ").capitalize(), json.dumps(report[label], ensure_ascii=False))
    out(report["patch"], end="")


def run(args, *, out):
    """The CLI never routes a dated-work result into a legacy dispatcher.

    ``out`` is ``otto.cli.emitter.out``, injected rather than imported: this
    module is the ``application`` stratum and must not reach ``otto.cli``.
    """
    at, display = _clock_args(args)
    reading = args.command == "today" or args.work_command == "portfolio"
    calendar = args.command == "work" and args.work_command == "calendar"
    try:
        if calendar:
            from .dated_work import snapshot
            from .dated_calendar import compare_calendar, render_calendar
            view = snapshot(args.root, args.source, at=at, zone=args.zone)
            report = compare_calendar(view, _change(args.feed), revision=args.revision,
                                      scope={"kinds": args.kind, "stale_days": args.stale_days})
        else:
            report = _report(args, at, display) if reading else _write(args, at)
    except OverflowError:
        raise ValueError("date outside supported range") from None
    if args.json:
        out(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    elif calendar:
        out(render_calendar(report))
    elif reading:
        _print_read(report, out)
    else:
        _print_edit(report, out)
    return exits.OK
