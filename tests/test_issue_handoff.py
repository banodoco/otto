"""SR-4: prepare an issue handoff.

Inventory and design rationale
------------------------------

Sources (durable evidence, consumed read-only):

* SR-1 (``otto/hosts/session_index.py``): resolve a board URL, run and task to
  the attempt the missing worker owned.
* SR-2 (``otto/hosts/worker_checkpoint.py``): the last complete checkpoint for
  that attempt -- base revision, evidence, receipts, next step and the archive
  reference digest the alias is derived from.

Design decisions:

* **Resolve, never guess.** An ambiguous selector is refused; no evidence is
  ``no-evidence``; a board outside the caller's scope is ``denied-access``.
* **An incomplete manifest is disclosed, not substituted.** A newer committed
  reference that SR-2 skipped is named, and the restored checkpoint's gaps are
  carried into ``Remaining``/``Gaps``.
* **The alias is checkable, and a stale one is refused.** ``resolve_alias``
  accepts an alias only when it still names the latest complete checkpoint of
  this attempt; an earlier one is ``stale-alias`` and an absent one is
  ``unknown-alias`` -- neither selects a substitute.
* **Shared surfaces are whitelisted and redacted.** Free text passes through
  SR-2's ``Redactor``; the fragment and the JSON carry identity, counts and
  digests, never a payload object, transcript or unpushed patch.
* **No write.** The module performs no send, claim, admission or stop, imports
  no network client, and emits no GitHub write or grant.

Focused checks: the happy path over a real SR-2 store and SR-1 index; a stale,
unknown and malformed alias; an ambiguous task; denied access; missing
evidence; a newer incomplete checkpoint disclosed rather than substituted;
replacement selection; redaction of a registered secret and a provider token;
batching several tasks into one fragment; and a source guard that the module
stays a pure renderer.
"""
import json
import tempfile
import unittest
from pathlib import Path

from otto.hosts import issue_handoff as handoff
from otto.hosts import session_index, worker_checkpoint


SECRET = "sr4-local-passphrase"
TOKEN = "ghp_" + "Z9y8X7w6V5u4T3s2R1q0"


def assignment(**overrides):
    values = {
        "attempt_id": "att-1",
        "run": "run-1",
        "task": "session-history-and-recovery/SR-4",
        "workspace": "/work/ws",
        "repo": "banodoco/otto",
        "issue": 426,
        "generation": 2,
        "holder": "holder-1",
        "host": "host-a",
    }
    values.update(overrides)
    return worker_checkpoint.Assignment(**values)


class HandoffCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="otto-sr4-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = worker_checkpoint.CheckpointStore(
            self.root / "checkpoints",
            redactor=worker_checkpoint.Redactor(secrets=(SECRET,)))

    def commit(self, target=None, *, sequence=None, next_step="finish SR-4",
               base_revision="abc1234", pushed=b"pushed", unpushed=b"local",
               evidence=("evidence/ref-1",), blobs=(b"evidence",), gaps=(),
               status="complete", uploaded_at="2026-12-19T00:00:00Z"):
        target = target or assignment()
        refs = [self.store.upload(target, 0, pushed, pushed=True),
                self.store.upload(target, 1, unpushed)]
        for offset, blob in enumerate(blobs):
            refs.append(self.store.upload(target, 2 + offset, blob, kind="evidence"))
        return self.store.commit(
            target, refs, base_revision=base_revision, next_step=next_step,
            uploaded_at=uploaded_at, evidence=evidence,
            gaps=gaps, status=status, sequence=sequence)

    def index(self):
        entries, load_errors = session_index.load_manifests(self.store.manifests)
        return session_index.build_index(entries, usage_errors=load_errors)

    def plan(self, **overrides):
        values = {"index": self.index(), "checkpoints": self.store,
                  "task": "session-history-and-recovery/SR-4"}
        values.update(overrides)
        return handoff.plan_handoff(**values)


class AliasTests(unittest.TestCase):
    def test_the_alias_is_a_deterministic_non_secret_name(self):
        self.assertEqual(handoff.checkpoint_alias(7), "C7")
        self.assertEqual(handoff.parse_alias("C7"), 7)

    def test_a_malformed_alias_is_refused(self):
        for bad in ("7", "C0", "c7", "C-1", "C7x"):
            with self.assertRaises(handoff.HandoffRefused) as caught:
                handoff.parse_alias(bad)
            self.assertEqual(caught.exception.code, handoff.INVALID_ALIAS)

    def test_a_sequence_must_be_a_positive_integer(self):
        for bad in (0, -1, True, "3"):
            with self.assertRaises(handoff.HandoffError):
                handoff.checkpoint_alias(bad)


class AccessTests(unittest.TestCase):
    def test_repo_coverage_and_issue_narrowing(self):
        access = handoff.Access(repos=("banodoco/otto",), issues=(426,))
        self.assertTrue(access.covers("banodoco/otto", 426))
        self.assertFalse(access.covers("banodoco/otto", 427))
        self.assertFalse(access.covers("other/repo", 426))

    def test_an_empty_repo_list_is_rejected(self):
        with self.assertRaises(handoff.HandoffError):
            handoff.Access(repos=())


class PlanTests(HandoffCase):
    def test_the_handoff_carries_the_revision_proof_and_alias(self):
        committed = self.commit()
        result = self.plan()
        self.assertTrue(result.found)
        self.assertEqual(result.alias, "C1")
        self.assertEqual(result.revision, "abc1234")
        self.assertEqual(result.digest, committed.digest)
        self.assertEqual(result.next_step, "finish SR-4")
        self.assertEqual(len(result.evidence), 1)
        self.assertEqual(result.state, "ready")

    def test_a_session_selector_still_resolves_the_board(self):
        self.commit()
        result = self.plan(task=None, run="run-1")
        self.assertTrue(result.found)
        self.assertEqual(result.issue, 426)

    def test_no_selector_is_a_malformed_request(self):
        with self.assertRaises(handoff.HandoffError):
            handoff.plan_handoff(self.index(), checkpoints=self.store)

    def test_no_evidence_refuses_rather_than_returning_an_empty_handoff(self):
        self.commit()
        with self.assertRaises(handoff.HandoffRefused) as caught:
            self.plan(task="does-not-exist")
        self.assertEqual(caught.exception.code, handoff.NO_EVIDENCE)

    def test_denied_access_refuses_a_board_outside_the_scope(self):
        self.commit()
        access = handoff.Access(repos=("other/repo",))
        with self.assertRaises(handoff.HandoffRefused) as caught:
            self.plan(access=access)
        self.assertEqual(caught.exception.code, handoff.DENIED_ACCESS)

    def test_a_permitted_board_is_handed_over(self):
        self.commit()
        access = handoff.Access(repos=("banodoco/otto",), issues=(426,))
        self.assertTrue(self.plan(access=access).found)

    def test_a_missing_store_refuses_rather_than_guessing(self):
        self.commit()
        with self.assertRaises(handoff.HandoffRefused) as caught:
            self.plan(checkpoints=None)
        self.assertEqual(caught.exception.code, handoff.MISSING_EVIDENCE)

    def test_an_ambiguous_task_is_refused(self):
        self.commit(assignment(attempt_id="att-a", task="proj/alpha", issue=500))
        self.commit(assignment(attempt_id="att-b", task="proj/beta", issue=500))
        with self.assertRaises(handoff.HandoffRefused) as caught:
            self.plan(task=None, run="run-1")
        self.assertEqual(caught.exception.code, handoff.AMBIGUOUS_TASK)

    def test_no_complete_checkpoint_is_refused(self):
        self.commit(gaps=("upload interrupted",), status="incomplete")
        with self.assertRaises(handoff.HandoffRefused) as caught:
            self.plan()
        self.assertEqual(caught.exception.code, handoff.NO_CHECKPOINT)

    def test_a_newer_incomplete_checkpoint_is_disclosed_not_substituted(self):
        self.commit(sequence=1)
        self.commit(sequence=2, gaps=("lost blob",))
        result = self.plan()
        self.assertEqual(result.alias, "C1")
        self.assertEqual(result.state, "incomplete")
        self.assertTrue(any("newer checkpoint C2 is incomplete" in gap
                            for gap in result.gaps))

    def test_the_uploaded_time_is_the_restored_checkpoint_not_a_skipped_one(self):
        self.commit(sequence=1, uploaded_at="2026-12-19T00:00:00Z")
        self.commit(sequence=2, uploaded_at="2026-12-19T09:59:59Z",
                    gaps=("lost blob",))
        result = self.plan()
        self.assertEqual(result.alias, "C1")
        self.assertEqual(result.uploaded_at, "2026-12-19T00:00:00Z")

    def test_the_latest_generation_is_selected_and_the_rest_superseded(self):
        self.commit(assignment(attempt_id="att-1", generation=1))
        self.commit(assignment(attempt_id="att-2", generation=3))
        result = self.plan()
        self.assertEqual(result.attempt_id, "att-2")
        self.assertEqual(result.superseded, ("att-1",))


class AliasResolutionTests(HandoffCase):
    def test_a_current_alias_resolves_to_its_checkpoint(self):
        self.commit(sequence=1)
        self.commit(sequence=2)
        committed = handoff.resolve_alias(self.store, "att-1", "C2")
        self.assertEqual(committed.sequence, 2)

    def test_a_superseded_alias_is_stale(self):
        self.commit(sequence=1)
        self.commit(sequence=2)
        with self.assertRaises(handoff.HandoffRefused) as caught:
            handoff.resolve_alias(self.store, "att-1", "C1")
        self.assertEqual(caught.exception.code, handoff.STALE_ALIAS)

    def test_an_absent_alias_is_unknown(self):
        self.commit(sequence=1)
        with self.assertRaises(handoff.HandoffRefused) as caught:
            handoff.resolve_alias(self.store, "att-1", "C9")
        self.assertEqual(caught.exception.code, handoff.UNKNOWN_ALIAS)

    def test_plan_refuses_a_stale_alias(self):
        self.commit(sequence=1)
        self.commit(sequence=2)
        with self.assertRaises(handoff.HandoffRefused) as caught:
            self.plan(alias="C1")
        self.assertEqual(caught.exception.code, handoff.STALE_ALIAS)

    def test_plan_accepts_the_current_alias(self):
        self.commit(sequence=1)
        self.commit(sequence=2)
        self.assertEqual(self.plan(alias="C2").alias, "C2")


class RenderTests(HandoffCase):
    def test_the_fragment_has_the_three_status_sections(self):
        self.commit()
        text = handoff.render_handoff(self.plan())
        self.assertIn("**session-history-and-recovery/SR-4 · attempt 2 · ready**", text)
        self.assertIn("**Verified**", text)
        self.assertIn("**Remaining**", text)
        self.assertIn("**Continue**", text)
        self.assertIn("checkpoint C1", text)

    def test_a_registered_secret_and_a_token_are_redacted(self):
        self.commit(next_step=f"use {SECRET}", evidence=(TOKEN,))
        result = self.plan()
        text = handoff.render_handoff(result)
        self.assertNotIn(SECRET, text)
        self.assertNotIn(TOKEN, text)
        self.assertIn(worker_checkpoint.REDACTED, text)

    def test_the_json_surface_never_carries_a_payload_object(self):
        self.commit(unpushed=b"private-diff", next_step=f"use {SECRET}")
        blob = json.dumps(self.plan().to_dict())
        self.assertNotIn("private-diff", blob)
        self.assertNotIn(SECRET, blob)
        self.assertIn("digest", blob)

    def test_several_tasks_batch_into_one_fragment(self):
        self.commit(assignment(attempt_id="att-1", task="proj/alpha"))
        self.commit(assignment(attempt_id="att-2", task="proj/beta"))
        first = self.plan(task="proj/alpha")
        second = self.plan(task="proj/beta")
        text = handoff.render_handoffs([first, second])
        self.assertIn("2 task(s)", text)
        self.assertIn("2 ready, 0 incomplete", text)
        self.assertIn("proj/alpha", text)
        self.assertIn("proj/beta", text)

    def test_a_mixed_batch_counts_ready_and_incomplete_separately(self):
        self.commit(assignment(attempt_id="att-1", task="proj/alpha"))
        self.commit(assignment(attempt_id="att-2", task="proj/beta"), sequence=1)
        self.commit(assignment(attempt_id="att-2", task="proj/beta"), sequence=2,
                    gaps=("lost blob",))
        ready = self.plan(task="proj/alpha")
        incomplete = self.plan(task="proj/beta")
        self.assertEqual(ready.state, "ready")
        self.assertEqual(incomplete.state, "incomplete")
        text = handoff.render_handoffs([ready, incomplete])
        self.assertIn("2 task(s)", text)
        self.assertIn("1 ready, 1 incomplete", text)

    def test_batching_needs_at_least_one_handoff(self):
        with self.assertRaises(handoff.HandoffError):
            handoff.render_handoffs([])


class PurityTests(unittest.TestCase):
    def test_the_module_is_a_pure_renderer_with_no_write_path(self):
        source = Path(handoff.__file__).read_text(encoding="utf-8")
        for forbidden in ("subprocess", "requests", "urllib", "socket",
                          "http.client", "gh api", "octokit"):
            self.assertNotIn(forbidden, source,
                             f"SR-4 must not reach the network: {forbidden}")


if __name__ == "__main__":
    unittest.main()
