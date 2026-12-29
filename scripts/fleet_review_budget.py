"""Trusted Fleet review adapter for otto.packs.delivery.dispatch_review. No standalone start command.

Use the clean, fetched Otto coordinator for every call. The supervising parent
checks the live GO, actual independent session, exact ranges (including Astrid),
capacity and the read-only transport before reservation and again before send.
Only the returned start_review receipt may be used for the verdict.
"""
from pathlib import Path
import re

from otto.packs.delivery import dispatch_review
from otto.managed_models import assignment, load_profile
from . import fleet_operations as fleet
from . import review_budget as budget

ALLOCATION = "90f4f17c185a1d01c3f45a7951096f721bd8dc52"  # #421
QUALIFICATION = "fleet-qualification"
OTTO = "banodoco/otto"
ASTRID = "banodoco/astrid-dev"


def _reviewer_binding(profile):
    """The workspace's declared independent, read-only review route."""
    route = profile["defaults_by_role"].get("reviewer")
    binding = assignment(profile, kind="review", route=None)
    if (not route or binding.get("role") != route
            or not binding.get("read_only") or not binding.get("independent")):
        raise ValueError("unknown Fleet review profile")
    return binding


def _declaration(text):
    rows = [line for line in text.splitlines() if line.startswith("**Review rounds:**")]
    if len(rows) != 1:
        raise ValueError("expected one Fleet review declaration")
    return rows[0]


def bindings():
    """Read policy from the trusted coordinator, never from a proposed change."""
    source = budget.git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}")
    root = Path(budget.git("rev-parse", "--show-toplevel"))
    if (budget.git("rev-parse", "HEAD") != source or
            budget.git("status", "--porcelain", "--", "dev")):
        raise ValueError("refresh the clean coordinator before review")
    budget.git("merge-base", "--is-ancestor", ALLOCATION, source)
    cards = fleet.plan(root)
    profile = load_profile(root / "dev")
    reviewer = _reviewer_binding(profile)
    stops = {}
    for key, card in cards.items():
        if card["kind"] != "review":
            continue
        project, row = card["project"], card["task"]
        path = f"dev/projects/{project}/inputs.md"
        policy = _declaration(budget.git("show", f"{ALLOCATION}:{path}"))
        if _declaration(budget.git("show", f"{source}:{path}")) != policy:
            raise ValueError(f"review allocation changed for {project}")
        binding = fleet.requested(profile, card)
        if binding != reviewer or card["route"] != "N" or (project, row) in stops:
            raise ValueError("unexpected or ambiguous reviewer binding")
        stops[project, row] = dict(binding=binding, source=source, done=card["done"],
                                   consumed=card["review_consumed"],
                                   waiting=fleet.pending(cards, key), limit=1)
    if len(stops) != 8:
        raise ValueError("expected the eight declared Fleet stops")
    return stops


def _authority(request):
    project, row = request["project"], request["row"]
    stop = bindings().get((project, row))
    # ``consumed`` is the round's own budget: a spent round may never open a
    # second review, whether it ended in ACCEPT, in an open HOLD or in a pack
    # that cleared its remediation. ``waiting`` is separate and refuses a review
    # whose own dependencies are still unreleased.
    if not stop or stop["consumed"] or stop["waiting"]:
        raise ValueError("missing, consumed or blocked Fleet review")
    ref = f"refs/remotes/origin/project/{project}"
    tip = budget.git("rev-parse", "--verify", ref + "^{commit}")
    if request["head"] != tip or request["base"] == tip:
        raise ValueError("expected the exact nonempty project range")
    budget.git("merge-base", "--is-ancestor", request["base"], tip)
    return stop["source"]


def _record(action, payload, evidence):
    """Use the existing transaction and reviewer uniqueness across all lanes."""
    stop = (payload["project"], payload["row"])
    if stop not in bindings():
        raise ValueError("expected a Fleet review stop")
    request = dict(payload)
    ranges = request.pop("ranges", None)
    if request["project"] == QUALIFICATION:
        if (not isinstance(ranges, list) or len(ranges) != 2 or
                {r["repository"] for r in ranges} != {OTTO, ASTRID}):
            raise ValueError("joined qualification requires both repository ranges")
        refs = {r["repository"]: (r["base"], r["head"]) for r in ranges}
        request["base"], request["head"] = refs[OTTO]
        astrid = refs[ASTRID]
        if astrid[0] == astrid[1] or not all(re.fullmatch("[0-9a-f]{40}", s) for s in astrid):
            raise ValueError("expected an exact Astrid range")
    elif ranges is not None:
        raise ValueError("only joined qualification uses two repositories")

    def transact(db, op, fields, proof):
        result = budget._record(db, op, fields, proof, check=_authority)
        if ranges is not None:
            if result["launch"]:
                db.execute("""CREATE TABLE IF NOT EXISTS fleet_astrid_ranges (
                    receipt TEXT PRIMARY KEY, base TEXT NOT NULL, head TEXT NOT NULL)""")
                db.execute("INSERT INTO fleet_astrid_ranges VALUES (?, ?, ?)",
                           (result["receipt"], *astrid))
            saved = db.execute("SELECT base, head FROM fleet_astrid_ranges WHERE receipt=?",
                               (result["receipt"],)).fetchone()
            if saved != astrid:
                raise ValueError("different Astrid range for this round")
            del result["base"], result["head"]
            result["ranges"] = ranges
        return result

    return budget._apply(action, request, evidence, transact)


def _checked(authorize):
    """Require a live observation from the trusted supervisor on every authorization."""
    def check(request):
        session, observed, authors = authorize(request)
        stop = bindings().get((request.project, request.row))
        if not stop or session != request.reviewer or observed != stop["binding"]:
            raise ValueError("reviewer identity or read-only route mismatch")
        return authors
    return check


def start(request, *, authorize, launch):
    """After GO, capacity and range checks, authorize returns session, binding, authors."""
    return dispatch_review.start_review(request, authorize=_checked(authorize), record=_record, launch=launch)


def verdict(request, receipt, *, authorize, read_report):
    return dispatch_review.record_verdict(request, receipt, authorize=_checked(authorize),
                                          record=_record, read_report=read_report)
