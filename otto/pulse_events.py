"""Board, tick and task signals behind ``otto pulse``, and the ``otto.pulse/2`` document.

The types here are the contract between the reader that fills them and the
renderer that reads their JSON. ``tests/fixtures/pulse_v2_sample.json`` is a
sample of each zoom and round-trips through :class:`PulseV2`. ``otto pulse``
reads through :func:`collect_pulse_events`; :func:`otto.pulse.build_pulse`
projects one read into every window.

Document rules:

* Instants are ISO-8601 with an offset; ages are whole seconds at
  ``generated_at``. ``None`` is unread or unknown, never ``0``.
* ``windows`` names the columns, narrowest first, each ending at
  ``generated_at``; every row's ``windows`` follows that order. An
  ``active=False`` row moved nothing in any of them and carries none.
* An emitted workspace document stays under 100 KB: emit :meth:`PulseV2.to_json`.
  The object, and so a render of it, stays whole; only the emitted copy is
  trimmed, a gap counting what it dropped. No count and no scope row is lost.
* A change, open pull request, card or signal is stored once, in its top-level
  table; rows refer to changes and cards by ``id``. ``changes`` holds the merges of the widest
  window, newest first; ``open_prs`` the pull requests open at
  ``generated_at``, oldest first. Both use :data:`CHANGE_ROW_KEYS`; an open row
  adds ``note``, why it is still open (empty when nothing is known).
* A change counts once, for its owner. A change row's ``owner`` is the lane, else
  the project, whose counts include it; ``None`` is unplaced. A scope that landed
  another owner's change lists its id in ``landed_for_others`` and does not count it.
* ``summary`` is the document scope's own row. ``children``: for a workspace or
  release, its lane rows (``parent`` the release), then projects no lane carries
  (``parent`` ``None``), then, in a workspace, one ``unplaced`` row when anything
  is unplaced. For a lane, its projects, then one row per other owner's project it
  landed work for, whose ``parent`` is not this lane and which counts only that
  work. A project or task has no children: its rows are its cards.
* Children need not sum to ``summary``: a lead's wakes belong to no child, and a
  lane's work for others is not in the lane's own counts.
* ``cards`` holds every card that is in progress or has a checkpoint in the
  document, and at project and task zoom every card. A row's ``card_ids`` are the
  ones it covers, owned as changes are, so a reader opens any row down to its
  cards without another read.
* ``checkpoints`` holds one row per card transition, oldest first; a card's
  latest row other than ``ticked`` carries its evidence and verdict.
* ``asks`` holds every open ask of any role, most urgent first. An ask naming
  ``viewer`` among its ``owners`` needs the viewer; the rest wait on their owners.
  ``owners`` are role names as posted, the owner's handle reading ``owner``.
  ``lead`` is the first named owner, who moves the ask, and ``watchers`` the
  others, who are told; both are read off ``owners`` when a reader leaves them out.
* An open pull request's ``review_state`` is one of :data:`REVIEW_STATES`, the
  empty string until a reader can record one, and a row's ``jammed_by`` the change
  ``id`` holding it ``JAMMED``.
* ``started_known`` is ``False`` when card starts were not observed for every
  project the document covers, so its summary's ``cards_started`` is a lower bound;
  ``omitted`` counts the rows :meth:`PulseV2.to_json` dropped, per table.
* An ``otto.pulse.portfolio/1`` document (:class:`PortfolioDocument`) is one row per
  workspace read, plus the viewer's asks and the stalls across them.
* ``workspace`` names the workspace on the document and on every signal row, so a
  hub merging documents can tell them apart. An ask's ``id``, else its ``receipt``,
  identifies it across reads. An empty ``workspace`` or ``id`` is omitted.
* ``interventions`` holds one row per stall loop, the latest attempt: what was
  done about a stall and whether the proof it named has come true. An
  ``INTERVENTION`` post is never heard from its author's scope, so it cannot
  make a silent scope look alive. A row's ``action`` is what is recorded about it
  and ``action_ids`` the interventions on it or, under it, not working.
* ``boards_unread`` counts the declared boards not read whole; ``None`` is that no
  board was read at all.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from typing import NamedTuple

from .core.task_text import LocatedError, read_task_rows
from .git import git_result
from .surfaces import STEPS, Change, instant
from .task_events import (REF_PREFIX, REVIEWED, TaskEventError, TaskEventStore, is_complete,
                          project_task_states, workspace_remote)

PULSE_SCHEMA_V2 = 'otto.pulse/2'
#: The cross-workspace document: one row per workspace, plus its asks and stalls.
PORTFOLIO_SCHEMA = 'otto.pulse.portfolio/1'
#: An emitted ``otto.pulse/2`` or ``otto.pulse.portfolio/1`` document stays under
#: this many bytes.
SIZE_LIMIT = 100_000
#: The default columns, narrowest first.
WINDOWS = ('1h', '3h', '24h')
#: Whose asks read ``NEEDS YOU`` unless a reader names another role.
DEFAULT_VIEWER = 'owner'
#: A row's one-word reading. ``NEEDS YOU`` (an ask of the viewer holds its work)
#: outranks the rest; ``IDLE`` was heard from but merged nothing lately;
#: ``SILENT`` has not been heard from.
STATES = ('NEEDS YOU', 'JAMMED', 'MOVING', 'SILENT', 'DARK', 'SPINNING', 'GATED', 'QUIET',
          'IDLE', 'DRY', 'UNKNOWN')
SCOPE_KINDS = ('workspace', 'release', 'lane', 'project', 'task', 'unplaced')
CHECKPOINT_STATES = ('started', 'landed', 'reviewed', 'ticked')
#: Where a card stands now; ``in_progress`` is started and neither landed nor reviewed.
CARD_STATES = ('todo', 'in_progress', 'landed', 'reviewed')
VERDICTS = ('ACCEPT', 'HOLD')
INTERVENTION_TYPE = 'INTERVENTION'
PROOF_KINDS = ('pr', 'card')
INTERVENTION_STATES = ('ACTING', 'MISSED', 'WORKED', 'UNKNOWN')
#: ``acted`` proves the launch, ``asked`` an open routed request; ``reported`` neither.
INTERVENTION_LABELS = ('acted', 'reported', 'asked')
#: Clock skew a deadline is forgiven before it reads ``LATE``.
LATE_GRACE = timedelta(minutes=2)
#: How long before its post a launch receipt may be dated.
LAUNCH_GRACE = timedelta(hours=1)
#: The GitHub reads proofs, launch receipts and carried loops may spend.
INTERVENTION_READS = 20
#: How long a ``WORKED`` intervention stays on the compact layout.
WORKED_SHOWN = timedelta(hours=3)
#: Row states that are a stall with or without anyone acting on them.
STALLED_STATES = ('JAMMED', 'SILENT', 'DARK', 'SPINNING')
NO_ACTION = 'NO RECORDED ACTION'
ACTION_UNKNOWN = 'acting: unknown'
#: A serialised :class:`Change` (every field a reader shows) plus its ``owner``.
CHANGE_ROW_KEYS = ('id', 'pr_number', 'title', 'url', 'step', 'at', 'scope', 'owner', 'role',
                   'branch', 'base', 'release', 'author', 'merger', 'draft', 'promoted',
                   'attribution_basis')


@dataclass(frozen=True)
class AskItem:
    """Something named roles must move. ``subject`` is what it is about and
    ``action`` what moves it; ``receipt`` is where it was posted and ``ref`` the
    pull request or issue it concerns. ``age_s`` counts from ``since``.

    ``owners`` is the named roles as posted; ``lead`` is the first of them, who
    moves it, and ``watchers`` the others, who are told. A reader naming ``lead``
    or ``watchers`` itself keeps them, and ``owners`` is kept as posted either way.
    """

    owners: tuple[str, ...]
    scope: str | None
    subject: str
    action: str
    since: str | None = None
    deadline: str | None = None
    receipt: str | None = None
    ref: str = ''
    age_s: int | None = None
    workspace: str = ''
    #: The whole ``LOOP:`` obligation key; ``ref`` is only what it concerns, and
    #: several obligations may share that and a receipt.
    id: str = ''
    #: The first named owner, and the owners beyond it.
    lead: str = ''
    watchers: tuple[str, ...] = ()

    def __post_init__(self):
        """Read ``lead`` and ``watchers`` off ``owners`` for whoever left them out."""
        if not self.lead and self.owners:
            object.__setattr__(self, 'lead', self.owners[0])
        if not self.watchers:
            object.__setattr__(self, 'watchers', tuple(o for o in self.owners if o != self.lead))


@dataclass(frozen=True)
class CardRow:
    """One card as it stands. ``id`` is its ``task:<project>/<card>`` scope;
    ``ticked`` is ``None`` when the task record was not read."""

    id: str
    project: str
    state: str
    ticked: bool | None = None
    title: str = ''


@dataclass(frozen=True)
class CardCheckpoint:
    """One card transition. ``state`` is one of :data:`CHECKPOINT_STATES`, ``verdict``
    one of :data:`VERDICTS` on a ``reviewed`` row, and ``pr`` a change ``id``.

    ``at`` is the transition's own instant, which a reader ages from; ``evidence``
    is what was recorded about it, never a clock reading.
    """

    card: str
    project: str
    state: str
    evidence: str = ''
    at: str | None = None
    pr: str | None = None
    verdict: str | None = None
    workspace: str = ''


@dataclass(frozen=True)
class BlockerItem:
    """A posted block; resolved once answered or its author reports itself unblocked."""

    ref: str
    scope: str | None
    summary: str
    author: str
    opened_at: str
    resolved: bool = False
    resolved_by: str | None = None
    resolved_at: str | None = None
    workspace: str = ''
    #: The comment that posted the block; an intervention's ``ref:`` joins on it.
    receipt: str = ''


@dataclass(frozen=True)
class ProofRow:
    """One thing an intervention said would happen. ``met`` is ``None`` when it
    could not be read; ``at`` when it happened and ``source`` what shows it."""

    kind: str
    target: str
    met: bool | None
    at: str | None = None
    source: str = ''


@dataclass(frozen=True)
class InterventionRow:
    """The latest attempt on one stall loop, identified by ``(workspace, run, origin)``.

    ``receipt`` is the post itself and ``origin`` the first attempt's post unless
    the author named one; ``attempt`` counts the distinct records read for the
    loop. ``still`` names the stall that still holds, empty when it cleared or is
    unknown; ``fixed_ago_s`` ages the last proof once all of them are met.
    ``due_in_s`` is negative past the deadline. An ``edited`` record is
    ``UNKNOWN``, so a deadline cannot be moved unseen.
    """

    id: str
    run: str
    origin: str
    on_scopes: tuple[str, ...]
    stall: str
    do: str
    launcher: str
    owner: str
    posted_at: str
    acted_ago_s: int | None
    deadline: str | None
    due_in_s: int | None
    state: str
    kind_label: str
    proofs: tuple[ProofRow, ...]
    attempt: int = 1
    ref: str = ''
    receipt: str = ''
    request_receipt: str = ''
    workspace: str = ''
    edited: bool = False
    fixed_ago_s: int | None = None
    still: str = ''


@dataclass(frozen=True)
class StaleWait:
    """An authored wait on a pull request that has since merged; ``source`` repairs it."""

    scope: str
    ref: str
    merged_at: str
    source: str


@dataclass(frozen=True)
class WindowCounts:
    """One scope's counts in one window.

    ``merged_product`` and ``merged_records`` are deliverable and control merges.
    ``merged_main`` and ``merged_release`` split ``merged_product`` by whether it
    reached the trunk. Cards count distinct checkpoint cards; verdicts count
    checkpoint rows. ``partial`` makes every number a lower bound.
    """

    window: str
    merged_product: int
    merged_records: int
    merged_main: int
    merged_release: int
    cards_started: int | None
    cards_landed: int | None
    cards_ticked: int | None
    verdicts_accept: int
    verdicts_hold: int
    wakes: int | None
    partial: bool = False


@dataclass(frozen=True)
class ChildRow:
    """One scope's row. ``wakes`` covers the widest window, ``open_prs`` the pull
    requests it owns; ``active=False`` rows are folded away unless asked for.
    ``in_progress_cards`` counts the cards in progress at ``generated_at``,
    whenever they started; ``None``, with no ids, when unread."""

    scope: str
    kind: str
    parent: str | None
    state: str
    windows: tuple[WindowCounts, ...]
    open_prs: int
    wakes: int | None
    last_heard_s: int | None
    landed_for_others: tuple[str, ...] = ()
    active: bool = True
    card_ids: tuple[str, ...] = ()
    in_progress_cards: int | None = None
    in_progress_card_ids: tuple[str, ...] = ()
    action: str = ''
    action_ids: tuple[str, ...] = ()
    #: The change ``id`` holding this row ``JAMMED``, ``None`` when it is not.
    jammed_by: str | None = None


@dataclass(frozen=True)
class PulseEventsBundle:
    """What one read of boards, ticks and task records observed.

    ``cards`` is every card read and ``checkpoints`` every transition read in
    ``[since, end)``, oldest first. ``wakes`` is one ``(scope, instant)`` per wake,
    or ``None`` when no board was read; ``last_heard`` is ``(scope, instant)`` of
    each scope's latest post and ``listening`` the scopes that post to a board.
    ``notes`` is ``(change id, why it is still open)``, ``awaiting`` the green pull
    requests only the owner can move, and ``landed_by`` ``(lane, change id)`` for
    work a lane landed for another owner. ``starts_unread`` and ``ticks_unread``
    are the projects whose card starts or ticks no source covers. ``interventions``
    are judged without the scopes' states, which the document adds, and
    ``boards_unread`` is as on :class:`PulseV2`. ``gaps`` names what could not be
    read.
    """

    asks: tuple[AskItem, ...] = ()
    blockers: tuple[BlockerItem, ...] = ()
    stale_waits: tuple[StaleWait, ...] = ()
    cards: tuple[CardRow, ...] = ()
    checkpoints: tuple[CardCheckpoint, ...] = ()
    wakes: tuple[tuple[str, str], ...] | None = None
    last_heard: tuple[tuple[str, str], ...] = ()
    gaps: tuple[str, ...] = ()
    listening: frozenset[str] = frozenset()
    notes: tuple[tuple[str, str], ...] = ()
    awaiting: frozenset[str] = frozenset()
    landed_by: tuple[tuple[str, str], ...] = ()
    starts_unread: frozenset[str] = frozenset()
    ticks_unread: frozenset[str] = frozenset()
    interventions: tuple[InterventionRow, ...] = ()
    boards_unread: int | None = 0


@dataclass(frozen=True)
class PulseV2:
    """One ``otto.pulse/2`` document, read for ``viewer``. ``elapsed_s`` is what
    the read cost."""

    scope: str
    generated_at: str
    windows: tuple[str, ...]
    summary: ChildRow
    children: tuple[ChildRow, ...] = ()
    changes: tuple[dict, ...] = ()
    open_prs: tuple[dict, ...] = ()
    asks: tuple[AskItem, ...] = ()
    blockers: tuple[BlockerItem, ...] = ()
    stale_waits: tuple[StaleWait, ...] = ()
    cards: tuple[CardRow, ...] = ()
    checkpoints: tuple[CardCheckpoint, ...] = ()
    gaps: tuple[str, ...] = ()
    elapsed_s: float | None = None
    viewer: str = DEFAULT_VIEWER
    workspace: str = ''
    interventions: tuple[InterventionRow, ...] = ()
    boards_unread: int | None = 0
    #: Whether card starts were observed for every project this document covers, so
    #: the summary's ``cards_started`` reads as a count rather than a lower bound.
    started_known: bool = True
    #: How many rows each trimming step of :meth:`to_json` dropped, per table.
    omitted: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """The JSON object; tuples serialise as arrays."""
        document = dict(schema=PULSE_SCHEMA_V2, **asdict(self))
        for row in (document, *document['asks'], *document['blockers'], *document['checkpoints'],
                    *document['interventions']):
            if not row['workspace']:
                del row['workspace']
        for row in document['asks']:
            if not row['id']:
                del row['id']
        return document

    def to_json(self) -> str:
        """The document as emitted: compact and within :data:`SIZE_LIMIT`, trimming a
        copy one step at a time until it fits."""
        document = self
        for step in (None, *_SHRINK):
            if step:
                document = step(document)
            text = json.dumps(document.to_dict(), ensure_ascii=False, separators=(',', ':'))
            if len(text.encode()) < SIZE_LIMIT:
                break
        return text


@dataclass(frozen=True)
class PortfolioWorkspaceRow:
    """One workspace's row in an ``otto.pulse.portfolio/1`` document.

    ``status`` is how the read of that workspace ended (``ok``, ``unread`` or
    ``error``), ``verdict`` the state word its own summary carries, and ``error``
    why it could not be read. The counts are that summary's widest window;
    ``asks_for_viewer`` counts the asks naming ``viewer``, ``stalls`` its rows in a
    stalled state, ``pieces_active`` its active rows, and ``board`` the board the
    read trusts for it.
    """

    workspace: str
    repo: str = ''
    status: str = ''
    verdict: str = ''
    merged_product: int = 0
    merged_records: int = 0
    open_prs: int = 0
    asks_for_viewer: int = 0
    stalls: int = 0
    pieces_active: int = 0
    error: str = ''
    board: str = ''


@dataclass(frozen=True)
class PortfolioDocument:
    """One ``otto.pulse.portfolio/1`` document: every workspace read for ``viewer``.

    ``as_of`` is the read's instant and ``read_s`` what it cost; ``windows`` names
    the columns the rows' counts were read in, narrowest first. ``complete`` is
    ``False`` while any workspace is unread or errored, which ``gaps`` explains.
    ``asks`` and ``stalls`` are the ``otto.pulse/2`` rows themselves, each carrying
    the ``workspace`` it came from, and ``omitted`` counts what :meth:`to_json`
    dropped, per table.
    """

    as_of: str
    read_s: float | None = None
    windows: tuple[str, ...] = ()
    viewer: str = DEFAULT_VIEWER
    complete: bool = False
    workspaces: tuple[PortfolioWorkspaceRow, ...] = ()
    asks: tuple[dict, ...] = ()
    stalls: tuple[dict, ...] = ()
    gaps: tuple[str, ...] = ()
    omitted: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """The JSON object at :data:`PORTFOLIO_SCHEMA`; tuples serialise as arrays."""
        return dict(schema=PORTFOLIO_SCHEMA, **asdict(self))

    def to_json(self, max_bytes: int = SIZE_LIMIT) -> str:
        """The document as emitted: compact, inside ``max_bytes`` when the rows allow.

        A copy over the bound drops the least urgent table rows first, counting each
        table's loss in ``omitted``; the workspace rows themselves are always kept.
        """
        document = self
        text = json.dumps(document.to_dict(), ensure_ascii=False, separators=(',', ':'))
        for table, keep in _PORTFOLIO_SHRINK:
            if len(text.encode()) < max_bytes:
                break
            document = _drop_rows(document, table, keep)
            text = json.dumps(document.to_dict(), ensure_ascii=False, separators=(',', ':'))
        return text


def _drop_rows(document, table, keep):
    """``document`` with all but the first ``keep`` rows of ``table``, counted in ``omitted``."""
    rows = getattr(document, table)
    if len(rows) <= keep:
        return document
    return replace(document, omitted=_omitted(document, table, len(rows) - keep),
                   **{table: rows[:keep]})


#: How an emitted portfolio shrinks, in order: the viewer's asks and the stalls
#: first, each down to the most urgent few, then away altogether.
_PORTFOLIO_SHRINK = (('asks', 20), ('stalls', 20), ('asks', 0), ('stalls', 0))


def _trim_rows(rows, keys, limit, keep=0):
    return tuple(row if index < keep else {**row, **{key: short(row[key], limit) if limit else ''
                                                      for key in keys}}
                 for index, row in enumerate(rows))


def _shorten_reader_text(document):
    return replace(document, changes=_trim_rows(document.changes, ('title',), 48),
                   open_prs=_trim_rows(document.open_prs, ('title',), 48),
                   cards=tuple(replace(c, title=short(c.title, 32)) for c in document.cards),
                   asks=tuple(replace(a, subject=short(a.subject, 40), action=short(a.action, 60))
                              for a in document.asks))


def _drop_merge_detail(document):
    return replace(document, changes=_trim_rows(document.changes, ('url', 'branch', 'base', 'author',
                                                                   'merger'), 0, keep=40),
                   cards=tuple(replace(c, title='') for c in document.cards))


def _drop_merge_titles(document):
    return replace(document, changes=_trim_rows(document.changes, ('title',), 0, keep=40))


def _shorten_action_text(document):
    return replace(document,
                   interventions=tuple(replace(i, do=short(i.do, 48), stall=short(i.stall, 24))
                                       for i in document.interventions),
                   summary=replace(document.summary, action=short(document.summary.action, 80)),
                   children=tuple(replace(r, action=short(r.action, 80)) for r in document.children),
                   blockers=tuple(replace(b, summary=short(b.summary, 48)) for b in document.blockers))


def _omitted(document, table, dropped):
    """``document``'s ``omitted`` counts with ``dropped`` more rows of ``table``."""
    return {**document.omitted, table: document.omitted.get(table, 0) + dropped}


def _fold_interventions(document, keep):
    """Keep the ``keep`` most urgent interventions and say how many were dropped."""
    dropped = len(document.interventions) - keep
    if dropped <= 0:
        return document
    kept = document.interventions[:keep]  # already most urgent first
    ids = {item.id for item in kept}
    trimmed = lambda r: replace(r, action_ids=tuple(i for i in r.action_ids if i in ids))
    return replace(document, interventions=kept, summary=trimmed(document.summary),
                   children=tuple(map(trimmed, document.children)),
                   omitted=_omitted(document, 'interventions', dropped),
                   gaps=(*document.gaps, f'size bound: {dropped} interventions folded'))


def _fold_changes(document, keep):
    """Keep the ``keep`` newest merges, and any a row names as landed for others."""
    named = {key for r in (document.summary, *document.children) for key in r.landed_for_others}
    kept = tuple(row for index, row in enumerate(document.changes)
                 if index < keep or row['id'] in named)
    if len(kept) == len(document.changes):
        return document
    ids = {row['id'] for row in (*kept, *document.open_prs)}
    return replace(document, changes=kept,
                   checkpoints=tuple(point if point.pr is None or point.pr in ids
                                     else replace(point, pr=None) for point in document.checkpoints),
                   omitted=_omitted(document, 'changes', len(document.changes) - len(kept)),
                   gaps=(*document.gaps,
                         f'size bound: {len(document.changes) - len(kept)} older merges not listed'))


#: How an emitted copy shrinks, in order: reader text first, then whole entries, the
#: least urgent interventions before the oldest merges.
_SHRINK = (_shorten_reader_text, _drop_merge_detail, _drop_merge_titles, _shorten_action_text,
           *(lambda d, keep=keep: _fold_interventions(d, keep) for keep in (60, 20)),
           *(lambda d, keep=keep: _fold_changes(d, keep) for keep in (150, 40, 0)),
           lambda d: _fold_interventions(d, 0))


@dataclass(frozen=True)
class BoardCodec:
    """The board parsers, bound by the caller as the adherence record and task types are.

    ``entry`` is ``lead_digest.comment_entry``, ``fields`` reads a post's leading
    ``name: value`` block, ``successor`` is ``continuation_link``, ``resolutions``
    the message types that answer an ask and ``routes`` ``schedules.derive_routes``.
    ``intervention`` is ``checkin.parse_intervention`` and ``waiting(posts, role=,
    run=, now=)`` maps each ``REQUEST`` that ``role`` still waits on at ``now``,
    by id, to its receipt, as ``correspondence.outstanding`` reads them; without
    them no intervention is read, or none reads ``asked``. The parsers live above
    this module, so importing them would close an import cycle.
    """

    entry: Callable[..., dict | None]
    fields: Callable[[str], dict[str, str]]
    successor: Callable[[str, str], dict | None]
    resolutions: tuple[str, ...]
    routes: Callable[..., dict]
    intervention: Callable[..., dict] | None = None
    waiting: Callable[..., dict] | None = None

    def header(self, body: str) -> dict | None:
        """The ``header_parser`` ``entry`` takes; ``None`` for prose."""
        text = body.lstrip('\n')
        fields = self.fields(text)
        if not {'from', 'to', 'type'} <= fields.keys():
            return None
        _, *rest = re.split(r'\n[ \t\r]*\n', text, maxsplit=1)
        return dict(from_role=fields['from'], to_role=fields['to'], msg_type=fields['type'],
                    body=''.join(rest))


def age_text(seconds) -> str:
    """``3h54m``: whole seconds, rounded to the two units a human reads; ``–`` unread."""
    if seconds is None:
        return '\u2013'
    days, rest = divmod(int(seconds), 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        hours += 1 if minutes >= 30 else 0
        if hours == 24:
            days, hours = days + 1, 0
        return f'{days}d{hours}h'
    if hours:
        minutes += 1 if secs >= 30 else 0
        if minutes == 60:
            hours, minutes = hours + 1, 0
        return f'{hours}h{minutes}m'
    if minutes:
        return f'{minutes}m'
    return f'{secs}s'


def intervention_state(proofs, due_in_s: int, stalled: bool | None, edited: bool) -> str:
    """``WORKED`` needs every proof met and the stall gone; proof alone never does."""
    if edited:
        return 'UNKNOWN'
    met = [proof.met for proof in proofs]
    if all(value is True for value in met):
        return {False: 'WORKED', True: 'MISSED', None: 'UNKNOWN'}[stalled]
    if due_in_s >= -LATE_GRACE.total_seconds():
        return 'ACTING'
    return 'MISSED' if False in met else 'UNKNOWN'


def _fix_missed(row) -> bool:
    return row['fixed_ago_s'] is not None and bool(row['still'])


def intervention_urgency(row) -> int:
    """``0`` late, ``1`` unknown, ``2`` fixed yet still stalled, ``3`` acting, ``4`` worked."""
    if row['state'] == 'WORKED':
        return 4
    if _fix_missed(row) and not row['edited']:
        return 2
    if row['state'] == 'UNKNOWN':
        return 1
    return 0 if (row['due_in_s'] or 0) < -LATE_GRACE.total_seconds() else 3


def intervention_phrase(row) -> str:
    """One intervention in words; ``row`` is an :class:`InterventionRow` as a mapping."""
    ago = f"{row['kind_label']} {age_text(row['acted_ago_s'])} ago"
    if row['edited']:
        return f"{ago} \u00b7 record edited, state unknown \u00b7 {row['do']}"
    if row['state'] == 'WORKED':
        return f"{ago} \u00b7 WORKED, fix landed {age_text(row['fixed_ago_s'])} ago \u00b7 {row['do']}"
    if _fix_missed(row):
        return (f"fix landed {age_text(row['fixed_ago_s'])} ago, still {row['still']}"
                f" \u00b7 {NO_ACTION}")
    if row['fixed_ago_s'] is not None:  # every proof met, but the stall itself is unread
        return (f"{ago} \u00b7 fix landed {age_text(row['fixed_ago_s'])} ago, state unknown"
                f" \u00b7 {row['do']}")
    parts = [ago]
    if row['attempt'] > 1:
        parts.append(f"try {row['attempt']}")
    due = row['due_in_s']
    if due is not None and due < -LATE_GRACE.total_seconds():
        parts.append(f'LATE {age_text(-due)}')
    elif due is not None:
        parts.append(f'due {age_text(max(0, due))}')
    if row['state'] == 'UNKNOWN':
        parts.append('proof unread')
    parts.append(row['do'])
    return ' \u00b7 '.join(parts)


def acting_known(boards_unread: int | None, gaps) -> bool:
    """Whether every place an intervention could be recorded was read."""
    return boards_unread == 0 and not any(str(gap).startswith(('board ', 'interventions unread'))
                                          for gap in gaps)


def change_row(change: Change, *, owner: str | None = None) -> dict:
    """``change`` as a ``changes`` or ``open_prs`` row."""
    row = {key: owner if key == 'owner' else getattr(change, key) for key in CHANGE_ROW_KEYS}
    row['at'] = change.at.isoformat()
    return row


#: A board page, and how many pages one board read may spend.
COMMENT_PAGE = 100
COMMENT_PAGE_CAP = 10
OPEN_PAGE_CAP = 5
STALE_WAIT_READS = 20
#: An open pull request untouched this long is backlog, never an active review.
STALE_REVIEW = timedelta(days=7)
BACKLOG_NOTE = 'stale_backlog'
#: Where a pull request under review stands. ``''`` is one no reader recorded;
#: ``ready`` is green with nothing outstanding, ``inactive`` nothing moved for
#: :data:`STALE_REVIEW`, ``superseded`` a newer pull request replaced it,
#: ``waiting_on_owner`` only the owner can move it and ``waiting_on_review`` a
#: named reviewer must.
REVIEW_STATES = ('', 'ready', 'draft', 'inactive', 'conflicts', 'superseded',
                 'changes_requested', 'waiting_on_owner', 'waiting_on_review')
SUMMARY_LIMIT = 160
TITLE_LIMIT = 80

_TRUSTED_ASSOCIATIONS = frozenset({'OWNER', 'MEMBER', 'COLLABORATOR'})
_GREEN = frozenset({'success', 'neutral', 'skipped'})
_FINISHED = frozenset({'done', 'closed', 'cancelled', 'published', 'released', 'historical',
                       'superseded', 'archived'})
_ROLE_SUFFIXES = ('-orchestrator', '-dispatcher', '-manager')
_ROLE_NAME = re.compile(r'`([\w-]+-(?:orchestrator|dispatcher|manager))`')
_BOARD_LINK = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|(?<![\w/])#(\d+)\b')
_PR_REF = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)'
                     r'|(?<![\w/])(?:([\w.-]+/[\w.-]+))?#(\d+)\b')
_WAKE = re.compile(r'\s*CLAIM\s+[A-Za-z][\w-]*@\S+\s+lane=([\w.-]+)')
_LOOP = re.compile(r'^\W{0,4}LOOP:\s*(.+)$')
_RESOLVED = re.compile(r'^\W{0,4}resolved:\s*(\S+)', re.IGNORECASE)
_OPEN_LOOPS = frozenset({'PENDING', 'RE_STALLED'})
_BLOCK_LINE = re.compile(r'^\W{0,4}block', re.IGNORECASE)
_BLOCKED_COUNT = re.compile(r'\bblocked=(\d+)')
_BLOCKED_CHECK_IN = re.compile(r'^check-in:\s*blocked\b', re.MULTILINE)
_VERDICT = re.compile(r'\b(ACCEPT|HOLD)\b')
#: A verdict a post states: a verdict, re-check or return naming ``ACCEPT`` or ``HOLD``.
_STATED_VERDICT = re.compile(r'(?i:verdict|re-check|returned|returns)\b[^A-Z\n]{0,12}(ACCEPT|HOLD)\b'
                             r'|\b(ACCEPT|HOLD)\b[^\w\n]{0,4}(?i:verdict)\b')
#: How far before its verdict a card may be named.
_VERDICT_REACH = 80
#: A card whose whole job is a review: it is the verdict's subject when a line names several.
_REVIEW_STOP = re.compile(r'(?:^|-)(?:R|RS\d*|RT\d*|RA|R-verify(?:-\d+)?)$')
_CONDITIONAL = re.compile(r'\bACCEPT\W{0,3}[|/]\W{0,3}HOLD\b'
                          r'|(?i:\b(?:on|until|if|after|awaiting|expect\w*|for)\s+\W*(?:an?\s+)?)(?:ACCEPT|HOLD)\b'
                          r'|(?i:\b(?:until|once|when|if)\b[^.]{0,30}\breturns\b)')
_RESTATEMENT = re.compile(r'^\W*(?:LOOP|expect|gate|check-in|LAST|RIGHT|NEXT|reply_to|cursors)\b',
                          re.IGNORECASE)
_WORD = re.compile(r'[A-Za-z][A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)*')
_TASK_REF = re.compile(r'\btask:([\w.-]+)/([\w.-]*\w)')
_TASK_FIELD = re.compile(r'^\W{0,4}tasks?:\s*(.+)$', re.MULTILINE)
_START_TYPES = frozenset({'GO', 'RESERVE', 'RESERVED', 'STARTED'})
_START_LINE = re.compile(r'^\W{0,4}(?:GO|RESERVED|STARTED)\b')
_PR_SUBJECT = re.compile(r'\(#(\d+)\)\s*$|^Merge pull request #(\d+)\b')
#: Words before or after a pull request that make its mention a wait on it.
_WAITS_BEFORE = re.compile(r'\b(?:merg(?:e|ing)(?: of)?|review of|waits? (?:on|for)|waiting (?:on|for)|blocked (?:on|by)|'
                           r'pending|awaiting|after|until|landing of)\b[^.;,#]{0,40}$', re.IGNORECASE)
_WAITS_AFTER = re.compile(r'^[^.;,]{0,30}?\b(?:to merge|to land|merges|lands)\b', re.IGNORECASE)
_PROGRESS_HEADER = re.compile(r'^\|.*\|\s*Progress\s*\|', re.MULTILINE)
_SLUG_JOIN = re.compile(r'(?<=[a-z0-9])-(?=[a-z])')
_READ_ERRORS = (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError)
_COMMENT_URL = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)#issuecomment-(\d+)')
#: A line carrying an older loop into a later post.
_CARRIED = re.compile(r'^intervention:[ \t]*(\S+)', re.MULTILINE)
#: A launch receipt: the path its artifact is read at and where that says when it began.
_LAUNCHES = (
    (re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/actions/runs/(\d+)'),
     'actions/runs', ('created_at',)),
    (re.compile(r'(?:https://github\.com/)?([\w.-]+/[\w.-]+)(?:/pull/|#)([1-9]\d*)'),
     'pulls', ('created_at',)),
    (re.compile(r'(?:https://github\.com/)?([\w.-]+/[\w.-]+)(?:/commit/|@)([0-9a-f]{7,40})'),
     'commits', ('commit', 'committer', 'date')),
)


def login(value) -> str:
    """A GitHub login compared across spellings: ``app/x``, ``x[bot]`` and ``@x`` are ``x``."""
    return str(value or '').strip().lstrip('@').casefold().removeprefix('app/').removesuffix('[bot]')


def short(text, limit: int) -> str:
    text = ' '.join(str(text or '').split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def project_of(graph, scope: str | None) -> str | None:
    """``project:<slug>`` for a task scope, else ``scope``."""
    return graph.project_of(scope) if scope and scope.startswith('task:') else scope


def change_owner(graph, scope: str | None) -> str | None:
    """The lane, else the project, whose counts include a change in ``scope``; ``None`` is unplaced."""
    home = project_of(graph, scope)
    if home in graph.lane_projects:
        return home
    if home in graph.project_tasks:
        return min((lane for lane, projects in graph.lane_projects.items() if home in projects),
                   default=home)
    return None


def _clock(at: datetime) -> str:
    return at.astimezone(timezone.utc).strftime('%H:%M')


def _number(ref: str) -> str:
    return ref.rpartition('#')[2]


@dataclass
class _Declared:
    """What the workspace's records say about boards, roles and trust."""

    boards: dict
    roles: dict  # role -> every scope that declares it
    trusted: set
    lane_prefixes: dict
    waiting: list

    def scopes_of(self, graph, role: str) -> tuple[str, ...]:
        """The scopes ``role`` serves, the one its name is closest to first."""
        slug = next((role[:-len(s)] for s in _ROLE_SUFFIXES if role.endswith(s)), '')
        if declared := self.roles.get(role):
            return tuple(sorted(declared, key=lambda s: (
                -len(os.path.commonprefix((s.partition(':')[2], slug))), s)))
        return tuple(s for s in ('lane:' + slug, 'project:' + slug)
                     if slug and (s in graph.lane_projects or s in graph.project_tasks))[:1]

    def scope_of(self, graph, role: str) -> str | None:
        return next(iter(self.scopes_of(graph, role)), None)


def _declarations(workspace, graph, records, repository: str, codec) -> _Declared:
    boards, roles, trusted, waiting = defaultdict(set), defaultdict(set), set(), []
    check_in = workspace.config.orchestration.check_in
    for record in records:
        ref = str(record.ref)
        finished = str(record.status or '').casefold() in _FINISHED
        if ref in graph.scopes and not finished and (text := record.fields.get('Waiting on')):
            waiting.append((ref, text, record.source.path))
        if ref not in graph.lane_projects and ref not in graph.release_lanes or finished:
            continue
        try:
            text = (workspace.root / record.source.path).read_text(encoding='utf-8')
        except OSError:
            continue
        for route in codec.routes([(ref, text)], default_check_in=check_in)['routes'] if codec else ():
            boards[route['board']].add(ref)
            for role in {route['role'], route['session']}:
                roles[role].add(ref)
            trusted.update(map(login, route['trusted']))
        if link := _BOARD_LINK.search(record.fields.get('Board') or ''):
            board = f'{link[1]}#{link[2]}' if link[1] else repository and f'{repository}#{link[3]}'
            if board:
                boards[board].add(ref)
        for key in ('Orchestrator', 'Dispatcher'):
            if role := _ROLE_NAME.search(record.fields.get(key) or ''):
                roles[role[1]].add(ref)
    prefixes = {lane.partition(':')[2]: lane for lane in graph.lane_projects}
    declared = _Declared(dict(boards), dict(roles), trusted, prefixes, waiting)
    for role in roles:
        for suffix in _ROLE_SUFFIXES:
            if role.endswith(suffix) and (lane := declared.scope_of(graph, role)) in graph.lane_projects:
                prefixes[role[:-len(suffix)]] = lane
    return declared


def _repository_root(root: Path) -> Path:
    return next((d for d in (root, *root.parents) if (d / '.git').exists()), root)


def _owner_logins(top: Path) -> set[str]:
    """The people CODEOWNERS names; a post or an ask of theirs is the owner's."""
    for name in ('.github/CODEOWNERS', 'CODEOWNERS', 'docs/CODEOWNERS'):
        try:
            lines = (top / name).read_text(encoding='utf-8').splitlines()
        except OSError:
            continue
        return {login(word) for line in lines if not line.lstrip().startswith('#')
                for word in line.split()[1:] if word.startswith('@') and '/' not in word}
    return set()


class _Post(NamedTuple):
    board: str
    comment_id: int
    url: str
    at: datetime
    role: str
    to: str
    type: str
    reply_to: str
    message_id: str
    summary: str
    body: str
    author: str = ''
    edited: bool = False
    run: str = ''
    #: Posted by a bot account, which many sessions share: its ``from:`` is a claim.
    bot: bool = False


def _installed_app(comment) -> bool:
    """A bot of a GitHub App: only an app an administrator installed here can post as one."""
    return ((comment.get('user') or {}).get('type') == 'Bot'
            and bool(comment.get('performed_via_github_app')))


def _board_comments(read, board: str, stamp: str) -> tuple[list, str | None]:
    """One board's comments updated since ``stamp``, and why the read is short, if it is."""
    repo, _, number = board.partition('#')
    comments: list = []
    try:
        for page in range(1, COMMENT_PAGE_CAP + 1):
            rows = read(f'/repos/{repo}/issues/{number}/comments?since={stamp}'
                        f'&per_page={COMMENT_PAGE}&page={page}')
            if not isinstance(rows, list):
                raise ValueError('invalid comments response')
            comments.extend(rows)
            if len(rows) < COMMENT_PAGE:
                return comments, None
    except _READ_ERRORS as exc:
        return comments, f'board {board}: unread: {exc}'
    return comments, f'board {board}: comments truncated at {COMMENT_PAGE_CAP} pages'


def _post(comment, board: str, end: datetime, trusted, owners,
          codec: BoardCodec) -> tuple[_Post | None, dict | None]:
    """A trusted comment as a post, and the successor board it names."""
    entry = codec.entry(comment, board=board, moment=end, header_parser=codec.header)
    if entry is None:
        return None, None
    author = login(entry['author'])
    body = comment.get('body') or ''
    if not (author in trusted or comment.get('author_association') in _TRUSTED_ASSOCIATIONS
            or _installed_app(comment) and (entry['structured'] or _WAKE.match(body))):
        return None, None
    header = codec.fields(body) if entry['structured'] else {}
    bot = (comment.get('user') or {}).get('type') == 'Bot'
    if entry['structured']:
        role = (entry['from'].split() or [''])[0].strip('`').lstrip('@')
        role = 'owner' if login(role) in owners else role
        if bot and role == 'owner':
            role = 'unverified-owner'  # a shared account cannot speak as the owner
    else:
        role = 'owner' if author in owners else ''
    posted = instant(entry['posted_at'])
    updated = comment.get('updated_at')
    post = _Post(board, entry['comment_id'], entry['url'] or '', posted, role,
                 entry['to'], entry['type'], header.get('reply_to', ''),
                 header.get('message_id', ''), entry['summary'], body, author,
                 bool(updated) and instant(updated) > posted, header.get('run', ''), bot)
    return post, codec.successor(body, 'successor')


def _read_posts(boards, read, since, end, trusted, owners, codec, gaps) -> tuple[list[_Post], set[str]]:
    """Trusted posts created in ``[since, end)``, oldest first, and the boards read.

    ``boards`` gains every successor board the posts name, under its predecessor's scopes.
    """
    stamp = since.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    wave, answered, posts = list(boards), set(), []
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(boards)))) as pool:
        while wave:
            successors = []
            fetched = pool.map(lambda board: _board_comments(read, board, stamp), wave)
            for board, (comments, gap) in zip(wave, fetched):
                if gap:
                    gaps.append(gap)
                else:
                    answered.add(board)
                for comment in comments:
                    try:
                        post, link = _post(comment, board, end, trusted, owners, codec)
                    except _READ_ERRORS as exc:
                        gaps.append(f'board {board}: unreadable comment: {exc}')
                        continue
                    if link:
                        successor = f"{link['repository']}#{link['issue']}"
                        if successor not in boards:
                            boards[successor] = boards[board]
                            successors.append(successor)
                    if post and since <= post.at < end:
                        posts.append(post)
            wave = successors
    posts.sort(key=lambda post: (post.at, post.comment_id or 0))
    return posts, answered


def _wakes(graph, declared, posts):
    """Each orchestrator or lead wake, and the latest post heard from each scope."""
    wakes, heard = [], {}
    for post in posts:
        if wake := _WAKE.match(post.body):
            scope = next((s for s in ('lane:' + wake[1], 'project:' + wake[1]) if s in graph.scopes),
                         graph.workspace)
            wakes.append((scope, post.at.isoformat()))
            scopes = (scope,)
        else:
            scopes = declared.scopes_of(graph, post.role)
        for row in (*scopes, graph.workspace):
            heard[row] = post.at  # posts are oldest first
    return wakes, heard


def _blockers(graph, declared, posts, resolutions, owners, workspace: str) -> list[BlockerItem]:
    """Posted blocks, resolved by a lead or owner answer or by their author unblocking.

    A block addressed to the owner closes on no bot post: on a shared account
    neither a ruling nor the author's own ``from:`` is verified.
    """
    items: list[dict] = []
    for post in posts:
        ruler = post.role in ('owner', 'lead') or post.role.endswith('-lead')
        open_items = [item for item in items
                      if not item['resolved_at'] and not (post.bot and item['for_owner'])]
        if ruler and (post.type in resolutions or post.type == 'PROSE-OWNER'):
            for item in open_items:
                refs = [ref for ref in (item['comment_id'], item['message_id']) if ref]
                if any(ref in post.reply_to or ref in post.body for ref in refs):
                    item.update(resolved_by=post.role, resolved_at=post.at)
        count = _BLOCKED_COUNT.search(post.body)
        unblocked = post.type in ('STATUS', 'ACK') and bool(count) and int(count[1]) == 0
        if unblocked:
            for item in open_items:
                if item['author'] == post.role:
                    item.update(resolved_by=post.role, resolved_at=post.at)
            continue
        check_in = _BLOCKED_CHECK_IN.search(post.body)
        if post.type == 'BLOCKED':
            if any(post.message_id and item['message_id'] == post.message_id for item in items):
                continue  # a corrected repost of the same block
            summary = post.summary
        elif check_in and not any(item['author'] == post.role and item['board'] == post.board
                                  and not item['resolved_at'] for item in items):
            summary = next((line.strip(' *-') for line in post.body.splitlines()
                            if _BLOCK_LINE.match(line)), 'check-in: blocked')
        else:
            continue
        scopes = declared.boards.get(post.board, ())
        items.append(dict(board=post.board, author=post.role, message_id=post.message_id,
                          comment_id=str(post.comment_id), summary=short(summary, SUMMARY_LIMIT),
                          scope=declared.scope_of(graph, post.role)
                          or (next(iter(scopes)) if len(scopes) == 1 else None),
                          opened_at=post.at, resolved_by=None, resolved_at=None, url=post.url,
                          for_owner=any(login(to) == 'owner' or login(to) in owners
                                        for to in re.split(r'[;+,\s]+', post.to) if to)))
    return [BlockerItem(ref=item['board'], scope=item['scope'], summary=item['summary'],
                        author=item['author'], opened_at=item['opened_at'].isoformat(),
                        resolved=bool(item['resolved_at']), resolved_by=item['resolved_by'],
                        resolved_at=item['resolved_at'] and item['resolved_at'].isoformat(),
                        workspace=workspace, receipt=item['url'])
            for item in items]


def _loops(posts):
    """The newest word on each loop ref, and what each role's latest ledger names.

    A role's latest post carrying ``LOOP:`` lines is its whole ledger for that
    board and run; across ledgers the newest one naming a ref decides it, so a
    later ``VERIFIED_MOVING`` or ``resolved:`` closes an earlier ``PENDING``. A
    bare ``#N`` is that board's repository's.
    """
    ledgers = {}
    for post in posts:
        if 'LOOP:' in post.body:
            ledgers[post.board, post.run, post.role] = post
    newest, named = {}, {}
    for ledger, post in sorted(ledgers.items(), key=lambda item: item[1].at):
        repository = post.board.partition('#')[0]
        qualified = lambda ref: repository + ref if ref.startswith('#') else ref
        mentioned = defaultdict(list)
        for line in post.body.splitlines():
            line = line.replace('`', '')
            if match := _LOOP.match(line):
                ref, *parts = (part.strip() for part in match[1].split('|'))
                state = parts[0].split()[0].upper() if parts and parts[0] else ''
                mentioned[qualified(ref)].append(
                    (state, dict(part.partition('=')[::2] for part in parts[1:])))
            elif match := _RESOLVED.match(line):
                mentioned[qualified(match[1])]
        named[ledger] = tuple(mentioned)
        newest.update((ref, (post, entries)) for ref, entries in mentioned.items())
    return newest, named


def _deadline(expect: str) -> tuple[str, str | None]:
    action, at, deadline = expect.rpartition('@')
    if not at:
        action, deadline = deadline, ''
    try:
        parsed = instant(deadline.strip().rstrip('.')).isoformat()
    except ValueError:
        parsed = None
    action = action.strip()
    return action if ' ' in action else _SLUG_JOIN.sub(' ', action), parsed


def _loop_asks(graph, declared, newest, owners, pulls, merged, end, workspace) -> list[AskItem]:
    asks = []
    for ref, (post, entries) in newest.items():
        target, _, topic = ref.partition(':')
        if target in merged:
            continue  # the pull request it waits on has landed
        pull = pulls.get(target)
        for state, fields in entries:
            if state not in _OPEN_LOOPS:
                continue
            named = (role.strip().lstrip('@')
                     for role in re.split(r'[;+]', fields.get('owner', '')))
            roles = tuple(dict.fromkeys('owner' if login(role) in owners else role
                                        for role in named if role))
            if not roles:
                continue
            action, deadline = _deadline(fields.get('expect', ''))
            receipt = fields.get('receipt', '').partition(',')[0].strip()
            if pull:
                scope = pull['owner']
            else:
                lanes = {declared.scope_of(graph, role) for role in roles} - {None, *graph.release_lanes}
                if len(lanes) != 1:
                    lanes = declared.boards.get(target, set()) - set(graph.release_lanes)
                scope = next(iter(lanes)) if len(lanes) == 1 else None
            since = pull['since'] if pull else None
            asks.append(AskItem(
                owners=roles, scope=scope,
                subject=short(topic or (pull and pull['title']) or target, TITLE_LIMIT),
                action=short(action, SUMMARY_LIMIT), since=since and since.isoformat(),
                deadline=deadline, receipt=receipt if receipt.startswith('https://') else post.url,
                ref=target, age_s=since and int((end - since).total_seconds()), workspace=workspace,
                id=ref))
    return asks


def _with_awaiting(asks, awaiting, pulls, end, workspace) -> list[AskItem]:
    """One owner ask per green pull request awaiting the owner, folding in one posted
    ask for it; any other obligation stays its own ask."""
    numbers = Counter(_number(key) for key in pulls)
    for key in awaiting:
        pull = pulls[key]
        repo, _, number = key.partition('#')
        names = {repo.casefold(), repo.rpartition('/')[2].casefold()}

        def mentions(text):
            """``repo#N``, or a bare ``#N``/``-N`` when only one open pull request has ``N``."""
            slugs = re.findall(rf'([\w./-]*)#{number}\b', text)
            return any(slug.casefold() in names for slug in slugs) or numbers[number] == 1 and (
                '' in slugs or not slugs and bool(re.search(rf'-{number}\b', text)))

        posted = [ask for ask in asks if 'owner' in ask.owners and (
            ask.ref == key or mentions(ask.action) or ask.receipt == pull['url'])]
        posted.sort(key=lambda ask: ask.id != key)
        facts = dict(scope=pull['owner'], ref=key, since=pull['since'].isoformat(),
                     subject=short(pull['title'] or key, TITLE_LIMIT - 15) + ' · checks green',
                     age_s=int((end - pull['since']).total_seconds()))
        first = replace(posted[0], **facts) if posted else AskItem(
            owners=('owner',), action='review and merge', receipt=pull['url'],
            workspace=workspace, **facts)
        asks = [ask for ask in asks if ask not in posted[:1]] + [first]
    return asks


def _open_pulls(graph, changes, end) -> dict[str, dict]:
    """Every pull request still in review at ``end``, keyed by change id."""
    latest = {}
    for change in changes:
        if change.at < end and '#' in change.id:
            held = latest.get(change.id)
            if not held or STEPS.index(change.step) >= STEPS.index(held.step):
                latest[change.id] = change
    return {key: dict(title=c.title, url=c.url, draft=c.draft, updated=c.at, since=c.at,
                      owner=change_owner(graph, c.scope), payload=None)
            for key, c in latest.items()
            if c.step == 'in-review' and (not c.closed_at or c.closed_at >= end)}


def _review_state(pulls, read, owners, end, gaps):
    """Fill ``pulls`` from the live open list; returns notes and the pulls awaiting the owner."""
    for repo in sorted({key.partition('#')[0] for key in pulls}):
        try:
            for page in range(1, OPEN_PAGE_CAP + 1):
                rows = read(f'/repos/{repo}/pulls?state=open&per_page={COMMENT_PAGE}&page={page}')
                if not isinstance(rows, list):
                    raise ValueError('invalid pulls response')
                for row in rows:
                    if pull := pulls.get(f"{repo}#{row['number']}"):
                        pull.update(payload=row, title=pull['title'] or row.get('title') or '',
                                    url=pull['url'] or row.get('html_url') or '',
                                    draft=pull['draft'] or bool(row.get('draft')),
                                    updated=instant(row['updated_at']) if row.get('updated_at')
                                    else pull['updated'])
                if len(rows) < COMMENT_PAGE:
                    break
        except _READ_ERRORS as exc:
            gaps.append(f'{repo}: open pull requests unread: {exc}')
    notes, awaiting = {}, {}
    for key, pull in pulls.items():
        repo, _, number = key.partition('#')
        pull['url'] = pull['url'] or f'https://github.com/{repo}/pull/{number}'
        if end - pull['updated'] > STALE_REVIEW:
            notes[key] = BACKLOG_NOTE
        elif pull['draft']:
            notes[key] = 'draft'
        elif pull['payload']:
            asked = sorted(u['login'] for u in pull['payload'].get('requested_reviewers') or ()
                           if login(u.get('login')) in owners)
            if not asked:
                continue
            try:
                runs = read(f"/repos/{repo}/commits/{pull['payload']['head']['sha']}"
                            f'/check-runs?per_page={COMMENT_PAGE}')['check_runs']
            except _READ_ERRORS as exc:
                gaps.append(f'{key}: checks unread: {exc}')
                continue
            if runs and all(r.get('status') == 'completed' and r.get('conclusion') in _GREEN
                            for r in runs):
                awaiting[key] = asked[0]
                notes[key] = f'waiting on @{asked[0]}: review and merge'
    return notes, awaiting


def _cards_in(text: str, projects, index, known, *, explicit: bool = False) -> set[str]:
    """The cards ``text`` names, preferring ``projects``; an ambiguous id names none.

    A bare word names a card only when it looks like one (a digit or a hyphen),
    unless ``explicit`` says the text is a task field.
    """
    found = {card for slug, task in _TASK_REF.findall(text) if (card := f'task:{slug}/{task}') in known}
    for word in _WORD.findall(_TASK_REF.sub(' ', text)):
        if word not in index or not (explicit or '-' in word or any(c.isdigit() for c in word)):
            continue
        near = [card for card in index[word] if 'project:' + card[5:].partition('/')[0] in projects]
        matches_ = near or index[word]
        if len(matches_) == 1:
            found.add(matches_[0])
    return found


def _subject_card(text: str, projects, index, known) -> str | None:
    """The card a verdict is about: the review stop last named before it, else the last card."""
    named = [card for word in _WORD.findall(text) for card in _cards_in(word, projects, index, known)]
    stops = [card for card in named if _REVIEW_STOP.search(card.partition('/')[2])]
    return (stops or named or [None])[-1]


class _Points:
    """The earliest instant of each card transition, and ``every`` one seen."""

    def __init__(self):
        self.rows = {}
        self.every = []

    def add(self, card, state, at, evidence, *, pr=None, verdict=None):
        self.every.append((card, state, at, evidence))
        key = (card, state, verdict, pr if state == 'landed' else None)
        held = self.rows.get(key)
        if held is None or at < held[0]:
            self.rows[key] = (at, evidence, pr)


def _event_heads(workspace, gaps) -> dict[str, str]:
    """``plan -> commit`` of every task event ref, fetched once and written to no ref."""
    remote = workspace_remote(workspace)

    def run(*args):
        return subprocess.run(['git', *args], cwd=workspace.root, text=True, capture_output=True,
                              check=False, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})

    listed = (run('ls-remote', remote, REF_PREFIX + '*') if remote else
              run('for-each-ref', '--format=%(objectname)%09%(refname)', REF_PREFIX))
    if listed.returncode:
        gaps.append('task-event refs not on remote: they could not be listed')
        return {}
    heads = {name.removeprefix(REF_PREFIX): oid for oid, _, name in
             (line.partition('\t') for line in listed.stdout.splitlines())
             if name.startswith(REF_PREFIX)}
    missing = [plan for plan, oid in heads.items()
               if run('cat-file', '-e', f'{oid}^{{commit}}').returncode]
    if remote and missing:
        fetched = run('fetch', '--no-tags', '--quiet', '--no-write-fetch-head', '--refmap=', remote,
                      *(REF_PREFIX + plan for plan in missing))
        if fetched.returncode:
            gaps.append(f'task-event refs unread: {short(fetched.stderr, SUMMARY_LIMIT)}')
            heads = {plan: oid for plan, oid in heads.items() if plan not in missing}
    return heads


def _task_events(workspace, plans, end, points, gaps):
    """Card states from the event refs, and the projects whose ref was read."""
    heads = _event_heads(workspace, gaps)
    states, read_projects = {}, set()
    for plan in sorted(heads.keys() & plans):
        try:
            events = [e for e in TaskEventStore(workspace.root, plan).read(heads[plan])
                      if instant(e.ts) < end]
        except (TaskEventError, ValueError) as exc:
            gaps.append(f'{REF_PREFIX}{plan}: unread: {exc}')
            continue
        read_projects.add('project:' + plan)
        folded = project_task_states(events)
        states.update((f'task:{plan}/{task}', state) for task, state in folded.items())
        for event in events:
            card, at = f'task:{plan}/{event.task_id}', instant(event.ts)
            evidence = f'task event {_clock(at)}'
            if event.kind == 'claim':
                points.add(card, 'started', at, evidence)
            elif event.kind == 'tick' and folded[event.task_id].done:
                points.add(card, 'ticked', at, evidence)
            if verdict := (event.meta or {}).get('verdict'):
                points.add(card, 'reviewed', at, evidence,
                           verdict='ACCEPT' if verdict == 'ACCEPT' else 'HOLD')
    return states, read_projects


def _task_tables(workspace, graph, records):
    """``(project -> task table path, card -> row)`` as the checkout records them."""
    paths, rows, progress = {}, {}, set()
    for record in records:
        project = str(record.ref)
        source = Path(record.source.path)
        if record.ref.kind != 'project' or project not in graph.project_tasks or source.name != 'plan.md':
            continue
        path = source.with_name('tasks.md')
        try:
            text = (workspace.root / path).read_text(encoding='utf-8')
            table = read_task_rows(text, path=str(path))
        except (OSError, ValueError, LocatedError):
            continue
        paths[project] = path.as_posix()
        if _PROGRESS_HEADER.search(text):
            progress.add(project)
        rows.update((f'task:{record.ref.id}/{row.task_id}', row) for row in table
                    if row.well_formed and row.task_id)
    return paths, rows, progress


def _git_ticks(workspace, paths, since, end, points, repository, gaps) -> set[str]:
    """Ticks and review badges committed in the window; returns the projects it could read."""
    if not paths:
        return set()
    root = workspace.root
    shallow = git_result(root, 'rev-parse', '--is-shallow-repository')
    baseline = git_result(root, 'log', '-1', '--first-parent', '--format=%H',
                          f'--before={since.isoformat()}', 'HEAD')
    if baseline.returncode:
        gaps.append('card ticks unread: no git history')
        return set()
    if not baseline.stdout.strip() and shallow.stdout.strip() == 'true':
        gaps.append('card ticks unread: shallow clone with no tick baseline')
        return set()
    log = git_result(root, 'log', '--first-parent', '--reverse', '--diff-merges=first-parent',
                     f'--since={since.isoformat()}', f'--until={end.isoformat()}',
                     '--format=%x00%H%x09%cI%x09%s', '--name-only', '--relative', '--',
                     *paths.values())
    if log.returncode:
        gaps.append('card ticks unread: git log failed')
        return set()
    projects = {path: project for project, path in paths.items()}

    def rows_at(revision, path):
        shown = git_result(root, 'show', f'{revision}:./{path}')
        if shown.returncode:
            return {}
        return {row.task_id: row.progress.strip() for row in read_task_rows(shown.stdout, path=path)
                if row.well_formed and row.task_id}

    for chunk in filter(None, log.stdout.split('\0')):
        header, *changed = chunk.strip().splitlines()
        commit, stamp, subject = header.split('\t', 2)
        at = instant(stamp)
        if not since <= at < end:
            continue
        match = _PR_SUBJECT.search(subject)
        number = match and (match[1] or match[2])
        pr = number and repository and f'{repository}#{number}'
        evidence = f'#{number} {_clock(at)}' if number else f'{commit[:8]} {_clock(at)}'
        for path in filter(projects.__contains__, changed):
            slug = projects[path].partition(':')[2]
            try:
                before, after = rows_at(commit + '^', path), rows_at(commit, path)
            except (ValueError, LocatedError) as exc:
                gaps.append(f'{path}: unread at {commit[:8]}: {exc}')
                continue
            for task, cell in after.items():
                prior = before.get(task, '')
                card = f'task:{slug}/{task}'
                if is_complete(cell) and not is_complete(prior):
                    points.add(card, 'ticked', at, evidence, pr=pr)
                if REVIEWED.match(cell) and not REVIEWED.match(prior):
                    points.add(card, 'reviewed', at, evidence, pr=pr,
                               verdict='HOLD' if 'HOLD' in cell.partition('(')[0] else 'ACCEPT')
    return set(paths)


def _board_points(graph, declared, posts, index, known, points):
    """Card starts and review verdicts that trusted posts announce."""
    for post in posts:
        home = declared.scope_of(graph, post.role)
        scopes = (home,) if home else declared.boards.get(post.board, ())
        projects = set().union(*(graph.descendants(s) for s in scopes if s in graph.scopes), set())
        where = f'#{_number(post.board)} {_clock(post.at)}'
        lines = post.body.replace('`', '').splitlines()
        announced = []
        if post.type in _START_TYPES:
            fields = _TASK_FIELD.findall(post.body.replace('`', ''))
            announced = [(field, True) for field in fields] or [(post.summary, False)]
        announced += [(line, False) for line in lines if _START_LINE.match(line)]
        for text, explicit in announced:
            for card in _cards_in(text, projects, index, known, explicit=explicit):
                points.add(card, 'started', post.at, f'{post.type} on {where}')
        for line in lines:
            if _RESTATEMENT.match(line) or _CONDITIONAL.search(line):
                continue
            if not (verdict := _STATED_VERDICT.search(line)):
                continue
            named = line[max(0, verdict.start() - _VERDICT_REACH):verdict.end()]
            if card := _subject_card(named, projects, index, known):
                points.add(card, 'reviewed', post.at, f'board {where}',
                           verdict=verdict[1] or verdict[2])


def _change_points(graph, changes, known, points):
    """Starts, landings and review reports the repositories show."""
    for change in changes:
        card = change.scope
        if card not in known:
            continue
        number = change.id.rpartition('#')[2] if '#' in change.id else ''
        pr = change.id if number else None
        evidence = f'#{number} {_clock(change.at)}' if number else f'{change.branch} {_clock(change.at)}'
        if change.step in ('in-progress', 'in-review'):
            points.add(card, 'started', change.at, evidence, pr=pr)
        elif not change.promoted:
            if change.role == 'deliverable':
                points.add(card, 'landed', change.at, evidence, pr=pr)
            verdict = _VERDICT.search(change.title)
            if verdict and ('review' in change.title.lower() or change.branch.startswith('review/')):
                points.add(card, 'reviewed', change.at, evidence, pr=pr, verdict=verdict[1])


def _card_rows(graph, rows, event_states, points, changes, pulls, notes, since):
    """Where every card stands now."""
    seen = defaultdict(dict)
    for (card, state, _, _), (at, _, _) in points.rows.items():
        seen[card][state] = max(at, seen[card].get(state, at))
    working = defaultdict(list)
    for change in changes:
        pull = pulls.get(change.id)
        if change.step == 'in-progress' or (change.step == 'in-review' and pull and not pull['draft']
                                            and notes.get(change.id) != BACKLOG_NOTE):
            working[change.scope].append(change.at)
    cards = []
    for project, tasks in graph.project_tasks.items():
        for card in tasks:
            row, events, held = rows.get(card), event_states.get(card), seen.get(card, {})
            done = None if row is None else is_complete(row.progress.strip())
            if events and events.done is not None:
                done = events.done
            landed, reviewed = held.get('landed'), held.get('reviewed')
            stopped = max(filter(None, (landed, reviewed)), default=None)
            if done:
                state = 'reviewed' if reviewed and not landed else 'landed'
            elif (any(stopped is None or at > stopped for at in working.get(card, ()))
                    or events and events.claimer):
                state = 'in_progress'
            elif landed:
                state = 'landed'
            elif reviewed:
                state = 'reviewed'
            else:
                state = 'in_progress' if 'started' in held and held['started'] >= since else 'todo'
            title = short(row.outcome, 72) if row else ''
            cards.append(CardRow(id=card, project=project, state=state, ticked=done, title=title))
    return cards


def _stale_waits(graph, waiting, merged, read, end, repository, prefix) -> list[StaleWait]:
    """Authored waits on a pull request that has already merged."""
    found, asked = {}, dict(merged)
    reads = 0
    for scope, text, source in waiting:
        for match in _PR_REF.finditer(text):
            repo, number = match[1] or match[3] or repository, match[2] or match[4]
            key = f'{repo}#{number}'
            waits = (_WAITS_BEFORE.search(text[:match.start()].rstrip('[`( '))
                     or _WAITS_AFTER.match(text[match.end():].lstrip('])` ')))
            if not repo or (scope, key) in found or not waits:
                continue
            if key not in asked:
                if reads == STALE_WAIT_READS:
                    continue
                reads += 1
                try:
                    stamp = read(f'/repos/{repo}/pulls/{number}').get('merged_at')
                    asked[key] = stamp and instant(stamp)
                except _READ_ERRORS:
                    asked[key] = None  # an issue number, or a repository this token cannot read
            if asked[key] and asked[key] < end:
                found[scope, key] = StaleWait(scope, key, asked[key].isoformat(),
                                              (prefix / source).as_posix())
    return list(found.values())


#: Role names a post can address that no record has to declare.
_GENERIC_ROLES = ('owner', 'chairman', 'lead', 'orchestrator', 'dispatcher', 'manager',
                  'project-manager', 'worker')


class UnknownViewer(ValueError):
    """``--for`` named no role this workspace could address."""


def resolve_viewer(workspace, graph, records, codec, viewer: str) -> str:
    """The role ``viewer`` reads as: a lane id means its orchestrator, a code
    owner's handle means ``owner``; anything no post could address is refused."""
    name = str(viewer or '').strip()
    if name in _GENERIC_ROLES:
        return name
    owners = _owner_logins(_repository_root(workspace.root))
    if name.startswith('@') or login(name) in owners:
        return 'owner' if login(name) in owners else login(name)
    repository = next((repo.ref for repo in workspace.repositories.entries), '')
    declared = _declarations(workspace, graph, records, repository, codec)
    if name in declared.roles or any(b.role == name for b in workspace.config.comms.bindings.values()):
        return name
    if lane := declared.lane_prefixes.get(name.removeprefix('lane:')):
        roles = sorted((r for r, scopes in declared.roles.items()
                        if lane in scopes and r.endswith('-orchestrator')),
                       key=lambda r: (r != f"{lane.partition(':')[2]}-orchestrator", r))
        return roles[0] if roles else f"{lane.partition(':')[2]}-orchestrator"
    # Leads and proxies are named after initiatives and releases no record declares.
    if name.endswith(('-lead', '-proxy', '-backstop')):
        return name
    for suffix in _ROLE_SUFFIXES:
        slug = name.removesuffix(suffix)
        if slug != name and ('lane:' + slug in graph.lane_projects
                             or 'project:' + slug in graph.project_tasks):
            return name
    lanes = ', '.join(sorted(lane.partition(':')[2] for lane in graph.lane_projects)) or 'none declared'
    raise UnknownViewer(f'unknown role {name!r} for --for: use owner, chairman, @login, '
                        f'a declared role or a lane id ({lanes})')


class _Reads:
    """Cached GETs for proofs, receipts and carried loops, within one budget."""

    def __init__(self, read):
        self.read, self.seen = read, {}

    def get(self, path: str) -> dict | None:
        """The object at ``path``; ``None`` when it could not be read."""
        if path not in self.seen:
            if len(self.seen) == INTERVENTION_READS:
                return None
            try:
                payload = self.read(path)
                self.seen[path] = payload if isinstance(payload, dict) else None
            except _READ_ERRORS:
                self.seen[path] = None
        return self.seen[path]


def _carried_posts(posts, boards, reads, end, trusted, owners, codec, gaps) -> list[_Post]:
    """Older posts that newer ones name: a loop outlives the window its first post left."""
    held = {post.url for post in posts}
    wanted = {}  # url -> whether losing it loses a loop
    for post in posts:
        for url in _CARRIED.findall(post.body):
            wanted[url.strip('`<>')] = True
        if post.type == INTERVENTION_TYPE:
            header = codec.header(post.body)
            fields = codec.fields(header['body'].lstrip('\n')) if header else {}
            wanted[fields.get('origin', '').strip('`<>')] = True
            wanted.setdefault(fields.get('request', '').strip('`<>'), False)
    found = []
    for url, loop in wanted.items():
        match = _COMMENT_URL.fullmatch(url)
        if not match or url in held:
            continue
        repository, number, comment = match.groups()
        board, post = f'{repository}#{number}', None
        if board in boards and (payload := reads.get(f'/repos/{repository}/issues/comments/{comment}')):
            try:
                post, _ = _post(payload, board, end, trusted, owners, codec)
            except _READ_ERRORS:
                pass
        if post and post.at < end:
            found.append(post)
        elif loop:
            gaps.append(f'interventions unread: {url} could not be read from a declared board')
    return found


def _interventions(graph, posts, boards, read, since, end, trusted, owners, codec, merged, points,
                   known, starts_unread, gaps, workspace) -> list[InterventionRow]:
    """One row per stall loop. ``points`` holds only what repositories and task
    events show, so no board post proves itself."""
    reads = _Reads(read)
    posts = [*posts, *_carried_posts(posts, boards, reads, end, trusted, owners, codec, gaps)]
    loops: dict = defaultdict(dict)
    for post in posts:
        if post.type != INTERVENTION_TYPE:
            continue
        header, envelope = codec.header(post.body), codec.fields(post.body.lstrip('\n'))
        try:
            if not header or not envelope.get('run'):
                raise ValueError('no run: in the message header')
            record = codec.intervention(codec.fields(header['body'].lstrip('\n')), post.at,
                                        skew=LATE_GRACE)
            unknown = [s for s in record['on'] if s not in graph.scopes and s not in known]
            unknown += [target for kind, target in record['proofs']
                        if kind == 'card' and f'task:{target}' not in known]
            if unknown:
                raise ValueError('unknown scope or card ' + ', '.join(unknown))
        except ValueError as exc:
            gaps.append(f'intervention {post.url}: malformed: {exc}')
            continue
        key = (envelope['run'], record['origin'] or post.url)
        identity = envelope.get('message_id') or post.comment_id
        if identity not in loops[key] or post.at >= loops[key][identity][0].at:
            loops[key][identity] = (post, record)

    def proof(kind, target, posted):
        if kind == 'pr':
            at, source = merged.get(target), target
            if at is None:
                repository, _, number = target.partition('#')
                payload = reads.get(f'/repos/{repository}/pulls/{number}')
                if payload is None:
                    return ProofRow(kind, target, None)
                at = payload.get('merged_at') and instant(payload['merged_at'])
            met = bool(at) and posted < at <= end
            return ProofRow(kind, target, met, at.isoformat() if at else None, source if at else '')
        card = f'task:{target}'
        hit = min(((at, evidence) for held, state, at, evidence in points.every
                   if held == card and state != 'reviewed' and posted < at <= end), default=None)
        if hit:
            return ProofRow(kind, target, True, hit[0].isoformat(), hit[1])
        # An unread start, or history older than this read, cannot show absence.
        unread = posted < since or graph.project_of(card) in starts_unread
        return ProofRow(kind, target, None if unread else False)

    def launched(receipt, posted) -> bool:
        began = posted - LAUNCH_GRACE
        if receipt in known:
            return any(held == receipt and state == 'started' and began <= at <= end
                       for held, state, at, _ in points.every)
        for pattern, kind, path in _LAUNCHES:
            if match := pattern.fullmatch(receipt):
                value = reads.get(f'/repos/{match[1]}/{kind}/{match[2]}')
                try:
                    for key in path:
                        value = value[key]
                    return began <= instant(value) <= end
                except (KeyError, TypeError, ValueError):
                    return False
        return False

    def requested(request, post, run) -> str:
        """The receipt of the open routed ``REQUEST`` this record names, if it is one."""
        header = codec.header(post.body)
        if not request or codec.waiting is None:
            return ''
        asked_at = next((p.at for p in posts if request in (p.url, p.message_id)), post.at)
        waiting = codec.waiting(posts, role=header['from_role'], run=run, now=max(post.at, asked_at))
        return waiting.get(request) or (request if request in waiting.values() else '')

    rows = []
    for (run, origin), attempts in loops.items():
        post, record = max(attempts.values(), key=lambda item: (item[0].at, item[0].comment_id or 0))
        proofs = tuple(proof(kind, target, post.at) for kind, target in record['proofs'])
        request = ''
        if record['receipt'] and launched(record['receipt'], post.at):
            label = 'acted'
        elif request := requested(record['request'], post, run):
            label = 'asked'
        else:
            label = 'reported'
        launcher = post.role or post.author
        owner = record['owner']
        owner = 'owner' if owner and login(owner) in owners else owner or launcher
        due = int((record['deadline'] - end).total_seconds())
        fixed = (max(instant(p.at) for p in proofs)
                 if all(p.met for p in proofs) else None)
        rows.append(InterventionRow(
            id=f'{run}|{origin}', run=run, origin=origin, on_scopes=record['on'],
            stall=short(record['stall'], SUMMARY_LIMIT), do=short(record['do'], SUMMARY_LIMIT),
            launcher=launcher, owner=owner, posted_at=post.at.isoformat(),
            acted_ago_s=max(0, int((end - post.at).total_seconds())),
            deadline=record['deadline'].isoformat(), due_in_s=due,
            state=intervention_state(proofs, due, None, post.edited), kind_label=label,
            proofs=proofs, attempt=len(attempts), ref=record['ref'], receipt=post.url,
            request_receipt=request, workspace=workspace, edited=post.edited,
            fixed_ago_s=None if fixed is None else max(0, int((end - fixed).total_seconds()))))
    rows.sort(key=lambda row: (row.posted_at, row.id))
    return rows


def collect_pulse_events(workspace, *, graph, changes, since: datetime, end: datetime,
                         read, records, board_codec: BoardCodec | None = None,
                         historical: bool = False) -> PulseEventsBundle:
    """Signals between ``since`` and ``end`` for the scopes of ``graph``.

    ``changes`` are the repository changes already read, so nothing is fetched
    twice; ``read`` is the budgeted GitHub GET and ``records`` the workspace's
    loaded records. Without ``board_codec`` no board is read, and a gap says so.
    ``historical`` skips what only the present can answer: which open pull
    requests are green and awaiting review.
    """
    name = graph.workspace
    entries = workspace.repositories.entries
    repository = next((repo.ref for repo in entries), '')
    top = _repository_root(workspace.root)
    owners = _owner_logins(top)
    declared = _declarations(workspace, graph, records, repository, board_codec)
    gaps: list[str] = []
    merged = {c.id: c.at for c in changes
              if c.step in ('accepted', 'live') and not c.promoted and '#' in c.id}
    # Whoever merged here holds write access, so their posts are trusted too.
    trusted = declared.trusted | {login(c.merger) for c in changes if c.merger}

    pulls = _open_pulls(graph, changes, end)
    review_gaps: list[str] = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        # Boards and open reviews are independent reads.
        review = None if historical else pool.submit(_review_state, pulls, read, owners, end,
                                                     review_gaps)
        posts, answered = [], set()
        if board_codec is None:
            gaps.append('board posts unread: no board parser was bound')
        elif not declared.boards:
            gaps.append('no board declared: wakes, asks and blockers unread')
        else:
            posts, answered = _read_posts(declared.boards, read, since, end, trusted, owners,
                                          board_codec, gaps)
    # What someone says they are doing about a stall is not the stalled scope
    # speaking, starting a card or keeping a ledger.
    signals = [post for post in posts if post.type != INTERVENTION_TYPE]
    wakes, heard = _wakes(graph, declared, signals)
    listening = {scope for board in answered for scope in declared.boards[board]}
    listening.update(heard)

    if review is None:
        notes, awaiting = {key: 'draft' for key, pull in pulls.items() if pull['draft']}, {}
        for key, pull in pulls.items():
            repo, _, number = key.partition('#')
            pull['url'] = pull['url'] or f'https://github.com/{repo}/pull/{number}'
        gaps.append('review state (checks, requested reviewers) is not readable at a past instant')
    else:
        notes, awaiting = review.result()
        gaps.extend(review_gaps)

    newest, named = _loops(signals)
    asks = _loop_asks(graph, declared, newest, owners, pulls, merged, end, name)
    asks = _with_awaiting(asks, awaiting, pulls, end, name)
    asks.sort(key=lambda ask: (ask.deadline or '~', ask.since or '~', ask.ref, ask.action))

    index, known = defaultdict(list), set()
    for tasks in graph.project_tasks.values():
        for card in tasks:
            index[card.partition('/')[2]].append(card)
            known.add(card)
    points = _Points()
    carded = {project for project, tasks in graph.project_tasks.items() if tasks}
    event_states, event_projects = _task_events(
        workspace, {project.partition(':')[2] for project in carded}, end, points, gaps)
    starts_unread = carded - event_projects
    if starts_unread and not event_projects:
        gaps.append('task-event refs not on remote: card starts are unread')
    elif starts_unread:
        have = ', '.join(sorted(p.partition(':')[2] for p in event_projects)[:5])
        gaps.append(f'task-event refs not on remote for {len(starts_unread)} projects: '
                    f'card starts are read for {have} only')
    paths, rows, progress = _task_tables(workspace, graph, records)
    committed = _git_ticks(workspace, {p: paths[p] for p in sorted(progress - event_projects)},
                           since, end, points, repository, gaps)
    ticks_unread = carded - event_projects - committed
    _change_points(graph, changes, known, points)
    interventions = []
    if answered and board_codec.intervention:
        interventions = _interventions(graph, posts, declared.boards, read, since, end, trusted,
                                       owners, board_codec, merged, points, known, starts_unread,
                                       gaps, name)
    _board_points(graph, declared, signals, index, known, points)
    cards = _card_rows(graph, rows, event_states, points, changes, pulls, notes, since)
    by_id = {*merged, *pulls}
    checkpoints = [
        CardCheckpoint(card=card.partition('/')[2], project='project:' + card[5:].partition('/')[0],
                       state=state, evidence=evidence, at=at.isoformat(),
                       pr=pr if pr in by_id else None, verdict=verdict, workspace=name)
        for (card, state, verdict, _), (at, evidence, pr) in points.rows.items()
        if card in known and since <= at < end]
    checkpoints.sort(key=lambda row: (row.at, row.project, row.card, row.state))

    lane_ledgers = {ref.partition(':')[0]: scope for (_, _, role), refs in named.items()
                    if (scope := declared.scope_of(graph, role)) in graph.lane_projects
                    for ref in refs}
    landed_by = []
    for change in changes:
        if change.step not in ('accepted', 'live') or change.promoted or not since <= change.at < end:
            continue
        owner = change_owner(graph, change.scope)
        prefix, slash, _ = change.branch.partition('/')
        lander = (slash and declared.lane_prefixes.get(prefix)) or lane_ledgers.get(change.id)
        if owner and lander and lander != owner:
            landed_by.append((lander, change.id))

    return PulseEventsBundle(
        asks=tuple(asks),
        blockers=tuple(_blockers(graph, declared, signals,
                                 board_codec.resolutions if board_codec else (), owners, name)),
        stale_waits=tuple(_stale_waits(graph, declared.waiting, merged, read, end, repository,
                                       workspace.root.relative_to(top))),
        cards=tuple(cards), checkpoints=tuple(checkpoints),
        wakes=tuple(wakes) if answered else None,
        last_heard=tuple((scope, at.isoformat()) for scope, at in heard.items()),
        gaps=tuple(gaps), listening=frozenset(listening), notes=tuple(notes.items()),
        awaiting=frozenset(awaiting), landed_by=tuple(dict.fromkeys(landed_by)),
        starts_unread=frozenset(starts_unread), ticks_unread=frozenset(ticks_unread),
        interventions=tuple(interventions),
        boards_unread=len(declared.boards) - len(answered) if board_codec and declared.boards
        else None)
