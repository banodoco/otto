"""``otto.pulse/2``: the sample each reader builds against stays the shape the types declare."""
from __future__ import annotations

from dataclasses import fields
from datetime import timedelta
import json
from pathlib import Path
import unittest

from otto.pulse import duration
from otto.pulse_events import (CHANGE_ROW_KEYS, CHECKPOINT_STATES, SCOPE_KINDS, STATES, VERDICTS,
                               BlockerItem, CardCheckpoint, ChildRow, OwnerNeed, PulseV2, StaleWait,
                               WindowCounts, change_row)
from otto.surfaces import Change, instant

SAMPLE = json.loads((Path(__file__).parent / 'fixtures/pulse_v2_sample.json').read_text(encoding='utf-8'))


def change(row):
    """A change row read back through :class:`Change`, as a reader would emit it."""
    values = {field.name: row[field.name] for field in fields(Change) if field.name in CHANGE_ROW_KEYS}
    return Change(**{**values, 'at': instant(row['at'])})


def child(row):
    return ChildRow(**{**row, 'windows': tuple(WindowCounts(**counts) for counts in row['windows']),
                       'landed_for_others': tuple(row['landed_for_others'])})


def parse(document):
    values = {key: value for key, value in document.items() if key != 'schema'}
    values.update(
        windows=tuple(values['windows']), gaps=tuple(values['gaps']),
        summary=child(values['summary']), children=tuple(map(child, values['children'])),
        changes=tuple(change_row(change(row), owner=row['owner']) for row in values['changes']),
        open_prs=tuple({**change_row(change(row), owner=row['owner']), 'note': row['note']}
                       for row in values['open_prs']))
    for table, kind in (('needs_you', OwnerNeed), ('blockers', BlockerItem),
                        ('stale_waits', StaleWait), ('checkpoints', CardCheckpoint)):
        values[table] = tuple(kind(**row) for row in values[table])
    return PulseV2(**values)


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
    if kind == 'unplaced':
        return change_row['owner'] is None
    if kind == 'project' and (scope != document['scope'] or change_row['owner'] != scope):
        return project_of(change_row['scope']) == scope
    return change_row['owner'] == scope


class PulseV2Contract(unittest.TestCase):
    def test_every_zoom_round_trips_through_the_frozen_types(self):
        self.assertEqual(set(SAMPLE), {'workspace', 'lane', 'project'})
        for zoom, document in SAMPLE.items():
            with self.subTest(zoom=zoom):
                self.assertEqual(json.loads(json.dumps(parse(document).to_dict())), document)
                self.assertEqual(document['summary']['scope'], document['scope'])
                self.assertLess(len(json.dumps(document).encode()), 100_000)

    def test_rows_use_the_declared_vocabulary_and_window_order(self):
        for zoom, document in SAMPLE.items():
            spans = [duration(window) for window in document['windows']]
            self.assertEqual(spans, sorted(spans))
            for row in (document['summary'], *document['children']):
                with self.subTest(zoom=zoom, scope=row['scope']):
                    self.assertIn(row['state'], STATES)
                    self.assertIn(row['kind'], SCOPE_KINDS)
                    self.assertEqual([w['window'] for w in row['windows']], document['windows'])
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
                    self.assertEqual(sum(row['open_prs'] for row in document['children']),
                                     len(document['open_prs']))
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
                for counts in row['windows']:
                    since = end - timedelta(seconds=duration(counts['window']))
                    merged = [c for c in document['changes']
                              if since <= instant(c['at']) < end and counts_for(document, row, c)]
                    product = [c for c in merged if c['role'] == 'deliverable']
                    with self.subTest(zoom=zoom, scope=row['scope'], window=counts['window']):
                        self.assertEqual(counts['merged_product'], len(product))
                        self.assertEqual(counts['merged_records'], len(merged) - len(product))
                        self.assertEqual(counts['merged_main'] + counts['merged_release'], len(product))

    def test_workspace_and_project_counts_reconcile_with_the_checkpoints(self):
        for zoom in ('workspace', 'project'):
            document = SAMPLE[zoom]
            end = instant(document['generated_at'])
            for counts in document['summary']['windows']:
                since = end - timedelta(seconds=duration(counts['window']))
                seen = [p for p in document['checkpoints'] if since <= instant(p['at']) < end]
                with self.subTest(zoom=zoom, window=counts['window']):
                    for state in ('started', 'landed', 'ticked'):
                        if counts[f'cards_{state}'] is not None:
                            self.assertEqual(counts[f'cards_{state}'], len(
                                {(p['project'], p['card']) for p in seen if p['state'] == state}))
                    for verdict in VERDICTS:
                        self.assertEqual(counts[f'verdicts_{verdict.lower()}'],
                                         sum(p['verdict'] == verdict for p in seen))

    def test_a_change_refuses_an_unknown_attribution_basis(self):
        with self.assertRaises(ValueError):
            Change('r#1', 'live', instant('2026-12-28T00:00:00Z'), attribution_basis='title')


if __name__ == '__main__':
    unittest.main()
