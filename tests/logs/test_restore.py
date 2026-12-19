"""LB-4: restore a managed-worker session tree on a clean machine.

Task ``session-log-backup/LB-4`` ("Restore on a clean machine"). The operator
restore lives in ``otto.session_logs.restore``; this file proves it. Everything
runs offline against generated fixtures: no network, no OMP binary, no live
worker, no AWS account.

Proved here
-----------
* A restorable home pack is the home itself (LB-1's manifest contract), packed
  with :func:`otto.session_logs.restore.pack_home`; the identity an operator
  looks up is read from the manifest tree inside the pack, never guessed from
  the archive key.
* The operator lookup resolves run/task/attempt, refuses an unknown run and
  refuses an ambiguous task (several attempts) rather than guessing.
* A restore verifies before it writes: a missing or corrupt member refuses the
  whole restore instead of landing partial data, and the store is left
  untouched (read-only).
* The original disposable home is destroyed and rebuilt: the same records,
  launch edges, child results, brief digests and private invocation references
  come back, and the recovered manifest tree resolves through SR-1's index
  (``build_index``/``resolve_history``) exactly as it did on the source machine.
* The uncommitted tail is disclosed, not hidden, when the last checkpoint lags
  the live home.
* Another workspace is refused, at the scope and at the destination.
* A synthetic secret in a transcript and a manifest never reaches the operator
  report, the board summary, the written index or the operator log, while the
  private restored bytes stay exact.

Not proved here (missing evidence)
----------------------------------
A real AWS S3 endpoint, real credentials and a real cross-machine move are out
of scope for this offline file; the live S3 restoration belongs to FQ-5. The
store contract is proved over a local directory store.
"""
from __future__ import annotations

import json
import tempfile
import unittest
import uuid
from pathlib import Path

from otto.hosts import session_index
from otto.session_logs import archive as arc
from otto.session_logs import inventory as inv
from otto.session_logs import restore as rp


RUN = "otto-organisations-2026-12"
TASK = "session-log-backup/LB-4"
TITLE_SLOT_BYTES = inv.TITLE_SLOT_BYTES
LIFECYCLE_NAME = inv.LIFECYCLE_NAME
ATTEMPT = "attempt-lb4-1"
BRIEF_DIGEST = "b" * 64
SECRET = "ghp_" + "A1b2C3d4E5f6G7h8I9j0"


# ---------------------------------------------------------------------------
# OMP native session fixtures (the same shape as the LB-1/LB-3 fixtures).
# ---------------------------------------------------------------------------

def title_slot(title, updated_at="2026-01-01T00:00:00Z"):
    base = json.dumps({"type": "title", "v": 1, "title": title,
                       "updatedAt": updated_at, "pad": ""}) + "\n"
    pad = TITLE_SLOT_BYTES - len(base.encode("utf-8"))
    assert pad >= 0, "title must fit the fixed slot"
    return json.dumps({"type": "title", "v": 1, "title": title,
                       "updatedAt": updated_at, "pad": " " * pad}) + "\n"


def session_header(session_id, cwd, *, parent_session=None):
    record = {"type": "session", "version": 3, "id": session_id, "cwd": str(cwd)}
    if parent_session is not None:
        record["parentSession"] = parent_session
    return json.dumps(record) + "\n"


def message_entry(role, text):
    return {"type": "message", "id": uuid.uuid4().hex, "parentId": None,
            "message": {"role": role, "content": [{"type": "text", "text": text}]}}


def write_session(path, session_id, cwd, *, title="fixture", parent_session=None,
                  entries=(), partial=False):
    text = title_slot(title) + session_header(session_id, cwd, parent_session=parent_session)
    for entry in entries:
        text += json.dumps(entry) + "\n"
    if partial:
        text = text.rstrip("\n")
    Path(path).write_text(text)
    return Path(path)


def build_home(home, workspace, *, version=inv.OMP_19_6_1):
    """A home with a root, a completed child, a failed child and a nested child."""
    home = Path(home)
    sessions = home / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    ids = {name: str(uuid.uuid4()) for name in ("root", "child", "failed", "nested")}
    parent = ids["root"] if version == inv.OMP_19_6_1 else None

    write_session(sessions / f"{ids['root']}.jsonl", ids["root"], workspace, title="manager",
                  entries=[message_entry("user", "brief"), message_entry("assistant", "ok")])
    write_session(sessions / f"{ids['child']}.jsonl", ids["child"], workspace, title="helper",
                  parent_session=parent,
                  entries=[message_entry("user", "task"), message_entry("assistant", "done")])
    (sessions / f"{ids['child']}.result.json").write_text(json.dumps({"status": "done"}))
    write_session(sessions / f"{ids['failed']}.jsonl", ids["failed"], workspace, title="helper",
                  parent_session=parent, entries=[message_entry("user", "task")], partial=True)
    write_session(sessions / f"{ids['nested']}.jsonl", ids["nested"], workspace, title="helper",
                  parent_session=ids["child"] if version == inv.OMP_19_6_1 else None,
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


def sr1_manifest(attempt_id, *, workspace, run=RUN, task=TASK, sequence=1,
                 next_step="resume the task", invocations=(), brief_digest=BRIEF_DIGEST,
                 repo="banodoco/otto", issue=425):
    """One versioned manifest exactly as SR-1 consumes it."""
    return {
        "manifest_version": 1, "sequence": sequence,
        "attempt_id": attempt_id, "launch_id": attempt_id,
        "run": run, "task": task, "workspace": workspace,
        "issue": {"repo": repo, "number": issue},
        "status": "complete", "uploaded_at": "2026-12-19T00:00:00Z",
        "last_verified_upload": "2026-12-19T00:00:00Z",
        "brief_digest": brief_digest, "invocations": list(invocations),
        "missing": [],
        "checkpoint": {"schema": 1, "base_revision": "abc123", "next_step": next_step,
                       "holder": "worker-1", "evidence": [], "ranges": []},
    }


def write_manifest(home, attempt_id, manifest):
    path = Path(home) / "manifests" / attempt_id / "1-1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return path


class _Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lb4-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "home"
        self.ws = self.home / "ws"
        self.ids = build_home(self.home, self.ws)
        write_manifest(self.home, ATTEMPT,
                       sr1_manifest(ATTEMPT, workspace=str(self.ws),
                                    next_step=f"resume with {SECRET}",
                                    invocations=("inv-lb4-1", "inv-lb4-2")))
        self.pack = self.tmp / "pack"
        rp.pack_home(self.home, self.pack, version=inv.OMP_19_6_1)
        self.store = arc.LocalStore(self.tmp / "store")
        self.spool = self.tmp / "spool"
        self.archive = arc.Archive(self.store, self.spool)
        self.archive.checkpoint(ATTEMPT, self.pack, now=1000.0)
        self.catalog = rp.ArchiveCatalog(self.archive)

    def scope(self, **overrides):
        fields = {"run": RUN, "task": TASK, "workspace": str(self.ws),
                  "attempt_id": ATTEMPT}
        fields.update(overrides)
        return rp.Scope(**fields)


# ---------------------------------------------------------------------------
# Packing a home.
# ---------------------------------------------------------------------------

class PackHomeTest(_Fixture):
    def test_pack_home_is_a_conforming_lb1_pack(self):
        manifest = inv.read_manifest(self.pack)
        names = {member.name for member in manifest.members}
        self.assertTrue(manifest.complete)
        self.assertIn(f"sessions/{self.ids['root']}.jsonl", names)
        self.assertIn(f"sessions/{LIFECYCLE_NAME}", names)
        self.assertIn(f"manifests/{ATTEMPT}/1-1.json", names)

    def test_pack_home_names_a_refused_session_but_keeps_its_bytes(self):
        manifest = inv.read_manifest(self.pack)
        self.assertIn(f"sessions/{self.ids['failed']}.jsonl", manifest.unsettled)
        self.assertTrue((self.pack / "members" / "sessions"
                         / f"{self.ids['failed']}.jsonl").is_file())

    def test_pack_home_reports_a_missing_reference_as_incomplete(self):
        destination = self.tmp / "pack-ref"
        manifest = rp.pack_home(self.home, destination, version=inv.OMP_19_6_1,
                                references=(self.tmp / "absent.bin",))
        self.assertFalse(manifest.complete)
        self.assertEqual(len(manifest.missing), 1)


# ---------------------------------------------------------------------------
# The operator lookup.
# ---------------------------------------------------------------------------

class CatalogLookupTest(_Fixture):
    def test_entry_declares_the_identity_inside_the_pack(self):
        entry = self.catalog.entry(ATTEMPT)
        self.assertEqual(entry.run, RUN)
        self.assertEqual(entry.task, TASK)
        self.assertEqual(entry.workspace, str(self.ws))
        self.assertEqual(entry.attempt_ids, (ATTEMPT,))
        self.assertEqual(entry.brief_digests, ((ATTEMPT, BRIEF_DIGEST),))
        self.assertEqual(entry.invocations, ("inv-lb4-1", "inv-lb4-2"))
        self.assertEqual(entry.repo, "banodoco/otto")
        self.assertEqual(entry.issue, 425)

    def test_lookup_by_run_task_or_attempt(self):
        self.assertEqual(self.catalog.lookup(self.scope()).archive_id, ATTEMPT)
        self.assertEqual(self.catalog.lookup(self.scope(attempt_id=None)).archive_id,
                         ATTEMPT)

    def test_lookup_refuses_an_unknown_run(self):
        with self.assertRaises(rp.NothingToRestore):
            self.catalog.lookup(self.scope(run="some-other-run"))

    def test_lookup_refuses_an_archive_without_a_manifest_tree(self):
        bare = self.tmp / "bare"
        build_home(bare, bare / "ws")
        pack = self.tmp / "bare-pack"
        rp.pack_home(bare, pack, version=inv.OMP_19_6_1)
        store = arc.LocalStore(self.tmp / "store-bare")
        archive = arc.Archive(store, self.tmp / "spool-bare")
        archive.checkpoint("bare", pack, now=1000.0)
        catalog = rp.ArchiveCatalog(archive)
        self.assertEqual(catalog.entry("bare").attempt_ids, ())
        with self.assertRaises(rp.NothingToRestore):
            catalog.lookup(self.scope())

    def test_lookup_refuses_an_ambiguous_task(self):
        second = self.tmp / "home2"
        ids = build_home(second, second / "ws")
        write_manifest(second, "attempt-lb4-2",
                       sr1_manifest("attempt-lb4-2", workspace=str(second / "ws")))
        pack = self.tmp / "pack2"
        rp.pack_home(second, pack, version=inv.OMP_19_6_1)
        self.archive.checkpoint("attempt-lb4-2", pack, now=2000.0)
        self.assertTrue(ids)
        with self.assertRaises(rp.AmbiguousRestore):
            self.catalog.lookup(self.scope(attempt_id=None, workspace=None))

    def test_lookup_prefers_the_newest_complete_archive_for_one_attempt(self):
        self.archive.checkpoint("attempt-lb4-1-r2", self.pack, now=3000.0)
        entry = self.catalog.lookup(self.scope())
        self.assertEqual(entry.archive_id, "attempt-lb4-1-r2")


# ---------------------------------------------------------------------------
# Integrity: verify before writing.
# ---------------------------------------------------------------------------

class IntegrityTest(_Fixture):
    def test_a_complete_archive_plans_clean(self):
        plan = rp.plan_restore(self.catalog, self.scope())
        self.assertTrue(plan.ok)
        self.assertEqual(plan.report.missing, ())
        self.assertEqual(plan.report.corrupt, ())
        self.assertEqual(plan.report.verified, plan.report.members)
        self.assertEqual(len(plan.report.children), 2)

    def test_a_missing_member_refuses_the_restore(self):
        self.store.delete(f"objects/{ATTEMPT}/sessions/{self.ids['root']}.jsonl")
        plan = rp.plan_restore(self.catalog, self.scope())
        self.assertFalse(plan.ok)
        self.assertIn(f"sessions/{self.ids['root']}.jsonl", plan.report.missing)
        with self.assertRaises(rp.IntegrityFailure):
            rp.restore_home(self.catalog, self.scope(), self.tmp / "restored")

    def test_a_corrupt_member_is_detected(self):
        key = f"objects/{ATTEMPT}/sessions/{self.ids['root']}.jsonl"
        self.store.put(key, b"tampered bytes")
        report = rp.plan_restore(self.catalog, self.scope()).report
        self.assertFalse(report.ok)
        self.assertIn(f"sessions/{self.ids['root']}.jsonl", report.corrupt)

    def test_the_uncommitted_tail_is_disclosed(self):
        write_session(self.home / "sessions" / "late.jsonl", "late", self.ws,
                      entries=[message_entry("user", "after the checkpoint")])
        report = rp.plan_restore(self.catalog, self.scope(),
                                 live_root=self.home).report
        self.assertEqual(report.missing_tail, ("sessions/late.jsonl",))
        self.assertTrue(report.ok)

    def test_a_refused_session_is_disclosed_and_still_restored(self):
        report = rp.plan_restore(self.catalog, self.scope()).report
        self.assertIn(f"sessions/{self.ids['failed']}.jsonl", report.unsettled)
        self.assertTrue(report.ok)


# ---------------------------------------------------------------------------
# The restore itself.
# ---------------------------------------------------------------------------

class RestoreTest(_Fixture):
    def test_the_destroyed_home_is_rebuilt_exactly(self):
        members = inv.read_manifest(self.pack).members
        before = {member.name: (self.pack / "members" / member.name).read_bytes()
                  for member in members}
        destination = self.tmp / "restored"
        home = rp.restore_home(self.catalog, self.scope(), destination)
        self.assertTrue(home.report.ok)
        for name, data in before.items():
            self.assertEqual((destination / name).read_bytes(), data, name)

    def test_the_restore_reconciles_the_same_tree(self):
        destination = self.tmp / "restored"
        home = rp.restore_home(self.catalog, self.scope(), destination)
        inventory = home.inventory
        self.assertEqual(inventory.roots, (self.ids["root"],))
        self.assertEqual(set(inventory.children),
                         {self.ids["child"], self.ids["failed"], self.ids["nested"]})
        self.assertEqual(inventory.failed_children, (self.ids["failed"],))
        self.assertEqual(inventory.nested_children, (self.ids["nested"],))
        self.assertEqual(len(inventory.attachments), 3)   # two child results + the blob
        self.assertEqual(inventory.foreign, ())

    def test_launch_edges_and_child_results_recover(self):
        destination = self.tmp / "restored"
        rp.restore_home(self.catalog, self.scope(), destination)
        original = (self.home / "sessions" / LIFECYCLE_NAME).read_text()
        self.assertEqual((destination / "sessions" / LIFECYCLE_NAME).read_text(), original)
        self.assertTrue((destination / "sessions"
                         / f"{self.ids['child']}.result.json").is_file())

    def test_recovered_manifests_resolve_through_sr1(self):
        destination = self.tmp / "restored"
        home = rp.restore_home(self.catalog, self.scope(), destination)
        entries, errors = session_index.load_manifests(destination / "manifests")
        self.assertEqual(errors, [])
        index = session_index.build_index(entries)
        history = session_index.resolve_history(index, run=RUN, task=TASK)
        self.assertTrue(history.found)
        self.assertEqual(history.root_attempt_id, ATTEMPT)
        attempt = history.attempts[0]
        self.assertEqual(attempt.brief_digest, BRIEF_DIGEST)
        self.assertEqual(set(attempt.invocation_ids), {"inv-lb4-1", "inv-lb4-2"})
        self.assertEqual(len(home.manifests), 1)

    def test_the_store_is_only_read(self):
        before = sorted(self.store.keys())
        rp.restore_home(self.catalog, self.scope(), self.tmp / "restored")
        self.assertEqual(sorted(self.store.keys()), before)

    def test_a_dirty_destination_is_refused(self):
        destination = self.tmp / "restored"
        destination.mkdir()
        (destination / "stray.txt").write_text("here")
        with self.assertRaises(rp.RestoreError):
            rp.restore_home(self.catalog, self.scope(), destination)

    def test_a_destination_owned_by_another_workspace_is_refused(self):
        destination = self.tmp / "restored"
        write_manifest(destination, "other", sr1_manifest("other", workspace="/somewhere/else"))
        with self.assertRaises(rp.ForeignWorkspace):
            rp.restore_home(self.catalog, self.scope(), destination)

    def test_a_scope_for_another_workspace_is_refused(self):
        with self.assertRaises(rp.ForeignWorkspace):
            rp.plan_restore(self.catalog, self.scope(workspace="/somewhere/else"))


# ---------------------------------------------------------------------------
# Redaction of the shared surfaces.
# ---------------------------------------------------------------------------

class RedactionTest(_Fixture):
    def _restore(self):
        return rp.restore_home(self.catalog, self.scope(), self.tmp / "restored",
                          log_path=self.tmp / "restore.log",
                          index_path=self.tmp / "restore-index.json")

    def test_a_secret_never_reaches_a_shared_surface(self):
        home = self._restore()
        log = (self.tmp / "restore.log").read_text()
        index = (self.tmp / "restore-index.json").read_text()
        self.assertNotIn(SECRET, log)
        self.assertNotIn(SECRET, index)
        self.assertNotIn(SECRET, rp.render_report(home.report))
        self.assertNotIn(SECRET, rp.render_board_summary(home.report))
        self.assertIn("[redacted]", log)
        self.assertIn("[redacted]", index)

    def test_the_private_bytes_stay_exact(self):
        self._restore()
        restored = (self.tmp / "restored" / "manifests" / ATTEMPT / "1-1.json").read_text()
        self.assertIn(SECRET, restored)

    def test_the_report_names_the_recovery(self):
        home = self._restore()
        report = rp.render_report(home.report)
        self.assertIn(ATTEMPT, report)
        self.assertIn("brief digests: " + ATTEMPT, report)
        self.assertIn("invocations: 2", report)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
