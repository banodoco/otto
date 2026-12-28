"""Protect the agreed review stops of every project pack.

Run at the repo root with --base <trusted commit> [--candidate <merge commit>].
Without --candidate, read the working tree. A pack's tasks.md is the planning
snapshot: five columns, or six where it still commits a Progress cell. Consumed
rounds come from the plan's trusted refs/otto/tasks/<plan> ref in this checkout,
with a committed cell as the historical record; a candidate cannot reset either.
The declared stops live in
scripts/review-stops.toml, a base policy read at the trusted commit, and
discovery walks dev/projects at both the trusted base and the candidate, so a
pack cannot leave coverage by moving or by being added. A policy amendment
needs a separate human-approved PR changing that manifest with the owner's
recorded decision before a records PR can use it. There is deliberately no
PR-text override.
"""
import argparse
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
import re
import subprocess
import sys
import tomllib

if not __package__:
    # A direct or isolated run uses the Otto beside this file; CI takes both
    # from the trusted base.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from otto.core.task_text import _cells, _tables
from otto.task_events import (TaskEventStore, card_status, is_complete, is_consumed_hold,
                              project_task_states)


MANIFEST = Path("scripts/review-stops.toml")
PROJECTS_ROOT = Path("dev/projects")
# The counted packs this ledger owns (the six legacy counted projects). The
# manifest below is the single home for the guard's discovery across every
# pack; this tuple is the ledger's own allow-list, so review_budget.py can
# refuse a Fleet pack with no discovery read.
PROJECTS = ("declared-transitions", "task-dispatch-and-flow",
            "agent-hosts-and-boards", "declared-workspace-shapes",
            "organisation-templates", "software-development-template")
STOPS = ("RS1", "R")
LEGACY_SPEC = {"stops": STOPS, "routes": ("S", "S"), "counters": True}
DECLARATIONS = (
    "RS1 and R, one round each",
    "At most one read-only RS1 round after TD-1b and one integrated R round before TD-5a",
)
STOP_ROW = re.compile(r"RS?\d*", re.I)
COUNTER = re.compile(r"\brounds\s+used\b", re.I)
# A committed verdict: a ticked ACCEPT or HOLD, or a HOLD left open because it
# completes nothing. The counted form adds its counter; the other is the
# canonical review entry alone, with no second wording to drift.
_RECEIPT = (
    r"(?:\[x\] \[(?:ACCEPT|HOLD)|\[ \] \[HOLD)(?: 1/1)?\]\(https://github\.com/banodoco/otto/issues/"
    r"([1-9]\d*)#issuecomment-([1-9]\d*)\)"
)
PROGRESS = re.compile(_RECEIPT + r" rounds used: 1 of 1")
ENTRY = re.compile(_RECEIPT)
# A review badge: the round it names is spent, whatever its box says.
_REVIEWED = re.compile(r"\[(?: |x)\]\s+\[(?:ACCEPT|HOLD)\b")
_RESERVED = re.compile(r"\breserved 1/1\b")
# Match explicit additional gates, not references to an approval in a fixture,
# a route change, a rework row (RS1.1, R1.1), or a focused test.
EXTRA = re.compile(
    r"\b(?:fresh|separate|independent|per[- ](?:task|card)|extra|additional|another|second)"
    r" (?:independent |cumulative |external |code )*(?:review(?:er)?s?|approval|sign[- ]off)\b"
    r"|\b(?:review(?:er)?|verdict)[: -]+(?:approve[ds]?|accept|hold|changes requested)\b"
    r"|\b(?:(?-i:APPROVED?)|review required|review round \d+|review stop|sign[- ]?off)\b",
    re.I,
)


@dataclass(frozen=True)
class Reviews:
    """What one plan's task event ref records beside its planning snapshot."""

    plan: str = ""
    states: Mapping = field(default_factory=dict)
    #: Card -> status of the first review round an event consumed.
    rounds: Mapping = field(default_factory=dict)
    #: Cards an event records a reserved round on.
    reserved: frozenset = frozenset()

    def status(self, task, committed, *, stop=False):
        """A card's current status over its committed cell (``None``: five columns).

        A review stop's consumed round is final: no later release, untick or
        committed cell reopens it, and a HOLD from either record stands.
        """
        if stop:
            recorded = self.rounds.get(task)
            if recorded and not (committed and is_consumed_hold(committed)):
                return recorded
            if committed and _REVIEWED.match(committed):
                return committed
        return card_status(committed, self.states.get(task), self.plan)


NO_REVIEWS = Reviews()


def _consumed_round(event):
    """The status of the review round ``event`` consumes, or ``None``."""
    meta = event.meta or {}
    status = meta.get("status")
    status = status if isinstance(status, str) else ""
    verdict = meta.get("verdict")
    if is_consumed_hold(status):
        return status
    if verdict in ("HOLD", "REJECT"):
        return "[ ] [HOLD 1/1]"
    if project_task_states((event,))[event.task_id].done:
        return status
    if verdict or is_complete(status) or _REVIEWED.match(status):
        return "[ ] [ACCEPT 1/1]"  # spent, but only a tick's receipt clears it
    return None


def recorded_reviews(plan, repo="."):
    """Read ``plan``'s event ref in the trusted checkout ``repo``; absent is empty."""
    events = TaskEventStore(repo, plan).read()
    rounds, reserved = {}, set()
    for event in events:
        if status := _consumed_round(event):
            rounds.setdefault(event.task_id, status)
        if _RESERVED.search(str((event.meta or {}).get("status", ""))):
            reserved.add(event.task_id)
    return Reviews(plan, project_task_states(events), rounds, frozenset(reserved))


def read_record(ref, path):
    if ref is None:
        return path.read_text(encoding="utf-8")
    return subprocess.check_output(["git", "show", f"{ref}:{path.as_posix()}"],
                                   encoding="utf-8")


def present(ref, path):
    if ref is None:
        return path.is_file()
    return subprocess.run(["git", "cat-file", "-e", f"{ref}:{path.as_posix()}"],
                          capture_output=True).returncode == 0


def load_manifest(text):
    """Read the declared stops, refusing an ambiguous or half-written entry."""
    data = tomllib.loads(text)
    projects = {}
    for slug, spec in data.get("projects", {}).items():
        stops = tuple(spec.get("stops", ()))
        routes = tuple(spec.get("routes", ()))
        counters = bool(spec.get("counters", False))
        if len(stops) != len(routes):
            raise ValueError(f"{slug}: stops and routes differ in length")
        if len(set(stops)) != len(stops) or not all(stops):
            raise ValueError(f"{slug}: duplicate or empty stop")
        if not all(routes):
            raise ValueError(f"{slug}: empty route")
        if counters and not stops:
            raise ValueError(f"{slug}: a counted pack declares at least one stop")
        projects[slug] = {"stops": stops, "routes": routes, "counters": counters}
    return projects


def discovered(*refs):
    """Every project pack at any of the given refs (None reads the working tree)."""
    slugs = set()
    for ref in refs:
        if ref is None:
            listing = [path.relative_to(PROJECTS_ROOT).as_posix()
                       for path in PROJECTS_ROOT.glob("**/plan.md")]
        else:
            listing = subprocess.check_output(
                ["git", "ls-tree", "-r", "--name-only", f"{ref}:{PROJECTS_ROOT.as_posix()}"],
                encoding="utf-8").splitlines()
        slugs |= {name[:-len("/plan.md")] for name in listing if name.endswith("/plan.md")}
    return slugs


def spec_for(manifest, slug):
    spec = manifest.get(slug)
    if spec is None:
        raise ValueError(f"undeclared project: declare it in {MANIFEST.as_posix()}")
    return spec


def declaration(inputs, spec=LEGACY_SPEC):
    lines = [line.strip() for line in inputs.splitlines()
             if line.strip().startswith("**Review rounds:**")]
    if len(lines) != 1:
        raise ValueError("expected one Review rounds declaration in inputs.md")
    policy, separator, _ = lines[0].partition(").")
    if spec["counters"]:
        terms, owner, _ = policy.removeprefix("**Review rounds:** ").partition(" (owner")
        if not separator or not owner or terms not in DECLARATIONS:
            raise ValueError("unrecognized inputs.md budget, expected one RS1 and one R")
    return policy


def committed_cell(cells):
    """A row's committed Progress cell; a five-column row has none."""
    return cells[5] if len(cells) == 6 else None


def review_rows(tasks, spec=LEGACY_SPEC):
    stops, routes = spec["stops"], spec["routes"]
    # A row is as wide as its table: five columns, or six with a Progress cell.
    widths = {line: len(header) for header, _, table in _tables(tasks) for line, _ in table}
    rows = {}
    for number, line in enumerate(tasks.splitlines(), 1):
        if "|" not in line:
            continue
        cells = tuple(cell.strip() for cell in line.strip().strip("|").split("|"))
        name = cells[0].split(maxsplit=1)[0] if cells[0] else ""
        if name not in stops:
            if (STOP_ROW.fullmatch(name)
                    or COUNTER.search(line)
                    or re.match(r"\S+\s+(?:final |integrated |code )?review\b",
                                cells[0].strip("* ").replace("**", ""), re.I)):
                raise ValueError("unexpected review row or counter")
            continue
        if (name in rows or len(cells) not in (5, 6)
                or len(cells) != widths.get(number, len(cells)) or not line.startswith("|")):
            raise ValueError(f"{name}: duplicate or malformed review row")
        if cells[1] != routes[stops.index(name)]:
            raise ValueError(f"{name}: expected route {routes[stops.index(name)]}")
        if spec["counters"] and not re.search(r"\b(?:at most 1|one) round\b", cells[0]):
            raise ValueError(f"{name}: expected one round in task description")
        rows[name] = cells
    if set(rows) != set(stops):
        raise ValueError("missing declared stop: "
                         + ", ".join(sorted(set(stops) - set(rows))))
    counters = sum(len(cells) == 6 for cells in rows.values()) if spec["counters"] else 0
    if len(COUNTER.findall(tasks)) != counters:
        raise ValueError(f"expected exactly {counters} review counters")
    return rows


def progress(cell, name, spec):
    """Read one stop's (used, receipt) pair from its Progress cell."""
    if spec["counters"]:
        if cell == "[ ] rounds used: 0 of 1":
            return 0, None
        receipt = PROGRESS.fullmatch(cell)
        if receipt is None:
            raise ValueError(f"{name}: expected 0 of 1 or a linked ACCEPT/HOLD and 1 of 1")
        return 1, receipt.groups()
    if cell == "[ ]":
        return 0, None
    if COUNTER.search(cell):
        raise ValueError(f"{name}: this pack declares no counted rounds")
    receipt = ENTRY.fullmatch(cell)
    if receipt is None:
        raise ValueError(f"{name}: a consumed stop needs its own canonical review entry")
    return 1, receipt.groups()


def parse(inputs, tasks, spec=LEGACY_SPEC, reviews=NO_REVIEWS):
    """Read each declared stop's (used, limit) pair, refusing ambiguous records.

    A stop starts unused from its declared policy. ``reviews`` adds the rounds
    the event ref records; committed cells keep the historical receipt rules.
    """
    declaration(inputs, spec)
    budget = {}
    reports = {}
    for stage, cells in review_rows(tasks, spec).items():
        cell = committed_cell(cells)
        used, receipt = (0, None) if cell is None else progress(cell, stage, spec)
        if receipt is not None:
            reports[stage] = receipt
        if spec["counters"] and cell is not None:
            for state, count, limit in re.findall(
                    rf"\b{stage} is (unused|consumed),? (\d+) of (\d+)", inputs):
                if (int(count), int(limit)) != (used, 1) or (state == "consumed") != bool(used):
                    raise ValueError(f"{stage}: inputs.md disagrees with tasks.md")
        budget[stage] = (1 if stage in reviews.rounds else used, 1)
    stops = spec["stops"]
    for index, stage in enumerate(stops):
        if stage not in reports:
            continue
        for earlier in stops[:index]:
            if not budget[earlier][0]:
                raise ValueError(f"{stage} cannot precede {earlier}")
            if earlier not in reports:
                continue
            if reports[earlier][0] != reports[stage][0]:
                raise ValueError(f"{stage} requires its own receipt on the pack's board")
            if reports[earlier][1] == reports[stage][1]:
                raise ValueError(f"{stage} requires its own receipt, not another stop's")
    return budget


def extra_gates(inputs, tasks, spec=LEGACY_SPEC):
    """Compare explicit gate phrases by card, preserving historical records."""
    phrases = Counter()
    for line in inputs.splitlines() + tasks.splitlines():
        text = " ".join(line.translate(str.maketrans("", "", "*_`[]")).split())
        row = re.match(r"\|\s*(\S+)", text)
        key = row[1] if row else "prose"
        # A five-column row ends in its proof, not in a Progress cell.
        planned = row is not None and len(_cells(line)) == 5
        if key in spec["stops"]:
            # Progress is checked separately. Do not count the planned verdict.
            if not planned:
                text = text.rstrip("|").rsplit("|", 1)[0]
        elif row and not planned and re.search(
                r"\bapproved?\b", text.rstrip("|").rsplit("|", 1)[-1], re.I):
            phrases[key, "approval in progress column"] += 1
        for match in EXTRA.finditer(text):
            phrases[key, match[0].lower()] += 1
    return phrases


def compare(before, after, spec=LEGACY_SPEC, reviews=NO_REVIEWS):
    parse(*before, spec, reviews)
    current = parse(*after, spec, reviews)
    if declaration(before[0], spec) != declaration(after[0], spec):
        raise ValueError("changed review agreement in inputs.md")
    old, new = review_rows(before[1], spec), review_rows(after[1], spec)
    for stage in spec["stops"]:
        if old[stage][0] != new[stage][0]:
            raise ValueError(f"{stage}: changed review definition")
        was, now = committed_cell(old[stage]), committed_cell(new[stage])
        if now == was:
            continue
        if was is not None and progress(was, stage, spec)[0]:
            raise ValueError(f"{stage}: cannot reset or replace a consumed verdict")
        if now is None or not progress(now, stage, spec)[0]:
            continue
        if was is None:
            raise ValueError(f"{stage}: a five-column stop records its verdict "
                             "on the task event ref, not in tasks.md")
        if (is_consumed_hold(reviews.rounds.get(stage, ""))
                and not is_consumed_hold(now)):
            raise ValueError(f"{stage}: cannot overrule the recorded HOLD")
    if extra_gates(*after, spec) - extra_gates(*before, spec):
        raise ValueError("new review or approval outside a declared verdict")
    return current


def manifest_at(base, candidate):
    """The base policy wins; a candidate supplies it only at first installation."""
    return load_manifest(read_record(base if present(base, MANIFEST) else candidate, MANIFEST))


def record_at(base, candidate, path):
    """A record read at the base; a candidate supplies it only at first installation.

    A declared pack whose records first appear in the pull request under test --
    the normal shape when a records PR installs its pack -- has no copy at the
    base, so the trusted-base read would raise. Mirror ``manifest_at``: read the
    base whenever the record exists there (the tamper and round guards are
    unchanged), and fall back to the candidate only while the pack is not yet
    installed at the base.
    """
    return read_record(base if present(base, path) else candidate, path)


def pack_at(ref, fallback, root):
    """The (inputs, tasks) pair read at ``ref``, ``fallback`` at first install.

    ``before`` reads the trusted base and ``after`` the candidate; passing the
    same ``fallback`` as the candidate for ``before`` is what makes a first
    installation readable and what keeps an already-installed pack's comparison
    honest -- the base is the trusted record, and the candidate must differ from
    it for ``compare`` to see a change.
    """
    return tuple(record_at(ref, fallback, root / name)
                 for name in ("inputs.md", "tasks.md"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="trusted full base commit SHA")
    parser.add_argument("--candidate", help="full proposed merge commit SHA")
    args = parser.parse_args(argv)
    for ref in (args.base, args.candidate):
        if ref is not None and not re.fullmatch("[0-9a-f]{40}", ref):
            parser.error("use an exact 40-character commit SHA")
    try:
        manifest = manifest_at(args.base, args.candidate)
        slugs = discovered(args.base, args.candidate)
    except (ValueError, OSError, subprocess.CalledProcessError, tomllib.TOMLDecodeError) as exc:
        print(f"review stops: {exc}", file=sys.stderr)
        return 1
    failed = False
    for slug in sorted(slugs):
        root = PROJECTS_ROOT / slug
        try:
            spec = spec_for(manifest, slug)
            if not spec["stops"]:
                print(slug, "exempt")
                continue
            before = pack_at(args.base, args.candidate, root)
            after = pack_at(args.candidate, args.candidate, root)
            budget = compare(before, after, spec, recorded_reviews(slug))
            print(slug, " ".join(f"{k} {used}/{limit}" for k, (used, limit) in budget.items()))
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            print(f"{slug}: {exc}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
