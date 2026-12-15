"""R1.2 state comparison: the trial (new) reader beside the retired reader, on every card
of R1.1's live-and-readable plans, property by property.

Usage: python r1-2-state.py <astrid-checkout> <out.json>
Run from the DT-5 trial folder with the trial interpreter, as r1-1-inventory.py is:
imports the trial's otto_dev from the working directory and DT-M1's row helpers
from this folder. Read-only on Astrid: board calls are answered locally with an
empty board (as in dt-m2-compare.py) and the trial reader runs dry; nothing is
written to Astrid and nothing is sent.

Population: the cards of R1.1's inventory (r1-1-inventory.json beside this file)
whose plan disposition is live_readable. No value is inferred from a command's
overall refusal text.

The retired reader's values come from the records text alone (DT-M1's parsing):
closed = Progress starts with "[x]"; holder = DT-M1's HOLDER capture in the
Progress cell; dependencies = the Depends-on cell's card tokens (same-plan ids,
"Plan N <id>" cross-plan ids, and whole-plan "Plan(s) N" done checks), satisfied
when every token is retired-closed (whole plans: Status done); next action is
closed / held:<holder> / claimable / blocked:<first unmet>, derived from those
retired facts; review eligibility is (review-shaped id) and not closed and
dependencies satisfied.

The new reader's values come from the trial reader's own state functions on the
same records: closed = otto_dev._dev_closed(row, ctx); holder = the holder from
_dev_holder_states over an empty board (no board evidence exists in a local
checkout, so this is None throughout — recorded as such, not inferred); the
dependency tokens are _dev_dependencies'(own parsing, with cross-plan checks
raising on unmet dependencies, which is read here as unsatisfied with the named
first unmet dependency; next action and review eligibility derive from those
new-reader facts exactly as the retired side derives from its facts.
"""
import json
import re
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")
import otto_dev  # noqa: E402  the trial's script, at its own commit
import otto.effects  # noqa: E402
from otto.config import load_workspace  # noqa: E402

_HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "dt_m1_inventory", _HERE / "dt-m1-inventory.py")
_inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_inv)
split_row, is_separator = _inv.split_row, _inv.is_separator
task_cell_id, classify = _inv.task_cell_id, _inv.classify
HOLDER_RE = _inv.HOLDER
CARD_FIRST_CELLS = _inv.CARD_FIRST_CELLS
REVIEW_ID_RE = re.compile(r"^(?:R\d+-\d+-)?(?:RS\d+[a-z]?|R)$")


def local_only(method, endpoint, payload=None, *, credentials=None):
    if method == "GET" and endpoint == "/user":
        return {"login": "local-state-compare"}
    if method != "GET":
        raise ValueError("the R1.2 comparison makes no board write")
    return []


otto.effects._api = local_only
otto_dev._DEV_API_CREDENTIALS = None

root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
inventory = json.loads((_HERE / "r1-1-inventory.json").read_text(encoding="utf-8"))
workspace = load_workspace(root, validate_registrations=False)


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
    """DT-M1-style card rows: (task_id, progress, depends_cell) per card row."""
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


def retired_deps(cell, known_local=()):
    """(local_ids, cross_plan_pairs, whole_plan_numbers) from a Depends-on cell,
    tokenised as the trial reader tokenises them (split on whitespace/commas/
    semicolons, strip trailing punctuation; parenthetical notes name nothing)."""
    text = cells_text = cell.strip()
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
    inv_plans = {p["dir"]: p for p in inventory["plans"]
                 if p["disposition"] == "live_readable"}
    # Retired-side facts need every plan's rows (dependencies can cross plans);
    # enumerate the whole checkout's card rows from the records text.
    all_rows = {}          # (plan_no, task_id) -> (progress, depends_cell)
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
        """(satisfied, first_unmet_label) under textual closed facts."""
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

    results = []
    per_property = {k: {"agree": 0, "differ": 0, "undetermined": 0}
                    for k in ("review_eligibility", "closed", "holder",
                              "dependency_satisfaction", "next_action")}
    diff_kinds = {}

    def record_diff(prop, kind):
        diff_kinds[kind] = diff_kinds.get(kind, 0) + 1

    population = 0
    for plan_rec in inventory["plans"]:
        if plan_rec["disposition"] != "live_readable":
            continue
        number = plan_rec["number"]
        folder = root / "plans" / plan_rec["dir"]
        session = recorded_session(str(number))
        try:
            ctx = otto_dev._dev_context(workspace, args(str(number), "x", session or "x"))
        except Exception as exc:
            ctx = None
            ctx_error = f"{type(exc).__name__}: {exc}"[:160]
        else:
            ctx_error = None
        ctx_rows = {r.task_id: r for r in ctx.rows} if ctx else {}
        # New-reader holder facts over an empty board, evaluated once per plan.
        holders = {}
        if ctx is not None:
            try:
                holders = otto_dev._dev_holder_states([], str(number), (), None) or {}
            except Exception:
                holders = {}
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
            # New-reader facts.
            if ctx is None or task_id not in ctx_rows:
                nf = None
                undet_reason = ctx_error or "card absent from trial reader rows"
            else:
                row = ctx_rows[task_id]
                closed_new = bool(otto_dev._dev_closed(row, ctx))
                holder_new = None
                h = holders.get(task_id) if isinstance(holders, dict) else None
                if isinstance(h, dict):
                    holder_new = h.get("holder") or h.get("session")
                elif h:
                    holder_new = str(h)
                # Dependency satisfaction on the trial reader's own evaluation:
                # _dev_dependencies raises on unmet cross-plan/whole-plan deps.
                ext = []
                if closed_new:
                    sat_new, unmet = True, None
                else:
                    try:
                        local_deps = otto_dev._dev_dependencies(ctx, row, cross_plan=ext)
                        unmet = None
                        for dep in local_deps:
                            dep_id = getattr(dep, "task_id", dep)
                            drow = ctx_rows.get(dep_id)
                            if drow is None or not bool(otto_dev._dev_closed(drow, ctx)):
                                unmet = dep_id
                                break
                        sat_new = unmet is None
                    except Exception as exc:
                        sat_new, unmet = False, str(exc)[:120]
                nf = {
                    "closed": closed_new,
                    "holder": holder_new,
                    "deps_satisfied": sat_new,
                    "unmet": unmet,
                    "next_action": "closed" if closed_new else (
                        f"held:{holder_new}" if holder_new else
                        ("claimable" if sat_new else f"blocked:{unmet}")),
                    "review_eligible": bool(REVIEW_ID_RE.fullmatch(task_id)
                                            and not closed_new and sat_new),
                }
                undet_reason = None
            pairs = {
                "review_eligibility": (rf["review_eligible"],
                                       nf["review_eligible"] if nf else None),
                "closed": (rf["closed"], nf["closed"] if nf else None),
                "holder": (rf["holder"], nf["holder"] if nf else None),
                "dependency_satisfaction": (rf["deps_satisfied"],
                                            nf["deps_satisfied"] if nf else None),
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
                    elif prop in ("dependency_satisfaction", "next_action") :
                        kind = "explained: propagation of the closed/holder difference above"
                        # refined below from the root differing property
                    elif prop == "closed":
                        kind = "retired reader is wrong" if (nv and not rv) else "new reader is wrong"
                    else:
                        kind = "retired reader is wrong"
                    diffs.append((prop, kind))
                    record_diff(prop, kind)
            # Refine propagated kinds from root causes in this card.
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

    payload = {
        "checkout": subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                                    capture_output=True, text=True).stdout.strip(),
        "population": population,
        "per_property": per_property,
        "diff_kinds": diff_kinds,
        "cards": results,
    }
    # Agree + differ (incl. undetermined-as-differ) must sum to the population.
    for prop, counts in per_property.items():
        assert counts["agree"] + counts["differ"] == population, (prop, counts)
    out.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")
    print("population compared:", population)
    for prop, counts in per_property.items():
        print(prop, counts)
    print("diff kinds:", diff_kinds)


if __name__ == "__main__":
    main()
