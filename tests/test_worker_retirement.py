"""RT-4: confirm the exit, release the slot once, account for what remains."""

import json
import tempfile
import unittest
from pathlib import Path

from otto.hosts.worker_checkpoint import Redactor
from otto.hosts.worker_drain import Intent, Reason, StopReceipt
from otto.hosts.worker_inventory import Resource
from otto.hosts.worker_retirement import (
    ReadbackError, Receipt, Retirer, RetirementError, RetirementState,
    RetirementStore, SCHEDULED, STARTUP, StopAttempt, StopLostReply, SweepReport,
)


OP = "op-1"
GEN = 2
RUN = "otto-organisations-2026-12"
WORKSPACE = "fleet-operations"
TASK = "RT-4"
ATTEMPT = "attempt-1"
RESOURCE = "i-0abc"


def intent(*, decided_at=1000.0, resource_id=RESOURCE):
    return Intent(workspace=WORKSPACE, run=RUN, task=TASK, attempt=ATTEMPT,
                  generation=GEN, operation_id=OP, provider="aws",
                  resource_id=resource_id, reason=Reason.IDLE, decided_at=decided_at)


def resource(*, state="running", generation=GEN, operation_id=OP, resource_id=RESOURCE):
    return Resource(provider="aws", resource_id=resource_id, workspace=WORKSPACE,
                    run=RUN, task=TASK, attempt=ATTEMPT, generation=generation,
                    operation_id=operation_id, state=state)


class FakeStop:
    """A StopPort whose reply is accepted, lost, refused or never sent."""

    def __init__(self, mode="accepted"):
        self.mode = mode
        self.calls = []

    def stop(self, intent):
        self.calls.append(intent.operation_id)
        if self.mode == "lost":
            raise StopLostReply("no reply from the provider")
        if self.mode == "unsent":
            raise RuntimeError("client refused before transmission")
        if self.mode == "refused":
            return StopReceipt(accepted=False, provider=intent.provider,
                               resource_id=intent.resource_id,
                               operation_id=intent.operation_id, at=1.0,
                               detail="not authorized")
        return StopReceipt(accepted=True, provider=intent.provider,
                           resource_id=intent.resource_id,
                           operation_id=intent.operation_id, at=1.0,
                           detail="accepted")


class FakeProvider:
    """A ProviderPort whose read is absent, live, drifted or broken."""

    def __init__(self, result=None, *, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def describe(self, provider, resource_id):
        self.calls.append((provider, resource_id))
        if isinstance(self.error, Exception):
            raise self.error
        if self.error is not None:
            raise ReadbackError(self.error)
        if callable(self.result):
            return self.result()
        if isinstance(self.result, list):
            return self.result.pop(0) if self.result else None
        return self.result


class FakeCapacity:
    def __init__(self):
        self.released = []

    def release(self, operation_id, generation):
        self.released.append((operation_id, generation))


class RetirementTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.store = RetirementStore(self.root)
        self.capacity = FakeCapacity()

    def retirer(self, stop, provider, **kwargs):
        return Retirer(self.store, stop, provider, self.capacity, **kwargs)

    # -- the happy path ----------------------------------------------------
    def test_confirmed_exit_releases_one_slot_with_a_receipt(self):
        stop = FakeStop()
        provider = FakeProvider([resource(state="running"), None])
        receipt = self.retirer(stop, provider).retire(
            intent(), now=1120.0, retained={"vol-1", "vol-2"})

        self.assertIs(receipt.state, RetirementState.STOPPED)
        self.assertEqual(stop.calls, [OP])
        self.assertEqual(self.capacity.released, [(OP, GEN)])
        self.assertEqual(receipt.stopped_at, 1120.0)
        self.assertEqual(receipt.idle_seconds, 120.0)          # 1120 - 1000
        self.assertEqual(receipt.stop_delay_seconds, 0.0)
        self.assertEqual(receipt.retained, ("vol-1", "vol-2"))
        self.assertTrue(receipt.released)
        self.assertFalse(receipt.escalates)

    def test_provider_read_is_what_confirms_the_exit(self):
        # An accepted stop reply is a request, not an exit: a live readback
        # must keep the attempt unresolved even though the provider said yes.
        stop = FakeStop()
        provider = FakeProvider(resource(state="running"))
        receipt = self.retirer(stop, provider).retire(intent(), now=1120.0)
        self.assertIs(receipt.state, RetirementState.RUNNING)
        self.assertEqual(self.capacity.released, [])

    # -- lost replies ------------------------------------------------------
    def test_lost_stop_reply_is_reconciled_not_reissued(self):
        stop = FakeStop(mode="lost")
        provider = FakeProvider([resource(state="running"), None])
        retirer = self.retirer(stop, provider)

        first = retirer.retire(intent(), now=1120.0)
        self.assertIs(first.state, RetirementState.STOPPED)
        self.assertEqual(stop.calls, [OP])
        self.assertEqual(provider.calls, [("aws", RESOURCE), ("aws", RESOURCE)])

        # A retry reconciles by readback; it never sends a second stop.
        second = retirer.retire(intent(), now=1180.0)
        self.assertIs(second.state, RetirementState.STOPPED)
        self.assertEqual(stop.calls, [OP])
        self.assertEqual(len(provider.calls), 2)
        self.assertEqual(self.capacity.released, [(OP, GEN)])

    def test_stop_refused_before_transmission_leaves_no_sent_marker(self):
        stop = FakeStop(mode="unsent")
        provider = FakeProvider(resource(state="running"))   # live: a stop is attempted
        retirer = self.retirer(stop, provider)

        receipt = retirer.retire(intent(), now=1120.0)
        self.assertIs(receipt.state, RetirementState.RUNNING)  # nothing proven stopped
        self.assertIn("not sent", receipt.detail)
        self.assertEqual(stop.calls, [OP])
        self.assertFalse(self.store.stop_sent(OP, GEN))

    # -- restart and both sweeps ------------------------------------------
    def test_restart_replays_both_sweeps_without_a_second_stop_or_release(self):
        stop = FakeStop(mode="lost")
        provider = FakeProvider(resource(state="stopping"))
        self.retirer(stop, provider).retire(intent(), now=1120.0)
        self.assertEqual(stop.calls, [OP])
        self.assertEqual(self.capacity.released, [])

        # The coordinator restarts: a fresh store and retirer over the same
        # root replay the startup and scheduled sweeps.
        store = RetirementStore(self.root)
        restarted = Retirer(store, stop, provider, self.capacity, clock=lambda: 1180.0)
        startup = restarted.sweep(kind=STARTUP)
        scheduled = restarted.sweep(kind=SCHEDULED)

        self.assertEqual(stop.calls, [OP])                 # never re-issued
        self.assertEqual(self.capacity.released, [])       # still unproven
        self.assertFalse(startup.complete)
        self.assertFalse(scheduled.complete)
        self.assertEqual({r.state for r in scheduled.unresolved},
                         {RetirementState.RUNNING})

        # The provider finally confirms the exit; one release, not two.
        provider.result = None
        final = restarted.sweep(kind=SCHEDULED)
        self.assertTrue(final.complete)
        self.assertEqual(self.capacity.released, [(OP, GEN)])
        self.assertEqual(restarted.sweep(kind=STARTUP).released, ((OP, GEN),))
        self.assertEqual(self.capacity.released, [(OP, GEN)])

    def test_sweep_separates_released_from_unresolved(self):
        store = RetirementStore(self.root)
        store.write_attempt(StopAttempt(operation_id="op-live", generation=1,
                                        provider="aws", resource_id="i-live",
                                        workspace=WORKSPACE, run=RUN, task=TASK,
                                        attempt=ATTEMPT, eligible_at=1.0, requested_at=2.0))
        store.write_attempt(StopAttempt(operation_id="op-gone", generation=1,
                                        provider="aws", resource_id="i-gone",
                                        workspace=WORKSPACE, run=RUN, task=TASK,
                                        attempt=ATTEMPT, eligible_at=1.0, requested_at=2.0))

        class Scripted:
            def describe(self, provider, resource_id):
                return (resource(state="running", operation_id="op-live",
                                 resource_id="i-live") if resource_id == "i-live" else None)

        report = Retirer(store, FakeStop(), Scripted(), self.capacity).sweep(
            kind=SCHEDULED, now=100.0)
        self.assertIsInstance(report, SweepReport)
        self.assertEqual(report.released, (("op-gone", 1),))
        self.assertEqual([r.operation_id for r in report.unresolved], ["op-live"])
        self.assertEqual(len(self.capacity.released), 1)

    # -- incomplete and ambiguous evidence --------------------------------
    def test_failed_readback_stays_unknown_then_a_late_read_confirms(self):
        stop = FakeStop(mode="lost")
        provider = FakeProvider(error=ReadbackError("provider unreachable"))
        retirer = self.retirer(stop, provider)

        receipt = retirer.retire(intent(), now=1120.0)
        self.assertIs(receipt.state, RetirementState.UNKNOWN)
        self.assertIn("readback failed", receipt.escalates)
        self.assertFalse(receipt.released)
        self.assertEqual(self.capacity.released, [])
        self.assertEqual(stop.calls, [])                 # never blindly stopped

        report = retirer.sweep(kind=SCHEDULED, now=1180.0)
        self.assertFalse(report.complete)
        self.assertEqual(report.escalations[0][0], OP)

        provider.error = None
        provider.result = None
        resolved = retirer.sweep(kind=SCHEDULED, now=1240.0)
        self.assertTrue(resolved.complete)
        self.assertEqual(self.capacity.released, [(OP, GEN)])
        self.assertEqual(resolved.receipts[0].stopped_at, 1240.0)

    def test_identity_drift_refuses_and_leaves_the_replacement_untouched(self):
        stop = FakeStop()
        provider = FakeProvider(resource(state="running", generation=GEN + 1))
        receipt = self.retirer(stop, provider).retire(intent(), now=1120.0)

        self.assertIs(receipt.state, RetirementState.REFUSED)
        self.assertEqual(stop.calls, [])                 # the replacement was not stopped
        self.assertFalse(self.store.stop_sent(OP, GEN))  # and no sent marker
        self.assertFalse(receipt.released)
        self.assertEqual(self.capacity.released, [])
        self.assertIn("replacement was left untouched", receipt.detail)

    def test_operation_id_drift_is_also_refused(self):
        provider = FakeProvider(resource(state="running", operation_id="op-other"))
        receipt = self.retirer(FakeStop(), provider).retire(intent(), now=1120.0)
        self.assertIs(receipt.state, RetirementState.REFUSED)

    def test_unrecognized_provider_state_is_never_a_guess(self):
        provider = FakeProvider(resource(state="quantum"))
        receipt = self.retirer(FakeStop(), provider).retire(intent(), now=1120.0)
        self.assertIs(receipt.state, RetirementState.UNKNOWN)
        self.assertIn("quantum", receipt.escalates)
        self.assertEqual(self.capacity.released, [])

    # -- durability rules --------------------------------------------------
    def test_a_confirmed_exit_is_never_downgraded(self):
        retirer = self.retirer(FakeStop(), FakeProvider(None))
        stopped = retirer.retire(intent(), now=1120.0)
        self.assertTrue(stopped.resolved)

        downgrade = Receipt(operation_id=OP, generation=GEN, provider="aws",
                            resource_id=RESOURCE, state=RetirementState.RUNNING,
                            eligible_at=1000.0, requested_at=1120.0, observed_at=1180.0)
        with self.assertRaises(RetirementError):
            self.store.write_receipt(downgrade)
        self.assertEqual(self.capacity.released, [(OP, GEN)])

    def test_a_released_slot_is_never_re_held(self):
        store = RetirementStore(self.root)
        self.assertTrue(store.mark_released(OP, GEN))
        self.assertFalse(store.mark_released(OP, GEN))
        self.assertEqual(store.read_released(), (f"{OP}\x00{GEN}",))

    def test_attempt_intent_is_written_before_the_stop(self):
        stop = FakeStop(mode="lost")
        self.retirer(stop, FakeProvider([resource(state="running"), None])).retire(
            intent(), now=1120.0)
        attempt = self.store.get_attempt(OP, GEN)
        self.assertEqual(attempt.requested_at, 1120.0)
        self.assertEqual(attempt.identity,
                         ("aws", WORKSPACE, RUN, TASK, ATTEMPT, GEN, OP, RESOURCE))

    def test_unbound_intent_refuses(self):
        with self.assertRaises(RetirementError):
            self.retirer(FakeStop(), FakeProvider(None)).retire(
                intent(resource_id=None), now=1120.0)

    def test_unknown_sweep_kind_refuses(self):
        with self.assertRaises(RetirementError):
            self.retirer(FakeStop(), FakeProvider(None)).sweep(kind="weekly")

    def test_render_reports_durations_release_and_retained_redacted(self):
        stop = FakeStop()
        provider = FakeProvider(None)
        retirer = Retirer(self.store, stop, provider, self.capacity,
                          redactor=Redactor(secrets=("vol-secret",)))
        retirer.retire(intent(), now=1120.0, retained={"vol-secret"})
        report = retirer.sweep(kind=SCHEDULED, now=1200.0)
        text = retirer.render(report)

        self.assertIn("retirement sweep [scheduled]", text)
        self.assertIn("idle=120s", text)                 # 1120 - 1000
        self.assertIn("stop_delay=0s", text)
        self.assertIn("released=True", text)
        self.assertIn("retained=", text)
        self.assertNotIn("vol-secret", text)             # the secret is masked

    def test_render_marks_unresolved_gaps(self):
        provider = FakeProvider(resource(state="running"))
        retirer = self.retirer(FakeStop(), provider)
        retirer.retire(intent(), now=1120.0)
        text = retirer.render(retirer.sweep(kind=STARTUP, now=1200.0))
        self.assertIn("UNRESOLVED", text)
        self.assertIn("still reports running", text)

    # -- a transient release failure never records a leak (P1) -------------
    def test_a_transient_release_failure_is_retried_not_recorded_as_released(self):
        class FlakyCapacity:
            def __init__(self):
                self.calls = 0
                self.released = []

            def release(self, operation_id, generation):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("ledger temporarily unavailable")
                self.released.append((operation_id, generation))

        capacity = FlakyCapacity()
        provider = FakeProvider([resource(state="running"), None])
        retirer = Retirer(self.store, FakeStop(), provider, capacity)

        with self.assertRaises(RuntimeError):
            retirer.retire(intent(), now=1120.0)
        self.assertEqual(self.store.read_released(), ())    # nothing was recorded

        # The next pass releases exactly once; the slot is not leaked.
        report = retirer.sweep(kind=SCHEDULED, now=1180.0)
        self.assertTrue(report.complete)
        self.assertEqual(capacity.released, [(OP, GEN)])
        self.assertEqual(self.store.read_released(), (f"{OP}\x00{GEN}",))

    # -- a confirmed exit replayed after id reuse is idempotent (P1) -------
    def test_a_confirmed_exit_replayed_after_id_reuse_is_idempotent(self):
        stop = FakeStop()
        provider = FakeProvider([resource(state="running"), None])
        retirer = self.retirer(stop, provider)
        first = retirer.retire(intent(), now=1120.0)
        self.assertIs(first.state, RetirementState.STOPPED)
        self.assertEqual(self.capacity.released, [(OP, GEN)])

        # The id is later reused by a newer generation and a stale pass replays
        # the same attempt: the exit is terminal, so there is no second stop,
        # no downgrade to REFUSED and no crash.
        provider.result = [resource(state="running", generation=GEN + 1)]
        second = retirer.retire(intent(), now=1250.0)
        self.assertIs(second.state, RetirementState.STOPPED)
        self.assertEqual(stop.calls, [OP])
        self.assertEqual(self.capacity.released, [(OP, GEN)])

    # -- non-finite timestamps are refused (P1) ----------------------------
    def test_non_finite_now_is_refused(self):
        retirer = self.retirer(FakeStop(), FakeProvider(None))
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(RetirementError):
                retirer.retire(intent(), now=bad)

    def test_non_finite_record_fields_are_refused(self):
        with self.assertRaises(RetirementError):
            StopAttempt(operation_id=OP, generation=GEN, provider="aws",
                        resource_id=RESOURCE, workspace=WORKSPACE, run=RUN,
                        task=TASK, attempt=ATTEMPT,
                        eligible_at=float("nan"), requested_at=1.0)
        with self.assertRaises(RetirementError):
            Receipt(operation_id=OP, generation=GEN, provider="aws",
                    resource_id=RESOURCE, state=RetirementState.RUNNING,
                    eligible_at=1000.0, requested_at=float("inf"), observed_at=1120.0)

    # -- retained ids survive a later sweep and single-pass iterables (P1) -
    def test_retained_ids_survive_a_later_sweep_that_confirms_the_exit(self):
        # A receipt written while the resource was still live keeps its retained
        # ids when a later sweep (with no retained arg) confirms the exit; the
        # merge must union retained, never overwrite it with the sweep's ().
        stop = FakeStop()
        provider = FakeProvider([resource(state="running"),
                                 resource(state="running"), None])
        retirer = self.retirer(stop, provider)
        first = retirer.retire(intent(), now=100.0, retained={"vol-1", "vol-2"})
        self.assertIs(first.state, RetirementState.RUNNING)
        self.assertEqual(first.retained, ("vol-1", "vol-2"))

        report = retirer.sweep(kind=STARTUP, now=200.0)     # default retained=()
        self.assertTrue(report.complete)
        final = self.store.get_receipt(OP, GEN)
        self.assertIs(final.state, RetirementState.STOPPED)
        self.assertEqual(final.retained, ("vol-1", "vol-2"))  # never wiped

    def test_sweep_consumes_a_single_pass_retained_iterable_once(self):
        # A generator must not be exhausted by the first attempt: every attempt
        # in the same sweep sees the full retained set.
        store = RetirementStore(self.root)
        for op in ("op-a", "op-b"):
            store.write_attempt(StopAttempt(operation_id=op, generation=1,
                                            provider="aws", resource_id="i-" + op,
                                            workspace=WORKSPACE, run=RUN, task=TASK,
                                            attempt=ATTEMPT, eligible_at=1.0,
                                            requested_at=2.0))

        class Gone:
            def describe(self, provider, resource_id):
                return None

        report = Retirer(store, FakeStop(), Gone(), self.capacity).sweep(
            kind=SCHEDULED, now=50.0, retained=(v for v in ("vol-1", "vol-2")))
        self.assertTrue(report.complete)
        self.assertEqual([r.retained for r in report.receipts],
                         [("vol-1", "vol-2"), ("vol-1", "vol-2")])

    def test_retire_consumes_a_single_pass_retained_iterable_once(self):
        # retire() reads the binding before and after the stop; a generator must
        # still be readable on the second read.
        stop = FakeStop()
        provider = FakeProvider([resource(state="running"), None])
        receipt = self.retirer(stop, provider).retire(
            intent(), now=1120.0, retained=(v for v in ("vol-1", "vol-2")))
        self.assertIs(receipt.state, RetirementState.STOPPED)
        self.assertEqual(receipt.retained, ("vol-1", "vol-2"))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
