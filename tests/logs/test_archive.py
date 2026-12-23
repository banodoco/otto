"""LB-3: ship verifiable backups of the managed-worker session tree.

Task ``session-log-backup/LB-3`` ("Ship verifiable backups"). The archive
engine lives in ``otto.session_logs.archive``; this file proves it. Everything
runs offline against generated fixtures: no network, no OMP binary, no live
worker, no AWS account, no credentials.

Proved here
-----------
* A checkpoint packs the worker home, ships every member and publishes one
  manifest; every object is fetched back and digest-verified, and the manifest
  is the only act that publishes a backup.
* Replaying unchanged content yields the same generation, so a re-run is
  idempotent; a new child yields a new generation.
* The cadence is 30 seconds, and child completion, shutdown and the pre-drain
  flush checkpoint without waiting for it.
* An interrupted upload publishes nothing; a replay drains the spool and
  publishes, dropping objects already present instead of re-writing them.
* The spool is bounded: staging past the cap refuses the checkpoint and raises
  ``spool-full``; ``stale-backup`` fires once the newest backup ages out.
* Retention prunes expired generations but never the newest ``keep``, and never
  deletes a member a surviving manifest still references.
* Scopes are partitioned: another workspace's generation is unreadable and
  unrestorable, and a manifest naming another scope is refused outright.
* The shared view is redacted through SR-2's ``Redactor`` while the archive
  keeps the raw evidence.
* The S3-compatible destination round-trips over an injected client, including
  pagination.

Not proved here (missing evidence)
----------------------------------
A real bucket, real credentials and a live 19.6.1 ``session-transfer`` capture
remain open limits for LB-4; they are recorded, not claimed.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path

from otto.hosts.worker_checkpoint import REDACTED, Redactor
from otto.session_logs import archive as arch
from otto.session_logs import inventory as inv


TITLE_SLOT_BYTES = inv.TITLE_SLOT_BYTES
LIFECYCLE_NAME = inv.LIFECYCLE_NAME
OMP_19_6_1 = inv.OMP_19_6_1
OMP_17_4_0 = inv.OMP_17_4_0


def new_session_id():
    return str(uuid.uuid4())


def _hold(archive_mod, lock, entered):
    with archive_mod.store_lock(lock):
        entered.append("second")


# ---------------------------------------------------------------------------
# OMP native session fixtures (same shape as the HB-3 / LB-1 / LB-2 fixtures).
# ---------------------------------------------------------------------------

def title_slot(title, updated_at="2026-01-01T00:00:00Z"):
    base = json.dumps({"type": "title", "v": 1, "title": title,
                       "updatedAt": updated_at, "pad": ""}) + "\n"
    pad = TITLE_SLOT_BYTES - len(base.encode("utf-8"))
    return json.dumps({"type": "title", "v": 1, "title": title,
                       "updatedAt": updated_at, "pad": " " * pad}) + "\n"


def session_header(session_id, cwd, *, parent_session=None, version=3):
    record = {"type": "session", "version": version, "id": session_id, "cwd": str(cwd)}
    if parent_session is not None:
        record["parentSession"] = parent_session
    return json.dumps(record) + "\n"


def message_entry(role, text, *, entry_id=None):
    return {"type": "message", "id": entry_id or uuid.uuid4().hex, "parentId": None,
            "message": {"role": role, "content": [{"type": "text", "text": text}]}}


def write_session(path, session_id, cwd, *, entries=(), partial=False, parent_session=None):
    text = title_slot("fixture") + session_header(session_id, cwd, parent_session=parent_session)
    for entry in entries:
        text += json.dumps(entry) + "\n"
    if partial:
        text = text.rstrip("\n")          # a live writer's unterminated tail
    Path(path).write_text(text)
    return Path(path)


# ---------------------------------------------------------------------------
# Destination fixtures: faults, ordering and an in-memory S3 client.
# ---------------------------------------------------------------------------

class FaultyDestination:
    """Wrap a destination and fail a chosen store, or corrupt every read.

    ``fail_after`` is a persistent outage: once that many objects have landed,
    every later store raises until the fault is cleared. ``fail_first`` is a
    transient outage: the first N store *attempts* fail, then the destination
    recovers -- which is what the retry budget exists for.
    """

    def __init__(self, inner, *, fail_after=None, fail_first=0, corrupt=False):
        self.inner = inner
        self.fail_after = fail_after
        self.fail_first = fail_first
        self.corrupt = corrupt
        self.attempts = 0
        self.stores = 0
        self.order = []

    def store(self, key, data):
        self.attempts += 1
        if self.attempts <= self.fail_first:
            raise arch.DestinationError("simulated transient outage")
        if self.fail_after is not None and self.stores >= self.fail_after:
            raise arch.DestinationError("simulated persistent outage")
        self.inner.store(key, data)
        self.stores += 1
        self.order.append(key)

    def fetch(self, key):
        if self.corrupt:
            return b"tampered bytes"
        return self.inner.fetch(key)

    def keys(self, prefix):
        return self.inner.keys(prefix)

    def remove(self, key):
        return self.inner.remove(key)


class MemoryS3:
    """An in-process S3-compatible client: the boto3 shape, no SDK."""

    def __init__(self, *, page_size=2):
        self.objects = {}
        self.page_size = page_size

    def put_object(self, Bucket, Key, Body):
        self.objects[(Bucket, Key)] = bytes(Body)
        return {"ETag": "fixture"}

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise KeyError(Key)
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def list_objects_v2(self, Bucket, Prefix="", ContinuationToken=None):
        keys = sorted(key for (bucket, key) in self.objects
                      if bucket == Bucket and key.startswith(Prefix))
        start = int(ContinuationToken) if ContinuationToken else 0
        page = keys[start:start + self.page_size]
        response = {"Contents": [{"Key": key} for key in page]}
        if start + self.page_size < len(keys):
            response["IsTruncated"] = True
            response["NextContinuationToken"] = str(start + self.page_size)
        return response

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)
        return {}


class _Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lb3-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve(strict=True)
        self.home = self.root / "home"
        self.sessions = self.home / "sessions"
        self.sessions.mkdir(parents=True)
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.dest_root = self.root / "dest"
        self.spool_root = self.root / "spool"
        self._write_journal()

    def _write_journal(self):
        # The lifecycle journal is durable intent: a launch row that names a
        # child must be matched by the child's transcript, or the pack is not
        # complete. The fixture therefore materialises the child it declares.
        write_session(self.sessions / "child.jsonl", "child", self.workspace,
                      entries=[message_entry("assistant", "child ok")])
        (self.sessions / LIFECYCLE_NAME).write_text(
            json.dumps({"type": "launch", "parent": "p", "call_id": "c", "slot": 0,
                        "file": "child.jsonl"}) + "\n")

    def add_session(self, *, name=None, text="go", partial=False, parent_session=None):
        sid = name or new_session_id()
        write_session(self.sessions / f"{sid}.jsonl", sid, self.workspace,
                      entries=[message_entry("user", text),
                               message_entry("assistant", "ok")],
                      partial=partial, parent_session=parent_session)
        return sid

    def archiver(self, *, scope="ws-a", destination=None, spool=None, **kwargs):
        kwargs.setdefault("version", OMP_19_6_1)
        kwargs.setdefault("clock", lambda: 0.0)
        return arch.SessionArchiver(
            self.home,
            destination if destination is not None else arch.LocalDestination(self.dest_root),
            scope=scope,
            spool=spool if spool is not None else arch.Spool(self.spool_root),
            **kwargs)


# ---------------------------------------------------------------------------
# Publish: pack, ship, verify, and make the manifest the publish point.
# ---------------------------------------------------------------------------

class PublishTest(_Fixture):
    def test_checkpoint_publishes_one_verifiable_generation(self):
        self.add_session(name="root")
        archiver = self.archiver()
        receipt = archiver.checkpoint(now=0.0)
        self.assertTrue(receipt.published)
        self.assertTrue(receipt.complete)
        self.assertFalse(receipt.replayed)
        self.assertEqual(receipt.objects, 3)                    # root + child + journal
        self.assertGreater(receipt.bytes, 0)
        manifest = archiver.read(receipt.generation)
        self.assertEqual(manifest.scope, "ws-a")
        self.assertEqual(manifest.event, arch.EVENT_INTERVAL)
        for member in manifest.members:
            landed = archiver.destination.fetch(archiver._object_key(member.sha256))
            self.assertEqual(len(landed), member.size)

    def test_manifest_is_written_after_every_member(self):
        self.add_session(name="root")
        faulty = FaultyDestination(arch.LocalDestination(self.dest_root))
        archiver = self.archiver(destination=faulty)
        archiver.checkpoint(now=0.0)
        self.assertTrue(faulty.order)
        self.assertFalse(faulty.order[-1].startswith("archives/ws-a/objects/"))
        self.assertTrue(faulty.order[-1].startswith("archives/ws-a/manifests/"))

    def test_replay_of_unchanged_content_is_idempotent(self):
        self.add_session(name="root")
        archiver = self.archiver()
        first = archiver.checkpoint(now=0.0)
        again = archiver.checkpoint(now=5.0)
        self.assertEqual(first.generation, again.generation)
        self.assertTrue(again.replayed)
        self.assertEqual(len(archiver.generations()), 1)

    def test_a_new_child_yields_a_new_generation(self):
        self.add_session(name="root")
        archiver = self.archiver()
        first = archiver.checkpoint(now=0.0)
        self.add_session(name="second")
        second = archiver.checkpoint(now=1.0)
        self.assertNotEqual(first.generation, second.generation)
        self.assertEqual(len(archiver.generations()), 2)

    def test_restore_round_trips_the_packed_bytes(self):
        sid = self.add_session(name="root")
        archiver = self.archiver()
        receipt = archiver.checkpoint(now=0.0)
        target = self.root / "restored"
        manifest = archiver.restore(receipt.generation, target)
        self.assertTrue(manifest.complete)
        self.assertEqual((target / f"{sid}.jsonl").read_bytes(),
                         (self.sessions / f"{sid}.jsonl").read_bytes())
        self.assertTrue((target / LIFECYCLE_NAME).exists())

    def test_restore_materialises_nested_members(self):
        # A session tree nests: the member name is the path under sessions/, so a
        # restore must create each member's parent directory before writing it.
        sid = self.add_session(name="root")
        nested = self.sessions / "children" / "grandchild"
        nested.mkdir(parents=True)
        deep = f"{sid}-deep.jsonl"
        write_session(nested / deep, f"{sid}-deep", self.workspace,
                      entries=[message_entry("user", "deep")])
        archiver = self.archiver()
        receipt = archiver.checkpoint(now=0.0)
        manifest = archiver.read(receipt.generation)
        self.assertIn(f"children/grandchild/{deep}", {m.name for m in manifest.members})
        target = self.root / "restored-nested"
        archiver.restore(receipt.generation, target)
        self.assertEqual((target / "children" / "grandchild" / deep).read_bytes(),
                         (nested / deep).read_bytes())

    def test_restore_refuses_a_missing_generation(self):
        self.add_session(name="root")
        archiver = self.archiver()
        with self.assertRaises(arch.ArchiveNotFound):
            archiver.restore("0" * 32, self.root / "restored")

    def test_generations_share_identical_members(self):
        self.add_session(name="root")
        archiver = self.archiver()
        first = archiver.checkpoint(now=0.0)
        self.add_session(name="second")
        second = archiver.checkpoint(now=1.0)
        digests = {m.sha256 for m in archiver.read(first.generation).members}
        digests |= {m.sha256 for m in archiver.read(second.generation).members}
        landed = {key for key in archiver.destination.keys(archiver._objects_prefix)}
        self.assertEqual(landed, {archiver._object_key(d) for d in digests})
        # the journal is byte-identical across both generations
        self.assertLess(len(landed), len(archiver.read(first.generation).members)
                        + len(archiver.read(second.generation).members))

    def test_unsettled_session_travels_and_is_named(self):
        self.add_session(name="root")
        self.add_session(name="ghost", partial=True)
        archiver = self.archiver()
        receipt = archiver.checkpoint(now=0.0)
        manifest = archiver.read(receipt.generation)
        self.assertIn("ghost.jsonl", manifest.unsettled)
        self.assertIn("ghost.jsonl", {m.name for m in manifest.members})


# ---------------------------------------------------------------------------
# Cadence: the interval, and the events that do not wait for it.
# ---------------------------------------------------------------------------

class CadenceTest(_Fixture):
    def test_interval_checkpoint_waits_thirty_seconds(self):
        self.add_session(name="root")
        archiver = self.archiver(interval=30.0)
        self.assertIsNotNone(archiver.tick(now=0.0))
        self.assertIsNone(archiver.tick(now=10.0))
        self.assertIsNone(archiver.tick(now=29.9))
        self.assertIsNotNone(archiver.tick(now=30.0))

    def test_forced_events_checkpoint_without_waiting(self):
        self.add_session(name="root")
        archiver = self.archiver(interval=30.0)
        archiver.tick(now=0.0)
        for offset, event in enumerate((arch.EVENT_CHILD_COMPLETE, arch.EVENT_SHUTDOWN,
                                        arch.EVENT_PRE_DRAIN, arch.EVENT_MANUAL)):
            receipt = archiver.flush(event, now=1.0 + offset)
            self.assertEqual(receipt.event, event)
        self.assertEqual(len(archiver.generations()), 1)   # same content, one generation

    def test_unknown_event_is_refused(self):
        archiver = self.archiver()
        with self.assertRaises(arch.ArchiveError):
            archiver.flush("whenever")


# ---------------------------------------------------------------------------
# Interruption and replay: an incomplete backup is invisible.
# ---------------------------------------------------------------------------

class ReplayTest(_Fixture):
    def test_interrupted_upload_publishes_nothing(self):
        self.add_session(name="root")
        faulty = FaultyDestination(arch.LocalDestination(self.dest_root), fail_after=1)
        spool = arch.Spool(self.spool_root)
        archiver = self.archiver(destination=faulty, spool=spool, retries=0)
        receipt = archiver.checkpoint(now=0.0)
        self.assertFalse(receipt.published)
        self.assertTrue(receipt.alerts)
        self.assertEqual(receipt.alerts[0].reason, arch.ALERT_UPLOAD)
        self.assertEqual(archiver.generations(), ())
        with self.assertRaises(arch.ArchiveNotFound):
            archiver.read(receipt.generation)
        self.assertTrue(spool.objects() or spool.manifests())

    def test_replay_drains_the_spool_and_publishes(self):
        self.add_session(name="root")
        faulty = FaultyDestination(arch.LocalDestination(self.dest_root), fail_after=1)
        spool = arch.Spool(self.spool_root)
        first = self.archiver(destination=faulty, spool=spool, retries=0)
        receipt = first.checkpoint(now=0.0)
        self.assertFalse(receipt.published)
        faulty.fail_after = None                       # the outage clears
        resumed = self.archiver(destination=faulty, spool=spool)
        self.assertEqual(resumed.generations(), ())    # nothing published yet
        self.assertGreaterEqual(resumed.drain(), 0)
        self.assertEqual([m.generation for m in resumed.generations()],
                         [receipt.generation])
        self.assertEqual(spool.objects(), [])
        self.assertEqual(spool.manifests(), [])

    def test_replay_does_not_rewrite_objects_already_present(self):
        self.add_session(name="root")
        healthy = arch.LocalDestination(self.dest_root)
        faulty = FaultyDestination(healthy, fail_after=1)
        spool = arch.Spool(self.spool_root)
        self.archiver(destination=faulty, spool=spool, retries=0).checkpoint(now=0.0)
        landed = faulty.stores
        faulty.fail_after = None
        resumed = self.archiver(destination=faulty, spool=spool)
        resumed.drain()
        # exactly three more objects land: the two blocked members and the manifest
        self.assertEqual(faulty.stores, landed + 3)

    def test_transient_failure_within_retries_still_publishes(self):
        self.add_session(name="root")
        faulty = FaultyDestination(arch.LocalDestination(self.dest_root), fail_first=2)
        archiver = self.archiver(destination=faulty, retries=3)
        receipt = archiver.checkpoint(now=0.0)
        self.assertTrue(receipt.published)

    def test_exhausted_retries_raise_an_upload_alert(self):
        self.add_session(name="root")
        faulty = FaultyDestination(arch.LocalDestination(self.dest_root), fail_first=99)
        archiver = self.archiver(destination=faulty, retries=1)
        receipt = archiver.checkpoint(now=0.0)
        self.assertFalse(receipt.published)
        self.assertEqual(receipt.alerts[0].reason, arch.ALERT_UPLOAD)
        self.assertEqual(archiver.generations(), ())

    def test_corrupt_object_is_never_counted(self):
        self.add_session(name="root")
        faulty = FaultyDestination(arch.LocalDestination(self.dest_root), corrupt=True)
        archiver = self.archiver(destination=faulty, retries=0)
        receipt = archiver.checkpoint(now=0.0)
        self.assertFalse(receipt.published)
        self.assertEqual(receipt.alerts[0].reason, arch.ALERT_UPLOAD)

    def test_stale_backup_alerts_once_the_window_passes(self):
        self.add_session(name="root")
        archiver = self.archiver(interval=30.0)
        self.assertEqual(archiver.alerts(now=0.0), ())
        reasons = [alert.reason for alert in archiver.alerts(now=61.0)]
        self.assertIn(arch.ALERT_STALE, reasons)
        archiver.checkpoint(now=61.0)
        self.assertNotIn(arch.ALERT_STALE,
                         [alert.reason for alert in archiver.alerts(now=62.0)])


# ---------------------------------------------------------------------------
# The bounded spool.
# ---------------------------------------------------------------------------

class SpoolTest(_Fixture):
    def test_spool_refuses_over_capacity(self):
        spool = arch.Spool(self.spool_root, capacity_bytes=4)
        with self.assertRaises(arch.SpoolFull):
            spool.put_object("a" * 64, b"12345")

    def test_spool_dedupes_by_digest(self):
        spool = arch.Spool(self.spool_root, capacity_bytes=1024)
        self.assertTrue(spool.put_object("d" * 64, b"payload"))
        self.assertFalse(spool.put_object("d" * 64, b"payload"))
        self.assertEqual(spool.object_bytes(), len(b"payload"))

    def test_full_spool_refuses_the_checkpoint_and_alerts(self):
        self.add_session(name="root")
        spool = arch.Spool(self.spool_root, capacity_bytes=16)
        archiver = self.archiver(spool=spool)
        receipt = archiver.checkpoint(now=0.0)
        self.assertFalse(receipt.published)
        self.assertIn(arch.ALERT_SPOOL_FULL, [alert.reason for alert in receipt.alerts])
        self.assertIn(arch.ALERT_SPOOL_FULL,
                      [alert.reason for alert in archiver.alerts(now=0.0)])
        self.assertEqual(archiver.generations(), ())

    def test_shared_member_is_staged_once(self):
        self.add_session(name="root")
        spool = arch.Spool(self.spool_root)
        archiver = self.archiver(spool=spool)
        archiver.checkpoint(now=0.0)
        # the journal is a single content-addressed object, not one per generation
        journal = [m for m in archiver.read(archiver.generations()[0].generation).members
                   if m.name == LIFECYCLE_NAME]
        self.assertEqual(len(journal), 1)


# ---------------------------------------------------------------------------
# Retention: expire whole generations, never a referenced object.
# ---------------------------------------------------------------------------

class RetentionTest(_Fixture):
    def _three(self, archiver):
        self.add_session(name="one")
        first = archiver.checkpoint(now=0.0)
        self.add_session(name="two")
        second = archiver.checkpoint(now=4000.0)
        self.add_session(name="three")
        third = archiver.checkpoint(now=8000.0)
        return first, second, third

    def test_prune_expires_old_generations_beyond_keep(self):
        archiver = self.archiver(keep=1, retention_seconds=5000.0)
        first, second, third = self._three(archiver)
        removed = archiver.prune(now=9000.0)
        self.assertEqual(set(removed), {first.generation, second.generation})
        self.assertEqual([m.generation for m in archiver.generations()],
                         [third.generation])

    def test_prune_keeps_a_generation_inside_the_window(self):
        archiver = self.archiver(keep=1, retention_seconds=5000.0)
        first, second, third = self._three(archiver)
        removed = archiver.prune(now=8500.0)          # second is only 4500s old
        self.assertEqual(removed, (first.generation,))
        self.assertEqual({m.generation for m in archiver.generations()},
                         {second.generation, third.generation})

    def test_prune_never_removes_the_newest_keep(self):
        archiver = self.archiver(keep=2, retention_seconds=1.0)
        first, second, third = self._three(archiver)
        removed = archiver.prune(now=10_000_000.0)
        self.assertEqual(removed, (first.generation,))
        self.assertEqual(len(archiver.generations()), 2)

    def test_prune_keeps_objects_a_survivor_still_references(self):
        archiver = self.archiver(keep=1, retention_seconds=5000.0)
        first, second, third = self._three(archiver)
        archiver.prune(now=9000.0)
        surviving = archiver.read(third.generation)
        landed = set(archiver.destination.keys(archiver._objects_prefix))
        self.assertEqual(landed, {archiver._object_key(m.sha256) for m in surviving.members})
        self.assertIn(archiver._object_key(
            next(m.sha256 for m in surviving.members if m.name == LIFECYCLE_NAME)), landed)


# ---------------------------------------------------------------------------
# Access isolation and the redacted shared view.
# ---------------------------------------------------------------------------

class IsolationTest(_Fixture):
    def test_another_scope_cannot_read_the_generation(self):
        self.add_session(name="root")
        destination = arch.LocalDestination(self.dest_root)
        owner = self.archiver(scope="ws-a", destination=destination)
        receipt = owner.checkpoint(now=0.0)
        other = self.archiver(scope="ws-b", destination=destination,
                              spool=arch.Spool(self.root / "spool-b"))
        self.assertEqual(other.generations(), ())
        with self.assertRaises(arch.ArchiveNotFound):
            other.read(receipt.generation)
        with self.assertRaises(arch.ArchiveNotFound):
            other.restore(receipt.generation, self.root / "restored-b")

    def test_manifest_naming_another_scope_is_refused(self):
        self.add_session(name="root")
        destination = arch.LocalDestination(self.dest_root)
        owner = self.archiver(scope="ws-a", destination=destination)
        receipt = owner.checkpoint(now=0.0)
        intruder = self.archiver(scope="ws-b", destination=destination,
                                 spool=arch.Spool(self.root / "spool-b"))
        # a manifest that names another scope must be refused even when it is
        # reached through this scope's own prefix (defence in depth)
        raw = destination.fetch(owner._manifest_key(receipt.generation))
        destination.store(f"archives/ws-b/manifests/{receipt.generation}.json", raw)
        with self.assertRaises(arch.AccessDenied):
            intruder.read(receipt.generation)
        with self.assertRaises(arch.AccessDenied):
            intruder.generations()      # listing fails closed, never hides it

    def test_shared_view_redacts_names_but_the_archive_keeps_them(self):
        secret = "sk-" + "a" * 24
        self.add_session(name="root")
        self.add_session(name=secret, partial=True)
        redactor = Redactor(secrets=(secret,))
        archiver = self.archiver(redactor=redactor)
        receipt = archiver.checkpoint(now=0.0)
        manifest = archiver.read(receipt.generation)
        self.assertIn(f"{secret}.jsonl", manifest.unsettled)
        view = archiver.shared_view(now=0.0)
        self.assertNotIn(secret, view)
        self.assertIn(REDACTED, view)

    def test_malformed_manifest_is_refused(self):
        destination = arch.LocalDestination(self.dest_root)
        archiver = self.archiver(destination=destination)
        destination.store(archiver._manifest_key("deadbeef"), b'{"schema": 99}\n')
        with self.assertRaises(arch.ArchiveCorrupt):
            archiver.read("deadbeef")


# ---------------------------------------------------------------------------
# The S3-compatible destination.
# ---------------------------------------------------------------------------

class S3Test(_Fixture):
    def _archiver(self, client, **kwargs):
        return self.archiver(
            destination=arch.S3Destination(client, "fleet", prefix="lane"),
            spool=arch.Spool(self.root / "spool-s3"), **kwargs)

    def test_checkpoint_restore_and_prune_round_trip(self):
        sid = self.add_session(name="root")
        client = MemoryS3()
        archiver = self._archiver(client)
        receipt = archiver.checkpoint(now=0.0)
        self.assertTrue(receipt.published)
        self.assertTrue(any(key.startswith("lane/archives/ws-a/objects/")
                            for _, key in client.objects))
        self.assertTrue(any(key.startswith("lane/archives/ws-a/manifests/")
                            for _, key in client.objects))
        self.assertEqual(len(archiver.generations()), 1)
        target = self.root / "restored"
        archiver.restore(receipt.generation, target)
        self.assertEqual((target / f"{sid}.jsonl").read_bytes(),
                         (self.sessions / f"{sid}.jsonl").read_bytes())
        self.assertEqual(archiver.prune(now=0.0), ())

    def test_listing_paginates_across_pages(self):
        self.add_session(name="root")
        archiver = self._archiver(MemoryS3(page_size=1))
        archiver.checkpoint(now=0.0)
        self.assertEqual(len(archiver.destination.keys("archives/ws-a/objects/")),
                         len(archiver.read(archiver.generations()[0].generation).members))

    def test_missing_object_is_a_destination_error(self):
        client = MemoryS3()
        destination = arch.S3Destination(client, "fleet")
        with self.assertRaises(arch.DestinationError):
            destination.fetch("objects/absent")


# ---------------------------------------------------------------------------
# Configuration and offline discipline.
# ---------------------------------------------------------------------------

class ConfigurationTest(_Fixture):
    def test_unsupported_version_is_refused(self):
        with self.assertRaises(arch.ArchiveError):
            self.archiver(version="0.0.1")

    def test_bad_configuration_is_refused(self):
        with self.assertRaises(arch.ArchiveError):
            self.archiver(scope="   ")
        with self.assertRaises(arch.ArchiveError):
            self.archiver(retries=-1)
        with self.assertRaises(arch.ArchiveError):
            self.archiver(keep=0)

    def test_unknown_alert_reason_is_refused(self):
        with self.assertRaises(arch.ArchiveError):
            arch.Alert("made-up", "detail")

    def test_seventeen_four_zero_archives_through_the_fallback_pack(self):
        self.add_session(name="root")
        archiver = self.archiver(version=OMP_17_4_0)
        receipt = archiver.checkpoint(now=0.0)
        manifest = archiver.read(receipt.generation)
        self.assertEqual(manifest.version, OMP_17_4_0)
        self.assertEqual(manifest.method, "fallback")

    def test_module_stays_offline(self):
        self.assertNotIn("boto3", sys.modules)
        self.assertNotIn("botocore", sys.modules)
        source = Path(arch.__file__).read_text(encoding="utf-8")
        for forbidden in ("import boto3", "import botocore", "import socket",
                          "import urllib", "import requests", "os.environ",
                          "subprocess"):
            self.assertNotIn(forbidden, source)


# ---------------------------------------------------------------------------
# Completeness reconciliation, enrollment, pending protection and the lock.
# ---------------------------------------------------------------------------

class IntegrityReconcileTest(_Fixture):
    def test_a_declared_missing_child_makes_the_generation_incomplete(self):
        self.add_session(name="root")
        with (self.sessions / LIFECYCLE_NAME).open("a") as handle:
            handle.write(json.dumps({"type": "launch", "parent": "p", "call_id": "c",
                                     "slot": 1, "file": "ghost.jsonl"}) + "\n")
        archiver = self.archiver()
        receipt = archiver.checkpoint(now=0.0)
        self.assertFalse(receipt.complete)
        manifest = archiver.read(receipt.generation)
        self.assertIn("ghost.jsonl", manifest.missing)

    def test_a_replay_reports_the_stored_completeness(self):
        self.add_session(name="root")
        with (self.sessions / LIFECYCLE_NAME).open("a") as handle:
            handle.write(json.dumps({"type": "launch", "parent": "p", "call_id": "c",
                                     "slot": 1, "file": "ghost.jsonl"}) + "\n")
        archiver = self.archiver()
        first = archiver.checkpoint(now=0.0)
        self.assertFalse(first.complete)
        again = archiver.checkpoint(now=5.0)
        self.assertTrue(again.replayed)
        self.assertFalse(again.complete)         # never re-asserted complete

    def test_a_replay_rechecks_the_stored_objects(self):
        self.add_session(name="root")
        archiver = self.archiver()
        first = archiver.checkpoint(now=0.0)
        victim = next(m for m in archiver.read(first.generation).members
                      if m.name.endswith(".jsonl"))
        archiver.destination.remove(archiver._object_key(victim.sha256))
        again = archiver.checkpoint(now=5.0)
        self.assertFalse(again.replayed)         # not a clean replay: bytes were gone
        landed = archiver.destination.fetch(archiver._object_key(victim.sha256))
        self.assertEqual(len(landed), victim.size)


class EnrollmentTest(_Fixture):
    def test_a_foreign_session_is_never_packed(self):
        self.add_session(name="root")
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        sid = new_session_id()
        write_session(self.sessions / f"{sid}.jsonl", sid, elsewhere,
                      entries=[message_entry("user", "not ours")])
        archiver = self.archiver(enrolled_roots=[self.workspace])
        receipt = archiver.checkpoint(now=0.0)
        manifest = archiver.read(receipt.generation)
        self.assertIn(f"{sid}.jsonl", manifest.excluded)
        self.assertNotIn(f"{sid}.jsonl", {m.name for m in manifest.members})

    def test_a_symlinked_member_is_refused(self):
        self.add_session(name="root")
        (self.sessions / "link.jsonl").symlink_to(self.sessions / LIFECYCLE_NAME)
        archiver = self.archiver()
        receipt = archiver.checkpoint(now=0.0)
        manifest = archiver.read(receipt.generation)
        self.assertIn("link.jsonl", manifest.excluded)
        self.assertNotIn("link.jsonl", {m.name for m in manifest.members})


class PendingProtectionTest(_Fixture):
    def test_prune_keeps_a_pending_generation_object(self):
        self.add_session(name="root")
        faulty = FaultyDestination(arch.LocalDestination(self.dest_root), fail_after=1)
        spool = arch.Spool(self.spool_root)
        archiver = self.archiver(destination=faulty, spool=spool, retries=0)
        receipt = archiver.checkpoint(now=0.0)
        self.assertFalse(receipt.published)                  # interrupted upload
        landed = set(archiver.destination.keys(archiver._objects_prefix))
        self.assertTrue(landed)                              # some objects did land
        archiver.prune(now=10_000_000.0)                     # must not strand them
        self.assertTrue(landed <= set(archiver.destination.keys(archiver._objects_prefix)))


class StoreLockTest(_Fixture):
    def test_the_store_lock_excludes_a_second_holder(self):
        lock = self.spool_root / ".archive.lock"
        entered = []
        with arch.store_lock(lock):
            thread = threading.Thread(
                target=lambda: _hold(arch, lock, entered))
            thread.start()
            thread.join(timeout=0.3)
            self.assertEqual(entered, [])                    # blocked while held
        thread.join(timeout=5)
        self.assertEqual(entered, ["second"])


if __name__ == "__main__":
    unittest.main()
