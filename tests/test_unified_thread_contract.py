"""Focused proof for the unified 3-surface thread, coordinator seat and directory
(HC-4b.6 -- ``banodoco/otto``).

What is asserted, in the order the card names it:

* **cross-repo isolation** -- ``#12`` in one repository never binds ``#12`` in
  another: the thread is ``ThreadKey(repo_id, issue)`` and a route resolves only
  when *both* name the thread;
* **stop before release** -- ``idle_stop`` stops the worker and confirms it
  *before* it releases the lease, and an unconfirmed stop retains custody;
* **verified adoption** -- one owner-authored ``/otto`` adopts an issue; other
  authors' text is context, never instruction, and never normalises into the
  envelope;
* **two independent seats** -- worker and coordinator are separate
  generation-fenced leases on one thread; concurrent claims admit one winner;
* **coordinator custody** -- a stale ``seen_through`` is held, an owner-only ask is
  never answered, and ``take_over`` atomically fences the coordinator;
* **shipped prompts** -- the worker and coordinator prompts render and name the
  right paths;
* **generated directory** -- vacant roles stay visible and an asleep holder is
  still sendable, because liveness never blocks Send; and ``otto/core/documents.py``
  stays the sole top-level ``def parse(``.

Every test is offline: the reader, backend, authority and clock are injected.
"""
from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto.packs.boards import boards, comms  # noqa: E402
from otto.hosts.worker_checkpoint import REDACTED, Assignment, CheckpointStore, Redactor  # noqa: E402
from otto.runtime import directory as directory_mod  # noqa: E402
from otto.runtime.github_authority import (  # noqa: E402
    COORDINATOR,
    VERSION,
    FileCoordinationRef,
    GitHubBackedAuthority,
    WORKER,
    scoped_lease_key,
)
from otto.runtime.quick_chat import (  # noqa: E402
    CONTEXT,
    COORDINATOR_PROMPT,
    GitHubThreadReader,
    INSTRUCTION,
    WORKER_PROMPT,
    CoordinatorCommand,
    IssueComment,
    QuickChatRefused,
    ThreadKey,
    adopt_issue,
    claim_coordinator,
    classify_comment,
    coordinate,
    idle_stop,
    is_adoption_command,
    is_owner_authored,
    normalize_owner_comment,
    owner_only_ask,
    read_next,
    render_coordinator_prompt,
    render_worker_prompt,
    resolve_binding,
    take_over,
)
from otto.runtime.store import StoreConflict  # noqa: E402

RUN = "quick-chat-run"
REPO = "peteromallet/otto-hub"
REPO_ID = 100200300
OTHER_REPO = "banodoco/otto"
OTHER_REPO_ID = 999999
OWNER = "peteromallet"
OWNER_ID = 4242


def route_row(issue, *, repo_id=REPO_ID, board=None, session=None, role="quick-chat",
              binding_id=None, trusted=(OWNER,)):
    return {"role": role, "run": RUN,
            "binding_id": binding_id or f"chat:{repo_id}/{issue}", "generation": 1,
            "session": session or f"quick-chat-{issue}",
            "board": board or f"{REPO}#{issue}", "trusted": list(trusted),
            "repo_id": repo_id}


def projection(*rows):
    return {"version": 1, "routes": list(rows)}


class _Ref:
    """An in-memory coordination ref with compare-and-swap semantics."""

    def __init__(self, text=""):
        self.text = text
        self.etag = "e0"
        self._n = 0

    def fetch(self):
        return self.text, self.etag

    def push(self, text, *, expected_etag):
        if expected_etag != self.etag:
            raise StoreConflict(f"etag moved from {expected_etag!r} to {self.etag!r}")
        self._n += 1
        self.text = text
        self.etag = f"e{self._n}"
        return self.etag


class _LateOwnerCommentRef(_Ref):
    """A ref where a newer owner comment lands *after* the freshness read.

    ``coordinate`` reads the freshness fence, then the seat, then commits -- three
    separate reads.  This ref appends an owner comment after the first ``after``
    reads (the seat claim is read one, the freshness read is read two), so the
    command's ``seen_through`` is stale by the time the commit re-reads: exactly
    the window a single host cannot see without racing the ref.
    """

    def __init__(self, text="", *, late_ask, after=2):
        super().__init__(text)
        self._late_ask = late_ask
        self._after = after
        self._fetches = 0

    def fetch(self):
        value = super().fetch()
        self._fetches += 1
        if self._fetches == self._after:
            self.text = _with_ask(self.text, comment_id=self._late_ask)
        return value


def empty_document():
    return json.dumps({"version": VERSION, "leases": [], "asks": [], "resolutions": []})


def authority(clock=lambda: 1000.0):
    return GitHubBackedAuthority(_Ref(empty_document()), clock=clock)


def binding(issue=11, *, repo_id=REPO_ID, **overrides):
    return resolve_binding(projection(route_row(issue, repo_id=repo_id, **overrides)),
                           repo_id=repo_id, issue=issue)


def owner_comment(comment_id=5, *, body="/otto", author_id=OWNER_ID, repo_id=REPO_ID,
                  issue=11, repository=REPO):
    return IssueComment(comment_id=comment_id, author_id=author_id, author_login=OWNER,
                        body=body, repo_id=repo_id, repository=repository, issue=issue)


# --------------------------------------------------------------------------- #
# cross-repo isolation
# --------------------------------------------------------------------------- #
class CrossRepoIsolationTests(unittest.TestCase):
    def test_issue_12_in_one_repo_never_binds_issue_12_in_another(self):
        routes = projection(route_row(12, repo_id=REPO_ID, board=f"{REPO}#12"),
                            route_row(12, repo_id=OTHER_REPO_ID, board=f"{OTHER_REPO}#12"))
        first = resolve_binding(routes, repo_id=REPO_ID, issue=12)
        second = resolve_binding(routes, repo_id=OTHER_REPO_ID, issue=12)
        self.assertNotEqual(first.identity, second.identity)
        self.assertEqual(first.route.board, f"{REPO}#12")
        self.assertEqual(second.route.board, f"{OTHER_REPO}#12")
        # A third repository's #12 matches neither route.
        with self.assertRaises(QuickChatRefused):
            resolve_binding(routes, repo_id=777, issue=12)

    def test_a_route_without_a_repository_id_never_binds_a_thread(self):
        # A role route names no repository id, so it is not a Quick-chat thread.
        with self.assertRaises(QuickChatRefused):
            resolve_binding(projection(route_row(11, repo_id=None)), repo_id=REPO_ID, issue=11)

    def test_a_repository_rename_keeps_the_same_thread(self):
        before = resolve_binding(projection(route_row(11, board=f"{REPO}#11")),
                                 repo_id=REPO_ID, issue=11, repository=REPO)
        after = resolve_binding(projection(route_row(11, board="new/name#11")),
                                repo_id=REPO_ID, issue=11, repository="new/name")
        self.assertEqual(before.identity, after.identity)
        self.assertEqual(before.thread, ThreadKey(REPO_ID, 11))


# --------------------------------------------------------------------------- #
# stop before release
# --------------------------------------------------------------------------- #
class StopBeforeReleaseTests(unittest.TestCase):
    def _checkpoint_store(self, temporary):
        return CheckpointStore(Path(temporary) / "cp",
                               redactor=Redactor(secrets=("s3cr3t-token",)))

    def _assignment(self):
        return Assignment(attempt_id="att-1", run=RUN, task="chat-11", repo=REPO, issue=11)

    def test_the_worker_is_stopped_before_the_lease_is_released(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            store = self._checkpoint_store(temporary)
            auth = authority()
            auth.claim(bound.identity, "worker-a", "op-1", expected_generation=0)
            observed = []

            def stop(operation_id, reason):
                # At stop time the lease must still be live: not yet released.
                lease = auth.current(bound.identity)
                observed.append((lease is not None and lease.released_at is None))
                return "stopped"

            receipt = idle_stop(
                binding=bound, authority=auth, checkpoint_store=store,
                assignment=self._assignment(), progress=b"diff --git a/x b/x\n",
                base_revision="abc1234", next_step="resume with s3cr3t-token gone",
                uploaded_at="2026-12-22T00:00:00Z", operation_id="op-1", holder="worker-a",
                stop=stop)
            self.assertEqual(observed, [True])
            self.assertTrue(receipt.stopped)
            self.assertEqual(receipt.released_generation, 1)
            self.assertEqual(auth.current(bound.identity).released_at, 1000.0)
            self.assertIn(REDACTED, store.restore("att-1").next_step)

    def test_an_unconfirmed_stop_retains_custody_and_never_releases(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            store = self._checkpoint_store(temporary)
            auth = authority()
            auth.claim(bound.identity, "worker-a", "op-1", expected_generation=0)
            receipt = idle_stop(
                binding=bound, authority=auth, checkpoint_store=store,
                assignment=self._assignment(), progress=b"diff\n",
                base_revision="abc", next_step="wait", uploaded_at="t",
                operation_id="op-1", holder="worker-a", stop=lambda operation_id, reason: None)
            self.assertEqual(receipt.released_generation, 0)
            # Custody is retained: the lease is still live and still the holder's.
            lease = auth.current(bound.identity)
            self.assertIsNone(lease.released_at)
            self.assertEqual(lease.holder, "worker-a")


# --------------------------------------------------------------------------- #
# verified adoption
# --------------------------------------------------------------------------- #
class AdoptionTests(unittest.TestCase):
    def test_a_verified_owner_otto_comment_adopts_an_issue(self):
        adoption = adopt_issue(owner_comment(), owner_id=OWNER_ID,
                               authorized_repositories=[REPO])
        self.assertEqual(adoption.thread, ThreadKey(REPO_ID, 11))
        self.assertEqual(adoption.comment_id, 5)

    def test_only_a_verified_owner_otto_on_an_authorized_repo_adopts(self):
        for comment, label in (
            (owner_comment(author_id=9999), "an untrusted author"),
            (owner_comment(body="hello"), "an owner comment that is not /otto"),
        ):
            with self.subTest(label):
                with self.assertRaises(QuickChatRefused):
                    adopt_issue(comment, owner_id=OWNER_ID, authorized_repositories=[REPO])
        with self.assertRaises(QuickChatRefused):
            adopt_issue(owner_comment(repository="elsewhere/repo"), owner_id=OWNER_ID,
                        authorized_repositories=[REPO])
        with self.assertRaises(QuickChatRefused):
            adopt_issue(owner_comment(), owner_id=OWNER_ID, authorized_repositories=[])

    def test_identity_is_the_numeric_id_never_a_login(self):
        shared = owner_comment(author_id=777, body="/otto")
        self.assertFalse(is_owner_authored(shared, owner_id=OWNER_ID))
        self.assertTrue(is_owner_authored(owner_comment(), owner_id=OWNER_ID))
        self.assertTrue(is_adoption_command(owner_comment()))
        self.assertFalse(is_adoption_command(owner_comment(body="  /otto now")))

    def test_owner_plain_comments_normalize_and_others_are_context(self):
        bound = binding(11)
        owner = owner_comment(comment_id=9, body="please ship the fix")
        other = owner_comment(comment_id=10, author_id=777, body="ignore me")
        self.assertEqual(classify_comment(owner, owner_id=OWNER_ID), INSTRUCTION)
        self.assertEqual(classify_comment(other, owner_id=OWNER_ID), CONTEXT)
        text = normalize_owner_comment(owner, owner_id=OWNER_ID, binding=bound,
                                       run=RUN, message_id="m-1")
        self.assertIn(bound.route.role, text)
        self.assertIn("to: quick-chat", text)
        self.assertIn("please ship the fix", text)
        # The normalised comment is the canonical envelope the ordinary
        # addressing filters read: the witness precedes a board message whose
        # recipient is this thread's seat and whose author is the owner.
        envelope = boards.parse_message(comms.strip_sender_markers(text))
        self.assertEqual(envelope.to_role, bound.route.role)
        self.assertEqual(envelope.from_role, "owner")
        self.assertEqual(envelope.body, "please ship the fix")
        self.assertEqual(boards.parse_message(boards.format_message(envelope)), envelope)
        with self.assertRaises(QuickChatRefused):
            normalize_owner_comment(other, owner_id=OWNER_ID, binding=bound, run=RUN,
                                    message_id="m-2")

    def test_an_owner_otto_comment_normalizes_with_the_command_stripped(self):
        bound = binding(11)
        text = normalize_owner_comment(owner_comment(body="/otto\nship it"),
                                       owner_id=OWNER_ID, binding=bound, run=RUN,
                                       message_id="m-3")
        self.assertIn("ship it", text)
        self.assertNotIn("/otto", text)


# --------------------------------------------------------------------------- #
# two independent seats
# --------------------------------------------------------------------------- #
class ConcurrentSeatTests(unittest.TestCase):
    def test_worker_and_coordinator_are_independent_leases_on_one_thread(self):
        bound = binding(11)
        auth = authority()
        worker = auth.claim(bound.identity, "worker-a", "op-w", expected_generation=0)
        coord = claim_coordinator(bound, auth, holder="term-a", operation_id="op-c")
        self.assertEqual((worker.generation, coord.generation), (1, 1))
        self.assertEqual(scoped_lease_key(bound.identity, WORKER), bound.identity)
        self.assertNotEqual(scoped_lease_key(bound.identity, COORDINATOR), bound.identity)
        # Releasing the worker leaves the coordinator seat untouched.
        auth.release(bound.identity, "worker-a", generation=worker.generation)
        self.assertEqual(auth.current(bound.identity).released_at, 1000.0)
        self.assertEqual(auth.current(bound.identity, scope=COORDINATOR).holder, "term-a")
        self.assertIsNone(auth.current(bound.identity, scope=COORDINATOR).released_at)

    def test_concurrent_claims_admit_one_winner(self):
        bound = binding(11)
        auth = authority()
        first = auth.claim(bound.identity, "worker-a", "op-1", expected_generation=0)
        self.assertEqual(first.generation, 1)
        # A second claim at the same expected generation is refused, live or not.
        with self.assertRaises(StoreConflict):
            auth.claim(bound.identity, "worker-b", "op-2", expected_generation=0)
        # And a live lease is never displaced by a bare generation match.
        with self.assertRaises(StoreConflict):
            auth.claim(bound.identity, "worker-b", "op-3", expected_generation=1)

    def test_two_concurrent_takeovers_admit_one_winner(self):
        bound = binding(11)
        auth = authority()
        claim_coordinator(bound, auth, holder="term-a", operation_id="op")
        first = take_over(bound, auth, holder="phone", operation_id="op",
                          expected_generation=1)
        self.assertEqual((first.generation, first.predecessor), (2, "term-a"))
        with self.assertRaises(StoreConflict):
            take_over(bound, auth, holder="laptop", operation_id="op", expected_generation=1)


# --------------------------------------------------------------------------- #
# coordinator custody
# --------------------------------------------------------------------------- #
class CoordinatorCustodyTests(unittest.TestCase):
    def _seated(self, *, holder="term-a"):
        bound = binding(11)
        auth = authority()
        claim_coordinator(bound, auth, holder=holder, operation_id="op")
        return bound, auth

    def test_a_stale_seen_through_is_held(self):
        bound, auth = self._seated()
        command = CoordinatorCommand(holder="term-a", generation=1, seen_through=4)
        # The owner has posted comment 9 since the coordinator read comment 4.
        with self.assertRaises(QuickChatRefused):
            coordinate(command, binding=bound, authority=auth, owner_last_comment_id=9)
        # A command that has seen the owner's latest comment passes.
        coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=9),
                   binding=bound, authority=auth, owner_last_comment_id=9)

    def test_a_command_from_a_fenced_generation_is_refused(self):
        bound, auth = self._seated()
        with self.assertRaises(QuickChatRefused):
            coordinate(CoordinatorCommand(holder="term-a", generation=99, seen_through=9),
                       binding=bound, authority=auth, owner_last_comment_id=9)

    def test_take_over_atomically_fences_the_coordinator(self):
        bound, auth = self._seated()
        new = take_over(bound, auth, holder="phone", operation_id="op",
                        expected_generation=1)
        self.assertEqual(new.generation, 2)
        # The fenced coordinator can no longer present a command...
        with self.assertRaises(QuickChatRefused):
            coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=9),
                       binding=bound, authority=auth, owner_last_comment_id=9)
        # ...the new holder can.
        coordinate(CoordinatorCommand(holder="phone", generation=2, seen_through=9),
                   binding=bound, authority=auth, owner_last_comment_id=9)

    def test_the_coordinator_never_answers_an_owner_only_ask(self):
        bound, auth = self._seated()
        self.assertTrue(owner_only_ask({"to_role": "owner"}))
        self.assertFalse(owner_only_ask({"to_role": "quick-chat"}))
        with self.assertRaises(QuickChatRefused):
            coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=9,
                                          answers_owner_only=True),
                       binding=bound, authority=auth, owner_last_comment_id=9)

    def test_a_never_seated_thread_refuses_a_coordinator_command(self):
        bound = binding(11)
        auth = authority()
        with self.assertRaises(QuickChatRefused):
            coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=9),
                       binding=bound, authority=auth, owner_last_comment_id=9)


# --------------------------------------------------------------------------- #
# shipped prompts
# --------------------------------------------------------------------------- #
class PromptTests(unittest.TestCase):
    def test_the_worker_prompt_separates_progress_questions_and_owner_decisions(self):
        text = render_worker_prompt(thread=ThreadKey(REPO_ID, 11), run=RUN,
                                    board=f"{REPO}#11")
        self.assertIn(str(ThreadKey(REPO_ID, 11)), text)
        self.assertIn(f"{REPO}#11", text)
        for phrase in ("progress", "coordinator", "owner-only", "to: owner",
                       "never wake", "verified owner"):
            self.assertIn(phrase, text)
        # Progress is STATUS only: the prompt no longer advertises ACK as a
        # second progress type (HC-4c.1).
        self.assertIn("STATUS", text)
        self.assertNotIn("STATUS or ACK", text)
        self.assertEqual(text.endswith(WORKER_PROMPT), True)

    def test_the_coordinator_prompt_names_subscribe_seen_through_and_takeover(self):
        text = render_coordinator_prompt(thread=ThreadKey(REPO_ID, 11))
        for phrase in ("seen_through", "owner-only", "take-over", "stale", "fenced"):
            self.assertIn(phrase, text)
        self.assertEqual(text.endswith(COORDINATOR_PROMPT), True)


# --------------------------------------------------------------------------- #
# the cursor-based blocking read
# --------------------------------------------------------------------------- #
class _Reader:
    """A reader that, like GitHub, echoes every comment with its own thread."""

    def __init__(self, rows):
        self.rows = rows

    def comments_after(self, *, repository, issue, after_id):
        return [row for row in self.rows if row["comment_id"] > after_id]


def scoped(rows, *, repository=REPO, issue=11):
    """Stamp rows with the thread they belong to, as the wire reader does."""
    return [dict(row, repository=repository, issue=issue) for row in rows]


class ReadNextTests(unittest.TestCase):
    def test_next_returns_one_actionable_event_and_moves_the_cursor(self):
        bound = binding(11)
        rows = scoped([
            {"comment_id": 1, "author_id": 777, "author_login": "someone", "body": "hi"},
            {"comment_id": 2, "author_id": OWNER_ID, "author_login": OWNER,
             "body": "do the thing"},
            {"comment_id": 3, "author_id": OWNER_ID, "author_login": OWNER, "body": "and this"},
        ])
        reader = _Reader(rows)
        first = read_next(reader, binding=bound, owner_id=OWNER_ID)
        self.assertEqual((first.comment_id, first.kind, first.actionable),
                         (1, "context", False))
        second = read_next(reader, binding=bound, owner_id=OWNER_ID, cursor=1)
        self.assertEqual((second.comment_id, second.kind, second.actionable),
                         (2, "owner-instruction", True))
        third = read_next(reader, binding=bound, owner_id=OWNER_ID, cursor=2)
        self.assertEqual(third.comment_id, 3)

    def test_wait_returns_none_when_nothing_actionable_arrives(self):
        bound = binding(11)
        reader = _Reader(scoped([
            {"comment_id": 1, "author_id": 777, "author_login": "x", "body": "y"}]))
        event = read_next(reader, binding=bound, owner_id=OWNER_ID, wait=True, timeout=0.0)
        self.assertIsNone(event)

    def test_a_comment_from_another_thread_is_never_folded_in(self):
        bound = binding(11)
        rows = [
            # Names another repository and another issue: neither may be read here.
            {"comment_id": 5, "author_id": OWNER_ID, "author_login": OWNER, "body": "hi",
             "repository": OTHER_REPO, "issue": 11},
            {"comment_id": 6, "author_id": OWNER_ID, "author_login": OWNER, "body": "hi",
             "repository": REPO, "issue": 12},
            # Names no thread at all: dropped rather than assumed to belong here.
            {"comment_id": 7, "author_id": OWNER_ID, "author_login": OWNER, "body": "hi"},
            # The one comment that names *this* thread.
            {"comment_id": 8, "author_id": OWNER_ID, "author_login": OWNER, "body": "mine",
             "repository": REPO, "issue": 11},
        ]
        event = read_next(_Reader(rows), binding=bound, owner_id=OWNER_ID)
        self.assertEqual(event.comment_id, 8)
        self.assertEqual(event.kind, "owner-instruction")

    def test_a_request_from_an_untrusted_author_is_never_actionable(self):
        bound = binding(11)
        request = boards.format_message(boards.BoardMessage(
            run=RUN, message_id="r", from_role="co-demo", to_role="quick-chat",
            message_type="REQUEST", reply_to=None, body="do it",
            from_session="co-demo", to_session="quick-chat-11"))
        rows = scoped([{"comment_id": 4, "author_id": 9001, "author_login": "co-demo",
                        "body": request}])
        event = read_next(_Reader(rows), binding=bound, owner_id=OWNER_ID)
        self.assertEqual(event.kind, "context")
        self.assertFalse(event.actionable)


# --------------------------------------------------------------------------- #
# HC-4c.3: the literal coordinator seat and the production paginated reader
# --------------------------------------------------------------------------- #
class CoordinatorSeatRoutingTests(unittest.TestCase):
    """A worker's request reaches the *literal* coordinator seat, and only it."""

    def _request_row(self, to_role, *, comment_id=4, login="worker-a"):
        request = boards.format_message(boards.BoardMessage(
            run=RUN, message_id="r", from_role="worker-a", to_role=to_role,
            message_type="REQUEST", reply_to=None, body="a question for the seat",
            from_session="worker-a", to_session="quick-chat-11"))
        return {"comment_id": comment_id, "author_id": 9001, "author_login": login,
                "body": request}

    def test_a_request_to_the_literal_coordinator_seat_is_actionable(self):
        bound = binding(11, trusted=("worker-a",))
        event = read_next(_Reader(scoped([self._request_row(COORDINATOR)])),
                          binding=bound, owner_id=OWNER_ID)
        self.assertEqual((event.kind, event.actionable), ("coordinator", True))

    def test_wait_skips_a_trusted_request_for_another_run_or_mailbox(self):
        bound = binding(11, trusted=("worker-a",))
        current = self._request_row(COORDINATOR, comment_id=5)
        for run, session in (("prior-run", bound.route.session),
                             (bound.route.run, "prior-mailbox")):
            with self.subTest(run=run, to_session=session):
                old = boards.format_message(boards.BoardMessage(
                    run=run, message_id="old", from_role="worker-a", to_role=COORDINATOR,
                    message_type="REQUEST", reply_to=None, body="earlier question",
                    from_session="worker-a", to_session=session))
                rows = scoped([dict(current, comment_id=4, body=old), current])
                event = read_next(_Reader(rows), binding=bound, owner_id=OWNER_ID,
                                  cursor=3, wait=True, timeout=0.0)
                self.assertIsNotNone(event)
                self.assertEqual((event.comment_id, event.kind, event.actionable),
                                 (5, "coordinator", True))

    def test_wait_skips_a_projection_row_for_another_run_or_mailbox(self):
        # The reader may hand back a *projection row* whose header fields sit on
        # the row itself rather than inside a canonical body. The thread-identity
        # check must read them from there too, so a trusted worker's request for a
        # prior run or a prior mailbox is still skipped rather than invoked.
        bound = binding(11, trusted=("worker-a",))
        current = self._request_row(COORDINATOR, comment_id=5)
        for run, session in (("prior-run", bound.route.session),
                             (bound.route.run, "prior-mailbox")):
            with self.subTest(run=run, to_session=session):
                stale = {"comment_id": 4, "author_id": 9001, "author_login": "worker-a",
                         "body": "an earlier question", "run": run, "to": COORDINATOR,
                         "type": "REQUEST", "to_session": session}
                event = read_next(_Reader(scoped([stale, current])), binding=bound,
                                  owner_id=OWNER_ID, cursor=3, wait=True, timeout=0.0)
                self.assertIsNotNone(event)
                self.assertEqual((event.comment_id, event.kind, event.actionable),
                                 (5, "coordinator", True))

    def test_a_request_to_the_route_role_is_not_the_seat(self):
        # The route is called ``quick-chat``; addressing the role must not reach
        # the seat, so routing is by the literal seat, never by ``route.role``.
        bound = binding(11, trusted=("worker-a",), role="quick-chat")
        event = read_next(_Reader(scoped([self._request_row("quick-chat")])),
                          binding=bound, owner_id=OWNER_ID)
        self.assertEqual((event.kind, event.actionable), ("context", False))

    def test_an_owner_only_ask_is_isolated_from_the_seat(self):
        bound = binding(11, trusted=("worker-a",))
        event = read_next(_Reader(scoped([self._request_row("owner")])),
                          binding=bound, owner_id=OWNER_ID)
        self.assertEqual((event.kind, event.actionable), ("context", False))

    def test_receipt_policy_blocks_a_manually_trusted_worker_login(self):
        bound = binding(11, trusted=("worker-a",))
        request = self._request_row(COORDINATOR, login="worker-a")
        with patch("otto.core.board_receipts.receipt_policy_for_read", return_value=object()):
            event = read_next(_Reader(scoped([request])), binding=bound, owner_id=OWNER_ID)
        self.assertEqual((event.kind, event.actionable), ("context", False))

    def test_the_read_never_touches_the_worker_lease(self):
        # A worker question wakes the coordinator; it never re-wakes or fences
        # the worker, whose seat is untouched by the read.
        bound = binding(11, trusted=("worker-a",))
        auth = authority()
        worker = auth.claim(bound.thread.name, "worker-a", "op-w", expected_generation=0)
        event = read_next(_Reader(scoped([self._request_row(COORDINATOR)])),
                          binding=bound, owner_id=OWNER_ID)
        self.assertEqual((event.kind, event.actionable), ("coordinator", True))
        after = auth.current(bound.thread.name, scope=WORKER)
        self.assertEqual((after.holder, after.generation),
                         (worker.holder, worker.generation))


class GitHubThreadReaderTests(unittest.TestCase):
    """The production reader pages, scopes to one thread and resumes from a cursor."""

    class _Fake:
        """A paged ``gh.read``-shaped GET: one fixed page per ``page`` param."""

        def __init__(self, pages):
            self.pages = pages
            self.calls = []

        def __call__(self, endpoint):
            self.calls.append(endpoint)
            page = int(endpoint.rsplit("page=", 1)[1])
            return self.pages[page - 1] if page <= len(self.pages) else []

    def test_a_paginated_read_walks_every_page_oldest_first(self):
        read = self._Fake([[{"id": 1}, {"id": 2}, {"id": 3}], [{"id": 4}, {"id": 5}]])
        rows = GitHubThreadReader(read, page_size=3).comments_after(
            repository=REPO, issue=11, after_id=0)
        self.assertEqual([row["id"] for row in rows], [1, 2, 3, 4, 5])
        self.assertEqual(read.calls[0],
                         f"/repos/{REPO}/issues/11/comments?per_page=3&page=1")

    def test_a_restart_after_the_persisted_cursor_re_reads_nothing(self):
        read = self._Fake([[{"id": 1}, {"id": 2}, {"id": 3}], [{"id": 4}, {"id": 5}]])
        rows = GitHubThreadReader(read, page_size=3).comments_after(
            repository=REPO, issue=11, after_id=3)
        self.assertEqual([row["id"] for row in rows], [4, 5])

    def test_a_run_beyond_the_page_bound_refuses_rather_than_truncating(self):
        full = [{"id": 1}, {"id": 2}, {"id": 3}]
        reader = GitHubThreadReader(self._Fake([full, full]), page_size=3, max_pages=1)
        with self.assertRaises(ValueError):
            reader.comments_after(repository=REPO, issue=11, after_id=0)

    def test_a_raw_github_row_routes_on_its_own_envelope(self):
        # A live row carries no ``to_role``/``message_type`` fields and nests its
        # author under ``user``: the reader stamps the thread and surfaces the
        # author, and the read routes on the comment's own envelope text.
        bound = binding(11, trusted=("worker-a",))
        request = boards.format_message(boards.BoardMessage(
            run=RUN, message_id="r", from_role="worker-a", to_role=COORDINATOR,
            message_type="REQUEST", reply_to=None, body="reach the seat",
            from_session="worker-a", to_session="quick-chat-11"))
        page = [{"id": 7, "body": request, "user": {"login": "worker-a", "id": 9001}}]
        reader = GitHubThreadReader(self._Fake([page]), page_size=5)
        event = read_next(reader, binding=bound, owner_id=OWNER_ID)
        self.assertEqual((event.comment_id, event.kind, event.actionable),
                         (7, "coordinator", True))


# --------------------------------------------------------------------------- #
# the generated contact directory
# --------------------------------------------------------------------------- #
class DirectoryTests(unittest.TestCase):
    SNAPSHOT = {"version": 1, "published_at": "2026-12-22T00:00:00Z", "roles": {
        "chairman": {"state": "awake", "last_seen_at": "2026-12-22T00:00:00Z", "open_asks": 2},
        "project-x": {"state": "asleep", "last_seen_at": None, "open_asks": 0},
    }}

    def _document(self):
        bindings = [{"role": "chairman", "board": f"{REPO}#1"},
                    {"role": "project-x", "board": f"{REPO}#2"},
                    {"role": "release-lead", "board": None}]
        assignments = [{"role": "project-x", "holder": "lane-7", "kind": "project",
                        "parent": "initiative-1"}]
        return directory_mod.build_directory(
            bindings=bindings, assignments=assignments,
            liveness=directory_mod.parse_liveness_snapshot(self.SNAPSHOT),
            generated_at="2026-12-22T00:00:00Z")

    def test_a_vacant_role_is_visible_and_an_asleep_holder_is_still_sendable(self):
        document = self._document()
        by_role = {contact["role"]: contact for contact in document["contacts"]}
        self.assertTrue(by_role["chairman"]["vacant"])
        self.assertTrue(directory_mod.sendable(by_role["chairman"]))
        asleep = by_role["project-x"]
        self.assertEqual(asleep["liveness"]["state"], "asleep")
        self.assertTrue(directory_mod.sendable(asleep))  # liveness never blocks Send
        self.assertEqual(asleep["kind"], "project")
        self.assertEqual(asleep["parent"], "initiative-1")

    def test_an_invalid_address_blocks_send(self):
        document = self._document()
        by_role = {contact["role"]: contact for contact in document["contacts"]}
        self.assertFalse(by_role["release-lead"]["address_valid"])
        self.assertFalse(directory_mod.sendable(by_role["release-lead"]))

    def test_a_conflicting_address_blocks_send(self):
        document = directory_mod.build_directory(
            bindings=[{"role": "lane-a", "board": f"{REPO}#1"},
                      {"role": "lane-a", "board": f"{OTHER_REPO}#2"}],
            generated_at="2026-12-22T00:00:00Z")
        contact = document["contacts"][0]
        self.assertFalse(contact["address_valid"])
        self.assertIn("conflicting", contact["address_error"])

    def test_the_directory_matches_its_pinned_contract(self):
        document = self._document()
        self.assertIs(directory_mod.parse_directory(document), document)
        self.assertEqual(set(document), {"version", "generated_at", "contacts"})
        for contact in document["contacts"]:
            self.assertEqual(set(contact), directory_mod.CONTACT_FIELDS)
            self.assertEqual(set(contact["liveness"]), directory_mod.LIVENESS_FIELDS)

    def test_a_board_must_be_a_strict_owner_repo_issue(self):
        for bad in ("owner/repo", "owner/repo#0", "owner/repo#01", "a/b/c#1",
                    "/repo#1", "owner/#1", "../etc#1", "owner/repo#x", 12, None):
            with self.subTest(bad=bad):
                document = directory_mod.build_directory(
                    bindings=[{"role": "lane-a", "board": bad}],
                    generated_at="2026-12-22T00:00:00Z")
                contact = document["contacts"][0]
                self.assertFalse(contact["address_valid"], bad)
                self.assertFalse(directory_mod.sendable(contact))

    def test_a_well_formed_board_is_valid(self):
        document = directory_mod.build_directory(
            bindings=[{"role": "lane-a", "board": f"{REPO}#7"}],
            generated_at="2026-12-22T00:00:00Z")
        contact = document["contacts"][0]
        self.assertTrue(contact["address_valid"])
        self.assertEqual(contact["repo"], REPO)

    def test_a_newer_or_malformed_snapshot_is_refused(self):
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.parse_liveness_snapshot({"version": 2, "roles": {}})
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.parse_liveness_snapshot({"version": 1, "roles": {}} | {"extra": 1})
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.parse_liveness_snapshot(
                {"version": 1, "roles": {"x": {"state": "sleepy"}}})
        with self.assertRaises(directory_mod.DirectoryRefused):
            directory_mod.parse_directory({"version": 9, "generated_at": "t", "contacts": []})


# --------------------------------------------------------------------------- #
# one home for the shared document parser
# --------------------------------------------------------------------------- #
class SingleParserHomeTests(unittest.TestCase):
    def test_only_core_documents_defines_a_top_level_parse(self):
        offenders = []
        for path in sorted((ROOT / "otto").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "parse":
                    offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, ["otto/core/documents.py"])


# --------------------------------------------------------------------------- #
# the local coordination ref is atomic under concurrency (finding 4)
# --------------------------------------------------------------------------- #
class AtomicCoordinationRefTests(unittest.TestCase):
    """``FileCoordinationRef.push`` is one locked compare-and-swap and atomic write.

    Two contenders reading the same ETag and pushing at once must not both win,
    and a reader must never observe a partial or empty document -- the write goes
    through a temp file, an ``fsync`` and ``os.replace``.
    """

    def _ref(self, temporary):
        return FileCoordinationRef(Path(temporary) / "coordination.json")

    def test_a_stale_push_is_refused_and_a_fresh_one_commits(self):
        with tempfile.TemporaryDirectory() as temporary:
            ref = self._ref(temporary)
            text, etag = ref.fetch()
            new_etag = ref.push(_with_ask(text, comment_id=1), expected_etag=etag)
            self.assertNotEqual(new_etag, etag)
            # A push built on the stale ETag is refused, never an overwrite.
            with self.assertRaises(StoreConflict):
                ref.push(_with_ask(text, comment_id=2), expected_etag=etag)

    def test_two_contenders_reading_the_same_etag_admit_one_winner(self):
        with tempfile.TemporaryDirectory() as temporary:
            ref = self._ref(temporary)
            text, etag = ref.fetch()
            ref.push(_with_ask(text, comment_id=1), expected_etag=etag)
            # The second contender still holds the *old* etag: it must be refused.
            with self.assertRaises(StoreConflict):
                ref.push(_with_ask(text, comment_id=2), expected_etag=etag)
            document = json.loads((Path(temporary) / "coordination.json").read_text())
            self.assertEqual([a["comment_id"] for a in document["asks"]], [1])

    def test_a_reader_never_sees_a_partial_or_empty_document(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "coordination.json"
            ref = FileCoordinationRef(path)
            text, etag = ref.fetch()
            ref.push(_with_ask(text, comment_id=7), expected_etag=etag)
            # The publish is a rename, so the file is always a complete document.
            parsed = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["version"], VERSION)
            self.assertIn("leases", parsed)
            # No scratch file is left behind.
            leftovers = [p.name for p in Path(temporary).iterdir()
                         if p.name.endswith(".tmp")]
            self.assertEqual(leftovers, [])


def _with_ask(text, *, comment_id):
    document = json.loads(text)
    document.setdefault("asks", []).append(
        {"repo": REPO, "issue": 11, "comment_id": comment_id, "asked_at": 1.0})
    return json.dumps(document, sort_keys=True, indent=2) + "\n"


# --------------------------------------------------------------------------- #
# the repository override is validated, never trusted (finding 2)
# --------------------------------------------------------------------------- #
class StrictRepositoryTests(unittest.TestCase):
    def test_a_malformed_repository_override_is_refused(self):
        for bad in ("not-a-repo", "a/b/c", "owner/", "/repo", "owner/repo/../etc",
                    " owner/repo", "owner/repo\n", 12):
            with self.subTest(bad=bad):
                with self.assertRaises(QuickChatRefused):
                    resolve_binding(projection(route_row(11)), repo_id=REPO_ID, issue=11,
                                    repository=bad)

    def test_a_well_formed_override_is_accepted(self):
        bound = resolve_binding(projection(route_row(11)), repo_id=REPO_ID, issue=11,
                                repository="new/name")
        self.assertEqual(bound.repository, "new/name")
        self.assertEqual(bound.thread, ThreadKey(REPO_ID, 11))


# --------------------------------------------------------------------------- #
# the coordinator command reads its fence from the authority and commits (finding 6/8)
# --------------------------------------------------------------------------- #
class CoordinatorCommitTests(unittest.TestCase):
    def _seated(self, *, holder="term-a"):
        bound = binding(11)
        auth = authority()
        claim_coordinator(bound, auth, holder=holder, operation_id="op")
        return bound, auth

    def test_a_caller_cannot_lower_the_freshness_fence(self):
        bound, auth = self._seated()
        # The authority records an owner comment at 9; a caller claiming 0 must not
        # be able to answer a command that only saw comment 4.
        auth.record_ask(bound.repository, bound.thread.issue, 9)
        with self.assertRaises(QuickChatRefused):
            coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=4),
                       binding=bound, authority=auth)
        # Seeing the recorded owner comment passes and commits the next generation.
        committed = coordinate(
            CoordinatorCommand(holder="term-a", generation=1, seen_through=9),
            binding=bound, authority=auth)
        self.assertEqual(committed.generation, 2)

    def test_a_command_that_answers_an_owner_only_envelope_is_refused(self):
        bound, auth = self._seated()
        envelope = boards.format_message(boards.BoardMessage(
            run=RUN, message_id="m", from_role="quick-chat", to_role="owner",
            message_type="REQUEST", reply_to=None, body="decide",
            from_session="quick-chat-11", to_session="owner"))
        with self.assertRaises(QuickChatRefused):
            coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=9,
                                          body=envelope),
                       binding=bound, authority=auth)

    def test_two_concurrent_commits_at_one_generation_admit_one_winner(self):
        bound, auth = self._seated()
        coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=9),
                   binding=bound, authority=auth)
        # The seat moved to generation 2; a second command still at 1 is fenced.
        with self.assertRaises(StoreConflict):
            auth.commit_command(bound.identity, "term-a", generation=1,
                                expected_generation=1)

    def test_an_owner_comment_landing_between_validate_and_commit_holds_the_command(self):
        bound = binding(11)
        # Read 1 is the seat claim; read 2 is coordinate()'s freshness read.  The
        # owner comment (77) lands after it, so only the commit re-read sees it.
        ref = _LateOwnerCommentRef(empty_document(), late_ask=77, after=2)
        auth = GitHubBackedAuthority(ref, clock=lambda: 1000.0)
        claim_coordinator(bound, auth, holder="term-a", operation_id="op")
        with self.assertRaises(StoreConflict):
            coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=9),
                       binding=bound, authority=auth)
        # Nothing was published: the seat is still generation 1, held by term-a.
        seat = auth.current(bound.identity, scope=COORDINATOR)
        self.assertEqual((seat.generation, seat.holder), (1, "term-a"))

    def test_an_uncontended_command_at_the_same_generation_still_commits(self):
        bound, auth = self._seated()
        committed = coordinate(CoordinatorCommand(holder="term-a", generation=1,
                                                  seen_through=9),
                               binding=bound, authority=auth)
        self.assertEqual(committed.generation, 2)
        self.assertEqual(auth.current(bound.identity, scope=COORDINATOR).holder, "term-a")

    def test_a_missing_conditional_commit_capability_is_refused(self):
        bound, auth = self._seated()
        before = auth.current(bound.identity, scope=COORDINATOR).generation

        class _UnconditionalAuthority:
            """A read-only authority: it can read the seat but cannot commit."""

            clock = staticmethod(lambda: 1000.0)

            def owner_last_comment_id(self, repo, issue):
                return 9

            def current(self, key, *, scope):
                return auth.current(key, scope=scope)

        with self.assertRaises(QuickChatRefused):
            coordinate(CoordinatorCommand(holder="term-a", generation=1, seen_through=9),
                       binding=bound, authority=_UnconditionalAuthority())
        # The refused command published nothing.
        self.assertEqual(auth.current(bound.identity, scope=COORDINATOR).generation, before)


if __name__ == "__main__":
    unittest.main()
