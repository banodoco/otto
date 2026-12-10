"""Syntax, manifest closure and measured lines; never imports the prototype."""
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import tomllib


ROOT = Path(__file__).resolve().parent
GROUPS = {
    "engine": {"shapes.py", "projections.py"},
    "bridge": {"provider.py"},
    "named_local_policy": {"local_policy.py"},
    "fixtures": {"test_core_cases.py", "test_marketing_cases.py", "test_harness_cases.py", "diagnostic_cases.py"},
    "proof_tools": {"manager.py", "run_manager.py", "retained_checks.py",
                    "heading_locator_probe.py", "static_check.py"},
    "declarations": {"astrid.toml", "marketing.toml"},
}


def main():
    files, tests, totals = [], [], Counter()
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.suffix not in (".py", ".toml", ".json", ".md"):
            continue
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        kind = "documentation" if path.suffix == ".md" else "data"
        for label, names in GROUPS.items():
            if path.name in names:
                kind = label
        if path.suffix == ".py":
            parsed = ast.parse(text, filename=str(path))
            compile(parsed, str(path), "exec")
            if path.name == "run_manager.py":
                for node in parsed.body:
                    if (isinstance(node, ast.Assign)
                            and any(isinstance(target, ast.Name) and target.id in
                                    {"ENVIRONMENT_PROBE", "PACKAGE_PROBE"} for target in node.targets)):
                        compile(ast.literal_eval(node.value), str(path) + ":inline-probe", "exec")
            for node in ast.walk(parsed):
                if isinstance(node, ast.ClassDef):
                    tests.extend(f"{path.name}:{node.name}.{method.name}"
                                 for method in node.body
                                 if isinstance(method, ast.FunctionDef) and method.name.startswith("test_"))
        elif path.suffix == ".toml":
            tomllib.loads(text)
        elif path.suffix == ".json":
            json.loads(text)
        lines = len(raw.splitlines())
        totals[kind] += lines
        files.append({"path": str(path.relative_to(ROOT)), "group": kind,
                      "lines": lines, "nonblank_lines": sum(bool(line.strip()) for line in text.splitlines()),
                      "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    mapping = json.loads((ROOT / "fixtures/ad1-script-map.json").read_text())
    paths = [row["path"] for row in mapping["paths"]]
    assert len(paths) == len(set(paths)) == mapping["counts"]["all_paths"] == 352
    assert sum(row["individually_named_in_ad1"] for row in mapping["paths"]) == 41
    allowed = {"declared", "named-local-function", "domain-logic"}
    assert all(row["classification"] and set(row["classification"]) <= allowed for row in mapping["paths"])
    declared = {name for names in GROUPS.values() for name in names}
    assert declared <= {path.name for path in ROOT.iterdir() if path.is_file()}
    report = {"result": "PASS", "boundary": "syntax/static inventory only; zero prototype imports or executions",
              "files": files, "line_totals": dict(totals), "fixture_methods": len(tests), "test_ids": tests,
              "ad1_paths": len(paths), "ad1_individually_named": 41}
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
