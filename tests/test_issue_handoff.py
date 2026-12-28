"""SR-4: render an issue handoff from durable evidence.

Inventory and design rationale
------------------------------

Sources (durable evidence, consumed read-only):

* The committed archive manifests SR-2 (``otto/hosts/worker_checkpoint.py``)
  writes under ``manifests/<attempt_id>/``: base revision, next step, evidence
  references, ranges with digests and explicit gaps.  The manifest is published
  after its referenced objects, so a committed reference is the durable
  evidence and its object check proves it is still complete.
* The manifest shape SR-1 (``otto/hosts/session_index.py``) consumes, shared
  here so a board URL, run and task resolve to the same files.
* The informational ``STATUS`` message type (``otto/boards.py``): the rendered
  fragment is the body the existing writer sends.

Design decisions exercised below:

* A lookup selects the latest *complete* reference for the authorized board,
  run and task; a newer incomplete reference never masks an earlier complete
  one.
* Refusals are results: a stale alias, an ambiguous task, denied access and
  missing evidence each return a refused handoff naming the reason, and never a
  substitute checkpoint.
* Access is checked before evidence and a copied URL confers no access.
* Free text is redacted before rendering, and the handoff carries identity,
  counts and digests only -- never payload bytes, prompts or receipts.
* Rendering batches into bounded fragments for the STATUS writer and emits no
  GitHub write and no grant.

Focused checks: happy-path handoff from a complete manifest; refusal on a stale
alias, ambiguous task, denied access and missing evidence; redaction; batching;
and that no GitHub write or grant is emitted.
"""
import json
import tempfile
import unittest
from pathlib import Path

from otto.hosts import issue_handoff, worker_checkpoint


BOARD = "owner/repo#426"
OTHER_BOARD = "owner/other#1"
RUN = "run-1"
TASK = "sr4/T-1"
REVISION = "abc1234"
SECRET = "local-handoff-passphrase"
TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0"


def assignment(**overrides):
    values = {
        "attempt_id": "att-1",
        "run": RUN,
        "task": TASK,
        "workspace": "/work/ws",
        "repo": "owner/repo",
        "issue": 426,
        "generation": 1,
        "holder": "holder-1",
        "host": "host-a",
        "holder_binding": "binding-a",
    }
    values.update(overrides)
    return worker_checkpoint.Assignment(**values)


class HandoffCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sr4-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.redactor = worker_checkpoint.Redactor(secrets=(SECRET,))

    def store(self):
        return worker_checkpoint.CheckpointStore(self.root, redactor=self.redactor)

    def commit(self, store, target, *, sequence=None, base_revision=REVISION,
               next_step="finish the last step", evidence=("proof-1",),
               gaps=(), status="complete", receipts=()):
        refs = [
            store.upload(target, 0, b"already-on-the-remote", pushed=True),
            store.upload(target, 1, b"only-copy-local-diff"),
            store.upload(target, 2, b"EVIDENCE-BLOB", kind="evidence"),
        ]
        return store.commit(
            target, refs, base_revision=base_revision, next_step=next_step,
            uploaded_at="2026-12-18T00:00:00Z", evidence=list(evidence),
            receipts=list(receipts), gaps=list(gaps), status=status,
            sequence=sequence)

    def request(self, **overrides):
        values = {"board": BOARD, "run": RUN, "task": TASK}
        values.update(overrides)
        return issue_handoff.HandoffRequest(**values)

    def resolve(self, request=None, *, access=("owner/repo#426",)):
        return issue_handoff.resolve_handoff(
            self.root, request or self.request(), access=access,
            redactor=self.redactor)

    def snapshot(self):
        return sorted((str(path.relative_to(self.root)), path.stat().st_size,
                       path.stat().st_mtime_ns)
                      for path in self.root.rglob("*") if path.is_file())


class HappyPathTests(HandoffCase):
    def test_resolves_latest_complete_manifest(self):
        store = self.store()
        self.commit(store, assignment(), sequence=1, base_revision="first000")
        self.commit(store, assignment(), sequence=2, base_revision=REVISION,
                    next_step="write the SR-4 receipt")
        handoff = self.resolve()
        self.assertTrue(handoff.found)
        self.assertFalse(handoff.refused)
        self.assertEqual(handoff.attempt_id, "att-1")
        self.assertEqual(handoff.task, TASK)
        self.assertEqual(handoff.run, RUN)
        self.assertEqual(handoff.sequence, 2)
        self.assertEqual(handoff.revision, REVISION)
        self.assertEqual(handoff.unfinished_step, "write the SR-4 receipt")
        self.assertEqual(handoff.alias, "otto-checkpoint-att-1-2")
        self.assertEqual(handoff.proof, ("proof-1",))

    def test_newer_incomplete_reference_does_not_mask_complete_one(self):
        store = self.store()
        self.commit(store, assignment(), sequence=1, base_revision=REVISION)
        self.commit(store, assignment(), sequence=2, base_revision="gapped0",
                    gaps=["archive/part-2 missing"])
        handoff = self.resolve()
        self.assertTrue(handoff.found)
        self.assertEqual(handoff.sequence, 1)
        self.assertEqual(handoff.revision, REVISION)

    def test_a_newer_generation_outranks_a_higher_local_sequence(self):
        # sequence is attempt-local: an older custody attempt with a higher
        # local sequence must not outrank its newer generation.
        store = self.store()
        self.commit(store, assignment(attempt_id="att-old", generation=1),
                    sequence=5, base_revision="old00000")
        self.commit(store, assignment(attempt_id="att-new", generation=2),
                    sequence=1, base_revision=REVISION)
        handoff = self.resolve()
        self.assertTrue(handoff.found)
        self.assertEqual(handoff.generation, 2)
        self.assertEqual(handoff.attempt_id, "att-new")
        self.assertEqual(handoff.revision, REVISION)

    def test_repo_wide_access_is_honored(self):
        store = self.store()
        self.commit(store, assignment())
        handoff = self.resolve(access=("owner/repo",))
        self.assertTrue(handoff.found)

    def test_resolution_writes_nothing(self):
        store = self.store()
        self.commit(store, assignment())
        before = self.snapshot()
        handoff = self.resolve()
        self.assertTrue(handoff.found)
        self.assertEqual(before, self.snapshot())


class RefusalTests(HandoffCase):
    def test_stale_alias_is_refused_and_no_substitute_chosen(self):
        store = self.store()
        first = self.commit(store, assignment(), sequence=1, base_revision=REVISION)
        self.commit(store, assignment(attempt_id="att-2"), sequence=2,
                    base_revision="newer000")
        # The pinned checkpoint's object is gone: the alias is stale.
        (self.root / "objects" / first.ranges[1].sha256).unlink()
        handoff = self.resolve(self.request(alias="otto-checkpoint-att-1-1"))
        self.assertFalse(handoff.found)
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.STALE_ALIAS))
        rendered = issue_handoff.render_handoff(handoff)
        self.assertNotIn("otto-checkpoint-att-2-2", rendered)
        self.assertIsNone(handoff.alias)

    def test_alias_with_no_committed_reference_is_refused(self):
        store = self.store()
        self.commit(store, assignment(), sequence=1)
        handoff = self.resolve(self.request(alias="otto-checkpoint-att-9-4"))
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.STALE_ALIAS))

    def test_valid_alias_resolves_its_own_checkpoint(self):
        store = self.store()
        self.commit(store, assignment(), sequence=1, base_revision=REVISION)
        handoff = self.resolve(self.request(alias="otto-checkpoint-att-1-1"))
        self.assertTrue(handoff.found)
        self.assertEqual(handoff.sequence, 1)

    def test_malformed_alias_is_a_request_error(self):
        with self.assertRaises(issue_handoff.HandoffError):
            self.resolve(self.request(alias="checkpoint-1"))

    def test_ambiguous_task_prefix_is_refused(self):
        store = self.store()
        self.commit(store, assignment(task="sr4/T-1"))
        self.commit(store, assignment(attempt_id="att-2", task="sr4/T-2"),
                    base_revision="other000")
        handoff = self.resolve(self.request(task="sr4/T"))
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.AMBIGUOUS_TASK))
        self.assertIsNone(handoff.attempt_id)

    def test_several_tasks_without_a_task_selector_is_ambiguous(self):
        store = self.store()
        self.commit(store, assignment(task="sr4/T-1"))
        self.commit(store, assignment(attempt_id="att-2", task="sr4/T-2"),
                    base_revision="other000")
        handoff = self.resolve(self.request(task=None))
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.AMBIGUOUS_TASK))

    def test_unique_task_prefix_resolves(self):
        store = self.store()
        self.commit(store, assignment(task="sr4/T-1"))
        handoff = self.resolve(self.request(task="sr4/T"))
        self.assertTrue(handoff.found)

    def test_denied_access_is_refused_without_disclosure(self):
        store = self.store()
        self.commit(store, assignment())
        handoff = self.resolve(access=("owner/other#1",))
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.DENIED_ACCESS))
        self.assertIsNone(handoff.attempt_id)
        self.assertIsNone(handoff.revision)
        self.assertNotIn("att-1", json.dumps(handoff.to_dict()))

    def test_denied_access_hides_a_missing_store_too(self):
        handoff = self.resolve(access=(OTHER_BOARD,))
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.DENIED_ACCESS))

    def test_malformed_access_entry_is_a_request_error(self):
        with self.assertRaises(issue_handoff.HandoffError):
            self.resolve(access=("owner/repo#not-a-number",))

    def test_missing_evidence_when_no_reference_exists(self):
        self.store()
        handoff = self.resolve()
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.MISSING_EVIDENCE))

    def test_missing_evidence_when_only_a_gapped_reference_exists(self):
        store = self.store()
        self.commit(store, assignment(), gaps=["archive/part-1 missing"])
        handoff = self.resolve()
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.MISSING_EVIDENCE))
        self.assertIsNone(handoff.alias)

    def test_missing_evidence_when_an_object_vanished(self):
        store = self.store()
        checkpoint = self.commit(store, assignment())
        (self.root / "objects" / checkpoint.ranges[0].sha256).unlink()
        handoff = self.resolve()
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.MISSING_EVIDENCE))

    def test_unreadable_reference_makes_the_history_unknown(self):
        store = self.store()
        self.commit(store, assignment())
        (self.root / "manifests" / "att-1").mkdir(exist_ok=True)
        (self.root / "manifests" / "att-1" / "1-9.json").write_text("{not json",
                                                                   encoding="utf-8")
        handoff = self.resolve()
        self.assertTrue(handoff.refused)
        self.assertTrue(handoff.reason.startswith(issue_handoff.MISSING_EVIDENCE))

    def test_an_unreadable_manifest_for_another_board_does_not_refuse_this_one(self):
        store = self.store()
        self.commit(store, assignment())
        other = self.root / "manifests" / "att-other"
        other.mkdir(parents=True, exist_ok=True)
        (other / "1-1.json").write_text("{not json", encoding="utf-8")
        handoff = self.resolve()
        self.assertTrue(handoff.found)
        self.assertFalse(handoff.refused)
        text = json.dumps(handoff.to_dict()) + issue_handoff.render_handoff(handoff)
        self.assertNotIn("att-other", text)

    def test_a_secret_in_a_scoped_read_error_is_redacted(self):
        store = self.store()
        self.commit(store, assignment())
        bad = self.root / "manifests" / "att-1" / f"1-{SECRET}.json"
        bad.write_text("{not json", encoding="utf-8")
        handoff = self.resolve()
        self.assertTrue(handoff.refused)
        self.assertNotIn(SECRET, handoff.reason)
        self.assertNotIn(SECRET, issue_handoff.render_handoff(handoff))
        self.assertIn(worker_checkpoint.REDACTED, handoff.reason)

    def test_a_non_request_is_a_caller_error(self):
        with self.assertRaises(issue_handoff.HandoffError):
            issue_handoff.resolve_handoff(self.root, "board", access=())


class PrivacyTests(HandoffCase):
    def test_secrets_and_tokens_are_redacted_in_the_handoff(self):
        store = self.store()
        self.commit(
            store, assignment(),
            next_step=f"redeploy with {TOKEN} and {SECRET}",
            evidence=(f"proof at {SECRET}", "plain-proof"))
        handoff = self.resolve()
        self.assertTrue(handoff.found)
        rendered = issue_handoff.render_handoff(handoff)
        payload = json.dumps(handoff.to_dict())
        for surface in (rendered, payload, handoff.unfinished_step):
            self.assertNotIn(SECRET, surface)
            self.assertNotIn(TOKEN, surface)
            self.assertIn(worker_checkpoint.REDACTED, surface)
        self.assertIn("plain-proof", rendered)

    def test_handoff_carries_no_payload_or_receipt_fields(self):
        store = self.store()
        self.commit(store, assignment(), receipts=("inv-secret-1",))
        payload = self.resolve().to_dict()
        for key in ("grant", "access", "token", "receipts", "invocations",
                    "payload", "patch"):
            self.assertNotIn(key, payload)
        self.assertNotIn("inv-secret-1", json.dumps(payload))
        self.assertNotIn("only-copy-local-diff", json.dumps(payload))


class BatchingTests(HandoffCase):
    def three_handoffs(self):
        store = self.store()
        for index, task in enumerate(("sr4/T-1", "sr4/T-2", "sr4/T-3"), start=1):
            self.commit(store, assignment(attempt_id=f"att-{index}", task=task),
                        base_revision=f"rev{index}000")
        requests = [self.request(task=task)
                    for task in ("sr4/T-1", "sr4/T-2", "sr4/T-3")]
        return issue_handoff.resolve_handoffs(self.root, requests,
                                             access=("owner/repo#426",),
                                             redactor=self.redactor)

    def test_batching_respects_the_budget_and_drops_nothing(self):
        handoffs = self.three_handoffs()
        fragments = issue_handoff.batch_fragments(handoffs, max_chars=320)
        self.assertGreater(len(fragments), 1)
        for fragment in fragments:
            self.assertLessEqual(len(fragment), 320)
        joined = "\n\n".join(fragments)
        for task in ("sr4/T-1", "sr4/T-2", "sr4/T-3"):
            self.assertEqual(joined.count(task), 1)

    def test_a_single_over_long_block_is_split_not_truncated(self):
        handoffs = self.three_handoffs()[:1]
        whole = issue_handoff.render_handoff(handoffs[0])
        fragments = issue_handoff.batch_fragments(handoffs, max_chars=80)
        self.assertGreater(len(fragments), 1)
        for fragment in fragments:
            self.assertLessEqual(len(fragment), 80)
        joined = "".join(fragments)
        self.assertEqual("".join(joined.split()), "".join(whole.split()))
        self.assertIn("**Continue**", joined)
        self.assertIn("otto-checkpoint-att-1-1", joined)

    def test_header_is_applied_to_every_fragment(self):
        handoffs = self.three_handoffs()
        fragments = issue_handoff.batch_fragments(
            handoffs, max_chars=320, header="SR-4 check-in")
        for fragment in fragments:
            self.assertTrue(fragment.startswith("SR-4 check-in\n\n"))

    def test_render_fragment_is_the_whole_batch(self):
        handoffs = self.three_handoffs()
        body = issue_handoff.render_fragment(handoffs)
        self.assertIn("sr4/T-1", body)
        self.assertIn("sr4/T-3", body)

    def test_invalid_budget_is_a_caller_error(self):
        with self.assertRaises(issue_handoff.HandoffError):
            issue_handoff.batch_fragments((), max_chars=0)


class StatusFragmentTests(HandoffCase):
    def test_fragment_matches_the_status_message_type(self):
        store = self.store()
        self.commit(store, assignment())
        handoffs = (self.resolve(),)
        message = issue_handoff.status_message(handoffs)
        self.assertEqual(message["type"], "STATUS")
        self.assertIn("STATUS", message["type"])
        self.assertEqual(message["type"], issue_handoff.MESSAGE_TYPE)
        body = message["bodies"][0]
        self.assertIn("**Verified**", body)
        self.assertIn("**Remaining**", body)
        self.assertIn("**Continue**", body)

    def test_refused_handoff_renders_a_refusal_not_a_checkpoint(self):
        store = self.store()
        self.commit(store, assignment(), gaps=["archive/part-1 missing"])
        body = issue_handoff.render_fragment((self.resolve(),))
        self.assertIn("handoff refused", body)
        self.assertNotIn("**Continue**", body)


class NoWriteTests(HandoffCase):
    def test_module_exposes_no_write_or_grant_surface(self):
        for name in ("post", "post_message", "grant", "write", "assign", "label"):
            self.assertFalse(hasattr(issue_handoff, name),
                             f"issue_handoff must not expose {name!r}")

    def test_no_github_transport_is_touched(self):
        from otto.packs.boards.boards import boards as boards
        import otto.gh as gh

        def explode(*args, **kwargs):  # pragma: no cover - failure path
            raise AssertionError("the handoff must emit no GitHub write")

        store = self.store()
        self.commit(store, assignment())
        original_gh, original_post = gh._run, boards.post_message
        gh._run, boards.post_message = explode, explode
        try:
            handoffs = issue_handoff.resolve_handoffs(
                self.root, [self.request()], access=("owner/repo#426",),
                redactor=self.redactor)
            message = issue_handoff.status_message(handoffs)
        finally:
            gh._run, boards.post_message = original_gh, original_post
        self.assertTrue(handoffs[0].found)
        self.assertEqual(message["type"], "STATUS")

    def test_status_message_grants_nothing(self):
        store = self.store()
        self.commit(store, assignment())
        message = issue_handoff.status_message((self.resolve(),))
        self.assertEqual(sorted(message), ["bodies", "schema", "type"])
        self.assertNotIn("grant", json.dumps(message))
        self.assertNotIn("https://", json.dumps(message))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
