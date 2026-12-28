"""``otto.pulse/2``: the sample each reader builds against stays the shape the types declare."""
from __future__ import annotations

from dataclasses import fields
from datetime import timedelta
import json
from pathlib import Path
import unittest

from otto.pulse import duration
from otto.pulse_events import (CARD_STATES, CHANGE_ROW_KEYS, CHECKPOINT_STATES, PORTFOLIO_SCHEMA,
                               REVIEW_STATES, SCOPE_KINDS, STATES, VERDICTS, AskItem, BlockerItem,
                               CardCheckpoint, CardRow, ChildRow, PortfolioDocument,
                               PortfolioWorkspaceRow, PulseV2, StaleWait, WindowCounts, change_row)
from otto.surfaces import Change, instant

SAMPLE = json.loads((Path(__file__).parent / 'fixtures/pulse_v2_sample.json').read_text(encoding='utf-8'))


def change(row):
    """A change row read back through :class:`Change`, as a reader would emit it."""
    values = {field.name: row[field.name] for field in fields(Change) if field.name in CHANGE_ROW_KEYS}
    return Change(**{**values, 'at': instant(row['at'])})


def child(row):
    ids = {key: tuple(row[key]) for key in ('landed_for_others', 'card_ids', 'in_progress_card_ids')}
    return ChildRow(**{**row, **ids, 'windows': tuple(WindowCounts(**counts) for counts in row['windows'])})


def parse(document):
    values = {key: value for key, value in document.items() if key != 'schema'}
    values.update(
        windows=tuple(values['windows']), gaps=tuple(values['gaps']),
        summary=child(values['summary']), children=tuple(map(child, values['children'])),
        changes=tuple(change_row(change(row), owner=row['owner']) for row in values['changes']),
        open_prs=tuple({**change_row(change(row), owner=row['owner']), 'note': row['note'],
                        'review_state': row['review_state']} for row in values['open_prs']),
        asks=tuple(AskItem(**{**row, 'owners': tuple(row['owners'])}) for row in values['asks']))
    for table, kind in (('blockers', BlockerItem), ('stale_waits', StaleWait), ('cards', CardRow),
                        ('checkpoints', CardCheckpoint)):
        values[table] = tuple(kind(**row) for row in values[table])
    return PulseV2(**values)


def card_id(point):
    """The ``cards`` id a checkpoint moves."""
    return f"task:{point['project'].removeprefix('project:')}/{point['card']}"


def project_of(scope):
    """``project:<slug>`` for a project or task scope."""
    if scope and scope.startswith('task:'):
        return 'project:' + scope.removeprefix('task:').partition('/')[0]
    return scope


def counts_for(document, row, change_row):
    """Whether ``row`` counts this change: the ownership rule of ``otto.pulse_events``."""
    scope, kind = row['scope'], row['kind']
    if kind == 'workspace':
        return True
    if kind == 'release':  # a subtotal of the rows placed under it
        return any(counts_for(document, child_row, change_row) for child_row in document['children']
                   if child_row['parent'] == scope)
    if kind == 'unplaced':
        releases = {r['scope'] for r in document['children'] if r['kind'] == 'release'}
        named = change_row['release'] if change_row['release'] in releases else None
        return change_row['owner'] is None and (not releases or named == row['parent'])
    if kind == 'project' and (scope != document['scope'] or change_row['owner'] != scope):
        return project_of(change_row['scope']) == scope
    return change_row['owner'] == scope


class PulseV2Contract(unittest.TestCase):
    def test_every_zoom_round_trips_through_the_frozen_types(self):
        self.assertEqual(set(SAMPLE), {'workspace', 'lane', 'project'})
        for zoom, document in SAMPLE.items():
            with self.subTest(zoom=zoom):
                emitted = parse(document).to_json()
                self.assertEqual(json.loads(emitted), document)
                self.assertEqual(document['summary']['scope'], document['scope'])
                self.assertLess(len(emitted.encode()), 100_000)

    def test_rows_use_the_declared_vocabulary_and_window_order(self):
        for zoom, document in SAMPLE.items():
            spans = [duration(window) for window in document['windows']]
            self.assertEqual(spans, sorted(spans))
            for row in (document['summary'], *document['children']):
                with self.subTest(zoom=zoom, scope=row['scope']):
                    self.assertIn(row['state'], STATES)
                    self.assertIn(row['kind'], SCOPE_KINDS)
                    self.assertEqual([w['window'] for w in row['windows']],
                                     document['windows'] if row['active'] else [])
                    for narrow, wide in zip(row['windows'], row['windows'][1:]):
                        for key, value in narrow.items():
                            if isinstance(value, int) and not isinstance(value, bool):
                                self.assertLessEqual(value, wide[key], key)
            for point in document['checkpoints']:
                self.assertIn(point['state'], CHECKPOINT_STATES)
                self.assertIn(point['verdict'], (None, *VERDICTS))
                self.assertEqual(point['verdict'] is None, point['state'] != 'reviewed')

    def test_each_change_is_stored_once_and_every_reference_resolves(self):
        for zoom, document in SAMPLE.items():
            with self.subTest(zoom=zoom):
                rows = [*document['changes'], *document['open_prs']]
                by_id = {row['id']: row for row in rows}
                self.assertEqual(len(by_id), len(rows))
                self.assertEqual(document['summary']['open_prs'], len(document['open_prs']))
                if document['children']:
                    self.assertEqual(sum(row['open_prs'] for row in document['children']
                                         if row['kind'] != 'release'), len(document['open_prs']))
                merged_at = [instant(row['at']) for row in document['changes']]
                self.assertEqual(merged_at, sorted(merged_at, reverse=True))
                for point in document['checkpoints']:
                    if point['pr']:
                        self.assertIn(point['pr'], by_id)
                for row in (document['summary'], *document['children']):
                    for key in row['landed_for_others']:
                        self.assertNotEqual(by_id[key]['owner'], row['scope'])

    def test_merge_counts_reconcile_with_the_change_table(self):
        for zoom, document in SAMPLE.items():
            end = instant(document['generated_at'])
            for row in (document['summary'], *document['children']):
                if not row['active']:
                    self.assertFalse([c for c in document['changes'] if counts_for(document, row, c)])
                for counts in row['windows']:
                    since = end - timedelta(seconds=duration(counts['window']))
                    merged = [c for c in document['changes']
                              if since <= instant(c['at']) < end and counts_for(document, row, c)]
                    product = [c for c in merged if c['role'] == 'deliverable']
                    with self.subTest(zoom=zoom, scope=row['scope'], window=counts['window']):
                        self.assertEqual(counts['merged_product'], len(product))
                        self.assertEqual(counts['merged_records'], len(merged) - len(product))
                        self.assertEqual(counts['merged_main'] + counts['merged_release'], len(product))

    def test_every_row_opens_to_its_cards_without_another_read(self):
        for zoom, document in SAMPLE.items():
            cards = {card['id']: card for card in document['cards']}
            self.assertEqual(len(cards), len(document['cards']))
            self.assertLessEqual({card['state'] for card in cards.values()}, set(CARD_STATES))
            self.assertLessEqual({card_id(point) for point in document['checkpoints']}, set(cards))
            end = instant(document['generated_at'])
            for row in (document['summary'], *document['children']):
                with self.subTest(zoom=zoom, scope=row['scope']):
                    self.assertLessEqual(set(row['card_ids']), set(cards))
                    running = [key for key in row['card_ids'] if cards[key]['state'] == 'in_progress']
                    if row['in_progress_cards'] is None:
                        self.assertEqual(row['in_progress_card_ids'], [])
                    else:
                        self.assertEqual(row['in_progress_card_ids'], running)
                        self.assertEqual(row['in_progress_cards'], len(running))
                    for counts in row['windows']:
                        since = end - timedelta(seconds=duration(counts['window']))
                        seen = [p for p in document['checkpoints']
                                if since <= instant(p['at']) < end and card_id(p) in row['card_ids']]
                        for state in ('started', 'landed', 'ticked'):
                            if counts[f'cards_{state}'] is not None:
                                self.assertEqual(counts[f'cards_{state}'], len(
                                    {card_id(p) for p in seen if p['state'] == state}), state)
                        for verdict in VERDICTS:
                            self.assertEqual(counts[f'verdicts_{verdict.lower()}'],
                                             sum(p['verdict'] == verdict for p in seen), verdict)

    def test_the_document_and_rows_carry_the_frozen_new_fields(self):
        self.assertLessEqual({'started_known', 'omitted'}, {field.name for field in fields(PulseV2)})
        self.assertIn('jammed_by', {field.name for field in fields(ChildRow)})
        self.assertIsNone(CardCheckpoint(card='UP-6', project='project:x', state='started').at)
        for zoom, document in SAMPLE.items():
            with self.subTest(zoom=zoom):
                self.assertIn(document['started_known'], (True, False))
                self.assertEqual(document['omitted'], {})
                for row in (document['summary'], *document['children']):
                    self.assertIsNone(row['jammed_by'])
                for row in document['open_prs']:
                    self.assertIn(row['review_state'], REVIEW_STATES)

    def test_started_known_reads_the_summarys_own_coverage(self):
        for zoom, document in SAMPLE.items():
            with self.subTest(zoom=zoom):
                unknown = [counts for counts in document['summary']['windows']
                           if counts['cards_started'] is None]
                self.assertEqual(document['started_known'], not unknown)

    def test_an_ask_names_its_lead_and_the_watchers_beyond_it(self):
        for zoom, document in SAMPLE.items():
            for row in document['asks']:
                with self.subTest(zoom=zoom, subject=row['subject']):
                    self.assertEqual(row['lead'], row['owners'][0])
                    self.assertEqual(row['watchers'], row['owners'][1:])
        ask = AskItem(owners=('owner', 'otto-lead', 'chairman'), scope=None, subject='s', action='merge')
        self.assertEqual((ask.lead, ask.watchers), ('owner', ('otto-lead', 'chairman')))
        named = AskItem(owners=('owner', 'otto-lead'), scope=None, subject='s', action='merge',
                        lead='chairman', watchers=('otto-lead',))
        self.assertEqual((named.lead, named.watchers), ('chairman', ('otto-lead',)))
        unowned = AskItem(owners=(), scope=None, subject='s', action='merge')
        self.assertEqual((unowned.lead, unowned.watchers), ('', ()))

    def test_a_row_may_be_a_release_or_an_unplaced_piece(self):
        self.assertLessEqual({'release', 'unplaced'}, set(SCOPE_KINDS))
        self.assertIn('unplaced', [row['kind'] for row in SAMPLE['workspace']['children']])
        release = child({**SAMPLE['workspace']['summary'], 'scope': 'release:extensions',
                         'kind': 'release', 'parent': None})
        document = PulseV2(scope='workspace:otto-dev',
                           generated_at=SAMPLE['workspace']['generated_at'],
                           windows=tuple(SAMPLE['workspace']['windows']), summary=release)
        self.assertEqual(json.loads(document.to_json())['summary']['kind'], 'release')

    def test_a_trimmed_copy_counts_every_row_it_dropped(self):
        rows = tuple({**dict.fromkeys(CHANGE_ROW_KEYS, ''), 'id': f'banodoco/otto#{2000 + index}',
                      'pr_number': 2000 + index, 'title': 'a merge this read listed'} for index in
                     range(600))
        document = PulseV2(scope='workspace:otto-dev',
                           generated_at=SAMPLE['workspace']['generated_at'],
                           windows=tuple(SAMPLE['workspace']['windows']),
                           summary=child(SAMPLE['workspace']['summary']), changes=rows)
        emitted = json.loads(document.to_json())
        self.assertLess(len(document.to_json().encode()), 100_000)
        self.assertEqual(emitted['omitted'], {'changes': len(rows) - len(emitted['changes'])})

    def test_a_portfolio_keeps_its_workspaces_and_counts_the_rows_it_drops(self):
        self.assertEqual(PORTFOLIO_SCHEMA, 'otto.pulse.portfolio/1')
        self.assertEqual([field.name for field in fields(PortfolioWorkspaceRow)],
                         ['workspace', 'repo', 'status', 'verdict', 'merged_product', 'merged_records',
                          'open_prs', 'asks_for_viewer', 'stalls', 'pieces_active', 'error', 'board',
                          'boards_unread'])
        self.assertEqual([field.name for field in fields(PortfolioDocument)],
                         ['as_of', 'read_s', 'windows', 'viewer', 'complete', 'workspaces', 'asks',
                          'stalls', 'gaps', 'omitted', 'inboxes_unread', 'watching',
                          'interventions', 'interventions_unread'])
        workspaces = tuple(PortfolioWorkspaceRow(workspace=f'workspace:w{index}', repo='banodoco/otto',
                                                 status='ok', verdict='MOVING', merged_product=index)
                           for index in range(20))
        asks = tuple({'workspace': f'workspace:w{index % 20}', 'id': f'loop:{index}',
                      'subject': 'a named obligation', 'action': 'merge it'} for index in range(400))
        document = PortfolioDocument(as_of=SAMPLE['workspace']['generated_at'], read_s=4.2,
                                     windows=tuple(SAMPLE['workspace']['windows']), viewer='owner',
                                     complete=True, workspaces=workspaces, asks=asks)
        self.assertEqual(document.to_dict()['schema'], PORTFOLIO_SCHEMA)
        text = document.to_json(max_bytes=8_000)
        emitted = json.loads(text)
        self.assertLess(len(text.encode()), 8_000)
        self.assertEqual([row['workspace'] for row in emitted['workspaces']],
                         [row.workspace for row in workspaces])
        self.assertEqual(emitted['omitted'], {'asks': len(asks) - len(emitted['asks'])})

    def test_a_change_refuses_an_unknown_attribution_basis(self):
        with self.assertRaises(ValueError):
            Change('r#1', 'live', instant('2026-12-28T00:00:00Z'), attribution_basis='title')


if __name__ == '__main__':
    unittest.main()
