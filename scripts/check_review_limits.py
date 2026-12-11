"""Protect the agreed review stops of the dispatch and templates lanes.

Run at the repo root with --base <trusted commit> [--candidate <merge commit>].
Without --candidate, read the working tree. A policy amendment needs a separate
human-approved PR changing this base policy with the owner's recorded decision
before a records PR can use it. There is deliberately no PR-text override.
"""
import argparse
from collections import Counter
import re
from pathlib import Path
import subprocess
import sys


PROJECTS = ("declared-transitions", "task-dispatch-and-flow",
            "agent-hosts-and-boards", "declared-workspace-shapes",
            "organisation-templates", "software-development-template")
STOPS = ("RS1", "R")
DECLARATIONS = (
    "RS1 and R, one round each",
    "At most one read-only RS1 round after TD-1b and one integrated R round before TD-5a",
)
PROGRESS = re.compile(
    r"\[x\] \[(?:ACCEPT|HOLD)(?: 1/1)?\]\(https://github\.com/banodoco/otto/issues/"
    r"([1-9]\d*)#issuecomment-([1-9]\d*)\) rounds used: 1 of 1"
)
# Match explicit additional gates, not references to an approval in a fixture,
# a route change, a rework row (RS1.1, R1.1), or a focused test.
EXTRA = re.compile(
    r"\b(?:fresh|separate|independent|per[- ](?:task|card)|extra|additional|another|second)"
    r" (?:independent |cumulative |external |code )*(?:review(?:er)?s?|approval|sign[- ]off)\b"
    r"|\b(?:review(?:er)?|verdict)[: -]+(?:approve[ds]?|accept|hold|changes requested)\b"
    r"|\b(?:(?-i:APPROVED?)|review required|review round \d+|review stop|sign[- ]?off)\b",
    re.I,
)


def declaration(inputs):
    lines = [line.strip() for line in inputs.splitlines()
             if line.strip().startswith("**Review rounds:**")]
    if len(lines) != 1:
        raise ValueError("expected one Review rounds declaration in inputs.md")
    policy, separator, _ = lines[0].partition(").")
    terms, owner, _ = policy.removeprefix("**Review rounds:** ").partition(" (owner")
    if not separator or not owner or terms not in DECLARATIONS:
        raise ValueError("unrecognized inputs.md budget, expected one RS1 and one R")
    return policy


def review_rows(tasks):
    rows = {}
    if len(re.findall(r"\brounds\s+used\b", tasks, re.I)) != len(STOPS):
        raise ValueError("expected exactly two review counters")
    for line in tasks.splitlines():
        if "|" not in line:
            continue
        cells = tuple(cell.strip() for cell in line.strip().strip("|").split("|"))
        name = cells[0].split(maxsplit=1)[0] if cells[0] else ""
        if name not in STOPS:
            if (re.fullmatch(r"RS?\d*", name, re.I)
                    or re.search(r"\brounds\s+used\b", line, re.I)
                    or re.match(r"\S+\s+(?:final |integrated |code )?review\b",
                                cells[0].strip("* ").replace("**", ""), re.I)):
                raise ValueError("unexpected review row or counter")
            continue
        if name in rows or len(cells) != 6 or cells[1] != "S" or not line.startswith("|"):
            raise ValueError(f"{name}: duplicate or malformed review row")
        if not re.search(r"\b(?:at most 1|one) round\b", cells[0]):
            raise ValueError(f"{name}: expected one round in task description")
        rows[name] = cells
    if set(rows) != set(STOPS):
        raise ValueError("expected exactly RS1 and R in tasks.md")
    return rows


def parse(inputs: str, tasks: str) -> dict[str, tuple[int, int]]:
    """Read the two declared (used, limit) pairs, refusing ambiguous records."""
    declaration(inputs)
    budget = {}
    reports = {}
    for stage, cells in review_rows(tasks).items():
        if cells[-1] == "[ ] rounds used: 0 of 1":
            used = 0
        elif receipt := PROGRESS.fullmatch(cells[-1]):
            used = 1
            reports[stage] = receipt.groups()
        else:
            raise ValueError(f"{stage}: expected 0 of 1 or a linked ACCEPT/HOLD and 1 of 1")
        for state, count, limit in re.findall(
                rf"\b{stage} is (unused|consumed),? (\d+) of (\d+)", inputs):
            if (int(count), int(limit)) != (used, 1) or (state == "consumed") != bool(used):
                raise ValueError(f"{stage}: inputs.md disagrees with tasks.md")
        budget[stage] = (used, 1)
    if "R" in reports:
        if "RS1" not in reports:
            raise ValueError("final review cannot precede RS1")
        board, comment = reports["RS1"]
        if reports["R"][0] != board or reports["R"][1] == comment:
            raise ValueError("R requires its own receipt on the project board")
    return budget


def extra_gates(inputs, tasks):
    """Compare explicit gate phrases by card, preserving historical records."""
    phrases = Counter()
    for line in inputs.splitlines() + tasks.splitlines():
        text = " ".join(line.translate(str.maketrans("", "", "*_`[]")).split())
        row = re.match(r"\|\s*(\S+)", text)
        key = row[1] if row else "prose"
        if key in STOPS:
            # Progress is checked separately. Do not count the planned verdict.
            text = text.rstrip("|").rsplit("|", 1)[0]
        elif row and re.search(r"\bapproved?\b", text.rstrip("|").rsplit("|", 1)[-1], re.I):
            phrases[key, "approval in progress column"] += 1
        for match in EXTRA.finditer(text):
            phrases[key, match[0].lower()] += 1
    return phrases


def compare(before, after):
    previous = parse(*before)
    current = parse(*after)
    if declaration(before[0]) != declaration(after[0]):
        raise ValueError("changed review agreement in inputs.md")
    old, new = review_rows(before[1]), review_rows(after[1])
    for stage in STOPS:
        if old[stage][0] != new[stage][0]:
            raise ValueError(f"{stage}: changed review definition")
        if previous[stage][0] and old[stage][-1] != new[stage][-1]:
            raise ValueError(f"{stage}: cannot reset or replace a consumed verdict")
    if extra_gates(*after) - extra_gates(*before):
        raise ValueError("new review or approval outside a declared verdict")
    return current


def read_record(ref, path):
    if ref is None:
        return path.read_text(encoding="utf-8")
    return subprocess.check_output(
        ["git", "show", f"{ref}:{path.as_posix()}"], encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="trusted full base commit SHA")
    parser.add_argument("--candidate", help="full proposed merge commit SHA")
    args = parser.parse_args(argv)
    for ref in (args.base, args.candidate):
        if ref is not None and not re.fullmatch("[0-9a-f]{40}", ref):
            parser.error("use an exact 40-character commit SHA")
    failed = False
    for slug in PROJECTS:
        root = Path("dev/projects") / slug
        try:
            records = [tuple(read_record(ref, root / name) for name in ("inputs.md", "tasks.md"))
                       for ref in (args.base, args.candidate)]
            budget = compare(*records)
            print(slug, " ".join(f"{k} {used}/{limit}" for k, (used, limit) in budget.items()))
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            print(f"{slug}: {exc}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
