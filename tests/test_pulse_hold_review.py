"""Declared holds should earn their place, without turning a review into a release."""
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from otto.packs.boards.checkin import parse_pulse
from otto.packs.delivery.dispatch_types import ScopeGraph
from otto.pulse import build_pulse
from otto.pulse_accountability import AccountabilityRecord
from otto.pulse_claims import extract_board_claims
from otto.pulse_events import CardRow, PulseEventsBundle, _Declared, _Post, _canonical_ref
from otto.pulse_review_sources import _landed_holds
from otto.pulse_review_cli import review_parents
from otto.pulse_reviews import review_specs, review_evidence, reconcile_reviews
from otto.surfaces import instant


NOW = instant('2026-12-29T15:00Z')
BOARD = 'org/app#10'
TOPIC = BOARD + ':t-2'
SUBJECT = 'hold-review:r:' + TOPIC
GRAPH = ScopeGraph('workspace:w', {'release:one': ('lane:a',), 'release:two': ('lane:b',)},
                   {'lane:a': ('project:widget',), 'lane:b': ()},
                   {'project:widget': ('task:widget/T-2', 'task:widget/T-20')})
DECLARED = _Declared({BOARD: {'lane:a'}, 'org/app#11': {'workspace:w'}, 'org/app#12': {'lane:b'}},
                     {'ops': {'lane:a'}, 'lead': {'workspace:w'}, 'other': {'release:two'},
                      'supplier': {'lane:b'}}, set(), {}, [])
PARENTS = {('r', BOARD, 'ops', 'lane:a'): ('r', 'lead')}
CARD = CardRow('task:widget/T-2', 'project:widget', 'todo', False)


def post(n, minutes, body, role='ops', kind='STATUS', board=BOARD, **kwargs):
    url = f'https://github.com/org/app/issues/{board.split("#")[1]}#issuecomment-{n}'
    return _Post(board, n, url, NOW - timedelta(minutes=minutes), role, '', kind, '', '', '', body,
                 role + '-author', run='r')._replace(**kwargs)


def status(n, minutes, *, idle=False, did=0, gate=True, topic=TOPIC, extra='', **kwargs):
    body = (f'check-in: ok | slot={n} | did={did} | blocked=1 | ack=none | next=2026-12-29T17:00:00Z\n'
            + ('activity: idle\n' if idle else '')
            + (f'gate: {topic} — needs adapter\n' if gate else '')
            + f'LOOP: {topic} | PENDING | owner=supplier;other;lead | expect=adapter@2026-12-29T18:00Z'
            + extra)
    return post(n, minutes, body, **kwargs)


def read(*posts, now=NOW, whole=DECLARED.boards, parents=PARENTS, cards=(CARD,), **kwargs):
    claims, explanations = extract_board_claims(
        GRAPH, DECLARED, posts, set(whole), cards, (), now,
        lambda ref, repo: _canonical_ref(ref, repo, ['org/app']), checkin=parse_pulse, parents=parents)
    events = PulseEventsBundle(cards=cards, board_claims=claims, explanations=explanations)
    return build_pulse(GRAPH, end=now, events=events, **kwargs)


def holds(*posts, **kwargs):
    return [c for c in read(*posts, **kwargs).concerns if c.id.startswith('hold-review:')]


class HoldReviewTests(unittest.TestCase):
    def test_exact_twelve_hours_despite_a_new_deadline_and_status_link(self):
        first = status(1, 720, kind='STATUS / READY-PROOF')
        later = status(2, 60, gate=False)
        later = later._replace(body=later.body.replace('18:00Z', '21:00Z'))
        self.assertFalse(holds(first, later, now=NOW - timedelta(minutes=1)))
        row, = holds(first, later)
        self.assertEqual((row.id, row.scope, row.refs), (SUBJECT, 'project:widget', (first.url,)))
        self.assertIn('12h', row.reason)
        self.assertFalse(holds(later))
        self.assertFalse(holds(first, post(3, 80, 'released'), later))

    def test_early_idle_survives_housekeeping_with_stable_identity_and_revision(self):
        first = status(1, 130)
        idle = status(2, 120, idle=True, did=1)
        later = status(3, 60, idle=True, did=0)
        final = status(4, 10, idle=True, did=1, gate=False)
        before, after = read(first, idle), read(first, idle, later, final)
        row, = after.concerns
        self.assertEqual(row.refs, (first.url, idle.url))
        self.assertEqual(row.owner, 'lead')
        self.assertEqual(review_evidence(before, run='r'), review_evidence(after, run='r'))
        self.assertEqual(review_evidence(after, run='r')[0].source, idle.url)
        self.assertEqual(review_specs(after, run='r', assignments={'lead': 'lead'})[0].assignment, 'lead')
        self.assertFalse(review_specs(after, run='other'))
        self.assertFalse(review_evidence(after, run='other'))
        self.assertFalse(holds(first, idle, scope='task:widget/T-20'))
        self.assertFalse(holds(first, idle, scope='lane:b'))
        self.assertEqual(holds(first, idle, scope='project:widget')[0].id, row.id)

    def test_changed_pull_on_the_same_hold_shows_both_sources_without_a_new_ruling(self):
        # Otto #590, 29 Dec 2026. A landed adapter and a file reservation
        # concerned different operations on the same pending card.
        before = status(1, 120, extra=' | receipt=https://github.com/banodoco/otto/pull/1199')
        after = status(2, 60, idle=True, did=3, extra=' | receipt=https://github.com/banodoco/otto/pull/1222')
        repeat = status(3, 10, idle=True, extra=' | receipt=https://github.com/Banodoco/Otto/pull/1222/')
        repeat = repeat._replace(body=repeat.body.replace('18:00Z', '21:00Z'))
        self.assertFalse(holds(before, after._replace(body=after.body.replace('activity: idle', ''))))
        row, = holds(before, after, repeat)
        self.assertEqual((row.id, row.owner, row.refs), (SUBJECT, 'lead', (before.url, after.url)))
        self.assertIn('banodoco/otto#1199', row.reason)
        self.assertIn('banodoco/otto#1222', row.reason)
        self.assertEqual(row.review_basis, 'idle')
        self.assertEqual(review_evidence(read(before, after, repeat), run='r'),
                         review_evidence(read(before, after), run='r'))
        self.assertEqual(review_evidence(read(before, after), run='r')[0].revision,
                         review_evidence(read(after), run='r')[0].revision)

        def reviewed(doc):
            specs = review_specs(doc, run='r', assignments={'lead': 'lead'})
            evidence = review_evidence(doc, run='r')
            finding, = reconcile_reviews(specs, evidence, now=doc.generated_at)
            return specs, evidence, finding.revision, finding.due

        same = before._replace(body=before.body.replace('1199', '1222'))
        self.assertEqual(reviewed(read(before, after, repeat)), reviewed(read(same, after, repeat)))

    def test_hold_source_comparison_needs_two_direct_pr_receipts_in_one_wait(self):
        first = status(1, 120, extra=' | receipt=https://github.com/org/app/pull/9')
        for link in ('https://github.com/org/app/pull/9/', 'https://github.com/org/app/issues/8',
                     'https://github.com/org/app/pull/9#issuecomment-22', 'https://other.invalid/org/app/pull/7'):
            row, = holds(first, status(2, 60, idle=True, extra=' | receipt=' + link))
            self.assertNotIn('org/app#9', row.reason)
        third = status(3, 10, idle=True, extra=' | receipt=https://github.com/org/app/pull/11')
        row, = holds(first, status(2, 60, gate=False), third)
        self.assertNotIn('org/app#9', row.reason)
        self.assertFalse(holds(first, third, whole=set()))

    def test_only_a_bound_named_supervisor_gets_the_review(self):
        idle = status(1, 50, idle=True)
        self.assertEqual(holds(idle, parents={})[0].owner, 'ops')
        self.assertEqual(holds(idle, parents={('x', BOARD, 'ops', 'lane:a'): ('x', 'lead')})[0].owner, 'ops')
        self.assertEqual(holds(idle._replace(body=idle.body.replace(';lead', '')))[0].owner, 'ops')
        self.assertEqual(holds(idle._replace(body=idle.body.replace('org/app#10:t-2', 'T-2')))[0].id, SUBJECT)

    def test_exact_ruling_or_linked_dependency_before_timeout(self):
        first = status(1, 120, extra=' | depends_on=org/app#12:adapter')
        ruling = post(2, 60, TOPIC + ' allow independent work', 'lead', 'DECISION')
        linked = post(3, 40, 'org/app#12:adapter scope changed', 'supplier', 'RULING', 'org/app#12')
        for change in (ruling, linked):
            row, = holds(first, change)
            self.assertEqual(row.refs, (first.url, change.url))
            self.assertIn('ruling', row.reason)
        self.assertFalse(holds(first, linked, whole={BOARD}))
        self.assertFalse(holds(status(1, 120), linked))
        for bad in (ruling._replace(run='x'), ruling._replace(body=TOPIC + '0 changed'),
                    ruling._replace(edited=True), ruling._replace(type='STATUS'),
                    ruling._replace(at=NOW + timedelta(seconds=1))):
            self.assertFalse(holds(first, bad))

    def test_local_card_in_later_ruling_supersedes_qualified_topic_on_same_board(self):
        first = status(1, 120, idle=True)
        ruling = post(2, 55, TOPIC + ' allow independent work', 'lead', 'DECISION')
        later = post(3, 10, 'Keep integration gated on T-2. Start tests.', 'lead', 'DECISION')
        row, = holds(first, ruling, later)
        self.assertEqual(row.refs, (first.url, later.url))
        for other in ('org/app#99:t-2', 'T-20', 'T-2.1', 'prefix-T-2', 'T-2-next'):
            self.assertEqual(holds(first, ruling, later._replace(body=other))[0].refs[-1], ruling.url)
        self.assertEqual(holds(first, ruling, later._replace(board='org/app#11'))[0].refs[-1], ruling.url)

    def test_carried_lane_keeps_mailbox_and_current_supervisor_run(self):
        with TemporaryDirectory() as root:
            path = Path(root) / 'pulse-reviews.toml'
            path.write_text('''workspace = "w"
[bindings.ops]
role = "orchestrator"
board = "org/app#10"
board_run = "r"
scope = "lane:a"
session = "s1"
generation = 1
run = "current"
reports_to = "lead"
[bindings.lead]
role = "lead"
scope = "workspace:w"
board = "org/app#11"
session = "s2"
generation = 1
run = "current"
''')
            workspace = SimpleNamespace(root=Path(root), config=SimpleNamespace(name='w'))
            routes = review_parents(workspace)
            doc = read(status(1, 120, idle=True), parents=routes)
            spec, = review_specs(doc, run='current', assignments={'lead': 'lead'})
            self.assertEqual((spec.run, spec.assignment), ('current', 'lead'))
            self.assertFalse(review_specs(doc, run='r'))
            path.write_text(path.read_text().replace('reports_to = "lead"', 'reports_to = "ops"'))
            self.assertEqual(holds(status(1, 20, idle=True), parents=review_parents(workspace))[0].owner, 'ops')

    def test_sliding_history_preserves_review_until_material_change(self):
        def revision(*posts):
            doc = read(*posts)
            specs = review_specs(doc, run='r', assignments={'lead': 'lead'})
            facts = review_evidence(doc, run='r')
            return reconcile_reviews(specs, facts, now=doc.generated_at)[0].revision
        earlier, later = status(1, 120, idle=True), status(2, 60, idle=True)
        self.assertEqual(revision(earlier, later), revision(later))
        ruling = post(3, 10, TOPIC + ' allow independent work', 'lead', 'DECISION')
        self.assertNotEqual(revision(later), revision(later, ruling))

    def test_planned_project_pause_is_respected(self):
        records = {
            'lane:a': AccountabilityRecord('running', 'active', {}, 'brief.md', ('ops',)),
            'project:widget': AccountabilityRecord('active', 'active',
                                                    {'Owner': 'ops', 'Hold': 'Until pilot'}, 'plan.md')}
        self.assertFalse(holds(status(1, 720, idle=True), records=records))

    def test_unread_stale_edited_mirrored_and_reopened(self):
        first = status(1, 120, idle=True)
        self.assertFalse(holds(first, whole=set()))
        self.assertFalse(holds(first, status(2, 60, idle=True, edited=True)))
        self.assertFalse(holds(status(1, 1441, idle=True)))
        self.assertFalse(holds(status(1, 120, idle=True, board='org/app#12', role='supplier')))
        self.assertFalse(holds(first._replace(body=first.body.replace('17:00:00Z', '29:65:00Z'))))
        self.assertFalse(holds(first._replace(body=first.body.replace('PENDING', 'RE_STALLED'))))
        self.assertFalse(holds(first, cards=(replace(CARD, ticked=True, state='landed'),)))
        resolution = post(3, 100, 'resolved: ' + TOPIC, kind='DECISION')
        self.assertFalse(holds(first, resolution))
        fresh = status(4, 50, idle=True)
        self.assertEqual([c.id for c in read(first, resolution, fresh).concerns], ['resurfaced_loop:' + TOPIC])
        self.assertEqual([c.id for c in read(first, resolution._replace(run='x'), fresh).concerns], [SUBJECT])
        self.assertEqual(len(holds(first, status(5, 20, run='x', idle=True))), 2)

    def test_independent_bounded_explanation_reopens_on_change_or_expiry(self):
        first = status(1, 120, idle=True)
        proof = post(2, 90, TOPIC + ' held for adapter', 'owner', 'RULING')
        answer = post(3, 60, f'EXPLAINED: {SUBJECT} | reason=adapter only | receipt={proof.url} | '
                              'recheck=2026-12-29T16:00Z', 'lead', board='org/app#11')
        self.assertEqual(holds(first, proof, answer)[0].state, 'explained')
        # A plain EXPLAINED line is neither managed delivery nor a checked repair.
        doc = read(first, proof, answer)
        specs = review_specs(doc, run='r', assignments={'lead': 'lead'})
        finding, = reconcile_reviews(specs, review_evidence(doc, run='r'), now=doc.generated_at)
        self.assertEqual(finding.state, 'still-failing')
        self.assertIsNone(finding.response)
        self.assertEqual(holds(first, proof, answer, now=NOW + timedelta(hours=1))[0].state, 'recheck')
        change = post(4, 40, TOPIC + ' proceed', 'owner', 'RULING')
        self.assertEqual(holds(first, proof, answer, change)[0].state, 'recheck')
        self.assertEqual(holds(first, proof, answer._replace(at=NOW), change)[0].state, 'recheck')
        for bad in (proof._replace(author='lead-author'), proof._replace(author='shared[bot]'),
                    proof._replace(body=TOPIC + '0 held'), proof._replace(body=TOPIC + ' hold lifted')):
            self.assertEqual(holds(first, bad, answer)[0].state, 'recheck')

    def test_delivered_hold_needs_positive_exact_landing(self):
        spec, = review_specs(read(status(1, 40, idle=True)), run='r', assignments={'lead': 'lead'})
        point = dict(project='project:widget', card='T-2', state='landed', pr='org/app#77',
                     at='2026-12-29T16:00Z')
        document = dict(generated_at='2026-12-29T17:00Z', cards=[replace(CARD, ticked=True, state='landed')],
                        checkpoints=[point])
        def result(**kwargs):
            doc = {**document, **kwargs}
            facts = tuple(_landed_holds(doc, [spec], 'r'))
            return reconcile_reviews([spec], facts, now=doc['generated_at'])[0].state
        self.assertEqual(result(), 'verified')
        for bad in (dict(cards=[]), dict(cards=[CARD]), dict(checkpoints=[]), dict(omitted={'cards': 1}),
                    dict(checkpoints=[dict(point, card='T-20')]), dict(checkpoints=[dict(point, state='started')]),
                    dict(checkpoints=[dict(point, at='2026-12-29T12:00Z')])):
            self.assertEqual(result(**bad), 'unknown')
