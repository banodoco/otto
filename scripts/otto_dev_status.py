"""Read-only comparison of current Otto dev task rows with a bounded board window."""

import json
from pathlib import Path
import re
import subprocess

from otto.config import load_workspace
from otto.dispatch_preview import preview
from scripts.lane_checkpoint import LANES
from scripts.otto_dev_watch import summarize


_SCOPES = {175: ("dispatch-mechanism", "transitions-and-dispatch"),
           176: ("dispatch-mechanism", "boards-and-hosts"),
           133: ("organisations", "templates"),
           422: ("managed-workers", "fleet-operations")}


def _read(coord, numbers):
    fields = " ".join(
        f"b{n}:issue(number:{n})" +
        "{number state comments(last:50){nodes{url createdAt updatedAt body} pageInfo{hasPreviousPage}}}"
        for n in numbers)
    query = ('query {repository(owner:"banodoco",name:"otto"){ref(qualifiedName:"refs/heads/main")'
             '{target{oid}} ' + fields + '}}')
    raw = subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", "graphql", "-f", "query=" + query],
        cwd=coord, text=True, timeout=30)
    result = json.loads(raw)
    if result.get("errors"):
        raise ValueError("incomplete board window")
    repo = result["data"]["repository"]
    boards, truncated = {}, []
    for n in numbers:
        board = repo[f"b{n}"]
        if not board or board["number"] != n or board["state"] != "OPEN":
            raise ValueError(f"unavailable board #{n}")
        rows = board["comments"]["nodes"]
        prefix = f"https://github.com/banodoco/otto/issues/{n}#issuecomment-"
        if not rows or any(not re.fullmatch(prefix + r"[1-9][0-9]*", row["url"]) for row in rows):
            raise ValueError(f"incomplete receipts on #{n}")
        boards[n] = rows
        if board["comments"]["pageInfo"]["hasPreviousPage"]:
            truncated.append(n)
    return repo["ref"]["target"]["oid"], boards, truncated


def _check(coord, main):
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args],
                                       cwd=coord, text=True, timeout=20).strip()
    if git("rev-parse", "HEAD") != main or git("status", "--porcelain", "--", "dev/"):
        raise ValueError("reconcile workspace against current main")


def _missed(boards, role):
    """Match an explicitly repeated obstacle to an earlier direct reply."""
    requests, replies, flags = set(), {}, []
    entries = (event for rows in boards.values() for event in rows)
    for event in sorted(entries, key=lambda e: e["createdAt"]):
        header, _, text = event["body"].partition("\n\n")
        fields = re.findall(r"^([a-z_]+): *([^\n]*)$", header, re.M)
        h = dict(fields)
        if (len(h) != len(fields) or h.get("run") != "otto-organisations-2026-12"
                or event["createdAt"] != event["updatedAt"]):
            continue
        url, parent = event["url"], h.get("reply_to")
        if h.get("from") == role:
            requests.add(url)
            for line in text.splitlines():
                if not re.search(r"\b(still open|no .*reply|unanswered|undesignated|obstacle)\b", line, re.I):
                    continue
                ids = set(re.findall(r"\b[0-9]+\b", line))
                for request, reply in replies.items():
                    if request.rsplit("-", 1)[1] in ids:
                        flags.append(dict(request=request, reply=reply, revisit=url))
        elif (h.get("from") == "otto-lead" and parent in requests
              and role in re.split(r"[,;\s]+", h.get("to", ""))):
            replies[parent] = url
    return flags


def observe(coord: Path, role: str, *, handoffs=()):
    """Return observation hints, never launch authority, read cursors or an empty-worker claim."""
    lane_board, projects = LANES[role]
    release, lane = _SCOPES[lane_board]
    main, boards, truncated = _read(coord, [174, lane_board, *projects.values()])
    _check(coord, main)
    tasks = preview(load_workspace(coord / "dev"), lane="lane:" + lane,
                    release="release:" + release)["tasks"]
    _check(coord, main)
    if {t["task"][5:].split("/")[0] for t in tasks} != set(projects):
        raise ValueError("lane membership differs from the board binding")
    opened = {t["task"] for t in tasks if not t["progress"].startswith("[x]")}
    latest, grants, missing = {}, {}, []
    for project, board in projects.items():
        for hint in summarize(boards[board], role=role, project=project):
            task = hint["task"]
            if hint["missing_task"]:
                missing.append(hint["url"])
            if task not in opened or hint["activity"] == "unknown":
                continue
            if hint["kind"] == "GO":
                grants[task] = hint["url"]
                # A scope amendment cannot clear a prior holder's blocked report.
                if task in latest and latest[task]["kind"] != "GO":
                    continue
            if (hint["kind"] == "ACK" and hint["go"]
                    and hint["go"] == grants.get(task)):
                del grants[task]
            latest[task] = hint
    # Parked preparations stay open in the task table. Match both receipts
    # to a proved release in this journal. Never infer closure from board prose
    # or hide a later grant, unrelated reservation or blocked report.
    for row in handoffs:
        task = row["task"]
        hint = latest.get(task)
        if (row["phase"] != "closed" or not row["head"] or not hint
                or hint["kind"] != "RESERVE" or not hint["go"]):
            continue
        board = projects[task.split("/")[0][5:]]
        prefix = f"https://github.com/banodoco/otto/issues/{board}#issuecomment-"
        if (not re.fullmatch(re.escape(prefix) + r"[1-9][0-9]*", row["recovery"] or "")
                or not re.fullmatch(r"reserve-[1-9][0-9]*", row["allocation"])
                or not re.fullmatch(r"go-[1-9][0-9]*", row["operation"])
                or hint["url"] != prefix + row["allocation"].removeprefix("reserve-")
                or hint["go"] != prefix + row["operation"].removeprefix("go-")
                or grants.get(task, hint["go"]) != hint["go"]):
            continue
        grants.pop(task, None)
        latest[task] = dict(hint, activity="proved-and-released", action="retain",
                            reason="task-still-open", release=row["recovery"], head=row["head"])
    return dict(mode="observation-only", role=role, lane=lane, main=main,
                checked=len(tasks)-len(opened), total=len(tasks), open_tasks=sorted(opened),
                tips={str(n): rows[-1]["url"] for n, rows in boards.items()},
                truncated_boards=truncated, latest=latest, missing_task=missing,
                unanswered_go=grants, possible_missed_replies=_missed(boards, role))
