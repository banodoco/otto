from dataclasses import asdict, replace
from datetime import timedelta
import unittest

from otto.pulse_events import ChildRow, Concern, PulseV2
from otto.pulse_reviews import (ReviewActor, ReviewCustody, ReviewDelivery, ReviewEvidence,
                                ReviewHold, ReviewPass, ReviewResponse, ReviewRoute, ReviewSpec,
                                reconcile_reviews, response_delivered, review_evidence, review_parent,
                                review_answered, review_records, review_routes, review_specs, reviews_for,
                                systemic_reviews)
from otto.surfaces import instant


WORKSPACE = 'workspace:otto'
RUN = 'test-run'
PROJECT = 'project:chat'
CARD = 'task:chat/HC-4c.1'
LANE = 'lane:runtime'
ASSIGNMENT = 'runtime-orchestrator'
BASE = instant('2026-12-29T00:00:00Z')


def at(minute):
    return (BASE + timedelta(minutes=minute)).isoformat()


def spec(outcome='implementation-started', **changes):
    row = ReviewSpec(WORKSPACE, RUN, 'implementation', CARD, PROJECT, outcome, ASSIGNMENT,
                     'board:lead-ruling', at(0), 'Check the authorized implementation',
                     'A substantive attributable implementation change', lane=LANE,
                     instruction='board:lead-ruling', future_work=True)
    return replace(row, **changes)


def proof(subject, minute, source, met=True, **changes):
    row = ReviewEvidence(subject.workspace, subject.run, subject.scope, subject.target,
                         subject.outcome, at(minute), source, met, authoritative=True,
                         complete=True, revision='source-head', condition=subject.condition)
    return replace(row, **changes)


def gates(subject, minute, **changes):
    row = ReviewCustody(subject.workspace, subject.run, subject.scope, subject.target,
                        subject.outcome, subject.assignment, at(minute), 'admission:task',
                        authorized=True, complete=True, ready=True, held=False,
                        lease_conflict=False)
    return replace(row, **changes)


def wait(subject, **changes):
    row = ReviewHold(subject.workspace, subject.run, subject.scope, subject.target,
                     subject.outcome, at(1), 'board:lease-owner', at(25), 'Conflicting lease',
                     'dispatcher', revision='lease1', actor='lead', verified=True)
    return replace(row, **changes)


def actor(assignment=ASSIGNMENT, slot=1, **changes):
    row = ReviewActor(WORKSPACE, RUN, assignment, 'orchestrator', LANE,
                      'old-session', 1, f'slot:{assignment}/{slot}', assignment, 'acme/otto', 590)
    return replace(row, **changes)


def pass_for(findings, *, holder=None, minute=10, complete=True, completed=True,
             state='', required=True):
    items = tuple(ReviewDelivery(row.id, row.occurrence, row.revision, required, row.state)
                  for row in findings)
    holder = holder or actor()
    return ReviewPass(holder, f'pass:{holder.slot}', at(minute), items, complete, completed,
                      state=state, completed_at=at(minute + 1) if completed else '')


def respond(finding, managed, kind='fixed', **changes):
    row = ReviewResponse(managed.actor, finding.id, finding.occurrence, finding.revision,
                         kind, at(12), 'pr:acme/otto#42', did='Checked the action',
                         because='Waiting on the lease', expect='Implementation starts',
                         by=at(30), recheck=at(24), pass_id=managed.id, receipt='board:published')
    return replace(row, **changes)


def one(subject, evidence=(), *, minute=20, **options):
    result, = reconcile_reviews([subject], evidence, now=at(minute), **options)
    return result


class PulseReviewTests(unittest.TestCase):
    def test_pulse_adapter_is_viewer_independent_and_absence_is_not_proof(self):
        summary = ChildRow(LANE, 'lane', None, 'QUIET', (), 0, 0, None)
        concern = Concern('ownership:' + PROJECT, PROJECT, 'The assigned lane omits the project',
                          'Restore membership', ASSIGNMENT, ('plan', 'lane'))
        document = PulseV2(LANE, at(5), (), summary, concerns=(concern,),
                           workspace=WORKSPACE, viewer='lane')
        other = replace(document, scope=WORKSPACE, viewer='lead', generated_at=at(8))
        assignments = {ASSIGNMENT: ASSIGNMENT}
        first, = review_specs(document, run=RUN, assignments=assignments)
        second, = review_specs(other.to_dict(), run=RUN, assignments=assignments)
        observations = (*review_evidence(document, run=RUN), *review_evidence(other, run=RUN))
        self.assertEqual(first.id, second.id)
        self.assertEqual(one(first, observations[:1]).revision,
                         reconcile_reviews([second, first], reversed(observations), now=at(20))[0].revision)
        folded = replace(other, concerns=(), omitted={'concerns': 1})
        self.assertEqual(review_evidence(folded, run=RUN), ())
        self.assertEqual(one(first, observations).state, 'still-failing')

    def test_membership_repair_leaves_implementation_and_different_outcomes_open(self):
        place = spec('membership-restored', condition='placement', scope=PROJECT,
                     target=PROJECT, future_work=False)
        start = spec(depends_on=(place.id,), dispatch=True)
        initial = [proof(place, 1, 'tree:before', False), proof(start, 1, 'attempts', None)]
        blockers = reconcile_reviews([start, place], initial, now=at(3), custody=[gates(start, 3)])
        self.assertFalse(next(f for f in blockers if f.id == start.id).dispatch_ready)

        repaired = [*initial, proof(place, 4, 'pr:acme/otto#1144')]
        other = [proof(start, 8, 'pr:acme/otto#1152', outcome='records-updated'),
                 proof(start, 9, 'provider:reserved', outcome='reservation'),
                 proof(start, 10, 'provider:launched', outcome='launch'),
                 proof(start, 11, 'task:tick', outcome='ticked'),
                 proof(start, 12, 'pr:wrong-scope', target='task:other/HC-4c.1')]
        results = reconcile_reviews([start, place], reversed([*repaired, *other]), now=at(13),
                                    custody=[gates(start, 13)])
        after = {row.id: row for row in results}
        self.assertTrue(after[start.id].dispatch_ready)
        self.assertEqual(after[place.id].state, 'verified')
        self.assertEqual(after[start.id].state, 'unknown')
        self.assertEqual(after[start.id].eligible_at, at(4))

        held_in_custody = gates(start, 13, attempt='worker-1')
        results = reconcile_reviews([start, place], repaired, now=at(13), custody=[held_in_custody])
        in_custody = next(row for row in results if row.id == start.id)
        self.assertFalse(in_custody.dispatch_ready)
        self.assertEqual(in_custody.reason, 'in-custody')
        self.assertEqual(in_custody.custody.attempt, 'worker-1')

        changes = [*repaired, *other, proof(start, 16, 'pr:acme/otto#1154')]
        merge = spec('implementation-merged')
        deploy = spec('implementation-deployed')
        results = reconcile_reviews([start, place, merge, deploy], changes, now=at(20))
        self.assertEqual({row.id: row.state for row in results},
                         {place.id: 'verified', start.id: 'verified', merge.id: 'unknown',
                          deploy.id: 'unknown'})

    def test_recovery_then_regression_gets_one_new_occurrence_in_either_order(self):
        subject = spec(future_work=False)
        before = proof(subject, 1, 'tree:one', False)
        fixed = proof(subject, 5, 'tree:two')
        unread = proof(subject, 9, 'tree:unread', None)
        regression = proof(subject, 15, 'tree:three', False)
        beginning = one(subject, [before])
        recovered = one(subject, [before, fixed], minute=8)
        self.assertEqual((beginning.id, beginning.occurrence), (recovered.id, recovered.occurrence))
        self.assertNotEqual(beginning.revision, recovered.revision)
        self.assertEqual(one(subject, [before, fixed, unread], minute=10).state, 'unknown')

        replay = [before, fixed, unread, regression]
        reopened = one(subject, replay)
        self.assertEqual(reopened, one(subject, [regression, unread, fixed, before, regression]))
        self.assertEqual(reopened.id, beginning.id)
        self.assertNotEqual(reopened.occurrence, beginning.occurrence)
        self.assertEqual(reopened.first_seen, at(15))
        copies = [*replay, replace(regression, at=at(18))]
        self.assertEqual(one(subject, copies).revision, reopened.revision)
        self.assertEqual(one(subject, copies).occurrence, reopened.occurrence)

    def test_future_instruction_does_not_consume_a_retrospective_artifact(self):
        future = spec(issued_at=at(7))
        old = proof(future, 15, 'pr:before-instruction', occurred_at=at(6))
        future_fact = proof(future, 25, 'pr:after-observation', occurred_at=at(12))
        self.assertEqual(one(future, [old, future_fact]).state, 'unknown')
        self.assertEqual(one(replace(future, future_work=False), [old]).state, 'verified')
        self.assertEqual(one(future, [old, future_fact], minute=26).state, 'verified')

    def test_due_requires_delivery_of_the_current_required_revision_and_a_completed_cycle(self):
        subject = spec(deadline=at(15))
        evidence = [proof(subject, 3, 'provider:missing', False)]
        finding = one(subject, evidence)
        given = pass_for([finding])
        self.assertEqual(one(subject, evidence, minute=14, passes=[given]).coverage, 'completed')
        self.assertEqual(one(subject, evidence, passes=[given]).state, 'unanswered')
        self.assertEqual(one(subject, evidence, passes=[replace(given, items=())]).coverage, 'coverage-gap')
        passive = pass_for([finding], required=False)
        self.assertEqual(one(subject, evidence, passes=[passive]).coverage, 'completed')
        self.assertEqual(one(subject, evidence, passes=[replace(given, complete=False)]).coverage,
                         'coverage-gap')
        interrupted = replace(given, completed=False, state='interrupted')
        self.assertEqual(one(subject, evidence, passes=[interrupted]).coverage, 'interrupted')
        running = replace(given, completed=False, state='running')
        self.assertEqual(one(subject, evidence, passes=[running]).coverage, 'running')
        changed = proof(subject, 12, 'provider:changed', False)
        self.assertEqual(one(subject, [*evidence, changed], passes=[given]).coverage, 'coverage-gap')
        replace_same_slot = replace(given, id='pass:second-copy',
                                    actor=replace(given.actor, generation=2, session='replacement'))
        self.assertEqual(len(one(subject, evidence, passes=[given, replace_same_slot]).missed_passes), 1)

    def test_checked_historical_miss_survives_revised_evidence_and_custody(self):
        subject = spec(deadline=at(12))
        missing = proof(subject, 3, 'provider:missing', False)
        initial = one(subject, [missing])
        managed = pass_for([initial])
        checked = replace(managed, url='board:original', items=(
            replace(managed.items[0], eligible_at=at(3), due=at(12), miss_eligible=True),
        ))
        new_owner = replace(subject, assignment='successor', issued_at=at(13))
        changed = proof(subject, 16, 'provider:unknown', None, complete=False)
        history = dict(now=at(20), passes=[checked])
        restored, = reconcile_reviews([subject, new_owner], [missing, changed], **history)
        self.assertEqual(restored.coverage, 'unknown')
        self.assertEqual(restored.historical_misses, (checked,))
        routes = (
            ReviewRoute(WORKSPACE, RUN, ASSIGNMENT, 'orchestrator', LANE, reports_to='lead'),
            ReviewRoute(WORKSPACE, RUN, 'successor', 'orchestrator', LANE, reports_to='lead'),
            ReviewRoute(WORKSPACE, RUN, 'lead', 'lead', root=True),
        )
        exception, = review_routes([restored], routes)
        self.assertEqual((exception.owner, exception.recipient, exception.reason),
                         (ASSIGNMENT, 'lead', 'missed'))

        for unread in (replace(checked, complete=False), replace(checked, url=''),
                       replace(checked, state='folded'), replace(checked, state='failed')):
            result, = reconcile_reviews([subject, new_owner], [missing, changed], now=at(20),
                                        passes=[unread])
            self.assertFalse(result.historical_misses)
        answer = respond(initial, checked, kind='follow', at=at(14), published_at=at(15))
        wrong = replace(answer, actor=actor('successor', generation=2))
        for response, open_miss in ((wrong, True), (answer, False)):
            result, = reconcile_reviews([subject, new_owner], [missing, changed],
                                        responses=[response], **history)
            self.assertEqual(bool(result.historical_misses), open_miss)
            self.assertEqual(result.state, 'unknown')

    def test_dispatch_preserves_deadline_and_requires_linked_progress(self):
        subject = spec(condition='attempt-outcome', dispatch=True, deadline=at(8))
        revision = replace(subject, issued_at=at(10), deadline=at(40))
        failure = proof(subject, 4, 'provider:terminal', False, operation_id='original')
        start_only = proof(subject, 14, 'provider:start', None, complete=False,
                           operation_id='replacement', predecessor_operation='original')
        unrelated = proof(subject, 15, 'provider:unrelated', operation_id='other')
        progress = proof(subject, 17, 'provider:progress', operation_id='replacement',
                         predecessor_operation='original')
        late_other = replace(unrelated, occurred_at=at(2))
        stale_same = replace(late_other, operation_id='original', predecessor_operation='original')
        for evidence, state in (([failure, late_other], 'still-failing'),
                                ([failure, stale_same], 'still-failing'),
                                ([failure, start_only, unrelated], 'unknown'),
                                ([failure, start_only, unrelated, progress], 'verified')):
            finding, = reconcile_reviews([subject, revision], evidence, now=at(20),
                                         custody=[gates(revision, 19)])
            self.assertEqual((finding.state, finding.due), (state, at(8)))

    def test_a_recurrence_after_verified_recovery_earns_its_own_first_deadline(self):
        first = spec(condition='attempt-outcome', dispatch=True, deadline=at(8))
        repost = replace(first, issued_at=at(6), deadline=at(30))
        recurrence = replace(first, issued_at=at(26), deadline=at(60))
        failed = proof(first, 4, 'provider:terminal', False)
        recovered = proof(first, 12, 'provider:progress', True)
        again = proof(first, 30, 'provider:terminal-again', False)
        # Before any recovery a re-post keeps the original due time.
        finding, = reconcile_reviews([first, repost], [failed], now=at(20),
                                     custody=[gates(repost, 19)])
        self.assertEqual((finding.state, finding.due), ('still-failing', at(8)))
        # A recovery verified at 12 closes that occurrence; the failure seen again at 30 is a
        # new one that starts from the deadline issued for it, not the closed one's.
        finding, = reconcile_reviews([first, repost, recurrence], [failed, recovered, again],
                                     now=at(35), custody=[gates(recurrence, 34)])
        self.assertEqual((finding.state, finding.due), ('still-failing', at(60)))
        # With no duty issued after the recovery, the latest one stands; the closed
        # occurrence's earliest deadline is not carried into the new one.
        finding, = reconcile_reviews([first, repost], [failed, recovered, again], now=at(35),
                                     custody=[gates(repost, 34)])
        self.assertEqual((finding.state, finding.due), ('still-failing', at(30)))

    def test_the_first_issued_duty_sets_the_original_due_time_even_when_a_repost_moves_it(self):
        first = spec(condition='attempt-outcome', dispatch=True, deadline=at(120))
        failed = proof(first, 4, 'provider:terminal', False)
        for label, revised in (('earlier', at(100)), ('later', at(140))):
            with self.subTest(label):
                repost = replace(first, issued_at=at(6), deadline=revised)
                finding, = reconcile_reviews([first, repost], [failed], now=at(20),
                                             custody=[gates(repost, 19)])
                self.assertEqual(finding.due, at(120))
                # Delivery order does not matter: the earliest issuance decides.
                finding, = reconcile_reviews([repost, first], [failed], now=at(20),
                                             custody=[gates(repost, 19)])
                self.assertEqual(finding.due, at(120))

    def test_follow_rechecks_only_count_new_eligible_misses_and_never_hide_changed_evidence(self):
        subject = spec()
        missing = proof(subject, 1, 'provider:missing', False)
        initial = one(subject, [missing])
        first = pass_for([initial])
        answer = respond(initial, first, 'follow')
        attempt = proof(subject, 11, answer.proof, outcome='dispatch-request')
        for context in ([], [attempt]):
            evidence = [missing, *context]
            waiting = one(subject, evidence, passes=[first], responses=[answer])
            self.assertTrue(review_answered(waiting, ASSIGNMENT))
            self.assertFalse(waiting.verified_at or waiting.missed_passes)
            self.assertEqual(waiting.response_state, 'follow' if context else 'unverified')
            stale = one(subject, [*evidence, replace(missing, revision='changed', at=at(19))],
                        passes=[first], responses=[answer])
            self.assertEqual(stale.response_state, 'stale')
            self.assertFalse(review_answered(stale, ASSIGNMENT))
            due = one(subject, evidence, minute=30, passes=[first], responses=[answer])
            self.assertEqual((due.response_state, due.missed_passes), ('follow-due', ()))
            self.assertFalse(review_answered(due, ASSIGNMENT))
            later = pass_for([due], holder=actor(slot=2), minute=31)
            missed = one(subject, evidence, minute=33, passes=[first, later], responses=[answer])
            self.assertEqual(missed.missed_passes, (later.id,))

    def test_follow_cannot_borrow_a_passive_delivery_or_roll_past_a_source_deadline(self):
        subject = spec(deadline=at(16))
        missing = proof(subject, 1, 'provider:missing', False)
        initial = one(subject, [missing])
        first = pass_for([initial])
        answer = respond(initial, first, 'follow')
        self.assertFalse(response_delivered(answer, [pass_for([initial], required=False)]))
        self.assertFalse(response_delivered(replace(answer, by=at(1500)), [first]))
        overdue = one(subject, [missing], passes=[first], responses=[answer])
        self.assertEqual(overdue.response_state, 'follow-due')
        self.assertFalse(review_answered(overdue, ASSIGNMENT))

    def test_an_unsupported_explanation_cannot_erase_an_omission_at_expiry(self):
        subject = spec()
        missing = proof(subject, 1, 'provider:missing', False)
        initial = one(subject, [missing])
        first = pass_for([initial])
        answer = respond(initial, first, 'explained')
        for minute in (20, 25):
            reviewed = one(subject, [missing], minute=minute, passes=[first], responses=[answer])
            self.assertEqual(reviewed.missed_passes, (first.id,))

    def test_edited_self_authored_and_wrong_proof_cannot_clear_a_delivered_item(self):
        subject = spec()
        missing = proof(subject, 2, 'independent:missing', False)
        finding = one(subject, [missing])
        managed = pass_for([finding])
        answer = respond(finding, managed)
        wrong_scope = proof(subject, 14, answer.proof, scope='project:other')
        self_authored = proof(subject, 15, answer.proof, actor=ASSIGNMENT)
        final = one(subject, [missing, wrong_scope, self_authored], passes=[managed], responses=[answer])
        self.assertEqual((final.state, final.coverage), ('reported-fixed', 'missed'))
        edited = proof(subject, 16, answer.proof, edited=True)
        final = one(subject, [missing, edited], passes=[managed], responses=[answer])
        self.assertNotEqual(final.state, 'verified')
        verified = proof(subject, 16, answer.proof)
        final = one(subject, [missing, verified], passes=[managed], responses=[answer])
        self.assertEqual((final.state, final.response_state), ('verified', 'verified'))
        contradiction = replace(missing, at=at(18))
        final = one(subject, [missing, contradiction], passes=[managed], responses=[answer])
        self.assertEqual(final.state, 'contradicted')
        self.assertEqual(reviews_for([final], (), workspace=WORKSPACE, run=RUN,
                                     assignment=ASSIGNMENT, mode='fixed'), (final,))

    def test_receipt_rejects_replaced_session_other_board_or_reused_role(self):
        finding = one(spec())
        managed = pass_for([finding])
        answer = respond(finding, managed)
        self.assertTrue(response_delivered(answer, [managed]))
        for altered in (replace(managed.actor, session='replacement', generation=2),
                        replace(managed.actor, repo='other/repo'),
                        replace(managed.actor, issue=174),
                        replace(managed.actor, assignment='other-orchestrator'),
                        replace(managed.actor, actor='another-actor')):
            self.assertFalse(response_delivered(replace(answer, actor=altered), [managed]))
        self.assertFalse(response_delivered(replace(answer, occurrence='other'), [managed]))

    def test_valid_wait_answers_the_deadline_and_lift_recovers_same_obligation(self):
        subject = spec(deadline=at(17), dispatch=True)
        missing = proof(subject, 1, 'attempts:missing', False)
        hold = wait(subject)
        finding = one(subject, [missing], holds=[hold], custody=[gates(subject, 8, held=True)], minute=9)
        managed = pass_for([finding])
        answer = respond(finding, managed, 'explained', proof=hold.source)
        waiting = one(subject, [missing], holds=[hold], custody=[gates(subject, 8, held=True)],
                      passes=[managed], responses=[answer])
        self.assertEqual((waiting.state, waiting.coverage), ('explained', 'completed'))
        self.assertEqual(waiting.due, at(17))
        self.assertIsNone(waiting.verified_at or None)
        self.assertFalse(waiting.dispatch_ready)

        later = replace(hold, at=at(7), recheck=at(40))
        expired = one(subject, [missing], holds=[later, hold], custody=[gates(subject, 27, held=True)],
                      passes=[managed], responses=[answer], minute=27)
        self.assertIsNone(expired.hold)
        self.assertFalse(expired.dispatch_ready)
        self.assertEqual(expired.response_state, 'recheck-due')

        lifted = replace(hold, lifted_at=at(21))
        resumed = one(subject, [missing], holds=[hold, lifted], custody=[gates(subject, 22)],
                      passes=[managed], responses=[answer], minute=24)
        self.assertEqual((resumed.id, resumed.occurrence), (waiting.id, waiting.occurrence))
        self.assertEqual(resumed.eligible_at, at(21))
        self.assertTrue(resumed.dispatch_ready)
        self.assertNotEqual(resumed.revision, waiting.revision)

    def test_only_a_proven_fact_change_can_end_a_verified_hold_early(self):
        subject = spec(deadline=at(17), dispatch=True)
        initial = proof(subject, 0, 'attempts:missing', False)
        unread = ReviewEvidence(WORKSPACE, RUN, PROJECT, CARD, subject.outcome, at(9),
                                'unread', None, authoritative=True)
        hold = wait(subject)
        before = one(subject, [initial], custody=[gates(subject, 8, held=True)], minute=8)
        delivered = pass_for([before])
        answer = respond(before, delivered, 'explained', proof=hold.source)

        observations = {
            'no reads': [],
            'first read unavailable': [unread],
            'unread after a failure': [initial, unread],
            'same fact after an unread interval': [initial, unread, replace(initial, at=at(13))],
            'first negative read': [replace(initial, at=at(13))],
            'incomplete read': [initial, replace(initial, at=at(13), complete=False,
                                                 revision='partial-read')],
        }
        for case, observed in observations.items():
            with self.subTest(case=case):
                waiting = one(subject, observed, holds=[hold], custody=[gates(subject, 19, held=True)],
                              passes=[delivered], responses=[answer])
                self.assertEqual(waiting.state, 'explained')
                self.assertEqual(waiting.hold.recheck, hold.recheck)
                self.assertEqual(waiting.due, at(17))
                self.assertFalse(waiting.missed_passes)
                self.assertFalse(waiting.dispatch_ready)
                self.assertEqual(waiting.verified_at, '')

        changed = replace(initial, at=at(6), revision='new-attempt-evidence')
        later_change = replace(changed, at=at(8), revision='another-attempt-evidence')
        recheck = one(subject, [initial, changed, later_change, unread], holds=[hold],
                      custody=[gates(subject, 19, held=True)], passes=[delivered], responses=[answer])
        self.assertIsNone(recheck.hold)
        self.assertEqual(recheck.state, 'unknown')
        self.assertFalse(recheck.dispatch_ready)

        started = one(subject, [unread, proof(subject, 14, 'pr:acme/otto#42')], holds=[hold],
                      passes=[delivered], responses=[answer])
        self.assertIsNone(started.hold)
        self.assertEqual(started.state, 'verified')
        self.assertEqual(started.verified_at, at(14))

        for existing, end in ((hold, 25), (replace(hold, lifted_at=at(21)), 21)):
            past_end = one(subject, [unread], holds=[existing], minute=end,
                           custody=[gates(subject, end, complete=False)],
                           passes=[delivered], responses=[answer])
            self.assertIsNone(past_end.hold)
            self.assertEqual(past_end.eligible_at, at(end))
            self.assertEqual(past_end.occurrence, before.occurrence)
            self.assertFalse(past_end.dispatch_ready)

    def test_distinct_independent_lanes_group_but_same_lane_cards_do_not(self):
        a = spec(target='task:chat/A')
        b = spec(target='task:chat/B')
        c = spec(target='task:other/C', scope='project:other', lane='lane:delivery')
        evidence = [proof(row, 2, f'proof:{row.target}', False, mechanism='assignment-sync')
                    for row in (a, b, c)]
        rows = reconcile_reviews([a, b, c], evidence, now=at(20))
        self.assertEqual(systemic_reviews(row for row in rows if row.spec.lane == LANE), ())
        group, = systemic_reviews(rows)
        self.assertEqual(group.lanes, ('lane:delivery', LANE))
        self.assertEqual(set(group.findings), {a.id, b.id, c.id})

    def test_routes_one_level_and_escalate_only_required_supervisor_omissions(self):
        subject = spec()
        evidence = [proof(subject, 1, 'independent:missing', False)]
        initial = one(subject, evidence)
        routes = [ReviewRoute(WORKSPACE, RUN, ASSIGNMENT, 'orchestrator', LANE, 'lead'),
                  ReviewRoute(WORKSPACE, RUN, 'lead', 'release-lead', 'release:core', 'owner'),
                  ReviewRoute(WORKSPACE, RUN, 'owner', 'chairman', WORKSPACE, root=True)]
        first = pass_for([initial])
        child_miss = one(subject, evidence, passes=[first])
        exception, = review_routes([child_miss], routes)
        self.assertEqual((exception.reason, exception.recipient), ('missed', 'lead'))
        self.assertEqual(reviews_for([child_miss], routes, workspace=WORKSPACE, run=RUN,
                                     assignment='owner'), ())

        parent = actor('lead', 2, issue=174, scope='release:core', role='release-lead')
        passive = pass_for([child_miss], holder=parent, minute=13, required=False)
        with_passive = one(subject, evidence, passes=[first, passive])
        self.assertEqual(review_routes([with_passive], routes), (exception,))
        responsible = pass_for([child_miss], holder=parent, minute=13)
        with_miss = one(subject, evidence, passes=[first, responsible])
        self.assertEqual({(e.reason, e.recipient) for e in review_routes([with_miss], routes)},
                         {('missed', 'lead'), ('parent-missed', 'owner')})
        self.assertEqual(reviews_for([with_miss], routes, workspace=WORKSPACE, run=RUN,
                                     assignment='owner'), (with_miss,))
        answer = respond(child_miss, responsible, 'follow', at=at(14))
        handled = one(subject, evidence, passes=[first, responsible], responses=[answer])
        self.assertTrue(review_answered(handled, 'lead'))
        self.assertFalse(review_answered(handled, ASSIGNMENT))
        self.assertEqual(review_routes([handled], routes), (exception,))
        due = one(subject, evidence, passes=[first, responsible], responses=[answer], minute=30)
        self.assertFalse(review_answered(due, 'lead'))
        self.assertEqual(review_routes([due], routes), (exception,))
        child_again = pass_for([initial], holder=actor(slot=3), minute=16)
        parent_again = pass_for([initial], holder=replace(parent, slot='slot:lead/4'), minute=19)
        reopened = one(subject, evidence, passes=[first, responsible, child_again, parent_again],
                       responses=[answer], minute=21)
        routed = {e.recipient: e for e in review_routes([reopened], routes)}
        self.assertFalse(review_answered(reopened, 'lead', routed['lead'].latest_miss))
        self.assertEqual(routed['owner'].latest_miss, at(20))
        self.assertEqual({(e.reason, e.recipient) for e in review_routes([reopened], routes)},
                         {('repeated-miss', 'lead'), ('parent-missed', 'owner')})
        replacement = replace(routes[1], reports_to=ASSIGNMENT)
        self.assertEqual(review_parent([routes[0], replacement], workspace=WORKSPACE, run=RUN,
                                       assignment=ASSIGNMENT)[1], 'Cyclic reporting relationship')

    def test_checked_history_preserves_original_times_and_unpublished_answers_do_not_count(self):
        finding = one(spec())
        managed = replace(pass_for([finding]), completed_at=at(13))
        answer = respond(finding, managed, published_at=managed.completed_at)
        wire = asdict(answer)
        wire['id'] = wire.pop('finding_id')
        wire.pop('actor')
        envelope = dict(binding=asdict(managed.actor), receipt={
            'id': managed.id, 'at': managed.at, 'complete': True,
            'items': [asdict(item) for item in managed.items],
        }, responses=[wire], completed=True, completed_at=managed.completed_at, url=answer.receipt)
        passed, answered = review_records([envelope])
        self.assertEqual(passed, (replace(managed, url=answer.receipt),))
        self.assertEqual(answered, (answer,))
        self.assertTrue(response_delivered(answered[0], passed))
        self.assertEqual(review_records([dict(envelope, url=None)])[1], ())
        self.assertEqual(review_records([dict(envelope, completed=False)])[1], ())

        current = pass_for([], holder=actor(slot=2), minute=15)
        envelope['binding'] = asdict(current.actor)
        old = dict(envelope['receipt'], binding=asdict(managed.actor))
        envelope['receipt'] = dict(id=current.id, at=current.at, complete=True, items=[], prior=[old])
        envelope['completed_at'] = at(16)
        passed, answered = review_records([envelope])
        self.assertEqual(answered, (replace(answer, published_at=at(16)),))
        self.assertTrue(response_delivered(answered[0], passed))
        self.assertEqual(one(finding.spec, passes=passed, responses=answered, minute=14).responses, ())
        old['binding']['session'] = 'another-session'
        self.assertEqual(review_records([envelope])[1], ())

    def test_four_items_show_one_miss_or_one_coverage_gap(self):
        subjects = [spec(target=f'task:chat/{card}') for card in ('A', 'B', 'C', 'D')]
        evidence = [proof(subject, 1, 'source:missing', False) for subject in subjects]
        holds = [wait(subject, source=f'board:{subject.target}') for subject in subjects[:2]]
        findings = reconcile_reviews(subjects, evidence, holds=holds, now=at(9))
        by_target = {row.spec.target[-1]: row for row in findings}
        managed = replace(pass_for(findings), completed_at=at(16))
        answers = [respond(by_target[card], managed, 'explained', proof=hold.source)
                   for card, hold in zip(('A', 'B'), holds)]
        answers.append(respond(by_target['C'], managed, proof='pr:Acme/Otto#42'))
        evidence.append(proof(subjects[2], 14, 'https://github.com/acme/otto/pull/42'))
        complete = reconcile_reviews(subjects, evidence, holds=holds, passes=[managed],
                                     responses=answers, now=at(20))
        self.assertEqual({row.spec.target[-1]: row.state for row in complete},
                         {'A': 'explained', 'B': 'explained', 'C': 'verified', 'D': 'unanswered'})
        self.assertEqual(next(row for row in complete if row.spec.target[-1] == 'C').response_state,
                         'verified')

        folded = replace(managed, complete=False, items=tuple(item for item in managed.items
                                                              if item.id != by_target['D'].id))
        incomplete = reconcile_reviews(subjects, evidence, holds=holds, passes=[folded],
                                       responses=answers, now=at(20))
        self.assertFalse(any(row.missed_passes for row in incomplete))
        self.assertEqual(next(row for row in incomplete if row.spec.target[-1] == 'D').coverage,
                         'coverage-gap')


if __name__ == '__main__':
    unittest.main()
