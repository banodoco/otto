"""Check the lane dispatcher and its last-read board cursors.

Run immediately before the named action, including after a long proof. Supply
the last comment actually read on each board as NUMBER=ID. Never copy a tip
into --seen without reading the intervening posts. Supply #174, the lane board
and the project board (one ID where they are the same issue). No action or reservation
is performed. A current checkpoint cannot grant a GO or reviewer launch.

For the queued fleet lane only, inspect a local card without a live binding:
fleet-operations-manager inspect --repo PATH --project SLUG --row ID.
"""
import argparse
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

if __package__:
    from . import dispatcher_guard, review_budget
else:
    import dispatcher_guard
    import review_budget


LANES = {
    "boards-hosts-manager": (176, {"agent-hosts-and-boards": 132, "declared-workspace-shapes": 130}),
    "transitions-dispatch-manager": (175, {"declared-transitions": 131, "task-dispatch-and-flow": 177}),
    "templates-dispatcher": (133, {"organisation-templates": 134, "software-development-template": 135}),
    # The lane and project board are one issue, so this lane reads #174 and #1237 only.
    "workspace-practices-dispatcher": (1237, {"workspace-operating-practices": 1237}),
}
PROJECTS = tuple(slug for _, projects in LANES.values() for slug in projects)


def read_boards(before):
    # One live GraphQL read for the normal case. Use the URL to avoid
    # truncating comment IDs to a GraphQL Int.
    fields = []
    for board, cursor in before.items():
        fields.append(f"""b{board}: issue(number:{board}) {{
            number state comments(last:50, before:{json.dumps(cursor)}) {{
                nodes {{ url }} pageInfo {{ hasPreviousPage startCursor }}
            }}
        }}""")
    query = '{repository(owner:"banodoco",name:"otto"){' + " ".join(fields) + "}}"
    response = subprocess.run(
        ["gh", "api", "--hostname", "github.com", "graphql", "-f", "query=" + query],
        capture_output=True, text=True, timeout=20)
    if response.returncode:
        raise ValueError("GitHub board read failed")
    result = json.loads(response.stdout)
    if not isinstance(result, dict) or result.get("errors"):
        raise ValueError("incomplete GitHub board read")
    return result["data"]["repository"]


def unread(seen):
    """Walk back to the exact comment on each board, never infer from ID order."""
    before = dict.fromkeys(seen)
    missing = {board: [] for board in seen}
    for _ in range(50):  # GitHub issues hold at most 2,500 comments.
        batch = read_boards(before)
        for board in list(before):
            issue = batch[f"b{board}"]
            if issue["number"] != board or issue["state"] != "OPEN":
                raise ValueError(f"wrong or closed board #{board}")
            comments = issue["comments"]
            urls = [node["url"] for node in comments["nodes"]]
            prefix = f"https://github.com/banodoco/otto/issues/{board}#issuecomment-"
            if not urls or any(not re.fullmatch(re.escape(prefix) + "[1-9][0-9]*", u)
                               for u in urls):
                raise ValueError(f"missing or invalid comments on #{board}")
            marker = prefix + seen[board]
            if marker in urls:
                missing[board][:0] = urls[urls.index(marker) + 1:]
                del before[board]
            else:
                missing[board][:0] = urls
                page = comments["pageInfo"]
                cursor = page["startCursor"]
                if (page["hasPreviousPage"] is not True or not isinstance(cursor, str)
                        or not cursor or cursor == before[board]):
                    raise ValueError(f"cannot locate last read comment {marker}")
                before[board] = cursor
        if not before:
            return {k: v for k, v in missing.items() if v}
    raise ValueError("board history exceeded the issue segment")


def next_step(args):
    source = review_budget.git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}")
    # The manifest, read from fetched origin/main, declares each pack's stops.
    spec = review_budget.manifest_for(source).get(args.project)
    if spec is None:
        raise ValueError("project declares no review stops in scripts/review-stops.toml")
    stop = args.row in spec["stops"]
    if args.operation == "review" and not stop:
        raise ValueError("no per-card review, use dispatcher inspection and focused proof")
    if stop and args.operation in ("launch", "resume"):
        raise ValueError("no direct reviewer launch or resume, use the declared review procedure")
    directory = f"{source}:dev/projects/{args.project}"
    tasks = review_budget.git("show", directory + "/tasks.md")
    if stop:
        inputs = review_budget.git("show", directory + "/inputs.md")
        # A counted pack records its round in its own cells. Any other pack also
        # records consumed rounds on its task event ref in this trusted checkout.
        reviews = review_budget.NO_REVIEWS if spec["counters"] else review_budget.recorded_reviews(
            args.project, review_budget.git("rev-parse", "--path-format=absolute", "--git-common-dir"))
        used, limit = review_budget.parse(inputs, tasks, spec, reviews)[args.row]
        if args.operation == "review":
            if used >= limit:
                raise ValueError("declared review already consumed")
            review_budget.require_ready(tasks, args.row, spec, reviews)
            return "Confirm GO and independence. Only review_budget.py start with launch=true permits one reviewer."
        return "Verify the recorded verdict with review_budget.py verify before promoting the report."
    rows = re.findall(r"^\|[ ]*([^\s|]+)[ ]+[^|\n]*\|[ ]*[NSX]\b[^|\n]*\|", tasks, re.M)
    if rows.count(args.row) != 1:
        raise ValueError("expected one ordinary task in the selected project on fetched origin/main")
    return "Continue only the named ordinary action under existing authority. No reviewer."


def checkpoint(args):
    if args.role not in LANES:
        raise ValueError("no live board mapping for this dispatcher")
    lane, projects = LANES[args.role]
    if args.project not in projects:
        raise ValueError("project outside the assigned lane")
    boards = {174, lane, projects[args.project]}
    seen = {}
    for pair in args.seen:
        if not re.fullmatch(r"[1-9][0-9]*=[1-9][0-9]*", pair):
            raise ValueError("expected BOARD=COMMENT_ID")
        number, comment = pair.split("=")
        if int(number) in seen:
            raise ValueError(f"duplicate last-read ID for #{number}")
        seen[int(number)] = comment
    if seen.keys() != boards:
        raise ValueError(f"expected exactly one last-read ID for each of {sorted(boards)}")
    check = argparse.Namespace(**vars(args), action="check")
    dispatcher_guard.guard(check)
    missing = unread(seen)
    if missing:
        return {"current": False, "unread": missing,
                "next": "Read the linked updates, reconcile instructions and rerun. No reviewer launch."}
    instruction = next_step(args)
    dispatcher_guard.guard(check)  # process or generation may have changed during the read
    return {"current": True, "seen": seen, "next": instruction}


def inspect_fleet(argv):
    if __package__:
        from . import fleet_tasks
    else:
        import fleet_tasks
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("role", choices=(fleet_tasks.ROLE,))
    parser.add_argument("operation", choices=("inspect",))
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--row", required=True)
    args = parser.parse_args(argv)
    result = dict(operation="inspect", current=False, review_launch=False, role=args.role,
                  project=args.project, row=args.row,
                  next="Plan only. No live binding, reservation, review or launch is authorized.")
    try:
        cards = fleet_tasks.inventory(args.repo)
        card = next((c for c in cards if (c["project"], c["task"]) == (args.project, args.row)), None)
        if card is None:
            raise ValueError("no such fleet project and task pair")
        result.update(card)
    except (OSError, ValueError) as exc:
        result["error"] = str(exc)
    print(json.dumps(result))
    return int("error" in result)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) >= 2 and argv[1] == "inspect":
        return inspect_fleet(argv)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("role", choices=dispatcher_guard.ROLES)
    parser.add_argument("operation", choices=("launch", "resume", "promote", "review"))
    parser.add_argument("--project", choices=PROJECTS, required=True)
    parser.add_argument("--row", required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--session", type=dispatcher_guard.session_id, required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--generation", type=int, required=True)
    parser.add_argument("--seen", nargs="+", required=True, metavar="BOARD=ID")
    args = parser.parse_args(argv)
    try:
        result = checkpoint(args)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError) as exc:
        result = {"current": False, "error": str(exc),
                  "next": "Stop this action. Recheck the binding, board reads and task rules. Local tests may continue."}
    print(json.dumps({**result, "review_launch": False, "operation": args.operation,
                      "role": args.role, "generation": args.generation,
                      "project": args.project, "row": args.row}))
    return 0 if result["current"] else 1


if __name__ == "__main__":
    sys.exit(main())
