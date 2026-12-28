"""The dense ``otto.pulse/2`` layouts: three zooms, dense but never lossy.

Every assertion reads ``tests/fixtures/pulse_v2_sample.json`` — the same document the
contract test round-trips — so the layouts are proved against the frozen shape rather
than a hand-written report. A ``None`` field must never come back as ``0``, no line may
exceed :data:`otto.pulse_render.WIDTH` columns, and the ``otto.pulse/1`` layout must
keep reading exactly as it did.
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
from otto.pulse_render import WIDTH, render_pulse
from otto.surfaces import Change, instant

SAMPLE = json.loads((Path(__file__).parent / 'fixtures/pulse_v2_sample.json').read_text())
CLOCK = re.compile(r'\d{2}:\d{2}[.:]\d')


def render(zoom, **kwargs):
    return render_pulse(SAMPLE[zoom], **kwargs)


def lines(text):
    return text.splitlines()


def head(text, marker='WAITING ON'):
    """Everything before ``marker``, so ``NEEDS YOU`` can be read on its own."""
    return text[:text.index(marker)]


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
    values['open_prs'] = tuple({**change_row(change(row), owner=row['owner']), 'note': row['note']}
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
        document = json.loads(json.dumps(SAMPLE['workspace']))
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
        self.assertIn('12:07Z', render('workspace'))

    def test_unread_numbers_read_as_unknown_and_never_as_zero(self):
        text = render('workspace')
        self.assertNotIn('None', text)
        started = next(line for line in lines(text) if line.startswith('Cards started'))
        self.assertIn('Cards started         \u2013     \u2013     \u2013   in progress 3', started)
        self.assertIn('ticked \u2013', started)
        # ``in_progress_cards`` is ``None`` on the unplaced row: unread, so ``–``, not ``0``.
        unplaced = next(line for line in lines(text) if 'unplaced' in line)
        self.assertIn('\u2013\u2013', unplaced.replace(' ', ''))
        self.assertIsNone(SAMPLE['workspace']['children'][-1]['in_progress_cards'])

    def test_open_pull_requests_are_split_and_the_stale_backlog_is_named(self):
        line = next(line for line in lines(render('workspace')) if line.startswith('Open PRs now'))
        self.assertEqual(line, 'Open PRs now      18 · 10 product / 8 records'
                               ' · stale backlog 14 · oldest #711 6d17h')

    def test_a_partial_window_marks_every_number_a_lower_bound(self):
        document = json.loads(json.dumps(SAMPLE['workspace']))
        document['summary']['windows'][-1]['partial'] = True
        text = render_pulse(document)
        self.assertIn('\u226563', text)
        self.assertIn('records 0 / 0 / \u226513', text)
        self.assertIn('Wakes                 6    22  \u2265143', text)
        self.assertIn('ACCEPT 0 / 0 / \u22654', text)
        self.assertIn('landed \u226529', text)

    def test_an_unread_tick_state_reads_as_not_available(self):
        document = json.loads(json.dumps(SAMPLE['project']))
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


class Roles(unittest.TestCase):
    def test_the_viewer_switch_moves_an_ask_between_the_two_headings(self):
        owner = render('workspace', viewer='owner')
        self.assertIn('#1060', head(owner))
        chairman = render('workspace', viewer='chairman')
        self.assertNotIn('#1060', head(chairman))
        self.assertIn('owner', chairman[chairman.index('WAITING ON'):])
        self.assertIn('#422', head(chairman))

    def test_the_documents_own_reader_is_the_default(self):
        self.assertEqual(render('workspace'), render('workspace', viewer=DEFAULT_VIEWER))
        self.assertEqual(render('workspace'), render('workspace', viewer=SAMPLE['workspace']['viewer']))
        self.assertEqual(render_pulse(typed(SAMPLE['workspace'])),
                         render_pulse(SAMPLE['workspace'], viewer=DEFAULT_VIEWER))

    def test_a_role_owed_nothing_reads_as_nothing_rather_than_an_empty_list(self):
        text = render('workspace', viewer='release-19-lead')
        self.assertIn('NEEDS YOU  nothing', text)
        self.assertIn('owner', text[text.index('WAITING ON'):])

    def test_full_lists_every_ask_of_the_viewer(self):
        text = head(render('workspace', viewer='owner', full=True))
        text = text[text.index('NEEDS YOU'):]
        self.assertNotIn('more (--full)', text)
        for ref in ('#133', '#176', '#1045'):
            self.assertIn(ref, text)
        self.assertEqual(sum(1 for line in lines(text) if line.startswith('  #')), 22)


class Drills(unittest.TestCase):
    def test_full_expands_quiet_scopes(self):
        quiet = 'lane:runtime-and-allocation'
        self.assertNotIn(quiet, render('workspace'))
        self.assertIn('+2 quiet scopes (--full)', render('workspace'))
        self.assertIn(quiet, render('workspace', full=True))
        self.assertIn('release:workspace-delivery', render('workspace', full=True))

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
        self.assertIn('in_progress  GO on #175 12:09', text)
        self.assertIn('PK-4b-semantic landed       #1054 06:42', text)
        self.assertNotIn('GO on #175', render('workspace'))

    def test_the_lane_layout_shows_projects_and_labels_a_borrowed_row(self):
        text = render('lane')
        self.assertIn('PROJECT', text)
        self.assertIn('interoperable-packs', text)
        self.assertIn('cost-accounting (for others)', text)
        self.assertIn('ACCEPT 1 · HOLD 1', text)
        self.assertIn('OPEN  3 pull requests', text)
        self.assertIn('draft', text)
        self.assertIn('landed for others: #1028 #1037', render('workspace'))

    def test_the_document_scope_selects_the_layout(self):
        self.assertTrue(render('lane').startswith('lane:pack-integration · NEEDS YOU'))
        self.assertTrue(render('project').startswith('project:lead-work-supply · MOVING (24h)'))
        release = json.loads(json.dumps(SAMPLE['workspace']))
        release['scope'] = release['summary']['scope'] = 'release:extensions'
        release['summary'] = {**release['summary'], 'kind': 'release'}
        self.assertTrue(render_pulse(release).startswith('release:extensions · MOVING'))

    def test_the_project_layout_shows_checkpoints_ticked_and_stale_waits(self):
        text = render('project')
        self.assertIn('CARD / STATE / EVIDENCE', text)
        self.assertIn('LS-RS1         reviewed     #1031 02:07', text)
        self.assertIn('HOLD', text)
        self.assertIn('Ticked 6/6', text)
        self.assertIn('+4 landed (--full)', text)
        self.assertIn('STALE WAIT  plan.md still waits on #999, merged 27 Dec 20:20Z → update record', text)
        table = lines(render('project', full=True))
        start = table.index('CARD / STATE / EVIDENCE')
        self.assertEqual(sum(1 for line in table[start:] if line.startswith('  LS-')), 6)
        # A bare tick is never the evidence: the landed row keeps its own proof.
        self.assertIn('  LS-1           landed       GO 21:38 → #1023 00:21', table)
        self.assertIn('  LS-R           reviewed     #1050 06:08  ACCEPT', table)

    def test_an_open_block_is_reported_and_a_resolved_one_is_folded(self):
        document = json.loads(json.dumps(SAMPLE['lane']))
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
        document = json.loads(json.dumps(SAMPLE['workspace']))
        document.pop('schema')
        with self.assertRaises(KeyError):
            render_pulse(document)

    def test_the_renderer_is_reexported_from_otto_pulse(self):
        self.assertIs(reexported, render_pulse)


if __name__ == '__main__':
    unittest.main()
