"""LB-4: restore a managed-worker session tree on a clean machine.

Task ``session-log-backup/LB-4`` ("Restore on a clean machine"). This file
proves the operator layer in ``otto.session_logs.restore``; the archiver it
reads is LB-3's. Everything runs offline against generated fixtures: no
network, no OMP binary, no live worker, no AWS account, no credentials.

Proved here
-----------
* An operator lookup resolves by generation, workspace, session, run, task or
  attempt, from the manifest tree the pack itself carries -- never from the
  opaque generation key -- and refuses rather than guessing: nothing matched,
  a missing manifest tree and an ambiguous task are each named.
* Integrity is checked before anything is written: a clean archive plans
  clean, a missing member and a corrupt member are each detected, and a
  refused restore lands nothing.
* A destroyed home is rebuilt byte-exact, launch edges and child results
  recover, and the recovered manifest rows resolve through SR-1.
* The archive store is never written by a restore, and a dirty or foreign
  destination is refused instead of fused.
* The uncommitted tail and every refused session are disclosed, never hidden.
* The operator report, the board summary and the index are redacted through
  SR-2's ``Redactor`` while the private restored bytes stay exact.

Not proved here (missing evidence)
----------------------------------
A real bucket, real credentials and a live cross-machine move remain open
limits for the ``session-log-backup`` review stop; they are recorded, not
claimed. The archive is read offline from a local directory destination and
from the archiver's in-process S3-compatible fixture.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from otto.session_logs import archive as arch
from otto.session_logs import inventory as inv
from otto.session_logs import restore as rest


LIFECYCLE_NAME = inv.LIFECYCLE_NAME
OMP_17_4_0 = inv.OMP_17_4_0
OMP_19_6_1 = inv.OMP_19_6_1
TITLE_SLOT_BYTES = inv.TITLE_SLOT_BYTES
SECRET = "ghp_" + "A1b2C3d4E5f6G7h8I9j0"


def new_session_id():
    return str(uuid.uuid4())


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


def write_session(path, session_id, cwd, *, entries=(), partial=False,
                  parent_session=None):
    text = title_slot("fixture") + session_header(session_id, cwd,
                                                  parent_session=parent_session)
    for entry in entries:
        text += json.dumps(entry) + "\n"
    if partial:
        text = text.rstrip("\n")          # a live writer's unterminated tail
    Path(path).write_text(text)
    return Path(path)


class _Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="lb4-")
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
        # complete. The fixture materialises the child it declares.
        write_session(self.sessions / "child.jsonl", "child", self.workspace,
                      entries=[message_entry("assistant", "child ok")])
        (self.sessions / LIFECYCLE_NAME).write_text(
            json.dumps({"type": "launch", "parent": "p", "call_id": "c", "slot": 0,
                        "file": "child.jsonl"}) + "\n")

    def add_session(self, *, name=None, text="go", partial=False):
        sid = name or new_session_id()
        write_session(self.sessions / f"{sid}.jsonl", sid, self.workspace,
                      entries=[message_entry("user", text),
                               message_entry("assistant", "ok")],
                      partial=partial)
        return sid

    def add_child(self, *, name, parent_session, text="result"):
        write_session(self.sessions / name, name, self.workspace,
                      entries=[message_entry("assistant", text)],
                      parent_session=parent_session)
        return name

    def add_manifest(self, attempt_id, *, run="r-1", task="T-1", sequence=0,
                     workspace="ws-a", brief_digest=None, invocations=None,
                     missing=(), status="active"):
        path = self.sessions / "manifests" / attempt_id / f"1-{sequence}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        row = {"manifest_version": 1, "sequence": sequence, "run": run, "task": task,
               "attempt_id": attempt_id, "workspace": workspace,
               "issue": "banodoco/otto#422", "status": status,
               "brief_digest": brief_digest or "d" * 64,
               "invocations": list(invocations or ["inv-1"]),
               "missing": list(missing)}
        path.write_text(json.dumps(row) + "\n")
        return path

    def archiver(self, *, scope="ws-a", home=None, destination=None, spool=None, **kwargs):
        kwargs.setdefault("version", OMP_19_6_1)
        kwargs.setdefault("clock", lambda: 0.0)
        return arch.SessionArchiver(
            home if home is not None else self.home,
            destination if destination is not None else arch.LocalDestination(self.dest_root),
            scope=scope,
            spool=spool if spool is not None else arch.Spool(self.spool_root),
            **kwargs)

    def catalog(self, **kwargs):
        return rest.ArchiveCatalog(self.archiver(**kwargs))

    def published(self):
        archiver = self.archiver()
        receipt = archiver.checkpoint(now=0.0)
        self.assertTrue(receipt.published)
        return archiver, receipt


# ---------------------------------------------------------------------------
# Lookup: identity comes from the archive, never from its key.
# ---------------------------------------------------------------------------

class CatalogLookupTest(_Fixture):
    def test_entry_declares_the_identity_inside_the_pack(self):
        self.add_session(name="root")
        self.add_manifest("att-1", invocations=["inv-1", "inv-2"])
        _, receipt = self.published()
        entry = self.catalog().entry(receipt.generation)
        self.assertEqual(entry.attempt_ids, ("att-1",))
        self.assertEqual(entry.runs, ("r-1",))
        self.assertEqual(entry.tasks, ("T-1",))
        self.assertEqual(entry.workspaces, ("ws-a",))
        self.assertEqual(entry.brief_digests, (("att-1", "d" * 64),))
        self.assertEqual(entry.invocations, (("att-1", "inv-1"), ("att-1", "inv-2")))
        self.assertTrue(entry.manifests)

    def test_lookup_by_generation_workspace_run_task_or_attempt(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        catalog = self.catalog()
        _, receipt = self.published()
        for scope in (rest.Scope(generation=receipt.generation),
                      rest.Scope(workspace="ws-a", run="r-1"),
                      rest.Scope(task="T-1"), rest.Scope(attempt_id="att-1"),
                      rest.Scope(session="root.jsonl")):
            self.assertEqual(catalog.lookup(scope).generation, receipt.generation)

    def test_a_named_generation_still_enforces_run_task_and_attempt(self):
        self.add_session(name="root")
        self.add_manifest("att-1", run="r-1", task="T-1")
        _, receipt = self.published()
        catalog = self.catalog()
        self.assertEqual(
            catalog.lookup(rest.Scope(generation=receipt.generation, run="r-1",
                                      task="T-1", attempt_id="att-1")).generation,
            receipt.generation)
        for scope in (rest.Scope(generation=receipt.generation, run="r-nope"),
                      rest.Scope(generation=receipt.generation, task="T-nope"),
                      rest.Scope(generation=receipt.generation, attempt_id="att-nope"),
                      rest.Scope(generation=receipt.generation, session="absent.jsonl")):
            with self.subTest(scope=scope.to_dict()):
                with self.assertRaises(rest.NothingToRestore):
                    catalog.lookup(scope)

    def test_a_mixed_workspace_archive_is_refused(self):
        self.add_session(name="root")
        self.add_manifest("att-1", workspace="ws-a")
        self.add_manifest("att-2", workspace="ws-b")
        self.published()
        with self.assertRaises(rest.ForeignWorkspace):
            rest.plan_restore(self.catalog(),
                              rest.Scope(workspace="ws-a", attempt_id="att-1"))

    def test_lookup_refuses_an_unknown_run(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        self.published()
        with self.assertRaises(rest.NothingToRestore):
            self.catalog().lookup(rest.Scope(run="r-nope"))

    def test_lookup_refuses_an_archive_without_a_manifest_tree(self):
        self.add_session(name="root")           # no manifests/ tree at all
        self.published()
        with self.assertRaises(rest.NothingToRestore) as caught:
            self.catalog().lookup(rest.Scope(run="r-1"))
        self.assertIn("manifest tree", str(caught.exception))

    def test_lookup_refuses_an_ambiguous_task(self):
        self.add_session(name="root")
        self.add_manifest("att-1", task="T-1")
        archiver = self.archiver()
        archiver.checkpoint(now=0.0)
        self.add_manifest("att-2", task="T-1")   # a second attempt, same task
        archiver.checkpoint(now=1.0)
        with self.assertRaises(rest.AmbiguousRestore):
            self.catalog().lookup(rest.Scope(task="T-1"))

    def test_lookup_prefers_the_newest_complete_archive_for_one_attempt(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        archiver = self.archiver()
        first = archiver.checkpoint(now=0.0)
        self.add_session(name="second")
        second = archiver.checkpoint(now=1.0)
        entry = self.catalog().lookup(rest.Scope(attempt_id="att-1"))
        self.assertNotEqual(first.generation, second.generation)
        self.assertEqual(entry.generation, second.generation)


# ---------------------------------------------------------------------------
# Integrity: checked before anything is written.
# ---------------------------------------------------------------------------

class IntegrityTest(_Fixture):
    def _kill_object(self, archiver, generation, *, corrupt=False):
        manifest = archiver.read(generation)
        victim = next(m for m in manifest.members if m.name.endswith(".jsonl")
                      and "manifests/" not in m.name)
        path = self.dest_root / archiver._object_key(victim.sha256)
        if corrupt:
            path.write_bytes(b"x" * victim.size)
        else:
            path.unlink()
        return victim.name

    def test_a_complete_archive_plans_clean(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        archiver, receipt = self.published()
        plan = rest.plan_restore(self.catalog(), rest.Scope(workspace="ws-a"))
        self.assertTrue(plan.ok)
        self.assertTrue(plan.report.complete)
        self.assertEqual(plan.report.members, plan.report.verified)
        self.assertEqual(plan.report.attempt_ids, ("att-1",))

    def test_a_missing_member_refuses_the_restore(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        archiver, receipt = self.published()
        victim = self._kill_object(archiver, receipt.generation)
        plan = rest.plan_restore(self.catalog(), rest.Scope(workspace="ws-a"))
        self.assertFalse(plan.ok)
        self.assertIn(victim, plan.report.missing)
        target = self.root / "restored"
        with self.assertRaises(rest.IntegrityFailure):
            rest.restore_home(self.catalog(), rest.Scope(workspace="ws-a"), target)
        self.assertFalse(target.exists())        # nothing landed

    def test_a_corrupt_member_is_detected(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        archiver, receipt = self.published()
        victim = self._kill_object(archiver, receipt.generation, corrupt=True)
        report = self.catalog().inspect(self.catalog().entry(receipt.generation))
        self.assertFalse(report.ok)
        self.assertIn(victim, report.corrupt)

    def test_the_uncommitted_tail_is_disclosed(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        archiver, receipt = self.published()
        late = self.add_session(name="late")     # written after the checkpoint
        plan = rest.plan_restore(self.catalog(), rest.Scope(workspace="ws-a"),
                                 live_root=self.home)
        self.assertTrue(plan.ok)                 # the archive itself is whole
        self.assertIn(f"{late}.jsonl", plan.report.missing_tail)

    def test_a_refused_session_is_disclosed_and_still_restored(self):
        self.add_session(name="root")
        self.add_session(name="ghost", partial=True)
        self.add_manifest("att-1")
        _, receipt = self.published()
        entry = self.catalog().entry(receipt.generation)
        self.assertIn("ghost.jsonl", entry.unsettled)
        self.assertIn("ghost.jsonl", entry.member_names)

    def test_an_appended_tail_is_disclosed(self):
        root = self.add_session(name="root")
        self.add_manifest("att-1")
        self.published()
        # The live writer appends records to an existing transcript: the file
        # name is unchanged, so only a byte comparison can notice the new
        # evidence the checkpoint never committed.
        with (self.sessions / f"{root}.jsonl").open("a") as handle:
            handle.write(json.dumps(message_entry("assistant", "later")) + "\n")
        plan = rest.plan_restore(self.catalog(), rest.Scope(workspace="ws-a"),
                                 live_root=self.home)
        self.assertTrue(plan.ok)                 # the archive itself is whole
        self.assertIn(f"{root}.jsonl", plan.report.missing_tail)


# ---------------------------------------------------------------------------
# Restore: a destroyed home rebuilt on a clean machine.
# ---------------------------------------------------------------------------

class RestoreTest(_Fixture):
    def test_the_destroyed_home_is_rebuilt_exactly(self):
        root = self.add_session(name="root", text=SECRET)
        child = self.add_child(name="child.jsonl", parent_session=root)
        self.add_manifest("att-1")
        _, receipt = self.published()
        expected = {name: (self.sessions / name).read_bytes()
                    for name in (f"{root}.jsonl", child, LIFECYCLE_NAME)}
        shutil.rmtree(self.home)                 # destroy the original home
        self.assertFalse(self.home.exists())
        target = self.root / "restored"
        home = rest.restore_home(self.catalog(), rest.Scope(workspace="ws-a"), target)
        for name, data in expected.items():
            self.assertEqual((target / "sessions" / name).read_bytes(), data)
        self.assertEqual(home.report.archive_id, receipt.generation)
        self.assertEqual(home.report.verified, home.report.members)

    def test_launch_edges_and_child_results_recover(self):
        root = self.add_session(name="root")
        child_id = new_session_id()
        write_session(self.sessions / f"{child_id}.jsonl", child_id, self.workspace,
                      parent_session=root,
                      entries=[message_entry("assistant", "child result")])
        child = f"{child_id}.jsonl"
        self.add_manifest("att-1")
        self.published()
        expected_child = (self.sessions / child).read_bytes()
        expected_journal = (self.sessions / LIFECYCLE_NAME).read_bytes()
        shutil.rmtree(self.home)                 # the source is gone: rebuild blind
        target = self.root / "restored"
        rest.restore_home(self.catalog(), rest.Scope(workspace="ws-a"), target)
        restored = target / "sessions"
        self.assertEqual((restored / LIFECYCLE_NAME).read_bytes(), expected_journal)
        self.assertEqual((restored / child).read_bytes(), expected_child)
        self.assertIn("child result", (restored / child).read_text())
        # Reconstructed parentage: the reused native reader still resolves the
        # child's header and names its parent.
        header, _ = inv.read_session(restored / child, child_id)
        self.assertEqual(header.get("parentSession"), root)

    def test_recovered_manifests_resolve_through_sr1(self):
        self.add_session(name="root")
        self.add_manifest("att-1", invocations=["inv-1"])
        self.published()
        target = self.root / "restored"
        home = rest.restore_home(self.catalog(), rest.Scope(workspace="ws-a"), target)
        self.assertTrue((target / "sessions" / "manifests" / "att-1"
                         / "1-0.json").exists())
        self.assertEqual([row["attempt_id"] for row in home.manifests], ["att-1"])
        self.assertEqual(home.manifests[0]["invocations"], ["inv-1"])
        self.assertEqual(home.index["attempts"][0]["run"], "r-1")

    def test_the_store_is_only_read(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        archiver, _ = self.published()
        before = sorted(archiver.destination.keys(""))
        rest.restore_home(self.catalog(), rest.Scope(workspace="ws-a"),
                          self.root / "restored")
        self.assertEqual(sorted(archiver.destination.keys("")), before)

    def test_a_dirty_destination_is_refused(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        self.published()
        target = self.root / "restored"
        target.mkdir()
        (target / "stray.txt").write_text("not ours\n")
        with self.assertRaises(rest.RestoreError):
            rest.restore_home(self.catalog(), rest.Scope(workspace="ws-a"), target)

    def test_a_foreign_destination_is_refused(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        self.published()
        target = self.root / "restored"
        (target / "sessions" / "manifests" / "att-x").mkdir(parents=True)
        (target / "sessions" / "manifests" / "att-x" / "1-0.json").write_text(json.dumps(
            {"manifest_version": 1, "sequence": 0, "run": "r-x", "task": "T-x",
             "attempt_id": "att-x", "workspace": "ws-other",
             "issue": "banodoco/otto#422"}) + "\n")
        with self.assertRaises(rest.ForeignWorkspace):
            rest.restore_home(self.catalog(), rest.Scope(workspace="ws-a"), target)

    def test_a_scope_for_another_workspace_is_refused(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        _, receipt = self.published()
        with self.assertRaises(rest.ForeignWorkspace):
            rest.plan_restore(self.catalog(),
                              rest.Scope(generation=receipt.generation,
                                         workspace="ws-b"))

    def test_an_archive_declaring_another_workspace_is_refused(self):
        self.add_session(name="root")
        self.add_manifest("att-1", workspace="ws-other")
        self.published()
        with self.assertRaises(rest.ForeignWorkspace):
            rest.plan_restore(self.catalog(), rest.Scope(workspace="ws-a", run="r-1"))

    def test_a_guessed_generation_is_refused(self):
        self.add_session(name="root")
        self.add_manifest("att-1")
        self.published()
        with self.assertRaises(rest.NothingToRestore):
            rest.plan_restore(self.catalog(), rest.Scope(generation="0" * 32))


# ---------------------------------------------------------------------------
# Redaction: shared surfaces are masked, private bytes are exact.
# ---------------------------------------------------------------------------

class RedactionTest(_Fixture):
    def _restore(self):
        root = self.add_session(name="root", text=SECRET)
        self.add_manifest("att-1", invocations=[SECRET])
        archiver, receipt = self.published()
        late = self.add_session(name=SECRET, text="live only")
        target = self.root / "restored"
        catalog = self.catalog()
        plan = rest.plan_restore(catalog, rest.Scope(workspace="ws-a"),
                                 live_root=self.home)
        home = rest.restore_home(catalog, rest.Scope(workspace="ws-a"), target,
                                 live_root=self.home,
                                 log_path=self.root / rest.LOG_NAME,
                                 index_path=self.root / rest.INDEX_NAME)
        return root, late, plan, home

    def test_a_secret_never_reaches_a_shared_surface(self):
        _, _, plan, home = self._restore()
        report = rest.render_report(plan.report)
        summary = rest.render_board_summary(plan.report)
        index = json.dumps(home.index, sort_keys=True)
        log = (self.root / rest.LOG_NAME).read_text()
        written = (self.root / rest.INDEX_NAME).read_text()
        self.assertIn(SECRET, plan.report.invocations[0][1])   # it is really there
        self.assertIn(SECRET, plan.report.missing_tail[0])
        for surface in (report, summary, index, log, written):
            self.assertNotIn(SECRET, surface)
        self.assertIn("[redacted]", report)
        self.assertIn("[redacted]", index)

    def test_the_private_bytes_stay_exact(self):
        root, late, _, _ = self._restore()
        restored = (self.root / "restored" / "sessions" / f"{root}.jsonl").read_text()
        self.assertIn(SECRET, restored)
        self.assertNotIn("[redacted]", restored)
        self.assertFalse((self.root / "restored" / "sessions" / f"{late}.jsonl").exists())

    def test_the_report_names_the_recovery(self):
        _, _, plan, home = self._restore()
        report = rest.render_report(plan.report)
        self.assertIn(plan.entry.generation, report)
        self.assertIn("att-1", report)
        self.assertIn("objects:", report)
        self.assertEqual(home.report.verified, home.report.members)
        self.assertIn("missing tail", report)

    def test_identity_fields_are_redacted_on_shared_surfaces(self):
        # The attempt, run, task and workspace names may themselves be
        # sensitive; they must travel through the redactor on every surface.
        self.add_session(name="root")
        self.add_manifest(SECRET, run=SECRET, task=SECRET, workspace=SECRET,
                          invocations=[SECRET])
        archiver = self.archiver(scope=SECRET)
        receipt = archiver.checkpoint(now=0.0)
        self.assertTrue(receipt.published)
        catalog = rest.ArchiveCatalog(archiver)
        entry = catalog.entry(receipt.generation)
        self.assertIn(SECRET, entry.attempt_ids)         # it is really there
        self.assertIn(SECRET, entry.runs)
        self.assertIn(SECRET, entry.tasks)
        self.assertIn(SECRET, entry.workspaces)
        report = rest.render_report(catalog.inspect(entry))
        board = rest.render_board_summary(catalog.inspect(entry))
        target = self.root / "restored"
        home = rest.restore_home(catalog, rest.Scope(workspace=SECRET), target,
                                 index_path=self.root / rest.INDEX_NAME)
        index = json.dumps(home.index, sort_keys=True)
        written = (self.root / rest.INDEX_NAME).read_text()
        for surface in (report, board, index, written):
            self.assertNotIn(SECRET, surface)
        self.assertIn("[redacted]", index)


# ---------------------------------------------------------------------------
# Configuration and offline guarantees.
# ---------------------------------------------------------------------------

class ConfigurationTest(_Fixture):
    def test_a_catalog_needs_an_archiver(self):
        with self.assertRaises(rest.RestoreError):
            rest.ArchiveCatalog(object())

    def test_an_empty_scope_label_is_safe(self):
        self.assertEqual(rest.Scope().label(), "<empty>")

    def test_a_malformed_scope_is_refused(self):
        with self.assertRaises(rest.RestoreError):
            rest.Scope(workspace="")
        with self.assertRaises(rest.RestoreError):
            rest.Scope(run="bad\nrun")

    def test_module_stays_offline(self):
        source = Path(rest.__file__).read_text()
        for token in ("import socket", "import urllib", "import requests",
                      "import boto3", "http.client", "import subprocess",
                      "os.system"):
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main()
