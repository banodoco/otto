"""A local launch fence shares the real dispatch command's allocation."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import unittest

from otto.packs.delivery.dispatch_capacity import CapacityRefusal
from otto.packs.delivery.dispatch_commands import checked_request, wire_event

from test_dispatch_commands import CommandAssertions, DISPATCHER, HOLDER_KEY, POOL, TASK


REQUEST = "a" * 64
LAUNCH = "fixture-launch-evidence"


class LaunchIntentTests(CommandAssertions, unittest.TestCase):
    def intent(self, f, *, confirm=False, request_digest=REQUEST, holder=HOLDER_KEY, session=None):
        store = f.rig.store
        world = f.rig.world
        sender = next(actor for actor in world.actors if actor.key == DISPATCHER)
        with store.guard(TASK) as guard:
            current = session or f.session("fixture-launch")
            (receipt,) = current.snapshot.capacity[POOL].receipts
            action = guard.confirm_launch_intent if confirm else guard.record_launch_intent
            return action(receipt, current.snapshot, holder=holder, board=world.binding,
                          sender=sender, invocation=current.invocation, ports=current.ports,
                          request_digest=request_digest, launch_ref=LAUNCH)

    def publish_start(self, f, launch_ref):
        current = f.session("fixture-launch")
        reservation = current.state.reservation
        payload = wire_event(
            current, "fixture-started", "started", HOLDER_KEY, reservation.attempt,
            {"base": reservation.data["base"], "binding": reservation.data["binding"],
             "chat": "external-worker", "launch_receipt": launch_ref},
            causes=(reservation.event_id,))
        _, _, _, spec, body = checked_request(
            current, reservation.ref.logical_board, HOLDER_KEY, payload, reply=reservation.event_id)
        # Simulate the external board read independently of the executor and the ledger.
        f.rig.world.native.append(f.make_native(spec, body))
        return reservation.attempt

    def test_one_durable_intent_preserves_the_original_allocation_and_blocks_release(self):
        f = self.fixture()
        self.accepted(f.claim())
        preview = f.session("fixture-launch")
        (original,) = preview.snapshot.capacity[POOL].receipts
        self.assertEqual(original.outcome, "confirmed")
        self.assertEqual(preview.snapshot.allocations[POOL].reserved, 1)
        with ThreadPoolExecutor(max_workers=2) as pool:
            callers = [pool.submit(self.intent, f) for _ in range(2)]
            self.assertCountEqual([future.result(timeout=15) for future in callers], [True, False])

        f.rig.restart()
        after = f.snapshot()
        self.assertEqual(after.capacity[POOL].receipts, (replace(original, uncertainty="launch"),))
        self.assertEqual(after.capacity[POOL].used_starts, preview.snapshot.capacity[POOL].used_starts)
        self.assertEqual(after.allocations[POOL].total_charge, 1)
        self.assertEqual(after.allocations[POOL].unknown, 1)
        self.assertFalse(self.intent(f))
        with self.assertRaisesRegex(CapacityRefusal, "operation-collision"):
            self.intent(f, request_digest="b" * 64)
        with self.assertRaisesRegex(CapacityRefusal, "stale-admission-plan"):
            self.intent(f, session=preview)
        with self.assertRaisesRegex(CapacityRefusal, "launch-unconfirmed"):
            self.intent(f, confirm=True)

        self.refused(f.release(), "allocation intent is unresolved")
        self.assertEqual(len(f.rig.sent), 1)
        self.assertEqual([event.kind for event in f.task_events()], ["claim"])

    def test_visible_but_unconfirmed_reservation_cannot_take_a_launch_intent(self):
        f = self.fixture()
        f.post_mode = "unknown"
        self.refused(f.claim())
        f.publish_pending()
        self.assert_custody(f, HOLDER_KEY, "unstarted")
        with self.assertRaisesRegex(CapacityRefusal, "confirmed initial allocation"):
            self.intent(f)
        (receipt,) = f.snapshot().capacity[POOL].receipts
        self.assertEqual((receipt.outcome, receipt.uncertainty), ("unknown", "post"))

    def test_changed_card_or_wrong_holder_cannot_take_the_original_intent(self):
        f = self.fixture()
        self.accepted(f.claim())
        with self.assertRaisesRegex(CapacityRefusal, "holder-mismatch"):
            self.intent(f, holder=DISPATCHER)
        f.update_card(card_digest="b" * 64)
        with self.assertRaisesRegex(CapacityRefusal, "changed since the original admission"):
            self.intent(f)
        self.assertEqual(f.snapshot().allocations[POOL].reserved, 1)

    def test_an_exact_verified_started_event_settles_without_closing_the_card(self):
        f = self.fixture()
        self.accepted(f.claim())
        self.assertTrue(self.intent(f))
        attempt = self.publish_start(f, LAUNCH)
        with self.assertRaises(CapacityRefusal):
            self.intent(f, confirm=True)
        self.assertEqual(f.snapshot().allocations[POOL].unknown, 1)

        f.rig.world.proofs.records[("started", LAUNCH)] = [(TASK, attempt, HOLDER_KEY.ref)]
        self.assertTrue(self.intent(f, confirm=True))
        self.assertEqual(f.snapshot().allocations[POOL].active, 1)
        state = self.assert_custody(f, HOLDER_KEY, "active")
        self.assertEqual(state.lifecycle, "open")
        self.assertFalse(self.intent(f, confirm=True))
        self.assertFalse(self.intent(f))
        self.assertEqual([event.kind for event in f.task_events()], ["claim"])

    def test_a_verified_start_for_another_launch_cannot_clear_the_intent(self):
        f = self.fixture()
        self.accepted(f.claim())
        self.assertTrue(self.intent(f))
        other = "unrelated-launch-evidence"
        attempt = self.publish_start(f, other)
        f.rig.world.proofs.records[("started", other)] = [(TASK, attempt, HOLDER_KEY.ref)]
        self.assert_custody(f, HOLDER_KEY, "active")
        with self.assertRaisesRegex(CapacityRefusal, "launch-unconfirmed"):
            self.intent(f, confirm=True)
        self.assertEqual(f.snapshot().allocations[POOL].unknown, 1)
