from dataclasses import replace
import unittest
from datetime import timedelta

from otto.packs.delivery.dispatch_types import ScopeGraph
from otto.pulse_claims import extract_board_claims, resolved_ref
from otto.pulse_events import CardRow, _Declared, _Post, _canonical_ref
from otto.surfaces import Change, instant

END = instant('2026-12-10T12:00:00Z')
BOARD = 'org/app#10'
GRAPH = ScopeGraph('workspace:w', {'release:r': ['lane:a']},
                   {'lane:a': ['project:a', 'project:b']},
                   {'project:a': ['task:a/PK-4b-core', 'task:a/OC-1-OC-2', 'task:a/DUP-1'],
                    'project:b': ['task:b/DUP-1']})
DECLARED = _Declared({BOARD: {'lane:a'}}, {'a-lead': {'lane:a'}}, set(), {}, [])
CARDS = [CardRow('task:a/PK-4b-core', 'project:a', 'landed', True),
         CardRow('task:a/OC-1-OC-2', 'project:a', 'landed', None),
         CardRow('task:a/DUP-1', 'project:a', 'landed', True),
         CardRow('task:b/DUP-1', 'project:b', 'landed', True)]
CHANGES = [Change('org/app#1', 'live', END - timedelta(hours=4), 'task:a/OC-1-OC-2')]


def post(number, body, *, role='a-lead', hours=1, edited=False):
    return _Post(BOARD, number, f'https://github.com/org/app/issues/10#issuecomment-{number}',
                 END - timedelta(hours=hours), role, '', 'STATUS', '', '', '', body,
                 edited=edited)


def extract(posts, *, whole=(BOARD,), cards=CARDS, changes=CHANGES):
    return extract_board_claims(GRAPH, DECLARED, posts, set(whole), cards, changes, END,
                                lambda ref, repo: _canonical_ref(ref, repo, ['org/app']))


class BoardClaimsTests(unittest.TestCase):
    def test_resolved_ref_preserves_urls_topics_and_space_bearing_refs(self):
        receipt = 'https://github.com/org/app/pull/177'
        self.assertEqual(resolved_ref('https://github.com/org/app/issues/176'),
                         'https://github.com/org/app/issues/176')
        self.assertEqual(resolved_ref(f'`org/app#176:p3 join rs3` {receipt}'),
                         'org/app#176:p3 join rs3')
        self.assertEqual(resolved_ref('org/app#176:p3|note'), 'org/app#176:p3')

    def test_resolved_receipt_url_matches_only_the_exact_spaced_topic(self):
        receipt = 'https://github.com/org/app/pull/177'
        old = post(1, f'resolved: `org/app#176:p3 join rs3` {receipt}', hours=3)
        current = post(2, 'LOOP: org/app#176:p3 join rs3 | PENDING | owner=a | expect=decide\n'
                          'LOOP: org/app#176:p3 join rs4 | PENDING | owner=a | expect=decide')
        claims, _ = extract([old, current])
        assert [(claim.ref, claim.prior_receipt) for claim in claims] == [
            ('org/app#176:p3 join rs3', old.url)]

    def test_completed_gate_and_delivered_loop_match_exact_task(self):
        claims, _ = extract([post(1, 'gate: PK-4b-core — gated on review\n'
                                     'LOOP: org/app#176:oc | PENDING | owner=a | '
                                     'expect=OC-1-OC-2-owner-scheduling@2026-12-10T13:00Z')])
        assert [(c.kind, c.task) for c in claims] == [('task_wait', 'task:a/PK-4b-core'),
                                                     ('task_wait', 'task:a/OC-1-OC-2')]

    def test_ambiguous_unread_and_normal_followup_do_not_produce_claims(self):
        p = post(1, 'gate: DUP-1 — waiting\nLOOP: org/app#1 | PENDING | owner=a | '
                    'expect=follow-up-on-PK-4b-core')
        assert extract([p])[0] == ()
        assert extract([post(2, 'gate: PK-4b-core — waiting')], whole=())[0] == ()
        assert extract([post(2, 'gate: PK-4b-core — waiting')], cards=[replace(CARDS[0], ticked=None)])[0] == ()

    def test_latest_status_and_edit_prevent_stale_claim(self):
        old = post(1, 'gate: PK-4b-core — waiting', hours=2)
        assert extract([old, post(2, 'check-in: ok')])[0] == ()
        assert extract([old, post(2, 'gate: PK-4b-core — waiting', edited=True)])[0] == ()

    def test_resolved_then_reopened_only_for_exact_loop_key(self):
        old = post(1, 'resolved: org/app#176:oc', hours=3)
        new = post(2, 'LOOP: org/app#176:oc | PENDING | owner=a | expect=decide')
        claims, _ = extract([old, new])
        assert [(c.kind, c.ref, c.prior_receipt) for c in claims] == [
            ('resurfaced_loop', 'org/app#176:oc', old.url)]
        assert extract([old, new._replace(body=new.body.replace(':oc', ':other'))])[0] == ()
        assert extract([new, post(3, 'resolved: org/app#176:oc', hours=0.5)])[0] == ()

    def test_explanations_require_declared_role_unedited_status_and_bounded_receipt(self):
        line = ('EXPLAINED: unaccounted:project:a | reason=waiting for evidence | '
                'receipt=https://github.com/org/app/issues/42 | recheck=2026-12-10T13:00:00Z')
        claims, explanations = extract([post(1, line)])
        assert not claims
        assert len(explanations) == 1
        assert explanations[0].scope == 'lane:a'
        for p in (post(1, line, role='outsider'), post(1, line, edited=True),
                  post(1, line.replace('https://github.com/', 'https://evil.example/')),
                  post(1, line.replace('2026-12-10T13:00:00Z', '2026-12-12T13:00:00Z'))):
            assert extract([p])[1] == ()

    def test_verification_requires_earlier_separate_scoped_evidence(self):
        evidence = post(1, 'Hold project:a', role='other', hours=2)._replace(type='RULING')
        line = ('EXPLAINED: unaccounted:project:a | reason=waiting | receipt=' + evidence.url +
                ' | recheck=2026-12-10T13:00:00Z')
        explanation = post(2, line)
        assert extract([evidence, explanation])[1][0].verified
        assert not extract([evidence._replace(role='a-lead'), explanation])[1][0].verified
        assert not extract([evidence._replace(edited=True), explanation])[1][0].verified
        assert not extract([evidence._replace(body='Hold project:b'), explanation])[1][0].verified
        release = evidence._replace(body='Proceed now with project:a. There is no hold.')
        assert not extract([release, explanation])[1][0].verified
        assert not extract([evidence._replace(at=END), explanation])[1][0].verified
        change = Change('org/app#5', 'in-review', END - timedelta(hours=2), 'task:a/PK-4b-core',
                        url=evidence.url)
        assert extract([explanation], changes=[change])[1][0].verified
        assert not extract([explanation], changes=[replace(change, scope='task:b/DUP-1')])[1][0].verified
        landed = replace(change, step='live', at=END - timedelta(minutes=5))
        assert not extract([explanation], changes=[change, landed])[1][0].verified

    def test_role_suffix_fallback_is_limited_to_its_board(self):
        declared = _Declared({BOARD: {'lane:a'}}, {}, set(), {}, [])
        p = post(1, 'gate: PK-4b-core — waiting', role='a-orchestrator')
        args = (GRAPH, declared, [p], {BOARD}, CARDS, CHANGES, END,
                lambda ref, repo: _canonical_ref(ref, repo, ['org/app']))
        assert extract_board_claims(*args)[0][0].scope == 'lane:a'
        other = p._replace(role='b-orchestrator')
        assert extract_board_claims(GRAPH, declared, [other], {BOARD}, CARDS, CHANGES, END,
                                    args[-1])[0] == ()

    def test_idle_claim_requires_two_slots_and_yields_to_explicit_gate(self):
        from otto.packs.boards.comms import parse_pulse

        def idle(*posts):
            return extract_board_claims(GRAPH, DECLARED, posts, {BOARD}, CARDS, CHANGES, END,
                                        _canonical_ref, checkin=parse_pulse)[0]

        line = 'check-in: idle | slot=s1 | did=0 | blocked=0 | ack=none | next=none'
        first = post(1, line, hours=2)
        second = post(2, line.replace('s1', 's2'))
        self.assertEqual(idle(first, second)[0].kind, 'idle')
        self.assertFalse(idle(first, post(2, line)))
        self.assertFalse(idle(first, second._replace(body=second.body + '\ngate: venue')))
        self.assertFalse(idle(first, second._replace(body=second.body.replace('did=0', 'did=1'))))

    def test_a_sibling_boards_resolved_line_neither_reopens_nor_masks_a_loop(self):
        mirror = 'org/app#11'
        loop = 'LOOP: org/app#10:oc | PENDING | owner=a | expect=decide'
        early = post(1, 'resolved: org/app#10:oc', hours=3)._replace(board=mirror)
        self.assertEqual(extract([early, post(2, loop)], whole=(BOARD, mirror))[0], ())
        # A sibling's retirement after the fact cannot hide this board's own wait either.
        waiting = loop.replace('expect=decide', 'expect=OC-1-OC-2-owner-scheduling@2026-12-10T13:00Z')
        late = post(3, 'resolved: org/app#10:oc', hours=0.5)._replace(board=mirror)
        claims, _ = extract([post(2, waiting), late], whole=(BOARD, mirror))
        self.assertEqual([(c.kind, c.task) for c in claims], [('task_wait', 'task:a/OC-1-OC-2')])
        own = post(3, 'resolved: org/app#10:oc', hours=0.5)
        self.assertEqual(extract([post(2, waiting), own])[0], ())

    def test_another_run_settles_a_loop_only_as_its_holder_with_a_receipt(self):
        loop = 'LOOP: org/app#10:oc | PENDING | owner=a | expect=decide'
        receipt = ' https://github.com/org/app/pull/9'
        held = post(1, loop, hours=5)._replace(run='r1', session='s1', generation='2')

        def reopened(line, **custody):
            closer = post(2, line, hours=3)._replace(**{'run': 'r1', 'session': 's1', 'generation': '2', **custody})
            current = post(3, loop)._replace(run='r2', session='s2', generation='3')
            return [c.kind for c in extract([held, closer, current])[0]]

        self.assertEqual(reopened('resolved: org/app#10:oc' + receipt), ['resurfaced_loop'])
        self.assertEqual(reopened('resolved: org/app#10:oc'), [])
        self.assertEqual(reopened('resolved: org/app#10:oc' + receipt, session='s9'), [])
        self.assertEqual(reopened('resolved: org/app#10:oc' + receipt, generation=''), [])
        # The same run needs no proof of custody.
        same = post(2, 'resolved: org/app#10:oc', hours=3)
        self.assertEqual([c.kind for c in extract([same, post(3, loop)])[0]], ['resurfaced_loop'])
