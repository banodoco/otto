"""R1.3 board evidence and cutover inventory: R1.2's five-property comparison re-run
with captured board evidence in place of the empty board, plus a card-by-card
inventory of every card in flight in the live-and-readable plans.

Usage: python r1-3-board.py <astrid-checkout> <out.json>
Run from the DT-5 trial folder with the trial interpreter, as r1-2-state.py is:
imports the trial's otto_dev from the working directory and DT-M1's row helpers
from this folder. Every board call is a GET answered by a local `gh api` read;
any non-GET raises before it is sent, and /user is answered locally. Nothing is
written to Astrid or to any board. The output records the snapshot identity:
capture-start UTC time, the Astrid checkout commit, the trial reader's commit
(the working folder's HEAD), and for every board read its issue number and
title with each comment's id, created_at and body SHA-256.

Definitions are R1.2's (see r1-2-state.py), with exactly two changes from it:
the new reader's holder and board closures come from the captured snapshot
posts (_dev_holder_states / _dev_board_closures over those posts, instead of
an empty board), and a card the board shows closed counts closed on the new
side. Everything else — population (R1.1 live-and-readable cards), retired
facts, dependency evaluation, next-action and eligibility derivations, and
the disposition kinds for differences — is unchanged from R1.2.

Cutover inventory: every population card the new reader does not close,
listed with its snapshot holder, its unmet dependencies on both sides, its
next action, and one disposition: closes as is (records already show the work
complete in a closed-form bucket but the row is not closed), resumes under
its recorded holder (snapshot holder present), needs a holder assigned (no
snapshot holder, dependencies satisfied), or needs its records normalised
first (dependencies unsatisfied, or the card is undeterminable by the new
reader). Cards the new reader cannot determine are included with that last
disposition and named as undeterminable.
"""
import hashlib
import json
import re
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote_plus

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")
import otto_dev  # noqa: E402  the trial's script, at its own commit
import otto.effects  # noqa: E402
from otto.config import load_workspace  # noqa: E402

_HERE = Path(__file__).resolve().parent
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location(
    "dt_m1_inventory", _HERE / "dt-m1-inventory.py")
_inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_inv)
split_row, is_separator = _inv.split_row, _inv.is_separator
task_cell_id, classify = _inv.task_cell_id, _inv.classify
HOLDER_RE = _inv.HOLDER
CARD_FIRST_CELLS = _inv.CARD_FIRST_CELLS
REVIEW_ID_RE = re.compile(r"^(?:R\d+-\d+-)?(?:RS\d+[a-z]?|R)$")

CALLS = []
CAPTURED_COMMENTS = {}
CAPTURED_ISSUES = {}
_LOCK = threading.Lock()


def gh_get(method, endpoint, payload=None, *, credentials=None):
    """Read-only board transport: every call is a GET via `gh api`; a non-GET
    raises before anything is sent. /user is answered locally (no network)."""
    if method != "GET":
        raise ValueError(f"non-GET refused before sending: {method} {endpoint}")
    if endpoint == "/user":
        return {"login": "local-inventory"}
    with _LOCK:
        CALLS.append(endpoint)
    out = subprocess.run(["gh", "api", "--hostname", "github.com", endpoint],
                         capture_output=True, text=True, timeout=90)
    if out.returncode:
        raise RuntimeError(f"gh api {endpoint} failed: {out.stderr.strip()[:200]}")
    data = json.loads(out.stdout)
    m = re.fullmatch(r"/repos/[^/]+/[^/]+/issues/(\d+)/comments(?:\?.*)?", endpoint)
    if m and isinstance(data, list):
        with _LOCK:
            CAPTURED_COMMENTS.setdefault(int(m.group(1)), []).extend(data)
    m2 = re.fullmatch(r"/repos/[^/]+/[^/]+/issues/(\d+)", endpoint)
    if m2 and isinstance(data, dict):
        with _LOCK:
            CAPTURED_ISSUES[int(m2.group(1))] = data
    return data


otto.effects._api = gh_get
otto_dev._DEV_API_CREDENTIALS = None

root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
inventory = json.loads((_HERE / "r1-1-inventory.json").read_text(encoding="utf-8"))
workspace = load_workspace(root, validate_registrations=False)
SNAPSHOT_STARTED = datetime.now(timezone.utc).isoformat()
TRIAL_COMMIT = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip()
ASTRID_COMMIT = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                               capture_output=True, text=True).stdout.strip()


def args(plan, card, session):
    values = dict(otto_dev._DEV_DECLARED_DEFAULTS)
    values.update({"plan": plan, "card": card, "holder": session, "session": session})
    return SimpleNamespace(**values)


def recorded_session(plan):
    try:
        ctx = otto_dev._dev_context(workspace, args(plan, "x", "x"))
    except Exception:
        return None
    for role in ("manager", "deployer"):
        try:
            ids = list(otto_dev._dev_role_ids(workspace, ctx, role))
        except Exception:
            continue
        if ids:
            return ids[0]
    return None


def plan_rows(folder):
    path = folder / "tasks.md"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    rows = []
    i = 0
    while i < len(lines) - 1:
        if not lines[i].startswith("|") or not is_separator(split_row(lines[i + 1])):
            i += 1
            continue
        header = split_row(lines[i])
        j = i + 2
        if header and header[0] in CARD_FIRST_CELLS and header[-1] == "Progress":
            while j < len(lines) and lines[j].startswith("|"):
                cells = split_row(lines[j])
                if len(cells) == len(header) and any(cells):
                    task_id = task_cell_id(cells[0]) or ""
                    if task_id:
                        dep_i = header.index("Depends on") if "Depends on" in header else -1
                        rows.append((task_id, cells[header.index("Progress")],
                                     cells[dep_i] if dep_i >= 0 else ""))
                j += 1
        i = j if j > i + 1 else i + 1
    return rows


def capture_board(ctx, number):
    """(board_dict_or_None, resolution, shape) for one live plan's board.

    The trial reader's own canonical resolution first (`_dev_board`: one GET
    when the plan records a board reference, its title list otherwise); on its
    refusal, the recorded reference fetched directly; otherwise an exact-title
    search. Every transport call is a logged GET.
    """
    canonical_error = None
    try:
        board = otto_dev._dev_board(ctx)
        return board, "canonical", None
    except Exception as exc:
        canonical_error = f"{type(exc).__name__}: {exc}"[:200]
    ref = None
    try:
        ref = otto_dev._dev_board_reference(ctx)
    except Exception:
        ref = None
    if ref is not None:
        try:
            issue = gh_get("GET", f"/repos/{ctx.repository}/issues/{ref}")
        except Exception as exc:
            return None, "unresolved", f"recorded reference {ref} unreadable: {exc}"[:200]
        if isinstance(issue, dict) and "pull_request" not in issue:
            return issue, f"recorded-reference (canonical unresolved: {canonical_error})", None
        return None, "unresolved", f"recorded reference {ref} is not a readable issue"
    try:
        title = otto_dev._dev_board_title(ctx)
    except Exception as exc:
        return None, "unresolved", f"no recorded reference; canonical title unavailable: {exc}"[:200]
    titles = {title}
    if getattr(ctx, "lane", None):
        titles.add(f"board: release {ctx.release} plan {ctx.path.name.split(chr(45), 1)[0]}")
    found_items = []
    for t in sorted(titles):
        query = f"repo:{ctx.repository} in:title {quote_plus(chr(34) + t + chr(34))}"
        try:
            found = gh_get("GET", f"/search/issues?q={query}&per_page=5")
        except Exception as exc:
            return None, "unresolved", f"title search failed: {exc}"[:200]
        if isinstance(found, dict):
            found_items += [it for it in found.get("items", [])
                            if "pull_request" not in it and it.get("title") == t]
    if len(found_items) == 1:
        return found_items[0], "title-search", None
    return None, "unresolved", (
        f"no recorded reference and canonical unresolved ({canonical_error}); "
        f"exact-title search found {len(found_items)} match(es) for {sorted(titles)}")

def retired_deps(cell, known_local=()):
    text = cell.strip()
    if text in {"—", "-", ""} or text.casefold() == "none" or re.match(r"none\s*[;.,]", text, re.I):
        return [], [], []
    text = re.sub(r"\s*\([^()]*\)", "", text.replace("`", "").replace("**", ""))
    text = re.sub(r"\bPlan ([0-9]+)'s ", r"Plan \1 ", text)
    local, cross, whole_plans = [], [], []
    plan_ctx = None
    for group in text.split(";"):
        plan_ctx = None
        wm = re.fullmatch(r"\s*Plans? ([0-9]+(?:(?:,| and) [0-9]+)*)\s*\.?", group.strip())
        if wm:
            whole_plans += [int(n) for n in re.findall(r"[0-9]+", wm.group(1))]
            continue
        for clause in group.split(","):
            clause = " ".join(clause.split()).rstrip(".,;:")
            if not clause:
                continue
            m = re.fullmatch(r"Plan ([0-9]+) (\S+)", clause)
            if m:
                plan_ctx = int(m.group(1))
                cross.append((plan_ctx, m.group(2).rstrip(".,;:")))
                continue
            for tok in clause.split():
                tok = tok.rstrip(".,;:")
                if tok in known_local:
                    if plan_ctx is not None:
                        cross.append((plan_ctx, tok))
                    else:
                        local.append(tok)
    return local, cross, whole_plans


def main():
    all_rows = {}
    plan_status = {}
    for folder in sorted(p for p in (root / "plans").iterdir() if p.is_dir()):
        m = re.match(r"(\d+)", folder.name)
        if not m:
            continue
        number = int(m.group(1))
        sm = re.search(r"\*\*Status:\*\*\s*([A-Za-z]+)",
                       (folder / "plan.md").read_text(encoding="utf-8", errors="replace")) \
            if (folder / "plan.md").is_file() else None
        plan_status[number] = sm.group(1).lower() if sm else None
        for task_id, progress, dep_cell in plan_rows(folder):
            all_rows[(number, task_id)] = (progress, dep_cell)

    def retired_closed(progress):
        return progress.startswith("[x]")

    def deps_satisfied(get_closed, plan_no, dep_cell, known_local):
        local, cross, whole = retired_deps(dep_cell, known_local)
        for dep in local:
            if not get_closed(plan_no, dep):
                return False, dep
        for (pn, card) in cross:
            if not get_closed(pn, card):
                return False, f"Plan {pn} {card}"
        for pn in whole:
            if plan_status.get(pn) != "done":
                return False, f"Plan {pn}"
        return True, None

    retired_cache = {}

    def retired_facts(plan_no, task_id):
        key = (plan_no, task_id)
        if key in retired_cache:
            return retired_cache[key]
        progress, dep_cell = all_rows[key]
        closed = retired_closed(progress)
        hm = HOLDER_RE.search(progress)
        holder = hm.group(1) if hm else None
        known_local = {cid for (pn, cid) in all_rows if pn == plan_no}
        sat, unmet = (True, None) if closed else deps_satisfied(
            lambda pn, cid: retired_closed(all_rows[(pn, cid)][0]) if (pn, cid) in all_rows else False,
            plan_no, dep_cell, known_local)
        is_review = bool(REVIEW_ID_RE.fullmatch(task_id))
        facts = {
            "closed": closed,
            "holder": holder,
            "deps_satisfied": sat,
            "unmet": unmet,
            "next_action": "closed" if closed else (f"held:{holder}" if holder else
                                                    ("claimable" if sat else f"blocked:{unmet}")),
            "review_eligible": bool(is_review and not closed and sat),
        }
        retired_cache[key] = facts
        return facts

    # --- Snapshot capture: one board pass per live-and-readable plan. ---
    board_evidence = []
    snap = {}  # number -> {"posts": [...], "holders": {...}, "closures": {...}}
    live_plans = [p for p in inventory["plans"] if p["disposition"] == "live_readable"]
    for plan_rec in live_plans:
        number = plan_rec["number"]
        try:
            ctx0 = otto_dev._dev_context(workspace, args(str(number), "x", "x"))
        except Exception as exc:
            board_evidence.append({
                "plan": plan_rec["dir"], "number": number, "board_issue": None,
                "board_title": None, "resolution": "unresolved",
                "shape": f"context failed at capture: {type(exc).__name__}: {exc}"[:200],
                "comments": [],
            })
            snap[number] = {"posts": [], "holders": {}, "closures": {}}
            continue
        board, resolution, shape = capture_board(ctx0, number)
        posts = []
        if board is not None:
            try:
                posts = list(otto_dev._dev_board_posts(otto_dev._dev_comments(ctx0, board)))
            except Exception as exc:
                shape = f"comments unreadable: {type(exc).__name__}: {exc}"[:200]
                posts = []
        try:
            done_cards = otto_dev._dev_done_cards(ctx0)
        except Exception:
            done_cards = ()
        try:
            holders = otto_dev._dev_holder_states(posts, ctx0.number, set(), None,
                                                  done=done_cards) or {}
        except Exception:
            holders = {}
        try:
            closures = otto_dev._dev_board_closures(posts, ctx0.number) or {}
        except Exception:
            closures = {}
        snap[number] = {"posts": posts, "holders": holders, "closures": closures}
        raw_comments = CAPTURED_COMMENTS.get(board["number"], []) if board else []
        board_evidence.append({
            "plan": plan_rec["dir"],
            "number": number,
            "board_issue": board.get("number") if board else None,
            "board_title": board.get("title") if board else None,
            "resolution": resolution,
            "shape": shape,
            "comments": [
                {"id": c.get("id"), "created_at": c.get("created_at"),
                 "body_sha256": hashlib.sha256((c.get("body") or "").encode()).hexdigest()}
                for c in raw_comments
            ],
        })

    results = []
    cutover = []
    cutover_counts = {}
    per_property = {k: {"agree": 0, "differ": 0, "undetermined": 0}
                    for k in ("review_eligibility", "closed", "holder",
                              "dependency_satisfaction", "next_action")}
    diff_kinds = {}

    def record_diff(kind):
        diff_kinds[kind] = diff_kinds.get(kind, 0) + 1

    population = 0
    for plan_rec in live_plans:
        number = plan_rec["number"]
        session = recorded_session(str(number))
        try:
            ctx = otto_dev._dev_context(workspace, args(str(number), "x", session or "x"))
        except Exception as exc:
            ctx = None
            ctx_error = f"{type(exc).__name__}: {exc}"[:160]
        else:
            ctx_error = None
        ctx_rows = {r.task_id: r for r in ctx.rows} if ctx else {}
        raw_holders = snap.get(number, {}).get("holders", {})
        holders = {}
        if isinstance(raw_holders, dict):
            holders = raw_holders
        elif isinstance(raw_holders, list):
            for _e in raw_holders:
                if isinstance(_e, dict) and _e.get("card"):
                    holders[_e["card"]] = _e
        closures = snap.get(number, {}).get("closures", {})

        def closed_new_of(row):
            return bool(otto_dev._dev_closed(row, ctx)) or row.task_id in closures

        for inv_card in plan_rec["cards"]:
            task_id = inv_card["id"]
            population += 1
            key = (number, task_id)
            rec = {"plan": plan_rec["dir"], "number": number, "card": task_id}
            if key not in all_rows:
                rec["disposition_note"] = "not in retired record rows"
                results.append(rec)
                continue
            progress, dep_cell = all_rows[key]
            rf = retired_facts(number, task_id)
            if ctx is None or task_id not in ctx_rows:
                nf = None
                undet_reason = ctx_error or "card absent from trial reader rows"
            else:
                row = ctx_rows[task_id]
                closed_new = closed_new_of(row)
                h = holders.get(task_id) if isinstance(holders, dict) else None
                holder_new = h.get("holder") if isinstance(h, dict) else (str(h) if h else None)
                if closed_new:
                    sat_new, unmet_new = True, None
                else:
                    ext = []
                    try:
                        local_deps = otto_dev._dev_dependencies(ctx, row, cross_plan=ext)
                        unmet_new = None
                        for dep in local_deps:
                            dep_id = getattr(dep, "task_id", dep)
                            drow = ctx_rows.get(dep_id)
                            if drow is None or not closed_new_of(drow):
                                unmet_new = dep_id
                                break
                        sat_new = unmet_new is None
                    except Exception as exc:
                        sat_new, unmet_new = False, str(exc)[:120]
                nf = {
                    "closed": closed_new,
                    "holder": holder_new,
                    "deps_satisfied": sat_new,
                    "unmet": unmet_new,
                    "next_action": "closed" if closed_new else (
                        f"held:{holder_new}" if holder_new else
                        ("claimable" if sat_new else f"blocked:{unmet_new}")),
                    "review_eligible": bool(REVIEW_ID_RE.fullmatch(task_id)
                                            and not closed_new and sat_new),
                }
                undet_reason = None
            pairs = {
                "review_eligibility": (rf["review_eligible"], nf["review_eligible"] if nf else None),
                "closed": (rf["closed"], nf["closed"] if nf else None),
                "holder": (rf["holder"], nf["holder"] if nf else None),
                "dependency_satisfaction": (rf["deps_satisfied"], nf["deps_satisfied"] if nf else None),
                "next_action": (rf["next_action"], nf["next_action"] if nf else None),
            }
            rec["values"] = {k: {"retired": v[0], "new": v[1]} for k, v in pairs.items()}
            rec["unmet"] = {"retired": rf["unmet"], "new": (nf["unmet"] if nf else None)}
            rec["undetermined_reason"] = undet_reason
            diffs = []
            for prop, (rv, nv) in pairs.items():
                if nf is None:
                    per_property[prop]["undetermined"] += 1
                    per_property[prop]["differ"] += 1
                    diffs.append((prop, "undetermined"))
                elif rv == nv:
                    per_property[prop]["agree"] += 1
                else:
                    per_property[prop]["differ"] += 1
                    if prop == "holder" and nv is None and rv is not None:
                        kind = "explained: holder evidence bases differ (retired record text vs new reader board-derived, board empty locally)"
                    elif prop in ("dependency_satisfaction", "next_action"):
                        kind = "explained: propagation of the closed/holder difference above"
                    elif prop == "closed":
                        kind = "retired reader is wrong" if (nv and not rv) else "new reader is wrong"
                    else:
                        kind = "retired reader is wrong"
                    diffs.append((prop, kind))
                    record_diff(kind)
            root_kinds = [k for (pr, k) in diffs if pr in ("closed", "holder")]
            refined = []
            for prop, kind in diffs:
                if prop == "dependency_satisfaction" and nf and nf.get("unmet") and "cross-plan" in str(nf["unmet"]):
                    kind = "explained: cross-plan dependency judged by the trial reader's parser population (variant-header tables it does not reach), retired side from full text records"
                elif kind.startswith("explained: propagation") and root_kinds:
                    kind = root_kinds[0]
                refined.append({"property": prop, "disposition": kind})
            rec["differences"] = refined
            results.append(rec)
            # Cutover inventory: every population card the new reader does not close.
            if nf is None or not nf["closed"]:
                bucket = classify(number, task_id, progress)
                if nf is not None and nf["holder"]:
                    disp = "resumes_under_recorded_holder"
                elif bucket in {"proof-only", "landed-only", "merged-tool-base",
                                "merged-tool-with-also", "carried-closed-merged",
                                "carried-closed-landed"}:
                    disp = "closes_as_is"
                elif nf is not None and nf["deps_satisfied"]:
                    disp = "needs_holder_assigned"
                else:
                    disp = "needs_records_normalised_first"
                cutover_counts[disp] = cutover_counts.get(disp, 0) + 1
                cutover.append({
                    "plan": plan_rec["dir"], "number": number, "card": task_id,
                    "holder_new": nf["holder"] if nf else None,
                    "holder_retired": rf["holder"],
                    "unmet_new": nf["unmet"] if nf else undet_reason,
                    "unmet_retired": rf["unmet"],
                    "next_action_new": nf["next_action"] if nf else None,
                    "next_action_retired": rf["next_action"],
                    "disposition": disp,
                })

    for prop, counts in per_property.items():
        assert counts["agree"] + counts["differ"] == population, (prop, counts)

    payload = {
        "snapshot": {
            "started_at": SNAPSHOT_STARTED,
            "astrid_checkout": ASTRID_COMMIT,
            "trial_reader_commit": TRIAL_COMMIT,
            "board_calls": len(CALLS),
            "all_get": True,
            "boards": board_evidence,
        },
        "population": population,
        "per_property": per_property,
        "diff_kinds": diff_kinds,
        "cards": results,
        "cutover_inventory": cutover,
        "cutover_counts": cutover_counts,
    }
    out.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")
    print("population compared:", population)
    for prop, counts in per_property.items():
        print(prop, counts)
    print("diff kinds:", diff_kinds)
    print("cutover inventory:", len(cutover), cutover_counts)
    print("board calls (all GET):", len(CALLS))


if __name__ == "__main__":
    main()
