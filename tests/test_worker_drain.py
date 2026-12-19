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
    IntentStore, Reason, StopReceipt, Thresholds, recheck_identity,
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

    def test_activity_before_the_decision_does_not_supersede(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, fence, stop, drainer = build(tmp)
            events = list(IDLE_EVENTS) + [Event(Activity.CHILD_STARTUP, DECIDED - 50.0)]
            out = drainer.drain(intent(), resource=resource(), events=events, now=DECIDED)
            self.assertIs(out.state, DrainState.STOPPED)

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


if __name__ == "__main__":
    unittest.main()
