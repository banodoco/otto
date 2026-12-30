"""Focused proof for HC-4b.2 -- GitHub-backed durable coordination (``otto/runtime/github_authority.py``).

GitHub and Git are the sole durable store for the controller's live runtime
state; the SQLite cache is disposable.  What is asserted here, in the order the
contract names it:

* **concurrent claims** -- two claimants holding the same fence generation cannot
  both win: the compare-and-swap push lets exactly one through and the other is
  refused with ``StoreConflict``;
* **stale-generation fencing** -- a claimant presenting a stale generation is
  refused rather than allowed to displace its successor;
* **live-lease fencing** -- a claim never displaces a lease that is still live
  (unreleased and inside its TTL) on a bare generation match; only an explicit
  fenced takeover does, and a released or expired lease is free for the next
  claim;
* **one record per transition** -- a release is read back *last-wins* (matching
  the cache's materialisation), so a repeat release is refused, never appended;
* **host loss + cold rebuild from GitHub alone** -- a fresh authority with empty
  local state reads the same leases, asks and resolutions from the ref, and a
  disposable ``SQLiteRuntimeCache`` projects them;
* a malformed or unreachable ref refuses rather than projecting a partial view.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto.hosts.worker_checkpoint import Assignment, CheckpointStore, Redactor  # noqa: E402
from otto.packs.boards import boards, comms  # noqa: E402
from otto.runtime.github_authority import (  # noqa: E402
    COORDINATOR,
    VERSION,
    GitHubBackedAuthority,
    lease_key,
    parse_coordination,
)
from otto.runtime.quick_chat import (  # noqa: E402
    IssueComment,
    QuickChatRefused,
    adopt_issue,
    idle_stop,
    normalize_owner_comment,
    read_next,
    resolve_binding,
)
from otto.runtime.store import (  # noqa: E402
    SQLiteRuntimeCache,
    StoreConflict,
    StoreRefused,
)


class _Ref:
    """An in-memory coordination ref with compare-and-swap semantics."""

    def __init__(self, text: str = "", etag: str = "e0") -> None:
        self.text = text
        self.etag = etag
        self._n = 0
        self.pushes: list[str] = []

    def fetch(self):
        return self.text, self.etag

    def push(self, text: str, *, expected_etag: str) -> str:
        if expected_etag != self.etag:
            raise StoreConflict(f"etag moved from {expected_etag!r} to {self.etag!r}")
        self._n += 1
        self.text = text
        self.etag = f"e{self._n}"
        self.pushes.append(self.etag)
        return self.etag


def _empty() -> str:
    return json.dumps({"version": VERSION, "leases": [], "asks": [], "resolutions": []})


class ClaimTests(unittest.TestCase):
    def test_claim_takes_the_next_generation_and_names_its_predecessor(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        first = authority.claim("k", "host-a", "op-1", expected_generation=0)
        self.assertEqual((first.generation, first.predecessor, first.holder), (1, "", "host-a"))
        # Displacing a *live* holder takes an explicit, fenced takeover.
        second = authority.claim("k", "host-b", "op-2", expected_generation=1,
                                 allow_takeover=True)
        self.assertEqual((second.generation, second.predecessor), (2, "host-a"))

    def test_concurrent_claims_at_one_generation_let_exactly_one_win(self):
        ref = _Ref(_empty())
        authority = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        # Both callers read generation 0 before either writes.
        first = authority.claim("k", "host-a", "op-a", expected_generation=0)
        self.assertEqual(first.generation, 1)
        with self.assertRaises(StoreConflict):
            authority.claim("k", "host-b", "op-b", expected_generation=0)

    def test_a_stale_generation_is_refused_against_the_live_fence(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        authority.claim("k", "host-a", "op-a", expected_generation=0)
        with self.assertRaises(StoreConflict):
            authority.claim("k", "host-b", "op-b", expected_generation=0)

    def test_release_closes_only_the_live_holder(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        lease = authority.claim("k", "host-a", "op-a", expected_generation=0)
        released = authority.release("k", "host-a", generation=lease.generation, now=1060.0)
        self.assertEqual(released.released_at, 1060.0)
        with self.assertRaises(StoreConflict):
            authority.release("k", "host-b", generation=lease.generation, now=1060.0)

    def test_a_live_lease_cannot_be_displaced_by_a_bare_generation_match(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        lease = authority.claim("k", "host-a", "op-a", expected_generation=0)
        with self.assertRaises(StoreConflict):
            authority.claim("k", "host-b", "op-b", expected_generation=lease.generation,
                            now=1001.0)

    def test_a_released_lease_is_free_for_the_next_claim(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        lease = authority.claim("k", "host-a", "op-a", expected_generation=0)
        authority.release("k", "host-a", generation=lease.generation, now=1060.0)
        second = authority.claim("k", "host-b", "op-b", expected_generation=lease.generation,
                                 now=1060.0)
        self.assertEqual((second.generation, second.predecessor), (2, "host-a"))

    def test_an_expired_lease_is_free_for_the_next_claim(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        lease = authority.claim("k", "host-a", "op-a", expected_generation=0,
                                ttl_seconds=30.0)
        # Past the TTL the holder is gone even though it never released.
        second = authority.claim("k", "host-b", "op-b", expected_generation=lease.generation,
                                 now=1031.0)
        self.assertEqual((second.generation, second.predecessor), (2, "host-a"))

    def test_an_explicit_takeover_displaces_a_live_lease(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        lease = authority.claim("k", "host-a", "op-a", expected_generation=0)
        second = authority.claim("k", "host-b", "op-b", expected_generation=lease.generation,
                                 now=1001.0, allow_takeover=True)
        self.assertEqual((second.generation, second.predecessor), (2, "host-a"))

    def test_release_is_recorded_once_and_a_repeat_release_is_refused(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        lease = authority.claim("k", "host-a", "op-a", expected_generation=0)
        released = authority.release("k", "host-a", generation=lease.generation, now=1060.0)
        self.assertEqual(released.released_at, 1060.0)
        # The closed record is what the authority now reads for the key ...
        self.assertEqual(authority.snapshot().leases[-1]["released_at"], 1060.0)
        # ... and a repeat release is refused, never appended as a second row.
        with self.assertRaises(StoreConflict):
            authority.release("k", "host-a", generation=lease.generation, now=1070.0)

    def test_a_released_lease_is_projected_as_closed(self):
        ref = _Ref(_empty())
        authority = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        key = lease_key(7, 590)
        lease = authority.claim(key, "host-a", "op-a", expected_generation=0)
        authority.release(key, "host-a", generation=lease.generation, now=1060.0)
        with tempfile.TemporaryDirectory() as tmp:
            cache = SQLiteRuntimeCache(Path(tmp) / "cache.sqlite", authority)
            cache.rebuild()
            self.assertEqual(cache.read(key).released_at, 1060.0)


class HostMoveTests(unittest.TestCase):
    def test_a_cold_authority_rebuilds_the_same_view_from_github_alone(self):
        ref = _Ref(_empty())
        first = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        key = lease_key(4242, 590)
        first.claim(key, "host-a", "op-a", expected_generation=0)
        first.record_ask("banodoco/otto", 590, 101, now=1001.0)
        first.resolve("banodoco/otto", 590, 101, now=1002.0)
        # Host loss: a brand-new authority with no local state reads the ref.
        second = GitHubBackedAuthority(ref, clock=lambda: 2000.0)
        snapshot = second.snapshot()
        self.assertEqual(snapshot.leases[-1]["holder"], "host-a")
        self.assertEqual(second.generation(key), 1)
        self.assertEqual([a["comment_id"] for a in snapshot.asks], [101])
        self.assertEqual([r["comment_id"] for r in snapshot.resolutions], [101])

    def test_the_disposable_cache_projects_the_github_view(self):
        ref = _Ref(_empty())
        authority = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        lease = authority.claim(lease_key(1, 2), "host-a", "op-a", expected_generation=0)
        with tempfile.TemporaryDirectory() as tmp:
            cache = SQLiteRuntimeCache(Path(tmp) / "cache.sqlite", authority)
            self.assertEqual(cache.rebuild(), 1)
            self.assertEqual(cache.read(lease_key(1, 2)).holder, "host-a")
            self.assertEqual(cache.authorise(lease, now=1001.0).generation, lease.generation)
            # Delete the cache mid-run: GitHub alone still rebuilds the same view.
            for name in ("cache.sqlite", "cache.sqlite-wal", "cache.sqlite-shm"):
                (Path(tmp) / name).unlink(missing_ok=True)
            cache.rebuild()
            self.assertEqual(cache.read(lease_key(1, 2)).holder, "host-a")

    def test_record_ask_and_resolve_are_idempotent_by_comment_id(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        first = authority.record_ask("banodoco/otto", 590, 7, now=1000.0)
        again = authority.record_ask("banodoco/otto", 590, 7, now=2000.0)
        self.assertEqual(first, again)
        authority.resolve("banodoco/otto", 590, 7, now=1000.0)
        authority.resolve("banodoco/otto", 590, 7, now=2000.0)
        self.assertEqual(len(authority.snapshot().resolutions), 1)


class CommitCommandTests(unittest.TestCase):
    """``commit_command`` re-checks the owner-freshness fence in its own snapshot.

    The seat check alone cannot see an owner comment that lands at the *same*
    generation, so the freshness fence is compared against the ref the commit
    re-reads rather than trusted from the caller.
    """

    def _seated(self, authority):
        return authority.claim(lease_key(1, 11), "term-a", "op", scope=COORDINATOR,
                               expected_generation=0)

    def test_a_command_that_missed_a_newer_owner_comment_is_refused(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        self._seated(authority)
        authority.record_ask("banodoco/otto", 11, 88, now=1001.0)
        with self.assertRaises(StoreConflict):
            authority.commit_command(lease_key(1, 11), "term-a", generation=1,
                                     expected_generation=1, seen_through=9,
                                     repo="banodoco/otto", issue=11)
        # The refusal published nothing: the seat is still generation 1.
        self.assertEqual(authority.generation(lease_key(1, 11), scope=COORDINATOR), 1)

    def test_a_command_that_saw_the_newest_owner_comment_commits(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        self._seated(authority)
        authority.record_ask("banodoco/otto", 11, 88, now=1001.0)
        committed = authority.commit_command(lease_key(1, 11), "term-a", generation=1,
                                             expected_generation=1, seen_through=88,
                                             repo="banodoco/otto", issue=11, now=1002.0)
        self.assertEqual(committed.generation, 2)

    def test_a_freshness_checked_commit_without_its_thread_is_refused(self):
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        self._seated(authority)
        with self.assertRaises(StoreConflict):
            authority.commit_command(lease_key(1, 11), "term-a", generation=1,
                                     expected_generation=1, seen_through=9)


class RefusalTests(unittest.TestCase):
    def test_a_malformed_document_is_refused(self):
        with self.assertRaises(StoreRefused):
            parse_coordination("{ not json")
        with self.assertRaises(StoreRefused):
            parse_coordination(json.dumps({"version": 99}))
        with self.assertRaises(StoreRefused):
            parse_coordination(json.dumps({"version": VERSION, "leases": [{"key": "k"}]}))

    def test_an_unreachable_ref_refuses_rather_than_returning_a_partial_view(self):
        class _Broken:
            def fetch(self):
                raise OSError("github unreachable")

            def push(self, text, *, expected_etag):
                raise AssertionError("never reached")

        with self.assertRaises(StoreRefused):
            GitHubBackedAuthority(_Broken()).snapshot()

    def test_lease_key_is_canonical(self):
        self.assertEqual(lease_key(4242, 590), "repo:4242#issue:590")
        with self.assertRaises(StoreRefused):
            lease_key(0, 590)


# --------------------------------------------------------------------------- #
# HC-4c.4 offline rehearsal -- adoption, one worker, plain owner reply, idle
# stop and a later reply that re-wakes (the relay-adoption contract, offline)
# --------------------------------------------------------------------------- #
REPO = "peteromallet/otto-hub"
REPO_ID = 100200300
OWNER = "peteromallet"
OWNER_ID = 4242
RUN = "quick-chat-run"


def _route_row(issue=11, *, session="quick-chat-11"):
    """One ``derive_routes`` row naming a Quick-chat thread by immutable identity."""
    return {"role": "quick-chat", "run": RUN, "binding_id": f"chat:{REPO_ID}/{issue}",
            "generation": 1, "session": session, "board": f"{REPO}#{issue}",
            "trusted": [OWNER], "repo_id": REPO_ID}


def _binding(issue=11):
    return resolve_binding({"version": 1, "routes": [_route_row(issue)]},
                           repo_id=REPO_ID, issue=issue)


class _ThreadReader:
    """A reader scoped to one thread, oldest first -- as GitHub pages comments."""

    def __init__(self, rows):
        self.rows = rows

    def comments_after(self, *, repository, issue, after_id):
        return [dict(row, repository=repository, issue=issue) for row in self.rows
                if row["comment_id"] > after_id]


def _owner_row(comment_id, body, *, author_id=OWNER_ID, author=OWNER):
    return {"comment_id": comment_id, "author_id": author_id, "author_login": author,
            "body": body}


class RelayAdoptionRehearsalTests(unittest.TestCase):
    """The HC-4c.4 journey, offline, over the one durable authority.

    An existing issue is adopted by one verified owner ``/otto``; one worker takes
    the seat; a **plain** owner follow-up (no ``to:``) normalises into the envelope
    and is picked up; a confirmed idle stop releases the lease; and a later owner
    reply re-wakes the (freed) thread at the next generation.
    """

    def test_adopt_worker_plain_reply_idle_stop_then_a_later_reply_rewakes(self):
        # 1. An existing issue becomes a thread from one verified owner ``/otto``.
        adoption = adopt_issue(
            IssueComment(comment_id=1, author_id=OWNER_ID, author_login=OWNER,
                         body="/otto", repo_id=REPO_ID, repository=REPO, issue=11),
            owner_id=OWNER_ID, authorized_repositories=[REPO])
        self.assertEqual((adoption.thread.repo_id, adoption.thread.issue), (REPO_ID, 11))
        # A non-owner comment never adopts: an identity is proved by numeric id.
        with self.assertRaises(QuickChatRefused):
            adopt_issue(IssueComment(comment_id=1, author_id=OWNER_ID + 1,
                                     author_login=OWNER, body="/otto", repo_id=REPO_ID,
                                     repository=REPO, issue=11),
                        owner_id=OWNER_ID, authorized_repositories=[REPO])

        bound = _binding(11)
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)

        # 2. One worker holds the thread's worker seat.
        lease = authority.claim(bound.identity, "worker-a", "op-1", expected_generation=0)
        self.assertEqual(lease.generation, 1)

        # 3. A plain owner follow-up (no ``to:``) normalises into the canonical
        #    envelope and is picked up as this thread's instruction.
        plain = "please also check the second host"
        envelope = normalize_owner_comment(
            IssueComment(comment_id=2, author_id=OWNER_ID, author_login=OWNER,
                         body=plain, repo_id=REPO_ID, repository=REPO, issue=11),
            owner_id=OWNER_ID, binding=bound, run=RUN, message_id="m-2")
        self.assertNotIn("to:", plain)
        self.assertIn(f"to: {bound.route.role}", envelope)
        self.assertIn(f"from: {comms.OWNER_ROLE}", envelope)
        self.assertIn(plain, envelope)
        event = read_next(_ThreadReader([_owner_row(2, envelope)]), binding=bound,
                          owner_id=OWNER_ID, cursor=1)
        self.assertEqual((event.comment_id, event.kind, event.actionable),
                         (2, "owner-instruction", True))

        # 4. A confirmed idle stop releases the lease only after the stop is proved.
        with tempfile.TemporaryDirectory() as tmp:
            store = CheckpointStore(Path(tmp) / "cp", redactor=Redactor())
            receipt = idle_stop(
                binding=bound, authority=authority, checkpoint_store=store,
                assignment=Assignment(attempt_id="att-1", run=RUN, task="chat-11",
                                      repo=REPO, issue=11),
                progress=b"diff --git a/x b/x\n", base_revision="abc1234",
                next_step="wait for the owner", uploaded_at="2026-12-22T00:00:00Z",
                operation_id="op-1", holder="worker-a",
                stop=lambda operation_id, reason: {"stopped": True, "detail": "job gone"})
        self.assertTrue(receipt.stopped)
        self.assertEqual(receipt.released_generation, 1)
        self.assertIsNotNone(authority.current(bound.identity).released_at)

        # 5. A later owner reply re-wakes the thread: it is actionable, and a fresh
        #    worker takes the now-free seat at the next generation.
        later = "one more thing before you stop"
        later_envelope = normalize_owner_comment(
            IssueComment(comment_id=3, author_id=OWNER_ID, author_login=OWNER,
                         body=later, repo_id=REPO_ID, repository=REPO, issue=11),
            owner_id=OWNER_ID, binding=bound, run=RUN, message_id="m-3")
        again = read_next(_ThreadReader([_owner_row(3, later_envelope)]), binding=bound,
                          owner_id=OWNER_ID, cursor=2)
        self.assertEqual((again.comment_id, again.kind, again.actionable),
                         (3, "owner-instruction", True))
        woken = authority.claim(bound.identity, "worker-b", "op-2",
                                expected_generation=authority.generation(bound.identity))
        self.assertEqual((woken.generation, woken.predecessor), (2, "worker-a"))

    def test_a_bot_echo_reads_as_context_and_never_re_wakes_the_worker(self):
        # HC-4c.4: the app's own login is not the verified owner, so its comment --
        # even a REQUEST addressed to this thread's coordinator seat -- is context:
        # read, never obeyed, so a bot echo can never re-wake the worker.
        bound = _binding(11)
        echo = boards.format_message(boards.BoardMessage(
            run=RUN, message_id="echo-1", from_role="hub-app[bot]", to_role=COORDINATOR,
            message_type="REQUEST", reply_to=None, body="posted by the app itself",
            from_session="hub-app", to_session=bound.route.session))
        event = read_next(_ThreadReader([_owner_row(4, echo, author_id=OWNER_ID + 1,
                                                    author="hub-app[bot]")]),
                          binding=bound, owner_id=OWNER_ID, cursor=3)
        self.assertEqual((event.comment_id, event.kind, event.actionable),
                         (4, "context", False))

    def test_a_stale_coordinator_takeover_is_fenced_after_the_seat_moves(self):
        # HC-4c.4: the owner's takeover is one compare-and-swap that moves the
        # coordinator seat to the next generation, so the fenced terminal's stale
        # generation can no longer present a command.
        bound = _binding(11)
        authority = GitHubBackedAuthority(_Ref(_empty()), clock=lambda: 1000.0)
        held = authority.claim(bound.identity, "term-a", "op-a", scope=COORDINATOR,
                               expected_generation=0)
        self.assertEqual((held.holder, held.generation), ("term-a", 1))
        moved = authority.take_over(bound.identity, "term-b", "op-b",
                                    expected_generation=1)
        self.assertEqual((moved.holder, moved.generation, moved.predecessor),
                         ("term-b", 2, "term-a"))
        with self.assertRaises(StoreConflict):
            authority.claim(bound.identity, "term-a", "op-a2", scope=COORDINATOR,
                            expected_generation=1)
        # The worker seat is independent: the coordinator takeover never touched it.
        worker = authority.claim(bound.identity, "worker-a", "op-w", expected_generation=0)
        self.assertEqual(worker.generation, 1)


if __name__ == "__main__":
    unittest.main()
