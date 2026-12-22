"""SR-2: persist complete worker checkpoints.

Inventory and design rationale
------------------------------

Sources (durable evidence, consumed read-only):

* The versioned archive manifest in
  ``dev/releases/managed-workers/dispatch.md`` ("Archive": checksums, stream
  ranges, upload time, last verified manifest and explicit gaps; the manifest
  is published after its referenced objects).
* SR-1 (``otto/hosts/session_index.py``) consumes the same manifest shape, so a
  committed checkpoint rebuilds the task index unchanged.
* The private HB-5 invocation IDs (``otto/usage.py``) named in ``receipts``.

Design decisions:

* Objects (patch hunks and evidence blobs) are written to a content-addressed
  store *before* the archive reference that names them.  Object writes and the
  reference write are atomic (temp file plus rename), so a kill leaves either
  the previous state or the new one, never a partial file.
* The archive reference is the commit point.  While only objects exist nothing
  is restorable, even though every byte is already on disk.
* Uploads carry an explicit ``sequence`` and may arrive in any order;
  ``commit`` orders them, rejects duplicates and refuses a range whose object
  is missing or whose bytes no longer hash to the declared digest.
* ``restore`` returns the highest-sequence *complete* reference only, skipping
  a newer incomplete one and refusing when any reference is unreadable or
  belongs to another assignment.
* Only the unpushed patch is replayed; a pushed patch is reported in
  ``pushed`` and left to git.  Payload objects are never copied into a shared
  surface, and the next step and evidence are redacted before they reach
  metrics, an issue link or a shared export.

Focused checks: kill during a checkpoint; kill before the matching archive
reference is committed; reordered uploads; restore yields only complete data
and the unpushed patch; a synthetic secret stays out of metrics, issue links
and shared exports.
"""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from otto.hosts import session_index, worker_checkpoint


TOKEN_SECRET = "ghp_" + "A1b2C3d4E5f6G7h8I9j0"
LITERAL_SECRET = "local-checkpoint-passphrase"
PUSHED_HUNK = b"already-on-the-remote"
UNPUSHED_HUNK = b"only-copy-local-diff"
EVIDENCE = b"EVIDENCE-BLOB"


def assignment(**overrides):
    values = {
        "attempt_id": "att-1",
        "run": "run-1",
        "task": "proj/T-1",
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


class StoreCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-sr2-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.redactor = worker_checkpoint.Redactor(secrets=(LITERAL_SECRET,))

    def store(self, **kwargs):
        kwargs.setdefault("redactor", self.redactor)
        return worker_checkpoint.CheckpointStore(self.root, **kwargs)

    def upload_three(self, store, target, *, pushed=PUSHED_HUNK,
                     unpushed=UNPUSHED_HUNK, evidence=EVIDENCE):
        return [
            store.upload(target, 0, pushed, pushed=True),
            store.upload(target, 1, unpushed),
            store.upload(target, 2, evidence, kind="evidence"),
        ]

    def commit(self, store, target=None, refs=None, **overrides):
        target = target or assignment()
        refs = self.upload_three(store, target) if refs is None else refs
        values = {
            "base_revision": "abc123",
            "next_step": "finish the last step",
            "uploaded_at": "2026-12-18T00:00:00Z",
            "receipts": ["inv-1"],
        }
        values.update(overrides)
        return store.commit(target, refs, **values)

    def objects_on_disk(self):
        return sorted(path.name for path in (self.root / "objects").glob("*")
                      if not path.name.startswith(".tmp-"))


class ObjectStoreTests(StoreCase):
    def test_identical_retry_writes_one_object(self):
        store = self.store()
        first = store.upload(assignment(), 0, b"same")
        second = store.upload(assignment(), 0, b"same")
        self.assertEqual(first, second)
        self.assertEqual(self.objects_on_disk(), [first.sha256])

    def test_rejects_malformed_range(self):
        store = self.store()
        with self.assertRaises(worker_checkpoint.CheckpointError):
            store.upload(assignment(), -1, b"x")
        with self.assertRaises(worker_checkpoint.CheckpointError):
            store.upload(assignment(), 0, b"x", kind="transcript")
        with self.assertRaises(worker_checkpoint.CheckpointError):
            store.upload(assignment(), 0, "not-bytes")

    def test_stray_temp_file_from_a_kill_is_not_an_object(self):
        store = self.store()
        (self.root / "objects").mkdir(parents=True, exist_ok=True)
        (self.root / "objects" / ".tmp-killed-mid-write").write_bytes(b"partial")
        self.assertEqual(store.references("att-1"), ())
        self.assertFalse(store.restore("att-1").found)
        # The same range can still be written afterwards and committed.
        self.commit(store)
        self.assertTrue(store.restore("att-1").found)

    def test_truncated_object_is_refused_at_commit(self):
        store = self.store()
        ref = store.upload(assignment(), 0, b"complete-bytes")
        (self.root / "objects" / ref.sha256).write_bytes(b"complete")
        with self.assertRaises(worker_checkpoint.CheckpointError):
            store.commit(assignment(), [ref], base_revision="abc123",
                         next_step="next", uploaded_at="t1")
        self.assertEqual(store.references("att-1"), ())

    def test_declared_length_must_match_the_object(self):
        store = self.store()
        ref = store.upload(assignment(), 0, b"complete-bytes")
        wrong = worker_checkpoint.RangeRef(sequence=0, kind="patch",
                                           sha256=ref.sha256, length=999)
        with self.assertRaises(worker_checkpoint.CheckpointError):
            store.commit(assignment(), [wrong], base_revision="abc123",
                         next_step="next", uploaded_at="t1")
        self.assertEqual(store.references("att-1"), ())


class CommitTests(StoreCase):
    def test_objects_alone_are_not_restorable(self):
        # Kill before the matching archive reference is committed: every object
        # is on disk, but nothing names them yet.
        first = self.store()
        target = assignment()
        refs = self.upload_three(first, target)
        self.assertEqual(len(self.objects_on_disk()), 3)

        restarted = self.store()
        self.assertEqual(restarted.references("att-1"), ())
        self.assertFalse(restarted.restore("att-1").found)
        self.assertEqual(restarted.restore("att-1").ranges, ())

        restarted.commit(target, refs, base_revision="abc123",
                         next_step="finish", uploaded_at="t1", receipts=["inv-1"])
        self.assertTrue(restarted.restore("att-1").found)

    def test_commit_verifies_every_object(self):
        store = self.store()
        missing = worker_checkpoint.RangeRef(sequence=0, kind="patch",
                                             sha256="0" * 64, length=4)
        with self.assertRaises(worker_checkpoint.CheckpointError):
            store.commit(assignment(), [missing], base_revision="abc123",
                         next_step="next", uploaded_at="t1")
        self.assertEqual(store.references("att-1"), ())

    def test_reordered_uploads_commit_in_sequence(self):
        store = self.store()
        target = assignment()
        # Arrive out of order: evidence, then the unpushed hunk, then pushed.
        refs = [
            store.upload(target, 2, EVIDENCE, kind="evidence"),
            store.upload(target, 1, UNPUSHED_HUNK),
            store.upload(target, 0, PUSHED_HUNK, pushed=True),
        ]
        checkpoint = store.commit(target, refs, base_revision="abc123",
                                  next_step="finish", uploaded_at="t1")
        self.assertEqual([ref.sequence for ref in checkpoint.ranges], [0, 1, 2])
        restored = store.restore("att-1")
        self.assertEqual([item.sequence for item in restored.ranges], [0, 1, 2])
        self.assertEqual([item.data for item in restored.ranges],
                         [PUSHED_HUNK, UNPUSHED_HUNK, EVIDENCE])

    def test_duplicate_sequence_refused(self):
        store = self.store()
        ref = store.upload(assignment(), 0, b"x")
        with self.assertRaises(worker_checkpoint.CheckpointError):
            store.commit(assignment(), [ref, ref], base_revision="abc123",
                         next_step="next", uploaded_at="t1")

    def test_committed_reference_rebuilds_the_sr1_index(self):
        store = self.store()
        self.commit(store)
        entries, errors = session_index.load_manifests(store.manifests)
        self.assertEqual(errors, [])
        index = session_index.build_index(entries)
        attempt = index.attempt_for_invocation("inv-1")
        self.assertIsNotNone(attempt)
        self.assertEqual(attempt.attempt_id, "att-1")
        self.assertEqual([ref.sequence for ref in attempt.archive_refs], [1])
        history = session_index.resolve_history(index, run="run-1", task="proj/T-1")
        self.assertTrue(history.found)


class InterruptionTests(StoreCase):
    def test_kill_during_checkpoint_restores_only_the_previous_complete_one(self):
        first = self.store()
        target = assignment()
        self.commit(first)

        # A second checkpoint is interrupted after one object is uploaded.
        first.upload(target, 0, b"PARTIAL-NEW-CHECKPOINT", pushed=True)

        restarted = self.store()
        restored = restarted.restore("att-1")
        self.assertTrue(restored.found)
        self.assertEqual(restored.sequence, 1)
        self.assertEqual(restored.unpushed_patch, UNPUSHED_HUNK)
        self.assertEqual([item.data for item in restored.ranges],
                         [PUSHED_HUNK, UNPUSHED_HUNK, EVIDENCE])
        self.assertEqual(len(restarted.references("att-1")), 1)

    def test_resume_after_a_kill_commits_the_complete_checkpoint(self):
        first = self.store()
        target = assignment()
        ref0 = first.upload(target, 0, PUSHED_HUNK, pushed=True)

        restarted = self.store()
        refs = [restarted.upload(target, 0, PUSHED_HUNK, pushed=True),
                restarted.upload(target, 1, UNPUSHED_HUNK),
                restarted.upload(target, 2, EVIDENCE, kind="evidence")]
        self.assertEqual(refs[0], ref0)
        restarted.commit(target, refs, base_revision="abc123",
                         next_step="finish", uploaded_at="t1")
        self.assertTrue(restarted.restore("att-1").found)

    def test_objects_survive_a_real_process_death(self):
        # The writer process exits (killed) after uploading one object and
        # before it commits the reference.  A fresh process sees the object on
        # disk but no checkpoint.
        script = (
            "import sys\n"
            "from otto.hosts import worker_checkpoint as wc\n"
            "store = wc.CheckpointStore(sys.argv[1])\n"
            "target = wc.Assignment(attempt_id='att-1', run='run-1',"
            " task='proj/T-1')\n"
            "store.upload(target, 0, b'already-on-the-remote', pushed=True)\n")
        completed = subprocess.run(
            [sys.executable, "-c", script, str(self.root)], check=True,
            cwd=str(Path(__file__).resolve().parents[1]))
        self.assertEqual(completed.returncode, 0)
        self.assertEqual(self.objects_on_disk(), [
            hashlib.sha256(b"already-on-the-remote").hexdigest()])

        restarted = self.store()
        restored = restarted.restore("att-1")
        self.assertFalse(restored.found)
        self.assertEqual(restored.ranges, ())
        restarted.commit(assignment(), [
            restarted.upload(assignment(), 0, PUSHED_HUNK, pushed=True),
            restarted.upload(assignment(), 1, UNPUSHED_HUNK)], base_revision="abc123",
            next_step="finish", uploaded_at="t1")
        self.assertTrue(restarted.restore("att-1").found)


class RestoreTests(StoreCase):
    def test_restore_yields_complete_data_and_the_unpushed_patch(self):
        store = self.store()
        self.commit(store)
        restored = store.restore("att-1")
        self.assertTrue(restored.found)
        self.assertTrue(restored.complete)
        self.assertEqual(restored.base_revision, "abc123")
        self.assertEqual(restored.next_step, "finish the last step")
        self.assertEqual(restored.unpushed_patch, UNPUSHED_HUNK)
        self.assertEqual(restored.pushed, (0,))
        self.assertEqual(restored.receipts, ("inv-1",))
        # The pushed hunk is still complete restored data...
        self.assertIn(PUSHED_HUNK, [item.data for item in restored.ranges])
        # ...but it is not replayed as an unpushed patch.
        self.assertNotIn(PUSHED_HUNK, restored.unpushed_patch)

    def test_restore_returns_last_complete_and_skips_a_newer_gap(self):
        store = self.store()
        self.commit(store)
        refs = self.upload_three(store, assignment(), unpushed=b"SECOND-HUNK")
        store.commit(assignment(), refs, base_revision="def456", next_step="later",
                     uploaded_at="t2", receipts=["inv-2"],
                     gaps=("child jsonl missing",))
        references = store.references("att-1")
        self.assertEqual([item.sequence for item in references], [1, 2])
        self.assertFalse(references[1].complete)
        restored = store.restore("att-1")
        self.assertEqual(restored.sequence, 1)
        self.assertEqual(restored.unpushed_patch, UNPUSHED_HUNK)

    def test_restore_skips_a_reference_whose_object_disappeared(self):
        store = self.store()
        self.commit(store)
        refs = self.upload_three(store, assignment(), unpushed=b"SECOND-HUNK")
        store.commit(assignment(), refs, base_revision="def456", next_step="later",
                     uploaded_at="t2", receipts=["inv-2"])
        # A later checkpoint loses an object to a failed transfer.
        (self.root / "objects" / refs[1].sha256).unlink()
        restored = store.restore("att-1")
        self.assertEqual(restored.sequence, 1)
        self.assertEqual(restored.unpushed_patch, UNPUSHED_HUNK)

    def test_unknown_assignment_is_not_found(self):
        store = self.store()
        self.commit(store)
        missing = store.restore("att-other")
        self.assertFalse(missing.found)
        self.assertEqual(missing.ranges, ())
        self.assertEqual(missing.unpushed_patch, b"")

    def test_foreign_reference_under_an_assignment_is_refused(self):
        store = self.store()
        self.commit(store)
        other = assignment(attempt_id="att-2", run="run-2", task="proj/T-2")
        self.commit(store, target=other)
        # A reference for att-2 filed under att-1 is a cross-assignment read.
        source = next((store.manifests / "att-2").glob("*.json"))
        target_dir = store.manifests / "att-1"
        (target_dir / source.name).write_bytes(source.read_bytes())
        with self.assertRaises(worker_checkpoint.CheckpointError):
            store.references("att-1")
        restored = store.restore("att-1")
        self.assertFalse(restored.found)
        self.assertIn("does not match its location", restored.reason)
        # att-2 itself is untouched and still restores.
        self.assertTrue(store.restore("att-2").found)


class ConfinementTests(StoreCase):
    def test_an_attempt_id_must_be_one_safe_path_component(self):
        for bad in ("../escape", "/etc/passwd", "a/b", "..", "x\x00y", ""):
            with self.assertRaises(worker_checkpoint.CheckpointError):
                worker_checkpoint.Assignment(attempt_id=bad, run="run-1",
                                             task="proj/T-1")

    def test_store_methods_refuse_an_escaping_attempt_id(self):
        store = self.store()
        for bad in ("../escape", "/etc/passwd", "a/b"):
            for method in (store.references, store.restore, store.export,
                           store.issue_link):
                with self.assertRaises(worker_checkpoint.CheckpointError):
                    method(bad)


class PrivacyTests(StoreCase):
    def json(self, value):
        return json.dumps(value, sort_keys=True)

    def test_metrics_are_counts_and_digests_only(self):
        store = self.store()
        self.commit(store, next_step=f"rotate {TOKEN_SECRET}")
        metrics = store.metrics()
        self.assertEqual(metrics["checkpoints"], 1)
        self.assertEqual(metrics["ranges"], 3)
        self.assertNotIn("next_step", metrics)
        for record in store.metric_records():
            self.assertNotIn("next_step", record)
            self.assertNotIn("evidence", record)

    def test_payload_secret_never_reaches_shared_surfaces(self):
        store = self.store()
        target = assignment()
        refs = [
            store.upload(target, 0, f"diff containing {TOKEN_SECRET}".encode()),
            store.upload(target, 1, UNPUSHED_HUNK),
        ]
        store.commit(target, refs, base_revision="abc123",
                     next_step="finish the last step", uploaded_at="t1",
                     evidence=[f"log at s3://bucket/{TOKEN_SECRET}"],
                     receipts=["inv-1"])
        self.assert_absent(store)

    def test_redacted_next_step_and_evidence_never_reach_shared_surfaces(self):
        store = self.store()
        self.commit(
            store,
            next_step=f"rotate {TOKEN_SECRET} and {LITERAL_SECRET}",
            evidence=[f"log {LITERAL_SECRET}", f"run {TOKEN_SECRET}"])
        self.assert_absent(store)
        link = store.issue_link("att-1")
        self.assertNotIn(TOKEN_SECRET, link["next_step"])
        self.assertNotIn(LITERAL_SECRET, link["next_step"])
        self.assertIn(worker_checkpoint.REDACTED, link["next_step"])
        export = store.export("att-1")
        self.assertEqual(export["evidence"],
                         ["log " + worker_checkpoint.REDACTED,
                          "run " + worker_checkpoint.REDACTED])
        # Restore is the private path and still yields the raw next step.
        self.assertIn(TOKEN_SECRET, store.restore("att-1").next_step)

    def test_issue_link_is_scoped_to_the_board(self):
        store = self.store()
        self.commit(store)
        link = store.issue_link("att-1")
        self.assertEqual(link["repo"], "owner/repo")
        self.assertEqual(link["issue"], 426)
        self.assertEqual(
            link["url"],
            "https://github.com/owner/repo/issues/426#otto-checkpoint-att-1-1")
        self.assertIsNone(store.issue_link("att-other"))

    def test_identity_in_metrics_is_redacted(self):
        store = self.store()
        target = assignment(run=f"run-{LITERAL_SECRET}",
                            task=f"proj/{TOKEN_SECRET}")
        self.upload_three(store, target)
        self.commit(store, target)
        for record in store.metric_records():
            blob = json.dumps(record)
            self.assertNotIn(LITERAL_SECRET, blob)
            self.assertNotIn(TOKEN_SECRET, blob)

    def test_receipts_are_redacted_on_the_export(self):
        store = self.store()
        self.commit(store, receipts=[f"inv {LITERAL_SECRET}", f"inv {TOKEN_SECRET}"])
        export = store.export("att-1")
        for surface in (json.dumps(export),
                        (store.exports / "att-1.json").read_text(encoding="utf-8")):
            self.assertNotIn(LITERAL_SECRET, surface)
            self.assertNotIn(TOKEN_SECRET, surface)
        self.assertEqual(export["receipts"],
                         [f"inv {worker_checkpoint.REDACTED}",
                          f"inv {worker_checkpoint.REDACTED}"])

    def test_read_errors_are_redacted_on_the_export(self):
        store = self.store()
        self.commit(store)
        bad = store.manifests / "att-1" / f"1-{LITERAL_SECRET}.json"
        bad.write_text("{not json", encoding="utf-8")
        export = store.export("att-1")
        self.assertFalse(export["found"])
        self.assertTrue(export["errors"])
        self.assertNotIn(LITERAL_SECRET, json.dumps(export))
        self.assertIn(worker_checkpoint.REDACTED, json.dumps(export))

    def assert_absent(self, store):
        surfaces = [
            self.json(store.metrics()),
            self.json(store.metric_records()),
            self.json(store.issue_link("att-1")),
            self.json(store.export("att-1")),
            (store.exports / "att-1.json").read_text(encoding="utf-8"),
        ]
        for text in surfaces:
            self.assertNotIn(TOKEN_SECRET, text)
            self.assertNotIn(LITERAL_SECRET, text)


if __name__ == "__main__":
    unittest.main()
