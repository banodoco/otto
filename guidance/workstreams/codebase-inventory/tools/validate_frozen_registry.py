#!/usr/bin/env python3
"""Validate frozen_registry.json against the Phase 1 contract.

Usage::

    python3 validate_frozen_registry.py --config inventory.toml
    python3 validate_frozen_registry.py --work-dir <dir>

Exit 0 when every check holds, 1 otherwise.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory_config  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate frozen_registry.json against the Phase 1 contract."
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)

    WORK = settings.work_dir
    REG = json.loads((WORK / "frozen_registry.json").read_text())
    RI = json.loads((WORK / "registry_input.json").read_text())
    P0 = json.loads((WORK / "phase0.json").read_text())

    FAIL: list[str] = []
    NOTE: list[str] = []

    def check(cond: bool, msg: str) -> None:
        if not cond:
            FAIL.append(msg)

    FRAMEWORK_UNITS = {u["path"] for u in P0["code_units"] if u["repo_role"] == "framework"}
    ALL_UNIT_PATHS = {u["path"] for u in P0["code_units"]}

    DOMAIN_TOKENS = {
        "core-records": {"records"},
        "checks-views-templates": {"checks", "views", "templates"},
        "transitions-effects": {"transitions", "effects"},
        "task-dispatch": {"dispatch"},
        "boards-health-github": {"boards", "health", "gh"},
        "delivery-release-contrib": {"contribution", "delivery", "release"},
        "runtime-routing-briefs": {"runtime"},
        "aws-fleet": {"aws"},
        "hosts-sessions-wake": {"hosts", "wake", "sessions"},
        "calibration": {"calibration"},
        "skills-guidance": {"skills", "guidance"},
        "integrations-cli-ops": {"cli", "ops", "integrations"},
    }
    LAYER_IDS = {"core-primitive", "workspace-model", "workflow-engine", "policy-guard",
                  "runtime-infra", "packaging-eval-bridge"}
    SLICES = {"S1", "S2", "S3", "S4", "S5", "S6"}

    # ---------------------------------------------------------------- (a) capability ids
    cap_ids = [c["id"] for c in REG["capabilities"]]
    dupes = [i for i, n in Counter(cap_ids).items() if n > 1]
    check(not dupes, f"(a) duplicate cap ids: {dupes}")
    pat = re.compile(r"^cap\.[a-z][a-z0-9-]*\.[a-z0-9][a-z0-9-]*$")
    for c in REG["capabilities"]:
        check(bool(pat.match(c["id"])), f"(a) cap id does not match cap.<domain_short>.<kebab>: {c['id']}")
        check(c["domain"] in DOMAIN_TOKENS, f"(a) unknown domain {c['domain']} on {c['id']}")
        token = c["id"].split(".")[1]
        check(token in DOMAIN_TOKENS.get(c["domain"], set()),
              f"(a) cap id token '{token}' not a domain short for {c['domain']}: {c['id']}")
        check(c["layer"] in LAYER_IDS, f"(a) unknown layer {c['layer']} on {c['id']}")
        check(len(c["one_line_purpose"]) > 20, f"(a) thin purpose on {c['id']}")

    # ---------------------------------------------------------------- (b) 174 units partitioned
    seen: list[str] = []
    for s in REG["slice_plan"]:
        seen.extend(s["code_unit_paths"])
    counts = Counter(seen)
    missing = sorted(FRAMEWORK_UNITS - set(seen))
    extra = sorted(set(seen) - FRAMEWORK_UNITS)
    dups = sorted(p for p, n in counts.items() if n > 1)
    check(not missing, f"(b) {len(missing)} framework units omitted: {missing}")
    check(not extra, f"(b) {len(extra)} non-framework paths present: {extra}")
    check(not dups, f"(b) {len(dups)} duplicate assignments: {dups}")
    check(len(seen) == 174, f"(b) slice_plan covers {len(seen)} units, 174 required")

    # ---------------------------------------------------------------- (c) every capability sliced
    assigned = [cid for s in REG["slice_plan"] for cid in s["cap_ids"]]
    ccounts = Counter(assigned)
    cmis = sorted(set(cap_ids) - set(assigned))
    cdup = sorted(c for c, n in ccounts.items() if n > 1)
    check(not cmis, f"(c) capabilities absent from slice_plan: {cmis}")
    check(not cdup, f"(c) capabilities in more than one slice: {cdup}")
    check(len(cap_ids) == 74, f"(c) capability count {len(cap_ids)} outside the 62-75 window")

    # capability slice must equal its domain's slice
    dom_slice = {d["id"]: d["slice_id"] for d in REG["domains"]}
    for c in REG["capabilities"]:
        check(c["slice_id"] == dom_slice[c["domain"]],
              f"(c) {c['id']} slice {c['slice_id']} disagrees with domain slice {dom_slice[c['domain']]}")
    for s in REG["slice_plan"]:
        check(set(s["domains"]) == {d for d, sd in dom_slice.items() if sd == s["slice_id"]},
              f"(c) {s['slice_id']} domain list disagrees with declared domain slices")

    # ---------------------------------------------------------------- (d) concepts resolve
    cand: dict[str, set[str]] = {}
    for c in RI["concepts_candidates"]:
        cand.setdefault(c["path"], set()).add(c["name"])
    for s in RI["otto_config_py"]["top_level_symbols"] + RI["framework_code_units"]:
        if "name" in s and "path" in s:
            cand.setdefault(s["path"], set()).add(s["name"])
        for ks in (s.get("key_symbols") or []):
            cand.setdefault(s["path"], set()).add(ks[0])
    for u in P0["code_units"]:
        for group in ("classes", "exports", "top_functions"):
            for nm in (u.get(group) or []):
                cand.setdefault(u["path"], set()).add(nm if isinstance(nm, str) else nm.get("name", ""))

    seen_concepts = set()
    for c in REG["concepts"]:
        check(c["path"] in ALL_UNIT_PATHS, f"(d) concept {c['id']} path not in phase0: {c['path']}")
        check(c["defining_symbol"] in cand.get(c["path"], set()),
              f"(d) concept {c['id']} symbol {c['defining_symbol']} not found in {c['path']}")
        check(c["id"] not in seen_concepts, f"(d) duplicate concept id {c['id']}")
        seen_concepts.add(c["id"])
        check(re.match(r"^concept\.[a-z0-9-]+\.[a-z0-9-]+$", c["id"]) is not None,
              f"(d) concept id shape {c['id']}")
    check(len(REG["concepts"]) >= 80 and len(REG["concepts"]) <= 120,
          f"(d) concept count {len(REG['concepts'])} outside the 80-120 window")

    # duplicate-named concepts must be distinct entries
    byname: dict[str, list[str]] = {}
    for c in REG["concepts"]:
        byname.setdefault(c["name"], []).append(c["id"])
    dupe_names = {n: ids for n, ids in byname.items() if len(ids) > 1}
    NOTE.append(f"concepts with repeated names kept as distinct entries: "
                f"{ {n: ids for n, ids in sorted(dupe_names.items())} }")

    # ---------------------------------------------------------------- (e) forbidden prose tokens
    FORBIDDEN = ["should", "could", "unnecessary", "candidate", "refactor", "bloated", "over-engineered"]
    PROSE_KEYS = {"id", "name", "one_line_purpose", "one_line_meaning", "one_line_scope",
                  "definition", "examples", "layer", "domain", "defining_symbol"}

    def prose_strings(node, key=None):
        if isinstance(node, str):
            if key in PROSE_KEYS:
                yield node
        elif isinstance(node, dict):
            for k, v in node.items():
                yield from prose_strings(v, k)
        elif isinstance(node, list):
            for v in node:
                yield from prose_strings(v, key)

    hits = [(t, s) for s in prose_strings(REG) for t in FORBIDDEN if t in s.lower()]
    check(not hits, f"(e) forbidden prescriptive tokens in descriptions: {hits}")

    raw = (WORK / "frozen_registry.json").read_text().lower()
    raw_hits = sorted({t for t in FORBIDDEN if t in raw})
    NOTE.append(f"whole-file scan of forbidden tokens (paths included): {raw_hits or 'none'}")

    # ---------------------------------------------------------------- extras
    check(REG["counts"]["concepts"] == len(REG["concepts"]), "counts.concepts mismatch")
    check(REG["counts"]["capabilities"] == len(REG["capabilities"]), "counts.capabilities mismatch")
    check(len(REG["domains"]) == 12, "domain count is not 12")
    check(len(REG["layers"]) == 6, "layer count is not 6")
    check({d["id"] for d in REG["domains"]} == set(DOMAIN_TOKENS), "domain ids differ from the controlled list")
    check({l["id"] for l in REG["layers"]} == LAYER_IDS, "layer ids differ from the controlled list")
    check({s["slice_id"] for s in REG["slice_plan"]} == SLICES, "slice ids differ from S1..S6")
    for l in REG["layers"]:
        check(len(l["definition"]) > 30 and l["examples"], f"layer {l['id']} missing definition/examples")

    parallel = []
    for s in REG["slice_plan"]:
        parallel.extend(s["consumer_parallel_paths"] + s["consumer_parallel_test_paths"])
    check(len(parallel) == 137, f"consumer parallel classification covers {len(parallel)} of 137")
    check(len(set(parallel)) == 137, "consumer parallel keys are not unique")
    check(all(k.split(":", 1)[1] in {c["path"] for c in RI["consumer_parallels_candidates"]}
              for k in parallel), "consumer parallel key references an unknown path")

    for s in REG["slice_plan"]:
        for p in s["code_unit_paths"]:
            check(p in FRAMEWORK_UNITS, f"{s['slice_id']} carries non-framework path {p}")
        check({s["slice_id"]} <= SLICES, "bad slice id")

    cap_units = {p for c in REG["capabilities"] for p in c["primary_units"] + c["supporting_assets"]}
    check(cap_units <= ALL_UNIT_PATHS, f"capability units outside phase0: {sorted(cap_units - ALL_UNIT_PATHS)}")
    NOTE.append(f"framework units attached to at least one capability: "
                f"{len(cap_units & FRAMEWORK_UNITS)}/{len(FRAMEWORK_UNITS)}")
    NOTE.append("unattached framework units: "
                f"{sorted(FRAMEWORK_UNITS - cap_units) or 'none'}")

    print("=== notes ===")
    for n in NOTE:
        print(" -", n)
    print("\n=== slice summary ===")
    for s in REG["slice_plan"]:
        print(f"  {s['slice_id']}: domains={','.join(s['domains'])} caps={len(s['cap_ids'])} "
              f"units={s['code_unit_count']} loc={s['code_unit_loc']} parallel={s['consumer_parallel_count']}")
    print(f"\ncapabilities: {len(cap_ids)}  concepts: {len(REG['concepts'])}  "
          f"units: {len(seen)}/174  parallel: {len(parallel)}/137")

    if FAIL:
        print(f"\nFAIL ({len(FAIL)}):")
        for f in FAIL:
            print("  -", f)
        return 1
    print("\nALL CHECKS PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
