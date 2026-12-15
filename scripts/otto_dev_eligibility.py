"""Static requirements for fresh development authors in this release.

The coordinator must already be verified clean and current. This checks recorded
dependencies, not the underlying proofs, board authority or active custody.
"""
from collections.abc import Mapping
from pathlib import Path
import json
import re
import subprocess

from otto.dispatch_project import project_cards
from otto.dispatch_types import Card
from otto.records import _live_lines
from scripts.lane_checkpoint import LANES


# dispatch-mechanism.md rulings and boards-and-hosts.md owner-only Marketing.
_OWNER = {
    "declared-transitions": {"DT-5", "DT-7", "DT-M3", "DT-8"},
    "task-dispatch-and-flow": {"TD-5b"},
    "agent-hosts-and-boards": {"HB-9"},
    "declared-workspace-shapes": {"DS-9", "DS-10", "DS-11"},
    "software-development-template": {"SW-9", "SW-11"},
}
_INCUMBENTS = {("task-dispatch-and-flow", "R.4"), ("declared-workspace-shapes", "R1.3")}
_TM = "organisation-templates"
_SW = "software-development-template"
_SHAPES = "declared-workspace-shapes"
_CONTRACTS = {_TM: "TM-1", _SW: "SW-1"}
_PREPARATION = {
    (_SW, "SW-7"): ("S", "SW-7 permits isolated preparation before D1.", _TM),
    (_TM, "TM-2"): ("X", "TM-2 permits isolated preparation before D1 after Shapes R closes.", _SHAPES),
}
_FINDINGS = {"R": r"R[0-9]*\.[0-9]+", "RS1": r"RS1\.[0-9]+"}

# Recorded owner approvals (Lead ruling #132/7738230969): host.json carries
# `owner_approvals = {"<project>:<row>": "<#174 comment URL>"}`. The cloud
# Lead posts as AstridPseudon, local sessions as peteromallet; both are the
# recorded approval identities, any other author fails closed.
_OWNER_APPROVERS = {"peteromallet", "AstridPseudon"}
_OWNER_URL = re.compile(r"https://github\.com/banodoco/otto/issues/174#issuecomment-(\d+)")


def _fetch_github_comment(comment_id):
    try:
        out = subprocess.run(
            ["gh", "api", f"repos/banodoco/otto/issues/comments/{comment_id}"],
            capture_output=True, text=True, timeout=20, check=True).stdout
        comment = json.loads(out)
        return comment["user"]["login"], comment["body"]
    except Exception:
        return "", ""


def _owner_approved(project, row, approvals, fetch):
    """True only for a recorded #174 comment by an approval identity naming the row."""
    if not isinstance(approvals, Mapping):
        return False
    url = approvals.get(f"{project}:{row}")
    match = _OWNER_URL.fullmatch(url) if isinstance(url, str) else None
    if not match:
        return False
    author, body = (fetch or _fetch_github_comment)(match.group(1))
    return author in _OWNER_APPROVERS and row in body


def preparation_packs(project, row):
    """The author base must contain the same task packs as current main."""
    rule = _PREPARATION.get((project, row))
    return (project, rule[2]) if rule else ()


def check_preparation_paths(project, row, paths):
    """Narrow exact ordinary packet paths. No bootstrap, starter or caller changes."""
    if (project, row) == (_SW, "SW-7"):
        allowed = {"templates/delivery/lane.md", "templates/delivery/release.md",
                   "tests/test_sw7_guidance.py"}
        if any(path not in allowed and not (path.startswith("guidance/") and path.endswith(".md"))
               for path in paths):
            raise ValueError("outside SW-7 preparation scope")
    if (project, row) == (_TM, "TM-2"):
        # Lead ruling #133/7671482084 adds the starter wheel test (not the starter) to TM-2.
        allowed = {"otto/templates.py", "otto/cli.py", "otto/config.py", "tests/test_tm2_catalogue.py",
                   "tests/test_starter_wheel.py"}
        if not set(paths) <= allowed:
            raise ValueError("outside TM-2 preparation scope")


def _branch_text(coord, project):
    """Templates cards integrate on their project branch before main (Lead ruling
    #133/7679140637), so their task table is read at the verified remote project
    tip. Other projects, and a coordinator without that ref, read main."""
    if project not in _CONTRACTS:
        return None
    ref = f"refs/remotes/origin/project/{project}"
    run = lambda *a: subprocess.run(["git", "--no-optional-locks", *a], cwd=coord,
                                    capture_output=True, text=True, timeout=20)
    if run("rev-parse", "--verify", "--quiet", ref + "^{commit}").returncode:
        return None
    shown = run("show", f"{ref}:dev/projects/{project}/tasks.md")
    if shown.returncode:
        raise ValueError("missing development task pack on project branch")
    return shown.stdout


def _cards(coord, project, *, opt_in=None):
    path = coord / "dev" / "projects" / project / "tasks.md"
    text = _branch_text(coord, project)
    try:
        if text is None:
            if path.resolve(strict=True) != coord.resolve() / path.relative_to(coord):
                raise ValueError("unexpected task pack location")
            text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError("missing development task pack") from exc

    if opt_in:
        live = re.sub(r"<!--.*?(?:-->|$)", "", "\n".join(_live_lines(text)), flags=re.S)
        if live.splitlines().count(opt_in) != 1:
            raise ValueError("missing or ambiguous pre-D1 preparation decision")

    def describe(task, row, order):
        return Card(task, f"tasks.md:{row.line}", "", "", None, None,
                    fields={"route": row.route, "progress": row.progress})

    # Otto validates unique IDs, checked-row evidence links and local edges.
    # Prose and cross-project dependencies require a separate ruling.
    return {c.task.split("/")[1]: c for c in
            project_cards("project:" + project, text, bind=describe)}


def _require_closed(cards, dep, row):
    if dep not in cards or not cards[dep].progress_closed:
        raise ValueError(f"unmet dependency {dep}")
    if dep not in _FINDINGS:
        return
    # A checked HOLD consumes a round. Repairs can proceed independently,
    # but adoption must wait for the corresponding findings to close.
    progress = cards[dep].fields["progress"]
    verdict = re.match(r"^\[x\] \[(ACCEPT|HOLD)(?: 1/1)?\]\(", progress)
    if not verdict:
        raise ValueError(f"unresolved verdict for {dep}")
    pattern = _FINDINGS[dep]
    if re.fullmatch(pattern, row):
        return
    findings = [k for k in cards if re.fullmatch(pattern, k)]
    if verdict[1] == "HOLD" and not findings:
        raise ValueError(f"unresolved {dep} HOLD")
    for finding in findings:
        if not cards[finding].progress_closed:
            raise ValueError(f"unresolved {dep} finding {finding}")


def eligible(coord: Path, role: str, project: str, row: str, route: str, *,
             trial_approved: bool = False,
             owner_approvals: Mapping[str, str] | None = None,
             comment_fetch=None) -> None:
    """Reject non-author work and unresolved prerequisites. Never reserve a task.

    The caller may set trial_approved only after verifying the pinned owner
    receipt for isolated DT-5 preparation. Astrid's lead retains all merges.
    """
    if role not in LANES or project not in LANES[role][1]:
        raise ValueError("project outside assigned lane")
    if row in _FINDINGS:
        raise ValueError("review stops require the separate review budget procedure")
    if (project, row) in _INCUMBENTS:
        raise ValueError("reconcile the original assignment, no fresh author")
    if trial_approved is not False and (
            trial_approved is not True or (project, row) != ("declared-transitions", "DT-5")):
        raise ValueError("owner trial approval applies only to isolated DT-5 preparation")
    if row in _OWNER.get(project, ()) and not trial_approved:
        if not _owner_approved(project, row, owner_approvals, comment_fetch):
            raise ValueError("requires separate owner authority")
    rule = _PREPARATION.get((project, row))
    cards = _cards(coord, project, opt_in=rule[1] if rule else None)
    card = cards.get(row)
    if not card or card.progress_closed:
        raise ValueError("expected an open task")
    if route not in ("N", "S", "X") or card.fields["route"].partition(":")[0] != route:
        raise ValueError("route differs from task")
    if rule:
        expected_route, _, other = rule
        if route != expected_route:
            raise ValueError("unexpected preparation route")
        packs = {project: cards, other: _cards(coord, other)}
        for dep in ("TM-1", "RS1", "RS1.1", "RS1.2"):
            _require_closed(packs[_TM], dep, row)
        if project == _SW:
            for dep in ("SW-1", "RS1"):
                _require_closed(cards, dep, row)
        else:
            for dep in ("DS-8", "R", "R1.1", "R1.2", "R1.3", "R1.4"):
                _require_closed(packs[_SHAPES], dep, row)
    # Lead rulings #133/7679140637 and #134/7679292187 (13 Dec): Templates cards
    # integrate on their project branch before D1; publication still waits.

    for ref in card.dependencies:
        dep = ref.split("/")[1]
        _require_closed(cards, dep, row)
