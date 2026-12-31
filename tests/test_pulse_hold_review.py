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
from otto.surfaces import Change, instant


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


TOPICS = ('t-2', 'adapter', 'pin', 'docs', 'qa', 'ship')
PROSE_GATES = 'gates: ' + '; '.join(f'{t} waits on the supplier merge org/app#1222' for t in TOPICS)


def stalled(n, minutes, *, did=4, eta='2026-12-29T18:00Z', topics=TOPICS, ready='READY=0',
            head=None, gates=PROSE_GATES, **kwargs):
    """Otto #590's 22:48Z check-in: ok, waiting, READY=0, prose gates, one LOOP per block."""
    head = head or f'check-in: ok | did={did} | blocked={len(topics)}'
    loops = '\n'.join(f'LOOP: org/app#10:{t} | PENDING | owner=supplier;lead | '
                      f'depends_on=org/app#12:adapter | expect=adapter@{eta}' for t in topics)
    return post(n, minutes, '\n'.join(x for x in (head, 'activity: waiting', ready, gates, loops) if x),
                **kwargs)


def ids(rows):
    return sorted(c.id.rpartition(':')[2] for c in rows)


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
        # A bare note closes nothing; only ``resolved:`` does.
        self.assertTrue(holds(first, post(3, 80, 'released'), later))
        self.assertFalse(holds(first, post(3, 80, 'resolved: ' + TOPIC), later))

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
            self.assertNotIn('PR changed', row.reason)
        third = status(3, 10, idle=True, extra=' | receipt=https://github.com/org/app/pull/11')
        row, = holds(first, status(2, 60, gate=False), third)
        self.assertNotIn('PR changed', row.reason)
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


class DependencyObligationTests(unittest.TestCase):
    """One consumer obligation per exact wait, loud on blocked work and never closed by a sibling."""

    def test_the_590_check_in_without_a_slot_is_one_loud_obligation_per_block(self):
        first = stalled(1, 5)
        rows = holds(first)
        self.assertEqual(ids(rows), sorted(TOPICS))
        row = next(c for c in rows if c.id.endswith(':t-2'))
        self.assertEqual((row.scope, row.owner, row.review_basis, row.refs),
                         ('project:widget', 'lead', 'blocked', (first.url,)))
        for text in ('nothing ready with blocked=6', 'due 2026-12-29T18:00Z', 'waiting on org/app#1222',
                     'also affects lane:b'):
            self.assertIn(text, row.reason)
        self.assertNotIn('overdue', row.reason)
        # A topic with no card is owned by the lane itself.
        self.assertEqual({c.scope for c in rows if not c.id.endswith(':t-2')}, {'lane:a'})
        self.assertEqual(len(rows), len({c.id for c in rows}))
        # Still loud, and the same review, after housekeeping reports and a slid ETA.
        later = stalled(2, 1, did=2, eta='2026-12-29T21:00Z')
        self.assertEqual(ids(holds(first, later)), sorted(TOPICS))
        self.assertEqual(review_evidence(read(first), run='r'), review_evidence(read(first, later), run='r'))
        specs = review_specs(read(first, later), run='r', assignments={'lead': 'lead'})
        self.assertEqual(len(specs), 6)
        self.assertEqual({spec.assignment for spec in specs}, {'lead'})
        # Zero blocked, or a parked report with nothing blocked, is no obligation.
        self.assertFalse(holds(stalled(1, 5, head='check-in: ok | did=4 | blocked=0')))

    def test_waiting_without_zero_readiness_and_zero_readiness_alone_are_each_enough(self):
        for ready, activity in (('', 'waiting'), ('READY=0', 'active')):
            with self.subTest(ready=ready, activity=activity):
                body = stalled(1, 5, ready=ready).body.replace('activity: waiting', f'activity: {activity}')
                self.assertEqual(len(holds(stalled(1, 5)._replace(body=body))), 6)
        busy = stalled(1, 5, ready='READY=2').body.replace('activity: waiting', 'activity: active')
        self.assertFalse(holds(stalled(1, 5)._replace(body=busy)))

    def test_malformed_gate_formatting_keeps_the_blocker(self):
        strict = 'check-in: ok | slot=1 | did=0 | blocked=1 | ack=none | next=2026-12-29T17:00:00Z\nactivity: idle\n'
        loop = f'\nLOOP: {TOPIC} | PENDING | owner=supplier | expect=adapter@2026-12-29T18:00Z'
        for gate in ('gate:T-2 needs adapter', '**Gates (2):** T-2 adapter; org/app#1222',
                     'Gated on:\n- T-2 adapter\n- other', f'gate: `{TOPIC}`'):
            with self.subTest(gate=gate):
                row, = holds(post(1, 20, strict + gate + loop))
                self.assertEqual((row.id, row.review_basis), (SUBJECT, 'idle'))
        # A gate naming another card, or no gate, holds nothing for this one.
        self.assertNotIn('t-2', ids(holds(post(1, 20, strict + 'gate: T-20 — adapter' + loop))))
        self.assertFalse(holds(post(1, 20, strict + loop)))
        # An unreadable count still reports blockers; so does a loose line with no state word.
        for head in ('check-in: ok | did=x | blocked=six', 'check-in: | blocked=6', 'check-in: blocked'):
            with self.subTest(head=head):
                self.assertEqual(len(holds(stalled(1, 5, head=head))), 6)
        # A malformed deadline still discards the report, as before.
        self.assertFalse(holds(stalled(1, 5, head='check-in: ok | did=4 | blocked=6 | next=29:65:00Z')))

    def test_a_sibling_boards_mirror_retirement_does_not_close_the_obligation(self):
        sibling = post(2, 3, 'resolved: ' + TOPIC, role='lead', board='org/app#11')
        self.assertIn('t-2', ids(holds(stalled(1, 30), sibling)))
        # Only a resolution on its own board closes it.
        own = post(2, 3, 'resolved: ' + TOPIC, role='lead')
        self.assertNotIn('t-2', ids(holds(stalled(1, 30), own)))
        self.assertEqual(len(holds(stalled(1, 30), own)), 5)

    def test_a_sibling_merge_or_supplier_pull_request_clears_nothing(self):
        first = stalled(1, 5)
        sibling = CardRow('task:other/T-2', 'project:other', 'landed', True)
        merged = Change('org/app#99', 'live', NOW - timedelta(minutes=2), 'task:other/T-2')
        self.assertIn('t-2', ids(holds(first, cards=(CARD, sibling), changes=(merged,))))
        # The consumer's own card landing is the recovery it waits for.
        landed = replace(CARD, ticked=True, state='landed')
        self.assertNotIn('t-2', ids(holds(first, cards=(landed,))))

    def test_a_merged_supplier_does_not_resolve_an_unsatisfied_consumer(self):
        spec = next(s for s in review_specs(read(stalled(1, 40)), run='r', assignments={'lead': 'lead'})
                    if s.target == SUBJECT)
        consumer = dict(project='project:widget', card='T-2', state='landed', pr='org/app#77',
                        at='2026-12-29T16:00Z')
        supplier = dict(consumer, project='project:supplier', pr='org/app#1222')
        document = dict(generated_at='2026-12-29T17:00Z', cards=[CARD,
                        CardRow('task:supplier/T-2', 'project:supplier', 'landed', True)],
                        checkpoints=[supplier])

        def result(**kwargs):
            doc = {**document, **kwargs}
            return reconcile_reviews([spec], tuple(_landed_holds(doc, [spec], 'r')),
                                     now=doc['generated_at'])[0].state

        self.assertEqual(result(), 'unknown')
        self.assertEqual(result(checkpoints=[supplier, dict(consumer, card='T-20')]), 'unknown')
        self.assertEqual(result(cards=[replace(CARD, ticked=True, state='landed')],
                                checkpoints=[supplier, consumer]), 'verified')

    def test_a_planned_pause_stays_distinct_from_an_unowned_stall(self):
        one = ('t-2',)
        paused = {
            'lane:a': AccountabilityRecord('running', 'active', {}, 'brief.md', ('ops',)),
            'project:widget': AccountabilityRecord('active', 'active',
                                                    {'Owner': 'ops', 'Hold': 'Until pilot'}, 'plan.md')}
        unowned = {**paused, 'project:widget': AccountabilityRecord(
            'active', 'active', {'Owner': 'ops'}, 'plan.md')}
        stall = stalled(1, 5, topics=one, head='check-in: ok | did=4 | blocked=1',
                        gates='gates: t-2 waits on org/app#1222')
        self.assertFalse(holds(stall, records=paused))
        self.assertEqual(ids(holds(stall, records=unowned)), ['t-2'])
        # Waiting on nothing blocked is a quiet wait, not a stall.
        quiet = stalled(1, 5, topics=one, head='check-in: ok | did=0 | blocked=0', gates='')
        self.assertFalse(holds(quiet))

    def test_a_deadline_slide_keeps_the_original_due_and_the_hold_clock(self):
        first = stalled(1, 720, topics=('t-2',), eta='2026-12-29T10:00Z', ready='')
        slid = stalled(2, 60, topics=('t-2',), eta='2026-12-30T09:00Z', ready='')
        row, = holds(first, slid)
        self.assertEqual((row.id, row.refs, row.review_basis), (SUBJECT, (first.url,), 'blocked'))
        self.assertIn('due 2026-12-29T10:00Z and overdue', row.reason)
        self.assertNotIn('2026-12-30', row.reason)
        claims, _ = extract_board_claims(
            GRAPH, DECLARED, (first, slid), set(DECLARED.boards), (CARD,), (), NOW,
            lambda ref, repo: _canonical_ref(ref, repo, ['org/app']), checkin=parse_pulse, parents=PARENTS)
        claim, = claims
        self.assertEqual((claim.due, claim.receipt, claim.evidence, claim.awaiting, claim.affected_scopes),
                         ('2026-12-29T10:00Z', first.url, slid.url, ('org/app#1222',), ('lane:b',)))

    def test_a_stalled_loop_is_a_hold_with_or_without_a_gate(self):
        idle = status(1, 120, idle=True)
        row, = holds(idle._replace(body=idle.body.replace('PENDING', 'RE_STALLED')))
        self.assertEqual((row.id, row.review_basis), (SUBJECT, 'idle'))
        # No gate and no report of blockers: a pending ask alone is not a hold; a stalled one is.
        bare = status(1, 720, gate=False)
        self.assertFalse(holds(bare))
        self.assertEqual(len(holds(bare._replace(body=bare.body.replace('PENDING', 'RE_STALLED')))), 1)
