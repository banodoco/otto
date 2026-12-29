"""Offline consumer cases shared with the dispatcher observation adapter."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest

from otto.hosts import attempt_observation as attempts, worker_checkpoint, worker_recovery as recovery
from otto.pulse_expected import ExpectedDispatch, ExpectedDispatchSnapshot, reduce_expected_dispatches
from otto.pulse_reviews import (
    ATTEMPT_OUTCOME_CONDITION, ReviewSpec, reconcile_reviews, review_attempt_evidence,
)


FIXTURE = Path(__file__).parent / "fixtures" / "pulse_recovery" / "attempts.json"
CUTOFF = datetime.fromisoformat("2026-12-29T20:20:30Z")
SYNTHETIC_ISSUED = "2026-12-29T19:54:57Z"


def wire(observation):
    return json.dumps(observation, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class AttemptOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.examples = json.loads(FIXTURE.read_bytes())["examples"]
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def decode(self, name, *, binding=None, cutoff=CUTOFF, edits=None, pinned=True):
        example = self.examples[name]
        data = example["observation"]
        identity = attempts.AttemptIdentity(**data["identity"])
        raw = wire({**data, **(edits or {})})
        return attempts.read_attempt_observation(
            raw, binding=binding or identity, source_ref=example["source_ref"],
            source_digest=example["source_digest"] if pinned else digest(raw), cutoff=cutoff)

    def request(self, observed, *, checkpoint_store=None, restart=False):
        previous = observed.identity.assignment()
        if restart:
            return recovery.RecoveryRequest(previous, CUTOFF.isoformat(), successor=previous,
                                            checkpoints=checkpoint_store)
        successor = self.decode("late-predecessor").identity.assignment()
        return recovery.RecoveryRequest(
            previous, CUTOFF.isoformat(), successor=successor,
            release=recovery.ReleaseEvidence(confirmed=True, operation_id=observed.operation_id,
                                             successor=successor.holder),
            admission=recovery.AdmissionEvidence(admitted=True, operation_id=observed.operation_id,
                                                 holder=successor.holder, attempt=successor.attempt_id,
                                                 generation=successor.generation),
            checkpoints=checkpoint_store)

    def review(self, observed):
        return ReviewSpec(observed.identity.workspace, observed.identity.run, ATTEMPT_OUTCOME_CONDITION,
                          observed.identity.target, f"task:{observed.identity.task}", "matching-progress",
                          "orchestrator", "fixture:authority", SYNTHETIC_ISSUED,
                          dispatch=True, future_work=True)

    def test_partial_recoveries_recheck_only_the_missing_step(self):
        cases = {"local-archive-only": "release-reservation", "board-release-only": "archive-receipt"}
        for name, action in cases.items():
            with self.subTest(name=name):
                observed = self.decode(name)
                for _ in range(2):
                    decision = attempts.assess_attempt(observed, cutoff=CUTOFF)
                    self.assertEqual(decision.action, action)
                    self.assertIsNone(decision.recovery_decision)

    def test_eligible_no_worker_uses_the_existing_expectation(self):
        observed = self.decode("eligible-no-worker")
        identity = observed.identity
        self.assertIsNone(identity.attempt)
        self.assertEqual(attempts.assess_attempt(observed, cutoff=CUTOFF).reason, "eligible-no-worker")
        item = ExpectedDispatch("steerable-motion/142/R1.12", f"task:{identity.task}",
                                identity.run, identity.repo, "steerable-motion-orchestrator",
                                datetime.fromisoformat(SYNTHETIC_ISSUED), observed.deadline,
                                blocker="retained_receipt", refs=(observed.source_ref,))
        snapshot = ExpectedDispatchSnapshot(observed.observed_at, observed.valid_until, True, (item,))
        (finding,) = reduce_expected_dispatches(snapshot, end=CUTOFF)
        self.assertTrue(finding.open)
        self.assertEqual(finding.binding, "")
        self.assertEqual(finding.due_at, observed.deadline)

    def test_live_reply_proof_charge_and_untaken_expiry_are_distinct(self):
        cases = {
            "live-reply": ("reply", "live-receptive-session"),
            "pending-proof": ("verify-proof", "stopped-awaiting-proof"),
            "unknown-charge": ("hold", "unresolved-charge"),
            "untaken-expiry": ("hold", "missing-recovery-grant"),
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                decision = attempts.assess_attempt(self.decode(name), cutoff=CUTOFF)
                self.assertEqual((decision.action, decision.reason), expected)

    def test_live_reply_requires_matching_grant_and_known_clear_effect(self):
        live = self.decode("live-reply")
        cases = (
            ({"grant_operation": None}, "missing-recovery-grant"),
            ({"facts": {**self.examples["live-reply"]["observation"]["facts"], "effect": "unknown"}},
             "unknown-launch"),
        )
        for edits, reason in cases:
            with self.subTest(reason=reason):
                observed = self.decode("live-reply", edits=edits, pinned=False)
                decision = attempts.assess_attempt(observed, cutoff=CUTOFF)
                self.assertEqual((decision.action, decision.reason), ("hold", reason))
        mismatched = replace(live, grant_operation=self.decode("replacement-ready").operation_id)
        self.assertEqual(attempts.assess_attempt(mismatched, cutoff=CUTOFF).reason,
                         "missing-recovery-grant")

    def test_lost_launch_ack_routes_to_reconcile(self):
        baseline = self.examples["replacement-ready"]["observation"]["facts"]
        observed = self.decode("replacement-ready", edits={"facts": {**baseline, "effect": "accepted"}},
                               pinned=False)
        self.assertEqual(attempts.assess_attempt(observed, cutoff=CUTOFF).action, "reconcile")

    def test_changed_source_requires_fresh_verified_digest(self):
        old = self.decode("replacement-ready")
        current = self.decode("changed-source")
        self.assertEqual(old.identity, current.identity)
        self.assertEqual(old.operation_id, current.operation_id)
        self.assertNotEqual(old.source_digest, current.source_digest)
        with self.assertRaisesRegex(attempts.AttemptGap, "unverified-observation"):
            attempts.read_attempt_observation(
                wire(self.examples["changed-source"]["observation"]), binding=old.identity,
                source_ref=old.source_ref, source_digest=old.source_digest, cutoff=CUTOFF)
        self.assertEqual(attempts.assess_attempt(current, cutoff=CUTOFF).action, "archive-receipt")

    def test_mapping_rejects_wrong_runs_issue_and_missing_generation(self):
        observed = self.decode("replacement-ready")
        for field, value in (("run", "another-run"), ("board_run", "another-mailbox"), ("issue", 5),
                             ("holder", "another-holder"), ("generation", 0)):
            with self.subTest(field=field), self.assertRaisesRegex(attempts.AttemptGap, "identity-mismatch"):
                self.decode("replacement-ready", binding=replace(observed.identity, **{field: value}))
        data = self.examples["replacement-ready"]["observation"]
        with self.assertRaisesRegex(attempts.AttemptGap, "missing-generation"):
            self.decode("replacement-ready", edits={"identity": {**data["identity"], "generation": None}},
                        pinned=False)

    def test_future_stale_and_unsupported_observations_are_gaps(self):
        for cutoff in ("2026-12-29T20:19:00Z", "2026-12-29T20:25:00Z"):
            with self.subTest(cutoff=cutoff), self.assertRaisesRegex(attempts.AttemptGap, "stale-observation"):
                self.decode("replacement-ready", cutoff=datetime.fromisoformat(cutoff))
        with self.assertRaisesRegex(attempts.AttemptGap, "unsupported-observation-version"):
            self.decode("replacement-ready", edits={"schema": 2}, pinned=False)
        raw = b'{"schema":1,"schema":1}'
        observed = self.decode("replacement-ready")
        with self.assertRaisesRegex(attempts.AttemptGap, "ambiguous-observation"):
            attempts.read_attempt_observation(raw, binding=observed.identity, source_ref=observed.source_ref,
                                              source_digest=digest(raw), cutoff=CUTOFF)

    def test_replayed_grant_cannot_recover_the_successor_again(self):
        initial = self.decode("replacement-ready")
        with self.assertRaisesRegex(attempts.AttemptGap, "grant-replay"):
            self.decode("late-predecessor", edits={"grant_operation": initial.operation_id}, pinned=False)

    def test_replayed_grant_and_receipt_cannot_cross_predecessor_custody(self):
        initial = self.decode("replacement-ready")
        for changed in ({"holder": "another-holder"}, {"generation": 0}):
            with self.subTest(changed=changed):
                identity = replace(initial.identity, **changed)
                data = self.examples["replacement-ready"]["observation"]
                edits = {"identity": {**data["identity"], **changed},
                         "operation_id": identity.recovery_operation()}
                with self.assertRaisesRegex(attempts.AttemptGap, "grant-replay"):
                    self.decode("replacement-ready", binding=identity, edits=edits, pinned=False)
                observed = self.decode("replacement-ready", binding=identity, pinned=False,
                                       edits={**edits, "grant_operation": identity.recovery_operation()})
                receipt = recovery.DeliveryReceipt(initial.operation_id, identity.attempt, confirmed=True)
                decision = attempts.assess_attempt(
                    observed, cutoff=CUTOFF, request=replace(self.request(observed), receipt=receipt))
                self.assertEqual((decision.action, decision.reason), ("hold", recovery.IDENTITY_MISMATCH))

    def test_newer_or_conflicting_read_holds_and_older_evidence_is_retained(self):
        observed = self.decode("replacement-ready")
        request = self.request(observed)
        for offset, state in ((0, recovery.State.LIVE), (1, recovery.State.LIVE),
                              (1, recovery.State.EXITED), (60, recovery.State.UNKNOWN)):
            with self.subTest(offset=offset, state=state):
                time = observed.observed_at + timedelta(seconds=offset)
                read = recovery.Observation(time.isoformat(), state)
                decision = attempts.assess_attempt(
                    observed, cutoff=CUTOFF, request=replace(request, observations=(read,)))
                self.assertEqual((decision.action, decision.reason), ("hold", "revalidate-observation"))
        earlier = observed.observed_at - timedelta(seconds=1)
        read = recovery.Observation(earlier.isoformat(), recovery.State.LIVE)
        decision = attempts.assess_attempt(
            observed, cutoff=CUTOFF, request=replace(request, observations=(read,)))
        self.assertEqual(decision.action, "replace")
        self.assertEqual(decision.recovery_decision.evidence["observations"], 2)

    def test_replacement_refuses_wrong_successor_run_and_admission_generation(self):
        initial = self.decode("replacement-ready")
        request = self.request(initial)
        wrong_run = replace(request, successor=replace(request.successor, run="other-run"))
        mismatch = replace(request, admission=replace(request.admission, generation=3))
        for bad, reason in ((wrong_run, recovery.CROSS_ASSIGNMENT), (mismatch, recovery.STALE_SUCCESSOR)):
            with self.subTest(reason=reason):
                decision = attempts.assess_attempt(initial, cutoff=CUTOFF, request=bad)
                self.assertEqual((decision.action, decision.reason), ("hold", reason))

    def test_late_predecessor_cannot_clear_review_and_own_progress_can(self):
        observed = self.decode("late-predecessor")
        spec = self.review(observed)
        execution = attempts.AttemptExecution(
            observed.identity, observed.head, "independent-monitor",
            datetime.fromisoformat("2026-12-29T20:17:00Z"), "fixture:successor-start",
            datetime.fromisoformat("2026-12-29T20:19:00Z"), "fixture:successor-progress")
        read = {"cutoff": CUTOFF, "trusted_verifiers": ("independent-monitor",)}
        late = replace(execution, identity=observed.predecessor)
        self.assertIsNone(review_attempt_evidence(spec, observed, execution=late, **read).met)
        self.assertIsNone(review_attempt_evidence(spec, observed, **read).met)
        self.assertIsNone(review_attempt_evidence(
            spec, observed, execution=execution, worker_actors=("independent-monitor",), **read).met)
        self.assertIsNone(review_attempt_evidence(
            spec, observed, execution=replace(execution, revision="a" * 40), **read).met)
        verified = review_attempt_evidence(spec, observed, execution=execution, **read)
        self.assertTrue(verified.met)
        self.assertEqual(verified.attempt, observed.identity.attempt)
        self.assertEqual(verified.source, execution.progress_ref)

    def test_reply_preserves_outcome_gap_and_expiry_establishes_a_miss(self):
        live = self.decode("live-reply")
        replied_facts = self.examples["live-reply"]["observation"]["facts"]
        replied = self.decode("live-reply", edits={"facts": {**replied_facts, "relay": "replied"}},
                              pinned=False)
        self.assertIsNone(review_attempt_evidence(self.review(live), replied, cutoff=CUTOFF).met)
        expired = self.decode("untaken-expiry")
        self.assertIs(review_attempt_evidence(self.review(expired), expired, cutoff=CUTOFF).met, False)

    def test_earlier_same_head_progress_cannot_erase_definite_failure(self):
        for name in ("pending-proof", "untaken-expiry"):
            with self.subTest(name=name):
                failed = replace(self.decode(name), head="a" * 40)
                spec = self.review(failed)
                execution = attempts.AttemptExecution(
                    failed.identity, failed.head, "independent-monitor",
                    failed.observed_at - timedelta(minutes=2), "fixture:start",
                    failed.observed_at - timedelta(minutes=1), "fixture:progress")
                read = {"cutoff": CUTOFF, "trusted_verifiers": ("independent-monitor",)}
                failure = review_attempt_evidence(spec, failed, execution=execution, **read)
                self.assertIs(failure.met, False)
                newer = replace(failed, observed_at=failed.observed_at + timedelta(seconds=20),
                                facts=replace(failed.facts, process="live", relay="taken"))
                stale = review_attempt_evidence(spec, newer, execution=execution, **read)
                self.assertIs(stale.met, True)
                finding, = reconcile_reviews([spec], [failure, stale], now=CUTOFF.isoformat())
                self.assertEqual(finding.state, "still-failing")

                executed_later = replace(execution, started_at=failed.observed_at + timedelta(seconds=1),
                                         progressed_at=failed.observed_at + timedelta(seconds=10))
                progress = review_attempt_evidence(spec, newer, execution=executed_later, **read)
                finding, = reconcile_reviews([spec], [failure, progress], now=CUTOFF.isoformat())
                self.assertEqual(finding.state, "verified")

                successor = self.decode("late-predecessor")
                successor = replace(successor, observed_at=newer.observed_at)
                own_progress = replace(execution, identity=successor.identity, revision=successor.head)
                linked = review_attempt_evidence(spec, successor, execution=own_progress, **read)
                finding, = reconcile_reviews([spec], [failure, linked], now=CUTOFF.isoformat())
                self.assertEqual(finding.state, "verified")

    def checkpoint(self, store, observed, *, sequence=1):
        previous = observed.identity.assignment()
        part = store.upload(previous, sequence, b"task evidence")
        return store.commit(previous, [part], base_revision="a" * 40, next_step="check result",
                            uploaded_at="2026-12-29T20:18:00Z", sequence=sequence)

    def restart(self, checkpoint_digest):
        sample = self.examples["replacement-ready"]["observation"]["facts"]
        return self.decode("replacement-ready", pinned=False, edits={
            "facts": {**sample, "board": "held", "receipt": "active",
                      "permission": "restart", "runtime": "restartable"},
            "checkpoint_digest": checkpoint_digest,
        })

    def test_checkpoint_exact_manifest_is_required_for_restart(self):
        observation = self.decode("replacement-ready")
        store = worker_checkpoint.CheckpointStore(self.root / "checkpoints")
        first = self.checkpoint(store, observation)
        restart = self.restart(first.manifest_digest)
        request = self.request(restart, checkpoint_store=store, restart=True)
        self.assertEqual(attempts.assess_attempt(restart, cutoff=CUTOFF, request=request).action, "restart")
        self.checkpoint(store, observation, sequence=2)
        stale = attempts.assess_attempt(restart, cutoff=CUTOFF, request=request)
        self.assertEqual((stale.action, stale.reason), ("hold", recovery.STALE_CHECKPOINT))

    def test_restart_and_replacement_race_share_one_durable_claim(self):
        replacement = self.decode("replacement-ready")
        store = worker_checkpoint.CheckpointStore(self.root / "checkpoints")
        restart = self.restart(self.checkpoint(store, replacement).manifest_digest)
        restart_request = self.request(restart, checkpoint_store=store, restart=True)
        replace_request = self.request(replacement)
        decisions = [
            attempts.assess_attempt(restart, cutoff=CUTOFF, request=restart_request),
            attempts.assess_attempt(replacement, cutoff=CUTOFF, request=replace_request),
        ]
        self.assertEqual([result.action for result in decisions], ["restart", "replace"])
        ledger_path = self.root / "ledger"
        barrier = threading.Barrier(2)

        def claim(assessment):
            controller = recovery.RecoveryLedger(ledger_path)
            barrier.wait(timeout=3)
            try:
                entry, first = controller.claim(assessment.recovery_decision)
                return "claimed" if first else "duplicate", entry
            except recovery.RecoveryRefused as exc:
                return exc.code, None

        with ThreadPoolExecutor(max_workers=2) as workers:
            outcomes = list(workers.map(claim, decisions))
        self.assertCountEqual([status for status, _ in outcomes], ["claimed", recovery.SECOND_EFFECT])
        winner = next(entry for _, entry in outcomes if entry)
        ledger = recovery.RecoveryLedger(ledger_path)
        self.assertEqual(ledger.reconcile(replacement.operation_id), winner)
        accepted = next(result.recovery_decision for result in decisions
                        if result.recovery_decision.outcome == winner["outcome"])
        self.assertEqual(ledger.claim(accepted), (winner, False))
        with self.assertRaisesRegex(recovery.RecoveryRefused, recovery.LATE_RESULT):
            ledger.record_result(replacement.operation_id, attempt=winner["authorized_attempt"],
                                 holder=winner["holder"], generation=winner["generation"] - 1,
                                 result_id="late-result")


if __name__ == "__main__":
    unittest.main()
