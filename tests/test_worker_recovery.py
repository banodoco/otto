"""SR-3: recover an unfinished assignment.

Inventory and design rationale
------------------------------

Sources (durable evidence, consumed read-only):

* SR-2 (``otto/hosts/worker_checkpoint.py``): the last complete checkpoint,
  restored for the recovering attempt, using SR-2's ``Assignment`` identity.
* SR-1 (``otto/hosts/session_index.py``): the same attempt records, so a
  recovered attempt still resolves a board URL, run and task.
* The release/transfer readback and the fresh admission the capacity boundary
  already requires for a successor, plus the original delivery receipt for the
  lost attempt's last effect.

Design decisions:

* **Hold on silence.** No observation, a live incumbent, an unconfirmed
  release/transfer or a missing fresh admission all return ``hold``.  Absence
  of evidence is unknown, never "stopped".
* **A restart is not a replacement.** The same attempt on the same holder is a
  ``resume`` and needs no transfer or second admission; a new attempt is a
  ``replace`` and needs a confirmed transfer naming that holder plus a fresh
  (strictly newer) admission.
* **The checkpoint is scoped to the assignment.** A successor whose workspace,
  task, repository or issue differs is refused, not restored.
* **One accepted effect per attempt.** The ledger records the first accepted
  recovery atomically, returns the same receipt for a duplicate delivery,
  refuses a result from a superseded attempt, and reconciles a lost
  acknowledgement by operation id rather than re-performing it.

Focused checks: kill during an upload (a dangling object with no committed
reference); hold on silence; same-holder restart separately from replacement; a
late old result, a duplicate delivery and a lost acknowledgement cannot cause
another accepted effect; a synthetic secret never reaches a board fragment.
"""
import json
import fcntl
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path

from otto.hosts import worker_checkpoint, worker_recovery as recovery


SECRET = "sr3-local-passphrase"
TOKEN = "ghp_" + "Z9y8X7w6V5u4T3s2R1q0"


def assignment(**overrides):
    values = {
        "attempt_id": "att-1",
        "run": "run-1",
        "task": "session-history-and-recovery/SR-3",
        "workspace": "/work/ws",
        "repo": "banodoco/otto",
        "issue": 426,
        "generation": 1,
        "holder": "holder-1",
        "host": "host-a",
    }
    values.update(overrides)
    return worker_checkpoint.Assignment(**values)


def exited(observed_at="2026-12-19T00:00:00Z"):
    return recovery.Observation(observed_at=observed_at, state=recovery.State.EXITED)


class RecoveryCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="otto-sr3-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = worker_checkpoint.CheckpointStore(
            self.root / "checkpoints",
            redactor=worker_checkpoint.Redactor(secrets=(SECRET,)))
        self.ledger = recovery.RecoveryLedger(self.root / "ledger")

    def commit_checkpoint(self, target=None, *, sequence=None, next_step="finish SR-3",
                          base_revision="abc123", pushed=b"pushed", unpushed=b"local"):
        target = target or assignment()
        refs = [
            self.store.upload(target, 0, pushed, pushed=True),
            self.store.upload(target, 1, unpushed),
            self.store.upload(target, 2, b"evidence", kind="evidence"),
        ]
        return self.store.commit(target, refs, base_revision=base_revision,
                                 next_step=next_step, uploaded_at="2026-12-19T00:00:00Z",
                                 sequence=sequence)

    def request(self, **overrides):
        values = {"previous": assignment(), "now": "2026-12-19T00:05:00Z",
                  "observations": (exited(),)}
        values.update(overrides)
        return recovery.RecoveryRequest(**values)


class EventIdTests(RecoveryCase):
    def test_the_event_id_is_deterministic_and_namespaced(self):
        first = recovery.recovery_event_id(assignment())
        second = recovery.recovery_event_id(assignment())
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("recover-"))
        self.assertEqual(len(first), len("recover-") + 64)

    def test_operation_binds_predecessor_custody_and_ignores_host(self):
        previous = assignment()
        base = recovery.recovery_event_id(previous, board_run="board-1")
        self.assertEqual(base, recovery.recovery_event_id(assignment(host="host-z"), board_run="board-1"))
        self.assertNotEqual(base, recovery.recovery_event_id(previous, board_run="board-2"))
        for changes in ({"holder": "holder-9"}, {"generation": 7}, {"issue": 427},
                        {"repo": "other/repo"}):
            with self.subTest(changes=changes):
                self.assertNotEqual(base, recovery.recovery_event_id(assignment(**changes),
                                                                   board_run="board-1"))

    def test_a_different_attempt_has_its_own_event_id(self):
        self.assertNotEqual(recovery.recovery_event_id(assignment()),
                            recovery.recovery_event_id(assignment(attempt_id="att-2")))

    def test_a_non_assignment_is_refused(self):
        with self.assertRaises(recovery.RecoveryError):
            recovery.recovery_event_id("att-1")


class HoldTests(RecoveryCase):
    def test_no_observation_holds(self):
        decision = recovery.plan_recovery(self.request(observations=()))
        self.assertEqual(decision.outcome, recovery.Outcome.HOLD)
        self.assertEqual(decision.reason, recovery.SILENCE)

    def test_a_live_incumbent_holds(self):
        live = recovery.Observation(observed_at="2026-12-19T00:04:00Z",
                                    state=recovery.State.LIVE)
        decision = recovery.plan_recovery(self.request(observations=(live, exited())))
        self.assertEqual(decision.outcome, recovery.Outcome.HOLD)
        self.assertEqual(decision.reason, recovery.LIVE_INCUMBENT)

    def test_an_unknown_observation_holds(self):
        unknown = recovery.Observation(observed_at="2026-12-19T00:04:00Z",
                                       state=recovery.State.UNKNOWN)
        decision = recovery.plan_recovery(self.request(observations=(unknown,)))
        self.assertEqual(decision.outcome, recovery.Outcome.HOLD)
        self.assertEqual(decision.reason, recovery.UNKNOWN_OBSERVATION)

    def test_an_exited_holder_with_no_successor_holds(self):
        decision = recovery.plan_recovery(self.request())
        self.assertEqual(decision.outcome, recovery.Outcome.HOLD)
        self.assertEqual(decision.reason, recovery.NO_SUCCESSOR)

    def test_a_replacement_without_a_confirmed_release_holds(self):
        successor = assignment(attempt_id="att-2", holder="holder-2", generation=2)
        decision = recovery.plan_recovery(self.request(successor=successor))
        self.assertEqual(decision.reason, recovery.UNCONFIRMED_TRANSFER)

    def test_a_release_naming_another_successor_holds(self):
        successor = assignment(attempt_id="att-2", holder="holder-2", generation=2)
        release = recovery.ReleaseEvidence(confirmed=True, operation_id="op-1",
                                           successor="holder-3")
        decision = recovery.plan_recovery(self.request(successor=successor, release=release))
        self.assertEqual(decision.reason, recovery.UNCONFIRMED_TRANSFER)

    def test_a_named_but_unconfirmed_release_holds(self):
        successor = assignment(attempt_id="att-2", holder="holder-2", generation=2)
        release = recovery.ReleaseEvidence(confirmed=False, operation_id="op-1",
                                           successor="holder-2")
        decision = recovery.plan_recovery(self.request(successor=successor, release=release))
        self.assertEqual(decision.reason, recovery.UNCONFIRMED_TRANSFER)

    def test_a_confirmed_release_without_fresh_admission_holds(self):
        successor = assignment(attempt_id="att-2", holder="holder-2", generation=2)
        release = recovery.ReleaseEvidence(confirmed=True, operation_id="op-1",
                                           successor="holder-2")
        decision = recovery.plan_recovery(self.request(successor=successor, release=release))
        self.assertEqual(decision.reason, recovery.NO_FRESH_ADMISSION)

    def test_an_admission_for_another_attempt_holds(self):
        successor = assignment(attempt_id="att-2", holder="holder-2", generation=2)
        release = recovery.ReleaseEvidence(confirmed=True, operation_id="op-1",
                                           successor="holder-2")
        admission = recovery.AdmissionEvidence(admitted=True, holder="holder-2",
                                               attempt="att-9", generation=2)
        decision = recovery.plan_recovery(
            self.request(successor=successor, release=release, admission=admission))
        self.assertEqual(decision.reason, recovery.NO_FRESH_ADMISSION)

    def test_a_stale_successor_generation_holds(self):
        successor = assignment(attempt_id="att-2", holder="holder-2", generation=1)
        release = recovery.ReleaseEvidence(confirmed=True, operation_id="op-1",
                                           successor="holder-2")
        admission = recovery.AdmissionEvidence(admitted=True, holder="holder-2",
                                               attempt="att-2", generation=1)
        decision = recovery.plan_recovery(
            self.request(successor=successor, release=release, admission=admission))
        self.assertEqual(decision.reason, recovery.STALE_SUCCESSOR)


class ResumeTests(RecoveryCase):
    def test_a_same_holder_restart_resumes_without_a_transfer(self):
        self.commit_checkpoint()
        decision = recovery.plan_recovery(
            self.request(successor=assignment(), checkpoints=self.store))
        self.assertEqual(decision.outcome, recovery.Outcome.RESUME)
        self.assertEqual(decision.holder, "holder-1")
        self.assertEqual(decision.restored["sequence"], 1)

    def test_a_resume_reuses_the_previous_admission_but_is_not_a_replacement(self):
        # No release and no fresh admission are required: the holder keeps custody.
        decision = recovery.plan_recovery(
            self.request(successor=assignment(), release=None, admission=None))
        self.assertEqual(decision.outcome, recovery.Outcome.RESUME)

    def test_one_attempt_cannot_change_holder(self):
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            recovery.plan_recovery(self.request(successor=assignment(holder="holder-2")))
        self.assertEqual(caught.exception.code, recovery.IDENTITY_MISMATCH)


class ReplaceTests(RecoveryCase):
    def replacement(self, **overrides):
        successor = assignment(attempt_id="att-2", holder="holder-2", host="host-b",
                               generation=2)
        release = recovery.ReleaseEvidence(confirmed=True, operation_id="release-op",
                                           successor="holder-2",
                                           released_at="2026-12-19T00:03:00Z")
        admission = recovery.AdmissionEvidence(admitted=True, holder="holder-2",
                                               attempt="att-2", generation=2,
                                               operation_id="admit-op")
        values = {"successor": successor, "release": release, "admission": admission}
        values.update(overrides)
        return self.request(**values)

    def test_a_confirmed_transfer_and_fresh_admission_replace(self):
        self.commit_checkpoint()
        decision = recovery.plan_recovery(self.replacement(checkpoints=self.store))
        self.assertEqual(decision.outcome, recovery.Outcome.REPLACE)
        self.assertEqual(decision.holder, "holder-2")
        self.assertEqual(decision.generation, 2)

    def test_the_restored_checkpoint_names_the_lost_interval(self):
        checkpoint = self.commit_checkpoint(base_revision="deadbeef", next_step="finish SR-3")
        decision = recovery.plan_recovery(self.replacement(
            checkpoints=self.store, checkpoint_digest=checkpoint.manifest_digest))
        restored = decision.restored
        self.assertEqual(restored["attempt"], "att-1")
        self.assertEqual(restored["base_revision"], "deadbeef")
        self.assertEqual(restored["next_step"], "finish SR-3")
        self.assertEqual(restored["ranges"], 3)
        self.assertEqual(restored["pushed"], 1)
        self.assertEqual(restored["unpushed_bytes"], len(b"local"))

    def test_only_the_last_complete_checkpoint_is_restored(self):
        self.commit_checkpoint(sequence=1, base_revision="v1")
        checkpoint = self.commit_checkpoint(sequence=2, base_revision="v2")
        # A dangling object with no committed reference (a kill during upload).
        self.store.upload(assignment(), 3, b"never-committed")
        decision = recovery.plan_recovery(self.replacement(
            checkpoints=self.store, checkpoint_digest=checkpoint.manifest_digest))
        self.assertEqual(decision.restored["sequence"], 2)
        self.assertEqual(decision.restored["base_revision"], "v2")

    def test_no_checkpoint_store_is_a_named_gap_not_a_silent_success(self):
        decision = recovery.plan_recovery(self.replacement())
        self.assertIsNone(decision.restored)
        self.assertTrue(any("checkpoint store" in gap for gap in decision.gaps))

    def test_a_pinned_checkpoint_with_incomplete_history_is_refused(self):
        checkpoint = self.commit_checkpoint()
        for path in self.store.objects.iterdir():
            path.unlink()
        with self.assertRaisesRegex(recovery.RecoveryRefused, recovery.STALE_CHECKPOINT):
            recovery.plan_recovery(self.replacement(
                checkpoints=self.store, checkpoint_digest=checkpoint.manifest_digest))

    def test_unpinned_replacement_skips_checkpoint_from_different_custody(self):
        checkpoint = self.commit_checkpoint(assignment(holder="other-holder", generation=0))
        decision = recovery.plan_recovery(self.replacement(checkpoints=self.store))
        self.assertEqual(decision.outcome, recovery.Outcome.REPLACE)
        self.assertIsNone(decision.restored)
        self.assertIn("no verified checkpoint digest", decision.gaps)
        with self.assertRaisesRegex(recovery.RecoveryRefused, recovery.STALE_CHECKPOINT):
            recovery.plan_recovery(self.replacement(
                checkpoints=self.store, checkpoint_digest=checkpoint.manifest_digest))

    def test_a_successor_in_another_assignment_is_refused(self):
        successor = assignment(attempt_id="att-2", holder="holder-2", generation=2,
                               task="another-project/OTHER")
        release = recovery.ReleaseEvidence(confirmed=True, operation_id="op",
                                           successor="holder-2")
        admission = recovery.AdmissionEvidence(admitted=True, holder="holder-2",
                                               attempt="att-2", generation=2)
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            recovery.plan_recovery(self.request(successor=successor, release=release,
                                                admission=admission))
        self.assertEqual(caught.exception.code, recovery.CROSS_ASSIGNMENT)

    def test_a_receipt_from_another_attempt_is_refused(self):
        receipt = recovery.DeliveryReceipt(operation_id="op", attempt="att-9")
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            recovery.plan_recovery(self.replacement(receipt=receipt))
        self.assertEqual(caught.exception.code, recovery.IDENTITY_MISMATCH)

    def test_a_checkpoint_from_another_assignment_is_not_restored(self):
        # A manifest filed under this attempt id but describing another
        # workspace, task, repository and issue must not be restored.
        foreign = assignment(task="another-project/OTHER", repo="owner/other",
                             issue=1)
        self.commit_checkpoint(target=foreign)
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            recovery.plan_recovery(self.request(successor=assignment(),
                                                checkpoints=self.store))
        self.assertEqual(caught.exception.code, recovery.CROSS_ASSIGNMENT)


class LedgerTests(RecoveryCase):
    def resume(self, **overrides):
        self.commit_checkpoint()
        return recovery.plan_recovery(self.request(successor=assignment(),
                                                   checkpoints=self.store, **overrides))

    def test_an_accepted_recovery_is_recorded(self):
        entry = self.ledger.accept(self.resume())
        self.assertEqual(entry["outcome"], recovery.Outcome.RESUME)
        self.assertEqual(entry["attempt"], "att-1")
        self.assertEqual(entry["accepted_at"], "2026-12-19T00:05:00Z")

    def test_a_duplicate_delivery_returns_the_same_receipt_and_one_entry(self):
        decision = self.resume()
        first = self.ledger.accept(decision)
        second = self.ledger.accept(decision)
        self.assertEqual(first, second)
        self.assertEqual(len(self.ledger.entries()), 1)

    def test_a_hold_is_not_an_accepted_effect(self):
        decision = recovery.plan_recovery(self.request(observations=()))
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            self.ledger.accept(decision)
        self.assertEqual(caught.exception.code, recovery.SILENCE)
        self.assertEqual(self.ledger.entries(), ())

    def test_different_predecessor_custody_cannot_claim_again(self):
        original = self.resume()
        changed = assignment(holder="another-holder", generation=2)
        competing = recovery.plan_recovery(self.request(previous=changed, successor=changed))
        self.assertNotEqual(original.event_id, competing.event_id)
        self.ledger.accept(original)
        self.assertIsNone(self.ledger.reconcile(competing.event_id))
        with self.assertRaisesRegex(recovery.RecoveryRefused, recovery.SECOND_EFFECT):
            recovery.RecoveryLedger(self.root / "ledger").claim(competing)
        self.assertEqual(len(self.ledger.entries()), 1)

    def test_legacy_claim_still_excludes_the_current_operation(self):
        original = self.resume()
        legacy = self.ledger.accept(original)
        record = self.ledger.events / f"{original.event_id}.json"
        record.unlink()
        stable_id = legacy.pop("exclusion_id")
        legacy["event_id"] = stable_id
        (self.ledger.events / f"{stable_id}.json").write_text(json.dumps(legacy), encoding="utf-8")
        with self.assertRaisesRegex(recovery.RecoveryRefused, recovery.SECOND_EFFECT):
            self.ledger.claim(original)
        self.assertEqual(self.ledger.reconcile(stable_id), legacy)

    def test_a_lost_acknowledgement_is_reconciled_from_the_recorded_operation(self):
        decision = self.resume()
        self.ledger.accept(decision)
        reconciled = self.ledger.reconcile(decision.event_id)
        self.assertIsNotNone(reconciled)
        self.assertEqual(reconciled["attempt"], "att-1")
        self.assertEqual(len(self.ledger.entries()), 1)  # no second effect

    def test_reconciling_an_unknown_operation_returns_nothing(self):
        self.assertIsNone(self.ledger.reconcile(recovery.recovery_event_id(assignment())))

    def test_the_ledger_survives_a_restart(self):
        decision = self.resume()
        self.ledger.accept(decision)
        reopened = recovery.RecoveryLedger(self.root / "ledger")
        self.assertEqual(reopened.accepted(decision.event_id)["attempt"], "att-1")

    def test_a_late_result_from_a_superseded_attempt_is_refused(self):
        decision = self.resume()
        self.ledger.accept(decision)
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            self.ledger.record_result(decision.event_id, attempt="att-0", result_id="r1")
        self.assertEqual(caught.exception.code, recovery.LATE_RESULT)

    def test_a_result_for_an_unknown_operation_is_refused(self):
        event_id = recovery.recovery_event_id(assignment())
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            self.ledger.record_result(event_id, attempt="att-1", result_id="r1")
        self.assertEqual(caught.exception.code, recovery.UNKNOWN_OPERATION)

    def test_a_duplicate_result_is_deduped_and_a_second_effect_is_refused(self):
        decision = self.resume()
        self.ledger.accept(decision)
        self.ledger.record_result(decision.event_id, attempt="att-1", result_id="r1")
        entry = self.ledger.record_result(decision.event_id, attempt="att-1", result_id="r1")
        self.assertEqual(entry["results"], ["r1"])  # duplicate delivery, one effect
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            self.ledger.record_result(decision.event_id, attempt="att-1", result_id="r2")
        self.assertEqual(caught.exception.code, recovery.SECOND_EFFECT)

    def test_a_recorded_operation_for_another_attempt_is_refused(self):
        decision = self.resume()
        self.ledger.accept(decision)
        moved = recovery.RecoveryDecision(
            outcome=recovery.Outcome.RESUME, event_id=decision.event_id,
            reason="x", attempt="att-9", holder="h", generation=0,
            restored=None, receipt=None, gaps=(), evidence={})
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            self.ledger.accept(moved)
        self.assertEqual(caught.exception.code, recovery.IDENTITY_MISMATCH)

    def replacement(self):
        self.commit_checkpoint()
        successor = assignment(attempt_id="att-2", holder="holder-2", host="host-b",
                               generation=2)
        release = recovery.ReleaseEvidence(confirmed=True, operation_id="release-op",
                                           successor="holder-2")
        admission = recovery.AdmissionEvidence(admitted=True, holder="holder-2",
                                               attempt="att-2", generation=2,
                                               operation_id="admit-op")
        return recovery.plan_recovery(self.request(successor=successor, release=release,
                                                   admission=admission, checkpoints=self.store))

    def test_a_replacement_authorises_the_successor_result(self):
        # The admitted successor, not the superseded previous attempt, produces
        # the accepted result; the superseded attempt's echo is a late result.
        decision = self.replacement()
        self.assertEqual(decision.outcome, recovery.Outcome.REPLACE)
        self.assertEqual(decision.authorized_attempt, "att-2")
        self.ledger.accept(decision)
        entry = self.ledger.record_result(decision.event_id, attempt="att-2",
                                          result_id="r-successor")
        self.assertEqual(entry["results"], ["r-successor"])
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            self.ledger.record_result(decision.event_id, attempt="att-1",
                                      result_id="r-superseded")
        self.assertEqual(caught.exception.code, recovery.LATE_RESULT)

    def test_the_ledger_serialises_every_writer_on_one_lock(self):
        # Holding the store lock must block a concurrent accept: the whole
        # read -> check -> write is one critical section, not a bare check.
        decision = self.resume()
        self.ledger.root.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.ledger.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            thread = threading.Thread(target=self.ledger.accept, args=(decision,))
            thread.start()
            thread.join(0.3)
            self.assertTrue(thread.is_alive())  # blocked behind the held lock
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(self.ledger.entries()), 1)

    def test_two_concurrent_results_do_not_lose_an_update(self):
        decision = self.resume()
        self.ledger.accept(decision)
        original_load = self.ledger._load

        def slow_load(event_id):
            # Widen the check-then-write window so an unlocked ledger would let
            # both readers see the empty result list and both append.
            time.sleep(0.15)
            return original_load(event_id)

        self.ledger._load = slow_load
        outcome, barrier = {}, threading.Barrier(2)

        def record(result_id):
            barrier.wait()
            try:
                self.ledger.record_result(decision.event_id, attempt="att-1",
                                          result_id=result_id)
                outcome[result_id] = "accepted"
            except recovery.RecoveryRefused as exc:
                outcome[result_id] = exc.code

        threads = [threading.Thread(target=record, args=(result_id,))
                   for result_id in ("r1", "r2")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(sorted(outcome.values()),
                         ["accepted", recovery.SECOND_EFFECT])
        self.assertEqual(len(self.ledger.accepted(decision.event_id)["results"]), 1)

    def test_the_ledger_write_is_atomic_and_leaves_no_temporary_files(self):
        self.ledger.accept(self.resume())
        leftovers = [path.name for path in self.ledger.events.iterdir()
                     if path.name.startswith(".tmp-")]
        self.assertEqual(leftovers, [])

    def test_an_unreadable_entry_is_refused(self):
        decision = self.resume()
        self.ledger.accept(decision)
        (self.ledger.events / f"{decision.event_id}.json").write_text("{ not json",
                                                                      encoding="utf-8")
        with self.assertRaises(recovery.RecoveryRefused) as caught:
            self.ledger.accepted(decision.event_id)
        self.assertEqual(caught.exception.code, recovery.UNREADABLE_LEDGER)

    def test_an_invalid_event_id_is_refused(self):
        with self.assertRaises(recovery.RecoveryError):
            self.ledger.accepted("../../etc/passwd")


class RenderTests(RecoveryCase):
    def test_a_board_fragment_names_the_decision_and_the_receipt(self):
        receipt = recovery.DeliveryReceipt(operation_id="status-op", attempt="att-1",
                                           confirmed=True)
        decision = recovery.plan_recovery(
            self.request(successor=assignment(), receipt=receipt))
        text = recovery.render_recovery(decision)
        self.assertIn("resume", text)
        self.assertIn("status-op", text)
        self.assertIn("never re-post", text)

    def test_a_registered_secret_is_redacted_from_the_fragment(self):
        decision = recovery.plan_recovery(
            self.request(successor=assignment(),
                         receipt=recovery.DeliveryReceipt(
                             operation_id=f"{TOKEN}", attempt="att-1")))
        text = recovery.render_recovery(decision)
        self.assertNotIn(TOKEN, text)

    def test_the_next_step_and_gaps_are_redacted(self):
        self.store.commit(
            assignment(),
            [self.store.upload(assignment(), 0, b"hunk")],
            base_revision="v1", next_step=f"use {SECRET}", uploaded_at="2026-12-19T00:00:00Z",
            sequence=1)
        decision = recovery.plan_recovery(
            self.request(successor=assignment(), checkpoints=self.store))
        self.assertEqual(decision.restored["next_step"], f"use {worker_checkpoint.REDACTED}")
        rendered = recovery.render_recovery(decision)
        self.assertNotIn(SECRET, rendered)
        self.assertIn(worker_checkpoint.REDACTED, rendered)

    def test_a_decision_never_carries_a_payload_object(self):
        self.commit_checkpoint()
        decision = recovery.plan_recovery(
            self.request(successor=assignment(), checkpoints=self.store))
        blob = json.dumps(decision.to_dict())
        self.assertNotIn("local", blob)
        self.assertNotIn(SECRET, blob)
        self.assertIn("unpushed_sha256", blob)

    def test_a_decision_serialises_holder_and_the_authorized_attempt(self):
        decision = recovery.plan_recovery(
            self.request(successor=assignment(), checkpoints=self.store))
        payload = decision.to_dict()
        self.assertIn("holder", payload)
        self.assertEqual(payload["holder"], "holder-1")
        self.assertEqual(payload["authorized_attempt"], "att-1")


if __name__ == "__main__":
    unittest.main()
