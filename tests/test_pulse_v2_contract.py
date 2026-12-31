"""``otto.pulse/2``: the sample each reader builds against stays the shape the types declare.

``pulse_v2_sample.json`` is the document before the additive holistic fields, which
must keep reading and emitting unchanged; ``pulse_v2_holistic_sample.json`` carries
every one of them, plus a portfolio. Its values are synthetic.
"""
from __future__ import annotations

from dataclasses import asdict, fields, replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import unittest

from otto.pulse import duration
from otto.pulse_events import (BOTTLENECK_KINDS, CARD_STATES, CHANGE_ROW_KEYS, CHECKPOINT_STATES,
                               OPTIONAL_DOCUMENT_KEYS, PORTFOLIO_SCHEMA, REVIEW_STATES, SCOPE_KINDS,
                               STATES, VERDICTS, AskItem, BlockerItem, Bottleneck, BranchCheck,
                               CardCheckpoint, CardFlow, CardRow, CheckContext, ChildRow, Concern,
                               Dependency, InterventionRow, JoinRecord, Obligation, OpenPull,
                               PortfolioDocument, PortfolioWorkspaceRow, PulseV2, StaleWait,
                               UnownedScope, WindowCounts, _blockers, _Declared, _Post,
                               bottleneck_order, change_row, obligation_order, open_pull_row)
from otto.packs.boards.checkin import parse_pulse
from otto.packs.delivery.dispatch_types import ScopeGraph
from otto.surfaces import Change, instant

FIXTURES = Path(__file__).parent / 'fixtures'
SAMPLE = json.loads((FIXTURES / 'pulse_v2_sample.json').read_text(encoding='utf-8'))
HOLISTIC = json.loads((FIXTURES / 'pulse_v2_holistic_sample.json').read_text(encoding='utf-8'))
#: The open row keys :class:`OpenPull` adds.
FACTS = tuple(field.name for field in fields(OpenPull))


def documents():
    """Every ``otto.pulse/2`` document the invariants hold over: :data:`SAMPLE`,
    which a live read patches with its own, and the holistic ones."""
    return {**SAMPLE, **{f'holistic {zoom}': document for zoom, document in HOLISTIC.items()
                         if zoom != 'portfolio'}}


def change(row):
    """A change row read back through :class:`Change`, as a reader would emit it."""
    values = {field.name: row[field.name] for field in fields(Change)
              if field.name in (*CHANGE_ROW_KEYS, 'landing') and field.name in row}
    return Change(**{**values, 'at': instant(row['at'])})


def tupled(row, *keys):
    """``row`` with the JSON arrays under ``keys`` read back as tuples."""
    return {**row, **{key: tuple(row[key]) for key in keys if key in row}}


def child(row):
    values = tupled(row, 'landed_for_others', 'card_ids', 'in_progress_card_ids', 'bottleneck_ids')
    values['windows'] = tuple(WindowCounts(**counts) for counts in row['windows'])
    if 'flow' in row:
        values['flow'] = CardFlow(**tupled(row['flow'], 'unread_projects'))
    return ChildRow(**values)


def open_row(row):
    facts = OpenPull(**tupled({key: row[key] for key in FACTS if key in row}, 'failing_contexts'))
    return open_pull_row(change(row), owner=row['owner'], note=row['note'],
                         review_state=row['review_state'], facts=facts)


def branch_check(row):
    contexts = tuple(CheckContext(**context) for context in row['contexts'])
    return BranchCheck(**{**tupled(row, 'failing'), 'contexts': contexts})


def parse(document):
    values = {key: value for key, value in document.items() if key != 'schema'}
    values.update(
        windows=tuple(values['windows']), gaps=tuple(values['gaps']),
        summary=child(values['summary']), children=tuple(map(child, values['children'])),
        changes=tuple(change_row(change(row), owner=row['owner']) for row in values['changes']),
        open_prs=tuple(map(open_row, values['open_prs'])),
        asks=tuple(AskItem(**{**row, 'owners': tuple(row['owners'])}) for row in values['asks']))
    for table, kind in (('blockers', BlockerItem), ('stale_waits', StaleWait), ('cards', CardRow),
                        ('checkpoints', CardCheckpoint)):
        values[table] = tuple(kind(**row) for row in values[table])
    for table, read in (('bottlenecks', lambda row: Bottleneck(**tupled(row, 'frees_now', 'refs'))),
                        ('base_checks', branch_check), ('joins', lambda row: JoinRecord(**row)),
                        ('unowned', lambda row: UnownedScope(**row))):
        if table in values:
            values[table] = tuple(map(read, values[table]))
    return PulseV2(**values)


def parse_portfolio(document):
    values = {key: value for key, value in document.items() if key != 'schema'}
    values = tupled(values, 'windows', 'asks', 'stalls', 'gaps', 'interventions',
                    'interventions_unread', 'bottlenecks')
    values['workspaces'] = tuple(PortfolioWorkspaceRow(**row) for row in values['workspaces'])
    return PortfolioDocument(**values)


def wait(scope, topic, **overrides):
    """One obligation as the reducer emits it: a scope held on another scope's pull request."""
    facts = dict(id=f'r:org/app#10:{topic}', scope=scope, affected_scopes=('lane:b',),
                 accountable='lead', reason='nothing ready with blocked=6', review_basis='blocked',
                 since='2026-12-29T14:55:00+00:00', due='2026-12-29T18:00Z', overdue=False,
                 attempt='', evidence='https://github.com/org/app/issues/10#issuecomment-1',
                 receipt='', owning_pr='org/app#1222',
                 dependencies=(Dependency('org/app#1222', 'open', 'conflicting', None, 'lane:b'),),
                 loud=True, impact=2)
    facts.update(overrides)
    return Obligation(**facts)


def pulse(**overrides):
    """The holistic workspace document, with the additive fields as a live read sets them."""
    return replace(parse(HOLISTIC['workspace']), **overrides)


def card_bottleneck(index, *, loud, refs=0):
    subject = f'task:alpha/C-{index}'
    return Bottleneck(id=f'card:{subject}', kind='card', scope='project:alpha', subject=subject,
                      held=index, loud=loud, quiet_reason='' if loud else 'idle',
                      frees_now=tuple(f'{subject}-freed-{n}' for n in range(refs)),
                      refs=tuple(f'banodoco/otto#{n}' for n in range(refs)))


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
        self.assertEqual(set(HOLISTIC), {'workspace', 'release', 'lane', 'project', 'portfolio'})
        for zoom, document in documents().items():
            with self.subTest(zoom=zoom):
                emitted = parse(document).to_json()
                self.assertEqual(json.loads(emitted), document)
                self.assertEqual(document['summary']['scope'], document['scope'])
                self.assertLess(len(emitted.encode()), 100_000)
        portfolio = parse_portfolio(HOLISTIC['portfolio']).to_json()
        self.assertEqual(json.loads(portfolio), HOLISTIC['portfolio'])

    def test_every_bottleneck_is_listed_once_in_order_and_resolves(self):
        for zoom, document in documents().items():
            listed = document.get('bottlenecks', [])
            ids = [item['id'] for item in listed]
            with self.subTest(zoom=zoom):
                self.assertEqual(len(ids), len(set(ids)))
                self.assertEqual(listed, sorted(listed, key=bottleneck_order))
                for row in (document['summary'], *document['children']):
                    self.assertLessEqual(set(row.get('bottleneck_ids', ())), set(ids))
                joins = {join['id'] for join in document.get('joins', ())}
                self.assertFalse(joins & {row['id'] for row in document['changes']})

    def test_the_contract_refuses_claims_its_evidence_cannot_hold(self):
        refused = (
            lambda: BranchCheck('org/app', 'main', state='SUCCESS', complete=False),
            lambda: OpenPull(checks='SUCCESS', checks_basis='base', failing_contexts=('unit',)),
            lambda: OpenPull(checks='FAILURE', checks_basis='own'),
            lambda: WindowCounts('1h', 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, merged_direct=2),
            lambda: replace(card_bottleneck(1, loud=True), quiet_reason='serial'),
            lambda: replace(card_bottleneck(1, loud=True), subject='task:alpha/other'),
            lambda: Change('org/app#1', 'live', instant('2026-12-28T00:00:00Z'), landing='join'))
        for index, claim in enumerate(refused):
            with self.subTest(claim=index), self.assertRaises(ValueError):
                claim()

    def test_rows_use_the_declared_vocabulary_and_window_order(self):
        for zoom, document in documents().items():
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
        for zoom, document in documents().items():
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
        for zoom, document in documents().items():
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
                        self.assertEqual(counts.get('merged_direct', 0),
                                         sum(c.get('landing') == 'push' for c in product))

    def test_every_row_opens_to_its_cards_without_another_read(self):
        for zoom, document in documents().items():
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
                           if counts['cards_started'] is None or counts.get('cards_started_floor')]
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
                          'interventions', 'interventions_unread', 'bottlenecks', 'obligations',
                          'tool_faults', 'tooling_unverified'])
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

    def test_a_trimmed_copy_bounds_the_new_tables_and_leaves_no_dangling_id(self):
        summary = child(HOLISTIC['workspace']['summary'])
        bottlenecks = tuple(sorted((card_bottleneck(i, loud=i % 4 == 0, refs=40) for i in range(200)),
                                   key=lambda item: bottleneck_order(vars(item))))
        ids = tuple(item.id for item in bottlenecks)
        contexts = tuple(CheckContext('check_run', f'unit ({n})', state='FAILURE') for n in range(100))
        tables = dict(
            bottlenecks=bottlenecks,
            base_checks=tuple(BranchCheck(f'org/r{i}', 'main', state='FAILURE', contexts=contexts,
                                          failing=tuple(c.name for c in contexts)) for i in range(50)),
            joins=tuple(JoinRecord(f'org/app#{i}', 'org/app', summary.scope, 'release/1/plan-2',
                                   'release/1/main') for i in range(800)),
            unowned=tuple(UnownedScope(f'project:p{i}', 'queued', 1) for i in range(500)))
        lane = child(HOLISTIC['workspace']['children'][0])
        document = PulseV2(
            scope='workspace:otto-dev', generated_at=HOLISTIC['workspace']['generated_at'],
            windows=tuple(HOLISTIC['workspace']['windows']),
            summary=replace(summary, bottleneck_ids=ids),
            children=tuple(replace(lane, scope=f'lane:l{i}', bottleneck_ids=ids[i:i + 9])
                           for i in range(32)), **tables)
        text = document.to_json()
        emitted = json.loads(text)
        self.assertLess(len(text.encode()), 100_000)
        kept = [item['id'] for item in emitted['bottlenecks']]
        self.assertEqual(kept, list(ids[:12]))  # quiet ones went first, then all but the top 12
        for row in (emitted['summary'], *emitted['children']):
            self.assertLessEqual(set(row.get('bottleneck_ids', ())), set(kept))
        for table, rows in tables.items():
            with self.subTest(table=table):
                self.assertEqual(len(emitted.get(table, ())) + emitted['omitted'].get(table, 0),
                                 len(rows))
        whole = json.loads(document.to_json(full=True))
        self.assertEqual((len(whole['bottlenecks']), len(whole['joins']), whole['omitted']),
                         (200, 800, {}))

    def test_any_workspace_emits_inside_the_bound_and_keeps_bottleneck_ids_whole(self):
        sample = parse(HOLISTIC['workspace'])
        stall = 'bottleneck gate:release:extensions|a-correlation-key-longer-than-24'
        intervention = InterventionRow(
            id='run|o', run='run', origin='o', on_scopes=(sample.scope,), stall=stall, do='x' * 160,
            launcher='otto-lead', owner='otto-lead', posted_at=sample.generated_at, acted_ago_s=60,
            deadline=None, due_in_s=None, state='ACTING', kind_label='reported', proofs=())
        asks = tuple(replace(sample.asks[0], id=f'ask-{n}', ref=f'banodoco/otto#{n}')
                     for n in range(3000))
        pulls = tuple({**sample.open_prs[0], 'id': f'banodoco/otto#{n}'} for n in range(3000))
        document = replace(sample, interventions=(intervention,), asks=asks, open_prs=pulls)
        text = document.to_json()
        emitted = json.loads(text)
        self.assertLess(len(text.encode()), 100_000)
        for table, rows in (('asks', asks), ('open_prs', pulls)):
            with self.subTest(table=table):
                self.assertEqual(len(emitted.get(table, ())) + emitted['omitted'][table], len(rows))
        # The most urgent asks are the ones kept.
        self.assertEqual([row['id'] for row in emitted.get('asks', ())],
                         [ask.id for ask in asks[:len(emitted.get('asks', ()))]])
        # A trim short of the last resort shortens reader text, never a machine id.
        trimmed = json.loads(replace(sample, interventions=(intervention,),
                                     changes=sample.changes * 40).to_json())
        self.assertEqual([row['stall'] for row in trimmed['interventions']], [stall])

    def test_concerns_give_way_before_actionable_interventions(self):
        sample = parse(HOLISTIC['workspace'])
        interventions = tuple(InterventionRow(
            id=f'run|{n}', run='run', origin=str(n), on_scopes=(sample.scope,), stall='x', do='y',
            launcher='otto-lead', owner='otto-lead', posted_at=sample.generated_at, acted_ago_s=60,
            deadline=None, due_in_s=None, state='ACTING', kind_label='reported', proofs=())
            for n in range(5))
        concerns = tuple(Concern(f'ownership:project:p{n}', 'project:p', 'r' * 6000, 'a' * 6000)
                         for n in range(12))
        text = replace(sample, interventions=interventions, concerns=concerns).to_json()
        emitted = json.loads(text)
        self.assertLess(len(text.encode()), 100_000)
        self.assertEqual([row['id'] for row in emitted['interventions']],
                         [row.id for row in interventions])
        self.assertEqual(len(emitted.get('concerns', ())) + emitted['omitted']['concerns'],
                         len(concerns))

    def test_a_portfolio_drops_quiet_bottlenecks_first_and_stalls_name_only_listed_ones(self):
        rows = tuple({**asdict(card_bottleneck(i, loud=i < 30, refs=40)), 'workspace': 'otto-dev'}
                     for i in range(300))
        bare = child(HOLISTIC['workspace']['summary'])
        stall = {**asdict(replace(bare, flow=None, bottleneck_ids=tuple(row['id'] for row in rows))),
                 'workspace': 'otto-dev'}
        document = PortfolioDocument(as_of=HOLISTIC['portfolio']['as_of'], stalls=(stall,),
                                     bottlenecks=rows)
        text = document.to_json(max_bytes=12_000)
        emitted = json.loads(text)
        self.assertLess(len(text.encode()), 12_000)
        kept = {row['id'] for row in emitted['bottlenecks']}
        self.assertTrue(kept)
        self.assertTrue(all(row['loud'] for row in emitted['bottlenecks']))
        self.assertLessEqual(set(emitted['stalls'][0].get('bottleneck_ids', ())), kept)
        self.assertEqual(len(kept) + emitted['omitted']['bottlenecks'], len(rows))
        # A member that says nothing new adds no key to the portfolio's rows.
        silent = PortfolioDocument(
            as_of=document.as_of,
            stalls=({**asdict(replace(bare, flow=None, bottleneck_ids=())), 'workspace': 'x'},))
        self.assertFalse({'flow', 'bottleneck_ids'} & set(silent.to_dict()['stalls'][0]))
        self.assertNotIn('bottlenecks', silent.to_dict())

    def test_a_wait_keeps_the_pull_request_it_is_held_on_and_the_scope_that_owns_it(self):
        row = wait('lane:a', 'adapter')
        emitted = json.loads(pulse(obligations=(row,)).to_json())['obligations'][0]

        self.assertEqual(emitted, json.loads(json.dumps(asdict(row))))
        self.assertEqual([field.name for field in fields(Obligation)],
                         ['id', 'scope', 'affected_scopes', 'accountable', 'reason', 'review_basis',
                          'since', 'due', 'overdue', 'attempt', 'evidence', 'receipt', 'owning_pr',
                          'dependencies', 'loud', 'impact'])
        self.assertEqual([field.name for field in fields(Dependency)],
                         ['id', 'state', 'merge_state', 'checks', 'scope'])
        self.assertEqual(Dependency(**emitted['dependencies'][0]), row.dependencies[0])
        # A wait whose scope was never named is absent, never an empty row.
        self.assertNotIn('obligations', pulse().to_dict())

    def test_waits_are_ordered_loud_first_then_by_what_each_one_holds(self):
        def row(ident, *, loud=True, overdue=False, impact=2, due='2026-12-29T18:00Z',
                workspace='acme'):
            return {'id': f'r:org/app#10:{ident}', 'loud': loud, 'overdue': overdue,
                    'impact': impact, 'due': due, 'workspace': workspace}

        rows = [row('quiet', loud=False, impact=9), row('small', impact=1),
                row('late', impact=9, due='2026-12-30T09:00Z'),
                row('first', impact=9, due='2026-12-29T09:00Z'),
                row('elsewhere', impact=9, due='2026-12-29T09:00Z', workspace='zeta'),
                row('overdue', loud=False, overdue=True, impact=9)]
        self.assertEqual([held['id'] for held in sorted(rows, key=obligation_order)],
                         ['r:org/app#10:first', 'r:org/app#10:elsewhere', 'r:org/app#10:late',
                          'r:org/app#10:small', 'r:org/app#10:overdue', 'r:org/app#10:quiet'])

    def test_scoped_coverage_and_claimed_custody_are_additive_and_said_only_when_they_say_something(self):
        self.assertLessEqual({'starts_unread', 'ticks_unread'}, set(OPTIONAL_DOCUMENT_KEYS))
        document = pulse().to_dict()
        for key in ('starts_unread', 'ticks_unread'):
            self.assertNotIn(key, document)
        for counts in document['summary']['windows']:
            self.assertFalse({'cards_claimed', 'cards_claimed_floor'} & set(counts))
        said = pulse(starts_unread=('project:a', 'project:b'), ticks_unread=('project:b',)).to_dict()
        self.assertEqual((list(said['starts_unread']), list(said['ticks_unread'])),
                         (['project:a', 'project:b'], ['project:b']))
        row = replace(pulse().summary, windows=tuple(
            replace(counts, cards_claimed=n, cards_claimed_floor=bool(n)) for n, counts in
            zip((0, 1, 2), pulse().summary.windows)))
        written = pulse(summary=row).to_dict()['summary']['windows']
        self.assertEqual([(w['cards_claimed'], w.get('cards_claimed_floor')) for w in written],
                         [(0, None), (1, True), (2, True)])
        # An older reader's document, with neither key, still reads and reads as unobserved.
        self.assertEqual({w.cards_claimed for w in parse(HOLISTIC['workspace']).summary.windows}, {None})

    def test_a_drag_is_one_optional_object_on_one_more_bottleneck_kind(self):
        from otto.pulse_events import Drag, HandoffReceipt
        self.assertIn('drag', BOTTLENECK_KINDS)
        drag = Drag('task:alpha/A-1', 'dispatch', '2026-12-31T02:35:46+00:00', None, 29350, 29350, 7200)
        row = Bottleneck(id='drag:task:alpha/A-1|dispatch|ref', kind='drag', scope='project:alpha',
                         subject='task:alpha/A-1|dispatch|ref', loud=True, refs=('ref',), drag=drag)
        emitted = pulse(bottlenecks=(row, card_bottleneck(1, loud=True))).to_dict()['bottlenecks']
        found = {item['kind']: item for item in emitted}
        self.assertEqual(found['drag']['drag'], {
            'task': 'task:alpha/A-1', 'stage': 'dispatch', 'opened_at': '2026-12-31T02:35:46+00:00',
            'closed_at': None, 'gross_s': 29350, 'eligible_s': 29350, 'budget_s': 7200})
        self.assertNotIn('drag', found['card'])                      # every other kind is unchanged
        # An unproven eligibility is a null, never a zero; the schema and the wire stay otto.pulse/2.
        unproven = replace(row, drag=replace(drag, eligible_s=None), loud=False, provisional=True)
        self.assertIsNone(pulse(bottlenecks=(unproven,)).to_dict()['bottlenecks'][0]['drag']['eligible_s'])
        self.assertEqual(pulse().to_dict()['schema'], 'otto.pulse/2')
        # An ended one is quiet and, like any bottleneck, never both loud and quiet.
        with self.assertRaises(ValueError):
            replace(row, loud=True, quiet_reason='closed')
        for bad in (dict(stage='merge'), dict(phase='ack'), dict(pause='heartbeat')):
            with self.assertRaises(ValueError):
                HandoffReceipt(**{'task': 'task:a/A-1', 'stage': 'dispatch', 'phase': 'open', 'at': 'x', **bad})

    def test_the_hosts_tooling_is_a_second_answer_about_a_host_that_may_be_running(self):
        self.assertIn('host_tooling', OPTIONAL_DOCUMENT_KEYS)
        ready = pulse(host_healthy=True, host_tooling='ready').to_dict()
        # A read that never asked about tooling carries no answer, and one that did
        # changes exactly the one key, whatever the host's reachability says.
        self.assertNotIn('host_tooling', pulse().to_dict())
        self.assertEqual((ready['host_healthy'], ready['host_tooling']), (True, 'ready'))
        self.assertEqual(pulse(host_healthy=True, host_tooling='failed').to_dict(),
                         {**ready, 'host_tooling': 'failed'})
        self.assertEqual(pulse(host_healthy=False, host_tooling='failed').to_dict(),
                         {**ready, 'host_healthy': False, 'host_tooling': 'failed'})

    def test_a_portfolio_bounds_the_waits_it_carries_and_keeps_the_ones_it_must(self):
        # The reducer hands its waits over already in ``obligation_order``, which is the
        # order a trimmed copy keeps: what it drops is the quiet end of that list.
        rows = tuple(sorted(({**asdict(wait('lane:a', f'topic-{index:03}')),
                              'workspace': f'workspace:w{index:03}'} for index in range(300)),
                            key=obligation_order))
        document = PortfolioDocument(as_of=HOLISTIC['portfolio']['as_of'], read_s=1.0,
                                     viewer='owner', complete=True, obligations=rows,
                                     tool_faults=('a', 'b'), tooling_unverified=('c',))
        text = document.to_json(max_bytes=12_000)
        emitted = json.loads(text)
        self.assertLess(len(text.encode()), 12_000)
        self.assertEqual(len(emitted['obligations']) + emitted['omitted']['obligations'], len(rows))
        self.assertLess(len(emitted['obligations']), len(rows))
        self.assertEqual([row['id'] for row in emitted['obligations']],
                         [row['id'] for row in rows[:len(emitted['obligations'])]])
        self.assertEqual((emitted['tool_faults'], emitted['tooling_unverified']), (['a', 'b'], ['c']))
        # A portfolio told about no fault keeps the two keys out of its JSON again.
        self.assertFalse({'tool_faults', 'tooling_unverified'}
                         & set(PortfolioDocument(as_of=document.as_of).to_dict()))

    def test_a_change_refuses_an_unknown_attribution_basis(self):
        with self.assertRaises(ValueError):
            Change('r#1', 'live', instant('2026-12-28T00:00:00Z'), attribution_basis='title')


if __name__ == '__main__':
    unittest.main()


class BlockerLifecycleContract(unittest.TestCase):
    """A block row is open until recovery is stated: an answer is not a recovery."""
    BOARD = 'org/app#590'
    AT = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)

    def post(self, number, minutes, role, kind, body, **fields):
        return _Post(self.BOARD, number, f'https://github.com/org/app/issues/590#issuecomment-{number}',
                     self.AT + timedelta(minutes=minutes), role, 'otto-lead', kind,
                     fields.pop('reply_to', ''), fields.pop('message_id', ''), body.partition('\n')[0],
                     body, run=fields.pop('run', 'r1'), **fields)

    def blockers(self, *posts, checkin=parse_pulse):
        graph, declared = ScopeGraph('workspace:w', {}, {}, {}), _Declared({}, {}, set(), {}, [])
        return _blockers(graph, declared, list(posts), set(), 'w', checkin=checkin)

    def assert_row_invariants(self, rows):
        for row in rows:
            with self.subTest(summary=row.summary):
                self.assertEqual(row.resolved, row.resolved_by is not None)
                self.assertEqual(row.resolved, row.resolved_at is not None)
                if row.resolved:
                    self.assertLessEqual(instant(row.opened_at), instant(row.resolved_at))
                self.assertEqual(BlockerItem(**json.loads(json.dumps(asdict(row)))), row)

    def test_the_590_check_in_raises_a_block_and_a_lead_acknowledgement_does_not_close_it(self):
        line = ('check-in: ok | slot=runtime-and-allocation@2026-12-10T00:00Z | did=4 | blocked=6'
                ' | ack=none | next=2026-12-10T01:00Z')
        report = self.post(1, 0, 'runtime-and-allocation-orchestrator', 'STATUS', line)
        parked = self.post(2, 12, 'otto-lead', 'ACK', 'Stay parked.', reply_to='1')
        for posts in ([report], [report, parked]):
            rows = self.blockers(*posts)
            self.assert_row_invariants(rows)
            self.assertEqual([(row.author, row.resolved) for row in rows],
                             [('runtime-and-allocation-orchestrator', False)])
            self.assertIn('blocked=6', rows[0].summary)

    def test_each_closing_path_states_who_closed_it_and_when(self):
        raised = self.post(1, 0, 'a-orchestrator', 'BLOCKED', 'Needs a host', message_id='m1')
        aggregate = self.post(2, 1, 'b-orchestrator', 'STATUS', 'check-in: ok | blocked=3')
        closing = (self.post(3, 5, 'otto-lead', 'STATUS', 'resolved: m1'),
                   self.post(4, 6, 'b-orchestrator', 'STATUS', 'check-in: ok | blocked=0'))
        rows = self.blockers(raised, aggregate, *closing)
        self.assert_row_invariants(rows)
        self.assertEqual([(row.author, row.resolved_by) for row in rows],
                         [('a-orchestrator', 'otto-lead'), ('b-orchestrator', 'b-orchestrator')])
        # The paths do not cross over: a zero never closes an explicit BLOCKED.
        rows = self.blockers(raised, aggregate, closing[1])
        self.assertEqual([row.resolved for row in rows], [False, True])

