#!/usr/bin/env python3
"""assemble_surfaces.py — Step 3 assembler for the Otto holistic surface run.

Merges the Step 1-2 surface artefacts into the canonical
``otto-surfaces.json`` (with a precomputed ``badge_index``), exports four flat
CSVs, and emits the deterministic stratified 20-row Astra spot-check packet.

Inputs (all under ``surfaces-run/``):
    surface_a_n.json  90 Extracted rows   surface_a_d.json  58 described blocks
    surface_b_n.json  1 dead-command drift row + measured agent-test coverage
    rs0_5b_diff_artifact.json  guidance replacement diff (embedded in meta)
    surface_c_n.json  182 Extracted rows  surface_c_d.json  182 described blocks
    surface_f_n.json  30 mechanical hygiene rows
    desloppify_run.json  raw detector run (summarised into meta.desloppify)

Outputs:
    ../otto-surfaces.json           verified by verify_surfaces.py --stage final
    ../surface_a_ports.csv          ../surface_b_prose.csv
    ../surface_c_effects.csv        ../surface_f_hygiene.csv
    spotcheck_packet_r1.json        stratified 20-row Astra packet

The assembler never mutates the inventory, the frozen core, or any repo.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
from pathlib import Path

import inventory_config  # noqa: E402  (sibling module; the tools dir is on sys.path)

# Resolved by ``configure`` from the portable CLI flags; no machine path is compiled in.
BASE = Path(".")
RUN = Path(".")
SRC = Path("otto")
AS_OF = "1970-01-01"
SEED = 42


def configure(settings, run_dir: Path) -> None:
    """Bind the module globals from a resolved ``inventory_config.Settings``."""
    global BASE, RUN, SRC, AS_OF
    BASE = settings.out_dir.expanduser()
    RUN = run_dir.expanduser()
    SRC = (settings.src_dir / "otto").expanduser()
    AS_OF = settings.as_of_date.isoformat()


# --------------------------------------------------------------------------- #
# io helpers
# --------------------------------------------------------------------------- #
def load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rows_doc(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for key in ("surfaces", "rows"):
            if isinstance(obj.get(key), list):
                return obj[key]
    raise ValueError("row document has no list under 'surfaces' or 'rows'")


def read_lines(rel: str, start: int, count: int, src: Path | None = None):
    src = SRC if src is None else src
    path = src / rel
    if not path.exists() or path.is_dir():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    lo = max(1, start)
    hi = min(len(lines), start + count - 1)
    return [{"line": i, "text": lines[i - 1]} for i in range(lo, hi + 1)]


def find_attr_line(rel: str, attr: str, src: Path | None = None):
    """Line of the attribute's definition; falls back to its import/reference site."""
    src = SRC if src is None else src
    path = src / rel
    if not path.exists() or path.is_dir() or not attr:
        return None
    text_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    strong = (
        re.compile(rf"^\s*(?:async\s+def|def|class)\s+{re.escape(attr)}\b"),
        re.compile(rf"^\s*{re.escape(attr)}\s*="),
        re.compile(rf"^\s*{re.escape(attr)}\s*:"),
    )
    word = re.compile(rf"\b{re.escape(attr)}\b")
    fallback = None
    for i, line in enumerate(text_lines, 1):
        if any(p.match(line) for p in strong):
            return i
        if fallback is None and word.search(line):
            fallback = i
    return fallback


# --------------------------------------------------------------------------- #
# merge
# --------------------------------------------------------------------------- #
def merge_described(n_rows, d_rows) -> list:
    """Attach each ``d`` block onto its matching ``row_id`` (leaving others bare)."""
    d_map = {}
    for row in d_rows:
        rid = row.get("row_id")
        if rid is not None and row.get("d") is not None:
            d_map[rid] = row["d"]
    merged = []
    for row in n_rows:
        out = {k: v for k, v in row.items() if k != "d"}
        block = d_map.get(row.get("row_id"))
        if block is not None:
            out["d"] = block
        merged.append(out)
    matched = sum(1 for r in merged if "d" in r)
    return merged, matched, len(d_map)


# --------------------------------------------------------------------------- #
# inventory cross-references
# --------------------------------------------------------------------------- #
def is_valid_key(key, cap_ids, cu_paths) -> bool:
    if not isinstance(key, str) or not key:
        return False
    if key in cap_ids or key in cu_paths:
        return True
    if key.startswith("unit:"):
        return key[5:] in cu_paths
    return False


def n_class_of(n) -> str | None:
    return n.get("n_class") or n.get("class") or n.get("classifier")


def row_summary(row) -> str:
    surface = row.get("surface")
    n = row.get("n") or {}
    d = row.get("d") or {}
    if surface == "A":
        port = d.get("port_name") or d.get("skip_clause") or "-"
        return f"patch target {n.get('attr')} ({n_class_of(n)}) ref_count={n.get('ref_count')} -> {port}"
    if surface == "C":
        kind = n.get("kind") or n.get("handler_type") or n.get("var_name") or ""
        return f"{n.get('class')}/{kind} {n.get('enclosing_qualname') or n.get('var_name') or ''}".strip()
    if surface == "B":
        return f"drift: {n.get('cited_cmd')!r} ({n.get('reason')})"
    if surface == "F":
        return f"{n.get('subkind')} {n.get('group') or n.get('path_label') or row.get('path')}"
    return surface or "?"


def label_or_port(row):
    surface = row.get("surface")
    n = row.get("n") or {}
    d = row.get("d") or {}
    if surface == "A":
        return d.get("port_name") or d.get("skip_clause")
    if surface == "C":
        return d.get("label")
    if surface == "B":
        return n.get("class")
    return None


SURFACE_KIND = {"A": "tests_patch", "C": "effect_sites", "B": "drift_hits"}


def badge_keys_for(row, cap_ids, cu_paths) -> list:
    """Every {cap_id, code-unit path} key a row attaches to (deduped, valid only)."""
    surface = row.get("surface")
    n = row.get("n") or {}
    raw: list = []
    if surface == "A":
        raw.append(row.get("cap_id"))
        raw.append(row.get("path"))
    elif surface == "C":
        raw.append(row.get("cap_id"))
        raw.extend(row.get("cap_ids") or [])
        raw.append(row.get("path"))
        raw.append(row.get("unit_path"))
    elif surface == "B":
        raw.append(row.get("cap_id"))
        raw.append(row.get("unit_path"))
    keys: list = []
    seen = set()
    for key in raw:
        if is_valid_key(key, cap_ids, cu_paths) and key not in seen:
            seen.add(key)
            keys.append(key)
    return keys


def build_badge_index(rows, cap_ids, cu_paths):
    badge: dict = {}
    for row in rows:
        surface = row.get("surface")
        kind = SURFACE_KIND.get(surface)
        if kind is None:  # F rows carry no capability/unit attribution
            continue
        described = "d" in row and row.get("d") is not None
        entry = {
            "row_id": row.get("row_id"),
            "surface": surface,
            "kind": kind,
            "is_described": bool(described),
            "summary": row_summary(row),
            "label_or_port": label_or_port(row),
            "n_class": n_class_of(row.get("n") or {}),
        }
        for key in badge_keys_for(row, cap_ids, cu_paths):
            bucket = badge.setdefault(
                key,
                {"tests_patch": 0, "effect_sites": 0, "drift_hits": 0, "rows": []},
            )
            bucket[kind] += 1
            bucket["rows"].append(dict(entry))
    # deterministic ordering: keys sorted, rows sorted by row_id
    ordered = {}
    for key in sorted(badge):
        bucket = badge[key]
        bucket["rows"].sort(key=lambda e: (e["row_id"] or ""))
        ordered[key] = bucket
    return ordered


# --------------------------------------------------------------------------- #
# inventory symbol lookup (for the seam rows)
# --------------------------------------------------------------------------- #
def inventory_symbol(path, attr, cu_by_path, caps):
    """Locate ``attr`` inside otto-inventory.json (code unit + capability prose)."""
    result = {"path": path, "attr": attr}
    cu = cu_by_path.get(path)
    if cu:
        result["code_unit_path"] = path
        result["code_unit_summary"] = cu.get("summary")
        result["primary_cap_id"] = cu.get("primary_cap_id")
        result["code_unit_capabilities"] = cu.get("capabilities")
        result["code_unit_key_symbols"] = cu.get("key_symbols")
        result["key_symbol_match"] = attr in (cu.get("key_symbols") or [])
        if result["key_symbol_match"]:
            result["key_symbol"] = attr
    mentions = []
    for cap in caps:
        for field in ("how_it_works", "purpose", "one_line_purpose"):
            text = cap.get(field) or ""
            idx = text.find(attr)
            if idx >= 0:
                mentions.append(
                    {
                        "cap_id": cap.get("id"),
                        "field": field,
                        "excerpt": text[max(0, idx - 70) : idx + 90].strip(),
                    }
                )
    result["capability_mentions"] = mentions[:3]
    result["found"] = bool(result.get("key_symbol_match")) or bool(mentions)
    return result


# --------------------------------------------------------------------------- #
# CSV exports
# --------------------------------------------------------------------------- #
def write_csv(path: Path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def csv_a(rows):
    header = [
        "row_id", "path", "cap_id", "n_class", "attr", "target_kind", "ref_count",
        "test_file_count", "test_files", "is_stdlib_or_builtin", "is_d_candidate",
        "mechanisms", "is_described", "port_name", "skip_clause", "rationale",
    ]
    out = []
    for r in rows:
        n, d = r["n"], r.get("d") or {}
        out.append([
            r["row_id"], r["path"], r.get("cap_id"), n_class_of(n), n.get("attr"),
            n.get("target_kind"), n.get("ref_count"), n.get("test_file_count"),
            ";".join(n.get("test_files") or []), n.get("is_stdlib_or_builtin"),
            n.get("is_d_candidate"), ";".join(f"{k}={v}" for k, v in (n.get("mechanisms") or {}).items()),
            bool(d), d.get("port_name"), d.get("skip_clause"), d.get("rationale"),
        ])
    return header, out


def csv_b(rows, coverage):
    header = ["row_id", "surface", "path", "unit_path", "line", "cap_id", "cited_cmd", "reason", "class", "note"]
    out = []
    for r in rows:
        n = r["n"]
        out.append([
            r["row_id"], r["surface"], r["path"], r.get("unit_path"), r.get("line"),
            r.get("cap_id"), n.get("cited_cmd"), n.get("reason"), n.get("class"), "",
        ])
    tested = coverage.get("tested_count")
    total = coverage.get("total_workstreams")
    ratio = coverage.get("coverage_ratio")
    out.append([
        "coverage-summary", "B", coverage.get("workstreams_dir"), coverage.get("cases_dir"),
        "", "", "", "",
        "",
        f"agent-test coverage: {tested}/{total} workstreams exercised by "
        f"{coverage.get('test_case_count')} cases (ratio {ratio}); "
        f"{coverage.get('untested_count')} untested",
    ])
    return header, out


def csv_c(rows):
    header = [
        "row_id", "subkind", "class", "kind", "path", "unit_path", "line", "cap_id",
        "enclosing_qualname", "is_atomic", "handler_type", "is_broad", "handler_class",
        "in_commit_path", "var_name", "reader_count", "is_described", "label", "rationale",
    ]
    out = []
    for r in rows:
        n, d = r["n"], r.get("d") or {}
        out.append([
            r["row_id"], r.get("subkind"), n.get("class"), n.get("kind"), r["path"],
            r.get("unit_path"), r.get("line"), r.get("cap_id"), n.get("enclosing_qualname"),
            n.get("is_atomic"), n.get("handler_type"), n.get("is_broad"), n.get("handler_class"),
            n.get("in_commit_path"), n.get("var_name"), n.get("reader_count"),
            bool(d), d.get("label"), d.get("rationale"),
        ])
    return header, out


def csv_f(rows):
    header = ["row_id", "subkind", "path", "group", "file_count", "loc", "by_ext", "entrypoints"]
    out = []
    for r in rows:
        n = r["n"]
        out.append([
            r["row_id"], n.get("subkind"), r["path"], n.get("group"), n.get("file_count"),
            n.get("loc"), ";".join(f"{k}={v}" for k, v in (n.get("by_ext") or {}).items()),
            ";".join(n.get("entrypoints") or []),
        ])
    return header, out


# --------------------------------------------------------------------------- #
# spot-check packet
# --------------------------------------------------------------------------- #
def pick(pool, pred, key):
    hits = [r for r in pool if pred(r)]
    hits.sort(key=key)
    return hits


def c_source_context(row, nlines=8):
    line = row.get("line")
    if not isinstance(line, int):
        return []
    start = max(1, line - 3)
    return read_lines(row["path"], start, nlines)


def a_d_row(row, cu_by_path, caps):
    n = row["n"]
    attr = n.get("attr")
    line = find_attr_line(n.get("prod_module_path") or row["path"], attr or "")
    snippet = read_lines(n.get("prod_module_path") or row["path"], max(1, (line or 1) - 2), 5) if line else []
    return {
        "surface": row["surface"],
        "stratum": row.get("_stratum"),
        "row_id": row["row_id"],
        "path": row["path"],
        "cap_id": row.get("cap_id"),
        "n": n,
        "d": row.get("d"),
        "test_call_sites": n.get("call_sites") or [],
        "prod_attr_line": line,
        "prod_snippet": snippet,
    }


def a_seam_row(row, cu_by_path, caps):
    n = row["n"]
    attr = n.get("attr")
    path = row["path"]
    line = find_attr_line(path, attr or "")
    return {
        "surface": row["surface"],
        "stratum": "existing_public_seam",
        "row_id": row["row_id"],
        "path": path,
        "cap_id": row.get("cap_id"),
        "n": n,
        "test_call_sites": n.get("call_sites") or [],
        "prod_attr_line": line,
        "prod_snippet": read_lines(path, max(1, (line or 1) - 2), 5) if line else [],
        "inventory_symbol": inventory_symbol(path, attr, cu_by_path, caps),
    }


def c_packet_row(row, stratum):
    return {
        "surface": row["surface"],
        "stratum": stratum,
        "row_id": row["row_id"],
        "subkind": row.get("subkind"),
        "path": row["path"],
        "unit_path": row.get("unit_path"),
        "line": row.get("line"),
        "cap_id": row.get("cap_id"),
        "cap_ids": row.get("cap_ids"),
        "n": row["n"],
        "d": row.get("d"),
        "source_context": c_source_context(row),
        "reader_lines": [
            {"path": rd.get("path"), "line": rd.get("line"),
             "text": (read_lines(rd.get("path"), rd.get("line"), 1) or [{}])[0].get("text")}
            for rd in (row["n"].get("readers") or [])
        ][:4],
    }


def build_packet(a_rows, c_rows, cu_by_path, caps):
    a_by_id = {r["row_id"]: r for r in a_rows}
    c_by_id = {r["row_id"]: r for r in c_rows}

    # ---- Surface A: top 5 D rows by ref_count ---------------------------------
    d_rows = [r for r in a_rows if "d" in r]
    ranked = sorted(d_rows, key=lambda r: (-(r["n"].get("ref_count") or 0), r["row_id"]))
    top_d = ranked[:5]

    # ---- Surface A: 2 skipped D rows (white-box helper + peripheral) ----------
    white_box = pick(
        d_rows,
        lambda r: r["d"].get("skip_clause") == "white-box-internal-helper-use-public-caller",
        lambda r: (-(r["n"].get("ref_count") or 0), r["row_id"]),
    )[:1]
    peripheral = pick(
        d_rows,
        lambda r: r["d"].get("skip_clause") == "peripheral-rs0-3-scope",
        lambda r: (-(r["n"].get("ref_count") or 0), r["row_id"]),
    )[:1]

    # ---- Surface A: 3 existing_public_seam rows by ref_count ------------------
    seam = pick(
        a_rows,
        lambda r: r["n"].get("n_class") == "existing_public_seam",
        lambda r: (-(r["n"].get("ref_count") or 0), r["row_id"]),
    )[:3]

    a_packet = []
    for r in top_d:
        r["_stratum"] = "D:top-ref-count"
        a_packet.append(a_d_row(r, cu_by_path, caps))
    for r in white_box + peripheral:
        r["_stratum"] = "D:skipped-" + r["d"].get("skip_clause")
        a_packet.append(a_d_row(r, cu_by_path, caps))
    for r in seam:
        a_packet.append(a_seam_row(r, cu_by_path, caps))

    # ---- Surface C -----------------------------------------------------------
    writes = [r for r in c_rows if r["n"].get("class") == "writes"]
    excepts = [r for r in c_rows if r["n"].get("class") == "excepts"]
    envs = [r for r in c_rows if r["n"].get("class") == "env"]

    def dlabel(r):
        return (r.get("d") or {}).get("label")

    w_nat = pick(writes, lambda r: dlabel(r) == "record_commit" and r["n"].get("kind") == "write_text",
                 lambda r: r["row_id"])[:1]
    w_atomic = pick(writes, lambda r: dlabel(r) == "record_commit" and r["n"].get("kind") == "os.replace",
                    lambda r: r["row_id"])[:1]
    w_scratch = pick(writes, lambda r: dlabel(r) == "scratch" and r["n"].get("in_temp_replace_pattern"),
                     lambda r: r["row_id"])[:1]
    if not w_scratch:
        w_scratch = pick(writes, lambda r: dlabel(r) == "scratch", lambda r: r["row_id"])[:1]

    e_exc = pick(excepts, lambda r: dlabel(r) == "dodge" and r["n"].get("handler_type") == "Exception",
                 lambda r: r["row_id"])[:1]
    e_oserr = pick(excepts, lambda r: dlabel(r) == "dodge" and r["n"].get("handler_type") == "OSError",
                   lambda r: r["row_id"])[:1]
    e_intent = pick(excepts, lambda r: dlabel(r) == "intentional_decision", lambda r: r["row_id"])[:1]

    v_secret = pick(envs, lambda r: dlabel(r) == "secret", lambda r: r["row_id"])[:2]
    v_config = pick(envs, lambda r: dlabel(r) in ("user_config", "test_hook"), lambda r: r["row_id"])[:1]

    strata = [
        ("writes:record_commit:non-atomic.write_text", w_nat),
        ("writes:record_commit:atomic.os_replace", w_atomic),
        ("writes:scratch:temp-replace", w_scratch),
        ("excepts:dodge:Exception", e_exc),
        ("excepts:dodge:OSError", e_oserr),
        ("excepts:intentional_decision", e_intent),
        ("env:secret", v_secret[:1]),
        ("env:secret", v_secret[1:2]),
        ("env:user_config-or-test_hook", v_config),
    ]

    c_packet = []
    used = set()
    for stratum, group in strata:
        for r in group:
            c_packet.append(c_packet_row(r, stratum))
            used.add(r["row_id"])

    # ---- Surface C: 1 deterministic random row from the remainder -------------
    remaining = sorted((r for r in c_rows if r["row_id"] not in used), key=lambda r: r["row_id"])
    rng = random.Random(SEED)
    chosen = rng.choice(remaining)
    c_packet.append(c_packet_row(chosen, f"random:seed={SEED}"))

    packet = {
        "packet": "otto-surfaces spot-check r1",
        "spec": "Opus L3-B1 stratified 20-row packet",
        "generated_by": "assemble_surfaces.py",
        "as_of": AS_OF,
        "recipient": "Astra (S)",
        "seed": SEED,
        "counts": {"A": len(a_packet), "C": len(c_packet), "total": len(a_packet) + len(c_packet)},
        "note": "Rich source snippets included so Astra never has to crawl raw files.",
        "surface_a": a_packet,
        "surface_c": c_packet,
        "rows": a_packet + c_packet,
    }
    return packet


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Assemble the Otto holistic surface artefacts: otto-surfaces.json, the flat CSVs "
            "and the stratified spot-check packet."
        )
    )
    parser.add_argument(
        "--run-dir",
        default=None,
        help="directory holding the surface_*.json inputs (default: <out-dir>)",
    )
    parser.add_argument(
        "--inventory",
        default=None,
        help="path to otto-inventory.json (default: <out-dir>/otto-inventory.json)",
    )
    inventory_config.add_arguments(parser)
    args = parser.parse_args(argv)
    settings = inventory_config.load(args)
    run_dir = Path(args.run_dir) if args.run_dir else settings.out_dir
    inventory = Path(args.inventory) if args.inventory else settings.out_dir / "otto-inventory.json"
    configure(settings, run_dir)

    inv = load(inventory)
    caps = inv.get("capabilities", [])
    code_units = inv.get("code_units", [])
    cap_ids = {c.get("id") for c in caps if isinstance(c, dict)}
    cu_paths = {c.get("path") for c in code_units if isinstance(c, dict)}
    cu_by_path = {c.get("path"): c for c in code_units if isinstance(c, dict)}

    a_n = load(RUN / "surface_a_n.json")
    a_d = load(RUN / "surface_a_d.json")
    b_n = load(RUN / "surface_b_n.json")
    rs = load(RUN / "rs0_5b_diff_artifact.json")
    c_n = load(RUN / "surface_c_n.json")
    c_d = load(RUN / "surface_c_d.json")
    f_n = load(RUN / "surface_f_n.json")
    ds = load(RUN / "desloppify_run.json")

    a_rows, a_matched, a_blocks = merge_described(rows_doc(a_n), rows_doc(a_d))
    c_rows, c_matched, c_blocks = merge_described(rows_doc(c_n), rows_doc(c_d))
    b_rows = rows_doc(b_n)
    f_rows = rows_doc(f_n)

    surfaces = a_rows + b_rows + c_rows + f_rows

    badge = build_badge_index(surfaces, cap_ids, cu_paths)

    # ---- desloppify summary ---------------------------------------------------
    scan = ds.get("scan_summary", {})
    stats = scan.get("stats", {})
    requested = ds.get("requested_detectors", {})
    smells = ds.get("smells", {})
    mech = ds.get("mechanical_detectors", {})
    commands = ds.get("commands", [])
    cli_quirks = [
        {"step": c.get("step"), "status": c.get("status"), "exit_code": c.get("exit_code"),
         "order": i}
        for i, c in enumerate(commands)
        if c.get("exit_code") != 0 or c.get("status") != "ok"
    ]
    desloppify_meta = {
        "tool": ds.get("tool", {}).get("name"),
        "version": ds.get("tool", {}).get("version"),
        "version_note": ds.get("tool", {}).get("version_note"),
        "mode": ds.get("tool", {}).get("mode"),
        "objective_score": scan.get("objective_score"),
        "strict_score": scan.get("strict_score"),
        "overall_score": scan.get("overall_score"),
        "issues_total": stats.get("total"),
        "issues_open": stats.get("open"),
        "by_tier": stats.get("by_tier"),
        "zone_distribution": scan.get("zone_distribution"),
        "requested_detector_counts": {name: d.get("count") for name, d in requested.items()},
        "smell_counts": {e.get("id"): e.get("count") for e in smells.get("entries", [])},
        "smells_produced_count": smells.get("produced_count"),
        "mechanical_detector_counts": {k: v.get("entry_count") for k, v in mech.items()},
        "cli_quirks": cli_quirks,
        "classify_error_strategy": ds.get("classify_error_strategy"),
    }

    meta = {
        "title": "Otto holistic surface run — assembled artefacts",
        "generated_by": "assemble_surfaces.py",
        "as_of": AS_OF,
        "source_snapshot": str(SRC),
        "inventory": "otto-inventory.json",
        "merge": {
            "surface_a": {"n_rows": len(a_rows), "d_blocks": a_blocks, "merged": a_matched},
            "surface_c": {"n_rows": len(c_rows), "d_blocks": c_blocks, "merged": c_matched},
            "surface_b_rows": len(b_rows),
            "surface_f_rows": len(f_rows),
            "total_rows": len(surfaces),
        },
        "surface_a": a_n.get("metadata"),
        "surface_c": c_n.get("metadata"),
        "surface_f": {k: v for k, v in f_n.items() if k != "rows"},
        "surface_b": {k: v for k, v in b_n.items() if k not in ("rows",)},
        "rs0_5b_diff": rs,
        "agent_test_coverage": b_n.get("measured_agent_test_coverage"),
        "desloppify": desloppify_meta,
        "badge_index_keys": len(badge),
        "badge_index_coverage": {
            "cap_ids_with_rows": sum(1 for k in badge if k in cap_ids),
            "code_unit_paths_with_rows": sum(1 for k in badge if k in cu_paths),
            "total_keys": len(badge),
        },
    }

    out = {"meta": meta, "surfaces": surfaces, "badge_index": badge}
    (BASE / "otto-surfaces.json").write_text(
        json.dumps(out, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )

    # ---- CSVs ----------------------------------------------------------------
    h, rws = csv_a(a_rows); write_csv(BASE / "surface_a_ports.csv", h, rws)
    h, rws = csv_b(b_rows, b_n.get("measured_agent_test_coverage") or {}); write_csv(BASE / "surface_b_prose.csv", h, rws)
    h, rws = csv_c(c_rows); write_csv(BASE / "surface_c_effects.csv", h, rws)
    h, rws = csv_f(f_rows); write_csv(BASE / "surface_f_hygiene.csv", h, rws)

    # ---- spot-check packet ----------------------------------------------------
    packet = build_packet(a_rows, c_rows, cu_by_path, caps)
    (RUN / "spotcheck_packet_r1.json").write_text(
        json.dumps(packet, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )

    print(json.dumps({
        "surfaces": len(surfaces),
        "by_surface": {
            "A": len(a_rows), "B": len(b_rows), "C": len(c_rows), "F": len(f_rows),
        },
        "a_described": a_matched, "c_described": c_matched,
        "badge_index_keys": len(badge),
        "badge_cap_ids": meta["badge_index_coverage"]["cap_ids_with_rows"],
        "badge_cu_paths": meta["badge_index_coverage"]["code_unit_paths_with_rows"],
        "packet_rows": packet["counts"],
        "csv": {
            "surface_a_ports": len(a_rows),
            "surface_b_prose": len(b_rows) + 1,
            "surface_c_effects": len(c_rows),
            "surface_f_hygiene": len(f_rows),
        },
    }, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
