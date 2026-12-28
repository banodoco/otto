"""P2: the commit journal scopes a change identity by its ``ResourceKey``.

Two workspaces planning the identical intent must each commit on their own
key; one workspace's receipt is never replayed to the other.
"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from otto import transitions
from otto.application import (Authority, AuthorityMap, CommitJournal, ResourceGrant,
                              ResourceKey, apply, change_identity)


class JournalKeyScopeTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.db = self.root / "commit.db"
        self.keys = {name: ResourceKey(str(self.root / name), "tasks.md")
                     for name in ("ws_a", "ws_b")}
        self.auth = {name: Authority(key, "lead", "granted", "lead", 0,
                                     AuthorityMap([(key, ResourceGrant("lead", "lead"))]))
                     for name, key in self.keys.items()}

    def intent(self, calls, *, fail=False):
        def run():
            calls.append("run")
            if fail:
                raise RuntimeError("dropped")
            return "write tasks"
        return transitions.ChangeSet(
            "records", (transitions.Effect("write tasks", "change", lambda: True, run),),
            (), pending=("write tasks",))

    def test_identical_intent_commits_independently_per_workspace(self):
        journal = CommitJournal(self.db)
        a_calls, b_calls = [], []
        a = apply(self.intent(a_calls), self.auth["ws_a"], 0, journal=journal)
        self.assertEqual((a.status, a.revision, a_calls), ("committed", 1, ["run"]))

        # A's retry of its own intent replays A's receipt.
        retry = apply(self.intent(a_calls), self.auth["ws_a"], 1, journal=journal)
        self.assertTrue(retry.replayed)
        self.assertEqual((retry.revision, a_calls), (1, ["run"]))

        # B's identical intent executes on B, with B's own receipt.
        b = apply(self.intent(b_calls), self.auth["ws_b"], 0, journal=journal)
        self.assertEqual((b.status, b.revision, b_calls), ("committed", 1, ["run"]))
        self.assertFalse(b.replayed)
        self.assertEqual(b.identity, a.identity)
        self.assertEqual(journal.revision(self.keys["ws_a"]), 1)
        self.assertEqual(journal.revision(self.keys["ws_b"]), 1)

        b_retry = apply(self.intent(b_calls), self.auth["ws_b"], 1, journal=journal)
        self.assertTrue(b_retry.replayed)
        self.assertEqual(b_calls, ["run"])
        for name in ("ws_a", "ws_b"):
            record = journal.commit(a.identity, self.keys[name])
            self.assertEqual((record["state"], record["revision"]), ("applied", 1))

    def test_a_partial_commit_fences_only_its_own_workspace(self):
        journal = CommitJournal(self.db)
        a_calls, b_calls = [], []
        failed = apply(self.intent(a_calls, fail=True), self.auth["ws_a"], 0,
                       journal=journal)
        self.assertEqual(failed.status, "failed")
        fenced = apply(self.intent(a_calls), self.auth["ws_a"], 1, journal=journal)
        self.assertEqual([f.code for f in fenced.findings], ["lost-ack"])
        b = apply(self.intent(b_calls), self.auth["ws_b"], 0, journal=journal)
        self.assertEqual((b.status, b_calls), ("committed", ["run"]))
        identity = change_identity(self.intent([]))
        self.assertEqual(journal.commit(identity, self.keys["ws_a"])["state"], "pending")
        self.assertEqual(journal.commit(identity, self.keys["ws_b"])["state"], "applied")

    def test_a_ledger_unique_by_identity_alone_is_rescoped_on_open(self):
        identity = change_identity(self.intent([]))
        key_a = CommitJournal._key_id(self.keys["ws_a"])
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE keys (key TEXT PRIMARY KEY, revision INTEGER NOT NULL,"
                       " holder TEXT, generation INTEGER)")
            db.execute("CREATE TABLE commits (identity TEXT PRIMARY KEY, key TEXT NOT NULL,"
                       " revision INTEGER NOT NULL, state TEXT NOT NULL, receipt TEXT)")
            db.execute("INSERT INTO keys VALUES (?, 1, 'lead', 0)", (key_a,))
            db.execute("INSERT INTO commits VALUES (?, ?, 1, 'applied', "
                       "'{\"revision\":1,\"committed\":[\"x\"]}')", (identity, key_a))
        journal = CommitJournal(self.db)
        calls = []
        b = apply(self.intent(calls), self.auth["ws_b"], 0, journal=journal)
        self.assertEqual((b.status, calls), ("committed", ["run"]))
        a = apply(self.intent([]), self.auth["ws_a"], 1, journal=journal)
        self.assertTrue(a.replayed)
        self.assertEqual(a.committed, ("x",))


if __name__ == "__main__":
    unittest.main()
