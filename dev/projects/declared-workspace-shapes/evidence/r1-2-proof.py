"""R1.2 evidence: actual 131 frozen memberships parity (old parser vs candidate declared emission)."""
import json, re, shutil, subprocess, sys
from pathlib import Path

WITNESS = Path("/private/tmp/bhm-r12-astriddev")
CAND = Path("/private/tmp/bhm-r12-candidate")
EXPECTED_HEAD = "c261c5ab845b490e96a41ac0b8f6780bef8e020a"
head = subprocess.check_output(["git", "-C", str(WITNESS), "rev-parse", "HEAD"], text=True).strip()
assert head == EXPECTED_HEAD, head
print("witness_head", head)

ROW = re.compile(r"^\| \[#(\d+)\]\(https://github\.com/banodoco/astrid-dev/issues/(\d+)\) \|")

def old_tuples():
    out = []
    for rel in ("14", "15", "16", "17"):
        lines = (WITNESS / "releases" / f"{rel}.md").read_text(encoding="utf-8").splitlines()
        start = next(i for i, l in enumerate(lines) if l.strip() == "## Issues")
        frozen = False; rows = []; in_table = False
        for j in range(start + 1, len(lines)):
            line = lines[j]
            if line.startswith("## ") and j > start + 1: break
            if line.startswith("Frozen on "): frozen = True
            if line.startswith("Pulled from GitHub on "): frozen = False
            if line.startswith("| Issue |"): in_table = True; continue
            if in_table:
                m = ROW.match(line)
                if m:
                    assert m.group(1) == m.group(2)
                    rows.append((int(m.group(1)), rel, f"releases/{rel}.md", j + 1))
        print(f"old release {rel}: frozen={frozen} rows={len(rows)}")
        if frozen: out.extend(rows)
    return sorted(out)

old = old_tuples()
print("OLD total", len(old))

if CAND.exists(): shutil.rmtree(CAND)
CAND.mkdir(parents=True)
archive = subprocess.check_output(["git", "-C", str(WITNESS), "archive", EXPECTED_HEAD])
subprocess.run(["tar", "-x", "-C", str(CAND)], input=archive, check=True)
subprocess.run(["git", "init", "-q"], cwd=str(CAND), check=True)
subprocess.run(["git", "remote", "add", "origin", "https://github.com/banodoco/astrid-dev.git"], cwd=str(CAND), check=True)

adapter = '''
from otto.checks import DeclaredTable, RowRelation, GrandfatherBoundary
from otto.config import FieldBinding
from pathlib import Path

def ledger_frozen(owner, row):
    try:
        lines = Path(owner.source.path).read_text(encoding="utf-8").splitlines()
    except Exception:
        return False
    in_issues = False
    for line in lines:
        if line.strip() == "## Issues":
            in_issues = True
            continue
        if in_issues:
            if line.startswith("| Issue |"):
                return False
            if line.startswith("Frozen on "):
                return True
    return False

LEDGER = DeclaredTable(
    name="issues", header=("Issue", "Type", "State", "Via"), owner_kind="release",
    heading="Issues",
    columns=(
        FieldBinding("Issue", type="ref", required=True, ref="issue"),
        FieldBinding("Type", allow_empty=True),
        FieldBinding("State", allow_empty=True),
        FieldBinding("Via", allow_empty=True),
    ),
    relations=(RowRelation("Issue", "listed-in", "frozen", direction="in"),),
    gate="local:ledger_frozen",
)

def declared_tables(workspace):
    return (LEDGER,)

def grandfather_boundary(workspace):
    return GrandfatherBoundary(workspace.root, {})

# Adoption: the old records export emitted the same ledger memberships in
# its own spelling; the declared provider now owns listed-in/frozen emission.
_base_load_dev_records = load_dev_records
def load_dev_records(workspace):
    import dataclasses as _dc
    batch = _base_load_dev_records(workspace)
    kept = tuple(r for r in batch.relationships
                 if not (r.kind == "listed-in" and r.role == "frozen"))
    return _dc.replace(batch, relationships=kept)
'''
orig_adapter = (CAND / "scripts" / "otto_dev.py").read_text(encoding="utf-8")
(CAND / "scripts" / "candidate_adapter.py").write_text(orig_adapter + "\n" + adapter)
toml = (CAND / "otto.toml").read_text(encoding="utf-8")
toml2, n1 = re.subn(r'(records\s*=\s*"load_dev_records")', r'\1\ntables = "declared_tables"\ngrandfather = "grandfather_boundary"', toml)
toml2, n2 = re.subn(r'(module\s*=\s*")[^"]*(")', r'\1scripts/candidate_adapter.py\2', toml2)
assert n1 == 1 and n2 == 1, (n1, n2)
if "[issues]" not in toml2:
    toml2 += '\n[issues]\nrepository = "banodoco/astrid-dev"\n' 
(CAND / "otto.toml").write_text(toml2)
print("adoption patched", n1, n2)

GRAPH_PROBE = r'''
import json
from pathlib import Path
root = Path.cwd()
from otto.config import load_workspace
from otto import checks
from otto.relationships import RelationshipIndex
captured = []
orig = RelationshipIndex.from_batch
@classmethod
def cap(cls, batch, *, schema, enablers=()):
    entry = [batch, None, None]
    captured.append(entry)
    try:
        idx = orig(batch, schema=schema, enablers=enablers)
    except Exception as exc:
        entry[2] = str(exc)
        raise
    entry[1] = idx
    return idx
RelationshipIndex.from_batch = cap
ws = load_workspace(root)
reg = checks.workspace_registry(ws)
ctx = checks.Context(root)
findings = {}
for entry in reg:
    if entry.id in ("relationship-validity", "declared-tables"):
        findings[entry.id] = list(entry.run(ctx))
def edge_dicts(rows):
    return sorted(({"source": f"{r.source.kind}:{r.source.id}", "kind": r.kind,
        "target": f"{r.target.kind}:{r.target.id}", "role": r.role,
        "path": r.source_path, "line": r.source_line} for r in rows),
        key=lambda r: (r["source"], r["kind"], r["target"], r["path"], r["line"]))
if captured:
    batch, idx, error = captured[-1]
else:
    batch, idx, error = None, None, "no index construction captured"
result = {
    "relationship_findings": findings.get("relationship-validity"),
    "declared_findings": findings.get("declared-tables"),
    "index_ok": idx is not None,
    "index_error": error,
    "batch_edges": edge_dicts(batch.relationships) if batch is not None else None,
    "index_edges": edge_dicts(idx.relationships) if idx is not None else None,
}
print(json.dumps(result, sort_keys=True))
'''

probe = subprocess.run(["/private/tmp/bhm-r13-install-venv/bin/python", "-I", "-c", GRAPH_PROBE],
                       cwd=str(CAND), capture_output=True, text=True, timeout=1200)
print("probe_rc", probe.returncode)
if probe.returncode != 0:
    print(probe.stdout[-2000:]); print(probe.stderr[-3000:]); raise SystemExit(1)
result = json.loads(probe.stdout.strip().splitlines()[-1])
print("index_ok", result["index_ok"], "index_error", result["index_error"])
print("relationship_findings", result["relationship_findings"])
print("declared_findings_count", None if result["declared_findings"] is None else len(result["declared_findings"]))
if result["declared_findings"]:
    print("declared_findings_sample", result["declared_findings"][:5])
batch_edges = result["batch_edges"] or []
cand = []
other = []
for e in batch_edges:
    if e["kind"] == "listed-in" and e["role"] == "frozen":
        m = re.search(r"#(\d+)$", e["source"]) or re.search(r":(\d+)$", e["source"])
        if not m or not e["source"].startswith("issue:"):
            other.append(e)
            continue
        cand.append((int(m.group(1)), e["target"].split(":")[-1], e["path"], e["line"]))
print("listed-in/frozen non-issue-source edges:", len(other), other[:3])
cand_tuples = sorted(cand)
print("CAND total", len(cand_tuples), "by release", {r: sum(1 for t in cand_tuples if t[1] == r) for r in ("14", "15", "16", "17")})
old_set, cand_set = set(old), set(cand_tuples)
only_old = sorted(old_set - cand_set); only_cand = sorted(cand_set - old_set)
print("only_old", len(only_old), only_old[:10])
print("only_cand", len(only_cand), only_cand[:10])
print("issue579 old", [t for t in old if t[0] == 579])
print("issue579 cand", [t for t in cand_tuples if t[0] == 579])
print("PARITY", "PASS" if old_set == cand_set and len(old) == 131 else "FAIL")
Path("/private/tmp/bhm-r12-report.json").write_text(json.dumps(
    {"old": old, "cand": cand_tuples, "only_old": only_old, "only_cand": only_cand,
     "index_ok": result["index_ok"], "index_error": result["index_error"],
     "relationship_findings": result["relationship_findings"],
     "declared_findings": result["declared_findings"]}, indent=1))
