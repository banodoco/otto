#!/usr/bin/env python3
"""Surface C — Narrowed Effect Sites (deterministic `N` extraction).

Extracts three clean subkinds from the frozen otto snapshot tree
``{otto,deploy/aws}/**/*.py`` under the ``--src-dir``/``otto`` snapshot (``otto/starter/`` excluded):

  1. ``write``  — every production ``.write_text(`` and ``os.replace``/``os.rename`` call site.
  2. ``except`` — silent ``except ...: pass|continue|return None`` handlers plus broad
                  ``except Exception`` handlers inside functions that write files/boards/state
                  or perform external I/O.
  3. ``env``    — one row per distinct ``os.environ`` / ``os.getenv`` variable name.

Hard cap: 250 rows total (write<=121, except<=82, env<=53).  Deterministic: no network,
no LLM, no mutation of the source snapshot.  Desloppify mechanical findings are merged
from ``desloppify_run.json`` (produced by the isolated local run over a scratch copy of the
snapshot; the local ``desloppify`` skill is an optional ``--desloppify-skill`` input).

Usage:  python3 extract_surface_c.py --src-dir otto-inventory-src --out-dir out
        [--inventory out/otto-inventory.json] [--desloppify out/desloppify_run.json]
        [--desloppify-skill ~/.codex/skills/desloppify]
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import sys
from pathlib import Path

import inventory_config  # noqa: E402  (sibling module; the tools dir is on sys.path)

INVENTORY = Path("otto-inventory.json")
DESLOPPIFY_SKILL = ""
AS_OF = "1970-01-01"

TOTAL_CAP = 250
CAPS = {"write": 121, "except": 82, "env": 53}
WRITE_ATOMIC_CAP = 115  # per plan: keep ALL non-atomic write_text first, then atomic os.replace up to 115

EXCLUDE_PREFIXES = ("otto/starter/",)
SCOPE_ROOTS = ("otto", "deploy/aws")

# Subkind -> the C_ENUM key form verify_surfaces.py expects in n.class
# ({"writes": {record_commit, scratch}, "excepts": {intentional_decision, dodge},
#  "env": {user_config, secret, test_hook}}).
CLASS_BY_SUBKIND = {"write": "writes", "except": "excepts", "env": "env"}

# ── desloppify classify_error_strategy (pure regex, read-only import) ─────────
_classify_error_strategy = None
_CLASSIFY_SOURCE = None


def _load_classifier():
    global _classify_error_strategy, _CLASSIFY_SOURCE
    if _classify_error_strategy is not None or _CLASSIFY_SOURCE is not None:
        return _classify_error_strategy
    if DESLOPPIFY_SKILL:
        for cand in {DESLOPPIFY_SKILL, str(Path(DESLOPPIFY_SKILL).expanduser().resolve())}:
            if cand not in sys.path:
                sys.path.insert(0, cand)
    try:
        from desloppify.review.context_signals.migration import (  # type: ignore
            classify_error_strategy as fn,
        )
        _classify_error_strategy = fn
        _CLASSIFY_SOURCE = "desloppify.review.context_signals.migration.classify_error_strategy"
    except Exception as exc:  # noqa: BLE001
        _CLASSIFY_SOURCE = f"unavailable: {exc!r}"
    return _classify_error_strategy


# ── IO / state-write signal vocabulary ───────────────────────────────────────
FILE_WRITE_ATTRS = {"write_text", "write_bytes", "writelines", "replace", "rename", "move",
                    "mkdir", "touch", "unlink", "rmtree", "dump"}
EXTERNAL_IO_ROOTS = {"subprocess", "requests", "urllib", "httpx", "socket", "http",
                     "boto3", "paramiko", "smtplib", "ftplib", "ssl", "asyncio"}
STATE_WRITE_RE = (
    "save", "write", "record", "commit", "apply", "update", "persist", "append",
    "publish", "create", "delete", "remove", "emit", "post", "store", "flush",
)


def sha8(*parts: object) -> str:
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()[:8]


def norm_expr(node: ast.AST | None) -> str:
    if node is None:
        return ""
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001
        return "<?>"


def safe_unparse(node: ast.AST | None) -> str:
    try:
        return ast.unparse(node) if node is not None else ""
    except Exception:  # noqa: BLE001
        return "<?>"


# ── source scanning ──────────────────────────────────────────────────────────
class FuncCtx:
    __slots__ = ("qualname", "node", "start", "end")

    def __init__(self, qualname: str, node: ast.AST, start: int, end: int):
        self.qualname = qualname
        self.node = node
        self.start = start
        self.end = end


class Scanner(ast.NodeVisitor):
    """Collects write sites, except handlers and env readers with qualnames."""

    def __init__(self, rel: str, src: str):
        self.rel = rel
        self.src = src
        self.lines = src.splitlines()
        self.stack: list[FuncCtx] = []
        self.write_sites: list[dict] = []
        self.except_handlers: list[dict] = []
        self.env_readers: list[dict] = []
        self.dynamic_env_reads: list[dict] = []

    # -- context helpers --
    def qualname(self) -> str:
        return ".".join(c.qualname for c in self.stack) or "<module>"

    def enclosing_func(self) -> FuncCtx | None:
        for ctx in reversed(self.stack):
            if isinstance(ctx.node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return ctx
        return None

    def source_of(self, node: ast.AST) -> str:
        seg = ast.get_source_segment(self.src, node)
        return seg if seg is not None else safe_unparse(node)

    def context(self, lineno: int, span: int = 2) -> list[dict]:
        out = []
        for ln in range(max(1, lineno - span), min(len(self.lines), lineno + span) + 1):
            out.append({"line": ln, "text": self.lines[ln - 1], "is_site": ln == lineno})
        return out

    # -- traversal --
    def visit_ClassDef(self, node: ast.ClassDef):
        self.stack.append(FuncCtx(node.name, node, node.lineno, getattr(node, "end_lineno", node.lineno)))
        self.generic_visit(node)
        self.stack.pop()

    def _visit_func(self, node):
        self.stack.append(FuncCtx(node.name, node, node.lineno, getattr(node, "end_lineno", node.lineno)))
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func

    def visit_ExceptHandler(self, node: ast.ExceptHandler):
        self.except_handlers.append(
            {
                "path": self.rel,
                "line": node.lineno,
                "end_line": getattr(node, "end_lineno", node.lineno),
                "enclosing_qualname": self.qualname(),
                "func": self.enclosing_func(),
                "handler_type": self._handler_type(node),
                "is_broad": self._is_broad(node),
                "body_summary": self._body_summary(node),
                "node": node,
            }
        )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call):
        fn = node.func
        if isinstance(fn, ast.Attribute):
            # `.write_text(` — non-atomic production effect site (surface C contract)
            if fn.attr == "write_text":
                self.write_sites.append(
                    {
                        "path": self.rel,
                        "line": node.lineno,
                        "end_line": getattr(node, "end_lineno", node.lineno),
                        "enclosing_qualname": self.qualname(),
                        "func": self.enclosing_func(),
                        "kind": "write_text",
                        "is_atomic": False,
                        "target_expr": norm_expr(fn.value),
                        "receiver": fn.value,
                        "call_node": node,
                        "encoding": self._kw(node, "encoding"),
                    }
                )
            # os.replace / os.rename
            elif fn.attr in ("replace", "rename") and self._is_os(fn.value):
                dst = norm_expr(node.args[1]) if len(node.args) > 1 else ""
                self.write_sites.append(
                    {
                        "path": self.rel,
                        "line": node.lineno,
                        "end_line": getattr(node, "end_lineno", node.lineno),
                        "enclosing_qualname": self.qualname(),
                        "func": self.enclosing_func(),
                        "kind": f"os.{fn.attr}",
                        "is_atomic": True,
                        "target_expr": dst,
                        "src_expr": norm_expr(node.args[0]) if node.args else "",
                        "receiver": fn.value,
                        "call_node": node,
                        "encoding": None,
                    }
                )
            # env readers
            name = self._env_name_from_call(node, fn)
            if name is not None:
                var, has_default, default_expr, read_kind = name
                self.env_readers.append(
                    {
                        "path": self.rel,
                        "line": node.lineno,
                        "enclosing_qualname": self.qualname(),
                        "var_name": var,
                        "has_default": has_default,
                        "default_expr": default_expr,
                        "read_kind": read_kind,
                    }
                )
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript):
        if self._is_environ(node.value):
            if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                self.env_readers.append(
                    {
                        "path": self.rel,
                        "line": node.lineno,
                        "enclosing_qualname": self.qualname(),
                        "var_name": node.slice.value,
                        "has_default": False,
                        "default_expr": None,
                        "read_kind": "getitem",
                    }
                )
            else:
                self.dynamic_env_reads.append(
                    {
                        "path": self.rel,
                        "line": node.lineno,
                        "enclosing_qualname": self.qualname(),
                        "index_expr": norm_expr(node.slice),
                    }
                )
        self.generic_visit(node)

    # -- AST predicates --
    @staticmethod
    def _kw(node: ast.Call, name: str):
        for kw in node.keywords:
            if kw.arg == name:
                return safe_unparse(kw.value)
        return None

    @staticmethod
    def _is_os(node: ast.AST) -> bool:
        return isinstance(node, ast.Name) and node.id == "os"

    @staticmethod
    def _is_environ(node: ast.AST) -> bool:
        if isinstance(node, ast.Attribute) and node.attr == "environ":
            return isinstance(node.value, ast.Name) and node.value.id == "os"
        # `from os import environ`
        return isinstance(node, ast.Name) and node.id == "environ"

    def _is_getenv(self, node: ast.AST) -> bool:
        if isinstance(node, ast.Attribute) and node.attr == "getenv":
            return isinstance(node.value, ast.Name) and node.value.id == "os"
        return isinstance(node, ast.Name) and node.id == "getenv"

    def _env_name_from_call(self, node: ast.Call, fn: ast.Attribute):
        # os.environ.get / setdefault / pop
        if isinstance(fn.value, ast.Attribute) and fn.value.attr == "environ" and fn.attr in ("get", "setdefault", "pop"):
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                dflt = None
                has = False
                if len(node.args) > 1:
                    dflt, has = norm_expr(node.args[1]), True
                return (node.args[0].value, has, dflt, fn.attr)
            return None
        # environ.get / environ.pop (from os import environ)
        if isinstance(fn.value, ast.Name) and fn.value.id == "environ" and fn.attr in ("get", "setdefault", "pop"):
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                dflt = None
                has = False
                if len(node.args) > 1:
                    dflt, has = norm_expr(node.args[1]), True
                return (node.args[0].value, has, dflt, fn.attr)
            return None
        # os.getenv / getenv
        if self._is_getenv(fn.value):
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                dflt = None
                has = False
                if len(node.args) > 1:
                    dflt, has = norm_expr(node.args[1]), True
                return (node.args[0].value, has, dflt, "getenv")
        return None

    @staticmethod
    def _handler_type(node: ast.ExceptHandler) -> str:
        if node.type is None:
            return "<bare>"
        if isinstance(node.type, ast.Tuple):
            return "(" + ", ".join(safe_unparse(e) for e in node.type.elts) + ")"
        return safe_unparse(node.type)

    @staticmethod
    def _is_broad(node: ast.ExceptHandler) -> bool:
        if node.type is None:
            return True
        names = []
        if isinstance(node.type, ast.Tuple):
            names = [safe_unparse(e) for e in node.type.elts]
        else:
            names = [safe_unparse(node.type)]
        return any(n in ("Exception", "BaseException") for n in names)

    def _body_summary(self, node: ast.ExceptHandler) -> str:
        body = list(node.body)
        # drop a leading docstring
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            body = body[1:]
        if not body:
            return "empty"
        if len(body) == 1:
            stmt = body[0]
            if isinstance(stmt, ast.Pass):
                return "pass"
            if isinstance(stmt, ast.Continue):
                return "continue"
            if isinstance(stmt, ast.Break):
                return "break"
            if isinstance(stmt, ast.Return):
                return "return_none" if stmt.value is None or safe_unparse(stmt.value) == "None" else f"return:{safe_unparse(stmt.value)[:40]}"
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
                return "ellipsis"
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = safe_unparse(stmt.value.func)
                return f"single_call:{call}"
        kinds = sorted({type(s).__name__ for s in body})
        return f"multi_stmts:{len(body)}:{'+'.join(kinds)}"


SILENT_KINDS = {"pass", "continue", "return_none", "break", "empty", "ellipsis"}


def io_signals_of(func: FuncCtx | None, src: str) -> list[str]:
    """Deterministic tags describing the write/IO behaviour of the enclosing function."""
    if func is None:
        return []
    seg = ast.get_source_segment(src, func.node) or ""
    tree = func.node
    tags: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            fn = n.func
            attr = fn.attr if isinstance(fn, ast.Attribute) else None
            base = safe_unparse(fn)
            if attr in FILE_WRITE_ATTRS:
                if attr in ("write_text", "write_bytes"):
                    tags.add("file_write_text")
                elif attr in ("replace", "rename", "move"):
                    tags.add("file_atomic_rename")
                elif attr == "dump":
                    tags.add("json_dump")
                else:
                    tags.add("file_mutation")
            if attr in ("load", "loads") and base.startswith(("json.", "yaml.")):
                tags.add("file_read")
            if base.startswith("open(") or attr == "open":
                tags.add("open_file")
            if isinstance(fn, ast.Name) and fn.id == "open":
                tags.add("open_file")
            root = base.split(".")[0] if base else ""
            if root in EXTERNAL_IO_ROOTS:
                tags.add(f"external_io:{root}")
            if attr and any(attr.startswith(pref) for pref in STATE_WRITE_RE):
                tags.add(f"state_write:{attr}")
            if attr in ("run", "check_output", "Popen", "call", "check_call") and root == "subprocess":
                tags.add("subprocess")
    # directory creation / makedirs
    if "mkdir" in seg or "makedirs" in seg:
        tags.add("mkdir")
    return sorted(tags)


def is_commit_or_io(tags: list[str]) -> bool:
    return any(
        t in ("file_write_text", "file_atomic_rename", "json_dump", "file_mutation",
              "open_file", "mkdir", "subprocess")
        or t.startswith("external_io:")
        or t.startswith("state_write:")
        for t in tags
    )


# ── atomic-pattern detection (temp write + os.replace) ───────────────────────
def mark_atomic_patterns(scanner: Scanner, sites: list[dict]) -> None:
    """Tag write_text sites that write a temp path later os.replace'd anywhere in the file."""
    module_tree = scanner.tree
    bodies: list[list[ast.stmt]] = []

    def collect(body: list[ast.stmt]):
        bodies.append(body)
        for stmt in body:
            for field in ("body", "orelse", "finalbody"):
                sub = getattr(stmt, field, None)
                if isinstance(sub, list) and sub and all(isinstance(s, ast.stmt) for s in sub):
                    collect(sub)
            for handler in getattr(stmt, "handlers", []) or []:
                collect(handler.body)

    collect(module_tree.body)

    replace_pairs: list[tuple[str, str]] = []  # (src_expr, dst_expr) in source order
    for body in bodies:
        for stmt in body:
            for n in ast.walk(stmt):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("replace", "rename"):
                    if isinstance(n.func.value, ast.Name) and n.func.value.id == "os" and len(n.args) >= 2:
                        replace_pairs.append((norm_expr(n.args[0]), norm_expr(n.args[1])))

    for site in sites:
        if site["kind"] == "write_text":
            site["in_temp_replace_pattern"] = any(pr[0] == site["target_expr"] for pr in replace_pairs)
        else:
            site["in_temp_replace_pattern"] = True  # os.replace IS the atomic step
        site["is_temp_path"] = any(
            tok in (site.get("target_expr") or "") for tok in (".tmp", "tmp", "temporary")
        )


# ── process-global mutation & full-environ forwarding (metadata-only index) ───
# Flags the operational hazards a convergence lens must negative-prove: a
# process-global interpreter mutation (an installed audit hook, a rebound stdlib
# seam) or a child launched with the entire parent environment. This is an index
# in the artifact metadata, never a Surface C row, so it never touches C_ENUM,
# the row caps or verify_surfaces.py; lane cards cite sites by path:line.
def _is_os_environ(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "environ"
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
    )


def _is_full_environ_expr(node: ast.AST) -> bool:
    """``os.environ`` or ``dict(os.environ)`` — the whole parent environment."""
    if _is_os_environ(node):
        return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "dict"
        and len(node.args) == 1
        and not node.keywords
        and _is_os_environ(node.args[0])
    )


class MutationScanner(ast.NodeVisitor):
    """Deterministic index of process-global mutations and full-environ forwarding.

    Three kinds, each a process-global side effect a single-process stress test
    must prove does not bleed across a boundary:

      * ``audithook``       — ``sys.addaudithook(...)`` installs a process-global hook;
      * ``os_open_rebind``  — ``os.open = ...`` rebinds a process-global stdlib seam;
      * ``environ_forward`` — a call forwarding ``env=os.environ`` / ``env=dict(os.environ)``
        to a child (the canonical sink is ``subprocess.Popen`` / ``subprocess.run``).
    """

    def __init__(self, rel: str):
        self.rel = rel
        self.stack: list[str] = []
        self.sites: list[dict] = []

    def _qualname(self) -> str:
        return ".".join(self.stack) or "<module>"

    def _scope(self, node: ast.AST, name: str) -> None:
        self.stack.append(name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._scope(node, node.name)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._scope(node, node.name)

    visit_AsyncFunctionDef = visit_FunctionDef

    def _record(self, lineno: int, kind: str) -> None:
        self.sites.append(
            {
                "path": self.rel,
                "line": lineno,
                "kind": kind,
                "enclosing_qualname": self._qualname(),
            }
        )

    def visit_Call(self, node: ast.Call) -> None:
        fn = node.func
        if (
            isinstance(fn, ast.Attribute)
            and fn.attr == "addaudithook"
            and isinstance(fn.value, ast.Name)
            and fn.value.id == "sys"
        ):
            self._record(node.lineno, "audithook")
        for kw in node.keywords:
            if kw.arg == "env" and _is_full_environ_expr(kw.value):
                self._record(kw.value.lineno, "environ_forward")
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            if (
                isinstance(target, ast.Attribute)
                and target.attr == "open"
                and isinstance(target.value, ast.Name)
                and target.value.id == "os"
            ):
                self._record(node.lineno, "os_open_rebind")
        self.generic_visit(node)


# ── desloppify detector join ────────────────────────────────────────────────
def load_desloppify(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def build_detector_lookup(dd: dict) -> dict:
    """repo-relative path -> {"lines": {line: [labels]}, "file_level": [labels]}"""
    idx: dict[str, dict] = {}
    def add(rel: str, line, label: str):
        entry = idx.setdefault(rel, {"lines": {}, "file_level": []})
        if line is None:
            label = f"file:{label}"
            if label not in entry["file_level"]:
                entry["file_level"].append(label)
        else:
            entry["lines"].setdefault(int(line), [])
            if label not in entry["lines"][int(line)]:
                entry["lines"][int(line)].append(label)

    for e in (dd.get("smells") or {}).get("entries", []) or []:
        for m in e.get("matches", []) or []:
            add(m["file"], m.get("line"), f"smells:{e['id']}")
    for name, payload in (dd.get("mechanical_detectors") or {}).items():
        if not payload:
            continue
        for ent in payload.get("entries", []) or []:
            f = ent.get("file")
            if not f:
                continue
            if name == "global_mutable_config":
                lines = ent.get("mutation_lines") or []
                add(f, ent.get("line"), "global_mutable_config:module")
                for ln in lines:
                    add(f, ln, "global_mutable_config:mutation")
            elif name == "dict_keys_flow":
                add(f, ent.get("line"), f"dict_keys:{ent.get('kind', 'flow')}")
            elif name == "dict_keys_schema_drift":
                add(f, None, "dict_keys:schema_drift")
            elif name == "signature_variance":
                add(f, None, "signature:variance")
    # scan-state index (any detector, includes structural/security/unused/props/...)
    for rel, items in (dd.get("scope_detector_index") or {}).items():
        for it in items:
            det = it["detector"]
            sub = it.get("sub") or ""
            label = f"{det}:{sub}" if sub else det
            if det == "smells":
                label = f"smells:{sub}"
            add(rel, it.get("line"), label)
    for entry in idx.values():
        entry["file_level"].sort()
        for k in entry["lines"]:
            entry["lines"][k].sort()
    return idx


def detectors_for(lookup: dict, rel: str, line: int | None) -> list[str]:
    entry = lookup.get(rel)
    if not entry:
        return []
    out = set(entry["file_level"])
    if line is not None:
        out.update(entry["lines"].get(int(line), []))
    return sorted(out)


# ── inventory cap map ───────────────────────────────────────────────────────
def load_cap_map() -> tuple[dict[str, str], dict[str, str]]:
    inv = json.loads(INVENTORY.read_text())
    path_cap: dict[str, str] = {}
    path_unit: dict[str, str] = {}
    for unit in inv.get("code_units", []):
        up = unit.get("path")
        cap = unit.get("primary_cap_id")
        files = unit.get("files") or ([up] if up else [])
        for f in files:
            if f and f.endswith(".py"):
                if f not in path_cap or path_cap[f] is None:
                    path_cap[f] = cap
                    path_unit[f] = up
    return path_cap, path_unit


# ── main extraction ─────────────────────────────────────────────────────────
def iter_scope_files(snapshot: Path) -> list[tuple[str, Path]]:
    out = []
    for root in SCOPE_ROOTS:
        for p in sorted((snapshot / root).rglob("*.py")):
            rel = p.relative_to(snapshot).as_posix()
            if any(rel.startswith(x) for x in EXCLUDE_PREFIXES):
                continue
            out.append((rel, p))
    return sorted(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Surface C — narrowed effect sites (deterministic N extraction)."
    )
    ap.add_argument(
        "--inventory",
        default=None,
        help="path to otto-inventory.json (default: <out-dir>/otto-inventory.json)",
    )
    ap.add_argument(
        "--desloppify",
        default=None,
        help="path to desloppify_run.json (default: <out-dir>/desloppify_run.json)",
    )
    ap.add_argument(
        "--desloppify-skill",
        default=None,
        help="installed desloppify skill dir (optional; enables the classify_error_strategy import)",
    )
    inventory_config.add_arguments(ap)
    args = ap.parse_args(argv)
    settings = inventory_config.load(args)

    global INVENTORY, DESLOPPIFY_SKILL, AS_OF
    INVENTORY = Path(args.inventory) if args.inventory else settings.out_dir / "otto-inventory.json"
    DESLOPPIFY_SKILL = args.desloppify_skill or os.environ.get("DESLOPPIFY_SKILL", "")
    AS_OF = settings.as_of_date.isoformat()

    snapshot = settings.src_dir / "otto"
    out_dir = settings.out_dir
    desloppify_path = Path(args.desloppify) if args.desloppify else out_dir / "desloppify_run.json"
    out_dir.mkdir(parents=True, exist_ok=True)

    cap_map, unit_map = load_cap_map()
    dd = load_desloppify(desloppify_path)
    lookup = build_detector_lookup(dd)
    classify = _load_classifier()

    files = iter_scope_files(snapshot)
    digest = hashlib.sha256()
    for rel, p in files:
        digest.update(rel.encode())
        digest.update(hashlib.sha256(p.read_bytes()).hexdigest().encode())

    write_rows: list[dict] = []
    except_rows: list[dict] = []
    env_readers: list[dict] = []
    dynamic_env_reads: list[dict] = []
    files_parsed = 0
    parse_failures: list[dict] = []
    mutation_sites: list[dict] = []

    for rel, path in files:
        src = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError as exc:
            parse_failures.append({"path": rel, "error": f"SyntaxError: {exc}"})
            continue
        files_parsed += 1
        sc = Scanner(rel, src)
        sc.tree = tree
        sc.visit(tree)
        mark_atomic_patterns(sc, sc.write_sites)

        # Metadata-only index of process-global mutations / full-environ forwarding
        # (never a Surface C row — see MutationScanner).
        ms = MutationScanner(rel)
        ms.visit(tree)
        mutation_sites.extend(ms.sites)

        # ── subkind 1: write ──
        for site in sc.write_sites:
            sig = sha8(site["path"], site["line"], site["kind"], site.get("target_expr"))
            row_id = f"C:write:{site['path']}:{site['line']}-{sig}"
            io_tags = io_signals_of(site["func"], src)
            write_rows.append(
                {
                    "row_id": row_id,
                    "surface": "C",
                    "subkind": "write",
                    "path": site["path"],
                    "line": site["line"],
                    "cap_id": cap_map.get(site["path"]),
                    "unit_path": unit_map.get(site["path"], site["path"]),
                    "n": {
                        "signal_ids": [f"N:{row_id}"],
                        "class": CLASS_BY_SUBKIND["write"],
                        "kind": site["kind"],
                        "is_atomic": site["is_atomic"],
                        "enclosing_qualname": site["enclosing_qualname"],
                        "target_path_expr": site.get("target_expr"),
                        "source_path_expr": site.get("src_expr"),
                        "encoding": site.get("encoding"),
                        "is_temp_path": site.get("is_temp_path", False),
                        "in_temp_replace_pattern": site.get("in_temp_replace_pattern", False),
                        "io_signals": io_tags,
                        "is_commit_or_io": is_commit_or_io(io_tags),
                        "code_context": sc.context(site["line"]),
                        "desloppify_detectors": detectors_for(lookup, site["path"], site["line"]),
                    },
                }
            )

        # ── subkind 2: except ──
        for h in sc.except_handlers:
            summary = h["body_summary"]
            silent = summary in SILENT_KINDS
            io_tags = io_signals_of(h["func"], src)
            commit_path = is_commit_or_io(io_tags)
            if not silent and not (h["is_broad"] and commit_path):
                continue
            handler_src = ast.get_source_segment(src, h["node"]) or ""
            strategy = classify(handler_src) if classify else None
            sig = sha8(h["path"], h["line"], h["handler_type"], summary)
            row_id = f"C:except:{h['path']}:{h['line']}-{sig}"
            except_rows.append(
                {
                    "row_id": row_id,
                    "surface": "C",
                    "subkind": "except",
                    "path": h["path"],
                    "line": h["line"],
                    "cap_id": cap_map.get(h["path"]),
                    "unit_path": unit_map.get(h["path"], h["path"]),
                    "priority": 0 if silent else 1,
                    "n": {
                        "signal_ids": [f"N:{row_id}"],
                        "class": CLASS_BY_SUBKIND["except"],
                        "enclosing_qualname": h["enclosing_qualname"],
                        "handler_type": h["handler_type"],
                        "is_broad": h["is_broad"],
                        "is_silent_swallow": silent,
                        "in_commit_path": commit_path,
                        "body_summary": summary,
                        "handler_class": (
                            "silent_swallow" if silent
                            else ("broad_except_commit_path" if h["is_broad"] and commit_path else "other")
                        ),
                        "io_signals": io_tags,
                        "classify_error_strategy": strategy,
                        "code_context": sc.context(h["line"]),
                        "desloppify_detectors": detectors_for(lookup, h["path"], h["line"]),
                    },
                }
            )

        env_readers.extend(sc.env_readers)
        dynamic_env_reads.extend(sc.dynamic_env_reads)

    # Metadata-only index of process-global mutations / full-environ forwarding
    # (deterministic; cited by lane cards as path:line — never a Surface C row).
    process_mutation_sites = sorted(mutation_sites, key=lambda s: (s["path"], s["line"], s["kind"]))

    # ── subkind 3: env ──
    by_var: dict[str, list[dict]] = {}
    for r in env_readers:
        by_var.setdefault(r["var_name"], []).append(r)
    env_rows: list[dict] = []
    for var in sorted(by_var):
        readers = sorted(by_var[var], key=lambda r: (r["path"], r["line"]))
        caps = sorted({cap_map.get(r["path"]) for r in readers if cap_map.get(r["path"])})
        primary = caps[0] if len(caps) == 1 else None
        first = readers[0]
        row_id = f"env::{var}"
        env_rows.append(
            {
                "row_id": row_id,
                "surface": "C",
                "subkind": "env",
                "path": first["path"],
                "line": first["line"],
                "cap_id": primary,
                "cap_ids": caps,
                "unit_path": unit_map.get(first["path"], first["path"]),
                "n": {
                    "signal_ids": [f"N:{row_id}"],
                    "class": CLASS_BY_SUBKIND["env"],
                    "var_name": var,
                    "reader_count": len(readers),
                    "readers": [
                        {
                            "path": r["path"],
                            "line": r["line"],
                            "enclosing_qualname": r["enclosing_qualname"],
                            "has_default": r["has_default"],
                            "default_expr": r["default_expr"],
                            "read_kind": r["read_kind"],
                            "cap_id": cap_map.get(r["path"]),
                        }
                        for r in readers
                    ],
                    "cap_ids": caps,
                    "distinct_cap_count": len(caps),
                    "read_kinds": sorted({r["read_kind"] for r in readers}),
                    "reader_files": sorted({r["path"] for r in readers}),
                    "desloppify_detectors": sorted(
                        {d for r in readers for d in detectors_for(lookup, r["path"], r["line"])}
                    ),
                },
            }
        )

    # ── capping (documented, deterministic) ──
    totals_before = {"write": len(write_rows), "except": len(except_rows), "env": len(env_rows)}
    overflow = {}

    non_atomic = [r for r in write_rows if not r["n"]["is_atomic"]]
    atomic = [r for r in write_rows if r["n"]["is_atomic"]]
    if len(write_rows) > WRITE_ATOMIC_CAP:
        keep = non_atomic + atomic[: max(0, WRITE_ATOMIC_CAP - len(non_atomic))]
        overflow["write"] = len(write_rows) - len(keep)
        write_rows = keep
    else:
        overflow["write"] = 0

    silent_pool = [r for r in except_rows if r["n"]["is_silent_swallow"]]
    broad_commit_pool = [r for r in except_rows if r["n"]["handler_class"] == "broad_except_commit_path"]
    except_pool = {"silent_swallow": len(silent_pool), "broad_except_commit_path": len(broad_commit_pool)}
    except_rows.sort(key=lambda r: (r["priority"], r["path"], r["line"]))
    overflow_index: list[dict] = []
    if len(except_rows) > CAPS["except"]:
        kept = except_rows[: CAPS["except"]]
        kept_ids = {r["row_id"] for r in kept}
        dropped = [r for r in except_rows if r["row_id"] not in kept_ids]
        overflow["except"] = len(dropped)
        overflow["except_dropped_by_class"] = {
            "silent_swallow": sum(1 for r in dropped if r["n"]["is_silent_swallow"]),
            "broad_except_commit_path": sum(1 for r in dropped if r["n"]["handler_class"] == "broad_except_commit_path"),
        }
        # Compact non-row index of what the cap cut so no signal is silently lost.
        overflow_index = [
            {
                "row_id": r["row_id"],
                "path": r["path"],
                "line": r["line"],
                "cap_id": r["cap_id"],
                "handler_class": r["n"]["handler_class"],
                "handler_type": r["n"]["handler_type"],
                "body_summary": r["n"]["body_summary"],
                "enclosing_qualname": r["n"]["enclosing_qualname"],
                "in_commit_path": r["n"]["in_commit_path"],
            }
            for r in dropped
        ]
        except_rows = kept
    else:
        overflow["except"] = 0
        overflow["except_dropped_by_class"] = {"silent_swallow": 0, "broad_except_commit_path": 0}

    if len(env_rows) > CAPS["env"]:
        overflow["env"] = len(env_rows) - CAPS["env"]
        env_rows = env_rows[: CAPS["env"]]
    else:
        overflow["env"] = 0

    rows = write_rows + except_rows + env_rows
    # final hard guarantee: total <= TOTAL_CAP
    if len(rows) > TOTAL_CAP:
        dropped = len(rows) - TOTAL_CAP
        overflow["total_capped"] = dropped
        rows = rows[:TOTAL_CAP]
    else:
        overflow["total_capped"] = 0

    # ── desloppify status summary ──
    req = (dd.get("requested_detectors") or {})
    def cnt(key):
        v = req.get(key)
        if not v:
            return 0
        if "count" in v:
            return v["count"]
        return len(v.get("entries", []) or [])

    desloppify_status = {
        "artifact": str(args.desloppify),
        "available": bool(dd),
        "tool": (dd.get("tool") or {}),
        "commands": [
            {"step": c["step"], "exit_code": c["exit_code"], "status": c["status"], "elapsed_s": c["elapsed_s"]}
            for c in (dd.get("commands") or [])
        ],
        "counts": {
            "broad_except": cnt("broad_except"),
            "swallowed_error": cnt("swallowed_error"),
            "empty_except": cnt("empty_except"),
            "silent_except": cnt("silent_except"),
            "unsafe_file_write": cnt("unsafe_file_write"),
            "subprocess_no_timeout": cnt("subprocess_no_timeout"),
            "global_mutable_config": cnt("global_mutable_config"),
            "dict_keys": (
                len(((dd.get("mechanical_detectors") or {}).get("dict_keys_flow") or {}).get("entries", []) or [])
                + len(((dd.get("mechanical_detectors") or {}).get("dict_keys_schema_drift") or {}).get("entries", []) or [])
            ),
            "signature": cnt("signature"),
        },
        "scan_objective_score": (dd.get("scan_summary") or {}).get("objective_score"),
        "scan_strict_score": (dd.get("scan_summary") or {}).get("strict_score"),
        "counts_note": (
            "counts are whole-tree results from the desloppify run over a scratch copy of the snapshot "
            "(dev/, tests/, integrations/ included); per-row joins use only surface C scope"
        ),
        "note": "mechanical detectors only; the scan `review`/subjective pass was never invoked",
    }

    metadata = {
        "surface": "C",
        "title": "Narrowed Effect Sites (P2 commit safety)",
        "generated_by": "extract_surface_c.py",
        "as_of": AS_OF,
        "source_snapshot": str(snapshot),
        "scope": {
            "include": [f"{r}/**/*.py" for r in SCOPE_ROOTS],
            "exclude": list(EXCLUDE_PREFIXES),
            "files_in_scope": len(files),
            "files_parsed": files_parsed,
            "parse_failures": parse_failures,
            "in_contract_call_kinds": [".write_text(", "os.replace(", "os.rename("],
            "excluded_call_kinds": ["write_bytes", "shutil.move", "json.dump", "open(...,'w')"],
            "excluded_call_kinds_reason": (
                "surface C's `write` subkind is contract-limited to .write_text( and os.replace/os.rename; "
                "other write forms still appear as enclosing-function io_signals"
            ),
        },
        "caps": {"total": TOTAL_CAP, **CAPS},
        "counts": {"write": len(write_rows), "except": len(except_rows), "env": len(env_rows), "total": len(rows)},
        "totals_before_cap": totals_before,
        "pool_by_class": {
            "write": {
                "write_text_non_atomic": sum(1 for r in write_rows if not r["n"]["is_atomic"]),
                "os_replace_or_rename_atomic": sum(1 for r in write_rows if r["n"]["is_atomic"]),
            },
            "except": except_pool,
            "env": {"distinct_names": len(env_rows)},
        },
        "overflow": overflow,
        "overflow_index": {
            "note": (
                "rows the per-subkind cap cut (not counted in rows[]); listed so no deterministic "
                "signal is silently lost"
            ),
            "count": len(overflow_index),
            "entries": overflow_index,
        },
        "process_mutation_sites": {
            "note": (
                "Metadata-only index (not Surface C rows); flags process-global interpreter "
                "mutations and full-environ child forwarding."
            ),
            "count": len(process_mutation_sites),
            "entries": process_mutation_sites,
        },
        "dynamic_env_reads": {
            "count": len(dynamic_env_reads),
            "note": "os.environ[<non-literal>] reads — no stable variable name, so no row",
            "sites": dynamic_env_reads,
        },
        "priority_rule": {
            "write": "all non-atomic .write_text first, then atomic os.replace/os.rename, up to 115 when overflowing",
            "except": "silent swallows (priority 0) first, then broad excepts on commit/IO paths (priority 1), cap 82",
            "env": "one row per distinct variable name, cap 53",
        },
        "except_cap_effect": {
            "silent_swallow_total": except_pool["silent_swallow"],
            "broad_except_commit_path_total": except_pool["broad_except_commit_path"],
            "silent_swallow_kept": sum(1 for r in except_rows if r["n"]["is_silent_swallow"]),
            "broad_except_commit_path_kept": sum(1 for r in except_rows if r["n"]["handler_class"] == "broad_except_commit_path"),
            "kept_silent_that_are_also_broad_and_commit_path": sum(
                1 for r in except_rows if r["n"]["is_silent_swallow"] and r["n"]["is_broad"] and r["n"]["in_commit_path"]
            ),
            "note": (
                "contract priority is silent-swallows-first, so with 137 silent swallows > cap 82 every "
                "broad-except-commit-path row overflows; the full overflow set is listed in overflow_index"
            ),
        },
        "row_id_scheme": {
            "write": "C:write:<path>:<line>-<sha8>",
            "except": "C:except:<path>:<line>-<sha8>",
            "env": "env::<VAR_NAME>",
        },
        "n_signal_ids": "each row's n.signal_ids[0] == 'N:' + row_id",
        "n_class_by_subkind": CLASS_BY_SUBKIND,
        "n_class_note": (
            "every row carries n.class so verify_surfaces.py c_class()/C_ENUM resolves it: "
            "write->writes, except->excepts, env->env"
        ),
        "cap_map_source": str(INVENTORY),
        "desloppify": desloppify_status,
        "classify_error_strategy_source": _CLASSIFY_SOURCE,
        "determinism": {
            "input_digest_sha256": digest.hexdigest(),
            "row_order": "write rows in file/line order, then except rows by (priority,path,line), then env rows by name",
            "network": False,
            "llm": False,
        },
        "subkind_definitions": {
            "write": "every production .write_text( call and os.replace/os.rename call site",
            "except": "silent except ...: pass|continue|return None and broad except Exception inside write/board/state/IO functions",
            "env": "one row per distinct os.environ/os.getenv variable name",
        },
    }

    (out_dir / "surface_c_n.json").write_text(
        json.dumps({"metadata": metadata, "rows": rows}, indent=1) + "\n"
    )

    # ── sample artifact ──
    def sample(pool: list[dict], key, want: int = 5) -> list[dict]:
        """Deterministic, spread-out picks (stride across a diversity-ordered pool)."""
        if not pool:
            return []
        s = sorted(pool, key=key)
        if len(s) <= want:
            return s
        step = max(1, len(s) // want)
        picked: list[dict] = []
        seen: set[str] = set()
        for pos in range(0, len(s), step):
            if len(picked) == want:
                break
            if s[pos]["row_id"] not in seen:
                picked.append(s[pos])
                seen.add(s[pos]["row_id"])
        for r in s:
            if len(picked) == want:
                break
            if r["row_id"] not in seen:
                picked.append(r)
                seen.add(r["row_id"])
        return picked

    sample_payload = {
        "surface": "C",
        "generated_by": "extract_surface_c.py",
        "as_of": metadata["as_of"],
        "caps": metadata["caps"],
        "priority_rule": metadata["priority_rule"],
        "row_id_scheme": metadata["row_id_scheme"],
        "counts": metadata["counts"],
        "totals_before_cap": totals_before,
        "overflow": overflow,
        "desloppify_status": desloppify_status,
        "samples_note": (
            "5 deterministic, spread-out rows per subkind so `look_for`/`skip` contracts can be drafted "
            "without reading raw source; full population is in surface_c_n.json"
        ),
        "samples": {
            "write": sample(write_rows, lambda r: (r.get("cap_id") or "~", r["path"], r["line"])),
            "except": sample(except_rows, lambda r: (r.get("cap_id") or "~", r["path"], r["line"])),
            "env": sample(env_rows, lambda r: (-r["n"]["reader_count"], r["n"]["var_name"])),
        },
        "counts_detail": {
            "write": {
                "total": len(write_rows),
                "write_text_non_atomic": sum(1 for r in write_rows if not r["n"]["is_atomic"]),
                "atomic_replace_or_rename": sum(1 for r in write_rows if r["n"]["is_atomic"]),
                "temp_replace_pattern": sum(1 for r in write_rows if r["n"]["in_temp_replace_pattern"]),
                "commit_or_io": sum(1 for r in write_rows if r["n"]["is_commit_or_io"]),
                "distinct_files": len({r["path"] for r in write_rows}),
                "distinct_caps": len({r["cap_id"] for r in write_rows if r["cap_id"]}),
                "with_desloppify_flags": sum(1 for r in write_rows if r["n"]["desloppify_detectors"]),
            },
            "except": {
                "total": len(except_rows),
                "silent_swallow": sum(1 for r in except_rows if r["n"]["is_silent_swallow"]),
                "broad_commit_path": sum(1 for r in except_rows if r["n"]["handler_class"] == "broad_except_commit_path"),
                "broad_total": sum(1 for r in except_rows if r["n"]["is_broad"]),
                "body_summaries": _tally(r["n"]["body_summary"] for r in except_rows),
                "handler_types": _tally(r["n"]["handler_type"] for r in except_rows),
                "classify_error_strategy": _tally(str(r["n"]["classify_error_strategy"]) for r in except_rows),
                "distinct_files": len({r["path"] for r in except_rows}),
                "with_desloppify_flags": sum(1 for r in except_rows if r["n"]["desloppify_detectors"]),
            },
            "env": {
                "total": len(env_rows),
                "multi_reader": sum(1 for r in env_rows if r["n"]["reader_count"] > 1),
                "multi_cap": sum(1 for r in env_rows if r["n"]["distinct_cap_count"] > 1),
                "no_cap": sum(1 for r in env_rows if not r["n"]["cap_ids"]),
                "read_kinds": _tally(k for r in env_rows for k in r["n"]["read_kinds"]),
                "readers_with_default": sum(
                    1 for r in env_rows for rd in r["n"]["readers"] if rd["has_default"]
                ),
                "dynamic_index_reads": len(dynamic_env_reads),
                "with_desloppify_flags": sum(1 for r in env_rows if r["n"]["desloppify_detectors"]),
                "top_by_readers": [
                    {"var_name": r["n"]["var_name"], "reader_count": r["n"]["reader_count"],
                     "cap_ids": r["n"]["cap_ids"]}
                    for r in sorted(env_rows, key=lambda r: (-r["n"]["reader_count"], r["n"]["var_name"]))[:10]
                ],
            },
        },
    }
    (out_dir / "surface_c_sample.json").write_text(json.dumps(sample_payload, indent=1) + "\n")

    print(json.dumps({
        "counts": metadata["counts"],
        "totals_before_cap": totals_before,
        "overflow": overflow,
        "files_in_scope": len(files),
        "keys": {
            "write": sorted({r["row_id"] for r in write_rows})[:3],
            "except": sorted({r["row_id"] for r in except_rows})[:3],
            "env": sorted({r["row_id"] for r in env_rows})[:3],
        },
    }, indent=1))
    return 0


def _tally(it) -> dict:
    out: dict[str, int] = {}
    for v in it:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


if __name__ == "__main__":
    raise SystemExit(main())
