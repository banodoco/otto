"""The human render of one pulse report. Pure text: no clock, storage or network.

Two documents arrive here. An ``otto.pulse/2`` document (:class:`otto.pulse_events.PulseV2`,
or its ``to_dict()``) renders as one of three high-density layouts chosen from the
document scope — workspace/release, lane, project/task — every line inside
:data:`WIDTH` columns. Anything else is an ``otto.pulse/1`` report and reads exactly as
it always has, so the old layouts keep working while readers migrate.

The dense layouts obey the vocabulary of the document they read:

* ``None`` is unread, never zero: it renders ``–`` (or ``n/a`` where a number is not
  known at all) and is never coerced to ``0``.
* A partial window's numbers render with a ``≥`` prefix, so a lower bound is never
  mistaken for a total.
* Instants render as plain ``DD Mon HH:MMZ`` stamps and ages as ``3h54m``; nothing
  prints a microsecond timestamp.
* Detail is folded, not dropped: ``full=True`` expands quiet scopes, every gap and
  each active row down to its cards, all from the one document already read.
* What is being done about a stall prints directly under its row, block, pull
  request or card. A compact workspace or lane layout stays within :data:`HEIGHT`
  lines: late and unknown actions are kept longest and what it folds is counted.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
from collections.abc import Mapping
from datetime import datetime, timezone

from .pulse_events import (ACTION_UNKNOWN, DEFAULT_VIEWER, NO_ACTION, PULSE_SCHEMA_V2, WORKED_SHOWN,
                           PulseV2, acting_known, age_text, intervention_phrase,
                           intervention_urgency)
from .surfaces import STEPS

#: No rendered line may exceed this many columns.
WIDTH = 100
#: The most lines a compact workspace, release or lane layout takes.
HEIGHT = 45
#: How readily a line folds past :data:`HEIGHT`: never, then the higher first.
_KEEP, _ASK, _URGENT, _ROW, _ACTION, _DETAIL = range(6)
#: ``None`` reads as this, never as ``0``.
DASH = '\u2013'
#: Where a card's tick state was never read.
UNKNOWN = 'n/a'
#: How many asks, merges and roles a compact layout shows before folding the rest.
ASK_LIMIT = 3
LANDED_LIMIT = 4
ROLE_LIMIT = 3
#: The label column of the workspace summary block.
FIELD = 18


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


def _stamp(value, *, date=True):
    """``28 Dec 12:10Z`` (or ``12:10Z``): a plain instant, never a microsecond one."""
    at = _instant(value)
    if at is None:
        return DASH
    return at.strftime('%d %b %H:%MZ' if date else '%H:%MZ')


def _value(value, partial=False):
    """A count: ``–`` when unread, ``≥N`` when a lower bound, ``N`` otherwise."""
    if value is None:
        return DASH
    return f'\u2265{value}' if partial else str(value)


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


def _plural(count, word):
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


# --- the seeks and the facts both dense views share ----------------------------------

def _ask_lines(doc, viewer, full):
    asks = list(doc.get('asks') or ())
    needs = [ask for ask in asks if viewer in (ask.get('owners') or ())]
    waits = [ask for ask in asks if viewer not in (ask.get('owners') or ())]
    unread = _unread(doc)
    if needs:
        lines = [f'NEEDS YOU  {_plural(len(needs), "ask")}' + (f' \u00b7 {unread}' if unread else '')]
    else:
        lines = [f'NEEDS YOU  {unread or "nothing"}']
    shown = needs if full else needs[:ASK_LIMIT]
    for ask in shown:
        lines.append('  ' + _ask_text(ask))
    if len(needs) > len(shown):
        lines.append(f'  +{len(needs) - len(shown)} more (--full)')
    lines.append(_waiting_line(waits, viewer, full, unread))
    return lines


def _unread(doc) -> str:
    """Empty when every board was read, so that no ask can be read as no ask."""
    count = doc.get('boards_unread', 0)
    if count == 0:
        return ''
    return f'unread ({_plural(count, "board")})' if count else 'unread (no board read)'


def _ask_text(ask):
    subject = ask.get('subject') or ''
    action = ask.get('action') or ''
    return _clip(f'{_short_ref(ask.get("ref"))}  {subject} · {age_text(ask.get("age_s"))}'
                 f'  \u2192  {action}', WIDTH - 2)


def _waiting_line(waits, viewer, full, unread):
    owed = Counter()
    for ask in waits:
        for owner in sorted(set(ask.get('owners') or ())):
            if owner != viewer:
                owed[owner] += 1
    if not owed:
        return f'WAITING ON  {unread or "nothing owed by other roles"}'
    ranked = sorted(owed.items(), key=lambda item: (-item[1], item[0]))
    shown = ranked if full else ranked[:ROLE_LIMIT]
    body = ' · '.join(f'{role} {count}' for role, count in shown)
    if len(ranked) > len(shown):
        body += f'   · +{len(ranked) - len(shown)} roles (--full)'
    return _clip(f'WAITING ON  {body}')


def _landed_lines(doc, full):
    """Recent merges: ``HH:MM  #num  card  title``, oldest folded into one count."""
    changes = list(doc.get('changes') or ())
    widest = (_windows(doc) or (DASH,))[-1]
    lines = [f'LANDED  {_plural(len(changes), "merge")} in {widest}']
    shown = changes if full else changes[:LANDED_LIMIT]
    for row in shown:
        lines.append('  ' + _merge_text(row))
    if len(changes) > len(shown):
        lines.append(f'  +{len(changes) - len(shown)} more in {widest}')
    return lines


def _merge_text(row):
    at = _stamp(row.get('at'), date=False)
    number = f'#{row["pr_number"]}' if row.get('pr_number') else _short_ref(row.get('id'))
    return _clip(f'{at}  {number:<7} {_card_name(row.get("scope")):<14}'
                 f' {row.get("title") or ""}', WIDTH - 2)


def _gap_lines(doc, full):
    """What could not be read, in plain words: ``--full`` lists every gap."""
    gaps = list(doc.get('gaps') or ())
    if not gaps:
        return []
    if full:
        return ['GAPS'] + [f'  - {_clip(gap)}' for gap in gaps]
    body = ' · '.join(_short_gap(gap) for gap in gaps[:2])
    more = f' · +{len(gaps) - 2} more (--full)' if len(gaps) > 2 else ''
    return [_clip(f'GAPS  {len(gaps)} unread · {body}{more}')]


def _short_gap(gap):
    """A gap's leading clause: plain words, never the whole paragraph."""
    return str(gap).split(':')[0].strip()


# --- what is being done, and the line budget ----------------------------------------

def _entries(lines, priority=_KEEP, kind='', head=1):
    """``lines`` as budget entries; the first ``head`` are never folded."""
    return [(_KEEP if index < head else priority, line, kind) for index, line in enumerate(lines)]


def _fit(entries, full):
    """The lines of ``entries`` within :data:`HEIGHT`, saying what was folded."""
    if full or len(entries) <= HEIGHT:
        return [line for _, line, _ in entries]
    foldable = sorted((index for index, entry in enumerate(entries) if entry[0] != _KEEP),
                      key=lambda index: (-entries[index][0], -index))
    folded = set(foldable[:len(entries) - HEIGHT + 1])
    counts = Counter(entries[index][2] for index in sorted(folded))
    lines = [entry[1] for index, entry in enumerate(entries) if index not in folded]
    lines.append('FOLDED  ' + ' \u00b7 '.join(_plural(n, f'{kind} line'.lstrip()) for kind, n in counts.items())
                 + ' (--full)')
    return lines


class _Actions:
    """The document's interventions, each printed once, where it is most use."""

    def __init__(self, doc, full):
        self.full = full
        self.rows = {row['id']: row for row in doc.get('interventions') or ()}
        self.printed = set()
        # Ones naming a listed block or stale wait exactly print there, not under its scope's row.
        blocks = {b.get('receipt') for b in doc.get('blockers') or () if not b.get('resolved')} - {None, ''}
        waits = {(w.get('ref'), w.get('scope')) for w in doc.get('stale_waits') or ()}
        self.elsewhere = {iid for iid, item in self.rows.items() if item['ref'] in blocks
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
        priority = _URGENT if bubbled or intervention_urgency(item) <= 2 else _ACTION
        return [(priority, _clip(f'{indent}\u21b3 {text}'), 'action')]

    def under(self, row, indent):
        """What prints under one summary or child row."""
        entries = []
        if row.get('action') in (NO_ACTION, ACTION_UNKNOWN):
            priority = _ACTION if row['action'] == NO_ACTION else _URGENT
            entries.append((priority, f'{indent}\u21b3 {row["action"]}', 'action'))
        scope = row.get('scope')
        for iid in row.get('action_ids') or ():
            if iid not in self.elsewhere or scope not in self.rows.get(iid, {}).get('on_scopes', (scope,)):
                entries.extend(self.line(iid, indent, scope))
        return entries

    def about(self, matches, indent):
        """What prints under a block, wait, pull request or card: ``(entries, any recorded)``."""
        found = [iid for iid, item in self.rows.items() if matches(item)]
        return [entry for iid in found for entry in self.line(iid, indent)], bool(found)

    def about_stall(self, matches, indent):
        entries, recorded = self.about(matches, indent)
        if recorded:
            return entries
        priority = _ACTION if self.missing == NO_ACTION else _URGENT
        return [(priority, f'{indent}\u21b3 {self.missing}', 'action')]


# --- workspace / release / unplaced -------------------------------------------------

def _workspace_view(doc, *, full, viewer):
    actions = _Actions(doc, full)
    entries = _entries([_workspace_header(doc), *_summary_block(doc)], head=9)
    entries.extend(actions.under(doc.get('summary') or {}, '  '))
    entries.extend(_entries(_ask_lines(doc, viewer, full), _ASK, 'ask'))
    entries.extend(_rollup_entries(doc, full, actions))
    entries.extend(_blocked_entries(doc, full, actions))
    entries.extend(_stale_entries(doc, actions))
    entries.extend(_entries(_landed_lines(doc, full), _DETAIL, 'merge'))
    entries.extend(_entries(_gap_lines(doc, full), head=1 if not full else len(doc.get('gaps') or ()) + 1))
    return _finish(_fit(entries, full))


def _workspace_header(doc):
    summary = doc.get('summary') or {}
    parts = [str(doc.get('scope') or ''), str(summary.get('state') or 'UNKNOWN').upper(),
             f'as of {_stamp(doc.get("generated_at"))}']
    if doc.get('elapsed_s') is not None:
        parts.append(f'read in {round(doc["elapsed_s"])}s')
    if _windows(doc):
        parts.append(' / '.join(_windows(doc)))
    return _clip(' · '.join(parts))


def _summary_block(doc):
    summary = doc.get('summary') or {}
    widest = summary.get('windows')[-1] if summary.get('windows') else {}
    lines = [_field('Merged product', _cells(_series(summary, 'merged_product'))
                    + f"   records {' / '.join(_series(summary, 'merged_records'))}"
                    + _split_text(summary))]
    partial = bool(widest.get('partial'))
    lines.append(_field('Cards started', _cells(_series(summary, 'cards_started'))
                        + f'   in progress {_value(summary.get("in_progress_cards"))}'
                          f' · landed {_value(widest.get("cards_landed"), partial)}'
                          f' · ticked {_value(widest.get("cards_ticked"), partial)}'))
    lines.append(_field('Review verdicts',
                        f"ACCEPT {' / '.join(_series(summary, 'verdicts_accept'))}"
                        f" · HOLD {' / '.join(_series(summary, 'verdicts_hold'))}"))
    lines.append(_field('Wakes', _cells([_value(counts.get('wakes'), bool(counts.get('partial')))
                                         for counts in summary.get('windows') or ()])))
    lines.append(_field('Open PRs now', _open_summary(doc)))
    return lines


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
    stale = sum(1 for _, age in ages if age > 86400)
    if stale:
        parts.append(f'stale backlog {stale}')
    if ages:
        row, age = max(ages, key=lambda item: item[1])
        parts.append(f'oldest #{row.get("pr_number")} {age_text(age)}')
    return ' · '.join(parts)


def _rollup_entries(doc, full, actions):
    """The release/lane rollup: active rows first, quiet scopes folded."""
    children = list(doc.get('children') or ())
    groups = OrderedDict()
    for row in children:
        if row.get('kind') == 'lane':
            groups.setdefault(str(row.get('parent') or 'no lane'), []).append(row)
    projects = [row for row in children
                if row.get('kind') in ('project', 'unplaced')]
    entries = [(_KEEP, 'RELEASE / LANE', '')]
    for release, rows in groups.items():
        entries.extend(_group_entries(doc, release, rows, full, actions))
    if projects:
        entries.extend(_group_entries(doc, 'no lane', projects, full, actions))
    return entries


def _group_entries(doc, label, rows, full, actions):
    active = [row for row in rows if row.get('active', True)]
    quiet = [row for row in rows if not row.get('active', True)]
    if not active:
        return [(_DETAIL, _clip(f'{label}   {_plural(len(quiet), "quiet scope")} (--full)'), 'quiet-scope')]
    entries = []
    for row in active:
        under = actions.under(row, '      ')
        # A row is never folded before what is printed under it.
        priority = min([_ROW, *(entry[0] for entry in under)])
        entries.append((priority, _row_line(row), 'row'))
        if row.get('landed_for_others'):
            others = ' '.join(_short_ref(ref) for ref in row['landed_for_others'])
            entries.append((_DETAIL, _clip(f'      landed for others: {others}'), 'landed-for-others'))
        entries.extend((_DETAIL, line, 'card') for line in _card_lines(doc, row, full, indent='      '))
        entries.extend(under)
    header = (min(entry[0] for entry in entries if entry[2] == 'row'),
              _clip(_group_header(label, active)), 'release')
    if quiet:
        if full:
            entries.extend((_DETAIL, _row_line(row), 'row') for row in quiet)
        else:
            entries.append((_DETAIL, f'  +{_plural(len(quiet), "quiet scope")} (--full)', 'quiet-scope'))
    return [header, *entries]


def _group_header(label, rows):
    """A release's own rollup: its lanes' merges per window, plus open pull requests."""
    spans = _windows_of(rows)
    merged = [sum(int((row.get('windows') or ())[index].get('merged_product') or 0)
                  for row in rows if index < len(row.get('windows') or ()))
              for index in range(len(spans))]
    open_prs = sum(int(row.get('open_prs') or 0) for row in rows)
    wip = sum(int(row.get('in_progress_cards') or 0) for row in rows)
    return f'{label:<34}{_cells(merged, 4)}   open {open_prs}   wip {wip}'


def _windows_of(rows):
    for row in rows:
        if row.get('windows'):
            return row['windows']
    return ()


def _row_line(row, indent='  '):
    merged = _cells(_series(row, 'merged_product'), 4) or DASH
    return _clip(f'{indent}{str(row.get("state") or "?"):<9} {str(row.get("scope") or ""):<36}'
                 f' {merged}  {_value(row.get("in_progress_cards")):>3}'
                 f' {_value(row.get("open_prs")):>4} {_value(row.get("wakes")):>5}'
                 f'  {age_text(row.get("last_heard_s"))}')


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
        evidence = points[card_id][-1].get('evidence', '') if points.get(card_id) else ''
        lines.append(_clip(f'{indent}{_card_name(card_id):<14} {str(card.get("state") or "?"):<12}'
                           f' {evidence}'))
    return lines


# --- lane ----------------------------------------------------------------------------

def _lane_view(doc, *, full, viewer):
    summary = doc.get('summary') or {}
    actions = _Actions(doc, full)
    entries = _entries([
        _lane_header(doc),
        _field('Merged', _cells(_series(summary, 'merged_product'))
               + f"   records {' / '.join(_series(summary, 'merged_records'))}"),
        _field('Wakes', _cells([_value(counts.get('wakes'), bool(counts.get('partial')))
                                for counts in summary.get('windows') or ()])
               + f'   last heard {age_text(summary.get("last_heard_s"))}'
                 f'   WIP {_value(summary.get("in_progress_cards"))}')], head=3)
    entries.extend(actions.under(summary, '  '))
    entries.extend(_entries(_ask_lines(doc, viewer, full), _ASK, 'ask'))
    entries.extend(_project_entries(doc, full, actions))
    entries.extend(_entries(_landed_lines(doc, full), _DETAIL, 'merge'))
    entries.extend(_open_entries(doc, full, actions))
    entries.extend(_blocked_entries(doc, full, actions))
    entries.extend(_stale_entries(doc, actions))
    entries.extend(_entries(_gap_lines(doc, full), head=1 if not full else len(doc.get('gaps') or ()) + 1))
    return _finish(_fit(entries, full))


def _lane_header(doc):
    summary = doc.get('summary') or {}
    return _clip(f'{doc.get("scope")} · {str(summary.get("state") or "UNKNOWN").upper()}'
                 f' · {summary.get("parent") or "no release"}'
                 f' · as of {_stamp(doc.get("generated_at"), date=False)}')


def _project_entries(doc, full, actions):
    rows = [row for row in doc.get('children') or () if row.get('kind') == 'project']
    entries = [(_KEEP, 'PROJECT', '')]
    if not rows:
        return entries + [(_KEEP, '  nothing', '')]
    active = [row for row in rows if row.get('active', True)]
    for row in (rows if full else active):
        under = actions.under(row, '      ')
        entries.append((min([_ROW, *(entry[0] for entry in under)]), _project_row(doc, row), 'row'))
        entries.extend(under)
    if len(rows) > len(active) and not full:
        entries.append((_DETAIL, f'  +{_plural(len(rows) - len(active), "quiet scope")} (--full)',
                        'quiet-scope'))
    return entries


def _project_row(doc, row):
    """``STARTED``/``WIP``/``MERGED``/``OPEN``/``VERDICTS``; borrowed rows say so."""
    widest = row.get('windows')[-1] if row.get('windows') else {}
    label = str(row.get('scope') or '').removeprefix('project:')
    if row.get('parent') and row.get('parent') != doc.get('scope'):
        label += ' (for others)'
    return _clip(f'  {label:<23} started {_compact(_series(row, "cards_started"))}'
                 f'   wip {_value(row.get("in_progress_cards"))}'
                 f'   merged {_compact(_series(row, "merged_product"))}'
                 f'   open {_value(row.get("open_prs"))}'
                 f'   ACCEPT {widest.get("verdicts_accept", 0)}'
                 f' · HOLD {widest.get("verdicts_hold", 0)}')


def _open_entries(doc, full, actions):
    rows = list(doc.get('open_prs') or ())
    if not rows:
        return [(_KEEP, 'OPEN  none', '')]
    entries = [(_KEEP, f'OPEN  {_plural(len(rows), "pull request")}', '')]
    shown = rows if full else rows[:LANDED_LIMIT]
    for row in shown:
        age = age_text(_elapsed(doc.get('generated_at'), row.get('at')))
        flags = ' draft' if row.get('draft') else ''
        entries.append((_ROW, _clip(f'  {_short_ref(row.get("id"))}  {age:<7}{flags}'
                                    f'  {row.get("note") or "waiting"}', WIDTH - 2), 'pull request'))
        under, _ = actions.about(lambda item: row.get('id') == item['ref'] or any(
            p['kind'] == 'pr' and p['target'] == row.get('id') for p in item['proofs']), '    ')
        entries.extend(under)
    if len(rows) > len(shown):
        entries.append((_DETAIL, f'  +{len(rows) - len(shown)} more (--full)', ''))
    return entries


def _blocked_entries(doc, full, actions):
    rows = list(doc.get('blockers') or ())
    if not rows:
        return []
    open_rows = [row for row in rows if not row.get('resolved')]
    resolved = len(rows) - len(open_rows)
    if not open_rows and not full:
        return [(_DETAIL, f'BLOCKED  none open   ({resolved} resolved)', '')]
    entries = [(_KEEP, f'BLOCKED  {_plural(len(open_rows), "open block")}'
                       + (f'   ({resolved} resolved)' if resolved else ''), '')]
    for row in (rows if full else open_rows):
        mark = '  [resolved]' if row.get('resolved') else ''
        line = _clip(f'  {_short_ref(row.get("ref"))}  {row.get("scope") or "-"}'
                     f'  {row.get("summary")}{mark}', WIDTH - 2)
        receipt = row.get('receipt')
        under = [] if row.get('resolved') else actions.about_stall(
            lambda item: bool(receipt) and item['ref'] == receipt, '    ')
        entries.append((min([_ROW, *(entry[0] for entry in under)]), line, 'block'))
        entries.extend(under)
    return entries


# --- project / task ------------------------------------------------------------------

def _project_view(doc, *, full, viewer):
    summary = doc.get('summary') or {}
    widest = (_windows(doc) or (DASH,))[-1]
    counts = summary.get('windows')[-1] if summary.get('windows') else {}
    state = str(summary.get('state') or 'UNKNOWN').upper()
    head = f'{doc.get("scope")} · {state} ({widest}) · {summary.get("parent") or "no lane"}'
    blocked = sum(1 for row in doc.get('blockers') or () if not row.get('resolved'))
    lines = [_clip(head)]
    lines.append(f'Merged {widest}: {counts.get("merged_product", 0)} product'
                 f' · {counts.get("merged_records", 0)} records'
                 f'   In progress {_value(summary.get("in_progress_cards"))}'
                 f'   Open PRs {_value(summary.get("open_prs"))}'
                 f'   Blockers {blocked}')
    actions = _Actions(doc, full)
    cards = list(doc.get('cards') or ())
    watched = {s for item in actions.rows.values() for s in item['on_scopes']}
    shown = cards if full else [card for card in cards
                                if card.get('state') != 'landed' or card.get('id') in watched] or cards
    # What concerns one card prints under it; the rest sits under the head.
    ids = {card.get('id') for card in shown}
    elsewhere = {**summary, 'action_ids': [
        iid for iid in summary.get('action_ids') or ()
        if not set(actions.rows.get(iid, {}).get('on_scopes') or ()) <= ids]}
    lines.extend(line for _, line, _ in actions.under(elsewhere, '  '))
    lines.extend(_ask_lines(doc, viewer, full))
    lines.extend(_checkpoint_table(doc, shown, actions))
    lines.extend(line for _, line, _ in _stale_entries(doc, actions))
    lines.extend(_landed_lines(doc, full))
    lines.extend(line for _, line, _ in _blocked_entries(doc, full, actions))
    lines.extend(_gap_lines(doc, full))
    return _finish(lines)


def _checkpoint_table(doc, shown, actions):
    cards = list(doc.get('cards') or ())
    lines = ['CARD / STATE / EVIDENCE']
    if not cards:
        return lines + [f'  nothing read   Ticked {UNKNOWN}']
    latest = _evidence(doc)
    for card in shown:
        point = (latest.get(card.get('id')) or [{}])[-1]
        verdict = f'  {point["verdict"]}' if point.get('verdict') else ''
        lines.append(_clip(f'  {_card_name(card.get("id")):<14} {str(card.get("state") or "?"):<12}'
                           f' {point.get("evidence") or DASH}{verdict}'))
        under, _ = actions.about(lambda item: card.get('id') in item['on_scopes'], '    ')
        lines.extend(line for _, line, _ in under)
    if len(cards) > len(shown):
        lines.append(f'  +{len(cards) - len(shown)} landed (--full)')
    lines.append(f'Ticked {_ticked(doc)}')
    return lines


def _ticked(doc):
    cards = list(doc.get('cards') or ())
    if not cards or all(card.get('ticked') is None for card in cards):
        return UNKNOWN
    return f'{sum(1 for card in cards if card.get("ticked"))}/{len(cards)}'


def _stale_entries(doc, actions):
    """Authored waits on pull requests that have since merged."""
    entries = []
    for wait in doc.get('stale_waits') or ():
        scope = str(wait.get('scope') or '')
        prefix = '' if scope == doc.get('scope') else f'{scope} '
        source = str(wait.get('source') or '')
        name = source.rpartition('/')[2] or source or 'the record'
        line = _clip(f'STALE WAIT  {prefix}{name} still waits on'
                     f' {_short_ref(wait.get("ref"))},'
                     f' merged {_stamp(wait.get("merged_at"))} \u2192 update record')
        under = actions.about_stall(
            lambda item: item['ref'] == wait.get('ref') and scope in item['on_scopes'], '    ')
        entries.append((min([_ROW, *(entry[0] for entry in under)]), line, 'stale wait'))
        entries.extend(under)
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
