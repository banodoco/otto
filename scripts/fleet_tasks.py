"""Read the fleet lane's plan. Nothing in a project pack confers authority.

Completion comes from each plan's trusted task event ref over the committed rows.
"""
from collections import Counter
from graphlib import TopologicalSorter
from pathlib import Path
import re
import sys

if not __package__:
    # A direct script invocation must use its own Otto, never code from --repo.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from otto.markdown import section
from otto.task_events import is_complete
from otto.templates import read_task_rows, _task_contract_errors

if __package__:
    from .check_review_limits import NO_REVIEWS, recorded_reviews
else:
    from check_review_limits import NO_REVIEWS, recorded_reviews


LANE = "fleet-operations"
ROLE = "fleet-operations-manager"
BRIEF = Path("dev/releases/managed-workers/briefs") / f"{LANE}.md"
HEADER = ("Task / outcome", "Route", "Depends on", "Scope", "Focused proof")
# A historical pack still commits the status column after the planning cells.
HEADERS = (HEADER, HEADER + ("Progress",))


def _read(repo, path):
    source = (repo / path).resolve(strict=True)
    if not source.is_relative_to(repo):
        raise ValueError(f"source outside the requested repository: {path}")
    return source.read_text(encoding="utf-8")


def _projects(brief):
    if re.findall(r"^\*\*Lane:\*\* (.+)$", brief, re.M) != [LANE]:
        raise ValueError("wrong or ambiguous fleet lane")
    lines = section(brief, "Relationships").splitlines()
    if lines[:2] != ["| Relation | Target | Role |", "| --- | --- | --- |"]:
        raise ValueError("missing fleet relationships table")
    projects = []
    for line in lines[2:]:
        match = re.fullmatch(r"\| includes-project \| project:([a-z0-9]+(?:-[a-z0-9]+)*) \| included \|", line)
        if not match or match[1] in projects:
            raise ValueError(f"invalid or duplicate fleet relationship: {line}")
        projects.append(match[1])
    if len(projects) != 7:
        raise ValueError("expected seven fleet projects")
    return projects


def _kind(project, task):
    # Reviewers collect evidence on N. It is never a worker grant.
    if task in ("R", "RS1"):
        return "review"
    if project == "fleet-qualification" and task in ("FQ-0", "FQ-5"):
        return "lead" if task == "FQ-0" else "trial"
    if not re.fullmatch(r"[A-Z]+-\d+[a-z]?(?:\.\d+)?", task):
        raise ValueError(f"{project}: unrecognized row {task}")
    return "worker"


def inventory(repo: Path) -> list[dict]:
    """Return qualified rows in source order. Dependencies here are project-local."""
    repo = repo.resolve(strict=True)
    cards = []
    for project in _projects(_read(repo, BRIEF)):
        path = Path("dev/projects") / project / "tasks.md"
        text = _read(repo, path)
        rows = sorted((row for header in HEADERS for row in read_task_rows(text, header)),
                      key=lambda row: row.line)
        ids = Counter(row.task_id for row in rows)
        errors = _task_contract_errors(rows, str(path), ids)
        if errors:
            raise ValueError(str(errors[0]))
        declared = re.findall(r"^\*\*Task ids:\*\* (.+)\.$", text, re.M)
        if not rows or declared != [", ".join(row.task_id for row in rows)]:
            raise ValueError(f"{path}: task rows disagree with declared IDs")
        if "R" not in ids or ("RS1" in ids) != (project == "managed-worker-startup"):
            raise ValueError(f"{path}: unexpected review stops")
        if project == "fleet-qualification" and not {"FQ-0", "FQ-5"} <= ids.keys():
            raise ValueError(f"{path}: missing lead preflight or trial")
        # Only the requested repository's own ref, never an enclosing checkout's: a
        # checkout holds .git, a bare repository holds HEAD.
        own = (repo / ".git").exists() or (repo / "HEAD").is_file()
        reviews = recorded_reviews(project, repo) if own else NO_REVIEWS
        graph = TopologicalSorter()
        for row in rows:
            if row.route not in ("N", "X", "S") or not (row.outcome and row.scope and row.proof):
                raise ValueError(f"{path}:{row.line}: invalid route or missing task details")
            deps = [] if row.depends_on == "—" else [dep.strip() for dep in row.depends_on.split(",")]
            if not set(deps) <= ids.keys():
                raise ValueError(f"{path}:{row.line}: expected local dependencies")
            graph.add(row.task_id, *deps)
            kind = _kind(project, row.task_id)
            status = reviews.status(row.task_id, row.progress, stop=kind == "review")
            # Dependency satisfaction follows current completion: a verified
            # acceptance, or a review the pack ticked after remediating its
            # findings (the historical ``managed-worker-startup`` ``RS1``). An
            # open HOLD or a reopened card releases no ordinary successor.
            done = is_complete(status)
            # The round's budget is separate and comes from the immutable record:
            # once consumed, no second review opens over it.
            review_consumed = kind == "review" and (
                done or reviews.spent(row.task_id, row.progress))
            cards.append(dict(project=project, task=row.task_id, route=row.route,
                              kind=kind, depends_on=deps, done=done,
                              review_consumed=review_consumed, scope=row.scope,
                              proof=row.proof, title=row.outcome))
        graph.prepare()  # Reject cycles even if the requested card is independent.
    return cards
