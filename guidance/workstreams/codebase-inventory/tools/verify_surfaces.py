#!/usr/bin/env python3
"""verify_surfaces.py — independent verifier for the Otto holistic surface run.

Authored directly from the Plan A ("Neon 4-check") verification contract and
kept strictly independent of the W1a/W1b extractors and of the Step 3 assembler
(verifier author != data author). No third-party imports; deterministic output.

--------------------------------------------------------------------------------
FROZEN CORE (check 1)
    --core-sha points at a ``core.sha256`` file. Each non-blank line is
    ``<64-hex-sha256>  <path>`` (git-style, any run of whitespace). Every listed
    file is re-hashed and must match bit-for-bit. Any missing file is a failure.

VERIFIED ARTEFACTS
    --stage d-slice : --file   = ``surface_{a,c}_d.json``  (Described rows)
                      --n-file = ``surface_{a,c}_n.json``  (Extracted rows)
                      Rows are joined by ``row_id``; each D row augments the N
                      row carrying the same id.
    --stage final   : --file   = ``otto-surfaces.json`` with
                      ``{"surfaces": [<row>...], "badge_index": {...}}``.

ROW CONTRACT
    row_id  unique, stable. One of:
              ``path::qualname`` | ``path:LINE-HASH`` | ``env::NAME`` | ``blob::PATH``
            (``LINE`` is decimal digits, ``HASH`` is ``[0-9A-Za-z._]+``)
    surface "A" | "B" | "C" | "F"
    path    relative to --src-dir; must resolve to a real file/dir beneath it.
    cap_id  non-null -> must exist in otto-inventory.json["capabilities"] ids.
            null is allowed ONLY for
              * surface "F" rows, OR
              * Surface C env rows (row_id ``env::*`` / n.class == "env"),
                which MUST carry a non-empty, valid ``cap_ids[]``, OR
              * Surface B drift rows (n.classifier/class == "drift" or
                ":drift" in row_id) that reference guidance/templates outside
                one capability, which MUST carry a valid ``unit_path``.
    n       object of deterministic facts; MUST include non-empty ``signal_ids``
            (list of strings). N and D never mix columns.
    d       optional Described object. Its keys MUST be disjoint from ``n``'s
            (facts and judgements never overwrite one another). It MUST carry
            ``cited_n_ids`` (non-empty, every id present in that row's
            ``n.signal_ids``) OR an explicit ``skip_clause``. Surface labels:
              A : ``port_name`` + ``rationale`` (or ``skip_clause``)
              C : ``label`` in the enum for the row's class (``n.class``):
                    writes  -> record_commit | scratch
                    excepts -> intentional_decision | dodge
                    env     -> user_config | secret | test_hook
              B/F : no extra labels required in Plan A.

ROW CAPS
    A described rows <= 60 ; C total rows <= 250 ; F total rows <= 30.

BADGE INDEX (final stage)
    ``badge_index`` : {key -> {tests_patch, effect_sites, drift_hits, rows:[...]}}
    key  : a capability id, a code-unit path, or ``unit:<code-unit path>``.
    rows : entries ``{"row_id":..., "kind":.., "is_described":..}``. ``kind``
           (or, when absent, the referenced row's surface) classifies an entry:
           A -> tests_patch, C -> effect_sites, B -> drift_hits. Every count
           must equal the number of entries of that kind, every ``row_id`` must
           exist in ``surfaces``, and ``is_described`` must equal whether the
           referenced row carries a ``d`` object.

USAGE
    python3 verify_surfaces.py --stage d-slice --file surface_a_d.json \
        --n-file surface_a_n.json [--core-sha core.sha256] \
        [--inventory otto-inventory.json] [--src-dir otto-inventory-src/otto]
    python3 verify_surfaces.py --stage final --file otto-surfaces.json [...]
    python3 verify_surfaces.py --self-test

Exit 0 only when every check holds; exit 1 on the first non-empty failure set
(fail-closed). ``--json`` emits a machine-readable receipt instead of prose.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import inventory_config  # noqa: E402  (sibling module; the tools dir is on sys.path)

HERE = Path(__file__).resolve().parent
DEFAULT_CORE_SHA = str(HERE / "core.sha256")
DEFAULT_INVENTORY = str(Path.cwd() / "otto-inventory.json")
DEFAULT_SRC_DIR = str(Path.cwd() / inventory_config.DEFAULT_SRC_DIRNAME / "otto")

SURFACES = ("A", "B", "C", "F")
ROW_CAPS = {"A": 60, "C": 250, "F": 30}
SURFACE_KIND = {"A": "tests_patch", "C": "effect_sites", "B": "drift_hits"}
C_ENUM = {
    "writes": {"record_commit", "scratch"},
    "excepts": {"intentional_decision", "dodge"},
    "env": {"user_config", "secret", "test_hook"},
}
ROW_ID_LINE_HASH = re.compile(r"^.+:\d+-[0-9A-Za-z._]+$")
SHA_LINE = re.compile(r"^([0-9a-fA-F]{64})\s+(.+?)\s*$")


# --------------------------------------------------------------------------- #
# diagnostics
# --------------------------------------------------------------------------- #
def add(failures: list, code: str, message: str) -> None:
    failures.append({"code": code, "message": message})


def has(failures: list, code: str) -> bool:
    return any(f["code"] == code for f in failures)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def row_id_ok(row_id) -> bool:
    if not isinstance(row_id, str) or not row_id.strip():
        return False
    if row_id.startswith(("env::", "blob::")):
        return len(row_id) > 5
    if "::" in row_id:
        return True
    return bool(ROW_ID_LINE_HASH.match(row_id))


def resolve_under(src_dir: Path, rel) -> Path | None:
    if not isinstance(rel, str) or not rel.strip():
        return None
    raw = Path(rel)
    candidate = raw if raw.is_absolute() else (src_dir / raw)
    try:
        resolved = candidate.resolve()
        root = src_dir.resolve()
        resolved.relative_to(root)
    except (ValueError, OSError):
        return None
    return resolved if resolved.exists() else None


def is_c_env(surface, row_id, n) -> bool:
    if surface != "C":
        return False
    return (
        (isinstance(row_id, str) and row_id.startswith("env::"))
        or n.get("class") == "env"
        or n.get("classifier") == "env"
        or "env_name" in n
    )


def is_b_drift(surface, row_id, n) -> bool:
    if surface != "B":
        return False
    if n.get("classifier") == "drift" or n.get("class") == "drift":
        return True
    return isinstance(row_id, str) and "drift" in row_id.lower()


def c_class(n) -> str | None:
    cls = n.get("class") or n.get("classifier")
    return cls if cls in C_ENUM else None


def load_rows_doc(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for key in ("surfaces", "rows"):
            if isinstance(obj.get(key), list):
                return obj[key]
    raise ValueError("row document has no list under 'surfaces' or 'rows'")


def load_rows(stage: str, file: Path, n_file: str | None):
    doc = json.loads(Path(file).read_text(encoding="utf-8"))
    if stage == "final":
        badge = doc.get("badge_index") if isinstance(doc, dict) else None
        return load_rows_doc(doc), badge
    if not n_file:
        raise ValueError("--stage d-slice requires --n-file")
    n_rows = load_rows_doc(json.loads(Path(n_file).read_text(encoding="utf-8")))
    d_rows = load_rows_doc(doc)
    merged: dict = {}
    order: list = []
    for row in n_rows:
        if isinstance(row, dict) and isinstance(row.get("row_id"), str):
            merged[row["row_id"]] = dict(row)
            order.append(row["row_id"])
    for row in d_rows:
        if not isinstance(row, dict):
            order.append(None)  # keep, will be flagged
            merged[id(row)] = row
            continue
        rid = row.get("row_id")
        if rid in merged:
            base = merged[rid]
            if "d" in row:
                base["d"] = row["d"]
            for key, value in row.items():
                if key in ("row_id", "d", "n"):
                    continue
                base.setdefault(key, value)
        else:
            merged[rid] = dict(row)
            order.append(rid)
    rows = [merged[k] for k in order if k in merged]
    return rows, None


# --------------------------------------------------------------------------- #
# check 1 — frozen core integrity
# --------------------------------------------------------------------------- #
def check_core(core_sha_path: Path, failures: list) -> None:
    if not core_sha_path.exists():
        add(failures, "E_CORE_SHA_FILE_MISSING", f"core sha file not found: {core_sha_path}")
        return
    lines = [ln for ln in core_sha_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        add(failures, "E_CORE_SHA_FILE_EMPTY", f"core sha file is empty: {core_sha_path}")
        return
    for line in lines:
        match = SHA_LINE.match(line)
        if not match:
            add(failures, "E_CORE_SHA_MALFORMED", f"unparseable core sha line: {line!r}")
            continue
        expected, raw_path = match.group(1).lower(), match.group(2)
        target = Path(raw_path)
        if not target.exists():
            add(failures, "E_CORE_SHA_MISMATCH", f"{raw_path}: listed file is missing")
            continue
        actual = sha256_file(target)
        if actual != expected:
            add(
                failures,
                "E_CORE_SHA_MISMATCH",
                f"{raw_path}: expected {expected}, actual {actual}",
            )


# --------------------------------------------------------------------------- #
# checks 2 & 3 — path/foreign-key integrity, N-vs-D separation, citation
# --------------------------------------------------------------------------- #
def check_rows(rows, src_dir: Path, cap_ids: set, failures: list) -> dict:
    seen: set = set()
    surface_counts = {s: 0 for s in SURFACES}
    a_described = 0

    for index, row in enumerate(rows):
        where = f"row[{index}]"
        if not isinstance(row, dict):
            add(failures, "E_ROW_NOT_OBJECT", f"{where}: row is not a JSON object")
            continue

        row_id = row.get("row_id")
        where = f"row {row_id!r}" if row_id else where

        # row id: present, well formed, unique
        if not isinstance(row_id, str) or not row_id.strip():
            add(failures, "E_ROW_ID_MISSING", f"{where}: missing/empty row_id")
        elif not row_id_ok(row_id):
            add(failures, "E_ROW_ID_FORMAT", f"{where}: row_id not a stable id form")
        elif row_id in seen:
            add(failures, "E_ROW_ID_DUPLICATE", f"{where}: duplicate row_id")
        else:
            seen.add(row_id)

        surface = row.get("surface")
        if surface not in SURFACES:
            add(failures, "E_SURFACE_INVALID", f"{where}: surface {surface!r} not in {SURFACES}")
            surface = None
        else:
            surface_counts[surface] += 1

        # path resolves under src-dir
        if resolve_under(src_dir, row.get("path")) is None:
            add(failures, "E_PATH_UNRESOLVED", f"{where}: path {row.get('path')!r} does not resolve under {src_dir}")

        # n block
        n = row.get("n")
        n_ok = isinstance(n, dict)
        if not n_ok:
            add(failures, "E_N_MISSING", f"{where}: missing/invalid 'n' object")
            n = {}
        signal_ids = n.get("signal_ids")
        if not (isinstance(signal_ids, list) and signal_ids and all(isinstance(s, str) and s for s in signal_ids)):
            add(failures, "E_N_SIGNAL_IDS_EMPTY", f"{where}: 'n.signal_ids' must be a non-empty list of strings")
            signal_ids = []

        # cap_id / cap_ids integrity
        if "cap_id" not in row:
            add(failures, "E_CAP_ID_MISSING", f"{where}: 'cap_id' key is required")
        cap_id = row.get("cap_id")
        if cap_id is not None:
            if cap_id not in cap_ids:
                add(failures, "E_CAP_ID_UNKNOWN", f"{where}: cap_id {cap_id!r} not in inventory capabilities")
        else:
            env_row = is_c_env(surface, row_id, n)
            drift_row = is_b_drift(surface, row_id, n)
            if surface == "F":
                pass
            elif env_row:
                caps = row.get("cap_ids")
                if not (isinstance(caps, list) and caps):
                    add(failures, "E_CAP_IDS_EMPTY", f"{where}: multi-cap C env row needs non-empty 'cap_ids[]'")
                else:
                    for cid in caps:
                        if cid not in cap_ids:
                            add(failures, "E_CAP_ID_UNKNOWN", f"{where}: cap_ids entry {cid!r} not in inventory")
            elif drift_row:
                if resolve_under(src_dir, row.get("unit_path")) is None:
                    add(failures, "E_UNIT_PATH_UNRESOLVED", f"{where}: B drift row needs a valid 'unit_path'")
            else:
                add(failures, "E_CAP_ID_NULL_FORBIDDEN", f"{where}: null cap_id only allowed on F, C env, or B drift rows")

        if isinstance(row.get("cap_ids"), list):
            for cid in row["cap_ids"]:
                if cid not in cap_ids:
                    add(failures, "E_CAP_ID_UNKNOWN", f"{where}: cap_ids entry {cid!r} not in inventory")

        # strictly-separated, fail-closed cited description
        described = "d" in row and row.get("d") is not None
        if surface == "A" and described:
            d_probe = row["d"]
            if not (isinstance(d_probe, dict) and d_probe.get("skip_clause")):
                a_described += 1
        if described:
            check_described(row, n, signal_ids, surface, row_id, where, failures)

    return {"surface_counts": surface_counts, "a_described": a_described}


def check_described(row, n, signal_ids, surface, row_id, where, failures) -> None:
    d = row["d"]
    if not isinstance(d, dict):
        add(failures, "E_D_NOT_OBJECT", f"{where}: 'd' must be an object")
        return

    overlap = sorted(set(d) & set(n))
    if overlap:
        add(failures, "E_D_OVERWRITES_N", f"{where}: d keys overlap n keys {overlap}")

    cited = d.get("cited_n_ids")
    skip = d.get("skip_clause")
    if cited is None:
        if not skip:
            add(failures, "E_D_MISSING_CITATIONS", f"{where}: 'd' needs 'cited_n_ids' or a 'skip_clause'")
    elif not (isinstance(cited, list) and cited and all(isinstance(c, str) and c for c in cited)):
        add(failures, "E_D_MISSING_CITATIONS", f"{where}: 'd.cited_n_ids' must be a non-empty list of strings")
    else:
        known = set(signal_ids)
        for cid in cited:
            if cid not in known:
                add(failures, "E_D_CITED_ID_UNKNOWN", f"{where}: cited id {cid!r} not in this row's n.signal_ids")

    if surface == "A":
        if not skip and not (d.get("port_name") and d.get("rationale")):
            add(failures, "E_D_ENUM_INVALID", f"{where}: A description needs port_name+rationale or skip_clause")
    elif surface == "C":
        cls = c_class(n)
        if cls is None:
            add(failures, "E_D_CLASS_UNKNOWN", f"{where}: C row needs n.class in {sorted(C_ENUM)}")
        elif not skip and d.get("label") not in C_ENUM[cls]:
            add(failures, "E_D_ENUM_INVALID", f"{where}: C {cls} label {d.get('label')!r} not in {sorted(C_ENUM[cls])}")


# --------------------------------------------------------------------------- #
# check 4 — row caps
# --------------------------------------------------------------------------- #
def check_caps(counts: dict, failures: list) -> None:
    a_described = counts["a_described"]
    if a_described > ROW_CAPS["A"]:
        add(failures, "E_ROW_CAP_EXCEEDED", f"Surface A described rows {a_described} > cap {ROW_CAPS['A']}")
    for surface in ("C", "F"):
        total = counts["surface_counts"][surface]
        if total > ROW_CAPS[surface]:
            add(failures, "E_ROW_CAP_EXCEEDED", f"Surface {surface} total rows {total} > cap {ROW_CAPS[surface]}")


# --------------------------------------------------------------------------- #
# check 5 — badge index integrity
# --------------------------------------------------------------------------- #
def check_badge(rows, badge, cap_ids: set, cu_paths: set, failures: list) -> None:
    if badge is None:
        add(failures, "E_BADGE_INDEX_MISSING", "final artefact has no 'badge_index'")
        return
    if not isinstance(badge, dict):
        add(failures, "E_BADGE_INDEX_MISSING", "'badge_index' must be an object")
        return

    row_by_id = {r.get("row_id"): r for r in rows if isinstance(r, dict) and r.get("row_id")}
    for key, value in badge.items():
        key_ok = key in cap_ids or key in cu_paths
        if not key_ok and isinstance(key, str) and key.startswith("unit:"):
            key_ok = key[5:] in cu_paths
        if not key_ok:
            add(failures, "E_BADGE_KEY_UNKNOWN", f"badge key {key!r} is neither a cap_id nor a code-unit path")

        if not isinstance(value, dict):
            add(failures, "E_BADGE_SHAPE", f"badge {key!r} value must be an object")
            continue

        missing = [k for k in ("tests_patch", "effect_sites", "drift_hits", "rows") if k not in value]
        if missing:
            add(failures, "E_BADGE_SHAPE", f"badge {key!r} missing keys {missing}")
            continue
        entries = value["rows"]
        if not isinstance(entries, list):
            add(failures, "E_BADGE_SHAPE", f"badge {key!r} 'rows' must be a list")
            continue

        counts = {"tests_patch": 0, "effect_sites": 0, "drift_hits": 0}
        for entry in entries:
            rid = entry.get("row_id") if isinstance(entry, dict) else entry
            if rid not in row_by_id:
                add(failures, "E_BADGE_ROW_UNKNOWN", f"badge {key!r} references unknown row_id {rid!r}")
                continue
            row = row_by_id[rid]
            kind = entry.get("kind") if isinstance(entry, dict) else None
            if kind is None:
                kind = SURFACE_KIND.get(row.get("surface"))
            if kind not in counts:
                add(failures, "E_BADGE_KIND_INVALID", f"badge {key!r} entry {rid!r} has no valid kind")
                continue
            counts[kind] += 1
            described = "d" in row and row.get("d") is not None
            flag = entry.get("is_described") if isinstance(entry, dict) else None
            if flag is None:
                add(failures, "E_BADGE_IS_DESCRIBED", f"badge {key!r} entry {rid!r} missing 'is_described'")
            elif bool(flag) != described:
                add(failures, "E_BADGE_IS_DESCRIBED", f"badge {key!r} entry {rid!r} is_described={flag} but row described={described}")

        for kind, actual in counts.items():
            declared = value.get(kind)
            if declared != actual:
                add(failures, "E_BADGE_COUNT_MISMATCH", f"badge {key!r}: {kind}={declared} but {actual} matching rows")


# --------------------------------------------------------------------------- #
# driver
# --------------------------------------------------------------------------- #
def verify(stage, file, n_file, core_sha, inventory, src_dir):
    failures: list = []
    src_dir = Path(src_dir)
    check_core(Path(core_sha), failures)

    try:
        rows, badge = load_rows(stage, Path(file), n_file)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        add(failures, "E_ARTEFACT_UNREADABLE", f"cannot load rows: {exc}")
        return {
            "ok": False,
            "stage": stage,
            "rows": 0,
            "failure_count": len(failures),
            "failure_codes": sorted({f["code"] for f in failures}),
            "failures": failures,
        }

    inv = json.loads(Path(inventory).read_text(encoding="utf-8"))
    cap_ids = {c.get("id") for c in inv.get("capabilities", []) if isinstance(c, dict)}
    cu_paths = {c.get("path") for c in inv.get("code_units", []) if isinstance(c, dict)}

    counts = check_rows(rows, src_dir, cap_ids, failures)
    check_caps(counts, failures)
    if stage == "final":
        check_badge(rows, badge, cap_ids, cu_paths, failures)

    return {
        "ok": not failures,
        "stage": stage,
        "rows": len(rows),
        "surface_counts": counts["surface_counts"],
        "a_described": counts["a_described"],
        "failure_count": len(failures),
        "failure_codes": sorted({f["code"] for f in failures}),
        "failures": failures,
    }


# --------------------------------------------------------------------------- #
# built-in self-test — 1 good payload must PASS, 6 bad payloads must FAIL
# --------------------------------------------------------------------------- #
def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


GOOD_ROOT = {
    "surfaces": [
        {
            "row_id": "a.py::foo",
            "surface": "A",
            "path": "a.py",
            "cap_id": "cap.one",
            "n": {"signal_ids": ["N:a.py::foo:patch"], "class": "private_symbol"},
            "d": {
                "cited_n_ids": ["N:a.py::foo:patch"],
                "port_name": "foo_port",
                "rationale": "test patches otto.a.foo",
            },
        },
        {
            "row_id": "env::OTTO_X",
            "surface": "C",
            "path": "b.py",
            "cap_id": None,
            "cap_ids": ["cap.one", "cap.two"],
            "n": {"signal_ids": ["N:env::OTTO_X"], "class": "env", "env_name": "OTTO_X"},
            "d": {"cited_n_ids": ["N:env::OTTO_X"], "label": "user_config"},
        },
        {
            "row_id": "blob::big.bin",
            "surface": "F",
            "path": "big.bin",
            "cap_id": None,
            "n": {"signal_ids": ["N:blob::big.bin"], "bytes": 200000},
        },
    ],
    "badge_index": {
        "cap.one": {
            "tests_patch": 1,
            "effect_sites": 0,
            "drift_hits": 0,
            "rows": [{"row_id": "a.py::foo", "kind": "tests_patch", "is_described": True}],
        },
        "cap.two": {
            "tests_patch": 0,
            "effect_sites": 1,
            "drift_hits": 0,
            "rows": [{"row_id": "env::OTTO_X", "kind": "effect_sites", "is_described": True}],
        },
    },
}


def _copy(obj):
    return json.loads(json.dumps(obj))


def _fixture_case(name, expected_code, payload, mutate_sha=False):
    return {"name": name, "expected_code": expected_code, "payload": payload, "mutate_sha": mutate_sha}


def _build_cases():
    cases = []

    # good
    cases.append(_fixture_case("good_all_checks", None, _copy(GOOD_ROOT), False))

    # 1. frozen core mismatch
    cases.append(_fixture_case("bad_core_sha", "E_CORE_SHA_MISMATCH", _copy(GOOD_ROOT), True))

    # 2. unresolvable path
    payload = _copy(GOOD_ROOT)
    payload["surfaces"][0]["path"] = "missing/nope.py"
    cases.append(_fixture_case("bad_path_unresolved", "E_PATH_UNRESOLVED", payload))

    # 3. unknown foreign key
    payload = _copy(GOOD_ROOT)
    payload["surfaces"][0]["cap_id"] = "cap.does-not-exist"
    cases.append(_fixture_case("bad_cap_id_unknown", "E_CAP_ID_UNKNOWN", payload))

    # 4. D row with no citation and no skip clause
    payload = _copy(GOOD_ROOT)
    payload["surfaces"][0]["d"].pop("cited_n_ids")
    cases.append(_fixture_case("bad_missing_citations", "E_D_MISSING_CITATIONS", payload))

    # 5. surface cap exceeded (F > 30)
    payload = _copy(GOOD_ROOT)
    for i in range(31):
        payload["surfaces"].append(
            {
                "row_id": f"blob::extra/{i}.bin",
                "surface": "F",
                "path": "big.bin",
                "cap_id": None,
                "n": {"signal_ids": [f"N:blob::extra/{i}.bin"]},
            }
        )
    cases.append(_fixture_case("bad_row_cap_exceeded", "E_ROW_CAP_EXCEEDED", payload))

    # 6. badge count drift
    payload = _copy(GOOD_ROOT)
    payload["badge_index"]["cap.one"]["tests_patch"] = 5
    cases.append(_fixture_case("bad_badge_count_mismatch", "E_BADGE_COUNT_MISMATCH", payload))

    return cases


def run_self_test():
    work = Path(tempfile.mkdtemp(prefix="verify-surfaces-selftest-"))
    receipt = {"ok": False, "cases": []}
    try:
        src_dir = work / "src"
        (src_dir / "nested").mkdir(parents=True)
        (src_dir / "a.py").write_text("def foo():\n    return 1\n", encoding="utf-8")
        (src_dir / "b.py").write_text("import os\nos.environ.get('OTTO_X')\n", encoding="utf-8")
        (src_dir / "big.bin").write_bytes(b"0" * 4096)
        (src_dir / "nested" / "unit.md").write_text("# unit\n", encoding="utf-8")

        inventory = {
            "capabilities": [{"id": "cap.one"}, {"id": "cap.two"}],
            "code_units": [{"path": "a.py"}, {"path": "b.py"}],
        }
        inv_path = work / "otto-inventory.json"
        _write_json(inv_path, inventory)

        core_a = work / "verify_inventory_a.py"
        core_b = work / "verify_inventory_b.py"
        core_a.write_text("# frozen verifier copy A\n", encoding="utf-8")
        core_b.write_text("# frozen verifier copy B\n", encoding="utf-8")

        good_sha = {
            "otto-inventory.json": sha256_file(inv_path),
            "verify_inventory_a.py": sha256_file(core_a),
            "verify_inventory_b.py": sha256_file(core_b),
        }
        core_lines = "\n".join(
            f"{good_sha[name]}  {path}" for name, path in (
                ("otto-inventory.json", inv_path),
                ("verify_inventory_a.py", core_a),
                ("verify_inventory_b.py", core_b),
            )
        ) + "\n"

        all_ok = True
        for case in _build_cases():
            case_dir = work / case["name"]
            case_dir.mkdir()
            core_file = case_dir / "core.sha256"
            core_file.write_text(core_lines, encoding="utf-8")
            if case["mutate_sha"]:
                # corrupt one listed digest while the file stays put
                corrupt = core_lines.replace(good_sha["otto-inventory.json"], "f" * 64, 1)
                core_file.write_text(corrupt, encoding="utf-8")

            payload_file = case_dir / "otto-surfaces.json"
            _write_json(payload_file, case["payload"])

            result = verify("final", str(payload_file), None, str(core_file), str(inv_path), str(src_dir))
            expected_code = case["expected_code"]
            if expected_code is None:
                passed = result["ok"]
                detail = "PASS" if passed else f"unexpected failures {result['failure_codes']}"
            else:
                passed = (not result["ok"]) and has(result["failures"], expected_code)
                detail = (
                    "FAIL as expected"
                    if passed
                    else f"expected failure {expected_code}, got ok={result['ok']} codes={result['failure_codes']}"
                )
            all_ok = all_ok and passed
            receipt["cases"].append(
                {
                    "name": case["name"],
                    "expected": "PASS" if expected_code is None else f"FAIL:{expected_code}",
                    "observed_ok": result["ok"],
                    "observed_codes": result["failure_codes"],
                    "passed": passed,
                    "detail": detail,
                }
            )

        receipt["ok"] = all_ok
        receipt["good_passed"] = receipt["cases"][0]["passed"]
        receipt["bad_failed"] = f"{sum(1 for c in receipt['cases'][1:] if c['passed'])}/{len(receipt['cases']) - 1}"
        return receipt
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------- #
# cli
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Independent verifier for otto-surfaces artefacts.")
    parser.add_argument("--stage", choices=["d-slice", "final"], help="artefact stage to verify")
    parser.add_argument("--file", help="surface_{a,c}_d.json or otto-surfaces.json")
    parser.add_argument("--n-file", dest="n_file", help="surface_{a,c}_n.json (d-slice only)")
    parser.add_argument("--core-sha", dest="core_sha", default=DEFAULT_CORE_SHA)
    parser.add_argument("--inventory", default=DEFAULT_INVENTORY)
    parser.add_argument("--src-dir", dest="src_dir", default=DEFAULT_SRC_DIR)
    parser.add_argument("--self-test", dest="self_test", action="store_true")
    parser.add_argument("--json", action="store_true", help="emit a JSON receipt")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    if args.self_test:
        receipt = run_self_test()
        print(json.dumps(receipt, indent=2, sort_keys=True))
        return 0 if receipt["ok"] else 1

    if not args.stage or not args.file:
        print("error: --stage and --file are required (or use --self-test)", file=sys.stderr)
        return 2

    result = verify(args.stage, args.file, args.n_file, args.core_sha, args.inventory, args.src_dir)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for failure in result["failures"]:
            print(f"[FAIL {failure['code']}] {failure['message']}")
        verdict = "PASS" if result["ok"] else "FAIL"
        print(f"{verdict}: stage={result['stage']} rows={result['rows']} failures={result.get('failure_count', 0)}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
