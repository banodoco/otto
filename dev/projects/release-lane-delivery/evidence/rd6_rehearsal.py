"""RD-6 dry-run adoption rehearsal on a disposable clone of current Otto main.
Run with the candidate venv python -I from outside the source checkout.
usage: rd6_rehearsal.py <populated-clone> <out-dir> <rd6_manifest.py>"""
import hashlib, json, subprocess, sys
from pathlib import Path

import otto
from otto.packs.delivery.delivery import delivery_setup
from otto.config import load_workspace
from otto.records import load_records
from otto.templates import read_task_rows

repo, out, manifest = (Path(a).resolve() for a in sys.argv[1:4])
root = repo / "dev"
out.mkdir(parents=True, exist_ok=True)
assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
OTTO = Path(sys.executable).with_name("otto")
LANE = ("complete-workspace-foundation", "release-lane-delivery", "contribution-automation",
        "change-aware-validation", "astrid-dev-adoption")
OPTS = dict(release="workspace-delivery", lane="workspace-delivery", projects=LANE,
            owner="README.md", intake="agent/triage.md", candidate=True, create_records=False,
            context={"purpose": "RD-6 disposable rehearsal only; no real transfer",
                     "custody": "scratch clone of main; live custody not verified here",
                     "authority": "RD-6 worker assignment; no owner GO for adoption"})
TRUST = dict(planning_origins=["https://github.com/banodoco/otto.git"], planning_ref="refs/heads/main")


def git(*a):
    return subprocess.check_output(["git", "-C", str(repo), *a], text=True)


def snap(label):
    subprocess.check_call([sys.executable, "-I", str(manifest), str(repo), str(out / f"{label}.json")])
    return json.loads((out / f"{label}.json").read_text())


def semantic():
    ws = load_workspace(root)
    batch = load_records(ws)
    recs = {str(r.ref): (r.source.path, r.status) for r in batch.records
            if str(r.ref) in {"release:workspace-delivery", "lane:workspace-delivery"}
            or str(r.ref) in {f"project:{p}" for p in LANE}}
    rels = sorted(f"{e.source} {e.kind} {e.target} {e.role}" for e in batch.relationships
                  if str(e.source) in recs)
    tasks = {}
    for p in LANE:
        rows = read_task_rows((root / f"projects/{p}/tasks.md").read_text())
        tasks[p] = [(r.task_id, r.progress[:3]) for r in rows if r.task_id]
    return {"records": recs, "relationships": rels, "tasks": tasks}


def otto_cli(label, *args):
    r = subprocess.run([str(OTTO), "--root", str(root), *args], capture_output=True, text=True,
                       cwd=out)
    text = (r.stdout + r.stderr)
    (out / f"{label}.txt").write_text(text)
    errs = [l for l in text.splitlines() if l.startswith("ERROR")]
    print(f"## otto {' '.join(args)} [{label}]: exit {r.returncode}; ERROR lines {len(errs)}")
    for l in errs[:6]:
        print("   ", l[:240])
    return r.returncode


def summary(label, result):
    s = {"status": result.get("status", "preview"), "preview_id": result.get("preview_id"),
         "effects": [{"path": e["path"], "state": e.get("state"),
                      "before": (e.get("before") or {}).get("sha256"),
                      "after": (e.get("after") or {}).get("sha256")} for e in result.get("effects", [])],
         "refusals": result.get("refusals"), "reason": result.get("reason"),
         "completed": result.get("completed"), "failed": result.get("failed"),
         "uncertain": result.get("uncertain"), "unattempted": result.get("unattempted"),
         "preservation_changes": result.get("preservation_changes"),
         "preserved_count": len(result.get("preserved", {}) or (result.get("preview") or {}).get("preserved", {})),
         "package": {k: (result.get("package") or (result.get("preview") or {}).get("package") or {}).get(k)
                     for k in ("version", "import_origin", "resources_sha256", "distribution_record_sha256",
                               "declared_pin", "verified_tag_commit", "qualification")}}
    (out / f"{label}.json").write_text(json.dumps(result, indent=1, sort_keys=True, default=str))
    print(f"## {label}: " + json.dumps(s, default=str))
    return s


before = snap("manifest-before")
sem_before = semantic()
assert not before["status_dev"]
otto_cli("check-before", "check")
otto_cli("pipeline-before", "pipeline", "show", "delivery", "release:workspace-delivery")

# Route A: structural adoption, no trust declaration (Otto dev cutover deferred).
a = summary("A-preview", delivery_setup(repo, root, **OPTS))
assert snap("manifest-A-after-preview")["dev_all"] == before["dev_all"]
summary("A-apply", delivery_setup(repo, root, preview_id=a["preview_id"], **OPTS))
assert snap("manifest-A-after-apply")["dev_all"] == before["dev_all"]
a2 = summary("A-repeat-preview", delivery_setup(repo, root, **OPTS))
summary("A-repeat-apply", delivery_setup(repo, root, preview_id=a2["preview_id"], **OPTS))

# Route B: rehearse the deferred trust-declaration cutover in this clone only.
summary("B-unreviewed-preview", delivery_setup(repo, root, **OPTS, **TRUST))
config = root / "otto.toml"
prior = config.read_bytes()
from otto import cli as ocli
reviewed = {"dev/otto.toml": {"before": ocli._setup_observe(config), "owner": "README.md",
                              "authority": "RD-6 rehearsal reviewer: append-only delivery trust table"}}
b = summary("B-preview", delivery_setup(repo, root, reviewed_updates=reviewed, **OPTS, **TRUST))
assert snap("manifest-B-after-preview")["dev_all"] == before["dev_all"]
b_apply = summary("B-apply", delivery_setup(repo, root, reviewed_updates=reviewed,
                                            preview_id=b["preview_id"], **OPTS, **TRUST))
diff = git("diff", "--no-ext-diff", "--", "dev")
(out / "B-delta.diff").write_text(diff)
print("## B exact delta (git diff dev):\n" + diff)
print("## B diff --stat:", git("diff", "--stat", "--", "dev").strip())
after = snap("manifest-after")
sem_after = semantic()
changed = sorted(p for p in set(before["dev_all"]) | set(after["dev_all"])
                 if before["dev_all"].get(p) != after["dev_all"].get(p))
print("## after vs before: changed dev paths", changed,
      "| scoped identical", after["scoped"] == before["scoped"],
      "| semantic identical", sem_after == sem_before)
otto_cli("check-after", "check")
b2 = summary("B-second-preview", delivery_setup(repo, root, **OPTS, **TRUST))
summary("B-second-apply", delivery_setup(repo, root, preview_id=b2["preview_id"], **OPTS, **TRUST))
second = snap("manifest-after-second")
print("## second run vs after: dev_all identical", second["dev_all"] == after["dev_all"])

# Rollback: restore the retained reviewed prior bytes only while the result still matches.
current = hashlib.sha256(config.read_bytes()).hexdigest()
applied_after = next(e["after"] for e in b["effects"] if e["path"] == "dev/otto.toml")
print("## rollback precondition: current otto.toml sha matches applied", current == applied_after)
assert current == applied_after
config.write_bytes(prior)
rolled = snap("manifest-rollback")
print("## rollback: dev_all identical to before", rolled["dev_all"] == before["dev_all"],
      "| scoped identical", rolled["scoped"] == before["scoped"],
      "| git status dev lines", len(rolled["status_dev"]),
      "| semantic identical", semantic() == sem_before)
otto_cli("check-rollback", "check")
(out / "semantic-before.json").write_text(json.dumps(sem_before, indent=1))
print("## semantic summary:", {p: len(t) for p, t in sem_before["tasks"].items()},
      "relationships", len(sem_before["relationships"]))
