"""P2-6: the commit boundary enforces scope, custody, policy and a durable fence.

Deterministic and tempdir-isolated; no network. Each test is one red-to-green
refusal or reconciliation of ``application.apply`` that RS2 round 1 found
missing: permission/resource scope was asserted not enforced (F2) and the
default journal forgot every call while identity hashed effect labels alone (F3).
"""
import tempfile
import unittest
from pathlib import Path

from otto import transitions
from otto.application import (Authority, AuthorityMap, CommitJournal, ResourceGrant,
                              ResourceKey, apply, change_identity)
from otto.permissions import parse_permissions


def write_effect(path: Path, payload: bytes, calls: list, *, name=None, target=None,
                 verify=None, bind_payload=False):
    """A bound change writing ``payload`` to ``path`` and recording its run.

    ``target`` / ``verify`` / ``bind_payload`` are only forwarded when supplied,
    so the same helper runs against the pre-fix base for the refusal families the
    base could already express — the RED control is then a wrong outcome, not a
    missing keyword.
    """
    label = name or f"rewrite {path.name}"

    def needed():
        return not path.exists() or path.read_bytes() != payload

    def run():
        calls.append(label)
        path.write_bytes(payload)
        return label

    bound = {}
    if target is not None:
        bound["target"] = target
    if verify is not None:
        bound["verify"] = verify
    if bind_payload:
        bound["payload"] = payload.decode()
    return transitions.Effect(label, "change", needed, run, **bound)


def post_effect(url: str, calls: list, *, target=None):
    def run():
        calls.append(f"post {url}")
        return url

    bound = {} if target is None else {"target": target}
    return transitions.Effect(f"post {url}", "post", lambda: True, run, **bound)


def granted_ledger(**over):
    rule = {"id": "grant", "actor": "lead", "action": "work.start",
            "decision": "go", "notify": "silent"}
    rule.update(over)
    return parse_permissions({"default": "ask_lead", "rules": [rule]})


class CommitBoundaryTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.key = ResourceKey("example", "tasks.md")
        self.map = AuthorityMap([(self.key, ResourceGrant("lead"))])

    def change_set(self, built, *, transition="records", pending=None, root=None,
                   satisfied=()):
        names = tuple(e.name for e in built) if pending is None else tuple(pending)
        extra = {} if root is None else {"root": root}
        return transitions.ChangeSet(transition, tuple(built), (), pending=names,
                                     satisfied=tuple(satisfied), **extra)

    # -- F3: the journal is durable and every affected key is fenced ----------

    def test_an_ordinary_three_argument_call_uses_a_durable_ledger(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []
        change = self.change_set([write_effect(path, b"b\n", calls)], root=self.root)
        first = apply(change, Authority(self.key, "lead", "granted", map=self.map), 0)
        self.assertEqual(first.status, "committed")
        self.assertEqual(calls, ["rewrite tasks.md"])
        self.assertTrue((self.root / ".otto" / "commit.db").exists(),
                        "the three-argument call must resolve a durable ledger")
        # A fresh process reopens the same ledger and reconciles, never re-writes.
        replay = apply(change, Authority(self.key, "lead", "granted", map=self.map), 1)
        self.assertTrue(replay.replayed)
        self.assertEqual(calls, ["rewrite tasks.md"])

    def test_a_session_without_a_resolvable_ledger_fails_closed(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []
        change = self.change_set([write_effect(path, b"b\n", calls)], root=None)
        refusal = apply(change, Authority(self.key, "lead", "granted", map=self.map), 0)
        self.assertEqual([f.code for f in refusal.findings], ["no-journal"])
        self.assertEqual(calls, [])
        self.assertEqual(path.read_bytes(), b"a\n")

    def test_a_competing_distinct_pending_intent_is_refused(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")

        def boom():
            raise RuntimeError("provider dropped")

        first = transitions.ChangeSet(
            "records", (transitions.Effect("write one", "change", lambda: True, boom),),
            (), pending=("write one",), root=self.root)
        ledger = CommitJournal.resolve(self.root)
        result = apply(first, Authority(self.key, "lead", "granted", map=self.map), 0,
                       journal=ledger)
        self.assertEqual(result.status, "failed")

        calls = []
        rival = self.change_set([write_effect(path, b"c\n", calls)], transition="other",
                                root=self.root)
        refusal = apply(rival, Authority(self.key, "lead", "granted", map=self.map), 0,
                        journal=ledger)
        self.assertEqual(refusal.status, "refused")
        self.assertEqual([f.code for f in refusal.findings], ["stale-revision"])
        self.assertEqual(calls, [])

    def test_an_out_of_band_edit_is_refused_at_mutation(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []

        def verify():
            return None if path.read_bytes() == b"a\n" else "the target changed after planning"

        effect = write_effect(path, b"b\n", calls, verify=verify)
        path.write_bytes(b"a\nhi\n")  # an out-of-band edit between plan and commit
        change = self.change_set([effect], root=self.root)
        refusal = apply(change, Authority(self.key, "lead", "granted", map=self.map), 0,
                        journal=CommitJournal.resolve(self.root))
        self.assertEqual([f.code for f in refusal.findings], ["target-changed"])
        self.assertEqual(calls, [])
        self.assertEqual(path.read_bytes(), b"a\nhi\n")

    def test_two_payloads_under_one_label_are_distinct_intents(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        first_calls, second_calls = [], []
        first = self.change_set([write_effect(path, b"b\n", first_calls, bind_payload=True)],
                                root=self.root)
        second = self.change_set([write_effect(path, b"c\n", second_calls, bind_payload=True)],
                                 root=self.root)
        self.assertNotEqual(change_identity(first), change_identity(second),
                            "payload must bind the durable intent identity")
        ledger = CommitJournal.resolve(self.root)
        authority = Authority(self.key, "lead", "granted", map=self.map)
        self.assertEqual(apply(first, authority, 0, journal=ledger).status, "committed")
        again = apply(second, authority, 1, journal=ledger)
        self.assertEqual(again.status, "committed")
        self.assertFalse(again.replayed)
        self.assertEqual(first_calls, ["rewrite tasks.md"])
        self.assertEqual(second_calls, ["rewrite tasks.md"])
        self.assertEqual(path.read_bytes(), b"c\n")

    # -- F2: scope, custody and policy are enforced before the first mutation --

    def test_an_omitted_or_stale_generation_is_refused(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        generation = ResourceGrant("lead", "lead", generation=2)
        guard_map = AuthorityMap([(self.key, generation)])
        for authority, code in (
                (Authority(self.key, "lead", "granted", "lead", None, guard_map),
                 "missing-generation"),
                (Authority(self.key, "lead", "granted", "lead", 1, guard_map),
                 "stale-generation")):
            with self.subTest(code=code):
                calls = []
                change = self.change_set([write_effect(path, b"b\n", calls)], root=self.root)
                refusal = apply(change, authority, 0, journal=self.root / "c.db")
                self.assertEqual([f.code for f in refusal.findings], [code])
                self.assertEqual(calls, [])
                self.assertEqual(path.read_bytes(), b"a\n")

    def test_an_omitted_holder_is_refused(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []
        custodial = AuthorityMap([(self.key, ResourceGrant("lead", "lead"))])
        change = self.change_set([write_effect(path, b"b\n", calls)], root=self.root)
        refusal = apply(change, Authority(self.key, "lead", "granted", None, 0, custodial),
                        0, journal=self.root / "c.db")
        self.assertEqual([f.code for f in refusal.findings], ["missing-holder"])
        self.assertEqual(calls, [])
        self.assertEqual(path.read_bytes(), b"a\n")

    def test_a_policy_revoked_after_planning_is_refused(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []
        change = self.change_set([write_effect(path, b"b\n", calls)], root=self.root)
        revoked = parse_permissions({"default": "ask_lead", "rules": [
            {"id": "revoke", "actor": "lead", "action": "work.start",
             "decision": "deny", "notify": "silent"}]})
        authority = Authority(self.key, "lead", "granted", map=self.map,
                              policy=revoked, policy_revision="deadbeef",
                              action="work.start")
        refusal = apply(change, authority, 0, journal=self.root / "c.db")
        self.assertEqual([f.code for f in refusal.findings], ["policy-refused"])
        self.assertEqual(calls, [])
        self.assertEqual(path.read_bytes(), b"a\n")

    def test_a_granted_policy_still_commits(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []
        change = self.change_set([write_effect(path, b"b\n", calls)], root=self.root)
        authority = Authority(self.key, "lead", "granted", map=self.map,
                              policy=granted_ledger(), policy_revision="cafe",
                              action="work.start")
        result = apply(change, authority, 0, journal=self.root / "c.db")
        self.assertEqual(result.status, "committed")
        self.assertEqual(calls, ["rewrite tasks.md"])

    def test_a_foreign_target_is_refused_before_mutation(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []
        foreign = ("other-home", "tasks.md", "", AuthorityMap.RECORD_SCHEMA)
        change = self.change_set([write_effect(path, b"b\n", calls, target=foreign)],
                                 root=self.root)
        refusal = apply(change, Authority(self.key, "lead", "granted", map=self.map), 0,
                        journal=self.root / "c.db")
        self.assertEqual([f.code for f in refusal.findings], ["custody-home"])
        self.assertEqual(calls, [])
        self.assertEqual(path.read_bytes(), b"a\n")

    def test_row_only_authority_refuses_a_mixed_post_before_mutation(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []
        row = write_effect(path, b"b\n", calls, name="advance row")
        post = post_effect("https://board.example/issues/7", calls,
                           target=("example", "org/repo#7", "", AuthorityMap.POST_SCHEMA))
        change = self.change_set([row, post], root=self.root)
        refusal = apply(change, Authority(self.key, "lead", "granted", map=self.map), 0,
                        journal=self.root / "c.db")
        self.assertEqual(refusal.status, "refused")
        self.assertEqual([f.code for f in refusal.findings], ["unowned-resource"])
        self.assertEqual(calls, [], "neither the row nor the post may run")
        self.assertEqual(path.read_bytes(), b"a\n")

    def test_both_targets_fenced_when_the_map_covers_both(self):
        path = self.root / "tasks.md"
        path.write_bytes(b"a\n")
        calls = []
        post_key = ResourceKey("example", "org/repo#7", "", AuthorityMap.POST_SCHEMA)
        guard_map = AuthorityMap([(self.key, ResourceGrant("lead")),
                                  (post_key, ResourceGrant("lead"))])
        row = write_effect(path, b"b\n", calls, name="advance row")
        post = post_effect("https://board.example/issues/7", calls,
                           target=post_key.as_tuple())
        change = self.change_set([row, post], root=self.root)
        result = apply(change, Authority(self.key, "lead", "granted", map=guard_map), 0,
                       journal=self.root / "c.db")
        self.assertEqual(result.status, "committed")
        self.assertEqual(list(result.committed), ["advance row"])
        self.assertEqual(list(result.posted), ["https://board.example/issues/7"])
        self.assertEqual(calls, ["advance row", "post https://board.example/issues/7"])


if __name__ == "__main__":
    unittest.main()
