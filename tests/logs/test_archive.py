"""LB-3: ship verifiable session-log backups.

Task ``session-log-backup/LB-3`` ("Ship verifiable backups"). The archive
producer lives in ``otto.session_logs.archive``; this file proves it. Everything
runs offline against generated fixtures: no network, no OMP binary, no live
worker, no AWS account.

Proved here
-----------
* The checkpoint cadence: an interval checkpoint is due every 30 seconds, and a
  child completion, shutdown or pre-drain flush is due immediately.
* A published archive is byte-verifiable and restores exactly, over both a
  local directory store and an in-process S3-compatible fixture.
* A manifest is written **last**: an upload interrupted mid-member leaves **no**
  manifest, so no reader ever sees a manifest referencing partial data, and a
  resuming ``replay`` finishes it.
* Uploads are idempotent and reconciled: a lost acknowledgement is confirmed by
  digest, a repeated checkpoint adds nothing, and a second, different payload
  under one id is refused.
* An incomplete pack is refused rather than exposed as complete; a pack whose
  bytes the LB-1 reader refused still archives, with the gap disclosed.
* The spool is bounded: overflowing it refuses the checkpoint and raises the
  ``spool-full`` alert rather than dropping data silently.
* Retention expires old archives by age and count, never deleting a member a
  live manifest still references.
* The shared view is redacted (registered secrets and provider token shapes) and
  isolated: a shared reader cannot reach a member object at all.

Not proved here (missing evidence)
----------------------------------
A real AWS S3 endpoint, real credentials and a real cross-machine restore are
out of scope for this offline file; they are recorded as open limits and
exercised (or not) by FQ-5, not claimed as run.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from otto.session_logs import archive as arc
from otto.session_logs import inventory as inv


TITLE_SLOT_BYTES = inv.TITLE_SLOT_BYTES
LIFECYCLE_NAME = inv.LIFECYCLE_NAME


def title_slot(title, updated_at="2026-01-01T00:00:00Z"):
    base = json.dumps({"type": "title", "v": 1, "title": title,
                       "updatedAt": updated_at, "pad": ""}) + "\n"
    pad = TITLE_SLOT_BYTES - len(base.encode("utf-8"))
    assert pad >= 0, "title must fit the fixed slot"
    return json.dumps({"type": "title", "v": 1, "title": title,
                       "updatedAt": updated_at, "pad": " " * pad}) + "\n"


def session_lines(session_id, cwd, *, parent=None, model="deepseek-v4"):
    header = {"type": "session", "version": 3, "id": session_id, "cwd": str(cwd)}
    if parent is not None:
        header["parentSession"] = parent
    return (json.dumps(header) + "\n"
            + title_slot("worker " + session_id) + "\n"
            + json.dumps({"type": "entry", "role": "assistant", "model": model}) + "\n")


class ArchiveTestCase(unittest.TestCase):
    """Shared setup: a disposable home, a pack and both store kinds."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home" / "sessions"
        self.home.mkdir(parents=True)
        (self.home / LIFECYCLE_NAME).write_text(
            json.dumps({"type": "launch", "parent": "p", "call_id": "c", "slot": 0,
                        "file": "root.jsonl"}) + "\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def write_session(self, name, session_id, *, model="deepseek-v4", cwd=None,
                      parent=None):
        path = self.home / name
        path.write_text(session_lines(session_id, cwd or self.home, parent=parent,
                                      model=model), encoding="utf-8")
        return path

    def pack(self, name="pack", *, references=()):
        """A complete LB-1 fallback pack over the home."""
        self.write_session("root.jsonl", "root")
        destination = self.tmp / name
        inv.fallback_pack(self.home.parent, version=inv.OMP_17_4_0,
                          destination=destination, references=references)
        return destination

    def members_of(self, pack_dir):
        """The member names an LB-1 pack carries (also the lifecycle journal)."""
        return sorted(member.name for member in inv.read_manifest(pack_dir).members)

    def stores(self):
        """One instance of each store kind, paired with its own spool."""
        local = (arc.LocalStore(self.tmp / "local"), self.tmp / "spool-local")
        fixture = arc.LocalS3Fixture(self.tmp / "s3")
        s3 = (arc.S3Store(fixture, "fleet-bucket"), self.tmp / "spool-s3")
        return {"local": local, "s3": s3}

    def archive(self, store, spool, **kwargs):
        return arc.Archive(store, spool, **kwargs)


# ---------------------------------------------------------------------------
# Cadence.
# ---------------------------------------------------------------------------

class CadenceTest(ArchiveTestCase):
    def test_interval_is_thirty_seconds_and_events_are_immediate(self):
        policy = arc.ArchivePolicy()
        self.assertEqual(policy.interval_seconds, 30)
        self.assertTrue(policy.due(0, None))                       # nothing yet
        self.assertFalse(policy.due(29, 0))                        # inside interval
        self.assertTrue(policy.due(30, 0))                         # boundary
        for trigger in (arc.TRIGGER_CHILD_COMPLETE, arc.TRIGGER_SHUTDOWN,
                        arc.TRIGGER_PRE_DRAIN):
            self.assertTrue(policy.due(0.1, 0, trigger), trigger)

    def test_unknown_trigger_is_refused(self):
        with self.assertRaises(arc.ArchiveError):
            arc.ArchivePolicy().due(0, None, "sometime")

    def test_interval_checkpoint_is_skipped_when_not_due(self):
        store, spool = self.stores()["local"]
        pack_dir = self.pack()
        archive = self.archive(store, spool)
        first = archive.checkpoint("a1", pack_dir, now=100.0)
        self.assertIsNotNone(first)
        skipped = archive.checkpoint("a2", pack_dir, trigger=arc.TRIGGER_INTERVAL, now=110.0)
        self.assertIsNone(skipped)
        self.assertEqual(archive.archives(), ("a1",))


# ---------------------------------------------------------------------------
# Publishing, verification and restore over both stores.
# ---------------------------------------------------------------------------

class PublishContractTest(ArchiveTestCase):
    def test_both_store_kinds_round_trip(self):
        for kind, (store, spool) in self.stores().items():
            with self.subTest(kind=kind):
                pack_dir = self.pack(name=f"pack-{kind}")
                archive = self.archive(store, spool)
                record = archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN,
                                            now=1000.0)
                self.assertTrue(record.complete)
                self.assertEqual(record.members, len(self.members_of(pack_dir)))
                verification = archive.verify("a1")
                self.assertTrue(verification.ok, verification)
                self.assertEqual(verification.bytes, record.bytes)
                destination = self.tmp / f"restore-{kind}"
                archive.restore("a1", destination)
                restored = (destination / "root.jsonl").read_text(encoding="utf-8")
                self.assertEqual(restored, (self.home / "root.jsonl").read_text(encoding="utf-8"))

    def test_published_manifest_is_written_last_and_is_authoritative(self):
        store, spool = self.stores()["local"]
        pack_dir = self.pack()
        archive = self.archive(store, spool)
        archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        manifest = json.loads(store.get(archive.manifest_key("a1")))
        self.assertEqual(manifest["schema"], arc.ARCHIVE_SCHEMA)
        self.assertEqual([row["name"] for row in manifest["objects"]],
                         self.members_of(pack_dir))
        self.assertTrue(manifest["complete"])

    def test_repeated_checkpoint_adds_nothing_and_keeps_one_manifest(self):
        store, spool = self.stores()["local"]
        pack_dir = self.pack()
        archive = self.archive(store, spool)
        first = archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        again = archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_CHILD_COMPLETE, now=99.0)
        self.assertEqual(first.digest, again.digest)
        self.assertEqual(archive.archives(), ("a1",))
        self.assertEqual(len([k for k in store.keys(arc.INDEX_PREFIX) if k.endswith(".json")]), 1)

    def test_second_different_payload_under_one_id_is_refused(self):
        store, spool = self.stores()["local"]
        archive = self.archive(store, spool)
        first = self.pack(name="pack-one")
        archive.checkpoint("a1", first, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        # A different payload: another session appears, so the member set changes.
        self.write_session("extra.jsonl", "extra")
        second = self.tmp / "pack-two"
        inv.fallback_pack(self.home.parent, version=inv.OMP_17_4_0, destination=second)
        with self.assertRaises(arc.ArchiveConflict):
            archive.checkpoint("a1", second, trigger=arc.TRIGGER_SHUTDOWN, now=2.0)

    def test_incomplete_pack_is_refused_not_exposed(self):
        store, spool = self.stores()["local"]
        archive = self.archive(store, spool)
        # A missing reference makes the LB-1 pack report complete=False.
        pack_dir = self.pack(references=[self.tmp / "absent.jsonl"])
        self.assertFalse(inv.read_manifest(pack_dir).complete)
        with self.assertRaises(arc.PartialPublish):
            archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        self.assertEqual(store.keys(arc.INDEX_PREFIX), ())     # nothing published
        self.assertFalse(store.exists(archive.member_prefix("a1") + "root.jsonl"))

    def test_unreadable_session_still_archives_with_the_gap_disclosed(self):
        store, spool = self.stores()["local"]
        # A partial tail: the LB-1 reader refuses it, so the pack is unsettled.
        (self.home / "root.jsonl").write_text(
            json.dumps({"type": "session", "version": 3, "id": "root",
                        "cwd": str(self.home)}), encoding="utf-8")
        pack_dir = self.tmp / "pack"
        inv.fallback_pack(self.home.parent, version=inv.OMP_17_4_0, destination=pack_dir)
        self.assertEqual(inv.read_manifest(pack_dir).unsettled, ("root.jsonl",))
        archive = self.archive(store, spool)
        record = archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        self.assertEqual(record.unsettled, ("root.jsonl",))
        self.assertEqual(archive.verify("a1").unsettled, ("root.jsonl",))
        self.assertTrue(archive.verify("a1").ok)               # bytes are whole
        self.assertEqual(archive.shared_view("a1")["gaps"], ["root.jsonl"])


# ---------------------------------------------------------------------------
# Interruption, retry and reconciliation.
# ---------------------------------------------------------------------------

class FaultClient(arc.S3Client):
    """An S3-compatible client that fails the Nth write, then behaves."""

    def __init__(self, inner, *, fail_on=(), after_write=False):
        self.inner = inner
        self.remaining = set(fail_on)
        self.calls = 0
        self.after_write = after_write

    def put_object(self, bucket, key, body):
        self.calls += 1
        if self.calls in self.remaining:
            if self.after_write:
                # The write actually landed, but the acknowledgement was lost.
                self.inner.put_object(bucket, key, body)
            raise arc.StoreError(f"transient failure on call {self.calls}")
        self.inner.put_object(bucket, key, body)

    def get_object(self, bucket, key):
        return self.inner.get_object(bucket, key)

    def head_object(self, bucket, key):
        return self.inner.head_object(bucket, key)

    def list_objects(self, bucket, prefix=""):
        return self.inner.list_objects(bucket, prefix)

    def delete_object(self, bucket, key):
        return self.inner.delete_object(bucket, key)


class InterruptionTest(ArchiveTestCase):
    def s3_archive(self, client, **kwargs):
        store = arc.S3Store(client, "bucket")
        return self.archive(store, self.tmp / "spool", **kwargs)

    def test_interrupted_member_upload_leaves_no_manifest_and_replay_finishes(self):
        pack_dir = self.pack()
        client = FaultClient(arc.LocalS3Fixture(self.tmp / "s3"), fail_on={1})
        archive = self.s3_archive(client, retry=arc.Retry(attempts=1))
        with self.assertRaises(arc.StoreError):
            archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        store = arc.S3Store(client, "bucket")
        self.assertFalse(store.exists(archive.manifest_key("a1")))     # never partial
        self.assertIsNone(archive.record("a1"))
        health = archive.health(now=1.0)
        self.assertIn(arc.ALERT_PARTIAL_OBJECT, health.alerts)
        self.assertEqual(health.status, "degraded")
        # Replay with a healthy client completes the same checkpoint.
        client.remaining.clear()
        record = archive.replay("a1", now=5.0)
        self.assertTrue(archive.verify("a1").ok)
        self.assertEqual(record.archive_id, "a1")
        self.assertEqual(archive.health(now=5.0).status, "ok")

    def test_lost_acknowledgement_is_reconciled_by_digest(self):
        pack_dir = self.pack()
        # Fail the first write after it lands: the object is present, the ack lost.
        client = FaultClient(arc.LocalS3Fixture(self.tmp / "s3"), fail_on={1},
                             after_write=True)
        archive = self.s3_archive(client, retry=arc.Retry(attempts=3))
        record = archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        self.assertTrue(archive.verify("a1").ok)
        self.assertEqual(record.members, len(self.members_of(pack_dir)))

    def test_retry_recovers_a_transient_failure(self):
        pack_dir = self.pack()
        client = FaultClient(arc.LocalS3Fixture(self.tmp / "s3"), fail_on={1, 2})
        archive = self.s3_archive(client, retry=arc.Retry(attempts=3))
        archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        self.assertTrue(archive.verify("a1").ok)

    def test_retry_exhaustion_surfaces_the_store_error(self):
        pack_dir = self.pack()
        client = FaultClient(arc.LocalS3Fixture(self.tmp / "s3"), fail_on={1, 2, 3})
        archive = self.s3_archive(client, retry=arc.Retry(attempts=2))
        with self.assertRaises(arc.StoreError):
            archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)

    def test_retry_needs_a_sane_schedule(self):
        with self.assertRaises(arc.ArchiveError):
            arc.Retry(attempts=0)
        with self.assertRaises(arc.ArchiveError):
            arc.Retry(attempts=3, delays=(0.0,))     # must name every gap

    def test_replay_of_an_unpublished_id_is_refused(self):
        store, spool = self.stores()["local"]
        with self.assertRaises(arc.ArchiveError):
            self.archive(store, spool).replay("nope")


# ---------------------------------------------------------------------------
# Bounded spool.
# ---------------------------------------------------------------------------

class SpoolTest(ArchiveTestCase):
    def test_full_spool_refuses_the_checkpoint(self):
        store, spool = self.stores()["local"]
        policy = arc.ArchivePolicy(spool_max_bytes=1)
        archive = self.archive(store, spool, policy=policy)
        pack_dir = self.pack()
        with self.assertRaises(arc.SpoolFull):
            archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        self.assertEqual(store.keys(arc.INDEX_PREFIX), ())     # nothing published
        # Nothing has succeeded yet, so staleness is also reported.
        health = archive.health(now=1.0)
        self.assertIn(arc.ALERT_STALE_BACKUP, health.alerts)
        self.assertEqual(health.spool_entries, 0)

    def test_entry_bound_refuses_a_second_staged_checkpoint_and_reports_pressure(self):
        policy = arc.ArchivePolicy(spool_max_entries=1)
        # A failing store keeps the first checkpoint staged, filling the spool.
        client = FaultClient(arc.LocalS3Fixture(self.tmp / "s3"), fail_on={1})
        archive = arc.Archive(arc.S3Store(client, "b"), self.tmp / "spool",
                              policy=policy, retry=arc.Retry(attempts=1))
        with self.assertRaises(arc.StoreError):
            archive.checkpoint("a1", self.pack(name="p1"), trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        with self.assertRaises(arc.SpoolFull):
            archive.checkpoint("a2", self.pack(name="p2"), trigger=arc.TRIGGER_SHUTDOWN, now=2.0)
        health = archive.health(now=2.0)
        self.assertEqual(health.spool_entries, 1)
        self.assertIn(arc.ALERT_SPOOL_FULL, health.alerts)
        self.assertIn(arc.ALERT_PARTIAL_OBJECT, health.alerts)
        self.assertEqual(health.status, "degraded")


# ---------------------------------------------------------------------------
# Retention.
# ---------------------------------------------------------------------------

class RetentionTest(ArchiveTestCase):
    def test_age_expiry_removes_manifest_and_members_together(self):
        store, spool = self.stores()["local"]
        archive = self.archive(store, spool, policy=arc.ArchivePolicy(retention_seconds=100))
        pack_dir = self.pack()
        archive.checkpoint("old", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=0.0)
        archive.checkpoint("new", pack_dir, trigger=arc.TRIGGER_CHILD_COMPLETE, now=200.0)
        removed = archive.expire(now=250.0)
        self.assertEqual(removed, ("old",))                     # 250s > 100s retention
        self.assertIsNone(archive.record("old"))
        self.assertEqual(store.keys(archive.member_prefix("old")), ())
        self.assertIsNotNone(archive.record("new"))
        self.assertTrue(archive.verify("new").ok)

    def test_count_expiry_keeps_the_newest_entries(self):
        store, spool = self.stores()["local"]
        archive = self.archive(store, spool, policy=arc.ArchivePolicy(max_entries=1))
        pack_dir = self.pack()
        archive.checkpoint("first", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        archive.checkpoint("second", pack_dir, trigger=arc.TRIGGER_CHILD_COMPLETE, now=2.0)
        removed = archive.expire(now=3.0)
        self.assertEqual(removed, ("first",))
        self.assertEqual(archive.archives(), ("second",))


# ---------------------------------------------------------------------------
# Health, redaction and access isolation.
# ---------------------------------------------------------------------------

class HealthTest(ArchiveTestCase):
    def test_stale_backup_is_reported_when_no_checkpoint_has_succeeded(self):
        store, spool = self.stores()["local"]
        health = self.archive(store, spool).health(now=1000.0)
        self.assertEqual(health.status, "stale")
        self.assertIn(arc.ALERT_STALE_BACKUP, health.alerts)
        self.assertIsNone(health.last_success)

    def test_health_is_ok_within_the_staleness_window(self):
        store, spool = self.stores()["local"]
        archive = self.archive(store, spool, policy=arc.ArchivePolicy(stale_after_seconds=90))
        archive.checkpoint("a1", self.pack(), trigger=arc.TRIGGER_SHUTDOWN, now=0.0)
        self.assertEqual(archive.health(now=80.0).status, "ok")
        self.assertEqual(archive.health(now=95.0).status, "stale")


class RedactionAndIsolationTest(ArchiveTestCase):
    def test_shared_reader_cannot_reach_a_member_object(self):
        store, spool = self.stores()["local"]
        pack_dir = self.pack()
        archive = self.archive(store, spool)
        archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        archive.shared_view("a1")                              # publish the shared surface
        with self.assertRaises(arc.AccessDenied):
            archive.shared.get(archive.member_prefix("a1") + "root.jsonl")
        with self.assertRaises(arc.AccessDenied):
            archive.shared.get(archive.manifest_key("a1"))
        # The shared view it *may* read is present and parseable.
        self.assertTrue(archive.shared.exists(archive.shared_key("a1")))

    def test_shared_view_carries_no_member_bytes_and_masks_secrets(self):
        store, spool = self.stores()["local"]
        redactor = arc.DEFAULT_REDACTOR.__class__(secrets=("hunter2",))
        pack_dir = self.pack()
        archive = self.archive(store, spool, redactor=redactor)
        archive.checkpoint("a1", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        view = archive.shared_view("a1")
        rendered = json.dumps(view)
        self.assertNotIn("type\": \"session", rendered)           # no member bytes
        self.assertNotIn("hunter2", rendered)
        self.assertEqual(view["members"], len(self.members_of(pack_dir)))
        self.assertTrue(view["ok"])

    def test_redactor_masks_provider_token_shapes(self):
        redactor = arc.DEFAULT_REDACTOR
        masked = redactor.redact("token ghp_" + "a" * 24 + " leaked")
        self.assertNotIn("ghp_", masked)
        self.assertIn("[redacted]", masked)

    def test_shared_index_is_newest_first(self):
        store, spool = self.stores()["local"]
        archive = self.archive(store, spool)
        pack_dir = self.pack()
        archive.checkpoint("first", pack_dir, trigger=arc.TRIGGER_SHUTDOWN, now=1.0)
        archive.checkpoint("second", pack_dir, trigger=arc.TRIGGER_CHILD_COMPLETE, now=2.0)
        self.assertEqual([v["archiveId"] for v in archive.shared_index()],
                         ["second", "first"])


class StoreSafetyTest(ArchiveTestCase):
    def test_unsafe_keys_are_refused(self):
        store = arc.LocalStore(self.tmp / "local")
        with self.assertRaises(arc.StoreError):
            store.put("../escape", b"x")
        with self.assertRaises(arc.StoreError):
            store.put("", b"x")

    def test_missing_archive_is_reported(self):
        store, spool = self.stores()["local"]
        archive = self.archive(store, spool)
        with self.assertRaises(arc.ArchiveError):
            archive.verify("ghost")
        with self.assertRaises(arc.ArchiveError):
            archive.shared_view("ghost")


if __name__ == "__main__":
    unittest.main()
