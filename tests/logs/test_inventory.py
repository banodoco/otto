"""LB-1: session-log-backup collector inventory and coverage.

Task ``session-log-backup/LB-1`` ("Establish coverage"). The inventory, the
native reader adapter, the tree reconciliation and the pack contract live in
``otto.session_logs.inventory``; this file proves them. Everything runs
offline against generated fixtures: no network, no OMP binary, no live
worker, no AWS account.

Coverage proved per OMP version: root, child, failed child, nested child and
attachments, reconciled from the native files and the lifecycle journal.
Native pack is proved on a stopped writer, with missing blobs reported as
incomplete, and with the 17.4.0 fallback (the host has no native pack
command) round-tripped through a disposable restore. A title may precede
the session record. Disabled persistence and foreign roots are detected and
never silently reported as an empty success.

Reuse decision
--------------
The plan says "verify existing collectors against a clean-machine restore
before writing another one". ``ReuseTest`` therefore reuses the HB-3 native
reader (``otto.hosts.omp_controller._snapshot``) wherever a read ->
re-serialise -> re-read round trip preserves the message records, and the
collector only adds the tree reconciliation, the pack decision and the
coverage inventory that do not exist yet.

Not proved here (missing evidence)
----------------------------------
A live OMP 19.6.1 host, real ECS ``awslogs`` streams, real S3 storage and
the real ``session-transfer`` pack command are out of scope for this
offline file. The pack paths below are exercised against the collector's
own container on synthetic disposable fixtures; the real executable check
is recorded as an open limit for LB-2..LB-4, not claimed as run.
"""
from __future__ import annotations

import json
import tempfile
import unittest
import uuid
from pathlib import Path

from otto.hosts import omp_controller as controller
from otto.session_logs import inventory as inv


OMP_17_4_0 = inv.OMP_17_4_0
OMP_19_6_1 = inv.OMP_19_6_1
VERSIONS = inv.SUPPORTED_VERSIONS
TITLE_SLOT_BYTES = inv.TITLE_SLOT_BYTES
LIFECYCLE_NAME = inv.LIFECYCLE_NAME
REQUIRED_CATEGORIES = inv.REQUIRED_CATEGORIES


def new_session_id():
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# OMP native session format fixtures (same shape as the HB-3 fixtures).
# ---------------------------------------------------------------------------

def title_slot(title, updated_at="2026-01-01T00:00:00Z"):
    """The fixed-width 256-byte title line OMP may write before the header."""
    base = json.dumps({"type": "title", "v": 1, "title": title,
                       "updatedAt": updated_at, "pad": ""}) + "\n"
    pad = TITLE_SLOT_BYTES - len(base.encode("utf-8"))
    assert pad >= 0, "title must fit the fixed slot"
    return json.dumps({"type": "title", "v": 1, "title": title,
                       "updatedAt": updated_at, "pad": " " * pad}) + "\n"


def session_header(session_id, cwd, *, parent_session=None, version=3):
    record = {"type": "session", "version": version, "id": session_id, "cwd": str(cwd)}
    if parent_session is not None:
        record["parentSession"] = parent_session
    return json.dumps(record) + "\n"


def message_entry(role, text, *, parent_id=None, entry_id=None):
    return {"type": "message", "id": entry_id or uuid.uuid4().hex,
            "parentId": parent_id,
            "message": {"role": role, "content": [{"type": "text", "text": text}]}}


def write_session(path, session_id, cwd, *, title="fixture", parent_session=None,
                  entries=(), partial=False):
    text = title_slot(title) + session_header(session_id, cwd, parent_session=parent_session)
    for entry in entries:
        text += json.dumps(entry) + "\n"
    if partial:
        text = text.rstrip("\n")  # a live writer's unterminated tail
    Path(path).write_text(text)
    return Path(path)


def build_home(root, version):
    """A home with a root, a completed child, a failed child, a nested child."""
    root = Path(root)
    sessions = root / "sessions"
    sessions.mkdir(parents=True)
    workspace = root / "ws"
    workspace.mkdir()
    ids = {name: new_session_id() for name in ("root", "child", "failed", "nested")}
    parent = ids["root"] if version == OMP_19_6_1 else None

    write_session(sessions / f"{ids['root']}.jsonl", ids["root"], workspace, title="manager",
                  entries=[message_entry("user", "brief"), message_entry("assistant", "ok")])
    write_session(sessions / f"{ids['child']}.jsonl", ids["child"], workspace, title="helper",
                  parent_session=parent,
                  entries=[message_entry("user", "task"), message_entry("assistant", "done")])
    (sessions / f"{ids['child']}.result.json").write_text(json.dumps({"status": "done"}))
    write_session(sessions / f"{ids['failed']}.jsonl", ids["failed"], workspace, title="helper",
                  parent_session=parent, entries=[message_entry("user", "task")], partial=True)
    write_session(sessions / f"{ids['nested']}.jsonl", ids["nested"], workspace, title="helper",
                  parent_session=ids["child"] if version == OMP_19_6_1 else None,
                  entries=[message_entry("user", "nested"), message_entry("assistant", "done")])
    (sessions / f"{ids['nested']}.result.json").write_text(json.dumps({"status": "done"}))

    attachments = sessions / "attachments"
    attachments.mkdir()
    (attachments / "blob.txt").write_text("approved artifact")

    lifecycle = [
        {"type": "launch", "parent": ids["root"], "call_id": "call-1", "slot": 0,
         "file": f"{ids['child']}.jsonl", "name": "helper"},
        {"type": "launch", "parent": ids["root"], "call_id": "call-1", "slot": 1,
         "file": f"{ids['failed']}.jsonl", "name": "helper"},
        {"type": "launch", "parent": ids["child"], "call_id": "call-2", "slot": 0,
         "file": f"{ids['nested']}.jsonl", "name": "helper",
         "attachments": ["attachments/blob.txt"]},
    ]
    (sessions / LIFECYCLE_NAME).write_text(
        "".join(json.dumps(event) + "\n" for event in lifecycle))
    return ids


class _Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lb1-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve(strict=True)


# ---------------------------------------------------------------------------
# Inventory comparison.
# ---------------------------------------------------------------------------

class InventoryComparisonTest(_Fixture):
    def test_inventory_lists_every_source(self):
        self.assertEqual({c.kind for c in inv.COLLECTOR_INVENTORY},
                         {"native", "diagnostics", "usage", "uploader"})

    def test_native_collector_is_reused_and_covers_every_category(self):
        native = inv.collector_for("native")
        self.assertEqual(native.reuse, "reuse")
        self.assertEqual(set(native.versions), set(VERSIONS))
        self.assertTrue(set(REQUIRED_CATEGORIES) <= set(native.covers))

    def test_every_required_category_has_a_collector(self):
        for category in REQUIRED_CATEGORIES:
            self.assertTrue(any(category in c.covers for c in inv.COLLECTOR_INVENTORY), category)

    def test_uploader_gap_is_recorded_not_assumed(self):
        uploader = inv.collector_for("uploader")
        self.assertEqual(uploader.reuse, "build")
        self.assertEqual(uploader.collector, "none (LB-3)")

    def test_diagnostics_is_external_and_carries_no_tree(self):
        diagnostics = inv.collector_for("diagnostics")
        self.assertEqual(diagnostics.reuse, "external")
        self.assertNotIn("nested_child", diagnostics.covers)


# ---------------------------------------------------------------------------
# Native format: title slot and the per-version parentSession split.
# ---------------------------------------------------------------------------

class NativeFormatTest(_Fixture):
    def test_title_may_precede_the_session_record(self):
        session_id = new_session_id()
        workspace = self.root / "ws"
        workspace.mkdir()
        path = write_session(self.root / f"{session_id}.jsonl", session_id, workspace,
                             title="manager")
        self.assertEqual(len(title_slot("manager").encode("utf-8")), TITLE_SLOT_BYTES)
        header, entries = inv.read_session(path, session_id)
        self.assertEqual(header["id"], session_id)
        self.assertEqual(entries, [])

    def test_17_4_omits_parent_session_and_19_6_1_records_it(self):
        workspace = self.root / "ws"
        workspace.mkdir()
        parent = new_session_id()
        for version, expected in ((OMP_17_4_0, None), (OMP_19_6_1, parent)):
            session_id = new_session_id()
            path = write_session(self.root / f"{version}-{session_id}.jsonl", session_id, workspace,
                                 parent_session=expected)
            header, _ = inv.read_session(path, session_id)
            self.assertEqual(header.get("parentSession"), expected)

    def test_existing_reader_rejects_a_partial_tail(self):
        session_id = new_session_id()
        workspace = self.root / "ws"
        workspace.mkdir()
        path = write_session(self.root / f"{session_id}.jsonl", session_id, workspace,
                             entries=[message_entry("user", "brief")], partial=True)
        with self.assertRaises(controller.ControllerError):
            inv.read_session(path, session_id)


# ---------------------------------------------------------------------------
# Tree coverage per OMP version.
# ---------------------------------------------------------------------------

class TreeCoverageTest(_Fixture):
    def test_each_version_identifies_the_whole_tree(self):
        for version in VERSIONS:
            with self.subTest(version=version):
                root = self.root / version
                ids = build_home(root, version)
                tree = inv.discover_tree(root, version=version, enrolled_roots=[root / "ws"])
                self.assertEqual(tree.roots, (ids["root"],))
                self.assertEqual(set(tree.children),
                                 {ids["child"], ids["failed"], ids["nested"]})
                self.assertEqual(tree.failed_children, (ids["failed"],))
                self.assertEqual(tree.nested_children, (ids["nested"],))
                self.assertEqual(len(tree.attachments), 3)  # two results + one artifact
                self.assertEqual(tree.foreign, ())
                self.assertEqual(tree.missing_blobs, ())
                self.assertEqual(tree.conflicts, ())
                self.assertFalse(tree.persistence_disabled)

    def test_lifecycle_edge_recovers_the_17_4_parent(self):
        version = OMP_17_4_0
        root = self.root / version
        ids = build_home(root, version)
        # 17.4.0 has no parentSession, so only the lifecycle journal links the tree.
        tree = inv.discover_tree(root, version=version, enrolled_roots=[root / "ws"])
        self.assertIn(ids["child"], tree.children)
        self.assertIn(ids["nested"], tree.nested_children)

    def test_conflicting_parent_evidence_is_reported(self):
        version = OMP_19_6_1
        root = self.root / version
        ids = build_home(root, version)
        lifecycle = root / "sessions" / LIFECYCLE_NAME
        events = [json.loads(line) for line in lifecycle.read_text().splitlines() if line.strip()]
        events[0]["parent"] = new_session_id()  # disagrees with the header
        lifecycle.write_text("".join(json.dumps(e) + "\n" for e in events))
        tree = inv.discover_tree(root, version=version, enrolled_roots=[root / "ws"])
        self.assertIn(ids["child"], tree.conflicts)


# ---------------------------------------------------------------------------
# Native pack contract: stopped writer, missing blobs, round trip.
# ---------------------------------------------------------------------------

class NativePackTest(_Fixture):
    def _session(self, *, partial=False):
        session_id = new_session_id()
        workspace = self.root / "ws"
        workspace.mkdir()
        return write_session(self.root / f"{session_id}.jsonl", session_id, workspace,
                             entries=[message_entry("user", "brief")], partial=partial)

    def _pack_dir(self):
        return self.root / "pack"

    def test_pack_on_a_stopped_writer_is_complete(self):
        path = self._session()
        manifest = inv.native_pack(path, version=OMP_19_6_1, writer_stopped=True)
        self.assertTrue(manifest.complete)
        self.assertEqual(manifest.missing, ())

    def test_pack_refuses_a_live_writer(self):
        path = self._session()
        with self.assertRaises(inv.WriterNotReleased):
            inv.native_pack(path, version=OMP_19_6_1, writer_stopped=False)

    def test_pack_refuses_a_partial_tail_even_when_stopped(self):
        path = self._session(partial=True)
        with self.assertRaises(inv.WriterNotReleased):
            inv.native_pack(path, version=OMP_19_6_1, writer_stopped=True)

    def test_pack_reports_missing_blobs_as_incomplete(self):
        path = self._session()
        manifest = inv.native_pack(path, version=OMP_19_6_1, writer_stopped=True,
                                   references=[self.root / "absent.blob"])
        self.assertFalse(manifest.complete)
        self.assertEqual(len(manifest.missing), 1)

    def test_pack_round_trip_on_a_stopped_writer(self):
        path = self._session()
        pack_dir = self._pack_dir()
        manifest = inv.native_pack(path, version=OMP_19_6_1, writer_stopped=True,
                                   destination=pack_dir)
        self.assertTrue(manifest.complete)
        self.assertEqual(manifest.method, "native")

        restored_dir = self.root / "restored"
        inv.unpack(pack_dir, restored_dir)
        restored = restored_dir / path.name
        self.assertEqual(restored.read_bytes(), path.read_bytes())
        header, entries = inv.read_session(path, path.stem)
        restored_header, restored_entries = inv.read_session(restored, path.stem)
        self.assertEqual(restored_header, header)
        self.assertEqual(restored_entries, entries)
        self.assertEqual(len(entries), 1)

    def test_incomplete_pack_is_never_restored(self):
        path = self._session()
        pack_dir = self._pack_dir()
        manifest = inv.native_pack(path, version=OMP_19_6_1, writer_stopped=True,
                                   references=[self.root / "absent.blob"],
                                   destination=pack_dir)
        self.assertFalse(manifest.complete)
        restored_dir = self.root / "restored"
        with self.assertRaises(inv.PackIncomplete):
            inv.unpack(pack_dir, restored_dir)
        self.assertFalse(restored_dir.exists())

    def test_corrupt_pack_is_detected(self):
        path = self._session()
        pack_dir = self._pack_dir()
        inv.native_pack(path, version=OMP_19_6_1, writer_stopped=True, destination=pack_dir)
        member = pack_dir / "members" / path.name
        data = member.read_bytes()
        member.write_bytes(data[:-2] + b"X\n")
        with self.assertRaises(inv.PackCorrupt):
            inv.unpack(pack_dir, self.root / "restored")

    def test_17_4_requires_the_fallback(self):
        path = self._session()
        with self.assertRaises(inv.NativePackUnsupported):
            inv.native_pack(path, version=OMP_17_4_0, writer_stopped=True)
        # The fallback is the reused native reader, which still works on 17.4.0.
        header, _ = inv.read_session(path, path.stem)
        self.assertEqual(header["id"], path.stem)


# ---------------------------------------------------------------------------
# The 17.4.0 fallback round trip.
# ---------------------------------------------------------------------------

class FallbackPackTest(_Fixture):
    def test_pack_method_matches_the_host(self):
        self.assertEqual(inv.pack_method(OMP_19_6_1), "native")
        self.assertEqual(inv.pack_method(OMP_17_4_0), "fallback")
        self.assertTrue(inv.native_pack_available(OMP_19_6_1))
        self.assertFalse(inv.native_pack_available(OMP_17_4_0))
        with self.assertRaises(inv.SessionLogError):
            inv.pack_method("16.0.0")

    def test_17_4_fallback_round_trip_preserves_the_tree(self):
        version = OMP_17_4_0
        root = self.root / "home"
        ids = build_home(root, version)
        original = inv.discover_tree(root, version=version, enrolled_roots=[root / "ws"])

        pack_dir = self.root / "pack"
        manifest = inv.fallback_pack(root, version=version, destination=pack_dir)
        self.assertTrue(manifest.complete)
        self.assertEqual(manifest.method, "fallback")
        # The partial failed child is captured and named, never silently dropped.
        self.assertEqual(manifest.unsettled, (f"{ids['failed']}.jsonl",))

        restored = self.root / "restored"
        inv.unpack(pack_dir, restored / "sessions")

        for name in ("root", "child", "nested"):
            source = root / "sessions" / f"{ids[name]}.jsonl"
            copy = restored / "sessions" / source.name
            self.assertEqual(copy.read_bytes(), source.read_bytes())
            self.assertEqual(inv.read_session(copy, ids[name]), inv.read_session(source, ids[name]))
        self.assertEqual((restored / "sessions" / f"{ids['failed']}.jsonl").read_bytes(),
                         (root / "sessions" / f"{ids['failed']}.jsonl").read_bytes())
        self.assertEqual((restored / "sessions" / LIFECYCLE_NAME).read_bytes(),
                         (root / "sessions" / LIFECYCLE_NAME).read_bytes())
        self.assertEqual((restored / "sessions" / "attachments" / "blob.txt").read_bytes(),
                         (root / "sessions" / "attachments" / "blob.txt").read_bytes())

        rebuilt = inv.discover_tree(restored, version=version, enrolled_roots=[root / "ws"])
        self.assertEqual(rebuilt.roots, original.roots)
        self.assertEqual(rebuilt.children, original.children)
        self.assertEqual(rebuilt.failed_children, original.failed_children)
        self.assertEqual(rebuilt.nested_children, original.nested_children)
        self.assertEqual(rebuilt.foreign, original.foreign)
        self.assertEqual(rebuilt.conflicts, original.conflicts)
        self.assertEqual(rebuilt.persistence_disabled, original.persistence_disabled)
        self.assertEqual([Path(p).name for p in rebuilt.attachments],
                         [Path(p).name for p in original.attachments])

    def test_fallback_flags_an_unsettled_session_but_keeps_its_bytes(self):
        version = OMP_17_4_0
        root = self.root / "home"
        build_home(root, version)
        session_id = new_session_id()
        torn = write_session(root / "sessions" / f"{session_id}.jsonl", session_id,
                             root / "ws", entries=[message_entry("user", "brief")],
                             partial=True)
        manifest = inv.fallback_pack(root, version=version)
        self.assertIn(f"{session_id}.jsonl", manifest.unsettled)
        self.assertEqual(dict((m.name, m.size) for m in manifest.members)[torn.name],
                         torn.stat().st_size)

    def test_fallback_reports_missing_blobs_as_incomplete(self):
        root = self.root / "home"
        build_home(root, OMP_17_4_0)
        manifest = inv.fallback_pack(root, version=OMP_17_4_0,
                                     references=[self.root / "absent.blob"])
        self.assertFalse(manifest.complete)
        self.assertEqual(len(manifest.missing), 1)


# ---------------------------------------------------------------------------
# Detection: disabled persistence and foreign roots.
# ---------------------------------------------------------------------------

class DetectionTest(_Fixture):
    def test_detects_disabled_persistence(self):
        root = self.root / "disabled"
        sessions = root / "sessions"
        sessions.mkdir(parents=True)
        (sessions / LIFECYCLE_NAME).write_text(
            json.dumps({"type": "launch", "parent": new_session_id(), "call_id": "c",
                        "slot": 0, "file": "missing.jsonl", "name": "helper"}) + "\n")
        tree = inv.discover_tree(root, version=OMP_19_6_1, enrolled_roots=[root / "ws"])
        self.assertTrue(tree.persistence_disabled)
        self.assertEqual(tree.roots, ())

    def test_detects_foreign_roots(self):
        root = self.root / "foreign"
        sessions = root / "sessions"
        sessions.mkdir(parents=True)
        workspace = root / "ws"
        workspace.mkdir()
        foreign_cwd = self.root / "elsewhere"
        foreign_cwd.mkdir()
        session_id = new_session_id()
        write_session(sessions / f"{session_id}.jsonl", session_id, foreign_cwd,
                      entries=[message_entry("user", "not ours")])
        tree = inv.discover_tree(root, version=OMP_19_6_1, enrolled_roots=[workspace])
        self.assertEqual(tree.foreign, (session_id,))
        self.assertEqual(tree.roots, ())


# ---------------------------------------------------------------------------
# Reuse decision: the existing collector where the restore round trip passes.
# ---------------------------------------------------------------------------

class ReuseTest(_Fixture):
    def test_existing_collector_reused_where_restore_passes(self):
        for version in VERSIONS:
            with self.subTest(version=version):
                root = self.root / version
                ids = build_home(root, version)
                for name in ("root", "child", "nested"):
                    path = root / "sessions" / f"{ids[name]}.jsonl"
                    self.assertTrue(inv.restore_roundtrip(path, ids[name]))
                self.assertEqual(inv.collector_for("native").reuse, "reuse")

    def test_reuse_decision_follows_the_restore_roundtrip(self):
        for version in VERSIONS:
            with self.subTest(version=version):
                root = self.root / version
                ids = build_home(root, version)
                path = root / "sessions" / f"{ids['root']}.jsonl"
                self.assertEqual(inv.reuse_decision(path, ids["root"]),
                                 inv.collector_for("native").reuse)


# ---------------------------------------------------------------------------
# Completeness reconciliation, enrollment and symlink refusal.
# ---------------------------------------------------------------------------

class ReconcileTest(_Fixture):
    def _home(self, version=OMP_17_4_0):
        root = self.root / "home"
        ids = build_home(root, version)
        return root, ids

    def test_a_declared_child_that_is_absent_makes_the_pack_incomplete(self):
        root, ids = self._home()
        (root / "sessions" / f"{ids['child']}.jsonl").unlink()
        manifest = inv.fallback_pack(root, version=OMP_17_4_0)
        self.assertFalse(manifest.complete)
        self.assertIn(f"{ids['child']}.jsonl", manifest.missing)

    def test_a_capture_gap_makes_the_pack_incomplete(self):
        root, ids = self._home()
        (root / "sessions" / inv.CAPTURE_NAME).write_text(json.dumps(
            {"record_id": "r", "child": ids["child"], "parent": ids["root"],
             "call_id": "c", "slot": 0, "file": f"{ids['child']}.jsonl",
             "complete": False, "gap": inv.GAP_PARTIAL_TAIL}) + "\n")
        manifest = inv.fallback_pack(root, version=OMP_17_4_0)
        self.assertFalse(manifest.complete)
        self.assertIn(f"{ids['child']}.jsonl", manifest.missing)

    def test_a_soft_capture_gap_does_not_make_the_pack_incomplete(self):
        root, ids = self._home()
        (root / "sessions" / inv.CAPTURE_NAME).write_text(json.dumps(
            {"record_id": "r", "child": ids["child"], "parent": ids["root"],
             "call_id": "c", "slot": 0, "file": f"{ids['child']}.jsonl",
             "complete": True, "gap": inv.GAP_MODEL_UNKNOWN}) + "\n")
        manifest = inv.fallback_pack(root, version=OMP_17_4_0)
        self.assertTrue(manifest.complete)

    def test_a_symlinked_member_is_refused_not_followed(self):
        root, _ = self._home()
        (root / "sessions" / "link.jsonl").symlink_to(root / "sessions" / LIFECYCLE_NAME)
        manifest = inv.fallback_pack(root, version=OMP_17_4_0)
        self.assertIn("link.jsonl", manifest.excluded)
        self.assertNotIn("link.jsonl", {m.name for m in manifest.members})

    def test_a_foreign_session_is_excluded_when_enrolled(self):
        root, _ = self._home()
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        session_id = new_session_id()
        write_session(root / "sessions" / f"{session_id}.jsonl", session_id, elsewhere,
                      entries=[message_entry("user", "not ours")])
        manifest = inv.fallback_pack(root, version=OMP_17_4_0,
                                     enrolled_roots=[root / "ws"])
        self.assertIn(f"{session_id}.jsonl", manifest.excluded)
        self.assertNotIn(f"{session_id}.jsonl", {m.name for m in manifest.members})


if __name__ == "__main__":
    unittest.main()
