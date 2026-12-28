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
* A member that cannot be synced, loaded or read is an ``unread`` row carrying why,
  and every total it could change reads as a lower bound.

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
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime, timezone
import fcntl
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

from .git import git_result, git_show
from .pulse import duration
from .pulse_events import (NO_ACTION, STALLED_STATES, PortfolioDocument, PortfolioWorkspaceRow,
                           UnknownViewer, age_text, intervention_urgency, short)
from .pulse_render import boards_unread_text, leads, plural, watches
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
    """The emitted document, each read workspace's ``merged_product`` per window as
    ``(count, is_lower_bound)``, narrowest first, which the render tabulates, the phrase
    each workspace's ask column must carry while its board is unread, and how many asks
    name the viewer a watcher rather than the lead who moves them."""

    document: PortfolioDocument
    merged: dict
    inbox: dict
    watching: int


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


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(['git', *args], cwd=cwd, text=True, capture_output=True, check=False,
                          timeout=600, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0',
                                            'GIT_LFS_SKIP_SMUDGE': '1'})
    if done.returncode:
        raise RuntimeError(f'git {args[0]}: {done.stderr.strip() or done.returncode}')
    return done.stdout


def sync_checkout(repo: str, *, cache: Path, url: str | None = None) -> Path:
    """The managed checkout of ``repo`` at its remote default branch's current commit."""
    url = url or f'https://github.com/{repo}.git'
    path = cache / repo.casefold()
    if not (path / '.git').is_dir():
        fresh = path.with_name(path.name + '.partial')
        shutil.rmtree(fresh, ignore_errors=True)
        fresh.parent.mkdir(parents=True, exist_ok=True)
        _git(cache, 'clone', '--quiet', '--no-checkout', '--single-branch', '--no-tags',
             '--filter=blob:limit=256k', *(f'--config={item}' for item in _CLONE_CONFIG), url,
             str(fresh))
        shutil.rmtree(path, ignore_errors=True)
        fresh.rename(path)
    (path / '.git' / 'info').mkdir(exist_ok=True)
    (path / '.git' / 'info' / 'sparse-checkout').write_text(_SPARSE, encoding='utf-8')
    _git(path, 'remote', 'set-url', 'origin', url)
    head = re.search(r'^ref: refs/heads/(\S+)\tHEAD$',
                     _git(path, 'ls-remote', '--symref', 'origin', 'HEAD'), re.MULTILINE)
    if not head:
        raise RuntimeError(f'{repo}: the remote names no default branch')
    branch = head[1]
    _git(path, 'remote', 'set-branches', 'origin', branch)
    _git(path, 'fetch', '--quiet', '--prune', '--no-tags', 'origin')
    _git(path, 'remote', 'set-head', 'origin', branch)
    _git(path, 'checkout', '--quiet', '--force', '--detach', f'refs/remotes/origin/{branch}')
    _git(path, 'clean', '--quiet', '-ffdx')
    return path


@contextlib.contextmanager
def _locked(cache: Path):
    """One portfolio read at a time resets the shared checkouts."""
    cache.mkdir(parents=True, exist_ok=True)
    with open(cache / 'lock', 'w', encoding='utf-8') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


class _SharedReads:
    """One GET per path across every member read; a failure is shared like an answer."""

    def __init__(self, read):
        self.read = read
        self._memo: dict[str, Future] = {}
        self._lock = threading.Lock()
        reader = read.func if isinstance(read, partial) else read
        self.batched = getattr_static(reader, 'batched', None)

    def get(self, path: str):
        with self._lock:
            future = self._memo.get(path)
            owner = future is None
            if owner:
                future = self._memo[path] = Future()
        if owner:
            try:
                future.set_result(self.read(path))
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
    with _locked(cache):
        return _read(checkout=partial(sync_checkout, cache=cache), **arguments)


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
                    windows=windows, end=end, read_s=round(monotonic() - started, 1))


def _ask_key(ask):
    """One obligation's own identity: its whole topic, never ``(ref, lead)``.

    ``id`` is the full ``LOOP:`` topic (``astrid-dev#125:R1.4``), so nine obligations on
    one pull request stay nine; ``ref`` is only what they concern and ``lead`` only who
    moves them, and collapsing on either would read them as one. A post that carried no
    id at all is identified by everything else it declared.
    """
    ident = str(getattr(ask, 'id', '') or '')
    if ident:
        return ('topic', ident)
    return ('post',) + tuple(str(getattr(ask, name, '') or '') for name in
                             ('receipt', 'ref', 'scope', 'subject', 'action'))


def _merge_asks(first, ask):
    """Two boards' readings of one obligation: the earliest deadline, and every role named.

    Merging can only make an obligation read more urgent or reach more roles: the earlier
    deadline wins whichever board posted it, and no watcher a board named is dropped.
    """
    owners = tuple(dict.fromkeys((*first.owners, *ask.owners)))
    lead = first.lead or ask.lead
    return replace(first, owners=owners, lead=lead,
                   watchers=tuple(owner for owner in owners if owner != lead),
                   deadline=_earliest(first.deadline, ask.deadline),
                   since=_earliest(first.since, ask.since))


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


def _combine(members, documents, errors, pieces, *, viewer, windows, end, read_s) -> Portfolio:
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
                    seen[key] = (member.name if home and not held else name,
                                 _merge_asks(first, ask), held or home)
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

    rows, stalls, unread, gaps, merged, inbox = [], [], [], [], {}, {}
    for member in members:
        name = member.name
        document = documents.get(name)
        if document is None:
            unread.append(f'{name}: unread: {errors[name]}')
            rows.append(PortfolioWorkspaceRow(
                workspace=name, repo=member.repo, status='unread', verdict='UNREAD',
                pieces_active=pieces.get(name, 0), error=errors[name], board=member.board))
            continue
        summary = document.summary
        stalled = _stalled_rows(name, document)
        stalls += stalled
        if phrase := boards_unread_text(document):
            # A board nobody read can hold asks, so the column says so rather than zero.
            inbox[name] = phrase
            gaps.append(f'{name}: inbox {phrase}: its asks are a floor, not none')
        merged[name] = tuple((w.merged_product, w.partial) for w in summary.windows)
        widest = summary.windows[-1]
        rows.append(PortfolioWorkspaceRow(
            workspace=name, repo=member.repo, status='ok', verdict=summary.state,
            merged_product=widest.merged_product, merged_records=widest.merged_records,
            open_prs=summary.open_prs, asks_for_viewer=asked.count(name), stalls=len(stalled),
            pieces_active=pieces.get(name, 0), board=member.board))
        gaps += [f'{name}: {gap}' for gap in document.gaps]
    stalls.sort(key=lambda r: (r['action'] != NO_ACTION, _stall_rank(r['state']),
                               r['workspace'], r['scope']))
    complete = not errors and not any(low for counts in merged.values() for _, low in counts)
    return Portfolio(PortfolioDocument(
        as_of=end.isoformat(), read_s=read_s, windows=windows, viewer=viewer, complete=complete,
        workspaces=tuple(rows), asks=tuple(asks), stalls=tuple(stalls),
        gaps=(*unread, *gaps)), merged, inbox, len(watched))


def portfolio_json(document: PortfolioDocument, *, full: bool = False) -> str:
    """The document as emitted: under 100 KB with exact ``omitted`` counts, unless ``full``."""
    if full:
        return document.to_json(sys.maxsize)
    listed = tuple(short(gap, _ERROR_LIMIT) for gap in document.gaps[:GAP_ROWS])
    dropped = len(document.gaps) - len(listed)
    omitted = {**document.omitted, 'gaps': dropped} if dropped else document.omitted
    return replace(document, gaps=listed, omitted=omitted).to_json()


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
    bound = '' if document.complete else _AT_LEAST
    # An inbox nobody read can hold asks, so the ask figures are a floor too.
    asked = _AT_LEAST if bound or portfolio.inbox else ''
    at = datetime.fromisoformat(document.as_of).astimezone(timezone.utc)
    header = [f'portfolio \u00b7 {_verdict(document)} \u00b7 as of {at:%d %b %H:%MZ} \u00b7 '
              f'read in {age_text(document.read_s)} \u00b7 {" / ".join(windows)}']
    totals = ' / '.join(f'{bound}{sum(counts[i][0] for counts in merged.values())}'
                        for i in range(len(windows)))
    unread = sum(row.status != 'ok' for row in rows)
    pieces = sum(row.pieces_active for row in rows)
    header.append(f'merged {totals} \u00b7 records {bound}{sum(r.merged_records for r in rows)} \u00b7 '
                  f'open {bound}{sum(r.open_prs for r in rows)} \u00b7 asks {asked}{len(document.asks)}'
                  f' \u00b7 stalls {bound}{len(document.stalls)}'
                  + (f' \u00b7 watching {portfolio.watching}' if portfolio.watching else '')
                  + (f' \u00b7 pieces {pieces}' if pieces else '')
                  + (f' \u00b7 {unread} unread' if unread else ''))

    title = f'NEEDS YOU  {asked}{plural(len(document.asks), "ask")}' if document.asks else (
        'NEEDS YOU  nothing' + ('' if document.complete else ' read; some sources unread'))
    if portfolio.watching:
        # Told, never owed: a watcher's asks are named here and never counted above.
        title += f' \u00b7 watching {portfolio.watching}'
    # Each part is clipped on its own, so a long action cannot push the subject off the line.
    asks = ['  ' + ' \u00b7 '.join((a['workspace'], a['scope'] or _DASH, short(a['action'], 44),
                                  short(a['subject'], 28), age_text(a['age_s'])))
            for a in document.asks]
    stalls = [f'  {s["state"]:<9} {s["workspace"]} \u00b7 {s["scope"]}'
              + (f' \u00b7 {s["action"]}' if s['action'] else '') for s in document.stalls]
    gaps = [f'  {gap}' for gap in document.gaps]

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
        asks_cell = _INBOX if row.workspace in portfolio.inbox else tail[1]
        table.append(f'  {row.verdict:<9}  {row.workspace:<22} {cells[0]:>10}'
                     + ''.join(f' {c:>5}' for c in cells[1:])
                     + f'  {tail[0]:>5} {asks_cell:>6} {tail[2]:>6}'
                     + (f'  pieces {row.pieces_active}' if row.pieces_active else ''))
        if row.error:
            table.append(f'      unread: {row.error}')

    limits = {'asks': 8, 'stalls': 8, 'gaps': 6}

    def section(heading, items, key):
        shown = items if full else items[:limits[key]]
        more = [f'  +{len(items) - len(shown)} more (--full)'] if len(items) > len(shown) else []
        return [heading, *shown, *more] if items or key == 'asks' else []

    def compose():
        return [*header, *section(title, asks, 'asks'), *table,
                *section('STALLS', stalls, 'stalls'), *section('GAPS', gaps, 'gaps')]

    lines = compose()
    while not full and len(lines) > HEIGHT and any(limits.values()):
        limits[max(limits, key=limits.get)] -= 1
        lines = compose()
    if not full and len(lines) > HEIGHT:
        lines = [*lines[:HEIGHT - 1], f'+{len(lines) - HEIGHT + 1} lines (--full)']
    return '\n'.join((line if len(line) <= WIDTH else line[:WIDTH - 1] + '\u2026').rstrip()
                     for line in lines)
