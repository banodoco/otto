"""Reserve one declared pack review or bind its verdict.

Run in the trusted dispatcher checkout after fetching origin/main, the
project branch and refs/otto/tasks/*, whose events count consumed rounds. Use the same checkout (or linked worktree) for every operation.
Only a successful start with launch=true allows opening the named reviewer,
and the lane GO is still required. Reconcile a lost response with the Lead.
This command never opens a chat, fetches a report or edits the project pack.
The programmatic adapter also uses a read-only reserved action to check
the committed receipt just before transport. It never grants a launch.
"""
import argparse
from contextlib import closing
from functools import partial
import json
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
from urllib.parse import urlsplit

if __package__:
    from .check_review_limits import (LEGACY_SPEC, NO_REVIEWS, PROJECTS, STOPS, committed_cell,
                                      load_manifest, parse, recorded_reviews)
else:
    from check_review_limits import (LEGACY_SPEC, NO_REVIEWS, PROJECTS, STOPS, committed_cell,
                                     load_manifest, parse, recorded_reviews)
from otto.core.task_text import _tables
from otto.task_events import releases


def git(*args):
    result = subprocess.run(["git", "--no-replace-objects", *args],
                            capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or "missing history or invalid review range")
    return result.stdout.strip()


def require_ready(tasks, row, spec=LEGACY_SPEC, reviews=NO_REVIEWS):
    """Use the declared predecessors, not every card (some follow R)."""
    cards = {}
    # Only the task table: a pack may carry other tables (custody, holders).
    for header, _, rows in _tables(tasks):
        if len(header) not in (5, 6):
            continue
        for _, cells in rows:
            if not cells[0]:
                raise ValueError("malformed task row")
            task = cells[0].split()[0]
            if task in cards:
                raise ValueError(f"duplicate task {task}")
            cards[task] = cells
    if row not in cards or cards[row][1] != spec["routes"][spec["stops"].index(row)]:
        raise ValueError("missing declared review row")
    needs = {key.strip() for key in cards[row][2].split(",")} - {"", "—"}
    for earlier in spec["stops"][:spec["stops"].index(row)]:
        needs.add(earlier)
        needs.update(key for key in cards if key.startswith(earlier + "."))
    statuses = {task: reviews.status(task, committed_cell(cells), stop=task in spec["stops"])
                for task, cells in cards.items()}
    waiting = sorted(key for key in needs if key not in statuses
                     or not releases(statuses, key, row))
    if waiting:
        raise ValueError("open or missing review dependencies: " + ", ".join(waiting))


def spec_for(manifest, project, row):
    """Only a pack the manifest declares may reserve one of its stops."""
    spec = manifest.get(project)
    if spec is None or row not in spec["stops"]:
        raise ValueError("only a declared pack review can be reserved")
    return spec


def manifest_for(ref):
    return load_manifest(git("show", f"{ref}:scripts/review-stops.toml"))


def authority(request, *, fresh=False):
    """Candidate files never supply the limits or task completion record."""
    project, row = request["project"], request["row"]
    source = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}")
    spec = spec_for(manifest_for(source), project, row)
    directory = f"{source}:dev/projects/{project}"
    inputs = git("show", directory + "/inputs.md")
    tasks = git("show", directory + "/tasks.md")
    reviews = recorded_reviews(
        project, git("rev-parse", "--path-format=absolute", "--git-common-dir"))
    used, limit = parse(inputs, tasks, spec, reviews)[row]
    if used >= limit or request["round"] != used + 1:
        raise ValueError(f"{row}: expected next available round, used {used} of {limit}")
    if fresh and row in reviews.reserved:
        # Another checkout's ledger reserved it; this one has no record of it.
        raise ValueError(f"{row}: round already reserved on the task event ref")
    require_ready(tasks, row, spec, reviews)
    head = git("rev-parse", "--verify", f"refs/remotes/origin/project/{project}^{{commit}}")
    if request["head"] != head or request["base"] == head:
        raise ValueError("review requires a nonempty range ending at the fetched project head")
    git("merge-base", "--is-ancestor", request["base"], head)
    return source


def record(db, action, request, evidence):
    return _record(db, action, request, evidence,
                   check=partial(authority, fresh=action == "start"))


def _record(db, action, request, evidence, *, check):
    """One reservation per project/stop/round, independent of head or session."""
    if action == "start":
        db.execute("""CREATE TABLE IF NOT EXISTS reviews (
            project TEXT NOT NULL, stop TEXT NOT NULL, round INTEGER NOT NULL,
            reviewer TEXT NOT NULL UNIQUE, base TEXT NOT NULL, head TEXT NOT NULL,
            source TEXT NOT NULL, receipt TEXT NOT NULL UNIQUE,
            result TEXT, report TEXT UNIQUE,
            PRIMARY KEY (project, stop, round))""")
    key = request["project"], request["row"], request["round"]
    identity = request["reviewer"], request["base"], request["head"]
    existing = db.execute("""SELECT reviewer, base, head, source, receipt, result, report
                             FROM reviews WHERE project=? AND stop=? AND round=?""",
                          key).fetchone()
    if existing is None:
        if action != "start":
            raise ValueError("no prior review reservation")
        if db.execute("SELECT 1 FROM reviews WHERE reviewer=?", (request["reviewer"],)).fetchone():
            raise ValueError("each review round requires a fresh reviewer")
        source = check(request)
        receipt = secrets.token_hex(24)
        db.execute("INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)",
                   (*key, *identity, source, receipt))
        return dict(request, source=source, receipt=receipt, launch=True)

    reviewer, base, head, source, receipt, result, report = existing
    if identity != (reviewer, base, head):
        raise ValueError("round already reserved for another reviewer or range")
    if action != "start":
        if evidence["receipt"] != receipt:
            raise ValueError("receipt does not match the reservation")
        if action == "reserved":
            if result is not None or report is not None:
                raise ValueError("review round already closed")
            check(request)
        elif result is None and action == "verdict":
            # Never accept a stale head or an allowance already closed on main.
            check(request)
            result, report = evidence["result"], evidence["report"]
            db.execute("UPDATE reviews SET result=?, report=? WHERE receipt=?",
                       (result, report, receipt))
        elif (result, report) != (evidence["result"], evidence["report"]):
            raise ValueError("missing or conflicting recorded verdict")
    return dict(request, source=source, receipt=receipt, launch=False,
                result=result, report=report)


def run(action, request, evidence):
    if "ranges" in request:
        raise ValueError("Otto dev's project ledger supports single-repository reviews only")
    # The Fleet lane owns its own adapter (fleet_review_budget.py); this ledger
    # serves only the counted packs, so a Fleet stop is refused here with no read.
    if request["project"] not in PROJECTS or request["row"] not in STOPS:
        raise ValueError("only a declared pack review can be reserved")
    return _apply(action, request, evidence, record)


def _apply(action, request, evidence, transact):
    """Validate common fields and commit one operation in the shared round ledger."""
    if type(request["round"]) is not int or request["round"] != 1:
        raise ValueError("each declared stop allows only round 1")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,159}", request["reviewer"]):
        raise ValueError("expected a single reviewer session identifier")
    if not all(re.fullmatch("[0-9a-f]{40}", request[key]) for key in ("base", "head")):
        raise ValueError("expected full base and head commit SHAs")
    if action in ("verdict", "verify"):
        if evidence["result"] not in ("ACCEPT", "HOLD"):
            raise ValueError("expected ACCEPT or HOLD")
        report = urlsplit(evidence["report"])
        if (report.scheme != "https" or not report.hostname or not report.path.strip("/")
                or re.search(r"\s", evidence["report"])):
            raise ValueError("expected an HTTPS report URL")
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    journal = Path(common) / "otto-review-budget.sqlite3"
    mode = {"start": "rwc", "verdict": "rw", "verify": "ro", "reserved": "ro"}[action]
    with closing(sqlite3.connect(f"{journal.as_uri()}?mode={mode}", uri=True)) as db:
        with db:
            if mode != "ro":
                db.execute("BEGIN IMMEDIATE")
            return transact(db, action, request, evidence)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("start", "verdict", "verify"):
        command = commands.add_parser(action, allow_abbrev=False)
        for key in ("project", "row", "base", "head", "reviewer"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--round", type=int, required=True)
        if action != "start":
            command.add_argument("--receipt", required=True)
            command.add_argument("--result", required=True, choices=("ACCEPT", "HOLD"))
            command.add_argument("--report", required=True)
    args = vars(parser.parse_args(argv))
    action = args.pop("action")
    evidence = {k: args.pop(k) for k in ("receipt", "result", "report") if k in args}
    try:
        output = run(action, args, evidence)
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"launch": False, "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(output, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
