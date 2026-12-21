#!/usr/bin/env python3
"""Deterministic structural + AST extractor for the Otto ground-truth inventory.

Reads read-only snapshots under ``--src-dir`` and writes
``<--work-dir>/baseline.json``.

Sources (never mutated; snapshots were produced with `git archive`):
  otto                     -> the framework repo  (config [target].repo)      [target].ref
  astrid-dev               -> the astrid_dev consumer repo ([[consumers]])    its ref
  astrid-marketing-main    -> the mkt_main consumer repo                      its ref
  astrid-marketing-v05     -> the mkt_adopt consumer repo                     its ref

Determinism: every collection is sorted; TOML/AST parsing only; no clock, no
network, no environment reads. Re-running yields byte-identical JSON.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

# Introspection imports otto.cli from the snapshot; never leave .pyc files there.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory_config  # noqa: E402

# Paths and repo identities are resolved in main() from --config / --src-dir /
# --work-dir; these placeholders are never used once main() runs.
SRC = Path(inventory_config.DEFAULT_SRC_DIRNAME)
WORK = Path(inventory_config.DEFAULT_WORK_DIRNAME)

OTTO = SRC / "otto"
ASTRID_DEV = SRC / "astrid-dev"
MKT_MAIN = SRC / "astrid-marketing-main"
MKT_V05 = SRC / "astrid-marketing-v05"

OTTO_REPO = OTTO
ASTRID_DEV_REPO = ASTRID_DEV
MARKETING_REPO = MKT_MAIN

OTTO_REF = "origin/main"
ASTRID_DEV_REF = "origin/main"
MKT_MAIN_REF = "origin/main"
MKT_V05_REF = "refs/remotes/origin/adoption/v0.5.0"

# Commit the task names as "astrid-dev's pin" plus the pin astrid-dev actually
# declares in its own otto.toml (recorded for honesty: they differ).
ASTRID_DEV_PIN = "a66b18d291058e811943e3abf9dc4bf4fe714920"
ASTRID_DEV_DECLARED_PIN = "d0eb3775714513accd155825ba89aaab6acbc8ee"
MKT_V03_PIN = "2c444949cf8a691431345c2199ca7df08ca8b65c"
MKT_V05_PIN = "31249c4d46c88c55825c4fba2be005d4b02bbcd2"

PIN_LABELS = [
    ("v0.3.0", MKT_V03_PIN, "otto pin declared by astrid-marketing main (v0.3.0)"),
    ("v0.5.0", MKT_V05_PIN, "otto pin declared by astrid-marketing adoption/v0.5.0"),
    ("astrid-dev-pin", ASTRID_DEV_PIN, "otto commit named as astrid-dev's pin"),
    ("astrid-dev-declared-pin", ASTRID_DEV_DECLARED_PIN,
     "otto commit astrid-dev/otto.toml actually declares"),
]

# Ref metadata captured from the live astrid-marketing clone before it was
# deleted, then re-verified against https://github.com/banodoco/astrid-marketing
# (`git ls-remote --heads` + the commits API, 2026-12-20).
MARKETING_MAIN_CAPTURED = {
    "ref": "origin/main",
    "commit": "6f79e4fb48bb46abce85da1ce64d4ecde7f4359b",
    "date": "2026-12-15T01:29:03+00:00",
    "subject": "Record the R22d restore from main through Git LFS",
    "tags": [],
    "captured_from": "live clone (before deletion)",
    "verified_remotely": True,
}
MARKETING_V05_CAPTURED = {
    "ref": "refs/remotes/origin/adoption/v0.5.0",
    "commit": "908f579920be7ebb7713527dcb038bd50b2e0c15",
    "date": "2026-12-15T17:56:11+01:00",
    "subject": "Adopt Otto v0.5.0 declared workspace shapes (DS-9)",
    "tags": [],
    "captured_from": "live clone (before deletion)",
    "verified_remotely": True,
}
MARKETING_REMOTE = {
    "url": "https://github.com/banodoco/astrid-marketing",
    "queried": "2026-12-20",
    "refs/heads/adoption/v0.5.0": "908f579920be7ebb7713527dcb038bd50b2e0c15",
    "refs/heads/main": "b6c1df431894cf62c657c6bce7e6276ab5594e85",
    "main_advanced_since_snapshot": {
        "snapshot_commit": "6f79e4fb48bb46abce85da1ce64d4ecde7f4359b",
        "remote_main_commit": "b6c1df431894cf62c657c6bce7e6276ab5594e85",
        "commits_ahead": 4,
    },
    "note": "the adoption/v0.5.0 ref is unchanged; remote main has moved 4 commits "
            "past the snapshot ref, which is why the local remote-tracking ref was stale",
}


PY_EXT = ".py"
INTERNAL_ROOTS = ("otto", "deploy", "scripts")


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True, capture_output=True, text=True,
    )
    return out.stdout


def git_ok(repo: Path, *args: str) -> tuple[int, str]:
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True,
    )
    return out.returncode, out.stdout.strip()


def commit_meta(repo: Path, ref: str) -> dict:
    raw = git(repo, "log", "-1", "--format=%H%x1f%cI%x1f%s", ref).strip()
    sha, date, subject = raw.split("\x1f", 2)
    tags = [t for t in git(repo, "tag", "--points-at", sha).split("\n") if t]
    return {"ref": ref, "commit": sha, "date": date, "subject": subject,
            "tags": sorted(tags)}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def file_lines(path: Path) -> tuple[int, int]:
    """(loc, nonblank_loc) — pure text split, deterministic."""
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    return len(lines), sum(1 for line in lines if line.strip())


def walk_files(root: Path, suffixes: tuple[str, ...] | None = None) -> list[Path]:
    found = [p for p in root.rglob("*")
             if p.is_file() and "__pycache__" not in p.parts]
    if suffixes is not None:
        found = [p for p in found if p.suffix in suffixes or p.name in suffixes]
    return sorted(found)


def rel(path: Path, root: Path | None = None) -> str:
    return path.relative_to(root if root is not None else OTTO).as_posix()


def dotted_from_rel(rel_path: str) -> str:
    parts = rel_path[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


# --------------------------------------------------------------------------- #
# 1. meta + pin availability
# --------------------------------------------------------------------------- #
def build_meta() -> dict:
    snapshots = {}
    for name, root in (("otto", OTTO), ("astrid-dev", ASTRID_DEV),
                       ("astrid-marketing-main", MKT_MAIN),
                       ("astrid-marketing-v05", MKT_V05)):
        files = walk_files(root)
        snapshots[name] = {
            "path": str(root),
            "file_count": len(files),
            "bytes": sum(p.stat().st_size for p in files),
        }
    marketing_repo = {
        "repo": str(MARKETING_REPO),
        "source_repo_status": "snapshot-based: the astrid-marketing working clone is not "
                              "present in this workspace, so the local snapshots and the "
                              "captured remote metadata below are the source of record.",
        "origin/main": MARKETING_MAIN_CAPTURED,
        "remote_verification": MARKETING_REMOTE,
    }
    meta = {
        "generated_by": "extract_baseline.py",
        "snapshot_root": str(SRC),
        "repos": {
            "otto": {"repo": str(OTTO_REPO), **commit_meta(OTTO_REPO, OTTO_REF)},
            "astrid-dev": {"repo": str(ASTRID_DEV_REPO),
                           **commit_meta(ASTRID_DEV_REPO, ASTRID_DEV_REF)},
            "astrid-marketing": marketing_repo,
            "astrid-marketing-v05": {
                "repo": str(MARKETING_REPO),
                "source_repo_status": "snapshot-based (see origin/main)",
                MKT_V05_REF: MARKETING_V05_CAPTURED,
            },
        },
        "snapshots": snapshots,
        "snapshot_notes": [
            "Snapshots are `git archive <ref> | tar -x` materialisations: no .git directory, "
            "no working-tree mutation of any source repository.",
            "astrid-marketing snapshots exclude projects/** and resources/video/** (media weight); "
            "every .py and .sh file is still present via a second archive pathspec.",
            "The astrid-marketing source clone is not present in this workspace; snapshot "
            "bytes and captured ref metadata are the source of record.",
        ],
        "pin_flag_map": {
            "existed_at_v03": "v0.3.0 (otto pin declared by astrid-marketing main)",
            "existed_at_v05": "v0.5.0 (otto pin declared by astrid-marketing "
                              "adoption/v0.5.0)",
            "existed_at_astrid_dev_pin": "astrid-dev-declared-pin = "
                                         + ASTRID_DEV_DECLARED_PIN
                                         + " (what astrid-dev/otto.toml declares)",
            "existed_at_astrid_dev_task_named_pin": "astrid-dev-pin = "
                                                    + ASTRID_DEV_PIN
                                                    + " (the commit the task brief named)",
        },
        "pins": {},
    }
    for label, sha, description in PIN_LABELS:
        code, kind = git_ok(OTTO_REPO, "cat-file", "-t", sha)
        exists = code == 0 and kind == "commit"
        entry = {
            "sha": sha,
            "description": description,
            "exists_in_otto_object_store": exists,
        }
        if exists:
            commit = commit_meta(OTTO_REPO, sha)
            entry["date"] = commit["date"]
            entry["subject"] = commit["subject"]
            entry["tags_pointing_at_it"] = commit["tags"]
            rc, refs = git_ok(OTTO_REPO, "for-each-ref", "--contains", sha,
                              "--format=%(refname)")
            entry["reachable_from_ref_count"] = len(refs.splitlines()) if rc == 0 else 0
            rc, count = git_ok(OTTO_REPO, "rev-list", "--count", f"{sha}..origin/main")
            entry["commits_between_pin_and_otto_main"] = int(count) if rc == 0 else None
            rc, tree = git_ok(OTTO_REPO, "ls-tree", "-r", "--name-only", sha)
            entry["file_count_at_pin"] = len(tree.splitlines()) if rc == 0 else None
        else:
            entry["note"] = ("commit object is not present in otto's git object store: "
                             "no pin check possible")
        meta["pins"][label] = entry
    return meta


def build_pin_presence(meta: dict) -> dict:
    """Per-file presence of every otto@origin/main path at each pin."""
    main_files = sorted(rel(p, OTTO) for p in walk_files(OTTO))
    main_set = set(main_files)
    presence = {}
    for label, sha, _ in PIN_LABELS:
        if not meta["pins"][label]["exists_in_otto_object_store"]:
            presence[label] = {"sha": sha, "available": False}
            continue
        rc, tree = git_ok(OTTO_REPO, "ls-tree", "-r", "--name-only", sha)
        pin_files = set(tree.splitlines()) if rc == 0 else set()
        presence[label] = {
            "sha": sha,
            "available": True,
            "present": sorted(main_set & pin_files),
            "absent": sorted(main_set - pin_files),
            "removed_since_pin": sorted(pin_files - main_set),
        }
    return {"main_files": main_files, "presence": presence}


# --------------------------------------------------------------------------- #
# 2. python module graph over the otto snapshot
# --------------------------------------------------------------------------- #
class PyGraph:
    """Import graph for every .py file in the otto snapshot."""

    def __init__(self, root: Path):
        self.root = root
        self.files = sorted(rel(p, root) for p in walk_files(root, (PY_EXT,)))
        self.by_module: dict[str, str] = {}
        for f in self.files:
            self.by_module[dotted_from_rel(f)] = f
        self.imports: dict[str, set[str]] = {f: set() for f in self.files}
        self.stdlib: dict[str, set[str]] = {f: set() for f in self.files}
        self.third_party: dict[str, set[str]] = {f: set() for f in self.files}
        for f in self.files:
            self._scan(f)
        self.imported_by: dict[str, set[str]] = {f: set() for f in self.files}
        for f, deps in self.imports.items():
            for dep in deps:
                self.imported_by.setdefault(dep, set()).add(f)

    def _resolve_absolute(self, name: str) -> list[str]:
        """Longest importable prefix of a dotted name that names a real file."""
        parts = name.split(".")
        for i in range(len(parts), 0, -1):
            module = ".".join(parts[:i])
            if module in self.by_module:
                return [self.by_module[module]]
            probe = "/".join(parts[:i])
            for candidate in (f"{probe}/__init__.py", f"{probe}.py"):
                if (self.root / candidate).is_file():
                    return [candidate]
        return []

    def _resolve_relative(self, file_rel: str, level: int, tail: str) -> list[str]:
        parts = file_rel.split("/")[:-1]
        up = level - 1
        base = parts[: len(parts) - up] if up else list(parts)
        candidate = base + ([tail.replace(".", "/")] if tail else [])
        out = []
        for probe in ("/".join(candidate) + ".py", "/".join(candidate) + "/__init__.py"):
            if probe and (self.root / probe).is_file():
                out.append(probe)
        return out

    def _scan(self, file_rel: str) -> None:
        try:
            tree = ast.parse(read_text(self.root / file_rel))
        except SyntaxError:
            return
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    for target in self._resolve_absolute(alias.name):
                        self.imports[file_rel].add(target)
                    if top not in self.by_module and top not in ("otto", "deploy", "scripts"):
                        (self.stdlib if top in sys.stdlib_module_names
                         else self.third_party)[file_rel].add(top)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    targets = self._resolve_relative(file_rel, node.level, node.module or "")
                    # `from . import a` may name submodules
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        sub = self._resolve_relative(
                            file_rel, node.level, (node.module + "." + alias.name)
                            if node.module else alias.name)
                        targets.extend(sub)
                elif node.module:
                    targets = self._resolve_absolute(node.module)
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        targets.extend(self._resolve_absolute(f"{node.module}.{alias.name}"))
                    top = node.module.split(".")[0]
                    if top not in self.by_module and top not in ("otto", "deploy", "scripts"):
                        (self.stdlib if top in sys.stdlib_module_names
                         else self.third_party)[file_rel].add(node.module)
                else:
                    targets = []
                for target in targets:
                    if target != file_rel:
                        self.imports[file_rel].add(target)


def public_api(path: Path) -> tuple[int, list[str], list[str], list[str]]:
    """(public_api_count, exports, classes, top_functions)."""
    try:
        tree = ast.parse(read_text(path))
    except SyntaxError:
        return 0, [], [], []
    exports: list[str] = []
    classes: list[str] = []
    functions: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    try:
                        value = ast.literal_eval(node.value)
                    except (ValueError, SyntaxError):
                        value = None
                    if isinstance(value, (list, tuple)):
                        exports = [str(v) for v in value]
    public_classes = [c for c in classes if not c.startswith("_")]
    public_functions = [f for f in functions if not f.startswith("_")]
    count = len(exports) if exports else len(public_classes) + len(public_functions)
    return count, exports, classes, functions


# --------------------------------------------------------------------------- #
# 3. code units
# --------------------------------------------------------------------------- #
def unit(path: str, area: str, kind: str, files: list[str]) -> dict:
    return {"path": path, "area": area, "artifact_kind": kind, "files": sorted(files)}


def collect_units() -> tuple[list[dict], set[str]]:
    otto_files = sorted(rel(p) for p in walk_files(OTTO))
    suffix_of = {f: Path(f).suffix for f in otto_files}
    units: list[dict] = []
    consumed: set[str] = set()

    def take(files: list[str]) -> None:
        consumed.update(files)

    # --- otto package python modules (starter handled separately) ------------
    for f in otto_files:
        if not f.startswith("otto/") or suffix_of[f] != PY_EXT:
            continue
        if f.startswith("otto/starter/"):
            continue
        units.append(unit(f, f.rsplit("/", 1)[0], "python-module", [f]))
        take([f])

    # --- otto/starter scaffold ---------------------------------------------
    starter = [f for f in otto_files if f.startswith("otto/starter/")]
    units.append(unit("otto/starter/", "otto/starter", "scaffold", starter))
    take(starter)

    # --- deploy ------------------------------------------------------------
    for f in otto_files:
        if not f.startswith("deploy/"):
            continue
        if suffix_of[f] == PY_EXT:
            units.append(unit(f, f.rsplit("/", 1)[0], "python-module", [f]))
        else:
            units.append(unit(f, f.rsplit("/", 1)[0], "deploy-doc", [f]))
        take([f])

    # --- scripts -----------------------------------------------------------
    for f in otto_files:
        if not f.startswith("scripts/"):
            continue
        kind = "python-script" if suffix_of[f] == PY_EXT else "config"
        units.append(unit(f, "scripts", kind, [f]))
        take([f])

    # --- templates ---------------------------------------------------------
    for f in otto_files:
        if not f.startswith("templates/"):
            continue
        if f.count("/") == 1:
            units.append(unit(f, "templates", "template-root", [f]))
        else:
            sub = "/".join(f.split("/")[:2])
            units.append(unit(sub + "/", sub, "template-pack", [f]))
        take([f])

    # --- guidance ----------------------------------------------------------
    core_docs = [f for f in otto_files
                 if f.startswith("guidance/") and f.count("/") == 1]
    if core_docs:
        units.append(unit("guidance/core-docs", "guidance", "guidance-docs", core_docs))
        take(core_docs)
    for f in otto_files:
        if f.startswith("guidance/") and f.count("/") > 1:
            sub = "/".join(f.split("/")[:2])
            units.append(unit(sub + "/", sub, "guidance-pack", [f]))
            take([f])

    # --- integrations/issue-channel ---------------------------------------
    prefix = "integrations/issue-channel/"
    for f in otto_files:
        if not f.startswith(prefix):
            continue
        tail = f[len(prefix):]
        if "/" not in tail:
            units.append(unit(prefix, "integrations/issue-channel",
                              "integration-doc", [f]))
            take([f])
            continue
        top = tail.split("/")[0]
        if top in ("adapters", "integrations"):
            sub = prefix + "/".join(tail.split("/")[:2]) + "/"
            area = sub.rstrip("/")
        else:
            sub = prefix + top + "/"
            area = sub.rstrip("/")
        units.append(unit(sub, area, f"integration-{top}", [f]))
        take([f])

    # --- workflows ---------------------------------------------------------
    for f in otto_files:
        if f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml")):
            units.append(unit(f, ".github/workflows", "workflow", [f]))
            take([f])

    # --- docs --------------------------------------------------------------
    for f in otto_files:
        if f.startswith("docs/"):
            units.append(unit(f, "docs", "doc", [f]))
            take([f])

    # --- repo root + packaging + examples ----------------------------------
    for f in otto_files:
        if "/" in f:
            continue
        kind = "packaging" if f == "pyproject.toml" else (
            "repo-meta" if f in ("LICENSE", ".gitignore") else "doc")
        units.append(unit(f, ".", kind, [f]))
        take([f])
    for f in otto_files:
        if f.startswith("examples/"):
            if f.count("/") == 1:
                units.append(unit(f, "examples", "example-config", [f]))
            else:
                sub = "/".join(f.split("/")[:2])
                units.append(unit(sub + "/", sub, "example-pack", [f]))
            take([f])

    # --- dev/ structural rows (do not explode 282 project files) -----------
    dev_rows = [
        ("dev/otto.toml", "dev", "dev-config",
         lambda f: f in ("dev/otto.toml", "dev/otto-version.txt",
                         "dev/model-allocation.yaml", "dev/model-routing.yaml")),
        ("dev/dispatch_rules.py", "dev", "python-module",
         lambda f: f == "dev/dispatch_rules.py"),
        ("dev/transitions/", "dev/transitions", "dev-transitions",
         lambda f: f.startswith("dev/transitions/")),
        ("dev/pipelines/", "dev/pipelines", "dev-pipelines",
         lambda f: f.startswith("dev/pipelines/")),
        ("dev/hosts/", "dev/hosts", "dev-hosts",
         lambda f: f.startswith("dev/hosts/")),
        ("dev/agent/", "dev/agent", "dev-agent-docs",
         lambda f: f.startswith("dev/agent/")),
        ("dev/projects/", "dev/projects", "dev-project-records",
         lambda f: f.startswith("dev/projects/")),
        ("dev/records/", "dev", "dev-records",
         lambda f: f.startswith("dev/") and not f.startswith(
             ("dev/transitions/", "dev/pipelines/", "dev/hosts/", "dev/agent/",
              "dev/projects/"))
         and f not in ("dev/otto.toml", "dev/otto-version.txt",
                       "dev/model-allocation.yaml", "dev/model-routing.yaml",
                       "dev/dispatch_rules.py")),
    ]
    for path, area, kind, predicate in dev_rows:
        files = [f for f in otto_files if predicate(f)]
        units.append(unit(path, area, kind, files))
        take(files)

    # --- github metadata (issue templates etc.; workflows handled above) ----
    for f in otto_files:
        if f.startswith(".github/") and f not in consumed:
            units.append(unit(f, ".github", "github-meta", [f]))
            take([f])

    # One row per unit path: files that resolved to the same unit are merged
    # (e.g. every file under integrations/issue-channel/adapters/omp/).
    merged: dict[tuple[str, str, str], dict] = {}
    for u in units:
        key = (u["path"], u["area"], u["artifact_kind"])
        if key in merged:
            merged[key]["files"] = sorted(set(merged[key]["files"]) | set(u["files"]))
        else:
            merged[key] = {**u, "files": sorted(u["files"])}
    return list(merged.values()), consumed


def measure_units(units: list[dict], graph: PyGraph, presence_sets: dict,
                  tests_by_module: dict) -> list[dict]:
    # Two astrid-dev Otto pins exist and they differ:
    #   astrid-dev-declared-pin = d0eb3775 (what astrid-dev/otto.toml declares)
    #   astrid-dev-pin          = a66b18d2 (the commit the task brief named)
    pin_labels = {
        "existed_at_v03": "v0.3.0",
        "existed_at_v05": "v0.5.0",
        "existed_at_astrid_dev_pin": "astrid-dev-declared-pin",
        "existed_at_astrid_dev_task_named_pin": "astrid-dev-pin",
    }
    coverage_labels = ("v0.3.0", "v0.5.0", "astrid-dev-pin", "astrid-dev-declared-pin")
    out = []
    for u in units:
        paths = [OTTO / f for f in u["files"]]
        loc = nonblank = size = 0
        for p in paths:
            a, b = file_lines(p)
            loc += a
            nonblank += b
            size += p.stat().st_size
        py_files = [f for f in u["files"] if f.endswith(PY_EXT)]
        classes: list[str] = []
        functions: list[str] = []
        exports: list[str] = []
        api = 0
        for f in py_files:
            a, e, c, fn = public_api(OTTO / f)
            api += a
            exports.extend(e)
            classes.extend(c)
            functions.extend(fn)
        internal: set[str] = set()
        stdlib: set[str] = set()
        third: set[str] = set()
        imported_by: set[str] = set()
        for f in py_files:
            internal |= graph.imports.get(f, set())
            stdlib |= graph.stdlib.get(f, set())
            third |= graph.third_party.get(f, set())
            imported_by |= graph.imported_by.get(f, set())
        test_files: set[str] = set()
        test_loc = 0
        for f in py_files:
            info = tests_by_module.get(f)
            if info:
                test_files |= set(info["test_files"])
                test_loc += info["test_loc"]
        row = {
            "path": u["path"],
            "area": u["area"],
            "artifact_kind": u["artifact_kind"],
            "file_count": len(u["files"]),
            "loc": loc,
            "nonblank_loc": nonblank,
            "bytes": size,
            "files": u["files"],
        }
        for key, label in pin_labels.items():
            info = presence_sets.get(label)
            if not info or not info.get("available", True):
                row[key] = None
                continue
            present = set(info["present"])
            row[key] = all(f in present for f in u["files"])
        row["pin_coverage"] = {}
        for label in coverage_labels:
            info = presence_sets.get(label, {})
            if not info.get("available", True):
                row["pin_coverage"][label] = "pin unavailable"
                continue
            present = set(info["present"])
            have = sum(1 for f in u["files"] if f in present)
            row["pin_coverage"][label] = f"{have}/{len(u['files'])}"
        row.update({
            "python_file_count": len(py_files),
            "public_api_count": api if py_files else None,
            "exports": sorted(set(exports)) if py_files else None,
            "classes": classes if py_files else None,
            "top_functions": functions[:15] if py_files else None,
            "internal_imports": sorted(internal) if py_files else None,
            "imported_by": sorted(imported_by) if py_files else None,
            "stdlib_imports": sorted(stdlib) if py_files else None,
            "third_party_imports": sorted(third) if py_files else None,
            "test_files": sorted(test_files) if py_files else None,
            "test_file_count": len(test_files) if py_files else None,
            "test_loc": test_loc if py_files else None,
        })
        out.append(row)
    return sorted(out, key=lambda r: r["path"])


# --------------------------------------------------------------------------- #
# 4. CLI extraction
# --------------------------------------------------------------------------- #
def cli_identifier_modules(tree: ast.AST) -> dict[str, str]:
    """`from .x import y` identifier -> repo-relative module file in cli.py."""
    ident_to_module: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = "/" + alias.name.replace(".", "/") + ".py"
                if (OTTO / target[1:]).is_file():
                    ident_to_module[alias.asname or alias.name.split(".")[0]] = target[1:]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = "/".join(["otto"] + ((node.module or "").split(".")
                                            if node.module else []))
            elif node.module:
                base = node.module.replace(".", "/")
            else:
                continue
            for alias in node.names:
                for probe in (f"{base}/{alias.name}.py", f"{base}/{alias.name}/__init__.py",
                              f"{base}.py", f"{base}/__init__.py"):
                    if (OTTO / probe).is_file():
                        ident_to_module.setdefault(alias.asname or alias.name, probe)
                        break
    return ident_to_module


def cli_dispatch_fragments(tree: ast.AST, lines: list[str]) -> dict[tuple[str, ...], str]:
    """`if args.command == "X"` / `if args.<x>_command == "y"` source blocks."""
    fragments: dict[tuple[str, ...], str] = {}
    mains = [n for n in tree.body
             if isinstance(n, ast.FunctionDef) and n.name == "main"]
    if not mains:
        return fragments

    def condition_path(test: ast.AST) -> str | None:
        if (isinstance(test, ast.Compare) and isinstance(test.left, ast.Attribute)
                and len(test.comparators) == 1
                and isinstance(test.comparators[0], ast.Constant)
                and isinstance(test.comparators[0].value, str)):
            return test.comparators[0].value
        return None

    def walk(stmts: list[ast.stmt], path: tuple[str, ...]) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.If):
                name = condition_path(stmt.test)
                new_path = path + (name,) if name else path
                fragment = "\n".join(lines[stmt.lineno - 1:stmt.end_lineno])
                fragments[new_path] = fragments.get(new_path, "") + fragment + "\n"
                walk(stmt.body, new_path)
                walk(stmt.orelse, path)
            elif isinstance(stmt, (ast.For, ast.While, ast.With, ast.Try)):
                for field in ("body", "orelse", "finalbody"):
                    inner = getattr(stmt, field, None)
                    if inner:
                        walk(inner, path)
                for handler in getattr(stmt, "handlers", []):
                    walk(handler.body, path)

    walk(mains[0].body, ())
    return fragments


def runtime_command_tree() -> tuple[list[dict] | None, str | None]:
    """Build otto/cli.py's real parser and read the command tree off argparse."""
    import argparse
    import contextlib
    import importlib
    import inspect
    import io

    sys.dont_write_bytecode = True
    root = str(OTTO)
    inserted = root not in sys.path
    if inserted:
        sys.path.insert(0, root)
    sites: dict[int, tuple[str, str, int]] = {}
    original = argparse._SubParsersAction.add_parser

    def patched(self, name, **kwargs):
        parser = original(self, name, **kwargs)
        try:
            frame = inspect.stack()[1]
            sites[id(parser)] = (frame.filename, frame.function, frame.lineno)
        except Exception:  # pragma: no cover - defensive
            sites[id(parser)] = ("", "", 0)
        return parser

    argparse._SubParsersAction.add_parser = patched
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            cli = importlib.import_module("otto.cli")
            parser = cli._parser()
    except Exception as exc:  # importable or not, fall back to static analysis
        return None, f"{type(exc).__name__}: {exc}"
    finally:
        argparse._SubParsersAction.add_parser = original
        if inserted:
            try:
                sys.path.remove(root)
            except ValueError:
                pass

    entries: list[dict] = []

    def walk(node, path: tuple[str, ...]) -> None:
        for action in node._actions:
            if not isinstance(action, argparse._SubParsersAction):
                continue
            helps = {a.dest: a.help for a in getattr(action, "_choices_actions", [])}
            for name, sub in action.choices.items():
                file_name, function, lineno = sites.get(id(sub), ("", "", 0))
                if file_name.startswith(str(OTTO) + "/"):
                    file_name = file_name[len(str(OTTO)) + 1:]
                entries.append({
                    "command": " ".join(path + (name,)),
                    "name": name,
                    "parent": " ".join(path) or None,
                    "level": len(path) + 1,
                    "help": helps.get(name),
                    "dest": action.dest,
                    "options": sorted({opt for a in sub._actions for opt in a.option_strings}),
                    "positionals": sorted({a.dest for a in sub._actions
                                           if not a.option_strings and a.dest != "help"}),
                    "registered_in": file_name or None,
                    "registered_function": function or None,
                    "registered_lineno": lineno or None,
                })
                walk(sub, path + (name,))

    walk(parser, ())
    return entries, None


def static_command_tree(tree: ast.AST, lines: list[str],
                        ident_to_module: dict[str, str]) -> list[dict]:
    """Fallback: read `add_parser` calls out of `_parser()` with ast."""
    commands: list[dict] = []
    subparser_owner: dict[str, str] = {}

    def loop_bindings(node: ast.For) -> list[dict[str, str]]:
        iterable = node.iter
        if not isinstance(iterable, (ast.Tuple, ast.List)):
            return []
        out: list[dict[str, str]] = []
        for entry in iterable.elts:
            if not isinstance(entry, (ast.Tuple, ast.List)):
                continue
            values = [e.value for e in entry.elts
                      if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            target = node.target
            if isinstance(target, ast.Name):
                names = [target.id]
            elif isinstance(target, (ast.Tuple, ast.List)):
                names = [e.id for e in target.elts if isinstance(e, ast.Name)]
            else:
                names = []
            out.append({n: v for n, v in zip(names, values)})
        return out

    def handle(stmt: ast.stmt, bindings: dict[str, str], parser_var: str | None) -> None:
        targets: list[str] = []
        value = None
        if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call):
            value = stmt.value
            targets = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            value = stmt.value
        if value is None or not isinstance(value.func, ast.Attribute):
            return
        owner = value.func.value.id if isinstance(value.func.value, ast.Name) else parser_var
        if value.func.attr == "add_subparsers" and targets:
            subparser_owner[targets[0]] = owner
            return
        if value.func.attr != "add_parser":
            return
        name = None
        if value.args:
            arg = value.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                name = arg.value
            elif isinstance(arg, ast.Name):
                name = bindings.get(arg.id)
        if name is None:
            return
        help_text = next((kw.value.value for kw in value.keywords
                          if kw.arg == "help" and isinstance(kw.value, ast.Constant)), None)
        resolved = subparser_owner.get(owner, owner) if owner else None
        commands.append({
            "name": name,
            "parser_var": targets[0] if targets else None,
            "owner_var": resolved,
            "help": help_text,
            "source": "\n".join(lines[stmt.lineno - 1:stmt.end_lineno]),
        })

    def walk_stmts(stmts: list[ast.stmt], bindings: dict[str, str],
                   parser_var: str | None) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.For):
                for binding in loop_bindings(stmt):
                    walk_stmts(stmt.body, {**bindings, **binding}, parser_var)
                walk_stmts(stmt.orelse, bindings, parser_var)
            elif isinstance(stmt, (ast.If, ast.While)):
                walk_stmts(stmt.body, bindings, parser_var)
                walk_stmts(stmt.orelse, bindings, parser_var)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk_stmts(stmt.body, bindings, parser_var)
            else:
                handle(stmt, bindings, parser_var)

    parser_fns = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == "_parser"]
    for fn in parser_fns:
        walk_stmts(fn.body, {}, None)

    var_to_cmd = {c["parser_var"]: c["name"] for c in commands if c["parser_var"]}
    ident_re = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\b")
    entries = []
    for command in commands:
        parent = var_to_cmd.get(command["owner_var"]) if command["owner_var"] != "commands" else None
        modules = sorted({ident_to_module[i] for i in ident_re.findall(command["source"])
                          if i in ident_to_module})
        entries.append({
            "command": f"{parent} {command['name']}" if parent else command["name"],
            "name": command["name"],
            "parent": parent,
            "level": 2 if parent else 1,
            "help": command["help"],
            "dest": None,
            "options": [],
            "positionals": [],
            "registered_in": "otto/cli.py",
            "registered_function": "_parser",
            "registered_lineno": None,
            "delegates_to": modules,
        })
    return sorted(entries, key=lambda e: e["command"])


def extract_cli_files() -> dict:
    """Command tree + delegation: runtime argparse introspection first (the
    authoritative command surface), ast fallback, plus static dispatch analysis."""
    cli_path = OTTO / "otto" / "cli.py"
    source = read_text(cli_path)
    lines = source.splitlines()
    tree = ast.parse(source)
    ident_to_module = cli_identifier_modules(tree)
    fragments = cli_dispatch_fragments(tree, lines)
    runtime, import_error = runtime_command_tree()

    ident_re = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\b")
    # Local helper functions: a dispatch block delegates through them, so their
    # bodies are inlined (to a bounded depth) before identifiers are resolved.
    local_fns = {
        node.name: "\n".join(lines[node.lineno - 1:node.end_lineno])
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    def expand(fragment: str, depth: int = 0) -> set[str]:
        idents = set(ident_re.findall(fragment))
        if depth >= 3:
            return idents
        out = set(idents)
        for ident in idents:
            if ident in local_fns:
                out |= expand(local_fns[ident], depth + 1)
        return out

    def fragment_modules(path: tuple[str, ...]) -> list[str]:
        fragment = fragments.get(path, "")
        return sorted({ident_to_module[i] for i in expand(fragment)
                       if i in ident_to_module})

    if runtime is None:
        entries = static_command_tree(tree, lines, ident_to_module)
        for entry in entries:
            top = (entry["command"].split()[0],)
            entry["delegates_to"] = sorted(set(entry["delegates_to"])
                                           | set(fragment_modules(top)))
    else:
        entries = []
        for entry in runtime:
            top = entry["command"].split()[0]
            modules = set(fragment_modules((top,)))
            if entry["level"] > 1:
                for path in fragments:
                    if path[:1] == (top,) and entry["name"] in path[1:]:
                        modules |= set(fragment_modules(path))
            registered = entry.get("registered_in")
            if registered and registered.startswith(("otto/", "deploy/", "scripts/")):
                modules.add(registered)
            entry["delegates_to"] = sorted(modules)
            entries.append(entry)
        entries.sort(key=lambda e: e["command"])

    epilog_text = ""
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "ArgumentParser"):
            for kw in node.keywords:
                if kw.arg == "epilog" and isinstance(kw.value, ast.Constant):
                    epilog_text = str(kw.value.value)
    top_level = sorted({e["command"].split()[0] for e in entries})
    nested = sorted({e["command"] for e in entries if e["level"] > 1})
    epilog_body = epilog_text.split(":", 1)[1] if ":" in epilog_text else epilog_text
    epilog_commands = [c.strip() for c in epilog_body.split(",") if c.strip()]
    return {
        "source": "otto/cli.py",
        "extraction": "runtime argparse introspection" if runtime is not None
                      else f"ast fallback ({import_error})",
        "import_error": import_error,
        "command_count": len(entries),
        "top_level_commands": top_level,
        "nested_commands": nested,
        "max_depth": max((e["level"] for e in entries), default=0),
        "epilog_declared_commands": epilog_commands,
        "top_level_commands_missing_from_epilog": sorted(
            set(top_level) - {c.split()[0] for c in epilog_commands}),
        "commands": entries,
    }


# --------------------------------------------------------------------------- #
# 5. consumer usage
# --------------------------------------------------------------------------- #
TOML_SECTIONS = [
    "otto", "workspace", "guidance.replacements", "kinds", "boards.types",
    "adapters", "checks", "views", "transitions", "dispatch", "delivery",
    "skills", "check_policies", "paths", "link_anchors", "issues.types",
    "organisation.overrides",
]


def summarise_value(value, depth: int = 0):
    if isinstance(value, dict):
        if depth >= 2:
            return f"<table:{len(value)} keys>"
        return {k: summarise_value(v, depth + 1) for k, v in sorted(value.items())}
    if isinstance(value, list):
        if len(value) > 12:
            return value[:12] + [f"<{len(value) - 12} more>"]
        return [summarise_value(v, depth + 1) for v in value]
    if isinstance(value, str) and len(value) > 200:
        return value[:200] + "…"
    return value


def parse_otto_toml(path: Path) -> dict:
    if not path.is_file():
        return {"present": False, "path": str(path)}
    data = tomllib.loads(read_text(path))
    out = {
        "present": True,
        "path": str(path),
        "top_level_keys": sorted(data.keys()),
        "sections": {},
    }
    for section in TOML_SECTIONS:
        node = data
        found = True
        for part in section.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                found = False
                break
        if not found:
            continue
        if section == "guidance.replacements" and isinstance(node, dict):
            out["sections"][section] = sorted(node.keys())
        elif section in ("kinds", "check_policies", "boards.types", "issues.types",
                         "paths", "link_anchors", "adapters", "checks", "views",
                         "transitions", "dispatch", "delivery", "skills",
                         "workspace", "otto", "organisation.overrides") and isinstance(node, dict):
            out["sections"][section] = sorted(node.keys()) if not section in (
                "otto", "workspace", "adapters", "checks", "views", "transitions",
                "dispatch", "delivery", "skills") else summarise_value(node)
        else:
            out["sections"][section] = summarise_value(node)
    out["pin"] = {
        "commit": (data.get("otto") or {}).get("commit"),
        "tag": (data.get("otto") or {}).get("tag"),
    }
    record_kinds = data.get("record_kinds")
    if isinstance(record_kinds, list):
        out["record_kinds"] = [
            {"name": rk.get("name"), "root": rk.get("root"),
             "files": rk.get("files"), "reader": rk.get("reader"),
             "pack": rk.get("pack", False)}
            for rk in record_kinds if isinstance(rk, dict)
        ]
    relation_kinds = data.get("relation_kinds")
    if isinstance(relation_kinds, list):
        out["relation_kinds"] = [
            {"name": rk.get("name"), "sources": rk.get("sources"),
             "targets": rk.get("targets"), "roles": rk.get("roles"),
             "per_source": rk.get("per_source"), "per_target": rk.get("per_target")}
            for rk in relation_kinds if isinstance(rk, dict)
        ]
    return out


def consumer_python_imports(root: Path, scope: str) -> dict:
    """Every `import otto...` / `from otto... import ...` in the consumer."""
    files = walk_files(root, (PY_EXT,))
    if scope != ".":
        files = [p for p in files if rel(p, root).startswith(scope)]
    modules: dict[str, dict] = {}

    def add(module: str, symbol: str | None, file_rel: str, alias: str | None) -> None:
        entry = modules.setdefault(module, {"files": [], "symbols": [],
                                            "private_symbols": [], "aliases": {}})
        if file_rel not in entry["files"]:
            entry["files"].append(file_rel)
        if symbol:
            if symbol.startswith("_"):
                if symbol not in entry["private_symbols"]:
                    entry["private_symbols"].append(symbol)
            elif symbol not in entry["symbols"]:
                entry["symbols"].append(symbol)
            if alias and alias != symbol:
                entry["aliases"][f"{symbol} as {alias}"] = file_rel

    for path in files:
        file_rel = rel(path, root)
        try:
            tree = ast.parse(read_text(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "otto" or alias.name.startswith("otto."):
                        add(alias.name, None, file_rel, alias.asname)
            elif isinstance(node, ast.ImportFrom):
                if node.module and (node.module == "otto" or node.module.startswith("otto.")):
                    for alias in node.names:
                        add(node.module, "*" if alias.name == "*" else alias.name,
                            file_rel, alias.asname)
    for entry in modules.values():
        entry["files"].sort()
        entry["symbols"].sort()
        entry["private_symbols"].sort()
        entry["aliases"] = dict(sorted(entry["aliases"].items()))
    return dict(sorted(modules.items()))


INVOKE_PATTERNS = [
    re.compile(r"(?:^|[\s|(&`\"'])(?:uvx|uv run|python3? -m|nox -s)\s+otto\s+([a-z][a-z0-9-]*)"
               r"(?:\s+([a-z][a-z0-9-]*))?"),
    re.compile(r"(?:^|[\s|(&`\"'])otto\s+([a-z][a-z0-9-]*)(?:\s+([a-z][a-z0-9-]*))?"),
    re.compile(r"[\"']otto[\"']\s*,\s*[\"']([a-z][a-z0-9-]*)[\"'](?:\s*,\s*[\"']([a-z][a-z0-9-]*)"
               r"[\"'](?!\s*[:=]))?"),
]


def _invocation_keys(text: str, known_commands: set[str],
                     known_subcommands: set[str]) -> set[str]:
    keys = set()
    for pattern in INVOKE_PATTERNS:
        for match in pattern.finditer(text):
            cmd, sub = match.group(1), match.group(2)
            if cmd not in known_commands:
                continue
            key = f"otto {cmd}"
            if sub and sub in known_subcommands:
                key = f"{key} {sub}"
            keys.add(key)
    return keys


def consumer_cli_invocations(root: Path, known_commands: set[str],
                             known_subcommands: set[str]) -> tuple[dict, list[str]]:
    scanned_suffixes = (".yml", ".yaml", ".sh", ".md", ".py", ".toml", ".json", ".txt")
    invocations: dict[str, list[str]] = {}
    files_scanned = []
    for path in walk_files(root):
        if path.suffix not in scanned_suffixes:
            continue
        file_rel = rel(path, root)
        files_scanned.append(file_rel)
        for key in _invocation_keys(read_text(path), known_commands, known_subcommands):
            invocations.setdefault(key, [])
            if file_rel not in invocations[key]:
                invocations[key].append(file_rel)
    for key in invocations:
        invocations[key].sort()
    return dict(sorted(invocations.items())), sorted(files_scanned)


def consumer_workflows(root: Path, known_commands: set[str],
                       known_subcommands: set[str]) -> list[dict]:
    out = []
    wf_dir = root / ".github" / "workflows"
    if not wf_dir.is_dir():
        return out
    for path in sorted(wf_dir.glob("*.yml")) + sorted(wf_dir.glob("*.yaml")):
        text = read_text(path)
        modules = sorted({m for m in re.findall(r"python3?\s+([\w./-]+\.py)", text)})
        jobs = sorted(re.findall(r"^\s{2}([A-Za-z0-9_-]+):\s*$", text, re.M))
        out.append({
            "path": rel(path, root),
            "jobs": jobs,
            "otto_invocations": sorted(_invocation_keys(text, known_commands,
                                                        known_subcommands)),
            "python_scripts_run": modules,
        })
    return out


def build_consumer_usage(known_commands: set[str],
                         known_subcommands: set[str]) -> dict:
    consumers = {
        "astrid-dev": (ASTRID_DEV, ".", "otto.toml",
                       "whole checkout; plans/**/evidence hold historical scripts"),
        "astrid-marketing-main": (MKT_MAIN, ".", "otto.toml",
                                  "whole checkout minus projects/** media and "
                                  "resources/video/** (non-.py assets)"),
        "astrid-marketing-v05": (MKT_V05, ".", "otto.toml",
                                 "whole checkout minus projects/** media and "
                                 "resources/video/** (non-.py assets)"),
        "otto/dev": (OTTO, "dev/", "dev/otto.toml",
                     "Otto's own dev workspace: dev/** only, so its numbers are "
                     "not diluted by the package under test"),
    }
    out = {}
    for name, (root, scope, toml_rel, scope_note) in consumers.items():
        invocations, scanned = consumer_cli_invocations(root, known_commands,
                                                       known_subcommands)
        py_files = walk_files(root, (PY_EXT,))
        if scope != ".":
            py_files = [p for p in py_files if rel(p, root).startswith(scope)]
        out[name] = {
            "root": str(root),
            "python_scope": scope,
            "python_scope_note": scope_note,
            "python_file_count": len(py_files),
            "otto_toml": parse_otto_toml(root / toml_rel),
            "python_imports": consumer_python_imports(root, scope),
            "cli_invocations": invocations,
            "files_scanned_for_invocations": len(scanned),
            "workflow_files": consumer_workflows(root, known_commands,
                                                 known_subcommands),
        }
    return out


# --------------------------------------------------------------------------- #
# 6. tests map
# --------------------------------------------------------------------------- #
def is_test_path(path: str) -> bool:
    parts = path.split("/")
    return "tests" in parts[:-1] or parts[0] == "tests"


def build_tests_map(graph: PyGraph) -> dict:
    test_files = sorted(f for f in graph.files if is_test_path(f))
    entries = []
    by_module: dict[str, dict] = {}
    for f in test_files:
        loc, _ = file_lines(OTTO / f)
        deps = sorted(d for d in graph.imports.get(f, set())
                      if d.split("/")[0] in INTERNAL_ROOTS)
        entries.append({
            "path": f,
            "loc": loc,
            "imported_otto_modules": sorted({dotted_from_rel(d) for d in deps}),
            "imported_otto_files": deps,
        })
        for dep in deps:
            entry = by_module.setdefault(dep, {"test_files": [], "test_loc": 0})
            entry["test_files"].append(f)
            entry["test_loc"] += loc
    for entry in by_module.values():
        entry["test_files"].sort()
    return {
        "test_file_count": len(entries),
        "test_loc": sum(e["loc"] for e in entries),
        "is_test_path": is_test_path,
        "files": entries,
        "by_module": dict(sorted(by_module.items())),
    }


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract the deterministic structural + AST baseline for the Otto inventory."
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)

    global SRC, WORK, OTTO, ASTRID_DEV, MKT_MAIN, MKT_V05
    global OTTO_REPO, ASTRID_DEV_REPO, MARKETING_REPO
    global OTTO_REF, ASTRID_DEV_REF, MKT_MAIN_REF, MKT_V05_REF

    SRC = settings.src_dir
    WORK = settings.work_dir
    OTTO = SRC / "otto"
    ASTRID_DEV = SRC / "astrid-dev"
    MKT_MAIN = SRC / "astrid-marketing-main"
    MKT_V05 = SRC / "astrid-marketing-v05"

    target = settings.target
    OTTO_REPO = Path(target["repo"]).expanduser() if target.get("repo") else OTTO
    OTTO_REF = target.get("ref") or "origin/main"
    ad = settings.consumer("astrid_dev")
    ASTRID_DEV_REPO = Path(ad["repo"]).expanduser() if ad and ad.get("repo") else ASTRID_DEV
    ASTRID_DEV_REF = (ad.get("ref") if ad else None) or "origin/main"
    mk = settings.consumer("mkt_main")
    MARKETING_REPO = Path(mk["repo"]).expanduser() if mk and mk.get("repo") else MKT_MAIN
    MKT_MAIN_REF = (mk.get("ref") if mk else None) or "origin/main"
    mv = settings.consumer("mkt_adopt")
    MKT_V05_REF = (mv.get("ref") if mv else None) or "refs/remotes/origin/adoption/v0.5.0"
    WORK.mkdir(parents=True, exist_ok=True)
    graph = PyGraph(OTTO)
    units, consumed = collect_units()
    meta = build_meta()
    presence = build_pin_presence(meta)
    tests_map = build_tests_map(graph)
    code_units = measure_units(units, graph, presence["presence"],
                              tests_map["by_module"])
    cli = extract_cli_files()
    known = set(cli["top_level_commands"])
    known_sub = {c["name"] for c in cli["commands"] if c["level"] > 1}
    consumer = build_consumer_usage(known, known_sub)

    all_files = set(presence["main_files"])
    test_py_files = {e["path"] for e in tests_map["files"]}
    test_other_files = sorted(
        f for f in all_files if f not in test_py_files and tests_map["is_test_path"](f)
    )
    covered = set(consumed) | test_py_files | set(test_other_files)
    uncovered = sorted(all_files - covered)
    duplicated = sorted({f for f in consumed
                         if sum(1 for u in units if f in u["files"]) > 1})

    baseline = {
        "meta": {**meta,
                 "counts": {
                     "otto_files": len(all_files),
                     "code_units": len(code_units),
                     "python_modules": len(graph.files),
                     "cli_commands": cli["command_count"],
                 }},
        "pin_presence": presence["presence"],
        "coverage_check": {
            "otto_files_total": len(all_files),
            "files_in_code_units": sum(u["file_count"] for u in code_units),
            "uncovered_files": uncovered,
            "files_in_multiple_units": duplicated,
            "test_files": sorted(test_py_files),
            "non_python_test_files": test_other_files,
            "coverage_rule": "every otto@origin/main file sits in exactly one code unit; "
                             "test/fixture files are additionally mapped in tests_map "
                             "(integration test trees are both a code unit and test rows)",
        },
        "code_units": code_units,
        "cli_commands": cli,
        "consumer_usage": consumer,
        "tests_map": {k: v for k, v in tests_map.items() if k != "is_test_path"},
        "import_graph": {
            "module_count": len(graph.files),
            "edge_count": sum(len(v) for v in graph.imports.values()),
            "edges": {f: sorted(deps) for f, deps in sorted(graph.imports.items())
                      if deps},
        },
    }
    payload = json.dumps(baseline, indent=2, sort_keys=True, ensure_ascii=False)
    out_path = WORK / "baseline.json"
    out_path.write_text(payload + "\n", encoding="utf-8")
    digest = hashlib.sha256(payload.encode()).hexdigest()

    # ---- summary ---------------------------------------------------------
    total_loc = sum(u["loc"] for u in code_units)
    total_files = sum(u["file_count"] for u in code_units)
    python_units = [u for u in code_units if u["python_file_count"]]
    consumers = consumer
    private_total = sum(len(v["private_symbols"]) for c in consumers.values()
                        for v in c["python_imports"].values())
    symbol_total = sum(len(v["symbols"]) for c in consumers.values()
                       for v in c["python_imports"].values())
    print("=" * 72)
    print("OTTO INVENTORY BASELINE")
    print("=" * 72)
    print(f"otto ref        {meta['repos']['otto']['commit']}  {meta['repos']['otto']['date']}")
    print(f"otto files      {len(all_files)}   code units {len(code_units)} "
          f"({len(python_units)} python)   python modules {len(graph.files)}")
    print(f"cli             {cli['command_count']} commands "
          f"({len(cli['top_level_commands'])} top-level, depth {cli['max_depth']}) "
          f"via {cli['extraction']}")
    print(f"code unit loc   {total_loc}  (files referenced {total_files}, "
          f"nonblank {sum(u['nonblank_loc'] for u in code_units)})")
    print(f"coverage        uncovered={len(uncovered)} duplicated={len(duplicated)}")
    if uncovered:
        for f in uncovered[:20]:
            print(f"   UNCOVERED {f}")
    print("pins:")
    for label, info in meta["pins"].items():
        if info["exists_in_otto_object_store"]:
            print(f"   {label:26s} {info['sha'][:10]} exists  "
                  f"+{info['commits_between_pin_and_otto_main']} commits behind otto main  "
                  f"files={info['file_count_at_pin']}")
        else:
            print(f"   {label:26s} {info['sha'][:10]} MISSING from otto object store")
    print("consumers:")
    for name, data in consumers.items():
        imports = data["python_imports"]
        priv = sum(len(v["private_symbols"]) for v in imports.values())
        sym = sum(len(v["symbols"]) for v in imports.values())
        print(f"   {name:24s} py={data['python_file_count']:4d} "
              f"otto-modules={len(imports):3d} symbols={sym:4d} private={priv:4d} "
              f"cli-keys={len(data['cli_invocations']):3d} workflows={len(data['workflow_files'])}")
    print(f"private-symbol total across consumers: {private_total} (public {symbol_total})")
    print(f"tests           {tests_map['test_file_count']} files, "
          f"{tests_map['test_loc']} loc, {len(tests_map['by_module'])} otto modules mapped")
    print(f"written         {out_path}")
    print(f"sha256          {digest}")
    print(f"size            {out_path.stat().st_size} bytes")
    json.loads(out_path.read_text())
    print("json            valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
