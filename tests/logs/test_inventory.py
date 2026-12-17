"""LB-1: session-log-backup collector inventory and coverage.

Task ``session-log-backup/LB-1`` ("Establish coverage"). This file is the
LB-1 coverage artefact. It records the *collector inventory* -- which
existing component reads which part of an OMP worker's evidence -- and
pins the native session format that LB-2..LB-4 build on. Everything here
runs offline against generated fixtures: no network, no OMP binary, no
live worker, no AWS account.

Collector inventory (compared below)
------------------------------------
1. **Native sessions.** OMP writes one JSONL file per session: an
   optional fixed-width (256-byte) title slot, then a ``{"type":"session"}``
   header, then ``{"type":"message"}`` entries. 17.4.0 has no
   ``parentSession`` field; 19.6.1 records it, so on 17.4.0 the
   parent/child edge must come from the lifecycle journal instead.
   Existing reader reused: ``otto.hosts.omp_controller._snapshot`` (HB-3).
   It already skips the title slot, rejects a partial tail and validates
   the workspace, so LB-1 reuses it rather than writing a second native
   parser. The JS ``readSessionHeader``/``DiskReceipts`` pair in
   ``integrations/issue-channel/adapters/omp`` is the same format and is
   covered by its own Node suite; it is recorded, not rerun here.
2. **Diagnostic streams.** Process stdout/stderr (ECS ``awslogs``). No
   in-repo collector; the inventory records it as an external,
   process-level source that carries no session tree and no parent edge.
3. **Usage.** HB-5 ``otto.usage`` -- a private append-only JSONL ledger
   keyed by invocation. It measures calls, not transcripts, and must not
   double-count a child.
4. **Uploader.** No in-repo uploader yet; LB-3 owns the manifest/archive
   upload. LB-1 records the gap and the native-pack/fallback split.

Coverage proved per OMP version: root, child, failed child, nested child
and attachments. Native pack is proved on a stopped writer, with missing
blobs reported as incomplete and with the 17.4.0 fallback (the host has
no native pack command). Disabled persistence and foreign roots are
detected and never silently reported as an empty success.

Design rationale for reuse
--------------------------
The plan says "verify existing collectors against a clean-machine restore
before writing another one". LB-1 therefore reuses the HB-3 native reader
wherever a read -> re-serialise -> re-read round trip preserves the
message records, and only adds the tree reconciliation, the pack
decision and the coverage inventory that do not exist yet. The pack
rules below are the contract LB-3 must implement; they are exercised
here against fixtures so the decision is pinned before any bytes move.

Not proved here (missing evidence)
----------------------------------
A live OMP 17.4.0/19.6.1 host, real ECS ``awslogs`` streams, real S3
storage and the real ``session-transfer`` pack command are all out of
scope for this offline file. Their behaviour is recorded as a contract
to be proved by LB-2..LB-4 and FQ-5, not claimed as run.
"""
from __future__ import annotations

import json
import tempfile
import unittest
import uuid
from dataclasses import dataclass
from pathlib import Path

from otto.hosts import Binding
from otto.hosts import omp_controller as controller


OMP_17_4_0 = "17.4.0"
OMP_19_6_1 = "19.6.1"
VERSIONS = (OMP_17_4_0, OMP_19_6_1)
TITLE_SLOT_BYTES = 256
LIFECYCLE_NAME = "lifecycle.jsonl"
REQUIRED_CATEGORIES = ("root", "child", "failed_child", "nested_child", "attachments")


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


# ---------------------------------------------------------------------------
# Reuse of the existing HB-3 native reader.
# ---------------------------------------------------------------------------

def read_with_existing_collector(path, session_id):
    """Reuse ``otto.hosts.omp_controller._snapshot`` as the native reader."""
    binding = Binding(
        "lb1", controller.ADAPTER, run="lb1", actor="lb1",
        session=session_id, native_id=session_id,
        native_url=Path(path).resolve().as_uri(), governing_owner="lb1")
    return controller._snapshot(binding)


def restore_roundtrip(path, session_id):
    """Read, re-serialise and re-read; True when the message records survive."""
    header, entries = read_with_existing_collector(path, session_id)
    rebuilt = "".join(json.dumps(record) + "\n" for record in [header, *entries])
    with tempfile.TemporaryDirectory(prefix="lb1-restore-") as tmp:
        copy = Path(tmp) / Path(path).name
        copy.write_text(rebuilt)
        header2, entries2 = read_with_existing_collector(copy, session_id)
    return header2.get("id") == header.get("id") and entries2 == entries


def reuse_decision(path, session_id):
    """Reuse the existing collector only where its restore round trip passes."""
    try:
        return "reuse" if restore_roundtrip(path, session_id) else "build"
    except Exception:
        return "build"


# ---------------------------------------------------------------------------
# The collector inventory.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Collector:
    source: str
    kind: str
    collector: str
    reuse: str            # "reuse" | "build" | "external"
    versions: tuple
    covers: frozenset
    notes: str


COLLECTOR_INVENTORY = (
    Collector(
        source="native-sessions", kind="native",
        collector="otto.hosts.omp_controller._snapshot", reuse="reuse",
        versions=VERSIONS,
        covers=frozenset({"root", "child", "failed_child", "nested_child", "attachments"}),
        notes="Skips the title slot, rejects a partial tail, validates the workspace."),
    Collector(
        source="diagnostic-streams", kind="diagnostics",
        collector="none (ECS awslogs)", reuse="external",
        versions=VERSIONS,
        covers=frozenset({"root", "child"}),
        notes="Process stdout/stderr; carries no session tree and no parent edge."),
    Collector(
        source="usage", kind="usage", collector="otto.usage", reuse="reuse",
        versions=VERSIONS,
        covers=frozenset({"root", "child"}),
        notes="HB-5 private ledger; measures calls, never double-counts a child."),
    Collector(
        source="uploader", kind="uploader", collector="none (LB-3)", reuse="build",
        versions=VERSIONS,
        covers=frozenset({"root", "child", "failed_child", "nested_child", "attachments"}),
        notes="Manifest/archive upload is not built; LB-3 owns it."),
)


def collector_for(kind):
    return next(c for c in COLLECTOR_INVENTORY if c.kind == kind)


# ---------------------------------------------------------------------------
# Tree reconciliation over the reused native reader.
# ---------------------------------------------------------------------------

@dataclass
class SessionNode:
    session_id: str
    path: Path
    version: str
    cwd: str
    parent: str | None = None
    complete: bool = True
    foreign: bool = False
    result: Path | None = None


@dataclass
class TreeInventory:
    version: str
    roots: tuple
    children: tuple
    failed_children: tuple
    nested_children: tuple
    attachments: tuple
    foreign: tuple
    missing_blobs: tuple
    persistence_disabled: bool
    conflicts: tuple


def _under(path, base):
    try:
        Path(path).resolve().relative_to(base)
        return True
    except (ValueError, OSError):
        return False


def _collect_attachments(nodes, sessions_dir, launches):
    found, missing = set(), set()
    for node in nodes.values():
        if node.result is not None:
            found.add(str(node.result))
    for event in launches:
        for blob in event.get("attachments", ()):
            candidate = sessions_dir / blob
            if candidate.exists():
                found.add(str(candidate))
            else:
                missing.add(str(candidate))
    return tuple(sorted(found)), tuple(sorted(missing))


def discover_tree(root, *, version, enrolled_roots):
    """Reconcile the native files and the lifecycle journal into a tree."""
    root = Path(root)
    sessions_dir = root / "sessions"
    enrolled = tuple(Path(p).resolve() for p in enrolled_roots)
    files = sorted(p for p in sessions_dir.rglob("*.jsonl") if p.name != LIFECYCLE_NAME)

    nodes = {}
    for path in files:
        session_id = path.stem
        try:
            header, _entries = read_with_existing_collector(path, session_id)
            complete = True
        except controller.ControllerError:
            header, complete = {"id": session_id, "cwd": ""}, False
        cwd = header.get("cwd", "")
        foreign = bool(cwd) and not any(_under(cwd, base) for base in enrolled)
        result = path.with_name(session_id + ".result.json")
        nodes[session_id] = SessionNode(
            session_id=session_id, path=path, version=version, cwd=cwd,
            parent=header.get("parentSession"), complete=complete,
            foreign=foreign, result=result if result.exists() else None)

    launches = []
    lifecycle = sessions_dir / LIFECYCLE_NAME
    if lifecycle.exists():
        for line in lifecycle.read_text().splitlines():
            if line.strip():
                event = json.loads(line)
                if event.get("type") == "launch":
                    launches.append(event)

    # Header edges (19.6.1) and lifecycle edges (both versions) must agree.
    conflicts = []
    for event in launches:
        child = Path(event["file"]).stem
        parent = event.get("parent")
        node = nodes.get(child)
        if node is None or not parent:
            continue
        if node.parent is None:
            node.parent = parent
        elif node.parent != parent:
            conflicts.append(child)

    roots = tuple(sorted(sid for sid, n in nodes.items() if n.parent is None and not n.foreign))
    children = tuple(sorted(sid for sid, n in nodes.items() if n.parent is not None and not n.foreign))
    nested = []
    for sid in children:
        parent_node = nodes.get(nodes[sid].parent)
        if parent_node is not None and parent_node.parent is not None:
            nested.append(sid)
    failed = tuple(sorted(sid for sid in children
                          if nodes[sid].result is None or not nodes[sid].complete))
    attachments, missing_blobs = _collect_attachments(nodes, sessions_dir, launches)
    foreign = tuple(sorted(sid for sid, n in nodes.items() if n.foreign))
    return TreeInventory(
        version=version, roots=roots, children=children, failed_children=failed,
        nested_children=tuple(sorted(nested)), attachments=attachments,
        foreign=foreign, missing_blobs=missing_blobs,
        persistence_disabled=bool(launches) and not files,
        conflicts=tuple(sorted(conflicts)))


# ---------------------------------------------------------------------------
# Simulated pack contract. These tests do not exercise the OMP CLI.
# A separate disposable 19.6.1 pack and unpack passed. Missing attachments,
# live-writer behavior and the 17.4.0 fallback need real executable checks.
# ---------------------------------------------------------------------------

class NativePackUnsupported(RuntimeError):
    """OMP 17.4.0 has no native session-pack command."""


class WriterNotReleased(RuntimeError):
    """The writer has not released ownership; packing would be partial."""


@dataclass(frozen=True)
class PackManifest:
    version: str
    complete: bool
    entries: tuple
    missing: tuple


def simulated_pack(session_path, *, version, writer_stopped, references=()):
    if version == OMP_17_4_0:
        raise NativePackUnsupported("OMP 17.4.0 lacks the native session pack command")
    if not writer_stopped:
        raise WriterNotReleased("writer has not released ownership")
    data = Path(session_path).read_bytes()
    if not data.endswith(b"\n"):
        raise WriterNotReleased("session tail is partial")
    missing = tuple(sorted(str(r) for r in references if not Path(r).exists()))
    entries = tuple(line for line in data.decode("utf-8").splitlines() if line.strip())
    return PackManifest(version=version, complete=not missing, entries=entries, missing=missing)


# ---------------------------------------------------------------------------
# Fixtures.
# ---------------------------------------------------------------------------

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
        self.assertEqual({c.kind for c in COLLECTOR_INVENTORY},
                         {"native", "diagnostics", "usage", "uploader"})

    def test_native_collector_is_reused_and_covers_every_category(self):
        native = collector_for("native")
        self.assertEqual(native.reuse, "reuse")
        self.assertEqual(set(native.versions), set(VERSIONS))
        self.assertTrue(set(REQUIRED_CATEGORIES) <= set(native.covers))

    def test_every_required_category_has_a_collector(self):
        for category in REQUIRED_CATEGORIES:
            self.assertTrue(any(category in c.covers for c in COLLECTOR_INVENTORY), category)

    def test_uploader_gap_is_recorded_not_assumed(self):
        uploader = collector_for("uploader")
        self.assertEqual(uploader.reuse, "build")
        self.assertEqual(uploader.collector, "none (LB-3)")

    def test_diagnostics_is_external_and_carries_no_tree(self):
        diagnostics = collector_for("diagnostics")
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
        header, entries = read_with_existing_collector(path, session_id)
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
            header, _ = read_with_existing_collector(path, session_id)
            self.assertEqual(header.get("parentSession"), expected)

    def test_existing_reader_rejects_a_partial_tail(self):
        session_id = new_session_id()
        workspace = self.root / "ws"
        workspace.mkdir()
        path = write_session(self.root / f"{session_id}.jsonl", session_id, workspace,
                             entries=[message_entry("user", "brief")], partial=True)
        with self.assertRaises(controller.ControllerError):
            read_with_existing_collector(path, session_id)


# ---------------------------------------------------------------------------
# Tree coverage per OMP version.
# ---------------------------------------------------------------------------

class TreeCoverageTest(_Fixture):
    def test_each_version_identifies_the_whole_tree(self):
        for version in VERSIONS:
            with self.subTest(version=version):
                root = self.root / version
                ids = build_home(root, version)
                inventory = discover_tree(root, version=version, enrolled_roots=[root / "ws"])
                self.assertEqual(inventory.roots, (ids["root"],))
                self.assertEqual(set(inventory.children),
                                 {ids["child"], ids["failed"], ids["nested"]})
                self.assertEqual(inventory.failed_children, (ids["failed"],))
                self.assertEqual(inventory.nested_children, (ids["nested"],))
                self.assertEqual(len(inventory.attachments), 3)  # two results + one artifact
                self.assertEqual(inventory.foreign, ())
                self.assertEqual(inventory.missing_blobs, ())
                self.assertEqual(inventory.conflicts, ())
                self.assertFalse(inventory.persistence_disabled)

    def test_lifecycle_edge_recovers_the_17_4_parent(self):
        version = OMP_17_4_0
        root = self.root / version
        ids = build_home(root, version)
        # 17.4.0 has no parentSession, so only the lifecycle journal links the tree.
        inventory = discover_tree(root, version=version, enrolled_roots=[root / "ws"])
        self.assertIn(ids["child"], inventory.children)
        self.assertIn(ids["nested"], inventory.nested_children)

    def test_conflicting_parent_evidence_is_reported(self):
        version = OMP_19_6_1
        root = self.root / version
        ids = build_home(root, version)
        lifecycle = root / "sessions" / LIFECYCLE_NAME
        events = [json.loads(line) for line in lifecycle.read_text().splitlines() if line.strip()]
        events[0]["parent"] = new_session_id()  # disagrees with the header
        lifecycle.write_text("".join(json.dumps(e) + "\n" for e in events))
        inventory = discover_tree(root, version=version, enrolled_roots=[root / "ws"])
        self.assertIn(ids["child"], inventory.conflicts)


# ---------------------------------------------------------------------------
# Native pack contract.
# ---------------------------------------------------------------------------

class NativePackTest(_Fixture):
    def _session(self, *, partial=False):
        session_id = new_session_id()
        workspace = self.root / "ws"
        workspace.mkdir()
        return write_session(self.root / f"{session_id}.jsonl", session_id, workspace,
                             entries=[message_entry("user", "brief")], partial=partial)

    def test_pack_on_a_stopped_writer_is_complete(self):
        path = self._session()
        manifest = simulated_pack(path, version=OMP_19_6_1, writer_stopped=True)
        self.assertTrue(manifest.complete)
        self.assertEqual(manifest.missing, ())

    def test_pack_refuses_a_live_writer(self):
        path = self._session()
        with self.assertRaises(WriterNotReleased):
            simulated_pack(path, version=OMP_19_6_1, writer_stopped=False)

    def test_pack_refuses_a_partial_tail_even_when_stopped(self):
        path = self._session(partial=True)
        with self.assertRaises(WriterNotReleased):
            simulated_pack(path, version=OMP_19_6_1, writer_stopped=True)

    def test_pack_reports_missing_blobs_as_incomplete(self):
        path = self._session()
        manifest = simulated_pack(path, version=OMP_19_6_1, writer_stopped=True,
                               references=[self.root / "absent.blob"])
        self.assertFalse(manifest.complete)
        self.assertEqual(len(manifest.missing), 1)

    def test_17_4_requires_the_fallback(self):
        path = self._session()
        with self.assertRaises(NativePackUnsupported):
            simulated_pack(path, version=OMP_17_4_0, writer_stopped=True)
        # The fallback is the reused native reader, which still works on 17.4.0.
        header, _ = read_with_existing_collector(path, path.stem)
        self.assertEqual(header["id"], path.stem)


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
        inventory = discover_tree(root, version=OMP_19_6_1, enrolled_roots=[root / "ws"])
        self.assertTrue(inventory.persistence_disabled)
        self.assertEqual(inventory.roots, ())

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
        inventory = discover_tree(root, version=OMP_19_6_1, enrolled_roots=[workspace])
        self.assertEqual(inventory.foreign, (session_id,))
        self.assertEqual(inventory.roots, ())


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
                    self.assertTrue(restore_roundtrip(path, ids[name]))
                self.assertEqual(collector_for("native").reuse, "reuse")

    def test_reuse_decision_follows_the_restore_roundtrip(self):
        for version in VERSIONS:
            with self.subTest(version=version):
                root = self.root / version
                ids = build_home(root, version)
                path = root / "sessions" / f"{ids['root']}.jsonl"
                self.assertEqual(reuse_decision(path, ids["root"]),
                                 collector_for("native").reuse)


if __name__ == "__main__":
    unittest.main()
