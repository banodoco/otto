"""Output evidence, independent of dispatch. One change may advance several steps.

Repository reads use GitHub REST rows, not PR titles, commit counts or update
clocks (commenting on a PR is not progress). A registered surface reader returns
``StateRead({'changes': [{'id', 'status', 'at', optional 'scope'}, ...]})``.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import quote

from .core.documents import matches
from .repos import Repository

STEPS = ('in-progress', 'in-review', 'accepted', 'live')


def instant(value) -> datetime:
    stamp = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(stamp, datetime) or stamp.tzinfo is None:
        raise ValueError(f'expected a timestamp with timezone, got {value!r}')
    return stamp.astimezone(timezone.utc)


@dataclass(frozen=True)
class Change:
    id: str
    step: str
    at: datetime
    scope: str | None = None
    role: str = 'deliverable'
    branch: str = ''
    base: str = ''
    closed_at: datetime | None = None
    promoted: bool = False

    def __post_init__(self):
        if self.step not in STEPS or self.role not in ('deliverable', 'control'):
            raise ValueError(f'invalid change classification for {self.id}')


@dataclass(frozen=True)
class Surface:
    kind: str
    steps: Mapping[str, str]
    reader: str | None = None

    def change(self, row) -> Change:
        status = row['status']
        step = self.steps[status] if self.steps else status
        return Change(f"{self.kind}:{row['id']}", step, instant(row['at']), row.get('scope'))


def classify(repository: Repository, paths=()) -> str:
    """Mixed changes ship product. Unknown paths cannot prove either role."""
    if repository.role == 'control' or not repository.control:
        return repository.role
    if not paths:
        raise ValueError(f'{repository.ref}: changed paths unavailable')
    return 'control' if all(any(matches(PurePosixPath(path), pattern)
                                for pattern in repository.control) for path in paths) else 'deliverable'


PAGE_SIZE = 100
PAGE_CAP = 20


def branch_in_scope(branch: str, slug: str) -> bool:
    branch = branch.removeprefix('refs/heads/')
    return bool(slug) and any(branch == prefix or branch.startswith(prefix + '/')
                              for prefix in (slug, f'lane/{slug}', f'project/{slug}'))


def policy_claims(policy, base: str, branch: str, trunk: str = 'main') -> bool:
    """Whether a project's non-trunk branch policy claims a PR by base or head."""
    return policy.base != trunk and (policy.matches(base) or policy.matches(branch))


def repository_changes(repository, read, *, since, end, graph, proofs, policies=None):
    """Read both comparison windows and standing reviews in one pass per repo.

    Return positive evidence even if some pages or file lists are unavailable.
    Never infer a push from the tip's author date: use commit time, explicitly.
    """
    repo = repository.ref
    errors, changes = [], []
    trunk = policies.trunk if policies else 'main'
    assigned = {}
    for scope in (*graph.project_tasks, *graph.lane_projects):
        slug = scope.partition(':')[2]
        if scope.startswith('project:') and policies and (slug in policies.projects or policies.default):
            assigned[scope] = policies.resolve(slug)[1]

    def attribution(branch, base, head):
        task = proofs.get((repo, head))
        if task:
            return task, assigned.get(graph.project_of(task))
        scopes = [scope for scope, policy in assigned.items()
                  if policy_claims(policy, base, branch, trunk)]
        if not scopes:
            scopes = [scope for scope in (*graph.project_tasks, *graph.lane_projects)
                      if branch_in_scope(branch, scope.partition(':')[2])]
        scope = scopes[0] if len(scopes) == 1 else None
        return scope, assigned.get(scope)

    def get(path):
        return read(f'/repos/{repo}/{path}')

    def page(path):
        """One page of a list endpoint; a full page means the caller saw only part of it."""
        rows = get(path + ('&' if '?' in path else '?') + f'per_page={PAGE_SIZE}')
        if not isinstance(rows, list):
            raise ValueError(f'{repo}: invalid {path} response')
        if len(rows) == PAGE_SIZE:
            errors.append(f'{repo}: {path} truncated')
        return rows

    def pull_rows(state, number):
        path = f'pulls?state={state}&sort=updated&direction=desc&per_page={PAGE_SIZE}&page={number}'
        rows = get(path)
        if not isinstance(rows, list):
            raise ValueError(f'{repo}: invalid {path} response')
        return rows

    def window_pulls():
        """Every pull request the window reaches, newest activity first.

        The list is ordered by ``updated``, so one page whose rows all predate the
        window closes it. ``PAGE_CAP`` is a safety net, never the expected path:
        only reaching it while still inside the window is truncation.
        """
        rows = []
        for number in range(1, PAGE_CAP + 1):
            page_rows = pull_rows('all', number)
            rows.extend(page_rows)
            if len(page_rows) < PAGE_SIZE:
                return rows, 'exhausted'
            if all(row.get('updated_at') and instant(row['updated_at']) < since
                   for row in page_rows):
                return rows, 'windowed'
        return rows, 'capped'

    def unread_open_pulls(known):
        """Standing reviews the window ordering left behind: open, however long they waited."""
        rows = []
        for number in range(1, PAGE_CAP + 1):
            page_rows = pull_rows('open', number)
            rows.extend(page_rows)
            if len(page_rows) < PAGE_SIZE:
                return [row for row in rows if row['number'] not in known], True
        return [row for row in rows if row['number'] not in known], False

    def paths(files):
        return [row[key] for row in files for key in ('filename', 'previous_filename') if key in row]

    # A promotion advances its contents, not a second, synthetic deliverable.
    merged = {}
    promotions = []
    seen_heads = set()
    needs_paths = repository.role != 'control' and repository.control
    try:
        pulls, status = window_pulls()
    except (OSError, RuntimeError, ValueError) as exc:
        errors.append(str(exc))
        pulls, status = [], 'exhausted'
    if status == 'capped':
        errors.append(f'{repo}: pulls?state=all truncated at {PAGE_CAP} pages, still inside the window')
    if status != 'exhausted':
        # The window closed before the list did, so reviews that have waited longest are unread.
        try:
            extra, all_open = unread_open_pulls({row['number'] for row in pulls})
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(str(exc))
        else:
            if not all_open:
                errors.append(f'{repo}: pulls?state=open truncated at {PAGE_CAP} pages')
            pulls = pulls + extra
    for pr in pulls:
        try:
            branch, head = pr['head']['ref'], pr['head']['sha']
            base, number = pr['base']['ref'], pr['number']
            seen_heads.add((branch, head))
            created = instant(pr['created_at'])
            closed = instant(pr['closed_at']) if pr.get('closed_at') else None
            accepted = instant(pr['merged_at']) if pr.get('merged_at') else None
            if created >= end or (closed and closed < since and (not accepted or base == trunk)):
                continue
            scope, policy = attribution(branch, base, head)
            if accepted and any(p.base != trunk and p.matches(branch) for p in assigned.values()):
                promotions.append((branch, base, accepted))
                continue
            files = page(f'pulls/{number}/files') if needs_paths else ()
            role = classify(repository, paths(files))
            key = f'{repo}#{number}'
            changes.append(Change(key, 'in-review', created, scope, role, branch, base,
                                  closed or accepted))
            if accepted and accepted < end:
                if base != trunk and not (policy and policy.matches(base)):
                    errors.append(f'{key}: undeclared integration base {base}')
                    continue
                step = 'live' if base == trunk else 'accepted'
                change = Change(key, step, accepted, scope, role, branch, base)
                changes.append(change)
                merged.setdefault(base, []).append(change)
        except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
            errors.append(f'{repo}: {exc}')
    for branch, base, at in sorted(promotions, key=lambda row: row[2]):
        if at >= end:
            continue
        for change in merged.pop(branch, ()):
            if change.at > at:
                merged.setdefault(branch, []).append(change)
            elif base == trunk:
                changes.append(Change(change.id, 'live', at, change.scope, change.role, branch, base,
                                      promoted=True))
            else:
                merged.setdefault(base, []).append(change)
    try:
        branches = page('branches')
    except (OSError, RuntimeError, ValueError) as exc:
        errors.append(str(exc))
        branches = ()
    for row in branches:
        try:
            branch, head = row['name'], row['commit']['sha']
            if branch == trunk or (branch, head) in seen_heads or any(
                    policy.matches(branch) for policy in assigned.values()):
                continue
            scope, policy = attribution(branch, '', head)
            base = policy.base if policy and not policy.pattern else trunk
            comparison = get(f'compare/{quote(base, safe="")}...{quote(head, safe="")}')
            if not comparison['ahead_by']:
                continue
            at = instant(comparison['commits'][-1]['commit']['committer']['date'])
            if since <= at < end:
                files = comparison['files'] if needs_paths else ()
                if len(files) >= 300:
                    errors.append(f'{repo}:{branch}: truncated file list')
                    continue
                changes.append(Change(f'{repo}:{branch}', 'in-progress', at, scope,
                                      classify(repository, paths(files)), branch, base))
        except (IndexError, KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
            errors.append(f'{repo}: {exc}')
    return changes, errors
