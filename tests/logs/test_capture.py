"""LB-2: capture the managed-worker session tree while it is created.

Task ``session-log-backup/LB-2`` ("Capture the session tree"). The capture
engine lives in ``otto.session_logs.capture``; this file proves it. Everything
runs offline against generated fixtures: no network, no OMP binary, no live
worker, no AWS account.

Proved here
-----------
* Two parents with identical child display names and one spawn call producing
  several siblings stay separate -- parent, ``call_id`` and ``slot`` are the
  identity, never the display name.
* A settled child records its parent, call, slot and assistant-model evidence;
  a replayed launch is idempotent (no double-count, no mixed parent).
* Gaps are explicit: a missing child, a partial live tail, a compacted
  transcript, a foreign workspace, a header/launch parent disagreement, a
  rotation and a missing assistant model are each named on the edge.
* A restart replays the durable journal and resumes the same capture.

Not proved here (missing evidence)
----------------------------------
A real OMP 19.6.1 ``session-transfer`` capture, real ECS ``awslogs`` streams
and real S3 storage are out of scope for this offline file; they are recorded
as open limits for LB-3/LB-4, not claimed as run.
"""
from __future__ import annotations

import json
import tempfile
import unittest
import uuid
from pathlib import Path

from otto.session_logs import capture as cap
from otto.session_logs import inventory as inv


TITLE_SLOT_BYTES = inv.TITLE_SLOT_BYTES
LIFECYCLE_NAME = inv.LIFECYCLE_NAME


def new_id():
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# OMP native session fixtures (same shape as the HB-3 / LB-1 fixtures).
# ---------------------------------------------------------------------------

def title_slot(title, updated_at="2026-01-01T00:00:00Z"):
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


def message_entry(role, text, *, entry_id=None, model=None):
    message = {"role": role, "content": [{"type": "text", "text": text}]}
    if model is not None:
        message["model"] = model
    return {"type": "message", "id": entry_id or uuid.uuid4().hex,
            "parentId": None, "message": message}


def write_session(path, session_id, cwd, *, title="fixture", parent_session=None,
                  entries=(), partial=False, extra_headers=0):
    text = title_slot(title) + session_header(session_id, cwd, parent_session=parent_session)
    for _ in range(extra_headers):
        # A compaction boundary: a second session record inside one transcript.
        text += session_header(new_id(), cwd)
    for entry in entries:
        text += json.dumps(entry) + "\n"
    if partial:
        text = text.rstrip("\n")  # a live writer's unterminated tail
    Path(path).write_text(text)
    return Path(path)


def launch(parent, call_id, slot, file, *, name="helper", model=""):
    event = {"type": "launch", "parent": parent, "call_id": call_id, "slot": slot,
             "file": file, "name": name}
    if model:
        event["model"] = model
    return event


class _Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lb2-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve(strict=True)
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.sessions = self.root / "sessions"
        self.sessions.mkdir()

    def capture(self, version=inv.OMP_19_6_1, **kwargs):
        return cap.SessionTreeCapture(self.root, version=version,
                                      enrolled_roots=[self.workspace], **kwargs)

    def child(self, *, parent=None, model="vendor/route-a", version=3, entries=None,
              partial=False, extra_headers=0):
        """Create one settled child transcript; return its session id."""
        sid = new_id()
        write_session(self.sessions / f"{sid}.jsonl", sid, self.workspace,
                      parent_session=parent, partial=partial, extra_headers=extra_headers,
                      entries=entries if entries is not None
                      else [message_entry("user", "task"), message_entry("assistant", "done", model=model)])
        return sid


# ---------------------------------------------------------------------------
# Identity: parent / call / slot, and idempotent replay.
# ---------------------------------------------------------------------------

class CaptureIdentityTest(_Fixture):
    def test_settled_child_records_parent_call_slot_and_model(self):
        parent = new_id()
        child = self.child(parent=parent, model="vendor/route-a")
        tree = self.capture()
        edges = tree.capture([launch(parent, "call-1", 0, f"{child}.jsonl", model="vendor/route-a")])
        self.assertEqual(len(edges), 1)
        edge = edges[0]
        self.assertEqual((edge.child, edge.parent, edge.call_id, edge.slot),
                         (child, parent, "call-1", 0))
        self.assertEqual((edge.declared_model, edge.observed_model), ("vendor/route-a", "vendor/route-a"))
        self.assertTrue(edge.complete)
        self.assertIsNone(edge.gap)
        self.assertEqual(tree.snapshot().children, (child,))

    def test_replayed_launch_is_idempotent(self):
        parent = new_id()
        child = self.child(parent=parent)
        event = launch(parent, "call-1", 0, f"{child}.jsonl")
        tree = self.capture()
        first = tree.capture([event])
        second = tree.capture([event])
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])          # a replay adds nothing
        self.assertEqual(tree.replayed, 1)
        self.assertEqual(len(tree.snapshot().edges), 1)

    def test_two_parents_with_the_same_child_name_stay_separate(self):
        parent_a, parent_b = new_id(), new_id()
        child_a = self.child(parent=parent_a)
        child_b = self.child(parent=parent_b)
        events = [launch(parent_a, "call-1", 0, f"{child_a}.jsonl", name="helper"),
                  launch(parent_b, "call-1", 0, f"{child_b}.jsonl", name="helper")]
        tree = self.capture()
        tree.capture(events)
        snap = tree.snapshot()
        self.assertEqual(snap.roots, (parent_a, parent_b))
        self.assertEqual({e.child for e in snap.children_of(parent_a)}, {child_a})
        self.assertEqual({e.child for e in snap.children_of(parent_b)}, {child_b})
        self.assertEqual({e.parent for e in snap.edges}, {parent_a, parent_b})
        self.assertEqual({e.name for e in snap.edges}, {"helper"})

    def test_one_call_with_multiple_slots_records_each_sibling_once(self):
        parent = new_id()
        child0 = self.child(parent=parent)
        child1 = self.child(parent=parent)
        events = [launch(parent, "call-9", 0, f"{child0}.jsonl"),
                  launch(parent, "call-9", 1, f"{child1}.jsonl")]
        tree = self.capture()
        tree.capture(events)
        edges = tree.snapshot().children_of(parent)
        self.assertEqual({e.slot for e in edges}, {0, 1})
        self.assertEqual(len({e.record_id for e in edges}), 2)   # no double count

    def test_capture_journal_reads_lifecycle_rows(self):
        parent = new_id()
        child = self.child(parent=parent)
        (self.sessions / LIFECYCLE_NAME).write_text(
            "".join(json.dumps(e) + "\n" for e in [
                launch(parent, "call-1", 0, f"{child}.jsonl"),
                {"type": "note", "text": "ignored"}]) +
            json.dumps(launch(parent, "call-1", 1, "ghost.jsonl")) + "\n")
        tree = self.capture()
        added = tree.capture_journal()
        self.assertEqual(len(added), 2)                       # the note is skipped
        self.assertEqual(tree.snapshot().children, (child, "ghost"))


# ---------------------------------------------------------------------------
# Gaps: every refusal is named, never silently dropped.
# ---------------------------------------------------------------------------

class CaptureGapTest(_Fixture):
    def _only_gap(self, tree):
        snap = tree.snapshot()
        self.assertEqual(len(snap.edges), 1)
        return snap.edges[0]

    def test_missing_child_is_recorded_with_a_gap(self):
        parent = new_id()
        ghost = new_id()
        tree = self.capture()
        tree.capture([launch(parent, "call-1", 0, f"{ghost}.jsonl")])
        edge = self._only_gap(tree)
        self.assertEqual(edge.gap, cap.GAP_MISSING_CHILD)
        self.assertFalse(edge.complete)
        self.assertEqual(edge.child, ghost)          # identity kept from the file name
        self.assertEqual(tree.snapshot().gaps, ((edge.record_id, cap.GAP_MISSING_CHILD),))

    def test_partial_tail_is_recorded_as_a_gap(self):
        parent = new_id()
        child = self.child(parent=parent, partial=True)
        tree = self.capture()
        tree.capture([launch(parent, "call-1", 0, f"{child}.jsonl")])
        self.assertEqual(self._only_gap(tree).gap, cap.GAP_PARTIAL_TAIL)

    def test_compacted_child_is_recorded_as_a_gap(self):
        parent = new_id()
        child = self.child(parent=parent, extra_headers=1)
        tree = self.capture()
        tree.capture([launch(parent, "call-1", 0, f"{child}.jsonl")])
        self.assertEqual(self._only_gap(tree).gap, cap.GAP_COMPACTED)

    def test_absent_parent_session_is_clean_on_17_4(self):
        parent = new_id()
        child = self.child(parent=None)      # 17.4.0 records no parentSession
        tree = self.capture(version=inv.OMP_17_4_0)
        tree.capture([launch(parent, "call-1", 0, f"{child}.jsonl")])
        edge = self._only_gap(tree)
        self.assertTrue(edge.complete)
        self.assertIsNone(edge.gap)
        self.assertEqual(edge.parent, parent)   # edge comes from the lifecycle row

    def test_foreign_workspace_is_not_our_child(self):
        parent = new_id()
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        sid = new_id()
        write_session(self.sessions / f"{sid}.jsonl", sid, elsewhere,
                      entries=[message_entry("user", "not ours")])
        tree = self.capture()
        tree.capture([launch(parent, "call-1", 0, f"{sid}.jsonl")])
        snap = tree.snapshot()
        self.assertEqual(self._only_gap(tree).gap, cap.GAP_FOREIGN_FILE)
        self.assertEqual(snap.children, ())                       # unrelated file excluded
        self.assertEqual(snap.foreign, (snap.edges[0].record_id,))

    def test_mixed_parent_is_never_silently_accepted(self):
        parent, other = new_id(), new_id()
        child = self.child(parent=other)     # header disagrees with the launch row
        tree = self.capture()
        tree.capture([launch(parent, "call-1", 0, f"{child}.jsonl")])
        edge = self._only_gap(tree)
        self.assertEqual(edge.gap, cap.GAP_MIXED_PARENT)
        self.assertFalse(edge.complete)
        self.assertEqual(edge.parent, parent)

    def test_rotation_is_recorded_on_the_same_identity(self):
        parent = new_id()
        first = self.child(parent=parent)
        second = self.child(parent=parent)
        tree = self.capture()
        tree.capture([launch(parent, "call-1", 0, f"{first}.jsonl")])
        tree.capture([launch(parent, "call-1", 0, f"{second}.jsonl")])   # same identity, new file
        snap = tree.snapshot()
        self.assertEqual(len(snap.edges), 1)
        self.assertEqual(snap.edges[0].gap, cap.GAP_ROTATED)
        self.assertEqual(snap.edges[0].child, first)      # the original identity is kept
        self.assertEqual(tree.replayed, 1)

    def test_missing_assistant_model_is_a_gap_not_an_omission(self):
        parent = new_id()
        child = self.child(parent=parent, entries=[message_entry("user", "task")])
        tree = self.capture()
        tree.capture([launch(parent, "call-1", 0, f"{child}.jsonl")])
        edge = self._only_gap(tree)
        self.assertEqual(edge.gap, cap.GAP_MODEL_UNKNOWN)
        self.assertTrue(edge.complete)          # topology whole; only the model evidence is absent
        self.assertIsNone(edge.observed_model)


# ---------------------------------------------------------------------------
# Restart: the durable journal resumes the capture.
# ---------------------------------------------------------------------------

class CaptureRestartTest(_Fixture):
    def test_restart_resumes_the_same_capture(self):
        parent = new_id()
        child = self.child(parent=parent)
        first = self.capture()
        first.capture([launch(parent, "call-1", 0, f"{child}.jsonl")])
        resumed = self.capture()
        self.assertEqual(resumed.snapshot().edges, first.snapshot().edges)
        self.assertEqual(resumed.replayed, 0)

    def test_restart_replays_without_double_counting(self):
        parent = new_id()
        child = self.child(parent=parent)
        event = launch(parent, "call-1", 0, f"{child}.jsonl")
        first = self.capture()
        first.capture([event])
        resumed = self.capture()
        self.assertEqual(resumed.capture([event]), [])       # already captured
        self.assertEqual(len(resumed.snapshot().edges), 1)
        self.assertEqual(resumed.replayed, 1)

    def test_later_row_supersedes_earlier_for_one_identity(self):
        parent = new_id()
        entry = cap.record_id(parent, "call-1", 0)
        rows = [{"record_id": entry, "child": "x", "parent": parent, "call_id": "call-1",
                 "slot": 0, "file": "x.jsonl", "name": "helper", "declared_model": "",
                 "observed_model": None, "complete": True, "gap": None},
                {"record_id": entry, "child": "x", "parent": parent, "call_id": "call-1",
                 "slot": 0, "file": "x.jsonl", "name": "helper", "declared_model": "",
                 "observed_model": None, "complete": False, "gap": cap.GAP_ROTATED}]
        (self.sessions / cap.CAPTURE_NAME).write_text(
            "".join(json.dumps(r) + "\n" for r in rows))
        snap = self.capture().snapshot()
        self.assertEqual(len(snap.edges), 1)
        self.assertEqual(snap.edges[0].gap, cap.GAP_ROTATED)   # last write wins


# ---------------------------------------------------------------------------
# Validation: malformed input is refused, never silently accepted.
# ---------------------------------------------------------------------------

class CaptureValidationTest(_Fixture):
    def test_malformed_launch_event_is_refused(self):
        for bad in ({}, {"type": "note"}, {"type": "launch"},
                    {"type": "launch", "parent": "p", "call_id": "c", "file": "f", "slot": -1},
                    {"type": "launch", "parent": "p", "call_id": "c", "file": "f", "slot": True}):
            with self.subTest(bad=bad):
                with self.assertRaises(cap.CaptureError):
                    cap.parse_launch(bad)

    def test_unknown_version_is_refused(self):
        with self.assertRaises(cap.CaptureError):
            cap.SessionTreeCapture(self.root, version="16.0.0", enrolled_roots=[self.workspace])

    def test_unknown_gap_reason_in_the_journal_is_refused(self):
        (self.sessions / cap.CAPTURE_NAME).write_text(json.dumps(
            {"record_id": "r", "child": "x", "parent": "p", "call_id": "c", "slot": 0,
             "file": "x.jsonl", "complete": False, "gap": "made-up"}) + "\n")
        with self.assertRaises(cap.CaptureError):
            self.capture()

    def test_lifecycle_json_is_read_through_the_reused_reader(self):
        # The capture adds no second parser: a settled child reads exactly as LB-1 reads it.
        parent = new_id()
        child = self.child(parent=parent, model="vendor/z")
        path = self.sessions / f"{child}.jsonl"
        header, entries = inv.read_session(path, child)
        self.assertEqual(header["id"], child)
        self.assertEqual(entries[1]["message"]["model"], "vendor/z")


if __name__ == "__main__":
    unittest.main()
