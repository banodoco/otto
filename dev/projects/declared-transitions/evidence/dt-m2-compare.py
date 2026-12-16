"""DT-M2 shadow comparison: the DT-5 claim guard through the declared command, beside the
retired inventory, on every card of one exact Astrid checkout.

Read-only. It reads the checkout's records and writes one JSON file of results.

Usage: python dtm2_compare.py <astrid-checkout> <out.json>

For each card, the retired side is the DT-M1 inventory script's bucket for that row. The
trial's side is the declared `task-claim` command, run dry, with the plan's own recorded
session so that the role guard is satisfied and only the card's own facts decide.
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
from otto.transitions import invoke  # noqa: E402

_HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "dt_m1_inventory", _HERE / "dt-m1-inventory.py")
_inv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_inv)
classify = _inv.classify  # the retired reader's classifier


def local_only(method, endpoint, payload=None, *, credentials=None):
    """Answer every board call locally. No network command is ever run."""
    if method == "GET" and endpoint == "/user":
        return {"login": "local-comparison"}
    if method != "GET":
        raise ValueError("the DT-M2 comparison makes no board write")
    return []


# The comparison is read-only on the board as well as on disk.
otto.effects._api = local_only
otto_dev._DEV_API_CREDENTIALS = None

INVENTORY = str(_HERE / "dt-m1-inventory.py")
root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
workspace = load_workspace(root, validate_registrations=False)


def args(plan, card, session):
    values = dict(otto_dev._DEV_DECLARED_DEFAULTS)
    values.update({"plan": plan, "card": card, "holder": session, "session": session})
    return SimpleNamespace(**values)


def recorded_session(plan):
    """A session the plan records for the manager or a deployer, or None.

    The claim command selects its own role from these. A plan with no recorded
    release placement has no context, and a plan whose lane lookup fails is
    left for the loop to record. The orchestrator is not used, because on a
    lane plan the claim command resolves a lane deployer through a name that
    the trial's base does not define.
    """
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


def declared_verdict(plan, card, session):
    """(verdict, refusals) from the declared claim command, run dry."""
    try:
        result = invoke(workspace, "task-claim",
                         (plan, card, "--session", session, "--holder", session),
                         dry_run=True)
    except Exception as exc:  # an unmet dependency raises, as the retired code does
        return "refused", [f"{type(exc).__name__}: {exc}"]
    lines = [l[2:] for l in result.render().splitlines() if l.startswith("- ") and ": " in l]
    if result.ok:
        return "claimable", []
    guards = [l for l in result.render().splitlines() if l.startswith("- ") and ": " not in l]
    return "refused", lines


results, per_plan = [], {}
plans = sorted(p for p in (root / "plans").iterdir() if p.is_dir() and (p / "tasks.md").is_file())
for folder in plans:
    m = re.match(r"(\d+)", folder.name)
    if not m:
        continue
    number = m.group(1)
    session = recorded_session(number)
    try:
        ctx = otto_dev._dev_context(workspace, args(number, "x", session or "x"))
    except Exception as exc:
        per_plan[number] = {"error": f"{type(exc).__name__}: {exc}"[:160]}
        continue
    per_plan[number] = {"status": ctx.fields.get("Status"), "rows": len(ctx.rows), "session": session}
    for row in ctx.rows:
        task_id = row.task_id
        progress = row.progress
        verdict, refusals = declared_verdict(number, task_id, session or "x")
        results.append({"plan": number, "card": task_id, "verdict": verdict,
                        "refusals": refusals[:3], "progress": progress,
                        "retired": classify(int(number), task_id, progress)})

inv = subprocess.run([sys.executable, INVENTORY, str(root)], capture_output=True, text=True)
(out.parent / "inventory-plain.txt").write_text(inv.stdout, encoding="utf-8")
(out.parent / "inventory-plain.err").write_text(inv.stderr, encoding="utf-8")

payload = {"checkout": subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                                      capture_output=True, text=True).stdout.strip(),
           "cards": results, "plans": per_plan}
out.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")

counts = {}
for r in results:
    counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
print("cards compared:", len(results), "| by verdict:", counts)
print("plans read:", sum(1 for p in per_plan.values() if "rows" in p),
      "| plans with a context error:", sum(1 for p in per_plan.values() if "error" in p))
print("inventory exit:", inv.returncode)
