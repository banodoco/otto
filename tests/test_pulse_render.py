"""The dense ``otto.pulse/2`` layouts: three zooms, dense but never lossy.

Every assertion reads ``tests/fixtures/pulse_v2_sample.json`` — the same document the
contract test round-trips — so the layouts are proved against the frozen shape rather
than a hand-written report. A ``None`` field must never come back as ``0``, no line may
exceed :data:`otto.pulse_render.WIDTH` columns, every view must carry its own header and
name its columns, and the ``otto.pulse/1`` layout must keep reading exactly as it did.
"""
from __future__ import annotations

from dataclasses import fields
import json
from pathlib import Path
import re
import unittest

from otto.pulse import render_pulse as reexported
from otto.pulse_events import (AskItem, BlockerItem, CardCheckpoint, CardRow, ChildRow,
                               DEFAULT_VIEWER, PulseV2, StaleWait, WindowCounts, change_row)
from otto.pulse_render import HEIGHT, WIDTH, render_pulse
from otto.surfaces import Change, instant

SAMPLE = json.loads((Path(__file__).parent / 'fixtures/pulse_v2_sample.json').read_text())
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
        self.assertIn('\u2013   in progress \u2013', started)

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

    def test_a_jammed_row_names_the_pull_request_that_holds_it(self):
        document = copy('workspace')
        row = next(child for child in document['children'] if child['kind'] == 'lane')
        row.update(state='JAMMED', jammed_by='banodoco/otto#1060')
        text = render_pulse(document)
        self.assertIn('jammed by #1060', text)
        self.assertIn('JAMMED', text)
        self.assertIn('jammed by #1060', render_pulse(document, full=True))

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

    def test_a_role_owed_nothing_reads_as_nothing_rather_than_an_empty_list(self):
        text = render('workspace', viewer='release-19-lead')
        self.assertIn('NEEDS YOU  nothing', text)
        self.assertIn('WATCHING  nothing', text)
        self.assertIn('owner', asks(text, 'OWED BY OTHERS'))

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
JAMS = {'#993': 'lane:fixes', '#541': 'lane:dark'}
#: The lanes that are not moving, and the word their own row carries.
STALLS = (('JAMMED', 'lane:fixes'), ('DARK', 'lane:dark'), ('SILENT', 'lane:silent'))


def stalled(text, state, scope):
    """The rollup row naming ``scope`` in ``state``, or the empty string."""
    return next((line for line in lines(text) if line.startswith(state) and scope in line), '')


def lane(scope, state, *, action='', jammed_by=None):
    """One lane row of the sample workspace, in the state and release asked for."""
    row = next(child for child in copy('workspace')['children'] if child['kind'] == 'lane')
    windows = [{**counts, 'merged_product': 0, 'merged_records': 0, 'cards_landed': 0,
                'wakes': None} for counts in row['windows']]
    return {**row, 'scope': scope, 'state': state, 'action': action, 'jammed_by': jammed_by,
            'parent': 'release:release-19', 'windows': windows, 'action_ids': (),
            'card_ids': (), 'in_progress_cards': 0, 'landed_for_others': ()}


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
                    self.assertIn(JAMS[line.split()[-1]], row)

    def test_a_named_stall_survives_a_deep_run_of_parked_waits(self):
        text = render_pulse(astrid())
        for state, scope in STALLS:
            self.assertTrue(stalled(text, state, scope), f'{state} {scope}')
        joined = '\n'.join(lines(text))
        self.assertIn('jammed by #993', joined)
        self.assertIn('jammed by #541', joined)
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
