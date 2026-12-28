"""Board, tick and task signals behind ``otto pulse``, and the ``otto.pulse/2`` document.

The types here are the contract between the reader that fills them and the
renderer that reads their JSON. ``tests/fixtures/pulse_v2_sample.json`` is a
sample of each zoom and round-trips through :class:`PulseV2`. ``otto pulse``
still emits ``otto.pulse/1``; :func:`collect_pulse_events` reads nothing yet.

Document rules:

* Instants are ISO-8601 with an offset; ages are whole seconds at
  ``generated_at``. ``None`` is unread or unknown, never ``0``.
* ``windows`` names the columns, narrowest first, each ending at
  ``generated_at``; every row's ``windows`` follows that order.
* A change, open pull request or signal is stored once, in its top-level table;
  rows refer to changes by ``id``. ``changes`` holds the merges of the widest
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
  work. A project or task has no children: its cards are its ``checkpoints``.
* Children need not sum to ``summary``: a lead's wakes belong to no child, and a
  lane's work for others is not in the lane's own counts.
* ``checkpoints`` holds one row per card transition, oldest first. A card reads
  as its latest row other than ``ticked``.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

from .surfaces import Change

PULSE_SCHEMA_V2 = 'otto.pulse/2'
#: The default columns, narrowest first.
WINDOWS = ('1h', '3h', '24h')
#: A row's one-word reading. ``NEEDS YOU`` outranks the rest; ``IDLE`` was heard
#: from but merged nothing lately; ``SILENT`` has not been heard from.
STATES = ('NEEDS YOU', 'JAMMED', 'MOVING', 'SILENT', 'DARK', 'SPINNING', 'GATED', 'QUIET',
          'IDLE', 'DRY', 'UNKNOWN')
SCOPE_KINDS = ('workspace', 'release', 'lane', 'project', 'task', 'unplaced')
CHECKPOINT_STATES = ('started', 'landed', 'reviewed', 'ticked')
VERDICTS = ('ACCEPT', 'HOLD')
#: A serialised :class:`Change` (every field a reader shows) plus its ``owner``.
CHANGE_ROW_KEYS = ('id', 'pr_number', 'title', 'url', 'step', 'at', 'scope', 'owner', 'role',
                   'branch', 'base', 'release', 'author', 'merger', 'draft', 'promoted',
                   'attribution_basis')


@dataclass(frozen=True)
class OwnerNeed:
    """Something only the owner can move: ``effect`` is what their action does."""

    ref: str
    summary: str
    age_s: int | None
    effect: str
    source: str
    scope: str | None = None


@dataclass(frozen=True)
class CardCheckpoint:
    """One card transition. ``state`` is one of :data:`CHECKPOINT_STATES`, ``verdict``
    one of :data:`VERDICTS` on a ``reviewed`` row, and ``pr`` a change ``id``."""

    card: str
    project: str
    state: str
    evidence: str
    at: str | None = None
    pr: str | None = None
    verdict: str | None = None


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
    requests it owns; ``active=False`` rows are folded away unless asked for."""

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


@dataclass(frozen=True)
class PulseEventsBundle:
    """What one read of boards, ticks and task records observed.

    ``checkpoints`` is every transition read, oldest first. ``wakes`` is one
    ``(lane scope, instant)`` per wake, or ``None`` when no wake source was read;
    ``last_heard`` is ``(scope, instant)`` of each scope's latest post. ``gaps``
    names what could not be read.
    """

    needs_you: tuple[OwnerNeed, ...] = ()
    blockers: tuple[BlockerItem, ...] = ()
    stale_waits: tuple[StaleWait, ...] = ()
    checkpoints: tuple[CardCheckpoint, ...] = ()
    wakes: tuple[tuple[str, str], ...] | None = None
    last_heard: tuple[tuple[str, str], ...] = ()
    gaps: tuple[str, ...] = ()


@dataclass(frozen=True)
class PulseV2:
    """One ``otto.pulse/2`` document. ``cards_total`` is set for a project's cards;
    ``elapsed_s`` is what the read cost."""

    scope: str
    generated_at: str
    windows: tuple[str, ...]
    summary: ChildRow
    children: tuple[ChildRow, ...] = ()
    changes: tuple[dict, ...] = ()
    open_prs: tuple[dict, ...] = ()
    needs_you: tuple[OwnerNeed, ...] = ()
    blockers: tuple[BlockerItem, ...] = ()
    stale_waits: tuple[StaleWait, ...] = ()
    checkpoints: tuple[CardCheckpoint, ...] = ()
    gaps: tuple[str, ...] = ()
    cards_total: int | None = None
    elapsed_s: float | None = None

    def to_dict(self) -> dict:
        """The JSON object; tuples serialise as arrays."""
        return dict(schema=PULSE_SCHEMA_V2, **asdict(self))


def change_row(change: Change, *, owner: str | None = None) -> dict:
    """``change`` as a ``changes`` or ``open_prs`` row."""
    row = {key: owner if key == 'owner' else getattr(change, key) for key in CHANGE_ROW_KEYS}
    row['at'] = change.at.isoformat()
    return row


def collect_pulse_events(workspace, *, graph, changes, since: datetime, end: datetime,
                         read) -> PulseEventsBundle:
    """Signals between ``since`` and ``end`` for the scopes of ``graph``.

    ``changes`` are the repository changes already read, so nothing is fetched
    twice; ``read`` is the budgeted GitHub GET. Reads nothing yet: the empty
    bundle says so, its ``wakes`` being ``None``.
    """
    return PulseEventsBundle()
