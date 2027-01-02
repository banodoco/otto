"""The human render of one pulse report. Pure text: no clock, storage or network.

Two documents arrive here. An ``otto.pulse/2`` document (:class:`otto.pulse_events.PulseV2`,
or its ``to_dict()``) renders as one of three high-density layouts chosen from the
document scope — workspace/release, lane, project/task — every line inside
:data:`WIDTH` columns. Anything else is an ``otto.pulse/1`` report and reads exactly as
it always has, so the old layouts keep working while readers migrate.

The dense layouts obey the vocabulary of the document they read:

* Every view opens with its scope, its state, ``as of <DD Mon HH:MMZ>``, what the read
  cost and the windows it counted, so no reader has to guess which hour a number is for.
* Every rollup is a table whose columns are named once, so a number is never read without
  the word that says what it counts, and a child row reconciles visibly with its parent.
* ``None`` is unread, never zero: it renders ``–`` (or ``n/a`` where a number is not
  known at all) and is never coerced to ``0``. A count read from a partial source renders
  ``≥N``, so a lower bound is never mistaken for a total.
* Asks read three ways — ``NEEDS YOU`` for the ones whose lead is the viewer,
  ``WATCHING`` for the ones naming the viewer as a watcher, and ``OWED BY OTHERS`` for
  the rest — so no reader takes another role's obligation for their own. When a board
  was not read whole, the head says so instead of reading as a clean empty board.
* ``MAYBE CONCERNING`` follows the asks. Each finding keeps its scope, reason and
  proposed next move together. ``--full`` shows its evidence, the explanations
  being relied on and the projects behind each accountability count.
* Instants never print bare: an age is ``19h ago``, and a merge is ``HH:MMZ`` on the
  reader's own day and ``DD Mon HH:MMZ`` on any other, so no clock can be misread as age.
* One pull request carries one plain label, mapped from its ``review_state``.
* Detail is folded, not dropped: ``full=True`` expands quiet scopes, every gap and each
  active row down to its cards, all from the one document already read. Nothing is
  folded under ``full``, and a row that stalls, holds work or landed something is never
  swept into the quiet fold.
* What is being done about a stall prints directly under its row, block, pull request or
  card. A compact workspace or lane layout stays within :data:`HEIGHT` lines: late and
  unknown actions are kept longest and what it folds is counted.
* ``BOTTLENECKS`` says what the movement hides: the one thing work queues behind, in the
  words the read supports — ``tick it`` for a head that landed unticked, a shared
  prerequisite rather than staffing when nothing starts on the head alone, and
  ``provisional`` while the evidence behind it is not whole. A workspace and a release
  name their loudest few and count the rest; a project also names the quiet ones, so an
  intentional ``Serial:`` phase is visible rather than silent.
* A base's CI is never silent and never a false green: ``N red``, ``all green (N)``,
  ``unread (N)`` or a ``mixed`` count. A pull request says ``checks red``, adding
  ``(also red on base)`` only when its complete failure set was proved to fail there, and
  names its commit time ``head committed`` unless a matched push event proves otherwise.
  Its review age reads ``opened`` rather than ``waiting`` — and ``untouched`` only once a
  matched push proves the head moved — because no read here can prove when a reviewer was
  first asked.
* ``OBLIGATIONS`` names every unresolved wait one scope holds on another scope's pull
  request, once each however many reports repeated it: the scope that holds it and the
  topic, the pull request it awaits and why that one cannot land as it stands
  (``conflicts``, ``checks red``, ``draft``, ``superseded``, ``closed``), the due time it
  was *first* given (``LATE`` once it passed), how many scopes it holds up and which, and
  the role that answers for it. A ``MOVING`` row still names what it waits on, and a loud
  obligation is never folded ahead of a routine wait: what will not fit is counted
  ``+N more (--full)``, and ``--full`` adds every dependency, the evidence and the reason
  the wait was raised.
* A ``jammed by`` line says why the pull request holding a row cannot land as it stands
  (``· conflicts``, ``· draft``) whenever the same read proved it, and an open review
  line carries the one label its ``review_state`` maps to.
* A host is two answers, never one: ``Host`` reads what was observed about its
  reachability, then what was read about its own tooling — ``tooling ready``,
  ``TOOL FAULT: worker tooling not ready`` or ``tooling unverified``. A reachable and
  running host whose tooling failed is never printed as a healthy one, and a read that
  carried no readiness record says nothing about tooling at all.
"""
from __future__ import annotations

import re
import textwrap
from collections import Counter, OrderedDict
from collections.abc import Mapping
from datetime import datetime, timezone

from .config import CATALOGUE_SKEW
from .pulse_events import (ACTION_UNKNOWN, BACKLOG_NOTE, DEFAULT_VIEWER, INTERVENTION_STATES,
                           NO_ACTION, OVERDUE, PORTFOLIO_SCHEMA, PULSE_SCHEMA_V2, STALLED_STATES,
                           STATES, WORKED_SHOWN, PulseV2, acting_known, age_text, bottleneck_order,
                           intervention_order, intervention_phrase, intervention_urgency, login,
                           obligation_order, progress_text)
from .surfaces import STEPS

#: No rendered line may exceed this many columns.
WIDTH = 100
#: The most lines a compact workspace, release or lane layout takes.
HEIGHT = 45
#: How readily a line folds past :data:`HEIGHT`, from never folded to folded first: the
#: header, the asks, what is stuck unanswered, what carries it, the rows, what was
#: quietly folded, what is being done about a row that is moving, and the detail behind
#: it all. ``_STALL`` sits above ``_URGENT`` so that no run of routine waits can push an
#: unresolved stall off the page.
_KEEP, _ASK, _STALL, _URGENT, _ROW, _QUIET, _ACTION, _DETAIL = range(8)
#: ``None`` reads as this, never as ``0``.
DASH = '\u2013'
#: Where a card's tick state was never read.
UNKNOWN = 'n/a'
#: How many asks, concerns, merges, pull requests and roles a compact layout shows before folding.
ASK_LIMIT = 3
CONCERN_LIMIT = 3
LANDED_LIMIT = 4
OPEN_LIMIT = 4
ROLE_LIMIT = 3
#: Distinct gap kinds the dense ``GAPS`` line names before it folds any gap away. A read
#: with no more kinds than this names one gap of each, so ``+N more`` can only count
#: further gaps of a kind already on the line and never hides a whole kind.
GAP_KINDS = 3
#: The label column of a view's summary block.
FIELD = 18
#: The rollup table's column widths, so a header and the rows under it always line up.
STATE_W, SCOPE_W, MERGED_W, WIP_W, OPEN_W, WAKES_W, HEARD_W = 9, 40, 3, 4, 4, 9, 5
#: The ``MERGED`` group label a row's window numbers start under.
MERGED_LABEL_W = 6
#: The label column of a pull request line.
LABEL_W = 24
#: The label column of a ``BOTTLENECKS`` line, so the excluded scopes and reasons line up.
KIND_W = 8
#: The label column of an enriched pull request line: its review age, named.
WHEN_W = 15
#: How many of a workspace's or release's loud bottlenecks a compact layout names.
BOTTLENECK_LIMIT = 3
#: How many loud obligations a compact layout names before it counts the rest. A local
#: list is short; a portfolio's is not, and a reader of one still has to see which
#: scope another scope is holding up.
OBLIGATION_LIMIT = 6
#: The buckets of a row's :class:`otto.pulse_events.CardFlow`, in the order a reader
#: acts on them: what is startable first, what merely waits last. ``idle`` is left out
#: of the line because a card in an unworked project is not work anyone can take.
FLOW_ORDER = (('ready', 'ready'), ('running', 'in progress'), ('review', 'review'),
              ('waiting', 'waiting'), ('to_tick', 'to tick'), ('parked', 'parked'),
              ('check', 'check'))
#: One plain word per ``quiet_reason``, so a bottleneck held back says why. ``serial``
#: keeps its plan-header name, because that is the field the reader has to look at.
QUIET_WORDS = {'idle': 'not being worked', 'in_hand': 'in hand a day or less',
               'just_unblocked': 'just unblocked', 'serial': 'Serial: planned order',
               'explained': 'already explained by a louder wait',
               'closed': 'handoff ended'}
#: One plain word per ``checks`` state, so a red head is named as its own problem rather
#: than left to the review state it happens to sit under.
CHECK_WORDS = {'FAILURE': 'checks red', 'PENDING': 'checks pending', 'SUCCESS': 'checks green'}
#: What a failing check is compared against, as the reader is told it: only a
#: ``base`` basis is evidenced, and only then is the remark added.
CHECK_BASIS_WORDS = {'base': ' (also red on base)'}
#: A row in one of these states is a stall, whoever is acting on it.
LOUD_STATES = ('NEEDS YOU', 'BLOCKED', *STALLED_STATES)
#: The scope word each depth's table lists, so a header names what its rows are.
DEPTHS = {'workspace': 'RELEASE', 'release': 'LANE', 'unplaced': 'RELEASE',
          'lane': 'PROJECT', 'project': 'PROJECT', 'task': 'PROJECT'}
#: The group holding rows no release claims.
NO_LANE = 'no lane'
#: One plain label per ``review_state``; ``ready`` and ``draft`` read as themselves.
REVIEW_LABELS = {'ready': 'ready', 'draft': 'draft', 'inactive': 'inactive 7d+',
                 'conflicts': 'conflicts', 'superseded': 'superseded',
                 'changes_requested': 'changes requested',
                 'waiting_on_owner': 'waiting on owner', 'waiting_on_review': 'waiting on review'}
#: The reader's own note tokens, said in the words the summary counts them in: a row never
#: prints ``stale_backlog`` raw while the line above it reads ``stale backlog 2``.
NOTE_WORDS = {BACKLOG_NOTE: 'stale backlog'}
#: What a pull request that cannot land as it stands is called on a jam line, one plain
#: word per ``review_state``: the states that mean it is nobody's to merge yet.
JAM_STATES = {'conflicts': 'conflicts', 'draft': 'draft', 'superseded': 'superseded',
              'changes_requested': 'changes requested'}
#: What one ``Dependency.state`` reads as when the pull request it names is not open.
DEPENDENCY_STATES = {'draft': 'draft', 'superseded': 'superseded', 'closed': 'closed',
                     'merged': 'merged', 'unread': 'unread'}
#: The word for a dependency whose ``merge_state`` says it cannot land as it stands.
CONFLICT_WORD = 'conflicts'
#: What a host's own tooling reads as, beside what is known about its reachability.
HOST_TOOLING_WORDS = {'ready': 'tooling ready', 'failed': 'TOOL FAULT: worker tooling not ready',
                      'unknown': 'tooling unverified'}
#: A watcher past `waited`, matched in the label column a pull request prints.
_LOGIN = re.compile(r'@([\w.-]+)')
#: Where an ask says when it is owed by, most specific first. An ask that carried only a
#: deadline reads ``due 40m`` or ``LATE 2h`` rather than a dash that hides the promise.
_DEADLINE_KEYS = ('due', 'expect_at', 'deadline')
#: Where a row says its own boards were read whole, so that no post to them is a fact
#: rather than a blank: a document written before the model carried it reads ``–``.
_HEARD_READ = 'heard_read'


def render_pulse(report, *, full: bool = False, viewer: str | None = None):
    """Render ``report`` as text.

    ``full`` asks for every row a compact layout folds away. ``viewer`` names the role
    whose asks read ``NEEDS YOU``; ``None`` uses the document's own reader. An
    ``otto.pulse/2`` document gets the dense layouts; an ``otto.pulse/1`` report reads
    exactly as it always has, and folds nothing on request.
    """
    if _is_v2(report):
        return _render_v2(_document(report), full=full, viewer=viewer)
    return _render_v1(report)


def _is_v2(report) -> bool:
    """Whether ``report`` is an ``otto.pulse/2`` document rather than a v1 report."""
    if isinstance(report, PulseV2):
        return True
    return isinstance(report, Mapping) and report.get('schema') == PULSE_SCHEMA_V2


def _document(report) -> dict:
    """``report`` as a plain mapping, whether it was handed over typed or as JSON."""
    return dict(report) if isinstance(report, Mapping) else report.to_dict()


def _render_v2(doc, *, full, viewer):
    viewer = viewer or doc.get('viewer') or DEFAULT_VIEWER
    kind = _kind(doc)
    if kind in ('workspace', 'release', 'unplaced'):
        return _workspace_view(doc, full=full, viewer=viewer)
    if kind == 'lane':
        return _lane_view(doc, full=full, viewer=viewer)
    return _project_view(doc, full=full, viewer=viewer)


def _kind(doc) -> str:
    kind = (doc.get('summary') or {}).get('kind')
    if kind:
        return kind
    scope = str(doc.get('scope') or '')
    return scope.partition(':')[0] or 'workspace'


# --- shared vocabulary ---------------------------------------------------------------

def _windows(doc):
    return tuple(doc.get('windows') or ())


def _instant(value):
    if not value:
        return None
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def _epoch(value) -> float:
    at = _instant(value)
    return at.timestamp() if at is not None else float('-inf')


def _stamp(value, *, date=True):
    """``28 Dec 12:10Z`` (or ``12:10Z``): a plain instant, never a microsecond one."""
    at = _instant(value)
    if at is None:
        return DASH
    return at.strftime('%d %b %H:%MZ' if date else '%H:%MZ')


def _day_stamp(value, as_of):
    """``12:07Z`` on the reader's own day, ``27 Dec 23:14Z`` on any earlier one."""
    at, today = _instant(value), _instant(as_of)
    if at is None:
        return DASH
    return at.strftime('%H:%MZ' if today is not None and at.date() == today.date()
                       else '%d %b %H:%MZ')


def _value(value, partial=False):
    """A count: ``–`` when unread, ``≥N`` when a lower bound, ``N`` otherwise."""
    if value is None:
        return DASH
    return f'\u2265{value}' if partial else str(value)


def _bound(value, known):
    """``N`` when the read was whole, ``≥N`` when it is a floor, ``–`` when unread.

    A zero nobody could have observed reads as ``–``, so no unread source can put an
    empty board where the truth is simply unknown.
    """
    if value is None or not (value or known):
        return DASH
    return f'\u2265{value}' if not known else str(value)


def _card_value(counts, key, floor=False):
    """A card count: ``≥N`` where ``floor``, its window or the count's own mark makes it
    a lower bound, ``–`` where nothing could observe it."""
    return _value(counts.get(key),
                  floor or bool(counts.get('partial') or counts.get(f'{key}_floor')))


def _card_series(row, key, floor=False):
    """One card figure per window, in the document's order."""
    return tuple(_card_value(counts, key, floor) for counts in row.get('windows') or ())


def _progress_field(doc, row) -> str:
    """``2/4 (50.0%) · completed 1h/3h 0/1``: cards accepted of all, and per window.

    ``''`` for a row that carries no ``progress``, so an older document prints nothing new.
    """
    progress = row.get('progress')
    if not progress:
        return ''
    windows = '/'.join(_windows(doc))
    return (f'{progress_text(progress)} \u00b7 completed {windows} '
            f'{_compact(_card_series(row, "cards_ticked"))}')


def _series(row, key):
    """One number per window, in the document's order, marked when partial."""
    return tuple(_value(counts.get(key), bool(counts.get('partial')))
                 for counts in row.get('windows') or ())


def _cells(values, width=5):
    return ' '.join(str(value).rjust(width) for value in values)


def _compact(values):
    return '/'.join(str(value) for value in values) if values else DASH


def _field(label, body=''):
    return f'{label:<{FIELD}}{body}'.rstrip()


def plural(count, word):
    return f'{count} {word}' + ('' if count == 1 else 's')


def _clip(text, width=WIDTH):
    text = str(text)
    return text if len(text) <= width else text[:width - 1] + '\u2026'


def _finish(lines):
    return '\n'.join(_clip(line).rstrip() for line in lines)


def _short_ref(ref):
    """``banodoco/otto#1060`` reads as ``#1060``."""
    if not ref:
        return DASH
    return '#' + ref.rpartition('#')[2] if '#' in str(ref) else str(ref)


def _qualified_ref(ref):
    """``banodoco/astrid-agent#993`` reads as ``astrid-agent#993``.

    The repository is what tells five checkouts of one organisation apart; the owner
    they all share is noise, and a jam already narrowed to a bare ``#N`` is left alone.
    """
    text = str(ref or '')
    if not text:
        return DASH
    return text.rpartition('/')[2] if '#' in text else text


def _card_name(card_id):
    """The card a ``task:<project>/<card>`` scope names; ``-`` for any other scope."""
    scope = str(card_id or '')
    return scope.rpartition('/')[2] if scope.startswith('task:') else '-'


def _card_id(point):
    """The ``cards`` id a checkpoint moves."""
    return f"task:{str(point.get('project') or '').removeprefix('project:')}/{point.get('card')}"


def _evidence(doc):
    """Each card's checkpoints, oldest first, with a bare tick dropped once a real
    transition is known — so ``[-1]`` is the row that carries the evidence."""
    points = {}
    for point in doc.get('checkpoints') or ():
        key = _card_id(point)
        if point.get('state') != 'ticked' or key not in points:
            points.setdefault(key, []).append(point)
    return points


def _elapsed(end, at):
    """Whole seconds from ``at`` to ``end``, or ``None`` when either is unread."""
    started, stopped = _instant(at), _instant(end)
    return None if started is None or stopped is None else (stopped - started).total_seconds()


def _age(value, as_of):
    """``19h ago``: the age a reader sorts by, never a bare clock they could misread."""
    seconds = _elapsed(as_of, value)
    return f'{age_text(seconds)} ago' if seconds is not None else DASH


# --- the one rollup table every depth shares ----------------------------------------

class _Table:
    """One rollup table: a named column header and the rows that must line up under it."""

    def __init__(self, depth, windows):
        self.depth = str(depth)
        self.windows = tuple(windows)
        count = len(self.windows)
        #: How wide the per-window numbers are, so the header and the rows agree.
        self.merged = count * MERGED_W + count - 1 if count else 1

    def head(self):
        """The columns, named once: ``STATE  LANE  MERGED 1h 3h 24h  WIP  OPEN  WAKES …``."""
        widest = self.windows[-1] if self.windows else ''
        return _clip(f'{"STATE":<{STATE_W}} {self.depth:<{SCOPE_W}} {"MERGED":<{MERGED_LABEL_W}}'
                     f'{_cells(self.windows, MERGED_W)}  {"WIP":>{WIP_W}}  {"OPEN":>{OPEN_W}}'
                     f'  {f"WAKES {widest}":>{WAKES_W}}  {"HEARD":>{HEARD_W}}')

    def row(self, state, scope, merged, *, wip=DASH, open_prs=DASH, wakes=DASH, heard=DASH,
            indent=''):
        """One row, in the same columns as :meth:`head`."""
        return _clip(f'{state:<{STATE_W}} {_scope_cell(scope, indent)}{"":<{MERGED_LABEL_W}}'
                     f'{merged:<{self.merged}}  {wip:>{WIP_W}}  {open_prs:>{OPEN_W}}'
                     f'  {wakes:>{WAKES_W}}  {heard:>{HEARD_W}}')

    def cells(self, row):
        """``row``'s product merges, one number per window, lower bounds marked."""
        return _cells(_series(row, 'merged_product'), MERGED_W)


def _release_row(doc, table, label, rows, own):
    """One release's own row: the subtotal the document declared, else its rows' sum."""
    if own is not None:
        return _own_row(doc, table, own, label)
    totals = _aggregate(rows, table)
    return table.row(_group_state(rows), label, totals.pop('merged'), **totals)


def _scope_cell(scope, indent=''):
    """One row's name, in exactly the header's scope column whatever the indent."""
    width = SCOPE_W - len(indent)
    return f'{indent}{_clip(scope, width):<{width}}'


def _own_row(doc, table, row, label, indent=''):
    """One scope's own row: what it merged per window beside the work it holds now."""
    known = bool(doc.get('started_known', True))
    return table.row(str(row.get('state') or 'UNKNOWN').upper(), label, table.cells(row),
                     wip=_bound(row.get('in_progress_cards'), known),
                     open_prs=_value(row.get('open_prs')), wakes=_value(row.get('wakes')),
                     heard=_heard_text(doc, row), indent=indent)


def _heard_text(doc, row) -> str:
    """``19h`` heard, ``>24h`` when a whole read heard nothing, ``–`` when it was unread.

    Silence is only read as silence where the row's own boards were read whole: a row
    that never said so reads ``–``, never a claim that nothing was heard.
    """
    seconds = row.get('last_heard_s')
    if seconds is not None:
        return age_text(seconds)
    windows = _windows(doc)
    if not _named(row, _HEARD_READ, False) or not windows:
        return DASH
    return f'>{windows[-1]}'


def _aggregate(rows, table):
    """A group's own rollup: its rows added up, so a child never hides behind a parent.

    A window no row in the group was read in stays ``–``, so a group is never given a
    zero nobody observed.
    """
    merged = [None] * len(table.windows)
    totals = {'wip': None, 'open_prs': None, 'wakes': None}
    heard = None
    for row in rows:
        for index, counts in enumerate(row.get('windows') or ()):
            if index < len(merged):
                merged[index] = _add(merged[index], counts.get('merged_product'))
        totals['wip'] = _add(totals['wip'], row.get('in_progress_cards'))
        totals['open_prs'] = _add(totals['open_prs'], row.get('open_prs'))
        totals['wakes'] = _add(totals['wakes'], row.get('wakes'))
        if row.get('last_heard_s') is not None:
            heard = row['last_heard_s'] if heard is None else min(heard, row['last_heard_s'])
    return dict(merged=_cells([_value(value) for value in merged], MERGED_W),
                wip=_value(totals['wip']), open_prs=_value(totals['open_prs']),
                wakes=_value(totals['wakes']), heard=age_text(heard))


def _add(total, value):
    """Add one row's count; ``None`` is unread, so a group stays ``–`` until one was."""
    return total if value is None else (int(value) if total is None else total + int(value))


def _group_state(rows):
    """A group's own word: the loudest of its rows, so a quiet parent cannot hide one."""
    words = [str(row.get('state') or 'UNKNOWN') for row in rows]
    if not words:
        return 'QUIET'
    return min(words, key=lambda word: STATES.index(word) if word in STATES else len(STATES))


def _loud(row) -> bool:
    """Whether ``row`` may never be swept into the quiet fold: it stalls or holds work."""
    if str(row.get('state') or '') in LOUD_STATES:
        return True
    if row.get('jammed_by') or row.get('action'):
        return True
    if row.get('in_progress_cards'):
        return True
    return any(int(counts.get('merged_product') or 0) for counts in row.get('windows') or ())


def _partition(rows):
    """``rows`` as ``(loud, quiet)``: what must be shown now, and what may fold."""
    loud, quiet = [], []
    for row in rows:
        (loud if row.get('active', True) or _loud(row) else quiet).append(row)
    return loud, quiet


def _row_priority(state) -> int:
    """How readily a row folds: a row that stalls outranks every routine one.

    However many parked waits a workspace has, the lanes that are jammed, silent or
    dark must be read first, so no run of routine rows can push them off the page.
    """
    return _STALL if str(state or '').upper() in LOUD_STATES else _ROW


def _group(entries, group):
    """``entries`` bound to ``group``, so :func:`_fit` folds them as one indivisible entry."""
    return [(priority, line, kind, group) for priority, line, kind in entries]


# --- the seeks and the facts both dense views share ----------------------------------

def _view_header(doc):
    """Scope, state, what queues behind one thing, ``as of``, read cost and windows.

    The bottleneck count prints only while the whole header still fits
    :data:`WIDTH`: a count that pushed ``as of`` off the line would cost more than
    it tells.
    """
    summary = doc.get('summary') or {}
    elapsed = doc.get('elapsed_s')
    head = [str(doc.get('scope') or ''), str(summary.get('state') or 'UNKNOWN').upper()]
    tail = [f'as of {_stamp(doc.get("generated_at"))}',
            f'read in {round(elapsed)}s' if elapsed is not None else f'read in {DASH}']
    if _windows(doc):
        tail.append(' / '.join(_windows(doc)))
    # A drag is two handoffs over budget, said in its own section line, never a verdict here.
    stuck = sum(1 for row in doc.get('bottlenecks') or ()
                if row.get('loud') and row.get('kind') != 'drag')
    if stuck:
        counted = ' · '.join([*head, plural(stuck, 'bottleneck'), *tail])
        if len(counted) <= WIDTH:
            return counted
    return _clip(' · '.join([*head, *tail]))


def _ask_lines(doc, viewer, full):
    """The viewer's asks, then what they watch, then what they owe nobody but another."""
    asks = list(doc.get('asks') or ())
    needs = [ask for ask in asks if leads(ask, viewer)]
    watching = [ask for ask in asks if watches(ask, viewer)]
    others = [ask for ask in asks if not leads(ask, viewer) and not watches(ask, viewer)]
    unread = boards_unread_text(doc)
    if needs:
        lines = [f'NEEDS YOU  {plural(len(needs), "ask")}' + (f' \u00b7 {unread}' if unread else '')]
    else:
        lines = [f'NEEDS YOU  {_owed_nothing(doc, unread)}']
    shown = needs if full else needs[:ASK_LIMIT]
    for ask in shown:
        lines.append('  ' + _ask_text(ask, doc.get('generated_at')))
    if len(needs) > len(shown):
        lines.append(f'  +{len(needs) - len(shown)} more (--full)')
    lines.extend(_watching_lines(doc, watching, unread, full))
    lines.append(_owed_line(others, unread, full))
    return lines


def worst_supplier(doc) -> dict | None:
    """The overdue supplier the document holds up longest, or ``None``.

    A supplier is a pull request others wait on: one a scope is proven jammed by, or one an
    ask names whose deadline has passed. Taken only off the document's own rows, so it costs
    no read: ``holder`` is the ask's lead, else the pull request's owner, else ``UNKNOWN``;
    ``checks`` is the head's CI as the read recorded it, else ``UNKNOWN``. ``late_s`` is how
    late the ask is, or the pull request's age where only a jam names it. The worst is the
    one latest; ``more`` counts the others.
    """
    as_of = doc.get('generated_at')
    pulls = {str(row.get('id') or '').casefold(): row for row in doc.get('open_prs') or ()}
    found: dict[str, dict] = {}

    def pull_of(ref):
        key = str(ref or '').casefold()
        if key in pulls:
            return key, pulls[key]
        # Only a bare ``#17`` falls back to the one open pull request of that number: a ref that
        # names any repository, ``other#17`` included, is that repository's and never this one's.
        number = key[1:] if key.startswith('#') and key[1:].isdigit() else ''
        hits = [(k, v) for k, v in pulls.items() if number and k.rpartition('#')[2] == number]
        return hits[0] if len(hits) == 1 else (key, None)

    def note(ref, scope, late_s, aged, holder, jammed):
        key, pull = pull_of(ref)
        entry = found.setdefault(key, {'ref': str((pull or {}).get('id') or ref), 'scope': '',
                                       'jam_scope': '', 'jammed': False, 'late_s': None, 'aged_s': None,
                                       'holder': '', 'owner': '', 'checks': (pull or {}).get('checks') or ''})
        entry['jammed'] = entry['jammed'] or jammed
        if jammed:
            entry['jam_scope'] = entry['jam_scope'] or scope
        # The ask that makes the pull request latest decides its scope and holder together, whatever
        # order the asks arrive in; equal lateness prefers a named holder, then the lower scope and holder.
        rank = (not holder, scope, holder)
        latest = late_s is not None and (
            entry['late_s'] is None or late_s > entry['late_s']
            or late_s == entry['late_s'] and rank < (not entry['holder'], entry['scope'], entry['holder']))
        if latest:
            entry['scope'], entry['holder'] = scope, holder
        for field, value in (('late_s', late_s), ('aged_s', aged)):
            if value is not None and (entry[field] is None or value > entry[field]):
                entry[field] = value
        # A pull request's own owner stands in only when the winning ask names no holder.
        entry['owner'] = str((pull or {}).get('owner') or '')

    for row in (doc.get('summary') or {}, *(doc.get('children') or ())):
        for jam in _jam_records(doc, row):
            _, pull = pull_of(jam['ref'])
            aged = _elapsed(as_of, (pull or {}).get('at'))
            note(jam['ref'], row.get('scope') or '', None, aged, '', True)
    for ask in doc.get('asks') or ():
        key, pull = pull_of(ask.get('ref'))
        late = _elapsed(as_of, _named(ask, 'deadline'))
        if pull is not None and late is not None and late > 0:
            note(ask.get('ref'), ask.get('scope') or '', late, _elapsed(as_of, pull.get('at')),
                 lead_of(ask), False)
    if not found:
        return None
    # How long past due: an ask's own lateness, else a jam's age beyond the day a review may stay open.
    day = OVERDUE.total_seconds()

    def past(item):
        if item['late_s'] is not None:
            return item['late_s']
        return (item['aged_s'] or 0) - day

    ranked = sorted(found.values(), key=lambda item: (-past(item), item['ref']))
    top = ranked[0]
    return {**top, 'scope': top['scope'] or top['jam_scope'], 'more': len(ranked) - 1}


def _supplier_entries(doc, full):
    """The worst overdue supplier, one line that no compact fold may remove.

    It is :data:`_KEEP`, so the lines the page gives up to stay within :data:`HEIGHT` are
    the routine ones. ``--full`` already lists every row and ask, and prints nothing extra.
    """
    if full or (item := worst_supplier(doc)) is None:
        return []
    late = item['late_s']
    when = f'LATE {age_text(late)}' if late is not None else (
        f'jammed {age_text(item["aged_s"])}' if item['aged_s'] is not None else 'age UNKNOWN')
    checks = CHECK_WORDS.get(item['checks'], 'checks UNKNOWN') if item['checks'] else 'checks UNKNOWN'
    parts = [_qualified_ref(item['ref']), ('JAMMED ' if item['jammed'] else '') + when,
             f'holder {item["holder"] or item["owner"] or "UNKNOWN"}', checks]
    if item['more']:
        parts.append(f'+{item["more"]} other overdue (--full)')
    parts.append(str(item['scope'] or DASH).partition(':')[2] or DASH)
    return [(_KEEP, _clip('OVERDUE  ' + ' \u00b7 '.join(parts)), 'supplier')]


def _owed_nothing(doc, unread) -> str:
    """What ``NEEDS YOU`` says when the viewer leads no ask.

    Owed nothing is not the same as nothing wrong: a view of four jammed lanes that
    nobody has acted on reads ``MOVING · NEEDS YOU nothing`` unless the stalls it
    cannot ask about are counted here.
    """
    stalls = _unrecorded_stalls(doc)
    if not stalls:
        return unread or 'nothing'
    note = (f'no asks \u00b7 {plural(stalls, "stall")} below '
            f'{"has" if stalls == 1 else "have"} no recorded action')
    return f'{unread} \u00b7 {note}' if unread else note


def _loop_ask(ask) -> bool:
    """Whether ``ask`` is a carried ``LOOP:`` obligation rather than a bare post/wait ask.

    Only :func:`otto.pulse_events._loop_asks` assigns a non-empty ``id``; an unaddressed
    ``BLOCKED`` post's own ``_post_asks`` entry carries no ``id`` and never credits itself.
    """
    return bool(_named(ask, 'id'))


def _unrecorded_stalls(doc) -> int:
    """Stalls nothing is recorded as acting on: the rows below, then the open blocks.

    A stall with an action recorded is somebody's, and its own line says whose; one with no
    action at all is what a view would otherwise read as quiet. The summary row is the
    workspace itself rather than a row below it, so it is never one of them.
    """
    rows = doc.get('children') or ()
    acted = {key for item in doc.get('interventions') or () for key in _identity_keys(item)}
    block_acted = acted | {key for ask in doc.get('asks') or () if _loop_ask(ask)
                           for key in _identity_keys(ask)}
    count = sum(1 for row in rows if row and str(_named(row, 'state', '') or '') in LOUD_STATES
                and not _named(row, 'action_ids', ())
                and str(_named(row, 'action', '') or '') in ('', NO_ACTION))
    return count + sum(1 for block in doc.get('blockers') or ()
                       if not _named(block, 'resolved', False)
                       and not (_identity_keys(block) & block_acted))


def _named(document, key, default=None):
    """One field of a document, whether it was handed over as a mapping or a record."""
    return document.get(key, default) if isinstance(document, Mapping) \
        else getattr(document, key, default)


def _identity_keys(record) -> set:
    """What a block or the intervention naming it is known by: its non-empty ``ref`` and
    ``receipt``.

    A board reference and the receipt of the comment that posted it name the same block,
    and either side may offer either, so the two are one identity rather than two
    spellings a reader has to keep in step.
    """
    return {str(_named(record, field, '') or '') for field in ('ref', 'receipt')} - {''}


def lead_of(ask) -> str:
    """The role a posted ask names first, whoever moves it."""
    return str(_named(ask, 'lead') or next(iter(_named(ask, 'owners') or ()), ''))


def leads(ask, viewer) -> bool:
    """Whether ``viewer`` is the role that moves ``ask``.

    Compared as one spelling, and only ever against the ask's own lead: a role named
    a watcher is told about the ask, never handed it. One rule, so that a portfolio
    and the view it renders count the same asks as the same roles'.
    """
    named = login(viewer)
    return bool(named) and login(lead_of(ask)) == named


def watches(ask, viewer) -> bool:
    """Whether ``viewer`` is told about ``ask`` without being the one to move it."""
    named = login(viewer)
    return bool(named) and not leads(ask, viewer) \
        and named in map(login, _named(ask, 'watchers') or ())


def boards_unread_text(document) -> str:
    """Empty when every board was read, so that no ask can be read as no ask."""
    count = _named(document, 'boards_unread', 0)
    if count == 0:
        return ''
    return f'unread ({plural(count, "board")})' if count else 'unread (no board read)'


def _ask_text(ask, as_of=None):
    subject = ask.get('subject') or ''
    action = ask.get('action') or ''
    return _clip(f'{_short_ref(ask.get("ref"))}  {subject} \u00b7 {_ask_when(ask, as_of)}'
                 f'{_ask_claim(ask, as_of)}  \u2192  {action}', WIDTH - 2)


def _ask_claim(ask, as_of) -> str:
    """Who holds a ledger's claim, ``UNKNOWN`` when it names none, and how long past its
    original due time it stands where the ask's age would otherwise hide that."""
    claimant = _named(ask, 'claimant')
    if not claimant:
        return ''
    late = _elapsed(as_of, _named(ask, 'deadline'))
    past = f' \u00b7 LATE {age_text(late)}' if late and late > 0 and _named(ask, 'age_s') is not None else ''
    return f' \u00b7 claimant {claimant}{past}'


def _ask_when(ask, as_of) -> str:
    """An ask's age, or the deadline it carried when its age was never read.

    A deadline is not an age: an ask still inside it reads ``due 40m`` and one already
    past it ``LATE 2h``, so no reader takes a promise for time already served.
    """
    seconds = _named(ask, 'age_s')
    if seconds is not None:
        return age_text(seconds)
    deadline = next((_named(ask, key) for key in _DEADLINE_KEYS if _named(ask, key)), None)
    left = _elapsed(as_of, deadline)
    if left is None:
        return DASH
    return f'due {age_text(-left)}' if left <= 0 else f'LATE {age_text(left)}'


def _watching_lines(doc, watching, unread, full):
    """The asks naming the viewer as a watcher: told, never theirs to move."""
    if not watching:
        return [f'WATCHING  {unread or "nothing"}']
    lines = [f'WATCHING  {plural(len(watching), "ask")}' + (f' \u00b7 {unread}' if unread else '')]
    shown = watching if full else watching[:ASK_LIMIT]
    for ask in shown:
        lines.append('  ' + _ask_text(ask, doc.get('generated_at')))
    if len(watching) > len(shown):
        lines.append(f'  +{len(watching) - len(shown)} more (--full)')
    return lines


def _owed_line(others, unread, full):
    """``OWED BY OTHERS  otto-lead: 4`` — never ``WAITING ON otto-lead``, read backwards."""
    owed = Counter(lead_of(ask) for ask in others)
    owed.pop('', None)
    if not owed:
        return f'OWED BY OTHERS  {unread or "nothing owed by other roles"}'
    ranked = sorted(owed.items(), key=lambda item: (-item[1], item[0]))
    shown = ranked if full else ranked[:ROLE_LIMIT]
    body = ' · '.join(f'{role}: {count}' for role, count in shown)
    if len(ranked) > len(shown):
        body += f' · +{len(ranked) - len(shown)} roles (--full)'
    return _clip(f'OWED BY OTHERS  {body}' + (f' · {unread}' if unread else ''))


def _merge_totals(doc):
    """``(product, records, others, total)``: the summary's counts, never the listed rows."""
    counts = _widest_counts(doc)
    product = int(counts.get('merged_product') or 0)
    records = int(counts.get('merged_records') or 0)
    others = max(0, len(doc.get('changes') or ()) - product - records)
    return product, records, others, product + records + others


def _widest_counts(doc):
    """The counts of the widest window the document declares."""
    windows = (doc.get('summary') or {}).get('windows') or ()
    return windows[-1] if windows else {}


def _landed_lines(doc, full):
    """Recent merges: product work first and newest first, over the summary's totals."""
    changes = _ranked_changes(doc)
    product, records, others, total = _merge_totals(doc)
    label = f'LANDED  {total} = {product} product + {records} records'
    if others:
        label += f' + {others} other'
    lines = [label]
    shown = changes if full else changes[:LANDED_LIMIT]
    for row in shown:
        lines.append('  ' + _merge_text(doc, row))
    if len(changes) > len(shown):
        lines.append(f'  +{len(changes) - len(shown)} more (--full)')
    return lines


def _ranked_changes(doc):
    """The document's merges, deliverable work first and newest first within each."""
    rows = list(doc.get('changes') or ())
    rows.sort(key=lambda row: (0 if row.get('role') == 'deliverable' else 1, -_epoch(row.get('at'))))
    return rows


def _merge_text(doc, row):
    at = _day_stamp(row.get('at'), doc.get('generated_at'))
    number = f'#{row["pr_number"]}' if row.get('pr_number') else _short_ref(row.get('id'))
    return _clip(f'{at:<14} {number:<7} {_card_name(row.get("scope")):<14}'
                 f' {row.get("title") or ""}', WIDTH - 2)


def _wrap_detail(line):
    """Keep long IDs and URLs copyable by spending the indent before splitting a word."""
    longest = max(map(len, line.split()))
    indent = ' ' * min(FIELD, WIDTH - longest)
    return textwrap.wrap(line, WIDTH, subsequent_indent=indent, break_on_hyphens=False)


def _accountability_row(label, subject, evidence):
    """Keep the holder beside the project, with only the facts this read supports."""
    if owner := evidence.get('owner'):
        subject += ' · ' + owner
    lines = [_field(label, subject)]
    if reason := evidence.get('reason'):
        lines.append(_field('    why', reason))
    if action := evidence.get('action'):
        lines.append(_field('    next', action))
    if refs := evidence.get('refs'):
        lines.append(_field('    evidence', ' · '.join(refs)))
    return [part for line in lines for part in _wrap_detail(line)]


def _accountability_lines(doc, full):
    """Name the projects behind each state on a wide read, including unplaced work."""
    projects = doc.get('accountability') or {}
    if not projects:
        return []
    own = doc.get('scope')
    single = own in projects and len(projects) == 1
    title = projects[own].replace('-', ' ') if single else plural(len(projects), 'project')
    lines = [_field('ACCOUNTABILITY', title)]
    if full:
        evidence = doc.get('accountability_evidence') or {}
        if single:
            lines = _accountability_row('ACCOUNTABILITY', title, evidence.get(own, {}))
        else:
            for state, scope in sorted((state, scope) for scope, state in projects.items()):
                lines.extend(_accountability_row('  ' + state.replace('-', ' '), scope,
                                                 evidence.get(scope, {})))
        if omitted := (doc.get('omitted') or {}).get('accountability_evidence'):
            lines.append(f'  Evidence omitted for {plural(omitted, "project")}')
        return lines
    if single:
        return lines
    words = {'handoff-gap': 'with handoff gaps', 'record-drift': 'record drift'}
    for state, count in sorted(Counter(projects.values()).items()):
        label = f'{count} {words.get(state, state)}'
        if len(lines[-1]) + 3 + len(label) <= WIDTH:
            lines[-1] += ' · ' + label
        else:
            lines.append(_field('', label))
    return lines


def _concern_sample(rows):
    """Give each kind a turn before repeating one, in the reducer's priority order."""
    first, rest = {}, []
    for row in rows:
        kind = row['id'].partition(':')[0]
        if kind in first:
            rest.append(row)
        else:
            first[kind] = row
    return [*first.values(), *rest][:CONCERN_LIMIT]


def _concern_lines(row, full):
    """A proposal belongs with its evidence. A verified wait only needs its recheck."""
    state = row['state']
    owner = row.get('owner') or ''
    scope = row['scope']
    if not full and len(scope) > 60:
        # A task's distinguishing card code is at the far end of its scope.
        scope = scope[:39] + '…' + scope[-20:]
    lines = [f"  {scope} · {row['reason']}"]
    if state != 'explained':
        if not full:
            owner = _clip(owner, max(24, WIDTH - 7 - len(row['action'])))
        lines.append(f"    {owner + ' ' if owner else ''}→ {row['action']}")
    if not full:
        return lines
    lines.append(_field('    id', f"{row['id']} · {state}"))
    if state == 'explained' and owner:
        lines.append(_field('    owner', owner))
    for ref in row.get('refs') or ():
        lines.append(_field('    evidence', ref))
    for key in ('explanation', 'receipt', 'source', 'recheck'):
        if value := row.get(key):
            if key == 'recheck':
                value = _stamp(value)
            lines.append(_field('    ' + key, value))
    return [part for line in lines for part in _wrap_detail(line)]


#: Source labels that say where a row came from, not what to check.
_SCOPE_LABELS = ('lane:', 'permit:', 'schedule:')


def _checkable(refs):
    return next((ref for ref in refs or () if not ref.startswith(_SCOPE_LABELS)), '')


def _dispatch_frontier_lines(doc, rows):
    """The eligible frontier and what became of it, joined from the same document.

    Every row is eligible work before any capacity or transport shortlist. A verified start
    is an independently witnessed one, even while a blocker is still active. An acceptance is
    a task whose card has a landed, merged checkpoint; a bound attempt is shown apart, since
    a handoff nobody took is bound too. The oldest actionable row is the open one that has
    waited longest, leaving out intentional holds, with the first evidence worth checking.
    """
    if not rows:
        return []
    started = sum(row['state'] in ('running', 'recovered') or bool(row.get('start_ref')) for row in rows)
    # A checkpoint names ``project:<project>`` and the bare card; a task scope joins them as
    # ``task:<project>/<card>`` (a card that already carries its project stands alone).
    landed = {(point['card'] if '/' in point['card'] else
               f"{point['project'].partition(':')[2]}/{point['card']}").casefold()
              for point in doc.get('checkpoints') or ()
              if point.get('state') == 'landed' and point.get('pr')}
    accepted = sum(row['scope'].removeprefix('task:').casefold() in landed for row in rows)
    bound = sum(bool(row.get('binding')) for row in rows)
    lines = [_field('  frontier', f'{len(rows)} eligible · {accepted} accepted · {started} verified starts'
                                 f' · {bound} bound')]
    actionable = [row for row in rows if row['open'] and row['state'] != 'held']
    if actionable:
        oldest = min(actionable, key=lambda row: (_instant(row['due_at']) or datetime.max.replace(
            tzinfo=timezone.utc), row['scope']))
        proof = _checkable(oldest.get('refs')) or 'none yet'
        lines.extend(_wrap_detail(_field(
            '  oldest', f"{oldest['scope'].removeprefix('task:')} · expected by "
            f"{_stamp(oldest['due_at'])} · proof {proof}")))
    return lines


def _expected_dispatch_lines(doc, full):
    coverage = doc.get('expected_dispatch_coverage')
    rows = doc.get('expected_dispatches') or ()
    omitted = (doc.get('omitted') or {}).get('expected_dispatches', 0)
    if not (coverage or rows or omitted):
        return []
    opened = sum(row['open'] for row in rows)
    recovered = sum(row['state'] == 'recovered' and bool(row.get('missed_at')) for row in rows)
    label = 'observed outstanding' if coverage == 'unknown' else 'outstanding'
    counts = [f'{opened} {label}', f'{recovered} recovered after a miss']
    if coverage == 'unknown':
        counts.append('coverage unknown')
    if omitted:
        counts.append(f'{omitted} omitted from read')
    relevant = [row for row in rows if row['open'] or row.get('missed_at') or row['state'] == 'unknown']
    shown = rows if full else relevant[:CONCERN_LIMIT]
    if len(relevant) > len(shown):
        counts.append(f'{len(relevant) - len(shown)} more with --full')
    lines = [_field('EXPECTED DISPATCH', ' · '.join(counts))]
    lines.extend(_dispatch_frontier_lines(doc, rows))
    for row in shown:
        scope = row['scope'].removeprefix('task:')
        lines.extend(_wrap_detail(f"  {scope} · {row['state']} · {row['reason']}"))
        if row['open']:
            who = row.get('dispatcher')
            action = f"{who} → {row['action']}" if who else row['action']
            lines.extend(_wrap_detail(_field('    next', action)))
        if full:
            lines.append(_field('    expected by', _stamp(row['due_at'])))
            for ref in row.get('refs') or ():
                lines.extend(_wrap_detail(_field('    evidence', ref)))
    return lines


def _attention_entries(doc, viewer, full):
    """Keep obligations first. Advisories never change an ask or a delivery verdict."""
    asks = _ask_lines(doc, viewer, full)
    reviews = doc.get('reviews') or {}
    if reviews.get('managed'):
        # Put reviews immediately after the viewer's asks, before watched/other asks.
        split = next((i for i, line in enumerate(asks)
                      if line.startswith(('WATCHING', 'OWED BY OTHERS'))), len(asks))
        entries = _entries(asks[:split], _ASK, 'ask')
        entries.extend(_review_entries(reviews, full))
        entries.extend(_entries(asks[split:], _ASK, 'ask', head=0))
    else:
        entries = _entries(asks, _ASK, 'ask')
    targets = {str((row.get('spec') or {}).get('target') or '')
               for row in reviews.get('rows') or ()} if reviews.get('managed') else set()
    targets.update(reviews.get('targets') or ())
    rows = [row for row in doc.get('concerns') or () if str(row.get('id') or '') not in targets]
    active = [row for row in rows if row['state'] != 'explained']
    explained = [row for row in rows if row['state'] == 'explained']
    omitted = (doc.get('omitted') or {}).get('concerns')
    if active or omitted:
        shown = active if full else _concern_sample(active)
        counts = [f'{len(active)} to check'] if active else []
        if len(active) > len(shown):
            counts.append(f'{len(shown)} shown')
        if explained and not full:
            counts.append(f'{len(explained)} explained')
        if omitted:
            counts.append(f'{omitted} omitted from read')
        head = ' · '.join(counts) + (' (--full)' if active and not full else '')
        entries.append((_KEEP, _field('MAYBE CONCERNING', head), ''))
        for index, row in enumerate(shown):
            lines = _entries(_concern_lines(row, full), _STALL, 'concern', head=0)
            entries.extend(_group(lines, ('concern', index)))
    if explained and (full or not (active or omitted)):
        note = '' if full else ' (--full)'
        entries.append((_KEEP, _field('EXPLAINED', plural(len(explained), 'concern') + note), ''))
        if full:
            for row in explained:
                entries.extend(_entries(_concern_lines(row, full)))
    entries.extend(_entries(_expected_dispatch_lines(doc, full), _STALL, 'expected dispatch'))
    entries.extend(_entries(_dropped_lines(doc, viewer, full), _URGENT, 'dropped'))
    entries.extend(_entries(_accountability_lines(doc, full), _ROW, 'accountability'))
    return entries


def _review_compact(row):
    """Keep the handle and the next obligation together on one protected line."""
    spec = row.get('spec') or {}
    state = str(row.get('state') or 'unknown')
    actor = str(row.get('actor') or spec.get('assignment') or DASH)
    due = row.get('due') or (row.get('hold') or {}).get('recheck')
    proof = str(row.get('proof') or '')
    action = str(row.get('action') or '')
    handle = f"{row['handle']}  " if row.get('handle') else ''
    target = str(spec.get('target') or spec.get('scope') or '')
    if target.startswith('expected-dispatch:'):
        target = str(spec.get('scope') or '').removeprefix('task:')
        proof = str(row.get('reason') or proof)
    elif target.startswith('resurfaced_loop:'):
        target = 'reopened ' + target.split(':', 1)[1]
    elif target.startswith('hold-review:'):
        target = 'hold ' + target.rpartition(':')[2]
    elif target.startswith('task:'):
        target = target.rsplit('/', 1)[-1]
    elif target.startswith(('ownership:', 'drift:')):
        target = target.rsplit(':', 1)[-1]
    if proof.startswith('https://github.com/'):
        proof = proof.split('/')[3:]
        proof = '/'.join(proof[2:]).replace('issues/', '#').replace('pull/', '#')
    if proof.startswith('projects/'):
        proof = proof.rsplit('/', 1)[-1]
    parts = [f'  {handle}{state}', _clip(target, 26), actor]
    if due and state != 'verified':
        parts.append(_stamp(due, date=False))
    if proof:
        parts.append(proof)
    if action:
        parts.append(action)
    return _clip(' · '.join(parts))


def _review_context(reviews):
    if parent := reviews.get('parent'):
        if parent['state'] == 'resolved':
            count = len(parent['exceptions'])
            yield (f"HUB REVIEW · {parent['role']} · {parent['board']} · read only · "
                   f"{plural(count, 'exception')} · no notice sent")
        elif parent['state'] == 'declared':
            yield f"HUB REVIEW · {parent['role']} unverified · check with --for {parent['member']} --reviews pending"
        else:
            yield f"HUB REVIEW UNAVAILABLE · {parent['reason']}"
    sender = reviews.get('sender') or {}
    if sender.get('state') == 'blocked':
        yield 'PUBLICATION BLOCKED · ' + sender['reason']
        yield 'Keep answers staged. Include “pulse-sender: blocked” on its own line in the usual fallback STATUS.'
    for report in reviews.get('reports') or ():
        if report.get('sender_fault') and report.get('assignment') == reviews.get('assignment'):
            if (report.get('reported') or {}).get('after_fault') == report['sender_fault']:
                yield f"PUBLICATION · later shared report · recovery unverified · {report['sender_fault']}"
            else:
                yield f"PUBLICATION · {report['assignment']} reported blocked delivery · {report['sender_fault']}"


def _review_entries(reviews, full):
    rows = list(reviews.get('rows') or ())
    entries = [(_KEEP, _field('REVIEWS', f"{reviews.get('total', len(rows))} total"), '')]
    for warning in _review_context(reviews):
        entries.extend((_KEEP, line, '') for line in _wrap_detail(warning))
    if not full:
        for fault in reviews.get('exceptions') or ():
            if fault.get('reason') == 'publication-blocked':
                entries.append((_KEEP, _clip(f"  PUBLICATION BLOCKED · {fault['owner']} · check sender"), ''))
            if fault.get('reason') == 'publication-unverified':
                entries.append((_KEEP, _clip(f"  PUBLICATION UNVERIFIED · {fault['owner']} · check receipt"), ''))
    for row in rows:
        entries.append((_KEEP, _review_compact(row), 'review'))
        if not full and row.get('hold_context'):
            entries.extend((_KEEP, part, 'review') for part in _wrap_detail('    ' + row['hold_context']))
        if full:
            entries.extend(_entries(_review_detail(row), _DETAIL, 'review', head=0))
    folded = int(reviews.get('folded') or 0)
    if folded:
        entries.append((_KEEP, f'  +{folded} more · rerun --full', ''))
    if any(row.get('handle') for row in rows):
        entries.append((_KEEP, '  pulse respond HANDLE fixed|explained|follow · use the same --for and --managed slot', ''))
    for gap in reviews.get('gaps') or ():
        entries.append((_KEEP, _clip('  Coverage unknown · ' + gap), ''))
    if full:
        for report in reviews.get('reports') or ():
            who = report['assignment']
            entries.append((_KEEP, _clip(f"  {who} · Pulse {_stamp(report.get('delivered_at'))}"
                                         f" · STATUS {_stamp(report.get('posted_at'))}"), ''))
        for exception in reviews.get('exceptions') or ():
            entries.append((_KEEP, _clip("  " + exception['reason'] + " · " + exception['detail']), ''))
    return entries


def _review_detail(row):
    spec = row.get('spec') or {}
    response = row.get('response') or {}
    fields = [('scope', spec.get('scope')), ('outcome', spec.get('outcome')),
              ('hold', row.get('hold_context')),
              ('reason', row.get('reason')), ('action', row.get('action')),
              ('proof', row.get('proof')), ('actor', row.get('actor')),
              ('due', _stamp(row.get('due')) if row.get('due') else ''),
              ('source deadline', _stamp(spec['deadline']) if spec.get('deadline')
               and spec['deadline'] != row.get('due') else ''),
              ('verified', _stamp(row.get('verified_at')) if row.get('verified_at') else ''),
              ('success test', spec.get('success_test')), ('coverage', row.get('coverage')),
              ('response', response.get('kind')), ('assessment', row.get('response_state')),
              ('did', response.get('did')),
              ('because', response.get('because')), ('cited proof', response.get('proof')),
              ('expect', response.get('expect')), ('receipt', response.get('receipt')),
              ('systemic', row.get('systemic'))]
    lines = []
    for label, value in fields:
        if value:
            lines.extend(_wrap_detail(_field('    ' + label, str(value))))
    return lines


def render_reviews(reviews, *, full: bool = False) -> str:
    """Render review history and independently observed supervisory reports."""
    reviews = reviews or {}
    rows = list(reviews.get('rows') or ())
    mode = str(reviews.get('mode') or 'all')
    lines = [f'REVIEWS  {mode} · {reviews.get("total", len(rows))} total']
    for warning in _review_context(reviews):
        lines.extend(_wrap_detail(warning))
    for row in rows:
        lines.append(_review_compact(row))
        lines.extend(_review_detail(row))
    if not rows:
        lines.append('  No reviews in this view')
    if folded := int(reviews.get('folded') or 0):
        lines.append(f'  +{folded} more · rerun --full')
    for report in reviews.get('reports') or ():
        lines.append(_clip(f"REPORT  {report.get('assignment') or DASH}"))
        for label, key in [('last run', 'last_run'), ('delivered', 'delivered_at'),
                           ('posted', 'posted_at'), ('verified', 'verified_at')]:
            lines.append(_field('  ' + label, _stamp(report.get(key))))
        if pending := report.get('reported'):
            lines.append(_clip(f"  Shared account reported {pending['responses']} response(s) · holder unverified"))
        counts = report.get('counts') or {}
        status = ' · '.join(f'{key}: {value}' for key, value in sorted(counts.items())) or DASH
        lines.append(_field('  STATUS', status))
        for label, key in [('last action', 'last_action'), ('url', 'url')]:
            if report.get(key):
                lines.extend(_wrap_detail(_field('  ' + label, str(report[key]))))
    for group in reviews.get('groups') or ():
        lanes = ', '.join(group['lanes'])
        lines.extend(_wrap_detail(_field('COMPARE', group['mechanism'] + ' · ' + lanes)))
    for gap in reviews.get('gaps') or ():
        lines.extend(_wrap_detail(_field('GAP', str(gap))))
    printed = set()
    for exception in reviews.get('exceptions') or ():
        text = ' · '.join(str(exception.get(key)) for key in ('reason', 'detail', 'owner', 'recipient')
                          if exception.get(key))
        if text not in printed:
            lines.extend(_wrap_detail(_field('EXCEPTION', text)))
            printed.add(text)
    return _finish(lines)


def _dropped_lines(doc, viewer, full):
    """``loop DROPPED`` findings, one row per ledger author, newest first.

    A sender that left open loops out of its newer ledger is the sender's to repair, so a
    reader is shown the rows posted in their own name and ``--full`` holds the whole
    supervisory audit; the header counts the loops dropped and, folded, how many other
    senders dropped theirs. The rows are never a ``GAP`` and never a board left unread:
    this reader missed nothing.
    """
    rows = list(doc.get('dropped') or ())
    if not rows:
        return []
    mine, others = [], []
    for row in rows:
        (mine if _same_role(_named(row, 'sender', ''), viewer) else others).append(row)

    def loops(found):
        return plural(sum(len(_named(row, 'refs') or ()) for row in found), 'loop')

    header = f'DROPPED  {loops(rows)}'
    if others and not full:
        senders = 'another sender' if len(others) == 1 else f'{len(others)} other senders'
        header += f' \u00b7 {loops(others)} by {senders} (--full)'
    return [header, *('  ' + _clip(str(_named(row, 'summary', '') or ''), WIDTH - 2)
                      for row in (rows if full else mine))]


def _same_role(one, other) -> bool:
    """Whether two spellings name the same role, compared as the ask sections compare them."""
    named = login(one)
    return bool(named) and named == login(other)


def _gap_lines(doc, full):
    """What could not be read, in plain words: ``--full`` lists every gap.

    A read with few kinds of gap names one of each, so a whole kind is never hidden
    behind ``+N more``; one with more kinds than :data:`GAP_KINDS` names its first two
    gaps and counts the rest, because the dense line has a width to keep.
    """
    gaps = list(doc.get('gaps') or ())
    if not gaps:
        return []
    if full:
        wrapped = []
        for gap in gaps:
            wrapped.extend(textwrap.wrap(
                f'  - {gap}', WIDTH, subsequent_indent='    ',
                break_long_words=False, break_on_hyphens=False) or [f'  - {gap}'])
        return ['GAPS', *wrapped]
    kinds = list(OrderedDict.fromkeys(_short_gap(gap) for gap in gaps))
    shown = (list(OrderedDict((_short_gap(gap), gap) for gap in gaps).values())
             if len(kinds) <= GAP_KINDS else gaps[:2])
    body = ' · '.join(_short_gap(gap) for gap in shown)
    more = f' · +{len(gaps) - len(shown)} more (--full)' if len(shown) < len(gaps) else ''
    return [_clip(f'GAPS  {len(gaps)} unread · {body}{more}')]


def _short_gap(gap):
    """A gap's leading clause: plain words, never the whole paragraph."""
    return str(gap).split(': ')[0].strip()


# --- the waits one scope holds on another --------------------------------------------

def _obligation_entries(doc, full, limit=OBLIGATION_LIMIT):
    """The ``OBLIGATIONS`` section: every wait one scope holds on another's pull request.

    A document listing none prints nothing, so an absent section can only mean this read
    found no such wait. The loud ones — blocked at once, overdue, or awaiting a pull
    request that cannot land as it stands — come first and are never folded ahead of a
    routine wait; what a compact layout cannot name it counts, and ``--full`` adds the
    quieter ones, every dependency behind them and the reason each wait was raised. A row
    and the detail under it fold as one group, so no ``awaits`` line is ever left
    standing under the wait above it.
    """
    rows = sorted(doc.get('obligations') or (), key=obligation_order)
    if not rows:
        return []
    loud = [row for row in rows if row.get('loud')]
    quiet = [row for row in rows if not row.get('loud')]
    shown = rows if full else loud[:limit]
    entries = [(_KEEP, _field('OBLIGATIONS', obligation_head(loud, quiet)), '')]
    for index, row in enumerate(shown):
        group = ('obligation', index)
        rank = _STALL if row.get('loud') else _ROW
        entries.append((rank, obligation_line(row), 'obligation', group))
        if full:
            entries.extend(_group([(rank, line, 'obligation detail')
                                   for line in _obligation_detail(row)], group))
    folded = []
    if not full and len(loud) > len(shown):
        folded.append(f'{len(loud) - len(shown)} more loud')
    if not full and quiet:
        folded.append(plural(len(quiet), 'quieter wait'))
    if folded:
        counted = ' \u00b7 '.join(folded)
        entries.append((_STALL, f'  +{counted} (--full)', 'obligation'))
    return entries


def obligation_head(loud, quiet, *, floor='') -> str:
    """``6 loud · awaiting app#1222 conflicts``, or ``0 loud`` when none is loud.

    The one pull request the loud waits share is named here, so the count and the thing
    holding the scopes up are read together rather than counted apart. ``floor`` marks the
    count a lower bound where something holding waits was not read at all — a portfolio
    whose workspaces are not all read — so it is never taken for a total.
    """
    parts = [f'{floor}{len(loud)} loud']
    if quiet:
        parts.append(plural(len(quiet), 'quieter wait'))
    if shared := _shared_await(loud):
        parts.append(f'awaiting {shared}')
    return ' \u00b7 '.join(parts)


def _shared_await(rows) -> str:
    """The one wait every row of ``rows`` shares, or ``''`` when they do not all share one."""
    said = {_awaited_text(row) for row in rows}
    holding = {str(row.get('owning_pr') or '') for row in rows}
    return said.pop() if len(said) == 1 and len(holding) == 1 and holding.pop() else ''


def obligation_line(row, indent='  ') -> str:
    """One obligation: who holds it, on what, until when, what it holds, and whose it is.

    The optional middle is what gives way first on a long line — the affected scopes, then
    their count — so a reader keeps the owning scope, the awaited pull request and the due
    time the wait was first given, whatever the scope is called.
    """
    subject = _obligation_subject(row)
    awaited, due = _awaited_text(row), _obligation_due(row)
    role = str(row.get('accountable') or '')
    line = ''
    for held in (_held_text(row), _held_count(row), ''):
        line = indent + ' \u00b7 '.join(part for part in (subject, awaited, due, held, role) if part)
        if len(line) <= WIDTH:
            return line
    return _clip(line)


def _obligation_subject(row) -> str:
    """``acme · lane:a adapter``: the workspace it was read in, the scope and the topic."""
    where = str(row.get('workspace') or '')
    subject = f'{row.get("scope") or ""} {_obligation_topic(row)}'.strip()
    return f'{where} \u00b7 {subject}' if where else subject


def _obligation_topic(row) -> str:
    """The topic an obligation's ``run:board:topic`` id names, however many colons follow."""
    return str(row.get('id') or '').split(':', 2)[-1].strip()


def _obligation_due(row) -> str:
    """``due 29 Dec 18:00Z``, and ``LATE …`` once the first due time has passed."""
    due = str(row.get('due') or '')
    return f'{"LATE" if row.get("overdue") else "due"} {_stamp(due)}' if due else ''


def _held_count(row) -> str:
    """``2 scopes``: how many distinct scopes the wait holds up, its own included."""
    return plural(int(row.get('impact') or 1), 'scope')


def _held_text(row) -> str:
    """``2 scopes (lane:b)``: the count, and the other scopes it affects by name."""
    others = [str(scope) for scope in row.get('affected_scopes') or () if scope]
    return f'{_held_count(row)} ({", ".join(others)})' if others else _held_count(row)


def _awaited(row):
    """The dependency ``row`` actually waits on: its ``owning_pr``, else the first read."""
    deps = list(row.get('dependencies') or ())
    owning = str(row.get('owning_pr') or '')
    return next((dep for dep in deps if str(dep.get('id') or '') == owning),
                deps[0] if deps else None)


def _awaited_text(row) -> str:
    """``app#1222 conflicts``: the pull request the wait is held on, and why it cannot land.

    A wait held on no pull request at all says what it is waiting for instead, so a hold
    nobody has attached a pull request to is never printed as an empty one.
    """
    ref = _qualified_ref(row.get('owning_pr')) if row.get('owning_pr') else ''
    if not ref:
        return _short_gap(str(row.get('reason') or '')) or 'nothing attached to land it'
    dep = _awaited(row)
    return ' '.join([ref, *_dependency_words(dep)]) if dep is not None else ref


def _dependency_words(dep) -> list[str]:
    """Why one awaited pull request cannot land as it stands, in the words its read carried."""
    words = [CONFLICT_WORD] if dep.get('merge_state') == 'conflicting' else []
    if str(dep.get('checks') or '') == 'FAILURE':
        words.append('checks red')
    state = str(dep.get('state') or '')
    if state in DEPENDENCY_STATES:
        words.append(DEPENDENCY_STATES[state])
    return words


def _obligation_detail(row) -> list[str]:
    """What ``--full`` adds: every pull request awaited, the reason, the evidence and proof."""
    lines = []
    for dep in row.get('dependencies') or ():
        words = ', '.join(_dependency_words(dep))
        lines.append(_clip(f'    awaits {_qualified_ref(dep.get("id"))}'
                           f' \u00b7 state {dep.get("state") or DASH}'
                           f' \u00b7 merge_state {dep.get("merge_state") or UNKNOWN}'
                           f' \u00b7 checks {CHECK_WORDS.get(str(dep.get("checks") or ""), "unread")}'
                           f' \u00b7 scope {dep.get("scope") or DASH}'
                           + (f' \u00b7 {words}' if words else '')))
    if row.get('reason'):
        lines.extend(_wrap_detail(_field('    reason', str(row['reason']))))
    if row.get('evidence'):
        lines.append(_clip(f'    evidence {row["evidence"]}'))
    if row.get('receipt') and row.get('receipt') != row.get('evidence'):
        lines.append(_clip(f'    receipt {row["receipt"]}'))
    if row.get('attempt'):
        lines.append(_clip(f'    attempt {_qualified_ref(row["attempt"])}'))
    return lines


# --- what is being done, and the line budget ----------------------------------------

def _entries(lines, priority=_KEEP, kind='', head=1):
    """``lines`` as budget entries; the first ``head`` are never folded."""
    return [(_KEEP if index < head else priority, line, kind) for index, line in enumerate(lines)]


def _fit(entries, full):
    """The lines of ``entries`` within :data:`HEIGHT`, saying what was folded.

    An entry's fourth field names the group it folds with. A row and everything
    printed under it share one group, so folding can never leave a ``jammed by #993``
    standing under the row above it; and a group folds at its most urgent member's
    priority, so an unresolved stall is never swept away to keep a routine wait on
    screen, however many routine rows there are.
    """
    items = [(entry[0], entry[1], entry[2], entry[3] if len(entry) > 3 else None)
             for entry in entries]
    if full or len(items) <= HEIGHT:
        return [line for _, line, _, _ in items]
    groups: dict = OrderedDict()
    for index, entry in enumerate(items):
        groups.setdefault((index,) if entry[3] is None else entry[3], []).append(index)
    # A row folds with everything under it — never on its own — while the lines below it
    # may fold one at a time, so a row is never lost to a fold the details survived.
    candidates = []
    for indices in groups.values():
        candidates.append((min(items[i][0] for i in indices), max(indices), indices))
        # A section's first row belongs to its heading, even when its evidence folds.
        candidates.extend((items[i][0], i, [i]) for i in indices[1:]
                          if items[i][2] != 'bottleneck')
    folded: set = set()
    remaining = len(items)
    for rank, _, indices in sorted(candidates, key=lambda item: (-item[0], -item[1])):
        if remaining <= HEIGHT - 1:
            break
        if rank == _KEEP:
            continue
        members = [index for index in indices if index not in folded]
        folded.update(members)
        remaining -= len(members)
    counts = Counter(items[index][2] for index in sorted(folded))
    lines = [line for index, (_, line, _, _) in enumerate(items) if index not in folded]
    lines.append('FOLDED  ' + ' \u00b7 '.join(plural(count, f'{kind} line'.lstrip())
                                                 for kind, count in counts.items()) + ' (--full)')
    return lines


class _Actions:
    """The document's interventions, each printed once, where it is most use."""

    def __init__(self, doc, full):
        self.full = full
        self.as_of = doc.get('generated_at')
        self.rows = {row['id']: row for row in doc.get('interventions') or ()}
        self.loop_asks = [ask for ask in doc.get('asks') or () if _loop_ask(ask)]
        self.printed = set()
        # Ones naming a listed block or stale wait exactly print there, not under its scope's row.
        blocks = {key for block in doc.get('blockers') or () if not block.get('resolved')
                  for key in _identity_keys(block)}
        waits = {(w.get('ref'), w.get('scope')) for w in doc.get('stale_waits') or ()}
        self.elsewhere = {iid for iid, item in self.rows.items() if _identity_keys(item) & blocks
                          or any((item['ref'], scope) in waits for scope in item['on_scopes'])}
        self.missing = NO_ACTION if acting_known(doc.get('boards_unread', 0),
                                                 doc.get('gaps') or ()) else ACTION_UNKNOWN

    def line(self, iid, indent, scope=None):
        """The entry for ``iid``; one bubbled up to ``scope`` says where it is stuck."""
        item = self.rows.get(iid)
        if item is None or iid in self.printed or not self.full and item['state'] == 'WORKED' \
                and item['fixed_ago_s'] > WORKED_SHOWN.total_seconds():
            return []
        self.printed.add(iid)
        text = intervention_phrase(item)
        bubbled = bool(scope) and scope not in item['on_scopes']
        if bubbled:
            if not (item['fixed_ago_s'] is not None and item['still']):
                text = f"still {item['still'] or 'stalled'} \u00b7 {text}"
            text = f"{', '.join(item['on_scopes'])} {text}"
        # A parent's own movement never outranks what is stuck under it.
        priority = _STALL if bubbled or intervention_urgency(item) <= 2 else _ACTION
        return [(priority, _clip(f'{indent}\u21b3 {text}'), 'action')]

    def under(self, row, indent):
        """What prints under one summary or child row."""
        entries = []
        action = str(row.get('action') or '')
        recorded = action in (NO_ACTION, ACTION_UNKNOWN)
        if recorded:
            # A stall nobody has acted on is a fact about it, never detail behind it.
            entries.append((_STALL, f'{indent}\u21b3 {action}', 'action'))
        scope = row.get('scope')
        for iid in row.get('action_ids') or ():
            if iid not in self.elsewhere or scope not in self.rows.get(iid, {}).get('on_scopes', (scope,)):
                entries.extend(self.line(iid, indent, scope))
        if action and not recorded and not entries and str(row.get('state') or '').upper() == 'GATED':
            # A row parked behind another scope's ask has no intervention to print, so the
            # wait the row was computed from is named here rather than read as no reason.
            # A wait is routine: it prints under its own row, and folds with it.
            entries.append((_ROW, _clip(f'{indent}\u21b3 {action}'), 'action'))
        return entries

    def about(self, matches, indent):
        """What prints under a block, wait, pull request or card: ``(entries, any recorded)``."""
        found = [iid for iid, item in self.rows.items() if matches(item)]
        return [entry for iid in found for entry in self.line(iid, indent)], bool(found)

    def about_stall(self, matches, indent):
        """What is being done about a block or a stale wait: never folded away.

        ``NO RECORDED ACTION`` is a fact about an unaddressed stall, not detail, so it
        ranks with the other things a reader must see before the budget runs out.
        """
        entries, recorded = self.about(matches, indent)
        if recorded:
            return entries
        return [(_STALL, f'{indent}\u21b3 {self.missing}', 'action')]

    def about_block(self, keys, indent):
        """What is being done about an open block: an intervention, else matching ``LOOP:`` asks.

        Check-in guidance forbids posting an ``INTERVENTION`` when no ``pr:``/``closed:``/``card:``
        proof exists and requires carrying a ``LOOP:`` line instead, so a matching loop obligation
        credits the block rather than leaving it reading ``NO RECORDED ACTION``.
        """
        entries, recorded = self.about(lambda item: bool(keys & _identity_keys(item)), indent)
        if recorded:
            return entries
        loops = [ask for ask in self.loop_asks if keys & _identity_keys(ask)]
        if not loops:
            return [(_STALL, f'{indent}\u21b3 {self.missing}', 'action')]
        shown = loops if self.full else loops[:1]
        extra = len(loops) - len(shown)
        lines = []
        for index, ask in enumerate(shown):
            lead = lead_of(ask)
            when = _ask_when(ask, self.as_of)
            action = str(_named(ask, 'action', '') or _named(ask, 'subject', '') or '')
            who = f'loop ({lead})' if lead else 'loop'
            tail = f' (+{extra} more)' if extra and index == len(shown) - 1 else ''
            text = f'{who} \u00b7 {when} \u00b7 {action}{tail}' if action else f'{who} \u00b7 {when}{tail}'
            priority = _STALL if when.startswith('LATE') else _ACTION
            lines.append((priority, _clip(f'{indent}\u21b3 {text}'), 'action'))
        return lines


# --- workspace / release / unplaced -------------------------------------------------

def _workspace_view(doc, *, full, viewer):
    actions = _Actions(doc, full)
    summary = doc.get('summary') or {}
    head = [_view_header(doc), *_summary_block(doc)]
    entries = _entries(head, head=len(head))
    # Built first, so what is done about a bottleneck prints under it, not under a row.
    stuck = _bottleneck_entries(doc, _kind(doc), full, actions)
    entries.extend(actions.under(summary, '  '))
    entries.extend(_supplier_entries(doc, full))
    entries.extend(_attention_entries(doc, viewer, full))
    entries.extend(_obligation_entries(doc, full))
    entries.extend(stuck)
    entries.extend(_rollup_entries(doc, full, actions))
    entries.extend(_blocked_entries(doc, full, actions))
    entries.extend(_stale_entries(doc, actions))
    entries.extend(_entries(_landed_lines(doc, full), _DETAIL, 'merge'))
    gap_lines = _gap_lines(doc, full)
    entries.extend(_entries(gap_lines, head=len(gap_lines) if full else 1))
    return _finish(_fit(entries, full))


def _summary_block(doc, *, merged=True):
    """The view's own totals: every window side by side, and nothing unread as zero.

    ``Cards now`` replaces the row of dashes a read with no start evidence used to
    print, and carries what the document's :class:`otto.pulse_events.CardFlow`
    holds; the starts, landings and ticks stay on the line below it, so replacing
    the old line never drops them.
    """
    summary = doc.get('summary') or {}
    widest = _widest_counts(doc)
    known = bool(doc.get('started_known', True))
    partial = bool(widest.get('partial'))
    flow = summary.get('flow') or {}
    lines = []
    if merged:
        lines.append(_field('Merged product', _cells(_series(summary, 'merged_product'))
                            + f"   records {' / '.join(_series(summary, 'merged_records'))}"
                            + _split_text(summary) + _direct_text(summary)))
    if flow:
        # Where every bucket is a lower bound the line says so once, in the label: seven
        # ``≥`` marks would push the last buckets past :data:`WIDTH` and lose them.
        floor = bool(flow.get('unread_projects'))
        lines.append(_field('Cards now (\u2265 all)' if floor else 'Cards now', _flow_text(flow)))
        landed = f'landed {_value(widest.get("cards_landed"), partial)}'
    else:
        landed = (f'in progress {_bound(summary.get("in_progress_cards"), known)}'
                  f' · landed {_value(widest.get("cards_landed"), partial)}')
    lines.append(_field('Cards started', _cells(_card_series(summary, 'cards_started', not known))
                        + f'   {landed}'
                          f' · ticked {_card_value(widest, "cards_ticked")}'
                        + _claimed_text(summary)))
    if progress := _progress_field(doc, summary):
        lines.append(_field('Progress', progress))
    lines.append(_field('Review verdicts',
                        f"ACCEPT {' / '.join(_series(summary, 'verdicts_accept'))}"
                        f" · HOLD {' / '.join(_series(summary, 'verdicts_hold'))}"))
    lines.append(_field('Wakes', _cells([_value(counts.get('wakes'), bool(counts.get('partial')))
                                         for counts in summary.get('windows') or ()])
                        + f'   last heard {_heard_text(doc, summary)}'))
    lines.append(_field('Open PRs now', _open_summary(doc)))
    base = _base_summary(doc)
    if base:
        lines.append(_field('Base CI', base))
    lines.append(_field('Blockers', _blocked_summary(doc)))
    lines.append(_field('Interventions', interventions_text(doc.get('interventions') or (),
                                                           _interventions_unread(doc))))
    unowned = _unowned_text(doc)
    if unowned:
        lines.append(_field('UNOWNED', unowned))
    faults = _faults_text(doc)
    if faults:
        lines.append(_field('Tool faults', faults))
    healthy = doc.get('host_healthy')
    if healthy is not None or str(doc.get('host_tooling') or '') in HOST_TOOLING_WORDS:
        lines.append(_field('Host', _host_text(doc, healthy)))
    return lines


def _claimed_text(summary) -> str:
    """`` · claimed 1/2/2``: cards with an explicit claim event, per window.

    Custody only, never started work and never acceptance, and never added to the cards
    started beside it. A document that carries no claim count at all says nothing here.
    """
    windows = summary.get('windows') or ()
    if all(counts.get('cards_claimed') is None for counts in windows):
        return ''
    return f' \u00b7 claimed {_compact(_card_series(summary, "cards_claimed"))}'


def _host_text(doc, healthy) -> str:
    """What the read observed about the host: reachability first, its tooling beside it.

    The two are separate answers, so a host that answered one and not the other is
    never printed as if it had answered both: a host nobody read the tooling of keeps
    the reachability sentence exactly as it always read, and a host whose tooling
    *failed* is named as a fault rather than left looking like a working one.
    """
    reach = ('reachability not observed' if healthy is None
             else 'reachable and running' if healthy else 'not observed reachable and running')
    tooling = str(doc.get('host_tooling') or '')
    if tooling not in HOST_TOOLING_WORDS:
        return f'{reach} (a host observation, not recovered work)'
    return _clip(f'{reach} \u00b7 {HOST_TOOLING_WORDS[tooling]} '
                 '(a host observation, not recovered work)')


def _flow_text(flow) -> str:
    """``20 ready · ≥4 in progress · …``: where a row's open cards stand, one bucket each.

    The ``running`` bucket reads ``in progress``: it is a count of cards seen in progress
    (a claim or a started branch), never of live host subagent processes. ``running_floor``
    marks it a lower bound. A whole unread read is said in
    the label rather than bucket by bucket, because the marks it would print are wider
    than the buckets they qualify.
    """
    parts = []
    for key, label in FLOW_ORDER:
        count = int(flow.get(key) or 0)
        # ``running_floor`` marks ``running`` a lower bound even at zero: card starts were
        # not observed, so ``0 in progress`` is only a floor and never a proven empty bucket.
        mark = '\u2265' if key == 'running' and flow.get('running_floor') else ''
        parts.append(f'{mark}{count} {label}')
    return ' \u00b7 '.join(parts)


def _direct_text(summary) -> str:
    """``· 4 direct``: the widest window's product that landed without a pull request,
    or nothing.

    It is part of ``merged_product``, never beside it, so the total is never read
    twice; the narrower windows are inside the widest.
    """
    windows = summary.get('windows') or ()
    direct = int(windows[-1].get('merged_direct') or 0) if windows else 0
    return f'   \u00b7 {direct} direct' if direct else ''


def _checks_bucket(state) -> str:
    """``red``, ``pending``, ``green`` or ``unread`` for one observed check state."""
    return {'FAILURE': 'red', 'PENDING': 'pending', 'SUCCESS': 'green'}.get(
        str(state or ''), 'unread')


def _repo_name(repo) -> str:
    """``banodoco/otto`` reads as ``otto``, so a base line names which repository."""
    return str(repo or '').rpartition('/')[2] or str(repo or '')


def _base_summary(doc) -> str:
    """``Base CI``: one plain count per state, never silence and never a false green.

    A mixed or partly unread read says so rather than claiming ``all green``, and a
    wholly unread one still says ``unread``, so an absent line can only mean the
    document never carried the read.
    """
    rows = list(doc.get('base_checks') or ())
    if not rows:
        return ''
    counts = Counter(_checks_bucket(row.get('state')) for row in rows)
    red, pending, green, unread = (counts['red'], counts['pending'], counts['green'],
                                   counts['unread'])
    if red and not pending and not unread:
        return f'{red} red: {_base_detail(doc, rows)}'
    if not red and not pending and not unread:
        return f'all green ({green})'
    if unread and not red and not pending and not green:
        return f'unread ({unread})'
    return f'mixed: {red} red \u00b7 {pending} pending \u00b7 {unread} unread'


def _base_detail(doc, rows) -> str:
    """Which branches are red and how long, from the earliest failing check each saw."""
    by_branch = OrderedDict()
    for row in rows:
        if _checks_bucket(row.get('state')) == 'red':
            by_branch.setdefault(str(row.get('branch') or ''), []).append(row)
    parts = []
    for branch, group in by_branch.items():
        repos = list(OrderedDict.fromkeys(_repo_name(row.get('repo')) for row in group))
        where = repos[0] if len(repos) == 1 else plural(len(repos), 'repo')
        ages = [seconds for seconds in (_elapsed(doc.get('generated_at'), row.get('observed_red_at'))
                                       for row in group) if seconds is not None]
        # The earliest failing check a read *saw* is when the failure was observed, never
        # how long the branch has stood red: an earlier head may have been green, so it is
        # a floor on observation time and the line says ``seen``.
        seen = f', seen \u2265{age_text(min(ages))}' if ages else ''
        parts.append(f'{branch} on {where}{seen}')
    return ' \u00b7 '.join(parts)


def _unowned_text(doc) -> str:
    """``UNOWNED``: work with nobody carrying it, named with what it is holding.

    A queued project is not quiet just because nobody is working it: open pull requests
    under it still have to be carried by someone.
    """
    rows = list(doc.get('unowned') or ())
    if not rows:
        return ''
    shown = rows[:2]
    names = []
    for row in shown:
        scope = str(row.get('scope') or '')
        name = scope.partition(':')[2] or scope
        open_prs = int(row.get('open_prs') or 0)
        note = str(row.get('status') or 'unknown') + (f', {plural(open_prs, "open PR")}'
                                                      if open_prs else '')
        names.append(f'{name} ({note})')
    more = f' \u00b7 +{len(rows) - len(shown)} more' if len(rows) > len(shown) else ''
    verb = 'has' if len(rows) == 1 else 'have'
    # A queued or paused project is listed for the pull requests it holds, not for
    # being worked, and may well name an owner.
    what = (f'{plural(len(rows), "active project")} {verb} no lane or owner'
            if all(row.get('status') == 'active' for row in rows)
            else f'{plural(len(rows), "project")} unowned or parked')
    return f'{what}: {", ".join(names)}{more}'


def _faults_text(doc) -> str:
    """``TOOL-FAULT`` posts seen in the last day, or nothing when none were read."""
    faults = doc.get('tool_faults_24h')
    return f'{int(faults)} in 24h' if faults else ''


# --- what work queues behind, while the scope still moves ----------------------------

def _bottleneck_entries(doc, kind, full, actions):
    """The ``BOTTLENECKS`` section: what holds work, and the evidence under it.

    A workspace and a release name no more than :data:`BOTTLENECK_LIMIT` of the loud
    ones and count the rest; a lane names its own. A project names every one it
    computed, a quiet one included, because ``Serial:`` is a decision the reader has
    to be able to see. Each warning, the line of evidence under it and what is being
    done about it (``stall: bottleneck <id>``) share one fold group, so no fold can
    leave a ``frees`` line standing under another row.
    """
    every = sorted(doc.get('bottlenecks') or (), key=bottleneck_order)
    # A drag is two handoffs measured, not something work queues behind: it reads as one
    # line of the section, never as a section or a verdict of its own.
    drags = [row for row in every if row.get('kind') == 'drag']
    rows = [row for row in every if row.get('kind') != 'drag']
    if not rows and not drags:
        return []
    everything = kind in ('project', 'task')
    shown = rows if everything else [row for row in rows if row.get('loud')]
    if not shown and not drags:
        return []
    counted = len(rows) if everything else len(shown)
    tagline = '' if everything else ' \u00b7 still moving, but work queues behind one thing'
    kept = shown if full or kind not in ('workspace', 'release', 'unplaced') \
        else shown[:BOTTLENECK_LIMIT]
    header = f'BOTTLENECKS  {counted}{tagline}' if shown else \
        f'BOTTLENECKS \u00b7 DRAG {_drag_counts(drags)}'
    entries = [(_STALL, _clip(header), 'bottleneck', ('bottleneck', 0))]
    for index, row in enumerate(kept):
        group = ('bottleneck', index)
        entries.append((_URGENT, _clip(_bottleneck_line(doc, row, kind)), 'bottleneck', group))
        evidence = _bottleneck_evidence(doc, row) if kind in ('lane', 'project') else ''
        if evidence:
            entries.append((_URGENT, _clip(evidence), 'bottleneck evidence', group))
        under, _ = actions.about(lambda item, ident=row.get('id'):
                                 _bottleneck_of(item['stall']) == ident, ' ' * (2 + KIND_W))
        entries.extend(_group(under, group))
    if len(shown) > len(kept):
        entries.append((_URGENT, f'  +{len(shown) - len(kept)} more (--full)', 'bottleneck'))
    entries.extend(_drag_entries(doc, drags, kind, full, counts=bool(shown)))
    return entries


def _drag_counts(drags) -> str:
    """``1 open / 2 recent``: the handoffs over budget now, and the ones that ended
    over it lately (the last twelve hours, whatever the windows)."""
    ended = sum(1 for row in drags if (row.get('drag') or {}).get('closed_at'))
    return f'{len(drags) - ended} open / {ended} recent'


def _drag_entries(doc, drags, kind, full, *, counts):
    """The ``DRAG`` lines of a layout. A compact workspace, release or lane gets one: the
    counts, the worst open example and how many more are folded. A project, a task or
    ``--full`` lists every handoff, open ones first. The summary folds after its rows, so a
    layout under pressure keeps the one thing to inspect."""
    if not drags:
        return []
    openings = [row for row in drags if not (row.get('drag') or {}).get('closed_at')]
    label = f'  {"DRAG":<{KIND_W}}'
    listing = full or kind in ('project', 'task')
    if listing:
        entries = [(_URGENT, _clip(f'{label}{_drag_counts(drags)}'), 'bottleneck', ('bottleneck', 'drag'))] \
            if counts else []
        for index, row in enumerate(drags):
            group = ('bottleneck', 'drag', index)
            ended = (row.get('drag') or {}).get('closed_at')
            entries.append((_QUIET if ended else _ROW,
                            _clip(_fit_bottleneck(label, _bottleneck_body(doc, row))),
                            'bottleneck', group))
        return entries
    worst = (openings or drags)[0]
    more = len(openings) - 1 if openings else len(drags) - 1
    tail = f' \u00b7 +{more} more {"open " if openings else ""}(--full)' if more > 0 else ''
    head = (f'{_drag_counts(drags)} \u00b7 ' if counts else '') \
        + ('worst open: ' if openings else 'latest: ')
    room = WIDTH - len(label) - len(head) - len(tail)
    line = f'{label}{head}{_clip(_drag_facts(worst, compact=True), room)}{tail}'
    return [(_URGENT if openings else _ROW, line, 'bottleneck', ('bottleneck', 'drag'))]


def _drag_measure(drag) -> str:
    """What was measured: the proven eligible time, else the gross and that it is unattributed.

    Eligible seconds are said only where the pauses were proven, so a measured duration is
    never read as time that could have been reclaimed."""
    gross, eligible = drag.get('gross_s'), drag.get('eligible_s')
    if eligible is None:
        return f'{age_text(gross)} gross, attribution unknown'
    return f'{age_text(eligible)} eligible' + (f' of {age_text(gross)}' if eligible != gross else '')


def _drag_facts(row, *, compact=False) -> str:
    """``steerable-motion/LM-1 dispatch · 8h9m eligible · budget 2h0m``: the handoff and what
    was measured of it, in pieces a long line sheds from the right."""
    drag = row.get('drag') or {}
    who = f'{_card_scope(drag.get("task"))} {drag.get("stage") or ""}'
    budget = f'budget {age_text(drag.get("budget_s"))}'
    if compact:
        return f'{who} {_drag_measure(drag)}'
    return ' \u00b7 '.join((who, _drag_measure(drag), budget))


def _bottleneck_of(stall: str) -> str:
    """The bottleneck id a ``stall: bottleneck <id>`` names, else ``''``."""
    words = str(stall).split(None, 1)
    if len(words) < 2 or words[0].casefold().strip('.,:;') != 'bottleneck':
        return ''
    return words[1].strip().rstrip('.,;')


def _bottleneck_line(doc, row, kind) -> str:
    """One bottleneck: its kind, what it holds, and the one move it suggests.

    At task zoom it is a fact rather than an alarm — the head card is the task being
    read, so there is nobody to advise about it.
    """
    if kind == 'task':
        starts = len(tuple(row.get('frees_now') or ()))
        verb = 'starts' if starts == 1 else 'start'
        return (f'  Holds {plural(int(row.get("held") or 0), "card")} '
                f'\u00b7 {starts} {verb} when it lands')
    label = f'  {str(row.get("kind") or "").upper():<{KIND_W}}'
    return _fit_bottleneck(label, _bottleneck_body(doc, row))


def _fit_bottleneck(label, body) -> str:
    """``label + body`` inside :data:`WIDTH`, dropping optional facts before the tail.

    A ``·``-joined row ends with the one clause it must never lose — the move it names
    (``→ staff or split it``), or, for a held-back one, why it is quiet (``quiet Serial:
    planned order``). When the line overruns the column budget the optional middle facts
    are trimmed from the right first, so a long row loses detail and never its advice.
    """
    line = label + body
    if len(line) <= WIDTH:
        return line
    head, sep, tail = next(((h, s, t) for h, s, t in (body.rpartition(' \u2192 '),
                                                      body.rpartition(' \u00b7 quiet '))
                            if s), (body, '', ''))
    if not sep:
        return _clip(line)
    facts = head.split(' \u00b7 ')
    while facts and len(label.rstrip() + ' \u00b7 '.join(facts) + sep + tail) > WIDTH:
        facts.pop()
    facts_text = label + ' \u00b7 '.join(facts) if facts else label.rstrip()
    return _clip(f'{facts_text}{sep}{tail}')


def _bottleneck_body(doc, row) -> str:
    """``PK-15 · 8 cards wait, 3 start at once · in review → staff or split it``."""
    kind = str(row.get('kind') or '')
    held = int(row.get('held') or 0)
    frees = tuple(row.get('frees_now') or ())
    head = ''
    if kind == 'drag':
        facts = _drag_facts(row)
        if not row.get('loud') and row.get('quiet_reason'):
            return f'{facts} \u00b7 quiet {QUIET_WORDS.get(str(row["quiet_reason"]), row["quiet_reason"])}'
        return facts + (' \u2192 inspect, not a stall' if row.get('provisional')
                        else ' \u2192 inspect the handoff')
    if kind == 'base':
        seen = _aged(row.get('head_age_s'), floor=True)
        # The age is when the failure was first *observed*, never a claim it stood red the
        # whole time, so the fact reads ``red, seen ≥…`` rather than ``red ≥…``.
        facts = f'{row.get("subject")} red' + (f', seen{seen}' if seen else '')
        waits = f'{plural(held, "live PR")} behind it'
        move = 'repair the base first'
    elif kind == 'gate':
        facts = (f'{_gate_key(row.get("subject"))} \u00b7 {plural(held, "lane")} report it'
                 f'{_aged(row.get("head_age_s"))}')
        # A shared key only correlates the lanes that report it: route it, do not promise a fix.
        waits, move = '', f'shared gate across {plural(held, "lane")}'
    elif kind == 'ready':
        facts = (f'{row.get("subject")} \u00b7 {held} ready,'
                 f' {len(tuple(row.get("refs") or ()))} seen taken in 24h')
        waits, move = '', 'add takers or find the gate'
    elif kind == 'review':
        facts = f'{_review_subject(row.get("subject"))} \u00b7 {plural(held, "live PR")} wait'
        waits = ''
        move = 'review or delegate'
    elif kind == 'serial':
        facts = f'{_card_scope(row.get("subject"))} heads {int(row.get("steps") or 0)} in a row'
        waits = f'{plural(held, "card")} wait'
        move = 'reorder or overlap'
    else:
        facts = _card_scope(row.get('subject'))
        waits = f'{plural(held, "card")} wait' + (f', {len(frees)} start at once' if frees else '')
        move = 'staff or split it'
    if kind in ('card', 'serial'):
        if str(row.get('head_state') or '') == 'to_tick':
            move = 'tick it'
            # Keep the action on screen even when the project name is long.
            if len(facts) + len(waits) + 10 + KIND_W + len('landed, not ticked → tick it') > WIDTH:
                waits = f'{plural(held, "card")} wait'
        elif row.get('joint_gate') or not frees:
            # Nothing starts on the head alone, so staffing it frees nothing: the gate
            # several cards share is what has to clear.
            move = 'clear the shared prerequisite first'
        head = _head_phrase(doc, row)
    if not row.get('loud') and row.get('quiet_reason'):
        # A held-back one is not advice: it says why it is not being raised, and stops
        # there, so the reason is never the clause a long line has to drop.
        reason = QUIET_WORDS.get(str(row['quiet_reason']), row['quiet_reason'])
        if str(row['quiet_reason']) == 'serial' and row.get('serial_reason'):
            # Carry the author's own ``**Serial:**`` reason when the row holds it, rather
            # than only the generic word.
            reason = f'Serial: {row["serial_reason"]}'
        return f'{facts} \u00b7 quiet {reason}'
    body = ' \u00b7 '.join(part for part in (facts, waits, head) if part)
    if row.get('provisional'):
        body += ' (provisional)'
    return f'{body} \u2192 {move}'


def _bottleneck_evidence(doc, row) -> str:
    """The indented line under a lane's or project's bottleneck, or ``''`` for none.

    It answers the question the warning raises: what has moved under the scope while
    this one thing stood still, and which card starts the moment it lands.
    """
    kind = str(row.get('kind') or '')
    frees = tuple(row.get('frees_now') or ())
    parts = []
    if kind == 'card' and frees:
        # A fan-out says which cards start the moment the head lands; a chain does not,
        # because a chain's next card starts only after the one before it.
        parts.append('frees ' + ', '.join(_card_name(ref) or ref for ref in frees[:4]))
    if kind == 'card' and int(row.get('steps') or 0) > 1:
        parts.append(f'longest run behind it: {plural(int(row["steps"]), "card")}')
    merged = _merged_on_path(doc, row)
    if merged:
        parts.append(merged)
    if kind == 'serial' and str(row.get('head_state') or '') == 'running':
        # A serial head that holds cards has a queue behind it: never say nothing waits.
        queued = plural(int(row.get('held') or 0), 'card') + ' wait' \
            if int(row.get('held') or 0) else 'nothing waits on it'
        parts.append(f'running: {_card_name(row.get("subject"))} ({queued})')
    if not parts:
        return ''
    dot = ' \u00b7 '
    return ' ' * (2 + KIND_W) + dot.join(parts)


def _merged_on_path(doc, row) -> str:
    """``≥2 merged in 24h``: the product that did land under a scope that is not moving."""
    windows = _windows(doc)
    count = int(row.get('merged_on_path') or 0)
    if not windows or not count and not row.get('merged_on_path_incomplete'):
        return ''
    shown = f'\u2265{count}' if row.get('merged_on_path_incomplete') else str(count)
    return f'{shown} merged in {windows[-1]}'


def _head_phrase(doc, row) -> str:
    """Where the head card stands, in the words the read can actually support."""
    starts_known = bool(doc.get('started_known', True))
    words = {'to_tick': 'landed, not ticked', 'review': 'in review', 'running': 'in hand',
             'ready': 'not started' if starts_known else 'not seen started',
             'parked': 'parked', 'check': 'waiting on a check', 'waiting': 'waiting',
             'idle': 'idle'}
    return words.get(str(row.get('head_state') or ''), '')


def _aged(seconds, *, floor=False) -> str:
    """`` 6h5m``, a ``≥`` when the age is only a lower bound, ``''`` when never read."""
    if seconds is None:
        return ''
    shown = age_text(int(seconds))
    return f' \u2265{shown}' if floor else f' {shown}'


def _card_scope(subject) -> str:
    """``task:interoperable-packs/PK-15`` reads as ``interoperable-packs/PK-15``."""
    return str(subject or '').removeprefix('task:')


def _gate_key(subject) -> str:
    """``release:extensions|native-consumer`` reads as ``native-consumer``."""
    return str(subject or '').rpartition('|')[2]


def _review_subject(subject) -> str:
    """``lane:pack-integration@peteromallet`` reads as ``lane:pack-integration @peteromallet``."""
    scope, found, who = str(subject or '').rpartition('@')
    return f'{scope} @{who}' if found else str(subject or '')


def interventions_text(rows, unread: str, *, zeros: bool = True) -> str:
    """The interventions counted by state; ``zeros`` keeps the states holding none.

    ``unread`` says what was not read, ``''`` for nothing. A count is then a floor, and
    a zero is left out, since nobody could have observed it.
    """
    counts = Counter(row['state'] for row in rows)
    floor = '\u2265' if unread else ''
    parts = [f'{floor}{counts[state]} {state}' for state in INTERVENTION_STATES
             if counts[state] or zeros and not unread]
    if unread:
        parts.append(unread)
    return ' \u00b7 '.join(parts) or 'none recorded'


def _interventions_unread(doc) -> str:
    """What of a scope's interventions this document does not hold; ``''`` for nothing."""
    if not acting_known(doc.get('boards_unread', 0), doc.get('gaps') or ()):
        return boards_unread_text(doc) or 'unread (older attempts)'
    folded = (doc.get('omitted') or {}).get('interventions')
    return f'{folded} folded' if folded else ''


def _split_text(row):
    """The main/release split, shown only when a window landed both."""
    for counts in reversed(row.get('windows') or ()):
        main, release = counts.get('merged_main') or 0, counts.get('merged_release') or 0
        if main and release:
            return f'   ({main} main · {release} release)'
    return ''


def _open_summary(doc):
    rows = list(doc.get('open_prs') or ())
    total = (doc.get('summary') or {}).get('open_prs')
    total = len(rows) if total is None else total
    parts = [str(total)]
    if rows:
        product = sum(1 for row in rows if row.get('role') == 'deliverable')
        parts.append(f'{product} product / {len(rows) - product} records')
    ages = [(row, _elapsed(doc.get('generated_at'), row.get('at'))) for row in rows]
    ages = [item for item in ages if item[1] is not None]
    stale = sum(1 for row in rows if _backlog(row))
    if stale:
        parts.append(f'stale backlog {stale}')
    if ages:
        row, age = max(ages, key=lambda item: item[1])
        parts.append(f'oldest #{row.get("pr_number")} {age_text(age)}')
    return ' · '.join(parts)


def _backlog(row) -> bool:
    """Whether an open pull request is backlog, by the reader's own verdict and no other.

    The reader records ``inactive`` for a pull request nothing moved on for
    ``STALE_REVIEW`` (seven days), and writes its ``stale_backlog`` note on one whose
    state says something more specific — a draft, or a superseded pull request left
    sitting. Both readings come from the pull request's **last touch**, which no row
    carries, so the seven days are never re-derived here from its opened-at time: that
    would name a pull request backlog whose comments and pushes the reader has just read
    as activity.
    """
    return (str(row.get('review_state') or '') == 'inactive'
            or str(row.get('note') or '') == BACKLOG_NOTE)


def _blocked_summary(doc):
    """How many blocks stand, or that no board could be read far enough to say."""
    if doc.get('boards_unread', 0) != 0:
        return 'unread'
    rows = list(doc.get('blockers') or ())
    standing = sum(1 for row in rows if not row.get('resolved'))
    resolved = len(rows) - standing
    return f'{standing} open' + (f' · {resolved} resolved' if resolved else '')


def _rollup_entries(doc, full, actions):
    """The release/lane rollup: rows that must be seen first, quiet scopes folded."""
    table = _Table(DEPTHS.get(_kind(doc), 'RELEASE'), _windows(doc))
    groups = OrderedDict()
    for row in doc.get('children') or ():
        group = groups.setdefault(_parent_of(row), {'rows': [], 'own': None})
        if row.get('kind') == 'release':
            group['own'] = row
        else:
            group['rows'].append(row)
    entries = [(_KEEP, table.head(), '')]
    for label, group in groups.items():
        entries.extend(_group_entries(doc, table, label, group['rows'], group['own'], full, actions))
    return entries


def _parent_of(row) -> str:
    """Where a child reconciles: its own ``parent``, else the release an unplaced row is for."""
    if row.get('kind') == 'release':
        return str(row.get('scope') or NO_LANE)
    if row.get('parent'):
        return str(row['parent'])
    scope = str(row.get('scope') or '')
    return f'release:{scope.partition(":")[2]}' if scope.startswith('unplaced:') else NO_LANE


def _group_entries(doc, table, label, rows, own, full, actions):
    """One release — or the group nothing claims — and the rows it holds.

    A release the document already subtotalled prints from its own row, so a child is
    never added in twice; anything else is summed from the rows beneath it.
    """
    root = label == str(doc.get('scope') or '')
    loud, quiet = _partition(rows)
    if own is None and not loud and not full:
        return [(_ACTION, _clip(f'{label}   {plural(len(quiet), "quiet scope")} (--full)'),
                 'quiet-scope')]
    indent = '' if root else '  '
    entries = []
    if not root:
        state = own.get('state') if own is not None else _group_state(rows)
        # A release header folds with the loudest row under it, so a release the document
        # already subtotalled can never fold away while one of its lanes is jammed, silent
        # or dark — its own counts are still what it prints.
        entries.append((min([_row_priority(state),
                            *(_row_priority(child.get('state')) for child in rows)]),
                        _release_row(doc, table, label, rows, own), 'release'))
    for index, row in enumerate(rows if full else loud):
        # A row, the pull request jamming it and what is being done about it are one
        # entry: folding the row can never leave its own detail behind.
        group = ('scope', label, index)
        entries.append((_row_priority(row.get('state')),
                        _own_row(doc, table, row, str(row.get('scope') or ''), indent), 'row',
                        group))
        entries.extend(_group(_row_detail(doc, row, full, indent), group))
        entries.extend(_group(actions.under(row, indent + '    '), group))
    if quiet and not full:
        entries.append((_ACTION, f'{indent}+{plural(len(quiet), "quiet scope")} (--full)',
                        'quiet-scope'))
    return entries


def _row_detail(doc, row, full, indent):
    """What the columns cannot carry: the pull request jamming a row, and borrowed work."""
    entries = [(_STALL, line, 'jammed') for line in _jam_lines(doc, row, indent)]
    waiting = _waiting_projects(row)
    if waiting:
        entries.append((_QUIET, _clip(f'{indent}  +{waiting} more projects waiting'), 'waiting'))
    if row.get('landed_for_others'):
        others = ' '.join(_short_ref(ref) for ref in row['landed_for_others'])
        entries.append((_DETAIL, _clip(f'{indent}  landed for others: {others}'), 'landed-for-others'))
    if progress := _progress_field(doc, row):
        entries.append((_DETAIL, _clip(f'{indent}  progress {progress}'), 'progress'))
    entries.extend((_DETAIL, line, 'card') for line in _card_lines(doc, row, full, indent + '  '))
    return entries


def _jam_lines(doc, row, indent):
    """``jammed by astrid-agent#993 → release/19/main · conflicts · +2 more``.

    The pull request is named with its repository, so five checkouts of one organisation
    read apart, and with the branch it is landing on, so a drifted base shows as drift.
    Why it cannot land as it stands — a conflict the same read proved — is said beside the
    pull request it belongs to, before any count of the others, so it can never be read as
    the state of the whole group. The other pull requests holding the same scope are
    counted rather than dropped.
    """
    jams = _jam_records(doc, row)
    if not jams:
        return []
    first, rest = jams[0], jams[1:]
    line = f'{indent}  jammed by {_qualified_ref(first["ref"])}'
    if first['base']:
        line += f' \u2192 {first["base"]}'
    if word := _jam_word(doc, first['ref']):
        line += f' \u00b7 {word}'
    if rest:
        line += f' \u00b7 +{len(rest)} more'
    return [_clip(line)]


def _jam_word(doc, ref) -> str:
    """Why the pull request jamming a row cannot land as it stands, ``''`` when nothing read it.

    The answer is taken off the document's own rows and never guessed: the open pull
    request's ``review_state`` first, so a jam reads in the same word as the review line
    above it, then the ``merge_state`` one of the document's obligations awaited it with —
    which is how a conflict is known on a read that listed the pull request but never
    classified its review.
    """
    state = str((_pull_row(doc, ref) or {}).get('review_state') or '')
    if word := JAM_STATES.get(state, ''):
        return word
    return CONFLICT_WORD if any(
        str(dep.get('id') or '').casefold() == str(ref or '').casefold()
        and dep.get('merge_state') == 'conflicting'
        for row in doc.get('obligations') or () for dep in row.get('dependencies') or ()) else ''


def _pull_row(doc, ref):
    """The document's own ``open_prs`` row for ``ref``, or ``None`` when it listed none."""
    return next((row for row in doc.get('open_prs') or ()
                 if str(row.get('id') or '').casefold() == str(ref or '').casefold()), None)


def _jam_records(doc, row) -> list[dict]:
    """Every pull request holding a row: the model's own list, else its ``jammed_by``.

    A jam whose branch was not carried with it is looked up in the document's own pull
    request rows, so the base prints whenever it was read at all.
    """
    records = [_jam_record(item) for item in (_named(row, 'overdue_jams', None) or ())]
    if not records and row.get('jammed_by'):
        records = [{'ref': str(row['jammed_by']), 'base': ''}]
    if records and not records[0]['base']:
        records[0]['base'] = _base_of(doc, records[0]['ref'])
    return [record for record in records if record['ref']]


def _jam_record(item) -> dict:
    """One jam as ``{'ref', 'base'}``, whether it arrived as a mapping, a record or a pair."""
    if isinstance(item, str):
        return {'ref': item, 'base': ''}
    if isinstance(item, (tuple, list)):
        pair = tuple(item) + ('', '')
        return {'ref': str(pair[0] or ''), 'base': str(pair[1] or '')}
    if not isinstance(item, Mapping):
        return {'ref': str(getattr(item, 'ref', '') or getattr(item, 'id', '') or ''),
                'base': str(getattr(item, 'base_ref', '') or getattr(item, 'base', '') or '')}
    return {'ref': str(item.get('ref') or item.get('id') or ''),
            'base': str(item.get('base_ref') or item.get('base') or '')}


def _base_of(doc, ref) -> str:
    """The branch a pull request lands on, from the document's own rows; ``''`` when unread."""
    for table in ('open_prs', 'changes'):
        for record in doc.get(table) or ():
            if str(record.get('id') or '') == ref:
                return str(record.get('base') or '')
    return ''


def _waiting_projects(row) -> int:
    """How many of a row's projects wait under it beyond the one its action already names."""
    count = _named(row, 'waiting_projects_count', None)
    if count is None:
        count = len(_named(row, 'waiting_projects', ()) or ())
    return max(0, int(count or 0) - 1)


def _card_row(as_of, name, state, point, indent=''):
    """One card line: aged from ``checkpoint.at``, so no bare clock reads as an age."""
    verdict = f'  {point["verdict"]}' if point.get('verdict') else ''
    return _clip(f'{indent}{name:<14} {state:<12} {_age(point.get("at"), as_of):<9}'
                 f' {point.get("evidence") or DASH}{verdict}')


def _card_lines(doc, row, full, indent=''):
    """One scope's cards, opened from the document's own tables — no second read."""
    if not full:
        return []
    cards = {card.get('id'): card for card in doc.get('cards') or ()}
    points = _evidence(doc)
    lines = []
    for card_id in row.get('card_ids') or ():
        card = cards.get(card_id)
        if card is None:
            continue
        point = (points.get(card_id) or [{}])[-1]
        lines.append(_card_row(doc.get('generated_at'), _card_name(card_id),
                               str(card.get('state') or '?'), point, indent))
    return lines


# --- lane ----------------------------------------------------------------------------

def _lane_view(doc, *, full, viewer):
    summary = doc.get('summary') or {}
    table = _Table('PROJECT', _windows(doc))
    actions = _Actions(doc, full)
    head = [_view_header(doc), _field('Release', summary.get('parent') or NO_LANE),
            *_summary_block(doc)]
    entries = _entries(head, head=len(head))
    stuck = _bottleneck_entries(doc, 'lane', full, actions)
    entries.extend(actions.under(summary, '  '))
    entries.extend(_supplier_entries(doc, full))
    entries.extend(_attention_entries(doc, viewer, full))
    entries.extend(_obligation_entries(doc, full))
    entries.extend(stuck)
    entries.extend(_project_entries(doc, table, full, actions))
    entries.extend(_entries(_landed_lines(doc, full), _DETAIL, 'merge'))
    entries.extend(_open_entries(doc, full, actions))
    entries.extend(_blocked_entries(doc, full, actions))
    entries.extend(_stale_entries(doc, actions))
    gap_lines = _gap_lines(doc, full)
    entries.extend(_entries(gap_lines, head=len(gap_lines) if full else 1))
    return _finish(_fit(entries, full))


def _project_entries(doc, table, full, actions):
    """The lane's projects, in the rollup table's columns."""
    rows = [row for row in doc.get('children') or () if row.get('kind') in ('project', 'task')]
    entries = [(_KEEP, table.head(), '')]
    if not rows:
        return entries + [(_KEEP, '  nothing under this lane', '')]
    loud, quiet = _partition(rows)
    for index, row in enumerate(rows if full else loud):
        group = ('project', index)
        entries.append((_row_priority(row.get('state')), _project_row(doc, table, row), 'row',
                        group))
        entries.append((_DETAIL, _project_detail(doc, row), 'detail', group))
        entries.extend(_group(actions.under(row, '      '), group))
    if quiet and not full:
        entries.append((_QUIET, f'  +{plural(len(quiet), "quiet scope")} (--full)', 'quiet-scope'))
    return entries


def _project_row(doc, table, row):
    """One project's row; a borrowed row says whose work it moved."""
    label = str(row.get('scope') or '').removeprefix('project:')
    if row.get('parent') and row.get('parent') != doc.get('scope'):
        label += ' (for others)'
    return _own_row(doc, table, row, label)


def _project_detail(doc, row):
    """What the columns cannot carry: cards started and the verdicts the window returned."""
    widest = row.get('windows')[-1] if row.get('windows') else {}
    partial = bool(widest.get('partial'))
    progress = _progress_field(doc, row)
    return _clip(f'      started {_compact(_card_series(row, "cards_started"))}'
                 f'   ACCEPT {_value(widest.get("verdicts_accept"), partial)}'
                 f' · HOLD {_value(widest.get("verdicts_hold"), partial)}'
                 + (f' · {progress}' if progress else ''))


def _open_entries(doc, full, actions):
    rows = list(doc.get('open_prs') or ())
    if not rows:
        return [(_KEEP, 'OPEN  none', '')]
    entries = [(_KEEP, f'OPEN  {plural(len(rows), "pull request")}', '')]
    # A document that carries the head commit and CI of its pull requests is read
    # with the ages named, so a review age is never mistaken for a review request.
    enriched = any(row.get(field) for row in rows
                   for field in ('checks', 'head_committed_at', 'pushed_at'))
    shown = rows if full else rows[:OPEN_LIMIT]
    for index, row in enumerate(shown):
        group = ('pull request', index)
        entries.append((_ROW, _open_line(doc, row, enriched), 'pull request', group))
        under, _ = actions.about(lambda item, ref=row.get('id'): ref == item['ref'] or any(
            proof['kind'] == 'pr' and proof['target'] == ref for proof in item['proofs']), '    ')
        entries.extend(_group(under, group))
    if len(rows) > len(shown):
        entries.append((_DETAIL, f'  +{len(rows) - len(shown)} more (--full)', 'pull request'))
    return entries


def _open_line(doc, row, enriched=False):
    """One pull request: its age, its one plain label, and the rest of its own note.

    The age counts from the pull request being opened, so the line says ``opened``: a
    commit's own time is not a push and proves no activity after opening. Only a
    **matched push event** does, and then the clock counts from the later of the two and
    the line says ``untouched`` — so nobody reads it as time a reviewer has been sitting
    on it. The head commit and the CI read are added for it either way.
    """
    label = _review_label(row)
    if not enriched:
        age = age_text(_elapsed(doc.get('generated_at'), row.get('at')))
        return _clip(f'  {_short_ref(row.get("id")):<7} {age:<7} {label:<{LABEL_W}}'
                     f' {_note_rest(row, label)}', WIDTH - 2)
    moved = row.get('pushed_at')
    since = max((row.get('at'), moved), key=_epoch)
    when = 'untouched' if moved else 'opened'
    age = age_text(_elapsed(doc.get('generated_at'), since))
    line = (f'  {_short_ref(row.get("id")):<7} {when + " " + age:<{WHEN_W}}'
            f' {label:<{LABEL_W}}')
    body = ' \u00b7 '.join(part for part in (_open_extras(doc, row), _note_rest(row, label)) if part)
    return _clip(f'{line} {body}'.rstrip(), WIDTH - 2)


def _open_extras(doc, row) -> str:
    """``checks red (also red on base) · head committed 10h ago``, or ``''`` for neither."""
    parts = []
    checks = _checks_text(row)
    if checks:
        parts.append(checks)
    committed = row.get('pushed_at') or row.get('head_committed_at')
    if committed:
        word = 'pushed' if row.get('pushed_at') else 'head committed'
        parts.append(f'{word} {_age(committed, doc.get("generated_at"))}')
    return ' \u00b7 '.join(parts)


def _checks_text(row) -> str:
    """What the head commit's CI reads, and never a comparison it did not prove.

    The ``(also red on base)`` remark belongs to a failure and to nothing else: no
    other state carries a failure set to compare.
    """
    state = str(row.get('checks') or '')
    word = CHECK_WORDS.get(state, '')
    if state != 'FAILURE':
        return word
    return word + CHECK_BASIS_WORDS.get(str(row.get('checks_basis') or ''), '')


def _review_label(row):
    """One plain label for a pull request's review state — never ``draft draft``."""
    state = str(row.get('review_state') or '')
    if state == 'waiting_on_owner':
        login = _login(row)
        return f'waiting on @{login}' if login else 'waiting on owner'
    if state:
        return REVIEW_LABELS.get(state, '')
    return 'draft' if row.get('draft') else ''


def _login(row):
    """The ``@login`` a pull request's own note names, when it names one."""
    match = _LOGIN.search(str(row.get('note') or ''))
    return match.group(1) if match else ''


def _note_rest(row, label=''):
    """A note without the word or clause ``label`` already states, so nothing is read twice.

    The reader names a draft, superseded or changes-requested pull request by its own
    state word, which is the word the label has just printed: the bare word is dropped
    rather than said twice. Its ``stale_backlog`` token is a whole note, and is said in
    words. Any other note is read as it stands, its colon and middle dot included.
    """
    note = str(row.get('note') or '').strip()
    if label and note.casefold() == label.casefold():
        return ''
    for separator in (':', '\u00b7'):
        head, found, rest = note.partition(separator)
        if found and rest.strip():
            return rest.strip()
    return NOTE_WORDS.get(note, note)


def _blocked_entries(doc, full, actions):
    rows = list(doc.get('blockers') or ())
    if not rows:
        return []
    open_rows = [row for row in rows if not row.get('resolved')]
    resolved = len(rows) - len(open_rows)
    if not open_rows and not full:
        return [(_DETAIL, f'BLOCKED  none open   ({resolved} resolved)', '')]
    entries = [(_KEEP, f'BLOCKED  {plural(len(open_rows), "open block")}'
                       + (f'   ({resolved} resolved)' if resolved else ''), '')]
    for index, row in enumerate(rows if full else open_rows):
        mark = '  [resolved]' if row.get('resolved') else ''
        line = _clip(f'  {_short_ref(row.get("ref"))}  {row.get("scope") or "-"}'
                     f'  {row.get("summary")}{mark}', WIDTH - 2)
        under = [] if row.get('resolved') else actions.about_block(_identity_keys(row), '    ')
        # A block still standing ranks with the stalls, however quiet its row reads.
        group = ('block', index)
        entries.append((_STALL, line, 'block', group))
        entries.extend(_group(under, group))
    return entries


# --- interventions --------------------------------------------------------------------

def render_interventions(report, *, full: bool = False) -> str:
    """Every intervention ``report`` holds, most urgent first, whatever its row reads.

    ``report`` is an ``otto.pulse/2`` or ``otto.pulse.portfolio/1`` document. No record is
    folded; ``full`` also leaves each line whole past :data:`WIDTH`.
    """
    doc = _document(report)
    portfolio = doc.get('schema') == PORTFOLIO_SCHEMA
    if portfolio:
        scope, at = 'portfolio', doc.get('as_of')
        names = doc.get('interventions_unread') or ()
        unread = f'unread ({plural(len(names), "workspace")})' if names else ''
    else:
        scope, at = str(doc.get('scope') or ''), doc.get('generated_at')
        names, unread = (), _interventions_unread(doc)
    rows = sorted(doc.get('interventions') or (), key=intervention_order)
    lines = [f'interventions \u00b7 {scope} \u00b7 as of {_stamp(at)}',
             interventions_text(rows, unread)]
    if names:
        lines.append(f'UNREAD  {", ".join(names)}: their interventions may be missing')
    for row in rows:
        lines.append('')
        lines.extend(_intervention_lines(row, portfolio))
    gaps = [gap for gap in doc.get('gaps') or () if _about_interventions(str(gap))]
    if gaps:
        lines.extend(['', 'GAPS', *(f'  - {gap}' for gap in gaps)])
    # A link cut short opens nothing, so no line carrying one is ever clipped.
    return '\n'.join(line if full or 'https://' in line else _clip(line) for line in lines)


def _intervention_lines(row, portfolio):
    """One intervention: who moved whom on what, when, what proves it and where it is."""
    where = ', '.join(row['on_scopes'])
    if portfolio:
        where = f'{row["workspace"]} \u00b7 {where}'
    when = [f"{row['kind_label']} {age_text(row['acted_ago_s'])} ago", f"try {row['attempt']}"
            + ('+ (lineage unknown)' if row.get('lineage_unknown') else '')]
    due = row['due_in_s']
    if row['edited']:
        when.append('record edited')
    elif row['state'] == 'WORKED':
        when.append(f"fix landed {age_text(row['fixed_ago_s'])} ago")
    elif due is not None:
        renewed = row.get('attempt_deadline')
        original = 'original ' if renewed else ''
        when.append(f'{original}due in {age_text(due)}' if due >= 0
                    else f'{original}deadline {age_text(-due)} past')
        if renewed:
            when.append(f'this attempt due {_stamp(renewed)}')
    proofs = [f"{proof['kind']}:{proof['target']} "
              + {True: 'met', False: 'not met', None: 'unread'}[proof['met']]
              for proof in row['proofs']]
    if row['still']:
        proofs.append(f"still {row['still']}")
    dot = ' \u00b7 '
    lines = [f"{row['state']:<9}{where}{dot}{row['launcher']} \u2192 {row['owner']}"
             f"{dot}claimant {row.get('claimant') or 'UNKNOWN'}",
             f"  when   {dot.join(when)}",
             f"  do     {row['do']}",
             f"  proof  {dot.join(proofs)}",
             f"  link   {row['receipt']}"]
    if row['request_receipt']:
        lines.append(f"  asked  {row['request_receipt']}")
    return lines


def _about_interventions(gap: str) -> bool:
    """Whether a gap, bare or under a workspace's name, can hide an intervention."""
    # A stale pin can leave boards unread altogether, so it is always one of them.
    return CATALOGUE_SKEW in gap or any(
        text.startswith(('board ', 'no board declared', 'intervention'))
        for text in (gap, gap.partition(': ')[2]))


# --- project / task ------------------------------------------------------------------

def _project_view(doc, *, full, viewer):
    summary = doc.get('summary') or {}
    table = _Table('PROJECT', _windows(doc))
    actions = _Actions(doc, full)
    head = [_view_header(doc), _field('Lane', summary.get('parent') or NO_LANE), table.head(),
            _own_row(doc, table, summary, str(doc.get('scope') or '')),
            *_summary_block(doc, merged=False)]
    entries = _entries(head, head=len(head))
    entries.extend(_bottleneck_entries(doc, _kind(doc), full, actions))
    cards = list(doc.get('cards') or ())
    watched = {scope for item in actions.rows.values() for scope in item['on_scopes']}
    shown = cards if full else [card for card in cards
                                if card.get('state') != 'landed' or card.get('id') in watched] or cards
    # What concerns one card prints under it; the rest sits under the head.
    ids = {card.get('id') for card in shown}
    elsewhere = {**summary, 'action_ids': [
        iid for iid in summary.get('action_ids') or ()
        if not set(actions.rows.get(iid, {}).get('on_scopes') or ()) <= ids]}
    entries.extend(actions.under(elsewhere, '  '))
    entries.extend(_supplier_entries(doc, full))
    entries.extend(_attention_entries(doc, viewer, full))
    entries.extend(_obligation_entries(doc, full))
    entries.extend(_checkpoint_entries(doc, shown, actions))
    entries.extend(_stale_entries(doc, actions))
    entries.extend(_entries(_landed_lines(doc, full), _DETAIL, 'merge'))
    entries.extend(_open_entries(doc, full, actions))
    entries.extend(_blocked_entries(doc, full, actions))
    gap_lines = _gap_lines(doc, full)
    entries.extend(_entries(gap_lines, head=len(gap_lines) if full else 1))
    # A project is held to the same page as every other compact zoom: what a many-card
    # project cannot fit folds by rank, so a loud wait it holds is never pushed off it.
    return _finish(_fit(entries, full))


def _checkpoint_entries(doc, shown, actions):
    """The card table as budget entries: each card with what is done about it is one group."""
    cards = list(doc.get('cards') or ())
    entries = [(_KEEP, 'CARD / STATE / AGE / EVIDENCE', 'card')]
    if not cards:
        return entries + [(_ROW, f'  nothing read   Ticked {UNKNOWN}', 'card')]
    latest = _evidence(doc)
    for index, card in enumerate(shown):
        group = ('card', index)
        point = (latest.get(card.get('id')) or [{}])[-1]
        row = _card_row(doc.get('generated_at'), _card_name(card.get('id')),
                        str(card.get('state') or '?'), point, '  ')
        under, _ = actions.about(lambda item, cid=card.get('id'): cid in item['on_scopes'], '    ')
        entries.append((_ROW, row, 'card', group))
        entries.extend(_group([entry[:3] for entry in under], group))
    if len(cards) > len(shown):
        entries.append((_QUIET, f'  +{len(cards) - len(shown)} landed (--full)', 'card'))
    entries.append((_KEEP, f'Ticked {_ticked(doc)}', 'card'))
    return entries


def _ticked(doc):
    cards = list(doc.get('cards') or ())
    if not cards or all(card.get('ticked') is None for card in cards):
        return UNKNOWN
    return f'{sum(1 for card in cards if card.get("ticked"))}/{len(cards)}'


def _stale_entries(doc, actions):
    """Authored waits on pull requests that have since merged."""
    entries = []
    for index, wait in enumerate(doc.get('stale_waits') or ()):
        scope = str(wait.get('scope') or '')
        prefix = '' if scope == doc.get('scope') else f'{scope} '
        source = str(wait.get('source') or '')
        name = source.rpartition('/')[2] or source or 'the record'
        line = _clip(f'STALE WAIT  {prefix}{name} still waits on'
                     f' {_short_ref(wait.get("ref"))},'
                     f' merged {_stamp(wait.get("merged_at"))} \u2192 update record')
        under = actions.about_stall(
            lambda item, ref=wait.get('ref'), scope=scope: item['ref'] == ref
            and scope in item['on_scopes'], '    ')
        # A wait on merged work repairs a record, so it is never folded behind one.
        group = ('stale wait', index)
        entries.append((_STALL, line, 'stale wait', group))
        entries.extend(_group(under, group))
    return entries


# --- otto.pulse/1: the layout before the dense ones ----------------------------------

def _render_v1(report):
    """The ``otto.pulse/1`` layout. Unchanged, so old reports keep reading the same."""
    output = report['output']
    effort = report['effort']
    coverage = report['coverage']
    state = report['verdict']
    if state == 'MOVING' and not output['accepted'] and not output['live'] and coverage['complete']:
        state += ', NOTHING LANDED'
    lines = [f"{state} · {report['scope']} · {report['window']['start']} → {report['window']['end']}"]
    if not coverage['complete']:
        lines.append('Partial coverage: ' + _coverage_line(coverage['reasons']))
    totals = ' · '.join(f"{len(output[step.replace('-', '_')])} {step}" for step in STEPS)
    if output['unattributed']:
        totals += f" ({len(output['unattributed'])} unattributed)"
    lines.append('Output: ' + totals)
    counts = report['review_counts']
    lines.append(f"Entered review this window: {counts['entered_in_window']} · Open reviews: {counts['open']}")
    if report['scope'].startswith(('project:', 'task:')):
        for step in ('in_progress', 'accepted', 'live'):
            for key in output[step]:
                lines.append(f'{key} · {step.replace("_", "-")}')
    for row in report['roots'][:3]:
        lines.append(f"{row['id']} · {row['owner']}: {row['action']} · holds {len(row['holds'])}"
                     f" · frees {len(row['frees_now'])} now")
    if len(report['roots']) > 3:
        lines.append(f"+{len(report['roots']) - 3} more roots")
    for row in report['checks'][:3]:
        held = ', '.join(row['tasks'][:4]) + (f" +{len(row['tasks']) - 4} more" if len(row['tasks']) > 4 else '')
        lines.append(f"CHECK {row['code']} · {row['owner']}: {row['action']} · {held or row['board']}")
    if len(report['checks']) > 3:
        lines.append(f"+{len(report['checks']) - 3} more checks")
    for row in report['authored_waits'][:3]:
        text = row['text'] if len(row['text']) <= 160 else row['text'][:157] + '...'
        lines.append(f"Waiting on (authored) · {row['scope']}: {text}")
    if len(report['authored_waits']) > 3:
        lines.append(f"+{len(report['authored_waits']) - 3} more authored waits")
    lines.append('Flow: ' + (' · '.join(f'{key.upper()} {value}' for key, value in report['flow'].items())
                             if coverage['flow'] else 'unknown'))
    if report['unexplained_waits']:
        lines.append('Waiting, no recorded cause: ' + ', '.join(report['unexplained_waits']))
    for child in report['children']:
        lines.append(f"{child['scope']} · {child['verdict']}")
    for review in report['reviews'][:5]:
        lines.append(f"{review['id']} · in review since {review['since']} · accept or return")
    if len(report['reviews']) > 5:
        lines.append(f"+{len(report['reviews']) - 5} more in review")
    for alert in report['alerts']:
        lines.append(alert['name'] + ': ' + ' '.join(
            f'{key}={_short(value)}' for key, value in alert.items() if key != 'name'))
    cost = 'unknown cost' if effort['cost_usd'] is None else f"${effort['cost_usd']:.2f}"
    wakes = effort['wakes'] if effort['wakes'] is not None else 'unknown'
    lines.append(f"Effort: {wakes} wakes · {cost} · {effort['control_accepted']} control accepted")
    if effort['dark']:
        lines.append('Missed schedule: ' + ', '.join(effort['dark']))
    return '\n'.join(lines)


def _coverage_line(reasons, limit=3):
    """The partial-coverage detail, bounded so a wide window cannot flood the render."""
    # Cost and unattributable effort are disclosed on the effort line, not as missing sources.
    details = [str(reason['detail']) for reason in reasons if reason['axis'] != 'cost'
               and not (reason['axis'] == 'effort' and reason['code'] in ('unattributed', 'unscheduled'))]
    if not details:
        return 'flow, attribution or schedule unavailable'
    detail = '; '.join(details[:limit])
    return detail + (f' (+{len(details) - limit} more)' if len(details) > limit else '')


def _short(value, limit=4):
    """Bound an alert field so one wide diff cannot flood the human render."""
    if isinstance(value, (list, tuple)) and len(value) > limit:
        return f'{len(value)} [' + ', '.join(str(item) for item in value[:limit]) + \
               f', +{len(value) - limit} more]'
    return value
