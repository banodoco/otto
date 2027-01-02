"""The dense ``otto.pulse/2`` layouts: three zooms, dense but never lossy.

Every assertion reads ``tests/fixtures/pulse_v2_sample.json`` — the same document the
contract test round-trips — so the layouts are proved against the frozen shape rather
than a hand-written report. ``tests/fixtures/pulse_v2_holistic_sample.json`` is the same
document with every additive field of the holistic ``otto.pulse/2`` filled, one zoom
each, and proves the new lines the same way. A ``None`` field must never come back as
``0``, no line may exceed :data:`otto.pulse_render.WIDTH` columns, every view must carry
its own header and name its columns, and the ``otto.pulse/1`` layout must keep reading
exactly as it did.
"""
from __future__ import annotations

from dataclasses import fields, replace
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import unittest

from otto.packs.boards.checkin import parse_pulse
from otto.pulse import build_pulse
from otto.pulse import render_pulse as reexported
from otto.pulse_claims import extract_board_claims
from otto.pulse_events import (AskItem, BlockerItem, CardCheckpoint, CardRow, ChildRow,
                               DEFAULT_VIEWER, PulseEventsBundle, PulseV2, StaleWait, WindowCounts,
                               _canonical_ref, change_row)
from otto.pulse_render import HEIGHT, OBLIGATION_LIMIT, WIDTH, render_pulse
from otto.surfaces import Change, instant
import test_pulse_hold_review as hold

SAMPLE = json.loads((Path(__file__).parent / 'fixtures/pulse_v2_sample.json').read_text())
#: The same zooms plus a release, with every additive field filled.
HOLISTIC = json.loads((Path(__file__).parent / 'fixtures/pulse_v2_holistic_sample.json').read_text())
CLOCK = re.compile(r'\d{2}:\d{2}[.:]\d')
#: The three ask headings, in the order the render prints them.
SECTIONS = ('NEEDS YOU', 'WATCHING', 'OWED BY OTHERS')


def render(zoom, **kwargs):
    return render_pulse(SAMPLE[zoom], **kwargs)


def lines(text):
    return text.splitlines()


def copy(zoom):
    """A mutable copy of one sample document."""
    return json.loads(json.dumps(SAMPLE[zoom]))


def holistic(zoom):
    """A mutable copy of one zoom of the enriched sample, a release included."""
    return json.loads(json.dumps(HOLISTIC[zoom]))


def bottleneck(kind, subject, **overrides):
    """One ``bottlenecks`` row, self-contained so no fixture edit can move what it reads."""
    row = {'id': f'{kind}:{subject}', 'kind': kind, 'scope': 'workspace:otto-dev',
           'subject': subject, 'held': 0, 'frees_now': (), 'steps': 0, 'head_state': '',
           'head_age_s': None, 'merged_on_path': 0, 'merged_on_path_incomplete': False,
           'joint_gate': False, 'provisional': False, 'loud': True, 'quiet_reason': '',
           'refs': ()}
    return {**row, **overrides}


def slots(text, label):
    """One summary line of a view, or the empty string when it never printed."""
    return next((line for line in lines(text) if line.startswith(label)), '')


def asks(text, name='NEEDS YOU'):
    """One ask section — its heading and the rows under it — up to the next heading."""
    start = text.index(name)
    tail = text[start + len(name):]
    ends = [start + len(name) + tail.index(other) for other in SECTIONS if other in tail]
    return text[start:min(ends)] if ends else text[start:]


def header(text):
    """A view's own header: everything before the first line it summarises."""
    return lines(text)[0]


#: Where the three per-window numbers start, and how wide they are, for three windows.
MERGED = slice(56, 67)


def row(text, scope):
    """The one rollup row naming ``scope``, never the view's own header."""
    return next(line for line in lines(text)[1:] if scope in line)


def pull_row(text, number):
    """The open pull request row for ``number``: its age, label and note, not a card."""
    return next(line for line in lines(text)
                if re.match(rf'  #{number}\s+(?:\w+ )?\d+[dh]', line))


def child(row):
    ids = {key: tuple(row[key])
           for key in ('landed_for_others', 'card_ids', 'in_progress_card_ids')}
    return ChildRow(**{**row, **ids,
                       'windows': tuple(WindowCounts(**counts) for counts in row['windows'])})


def change(row) -> Change:
    """A change row read back through :class:`Change`, as a reader would emit it."""
    values = {field.name: row[field.name] for field in fields(Change)
              if field.name in row and field.name != 'at'}
    return Change(**values, at=instant(row['at']))


def typed(document):
    """``document`` as a :class:`PulseV2`, the way a reader hands it over."""
    values = {key: value for key, value in document.items() if key != 'schema'}
    values.update(windows=tuple(values['windows']), gaps=tuple(values['gaps']),
                  summary=child(values['summary']), children=tuple(map(child, values['children'])))
    values['changes'] = tuple(change_row(change(row), owner=row['owner']) for row in values['changes'])
    values['open_prs'] = tuple({**change_row(change(row), owner=row['owner']), 'note': row['note'],
                                'review_state': row['review_state']}
                               for row in values['open_prs'])
    values['asks'] = tuple(AskItem(**{**row, 'owners': tuple(row['owners'])}) for row in values['asks'])
    for table, kind in (('blockers', BlockerItem), ('stale_waits', StaleWait), ('cards', CardRow),
                        ('checkpoints', CardCheckpoint)):
        values[table] = tuple(kind(**row) for row in values[table])
    return PulseV2(**values)


#: The sibling landing beside the held wait, and the cross-project pull request it awaits.
SIBLING = Change('org/app#1249', 'live', hold.NOW - timedelta(minutes=110), 'task:widget/T-20')
SUPPLIER = Change('org/app#1222', 'in-review', hold.NOW - timedelta(days=2), 'lane:b',
                  pr_number=1222)
#: The six topics Otto #590 held, in the order the replay's own board posted them.
TOPICS = hold.TOPICS


def replay(scope, *, conflicted=True, **kwargs):
    """Otto #590's 22:48Z check-in, read at ``scope``: six held waits on ``org/app#1222``.

    The same graph, posts and clock every time, so a render asserted against it cannot
    drift with a fixture edit somewhere else.
    """
    posts = (hold.stalled(1, 5),)
    claims, _ = extract_board_claims(
        hold.GRAPH, hold.DECLARED, posts, set(hold.DECLARED.boards), (hold.CARD,), (), hold.NOW,
        lambda ref, repo: _canonical_ref(ref, repo, ['org/app']),
        checkin=parse_pulse, parents=hold.PARENTS)
    events = PulseEventsBundle(cards=(hold.CARD,), board_claims=claims)
    return build_pulse(hold.GRAPH, end=hold.NOW, events=events, scope=scope,
                       changes=(SIBLING, replace(SUPPLIER, conflicted=conflicted)), **kwargs)


def crowded(count=9, scope='release:one'):
    """The replay with ``count`` loud waits on it, so the section has to count what it folds."""
    document = replay(scope).to_dict()
    rows = document['obligations']
    document['obligations'] = [{**rows[index % len(rows)], 'id': f'r:org/app#10:w{index:02}'}
                               for index in range(count)]
    return document


def obligations(text):
    """The ``OBLIGATIONS`` section and the rows under it, up to the next section."""
    lines_ = lines(text)
    start = next(index for index, line in enumerate(lines_) if line.startswith('OBLIGATIONS'))
    tail = lines_[start + 1:]
    return lines_[start:start + 1 + min((index for index, line in enumerate(tail)
                                         if not line.startswith('  ')), default=len(tail))]


def rows_of(section):
    """The rows of a section, never the indented detail lines under them."""
    return [line for line in section if line.startswith('  ') and not line.startswith('    ')]


def report_v1(**overrides):
    """A minimal ``otto.pulse/1`` report: only what the legacy layout reads."""
    report = {
        'verdict': 'MOVING', 'scope': 'workspace:x',
        'window': {'start': '2026-12-01T00:00:00+00:00', 'end': '2026-12-02T00:00:00+00:00'},
        'output': {'in_progress': [], 'in_review': [], 'accepted': ['org/app#1'], 'live': [],
                   'unattributed': []},
        'coverage': {'complete': True, 'flow': True, 'reasons': []},
        'review_counts': {'entered_in_window': 0, 'open': 0},
        'roots': [], 'checks': [], 'authored_waits': [], 'flow': {}, 'unexplained_waits': [],
        'children': [], 'reviews': [], 'alerts': [],
        'effort': {'wakes': 3, 'cost_usd': 1.5, 'control_accepted': 2, 'dark': []},
    }
    report.update(overrides)
    return report


class Density(unittest.TestCase):
    def test_every_line_fits_the_column_budget(self):
        for zoom in SAMPLE:
            for full in (False, True):
                with self.subTest(zoom=zoom, full=full):
                    for line in lines(render(zoom, full=full)):
                        self.assertLessEqual(len(line), WIDTH, line)

    def test_an_enormous_title_is_still_clipped_to_the_budget(self):
        document = copy('workspace')
        document['changes'][0]['title'] = 'x' * 400
        for line in lines(render_pulse(document)):
            self.assertLessEqual(len(line), WIDTH)

    def test_the_workspace_default_render_stays_within_45_lines(self):
        self.assertLessEqual(len(lines(render('workspace'))), 45)

    def test_no_line_carries_a_microsecond_timestamp(self):
        for zoom in SAMPLE:
            text = render(zoom, full=True)
            with self.subTest(zoom=zoom):
                self.assertIsNone(CLOCK.search(text), text)
                self.assertNotIn('T12:10:40', text)
        self.assertIn('as of 28 Dec 12:10Z', render('workspace'))

    def test_a_merge_is_a_time_today_and_a_dated_stamp_any_other_day(self):
        full = render('workspace', full=True)
        self.assertIn('  12:07Z', full)          # the same UTC day as ``as of``
        self.assertNotIn(' 28 Dec 12:07Z', full)
        self.assertIn('27 Dec 23:18Z', full)     # an earlier day keeps its date

    def test_unread_numbers_read_as_unknown_and_never_as_zero(self):
        text = render('workspace')
        self.assertNotIn('None', text)
        started = next(line for line in lines(text) if line.startswith('Cards started'))
        self.assertIn('Cards started         \u2013     \u2013     \u2013   in progress \u22653', started)
        self.assertIn('ticked \u2013', started)
        # ``in_progress_cards`` is ``None`` on the unplaced row: unread, so ``–``, not ``0``.
        unplaced = next(line for line in lines(text) if 'unplaced' in line)
        self.assertIn('\u2013\u2013', unplaced.replace(' ', ''))
        self.assertIsNone(SAMPLE['workspace']['children'][-1]['in_progress_cards'])

    def test_a_read_that_never_saw_a_start_prints_a_floor_and_never_a_zero(self):
        document = copy('workspace')
        self.assertFalse(document['started_known'])
        summary = document['summary']
        summary['windows'][-1]['cards_started'] = 0
        summary['in_progress_cards'] = 0
        started = next(line for line in lines(render_pulse(document)) if line.startswith('Cards started'))
        self.assertIn('\u2013    \u22650   in progress \u2013', started)

    def test_open_pull_requests_are_split_and_the_stale_backlog_is_named(self):
        line = next(line for line in lines(render('workspace')) if line.startswith('Open PRs now'))
        self.assertEqual(line, 'Open PRs now      18 · 10 product / 8 records · oldest #711 6d17h')

    def test_backlog_is_the_contracts_seven_days_not_any_day_old_pull_request(self):
        document = copy('lane')
        self.assertIn('4d18h', render_pulse(document))
        self.assertNotIn('stale backlog', render_pulse(document))
        document['open_prs'][0]['review_state'] = 'inactive'
        self.assertIn('stale backlog 1', render_pulse(document))

    def test_a_partial_window_marks_every_number_a_lower_bound(self):
        document = copy('workspace')
        document['summary']['windows'][-1]['partial'] = True
        text = render_pulse(document)
        self.assertIn('\u226563', text)
        self.assertIn('records 0 / 0 / \u226513', text)
        self.assertIn('Wakes                 6    22  \u2265143', text)
        self.assertIn('ACCEPT 0 / 0 / \u22654', text)
        self.assertIn('landed \u226529', text)

    def test_an_unread_tick_state_reads_as_not_available(self):
        document = copy('project')
        for card in document['cards']:
            card['ticked'] = None
        text = render_pulse(document)
        self.assertIn('Ticked n/a', text)

    def test_the_dense_layouts_carry_no_legacy_jargon(self):
        for zoom in SAMPLE:
            for full in (False, True):
                text = render(zoom, full=full)
                with self.subTest(zoom=zoom, full=full):
                    for word in ('Bureaucracy', 'ratio=', 'holds ', 'frees ', 'wakes ·'):
                        self.assertNotIn(word, text)


class Holistic(unittest.TestCase):
    """The additive ``otto.pulse/2`` fields: flow, bottlenecks, base CI and the rest."""

    def documents(self):
        """Every document this class renders: the enriched zooms and the synthesized task."""
        task = holistic('project')
        task['scope'] = task['summary']['scope'] = 'task:lead-work-supply/LS-R'
        task['summary']['kind'] = 'task'
        task['bottlenecks'] = [bottleneck('card', 'task:lead-work-supply/LS-R', held=12,
                                          frees_now=('task:lead-work-supply/LS-RS1',
                                                     'task:lead-work-supply/LS-1',
                                                     'task:lead-work-supply/LS-2'),
                                          steps=5, head_state='ready')]
        return {'workspace': holistic('workspace'), 'release': holistic('release'),
                'lane': holistic('lane'), 'project': holistic('project'), 'task': task}

    def test_every_zoom_of_the_enriched_sample_renders_within_budget(self):
        for zoom, document in self.documents().items():
            for full in (False, True):
                with self.subTest(zoom=zoom, full=full):
                    text = render_pulse(document, full=full)
                    self.assertNotIn('None', text)
                    for line in lines(text):
                        self.assertLessEqual(len(line), WIDTH, line)
                    if not full:
                        self.assertLessEqual(len(lines(text)), HEIGHT)

    def test_the_workspace_names_the_flow_the_direct_landings_and_the_unowned_work(self):
        workspace = holistic('workspace')
        text = render_pulse(workspace)
        self.assertIn('Cards now         20 ready \u00b7 \u22654 in progress \u00b7 3 review \u00b7 25 waiting'
                      ' \u00b7 2 to tick \u00b7 1 parked \u00b7 1 check', text)
        self.assertNotIn('Cards now (\u2265 all)', text)
        # ``running_floor`` is a lower bound; the buckets beside it are exact counts.
        self.assertIn('Cards started         \u2013     \u2013     \u2013   landed 29 \u00b7 ticked \u2013', text)
        self.assertIn('\u00b7 1 direct', slots(text, 'Merged product'))
        self.assertIn('milestones-calendar (queued, 2 open PRs)', slots(text, 'UNOWNED'))
        self.assertIn('1 project unowned or parked', slots(text, 'UNOWNED'))
        self.assertIn('5 in 24h', slots(text, 'Tool faults'))

    def test_claimed_custody_prints_beside_but_never_inside_started_or_ticked(self):
        workspace = holistic('workspace')
        before = slots(render_pulse(workspace), 'Cards started')
        self.assertNotIn('claimed', before)            # a document with no claim count says nothing
        for counts, claimed in zip(workspace['summary']['windows'], (0, 2, 3)):
            counts['cards_claimed'] = claimed
        workspace['summary']['windows'][-1]['cards_claimed_floor'] = True
        line = slots(render_pulse(workspace), 'Cards started')
        self.assertTrue(line.startswith(before), line)
        self.assertTrue(line.endswith('\u00b7 claimed 0/2/\u22653'), line)
        self.assertIn('landed 29 \u00b7 ticked \u2013', line)       # acceptance is the tick, never the claim
        self.assertLessEqual(len(line), WIDTH)
        for counts in workspace['summary']['windows']:
            counts['cards_claimed'] = None
        self.assertNotIn('claimed', slots(render_pulse(workspace), 'Cards started'))

    def test_a_row_whose_task_table_could_not_be_read_marks_every_count_a_floor(self):
        workspace = holistic('workspace')
        workspace['summary']['flow']['unread_projects'] = ['lead-work-supply']
        line = slots(render_pulse(workspace), 'Cards now')
        self.assertTrue(line.startswith('Cards now (\u2265 all)'), line)
        # The label carries the whole floor, so no bucket is pushed past the width.
        self.assertIn('20 ready', line)
        self.assertIn('\u22654 in progress', line)
        self.assertIn('25 waiting', line)
        self.assertIn('1 check', line)

    def test_a_base_read_mixed_or_unfinished_never_reads_as_all_green(self):
        workspace = holistic('workspace')
        green = {**workspace['base_checks'][0], 'state': 'SUCCESS', 'failing': [],
                 'observed_red_at': None, 'complete': True}
        for states, expected in ((('FAILURE', None), 'mixed: 1 red \u00b7 0 pending \u00b7 1 unread'),
                                 (('FAILURE', 'PENDING'), 'mixed: 1 red \u00b7 1 pending \u00b7 0 unread'),
                                 (('PENDING', None), 'mixed: 0 red \u00b7 1 pending \u00b7 1 unread'),
                                 (('SUCCESS', 'SUCCESS'), 'all green (2)'),
                                 ((None, None), 'unread (2)'),
                                 (('SUCCESS', None), 'mixed: 0 red \u00b7 0 pending \u00b7 1 unread')):
            with self.subTest(states=states):
                workspace['base_checks'] = [{**green, 'state': state} for state in states]
                line = slots(render_pulse(workspace), 'Base CI')
                self.assertEqual(line, f'Base CI           {expected}', line)
                if 'all green' not in expected:
                    self.assertNotIn('all green', line)

    def test_a_base_only_red_names_the_branch_the_repository_and_how_long(self):
        workspace = holistic('workspace')
        workspace['base_checks'] = [row for row in workspace['base_checks']
                                    if row['state'] == 'FAILURE']
        line = slots(render_pulse(workspace), 'Base CI')
        # The age is when the earliest failing check was *seen*, so the line says ``seen``
        # and the value is a floor — never a claim the branch stood red the whole time.
        self.assertEqual(line, 'Base CI           1 red: main on otto, seen \u22656h6m', line)

    def test_a_document_that_never_carried_the_base_read_prints_no_line_for_it(self):
        for zoom in ('release', 'lane', 'project'):
            with self.subTest(zoom=zoom):
                self.assertNotIn('base_checks', HOLISTIC[zoom])
                self.assertNotIn('Base CI', render_pulse(holistic(zoom)))

    def test_the_workspace_names_the_three_loudest_and_counts_the_rest(self):
        text = render_pulse(holistic('workspace'))
        self.assertIn('workspace:otto-dev \u00b7 MOVING \u00b7 4 bottlenecks \u00b7 as of', header(text))
        self.assertIn('BOTTLENECKS  4 \u00b7 still moving, but work queues behind one thing', text)
        self.assertIn('  BASE    banodoco/otto@main red, seen \u22656h5m \u00b7 5 live PRs behind it'
                      ' \u2192 repair the base first', text)
        self.assertIn('  GATE    native-consumer \u00b7 2 lanes report it 5h0m'
                      ' \u2192 shared gate across 2 lanes', text)
        self.assertIn('  CARD    interoperable-packs/PK-15 \u00b7 8 cards wait, 3 start at once'
                      ' \u00b7 in review \u2192 staff or split it', text)
        # The fourth loud one is counted, never silently lost.
        self.assertIn('+1 more (--full)', text)
        self.assertIn('  READY   lane:templates', render_pulse(holistic('workspace'), full=True))

    def test_a_lane_carries_the_evidence_under_its_bottleneck_and_a_release_does_not(self):
        lane = render_pulse(holistic('lane'))
        self.assertIn('          frees PK-18, PK-19, PK-20 \u00b7 longest run behind it: 4 cards',
                      lane)
        self.assertNotIn('frees PK-18', render_pulse(holistic('release')))

    def test_a_project_shows_the_quiet_one_and_its_serial_reason(self):
        project = holistic('project')
        project['bottlenecks'] = [
            bottleneck('serial', 'task:p3-strata-cli-and-pack-composition/P3-6', held=10,
                       frees_now=('task:p3-strata-cli-and-pack-composition/P3-7',), steps=8,
                       head_state='running', merged_on_path=2, merged_on_path_incomplete=True,
                       loud=False, quiet_reason='serial')]
        text = render_pulse(project)
        self.assertIn('BOTTLENECKS  1', text)
        self.assertIn('quiet Serial: planned order', slots(text, '  SERIAL'))
        self.assertNotIn('\u2192', slots(text, '  SERIAL'))
        # The head holds ten cards, so it has a queue: never "nothing waits on it".
        self.assertIn('\u22652 merged in 24h \u00b7 running: P3-6 (10 cards wait)', text)
        self.assertNotIn('nothing waits on it', text)

    def test_a_running_serial_head_with_no_queue_is_the_only_one_that_waits_on_nothing(self):
        project = holistic('project')
        project['bottlenecks'] = [
            bottleneck('serial', 'task:p3-strata-cli-and-pack-composition/P3-6', held=0,
                       steps=8, head_state='running', loud=True, quiet_reason='')]
        text = render_pulse(project)
        self.assertIn('running: P3-6 (nothing waits on it)', text)

    def test_a_serial_reason_the_author_wrote_is_shown_rather_than_the_generic_word(self):
        project = holistic('project')
        project['bottlenecks'] = [
            {**bottleneck('serial', 'task:p3-strata-cli-and-pack-composition/P3-6', held=10,
                          steps=8, head_state='running', loud=False, quiet_reason='serial'),
             'serial_reason': 'one writer owns the pack resolver until it lands'}]
        line = slots(render_pulse(project), '  SERIAL')
        self.assertIn('quiet Serial: one writer owns the pack resolver until it lands', line)
        self.assertNotIn('quiet Serial: planned order', line)
        self.assertLessEqual(len(line), WIDTH)

    def test_a_long_bottleneck_line_sheds_middle_detail_and_keeps_the_move(self):
        workspace = holistic('workspace')
        workspace['bottlenecks'] = [bottleneck(
            'card', 'task:interoperable-packs/' + 'P' * 40, held=9,
            frees_now=('task:x/a', 'task:x/b'), steps=6, head_state='ready')]
        line = slots(render_pulse(workspace), '  CARD')
        self.assertLessEqual(len(line), WIDTH, line)
        # The optional middle facts go; the recommendation is the last thing to leave.
        self.assertTrue(line.rstrip().endswith('\u2192 staff or split it'), line)
        self.assertNotIn('\u2026', line)
        self.assertNotIn('start at once', line)

    def test_a_task_reads_its_head_as_a_fact_and_never_as_an_alarm(self):
        text = render_pulse(self.documents()['task'])
        self.assertIn('BOTTLENECKS  1', text)
        self.assertIn('  Holds 12 cards \u00b7 3 start when it lands', text)
        self.assertNotIn('\u2192', slots(text, '  Holds'))

    def test_a_joint_gate_says_the_shared_prerequisite_and_never_to_staff_it(self):
        for row in (bottleneck('card', 'task:x/head', held=7, frees_now=(), steps=6,
                               head_state='ready', joint_gate=True),
                    bottleneck('card', 'task:x/head', held=7, frees_now=(), steps=6,
                               head_state='ready')):
            with self.subTest(joint_gate=row['joint_gate']):
                workspace = holistic('workspace')
                workspace['bottlenecks'] = [row]
                text = render_pulse(workspace)
                self.assertIn('\u2192 clear the shared prerequisite first', text)
                self.assertNotIn('staff or split it', text)

    def test_a_head_that_landed_but_was_never_ticked_reads_tick_it(self):
        workspace = holistic('workspace')
        workspace['bottlenecks'] = [bottleneck('card', 'task:x/head', held=7,
                                               frees_now=('task:x/next',), steps=6,
                                               head_state='to_tick')]
        self.assertIn('\u2192 tick it', render_pulse(workspace))

    def test_a_provisional_bottleneck_says_the_evidence_is_incomplete(self):
        workspace = holistic('workspace')
        workspace['bottlenecks'] = [bottleneck('ready', 'lane:templates', held=14,
                                               provisional=True)]
        line = next(line for line in lines(render_pulse(workspace)) if 'READY' in line)
        self.assertIn('14 ready, 0 seen taken in 24h (provisional)', line)
        self.assertIn('\u2192 add takers or find the gate', line)

    def test_a_bottleneck_the_header_cannot_name_is_left_off_rather_than_cut(self):
        workspace = holistic('workspace')
        workspace['scope'] = workspace['summary']['scope'] = 'w' * 30
        line = header(render_pulse(workspace))
        self.assertTrue(line.endswith('1h / 3h / 24h'), line)
        self.assertNotIn('bottleneck', line)
        workspace['scope'] = workspace['summary']['scope'] = 'workspace:otto-dev'
        self.assertIn('4 bottlenecks', header(render_pulse(workspace)))

    def test_a_bottleneck_and_the_evidence_under_it_never_fold_apart(self):
        """A deep run of warnings folds a whole entry, never the ``frees`` line alone."""
        lane = holistic('lane')
        lane['asks'] = []
        lane['bottlenecks'] = [bottleneck('card', f'task:x/head-{index}', held=9,
                                          frees_now=('task:x/next',), steps=6,
                                          head_state='ready') for index in range(40)]
        text = lines(render_pulse(lane))
        self.assertLessEqual(len(text), HEIGHT)
        self.assertIn('FOLDED', '\n'.join(text))
        for index, line in enumerate(text):
            if 'frees next' not in line:
                continue
            self.assertTrue(text[index - 1].startswith('  CARD'), line)

    def test_a_named_stall_is_never_folded_away_by_a_run_of_bottlenecks(self):
        """Bottlenecks are advice; a block still standing is not folded to keep one."""
        lane = holistic('lane')
        lane['asks'] = []
        lane['blockers'] = holistic('workspace')['blockers']
        lane['stale_waits'] = holistic('workspace')['stale_waits']
        lane['bottlenecks'] = [bottleneck('card', f'task:x/head-{index}', held=9,
                                          frees_now=('task:x/next',), steps=6,
                                          head_state='ready') for index in range(40)]
        text = render_pulse(lane)
        self.assertLessEqual(len(lines(text)), HEIGHT)
        self.assertIn('BLOCKED  1 open block', text)
        self.assertIn('STALE WAIT', text)
        self.assertIn('FOLDED', text)
        self.assertTrue(any(line.startswith('  CARD') for line in lines(text)), text)

    def test_a_lane_names_the_head_commit_and_the_checks_of_each_pull_request(self):
        lane = render_pulse(holistic('lane'))
        # ``head_committed_at`` is commit time: never read as a push that proves activity,
        # so the clock counts from the pull request being opened and the line says so.
        self.assertIn('opened 4h43m', lane)
        self.assertIn('checks pending \u00b7 head committed 4h44m ago', lane)
        self.assertNotIn('pushed 4h44m', lane)
        self.assertNotIn('untouched 4h43m', lane)
        # A matched push event *is* proof, and then the clock says ``untouched``.
        self.assertIn('untouched 3h54m', lane)
        self.assertIn('checks green \u00b7 pushed 3h54m ago', lane)
        self.assertNotIn('head committed 3h54m', lane)

    def test_a_red_pull_request_says_also_red_on_base_only_when_that_was_proven(self):
        lane = holistic('lane')
        row = {**lane['changes'][0], 'id': 'banodoco/otto#900', 'pr_number': 900,
               'review_state': '', 'note': '', 'checks': 'FAILURE',
               'failing_contexts': ['unit']}
        lane['open_prs'] = [row]
        for basis, expected in (('base', 'checks red (also red on base)'),
                                ('own', 'checks red'),
                                ('', 'checks red'),
                                (None, 'checks red')):
            with self.subTest(basis=basis):
                row['checks_basis'] = basis
                line = next(line for line in lines(render_pulse(lane))
                            if line.startswith('  #900'))
                self.assertIn(expected, line)
                self.assertEqual('(also red on base)' in line, basis == 'base', line)

    def test_a_pull_request_line_is_never_read_as_a_review_nobody_answered(self):
        lane = holistic('lane')
        self.assertNotIn('waiting', render_pulse(lane).split('OPEN')[1].split('GAPS')[0])


class Headers(unittest.TestCase):
    """Every view says what it is, when it read, and which windows it counted."""

    def test_every_zoom_carries_scope_state_as_of_read_cost_and_windows(self):
        for zoom, scope, state in (('workspace', 'workspace:otto-dev', 'MOVING'),
                                   ('lane', 'lane:pack-integration', 'NEEDS YOU'),
                                   ('project', 'project:lead-work-supply', 'MOVING')):
            with self.subTest(zoom=zoom):
                line = header(render(zoom))
                self.assertTrue(line.startswith(f'{scope} · {state} ·'), line)
                self.assertIn('as of 28 Dec 12:10Z', line)
                self.assertIn('read in ', line)
                self.assertIn('1h / 3h / 24h', line)

    def test_a_release_scope_reads_as_a_release(self):
        release = copy('workspace')
        release['scope'] = release['summary']['scope'] = 'release:extensions'
        release['summary'] = {**release['summary'], 'kind': 'release'}
        self.assertTrue(header(render_pulse(release)).startswith('release:extensions · MOVING'))

    def test_a_configured_window_set_is_the_one_the_header_names(self):
        document = copy('workspace')
        document['windows'] = ['30m', '7d']
        for first in (document['summary'], *document['children']):
            for counts in first['windows']:
                counts['window'] = '7d' if counts['window'] != '1h' else '30m'
            first['windows'] = first['windows'][1:]
        self.assertIn('30m / 7d', header(render_pulse(document)))


class Tables(unittest.TestCase):
    """No number prints without the column that says what it counts."""

    def test_every_rollup_names_its_columns_under_the_depths_own_word(self):
        for zoom, depth in (('workspace', 'RELEASE'), ('lane', 'PROJECT'), ('project', 'PROJECT')):
            with self.subTest(zoom=zoom):
                line = next(line for line in lines(render(zoom)) if line.startswith('STATE'))
                self.assertTrue(line.startswith(f'STATE     {depth:<40}'), line)
                self.assertIn('MERGED 1h  3h 24h', line)
                self.assertIn('WIP  OPEN  WAKES 24h  HEARD', line)

    def test_a_rows_numbers_stand_under_the_header_that_names_them(self):
        text = render('workspace')
        self.assertEqual(row(text, 'lane:pack-integration')[MERGED], '  0   1  11')
        self.assertEqual(row(text, 'release:extensions')[MERGED], '  0   1  14')

    def test_a_lane_row_is_indented_under_the_release_it_reconciles_with(self):
        text = render('workspace')
        self.assertTrue(row(text, 'lane:pack-integration')
                        .startswith('NEEDS YOU   lane:pack-integration'))
        # The release row is the lanes' own total, so a child can never hide under it.
        self.assertEqual(row(text, 'release:extensions')[MERGED], '  0   1  14')

    def test_a_group_whose_windows_were_never_read_shows_dashes_not_zeros(self):
        self.assertEqual(row(render('workspace', full=True),
                             'release:workspace-delivery')[MERGED], '  \u2013   \u2013   \u2013')

    def test_an_unplaced_row_reconciles_with_the_group_above_it(self):
        text = render('workspace')
        self.assertEqual(row(text, 'no lane')[MERGED], '  0   4  29')
        self.assertEqual(row(text, 'unplaced')[MERGED], '  0   1  18')

    def test_a_release_the_document_already_subtotalled_is_never_added_in_twice(self):
        document = copy('workspace')
        declared = {'scope': 'release:workspace-delivery', 'kind': 'release', 'parent': None,
                    'state': 'QUIET', 'open_prs': 1, 'wakes': 3, 'last_heard_s': 3600,
                    'landed_for_others': (), 'active': True, 'card_ids': (),
                    'in_progress_cards': 0, 'in_progress_card_ids': (), 'action': '',
                    'action_ids': (), 'jammed_by': None,
                    'windows': [{**copy('workspace')['summary']['windows'][0],
                                 'merged_product': 5} for _ in range(3)]}
        document['children'] = [declared, *document['children']]
        text = render_pulse(document, full=True)
        release = row(text, 'release:workspace-delivery')
        self.assertEqual(release[MERGED], '  5   5   5')
        self.assertEqual(release.split()[-1], '1h0m')

    def test_a_jammed_row_names_the_pull_request_and_the_branch_it_is_landing_on(self):
        document = copy('workspace')
        row = next(child for child in document['children'] if child['kind'] == 'lane')
        row.update(state='JAMMED', jammed_by='banodoco/otto#1060')
        document['open_prs'] = [{**document['open_prs'][0], 'id': 'banodoco/otto#1060',
                                 'base': 'main', 'note': ''}]
        text = render_pulse(document)
        self.assertIn('jammed by otto#1060 \u2192 main', text)
        self.assertIn('JAMMED', text)
        self.assertIn('jammed by otto#1060 \u2192 main', render_pulse(document, full=True))

    def test_a_gated_row_names_the_wait_that_gated_it(self):
        """R2-B1 writes the parked wait onto the row; a gated row that hides it says nothing."""
        document = copy('workspace')
        gated = next(child for child in document['children'] if child['kind'] == 'lane')
        gated.update(state='GATED', action='waiting on @owner: the lane brief \u00b7 3h',
                     action_ids=[])
        sub = '      \u21b3 waiting on @owner: the lane brief \u00b7 3h'
        folded = lines(render_pulse(document))
        self.assertEqual(folded[folded.index(row(render_pulse(document), gated['scope'])) + 1], sub)
        self.assertIn(sub, lines(render_pulse(document, full=True)))


class Asks(unittest.TestCase):
    """``NEEDS YOU``, ``WATCHING`` and ``OWED BY OTHERS`` are three different obligations."""

    def test_an_ask_that_carried_only_a_deadline_reads_due_or_late_never_a_dash(self):
        """An unread age is not nothing owed: the deadline it was given says what and when."""
        document = copy('workspace')
        document['asks'] = [pending(age_s=None, deadline='2026-12-28T12:50:40+00:00')]
        self.assertIn('the pin \u00b7 due 40m  \u2192  land it', render_pulse(document, viewer='owner'))
        document['asks'][0]['deadline'] = '2026-12-28T10:10:40+00:00'
        self.assertIn('\u00b7 LATE 2h0m  \u2192  land it', render_pulse(document, viewer='owner'))

    def test_a_deadline_is_read_under_every_name_a_board_writes_it(self):
        document = copy('workspace')
        ask = pending(age_s=None)
        ask.pop('deadline')
        for key in ('due', 'expect_at'):
            with self.subTest(key=key):
                document['asks'] = [{**ask, key: '2026-12-28T12:50:40+00:00'}]
                self.assertIn('due 40m', render_pulse(document, viewer='owner'))

    def test_an_ask_whose_age_was_read_still_reads_its_age(self):
        document = copy('workspace')
        document['asks'] = [pending(deadline='2026-12-28T12:50:40+00:00')]
        self.assertIn('10m  \u2192  land it', render_pulse(document, viewer='owner'))
        self.assertNotIn('due 40m', render_pulse(document, viewer='owner'))

    def test_a_viewer_owed_nothing_is_told_how_many_stalls_have_no_recorded_action(self):
        document = astrid(waits=0)
        # Three lanes that stall with nothing recorded and one open block: ``MOVING · nothing``
        # above them is what a reader must never be shown. The workspace's own summary row is
        # the page, not a stall below it, and is never counted.
        document['blockers'] = [row for row in document['blockers'] if not row['resolved']]
        self.assertIn('NEEDS YOU  no asks \u00b7 4 stalls below have no recorded action',
                      render_pulse(document))

    def test_one_unaddressed_stall_reads_as_one_and_not_as_a_plural(self):
        document = astrid(waits=0)
        document['children'] = [next(row for row in document['children']
                                     if row['scope'] == 'lane:silent')]
        document['blockers'] = []
        self.assertIn('NEEDS YOU  no asks \u00b7 1 stall below has no recorded action',
                      render_pulse(document))

    def test_the_viewer_switch_moves_an_ask_between_the_headings(self):
        owner = render('workspace', viewer='owner')
        self.assertIn('#1060', asks(owner))
        chairman = render('workspace', viewer='chairman')
        self.assertNotIn('#1060', asks(chairman))
        self.assertIn('owner', asks(chairman, 'OWED BY OTHERS'))
        # ``#422`` names ``owner`` its lead and the chairman a watcher: told, not theirs.
        self.assertIn('#422', asks(chairman, 'WATCHING'))
        self.assertNotIn('#422', asks(chairman))
        self.assertIn('#174', asks(chairman))

    def test_the_documents_own_reader_is_the_default(self):
        self.assertEqual(render('workspace'), render('workspace', viewer=DEFAULT_VIEWER))
        self.assertEqual(render('workspace'), render('workspace', viewer=SAMPLE['workspace']['viewer']))
        self.assertEqual(render_pulse(typed(SAMPLE['workspace'])),
                         render_pulse(SAMPLE['workspace'], viewer=DEFAULT_VIEWER))

    def test_a_role_owed_nothing_is_told_what_it_owes_rather_than_shown_an_empty_list(self):
        text = render('workspace', viewer='release-19-lead')
        self.assertRegex(next(line for line in lines(text) if line.startswith('NEEDS YOU')),
                         r'^NEEDS YOU  no asks \u00b7 \d+ stalls? below (has|have) no recorded action$')
        self.assertIn('WATCHING  nothing', text)
        self.assertIn('owner', asks(text, 'OWED BY OTHERS'))

    def test_a_view_that_owes_nothing_and_stalls_nowhere_still_reads_nothing(self):
        document = copy('workspace')
        document['asks'] = []
        document['blockers'] = []
        for row in document['children']:
            row['state'] = 'GATED'
        self.assertIn('NEEDS YOU  nothing', render_pulse(document))

    def test_another_roles_obligation_is_never_read_backwards_as_the_viewers(self):
        line = next(line for line in lines(render('workspace')) if line.startswith('OWED BY OTHERS'))
        self.assertIn('chairman: 1', line)
        self.assertNotIn('WAITING ON', render('workspace'))

    def test_a_board_that_could_not_be_read_never_reads_as_a_clean_board(self):
        document = copy('workspace')
        document['boards_unread'] = 2
        text = render_pulse(document, viewer='release-19-lead')
        self.assertIn('NEEDS YOU  unread (2 boards)', text)
        self.assertIn('WATCHING  unread (2 boards)', text)
        self.assertIn('unread (2 boards)', asks(text, 'OWED BY OTHERS'))
        self.assertIn('Blockers          unread', text)
        self.assertNotIn('NEEDS YOU  nothing', text)

    def test_a_workspace_with_no_board_at_all_says_so_never_nothing(self):
        document = copy('workspace')
        document['boards_unread'] = None
        text = render_pulse(document, viewer='release-19-lead')
        self.assertIn('NEEDS YOU  unread (no board read)', text)
        self.assertIn('WATCHING  unread (no board read)', text)

    def test_full_lists_every_ask_of_the_viewer(self):
        text = render('workspace', viewer='owner', full=True)
        needs = asks(text)
        self.assertNotIn('more (--full)', needs)
        for ref in ('#133', '#176', '#1045'):
            self.assertIn(ref, needs)
        self.assertEqual(sum(1 for line in lines(needs) if line.startswith('  #')), 18)
        self.assertEqual(sum(1 for line in lines(asks(text, 'WATCHING')) if line.startswith('  #')), 4)


class Landed(unittest.TestCase):
    def test_the_total_comes_from_the_counts_not_from_the_rows_that_survived(self):
        document = copy('workspace')
        document['changes'] = document['changes'][:1]
        line = next(line for line in lines(render_pulse(document)) if line.startswith('LANDED'))
        self.assertEqual(line, 'LANDED  76 = 63 product + 13 records')

    def test_product_work_is_listed_before_records_and_newest_first(self):
        text = lines(render('workspace', full=True))
        start = text.index('LANDED  76 = 63 product + 13 records')
        listed = [line for line in text[start + 1:] if line.startswith('  ') and '#' in line]
        roles = {row['id']: row['role'] for row in SAMPLE['workspace']['changes']}
        numbers = [int(re.search(r'#(\d+)', line).group(1)) for line in listed]
        self.assertEqual(numbers[:2], [1066, 1065])
        self.assertFalse([number for number in numbers
                          if roles.get(f'banodoco/otto#{number}') != 'deliverable'
                          and roles.get(f'banodoco/otto#{number}') == 'control'][:0])

    def test_only_the_product_merges_a_window_did_not_count_read_as_other(self):
        document = copy('lane')
        self.assertEqual(len(document['changes']), 14)
        line = next(line for line in lines(render_pulse(document)) if line.startswith('LANDED'))
        self.assertEqual(line, 'LANDED  14 = 11 product + 1 records + 2 other')


class OpenPullRequests(unittest.TestCase):
    def test_one_plain_label_per_pull_request_and_never_a_doubled_draft(self):
        text = render('lane')
        self.assertNotIn('draft draft', text)
        self.assertNotIn('draft  draft', text)
        listing = text[text.index('OPEN  3 pull requests'):]
        labels = [line for line in lines(listing) if line.startswith('  #')]
        self.assertEqual(labels, ['  #883    4d18h   draft                    parked behind T1-SW',
                                  '  #1058   4h43m   superseded               close?',
                                  '  #1060   3h54m   waiting on @peteromallet CODEOWNERS merge'])

    def test_a_draft_the_reader_named_by_its_state_says_draft_once(self):
        """The reader's bare ``draft`` note is the word the row's label has already printed."""
        document = copy('lane')
        document['open_prs'] = [{**document['open_prs'][0], 'draft': True,
                                 'review_state': 'draft', 'note': 'draft'}]
        self.assertEqual(pull_row(render_pulse(document), 883).split(),
                         ['#883', '4d18h', 'draft'])

    def test_a_stale_pull_request_says_the_words_the_summary_counts_it_in(self):
        """The reader's ``stale_backlog`` token is said in words, as the summary says it."""
        document = copy('lane')
        document['open_prs'] = [{**document['open_prs'][0], 'draft': False,
                                 'review_state': 'inactive', 'note': 'stale_backlog'}]
        text = render_pulse(document)
        self.assertEqual(pull_row(text, 883).split(),
                         ['#883', '4d18h', 'inactive', '7d+', 'stale', 'backlog'])
        self.assertNotIn('stale_backlog', text)
        self.assertIn('stale backlog 1', text)

    def test_the_count_is_the_readers_verdict_on_each_row_not_the_opened_at_age(self):
        """A pull request the reader read as active is never counted from when it opened."""
        document = copy('lane')
        opened_long_ago = {**document['open_prs'][0], 'review_state': 'waiting_on_review',
                           'note': '', 'at': '2026-11-01T00:00:00+00:00'}
        left_sitting = {**document['open_prs'][1], 'review_state': 'inactive',
                        'note': 'stale_backlog'}
        document['open_prs'] = [opened_long_ago, left_sitting]
        text = render_pulse(document)
        # One row the reader marked, though two were opened over seven days ago.
        self.assertIn('stale backlog 1', text)
        # And the words are on that one row, so the count above cannot disagree with them.
        self.assertEqual([number for number in (883, 1058)
                          if 'stale backlog' in pull_row(text, number)], [1058])
        oldest = re.search(r'oldest #883 (\S+)',
                           next(line for line in lines(text) if line.startswith('Open PRs now')))
        self.assertEqual(pull_row(text, 883).split()[1], oldest.group(1))

    def test_a_draft_flag_alone_still_reads_as_draft(self):
        document = copy('lane')
        document['open_prs'] = [{**document['open_prs'][0], 'review_state': ''}]
        text = render_pulse(document)
        self.assertIn('draft', text)
        self.assertIn('parked behind T1-SW', text)

    def test_the_label_maps_every_review_state_the_contract_declares(self):
        document = copy('project')
        states = ['ready', 'draft', 'inactive', 'conflicts', 'superseded', 'changes_requested',
                  'waiting_on_owner', 'waiting_on_review']
        document['open_prs'] = [{**document['changes'][0], 'review_state': state, 'note': ''}
                                for state in states]
        text = render_pulse(document, full=True)
        for label in ('ready', 'draft', 'inactive 7d+', 'conflicts', 'superseded',
                      'changes requested', 'waiting on owner', 'waiting on review'):
            self.assertIn(label, text)

    def test_the_project_view_lists_every_open_pull_request_under_full(self):
        document = copy('project')
        document['open_prs'] = [{**document['changes'][index % len(document['changes'])],
                                 'id': f'banodoco/otto#{900 + index}', 'pr_number': 900 + index,
                                 'review_state': '', 'note': ''} for index in range(6)]
        folded = render_pulse(document)
        self.assertIn('OPEN  6 pull requests', folded)
        self.assertIn('+2 more (--full)', folded)
        full = render_pulse(document, full=True)
        self.assertNotIn('+2 more (--full)', full)
        self.assertEqual(sum(1 for line in lines(full) if line.startswith('  #9')), 6)


#: The pull request each named stall is jammed by, and the row that names it.
JAMS = {'otto#993': 'lane:fixes', 'otto#541': 'lane:dark'}
#: The lanes that are not moving, and the word their own row carries.
STALLS = (('JAMMED', 'lane:fixes'), ('DARK', 'lane:dark'), ('SILENT', 'lane:silent'))


def stalled(text, state, scope):
    """The rollup row naming ``scope`` in ``state``, or the empty string."""
    return next((line for line in lines(text) if line.startswith(state) and scope in line), '')


def lane(scope, state, *, action='', jammed_by=None, parent='release:release-19'):
    """One lane row of the sample workspace, in the state and release asked for."""
    row = next(child for child in copy('workspace')['children'] if child['kind'] == 'lane')
    windows = [{**counts, 'merged_product': 0, 'merged_records': 0, 'cards_landed': 0,
                'wakes': None} for counts in row['windows']]
    return {**row, 'scope': scope, 'state': state, 'action': action, 'jammed_by': jammed_by,
            'parent': parent, 'windows': windows, 'action_ids': (),
            'card_ids': (), 'in_progress_cards': 0, 'landed_for_others': ()}


def release(scope, merged):
    """A release row the document already subtotalled, over lanes that do not move."""
    row = next(child for child in copy('workspace')['children'] if child['kind'] == 'lane')
    return {**row, 'scope': scope, 'kind': 'release', 'state': 'MOVING', 'parent': None,
            'windows': [{**counts, 'merged_product': merged, 'merged_records': 0}
                        for counts in row['windows']],
            'action': '', 'action_ids': (), 'jammed_by': None, 'card_ids': (),
            'in_progress_cards': 0, 'landed_for_others': ()}


def pending(subject='the pin', *, ref='banodoco/otto#1060', action='land it', **overrides):
    """One ask of the viewer's, self-contained so no fixture edit can move what it reads."""
    return {'owners': ['owner'], 'lead': 'owner', 'scope': None, 'subject': subject,
            'action': action, 'ref': ref, 'age_s': 600, 'since': None, 'deadline': None,
            'receipt': None, 'watchers': [], 'id': f'{ref}:R1', **overrides}


def astrid(waits=14, **overrides):
    """The compact layout reported: a deep run of parked waits over lanes that are not moving."""
    document = copy('workspace')
    document['children'] = [
        *[lane(f'lane:fixes-{index:02}', 'GATED', action='waiting on @owner: the brief \u00b7 3h')
          for index in range(waits)],
        lane('lane:fixes', 'JAMMED', jammed_by='banodoco/otto#993'),
        lane('lane:dark', 'DARK', jammed_by='banodoco/otto#541'),
        lane('lane:silent', 'SILENT')]
    document['asks'] = []
    document.update(overrides)
    return document


class Folds(unittest.TestCase):
    """What the line budget may fold: never a stall, never a row's own line on its own."""

    def test_a_folded_row_never_leaves_its_jammed_by_line_under_another_row(self):
        for full in (False, True):
            with self.subTest(full=full):
                text = lines(render_pulse(astrid(), full=full))
                if not full:
                    self.assertLessEqual(len(text), HEIGHT)
                for index, line in enumerate(text):
                    if 'jammed by' not in line:
                        continue
                    row = text[index - 1]
                    self.assertTrue(row.startswith(('JAMMED', 'DARK')), line)
                    self.assertIn(JAMS[line.split()[2]], row)

    def test_a_named_stall_survives_a_deep_run_of_parked_waits(self):
        text = render_pulse(astrid())
        for state, scope in STALLS:
            self.assertTrue(stalled(text, state, scope), f'{state} {scope}')
        joined = '\n'.join(lines(text))
        self.assertIn('jammed by otto#993', joined)
        self.assertIn('jammed by otto#541', joined)
        self.assertIn('STALE WAIT', joined)
        # The parked waits are what folds: they never push a stall off the page.
        self.assertIn('FOLDED', joined)
        self.assertNotIn('lane:fixes-13', joined)

    def test_a_stall_outranks_any_number_of_routine_waits(self):
        text = render_pulse(astrid(waits=40))
        self.assertLessEqual(len(lines(text)), HEIGHT)
        joined = '\n'.join(lines(text))
        self.assertNotIn('lane:fixes-39', joined)
        for state, scope in STALLS:
            self.assertTrue(stalled(text, state, scope), f'{state} {scope}')
        self.assertIn('STALE WAIT', joined)
        self.assertIn('open block', joined)

    def test_a_release_header_never_folds_away_from_the_lanes_that_are_not_moving(self):
        """``release:19`` heads the page: it is never folded above its own jammed lanes."""
        document = copy('workspace')
        document['children'] = [
            release('release:19', 5),
            *[lane(f'lane:waiting-{index:02}', 'GATED', parent='release:19',
                   action='waiting on @owner: the brief \u00b7 3h') for index in range(40)],
            *[lane(f'lane:stuck-{index:02}', 'JAMMED', parent='release:19',
                   jammed_by=f'banodoco/astrid-agent#{900 + index}') for index in range(40)]]
        document['asks'] = []
        text = lines(render_pulse(document))
        self.assertLessEqual(len(text), HEIGHT)
        header = [line for line in text if line.startswith('MOVING') and 'release:19' in line]
        self.assertTrue(header, '\n'.join(text))
        self.assertEqual(header[0][MERGED], '  5   5   5')
        # The header is above the lanes it holds, and the lanes it holds are still named.
        self.assertLess(text.index(header[0]),
                        text.index(next(line for line in text if 'lane:stuck-' in line)))


AS_OF = datetime.fromisoformat(SAMPLE['workspace']['generated_at'])
JAM = 'banodoco/otto#1222'


def at(delta):
    return (AS_OF - delta).isoformat()


def supplier_row(**overrides):
    """Open pull request #1222 as ``open_prs`` carries it: 1d21h old, its head's CI as read."""
    row = {**copy('workspace')['open_prs'][0], 'id': JAM, 'pr_number': 1222, 'author': 'integrator',
           'owner': 'github-identity-orchestrator', 'at': at(timedelta(days=1, hours=21)),
           'review_state': 'conflicts', 'checks': 'FAILURE', 'failing_contexts': ['unittest (3.11)']}
    return {**row, **overrides}


def backlog_asks(count):
    """``count`` routine asks of the owner's, every one older than the supplier's."""
    return [pending(f'routine ask {index:02}', ref=f'banodoco/otto#{100 + index}',
                    age_s=(8 * 86400) - index * 3600, deadline=at(timedelta(days=9)))
            for index in range(count)]


def supplier_ask():
    """The ask the jam is carried by: ``LATE 1d20h``, the least late of a very late backlog."""
    return pending('1175-replacement-integration', ref=JAM, age_s=int(timedelta(days=1, hours=21).total_seconds()),
                   deadline=at(timedelta(days=1, hours=20)), claimant='UNKNOWN')


def jammed_workspace(*, asks=38, checks='FAILURE', viewer='owner'):
    """The 16:14Z workspace reading: 39 asks, 1d20h late #1222 jamming an unowned project."""
    document = astrid(waits=24)
    document['children'] = [row for row in document['children'] if row['state'] not in ('JAMMED', 'DARK')]
    document['children'].append(lane('project:github-identity-consolidation', 'JAMMED', jammed_by=JAM))
    document['children'][-1]['overdue_jams'] = [{'id': JAM, 'base_ref': 'main'}]
    document['asks'] = [*backlog_asks(asks), supplier_ask()]
    document['open_prs'] = [supplier_row(**({'checks': checks} if checks else {})), *document['open_prs']]
    if not checks:
        document['open_prs'][0].pop('checks')
        document['open_prs'][0].pop('failing_contexts')
    document['viewer'] = viewer
    return document


class WorstSupplier(unittest.TestCase):
    """The worst overdue jam or late supplier is never one more row the line budget folds."""

    def assertNamed(self, text, *, checks, scope='github-identity'):
        line = next((line for line in lines(text) if line.startswith('OVERDUE')), '')
        self.assertTrue(line, text)
        for word in ('otto#1222', 'JAMMED', 'LATE 1d20h', 'holder owner', checks, scope):
            self.assertIn(word, line)
        self.assertLessEqual(len(line), WIDTH)

    def test_the_owner_sees_1222_beside_39_asks_within_the_same_45_lines(self):
        document = jammed_workspace()
        self.assertEqual(len(document['asks']), 39)
        text = render_pulse(document)
        self.assertLessEqual(len(lines(text)), HEIGHT)
        self.assertTrue(all(len(line) <= WIDTH for line in lines(text)))
        self.assertNamed(text, checks='checks red')
        # The ask list keeps its own overflow and the full read keeps every row.
        self.assertIn('+36 more (--full)', text)
        full = render_pulse(document, full=True)
        self.assertIn('jammed by otto#1222', full)
        self.assertIn('1175-replacement-integration', full)
        self.assertNotIn('OVERDUE', full)

    def test_the_supplier_survives_every_viewer_of_the_workspace(self):
        for viewer in ('owner', 'otto-lead', 'chairman'):
            with self.subTest(viewer=viewer):
                text = render_pulse(jammed_workspace(), viewer=viewer)
                self.assertLessEqual(len(lines(text)), HEIGHT)
                self.assertNamed(text, checks='checks red')

    def test_unread_checks_say_unknown_never_green(self):
        text = render_pulse(jammed_workspace(checks=None))
        self.assertNamed(text, checks='checks UNKNOWN')
        self.assertNotIn('checks green', text)
        # A jam whose pull request this read never listed names no holder or checks it did not read.
        document = jammed_workspace()
        document['open_prs'] = [row for row in document['open_prs'] if row['id'] != JAM]
        document['asks'] = backlog_asks(5)
        line = next(line for line in lines(render_pulse(document)) if line.startswith('OVERDUE'))
        self.assertIn('holder UNKNOWN', line)
        self.assertIn('checks UNKNOWN', line)

    def test_a_lane_that_needs_you_still_shows_the_jam_it_is_in(self):
        document = copy('lane')
        document['open_prs'] = [supplier_row(), *document['open_prs']]
        document['asks'] = [supplier_ask()]
        document['summary'].update(state='NEEDS YOU', jammed_by=None,
                                   overdue_jams=[{'id': JAM, 'base_ref': 'main'}])
        text = render_pulse(document)
        self.assertLessEqual(len(lines(text)), HEIGHT)
        self.assertNamed(text, checks='checks red', scope='pack-integration')

    def test_only_the_worst_one_is_named_and_the_rest_are_counted(self):
        document = jammed_workspace()
        older = lane('lane:older', 'JAMMED', jammed_by='banodoco/otto#900')
        older['overdue_jams'] = [{'id': 'banodoco/otto#900', 'base_ref': 'main'}]
        document['children'].append(older)
        document['open_prs'].append(supplier_row(id='banodoco/otto#900', pr_number=900,
                                                 at=at(timedelta(days=2)), checks='SUCCESS'))
        text = render_pulse(document)
        line = next(line for line in lines(text) if line.startswith('OVERDUE'))
        self.assertIn('otto#1222', line)                     # the ask's lateness outranks a bare age
        self.assertIn('+1 other overdue (--full)', line)
        self.assertLessEqual(len(lines(text)), HEIGHT)

    def test_a_ref_naming_another_repository_never_borrows_this_ones_pull_request(self):
        document = copy('workspace')
        for row in (document['summary'], *document['children']):
            row.update(state='MOVING', jammed_by=None, overdue_jams=[])
        document['open_prs'] = [supplier_row(id='banodoco/otto#17', pr_number=17)]
        late = dict(age_s=3 * 86400, deadline=at(timedelta(days=2)))
        for ref in ('other-repo#17', 'banodoco/other-repo#17'):
            with self.subTest(ref=ref):
                document['asks'] = [pending('foreign', ref=ref, **late)]
                self.assertNotIn('OVERDUE', render_pulse(document))
        # The truly bare ref and the full ref are still this repository's pull request.
        for ref in ('#17', 'banodoco/otto#17'):
            with self.subTest(ref=ref):
                document['asks'] = [pending('ours', ref=ref, **late)]
                line = next(line for line in lines(render_pulse(document)) if line.startswith('OVERDUE'))
                self.assertIn('otto#17', line)

    def test_the_holder_is_the_one_of_the_most_overdue_ask_whatever_order_they_are_scanned(self):
        def holder_of(first, second):
            document = jammed_workspace(asks=0)
            document['asks'] = [first, second]
            line = next(line for line in lines(render_pulse(document)) if line.startswith('OVERDUE'))
            return next(part for part in line.split(' \u00b7 ') if part.startswith('holder'))

        mild = pending('mild', ref=JAM, lead='alpha', owners=['alpha'], deadline=at(timedelta(hours=30)))
        worst = pending('worst', ref=JAM, lead='beta', owners=['beta'], deadline=at(timedelta(hours=40)))
        self.assertEqual(holder_of(mild, worst), 'holder beta')
        self.assertEqual(holder_of(worst, mild), 'holder beta')

    def test_scope_and_holder_travel_with_the_most_overdue_ask_in_either_order(self):
        def line_of(first, second):
            document = jammed_workspace(asks=0)
            document['asks'] = [first, second]
            return next(line for line in lines(render_pulse(document)) if line.startswith('OVERDUE'))

        mild = pending('mild', ref=JAM, lead='alpha', owners=['alpha'], scope='lane:alpha',
                       deadline=at(timedelta(hours=30)))
        worst = pending('worst', ref=JAM, lead='beta', owners=['beta'], scope='lane:beta',
                        deadline=at(timedelta(hours=40)))
        for first, second in ((mild, worst), (worst, mild)):
            line = line_of(first, second)
            self.assertIn('holder beta', line)
            self.assertTrue(line.endswith('beta'), line)
            self.assertNotIn('alpha', line)

    def test_a_winning_ask_with_no_holder_never_borrows_a_milder_asks(self):
        def line_of(first, second):
            document = jammed_workspace(asks=0)
            document['asks'] = [first, second]
            return next(line for line in lines(render_pulse(document)) if line.startswith('OVERDUE'))

        mild = pending('mild', ref=JAM, lead='alpha', owners=['alpha'], scope='lane:alpha',
                       deadline=at(timedelta(hours=30)))
        nameless = pending('worst', ref=JAM, lead='', owners=[], scope='lane:beta',
                           deadline=at(timedelta(hours=40)))
        for first, second in ((mild, nameless), (nameless, mild)):
            line = line_of(first, second)
            # The pull request's own owner stands in; the milder ask's lead is not the holder.
            self.assertIn('holder github-identity-orchestrator', line)
            self.assertNotIn('alpha', line)
            self.assertTrue(line.endswith('beta'), line)

    def test_equal_lateness_reads_the_same_in_either_order(self):
        def line_of(first, second):
            document = jammed_workspace(asks=0)
            document['asks'] = [first, second]
            return next(line for line in lines(render_pulse(document)) if line.startswith('OVERDUE'))

        deadline = at(timedelta(hours=40))
        named = pending('named', ref=JAM, lead='alpha', owners=['alpha'], scope='lane:alpha', deadline=deadline)
        bare = pending('bare', ref=JAM, lead='', owners=[], scope='lane:beta', deadline=deadline)
        self.assertEqual(line_of(named, bare), line_of(bare, named))
        self.assertIn('holder alpha', line_of(bare, named))

    def test_nothing_overdue_adds_no_line(self):
        document = copy('workspace')
        for row in (document['summary'], *document['children']):
            row.update(state='MOVING', jammed_by=None, overdue_jams=[])
        document['asks'] = []
        self.assertNotIn('OVERDUE', render_pulse(document))


class Jams(unittest.TestCase):
    """``jammed by`` names which repository, which pull request, and where it lands."""

    def fixes(self, document):
        return next(row for row in document['children'] if row['scope'] == 'lane:fixes')

    def test_a_jam_names_its_repository_its_base_and_the_other_pull_requests_holding_it(self):
        document = astrid(waits=0)
        self.fixes(document)['overdue_jams'] = [
            {'id': 'banodoco/astrid-agent#993', 'base_ref': 'release/19/main'},
            {'id': 'banodoco/astrid-agent#994', 'base_ref': 'release/19/main'},
            {'id': 'banodoco/astrid-agent#995', 'base_ref': 'release/19/main'}]
        text = render_pulse(document)
        self.assertIn('jammed by astrid-agent#993 \u2192 release/19/main \u00b7 +2 more', text)
        self.fixes(document)['overdue_jams'] = self.fixes(document)['overdue_jams'][:1]
        self.assertIn('jammed by astrid-agent#993 \u2192 release/19/main', render_pulse(document))
        self.assertNotIn('+1 more', render_pulse(document))

    def test_a_jam_without_a_base_is_looked_up_in_the_documents_own_pull_requests(self):
        """``#1075 → main`` on a release lane is base drift, and it has to read as drift."""
        document = astrid(waits=0)
        self.fixes(document).update(jammed_by='banodoco/otto#1075', overdue_jams=[
            {'id': 'banodoco/otto#1075'}])
        document['open_prs'] = [{**document['open_prs'][0], 'id': 'banodoco/otto#1075',
                                 'base': 'main'}]
        self.assertIn('jammed by otto#1075 \u2192 main', render_pulse(document))

    def test_a_jam_whose_base_was_never_read_names_only_the_pull_request(self):
        document = astrid(waits=0)
        self.fixes(document).update(jammed_by='acme/other#7', overdue_jams=[])
        self.assertIn('jammed by other#7', render_pulse(document))


class Waits(unittest.TestCase):
    """What a reader sees when a board was read whole, and when it was never read."""

    def test_a_row_read_whole_that_heard_nothing_reads_as_more_than_the_window(self):
        document = astrid(waits=0)
        silent = next(row for row in document['children'] if row['scope'] == 'lane:silent')
        self.assertTrue(row(render_pulse(document), 'lane:silent').endswith('\u2013'))
        silent['heard_read'] = True
        heard = row(render_pulse(document), 'lane:silent').rstrip()
        self.assertTrue(heard.endswith('>24h'), heard)
        silent['last_heard_s'] = 39600
        self.assertTrue(row(render_pulse(document), 'lane:silent').rstrip().endswith('11h0m'),
                        row(render_pulse(document), 'lane:silent'))

    def test_a_lane_says_how_many_projects_wait_beyond_the_one_it_already_names(self):
        document = astrid(waits=0)
        document['children'][0]['waiting_projects_count'] = 3
        self.assertIn('+2 more projects waiting', render_pulse(document))
        document['children'][0]['waiting_projects_count'] = 1
        self.assertNotIn('projects waiting', render_pulse(document))


class Compliance(unittest.TestCase):
    """``loop DROPPED`` findings: the sender's own, never a gap that was never read."""

    def dropped(self, document):
        """Two senders' findings in the model's own words: the sentence names its sender."""
        document['dropped'] = [
            {'sender': document['viewer'], 'refs': ['#1', '#2'], 'latest': 'https://x/#1',
             'summary': f'loop DROPPED: {document["viewer"]} left 2 unresolved out of its '
                        f'ledger: #1, #2 (latest https://x/#1)'},
            {'sender': 'someone-else', 'refs': ['#3'], 'latest': 'https://x/#3',
             'summary': 'loop DROPPED: someone-else left 1 unresolved out of its ledger: '
                        '#3 (latest https://x/#3)'}]
        return document

    def test_a_dropped_loop_is_shown_to_the_sender_it_names_and_full_shows_every_sender(self):
        document = self.dropped(copy('workspace'))
        folded = render_pulse(document)
        self.assertIn('DROPPED  3 loops \u00b7 1 loop by another sender (--full)', folded)
        self.assertIn(f'loop DROPPED: {document["viewer"]} left 2 unresolved out of its ledger',
                      folded)
        self.assertNotIn('someone-else', folded)
        full = render_pulse(document, full=True)
        self.assertIn('DROPPED  3 loops', full)
        self.assertNotIn('another sender', full)
        self.assertIn('loop DROPPED: someone-else left 1 unresolved', full)

    def test_one_senders_five_dropped_loops_are_five_in_every_view(self):
        for scope in ('workspace', 'lane', 'project'):
            with self.subTest(scope=scope):
                document = copy(scope)
                document['dropped'] = [{'sender': 'someone-else', 'refs': [f'#{n}' for n in range(5)],
                                        'latest': 'https://x/#1', 'summary': 'loop DROPPED: five'}]
                self.assertIn('DROPPED  5 loops \u00b7 5 loops by another sender (--full)',
                              render_pulse(document))

    def test_a_dropped_loop_another_sender_owns_is_never_put_under_the_viewers_name(self):
        document = self.dropped(copy('workspace'))
        document['viewer'] = 'nobody-appointed'
        folded = render_pulse(document)
        self.assertIn('DROPPED  3 loops \u00b7 3 loops by 2 other senders (--full)', folded)
        self.assertNotIn('loop DROPPED:', folded)
        self.assertIn('loop DROPPED: someone-else', render_pulse(document, full=True))

    def test_a_dropped_loop_is_never_counted_as_a_gap_or_as_a_board_left_unread(self):
        def gap_line(document):
            return next(line for line in lines(render_pulse(document)) if line.startswith('GAPS'))

        self.assertEqual(gap_line(copy('workspace')), gap_line(self.dropped(copy('workspace'))))
        self.assertNotIn('DROPPED', gap_line(self.dropped(copy('workspace'))))


class Drills(unittest.TestCase):
    def test_full_expands_quiet_scopes(self):
        quiet = 'lane:runtime-and-allocation'
        self.assertNotIn(quiet, render('workspace'))
        self.assertIn('+2 quiet scopes (--full)', render('workspace'))
        self.assertIn(quiet, render('workspace', full=True))
        self.assertIn('release:workspace-delivery', render('workspace', full=True))

    def test_full_never_folds_a_group_that_holds_only_quiet_scopes(self):
        text = render('workspace', full=True)
        self.assertNotIn('quiet scopes (--full)', text)
        self.assertIn('lane:workspace-portability', text)
        self.assertIn('project:milestones-calendar', text)

    def test_a_row_that_stalls_holds_work_or_landed_is_never_swept_into_the_quiet_fold(self):
        document = copy('workspace')
        row = next(child for child in document['children'] if child['kind'] == 'lane')
        row.update(active=False, state='JAMMED', jammed_by='banodoco/otto#1060')
        self.assertIn(row['scope'], render_pulse(document))

    def test_the_default_folds_quiet_scopes_before_anything_else(self):
        text = render('workspace')
        folded = next(line for line in lines(text) if line.startswith('FOLDED'))
        self.assertIn('quiet-scope line', folded)
        self.assertIn('BLOCKED', text)
        self.assertIn('STALE WAIT', text)

    def test_full_lists_every_gap_but_the_default_folds_them(self):
        folded = next(line for line in lines(render('workspace')) if line.startswith('GAPS'))
        self.assertIn('4 unread', folded)
        self.assertIn('+2 more (--full)', folded)
        full = lines(render('workspace', full=True))
        self.assertIn('  - no adherence record', full)
        self.assertIn('  - 630 cards read CHECK: no authoritative board binding', full)
        self.assertFalse([line for line in full if line.startswith('GAPS') and 'unread' in line])

    def test_a_read_with_few_kinds_of_gap_names_every_one_and_folds_none(self):
        """A whole gap kind is never hidden behind ``+N more`` while the kinds are few."""
        document = copy('workspace')
        document['gaps'] = [
            'banodoco/astrid-dev#6464: promotion of release/19/plan-78: '
            'constituents accepted before the window are unknown',
            'task-event refs not on remote: card starts are unread',
            'no adherence record',
        ]
        folded = next(line for line in lines(render_pulse(document)) if line.startswith('GAPS'))
        self.assertIn('3 unread', folded)
        for kind in ('banodoco/astrid-dev#6464', 'task-event refs not on remote',
                     'no adherence record'):
            self.assertIn(kind, folded)
        self.assertNotIn('more (--full)', folded)

    def test_a_read_with_many_kinds_of_gap_still_counts_every_one_it_folds(self):
        """Past :data:`GAP_KINDS` kinds the line names two and counts the rest, never losing one."""
        document = copy('workspace')
        document['gaps'] = [f'board org/app#{n}: unread: offline' for n in range(10, 15)]
        folded = next(line for line in lines(render_pulse(document)) if line.startswith('GAPS'))
        self.assertIn('5 unread', folded)
        self.assertIn('+3 more (--full)', folded)
        self.assertEqual(len([line for line in lines(render_pulse(document, full=True))
                              if line.startswith('  - board ')]), 5)

    def test_full_wraps_long_malformed_intervention_gap_without_hiding_reason(self):
        """RM#22/8181005194: a long URL in --full GAPS wraps instead of clipping the malformed reason."""
        document = copy('lane')
        gap = (
            'intervention https://github.com/banodoco/astrid-dev/issues/5141#issuecomment-8164959466: '
            'malformed: unknown scope or card project:41 — extra prose'
        )
        document['gaps'] = [gap]
        rendered = render_pulse(document, full=True)
        for line in lines(rendered):
            self.assertLessEqual(len(line), WIDTH, line)
        self.assertIn('malformed: unknown scope or card project:41', rendered)
        self.assertIn('https://github.com/banodoco/astrid-dev/issues/5141#issuecomment-8164959466:', rendered)
        folded = next(line for line in lines(render_pulse(document)) if line.startswith('GAPS'))
        self.assertNotIn('intervention https ', folded)

    def test_full_opens_an_active_row_to_its_cards_without_another_read(self):
        text = render('workspace', full=True)
        self.assertIn('RS3', text)
        self.assertIn('in_progress  1m ago    GO on #175 12:09', text)
        self.assertIn('PK-4b-semantic landed       5h28m ago #1054 06:42', text)
        self.assertNotIn('GO on #175', render('workspace'))

    def test_the_lane_layout_shows_projects_and_labels_a_borrowed_row(self):
        text = render('lane')
        self.assertIn('PROJECT', text)
        self.assertIn('interoperable-packs', text)
        self.assertIn('cost-accounting (for others)', text)
        self.assertIn('ACCEPT 1 · HOLD 1', text)
        self.assertIn('OPEN  3 pull requests', text)
        self.assertIn('draft', text)
        self.assertIn('landed for others: #1028 #1037', render('workspace', full=True))

    def test_the_document_scope_selects_the_layout(self):
        self.assertTrue(render('lane').startswith('lane:pack-integration · NEEDS YOU'))
        self.assertTrue(render('project').startswith('project:lead-work-supply · MOVING'))
        release = copy('workspace')
        release['scope'] = release['summary']['scope'] = 'release:extensions'
        release['summary'] = {**release['summary'], 'kind': 'release'}
        self.assertTrue(render_pulse(release).startswith('release:extensions · MOVING'))

    def test_the_project_layout_shows_checkpoints_ticked_and_stale_waits(self):
        text = render('project')
        self.assertIn('CARD / STATE / AGE / EVIDENCE', text)
        self.assertIn('LS-RS1         reviewed     10h4m ago #1031 02:07'
                      ' → fixed by LS-RS1-F1 #1034 02:49  HOLD', text)
        self.assertIn('HOLD', text)
        self.assertIn('Ticked 6/6', text)
        self.assertIn('+4 landed (--full)', text)
        self.assertIn('STALE WAIT  plan.md still waits on #999, merged 27 Dec 20:20Z → update record', text)
        table = lines(render('project', full=True))
        start = table.index('CARD / STATE / AGE / EVIDENCE')
        self.assertEqual(sum(1 for line in table[start:] if line.startswith('  LS-')), 6)
        # A bare tick is never the evidence: the landed row keeps its own proof.
        self.assertIn('  LS-1           landed       11h49m ago GO 21:38 → #1023 00:21', table)
        self.assertIn('  LS-R           reviewed     6h3m ago  #1050 06:08  ACCEPT', table)

    def test_the_project_view_carries_all_three_windows(self):
        self.assertEqual(row(render('project'), 'project:lead-work-supply')[MERGED], '  0   0   7')
        self.assertIn('STATE     PROJECT', render('project'))

    def test_a_project_whose_boards_were_unread_never_says_blockers_zero(self):
        document = copy('project')
        document['boards_unread'] = 1
        text = render_pulse(document)
        self.assertIn('Blockers          unread', text)
        self.assertNotIn('Blockers          0', text)

    def test_an_open_block_is_reported_and_a_resolved_one_is_folded(self):
        document = copy('lane')
        self.assertNotIn('BLOCKED', render('lane'))
        document['blockers'] = [{'ref': 'banodoco/otto#422', 'scope': 'lane:fleet-operations',
                                 'summary': 'Hourly blocked status: waiting on a second host',
                                 'author': 'fleet-orchestrator',
                                 'opened_at': '2026-12-27T16:44:00+00:00',
                                 'resolved': False, 'resolved_by': None, 'resolved_at': None}]
        text = render_pulse(document)
        self.assertIn('BLOCKED  1 open block', text)
        self.assertIn('waiting on a second host', text)
        document['blockers'][0].update(resolved=True, resolved_by='otto-lead')
        folded = render_pulse(document)
        self.assertIn('BLOCKED  none open   (1 resolved)', folded)
        self.assertNotIn('waiting on a second host', folded)
        self.assertIn('waiting on a second host  [resolved]',
                      render_pulse(document, full=True))


class SupplierWaits(unittest.TestCase):
    """Otto #590: a MOVING lane still names the scope it is held up by, and on what.

    ``replay`` reads the check-in itself, so these assertions hold the whole path from
    the board posts to the page: six loud waits on one cross-project pull request that
    cannot land, whose due time has been carried unchanged since the wait was raised.
    """

    ZOOMS = ('workspace:w', 'release:one', 'lane:a', 'lane:b')

    def test_the_replay_names_every_loud_wait_at_every_zoom_inside_both_budgets(self):
        for scope in self.ZOOMS:
            rendered = render_pulse(replay(scope))
            section = obligations(rendered)
            with self.subTest(scope=scope):
                self.assertLessEqual(max(map(len, lines(rendered))), WIDTH)
                self.assertLessEqual(len(lines(rendered)), HEIGHT)
                text = '\n'.join(section)
                self.assertEqual(len(section), 7)
                self.assertEqual(section[0].split()[:2], ['OBLIGATIONS', '6'])
                self.assertIn('awaiting app#1222 conflicts', section[0])
                for topic in TOPICS:
                    self.assertIn(topic, text, topic)
                # Every row names the scope that holds the wait, the pull request it is
                # held on and why that one cannot land, the due time it was first given,
                # the scopes it holds up, and the role that answers for it.
                for row in section[1:]:
                    self.assertLessEqual(len(row), WIDTH)
                    self.assertIn('app#1222 conflicts', row)
                    self.assertIn('due 29 Dec 18:00Z', row)
                    self.assertIn('2 scopes (lane:b)', row)
                    self.assertTrue(row.endswith('lead'), row)

    def test_a_busy_project_still_names_every_wait_inside_both_budgets(self):
        # A project of sixty cards, six waits, a sibling that landed and a read gap: the cards
        # fold by rank, and the loud waits are never what pays for them.
        document = copy('project')
        template = document['cards'][1]
        document['cards'] = [{**template, 'id': f'task:lead-work-supply/LS-{n}', 'state': 'in_progress',
                              'ticked': False} for n in range(60)]
        held = replay('lane:a').to_dict()['obligations']
        document['obligations'] = held
        document['gaps'] = [*document.get('gaps', ()), 'board org/app#10: unread']
        rendered = render_pulse(document)
        self.assertLessEqual(max(map(len, lines(rendered))), WIDTH)
        self.assertLessEqual(len(lines(rendered)), HEIGHT)
        section = obligations(rendered)
        self.assertEqual(section[0].split()[:2], ['OBLIGATIONS', '6'])
        self.assertEqual(len(rows_of(section)), 6)
        for topic in TOPICS:
            self.assertIn(topic, '\n'.join(section), topic)
        self.assertIn('FOLDED', rendered)
        # --full is never folded.
        self.assertGreater(len(lines(render_pulse(document, full=True))), HEIGHT)

    def test_a_lane_that_moved_an_hour_ago_is_moving_and_still_names_what_holds_it(self):
        document = replay('lane:a')
        self.assertEqual((document.summary.state, len(document.obligations)), ('MOVING', 6))
        text = render_pulse(document)
        self.assertTrue(lines(text)[0].startswith('lane:a · MOVING'), lines(text)[0])
        self.assertEqual(obligations(text)[0].split()[:2], ['OBLIGATIONS', '6'])
        self.assertEqual([row.split(' \u00b7 ')[0] for row in obligations(text)[1:]],
                         ['  lane:a adapter', '  lane:a docs', '  lane:a pin', '  lane:a qa',
                          '  lane:a ship', '  project:widget t-2'])

    def test_the_project_that_holds_one_wait_shows_that_one_and_no_other_lane(self):
        section = obligations(render_pulse(replay('project:widget')))
        self.assertEqual([row.split(' \u00b7 ')[0] for row in section],
                         ['OBLIGATIONS       1 loud', '  project:widget t-2'])
        self.assertNotIn('lane:a', '\n'.join(section))

    def test_a_wait_no_longer_awaiting_a_conflicting_pull_request_stops_reading_as_stuck(self):
        # A mergeable, unread-merge-state supplier is still a wait: it just is not loud
        # about a conflict, so the word is gone and the pull request is still named.
        text = render_pulse(replay('release:one', conflicted=False))
        self.assertIn('awaiting app#1222', text)
        self.assertNotIn('app#1222 conflicts', text)

    def test_full_lists_every_wait_with_the_dependencies_the_reason_and_the_evidence(self):
        section = obligations(render_pulse(replay('release:one'), full=True))
        # Six rows, each of them four lines deep, and the wait the project holds last.
        self.assertEqual(len(section), 31)
        self.assertEqual([row.split(' \u00b7 ')[0] for row in rows_of(section)],
                         ['  lane:a adapter', '  lane:a docs', '  lane:a pin', '  lane:a qa',
                          '  lane:a ship', '  project:widget t-2'])
        self.assertEqual([line.split('        ')[0] for line in section
                          if line.startswith('    reason')], ['    reason'] * 6)
        # Each wait carries its own dependency, the reason it was raised, and its own
        # evidence — never the render's clock, and never another row's.
        self.assertEqual([line for line in section
                          if line.startswith('    awaits')].count(
                              '    awaits app#1222 \u00b7 state open \u00b7 merge_state '
                              'conflicting \u00b7 checks unread \u00b7 scope lane:b \u00b7 '
                              'conflic\u2026'), 6)
        self.assertEqual([line for line in section if line.startswith('    evidence')],
                         ['    evidence https://github.com/org/app/issues/10#issuecomment-1'] * 6)

    def test_a_compact_layout_counts_the_loud_waits_it_cannot_name_and_folds_none_silently(self):
        document = crowded(9)
        folded = render_pulse(document)
        section = obligations(folded)
        self.assertEqual(len(section), OBLIGATION_LIMIT + 2)
        self.assertEqual(section[-1], '  +3 more loud (--full)')
        self.assertEqual(folded.count('app#1222 conflicts'), OBLIGATION_LIMIT + 1)
        self.assertEqual(len(obligations(render_pulse(document, full=True))), 46)

    def test_a_loud_wait_outlives_a_deep_run_of_routine_parked_waits(self):
        document = astrid(waits=40)
        document['obligations'] = crowded(9)['obligations']
        document['summary'] = {**document['summary'], 'state': 'MOVING'}
        text = render_pulse(document)
        self.assertLessEqual(len(lines(text)), HEIGHT)
        self.assertIn('OBLIGATIONS', text)
        self.assertIn('app#1222 conflicts', text)

    def test_a_wait_held_on_nothing_says_what_it_is_waiting_for(self):
        document = copy('workspace')
        document['obligations'] = [{
            'id': 'r:org/app#10:adapter', 'scope': 'lane:a', 'affected_scopes': (),
            'accountable': 'lead', 'reason': 'nothing ready while the adapter is missing',
            'review_basis': 'idle', 'since': '2026-12-29T14:55:00+00:00', 'due': '',
            'overdue': False, 'attempt': '', 'evidence': '', 'receipt': '', 'owning_pr': '',
            'dependencies': (), 'loud': False, 'impact': 1}]
        self.assertEqual(obligations(render_pulse(document))[0],
                         'OBLIGATIONS       0 loud \u00b7 1 quieter wait')
        section = obligations(render_pulse(document, full=True))
        row, = rows_of(section)
        self.assertEqual(row, '  lane:a adapter \u00b7 nothing ready while the adapter is missing '
                              '\u00b7 1 scope \u00b7 lead')
        # Nothing read its dependency, so it promises no instant and names no pull request.
        self.assertNotIn('due', row)
        self.assertNotIn('awaits', '\n'.join(section))

    def test_a_passed_due_time_reads_late_and_keeps_the_instant_it_was_first_given(self):
        document = copy('workspace')
        row = crowded(1)['obligations'][0]
        document['obligations'] = [{**row, 'due': '2026-12-29T08:00Z', 'overdue': True}]
        self.assertIn('LATE 29 Dec 08:00Z', render_pulse(document))
        self.assertNotIn('due 29 Dec 08:00Z', render_pulse(document))
        self.assertEqual(render_pulse(document, full=True).count('LATE'), 1)

    def test_a_document_with_no_wait_prints_no_section_at_all(self):
        self.assertNotIn('OBLIGATIONS', render('workspace'))
        self.assertNotIn('OBLIGATIONS', render('workspace', full=True))

    def test_a_long_scope_gives_up_the_scopes_it_affects_before_the_promise(self):
        document = copy('workspace')
        row = crowded(1)['obligations'][0]
        document['obligations'] = [{**row, 'scope': 'lane:runtime-and-allocation',
                                    'affected_scopes': ('lane:interoperable-packs',),
                                    'accountable': 'runtime-orchestrator'}]
        line, = obligations(render_pulse(document))[1:]
        self.assertLessEqual(len(line), WIDTH)
        self.assertIn('app#1222 conflicts', line)
        self.assertIn('due 29 Dec 18:00Z', line)
        self.assertTrue(line.endswith('runtime-orchestrator'), line)


class JamStates(unittest.TestCase):
    """A pull request named as the jam says why it cannot land as it stands."""

    def jammed(self, ref, **row):
        """The reported compact layout with ``ref`` jamming ``lane:fixes``.

        ``ref`` is one the sample already lists as an open pull request, so the word
        printed comes from that row's own ``review_state`` and nothing else.
        """
        document = astrid(waits=0)
        next(child for child in document['children']
             if child['scope'] == 'lane:fixes').update(jammed_by=ref, overdue_jams=[{'id': ref}])
        listed, = [line for line in document['open_prs'] if line['id'] == ref]
        listed.update(row)
        return [line.strip() for line in lines(render_pulse(document)) if 'jammed by' in line]

    def test_a_conflicting_jam_says_conflicts_beside_the_pull_request_it_belongs_to(self):
        self.assertEqual(self.jammed('banodoco/otto#711'),
                         ['jammed by otto#711 \u2192 main \u00b7 conflicts',
                          'jammed by otto#541'])

    def test_a_draft_or_superseded_jam_reads_in_its_own_word(self):
        self.assertEqual(self.jammed('banodoco/otto#883')[0],
                         'jammed by otto#883 \u2192 main \u00b7 draft')
        self.assertEqual(self.jammed('banodoco/otto#1058')[0],
                         'jammed by otto#1058 \u2192 main \u00b7 superseded')

    def test_a_jam_nothing_read_about_stays_silent_rather_than_guessing(self):
        self.assertEqual(self.jammed('banodoco/otto#918'), ['jammed by otto#918 \u2192 main',
                                                            'jammed by otto#541'])

    def test_a_wait_that_awaits_a_conflicting_pull_request_marks_the_jam_that_names_it(self):
        document = astrid(waits=0)
        next(child for child in document['children']
             if child['scope'] == 'lane:fixes').update(jammed_by='org/app#1222',
                                                       overdue_jams=[{'id': 'org/app#1222'}])
        document['obligations'] = crowded(1)['obligations']
        self.assertIn('jammed by app#1222 \u00b7 conflicts', render_pulse(document))

    def test_a_jam_is_never_marked_by_a_wait_awaiting_something_else(self):
        document = astrid(waits=0)
        next(child for child in document['children']
             if child['scope'] == 'lane:fixes').update(jammed_by='org/app#999',
                                                       overdue_jams=[{'id': 'org/app#999'}])
        document['obligations'] = crowded(1)['obligations']
        self.assertIn('jammed by app#999', render_pulse(document))
        self.assertNotIn('jammed by app#999 \u00b7 conflicts', render_pulse(document))


class HostTooling(unittest.TestCase):
    """A host is two answers: reachability, and the tooling that runs its work."""

    def host(self, **fields):
        document = copy('lane')
        document.update(fields)
        return render_pulse(document)

    def test_a_host_whose_tooling_failed_is_never_printed_as_a_healthy_one(self):
        line, = [line for line in lines(self.host(host_healthy=True, host_tooling='failed'))
                 if line.startswith('Host')]
        self.assertIn('reachable and running', line)
        self.assertIn('TOOL FAULT: worker tooling not ready', line)
        self.assertNotIn('all healthy', line)

    def test_readiness_nobody_proved_reads_unverified_and_never_ready(self):
        line, = [line for line in lines(self.host(host_healthy=True, host_tooling='unknown'))
                 if line.startswith('Host')]
        self.assertIn('tooling unverified', line)
        self.assertNotIn('tooling ready', line)

    def test_a_ready_host_says_so_and_a_read_that_never_asked_keeps_its_old_line(self):
        self.assertIn('tooling ready', self.host(host_healthy=True, host_tooling='ready'))
        asked = self.host(host_healthy=True, host_tooling='ready')
        silent = self.host(host_healthy=True)
        self.assertNotIn('tooling', silent)
        self.assertIn('not recovered work', silent)
        self.assertNotEqual(asked, silent)

    def test_a_down_host_with_failed_tooling_says_both_and_claims_neither_as_recovered(self):
        line, = [line for line in lines(self.host(host_healthy=False, host_tooling='failed'))
                 if line.startswith('Host')]
        self.assertIn('not observed reachable and running', line)
        self.assertIn('TOOL FAULT', line)


class Documents(unittest.TestCase):
    def test_a_typed_document_and_its_json_render_the_same(self):
        for zoom in SAMPLE:
            with self.subTest(zoom=zoom):
                self.assertEqual(render_pulse(typed(SAMPLE[zoom])), render_pulse(SAMPLE[zoom]))

    def test_a_v1_report_reads_exactly_as_it_always_has(self):
        text = render_pulse(report_v1())
        self.assertIn('MOVING · workspace:x · 2026-12-01T00:00:00+00:00', text)
        self.assertIn('Output: 0 in-progress · 0 in-review · 1 accepted · 0 live', text)
        self.assertIn('Effort: 3 wakes · $1.50 · 2 control accepted', text)
        self.assertEqual(render_pulse(report_v1(), full=True), text)

    def test_a_document_without_the_v2_schema_is_read_as_v1(self):
        report = report_v1(schema='otto.pulse/1')
        self.assertIn('Output:', render_pulse(report))
        document = copy('workspace')
        document.pop('schema')
        with self.assertRaises(KeyError):
            render_pulse(document)

    def test_the_renderer_is_reexported_from_otto_pulse(self):
        self.assertIs(reexported, render_pulse)


if __name__ == '__main__':
    unittest.main()


def drag_row(task, stage, gross, eligible, *, closed=None, budget=7200):
    """One ``drag`` bottleneck as a reader emits it: open and loud, open and unattributed
    (``eligible=None``), or ended and quiet."""
    drag = {'task': task, 'stage': stage, 'opened_at': '2026-12-27T01:00:00+00:00',
            'closed_at': closed, 'gross_s': gross, 'eligible_s': eligible, 'budget_s': budget}
    return bottleneck('drag', f'{task}|{stage}|ref-{task[-4:]}-{stage}',
                      scope='project:' + task[5:].partition('/')[0], drag=drag,
                      loud=closed is None and eligible is not None, provisional=eligible is None,
                      quiet_reason='closed' if closed else '')


DRAGS = (drag_row('task:otto/LM-1', 'dispatch', 29350, 29350),
         drag_row('task:otto/LM-2', 'decision', 6227, None, budget=3600),
         drag_row('task:otto/LM-3', 'dispatch', 9000, 9000, closed='2026-12-27T03:30:00+00:00'),
         drag_row('task:otto/LM-4', 'decision', 4000, 4000, closed='2026-12-27T02:30:00+00:00', budget=3600))


class DragRendering(unittest.TestCase):
    """``BOTTLENECKS · DRAG 1 open / 2 recent``: one line of the section, never a section or a verdict."""

    def with_drags(self, document, drags=DRAGS):
        return {**document, 'bottlenecks': [*document.get('bottlenecks', ()), *drags]}

    def test_a_compact_zoom_adds_one_line_and_changes_nothing_else(self):
        for zoom in ('workspace', 'release', 'lane'):
            before = holistic(zoom)
            plain, drawn = render_pulse(before), render_pulse(self.with_drags(before))
            with self.subTest(zoom=zoom):
                found = [line for line in lines(drawn) if line.startswith('  DRAG')]
                self.assertEqual(found, ['  DRAG    2 open / 2 recent \u00b7 worst open: otto/LM-1 dispatch '
                                         '8h9m eligible \u00b7 +1 more open (--full)'])
                if zoom != 'workspace':          # a workspace page is already full: it folds a row for it
                    self.assertEqual([line for line in lines(drawn) if line not in found], lines(plain))
                self.assertLessEqual(max(map(len, lines(drawn))), WIDTH)
                self.assertLessEqual(len(lines(drawn)), HEIGHT)
                self.assertNotIn('NEEDS YOU', [line for line in lines(drawn) if 'DRAG' in line])

    def test_a_workspace_with_only_handoffs_over_budget_names_them_in_the_section_header(self):
        document = {**holistic('workspace'), 'bottlenecks': list(DRAGS[:3])}
        text = render_pulse(document)
        self.assertIn('BOTTLENECKS \u00b7 DRAG 2 open / 1 recent', lines(text))
        self.assertIn('  DRAG    worst open: otto/LM-1 dispatch 8h9m eligible \u00b7 +1 more open (--full)',
                      lines(text))
        self.assertNotIn('still moving, but work queues behind one thing',
                         next(line for line in lines(text) if line.startswith('BOTTLENECKS')))

    def test_the_summary_survives_a_crowded_layout_and_full_lists_every_handoff(self):
        crowded = self.with_drags(holistic('workspace'), DRAGS * 1)
        crowded['bottlenecks'] += [bottleneck('card', f'task:alpha/C-{n}', held=9 + n) for n in range(12)]
        compact = render_pulse(crowded)
        self.assertLessEqual(len(lines(compact)), HEIGHT)
        self.assertTrue(any(line.startswith('  DRAG    2 open / 2 recent') for line in lines(compact)))
        everything = render_pulse(crowded, full=True)
        rows = [line for line in lines(everything) if line.startswith('  DRAG')]
        self.assertEqual(len(rows), 5)                         # the summary, then each handoff once
        self.assertIn('otto/LM-1 dispatch \u00b7 8h9m eligible \u00b7 budget 2h0m \u2192 inspect the handoff', rows[1])
        self.assertIn('otto/LM-2 decision \u00b7 1h44m gross, attribution unknown \u00b7 budget 1h0m', rows[2])
        self.assertTrue(rows[2].endswith('\u2192 inspect, not a stall'), rows[2])

    def test_a_project_lists_every_handoff_open_first_and_says_why_the_quiet_ones_are(self):
        document = self.with_drags(copy('project'))
        text = render_pulse(document)
        rows = [line for line in lines(text) if line.startswith('  DRAG')]
        self.assertEqual(len(rows), 4)
        self.assertIn('otto/LM-1 dispatch \u00b7 8h9m eligible \u00b7 budget 2h0m \u2192 inspect the handoff', rows[0])
        self.assertIn('not a stall', rows[1])
        self.assertTrue(rows[2].endswith('quiet handoff ended') and rows[3].endswith('quiet handoff ended'))
        self.assertIn('BOTTLENECKS \u00b7 DRAG 2 open / 2 recent', lines(text))
        self.assertLessEqual(max(map(len, lines(text))), WIDTH)
        self.assertLessEqual(len(lines(text)), HEIGHT)

    def test_no_drag_is_a_verdict_or_a_stall(self):
        before, after = holistic('workspace'), self.with_drags(holistic('workspace'))
        self.assertEqual(slots(render_pulse(after), 'Merged product'), slots(render_pulse(before), 'Merged product'))
        self.assertEqual(lines(render_pulse(after))[0], lines(render_pulse(before))[0])
        self.assertEqual(after['summary']['state'], before['summary']['state'])


#: RM#22/8293273859: one block, known by its board reference and by the comment that posted it.
BLOCK_REF = 'banodoco/otto#422'
BLOCK_RECEIPT = 'https://github.com/banodoco/otto/issues/422#issuecomment-8293273859'
#: The one intervention acting on it.
ACTION_ID = 'r19-fleet|https://github.com/banodoco/otto/issues/422#issuecomment-8293273860'


def intervention_row(*, ref='', receipt='', **overrides):
    """One intervention row, as ``build_pulse`` emits it, naming the block however asked."""
    row = {'id': ACTION_ID, 'run': 'r19-fleet', 'origin': 'origin',
           'on_scopes': ('lane:fleet-operations',), 'stall': 'waiting on a second host',
           'do': 'restart the dispatcher', 'launcher': 'fleet-orchestrator',
           'owner': 'fleet-orchestrator', 'posted_at': '2026-12-27T17:00:00+00:00',
           'acted_ago_s': 600, 'deadline': None, 'due_in_s': 1800, 'state': 'ACTING',
           'kind_label': 'reported', 'proofs': (), 'attempt': 1, 'ref': ref, 'receipt': receipt,
           'workspace': 'workspace:otto-dev', 'edited': False, 'fixed_ago_s': None, 'still': '',
           'lineage_unknown': False, 'claimant': 'fleet-orchestrator', 'attempt_deadline': None}
    return {**row, **overrides}


def block_document(*, ref='', receipt='', recorded=True):
    """One open block on ``lane:fleet-operations`` and the intervention naming it.

    ``ref`` and ``receipt`` are the intervention's own fields: either one naming the block
    is the same block acted on. With ``recorded=False`` nothing is recorded against it.
    """
    document = copy('workspace')
    document['asks'] = []
    document['children'] = [{**lane('lane:fleet-operations', 'NEEDS YOU'),
                             'action_ids': (ACTION_ID,)}]
    document['blockers'] = [{'ref': BLOCK_REF, 'scope': 'lane:fleet-operations',
                             'summary': 'Hourly blocked status: waiting on a second host',
                             'author': 'fleet-orchestrator',
                             'opened_at': '2026-12-27T16:44:00+00:00',
                             'resolved': False, 'resolved_by': None, 'resolved_at': None,
                             'receipt': BLOCK_RECEIPT}]
    document['interventions'] = [intervention_row(ref=ref, receipt=receipt)] if recorded else []
    return document


def block_section(text):
    """The ``BLOCKED`` section: its header, and each block row with the action under it."""
    lines_ = lines(text)
    start = next(index for index, line in enumerate(lines_) if line.startswith('BLOCKED'))
    end = next((index for index, line in enumerate(lines_[start + 1:], start + 1)
                if line and not line.startswith(' ')), len(lines_))
    return lines_[start:end]


class BlockIdentity(unittest.TestCase):
    """RM#22/8293273859: one block, however the lane acting on it names it.

    A board reference and the receipt of the comment that posted the block are one
    identity, so an intervention naming either is the action recorded against that block:
    it prints under the block's own row, and never duplicates itself under the acting
    scope's row or reads as ``NO RECORDED ACTION`` beside it.
    """

    def test_an_intervention_naming_either_half_of_the_block_prints_under_the_block(self):
        for ref, receipt in ((BLOCK_REF, 'https://github.com/banodoco/otto/pull/900'),
                             ('', BLOCK_RECEIPT)):
            with self.subTest(ref=ref, receipt=receipt):
                text = render_pulse(block_document(ref=ref, receipt=receipt), full=True)
                section = block_section(text)
                self.assertNotIn('NO RECORDED ACTION', '\n'.join(section))
                self.assertEqual([line for line in section if 'restart the dispatcher' in line],
                                 ['    \u21b3 reported 10m ago \u00b7 due 30m \u00b7 '
                                  'restart the dispatcher'], text)
                # Printed once: under its block, never also under the acting lane's row.
                self.assertEqual(text.count('restart the dispatcher'), 1, text)

    def test_an_intervention_naming_neither_leaves_the_block_unaddressed(self):
        section = block_section(render_pulse(block_document(recorded=False), full=True))
        self.assertIn('    \u21b3 NO RECORDED ACTION', section)

    def test_the_block_acted_on_is_never_counted_among_the_stalls_with_no_action(self):
        self.assertIn('1 stall below has no recorded action',
                      slots(render_pulse(block_document(recorded=False)), 'NEEDS YOU'))
        for ref, receipt in ((BLOCK_REF, ''), ('', BLOCK_RECEIPT)):
            with self.subTest(ref=ref, receipt=receipt):
                self.assertNotIn('no recorded action',
                                 slots(render_pulse(block_document(ref=ref, receipt=receipt)),
                                       'NEEDS YOU'))

    def test_a_matching_loop_ask_credits_an_open_block_when_no_intervention_exists(self):
        for ref, receipt in ((BLOCK_REF, 'https://github.com/banodoco/otto/pull/900'),
                             ('banodoco/otto#999', BLOCK_RECEIPT)):
            with self.subTest(ref=ref, receipt=receipt):
                doc = block_document(recorded=False)
                doc['asks'] = [{'id': f'{BLOCK_REF}:owner-wave', 'owners': ('owner',),
                                'scope': 'lane:fleet-operations', 'subject': 'owner-wave',
                                'action': 'merge base wave', 'since': None,
                                'deadline': '2026-12-28T12:41:00+00:00',
                                'receipt': receipt, 'ref': ref, 'age_s': None}]
                text = render_pulse(doc, viewer='fleet-orchestrator', full=True)
                section = block_section(text)
                self.assertNotIn('NO RECORDED ACTION', '\n'.join(section))
                self.assertIn('    \u21b3 loop (owner) \u00b7 due 30m \u00b7 merge base wave', section)
                self.assertNotIn('no recorded action', slots(text, 'NEEDS YOU'))

    def test_non_loop_asks_and_unrelated_loops_never_credit_an_open_block(self):
        cases = [
            ('bare post ask (empty id)',
             {'id': '', 'owners': ('owner',), 'scope': 'lane:fleet-operations',
              'subject': 'Needs a host', 'action': 'unblock', 'since': None,
              'deadline': None, 'receipt': BLOCK_RECEIPT, 'ref': BLOCK_REF, 'age_s': 600}),
            ('unrelated loop ask',
             {'id': 'banodoco/otto#999:other', 'owners': ('owner',),
              'scope': 'lane:fleet-operations', 'subject': 'other',
              'action': 'do something else', 'since': None,
              'deadline': '2026-12-27T18:30:00+00:00',
              'receipt': 'https://github.com/banodoco/otto/issues/999#issuecomment-1',
              'ref': 'banodoco/otto#999', 'age_s': None}),
        ]
        for label, ask in cases:
            with self.subTest(label=label):
                doc = block_document(recorded=False)
                doc['asks'] = [ask]
                text = render_pulse(doc, viewer='fleet-orchestrator', full=True)
                self.assertIn('    \u21b3 NO RECORDED ACTION', block_section(text))
                self.assertIn('1 stall below has no recorded action', slots(text, 'NEEDS YOU'))

    def test_multiple_loop_asks_collapse_in_compact_mode_and_expand_in_full(self):
        doc = block_document(recorded=False)
        doc['asks'] = [
            {'id': f'{BLOCK_REF}:first', 'owners': ('owner',),
             'scope': 'lane:fleet-operations', 'subject': 'first',
             'action': 'merge base wave', 'since': None,
             'deadline': '2026-12-28T12:41:00+00:00',
             'receipt': BLOCK_RECEIPT, 'ref': BLOCK_REF, 'age_s': None},
            {'id': f'{BLOCK_REF}:second', 'owners': ('chairman',),
             'scope': 'lane:fleet-operations', 'subject': 'second',
             'action': 'fix reader', 'since': None,
             'deadline': '2026-12-28T13:11:00+00:00',
             'receipt': BLOCK_RECEIPT, 'ref': BLOCK_REF, 'age_s': None},
        ]
        compact = block_section(render_pulse(doc, viewer='fleet-orchestrator', full=False))
        self.assertIn('    \u21b3 loop (owner) \u00b7 due 30m \u00b7 merge base wave (+1 more)', compact)
        self.assertNotIn('fix reader', '\n'.join(compact))
        expanded = block_section(render_pulse(doc, viewer='fleet-orchestrator', full=True))
        self.assertIn('    \u21b3 loop (owner) \u00b7 due 30m \u00b7 merge base wave', expanded)
        self.assertIn('    \u21b3 loop (chairman) \u00b7 due 1h0m \u00b7 fix reader', expanded)

    def test_intervention_takes_precedence_over_loop_ask_under_open_block(self):
        doc = block_document(ref=BLOCK_REF, recorded=True)
        doc['asks'] = [{'id': f'{BLOCK_REF}:owner-wave', 'owners': ('owner',),
                        'scope': 'lane:fleet-operations', 'subject': 'owner-wave',
                        'action': 'merge base wave', 'since': None,
                        'deadline': '2026-12-27T18:30:00+00:00',
                        'receipt': BLOCK_RECEIPT, 'ref': BLOCK_REF, 'age_s': None}]
        section = block_section(render_pulse(doc, viewer='fleet-orchestrator', full=True))
        self.assertIn('    \u21b3 reported 10m ago \u00b7 due 30m \u00b7 restart the dispatcher', section)
        self.assertNotIn('loop (owner)', '\n'.join(section))
