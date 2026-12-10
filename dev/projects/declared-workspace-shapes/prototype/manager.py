"""Reproducible DS-1 front doors. Run only on manager-owned disposable copies.

No network operation, issue fetch, publication, consumer commit, or astrid-dev
CLI is invoked. Source checkouts are read-only inputs. prepare creates local
clones; Marketing candidate's old adapter is physically disabled.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tomllib


HERE = Path(__file__).resolve().parent
MARKETING = "ff9a8107951c5619404c9fd6dac80c02191f2b08"
ASTRID = "c261c5ab845b490e96a41ac0b8f6780bef8e020a"
TASK_HEADER = ("Task / outcome", "Route", "Depends on", "Scope", "Focused proof", "Progress")


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prepare(args):
    source, target = Path(args.source).resolve(), Path(args.target).resolve()
    expected = MARKETING if args.consumer == "marketing" else ASTRID
    if git(source, "rev-parse", args.sha) != args.sha or args.sha != expected:
        raise ValueError(f"{args.consumer} source must contain the selected exact SHA {expected}")
    if target.exists() or target == source or target.is_relative_to(source):
        raise ValueError("use a new disposable target directory outside the source checkout")
    target.mkdir(parents=True)
    for role in ("baseline", "candidate", "rollback"):
        destination = target / role
        subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", "--no-checkout",
                        str(source), str(destination)], check=True)
        subprocess.run(["git", "-C", str(destination), "checkout", "--quiet", "--detach",
                        args.sha], check=True)
        dump(destination / "DS1-DISPOSABLE.json", {"consumer": args.consumer, "sha": args.sha,
                                                  "role": role, "source": str(source)})
    if args.consumer == "marketing":
        candidate = target / "candidate"
        config_path = candidate / "otto.toml"
        config = config_path.read_text(encoding="utf-8")
        old = 'module = "scripts/workspace.py"'
        if config.count(old) != 1:
            raise ValueError("selected Marketing adapter declaration changed")
        config_path.write_text(config.replace(old, 'module = "scripts/ds1/provider.py"'), encoding="utf-8")
        shutil.copyfile(HERE / "marketing.toml", candidate / "ds1-shapes.toml")
        module_dir = candidate / "scripts/ds1"
        module_dir.mkdir()
        for name in ("provider.py", "shapes.py", "local_policy.py", "projections.py"):
            shutil.copyfile(HERE / name, module_dir / name)
        (candidate / "scripts/workspace.py").rename(candidate / "scripts/workspace.py.disabled")
    print(json.dumps({"prepared": str(target), "consumer": args.consumer, "sha": args.sha}))


def require_disposable(root):
    marker = root / "DS1-DISPOSABLE.json"
    if not marker.is_file():
        raise ValueError("manager front door requires a prepare-created disposable copy")
    return json.loads(marker.read_text(encoding="utf-8"))


def edge_tuple(edge):
    return (str(edge.source), edge.kind, str(edge.target), edge.role, edge.source_path, edge.source_line)


def snapshot(args):
    from otto.config import load_workspace
    from otto.records import load_records
    from otto.templates import read_task_rows
    from otto.markdown import split_table_row
    from otto.views import expected, load_views
    root = Path(args.root).resolve()
    marker = require_disposable(root)
    workspace = load_workspace(root)
    batch = load_records(workspace)
    data = {"identity": marker, "records": [], "edges": sorted(edge_tuple(e) for e in batch.relationships)}
    for record in sorted(batch.records, key=lambda r: (r.ref.kind, r.ref.id)):
        data["records"].append({"kind": record.ref.kind, "id": record.ref.id,
                                "path": record.source.path, "line": record.source.line,
                                "anchor": record.source.anchor, "title": record.title,
                                "status": record.status, "fields": dict(record.fields),
                                "field_locations": {k: [v.path, v.line, v.anchor]
                                                    for k, v in record.field_locations.items()}})
    if args.records_only:
        data["task_rows"] = {}
        for record in batch.records:
            if record.ref.kind == "project" and record.ref.id in ("66", "67", "70", "107", "123"):
                path = str(Path(record.source.path).parent / "tasks.md")
                source_text = (root / path).read_text(encoding="utf-8")
                rows = read_task_rows(source_text, TASK_HEADER)
                data["task_rows"][record.ref.id] = [{"key": row.task_id, "line": row.line,
                                                    "cells": dict(zip(TASK_HEADER, split_table_row(source_text.splitlines()[row.line - 1]))),
                                                    "well_formed": row.well_formed} for row in rows]
    else:
        views, errors = load_views(workspace)
        if errors:
            raise ValueError("; ".join(errors))
        data["views"] = {}
        for view in views:
            wanted = expected(view, root)
            actual = (root / view.target).read_bytes()
            data["views"][view.name] = {"target": view.target, "region": view.region,
                                      "expected": digest(wanted), "actual": hashlib.sha256(actual).hexdigest()}
    dump(args.output, data)
    print(json.dumps({"snapshot": args.output, "records": len(batch.records),
                      "edges": len(batch.relationships), "views": len(data.get("views", {}))}))


def compare(args):
    left, right = (json.loads(Path(path).read_text(encoding="utf-8")) for path in (args.baseline, args.candidate))
    for key in ("records", "edges", "views"):
        if left.get(key) != right.get(key):
            raise AssertionError(f"separate producers differ: {key}")
    for name, view in left.get("views", {}).items():
        if view["actual"] != view["expected"]:
            raise AssertionError(f"baseline view is stale: {name}")
    print(json.dumps({"result": "PASS", "records": len(left["records"]),
                      "located_edges": len(left["edges"]), "views": len(left.get("views", {}))}))


def diagnostics_compare(args):
    left, right = (json.loads(Path(path).read_text(encoding="utf-8")) for path in (args.baseline, args.candidate))
    if left["identity"]["sha"] != right["identity"]["sha"] or left["fixture_path"] != right["fixture_path"]:
        raise AssertionError("diagnostic producers used different authored inputs")
    if left["result"] != "PASS" or right["result"] != "PASS" or left["cases"].keys() != right["cases"].keys():
        raise AssertionError("diagnostic case inventory or expected acceptance differs")
    for name in left["cases"]:
        before, after = left["cases"][name], right["cases"][name]
        if name == "impossible_date":
            if not before["accepted"] or after["accepted"] or after["source_lines"] != [12]:
                raise AssertionError("real-date tightening differs from its explicit expectation")
        elif (before["accepted"], before["source_lines"]) != (after["accepted"], after["source_lines"]):
            raise AssertionError(f"diagnostic outcome or primary location differs: {name}")
    print(json.dumps({"result": "PASS", "paired_cases": len(left["cases"]),
                      "intentional_tightenings": ["impossible_date"],
                      "messages": "full producer wording retained in each report"}))


def astrid_slice(args):
    """Reuse canonical source identities only, never old derived edges as output."""
    from otto.ids import RecordRef, SourceLocation
    from otto.records import Record
    from shapes import Engine
    from local_policy import FUNCTIONS, dev_dependencies
    root = Path(args.root).resolve()
    marker = require_disposable(root)
    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    if baseline["identity"]["sha"] != marker["sha"]:
        raise ValueError("baseline and candidate authored SHAs differ")
    records = [Record(RecordRef(row["kind"], row["id"]),
                      SourceLocation(row["path"], row["line"], row["anchor"]),
                      row["title"], row["status"], row["fields"],
                      {k: SourceLocation(*v) for k, v in row["field_locations"].items()})
               for row in baseline["records"] if row["kind"] != "issue"]
    declaration = tomllib.loads((HERE / "astrid.toml").read_text(encoding="utf-8"))
    config = tomllib.loads((root / "otto.toml").read_text(encoding="utf-8"))
    declaration["ledger_issue_types"] = ["bug", "idea", "question", *config.get("issues", {}).get("types", {}), "—"]
    engine = Engine(root, records, declaration, FUNCTIONS)
    findings = engine.errors()
    if findings:
        dump(args.output, {"result": "FAIL", "findings": findings})
        raise AssertionError("candidate slice diagnostics: " + "; ".join(findings))
    wanted = sorted(tuple(edge) for edge in baseline["edges"] if edge[1] in ("addresses", "listed-in"))
    actual = sorted(edge_tuple(edge) for edge in engine.edges())
    if actual != wanted:
        raise AssertionError("located project-gap or frozen issue edges differ")
    for identity, rows in baseline["task_rows"].items():
        record = engine.by_ref[RecordRef("project", identity)]
        selected = engine.table(record, "Tasks")
        actual_rows = [{"key": row.key, "line": row.source.line, "cells": row.cells,
                        "well_formed": row.well_formed} for row in selected.rows]
        if actual_rows != rows:
            raise AssertionError(f"task rows differ for project:{identity}")
    owner = RecordRef("project", "107")
    hp = engine.row(__import__("shapes").RowAddress(owner, "Tasks", "HP-1"))
    refs = dev_dependencies(engine, owner, hp.cells["Depends on"])
    expected_refs = [("66", "CC-13b"), ("66", "CC-14"), ("70", "CC-7d"), ("67", "CS-13")]
    if [(ref.owner.id, ref.key) for ref in refs] != expected_refs:
        raise AssertionError("HP-1 reference resolution differs")
    external = engine.external_records()
    before_issues = sorted((r["id"], r["path"], r["line"]) for r in baseline["records"] if r["kind"] == "issue")
    after_issues = sorted((r.ref.id, r.source.path, r.source.line) for r in external)
    if before_issues != after_issues:
        raise AssertionError("external issue identities or first provenance differ")
    result = {"result": "PASS", "head": marker["sha"],
              "bound_projects": sum(r.ref.kind == "project" for r in engine.records),
              "edge_counts": dict(Counter(edge.kind for edge in engine.edges())),
              "issues": len(external), "hp1": [
                  {"owner": str(ref.owner), "table": ref.table, "key": ref.key,
                   "path": engine.row(ref).source.path, "line": engine.row(ref).source.line,
                   "progress": engine.row(ref).cells["Progress"]} for ref in refs],
              "readiness": "not evaluated; astrid-dev owns closure and carry policy"}
    dump(args.output, result)
    print(json.dumps({key: value for key, value in result.items() if key != "hp1"}))


def audit(args):
    root = Path(args.root).resolve()
    marker = require_disposable(root)
    if marker["consumer"] == "marketing" and marker["role"] == "candidate":
        if (root / "scripts/workspace.py").exists():
            raise AssertionError("old producer is still executable at its configured path")
        data = tomllib.loads((root / "otto.toml").read_text(encoding="utf-8"))
        if data["adapters"]["module"] != "scripts/ds1/provider.py":
            raise AssertionError("candidate is not using the declared provider")
    print(json.dumps({"result": "PASS", "isolation": marker}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("prepare")
    command.add_argument("--consumer", choices=["marketing", "astrid"], required=True)
    command.add_argument("--source", required=True)
    command.add_argument("--sha", required=True)
    command.add_argument("--target", required=True)
    for name in ("snapshot", "astrid-slice", "audit"):
        command = commands.add_parser(name)
        command.add_argument("--root", required=True)
        if name != "audit":
            command.add_argument("--output", required=True)
        if name == "snapshot":
            command.add_argument("--records-only", action="store_true")
        if name == "astrid-slice":
            command.add_argument("--baseline", required=True)
    for name in ("compare", "diagnostics-compare"):
        command = commands.add_parser(name)
        command.add_argument("--baseline", required=True)
        command.add_argument("--candidate", required=True)
    args = parser.parse_args()
    {"prepare": prepare, "snapshot": snapshot, "compare": compare,
     "diagnostics-compare": diagnostics_compare,
     "astrid-slice": astrid_slice, "audit": audit}[args.command](args)


if __name__ == "__main__":
    main()
