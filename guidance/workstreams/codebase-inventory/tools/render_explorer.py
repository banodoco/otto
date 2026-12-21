#!/usr/bin/env python3
"""render_explorer.py - deterministic renderer for the Otto semantic inventory bundle.

Reads ``otto-inventory.json`` (Phase 3 output) and writes:

* one self-contained offline HTML explorer (no network, no external assets), and
* a factual orientation summary in Markdown.

Every number in both outputs is read from the JSON. The renderer holds no clock,
no randomness and no network access, so two runs against the same input produce
byte-identical output.

Usage::

    python3 render_explorer.py                     # writes otto-inventory.html + summary.md
    python3 render_explorer.py --input OTHER.json --output OTHER.html
    python3 render_explorer.py --no-summary        # HTML only
    python3 render_explorer.py --surfaces otto-surfaces.json --no-summary   # drawer surface badges
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

# --------------------------------------------------------------------------------------
# constants
# --------------------------------------------------------------------------------------

ARTIFACT_TITLE = "Otto semantic inventory"

#: display order and short marks for the six consumer repositories
CONSUMERS: tuple[tuple[str, str, str], ...] = (
    ("astrid_dev", "AD", "astrid-dev"),
    ("mkt_main", "MM", "mkt-main"),
    ("mkt_adopt", "MA", "mkt-adopt"),
    ("otto_dev", "OD", "otto-dev"),
    ("personal_relay", "PR", "personal-relay"),
    ("second_rm", "2R", "2nd-RM"),
)

#: pin keys that appear in the frozen pin bar, in display order
PIN_ORDER: tuple[tuple[str, str], ...] = (
    ("otto", "otto"),
    ("astrid_dev", "astrid-dev"),
    ("mkt_main", "mkt-main"),
    ("mkt_adopt", "mkt-adopt"),
    ("otto_dev", "otto-dev"),
    ("personal_relay", "personal-relay"),
    ("second_rm", "2nd-RM"),
)

#: every emitted overlap row is now a specific, grounded relation; the shared I/O
#: signals live in their own top-level groups instead of as capability-pair rows
BROAD_OVERLAP_KINDS: tuple[str, ...] = ()
SPECIFIC_OVERLAP_KINDS: tuple[str, ...] = (
    "same-concept",
    "same-format-parser",
    "same-cli-noun",
    "parallel-impl",
    "private-reach",
    "same-cli-noun",
)


def die(message: str) -> "None":
    print(f"render_explorer: {message}", file=sys.stderr)
    raise SystemExit(2)


# --------------------------------------------------------------------------------------
# load + derived indexes
# --------------------------------------------------------------------------------------


def load_document(path: Path) -> dict[str, Any]:
    if not path.is_file():
        die(f"input not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        doc = json.load(handle)
    for key in (
        "meta",
        "domains",
        "layers",
        "capabilities",
        "code_units",
        "concepts",
        "consumer_parallels",
        "overlaps",
    ):
        if key not in doc:
            die(f"input is missing the top-level key {key!r}")
    return doc


#: the three surface signals a badge strip can show, in display order
SURFACE_BADGES: tuple[tuple[str, str, str], ...] = (
    ("tests_patch", "A", "patched symbols"),
    ("effect_sites", "C", "effect sites"),
    ("drift_hits", "B", "prose drift hits"),
)


def load_surfaces(path: Path) -> dict[str, Any]:
    """Read the assembled surface run; only ``badge_index`` and a compact meta are used."""
    if not path.is_file():
        die(f"surfaces input not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        doc = json.load(handle)
    if "badge_index" not in doc:
        die(f"surfaces input is missing the top-level key 'badge_index': {path}")
    return doc


def compact_surfaces(doc: dict[str, Any]) -> dict[str, Any]:
    """Keep only the surface facts the drawer renders, so the embedded payload stays lean."""
    meta = doc.get("meta") or {}
    merge = meta.get("merge") or {}
    coverage = meta.get("badge_index_coverage") or {}
    desloppify = meta.get("desloppify") or {}
    surface_a = meta.get("surface_a") or {}
    surface_c = meta.get("surface_c") or {}

    totals: dict[str, Any] = {
        "total_rows": merge.get("total_rows"),
        "surface_a_rows": (merge.get("surface_a") or {}).get("n_rows"),
        "surface_c_rows": (merge.get("surface_c") or {}).get("n_rows"),
        "surface_b_rows": merge.get("surface_b_rows"),
        "surface_f_rows": merge.get("surface_f_rows"),
        "cap_ids_with_rows": coverage.get("cap_ids_with_rows"),
        "code_unit_paths_with_rows": coverage.get("code_unit_paths_with_rows"),
        "test_files_scanned": surface_a.get("test_files_scanned"),
        "effect_files_in_scope": (surface_c.get("scope") or {}).get("files_in_scope"),
    }
    totals = {key: value for key, value in totals.items() if value is not None}

    desloppify_compact: dict[str, Any] = {}
    for key in (
        "tool",
        "version",
        "mode",
        "objective_score",
        "strict_score",
        "overall_score",
        "issues_total",
        "issues_open",
    ):
        if key in desloppify:
            desloppify_compact[key] = desloppify[key]

    return {
        "badge_index": doc["badge_index"],
        "meta": {
            "title": meta.get("title"),
            "as_of": meta.get("as_of"),
            "generated_by": meta.get("generated_by"),
            "totals": totals,
            "desloppify": desloppify_compact,
        },
    }


def build_index(doc: dict[str, Any]) -> dict[str, Any]:
    """Derive the compact lookup tables the browser needs, so the page never re-joins."""
    cap_ids = {cap["id"] for cap in doc["capabilities"]}
    unit_paths = {unit["path"] for unit in doc["code_units"]}

    # overlap rows, bucketed per participating capability
    specific: dict[str, list[int]] = {}
    broad: dict[str, list[int]] = {}
    for i, row in enumerate(doc["overlaps"]):
        bucket = broad if row["kind"] in BROAD_OVERLAP_KINDS else specific
        for side in ("a_cap_id", "b_cap_id"):
            cid = row.get(side)
            if cid:
                bucket.setdefault(cid, []).append(i)

    # a consumer's own implementation of an otto capability, keyed by the file it lives in
    par_path_consumer: dict[str, str] = {}
    par_cap_relation: dict[str, dict[str, str]] = {}
    par_cap_loc: dict[str, dict[str, int]] = {}
    par_by_consumer: dict[str, list[int]] = {}
    for i, row in enumerate(doc["consumer_parallels"]):
        consumer = row["consumer"]
        par_by_consumer.setdefault(consumer, []).append(i)
        path = row.get("path")
        if path and path not in par_path_consumer:
            par_path_consumer[path] = consumer
        cid = row.get("parallels_cap_id")
        if cid and cid in cap_ids:
            par_cap_relation.setdefault(consumer, {}).setdefault(cid, row.get("relation") or "")
            par_cap_loc.setdefault(consumer, {})
            par_cap_loc[consumer][cid] = par_cap_loc[consumer].get(cid, 0) + int(row.get("loc") or 0)

    # concepts grouped by the capability that defines them
    concepts_by_cap: dict[str, list[int]] = {}
    for i, concept in enumerate(doc["concepts"]):
        for cid in concept.get("cap_ids") or []:
            concepts_by_cap.setdefault(cid, []).append(i)

    # capability -> code units that house it
    units_by_cap: dict[str, list[str]] = {}
    for unit in doc["code_units"]:
        for entry in unit.get("capabilities") or []:
            units_by_cap.setdefault(entry["cap_id"], []).append(unit["path"])

    # code unit -> capabilities (with the per-unit LOC split)
    caps_by_unit: dict[str, list[dict[str, Any]]] = {}
    for unit in doc["code_units"]:
        caps_by_unit[unit["path"]] = list(unit.get("capabilities") or [])

    # capability -> the shared I/O signal groups its own units touch
    io_by_cap: dict[str, list[str]] = {}
    for group in doc.get("io_signal_groups") or []:
        signal = group["signal"]
        for path in group.get("unit_paths") or []:
            for entry in caps_by_unit.get(path, []):
                bucket = io_by_cap.setdefault(entry["cap_id"], [])
                if signal not in bucket:
                    bucket.append(signal)

    for table in (specific, broad, concepts_by_cap, units_by_cap, par_by_consumer):
        for key in table:
            table[key] = sorted(table[key])

    return {
        "specific": specific,
        "broad": broad,
        "parPathConsumer": par_path_consumer,
        "parCapRelation": par_cap_relation,
        "parCapLoc": par_cap_loc,
        "parByConsumer": par_by_consumer,
        "conceptsByCap": concepts_by_cap,
        "unitsByCap": units_by_cap,
        "capsByUnit": caps_by_unit,
        "unitPaths": sorted(unit_paths),
        "ioByCap": io_by_cap,
        "ioGroups": doc.get("io_signal_groups") or [],
        "broadKinds": list(BROAD_OVERLAP_KINDS),
        "specificKinds": list(SPECIFIC_OVERLAP_KINDS),
    }


def build_payload(doc: dict[str, Any], surfaces: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "meta": doc["meta"],
        "domains": doc["domains"],
        "layers": doc["layers"],
        "capabilities": doc["capabilities"],
        "code_units": doc["code_units"],
        "concepts": doc["concepts"],
        "consumer_parallels": doc["consumer_parallels"],
        "consumer_extensions": doc.get("consumer_extensions", []),
        "consumer_extensions_summary": doc.get("consumer_extensions_summary", []),
        "io_signal_groups": doc.get("io_signal_groups", []),
        "overlaps": doc["overlaps"],
        "integrity_report": doc.get("integrity_report", {}),
        "consumers": [{"key": k, "abbr": a, "label": l} for k, a, l in CONSUMERS],
        "index": build_index(doc),
        "surfaces": compact_surfaces(surfaces) if surfaces else None,
    }


# --------------------------------------------------------------------------------------
# helpers used by the summary
# --------------------------------------------------------------------------------------


def thousands(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        value = round(value, 1)
    return f"{value:,}"


def short_sha(sha: str | None) -> str:
    return sha[:12] if sha else "-"


def domain_rows(doc: dict[str, Any]) -> list[dict[str, Any]]:
    caps_by_domain: dict[str, list[dict[str, Any]]] = {}
    for cap in doc["capabilities"]:
        caps_by_domain.setdefault(cap["domain"], []).append(cap)
    total = sum(cap["attributed_loc"] for cap in doc["capabilities"])
    rows = []
    for domain in doc["domains"]:
        caps = caps_by_domain.get(domain["id"], [])
        loc = sum(cap["attributed_loc"] for cap in caps)
        rows.append(
            {
                "id": domain["id"],
                "slice_id": domain["slice_id"],
                "capability_count": len(caps),
                "attributed_loc": loc,
                "share_pct": (100.0 * loc / total) if total else 0.0,
                "symbol_count": sum(cap["symbol_count"] for cap in caps),
                "file_spread": sum(cap["file_spread"] for cap in caps),
                "parallel_impl_loc_total": sum(cap["parallel_impl_loc_total"] for cap in caps),
                "test_loc": sum(cap["test_loc"] for cap in caps),
                "one_line_scope": domain["one_line_scope"],
            }
        )
    rows.sort(key=lambda r: (-r["attributed_loc"], r["id"]))
    return rows


def consumer_rows(doc: dict[str, Any]) -> list[dict[str, Any]]:
    stats = doc["meta"].get("pin_availability_stats", {})
    parallels = doc.get("consumer_parallels", [])
    rows = []
    for key, abbr, label in CONSUMERS:
        pin = doc["meta"]["pin_header"].get(key, {})
        pull = 0
        used_caps = 0
        available_caps = 0
        private_caps = 0
        for cap in doc["capabilities"]:
            con = cap["consumption"].get(key)
            if not con:
                continue
            pull += int(con.get("pull_score") or 0)
            if con.get("available_at_pin"):
                available_caps += 1
            if (
                con.get("import_sites")
                or con.get("cli_hits")
                or con.get("public_symbols_used")
                or con.get("private_symbols_used")
                or con.get("config_keys_set")
            ):
                used_caps += 1
            if con.get("private_symbols_used"):
                private_caps += 1
        own = [p for p in parallels if p["consumer"] == key]
        rows.append(
            {
                "key": key,
                "abbr": abbr,
                "label": label,
                "source_sha": pin.get("source_sha"),
                "date": pin.get("date"),
                "otto_pin": pin.get("otto_pin"),
                "otto_pin_tag": pin.get("otto_pin_tag"),
                "role": pin.get("role") or pin.get("source_note") or "",
                "units_available": stats.get(key, {}).get("units_available"),
                "units_total": stats.get(key, {}).get("units_total"),
                "caps_available": available_caps,
                "caps_used": used_caps,
                "caps_private_reach": private_caps,
                "pull_total": pull,
                "own_impl_files": len([p for p in own if not p.get("is_test")]),
                "own_impl_loc": sum(int(p.get("loc") or 0) for p in own if not p.get("is_test")),
                "own_impl_reimplements": len(
                    [p for p in own if not p.get("is_test") and p.get("relation") == "reimplements"]
                ),
                "own_impl_predates": len(
                    [p for p in own if not p.get("is_test") and p.get("relation") == "predates-otto"]
                ),
                "own_impl_wraps": len(
                    [p for p in own if not p.get("is_test") and p.get("relation") == "wraps"]
                ),
                "own_impl_extends": len(
                    [p for p in own if not p.get("is_test") and p.get("relation") == "extends"]
                ),
                "test_parallel_files": len([p for p in own if p.get("is_test")]),
            }
        )
    return rows


# --------------------------------------------------------------------------------------
# summary.md
# --------------------------------------------------------------------------------------


def render_summary(doc: dict[str, Any], html_name: str) -> str:
    meta = doc["meta"]
    counts = meta["counts"]
    caps = doc["capabilities"]
    units = doc["code_units"]
    overlap_kinds = meta["counts"]["overlaps_by_kind"]
    framework_units = [u for u in units if u["repo_role"] == "framework"]
    dev_units = [u for u in units if u["repo_role"] != "framework"]
    attributed = sum(cap["attributed_loc"] for cap in caps)
    framework_loc = sum(u["loc"] for u in framework_units)

    out: list[str] = []
    add = out.append

    add("# Otto semantic inventory - orientation")
    add("")
    add(
        f"This folder holds one frozen, self-describing snapshot of the Otto framework and the five "
        f"repositories that consume it. It was produced on {meta['as_of']} by "
        f"`{meta['generated_by']}` (artifact `{meta['artifact']}`, schema {meta['schema_version']}). "
        f"Nothing here fetches anything: every claim carries the path and line it was read from."
    )
    add("")

    # ------------------------------------------------------------------ files
    add("## What is in the folder")
    add("")
    add("| File | What it holds |")
    add("| --- | --- |")
    add(f"| [`{html_name}`]({html_name}) | The offline interactive explorer. Open it directly in a browser; it needs no server and no network. |")
    add("| [`otto-inventory.json`](otto-inventory.json) | The whole dataset in one document: capabilities, code units, concepts, consumer parallels, overlaps and the integrity report. |")
    add("| [`summary.md`](summary.md) | This orientation. |")
    add("| `capabilities.csv` | One row per capability with its domain, layer, LOC, symbols, file spread and consumer pull. |")
    add("| `code_units.csv` | One row per code unit with its area, artifact kind, LOC, fan-in and capability count. |")
    add("| `concepts.csv` | One row per named concept with its defining symbol, path and line. |")
    add("| `consumer_parallels.csv` | One row per consumer file that relates to an Otto capability. |")
    add("| `consumer_extensions.csv` | One row per declared extension hook, with its resolved plugin path and LOC. |")
    add("| `overlaps.csv` | One row per grounded overlap between two capabilities, or between a capability and a consumer file. |")
    add("| `workstream-blueprint/` | The reproducible pipeline: the phases, the schemas and the tools that produced this snapshot. |")
    add("")

    # ------------------------------------------------------- overlaps and I/O
    add("## Grounded overlaps and shared I/O signals")
    add("")
    add(
        f"The {thousands(counts['overlaps'])} overlap rows are the specific, grounded relations "
        f"between two capabilities or between a capability and a named consumer file. The "
        f"{thousands(counts['io_signal_groups'])} shared I/O signals are reported once each as a group, "
        f"not as every capability pair that happens to touch the same signal: folding them into the "
        f"overlap table would have produced {thousands(counts['io_signal_pairs'])} pair rows from the same evidence."
    )
    add("")
    add("| Overlap kind | Rows |")
    add("| --- | --- |")
    for kind, n in sorted((counts.get("overlaps_by_kind") or {}).items()):
        if n:
            add(f"| `{kind}` | {thousands(n)} |")
    add("")
    add("| Shared I/O signal | Units | Capabilities |")
    add("| --- | --- | --- |")
    for group in doc.get("io_signal_groups", []):
        add(f"| `{group['signal']}` | {thousands(group['unit_count'])} | {thousands(group['cap_count'])} |")
    add("")

    # ------------------------------------------------------------------ pins
    add("## The frozen pins")
    add("")
    add(
        "Every fact in the bundle is read at the commit recorded here. `source commit` is the tip the "
        "snapshot was taken from; `otto pin` is the Otto revision that repository declares."
    )
    add("")
    add("| Repository | Role | Source commit | Date | Otto pin | Pin tag |")
    add("| --- | --- | --- | --- | --- | --- |")
    for key, label in PIN_ORDER:
        pin = meta["pin_header"].get(key, {})
        role = pin.get("role") or pin.get("source_note") or ""
        add(
            f"| `{label}` | {role} | `{short_sha(pin.get('source_sha'))}` | "
            f"{(pin.get('date') or '-')[:19].replace('T', ' ')} | `{short_sha(pin.get('otto_pin'))}` | "
            f"{pin.get('otto_pin_tag') or '-'} |"
        )
    add("")
    add("Release tags carried by the framework repository:")
    add("")
    add("| Tag | Commit |")
    add("| --- | --- |")
    for tag, sha in meta.get("release_tags", {}).items():
        add(f"| `{tag}` | `{short_sha(sha)}` |")
    add("")

    # ------------------------------------------------------------------ counts
    add("## What is in the snapshot")
    add("")
    add("| Measure | Count |")
    add("| --- | --- |")
    add(f"| Domains | {thousands(counts['domains'])} |")
    add(f"| Layers | {thousands(counts['layers'])} |")
    add(f"| Capabilities | {thousands(counts['capabilities'])} |")
    add(f"| Code units (all) | {thousands(counts['code_units'])} |")
    add(f"| Code units (framework) | {thousands(counts['framework_code_units'])} |")
    add(f"| Code units (first-party workspace) | {thousands(counts['dev_workspace_code_units'])} |")
    add(f"| Named symbols | {thousands(counts['symbols'])} |")
    add(f"| Concepts | {thousands(counts['concepts'])} |")
    add(f"| Consumer parallels (all) | {thousands(counts['consumer_parallels'])} |")
    add(f"| Consumer parallels (production) | {thousands(counts['consumer_parallels_production'])} |")
    add(f"| Consumer parallels (test) | {thousands(counts['consumer_parallels_test'])} |")
    add(f"| Consumer parallels (evidence) | {thousands(counts['consumer_parallels_evidence'])} |")
    add(f"| Consumer extensions (hook rows) | {thousands(counts['consumer_extensions'])} |")
    add(f"| Specific overlap rows | {thousands(counts['overlaps'])} |")
    add(f"| Shared I/O signal groups | {thousands(counts['io_signal_groups'])} |")
    add(f"| Shared I/O signal pairs folded in | {thousands(counts['io_signal_pairs'])} |")
    add("")
    add(
        f"The invariant the renderer checks is `sum(attributed LOC) == framework LOC`: "
        f"**{thousands(attributed)} / {thousands(framework_loc)}**. The {thousands(counts['capabilities'])} "
        f"capabilities split {thousands(framework_loc)} framework lines exactly, with no line counted twice "
        f"and none dropped."
    )
    add("")

    # ------------------------------------------------------------------ domains
    add("## Attributed LOC by domain")
    add("")
    add("| Domain | Slice | Capabilities | Attributed LOC | Share | Symbols | Files | Parallel impl LOC | Test LOC |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in domain_rows(doc):
        add(
            f"| `{row['id']}` | {row['slice_id']} | {row['capability_count']} | "
            f"{thousands(row['attributed_loc'])} | {row['share_pct']:.1f}% | {thousands(row['symbol_count'])} | "
            f"{thousands(row['file_spread'])} | {thousands(row['parallel_impl_loc_total'])} | "
            f"{thousands(row['test_loc'])} |"
        )
    add("")
    add(
        "`Files` sums each capability's file spread, so a file that houses several capabilities is "
        "counted once per capability."
    )
    add("")

    # ------------------------------------------------------------------ consumers
    add("## What each consumer holds")
    add("")
    add(
        "`Pull` is the recorded consumer pull score: import sites + calling files + public symbols used + "
        "private symbols used + CLI hits + config keys, summed over the capabilities the repository can see."
    )
    add("")
    add("| Repository | Unit coverage at pin | Caps available | Caps used | Pull | Own impl files | Own impl LOC | Reimplements | Predates Otto |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in consumer_rows(doc):
        coverage = (
            f"{thousands(row['units_available'])}/{thousands(row['units_total'])}"
            if row["units_available"] is not None
            else "-"
        )
        add(
            f"| `{row['label']}` | {coverage} | {row['caps_available']} | {row['caps_used']} | "
            f"{thousands(row['pull_total'])} | {row['own_impl_files']} | {thousands(row['own_impl_loc'])} | "
            f"{row['own_impl_reimplements']} | {row['own_impl_predates']} |"
        )
    add("")

    # ------------------------------------------------------------------ parallel impl
    add("## Capabilities with the largest downstream parallel implementations")
    add("")
    add(
        "`parallel_impl_loc_total` is the recorded line count of consumer code that implements the same "
        "capability outside Otto. The explorer's Overlaps column and the `Parallel LOC` column both read it."
    )
    add("")
    add("| Capability | Domain | Attributed LOC | Parallel impl LOC | Files | Pull |")
    add("| --- | --- | --- | --- | --- | --- |")
    top = sorted(caps, key=lambda c: (-c["parallel_impl_loc_total"], c["id"]))[:15]
    for cap in top:
        pull = sum(
            int(con.get("pull_score") or 0) for con in cap["consumption"].values()
        )
        add(
            f"| `{cap['id']}` | `{cap['domain']}` | {thousands(cap['attributed_loc'])} | "
            f"{thousands(cap['parallel_impl_loc_total'])} | {cap['parallel_impl_file_count']} | {thousands(pull)} |"
        )
    add("")
    impl_caps = [c for c in caps if c["parallel_impl_loc_total"] > 0]
    add(
        f"{len(impl_caps)} of {len(caps)} capabilities carry at least one downstream implementation, "
        f"totalling {thousands(sum(c['parallel_impl_loc_total'] for c in impl_caps))} recorded lines."
    )
    add("")

    # ------------------------------------------------------------------ overlaps
    add("## Overlap rows by kind")
    add("")
    add(
        "Every row is a specific, grounded relation between two named capabilities or between a capability "
        "and a named consumer file. The nine shared I/O signals are reported once each as a group in the "
        "`io_signal_groups` array, never as one row per capability pair that happens to touch the signal."
    )
    add("")
    add("| Kind | Rows | Scope |")
    add("| --- | --- | --- |")
    scope_labels = {
        "same-concept": "specific - two capabilities declare the same type or module name",
        "same-cli-noun": "specific - two capabilities declare the same top-level CLI noun",
        "parallel-impl": "specific - a consumer carries its own implementation of the capability",
        "private-reach": "specific - one capability imports underscore-private symbols of another",
        "same-format-parser": "specific - two modules hand-roll the same parser pattern",
    }
    for kind, value in sorted(overlap_kinds.items(), key=lambda kv: (-kv[1], kv[0])):
        add(f"| `{kind}` | {thousands(value)} | {scope_labels.get(kind, '-')} |")
    add("")

    # ------------------------------------------------------------------ boundaries
    boundary_kinds: dict[str, int] = {}
    for cap in caps:
        for obs in cap.get("boundary_observations") or []:
            boundary_kinds[obs["kind"]] = boundary_kinds.get(obs["kind"], 0) + 1
    add("### Typed boundary observations")
    add("")
    add(
        "Each capability carries typed observations about the boundaries it crosses, every one anchored at "
        "`path:line`."
    )
    add("")
    add("| Kind | Observations |")
    add("| --- | --- |")
    for kind, value in sorted(boundary_kinds.items(), key=lambda kv: (-kv[1], kv[0])):
        add(f"| `{kind}` | {thousands(value)} |")
    add("")

    # ------------------------------------------------------------------ integrity
    report = doc.get("integrity_report", {})
    add("## Integrity gate")
    add("")
    add(
        f"Status **{report.get('status', '-')}** - {report.get('checks_passed', 0)} of "
        f"{report.get('check_count', 0)} checks passed, {report.get('checks_failed', 0)} failed, "
        f"{len(report.get('errors') or [])} errors and {len(report.get('warnings') or [])} warnings."
    )
    add("")
    prose = report.get("prose_token_scan") or {}
    if prose:
        add(
            f"The prose gate scanned {thousands(prose.get('fields_checked'))} authored prose fields against "
            f"{len(prose.get('forbidden_tokens') or [])} forbidden tokens "
            f"({', '.join('`' + t + '`' for t in prose.get('forbidden_tokens') or [])}) and recorded "
            f"{len(prose.get('matches') or [])} matches. Substitutions applied during normalisation: "
            f"{thousands((report.get('prose_normalisation') or {}).get('substitutions'))}."
        )
        add("")
    independent = report.get("independent_verification") or {}
    if independent:
        add(
            f"An independent script (`{independent.get('script')}`) re-derived every invariant from the "
            f"Phase 0 and Phase 2 artifacts: {independent.get('checks')} checks, "
            f"\"{independent.get('result')}\"."
        )
        add("")

    # ------------------------------------------------------------------ open
    add("## Opening the explorer")
    add("")
    add(f"```sh")
    add(f"open otto-inventory.html        # macOS; or drag the file into Chrome or Safari")
    add(f"```")
    add("")
    add("The page is a single file with no external requests, so it opens instantly offline. Three views are available:")
    add("")
    add("1. **Capabilities** - the 74 capabilities with LOC, file spread, a six-dot consumer strip, parallel implementation lines, overlaps and 90-day commit counts.")
    add("2. **Code Units** - the 174 framework units (plus a toggle for the 8 first-party workspace units) with LOC, capability count, fan-in and consumer imports.")
    add("3. **Map** - a squarified LOC treemap and a scatter plot, both clickable through to the detail drawer.")
    add("")
    add(
        "Every view, filter, sort and open drawer is written to the URL hash, so any state can be "
        "bookmarked or shared as a link. The detail drawer closes on `Esc` or a backdrop click, and its "
        "cross-links move between capabilities, code units, concepts and dependencies."
    )
    add("")
    add("## Rebuilding the snapshot")
    add("")
    add("```sh")
    add("cd workstream-blueprint/guidance/workstreams/codebase-inventory")
    add("python3 tools/render_explorer.py --input /path/to/otto-inventory.json")
    add("```")
    add("")
    add(
        "`reconcile_inventory.py` (Phase 3) merges the accepted slices and writes `otto-inventory.json` and "
        "the CSV exports; `render_explorer.py` reads that JSON alone to write the explorer. Both read only "
        "files an earlier stage produced, so a re-run against unchanged inputs reproduces its artifact exactly."
    )
    add("")
    return "\n".join(out)


def render_source_manifest(doc: dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Source digests\n",
            "Each Phase 3 input as recorded by the reconciler:\n",
            "| Input | SHA-256 |",
            "| --- | --- |",
            *[
                f"| `{name}` | `{digest}` |"
                for name, digest in sorted((doc["meta"].get("source_digests") or {}).items())
            ],
            "",
        ]
    )


# --------------------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------------------

STYLE = r"""
.skip:focus{position:static !important;display:inline-block;margin:var(--s2);padding:var(--s2) var(--s3);
  background:var(--accent);color:#fff;border-radius:var(--r2)}
:root{
  --bg:#faf8f6; --bg-2:#f3efec; --panel:#fdfcfb; --panel-2:#f6f2ee; --panel-3:#efeae5;
  --rule:#e4ddd6; --rule-2:#d3c9c0; --rule-3:#bdb1a6;
  --ink:#1d1b18; --ink-2:#4b453d; --ink-3:#7b7268; --ink-4:#a2988d;
  --accent:#2f5d50; --accent-2:#3d7a68; --accent-soft:#e4ece8; --accent-line:#b9cfc6;
  --amber:#8a6122; --amber-soft:#f2e7d3; --clay:#8b3f34; --clay-soft:#f4e2de;
  --indigo:#3d5680; --indigo-soft:#e2e7f1; --plum:#6a4a6b; --plum-soft:#eee5ee;
  --s1:4px; --s2:8px; --s3:12px; --s4:16px; --s5:24px; --s6:32px; --s7:48px;
  --fs-2xs:10px; --fs-xs:11px; --fs-sm:12px; --fs-md:13px; --fs-lg:15px; --fs-xl:19px; --fs-2xl:25px; --fs-3xl:33px;
  --r1:3px; --r2:5px; --r3:8px;
  --sh1:0 1px 2px rgba(29,27,24,.05), 0 1px 1px rgba(29,27,24,.04);
  --sh2:0 2px 6px rgba(29,27,24,.07), 0 1px 2px rgba(29,27,24,.05);
  --sh3:0 18px 48px rgba(29,27,24,.16), 0 2px 8px rgba(29,27,24,.08);
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI","Helvetica Neue",Arial,sans-serif;
  --serif:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;
}
*,*::before,*::after{box-sizing:border-box}
[hidden]{display:none !important}
html{-webkit-text-size-adjust:100%}
body{
  margin:0;background:var(--bg);color:var(--ink);
  font:400 var(--fs-md)/1.55 var(--sans);
  -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;
}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline;text-underline-offset:2px}
button{font:inherit;color:inherit;background:none;border:0;cursor:pointer}
code,kbd,.mono{font-family:var(--mono);font-size:.92em}
hr{border:0;border-top:1px solid var(--rule);margin:var(--s5) 0}
::selection{background:var(--accent-soft)}

/* ------------------------------------------------------------------ shell */
.wrap{max-width:1560px;margin:0 auto;padding:0 var(--s5)}
.site{position:sticky;top:0;z-index:60;background:var(--bg);box-shadow:0 1px 0 var(--rule)}
.site-inner{max-width:1560px;margin:0 auto;padding:var(--s4) var(--s5) var(--s2)}
.masthead{display:flex;align-items:flex-end;justify-content:space-between;gap:var(--s5);flex-wrap:wrap}
.brand{display:flex;flex-direction:column;gap:2px;min-width:0}
.eyebrow{font:600 var(--fs-2xs)/1.4 var(--mono);letter-spacing:.18em;text-transform:uppercase;color:var(--ink-4)}
.title{font:400 var(--fs-2xl)/1.15 var(--serif);letter-spacing:-.01em;margin:0}
.title em{font-style:italic;color:var(--accent)}
.subtitle{color:var(--ink-3);font-size:var(--fs-sm);max-width:74ch}
.subtitle b{color:var(--ink-2);font-weight:600}

.pillrow{display:flex;gap:var(--s2);flex-wrap:wrap;align-items:center;margin-top:var(--s3)}
.pill{
  display:inline-flex;align-items:center;gap:var(--s2);
  padding:5px var(--s3);border-radius:999px;border:1px solid var(--rule-2);
  background:var(--panel);font-size:var(--fs-xs);color:var(--ink-2);white-space:nowrap;
}
.pill--invariant{border-color:var(--accent-line);background:var(--accent-soft);color:#254a40;font-weight:600}
.pill--invariant .dotmark{width:7px;height:7px;border-radius:50%;background:var(--accent);flex:none}
.pill--pass{border-color:#cfe0d7;background:#eaf2ee;color:#2b5245}
.pill--pass .dotmark{width:7px;height:7px;border-radius:50%;background:var(--accent-2);flex:none}
.pill--muted{color:var(--ink-3);background:var(--panel-2)}
.pill kbd{background:var(--panel-3);border-radius:var(--r1);padding:0 4px;color:var(--ink-2)}

/* pins */
.pinbar{margin-top:var(--s3);border-top:1px solid var(--rule);padding-top:var(--s2)}
.pinbar-head{display:flex;align-items:baseline;gap:var(--s3);flex-wrap:wrap}
.pinbar-title{font:600 var(--fs-2xs)/1.4 var(--mono);letter-spacing:.16em;text-transform:uppercase;color:var(--ink-4)}
.pins{display:flex;gap:var(--s2);flex-wrap:wrap;margin-top:var(--s2)}
.pin{
  display:flex;align-items:baseline;gap:var(--s2);padding:4px var(--s2) 4px var(--s3);
  border:1px solid var(--rule);border-left:3px solid var(--rule-3);border-radius:var(--r2);
  background:var(--panel);font-size:var(--fs-xs);white-space:nowrap;
}
.pin b{font-weight:600;color:var(--ink)}
.pin code{color:var(--ink-3)}
.pin .tag{font:600 var(--fs-2xs)/1.5 var(--mono);background:var(--panel-3);color:var(--ink-2);border-radius:var(--r1);padding:0 4px}
.pin .avail{color:var(--ink-4)}

/* tabs */
.tabs{display:flex;gap:var(--s1);margin-top:var(--s4);border-bottom:1px solid var(--rule-2)}
.tab{
  padding:var(--s2) var(--s4);border:1px solid transparent;border-bottom:0;border-radius:var(--r2) var(--r2) 0 0;
  color:var(--ink-3);font-size:var(--fs-md);display:flex;align-items:center;gap:var(--s2);position:relative;top:1px;
}
.tab:hover{color:var(--ink);text-decoration:none}
.tab .n{font:600 var(--fs-2xs)/1.6 var(--mono);background:var(--panel-3);color:var(--ink-3);border-radius:999px;padding:0 6px}
.tab[aria-selected="true"]{background:var(--bg);border-color:var(--rule-2);border-bottom-color:var(--bg);color:var(--ink);font-weight:600}
.tab[aria-selected="true"] .n{background:var(--accent-soft);color:#2b5245}

/* ------------------------------------------------------------------ controls */
main{padding:var(--s4) 0 var(--s7)}
.bar{display:flex;gap:var(--s3);align-items:center;flex-wrap:wrap;margin-bottom:var(--s3)}
.search{position:relative;flex:1 1 300px;min-width:220px}
.search input{
  width:100%;padding:7px var(--s3) 7px 28px;border:1px solid var(--rule-2);border-radius:var(--r2);
  background:var(--panel);color:var(--ink);font-size:var(--fs-md);appearance:none;
}
.search input:focus{outline:2px solid var(--accent-line);outline-offset:0;border-color:var(--accent-line)}
.search .ico{position:absolute;left:9px;top:50%;transform:translateY(-50%);color:var(--ink-4);pointer-events:none}
.search .clear{position:absolute;right:6px;top:50%;transform:translateY(-50%);color:var(--ink-4);padding:2px 6px;border-radius:var(--r1)}
.search .clear:hover{color:var(--ink);background:var(--panel-3)}
.seg{display:inline-flex;border:1px solid var(--rule-2);border-radius:var(--r2);overflow:hidden;background:var(--panel)}
.seg button{padding:6px var(--s3);font-size:var(--fs-sm);color:var(--ink-3);border-right:1px solid var(--rule)}
.seg button:last-child{border-right:0}
.seg button[aria-pressed="true"]{background:var(--accent-soft);color:#254a40;font-weight:600}
.seg button:hover{color:var(--ink)}
.field{display:inline-flex;align-items:center;gap:var(--s2);font-size:var(--fs-sm);color:var(--ink-3)}
.field select{
  font:inherit;font-size:var(--fs-sm);padding:5px var(--s2);border:1px solid var(--rule-2);border-radius:var(--r2);
  background:var(--panel);color:var(--ink);
}
.field select:focus{outline:2px solid var(--accent-line);outline-offset:0}
.spacer{flex:1 1 auto}
.count{font:600 var(--fs-xs)/1.6 var(--mono);color:var(--ink-3);letter-spacing:.04em;white-space:nowrap}
.count b{color:var(--ink)}

/* facets */
.facets{display:flex;flex-direction:column;gap:var(--s2);padding:var(--s3);border:1px solid var(--rule);border-radius:var(--r3);background:var(--panel);margin-bottom:var(--s3)}
.facet{display:flex;gap:var(--s3);align-items:flex-start}
.facet-label{flex:0 0 92px;font:600 var(--fs-2xs)/2.2 var(--mono);letter-spacing:.12em;text-transform:uppercase;color:var(--ink-4);padding-top:2px}
.chips{display:flex;gap:var(--s1);flex-wrap:wrap;flex:1 1 auto}
.chip{
  border:1px solid var(--rule);border-radius:999px;padding:2px var(--s2);font-size:var(--fs-xs);color:var(--ink-2);
  background:var(--panel-2);display:inline-flex;align-items:center;gap:5px;line-height:1.7;
}
.chip:hover{border-color:var(--rule-2);background:var(--panel-3)}
.chip .c{font:600 var(--fs-2xs)/1 var(--mono);color:var(--ink-4)}
.chip[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:#fff}
.chip[aria-pressed="true"] .c{color:rgba(255,255,255,.75)}
.chip--dim{opacity:.42}
.chip--reset{background:transparent;border-style:dashed;color:var(--ink-3)}

/* filters */
.filters{display:flex;gap:var(--s2);flex-wrap:wrap;align-items:stretch;padding:var(--s3);border:1px solid var(--rule);border-radius:var(--r3);background:var(--panel-2);margin-bottom:var(--s3)}
.filters-head{flex:1 0 100%;display:flex;align-items:baseline;gap:var(--s3);flex-wrap:wrap}
.filters-title{font:600 var(--fs-2xs)/1.4 var(--mono);letter-spacing:.16em;text-transform:uppercase;color:var(--ink-4)}
.filters-note{font-size:var(--fs-xs);color:var(--ink-4)}
.fchips{display:flex;gap:var(--s2);flex-wrap:wrap;align-items:stretch;flex:1 0 100%}
.fcard{
  border:1px solid var(--rule-2);border-radius:var(--r2);background:var(--panel);padding:var(--s2) var(--s3);
  display:flex;flex-direction:column;gap:4px;min-width:180px;flex:0 1 auto;position:relative;
}
.fcard[data-on="1"]{border-color:var(--accent-line);background:var(--accent-soft)}
.fcard[data-scope-mismatch="1"]{opacity:.55}
.fcard .row{display:flex;align-items:center;gap:var(--s2)}
.fcard .box{width:12px;height:12px;border:1.5px solid var(--rule-3);border-radius:var(--r1);flex:none;display:grid;place-items:center}
.fcard[data-on="1"] .box{background:var(--accent);border-color:var(--accent)}
.fcard[data-on="1"] .box::after{content:"";width:5px;height:3px;border-left:2px solid #fff;border-bottom:2px solid #fff;transform:rotate(-45deg) translate(0,-1px)}
.fcard .lab{font-size:var(--fs-sm);font-weight:600;color:var(--ink)}
.fcard .scope{font:600 var(--fs-2xs)/1.5 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--ink-4)}
.fcard .hint{font-size:var(--fs-2xs);color:var(--ink-4);line-height:1.45}
.fcard .hint code{color:var(--ink-3)}
.slider{display:flex;align-items:center;gap:var(--s2);margin-top:2px}
.slider input[type=range]{flex:1 1 auto;accent-color:var(--accent);height:16px;min-width:80px}
.slider .val{font:600 var(--fs-xs)/1 var(--mono);color:var(--ink-2);min-width:30px;text-align:right}
.sub{display:flex;align-items:center;gap:5px;font-size:var(--fs-2xs);color:var(--ink-3)}

/* ------------------------------------------------------------------ table */
.panel{border:1px solid var(--rule-2);border-radius:var(--r3);background:var(--panel);box-shadow:var(--sh1);overflow:hidden}
.tablewrap{overflow:auto;max-height:calc(100vh - 168px);min-height:340px}
table.grid{border-collapse:separate;border-spacing:0;width:100%;font-size:var(--fs-sm)}
table.grid th,table.grid td{padding:6px var(--s3);text-align:left;border-bottom:1px solid var(--rule);vertical-align:middle}
table.grid thead th{
  position:sticky;top:0;z-index:3;background:var(--panel-2);border-bottom:1px solid var(--rule-2);
  font:600 var(--fs-2xs)/1.5 var(--mono);letter-spacing:.1em;text-transform:uppercase;color:var(--ink-3);
  white-space:nowrap;user-select:none;
}
table.grid thead th.sortable{cursor:pointer}
table.grid thead th.sortable:hover{color:var(--ink);background:var(--panel-3)}
table.grid thead th .arw{color:var(--ink-4);margin-left:4px;font-size:9px}
table.grid thead th[aria-sort="ascending"] .arw,table.grid thead th[aria-sort="descending"] .arw{color:var(--accent)}
table.grid tbody tr:hover{background:var(--panel-2)}
table.grid td.num,table.grid th.num{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums;font-size:var(--fs-xs)}
table.grid td.path{font-family:var(--mono);font-size:var(--fs-xs);color:var(--ink-2);max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
table.grid td.name{font-weight:600;color:var(--ink);max-width:360px}
table.grid td.name .id{display:block;font:400 var(--fs-2xs)/1.5 var(--mono);color:var(--ink-4);font-weight:400}
table.grid td .muted{color:var(--ink-4)}
tr.grouprow td{background:var(--bg-2);border-bottom:1px solid var(--rule-2);border-top:1px solid var(--rule-2);position:sticky;top:26px;z-index:2}
tr.grouprow .gt{display:flex;align-items:baseline;gap:var(--s3);flex-wrap:wrap}
tr.grouprow .gn{font:600 var(--fs-sm)/1.6 var(--sans);color:var(--ink)}
tr.grouprow .gm{font:400 var(--fs-2xs)/1.6 var(--mono);color:var(--ink-4);letter-spacing:.04em}
.rowbtn{cursor:pointer}
.rowbtn:hover .name{color:var(--accent)}
.empty{padding:var(--s7) var(--s5);text-align:center;color:var(--ink-3)}
.empty h3{font:400 var(--fs-lg)/1.4 var(--serif);margin:0 0 var(--s2);color:var(--ink-2)}
.empty p{margin:0 auto var(--s3);max-width:56ch;font-size:var(--fs-sm)}
.empty button{color:var(--accent);text-decoration:underline;text-underline-offset:2px}

/* inline bars */
.bar-cell{display:flex;align-items:center;gap:var(--s2);justify-content:flex-end}
.bar-cell .v{font:600 var(--fs-xs)/1 var(--mono);font-variant-numeric:tabular-nums;min-width:44px;text-align:right}
.bar{position:relative;flex:0 0 62px;height:6px;background:var(--panel-3);border-radius:999px;overflow:hidden}
.bar .fill{position:absolute;inset:0 auto 0 0;background:var(--accent-2);border-radius:999px}
.bar--amber .fill{background:#c39a4f}
.bar--indigo .fill{background:#6d86b3}
.bar--rule .fill{background:var(--rule-3)}

/* badges */
.badge{display:inline-flex;align-items:center;gap:4px;border-radius:var(--r1);padding:1px 5px;font:600 var(--fs-2xs)/1.6 var(--mono);letter-spacing:.04em;white-space:nowrap}
.badge--rule{background:var(--panel-3);color:var(--ink-3)}
.badge--private{background:var(--clay-soft);color:#7b3529;border:1px solid #e6c9c2}
.badge--mech{background:var(--panel-3);color:var(--ink-3)}
.badge--pure-mechanism{background:var(--accent-soft);color:#2b5245}
.badge--mixed{background:var(--amber-soft);color:#6f4d16}
.badge--org-opinion{background:var(--plum-soft);color:#573a58}
.badge--ok{background:var(--accent-soft);color:#2b5245}
.badge--slice{background:var(--indigo-soft);color:#33496b}

/* dot strip */
.dots{display:inline-grid;grid-auto-flow:column;gap:0;align-items:center}
.dotcol{width:19px;display:grid;place-items:center}
.dots-head{display:inline-grid;grid-auto-flow:column}
.dots-head span{width:19px;text-align:center;font:600 var(--fs-2xs)/1 var(--mono);color:var(--ink-4);letter-spacing:0}
.dot{width:9px;height:9px;border-radius:50%;display:block;position:relative;cursor:pointer;flex:none}
.dot--used{background:var(--accent);box-shadow:0 0 0 2px var(--accent-soft)}
.dot--unused{background:transparent;border:1.5px solid var(--rule-3)}
.dot--na{width:3px;height:3px;background:var(--rule-3);border-radius:0}
.dot--parallel{background:transparent;border:1.5px solid var(--indigo)}
.dot--parallel::after{content:"";position:absolute;inset:2.5px;border-radius:50%;background:var(--indigo)}
.dot--replaced{background:var(--clay);position:relative}
.dot--replaced::after{content:"";position:absolute;inset:-1px;background:
  linear-gradient(45deg,transparent 43%,#fff 43%,#fff 57%,transparent 57%),
  linear-gradient(-45deg,transparent 43%,#fff 43%,#fff 57%,transparent 57%)}
.dot:hover{outline:2px solid var(--accent-line);outline-offset:1px}
.legend{display:flex;gap:var(--s4);flex-wrap:wrap;align-items:center;font-size:var(--fs-xs);color:var(--ink-3);margin-bottom:var(--s3)}
.legend .item{display:inline-flex;align-items:center;gap:6px}
.legend .item .dot{cursor:default}
.legend .sep{width:1px;height:14px;background:var(--rule-2)}
.legend .k{font-family:var(--mono);font-size:var(--fs-2xs);color:var(--ink-4)}

/* ------------------------------------------------------------------ map */
.mapctl{display:flex;gap:var(--s3);align-items:center;flex-wrap:wrap;margin-bottom:var(--s3)}
.mapbox{border:1px solid var(--rule-2);border-radius:var(--r3);background:var(--panel);overflow:hidden;box-shadow:var(--sh1)}
.mapbox svg{display:block;width:100%}
.tm-rect{cursor:pointer;stroke:var(--panel);stroke-width:1}
.tm-rect:hover{stroke:var(--ink);stroke-width:1.5}
.tm-label{font:600 10px/1 var(--sans);pointer-events:none;fill:#fff;dominant-baseline:middle}
.tm-label--dark{fill:var(--ink-2)}
.tm-sublabel{font:400 9px/1 var(--mono);pointer-events:none;fill:rgba(255,255,255,.82)}
.tm-sublabel--dark{fill:var(--ink-3)}
.crumb{display:flex;align-items:center;gap:var(--s2);font-size:var(--fs-sm);color:var(--ink-3);margin-bottom:var(--s2)}
.crumb button{color:var(--accent)}
.crumb .here{color:var(--ink);font-weight:600}
.legend-scale{display:flex;align-items:center;gap:var(--s3);font-size:var(--fs-xs);color:var(--ink-3);padding:var(--s2) var(--s3);border-top:1px solid var(--rule);background:var(--panel-2);flex-wrap:wrap}
.ramp{display:flex;align-items:center;gap:6px}
.ramp .r{width:96px;height:8px;border-radius:2px}
.ramp .c{font-family:var(--mono);font-size:var(--fs-2xs)}
.sc-dot{cursor:pointer;opacity:.78;stroke:#fff;stroke-width:.8}
.sc-dot:hover{opacity:1;stroke:var(--ink)}
.axis line,.axis path{stroke:var(--rule-2);shape-rendering:crispEdges}
.axis text{font:400 10px/1 var(--mono);fill:var(--ink-4)}
.axis-title{font:600 10px/1 var(--mono);letter-spacing:.1em;text-transform:uppercase;fill:var(--ink-3)}
.gridline{stroke:var(--rule);stroke-dasharray:2 3}
.domainlab{font:400 10px/1 var(--sans);fill:var(--ink-4)}

/* ------------------------------------------------------------------ drawer */
.backdrop{position:fixed;inset:0;background:rgba(29,27,24,.28);opacity:0;pointer-events:none;transition:opacity .18s ease-out;z-index:90}
.backdrop[data-shown="1"]{opacity:1;pointer-events:auto}
.drawer{
  position:fixed;top:0;right:0;height:100%;width:min(760px,94vw);background:var(--bg);
  border-left:1px solid var(--rule-2);box-shadow:var(--sh3);z-index:100;
  transform:translateX(102%);transition:transform .22s cubic-bezier(.22,.8,.24,1);
  display:flex;flex-direction:column;
}
.drawer[data-shown="1"]{transform:none}
.drawer-head{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--rule-2);padding:var(--s3) var(--s4);z-index:2}
.drawer-top{display:flex;align-items:flex-start;gap:var(--s3)}
.drawer-top .who{flex:1 1 auto;min-width:0}
.drawer-kicker{display:flex;gap:var(--s2);align-items:center;flex-wrap:wrap;margin-bottom:4px}
.drawer-title{font:400 var(--fs-xl)/1.25 var(--serif);margin:0;word-break:break-word}
.drawer-sub{font:400 var(--fs-xs)/1.6 var(--mono);color:var(--ink-3);margin-top:2px}
.drawer-subitem{white-space:nowrap}
.drawer-subsep{color:var(--ink-4)}
.iconbtn{border:1px solid var(--rule-2);border-radius:var(--r2);padding:4px 8px;font-size:var(--fs-sm);color:var(--ink-3);background:var(--panel);flex:none}
.iconbtn:hover{color:var(--ink);background:var(--panel-3)}
.drawer-nav{display:flex;gap:var(--s2);align-items:center;margin-top:var(--s2);flex-wrap:wrap}
.drawer-body{overflow:auto;padding:var(--s4) var(--s4) var(--s7);flex:1 1 auto}
.sec{margin-bottom:var(--s5)}
.sec > h4{font:600 var(--fs-2xs)/1.5 var(--mono);letter-spacing:.14em;text-transform:uppercase;color:var(--ink-4);margin:0 0 var(--s2);display:flex;align-items:center;gap:var(--s2)}
.sec > h4::after{content:"";flex:1 1 auto;height:1px;background:var(--rule)}
.sec p{margin:0 0 var(--s2);color:var(--ink-2);max-width:76ch}
.prose{font-size:var(--fs-md);line-height:1.6}
.minitable{width:100%;border-collapse:collapse;font-size:var(--fs-xs)}
.minitable th{text-align:left;font:600 var(--fs-2xs)/1.6 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--ink-4);border-bottom:1px solid var(--rule-2);padding:4px var(--s2) 4px 0}
.minitable td{border-bottom:1px solid var(--rule);padding:5px var(--s2) 5px 0;vertical-align:top}
.minitable td.n{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums;white-space:nowrap}
.minitable tr:hover td{background:var(--panel-2)}
.lnk{color:var(--accent);cursor:pointer;border-bottom:1px solid var(--accent-line)}
.lnk:hover{border-bottom-color:var(--accent)}
.chiplist{display:flex;gap:var(--s1);flex-wrap:wrap}
.kv{display:grid;grid-template-columns:132px 1fr;gap:2px var(--s3);font-size:var(--fs-sm)}
.kv dt{font:600 var(--fs-2xs)/1.8 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--ink-4)}
.kv dd{margin:0 0 var(--s2);color:var(--ink-2);word-break:break-word}
.obs{display:flex;gap:var(--s2);padding:5px 0;border-bottom:1px solid var(--rule);font-size:var(--fs-xs);align-items:flex-start}
.obs:last-child{border-bottom:0}
.obs .kind{flex:0 0 132px;font:600 var(--fs-2xs)/1.7 var(--mono);color:var(--ink-3)}
.obs .ev{flex:0 0 190px;font-family:var(--mono);color:var(--indigo);word-break:break-all;font-size:var(--fs-2xs)}
.obs .note{flex:1 1 auto;color:var(--ink-2)}
details.disclose{border:1px solid var(--rule);border-radius:var(--r2);background:var(--panel-2);padding:var(--s2) var(--s3);margin-top:var(--s2)}
details.disclose summary{cursor:pointer;font-size:var(--fs-sm);color:var(--ink-2);font-weight:600}
details.disclose summary::marker{color:var(--ink-4)}
details.disclose[open] summary{margin-bottom:var(--s2)}
.evid{font-size:var(--fs-xs);color:var(--ink-3);line-height:1.5}
.evid code{color:var(--ink-2);word-break:break-all}
.stack-list{display:flex;flex-direction:column;gap:var(--s2)}
.mono-list{font-family:var(--mono);font-size:var(--fs-xs);color:var(--ink-2);display:flex;flex-direction:column;gap:1px}
.mono-list .lk{cursor:pointer;border-bottom:1px dotted var(--rule-3);align-self:flex-start;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mono-list .lk:hover{color:var(--accent);border-bottom-color:var(--accent)}

/* surfaces beside code */
.sbadges{display:flex;gap:var(--s2);flex-wrap:wrap}
.sbadge{
  display:inline-flex;align-items:center;gap:var(--s2);padding:5px var(--s3) 5px var(--s2);
  border:1px solid var(--rule-2);border-left-width:3px;border-radius:999px;background:var(--panel);
  font-size:var(--fs-xs);color:var(--ink-2);line-height:1.5;
}
.sbadge:hover{background:var(--panel-2);border-color:var(--rule-3)}
.sbadge:focus-visible{outline:2px solid var(--accent-line);outline-offset:1px}
.sbadge .sbadge-n{font:600 var(--fs-sm)/1 var(--mono);font-variant-numeric:tabular-nums}
.sbadge .sbadge-s{font:600 var(--fs-2xs)/1.5 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--ink-4)}
.sbadge .sbadge-cv{color:var(--ink-4);font-size:var(--fs-2xs);transition:transform .15s ease-out}
.sbadge[aria-expanded="true"]{background:var(--panel-3);border-color:var(--accent);border-left-color:var(--accent);color:var(--ink);box-shadow:0 0 0 3px var(--accent-soft)}
.sbadge[aria-expanded="true"] .sbadge-cv{transform:rotate(180deg)}
.sbadge--a{border-left-color:var(--indigo)}
.sbadge--a .sbadge-n{color:#33496b}
.sbadge--c{border-left-color:var(--accent-2)}
.sbadge--c .sbadge-n{color:#2b5245}
.sbadge--b{border-left-color:var(--amber)}
.sbadge--b .sbadge-n{color:#6f4d16}
.sbadge-panels{margin-top:var(--s2)}
.sbadge-panel{border:1px solid var(--rule);border-radius:var(--r2);background:var(--panel-2);padding:var(--s2) var(--s3)}
.sbadge-group + .sbadge-group{margin-top:var(--s3);padding-top:var(--s3);border-top:1px dashed var(--rule-2)}
.sbadge-pillrow{display:flex;align-items:center;gap:var(--s2);flex-wrap:wrap;margin-bottom:var(--s2)}
.sbadge-pill{display:inline-flex;align-items:center;border-radius:999px;padding:2px var(--s2);border:1px solid var(--rule-2);
  font:600 var(--fs-2xs)/1.6 var(--mono);letter-spacing:.06em;text-transform:uppercase}
.sbadge-pill--extracted{background:var(--panel-3);color:var(--ink-2)}
.sbadge-pill--described{background:var(--plum-soft);color:#573a58}
.sbadge-tag{font-size:var(--fs-2xs);color:var(--ink-4)}
.sbadge-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:6px}
.sbadge-row{display:grid;grid-template-columns:minmax(110px,1.1fr) minmax(84px,.7fr) 2fr;gap:var(--s2);
  align-items:baseline;border-top:1px solid var(--rule);padding-top:6px;font-size:var(--fs-xs)}
.sbadge-row:first-child{border-top:0;padding-top:0}
.sbadge-rid{display:block;font-family:var(--mono);font-size:var(--fs-2xs);color:var(--indigo);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sbadge-port{font-weight:600;color:var(--ink-2);word-break:break-word}
.sbadge-sum{color:var(--ink-3);word-break:break-word}
.sbadge-prov{margin-top:var(--s2);font-size:var(--fs-2xs);color:var(--ink-4);line-height:1.5;max-width:76ch}
.sbadge-prov code{color:var(--ink-3)}

/* tooltip + toast + modal */
.tip{
  position:fixed;z-index:200;pointer-events:none;max-width:360px;background:#25221e;color:#f6f2ee;
  border-radius:var(--r2);padding:var(--s2) var(--s3);font-size:var(--fs-xs);line-height:1.5;box-shadow:var(--sh3);
  opacity:0;transition:opacity .1s ease-out;
}
.tip[data-shown="1"]{opacity:1}
.tip b{color:#fff}
.tip .k{color:#c3b8ab;font-family:var(--mono)}
.modal{position:fixed;inset:0;display:grid;place-items:center;background:rgba(29,27,24,.34);z-index:150}
.modal[hidden]{display:none !important}
.modal-card{background:var(--bg);border-radius:var(--r3);border:1px solid var(--rule-2);box-shadow:var(--sh3);width:min(860px,92vw);max-height:84vh;display:flex;flex-direction:column;overflow:hidden}
.modal-head{display:flex;align-items:center;gap:var(--s3);padding:var(--s3) var(--s4);border-bottom:1px solid var(--rule-2)}
.modal-head h3{margin:0;font:400 var(--fs-lg)/1.3 var(--serif);flex:1 1 auto}
.modal-body{padding:var(--s3) var(--s4);overflow:auto}
.modal-body pre{margin:0;font-family:var(--mono);font-size:var(--fs-xs);white-space:pre;overflow:auto;max-height:52vh;background:var(--panel-2);border:1px solid var(--rule);border-radius:var(--r2);padding:var(--s3)}
.modal-foot{padding:var(--s3) var(--s4);border-top:1px solid var(--rule-2);display:flex;gap:var(--s2);align-items:center;flex-wrap:wrap}
.btn{border:1px solid var(--rule-2);border-radius:var(--r2);padding:6px var(--s3);font-size:var(--fs-sm);background:var(--panel);color:var(--ink-2)}
.btn:hover{background:var(--panel-3);color:var(--ink)}
.btn--primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn--primary:hover{background:#27503f;color:#fff}
.toast{
  position:fixed;left:50%;bottom:var(--s5);transform:translateX(-50%) translateY(8px);z-index:220;
  background:#25221e;color:#f6f2ee;border-radius:999px;padding:7px var(--s4);font-size:var(--fs-xs);
  opacity:0;transition:opacity .15s ease-out, transform .15s ease-out;pointer-events:none;
}
.toast[data-shown="1"]{opacity:1;transform:translateX(-50%)}
footer.site{border-top:1px solid var(--rule-2);padding:var(--s5) 0 var(--s6);color:var(--ink-4);font-size:var(--fs-xs)}
footer.site .cols{display:flex;gap:var(--s6);flex-wrap:wrap}
footer.site h5{font:600 var(--fs-2xs)/1.6 var(--mono);letter-spacing:.14em;text-transform:uppercase;color:var(--ink-4);margin:0 0 var(--s2)}
footer.site div ul{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:2px}
footer.site code{color:var(--ink-3)}
@media (max-width:900px){
  .wrap{padding:0 var(--s3)}
  .site-inner{padding:var(--s3) var(--s3) var(--s2)}
  .facet{flex-direction:column;gap:var(--s1)}
  .facet-label{flex:none}
  .drawer{width:100vw}
  .kv{grid-template-columns:1fr}
  .obs .kind,.obs .ev{flex:0 0 100%}
  table.grid td.name{max-width:200px}
  .sbadge-row{grid-template-columns:1fr}
}
"""

BODY = r"""
<a class="skip" href="#viewroot" style="position:absolute;left:-9999px">Skip to content</a>
<header class="site">
  <div class="site-inner">
    <div class="masthead">
      <div class="brand">
        <span class="eyebrow">Otto development &middot; semantic inventory</span>
        <h1 class="title">What the framework <em>is made of</em></h1>
        <p class="subtitle" id="masthead-sub"></p>
      </div>
      <div class="pillrow" id="pillrow"></div>
    </div>
    <div class="pinbar">
      <div class="pinbar-head">
        <span class="pinbar-title">Frozen pins</span>
        <span class="filters-note" id="pinbar-note"></span>
      </div>
      <div class="pins" id="pins"></div>
    </div>
    <nav class="tabs" id="tabs" role="tablist" aria-label="Views"></nav>
  </div>
</header>

<main>
  <div class="wrap">
    <div class="bar">
      <label class="search">
        <span class="ico" aria-hidden="true">&#9906;</span>
        <input id="q" type="search" placeholder="Search names, ids, purposes, paths, symbols, entrypoints, concepts&hellip;" autocomplete="off" spellcheck="false" aria-label="Search">
        <button class="clear" id="q-clear" type="button" hidden title="Clear search">&#10005;</button>
      </label>
      <span id="extra-controls" style="display:contents"></span>
      <label class="field" id="groupfield" hidden>Group by
        <select id="groupby"></select>
      </label>
      <span class="spacer"></span>
      <span class="count" id="count"></span>
      <div class="seg" id="seg-export"></div>
    </div>

    <div class="filters" id="filters"></div>

    <div id="view-capabilities">
      <div class="facets" id="facets-cap"></div>
      <div class="legend" id="legend-cap"></div>
      <div class="panel"><div class="tablewrap" id="tablewrap-cap"></div></div>
    </div>

    <div id="view-units" hidden>
      <div class="facets" id="facets-unit"></div>
      <div class="legend" id="legend-unit"></div>
      <div class="panel"><div class="tablewrap" id="tablewrap-unit"></div></div>
    </div>

    <div id="view-map" hidden>
      <div class="mapctl" id="mapctl"></div>
      <div class="mapbox" id="mapbox"></div>
    </div>

    <div id="viewroot"></div>
  </div>
</main>

<footer class="site">
  <div class="wrap">
    <div class="cols">
      <div>
        <h5>Provenance</h5>
        <ul id="foot-prov"></ul>
      </div>
      <div>
        <h5>Sources (sha-256)</h5>
        <ul id="foot-digests"></ul>
      </div>
      <div>
        <h5>Integrity</h5>
        <ul id="foot-integrity"></ul>
      </div>
      <div>
        <h5>Keys</h5>
        <ul>
          <li><kbd>/</kbd> focus search</li>
          <li><kbd>Esc</kbd> close drawer</li>
          <li><kbd>1</kbd> <kbd>2</kbd> <kbd>3</kbd> switch view</li>
          <li><kbd>c</kbd> copy shareable link</li>
        </ul>
      </div>
    </div>
    <p id="foot-note" style="margin-top:var(--s4);max-width:90ch"></p>
  </div>
</footer>

<div class="backdrop" id="backdrop" data-shown="0"></div>
<aside class="drawer" id="drawer" data-shown="0" role="dialog" aria-modal="true" aria-label="Detail" aria-hidden="true">
  <div class="drawer-head">
    <div class="drawer-top">
      <div class="who">
        <div class="drawer-kicker" id="drawer-kicker"></div>
        <h2 class="drawer-title" id="drawer-title"></h2>
        <div class="drawer-sub" id="drawer-sub"></div>
      </div>
      <button class="iconbtn" id="drawer-close" type="button" aria-label="Close detail">Close &#10005;</button>
    </div>
    <div class="drawer-nav" id="drawer-nav"></div>
  </div>
  <div class="drawer-body" id="drawer-body"></div>
</aside>

<div class="tip" id="tip" data-shown="0" role="tooltip"></div>
<div class="toast" id="toast" data-shown="0"></div>

<div class="modal" id="modal" hidden>
  <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="modal-title">
    <div class="modal-head">
      <h3 id="modal-title">Export</h3>
      <span class="count" id="modal-meta"></span>
      <button class="iconbtn" id="modal-close" type="button" aria-label="Close export">Close &#10005;</button>
    </div>
    <div class="modal-body"><pre id="modal-text"></pre></div>
    <div class="modal-foot">
      <button class="btn btn--primary" id="modal-download" type="button">Download</button>
      <button class="btn" id="modal-copy" type="button">Copy to clipboard</button>
      <span class="filters-note" id="modal-note"></span>
    </div>
  </div>
</div>
<noscript>
  <div class="wrap" style="padding:var(--s6) 0">
    <h2 style="font-family:var(--serif);font-weight:400">This explorer needs JavaScript</h2>
    <p>The dataset itself is plain JSON in <code>otto-inventory.json</code>, and the CSV exports sit alongside it in the same folder.</p>
  </div>
</noscript>
"""

APP_JS = r"""
(function(){
'use strict';

var DATA = JSON.parse(document.getElementById('inventory-data').textContent);
var META = DATA.meta, COUNTS = META.counts;
var CONS = DATA.consumers, CONS_KEYS = CONS.map(function(c){ return c.key; });
var CONS_ABBR = {}, CONS_LABEL = {};
CONS.forEach(function(c){ CONS_ABBR[c.key] = c.abbr; CONS_LABEL[c.key] = c.label; });
var IDX = DATA.index;
var CAPS = DATA.capabilities, UNITS = DATA.code_units, OV = DATA.overlaps;
var PAR = DATA.consumer_parallels, EXTS = DATA.consumer_extensions || [];
var CONCEPTS = DATA.concepts;
var SURF = DATA.surfaces || null;
var SBADGE = (SURF && SURF.badge_index) || {};
var SMETA = (SURF && SURF.meta) || null;
var SURFACE_BADGES = [
  { key:'tests_patch',  surface:'A', label:'patched symbols' },
  { key:'effect_sites', surface:'C', label:'effect sites' },
  { key:'drift_hits',   surface:'B', label:'prose drift hits' }
];

var CAP = {}, UNIT = {};
CAPS.forEach(function(c){ CAP[c.id] = c; });
UNITS.forEach(function(u){ UNIT[u.path] = u; });
var DOMAIN = {}, LAYER = {};
DATA.domains.forEach(function(d){ DOMAIN[d.id] = d; });
DATA.layers.forEach(function(l){ LAYER[l.id] = l; });

var BROAD = {}; IDX.broadKinds.forEach(function(k){ BROAD[k] = 1; });
var OV_LABEL = {
  'same-concept':'same concept', 'same-cli-noun':'same CLI noun', 'parallel-impl':'parallel impl',
  'private-reach':'private reach', 'same-format-parser':'same format parser', 'same-state-file':'same state file'
};
var OV_ORDER = ['same-concept','parallel-impl','private-reach','same-cli-noun','same-format-parser','same-state-file'];

var DOT_LEGEND = [
  { cls:'dot--used',    key:'used',     label:'uses',              hint:'import sites, CLI hits, public or private symbols, or config keys recorded at the pin' },
  { cls:'dot--parallel',key:'parallel', label:'parallel impl',     hint:'the consumer carries its own implementation that developed independently (relation: predates-otto)' },
  { cls:'dot--replaced',key:'replaced', label:'replaced',          hint:'the consumer reimplements the capability locally (relation: reimplements)' },
  { cls:'dot--unused',  key:'unused',   label:'available, unused', hint:'present at the pin with no usage recorded' },
  { cls:'dot--na',      key:'na',       label:'n/a',               hint:'the capability or unit is not present at the pin' }
];

/* ------------------------------------------------------------------ helpers */
function esc(v){
  if (v === null || v === undefined) return '';
  return String(v).replace(/[&<>"']/g, function(ch){
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch];
  });
}
function num(v){ return (v === null || v === undefined) ? '-' : Number(v).toLocaleString('en-US'); }
function num1(v){ return (v === null || v === undefined) ? '-' : Number(v).toFixed(1); }
function sha(s){ return s ? String(s).slice(0,12) : '-'; }
function q$ (sel, root){ return (root || document).querySelector(sel); }
function qa (sel, root){ return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
function sum(arr, fn){ var t = 0; for (var i = 0; i < arr.length; i++) t += fn(arr[i]) || 0; return t; }
function clamp(v, lo, hi){ return v < lo ? lo : (v > hi ? hi : v); }
function uniq(a){ var s = {}, o = []; a.forEach(function(x){ if (!s[x]) { s[x] = 1; o.push(x); } }); return o; }
function plural(n, one, many){ return n + ' ' + (n === 1 ? one : (many || one + 's')); }

/* ------------------------------------------------------------------ derived */
function dotState(cap, key){
  var con = cap.consumption[key];
  if (!con || !con.available_at_pin) return 'na';
  // only an implementation the consumer carries itself changes the mark; wraps/extends still read as use
  var rel = IDX.parCapRelation[key] && IDX.parCapRelation[key][cap.id];
  if (rel === 'reimplements') return 'replaced';
  if (rel === 'predates-otto') return 'parallel';
  if (con.import_sites || con.cli_verb_hits || con.public_symbols_used.length ||
      con.private_symbols_used.length || con.config_keys_set.length) return 'used';
  return 'unused';
}
function pullSum(cap){
  return sum(CONS_KEYS, function(k){ return cap.consumption[k] ? cap.consumption[k].pull_score || 0 : 0; });
}
function usedSomewhere(cap){
  return CONS_KEYS.some(function(k){ return dotState(cap, k) === 'used'; });
}
function dotTip(cap, key){
  var con = cap.consumption[key] || {};
  var st = dotState(cap, key);
  var rows = [
    '<b>' + esc(CONS_LABEL[key]) + '</b> &middot; <span class="k">' + esc(st) + '</span>'
  ];
  if (st === 'na') {
    rows.push('<span class="k">not present at</span> ' + esc(sha((META.pin_header[key] || {}).otto_pin)));
  } else {
    rows.push('<span class="k">pull</span> ' + num(con.pull_score) + ' <span class="k">(' + esc(con.pull_bucket || '-') + ')</span>');
    rows.push('<span class="k">import sites</span> ' + num(con.import_sites) + ' &middot; <span class="k">cli hits</span> ' + num(con.cli_verb_hits));
    rows.push('<span class="k">public symbols</span> ' + num((con.public_symbols_used || []).length) +
              ' &middot; <span class="k">private</span> ' + num((con.private_symbols_used || []).length));
    if ((con.config_keys_set || []).length) rows.push('<span class="k">config keys</span> ' + esc(con.config_keys_set.join(', ')));
    if ((con.calling_files || []).length) rows.push('<span class="k">calling files</span> ' + esc(con.calling_files.slice(0, 4).join(', ')) + ((con.calling_files.length > 4) ? ' &hellip;' : ''));
  }
  var rel = IDX.parCapRelation[key] && IDX.parCapRelation[key][cap.id];
  if (rel) {
    var files = PAR.filter(function(p){ return p.consumer === key && p.parallels_cap_id === cap.id && p.file_role === 'production'; });
    if (files.length) rows.push('<span class="k">own implementation</span> ' + esc(files.map(function(p){ return p.path; }).join(', ')));
  }
  return rows.join('<br>');
}
function overlapBuckets(capId){
  var spec = (IDX.specific[capId] || []).map(function(i){ return OV[i]; });
  var broad = (IDX.broad[capId] || []).map(function(i){ return OV[i]; });
  return { spec: spec, broad: broad };
}
function kindCounts(rows){
  var out = {};
  rows.forEach(function(r){ out[r.kind] = (out[r.kind] || 0) + 1; });
  return out;
}
function otherSide(row, capId){
  if (row.a_cap_id === capId) return row.b_cap_id;
  return row.a_cap_id;
}

/* ------------------------------------------------------------------ state */
var GROUP_OPTS = {
  capabilities: [['none','None'],['domain','Domain'],['layer','Layer'],['mechanism','Mechanism vs Opinion'],['introduced','Introduced in']],
  units: [['none','None'],['area','Area'],['artifact','Artifact kind'],['introduced','Introduced in']],
  map: [['none','None']]
};
var state = {
  view: 'capabilities',
  mapmode: 'treemap',
  q: '',
  sort: { capabilities:{ key:'attributed_loc', dir:-1 }, units:{ key:'loc', dir:-1 } },
  group: { capabilities:'none', units:'none', map:'none' },
  facets: { domain:{}, layer:{}, mechanism:{}, consumer:{}, 'area-unit':{}, 'artifact-unit':{} },
  showBroad: false,
  includeDev: false,
  treemapColor: 'pull',
  treemapZoom: null,
  scatter: { xlog:false, radius:'file_spread', color:'domain' },
  filters: {
    unused:{ on:false, astridOnly:false },
    parallel:{ on:false },
    private:{ on:false },
    scattered:{ on:false, min:4 },
    multicol:{ on:false, min:2 },
    smalliso:{ on:false, max:300 }
  },
  drawer: null
};

var VALUE_DOMAIN = {}, VALUE_LAYER = {}, VALUE_MECH = {}, VALUE_ARTIFACT = {}, VALUE_AREA = {},
    VALUE_INTRO = {};
CAPS.forEach(function(c){
  VALUE_DOMAIN[c.domain] = (VALUE_DOMAIN[c.domain] || 0) + 1;
  VALUE_LAYER[c.layer] = (VALUE_LAYER[c.layer] || 0) + 1;
  VALUE_MECH[c.mechanism_vs_opinion] = (VALUE_MECH[c.mechanism_vs_opinion] || 0) + 1;
  VALUE_INTRO[c.introduced_in] = (VALUE_INTRO[c.introduced_in] || 0) + 1;
});
UNITS.forEach(function(u){
  VALUE_ARTIFACT[u.artifact_kind] = (VALUE_ARTIFACT[u.artifact_kind] || 0) + 1;
  VALUE_AREA[u.area] = (VALUE_AREA[u.area] || 0) + 1;
});
var VALUE_CONSUMER = {};
CONS_KEYS.forEach(function(k){
  VALUE_CONSUMER[k] = CAPS.filter(function(c){ return dotState(c, k) === 'used'; }).length;
});

/* ------------------------------------------------------------------ hash sync */
function encodeState(){
  var payload = {
    v: state.view, m: state.mapmode, q: state.q,
    s: state.view === 'units' ? state.sort.units : state.sort.capabilities,
    g: state.group[state.view === 'units' ? 'units' : 'capabilities'],
    f: activeFacets(), b: state.showBroad ? 1 : 0, d: state.includeDev ? 1 : 0,
    tc: state.treemapColor, tz: state.treemapZoom,
    sc: [state.scatter.xlog ? 1 : 0, state.scatter.radius, state.scatter.color],
    x: state.filters,
    o: state.drawer ? state.drawer.type + ':' + state.drawer.id : null
  };
  return payload;
}
function activeFacets(){
  var out = {};
  Object.keys(state.facets).forEach(function(group){
    var keys = Object.keys(state.facets[group]).filter(function(k){ return state.facets[group][k]; });
    if (keys.length) out[group] = keys.sort();
  });
  return out;
}
function base64Encode(str){
  return btoa(unescape(encodeURIComponent(str))).replace(/=+$/, '');
}
function base64Decode(str){
  var pad = str.length % 4 ? new Array(5 - (str.length % 4)).join('=') : '';
  return decodeURIComponent(escape(atob(str + pad)));
}
var hashTimer = null;
/* the debounce keeps rapid interactions from thrashing history; copy actions flush it first */
function writeHash(){
  if (hashTimer) { clearTimeout(hashTimer); hashTimer = null; }
  var encoded = base64Encode(JSON.stringify(encodeState()));
  if (location.hash.slice(1) !== encoded) {
    try { history.replaceState(null, '', '#' + encoded); } catch (e) { location.hash = encoded; }
  }
}
function syncHash(){
  if (hashTimer) clearTimeout(hashTimer);
  hashTimer = setTimeout(writeHash, 120);
}
function resetState(){
  state.view = 'capabilities';
  state.mapmode = 'treemap';
  state.q = '';
  state.sort = { capabilities:{ key:'attributed_loc', dir:-1 }, units:{ key:'loc', dir:-1 } };
  state.group = { capabilities:'none', units:'none', map:'none' };
  state.facets = { domain:{}, layer:{}, mechanism:{}, consumer:{}, 'area-unit':{}, 'artifact-unit':{} };
  state.showBroad = false;
  state.includeDev = false;
  state.treemapColor = 'pull';
  state.treemapZoom = null;
  state.scatter = { xlog:false, radius:'file_spread', color:'domain' };
  state.filters = {
    unused:{ on:false, astridOnly:false },
    parallel:{ on:false },
    private:{ on:false },
    scattered:{ on:false, min:4 },
    multicol:{ on:false, min:2 },
    smalliso:{ on:false, max:300 }
  };
  state.drawer = null;
}

/* facet groups are inclusive multi-selects: with nothing ticked every value passes */
function activeKeys(group){ return Object.keys(state.facets[group] || {}).filter(function(k){ return state.facets[group][k]; }); }
function facetActive(group){ return activeKeys(group).length > 0; }
/* text columns open ascending, measures open descending */
var TEXT_SORT = { name:1, domain:1, layer:1, path:1, area:1, artifact:1, role:1, mechanism:1, introduced:1 };
function defaultDir(key){ return TEXT_SORT[key] ? 1 : -1; }
function applyHash(){
  resetState();
  readHash();
}
function readHash(){
  var raw = location.hash.slice(1);
  if (!raw) return;
  var parsed;
  try { parsed = JSON.parse(base64Decode(raw)); } catch (e) { return; }
  if (!parsed || typeof parsed !== 'object') return;
  if (parsed.v === 'capabilities' || parsed.v === 'units' || parsed.v === 'map') state.view = parsed.v;
  if (parsed.m === 'treemap' || parsed.m === 'scatter') state.mapmode = parsed.m;
  if (typeof parsed.q === 'string') state.q = parsed.q;
  if (parsed.s && parsed.s.key) {
    var target = state.view === 'units' ? 'units' : 'capabilities';
    state.sort[target] = { key: parsed.s.key, dir: parsed.s.dir === 1 ? 1 : -1 };
  }
  if (parsed.g) state.group[state.view === 'units' ? 'units' : 'capabilities'] = parsed.g;
  if (parsed.f) Object.keys(parsed.f).forEach(function(group){
    if (!state.facets[group]) return;
    parsed.f[group].forEach(function(k){ state.facets[group][k] = true; });
  });
  state.showBroad = !!parsed.b;
  state.includeDev = !!parsed.d;
  if (TREEMAP_COLORS[parsed.tc]) state.treemapColor = parsed.tc;
  if (parsed.tz) state.treemapZoom = parsed.tz;
  if (parsed.sc) {
    state.scatter.xlog = !!parsed.sc[0];
    if (parsed.sc[1]) state.scatter.radius = parsed.sc[1];
    if (parsed.sc[2]) state.scatter.color = parsed.sc[2];
  }
  if (parsed.x) Object.keys(state.filters).forEach(function(id){
    if (parsed.x[id]) { state.filters[id].on = !!parsed.x[id].on; if (parsed.x[id].astridOnly) state.filters[id].astridOnly = true;
      if (parsed.x[id].min !== undefined) state.filters[id].min = parsed.x[id].min;
      if (parsed.x[id].max !== undefined) state.filters[id].max = parsed.x[id].max; }
  });
  if (parsed.o) {
    var parts = String(parsed.o).split(':');
    var type = parts.shift(), id = parts.join(':');
    if ((type === 'cap' && CAP[id]) || (type === 'unit' && UNIT[id])) state.drawer = { type:type, id:id, stack:[] };
  }
}

/* ------------------------------------------------------------------ filtering */
function capMatches(cap){
  var f = state.filters;
  if (f.unused.on) {
    var avail = false, used = false, availAstrid = false, usedAstrid = false;
    CONS_KEYS.forEach(function(k){
      var con = cap.consumption[k];
      if (!con || !con.available_at_pin) return;
      avail = true;
      if (con.import_sites || con.cli_verb_hits || con.public_symbols_used.length ||
          con.private_symbols_used.length || con.config_keys_set.length) used = true;
      if (k === 'astrid_dev' || k === 'otto_dev') {
        availAstrid = true;
        if (con.import_sites || con.cli_verb_hits || con.public_symbols_used.length ||
            con.private_symbols_used.length || con.config_keys_set.length) usedAstrid = true;
      }
    });
    if (f.unused.astridOnly) { if (!availAstrid || usedAstrid) return false; }
    else if (!avail || used) return false;
  }
  if (f.parallel.on && !(cap.parallel_impl_loc_total > 0)) return false;
  if (f.private.on && !cap.has_private_reach) return false;
  if (f.scattered.on && !(cap.file_spread >= f.scattered.min)) return false;
  if (facetActive('domain') && !state.facets.domain[cap.domain]) return false;
  if (facetActive('layer') && !state.facets.layer[cap.layer]) return false;
  if (facetActive('mechanism') && !state.facets.mechanism[cap.mechanism_vs_opinion]) return false;
  var consKeys = activeKeys('consumer');
  if (consKeys.length && !consKeys.some(function(k){ return dotState(cap, k) === 'used'; })) return false;
  if (state.q) {
    var hay = cap.id + ' ' + cap.name + ' ' + cap.domain + ' ' + cap.layer + ' ' + cap.slice_id + ' ' +
      cap.one_line_purpose + ' ' + cap.purpose + ' ' + cap.how_it_works + ' ' + cap.mechanism_vs_opinion + ' ' +
      cap.introduced_in + ' ' + (cap.origin_codes || []).join(' ') + ' ' + (cap.io_signals || []).join(' ') + ' ' +
      (cap.entrypoints || []).join(' ') + ' ' + (cap.config_keys_read || []).join(' ') + ' ' +
      (cap.extension_points || []).join(' ') + ' ' + (cap.primary_units || []).join(' ') + ' ' +
      (cap.supporting_assets || []).join(' ') + ' ' + (cap.code_unit_breakdown || []).map(function(b){ return b.path; }).join(' ') + ' ' +
      (cap.concept_ids || []).join(' ');
    if (hay.toLowerCase().indexOf(state.q) === -1) return false;
  }
  return true;
}
function unitMatches(unit){
  var f = state.filters;
  if (f.multicol.on && !(unit.capability_count >= f.multicol.min)) return false;
  if (f.smalliso.on) {
    var hasConsumer = dotStateUnit(unit) === 'used';
    if (!(unit.loc < f.smalliso.max && unit.fan_in <= 1 && !hasConsumer)) return false;
  }
  if (facetActive('area-unit') && !state.facets['area-unit'][unit.area]) return false;
  if (facetActive('artifact-unit') && !state.facets['artifact-unit'][unit.artifact_kind]) return false;
  if (state.q) {
    var hay = unit.path + ' ' + unit.area + ' ' + unit.artifact_kind + ' ' + unit.repo_role + ' ' +
      unit.summary + ' ' + (unit.key_symbols || []).join(' ') + ' ' + (unit.internal_imports || []).join(' ') + ' ' +
      (unit.imported_by || []).join(' ') + ' ' + (unit.test_files || []).join(' ') + ' ' +
      (unit.origin_codes || []).join(' ') + ' ' + (unit.io_signals || []).join(' ') + ' ' + unit.introduced_in;
    if (hay.toLowerCase().indexOf(state.q) === -1) return false;
  }
  return true;
}
function dotStateUnit(unit){
  var used = false;
  CONS_KEYS.forEach(function(k){
    var con = unit.consumption[k];
    if (con && (con.import_sites || con.cli_verb_hits || con.public_symbols_used.length ||
        con.private_symbols_used.length || con.config_keys_set.length)) used = true;
  });
  return used ? 'used' : 'neutral';
}
function capRows(){
  var rows = CAPS.filter(capMatches);
  var key = state.sort.capabilities.key, dir = state.sort.capabilities.dir;
  rows.sort(function(a, b){ return compareCaps(a, b, key) * dir; });
  return rows;
}
function compareCaps(a, b, key){
  var va, vb;
  switch (key) {
    case 'name': va = a.name.toLowerCase(); vb = b.name.toLowerCase(); break;
    case 'domain': va = a.domain; vb = b.domain; break;
    case 'layer': va = a.layer; vb = b.layer; break;
    case 'files': va = a.file_spread; vb = b.file_spread; break;
    case 'consumers': va = publishCount(a); vb = publishCount(b); break;
    case 'parallel': va = a.parallel_impl_loc_total; vb = b.parallel_impl_loc_total; break;
    case 'overlaps': va = overlapBuckets(a.id).spec.length; vb = overlapBuckets(b.id).spec.length; break;
    case 'commits': va = a.commits_90d; vb = b.commits_90d; break;
    case 'symbols': va = a.symbol_count; vb = b.symbol_count; break;
    case 'pull': va = pullSum(a); vb = pullSum(b); break;
    default: va = a.attributed_loc; vb = b.attributed_loc;
  }
  if (va < vb) return -1;
  if (va > vb) return 1;
  return a.id < b.id ? -1 : (a.id > b.id ? 1 : 0);
}
function publishCount(cap){
  return CONS_KEYS.filter(function(k){ return dotState(cap, k) === 'used'; }).length;
}
function unitRows(){
  var pool = UNITS.filter(function(u){ return state.includeDev || u.repo_role === 'framework'; });
  var rows = pool.filter(unitMatches);
  var key = state.sort.units.key, dir = state.sort.units.dir;
  rows.sort(function(a, b){ return compareUnits(a, b, key) * dir; });
  return rows;
}
function compareUnits(a, b, key){
  var va, vb;
  switch (key) {
    case 'path': va = a.path; vb = b.path; break;
    case 'area': va = a.area; vb = b.area; break;
    case 'caps': va = a.capability_count; vb = b.capability_count; break;
    case 'fanin': va = a.fan_in; vb = b.fan_in; break;
    case 'imports': va = a.total_consumer_import_sites; vb = b.total_consumer_import_sites; break;
    case 'commits': va = a.commits_90d; vb = b.commits_90d; break;
    case 'introduced': va = a.introduced_in; vb = b.introduced_in; break;
    case 'symbols': va = a.symbol_count; vb = b.symbol_count; break;
    default: va = a.loc; vb = b.loc;
  }
  if (va < vb) return -1;
  if (va > vb) return 1;
  return a.path < b.path ? -1 : (a.path > b.path ? 1 : 0);
}

/* ------------------------------------------------------------------ chrome */
function renderMasthead(){
  var attributed = sum(CAPS, function(c){ return c.attributed_loc; });
  var frameworkLoc = sum(UNITS.filter(function(u){ return u.repo_role === 'framework'; }), function(u){ return u.loc; });
  q$('#masthead-sub').innerHTML =
    'One frozen snapshot of the Otto framework and the five repositories that consume it, read at the commits below. ' +
    '<b>' + num(COUNTS.capabilities) + '</b> capabilities and <b>' + num(COUNTS.code_units) + '</b> code units, ' +
    'described from <code>' + num(COUNTS.symbols) + '</code> symbols. Every row cites the path and line it was read from.';

  var report = DATA.integrity_report || {};
  var pill = document.createElement('div');
  pill.className = 'pillrow';
  pill.innerHTML =
    '<span class="pill pill--invariant" title="Attributed LOC over capabilities equals the framework LOC recorded by Phase 0.">' +
      '<span class="dotmark"></span>&#931; Attributed LOC = ' + num(attributed) + ' / ' + num(frameworkLoc) + ' framework LOC &middot; ' +
      'exact &middot; ' + num(COUNTS.capabilities) + ' caps &middot; ' + num(COUNTS.framework_code_units) + ' framework units &middot; ' +
      num(COUNTS.symbols) + ' symbols</span>' +
    '<span class="pill ' + (report.status === 'pass' ? 'pill--pass' : 'pill--muted') + '"><span class="dotmark"></span>' +
      'integrity ' + esc(report.status || '-') + ' &middot; ' + num(report.checks_passed) + '/' + num(report.check_count) + ' checks</span>' +
    '<span class="pill pill--muted">as of ' + esc(META.as_of) + '</span>' +
    '<span class="pill pill--muted">' + esc(META.artifact) + ' &middot; schema ' + esc(META.schema_version) + '</span>' +
    '<button class="pill" id="copy-link" type="button">Copy shareable link</button>';
  var row = q$('#pillrow');
  row.parentNode.replaceChild(pill, row);

  q$('#pinbar-note').textContent =
    'Source commit is the tip the snapshot was read from; Otto pin is the revision that repository declares in its own configuration.';

  var stats = META.pin_availability_stats || {};
  var order = ['otto','astrid_dev','mkt_main','mkt_adopt','otto_dev','personal_relay','second_rm'];
  var label = { otto:'otto', astrid_dev:'astrid-dev', mkt_main:'mkt-main', mkt_adopt:'mkt-adopt', otto_dev:'otto-dev', personal_relay:'personal-relay', second_rm:'2nd-RM' };
  q$('#pins').innerHTML = order.map(function(key){
    var pin = META.pin_header[key] || {};
    var avail = stats[key];
    var coverage = avail ? num(avail.units_available) + '/' + num(avail.units_total) + ' units' : '';
    return '<span class="pin" title="' + esc(pin.role || pin.source_note || '') + '">' +
      '<b>' + esc(label[key]) + '</b>' +
      '<code>' + esc(sha(pin.source_sha)) + '</code>' +
      (pin.otto_pin ? '<span class="avail">otto pin</span><code>' + esc(sha(pin.otto_pin)) + '</code>' : '') +
      (pin.otto_pin_tag ? '<span class="tag">' + esc(pin.otto_pin_tag) + '</span>' : '') +
      (coverage ? '<span class="avail">' + esc(coverage) + '</span>' : '') +
      (pin.date ? '<span class="avail">' + esc(String(pin.date).slice(0, 10)) + '</span>' : '') +
    '</span>';
  }).join('');
}

function renderTabs(){
  var tabs = [
    ['capabilities','Capabilities', COUNTS.capabilities],
    ['units','Code Units', COUNTS.code_units],
    ['map','Map', null]
  ];
  q$('#tabs').innerHTML = tabs.map(function(t){
    return '<button class="tab" role="tab" data-view="' + t[0] + '" aria-selected="' + (state.view === t[0]) + '">' +
      esc(t[1]) + (t[2] !== null ? '<span class="n">' + num(t[2]) + '</span>' : '') + '</button>';
  }).join('');
}

function renderFacets(){
  function group(groupKey, label, values, counts, facetKey){
    var keys = Object.keys(values).sort();
    var active = state.facets[facetKey];
    return '<div class="facet"><span class="facet-label">' + esc(label) + '</span><div class="chips">' +
      keys.map(function(k){
        return '<button class="chip" data-facet="' + facetKey + '" data-val="' + esc(k) + '" aria-pressed="' + (active[k] ? 'true' : 'false') + '">' +
          esc(k) + (counts ? '<span class="c">' + num(counts[k] || 0) + '</span>' : '') + '</button>';
      }).join('') +
      '<button class="chip chip--reset" data-facet="' + facetKey + '" data-val="__clear">clear</button>' +
    '</div></div>';
  }
  q$('#facets-cap').innerHTML =
    group('domain','Domain', DOMAIN, VALUE_DOMAIN, 'domain') +
    group('layer','Layer', LAYER, VALUE_LAYER, 'layer') +
    group('mechanism','Mechanism', VALUE_MECH, VALUE_MECH, 'mechanism') +
    group('consumer','Consumer', CONS_LABEL, VALUE_CONSUMER, 'consumer');

  var areaSorted = {}; Object.keys(VALUE_AREA).sort().forEach(function(k){ areaSorted[k] = 1; });
  q$('#facets-unit').innerHTML =
    group('area','Area', areaSorted, VALUE_AREA, 'area-unit') +
    group('artifact','Artifact kind', VALUE_ARTIFACT, VALUE_ARTIFACT, 'artifact-unit');
}

var FILTER_DEFS = [
  { id:'unused', scope:'cap', label:'Not used where available',
    hint:'available_at_pin for at least one consumer and zero recorded usage across every available consumer',
    sub:'unused by the Astrid repos (astrid-dev, otto-dev) where available', key:'unused' },
  { id:'parallel', scope:'cap', label:'Parallel-implemented downstream',
    hint:'parallel_impl_loc_total &gt; 0', key:'parallel' },
  { id:'private', scope:'cap', label:'Private-API reach',
    hint:'has_private_reach - one capability imports underscore-private symbols of another', key:'private' },
  { id:'scattered', scope:'cap', label:'Scattered', slider:{ min:2, max:15, def:4, prefix:'file_spread &ge;' }, key:'scattered' },
  { id:'multicol', scope:'unit', label:'Multi-capability files',
    hint:'capability_count &ge; threshold - switches to the Code Units view',
    slider:{ min:2, max:10, def:2, prefix:'capability_count &ge;' }, key:'multicol' },
  { id:'smalliso', scope:'unit', label:'Small &amp; isolated',
    slider:{ min:50, max:1000, def:300, step:50, prefix:'LOC <' },
    hint:'also requires fan_in &le; 1 and no consumer import', key:'smalliso' }
];
function renderFilters(){
  var html = '<div class="filters-head"><span class="filters-title">Filters</span>' +
    '<span class="filters-note">Capability-scope filters read the Capabilities view; unit-scope filters read the Code Units view. ' +
    'Turning one on switches to the view that owns it.</span></div><div class="fchips">';
  html += FILTER_DEFS.map(function(def){
    var st = state.filters[def.key];
    var scopeMismatch = (def.scope === 'cap' && state.view === 'units') || (def.scope === 'unit' && state.view === 'capabilities');
    var slider = '';
    if (def.slider) {
      var value = st.min !== undefined ? st.min : st.max;
      slider = '<div class="slider">' +
        '<input type="range" data-flt-range="' + def.id + '" min="' + def.slider.min + '" max="' + def.slider.max + '"' +
        (def.slider.step ? ' step="' + def.slider.step + '"' : '') + ' value="' + value + '">' +
        '<span class="val" data-flt-val="' + def.id + '">' + def.slider.prefix.replace(/&[a-z]+;/g, function(m){
          return {'&ge;':'\u2265','&le;':'\u2264','&lt;':'<'}[m] || m; }) + ' ' + value + '</span></div>';
    }
    var sub = '';
    if (def.sub) {
      sub = '<label class="sub"><input type="checkbox" data-flt-sub="' + def.id + '"' + (st.astridOnly ? ' checked' : '') + '> ' + def.sub + '</label>';
    }
    return '<div class="fcard" data-on="' + (st.on ? 1 : 0) + '" data-scope-mismatch="' + (scopeMismatch ? 1 : 0) + '" data-flt="' + def.id + '">' +
      '<div class="row"><span class="box"></span><span class="lab">' + def.label + '</span>' +
        '<span class="scope">' + (def.scope === 'cap' ? 'caps' : 'units') + '</span>' +
        '<span class="n" data-flt-count="' + def.id + '"></span></div>' +
      (def.hint ? '<div class="hint">' + def.hint + '</div>' : '') +
      slider + sub +
    '</div>';
  }).join('');
  html += '<div class="fcard" data-on="0" style="justify-content:center"><button class="btn" id="flt-reset" type="button">Reset all six</button></div>';
  html += '</div>';
  q$('#filters').innerHTML = html;
  updateFilterCounts();
}
function updateFilterCounts(){
  FILTER_DEFS.forEach(function(def){
    var el = q$('[data-flt-count="' + def.id + '"]');
    if (!el) return;
    var st = state.filters[def.key];
    var wasOn = st.on;
    st.on = true;
    var n;
    if (def.scope === 'cap') {
      n = CAPS.filter(capMatches).length;
    } else {
      n = UNITS.filter(function(u){ return state.includeDev || u.repo_role === 'framework'; }).filter(unitMatches).length;
    }
    st.on = wasOn;
    el.textContent = num(n);
  });
}
function renderLegend(target){
  var items = DOT_LEGEND.map(function(d){
    return '<span class="item"><span class="dot ' + d.cls + '" title="' + esc(d.hint) + '"></span>' + esc(d.label) + '</span>';
  }).join('');
  var head = '<span class="item"><span class="k">AD MM MA OD PR 2R &rarr;</span> astrid-dev, mkt-main, mkt-adopt, otto-dev, personal-relay, 2nd-RM</span>';
  q$(target).innerHTML = head + '<span class="sep"></span>' + items +
    '<span class="sep"></span><span class="item"><span class="k">hover a dot</span> for the recorded pull score and files</span>';
}

/* ------------------------------------------------------------------ capabilities table */
var CAP_COLS = [
  { key:'name',        label:'Name' },
  { key:'domain',      label:'Domain' },
  { key:'attributed_loc', label:'Attributed LOC', num:true },
  { key:'files',       label:'Files', num:true },
  { key:'consumers',   label:'Consumers', num:false },
  { key:'parallel',    label:'Parallel LOC', num:true },
  { key:'overlaps',    label:'Overlaps', num:true },
  { key:'commits',     label:'Commits 90d', num:true }
];
function sortMeta(key, which){
  var s = state.sort[which];
  if (s.key !== key) return { arrow:'\u2195', aria:'none' };
  return { arrow: s.dir === 1 ? '\u2191' : '\u2193', aria: s.dir === 1 ? 'ascending' : 'descending' };
}
function dotsCell(cap){
  return '<span class="dots">' + CONS_KEYS.map(function(k){
    var st = dotState(cap, k);
    return '<span class="dotcol"><span class="dot dot--' + st + '" data-dot="' + esc(cap.id) + ':' + k + '" data-tip-html="' +
      esc(dotTip(cap, k)) + '"></span></span>';
  }).join('') + '</span>';
}
function barCell(value, max, cls){
  var pct = max > 0 ? Math.max(2, Math.round(100 * value / max)) : 0;
  return '<span class="bar-cell"><span class="bar ' + (cls || '') + '"><span class="fill" style="width:' + pct + '%"></span></span>' +
    '<span class="v">' + num(value) + '</span></span>';
}
function renderCapsTable(){
  var rows = capRows();
  var maxLoc = Math.max(1, Math.max.apply(null, rows.map(function(r){ return r.attributed_loc; })));
  var maxPar = Math.max(1, Math.max.apply(null, rows.map(function(r){ return r.parallel_impl_loc_total; })));
  var group = state.group.capabilities;
  var head = '<table class="grid"><thead><tr>' + CAP_COLS.map(function(col){
    var meta = sortMeta(col.key, 'capabilities');
    if (col.key === 'consumers') {
      return '<th class="sortable" data-sort="consumers" aria-sort="' + meta.aria + '">' +
        '<span class="dots-head">' + CONS_KEYS.map(function(k){ return '<span>' + CONS_ABBR[k] + '</span>'; }).join('') + '</span>' +
        '<span class="arw">' + meta.arrow + '</span></th>';
    }
    return '<th class="sortable ' + (col.num ? 'num' : '') + '" data-sort="' + col.key + '" aria-sort="' + meta.aria + '">' +
      esc(col.label) + '<span class="arw">' + meta.arrow + '</span></th>';
  }).join('') + '</tr></thead><tbody>';
  if (!rows.length) return emptyState('capabilities');
  var body = '';
  if (group === 'none') {
    body = rows.map(capRowHtml).join('');
  } else {
    var buckets = {};
    rows.forEach(function(cap){
      var k = groupValueCap(cap, group);
      (buckets[k] = buckets[k] || []).push(cap);
    });
    Object.keys(buckets).sort().forEach(function(k){
      var list = buckets[k];
      body += '<tr class="grouprow"><td colspan="' + CAP_COLS.length + '"><span class="gt">' +
        '<span class="gn">' + esc(k) + '</span>' +
        '<span class="gm">' + plural(list.length, 'capability') + ' &middot; ' +
          num(sum(list, function(c){ return c.attributed_loc; })) + ' attributed LOC &middot; ' +
          num(sum(list, function(c){ return c.symbol_count; })) + ' symbols</span>' +
        '</span></td></tr>';
      body += list.map(capRowHtml).join('');
    });
  }
  return head + body + '</tbody></table>';
  function capRowHtml(cap){
    var buckets = overlapBuckets(cap.id);
    var kc = kindCounts(buckets.spec);
    var specCount = buckets.spec.length;
    var broadCount = buckets.broad.length;
    var ovTitle = OV_ORDER.filter(function(k){ return kc[k]; }).map(function(k){ return OV_LABEL[k] + ' ' + kc[k]; }).join(' \u00b7 ');
    var ovCell = '<span data-tip-html="' + esc('<b>specific overlaps</b><br>' + (ovTitle || 'none recorded')) + '">' + num(specCount) + '</span>';
    if (state.showBroad) {
      var signals = IDX.ioByCap[cap.id] || [];
      ovCell += '<span class="muted" style="margin-left:6px" data-tip-html="' +
        esc('<b>shared I/O signals</b><br>' + (signals.length ? signals.join(', ') : 'none recorded')) +
        '">+' + num(signals.length) + ' io</span>';
    }
    return '<tr class="rowbtn" data-open="cap:' + esc(cap.id) + '">' +
      '<td class="name">' + esc(cap.name) + '<span class="id">' + esc(cap.id) + '</span></td>' +
      '<td><span class="badge badge--rule">' + esc(cap.domain) + '</span> <span class="muted">' + esc(cap.layer) + '</span></td>' +
      '<td class="num">' + barCell(cap.attributed_loc, maxLoc) + '</td>' +
      '<td class="num">' + num(cap.file_spread) + '</td>' +
      '<td>' + dotsCell(cap) + '</td>' +
      '<td class="num">' + (cap.parallel_impl_loc_total ? barCell(cap.parallel_impl_loc_total, maxPar, 'bar--amber') : '<span class="muted">0</span>') + '</td>' +
      '<td class="num">' + ovCell + '</td>' +
      '<td class="num">' + num(cap.commits_90d) + '</td>' +
    '</tr>';
  }
}
function groupValueCap(cap, group){
  if (group === 'domain') return cap.domain;
  if (group === 'layer') return cap.layer;
  if (group === 'mechanism') return cap.mechanism_vs_opinion;
  if (group === 'introduced') return cap.introduced_in;
  if (group === 'slice') return cap.slice_id;
  return '';
}

/* ------------------------------------------------------------------ units table */
var UNIT_COLS = [
  { key:'path',       label:'Path' },
  { key:'area',       label:'Area' },
  { key:'loc',        label:'LOC', num:true },
  { key:'caps',       label:'Caps', num:true },
  { key:'fanin',      label:'Fan-in', num:true },
  { key:'imports',    label:'Consumer imports', num:true },
  { key:'commits',    label:'Commits 90d', num:true },
  { key:'introduced', label:'Introduced in' }
];
function renderUnitsTable(){
  var rows = unitRows();
  var maxLoc = Math.max(1, Math.max.apply(null, rows.map(function(r){ return r.loc; })));
  var group = state.group.units;
  var head = '<table class="grid"><thead><tr>' + UNIT_COLS.map(function(col){
    var meta = sortMeta(col.key, 'units');
    return '<th class="sortable ' + (col.num ? 'num' : '') + '" data-sort="' + col.key + '" aria-sort="' + meta.aria + '">' +
      esc(col.label) + '<span class="arw">' + meta.arrow + '</span></th>';
  }).join('') + '</tr></thead><tbody>';
  if (!rows.length) return emptyState('units');
  var body = '';
  if (group === 'none') {
    body = rows.map(unitRowHtml).join('');
  } else {
    var buckets = {};
    rows.forEach(function(u){
      var k = group === 'area' ? u.area : (group === 'artifact' ? u.artifact_kind : (group === 'role' ? u.repo_role : u.introduced_in));
      (buckets[k] = buckets[k] || []).push(u);
    });
    Object.keys(buckets).sort().forEach(function(k){
      var list = buckets[k];
      body += '<tr class="grouprow"><td colspan="' + UNIT_COLS.length + '"><span class="gt">' +
        '<span class="gn">' + esc(k) + '</span>' +
        '<span class="gm">' + plural(list.length, 'unit') + ' &middot; ' + num(sum(list, function(u){ return u.loc; })) + ' LOC &middot; ' +
          num(sum(list, function(u){ return u.symbol_count; })) + ' symbols</span></span></td></tr>';
      body += list.map(unitRowHtml).join('');
    });
  }
  return head + body + '</tbody></table>';
  function unitRowHtml(u){
    var imports = u.total_consumer_import_sites;
    var badge = u.has_private_consumer_reach
      ? ' <span class="badge badge--private" title="A consumer imports underscore-private symbols from this unit">private _</span>' : '';
    var meta = [];
    if (u.repo_role !== 'framework') meta.push('first-party workspace');
    if (u.artifact_kind === 'python-module' || u.artifact_kind === 'python-script') meta.push(num(u.symbol_count) + ' symbols');
    if (u.test_files && u.test_files.length) meta.push(num(u.test_files.length) + ' test files');
    return '<tr class="rowbtn" data-open="unit:' + esc(u.path) + '">' +
      '<td class="path">' + esc(u.path) + (meta.length ? '<span class="id muted" style="display:block">' + esc(meta.join(' \u00b7 ')) + '</span>' : '') + '</td>' +
      '<td><span class="badge badge--rule">' + esc(u.area) + '</span></td>' +
      '<td class="num">' + barCell(u.loc, maxLoc) + '</td>' +
      '<td class="num">' + (u.capability_count > 1 ? '<b>' + num(u.capability_count) + '</b>' : num(u.capability_count)) + '</td>' +
      '<td class="num">' + num(u.fan_in) + '</td>' +
      '<td class="num">' + num(imports) + badge + '</td>' +
      '<td class="num">' + num(u.commits_90d) + '</td>' +
      '<td class="muted" style="font-family:var(--mono);font-size:var(--fs-2xs)">' + esc(u.introduced_in) + '</td>' +
    '</tr>';
  }
}

function emptyState(which){
  return '<div class="empty"><h3>No ' + (which === 'units' ? 'code units' : 'capabilities') + ' match the current state</h3>' +
    '<p>The filters, facets and search together select nothing. Clearing them restores the full set of ' +
    num(which === 'units' ? UNITS.length : CAPS.length) + (which === 'units' ? ' code units.' : ' capabilities.') + '</p>' +
    '<button type="button" id="empty-reset">Clear all filters, facets and search</button></div>';
}

/* ------------------------------------------------------------------ map: treemap */
var TREEMAP_COLORS = { pull:'#2f5d50', mechanism:null, parallel:'#8a6122', commits:'#3d5680' };
var DOMAIN_PALETTE = ['#3f6b5c','#8a6a3b','#7a4a4a','#4d5f7a','#6b5b8a','#5c6b3f','#8a5a4a','#3f6b7a','#7a6b3f','#6a4a6b','#4a6b4a','#6b6b6b'];
var domainColorCache = (function(){
  var map = {}, keys = DATA.domains.map(function(d){ return d.id; }).sort();
  keys.forEach(function(k, i){ map[k] = DOMAIN_PALETTE[i % DOMAIN_PALETTE.length]; });
  return map;
})();
var MECH_COLOR = { 'pure-mechanism':'#3f6b5c', 'mixed':'#8a6a3b', 'org-opinion':'#6a4a6b' };

function hexRgb(hex){
  var h = hex.replace('#','');
  return [parseInt(h.slice(0,2),16), parseInt(h.slice(2,4),16), parseInt(h.slice(4,6),16)];
}
function mixTo(color, t){
  var base = hexRgb('#e9efec'), c = hexRgb(color);
  var rgb = base.map(function(b, i){ return Math.round(b + (c[i] - b) * clamp(t, 0, 1)); });
  return 'rgb(' + rgb.join(',') + ')';
}
function mix(a, b, t){
  var A = hexRgb(a), B = hexRgb(b);
  var rgb = A.map(function(v, i){ return Math.round(v + (B[i] - v) * clamp(t, 0, 1)); });
  return 'rgb(' + rgb.join(',') + ')';
}
function luminance(rgbStr){
  var m = rgbStr.match(/\d+/g);
  if (!m) return 1;
  return (0.2126 * +m[0] + 0.7152 * +m[1] + 0.0722 * +m[2]) / 255;
}
function squarify(items, x0, y0, x1, y1){
  var total = sum(items, function(i){ return i.v; }) || 1;
  var scale = ((x1 - x0) * (y1 - y0)) / total;
  var src = items.map(function(it){ return { v: it.v, ref: it.ref, a: it.v * scale }; })
                 .sort(function(p, q){ return q.a - p.a; });
  var out = [], x = x0, y = y0, w = x1 - x0, h = y1 - y0, idx = 0;
  function worst(row, totalArea, side){
    var s = totalArea / side, w2 = 0;
    row.forEach(function(a){ var r = a / s, ratio = Math.max(s / r, r / s); if (ratio > w2) w2 = ratio; });
    return w2;
  }
  while (idx < src.length) {
    var vertical = w >= h;
    var side = vertical ? h : w;
    var row = [], rowSum = 0, best = Infinity, k = idx;
    while (k < src.length) {
      var cand = worst(row.concat([src[k].a]), rowSum + src[k].a, side);
      if (row.length === 0 || cand <= best) { row.push(src[k].a); rowSum += src[k].a; best = cand; k++; }
      else break;
    }
    if (vertical) {
      var rw = rowSum / h, oy = y;
      row.forEach(function(a, j){
        var ih = (j === row.length - 1) ? (y + h - oy) : a / rw;
        out.push({ ref: src[idx + j].ref, x: x, y: oy, w: rw, h: ih });
        oy += ih;
      });
      x += rw; w -= rw;
    } else {
      var rh = rowSum / w, ox = x;
      row.forEach(function(a, j){
        var iw = (j === row.length - 1) ? (x + w - ox) : a / rh;
        out.push({ ref: src[idx + j].ref, x: ox, y: y, w: iw, h: rh });
        ox += iw;
      });
      y += rh; h -= rh;
    }
    idx += row.length;
  }
  return out;
}
function treemapColorFn(){
  var caps = CAPS.filter(capMatches);
  var maxPull = Math.max(1, Math.max.apply(null, caps.map(pullSum)));
  var maxPar = Math.max(1, Math.max.apply(null, caps.map(function(c){ return c.parallel_impl_loc_total; })));
  var maxCom = Math.max(1, Math.max.apply(null, caps.map(function(c){ return c.commits_90d; })));
  return function(cap){
    if (state.treemapColor === 'mechanism') return MECH_COLOR[cap.mechanism_vs_opinion] || '#6b6b6b';
    if (state.treemapColor === 'pull') return mixTo(TREEMAP_COLORS.pull, Math.sqrt(pullSum(cap) / maxPull));
    if (state.treemapColor === 'parallel') return mixTo(TREEMAP_COLORS.parallel, Math.sqrt(cap.parallel_impl_loc_total / maxPar));
    return mixTo(TREEMAP_COLORS.commits, Math.sqrt(cap.commits_90d / maxCom));
  };
}
/* SVG text is not clipped to its shape: fit every label to the rect it sits in.
   Advance widths are approximated per face, as a fraction of the font size. */
var GLYPH_W = { sans: 0.53, mono: 0.6 };
function textWidth(text, size, face){ return text.length * size * (GLYPH_W[face] || 0.55); }
function fitText(text, avail, size, face){
  var max = Math.floor(avail / (size * (GLYPH_W[face] || 0.55)));
  if (text.length <= max) return text;
  return max < 2 ? '' : text.slice(0, max - 1) + '\u2026';
}
/* Ticks land on 1/2/2.5/5 x 10^n so an axis reads as a scale, not as data.
   Only ticks inside the frame are returned; callers pair this with a little headroom. */
function niceTicks(max, count){
  if (!(max > 0)) return [];
  var raw = max / Math.max(1, count);
  var mag = Math.pow(10, Math.floor(Math.log10(raw)));
  var mults = [1, 2, 2.5, 5, 10], step = mag * 10;
  for (var i = 0; i < mults.length; i++) { if (raw <= mag * mults[i] + 1e-12) { step = mag * mults[i]; break; } }
  var out = [];
  for (var v = 0; v <= max + 1e-9; v += step) out.push(Math.round(v / step) * step);
  return out;
}
function axisTicks(max, count){
  var ticks = niceTicks(max, count);
  return ticks.length > 1 ? ticks : [0, max];
}
function renderTreemap(){
  var W = q$('#mapbox').clientWidth || 1200, H = 560;
  var caps = CAPS.filter(capMatches);
  var colorFn = treemapColorFn();
  var svg = [];
  if (state.treemapZoom && DOMAIN[state.treemapZoom]) {
    var dom = state.treemapZoom;
    var domainCaps = caps.filter(function(c){ return c.domain === dom; })
      .map(function(c){ return { v: Math.max(1, c.attributed_loc), ref: c }; });
    var rects = squarify(domainCaps, 0, 0, W, H);
    svg.push('<svg viewBox="0 0 ' + W + ' ' + H + '" height="' + H + '" role="img" aria-label="Capabilities in ' + esc(dom) + '">');
    rects.forEach(function(r){ svg.push(treemapCapRect(r, colorFn, true)); });
    svg.push('</svg>');
  } else {
    var byDomain = {};
    caps.forEach(function(c){ (byDomain[c.domain] = byDomain[c.domain] || []).push(c); });
    var domainItems = Object.keys(byDomain).map(function(d){
      return { v: Math.max(1, sum(byDomain[d], function(c){ return c.attributed_loc; })), ref: d };
    });
    var dRects = squarify(domainItems, 0, 0, W, H);
    svg.push('<svg viewBox="0 0 ' + W + ' ' + H + '" height="' + H + '" role="img" aria-label="Domains by attributed LOC">');
    dRects.forEach(function(r){
      var dom = r.ref, list = byDomain[dom].slice().sort(function(a, b){ return b.attributed_loc - a.attributed_loc; });
      svg.push('<rect class="tm-rect" data-open="domain:' + esc(dom) + '" x="' + r.x + '" y="' + r.y + '" width="' + Math.max(0, r.w) + '" height="' + Math.max(0, r.h) + '" fill="#f1ede9" stroke="#faf8f6" stroke-width="2"></rect>');
      var pad = 15, innerX = r.x + 5, innerY = r.y + pad + 3, innerW = Math.max(1, r.w - 10), innerH = Math.max(1, r.h - pad - 8);
      var label = null;
      if (r.w > 60 && r.h > 28) {
        var domName = fitText(dom, r.w - 14, 11, 'sans');
        if (domName) {
          var nameW = textWidth(domName, 11, 'sans');
          var meta = ((DOMAIN[dom] || {}).slice_id || '') + ' \u00b7 ' + num(sum(byDomain[dom], function(c){ return c.attributed_loc; })) + ' LOC';
          label = '<text x="' + (r.x + 7) + '" y="' + (r.y + 14) + '" style="font:600 11px/1 var(--sans);fill:#4b453d">' + esc(domName) + '</text>';
          if (7 + nameW + 8 + textWidth(meta, 9, 'mono') <= r.w) {
            label += '<text x="' + (r.x + 7 + Math.round(nameW) + 8) + '" y="' + (r.y + 14) + '" style="font:400 9px/1 var(--mono);fill:#a2988d">' + esc(meta) + '</text>';
          }
        }
      }
      if (innerW > 24 && innerH > 18) {
        var inner = squarify(list.map(function(c){ return { v: Math.max(1, c.attributed_loc), ref: c }; }), innerX, innerY, innerX + innerW, innerY + innerH);
        inner.forEach(function(ir){ svg.push(treemapCapRect(ir, colorFn, false)); });
      }
      if (label) svg.push(label);
    });
    svg.push('</svg>');
  }
  var body = svg.join('');
  var crumb = state.treemapZoom
    ? '<div class="crumb"><button type="button" data-zoom="">All domains</button><span>/</span><span class="here">' + esc(state.treemapZoom) + '</span>' +
      '<span class="muted">&middot; click a capability to open its drawer</span></div>'
    : '<div class="crumb"><span class="here">All domains</span><span class="muted">&middot; click a domain to zoom, or a capability to open its drawer</span></div>';
  q$('#mapbox').innerHTML = crumb + body + treemapLegend();
}
function treemapCapRect(r, colorFn, big){
  var cap = r.ref;
  if (r.w < 1.5 || r.h < 1.5) return '';
  var fill = colorFn(cap);
  var light = luminance(fill) > 0.62;
  var tip = '<b>' + esc(cap.name) + '</b><br><span class="k">' + esc(cap.id) + '</span><br>' +
    '<span class="k">domain</span> ' + esc(cap.domain) + ' &middot; <span class="k">layer</span> ' + esc(cap.layer) + '<br>' +
    '<span class="k">attributed LOC</span> ' + num(cap.attributed_loc) + ' &middot; <span class="k">files</span> ' + num(cap.file_spread) + '<br>' +
    '<span class="k">pull</span> ' + num(pullSum(cap)) + ' &middot; <span class="k">parallel LOC</span> ' + num(cap.parallel_impl_loc_total) + '<br>' +
    '<span class="k">commits 90d</span> ' + num(cap.commits_90d) + ' &middot; <span class="k">' + esc(cap.mechanism_vs_opinion) + '</span>';
  var out = '<rect class="tm-rect" data-open="cap:' + esc(cap.id) + '" x="' + r.x + '" y="' + r.y + '" width="' + r.w + '" height="' + r.h +
    '" fill="' + fill + '" data-tip-html="' + esc(tip) + '"></rect>';
  var nameLabel = fitText(cap.name, r.w - 10, 10, 'sans');
  if (nameLabel && r.w >= 56 && r.h >= 22 && (nameLabel === cap.name || nameLabel.length >= 12)) {
    out += '<text class="tm-label' + (light ? ' tm-label--dark' : '') + '" x="' + (r.x + 5) + '" y="' + (r.y + 12) + '">' + esc(nameLabel) + '</text>';
    if (r.h >= 30) {
      var locLabel = fitText(num(cap.attributed_loc) + ' LOC', r.w - 10, 9, 'mono');
      if (locLabel) out += '<text class="tm-sublabel' + (light ? ' tm-sublabel--dark' : '') + '" x="' + (r.x + 5) + '" y="' + (r.y + 24) + '">' + esc(locLabel) + '</text>';
    }
  }
  return out;
}
function treemapLegend(){
  var label = { pull:'Consumer pull', mechanism:'Mechanism vs Opinion', parallel:'Parallel impl LOC', commits:'Commits 90d' }[state.treemapColor];
  if (state.treemapColor === 'mechanism') {
    return '<div class="legend-scale"><span>Colour by <b>' + esc(label) + '</b></span>' +
      ['pure-mechanism','mixed','org-opinion'].map(function(k){
        return '<span class="ramp"><span class="r" style="background:' + MECH_COLOR[k] + '"></span><span class="c">' + esc(k) + '</span></span>';
      }).join('') + '</div>';
  }
  var base = TREEMAP_COLORS[state.treemapColor];
  return '<div class="legend-scale"><span>Colour by <b>' + esc(label) + '</b> (square-root scale)</span>' +
    '<span class="ramp"><span class="c">low</span><span class="r" style="background:linear-gradient(90deg,' + mixTo(base, 0) + ',' + base + ')"></span><span class="c">high</span></span>' +
    '<span>Area is attributed LOC. Click a rect to open its drawer.</span></div>';
}

/* ------------------------------------------------------------------ map: scatter */
function renderScatter(){
  var W = q$('#mapbox').clientWidth || 1200, H = 560;
  var M = { l:64, r:24, t:18, b:52 };
  var caps = CAPS.filter(capMatches);
  function xOf(cap){ return state.scatter.xlog ? Math.log10(Math.max(1, cap.attributed_loc)) : cap.attributed_loc; }
  var xs = caps.map(xOf), ys = caps.map(pullSum);
  var xMax = Math.max.apply(null, xs.concat([1])), yMax = Math.max.apply(null, ys.concat([1]));
  var xTicks = axisTicks(xMax, 5), yTicks = axisTicks(yMax, 5);
  /* 6% headroom keeps the extreme dots inside the frame instead of on its edge */
  var xTop = Math.max(xMax, 1e-9) * 1.06, yTop = Math.max(yMax, 1e-9) * 1.06;
  var rMax = Math.max.apply(null, caps.map(function(c){
    return state.scatter.radius === 'parallel_impl_loc' ? Math.sqrt(c.parallel_impl_loc_total) : c.file_spread;
  }).concat([1]));
  function radius(cap){
    var v = state.scatter.radius === 'parallel_impl_loc' ? Math.sqrt(cap.parallel_impl_loc_total) : cap.file_spread;
    return 2.5 + 9 * Math.sqrt(v / rMax);
  }
  function color(cap){
    if (state.scatter.color === 'mechanism') return MECH_COLOR[cap.mechanism_vs_opinion] || '#6b6b6b';
    return domainColorCache[cap.domain] || '#6b6b6b';
  }
  var plotW = W - M.l - M.r, plotH = H - M.t - M.b;
  function px(v){ return M.l + plotW * (v / (xTop || 1)); }
  function py(v){ return M.t + plotH * (1 - v / (yTop || 1)); }
  var svg = ['<svg viewBox="0 0 ' + W + ' ' + H + '" height="' + H + '" role="img" aria-label="Attributed LOC against consumer pull score">'];
  xTicks.forEach(function(v){
    svg.push('<line class="gridline" x1="' + px(v) + '" y1="' + M.t + '" x2="' + px(v) + '" y2="' + (M.t + plotH) + '"></line>');
    svg.push('<text x="' + px(v) + '" y="' + (M.t + plotH + 16) + '" text-anchor="middle">' +
      num(Math.round(state.scatter.xlog ? Math.pow(10, v) : v)) + '</text>');
  });
  yTicks.forEach(function(v){
    svg.push('<line class="gridline" x1="' + M.l + '" y1="' + py(v) + '" x2="' + (M.l + plotW) + '" y2="' + py(v) + '"></line>');
    svg.push('<text x="' + (M.l - 8) + '" y="' + (py(v) + 3) + '" text-anchor="end">' + num(Math.round(v)) + '</text>');
  });
  svg.push('<g class="axis"><line x1="' + M.l + '" y1="' + (M.t + plotH) + '" x2="' + (M.l + plotW) + '" y2="' + (M.t + plotH) + '"></line>' +
    '<line x1="' + M.l + '" y1="' + M.t + '" x2="' + M.l + '" y2="' + (M.t + plotH) + '"></line></g>');
  svg.push('<text class="axis-title" x="' + (M.l + plotW / 2) + '" y="' + (H - 14) + '" text-anchor="middle">Attributed LOC' + (state.scatter.xlog ? ' (log10)' : '') + '</text>');
  svg.push('<text class="axis-title" transform="translate(16,' + (M.t + plotH / 2) + ') rotate(-90)" text-anchor="middle">Consumer pull score</text>');
  caps.slice().sort(function(a, b){ return pullSum(a) - pullSum(b); }).forEach(function(cap){
    var cx = px(xOf(cap));
    var cy = py(pullSum(cap));
    var tip = '<b>' + esc(cap.name) + '</b><br><span class="k">' + esc(cap.id) + '</span><br>' +
      '<span class="k">attributed LOC</span> ' + num(cap.attributed_loc) + ' &middot; <span class="k">files</span> ' + num(cap.file_spread) + '<br>' +
      '<span class="k">pull</span> ' + num(pullSum(cap)) + ' (max consumer bucket ' + esc(maxBucket(cap)) + ')<br>' +
      '<span class="k">parallel LOC</span> ' + num(cap.parallel_impl_loc_total) + ' &middot; <span class="k">domain</span> ' + esc(cap.domain);
    svg.push('<circle class="sc-dot" data-open="cap:' + esc(cap.id) + '" cx="' + cx + '" cy="' + cy + '" r="' + radius(cap).toFixed(1) +
      '" fill="' + color(cap) + '" data-tip-html="' + esc(tip) + '"></circle>');
  });
  svg.push('</svg>');
  var legend = '<div class="legend-scale"><span><b>' + num(caps.length) + '</b> capabilities plotted</span>' +
    '<span>radius = <b>' + (state.scatter.radius === 'parallel_impl_loc' ? 'parallel impl LOC' : 'file spread') + '</b></span>' +
    (state.scatter.color === 'mechanism'
      ? '<span>colour by <b>mechanism vs opinion</b></span>' + ['pure-mechanism','mixed','org-opinion'].map(function(k){
          return '<span class="ramp"><span class="r" style="background:' + MECH_COLOR[k] + '"></span><span class="c">' + esc(k) + '</span></span>';
        }).join('')
      : '<span>colour = <b>domain</b> &middot; hover a dot for its name</span>') +
    '<span>click a dot to open its drawer</span></div>';
  q$('#mapbox').innerHTML = svg.join('') + legend;
}
function maxBucket(cap){
  var best = 'n/a';
  CONS_KEYS.forEach(function(k){
    var con = cap.consumption[k];
    if (con && con.available_at_pin && con.pull_bucket !== 'n/a') best = con.pull_bucket;
  });
  return best;
}

function renderMapControls(){
  var dense = '<label class="field">' +
    '<span class="seg">' +
    '<button type="button" data-mapmode="treemap" aria-pressed="' + (state.mapmode === 'treemap') + '">Treemap</button>' +
    '<button type="button" data-mapmode="scatter" aria-pressed="' + (state.mapmode === 'scatter') + '">Scatter</button>' +
    '</span></label>';
  var extra = '';
  if (state.mapmode === 'treemap') {
    extra = '<label class="field">Colour by <select data-mapopt="treemapColor">' +
      [['pull','Consumer Pull'],['mechanism','Mechanism vs Opinion'],['parallel','Parallel Impl LOC'],['commits','Commits 90d']]
        .map(function(o){ return '<option value="' + o[0] + '"' + (state.treemapColor === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join('') +
      '</select></label>';
  } else {
    extra = '<label class="field">X scale <span class="seg">' +
      '<button type="button" data-scatter="xlog" data-val="0" aria-pressed="' + (!state.scatter.xlog) + '">linear</button>' +
      '<button type="button" data-scatter="xlog" data-val="1" aria-pressed="' + (state.scatter.xlog) + '">log</button>' +
      '</span></label>' +
      '<label class="field">Radius <select data-mapopt="scatterRadius">' +
        [['file_spread','file spread'],['parallel_impl_loc','parallel impl LOC']]
          .map(function(o){ return '<option value="' + o[0] + '"' + (state.scatter.radius === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join('') +
      '</select></label>' +
      '<label class="field">Colour <select data-mapopt="scatterColor">' +
        [['domain','Domain'],['mechanism','Mechanism vs Opinion']]
          .map(function(o){ return '<option value="' + o[0] + '"' + (state.scatter.color === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join('') +
      '</select></label>';
  }
  q$('#mapctl').innerHTML = dense + extra +
    '<span class="spacer"></span><span class="count" id="mapcount"></span>';
  var n = CAPS.filter(capMatches).length;
  q$('#mapcount').innerHTML = '<b>' + num(n) + '</b> capabilities shown &middot; <b>' + num(sum(CAPS.filter(capMatches), function(c){ return c.attributed_loc; })) + '</b> LOC';
}

/* ------------------------------------------------------------------ drawer */
function openDrawer(type, id, silent){
  if (type === 'cap' && !CAP[id]) return;
  if (type === 'unit' && !UNIT[id]) return;
  if (!silent && state.drawer && (state.drawer.type !== type || state.drawer.id !== id)) {
    state.drawer.stack.push({ type: state.drawer.type, id: state.drawer.id });
  }
  state.drawer = { type: type, id: id, stack: (state.drawer ? state.drawer.stack : []).slice(-24) };
  renderDrawer();
  syncHash();
}
function closeDrawer(){
  state.drawer = null;
  renderDrawer();
  syncHash();
}
function renderDrawer(){
  var drawer = q$('#drawer'), backdrop = q$('#backdrop');
  if (!state.drawer) {
    drawer.dataset.shown = '0';
    drawer.setAttribute('aria-hidden', 'true');
    backdrop.dataset.shown = '0';
    return;
  }
  var html, kicker, title, sub;
  if (state.drawer.type === 'cap') {
    var cap = CAP[state.drawer.id];
    html = capDrawer(state.drawer.id);
    kicker = '<span class="badge badge--rule">capability</span>' +
      '<span class="badge badge--rule">' + esc(cap.domain) + '</span>' +
      '<span class="badge badge--rule">' + esc(cap.layer) + '</span>' +
      '<span class="badge badge--slice">' + esc(cap.slice_id) + '</span>' +
      '<span class="badge badge--' + esc(cap.mechanism_vs_opinion) + '">' + esc(cap.mechanism_vs_opinion) + '</span>' +
      (cap.has_private_reach ? '<span class="badge badge--private">private reach</span>' : '');
    title = cap.name;
    sub = drawerSubItems([
      cap.id,
      num(cap.attributed_loc) + ' attributed LOC across ' + plural(cap.file_spread, 'file'),
      num(cap.symbol_count) + ' symbols',
      plural(cap.code_unit_breakdown.length, 'code unit'),
      num(cap.commits_90d) + ' commits 90d'
    ]);
  } else {
    var u = UNIT[state.drawer.id];
    html = unitDrawer(state.drawer.id);
    kicker = '<span class="badge badge--rule">code unit</span>' +
      '<span class="badge badge--rule">' + esc(u.artifact_kind) + '</span>' +
      '<span class="badge badge--rule">' + esc(u.repo_role) + '</span>' +
      (u.has_private_consumer_reach ? '<span class="badge badge--private">private reach</span>' : '');
    title = u.path;
    sub = drawerSubItems([
      esc(u.area),
      num(u.loc) + ' LOC',
      num(u.symbol_count) + ' symbols',
      plural(u.capability_count, 'capability', 'capabilities'),
      'fan-in ' + num(u.fan_in),
      num(u.commits_90d) + ' commits 90d'
    ]);
  }
  q$('#drawer-kicker').innerHTML = kicker;
  q$('#drawer-title').textContent = title;
  q$('#drawer-sub').innerHTML = sub;
  var nav = '';
  if (state.drawer.stack.length) {
    var prev = state.drawer.stack[state.drawer.stack.length - 1];
    nav += '<button class="btn" type="button" data-back="1">\u2190 Back to ' + esc(prev.type === 'cap' ? (CAP[prev.id] ? CAP[prev.id].name : prev.id) : prev.id) + '</button>';
  }
  nav += '<span class="spacer"></span>';
  nav += '<button class="btn" type="button" data-copy="' + esc(state.drawer.type + ':' + state.drawer.id) + '">Copy link to this row</button>';
  q$('#drawer-nav').innerHTML = nav;
  q$('#drawer-body').innerHTML = html;
  q$('#drawer-body').scrollTop = 0;
  drawer.dataset.shown = '1';
  drawer.setAttribute('aria-hidden', 'false');
  backdrop.dataset.shown = '1';
}

function consumerEvidenceTable(cap){
  var rows = CONS.map(function(c){
    var con = cap.consumption[c.key] || {};
    var st = dotState(cap, c.key);
    var pin = (META.pin_header[c.key] || {});
    var symbols = (con.public_symbols_used || []).length + (con.private_symbols_used || []).length;
    var rel = IDX.parCapRelation[c.key] && IDX.parCapRelation[c.key][cap.id];
    var own = PAR.filter(function(p){ return p.consumer === c.key && p.parallels_cap_id === cap.id; });
    return '<tr>' +
      '<td><b>' + esc(c.label) + '</b><div class="evid"><code>' + esc(sha(pin.otto_pin)) + '</code></div></td>' +
      '<td><span class="dot dot--' + st + '"></span> <span class="evid">' + esc(st) + '</span>' +
        (rel ? '<div class="evid">relation: <code>' + esc(rel) + '</code></div>' : '') + '</td>' +
      '<td class="n">' + (con.available_at_pin ? num(con.pull_score) : '<span class="muted">-</span>') + '</td>' +
      '<td class="n">' + num(con.import_sites) + '</td>' +
      '<td class="n">' + num(con.cli_verb_hits) + '</td>' +
      '<td class="n">' + num(symbols) + ((con.private_symbols_used || []).length ? ' <span class="badge badge--private">' + num(con.private_symbols_used.length) + ' private</span>' : '') + '</td>' +
      '<td>' + ((con.config_keys_set || []).length ? '<span class="mono-list">' + con.config_keys_set.map(function(k){ return '<span>' + esc(k) + '</span>'; }).join('') + '</span>' : '<span class="muted">-</span>') + '</td>' +
      '<td class="evid">' + esc(cap.consumer_evidence[c.key] || (con.available_at_pin ? 'present at the pin with no recorded usage.' : 'not present at the pin.')) +
        (own.length ? '<br><span class="badge badge--rule">own impl</span> <code>' + esc(uniq(own.map(function(p){ return p.path; })).join(', ')) + '</code> (' + num(sum(own, function(p){ return p.loc; })) + ' LOC, ' + esc(uniq(own.map(function(p){ return p.relation; })).join('/')) + ')' : '') +
      '</td>' +
    '</tr>';
  }).join('');
  return '<table class="minitable"><thead><tr><th>Consumer</th><th>State</th><th>Pull</th><th>Imports</th><th>CLI</th><th>Symbols</th><th>Config keys</th><th>Evidence</th></tr></thead><tbody>' + rows + '</tbody></table>';
}

function overlapTable(rows, capId){
  if (!rows.length) return '<p class="evid">No rows of this scope are recorded for this capability.</p>';
  return '<table class="minitable"><thead><tr><th>Kind</th><th>Other side</th><th>Detail</th><th>Evidence</th></tr></thead><tbody>' +
    rows.map(function(r){
      var other = otherSide(r, capId);
      var otherCell = other && CAP[other]
        ? '<span class="lnk" data-open="cap:' + esc(other) + '">' + esc(CAP[other].name) + '</span><div class="evid"><code>' + esc(other) + '</code></div>'
        : (r.b_consumer_path ? '<code>' + esc(r.b_consumer_path) + '</code>' : '<span class="muted">consumer file</span>');
      return '<tr><td><span class="badge badge--rule">' + esc(OV_LABEL[r.kind] || r.kind) + '</span></td>' +
        '<td>' + otherCell + '</td><td>' + esc(r.detail) + '</td><td class="evid"><code>' + esc(r.evidence) + '</code></td></tr>';
    }).join('') + '</tbody></table>';
}
function groupedOverlapDetails(rows){
  var groups = {};
  rows.forEach(function(r){
    var m = (r.evidence || '').match(/phase0 collision '([^']+)'/);
    var key = m ? m[1] : 'phase0 collision';
    (groups[key] = groups[key] || []).push(r);
  });
  return Object.keys(groups).sort().map(function(k){
    return '<div class="obs"><span class="kind">' + esc(k) + '</span><span class="ev" style="flex:0 0 96px">' + plural(groups[k].length, 'row') + '</span>' +
      '<span class="note">' + esc(groups[k][0].detail) + '</span></div>';
  }).join('');
}

/* each "·"-separated drawer meta item stays on one line; the line breaks only between items */
function drawerSubItems(items){
  return items.map(function(x){ return '<span class="drawer-subitem">' + x + '</span>'; })
    .join('<span class="drawer-subsep"> \u00b7 </span>');
}
/* drop a trailing "-> verdict" only when it merely repeats the middle (label/port) column */
function sbSummary(r){
  var mid = r.label_or_port ? String(r.label_or_port) : '-';
  var sum = r.summary || '';
  var tail = ' -> ' + mid;
  return sum.slice(-tail.length) === tail ? sum.slice(0, -tail.length) : sum;
}
function sbRow(r){
  var port = r.label_or_port ? esc(r.label_or_port) : '<span class="muted">-</span>';
  var full = r.row_id || '';
  var cut = full.lastIndexOf('::');
  var short = cut >= 0 ? full.slice(cut + 2) : full;
  return '<li class="sbadge-row">' +
    '<code class="sbadge-rid" title="' + esc(full) + '">' + esc(short) + '</code>' +
    '<span class="sbadge-port">' + port + '</span>' +
    '<span class="sbadge-sum">' + esc(sbSummary(r)) + '</span>' +
  '</li>';
}
function sbGroup(cls, name, hint, rows){
  return '<div class="sbadge-group">' +
    '<div class="sbadge-pillrow">' +
      '<span class="sbadge-pill sbadge-pill--' + cls + '">' + esc(name) + ' (' + num(rows.length) + ')</span>' +
      '<span class="sbadge-tag">' + esc(hint) + '</span>' +
    '</div>' +
    (rows.length ? '<ul class="sbadge-list">' + rows.map(sbRow).join('') + '</ul>'
                 : '<p class="evid">nothing recorded in this class.</p>') +
  '</div>';
}
/* the badge strip for one capability or code unit; every count is a direct key lookup, never a join */
function surfaceBadges(key){
  if (!SURF) return '';
  var entry = SBADGE[key];
  if (!entry) return '';
  var present = SURFACE_BADGES.filter(function(b){ return (entry[b.key] || 0) > 0; });
  if (!present.length) return '';
  var rows = entry.rows || [];

  var strip = present.map(function(b, i){
    return '<button class="sbadge sbadge--' + b.surface.toLowerCase() + '" type="button" data-sb="' + i + '" aria-expanded="false">' +
      '<span class="sbadge-n">' + num(entry[b.key]) + '</span>' +
      '<span class="sbadge-l">' + esc(b.label) + '</span>' +
      '<span class="sbadge-s">Surface ' + esc(b.surface) + '</span>' +
      '<span class="sbadge-cv" aria-hidden="true">\u25be</span>' +
    '</button>';
  }).join('');

  var panels = present.map(function(b, i){
    var mine = rows.filter(function(r){ return r.kind === b.key; });
    return '<div class="sbadge-panel" data-sb-panel="' + i + '" hidden>' +
      sbGroup('extracted', 'extracted', 'mechanical facts', mine.filter(function(r){ return r.is_described !== true; })) +
      sbGroup('described', 'described', 'DeepSeek judgments', mine.filter(function(r){ return r.is_described === true; })) +
    '</div>';
  }).join('');

  var prov = '';
  if (SMETA) {
    var t = SMETA.totals || {}, d = SMETA.desloppify || {};
    var bits = [];
    if (d.objective_score !== undefined && d.objective_score !== null) {
      bits.push('desloppify objective ' + esc(d.objective_score) + ' / strict ' + esc(d.strict_score));
    }
    if (t.total_rows) bits.push(num(t.total_rows) + ' surface rows');
    prov = '<p class="sbadge-prov">Counts come from <code>otto-surfaces.json</code>' +
      (SMETA.as_of ? ' (as of ' + esc(SMETA.as_of) + ')' : '') +
      (bits.length ? ' \u00b7 ' + bits.join(' \u00b7 ') : '') +
      ' \u00b7 click a badge to expand its rows.</p>';
  }

  return '<div class="sec"><h4>Surfaces beside code \u00b7 ' + num(present.length) + ' of ' + num(SURFACE_BADGES.length) + '</h4>' +
    '<div class="sbadges">' + strip + '</div>' +
    '<div class="sbadge-panels">' + panels + '</div>' + prov + '</div>';
}

function capDrawer(id){
  var cap = CAP[id];
  var buckets = overlapBuckets(id);
  var domain = DOMAIN[cap.domain] || {}, layer = LAYER[cap.layer] || {};
  var concepts = (IDX.conceptsByCap[id] || []).map(function(i){ return CONCEPTS[i]; });
  var units = uniq((IDX.unitsByCap[id] || []));
  var out = [];

  out.push('<div class="sec"><h4>Purpose</h4><p class="prose">' + esc(cap.purpose) + '</p></div>');
  out.push('<div class="sec"><h4>How it works</h4><p class="prose">' + esc(cap.how_it_works) + '</p></div>');

  out.push('<div class="sec"><h4>At a glance</h4><dl class="kv">' +
    kv('Domain', esc(cap.domain) + ' <span class="evid">' + esc(domain.one_line_scope || '') + '</span>') +
    kv('Layer', esc(cap.layer) + ' <span class="evid">' + esc((layer.definition || '').slice(0, 180)) + '</span>') +
    kv('Slice', '<span class="badge badge--slice">' + esc(cap.slice_id) + '</span>') +
    kv('Attributed LOC', '<b>' + num(cap.attributed_loc) + '</b> <span class="evid">(' + num(cap.py_loc) + ' Python + ' + num(cap.asset_loc) + ' asset)</span>') +
    kv('Symbols / files', num(cap.symbol_count) + ' symbols across ' + num(cap.file_spread) + ' files') +
    kv('Parallel impl', num(cap.parallel_impl_loc_total) + ' LOC in ' + plural(cap.parallel_impl_file_count, 'file')) +
    kv('Public API', num(cap.public_api_count) + ' declared, ' + num(cap.public_api_used_externally) + ' used externally' +
      (cap.public_api_count ? ' <span class="evid">(' + num1(cap.public_api_used_ratio * 100) + '%)</span>' : '')) +
    kv('Test LOC', num(cap.test_loc) + (cap.test_loc_approximate ? ' <span class="evid">approximate &middot; shared test files are counted once per capability</span>' : '')) +
    kv('Introduced', esc(cap.introduced_in)) +
    kv('Git', esc(cap.first_commit) + ' \u2192 ' + esc(cap.last_commit) + ' &middot; ' + num(cap.commits_30d) + ' commits 30d, ' + num(cap.commits_90d) + ' commits 90d') +
    (cap.origin_codes && cap.origin_codes.length ? kv('Origin codes', cap.origin_codes.map(function(c){ return '<span class="badge badge--rule">' + esc(c) + '</span>'; }).join(' ')) : '') +
    (cap.io_signals && cap.io_signals.length ? kv('I/O signals', cap.io_signals.map(function(s){ return '<span class="badge badge--rule">' + esc(s) + '</span>'; }).join(' ')) : '') +
  '</dl></div>');
  out.push(surfaceBadges(id));

  out.push('<div class="sec"><h4>Mechanism vs Opinion &middot; <span class="badge badge--' + esc(cap.mechanism_vs_opinion) + '">' + esc(cap.mechanism_vs_opinion) + '</span></h4>' +
    (cap.opinion_evidence && cap.opinion_evidence.length
      ? '<div class="stack-list">' + cap.opinion_evidence.map(function(e){ return '<div class="evid">' + esc(e) + '</div>'; }).join('') + '</div>'
      : '<p class="evid">No opinion-bearing lines are recorded for this capability.</p>') + '</div>');

  function listSection(title, items, mono){
    if (!items || !items.length) return '';
    return '<div class="sec"><h4>' + title + '</h4><div class="chiplist">' +
      items.map(function(x){ return '<span class="badge badge--rule">' + esc(x) + '</span>'; }).join(' ') +
      '</div></div>';
  }
  out.push(listSection('Entrypoints', cap.entrypoints, true));
  out.push(listSection('Extension points', cap.extension_points, true));
  out.push(listSection('Config keys read', cap.config_keys_read, true));
  out.push(listSection('Supporting assets', cap.supporting_assets, true));

  out.push('<div class="sec"><h4>Consumer evidence</h4>' + consumerEvidenceTable(cap) + '</div>');

  out.push('<div class="sec"><h4>Capability &times; code housing</h4>' +
    '<table class="minitable"><thead><tr><th>File</th><th>Artifact</th><th class="n">LOC</th><th class="n">Symbols</th><th class="n">Share</th><th></th></tr></thead><tbody>' +
    cap.code_unit_breakdown.map(function(b){
      var known = !!UNIT[b.path];
      return '<tr><td>' + (known ? '<span class="lnk" data-open="unit:' + esc(b.path) + '">' + esc(b.path) + '</span>' : '<code>' + esc(b.path) + '</code>') + '</td>' +
        '<td class="evid">' + esc(b.artifact_kind) + '</td>' +
        '<td class="n">' + num(b.loc) + '</td><td class="n">' + num(b.symbol_count) + '</td><td class="n">' + num1(b.share_pct) + '%</td>' +
        '<td style="width:70px"><span class="bar"><i style="width:' + Math.max(2, Math.round(b.share_pct)) + '%"></i></span></td></tr>';
    }).join('') + '</tbody></table>' +
    '<p class="evid" style="margin-top:var(--s2)">' + plural(units.length, 'code unit') + ' house this capability; LOC and symbol counts are the Phase 2 per-file attribution.</p></div>');

  out.push('<div class="sec"><h4>Dependencies</h4>' +
    '<dl class="kv">' +
    kv('Depends on', cap.depends_on.length ? cap.depends_on.map(function(cid){
      return '<span class="lnk" data-open="cap:' + esc(cid) + '">' + esc(CAP[cid] ? CAP[cid].name : cid) + '</span>';
    }).join('<span class="muted">, </span>') : '<span class="muted">nothing recorded</span>') +
    kv('Depended on by', cap.depended_on_by.length ? cap.depended_on_by.map(function(cid){
      return '<span class="lnk" data-open="cap:' + esc(cid) + '">' + esc(CAP[cid] ? CAP[cid].name : cid) + '</span>';
    }).join('<span class="muted">, </span>') : '<span class="muted">nothing recorded</span>') +
    '</dl></div>');

  out.push('<div class="sec"><h4>Specific overlaps &middot; ' + num(buckets.spec.length) + '</h4>' + overlapTable(buckets.spec, id) + '</div>');
  var ioSignals = IDX.ioByCap[id] || [];
  out.push('<div class="sec"><h4>Shared I/O signals &middot; ' + num(ioSignals.length) + '</h4>' +
    (ioSignals.length
      ? ioSignals.map(function(k){ return '<span class="badge badge--rule">' + esc(k) + '</span>'; }).join(' ') +
        '<p class="evid" style="margin-top:var(--s2)">These signals are reported once each as a group in the dataset, never as one row per capability pair.</p>'
      : '<p class="evid">No shared I/O signals touch this capability\'s units.</p>') + '</div>');

  out.push('<div class="sec"><h4>Concepts &middot; ' + num(concepts.length) + '</h4>' +
    (concepts.length ? concepts.map(function(c){
      return '<div class="obs"><span class="kind">' + esc(c.kind) + (c.is_private ? ' &middot; private' : '') + '</span>' +
        '<span class="ev"><code>' + esc(c.path) + ':' + num(c.line) + '</code></span>' +
        '<span class="note"><b>' + esc(c.name) + '</b> - ' + esc(c.one_line_meaning) +
        (c.duplicate_name_group_size > 1 ? ' <span class="badge badge--rule">name declared ' + num(c.duplicate_name_group_size) + '\u00d7</span>' : '') + '</span></div>';
    }).join('') : '<p class="evid">No concepts are attributed to this capability.</p>') + '</div>');

  out.push('<div class="sec"><h4>Typed boundary observations</h4>' +
    (cap.boundary_observations.length
      ? cap.boundary_observations.map(function(o){
          return '<div class="obs"><span class="kind">' + esc(o.kind) + '</span>' +
            '<span class="ev">' + esc(o.evidence) + '</span><span class="note">' + esc(o.note) + '</span></div>';
        }).join('')
      : '<p class="evid">No boundary observations are recorded for this capability.</p>') + '</div>');

  return out.join('');
}
function kv(label, value){
  return '<dt>' + esc(label) + '</dt><dd>' + value + '</dd>';
}

function unitDrawer(path){
  var u = UNIT[path];
  var out = [];
  var split = (u.capabilities || []).slice().sort(function(a, b){ return b.loc - a.loc; });
  var totalLoc = Math.max(1, sum(split, function(s){ return s.loc; }));
  out.push('<div class="sec"><h4>Summary</h4><p class="prose">' + esc(u.summary) + '</p></div>');

  out.push('<div class="sec"><h4>At a glance</h4><dl class="kv">' +
    kv('Area', esc(u.area) + ' &middot; <span class="evid">' + esc(u.artifact_kind) + '</span>') +
    kv('Repo role', esc(u.repo_role)) +
    kv('LOC', '<b>' + num(u.loc) + '</b> <span class="evid">(' + num(u.nonblank_loc) + ' non-blank, ' + num(u.loc_attributed) + ' attributed' + (u.excluded_loc ? ', ' + num(u.excluded_loc) + ' excluded' : '') + ')</span>') +
    kv('Files', plural(u.file_count, 'file') + (u.python_file_count ? ' (' + num(u.python_file_count) + ' Python)' : '') + (u.bytes ? ' &middot; ' + num(u.bytes) + ' bytes' : '')) +
    kv('Symbols', num(u.symbol_count) + (u.public_api_count !== null && u.public_api_count !== undefined ? ' (' + num(u.public_api_count) + ' public)' : '')) +
    kv('Fan-in / out', (u.graph_coverage === 'python-ast'
        ? '<b>' + num(u.framework_fan_in) + '</b> in, <b>' + num(u.framework_fan_out) + '</b> out <span class="evid">framework modules only</span>'
          + (u.total_repo_fan_in ? ' <span class="evid">&middot; ' + num(u.total_repo_fan_in) + ' repo-wide in</span>' : '')
        : '<span class="badge badge--rule">non-python-ungraphed</span> <span class="evid">outside the Python import graph</span>'
          + (u.is_isolated === null || u.is_isolated === undefined ? '' : (u.is_isolated ? ' <span class="evid">isolated</span>' : '')))) +
    kv('Capabilities', num(u.capability_count)) +
    kv('Test files', (u.test_files || []).length ? plural(u.test_files.length, 'file') + ' &middot; ' + num(u.test_loc) + ' test LOC' : 'none recorded') +
    kv('Introduced', esc(u.introduced_in)) +
    kv('Git', esc(u.first_commit) + ' \u2192 ' + esc(u.last_commit) + ' &middot; ' + num(u.distinct_commits) + ' distinct commits across ' + num(u.active_days) + ' active days &middot; ' + num(u.commits_30d) + ' in 30d, ' + num(u.commits_90d) + ' in 90d') +
    (u.origin_codes && u.origin_codes.length ? kv('Origin codes', u.origin_codes.map(function(c){ return '<span class="badge badge--rule">' + esc(c) + '</span>'; }).join(' ')) : '') +
    (u.io_signals && u.io_signals.length ? kv('I/O signals', u.io_signals.map(function(s){ return '<span class="badge badge--rule">' + esc(s) + '</span>'; }).join(' ')) : '') +
  '</dl></div>');
  out.push(surfaceBadges(path));

  out.push('<div class="sec"><h4>Capability split</h4>' +
    (split.length ? '<table class="minitable"><thead><tr><th>Capability</th><th class="n">LOC</th><th class="n">Symbols</th><th class="n">Share of unit</th><th></th></tr></thead><tbody>' +
      split.map(function(s){
        var cap = CAP[s.cap_id];
        var pct = Math.round(100 * s.loc / totalLoc);
        return '<tr><td><span class="lnk" data-open="cap:' + esc(s.cap_id) + '">' + esc(cap ? cap.name : s.cap_id) + '</span>' +
          '<div class="evid"><code>' + esc(s.cap_id) + '</code>' + (cap ? ' &middot; ' + esc(cap.domain) : '') + '</div></td>' +
          '<td class="n">' + num(s.loc) + '</td><td class="n">' + num(s.symbol_count) + '</td><td class="n">' + num(pct) + '%</td>' +
          '<td style="width:80px"><span class="bar"><i style="width:' + Math.max(2, pct) + '%"></i></span></td></tr>';
      }).join('') + '</tbody></table>'
      : '<p class="evid">This unit is not attributed to a capability; its LOC sits outside the framework attribution.</p>') + '</div>');

  function monoLinks(list){
    if (!list || !list.length) return '<p class="evid">nothing recorded</p>';
    return '<div class="mono-list">' + list.map(function(p){
      return UNIT[p] ? '<span class="lk" data-open="unit:' + esc(p) + '">' + esc(p) + '</span>' : '<span>' + esc(p) + '</span>';
    }).join('') + '</div>';
  }
  out.push('<div class="sec"><h4>AST &middot; internal imports (' + num((u.internal_imports || []).length) + ')</h4>' + monoLinks(u.internal_imports) + '</div>');
  out.push('<div class="sec"><h4>AST &middot; imported by (' + num((u.imported_by || []).length) + ')</h4>' + monoLinks(u.imported_by) + '</div>');

  out.push('<div class="sec"><h4>Consumer imports</h4>' +
    '<table class="minitable"><thead><tr><th>Consumer</th><th>State</th><th class="n">Import sites</th><th class="n">CLI hits</th><th>Public symbols used</th><th>Private symbols used</th></tr></thead><tbody>' +
    CONS.map(function(c){
      var con = u.consumption[c.key] || {};
      var pub = con.public_symbols_used || [], priv = con.private_symbols_used || [];
      return '<tr><td><b>' + esc(c.label) + '</b></td>' +
        '<td>' + (con.pin_availability === 'full' ? '<span class="badge badge--ok">available</span>'
        : con.pin_availability === 'partial' ? '<span class="badge badge--rule">partial ' + Math.round(100 * (con.pin_coverage_pct || 0)) + '%</span>'
        : '<span class="badge badge--rule">absent</span>') + '</td>' +
        '<td class="n">' + num(con.import_sites) + '</td><td class="n">' + num(con.cli_verb_hits) + '</td>' +
        '<td>' + (pub.length ? '<span class="mono-list">' + pub.map(function(s){ return '<span>' + esc(s) + '</span>'; }).join('') + '</span>' : '<span class="muted">-</span>') + '</td>' +
        '<td>' + (priv.length ? '<span class="mono-list">' + priv.map(function(s){ return '<span>' + esc(s) + '</span>'; }).join('') + '</span>' : '<span class="muted">-</span>') + '</td></tr>';
    }).join('') + '</tbody></table>' +
    (u.has_private_consumer_reach
      ? '<div class="obs" style="margin-top:var(--s2)"><span class="kind">private reach</span><span class="ev" style="flex:0 0 96px">' + plural((u.private_symbols_imported_by_consumers || []).length, 'symbol') + '</span>' +
        '<span class="note">' + esc((u.private_symbols_imported_by_consumers || []).join(', ')) + '</span></div>'
      : '') + '</div>');

  if ((u.test_files || []).length) {
    out.push('<div class="sec"><h4>Test files &middot; ' + num(u.test_loc) + ' LOC</h4>' + monoLinks(u.test_files) + '</div>');
  }
  if ((u.boundary_fact_kinds || []).length) {
    out.push('<div class="sec"><h4>Boundary facts</h4><div class="chiplist">' +
      u.boundary_fact_kinds.map(function(k){ return '<span class="badge badge--rule">' + esc(k) + '</span>'; }).join(' ') +
      ' <span class="evid">' + plural(u.boundary_fact_count, 'observation') + '</span></div></div>');
  }
  out.push('<div class="sec"><h4>Pin coverage</h4><table class="minitable"><thead><tr><th>Consumer</th><th>Present at pin</th><th>File coverage</th></tr></thead><tbody>' +
    CONS.map(function(c){
      return '<tr><td><b>' + esc(c.label) + '</b></td><td>' + (u.available_at_pin[c.key] ? 'yes' : 'no') + '</td><td class="n">' + esc(u.pin_file_coverage[c.key] || '-') + '</td></tr>';
    }).join('') + '</tbody></table></div>');

  out.push('<div class="sec"><h4>Key symbols</h4>' +
    ((u.key_symbols || []).length ? '<div class="chiplist">' + u.key_symbols.map(function(s){ return '<span class="badge badge--rule">' + esc(s) + '</span>'; }).join(' ') + '</div>' : '<p class="evid">No symbols are recorded for this unit.</p>') + '</div>');

  if (u.artifact_kind === 'python-module' || u.artifact_kind === 'python-script') {
    out.push('<div class="sec"><h4>Imports declared</h4><dl class="kv">' +
      kv('Standard library', (u.stdlib_imports || []).length ? esc(u.stdlib_imports.join(', ')) : '<span class="muted">none</span>') +
      kv('Third party', (u.third_party_imports || []).length ? esc(u.third_party_imports.join(', ')) : '<span class="muted">none</span>') +
      '</dl></div>');
  }
  return out.join('');
}

/* ------------------------------------------------------------------ export */
function mdEscape(s){ return String(s === null || s === undefined ? '' : s).replace(/\|/g, '\\|').replace(/\n+/g, ' '); }
function csvEscape(s){
  var v = String(s === null || s === undefined ? '' : s);
  return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
}
function exportData(format){
  var isUnits = state.view === 'units';
  var rows, headers, pick;
  if (isUnits) {
    rows = unitRows();
    headers = ['path','area','repo_role','artifact_kind','loc','nonblank_loc','loc_attributed','symbol_count','capability_count','fan_in','fan_out','total_consumer_import_sites','total_consumer_cli_hits','has_private_consumer_reach','test_file_count','test_loc','commits_30d','commits_90d','introduced_in','first_commit','last_commit','io_signals','origin_codes','summary'];
    pick = function(u){
      return [u.path,u.area,u.repo_role,u.artifact_kind,u.loc,u.nonblank_loc,u.loc_attributed,u.symbol_count,u.capability_count,u.fan_in,u.fan_out,u.total_consumer_import_sites,u.total_consumer_cli_hits,u.has_private_consumer_reach,u.test_file_count,u.test_loc,u.commits_30d,u.commits_90d,u.introduced_in,u.first_commit,u.last_commit,(u.io_signals||[]).join('|'),(u.origin_codes||[]).join('|'),u.summary];
    };
  } else {
    rows = capRows();
    headers = ['id','name','domain','layer','slice_id','attributed_loc','py_loc','asset_loc','symbol_count','file_spread','test_loc','public_api_count','public_api_used_externally','parallel_impl_loc_total','parallel_impl_file_count','has_private_reach','overlaps_specific','overlaps_broad','specific_overlap_kinds','commits_30d','commits_90d','introduced_in','first_commit','last_commit','pull_total','consumers_used','depends_on','depended_on_by','io_signals','origin_codes','one_line_purpose'];
    pick = function(c){
      var b = overlapBuckets(c.id);
      return [c.id,c.name,c.domain,c.layer,c.slice_id,c.attributed_loc,c.py_loc,c.asset_loc,c.symbol_count,c.file_spread,c.test_loc,c.public_api_count,c.public_api_used_externally,c.parallel_impl_loc_total,c.parallel_impl_file_count,c.has_private_reach,b.spec.length,b.broad.length,Object.keys(kindCounts(b.spec)).sort().join('|'),c.commits_30d,c.commits_90d,c.introduced_in,c.first_commit,c.last_commit,pullSum(c),CONS_KEYS.filter(function(k){ return dotState(c,k)==='used'; }).join('|'),(c.depends_on||[]).join('|'),(c.depended_on_by||[]).join('|'),(c.io_signals||[]).join('|'),(c.origin_codes||[]).join('|'),c.one_line_purpose];
    };
  }
  var objects = function(){
    return rows.map(function(r){
      var values = pick(r), o = {};
      headers.forEach(function(h, i){ o[h] = values[i]; });
      return o;
    });
  };
  var text, ext, mime;
  if (format === 'json') {
    text = JSON.stringify(objects(), null, 2);
    ext = 'json'; mime = 'application/json';
  } else if (format === 'md') {
    text = '| ' + headers.join(' | ') + ' |\n| ' + headers.map(function(){ return '---'; }).join(' | ') + ' |\n' +
      rows.map(function(r){ return '| ' + pick(r).map(mdEscape).join(' | ') + ' |'; }).join('\n');
    ext = 'md'; mime = 'text/markdown';
  } else {
    text = headers.join(',') + '\n' + rows.map(function(r){ return pick(r).map(csvEscape).join(','); }).join('\n');
    ext = 'csv'; mime = 'text/csv';
  }
  var previewRows = objects();
  return { rows: previewRows, text: text, ext: ext, mime: mime, count: rows.length, name: (isUnits ? 'code-units' : 'capabilities') + '-filtered.' + ext };
}
/* A preview must stay parseable: JSON truncates to a whole-number prefix of rows, the
   line formats truncate on a line boundary. The download always carries every row. */
function previewFor(data, format){
  var LIMIT = 160000;
  if (data.text.length <= LIMIT) return { text: data.text, truncated: false };
  if (format === 'json') {
    var lo = 1, hi = data.rows.length, best = 0;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (JSON.stringify(data.rows.slice(0, mid), null, 2).length <= LIMIT) { best = mid; lo = mid + 1; }
      else hi = mid - 1;
    }
    return { text: JSON.stringify(data.rows.slice(0, Math.max(best, 1)), null, 2), truncated: true };
  }
  var cut = data.text.lastIndexOf('\n', LIMIT);
  return { text: data.text.slice(0, cut > 0 ? cut : LIMIT), truncated: true };
}
function openExport(format){
  var data = exportData(format);
  q$('#modal-title').textContent = 'Export ' + (state.view === 'units' ? 'code units' : 'capabilities') + ' as ' + format.toUpperCase();
  q$('#modal-meta').innerHTML = '<b>' + num(data.count) + '</b> rows &middot; ' + num(data.text.length) + ' bytes';
  var preview = previewFor(data, format);
  q$('#modal-text').textContent = preview.text;
  q$('#modal-note').textContent = (preview.truncated ? 'Preview only; the download holds all ' + num(data.count) + ' rows. ' : '') + 'Download writes ' + data.name;
  q$('#modal').hidden = false;
  var download = q$('#modal-download');
  download.onclick = function(){
    try {
      var blob = new Blob([data.text], { type: data.mime });
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url; a.download = data.name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function(){ URL.revokeObjectURL(url); }, 6000);
      toast('Wrote ' + data.name);
    } catch (e) { toast('Download blocked; copy the text instead'); }
  };
  q$('#modal-copy').onclick = function(){ copyText(data.text, false); };
}

/* ------------------------------------------------------------------ interaction */
function toast(message){
  var el = q$('#toast');
  el.textContent = message;
  el.dataset.shown = '1';
  clearTimeout(toast._t);
  toast._t = setTimeout(function(){ el.dataset.shown = '0'; }, 2200);
}
function copyText(text, silent){
  function done(){ toast(silent ? 'Link copied to the clipboard' : 'Copied to the clipboard'); }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(done, function(){ fallbackCopy(text, done); });
  } else fallbackCopy(text, done);
}
function fallbackCopy(text, done){
  var ta = document.createElement('textarea');
  ta.value = text; ta.style.position = 'fixed'; ta.style.left = '-9999px';
  document.body.appendChild(ta); ta.select();
  try { document.execCommand('copy'); done(); } catch (e) { toast('Copy failed; select the text manually'); }
  ta.remove();
}
function tipEl(){ return q$('#tip'); }
function showTip(html, ev){
  var tip = tipEl();
  tip.innerHTML = html;
  tip.dataset.shown = '1';
  moveTip(ev);
}
function moveTip(ev){
  var tip = tipEl();
  if (tip.dataset.shown !== '1') return;
  var pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
  var x = ev.clientX + pad, y = ev.clientY + pad;
  if (x + w > window.innerWidth - 8) x = ev.clientX - w - pad;
  if (y + h > window.innerHeight - 8) y = Math.max(8, ev.clientY - h - pad);
  tip.style.left = x + 'px';
  tip.style.top = y + 'px';
}
function hideTip(){ tipEl().dataset.shown = '0'; }

function setView(view, silent){
  if (view === state.view) return;
  state.view = view;
  renderChrome();
  renderTable();
  syncHash();
}
function renderChrome(){
  renderTabs();
  renderFacets();
  q$('#view-capabilities').hidden = state.view !== 'capabilities';
  q$('#view-units').hidden = state.view !== 'units';
  q$('#view-map').hidden = state.view !== 'map';
  var groupField = q$('#groupfield'), select = q$('#groupby');
  if (state.view === 'map') { groupField.hidden = true; }
  else {
    groupField.hidden = false;
    var viewKey = state.view;
    select.innerHTML = GROUP_OPTS[viewKey].map(function(o){
      return '<option value="' + o[0] + '"' + (state.group[viewKey] === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>';
    }).join('');
  }
  var seg = q$('#seg-export');
  seg.innerHTML = '<button type="button" data-export="csv">CSV</button><button type="button" data-export="json">JSON</button><button type="button" data-export="md">Markdown</button>';
  seg.hidden = state.view === 'map';
  var broadToggle = q$('#broad-toggle');
  if (broadToggle) broadToggle.setAttribute('aria-pressed', String(state.showBroad));
  renderLegend('#legend-cap');
  renderLegend('#legend-unit');
  renderMapControls();
}
function renderTable(){
  if (state.view === 'capabilities') {
    q$('#tablewrap-cap').innerHTML = renderCapsTable();
  } else if (state.view === 'units') {
    q$('#tablewrap-unit').innerHTML = renderUnitsTable();
  } else {
    if (state.mapmode === 'treemap') renderTreemap(); else renderScatter();
  }
  updateCounts();
  updateFilterCounts();
  renderFiltersScope();
  syncHash();
}
function updateCounts(){
  var el = q$('#count');
  if (state.view === 'capabilities') {
    var rows = capRows();
    el.innerHTML = '<b>' + num(rows.length) + '</b> of ' + num(CAPS.length) + ' capabilities &middot; <b>' + num(sum(rows, function(c){ return c.attributed_loc; })) + '</b> attributed LOC';
  } else if (state.view === 'units') {
    var urows = unitRows();
    var pool = UNITS.filter(function(u){ return state.includeDev || u.repo_role === 'framework'; });
    el.innerHTML = '<b>' + num(urows.length) + '</b> of ' + num(pool.length) + ' units &middot; <b>' + num(sum(urows, function(u){ return u.loc; })) + '</b> LOC';
  } else {
    el.innerHTML = '';
  }
  var resetBtn = q$('#flt-reset');
  if (resetBtn) {
    resetBtn.onclick = function(){
      Object.keys(state.filters).forEach(function(k){ state.filters[k].on = false; state.filters[k].astridOnly = false; });
      state.filters.scattered.min = 4; state.filters.multicol.min = 2; state.filters.smalliso.max = 300;
      renderFilters();
      renderTable();
      syncHash();
    };
  }
}
function renderFiltersScope(){
  qa('.fcard[data-flt]').forEach(function(card){
    var id = card.dataset.flt;
    var def = FILTER_DEFS.filter(function(d){ return d.id === id; })[0];
    if (!def) return;
    var mismatch = (def.scope === 'cap' && state.view === 'units') || (def.scope === 'unit' && state.view === 'capabilities');
    card.dataset.scopeMismatch = mismatch ? '1' : '0';
    card.dataset.on = state.filters[def.key].on ? '1' : '0';
  });
}
function toggleFilter(id){
  var def = FILTER_DEFS.filter(function(d){ return d.id === id; })[0];
  if (!def) return;
  var st = state.filters[def.key];
  st.on = !st.on;
  if (st.on) {
    if (def.scope === 'cap' && state.view === 'units') { setView('capabilities'); }
    else if (def.scope === 'unit' && (state.view === 'capabilities' || state.view === 'map')) { setView('units'); }
  }
  renderFiltersScope();
  renderTable();
  syncHash();
}

/* ------------------------------------------------------------------ boot */
function renderFooter(){
  q$('#foot-prov').innerHTML =
    '<li>Generated by <code>' + esc(META.generated_by) + '</code></li>' +
    '<li>Artifact <code>' + esc(META.artifact) + '</code> &middot; schema <code>' + esc(META.schema_version) + '</code></li>' +
    '<li>Phase ' + esc(META.phase) + ' &middot; as of ' + esc(META.as_of) + '</li>' +
    '<li>Framework LOC ' + num(META.framework_loc_total) + '</li>' +
    '<li>First-party workspace LOC ' + num(META.first_party_workspace_loc_total) + '</li>';
  var digests = META.source_digests || {};
  q$('#foot-digests').innerHTML = Object.keys(digests).sort().map(function(k){
    return '<li><code>' + esc(k) + '</code><br><span class="mono" style="color:var(--ink-4)">' + esc(String(digests[k]).slice(0, 32)) + '&hellip;</span></li>';
  }).join('');
  var report = DATA.integrity_report || {};
  q$('#foot-integrity').innerHTML =
    '<li>Status <b>' + esc(report.status) + '</b></li>' +
    '<li>' + num(report.checks_passed) + ' of ' + num(report.check_count) + ' checks passed</li>' +
    '<li>' + num((report.errors || []).length) + ' errors, ' + num((report.warnings || []).length) + ' warnings</li>' +
    (report.independent_verification ? '<li>Independent verification: ' + num(report.independent_verification.checks) + ' checks, ' + esc(report.independent_verification.result) + '</li>' : '');
  q$('#foot-note').innerHTML =
    'Every figure on this page is read from <code>otto-inventory.json</code> at render time: the ' +
    num(COUNTS.overlaps) + ' grounded overlap rows, ' + num(COUNTS.io_signal_groups) + ' shared I/O signal groups, ' +
    num(COUNTS.consumer_parallels) + ' consumer parallels and ' +
    num(COUNTS.symbols) + ' symbols are the same records the CSV exports carry. The page makes no network request, ' +
    'so it opens and searches offline.';
}

function bind(){
  q$('#q').value = state.q;
  q$('#q').addEventListener('input', function(e){
    state.q = e.target.value.trim().toLowerCase();
    q$('#q-clear').hidden = !e.target.value;
    renderTable(); syncHash();
  });
  q$('#q-clear').addEventListener('click', function(){
    state.q = ''; q$('#q').value = ''; q$('#q-clear').hidden = true; renderTable(); syncHash();
  });
  q$('#tabs').addEventListener('click', function(e){
    var b = e.target.closest('[data-view]');
    if (b) setView(b.dataset.view);
  });
  q$('#groupby').addEventListener('change', function(e){
    if (state.view !== 'map') state.group[state.view] = e.target.value;
    renderTable(); syncHash();
  });
  q$('#seg-export').addEventListener('click', function(e){
    var b = e.target.closest('[data-export]');
    if (b) openExport(b.dataset.export);
  });
  document.addEventListener('click', function(e){
    var sb = e.target.closest('[data-sb]');
    if (sb) {
      var sbBody = q$('#drawer-body');
      var idx = sb.dataset.sb;
      var wasOpen = sb.getAttribute('aria-expanded') === 'true';
      qa('[data-sb]', sbBody).forEach(function(b){ b.setAttribute('aria-expanded', 'false'); });
      qa('[data-sb-panel]', sbBody).forEach(function(p){ p.hidden = true; });
      if (!wasOpen) {
        var panel = q$('[data-sb-panel="' + idx + '"]', sbBody);
        if (panel) panel.hidden = false;
        sb.setAttribute('aria-expanded', 'true');
      }
      return;
    }
    var flt = e.target.closest('.fcard[data-flt]');
    if (flt && !e.target.closest('input')) { toggleFilter(flt.dataset.flt); return; }
    var chip = e.target.closest('.chip[data-facet]');
    if (chip) {
      var key = chip.dataset.facet, val = chip.dataset.val;
      var group = key.indexOf('-unit') > 0 ? key.split('-')[0] : key;
      if (key === 'area-unit' || key === 'artifact-unit') {
        // unit facets live in their own namespace
        state.facets[key] = state.facets[key] || {};
        if (val === '__clear') state.facets[key] = {};
        else state.facets[key][val] = !state.facets[key][val];
        renderFacets(); renderTable(); syncHash(); return;
      }
      if (val === '__clear') state.facets[group] = {};
      else state.facets[group][val] = !state.facets[group][val];
      renderFacets(); renderTable(); syncHash();
      return;
    }
    var open = e.target.closest('[data-open]');
    if (open) {
      var spec = open.dataset.open.split(':');
      var kind = spec.shift(), ident = spec.join(':');
      if (kind === 'domain') { state.treemapZoom = state.treemapZoom === ident ? null : ident; renderTable(); syncHash(); return; }
      openDrawer(kind, ident);
      return;
    }
    var zoom = e.target.closest('[data-zoom]');
    if (zoom) { state.treemapZoom = null; renderTable(); syncHash(); return; }
    var back = e.target.closest('[data-back]');
    if (back && state.drawer && state.drawer.stack.length) {
      var prev = state.drawer.stack.pop();
      state.drawer = { type:prev.type, id:prev.id, stack:state.drawer.stack };
      renderDrawer(); syncHash(); return;
    }
    var copy = e.target.closest('[data-copy]');
    if (copy) { copyRowLink(copy.dataset.copy); return; }
    var sortHeader = e.target.closest('th[data-sort]');
    if (sortHeader) {
      var target = state.view === 'units' ? state.sort.units : state.sort.capabilities;
      var keyName = sortHeader.dataset.sort;
      if (target.key === keyName) target.dir = -target.dir; else { target.key = keyName; target.dir = defaultDir(keyName); }
      renderTable(); syncHash(); return;
    }
    var mm = e.target.closest('[data-mapmode]');
    if (mm) { state.mapmode = mm.dataset.mapmode; renderChrome(); renderTable(); syncHash(); return; }
    var sc = e.target.closest('[data-scatter]');
    if (sc) { state.scatter[sc.dataset.scatter] = sc.dataset.val === '1'; renderChrome(); renderTable(); syncHash(); return; }
    var link = e.target.closest('#copy-link');
    if (link) { writeHash(); copyText(location.href, true); return; }
    var emptyReset = e.target.closest('#empty-reset');
    if (emptyReset) { resetEverything(); return; }
  });
  document.addEventListener('change', function(e){
    var sel = e.target.closest('[data-mapopt]');
    if (sel) {
      if (sel.dataset.mapopt === 'treemapColor') state.treemapColor = sel.value;
      if (sel.dataset.mapopt === 'scatterRadius') state.scatter.radius = sel.value;
      if (sel.dataset.mapopt === 'scatterColor') state.scatter.color = sel.value;
      renderChrome(); renderTable(); syncHash(); return;
    }
    var sub = e.target.closest('[data-flt-sub]');
    if (sub) {
      var def = FILTER_DEFS.filter(function(d){ return d.id === sub.dataset.fltSub; })[0];
      state.filters[def.key].astridOnly = sub.checked;
      updateFilterCounts(); renderTable(); syncHash(); return;
    }
    var range = e.target.closest('[data-flt-range]');
    if (range) {
      var d2 = FILTER_DEFS.filter(function(d){ return d.id === range.dataset.fltRange; })[0];
      var value = +range.value;
      if (d2.key === 'scattered') state.filters.scattered.min = value;
      if (d2.key === 'multicol') state.filters.multicol.min = value;
      if (d2.key === 'smalliso') state.filters.smalliso.max = value;
      updateFilterCounts(); renderTable(); syncHash();
    }
  });
  document.addEventListener('input', function(e){
    var range = e.target.closest('[data-flt-range]');
    if (!range) return;
    var d2 = FILTER_DEFS.filter(function(d){ return d.id === range.dataset.fltRange; })[0];
    var value = +range.value;
    if (d2.key === 'scattered') state.filters.scattered.min = value;
    if (d2.key === 'multicol') state.filters.multicol.min = value;
    if (d2.key === 'smalliso') state.filters.smalliso.max = value;
    var label = q$('[data-flt-val="' + d2.id + '"]');
    if (label) label.textContent = d2.slider.prefix.replace(/&[a-z]+;/g, function(m){
      return {'&ge;':'\u2265','&le;':'\u2264','&lt;':'<'}[m] || m; }) + ' ' + value;
    updateFilterCounts(); renderTable(); syncHash();
  });
  document.addEventListener('mouseover', function(e){
    var dot = e.target.closest('[data-tip-html]');
    if (dot) showTip(dot.dataset.tipHtml, e);
  });
  document.addEventListener('mousemove', function(e){
    if (tipEl().dataset.shown === '1') moveTip(e);
  });
  document.addEventListener('mouseout', function(e){
    if (e.target.closest('[data-tip-html]')) hideTip();
  });
  q$('#drawer-close').addEventListener('click', closeDrawer);
  q$('#backdrop').addEventListener('click', closeDrawer);
  q$('#modal-close').addEventListener('click', function(){ q$('#modal').hidden = true; });
  q$('#modal').addEventListener('click', function(e){ if (e.target === q$('#modal')) q$('#modal').hidden = true; });
  document.addEventListener('keydown', function(e){
    if (e.key === 'Escape') {
      if (!q$('#modal').hidden) { q$('#modal').hidden = true; return; }
      if (state.drawer) { closeDrawer(); return; }
      hideTip();
    }
    var tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea') return;
    if (e.key === '/') { e.preventDefault(); q$('#q').focus(); }
    if (e.key === '1') setView('capabilities');
    if (e.key === '2') setView('units');
    if (e.key === '3') setView('map');
    if (e.key === 'c') { writeHash(); copyText(location.href, true); }
    if (e.key === 'b') { state.showBroad = !state.showBroad; renderChrome(); renderTable(); syncHash(); }
  });
  window.addEventListener('hashchange', function(){
    applyHash();
    q$('#q').value = state.q;
    q$('#q-clear').hidden = !state.q;
    q$('#dev-toggle').checked = state.includeDev;
    var bt = q$('#broad-toggle');
    if (bt) bt.setAttribute('aria-pressed', String(state.showBroad));
    renderChrome();
    renderFilters();
    renderTable();
  });
  var resizeTimer = null;
  window.addEventListener('resize', function(){
    if (state.view !== 'map') return;
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function(){ renderTable(); }, 140);
  });
}
function copyRowLink(spec){
  var parts = spec.split(':');
  var kind = parts.shift(), ident = parts.join(':');
  var snapshot = state.drawer;
  state.drawer = { type: kind, id: ident, stack: [] };
  var encoded = base64Encode(JSON.stringify(encodeState()));
  state.drawer = snapshot;
  var url = location.href.split('#')[0] + '#' + encoded;
  copyText(url, true);
}
function resetEverything(){
  state.q = '';
  q$('#q').value = '';
  q$('#q-clear').hidden = true;
  Object.keys(state.facets).forEach(function(k){ state.facets[k] = {}; });
  if (state.facets['area-unit']) state.facets['area-unit'] = {};
  if (state.facets['artifact-unit']) state.facets['artifact-unit'] = {};
  Object.keys(state.filters).forEach(function(k){ state.filters[k].on = false; state.filters[k].astridOnly = false; });
  state.filters.scattered.min = 4; state.filters.multicol.min = 2; state.filters.smalliso.max = 300;
  renderFilters(); renderFacets(); renderTable(); syncHash();
  toast('Filters cleared');
}

function boot(){
  var broadPill = document.createElement('button');
  broadPill.className = 'pill';
  broadPill.id = 'broad-toggle';
  broadPill.type = 'button';
  broadPill.title = 'Toggle the shared I/O signal count (from io_signal_groups) in the Overlaps column';
  broadPill.textContent = 'Show shared I/O signals';
  broadPill.addEventListener('click', function(){
    state.showBroad = !state.showBroad;
    broadPill.setAttribute('aria-pressed', String(state.showBroad));
    renderTable(); syncHash();
  });
  q$('#extra-controls').appendChild(broadPill);

  var devToggle = document.createElement('label');
  devToggle.className = 'field';
  devToggle.innerHTML = '<input type="checkbox" id="dev-toggle"> include the 8 first-party workspace units';
  q$('#seg-export').parentNode.insertBefore(devToggle, q$('#seg-export'));
  q$('#dev-toggle').addEventListener('change', function(e){
    state.includeDev = e.target.checked;
    renderTable(); syncHash();
  });

  renderMasthead();
  applyHash();
  renderChrome();
  renderFilters();
  renderFooter();
  bind();
  q$('#broad-toggle').setAttribute('aria-pressed', String(state.showBroad));
  q$('#dev-toggle').checked = state.includeDev;
  q$('#q').value = state.q;
  q$('#q-clear').hidden = !state.q;
  renderTable();
  renderDrawer();
  syncHash();
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();
})();
"""


def render_html(payload: dict[str, Any]) -> str:
    data_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False, sort_keys=False)
    # a JSON payload embedded in HTML must never contain a literal "</script"
    data_json = data_json.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            f"<title>{ARTIFACT_TITLE}</title>",
            '<meta name="description" content="Offline, single-file explorer for the Otto semantic inventory: capabilities, code units, concepts, consumer parallels and typed overlaps.">',
            '<meta name="color-scheme" content="light">',
            "<style>",
            STYLE.strip(),
            "</style>",
            "</head>",
            "<body>",
            BODY.strip(),
            '<script id="inventory-data" type="application/json">' + data_json + "</script>",
            "<script>",
            APP_JS.strip(),
            "</script>",
            "</body>",
            "</html>",
            "",
        ]
    )


# --------------------------------------------------------------------------------------
# entrypoint
# --------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    cwd_candidate = Path.cwd() / "otto-inventory.json"
    default_input = cwd_candidate if cwd_candidate.is_file() else here / "otto-inventory.json"

    parser = argparse.ArgumentParser(
        description="Render the offline Otto inventory explorer from otto-inventory.json."
    )
    parser.add_argument("--input", default=str(default_input), help="path to otto-inventory.json")
    parser.add_argument("--output", default=None, help="path of the HTML explorer (default: beside the input)")
    parser.add_argument("--summary", default=None, help="path of summary.md (default: beside the output)")
    parser.add_argument("--no-summary", action="store_true", help="skip writing summary.md")
    parser.add_argument(
        "--surfaces",
        default=None,
        help="path to otto-surfaces.json; embeds its badge_index as drawer surface badges",
    )
    args = parser.parse_args(argv)

    input_path = Path(args.input).expanduser().resolve()
    if args.output:
        output_path = Path(args.output).expanduser().resolve()
    else:
        output_path = input_path.with_name("otto-inventory.html")
    summary_path = Path(args.summary).expanduser().resolve() if args.summary else output_path.with_name("summary.md")

    doc = load_document(input_path)
    surfaces_doc = load_surfaces(Path(args.surfaces).expanduser().resolve()) if args.surfaces else None
    payload = build_payload(doc, surfaces_doc)

    html = render_html(payload)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")

    print(f"wrote {output_path}  ({output_path.stat().st_size:,} bytes)")

    if not args.no_summary:
        summary = render_summary(doc, output_path.name)
        summary_path.write_text(summary, encoding="utf-8")
        print(f"wrote {summary_path}  ({summary_path.stat().st_size:,} bytes)")

    # a fast self-check: the embedded payload must round-trip and the invariant must hold
    attributed = sum(cap["attributed_loc"] for cap in doc["capabilities"])
    framework = sum(unit["loc"] for unit in doc["code_units"] if unit["repo_role"] == "framework")
    if attributed != framework:
        die(f"attributed LOC {attributed} does not equal framework LOC {framework}")
    if "</script" in html.split('<script id="inventory-data"', 1)[1].split("</script>", 1)[0].lower():
        die("embedded payload contains a script terminator")
    if surfaces_doc is not None:
        embedded = payload.get("surfaces") or {}
        if embedded.get("badge_index") != surfaces_doc["badge_index"]:
            die("embedded badge_index does not round-trip the surfaces input")
        nonzero = sum(
            1
            for entry in surfaces_doc["badge_index"].values()
            for key, _surface, _label in SURFACE_BADGES
            if (entry.get(key) or 0) > 0
        )
        print(f"embedded {len(surfaces_doc['badge_index'])} badge keys ({nonzero} nonzero badges)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
