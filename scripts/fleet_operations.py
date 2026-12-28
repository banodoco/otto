"""Plan the Fleet Operations queue. The workspace controller owns all effects."""
from __future__ import annotations

import argparse
from collections import Counter
from graphlib import TopologicalSorter
import hashlib
import json
from pathlib import Path
import tomllib

if __package__:
    from .fleet_tasks import BRIEF, LANE, ROLE, inventory
else:
    from fleet_tasks import BRIEF, LANE, ROLE, inventory

from otto.managed_models import assignment, instructions, load_profile

ROOT = Path(__file__).resolve().parents[1]
SCOPE = f"lane:{LANE}"
PREFLIGHT = "task:fleet-qualification/FQ-0"
TRIAL = "task:fleet-qualification/FQ-5"
REPORT = "task:fleet-qualification/FQ-3a"

# Extra edges from the brief's Projects and joins table. A review is always
# qualified by its project. Project-local dependencies come from tasks.md.
JOINS = {
    "FQ-1a": "WS-2 GH-2",
    "FQ-1b": "WS-3a LB-3 SR-1a SR-2",
    "FQ-1c": "SR-3 SR-4 RT-3",
    "FQ-2": "managed-worker-startup/R session-log-backup/R session-history-and-recovery/R",
    "FQ-3": "shared-github-reads/R RT-3",
    "FQ-4": "aws-worker-environment/R managed-worker-retirement/R",
    "LB-2": "RS1",
    "SR-1a": "LB-2 WS-3a",
    "SR-2": "RS1 LB-3",
    "SR-3": "LB-4 WS-2 GH-2",
    "SR-4": "GH-2",
    "RT-2": "WS-3",
    "RT-3": "GH-2 SR-2 LB-3",
    "RT-4": "AW-3",
    "AW-2": "FQ-1",
    "AW-3": "RS1",
    "AW-4": "RT-3",
}


def plan(repo=ROOT):
    rows = inventory(repo)
    cards, names = {}, {}
    for row in rows:
        key = f"task:{row['project']}/{row['task']}"
        if key in cards:
            raise ValueError(f"duplicate task {key}")
        cards[key] = row
        alias = key[5:] if row["task"] == "R" else row["task"]
        if alias in names:
            raise ValueError(f"ambiguous join key {alias}")
        names[alias] = key
    edges = {key: {f"task:{row['project']}/{dep}" for dep in row["depends_on"]}
             for key, row in cards.items()}
    for child, parents in JOINS.items():
        edges[names[child]].update(names[name] for name in parents.split())
    for key in cards:
        if key != PREFLIGHT and not edges[key]:
            edges[key].add(PREFLIGHT)
    if set().union(*edges.values()) - cards.keys():
        raise ValueError("unknown prerequisite")
    order = tuple(TopologicalSorter(edges).static_order())
    leaves = set(cards) - set().union(*edges.values())
    if leaves != {TRIAL, REPORT} or edges[REPORT] != {names["FQ-2"]}:
        raise ValueError("unexpected terminal card or accounting dependency")
    for key in order:
        cards[key]["dependencies"] = sorted(edges[key])
        if cards[key]["done"] and any(not cards[d]["done"] for d in edges[key]):
            raise ValueError(f"completed card with unmet prerequisites: {key}")
    return cards


def pending(cards, key, *, rehearsal=False):
    """``key``'s dependencies that are not released, so ``key`` cannot start.

    ``done`` is dependency satisfaction, not the review round's budget: a review
    that ended in an open HOLD spends its round without releasing anyone, so it
    stays here and blocks every ordinary successor until it is accepted or the
    pack explicitly clears it.
    """
    return [dep for dep in cards[key]["dependencies"]
            if not cards[dep]["done"] and not (rehearsal and dep == PREFLIGHT)]


def requested(profile, card):
    """The requested binding for one row, resolved from the workspace routing file.

    A review row's route column names the route that gathered the evidence; the
    verdict itself binds the profile's review route, which is the one the
    profile marks read-only.
    """
    route = None if card["kind"] == "review" else card["route"]
    return assignment(profile, kind=card["kind"], route=route)


def brief(cards, key, *, rehearsal=False, profile=None):
    card = cards[key]
    if card["kind"] != "worker" or card["done"] or pending(cards, key, rehearsal=rehearsal):
        raise ValueError("only an open worker card with satisfied planning dependencies can be previewed")
    if profile is None:
        profile = load_profile(ROOT / "dev")
    request = requested(profile, card)
    guidance = ("Justify a route above the default against one specific hard problem. "
                "Delegate independent work within the parent grant, using the route the "
                "binding names. Record parent and child session IDs, observed models, "
                "fallback and evidence. Keep integration with the parent.")
    text = "\n".join(("DRAFT ONLY. No reservation or permission to start.", key,
                      card["title"], f"Route: {card['route']}", instructions(request, routing=profile), f"Scope: {card['scope']}",
                      f"Proof: {card['proof']}", guidance,
                      "Before delivery bind the run, exact repository and base, allowed paths, "
                      "exclusions, branch, holder, generation, attempt, model, proof argv, limits "
                      "and return board. Stop on lost custody. Return READY-PROOF with remaining claims."))
    return {"requested": request, "text": text, "draft_sha256": hashlib.sha256(text.encode()).hexdigest()}


def snapshot(repo=ROOT, *, rehearsal=False, task=None):
    cards = plan(repo)
    profile = load_profile(repo / "dev")
    config = tomllib.loads((repo / "dev/otto.toml").read_text())
    release = (repo / "dev/releases/managed-workers.md").read_text()
    lane = (repo / BRIEF).read_text()
    holds = []
    if "**Status:** queued" in lane or "**Status:** queued" in release:
        holds.append("release or lane queued")
    if "dispatch" not in config:
        holds.append("no workspace dispatch declaration")
    if not cards[PREFLIGHT]["done"]:
        holds.append("lead preflight FQ-0 open")
    for field in ("Release lead", "Orchestrator", "Dispatcher"):
        if f"**{field}:** Unassigned" in (release if field == "Release lead" else lane):
            holds.append(f"{field} unassigned")
    status = {}
    for key, card in cards.items():
        missing = pending(cards, key, rehearsal=rehearsal)
        status[key] = dict(kind=card["kind"], route=card["route"], done=card["done"],
                           review_consumed=card["review_consumed"],
                           waiting_for=missing, dependencies=card["dependencies"],
                           requested=requested(profile, card))
    result = dict(scope=SCOPE, managed_profile=profile["name"], dispatcher=ROLE, mode="rehearsal" if rehearsal else "inspection",
                  simulated=[PREFLIGHT] if rehearsal and not cards[PREFLIGHT]["done"] else [],
                  live_authority=False, holds=holds,
                  project_count=len({r["project"] for r in cards.values()}),
                  counts=dict(Counter(r["kind"] for r in cards.values())),
                  worker_routes=dict(Counter(r["route"] for r in cards.values() if r["kind"] == "worker")),
                  worker_candidates=[k for k, v in status.items() if v["kind"] == "worker"
                                     and not v["done"] and not v["waiting_for"]],
                  cards=status)
    if task:
        result["brief"] = brief(cards, task, rehearsal=rehearsal, profile=profile)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rehearse", action="store_true", help="simulate FQ-0 only, with no grants")
    parser.add_argument("--brief", metavar="task:PROJECT/ID", help="render a private draft")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        data = snapshot(rehearsal=args.rehearse, task=args.brief)
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(data, indent=2, sort_keys=True))
    else:
        print(f"{data['mode']} only | {data['project_count']} projects | {len(data['cards'])} cards")
        print("Requested profile:", data["managed_profile"])
        print("Kinds", data["counts"], "worker routes", data["worker_routes"])
        print("No live authority. Holds:", ", ".join(data["holds"]) or "check the active controller")
        print("Simulated:", data["simulated"])
        print("Dependency candidates:", *data["worker_candidates"])
        if args.brief:
            print(data["brief"]["text"])


if __name__ == "__main__":
    main()
