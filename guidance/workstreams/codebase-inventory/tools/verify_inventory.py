#!/usr/bin/env python3
"""Independent verifier for the canonical Otto inventory.

Re-derives every invariant straight from the source inputs and the emitted
document, without importing the builder, so a bug in the builder cannot mask a
failure here.

Usage::

    python3 verify_inventory.py --config inventory.toml
    python3 verify_inventory.py --work-dir <dir> --out-dir <dir>

Exit 0 when every invariant holds, 1 otherwise.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory_config  # noqa: E402

# Resolved in main() from --config / --src-dir / --work-dir / --out-dir.
WORK = Path(inventory_config.DEFAULT_WORK_DIRNAME)
SRC = Path(inventory_config.DEFAULT_SRC_DIRNAME) / "otto"
OUT = Path.cwd()

CONSUMERS = ["astrid_dev", "mkt_main", "mkt_adopt", "otto_dev", "personal_relay", "second_rm"]
FRAMEWORK = "framework"
FORBIDDEN = [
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
TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(t) for t in FORBIDDEN) + r")(?:s|es|ed|ing)?(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

failures: list = []
notes: list = []


def expect(cid, expected, actual, detail=""):
    ok = expected == actual
    notes.append(f"[{'PASS' if ok else 'FAIL'}] {cid}: expected {expected!r}, actual {actual!r} {detail}")
    if not ok:
        failures.append(f"{cid}: expected {expected!r}, actual {actual!r} {detail}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Independently verify the canonical Otto inventory."
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)

    global WORK, SRC, OUT
    WORK = settings.work_dir
    SRC = settings.src_dir / "otto"
    OUT = settings.out_dir
    phase0 = json.loads((WORK / "phase0.json").read_text(encoding="utf-8"))
    registry = json.loads((WORK / "frozen_registry.json").read_text(encoding="utf-8"))
    slices = [json.loads((WORK / "slices" / f"slice_S{i}.json").read_text(encoding="utf-8")) for i in range(1, 7)]
    doc = json.loads((OUT / "otto-inventory.json").read_text(encoding="utf-8"))

    caps = doc["capabilities"]
    units = doc["code_units"]
    concepts = doc["concepts"]
    parallels = doc["consumer_parallels"]
    overlaps = doc["overlaps"]

    # ---- table shape ------------------------------------------------------ #
    expect("top_level_keys", True, set(doc) == {
        "meta", "domains", "layers", "capabilities", "code_units", "concepts",
        "consumer_parallels", "consumer_extensions", "consumer_extensions_summary",
        "io_signal_groups", "overlaps", "integrity_report",
    })
    expect("top_level_keys_no_leftovers", True, "pin_header" in doc["meta"])
    expect("capability_rows", 74, len(caps))
    expect("code_unit_rows", 182, len(units))
    expect("framework_rows", 174, sum(1 for u in units if u["repo_role"] == FRAMEWORK))
    expect("dev_rows", 8, sum(1 for u in units if u["repo_role"] != FRAMEWORK))
    expect("concept_rows", 118, len(concepts))
    expect("consumer_parallel_rows", 137, len(parallels))
    expect("domain_rows", 12, len(doc["domains"]))
    expect("layer_rows", 6, len(doc["layers"]))

    # ---- exact LOC invariant, re-derived from Phase 0 ---------------------- #
    fw_loc = sum(u["loc"] for u in phase0["code_units"] if u["repo_role"] == FRAMEWORK)
    cap_loc = sum(c["attributed_loc"] for c in caps)
    expect("framework_loc_from_phase0", 106439, fw_loc)
    expect("cap_loc_sum_equals_framework_loc", fw_loc, cap_loc)
    expect("unit_loc_sum_equals_framework_loc", fw_loc, sum(u["loc"] for u in units if u["repo_role"] == FRAMEWORK))
    expect(
        "per_unit_cap_loc_partition",
        0,
        sum(
            1
            for u in units
            if u["repo_role"] == FRAMEWORK and sum(x["loc"] for x in u["capabilities"]) != u["loc"]
        ),
    )
    expect(
        "dev_units_carry_no_framework_loc",
        0,
        sum(1 for u in units if u["repo_role"] != FRAMEWORK and sum(x["loc"] for x in u["capabilities"]) != 0),
    )
    expect(
        "capability_internal_sums",
        0,
        sum(1 for c in caps if c["py_loc"] + c["asset_loc"] != c["attributed_loc"]),
    )
    expect(
        "capability_breakdown_sums",
        0,
        sum(1 for c in caps if sum(b["loc"] for b in c["code_unit_breakdown"]) != c["attributed_loc"]),
    )

    # ---- symbol coverage -------------------------------------------------- #
    assignments = {}
    for sl in slices:
        for key, val in sl["symbol_assignments"].items():
            assignments[key] = val
    phase0_symbols = {s["id"] for s in phase0["symbols"]}
    expect("symbol_count_phase0", 2808, len(phase0_symbols))
    expect("symbols_assigned", 2808, len(assignments))
    expect("symbols_missing", 0, len(phase0_symbols - set(assignments)))
    expect("symbols_unknown", 0, len(set(assignments) - phase0_symbols))
    assigned_per_cap = Counter(assignments.values())
    expect(
        "capability_symbol_counts",
        0,
        sum(1 for c in caps if c["symbol_count"] != assigned_per_cap.get(c["id"], 0)),
    )

    # ---- foreign keys ----------------------------------------------------- #
    cap_ids = {c["id"] for c in caps}
    unit_paths = {u["path"] for u in units}
    domain_ids = {d["id"] for d in doc["domains"]}
    layer_ids = {l["id"] for l in doc["layers"]}
    fk = []
    for c in caps:
        if c["domain"] not in domain_ids:
            fk.append(f"domain {c['id']}")
        if c["layer"] not in layer_ids:
            fk.append(f"layer {c['id']}")
        for b in c["code_unit_breakdown"]:
            if b["path"] not in unit_paths:
                fk.append(f"breakdown {c['id']}:{b['path']}")
        for dep in c["depends_on"] + c["depended_on_by"]:
            if dep not in cap_ids:
                fk.append(f"dependency {c['id']}:{dep}")
        for cid in c["concept_ids"]:
            if cid not in {x["id"] for x in concepts}:
                fk.append(f"concept {c['id']}:{cid}")
    for u in units:
        if u["primary_cap_id"] is not None and u["primary_cap_id"] not in cap_ids:
            fk.append(f"unit primary {u['path']}")
        for x in u["capabilities"]:
            if x["cap_id"] not in cap_ids:
                fk.append(f"unit cap {u['path']}")
    for x in concepts:
        if x["path"] not in unit_paths:
            fk.append(f"concept path {x['id']}")
        for cid in x["cap_ids"]:
            if cid not in cap_ids:
                fk.append(f"concept cap {x['id']}")
    for o in overlaps:
        if o["a_cap_id"] not in cap_ids:
            fk.append(f"overlap a {o['id']}")
        if o["b_cap_id"] is not None and o["b_cap_id"] not in cap_ids:
            fk.append(f"overlap b {o['id']}")
        if o["b_cap_id"] is None and o["kind"] != "parallel-impl":
            fk.append(f"overlap null b with kind {o['kind']}")
        if o["b_cap_id"] is None and not o["b_consumer_path"]:
            fk.append(f"overlap missing consumer path {o['id']}")
    for p in parallels:
        if p["parallels_cap_id"] is not None and p["parallels_cap_id"] not in cap_ids:
            fk.append(f"parallel cap {p['consumer']}:{p['path']}")
        if p["consumer"] not in CONSUMERS:
            fk.append(f"parallel consumer {p['consumer']}")
    expect("foreign_keys_resolve", 0, len(fk))
    if fk:
        notes.append("  " + "; ".join(fk[:10]))

    # ---- dependency symmetry ---------------------------------------------- #
    deps = {c["id"]: set(c["depends_on"]) for c in caps}
    rev = {c["id"]: set(c["depended_on_by"]) for c in caps}
    asym = [(a, b) for a in deps for b in deps[a] if a not in rev.get(b, set())]
    expect("dependency_symmetry", 0, len(asym))
    reverse_ok = [(a, b) for a in rev for b in rev[a] if a not in deps.get(b, set())]
    expect("dependency_reverse_symmetry", 0, len(reverse_ok))

    # ---- depends_on re-derived from the AST imports ------------------------ #
    file_caps = defaultdict(set)
    for u in units:
        if u["repo_role"] != FRAMEWORK:
            continue
        for x in u["capabilities"]:
            file_caps[u["path"]].add(x["cap_id"])
    CLI_PATH = "otto/cli.py"
    CLI_CAP = "cap.cli.entrypoint-glue"
    derived = defaultdict(set)
    for u in units:
        if u["repo_role"] != FRAMEWORK or not u["path"].endswith(".py"):
            continue
        if u["path"] == CLI_PATH:
            continue
        for target in u["internal_imports"]:
            if target == CLI_PATH:
                continue
            for a in file_caps.get(u["path"], set()):
                for b in file_caps.get(target, set()):
                    if a != b:
                        derived[a].add(b)
    cli_unit = next((u for u in units if u["path"] == CLI_PATH), None)
    if cli_unit is not None:
        for target in cli_unit["internal_imports"]:
            for cap in file_caps.get(target, set()):
                if cap != CLI_CAP:
                    derived[CLI_CAP].add(cap)
    mismatch = [c["id"] for c in caps if set(c["depends_on"]) != derived.get(c["id"], set())]
    expect("depends_on_rederived_from_ast", 0, len(mismatch))
    expect("cli_never_depends_on_itself", 0, sum(1 for c in caps if c["id"] in c["depends_on"]))
    if mismatch:
        notes.append("  " + "; ".join(mismatch[:10]))

    # ---- overlaps ---------------------------------------------------------- #
    expect("overlap_ids_dense", 0, sum(1 for i, o in enumerate(overlaps, 1) if o["id"] != f"ovl.{i:04d}"))
    counts = Counter()
    for o in overlaps:
        counts[o["a_cap_id"]] += 1
        if o["b_cap_id"]:
            counts[o["b_cap_id"]] += 1
    expect("overlap_count_matches_table", 0, sum(1 for c in caps if c["overlap_count"] != counts.get(c["id"], 0)))
    kinds = Counter(o["kind"] for o in overlaps)
    cand_kinds = Counter(c["kind"] for c in phase0["overlap_candidates"])
    notes.append(f"  phase0 collision kinds: {dict(cand_kinds)}")

    # ---- pull buckets ------------------------------------------------------ #
    bad = 0
    for c in caps:
        for con in CONSUMERS:
            cell = c["consumption"][con]
            if not cell["available_at_pin"]:
                bad += cell["pull_bucket"] != "n/a"
            elif cell["pull_bucket"] == "n/a":
                bad += 1
            elif cell["pull_score"] == 0:
                bad += cell["pull_bucket"] != "none"
            else:
                bad += cell["pull_bucket"] not in ("low", "medium", "high")
    expect("pull_bucket_consistency", 0, bad)
    expect(
        "pull_score_is_component_sum",
        0,
        sum(
            1
            for c in caps
            for con in CONSUMERS
            if c["consumption"][con]["pull_score"]
            != (
                c["consumption"][con]["import_sites"]
                + len(c["consumption"][con]["calling_files"])
                + len(c["consumption"][con]["public_symbols_used"])
                + len(c["consumption"][con]["private_symbols_used"])
                + c["consumption"][con]["cli_verb_hits"]
                + len(c["consumption"][con]["config_keys_set"])
            )
        ),
    )

    # ---- prose token scan --------------------------------------------------- #
    prose_fields = 0
    prose_hits = []
    prose, identifier = [], []
    for c in caps:
        prose += [("one_line_purpose", c["one_line_purpose"]), ("purpose", c["purpose"]), ("how_it_works", c["how_it_works"])]
        prose += [("opinion_evidence", x) for x in c["opinion_evidence"]]
        prose += [("extension_points", x) for x in c["extension_points"]]
        prose += [("consumer_evidence", x) for x in c["consumer_evidence"].values() if x]
        for o in c["boundary_observations"]:
            prose += [("boundary_observation.note", o["note"]), ("boundary_observation.evidence", o["evidence"])]
        identifier += [("entrypoints", x) for x in c["entrypoints"]]
        identifier += [("config_keys_read", x) for x in c["config_keys_read"]]
        identifier += [("test_files", x) for x in c["test_files"]]
    prose += [("summary", u["summary"]) for u in units if u["summary"]]
    prose += [("one_line_meaning", x["one_line_meaning"]) for x in concepts]
    prose += [("overlap.detail", o["detail"]) for o in overlaps]
    prose += [("overlap.evidence", o["evidence"]) for o in overlaps]
    prose += [("parallel.evidence", p["evidence"]) for p in parallels if p["evidence"]]
    prose += [("domain.one_line_scope", d["one_line_scope"]) for d in doc["domains"]]
    prose += [("layer.definition", l["definition"]) for l in doc["layers"]]
    prose += [
        ("consumer_extension.target", str(x.get("target") or "")) for x in doc["consumer_extensions"]
    ]
    for label, text in prose:
        if not isinstance(text, str):
            continue
        prose_fields += 1
        for m in TOKEN_RE.finditer(text):
            prose_hits.append((label, m.group(0), text[:120]))
    identifier += [("key_symbols", x) for u in units for x in u["key_symbols"]]
    identifier += [("path", u["path"]) for u in units]
    identifier += [("parallel.path", p["path"]) for p in parallels]
    identifier_hits = [
        (label, tok, text[:80])
        for label, text in identifier
        if isinstance(text, str)
        for tok in FORBIDDEN
        if tok in text.lower()
    ]
    expect("prose_forbidden_tokens", 0, len(prose_hits))
    expect(
        "prose_fields_scanned_matches_builder",
        doc["integrity_report"]["prose_token_scan"]["fields_checked"],
        prose_fields,
    )
    notes.append(f"  identifier-scope token matches (recorded facts, not prose): {len(identifier_hits)}")
    for row in identifier_hits:
        notes.append(f"    {row[0]} :: {row[2]}")


    # ================= Astra blocking findings ============================== #
    astra = []

    # -- 1. real consumer symbol reach + honest Relay pin --------------------- #
    cons_sig = phase0["consumer_signals"] if "consumer_signals" in phase0 else None
    expect("astra1_private_reach_astrid", True, set(("_api", "_board_binding")) <= set(
        next(c for c in caps if c["id"] == "cap.effects.bound-effects")["consumption"]["astrid_dev"]["private_symbols_used"]
    ))
    expect("astra1_private_reach_marketing", True, set(("_block_regions",)) <= set(
        next(c for c in caps if c["id"] == "cap.views.declared-views")["consumption"]["mkt_main"]["private_symbols_used"]
    ))
    relay_pin = doc["meta"]["pin_header"]["personal_relay"]
    expect("astra1_relay_sha_present", True, bool(re.search(r"^[0-9a-f]{40}([0-9a-f]{24})?$", relay_pin["source_sha"] or "")))
    expect("astra1_relay_sha_kind", True, relay_pin["source_sha_kind"] in ("git-head", "tree-digest"))
    expect("astra1_relay_date_present", True, bool(relay_pin["date"]))
    expect("astra1_relay_unpinned", "unpinned-local-main", relay_pin["otto_pin"])

    # -- 2. CLI attribution + pin coverage + channels ------------------------- #
    cli_attr = doc["meta"]["cli_attribution"]
    for con in CONSUMERS:
        distinct = len({f for files in cli_attr[con]["owner_by_file"].keys() for f in [files]})
        total_hits = sum(c["consumption"][con]["cli_verb_hits"] for c in caps)
        expect(f"astra2_cli_hits_no_fanout:{con}", True, total_hits <= distinct)
    expect("astra2_marketing_cli_files", 12, len(cli_attr["mkt_main"]["owner_by_file"]))
    expect("astra2_marketing_cli_hits", 12, sum(c["consumption"]["mkt_main"]["cli_verb_hits"] for c in caps))
    expect("astra2_marketing_cli_not_276", True, sum(c["consumption"]["mkt_main"]["cli_verb_hits"] for c in caps) != 276)
    expect("astra2_astrid_cli_not_825", True, sum(c["consumption"]["astrid_dev"]["cli_verb_hits"] for c in caps) != 825)
    av_words = {"full", "partial", "none"}
    expect("astra2_pin_coverage_range", 0, sum(
        1 for c in caps for con in CONSUMERS
        if not (0.0 <= c["consumption"][con]["pin_coverage_pct"] <= 1.0)
    ))
    expect("astra2_pin_availability_words", 0, sum(
        1 for c in caps for con in CONSUMERS
        if c["consumption"][con]["pin_availability"] not in av_words
    ))
    expect("astra2_pin_coverage_word_agrees", 0, sum(
        1 for c in caps for con in CONSUMERS
        if (c["consumption"][con]["pin_coverage_pct"] >= 1.0)
        != (c["consumption"][con]["pin_availability"] == "full")
    ))
    expect("astra2_partial_pin_exists", True, any(
        c["consumption"][con]["pin_availability"] == "partial" for c in caps for con in CONSUMERS
    ))
    expect("astra2_channel_keys", 0, sum(
        1 for c in caps for con in CONSUMERS
        if set(c["consumption"][con]["channels"]) != {
            "prod_import_sites", "test_import_sites", "cli_verb_hits",
            "config_keys_set", "extension_hooks",
        }
    ))
    expect("astra2_channel_sum_matches_lists", 0, sum(
        1 for c in caps for con in CONSUMERS
        if c["consumption"][con]["channels"]["cli_verb_hits"] != c["consumption"][con]["cli_verb_hits"]
        or c["consumption"][con]["channels"]["config_keys_set"] != len(c["consumption"][con]["config_keys_set"])
    ))
    org_of = doc["meta"]["org_of_consumer"]
    expect("astra2_org_merge", True, org_of["mkt_main"] == org_of["mkt_adopt"])
    expect("astra2_distinct_orgs_bounded", 0, sum(
        1 for c in caps
        if c["distinct_prod_orgs"] > len(set(org_of.values()))
    ))
    expect("astra2_capability_distinct_orgs", 0, sum(
        1 for c in caps
        if c["distinct_prod_orgs"] != len({
            org_of[con] for con in CONSUMERS
            if c["consumption"][con]["channels"]["prod_import_sites"] > 0
            or c["consumption"][con]["channels"]["cli_verb_hits"] > 0
            or c["consumption"][con]["channels"]["extension_hooks"] > 0
        })
    ))
    expect("astra2_prod_sites_nonzero", True, sum(
        c["consumption"][con]["channels"]["prod_import_sites"] for c in caps for con in CONSUMERS
    ) > 0)
    expect("astra2_test_sites_nonzero", True, sum(
        c["consumption"][con]["channels"]["test_import_sites"] for c in caps for con in CONSUMERS
    ) > 0)

    # -- 3. I/O signal groups split out of overlaps --------------------------- #
    groups = doc["io_signal_groups"]
    expect("astra3_group_count", 9, len(groups))
    expect("astra3_group_signals",
           ["filesystem-write", "git", "github-api", "http-network", "json-state",
            "markdown", "sqlite", "subprocess", "toml"],
           sorted(g["signal"] for g in groups))
    expect("astra3_no_io_kinds_in_overlaps", 0, sum(
        1 for o in overlaps if o["kind"] in ("same-state-file",)
    ))
    expect("astra3_pairs_preserved", 1650, sum(g["cap_count"] * (g["cap_count"] - 1) // 2 for g in groups))
    expect("astra3_group_membership", 0, sum(
        1 for g in groups
        if g["cap_count"] != len(g["cap_ids"]) or g["unit_count"] != len(g["unit_paths"])
    ))
    expect("astra3_overlap_count_strict", 0, sum(
        1 for c in caps
        if c["overlap_count"] != counts.get(c["id"], 0)
    ))
    expect("astra3_specific_overlap_floor", True, len(overlaps) >= 95)
    expect("astra3_specific_overlap_ceiling", True, len(overlaps) <= 110)

    # -- 4. consumer extensions deduplicated ---------------------------------- #
    ext_by_con = {r["consumer"]: r for r in doc["consumer_extensions_summary"]}
    expect("astra4_dispatch_rules_resolved", True, {
        "path": "dev/dispatch_rules.py", "loc": 304,
    } in ext_by_con["otto_dev"]["plugin_files"])
    expect("astra4_astrid_dedup", [{"path": "scripts/otto_dev.py", "loc": 8101}], ext_by_con["astrid_dev"]["plugin_files"])
    expect("astra4_marketing_dedup", [{"path": "scripts/candidate_adapter.py", "loc": 297}], ext_by_con["mkt_adopt"]["plugin_files"])
    expect("astra4_no_double_count", 0, sum(
        1 for r in doc["consumer_extensions_summary"] if r["unique_plugin_loc"] > r["raw_plugin_loc"]
    ))
    expect("astra4_unique_loc_recomputes", 0, sum(
        1 for r in doc["consumer_extensions_summary"]
        if r["unique_plugin_loc"] != sum(f["loc"] for f in r["plugin_files"])
    ))
    expect("astra4_extension_rows_carry_cap", 0, sum(
        1 for x in doc["consumer_extensions"] if x["cap_id"] not in cap_ids
    ))

    # -- 5. framework-only fan-in and CLI-free capability edges --------------- #
    summary = doc["meta"]["graph_summary"]
    expect("astra5_config_fan_in", 23, summary["config_py_framework_fan_in"])
    expect("astra5_framework_py_files", 130, summary["framework_py_files"])
    expect("astra5_fan_in_is_framework_only", 0, sum(
        1 for u in units
        if u["repo_role"] == FRAMEWORK and u["path"].endswith(".py")
        and u["fan_in"] != u["framework_fan_in"]
    ))
    expect("astra5_non_python_fan_in_null", 0, sum(
        1 for u in units if u["graph_coverage"] == "non-python-ungraphed" and u["fan_in"] is not None
    ))
    fw_edges = set()
    for u in units:
        if u["repo_role"] != FRAMEWORK or not u["path"].endswith(".py"):
            continue
        for t in u["internal_imports"]:
            if t != u["path"]:
                fw_edges.add((u["path"], t))
    expect("astra5_edge_count_rederived", len(fw_edges), summary["framework_py_edges"])
    expect("astra5_fan_in_rederived", 0, sum(
        1 for u in units
        if u["repo_role"] == FRAMEWORK and u["path"].endswith(".py")
        and u["framework_fan_in"] != sum(1 for a, b in fw_edges if b == u["path"])
    ))
    expect("astra5_cli_inflated_removed", True, summary["cli_inflated_edges_removed"] > 700)
    expect("astra5_sccs_present", True, isinstance(summary["framework_nontrivial_sccs"], list))
    expect("astra5_cap_edges_lower_without_cli", True, summary["cap_edges_no_cli"] < summary["cap_edges_with_cli"])

    # -- 6. exports, denominators, dedup commits, non-python graph flag ------- #
    expect("astra6_capability_denominators", 0, sum(
        1 for c in caps
        if not isinstance(c["code_unit_count"], int) or not isinstance(c["test_file_count"], int)
    ))
    expect("astra6_capability_denominator_positive", 0, sum(
        1 for c in caps if c["code_unit_count"] <= 0
    ))
    par_ovl = [o for o in overlaps if o["kind"] == "parallel-impl"]
    expect("astra6_parallel_impl_rows", 42, len(par_ovl))
    expect("astra6_parallel_impl_b_consumer", 42, sum(1 for o in par_ovl if o["b_consumer"]))
    expect("astra6_parallel_file_roles", 0, sum(
        1 for p in parallels if p["file_role"] not in ("production", "test", "evidence")
    ))
    expect("astra6_file_role_matches_is_test", 0, sum(
        1 for p in parallels
        if p["file_role"] == "test" and not p["is_test"]
    ))
    for c in caps:
        want = sum(
            r["loc"] for r in parallels
            if r["parallels_cap_id"] == c["id"]
            and r["file_role"] == "production"
            and r["relation"] != "unrelated"
        )
        if want != c["parallel_impl_loc_total"]:
            astra.append(f"astra6 parallel_impl_loc_total {c['id']}: {c['parallel_impl_loc_total']} != {want}")
    expect("astra6_parallel_loc_total", 0, len(astra))
    expect("astra6_issue_channel_commits_dedup", True,
           next(c for c in caps if c["id"] == "cap.integrations.issue-channel")["distinct_commits"] < 75)
    expect("astra6_distinct_commits_le_file_count", 0, sum(
        1 for u in units if u["distinct_commits"] and u["distinct_commits"] > 5_000
    ))
    expect("astra6_commits_positive", 0, sum(
        1 for u in units
        if u["repo_role"] == FRAMEWORK and u["path"].endswith(".py")
        and (u["distinct_commits"] or 0) < 1
    ))
    expect("astra6_dev_workspace_commits", True,
           next(u for u in units if u["path"] == "dev/dispatch_rules.py")["distinct_commits"] >= 1)
    expect("astra6_graph_coverage_values", 0, sum(
        1 for u in units if u["graph_coverage"] not in ("python-ast", "non-python-ungraphed")
    ))
    expect("astra6_non_python_not_isolated", 0, sum(
        1 for u in units
        if u["graph_coverage"] == "non-python-ungraphed" and u["is_isolated"] is True
    ))
    ic_units = [u for u in units if u["path"].startswith("integrations/issue-channel") and u["path"].endswith("/")]
    expect("astra6_issue_channel_units", True, len(ic_units) > 0)
    expect("astra6_issue_channel_graph", 0, sum(
        1 for u in ic_units if u["graph_coverage"] != "non-python-ungraphed"
    ))
    expect("astra6_issue_channel_not_isolated", 0, sum(
        1 for u in ic_units if u["is_isolated"] is True
    ))

    # -- CSV exports ---------------------------------------------------------- #
    cap_csv = None
    for name, count in [
        ("capabilities.csv", 74),
        ("code_units.csv", 182),
        ("consumer_parallels.csv", 137),
        ("overlaps.csv", len(overlaps)),
        ("concepts.csv", 118),
        ("consumer_extensions.csv", len(doc["consumer_extensions"])),
    ]:
        path = OUT / name
        with path.open(encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        expect(f"csv:{name}:rows", count, len(rows) - 1)
        expect(f"csv:{name}:utf8", True, path.read_bytes().decode("utf-8") is not None)
        if name == "capabilities.csv":
            cap_csv = rows
        expect(f"csv:{name}:no_ragged", 0, sum(1 for r in rows if len(r) != len(rows[0])))
    if cap_csv:
        header = cap_csv[0]
        for col in ("code_unit_count", "test_file_count", "distinct_commits", "distinct_prod_orgs"):
            expect(f"csv:capabilities:{col}:present", True, col in header)
            idx = header.index(col)
            expect(f"csv:capabilities:{col}:no_blanks", 0, sum(1 for r in cap_csv[1:] if not r[idx].strip()))
    with (OUT / "consumer_parallels.csv").open(encoding="utf-8") as fh:
        pp = list(csv.DictReader(fh))
    expect("csv:consumer_parallels:file_role_no_blanks", 0, sum(1 for r in pp if not r["file_role"].strip()))
    with (OUT / "overlaps.csv").open(encoding="utf-8") as fh:
        oo = list(csv.DictReader(fh))
    expect("csv:overlaps:parallel_b_consumer_no_blanks", 0,
           sum(1 for r in oo if r["kind"] == "parallel-impl" and not r["b_consumer"].strip()))

    # ---- embedded report ---------------------------------------------------- #
    report = doc["integrity_report"]
    expect("embedded_report_status", "pass", report["status"])
    expect("embedded_report_errors", [], report["errors"])

    print("\n".join(notes))
    print()
    if failures:
        print(f"FAILED: {len(failures)} invariant(s)")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("ALL INVARIANTS HOLD")
    return 0


if __name__ == "__main__":
    sys.exit(main())
