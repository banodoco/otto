"""RT-4: confirm the exit, release the slot once, account for what remains.

The suite drives the reconciliation through a fake ``StopDriver``: a read that
is live, stopped, drifted or broken, and a stop whose reply is accepted, lost or
refused.  It proves the four acts the policy names -- confirm the exit, reconcile
a lost reply rather than re-issue it, release the slot exactly once across a
restart, and keep an unproven cleanup visible instead of reporting it stopped.
"""

import sys
import threading
import time
import tempfile
import unittest
from pathlib import Path

from otto.hosts.worker_drain import Identity, Intent, Reason
from otto.hosts.worker_retirement import (
    Receipt, Retirer, RetirementError, RetirementState, RetirementStore,
    SCHEDULED, STARTUP, StopAttempt, SweepReport,
)

# The driver's record vocabulary is reached the same way worker_drain reaches it.
_ROOT = Path(__file__).resolve().parents[1]
_DEPLOY = _ROOT / "deploy" / "aws"
if str(_DEPLOY) not in sys.path:
    sys.path.insert(0, str(_DEPLOY))

from driver import OperationRecord, State  # noqa: E402
from driver.errors import DriverError  # noqa: E402


OP = "op-1"
ATTEMPT = "attempt-1"
GEN = 2
RESOURCE = "i-0abc"
WORKSPACE = "fleet-operations"
RUN = "otto-organisations-2026-12"
TASK = "RT-4"


def identity():
    return Identity(OP, ATTEMPT, GEN)


def intent(*, created_at=1000.0, reason=Reason.IDLE_BEYOND_GRACE):
    return Intent(intent_id=f"drain-{identity().key()}", identity=identity(),
                  reason=reason, requested_by="fleet-orchestrator",
                  checkpoint_ref="ckpt-1", created_at=created_at)


def record(*, state=State.RUNNING, resource_id=RESOURCE, operation_id=OP,
           attempt_id=ATTEMPT, generation=GEN, stopped_at=""):
    base = dict(operation_id=operation_id, attempt_id=attempt_id, generation=generation,
                workspace=WORKSPACE, task=TASK, run=RUN, cluster="c",
                task_definition="td", fingerprint="fp", client_token="ct",
                started_by="otto", state=state, resource_id=resource_id,
                stopped_at=stopped_at)
    return OperationRecord(**base).to_dict()


class FakeDriver:
    """A StopDriver whose read is current/live and whose stop is accepted, lost or refused."""

    def __init__(self, current, *, stop_error=None, stop_result=None, reconcile_error=None,
                 after=None):
        self.current = current
        self.stop_error = stop_error
        self.stop_result = stop_result if stop_result is not None else {"state": State.STOPPING}
        self.reconcile_error = reconcile_error
        self.after = after          # a readback seen *after* the stop, if it lands
        self.stop_calls = []

    def inspect(self, operation_id):
        if self.current is None:
            raise DriverError("no durable record")
        return self.current

    def reconcile(self, operation_id):
        if self.reconcile_error is not None:
            raise self.reconcile_error
        return self.inspect(operation_id)

    def drain(self, operation_id, *, checkpoint_ref):
        # RT-3 records the checkpoint before the stop; the fake just echoes the
        # current read so a delegated drain behaves like the real driver.
        return self.inspect(operation_id)

    def stop(self, operation_id, *, reason, expected_resource_id=""):
        self.stop_calls.append((operation_id, reason, expected_resource_id))
        if self.after is not None:
            self.current = self.after
        if self.stop_error is not None:
            raise self.stop_error
        return self.stop_result


class FakeCapacity:
    def __init__(self, *, fail_times=0):
        self.released = []
        self.fail_times = fail_times

    def release(self, operation_id, generation):
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("transient capacity failure")
        self.released.append((operation_id, generation))


class RetirementTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "retirement"
        self.store = RetirementStore(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def retirer(self, driver, *, capacity=None):
        return Retirer(self.store, driver, capacity or FakeCapacity(), clock=lambda: 0.0)

    # -- confirm the exit --------------------------------------------------
    def test_confirmed_exit_releases_once_and_accounts(self):
        capacity = FakeCapacity()
        driver = FakeDriver(record(state=State.STOPPED, stopped_at="2026-12-22T05:00:00Z"))
        receipt = Retirer(self.store, driver, capacity).retire(intent(created_at=1000.0), now=1100.0)

        self.assertIs(receipt.state, RetirementState.STOPPED)
        self.assertTrue(receipt.resolved)
        self.assertTrue(receipt.released)
        self.assertEqual(receipt.stopped_at, 1100.0)
        self.assertEqual(receipt.idle_seconds, 100.0)
        self.assertEqual(receipt.stop_delay_seconds, 0.0)
        self.assertEqual(capacity.released, [(OP, GEN)])
        # The provider already read the resource back as stopped: no stop is sent.
        self.assertEqual(driver.stop_calls, [])

    def test_a_stop_is_issued_once_then_read_back(self):
        capacity = FakeCapacity()
        driver = FakeDriver(record(state=State.RUNNING))
        retirer = Retirer(self.store, driver, capacity)

        first = retirer.retire(intent(), now=1100.0)
        self.assertIs(first.state, RetirementState.RUNNING)
        self.assertFalse(first.released)
        self.assertEqual(len(driver.stop_calls), 1)
        self.assertEqual(capacity.released, [])

        # A retry reads the provider instead of sending a second stop.
        second = retirer.retire(intent(), now=1160.0)
        self.assertIs(second.state, RetirementState.RUNNING)
        self.assertEqual(len(driver.stop_calls), 1)

    def test_lost_stop_reply_is_reconciled_not_reissued(self):
        capacity = FakeCapacity()
        driver = FakeDriver(record(state=State.RUNNING),
                            after=record(state=State.STOPPED, stopped_at="2026-12-22T05:00:00Z"),
                            stop_error=DriverError("reply lost"))
        retirer = Retirer(self.store, driver, capacity)

        receipt = retirer.retire(intent(), now=1100.0)
        self.assertIs(receipt.state, RetirementState.STOPPED)
        self.assertTrue(receipt.released)
        self.assertEqual(len(driver.stop_calls), 1)
        self.assertEqual(capacity.released, [(OP, GEN)])

        # A confirmed exit is terminal: a replay re-affirms it, never re-issues.
        replay = retirer.retire(intent(), now=1200.0)
        self.assertIs(replay.state, RetirementState.STOPPED)
        self.assertEqual(len(driver.stop_calls), 1)
        self.assertEqual(capacity.released, [(OP, GEN)])

    def test_restart_replays_both_sweeps_without_a_second_stop_or_release(self):
        capacity = FakeCapacity()
        first_driver = FakeDriver(record(state=State.RUNNING))
        Retirer(self.store, first_driver, capacity).retire(intent(), now=1100.0)
        self.assertEqual(len(first_driver.stop_calls), 1)
        self.assertEqual(capacity.released, [])

        # A restart: a new store over the same root, a provider that now confirms exit.
        restarted_store = RetirementStore(self.root)
        second_driver = FakeDriver(record(state=State.STOPPED, stopped_at="2026-12-22T05:00:00Z"))
        retirer = Retirer(restarted_store, second_driver, capacity)

        startup = retirer.sweep(kind=STARTUP, now=1200.0)
        self.assertTrue(startup.complete)
        self.assertEqual(len(startup.stopped), 1)
        self.assertEqual(len(capacity.released), 1)
        self.assertEqual(second_driver.stop_calls, [])

        scheduled = retirer.sweep(kind=SCHEDULED, now=1260.0)
        self.assertTrue(scheduled.complete)
        self.assertEqual(len(capacity.released), 1)          # never released twice
        self.assertEqual(second_driver.stop_calls, [])

    # -- keep the unproven visible ----------------------------------------
    def test_failed_readback_stays_unresolved_and_escalates(self):
        capacity = FakeCapacity()
        healthy = FakeDriver(record(state=State.RUNNING))
        Retirer(self.store, healthy, capacity).retire(intent(), now=1100.0)

        broken = FakeDriver(record(state=State.RUNNING),
                            reconcile_error=DriverError("provider unreachable"))
        report = Retirer(RetirementStore(self.root), broken, capacity).sweep(
            kind=STARTUP, now=1200.0)

        self.assertFalse(report.complete)
        self.assertEqual(report.stopped, ())
        self.assertEqual(len(report.unresolved), 1)
        self.assertIs(report.unresolved[0].state, RetirementState.UNKNOWN)
        self.assertTrue(report.unresolved[0].escalates)
        self.assertEqual(capacity.released, [])

    def test_identity_moved_on_refuses_without_a_stop(self):
        capacity = FakeCapacity()
        driver = FakeDriver(record(state=State.RUNNING, generation=GEN + 1))
        receipt = Retirer(self.store, driver, capacity).retire(intent(), now=1100.0)

        self.assertIs(receipt.state, RetirementState.REFUSED)
        self.assertFalse(receipt.released)
        self.assertEqual(driver.stop_calls, [])
        self.assertEqual(capacity.released, [])

    def test_missing_record_is_unknown_not_stopped(self):
        capacity = FakeCapacity()
        driver = FakeDriver(None)
        receipt = Retirer(self.store, driver, capacity).retire(intent(), now=1100.0)

        self.assertIs(receipt.state, RetirementState.UNKNOWN)
        self.assertFalse(receipt.released)
        self.assertEqual(capacity.released, [])

    # -- release exactly once ---------------------------------------------
    def test_retained_resources_survive_a_later_sweep(self):
        current = {"value": record(state=State.RUNNING)}
        driver = FakeDriver(current["value"])
        retirer = Retirer(self.store, driver, FakeCapacity())
        retirer.retire(intent(), now=1100.0, retained={"vol-1", "vol-2"})

        # A later sweep with no retained arguments must not wipe the evidence.
        driver.current = record(state=State.STOPPED, stopped_at="2026-12-22T05:00:00Z")
        report = Retirer(RetirementStore(self.root), driver, FakeCapacity()).sweep(
            kind=STARTUP, now=1200.0)

        self.assertEqual(len(report.stopped), 1)
        self.assertEqual(report.stopped[0].retained, ("vol-1", "vol-2"))

    def test_release_failure_is_retried_on_the_next_pass(self):
        capacity = FakeCapacity(fail_times=1)
        driver = FakeDriver(record(state=State.STOPPED, stopped_at="2026-12-22T05:00:00Z"))
        retirer = Retirer(self.store, driver, capacity)

        with self.assertRaises(RuntimeError):
            retirer.retire(intent(), now=1100.0)
        self.assertEqual(capacity.released, [])
        self.assertFalse(self.store.read_released())         # nothing recorded as done

        receipt = retirer.retire(intent(), now=1160.0)
        self.assertTrue(receipt.released)
        self.assertEqual(capacity.released, [(OP, GEN)])

    def test_a_confirmed_exit_is_never_downgraded(self):
        stopped = Receipt(intent_id="drain-x", identity=identity(),
                          state=RetirementState.STOPPED, resource_id=RESOURCE,
                          workspace=WORKSPACE, run=RUN, task=TASK, eligible_at=1000.0,
                          requested_at=1000.0, observed_at=1100.0, stopped_at=1100.0,
                          released=True)
        self.store.write_receipt(stopped)
        downgrade = Receipt(intent_id="drain-x", identity=identity(),
                            state=RetirementState.RUNNING, resource_id=RESOURCE,
                            workspace=WORKSPACE, run=RUN, task=TASK, eligible_at=1000.0,
                            requested_at=1000.0, observed_at=1200.0)
        with self.assertRaises(RetirementError):
            self.store.write_receipt(downgrade)

    # -- record validation -------------------------------------------------
    def test_stop_attempt_refuses_an_unbound_resource(self):
        with self.assertRaises(RetirementError):
            StopAttempt.from_record(
                OperationRecord.from_dict(record(resource_id="")),
                reason=Reason.IDLE_BEYOND_GRACE, requested_at=1.0, eligible_at=0.0)

    def test_retire_needs_a_drain_intent(self):
        with self.assertRaises(RetirementError):
            self.retirer(FakeDriver(record())).retire("not-an-intent")

    # -- rendering ---------------------------------------------------------
    def test_render_names_the_evidence_and_redacts(self):
        driver = FakeDriver(record(state=State.STOPPED, stopped_at="2026-12-22T05:00:00Z"))
        retirer = Retirer(self.store, driver, FakeCapacity())
        retirer.retire(intent(created_at=1000.0), now=1100.0, retained={"vol-1"})
        report = retirer.sweep(kind=STARTUP, now=1200.0)

        rendered = retirer.render(report)
        self.assertIn("retirement sweep [startup]", rendered)
        self.assertIn(RESOURCE, rendered)
        self.assertIn("retained=vol-1", rendered)
        self.assertIsInstance(report.to_dict(), dict)

    def test_unknown_sweep_kind_is_refused(self):
        driver = FakeDriver(record())
        with self.assertRaises(RetirementError):
            Retirer(self.store, driver, FakeCapacity()).sweep(kind="hourly")

    # -- outstanding work stays visible -----------------------------------
    def test_confirmed_exit_with_outstanding_children_withholds_release(self):
        capacity = FakeCapacity()
        driver = FakeDriver(record(state=State.STOPPED, stopped_at="2026-12-22T05:00:00Z"))
        retirer = Retirer(self.store, driver, capacity)

        receipt = retirer.retire(intent(), now=1100.0, children=["child-1"],
                                 remote_ops=["job-9"])

        self.assertIs(receipt.state, RetirementState.STOPPED)
        self.assertFalse(receipt.released)
        self.assertFalse(receipt.resolved)
        self.assertEqual(receipt.children, ("child-1",))
        self.assertEqual(receipt.remote_ops, ("job-9",))
        self.assertEqual(capacity.released, [])
        # The hold stays visible on the next sweep: nothing was reconciled.
        report = retirer.sweep(kind=STARTUP, now=1200.0)
        self.assertFalse(report.complete)
        self.assertEqual(capacity.released, [])

    def test_receipt_only_inspection_failure_survives_a_later_sweep(self):
        driver = FakeDriver(None)                       # the first inspection fails
        retirer = Retirer(self.store, driver, FakeCapacity())
        receipt = retirer.retire(intent(), now=1100.0)

        self.assertIs(receipt.state, RetirementState.UNKNOWN)
        self.assertEqual(self.store.attempts(), ())     # a receipt, but no attempt
        self.assertEqual(len(self.store.receipts()), 1)

        # A later sweep with no attempts must still report the failure.
        report = Retirer(self.store, driver, FakeCapacity()).sweep(kind=STARTUP, now=1200.0)
        self.assertFalse(report.complete)
        self.assertEqual(len(report.unresolved), 1)

    # -- RT-4 enforces the RT-3 gates -------------------------------------
    def test_rt4_withholds_a_stop_when_a_delivery_is_pending(self):
        driver = FakeDriver(record(state=State.RUNNING))
        receipt = Retirer(self.store, driver, FakeCapacity()).retire(
            intent(), now=1100.0, pending_effects=["e1"])

        self.assertIs(receipt.state, RetirementState.RUNNING)
        self.assertEqual(driver.stop_calls, [])

    def test_rt4_cancellation_needs_authority_and_deadline(self):
        driver = FakeDriver(record(state=State.RUNNING))
        unauthorised = Intent(intent_id="drain-x", identity=identity(),
                              reason=Reason.CANCELLATION, requested_by="x",
                              loss_reason="no checkpoint", created_at=1000.0,
                              deadline=1100.0)
        receipt = Retirer(self.store, driver, FakeCapacity()).retire(
            unauthorised, now=1200.0)

        self.assertIs(receipt.state, RetirementState.RUNNING)
        self.assertEqual(driver.stop_calls, [])

    # -- shared stop marker ------------------------------------------------
    def test_the_stop_marker_is_shared_with_rt3(self):
        driver = FakeDriver(record(state=State.RUNNING))
        retirer = Retirer(self.store, driver, FakeCapacity())
        retirer.retire(intent(), now=1100.0)

        self.assertEqual(len(driver.stop_calls), 1)
        self.assertTrue(retirer.drain.store.stop_sent(identity().key()))
        retirer.retire(intent(), now=1200.0)
        self.assertEqual(len(driver.stop_calls), 1)

    # -- release atomicity -------------------------------------------------
    def test_concurrent_releases_serialize_to_one_capacity_release(self):
        store = RetirementStore(self.root)
        calls = []
        barrier = threading.Barrier(2)

        def release():
            calls.append("release")
            time.sleep(0.05)

        def worker():
            barrier.wait()
            store.release_once("slot-1", release)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(calls, ["release"])
        self.assertTrue(store.is_released("slot-1"))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
