#!/usr/bin/env python3
"""Extra deterministic signals for the Otto codebase inventory.

Three independent signals, each grounded in read-only sources:

  1. literal_context_breakdown   - for every ``mixed`` / ``org-opinion`` capability,
     classify each concrete opinion / org-literal occurrence as runtime org-bleed,
     generalizable workflow default, legacy compat shim, or doc/example prose.
  2. astrid_dev_adapter_breakdown - AST grouping of the astrid-dev Otto adapters
     (otto_dev.py, task_dispatch.py, board_health.py) into functional sections,
     with exact LOC and the exact ``otto.*`` symbols each section touches.
  3. cochange_and_state_targets  - git co-change pairs without an import edge, plus
     modules that read vs write shared persisted-state targets.

Sources (all read-only; resolved from --config / --src-dir / --work-dir / --out-dir):
  <src-dir>/otto                          pinned framework source
  <src-dir>/astrid-dev/scripts            adapter scripts
  the target repo (config [target].repo)  git history
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory_config  # noqa: E402

# Resolved in main() from --config / --src-dir / --out-dir.
SNAP = Path(inventory_config.DEFAULT_SRC_DIRNAME)
DISPATCH = Path.cwd()
ASTRID_SCRIPTS = SNAP / "astrid-dev" / "scripts"
INV = Path.cwd() / "otto-inventory.json"
OUT = Path.cwd() / "extra-signals.json"


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def read_lines(path: Path):
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def resolve(path_str: str) -> Path | None:
    """Resolve a repo-relative path against the snapshot, then the dispatch tree."""
    for base in (SNAP / "otto", DISPATCH):
        candidate = base / path_str
        if candidate.is_file():
            return candidate
    return None


def framework_py_files() -> list[str]:
    """Framework (first-party) python paths, from the inventory's code_units.

    Test fixtures and test modules are dropped: the framework surface is the
    shipped package, scripts, deploy and non-test integrations.
    """
    inv = json.loads(INV.read_text())
    paths: set[str] = set()
    for unit in inv["code_units"]:
        if unit.get("repo_role") != "framework":
            continue
        for f in unit.get("files") or []:
            if not f.endswith(".py"):
                continue
            if "/tests/" in f or f.startswith("tests/"):
                continue
            if "/fixtures/" in f or f.startswith("fixtures/"):
                continue
            paths.add(f)
    return sorted(paths)


def docstring_lines(tree: ast.AST) -> set[int]:
    """Line numbers occupied by module/class/function docstrings."""
    occupied: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        body = getattr(node, "body", None)
        if not body:
            continue
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                and isinstance(first.value.value, str):
            start = first.lineno
            end = getattr(first, "end_lineno", start)
            occupied.update(range(start, end + 1))
    return occupied


# --------------------------------------------------------------------------- #
# Signal 1 - literal_context_breakdown
# --------------------------------------------------------------------------- #
ORG_TOKEN = re.compile(r"\b(astrid|banodoco|owner-computer)\b", re.IGNORECASE)
ORCH_TOKEN = re.compile(r"\borchestrator\b", re.IGNORECASE)
ORG_IN_STRING = re.compile(
    r"""['"][^'"]*\b(?:astrid|banodoco|owner-computer|orchestrator)\b[^'"]*['"]""",
    re.IGNORECASE,
)
COMPAT_TOKEN = re.compile(
    r"\b(alias|aliases|legacy|backwards?[\s\-_]?compat|compat|deprecated|renamed?|"
    r"older form|former name|previously|used to be)\b",
    re.IGNORECASE,
)
COMPAT_ARROW = re.compile(r"[A-Za-z_][\w.\-]*\s*(?:->|→|\u2192)\s*[A-Za-z_][\w.\-]*")
WORKFLOW_TOKEN = re.compile(
    r"\b(ttl|timeout|budget|limit|retention|expiry|expire[sd]?|default|maximum|minimum|"
    r"status|state|section|threshold|window|cap|interval|seconds|minutes|hours|days)\b",
    re.IGNORECASE,
)
ORG_RUNTIME_TOKENS = ("astrid", "banodoco", "owner-computer", "orchestrator")


def _is_doc_path(path: str) -> bool:
    low = path.lower()
    if low.endswith((".md", ".rst", ".txt")):
        return True
    if "/examples/" in low or low.startswith("examples/") or "/docs/" in low or low.startswith("docs/"):
        return True
    return False


def classify_occurrence(path: str, snippet: str, line_text: str, in_docstring: bool,
                        source: str) -> tuple[str, str]:
    """Return (category, rule) for one concrete opinion/literal occurrence."""
    text = " ".join(t for t in (snippet, line_text) if t)
    low = text.lower()
    stripped = (line_text or "").lstrip()

    # compat-shim: legacy aliases / backwards-compat mappings.
    if "deployer" in low and "dispatcher" in low:
        return "compat-shim", "deployer-to-dispatcher"
    if COMPAT_TOKEN.search(text) or COMPAT_ARROW.search(text):
        return "compat-shim", "compat-keyword"

    # doc-or-example: prose, comments, docstrings, doc / example files.
    if _is_doc_path(path):
        return "doc-or-example", "doc-path"
    if in_docstring:
        return "doc-or-example", "docstring"
    if stripped.startswith("#"):
        return "doc-or-example", "comment"
    words = text.split()
    if len(words) >= 6 and (text.rstrip().endswith(".") or " the " in low):
        return "doc-or-example", "prose"

    # runtime org-bleed: a hardcoded org name used as a live literal in code.
    # A bare ``orchestrator`` identifier (a role parameter) is a generalizable
    # workflow default, not org-bleed, so require the token to sit in a string.
    if ORG_IN_STRING.search(text):
        return "org-hardcode-runtime", "org-literal"
    if ORCH_TOKEN.search(text) or ORG_TOKEN.search(text):
        return "workflow-policy-default", "role-identifier"
    # generalizable workflow default.
    if WORKFLOW_TOKEN.search(text):
        return "workflow-policy-default", "workflow-token"
    return "workflow-policy-default", "default"


def _opinion_occurrences(cap: dict) -> list[dict]:
    """Occurrences drawn from opinion_evidence + boundary_observations."""
    occs = []
    for entry in cap.get("opinion_evidence") or []:
        # format: "path:line — \"code\""
        m = re.match(r"^(?P<path>[^\s:]+):(?P<line>\d+)\s*[—\-]\s*(?P<code>.*)$", entry)
        if m:
            occs.append({"source": "opinion_evidence", "path": m.group("path"),
                         "line": int(m.group("line")), "code": m.group("code")})
        else:
            occs.append({"source": "opinion_evidence", "path": None, "line": None, "code": entry})
    for b in cap.get("boundary_observations") or []:
        if b.get("kind") not in {"hardcoded-org-literal", "compat-shim"}:
            continue
        ev = b.get("evidence", "")
        m = re.match(r"^(?P<path>[^\s:]+):(?P<line>\d+)", ev)
        occs.append({"source": f"boundary:{b.get('kind')}",
                     "path": m.group("path") if m else None,
                     "line": int(m.group("line")) if m else None,
                     "code": b.get("note", "")})
    return occs


def _docstring_map(py_path: Path) -> set[int]:
    try:
        tree = ast.parse(py_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return set()
    return docstring_lines(tree)


def signal_literal_context_breakdown(caps: list[dict]) -> dict:
    targets = [c for c in caps if c.get("mechanism_vs_opinion") in ("mixed", "org-opinion")]
    per_cap = []
    category_totals = Counter()
    runtime_bleed_caps = []
    workflow_only_caps = []
    for cap in targets:
        cap_cat = Counter()
        cap_rules = Counter()
        occurrences = []
        seen: set[tuple] = set()

        # (a) explicit opinion/boundary occurrences
        for occ in _opinion_occurrences(cap):
            line_text = ""
            in_doc = False
            if occ["path"] and occ["line"]:
                resolved = resolve(occ["path"])
                if resolved is not None:
                    lines = read_lines(resolved)
                    if 1 <= occ["line"] <= len(lines):
                        line_text = lines[occ["line"] - 1]
                    if resolved.suffix == ".py":
                        in_doc = occ["line"] in _docstring_map(resolved)
            cat, rule = classify_occurrence(occ["path"] or "", occ["code"], line_text, in_doc, occ["source"])
            key = (occ["path"], occ["line"], occ["code"][:80])
            if key in seen:
                continue
            seen.add(key)
            cap_cat[cat] += 1
            cap_rules[rule] += 1
            occurrences.append({"source": occ["source"], "path": occ["path"], "line": occ["line"],
                                "category": cat, "rule": rule, "code": occ["code"][:160]})

        # (b) scan the capability's primary .py files for org literals
        for unit_path in cap.get("primary_units") or []:
            if not unit_path.endswith(".py"):
                continue
            resolved = resolve(unit_path)
            if resolved is None:
                continue
            dmap = _docstring_map(resolved)
            for i, line in enumerate(read_lines(resolved), 1):
                if not (ORG_TOKEN.search(line) or ORCH_TOKEN.search(line)):
                    continue
                is_comment = line.lstrip().startswith("#")
                in_doc = i in dmap
                if is_comment or in_doc:
                    cat, rule = "doc-or-example", ("comment" if is_comment else "docstring")
                elif ORG_IN_STRING.search(line):
                    cat, rule = "org-hardcode-runtime", "org-literal-scan"
                else:
                    cat, rule = "workflow-policy-default", "role-identifier-scan"
                key = (unit_path, i, line.strip()[:80])
                if key in seen:
                    continue
                seen.add(key)
                cap_cat[cat] += 1
                cap_rules[rule] += 1
                occurrences.append({"source": "scan", "path": unit_path, "line": i,
                                    "category": cat, "rule": rule, "code": line.strip()[:160]})

        runtime = cap_cat["org-hardcode-runtime"]
        workflow = cap_cat["workflow-policy-default"]
        compat = cap_cat["compat-shim"]
        docs = cap_cat["doc-or-example"]
        if runtime:
            runtime_bleed_caps.append(cap["id"])
        elif workflow and not runtime:
            workflow_only_caps.append(cap["id"])
        for k, v in cap_cat.items():
            category_totals[k] += v
        per_cap.append({
            "id": cap["id"], "name": cap["name"],
            "mechanism_vs_opinion": cap["mechanism_vs_opinion"],
            "domain": cap.get("domain"), "layer": cap.get("layer"),
            "occurrence_count": sum(cap_cat.values()),
            "counts": {k: cap_cat[k] for k in
                       ("org-hardcode-runtime", "workflow-policy-default", "compat-shim", "doc-or-example")},
            "rules": dict(cap_rules),
            "verdict": ("runtime-org-bleed" if runtime else
                        "compat-shim" if compat and not workflow and not runtime else
                        "workflow-defaults-only" if workflow else
                        "docs-or-examples-only" if docs else "no-signal"),
            "runtime_org_bleed": runtime,
            "occurrences": occurrences,
        })

    per_cap.sort(key=lambda c: (-c["counts"]["org-hardcode-runtime"], -c["occurrence_count"]))
    return {
        "capabilities_examined": len(targets),
        "category_totals": {k: category_totals[k] for k in
                            ("org-hardcode-runtime", "workflow-policy-default", "compat-shim", "doc-or-example")},
        "runtime_org_bleed_capability_count": len(runtime_bleed_caps),
        "workflow_defaults_only_capability_count": len(workflow_only_caps),
        "runtime_org_bleed_capabilities": runtime_bleed_caps,
        "workflow_defaults_only_capabilities": workflow_only_caps,
        "per_capability": per_cap,
    }


# --------------------------------------------------------------------------- #
# Signal 2 - astrid_dev_adapter_breakdown
# --------------------------------------------------------------------------- #
OTTO_IMPORT = re.compile(r"^\s*(?:from\s+(otto[\w.]*)\s+import\s+(.+)|import\s+(otto[\w.]*))")


_NON_MODULE_OTTO = re.compile(r"\.(toml|json|ya?ml|md|txt|py|cfg|ini|lock)$", re.IGNORECASE)


def _otto_symbols_in_source(src: str, start_line: int, end_line: int, top_tree: ast.AST) -> list[str]:
    """Exact ``otto.*`` symbols referenced between two lines (imports + attributes).

    Filename-like tokens (``otto.toml``, ``otto.json``) are not module symbols
    and are dropped.
    """
    symbols: set[str] = set()
    seg = "\n".join(src.splitlines()[start_line - 1:end_line])
    for m in re.finditer(r"from\s+(otto[\w.]*)\s+import\s+([^\n(]+)", seg):
        module = m.group(1)
        for name in m.group(2).split(","):
            name = name.strip().split(" as ")[0].strip()
            if name and name != "(":
                symbols.add(f"{module}.{name}")
    for m in re.finditer(r"\b(otto(?:\.[A-Za-z_]\w*)+)", seg):
        token = m.group(1)
        if not _NON_MODULE_OTTO.search(token):
            symbols.add(token)
    return sorted(symbols)


def _assign_sections(entries: list[dict], sections: list[tuple[str, object]]) -> None:
    """Assign each def/class entry to the first matching section predicate."""
    for e in entries:
        e["section"] = "other-helpers"
        for label, pred in sections:
            if pred(e["name"]):
                e["section"] = label
                break


def _section_summary(entries: list[dict], src: str, total_lines: int) -> list[dict]:
    by_section: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_section[e["section"]].append(e)
    ordered = []
    for label in sorted(by_section, key=lambda k: min(x["lineno"] for x in by_section[k])):
        items = sorted(by_section[label], key=lambda x: x["lineno"])
        loc = sum(x["loc"] for x in items)
        otto_syms: set[str] = set()
        for x in items:
            otto_syms.update(_otto_symbols_in_source(src, x["lineno"], x["end_lineno"], None))
        ordered.append({
            "section": label,
            "symbol_count": len(items),
            "loc": loc,
            "line_span": [items[0]["lineno"], max(x["end_lineno"] for x in items)],
            "otto_imports": sorted(otto_syms),
            "members_sample": [x["name"] for x in items[:12]],
        })
    return ordered


def _adapter_file(path: Path, sections: list[tuple[str, object]]) -> dict:
    src = path.read_text(encoding="utf-8", errors="replace")
    lines = src.splitlines()
    tree = ast.parse(src)
    entries = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            entries.append({
                "name": node.name,
                "lineno": node.lineno,
                "end_lineno": getattr(node, "end_lineno", node.lineno),
                "loc": getattr(node, "end_lineno", node.lineno) - node.lineno + 1,
                "kind": "class" if isinstance(node, ast.ClassDef) else "function",
            })
    _assign_sections(entries, sections)
    module_otto = sorted({m.group(1) if m.group(1) else m.group(3)
                          for m in (OTTO_IMPORT.match(l) for l in lines) if m})
    # module-level otto imports exactly
    top_imports: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("otto"):
            for alias in node.names:
                top_imports.add(f"{node.module}.{alias.name}")
    return {
        "file": path.name,
        "total_loc": len(lines),
        "top_level_definition_count": len(entries),
        "module_level_otto_imports": sorted(top_imports),
        "sections": _section_summary(entries, src, len(lines)),
        "definitions": entries,
    }


def _otto_dev_sections() -> list[tuple[str, object]]:
    def has(*subs):
        return lambda n: any(s in n for s in subs)

    return [
        ("record-loaders-and-collector",
         lambda n: n in {"load_dev_records", "load_dev_pipeline", "_collect_delivery",
                         "_line", "_section_lines", "_goal_locations"}),
        ("checks-registration", lambda n: n == "register_dev_checks"),
        ("views-registration", lambda n: n == "register_dev_views"),
        ("transition-declarations",
         lambda n: n in {"register_dev_transitions", "_dev_transitions", "_dev_link_guard", "_dev_agent_rule"}),
        ("readiness-and-planning",
         lambda n: n.startswith(("_dev_readiness", "_dev_ready", "_dev_plan_", "_dev_new", "_dev_catalog",
                                 "_dev_carried_marker", "_dev_parse_finding", "_dev_format_finding",
                                 "_dev_expand_ranges", "_dev_slug_free", "_dev_maximum", "_dev_review_budget"))),
        ("dependency-checks",
         lambda n: n.startswith(("_dev_dependency", "_dev_legacy", "_dev_merged_closure",
                                 "_dev_proof_only_dependency", "_dev_earlier_boards", "_dev_marker_post",
                                 "_dev_landed_dependency", "_dev_records_landed_dependency"))),
        ("board-io",
         lambda n: n.startswith(("_dev_api", "_dev_board", "_dev_post", "_dev_comment", "_dev_message",
                                 "_dev_parse_message", "_dev_pages", "_dev_concurrently", "_dev_prefetch",
                                 "_dev_read_once", "_dev_reads_once", "_dev_same_post", "_dev_verdict_post",
                                 "_dev_edit_comment", "_dev_linked_comment", "_dev_message_link",
                                 "_dev_board_run", "_dev_section", "_dev_token", "_dev_context"))),
        ("role-and-holder",
         lambda n: n.startswith(("_dev_role", "_dev_dispatcher", "_dev_orchestrator", "_dev_holder",
                                 "_dev_reservation", "_dev_lane", "_dev_direct", "_dev_named",
                                 "_dev_release_leads", "_dev_account", "_dev_release_holder",
                                 "_dev_release_role", "_dev_released_holder", "_dev_actor_args",
                                 "_dev_claim_args", "_dev_card_args", "_dev_name_has_role",
                                 "_dev_task_branch_names", "_dev_names_task_branch", "_dev_holder_states",
                                 "_dev_push_repositories", "_dev_branch_push"))),
        ("claim-transition",
         lambda n: n.startswith(("_dev_claim", "_dev_task_claim", "_dev_unclaimed", "_dev_card_answer",
                                 "_dev_admission", "_dev_admissions", "_dev_corrects_start",
                                 "_dev_start_ack", "_dev_authorized_continuation", "_dev_carried_release",
                                 "_dev_later_release", "_dev_done_cards", "_dev_resolved_elsewhere",
                                 "_dev_recorded_wait", "_dev_unoffered", "_dev_posted_by"))),
        ("release-transition",
         lambda n: n.startswith(("_dev_release", "_dev_task_release", "_dev_carried", "_dev_branch",
                                 "_dev_git", "_dev_remote_tip", "_dev_ancestor", "_dev_issue_comment",
                                 "_dev_worker_ready", "_dev_author", "_dev_merge_repository"))),
        ("close-transition",
         lambda n: n.startswith(("_dev_close", "_dev_task_close", "_dev_scratch", "_dev_landing",
                                 "_dev_direct_main", "_dev_prior_landing", "_dev_one_line",
                                 "_dev_closer_mailbox", "_dev_merged_post"))),
        ("accept-transition",
         lambda n: n.startswith(("_dev_accept", "_dev_task_accept", "_dev_known_red", "_dev_run_failures",
                                 "_dev_job_log", "_dev_proof_child", "_dev_problem", "_dev_push_hint",
                                 "_dev_git_push_ref", "_dev_orchestrators_at", "_dev_exact_green_run"))),
        ("review-transition",
         lambda n: n.startswith(("_dev_review", "_dev_verdict", "_dev_submit", "_dev_document_file",
                                 "_dev_recorded_finding", "_dev_finding", "_dev_marked_link",
                                 "_dev_shared_verdict", "_dev_dispatcher_relay", "_dev_review_row"))),
        ("move-and-complete-transition",
         lambda n: n.startswith(("_dev_move", "_dev_complete", "_dev_release_cut", "_dev_cut_contains",
                                 "_dev_plan_merged_into_release", "_dev_plan_landing",
                                 "_dev_plan_contained_in_release", "_dev_verified_review_record"))),
        ("misc-helpers",
         lambda n: n.startswith(("_dev_", "_Dev"))),
    ]


def _task_dispatch_sections() -> list[tuple[str, object]]:
    def has(*subs):
        return lambda n: any(s in n for s in subs)

    return [
        ("job-model-and-routing",
         lambda n: n in {"Job", "card_timeout", "managed_routes", "route_binding", "transport", "lane_of",
                         "check_routes", "context", "plan_dispatcher", "plan_dispatched", "dispatch_brief",
                         "board_orchestrators"}),
        ("landing-and-direct",
         lambda n: n.startswith(("direct_", "pack_pr"))),
        ("card-spec-and-venue",
         lambda n: n in {"brief_text", "venue_values", "pack_pr_venues", "plain_venues", "venue_fix",
                         "card_spec", "grant_paths", "other_repositories", "scope_text", "named_repositories",
                         "card_text", "names_repository", "unpinned_pack_repositories", "pin_record",
                         "no_repository_fix", "card_repositories", "card_paths"}),
        ("claims-and-permits",
         lambda n: n.startswith(("check_claims", "check_grant", "ready_grant", "dispatcher_claim",
                                 "proof_part", "repository_proof", "labelled_repositories", "card_specs",
                                 "reservation", "check_holder", "acknowledge", "check_permit", "validate_permit",
                                 "permit_cards", "authorize_refresh", "clean_forward", "prove_current",
                                 "proof_authority", "check_managed_receipt", "proof_step")),
         ),
        ("runner-lifecycle",
         lambda n: n.startswith(("holder_result", "run_one", "prior_work", "run_child", "scope",
                                 "dispatch_mode", "inspect_scope", "preview_handoffs", "queue",
                                 "reserved_starts", "runner_state", "dead_runner", "stranded_runners",
                                 "recoverable", "release_dead_worktree", "recover_runners", "waiting_native",
                                 "admissions", "free_window", "ember_route", "remote_base",
                                 "upstream_landings", "check_upstream", "prepare", "start_point"))),
        ("receipts-and-ledger",
         lambda n: n.startswith(("receipt_path", "holder_row", "attempt_rows", "never_started",
                                 "spent_deliveries", "child_store", "receipt_ledger", "refus", "reason",
                                 "relay", "native_reply", "landing_title", "landing_card", "plan_tasks",
                                 "card_route"))),
        ("git-branch-helpers",
         lambda n: n.startswith(("retained", "reaches", "fork_point", "remote_task_tip", "retry_number",
                                 "reserved_start", "retry_fork", "command", "current", "refresh_count",
                                 "refreshed", "current_or_refresh", "fast_forward", "claim",
                                 "open_progress_pr", "progress_pr", "accept_product", "unacted",
                                 "integrate_ready", "overlaps"))),
        ("proof-jobs",
         lambda n: n.startswith(("resume_proof", "proof_job", "trailer_node_ids", "junit_node_ids",
                                 "check_proof_results", "check_proven_selectors", "bind_proof", "bind_step",
                                 "bind_reviewed"))),
        ("state-persistence",
         lambda n: n.startswith(("state_json", "receipts", "pass_record", "detached_passes", "record_lock",
                                 "naming", "kept", "binding_path", "read_binding", "written_binding",
                                 "bound_row"))),
        ("tick-and-cli",
         lambda n: n in {"tick", "prepared", "_positive_int", "detach", "main"}),
    ]


def _board_health_sections() -> list[tuple[str, object]]:
    def has(*subs):
        return lambda n: any(s in n for s in subs)

    return [
        ("models-and-parse",
         lambda n: n in {"Post", "Finding", "Context", "parse"}),
        ("release-briefs-and-sessions",
         lambda n: n.startswith(("_release_briefs", "_brief_lines", "stopped_managers", "dispatchers",
                                 "duty_sessions", "_duty_name", "slot_roles"))),
        ("proof-acceptance",
         lambda n: n.startswith(("_proof_answer", "_proof_card_marker", "_answered", "_superseded",
                                 "_ended", "known_cards", "_cards_named", "accepted_cards", "_cards_ended",
                                 "_proof_accepted", "merged_without_accept"))),
        ("flags-routes-malformed",
         lambda n: n.startswith(("quiet", "_addressed_to_lead", "unanswered", "load",
                                 "_machine_reservation_receipt", "flags_line", "routes", "closed_line",
                                 "_malformed", "malformed_header"))),
        ("plan-rows-and-silence",
         lambda n: n.startswith(("plan_rows", "included_plans", "moved_dependency", "silence"))),
        ("output-and-cli",
         lambda n: n in {"_done", "_ticked", "output", "no_output", "run", "health_boards", "collect",
                         "release_number", "lead_names", "render", "main"}),
    ]


def signal_astrid_dev_adapter_breakdown() -> dict:
    files = {
        "otto_dev.py": _adapter_file(ASTRID_SCRIPTS / "otto_dev.py", _otto_dev_sections()),
        "task_dispatch.py": _adapter_file(ASTRID_SCRIPTS / "task_dispatch.py", _task_dispatch_sections()),
        "board_health.py": _adapter_file(ASTRID_SCRIPTS / "board_health.py", _board_health_sections()),
    }
    return {
        "total_loc": sum(f["total_loc"] for f in files.values()),
        "files": {
            name: {
                "file": f["file"],
                "total_loc": f["total_loc"],
                "top_level_definition_count": f["top_level_definition_count"],
                "module_level_otto_imports": f["module_level_otto_imports"],
                "sections": f["sections"],
            }
            for name, f in files.items()
        },
    }


# --------------------------------------------------------------------------- #
# Signal 3 - cochange_and_state_targets
# --------------------------------------------------------------------------- #
def _git_ref_sha(ref: str) -> str:
    proc = subprocess.run(["git", "-C", str(DISPATCH), "rev-parse", ref],
                          capture_output=True, text=True)
    return proc.stdout.strip()


def _is_shallow() -> bool:
    return (DISPATCH / ".git" / "shallow").exists()


def _deepest_origin_ref() -> tuple[str, str, int]:
    """The origin ref with the most reachable commits (guards against a shallow main)."""
    proc = subprocess.run(["git", "-C", str(DISPATCH), "for-each-ref",
                           "--format=%(refname) %(objectname)", "refs/remotes/origin"],
                          capture_output=True, text=True)
    best = ("origin/main", _git_ref_sha("origin/main"), 0)
    for line in proc.stdout.splitlines():
        try:
            ref, sha = line.split()
        except ValueError:
            continue
        n = int(subprocess.run(["git", "-C", str(DISPATCH), "rev-list", "--count", sha],
                               capture_output=True, text=True).stdout.strip() or 0)
        if n > best[2]:
            best = (ref, sha, n)
    return best


def _parse_cochange(ref: str, files: set[str]) -> list[dict]:
    """One batched git log pass -> per-commit changed python file sets."""
    proc = subprocess.run(
        ["git", "-C", str(DISPATCH), "log", ref, "--name-only", "--no-renames",
         "--format=%x01%H%x02%ci%x02%s", "--no-merges"],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git log failed: {proc.stderr[:400]}")
    commits = []
    cur = None
    for raw in proc.stdout.splitlines():
        if raw.startswith("\x01"):
            if cur is not None:
                commits.append(cur)
            parts = raw[1:].split("\x02")
            cur = {"sha": parts[0], "date": parts[1] if len(parts) > 1 else "",
                   "subject": parts[2] if len(parts) > 2 else "", "files": []}
        elif raw.strip() and cur is not None:
            if raw in files:
                cur["files"].append(raw)
    if cur is not None:
        commits.append(cur)
    return [c for c in commits if c["files"]]


def _dotted(path: str) -> str:
    mod = path[:-3].replace("/", ".")
    if mod.endswith(".__init__"):
        mod = mod[: -len(".__init__")]
    return mod


def _import_edges(framework: list[str]) -> set[tuple[str, str]]:
    """Direct python import edges between framework modules (exact module targets)."""
    module_of = {p: _dotted(p) for p in framework}
    by_mod = {m: p for p, m in module_of.items()}
    edges: set[tuple[str, str]] = set()
    for p in framework:
        resolved = resolve(p)
        if resolved is None:
            continue
        dotted = module_of[p]
        # For a package __init__ the containing package is the module itself;
        # for a plain module it is its parent package.
        pkg = dotted if p.endswith("__init__.py") else dotted.rsplit(".", 1)[0]
        try:
            tree = ast.parse(resolved.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            continue
        targets: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    targets.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    parts = pkg.split(".") if pkg else []
                    base_parts = parts[: len(parts) - node.level + 1] if node.level <= len(parts) else []
                    base = ".".join(base_parts + ([node.module] if node.module else []))
                else:
                    base = node.module or ""
                if base:
                    targets.add(base)
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    targets.add(f"{base}.{alias.name}" if base else alias.name)
        for target in targets:
            hit = by_mod.get(target)
            if hit is not None and hit != p:
                edges.add((p, hit))
    return edges


def repo_py_files() -> list[str]:
    """Every git-tracked python file in the framework repo (incl. tests).

    In this inventory the otto repository is the *framework* (``repo_role ==
    "framework"``); the others are consumer repos. So the framework's python
    surface is the whole repo, excluding generated caches and build output.
    """
    proc = subprocess.run(["git", "-C", str(DISPATCH), "ls-files", "*.py"],
                          capture_output=True, text=True)
    files = [f for f in proc.stdout.splitlines() if f.strip()]
    return sorted(f for f in files
                  if "__pycache__" not in f and not f.startswith("build/"))


def _cochange_for_ref(ref: str, sha: str, universe: list[str],
                      edges: set[tuple[str, str]]) -> dict:
    uniset = set(universe)
    commits = _parse_cochange(ref, uniset)
    # commits touching <=20 framework python files (guards against broad sweeps)
    kept = [c for c in commits if len(c["files"]) <= 20]
    pair_commits: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for c in kept:
        files = sorted(set(c["files"]))
        for i in range(len(files)):
            for j in range(i + 1, len(files)):
                pair_commits[(files[i], files[j])].append(
                    {"sha": c["sha"], "date": c["date"], "subject": c["subject"]})

    def has_edge(a, b):
        return (a, b) in edges or (b, a) in edges

    def kind(p):
        head = p.split("/")[-1]
        return "test" if (p.startswith("tests/") or "/tests/" in p or head.startswith("test_")) else "source"

    all_non_import = [(a, b, cs) for (a, b), cs in pair_commits.items() if not has_edge(a, b)]
    thresholds = {str(th): sum(1 for _, _, cs in all_non_import if len(cs) >= th)
                  for th in (4, 3, 2, 1)}
    def entry(a, b, cs):
        return {
            "a": a, "b": b, "commits": len(cs),
            "a_kind": kind(a), "b_kind": kind(b),
            "sample_subjects": [c["subject"][:140] for c in cs[:4]],
            "sample_shas": [c["sha"][:12] for c in cs[:4]],
        }

    pairs = [entry(a, b, cs) for a, b, cs in all_non_import if len(cs) >= 2]
    pairs.sort(key=lambda x: (-x["commits"], x["a"], x["b"]))
    source_pairs = [entry(a, b, cs) for a, b, cs in all_non_import
                    if len(cs) >= 2 and kind(a) == "source" and kind(b) == "source"]
    source_pairs.sort(key=lambda x: (-x["commits"], x["a"], x["b"]))
    return {
        "ref": ref,
        "ref_sha": sha,
        "commits_scanned": len(commits),
        "commits_touching_le_20_py": len(kept),
        "non_import_pairs_by_threshold": thresholds,
        "non_import_cochange_pairs_ge4": thresholds["4"],
        "top_pairs": pairs[:40],
        "source_only_top_pairs": source_pairs[:40],
    }


def signal_cochange_and_state(framework: list[str]) -> dict:
    universe = repo_py_files()
    edges = _import_edges(universe)
    primary_ref = "origin/main"
    primary_sha = _git_ref_sha(primary_ref)
    primary = _cochange_for_ref(primary_ref, primary_sha, universe, edges)
    result = {
        "universe": "all python files tracked in the otto framework repo (incl. tests)",
        "framework_py_files": len(universe),
        "import_edge_count": len(edges),
        "checkout_is_shallow": _is_shallow(),
        "primary_history": primary,
    }
    # A shallow fetch can truncate origin/main; recover depth from the deepest
    # origin ref so the co-change signal is not lost to a partial clone.
    if _is_shallow() and primary["commits_scanned"] < 500:
        ref, sha, count = _deepest_origin_ref()
        if ref != primary_ref and count > primary["commits_scanned"]:
            deep = _cochange_for_ref(ref, sha, universe, edges)
            deep["note"] = ("origin/main is shallow-truncated in this checkout; this "
                            "deep-history basis restores coverage")
            result["deep_history"] = deep
    return result


STATE_TARGETS = [
    ("otto.toml", re.compile(r"otto\.toml")),
    ("slots.json", re.compile(r"slots\.json")),
    ("health.json", re.compile(r"health\.json")),
    ("model-routing.yaml", re.compile(r"model-routing\.yaml")),
    ("model-allocation.yaml", re.compile(r"model-allocation\.yaml")),
    ("tasks.md", re.compile(r"\btasks\.md")),
    ("plan.md", re.compile(r"\bplan\.md")),
    ("inputs.md", re.compile(r"\binputs\.md")),
    (".generated/skills", re.compile(r"\.generated[/\\]skills|generated[/\\]skills")),
    ("~/.otto/", re.compile(r"~/\.otto|\.otto[/\\]")),
    ("relay-authority", re.compile(r"relay[-_]authority")),
    ("ledger", re.compile(r"\bledger\b")),
    ("watermark", re.compile(r"watermark")),
    ("journal", re.compile(r"\bjournal\b")),
    ("checkpoint", re.compile(r"checkpoint")),
]
WRITE_HINT = re.compile(r"write_text|write_bytes|\.write\(|json\.dump|yaml\.(safe_)?dump|"
                        r"\bdump\b|open\([^)]*['\"][wa]|\.touch\(|mkdir|\.replace\(|unlink|rmtree|"
                        r"\bsave\b|dump_json|write_json|write_yaml|append")
READ_HINT = re.compile(r"read_text|read_bytes|\.read\(|json\.load|yaml\.(safe_)?load|"
                       r"open\([^)]*['\"]r|\bload\b|exists\(|glob\(|rglob\(|iterdir|"
                       r"load_json|read_yaml|parse")


ASSIGN_HINT = re.compile(r"=\s*(?:Path|str)?\(?[\"'f]|[\"'][^\"']*\":")


def signal_state_targets(framework: list[str]) -> dict:
    """Modules that read, write, or merely define each shared persisted-state target."""
    data = {name: {"read": defaultdict(list), "write": defaultdict(list), "mention": defaultdict(list)}
            for name, _ in STATE_TARGETS}
    for p in framework:
        resolved = resolve(p)
        if resolved is None:
            continue
        lines = read_lines(resolved)
        for i, line in enumerate(lines, 1):
            for name, pat in STATE_TARGETS:
                if not pat.search(line):
                    continue
                # A small forward window captures the read/write verbs that
                # follow an assignment of the target path to a local.
                window = " ".join(lines[i - 1:i + 5])
                writer = bool(WRITE_HINT.search(window))
                reader = bool(READ_HINT.search(window))
                entry = {"line": i, "code": line.strip()[:120]}
                if writer:
                    data[name]["write"][p].append(entry)
                if reader:
                    data[name]["read"][p].append(entry)
                if not writer and not reader:
                    data[name]["mention"][p].append(entry)
    out = []
    for name, _ in STATE_TARGETS:
        readers = sorted(data[name]["read"])
        writers = sorted(data[name]["write"])
        mentions = sorted(data[name]["mention"])
        if not (readers or writers or mentions):
            continue
        out.append({
            "target": name,
            "reader_modules": readers,
            "writer_modules": writers,
            "mention_modules": mentions,
            "reader_count": len(readers),
            "writer_count": len(writers),
            "mention_count": len(mentions),
            "multi_writer": len(writers) > 1,
            "sample_writes": {m: v[:2] for m, v in list(data[name]["write"].items())[:4]},
        })
    out.sort(key=lambda x: (-x["writer_count"], -x["reader_count"], x["target"]))
    return {
        "targets_examined": len(STATE_TARGETS),
        "targets_found": len(out),
        "multi_writer_targets": [t["target"] for t in out if t["multi_writer"]],
        "targets": out,
    }


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract extra deterministic signals for the Otto codebase inventory."
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)

    global SNAP, DISPATCH, ASTRID_SCRIPTS, INV, OUT
    SNAP = settings.src_dir
    repo = settings.target.get("repo")
    DISPATCH = Path(repo).expanduser() if repo else settings.src_dir / "otto"
    ASTRID_SCRIPTS = SNAP / "astrid-dev" / "scripts"
    INV = settings.out_dir / "otto-inventory.json"
    OUT = settings.out_dir / "extra-signals.json"
    inv = json.loads(INV.read_text())
    caps = inv["capabilities"]
    framework = framework_py_files()

    result = {
        "artifact": "extra-deterministic-signals",
        "schema_version": 1,
        "generated_by": "extract_extra_signals.py",
        "sources": {
            "inventory": str(INV),
            "framework_snapshot": str(SNAP / "otto"),
            "astrid_dev_scripts": str(ASTRID_SCRIPTS),
            "git_history": str(DISPATCH),
        },
        "signals": {},
    }

    result["signals"]["literal_context_breakdown"] = signal_literal_context_breakdown(caps)
    result["signals"]["astrid_dev_adapter_breakdown"] = signal_astrid_dev_adapter_breakdown()
    cochange = signal_cochange_and_state(framework)
    cochange["state_targets"] = signal_state_targets(framework)
    result["signals"]["cochange_and_state_targets"] = cochange

    OUT.write_text(json.dumps(result, indent=2) + "\n")
    print(f"wrote {OUT}")

    # concise console summary
    s1 = result["signals"]["literal_context_breakdown"]
    print(f"[S1] {s1['capabilities_examined']} caps; totals={s1['category_totals']}; "
          f"runtime-bleed caps={s1['runtime_org_bleed_capability_count']}; "
          f"workflow-only caps={s1['workflow_defaults_only_capability_count']}")
    s2 = result["signals"]["astrid_dev_adapter_breakdown"]
    for name, f in s2["files"].items():
        print(f"[S2] {name}: {f['total_loc']} LOC, {f['top_level_definition_count']} defs, "
              f"{len(f['sections'])} sections, otto imports={len(f['module_level_otto_imports'])}")
    s3 = result["signals"]["cochange_and_state_targets"]
    ph = s3["primary_history"]
    print(f"[S3a] universe={s3['framework_py_files']} py files; shallow={s3['checkout_is_shallow']}; "
          f"origin/main={ph['ref_sha'][:12]} commits={ph['commits_scanned']} "
          f"pairs_by_threshold={ph['non_import_pairs_by_threshold']}")
    if "deep_history" in s3:
        dh = s3["deep_history"]
        print(f"[S3a'] deep={dh['ref']} commits={dh['commits_scanned']} "
              f"pairs_by_threshold={dh['non_import_pairs_by_threshold']}")
    st = s3["state_targets"]
    print(f"[S3b] targets={st['targets_found']}; multi-writer={st['multi_writer_targets']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
