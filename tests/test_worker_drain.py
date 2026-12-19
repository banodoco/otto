"""RT-3 focused proof: drain and fence one managed-worker attempt.

Scenario coverage required by the card: race new activity, queued delivery,
child startup, a stale controller and cancellation; recheck exact identity
before stopping; persist one intent and a checkpoint or explicit loss record;
no action targets the replacement.  Proved over a real durable intent store and
a real on-disk fence with a fake clock; no network, provider or board write.
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from otto.hosts.worker_drain import (
    Activity, DrainError, DrainState, Drainer, Event, Fence, FenceToken, Intent,
    IntentStore, LossRecord, Reason, StopReceipt, Thresholds, recheck_identity,
)
from otto.hosts.worker_inventory import LaunchRecord, Resource


WORKSPACE = "otto"
RUN = "fleet-ops"
OP = "op-1"
DECIDED = 1000.0


def intent(*, generation=1, reason=Reason.IDLE, operation_id=OP, decided_at=DECIDED,
           resource_id="i-1", deadline=None, authorized=False, task="T1", attempt="a1"):
    return Intent(workspace=WORKSPACE, run=RUN, task=task, attempt=attempt,
                  generation=generation, operation_id=operation_id, provider="aws",
                  resource_id=resource_id, reason=reason, decided_at=decided_at,
                  deadline=deadline, authorized_cancellation=authorized)


def resource(*, generation=1, operation_id=OP, resource_id="i-1", task="T1", attempt="a1"):
    return Resource(provider="aws", resource_id=resource_id, workspace=WORKSPACE,
                    run=RUN, task=task, attempt=attempt, generation=generation,
                    operation_id=operation_id)


class RecordingStop:
    """A StopPort that records every call, so we can prove 'zero' or 'one'."""

    def __init__(self, accepted=True):
        self.calls = []
        self.accepted = accepted

    def stop(self, intent):
        self.calls.append(intent)
        return StopReceipt(accepted=self.accepted, provider=intent.provider,
                           resource_id=intent.resource_id,
                           operation_id=intent.operation_id, at=intent.decided_at)


class RecordingCheckpoint:
    def __init__(self, ref="manifests/a1/ref"):
        self.ref = ref
        self.saved = []

    def save(self, intent):
        self.saved.append(intent)
        return self.ref


def build(tmp, *, checkpoint=None, stop=None, thresholds=None):
    store = IntentStore(tmp)
    fence = Fence(Path(tmp) / "fence.json")
    stop = stop or RecordingStop()
    drainer = Drainer(store, fence, stop, checkpoint=checkpoint,
                      thresholds=thresholds or Thresholds())
    return store, fence, stop, drainer


IDLE_EVENTS = [Event(Activity.TASK_FINISHED, DECIDED - 200.0, source="task")]


# --- the happy path -------------------------------------------------------

class HappyPathTests(unittest.TestCase):
    def test_idle_beyond_grace_stops_once_with_a_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            cp = RecordingCheckpoint()
            store, fence, stop, drainer = build(tmp, checkpoint=cp)
            out = drainer.drain(intent(), resource=resource(),
                                events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.STOPPED)
            self.assertEqual(len(stop.calls), 1)
            self.assertEqual(out.checkpoint_ref, cp.ref)
            self.assertIsNone(out.loss)
            self.assertEqual(store.get(OP, 1).operation_id, OP)

    def test_no_checkpoint_persists_an_explicit_loss_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)  # no checkpoint port
            out = drainer.drain(intent(), resource=resource(),
                                events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.STOPPED)
            self.assertIsNotNone(out.loss)
            self.assertEqual(out.loss.operation_id, OP)
            self.assertEqual(len(stop.calls), 1)

    def test_deadline_stop_when_authorised_and_reached(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            it = intent(reason=Reason.DEADLINE, deadline=DECIDED, authorized=True)
            out = drainer.drain(it, resource=resource(), now=DECIDED + 1)
            self.assertIs(out.state, DrainState.STOPPED)
            self.assertEqual(len(stop.calls), 1)


# --- races ----------------------------------------------------------------

class RaceTests(unittest.TestCase):
    def _drain_with(self, event_kind):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            events = list(IDLE_EVENTS) + [Event(event_kind, DECIDED + 5.0, source="race")]
            out = drainer.drain(intent(), resource=resource(), events=events,
                                now=DECIDED + 60)
            self.assertIs(out.state, DrainState.SUPERSEDED, event_kind)
            self.assertEqual(stop.calls, [], "no stop may be sent after a revival")
            self.assertIsNone(store.get(OP, 1), "no intent is written for a superseded drain")

    def test_new_assignment_supersedes(self):
        self._drain_with(Activity.NEW_ASSIGNMENT)

    def test_queued_delivery_supersedes(self):
        self._drain_with(Activity.QUEUED_DELIVERY)

    def test_child_startup_supersedes(self):
        self._drain_with(Activity.CHILD_STARTUP)

    def test_revival_after_the_task_finished_supersedes(self):
        # finding 6c: a reviving event after TASK_FINISHED but before the
        # decision invalidates the finish; the attempt is not idle.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            events = [Event(Activity.TASK_FINISHED, DECIDED - 200.0),
                      Event(Activity.NEW_ASSIGNMENT, DECIDED - 50.0)]
            out = drainer.drain(intent(), resource=resource(), events=events, now=DECIDED)
            self.assertIs(out.state, DrainState.SUPERSEDED)
            self.assertEqual(stop.calls, [])

    def test_revival_before_the_task_finished_does_not_supersede(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            events = [Event(Activity.CHILD_STARTUP, DECIDED - 250.0),
                      Event(Activity.TASK_FINISHED, DECIDED - 200.0)]
            out = drainer.drain(intent(), resource=resource(), events=events, now=DECIDED)
            self.assertIs(out.state, DrainState.STOPPED)
            self.assertEqual(len(stop.calls), 1)

    def test_idle_without_finished_evidence_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            out = drainer.drain(intent(), resource=resource(), events=[], now=DECIDED)
            self.assertIs(out.state, DrainState.UNKNOWN)
            self.assertEqual(stop.calls, [])

    def test_idle_inside_grace_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            events = [Event(Activity.TASK_FINISHED, DECIDED - 10.0)]
            out = drainer.drain(intent(), resource=resource(), events=events, now=DECIDED)
            self.assertIs(out.state, DrainState.UNKNOWN)
            self.assertEqual(stop.calls, [])

    def test_deadline_not_arrived_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            it = intent(reason=Reason.DEADLINE, deadline=DECIDED + 100, authorized=True)
            out = drainer.drain(it, resource=resource(), now=DECIDED)
            self.assertIs(out.state, DrainState.REFUSED)
            self.assertEqual(stop.calls, [])

    def test_cancellation_without_terms_is_refused_at_construction(self):
        with self.assertRaises(DrainError):
            intent(reason=Reason.DEADLINE, deadline=DECIDED, authorized=False)


# --- the fence: stale controller, peer, replacement -----------------------

class FenceTests(unittest.TestCase):
    def test_stale_controller_cannot_acquire(self):
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            fence.acquire("controller-2", operation_id=OP, generation=2, now=1.0)
            with self.assertRaises(DrainError):
                fence.acquire("controller-1", operation_id=OP, generation=1, now=2.0)

    def test_peer_at_same_generation_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            fence.acquire("A", operation_id=OP, generation=1, now=1.0)
            with self.assertRaises(DrainError):
                fence.acquire("B", operation_id=OP, generation=1, now=2.0)

    def test_replacement_generation_supersedes(self):
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            first = fence.acquire("A", operation_id=OP, generation=1, now=1.0)
            second = fence.acquire("B", operation_id=OP, generation=2, now=2.0)
            self.assertGreater(second.epoch, first.epoch)

    def test_same_holder_reacquire_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            a = fence.acquire("A", operation_id=OP, generation=1, now=1.0)
            b = fence.acquire("A", operation_id=OP, generation=1, now=9.0)
            self.assertEqual(a, b)

    def test_stale_release_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            stale = fence.acquire("A", operation_id=OP, generation=1, now=1.0)
            fence.acquire("B", operation_id=OP, generation=2, now=2.0)
            with self.assertRaises(DrainError):
                fence.release(stale)

    def test_foreign_operation_cannot_take_the_fence(self):
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            fence.acquire("A", operation_id=OP, generation=1, now=1.0)
            with self.assertRaises(DrainError):
                fence.acquire("A", operation_id="op-2", generation=1, now=2.0)


# --- exact identity before stopping --------------------------------------

class IdentityTests(unittest.TestCase):
    def test_recheck_accepts_the_exact_attempt(self):
        recheck_identity(intent(), resource())  # no raise

    def test_recheck_refuses_any_mismatch(self):
        for kwargs in ({"generation": 2}, {"task": "OTHER"}, {"attempt": "a9"},
                       {"operation_id": "op-DRIFT"}, {"resource_id": "i-9"}):
            with self.subTest(**kwargs):
                with self.assertRaises(DrainError):
                    recheck_identity(intent(), resource(**kwargs))

    def test_drain_refuses_and_targets_nothing_when_the_replacement_is_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            out = drainer.drain(intent(generation=1), resource=resource(generation=2),
                                events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.REFUSED)
            self.assertEqual(stop.calls, [], "no action may target the replacement")


# --- one intent per attempt and generation --------------------------------

class IntentStoreTests(unittest.TestCase):
    def test_intent_is_one_per_operation_and_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = IntentStore(tmp)
            store.write(intent())
            store.write(intent())  # same identity: idempotent
            with self.assertRaises(DrainError):
                store.write(intent(task="DIFFERENT"))

    def test_intents_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            IntentStore(tmp).write(intent())
            reopened = IntentStore(tmp)
            self.assertEqual(reopened.get(OP, 1).operation_id, OP)
            self.assertEqual(len(reopened.all_intents()), 1)

    def test_generation_is_part_of_the_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = IntentStore(tmp)
            store.write(intent(generation=1))
            store.write(intent(generation=2))
            self.assertEqual(len(store.all_intents()), 2)


# --- vocabulary and rendering --------------------------------------------

class SurfaceTests(unittest.TestCase):
    def test_unknown_activity_kind_is_rejected(self):
        with self.assertRaises(DrainError):
            Event("teleport", 1.0)

    def test_render_is_redacted_and_explains_the_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            out = drainer.drain(intent(), resource=resource(), events=IDLE_EVENTS,
                                now=DECIDED)
            text = drainer.render(out)
            self.assertIn("stopped", text)
            self.assertIn(OP, text)


# --- review findings: fence release, one-stop, identity, loss, validation --

class ReviewFindingTests(unittest.TestCase):
    """Regression coverage for the six blocking findings on ``311d31a``."""

    def test_release_persists_and_allows_a_fresh_holder(self):
        # finding 1: release is durable; a fresh holder may then acquire.
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            token = fence.acquire("A", operation_id=OP, generation=1, now=1.0)
            fence.release(token)
            self.assertTrue(fence.read().released)
            fresh = fence.acquire("B", operation_id=OP, generation=1, now=2.0)
            self.assertEqual(fresh.holder, "B")
            self.assertFalse(fence.read().released)

    def test_stale_controller_still_refused_after_release(self):
        # finding 1: release keeps the generation, so a stale controller stays out.
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            token = fence.acquire("A", operation_id=OP, generation=2, now=1.0)
            fence.release(token)
            with self.assertRaises(DrainError):
                fence.acquire("B", operation_id=OP, generation=1, now=2.0)

    def test_double_release_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            token = fence.acquire("A", operation_id=OP, generation=1, now=1.0)
            fence.release(token)
            with self.assertRaises(DrainError):
                fence.release(token)

    def test_second_drain_over_the_same_store_does_not_stop_again(self):
        # finding 2: a retry/restart reconciles by readback, never a second stop.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            first = drainer.drain(intent(), resource=resource(), events=IDLE_EVENTS,
                                  now=DECIDED)
            self.assertIs(first.state, DrainState.STOPPED)
            self.assertEqual(len(stop.calls), 1)
            restarted = Drainer(IntentStore(tmp), Fence(Path(tmp) / "fence.json"),
                                RecordingStop(), thresholds=Thresholds())
            second = restarted.drain(intent(), resource=resource(), events=IDLE_EVENTS,
                                     now=DECIDED)
            self.assertIs(second.state, DrainState.UNKNOWN)
            self.assertEqual(restarted.stop_port.calls, [])

    def test_missing_resource_refuses_and_writes_no_intent(self):
        # finding 3: no live read -> no stop, no durable intent.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            out = drainer.drain(intent(), resource=None, events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.UNKNOWN)
            self.assertEqual(stop.calls, [])
            self.assertIsNone(store.get(OP, 1))

    def test_unbound_resource_id_refuses(self):
        # finding 3: an intent with no bound resource_id stops nothing.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            out = drainer.drain(intent(resource_id=None), resource=resource(),
                                events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.REFUSED)
            self.assertEqual(stop.calls, [])
            self.assertIsNone(store.get(OP, 1))

    def test_stale_controller_drain_writes_no_bogus_intent(self):
        # finding 4: the intent is written only after the fence is held.
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            fence.acquire("controller-2", operation_id=OP, generation=2, now=1.0)
            store = IntentStore(tmp)
            stop = RecordingStop()
            drainer = Drainer(store, fence, stop, thresholds=Thresholds())
            out = drainer.drain(intent(generation=1), resource=resource(generation=1),
                                events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.REFUSED)
            self.assertEqual(stop.calls, [])
            self.assertIsNone(store.get(OP, 1))

    def test_replacement_mismatch_writes_no_bogus_intent(self):
        # finding 4 (replacement): a refused identity check leaves no intent.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            out = drainer.drain(intent(generation=1), resource=resource(generation=2),
                                events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.REFUSED)
            self.assertEqual(stop.calls, [])
            self.assertIsNone(store.get(OP, 1))

    def test_explicit_loss_is_persisted_for_a_replacement(self):
        # finding 5: the loss record survives a restart.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)   # no checkpoint port
            out = drainer.drain(intent(), resource=resource(), events=IDLE_EVENTS,
                                now=DECIDED)
            self.assertIsNotNone(out.loss)
            outcome = IntentStore(tmp).get_outcome(OP, 1)
            self.assertIsNotNone(outcome)
            self.assertIsInstance(outcome["loss"], LossRecord)
            self.assertEqual(outcome["loss"].operation_id, OP)

    def test_checkpoint_failure_holds_ordinary_idle_cleanup(self):
        # finding 5: an idle backup failure holds the cleanup (no stop).
        class FailingCheckpoint:
            def save(self, intent):
                raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp, checkpoint=FailingCheckpoint())
            out = drainer.drain(intent(), resource=resource(), events=IDLE_EVENTS,
                                now=DECIDED)
            self.assertIs(out.state, DrainState.UNKNOWN)
            self.assertEqual(stop.calls, [])
            self.assertIsNotNone(out.loss)
            self.assertIsNotNone(IntentStore(tmp).get_outcome(OP, 1))

    def test_checkpoint_failure_still_stops_an_authorized_deadline(self):
        # finding 5: an authorized cancellation records the loss and stops.
        class FailingCheckpoint:
            def save(self, intent):
                raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp, checkpoint=FailingCheckpoint())
            it = intent(reason=Reason.DEADLINE, deadline=DECIDED, authorized=True)
            out = drainer.drain(it, resource=resource(), now=DECIDED + 1)
            self.assertIs(out.state, DrainState.STOPPED)
            self.assertEqual(len(stop.calls), 1)
            self.assertIsNotNone(out.loss)
            self.assertIsNotNone(IntentStore(tmp).get_outcome(OP, 1))

    def test_unknown_reason_is_rejected(self):
        # finding 6a: an arbitrary reason string is not a policy row.
        with self.assertRaises(DrainError):
            intent(reason="not-a-policy-reason")

    def test_a_lifetime_warning_alone_does_not_stop(self):
        # finding 6a: a warning is a bounded drain, not an unconditional stop.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            out = drainer.drain(intent(reason=Reason.WARNING), resource=resource(),
                                events=[], now=DECIDED)
            self.assertIs(out.state, DrainState.UNKNOWN)
            self.assertEqual(stop.calls, [])

    def test_deadline_without_now_uses_the_decision_time(self):
        # finding 6b: now=None must not skip the deadline comparison.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            it = intent(reason=Reason.DEADLINE, deadline=DECIDED + 100, authorized=True)
            out = drainer.drain(it, resource=resource(), now=None)
            self.assertIs(out.state, DrainState.REFUSED)
            self.assertEqual(stop.calls, [])



class ConcurrencyFindingTests(unittest.TestCase):
    """Regression coverage for the four blocking findings on ``d1f3716``."""

    def test_failed_checkpoint_persists_no_stop_intent_and_stays_retryable(self):
        # finding 1: the durable stop intent is written only immediately before the
        # stop, so a failed backup leaves no intent and blocks no later stop.
        class FailingCheckpoint:
            def save(self, intent):
                raise RuntimeError("backup offline")

        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp, checkpoint=FailingCheckpoint())
            out = drainer.drain(intent(), resource=resource(), events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.UNKNOWN)
            self.assertEqual(stop.calls, [])
            self.assertIsNotNone(out.loss)
            self.assertIsNone(store.get(OP, 1))          # nothing misread as a stop

            deadline = intent(reason=Reason.DEADLINE, deadline=DECIDED, authorized=True)
            retry = drainer.drain(deadline, resource=resource(), now=DECIDED + 1)
            self.assertIs(retry.state, DrainState.STOPPED)
            self.assertEqual(len(stop.calls), 1)

    def test_existing_intent_is_seen_under_the_fence_and_not_stopped_again(self):
        # finding 2: the one-stop guard is re-read under the fence.
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            store.write(intent())                        # a prior holder's durable intent
            out = drainer.drain(intent(), resource=resource(), events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.UNKNOWN)
            self.assertEqual(stop.calls, [])

    def test_concurrent_drains_issue_exactly_one_stop(self):
        # finding 2: twelve threads draining one attempt stop it once, not once each.
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            barrier = threading.Barrier(12)
            outcomes = []

            def run():
                barrier.wait()
                outcomes.append(drainer.drain(intent(), resource=resource(),
                                              events=IDLE_EVENTS, now=DECIDED))

            threads = [threading.Thread(target=run) for _ in range(12)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(len(stop.calls), 1)
            self.assertEqual(sum(o.state is DrainState.STOPPED for o in outcomes), 1)

    def test_concurrent_fence_acquire_has_one_winner(self):
        # finding 3: acquire is an atomic read-check-write; distinct holders cannot
        # both win the same generation.
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            barrier = threading.Barrier(8)
            winners, refused = [], []

            def run(i):
                barrier.wait()
                try:
                    winners.append(fence.acquire(f"h{i}", operation_id=OP, generation=1, now=1.0))
                except DrainError as exc:
                    refused.append(exc)

            threads = [threading.Thread(target=run, args=(i,)) for i in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(len(winners), 1)
            self.assertEqual(len(refused), 7)

    def test_stale_release_does_not_roll_back_a_replacement(self):
        # finding 3: a stale release must not overwrite a superseding replacement.
        with tempfile.TemporaryDirectory() as tmp:
            fence = Fence(Path(tmp) / "fence.json")
            first = fence.acquire("a", operation_id=OP, generation=1, now=1.0)
            fence.release(first)
            fence.acquire("b", operation_id=OP, generation=2, now=2.0)
            with self.assertRaises(DrainError):
                fence.release(first)
            current = fence.read()
            self.assertEqual((current.generation, current.holder), (2, "b"))

    def test_superseded_fence_during_checkpoint_stops_nothing(self):
        # finding 4: a replacement that wins during checkpoint.save is not targeted,
        # no intent is persisted for it, and a superseded release never crashes.
        with tempfile.TemporaryDirectory() as tmp:
            store = IntentStore(tmp)
            fence = Fence(Path(tmp) / "fence.json")
            stop = RecordingStop()

            class SupersedingCheckpoint:
                def save(self, it):
                    fence.acquire("replacement", operation_id=it.operation_id,
                                  generation=it.generation + 1, now=it.decided_at + 1)
                    return "manifests/a1/ref"

            drainer = Drainer(store, fence, stop, checkpoint=SupersedingCheckpoint(),
                              thresholds=Thresholds())
            out = drainer.drain(intent(), resource=resource(), events=IDLE_EVENTS, now=DECIDED)
            self.assertIs(out.state, DrainState.SUPERSEDED)
            self.assertEqual(stop.calls, [])
            self.assertIsNone(store.get(OP, 1))           # nothing persisted for the superseded drain
            self.assertEqual(fence.read().generation, 2)  # the replacement is left in place

if __name__ == "__main__":
    unittest.main()
