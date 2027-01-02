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
* Windows cut events only. Where a card, pull request or ask stands now is read
  from the same evidence whatever the window: at least :data:`STATE_LOOKBACK`
  of repositories and boards, every task event and the newest page of each board.
* An emitted workspace document stays under 100 KB: emit :meth:`PulseV2.to_json`.
  The object, and so a render of it, stays whole; only the emitted copy is
  trimmed, record merges and inactive pull requests first, ``omitted`` counting
  what it compacted or dropped. No count is lost, and no scope row anything moved
  in or waits on. ``to_json(full=True)`` trims nothing.
* A change, open pull request, card or signal is stored once, in its top-level
  table; rows refer to changes and cards by ``id``. ``changes`` holds the merges of the widest
  window, newest first; ``open_prs`` the pull requests open at
  ``generated_at``, oldest first. Both use :data:`CHANGE_ROW_KEYS`; an open row
  adds ``note``, why it is still open (empty when nothing is known).
* A change counts once, for its owner. A change row's ``owner`` is the lane, else
  the project, whose counts include it; ``None`` is unplaced. A scope that landed
  another owner's change lists its id in ``landed_for_others`` and does not count it.
* ``summary`` is the document scope's own row. ``children``: for a workspace,
  one ``release`` row per release, then its lane rows (``parent`` the release),
  then projects no lane carries, then ``unplaced`` rows (``parent`` the release
  their work names, else ``None``). A release row is the subtotal of the other
  rows whose ``parent`` it is. For a release, its lane rows, unlaned member
  projects and ``unplaced`` row. For a lane, its projects, an ``unplaced`` row for
  work naming no project, then one row per other owner's project it landed work
  for, whose ``parent`` is not this lane and which counts only that work. A
  project or task has no children: its rows are its cards.
* A project two lanes carry counts for the lane of the change's own release, else
  the one active lane; where neither picks one, the change is ``unplaced``.
* Merged and open pull request counts of a row's direct children, release rows
  and foreign project rows aside, add up to its own. Wakes do not: a lead's
  belong to no child.
* ``cards`` holds every card that is in progress or has a checkpoint in the
  document, and at project and task zoom every card. A row's ``card_ids`` are the
  ones it covers, owned as changes are, so a reader opens any row down to its
  cards without another read.
* ``checkpoints`` holds one row per card transition, oldest first; a card's
  latest row other than ``ticked`` carries its evidence and verdict. ``evidence``
  never carries a clock reading. A card still running keeps the rows that say so,
  however old.
* ``asks`` holds every open ask of any role, most urgent first: ``LOOP:`` lines,
  unanswered ``REQUEST`` and ``BLOCKED`` posts, green pull requests awaiting the
  owner and what parks an active project. An ask whose ``lead`` is ``viewer``
  needs the viewer; a ``watcher`` is only told. ``owners`` are role names as
  posted, the owner's handle reading ``owner``. ``lead`` is the first named owner
  (the owner for a pull request only they can merge) and ``watchers`` the others.
  A ``LOOP:`` obligation is one ask per whole key and lead; copies posted by
  several ledgers merge, and ``sources`` then lists each copy's receipt.
* An open pull request's ``review_state`` is one of :data:`REVIEW_STATES`, the
  empty string until a reader can record one, and a row's ``jammed_by`` the change
  ``id`` holding it ``JAMMED``: a product review open over a day, still moving,
  while the row merged no product. ``overdue_jams`` then lists every such review
  whose changed paths were read, oldest first, as ``{id, base_ref}``: one that was
  read only as an unread diff is no proof and never heads, or joins, a jam.
* A row's ``waiting_projects_count`` counts its projects parked on something, and
  ``heard_read`` says every board speaking for it was read whole, so a null
  ``last_heard_s`` is silence rather than an unread board.
* ``dropped`` holds, per ledger author, the open ``LOOP:`` obligations its newer
  ledger left out: a finding for that author, never a gap or an unread count.
* ``starts_unread`` and ``ticks_unread`` name the projects (``project:<slug>``, sorted, each
  once) inside the document's scope whose card starts or ticks were not wholly covered, so
  a count over them is at best a floor; they are absent when the scope is covered. A gap
  about them names only these, never a project outside the scope.
* ``started_known`` is ``False`` when card custody (claims) was not observed for every
  project the document covers, so its summary's ``in_progress_cards`` is a lower bound;
  ``omitted`` counts the rows :meth:`PulseV2.to_json` dropped, per table.
* A window's ``cards_started`` counts a card only from the first task branch or pull
  request linked to it. A claim, a ``GO``, an ``ADMIT START`` line or a ``did-ref`` is
  custody or permission, never execution, so the count is always a lower bound
  (``cards_started_floor``) and reads ``null`` only when the scope holds no project.
* A row's ``progress`` (:class:`CardProgress`) is ``done`` of ``total`` cards, counting a
  card done only once its own status is a ticked box; a card that merely releases a
  dependent is not. It is omitted where no task table of the scope was read.
* ``host_tooling`` is the *other* answer about the host ``host_healthy`` observes: the
  tooling on it, ``ready``, ``failed`` or ``unknown``, and absent when the read carried
  no readiness record. A reachable, running host with failed tooling is still
  ``host_healthy`` ``True``, so the two are never read as one.
* An ``otto.pulse.portfolio/1`` document (:class:`PortfolioDocument`) is one row per
  workspace read, plus the viewer's asks and the stalls across them. It also folds up
  each workspace's ``obligations`` rows, namespaced by their workspace, and the
  workspaces whose host tooling failed or was never proven.
* ``workspace`` names the workspace on the document and on every signal row, so a
  hub merging documents can tell them apart. An ask's ``id``, else its ``receipt``,
  identifies it across reads. An empty ``workspace`` or ``id`` is omitted.
* ``interventions`` holds one row per stall loop, the latest attempt: what was
  done about a stall and whether the proof it named has come true. An
  ``INTERVENTION`` post is never heard from its author's scope, so it cannot
  make a silent scope look alive. A row's ``action`` is what is recorded about it
  and ``action_ids`` the interventions on it or, under it, not working.
* ``boards_unread`` counts the scope's declared boards not read whole; ``None`` is
  that no board of it was read at all.
* Every key below is additive to ``otto.pulse/2`` and omitted while empty, so
  absent is "nothing to say or not computed" and never a counted zero: a row's
  ``flow`` (:class:`CardFlow`) and ``bottleneck_ids``; a window's
  ``merged_direct``, ``cards_started_floor``, ``cards_ticked_floor``, ``cards_claimed``
  and ``cards_claimed_floor``; a row's ``progress``; a change row's
  ``landing``; an open row's :class:`OpenPull`
  keys; and the document's :data:`OPTIONAL_DOCUMENT_KEYS`.
* ``bottlenecks`` says what a scope's movement hides. It is its own axis and
  changes no row's ``state``. Each is stored once, in :func:`bottleneck_order`,
  and every ``bottleneck_ids`` entry names one listed, in a trimmed copy too.
* ``joins`` are maintenance merges between branches, kept apart from ``changes``:
  they reach no merged, record, direct, card or path count.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import partial
from inspect import getattr_static
import json
import os
from pathlib import Path
import re
import subprocess
from typing import NamedTuple

from .core.observations import (CHECK_KINDS, CHECK_STATES, CONFLICTING, MERGEABLE, ActivityRecord,
                                ActivitySnapshot, BranchCheck, BranchChecksPort, CheckContext,
                                JoinRecord)
from .core.board_codec import BoardFormatError, parse_message
from .core.task_text import LocatedError, read_task_rows
from .git import git_result
from .policies import resolve_project_lane
from .pulse_expected import ExpectedDispatchFinding
from .pulse_claims import BoardClaim, Explanation, extract_board_claims, resolved_ref as _resolved_ref
from .surfaces import STEPS, Change, instant
from .task_events import (REF_PREFIX, REVIEWED, TaskEventError, TaskEventStore, is_complete,
                          fold_task_events, project_task_states, workspace_remote)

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
#: Where a card stands now; ``in_progress`` is started and neither landed nor
#: reviewed, ``in_review`` has an open, live, non-draft product pull request.
CARD_STATES = ('todo', 'in_progress', 'in_review', 'landed', 'reviewed')
#: How far back repositories and boards are read for where things stand now,
#: however narrow the window.
STATE_LOOKBACK = timedelta(hours=72)
#: How long a product review stays open before it can hold a row ``JAMMED``.
OVERDUE = timedelta(hours=24)
#: A role posts its ``LOOP:`` ledger at each wake; one older than this is stale.
LEDGER_AGE = timedelta(hours=24)
VERDICTS = ('ACCEPT', 'HOLD')
#: What work queues behind while a scope still moves: one ``card``'s fan-out, a
#: ``serial`` chain, ``ready`` cards nobody takes, one login's ``review``, a red
#: ``base`` or a ``gate`` several lanes report.
BOTTLENECK_KINDS = ('card', 'serial', 'ready', 'review', 'base', 'gate', 'drag')
#: Why a bottleneck is listed but not loud: its project is not worked (``idle``),
#: its head has been in hand a day or less (``in_hand``), the head's last
#: dependency only just cleared (``just_unblocked``), its plan declares it
#: ``serial``, or a louder wait, block or stall already covers it
#: (``explained``), or, for a ``drag``, the handoff already ended (``closed``).
#: ``''`` on every loud one.
QUIET_REASONS = ('', 'idle', 'in_hand', 'just_unblocked', 'serial', 'explained', 'closed')
#: :class:`CardFlow`'s buckets, which a bottleneck's ``head_state`` also names.
FLOW_BUCKETS = ('to_tick', 'review', 'running', 'parked', 'check', 'waiting', 'ready', 'idle')
#: What a red head's failures are compared against: ``base`` also red on its base,
#: ``own`` passed on it, ``''`` unproven.
CHECK_BASES = ('', 'base', 'own')
INTERVENTION_TYPE = 'INTERVENTION'
#: ``pr`` a merge, ``closed`` a closure without one, ``card`` a start or landing.
PROOF_KINDS = ('pr', 'closed', 'card')
INTERVENTION_STATES = ('ACTING', 'MISSED', 'WORKED', 'UNKNOWN')
#: The order an intervention list reads in: what failed first, what worked last.
_STATE_ORDER = ('MISSED', 'ACTING', 'UNKNOWN', 'WORKED')
#: ``acted`` proves the launch, ``asked`` an open routed request; ``reported`` neither.
INTERVENTION_LABELS = ('acted', 'reported', 'asked')
#: Clock skew a deadline is forgiven before it reads ``LATE``.
LATE_GRACE = timedelta(minutes=2)
#: How long before its post a launch receipt may be dated.
LAUNCH_GRACE = timedelta(hours=1)
#: The GitHub reads proofs, launch receipts and carried loops may spend.
INTERVENTION_READS = 20
#: How many ``origin:`` links one repeat is followed back through to its first attempt.
ORIGIN_HOPS = 10
#: How long a ``WORKED`` intervention stays on the compact layout.
WORKED_SHOWN = timedelta(hours=3)
#: Row states that are a stall with or without anyone acting on them.
STALLED_STATES = ('JAMMED', 'SILENT', 'DARK', 'SPINNING')
NO_ACTION = 'NO RECORDED ACTION'
ACTION_UNKNOWN = 'acting: unknown'
#: What a claim reads when it names no claimant.
CLAIMANT_UNKNOWN = 'UNKNOWN'
#: A serialised :class:`Change` (every field a reader shows) plus its ``owner``. A
#: row carries ``landing`` beside them only when the change has one.
CHANGE_ROW_KEYS = ('id', 'pr_number', 'title', 'url', 'step', 'at', 'scope', 'owner', 'role',
                   'branch', 'base', 'release', 'author', 'merger', 'draft', 'promoted',
                   'attribution_basis')
#: Document keys emitted only when they say something.
OPTIONAL_DOCUMENT_KEYS = ('dropped', 'bottlenecks', 'base_checks', 'joins', 'unowned',
                          'tool_faults_24h', 'accountability', 'accountability_evidence', 'concerns',
                          'obligations', 'expected_dispatches', 'expected_dispatch_coverage',
                          'host_healthy', 'host_tooling', 'starts_unread', 'ticks_unread')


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
    #: The receipt of every copy merged into this ask; empty when it has one.
    sources: tuple[str, ...] = ()
    #: Who the ledger names as holding the claim, ``UNKNOWN`` when it names none; empty
    #: for an ask no ledger line made. ``deadline`` of a ``LOOP:`` ask is its original
    #: due time, locked when first stated, and ``attempt_deadline`` the later attempt's own.
    claimant: str = ''
    attempt_deadline: str | None = None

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
    #: On a ``started`` row: it is the first task branch or pull request linked to the card,
    #: the only evidence a window's ``cards_started`` counts. A claim, ``GO`` or ``did-ref``
    #: row is custody, never linked. Omitted from the JSON while ``False``.
    linked: bool = False


@dataclass(frozen=True)
class BlockerItem:
    """A posted block, or the aggregate a check-in reports; resolved only once recovery is
    stated: a ``resolved:`` line naming it, or its reporter's own ``blocked=0``. An answer
    leaves it open."""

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

    ``receipt`` is the post itself and ``origin`` the first attempt's post, reached
    through the ``origin:`` links; ``attempt`` counts the distinct records read for
    the loop. ``lineage_unknown`` means a link could not be verified, so
    ``attempt`` is only a lower bound. ``still`` names the stall that still holds,
    empty when it cleared or is unknown; ``fixed_ago_s`` ages the last proof once
    all of them are met. ``deadline`` is the first attempt's, locked when the loop was
    first recorded, and ``due_in_s`` is negative past it: a replacement cannot read
    on time what already missed. Where the first attempt cannot be verified the latest
    attempt's own deadline stands. An ``edited``
    record is ``UNKNOWN``, so a deadline cannot be moved unseen, and it joins no
    loop by what it claims.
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
    lineage_unknown: bool = False
    #: Who the record names as holding the claim, ``UNKNOWN`` when it names none.
    claimant: str = ''
    #: The latest attempt's own deadline, when it is not ``deadline``: a replacement's
    #: new deadline stands beside the loop's original one and never in its place.
    attempt_deadline: str | None = None


@dataclass(frozen=True)
class DroppedRow:
    """The open ``LOOP:`` obligations ``sender`` left out of its newer ledger,
    newest first; ``latest`` is the ledger that dropped the newest."""

    sender: str
    refs: tuple[str, ...]
    latest: str
    summary: str


@dataclass(frozen=True)
class StaleWait:
    """An authored wait on a pull request that has since merged; ``source`` repairs it."""

    scope: str
    ref: str
    merged_at: str
    source: str


@dataclass(frozen=True)
class CardFlow:
    """Where a row's open cards stand at ``generated_at``, each in exactly one
    bucket of :data:`FLOW_BUCKETS`; completed and removed cards are in none.

    A card of a queued, paused or finished project is ``idle`` and nothing else.
    ``ready`` means startable by the task table. ``running_floor`` marks
    ``running`` a lower bound, card starts being unread. ``unread_projects``
    names the projects whose task table could not be read: while it names any,
    every count is a lower bound.
    """

    ready: int = 0
    running: int = 0
    review: int = 0
    waiting: int = 0
    check: int = 0
    to_tick: int = 0
    parked: int = 0
    idle: int = 0
    running_floor: bool = False
    unread_projects: tuple[str, ...] = ()


#: The two handoffs ``drag`` measures, and their screening budgets (not deadlines).
HANDOFF_STAGES = ('dispatch', 'decision')
DISPATCH_BUDGET = timedelta(minutes=120)
DECISION_BUDGET = timedelta(minutes=60)
#: How long an ended breach stays listed (quietly), whatever the display windows.
DRAG_RECENT = timedelta(hours=12)
#: A receipt's place in a handoff: ``open`` starts it, ``close`` is its exit (a reservation, an
#: ``ACCEPT`` or ``HOLD``), ``end`` withdraws it, ``pause``/``resume`` bracket an evidenced pause.
HANDOFF_PHASES = ('open', 'close', 'end', 'pause', 'resume')
#: The pauses that stop the eligible clock, and nothing else does.
PAUSE_KINDS = ('dependency', 'authorization', 'custody', 'deferral', 'gpu', 'review')


@dataclass(frozen=True)
class HandoffReceipt:
    """One typed receipt of a handoff, as an original source stated it.

    ``at`` is the provider's own time, never the read's. ``task`` is the canonical
    ``task:<project>/<card>``. A handoff is joined by ``(workspace, task, stage, run,
    chain, head)``: a field one side leaves empty joins anything, two different non-empty
    values never join, and a retry (another run or head) is a handoff of its own.

    * ``open``: ``at`` is when the obligation was stated and ``after`` the later instant
      its stated prerequisites cleared (a conditional release). ``deadline`` is an
      explicitly authorized later budget end. ``qualifies`` is ``False`` for a draft with
      no explicit inspection handoff, which opens nothing.
    * ``close``, ``end``: the exit, or a withdrawal or replacement.
    * ``pause``/``resume``: ``pause`` names one of :data:`PAUSE_KINDS`; an empty one is
      unclassified and leaves eligibility unproven. ``verified`` is ``False`` for an
      edited or ambiguous receipt, which counts for nothing it asserts.
    """

    task: str
    stage: str
    phase: str
    at: str
    ref: str = ''
    actor: str = ''
    run: str = ''
    chain: str = ''
    head: str = ''
    pause: str = ''
    after: str = ''
    deadline: str = ''
    qualifies: bool = True
    verified: bool = True
    workspace: str = ''

    def __post_init__(self):
        if (self.stage not in HANDOFF_STAGES or self.phase not in HANDOFF_PHASES
                or self.pause and self.pause not in PAUSE_KINDS):
            raise ValueError(f'invalid handoff receipt {self.task} {self.stage} {self.phase}')


@dataclass(frozen=True)
class Drag:
    """The measured clocks of one ``drag`` bottleneck.

    ``gross_s`` runs from the opening to the exit (``closed_at``) or, while open, to the
    read. ``eligible_s`` is ``gross_s`` less the union of the evidenced pauses, ``None``
    when that is not proven: the handoff then reads as measured, attribution unknown.
    ``budget_s`` is the screening budget it was judged against.
    """

    task: str
    stage: str
    opened_at: str
    closed_at: str | None
    gross_s: int
    eligible_s: int | None
    budget_s: int


@dataclass(frozen=True)
class Bottleneck:
    """One thing work queues behind. ``id`` is ``<kind>:<subject>``, the same at
    every zoom; a portfolio tells workspaces apart by ``workspace``.

    ``scope`` is the one scope that owns it and ``subject`` what holds, with
    ``held`` what waits behind it:

    ========= ================================== ======================================
    kind      subject (``scope``)                 ``held`` · ``refs``
    ========= ================================== ======================================
    card      head ``task:<project>/<card>``      open cards behind it · evidence
    serial    head ``task:<project>/<card>``      open cards behind it · evidence
    ready     the scope                           ready cards · the cards taken in 24h
    review    ``<scope>@<login>``                 live PRs waiting on it · their ids
    base      ``<repo>@<branch>``                 live PRs targeting it · their ids
    gate      ``<release or workspace>|<key>``    lanes reporting it · their receipts
    drag      ``<task>|<stage>|<opening ref>``    0 · the opening and closing receipts
    ========= ================================== ======================================

    A ``drag`` is one handoff (``dispatch``: authorization to reservation; ``decision``:
    submitted READY-PROOF to the first ACCEPT or HOLD) that ran past its screening budget.
    Its :class:`Drag` carries the measured clocks; ``head_age_s`` and ``held`` say nothing
    of it. It is ``loud`` only while open with verified eligible seconds over budget; open
    with eligibility unproven it is ``provisional`` (measured, attribution unknown), and an
    ended one is quiet (``closed``).

    ``frees_now`` names the cards that start the moment the head lands, ``steps``
    the longest chain counting the head (``0`` for a kind with no chain) and
    ``joint_gate`` that cards wait behind it but none starts on it alone.
    ``head_state`` is the head card's :data:`FLOW_BUCKETS` bucket and
    ``head_age_s`` how long it has stood (for a ``base``, since it was seen red);
    ``None`` is unread. ``merged_on_path`` counts the widest window's product
    landings on the head or a card behind it, a lower bound while
    ``merged_on_path_incomplete``. ``provisional`` rests on unread evidence.
    Only a ``loud`` one is advice to act on; ``quiet_reason`` says why another
    is not. ``serial_reason`` is the authored ``**Serial:**`` reason of one quieted
    ``serial``, omitted when empty.
    """

    id: str
    kind: str
    scope: str
    subject: str
    held: int = 0
    frees_now: tuple[str, ...] = ()
    steps: int = 0
    head_state: str = ''
    head_age_s: int | None = None
    merged_on_path: int = 0
    merged_on_path_incomplete: bool = False
    joint_gate: bool = False
    provisional: bool = False
    loud: bool = False
    quiet_reason: str = ''
    refs: tuple[str, ...] = ()
    workspace: str = ''
    serial_reason: str = ''
    drag: Drag | None = None

    def __post_init__(self):
        if (self.kind not in BOTTLENECK_KINDS or self.id != f'{self.kind}:{self.subject}'
                or self.head_state not in ('', *FLOW_BUCKETS)
                or self.quiet_reason not in QUIET_REASONS or self.loud and self.quiet_reason):
            raise ValueError(f'invalid bottleneck {self.id}')


#: Which kind reads first among bottlenecks equally loud: a red base and a shared
#: gate stop the most work.
_KIND_RANK = ('base', 'gate', 'card', 'serial', 'drag', 'review', 'ready')


def drag_excess(drag) -> int:
    """How far a drag is over its budget: the eligible seconds where proven, else the gross."""
    get = drag.get if isinstance(drag, Mapping) else lambda key: getattr(drag, key)
    measured = get('eligible_s')
    return int((get('gross_s') if measured is None else measured) - get('budget_s'))


def bottleneck_order(row) -> tuple:
    """The sort key of a listed bottleneck, as a mapping: loud first, then kind,
    then the most held. A ``drag`` holds no cards: its open ones read first, the most over
    budget first, and an ended one after them, the latest first."""
    drag = row.get('drag')
    closed = None
    if drag:
        closed = drag.get('closed_at') if isinstance(drag, Mapping) else drag.closed_at
    return (not row['loud'], _KIND_RANK.index(row['kind']), -row['held'], bool(closed),
            -drag_excess(drag) if drag and not closed else 0,
            -datetime.fromisoformat(closed).timestamp() if closed else 0,
            row.get('workspace', ''), row['id'])


def obligation_order(row) -> tuple:
    """The sort key of one obligation, mapping or record: loud first, then overdue,
    then the widest wait, then its original due time.

    The order :func:`otto.pulse._obligations` leaves a document's own list in, so a
    portfolio of several workspaces reads its rows in the one order a reader sorts by.
    ``workspace`` and ``id`` break ties, so two workspaces reading one board sort
    repeatably and no wait is read twice.
    """
    return (not row['loud'], not row['overdue'], -int(row['impact'] or 1),
            row.get('due') or '~', row.get('workspace') or '', row['id'])


@dataclass(frozen=True)
class UnownedScope:
    """A project with work and nobody carrying it: active with no lane or owner,
    or queued with pull requests open. ``status`` is its record's."""

    scope: str
    status: str
    open_prs: int = 0


@dataclass(frozen=True)
class OpenPull:
    """What an ``open_prs`` row says beyond its change, ``note`` and
    ``review_state``; each key is omitted while empty.

    ``checks`` is the head commit's CI, not merge eligibility; ``None`` is unread
    or no check reported. ``checks_basis`` (:data:`CHECK_BASES`) is set only on a
    ``FAILURE`` naming ``failing_contexts``: ``base`` when the complete failing
    set also fails on the base, ``own`` when one of them passed there. It never
    says whose fault a failure is. ``head_committed_at`` is the head commit's own
    time. ``pushed_at`` is set only from a push event matched to that head.
    """

    checks: str | None = None
    checks_basis: str = ''
    failing_contexts: tuple[str, ...] = ()
    head_committed_at: str | None = None
    pushed_at: str | None = None

    def __post_init__(self):
        if (self.checks not in CHECK_STATES or self.checks_basis not in CHECK_BASES
                or self.checks_basis and (self.checks != 'FAILURE' or not self.failing_contexts)):
            raise ValueError(f'invalid open pull request checks {self.checks!r} {self.checks_basis!r}')


@dataclass(frozen=True)
class WindowCounts:
    """One scope's counts in one window.

    ``merged_product`` and ``merged_records`` are deliverable and control merges.
    ``merged_main`` and ``merged_release`` split ``merged_product`` by whether it
    reached the trunk, and ``merged_direct`` is the part of it pushed without a
    pull request. Cards count distinct checkpoint cards; verdicts count
    checkpoint rows. ``partial`` makes every number a lower bound.
    ``cards_started_floor`` and ``cards_ticked_floor`` mark that one count a lower
    bound because a project in the scope is not wholly covered for it; a ``None``
    count is one nothing could observe. Each window is judged on its own evidence, so
    a narrow window nothing in it could count reads ``None`` where a wider one that
    found a hit reads a floor. ``cards_claimed`` is custody (a ``claim`` event), apart
    from ``cards_started`` (the first linked task branch or pull request, always a
    lower bound) and ``cards_ticked`` (acceptance).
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
    merged_direct: int = 0
    cards_started_floor: bool = False
    cards_ticked_floor: bool = False
    #: Distinct cards with an explicit ``claim`` task event in the window, counted before
    #: the earliest checkpoint of each card is kept: custody, never started work, and
    #: never added to ``cards_started``. ``None`` where no event log covers the scope, and
    #: ``cards_claimed_floor`` where only some of its projects' logs were read.
    cards_claimed: int | None = None
    cards_claimed_floor: bool = False

    def __post_init__(self):
        if not 0 <= self.merged_direct <= self.merged_product:
            raise ValueError(f'{self.window}: merged_direct is not a part of merged_product')


@dataclass(frozen=True)
class CardProgress:
    """``done`` of ``total`` cards of a scope, each counted once.

    A card is done only when its own status is a ticked box: releasing a dependent
    (a consumed ``HOLD`` whose fix rows are ticked) is not acceptance. Removed cards
    are in neither number. ``pct`` is ``done / total`` to one decimal, rounded half
    up from the integers, and ``None`` with no cards. ``partial`` marks that a
    project of the scope had no readable task table, so both numbers leave it out.
    """

    done: int
    total: int
    pct: float | None = None
    partial: bool = False

    def __post_init__(self):
        if not 0 <= self.done <= self.total:
            raise ValueError(f'progress {self.done}/{self.total}: done is not a part of total')

    @classmethod
    def of(cls, done: int, total: int, partial: bool = False) -> 'CardProgress':
        tenths = (2000 * done + total) // (2 * total) if total else None
        return cls(done, total, None if tenths is None else tenths / 10, partial)


def progress_text(progress) -> str:
    """``2/4 (50.0%)``; ``0/0`` with no cards; ``≥`` when a project was unread. Takes a
    :class:`CardProgress` or its JSON object."""
    get = progress.get if isinstance(progress, dict) else lambda key: getattr(progress, key)
    pct = get('pct')
    text = f"{get('done')}/{get('total')}" + ('' if pct is None else f' ({pct:.1f}%)')
    return f'\u2265{text}' if get('partial') else text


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
    #: Every proven overdue review while the row is ``JAMMED``, ``jammed_by`` first.
    overdue_jams: tuple[dict, ...] = ()
    waiting_projects_count: int = 0
    heard_read: bool = False
    #: ``None`` is not computed; a computed row of zeros is kept.
    flow: CardFlow | None = None
    #: The ``bottlenecks`` this row shows, its own and those it inherits.
    bottleneck_ids: tuple[str, ...] = ()
    #: The ``obligations`` this row holds: those it owns and those that name it among their
    #: ``affected_scopes``. A row's own ``state`` never reads them, so a lane that merged
    #: lately stays ``MOVING`` while an unresolved dependency still shows here.
    obligation_ids: tuple[str, ...] = ()
    #: Cards done of all, from the task tables; ``None`` where no table was read.
    progress: CardProgress | None = None


#: Row and ask keys emitted only when they say something.
_OPTIONAL_ROW_KEYS = ('overdue_jams', 'waiting_projects_count', 'heard_read', 'flow',
                      'bottleneck_ids', 'obligation_ids', 'progress')


def _drop_unsaid(row):
    """A serialised row's windows name ``merged_direct`` only where something was pushed,
    and a card floor only where the count is one."""
    for counts in row.get('windows', ()):
        for key in ('merged_direct', 'cards_started_floor', 'cards_ticked_floor',
                    'cards_claimed_floor'):
            if not counts.get(key):
                counts.pop(key, None)
        if counts.get('cards_claimed') is None:
            counts.pop('cards_claimed', None)


@dataclass(frozen=True)
class PulseEventsBundle:
    """What one read of boards, ticks and task records observed.

    ``cards`` is every card read and ``checkpoints`` every transition read in
    ``[since, end)``, plus the older ones that keep a card running, oldest first.
    ``wakes`` is one ``(scope, instant)`` per wake, or ``None`` when no board was
    read; ``last_heard`` is ``(scope, instant)`` of each scope's latest post and
    ``listening`` the scopes that post to a board. ``notes`` is ``(change id, why
    it is still open)``, ``reviews`` ``(change id, review state)``, ``awaiting``
    the green pull requests only the owner can move, and ``landed_by`` ``(lane,
    change id)`` for work a lane landed for another owner. ``parked`` is what parks
    a scope: each unanswered post ask and written wait, whose it is or not.
    ``inactive_lanes`` are retired,
    closed or queued lanes. ``boards`` is ``(board, its scopes, read)`` for every
    declared board. ``owner_logins`` are the logins that read as ``owner``.
    ``starts_unread`` and ``ticks_unread`` are the projects whose
    card starts or ticks are not wholly covered, so a count over them is at best a
    floor. ``interventions`` are judged without
    the scopes' states, which the document adds, and ``boards_unread`` counts the
    whole workspace's. ``absent`` is ``(lane, role)`` for each declared
    orchestrator of a lane nothing read shows waking or posting. ``gates_read`` is
    whether a post evidence parser was bound, without which no gate was read.
    ``written_waits`` are the scopes of every written wait, a moving project's too.
    ``reheld`` are the cards held by task event since they last landed. ``gaps``
    names what could not be read.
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
    #: ``(card, instant)`` of every explicit ``claim`` task event read in the window, before
    #: any is reduced to a card's earliest checkpoint.
    claims: tuple[tuple[str, str], ...] = ()
    #: Every typed handoff receipt (:class:`HandoffReceipt`) the read already held, kept before
    #: any card is reduced to a checkpoint: what the ``drag`` bottleneck is measured from.
    handoffs: tuple[HandoffReceipt, ...] = ()
    interventions: tuple[InterventionRow, ...] = ()
    boards_unread: int | None = 0
    reviews: tuple[tuple[str, str], ...] = ()
    parked: tuple[AskItem, ...] = ()
    inactive_lanes: frozenset[str] = frozenset()
    boards: tuple[tuple[str, frozenset[str], bool], ...] = ()
    owner_logins: frozenset[str] = frozenset()
    dropped: tuple[DroppedRow, ...] = ()
    absent: tuple[tuple[str, str], ...] = ()
    #: ``(card, started|landed|ticked, instant)`` of every transition seen, not only
    #: the earliest a checkpoint keeps.
    transitions: tuple[tuple[str, str, str], ...] = ()
    #: ``(card, instant)`` since when its standing custody has run.
    running_since: tuple[tuple[str, str], ...] = ()
    gates_read: bool = False
    written_waits: frozenset[str] = frozenset()
    reheld: frozenset[str] = frozenset()
    #: ``(lane, key, named since, receipt)`` of each lane's latest ``gate:`` keys.
    gates: tuple[tuple[str, str, str, str], ...] = ()
    tool_faults_24h: int = 0
    tool_fault_concerns: tuple[Concern, ...] = ()
    board_claims: tuple[BoardClaim, ...] = ()
    explanations: tuple[Explanation, ...] = ()


@dataclass(frozen=True)
class Concern:
    id: str
    scope: str
    reason: str
    action: str
    owner: str = ''
    refs: tuple[str, ...] = ()
    state: str = 'open'
    explanation: str = ''
    receipt: str = ''
    recheck: str = ''
    source: str = ''
    review_basis: str = ''


@dataclass(frozen=True)
class Dependency:
    """One pull request an :class:`Obligation` waits on, as this read finds it.

    ``state`` is ``open``, ``draft``, ``superseded``, ``merged``, ``closed`` (without
    merging) or ``unread`` (not in this read). ``merge_state`` is a word of
    :data:`otto.core.observations.MERGE_STATES`: ``unknown`` whenever nothing read it,
    never ``mergeable``. ``checks`` is its head's CI and ``scope`` the scope owning it.
    """

    id: str
    state: str
    merge_state: str = 'unknown'
    checks: str | None = None
    scope: str | None = None


@dataclass(frozen=True)
class Obligation:
    """One consumer's obligation on a supplier: a held wait carried by a board report.

    ``id`` is the canonical, board-scoped identity of the wait, so the same wait is
    one row however many reports repeat it and a mirror on another board is another.
    ``scope`` owns it; ``affected_scopes`` are the other scopes it touches and
    ``accountable`` the role that answers for it. ``due`` is the time it was *first*
    due (an ETA slide never moves it) and ``overdue`` whether that has passed.
    ``attempt`` is the newest direct pull request of the latest report and
    ``evidence`` the report that still carries it. ``owning_pr`` is the one pull
    request holding it up: the first of its ``dependencies`` not merged, else
    ``attempt``. ``loud`` is set when the wait is blocked at once (``review_basis``
    ``blocked``), overdue, or a dependency cannot land as it stands (conflicting,
    failing, closed, superseded or draft); ``impact`` is the number of distinct scopes
    it holds up, ``scope`` included, so it counts each consumer once.
    """

    id: str
    scope: str
    affected_scopes: tuple[str, ...] = ()
    accountable: str = ''
    reason: str = ''
    review_basis: str = ''
    since: str = ''
    due: str = ''
    overdue: bool = False
    attempt: str = ''
    evidence: str = ''
    receipt: str = ''
    owning_pr: str = ''
    dependencies: tuple[Dependency, ...] = ()
    loud: bool = False
    impact: int = 1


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
    #: The projects in this document's scope whose card starts, and whose ticks, were not
    #: wholly covered: qualified refs, sorted, each once; empty (and absent from the JSON)
    #: when the scope is covered.
    starts_unread: tuple[str, ...] = ()
    ticks_unread: tuple[str, ...] = ()
    #: How many rows each trimming step of :meth:`to_json` dropped, per table.
    omitted: dict[str, int] = field(default_factory=dict)
    dropped: tuple[DroppedRow, ...] = ()
    #: In :func:`bottleneck_order`.
    bottlenecks: tuple[Bottleneck, ...] = ()
    #: Red first, then the most ``live_prs``.
    base_checks: tuple[BranchCheck, ...] = ()
    #: Newest first.
    joins: tuple[JoinRecord, ...] = ()
    #: The most ``open_prs`` first.
    unowned: tuple[UnownedScope, ...] = ()
    #: ``TOOL-FAULT`` posts in the 24 hours to ``generated_at``, never merged across hosts.
    tool_faults_24h: int = 0

    #: Project scope to accountability state. Empty on pre-accountability reads.
    accountability: dict[str, str] = field(default_factory=dict)
    accountability_evidence: dict[str, dict] = field(default_factory=dict)
    concerns: tuple[Concern, ...] = ()
    #: Every unresolved consumer-to-supplier wait the scope touches, loudest and widest
    #: first: each is stored once and every row's ``obligation_ids`` names it.
    obligations: tuple[Obligation, ...] = ()
    expected_dispatches: tuple[ExpectedDispatchFinding, ...] = ()
    expected_dispatch_coverage: str | None = None
    #: Whether the dispatcher's host was observed reachable and running at ``generated_at``;
    #: ``None`` (and absent from the JSON) when none was observed. A host observation
    #: only: no task, ask or intervention state reads it.
    host_healthy: bool | None = None
    #: The tooling on that same host, as ``otto.core.tool_readiness.classify`` read it:
    #: ``ready``, ``failed`` or ``unknown``. ``None`` (and absent from the JSON) when the
    #: observation carried no readiness record at all, so a read that never asked says
    #: nothing rather than ``ready``. The *other* question about the host: one that is
    #: reachable and running with failed tooling is still ``host_healthy`` ``True``.
    host_tooling: str | None = None

    def to_dict(self) -> dict:
        """The JSON object; tuples serialise as arrays."""
        document = dict(schema=PULSE_SCHEMA_V2, **asdict(self))
        for row in document['expected_dispatches']:
            for key in ('issued_at', 'due_at', 'missed_at', 'progress_at', 'hold_until'):
                row[key] = row[key].isoformat() if row[key] is not None else None
        for row in document['concerns']:
            if not row['review_basis']:
                del row['review_basis']
        for row in (document, *document['asks'], *document['blockers'], *document['checkpoints'],
                    *document['interventions'], *document['bottlenecks']):
            if not row['workspace']:
                del row['workspace']
        for row in document['checkpoints']:
            if not row['linked']:
                del row['linked']
        for row in document['interventions']:
            for key in ('claimant', 'attempt_deadline'):
                if not row[key]:
                    del row[key]
        for row in document['asks']:
            if not row['id']:
                del row['id']
            if not row['sources']:
                del row['sources']
            for key in ('claimant', 'attempt_deadline'):
                if not row[key]:
                    del row[key]
        for row in document['bottlenecks']:
            if not row['serial_reason']:
                del row['serial_reason']
            if row['drag'] is None:
                del row['drag']
        for row in (document['summary'], *document['children']):
            for key in _OPTIONAL_ROW_KEYS:
                if not row[key]:
                    del row[key]
            _drop_unsaid(row)
        for key in OPTIONAL_DOCUMENT_KEYS:
            # An observed ``False`` says something: the host was seen down.
            if not document[key] and document[key] is not False:
                del document[key]
        return document

    def to_json(self, *, full: bool = False) -> str:
        """The document as emitted: compact and within :data:`SIZE_LIMIT`, trimming a
        copy one step at a time until it fits; ``full`` emits it whole."""
        document = self
        for step in (None, *_SHRINK):
            if step:
                if (shrunk := step(document)) is document:
                    continue  # nothing of its kind to trim, so the size stands
                document = shrunk
            text = _emit(document)
            if full or len(text.encode()) < SIZE_LIMIT:
                return text
        return _emit(_last_resort(document))


def _emit(document) -> str:
    return json.dumps(document.to_dict(), ensure_ascii=False, separators=(',', ':'))


def _fits(document) -> bool:
    return len(_emit(document).encode()) < SIZE_LIMIT


#: What the last resort trims, once every softer step leaves a copy over the bound,
#: in order: ``(table, oldest first)``. Open pull requests list oldest first and
#: lose the oldest; every other table lists what matters most first.
_LAST_RESORT = (('open_prs', True), ('asks', False), ('blockers', False), ('stale_waits', False),
                ('dropped', False), ('obligations', False), ('gaps', False),
                ('starts_unread', False), ('ticks_unread', False),
                ('children', False), ('expected_dispatches', False))


def _last_resort(document):
    """``document`` inside :data:`SIZE_LIMIT` whatever its size: each table of
    :data:`_LAST_RESORT` in turn keeps the most rows that fit, then the summary's
    lists keep a few and the accountability map goes; every loss is counted."""
    for table, oldest_first in _LAST_RESORT:
        rows = getattr(document, table)
        if not rows:
            continue

        def keeping(count, document=document, table=table, rows=rows, oldest_first=oldest_first):
            kept = rows[len(rows) - count:] if oldest_first else rows[:count]
            return replace(document, omitted=_omitted(document, table, len(rows) - count),
                           **{table: kept})

        low, high = 0, len(rows) - 1  # every row does not fit
        while low < high:
            middle = (low + high + 1) // 2
            low, high = (middle, high) if _fits(keeping(middle)) else (low, middle - 1)
        document = keeping(low)
        if _fits(document):
            return document
    summary = document.summary
    landed, jams = summary.landed_for_others, summary.overdue_jams
    if dropped := _over(landed) + _over(jams):
        document = replace(document, omitted=_omitted(document, 'summary_refs', dropped),
                           summary=replace(summary, landed_for_others=landed[:_LIST_KEPT],
                                           overdue_jams=jams[:_LIST_KEPT]))
        document = _fold_changes(document, 0)
    if rows := document.accountability:
        document = replace(document, accountability={},
                           omitted=_omitted(document, 'accountability', len(rows)))
    return document


@dataclass(frozen=True)
class PortfolioWorkspaceRow:
    """One workspace's row in an ``otto.pulse.portfolio/1`` document.

    ``status`` is how the read of that workspace ended (``ok``, ``unread`` or
    ``error``), ``verdict`` the state word its own summary carries, and ``error``
    why it could not be read. The counts are that summary's widest window;
    ``asks_for_viewer`` counts the asks naming ``viewer``, ``stalls`` its rows in a
    stalled state, ``pieces_active`` its active rows, and ``board`` the board the
    read trusts for it. ``boards_unread`` is its boards not read whole, ``None``
    when none was; unless ``0``, its asks are a floor.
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
    boards_unread: int | None = 0
    #: Its summary's ``progress``: cards done of all, ``None`` where no task table was read.
    tasks_done: int | None = None
    tasks_total: int | None = None


@dataclass(frozen=True)
class PortfolioDocument:
    """One ``otto.pulse.portfolio/1`` document: every workspace read for ``viewer``.

    ``as_of`` is the read's instant and ``read_s`` what it cost; ``windows`` names
    the columns the rows' counts were read in, narrowest first. ``complete`` is
    ``False`` while any workspace is unread or errored, a count is a floor, or an
    inbox was not read whole, which ``gaps`` explains. ``inboxes_unread`` counts
    the workspaces whose inbox was not, so while it is not ``0`` no ask is not
    proof of none; ``watching`` counts the asks naming ``viewer`` a watcher.
    ``asks``, ``stalls`` and ``interventions`` are the ``otto.pulse/2`` rows
    themselves, each carrying the ``workspace`` it came from, and ``omitted`` counts
    what :meth:`to_json` dropped, per table. ``interventions`` holds every state,
    most urgent first; ``interventions_unread`` names the workspaces whose
    interventions were not read whole, so while it names any, a count of them is a
    floor and none is not proof of none.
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
    inboxes_unread: int = 0
    watching: int = 0
    interventions: tuple[dict, ...] = ()
    interventions_unread: tuple[str, ...] = ()
    #: Each member's ``bottlenecks`` rows with their ``workspace``, in
    #: :func:`bottleneck_order`; omitted while empty.
    bottlenecks: tuple[dict, ...] = ()
    #: Each member's ``obligations`` rows with their ``workspace``, in
    #: :func:`obligation_order`; omitted while empty. One row per wait per workspace:
    #: the same wait read by two workspaces stays two rows, because each is that
    #: workspace's own reading, and a wait one workspace reported twice is one row.
    obligations: tuple[dict, ...] = ()
    #: The workspaces whose own pulse document reported the dispatcher host's worker
    #: tooling *failed*, then those whose readiness was never proven; omitted while
    #: both are empty. Reachability is a separate fact: a host listed here may be
    #: reachable and running, and a workspace whose host was never observed is in
    #: neither list.
    tool_faults: tuple[str, ...] = ()
    tooling_unverified: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        """The JSON object at :data:`PORTFOLIO_SCHEMA`; tuples serialise as arrays.

        A stall row names only the bottlenecks this document lists for its workspace.
        """
        document = dict(schema=PORTFOLIO_SCHEMA, **asdict(self))
        for row in document['workspaces']:
            if row['tasks_total'] is None:
                del row['tasks_done'], row['tasks_total']
        listed = {(row['workspace'], row['id']) for row in document['bottlenecks']}
        for row in document['stalls']:
            if not row.get('flow'):
                row.pop('flow', None)
            if named := row.pop('bottleneck_ids', ()):
                if kept := [i for i in named if (row['workspace'], i) in listed]:
                    row['bottleneck_ids'] = kept
            _drop_unsaid(row)
        for row in document['bottlenecks']:
            if not row.get('serial_reason'):
                row.pop('serial_reason', None)
            if not row.get('drag'):
                row.pop('drag', None)
        for table in ('bottlenecks', 'obligations', 'tool_faults', 'tooling_unverified'):
            if not document[table]:
                del document[table]
        return document

    def to_json(self, max_bytes: int = SIZE_LIMIT) -> str:
        """The document as emitted: compact, inside ``max_bytes`` when the rows allow.

        A copy over the bound drops the least urgent table rows first, counting each
        table's loss in ``omitted``; the workspace rows themselves are always kept.
        """
        document = self
        for step in (None, *_PORTFOLIO_SHRINK):
            if step:
                if (shrunk := step(document)) is document:
                    continue
                document = shrunk
            text = json.dumps(document.to_dict(), ensure_ascii=False, separators=(',', ':'))
            if len(text.encode()) < max_bytes:
                break
        return text


def _drop_rows(document, table, keep):
    """``document`` with all but the first ``keep`` rows of ``table``, counted in ``omitted``."""
    rows = getattr(document, table)
    if len(rows) <= keep:
        return document
    return replace(document, omitted=_omitted(document, table, len(rows) - keep),
                   **{table: rows[:keep]})


#: How many ids or check names a trimmed copy keeps in one row's list.
_LIST_KEPT = 5
#: How many bottlenecks a trimmed copy keeps before it drops them all.
_BOTTLENECKS_KEPT = 12


def _over(values) -> int:
    return max(0, len(values) - _LIST_KEPT)


def _keep_portfolio_bottlenecks(document, kept):
    if len(kept) == len(document.bottlenecks):
        return document
    return replace(document, bottlenecks=kept,
                   omitted=_omitted(document, 'bottlenecks', len(document.bottlenecks) - len(kept)))


def _drop_quiet_portfolio_bottlenecks(document):
    return _keep_portfolio_bottlenecks(document,
                                       tuple(row for row in document.bottlenecks if row['loud']))


def _fold_portfolio_bottlenecks(document, keep):
    return _keep_portfolio_bottlenecks(document,
                                       tuple(sorted(document.bottlenecks, key=bottleneck_order)[:keep]))


def _trim_portfolio_lists(document):
    dropped = sum(_over(row['frees_now']) + _over(row['refs']) for row in document.bottlenecks)
    if not dropped:
        return document
    return replace(document, omitted=_omitted(document, 'bottleneck_refs', dropped),
                   bottlenecks=tuple({**row, 'frees_now': row['frees_now'][:_LIST_KEPT],
                                      'refs': row['refs'][:_LIST_KEPT]}
                                     for row in document.bottlenecks))


#: How an emitted portfolio shrinks, in order: quiet bottlenecks and long id lists,
#: then the less urgent interventions, the viewer's asks, the stalls, the
#: bottlenecks and the obligations, each table down to its most urgent few, then
#: away altogether. An obligation goes last of the readings a reader acts on,
#: because it is what says which scope another scope is holding up.
_PORTFOLIO_SHRINK = (
    _drop_quiet_portfolio_bottlenecks, _trim_portfolio_lists,
    lambda d: _drop_rows(d, 'interventions', 60), lambda d: _drop_rows(d, 'asks', 20),
    lambda d: _drop_rows(d, 'stalls', 20), lambda d: _drop_rows(d, 'obligations', 20),
    lambda d: _fold_portfolio_bottlenecks(d, _BOTTLENECKS_KEPT),
    lambda d: _drop_rows(d, 'interventions', 20), lambda d: _drop_rows(d, 'interventions', 0),
    lambda d: _fold_portfolio_bottlenecks(d, 0),
    lambda d: _drop_rows(d, 'asks', 0), lambda d: _drop_rows(d, 'stalls', 0),
    lambda d: _drop_rows(d, 'obligations', 0))


def _trim_rows(rows, keys, limit, keep=0):
    return tuple(row if index < keep else {**row, **{key: short(row[key], limit) if limit else ''
                                                      for key in keys}}
                 for index, row in enumerate(rows))


#: What a compacted change row keeps: its id and counts, not its reader text.
_DETAIL_KEYS = ('title', 'url', 'branch', 'base', 'author', 'merger')


def _named_for_others(document):
    return {key for r in (document.summary, *document.children) for key in r.landed_for_others}


def _is_record(row, named):
    return row['role'] == 'control' and row['id'] not in named


def _is_inactive(row):
    return (row['draft'] or row.get('review_state') in ('inactive', 'superseded')
            or row.get('note') == BACKLOG_NOTE)


def _compact(document, table, matches, label):
    """``table`` with the reader text of its ``matches`` rows blanked, counted as ``label``."""
    compacted = 0
    rows = []
    for row in getattr(document, table):
        if matches(row) and any(row.get(key) for key in _DETAIL_KEYS):
            row = {**row, **dict.fromkeys(_DETAIL_KEYS, '')}
            compacted += 1
        rows.append(row)
    if not compacted:
        return document
    return replace(document, omitted=_omitted(document, label, compacted), **{table: tuple(rows)})


def _compact_records(document):
    named = _named_for_others(document)
    return _compact(document, 'changes', lambda row: _is_record(row, named), 'record_details')


def _compact_inactive(document):
    return _compact(document, 'open_prs', _is_inactive, 'inactive_pr_details')


def _shorten_reader_text(document):
    return replace(document, changes=_trim_rows(document.changes, ('title',), 48),
                   open_prs=_trim_rows(document.open_prs, ('title',), 48),
                   cards=tuple(replace(c, title=short(c.title, 32)) for c in document.cards))


def _without_pr_refs(document, kept_ids):
    return tuple(point if point.pr is None or point.pr in kept_ids else replace(point, pr=None)
                 for point in document.checkpoints)


def _drop_listed(document, table, matches):
    """``table`` without its ``matches`` rows, counted in ``omitted``; counts keep them."""
    rows = getattr(document, table)
    kept = tuple(row for row in rows if not matches(row))
    if len(kept) == len(rows):
        return document
    others = document.open_prs if table == 'changes' else document.changes
    ids = {row['id'] for row in (*kept, *others)}
    return replace(document, checkpoints=_without_pr_refs(document, ids),
                   omitted=_omitted(document, table, len(rows) - len(kept)), **{table: kept})


def _compact_jams(document):
    """A row keeps every jam's id, and the base of the first only."""
    def trimmed(r):
        rest = tuple({'id': jam['id']} for jam in r.overdue_jams[1:])
        return replace(r, overdue_jams=(*r.overdue_jams[:1], *rest))

    return replace(document, summary=trimmed(document.summary),
                   children=tuple(map(trimmed, document.children)))


def _drop_records(document):
    named = _named_for_others(document)
    return _drop_listed(document, 'changes', lambda row: _is_record(row, named))


def _drop_inactive(document):
    return _drop_listed(document, 'open_prs', _is_inactive)


def _drop_resolved_blockers(document):
    kept = tuple(item for item in document.blockers if not item.resolved)
    if len(kept) == len(document.blockers):
        return document
    return replace(document, blockers=kept,
                   omitted=_omitted(document, 'blockers', len(document.blockers) - len(kept)))


def _drop_quiet_cards(document):
    """Keep the cards still running or in review; rows stop naming the others."""
    running = {c.id for c in document.cards if c.state in ('in_progress', 'in_review')}
    if len(running) == len(document.cards):
        return document
    points = tuple(p for p in document.checkpoints
                   if f"task:{p.project.partition(':')[2]}/{p.card}" in running)
    def trimmed(r):
        return replace(r, card_ids=tuple(i for i in r.card_ids if i in running))

    omitted = _omitted(document, 'cards', len(document.cards) - len(running))
    if dropped := len(document.checkpoints) - len(points):
        omitted['checkpoints'] = omitted.get('checkpoints', 0) + dropped
    return replace(document, cards=tuple(c for c in document.cards if c.id in running),
                   checkpoints=points, summary=trimmed(document.summary),
                   children=tuple(map(trimmed, document.children)), omitted=omitted)


def _still(row):
    """``row`` without its window counts when nothing moved in any of them."""
    moved = any(value for counts in row.windows for key, value in asdict(counts).items()
                if key not in ('window', 'partial'))
    return row if moved or not row.windows else replace(row, windows=(), active=False)


def _fold_still_rows(document):
    children = tuple(map(_still, document.children))
    folded = sum(a is not b for a, b in zip(children, document.children))
    if not folded:
        return document
    return replace(document, children=children, omitted=_omitted(document, 'still_rows', folded))


def _strip_row_workspace(document):
    """Rows drop the ``workspace`` the document already names."""
    def bare(rows):
        return tuple(replace(row, workspace='') if row.workspace == document.workspace else row
                     for row in rows)

    return replace(document, asks=bare(document.asks), blockers=bare(document.blockers),
                   checkpoints=bare(document.checkpoints), interventions=bare(document.interventions),
                   bottlenecks=bare(document.bottlenecks))


#: A row nothing moved in, holding nothing and in one of these states, says only its name.
_DROPPABLE_STATES = frozenset({'QUIET', 'IDLE', 'DRY', 'UNKNOWN'})


def _drop_quiet_rows(document):
    kept = tuple(row for row in document.children
                 if row.active or row.state not in _DROPPABLE_STATES or row.open_prs or row.card_ids
                 or row.action not in ('', ACTION_UNKNOWN) or row.action_ids or row.bottleneck_ids
                 or row.kind == 'release')
    if len(kept) == len(document.children):
        return document
    return replace(document, children=kept,
                   omitted=_omitted(document, 'children', len(document.children) - len(kept)))


def _drop_card_evidence(document):
    """Card rows and checkpoints go; every row keeps its card counts."""
    if not document.cards and not document.checkpoints:
        return document
    def trimmed(r):
        return replace(r, card_ids=(), in_progress_card_ids=())

    omitted = _omitted(document, 'cards', len(document.cards))
    omitted['checkpoints'] = omitted.get('checkpoints', 0) + len(document.checkpoints)
    return replace(document, cards=(), checkpoints=(), summary=trimmed(document.summary),
                   children=tuple(map(trimmed, document.children)), omitted=omitted)


def _shorten_ask_text(document):
    """Every ask stays; another role's keeps only what identifies it."""
    return replace(document, asks=tuple(
        replace(a, subject=short(a.subject, 48), action=short(a.action, 48)) if a.lead == document.viewer
        else replace(a, subject=short(a.subject, 32), action='') for a in document.asks))


def _drop_merge_detail(document):
    # An open pull request's id gives its address, so only its branches and people go.
    return replace(document, changes=_trim_rows(document.changes, ('url', 'branch', 'base', 'author',
                                                                   'merger'), 0, keep=40),
                   open_prs=_trim_rows(document.open_prs, ('url', 'branch', 'base', 'author', 'merger',
                                                           'attribution_basis'), 0),
                   cards=tuple(replace(c, title='') for c in document.cards))


def _drop_merge_titles(document):
    return replace(document, changes=_trim_rows(document.changes, ('title',), 0, keep=40))


def stalled_bottleneck(stall: str) -> str | None:
    """The bottleneck ``stall: bottleneck <kind>:<subject>`` names; ``None`` when it
    is not about one."""
    words = stall.split(None, 1)
    if not words or words[0].casefold().strip('.,:;') != 'bottleneck':
        return None
    return words[1].strip().rstrip('.,;') if len(words) > 1 else ''


def _short_stall(stall: str, limit: int) -> str:
    """``stall`` cut to ``limit``, except a bottleneck id, which a cut would break."""
    return stall if stalled_bottleneck(stall) is not None else short(stall, limit)


def _shorten_action_text(document):
    return replace(document,
                   interventions=tuple(replace(i, do=short(i.do, 48), stall=_short_stall(i.stall, 24))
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
    def trimmed(r):
        return replace(r, action_ids=tuple(i for i in r.action_ids if i in ids))

    return replace(document, interventions=kept, summary=trimmed(document.summary),
                   children=tuple(map(trimmed, document.children)),
                   omitted=_omitted(document, 'interventions', dropped),
                   gaps=(*document.gaps, f'size bound: {dropped} interventions folded'))


def _fold_changes(document, keep):
    """Keep the ``keep`` newest merges, and any a row names as landed for others."""
    named = _named_for_others(document)
    kept = tuple(row for index, row in enumerate(document.changes)
                 if index < keep or row['id'] in named)
    if len(kept) == len(document.changes):
        return document
    ids = {row['id'] for row in (*kept, *document.open_prs)}
    return replace(document, changes=kept, checkpoints=_without_pr_refs(document, ids),
                   omitted=_omitted(document, 'changes', len(document.changes) - len(kept)),
                   gaps=(*document.gaps,
                         f'size bound: {len(document.changes) - len(kept)} older merges not listed'))


def _compact_checks(document):
    """A base keeps its verdict and failing names, not every context."""
    dropped = sum(len(check.contexts) for check in document.base_checks)
    if not dropped:
        return document
    return replace(document, omitted=_omitted(document, 'check_contexts', dropped),
                   base_checks=tuple(replace(check, contexts=()) for check in document.base_checks))


def _keep_bottlenecks(document, kept):
    """``document`` listing only ``kept``; no row names a bottleneck not listed."""
    if len(kept) == len(document.bottlenecks):
        return document
    ids = {item.id for item in kept}

    def pruned(r):
        return replace(r, bottleneck_ids=tuple(i for i in r.bottleneck_ids if i in ids))

    return replace(document, bottlenecks=kept, summary=pruned(document.summary),
                   children=tuple(map(pruned, document.children)),
                   omitted=_omitted(document, 'bottlenecks', len(document.bottlenecks) - len(kept)))


def _drop_quiet_bottlenecks(document):
    return _keep_bottlenecks(document, tuple(b for b in document.bottlenecks if b.loud))


def _fold_bottlenecks(document, keep):
    ranked = sorted(document.bottlenecks, key=lambda item: bottleneck_order(vars(item)))
    return _keep_bottlenecks(document, tuple(ranked[:keep]))


#: How long a gap line stays in a trimmed copy.
_GAP_KEPT = 240


def _shorten_gaps(document):
    """A long gap keeps its leading clause; the count of what it named stays."""
    long = sum(len(gap) > _GAP_KEPT for gap in document.gaps)
    if not long:
        return document
    return replace(document, omitted=_omitted(document, 'gap_text', long),
                   gaps=tuple(short(gap, _GAP_KEPT) for gap in document.gaps))


def _trim_lists(document):
    """A bottleneck, base, open pull request or dropped ledger names its first few
    ids and checks; a dropped row's ``summary`` still counts every loop."""
    ids = sum(_over(b.frees_now) + _over(b.refs) for b in document.bottlenecks)
    names = (sum(_over(check.failing) for check in document.base_checks)
             + sum(_over(row.get('failing_contexts', ())) for row in document.open_prs))
    loops = sum(_over(row.refs) for row in document.dropped)
    if not ids and not names and not loops:
        return document
    omitted = dict(document.omitted)
    for table, dropped in (('bottleneck_refs', ids), ('failing_checks', names),
                           ('dropped_refs', loops)):
        if dropped:
            omitted[table] = omitted.get(table, 0) + dropped
    return replace(
        document, omitted=omitted,
        dropped=tuple(replace(row, refs=row.refs[:_LIST_KEPT]) for row in document.dropped),
        bottlenecks=tuple(replace(b, frees_now=b.frees_now[:_LIST_KEPT], refs=b.refs[:_LIST_KEPT])
                          for b in document.bottlenecks),
        base_checks=tuple(replace(c, failing=c.failing[:_LIST_KEPT]) for c in document.base_checks),
        open_prs=tuple({**row, 'failing_contexts': row['failing_contexts'][:_LIST_KEPT]}
                       if _over(row.get('failing_contexts', ())) else row for row in document.open_prs))


def _drop_accountability_detail(document):
    rows = document.accountability_evidence
    if not rows:
        return document
    return replace(document, accountability_evidence={},
                   omitted=_omitted(document, 'accountability_evidence', len(rows)))


def _drop_child_flow(document):
    """Child rows lose their card counts; the summary keeps the document's."""
    held = sum(r.flow is not None for r in document.children)
    if not held:
        return document
    return replace(document, children=tuple(replace(r, flow=None) for r in document.children),
                   omitted=_omitted(document, 'flow', held))


def _drop_summary_flow(document):
    if document.summary.flow is None:
        return document
    return replace(document, summary=replace(document.summary, flow=None),
                   omitted=_omitted(document, 'flow', 1))


#: How an emitted copy shrinks, in order: record merges and inactive pull requests
#: lose their text, then resolved blocks, check contexts and quiet bottlenecks go,
#: then other reader text, then those rows, quiet cards and the counts of rows
#: nothing moved, then long id lists, ask text, the quiet scope rows and child
#: rows' card flow, and only then all but the leading bottlenecks, joins, unowned
#: scopes and bases; card evidence, concerns past twenty, the least urgent
#: interventions and the oldest product merges go next, then the new tables, the
#: remaining concerns before the last interventions, and the summary's flow last.
_SHRINK = (_compact_records, _compact_inactive, _drop_resolved_blockers, _compact_checks,
           _drop_quiet_bottlenecks, _shorten_gaps, _shorten_reader_text,
           _drop_merge_detail, _drop_merge_titles, _shorten_action_text, _compact_jams, _drop_records,
           _drop_inactive, _drop_quiet_cards, _strip_row_workspace, _fold_still_rows, _trim_lists,
           _shorten_ask_text, _drop_quiet_rows, _drop_child_flow,
           lambda d: _fold_bottlenecks(d, _BOTTLENECKS_KEPT),
           lambda d: _drop_rows(d, 'joins', 40), lambda d: _drop_rows(d, 'unowned', 20),
           lambda d: _drop_rows(d, 'base_checks', 20), _drop_accountability_detail, _drop_card_evidence,
           lambda d: _drop_rows(d, 'concerns', 20),
           *(lambda d, keep=keep: _fold_interventions(d, keep) for keep in (60, 20)),
           *(lambda d, keep=keep: _fold_changes(d, keep) for keep in (150, 40, 20, 10, 0)),
           lambda d: _drop_rows(d, 'base_checks', 6), lambda d: _fold_bottlenecks(d, 3),
           lambda d: _drop_rows(d, 'joins', 0), lambda d: _drop_rows(d, 'unowned', 0),
           lambda d: _drop_rows(d, 'base_checks', 0), lambda d: _fold_bottlenecks(d, 0),
           lambda d: _drop_rows(d, 'concerns', 0), lambda d: _fold_interventions(d, 0),
           lambda d: _drop_rows(d, 'expected_dispatches', 20), _drop_summary_flow)


@dataclass(frozen=True)
class PostEvidence:
    """What one board post says beyond its header, for the gate and fault reads.

    ``check_in`` marks a valid check-in, whose ``gates`` replace that role's
    earlier ones, so one naming none clears them. ``gates`` are its ``gate:``
    correlation keys: the text before the first ``" | "`` or ``" — "``,
    normalised as ``checkin.normalize_identity`` does. A key only correlates
    posts; it is never a gate a provider can verify. ``tool_faults`` counts the
    post's ``TOOL-FAULT`` reports and ``fault_key`` names the fault one is about.
    ``did_refs`` are its ``did-ref:`` values as written.
    """

    check_in: bool = False
    gates: tuple[str, ...] = ()
    tool_faults: int = 0
    fault_key: str = ''
    did_refs: tuple[str, ...] = ()


#: The fields a paragraph of a posted body must carry to be its message envelope.
_ENVELOPE_FIELDS = frozenset({'from', 'to', 'type'})
#: Two paragraphs of a posted body, separated by blank lines: the run of blank or
#: whitespace-only lines between them is one separator, however long it is.
_PARAGRAPH = re.compile(r'\n(?:[ \t\r]*\n)+')


def _post_body(fields_of: Callable[[str], dict[str, str]], text: str) -> str:
    """``text`` from just past the paragraph carrying its message envelope.

    That paragraph is the first one whose ``from``/``to``/``type`` header
    ``fields_of`` reads, so a ``check-in:`` preface ahead of it (RM#22) is part
    of neither the header nor the body. ``''`` when no paragraph carries one:
    then there is no envelope to read a body after.
    """
    separator = _PARAGRAPH.search(text)
    if separator and not _ENVELOPE_FIELDS <= fields_of(text[:separator.start()]).keys():
        separator = _PARAGRAPH.search(text, separator.end())
    return text[separator.end():] if separator else ''


@dataclass(frozen=True)
class BoardCodec:
    """The board parsers, bound by the caller as the adherence record and task types are.

    ``entry`` is ``lead_digest.comment_entry``, ``fields`` reads a post's leading
    ``name: value`` block, ``successor`` is ``continuation_link``, ``resolutions``
    the message types that answer an ask and ``routes`` ``schedules.derive_routes``.
    ``intervention`` is ``checkin.parse_intervention`` and ``waiting(posts, role=,
    run=, now=)`` maps each ``REQUEST`` that ``role`` still waits on at ``now``,
    by id, to its receipt, as ``correspondence.outstanding`` reads them; without
    them no intervention is read, or none reads ``asked``. ``evidence`` reads one
    post body into :class:`PostEvidence`; without it no gate or tool fault is
    read. The parsers live above this module, so importing them would close an
    import cycle.
    """

    entry: Callable[..., dict | None]
    fields: Callable[[str], dict[str, str]]
    successor: Callable[[str, str], dict | None]
    resolutions: tuple[str, ...]
    routes: Callable[..., dict]
    intervention: Callable[..., dict] | None = None
    waiting: Callable[..., dict] | None = None
    evidence: Callable[[str], PostEvidence] | None = None
    checkin: Callable[[str], dict | None] | None = None
    review_reader: Callable | None = None
    review_parents: Callable | None = None

    def header(self, body: str) -> dict | None:
        """The ``header_parser`` ``entry`` takes; ``None`` for prose.

        The returned ``body`` is what follows the message envelope -- never the
        envelope itself, and never a ``check-in:`` preface ahead of it -- so a
        caller reads the message body, not the header block naming the roles.
        """
        text = body.lstrip('\n')
        fields = self.fields(text)
        if not _ENVELOPE_FIELDS <= fields.keys():
            return None
        return dict(from_role=fields['from'], to_role=fields['to'], msg_type=fields['type'],
                    body=_post_body(self.fields, text))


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


def intervention_order(row) -> tuple:
    """The sort key of a listed intervention, as a mapping: state, then nearest deadline."""
    due = row['due_in_s']
    return (_STATE_ORDER.index(row['state']), due is None, due or 0,
            row.get('workspace', ''), row['id'])


def intervention_phrase(row) -> str:
    """One intervention in words; ``row`` is an :class:`InterventionRow` as a mapping.

    Every missed outcome names its attempt, so a reader knows whether to replace
    the record or escalate it.
    """
    ago = f"{row['kind_label']} {age_text(row['acted_ago_s'])} ago"
    if row['edited']:
        return f"{ago} \u00b7 record edited, state unknown \u00b7 {row['do']}"
    if row['state'] == 'WORKED':
        return f"{ago} \u00b7 WORKED, fix landed {age_text(row['fixed_ago_s'])} ago \u00b7 {row['do']}"
    unverified = row.get('lineage_unknown')
    tries = f"try {row['attempt']}" + ('+ (lineage unknown)' if unverified else '')
    if _fix_missed(row):
        return (f"{tries} \u00b7 fix landed {age_text(row['fixed_ago_s'])} ago, still {row['still']}"
                f" \u00b7 {NO_ACTION}")
    if row['fixed_ago_s'] is not None:  # every proof met, but the stall itself is unread
        return (f"{ago} \u00b7 fix landed {age_text(row['fixed_ago_s'])} ago, state unknown"
                f" \u00b7 {row['do']}")
    parts = [ago]
    due = row['due_in_s']
    late = due is not None and due < -LATE_GRACE.total_seconds()
    if late or unverified or row['attempt'] > 1:
        parts.append(tries)
    if late:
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
    if change.landing:
        row['landing'] = change.landing
    return row


def open_pull_row(change: Change, *, owner: str | None = None, note: str = '',
                  review_state: str = '', facts: OpenPull = OpenPull()) -> dict:
    """``change`` as an ``open_prs`` row, with what ``facts`` adds."""
    return {**change_row(change, owner=owner), 'note': note, 'review_state': review_state,
            **{key: value for key, value in asdict(facts).items() if value}}


#: A board page, and how many pages one board read may spend.
COMMENT_PAGE = 100
COMMENT_PAGE_CAP = 10
BOARD_PAGE_BATCH = 3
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
_FINISHED = frozenset({'done', 'closed', 'cancelled', 'published', 'released', 'historical',
                       'superseded', 'archived'})
_ROLE_SUFFIXES = ('-orchestrator', '-dispatcher', '-manager')
_ROLE_NAME = re.compile(r'`([\w-]+-(?:orchestrator|dispatcher|manager))`')
_BOARD_LINK = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|(?<![\w/])#(\d+)\b')
_PR_REF = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)'
                     r'|(?<![\w/])(?:([\w.-]+/[\w.-]+))?#(\d+)\b')
_WAKE = re.compile(r'\s*CLAIM\s+[A-Za-z][\w-]*@\S+\s+lane=([\w.-]+)')
_LOOP = re.compile(r'^\W{0,4}LOOP:\s*(.+)$')
#: Mirrors ``_LOOP`` — the ref is the whole line — so a ref carrying spaces can still
#: close the loop that opened it; :func:`_resolved_ref` cuts it at ``|`` and drops a
#: trailing receipt URL (``resolved: <ref> https://...``).
_RESOLVED = re.compile(r'^\W{0,4}resolved:\s*(.+)$', re.IGNORECASE)
_OPEN_LOOPS = frozenset({'PENDING', 'RE_STALLED'})
#: ``expect`` words a merge of the loop's pull request already satisfies, and the
#: words naming an outcome past the merge, which the merge alone does not prove.
_PR_STEP = re.compile(r'merg|land|review|approv|certif|accept|undraft|ready|green|\bchecks?\b|rebase'
                      r'|conflict|title|clos', re.IGNORECASE)
_PAST_MERGE = re.compile(r'deploy|publish|qualif|\bprov(?:e[ns]?|ing)\b|\bproofs?\b|verif|smoke|roll.?out'
                         r'|backfill|forward.?merge|cherry.?pick|follow.?up|post.?merge|after.?merge'
                         r'|install|\bbump|\bpin(?:s|ned)?\b|\btag(?:s|ged)?\b', re.IGNORECASE)
_BLOCK_LINE = re.compile(r'^\W{0,4}block', re.IGNORECASE)
_BLOCKED_COUNT = re.compile(r'\bblocked=(\d+)')
#: A ``check-in:`` line, read loosely where the strict parser refuses it: a malformed
#: report is still seen rather than silently ignored.
_CHECK_IN_LINE = re.compile(r'^check-in:[ \t]*(?:(ok|idle|blocked|failed)\b)?.*$', re.MULTILINE)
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
#: The ``did-ref:`` stages that say work on a card began; none says it landed.
_START_STAGES = frozenset({'started', 'implemented', 'tested'})
#: A card spelled with its project, as a ``did-ref:`` must name it.
_QUALIFIED_CARD = re.compile(r'(?:task:)?([\w.-]+)/([\w.-]*\w)')
#: A receipt a ``did-ref:`` may offer: something on GitHub.
_RECEIPT_URL = re.compile(r'https://github\.com/[\w.-]+/[\w.-]+/'
                          r'(?:pull|commit|issues|compare|tree|blob|actions/runs)/[\w./#?=&-]+')
#: A pull request or commit a ``did-ref:`` offers as its receipt.
_RECEIPT = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/(?:pull|commit)/(\w+)'
                      r'|(?<![\w/.-])([\w.-]+/[\w.-]+)(?:#([1-9]\d*)|@([0-9a-f]{7,40}))\b')
_PR_SUBJECT = re.compile(r'\(#(\d+)\)\s*$|^Merge pull request #(\d+)\b')
#: Words before or after a pull request that make its mention a wait on it.
_WAITS_BEFORE = re.compile(r'\b(?:merg(?:e|ing)(?: of)?|review of|waits? (?:on|for)|waiting (?:on|for)|blocked (?:on|by)|'
                           r'pending|awaiting|after|until|landing of)\b[^.;,#]{0,40}$', re.IGNORECASE)
_WAITS_AFTER = re.compile(r'^[^.;,]{0,30}?\b(?:to merge|to land|merges|lands)\b', re.IGNORECASE)
_PROGRESS_HEADER = re.compile(r'^\|.*\|\s*Progress\s*\|', re.MULTILINE)
_SLUG_JOIN = re.compile(r'(?<=[a-z0-9])-(?=[a-z])')
_READ_ERRORS = (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError)
_COMMENT_URL = re.compile(r'https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)#issuecomment-(\d+)')


def is_comment_url(text: str) -> bool:
    """Whether ``text`` is one board comment's address."""
    return bool(_COMMENT_URL.fullmatch(text))


def named_pulls(text: str, repository: str = '') -> tuple[str, ...]:
    """The pull requests ``text`` names, as change ids; a bare ``#N`` counts only
    when ``repository`` says whose it is."""
    return tuple(dict.fromkeys(f'{match[1] or match[3] or repository}#{match[2] or match[4]}'
                               for match in _PR_REF.finditer(text)
                               if match[1] or match[3] or repository))


#: A line carrying an older loop into a later post. Tolerant of a leading
#: bullet or indent, exactly as ``_LOOP`` above, so ``- intervention: <url>``
#: still carries an old intervention instead of silently dropping it.
_CARRIED = re.compile(r'^\W{0,4}intervention:[ \t]*(\S+)', re.MULTILINE)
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


def change_owner(graph, scope: str | None, release: str | None = None,
                 inactive: frozenset[str] = frozenset()) -> str | None:
    """The lane, else the unlaned project, whose counts include a change in ``scope``.

    A project several lanes carry goes to the lane of the change's own
    ``release``, else the one lane not in ``inactive``; ``None`` is unplaced.
    """
    home = project_of(graph, scope)
    if home in graph.lane_projects:
        return home
    if home not in graph.project_tasks:
        return None
    if not any(home in projects for projects in graph.lane_projects.values()):
        return home
    return resolve_project_lane(home, release_scope=release, lane_projects=graph.lane_projects,
                                release_lanes=graph.release_lanes,
                                active_lanes=graph.lane_projects.keys() - inactive)


def record_category(workspace, record) -> str | None:
    """The lifecycle category of ``record``'s status; ``None`` when its kind declares none."""
    kind = next((k for k in workspace.config.record_kinds if k.name == record.ref.kind), None)
    binding = kind.field_bindings.get('Status') if kind else None
    return binding.categories.get(record.status) if binding else None


#: Lifecycle categories, else statuses, under which a lane or project is not being worked.
_IDLE_CATEGORIES = frozenset({'waiting', 'done', 'cancelled'})
_IDLE_STATUSES = frozenset({'queued', 'draft', 'proposed', 'prepared', 'paused'})


def status_word(record) -> str:
    """``record``'s status as written; an adapter's record keeps it as a header field."""
    return str(record.status or record.fields.get('Status') or '').strip()


def not_worked(workspace, record) -> bool:
    """Whether ``record``'s status says nobody is working it: queued, paused or finished."""
    if category := record_category(workspace, record):
        return category in _IDLE_CATEGORIES
    return status_word(record).casefold() in _FINISHED | _IDLE_STATUSES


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


_BOARD_REF = re.compile(r'([\w.-]+/[\w.-]+)#(\d+)')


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
    # Opt-in review sources share the same bounded, prefetched read as the
    # primary board. Ordinary Pulse never fans out to every project board.
    reader = getattr(codec, 'review_reader', None)
    worker_boards = getattr(reader, 'worker_boards', {})
    if isinstance(worker_boards, dict):
        for board, scope in worker_boards.items():
            if scope in graph.lane_projects:
                boards[board].add(scope)
    # ``[bindings.<assignment>] board`` declares a board for a workspace without lane briefs.
    for binding in workspace.config.comms.bindings.values():
        link = binding.board and (_BOARD_REF.fullmatch(binding.board)
                                  or _BOARD_LINK.fullmatch(binding.board))
        if not link:
            continue
        board = f'{link[1]}#{link[2]}' if link[1] else repository and f'{repository}#{link[3]}'
        if not board or board in boards:
            continue
        scope = binding.scope if binding.scope in graph.scopes else graph.workspace
        boards[board].add(scope)
        for role in {binding.role, binding.session} - {None}:
            if role not in roles:
                roles[role].add(scope)
        trusted.update(map(login, binding.trusted))
    prefixes = {lane.partition(':')[2]: lane for lane in graph.lane_projects}
    declared = _Declared(dict(boards), dict(roles), trusted, prefixes, waiting)
    for role in roles:
        for suffix in _ROLE_SUFFIXES:
            if role.endswith(suffix) and (lane := declared.scope_of(graph, role)) in graph.lane_projects:
                prefixes[role[:-len(suffix)]] = lane
    return declared


def _repository_root(root: Path) -> Path:
    return next((d for d in (root, *root.parents) if (d / '.git').exists()), root)


def _declared_owners(workspace) -> set[str]:
    """The logins a ``[bindings.<assignment>]`` of role ``owner`` trusts."""
    return {login(name) for binding in workspace.config.comms.bindings.values()
            if binding.role == 'owner' for name in binding.trusted}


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
    #: The envelope's ``from_session``, ``to_session``, ``generation`` and ``seen_through``:
    #: routing labels a post states about itself, read only against custody the board shows.
    session: str = ''
    to_session: str = ''
    generation: str = ''
    seen_through: str = ''
    author_id: int | None = None


def _installed_app(comment) -> bool:
    """A bot of a GitHub App: only an app an administrator installed here can post as one."""
    return ((comment.get('user') or {}).get('type') == 'Bot'
            and bool(comment.get('performed_via_github_app')))


def _board_comments(read, board: str, stamp: str) -> tuple[list, str | None]:
    """One board's comments updated since ``stamp``, and why the read is short, if it is."""
    repo, _, number = board.partition('#')
    comments: list = []
    endpoint = f'/repos/{repo}/issues/{number}/comments?since={stamp}&per_page={COMMENT_PAGE}'

    def fetch(page):
        rows = read(f'{endpoint}&page={page}')
        if not isinstance(rows, list):
            raise ValueError('invalid comments response')
        return rows

    try:
        reader = read.func if isinstance(read, partial) else read
        walk = getattr_static(reader, 'board_pages', None)
        if walk and COMMENT_PAGE == 100 and not getattr_static(reader, '__wrapped__', None):
            options = read.keywords if isinstance(read, partial) else {}
            rows, complete, error = walk(endpoint, COMMENT_PAGE_CAP, **options)
            comments.extend(rows)
            if error:
                return comments, f'board {board}: unread: {error}'
            if complete and len(comments) < COMMENT_PAGE * COMMENT_PAGE_CAP:
                return comments, None
            if complete:
                return comments, f'board {board}: comments truncated at {COMMENT_PAGE_CAP} pages'
        else:
            comments.extend(fetch(1))
            if len(comments) < COMMENT_PAGE:
                return comments, None
        # A busy board runs to several pages: ask for the next few at once. Every page of
        # a batch is requested, so the pages read (and their cost) never depend on thread
        # timing, but they are consumed in order: rows already read survive a later
        # page that fails or that a short page made unnecessary.
        with ThreadPoolExecutor(max_workers=BOARD_PAGE_BATCH) as pool:
            for first in range(2, COMMENT_PAGE_CAP + 1, BOARD_PAGE_BATCH):
                batch = [pool.submit(fetch, page) for page in
                         range(first, min(first + BOARD_PAGE_BATCH, COMMENT_PAGE_CAP + 1))]
                for pending in batch:
                    rows = pending.result()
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
    user = comment.get('user') or {}
    bot = user.get('type') == 'Bot'
    if entry['structured']:
        role = (entry['from'].split() or [''])[0].strip('`').lstrip('@')
        role = 'owner' if login(role) in owners else role
        if bot and role == 'owner':
            role = 'unverified-owner'  # a shared account cannot speak as the owner
    else:
        role = 'owner' if author in owners else ''
    posted = instant(entry['posted_at'])
    updated = instant(comment['updated_at']) if comment.get('updated_at') else None
    url, native_url = entry['url'] or '', comment.get('html_url')
    author_id = user.get('id')
    if not (author and updated and updated >= posted and user.get('type') in ('User', 'Bot')
            and type(author_id) is int and author_id > 0 and url and isinstance(native_url, str)
            and url.casefold() == native_url.casefold()):
        author_id = None
    post = _Post(board, entry['comment_id'], url, posted, role,
                 entry['to'], entry['type'], header.get('reply_to', ''),
                 header.get('message_id', ''), entry['summary'], body, author,
                 bool(updated and updated > posted), header.get('run', ''), bot,
                 header.get('from_session', ''), header.get('to_session', ''),
                 header.get('generation', ''), header.get('seen_through', ''), author_id)
    return post, None if _void_intervention_body(post, codec) else codec.successor(body, 'successor')


def _board_tail(read, board: str) -> list:
    """The newest page of comments on ``board``, however old, plus the one before a short one."""
    repo, _, number = board.partition('#')
    total = read(f'/repos/{repo}/issues/{number}').get('comments') or 0
    if not total:
        return []
    last = (total - 1) // COMMENT_PAGE + 1
    pages = (last - 1, last) if last > 1 and 0 < total % COMMENT_PAGE < COMMENT_PAGE // 2 else (last,)
    comments: list = []
    for page in pages:
        rows = read(f'/repos/{repo}/issues/{number}/comments?per_page={COMMENT_PAGE}&page={page}')
        if not isinstance(rows, list):
            raise ValueError('invalid comments response')
        comments.extend(rows)
    return comments


def _read_board(read, board: str, stamp: str) -> tuple[list, list, list[str]]:
    """``(comments since stamp, the tail, gaps)`` of one board."""
    comments, gap = _board_comments(read, board, stamp)
    gaps = [gap] if gap else []
    tail: list = []
    # A window already holding a page reaches as far back as the newest page would.
    if not gap and len(comments) < COMMENT_PAGE:
        try:
            tail = _board_tail(read, board)
        except _READ_ERRORS as exc:
            gaps.append(f'older board posts unread: {board}: {exc}')
    return comments, tail, gaps


def _stamp(since: datetime) -> str:
    return since.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def prefetch_boards(workspace, graph, records, codec, read, since, pool) -> dict:
    """Start reading every declared board on ``pool``, for :func:`collect_pulse_events`
    to take as ``fetched``; the boards need no repository, so both are read at once."""
    repository = next((repo.ref for repo in workspace.repositories.entries), '')
    boards = _declarations(workspace, graph, records, repository, codec).boards
    return {board: pool.submit(_read_board, read, board, _stamp(since)) for board in boards}


def _read_posts(boards, read, since, end, trusted, owners, codec, gaps,
                fetched) -> tuple[list[_Post], list[_Post], set[str], set[str]]:
    """Trusted posts created in ``[since, end)``, older ones from each board's tail,
    both oldest first, the boards whose comments since ``since`` were listed, and the
    boards read whole: every page listed and every comment parsed.

    ``boards`` gains every successor board the posts name, under its predecessor's scopes.
    """
    stamp = _stamp(since)
    wave, answered, whole, posts, older = list(boards), set(), set(), [], []

    def board_read(board):
        return fetched[board].result() if board in fetched else _read_board(read, board, stamp)
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(boards)))) as pool:
        while wave:
            successors = []
            for board, (comments, tail, short_read) in zip(wave, pool.map(board_read, wave)):
                gaps.extend(short_read)
                if not any(gap.startswith('board ') for gap in short_read):
                    answered.add(board)
                seen, parsed = set(), True
                for comment in (*comments, *tail):
                    try:
                        if comment.get('id') in seen:
                            continue
                        seen.add(comment.get('id'))
                        post, link = _post(comment, board, end, trusted, owners, codec)
                    except _READ_ERRORS as exc:
                        gaps.append(f'board {board}: unreadable comment: {exc}')
                        parsed = False
                        continue
                    if link:
                        successor = f"{link['repository']}#{link['issue']}"
                        if successor not in boards:
                            boards[successor] = boards[board]
                            successors.append(successor)
                    if post and post.at < end:
                        (posts if post.at >= since else older).append(post)
                if parsed and not short_read:
                    whole.add(board)
            wave = successors
    posts.sort(key=lambda post: (post.at, post.comment_id or 0))
    older.sort(key=lambda post: (post.at, post.comment_id or 0))
    return posts, older, answered, whole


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


def _rules(role: str) -> bool:
    return role in ('owner', 'lead') or role.endswith('-lead')


def _addressees(to: str, owners) -> tuple[str, ...]:
    """The roles a ``to:`` header names, the first first; the owner's handle reads ``owner``."""
    names = []
    for part in re.split(r'[;+,]', to or ''):
        name = '-'.join(re.sub(r'\([^)]*\)', '', part).strip(' `*.').lstrip('@').split())
        if name and name.casefold() not in ('all', 'none', '-'):
            names.append('owner' if name.casefold() == 'owner' or login(name) in owners else name)
    return tuple(dict.fromkeys(names))


def _post_scope(graph, declared, post) -> str | None:
    scopes = declared.boards.get(post.board, ())
    return declared.scope_of(graph, post.role) or (next(iter(scopes)) if len(scopes) == 1 else None)


def _check_in_report(body: str, checkin) -> tuple[str, int | None] | None:
    """``(state, blocked)`` the ``check-in:`` line of ``body`` reports, ``None`` without one.

    The workspace's own check-in parser reads a well-formed line; one it refuses is read
    loosely so a malformed report is still seen. ``blocked`` is ``None`` when the line
    states no count.
    """
    if checkin and (line := checkin(body)):
        return line['state'], line['blocked']
    if not (head := _CHECK_IN_LINE.search(body)):
        return None
    count = _BLOCKED_COUNT.search(head[0])
    return head[1] or '', int(count[1]) if count else None


#: An EC2 instance id: the host a session label names, however much prose surrounds it.
_EC2_SESSION = re.compile(r'\bi-[0-9a-f]{8,17}\b', re.IGNORECASE)


def _session_identity(session: str) -> str:
    """``session`` as the host it names: its one EC2 instance id, else the string it is.

    A legacy label (``omp-fleet worker i-0a04cbb936d0732fe (no public session URL)``) and
    the canonical ``i-0a04cbb936d0732fe`` name the same host, so custody a board shows
    must read them as one holder. Two ids name nothing in particular and no id is not a
    host at all, so both are compared as written.
    """
    found = {match.lower() for match in _EC2_SESSION.findall(session or '')}
    return found.pop() if len(found) == 1 else (session or '').strip()


def _is_stale_holder(post: _Post, item: dict) -> bool:
    """Whether ``post`` speaks for ``item``'s role from a holder it has moved past: an
    older generation, or another host of the same generation.

    Sessions are compared as the host they name (:func:`_session_identity`), so the one
    host spelled as legacy prose and as its bare instance id is one holder.
    """
    held, claimed = item['generation'], post.generation
    if held.isdigit() and claimed.isdigit() and int(claimed) != int(held):
        return int(claimed) < int(held)
    session, other = _session_identity(item['session']), _session_identity(post.session)
    return bool(session and other and session != other)


def _resolves(post: _Post, item: dict) -> bool:
    """Whether ``post`` carries an affirmative ``resolved:`` line naming ``item``.

    An answer, a ruling or an acknowledgement settles nothing: recovery is stated, by the
    block's own author or by a lead or the owner, on the block's own board and never by a
    post that was edited after it was read.
    """
    if post.edited or post.board != item['board'] or not (_rules(post.role) or post.role == item['author']):
        return False
    refs = {ref for ref in (item['comment_id'], item['message_id'], item['url']) if ref}
    return any((match := _RESOLVED.match(line.replace('`', ''))) and _resolved_ref(match[1]) in refs
               for line in post.body.splitlines())


def _blockers(graph, declared, posts, owners, workspace: str,
              floor: datetime | None = None, checkin=None) -> list[BlockerItem]:
    """Posted blocks, kept open until recovery is stated.

    A block is a ``BLOCKED`` post, or the aggregate a role's check-in reports: the
    ``blocked`` state, or a positive ``blocked=N`` whatever the state says. An answer
    (a ruling, an acknowledgement, "stay parked") does not close one. A block closes on a
    ``resolved:`` line naming it (:func:`_resolves`); an aggregate also closes when its
    reporter's own newer check-in, of the same run and board, reports ``blocked=0``, which
    never touches that reporter's explicit ``BLOCKED`` posts. A session its holder has moved
    past (:func:`_is_stale_holder`) neither refreshes nor closes the aggregate.

    A block addressed to the owner closes on no bot post: on a shared account neither a
    ruling nor the author's own ``from:`` is verified. Of the blocks older than ``floor``
    only those resolved since it, and each author's latest unresolved one, are kept.

    A bot check-in is one post of a recurring series, so it refreshes the open aggregate it
    already stands in for rather than appending a copy of it: the series is read over every
    unresolved item, not only the ones a bot post may close, and the block's
    owner-protection is only ever raised, never lowered.
    """
    items: list[dict] = []
    for post in posts:
        open_items = [item for item in items
                      if not item['resolved_at'] and not (post.bot and item['for_owner'])]
        for item in open_items:
            if _resolves(post, item):
                item.update(resolved_by=post.role, resolved_at=post.at)
        report = _check_in_report(post.body, checkin) if post.type in ('STATUS', 'ACK') else None
        state, count = report or ('', None)
        # The closing reader keeps the bot/owner filter above, so a bot post never
        # reconciles an owner block; the check-in reader deliberately does not, so a
        # bot check-in refreshes that block instead of posting a second copy of it.
        aggregate = next((item for item in items if item['kind'] == 'aggregate'
                          and (item['board'], item['author'], item['run'])
                          == (post.board, post.role, post.run)
                          and not item['resolved_at']), None)
        if report and count == 0 and state != 'blocked':
            if (aggregate and not (post.bot and aggregate['for_owner'])
                    and not post.edited and not _is_stale_holder(post, aggregate)):
                aggregate.update(resolved_by=post.role, resolved_at=post.at)
            continue
        raised = report and (state == 'blocked' or bool(count))
        if post.type == 'BLOCKED':
            if any(post.message_id and item['message_id'] == post.message_id for item in items):
                continue  # a corrected repost of the same block
            summary, kind = post.summary, 'explicit'
        elif raised:
            label = f'check-in: {state}' + (f' | blocked={count}' if count else '')
            summary = next((line.strip(' *-') for line in post.body.splitlines()
                            if _BLOCK_LINE.match(line)), label)
            if aggregate:
                if not _is_stale_holder(post, aggregate):
                    aggregate.update(summary=short(summary, SUMMARY_LIMIT),
                                     session=post.session, generation=post.generation,
                                     for_owner=aggregate['for_owner']
                                     or 'owner' in _addressees(post.to, owners))
                continue
            kind = 'aggregate'
        else:
            continue
        items.append(dict(board=post.board, author=post.role, message_id=post.message_id,
                          comment_id=str(post.comment_id), summary=short(summary, SUMMARY_LIMIT),
                          scope=_post_scope(graph, declared, post), kind=kind, run=post.run,
                          session=post.session, generation=post.generation,
                          opened_at=post.at, resolved_by=None, resolved_at=None, url=post.url,
                          for_owner='owner' in _addressees(post.to, owners)))
    if floor:
        latest = {(item['board'], item['author'], item['kind']): item for item in items
                  if item['opened_at'] < floor and not item['resolved_at']}
        items = [item for item in items if item['opened_at'] >= floor
                 or item['resolved_at'] and item['resolved_at'] >= floor
                 or latest.get((item['board'], item['author'], item['kind'])) is item]
    return [BlockerItem(ref=item['board'], scope=item['scope'], summary=item['summary'],
                        author=item['author'], opened_at=item['opened_at'].isoformat(),
                        resolved=bool(item['resolved_at']), resolved_by=item['resolved_by'],
                        resolved_at=item['resolved_at'] and item['resolved_at'].isoformat(),
                        workspace=workspace, receipt=item['url'])
            for item in items]


#: Replies that acknowledge or re-ask rather than answer.
_NOT_AN_ANSWER = frozenset({'ACK', 'CLAIM', 'REQUEST', 'BLOCKED', INTERVENTION_TYPE})


def _answered(request: _Post, lead: str, addressees, later, resolutions) -> bool:
    """Whether a later post settles ``request``: a ruling naming it, an addressee's
    reply to it or a ``resolved:`` line. One led by the owner closes on no bot post."""
    refs = [ref for ref in (str(request.comment_id or ''), request.message_id, request.url) if ref]
    for post in later:
        if lead == 'owner' and post.bot:
            continue
        replied = any(ref in post.reply_to for ref in refs)
        if (_rules(post.role) and (post.type in resolutions or post.type == 'PROSE-OWNER')
                and (replied or any(ref in post.body for ref in refs))):
            return True
        if replied and post.role in addressees and post.type not in _NOT_AN_ANSWER:
            return True
        if any((match := _RESOLVED.match(line)) and _resolved_ref(match[1]) in refs
               for line in post.body.splitlines()):
            return True
    return False


def _request_line(post: _Post) -> str:
    """The first line a post says, past its header and check-in line."""
    body = re.split(r'\n[ \t\r]*\n', post.body.lstrip('\n'), maxsplit=1)[-1]
    return next((text for line in re.sub(r'(?s)<!--.*?-->', '', body).splitlines()
                 if (text := line.strip(' #*->`')) and not text.startswith('check-in:')), post.summary)


def _post_asks(graph, declared, posts, blockers, resolutions, owners, codec, pulls, floor, end,
               workspace, asked) -> list[AskItem]:
    """An ask per unanswered ``REQUEST`` or open ``BLOCKED`` naming roles; ``asked``
    are receipts a ``LOOP:`` ask already stands for. Of those older than ``floor``
    only the latest per board, sender and lead is kept."""
    open_blocks = {item.receipt for item in blockers if not item.resolved}
    reposted = {(post.role, post.message_id): post.url for post in posts
                if post.type == 'REQUEST' and post.message_id}
    found = {}
    for index, post in enumerate(posts):
        if post.url in asked or post.type == 'REQUEST' and post.message_id and \
                reposted[post.role, post.message_id] != post.url:
            continue
        if not (post.type == 'REQUEST' or post.type == 'BLOCKED' and post.url in open_blocks):
            continue
        roles = _addressees(post.to, owners)
        if not roles or (post.type == 'REQUEST'
                         and _answered(post, roles[0], roles, posts[index + 1:], resolutions)):
            continue
        line = _request_line(post)
        expect = codec.fields(post.body.lstrip('\n')).get('expect', '')
        action, deadline = _deadline(expect) if expect else (
            'unblock' if post.type == 'BLOCKED' else 'answer the request', None)
        repository = post.board.partition('#')[0]
        named = {key for number in re.findall(r'(?<![\w/])#(\d+)\b', f'{expect} {line}')
                 if (key := f'{repository}#{number}') in pulls}
        ref = next(iter(named)) if len(named) == 1 else post.board
        key = (post.board, post.role, roles[0]) if post.at < floor else post.url
        found[key] = AskItem(
            owners=roles, scope=pulls[ref]['owner'] if ref in pulls else _post_scope(graph, declared, post),
            subject=short(line, TITLE_LIMIT), action=short(action, SUMMARY_LIMIT),
            since=post.at.isoformat(), deadline=deadline, receipt=post.url, ref=ref,
            age_s=int((end - post.at).total_seconds()), workspace=workspace)
    return list(found.values())


#: A ``Waiting on`` line that names nothing, or records that the wait is over.
_NO_WAIT = re.compile(r'^\W*(?:none|nothing|n/?a|not blocked|no blocker)\b|^\W*$|\bgiven on\b|\bnow accepted\b',
                      re.IGNORECASE)
_OWNER_WAIT = re.compile(
    r"\bowner(?:'s|’s|s')?\s+(?:(?!recorded|given|made)[\w-]+\s+){0,2}?(?:decisions?|rulings?|approvals?"
    r"|approves?|landing|allocation|sign-?off|choice|call|run start)\b"
    r"|\b(?:awaiting|waiting (?:on|for)|until|when) (?:the )?owner\b|\bowner[- ](?:gated|only decision)\b",
    re.IGNORECASE)
_WAIT_LINE = re.compile(r'^\s*(?:\*\*)?(?:Waiting on|Hold):(?:\*\*)?[ \t]*(.*)$')
_MD_LINK = re.compile(r'\[([^\]\n]*)\]\([^)\n]*\)')


def _wait_line(root: Path, plan: Path) -> tuple[str, int, str] | None:
    """``(path, line number, text)`` of the first ``Waiting on:`` or ``Hold:`` that
    names something, in ``plan`` or the task table beside it."""
    for path in (plan, plan.with_name('tasks.md')):
        try:
            lines = (root / path).read_text(encoding='utf-8').splitlines()
        except OSError:
            continue
        for number, line in enumerate(lines, 1):
            if not (match := _WAIT_LINE.match(line)):
                continue
            text = match[1].strip()
            if not text:  # a list on the lines after the field line
                text = next((item.strip(' -*') for item in lines[number:] if item.strip()), '')
            if not _NO_WAIT.search(text):
                return path.as_posix(), number, text
    return None


def _line_time(root: Path, path: str, line: int) -> datetime | None:
    """When ``line`` was last written; in a shallow clone, the latest it can have been."""
    shown = git_result(root, 'blame', '--porcelain', '-L', f'{line},{line}', '--', path)
    if shown.returncode:
        return None
    stamp = re.search(r'^committer-time (\d+)$', shown.stdout, re.MULTILINE)
    return datetime.fromtimestamp(int(stamp[1]), timezone.utc) if stamp else None


def _record_waits(workspace, graph, records, declared, owners, moving,
                  end) -> tuple[list[AskItem], frozenset[str]]:
    """``(asks, waiting)``: what each active project that merged no product lately
    (not in ``moving``) says it waits on, aged from when that line was written, the
    owner's to decide or its orchestrator's, else nobody's; and every active project
    that says it waits, moving or not, whose bottlenecks that explains."""
    found, waiting = [], set()
    for record in records:
        project = str(record.ref)
        source = Path(record.source.path)
        if (record.ref.kind != 'project' or project not in graph.project_tasks or source.name != 'plan.md'
                or not_worked(workspace, record)):
            continue
        if hit := _wait_line(workspace.root, source):
            waiting.add(project)
            if project not in moving:
                found.append((project, record, *hit))
    if not found:
        return [], frozenset(waiting)
    root = workspace.root
    with ThreadPoolExecutor(max_workers=min(8, len(found))) as pool:
        times = list(pool.map(lambda row: _line_time(root, row[2], row[3]), found))
    asks = []
    for (project, record, path, number, text), at in zip(found, times):
        text = _MD_LINK.sub(r'\1', text).replace('**', '').replace('`', '')
        if 'owner' in _addressees(' '.join(re.findall(r'@[\w-]+', text)).replace(' ', ';'), owners) \
                or _OWNER_WAIT.search(text):
            roles, action = ('owner',), 'decide'
        else:
            named = _ROLE_NAME.findall(record.fields.get('Owner') or '')
            lanes = [role for lane, projects in graph.lane_projects.items() if project in projects
                     for role, scopes in declared.roles.items()
                     if lane in scopes and role.endswith('-orchestrator')]
            roles = tuple(sorted(named, key=lambda role: not role.endswith('-orchestrator'))[:1]
                          or sorted(lanes)[:1])
            action = 'clear the wait'
        asks.append(AskItem(
            owners=roles, scope=project, subject=short(text, TITLE_LIMIT), action=action,
            since=at and min(at, end).isoformat(), receipt=f'{path}:{number}', ref=project,
            age_s=at and max(0, int((end - at).total_seconds())), workspace=graph.workspace))
    return asks, frozenset(waiting)


_PR_TOKEN = (r'(?:https://github\.com/(?P<urlrepo>[\w.-]+/[\w.-]+)/pull/(?P<urlnum>\d+)'
             r'|(?<![\w/#.-])(?P<repo>[\w.-]+(?:/[\w.-]+)?)?#(?P<num>\d+)(?![\d/]))')
_SUPERSEDED_AFTER = re.compile(
    _PR_TOKEN + r'\s*\)?\s*(?:\([^()#\n]{0,60}\)\s*)?\(?\s*'
    r'(?:(?:is|was|stays|remains|now|has|been|being|got|cleanly|already|closed|marked|as|\u2014|\u2013|-|:)'
    r'\s*){0,5}superseded\b(?!\s+(?:(?:the|PR|conflicting|draft|pin)\s+){0,2}(?:[\w./-]*#\d|https://))',
    re.IGNORECASE)
_SUPERSEDED_BEFORE = re.compile(
    r'\bsupersede[ds]?\s+(?:(?:the|PR|pull request|conflicting|draft|pin)\s+){0,2}' + _PR_TOKEN,
    re.IGNORECASE)
_SUPERSEDED_REVERSED = re.compile(_PR_TOKEN + r'\s*(?:(?:is|was)\s+)?(?:not|no longer)\s+superseded\b',
                                  re.IGNORECASE)
_HEDGED = re.compile(r'\b(?:if|unless|whether|until|once|when|not|never)\b[^.;\n]{0,25}$', re.IGNORECASE)


def _superseded(texts, pulls) -> frozenset[str]:
    """The open pull requests that ``texts``, ``(body, repository)`` oldest first,
    name as superseded by their exact number; a later denial takes it back."""
    repos = {key.partition('#')[0] for key in pulls}
    found: set[str] = set()
    for body, default in texts:
        if 'supersede' not in body.casefold():
            continue
        text = _MD_LINK.sub(r'\1', body).replace('`', '').replace('*', '')
        for pattern, named in ((_SUPERSEDED_AFTER, True), (_SUPERSEDED_BEFORE, True),
                               (_SUPERSEDED_REVERSED, False)):
            for match in pattern.finditer(text):
                if named and _HEDGED.search(text, max(0, match.start() - 40), match.start()):
                    continue
                if match['urlrepo']:
                    key = f"{match['urlrepo']}#{match['urlnum']}"
                else:
                    repo = match['repo'] or default
                    if '/' not in repo:
                        repo = next((r for r in repos if r.rpartition('/')[2] == repo), '')
                    key = f"{repo}#{match['num']}"
                if key in pulls:
                    (found.add if named else found.discard)(key)
    return frozenset(found)


def _pull_comments(read, pulls, trusted, end, gaps) -> list[tuple[datetime, str, str]]:
    """``(posted, body, repository)`` of the newest trusted comments of each
    repository with an open pull request."""
    repos = sorted({key.partition('#')[0] for key in pulls})

    def newest(repo):
        try:
            rows = read(f'/repos/{repo}/issues/comments?sort=updated&direction=desc&per_page={COMMENT_PAGE}')
            found = []
            for row in rows:
                body = row.get('body') or ''
                if 'supersede' not in body.casefold():
                    continue
                if (login((row.get('user') or {}).get('login')) in trusted
                        or row.get('author_association') in _TRUSTED_ASSOCIATIONS or _installed_app(row)):
                    at = instant(row['created_at'])
                    if at < end:
                        found.append((at, body, repo))
            return found, None
        except _READ_ERRORS as exc:
            return [], f'{repo}: pull request comments unread: {exc}'

    if not repos:
        return []
    comments = []
    with ThreadPoolExecutor(max_workers=min(8, len(repos))) as pool:
        for found, gap in pool.map(newest, repos):
            comments.extend(found)
            if gap:
                gaps.append(gap)
    return comments


def _loop_ref(value: str) -> str:
    """The ref a ``LOOP:`` line names: the field before the first ``|``,
    backticks and surrounding whitespace stripped, so a ref carrying spaces
    (``org/app#31:p3 join rs3``) stays intact."""
    return value.split('|', 1)[0].replace('`', '').strip()


def _canonical_ref(ref: str, repository: str, repositories) -> str:
    """``ref`` with its repository spelled whole: a bare ``#N`` is the board's,
    ``name#N`` the one declared repository so named."""
    repo, sign, rest = ref.partition('#')
    if not sign:
        return ref
    if not repo:
        return repository + ref
    if '/' not in repo:
        found = [r for r in repositories if r.rpartition('/')[2].casefold() == repo.casefold()]
        if len(found) == 1:
            return f'{found[0]}#{rest}'
    return ref


def _stated_due(fields: dict) -> str:
    """The due time one ledger entry states for its loop: its ``original_due=``, else
    the time its ``expect=`` names; empty when neither reads as an instant."""
    stated = fields.get('original_due', '').strip()
    try:
        instant(stated.rstrip('.'))
        return stated
    except ValueError:
        return _deadline(fields.get('expect', ''))[1] or ''


def _custody_of(post: _Post) -> tuple:
    """The ``(role, session, generation)`` a post's envelope states for its sender."""
    return post.role, post.session, int(post.generation) if post.generation.isdigit() else None


def _handover_verdict(post: _Post, ref: str, entries, by_id, custody, carriers) -> bool | None:
    """Whether ``post`` is the successor's acknowledgement that takes loop ``ref`` over.

    Custody has moved only once both sides say so on the board. The former holder
    addressed a handover that names ``ref`` to this role and session; this post
    answers it from that session at a later generation, has read through it and
    carries the loop with itself as an owner. The former holder is the one the board
    already shows carrying the loop, or the holder of record the last transfer made.
    The labels are never authority, so this decides only what no longer settles the
    loop: a transfer nobody confirms leaves the loop as it was.

    ``None`` is an acknowledgement the read cannot judge: it answers a handover the
    window does not show (it read through a comment the window lacks), or the window
    shows the handover but not the former holder carrying the loop. The transfer may
    well have happened before the window; that is not the same as no transfer.
    """
    if not (post.session and post.generation.isdigit() and post.seen_through.isdigit()):
        return False
    owners = {name.strip().lstrip('@') for _, fields in entries
              for name in re.split(r'[;+]', fields.get('owner', ''))}
    if post.role not in owners:
        return False
    held = custody.get(ref)
    handover = by_id.get((post.board, post.reply_to.strip()))
    if handover is None:
        return (None if held is None and int(post.generation) > 1
                and post.reply_to.strip().casefold() not in ('', 'none', '-')
                and (post.board, post.seen_through) not in by_id else False)
    if (handover.at >= post.at or not handover.comment_id
            or not handover.generation.isdigit() or not handover.to_session
            or (handover.role, handover.session) == (post.role, post.session)):
        return False
    if (post.role not in _addressees(handover.to, ()) or handover.to_session != post.session
            or int(post.generation) <= int(handover.generation)
            or int(post.seen_through) < int(handover.comment_id)
            or '#' + ref.partition('#')[2].casefold() not in handover.body.casefold()):
        return False
    if held is None:
        return handover.role in carriers[ref] if carriers[ref] else None
    return held == (handover.role, handover.session, int(handover.generation))


def _displaced(post: _Post, ref: str, custody) -> bool:
    """Whether ``post`` speaks for ``ref`` under the role of its holder of record, but not
    as the holder: a stale session or generation of the same role is no one's ledger."""
    held = custody.get(ref)
    return held is not None and held[0] == post.role and held != _custody_of(post)


def _loops(posts, repositories, floor: datetime | None = None):
    """``(obligations, named, dropped)`` of the ``LOOP:`` ledgers in ``posts``, oldest first.

    ``obligations`` maps ``(sender, run, ref, board)`` to the post that last named it
    and its ``(state, fields)`` entries; the sender is the role, else the board. A
    ``STATUS`` carrying ``LOOP:`` lines is its sender's whole ledger for that run on
    that board, so an open loop it omits is ``dropped``, mapped to the ledger that
    omitted it; a mirror of the loop on another board is a ledger of its own.
    ``named`` is the refs of each role's latest ledger on each board.

    Two things are read from every post, however old, and only ledgers at or after
    ``floor`` are carried:

    * A loop's due time is fixed when it is first stated (``original_due=``, else the
      time its ``expect=`` names), and every later ledger for the ref carries that
      value as ``original_due``: a re-post can neither move nor drop it. Resolving the
      loop frees the ref, so a later loop on it starts afresh.
    * Custody moves only through a handover the successor acknowledges
      (:func:`_handover_verdict`). A ``resolved:`` line then closes its ref for every
      ledger only when its sender's role, session and generation are the holder of
      record; before any confirmed transfer, a line closes the ref only for the ledgers
      of its own board and run (a sibling board retiring its own mirror closes nothing
      here), whichever its sender. A refused line is a request to verify, never a closure. A ledger of the
      holder's own role from another session or generation (:func:`_displaced`) neither
      replaces the holder's entry nor drops it by leaving it out, whole-ledger
      ``STATUS`` or not.
    * An acknowledgement the window cannot verify (its handover or the former holder's
      ledger lies before the window) still names the loop's holder, but nothing is
      known to have been closed by whoever it was: the loop stays open, never closed
      by the line of a role whose standing the window cannot show.
    """
    carried, named, dropped = {}, {}, {}
    # Due times, custody and carriers are each one board's: a mirror of a loop on another
    # board neither locks its due time, holds it nor settles it.
    boards_locked, boards_custody = defaultdict(dict), defaultdict(dict)
    boards_carriers = defaultdict(lambda: defaultdict(set))
    boards_unverified: defaultdict[str, set[str]] = defaultdict(set)
    by_id = {}
    for post in posts:
        for ident in (post.message_id, str(post.comment_id or ''), post.url):
            if ident:
                by_id[post.board, ident] = post
        if 'LOOP:' not in post.body and 'resolved:' not in post.body.casefold():
            continue
        locked, custody, carriers = (boards_locked[post.board], boards_custody[post.board],
                                     boards_carriers[post.board])
        unverified = boards_unverified[post.board]
        repository = post.board.partition('#')[0]
        mentioned, resolved = defaultdict(list), set()
        for line in post.body.splitlines():
            line = line.replace('`', '')
            if match := _LOOP.match(line):
                ref = _loop_ref(match[1])
                parts = [part.strip() for part in match[1].split('|')[1:]]
                state = parts[0].split()[0].upper() if parts and parts[0] else ''
                mentioned[_canonical_ref(ref, repository, repositories)].append(
                    (state, dict(part.partition('=')[::2] for part in parts[1:])))
            elif match := _RESOLVED.match(line):
                resolved.add(_canonical_ref(_resolved_ref(match[1]), repository, repositories))
        for ref, entries in mentioned.items():
            verdict = _handover_verdict(post, ref, entries, by_id, custody, carriers)
            if verdict is not False:
                custody[ref] = _custody_of(post)
                if verdict is None:
                    unverified.add(ref)
            carriers[ref].add(post.role)
            for index, (state, fields) in enumerate(entries):
                if ref not in locked and (due := _stated_due(fields)):
                    locked[ref] = due
                if ref in locked:
                    entries[index] = state, {**fields, 'original_due': locked[ref]}
        settled = {ref for ref in resolved
                   if ref not in custody or ref not in unverified and custody[ref] == _custody_of(post)}
        held_by_post = {ref for ref in settled if ref in custody}
        for ref in settled:
            for table in (locked, custody, carriers):
                table.pop(ref, None)
        # A same-role post that is not the holder never speaks for a held loop.
        ledger = bool(mentioned)
        stale = {ref for ref in custody if _displaced(post, ref, custody)}
        for ref in stale.intersection(mentioned):
            del mentioned[ref]
        if floor is not None and post.at < floor:
            continue
        if settled:
            # A line settles what its own run carries on its own board; only the holder of
            # record settles the ledgers of every run, as a transfer confirmed on the board.
            for table in (carried, dropped):
                for key in [key for key in table
                            if key[2] in settled and key[3] == post.board
                            and (key[1] == post.run or key[2] in held_by_post)]:
                    del table[key]
        if 'LOOP:' in post.body and (mentioned or settled):
            named[post.board, post.run, post.role] = tuple({*mentioned, *settled})
        if not ledger:
            continue
        sender = post.role or post.board
        if post.type == 'STATUS':
            for key in [key for key in carried
                        if (key[0], key[1], key[3]) == (sender, post.run, post.board)
                        and key[2] not in mentioned and key[2] not in stale]:
                entries = carried.pop(key)[1]
                if any(state in _OPEN_LOOPS for state, _ in entries):
                    dropped[key] = (post, entries)
        for ref, entries in mentioned.items():
            carried[sender, post.run, ref, post.board] = (post, entries)
            dropped.pop((sender, post.run, ref, post.board), None)
    return carried, named, dropped


def _settled_by_merge(expect: str, target: str) -> bool:
    """Whether merging ``target`` is all a loop expecting ``expect`` waited for."""
    action = _deadline(expect)[0]
    return not action or bool(_PR_STEP.search(action)) and not _PAST_MERGE.search(action) and all(
        number == _number(target) for number in re.findall(r'#(\d+)', action))


def _dropped_rows(dropped, merged, superseded) -> list[DroppedRow]:
    """One finding per sender naming the open loops its newer ledgers left out,
    newest first; a loop its pull request closed was not dropped."""
    left = defaultdict(list)
    for (sender, _, ref, _), (ledger, entries) in dropped.items():
        target = ref.partition(':')[0]
        if target not in superseded and not (target in merged and all(
                _settled_by_merge(fields.get('expect', ''), target) for _, fields in entries)):
            left[sender].append((ledger.at, ref, ledger.url))
    found = []
    for sender, loops in sorted(left.items()):
        loops.sort(reverse=True)
        refs = tuple(ref for _, ref, _ in loops)
        named = ', '.join(refs[:3])
        if len(refs) > 3:
            named += f' +{len(refs) - 3} more'
        latest = loops[0][2]
        found.append(DroppedRow(sender, refs, latest,
                                f'loop DROPPED: {sender} left {len(refs)} unresolved out of its '
                                f'ledger: {named} (latest {latest})'))
    return found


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


class _Obligation(NamedTuple):
    """One ask being merged from the ledger lines that name it; the fields past
    ``roles`` gather what every copy says."""

    sender: str
    run: str
    ref: str
    receipt: str
    roles: tuple[str, ...]
    owners: dict
    actions: dict
    deadlines: list
    sources: dict
    attempts: list
    claimants: dict


def _obligation_keys(ref: str, lead: str, cited) -> list[tuple]:
    """What makes two ledger lines one obligation: the whole key, ``#N:topic``
    included, with the same lead; or the same number and topic, the same lead and
    a shared receipt or request, however the repository was spelled."""
    target, _, topic = ref.partition(':')
    target, topic = target.strip().casefold(), ' '.join(topic.split()).casefold()
    lead = login(lead)
    return [(target, topic, lead),
            *((_number(target), topic, lead, url) for url in cited if topic)]


def _loop_asks(graph, declared, obligations, owners, pulls, merged, superseded, end,
               workspace) -> list[AskItem]:
    """One ask per distinct loop obligation that is open, or verified moving past
    its original due time. Copies across ledgers merge, keeping every action and
    watcher and the earliest original due time; a later attempt's own ``expect``
    time is kept apart as ``attempt_deadline``, never in its place. A ``superseded``
    pull request closes its loops; a ``merged`` one only those that waited for
    nothing past it."""
    found: list[_Obligation] = []
    by_key: dict[tuple, _Obligation] = {}
    newest_first = sorted(obligations.items(), key=lambda item: item[1][0].at, reverse=True)
    for (sender, run, ref, _), (post, entries) in newest_first:
        target = ref.partition(':')[0].strip()
        if target in superseded:
            continue
        for state, fields in entries:
            action, attempt = _deadline(fields.get('expect', ''))
            # A loop is judged against the due time it first stated, not the latest re-post's.
            deadline = _deadline('@' + _stated_due(fields))[1] or attempt
            # Verified moving stands only until what it expected falls due.
            overdue = state == 'VERIFIED_MOVING' and deadline and end - instant(deadline) > LATE_GRACE
            if not (state in _OPEN_LOOPS or overdue) or target in merged and _settled_by_merge(
                    fields.get('expect', ''), target):
                continue
            named = (role.strip().lstrip('@')
                     for role in re.split(r'[;+]', fields.get('owner', '')))
            roles = tuple(dict.fromkeys('owner' if login(role) in owners else role
                                        for role in named if role))
            if not roles:
                continue
            receipt, request = (fields.get(name, '').partition(',')[0].strip()
                                for name in ('receipt', 'request'))
            keys = _obligation_keys(ref, roles[0],
                                    [url for url in (receipt, request) if url.startswith('https://')])
            receipt = receipt if receipt.startswith('https://') else post.url
            held = next((by_key[key] for key in keys if key in by_key), None)
            if held is None:
                held = _Obligation(sender, run, ref, receipt, roles, {}, {}, [], {}, [], {})
                found.append(held)
            for key in keys:
                by_key.setdefault(key, held)
            held.owners.update(dict.fromkeys(roles))
            if action:
                held.actions.setdefault(action.casefold(), action)
            if deadline:
                held.deadlines.append(deadline)
            if attempt:
                held.attempts.append(attempt)
            if claimant := fields.get('claimant', '').strip().lstrip('@'):
                held.claimants.setdefault(claimant)
            held.sources[receipt] = None

    asks, ids = [], set()
    for held in found:
        target, _, topic = held.ref.partition(':')
        target = target.strip()
        pull = pulls.get(target)
        if pull:
            scope = pull['owner']
        else:
            lanes = {declared.scope_of(graph, role) for role in held.roles} - {None, *graph.release_lanes}
            if len(lanes) != 1:
                lanes = declared.boards.get(target, set()) - set(graph.release_lanes)
            scope = next(iter(lanes)) if len(lanes) == 1 else None
        since = pull['since'] if pull else None
        lead = held.roles[0]
        original = min(held.deadlines, key=instant, default=None)
        latest = max(held.attempts, key=instant, default=None)
        ident = held.ref
        for suffix in (f' ({held.sender} {held.run})', f' ({held.sender} {held.run} {lead})'):
            if ident in ids:
                ident = held.ref + suffix
        ids.add(ident)
        asks.append(AskItem(
            owners=(lead, *(role for role in held.owners if role != lead)), scope=scope,
            subject=short(topic.strip() or (pull and pull['title']) or target, TITLE_LIMIT),
            action=short(' \u00b7 '.join(held.actions.values()), SUMMARY_LIMIT),
            since=since and since.isoformat(),
            deadline=original, receipt=held.receipt,
            ref=target, age_s=since and int((end - since).total_seconds()), workspace=workspace,
            id=ident, sources=tuple(held.sources) if len(held.sources) > 1 else (),
            claimant=next(iter(held.claimants), CLAIMANT_UNKNOWN),
            attempt_deadline=latest if latest and original and instant(latest) > instant(original)
            else None))
    return asks


def _with_awaiting(asks, awaiting, pulls, end, workspace) -> list[AskItem]:
    """One owner ask per green pull request awaiting the owner, folding in one posted
    ask for it the owner leads. Any other obligation stays its own ask, lead and
    watchers as posted: one that only names the owner a watcher is its lead's to move."""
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

        posted = [ask for ask in asks if ask.lead == 'owner' and (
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


def _open_pulls(graph, changes, end, inactive) -> dict[str, dict]:
    """Every pull request still in review at ``end``, keyed by change id."""
    latest = {}
    for change in changes:
        if change.at < end and '#' in change.id:
            held = latest.get(change.id)
            if not held or STEPS.index(change.step) >= STEPS.index(held.step):
                latest[change.id] = change
    return {key: dict(title=c.title,
                      url=c.url or 'https://github.com/{}/pull/{}'.format(*key.split('#', 1)),
                      draft=c.draft, updated=c.updated_at or c.at, since=c.at,
                      owner=change_owner(graph, c.scope, c.release, inactive) or project_of(graph, c.scope),
                      card=c.scope if c.role == 'deliverable' and str(c.scope).startswith('task:') else None,
                      requested=c.requested_reviewers, checks=c.checks, decision=c.review_decision,
                      conflicted=c.conflicted)
            for key, c in latest.items()
            if c.step == 'in-review' and (not c.closed_at or c.closed_at >= end)}


def _review_states(pulls, superseded, owners, end, live):
    """``(notes, review states, awaiting the owner)`` of the open pull requests.

    ``live`` is ``False`` for a past instant, where only drafts and what posts
    superseded by then can be told; reviewers and checks are today's.
    """
    notes, states, awaiting = {}, {}, {}
    for key, pull in pulls.items():
        if not live:
            states[key] = 'draft' if pull['draft'] else 'superseded' if key in superseded else ''
            if pull['draft'] or key in superseded:
                notes[key] = states[key]
            continue
        stale = end - pull['updated'] > STALE_REVIEW
        owner = sorted(name for name in pull['requested'] or () if login(name) in owners)
        state = ('draft' if pull['draft'] else 'superseded' if key in superseded
                 else 'conflicts' if pull['conflicted']
                 else 'changes_requested' if pull['decision'] == 'CHANGES_REQUESTED'
                 else 'inactive' if stale else 'waiting_on_owner' if owner
                 else 'waiting_on_review' if pull['requested'] or pull['decision'] == 'REVIEW_REQUIRED'
                 else 'ready' if pull['checks'] == 'SUCCESS' and pull['conflicted'] is False
                 # Green checks say nothing of a merge GitHub has not computed: never ready.
                 else '' if pull['checks'] == 'SUCCESS' or pull['requested'] is None
                 and pull['checks'] is None else 'waiting_on_review')
        states[key] = state
        if stale:
            notes[key] = BACKLOG_NOTE
        elif state in ('draft', 'superseded'):
            notes[key] = state
        elif state == 'conflicts':
            notes[key] = 'conflicts with its base'
        elif state == 'changes_requested':
            notes[key] = 'changes requested'
        elif owner and pull['checks'] == 'SUCCESS':
            awaiting[key] = owner[0]
            notes[key] = f'waiting on @{owner[0]}: review and merge'
    return notes, states, awaiting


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
    """The earliest instant of each card transition, and ``every`` one seen. One that
    does not ``stand`` is counted but never says where the card is now: control
    changes are read only as far back as the window.

    Custody is ordered by ``(instant, order)``, ``order`` being a task event's place
    in its log, so events stamped alike keep the log's order; other evidence is
    ``-1`` and never follows a release or landing of the same instant."""

    def __init__(self):
        self.rows = {}
        self.every = []
        #: ``card -> [(state, (instant, order))]`` of what says where it is now,
        #: ``released`` included.
        self.custody = defaultdict(list)
        #: ``card -> latest explicit start``, which reopens a landed or reviewed card.
        self.restarts = {}
        #: ``(card, instant)`` of every explicit claim, however many a card has.
        self.claims = []
        #: ``card -> [(instant, accepted)]`` each time its task events opened or accepted it.
        self.accepting = defaultdict(list)

    def release(self, card, at, order):
        self.custody[card].append(('released', (at, order)))

    def accepted_at(self, card, at):
        """Whether the task events of ``card`` held it accepted at ``at``."""
        held = [accepted for when, accepted in self.accepting.get(card, ()) if when <= at]
        return bool(held) and held[-1]

    def add(self, card, state, at, evidence, *, pr=None, verdict=None, stands=True,
            reopens=False, order=-1, linked=False):
        if reopens:
            self.restarts[card] = max((at, order), self.restarts.get(card, (at, order)))
        if stands:
            self.custody[card].append((state, (at, order)))
        self.every.append((card, state, at, evidence, stands))
        # Each acceptance is its own row, so a card reopened and accepted again moves twice.
        key = (card, state, verdict, pr if state == 'landed' else at if state == 'ticked' else None,
               linked)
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


@dataclass(frozen=True)
class TaskLogs:
    """The one fold of the task event refs a read uses: per plan, its events
    before ``end`` and their states. ``gaps`` names what could not be read."""

    events: dict
    states: dict
    gaps: tuple[str, ...] = ()


def read_task_logs(workspace, plans, end) -> TaskLogs:
    """Read the published event ref of each of ``plans``, once."""
    gaps: list[str] = []
    heads = _event_heads(workspace, gaps)
    events, states = {}, {}
    for plan in sorted(heads.keys() & plans):
        try:
            found = [e for e in TaskEventStore(workspace.root, plan).read(heads[plan])
                     if instant(e.ts) < end]
        except (TaskEventError, ValueError) as exc:
            gaps.append(f'{REF_PREFIX}{plan}: unread: {exc}')
            continue
        events[plan], states[plan] = found, project_task_states(found)
    return TaskLogs(events, states, tuple(gaps))


def _task_events(logs: TaskLogs, plans, points):
    """``(card states, projects read, card -> standing hold since)`` from the event
    logs."""
    states, read_projects, held = {}, set(), {}
    for plan in sorted(logs.events.keys() & plans):
        read_projects.add('project:' + plan)
        states.update((f'task:{plan}/{task}', state) for task, state in logs.states[plan].items())
        for order, (event, before, after) in enumerate(fold_task_events(logs.events[plan], {})):
            card, at = f'task:{plan}/{event.task_id}', instant(event.ts)
            if event.kind == 'claim':
                points.claims.append((card, at))
                points.add(card, 'started', at, 'task event', reopens=True, order=order)
            elif event.kind == 'release':
                points.release(card, at, order)
            elif event.kind == 'hold':
                held[card] = at
            elif event.kind == 'unhold':
                held.pop(card, None)
            elif event.kind == 'tick' and after.done and not before.done:
                points.accepting[card].append((at, True))
                points.add(card, 'ticked', at, 'task event', order=order)
            elif event.kind == 'untick' and before.done:
                points.accepting[card].append((at, False))
            if verdict := (event.meta or {}).get('verdict'):
                points.add(card, 'reviewed', at, 'task event', order=order,
                           verdict='ACCEPT' if verdict == 'ACCEPT' else 'HOLD')
    return states, read_projects, held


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


def _blobs(root: Path, names) -> dict[str, str]:
    """``name -> content`` for each ``revision:path`` that exists, read in one Git process."""
    if not names:
        return {}
    data = subprocess.run(['git', 'cat-file', '--batch'], cwd=root, capture_output=True, check=False,
                          input=''.join(name + '\n' for name in names).encode()).stdout
    found, at = {}, 0
    for name in names:
        if (line := data.find(b'\n', at)) < 0:
            break
        header, at = data[at:line], line + 1
        if header.endswith((b' missing', b' ambiguous')):
            continue
        size = int(header.rsplit(b' ', 1)[1])
        found[name] = data[at:at + size].decode('utf-8', 'replace')
        at += size + 1
    return found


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

    chunks = [chunk.strip().splitlines() for chunk in filter(None, log.stdout.split('\0'))]
    blobs = _blobs(root, dict.fromkeys(f'{revision}:./{path}' for header, *changed in chunks
                                       for path in changed if path in projects
                                       for revision in (header.partition('\t')[0] + '^',
                                                        header.partition('\t')[0])))

    def rows_at(revision, path):
        if (text := blobs.get(f'{revision}:./{path}')) is None:
            return {}
        return {row.task_id: row.progress.strip() for row in read_task_rows(text, path=path)
                if row.well_formed and row.task_id}

    for header, *changed in chunks:
        commit, stamp, subject = header.split('\t', 2)
        at = instant(stamp)
        if not since <= at < end:
            continue
        match = _PR_SUBJECT.search(subject)
        number = match and (match[1] or match[2])
        pr = number and repository and f'{repository}#{number}'
        evidence = f'#{number}' if number else commit[:8]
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
                # A box mirroring a card its task events already accepted is not another acceptance.
                if (is_complete(cell) and not is_complete(prior)
                        and not points.accepted_at(card, at)):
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
        where = f'#{_number(post.board)}'
        lines = post.body.replace('`', '').splitlines()
        announced = []
        if post.type in _START_TYPES:
            fields = _TASK_FIELD.findall(post.body.replace('`', ''))
            announced = [(field, True) for field in fields] or [(post.summary, False)]
        announced += [(line, False) for line in lines if _START_LINE.match(line)]
        for text, explicit in announced:
            for card in _cards_in(text, projects, index, known, explicit=explicit):
                # A card named in passing may be the one just finished; a task field is not.
                points.add(card, 'started', post.at, f'{post.type} on {where}', reopens=explicit)
        for line in lines:
            if _RESTATEMENT.match(line) or _CONDITIONAL.search(line):
                continue
            if not (verdict := _STATED_VERDICT.search(line)):
                continue
            named = line[max(0, verdict.start() - _VERDICT_REACH):verdict.end()]
            if card := _subject_card(named, projects, index, known):
                points.add(card, 'reviewed', post.at, f'board {where}',
                           verdict=verdict[1] or verdict[2])


_PR_BADGE = re.compile(r'\[ \]\s+\[PR\b')
#: One ``handoff:`` line of a lane ``STATUS``: a receipt of another board that the lane already read,
#: carried in the shape of :class:`HandoffReceipt` (``handoff: <task> <stage> <phase> <UTC> [key=value ...]
#: [draft] [edited]``). The line states the original provider's time and comment; the STATUS only reports it.
_STATUS_HANDOFF = re.compile(
    r'^handoff: (task:[\w.-]+/[\w.-]+) (dispatch|decision) (open|close|end|pause|resume) '
    r'(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?Z)((?: (?:[a-z]+=\S+|draft|edited))*)$')
_STATUS_HANDOFF_KEYS = {'ref': 'ref', 'by': 'actor', 'run': 'run', 'chain': 'chain', 'head': 'head',
                        'after': 'after', 'deadline': 'deadline', 'pause': 'pause'}
_READY_PROOF_LINE = re.compile(r'(?m)^READY-PROOF ([\w.-]+)(?=[ \t]|$)')
_BLOCK_FIELD = re.compile(r'^([a-z][a-z0-9_-]*):[ \t]*(\S.*?)\s*$')


def _first_block(body: str) -> dict[str, str]:
    """The ``field: value`` lines of a post's body form (the block after its envelope), as
    the board states them."""
    head, _, rest = body.partition('\n\n')
    fields: dict[str, str] = {}
    for line in (rest if re.search(r'(?m)^type:', head) else body).replace('`', '').splitlines():
        if not line.strip():
            break
        if match := _BLOCK_FIELD.match(line):
            fields.setdefault(match[1], match[2])
    return fields


def _pause_kind(*words) -> str:
    """The pause kind a hold names, exactly; anything else is unclassified, never guessed."""
    for word in words:
        if isinstance(word, str) and word.strip().lower() in PAUSE_KINDS:
            return word.strip().lower()
    return ''


def _status_handoffs(post, projects, workspace):
    """The receipts a lane ``STATUS`` reports in its ``handoff:`` lines, for a lane's own projects only.

    Each is a *reported projection* of an original receipt on a board the read does not hold: ``at``,
    ``ref`` and ``actor`` are the original's, the STATUS being only its carrier (its own time, link and
    role stand in for a field the line leaves out). A line that is malformed, repeats a field, names a
    project outside the lane's scope or fails :class:`HandoffReceipt`'s own checks is skipped, never
    guessed at. An edited STATUS is kept, unverified.
    """
    found = []
    for line in post.body.replace('`', '').splitlines():
        match = _STATUS_HANDOFF.fullmatch(line.strip())
        if not match or 'project:' + match[1][5:].partition('/')[0] not in projects:
            continue
        fields: dict = {}
        flags = set()
        for token in match[5].split():
            key, _, value = token.partition('=')
            if not value:
                flags.add(token)
            elif key in _STATUS_HANDOFF_KEYS and _STATUS_HANDOFF_KEYS[key] not in fields:
                fields[_STATUS_HANDOFF_KEYS[key]] = value
            else:
                fields = None
                break
        if fields is None:
            continue
        try:
            found.append(HandoffReceipt(
                task=match[1], stage=match[2], phase=match[3], at=match[4],
                ref=fields.pop('ref', post.url), actor=fields.pop('actor', post.role),
                run=fields.pop('run', post.run), qualifies='draft' not in flags,
                verified='edited' not in flags and not post.edited, workspace=workspace, **fields))
        except ValueError:
            continue
    return found


def _handoff_receipts(graph, declared, posts, index, known, logs, plans, workspace):
    """The typed handoff receipts already in hand: task events and strictly typed board posts.

    Nothing is fetched and no prose is read for a time: a receipt is a task event
    (``claim``, ``hold``/``unhold``, an ``evidence`` or ``tick`` carrying ``meta.verdict``,
    or a ``[ ] [PR]`` submission), or a ``GO``, ``RESERVE`` or ``READY-PROOF`` post whose
    own typed ``task:`` field or ``READY-PROOF <card>`` line names its card. An edited post
    is kept but unverified. A conditional release, a pause a board states or a deadline
    nobody typed is not read from the board's own prose: a source that holds them supplies it
    as a receipt, and a lane ``STATUS`` does, in typed ``handoff:`` lines
    (:func:`_status_handoffs`), which are reported projections of boards the read does not hold.
    """
    found = []
    for plan in sorted(logs.events.keys() & plans):
        for event in logs.events[plan]:
            card = f'task:{plan}/{event.task_id}'
            meta = event.meta or {}
            common = dict(task=card, at=instant(event.ts).isoformat(), ref=event.event_id,
                          actor=event.actor, run=str(meta.get('run') or ''), workspace=workspace)
            if event.kind == 'claim':
                found.append(HandoffReceipt(stage='dispatch', phase='close', **common))
            elif event.kind in ('hold', 'unhold'):
                found.append(HandoffReceipt(
                    stage='dispatch', phase='pause' if event.kind == 'hold' else 'resume',
                    pause=_pause_kind(meta.get('pause'), event.reason), **common))
            elif event.kind in ('evidence', 'tick') and meta.get('verdict') in ('ACCEPT', 'HOLD', 'REJECT'):
                found.append(HandoffReceipt(stage='decision', phase='close',
                                            head=str(event.commit or meta.get('head') or ''), **common))
            elif event.kind == 'evidence' and _PR_BADGE.match(str(meta.get('status') or '')):
                found.append(HandoffReceipt(
                    stage='decision', phase='open', head=str(event.commit or meta.get('head') or ''),
                    qualifies=not meta.get('draft') or bool(meta.get('handoff')), **common))
    for post in posts:
        if post.type == 'STATUS':
            home = declared.scope_of(graph, post.role)
            scopes = (home,) if home else declared.boards.get(post.board, ())
            found.extend(_status_handoffs(post, set().union(
                *(graph.descendants(s) for s in scopes if s in graph.scopes), set()), workspace))
            continue
        if post.type in ('GO', 'RESERVE'):
            stage, phase = ('dispatch', 'open' if post.type == 'GO' else 'close')
        elif post.type in ('READY-PROOF', 'STATUS / READY-PROOF'):
            stage, phase = 'decision', 'open'
        else:
            continue
        home = declared.scope_of(graph, post.role)
        scopes = (home,) if home else declared.boards.get(post.board, ())
        projects = set().union(*(graph.descendants(s) for s in scopes if s in graph.scopes), set())
        fields = _first_block(post.body)
        if stage == 'dispatch':
            named = [fields['task']] if 'task' in fields else []
        else:
            named = _READY_PROOF_LINE.findall(post.body.replace('`', ''))
        cards = {card for text in named for card in _cards_in(text, projects, index, known, explicit=True)}
        if len(cards) != 1:
            continue
        found.append(HandoffReceipt(
            task=next(iter(cards)), stage=stage, phase=phase, at=post.at.isoformat(), ref=post.url,
            actor=post.role, run=post.run, head=fields.get('head', '') if stage == 'decision' else '',
            qualifies=not (stage == 'decision' and fields.get('draft') and not fields.get('handoff')),
            verified=not post.edited, workspace=workspace))
    # An hourly STATUS carries a receipt on until it is no longer new: the same receipt, however many
    # posts repeat it, is one.
    unique = {(r.task, r.stage, r.phase, r.at, r.ref, r.head, r.pause): r for r in found}
    return tuple(sorted(unique.values(), key=lambda r: (r.at, r.ref)))


def _did_ref_points(said, known, points):
    """Card starts that a check-in's strict ``did-ref: <project>/<card> <stage>
    <GitHub URL>`` reports. A bare or unknown card names none; only ``started``
    reopens a landed card, the later stages reporting on work already begun."""
    for post, evidence in said:
        if not evidence.check_in:
            continue
        for value in evidence.did_refs:
            parts = value.replace('`', '').split()
            if len(parts) != 3 or parts[1] not in _START_STAGES \
                    or not _RECEIPT_URL.fullmatch(parts[2].strip('<>')):
                continue
            match = _QUALIFIED_CARD.fullmatch(parts[0])
            if match and (card := f'task:{match[1]}/{match[2]}') in known:
                points.add(card, 'started', post.at,
                           f'did-ref {parts[1]} on #{_number(post.board)}',
                           reopens=parts[1] == 'started')


def _gate_reports(graph, declared, said, inactive, end) -> list[tuple[str, str, str, str]]:
    """``(lane, key, named since, receipt)`` of each active lane's latest ``gate:``
    keys. A role's newer check-in replaces its keys, so one naming none clears them;
    a role serving no one lane, or silent for :data:`LEDGER_AGE`, reports none."""
    streaks: dict = {}
    latest: dict = {}
    for post, evidence in said:
        if not evidence.check_in or not post.role:
            continue
        prior = streaks.get(post.role, {})
        streaks[post.role] = {key: (prior[key][0] if key in prior else post.at, post.url)
                              for key in evidence.gates}
        latest[post.role] = post.at
    reports = []
    for role, keys in streaks.items():
        if not keys or end - latest[role] > LEDGER_AGE:
            continue
        lanes = graph.lane_projects.keys() & set(declared.scopes_of(graph, role)) - inactive
        if len(lanes) == 1:
            lane, = lanes
            reports.extend((lane, key, since.isoformat(), receipt)
                           for key, (since, receipt) in keys.items())
    return reports


def _undeclared_receipts(said, declared_repositories, since) -> list[str]:
    """One gap per repository that receipts name and the workspace does not declare."""
    found = defaultdict(set)
    for post, evidence in said:
        if post.at < since:
            continue
        for value in evidence.did_refs:
            for match in _RECEIPT.finditer(value):
                repo = match[1] or match[3]
                if repo.casefold() not in declared_repositories:
                    found[repo].add(match[2] or match[4] or match[5])
    return [f'undeclared repository {repo}: {len(refs)} receipts not counted'
            for repo, refs in sorted(found.items())]


def _change_points(changes, known, opened, points):
    """Starts, landings and review reports the repositories show; ``opened`` are
    the pull requests still open."""
    for change in changes:
        card = change.scope
        if card not in known:
            continue
        number = change.id.rpartition('#')[2] if '#' in change.id else ''
        pr = change.id if number else None
        evidence = f'#{number}' if number else change.branch
        stands = change.role == 'deliverable'
        if change.step in ('in-progress', 'in-review'):
            if not stands:
                continue
            if change.step == 'in-review' and change.id in opened:
                evidence = f'open PR #{number}'
            points.add(card, 'started', change.at, evidence, pr=pr, stands=stands, linked=True)
        elif not change.promoted:
            if change.role == 'deliverable':
                points.add(card, 'landed', change.at, evidence, pr=pr)
            verdict = _VERDICT.search(change.title)
            if verdict and ('review' in change.title.lower() or change.branch.startswith('review/')):
                points.add(card, 'reviewed', change.at, evidence, pr=pr, verdict=verdict[1],
                           stands=stands)


def _card_rows(graph, rows, event_states, points, changes, reviewing, floor):
    """``(card rows, card -> running since)``: where every card stands now, from
    evidence since ``floor``, its task events and its live open pull requests;
    ``reviewing`` maps a card to ``(draft, change id)`` of each.

    A start or push before a card's last release is history, not custody; an
    explicit start after a landing or review is work outstanding again. A card has
    run since its first start after its last release and, where one follows its
    last landing or review, since the first of those."""
    pushed = defaultdict(list)
    for change in changes:
        if change.step == 'in-progress' and change.role == 'deliverable' and change.at >= floor:
            pushed[change.scope].append((change.at, -1))
    cards, running = [], {}
    for project, tasks in graph.project_tasks.items():
        for card in tasks:
            row, events, marks = rows.get(card), event_states.get(card), points.custody.get(card, ())
            done = None if row is None else is_complete(row.progress.strip())
            if events and events.done is not None:
                done = events.done
            latest = {}
            for mark, when in marks:
                latest[mark] = max(when, latest.get(mark, when))
            held = {mark: when for mark, when in latest.items() if when[0] >= floor}
            landed, reviewed = held.get('landed'), held.get('reviewed')
            dropped = latest.get('released')
            stopped = max(filter(None, (landed, reviewed, dropped)), default=None)
            restarted = points.restarts.get(card)
            open_now = reviewing.get(card, ())
            # An open pull request is not landed, whatever the table says.
            if any(not draft for draft, _ in open_now):
                state = 'in_review'
            elif done:
                state = 'reviewed' if reviewed and not landed else 'landed'
            elif (open_now or events and events.claimer
                    or any(stopped is None or at > stopped for at in pushed.get(card, ()))
                    or (landed or reviewed) and restarted and restarted > stopped):
                state = 'in_progress'
            elif landed:
                state = 'landed'
            elif reviewed:
                state = 'reviewed'
            else:
                started = held.get('started')
                state = ('in_progress' if started and (dropped is None or started > dropped)
                         else 'todo')
            if starts := [when for mark, when in marks
                          if mark == 'started' and (dropped is None or when > dropped)]:
                over = max(filter(None, (latest.get('landed'), latest.get('reviewed'))), default=None)
                again = [when for when in starts if over and when > over]
                running[card] = min(again or starts)[0]
            title = short(row.outcome, 72) if row else ''
            cards.append(CardRow(id=card, project=project, state=state, ticked=done, title=title))
    return cards, running


def _stale_waits(graph, waiting, merged, read, end, repository, prefix) -> list[StaleWait]:
    """Authored waits on a pull request that has already merged."""
    named = {}
    for scope, text, source in waiting:
        for match in _PR_REF.finditer(text):
            repo, number = match[1] or match[3] or repository, match[2] or match[4]
            waits = (_WAITS_BEFORE.search(text[:match.start()].rstrip('[`( '))
                     or _WAITS_AFTER.match(text[match.end():].lstrip('])` ')))
            if repo and waits:
                named.setdefault((scope, f'{repo}#{number}'), source)

    def merged_at(key):
        repo, _, number = key.partition('#')
        try:
            stamp = read(f'/repos/{repo}/pulls/{number}').get('merged_at')
            return stamp and instant(stamp)
        except _READ_ERRORS:
            return None  # an issue number, or a repository this token cannot read

    unknown = list(dict.fromkeys(key for _, key in named if key not in merged))[:STALE_WAIT_READS]
    with ThreadPoolExecutor(max_workers=8) as pool:
        asked = {**merged, **dict(zip(unknown, pool.map(merged_at, unknown)))}
    return [StaleWait(scope, key, at.isoformat(), (prefix / source).as_posix())
            for (scope, key), source in named.items() if (at := asked.get(key)) and at < end]


#: Role names a post can address that no record has to declare.
_GENERIC_ROLES = ('owner', 'chairman', 'lead', 'orchestrator', 'dispatcher', 'manager',
                  'project-manager', 'worker')


class UnknownViewer(ValueError):
    """``--for`` named no role this workspace could address."""


def _project_names(projects) -> str:
    """``a, b``: the folder names of ``project:`` scopes, as a gap lists them."""
    return ', '.join(sorted(project.partition(':')[2] for project in projects))


#: The two gaps that name projects, which a zoomed document rewrites from its own scope.
STARTS_UNREAD_GAP = re.compile(r'task-event refs not on remote for \d+ projects: ')
TICKS_UNREAD_GAP = re.compile(r'card ticks unread for \d+ projects: ')


def starts_unread_gap(projects) -> str:
    """The gap naming ``projects`` whose card custody is unread, and no other."""
    return (f'task-event refs not on remote for {len(projects)} projects: '
            f'card custody is unread for {_project_names(projects)}')


def ticks_unread_gap(projects) -> str:
    """The gap naming ``projects`` whose card ticks are unread, and no other."""
    return f'card ticks unread for {len(projects)} projects: {_project_names(projects)}'


def resolve_viewer(workspace, graph, records, codec, viewer: str) -> str:
    """The role ``viewer`` reads as: a lane id means its orchestrator, a code
    owner's handle means ``owner``; anything no post could address is refused."""
    name = str(viewer or '').strip()
    if name in _GENERIC_ROLES:
        return name
    owners = _owner_logins(_repository_root(workspace.root)) | _declared_owners(workspace)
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
    lanes = ', '.join(sorted(lane.partition(':')[2] for lane in graph.lane_projects))
    if not lanes:
        ws_name = getattr(workspace, 'name', '') or graph.workspace
        root = getattr(workspace, 'root', None)
        lanes = (f'none declared; workspace={ws_name} root={root} '
                 f'releases={len(graph.release_lanes)} lanes=0 projects={len(graph.project_tasks)}')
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


def _record_fields(post: _Post, codec) -> dict[str, str]:
    """The field block under ``post``'s message header."""
    header = codec.header(post.body)
    return codec.fields(header['body'].lstrip('\n')) if header else {}


def _origin(post: _Post, codec) -> str:
    return _record_fields(post, codec).get('origin', '').strip('`<>')


def _carried_posts(posts, older, boards, reads, end, trusted, owners, codec, gaps) -> list[_Post]:
    """Older posts that newer ones name, and the ``origin:`` chain behind each: a
    loop outlives the window its first post left. ``older`` saves a read."""
    held = {post.url: post for post in posts}
    cached = {post.url: post for post in older}
    found = []

    def fetch(url, loop):
        match = _COMMENT_URL.fullmatch(url)
        if not match or url in held:
            return held.get(url)
        repository, number, comment = match.groups()
        board, post = f'{repository}#{number}', cached.get(url)
        if not post and board in boards and (
                payload := reads.get(f'/repos/{repository}/issues/comments/{comment}')):
            try:
                post, _ = _post(payload, board, end, trusted, owners, codec)
            except _READ_ERRORS:
                pass
        if post and post.at < end:
            held[url] = post
            found.append(post)
            return post
        if loop:
            gaps.append(f'interventions unread: {url} could not be read from a declared board')
        return None

    wanted = {}  # url -> whether losing it loses a loop

    def carry(link, post):
        """Want the record ``link`` names; a link that is no address is only reported."""
        if link.casefold() in ('', '-', 'none'):
            return
        if not is_comment_url(link):
            gaps.append(f'intervention link {post.url}: {short(link, SUMMARY_LIMIT)!r} '
                        'is not a board comment permalink')
            return
        wanted[link] = True

    for post in posts:
        for url in _CARRIED.findall(post.body):
            carry(url.strip('`<>'), post)
        if post.type == INTERVENTION_TYPE:
            fields = _record_fields(post, codec)
            carry(fields.get('origin', '').strip('`<>'), post)
            if request := fields.get('request', '').strip('`<>'):
                wanted.setdefault(request, False)
    for url, loop in wanted.items():
        post, seen = fetch(url, loop), {url}
        while loop and post and post.type == INTERVENTION_TYPE and not post.edited \
                and len(seen) <= ORIGIN_HOPS:
            link = _origin(post, codec)
            if not link or link in seen:
                break
            seen.add(link)
            post = fetch(link, True)
    return found


def _lineage(post: _Post, origin: str, by_url, codec) -> tuple[str, bool]:
    """The first attempt's post reached from ``post`` through ``origin:`` links,
    and whether a link on the way could not be verified."""
    root, seen = post.url, {post.url}
    while origin:
        if origin in seen or len(seen) > ORIGIN_HOPS:
            return root, True
        root = origin
        held = by_url.get(origin)
        if held is None or held.type != INTERVENTION_TYPE:
            return root, True
        if held.edited:
            break  # the post it names is what an edit could have changed
        seen.add(origin)
        origin = _origin(held, codec)
    return root, False


def _superseded_attempts(read_urls, by_url, codec) -> set[str]:
    """Every post url a read ``INTERVENTION`` reaches through its ``origin:`` links.

    A replacement names the attempt it stands in for, so a malformed record a
    read replacement still points at is a superseded lower bound, not a gap a
    reader needs to see.
    """
    named: set[str] = set()
    for url in read_urls:
        post = by_url.get(url)
        seen, origin = {url}, _origin(post, codec)
        while origin and origin not in seen and len(seen) <= ORIGIN_HOPS:
            seen.add(origin)
            named.add(origin)
            held = by_url.get(origin)
            if held is None or held.type != INTERVENTION_TYPE or held.edited:
                break
            origin = _origin(held, codec)
    return named


def _names_subject(ruling: _Post, record) -> bool:
    """Whether ``ruling`` names what ``record`` is about: its ``ref:`` or
    ``request:``, or a pull request or card its ``expect:`` names."""
    named = set(named_pulls(ruling.body, ruling.board.partition('#')[0]))
    if record['request'] and record['request'] in (ruling.url, ruling.message_id):
        return True
    if ref := record['ref']:
        if named.intersection(named_pulls(ref)) or re.search(re.escape(ref) + r'(?!\d)', ruling.body):
            return True
    return any(re.search(rf'(?<![\w-]){re.escape(target.partition("/")[2])}(?![\w-])', ruling.body)
               if kind == 'card' else target in named for kind, target in record['proofs'])


def _void_intervention_body(post: _Post, codec) -> str:
    """Identify a standalone retirement so it cannot act as an ordinary decision."""
    if post.type == 'DECISION' and (header := codec.header(post.body)):
        body = header['body']
        if body.lstrip().startswith('void-intervention:'):
            return body
    return ''


_VOID_INTERVENTION = re.compile(r'void-intervention: (\S+)\r?\n'
                                r'on: (\S[^\r\n]*)\r?\nreason: (\S[^\r\n]*)')


def _intervention_retirements(posts, codec):
    """Read expressly scoped retirements with authenticated human authors."""
    retired = defaultdict(list)
    for post in posts:
        body = _void_intervention_body(post, codec)
        if not body or post.edited or post.bot or not post.author_id:
            continue
        try:
            message = parse_message(post.body)
        except BoardFormatError:
            continue
        if (message.to_role != 'all' or message.reply_to is not None
                or message.from_role != post.role):
            continue
        match = _VOID_INTERVENTION.fullmatch(body.rstrip('\r\n'))
        if not match or not is_comment_url(match[1]):
            continue
        scopes = tuple(re.split(r'[,\s]+', match[2].rstrip()))
        if len(set(scopes)) == len(scopes):
            retired[match[1]].append((post, frozenset(scopes)))
    return retired


def _intervention_retired(post, scopes, retirements, declared_owners) -> bool:
    """Only the verified author or a workspace-declared owner can retire this record."""
    if post.edited or not post.author_id:
        return False
    return any(marker.board == post.board and marker.run == post.run and marker.at > post.at
               and named_scopes == frozenset(scopes)
               and (not post.bot and (marker.author_id, marker.role) == (post.author_id, post.role)
                    or marker.role == 'owner' and marker.author in declared_owners)
               for marker, named_scopes in retirements.get(post.url, ()))


def _interventions(graph, posts, older, boards, read, since, end, trusted, owners, codec, merged,
                   pulls, points, known, starts_unread, gaps, workspace, *,
                   declared_owners) -> list[InterventionRow]:
    """One row per stall loop. ``points`` holds only what repositories and task
    events show, so no board post proves itself. ``pulls`` are open at ``end``."""
    reads = _Reads(read)
    posts = [*posts, *_carried_posts(posts, older, boards, reads, end, trusted, owners, codec, gaps)]
    by_url = {post.url: post for post in (*older, *posts)}
    retirements = _intervention_retirements(by_url.values(), codec)
    # A retirement is record-specific. Its text cannot be a ruling about other work.
    posts = [post for post in posts if not _void_intervention_body(post, codec)]
    loops: dict = defaultdict(dict)
    unverified = set()
    malformed: list = []
    read_urls: list = []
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
            malformed.append((post, str(exc)))
            continue
        read_urls.append(post.url)
        if post.edited:
            # Its claimed origin and message id could be another loop's: only its own post is its own.
            root, identity = post.url, post.url
        else:
            root, broken = _lineage(post, record['origin'], by_url, codec)
            identity = envelope.get('message_id') or post.comment_id
            if broken:
                unverified.add((envelope['run'], root))
        key = (envelope['run'], root)
        if identity not in loops[key] or post.at >= loops[key][identity][0].at:
            loops[key][identity] = (post, record)
    # A read replacement supersedes the attempt it names, so that attempt's
    # malformed record is not reported once the replacement is in.
    superseded = _superseded_attempts(read_urls, by_url, codec)
    for post, reason in malformed:
        if post.url not in superseded:
            gaps.append(f'intervention {post.url}: malformed: {reason}')

    def proof(kind, target, posted):
        if kind in ('pr', 'closed'):
            at = merged.get(target)
            # What the repository read already settles costs no further read.
            if target in pulls or kind == 'closed' and at is not None:
                return ProofRow(kind, target, False)
            if at is None:
                repository, _, number = target.partition('#')
                payload = reads.get(f'/repos/{repository}/pulls/{number}')
                if payload is None:
                    return ProofRow(kind, target, None)
                if kind == 'pr':
                    stamp = payload.get('merged_at')
                else:  # a closure still in force: neither merged nor reopened
                    stamp = (payload.get('state') == 'closed' and not payload.get('merged_at')
                             and payload.get('closed_at'))
                at = instant(stamp) if stamp else None
            met = bool(at) and posted < at <= end
            return ProofRow(kind, target, met, at.isoformat() if at else None, target if at else '')
        card = f'task:{target}'
        hit = min(((at, evidence) for held, state, at, evidence, _ in points.every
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
                       for held, state, at, _, _ in points.every)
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

    def ruled(record, post, run) -> str:
        """The receipt of a ``RULING`` this record's author addressed to its
        ``owner:`` about the same subject, posted around the record itself."""
        owner = record['owner'] and ('owner' if login(record['owner']) in owners else record['owner'])
        if not owner or not post.role or login(owner) == login(post.role):
            return ''
        began, until = post.at - LAUNCH_GRACE, min(end, record['deadline'])
        return next((ruling.url for ruling in posts
                     if ruling.type == 'RULING' and ruling.run == run and ruling.role == post.role
                     and not ruling.edited and began <= ruling.at <= until
                     and login(owner) in map(login, _addressees(ruling.to, owners))
                     and _names_subject(ruling, record)), '')

    rows = []
    for (run, origin), attempts in loops.items():
        post, record = max(attempts.values(), key=lambda item: (item[0].at, item[0].comment_id or 0))
        if _intervention_retired(post, record['on'], retirements, declared_owners):
            continue
        first = by_url.get(origin)
        # A first attempt that was not counted above still happened.
        uncounted = all(p.url != origin for p, _ in attempts.values()) and (
            (run, origin) in unverified or bool(first and first.edited))
        # A replacement re-states the loop's proofs from where it began: with
        # lineage known, judge them from the origin attempt's own post, not the
        # replacement's later one. Unknown lineage keeps the replacement's time.
        lineage_known = first is not None and not first.edited and (run, origin) not in unverified
        posted = first.at if lineage_known else post.at
        proofs = tuple(proof(kind, target, posted) for kind, target in record['proofs'])
        request = ''
        if record['receipt'] and launched(record['receipt'], post.at):
            label = 'acted'
        elif request := requested(record['request'], post, run) or ruled(record, post, run):
            label = 'asked'
        else:
            label = 'reported'
        launcher = post.role or post.author
        owner = record['owner']
        owner = 'owner' if owner and login(owner) in owners else owner or launcher
        first_record = next((held for seen, held in attempts.values() if seen.url == origin), None)
        original = first_record['deadline'] if lineage_known and first_record else record['deadline']
        due = int((original - end).total_seconds())
        fixed = (max(instant(p.at) for p in proofs)
                 if all(p.met for p in proofs) else None)
        rows.append(InterventionRow(
            id=f'{run}|{origin}', run=run, origin=origin, on_scopes=record['on'],
            stall=_short_stall(record['stall'], SUMMARY_LIMIT), do=short(record['do'], SUMMARY_LIMIT),
            launcher=launcher, owner=owner, posted_at=post.at.isoformat(),
            acted_ago_s=max(0, int((end - post.at).total_seconds())),
            deadline=original.isoformat(), due_in_s=due,
            state=intervention_state(proofs, due, None, post.edited), kind_label=label,
            proofs=proofs, attempt=len(attempts) + uncounted, ref=record['ref'], receipt=post.url,
            request_receipt=request, workspace=workspace, edited=post.edited,
            fixed_ago_s=None if fixed is None else max(0, int((end - fixed).total_seconds())),
            lineage_unknown=(run, origin) in unverified,
            claimant=record.get('claimant') or CLAIMANT_UNKNOWN,
            attempt_deadline=record['deadline'].isoformat() if record['deadline'] != original else None))
    rows.sort(key=lambda row: (row.posted_at, row.id))
    return rows


def _tool_fault_concerns(graph, declared, said, owners, floor) -> tuple[Concern, ...]:
    """One deduplicated :class:`Concern` per 24h ``TOOL-FAULT`` key, keeping its
    own identity, summary, repair destination and receipt URLs."""
    grouped: dict[str, list[_Post]] = {}
    for post, evidence in said:
        if not evidence.tool_faults or post.at < floor:
            continue
        identity = evidence.fault_key or f'{post.board}/{post.comment_id}'
        grouped.setdefault(identity, []).append(post)
    concerns = []
    for identity, posts in grouped.items():
        ordered = sorted(posts, key=lambda p: (p.at, p.comment_id or 0))
        latest = ordered[-1]
        roles = _addressees(latest.to, owners)
        destination = roles[0] if roles else 'chairman'
        scope = _post_scope(graph, declared, latest) or graph.workspace
        headline = short(_request_line(latest) or identity, SUMMARY_LIMIT)
        reason = f'{identity} \u00b7 {headline}' if headline != identity else identity
        refs = tuple(dict.fromkeys(p.url for p in ordered if p.url))
        concerns.append(Concern(
            id=f'tool_fault:{identity}',
            scope=scope,
            reason=reason,
            action=f'repair tool fault at source and verify recovery ({destination})',
            owner=destination,
            refs=refs,
            state='open',
        ))
    return tuple(concerns)


def _inactive_lanes(workspace, graph, records) -> frozenset[str]:
    """The lanes retired, closed or yet to start."""
    return frozenset(str(record.ref) for record in records
                     if str(record.ref) in graph.lane_projects and not_worked(workspace, record))


def collect_pulse_events(workspace, *, graph, changes, since: datetime, end: datetime,
                         read, records, board_codec: BoardCodec | None = None,
                         historical: bool = False, fetched: dict | None = None,
                         task_logs: TaskLogs | None = None, closed_pulls=None,
                         merge_words=None) -> PulseEventsBundle:
    """Signals between ``since`` and ``end`` for the scopes of ``graph``.

    ``changes`` are the repository changes already read, so nothing is fetched
    twice; ``read`` is the budgeted GitHub GET and ``records`` the workspace's
    loaded records. Without ``board_codec`` no board is read, and a gap says so.
    Each board's newest page is read however old, so a wait posted before
    ``since`` is still seen. ``historical`` skips what only the present can
    answer: which open pull requests are green and awaiting review. ``fetched``
    is what :func:`prefetch_boards` started reading and ``task_logs`` what
    :func:`read_task_logs` read. ``merge_words(claims, notes, reviews)`` is asked once,
    after the board claims are known, for the canonical merge state of every pull
    request it chose to read (``{id: word}``); an open review whose listing was silent
    is then classified, and its owner asks drawn, from that word, so a conflict read
    for a held wait is the conflict every open-review row reports.
    """
    name = graph.workspace
    entries = workspace.repositories.entries
    repository = next((repo.ref for repo in entries), '')
    top = _repository_root(workspace.root)
    declared_owners = _declared_owners(workspace)
    owners = _owner_logins(top) | declared_owners
    declared = _declarations(workspace, graph, records, repository, board_codec)
    inactive = _inactive_lanes(workspace, graph, records)
    gaps: list[str] = []
    merged = {c.id: c.at for c in changes
              if c.step in ('accepted', 'live') and not c.promoted and '#' in c.id}
    # Whoever merged here holds write access, so their posts are trusted too.
    trusted = declared.trusted | declared_owners | {login(c.merger) for c in changes if c.merger}

    pulls = _open_pulls(graph, changes, end, inactive)

    def evidence(path):
        # A listing suffices for the creation/close/merge times these readers use.
        if closed_pulls and path in closed_pulls:
            return closed_pulls[path]
        return read(path)

    comment_gaps: list[str] = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        # Neither PR query depends on board parsing or the other query.
        commented = pool.submit(_pull_comments, read, pulls, trusted, end, comment_gaps)
        stale = pool.submit(_stale_waits, graph, declared.waiting, merged, evidence, end,
                            repository, workspace.root.relative_to(top))
        posts, older, answered, whole = [], [], set(), set()
        if board_codec is None:
            gaps.append('board posts unread: no board parser was bound')
        elif not declared.boards:
            gaps.append('no board declared: wakes, asks and blockers unread')
        else:
            posts, older, answered, whole = _read_posts(declared.boards, read, since, end, trusted,
                                                        owners, board_codec, gaps, fetched or {})
        comments = commented.result()
        stale_waits = stale.result()
    gaps.extend(comment_gaps)
    # A person's own account posting ``from: owner`` is the owner's, under either name.
    if spoken := {post.author for post in (*older, *posts)
                  if post.role == 'owner' and not post.bot
                  and not _void_intervention_body(post, board_codec)} - owners:
        owners |= spoken

        def voiced(post):
            if login(post.role) not in owners:
                return post
            return post._replace(role='unverified-owner' if post.bot else 'owner')

        older, posts = list(map(voiced, older)), list(map(voiced, posts))
    # What someone says they are doing about a stall is not the stalled scope
    # speaking, starting a card or keeping a ledger.
    signals = [post for post in posts if post.type != INTERVENTION_TYPE
               and not _void_intervention_body(post, board_codec)]
    history = [post for post in older if post.type != INTERVENTION_TYPE
               and not _void_intervention_body(post, board_codec)] + signals
    if board_codec and board_codec.review_reader:
        board_codec.review_reader(history, whole)
    wakes, heard = _wakes(graph, declared, signals)
    listening = {scope for board in answered for scope in declared.boards[board]}
    listening.update(heard)

    said = sorted([*((post.at, post.body, post.board.partition('#')[0]) for post in history), *comments],
                  key=lambda item: item[0])
    superseded = _superseded(((body, repo) for _, body, repo in said), pulls)
    notes, states, awaiting = _review_states(pulls, superseded, owners, end, not historical)
    if historical:
        gaps.append('review state (checks, requested reviewers) is not readable at a past instant')

    # Older posts seed only what a loop fixes once: its due time and who holds it.
    obligations, named, dropped = _loops(history, [repo.ref for repo in entries],
                                         floor=end - LEDGER_AGE)
    asks = _loop_asks(graph, declared, obligations, owners, pulls, merged.keys(), superseded, end, name)
    resolutions = board_codec.resolutions if board_codec else ()
    blockers = _blockers(graph, declared, history, owners, name, floor=since,
                         checkin=board_codec.checkin if board_codec else None)
    posted = _post_asks(graph, declared, history, blockers, resolutions, owners, board_codec, pulls,
                        since, end, name, {receipt for ask in asks
                                           for receipt in (ask.receipt, *ask.sources)}) \
        if board_codec else []
    spoke = {post.role for post in history}
    woken = {scope for scope, _ in _wakes(graph, declared, history)[0]}
    orchestrators = defaultdict(set)
    for role, scopes in declared.roles.items():
        if role.endswith('-orchestrator'):
            for lane in scopes & graph.lane_projects.keys():
                orchestrators[lane].add(role)
    absent = tuple((lane, role) for lane, roles in orchestrators.items()
                   if lane not in woken and not roles & spoke for role in roles)
    # A project that merged product lately is not parked, nor is one whose wait is over or posted.
    moving = {project_of(graph, c.scope) for c in changes
              if c.step in ('accepted', 'live') and not c.promoted and c.role == 'deliverable' and c.scope
              and end - OVERDUE <= c.at < end}
    moving.update(wait.scope for wait in stale_waits)
    moving.update(project_of(graph, ask.scope) for ask in posted)
    waits, written_waits = _record_waits(workspace, graph, records, declared, owners, moving, end)
    # Every written wait parks its project; only one that needs the owner asks anybody.
    owed = [wait for wait in waits if 'owner' in wait.owners]
    loops_and_posts = [*asks, *posted, *owed]

    def drawn_asks():
        found = _with_awaiting(loops_and_posts, awaiting, pulls, end, name)
        found.sort(key=lambda ask: (ask.deadline or '~', ask.since or '~', ask.ref, ask.action))
        return found

    asks = drawn_asks()

    index, known = defaultdict(list), set()
    for tasks in graph.project_tasks.values():
        for card in tasks:
            index[card.partition('/')[2]].append(card)
            known.add(card)
    points = _Points()
    carded = {project for project, tasks in graph.project_tasks.items() if tasks}
    plans = {project.partition(':')[2] for project in carded}
    logs = task_logs or read_task_logs(workspace, plans, end)
    gaps.extend(logs.gaps)
    event_states, event_projects, holds = _task_events(logs, plans, points)
    starts_unread = carded - event_projects
    if starts_unread:
        gaps.append(starts_unread_gap(starts_unread))
    paths, rows, progress = _task_tables(workspace, graph, records)
    # A ``Progress`` column records ticks even where its project also publishes events.
    committed = _git_ticks(workspace, {p: paths[p] for p in sorted(progress)},
                           since, end, points, repository, gaps)
    ticks_unread = carded - committed - (event_projects - progress)
    if ticks_unread:
        gaps.append(ticks_unread_gap(ticks_unread))
    _change_points(changes, known, pulls, points)
    interventions = []
    if answered and board_codec.intervention:
        interventions = _interventions(graph, posts, older, declared.boards, evidence, since, end,
                                       trusted, owners, board_codec, merged, pulls, points, known,
                                       starts_unread, gaps, name, declared_owners=declared_owners)
    _board_points(graph, declared, signals, index, known, points)
    read_evidence = board_codec and board_codec.evidence
    said = [(post, read_evidence(post.body)) for post in history
            if 'check-in:' in post.body or 'did-ref:' in post.body
            or 'TOOL-FAULT' in post.body] if read_evidence else []
    _did_ref_points(said, known, points)
    landings: dict = {}
    for card, state, at, _, stands in points.every:
        if state == 'landed' and stands:
            landings[card] = max(at, landings.get(card, at))
    day = end - LEDGER_AGE
    tool_fault_concerns = _tool_fault_concerns(graph, declared, said, owners, day)
    declared_repositories = {repo.ref.casefold() for repo in entries}
    gaps.extend(_undeclared_receipts(said, declared_repositories, since))

    reviewing = defaultdict(list)
    for key, pull in pulls.items():
        if pull['card'] in known and key not in superseded and notes.get(key) != BACKLOG_NOTE:
            reviewing[pull['card']].append((pull['draft'], key))
    cards, running_since = _card_rows(graph, rows, event_states, points, changes, reviewing,
                                      end - STATE_LOOKBACK)
    repositories = [repo.ref for repo in entries]
    board_claims, explanations = extract_board_claims(
        graph, declared, history, whole, cards, changes, end,
        lambda ref, repo: _canonical_ref(ref, repo, repositories),
        checkin=board_codec.checkin if board_codec else None,
        parents=board_codec.review_parents() if board_codec and board_codec.review_parents else {})
    if merge_words and not historical:
        words = {ref.casefold(): word for ref, word in merge_words(board_claims, notes, states).items()}
        for key, pull in pulls.items():
            if pull['conflicted'] is None and (word := words.get(key.casefold())) in (CONFLICTING, MERGEABLE):
                pull['conflicted'] = word == CONFLICTING
        notes, states, awaiting = _review_states(pulls, superseded, owners, end, True)
        asks = drawn_asks()
    running = {card.id for card in cards if card.state in ('in_progress', 'in_review')}
    by_id = {*merged, *pulls}

    def checkpoint(card, state, at, evidence, pr, verdict, linked=False):
        return CardCheckpoint(card=card.partition('/')[2], project='project:' + card[5:].partition('/')[0],
                              state=state, evidence=evidence, at=at.isoformat(),
                              pr=pr if pr in by_id else None, verdict=verdict, workspace=name,
                              linked=linked)

    checkpoints = [checkpoint(card, state, at, evidence, pr, verdict, linked)
                   for (card, state, verdict, _, linked), (at, evidence, pr) in points.rows.items()
                   if card in known and at < end and (since <= at or card in running)]
    for card in cards:
        if card.state != 'in_review':
            continue
        for draft, key in reviewing[card.id]:
            row = checkpoint(card.id, 'started', pulls[key]['since'], f'open PR #{_number(key)}', key, None,
                             linked=True)
            if not draft and row not in checkpoints:
                checkpoints.append(row)
    checkpoints.sort(key=lambda row: (row.at, row.project, row.card, row.state))

    lane_ledgers = {ref.partition(':')[0]: scope for (_, _, role), refs in named.items()
                    if (scope := declared.scope_of(graph, role)) in graph.lane_projects
                    for ref in refs}
    landed_by = []
    for change in changes:
        if change.step not in ('accepted', 'live') or change.promoted or not since <= change.at < end:
            continue
        owner = change_owner(graph, change.scope, change.release, inactive)
        prefix, slash, _ = change.branch.partition('/')
        lander = (slash and declared.lane_prefixes.get(prefix)) or lane_ledgers.get(change.id)
        if owner and lander and lander != owner:
            landed_by.append((lander, change.id))

    return PulseEventsBundle(
        asks=tuple(asks), blockers=tuple(blockers), stale_waits=tuple(stale_waits),
        cards=tuple(cards), checkpoints=tuple(checkpoints),
        wakes=tuple(wakes) if answered else None,
        last_heard=tuple((scope, at.isoformat()) for scope, at in heard.items()),
        gaps=tuple(gaps), listening=frozenset(listening), notes=tuple(notes.items()),
        awaiting=frozenset(awaiting), landed_by=tuple(dict.fromkeys(landed_by)),
        handoffs=_handoff_receipts(graph, declared, history, index, known, logs, plans, name),
        starts_unread=frozenset(starts_unread), ticks_unread=frozenset(ticks_unread),
        claims=tuple((card, at.isoformat()) for card, at in sorted(points.claims, key=lambda c: (c[1], c[0]))
                     if card in known and since <= at < end),
        interventions=tuple(interventions),
        boards_unread=len(declared.boards) - len(whole) if board_codec and declared.boards
        else None,
        reviews=tuple(states.items()), parked=(*posted, *waits), inactive_lanes=inactive,
        boards=tuple((board, frozenset(scopes), board in whole)
                     for board, scopes in declared.boards.items()),
        owner_logins=frozenset(owners), absent=absent,
        board_claims=board_claims, explanations=explanations,
        dropped=tuple(_dropped_rows(dropped, merged, superseded)),
        transitions=tuple((card, state, at.isoformat()) for card, state, at, _, _ in points.every
                          if state != 'reviewed' and card in known and at < end),
        running_since=tuple((card, at.isoformat()) for card, at in running_since.items()),
        gates=tuple(_gate_reports(graph, declared, said, inactive, end)),
        gates_read=read_evidence is not None,
        written_waits=written_waits - {wait.scope for wait in stale_waits},  # over, so explains nothing
        reheld=frozenset(card for card, at in holds.items()
                         if card in landings and at > landings[card]),
        tool_faults_24h=len(tool_fault_concerns),
        tool_fault_concerns=tool_fault_concerns)


# PRP-5 is an explicitly constructed, in-process read-only candidate. It is
# deliberately not connected to the CLI, delivery, approval or write paths.
class IncrementalBoardReader:
    """Bounded board projection backed by a verified AuthorizedPages broker.

    A read still executes the ordinary continuation and classification walk.
    The projection only replaces comment pages in that walk. Each caller must
    provide the broker's current per-endpoint grants; a CLI credential label is
    never an access decision. Restart simply loses the projection.
    """

    def __init__(self, pages, *, clock=None, overlap=60, reconcile_after=900,
                 max_bytes=4 * 1024 * 1024):
        import math
        import threading
        import time

        if (type(overlap) not in (int, float) or not math.isfinite(overlap)
                or overlap <= 0 or overlap > 900
                or type(reconcile_after) not in (int, float)
                or not math.isfinite(reconcile_after) or not 0 < reconcile_after <= 900
                or type(max_bytes) is not int or not 0 < max_bytes <= 4 * 1024 * 1024):
            raise ValueError("invalid incremental reader bounds")
        self.pages = pages
        self.clock = clock or time.time
        self.overlap = overlap
        self.reconcile_after = reconcile_after
        self.max_bytes = max_bytes
        self._snapshot = None
        self._force_sweep = False
        self._timer = None
        self._lock = threading.RLock()

    def clear(self):
        """Discard the rebuildable projection."""
        with self._lock:
            self._snapshot = None
            self._force_sweep = True
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def consume(self, envelope, *, secret, trusted_senders=None):
        """Apply a verified broker invalidation; replays conservatively rescan.

        The signed account is the broker's verified partition, never a caller
        supplied credential label. A hint is not itself a board observation.
        """
        from .core.board_reader import BoardReadError
        from .shared_reads import verify_event
        with self._lock:
            event = verify_event(envelope, secret=secret, trusted_senders=trusted_senders)
            snapshot = self._snapshot
            if snapshot is None:
                return event  # duplicate or late hint cannot revive a projection
            repository = snapshot["identity"][0]
            if (not event.endpoint.startswith(f"/repos/{repository}/issues/")
                    or event.representation != _board_representation()):
                raise BoardReadError("event is outside the projected board repository")
            grant = self.pages.grant(event.endpoint, event.representation)
            if grant.partition() != snapshot["partition"] or event.account != grant.partition():
                raise BoardReadError("event access partition does not match board")
            self.pages.coordinator.invalidate(event.account, event.endpoint, event.representation)
            self.clear()
            return event

    def _install(self, snapshot, grants):
        import threading
        from .core.board_reader import BoardReadError
        now = self.clock()
        remaining = min([snapshot["swept_at"] + self.reconcile_after - now]
                        + [grant.expires_at - now for grant in grants.values()])
        if remaining <= 0:
            raise BoardReadError("incremental authority expired")
        if self._timer is not None:
            self._timer.cancel()
        self._snapshot = snapshot
        self._force_sweep = False

        def expire():
            with self._lock:
                if self._snapshot is snapshot:
                    self._snapshot = None
                    self._force_sweep = True
                    self._timer = None
        self._timer = threading.Timer(remaining, expire)
        self._timer.daemon = True
        self._timer.start()

    def read(self, *, repository, root_issue, run, recipient_role, **kwargs):
        """Return a BoardRead, or raise if complete authorized coverage is unknown.

        The result is observation evidence only. It cannot authorize effects.
        A failed read does not advance the committed source cutoff.
        """
        from .core.board_reader import BoardReadError, read_board

        identity = (repository, root_issue, run, kwargs.get("logical_board"))
        with self._lock:
            previous = self._snapshot
            now = self.clock()
            if previous and (previous["identity"] != identity
                             or not 0 <= now - previous["swept_at"] < self.reconcile_after
                             or not 0 <= now - previous["cutoff"] < self.reconcile_after):
                previous = None
                self._force_sweep = True
            try:
                if previous:
                    try:
                        walk = _IncrementalBoardWalk(self, repository, previous)
                        walk.check_saved()
                        result = read_board(walk, repository=repository, root_issue=root_issue,
                                            run=run, recipient_role=recipient_role, **kwargs)
                        walk.finish()
                    except _ProjectionHole:
                        previous = None
                        self._force_sweep = True
                if not previous:
                    # Invalidate all cached pages in this verified partition before
                    # the complete walk, including the issue and the tail pages.
                    issue = f"/repos/{repository}/issues/{root_issue}"
                    grant = self.pages.grant(issue, _board_representation())
                    if self._force_sweep:
                        self.pages.coordinator.reconcile(grant.partition())
                    walk = _IncrementalBoardWalk(self, repository, None)
                    result = read_board(walk, repository=repository, root_issue=root_issue,
                                        run=run, recipient_role=recipient_role, **kwargs)
                    walk.finish()
                snapshot = walk.snapshot(identity, previous)
                self._install(snapshot, walk.grants)
                return result
            except Exception:
                # The last committed cutoff is not advanced; do not serve its
                # now-uncertain bodies on a later read without reconciliation.
                self.clear()
                raise


class _ProjectionHole(Exception):
    """A projection cannot establish complete coverage; rebuild it."""


def _board_representation():
    from .shared_reads import REPRESENTATION
    return REPRESENTATION


class _IncrementalBoardWalk:
    """Adapter for the existing board walk; no recipient state is stored."""

    def __init__(self, owner, repository, previous):
        self.owner, self.repository, self.previous = owner, repository, previous
        self.rows = {}
        self.issue_counts = {}
        self.stamps = dict(previous["stamps"]) if previous else {}
        self.grants = {}
        self.partition = previous["partition"] if previous else None
        self.observed = []
        self._stats = {"requests": 0, "cache_hits": 0, "cache_misses": 0}

    @property
    def stats(self):
        return dict(self._stats)

    def _grant(self, endpoint):
        from .core.board_reader import BoardReadError
        grant = self.owner.pages.grant(endpoint, _board_representation())
        partition = grant.partition()
        if self.partition is None:
            self.partition = partition
        if partition != self.partition:
            raise BoardReadError("board page access partition changed")
        self.grants[endpoint] = grant
        return grant

    def _stamp(self, endpoint):
        coordinator = self.owner.pages.coordinator
        return (coordinator.generation(self.partition, endpoint, _board_representation()),
                coordinator.epoch(self.partition))

    def check_saved(self):
        for endpoint, stamp in self.stamps.items():
            self._grant(endpoint)
            if self._stamp(endpoint) != stamp:
                raise _ProjectionHole()

    def get_json(self, endpoint):
        from .core.board_reader import BoardReadError
        grant = self._grant(endpoint)
        stamp = self._stamp(endpoint)
        observation = self.owner.pages.observe(endpoint, representation=_board_representation())
        if self.owner.pages.grant(endpoint, _board_representation()) != grant:
            raise BoardReadError("board access changed during observation")
        if self._stamp(endpoint) != stamp:
            raise BoardReadError("board page invalidated during observation")
        self.stamps[endpoint] = stamp
        self.observed.append(observation.observed_at)
        self._stats["requests"] += 1
        return observation.value

    def get_issue(self, repository, number):
        from .core.board_reader import ConditionalBoardReader
        issue = ConditionalBoardReader.get_issue(self, repository, number)
        self.issue_counts[number] = issue.get("comments")
        return issue

    def get_comments_page(self, repository, number, page):
        from .core.board_reader import ConditionalBoardReader
        if not self.previous:
            rows = ConditionalBoardReader.get_comments_page(self, repository, number, page)
            self.rows.setdefault(number, []).extend(rows)
            return rows
        if number not in self.rows:
            if number not in self.previous["rows"]:
                raise _ProjectionHole()
            self.rows[number] = self._delta(number)
            if len(self.rows[number]) != self.issue_counts.get(number):
                raise _ProjectionHole()
        rows = self.rows[number]
        return rows[(page - 1) * 100:page * 100]

    def _delta(self, number):
        from datetime import datetime, timezone
        from urllib.parse import quote
        from .core.board_reader import BoardReadError, COMMENTS_CAP, _comment_fields, _provider_time
        since = max(0, self.previous["cutoff"] - self.owner.overlap)
        instant = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        base = f"/repos/{self.repository}/issues/{number}/comments"
        merged = {row["id"]: row for row in self.previous["rows"][number]}
        last = 0
        for page in range(1, COMMENTS_CAP // 100 + 2):
            endpoint = (f"{base}?per_page=100&page={page}&since="
                        + quote(instant, safe=""))
            rows = self.get_json(endpoint)
            if not isinstance(rows, list) or len(rows) > 100:
                raise BoardReadError("incremental comment page is malformed")
            for row in rows:
                fields = _comment_fields(row, endpoint)
                if fields[0] <= last or _provider_time(fields[5]) is None:
                    raise _ProjectionHole()
                last = fields[0]
                merged[fields[0]] = row
                if len(merged) > COMMENTS_CAP:
                    raise BoardReadError("incremental comment cap exceeded")
            if len(rows) < 100:
                return [merged[key] for key in sorted(merged)]
        raise BoardReadError("incremental pagination incomplete")

    def finish(self):
        from .core.board_reader import BoardReadError, _comment_fields, _provider_time
        # A missing timestamp disables incremental reuse; it must not become a
        # watermark that skips a later edit.
        for rows in self.rows.values():
            for row in rows:
                fields = _comment_fields(row, "incremental board")
                if _provider_time(fields[5]) is None:
                    raise BoardReadError("incremental observation lacks update time")
        if len(self.stamps) > 128:
            if self.previous:
                raise _ProjectionHole()
            raise BoardReadError("incremental snapshot exceeds page limit")
        for endpoint, grant in self.grants.items():
            if self.owner.pages.grant(endpoint, _board_representation()) != grant:
                raise BoardReadError("board access changed before delivery")
            if self._stamp(endpoint) != self.stamps[endpoint]:
                raise BoardReadError("board page invalidated before delivery")
        if not self.observed:
            raise BoardReadError("board observation has no source cutoff")
        age = self.owner.clock() - min(self.observed)
        if not 0 <= age < self.owner.pages.max_age:
            raise BoardReadError("board observation is stale")

    def snapshot(self, identity, previous):
        from .core.board_reader import BoardReadError
        # Round-trip both isolates the returned rows from caller mutation and
        # enforces one finite, bounded, versioned in-memory snapshot.
        data = {"version": 1, "identity": identity, "partition": self.partition,
                "rows": self.rows, "stamps": self.stamps,
                "cutoff": min(self.observed),
                "swept_at": previous["swept_at"] if previous else min(self.observed)}
        encoded = json.dumps(data, allow_nan=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > self.owner.max_bytes:
            raise BoardReadError("incremental snapshot exceeds size limit")
        # json changes integer keys and tuples; copy rows only.
        data["rows"] = {n: json.loads(json.dumps(rows)) for n, rows in self.rows.items()}
        return data
