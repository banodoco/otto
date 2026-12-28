"""Output evidence, independent of dispatch. One change may advance several steps.

Repository reads use GitHub REST-shaped rows, not PR titles, commit counts or
update clocks (commenting on a PR is not progress). A registered surface reader returns
``StateRead({'changes': [{'id', 'status', 'at', optional 'scope'}, ...]})``.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import partial
from inspect import getattr_static, signature
from pathlib import PurePosixPath
from urllib.parse import quote

from .core.documents import matches
from .core.observations import ActivitySnapshot
from .policies import claimants, numbered_project, plan_project
from .repos import Repository

STEPS = ('in-progress', 'in-review', 'accepted', 'live')
#: Which rule decided a change's ``scope``, strongest first. ``''`` records none;
#: ``'unplaced'`` says every rule was tried and none placed it.
ATTRIBUTION_BASES = ('', 'proof', 'declared-base', 'scope-branch', 'release-plan-branch',
                     'card-id', 'alias', 'single-project-files', 'unplaced')
#: How a change landed without a pull request: ``'push'`` is a direct push
#: positively evidenced by the activity log; ``''`` is every other change. A
#: maintenance join is never a change (:class:`~otto.core.observations.JoinRecord`).
LANDINGS = ('', 'push')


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
    #: The pull request's latest activity, which tells a live review from backlog.
    updated_at: datetime | None = None
    #: Review state of an open pull request, ``None`` when unread. ``checks`` is
    #: ``SUCCESS``, ``FAILURE`` or ``PENDING`` for the head commit, and also
    #: ``None`` when no check reported.
    requested_reviewers: tuple[str, ...] | None = None
    review_decision: str | None = None
    checks: str | None = None
    conflicted: bool | None = None
    #: One of :data:`LANDINGS`. A ``'push'`` change is ``repo@sha`` (no ``#``), has
    #: no pull request and takes ``at`` from the push itself.
    landing: str = ''
    #: The head commit and its commit time, never a push time; empty when unread.
    head_sha: str = ''
    head_committed_at: datetime | None = None

    def __post_init__(self):
        if (self.step not in STEPS or self.role not in ('deliverable', 'control')
                or self.attribution_basis not in ATTRIBUTION_BASES or self.landing not in LANDINGS):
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


def _review_state(row) -> dict:
    """The :class:`Change` review fields a pull row answers; ``None`` for the rest."""
    requested, mergeable = row.get('requested_reviewers'), row.get('mergeable')
    return dict(requested_reviewers=None if requested is None else
                tuple(user['login'] for user in requested),
                review_decision=row.get('review_decision'), checks=row.get('check_state'),
                conflicted=None if mergeable is None else not mergeable)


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
#: GitHub's REST comparison lists no more changed files than this.
COMPARE_FILE_CAP = 300
#: Branches compared per repository: each costs reads from a shared hourly quota.
COMPARE_CAP = 200
#: Why one pull request's or branch's read can fail without failing the repository.
_READ_ERRORS = (IndexError, KeyError, TypeError, OSError, RuntimeError, ValueError)

#: A file inside one project's folder, in this workspace layout or a nested one.
_PROJECT_FILE = re.compile(r'(?:dev/)?(?:projects|plans)/([^/]+)/')
#: Where a card id's optional hyphen sits: ``UP-5`` is also written ``up5``. A
#: single letter keeps its spelling, so ``p4-f6`` never names card ``F-6``.
_LETTER_DIGIT = re.compile(r'(?<=[a-z]{2})-?(?=\d)')


class RestSource:
    """One repository read path by path through an injected REST reader.

    A reader that offers ``batched`` (the live ``otto.gh.read``) replaces this
    with a source of the same five reads that fetches them in bulk.
    """

    def __init__(self, repository: str, read):
        self.repository = repository
        self._read = read
        #: Whether the reader knows an immutable resource by name; ``otto.gh.read`` does.
        self._immutable = _takes(read, 'immutable')

    def prefetch(self, since, page_cap, branch_page_cap):
        """Path-by-path reads are made as they are asked for."""

    def _get(self, path, *, immutable=False):
        endpoint = f'/repos/{self.repository}/{path}'
        if immutable and self._immutable:
            return self._read(endpoint, immutable=True)
        return self._read(endpoint)

    def _page(self, path, number, *, immutable=False):
        rows = self._get(path + ('&' if '?' in path else '?') + f'per_page={PAGE_SIZE}&page={number}',
                         immutable=immutable)
        if not isinstance(rows, list):
            raise ValueError(f'{self.repository}: invalid {path} response')
        return rows

    def _every_row(self, path, cap, *, immutable=False):
        """``(rows, complete)``; incomplete only when pages remain beyond the cap."""
        rows = []
        for number in range(1, cap + 1):
            page_rows = self._page(path, number, immutable=immutable)
            rows.extend(page_rows)
            if len(page_rows) < PAGE_SIZE:
                return rows, True
        return rows, not self._page(path, cap + 1)

    def pulls(self, since, page_cap):
        """Every pull request the window reaches, newest activity first.

        The list is ordered by ``updated``, so one page whose rows all predate the
        window closes it. ``page_cap`` is a safety net, never the expected path:
        only reaching it while still inside the window is truncation.
        """
        rows = []
        for number in range(1, page_cap + 1):
            page_rows = self._page('pulls?state=all&sort=updated&direction=desc', number)
            rows.extend(page_rows)
            if len(page_rows) < PAGE_SIZE:
                return rows, 'exhausted'
            if all(row.get('updated_at') and instant(row['updated_at']) < since
                   for row in page_rows):
                return rows, 'windowed'
        return rows, 'capped'

    def open_pulls(self, page_cap):
        return self._every_row('pulls?state=open&sort=updated&direction=desc', page_cap)

    def review_states(self, page_cap, numbers):
        """``{number: row}`` of review state the pull rows lack; a REST listing has no more."""
        return {}

    def files(self, numbers, page_cap, *, immutable=()):
        """``{number: (rows, complete) | Exception}``.

        ``immutable`` names the merged pull requests, whose file list GitHub will
        never change again (see ``otto.gh.read``).
        """
        found = {}
        for number in numbers:
            try:
                found[number] = self._every_row(f'pulls/{number}/files', page_cap,
                                                immutable=number in immutable)
            except _READ_ERRORS as exc:
                found[number] = exc
        return found

    def branches(self, since, page_cap):
        """Every branch: a plain listing cannot say which were pushed since ``since``."""
        return self._every_row('branches', page_cap)

    def activity(self, since, page_cap) -> ActivitySnapshot:
        """No activity log is read path by path, so it is never complete."""
        return ActivitySnapshot()

    def compare(self, comparisons):
        """``[{'ahead_by', 'files', 'truncated'} | Exception]`` for each
        ``(base, head sha, wants files)``."""
        answers = []
        for base, head, _ in comparisons:
            try:
                found = self._get(f'compare/{quote(base, safe="")}...{quote(head, safe="")}')
                answers.append({**found, 'truncated': len(found.get('files') or ()) >= COMPARE_FILE_CAP})
            except _READ_ERRORS as exc:
                answers.append(exc)
        return answers


def _card_index(project_tasks):
    """``(pattern, {key: {(project, task)}})`` over every card id a branch could name."""
    cards, patterns = defaultdict(set), set()
    for project, tasks in project_tasks.items():
        for task in tasks:
            card = task.partition('/')[2].lower()
            # A bare word or number would match ordinary branch text.
            if len(card) < 3 or not re.search('[a-z]', card) or not re.search(r'[\d-]', card):
                continue
            cards[_LETTER_DIGIT.sub('', card)].add((project, task))
            patterns.add('-?'.join(map(re.escape, _LETTER_DIGIT.split(card))))
    if not patterns:
        return None, cards
    alternation = '|'.join(sorted(patterns, key=len, reverse=True))
    # The id ends at a boundary, or is followed by the one letter of a card split
    # off it (``p3-3a`` of ``P3-3``), which is captured as ``split``.
    return re.compile(rf'(?<![a-z0-9])({alternation})(?:(?![a-z0-9])|(?<=\d)([a-z])(?![a-z0-9]))',
                      re.IGNORECASE), cards


def _takes(function, name) -> bool:
    """Whether ``function`` accepts the keyword ``name``; a mock or a builtin takes none."""
    try:
        return name in signature(function).parameters
    except (TypeError, ValueError):
        return False


def _placement_project(scope):
    """The project a placement names, or ``None`` for a lane or no placement at all."""
    if not scope or scope.startswith('lane:'):
        return None
    return 'project:' + scope[5:].partition('/')[0] if scope.startswith('task:') else scope


def _releases_of(graph, projects):
    """The releases holding any of ``projects``, by declaration or through one of its lanes."""
    wanted = set(projects)
    return frozenset(release for release, lanes in graph.release_lanes.items()
                     if wanted & (set(graph.release_projects.get(release, ()))
                                  | {p for lane in lanes for p in graph.lane_projects.get(lane, ())}))


def _narrowing(graph, scope):
    """``(projects, releases)`` a read narrowed to ``scope`` must keep, or ``None``.

    ``None`` — every change is read — for the whole workspace, for a scope this
    graph does not hold, and for a lane, whose row can carry work another lane
    landed (``otto.pulse_events``' ``landed_by``). A narrowed read may only drop
    what it can prove belongs elsewhere: a change placed in a project outside
    ``projects``, or an ambiguous one whose candidate homes are all outside
    ``projects`` and whose named release is outside ``releases``.
    """
    if not scope or scope == graph.workspace:
        return None
    if scope.startswith('task:'):
        project = graph.project_of(scope)
        return None if project is None else (frozenset((project,)),
                                             _releases_of(graph, (project,)))
    if scope not in graph.scopes or scope in graph.lane_projects:
        return None
    if scope in graph.project_tasks:
        projects = frozenset((scope,))
    else:
        lanes = graph.release_lanes.get(scope, ())
        # A release holds its declared members, its lanes' projects and the
        # unlaned projects only it declares, exactly as its rows count them.
        unlaned = {p for p in graph.unassigned
                   if tuple(r for r, held in graph.release_projects.items() if p in held) == (scope,)}
        projects = frozenset(unlaned | set(graph.release_projects.get(scope, ()))
                             | {p for lane in lanes for p in graph.lane_projects.get(lane, ())})
    releases = frozenset((scope,)) if scope.startswith('release:') \
        else _releases_of(graph, projects)
    return projects, releases


def repository_changes(repository, read, *, dates, since, end, graph, proofs, policies=None,
                       source=None, zoom=None, on_progress: Callable[[str], None] | None = None,
                       scope=None, local_files=None):
    """Read both comparison windows and standing reviews in one pass per repo.

    ``dates(repository, shas)`` returns ``{sha: commit time}`` in bulk; only
    branches whose tip was committed since the window opened are compared.
    ``proofs`` binds ``(repository, head sha)`` or ``(repository, branch)`` to a
    task. ``source`` supplies the repository's reads (see :class:`RestSource`);
    by default ``read`` provides it, and one source may serve several workspaces
    that share a repository. Return positive evidence even if some pages or file
    lists are unavailable. Never infer a push from the tip's author date: use
    commit time, explicitly.

    A ``zoom`` scope reads the review state of only the open pull requests it
    can show: its own and those no scope claims.

    A change is placed by the strongest evidence that names exactly one owner, in
    the order of :data:`ATTRIBUTION_BASES`; titles are never read, and a lane is
    never taken to mean one of its projects.

    ``scope`` narrows the read (see :func:`_narrowing`): a push or a pull request
    the branch names prove belongs elsewhere is never dated, compared or listed,
    so a reader asking about one release or project spends nothing on the rest.
    Only what is *proved* elsewhere is dropped — anything ambiguous, and every
    change of the scope itself, is read as before. ``local_files(sha)``, when
    given, answers a merged pull request's changed paths from the workspace's own
    git checkout, or ``None`` for a commit it does not hold, which is then read
    from the source as usual.
    """
    repo = repository.ref
    if source is None:
        reader = read.func if isinstance(read, partial) else read
        batched = getattr_static(reader, 'batched', None)
        source = batched(repo, read) if batched else RestSource(repo, read)
    report = on_progress or (lambda message: None)
    errors, changes = [], []
    trunk = policies.trunk if policies else 'main'
    scopes = (*graph.project_tasks, *graph.lane_projects)
    assigned = {}
    for project in graph.project_tasks:
        policy = policies.policy_for(project.partition(':')[2]) if policies else None
        if policy:
            assigned[project] = policy
    # A dedicated base keeps a project's pull requests off the trunk.
    dedicated = {scope for scope, policy in assigned.items() if policy.base != trunk}
    on_trunk = frozenset(graph.project_tasks) - dedicated if dedicated else None
    card_pattern, cards = _card_index(graph.project_tasks)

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

    def project_scope(scope):
        return 'project:' + scope[5:].partition('/')[0] if scope.startswith('task:') else scope

    def named_card(branch):
        """The task, or the one project, that the card ids in ``branch`` belong to."""
        if not card_pattern:
            return None
        named, split_off = set(), False
        for card, split in card_pattern.findall(branch):
            named |= cards[_LETTER_DIGIT.sub('', card.lower())]
            split_off = split_off or bool(split)
        projects = {project for project, _ in named}
        if len(projects) != 1:
            return None
        # A split is its own card: only its parent's project is certain.
        return next(iter(named))[1] if len(named) == 1 and not split_off else projects.pop()

    def declared_alias(branch):
        slug = policies.alias_for(branch) if policies else None
        scope = f'project:{slug}'
        return scope if slug and scope in graph.project_tasks else None

    def attribution(branch, base, head, local=True):
        """``(scope, basis, candidates)`` from the change's refs alone.

        A branch binding holds only for a task branch of this repository.
        """
        task = proofs.get((repo, head))
        if not task and local and branch != trunk and not integrates(branch):
            task = proofs.get((repo, branch))
        if task:
            return task, 'proof', None
        claims = claimants(policies, scopes, base, branch, local=local)
        lane, shared = None, frozenset()
        if len(claims) == 1:
            claim = claims[0]
            kind, _, slug = claim.partition(':')
            policy = policies.policy_for(slug) if policies and kind == 'project' else None
            # The head's plan number decided it only if the claim differs without it.
            if (local and claim == plan_project(branch, graph.project_tasks)
                    and claimants(policies, scopes, base, branch, local=False) != claims):
                basis = 'release-plan-branch'
            elif (policy and policy.base != trunk
                    and (policy.matches(branch) or policy.matches(base))):
                basis = 'declared-base'
            else:
                basis = 'scope-branch'
            if kind != 'lane':
                return card_of(claim, branch) if local else claim, basis, None
            lane = claim  # a lane is not a project: stronger evidence below may name one
        else:
            shared = frozenset(claims)

        def tiers():
            yield 'release-plan-branch', ((local and plan_project(branch, graph.project_tasks))
                                          or plan_project(base, graph.project_tasks))
            if local and branch != trunk and not integrates(branch):
                yield 'card-id', named_card(branch)
                yield 'alias', declared_alias(branch)

        for basis, scope in tiers():
            if scope and (not shared or project_scope(scope) in shared):
                return scope, basis, None
        if lane:
            return lane, 'scope-branch', None
        if shared:
            return None, 'unplaced', shared
        if base == trunk:
            return None, 'unplaced', on_trunk
        return None, 'unplaced', frozenset() if integrates(base) else None

    def open_to_files(placed):
        """Whether the files may still name a project: nothing, or only a lane, has."""
        scope = placed[0]
        return ((repository.role == 'control' or bool(repository.control))
                and (scope is None or scope.startswith('lane:')))

    def by_files(placed, files):
        """``placed``, or the one project whose folder ``files`` touch."""
        folders = {found[1] for path in files if (found := _PROJECT_FILE.match(path))
                   # Only a control path is a workspace record; product may have a projects/ too.
                   and (repository.role == 'control'
                        or any(matches(PurePosixPath(path), pattern) for pattern in repository.control))}
        if len(folders) != 1:
            return placed
        folder, = folders
        scope = f'project:{folder}'
        if scope not in graph.project_tasks:
            number = re.match(r'(\d+)-', folder)
            scope = numbered_project(graph.project_tasks, int(number[1])) if number else None
        if not scope or (placed[2] and scope not in placed[2]):
            return placed
        return scope, 'single-project-files', None

    def paths(files):
        return [row[key] for row in files for key in ('filename', 'previous_filename') if key in row]

    reading = _narrowing(graph, scope)

    def keeps(placed, release):
        """Whether a change so placed, and released there, could belong to ``scope``."""
        if reading is None or placed is None:
            return True
        projects, releases = reading
        home = _placement_project(placed[0])
        if home is not None and home not in projects and not open_to_files(placed):
            return False
        candidates = placed[2]
        # An empty candidate set is no proof: it says only that the names were silent.
        return not (candidates and candidates.isdisjoint(projects)
                    and (release is None or release not in releases))

    # A promotion advances its contents, not a second, synthetic deliverable.
    merged = {}
    promotions = []
    seen_heads = set()
    needs_paths = repository.role != 'control' and repository.control
    report(f'{repo}: reading pull requests and branches')
    source.prefetch(since, PAGE_CAP, BRANCH_PAGE_CAP)
    try:
        pulls, status = source.pulls(since, PAGE_CAP)
    except (OSError, RuntimeError, ValueError) as exc:
        errors.append(str(exc))
        pulls, status = [], 'exhausted'
    if status == 'capped':
        errors.append(f'{repo}: pulls?state=all truncated at {PAGE_CAP} pages, still inside the window')
    if status != 'exhausted':
        # The window closed before the list did, so reviews that have waited longest are unread.
        try:
            standing, all_open = source.open_pulls(PAGE_CAP)
            known = {row['number'] for row in pulls}
            pulls = pulls + [row for row in standing if row['number'] not in known]
        except (KeyError, OSError, RuntimeError, ValueError) as exc:
            errors.append(str(exc))
        else:
            if not all_open:
                errors.append(f'{repo}: pulls?state=open truncated at {PAGE_CAP} pages')
    kept = []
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
            updated = pr.get('updated_at')
            shown = dict(title=pr.get('title') or '', url=pr.get('html_url') or '',
                         draft=bool(pr.get('draft')), pr_number=number,
                         updated_at=instant(updated) if updated else None,
                         author=(pr.get('user') or {}).get('login') or '',
                         merger=(pr.get('merged_by') or {}).get('login') or '',
                         **_review_state(pr))
            kept.append((number, branch, base, created, closed, accepted, shown,
                         attribution(branch, base, head, local), pr.get('merge_commit_sha')))
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f'{repo}: {exc}')
    def wanted_row(row):
        """Whether this pull request's files are read: needed, or not provably out of scope."""
        if needs_paths:
            return True
        return open_to_files(row[7]) and keeps(row[7], release_of(row[2], row[1]))

    wanted = [row[0] for row in kept if wanted_row(row)]
    chosen = frozenset(wanted)
    local = {}
    if local_files is not None:
        # A merged pull request's commit is in the workspace's own checkout already.
        for row in kept:
            if row[0] not in chosen or row[5] is None or not row[8]:
                continue
            found = local_files(row[8])
            if found is not None:
                local[row[0]] = ([{'filename': path} for path in found], True)
    pending = [number for number in wanted if number not in local]
    if pending:
        report(f'{repo}: reading the changed files of {len(pending)} of {len(kept)} pull requests')
    settled = frozenset(row[0] for row in kept if row[5] is not None)
    if pending and _takes(getattr(source, 'files', None), 'immutable'):
        listed = source.files(pending, PAGE_CAP, immutable=settled)
    else:
        listed = source.files(pending, PAGE_CAP) if pending else {}
    listed = {**listed, **local}
    for number, branch, base, created, closed, accepted, shown, placed, _commit in kept:
        key = f'{repo}#{number}'
        try:
            found = listed.get(number, ((), True))
            if isinstance(found, Exception):
                if needs_paths:
                    raise found
                errors.append(f'{repo}: {found}')  # still output; only its owner is unread
                found = (), False
            files, complete = found
            names = paths(files)
            role = classify(repository, names)
            if needs_paths and not complete and role == 'control':
                errors.append(f'{key}: files truncated at {PAGE_CAP} pages; counted as deliverable')
                role = 'deliverable'
            if complete and open_to_files(placed):
                placed = by_files(placed, names)
            placed_scope, basis, candidates = placed
            change = Change(key, 'in-review', created, placed_scope, role, branch, base,
                            closed or accepted, candidates=candidates,
                            release=release_of(base, branch), attribution_basis=basis, **shown)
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
        except _READ_ERRORS as exc:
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
        branches, complete = source.branches(since, BRANCH_PAGE_CAP)
    except (OSError, RuntimeError, ValueError) as exc:
        errors.append(str(exc))
        branches = ()
    else:
        if not complete:
            errors.append(f'{repo}: branches truncated at {BRANCH_PAGE_CAP} pages')
    unexamined = []
    committed = {}
    for row in branches:
        try:
            branch, head = row['name'], row['commit']['sha']
            if branch != trunk and (branch, head) not in seen_heads and not integrates(branch):
                unexamined.append((branch, head))
                if date := row['commit'].get('date'):
                    committed[head] = date
        except (KeyError, TypeError) as exc:
            errors.append(f'{repo}: {exc}')
    # A placement costs no read, so a branch the names prove is out of scope is
    # dropped before its tip is dated: the narrowed read never compares it.
    # Unnarrowed, nothing is placed here and the loop below places as it always did.
    placed_of = {}
    if reading is not None:
        for branch, head in unexamined:
            try:
                placed_of[(branch, head)] = attribution(branch, '', head)
            except _READ_ERRORS as exc:
                errors.append(f'{repo}: {exc}')
                placed_of[(branch, head)] = None  # reported here; never placed again
    tracked = unexamined if reading is None else [
        row for row in unexamined if keeps(placed_of.get(row), release_of('', row[0]))]
    if undated := [head for _, head in tracked if head not in committed]:
        try:
            committed.update(dates(repo, undated))
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(str(exc))
            tracked = [(branch, head) for branch, head in tracked if head in committed]
    pushed = []
    for branch, head in tracked:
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
    compared, comparisons = [], []
    for at, branch, head in pushed[:COMPARE_CAP]:
        try:
            placed = placed_of.get((branch, head)) if placed_of else attribution(branch, '', head)
            if placed is None:
                continue  # its placement failed above, and was reported there
            scope = placed[0]
            home = graph.project_of(scope) if scope and scope.startswith('task:') else scope
            policy = assigned.get(home)
            base = policy.base if policy and not policy.pattern else trunk
        except _READ_ERRORS as exc:
            errors.append(f'{repo}: {exc}')
            continue
        compared.append((at, branch, placed))
        comparisons.append((base, head, at < end and bool(needs_paths or open_to_files(placed))))
    if comparisons:
        report(f'{repo}: comparing {len(comparisons)} pushed branches')
    for (at, branch, placed), (base, _, wants), comparison in zip(
            compared, comparisons, source.compare(comparisons) if comparisons else ()):
        try:
            if isinstance(comparison, Exception):
                raise comparison
            if comparison['ahead_by'] and at < end:
                files, truncated = (comparison['files'], comparison['truncated']) if wants else ((), False)
                complete = not truncated
                if needs_paths and not complete:
                    errors.append(f'{repo}:{branch}: truncated file list')
                    continue
                names = paths(files)
                role = classify(repository, names)
                if complete and open_to_files(placed):
                    placed = by_files(placed, names)
                placed_scope, basis, candidates = placed
                changes.append(Change(f'{repo}:{branch}', 'in-progress', at, placed_scope, role,
                                      branch, base,
                                      candidates=candidates, release=release_of(base, branch),
                                      attribution_basis=basis))
        except _READ_ERRORS as exc:
            errors.append(f'{repo}: {exc}')
    # Asked last: the open listing is slow and nothing above waits on it.
    open_reviews = [change for change in changes if change.step == 'in-review' and change.pr_number]
    if open_reviews:
        focus = None
        if zoom and zoom != graph.workspace:
            focus = graph.descendants(zoom) if zoom in graph.scopes else {graph.project_of(zoom)}

        def shown(change):
            placed = change.scope
            return (focus is None or placed is None or change.release == zoom or
                    (graph.project_of(placed) if placed.startswith('task:') else placed) in focus)

        states = source.review_states(PAGE_CAP, [c.pr_number for c in open_reviews if shown(c)])
        changes = [replace(change, **_review_state(states[change.pr_number]))
                   if change.step == 'in-review' and change.pr_number in states else change
                   for change in changes]
    return changes, errors
