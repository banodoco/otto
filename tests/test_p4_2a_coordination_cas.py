"""P4-2a focused proof: one Git CAS over ``refs/otto/coordination``.

The subject is the *shared authority* half of P4-2a: ``otto/coordination.py``'s one
Git compare-and-swap, the ``(schedule_id, canonical UTC slot)`` dispatch ledger it
now carries, and the runtime authority's Git transport over the same ref
(``otto/runtime/github_authority.py``). What is asserted, in the order the card
names it:

* **parent/child ref collisions** -- ``refs/otto/coordination`` is a *file* on a
  conventional Git ref store, so P4-5a's ``refs/otto/coordination/schedules/<id>``
  and it cannot coexist; the collision is proved read-only, before any write, and
  names the exact pair (while the child ref, which *can* coexist, stays clear);
* **competing writers** -- two writers based on the same read: exactly one push
  wins, the loser is refused and the ref is unchanged;
* **ambiguous writes fail closed** -- a crash whose outcome cannot be read back is
  never auto-relaunched (``REQUIRES_RECONCILIATION``), and only a
  ``deferred_no_launch`` slot carrying ``no_launch_evidence`` may be retried;
* **reservation precedes dispatch, and uniqueness is the key** -- the durable
  intent (``operation_id`` + marker schema) is persisted before the POST, a
  takeover moves ownership at the next generation and *never* re-opens the slot,
  and one slot is never launched twice;
* **lossless migration** -- claims, generations, receipts and reservations survive
  a move between refs byte for byte, and a colliding target is refused, never
  half-written;
* **two-host exclusion** -- two hosts with no shared filesystem (separate mirrors,
  no ``flock``) fence each other through Git alone: one wins, one is refused;
* **clean-host recovery** -- a fresh store with empty local state reads the whole
  authority -- coordination document *and* runtime document -- from Git alone.

Every remote read is a real ``git ls-remote``/``fetch``/``push`` against a
disposable local bare repository: no network, no credential and no GitHub call.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from otto.coordination import (
    AMBIGUOUS,
    DEFAULT_REF,
    DEFERRED_NO_LAUNCH,
    DISPATCHED,
    DOCUMENT_REF,
    REQUIRES_RECONCILIATION,
    RESERVED,
    CoordinationConflict,
    CoordinationDocument,
    CoordinationRefused,
    CoordinationStore,
    canonical_utc_slot,
    migrate_ref,
    ref_namespace_collisions,
    slot_key,
)
from otto.runtime.github_authority import (
    COORDINATOR,
    FileCoordinationRef,
    GIT_DOCUMENT_REF,
    GIT_RUNTIME_BLOB,
    VERSION,
    GitCoordinationRef,
    GitHubBackedAuthority,
    StoreConflict,
    StoreRefused,
    ThreadBinding,
    lease_key,
)

ROLE = "runtime-and-allocation-orchestrator"
SCHEDULE = "nightly-orchestrator"
OTHER_SCHEDULE = "weekly-orchestrator"
SLOT = "2026-01-01T03:00:00Z"
SCHEDULE_REF = f"refs/otto/coordination/schedules/{SCHEDULE}"
MIGRATION_REF = "refs/otto/coordination-migration"

IDENTITY = {
    "GIT_AUTHOR_NAME": "Coordination CAS Test",
    "GIT_AUTHOR_EMAIL": "coordination@example.test",
    "GIT_COMMITTER_NAME": "Coordination CAS Test",
    "GIT_COMMITTER_EMAIL": "coordination@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


class CasTestCase(unittest.TestCase):
    """A disposable local bare repository: the one remote every host fences on."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.remote = Path(self._tmp.name) / "remote.git"
        self._git("init", "--bare", "--quiet", str(self.remote),
                  cwd=Path(self._tmp.name))

    def _git(self, *args: str, check: bool = True,
             cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=cwd or self.remote, text=True, input="",
                              capture_output=True, check=check,
                              env={**os.environ, **IDENTITY})

    def store(self, ref: str = DOCUMENT_REF) -> CoordinationStore:
        store = CoordinationStore(str(self.remote), ref=ref)
        self.addCleanup(store.close)
        return store

    def git_transport(self, ref: str = DOCUMENT_REF) -> GitCoordinationRef:
        transport = GitCoordinationRef(str(self.remote), ref=ref)
        self.addCleanup(transport.close)
        return transport

    def authority(self, ref: str = DOCUMENT_REF) -> GitHubBackedAuthority:
        return GitHubBackedAuthority(self.git_transport(ref))

    def refs(self) -> list[str]:
        return CoordinationStore(str(self.remote)).list_refs()

    def publish_ref(self, ref: str, payload: str = "{}") -> str:
        """Write one real commit straight onto ``ref``, the way a real writer writes it.

        A ref the store under test must never create (that is the collision being
        proved) is written here instead: a blob, a tree and a commit in the bare
        remote's own object database, then the ref name pointed at it. Git itself
        refuses whichever of a parent/child pair is written second, so both sides
        of the collision are reachable from here.
        """
        scratch = Path(self._tmp.name) / "payload.json"
        scratch.write_text(payload)
        oid = self._git("hash-object", "-w", str(scratch)).stdout.strip()
        line = f"100644 blob {oid}\tschedule.json\n"
        tree = subprocess.run(["git", "mktree"], cwd=self.remote, input=line, text=True,
                              capture_output=True, check=True,
                              env={**os.environ, **IDENTITY}).stdout.strip()
        commit = self._git("commit-tree", tree, "-m", f"schedule {ref}").stdout.strip()
        self._git("update-ref", ref, commit)
        return commit


# --------------------------------------------------------------------------- #
# 1. Parent/child ref collisions on refs/otto/coordination.
# --------------------------------------------------------------------------- #

class RefNamespaceTestCase(CasTestCase):
    def test_the_bare_document_ref_is_refused_before_it_is_written(self):
        self.publish_ref(SCHEDULE_REF)
        store = self.store(DEFAULT_REF)
        with self.assertRaises(CoordinationRefused) as caught:
            store.assert_namespace_free()
        message = str(caught.exception)
        self.assertIn(DEFAULT_REF, message)
        self.assertIn(SCHEDULE_REF, message)
        self.assertIn("cannot coexist", message)
        # Read-only: the guard runs before the first write and writes nothing.
        self.assertEqual(self.refs(), [SCHEDULE_REF])

    def test_a_child_of_the_bare_ref_cannot_be_created_either(self):
        self.publish_ref(DEFAULT_REF)
        out = self._git("update-ref", SCHEDULE_REF, self._git("rev-parse", DEFAULT_REF)
                        .stdout.strip(), check=False)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("cannot lock ref", out.stderr)
        self.assertEqual(self.refs(), [DEFAULT_REF])

    def test_the_document_ref_below_the_namespace_coexists_with_a_schedule(self):
        self.publish_ref(SCHEDULE_REF)
        store = self.store(DOCUMENT_REF)
        store.assert_namespace_free()          # a child of the namespace: no collision
        store.reserve_dispatch(SCHEDULE, SLOT, holder="host-a", operation_id="op-1", now=1.0)
        self.assertEqual(self.refs(), [DOCUMENT_REF, SCHEDULE_REF])

    def test_the_collision_is_named_in_both_directions(self):
        self.assertEqual(ref_namespace_collisions(DEFAULT_REF, [SCHEDULE_REF]),
                         [(DEFAULT_REF, SCHEDULE_REF)])
        self.assertEqual(ref_namespace_collisions(SCHEDULE_REF, [DEFAULT_REF]),
                         [(DEFAULT_REF, SCHEDULE_REF)])
        # Two children of one namespace, and a ref beside a sibling namespace,
        # are not collisions.
        self.assertEqual(ref_namespace_collisions(
            DOCUMENT_REF, [SCHEDULE_REF, "refs/otto/coordination-migration"]), [])


# --------------------------------------------------------------------------- #
# 2 + 6. Competing writers and two-host exclusion.
# --------------------------------------------------------------------------- #

class CompetingWritersTestCase(CasTestCase):
    def test_a_competing_writer_is_refused_and_the_ref_is_unchanged(self):
        # Both writers read the same (absent) ref; one push moves it and the other
        # is refused: the loser's document never lands, so no update is lost.
        winner, loser = self.store(), self.store()
        stale = loser.read_raw()[0]
        winner.write_raw(self._blobs(CoordinationDocument(generation=1, receipts=("winner",))),
                         expected=None)
        with self.assertRaises(CoordinationConflict) as caught:
            loser.write_raw(self._blobs(CoordinationDocument(generation=1, receipts=("loser",))),
                            expected=stale)
        self.assertIn("moved under this writer", str(caught.exception))
        self.assertEqual(self.store().read().receipts, ("winner",))

    @staticmethod
    def _blobs(document: CoordinationDocument) -> dict[str, bytes]:
        return {"coordination.json":
                json.dumps(document.to_dict(), sort_keys=True, indent=2).encode("utf-8")}

    def test_two_hosts_with_no_shared_filesystem_exclude_each_other(self):
        # Two hosts: separate disposable mirrors, no flock, no shared file.
        host_a, host_b = self.store(), self.store()
        _intent_a, launch_a = host_a.reserve_dispatch(
            SCHEDULE, SLOT, holder="host-a", operation_id="op-a", now=10.0)
        self.assertTrue(launch_a)
        self.assertIsNot(host_a._mirror, host_b._mirror)   # nothing but Git is shared
        _intent_b, launch_b = host_b.reserve_dispatch(
            OTHER_SCHEDULE, SLOT, holder="host-b", operation_id="op-b", now=11.0)
        self.assertTrue(launch_b)
        # The *same* slot on the *same* schedule: exactly one host may ever launch it.
        with self.assertRaises(CoordinationRefused) as caught:
            host_b.reserve_dispatch(SCHEDULE, SLOT, holder="host-b", operation_id="op-b2",
                                    now=12.0)
        self.assertIn(slot_key(SCHEDULE, SLOT), str(caught.exception))
        self.assertEqual(self.store().intent_for(SCHEDULE, SLOT).holder, "host-a")
        self.assertNotEqual(slot_key(SCHEDULE, SLOT), slot_key(OTHER_SCHEDULE, SLOT))

    def test_two_hosts_cannot_both_write_the_runtime_document(self):
        first, second = self.git_transport(), self.git_transport()
        first.push(first.fetch()[0], expected_etag=first.fetch()[1])
        text, etag = second.fetch()
        GitHubBackedAuthority(first).record_ask("banodoco/otto", 590, 101, now=1.0)
        with self.assertRaises(StoreConflict) as caught:
            second.push(text, expected_etag=etag)
        self.assertIn("moved", str(caught.exception))
        self.assertEqual([a["comment_id"] for a in self.authority().snapshot().asks], [101])


# --------------------------------------------------------------------------- #
# 3 + 4. Reservation, ownership fence, ambiguity, and never a relaunch.
# --------------------------------------------------------------------------- #

class DispatchLedgerTestCase(CasTestCase):
    def test_the_intent_is_persisted_before_dispatch_and_launches_once(self):
        store = self.store()
        intent, may_launch = store.reserve_dispatch(
            SCHEDULE, SLOT, holder="host-a", operation_id="op-1", now=100.0)
        self.assertTrue(may_launch)
        self.assertEqual(intent.state, RESERVED)
        self.assertEqual(intent.operation_id, "op-1")
        self.assertEqual(intent.marker_schema, 1)
        self.assertEqual(intent.key, slot_key(SCHEDULE, SLOT))
        # Durable *before* the POST: a clean host reads the intent back as written.
        recovered = self.store().intent_for(SCHEDULE, SLOT)
        self.assertEqual(recovered.operation_id, "op-1")
        self.assertEqual(recovered.created_at, 100.0)

    def test_a_second_reservation_of_a_spent_slot_is_refused(self):
        store = self.store()
        store.reserve_dispatch(SCHEDULE, SLOT, holder="host-a", operation_id="op-1", now=1.0)
        with self.assertRaises(CoordinationRefused) as caught:
            store.reserve_dispatch(SCHEDULE, SLOT, holder="host-b", operation_id="op-2",
                                   now=2.0)
        self.assertIn("never re-reserved", str(caught.exception))
        self.assertEqual(store.intent_for(SCHEDULE, SLOT).operation_id, "op-1")

    def test_a_takeover_moves_ownership_and_never_re_opens_the_slot(self):
        store = self.store()
        store.reserve_dispatch(SCHEDULE, SLOT, holder="host-a", operation_id="op-1", now=1.0)
        taken, may_launch = store.reserve_dispatch(
            SCHEDULE, SLOT, holder="host-b", operation_id="op-2", now=2.0,
            takeover=True, expected_generation=1)
        self.assertFalse(may_launch)                       # a takeover is never a launch
        self.assertEqual(taken.generation, 2)              # generation fences ownership
        self.assertEqual(taken.holder, "host-b")
        decision = store.plan_dispatch(SCHEDULE, SLOT)
        self.assertFalse(decision.may_launch)
        self.assertIn("uniqueness is the key", decision.reason)
        with self.assertRaises(CoordinationRefused):
            store.reserve_dispatch(SCHEDULE, SLOT, holder="host-c", operation_id="op-3",
                                   now=3.0, takeover=True, expected_generation=1)

    def test_an_ambiguous_outcome_fails_closed_and_is_never_relaunched(self):
        store = self.store()
        intent, _ = store.reserve_dispatch(SCHEDULE, SLOT, holder="host-a",
                                           operation_id="op-1", now=1.0)
        dispatched = store.transition_intent(intent, DISPATCHED, now=2.0)
        self.assertEqual(dispatched.state, DISPATCHED)
        store.transition_intent(dispatched, AMBIGUOUS, now=3.0)
        decision = store.plan_dispatch(SCHEDULE, SLOT)
        self.assertFalse(decision.may_launch)
        self.assertIn(REQUIRES_RECONCILIATION, decision.reason)
        # An ambiguous record is terminal here: no later write moves it, and no
        # caller may re-reserve the slot it holds.
        with self.assertRaises(CoordinationRefused):
            store.transition_intent(dispatched, "completed", now=4.0)
        with self.assertRaises(CoordinationRefused):
            store.reserve_dispatch(SCHEDULE, SLOT, holder="host-b", operation_id="op-2",
                                   now=5.0)
        self.assertEqual(store.intent_for(SCHEDULE, SLOT).state, AMBIGUOUS)

    def test_a_deferred_retry_requires_evidence_of_no_launch(self):
        store = self.store()
        intent, _ = store.reserve_dispatch(SCHEDULE, SLOT, holder="host-a",
                                           operation_id="op-1", now=1.0)
        deferred = store.transition_intent(intent, DEFERRED_NO_LAUNCH, now=2.0)
        self.assertFalse(store.plan_dispatch(SCHEDULE, SLOT).may_launch)  # no evidence yet
        with_evidence = store.transition_intent(
            deferred, DEFERRED_NO_LAUNCH, now=3.0,
            no_launch_evidence="the launcher refused before fork: exit 127, no child")
        self.assertTrue(with_evidence.retryable())
        decision = store.plan_dispatch(SCHEDULE, SLOT)
        self.assertTrue(decision.may_launch)
        self.assertIn("deferred retry is authorised", decision.reason)

    def test_a_superseded_holder_never_transitions_an_intent(self):
        store = self.store()
        intent, _ = store.reserve_dispatch(SCHEDULE, SLOT, holder="host-a",
                                           operation_id="op-1", now=1.0)
        store.reserve_dispatch(SCHEDULE, SLOT, holder="host-b", operation_id="op-2",
                               now=2.0, takeover=True, expected_generation=1)
        with self.assertRaises(CoordinationRefused) as caught:
            store.transition_intent(intent, "completed", now=3.0)
        self.assertIn("superseded", str(caught.exception))

    def test_an_unreserved_slot_is_the_only_unclaimed_launch(self):
        decision = self.store().plan_dispatch(SCHEDULE, SLOT)
        self.assertTrue(decision.may_launch)
        self.assertEqual(decision.state, "unreserved")

    def test_a_non_canonical_slot_and_a_mismatched_key_are_refused(self):
        store = self.store()
        with self.assertRaises(CoordinationRefused):
            store.reserve_dispatch(SCHEDULE, "2026-01-01 03:00:00Z", holder="h",
                                   operation_id="op", now=1.0)
        self.assertEqual(canonical_utc_slot(SLOT), SLOT)
        store.reserve_dispatch(SCHEDULE, SLOT, holder="h", operation_id="op", now=1.0)
        document = store.read()
        raw = document.to_dict()
        raw["reservations"] = {"schedule:other@2026-01-01T03:00:00Z":
                               raw["reservations"][slot_key(SCHEDULE, SLOT)]}
        with self.assertRaises(CoordinationRefused) as caught:
            CoordinationDocument.from_dict(raw)
        self.assertIn("names slot", str(caught.exception))


# --------------------------------------------------------------------------- #
# 5. Lossless migration and clean-host recovery.
# --------------------------------------------------------------------------- #

class MigrationTestCase(CasTestCase):
    def _legacy(self) -> CoordinationStore:
        """A populated WR-2 document at the legacy ref."""
        store = self.store(DEFAULT_REF)
        store.acquire_claim(ROLE, "session:one", "acct", "wake-1", now=1000.0,
                            ttl_seconds=600.0)
        store.record_delivery("delivery-1", now=1001.0)
        store.record_delivery("delivery-2", now=1002.0)
        store.reserve_dispatch(SCHEDULE, SLOT, holder="host-a", operation_id="op-1", now=1003.0)
        return store

    def test_a_migration_carries_claims_generations_receipts_and_reservations(self):
        source = self._legacy()
        before = source.read()
        moved = migrate_ref(source, self.store(MIGRATION_REF))
        after = self.store(MIGRATION_REF).read()
        self.assertEqual(moved, before)
        self.assertEqual(after.generation, before.generation)
        self.assertEqual(after.claims[ROLE].session, "session:one")
        self.assertEqual(after.claims[ROLE].generation, before.claims[ROLE].generation)
        self.assertEqual(after.receipts, ("delivery-1", "delivery-2"))
        self.assertEqual(after.reservations[slot_key(SCHEDULE, SLOT)].operation_id, "op-1")
        # The source is untouched: the migration is a copy, so a re-run and a
        # rollback are both the same operation.
        self.assertEqual(self.store(DEFAULT_REF).read(), before)

    def test_a_migration_onto_a_colliding_ref_is_refused_and_writes_nothing(self):
        source = self._legacy()
        with self.assertRaises(CoordinationRefused) as caught:
            migrate_ref(source, self.store(DOCUMENT_REF))
        self.assertIn("cannot coexist", str(caught.exception))
        self.assertEqual(self.refs(), [DEFAULT_REF])

    def test_a_migration_never_overwrites_a_document_that_landed_first(self):
        source = self._legacy()
        target = self.store(MIGRATION_REF)
        target.reserve_dispatch(OTHER_SCHEDULE, SLOT, holder="host-z",
                                operation_id="op-z", now=5.0)
        with self.assertRaises(CoordinationConflict):
            migrate_ref(source, target)
        landed = self.store(MIGRATION_REF).read()
        self.assertEqual(sorted(landed.reservations), [slot_key(OTHER_SCHEDULE, SLOT)])

    def test_a_clean_host_recovers_the_whole_authority_from_git_alone(self):
        # One host writes the WR-2 document and the runtime document onto the one
        # ref, through the two transports that share it ...
        store = self.store(DOCUMENT_REF)
        store.record_delivery("delivery-1", now=1000.0)
        authority = self.authority()
        authority.bind_thread(ThreadBinding(repo_id=7, issue=590))
        lease = authority.claim(lease_key(7, 590), "worker-one", "op-w",
                                expected_generation=0, now=2000.0)
        authority.record_ask("banodoco/otto", 590, 101, now=2001.0)
        authority.resolve("banodoco/otto", 590, 101, now=2002.0)
        # ... and a host with no local state at all reads every record from the ref.
        reader = self.authority()
        snapshot = reader.snapshot()
        self.assertEqual([row["holder"] for row in snapshot.leases], ["worker-one"])
        self.assertEqual(snapshot.leases[0]["generation"], 1)
        self.assertEqual([a["comment_id"] for a in snapshot.asks], [101])
        self.assertEqual([r["comment_id"] for r in snapshot.resolutions], [101])
        self.assertEqual(reader.binding_for(lease_key(7, 590)), ThreadBinding(7, 590))
        self.assertEqual(reader.generation(lease_key(7, 590)), lease.generation)
        # The WR-2 document rode the same ref, and the runtime writes preserved it.
        self.assertEqual(self.store(DOCUMENT_REF).read().receipts, ("delivery-1",))
        self.assertEqual(self.refs(), [DOCUMENT_REF])


class ThreadBindingTestCase(CasTestCase):
    def test_a_binding_is_idempotent_and_never_moves_the_ref(self):
        authority = self.authority()
        binding = ThreadBinding(repo_id=7, issue=590)
        authority.bind_thread(binding)
        etag = authority.snapshot().digest
        self.assertEqual(authority.bind_thread(binding), binding)
        self.assertEqual(authority.snapshot().digest, etag)   # a re-bind writes nothing

    def test_the_two_seats_fence_independently_on_one_binding(self):
        authority = self.authority()
        key = lease_key(7, 590)
        worker = authority.claim(key, "worker-one", "op-w", expected_generation=0, now=10.0)
        coordinator = authority.claim(key, "terminal", "op-c", scope=COORDINATOR,
                                      expected_generation=0, now=11.0)
        self.assertEqual(authority.current(key).holder, "worker-one")
        self.assertEqual(authority.current(key, scope=COORDINATOR).holder, "terminal")
        authority.release(key, "worker-one", generation=worker.generation, now=12.0)
        self.assertEqual(authority.current(key).released_at, 12.0)
        # The coordinator seat never moved.
        self.assertEqual(authority.current(key, scope=COORDINATOR), coordinator)

    def test_a_binding_that_names_other_numbers_is_refused_when_read(self):
        transport = self.git_transport()
        text = json.dumps({"version": VERSION, "leases": [], "asks": [], "resolutions": [],
                           "bindings": {lease_key(7, 590): {"key": lease_key(7, 590),
                                                            "repo_id": 7, "issue": 591}}})
        transport.push(text, expected_etag=transport.fetch()[1])
        with self.assertRaises(StoreRefused) as caught:
            GitHubBackedAuthority(transport).snapshot()
        self.assertIn("names the thread", str(caught.exception))

    def test_a_binding_needs_two_immutable_positive_identifiers(self):
        with self.assertRaises(StoreRefused):
            ThreadBinding(repo_id=0, issue=590)
        with self.assertRaises(StoreRefused):
            ThreadBinding(repo_id=7, issue=-1)


class ChatAuthoritySwitchTestCase(CasTestCase):
    """The one factory switch ``otto chat`` writes through, end to end."""

    def _args(self, coordination=None):
        from types import SimpleNamespace

        return SimpleNamespace(coordination=coordination)

    def test_the_switch_selects_the_durable_git_transport(self):
        from unittest import mock

        from otto.cli import _chat_authority

        with mock.patch.dict(os.environ, {"OTTO_CHAT_COORDINATION_GIT": str(self.remote)}):
            authority = _chat_authority(self._args())
        self.addCleanup(authority.ref.close)
        self.assertIsInstance(authority.ref, GitCoordinationRef)
        authority.record_ask("banodoco/otto", 590, 101, now=1.0)
        # A second terminal, with no local state, reads the ask from the ref.
        self.assertEqual([a["comment_id"] for a in self.authority().snapshot().asks], [101])
        self.assertEqual(self.refs(), [GIT_DOCUMENT_REF])

    def test_the_switch_refuses_two_transports_at_once(self):
        from unittest import mock

        from otto.cli import _chat_authority

        with mock.patch.dict(os.environ, {"OTTO_CHAT_COORDINATION_GIT": str(self.remote)}):
            with self.assertRaises(ValueError) as caught:
                _chat_authority(self._args(coordination=Path(self._tmp.name) / "document.json"))
        self.assertIn("never both", str(caught.exception))

    def test_the_switch_still_takes_the_local_file(self):
        from unittest import mock

        from otto.cli import _chat_authority

        with mock.patch.dict(os.environ, {"OTTO_CHAT_COORDINATION_GIT": ""}):
            authority = _chat_authority(
                self._args(coordination=Path(self._tmp.name) / "document.json"))
        self.assertIsInstance(authority.ref, FileCoordinationRef)
        self.assertEqual(self.refs(), [])


class BoundaryTestCase(CasTestCase):
    def test_the_two_spellings_of_the_one_ref_agree(self):
        import otto.coordination as coordination

        self.assertEqual(GIT_DOCUMENT_REF, coordination.DOCUMENT_REF)
        self.assertEqual(GIT_RUNTIME_BLOB, coordination.RUNTIME_BLOB)
        # And the WR-2 document's ref is the namespace the child lives under.
        self.assertEqual(coordination.DOCUMENT_REF,
                         coordination.REF_ROOT + "/document")

    def test_the_one_transport_fences_through_git_alone(self):
        import otto.coordination as coordination

        source = Path(coordination.__file__).read_text(encoding="utf-8")
        for forbidden in ("import sqlite3", "import fcntl", "boto3", "requests"):
            self.assertNotIn(forbidden, source)
        self.assertIn("--force-with-lease", source)   # the one atomic step
        # The document ref is a child of the namespace P4-5a fences under.
        self.assertEqual(DEFAULT_REF, "refs/otto/coordination")
        self.assertEqual(DOCUMENT_REF, "refs/otto/coordination/document")


if __name__ == "__main__":
    unittest.main()
