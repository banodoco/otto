"""RT-3 focused proof: drain and fence one attempt.

Covers the retirement policy's stop path
(``dev/releases/managed-workers/retirement.md``):

* exactly one durable intent per attempt, carrying a checkpoint or an explicit
  loss;
* the fence refuses a stale controller and serialises the drain;
* the exact identity is rechecked immediately before the stop, and a
  replacement is refused -- **no action targets the replacement**;
* the named races each have a defined outcome: new activity, a queued delivery,
  a starting child, a stale controller and an absolute cancellation;
* a lost stop reply stays unresolved and an ordinary drain with no checkpoint is
  held.

The focused tests are offline and deterministic. The clean-drain case drives the
real AW-3 :class:`TaskDriver` over the simulated provider; the race and refusal
cases drive a scripted double so each branch is exercised in isolation.
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "deploy" / "aws"))

from otto.hosts.worker_drain import (  # noqa: E402
    Code,
    DrainCoordinator,
    DrainStore,
    Identity,
    Intent,
    Outcome,
    Reason,
)
from driver import OperationLedger, TaskDriver  # noqa: E402
from driver.errors import DriverError, NotOwner, TransportError  # noqa: E402
from driver.model import (  # noqa: E402
    TAG_ATTEMPT,
    TAG_GENERATION,
    TAG_OPERATION,
    LaunchIntent,
    OperationRecord,
    State,
    TaskView,
)
from driver.transport import SimulatedEcsTransport  # noqa: E402

CLUSTER = "i-otto-cluster"
OWNER = "otto/ws/op-1"


def row(operation_id="op-1", *, attempt="a1", generation=1, state=State.RUNNING,
        resource_id="arn:aws:ecs:eu-central-1:123456789012:task/i-otto-cluster/op-1",
        started_by=OWNER):
    """Return one durable operation record as the driver exposes it."""

    return OperationRecord(
        operation_id=operation_id, attempt_id=attempt, generation=generation,
        workspace="ws", task="t", run="r", cluster=CLUSTER, task_definition="td",
        fingerprint="fp", client_token="tok", started_by=started_by,
        state=state, resource_id=resource_id).to_dict()


def view(record, *, status="RUNNING", resource_id=None):
    """Return a provider readback matching ``record``'s exact identity."""

    return TaskView(
        resource_id=resource_id if resource_id is not None else record["resource_id"],
        cluster=record["cluster"], task_definition=record["task_definition"],
        last_status=status, started_by=record["started_by"],
        tags={TAG_OPERATION: record["operation_id"],
              TAG_ATTEMPT: record["attempt_id"],
              TAG_GENERATION: str(record["generation"])})


class ScriptedDriver:
    """A minimal :class:`StopDriver` that records calls and scripts failures."""

    def __init__(self, record, *, stop_raises=None, drain_raises=None,
                 stop_state=State.STOPPED, reconcile_record=None):
        self.record = dict(record)
        self.calls = []
        self._stop_raises = stop_raises
        self._drain_raises = drain_raises
        self._stop_state = stop_state
        self._reconcile_record = reconcile_record

    def inspect(self, operation_id):
        self.calls.append(("inspect", operation_id))
        return dict(self.record)

    def reconcile(self, operation_id):
        self.calls.append(("reconcile", operation_id))
        source = (self._reconcile_record if self._reconcile_record is not None
                  else self.record)
        return dict(source)

    def drain(self, operation_id, *, checkpoint_ref):
        self.calls.append(("drain", operation_id, checkpoint_ref))
        if self._drain_raises is not None:
            raise self._drain_raises
        return dict(self.record)

    def stop(self, operation_id, *, reason, expected_resource_id=""):
        self.calls.append(("stop", operation_id, expected_resource_id))
        if self._stop_raises is not None:
            raise self._stop_raises
        out = dict(self.record)
        out["state"] = self._stop_state
        out["stopped_at"] = "2026-12-22T02:30:00Z"
        return out

    def names(self):
        return [call[0] for call in self.calls]


class BaseCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = DrainStore(Path(self._tmp.name) / "drain.json")
        self.coordinator = DrainCoordinator(self.store)

    def identity(self, *, operation_id="op-1", attempt="a1", generation=1):
        return Identity(operation_id, attempt, generation)


class CleanDrainTests(BaseCase):
    """A checkpointed drain stops the exact resource over the real driver."""

    def make_driver(self):
        transport = SimulatedEcsTransport(page_size=10, stop_settles_after_polls=0)
        ledger = OperationLedger(Path(self._tmp.name) / "ledger.json")
        driver = TaskDriver(transport, ledger, cluster=CLUSTER, sleep=lambda _s: None)
        launch = LaunchIntent(operation_id="op-1", attempt_id="a1", generation=1,
                              workspace="ws", task="t", run="r", task_definition="td")
        driver.launch(launch)
        return driver, transport

    def test_a_clean_checkpointed_drain_stops_the_exact_resource(self):
        driver, transport = self.make_driver()
        intent = self.coordinator.request(
            identity=self.identity(), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1", now=100.0)

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=120.0)

        self.assertEqual(receipt.outcome, Outcome.STOPPED)
        self.assertEqual(receipt.checkpoint_ref, "cp-1")
        self.assertTrue(receipt.resource_id)
        self.assertTrue(receipt.stopped_at)
        self.assertIn("StopTask", transport.calls)
        self.assertEqual(transport.running_tasks(), [])
        self.assertIsNotNone(self.store.intent(intent.identity.key()))

    def test_a_repeated_request_returns_the_first_intent_unchanged(self):
        first = self.coordinator.request(
            identity=self.identity(), reason=Reason.IDLE_BEYOND_GRACE,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1", now=1.0)
        second = self.coordinator.request(
            identity=self.identity(), reason=Reason.CANCELLATION,
            requested_by="someone-else", checkpoint_ref="cp-2", now=2.0)

        self.assertEqual(second, first)
        self.assertEqual(second.checkpoint_ref, "cp-1")
        self.assertEqual(second.reason, Reason.IDLE_BEYOND_GRACE)


class IdentityTests(BaseCase):
    """The exact identity is rechecked before the stop; a replacement refuses."""

    def test_a_replaced_record_is_refused_and_never_stopped(self):
        driver = ScriptedDriver(row(generation=2, resource_id="arn:replacement"))
        intent = self.coordinator.request(
            identity=self.identity(generation=1), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1")

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.outcome, Outcome.REFUSED)
        self.assertEqual(receipt.code, Code.REPLACED)
        self.assertNotIn("stop", driver.names())
        self.assertNotIn("drain", driver.names())

    def test_no_action_targets_the_replacement(self):
        record = row(generation=2, resource_id="arn:replacement")
        driver = ScriptedDriver(record)
        intent = self.coordinator.request(
            identity=self.identity(generation=1), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1")

        self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        stopped_targets = [call[2] for call in driver.calls if call[0] == "stop"]
        self.assertEqual(stopped_targets, [])
        self.assertNotIn("arn:replacement", [call[-1] for call in driver.calls
                                             if call[0] == "stop"])

    def test_a_missing_record_refuses_with_no_resource(self):
        driver = ScriptedDriver(row(resource_id=""))
        intent = self.coordinator.request(
            identity=self.identity(), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1")

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.code, Code.NO_RESOURCE)
        self.assertNotIn("stop", driver.names())

    def test_an_already_stopped_resource_is_refused_idempotently(self):
        driver = ScriptedDriver(row(state=State.STOPPED))
        intent = self.coordinator.request(
            identity=self.identity(), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1")

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.code, Code.ALREADY_STOPPED)
        self.assertNotIn("stop", driver.names())


class FenceTests(BaseCase):
    """The fence refuses a stale controller and serialises the drain."""

    def test_a_stale_controller_is_refused_with_no_effect(self):
        self.store.advance_fence(self.identity().key(), epoch=5, holder="newer")
        driver = ScriptedDriver(row())
        intent = self.coordinator.request(
            identity=self.identity(), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1")

        receipt = self.coordinator.run(intent, driver, controller_epoch=4, now=10.0)

        self.assertEqual(receipt.code, Code.STALE_CONTROLLER)
        self.assertEqual(driver.calls, [])

    def test_a_newer_controller_adopts_the_fence(self):
        driver = ScriptedDriver(row())
        intent = self.coordinator.request(
            identity=self.identity(), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1")

        receipt = self.coordinator.run(intent, driver, controller_epoch=3, now=10.0)

        self.assertEqual(receipt.outcome, Outcome.STOPPED)
        self.assertEqual(self.store.fence_epoch(intent.identity.key()), 3)

    def test_the_fence_generation_survives_a_restart_and_only_moves_forward(self):
        key = self.identity().key()
        self.store.advance_fence(key, epoch=4, holder="first")
        reopened = DrainStore(self.store.path)
        self.assertEqual(reopened.fence_epoch(key), 4)
        self.assertEqual(reopened.advance_fence(key, epoch=2, holder="stale"), 4)
        self.assertEqual(reopened.fence_epoch(key), 4)


class RaceTests(BaseCase):
    """New activity, queued delivery, child startup and cancellation."""

    def intent(self, reason=Reason.TASK_FINISHED, checkpoint_ref="cp-1",
               loss_reason="", authority="", deadline=0.0):
        return self.coordinator.request(
            identity=self.identity(), reason=reason,
            requested_by="fleet-orchestrator", authority=authority,
            checkpoint_ref=checkpoint_ref, loss_reason=loss_reason,
            deadline=deadline)

    def test_new_activity_refuses_an_ordinary_drain_with_no_stop(self):
        record = row()
        driver = ScriptedDriver(record)
        intent = self.intent()

        receipt = self.coordinator.run(intent, driver, controller_epoch=1,
                                       observation=view(record), new_activity=True,
                                       now=10.0)

        self.assertEqual(receipt.outcome, Outcome.REFUSED)
        self.assertEqual(receipt.code, Code.NEW_ACTIVITY)
        self.assertIn("RUNNING", receipt.activity)
        self.assertNotIn("stop", driver.names())

    def test_a_cancellation_proceeds_past_new_activity_and_records_it(self):
        record = row()
        driver = ScriptedDriver(record)
        intent = self.intent(reason=Reason.CANCELLATION, checkpoint_ref="",
                             loss_reason="absolute deadline; no checkpoint confirmed",
                             authority="launch-terms:cancel-1", deadline=5.0)

        receipt = self.coordinator.run(intent, driver, controller_epoch=1,
                                       observation=view(record), new_activity=True,
                                       now=10.0)

        self.assertEqual(receipt.outcome, Outcome.STOPPED)
        self.assertIn("RUNNING", receipt.activity)
        self.assertIn("stop", driver.names())

    def test_fresh_activity_for_a_replacement_refuses_before_any_effect(self):
        record = row()
        driver = ScriptedDriver(record)
        intent = self.intent()
        replacement = view(record, resource_id="arn:replacement")

        receipt = self.coordinator.run(intent, driver, controller_epoch=1,
                                       observation=replacement, now=10.0)

        self.assertEqual(receipt.code, Code.REPLACED)
        self.assertNotIn("stop", driver.names())

    def test_a_queued_delivery_holds_an_ordinary_drain(self):
        driver = ScriptedDriver(row())
        intent = self.intent()

        receipt = self.coordinator.run(intent, driver, controller_epoch=1,
                                       pending_effects=["e1", "e2"], now=10.0)

        self.assertEqual(receipt.code, Code.PENDING_DELIVERY)
        self.assertEqual(receipt.pending_effects, ("e1", "e2"))
        self.assertNotIn("stop", driver.names())

    def test_a_running_child_holds_an_ordinary_drain(self):
        driver = ScriptedDriver(row())
        intent = self.intent()

        receipt = self.coordinator.run(intent, driver, controller_epoch=1,
                                       children=["child-1"], now=10.0)

        self.assertEqual(receipt.code, Code.LIVE_CHILD)
        self.assertEqual(receipt.children, ("child-1",))
        self.assertNotIn("stop", driver.names())

    def test_a_cancellation_proceeds_past_a_queued_delivery_and_a_live_child(self):
        driver = ScriptedDriver(row())
        intent = self.intent(reason=Reason.CANCELLATION, checkpoint_ref="",
                             loss_reason="absolute deadline; no checkpoint confirmed",
                             authority="launch-terms:cancel-1", deadline=5.0)

        receipt = self.coordinator.run(intent, driver, controller_epoch=1,
                                       pending_effects=["e1"], children=["child-1"],
                                       now=10.0)

        self.assertEqual(receipt.outcome, Outcome.STOPPED)
        self.assertEqual(receipt.pending_effects, ("e1",))
        self.assertEqual(receipt.children, ("child-1",))
        self.assertTrue(receipt.loss_reason)
        self.assertIn("stop", driver.names())

    def test_a_cancellation_without_launch_authority_is_refused(self):
        driver = ScriptedDriver(row())
        intent = self.intent(reason=Reason.CANCELLATION, checkpoint_ref="",
                             loss_reason="no checkpoint confirmed", deadline=5.0)

        receipt = self.coordinator.run(intent, driver, controller_epoch=1,
                                       observation=view(row()), new_activity=True,
                                       now=10.0)

        self.assertEqual(receipt.outcome, Outcome.REFUSED)
        self.assertEqual(receipt.code, Code.NO_AUTHORITY)
        self.assertNotIn("stop", driver.names())

    def test_a_cancellation_without_a_deadline_term_is_refused(self):
        driver = ScriptedDriver(row())
        intent = self.intent(reason=Reason.CANCELLATION, checkpoint_ref="",
                             loss_reason="no checkpoint confirmed",
                             authority="launch-terms:cancel-1")

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.outcome, Outcome.REFUSED)
        self.assertEqual(receipt.code, Code.NO_AUTHORITY)
        self.assertNotIn("stop", driver.names())

    def test_a_cancellation_before_its_deadline_is_refused(self):
        driver = ScriptedDriver(row())
        intent = self.intent(reason=Reason.CANCELLATION, checkpoint_ref="",
                             loss_reason="no checkpoint confirmed",
                             authority="launch-terms:cancel-1", deadline=1000.0)

        receipt = self.coordinator.run(intent, driver, controller_epoch=1,
                                       pending_effects=["e1"], children=["child-1"],
                                       now=10.0)

        self.assertEqual(receipt.outcome, Outcome.REFUSED)
        self.assertEqual(receipt.code, Code.DEADLINE_NOT_REACHED)
        self.assertNotIn("stop", driver.names())


class CheckpointTests(BaseCase):
    """An ordinary drain needs a checkpoint; a cancellation records its loss."""

    def test_an_ordinary_drain_without_a_checkpoint_is_held(self):
        driver = ScriptedDriver(row())
        intent = self.coordinator.request(
            identity=self.identity(), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator",
            loss_reason="no checkpoint confirmed for this attempt")

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.code, Code.CHECKPOINT_LOST)
        self.assertTrue(receipt.loss_reason)
        self.assertNotIn("stop", driver.names())

    def test_a_refused_checkpoint_holds_an_ordinary_drain(self):
        driver = ScriptedDriver(row(), drain_raises=DriverError("checkpoint store offline"))
        intent = self.coordinator.request(
            identity=self.identity(), reason=Reason.TASK_FINISHED,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1")

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.code, Code.CHECKPOINT_LOST)
        self.assertIn("refused", receipt.loss_reason)
        self.assertNotIn("stop", driver.names())

    def test_a_cancellation_survives_a_refused_checkpoint_and_records_the_loss(self):
        driver = ScriptedDriver(row(), drain_raises=DriverError("checkpoint store offline"))
        intent = self.coordinator.request(
            identity=self.identity(), reason=Reason.CANCELLATION,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1",
            authority="launch-terms:cancel-1", deadline=5.0)

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.outcome, Outcome.STOPPED)
        self.assertIn("refused", receipt.loss_reason)
        self.assertFalse(receipt.checkpoint_ref)

    def test_an_intent_must_carry_a_checkpoint_or_a_stated_loss(self):
        with self.assertRaises(ValueError):
            Intent(intent_id="d", identity=self.identity(), reason=Reason.TASK_FINISHED,
                   requested_by="x", checkpoint_ref="", loss_reason="")

    def test_an_unknown_reason_is_refused(self):
        with self.assertRaises(ValueError):
            Intent(intent_id="d", identity=self.identity(), reason="whenever",
                   requested_by="x", loss_reason="why")

    def test_a_request_must_state_a_checkpoint_or_a_loss(self):
        with self.assertRaises(ValueError):
            self.coordinator.request(
                identity=self.identity(), reason=Reason.TASK_FINISHED,
                requested_by="fleet-orchestrator")


class StopOutcomeTests(BaseCase):
    """A lost reply stays unresolved; a wrong target is refused."""

    def intent(self, reason=Reason.TASK_FINISHED):
        return self.coordinator.request(
            identity=self.identity(), reason=reason,
            requested_by="fleet-orchestrator", checkpoint_ref="cp-1")

    def test_a_lost_stop_reply_is_unresolved_not_stopped(self):
        driver = ScriptedDriver(row(), stop_raises=TransportError("StopTask reply lost"))

        receipt = self.coordinator.run(self.intent(), driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.outcome, Outcome.UNRESOLVED)
        self.assertEqual(receipt.resource_id, row()["resource_id"])

    def test_a_repeated_run_never_transmits_a_second_stop(self):
        driver = ScriptedDriver(row(), stop_state=State.STOPPING)
        intent = self.intent()

        first = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)
        second = self.coordinator.run(intent, driver, controller_epoch=1, now=20.0)

        self.assertEqual(first.outcome, Outcome.UNRESOLVED)
        self.assertEqual(second.outcome, Outcome.UNRESOLVED)
        self.assertEqual(driver.names().count("stop"), 1)
        self.assertTrue(self.store.stop_sent(intent.identity.key()))

    def test_a_stop_the_provider_has_not_settled_is_unresolved(self):
        driver = ScriptedDriver(row(), stop_state=State.STOPPING)

        receipt = self.coordinator.run(self.intent(), driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.outcome, Outcome.UNRESOLVED)

    def test_a_reconciled_already_stopped_resource_is_refused_with_no_stop(self):
        record = row()
        stopped = dict(record, state=State.STOPPED,
                       stopped_at="2026-12-22T02:30:00Z")
        driver = ScriptedDriver(record, reconcile_record=stopped)
        intent = self.intent()

        receipt = self.coordinator.run(intent, driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.outcome, Outcome.REFUSED)
        self.assertEqual(receipt.code, Code.ALREADY_STOPPED)
        self.assertEqual(receipt.stopped_at, "2026-12-22T02:30:00Z")
        self.assertNotIn("stop", driver.names())

    def test_a_wrong_stop_target_is_refused_not_owner(self):
        driver = ScriptedDriver(row(), stop_raises=NotOwner("not this resource"))

        receipt = self.coordinator.run(self.intent(), driver, controller_epoch=1, now=10.0)

        self.assertEqual(receipt.code, Code.NOT_OWNER)
        self.assertEqual(receipt.outcome, Outcome.REFUSED)


if __name__ == "__main__":
    unittest.main()
