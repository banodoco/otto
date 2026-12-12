"""Offline launch boundary with the real capacity store, board reader and admission."""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
import unittest

from otto import boards
from otto.dispatch_binding import confirmed_worker
from otto.dispatch_capacity import CapacityRefusal
from otto.dispatch_types import Finding
from test_dispatch_admission import (
    BASE, CASES, EXTRA, FakeProofs, Rig, TASK, card, resume_rig,
)


def reserved(test, cards=None, *, scope="lane:alpha"):
    """Commit through HB and expose its exact emitted body via the fake provider."""
    rig = Rig(test, cards)
    plan = rig.plan(scope=scope)
    return rig, plan, _confirmed(rig, plan)


def _confirmed(rig, plan, operation="fixture-claim", *, task=None):
    prepare = rig.prepare
    posts = []

    def capture(board, message, sender):
        posts.append((boards.format_message(message, extra_types=EXTRA), sender.provider_author))
        return prepare(board, message, sender)

    rig.prepare = capture
    try:
        result = rig.commit(plan, operation, task=task)
    finally:
        rig.prepare = prepare
    ((body, poster),) = posts
    created = "2026-12-10T10:23:00Z"
    rig.world.native.append({"id": 1001 + len(rig.world.native), "body": body, "user": {"login": poster},
                             "created_at": created, "updated_at": created})
    with rig.store.guard(result.receipt.task) as guard:
        return rig.store.reconcile(guard, result.receipt, rig.snapshot())


def record_started(rig, receipt, launch_receipt="fixture-launch"):
    """Observe a checked launch proof via TD's existing fake evidence reader."""
    reservation = rig.snapshot().tasks[receipt.task].reservation
    event = deepcopy(CASES["E02"]["input"]["events"][1])
    event.update(event_id="start-" + receipt.operation_id,
                 task=receipt.task, attempt=receipt.attempt, causes=[receipt.attempt],
                 actor=reservation.subject, subject=reservation.subject)
    event["data"].update(launch_receipt=launch_receipt, base=reservation.data["base"],
                         binding=receipt.worker_binding)
    event["observed_source"]["created_at"] = "2026-12-10T10:24:00Z"
    rig.launches = getattr(rig, "launches", []) + [event]
    rig.world.proofs = FakeProofs(extra=rig.launches)
    comment, = rig.world.native_comments([event])
    rig.world.native.append({**comment, "id": 1001 + len(rig.world.native)})


class WorkerBindingTests(unittest.TestCase):
    def refused(self, rig, plan, receipt, *, refresh=None, **options):
        with self.assertRaises(CapacityRefusal):
            with confirmed_worker(rig.store, plan, receipt, refresh=refresh or rig.refresh, **options):
                self.fail("unverified worker authorized")

    def test_exact_reservation_then_exact_started_proof(self):
        item = card()
        admission = {**item.fields["admission"], "bases": {"fixture/one": "a" * 40}}
        rig, plan, receipt = reserved(self, [replace(item, fields={"admission": admission})])
        rig.restart()
        path = rig.store.paths[receipt.pool]
        before = path.read_bytes()
        with confirmed_worker(rig.store, plan, receipt, refresh=rig.refresh) as choice:
            self.assertEqual(choice, plan.choice())
            self.assertEqual(choice.bases["fixture/one"], "a" * 40)
        self.refused(rig, plan, receipt, started=True, launch_receipt="fixture-launch")
        record_started(rig, receipt)
        self.refused(rig, plan, receipt)
        self.refused(rig, plan, receipt, started=True)
        self.refused(rig, plan, receipt, started=True, launch_receipt="another-launch")
        with confirmed_worker(rig.store, plan, receipt, refresh=rig.refresh,
                              started=True, launch_receipt="fixture-launch") as active:
            self.assertEqual(active, choice)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(rig.sent), 1)

    def test_guard_spans_refresh_and_handoff_and_releases_on_interruption(self):
        rig, plan, receipt = reserved(self)
        original = rig.store.guard
        observed = []

        @contextmanager
        def track(task):
            with original(task) as guard:
                observed.append(guard)
                yield guard

        def refresh():
            observed[-1].check(TASK)
            return rig.refresh()

        rig.store.guard = track
        with self.assertRaises(InterruptedError):
            with confirmed_worker(rig.store, plan, receipt, refresh=refresh):
                observed[-1].check(TASK)
                raise InterruptedError
        with self.assertRaises(CapacityRefusal):
            observed[-1].check(TASK)

    def test_original_plan_and_durable_confirmation_required(self):
        rig, plan, receipt = reserved(self)
        for changes in (dict(outcome="unknown"), dict(verified_event_link=None),
                        dict(operation_id="another"), dict(attempt="earlier"),
                        dict(allocation_id="other"), dict(worker_binding="worker-2/g1")):
            with self.subTest(changes=changes):
                self.refused(rig, plan, replace(receipt, **changes))
        self.refused(rig, replace(plan, admitted=(replace(plan.choice(), route="other"),)), receipt)
        self.refused(rig, rig.plan(), receipt)
        # A local coordinator with the same declarative IDs has no committed
        # operation. A valid snapshot from the original cannot supply it.
        self.refused(Rig(self), plan, receipt, refresh=rig.refresh)
        rig.store.paths[receipt.pool].unlink()
        self.refused(rig, plan, receipt)

    def test_no_substitution_even_with_a_recomputed_plan_and_identical_card_digests(self):
        rig, plan, receipt = reserved(self)
        old = plan.snapshot.tasks[TASK]
        new = replace(old, card=card(priority=42))
        altered = replace(plan.snapshot, tasks={**plan.snapshot.tasks, TASK: new})
        replacement = rig.plan(snapshot=altered)
        rig.world.observation = replace(rig.world.observation, cards=(new.card,))
        self.refused(rig, plan, receipt)
        self.refused(rig, replacement, receipt)

    def test_no_stale_context_changed_card_or_ambiguous_capacity(self):
        rig, plan, receipt = reserved(self)
        snapshot, context = rig.refresh()
        state = snapshot.tasks[TASK]
        pool = snapshot.allocations[receipt.pool]
        issue = Finding("unresolved", "source", "detail", "owner", "repair")
        for changed in (
                replace(snapshot, identity=replace(snapshot.identity, run="other")),
                replace(snapshot, identity=replace(snapshot.identity, repository="other/workspace")),
                replace(snapshot, identity=replace(snapshot.identity, source_sha="c" * 40)),
                replace(snapshot, actors=tuple(
                    replace(actor, authority_ref="changed") if actor.key == context.tick.dispatcher
                    else actor for actor in snapshot.actors)),
                replace(snapshot, tasks={TASK: replace(state, card=card(binding="changed"))}),
                replace(snapshot, tasks={TASK: replace(state, holder=None)}),
                replace(snapshot, tasks={TASK: replace(state, possible_writer=True)}),
                replace(snapshot, findings=(issue,)),
                replace(snapshot, findings=(replace(issue, task=TASK),)),
                replace(snapshot, allocations={receipt.pool: replace(pool, charges=pool.charges * 2)}),
                replace(snapshot, allocations={receipt.pool: replace(pool, coverage="unknown")}),
                replace(snapshot, capacity=plan.snapshot.capacity),
                replace(snapshot, events=()),
        ):
            self.refused(rig, plan, receipt, refresh=lambda: (changed, context))
        rig.tick = replace(rig.tick, evidence="another-tick")
        self.refused(rig, plan, receipt)

    def test_reconciled_capacity_alone_does_not_authorize_another_post(self):
        rig, plan, receipt = reserved(self)
        row, = rig.world.native
        # This is still a valid event-link match in the capacity projection.
        # An alternative body or repository base is not the committed post.
        for change in (row["body"].replace(BASE, "d" * 40),
                       row["body"].replace("fixture/one", "fixture/two"),
                       row["body"].replace('"version":1', '"version": 1')):
            self.assertNotEqual(change, row["body"])
            rig.world.native = [{**row, "body": change}]
            self.refused(rig, plan, receipt)
        rig.world.native = []
        self.refused(rig, plan, receipt)

    def test_resume_is_not_a_new_worker_start(self):
        rig = resume_rig(self)
        plan = rig.plan()
        self.assertEqual(plan.choice().kind, "resume")
        receipt = _confirmed(rig, plan)
        self.assertEqual(receipt.outcome, "confirmed")
        self.assertEqual(rig.snapshot().tasks[TASK].phase, "resume-admitted")
        self.refused(rig, plan, receipt)
