"""The advisory read fits alongside real obligations, even at workspace scale."""
from dataclasses import asdict, replace
import json
from pathlib import Path
import unittest

from otto.pulse_events import ChildRow, Concern, PulseV2
from otto.pulse_render import HEIGHT, WIDTH, render_pulse


SAMPLE = json.loads((Path(__file__).parent / 'fixtures/pulse_v2_holistic_sample.json').read_text())
MISMATCH = Concern(
    'ownership:project:workspace-management', 'project:workspace-management',
    'Plan names workspace-manager but the lane omits this project',
    'Confirm direct custody or place the project in its lane brief', 'workspace-manager',
    ('projects/workspace-management/plan.md', 'releases/delivery/briefs/workspace.md'),
    'contradicted')
LANDED = Concern(
    'task_wait:task:delivery/WD-19', 'task:delivery/WD-19', 'reported waiting on completed work',
    'check the exact remaining step or retire the wait', 'workspace-delivery-orchestrator',
    ('https://github.com/org/work/issues/19#issuecomment-16470928499',), 'contradicted')
RECHECK = Concern(
    'handoff:project:inside', 'project:inside', 'Review has no named next mover',
    'verify the cited proof', 'release-lead', ('org/work#82',), 'recheck',
    'Waiting on a release decision. ' * 4 + 'Approval is in the board record.',
    'https://github.com/org/work/issues/1#issuecomment-16470123754', '2026-12-29T04:40:00Z',
    'https://github.com/org/work/issues/1#issuecomment-16470123997')


class ConcernRender(unittest.TestCase):
    def test_full_explains_positive_and_unknown_states_without_repeating_the_advisory(self):
        projects = {'project:delivery': 'moving', 'project:unread': 'unknown',
                    MISMATCH.scope: 'unaccounted'}
        moving = dict(owner='delivery-lead', reason='Recent product or task movement',
                      action='Verify the upgrade on both platforms and collect a new receipt '
                             'from each project before approving the next rollout.',
                      refs=['projects/delivery/plan.md', 'task:delivery/WD-19', 'org/work#121'])
        evidence = {'project:delivery': moving, 'project:unread': dict(reason='Task starts are unread')}
        doc = dict(SAMPLE['workspace'], accountability=projects,
                   concerns=[asdict(MISMATCH), asdict(LANDED)])
        enriched = dict(doc, accountability_evidence=evidence)
        self.assertEqual(render_pulse(doc), render_pulse(enriched))
        text = render_pulse(enriched, full=True)
        self.assertLessEqual(max(map(len, text.splitlines())), WIDTH)
        self.assertEqual(text.count(MISMATCH.reason), 1)
        self.assertEqual(text.count(MISMATCH.refs[0]), 1)
        rows = ' '.join(text.partition('ACCOUNTABILITY')[2].split())
        self.assertIn('moving project:delivery · delivery-lead', rows)
        self.assertIn('why ' + moving['reason'], rows)
        self.assertIn('next ' + moving['action'], rows)
        self.assertIn('evidence ' + ' · '.join(moving['refs']), rows)
        self.assertIn('unknown project:unread why Task starts are unread', rows)
        limited = dict(doc, omitted={'accountability_evidence': 2})
        self.assertIn('Evidence omitted for 2 projects', render_pulse(limited, full=True))

    def test_project_zoom_shows_its_own_evidence_without_repeating_its_scope(self):
        doc = SAMPLE['project']
        scope = doc['scope']
        evidence = dict(owner='release-lead', reason='Product review is open', refs=['org/work#82'])
        doc = dict(doc, accountability={scope: 'accounted'}, accountability_evidence={scope: evidence})
        self.assertIn('ACCOUNTABILITY    accounted\n', render_pulse(doc))
        full = render_pulse(doc, full=True)
        self.assertIn('ACCOUNTABILITY    accounted · release-lead', full)
        self.assertIn('Product review is open', full)
        self.assertIn('org/work#82', full)

    def test_workspace_keeps_the_asks_and_distinct_next_actions_under_pressure(self):
        extra = [replace(MISMATCH, id=f'ownership:project:work-{i}', scope=f'project:work-{i}')
                 for i in range(25)]
        findings = [MISMATCH, *extra, LANDED, RECHECK]
        doc = dict(SAMPLE['workspace'], concerns=list(map(asdict, findings)),
                   accountability={MISMATCH.scope: 'unaccounted', 'project:inside': 'handoff-gap',
                                   'project:delivery': 'moving', 'project:unread': 'unknown',
                                   **{row.scope: 'unaccounted' for row in extra}})
        text = render_pulse(doc)
        self.assertLessEqual(len(text.splitlines()), HEIGHT)
        self.assertLessEqual(max(map(len, text.splitlines())), WIDTH)
        before, after = text.split('MAYBE CONCERNING')
        self.assertIn('NEEDS YOU  18 asks', before)
        self.assertIn('#1060  PK-15 pin', before)
        self.assertIn('WATCHING  4 asks', before)
        self.assertIn('OWED BY OTHERS', before)
        self.assertIn('28 to check · 3 shown (--full)', after)
        for row in (MISMATCH, LANDED, RECHECK):
            self.assertIn(f'{row.scope} · {row.reason}\n    {row.owner} → {row.action}', after)
        self.assertIn('26 unaccounted', after)
        self.assertIn('1 unknown', after)
        self.assertNotIn(extra[-1].scope, text)
        full = render_pulse(doc, full=True)
        self.assertIn(extra[-1].id, full)
        for ref in (*MISMATCH.refs, *LANDED.refs):
            self.assertIn(ref, full)
        for project in doc['accountability']:
            self.assertIn(project, full.partition('ACCOUNTABILITY')[2])

    def test_top_bottleneck_remains_actionable_alongside_concerns(self):
        subject = 'task:shared-infrastructure-and-operations/T1'
        bottleneck = dict(id='card:' + subject, kind='card', subject=subject, loud=True,
                          held=12, frees_now=['T2', 'T3', 'T4'], head_state='to_tick')
        doc = dict(SAMPLE['workspace'], bottlenecks=[bottleneck],
                   concerns=list(map(asdict, (MISMATCH, LANDED, RECHECK))),
                   accountability={MISMATCH.scope: 'unaccounted'})
        text = render_pulse(doc)
        self.assertIn('BOTTLENECKS  1', text)
        self.assertIn('landed, not ticked → tick it', text)
        self.assertIn('NEEDS YOU  18 asks', text)
        self.assertIn(MISMATCH.scope, text)
        self.assertLessEqual(len(text.splitlines()), HEIGHT)

    def test_explanation_is_quiet_until_challenged_and_traceable_on_every_read(self):
        quiet = replace(RECHECK, state='explained')
        for zoom in ('workspace', 'release', 'lane', 'project'):
            with self.subTest(zoom=zoom):
                doc = dict(SAMPLE[zoom], concerns=[asdict(quiet)])
                text = render_pulse(doc)
                self.assertNotIn('MAYBE CONCERNING', text)
                self.assertIn('EXPLAINED', text)
                self.assertNotIn(quiet.action, text)
                full = render_pulse(doc, full=True)
                self.assertLessEqual(max(map(len, full.splitlines())), WIDTH)
                for detail in (quiet.id, quiet.owner, quiet.receipt, quiet.source, '29 Dec 04:40Z',
                               'Approval is in the board record.'):
                    self.assertIn(detail, full)
                doc['concerns'] = [asdict(RECHECK)]
                text = render_pulse(doc)
                self.assertIn('MAYBE CONCERNING', text)
                self.assertIn(RECHECK.action, text)
                self.assertNotIn('EXPLAINED', text)

    def test_task_wait_prints_even_without_project_accountability(self):
        summary = ChildRow(LANDED.scope, 'task', 'project:delivery', 'MOVING', (), 0, None, None)
        doc = PulseV2(LANDED.scope, '2026-12-29T12:00Z', (), summary, concerns=(LANDED,))
        self.assertEqual(render_pulse(doc), render_pulse(json.loads(doc.to_json())))
        self.assertIn('NEEDS YOU  nothing', render_pulse(doc))
        self.assertIn(LANDED.reason, render_pulse(doc))
        self.assertNotIn('ACCOUNTABILITY', render_pulse(doc))

    def test_long_names_leave_room_for_the_card_and_the_action(self):
        scope = 'task:' + 'long-project-' * 5 + 'migration/RD-104'
        url = 'https://github.com/org/' + 'long-repo-' * 4 + 'app/issues/9#issuecomment-16470928499'
        item = replace(LANDED, scope=scope, id='task_wait:' + scope,
                       owner='project-' * 8 + 'orchestrator', refs=(url,))
        doc = dict(SAMPLE['lane'], concerns=[asdict(item)])
        text = render_pulse(doc)
        self.assertIn('migration/RD-104 · ' + item.reason, text)
        self.assertIn('→ ' + item.action, text)
        full = render_pulse(doc, full=True)
        self.assertIn(item.id, full)
        self.assertIn(url, full)
        self.assertLessEqual(max(map(len, full.splitlines())), WIDTH)

    def test_size_bound_is_not_a_clean_read_and_empty_legacy_documents_do_not_change(self):
        doc = SAMPLE['workspace']
        for full in (False, True):
            self.assertEqual(render_pulse(doc, full=full),
                             render_pulse(dict(doc, concerns=[], accountability={}), full=full))
            limited = dict(doc, omitted={'concerns': 12})
            self.assertIn('MAYBE CONCERNING  12 omitted from read', render_pulse(limited, full=full))
