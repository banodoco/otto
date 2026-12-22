#!/usr/bin/env python3
"""Plan A / Step 1 — deterministic `N` extraction for Surfaces A, B and F.

Owner: W1b (DeepSeek `N`). 100% mechanical; zero LLM calls.

Emits, under ./ (the surfaces-run directory):
  surface_a_n.json                 Surface A — Missing Ports Map (AST over otto/tests)
  surface_a_sample.json            Surface A — summary + 5 sample rows per n_class
  surface_b_n.json                 Surface B — (a) command/flag drift, (b) measured coverage
  rs0_5b_diff_artifact.json        Surface B(c) — deterministic RS0-5b guidance replacement diff
  surface_f_n.json                 Surface F — Otto repo hygiene + cross-language (<=30 rows)

Hard rules:
  * NEVER writes outside this directory.
  * NEVER mutates the frozen snapshot or the inventory.
  * Every row carries a stable `row_id`, `surface` and an `n` object with `signal_ids`.
"""
from __future__ import annotations

import argparse
import ast
import collections
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import inventory_config  # noqa: E402  (sibling module; the tools dir is on sys.path)

# Resolved by ``configure`` from the portable CLI flags; no machine path is compiled in.
REPO = Path("otto")
ASTRID = Path("astrid-dev")
INV = Path(".")
OUT = Path(".")
PY = sys.executable or "python3"
AS_OF = "1970-01-01"

TEST_ROOT = REPO / "tests"
CAPS_FALLBACK = "cap.cli.entrypoint-glue"
STDLIB = set(getattr(sys, "stdlib_module_names", set()))
BUILTIN_NAMES = set(dir(__builtins__)) if not isinstance(__builtins__, dict) else set(__builtins__)


def configure(settings, inventory: Path) -> None:
    """Bind the module globals from a resolved ``inventory_config.Settings``."""
    global REPO, ASTRID, INV, OUT, AS_OF, TEST_ROOT
    REPO = (settings.src_dir / "otto").expanduser()
    ASTRID = (settings.src_dir / "astrid-dev").expanduser()
    INV = inventory.expanduser().resolve().parent
    OUT = settings.out_dir.expanduser()
    AS_OF = settings.as_of_date.isoformat()
    TEST_ROOT = REPO / "tests"


# --------------------------------------------------------------------------- #
# shared helpers
# --------------------------------------------------------------------------- #
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha8(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def rel_to_repo(path: Path) -> str:
    return str(path.resolve().relative_to(REPO.resolve()))


# --------------------------------------------------------------------------- #
# module / symbol index over the frozen snapshot
# --------------------------------------------------------------------------- #
class Snapshot:
    def __init__(self) -> None:
        self.module_of_dotted: dict[str, str] = {}     # dotted -> repo-relative path
        self.dotted_of_file: dict[str, str] = {}       # repo-relative path -> dotted
        self.defined: dict[str, set[str]] = {}         # relpath -> top-level def/class/assign names
        self.imported: dict[str, dict[str, str]] = {}  # relpath -> {local: source-dotted}
        self.is_package: dict[str, bool] = {}
        self.class_index: dict[str, str] = {}          # class name -> relpath (prod only)
        self.phase0: dict = json.loads((INV / "pipeline-state" / "phase0.json").read_text())
        self.symbols: list[dict] = self.phase0["symbols"]
        self.symbol_ids: dict[tuple[str, str], str] = {}
        for sym in self.symbols:
            self.symbol_ids[(sym["path"], sym["name"])] = sym["id"]
        self.inv: dict = json.loads((INV / "otto-inventory.json").read_text())
        self.cap_of_file: dict[str, str | None] = {}
        for cu in self.inv["code_units"]:
            cid = cu.get("primary_cap_id")
            for f in (cu.get("files") or []):
                self.cap_of_file.setdefault(f, cid)
            self.cap_of_file.setdefault(cu["path"], cid)
        self._build()

    # -- build ------------------------------------------------------------- #
    def _scan_py(self, root: Path, dotted_prefix: str) -> None:
        if not root.exists():
            return
        for dp, _dirs, files in os.walk(root):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                fp = Path(dp) / fn
                rel = rel_to_repo(fp)
                parts = list(fp.relative_to(root).with_suffix("").parts)
                is_pkg = parts[-1] == "__init__"
                if is_pkg:
                    parts = parts[:-1]
                dotted = ".".join([dotted_prefix] + parts) if dotted_prefix else ".".join(parts)
                self.module_of_dotted[dotted] = rel
                self.dotted_of_file[rel] = dotted
                self.is_package[rel] = is_pkg
                self._parse_module(rel, dotted, is_pkg)

    def _parse_module(self, rel: str, dotted: str, is_pkg: bool) -> None:
        try:
            tree = ast.parse((REPO / rel).read_text(encoding="utf-8"))
        except SyntaxError:
            self.defined[rel] = set()
            self.imported[rel] = {}
            return
        defined: set[str] = set()
        imported: dict[str, str] = {}
        cur_pkg = dotted if is_pkg else (dotted.rsplit(".", 1)[0] if "." in dotted else "")
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defined.add(node.name)
                if isinstance(node, ast.ClassDef):
                    self.class_index.setdefault(node.name, rel)
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    for sub in ast.walk(tgt):
                        if isinstance(sub, ast.Name):
                            defined.add(sub.id)
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name):
                    defined.add(node.target.id)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    local = a.asname or a.name.split(".")[0]
                    imported[local] = a.name
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    segs = cur_pkg.split(".") if cur_pkg else []
                    drop = node.level - 1
                    segs = segs[: len(segs) - drop] if drop and drop <= len(segs) else segs
                    base = ".".join([s for s in segs if s] + ([base] if base else []))
                for a in node.names:
                    local = a.asname or a.name
                    imported[local] = f"{base}.{a.name}" if base else a.name
        self.defined[rel] = defined
        self.imported[rel] = imported

    def _build(self) -> None:
        self._scan_py(REPO / "otto", "otto")
        self._scan_py(REPO / "deploy", "deploy")
        # `driver` is importable directly from deploy/aws/driver (sys.path entry)
        for rel, dotted in list(self.dotted_of_file.items()):
            if dotted.startswith("deploy.aws.driver"):
                alias = dotted[len("deploy.aws."):]  # driver, driver.client, ...
                self.module_of_dotted.setdefault(alias, rel)
                self.dotted_of_file.setdefault(rel, dotted)
        # test modules are importable by stem
        for dp, _dirs, files in os.walk(TEST_ROOT):
            for fn in files:
                if fn.endswith(".py"):
                    fp = Path(dp) / fn
                    rel = rel_to_repo(fp)
                    self.module_of_dotted.setdefault(Path(fn).stem, rel)

    # -- queries ----------------------------------------------------------- #
    def kind_of_dotted(self, dotted: str) -> str:
        if dotted in self.module_of_dotted:
            rel = self.module_of_dotted[dotted]
            return "module" if rel.startswith(("otto/", "deploy/")) else "test_module"
        parent = dotted.rsplit(".", 1)[0] if "." in dotted else ""
        if parent in self.module_of_dotted:
            return "symbol"
        head = dotted.split(".")[0]
        if head in STDLIB or head in BUILTIN_NAMES:
            return "stdlib"
        return "unknown"

    def cap_id(self, rel: str | None) -> str | None:
        if rel is None:
            return None
        return self.cap_of_file.get(rel)


SNAP: Snapshot | None = None


def snap() -> Snapshot:
    global SNAP
    if SNAP is None:
        SNAP = Snapshot()
    return SNAP


# --------------------------------------------------------------------------- #
# Surface A — Missing Ports Map
# --------------------------------------------------------------------------- #
def _flatten_parts(node: ast.AST):
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        parts.reverse()
        return parts
    return None


class TestFile:
    """Import + local-binding resolver for one test module."""

    LOCAL_CLASSES = "local_classes"

    def __init__(self, path: Path) -> None:
        self.path = path
        self.rel = rel_to_repo(path)
        self.tree = ast.parse(path.read_text(encoding="utf-8"))
        self.import_map: dict[str, str] = {}
        self.local_assign_class: dict[str, str] = {}
        self.local_classes: set[str] = set()
        self.import_lines: dict[str, int] = {}
        self._collect()

    def _collect(self) -> None:
        s = snap()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    self.import_map[a.asname or a.name.split(".")[0]] = a.name
                    self.import_lines[a.asname or a.name.split(".")[0]] = node.lineno
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue  # test-local relative imports: not prod
                base = node.module or ""
                for a in node.names:
                    dotted = f"{base}.{a.name}" if base else a.name
                    self.import_map[a.asname or a.name] = dotted
                    self.import_lines[a.asname or a.name] = node.lineno
        # local classes defined in this test file (test-local seams)
        for node in self.tree.body:
            if isinstance(node, ast.ClassDef):
                self.local_classes.add(node.name)
        # `name = ClassName(...)` bindings that resolve to a prod class
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                tgt = node.targets[0].id
                val = node.value
                if isinstance(val, ast.Call):
                    fparts = _flatten_parts(val.func) if isinstance(val.func, (ast.Name, ast.Attribute)) else None
                    if fparts:
                        self.local_assign_class.setdefault(tgt, ".".join(fparts))

    def resolve_chain(self, parts: list[str]):
        """Return (container_rel_or_none, residual_attrs, is_stdlib, resolution)."""
        s = snap()
        head = parts[0]
        rest = list(parts[1:])
        # substitute the head through imports / local class bindings
        if head in self.import_map:
            chain = self.import_map[head].split(".")
            resolution = "import"
        elif head in self.local_assign_class:
            cls = self.local_assign_class[head]
            cls_head = cls.split(".")[0]
            if cls_head in self.import_map:
                chain = self.import_map[cls_head].split(".") + cls.split(".")[1:]
            else:
                chain = cls.split(".")
            resolution = "local_assign"
        else:
            chain = [head]
            resolution = "bare"
        ## `import a.b.c` binds `a` only; keep the dotted tail off until needed.
        # find longest module prefix
        module_rel = None
        cut = 0
        for i in range(len(chain), 0, -1):
            dotted = ".".join(chain[:i])
            if dotted in s.module_of_dotted:
                module_rel = s.module_of_dotted[dotted]
                cut = i
                break
        if module_rel is None:
            head_name = chain[0]
            if head_name in self.local_classes:
                return None, [], False, "test_local_class"
            if head_name in STDLIB or head_name in BUILTIN_NAMES:
                return head_name, chain[1:] + rest, True, "stdlib"
            return None, [], False, "unresolved"
        residual = chain[cut:] + rest
        # follow module-aliased attributes (e.g. `planning.cli` -> otto/cli.py)
        while residual:
            cur_dotted = s.dotted_of_file.get(module_rel, "")
            imp = s.imported.get(module_rel, {})
            nxt = residual[0]
            if nxt in imp:
                target = imp[nxt]
                tk = s.kind_of_dotted(target)
                if tk == "module":
                    module_rel = s.module_of_dotted[target]
                    residual = residual[1:]
                    continue
                if tk == "stdlib":
                    # an imported stdlib name used as the object
                    return target.split(".")[0], target.split(".")[1:] + residual[1:], True, "stdlib_import"
            sub_dotted = f"{cur_dotted}.{nxt}" if cur_dotted else nxt
            if sub_dotted in s.module_of_dotted:
                module_rel = s.module_of_dotted[sub_dotted]
                residual = residual[1:]
                continue
            break
        return module_rel, residual, False, resolution


def classify_attr(rel: str, attr: str, is_stdlib: bool, residual: list[str]):
    """3-way mechanical label for a (prod_module, attr) target."""
    s = snap()
    if is_stdlib:
        return "imported_name", True, None, False
    defined = s.defined.get(rel, set())
    imported = s.imported.get(rel, {})
    if attr in defined:
        if attr.startswith("_"):
            return "private_symbol", False, None, True
        symbol_id = s.symbol_ids.get((rel, attr), f"{rel}::{attr}")
        return "existing_public_seam", False, symbol_id, True
    if attr in imported:
        src = imported[attr]
        stdlib = src.split(".")[0] in STDLIB
        return "imported_name", stdlib, None, False
    # not defined and not an imported top-level name -> attribute of some object
    return "imported_name", False, None, False


def target_kind_of(rel: str, residual: list[str], is_stdlib: bool) -> str:
    """Classify the shape of the patched target for review clarity."""
    if is_stdlib:
        return "stdlib_symbol" if residual else "stdlib_module"
    return "module" if not residual else "class_member"


def extract_surface_a() -> dict:
    s = snap()
    groups: dict[tuple[str, str], dict] = {}
    patch_sites = 0
    import_sites = 0
    total_sites = 0
    unresolved = 0


    # Real pass ------------------------------------------------------------- #
    test_files = sorted(TEST_ROOT.rglob("*.py"))
    for tf in test_files:
        try:
            ctx = TestFile(tf)
        except SyntaxError:
            continue
        test_rel = ctx.rel
        for node in ast.walk(ctx.tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute):
                continue
            receiver = ast.unparse(func.value).split(".")[-1]
            if receiver not in ("patch", "mock", "monkeypatch"):
                continue
            if func.attr not in ("object", "dict", "setattr"):
                continue
            if not node.args:
                continue
            total_sites += 1
            patch_sites += 1
            target = node.args[0]

            if func.attr == "dict":
                parts = _flatten_parts(target)
                if not parts:
                    unresolved += 1
                    continue
                rel, residual, is_std, res = ctx.resolve_chain(parts)
                if rel is None:
                    unresolved += 1
                    continue
                key = (rel, residual[-1] if residual else parts[-1])
                is_stdlib = is_std
                mechanism = "patch.dict"
            else:  # patch.object / monkeypatch.setattr
                if len(node.args) < 2 or not isinstance(node.args[1], ast.Constant) or not isinstance(node.args[1].value, str):
                    unresolved += 1
                    continue
                attr = node.args[1].value
                parts = _flatten_parts(target)
                if not parts:
                    unresolved += 1
                    continue
                rel, residual, is_std, res = ctx.resolve_chain(parts)
                if rel is None:
                    unresolved += 1
                    continue
                key = (rel, attr)
                is_stdlib = is_std
                mechanism = "patch.object" if func.attr == "object" else "monkeypatch.setattr"

            kind = target_kind_of(rel, residual, is_stdlib)
            g = groups.setdefault(key, {"call_sites": [], "test_files": set(),
                                        "mechanisms": collections.Counter(), "target_kind": kind})
            if g["target_kind"] != kind:
                g["target_kind"] = "mixed"
            g["call_sites"].append({"test_file": test_rel, "line": node.lineno, "mechanism": mechanism})
            g["test_files"].add(test_rel)
            g["mechanisms"][mechanism] += 1

        # direct private imports
        for node in ast.walk(ctx.tree):
            if isinstance(node, ast.ImportFrom) and not node.level and node.module:
                if not (node.module.startswith("otto") or node.module.startswith("deploy")):
                    continue
                for a in node.names:
                    if not a.name.startswith("_") or a.name.startswith("__"):
                        continue
                    total_sites += 1
                    import_sites += 1
                    tgt_dotted = f"{node.module}.{a.name}"
                    head = node.module.split(".")[0]
                    tk = s.kind_of_dotted(node.module)
                    if tk == "module":
                        rel = s.module_of_dotted[node.module]
                    elif tk == "symbol":
                        rel = s.module_of_dotted[node.module.rsplit(".", 1)[0]]
                    else:
                        unresolved += 1
                        continue
                    key = (rel, a.name)
                    g = groups.setdefault(key, {"call_sites": [], "test_files": set(),
                                                "mechanisms": collections.Counter(), "target_kind": "module"})
                    g["call_sites"].append({"test_file": test_rel, "line": node.lineno, "mechanism": "import_private"})
                    g["test_files"].add(test_rel)
                    g["mechanisms"]["import_private"] += 1

    rows = []
    stdlib_imported = []   # otto/deploy rows whose attr is a stdlib name imported into the module
    stdlib_targets = []    # rows whose patched target IS a stdlib/builtin module or symbol
    counts = collections.Counter()
    seam_count = 0
    for (rel, attr), g in sorted(groups.items()):
        is_stdlib = not rel.startswith(("otto/", "deploy/"))
        n_class, is_std_flag, symbol_id, defined_in = classify_attr(rel, attr, is_stdlib, [])
        ref_count = len(g["call_sites"])
        row = {
            "row_id": f"A:{rel}::{attr}",
            "surface": "A",
            "path": rel,
            "cap_id": s.cap_id(rel),
            "n": {
                "signal_ids": [f"N:A:{rel}::{attr}"],
                "n_class": n_class,
                "prod_module_path": rel,
                "attr": attr,
                "ref_count": ref_count,
                "test_files": sorted(g["test_files"]),
                "test_file_count": len(g["test_files"]),
                "mechanisms": dict(sorted(g["mechanisms"].items())),
                "call_sites": sorted(g["call_sites"], key=lambda c: (c["test_file"], c["line"], c["mechanism"])),
                "is_stdlib_or_builtin": bool(is_std_flag),
                "target_kind": g.get("target_kind", "module"),
                "defined_in_prod_module": bool(defined_in),
                "symbol_id": symbol_id,
                "is_d_candidate": n_class == "private_symbol" or (n_class == "imported_name" and not is_std_flag),
            },
        }
        if is_stdlib:
            # A mock of a stdlib/builtin object: no Otto prod module exists, so no
            # resolvable repo `path`. Recorded separately (counts + examples) so the
            # `rows` array stays verifier-clean (every path resolves in the snapshot).
            stdlib_targets.append(row)
            continue
        if n_class == "imported_name" and is_std_flag:
            stdlib_imported.append(row)
        counts[n_class] += 1
        if n_class == "existing_public_seam":
            seam_count += 1
        rows.append(row)

    rows.sort(key=lambda r: (r["path"], r["n"]["attr"]))
    d_candidates = [r for r in rows if r["n"]["is_d_candidate"]]
    d_candidates.sort(key=lambda r: (-r["n"]["ref_count"], r["row_id"]))
    active = d_candidates[:60]
    overflow = max(0, len(d_candidates) - 60)
    stdlib_mock_count = len(stdlib_targets) + len(stdlib_imported)
    stdlib_examples = sorted(
        stdlib_targets, key=lambda r: (-r["n"]["ref_count"], r["row_id"]))[:8]
    metadata = {
        "surface": "A",
        "title": "Missing Ports Map — AST seam extraction over otto/tests",
        "generated_by": "extract_surfaces_abf.py",
        "as_of": AS_OF,
        "test_files_scanned": len(test_files),
        "patch_call_sites": patch_sites,
        "private_import_sites": import_sites,
        "total_recorded_sites": total_sites,
        "prod_rows": len(rows),
        "grouped_rows_total": len(rows) + len(stdlib_targets),
        "n_class_counts": {
            "existing_public_seam": counts["existing_public_seam"],
            "private_symbol": counts["private_symbol"],
            "imported_name": counts["imported_name"],
        },
        "existing_public_seam_count": seam_count,
        "stdlib_mock_count": stdlib_mock_count,
        "stdlib_target_mock_count": len(stdlib_targets),
        "stdlib_imported_attr_count": len(stdlib_imported),
        "non_stdlib_imported_name_count": counts["imported_name"] - len(stdlib_imported),
        "unresolved_or_test_local_sites": unresolved,
        "d_candidate_total": len(d_candidates),
        "d_candidates_active": len(active),
        "d_candidate_cap": 60,
        "d_candidate_overflow": overflow,
        "d_candidate_classes": ["private_symbol", "imported_name(non-stdlib)"],
        "stdlib_mock_examples": [
            {"row_id": r["row_id"], "attr": r["n"]["attr"],
             "ref_count": r["n"]["ref_count"], "target_kind": r["n"]["target_kind"]}
            for r in stdlib_examples
        ],
        "note": ("`rows` is filtered to Otto/deploy prod modules so every `path` resolves in "
                 "the frozen otto snapshot named by --src-dir. Stdlib/builtin mock targets are "
                 "counted in stdlib_mock_count and sampled in stdlib_mock_examples."),
    }
    d_rows = []
    for r in active:
        d_rows.append({
            "row_id": r["row_id"],
            "path": r["path"],
            "attr": r["n"]["attr"],
            "n_class": r["n"]["n_class"],
            "ref_count": r["n"]["ref_count"],
            "cap_id": r["cap_id"],
            "target_kind": r["n"]["target_kind"],
            "signal_ids": r["n"]["signal_ids"],
        })
    return {"metadata": metadata, "rows": rows, "d_candidates": d_rows}



def extract_surface_a_sample(a: dict) -> dict:
    by_class: dict[str, list] = collections.defaultdict(list)
    for r in a["rows"]:
        by_class[r["n"]["n_class"]].append(r)
    samples = {}
    for cls in ("existing_public_seam", "private_symbol", "imported_name"):
        ranked = sorted(by_class[cls], key=lambda r: (-r["n"]["ref_count"], r["row_id"]))
        samples[cls] = [
            {
                "row_id": r["row_id"],
                "path": r["path"],
                "attr": r["n"]["attr"],
                "ref_count": r["n"]["ref_count"],
                "cap_id": r["cap_id"],
                "test_files": r["n"]["test_files"][:3],
                "signal_ids": r["n"]["signal_ids"],
                "is_stdlib_or_builtin": r["n"]["is_stdlib_or_builtin"],
            }
            for r in ranked[:5]
        ]
    return {"summary": a["metadata"], "samples": samples}


# --------------------------------------------------------------------------- #
# Surface B(a) — command & flag drift
# --------------------------------------------------------------------------- #
def cli_grammar():
    """Introspect the real parser; fall back to `--help` if import is impossible."""
    sys.path.insert(0, str(REPO))
    try:
        from otto import cli  # type: ignore
        parser = cli._parser()
    except Exception as exc:  # pragma: no cover
        out = subprocess.run([PY, "-c", "import sys; sys.path.insert(0,%r); from otto import cli; cli._parser().print_help()" % str(REPO)],
                             capture_output=True, text=True)
        raise RuntimeError(f"parser introspection failed: {exc}") from exc
    return parser


def build_grammar_tree(parser):
    class Node(dict):
        pass

    def build(p):
        node = {"flags": set(), "children": {}, "remainder": False}
        for act in p._actions:
            node["flags"] |= set(act.option_strings)
            if act.nargs == argparse.REMAINDER:
                # free-form trailing args are forwarded, never validated as flags
                node["remainder"] = True
            if isinstance(act, argparse._SubParsersAction):
                for name, sp in act.choices.items():
                    node["children"][name] = build(sp)
        return node

    return build(parser)


def iter_md_commands():
    """Yield (file, line, raw) for every `otto ...` invocation in prose code.

    Sources: every Markdown file under guidance/ and templates/, plus the
    epilog/help-string/docstring literals inside otto/cli.py (its Python code
    is never scanned — only its user-facing strings).
    """
    targets = []
    for base in ("guidance", "templates"):
        for dp, _d, files in os.walk(REPO / base):
            for fn in files:
                if fn.endswith(".md"):
                    targets.append(Path(dp) / fn)
    for fp in sorted(targets):
        text = fp.read_text(encoding="utf-8", errors="replace")
        rel = rel_to_repo(fp)
        for m in re.finditer(r"`([^`\n]*\botto\s+[^`\n]*)`", text):
            line = text[: m.start()].count("\n") + 1
            yield rel, line, m.group(1).strip()
        in_fence = False
        for i, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence and re.search(r"\botto\s+[a-z]", line):
                yield rel, i, line.strip()
    # otto/cli.py: epilog, help strings and docstrings only
    cli_path = REPO / "otto" / "cli.py"
    tree = ast.parse(cli_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for j, seg in enumerate(node.value.splitlines()):
                # only usage/error lines that begin with the program name
                if seg.strip().startswith("otto") and re.search(r"\botto\s+[a-z]", seg):
                    yield "otto/cli.py", node.lineno + j, seg.strip()


PLACEHOLDER = re.compile(r"[<>{}$*\[\]|]|\.\.\.|^=$")
TOKEN = re.compile(r"[A-Za-z0-9_.:@/='\"<>{}$*\[\]-]+")


def is_placeholder(tok: str) -> bool:
    return bool(PLACEHOLDER.search(tok))


def tokenize_command(text: str) -> list[str]:
    # drop an inline shell comment, then keep only the first `otto` invocation
    m = re.search(r"\s#", text)
    seg = text[: m.start()] if m else text
    m = re.search(r"\botto\b", seg)
    seg = seg[m.start():] if m else seg
    nxt = re.search(r"\botto\b", seg[4:])
    if nxt:
        seg = seg[: 4 + nxt.start()]
    toks = [t.rstrip(":.,;") for t in TOKEN.findall(seg)]
    return [t for t in toks if t]


def extract_surface_b_drift(grammar) -> dict:
    top = grammar["children"]
    valid_verbs = sorted(top)
    rows: list[dict] = []
    seen: set[str] = set()

    def add(rel: str, line: int, cited: str, reason: str) -> None:
        # Contract-compliant stable id: <prefix>:<line>-<hash8>, and the literal
        # "drift" marker the verifier keys on for null-cap_id drift rows.
        rid = f"B:drift:{rel}:{line}-{sha8(rel + str(line) + cited)}"
        if rid in seen:
            return
        seen.add(rid)
        rows.append({
            "row_id": rid, "surface": "B", "path": rel, "line": line, "unit_path": rel,
            "cited_cmd": cited, "reason": reason,
            "cap_id": SNAP.cap_id(rel) or CAPS_FALLBACK,
            "n": {
                "signal_ids": [f"N:B:drift:{rel}:{line}-{sha8(rel + str(line) + cited)}"],
                "class": "drift",
                "cited_cmd": cited,
                "reason": reason,
            },
        })

    for rel, line, raw in iter_md_commands():
        toks = tokenize_command(raw)
        if len(toks) < 2 or toks[0] != "otto":
            continue
        verb = toks[1]
        if verb not in top:
            add(rel, line, f"otto {verb}", f"unknown verb {verb!r} (not a top-level command)")
            continue
        node = top[verb]
        path = [verb]
        remainder = node["remainder"]
        i = 2
        unknown_sub = None
        while i < len(toks):
            t = toks[i]
            if t.startswith("-") or is_placeholder(t):
                break
            if t in node["children"]:
                node = node["children"][t]
                remainder = remainder or node["remainder"]
                path.append(t)
                i += 1
                continue
            unknown_sub = t
            break
        if unknown_sub is not None and not is_placeholder(unknown_sub) and node["children"]:
            add(rel, line, f"otto {' '.join(path)} {unknown_sub}",
                f"unknown subcommand {unknown_sub!r} for otto {' '.join(path)} "
                f"(valid: {', '.join(sorted(node['children']))})")
        if remainder:
            # trailing args are forwarded verbatim (argparse.REMAINDER)
            continue
        valid_flags = set(node["flags"]) | {"--help", "-h"}
        for t in toks[2:]:
            if not t.startswith("--"):
                continue
            flag = t.split("=", 1)[0]
            if flag in valid_flags:
                continue
            add(rel, line, f"otto {' '.join(path)} {flag}",
                f"unknown flag {flag!r} for otto {' '.join(path)}")
    rows.sort(key=lambda r: (r["path"], r["line"], r["cited_cmd"]))
    return {"valid_top_verbs": valid_verbs, "rows": rows}


# --------------------------------------------------------------------------- #
# Surface B(b) — measured agent-test coverage
# --------------------------------------------------------------------------- #
def extract_surface_b_coverage() -> dict:
    ws_dir = REPO / "guidance" / "workstreams"
    cases_dir = REPO / "dev" / "agent-tests" / "cases"
    workstreams = sorted(p.name for p in ws_dir.glob("*.md"))
    cases = sorted(p.name for p in cases_dir.glob("*.md"))
    covers: dict[str, list[str]] = {}
    for c in cases:
        text = (cases_dir / c).read_text(encoding="utf-8", errors="replace")
        refs: list[str] = []
        m = re.search(r"covers:\n((?:[ \t]+-[^\n]*\n?)+)", text)
        if m:
            for line in m.group(1).splitlines():
                refs.append(line.strip().lstrip("-").strip())
        covers[c] = refs

    def workstream_refs(name: str) -> set[str]:
        stem = name[:-3]
        out = {f"agent/shared/workstreams/{name}", f"otto:workstreams/{stem}"}
        return out

    tested: dict[str, list[str]] = {}
    untested: list[str] = []
    for ws in workstreams:
        refs = workstream_refs(ws)
        hits = []
        for c in cases:
            stem = c[:-3]
            matched = False
            for cov in covers[c]:
                base = cov.split("#", 1)[0]
                if base in refs or base.rstrip("/").endswith(f"workstreams/{ws}") or base == f"otto:workstreams/{ws[:-3]}":
                    matched = True
                    break
            if not matched and stem == ws[:-3]:
                matched = True
            if matched:
                hits.append(c)
        if hits:
            tested[ws] = hits
        else:
            untested.append(ws)
    total = len(workstreams)
    return {
        "workstreams_dir": "guidance/workstreams",
        "cases_dir": "dev/agent-tests/cases",
        "total_workstreams": total,
        "test_case_count": len(cases),
        "tested_count": len(tested),
        "untested_count": len(untested),
        "coverage_ratio": round(len(tested) / total, 4) if total else 0.0,
        "tested_workstreams": [{"workstream": k, "cases": v} for k, v in sorted(tested.items())],
        "untested_workstreams": untested,
        "cases": [{"case": c, "covers": covers[c]} for c in cases],
        "floor": _coverage_floor(),
    }


def _coverage_floor():
    """The committed P1-7 coverage floor, so the surfaces snapshot mirrors it."""
    manifest = REPO / "dev" / "agent-tests" / "coverage-floor.json"
    if not manifest.is_file():
        return None
    return json.loads(manifest.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Surface B(c) — RS0-5b guidance replacement diff
# --------------------------------------------------------------------------- #
def parse_toml_replacements(path: Path) -> dict[str, str]:
    """Minimal, deterministic parser for `[guidance.replacements]` string pairs."""
    text = path.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    in_section = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_section = s == "[guidance.replacements]"
            continue
        if not in_section or not s or s.startswith("#"):
            continue
        m = re.match(r'^"(?P<k>[^"]+)"\s*=\s*"(?P<v>[^"]+)"\s*$', s)
        if m:
            out[m.group("k")] = m.group("v")
    return out


def resolve_workspace_target(target: str, repo_root: Path, agent_subdir: str) -> str:
    """`workspace:<name>:<rel>` -> repo-relative file path (markdown)."""
    m = re.match(r"workspace:[^:]+:(?P<rel>.+)$", target)
    rel = m.group("rel") if m else target
    return str((Path(agent_subdir) / f"{rel}.md")).replace(os.sep, "/")


def unified_line_counts(a_text: str, b_text: str):
    diff = list(difflib.unified_diff(a_text.splitlines(), b_text.splitlines(), lineterm=""))
    added = sum(1 for l in diff if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff if l.startswith("-") and not l.startswith("---"))
    return added, removed, diff


def extract_rs0_5b() -> dict:
    astrid_toml = ASTRID / "otto.toml"
    otto_toml = REPO / "dev" / "otto.toml"
    astrid_reps = parse_toml_replacements(astrid_toml)
    otto_reps = parse_toml_replacements(otto_toml)
    both = sorted(set(astrid_reps) & set(otto_reps))
    astrid_only = sorted(set(astrid_reps) - set(otto_reps))
    otto_only = sorted(set(otto_reps) - set(astrid_reps))
    rows = []
    divergent = identical = 0
    for key in sorted(set(astrid_reps) | set(otto_reps)):
        a_rel = resolve_workspace_target(astrid_reps[key], ASTRID, "agent") if key in astrid_reps else None
        o_rel = resolve_workspace_target(otto_reps[key], REPO, "dev/agent") if key in otto_reps else None
        a_path = ASTRID / a_rel if a_rel else None
        o_path = REPO / o_rel if o_rel else None
        a_text = a_path.read_text(encoding="utf-8") if a_path and a_path.exists() else None
        o_text = o_path.read_text(encoding="utf-8") if o_path and o_path.exists() else None
        if a_text is not None and o_text is not None:
            added, removed, _ = unified_line_counts(a_text, o_text)
            same = a_text == o_text
            divergent += 0 if same else 1
            identical += 1 if same else 0
        else:
            added = removed = None
            same = None
        rows.append({
            "target": key,
            "astrid_target": astrid_reps.get(key),
            "otto_target": otto_reps.get(key),
            "astrid_path": a_rel,
            "otto_path": o_rel,
            "astrid_sha256": sha256_bytes(a_text.encode()) if a_text is not None else None,
            "otto_sha256": sha256_bytes(o_text.encode()) if o_text is not None else None,
            "astrid_lines": len(a_text.splitlines()) if a_text is not None else None,
            "otto_lines": len(o_text.splitlines()) if o_text is not None else None,
            "unified_added": added,
            "unified_removed": removed,
            "bodies_identical": same,
            "overridden_by": ("both" if key in astrid_reps and key in otto_reps else
                              "astrid-dev-only" if key in astrid_reps else "otto-only"),
        })
    overridden_by_both = sum(1 for r in rows if r["overridden_by"] == "both")
    return {
        "surface": "B",
        "subkind": "rs0_5b_guidance_replacement_diff",
        "command": (
            "python3 - <<'EOF'\n"
            "from extract_surfaces_abf import extract_rs0_5b\n"
            "import json; print(json.dumps(extract_rs0_5b(), indent=2))\n"
            "EOF"
        ),
        "astrid_toml": str(astrid_toml),
        "otto_toml": str(otto_toml),
        "counts": {
            "total_targets": len(rows),
            "overridden_by_both": overridden_by_both,
            "astrid_dev_only": len(astrid_only),
            "otto_only": len(otto_only),
            "bodies_divergent": divergent,
            "bodies_identical": identical,
        },
        "replacements": rows,
    }


# --------------------------------------------------------------------------- #
# Surface F — Otto repo hygiene + cross-language
# --------------------------------------------------------------------------- #
def tracked_files():
    for dp, dirs, files in os.walk(REPO):
        dirs[:] = [d for d in dirs if d != ".git"]
        for fn in files:
            yield Path(dp) / fn


def extract_surface_f(cap: int = 30) -> dict:
    files = list(tracked_files())
    # (1) large blobs > 100 KB
    large = []
    for fp in files:
        try:
            size = fp.stat().st_size
        except OSError:
            continue
        if size > 100 * 1024:
            rel = rel_to_repo(fp)
            large.append({"rel": rel, "bytes": size, "sha256": sha256_file(fp)})
    large.sort(key=lambda r: (-r["bytes"], r["rel"]))

    # (2) byte-identical duplicates > 5 KB across tests/dev/templates/guidance
    by_hash: dict[str, list[dict]] = collections.defaultdict(list)
    for base in ("tests", "dev", "templates", "guidance"):
        root = REPO / base
        if not root.exists():
            continue
        for dp, _d, fs in os.walk(root):
            for fn in fs:
                fp = Path(dp) / fn
                try:
                    size = fp.stat().st_size
                except OSError:
                    continue
                if size > 5120:
                    h = sha256_file(fp)
                    by_hash[h].append({"rel": rel_to_repo(fp), "bytes": size})
    dup_groups = []
    for h, members in by_hash.items():
        if len(members) >= 2:
            members.sort(key=lambda m: m["rel"])
            dup_groups.append({"sha256": h, "size_bytes": members[0]["bytes"],
                               "file_count": len(members), "files": [m["rel"] for m in members],
                               "wasted_bytes": members[0]["bytes"] * (len(members) - 1)})
    dup_groups.sort(key=lambda g: (-g["wasted_bytes"], g["sha256"]))

    # (3) cross-language rows
    cross = []
    ic = REPO / "integrations" / "issue-channel"
    if ic.exists():
        subdirs = sorted([d for d in ic.iterdir() if d.is_dir()])
        for d in subdirs:
            files_in = [p for p in d.rglob("*") if p.is_file()]
            if not files_in:
                continue
            loc = 0
            by_ext: dict[str, int] = collections.Counter()
            entrypoints = []
            for p in files_in:
                ext = p.suffix or "(none)"
                by_ext[ext] += 1
                try:
                    loc += len(p.read_text(encoding="utf-8", errors="replace").splitlines())
                except OSError:
                    pass
                if p.name in ("index.ts", "index.js", "index.mjs", "run.sh", "install.sh", "doctor.sh", "package.json"):
                    entrypoints.append(rel_to_repo(p))
            cross.append({
                "subkind": "cross_language",
                "group": f"integrations/issue-channel/{d.name}",
                "representative": sorted(entrypoints)[0] if entrypoints else f"integrations/issue-channel/{d.name}",
                "file_count": len(files_in),
                "loc": loc,
                "by_ext": dict(sorted(by_ext.items())),
                "entrypoints": sorted(entrypoints),
            })
    sh = sorted(p for p in files if p.suffix == ".sh")
    if sh:
        loc = sum(len(p.read_text(encoding="utf-8", errors="replace").splitlines()) for p in sh)
        cross.append({
            "subkind": "cross_language",
            "group": "otto::shell-scripts",
            "representative": rel_to_repo(sh[0]),
            "file_count": len(sh),
            "loc": loc,
            "by_ext": {".sh": len(sh)},
            "entrypoints": [rel_to_repo(p) for p in sh],
        })
    cross.sort(key=lambda r: (-r["loc"], r["group"]))

    # build candidate rows
    cand = []
    for r in large:
        cand.append({"row_id": f"blob::{r['rel']}", "surface": "F", "path": r["rel"], "cap_id": None,
                     "n": {"signal_ids": [f"N:F:blob::{r['rel']}"], "subkind": "large_blob",
                           "bytes": r["bytes"], "sha256": r["sha256"]}})
    for g in dup_groups:
        cand.append({"row_id": f"blob::dup:{g['sha256'][:16]}", "surface": "F", "path": g["files"][0], "cap_id": None,
                     "n": {"signal_ids": [f"N:F:dup:{g['sha256'][:16]}"], "subkind": "duplicate_bytes",
                           "sha256": g["sha256"], "size_bytes": g["size_bytes"],
                           "file_count": g["file_count"], "files": g["files"],
                           "wasted_bytes": g["wasted_bytes"]}})
    for c in cross:
        cand.append({"row_id": f"blob::xlang:{c['group']}", "surface": "F", "path": c["representative"], "cap_id": None,
                     "n": {"signal_ids": [f"N:F:xlang:{c['group']}"], "subkind": "cross_language",
                           "group": c["group"],
                           **{k: c[k] for k in ("file_count", "loc", "by_ext", "entrypoints")}}})

    # deterministic selection, guaranteeing representation of every subkind
    order = ["cross_language", "duplicate_bytes", "large_blob"]
    picked = []
    for kind in order:
        for row in cand:
            if row["n"]["subkind"] == kind:
                picked.append(row)
                if len(picked) >= cap:
                    break
        if len(picked) >= cap:
            break
    overflow = collections.Counter()
    for row in cand:
        if row not in picked:
            overflow[row["n"]["subkind"]] += 1
    metadata = {
        "surface": "F",
        "title": "Otto repo hygiene + cross-language",
        "generated_by": "extract_surfaces_abf.py",
        "as_of": AS_OF,
        "row_cap": cap,
        "rows_emitted": len(picked),
        "large_blob_total": len(large),
        "duplicate_group_total": len(dup_groups),
        "cross_language_group_total": len(cross),
        "candidate_rows_total": len(cand),
        "overflow_rows": int(sum(overflow.values())),
        "overflow_by_subkind": dict(sorted(overflow.items())),
    }
    return {"metadata": metadata, "rows": picked}


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Surface A/B/F deterministic extraction for the Otto holistic surface run."
    )
    parser.add_argument(
        "--inventory",
        default=None,
        help="path to otto-inventory.json (default: <out-dir>/otto-inventory.json)",
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)
    inventory = Path(args.inventory) if args.inventory else settings.out_dir / "otto-inventory.json"
    configure(settings, inventory)

    OUT.mkdir(parents=True, exist_ok=True)
    snap()  # warm the index

    a = extract_surface_a()
    write_json(OUT / "surface_a_n.json", a)
    write_json(OUT / "surface_a_sample.json", extract_surface_a_sample(a))

    grammar = build_grammar_tree(cli_grammar())
    drift = extract_surface_b_drift(grammar)
    coverage = extract_surface_b_coverage()
    b = {
        "surface": "B",
        "title": "Mechanical prose drift & measured coverage",
        "generated_by": "extract_surfaces_abf.py",
        "as_of": AS_OF,
        "rows": drift["rows"],
        "command_and_flag_drift": {
            "version": "surface-b-a",
            "scanned_sources": {
                "guidance_and_templates_md": sum(
                    1 for _dp, _d, fs in os.walk(REPO / "guidance")
                    for _f in fs if _f.endswith(".md")) + sum(
                    1 for _dp, _d, fs in os.walk(REPO / "templates")
                    for _f in fs if _f.endswith(".md")),
                "cli_py_strings": "otto/cli.py (epilog, help strings, docstrings)",
            },
            "valid_top_verbs": drift["valid_top_verbs"],
            "valid_top_verb_count": len(drift["valid_top_verbs"]),
            "dead_verb_count": sum(1 for r in drift["rows"] if "unknown verb" in r["reason"]),
            "dead_flag_count": sum(1 for r in drift["rows"] if "unknown flag" in r["reason"]),
            "dead_command_total": len(drift["rows"]),
        },
        "measured_agent_test_coverage": coverage,
    }
    write_json(OUT / "surface_b_n.json", b)
    write_json(OUT / "rs0_5b_diff_artifact.json", extract_rs0_5b())

    f = extract_surface_f(cap=30)
    write_json(OUT / "surface_f_n.json", f)

    summary = {
        "surface_a": a["metadata"],
        "surface_b": {
            "dead_command_total": b["command_and_flag_drift"]["dead_command_total"],
            "dead_verb_count": b["command_and_flag_drift"]["dead_verb_count"],
            "dead_flag_count": b["command_and_flag_drift"]["dead_flag_count"],
            "valid_top_verb_count": b["command_and_flag_drift"]["valid_top_verb_count"],
            "coverage_ratio": coverage["coverage_ratio"],
            "tested_count": coverage["tested_count"],
            "total_workstreams": coverage["total_workstreams"],
        },
        "surface_f": f["metadata"],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
