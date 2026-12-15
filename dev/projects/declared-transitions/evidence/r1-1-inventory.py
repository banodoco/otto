"""R1.1 reconciled inventory: every plan and card in one exact Astrid checkout, with an
explicit disposition for each, established from the records themselves.

Usage: python r1-1-inventory.py <astrid-checkout> <out.json>
Run from the DT-5 trial worker folder with the prescribed trial interpreter, as
dt-m2-compare.py is run: imports the trial's otto_dev from the working directory
and the DT-M1 classifier from this folder. Read-only on Astrid: it reads record
files and writes only the output JSON. Board calls are answered locally and any
non-GET raises, as in the DT-M2 comparison.

Population (from the records, not from the new reader's acceptance):
- Plans: every directory under <astrid>/plans/. Files directly under plans/ are
  listed as non-plan files and excluded from the plan population.
- Cards: every task row with a parsed task id in a card table
  (header first cell in DT-M1's CARD_FIRST_CELLS, last cell "Progress") in the
  plan's tasks.md, parsed with DT-M1's own row helpers.

Plan dispositions (exactly one per plan directory):
- malformed: plan.md or tasks.md missing, zero card rows, missing Status, or a
  Status value outside {active, queued, paused, done, cancelled}; reasons named.
- historical: Status is done or cancelled.
- live readable: Status is active, queued or paused, and the trial reader's
  _dev_context loads the plan without raising.
- live unreadable: live Status, but _dev_context raises; the exception type and
  message (truncated) are recorded as the named shape.

Card dispositions (exactly one per card):
- has session: plan is live readable and the trial reader records a manager or
  deployer session for it (dt-m2-compare.py's recorded_session).
- live without a session: plan is live (readable with no recorded session, or
  unreadable, where no session is determinable by the reader); the subtype is
  recorded per plan so the readable-only count stays comparable with DT-M2's 93.
- outside a live plan: plan is historical or malformed.
"""
import json
import re
import importlib.util
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, ".")
sys.path.insert(0, "scripts")
import otto_dev  # noqa: E402  the trial's script, at its own commit
import otto.effects  # noqa: E402
from otto.config import load_workspace  # noqa: E402
from types import SimpleNamespace

_HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "dt_m1_inventory", _HERE / "dt-m1-inventory.py")
_inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_inv)
classify = _inv.classify
split_row = _inv.split_row
is_separator = _inv.is_separator
task_cell_id = _inv.task_cell_id
CARD_FIRST_CELLS = _inv.CARD_FIRST_CELLS


def local_only(method, endpoint, payload=None, *, credentials=None):
    """Answer every board call locally. No network command is ever run."""
    if method == "GET" and endpoint == "/user":
        return {"login": "local-inventory"}
    if method != "GET":
        raise ValueError("the R1.1 inventory makes no board write")
    return []


otto.effects._api = local_only
otto_dev._DEV_API_CREDENTIALS = None

root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
try:
    workspace = load_workspace(root, validate_registrations=False)
    workspace_error = None
except Exception as exc:  # the population is filesystem-based either way
    workspace = None
    workspace_error = f"{type(exc).__name__}: {exc}"[:200]


def args(plan, card, session):
    values = dict(otto_dev._DEV_DECLARED_DEFAULTS)
    values.update({"plan": plan, "card": card, "holder": session, "session": session})
    return SimpleNamespace(**values)


def recorded_session(plan):
    """A session the plan records for the manager or a deployer, or None
    (dt-m2-compare.py's reader-side definition, reused unchanged)."""
    if workspace is None:
        return None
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


def reader_shape(number):
    """(readable, shape-or-None) for one live plan under the trial reader."""
    if workspace is None:
        return False, f"workspace load failed: {workspace_error}"
    if number is None:
        return False, "non-numeric plan directory: trial reader requires a numeric plan number"
    try:
        otto_dev._dev_context(workspace, args(str(number), "x", "x"))
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"[:200]
    return True, None


def status_of(plan_md):
    if not plan_md.is_file():
        return None
    m = re.search(r"\*\*Status:\*\*\s*([A-Za-z]+)", plan_md.read_text(
        encoding="utf-8", errors="replace"))
    return m.group(1) if m else None


def card_rows(tasks_md, plan_no):
    """(cards, no_id_rows): DT-M1's table walk, keeping per-card records."""
    cards, no_id = [], 0
    lines = tasks_md.read_text(encoding="utf-8", errors="replace").splitlines()
    i = 0
    while i < len(lines) - 1:
        if not lines[i].startswith("|") or not is_separator(split_row(lines[i + 1])):
            i += 1
            continue
        header = split_row(lines[i])
        is_card = bool(header) and header[0] in CARD_FIRST_CELLS and header[-1] == "Progress"
        j = i + 2
        if is_card:
            while j < len(lines) and lines[j].startswith("|"):
                cells = split_row(lines[j])
                if len(cells) == len(header) and any(cells):
                    p = cells[header.index("Progress")]
                    task_id = task_cell_id(cells[0]) or ""
                    if not task_id:
                        no_id += 1
                    else:
                        cards.append({
                            "id": task_id,
                            "retired_bucket": classify(plan_no if plan_no is not None else -1,
                                                        task_id, p),
                        })
                j += 1
        i = j if j > i + 1 else i + 1
    return cards, no_id


plans_root = root / "plans"
plan_dirs = sorted(p for p in plans_root.iterdir() if p.is_dir())
non_plan_files = sorted(p.name for p in plans_root.iterdir() if p.is_file())

KNOWN_STATUS = {"active", "queued", "paused", "done", "cancelled"}
plans_out = []
for folder in plan_dirs:
    number = int(folder.name.split("-", 1)[0]) if folder.name[:1].isdigit() else None
    status = status_of(folder / "plan.md")
    reasons = []
    if not (folder / "plan.md").is_file():
        reasons.append("missing plan.md")
    if not (folder / "tasks.md").is_file():
        reasons.append("missing tasks.md")
    if status is None:
        reasons.append("missing Status field")
    elif status.lower() not in KNOWN_STATUS:
        reasons.append(f"unknown Status value: {status}")
    cards, no_id = ([], 0)
    if (folder / "tasks.md").is_file():
        cards, no_id = card_rows(folder / "tasks.md", number)
        if not cards:
            reasons.append("no card rows in tasks.md")
    session = None
    shape = None
    if reasons:
        disposition = "malformed"
    elif status.lower() in {"done", "cancelled"}:
        disposition = "historical"
    else:
        readable, shape = reader_shape(number)
        disposition = "live_readable" if readable else "live_unreadable"
        if readable:
            session = recorded_session(str(number))
    for card in cards:
        if disposition in {"historical", "malformed"}:
            card["disposition"] = "outside_live_plan"
        elif disposition == "live_readable" and session:
            card["disposition"] = "has_session"
        else:
            card["disposition"] = "live_no_session"
    plans_out.append({
        "dir": folder.name,
        "number": number,
        "status": status,
        "disposition": disposition,
        "reasons": reasons,
        "unreadable_shape": shape,
        "session": session,
        "no_id_rows": no_id,
        "cards": cards,
    })

plan_counts = {}
card_counts = {}
readable_sessionless = {}
for p in plans_out:
    plan_counts[p["disposition"]] = plan_counts.get(p["disposition"], 0) + 1
    for c in p["cards"]:
        card_counts[c["disposition"]] = card_counts.get(c["disposition"], 0) + 1
        if c["disposition"] == "live_no_session" and p["disposition"] == "live_readable":
            readable_sessionless[p["dir"]] = readable_sessionless.get(p["dir"], 0) + 1

total_plans = len(plans_out)
total_cards = sum(len(p["cards"]) for p in plans_out)
assert sum(plan_counts.values()) == total_plans, "plan counts do not sum"
assert sum(card_counts.values()) == total_cards, "card counts do not sum"

payload = {
    "checkout": subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                                capture_output=True, text=True).stdout.strip(),
    "workspace_error": workspace_error,
    "non_plan_files": non_plan_files,
    "plans": plans_out,
    "totals": {
        "plans": plan_counts,
        "cards": card_counts,
        "plan_total": total_plans,
        "card_total": total_cards,
        "live_readable_sessionless_by_plan": readable_sessionless,
        "live_readable_sessionless_total": sum(readable_sessionless.values()),
        "sums_verified": True,
    },
}
out.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")
print("plans:", total_plans, plan_counts)
print("cards:", total_cards, card_counts)
print("live-readable sessionless cards:", sum(readable_sessionless.values()),
      "across", len(readable_sessionless), "plans")
print("non-plan files under plans/:", non_plan_files)
if workspace_error:
    print("workspace load error:", workspace_error)
