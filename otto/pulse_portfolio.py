"""``otto pulse portfolio``: one Hub read across every workspace the Hub lists.

A Hub is a workspace whose ``[kinds.workspace]`` records name, per member, its
``Repository`` and ``Otto root``. Each member is read as its own ``otto pulse``
reads it, then combined. The caller binds that reader and the workspace, record
and GitHub ports: they sit in an import cycle this module stays out of. Combined:

* A repository is read by exactly one workspace — the member it is home to, else
  the first member declaring it as deliverable, else the first declaring it; the
  Hub reads only its own repository. No merge is counted twice, and every GitHub
  GET is shared between the reads.
* An ask is counted once, however many boards' readers saw it.
* A bottleneck is listed once too: each row keeps the workspace it came from, and the
  portfolio's own line counts them per workspace and names the worst one.
* Base CI is listed once per ``repo@branch``, spoken for by the member that reads it, so
  no repository is counted under two workspaces.
* A member that cannot be synced, loaded or read is an ``unread`` row carrying why,
  and every total it could change reads as a lower bound.
* An obligation on a supplier is listed once per workspace that reads it, namespaced
  by that workspace, so the same wait read by two workspaces stays two rows and one
  workspace's own reading is never counted twice. The portfolio's line counts the loud
  ones and names the pull request they wait on, because a cross-scope wait is what a
  reader of the whole Hub has to be able to see without opening a workspace.
* The workspaces whose dispatcher host reported its worker tooling failed are named
  apart from those whose readiness was never proven: reachability and tooling are two
  answers, and a reachable host whose tooling failed is never read as a healthy one.

**Trust.** Member code — ``otto.toml``, adapters, transition rules and branch
policy — runs only from a checkout this module manages under
``~/.cache/otto/portfolio``: the default branch of the Hub-listed repository,
cloned from its canonical GitHub URL and reset before every read. No working tree
anyone edits, and no pull request or feature branch, is ever executed. The member
list itself is honoured only as committed on the Hub's own default branch: a
record that differs from it is not synced.
"""
from __future__ import annotations

import contextlib
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime, timezone
from functools import partial
from inspect import getattr_static
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
from time import monotonic
from typing import NamedTuple

from .config import CATALOGUE_SKEW
from .core.observations import ActivitySnapshot
from .git import git_result, git_show
from .git_mirror import lock_before
from .pulse import duration
from .pulse_events import (NO_ACTION, STALLED_STATES, SUMMARY_LIMIT, PortfolioDocument,
                           PortfolioWorkspaceRow, UnknownViewer, acting_known, age_text,
                           bottleneck_order, intervention_order, intervention_urgency, login,
                           obligation_order, short)
from .pulse_render import (boards_unread_text, interventions_text, lead_of, leads, obligation_head,
                           obligation_line, plural, watches)
from .repos import REF_PATTERN
from .surfaces import RestSource

#: No rendered line may exceed this many columns, nor a compact render this many lines.
WIDTH = 100
HEIGHT = 45
#: The most gaps the bounded JSON lists; ``omitted`` counts the rest.
GAP_ROWS = 40
_ERROR_LIMIT = 300
#: An accepted role name nothing addresses, for a member that declares no such viewer.
_NOBODY = 'portfolio-backstop'
#: Editorial pieces still in hand.
_PIECE_STATES = ('active', 'queued')
#: Seconds one read may spend waiting for the checkout lock, then syncing checkouts.
CHECKOUT_BUDGET = 600.0
#: Of those, the most spent waiting for another read's lock.
LOCK_WAIT = 120.0
_AT_LEAST, _DASH = '\u2265', '\u2013'
#: What a workspace's ask column reads while its own board was never read whole.
_INBOX = 'unread'
#: Media no reader opens; left out so a member checkout stays small and quick.
_SPARSE = '/*\n' + ''.join(f'!*.{ext}\n' for ext in (
    'mp4 mov webm mkv png jpg jpeg gif webp psd wav flac mp3 m4a zip pdf astrid').split())
#: Kept in each clone, so later reads inside it authenticate and run no hooks.
_CLONE_CONFIG = ('core.hooksPath=/dev/null', 'core.sparseCheckout=true',
                 'credential.https://github.com.helper=',
                 'credential.https://github.com.helper=!gh auth git-credential')
_GITHUB = re.compile(r'(?:(?:https?|ssh)://(?:[^@/]+@)?github\.com/|git@github\.com:|github\.com/)?'
                     r'([^/\s]+/[^/\s]+?)(?:\.git)?/?')
_BOARD = re.compile(r'github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)')


class NotAHub(ValueError):
    """The workspace lists no member workspaces."""


class Member(NamedTuple):
    name: str
    repo: str
    root: str
    board: str
    record: str


class Portfolio(NamedTuple):
    """The emitted document, and each read workspace's ``merged_product`` per window as
    ``(count, is_lower_bound)``, narrowest first, which the render tabulates.

    ``bases`` is every member's base CI as one row per ``repo@branch``, red first, which
    the render reads as one line; the document itself carries the ``bottlenecks``.
    """

    document: PortfolioDocument
    merged: dict
    bases: tuple = ()


def repository_of(value: str) -> str:
    """``owner/name`` from a ``Repository`` field or a remote URL; ``''`` if neither."""
    found = _GITHUB.fullmatch(str(value or '').strip())
    ref = found[1] if found else ''
    return ref if REF_PATTERN.fullmatch(ref) else ''


def hub_members(hub, records) -> list[Member]:
    """The member workspaces ``hub`` lists, or :class:`NotAHub`."""
    members = []
    if any(kind.name == 'workspace' for kind in hub.record_kinds):
        for record in records(hub):
            fields = record.fields
            if record.ref.kind != 'workspace' or not {'Repository', 'Otto root'} <= fields.keys():
                continue
            board = _BOARD.search(str(fields.get('Lead board') or ''))
            members.append(Member(record.ref.id, repository_of(fields['Repository']),
                                  str(fields['Otto root']).strip(),
                                  f'{board[1]}#{board[2]}' if board else '',
                                  str(record.source.path)))
    if not members:
        raise NotAHub(f'{hub.name} is not a Hub: it lists no [kinds.workspace] records '
                      'with a Repository and an Otto root')
    return sorted(members)


def _untrusted(hub_root: Path, ref: str | None, member: Member) -> str:
    """Why ``member``'s record may not be acted on, or ``''``."""
    if not member.repo:
        return f'{member.record}: Repository is not a github.com/owner/name'
    if ref is None:
        return 'the Hub has no origin default branch to trust its member list from'
    committed = git_show(hub_root, ref, './' + member.record, missing='none')
    if committed != (hub_root / member.record).read_text(encoding='utf-8'):
        return f'{member.record} differs from the Hub\'s {ref}; it is read only as committed there'
    return ''


def _git(cwd: Path, deadline: float, *args: str) -> str:
    """``git`` in ``cwd``, which must end by the :func:`~time.monotonic` ``deadline``."""
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise RuntimeError(f'git {args[0]}: the checkout budget is spent')
    try:
        done = subprocess.run(['git', *args], cwd=cwd, text=True, capture_output=True, check=False,
                              timeout=remaining, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0',
                                                      'GIT_LFS_SKIP_SMUDGE': '1'})
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f'git {args[0]}: the checkout budget is spent') from exc
    if done.returncode:
        raise RuntimeError(f'git {args[0]}: {done.stderr.strip() or done.returncode}')
    return done.stdout


def sync_checkout(repo: str, *, cache: Path, url: str | None = None,
                  deadline: float | None = None) -> Path:
    """The managed checkout of ``repo`` at its remote default branch's current commit,
    synced by the :func:`~time.monotonic` ``deadline``."""
    url = url or f'https://github.com/{repo}.git'
    deadline = deadline or monotonic() + CHECKOUT_BUDGET
    path = cache / repo.casefold()
    if not (path / '.git').is_dir():
        fresh = path.with_name(path.name + '.partial')
        shutil.rmtree(fresh, ignore_errors=True)
        fresh.parent.mkdir(parents=True, exist_ok=True)
        _git(cache, deadline, 'clone', '--quiet', '--no-checkout', '--single-branch', '--no-tags',
             '--filter=blob:limit=256k', *(f'--config={item}' for item in _CLONE_CONFIG), url,
             str(fresh))
        shutil.rmtree(path, ignore_errors=True)
        fresh.rename(path)
    (path / '.git' / 'info').mkdir(exist_ok=True)
    (path / '.git' / 'info' / 'sparse-checkout').write_text(_SPARSE, encoding='utf-8')
    _git(path, deadline, 'remote', 'set-url', 'origin', url)
    head = re.search(r'^ref: refs/heads/(\S+)\tHEAD$',
                     _git(path, deadline, 'ls-remote', '--symref', 'origin', 'HEAD'), re.MULTILINE)
    if not head:
        raise RuntimeError(f'{repo}: the remote names no default branch')
    branch = head[1]
    _git(path, deadline, 'remote', 'set-branches', 'origin', branch)
    _git(path, deadline, 'fetch', '--quiet', '--prune', '--no-tags', 'origin')
    _git(path, deadline, 'remote', 'set-head', 'origin', branch)
    _git(path, deadline, 'checkout', '--quiet', '--force', '--detach',
         f'refs/remotes/origin/{branch}')
    _git(path, deadline, 'clean', '--quiet', '-ffdx')
    return path


@contextlib.contextmanager
def _locked(cache: Path, deadline: float):
    """One portfolio read at a time resets the shared checkouts: yields whether this
    one holds them, having waited no later than the :func:`~time.monotonic` ``deadline``."""
    cache.mkdir(parents=True, exist_ok=True)
    with open(cache / 'lock', 'w', encoding='utf-8') as handle:
        yield lock_before(handle, deadline)


def _contended(repo: str):
    """The checkout of a read that never got the lock: unread, never another's to reset."""
    raise RuntimeError(f'{repo}: another portfolio read holds the managed checkouts')


class _SharedReads:
    """One GET per path across every member read; a failure is shared like an answer."""

    def __init__(self, read):
        self.read = read
        self._memo: dict[str, Future] = {}
        self._lock = threading.Lock()
        reader = read.func if isinstance(read, partial) else read
        self.batched = getattr_static(reader, 'batched', None)
        walk = getattr_static(reader, 'board_pages', None)
        if walk and not getattr_static(reader, '__wrapped__', None):
            options = read.keywords if isinstance(read, partial) else {}
            self.board_pages = lambda endpoint, cap: self._get(
                ('board_pages', endpoint, cap), lambda: walk(endpoint, cap, **options))

    def get(self, path: str):
        return self._get(path, lambda: self.read(path))

    def _get(self, key, fetch):
        with self._lock:
            future = self._memo.get(key)
            owner = future is None
            if owner:
                future = self._memo[key] = Future()
        if owner:
            try:
                future.set_result(fetch())
            except BaseException as exc:
                future.set_exception(exc)
        return future.result()


class _Elsewhere:
    """The source of a repository another workspace reads: nothing to count here."""

    def prefetch(self, since, page_cap, branch_page_cap):
        pass

    def pulls(self, since, page_cap):
        return [], 'exhausted'

    def open_pulls(self, page_cap):
        return [], True

    def review_states(self, page_cap, numbers):
        return {}

    def files(self, numbers, page_cap):
        return {}

    def branches(self, since, page_cap):
        return [], True

    def activity(self, since, page_cap):
        return ActivitySnapshot(complete=True)

    def compare(self, comparisons):
        return []


class _Listing:
    """An owned repository's source, noting when its pull requests could not be listed."""

    def __init__(self, source, repo: str, failed: dict):
        self._source, self._repo, self._failed = source, repo, failed

    def __getattr__(self, name):
        return getattr(self._source, name)

    def pulls(self, since, page_cap):
        try:
            return self._source.pulls(since, page_cap)
        except Exception as exc:
            self._failed[self._repo] = exc
            raise


class _MemberRead:
    """The ``read`` port of one member: shared GETs, and sources only for its repositories.

    ``otto.surfaces`` takes a repository's source from ``batched`` when the reader
    offers it, so a repository owned elsewhere lists nothing here.
    """

    def __init__(self, shared: _SharedReads, owned: frozenset):
        self.shared, self.owned = shared, owned
        self.failed: dict = {}
        self.batched = self._source
        if hasattr(shared, 'board_pages'):
            self.board_pages = shared.board_pages

    def __call__(self, path: str):
        return self.shared.get(path)

    def _source(self, repo: str, _read):
        if repo.casefold() not in self.owned:
            return _Elsewhere()
        source = self.shared.batched(repo, self.shared.read) if self.shared.batched \
            else RestSource(repo, self)
        return _Listing(source, repo.casefold(), self.failed)


def _owners(members, loaded, hub_own: set) -> dict[str, str | None]:
    """``casefolded repository -> the one member that reads it``; ``None`` is the Hub
    and ``''`` nobody, so an unloaded member's home is never counted as another's."""
    declared = {name: {entry.ref.casefold(): entry.role for entry in workspace.repositories.entries}
                for name, workspace in loaded.items()}
    owner: dict[str, str | None] = {}
    for member in members:
        home = member.repo.casefold()
        if member.name not in declared:
            owner.setdefault(home, '')
        elif home in declared[member.name]:
            owner.setdefault(home, member.name)
    for role in ('deliverable', 'control'):
        for name, entries in declared.items():
            for repo, held in entries.items():
                if held == role:
                    owner.setdefault(repo, name)
    owner.update(dict.fromkeys(hub_own))
    return owner


def _why(exc: BaseException) -> str:
    return short(' '.join(str(exc).split()) or type(exc).__name__, _ERROR_LIMIT)


#: What a bottleneck's ``held`` count is worth, per kind: cards, live PRs, ready cards or lanes.
_HELD = {'card': 'wait', 'serial': 'wait', 'ready': 'ready', 'review': 'live PRs',
         'base': 'live PRs behind it', 'gate': 'lanes report it', 'drag': 'held'}
#: The same, said short enough for the summary line.
_HELD_SHORT = {'card': 'wait', 'serial': 'wait', 'ready': 'ready', 'review': 'live PRs',
               'base': 'live PRs', 'gate': 'lanes', 'drag': 'held'}
#: The most workspaces a summary line counts one by one before it says how many more.
_WORKSPACES_SHOWN = 3
#: What the bottleneck rows are, said once, under the heading.
_STILL_MOVING = 'BOTTLENECKS  still moving, but work queues behind one thing'


def _shown_bottlenecks(document) -> tuple:
    """A member's own bottlenecks as its row shows them: the ids it names, else its loud ones.

    A workspace trims its own list before showing it, so the portfolio lists what that
    row lists rather than every row its table happens to hold.
    """
    rows = {row.id: row for row in document.bottlenecks}
    named = tuple(rows[ident] for ident in document.summary.bottleneck_ids if ident in rows)
    return named or tuple(row for row in document.bottlenecks if row.loud)


def _names_repo(row: dict) -> str:
    """``owner/name`` a ``base`` bottleneck is about, casefolded; ``''`` for any other kind."""
    return row['subject'].partition('@')[0].casefold() if row['kind'] == 'base' else ''


def _bottlenecks(members, documents, owners) -> tuple[dict, ...]:
    """Every member's bottlenecks as one list: each stamped with its workspace, listed once.

    A ``base`` names a repository one member reads — the ``read.owned`` rule the port
    hands each of them — so a base two members report is one fact, spoken for by that
    member and never counted beside itself. Every other kind is local to the workspace
    that computed it: a ``card``, ``serial``, ``ready``, ``review`` or ``gate`` id is an
    identity *inside* one workspace, and two workspaces may name the same one for wholly
    unrelated work, so those are keyed per ``(workspace, id)`` and neither collapses into
    the other. The result is in :func:`bottleneck_order`, ready to render or emit.
    """
    kept: dict[tuple, dict] = {}
    for member in members:
        document = documents.get(member.name)
        for row in (_shown_bottlenecks(document) if document else ()):
            row = {**asdict(row), 'workspace': member.name}
            repo = _names_repo(row)
            # A base is one repository's fact; any other kind is local to its workspace.
            # Only a repository's name is case-blind; its branches are not.
            key = (repo, row['subject'].partition('@')[2]) if repo else (member.name, row['id'])
            held = kept.get(key)
            if held is None or (repo and owners.get(repo) == member.name
                                and held['workspace'] != member.name):
                kept[key] = row
    return tuple(sorted(kept.values(), key=bottleneck_order))


def _age_since(value, end) -> int | None:
    """Whole seconds from a written instant to ``end``; ``None`` when nobody wrote one."""
    written = _moment(value)
    return None if written == float('inf') else max(0, round(end.timestamp() - written))


def _bases(members, documents, owners, end) -> tuple[dict, ...]:
    """Every member's base CI as one list: one row per ``repo@branch``, red first.

    A repository is read by one member — the ``read.owned`` rule the port hands each of
    them — so its base is listed once, spoken for by that member: a copy another member
    read is never counted beside it. Red first, then the most live PRs behind the branch.
    """
    kept: dict[tuple[str, str], dict] = {}
    for member in members:
        document = documents.get(member.name)
        for check in (document.base_checks if document else ()):
            key = (check.repo.casefold(), check.branch)
            if key in kept and owners.get(key[0], '') != member.name:
                continue
            kept[key] = {
                'workspace': member.name, 'repo': check.repo, 'branch': check.branch,
                'sha': check.sha, 'state': check.state, 'complete': check.complete,
                'live_prs': check.live_prs, 'failing': len(check.failing),
                'red_age_s': _age_since(check.observed_red_at, end)}
    return tuple(sorted(kept.values(), key=lambda row: (row['state'] != 'FAILURE',
                                                       -row['live_prs'], row['repo'],
                                                       row['branch'])))


def _pieces(workspace, records) -> int:
    """Editorial pieces in hand; a workspace that declares no piece kind has none."""
    if not any(kind.name == 'piece' for kind in workspace.record_kinds):
        return 0
    return sum(str(record.fields.get('Status') or record.status or '').strip().casefold()
               in _PIECE_STATES for record in records(workspace) if record.ref.kind == 'piece')


def read_portfolio(hub, *, read_member, load, records, read, dates, viewer: str, windows,
                   progress=None, end=None, checkout=None) -> Portfolio:
    """Read ``hub`` and every member it lists for ``viewer`` over ``windows``.

    ``read_member(workspace, *, read, dates, windows, viewer, end, progress)``
    returns that workspace's ``otto.pulse/2`` document. ``load(root)`` loads a
    workspace, ``records(workspace)`` its records, and ``read`` and ``dates`` are
    the GitHub ports. ``checkout(repo)`` supplies a trusted default-branch checkout;
    without one, this module's managed clones do.
    """
    members = hub_members(hub, records)
    end = end or datetime.now(timezone.utc)
    arguments = dict(hub=hub, members=members, read_member=read_member, load=load, records=records,
                     viewer=viewer, windows=tuple(sorted(dict.fromkeys(windows), key=duration)),
                     end=end, progress=progress or (lambda line: None), read=read, dates=dates)
    if checkout:
        return _read(checkout=checkout, **arguments)
    cache = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'otto' / 'portfolio'
    deadline = monotonic() + CHECKOUT_BUDGET
    with _locked(cache, min(deadline, monotonic() + LOCK_WAIT)) as held:
        sync = partial(sync_checkout, cache=cache, deadline=deadline) if held else _contended
        return _read(checkout=sync, **arguments)


def _read(*, hub, members, read_member, load, records, viewer, windows, end, progress, read, dates,
          checkout):
    started = monotonic()
    origin = git_result(hub.root, 'remote', 'get-url', 'origin')
    hub_repo = repository_of(origin.stdout) if not origin.returncode else ''
    # A record naming the Hub's own repository is the Hub, which has its own row.
    members = [m for m in members if not hub_repo or m.repo.casefold() != hub_repo.casefold()]
    errors: dict[str, str] = {}
    ref = next((ref for ref in ('origin/HEAD', 'origin/main') if not git_result(
        hub.root, 'rev-parse', '--verify', '--quiet', ref + '^{commit}').returncode), None)
    for member in members:
        if why := _untrusted(hub.root, ref, member):
            errors[member.name] = why
    repos = sorted({m.repo for m in members if m.name not in errors})
    progress(f'syncing {len(repos)} trusted default-branch checkouts')
    paths: dict = {}
    with ThreadPoolExecutor(max_workers=max(1, min(4, len(repos)))) as pool:
        for repo, future in [(repo, pool.submit(checkout, repo)) for repo in repos]:
            try:
                paths[repo] = future.result()
            except Exception as exc:
                paths[repo] = exc

    # Loading runs each member's own code, one member at a time. Whatever it raises
    # leaves that member unread and the others read.
    loaded, pieces = {}, {}
    for member in members:
        if member.name in errors:
            continue
        try:
            path = paths[member.repo]
            if isinstance(path, Exception):
                raise path
            root = (Path(path) / member.root).resolve()
            if not root.is_relative_to(Path(path).resolve()):
                raise ValueError(f'Otto root {member.root!r} leaves the repository')
            workspace = load(root)
            pieces[member.name] = _pieces(workspace, records)
            loaded[member.name] = workspace
        except Exception as exc:
            errors[member.name] = _why(exc)

    homes = {m.repo.casefold() for m in members}
    hub_own = {hub_repo.casefold()} if hub_repo else {
        entry.ref.casefold() for entry in hub.repositories.entries
        if entry.role == 'control' and entry.ref.casefold() not in homes}
    owners = _owners(members, loaded, hub_own)
    hub_member = Member(hub.name, hub_repo, '', '', 'otto.toml')
    targets = [(m, loaded.get(m.name)) for m in members] + [(hub_member, hub)]
    pieces[hub.name] = _pieces(hub, records)
    shared = _SharedReads(read)
    rejected: list[UnknownViewer] = []

    def one(member, workspace):
        name = member.name
        owned = frozenset(repo for repo, owner in owners.items()
                          if owner == (None if workspace is hub else name))
        port = _MemberRead(shared, owned)
        elsewhere = {entry.ref.casefold() for entry in workspace.repositories.entries} - owned

        def told(line):
            # The reader announces every declared repository; only owned ones are read.
            if line.partition(': ')[0].casefold() not in elsewhere:
                progress(f'{name}: {line}')

        call = partial(read_member, workspace, read=port, dates=dates, windows=windows, end=end,
                       progress=told)
        try:
            document = call(viewer=viewer)
        except UnknownViewer as exc:
            rejected.append(exc)
            document = replace(call(viewer=_NOBODY), viewer=viewer)
        if owned and port.failed.keys() >= owned:
            raise RuntimeError(f'no repository could be listed: {next(iter(port.failed.values()))}')
        return document

    documents = {}
    readable = [(m, w) for m, w in targets if w is not None]
    progress(f'reading {len(readable)} workspaces')
    with ThreadPoolExecutor(max_workers=max(1, len(readable))) as pool:
        for member, future in [(m, pool.submit(one, m, w)) for m, w in readable]:
            try:
                documents[member.name] = future.result()
            except Exception as exc:
                errors[member.name] = _why(exc)
    if readable and len(rejected) == len(readable):
        raise rejected[0]
    return _combine([m for m, _ in targets], documents, errors, pieces, viewer=viewer,
                    windows=windows, end=end, read_s=round(monotonic() - started, 1),
                    owners=owners)


def _ask_key(ask):
    """One obligation's own identity: its whole topic, never ``(ref, lead)``.

    ``id`` is the full ``LOOP:`` topic (``astrid-dev#125:R1.4``), so nine obligations on
    one pull request stay nine; ``ref`` is only what they concern and ``lead`` only who
    moves them, and collapsing on either would read them as one. The topic is read
    however it was spelled and only with the same lead. A post that carried no id at
    all is identified by everything else it declared.
    """
    ident = ' '.join(str(getattr(ask, 'id', '') or '').split()).casefold()
    if ident:
        return ('topic', ident, login(lead_of(ask)))
    return ('post',) + tuple(str(getattr(ask, name, '') or '') for name in
                             ('receipt', 'ref', 'scope', 'subject', 'action'))


def _merge_asks(first, ask, end):
    """Two boards' readings of one obligation: the earliest deadline, and every role,
    receipt and action named; ``first``'s receipt leads.

    Merging can only make an obligation read more urgent or reach more roles: the earlier
    deadline and start win whichever board posted them, the age counts from that start to
    ``end``, and no watcher, evidence or action a board named is dropped.
    """
    owners = tuple(dict.fromkeys((*first.owners, *ask.owners)))
    lead = first.lead or ask.lead
    receipts = tuple(dict.fromkeys(url for each in (first, ask)
                                   for url in (each.receipt, *each.sources) if url))
    actions: dict = {}
    for action in (*first.action.split(' \u00b7 '), *ask.action.split(' \u00b7 ')):
        if action:
            actions.setdefault(action.casefold(), action)
    since = _earliest(first.since, ask.since)
    started = _moment(since) if since else float('inf')
    if started == float('inf'):
        age = max((a for a in (first.age_s, ask.age_s) if a is not None), default=None)
    else:
        age = max(0, int(end.timestamp() - started))
    return replace(first, owners=owners, lead=lead,
                   watchers=tuple(owner for owner in owners if owner != lead),
                   deadline=_earliest(first.deadline, ask.deadline), since=since, age_s=age,
                   action=short(' \u00b7 '.join(actions.values()), SUMMARY_LIMIT),
                   receipt=receipts[0] if receipts else None,
                   sources=receipts if len(receipts) > 1 else ())


def _earliest(*values):
    """The earliest instant of those read; a value nobody read (``None``) never wins."""
    known = [value for value in values if value]
    return min(known, key=_moment) if known else None


def _moment(value) -> float:
    """A written instant as seconds, so deadlines compare however they were spelled."""
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return float('inf')


def _missed(item) -> bool:
    """Whether an attempt on a stall failed: reported missed, an edited record, or overdue."""
    facts = vars(item)
    return str(facts.get('state') or '') == 'MISSED' or intervention_urgency(facts) <= 2


def _stalled_rows(name, document) -> list[dict]:
    """One member's stalls: the children that stall, and the children a failed attempt names.

    A workspace whose own summary reads ``MOVING`` still shows the lane whose fix was
    missed, edited or is past its deadline: a reader is looking for what is stuck, and a
    verdict never speaks for the row under it.
    """
    missed: dict = {}
    for item in document.interventions:
        if _missed(item):
            for scope in item.on_scopes:
                missed.setdefault(scope, item)

    def shown(row):
        base = {**asdict(row), 'workspace': name}
        attempt = missed.get(row.scope)
        if row.state not in STALLED_STATES and attempt is not None:
            # The row reads as its own state; what put it here is the attempt that missed.
            base['action'] = short(f'{attempt.state} \u00b7 {attempt.still or attempt.do}',
                                   _ERROR_LIMIT)
        return base

    rows = [shown(row) for row in document.children
            if row.state in STALLED_STATES or row.scope in missed]
    summary = document.summary
    if not rows and (summary.state in STALLED_STATES or summary.scope in missed):
        rows.append(shown(summary))
    return rows


def _stall_rank(state) -> int:
    """Where one row's state sorts among the stalls: a stall word first, an attempt's last."""
    return STALLED_STATES.index(state) if state in STALLED_STATES else len(STALLED_STATES)


def _combine(members, documents, errors, pieces, *, viewer, windows, end, read_s,
             owners=None) -> Portfolio:
    seen: dict = {}
    watched: dict = {}
    for member in members:
        document = documents.get(member.name)
        for ask in document.asks if document else ():
            key = _ask_key(ask)
            # Only the ask's own lead moves it. A role merely told about one is counted
            # as watching it, never owed it, however many boards named it too.
            if leads(ask, document.viewer):
                # The workspace whose repository holds the board owns a shared ask.
                home = bool(member.repo) and f'github.com/{member.repo}/'.casefold() in (
                    ask.receipt or '').casefold()
                if key not in seen:
                    seen[key] = member.name, ask, home
                else:
                    # The same obligation read on another board is still one ask: it keeps
                    # the earliest deadline it was given and every role either board named.
                    name, first, held = seen[key]
                    # The home board's copy leads, its receipt the one shown.
                    seen[key] = (member.name, _merge_asks(ask, first, end), True) \
                        if home and not held else (name, _merge_asks(first, ask, end), held)
            elif watches(ask, document.viewer):
                watched.setdefault(key, member.name)
    asks = []
    for name, ask, _ in sorted(seen.values(), key=lambda item: (
            item[1].deadline or '~', item[1].since or '~', item[0], item[1].ref)):
        row = {**asdict(ask), 'workspace': name}
        if not row['id']:
            del row['id']
        asks.append(row)
    asked = [name for name, _, _ in seen.values()]

    rows, stalls, unread, gaps, merged = [], [], [], [], {}
    interventions, interventions_unread = [], []
    obligations, tool_faults, tooling_unverified = {}, [], []
    for member in members:
        name = member.name
        document = documents.get(name)
        if document is None:
            interventions_unread.append(name)
            unread.append(f'{name}: unread: {errors[name]}')
            rows.append(PortfolioWorkspaceRow(
                workspace=name, repo=member.repo, status='unread', verdict='UNREAD',
                pieces_active=pieces.get(name, 0), error=errors[name], board=member.board,
                boards_unread=None))
            continue
        summary = document.summary
        stalled = _stalled_rows(name, document)
        stalls += stalled
        interventions += [{**asdict(item), 'workspace': name} for item in document.interventions]
        if not acting_known(document.boards_unread, document.gaps):
            interventions_unread.append(name)
        if phrase := boards_unread_text(document):
            # A board nobody read can hold asks, so the column says so rather than zero.
            gaps.append(f'{name}: inbox {phrase}: its asks are a floor, not none')
        merged[name] = tuple((w.merged_product, w.partial) for w in summary.windows)
        # One row per wait per workspace: the same wait read by two workspaces is each
        # one's own reading, and a wait one workspace reported twice is one row.
        for item in document.obligations:
            obligations.setdefault((name, item.id), {**asdict(item), 'workspace': name})
        if document.host_tooling == 'failed':
            tool_faults.append(name)
        elif document.host_tooling == 'unknown':
            tooling_unverified.append(name)
        widest = summary.windows[-1]
        rows.append(PortfolioWorkspaceRow(
            workspace=name, repo=member.repo, status='ok', verdict=summary.state,
            merged_product=widest.merged_product, merged_records=widest.merged_records,
            open_prs=summary.open_prs, asks_for_viewer=asked.count(name), stalls=len(stalled),
            pieces_active=pieces.get(name, 0), board=member.board,
            boards_unread=document.boards_unread,
            tasks_done=summary.progress.done if summary.progress else None,
            tasks_total=summary.progress.total if summary.progress else None))
        gaps += [f'{name}: {gap}' for gap in document.gaps]
    # A stale pin explains what follows it, so the bounded list never folds it away.
    gaps.sort(key=lambda gap: CATALOGUE_SKEW not in gap)
    stalls.sort(key=lambda r: (r['action'] != NO_ACTION, _stall_rank(r['state']),
                               r['workspace'], r['scope']))
    interventions.sort(key=intervention_order)
    inboxes_unread = sum(row.boards_unread != 0 for row in rows)
    complete = not inboxes_unread and not _floor(rows, merged)
    return Portfolio(PortfolioDocument(
        as_of=end.isoformat(), read_s=read_s, windows=windows, viewer=viewer, complete=complete,
        workspaces=tuple(rows), asks=tuple(asks), stalls=tuple(stalls),
        gaps=(*unread, *gaps), inboxes_unread=inboxes_unread, watching=len(watched),
        interventions=tuple(interventions),
        interventions_unread=tuple(interventions_unread),
        bottlenecks=_bottlenecks(members, documents, owners or {}),
        obligations=tuple(sorted(obligations.values(), key=obligation_order)),
        tool_faults=tuple(tool_faults), tooling_unverified=tuple(tooling_unverified)), merged,
        _bases(members, documents, owners or {}, end))


def _floor(rows, merged) -> bool:
    """Whether the output counts are only lower bounds: a workspace or a window unread."""
    return any(row.status != 'ok' for row in rows) or any(
        low for counts in merged.values() for _, low in counts)


def portfolio_json(document: PortfolioDocument, *, full: bool = False) -> str:
    """The document as emitted: under 100 KB with exact ``omitted`` counts, unless ``full``."""
    if full:
        return document.to_json(sys.maxsize)
    listed = tuple(short(gap, _ERROR_LIMIT) for gap in document.gaps[:GAP_ROWS])
    dropped = len(document.gaps) - len(listed)
    omitted = {**document.omitted, 'gaps': dropped} if dropped else document.omitted
    return replace(document, gaps=listed, omitted=omitted).to_json()


def _drag_facts(row: dict, *, compact: bool = False) -> str:
    """``alpha alpha/T-1 dispatch 8h9m eligible, budget 2h0m``: a handoff over its budget, its
    eligible time said only where it was proven. ``compact`` leaves the budget to the row."""
    drag = row['drag']
    measured = (f'{age_text(drag["eligible_s"])} eligible'
                + (f' of {age_text(drag["gross_s"])}' if drag['eligible_s'] != drag['gross_s'] else '')
                if drag['eligible_s'] is not None
                else f'{age_text(drag["gross_s"])} gross, attribution unknown')
    facts = f'{row["workspace"]} {drag["task"].removeprefix("task:")} {drag["stage"]} {measured}'
    return facts if compact else f'{facts}, budget {age_text(drag["budget_s"])}'


def _drag_summary(rows: list[dict]) -> str:
    """``2 open / 1 recent · worst open: …``, then how many more open ones are folded."""
    ended = [row for row in rows if row['drag']['closed_at']]
    opening = [row for row in rows if not row['drag']['closed_at']]
    more = f' \u00b7 +{len(opening) - 1} more open' if len(opening) > 1 else ''
    head = f'{len(opening)} open / {len(ended)} recent \u00b7 {"worst open" if opening else "latest"}: '
    room = WIDTH - len(f'  {"DRAG":<8} ') - len(head) - len(more)
    return head + short(_drag_facts((opening or ended)[0], compact=True), room) + more


def _bottleneck_line(row: dict) -> str:
    """One listed bottleneck as the row it prints under: its kind, workspace and what waits."""
    if row['kind'] == 'drag':
        quiet = ' \u00b7 quiet: handoff ended' if not row['loud'] and row.get('quiet_reason') else \
            ' \u00b7 provisional' if row.get('provisional') else ''
        return f'  {"DRAG":<8} {_drag_facts(row)}{quiet}'
    facts = [f'{row["held"]} {_HELD.get(row["kind"], "held")}']
    if row['kind'] in ('card', 'serial') and row.get('frees_now'):
        facts.append(f'{len(row["frees_now"])} free at once')
    if row.get('joint_gate'):
        facts.append('joint gate')
    if row.get('steps', 0) > 1:
        facts.append(f'{row["steps"]} in a row')
    age = row.get('head_age_s')
    if age is not None:
        # A base stands red, a card at the state it reached; a kind with neither just waits.
        state = row.get('head_state') or ''
        stood = 'red' if row['kind'] == 'base' else (f'head {state}' if state else '')
        facts.append(f'{stood} {_AT_LEAST}{age_text(age)}'.lstrip())
    if row.get('provisional'):
        facts.append('provisional')
    if not row.get('loud') and row.get('quiet_reason'):
        facts.append(f'quiet: {row["quiet_reason"]}')
    return f'  {row["kind"].upper():<8} {row["workspace"]} \u00b7 {row["subject"]} \u00b7 ' \
           + ' \u00b7 '.join(facts)


def _bottleneck_summary(document: PortfolioDocument, unread) -> str:
    """The bottlenecks counted per workspace, then the worst one work queues behind."""
    rows = sorted(document.bottlenecks, key=bottleneck_order)
    counts = Counter(row['workspace'] for row in rows)
    order = dict.fromkeys([row.workspace for row in document.workspaces] + list(counts))
    counted = [(name, counts[name]) for name in order if counts[name]]
    parts = [f'{name} {count}' for name, count in counted[:_WORKSPACES_SHOWN]]
    if len(counted) > _WORKSPACES_SHOWN:
        parts.append(f'+{len(counted) - _WORKSPACES_SHOWN} more')
    floor = _AT_LEAST if unread else ''
    # A workspace nobody read can hold any number of them, so this count is a floor too.
    parts.insert(0, f'{floor}{len(rows)} total')
    if unread:
        parts.append(f'unread ({plural(len(unread), "workspace")})')
    line = 'Bottlenecks  ' + ' \u00b7 '.join(parts)
    if not rows:
        return line
    ranked = [row for row in rows if row['kind'] != 'drag']
    if drags := [row for row in rows if row['kind'] == 'drag']:
        opened = sum(1 for row in drags if not row['drag']['closed_at'])
        line += f' \u00b7 drag {opened} open / {len(drags) - opened} recent'
    if not ranked:
        return line
    worst = ranked[0]
    tail = f', {worst["held"]} {_HELD_SHORT.get(worst["kind"], "held")}'
    room = WIDTH - len(line) - len(' \u00b7 worst: ') - len(worst['workspace']) - len(tail) - 1
    subject = short(worst['subject'], max(12, room))
    return f'{line} \u00b7 worst: {worst["workspace"]} {subject}{tail}'


def _base_head(row: dict) -> str:
    """One red base as ``repo branch ≥how long``; an unread observation time says nothing."""
    age = f' {_AT_LEAST}{age_text(row["red_age_s"])}' if row['red_age_s'] is not None else ''
    return f'{row["repo"]} {row["branch"]}{age}'


def _bases_line(rows, unread) -> str:
    """The portfolio's base CI as one line: the red heads first, then what nobody read.

    ``unread`` names the workspaces whose base CI was never read, so while it names any,
    neither a green nor a zero here is the whole truth.
    """
    if not rows and not unread:
        return ''
    red = [row for row in rows if row['state'] == 'FAILURE']
    parts = [f'{len(red)} red: ' + ', '.join(_base_head(row) for row in red[:2])] if red else []
    for state, said in (('PENDING', 'pending'), (None, 'unread')):
        count = sum(row['state'] == state for row in rows)
        if count:
            parts.append(f'{count} {said}')
    green = sum(row['state'] == 'SUCCESS' for row in rows)
    if green:
        # Only a whole read says all green; beside a red, a pending or an unread one it is
        # just a count, and never a claim about the branches nobody looked at.
        parts.append(f'all green ({green})' if not parts and not unread else f'{green} green')
    if unread:
        parts.append(f'unread ({plural(len(unread), "workspace")})')
    return 'Base CI   ' + ' \u00b7 '.join(parts or ['unread'])


def _tooling_line(document: PortfolioDocument) -> str:
    """The member hosts whose worker tooling is not usable, and whose was never proven.

    Reachability is not read here: a host in this line may be perfectly reachable and
    running, so the line is never ``all healthy`` and never silent about a fault it was
    told. ``''`` when no member reported either, so an absent line can only mean no
    workspace's document carried a readiness answer.
    """
    faults, unverified = list(document.tool_faults), list(document.tooling_unverified)
    if not faults and not unverified:
        return ''
    parts = [f'FAULT {_named_workspaces(faults)}'] if faults else []
    if unverified:
        parts.append(f'unverified {_named_workspaces(unverified)}')
    return 'Tooling   ' + ' \u00b7 '.join(parts)


def _named_workspaces(names, limit=3) -> str:
    """``acme, astro`` — the first few, and a count of the rest, so one line stays one line."""
    shown = ', '.join(names[:limit])
    return shown if len(names) <= limit else f'{shown} +{len(names) - limit}'


def _verdict(document: PortfolioDocument) -> str:
    """An ask first, then movement seen; only a whole read proves neither."""
    if document.asks:
        return 'NEEDS YOU'
    if any(row.verdict == 'MOVING' for row in document.workspaces):
        return 'MOVING'
    if not document.complete:
        return 'UNKNOWN'
    return document.stalls[0]['state'] if document.stalls else 'QUIET'


def render_portfolio(portfolio: Portfolio, *, full: bool = False) -> str:
    """The human read: at most :data:`HEIGHT` lines of :data:`WIDTH` unless ``full``."""
    document, merged = portfolio.document, portfolio.merged
    rows, windows = document.workspaces, document.windows
    bound = _AT_LEAST if _floor(rows, merged) else ''
    # An inbox nobody read can hold asks and stalls, so those are floors too.
    asked = '' if document.complete else _AT_LEAST
    watching = f' \u00b7 watching {asked}{document.watching}' if document.watching else ''
    at = datetime.fromisoformat(document.as_of).astimezone(timezone.utc)
    header = [f'portfolio \u00b7 {_verdict(document)} \u00b7 as of {at:%d %b %H:%MZ} \u00b7 '
              f'read in {age_text(document.read_s)} \u00b7 {" / ".join(windows)}']
    totals = ' / '.join(f'{bound}{sum(counts[i][0] for counts in merged.values())}'
                        for i in range(len(windows)))
    unread = sum(row.status != 'ok' for row in rows)
    pieces = sum(row.pieces_active for row in rows)
    counted = [row for row in rows if row.tasks_total is not None]
    progress = (f' \u00b7 done {sum(r.tasks_done for r in counted)}/'
                f'{sum(r.tasks_total for r in counted)}' if counted else '')
    header.append(f'merged {totals} \u00b7 records {bound}{sum(r.merged_records for r in rows)} \u00b7 '
                  f'open {bound}{sum(r.open_prs for r in rows)} \u00b7 asks {asked}{len(document.asks)}'
                  f' \u00b7 stalls {asked}{len(document.stalls)}{watching}'
                  + progress
                  + (f' \u00b7 pieces {pieces}' if pieces else '')
                  + (f' \u00b7 {unread} unread' if unread else ''))
    unseen = document.interventions_unread
    header.append('Interventions ' + interventions_text(
        document.interventions,
        f'unread ({plural(len(unseen), "workspace")})' if unseen else '', zeros=False))
    # A workspace nobody read can hold bottlenecks, so its count is never a zero here.
    blind = [row.workspace for row in rows if row.status != 'ok']
    header.append(_bottleneck_summary(document, blind))
    if bases := _bases_line(portfolio.bases, blind):
        header.append(bases)
    if tooling := _tooling_line(document):
        header.append(tooling)

    if document.asks:
        title = f'NEEDS YOU  {asked}{plural(len(document.asks), "ask")}'
    elif document.inboxes_unread:
        title = f'NEEDS YOU  unread \u00b7 {_AT_LEAST}0 asks'
    elif not document.complete:
        title = f'NEEDS YOU  {_AT_LEAST}0 asks \u00b7 some sources unread'
    else:
        title = 'NEEDS YOU  nothing'
    # Told, never owed: a watcher's asks are named here and never counted above.
    title += watching
    # Each part is clipped on its own, so a long action cannot push the subject off the line.
    asks = ['  ' + ' \u00b7 '.join((a['workspace'], a['scope'] or _DASH, short(a['action'], 44),
                                  short(a['subject'], 28), age_text(a['age_s'])))
            for a in document.asks]
    stalls = [f'  {s["state"]:<9} {s["workspace"]} \u00b7 {s["scope"]}'
              + (f' \u00b7 {s["action"]}' if s['action'] else '') for s in document.stalls]
    gaps = [f'  {gap}' for gap in document.gaps]
    ordered = sorted(document.bottlenecks, key=bottleneck_order)
    bottlenecks = [_bottleneck_line(row) for row in ordered if row['kind'] != 'drag']
    # The handoffs over budget read as one line of the section, first so a fold keeps it, and
    # so no new section or verdict; ``--full`` lists every one beneath the rest.
    if drags := [row for row in ordered if row['kind'] == 'drag']:
        bottlenecks.insert(0, f'  {"DRAG":<8} {_drag_summary(drags)}')
        if full:
            bottlenecks.extend(_bottleneck_line(row) for row in drags)
    heading = _STILL_MOVING if any(row['kind'] != 'drag' for row in ordered) else 'BOTTLENECKS'
    # The waits one workspace holds on another, loudest and widest first, each naming the
    # workspace it was read in: a cross-scope wait is what a reader of the whole Hub is
    # here for, and one workspace's own reading is never counted twice.
    listed = sorted(document.obligations, key=obligation_order)
    obligations = [obligation_line(row) for row in listed]
    # Its count is a floor whenever the read was not whole: a workspace nobody read can
    # hold a wait on any scope, so nothing here is proved to be all of them.
    waits = 'OBLIGATIONS  ' + obligation_head(
        [row for row in listed if row['loud']],
        [row for row in listed if not row['loud']], floor=asked)

    table = ['WORKSPACES',
             f'  {"STATE":<9}  {"WORKSPACE":<22} {"MERGED " + windows[0]:>10}'
             + ''.join(f' {w:>5}' for w in windows[1:]) + f'  {"OPEN":>5} {"ASKS":>6} {"STALLS":>6}']
    for row in rows:
        counts = merged.get(row.workspace)
        cells = [(_AT_LEAST if low else '') + str(n) for n, low in counts] if counts \
            else [_DASH] * len(windows)
        low = _AT_LEAST if counts and counts[-1][1] else ''
        tail = [f'{low}{v}' if counts else _DASH
                for v in (row.open_prs, row.asks_for_viewer, row.stalls)]
        # A workspace whose board was not read says so, and is never counted as no asks.
        asks_cell = _INBOX if counts and row.boards_unread != 0 else tail[1]
        stale_pin = any(gap.startswith(f'{row.workspace}: PROVISIONAL {CATALOGUE_SKEW}:')
                        for gap in document.gaps)
        table.append(f'  {row.verdict:<9}  {row.workspace:<22} {cells[0]:>10}'
                     + ''.join(f' {c:>5}' for c in cells[1:])
                     + f'  {tail[0]:>5} {asks_cell:>6} {tail[2]:>6}'
                     + ('  PROVISIONAL' if stale_pin else '')
                     + (f'  done {row.tasks_done}/{row.tasks_total}' if row.tasks_total is not None else '')
                     + (f'  pieces {row.pieces_active}' if row.pieces_active else ''))
        if row.error:
            table.append(f'      unread: {row.error}')

    limits = {'asks': 8, 'stalls': 8, 'gaps': 6, 'bottlenecks': 6, 'obligations': 6}

    def section(heading, items, key):
        shown = items if full else items[:limits[key]]
        more = [f'  +{len(items) - len(shown)} more (--full)'] if len(items) > len(shown) else []
        return [heading, *shown, *more] if items or key == 'asks' else []

    def compose():
        return [*header, *section(title, asks, 'asks'), *table,
                *section(waits, obligations, 'obligations'),
                *section(heading, bottlenecks, 'bottlenecks'),
                *section('STALLS', stalls, 'stalls'), *section('GAPS', gaps, 'gaps')]

    # Folding takes the longest section first, but never the loud waits one workspace holds
    # on another while any other section can still give a line up: those, which the listing
    # already puts first, are the last rows the page folds, and the quieter ones go before them.
    floors = {key: 1 for key in limits}
    floors['obligations'] = min(limits['obligations'], sum(1 for row in listed if row['loud']))
    lines = compose()
    while not full and len(lines) > HEIGHT and any(limits.values()):
        room = [key for key in limits if limits[key] > floors[key]] or [
            key for key in limits if limits[key]]
        limits[max(room, key=lambda key: (limits[key], key != 'obligations'))] -= 1
        lines = compose()
    if not full and len(lines) > HEIGHT:
        lines = [*lines[:HEIGHT - 1], f'+{len(lines) - HEIGHT + 1} lines (--full)']
    return '\n'.join((line if len(line) <= WIDTH else line[:WIDTH - 1] + '\u2026').rstrip()
                     for line in lines)
