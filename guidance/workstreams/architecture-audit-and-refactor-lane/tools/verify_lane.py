#!/usr/bin/env python3
"""Programmatic self-check for the architecture-consolidation lane bundle.

Usage::

    python3 verify_lane.py --lane-dir /path/to/refactor-lane

``--lane-dir`` is the lane root: it holds ``technical-philosophy.md``,
``narrow-facts.md``, ``dossiers/`` and the ``lane-bundle/`` tree. Exit 0 when
every check passes, 1 otherwise. Nothing here is machine-specific, so the same
bundle can be verified from any checkout.
"""
import argparse
import re
import sys
import tomllib
from pathlib import Path

PROJECTS = ["p1-read-model-and-document-spine", "p2-decision-and-commit-boundary",
            "p3-strata-cli-and-pack-composition", "p4-headless-runtime-and-relay-boundary",
            "p5-peripheral-disposition-and-deletion"]

DOSSIERS = ["a-seam-failures", "b-core-knot-and-duplication",
            "c-weight-pull-and-boundaries", "d-mechanism-vs-org-bleed"]


def parse_tasks(path):
    """Return (ids, deps) where deps[id] = list of dependency ids."""
    text = Path(path).read_text()
    rows = {}
    order = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 3:
            continue
        first = cells[0]
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9\-]*)\b", first)
        if not m:
            continue
        tid = m.group(1)
        if tid.lower() in ("task", "task / outcome") or first.startswith("---"):
            continue
        # dependency cell = cells[2]
        dep_cell = cells[2]
        deps = [] if dep_cell.strip() in ("—", "-", "", "–") else [
            d.strip() for d in re.split(r"[,\s]+", dep_cell) if d.strip() and d.strip() not in ("—", "-")]
        rows[tid] = deps
        order.append(tid)
    return rows, order

# The three universal Portfolio-fit lenses every lane answers against live
# origin/main before the owner Go. A repo MAY add one "Custom:" lens derived
# from its own inventory; a simple repo MAY omit it. Nothing here is
# codebase-specific, so the same rule reads on any lane.
UNIVERSAL_LENSES = (
    ("Custody", "custody"),
    ("Same seam, two owners", "same seam"),
    ("Pays twice", "pays twice"),
)

# The counter a counted stop's ``Progress`` cell must carry in a historical
# six-column pack: an unspent ``[ ] rounds used: 0 of 1``, or a spent round
# linked to its own receipt (a ticked ``ACCEPT`` or ``HOLD``, or a ``HOLD``
# left open because it completes nothing). A pack on the event-backed contract
# commits no counter -- its round is reserved and spent on the plan's task event
# ref ``refs/otto/tasks/<plan>`` -- so a five-column row carries none.
_RECEIPT = (r"(?:\[x\] \[(?:ACCEPT|HOLD)|\[ \] \[HOLD)(?: 1/1)?\]\("
            r"https://github\.com/banodoco/otto/issues/[1-9]\d*#issuecomment-[1-9]\d*\)")
COUNTER = re.compile(r"\[ \] rounds used: 0 of 1|" + _RECEIPT + r" rounds used: 1 of 1")
_COUNTER_WORDING = re.compile(r"\brounds\s+used\b", re.I)
_CELL_BREAK = re.compile(r"(?<!\\)\|")

_PLACEHOLDER = {"", "-", "\u2014", "\u2013", "n/a", "tbd", "todo"}


def _is_blank(cell):
    return cell.strip().lower() in _PLACEHOLDER


def _named(value):
    """True when ``value`` is a non-empty stop or route name."""
    return isinstance(value, str) and bool(value.strip())


def _cells(line):
    """The cells of one Markdown table row; an escaped pipe stays in its cell."""
    return [cell.strip() for cell in _CELL_BREAK.split(line.strip().strip("|"))]


def _stop_rows(text, stop):
    """``(header cells, row cells)`` of every table row for ``stop``."""
    header = None
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            header = None
            continue
        cells = _cells(line)
        if header is None:
            header = cells
        elif cells[0].split(maxsplit=1)[:1] == [stop]:
            yield header, cells


def check_review_stops(patch: Path, projects_dir: Path, fail) -> None:
    """Checks 3+4: the manifest parses and declares only well-formed stops.

    The declared allowance is immutable: one non-empty, unique name per counted
    stop, positionally matched to its route. Each declared stop must appear as
    exactly one ``tasks.md`` row, as wide as its table. In a table with a ``Progress``
    column the stop must carry the exact counted form; without that column it
    carries no counter, so a half-written, missing or invented allowance is
    refused.
    """
    raw = patch.read_text()
    n_proj_headers = len(re.findall(r"^\s*\[projects\]\s*$", raw, re.M))
    if n_proj_headers != 1:
        fail("3", f"review-stops-patch.toml has {n_proj_headers} [projects] headers (want exactly 1)")
    try:
        data = tomllib.loads(raw)
    except Exception as e:
        fail("4", f"review-stops-patch.toml is not valid TOML: {e}")
        return
    for slug, spec in data.get("projects", {}).items():
        stops = spec.get("stops", [])
        routes = spec.get("routes", [])
        if len(stops) != len(routes):
            fail("3", f"{slug}: stops/routes length mismatch")
        if len(set(stops)) != len(stops) or not all(_named(s) for s in stops):
            fail("3", f"{slug}: duplicate or empty stop name")
        if not all(_named(r) for r in routes):
            fail("3", f"{slug}: empty route")
        tp = projects_dir / slug / "tasks.md"
        if stops and not tp.exists():
            fail("3", f"{slug}: no tasks.md")
            continue
        if not tp.exists():
            continue
        ttext = tp.read_text()
        for st in stops:
            found = list(_stop_rows(ttext, st))
            if len(found) != 1:
                fail("3", f"{slug}: stop {st} has more than one row" if found
                     else f"{slug}: declared stop {st} is not a tasks.md row")
                continue
            header, cells = found[0]
            if len(cells) != len(header):
                fail("3", f"{slug}: stop {st} row has {len(cells)} cells, its header {len(header)}")
            elif "Progress" in header:
                if not COUNTER.fullmatch(cells[header.index("Progress")]):
                    fail("3", f"{slug}: stop {st} has a malformed counter cell")
            elif any(map(_COUNTER_WORDING.search, cells)):
                fail("3", f"{slug}: stop {st} has a malformed counter cell")


def _table_rows(lines):
    """Return the first contiguous Markdown table as a list of cell lists."""
    block = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|"):
            block.append(stripped)
        elif block:
            break
    rows = []
    for raw in block:
        cells = [c.strip() for c in raw.strip("|").split("|")]
        if cells and all(set(c) <= set("-: ") for c in cells):
            continue  # separator row
        rows.append(cells)
    return rows


def check_portfolio_fit(path, fail):
    """Check 7: the Release Master carries the pre-Go Portfolio-fit gate."""
    lines = Path(path).read_text().splitlines()
    start = next((i for i, l in enumerate(lines)
                  if re.match(r"^##\s+Rulings and readiness\s*$", l, re.IGNORECASE)), None)
    if start is None:
        fail("7", f"{path.name}: no '## Rulings and readiness' section")
        return
    end = next((j for j in range(start + 1, len(lines))
                if re.match(r"^##\s", lines[j])), len(lines))
    body = lines[start + 1:end]

    head = pin = None
    for k, l in enumerate(body):
        m = re.match(r"^###\s+Portfolio fit\s+@\s*`?<?([0-9A-Fa-f]{7,40})>?`?\s*$",
                     l, re.IGNORECASE)
        if m:
            head, pin = k, m.group(1)
            break
    if pin is None:
        if any(re.match(r"^###\s+Portfolio fit\b", l, re.IGNORECASE) for l in body):
            fail("7", f"{path.name}: '### Portfolio fit' pin is not a hex SHA (>=7 chars)")
        else:
            fail("7", f"{path.name}: no '### Portfolio fit @ <sha>' heading under "
                     "'## Rulings and readiness'")
        return

    rows = _table_rows(body[head + 1:])
    if not rows:
        fail("7", f"{path.name}: 'Portfolio fit @ {pin}' has no table")
        return
    header = [c.lower() for c in rows[0]]
    idx = {n: (header.index(n) if n in header else None)
           for n in ("lens", "finding", "cards affected", "disposition")}
    missing = [n for n, i in idx.items() if i is None]
    if missing:
        fail("7", f"{path.name}: Portfolio fit table missing column(s): {missing}")
        return
    data = rows[1:]

    def cell(row, name):
        i = idx[name]
        return row[i] if i < len(row) else ""

    for label, needle in UNIVERSAL_LENSES:
        row = next((r for r in data if needle in cell(r, "lens").lower()), None)
        if row is None:
            fail("7", f"{path.name}: Portfolio fit missing required universal row '{label}'")
            continue
        for name in ("finding", "cards affected", "disposition"):
            if _is_blank(cell(row, name)):
                fail("7", f"{path.name}: Portfolio fit row '{label}' has empty '{name}' cell")

    # A repo-specific "Custom:" row is optional, but must be filled when present.
    for row in data:
        lens = cell(row, "lens")
        if lens.lower().startswith("custom:"):
            for name in ("finding", "cards affected", "disposition"):
                if _is_blank(cell(row, name)):
                    fail("7", f"{path.name}: Portfolio fit custom row '{lens}' has empty "
                             f"'{name}' cell")


def run(root: Path) -> int:
    lane = root / "lane-bundle"

    # The lane authors' "20 files" set = technical-philosophy.md + narrow-facts.md
    # + 4 dossiers + lane-bundle/** (release, brief, review-stops, 5*3 project files)
    files = [root / "technical-philosophy.md", root / "narrow-facts.md"]
    for d in DOSSIERS:
        files.append(root / "dossiers" / f"dossier-{d}.md")
    files.append(lane / "review-stops-patch.toml")
    files.append(lane / "releases" / "architecture-consolidation.md")
    files.append(lane / "releases" / "architecture-consolidation" / "briefs" / "architecture-consolidation.md")
    for p in PROJECTS:
        for f in ["plan.md", "inputs.md", "tasks.md"]:
            files.append(lane / "projects" / p / f)

    fails = []

    def fail(check, msg):
        fails.append(f"[{check}] {msg}")

    # ---------- check 1: reachability ----------
    for p in PROJECTS:
        tp = lane / "projects" / p / "tasks.md"
        rows, order = parse_tasks(tp)
        if "R" not in rows:
            fail("1", f"{p}/tasks.md has no R stop row")
            continue
        # ancestors of R
        seen = set()
        stack = ["R"]
        while stack:
            n = stack.pop()
            if n in seen:
                continue
            seen.add(n)
            for d in rows.get(n, []):
                if d not in seen:
                    stack.append(d)
        non_stop = [t for t in rows if not re.match(r"^(RS\d+|RT\d+|R)$", t)]
        unreachable = [t for t in non_stop if t not in seen]
        if unreachable:
            fail("1", f"{p}: unreachable tasks (not ancestors of R): {unreachable}")
        # missing deps — only flag a same-project unknown id; a cross-project wait
        # (e.g. P2-1 waits on P1-R) is a legitimate landing dependency.
        proj_no = p.split("-")[0][1:]
        prefix = f"P{proj_no}-"
        for t, ds in rows.items():
            for d in ds:
                if d not in rows and d.startswith(prefix):
                    fail("1", f"{p}: task {t} depends on unknown same-project id {d}")

    # ---------- check 2: RS4 precedes P4-6 ----------
    rows, order = parse_tasks(lane / "projects" / PROJECTS[3] / "tasks.md")
    seen = set()
    stack = ["P4-6"]
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        for d in rows.get(n, []):
            stack.append(d)
    if "RS4" not in seen:
        fail("2", "P4: RS4 does not strictly precede P4-6 (P4-6 does not depend on RS4)")
    if "RS4" in rows and "P4-6" in rows and "RS4" not in seen:
        fail("2", "P4: RS4 does not gate P4-6")

    # ---------- check 3+4: review-stops ----------
    check_review_stops(lane / "review-stops-patch.toml", lane / "projects", fail)

    # ---------- check 5: broken relative links ----------
    LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    for f in files:
        if not f.exists():
            fail("5", f"missing file {f}")
            continue
        base = f.parent
        for m in LINK.finditer(f.read_text()):
            target = m.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:", "#", "//")):
                continue
            tgt = target.split("#", 1)[0]
            if not tgt:
                continue
            resolved = (base / tgt).resolve()
            if not resolved.exists():
                fail("5", f"{f.relative_to(root)}: broken link -> {target}")

    # ---------- check 6: no stale counts in philosophy ----------
    phil = (root / "technical-philosophy.md").read_text()
    # strip links (which legitimately cite homes) - none expected; forbid comma-grouped ints and LOC/module counts
    for pat in [r"\b\d{1,3}(?:,\d{3})+\b", r"\b\d+\s+LOC\b", r"\b\d+\s+modules?\b", r"\b\d+\s+files?\b"]:
        for m in re.finditer(pat, phil):
            fail("6", f"technical-philosophy.md has a hardcoded count: '{m.group(0)}'")

    # ---------- check 7: portfolio fit ----------
    releases = sorted((lane / "releases").glob("*.md"))
    if not releases:
        fail("7", "no lane-bundle/releases/*.md release master found")
    for release in releases:
        check_portfolio_fit(release, fail)

    # ---------- report ----------
    print("=" * 60)
    if fails:
        print(f"FAILED: {len(fails)} finding(s)")
        for x in fails:
            print("  " + x)
        return 1
    print("ALL CHECKS PASS")
    print(f"  files checked for links: {len(files)}")
    print("  1 reachability: OK")
    print("  2 RS4 precedes P4-6: OK")
    print("  3 counted stops present + countered: OK")
    print("  4 TOML valid, single [projects]: OK")
    print("  5 no broken relative links: OK")
    print("  6 no stale counts in philosophy: OK")
    print("  7 portfolio fit gate: OK")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Self-check the architecture-consolidation lane bundle."
    )
    parser.add_argument(
        "--lane-dir",
        default=str(Path.cwd()),
        help="lane root holding technical-philosophy.md, narrow-facts.md, dossiers/ and lane-bundle/",
    )
    args = parser.parse_args(argv)
    return run(Path(args.lane_dir).expanduser().resolve())


if __name__ == "__main__":
    sys.exit(main())
