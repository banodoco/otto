"""RD-7 preservation manifest: bytes, semantic records and live refs of Otto dev.

usage: rd7_manifest.py <repo> <out.json> [<ls-remote.txt>]
       rd7_manifest.py --diff <before.json> <after.json>

Run with the installed Otto's python -I from outside the checkout. The optional
ls-remote file is `git ls-remote origin` output captured at the same moment.
Extends rd6_manifest.py with record IDs/statuses, relationships, task progress,
owner decisions, holds, evidence files, board references and branch heads.
"""
import hashlib, json, re, subprocess, sys
from pathlib import Path

LANE = ("complete-workspace-foundation", "release-lane-delivery", "contribution-automation",
        "change-aware-validation", "astrid-dev-adoption")
SECTIONS = ("dev_all", "scoped", "records", "relationships", "tasks", "decisions", "holds",
            "evidence", "boards", "branches")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def diff(a_path, b_path):
    a, b = (json.loads(Path(p).read_text()) for p in (a_path, b_path))
    for name in SECTIONS:
        x, y = a.get(name, {}), b.get(name, {})
        keys = sorted(set(x) | set(y))
        changed = [k for k in keys if x.get(k) != y.get(k)]
        state = "identical" if not changed else f"{len(changed)} differ"
        print(f"{name}: {len(x)} -> {len(y)} entries; {state}")
        for k in changed:
            print(f"  {k}: {'absent' if k not in x else 'present'} -> "
                  f"{'absent' if k not in y else 'present'}"
                  + ("" if k not in x or k not in y else " (changed)"))
    return 0


def main(repo, out, refs=None):
    from otto.config import load_workspace
    from otto.records import load_records
    from otto.templates import read_task_rows

    repo = Path(repo).resolve()
    root = repo / "dev"

    def git(*a):
        return subprocess.check_output(["git", "-C", str(repo), *a], text=True)

    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()

    status = git("status", "--porcelain", "--untracked-files=all", "--", "dev").splitlines()
    tracked = {repo / line for line in git("ls-files", "dev").splitlines()}
    untracked = {repo / line[3:] for line in status if line.startswith("??")}
    dev_all = {p.relative_to(repo).as_posix(): sha(p) for p in sorted(tracked | untracked) if p.is_file()}

    scoped = sorted(p for p in (root / "releases").rglob("*")
                    if p.is_file() and p.relative_to(root / "releases").parts[0].startswith("workspace-delivery"))
    for name in LANE:
        scoped += sorted(p for p in (root / "projects" / name).rglob("*") if p.is_file())

    ws = load_workspace(root)
    batch = load_records(ws)
    records = {str(r.ref): [r.source.path, r.status] for r in batch.records}
    relationships = {f"{e.source} {e.kind} {e.target} {e.role}": True for e in batch.relationships}

    tasks, decisions, holds, boards = {}, {}, {}, {}
    for pack in sorted(p for p in (root / "projects").iterdir() if (p / "tasks.md").is_file()):
        for row in read_task_rows((pack / "tasks.md").read_text(encoding="utf-8")):
            if row.task_id:
                tasks[f"{pack.name}/{row.task_id}"] = [row.progress[:3], hashlib.sha256(
                    row.progress.encode()).hexdigest()]
        inputs = pack / "inputs.md"
        if inputs.is_file():
            for m in re.finditer(r"^- \[([ x])\] (D\d+[\w.]*)", inputs.read_text(encoding="utf-8"), re.M):
                decisions[f"{pack.name}/{m.group(2)}"] = m.group(1)
    lane_files = [p for p in scoped] + [root / "releases/workspace-delivery.md"]
    for p in sorted(set(lane_files)):
        if p.suffix != ".md":
            continue
        text = p.read_text(encoding="utf-8")
        rel = p.relative_to(root).as_posix()
        hold_lines = sorted(l for l in text.splitlines() if re.search(r"\bHOLDS?\b|\bholds?\b", l))
        if hold_lines:
            holds[rel] = [len(hold_lines), digest(hold_lines)]
        urls = sorted(set(re.findall(r"github\.com/banodoco/otto/issues/\d+(?:#issuecomment-\d+)?", text)))
        if urls:
            boards[rel] = [len(urls), digest(urls)]
    evidence = {p.relative_to(repo).as_posix(): sha(p) for p in sorted(root.rglob("*"))
                if p.is_file() and "evidence" in p.relative_to(root).parts[:-1]
                and ".generated" not in p.parts}

    branches = {}
    if refs:
        for line in Path(refs).read_text().splitlines():
            if "\t" in line:
                head, ref = line.split("\t", 1)
                if ref.startswith(("refs/heads/", "refs/tags/")):
                    branches[ref] = head

    result = {"head": git("rev-parse", "HEAD").strip(), "tree": git("rev-parse", "HEAD^{tree}").strip(),
              "status_dev": status, "dev_all": dev_all,
              "scoped": {p.relative_to(repo).as_posix(): sha(p) for p in scoped},
              "records": records, "relationships": relationships, "tasks": tasks,
              "decisions": decisions, "holds": holds, "evidence": evidence, "boards": boards,
              "branches": branches}
    summary = {"head": result["head"], "tree": result["tree"], "status_dev_lines": len(status)}
    for name in SECTIONS:
        result[name + "_count"] = len(result[name])
        result[name + "_digest"] = digest(result[name])
        summary[name] = f"{len(result[name])} {result[name + '_digest']}"
    result["semantic_digest"] = digest({k: result[k] for k in SECTIONS if k not in ("dev_all", "branches")})
    summary["semantic_digest"] = result["semantic_digest"]
    Path(out).write_text(json.dumps(result, indent=1, sort_keys=True))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "--diff":
        sys.exit(diff(sys.argv[2], sys.argv[3]))
    sys.exit(main(*sys.argv[1:4]))
