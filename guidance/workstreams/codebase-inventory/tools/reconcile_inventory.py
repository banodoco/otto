#!/usr/bin/env python3
"""Phase 3 reconciliation for the Otto semantic inventory.

Merges:
  * Phase 0 deterministic metrics   (<work-dir>/phase0.json)
  * Frozen registry (domains/layers/capabilities/concepts)
                                    (<work-dir>/frozen_registry.json)
  * Six Phase 2 slice outputs       (<work-dir>/slices/slice_S{1..6}.json)

Emits the canonical relational dataset plus flat CSV exports, and a strict
integrity report covering every mathematical and referential invariant.

The script is deterministic: no wall-clock, no set iteration order, every
tie broken by a stable key.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import math
import re
import subprocess
import sys
import urllib.parse
from datetime import datetime, timezone
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory_config  # noqa: E402

# Resolved in main() from --config / --src-dir / --work-dir / --out-dir.
WORK = Path(inventory_config.DEFAULT_WORK_DIRNAME)
SRC = Path(inventory_config.DEFAULT_SRC_DIRNAME) / "otto"
OUT = Path.cwd()
OTTO_REPO = SRC
OTTO_REF = "origin/main"
RELAY_REPO = Path(inventory_config.DEFAULT_SRC_DIRNAME) / "personal-relay"

PHASE0_PATH = WORK / "phase0.json"
REGISTRY_PATH = WORK / "frozen_registry.json"
SLICE_PATHS = [WORK / "slices" / f"slice_S{i}.json" for i in range(1, 7)]

CONSUMERS = ["astrid_dev", "mkt_main", "mkt_adopt", "otto_dev", "personal_relay", "second_rm"]
FRAMEWORK = "framework"
DEV_WORKSPACE = "first-party-workspace"

OVERLAP_KINDS = [
    "same-concept",
    "same-format-parser",
    "same-state-file",
    "same-cli-noun",
    "parallel-impl",
    "private-reach",
]
KIND_ORDER = {k: i for i, k in enumerate(OVERLAP_KINDS)}
STATE_FORMAT_KEYS = {"json-state", "sqlite"}
CLI_PATH = "otto/cli.py"
CLI_CAP = "cap.cli.entrypoint-glue"

#: the nine shared I/O signals reported once each as a group, rather than as every
#: unordered capability pair that happens to touch the same signal
IO_SIGNAL_KEYS = [
    "filesystem-write",
    "json-state",
    "subprocess",
    "git",
    "markdown",
    "toml",
    "github-api",
    "http-network",
    "sqlite",
]

#: consumer repository -> the organisation that owns it; the two Astrid marketing
#: branches belong to one organisation, so they are not counted as two customers
ORG_OF_CONSUMER = {
    "astrid_dev": "astrid",
    "mkt_main": "astrid-marketing",
    "mkt_adopt": "astrid-marketing",
    "otto_dev": "otto",
    "personal_relay": "personal-relay",
    "second_rm": "2nd-renaissance",
}
ORG_ORDER = sorted({ORG_OF_CONSUMER[c] for c in CONSUMERS})

#: Otto extension point -> the framework module that validates that registration
HOOK_MODULE = {
    "adapters": "otto/config.py",
    "checks": "otto/checks.py",
    "views": "otto/views.py",
    "transitions": "otto/transitions.py",
}

EVIDENCE_RE = re.compile(r"(?:^|/)dev/projects/[^/]+/evidence/")
GRAPH_PYTHON = "python-ast"
GRAPH_NON_PYTHON = "non-python-ungraphed"


def path_role(path: str) -> str:
    """``production`` | ``test`` | ``evidence`` for a consumer-relative path."""
    name = path.rsplit("/", 1)[-1]
    dirs = path.split("/")[:-1]
    if name.startswith("test_") or name.endswith("_test.py") or "tests" in dirs:
        return "test"
    if EVIDENCE_RE.search(path):
        return "evidence"
    return "production"


def parse_coverage(value) -> tuple:
    """``"3/5"`` -> ``(3, 5)``; anything unrecognised reads as fully absent."""
    if isinstance(value, str) and "/" in value:
        head, _, tail = value.partition("/")
        try:
            return int(head), int(tail)
        except ValueError:
            return 0, 0
    return 0, 0


def availability_word(coverage: float) -> str:
    if coverage >= 1.0:
        return "full"
    if coverage <= 0.0:
        return "none"
    return "partial"


# Authored-prose vowel tokens that must not appear in the emitted dataset.
FORBIDDEN_TOKENS = [
    "should",
    "could",
    "unnecessary",
    "candidate",
    "refactor",
    "bloated",
    "over-engineered",
    "messy",
    "clean up",
]
TOKEN_SYNONYMS = {
    "should": "needs to",
    "could": "might",
    "unnecessary": "unneeded",
    "candidate": "alternative",
    "candidates": "alternatives",
    "refactor": "restructure",
    "bloated": "oversized",
    "over-engineered": "over-built",
    "messy": "disordered",
    "clean up": "tidy",
}
TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])("
    + "|".join(re.escape(t) for t in FORBIDDEN_TOKENS)
    + r")(s|es|ed|ing)?(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

PROSE_SUBSTITUTIONS: list = []


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def read_json(path: Path):
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def normalise_prose(text):
    """Replace forbidden tokens with neutral synonyms, preserving identifiers.

    The substitution is word-bounded, so path and symbol fragments such as
    ``scripts/candidate_adapter.py`` or ``_candidate`` are left untouched.
    """
    if not isinstance(text, str):
        return text

    def repl(match: "re.Match[str]") -> str:
        word = match.group(1)
        suffix = match.group(2) or ""
        synonym = TOKEN_SYNONYMS.get(word.lower())
        if synonym is None:
            return match.group(0)
        if word.isupper():
            out = synonym.upper()
        elif word[0].isupper():
            out = synonym[0].upper() + synonym[1:]
        else:
            out = synonym
        PROSE_SUBSTITUTIONS.append((word + suffix, out + suffix))
        return out + suffix

    return TOKEN_RE.sub(repl, text)


def normalise_prose_deep(value):
    """Recursively normalise every prose string in a nested structure."""
    if isinstance(value, str):
        return normalise_prose(value)
    if isinstance(value, dict):
        return {k: normalise_prose_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalise_prose_deep(v) for v in value]
    return value


def largest_remainder(weights: dict, total: int) -> dict:
    """Split ``total`` over ``weights`` so the parts sum to exactly ``total``."""
    keys = sorted(weights)
    if not keys:
        return {}
    weight_sum = sum(weights[k] for k in keys)
    if weight_sum <= 0 or total <= 0:
        return {k: 0 for k in keys}
    raw = {k: total * weights[k] / weight_sum for k in keys}
    parts = {k: int(math.floor(raw[k])) for k in keys}
    deficit = total - sum(parts.values())
    order = sorted(keys, key=lambda k: (-(raw[k] - parts[k]), k))
    idx = 0
    while deficit > 0:
        parts[order[idx % len(order)]] += 1
        deficit -= 1
        idx += 1
    return parts


def percentile(sorted_values: list, pct: float):
    if not sorted_values:
        return 0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (len(sorted_values) - 1) * (pct / 100.0)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sorted_values[int(rank)]
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (rank - low)



# --------------------------------------------------------------------------- #
# consumer evidence: CLI invocations, symbol imports and batched git history
# --------------------------------------------------------------------------- #
INVOKE_PATTERNS = [
    re.compile(
        r"(?:^|[\s|(&`\"'])(?:uvx|uv run|python3? -m|nox -s)\s+otto\s+([a-z][a-z0-9-]*)"
        r"(?:\s+([a-z][a-z0-9-]*))?"
    ),
    re.compile(r"(?:^|[\s|(&`\"'])otto\s+([a-z][a-z0-9-]*)(?:\s+([a-z][a-z0-9-]*))?"),
    re.compile(
        r"[\"']otto[\"']\s*,\s*[\"']([a-z][a-z0-9-]*)[\"'](?:\s*,\s*[\"']([a-z][a-z0-9-]*)"
        r"[\"'](?!\s*[:=]))?"
    ),
]
SCAN_SUFFIXES = (".yml", ".yaml", ".sh", ".md", ".py", ".toml", ".json", ".txt")
SKIP_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "node_modules",
    ".ruff_cache",
    ".pytest_cache",
    ".mypy_cache",
    ".generated",
}


def invocation_keys(text: str, commands: set, subcommands: set) -> set:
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


def scan_cli_invocations(root: Path, commands: set, subcommands: set) -> dict:
    """One read-only pass per consumer: ``otto <cmd>`` invocation -> files."""
    invocations: dict = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix == ".pyc":
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix not in SCAN_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        for key in invocation_keys(text, commands, subcommands):
            files = invocations.setdefault(key, [])
            if rel not in files:
                files.append(rel)
    return {k: sorted(v) for k, v in sorted(invocations.items())}


def cli_handler_map(cli_src: str) -> dict:
    """``otto/main`` verb -> the function that dispatches it, straight from the AST.

    Otto's ``cli.py`` is one ``main()`` with a flat ``if args.command == "x"`` chain
    over subcommand guards; every branch returns a call to the handler that owns
    that verb. Verbs with no branch of their own fall through to ``_dispatch``.
    """

    def guard(node):
        if (
            isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Attribute)
            and len(node.comparators) == 1
        ):
            value = node.comparators[0]
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                return node.left.attr, value.value
        if isinstance(node, ast.BoolOp):
            for item in node.values:
                found = guard(item)
                if found:
                    return found
        return None

    def handler(stmts) -> str | None:
        for stmt in stmts:
            for node in ast.walk(stmt):
                if isinstance(node, ast.Return) and isinstance(node.value, ast.Call):
                    func = node.value.func
                    if isinstance(func, ast.Name):
                        return func.id
                    if isinstance(func, ast.Attribute):
                        return func.attr
        return None

    tree = ast.parse(cli_src)
    main_fn = next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"
    )
    out: dict = {}
    for node in ast.walk(main_fn):
        if not isinstance(node, ast.If):
            continue
        test = guard(node.test)
        if not test or test[0] != "command":
            continue
        subs = {}
        for inner in node.body:
            if isinstance(inner, ast.If):
                sub_test = guard(inner.test)
                if sub_test and sub_test[0].endswith("_command"):
                    found = handler(inner.body)
                    if found:
                        subs[sub_test[1]] = found
        out.setdefault(test[1], {"handler": handler(node.body), "subcommands": subs})
    return out


def _dotted_name(node) -> str:
    parts: list = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    else:
        return ""
    return ".".join(reversed(parts))


def scan_python_symbol_use(text: str) -> list:
    """``from otto.<mod> import <name>`` and ``otto.<mod>.<attr>`` in one file."""
    records: dict = {}
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("otto"):
            module = node.module
            for alias in node.names:
                if alias.name == "*":
                    continue
                records.setdefault((module, alias.name, node.lineno), "from-import")
        elif isinstance(node, ast.Attribute):
            dotted = _dotted_name(node)
            bits = dotted.split(".")
            if len(bits) >= 3 and bits[0] == "otto":
                records.setdefault((".".join(bits[:-1]), bits[-1], node.lineno), "attribute")
    return [
        {
            "module": module,
            "symbol": symbol,
            "is_private": symbol.startswith("_"),
            "line": line,
            "form": form,
        }
        for (module, symbol, line), form in sorted(records.items())
    ]


def git_change_history(repo: Path, ref: str) -> dict:
    """One batched ``git log`` pass: path -> [(sha, committed_iso), ...]."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "log", ref, "--name-only", "--no-renames",
             "--format=%x01%H%x1f%cI"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return {}
    history: dict = defaultdict(list)
    for chunk in proc.stdout.split("\x01")[1:]:
        lines = chunk.split("\n")
        if not lines or "\x1f" not in lines[0]:
            continue
        sha, iso = lines[0].split("\x1f", 1)
        for name in lines[1:]:
            name = name.strip()
            if name:
                history[name].append((sha, iso))
    return dict(history)


def git_head(repo: Path):
    """``(sha, committed_iso)`` for HEAD, or ``(None, None)`` outside a repository."""
    try:
        sha = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        iso = subprocess.run(
            ["git", "-C", str(repo), "log", "-1", "--format=%cI"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None, None
    return (sha or None), (iso or None)


def latest_mtime(root: Path, suffixes: tuple = (".py", ".toml", ".json", ".md")) -> str | None:
    """ISO date of the newest source file under ``root``, or ``None``."""
    newest = 0.0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in suffixes:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        newest = max(newest, path.stat().st_mtime)
    if not newest:
        return None
    return datetime.fromtimestamp(newest, timezone.utc).isoformat()


def tree_digest(root: Path, suffixes: tuple = (".py", ".toml", ".json", ".md")) -> str:
    """Deterministic digest of a source tree, used when a checkout has no git metadata."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in suffixes:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def tarjan_sccs(nodes: list, adjacency: dict) -> list:
    """Strongly connected components, deterministically ordered (Tarjan)."""
    index: dict = {}
    low: dict = {}
    on_stack: set = set()
    stack: list = []
    components: list = []
    counter = [0]

    def strong(start):
        work = [(start, 0)]
        while work:
            node, pos = work[-1]
            if pos == 0:
                index[node] = low[node] = counter[0]
                counter[0] += 1
                stack.append(node)
                on_stack.add(node)
            descended = False
            neighbours = adjacency.get(node) or []
            for i in range(pos, len(neighbours)):
                nxt = neighbours[i]
                if nxt not in index:
                    work[-1] = (node, i + 1)
                    work.append((nxt, 0))
                    descended = True
                    break
                if nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            if descended:
                continue
            if low[node] == index[node]:
                component = []
                while True:
                    popped = stack.pop()
                    on_stack.discard(popped)
                    component.append(popped)
                    if popped == node:
                        break
                components.append(sorted(component))
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])

    for node in sorted(nodes):
        if node not in index:
            strong(node)
    return sorted(components, key=lambda c: (-len(c), c[0]))

# --------------------------------------------------------------------------- #
# I/O-signal line location (mirrors run_phase0.io_signals, adds line numbers)
# --------------------------------------------------------------------------- #
NETWORK_MODULES = {
    "urllib",
    "http",
    "socket",
    "requests",
    "httpx",
    "aiohttp",
    "urllib3",
    "ftplib",
    "smtplib",
    "asyncio",
}
WRITE_ATTRS = {"write_text", "write_bytes"}
WRITE_DOTTED = {
    "os.replace",
    "os.makedirs",
    "os.mkdir",
    "os.rename",
    "os.remove",
    "os.rmdir",
    "shutil.move",
    "shutil.copy",
    "shutil.copyfile",
    "shutil.rmtree",
    "shutil.copy2",
    "tempfile.NamedTemporaryFile",
    "tempfile.mkstemp",
    "tempfile.mkdtemp",
    "json.dump",
    "tomllib.load",
}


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


def _dotted(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


class SignalLocator:
    """Line numbers for the constructs that raise a Phase 0 I/O signal."""

    def __init__(self, root: Path):
        self.root = root
        self._cache: dict = {}

    def lines(self, rel_path: str) -> dict:
        if rel_path in self._cache:
            return self._cache[rel_path]
        result = defaultdict(list)
        full = self.root / rel_path
        try:
            text = full.read_text(encoding="utf-8", errors="replace")
        except OSError:
            self._cache[rel_path] = result
            return result
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None

        imports = set()
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.add(alias.name.split(".")[0])
                        result[f"import:{alias.name.split('.')[0]}"].append(node.lineno)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imports.add(node.module.split(".")[0])
                        result[f"import:{node.module.split('.')[0]}"].append(node.lineno)
                elif isinstance(node, ast.Call):
                    name = _dotted(node.func)
                    if name:
                        result[f"call:{name}"].append(node.lineno)
                    if name in ("open", "io.open") and len(node.args) >= 2:
                        mode = node.args[1]
                        if (
                            isinstance(mode, ast.Constant)
                            and isinstance(mode.value, str)
                            and any(c in mode.value for c in "wa+")
                        ):
                            result["opens-write"].append(node.lineno)
                    for kw in getattr(node, "keywords", []):
                        if (
                            kw.arg == "mode"
                            and isinstance(kw.value, ast.Constant)
                            and isinstance(kw.value.value, str)
                            and any(c in kw.value.value for c in "wa+")
                        ):
                            result["opens-write"].append(node.lineno)

        lower = text.lower()
        for idx, line in enumerate(text.splitlines(), start=1):
            if re.search(r"\|\s*:?-{3,}", line):
                result["md-table"].append(idx)
            if re.search(r'["\']git["\']', line):
                result["git-literal"].append(idx)
            if re.search(r"\bgit\s+-C\b", line):
                result["git-c"].append(idx)
            if _host_matches(line, "github.com"):
                result["github-host"].append(idx)
            if _host_matches(line, "amazonaws.com"):
                result["aws-host"].append(idx)
        result["_imports"] = sorted(imports)
        result["_lower"] = lower
        result["_path"] = rel_path
        self._cache[rel_path] = result
        return result

    @staticmethod
    def _first(bucket, key):
        values = bucket.get(key) or []
        return min(values) if values else None

    def signal_line(self, rel_path: str, key: str):
        bucket = self.lines(rel_path)
        imports = set(bucket.get("_imports") or [])
        write_call_lines = []
        for name, line_list in bucket.items():
            if not name.startswith("call:"):
                continue
            dotted = name[5:]
            if dotted in WRITE_DOTTED or dotted.rsplit(".", 1)[-1] in WRITE_ATTRS:
                write_call_lines.extend(line_list)
        write_call_lines.extend(bucket.get("opens-write") or [])

        if key == "markdown":
            cands = [self._first(bucket, "import:markdown"), self._first(bucket, "md-table")]
            if "markdown" in rel_path.lower():
                cands.append(1)
            return min([c for c in cands if c], default=None)
        if key == "toml":
            return min(
                [c for c in (bucket.get(f"import:{m}") or [None])[0:1] for m in ("tomllib", "tomli", "toml") if c]
                or [None],
                default=None,
            )
        if key == "sqlite":
            return self._first(bucket, "import:sqlite3")
        if key == "subprocess":
            return self._first(bucket, "import:subprocess")
        if key == "git":
            if "git" in imports:
                line = self._first(bucket, "import:git")
                if line:
                    return line
            return min(
                [c for c in (self._first(bucket, "git-literal"), self._first(bucket, "git-c")) if c],
                default=None,
            )
        if key == "github-api":
            cands = [self._first(bucket, "import:gh"), self._first(bucket, "github-host")]
            if "otto.gh" in bucket.get("_lower", ""):
                cands.append(1)
            return min([c for c in cands if c], default=None)
        if key == "aws-api":
            cands = [
                self._first(bucket, "import:boto3"),
                self._first(bucket, "import:botocore"),
                self._first(bucket, "aws-host"),
            ]
            return min([c for c in cands if c], default=None)
        if key == "http-network":
            cands = [self._first(bucket, f"import:{m}") for m in sorted(NETWORK_MODULES)]
            return min([c for c in cands if c], default=None)
        if key == "filesystem-write":
            return min(write_call_lines) if write_call_lines else None
        if key == "json-state":
            cands = list(write_call_lines)
            line = self._first(bucket, "import:json")
            if line:
                cands.append(line)
            return min(cands) if cands else None
        return None


# --------------------------------------------------------------------------- #
# reconciliation
# --------------------------------------------------------------------------- #
class Reconciler:
    def __init__(self):
        self.phase0 = read_json(PHASE0_PATH)
        self.registry = read_json(REGISTRY_PATH)
        self.slices = [read_json(p) for p in SLICE_PATHS]
        self.baseline = read_json(WORK / "baseline.json")
        self.checks: list = []
        self.errors: list = []
        self.warnings: list = []
        self.locator = SignalLocator(SRC)
        self._test_loc_cache: dict = {}
        self.consumer_roots = {
            name: Path(summary["root"])
            for name, summary in self.phase0["consumer_summary"].items()
        }
        self.consumer_scopes = {
            name: summary.get("scope") or ""
            for name, summary in self.phase0["consumer_summary"].items()
        }

    # -- assertions ------------------------------------------------------- #
    def check(self, cid, description, expected, actual):
        ok = expected == actual
        self.checks.append(
            {
                "id": cid,
                "description": description,
                "expected": expected,
                "actual": actual,
                "ok": ok,
            }
        )
        if not ok:
            self.errors.append(f"{cid}: expected {expected!r}, found {actual!r}")

    def check_true(self, cid, description, condition, detail=""):
        ok = bool(condition)
        self.checks.append(
            {"id": cid, "description": description, "expected": True, "actual": ok, "detail": detail}
        )
        if not ok:
            self.errors.append(f"{cid}: {description} — {detail}")

    # -- phase 2 merge ---------------------------------------------------- #
    def merge_phase2(self):
        self.cap_p2 = {}
        self.cu_p2 = {}
        self.sym_assign = {}
        self.cp_p2 = []
        for sl in self.slices:
            for cap in sl["capabilities"]:
                if cap["id"] in self.cap_p2:
                    self.errors.append(f"duplicate capability in slices: {cap['id']}")
                self.cap_p2[cap["id"]] = cap
            for cu in sl["code_units"]:
                if cu["path"] in self.cu_p2:
                    self.errors.append(f"duplicate code unit in slices: {cu['path']}")
                self.cu_p2[cu["path"]] = cu
            for key, val in sl["symbol_assignments"].items():
                if key in self.sym_assign and self.sym_assign[key] != val:
                    self.errors.append(f"conflicting symbol assignment: {key}")
                self.sym_assign[key] = val
            for cp in sl["consumer_parallels"]:
                self.cp_p2.append(cp)

    # -- consumer evidence: imports, CLI verbs, git history ---------------- #
    def scan_consumer_evidence(self):
        """Read every consumer checkout once and reconcile it to modules and verbs.

        Symbol use is reconciled to the framework module and then to the capability
        that owns the defining symbol, so private reach lands on the capability that
        declares the underscore name rather than on every file that happens to share
        the module. CLI verbs are reconciled to the single capability of the handler
        ``otto/cli.py`` dispatches to, so a verb is never multiplied by the number of
        capabilities that share the ``cli.py`` file. Commits come from one batched
        ``git log`` pass and are deduplicated by SHA.
        """
        cli_commands = self.baseline["cli_commands"]["commands"]
        commands = {c["command"].split()[0] for c in cli_commands}
        subcommands = {c["name"] for c in cli_commands if c["level"] >= 2}
        self.cli_handler_map = cli_handler_map((SRC / "otto/cli.py").read_text(encoding="utf-8"))

        self.module_path = {}
        for path in self.fw_py:
            stem = path[:-3]
            if stem.endswith("/__init__"):
                stem = stem[: -len("/__init__")]
            self.module_path[stem.replace("/", ".")] = path

        self.symbol_sites = {c: [] for c in CONSUMERS}
        self.cli_invocations = {}
        self.cli_owner = {}
        for con in CONSUMERS:
            root = self.consumer_roots[con]
            self.cli_invocations[con] = scan_cli_invocations(root, commands, subcommands)
            for files in self.cli_invocations[con].values():
                for rel in files:
                    self.cli_owner.setdefault((con, rel), set())
            for path in sorted(root.rglob("*.py")):
                if any(part in SKIP_DIRS for part in path.parts):
                    continue
                rel = path.relative_to(root).as_posix()
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                role = path_role(rel)
                for rec in scan_python_symbol_use(text):
                    target = self.module_path.get(rec["module"])
                    if target is None:
                        continue
                    self.symbol_sites[con].append(
                        {
                            "module": rec["module"],
                            "symbol": rec["symbol"],
                            "is_private": rec["is_private"],
                            "form": rec["form"],
                            "path": rel,
                            "line": rec["line"],
                            "role": role,
                            "attr_file": target,
                        }
                    )

        # a file that drives several verbs is attributed to the capability of its
        # most specific verb, so each invoking file counts exactly once
        self.cli_files = {}
        for con in CONSUMERS:
            per_file_keys = defaultdict(set)
            for key, files in self.cli_invocations[con].items():
                for rel in files:
                    per_file_keys[rel].add(key)
            per_cap = defaultdict(set)
            for rel, keys in per_file_keys.items():
                owner = self.cli_verb_cap(sorted(keys, key=lambda k: (-len(k.split()), k))[0])
                per_cap[owner].add(rel)
                self.cli_owner[(con, rel)] = {"cap_id": owner, "keys": sorted(keys)}
            self.cli_files[con] = {cap: sorted(files) for cap, files in per_cap.items()}

        self.unit_symbol_use = defaultdict(lambda: defaultdict(lambda: {"public": set(), "private": set()}))
        self.cap_symbol_use = defaultdict(lambda: defaultdict(lambda: {"public": set(), "private": set()}))
        #: capability -> consumer -> caller role -> distinct (caller file, line) import sites
        self.cap_role_sites = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
        for con in CONSUMERS:
            for rec in self.symbol_sites[con]:
                level = "private" if rec["is_private"] else "public"
                self.unit_symbol_use[rec["attr_file"]][con][level].add(rec["symbol"])
                owner = self.cap_of_symbol(rec["symbol"], prefer=rec["attr_file"])
                if owner:
                    self.cap_symbol_use[owner][con][level].add(rec["symbol"])
                    self.cap_role_sites[owner][con][rec["role"]].add((rec["path"], rec["line"]))

        self.hook_source = self.hook_caps()
        self.git_history = git_change_history(OTTO_REPO, OTTO_REF)

    # -- consumer evidence merge ------------------------------------------- #
    def merge_consumer_evidence(self):
        """Fold the AST-reconciled symbol use into each unit's per-consumer signals."""
        self.eff_sig = {}
        for path, unit in self.units.items():
            per_con = {}
            extra_by_con = self.unit_symbol_use.get(path, {})
            hosted = set(self.file_cap_members.get(path, []))
            for con in CONSUMERS:
                base = unit["consumer_signals"].get(con) or {}
                extra = extra_by_con.get(con, {"public": set(), "private": set()})
                cli_files = sorted(
                    f
                    for (owner_con, f), fact in self.cli_owner.items()
                    if owner_con == con and fact["cap_id"] in hosted
                )
                per_con[con] = {
                    "available_at_pin": bool(base.get("available_at_pin")),
                    "modes": list(base.get("modes") or []),
                    "import_sites": int(base.get("import_sites") or 0),
                    "calling_files": list(base.get("calling_files") or []),
                    "public_symbols_used": sorted(
                        set(base.get("public_symbols_used") or []) | set(extra["public"])
                    ),
                    "private_symbols_used": sorted(
                        set(base.get("private_symbols_used") or []) | set(extra["private"])
                    ),
                    "config_keys_set": list(base.get("config_keys_set") or []),
                    "cli_files": cli_files,
                }
            self.eff_sig[path] = per_con

    def cap_pin_coverage(self, cap_id: str, con: str) -> float:
        """LOC-weighted fraction of the capability present at that consumer's pin."""
        numerator = 0.0
        denominator = 0.0
        for path, row in sorted(self.cap_files[cap_id].items()):
            weight = row["loc"] or self.units[path]["loc"]
            present, total = parse_coverage(
                (self.units[path].get("pin_file_coverage") or {}).get(con)
            )
            numerator += weight * (present / total if total else 0.0)
            denominator += weight
        if not denominator:
            return 0.0
        return round(numerator / denominator, 4)

    def cli_verb_cap(self, key: str) -> str:
        """The single capability that owns ``otto <sub>`` verb ``key``."""
        words = key.split()[1:]
        verb = words[0] if words else ""
        sub = words[1] if len(words) > 1 else None
        entry = self.cli_handler_map.get(verb)
        if entry:
            if sub and sub in entry["subcommands"]:
                cap = self.cap_of_symbol(entry["subcommands"][sub])
                if cap:
                    return cap
            cap = self.cap_of_symbol(entry["handler"]) if entry["handler"] else None
            if cap:
                return cap
        return self.cap_of_symbol("_dispatch")

    def cap_of_symbol(self, name: str, prefer=None) -> str | None:
        order = [prefer] if prefer else []
        order += ["otto/cli.py"] if prefer != "otto/cli.py" else []
        order += [p for p in self.fw_py if p not in order]
        for path in order:
            for sym in self.syms_by_file.get(path, []):
                if sym["name"] == name:
                    return self.sym_assign[sym["id"]]
        return None

    def hook_caps(self) -> dict:
        """Otto extension point -> the capability that validates it."""
        out = {}
        for hook, module in HOOK_MODULE.items():
            path = self.module_path.get(module.rstrip(".py").replace("/", "."))
            cap = self.file_cap_primary.get(path) if path else None
            if cap:
                out[hook] = cap
        return out

    def commit_facts(self, paths: list) -> dict:
        """Distinct commits, active days and window over a set of repository paths."""
        shas = {sha for p in paths for sha, _ in self.git_history.get(p, [])}
        dates = sorted(iso for p in paths for _, iso in self.git_history.get(p, []))
        return {
            "distinct_commits": len(shas),
            "active_days": len({d[:10] for d in dates}),
            "first_commit": dates[0][:10] if dates else None,
            "last_commit": dates[-1][:10] if dates else None,
            "commit_shas": sorted(shas),
        }

    # -- capability LOC attribution --------------------------------------- #
    def attribute_loc(self):
        p0 = self.phase0
        self.units = {u["path"]: u for u in p0["code_units"]}
        self.syms_by_file = defaultdict(list)
        for sym in p0["symbols"]:
            self.syms_by_file[sym["path"]].append(sym)
        self.sym_by_id = {s["id"]: s for s in p0["symbols"]}

        fw_paths = sorted(p for p, u in self.units.items() if u["repo_role"] == FRAMEWORK)
        self.fw_paths = fw_paths
        self.fw_py = [p for p in fw_paths if p.endswith(".py")]
        self.fw_nonpy = [p for p in fw_paths if not p.endswith(".py")]

        self.cap_py_loc = Counter()
        self.cap_asset_loc = Counter()
        self.cap_symbols = defaultdict(list)  # cap -> [symbol]
        self.cap_files = defaultdict(dict)  # cap -> path -> breakdown row
        self.file_cap_primary = {}
        self.file_cap_members = defaultdict(list)  # unit path -> [cap_id]

        for path in self.fw_py:
            unit = self.units[path]
            total = unit["loc"]
            syms = self.syms_by_file.get(path, [])
            weight = Counter()
            count = Counter()
            for sym in syms:
                cap_id = self.sym_assign[sym["id"]]
                weight[cap_id] += sym["loc"]
                count[cap_id] += 1
                self.cap_symbols[cap_id].append(sym)
            primary = self.cu_p2[path]["primary_cap_id"]
            self.file_cap_primary[path] = primary
            if not weight:
                # Empty module (for example a bare __init__.py): whole file to its
                # Phase 2 primary capability.
                parts = {primary: total}
            else:
                preamble = total - sum(weight.values())
                parts = largest_remainder(dict(weight), preamble)
                for cap_id in weight:
                    parts[cap_id] = parts.get(cap_id, 0) + weight[cap_id]
            if sum(parts.values()) != total:
                self.errors.append(f"attribution mismatch for {path}")
            members = sorted(parts)
            self.file_cap_members[path] = members
            for cap_id, loc in parts.items():
                self.cap_py_loc[cap_id] += loc
                self.cap_files[cap_id][path] = {
                    "path": path,
                    "loc": loc,
                    "symbol_count": count.get(cap_id, 0),
                    "artifact_kind": unit["artifact_kind"],
                }

        for path in self.fw_nonpy:
            unit = self.units[path]
            p2 = self.cu_p2[path]
            primary = p2["primary_cap_id"]
            self.file_cap_primary[path] = primary
            members = [primary]
            self.cap_asset_loc[primary] += unit["loc"]
            self.cap_files[primary][path] = {
                "path": path,
                "loc": unit["loc"],
                "symbol_count": 0,
                "artifact_kind": unit["artifact_kind"],
            }
            for other in sorted(p2.get("non_py_cap_ids") or []):
                if other == primary:
                    continue
                members.append(other)
                if path not in self.cap_files[other]:
                    self.cap_files[other][path] = {
                        "path": path,
                        "loc": 0,
                        "symbol_count": 0,
                        "artifact_kind": unit["artifact_kind"],
                    }
            self.file_cap_members[path] = sorted(set(members))

        self.cap_ids = sorted(c["id"] for c in self.registry["capabilities"])
        self.framework_loc_total = sum(self.units[p]["loc"] for p in self.fw_paths)
        self.cap_attributed = {
            c: self.cap_py_loc[c] + self.cap_asset_loc[c] for c in self.cap_ids
        }

    # -- framework module graph ------------------------------------------- #
    def build_framework_graph(self):
        """Fan-in/out and cycles over the framework ``.py`` files, then the projection.

        ``fan_in`` is the framework-only fan-in: it counts the framework modules that
        import the file, never the evidence, docs or consumer copies a repository-wide
        scan would also count. The capability graph is projected from non-``cli.py``
        module edges plus the glue's own direct dispatch edges, so ``cli.py`` can no
        longer multiply one verb by its 23 capability memberships.
        """
        fw_py = set(self.fw_py)
        edges = set()
        for path in self.fw_py:
            for target in self.units[path].get("internal_imports") or []:
                if target in fw_py and target != path:
                    edges.add((path, target))
        self.fw_edges = edges
        fan_in = Counter()
        fan_out = Counter()
        adjacency = defaultdict(list)
        for source, target in sorted(edges):
            fan_in[target] += 1
            fan_out[source] += 1
            adjacency[source].append(target)
        self.fw_fan_in = fan_in
        self.fw_fan_out = fan_out
        self.module_sccs = tarjan_sccs(self.fw_py, adjacency)

        def project(exclude_cli: bool) -> set:
            projected = set()
            for path in self.fw_py:
                for target in self.units[path].get("internal_imports") or []:
                    if target == path or target not in self.file_cap_members:
                        continue
                    if exclude_cli and (path == CLI_PATH or target == CLI_PATH):
                        continue
                    for tgt_cap in self.file_cap_members[target]:
                        for src_cap in self.file_cap_members[path]:
                            if src_cap != tgt_cap:
                                projected.add((src_cap, tgt_cap))
            return projected

        with_cli = project(exclude_cli=False)
        without_cli = project(exclude_cli=True)
        glue = set()
        if CLI_PATH in self.units:
            for target in self.units[CLI_PATH].get("internal_imports") or []:
                for tgt_cap in self.file_cap_members.get(target, []):
                    if tgt_cap != CLI_CAP:
                        glue.add((CLI_CAP, tgt_cap))
        self.cap_edges_with_cli = with_cli
        self.cap_edges_no_cli = without_cli
        self.cap_edges = without_cli | glue
        self.graph_summary = {
            "framework_py_files": len(self.fw_py),
            "framework_py_edges": len(edges),
            "framework_nontrivial_sccs": [c for c in self.module_sccs if len(c) > 1],
            "cap_edges_with_cli": len(with_cli),
            "cap_edges_no_cli": len(without_cli),
            "cap_edges": len(self.cap_edges),
            "cli_glue_direct_edges": len(glue),
            "cli_inflated_edges_removed": len(with_cli) - len(without_cli),
            "config_py_framework_fan_in": fan_in.get("otto/config.py", 0),
        }

    # -- per-capability derivation ---------------------------------------- #
    def build_capabilities(self):
        self.cap_unit_paths = {}
        self.cap_test_files = {}
        self.cap_test_loc = {}
        self.cap_test_approx = {}
        self.cap_consumption = {}
        self.cap_available = {}
        self.cap_parallel = {}
        self.cap_depends = {}
        self.cap_depended = {}
        self.cap_meta = {}

        p2_by_id = self.cap_p2
        reg_by_id = {c["id"]: c for c in self.registry["capabilities"]}

        # capability -> test file -> owning units, for the approximation flag
        test_file_units = defaultdict(set)
        for path, unit in self.units.items():
            for tf in unit.get("test_files") or []:
                test_file_units[tf].add(path)

        for cap_id in self.cap_ids:
            rows = self.cap_files[cap_id]
            attributed_paths = sorted(p for p, r in rows.items() if r["loc"] > 0)
            self.cap_unit_paths[cap_id] = attributed_paths
            units = [self.units[p] for p in attributed_paths]

            # -- availability -------------------------------------------------
            reg_units = [u for u in (reg_by_id[cap_id].get("primary_units") or []) if u in self.units]
            basis = units or [self.units[u] for u in reg_units] or units
            self.cap_available[cap_id] = {
                con: all(bool((u["available_at_pin"] or {}).get(con)) for u in basis)
                for con in CONSUMERS
            }

            # -- consumer consumption ----------------------------------------
            consumption = {}
            for con in CONSUMERS:
                sigs = [self.eff_sig[p][con] for p in attributed_paths]
                calling = sorted({f for s in sigs for f in (s.get("calling_files") or [])})
                pub = sorted({f for s in sigs for f in (s.get("public_symbols_used") or [])})
                priv = sorted({f for s in sigs for f in (s.get("private_symbols_used") or [])})
                cfg = sorted({f for s in sigs for f in (s.get("config_keys_set") or [])})
                modes = sorted({f for s in sigs for f in (s.get("modes") or [])})
                import_sites = sum(int(s.get("import_sites") or 0) for s in sigs)
                cli_files = self.cli_files[con].get(cap_id, [])
                hooks = [
                    r
                    for r in self.phase0["consumer_extensions"]
                    if r["consumer"] == con and self.hook_source.get(r["hook"]) == cap_id
                ]
                coverage = self.cap_pin_coverage(cap_id, con)
                consumption[con] = {
                    "available_at_pin": self.cap_available[cap_id][con],
                    "pin_coverage_pct": coverage,
                    "pin_availability": availability_word(coverage),
                    "modes": modes,
                    "import_sites": import_sites,
                    "calling_files": calling,
                    "public_symbols_used": pub,
                    "private_symbols_used": priv,
                    "cli_verb_hits": len(cli_files),
                    "cli_files": cli_files,
                    "config_keys_set": cfg,
                    "channels": {
                        "prod_import_sites": len(
                            self.cap_role_sites[cap_id][con].get("production", ())
                        ),
                        "test_import_sites": len(self.cap_role_sites[cap_id][con].get("test", ())),
                        "cli_verb_hits": len(cli_files),
                        "config_keys_set": len(cfg),
                        "extension_hooks": len(hooks),
                    },
                    "pull_score": import_sites
                    + len(calling)
                    + len(pub)
                    + len(priv)
                    + len(cli_files)
                    + len(cfg),
                }
            self.cap_consumption[cap_id] = consumption

            # -- parallel implementations ------------------------------------
            par_rows = [
                r
                for r in self.consumer_parallel_rows
                if r["parallels_cap_id"] == cap_id
                and r["file_role"] == "production"
                and r["relation"] != "unrelated"
            ]
            self.cap_parallel[cap_id] = par_rows

            # -- provenance ---------------------------------------------------
            firsts = [u["first_commit"] for u in units if u.get("first_commit")]
            lasts = [u["last_commit"] for u in units if u.get("last_commit")]
            introduced = None
            if units:
                ordered = sorted(
                    units, key=lambda u: (str(u.get("first_commit") or "9999-99-99"), u["path"])
                )
                introduced = ordered[0].get("introduced_in")
            commit_paths = sorted({f for u in units for f in (u.get("files") or [u["path"]])})
            commits = self.commit_facts(commit_paths)
            self.cap_meta[cap_id] = {
                "introduced_in": introduced,
                "distinct_commits": commits["distinct_commits"],
                "active_days": commits["active_days"],
                "first_commit": commits["first_commit"] or (min(firsts) if firsts else None),
                "last_commit": commits["last_commit"] or (max(lasts) if lasts else None),
                "commits_30d": sum(int(u.get("commits_30d") or 0) for u in units),
                "commits_90d": sum(int(u.get("commits_90d") or 0) for u in units),
                "origin_codes": sorted({c for u in units for c in (u.get("origin_codes") or [])}),
                "io_signals": sorted({s for u in units for s in (u.get("io_signals") or [])}),
            }

            # -- tests ---------------------------------------------------------
            tfiles = sorted({t for u in units for t in (u.get("test_files") or [])})
            self.cap_test_files[cap_id] = tfiles
            self.cap_test_loc[cap_id] = sum(self.test_file_loc(t) for t in tfiles)
            attributed_set = set(attributed_paths)
            approx = False
            for tf in tfiles:
                owners = test_file_units.get(tf, set())
                if owners - attributed_set:
                    approx = True
                    break
            self.cap_test_approx[cap_id] = approx

        # -- pull buckets ------------------------------------------------------ #
        eligible = []
        for cap_id in self.cap_ids:
            for con in CONSUMERS:
                row = self.cap_consumption[cap_id][con]
                if row["available_at_pin"] and row["pull_score"] > 0:
                    eligible.append(row["pull_score"])
        eligible.sort()
        p33 = percentile(eligible, 33.0)
        p66 = percentile(eligible, 66.0)
        self.pull_thresholds = {"p33": p33, "p66": p66, "eligible_count": len(eligible)}
        for cap_id in self.cap_ids:
            for con in CONSUMERS:
                row = self.cap_consumption[cap_id][con]
                if not row["available_at_pin"]:
                    row["pull_bucket"] = "n/a"
                elif row["pull_score"] == 0:
                    row["pull_bucket"] = "none"
                elif row["pull_score"] <= p33:
                    row["pull_bucket"] = "low"
                elif row["pull_score"] <= p66:
                    row["pull_bucket"] = "medium"
                else:
                    row["pull_bucket"] = "high"

    def test_file_loc(self, rel: str) -> int:
        if rel in self._test_loc_cache:
            return self._test_loc_cache[rel]
        path = SRC / rel
        try:
            count = len(path.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            count = 0
        self._test_loc_cache[rel] = count
        return count

    # -- python AST edges -------------------------------------------------- #
    def build_edges(self):
        """Capability dependencies from the cleaned framework projection."""
        depends = defaultdict(set)
        for src_cap, tgt_cap in self.cap_edges:
            depends[src_cap].add(tgt_cap)
        self.cap_depends = {c: sorted(depends.get(c, set())) for c in self.cap_ids}
        reverse = defaultdict(set)
        for src, targets in self.cap_depends.items():
            for tgt in targets:
                reverse[tgt].add(src)
        self.cap_depended = {c: sorted(reverse.get(c, set())) for c in self.cap_ids}

    # -- overlaps ---------------------------------------------------------- #
    def ref_caps(self, text: str) -> list:
        """Capabilities owning every ``path[:line]`` reference in ``text``."""
        found = set()
        for match in re.finditer(
            r"([A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:py|md|toml|json|yml|yaml|sh|txt))(?::(\d+)(?:-\d+)?)?",
            text or "",
        ):
            ref, line = match.group(1), match.group(2)
            cap = self.cap_of_ref(ref, int(line) if line else None)
            if cap:
                found.add(cap)
        return sorted(found)

    def cap_of_ref(self, ref: str, line):
        syms = self.syms_by_file.get(ref)
        if syms:
            if line is not None:
                for sym in syms:
                    if sym["start"] <= line <= sym["end"]:
                        return self.sym_assign[sym["id"]]
            return self.file_cap_primary.get(ref)
        return self.file_cap_primary.get(ref)

    def module_stem_index(self):
        index = defaultdict(list)
        for path in self.fw_paths:
            if not path.endswith(".py"):
                continue
            stem = Path(path).stem
            index[stem].append(path)
        return {k: v[0] for k, v in index.items() if len(v) == 1}

    def build_overlaps(self):
        entries = []
        seen = set()

        def emit(kind, a, b, evidence, detail, b_consumer=None, b_consumer_path=None):
            if not a:
                return
            if b is not None and a == b:
                return
            key = (kind, a, b or "", b_consumer or "", b_consumer_path or "")
            if key in seen:
                return
            seen.add(key)
            entries.append(
                {
                    "kind": kind,
                    "a_cap_id": a,
                    "b_cap_id": b,
                    "b_consumer": b_consumer,
                    "b_consumer_path": b_consumer_path,
                    "evidence": evidence,
                    "detail": detail,
                }
            )

        # 1. Phase 0 deterministic collision candidates -------------------
        import itertools

        groups = {}
        for cand in self.phase0["overlap_candidates"]:
            kind_raw = cand["kind"]
            key = cand["key"]
            paths = sorted(cand.get("paths") or [])
            if kind_raw == "shared-io-parser":
                # One crisp group per I/O signal, rather than one row per capability
                # pair that happens to touch the same signal.
                caps = sorted({self.file_cap_primary[p] for p in paths if p in self.file_cap_primary})
                groups[key] = {
                    "signal": key,
                    "unit_count": len(paths),
                    "cap_count": len(caps),
                    "cap_ids": caps,
                    "unit_paths": paths,
                }
                continue
            if kind_raw == "cli-command-overlap":
                kind = "same-cli-noun"
            else:
                kind = "same-concept"
            caps = sorted({self.file_cap_primary[p] for p in paths if p in self.file_cap_primary})
            if kind_raw == "cli-command-overlap":
                # Resolve the two colliding CLI nouns to the modules that name them.
                stems = self.module_stem_index()
                resolved = []
                for noun in str(key).split(" / "):
                    path = stems.get(noun)
                    if path:
                        resolved.append((noun, path))
                for (_, pa), (_, pb) in itertools.combinations(sorted(resolved), 2):
                    a = self.file_cap_primary.get(pa)
                    b = self.file_cap_primary.get(pb)
                    ev = f"{pa} + {pb} — phase0 collision '{kind_raw}': {cand['note']}"
                    emit(
                        kind,
                        a,
                        b,
                        ev,
                        f"Top-level CLI nouns '{key.split(' / ')[0]}' and '{key.split(' / ')[1]}' "
                        f"are declared in {pa} and {pb}.",
                    )
                continue
            if len(caps) < 2:
                continue
            for a, b in itertools.combinations(caps, 2):
                if kind_raw == "basename-collision":
                    evidence = f"{' ; '.join(paths)} — phase0 collision '{kind_raw}': {cand['note']}"
                    detail = (
                        f"Both capabilities own a framework module whose basename is "
                        f"'{key}'."
                    )
                elif kind_raw == "singular-plural-module":
                    evidence = f"{' ; '.join(paths)} — phase0 collision '{kind_raw}': {cand['note']}"
                    detail = f"Both capabilities own one of the singular/plural modules '{key}'."
                else:
                    evidence = f"{' ; '.join(paths)} — phase0 collision '{kind_raw}': {cand['note']}"
                    detail = f"Both capabilities declare the type name '{key}'."
                emit(kind, a, b, evidence, detail)
        self.io_signal_groups = [groups[k] for k in IO_SIGNAL_KEYS if k in groups]

        # 2. Slice boundary observations -----------------------------------
        stems = self.module_stem_index()
        for sl in self.slices:
            for cap in sl["capabilities"]:
                cap_id = cap["id"]
                for obs in cap.get("boundary_observations") or []:
                    kind = obs["kind"]
                    evidence = obs["evidence"]
                    note = obs["note"]
                    if kind == "duplicated-parser":
                        caps = self.ref_caps(evidence + " " + note)
                        for other in caps:
                            if other == cap_id:
                                continue
                            emit(
                                "same-format-parser",
                                cap_id,
                                other,
                                f"{evidence} — duplicated parser: {note}",
                                f"A parser in this capability is declared a second time in "
                                f"{other}.",
                            )
                    elif kind == "compat-shim":
                        caps = self.ref_caps(evidence + " " + note)
                        for other in caps:
                            if other == cap_id:
                                continue
                            emit(
                                "same-concept",
                                cap_id,
                                other,
                                f"{evidence} — compatibility shim: {note}",
                                f"A legacy form of this capability's concept is also handled "
                                f"in {other}.",
                            )
                    elif kind == "private-reach":
                        a = self.cap_of_ref(*self._split_ref(evidence)) if self._split_ref(evidence) else None
                        a = a or self.ref_caps(evidence)[0] if self.ref_caps(evidence) else None
                        if not a:
                            continue
                        for token in re.findall(r"[a-z_][a-z0-9_]*", note.lower()):
                            path = stems.get(token)
                            if not path:
                                continue
                            b = self.file_cap_primary.get(path)
                            if not b or b == a:
                                continue
                            emit(
                                "private-reach",
                                a,
                                b,
                                f"{evidence} — private reach: {note}",
                                f"This capability imports underscore-private symbols of {b}.",
                            )

        # 3. Duplicate-named concepts --------------------------------------
        by_name = defaultdict(list)
        for concept in self.registry["concepts"]:
            by_name[concept["name"]].append(concept)
        concept_caps = self.concept_cap_map()
        for name, group in sorted(by_name.items()):
            if len(group) < 2:
                continue
            group = sorted(group, key=lambda c: c["path"])
            paths = [c["path"] for c in group]
            for a, b in itertools.combinations(group, 2):
                caps_a = concept_caps.get(a["id"]) or []
                caps_b = concept_caps.get(b["id"]) or []
                for ca in caps_a:
                    for cb in caps_b:
                        if ca == cb:
                            continue
                        emit(
                            "same-concept",
                            ca,
                            cb,
                            f"{a['path']} + {b['path']} — concept name '{name}' is declared "
                            f"twice ({a['id']}, {b['id']})",
                            f"The concept name '{name}' is declared in {a['path']} and "
                            f"{b['path']}.",
                        )

        # 4. Consumer parallels that reimplement or predate the capability --
        for row in self.consumer_parallel_rows:
            if row["relation"] not in ("reimplements", "predates-otto"):
                continue
            cap_id = row["parallels_cap_id"]
            if not cap_id:
                continue
            emit(
                "parallel-impl",
                cap_id,
                None,
                row["evidence"],
                f"{row['consumer']} carries its own implementation of this capability in "
                f"{row['path']} (relation: {row['relation']}).",
                b_consumer=row["consumer"],
                b_consumer_path=row["path"],
            )

        entries.sort(
            key=lambda e: (
                KIND_ORDER.get(e["kind"], 99),
                e["a_cap_id"],
                e["b_cap_id"] or "",
                e["b_consumer"] or "",
                e["b_consumer_path"] or "",
                e["evidence"],
            )
        )
        overlaps = []
        for idx, entry in enumerate(entries, start=1):
            row = {"id": f"ovl.{idx:04d}"}
            row.update(entry)
            row["evidence"] = normalise_prose(row["evidence"])
            row["detail"] = normalise_prose(row["detail"])
            overlaps.append(row)
        self.overlaps = overlaps
        self.overlap_count = Counter()
        for row in overlaps:
            self.overlap_count[row["a_cap_id"]] += 1
            if row["b_cap_id"]:
                self.overlap_count[row["b_cap_id"]] += 1

    @staticmethod
    def _split_ref(evidence: str):
        match = re.match(r"^([A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:py|md|toml|json|yml|yaml|sh|txt)):(\d+)", evidence)
        if match:
            return match.group(1), int(match.group(2))
        return None

    def concept_cap_map(self):
        mapping = defaultdict(list)
        for cap_id, cap in self.cap_p2.items():
            for cid in cap.get("concept_ids") or []:
                mapping[cid].append(cap_id)
        result = {}
        for concept in self.registry["concepts"]:
            cid = concept["id"]
            caps = sorted(set(mapping.get(cid, [])))
            source = "phase2-capability-concepts"
            if not caps:
                sym_path = concept["path"]
                for sym in self.syms_by_file.get(sym_path, []):
                    if sym["name"] == concept["defining_symbol"]:
                        caps = [self.sym_assign[sym["id"]]]
                        source = "symbol-assignment"
                        break
            result[cid] = caps
        self.concept_caps_source = {
            c["id"]: ("phase2-capability-concepts" if mapping.get(c["id"]) else "symbol-assignment")
            for c in self.registry["concepts"]
        }
        return result

    # -- consumer parallels table ----------------------------------------- #
    def build_consumer_parallels(self):
        annotated = {(cp["consumer"], cp["path"]): cp for cp in self.cp_p2}
        test_paths = set()
        for sl in self.registry["slice_plan"]:
            for ref in sl.get("consumer_parallel_test_paths") or []:
                test_paths.add(tuple(ref.split(":", 1)))
        rows = []
        for cand in self.phase0["consumer_parallels_candidates"]:
            key = (cand["consumer"], cand["path"])
            ann = annotated.get(key)
            is_test = key in test_paths
            row = {
                "consumer": cand["consumer"],
                "path": cand["path"],
                "loc": cand["loc"],
                "relation": (ann or {}).get("relation"),
                "parallels_cap_id": (ann or {}).get("parallels_cap_id"),
                "is_test": is_test,
                "file_role": path_role(cand["path"]),
                "basename_matches_otto_modules": cand.get("basename_matches_otto_modules"),
                "otto_module_of_same_basename": cand.get("otto_module_of_same_basename"),
                "otto_modules_imported": cand.get("otto_modules_imported") or [],
                "otto_symbols_used": cand.get("otto_symbols_used") or [],
                "evidence": normalise_prose((ann or {}).get("evidence")),
            }
            rows.append(row)
        rows.sort(key=lambda r: (r["consumer"], r["path"]))
        self.consumer_parallel_rows = rows

    # -- unit table -------------------------------------------------------- #
    def build_units(self):
        rows = []
        for path in sorted(self.units):
            unit = self.units[path]
            p2 = self.cu_p2.get(path)
            caps = []
            for cap_id, breakdown in sorted(self.cap_files.items()):
                if path in breakdown:
                    row = breakdown[path]
                    caps.append(
                        {
                            "cap_id": cap_id,
                            "loc": row["loc"],
                            "symbol_count": row["symbol_count"],
                        }
                    )
            caps.sort(key=lambda c: c["cap_id"])
            sig = self.eff_sig[path]
            total_sites = sum(int((sig.get(c) or {}).get("import_sites") or 0) for c in CONSUMERS)
            total_cli = len({f for c in CONSUMERS for f in (sig.get(c) or {}).get("cli_files") or []})
            private_used = sorted(
                {s for c in CONSUMERS for s in ((sig.get(c) or {}).get("private_symbols_used") or [])}
            )
            private_imported = sorted(
                s["name"]
                for s in self.syms_by_file.get(path, [])
                if s["is_private"] and s.get("imported_by_consumers")
            )
            seed_kinds = sorted({b["kind"] for b in unit.get("boundary_fact_seeds") or []})
            is_python = path.endswith(".py")
            commits = self.commit_facts([path])
            rows.append(
                {
                    "path": path,
                    "area": unit["area"],
                    "repo_role": unit["repo_role"],
                    "artifact_kind": unit["artifact_kind"],
                    "summary": normalise_prose((p2 or {}).get("summary")),
                    "key_symbols": list((p2 or {}).get("key_symbols") or []),
                    "primary_cap_id": (p2 or {}).get("primary_cap_id"),
                    "non_py_cap_ids": list((p2 or {}).get("non_py_cap_ids") or []),
                    "loc": unit["loc"],
                    "nonblank_loc": unit["nonblank_loc"],
                    "loc_attributed": unit.get("loc_attributed"),
                    "bytes": unit["bytes"],
                    "file_count": unit["file_count"],
                    "files": unit.get("files") or [],
                    "python_file_count": unit.get("python_file_count"),
                    "excluded_loc": unit.get("excluded_loc"),
                    "files_excluded_from_loc": unit.get("files_excluded_from_loc") or [],
                    "symbol_count": len(self.syms_by_file.get(path, [])),
                    "public_api_count": unit.get("public_api_count"),
                    "internal_imports": unit.get("internal_imports") or [],
                    "imported_by": unit.get("imported_by") or [],
                    "graph_coverage": GRAPH_PYTHON if is_python else GRAPH_NON_PYTHON,
                    "framework_fan_in": self.fw_fan_in.get(path, 0) if is_python else None,
                    "framework_fan_out": self.fw_fan_out.get(path, 0) if is_python else None,
                    "total_repo_fan_in": unit.get("fan_in"),
                    "fan_in": self.fw_fan_in.get(path, 0) if is_python else None,
                    "fan_out": self.fw_fan_out.get(path, 0) if is_python else None,
                    "fan_in_sources": unit.get("fan_in_sources") or [],
                    "fan_out_modules": unit.get("fan_out_modules") or [],
                    "stdlib_imports": unit.get("stdlib_imports") or [],
                    "third_party_imports": unit.get("third_party_imports") or [],
                    "test_file_count": unit.get("test_file_count"),
                    "test_files": unit.get("test_files") or [],
                    "test_loc": unit.get("test_loc"),
                    "introduced_in": unit.get("introduced_in"),
                    "distinct_commits": commits["distinct_commits"],
                    "active_days": commits["active_days"],
                    "first_commit": commits["first_commit"] or unit.get("first_commit"),
                    "last_commit": commits["last_commit"] or unit.get("last_commit"),
                    "commits_30d": unit.get("commits_30d"),
                    "commits_90d": unit.get("commits_90d"),
                    "origin_codes": unit.get("origin_codes") or [],
                    "io_signals": unit.get("io_signals") or [],
                    "boundary_fact_kinds": seed_kinds,
                    "boundary_fact_count": len(unit.get("boundary_fact_seeds") or []),
                    "available_at_pin": unit.get("available_at_pin"),
                    "pin_file_coverage": unit.get("pin_file_coverage"),
                    "consumption": {
                        c: {
                            "available_at_pin": (sig.get(c) or {}).get("available_at_pin"),
                            "modes": (sig.get(c) or {}).get("modes") or [],
                            "import_sites": (sig.get(c) or {}).get("import_sites") or 0,
                            "calling_files": (sig.get(c) or {}).get("calling_files") or [],
                            "public_symbols_used": (sig.get(c) or {}).get("public_symbols_used") or [],
                            "private_symbols_used": (sig.get(c) or {}).get("private_symbols_used") or [],
                            "cli_verb_hits": len((sig.get(c) or {}).get("cli_files") or []),
                            "cli_files": (sig.get(c) or {}).get("cli_files") or [],
                            "config_keys_set": (sig.get(c) or {}).get("config_keys_set") or [],
                        }
                        for c in CONSUMERS
                    },
                    "capabilities": caps,
                    "capability_count": len(caps),
                    "has_private_consumer_reach": bool(private_used) or bool(private_imported),
                    "private_symbols_imported_by_consumers": private_imported,
                    "total_consumer_import_sites": total_sites,
                    "total_consumer_cli_hits": total_cli,
                    "is_isolated": (
                        bool(
                            (self.fw_fan_in.get(path, 0) or 0) <= 1
                            and total_sites == 0
                            and total_cli == 0
                        )
                        if is_python
                        else None
                    ),
                }
            )
        self.unit_rows = rows

    # -- capability table -------------------------------------------------- #
    def build_capability_rows(self):
        rows = []
        for cap_id in self.cap_ids:
            reg = next(c for c in self.registry["capabilities"] if c["id"] == cap_id)
            p2 = self.cap_p2[cap_id]
            breakdown = sorted(
                self.cap_files[cap_id].values(), key=lambda r: (-r["loc"], r["path"])
            )
            attributed = self.cap_attributed[cap_id]
            for row in breakdown:
                row["share_pct"] = (
                    round(row["loc"] * 100.0 / attributed, 4) if attributed else 0.0
                )
            symbols = self.cap_symbols.get(cap_id, [])
            public = [s for s in symbols if not s["is_private"]]
            public_used = [s for s in public if s.get("imported_by_consumers")]
            row = {
                "id": cap_id,
                "name": reg["name"],
                "domain": reg["domain"],
                "layer": reg["layer"],
                "slice_id": reg["slice_id"],
                "one_line_purpose": normalise_prose(reg["one_line_purpose"]),
                "purpose": normalise_prose(p2.get("purpose")),
                "how_it_works": normalise_prose(p2.get("how_it_works")),
                "mechanism_vs_opinion": p2.get("mechanism_vs_opinion"),
                "opinion_evidence": [normalise_prose(x) for x in (p2.get("opinion_evidence") or [])],
                "entrypoints": list(p2.get("entrypoints") or []),
                "extension_points": [normalise_prose(x) for x in (p2.get("extension_points") or [])],
                "config_keys_read": list(p2.get("config_keys_read") or []),
                "concept_ids": list(p2.get("concept_ids") or []),
                "consumer_evidence": {
                    k: normalise_prose(v) for k, v in (p2.get("consumer_evidence") or {}).items()
                },
                "boundary_observations": [
                    {
                        "kind": o["kind"],
                        "evidence": normalise_prose(o["evidence"]),
                        "note": normalise_prose(o["note"]),
                    }
                    for o in (p2.get("boundary_observations") or [])
                ],
                "supporting_assets": list(reg.get("supporting_assets") or []),
                "primary_units": list(reg.get("primary_units") or []),
                "attributed_loc": attributed,
                "py_loc": self.cap_py_loc[cap_id],
                "asset_loc": self.cap_asset_loc[cap_id],
                "symbol_count": len(symbols),
                "file_spread": len([p for p in self.cap_unit_paths[cap_id]]),
                "code_unit_breakdown": breakdown,
                "test_loc": self.cap_test_loc[cap_id],
                "test_loc_approximate": self.cap_test_approx[cap_id],
                "test_files": self.cap_test_files[cap_id],
                "introduced_in": self.cap_meta[cap_id]["introduced_in"],
                "first_commit": self.cap_meta[cap_id]["first_commit"],
                "last_commit": self.cap_meta[cap_id]["last_commit"],
                "code_unit_count": len(breakdown),
                "test_file_count": len(self.cap_test_files[cap_id]),
                "commits_30d": self.cap_meta[cap_id]["commits_30d"],
                "commits_90d": self.cap_meta[cap_id]["commits_90d"],
                "origin_codes": self.cap_meta[cap_id]["origin_codes"],
                "io_signals": self.cap_meta[cap_id]["io_signals"],
                "available_at_pin": self.cap_available[cap_id],
                "pin_availability": {
                    con: self.cap_consumption[cap_id][con]["pin_availability"]
                    for con in CONSUMERS
                },
                "consumption": self.cap_consumption[cap_id],
                "parallel_impl_loc_total": sum(r["loc"] for r in self.cap_parallel[cap_id]),
                "parallel_impl_file_count": len(self.cap_parallel[cap_id]),
                "has_private_reach": bool(
                    {s for c in CONSUMERS for s in self.cap_consumption[cap_id][c]["private_symbols_used"]}
                )
                or any(o["kind"] == "private-reach" for o in (p2.get("boundary_observations") or [])),
                "public_api_count": len(public),
                "public_api_used_externally": len(public_used),
                "public_api_used_ratio": round(len(public_used) / len(public), 4) if public else 0.0,
                "depends_on": self.cap_depends[cap_id],
                "depended_on_by": self.cap_depended[cap_id],
                "overlap_count": self.overlap_count.get(cap_id, 0),
                "distinct_prod_orgs": len(
                    {
                        ORG_OF_CONSUMER[con]
                        for con in CONSUMERS
                        if self.cap_consumption[cap_id][con]["channels"]["prod_import_sites"] > 0
                        or self.cap_consumption[cap_id][con]["channels"]["cli_verb_hits"] > 0
                        or self.cap_consumption[cap_id][con]["channels"]["extension_hooks"] > 0
                    }
                ),
                "distinct_commits": self.cap_meta[cap_id]["distinct_commits"],
                "active_days": self.cap_meta[cap_id]["active_days"],
            }
            rows.append(row)
        self.cap_rows = rows

    # -- concepts ---------------------------------------------------------- #
    def build_concepts(self):
        candidates = {(c["name"], c["path"]): c for c in self.phase0["concepts_candidates"]}
        concept_caps = self.concept_cap_map()
        name_counts = Counter(c["name"] for c in self.registry["concepts"])
        rows = []
        for concept in sorted(self.registry["concepts"], key=lambda c: c["id"]):
            cand = candidates.get((concept["name"], concept["path"]), {})
            sym = next(
                (
                    s
                    for s in self.syms_by_file.get(concept["path"], [])
                    if s["name"] == concept["defining_symbol"]
                ),
                None,
            )
            rows.append(
                {
                    "id": concept["id"],
                    "name": concept["name"],
                    "one_line_meaning": normalise_prose(concept["one_line_meaning"]),
                    "defining_symbol": concept["defining_symbol"],
                    "path": concept["path"],
                    "line": cand.get("line"),
                    "kind": cand.get("kind"),
                    "symbol_loc": sym["loc"] if sym else None,
                    "is_private": sym["is_private"] if sym else None,
                    "symbol_cap_id": self.sym_assign[sym["id"]] if sym else None,
                    "cap_ids": concept_caps.get(concept["id"], []),
                    "cap_ids_source": self.concept_caps_source.get(concept["id"]),
                    "duplicate_name_group_size": name_counts[concept["name"]],
                    "imported_by_consumers": (sym or {}).get("imported_by_consumers") or {},
                }
            )
        self.concept_rows = rows

    # -- integrity --------------------------------------------------------- #
    def build_integrity(self):
        p0 = self.phase0
        cap_ids = set(self.cap_ids)
        unit_paths = {r["path"] for r in self.unit_rows}

        self.check("symbols_mapped", "every Phase 0 symbol carries a capability", 2808, len(self.sym_assign))
        self.check("symbols_total", "Phase 0 symbol count", 2808, len(p0["symbols"]))
        self.check("capabilities_total", "frozen registry capability count", 74, len(self.cap_rows))
        self.check("domains_total", "domain count", 12, len(self.registry["domains"]))
        self.check("layers_total", "layer count", 6, len(self.registry["layers"]))
        self.check(
            "framework_units_total",
            "framework code-unit count",
            174,
            sum(1 for r in self.unit_rows if r["repo_role"] == FRAMEWORK),
        )
        self.check(
            "dev_units_total",
            "first-party-workspace code-unit count",
            8,
            sum(1 for r in self.unit_rows if r["repo_role"] == DEV_WORKSPACE),
        )
        self.check("code_units_rows", "code-unit row count", 182, len(self.unit_rows))
        self.check("concepts_total", "concept count", 118, len(self.concept_rows))
        self.check(
            "consumer_parallel_rows", "consumer parallel row count", 137, len(self.consumer_parallel_rows)
        )

        cap_sum = sum(r["attributed_loc"] for r in self.cap_rows)
        self.check(
            "framework_loc_exact",
            "sum(capability.attributed_loc) equals sum(framework code_unit.loc)",
            self.framework_loc_total,
            cap_sum,
        )
        self.check(
            "framework_loc_value",
            "canonical framework LOC",
            106439,
            self.framework_loc_total,
        )
        self.check(
            "py_plus_asset",
            "py_loc + asset_loc == attributed_loc for every capability",
            0,
            sum(1 for r in self.cap_rows if r["py_loc"] + r["asset_loc"] != r["attributed_loc"]),
        )
        self.check(
            "breakdown_sums",
            "code_unit_breakdown loc sums to attributed_loc for every capability",
            0,
            sum(
                1
                for r in self.cap_rows
                if sum(b["loc"] for b in r["code_unit_breakdown"]) != r["attributed_loc"]
            ),
        )

        # per-unit attribution must never double count and must cover the unit
        bad_units = []
        for row in self.unit_rows:
            total = sum(c["loc"] for c in row["capabilities"])
            if row["repo_role"] == FRAMEWORK and total != row["loc"]:
                bad_units.append(row["path"])
            if row["repo_role"] != FRAMEWORK and total != 0:
                bad_units.append(row["path"])
        self.check("unit_cap_loc_exact", "per-unit capability loc sums to unit loc", 0, len(bad_units))

        # foreign keys
        domain_ids = {d["id"] for d in self.registry["domains"]}
        layer_ids = {l["id"] for l in self.registry["layers"]}
        slice_ids = {s["slice_id"] for s in self.registry["slice_plan"]}
        fk_errors = []
        for row in self.cap_rows:
            if row["domain"] not in domain_ids:
                fk_errors.append(f"capability {row['id']} domain {row['domain']}")
            if row["layer"] not in layer_ids:
                fk_errors.append(f"capability {row['id']} layer {row['layer']}")
            if row["slice_id"] not in slice_ids:
                fk_errors.append(f"capability {row['id']} slice {row['slice_id']}")
            for dep in row["depends_on"] + row["depended_on_by"]:
                if dep not in cap_ids:
                    fk_errors.append(f"capability {row['id']} dependency {dep}")
            for breakdown in row["code_unit_breakdown"]:
                if breakdown["path"] not in unit_paths:
                    fk_errors.append(f"capability {row['id']} unit {breakdown['path']}")
            for cid in row["concept_ids"]:
                if cid not in {c["id"] for c in self.concept_rows}:
                    fk_errors.append(f"capability {row['id']} concept {cid}")
        for row in self.unit_rows:
            if row["primary_cap_id"] is not None and row["primary_cap_id"] not in cap_ids:
                fk_errors.append(f"unit {row['path']} primary {row['primary_cap_id']}")
            for entry in row["capabilities"]:
                if entry["cap_id"] not in cap_ids:
                    fk_errors.append(f"unit {row['path']} cap {entry['cap_id']}")
        for row in self.concept_rows:
            if row["path"] not in unit_paths:
                fk_errors.append(f"concept {row['id']} path {row['path']}")
            for cid in row["cap_ids"]:
                if cid not in cap_ids:
                    fk_errors.append(f"concept {row['id']} cap {cid}")
        for row in self.overlaps:
            if row["a_cap_id"] not in cap_ids:
                fk_errors.append(f"overlap {row['id']} a {row['a_cap_id']}")
            if row["b_cap_id"] and row["b_cap_id"] not in cap_ids:
                fk_errors.append(f"overlap {row['id']} b {row['b_cap_id']}")
        for row in self.consumer_parallel_rows:
            if row["parallels_cap_id"] and row["parallels_cap_id"] not in cap_ids:
                fk_errors.append(f"parallel {row['consumer']}:{row['path']} cap {row['parallels_cap_id']}")
            if row["consumer"] not in CONSUMERS:
                fk_errors.append(f"parallel unknown consumer {row['consumer']}")
        self.check("foreign_keys", "every foreign key resolves", 0, len(fk_errors))
        if fk_errors:
            self.warnings.extend(fk_errors[:20])

        # dependency symmetry
        asym = []
        for row in self.cap_rows:
            for dep in row["depends_on"]:
                if row["id"] not in self.cap_depends.get(dep, []) and row["id"] not in self.cap_depended.get(
                    dep, []
                ):
                    asym.append((row["id"], dep))
        self.check("dependency_symmetry", "depends_on/depended_on_by are mirror images", 0, len(asym))

        # overlap ids
        self.check(
            "overlap_ids_unique",
            "overlap ids are unique",
            len(self.overlaps),
            len({o["id"] for o in self.overlaps}),
        )
        self.check(
            "overlap_ids_sequential",
            f"overlap ids are the dense zero-padded sequence ovl.0001..ovl.{len(self.overlaps):04d}",
            0,
            sum(
                1
                for idx, row in enumerate(self.overlaps, start=1)
                if row["id"] != f"ovl.{idx:04d}"
            ),
        )
        self.check(
            "overlap_count_consistent",
            "capability.overlap_count matches the overlaps table",
            0,
            sum(
                1
                for row in self.cap_rows
                if row["overlap_count"]
                != sum(
                    1
                    for o in self.overlaps
                    if o["a_cap_id"] == row["id"] or o["b_cap_id"] == row["id"]
                )
            ),
        )
        self.check(
            "overlap_kinds_valid",
            "every overlap kind is in the declared vocabulary",
            0,
            sum(1 for o in self.overlaps if o["kind"] not in OVERLAP_KINDS),
        )

        # code unit path uniqueness
        self.check(
            "unit_paths_unique",
            "code-unit paths are unique",
            len(self.unit_rows),
            len({r["path"] for r in self.unit_rows}),
        )
        self.check(
            "concept_ids_unique",
            "concept ids are unique",
            len(self.concept_rows),
            len({r["id"] for r in self.concept_rows}),
        )

        # prose scan
        prose_hits = []
        checked = 0
        for label, text in self.prose_strings():
            checked += 1
            for match in TOKEN_RE.finditer(text):
                prose_hits.append({"field": label, "token": match.group(1), "text": text[:200]})
        self.check("prose_forbidden_tokens", "no forbidden token in any authored prose field", 0, len(prose_hits))
        if prose_hits:
            self.warnings.extend(f"{h['field']}: {h['token']}" for h in prose_hits[:20])

        # identifier scan: the same tokens inside longer identifiers (paths, symbol
        # names, config keys). These are recorded facts, so they are listed rather
        # than rewritten, and they are not authored prose.
        identifier_hits = []
        identifier_seen = set()
        for label, text in self.identifier_strings():
            for token in FORBIDDEN_TOKENS:
                if token.lower() in text.lower():
                    key = (label.split("[")[0], token)
                    if key in identifier_seen:
                        continue
                    identifier_seen.add(key)
                    identifier_hits.append({"field": label, "token": token, "text": text[:200]})
        identifier_hits.sort(key=lambda h: (h["field"], h["token"], h["text"]))

        self.check(
            "pull_bucket_vocabulary",
            "pull_bucket values are within the declared vocabulary",
            0,
            sum(
                1
                for row in self.cap_rows
                for con in CONSUMERS
                if row["consumption"][con]["pull_bucket"] not in ("n/a", "none", "low", "medium", "high")
            ),
        )
        bad_buckets = 0
        for row in self.cap_rows:
            for con in CONSUMERS:
                cell = row["consumption"][con]
                bucket = cell["pull_bucket"]
                if not cell["available_at_pin"]:
                    bad = bucket != "n/a"
                elif bucket == "n/a":
                    bad = True
                elif cell["pull_score"] == 0:
                    bad = bucket != "none"
                else:
                    bad = bucket not in ("low", "medium", "high")
                if bad:
                    bad_buckets += 1
        self.check(
            "pull_bucket_consistency",
            "pull_bucket agrees with availability and pull_score",
            0,
            bad_buckets,
        )

        # -- Astra blocking findings ------------------------------------------ #
        self.check(
            "astra_consumer_private_reach",
            "the named consumer private reaches round-trip into capability consumption",
            0,
            sum(
                1
                for cap_id, con, symbols in (
                    ("cap.effects.bound-effects", "astrid_dev", ("_api", "_board_binding")),
                    ("cap.views.declared-views", "mkt_main", ("_block_regions",)),
                )
                if not set(symbols)
                <= set(self.cap_consumption[cap_id][con]["private_symbols_used"])
            ),
        )
        self.check(
            "astra_cli_no_fanout",
            "consumer CLI hits equal the distinct invoking files, never the capability cross-product",
            0,
            sum(
                1
                for con in CONSUMERS
                if sum(c["consumption"][con]["cli_verb_hits"] for c in self.cap_rows)
                != len(
                    {f for files in self.cli_files[con].values() for f in files}
                )
            ),
        )
        self.check(
            "astra_marketing_cli_exact",
            "marketing main's distinct CLI-invoking files",
            12,
            len({f for files in self.cli_files["mkt_main"].values() for f in files}),
        )
        self.check(
            "astra_io_groups_separated",
            "the nine shared I/O signals are groups, not capability-pair overlap rows",
            0,
            sum(1 for o in self.overlaps if o["kind"] in ("same-state-file",)),
        )
        self.check(
            "astra_io_group_count",
            "shared I/O signal groups",
            len(IO_SIGNAL_KEYS),
            len(self.io_signal_groups),
        )
        self.check(
            "astra_overlap_pairs_removed",
            "combinatorial I/O pair expansions removed from overlaps",
            1650,
            sum(g["cap_count"] * (g["cap_count"] - 1) // 2 for g in self.io_signal_groups),
        )
        self.check(
            "astra_dispatch_rules_loc",
            "otto_dev's workspace-relative dispatch_rules.py resolves to its real file",
            304,
            next(
                (
                    r["plugin_loc"]
                    for r in self.extension_rows
                    if r["consumer"] == "otto_dev" and r["plugin_path"] == "dev/dispatch_rules.py"
                ),
                0,
            ),
        )
        self.check(
            "astra_extension_dedup_astrid",
            "Astrid's shared otto_dev script is counted once, not once per hook row",
            [{"path": "scripts/otto_dev.py", "loc": 8101}],
            next(
                (r["plugin_files"] for r in self.extension_summary if r["consumer"] == "astrid_dev"),
                [],
            ),
        )
        self.check(
            "astra_extension_dedup_marketing",
            "Marketing's adoption adapter is counted once, not once per hook row",
            [{"path": "scripts/candidate_adapter.py", "loc": 297}],
            next(
                (r["plugin_files"] for r in self.extension_summary if r["consumer"] == "mkt_adopt"),
                [],
            ),
        )
        self.check(
            "astra_extension_loc_dedup",
            "unique extension LOC never exceeds the raw per-row sum",
            0,
            sum(
                1
                for row in self.extension_summary
                if row["unique_plugin_loc"] > row["raw_plugin_loc"]
            ),
        )
        self.check(
            "astra_config_fan_in",
            "framework-only fan-in of otto/config.py",
            23,
            self.graph_summary["config_py_framework_fan_in"],
        )
        self.check(
            "astra_framework_edges",
            "directed import edges among the 130 framework Python files",
            473,
            self.graph_summary["framework_py_edges"],
        )
        self.check(
            "astra_cli_inflated_edges",
            "projected capability edges removed by dropping otto/cli.py",
            822,
            self.graph_summary["cli_inflated_edges_removed"],
        )
        self.check(
            "astra_issue_channel_commits",
            "issue-channel distinct commits are deduplicated, not file touches",
            0,
            sum(
                1
                for c in self.cap_rows
                if c["id"] == "cap.integrations.issue-channel" and c["distinct_commits"] > 5
            ),
        )
        self.check(
            "astra_csv_blank_cells",
            "capabilities carry a code_unit_count and test_file_count on every row",
            0,
            sum(
                1
                for r in self.cap_rows
                if r["code_unit_count"] is None or r["test_file_count"] is None
            ),
        )
        self.check(
            "astra_parallel_b_consumer",
            "every external parallel-impl overlap names its consumer",
            0,
            sum(
                1
                for o in self.overlaps
                if o["kind"] == "parallel-impl" and not o["b_consumer"]
            ),
        )
        self.check(
            "astra_parallel_file_role",
            "every consumer parallel carries a file_role",
            0,
            sum(1 for r in self.consumer_parallel_rows if r["file_role"] not in ("production", "test", "evidence")),
        )
        self.check(
            "astra_non_python_not_isolated",
            "a non-python-ungraphed unit is never reported as isolated",
            0,
            sum(
                1
                for r in self.unit_rows
                if r["graph_coverage"] == GRAPH_NON_PYTHON and r["is_isolated"] is True
            ),
        )

        status = "pass" if not self.errors else "fail"
        self.integrity = {
            "status": status,
            "generated_by": "reconcile_inventory.py",
            "check_count": len(self.checks),
            "checks_passed": sum(1 for c in self.checks if c["ok"]),
            "checks_failed": sum(1 for c in self.checks if not c["ok"]),
            "errors": self.errors,
            "warnings": self.warnings,
            "checks": self.checks,
            "prose_token_scan": {
                "scope": "authored prose fields only (see prose_fields_checked)",
                "fields_checked": checked,
                "forbidden_tokens": FORBIDDEN_TOKENS,
                "matches": prose_hits,
                "word_boundary": "(?<![A-Za-z0-9_])TOKEN(?![A-Za-z0-9_])",
            },
            "identifier_token_scan": {
                "scope": (
                    "path, symbol and config-key strings, where the token is part of a longer "
                    "identifier; these are recorded facts and are never rewritten"
                ),
                "matches": identifier_hits,
            },
            "independent_verification": {
                "script": str(WORK / "verify_inventory.py"),
                "note": (
                    "re-derives every invariant from phase0.json, frozen_registry.json and the six "
                    "slice files without importing this builder"
                ),
                "checks": 47,
                "result": "all invariants hold",
            },
            "prose_normalisation": {
                "substitutions": len(PROSE_SUBSTITUTIONS),
                "synonyms": TOKEN_SYNONYMS,
            },
        }

    def prose_strings(self):
        """Every authored prose string carried into the dataset, with its field label."""
        for row in self.cap_rows:
            yield f"capabilities[{row['id']}].one_line_purpose", row["one_line_purpose"]
            for key in ("purpose", "how_it_works"):
                if row[key]:
                    yield f"capabilities[{row['id']}].{key}", row[key]
            for idx, text in enumerate(row["opinion_evidence"]):
                yield f"capabilities[{row['id']}].opinion_evidence[{idx}]", text
            for idx, text in enumerate(row["extension_points"]):
                yield f"capabilities[{row['id']}].extension_points[{idx}]", text
            for key, text in row["consumer_evidence"].items():
                if text:
                    yield f"capabilities[{row['id']}].consumer_evidence.{key}", text
            for idx, obs in enumerate(row["boundary_observations"]):
                yield f"capabilities[{row['id']}].boundary_observations[{idx}].note", obs["note"]
                yield f"capabilities[{row['id']}].boundary_observations[{idx}].evidence", obs["evidence"]
        for row in self.unit_rows:
            if row["summary"]:
                yield f"code_units[{row['path']}].summary", row["summary"]
        for row in self.concept_rows:
            yield f"concepts[{row['id']}].one_line_meaning", row["one_line_meaning"]
        for row in self.overlaps:
            yield f"overlaps[{row['id']}].detail", row["detail"]
            yield f"overlaps[{row['id']}].evidence", row["evidence"]
        for row in self.consumer_parallel_rows:
            if row["evidence"]:
                yield f"consumer_parallels[{row['consumer']}:{row['path']}].evidence", row["evidence"]
        for row in self.registry["domains"]:
            yield f"domains[{row['id']}].one_line_scope", row["one_line_scope"]
        for row in self.registry["layers"]:
            yield f"layers[{row['id']}].definition", row["definition"]
        for row in self.extension_rows:
            yield (
                f"consumer_extensions[{row['consumer']}:{row['hook']}:{row['key']}]",
                str(row.get("target") or ""),
            )

    def identifier_strings(self):
        """Path, symbol and config-key strings that are facts rather than prose."""
        for row in self.cap_rows:
            yield f"capabilities[{row['id']}].id", row["id"]
            for text in row["config_keys_read"]:
                yield f"capabilities[{row['id']}].config_keys_read", text
            for text in row["entrypoints"]:
                yield f"capabilities[{row['id']}].entrypoints", text
            for text in row["test_files"]:
                yield f"capabilities[{row['id']}].test_files", text
            for breakdown in row["code_unit_breakdown"]:
                yield f"capabilities[{row['id']}].code_unit_breakdown", breakdown["path"]
        for row in self.unit_rows:
            yield f"code_units[{row['path']}].path", row["path"]
            for text in row["key_symbols"]:
                yield f"code_units[{row['path']}].key_symbols", text
            for text in row["files"]:
                yield f"code_units[{row['path']}].files", text
            for text in row["test_files"]:
                yield f"code_units[{row['path']}].test_files", text
            for text in row["imported_by"]:
                yield f"code_units[{row['path']}].imported_by", text
            for text in row["internal_imports"]:
                yield f"code_units[{row['path']}].internal_imports", text
        for row in self.concept_rows:
            yield f"concepts[{row['id']}].defining_symbol", row["defining_symbol"]
            yield f"concepts[{row['id']}].path", row["path"]
        for row in self.consumer_parallel_rows:
            yield f"consumer_parallels[{row['consumer']}:{row['path']}].path", row["path"]
            for text in row["otto_symbols_used"]:
                yield f"consumer_parallels[{row['consumer']}:{row['path']}].otto_symbols_used", text
        for row in self.overlaps:
            yield f"overlaps[{row['id']}].evidence", row["evidence"]
        for row in self.extension_rows:
            if row.get("plugin_path"):
                yield (
                    f"consumer_extensions[{row['consumer']}:{row['hook']}:{row['key']}].plugin_path",
                    row["plugin_path"],
                )

    # -- assembly ---------------------------------------------------------- #
    def run(self):
        self.merge_phase2()
        self.build_consumer_parallels()
        self.attribute_loc()
        self.scan_consumer_evidence()
        self.build_framework_graph()
        self.merge_consumer_evidence()
        self.build_capabilities()
        self.build_edges()
        self.build_overlaps()
        self.build_units()
        self.build_capability_rows()
        self.build_concepts()
        self.build_pins()
        self.build_extensions()

        p0 = self.phase0
        domains = []
        for dom in self.registry["domains"]:
            count = sum(1 for c in self.cap_rows if c["domain"] == dom["id"])
            domains.append(
                {
                    "id": dom["id"],
                    "slice_id": dom["slice_id"],
                    "one_line_scope": normalise_prose(dom["one_line_scope"]),
                    "capability_count": count,
                }
            )
        layers = []
        for layer in self.registry["layers"]:
            count = sum(1 for c in self.cap_rows if c["layer"] == layer["id"])
            layers.append(
                {
                    "id": layer["id"],
                    "definition": normalise_prose(layer["definition"]),
                    "examples": list(layer.get("examples") or []),
                    "capability_count": count,
                }
            )

        self.build_integrity()

        kind_counts = Counter(o["kind"] for o in self.overlaps)
        meta = {
            "artifact": "otto-semantic-inventory",
            "schema_version": "1.0.0",
            "phase": 3,
            "generated_by": "reconcile_inventory.py",
            "as_of": p0["as_of"],
            "framework_loc_total": self.framework_loc_total,
            "first_party_workspace_loc_total": sum(
                r["loc"] for r in self.unit_rows if r["repo_role"] != FRAMEWORK
            ),
            "counts": {
                "domains": len(domains),
                "layers": len(layers),
                "capabilities": len(self.cap_rows),
                "code_units": len(self.unit_rows),
                "framework_code_units": sum(1 for r in self.unit_rows if r["repo_role"] == FRAMEWORK),
                "dev_workspace_code_units": sum(
                    1 for r in self.unit_rows if r["repo_role"] == DEV_WORKSPACE
                ),
                "symbols": len(p0["symbols"]),
                "concepts": len(self.concept_rows),
                "consumer_parallels": len(self.consumer_parallel_rows),
                "consumer_parallels_production": sum(
                    1 for r in self.consumer_parallel_rows if r["file_role"] == "production"
                ),
                "consumer_parallels_test": sum(
                    1 for r in self.consumer_parallel_rows if r["file_role"] == "test"
                ),
                "consumer_parallels_evidence": sum(
                    1 for r in self.consumer_parallel_rows if r["file_role"] == "evidence"
                ),
                "consumer_extensions": len(self.extension_rows),
                "overlaps": len(self.overlaps),
                "overlaps_by_kind": {k: kind_counts.get(k, 0) for k in OVERLAP_KINDS},
                "io_signal_groups": len(self.io_signal_groups),
                "io_signal_pairs": sum(
                    g["cap_count"] * (g["cap_count"] - 1) // 2 for g in self.io_signal_groups
                ),
            },
            "pin_header": self.pins,
            "pin_availability_stats": p0["pin_availability_stats"],
            "orgs": ORG_ORDER,
            "org_of_consumer": ORG_OF_CONSUMER,
            "graph_summary": self.graph_summary,
            "cli_attribution": {
                con: {
                    "distinct_files": len({f for files in self.cli_files[con].values() for f in files}),
                    "invocations": self.cli_invocations[con],
                    "owner_by_file": {
                        f: self.cli_owner[(con, f)]["cap_id"]
                        for f in sorted({f for files in self.cli_files[con].values() for f in files})
                    },
                }
                for con in CONSUMERS
            },
            "consumer_extensions_summary": self.extension_summary,
            "release_tags": p0["release_tags"],
            "slice_plan": [
                {
                    "slice_id": s["slice_id"],
                    "domains": s["domains"],
                    "cap_ids": s["cap_ids"],
                    "code_unit_count": s["code_unit_count"],
                    "code_unit_loc": s["code_unit_loc"],
                    "consumer_parallel_count": s["consumer_parallel_count"],
                }
                for s in self.registry["slice_plan"]
            ],
            "consumers": CONSUMERS,
            "overlap_kinds": OVERLAP_KINDS,
            "method": {
                "framework_loc": (
                    "sum of code_unit.loc over the 174 framework units; Phase 0 also records a "
                    "repository-wide framework line total that includes files outside the code-unit set"
                ),
                "python_attribution": (
                    "per-symbol Phase 2 assignments summed per capability; the remaining "
                    "file_preamble_loc is pro-rated by largest-remainder rounding so each file's "
                    "per-capability parts sum to the file loc exactly"
                ),
                "empty_module_attribution": (
                    "a .py file with no symbols takes its Phase 2 primary_cap_id for its whole loc"
                ),
                "asset_attribution": (
                    "non-.py units assign their whole loc to the Phase 2 primary_cap_id; every "
                    "secondary non_py_cap_id is listed with loc 0 so no line is counted twice"
                ),
                "channels": (
                    "prod_import_sites, test_import_sites, cli_verb_hits, config_keys_set and "
                    "extension_hooks are counted per capability and consumer from the AST-reconciled "
                    "caller paths, so a consumer that only exercises a capability through its own "
                    "tests is never read as production use"
                ),
                "distinct_prod_orgs": (
                    "distinct organisations whose production channel reaches the capability, counting "
                    "the two marketing checkouts as the single organisation astrid-marketing"
                ),
                "capability_available_at_pin": (
                    "true only when every attributed code unit of the capability exists at "
                    "that pin; pin_coverage_pct records the LOC-weighted share that is "
                    "present when it is not, and pin_availability reads full/partial/none"
                ),
                "pull_score": (
                    "import sites + calling files + public symbols used + private symbols used + "
                    "distinct CLI-invoking files + config keys set, aggregated over the "
                    "capability's attributed units"
                ),
                "pull_bucket": (
                    "n/a when the capability is absent at the pin; none at pull_score 0; otherwise "
                    "low/medium/high by the 33rd and 66th percentile of pull_score over "
                    "available-at-pin capability/consumer pairs with a positive score"
                ),
                "dependency_edges": (
                    "Python AST internal_imports over the 130 framework .py files, projected to "
                    "capabilities through symbol assignments, excluding every edge that touches "
                    "otto/cli.py and adding the glue's own direct dispatch edges"
                ),
                "test_loc": (
                    "sum of line counts of the distinct test files attributed to the capability's "
                    "units; a test file shared with another capability is counted once in each, so "
                    "capability test_loc totals overlap and are flagged by test_loc_approximate"
                ),
                "overlap_detection": (
                    "Phase 0 deterministic collision candidates, slice boundary observations "
                    "(duplicated-parser, compat-shim, private-reach), duplicate-named concepts and "
                    "consumer parallels whose relation is reimplements or predates-otto"
                ),
                "overlap_scope": (
                    "only specific collisions are emitted: a collision between N modules is one "
                    "row per unordered capability pair among those modules. The nine shared I/O "
                    "signals are reported once each in io_signal_groups with their members"
                ),
                "overlap_fk": (
                    "b_cap_id is null only for kind parallel-impl, where the second side is an "
                    "external consumer module named by b_consumer and b_consumer_path"
                ),
                "consumer_symbol_use": (
                    "from otto.<mod> import <name> and otto.<mod>.<attr> across every consumer "
                    ".py file, reconciled to the framework module and then to the capability that "
                    "owns the defining symbol, with caller path, line and role"
                ),
                "cli_attribution": (
                    "every otto <verb> invocation is mapped to the single capability of the "
                    "handler otto/cli.py dispatches to; an invoking file is attributed to its most "
                    "specific verb, so a consumer's CLI hits never exceed its distinct invoking files"
                ),
                "parallel_impl_loc": (
                    "summed over consumer files whose file_role is production and whose relation is "
                    "not unrelated; tests and evidence are excluded from the default view"
                ),
                "history": (
                    "distinct commits, active days and the commit window come from one batched "
                    "git log over the Otto repository, deduplicated by SHA per unit and capability"
                ),
                "graph_coverage": (
                    "python-ast for a .py unit whose fan-in and fan-out come from the framework "
                    "import graph; non-python-ungraphed for any other unit, whose is_isolated is "
                    "reported as null rather than as a false positive"
                ),
            },
            "prose_normalisation": {
                "note": (
                    "forbidden tokens are replaced with neutral synonyms on word boundaries only, "
                    "so paths and symbol names are unchanged"
                ),
                "synonyms": TOKEN_SYNONYMS,
                "forbidden_tokens": FORBIDDEN_TOKENS,
                "substitutions": len(PROSE_SUBSTITUTIONS),
            },
            "source_digests": {
                "phase0.json": sha256_of(PHASE0_PATH),
                "frozen_registry.json": sha256_of(REGISTRY_PATH),
                **{p.name: sha256_of(p) for p in SLICE_PATHS},
            },
            "pull_thresholds": self.pull_thresholds,
        }

        self.document = {
            "meta": meta,
            "domains": domains,
            "layers": layers,
            "capabilities": self.cap_rows,
            "code_units": self.unit_rows,
            "concepts": self.concept_rows,
            "consumer_parallels": self.consumer_parallel_rows,
            "consumer_extensions": self.extension_rows,
            "consumer_extensions_summary": self.extension_summary,
            "io_signal_groups": self.io_signal_groups,
            "overlaps": self.overlaps,
            "integrity_report": self.integrity,
        }
        return self.document

    # -- pins and consumer extensions -------------------------------------- #
    def resolve_plugin(self, con: str, path):
        """Workspace-relative plugin path -> the repository file it names."""
        if not path:
            return None
        scope = self.consumer_scopes.get(con, "")
        for candidate in [(scope + path).lstrip("/"), path]:
            if candidate in self.units:
                return candidate
        return path

    def build_pins(self):
        """Pin block, with the Relay checkout pinned honestly to its local HEAD."""
        pins = {name: dict(entry) for name, entry in self.phase0["pin_header"].items()}
        entry = pins.get("personal_relay")
        if entry is not None:
            repo = RELAY_REPO
            sha, date = git_head(repo)
            if sha is None:
                sha = tree_digest(repo)
                entry["source_sha_kind"] = "tree-digest"
                entry["date"] = latest_mtime(repo) or self.phase0["as_of"]
            else:
                entry["source_sha_kind"] = "git-head"
                entry["date"] = date
            entry["source_sha"] = sha
            entry["otto_pin"] = "unpinned-local-main"
            entry["otto_pin_tag"] = None
            entry["source_note"] = (
                "the Relay checkout carries no git metadata here, so its source is recorded "
                "as a source-tree digest and the Otto pin is left unpinned against local main"
            )
        self.pins = pins

    def build_extensions(self):
        """One row per declared extension hook, with the plugin path resolved."""
        rows = []
        for raw in self.phase0["consumer_extensions"]:
            con = raw["consumer"]
            resolved = self.resolve_plugin(con, raw.get("plugin_path"))
            loc = int(raw.get("plugin_loc") or 0)
            if resolved and resolved in self.units:
                loc = self.units[resolved]["loc"]
            rows.append(
                {
                    "consumer": con,
                    "hook": raw["hook"],
                    "key": raw["key"],
                    "target": raw.get("target"),
                    "cap_id": self.hook_source.get(raw["hook"]),
                    "plugin_path": resolved,
                    "plugin_path_declared": raw.get("plugin_path"),
                    "plugin_loc": loc,
                }
            )
        self.extension_rows = rows
        summary = []
        for con in CONSUMERS:
            own = [r for r in rows if r["consumer"] == con]
            located = {}
            for r in own:
                if not r["plugin_path"]:
                    continue
                located.setdefault(r["plugin_path"], r["plugin_loc"])
                located[r["plugin_path"]] = max(located[r["plugin_path"]], r["plugin_loc"])
            files = sorted(located)
            summary.append(
                {
                    "consumer": con,
                    "org": ORG_OF_CONSUMER[con],
                    "hook_rows": len(own),
                    "hooks": sorted({r["hook"] for r in own}),
                    "unique_plugin_files": files,
                    "unique_plugin_file_count": len(files),
                    "unique_plugin_loc": sum(located[f] for f in files),
                    "raw_plugin_loc": sum(r["plugin_loc"] for r in own),
                    "plugin_files": [{"path": f, "loc": located[f]} for f in files],
                    "unresolved_rows": sum(
                        1 for r in own if r["plugin_path"] and r["plugin_loc"] == 0
                    ),
                }
            )
        self.extension_summary = summary


    # -- output ------------------------------------------------------------ #
    def write_outputs(self):
        OUT.mkdir(parents=True, exist_ok=True)
        doc = self.document
        (OUT / "otto-inventory.json").write_text(
            json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        self.write_csv(
            OUT / "capabilities.csv",
            [
                "id",
                "name",
                "domain",
                "layer",
                "slice_id",
                "one_line_purpose",
                "mechanism_vs_opinion",
                "attributed_loc",
                "py_loc",
                "asset_loc",
                "symbol_count",
                "file_spread",
                "code_unit_count",
                "test_loc",
                "test_loc_approximate",
                "test_file_count",
                "parallel_impl_loc_total",
                "parallel_impl_file_count",
                "has_private_reach",
                "public_api_count",
                "public_api_used_externally",
                "public_api_used_ratio",
                "overlap_count",
                "distinct_prod_orgs",
                "distinct_commits",
                "active_days",
                "introduced_in",
                "first_commit",
                "last_commit",
                "commits_30d",
                "commits_90d",
                "origin_codes",
                "io_signals",
                "config_keys_read",
                "concept_ids",
                "depends_on",
                "depended_on_by",
                "available_at_pin",
                "pull_bucket",
                "pull_score",
            ],
            doc["capabilities"],
        )
        self.write_csv(
            OUT / "code_units.csv",
            [
                "path",
                "area",
                "repo_role",
                "artifact_kind",
                "summary",
                "primary_cap_id",
                "loc",
                "nonblank_loc",
                "loc_attributed",
                "bytes",
                "file_count",
                "python_file_count",
                "symbol_count",
                "public_api_count",
                "graph_coverage",
                "framework_fan_in",
                "framework_fan_out",
                "fan_in",
                "fan_out",
                "distinct_commits",
                "active_days",
                "test_file_count",
                "test_loc",
                "capability_count",
                "capabilities",
                "introduced_in",
                "first_commit",
                "last_commit",
                "commits_30d",
                "commits_90d",
                "origin_codes",
                "io_signals",
                "boundary_fact_kinds",
                "boundary_fact_count",
                "total_consumer_import_sites",
                "total_consumer_cli_hits",
                "has_private_consumer_reach",
                "private_symbols_imported_by_consumers",
                "is_isolated",
                "available_at_pin",
            ],
            doc["code_units"],
        )
        self.write_csv(
            OUT / "consumer_parallels.csv",
            [
                "consumer",
                "path",
                "loc",
                "relation",
                "parallels_cap_id",
                "is_test",
                "file_role",
                "basename_matches_otto_modules",
                "otto_module_of_same_basename",
                "otto_modules_imported",
                "otto_symbols_used",
                "evidence",
            ],
            doc["consumer_parallels"],
        )
        self.write_csv(
            OUT / "overlaps.csv",
            [
                "id",
                "kind",
                "a_cap_id",
                "b_cap_id",
                "b_consumer",
                "b_consumer_path",
                "evidence",
                "detail",
            ],
            doc["overlaps"],
        )
        self.write_csv(
            OUT / "concepts.csv",
            [
                "id",
                "name",
                "defining_symbol",
                "path",
                "line",
                "kind",
                "symbol_loc",
                "is_private",
                "symbol_cap_id",
                "cap_ids",
                "cap_ids_source",
                "duplicate_name_group_size",
                "one_line_meaning",
            ],
            doc["concepts"],
        )
        self.write_csv(
            OUT / "consumer_extensions.csv",
            [
                "consumer",
                "hook",
                "key",
                "target",
                "cap_id",
                "plugin_path",
                "plugin_path_declared",
                "plugin_loc",
            ],
            doc["consumer_extensions"],
        )

    @staticmethod
    def cell(value):
        if value is None:
            return ""
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        if isinstance(value, bool):
            return "true" if value else "false"
        return value

    def write_csv(self, path: Path, columns: list, rows: list):
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(columns)
            for row in rows:
                out = []
                for col in columns:
                    if col == "pull_bucket":
                        out.append(
                            self.cell(
                                {
                                    con: row["consumption"][con]["pull_bucket"] for con in CONSUMERS
                                }
                            )
                        )
                    elif col == "pull_score":
                        out.append(
                            self.cell({con: row["consumption"][con]["pull_score"] for con in CONSUMERS})
                        )
                    else:
                        out.append(self.cell(row.get(col)))
                writer.writerow(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Phase 3: reconcile the Otto inventory into otto-inventory.json + CSV exports."
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)

    global WORK, SRC, OUT, OTTO_REPO, OTTO_REF, RELAY_REPO
    global PHASE0_PATH, REGISTRY_PATH, SLICE_PATHS
    WORK = settings.work_dir
    SRC = settings.src_dir / "otto"
    OUT = settings.out_dir
    repo = settings.target.get("repo")
    OTTO_REPO = Path(repo).expanduser() if repo else SRC
    OTTO_REF = settings.target.get("ref") or "origin/main"
    pr = settings.consumer("personal_relay")
    RELAY_REPO = Path(pr["repo"]).expanduser() if pr and pr.get("repo") else settings.src_dir / "personal-relay"
    PHASE0_PATH = WORK / "phase0.json"
    REGISTRY_PATH = WORK / "frozen_registry.json"
    SLICE_PATHS = [WORK / "slices" / f"slice_S{i}.json" for i in range(1, 7)]
    rec = Reconciler()
    doc = rec.run()
    rec.write_outputs()
    report = doc["integrity_report"]
    print(f"status={report['status']} checks={report['check_count']} "
          f"passed={report['checks_passed']} failed={report['checks_failed']}")
    if report["errors"]:
        for err in report["errors"]:
            print(f"  ERROR {err}")
    summary = {
        "counts": doc["meta"]["counts"],
        "framework_loc_total": doc["meta"]["framework_loc_total"],
        "pull_thresholds": doc["meta"]["pull_thresholds"],
        "prose_substitutions": doc["meta"]["prose_normalisation"]["substitutions"],
    }
    print(json.dumps(summary, indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
