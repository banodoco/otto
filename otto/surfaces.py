"""Output evidence, independent of dispatch. One change may advance several steps.

Repository reads use GitHub REST-shaped rows, not PR titles, commit counts or
update clocks (commenting on a PR is not progress). A registered surface reader returns
``StateRead({'changes': [{'id', 'status', 'at', optional 'scope'}, ...]})``.
"""
from __future__ import annotations

import re
import threading
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import cache, partial
from inspect import getattr_static, signature, unwrap
from math import inf
from pathlib import PurePosixPath
from urllib.parse import quote

from .core.documents import matches
from .core.observations import CONFLICTING, UNKNOWN, ActivitySnapshot, JoinRecord, merge_state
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
    #: Slugs of the teams asked to review. Only when ``reviewers_complete`` do these
    #: and ``requested_reviewers`` name everyone asked; unread or cut lists never do.
    requested_teams: tuple[str, ...] = ()
    reviewers_complete: bool = False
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
    requested, teams = row.get('requested_reviewers'), row.get('requested_teams')
    committed = row.get('head_committed_at')
    # A conflict in any merge field wins over a legacy ``mergeable`` that says otherwise.
    word = merge_state(row)
    return dict(requested_reviewers=None if requested is None else
                tuple(user['login'] for user in requested),
                requested_teams=tuple(team['slug'] for team in teams or ()),
                # A REST row names every request; a batched one says whether it did.
                reviewers_complete=row.get('reviewers_complete',
                                           requested is not None and teams is not None),
                review_decision=row.get('review_decision'), checks=row.get('check_state'),
                conflicted=None if word == UNKNOWN else word == CONFLICTING,
                head_committed_at=instant(committed) if committed else None)


def _reviewed(change: Change, row) -> Change:
    """``change`` with the review state of its open ``row``, read at that row's head."""
    head = row['head']['sha']
    state = _review_state(row)
    if state['head_committed_at'] is None and head == change.head_sha:
        state['head_committed_at'] = change.head_committed_at
    return replace(change, head_sha=head, **state)


def classify(repository: Repository, paths=(), *, verified=False) -> str:
    """Mixed changes ship product. Unknown paths cannot prove either role.

    ``verified`` says ``paths`` is the whole answer a source gave, not a read
    that came back empty: an empty verified list proves nothing about ownership,
    so it is a deliverable. An unverified one is a gap its caller reports
    against the change it belongs to, never against the repository.
    """
    if repository.role == 'control' or not repository.control:
        return repository.role
    if not paths:
        if verified:
            return 'deliverable'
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
#: Unplaced branches compared on a narrowed read (placed branches always come first).
NARROWED_UNPLACED_COMPARE_CAP = 25
#: Why one pull request's or branch's read can fail without failing the repository.
_READ_ERRORS = (IndexError, KeyError, TypeError, OSError, RuntimeError, ValueError)
#: A changed-path read nobody answered for, as against a source's verified ``[]``.
_UNREAD = object()
#: GETs one read spends telling direct landings from maintenance joins.
INSPECTION_CAP = 10
_OID = re.compile(r'[0-9a-f]{40}(?:[0-9a-f]{24})?')
#: Activity types that take commits off a branch.
_REWRITES = ('force_push', 'branch_deletion')
#: Before every instant a record can carry.
_BEGINNING = datetime.min.replace(tzinfo=timezone.utc)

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

    def __init__(self, repository: str, read, *, activity=None):
        self.repository = repository
        self._read = read
        #: A batched source's ``activity``, for a reader that wraps one.
        self._activity = activity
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
        """No activity log is read path by path, so without a borrowed one it is never
        complete."""
        return self._activity(since, page_cap) if self._activity else ActivitySnapshot()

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
        return name in signature(function, follow_wrapped=False).parameters
    except (TypeError, ValueError):
        return False


def _source(repository: str, read):
    """The source ``read`` provides for ``repository``.

    A reader offering ``batched`` brings its own. One that wraps such a reader and
    names it ``__wrapped__`` (as :func:`functools.wraps` does) is there to see the
    GETs, so it is read path by path and borrows only the activity log, which no
    path read can give.
    """
    inner = unwrap(read)
    reader = inner.func if isinstance(inner, partial) else inner
    batched = getattr_static(reader, 'batched', None)
    if inner is read:
        return batched(repository, read) if batched else RestSource(repository, read)
    return RestSource(repository, read,
                      activity=batched(repository, inner).activity if batched else None)


class Inspections:
    """The GETs one read may spend inspecting pushes, shared by all of its repositories."""

    def __init__(self, cap: int = INSPECTION_CAP):
        self.cap = cap
        self._left = cap
        self._lock = threading.Lock()

    def take(self) -> bool:
        """Spend one GET, if any is left."""
        with self._lock:
            if not self._left:
                return False
            self._left -= 1
            return True


class _Uninspected(Exception):
    """A push whose inspection the read's :class:`Inspections` could not afford."""


class _RefLog:
    """A repository's activity records, asked what each branch held before one of them."""

    def __init__(self, records):
        unique = {}
        for record in records:
            unique.setdefault(record.event_id, record)  # a replayed event moved nothing
        self.records = tuple(unique.values())
        self._moves = defaultdict(list)  # ref -> indices of its records
        self._held = defaultdict(dict)  # sha -> {ref: the index from which it held it}
        self._reached = {}  # (ref, sha) -> index of the first record moving ref to it
        for index, record in enumerate(self.records):
            self._moves[record.ref].append(index)
            self._reached.setdefault((record.ref, record.after), index)
            self._held[record.before].setdefault(record.ref, index - 1)
            self._held[record.after].setdefault(record.ref, index)

    def moved(self, ref) -> bool:
        return ref in self._moves

    def held_earlier(self, ref, sha, index) -> bool:
        """Whether a record before ``index`` shows ``ref`` at ``sha``."""
        return self._held.get(sha, {}).get(ref, index) < index

    def tip(self, ref, index) -> str | None:
        """Where ``ref`` stood when record ``index`` of another ref happened, if the log says."""
        moves = self._moves.get(ref)
        if not moves:
            return None
        later = bisect_right(moves, index)
        return (self.records[moves[later]].before if later < len(moves)
                else self.records[moves[-1]].after)

    def carriers(self, sha, index) -> list[str]:
        """Every ref positively at ``sha`` at some time before record ``index`` of another
        ref, wherever it has moved since."""
        return [ref for ref in self._held.get(sha, ())
                if self.held_earlier(ref, sha, index) or self.tip(ref, index) == sha]

    def holders(self, sha, index) -> list[str]:
        """The :meth:`carriers` whose history up to record ``index`` is consistent and,
        once at ``sha``, never leaves it: not moved on, reset, deleted or recreated."""
        return [ref for ref in self.carriers(sha, index) if self._stayed(ref, sha, index)]

    def _stayed(self, ref, sha, index) -> bool:
        moves = self._moves[ref]
        split = bisect_left(moves, index)
        states = []
        for move in moves[:split]:
            record = self.records[move]
            if not states:
                states.append(record.before)
            elif states[-1] != record.before:
                return False  # a move is missing, or two records contradict each other
            states.append(record.after)
        if split < len(moves):
            following = self.records[moves[split]].before
            if not states:
                states.append(following)
            elif states[-1] != following:
                return False
        return sha in states and all(state == sha for state in states[states.index(sha):])

    def position(self, ref, sha) -> float:
        """The index of the first record moving ``ref`` to ``sha``; after every record
        when none says."""
        return self._reached.get((ref, sha), inf)

    def arrival(self, ref, sha, index) -> tuple[tuple | None, tuple]:
        """``(when ref reached sha, when it was last rewritten up to then)`` from the
        records before ``index``, each as ``(instant, log index)``; the first is
        ``None`` when they do not say."""
        rewritten = _BEGINNING, 0
        for move in self._moves.get(ref, ()):
            if move >= index:
                break
            record = self.records[move]
            if record.activity_type in _REWRITES:
                rewritten = record.at, move
            if record.after == sha:
                return (record.at, move), rewritten
        return None, rewritten


@dataclass(frozen=True)
class _Promotion:
    """One integration branch's content moving onto ``base``.

    Arrivals are ``(instant, log index)``, so equal timestamps keep the activity
    log's order; the index is ``inf`` where the log holds no record of the move.
    """

    at: datetime
    order: int  # the pull request number or log index, where the log orders neither
    source: str
    base: str
    #: The commit a push carried, or a pull request's merge commit.
    commit: str | None
    #: When ``source`` reached a push's ``commit``; ``None`` for a pull request,
    #: which carries what reached ``source`` by its own merge.
    cutoff: tuple[datetime, float] | None = None
    #: The last rewrite of ``source`` up to then, which dropped what came before.
    floor: tuple[datetime, float] = (_BEGINNING, 0)

    def carries(self, arrived: tuple, commit: str | None, moved: tuple) -> bool:
        """Whether this move, made at ``moved``, takes what reached ``source`` at
        ``arrived`` as ``commit``."""
        if self.cutoff is None:
            return arrived <= moved
        return self.floor < arrived <= self.cutoff or commit == self.commit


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
                       scope=None, local_files=None, joins: list[JoinRecord] | None = None,
                       inspections: Inspections | None = None, historical: bool = False,
                       closed_pulls: dict | None = None):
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
    from the source as usual. An empty answer is not trusted either: a shallow
    checkout reads no parent for the commit it was cut at and reports no changed
    paths at all, so only a source's own verified empty answer settles one.

    A maintenance join (an integration branch merged or pushed into another, or
    into the trunk) is appended to ``joins`` when given and is never a change.

    A push to the trunk or an integration branch that the activity log records
    and no pull request or join accounts for is a change with ``landing='push'``.
    It names a card only when a task branch (a proof of it, or its ``task/`` name)
    held that commit first and had not left it. Telling it from a join costs GETs
    drawn from ``inspections``, which one read shares across its repositories; a
    push left uninspected is not counted. A join by push carries what it provably
    holds onward, as a pull request's promotion does.

    Nothing at or after ``end`` is evidence of a landing. ``historical`` says
    ``end`` is a past instant, where a missing activity log is always disclosed.
    """
    repo = repository.ref
    if source is None:
        source = _source(repo, read)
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

    @cache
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

    def described(placed) -> str:
        """The scope a diagnostic must carry: what the change's own names reached."""
        scope, basis, candidates = placed
        held = f' candidates={",".join(sorted(candidates))}' if candidates else ''
        return f'scope={scope or "unplaced"} basis={basis}{held}'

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

    def receives(ref):
        return ref == trunk or integrates(ref)

    def join(key, at, branch, base, head):
        if joins is not None:
            joins.append(JoinRecord(key, repo, at.isoformat(), branch, base,
                                    attribution(branch, base, head)[0] or release_of(base, branch)))

    # A promotion advances its contents, not a second, synthetic deliverable.
    # branch -> {change id: (change, when it arrived there, the log index that brought it,
    # ``None`` for its own pull request's merge)}
    merged = {}
    promotions = []
    seen_heads = set()
    #: What merged pull requests account for, so no push counts it again.
    merged_heads, merge_commits = set(), {}
    needs_paths = repository.role != 'control' and repository.control
    report(f'{repo}: reading pull requests and branches')
    if repository.role != 'control' and _takes(source.prefetch, 'activity'):
        source.prefetch(since, PAGE_CAP, BRANCH_PAGE_CAP, activity=True)
    else:
        source.prefetch(since, PAGE_CAP, BRANCH_PAGE_CAP)
    listed_pulls = True
    try:
        pulls, status = source.pulls(since, PAGE_CAP)
    except (OSError, RuntimeError, ValueError) as exc:
        errors.append(str(exc))
        pulls, status, listed_pulls = [], 'exhausted', False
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
    encountered = set()
    for pr in pulls:
        try:
            branch, head = pr['head']['ref'], pr['head']['sha']
            base, number = pr['base']['ref'], pr['number']
            seen_heads.add((branch, head))
            created = instant(pr['created_at'])
            closed = instant(pr['closed_at']) if pr.get('closed_at') else None
            accepted = instant(pr['merged_at']) if pr.get('merged_at') else None
            # A closed, unmerged PR is no output but can prove an intervention.
            # Trust only explicit REST facts, never conflicting paginated rows.
            if closed_pulls is not None:
                path = f'/repos/{repo}/pulls/{number}'
                if number in encountered:
                    closed_pulls.pop(path, None)
                elif (pr.get('state') == 'closed' and 'merged_at' in pr
                      and pr['merged_at'] is None and closed and created <= closed < end):
                    closed_pulls[path] = pr
                encountered.add(number)
            # A fork's branch name binds nothing here; a deleted fork reads as ``repo: null``.
            local = 'repo' not in pr['head'] or (
                (pr['head']['repo'] or {}).get('full_name', '').casefold() == repo.casefold())
            if accepted and accepted < end:
                if commit := pr.get('merge_commit_sha'):
                    merge_commits[commit] = (base, accepted)
                # A promotion's head is the integration branch's own landing, not the pull's.
                if not (local and receives(branch)):
                    merged_heads.add(head)
            if created >= end or (not accepted and closed and closed < end):
                continue  # closed unmerged: neither output nor review, so never attributed
            # Promotions from before the window still consume what they already shipped.
            if accepted and local and integrates(branch):
                promotions.append(_Promotion(accepted, number, branch, base,
                                             pr.get('merge_commit_sha')))
                if since <= accepted < end and receives(base):
                    join(f'{repo}#{number}', accepted, branch, base, head)
                continue
            if accepted and base == trunk and accepted < since:
                continue
            updated = pr.get('updated_at')
            shown = dict(title=pr.get('title') or '', url=pr.get('html_url') or '',
                         draft=bool(pr.get('draft')), pr_number=number,
                         updated_at=instant(updated) if updated else None,
                         author=(pr.get('user') or {}).get('login') or '',
                         merger=(pr.get('merged_by') or {}).get('login') or '',
                         head_sha=head, **_review_state(pr))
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
        commits = [(row[0], row[8]) for row in kept
                   if row[0] in chosen and row[5] is not None and row[8]]
        many = getattr_static(local_files, 'many', None)
        paths_by_commit = many(sha for _, sha in commits) if many else {}
        for number, sha in commits:
            found = paths_by_commit[sha] if sha in paths_by_commit else local_files(sha)
            # An empty answer is not one this checkout can vouch for: a shallow clone
            # reads no parent for the commit it was cut at and reports no changed paths
            # at all. Only the source knows its own empty answer from a miss, so it is
            # asked for every commit this cannot answer.
            if found:
                local[number] = ([{'filename': path} for path in found], True)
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
            # A pull request whose files no rule needed was never asked for; only one
            # that was can come back unread, and an unread answer is not an empty one.
            found = listed.get(number, _UNREAD if number in chosen else ((), True))
            unread = not isinstance(found, tuple)  # an exception, ``None``, or no answer
            files, complete = ((), False) if unread else found
            names = paths(files)
            if unread:
                # Reported against this pull request, never the repository: a repo-level
                # gap reads as every other row's output being unread too. The row is kept,
                # as the one role no changed path could take from it.
                reason = found if isinstance(found, Exception) else 'no answer'
                errors.append(f'{key}: changed paths unavailable at the files stage'
                              f' ({reason}); counted as deliverable, {described(placed)}')
                role = 'deliverable'
            else:
                role = classify(repository, names, verified=complete)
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
                merged.setdefault(base, {})[key] = change, accepted, None
        except _READ_ERRORS as exc:
            errors.append(f'{repo}: {exc}')
    try:
        branches, complete = source.branches(since, BRANCH_PAGE_CAP)
    except (OSError, RuntimeError, ValueError) as exc:
        errors.append(str(exc))
        branches = ()
    else:
        if not complete:
            errors.append(f'{repo}: branches truncated at {BRANCH_PAGE_CAP} pages')

    def direct_landings():
        """Append the changes the activity log shows landing without a pull request."""
        budget = inspections or Inspections()

        def inspect(path, *, immutable):
            if not budget.take():
                raise _Uninspected
            endpoint = f'/repos/{repo}/{path}'
            if immutable and _takes(read, 'immutable'):
                return read(endpoint, immutable=True)
            return read(endpoint)

        comparisons = {}  # (base, head) -> the answer, so one question costs one inspection

        def compared(base, head):
            if (base, head) not in comparisons:
                comparisons[base, head] = inspect(f'compare/{quote(base, safe="")}...{head}',
                                                  immutable=_OID.fullmatch(base) is not None)
            return comparisons[base, head]

        heads = {}  # integration branch -> (head, commit date or None)
        for row in branches:
            try:
                if receives(row['name']):
                    heads[row['name']] = (row['commit']['sha'], row['commit'].get('date'))
            except (KeyError, TypeError):
                pass  # reported by the branch loop below
        snapshot = source.activity(since, BRANCH_PAGE_CAP)
        # A record at or after ``end`` is no evidence; its ``before`` only says where
        # an integration branch, listed as it is today, stood at ``end``.
        moved_later = set()
        for record in snapshot.records:
            if record.at >= end and record.ref not in moved_later and receives(record.ref):
                moved_later.add(record.ref)
                if record.before.strip('0'):
                    heads[record.ref] = record.before, None
                else:
                    heads.pop(record.ref, None)
        log = _RefLog(record for record in snapshot.records if record.at < end)
        if not snapshot.complete:
            if log.records:
                errors.append(f'{repo}: activity log incomplete; direct pushes are a lower bound')
            elif historical:
                errors.append(f'{repo}: no activity log for this instant; direct pushes unread')
            else:  # a mirror's tip proves no push: it is disclosed, never counted
                for ref, (head, date) in heads.items():
                    if (date and instant(date) >= since and head not in merged_heads
                            and head not in merge_commits):
                        errors.append(f'{repo}:{ref}: moved with no activity log; '
                                      'direct pushes unread')

        def carried_by(sha, index, at, destination):
            """The other integration branches that had ``sha`` first, the trunk before others."""
            refs = {ref for ref in log.carriers(sha, index) if receives(ref)}
            refs.update(ref for ref, (head, _) in heads.items() if head == sha and not log.moved(ref))
            base, when = merge_commits.get(sha, ('', None))
            if base and receives(base) and when <= at:
                refs.add(base)
            refs.discard(destination)
            return sorted(refs, key=lambda ref: (ref != trunk, ref))

        def promote(record, index, sha, sources):
            """Note what this push carries from each integration branch that had ``sha``."""
            for branch in sources:
                if branch == trunk:
                    continue  # what the trunk holds is live already
                reached, rewritten = log.arrival(branch, sha, index)
                if reached is None:  # no record says when; at worst it held it all window
                    base, when = merge_commits.get(sha, ('', None))
                    reached = when if base == branch and when <= record.at else since, inf
                promotions.append(_Promotion(record.at, index, branch, record.ref, sha,
                                             reached, rewritten))

        def bound(ref, head):
            """``(scope, basis)`` this task branch is bound to; ``None`` for any other
            branch, whatever card or alias its name happens to contain."""
            if task := proofs.get((repo, head)) or proofs.get((repo, ref)):
                return task, 'proof'
            kind, _, rest = ref.partition('/')
            project = 'project:' + rest.partition('/')[0]
            if kind == 'task' and '/' in rest and project in graph.project_tasks:
                return card_of(project, ref), 'scope-branch'
            return None

        def placement(record, index):
            """``(placed, task branch)`` of a direct push.

            The destination ref names at most a project; a card needs a task
            branch that held the commit before the push did, and still did.
            """
            scope, basis, candidates = attribution(record.ref, record.ref, record.after)
            home = scope and project_scope(scope)
            claims = [(claim, ref) for ref in log.holders(record.after, index)
                      if not receives(ref) and (claim := bound(ref, record.after))]
            if not claims:
                return (home, basis, candidates), ''
            homes = {project_scope(claim[0]) for claim, _ in claims}
            if home and not home.startswith('lane:'):
                homes.add(home)
            cards = {claim[0] for claim, _ in claims if claim[0].startswith('task:')}
            if len(homes) > 1 or len(cards) > 1 or candidates and not homes <= candidates:
                return (None, 'unplaced', frozenset(homes)), ''
            claim, ref = next((found for found in claims if found[0][0] in cards), claims[0])
            return (*claim, None), ref

        def rewound(record):
            errors.append(f'{repo}:{record.ref}: push {record.after[:12]} does not advance '
                          f'{record.before[:12]}; not counted')

        def advances(record):
            """Whether the push moved its branch forward; one that did not is disclosed."""
            if compared(record.before, record.after)['behind_by']:
                rewound(record)
                return False
            return True

        capped = []
        # Newest first, so a spent budget leaves the oldest pushes unread.
        for index in reversed(range(len(log.records))):
            record = log.records[index]
            after = record.after
            if (record.activity_type != 'push' or not receives(record.ref)
                    or not since <= record.at < end or record.before == after
                    # All zeros is no commit: a creation or a deletion, not an advance.
                    or not record.before.strip('0') or not after.strip('0')
                    or log.held_earlier(record.ref, after, index)):
                continue
            key = f'{repo}@{after[:12]}'
            joined = f'join:{key}:{record.ref}'  # never a change's id
            try:
                if merge_commits.get(after, ('',))[0] == record.ref:
                    continue  # this push is a pull request's merge
                if sources := carried_by(after, index, record.at, record.ref):
                    if advances(record):
                        join(joined, record.at, sources[0], record.ref, after)
                        promote(record, index, after, sources)
                    continue
                if after in merged_heads or after in merge_commits:
                    continue  # a pull request already counted this work
                placed, branch = placement(record, index)
                if not keeps(placed, release_of(record.ref, branch)):
                    continue
                # Against the trunk as it stood, one comparison shows a refresh or back-merge.
                target = (record.before if record.ref == trunk
                          else log.tip(trunk, index) or heads.get(trunk, (trunk,))[0])
                found = compared(target, after)
                if not found['ahead_by']:
                    if record.ref == trunk:
                        rewound(record)  # the trunk went back to what it already held
                    elif advances(record):
                        join(joined, record.at, trunk, record.ref, after)
                    continue
                commits = {row['sha']: row for row in found['commits']}
                whole = len(commits) >= found['total_commits']
                # A comparison lists its oldest commits only, so a long one lacks the tip.
                tip = commits.get(after) or inspect(f'git/commits/{after}', immutable=True)
                parents = [row['sha'] for row in tip['parents']]
                if len(parents) > 1 and record.before in parents:
                    others = [parent for parent in parents if parent != record.before]
                    sources = [carried_by(parent, index, record.at, record.ref)
                               # Or the trunk already had it.
                               or ([trunk] if record.ref != trunk and parent not in commits
                                   and (whole or not compared(target, parent)['ahead_by']) else [])
                               for parent in others]
                    if all(sources):
                        join(joined, record.at, sources[0][0], record.ref, after)
                        for parent, branches_had in zip(others, sources):
                            promote(record, index, parent, branches_had)
                        continue
                # Only a push that advances the branch lands anything on it. Ask the
                # comparison from ``before`` when nothing read so far shows that.
                own = found if target == record.before else None
                if not (record.before in parents or record.before in commits
                        or any(record.before == parent['sha'] for row in commits.values()
                               for parent in row.get('parents', ()))):
                    own = own or compared(record.before, after)
                    if own['behind_by']:
                        rewound(record)
                        continue
                names = []
                wants = needs_paths or open_to_files(placed)
                if wants:
                    # The push's own paths, not all the trunk lacks.
                    found = own or compared(record.before, after)
                    names = paths(found['files'])
                truncated = wants and len(found['files']) >= COMPARE_FILE_CAP
                role = classify(repository, names)
                if needs_paths and truncated and role == 'control':
                    errors.append(f'{key}: files truncated; counted as deliverable')
                    role = 'deliverable'
                if not truncated and open_to_files(placed):
                    placed = by_files(placed, names)
                placed_scope, basis, candidates = placed
                date = ((tip.get('commit') or tip).get('committer') or {}).get('date')
                change = Change(key, 'live' if record.ref == trunk else 'accepted', record.at,
                                placed_scope, role, branch, record.ref, candidates=candidates,
                                release=release_of(record.ref, branch), attribution_basis=basis,
                                landing='push', head_sha=after,
                                head_committed_at=instant(date) if date else None)
                changes.append(change)
                if record.ref != trunk:
                    # A promotion carries it on.
                    merged.setdefault(record.ref, {})[key] = change, record.at, index
                seen_heads.update((ref, after) for ref in log.carriers(after, index)
                                  if not receives(ref))
            except _Uninspected:
                capped.append(f'{record.ref}@{after[:12]}')
            except _READ_ERRORS as exc:
                errors.append(f'{repo}:{record.ref}: direct push {after[:12]} unread: {exc}')
        if capped:
            errors.append(f'{repo}: {len(capped)} direct pushes not inspected past the '
                          f'{budget.cap}-read cap: {", ".join(capped)}')
        return log

    log = _RefLog(())
    # Without the pull requests nothing shows which pushes they account for.
    if repository.role != 'control' and listed_pulls:
        log = direct_landings()
    shipped = set()  # branches a pull request already promoted inside the window
    landed_as = {f'{repo}#{row[0]}': row[8] for row in kept}
    reached_trunk = set()

    def made(move):
        """``(instant, log index)`` of a promotion: a push's own, or its merge's."""
        return move.at, (log.position(move.base, move.commit) if move.cutoff is None
                         else move.order)

    for moved, move in sorted(((made(move), move) for move in promotions),
                              key=lambda pair: (pair[0], pair[1].order)):
        if move.at >= end:
            continue
        if move.cutoff is None:
            if (move.base == trunk and move.at >= since and status != 'exhausted'
                    and move.source not in shipped):
                errors.append(f'{repo}#{move.order}: promotion of {move.source}: '
                              'constituents accepted before the window are unknown')
            if move.at >= since:
                shipped.add(move.source)
        for key, (change, at, index) in merged.get(move.source, {}).items():
            if index is None:
                index = log.position(move.source, landed_as.get(key))
            if not move.carries((at, index),
                                change.head_sha if change.landing else landed_as.get(key), moved):
                continue
            if move.base != trunk:
                merged.setdefault(move.base, {}).setdefault(key, (change, *moved))
            elif key not in reached_trunk:
                reached_trunk.add(key)
                changes.append(replace(change, step='live', at=move.at, branch=move.source,
                                       base=move.base, promoted=True))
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
            errors.append(f'{repo}@{branch}: tip commit date unavailable')
            continue
        if at >= since:
            pushed.append((at, branch, head))
    # In-window tips first, newest first; later ones only tell a historical read what moved.
    pushed.sort(key=lambda row: (row[0] < end, row[0]), reverse=True)
    if reading is not None:
        _, reading_releases = reading

        def _narrowed_placed(branch, head):
            placed = placed_of.get((branch, head))
            if placed is None:
                return False
            if placed[0] is not None or placed[2]:
                return True
            rel = release_of('', branch)
            return rel is not None and rel in reading_releases

        placed_pushed = [row for row in pushed if _narrowed_placed(row[1], row[2])]
        unplaced_pushed = [row for row in pushed
                           if placed_of.get((row[1], row[2])) is not None
                           and not _narrowed_placed(row[1], row[2])]
        if len(unplaced_pushed) > NARROWED_UNPLACED_COMPARE_CAP:
            skipped = len(unplaced_pushed) - NARROWED_UNPLACED_COMPARE_CAP
            errors.append(
                f'{repo}: {skipped} of {len(unplaced_pushed)} unplaced branches pushed '
                'since the window opened were not compared on narrowed read')
            unplaced_pushed = unplaced_pushed[:NARROWED_UNPLACED_COMPARE_CAP]
        pushed = placed_pushed + unplaced_pushed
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
        key = f'{repo}@{branch}'
        try:
            if isinstance(comparison, Exception):
                raise comparison
            if comparison['ahead_by'] and at < end:
                files, truncated = (comparison['files'], comparison['truncated']) if wants else ((), False)
                complete = not truncated
                if needs_paths and not complete:
                    errors.append(f'{key}: compare file list truncated at {COMPARE_FILE_CAP} files;'
                                  f' not counted, {described(placed)}')
                    continue
                names = paths(files)
                role = classify(repository, names, verified=complete)
                if complete and open_to_files(placed):
                    placed = by_files(placed, names)
                placed_scope, basis, candidates = placed
                changes.append(Change(f'{repo}:{branch}', 'in-progress', at, placed_scope, role,
                                      branch, base,
                                      candidates=candidates, release=release_of(base, branch),
                                      attribution_basis=basis))
        except _READ_ERRORS as exc:
            # Scoped to the branch whose paths were not read, never the repository.
            errors.append(f'{key}: comparison unread: {exc}; {described(placed)}')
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

        try:
            states = source.review_states(PAGE_CAP, [c.pr_number for c in open_reviews if shown(c)])
        except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
            errors.append(f'{repo}: open review state unread: {exc}')
            states = {}
        changes = [_reviewed(change, states[change.pr_number])
                   if change.step == 'in-review' and change.pr_number in states else change
                   for change in changes]
    return changes, errors
