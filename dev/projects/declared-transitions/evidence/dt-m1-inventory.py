#!/usr/bin/env python3
"""DT-M1 live-record inventory: read astrid-dev record files as text only.

Usage: python3 dt-m1-inventory.py <astrid-dev-checkout> [--residuals]

Reads plans/*/tasks.md tables (no astrid-dev code is imported or run) and
classifies each Progress cell with the shapes that scripts/otto_dev.py at the
recorded SHA writes or reads. Prints counts per shape plus cross-cutting
flags. `--residuals` also prints a template for every cell that fell into a
residual bucket.
"""

import re
import sys
from collections import Counter
from pathlib import Path

# Shape patterns mirror astrid-dev scripts/otto_dev.py at the recorded SHA.
HOLDER = re.compile(r"(?:^|\[ \]\s+|;\s*)holder:\s*([^\s;]+)")  # :740
CARRIED_OPEN = re.compile(r"(Release \d+ \([^()|]+\)) — \[ \][^|\[\]]*")  # :748
CARRIED_CLOSED = re.compile(r"\[x\] (Release \d+ \([^()|]+\)) — ((?:merged|landed) .*)")  # :749
CARRIED_NOTE = re.compile(r"(Release \d+ \([^()|]+\)) — (?!\[[ x~]\])(?!.*\bholder:)(?!.*\[[x~]\])[^|]+")  # :752
RECORDED_HOLD = re.compile(r"(?:Release \d+ \([^()|]+\) — )?\[[ ]\] (blocked:|waiting on)\s*([^;]+)")  # :760
OPEN_NOTE = re.compile(
    r"\[ \] (?!blocked:|waiting on\b)(?:— |(?!.*\bmerged\b)(?!.*READY-PROOF))(?!.*\bholder:)(?!.*\[[x~]\])[^|]+")  # :761
PROOF_ONLY = re.compile(
    r"\[x\] proof-only, nothing pushed; accepted receipt (\S+); READY-PROOF (\S+); claims left: (\S.*)")  # :1130
LANDED_ONLY = re.compile(
    r"\[x\] landed ([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@([0-9a-f]{40}) on (release/\d+/main); "
    r"accepted receipt (\S+); READY-PROOF (\S+); claims left: (\S.*)")  # :1133
ACCEPT_ALSO = re.compile(r"also ([\w.-]+/[\w.-]+)@([0-9a-f]{40}) READY-PROOF #(\d+) run (\S+); ")  # :1390
REVIEW_LEGACY = re.compile(
    r"\[x\] rounds used: \d+ of \d+, over limit, closed before the 1 Dec 2026 rule; "
    r"closed on rows (RS\d+[a-z]?|R)\.(\d+)[–-](?:(RS\d+[a-z]?|R)\.)?(\d+)\b")  # :1592
RECORD_CORRECTION = re.compile(r"\[x\] record correction landed in astrid-dev#(\d+): .+")  # :1598
LEGACY_COMMIT = re.compile(r"(?:\b(Agent|Runtime|App|Dev|VibeComfy)\s+`?)?(?<![0-9A-Za-z])([0-9a-f]{7,40})(?![0-9A-Za-z])")  # :1708
MERGED_TOOL = re.compile(
    r"\[x\] merged ([0-9a-f]{40}); READY-PROOF (\S+); proof (\S+); ((?:also [^;]*; )*)claims left: (.*)")  # :1456
REVIEW_ID = re.compile(r"(?:R\d+-\d+-)?(?:RS\d+[a-z]?|R)")  # :403
VERDICT = re.compile(r"\bverdict: (ACCEPT|HOLD) (\S+)")
ROUNDS_USED = re.compile(r"\brounds used:\s*(\d+)\s*of\s*(\d+)")
COMMENT_LINK = r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/([1-9]\d*)#issuecomment-([1-9]\d*)"
REVIEW_BY_HAND = re.compile(rf"\[[ x]\] Round (\d+)/(\d+);[^|]*?\bACCEPT\b[^|]*?({COMMENT_LINK})")  # :801

CONT38_ORIGINALS = {
    "38-02": ("Release 17 (owner, 28 Nov 2026; continue astrid-runtime#131) — "
              "[ ] in flight: Runtime draft #131 (`17f9698c`); a real macOS run reached "
              "HTTP 200 with the fixture fix; hosted jobs red. Joined to the shared broker "
              "by draft #137 (`e1fb47bf`)"),
    "38-03": ("Release 17 (owner, 28 Nov 2026; continue astrid-runtime#132) — "
              "[ ] in flight: Runtime draft #132; no real Windows run"),
}  # scripts/otto_dev.py:1033-1047 (_DEV_38_CONTINUATIONS)


def split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    cells, cur, i = [], "", 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            cur += "|"
            i += 2
            continue
        if ch == "|":
            cells.append(cur.strip())
            cur = ""
            i += 1
            continue
        cur += ch
        i += 1
    cells.append(cur.strip())
    return cells


def is_separator(cells):
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)


def legacy_candidates(text):
    text = re.sub(r"https?://\S+", " ", text)
    return [(label, sha) for label, sha in LEGACY_COMMIT.findall(text)
            if not (sha.isdecimal() and len(sha) >= 10)][:8]  # _dev_legacy_candidates :1719


def carried_marker(p):
    m = CARRIED_OPEN.match(p) or CARRIED_CLOSED.fullmatch(p) or CARRIED_NOTE.fullmatch(p)
    return m[1] if m else None


def template(p):
    t = re.sub(r"https?://\S+", "<url>", p)
    t = re.sub(r"\b[0-9a-f]{40}\b", "<sha40>", t)
    t = re.sub(r"(?<![0-9A-Za-z])[0-9a-f]{7,39}(?![0-9A-Za-z])", "<sha>", t)
    t = re.sub(r"\d+", "<n>", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:160]


def classify(plan_no, task_id, p):
    """One primary bucket per cell, in reader-precedence order."""
    if plan_no == 38 and task_id in CONT38_ORIGINALS and p.startswith(
            CONT38_ORIGINALS[task_id].split(" — ")[0]):
        original = CONT38_ORIGINALS[task_id]
        pattern = (re.escape(original) + r"(?:; holder: ([A-Za-z0-9][A-Za-z0-9_.:/-]*))?"
                   r"(?:; (\[x\] merged [0-9a-f]{40}; READY-PROOF \S+; proof \S+; claims left: \S.*))?")
        if not re.fullmatch(pattern, p):
            return "continuation-38-invalid"
        if "; [x] merged " in p:
            return "continuation-38-closed-segment"
        if "; holder: " in p:
            return "continuation-38-held-open"
        return "continuation-38-open-unheld"
    m = CARRIED_CLOSED.fullmatch(p)
    if m:
        return "carried-closed-landed" if m[2].startswith("landed ") else "carried-closed-merged"
    if PROOF_ONLY.fullmatch(p):
        return "proof-only"
    if LANDED_ONLY.fullmatch(p):
        return "landed-only"
    m = MERGED_TOOL.fullmatch(p)
    if m:
        return "merged-tool-with-also" if m[4] else "merged-tool-base"
    if REVIEW_LEGACY.match(p):
        return "legacy-review-overlimit"
    if RECORD_CORRECTION.fullmatch(p):
        return "record-correction"
    if VERDICT.search(p):
        return "review-verdict-closed" if p.startswith("[x]") else "review-verdict-open"
    if REVIEW_BY_HAND.search(p):
        return "review-by-hand-open"
    if p.startswith("declined: ") and p.removeprefix("declined: ").strip():
        return "declined"
    if p.startswith("[~]"):
        return "routed-[~]"
    if p.startswith("[x]"):
        if legacy_candidates(p):
            return "legacy-hand-closed-commit"
        return "other-closed-[x]"
    if RECORDED_HOLD.match(p):
        return "recorded-hold"
    if HOLDER.search(p):
        return "held-by-holder"
    if CARRIED_OPEN.fullmatch(p):
        return "carried-open"
    if CARRIED_NOTE.fullmatch(p):
        return "carried-note"
    if ROUNDS_USED.search(p):
        return "review-rounds-open"
    if OPEN_NOTE.fullmatch(p):
        return "open-note"
    if p in ("[ ]", "", "[ ] blocking") or re.fullmatch(r"Release \d+", p):
        return "unclaimed-bare"
    return "other-open"


def flags(p):
    also = ACCEPT_ALSO.findall(p)
    return {
        "carried_marker": carried_marker(p) is not None,
        "continue_fresh": "; continue fresh)" in p,
        "holder": HOLDER.search(p) is not None,
        "also_segments": len(also),
        "also_on_malformed": p.count("also ") - len(also),
        "approved_by": "(approved by https://github.com/" in p,
        "continue_postscript": re.search(r"; continue (?!fresh)", p) is not None,
        "ready_proof_none": "READY-PROOF none" in p,
        "ready_proof_present": "READY-PROOF http" in p,
        "claims_pointer": "claims left: as listed in the READY-PROOF" in p,
        "over_600_chars": len(p) > 600,
        "legacy_candidate": bool(legacy_candidates(p)),
    }


CARD_FIRST_CELLS = {"Task / outcome", "Historical task / outcome", "Historical card / outcome"}

# Leading task-id extraction mirrors Otto's _task_cell (otto/templates.py:469)
# and TASK_ID (otto/templates.py:61) in this repository at the base commit.
TASK_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9]*(?:[.-][A-Za-z0-9]+)*")


def task_cell_id(cell):
    marker_match = re.match(r"^(\*\*|`+)", cell)
    if marker_match:
        marker = marker_match[1]
        close = cell.find(marker, len(marker))
        tail = cell[close + len(marker):] if close != -1 else ""
        if close == -1 or (tail and not tail[0].isspace()):
            return None
        cell = cell[len(marker):close]
    parts = cell.split(maxsplit=1)
    if not parts or not TASK_ID_RE.fullmatch(parts[0]):
        return None
    return parts[0]


ALL_BUCKETS = [
    "continuation-38-closed-segment", "continuation-38-held-open", "continuation-38-open-unheld",
    "continuation-38-invalid", "carried-closed-merged", "carried-closed-landed", "proof-only",
    "landed-only", "merged-tool-base", "merged-tool-with-also", "legacy-review-overlimit",
    "record-correction", "review-verdict-closed", "review-verdict-open", "review-by-hand-open",
    "declined", "routed-[~]", "legacy-hand-closed-commit", "other-closed-[x]", "recorded-hold",
    "held-by-holder", "carried-open", "carried-note", "review-rounds-open", "open-note",
    "unclaimed-bare", "other-open",
]

MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"


def sublabel(bucket, p):
    """Mechanical sub-family for the large hand-written buckets."""
    if bucket == "legacy-hand-closed-commit":
        if re.match(r"\[x\] (?:Release \d+ \([^()|]+\) — )?merged [0-9a-f]{40}; READY-PROOF \S+;", p):
            return "merged-tool-near-miss"
        first = legacy_candidates(p)
        return "labelled-repo-commit" if first and first[0][0] else "bare-candidate-commit"
    if p.startswith("[-]"):
        return "dash-closedlike"
    if bucket == "other-closed-[x]":
        if p == "[x]":
            return "bare-[x]"
        if re.match(rf"\[x\] \d{{1,2}} ({MONTHS})\b", p):
            return "dated-hand-close"
        if re.match(r"\[x\] [Mm]erged into\b", p):
            return "merged-into-prose"
        if re.match(r"\[x\] [Cc]losed by\b", p):
            return "closed-by-prose"
        return "other"
    if bucket == "other-open":
        if p.startswith("[ ]"):
            return "bracket-open-prose"
        if not p.startswith("["):
            return "freeform-no-bracket"
        return "other"
    return ""


def inventory(root):
    root = Path(root)
    card_files = sorted((root / "plans").glob("*/tasks.md"))
    universes = {
        "card": {"rows": 0, "buckets": Counter(), "flags": Counter(), "also_total": 0,
                 "residuals": Counter(), "headers": Counter(), "scaffold": 0,
                 "sublabels": Counter(), "no_id": 0},
        "other": {"rows": 0, "buckets": Counter(), "flags": Counter(), "also_total": 0,
                  "residuals": Counter(), "headers": Counter(), "scaffold": 0,
                  "sublabels": Counter(), "no_id": 0},
    }
    malformed = []
    duplicates = []
    variant_header_rows = 0
    for path in card_files:
        plan_no = int(path.parent.name.split("-", 1)[0]) if path.parent.name[:1].isdigit() else -1
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        seen_ids = {}
        i = 0
        while i < len(lines) - 1:
            if not lines[i].startswith("|") or not is_separator(split_row(lines[i + 1])):
                i += 1
                continue
            header = split_row(lines[i])
            is_card = header and header[0] in CARD_FIRST_CELLS and header[-1] == "Progress"
            universe = universes["card" if is_card else "other"]
            if "Progress" in header:
                universe["headers"][lines[i].strip()] += 1
            j = i + 2
            while j < len(lines) and lines[j].startswith("|"):
                cells = split_row(lines[j])
                if len(cells) != len(header) or "Progress" not in header:
                    if "Progress" in header:
                        malformed.append(f"{path.relative_to(root)}:{j + 1}")
                elif not any(cells):
                    universe["scaffold"] += 1  # Otto read_task_rows skips all-empty scaffold rows
                else:
                    p = cells[header.index("Progress")]
                    task_id = task_cell_id(cells[0]) or ""
                    if is_card and not task_id:
                        universe["no_id"] += 1
                    bucket = classify(plan_no, task_id, p)
                    universe["rows"] += 1
                    universe["buckets"][bucket] += 1
                    if is_card and header != ["Task / outcome", "Route", "Depends on", "Scope",
                                              "Focused proof", "Progress"]:
                        variant_header_rows += 1
                    for name, present in flags(p).items():
                        if present:
                            universe["flags"][name] += 1
                    universe["also_total"] += len(ACCEPT_ALSO.findall(p))
                    if bucket in ("other-closed-[x]", "other-open"):
                        universe["residuals"][template(p)] += 1
                    label = sublabel(bucket, p)
                    if label:
                        universe["sublabels"][(bucket, label)] += 1
                    exact_canonical = header == ["Task / outcome", "Route", "Depends on", "Scope",
                                                  "Focused proof", "Progress"]
                    if exact_canonical and task_id:
                        # _dev_rows (otto_dev.py) raises on a duplicate id across
                        # the exact _DEV_TASK_HEADER tables of one file.
                        if task_id in seen_ids:
                            duplicates.append(f"{path.parent.name} {task_id}")
                        seen_ids[task_id] = j + 1
                j += 1
            i = j
    return universes, malformed, duplicates, variant_header_rows, len(card_files)


def aux_scans(root):
    root = Path(root)
    merged_lines = closed_lines = 0
    for path in sorted((root / "plans").rglob("*.md")) + sorted((root / "releases").rglob("*.md")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("MERGED "):
                merged_lines += 1
            if line.startswith("closed:"):
                closed_lines += 1
    release_continue = {}
    continue_re = re.compile(r"continue (fresh|release/|task/|astrid-|App |Agent |Runtime |from|banodoco/)")
    for path in sorted((root / "releases").glob("*.md")):
        hits = sum(1 for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
                   if continue_re.search(line))
        release_continue[path.name] = hits
    existing_lane = sum(
        1 for path in sorted((root / "plans").glob("*/inputs.md"))
        if "continuation in the existing lane" in path.read_text(encoding="utf-8", errors="replace"))
    return merged_lines, closed_lines, release_continue, existing_lane


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    root = Path(argv[1])
    show_residuals = "--residuals" in argv
    universes, malformed, duplicates, variant_rows, n_files = inventory(root)
    print(f"root: {root}")
    print(f"plans/*/tasks.md files: {n_files}")
    for name in ("card", "other"):
        u = universes[name]
        print(f"\n== universe: {name} == rows: {u['rows']}")
        print("headers (Progress-bearing):")
        for header, count in sorted(u["headers"].items()):
            print(f"  {count} x {header}")
        print("primary buckets (one per row; absent shapes print as 0):")
        total = 0
        for bucket in ALL_BUCKETS:
            print(f"  {u['buckets'].get(bucket, 0):5d}  {bucket}")
            total += u["buckets"].get(bucket, 0)
        print(f"  sum={total} rows={u['rows']} match={total == u['rows']}")
        print(f"scaffold all-empty rows skipped: {u['scaffold']}")
        print(f"card rows with no leading task id: {u['no_id']}")
        print("sub-families of hand-written buckets:")
        for (bucket, label), count in sorted(u["sublabels"].items()):
            print(f"  {count:5d}  {bucket} / {label}")
        print("flags (independent, a row can carry several):")
        for flag, count in sorted(u["flags"].items()):
            print(f"  {count:5d}  {flag}")
        print(f"also segments (other repositories) total: {u['also_total']}")
        if show_residuals:
            print("residual templates:")
            for text, count in sorted(u["residuals"].items(), key=lambda kv: (-kv[1], kv[0])):
                print(f"  {count:5d}  {text}")
    print(f"\nvariant-header card rows: {variant_rows}")
    print(f"malformed rows (cell count != header count): {len(malformed)}")
    for item in malformed:
        print(f"  {item}")
    print(f"duplicate card ids within a file (exact canonical header tables): {len(duplicates)}")
    for item in duplicates:
        print(f"  {item}")
    merged, closed, release_continue, existing_lane = aux_scans(root)
    print("\n== stored board-post text in the checkout ==")
    print(f"lines starting 'MERGED ' in plans/** + releases/**: {merged}")
    print(f"lines starting 'closed:' in plans/** + releases/**: {closed}")
    print("release-page continue lines (releases/*.md):")
    for name, count in sorted(release_continue.items()):
        print(f"  {count:5d}  {name}")
    print(f"release-page continue total: {sum(release_continue.values())}")
    print(f"plans/*/inputs.md with an existing-lane continuation directive: {existing_lane}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
