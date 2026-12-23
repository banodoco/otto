"""Read-only, day-granularity exchange of owned milestones (otto.time.v1).

Run in a trusted workspace. The ordinary workspace loader can import local
adapters. A portfolio reader needs only the resulting JSON, never that code.
"""
from __future__ import annotations

import argparse
import json
from calendar import monthrange
from collections import Counter
from datetime import date
from pathlib import Path

from otto.config import load_workspace
from otto.ids import LocatedError
from otto.markdown import headings, read_text
from otto.milestones import MilestoneTable, assess_milestones, read_milestones
from otto.records import RecordBatch, load_records

HEADER = ("Milestone", "Outcome", "Type", "State", "Due", "Prerequisites", "Evidence",
          "Period", "Start", "Holder", "Next actor", "Action", "Review", "Progress", "Completed")
STATES = {"proposed": "waiting", "planned": "waiting", "active": "active",
          "waiting": "waiting", "blocked": "blocked", "done": "done", "cancelled": "cancelled"}
TYPES = ("target", "deadline", "scheduled", "window", "review", "practice")


def day(value):
    """The exchange format is a civil day. Never silently truncate an instant."""
    try:
        result = date.fromisoformat(value)
        if result.isoformat() == value:
            return result
    except (TypeError, ValueError):
        pass
    raise ValueError(f"expected YYYY-MM-DD, got {value!r}")


def period_bounds(period):
    """Inclusive endpoints for a loose planning horizon, never an implied due date."""
    if len(period) == 4:
        return day(period + "-01-01"), day(period + "-12-31")
    start = day(period + "-01")
    return start, start.replace(day=monthrange(start.year, start.month)[1])


def read_timed_outcomes(workspace, batch, kinds=("project",)):
    """Select opt-in records only. Read them together so dependencies can cross kinds."""
    owners = tuple(r for r in batch.records if r.ref.kind in kinds)
    selected = tuple(r for r in owners if "Timed outcomes" in
                     headings(read_text(workspace.root, Path(r.source.path))))
    counts = Counter(record.source.path for record in batch.records)
    for record in selected:
        if counts[record.source.path] != 1:
            raise LocatedError(record.source, "Timed outcomes requires a single owner per document")
    tables = [MilestoneTable("milestones", kind, HEADER, STATES, heading="Timed outcomes",
                             holder_column="Holder", types=TYPES, unset="TBD")
              for kind in sorted({record.ref.kind for record in selected})]
    return read_milestones(workspace, RecordBatch(selected), tables)


def _entry(assessment, today, goals):
    m = assessment.milestone
    if m.row is None:
        raise ValueError(f"{m.identity} requires a located milestone")
    source = m.row.source
    cells = m.row.cells
    def cell(name):
        return cells.get(name, "").strip()

    def known(text):
        return "" if text.strip().lower() in {"tbd", "unknown", "unassigned", "-", "—"} else text.strip()

    due = m.due_raw if m.due_key and m.due_key[0] == 0 else None
    kind = m.type_word or "target"
    entry = dict(id=str(m.identity), outcome=m.outcome or m.identity.key, kind=kind,
                 state=m.state_word, status=assessment.status, due=due,
                 holder=known(m.holder or ""), action=known(cell("Action")), next_actor=known(cell("Next actor")),
                 evidence=known(m.evidence), source=f"{source.path}#L{source.line}",
                 goals=sorted(set(map(str, goals.get(m.identity.owner, ())))),
                 prerequisites=list(map(str, m.prerequisites)), alerts=[])
    try:
        if due:
            day(due)
        for column in ("Start", "Review", "Progress", "Completed"):
            value = cell(column)
            entry[column.lower()] = day(value).isoformat() if value else None
        if period := cell("Period"):
            period_bounds(period)
            entry["period"] = period
        if entry["start"] and due and entry["start"] > due:
            raise ValueError("Start is after Due")
        if kind == "window" and bool(entry["start"]) != bool(due):
            raise ValueError("a window needs both Start and Due or neither")
        if entry["completed"] and (assessment.status != "done" or not entry["evidence"]):
            raise ValueError("Completed requires a done outcome and evidence")
        for field in ("completed", "progress"):
            if entry[field] and entry[field] > today.isoformat():
                raise ValueError(f"{field} is after the as-of date")
    except ValueError as exc:
        raise LocatedError(source, str(exc)) from exc
    return entry


def _assess(entry, by_id, today, stale_days):
    status, state = entry["status"], entry["state"]
    alerts = entry["alerts"]
    if status in ("done", "cancelled"):
        return "closed"
    due, review = entry["due"], entry["review"]
    proposed = state == "proposed" or entry["kind"] == "draft"
    if due and due < today.isoformat():
        if proposed or entry["kind"] in ("target", "practice"):
            alerts.append("past target")
        elif entry["kind"] == "review":
            alerts.append("review due")
        elif entry["kind"] == "window":
            alerts.append("window ended")
        else:
            alerts.append("overdue")
    elif due == today.isoformat() and entry["kind"] == "review":
        alerts.append("review due")
    if review and review <= today.isoformat() and "review due" not in alerts:
        alerts.append("review due")
    if status == "blocked":
        alerts.append("blocked")
    if not due and entry["kind"] not in ("practice", "draft") and not review:
        if not entry.get("period") or period_bounds(entry["period"])[0] <= today:
            alerts.append("needs date")

    # The latest useful prerequisite is before the declared start (or due).
    # No implicit lead time, rescheduling, or work on behalf of the holder.
    need = entry["start"] or due
    for key in entry["prerequisites"]:
        prior = by_id[key]
        if prior["status"] == "done":
            continue
        if (prior["status"] in ("blocked", "cancelled") or
                (prior["due"] and prior["due"] < today.isoformat()) or
                (need and (not prior["due"] or prior["due"] >= need))):
            alerts.append("prerequisite at risk")
            break

    if need and review and review > need:
        alerts.append("recheck after needed date")
    held = bool(entry["holder"])
    routed = bool(entry["next_actor"] and entry["action"])
    if status in ("waiting", "blocked") or state == "waiting":
        if held and review and routed:
            return "waiting"
        if not review:
            alerts.append("no recheck")
    if proposed:
        return "unknown"
    if not routed or not held:
        if not held:
            alerts.append("no holder")
        if not routed:
            alerts.append("no next action")
        return "uncovered"
    if state == "active" and entry["kind"] != "practice":
        progress = entry["progress"]
        if not progress:
            alerts.append("progress unknown")
            return "unknown"
        if (today - day(progress)).days >= stale_days:
            alerts.append("stalled")
    return "covered" if status == "ready" and state != "waiting" else "uncovered"


def build_snapshot(workspace, revision, as_of, milestones, *, records=(), goals=None,
                   stale_days=3, kinds=("project",)):
    """Project a complete set from read_milestones. No file writes or time lookups.

    ``kinds`` is the owner-kind scope the caller read; ``stale_days`` is the threshold
    behind "stalled". Both are echoed in ``read_parameters`` so a consumer can state the
    rule that triggered an alert and tell a kind left out of the read from one read and
    found empty, rather than inferring either.
    """
    if not all(isinstance(s, str) and s.strip() for s in (workspace, revision)):
        raise ValueError("workspace and revision are required")
    if type(stale_days) is not int or stale_days < 1:
        raise ValueError("stale_days must be a positive number of days")
    today = day(as_of)
    assessments = assess_milestones(milestones, as_of=as_of)
    items = [_entry(a, today, goals or {}) for a in assessments]
    by_id = {row["id"]: row for row in items}
    if len(by_id) != len(items):
        raise ValueError("ambiguous time identity")
    for row in items:
        row["coverage"] = _assess(row, by_id, today, stale_days)
    represented = {a.identity.owner for a in assessments}
    return dict(schema="otto.time.v1", workspace=workspace, revision=revision, as_of=as_of,
                read_parameters={"stale_days": stale_days, "kinds": sorted(set(kinds))},
                items=items, undated_records=sorted(str(r) for r in set(records) - represented))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workspace", required=True, help="portfolio registry key")
    parser.add_argument("--revision", required=True, help="verified source SHA or working-tree")
    parser.add_argument("--as-of", required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--kind", action="append", help="repeat to select owner kinds (default project)")
    parser.add_argument("--stale-days", type=int, default=3)
    args = parser.parse_args()
    try:
        workspace = load_workspace(args.root)
        kinds = args.kind or ["project"]
        unknown = set(kinds) - {k.name for k in workspace.record_kinds}
        if unknown:
            raise ValueError(f"unknown kinds {sorted(unknown)}")
        batch = load_records(workspace)
        milestones = read_timed_outcomes(workspace, batch, kinds)
        records = [r.ref for r in batch.records if r.ref.kind in kinds
                   and r.status not in ("done", "cancelled")]
        snapshot = build_snapshot(args.workspace, args.revision, args.as_of, milestones,
                                  records=records, stale_days=args.stale_days, kinds=tuple(kinds))
        print(json.dumps(snapshot, ensure_ascii=False, sort_keys=True))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
