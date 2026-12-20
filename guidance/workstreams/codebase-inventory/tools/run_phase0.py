#!/usr/bin/env python3
"""Phase 0: deterministically enrich the Otto baseline inventory.

Inputs (read-only; resolved from --config / --src-dir / --work-dir):
  <work-dir>/baseline.json            structural baseline
  <src-dir>/{otto,astrid-dev,astrid-marketing-main,astrid-marketing-v05}
  the consumer repos named in [[consumers]]
  read-only git history in the framework repo ([target].repo / [target].ref)

Outputs:
  <work-dir>/phase0.json          full enriched inventory
  <work-dir>/registry_input.json  compact Phase 1 digest

Everything here is deterministic: no wall-clock reads, no network, sorted outputs,
and a self-check that proves `preamble_loc + sum(symbol.loc) == file.loc` for every
framework Python file. The reference date comes from --as-of (default: today, UTC).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tomllib
import urllib.parse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory_config  # noqa: E402

# --------------------------------------------------------------------------- #
# constants (paths / identities are resolved in main() from the config)
# --------------------------------------------------------------------------- #
SRC = Path(inventory_config.DEFAULT_SRC_DIRNAME)
WORK = Path(inventory_config.DEFAULT_WORK_DIRNAME)
OTTO = SRC / "otto"
ASTRID_DEV = SRC / "astrid-dev"
MKT_MAIN = SRC / "astrid-marketing-main"
MKT_ADOPT = SRC / "astrid-marketing-v05"
RELAY = SRC / "personal-relay"
SECOND_RM = SRC / "second-rm"
OTTO_REPO = OTTO
OTTO_REF = "origin/main"

NOW = datetime.now(timezone.utc)
CUT_30D = NOW - timedelta(days=30)

CUT_90D = NOW - timedelta(days=90)

# concept kinds the Phase 1 registry keeps even when nothing imports them
CONCEPT_KINDS = ("dataclass", "namedtuple", "typeddict", "enum", "protocol")

RELEASE_TAGS = ["v0.1.0", "v0.2.0", "v0.3.0", "v0.3.1", "v0.4.0", "v0.5.0"]
LAST_RELEASE_TAG = "v0.5.0"

FRAMEWORK_PREFIXES = ("otto/", "templates/", "guidance/", "deploy/aws/", "scripts/",
                      "integrations/", "docs/", "examples/", ".github/")
WORKSPACE_PREFIX = "dev/"

PY_EXT = ".py"
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".ruff_cache",
             ".pytest_cache", ".mypy_cache", ".generated"}

# Otto commit each consumer is pinned to when the config names no pin.
DEFAULT_CONSUMER_PINS = {
    "astrid_dev": "d0eb3775714513accd155825ba89aaab6acbc8ee",
    "mkt_main": "2c444949cf8a691431345c2199ca7df08ca8b65c",
    "mkt_adopt": "31249c4d46c88c55825c4fba2be005d4b02bbcd2",
    "otto_dev": "31249c4d46c88c55825c4fba2be005d4b02bbcd2",
    "personal_relay": "c2667fc1ec7e7ea4250663c79b329faba223397c",
    "second_rm": "31249c4d46c88c55825c4fba2be005d4b02bbcd2",
}
CONSUMER_ORDER = ["astrid_dev", "mkt_main", "mkt_adopt", "otto_dev",
                  "personal_relay", "second_rm"]


def default_consumers() -> dict[str, dict]:
    """Consumer roots/scope/toml used unless the config overrides them."""
    return {
        "astrid_dev": {"root": ASTRID_DEV, "scope": "", "toml": "otto.toml",
                       "lang": "whole astrid-dev checkout"},
        "mkt_main": {"root": MKT_MAIN, "scope": "", "toml": "otto.toml",
                     "lang": "astrid-marketing origin/main snapshot"},
        "mkt_adopt": {"root": MKT_ADOPT, "scope": "", "toml": "otto.toml",
                      "lang": "astrid-marketing adoption/v0.5.0 snapshot"},
        "otto_dev": {"root": OTTO, "scope": "dev/", "toml": "dev/otto.toml",
                     "lang": "Otto's own dev/ workspace"},
        "personal_relay": {"root": RELAY, "scope": "", "toml": None,
                           "lang": "personal-relay checkout (no otto.toml)"},
        "second_rm": {"root": SECOND_RM, "scope": "", "toml": "otto.toml",
                      "lang": "2nd-Renaissance-Man checkout"},
    }


#: resolved in main() from default_consumers() + the config
CONSUMERS: dict[str, dict] = {}
CONSUMER_PINS: dict[str, str] = dict(DEFAULT_CONSUMER_PINS)

# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def line_count(text: str) -> int:
    return len(text.splitlines())


def iso_to_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def intro_sort_key(code: str) -> tuple:
    if code in RELEASE_TAGS:
        return (0, RELEASE_TAGS.index(code), "")
    return (1, 0, code)


def first_paragraph(doc: str | None) -> str | None:
    if not doc:
        return None
    para = re.split(r"\n\s*\n", doc.strip(), maxsplit=1)[0]
    return " ".join(para.split())


def dotted(node: ast.AST) -> str | None:
    """Dotted source name of a Name/Attribute expression, else None."""
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    elif isinstance(cur, ast.Call):
        return dotted(cur.func)
    else:
        return None
    return ".".join(reversed(parts))


def decorator_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Call):
        return dotted(node.func)
    return dotted(node)


def walk_files(root: Path, suffixes: tuple[str, ...] | None = None) -> list[Path]:
    out: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix == ".pyc":
            continue
        if suffixes is not None and path.suffix not in suffixes:
            continue
        out.append(path)
    return sorted(out)


def rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


# --------------------------------------------------------------------------- #
# git index (one batch pass per repo/ref)
# --------------------------------------------------------------------------- #
def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


class GitIndex:
    """Cached, batched read-only git access for the otto repository."""

    def __init__(self, repo: Path, ref: str):
        self.repo = repo
        self.ref = ref
        self._history: dict[str, list[tuple[str, str]]] | None = None
        self._trees: dict[str, set[str]] = {}

    # -- one pass over every commit on the ref --------------------------------
    def history(self) -> dict[str, list[tuple[str, str]]]:
        if self._history is None:
            raw = git(self.repo, "log", self.ref, "--name-only", "--no-renames",
                      "--format=%x01%H%x1f%cI")
            hist: dict[str, list[tuple[str, str]]] = defaultdict(list)
            for chunk in raw.split("\x01")[1:]:
                lines = chunk.split("\n")
                if not lines or "\x1f" not in lines[0]:
                    continue
                sha, iso = lines[0].split("\x1f", 1)
                for name in lines[1:]:
                    name = name.strip()
                    if name and name != self.ref:
                        hist[name].append((sha, iso))
            self._history = dict(hist)
        return self._history

    def tree(self, rev: str) -> set[str]:
        if rev not in self._trees:
            out = git(self.repo, "ls-tree", "-r", "--name-only", rev)
            self._trees[rev] = {ln.strip() for ln in out.splitlines() if ln.strip()}
        return self._trees[rev]

    def tag_map(self) -> dict[str, str]:
        out = {}
        for tag in RELEASE_TAGS:
            sha = git(self.repo, "rev-parse", f"{tag}^{{commit}}").strip()
            out[tag] = sha
        return out

    def head_commit(self, ref: str) -> tuple[str, str, str]:
        raw = git(self.repo, "log", "-1", "--format=%H%x1f%cI%x1f%s", ref).strip()
        sha, date, subject = raw.split("\x1f", 2)
        return sha, date, subject


# --------------------------------------------------------------------------- #
# import/module resolution
# --------------------------------------------------------------------------- #
def rel_import_target(file_rel: str, level: int, module: str | None,
                      known: set[str]) -> str | None:
    """Resolve a relative `from . import x` target to a repo-relative file."""
    parts = file_rel[:-3].split("/")
    pkg = parts[:-1]
    if level > 1:
        pkg = pkg[: len(pkg) - (level - 1)]
    base = list(pkg)
    if module:
        base += module.split(".")
    return resolve_dotted(base, known)


def resolve_dotted(parts: list[str], known: set[str]) -> str | None:
    for cut in range(len(parts), 0, -1):
        cand = "/".join(parts[:cut])
        for probe in (f"{cand}.py", f"{cand}/__init__.py"):
            if probe in known:
                return probe
    return None


def file_import_aliases(tree: ast.AST, file_rel: str,
                        known: set[str]) -> dict[str, str]:
    """alias name -> repo-relative module file used by calls inside `file_rel`."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith(("otto", "deploy", "scripts")):
                    target = resolve_dotted(alias.name.split("."), known)
                    if target:
                        aliases[alias.asname or alias.name.split(".")[0]] = target
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                target = rel_import_target(file_rel, node.level, module, known)
            else:
                target = resolve_dotted(module.split("."), known) if module else None
            if not target:
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                # `from otto import lanes` -> submodule file if it resolves
                sub = resolve_dotted((module.split(".") if module else []) + [alias.name],
                                     known)
                aliases[alias.asname or alias.name] = (
                    sub if sub and (not node.level) and module == "otto" else target)
    return aliases


# --------------------------------------------------------------------------- #
# io signals
# --------------------------------------------------------------------------- #
WRITE_ATTRS = {"write_text", "write_bytes"}
WRITE_DOTTED = {
    "os.replace", "os.makedirs", "os.mkdir", "os.rename", "os.remove", "os.rmdir",
    "shutil.move", "shutil.copy", "shutil.copyfile", "shutil.rmtree", "shutil.copy2",
    "tempfile.NamedTemporaryFile", "tempfile.mkstemp", "tempfile.mkdtemp",
    "json.dump", "tomllib.load",
}
NETWORK_MODULES = {"urllib", "http", "socket", "requests", "httpx", "aiohttp",
                   "urllib3", "ftplib", "smtplib", "asyncio"}


# --------------------------------------------------------------------------- #
# URL host matching (whole-label, never a bare substring)
# --------------------------------------------------------------------------- #
_URL_RE = re.compile(r"[a-z][a-z0-9+.\-]*://[^\s\"'`<>()\[\]{},]+", re.IGNORECASE)
_BARE_HOST_RE = re.compile(
    r"(?<![\w.\-])[a-z0-9\-]+(?:\.[a-z0-9\-]+)+(?![\w.\-])", re.IGNORECASE)


def _host_matches(text: str, suffix: str) -> bool:
    """True when *text* names a URL whose host is *suffix* or a subdomain of it.

    Candidates are parsed with :mod:`urllib.parse` and compared against whole
    host labels, so ``github.com`` never matches an unrelated domain that merely
    embeds it (e.g. ``github.com.example.net``). Scheme-less hosts are accepted.
    """
    for candidate in _URL_RE.findall(text) + _BARE_HOST_RE.findall(text):
        host = urllib.parse.urlparse(
            candidate if "//" in candidate else "//" + candidate).hostname or ""
        if host == suffix or host.endswith("." + suffix):
            return True
    return False


def io_signals(tree: ast.AST | None, path: str, text: str) -> list[str]:
    if tree is None:
        return []
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module.split(".")[0])
    calls: set[str] = set()
    opens_write = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = dotted(node.func)
            if name:
                calls.add(name)
            if name in ("open", "io.open") and len(node.args) >= 2:
                mode = node.args[1]
                if isinstance(mode, ast.Constant) and isinstance(mode.value, str) \
                        and ("w" in mode.value or "a" in mode.value or "+" in mode.value):
                    opens_write = True
            if node.keywords:
                for kw in node.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, ast.Constant) \
                            and isinstance(kw.value.value, str) \
                            and any(c in kw.value.value for c in "wa+"):
                        opens_write = True

    sig: set[str] = set()

    if ("markdown" in imports or "markdown" in path.lower()
            or re.search(r"\|\s*:?-{3,}", text)):
        sig.add("markdown")
    if imports & {"tomllib", "tomli", "toml"}:
        sig.add("toml")
    if imports & {"yaml", "ruamel"}:
        sig.add("yaml")
    if imports & {"git"} or "otto.git" in imports or re.search(r'["\']git["\']', text) \
            or re.search(r"\bgit\s+-C\b", text):
        sig.add("git")
    if imports & {"gh"} or "otto.gh" in text or _host_matches(text, "github.com") \
            or re.search(r"\botto\.effects\b", text):
        sig.add("github-api")
    if "subprocess" in imports:
        sig.add("subprocess")
    if imports & {"boto3", "botocore"} or _host_matches(text, "amazonaws.com"):
        sig.add("aws-api")
    if imports & NETWORK_MODULES:
        sig.add("http-network")
    if imports & {"sqlite3"}:
        sig.add("sqlite")
    if opens_write or (calls & WRITE_DOTTED) or any(
            c.rsplit(".", 1)[-1] in WRITE_ATTRS for c in calls):
        sig.add("filesystem-write")
    if imports & {"json"} and (opens_write or calls & WRITE_DOTTED
                               or any(c.rsplit(".", 1)[-1] in WRITE_ATTRS for c in calls)
                               or "flock" in calls or "os.replace" in calls):
        sig.add("json-state")
    if not sig:
        sig.add("pure-memory")
    return sorted(sig)


# --------------------------------------------------------------------------- #
# provenance codes
# --------------------------------------------------------------------------- #
CODE_RE = re.compile(
    r"(?<![A-Za-z0-9_])("
    r"[A-Z]{1,5}-\d+[a-z]?"          # TD-2b, HB-4, SWN-5, DS-8
    r"|[A-Z]{1,5}-[A-Z]\d+"          # TM-R1
    r"|[A-Z]\d{1,2}[a-z]?"           # C6, C8, C11, C5a
    r")(?![A-Za-z0-9_])")
CODE_BLOCKLIST = {
    "SHA-256", "SHA-1", "SHA-224", "SHA-384", "SHA-512", "UTF-8", "UTF-16",
    "UTF-32", "RFC-822", "RFC-2119", "RFC-5322", "RFC-3339", "ISO-8601",
    "A-Z0", "A-Z9", "X-2", "Y-2", "Z-2",
}


def origin_codes(tree: ast.AST | None, text: str) -> list[str]:
    """Provenance codes from the module docstring plus the first 40 lines."""
    chunks = []
    if tree is not None:
        doc = ast.get_docstring(tree)
        if doc:
            chunks.append(doc)
    chunks.append("\n".join(text.splitlines()[:40]))
    found = set()
    for chunk in chunks:
        for match in CODE_RE.finditer(chunk):
            code = match.group(1)
            if code in CODE_BLOCKLIST:
                continue
            found.add(code)
    return sorted(found)


# --------------------------------------------------------------------------- #
# boundary facts
# --------------------------------------------------------------------------- #
ORG_TOKENS = ["astrid", "banodoco", "peteromallet", "minkhole"]
SHELL_RE = re.compile(r"\bsubprocess\.(run|Popen|call|check_output|check_call)\b")
ENV_RE = re.compile(r"\bos\.(environ|getenv|putenv)\b")
NET_RE = re.compile(r"\b(urllib|http\.client|socket|requests|httpx|aiohttp)\b")


def boundary_facts(path: str, text: str) -> list[dict]:
    facts: list[dict] = []
    lines = text.splitlines()
    for idx, line in enumerate(lines, start=1):
        low = line.lower()
        for token in ORG_TOKENS:
            if re.search(rf"(?<![a-z0-9_]){token}(?![a-z0-9_])", low):
                facts.append({"kind": "hardcoded-org-literal",
                              "evidence": f"{path}:{idx}",
                              "note": f"'{token}' in framework code: {line.strip()[:160]}"})
                break
        if SHELL_RE.search(line):
            facts.append({"kind": "shell-subprocess",
                          "evidence": f"{path}:{idx}",
                          "note": line.strip()[:160]})
        if ENV_RE.search(line):
            facts.append({"kind": "env-var",
                          "evidence": f"{path}:{idx}",
                          "note": line.strip()[:160]})
        if NET_RE.search(line) and ("import" in line or "(" in line):
            facts.append({"kind": "network-call",
                          "evidence": f"{path}:{idx}",
                          "note": line.strip()[:160]})
    return facts


# --------------------------------------------------------------------------- #
# framework python analysis
# --------------------------------------------------------------------------- #
def framework_py_files() -> list[str]:
    out = []
    for path in walk_files(OTTO, (PY_EXT,)):
        r = rel(path, OTTO)
        if r.startswith("otto/starter/"):
            continue
        if r.startswith(("otto/", "deploy/aws/", "scripts/")):
            out.append(r)
    return sorted(out)


class FileAnalysis:
    __slots__ = ("path", "text", "tree", "loc", "lines", "symbols", "concepts",
                 "preamble_loc", "docstring", "codes", "signals", "aliases")

    def __init__(self, path: str, text: str):
        self.path = path
        self.text = text
        self.lines = text.splitlines()
        self.loc = len(self.lines)
        try:
            self.tree: ast.AST | None = ast.parse(text)
        except SyntaxError:
            self.tree = None


def analyse_framework_file(path: str, text: str) -> FileAnalysis:
    fa = FileAnalysis(path, text)
    fa.symbols = []
    fa.concepts = []
    fa.docstring = first_paragraph(ast.get_docstring(fa.tree)) if fa.tree else None
    fa.codes = origin_codes(fa.tree, text)
    fa.signals = io_signals(fa.tree, path, text)
    fa.aliases: dict[str, str] = {}
    if fa.tree is None:
        fa.preamble_loc = fa.loc
        return fa

    known = FRAMEWORK_FILE_SET
    fa.aliases = file_import_aliases(fa.tree, path, known)

    used = 0
    for node in fa.tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            for dec in node.decorator_list:
                start = min(start, dec.lineno)
            end = node.end_lineno or node.lineno
            if isinstance(node, ast.ClassDef):
                kind = "class"
            elif isinstance(node, ast.AsyncFunctionDef):
                kind = "async-function"
            else:
                kind = "function"
            decs = [decorator_name(d) for d in node.decorator_list]
            is_dc = any((d or "").endswith("dataclass") for d in decs)
            calls: set[str] = set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    name = dotted(sub.func)
                    if not name:
                        continue
                    root = name.split(".")[0]
                    if root in fa.aliases and fa.aliases[root] != path:
                        calls.add(fa.aliases[root])
                    else:
                        target = resolve_dotted(name.split("."), known)
                        if target and target != path:
                            calls.add(target)
            fa.symbols.append({
                "id": f"{path}::{node.name}",
                "path": path,
                "name": node.name,
                "kind": kind,
                "start": start,
                "end": end,
                "loc": end - start + 1,
                "is_private": node.name.startswith("_"),
                "is_dataclass": is_dc,
                "doc_first_line": first_paragraph(ast.get_docstring(node)),
                "internal_calls_modules": sorted(calls),
            })
            used += end - start + 1

            if isinstance(node, ast.ClassDef):
                concept = classify_concept(node, decs)
                if concept:
                    fa.concepts.append({
                        "name": node.name,
                        "path": path,
                        "line": start,
                        "kind": concept,
                        "doc_first_line": first_paragraph(ast.get_docstring(node)),
                    })
    fa.preamble_loc = fa.loc - used
    return fa


def classify_concept(node: ast.ClassDef, decs: list[str | None]) -> str | None:
    bases = {b for b in (dotted(base) for base in node.bases) if b}
    simple = {b.rsplit(".", 1)[-1] for b in bases}
    if any((d or "").endswith("dataclass") for d in decs):
        return "dataclass"
    if "NamedTuple" in simple:
        return "namedtuple"
    if "TypedDict" in simple:
        return "typeddict"
    if simple & {"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"}:
        return "enum"
    if "Protocol" in simple:
        return "protocol"
    if not node.name.startswith("_"):
        return "class"
    return None


# --------------------------------------------------------------------------- #
# consumer scans
# --------------------------------------------------------------------------- #
def consumer_py_files(root: Path, scope: str) -> list[Path]:
    files = walk_files(root, (PY_EXT,))
    if scope:
        files = [p for p in files if rel(p, root).startswith(scope)]
    return files


def scan_consumer_imports(files: list[Path], root: Path, known: set[str]) -> dict:
    """dotted otto module -> {files, symbols, private_symbols, module_import}."""
    modules: dict[str, dict] = {}

    def entry(mod: str) -> dict:
        return modules.setdefault(mod, {"files": [], "symbols": [],
                                        "private_symbols": [], "module_import": False})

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
                        e = entry(alias.name)
                        if file_rel not in e["files"]:
                            e["files"].append(file_rel)
                        e["module_import"] = True
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level:
                    continue
                if not (module == "otto" or module.startswith("otto.")):
                    e = entry(module)
                    if file_rel not in e["files"]:
                        e["files"].append(file_rel)
                    for alias in node.names:
                        if alias.name == "*":
                            e["symbols"].append("*")
                        elif alias.name.startswith("_"):
                            e["private_symbols"].append(alias.name)
                        else:
                            e["symbols"].append(alias.name)
    for e in modules.values():
        e["files"] = sorted(set(e["files"]))
        e["symbols"] = sorted(set(e["symbols"]))
        e["private_symbols"] = sorted(set(e["private_symbols"]))
    return dict(sorted(modules.items()))


INVOKE_PATTERNS = [
    re.compile(r"(?:^|[\s|(&`\"'])(?:uvx|uv run|python3? -m|nox -s)\s+otto\s+([a-z][a-z0-9-]*)"
               r"(?:\s+([a-z][a-z0-9-]*))?"),
    re.compile(r"(?:^|[\s|(&`\"'])otto\s+([a-z][a-z0-9-]*)(?:\s+([a-z][a-z0-9-]*))?"),
    re.compile(r"[\"']otto[\"']\s*,\s*[\"']([a-z][a-z0-9-]*)[\"'](?:\s*,\s*[\"']([a-z][a-z0-9-]*)"
               r"[\"'](?!\s*[:=]))?"),
]
SCAN_SUFFIXES = (".yml", ".yaml", ".sh", ".md", ".py", ".toml", ".json", ".txt")


def invocation_keys(text: str, commands: set[str], subcommands: set[str]) -> set[str]:
    keys = set()
    for pattern in INVOKE_PATTERNS:
        for match in pattern.finditer(text):
            cmd, sub = match.group(1), match.group(2)
            if cmd not in commands:
                continue
            key = f"otto {cmd}"
            if sub and sub in subcommands:
                key = f"{key} {sub}"
            keys.add(key)
    return keys


def scan_consumer_cli(root: Path, commands: set[str], subcommands: set[str]) -> dict:
    """One pass per consumer: `otto <cmd>` invocations across every text file."""
    invocations: dict[str, list[str]] = {}
    for path in walk_files(root):
        if path.suffix not in SCAN_SUFFIXES:
            continue
        file_rel = rel(path, root)
        for key in invocation_keys(read_text(path), commands, subcommands):
            invocations.setdefault(key, [])
            if file_rel not in invocations[key]:
                invocations[key].append(file_rel)
    return {k: sorted(v) for k, v in sorted(invocations.items())}



# --------------------------------------------------------------------------- #
# otto.toml parsing
# --------------------------------------------------------------------------- #
def flatten_toml(node, prefix: str = "") -> list[tuple[str, object]]:
    """Every scalar leaf as (dotted key path, value); lists keep the parent path."""
    out: list[tuple[str, object]] = []
    if isinstance(node, dict):
        for key in sorted(node):
            path = f"{prefix}.{key}" if prefix else str(key)
            out.extend(flatten_toml(node[key], path))
    elif isinstance(node, list):
        for item in node:
            out.extend(flatten_toml(item, prefix))
    else:
        out.append((prefix, node))
    return out


def toml_key_paths(node, prefix: str = "") -> list[str]:
    """Every dotted container key set below `node` (used for the per-consumer schema)."""
    out: list[str] = []
    if isinstance(node, dict):
        for key in sorted(node):
            path = f"{prefix}.{key}" if prefix else str(key)
            out.append(path)
            out.extend(toml_key_paths(node[key], path))
    return out


def parse_toml(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        return tomllib.loads(read_text(path))
    except tomllib.TOMLDecodeError:
        return None


# --------------------------------------------------------------------------- #
# main build
# --------------------------------------------------------------------------- #
FRAMEWORK_FILE_SET: set[str] = set()


def main(argv: list[str] | None = None) -> int:
    global FRAMEWORK_FILE_SET
    global SRC, WORK, OTTO, ASTRID_DEV, MKT_MAIN, MKT_ADOPT, RELAY, SECOND_RM
    global OTTO_REPO, OTTO_REF, NOW, CUT_30D, CUT_90D, CONSUMERS, CONSUMER_PINS

    parser = argparse.ArgumentParser(
        description="Phase 0: deterministically enrich the Otto baseline inventory."
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)

    SRC = settings.src_dir
    WORK = settings.work_dir
    OTTO = SRC / "otto"
    ASTRID_DEV = SRC / "astrid-dev"
    MKT_MAIN = SRC / "astrid-marketing-main"
    MKT_ADOPT = SRC / "astrid-marketing-v05"
    OTTO_REPO = Path(settings.target["repo"]).expanduser() if settings.target.get("repo") else OTTO
    OTTO_REF = settings.target.get("ref") or "origin/main"
    NOW = settings.as_of
    CUT_30D = NOW - timedelta(days=30)
    CUT_90D = NOW - timedelta(days=90)

    CONSUMERS = default_consumers()
    CONSUMER_PINS = dict(DEFAULT_CONSUMER_PINS)
    for name in CONSUMER_ORDER:
        entry = settings.consumer(name)
        if not entry:
            continue
        if entry.get("repo"):
            CONSUMERS[name]["root"] = Path(entry["repo"]).expanduser()
        if entry.get("subdir"):
            CONSUMERS[name]["scope"] = entry["subdir"]
        if entry.get("pin"):
            CONSUMER_PINS[name] = entry["pin"]
    RELAY = CONSUMERS["personal_relay"]["root"]
    SECOND_RM = CONSUMERS["second_rm"]["root"]
    baseline = json.loads(read_text(WORK / "baseline.json"))
    gitidx = GitIndex(OTTO_REPO, OTTO_REF)

    all_known = set()
    for path in walk_files(OTTO, (PY_EXT,)):
        all_known.add(rel(path, OTTO))
    FRAMEWORK_FILE_SET = set(framework_py_files())

    history = gitidx.history()
    tag_map = gitidx.tag_map()
    tag_trees = {tag: gitidx.tree(sha) for tag, sha in tag_map.items()}

    def introduced_in(path: str) -> str:
        for tag in RELEASE_TAGS:
            if path in tag_trees[tag]:
                return tag
        entries = history.get(path)
        sha = entries[-1][0][:7] if entries else "unknown"
        return f"post-{LAST_RELEASE_TAG} ({sha})"

    def history_fields(path: str) -> dict:
        entries = history.get(path, [])
        if not entries:
            return {"first_commit": None, "last_commit": None,
                    "commits_30d": 0, "commits_90d": 0, "commit_count": 0}
        dates = [iso_to_dt(iso) for _, iso in entries]
        dates = [d for d in dates if d]
        c30 = sum(1 for d in dates if d >= CUT_30D)
        c90 = sum(1 for d in dates if d >= CUT_90D)
        return {
            "first_commit": min(dates).date().isoformat() if dates else None,
            "last_commit": max(dates).date().isoformat() if dates else None,
            "first_commit_sha": entries[-1][0],
            "last_commit_sha": entries[0][0],
            "commits_30d": c30,
            "commits_90d": c90,
            "commit_count": len(entries),
        }

    # ---------------- framework file analysis ------------------------------
    analyses: dict[str, FileAnalysis] = {}
    for path in sorted(FRAMEWORK_FILE_SET):
        analyses[path] = analyse_framework_file(path, read_text(OTTO / path))

    # ---------------- pin presence ----------------------------------------
    pin_trees = {c: gitidx.tree(CONSUMER_PINS[c]) for c in CONSUMER_ORDER}

    # ---------------- consumer scans --------------------------------------
    cli_commands = baseline["cli_commands"]["commands"]
    commands = {c["command"].split()[0] for c in cli_commands}
    subcommands = {c["name"] for c in cli_commands if c["level"] >= 2}
    cmd_to_files = {c["command"]: sorted(c.get("delegates_to") or [])
                    for c in cli_commands}

    consumer_data: dict[str, dict] = {}
    for name in CONSUMER_ORDER:
        cfg = CONSUMERS[name]
        root: Path = cfg["root"]
        py_files = consumer_py_files(root, cfg["scope"])
        imports = scan_consumer_imports(py_files, root, all_known)
        cli = scan_consumer_cli(root, commands, subcommands)
        toml_path = root / cfg["toml"] if cfg["toml"] else None
        toml = parse_toml(toml_path) if toml_path else None
        consumer_data[name] = {
            "root": str(root),
            "scope": cfg["scope"],
            "python_file_count": len(py_files),
            "python_files": [rel(p, root) for p in py_files],
            "imports": imports,
            "cli_invocations": cli,
            "toml": toml,
            "toml_path": str(toml_path) if toml_path else None,
        }

    # flattened otto.toml leaves per consumer, for precise config-key attribution
    consumer_flat = {
        c: flatten_toml(consumer_data[c]["toml"]) if consumer_data[c]["toml"] else []
        for c in CONSUMER_ORDER}

    # module dotted -> repo-relative file for consumers
    def module_to_file(dotted_mod: str) -> str | None:
        return resolve_dotted(dotted_mod.split("."), all_known)

    # symbol-level external usage: file -> symbol -> {"<consumer>:<path>", ...}
    ext_use: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    file_consumers: dict[str, set[str]] = defaultdict(set)

    def note(mod: str, name: str, info: dict, consumer: str) -> None:
        target = module_to_file(mod)
        if not target:
            return
        file_consumers[target].add(consumer)
        for cf in info["files"]:
            ext_use[target][name].add(f"{consumer}:{cf}")

    for name in CONSUMER_ORDER:
        for mod, info in consumer_data[name]["imports"].items():
            if mod == "otto":
                # `from otto import lanes` is a submodule import, not a bare name
                for sym in info["symbols"] + info["private_symbols"]:
                    sub = module_to_file(f"otto.{sym}")
                    if sub:
                        file_consumers[sub].add(name)
                        for cf in info["files"]:
                            ext_use[sub]["*"].add(f"{name}:{cf}")
                continue
            if info["module_import"] or "*" in info["symbols"]:
                note(mod, "*", info, name)
            for sym in info["symbols"]:
                if sym != "*":
                    note(mod, sym, info, name)
            for sym in info["private_symbols"]:
                note(mod, sym, info, name)

    def ext_markers(file: str, symbol: str, consumer: str | None = None) -> list[str]:
        out = []
        for marker in ext_use.get(file, {}).get(symbol, ()):
            c, p = marker.split(":", 1)
            if consumer is None or c == consumer:
                out.append(p)
        return sorted(out)

    # ---------------- code units ------------------------------------------
    def repo_role(p: str) -> str:
        if p.startswith(WORKSPACE_PREFIX):
            return "first-party-workspace"
        return "framework"

    def is_excluded_from_loc(p: str) -> bool:
        if p.startswith("dev/projects/") and "/evidence/" in p and p.endswith(".json"):
            return True
        return ".generated" in p.split("/")

    def file_docstring(f: str) -> str | None:
        if f in FRAMEWORK_FILE_SET:
            return analyses[f].docstring
        if Path(f).suffix != PY_EXT or not (OTTO / f).is_file():
            return None
        try:
            tree = ast.parse(read_text(OTTO / f))
        except SyntaxError:
            return None
        return first_paragraph(ast.get_docstring(tree))

    units_out = []
    for u in baseline["code_units"]:
        unit = dict(u)
        files = list(u.get("files") or [])
        files_detail = {}
        loc_kept = 0
        excluded: list[str] = []
        for f in files:
            if is_excluded_from_loc(f):
                excluded.append(f)
                continue
            floc = line_count(read_text(OTTO / f)) if (OTTO / f).is_file() else 0
            loc_kept += floc
            if len(files) > 1:
                hist = history_fields(f)
                py = f in FRAMEWORK_FILE_SET
                tree = None
                text = ""
                if py:
                    fa = analyses.get(f)
                    text = fa.text if fa else ""
                    tree = fa.tree if fa else None
                files_detail[f] = {
                    "loc": floc,
                    "introduced_in": introduced_in(f),
                    **hist,
                    "origin_codes": analyses[f].codes if py else origin_codes(tree, text),
                    "io_signals": analyses[f].signals if py else io_signals(tree, f, text),
                    "docstring": (analyses[f].docstring if py
                                  else first_paragraph(ast.get_docstring(tree)) if tree else None),
                }
        unit["repo_role"] = repo_role(unit["path"])
        unit["loc_attributed"] = loc_kept
        unit["files_excluded_from_loc"] = excluded
        unit["excluded_loc"] = sum(
            line_count(read_text(OTTO / f)) for f in excluded if (OTTO / f).is_file())

        # per-file derived scalars
        dates: list[str] = []
        lasts: list[str] = []
        c30 = c90 = 0
        codes: set[str] = set()
        sigs: set[str] = set()
        facts: list[dict] = []
        for f in files:
            if is_excluded_from_loc(f):
                continue
            hist = history_fields(f)
            if hist["first_commit"]:
                dates.append(hist["first_commit"])
            if hist["last_commit"]:
                lasts.append(hist["last_commit"])
            c30 += hist["commits_30d"]
            c90 += hist["commits_90d"]
            if f in FRAMEWORK_FILE_SET:
                fa = analyses[f]
                codes.update(fa.codes)
                sigs.update(fa.signals)
                facts.extend(boundary_facts(f, fa.text))
            elif (OTTO / f).is_file():
                text = read_text(OTTO / f)
                sigs.update(io_signals(None, f, text))
                facts.extend(boundary_facts(f, text))
        intro_all = sorted({introduced_in(f) for f in files
                            if not is_excluded_from_loc(f)}, key=intro_sort_key)
        unit["introduced_in"] = intro_all[0] if intro_all else None
        unit["introduced_in_set"] = intro_all if len(intro_all) > 1 else None
        unit["first_commit"] = min(dates) if dates else None
        unit["last_commit"] = max(lasts) if lasts else None
        unit["commits_30d"] = c30
        unit["commits_90d"] = c90
        unit["origin_codes"] = sorted(codes)
        unit["io_signals"] = sorted(sigs)
        for f in files:
            for sym, markers in ext_use.get(f, {}).items():
                if not sym.startswith("_"):
                    continue
                for marker in sorted(markers):
                    c, p = marker.split(":", 1)
                    facts.append({
                        "kind": "private-reach",
                        "evidence": f"{f}::<import>",
                        "note": f"{c} imports private symbol '{sym}' from {f} "
                                f"(site {p})"})
        facts.sort(key=lambda r: (r["kind"], r["evidence"], r["note"]))
        unit["boundary_fact_seeds"] = facts
        if files_detail:
            unit["files_detail"] = files_detail

        # availability at each consumer pin
        avail = {}
        for c in CONSUMER_ORDER:
            present = sum(1 for f in files if f in pin_trees[c])
            avail[c] = len(files) > 0 and present == len(files)
        unit["available_at_pin"] = avail
        unit["pin_file_coverage"] = {
            c: f"{sum(1 for f in files if f in pin_trees[c])}/{len(files)}"
            for c in CONSUMER_ORDER}

        # fan-in / fan-out
        imported_by = set()
        fan_out_modules: set[str] = set()
        for f in files:
            if f in FRAMEWORK_FILE_SET:
                for sym in analyses[f].symbols:
                    fan_out_modules.update(sym["internal_calls_modules"])
        for other, targets in baseline["import_graph"]["edges"].items():
            if other not in files and set(targets) & set(files):
                imported_by.add(other)
        for c in CONSUMER_ORDER:
            for f in files:
                if c in file_consumers.get(f, ()):
                    imported_by.add(f"consumer:{c}")
        unit["fan_in"] = len(imported_by)
        unit["fan_out"] = len(fan_out_modules - set(files))
        unit["fan_in_sources"] = sorted(imported_by)
        unit["fan_out_modules"] = sorted(fan_out_modules - set(files))

        unit_public_syms = sorted({s["name"] for f in files
                                   if f in FRAMEWORK_FILE_SET
                                   for s in analyses[f].symbols
                                   if not s["is_private"]})

        # consumer signals
        signals = {}
        for c in CONSUMER_ORDER:
            sites = 0
            calling: set[str] = set()
            pub: set[str] = set()
            priv: set[str] = set()
            for mod, info in consumer_data[c]["imports"].items():
                targets = set()
                t = module_to_file(mod)
                if t:
                    targets.add(t)
                if mod == "otto":
                    for sym in info["symbols"] + info["private_symbols"]:
                        st = module_to_file(f"otto.{sym}")
                        if st:
                            targets.add(st)
                if targets & set(files):
                    sites += len(info["files"])
                    calling.update(info["files"])
                    pub.update(s for s in info["symbols"] if s != "*")
                    priv.update(info["private_symbols"])
            star = False
            for f in files:
                if ext_markers(f, "*", c):
                    star = True
                for sym, markers in ext_use.get(f, {}).items():
                    if sym == "*":
                        continue
                    if not any(m.startswith(f"{c}:") for m in markers):
                        continue
                    (priv if sym.startswith("_") else pub).add(sym)
            if star:
                pub.update(unit_public_syms)
            cli_hits: set[str] = set()
            for cmd_key, cfiles in consumer_data[c]["cli_invocations"].items():
                cmd = " ".join(cmd_key.split()[1:])
                if set(cmd_to_files.get(cmd, [])) & set(files):
                    cli_hits.update(cfiles)
            config_keys = set()
            for f in files:
                variants = {f, f[:-3].replace("/", ".")}
                stem = Path(f).stem
                for key_path, value in consumer_flat[c]:
                    if key_path.split(".")[-1] == stem:
                        config_keys.add(key_path)
                    elif isinstance(value, str) and any(v in value for v in variants):
                        config_keys.add(key_path)
            config_keys = sorted(config_keys)
            modes = []
            if sites:
                modes.append("import")
            if config_keys:
                modes.append("config")
            signals[c] = {
                "available_at_pin": avail[c],
                "modes": modes,
                "import_sites": sites,
                "calling_files": sorted(calling),
                "public_symbols_used": sorted(pub),
                "private_symbols_used": sorted(priv),
                "cli_hits": len(cli_hits),
                "config_keys_set": config_keys,
            }
        unit["consumer_signals"] = signals

        # public API used externally (all six consumers)
        used: set[str] = set()
        for f in files:
            for sym in unit_public_syms:
                if ext_markers(f, sym):
                    used.add(sym)
            if ext_markers(f, "*"):
                used.update(unit_public_syms)
        ratio = (len(used) / len(unit_public_syms)) if unit_public_syms else 0.0
        unit["public_api_used_externally"] = {
            "used_public_symbols": sorted(used),
            "used_count": len(used),
            "public_api_count": len(unit_public_syms),
            "ratio": round(ratio, 4),
        }
        unit["consumers"] = sorted(file_consumers.get(u["path"], set()))

        # docstring
        unit["docstring"] = file_docstring(files[0]) if len(files) == 1 else None
        units_out.append(unit)

    units_out.sort(key=lambda r: r["path"])

    # ---------------- symbols side table ----------------------------------
    symbols_out = []
    preamble_by_file = {}
    for path in sorted(FRAMEWORK_FILE_SET):
        fa = analyses[path]
        preamble_by_file[path] = fa.preamble_loc
        for sym in fa.symbols:
            ext = {}
            for c in CONSUMER_ORDER:
                files_hit = sorted(set(ext_markers(path, sym["name"], c))
                                   | set(ext_markers(path, "*", c)))
                if files_hit:
                    ext[c] = files_hit
            symbols_out.append({**sym, "imported_by_consumers": ext})
    symbols_out.sort(key=lambda s: (s["path"], s["start"]))

    # ---------------- concepts --------------------------------------------
    concepts = []
    for path in sorted(FRAMEWORK_FILE_SET):
        fa = analyses[path]
        for con in fa.concepts:
            consumers_for = sorted(file_consumers.get(path, set()))
            concepts.append({**con,
                             "consumer_importers": consumers_for,
                             "consumer_importers_count": len(consumers_for)})
    concepts.sort(key=lambda c: (c["path"], c["line"]))

    # ---------------- consumer extensions ---------------------------------
    ext_rows = []
    HOOK_KEYS = {
        "adapters": ("module", "records", "tables", "grandfather"),
        "checks": ("register",),
        "views": ("register",),
        "transitions": ("register", "directory", "rules"),
    }
    for c in CONSUMER_ORDER:
        toml = consumer_data[c]["toml"]
        if not toml:
            continue
        root = CONSUMERS[c]["root"]
        for hook, keys in HOOK_KEYS.items():
            block = toml.get(hook)
            if not isinstance(block, dict):
                continue
            module = block.get("module")
            plugin_path = module if isinstance(module, str) else None
            plugin_loc = 0
            if plugin_path and (root / plugin_path).is_file():
                plugin_loc = line_count(read_text(root / plugin_path))
            for key in keys:
                if key not in block:
                    continue
                value = block[key]
                target = value if isinstance(value, str) else json.dumps(
                    value, sort_keys=True)
                ext_rows.append({
                    "consumer": c,
                    "hook": hook,
                    "key": key,
                    "target": target,
                    "plugin_path": plugin_path,
                    "plugin_loc": plugin_loc,
                })
    ext_rows.sort(key=lambda r: (r["consumer"], r["hook"], str(r["target"])))

    # ---------------- config keys -----------------------------------------
    config_keys = {}
    for c in CONSUMER_ORDER:
        toml = consumer_data[c]["toml"]
        if toml is None:
            config_keys[c] = None
            continue
        sections = {}
        for key in sorted(toml):
            node = toml[key]
            if isinstance(node, dict):
                sections[key] = toml_key_paths(node, key)
            else:
                sections[key] = None
        config_keys[c] = sections

    # ---------------- consumer parallels ----------------------------------
    PARALLEL_SCOPES = [
        ("astrid_dev", ASTRID_DEV, ["scripts/"]),
        ("mkt_main", MKT_MAIN, ["scripts/"]),
        ("mkt_adopt", MKT_ADOPT, ["scripts/"]),
        ("personal_relay", RELAY, ["otto_tools/", "relay/"]),
        ("second_rm", SECOND_RM, ["scripts/"]),
        ("otto_dev", OTTO, ["dev/"]),
    ]
    otto_stems = {Path(p).stem: p for p in sorted(all_known)}
    parallels = []
    for consumer, root, scopes in PARALLEL_SCOPES:
        for path in walk_files(root, (PY_EXT,)):
            r = rel(path, root)
            if not any(r.startswith(s) for s in scopes):
                continue
            text = read_text(path)
            loc = line_count(text)
            if loc < 150:
                continue
            try:
                tree = ast.parse(text)
            except SyntaxError:
                tree = None
            mods, syms = set(), set()
            if tree is not None:
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            if alias.name == "otto" or alias.name.startswith("otto."):
                                mods.add(alias.name)
                    elif isinstance(node, ast.ImportFrom):
                        if node.module and (node.module == "otto"
                                            or node.module.startswith("otto.")):
                            mods.add(node.module)
                            for alias in node.names:
                                syms.add(alias.name)
            stem = Path(r).stem
            parallels.append({
                "consumer": consumer,
                "path": r,
                "loc": loc,
                "doc_first_line": first_paragraph(ast.get_docstring(tree)) if tree else None,
                "otto_modules_imported": sorted(mods),
                "otto_symbols_used": sorted(syms),
                "basename_matches_otto_modules": stem in otto_stems,
                "otto_module_of_same_basename": otto_stems.get(stem),
            })
    parallels.sort(key=lambda r: (-r["loc"], r["consumer"], r["path"]))

    # ---------------- overlaps --------------------------------------------
    overlaps = []
    stems: dict[str, list[str]] = defaultdict(list)
    for path in sorted(FRAMEWORK_FILE_SET):
        stems[Path(path).stem].append(path)
    for stem, paths in sorted(stems.items()):
        if len(paths) > 1:
            overlaps.append({
                "kind": "basename-collision",
                "key": stem,
                "paths": paths,
                "note": f"{len(paths)} framework modules share the stem '{stem}'",
            })
    # plural/singular pairs among framework modules
    for stem in sorted(stems):
        for other in (stem + "s", stem.rstrip("s")):
            if other in stems and other != stem and stems[other] != stems[stem]:
                pair = sorted({*stems[stem], *stems[other]})
                overlaps.append({
                    "kind": "singular-plural-module",
                    "key": f"{stem} / {other}",
                    "paths": pair,
                    "note": "singular/plural module names in the same package",
                })
    # duplicate class/dataclass names across modules
    name_modules: dict[str, list[dict]] = defaultdict(list)
    for path in sorted(FRAMEWORK_FILE_SET):
        for con in analyses[path].concepts:
            name_modules[con["name"]].append({"path": path, "line": con["line"],
                                              "kind": con["kind"]})
    for name, rows in sorted(name_modules.items()):
        paths = sorted({r["path"] for r in rows})
        if len(paths) > 1:
            overlaps.append({
                "kind": "duplicate-type-name",
                "key": name,
                "paths": paths,
                "note": f"type '{name}' declared in {len(paths)} modules",
            })
    # CLI top-level command overlap
    top = sorted({c["command"] for c in cli_commands if c["level"] == 1})
    for cmd in top:
        for other in (cmd + "s", cmd.rstrip("s")):
            if other in top and other != cmd:
                overlaps.append({
                    "kind": "cli-command-overlap",
                    "key": f"{cmd} / {other}",
                    "paths": [],
                    "note": f"top-level CLI commands '{cmd}' and '{other}' overlap",
                })
    # shared I/O format parsers
    sig_map: dict[str, list[str]] = defaultdict(list)
    for path in sorted(FRAMEWORK_FILE_SET):
        for sig in analyses[path].signals:
            if sig in ("pure-memory",):
                continue
            sig_map[sig].append(path)
    for sig, paths in sorted(sig_map.items()):
        if len(paths) >= 3:
            overlaps.append({
                "kind": "shared-io-parser",
                "key": sig,
                "paths": paths,
                "note": f"{len(paths)} framework modules share the '{sig}' I/O capability",
            })
    # dedupe overlaps deterministically (both directions of a pair collapse)
    seen = set()
    deduped = []
    for row in sorted(overlaps, key=lambda r: (r["kind"], r["key"], r["note"])):
        marker = (row["kind"],
                  tuple(sorted(row["paths"])) if row["paths"]
                  else tuple(sorted(row["key"].split(" / "))))
        if marker in seen:
            continue
        seen.add(marker)
        deduped.append(row)
    overlaps = deduped

    # ---------------- LOC totals ------------------------------------------
    otto_files = sorted(rel(p, OTTO) for p in walk_files(OTTO))
    fw_loc = ws_loc = ex_loc = 0
    for f in otto_files:
        if is_excluded_from_loc(f):
            ex_loc += line_count(read_text(OTTO / f))
            continue
        n = line_count(read_text(OTTO / f))
        if repo_role(f) == "first-party-workspace":
            ws_loc += n
        else:
            fw_loc += n

    # ---------------- pin header ------------------------------------------
    astrid_sha, astrid_date, astrid_subj = gitidx.head_commit("HEAD")
    def pin_entry(source_sha, date, otto_pin, tag, extra=None):
        row = {"source_sha": source_sha, "date": date,
               "otto_pin": otto_pin, "otto_pin_tag": tag}
        if extra:
            row.update(extra)
        return row

    pin_header = {
        "otto": pin_entry(baseline["meta"]["repos"]["otto"]["commit"],
                          baseline["meta"]["repos"]["otto"]["date"], None, None,
                          {"role": "framework source of truth"}),
        "astrid_dev": pin_entry(baseline["meta"]["repos"]["astrid-dev"]["commit"],
                                baseline["meta"]["repos"]["astrid-dev"]["date"],
                                CONSUMER_PINS["astrid_dev"], None),
        "mkt_main": pin_entry(
            baseline["meta"]["repos"]["astrid-marketing"]["origin/main"]["commit"],
            baseline["meta"]["repos"]["astrid-marketing"]["origin/main"]["date"],
            CONSUMER_PINS["mkt_main"], "v0.3.0"),
        "mkt_adopt": pin_entry(
            baseline["meta"]["repos"]["astrid-marketing-v05"]
            ["refs/remotes/origin/adoption/v0.5.0"]["commit"],
            baseline["meta"]["repos"]["astrid-marketing-v05"]
            ["refs/remotes/origin/adoption/v0.5.0"]["date"],
            CONSUMER_PINS["mkt_adopt"], "v0.5.0"),
        "otto_dev": pin_entry(baseline["meta"]["repos"]["otto"]["commit"],
                              baseline["meta"]["repos"]["otto"]["date"],
                              CONSUMER_PINS["otto_dev"], "v0.5.0",
                              {"role": "otto/dev workspace inside the otto repo"}),
        "personal_relay": pin_entry(
            None, None, CONSUMER_PINS["personal_relay"], None,
            {"role": "consumer pinned to otto main",
             "source_note": "no git repository at ~/Documents/personal-relay; "
                            "the declared dev pin is otto main"}),
        "second_rm": pin_entry(
            git(SECOND_RM, "rev-parse", "HEAD").strip(),
            git(SECOND_RM, "log", "-1", "--format=%cI").strip(),
            CONSUMER_PINS["second_rm"], "v0.5.0"),
    }

    # ---------------- assemble phase0 -------------------------------------
    pin_stats = {}
    for c in CONSUMER_ORDER:
        avail = sum(1 for u in units_out if u["available_at_pin"][c])
        pin_stats[c] = {"units_available": avail, "units_total": len(units_out),
                        "otto_pin": CONSUMER_PINS[c]}

    phase0 = {
        "generated_by": "run_phase0.py",
        "generated_for": "Otto ground-truth inventory, Phase 0",
        "as_of": NOW.date().isoformat(),
        "pin_header": pin_header,
        "release_tags": tag_map,
        "loc_totals": {
            "framework_loc": fw_loc,
            "first_party_workspace_loc": ws_loc,
            "excluded_loc": ex_loc,
            "excluded_rules": ["dev/projects/**/evidence/*.json", "**/.generated/**"],
            "framework_py_files": len(FRAMEWORK_FILE_SET),
        },
        "pin_availability_stats": pin_stats,
        "code_units": units_out,
        "symbols": symbols_out,
        "file_preamble_loc": preamble_by_file,
        "concepts_candidates": concepts,
        "consumer_extensions": ext_rows,
        "consumer_parallels_candidates": parallels,
        "overlap_candidates": overlaps,
        "config_keys_by_consumer": config_keys,
        "consumer_summary": {
            c: {
                "root": consumer_data[c]["root"],
                "scope": consumer_data[c]["scope"],
                "python_file_count": consumer_data[c]["python_file_count"],
                "otto_modules_imported": sorted(consumer_data[c]["imports"]),
                "cli_invocation_keys": sorted(consumer_data[c]["cli_invocations"]),
                "has_otto_toml": consumer_data[c]["toml"] is not None,
            }
            for c in CONSUMER_ORDER
        },
    }

    (WORK / "phase0.json").write_text(json.dumps(phase0, indent=1, sort_keys=False),
                                      encoding="utf-8")

    # ---------------- registry_input.json ---------------------------------
    contract_md = OTTO / "docs" / "contract.md"
    contract_headings = []
    if contract_md.is_file():
        for idx, line in enumerate(read_text(contract_md).splitlines(), start=1):
            m = re.match(r"^(#{1,3})\s+(.*)$", line)
            if m:
                contract_headings.append({"level": len(m.group(1)),
                                          "text": m.group(2).strip(),
                                          "line": idx})

    def clip(text: str | None, n: int) -> str | None:
        if text is None:
            return None
        return text if len(text) <= n else text[: n - 1] + "…"

    def clip_paths(paths: list[str], n: int) -> list[str]:
        if len(paths) <= n:
            return paths
        return paths[:n] + [f"…+{len(paths) - n} more"]

    fw_units = []
    for u in units_out:
        if u["repo_role"] != "framework":
            continue
        key_symbols = []
        for f in (u.get("files") or []):
            if f not in FRAMEWORK_FILE_SET:
                continue
            for s in analyses[f].symbols:
                if not s["is_private"]:
                    key_symbols.append([s["name"], s["kind"], s["loc"]])
        key_symbols.sort(key=lambda r: (-r[2], r[0]))
        if key_symbols:
            fw_units.append({
                "path": u["path"],
                "area": u["area"],
                "loc": u["loc_attributed"],
                "docstring": clip(u.get("docstring"), 160),
                "origin_codes": u["origin_codes"],
                "io_signals": u["io_signals"],
                "introduced_in": u["introduced_in"],
                "fan_in": u["fan_in"],
                "fan_out": u["fan_out"],
                "key_symbols": key_symbols[:3],
            })
        else:
            # non-code framework artifacts: keep the row, drop the empty payload
            fw_units.append({"path": u["path"], "area": u["area"],
                             "loc": u["loc_attributed"], "artifact_kind":
                             u["artifact_kind"]})

    def clip_list(values, n):
        values = list(values or [])
        return values if len(values) <= n else values[:n] + ["…"]

    otto_toml_sections = {}
    for c in CONSUMER_ORDER:
        toml = consumer_data[c]["toml"]
        sections = config_keys.get(c) or {}
        otto_toml_sections[c] = {
            "top_level_keys": sorted(toml) if toml else [],
            "sections": {k: clip_list(v, 12) for k, v in sections.items()},
        }

    config_py = OTTO / "otto" / "config.py"
    config_contract = {"path": "otto/config.py", "docstring": None,
                       "top_level_symbols": []}
    if config_py.is_file():
        fa = analyses["otto/config.py"]
        config_contract["docstring"] = fa.docstring
        config_contract["top_level_symbols"] = [
            {"name": s["name"], "kind": s["kind"], "loc": s["loc"],
             "doc_first_line": clip(s["doc_first_line"], 90)}
            for s in fa.symbols]

    registry = {
        "generated_by": "run_phase0.py",
        "as_of": NOW.date().isoformat(),
        "pin_header": pin_header,
        "loc_totals": phase0["loc_totals"],
        "cli_commands": [
            {"command": c["command"], "level": c["level"],
             "help": clip(c.get("help"), 100)}
            for c in cli_commands
        ],
        "cli_top_level": sorted(commands),
        "framework_code_units": fw_units,
        "contract_md_headings": contract_headings,
        "otto_toml_sections": otto_toml_sections,
        "otto_config_py": config_contract,
        "concepts_candidates": [
            {"name": con["name"], "path": con["path"], "line": con["line"],
             "kind": con["kind"],
             "consumer_importers_count": con["consumer_importers_count"]}
            for con in concepts
            if con["kind"] in CONCEPT_KINDS
            or con["consumer_importers_count"] > 0],
        "overlap_candidates": [
            {**o, "paths": clip_paths(o["paths"], 5)} for o in overlaps],
        "consumer_parallels_candidates": [
            {"consumer": p["consumer"], "path": p["path"], "loc": p["loc"],
             "otto_modules_imported": clip_list(p["otto_modules_imported"], 6),
             "basename_matches_otto_modules": p["basename_matches_otto_modules"]}
            for p in parallels],
    }
    (WORK / "registry_input.json").write_text(
        json.dumps(registry, separators=(",", ":")), encoding="utf-8")

    # ---------------- self check ------------------------------------------
    problems = []
    checked = 0
    for path in sorted(FRAMEWORK_FILE_SET):
        fa = analyses[path]
        total = fa.preamble_loc + sum(s["loc"] for s in fa.symbols)
        checked += 1
        if total != fa.loc:
            problems.append(f"LOC invariant {path}: {total} != {fa.loc}")
        if fa.preamble_loc < 0:
            problems.append(f"negative preamble {path}")
        spans = sorted((s["start"], s["end"]) for s in fa.symbols)
        for (s1, e1), (s2, e2) in zip(spans, spans[1:]):
            if s2 <= e1:
                problems.append(f"overlap {path}: {s1}-{e1} vs {s2}-{e2}")

    report = {
        "framework_py_files_checked": checked,
        "invariant_failures": problems,
        "invariant_ok": not problems,
        "framework_loc": fw_loc,
        "first_party_workspace_loc": ws_loc,
        "excluded_loc": ex_loc,
        "symbol_count": len(symbols_out),
        "code_unit_count": len(units_out),
        "concepts_count": len(concepts),
        "overlap_count": len(overlaps),
        "consumer_parallels_count": len(parallels),
        "phase0_bytes": (WORK / "phase0.json").stat().st_size,
        "registry_input_bytes": (WORK / "registry_input.json").stat().st_size,
    }
    (WORK / "phase0_selfcheck.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
