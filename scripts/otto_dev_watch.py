"""Read-only project board hints. These reports never establish live custody."""

import re

from otto.dispatch_recovery import recovery_advice
from scripts.otto_dev_grant import _ORCHESTRATORS


_TASK = r"(?:[A-Z]+[0-9]*[.-][A-Z]?[0-9]+[a-z]?[0-9]*(?:\.[0-9]+)*|RS1|R)"
_BLOCK = re.compile(rf"^({_TASK}) (?:author )?BLOCKED\b")


def summarize(entries, *, role, project):
    """Observe one chronological window. Never infer release or liveness from text."""
    # Interim issuers can have a different role name (Fleet, #422).
    # Follow the same mapping as verify_grant, without granting authority here.
    if role not in _ORCHESTRATORS:
        return []
    orchestrator, _ = _ORCHESTRATORS[role]
    grants, holders, results = {}, {}, []
    for event in entries:
        header, _, text = event["body"].partition("\n\n")
        fields = re.findall(r"^([a-z_]+): *([^\n]*)$", header, re.M)
        h = dict(fields)
        if (len(fields) != len(h) or h.get("run") != "otto-organisations-2026-12"
                or not h.get("from_session") or event["updatedAt"] != event["createdAt"]):
            continue
        kind, url = h.get("type"), event["url"]
        if kind == "GO":
            if h.get("from") != orchestrator or h.get("to") != role:
                continue
        elif (kind not in ("RESERVE", "ACK", "STARTED", "STATUS", "BLOCKED")
              or h.get("from") != role or h.get("to") != orchestrator):
            continue

        label = h.get("task")
        task = label if label and re.fullmatch(_TASK, label) else None
        title = text.strip().lstrip("*").split("\n", 1)[0]
        block = _BLOCK.match(title)
        go = h.get("reply_to") if kind != "GO" else None
        linked = grants.get(go)
        tentative = False
        if linked and not label:
            task = linked
        if block and not label and not linked:
            task, tentative = block[1], True
        if (linked and task != linked) or (block and task != block[1]):
            task = None
        if kind == "GO" and task:
            grants[url] = task

        activity = "unknown"
        if task:
            if kind == "GO":
                activity = "go"
            elif kind == "RESERVE":
                activity = "reserved"
            elif kind == "BLOCKED" or (kind == "STATUS" and block):
                activity = "blocked"
            elif kind in ("ACK", "STARTED"):
                ack = re.match(rf"^(?:ACK )?{re.escape(task)} (resumed|launched|started)\b", title)
                if ack:
                    activity = "resume-reported" if ack[1] == "resumed" else "start-reported"
                    if linked:
                        chat = re.search(r"https://chatgpt\.com/c/([a-z0-9-]+)", text)
                        holders[task] = h.get("holder") or (chat[1] if chat else None)

        # A reported chat can direct inspection. It cannot verify current execution.
        advice = recovery_advice(holder=holders.get(task), liveness="unknown",
                                 missed_opportunities=None, blocked=activity == "blocked",
                                 review=task in ("RS1", "R"))
        results.append(dict(task=f"task:{project}/{task}" if task else None,
                            kind=kind, activity=activity, url=url, at=event["createdAt"],
                            go=go if linked and task == linked else None, missing_task=not label,
                            tentative=tentative, action=advice.action, reason=advice.reason))
    return results
