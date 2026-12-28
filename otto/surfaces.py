"""Output evidence, independent of dispatch. One change may advance several steps.

Repository reads use GitHub REST rows, not PR titles, commit counts or update
clocks (commenting on a PR is not progress). A registered surface reader returns
``StateRead({'changes': [{'id', 'status', 'at', optional 'scope'}, ...]})``.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import quote

from .core.documents import matches
from .policies import claimants
from .repos import Repository

STEPS = ('in-progress', 'in-review', 'accepted', 'live')
#: Which rule decided a change's ``scope``, strongest first. ``''`` records none;
#: ``'unplaced'`` says every rule was tried and none placed it.
ATTRIBUTION_BASES = ('', 'proof', 'declared-base', 'scope-branch', 'release-plan-branch',
                     'card-id', 'alias', 'single-project-files', 'unplaced')


def instant(value) -> datetime:
    stamp = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(stamp, datetime) or stamp.tzinfo is None:
        raise ValueError(f'expected a timestamp with timezone, got {value!r}')
    return stamp.astimezone(timezone.utc)


@dataclass(frozen=True)
class Change:
    """One change observed at one step.

    ``at`` is when the change reached ``step`` and is its only clock: the branch
    tip's commit time for ``in-progress``; the pull request's creation (or the
    proof's time) for ``in-review``; the merge (GitHub ``merged_at``) for
    ``accepted`` and ``live``. On a ``promoted`` row it is the promotion's merge,
    and the change's unpromoted row keeps the original, so there is no separate
    ``merged_at``.
    """

    id: str
    step: str
    at: datetime
    scope: str | None = None
    role: str = 'deliverable'
    branch: str = ''
    base: str = ''
    closed_at: datetime | None = None
    promoted: bool = False
    #: For an unattributed change, the scopes that could own it; ``None`` when any could.
    candidates: frozenset[str] | None = None
    #: The ``release:<N>`` a ``release/<N>/…`` base or head branch names. It bounds release
    #: zooms, whether or not a project claims the change.
    release: str | None = None
    #: What a reader shows. All empty for a change no pull request carries.
    title: str = ''
    url: str = ''
    draft: bool = False
    #: GitHub logins; ``merger`` is empty until merged.
    merger: str = ''
    author: str = ''
    attribution_basis: str = ''
    pr_number: int | None = None

    def __post_init__(self):
        if (self.step not in STEPS or self.role not in ('deliverable', 'control')
                or self.attribution_basis not in ATTRIBUTION_BASES):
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
#: Agent-run repositories keep thousands of branches; listing them is cheap, comparing is not.
BRANCH_PAGE_CAP = 100
#: Branches compared per repository: each costs a REST call from a shared hourly quota.
COMPARE_CAP = 200


def repository_changes(repository, read, *, dates, since, end, graph, proofs, policies=None):
    """Read both comparison windows and standing reviews in one pass per repo.

    ``dates(repository, shas)`` returns ``{sha: commit time}`` in bulk; only
    branches whose tip was committed since the window opened are compared.
    ``proofs`` binds ``(repository, head sha)`` or ``(repository, branch)`` to a
    task. Return positive evidence even if some pages or file lists are
    unavailable. Never infer a push from the tip's author date: use commit time,
    explicitly.
    """
    repo = repository.ref
    errors, changes = [], []
    trunk = policies.trunk if policies else 'main'
    scopes = (*graph.project_tasks, *graph.lane_projects)
    assigned = {}
    for scope in graph.project_tasks:
        policy = policies.policy_for(scope.partition(':')[2]) if policies else None
        if policy:
            assigned[scope] = policy
    # A dedicated base keeps a project's pull requests off the trunk.
    dedicated = {scope for scope, policy in assigned.items() if policy.base != trunk}
    on_trunk = frozenset(graph.project_tasks) - dedicated if dedicated else None

    def integrates(branch):
        return bool(policies and policies.integrates(branch))

    def release_of(base, branch):
        for ref in (base, branch):
            prefix, _, rest = ref.partition('/')
            scope = 'release:' + rest.partition('/')[0]
            if prefix == 'release' and scope in graph.release_lanes:
                return scope
        return None

    def card_of(scope, branch):
        """The card a ``task/<project>/<card>[-<suffix>]`` branch names, else ``scope``."""
        kind, _, slug = scope.partition(':')
        prefix = f'task/{slug}/'
        if kind != 'project' or not branch.startswith(prefix):
            return scope
        rest = branch[len(prefix):]
        named = [task for task in graph.project_tasks[scope]
                 if (card := task.partition('/')[2]) == rest or rest.startswith((card + '-', card + '/'))]
        return max(named, key=len, default=scope)

    def attribution(branch, base, head, local=True):
        """``(scope, candidates)``; a branch binding holds only for a task branch of this repository."""
        task = proofs.get((repo, head))
        if not task and local and branch != trunk and not integrates(branch):
            task = proofs.get((repo, branch))
        if task:
            return task, None
        claims = claimants(policies, scopes, base, branch)
        if len(claims) == 1:
            return card_of(claims[0], branch) if local else claims[0], None
        if claims:
            return None, frozenset(claims)
        if base == trunk:
            return None, on_trunk
        return None, frozenset() if integrates(base) else None

    def get(path):
        return read(f'/repos/{repo}/{path}')

    def list_rows(path):
        rows = get(path)
        if not isinstance(rows, list):
            raise ValueError(f'{repo}: invalid {path} response')
        return rows

    def pull_path(state):
        return f'pulls?state={state}&sort=updated&direction=desc'

    def numbered(path, number):
        return path + ('&' if '?' in path else '?') + f'per_page={PAGE_SIZE}&page={number}'

    def every_row(path, cap=None):
        """``(rows, complete)``; incomplete only when pages remain beyond the cap."""
        cap = cap or PAGE_CAP
        rows = []
        for number in range(1, cap + 1):
            page_rows = list_rows(numbered(path, number))
            rows.extend(page_rows)
            if len(page_rows) < PAGE_SIZE:
                return rows, True
        return rows, not list_rows(numbered(path, cap + 1))

    def window_pulls():
        """Every pull request the window reaches, newest activity first.

        The list is ordered by ``updated``, so one page whose rows all predate the
        window closes it. ``PAGE_CAP`` is a safety net, never the expected path:
        only reaching it while still inside the window is truncation.
        """
        rows = []
        for number in range(1, PAGE_CAP + 1):
            page_rows = list_rows(numbered(pull_path('all'), number))
            rows.extend(page_rows)
            if len(page_rows) < PAGE_SIZE:
                return rows, 'exhausted'
            if all(row.get('updated_at') and instant(row['updated_at']) < since
                   for row in page_rows):
                return rows, 'windowed'
        return rows, 'capped'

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
            standing, all_open = every_row(pull_path('open'))
            known = {row['number'] for row in pulls}
            pulls = pulls + [row for row in standing if row['number'] not in known]
        except (KeyError, OSError, RuntimeError, ValueError) as exc:
            errors.append(str(exc))
        else:
            if not all_open:
                errors.append(f'{repo}: pulls?state=open truncated at {PAGE_CAP} pages')
    for pr in pulls:
        try:
            branch, head = pr['head']['ref'], pr['head']['sha']
            base, number = pr['base']['ref'], pr['number']
            seen_heads.add((branch, head))
            created = instant(pr['created_at'])
            closed = instant(pr['closed_at']) if pr.get('closed_at') else None
            accepted = instant(pr['merged_at']) if pr.get('merged_at') else None
            if created >= end or (not accepted and closed and closed < end):
                continue  # closed unmerged: neither output nor review, so never attributed
            # A fork's branch name binds nothing here; a deleted fork reads as ``repo: null``.
            local = 'repo' not in pr['head'] or (
                (pr['head']['repo'] or {}).get('full_name', '').casefold() == repo.casefold())
            # Promotions from before the window still consume what they already shipped.
            if accepted and local and integrates(branch):
                promotions.append((accepted, number, branch, base))
                continue
            if accepted and base == trunk and accepted < since:
                continue
            scope, candidates = attribution(branch, base, head, local)
            files, complete = every_row(f'pulls/{number}/files') if needs_paths else ((), True)
            role = classify(repository, paths(files))
            key = f'{repo}#{number}'
            if not complete and role == 'control':
                errors.append(f'{key}: files truncated at {PAGE_CAP} pages; counted as deliverable')
                role = 'deliverable'
            change = Change(key, 'in-review', created, scope, role, branch, base,
                            closed or accepted, candidates=candidates,
                            release=release_of(base, branch))
            changes.append(change)
            if accepted and accepted < end:
                if base != trunk and not integrates(base):
                    if accepted >= since:  # an older merge is missing from no window read here
                        errors.append(f'{key}: undeclared integration base {base}')
                    continue
                step = 'live' if base == trunk else 'accepted'
                change = replace(change, step=step, at=accepted, closed_at=None)
                changes.append(change)
                merged.setdefault(base, []).append(change)
        except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
            errors.append(f'{repo}: {exc}')
    shipped = set()  # branches already promoted inside the window
    for at, number, branch, base in sorted(promotions):
        if at >= end:
            continue
        if base == trunk and at >= since and status != 'exhausted' and branch not in shipped:
            errors.append(f'{repo}#{number}: promotion of {branch}: '
                          'constituents accepted before the window are unknown')
        if at >= since:
            shipped.add(branch)
        for change in merged.pop(branch, ()):
            if change.at > at:
                merged.setdefault(branch, []).append(change)
            elif base == trunk:
                changes.append(replace(change, step='live', at=at, branch=branch, base=base,
                                       promoted=True))
            else:
                merged.setdefault(base, []).append(change)
    try:
        branches, complete = every_row('branches', BRANCH_PAGE_CAP)
    except (OSError, RuntimeError, ValueError) as exc:
        errors.append(str(exc))
        branches = ()
    else:
        if not complete:
            errors.append(f'{repo}: branches truncated at {BRANCH_PAGE_CAP} pages')
    unexamined = []
    for row in branches:
        try:
            branch, head = row['name'], row['commit']['sha']
            if branch != trunk and (branch, head) not in seen_heads and not integrates(branch):
                unexamined.append((branch, head))
        except (KeyError, TypeError) as exc:
            errors.append(f'{repo}: {exc}')
    committed = {}
    if unexamined:
        try:
            committed = dates(repo, [head for _, head in unexamined])
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(str(exc))
            unexamined = []
    pushed = []
    for branch, head in unexamined:
        try:
            at = instant(committed[head])
        except (KeyError, TypeError, ValueError):
            errors.append(f'{repo}:{branch}: tip commit date unavailable')
            continue
        if at >= since:
            pushed.append((at, branch, head))
    # In-window tips first, newest first; later ones only tell a historical read what moved.
    pushed.sort(key=lambda row: (row[0] < end, row[0]), reverse=True)
    if len(pushed) > COMPARE_CAP:
        errors.append(f'{repo}: {len(pushed) - COMPARE_CAP} of {len(pushed)} branches pushed '
                      'since the window opened were not compared')
    for at, branch, head in pushed[:COMPARE_CAP]:
        try:
            scope, candidates = attribution(branch, '', head)
            home = graph.project_of(scope) if scope and scope.startswith('task:') else scope
            policy = assigned.get(home)
            base = policy.base if policy and not policy.pattern else trunk
            comparison = get(f'compare/{quote(base, safe="")}...{quote(head, safe="")}')
            if comparison['ahead_by'] and at < end:
                files = comparison['files'] if needs_paths else ()
                if len(files) >= 300:
                    errors.append(f'{repo}:{branch}: truncated file list')
                    continue
                changes.append(Change(f'{repo}:{branch}', 'in-progress', at, scope,
                                      classify(repository, paths(files)), branch, base,
                                      candidates=candidates, release=release_of(base, branch)))
        except (IndexError, KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
            errors.append(f'{repo}: {exc}')
    return changes, errors
