"""Focused proof for HC-4c.5 -- the recoverable first send (``otto/runtime/quick_chat_open.py``).

The two failures this contract exists for are opposite and both fatal:

* a **crash before the POST** -- nothing was created, so the request must be
  sent exactly once on the next attempt; and
* a **lost POST response** -- the request may or may not have landed, so it is
  ``unknown`` and must never be sent again blind.

Matching by *title* cannot tell them apart, so nothing here looks at a title.
What is asserted, in the order the card names it:

* **caller-stable operation id** -- the same logical request maps to one id
  across retries, and an edited draft or another nonce maps to another;
* **durable creation intent before the POST** -- the intent is written, and the
  attempt marked, before any POST, on the *same* ref the runtime authority uses
  (one ref, one compare-and-swap, two named sub-documents -- never a second store);
* **operation marker in the initial issue body**;
* **the B2 crash matrix** -- a crash *before* the POST, *after* GitHub acceptance
  but *before* binding, *after* binding and *after* claim each recover to exactly
  one logical request (one issue, one seat);
* **lost POST resolves to ``unknown``** and is never recovered by title, while a
  recovery pass either adopts the one issue that landed or holds;
* **unreadable state fails closed** -- a repository that cannot be read is a
  refusal, never an implicit "nothing was created, so post again";
* **HC-4c.2** -- two independent hosts with **empty local state** both recover the
  same coordination document through ``GitCoordinationRef`` over a **local bare Git
  remote**: one winning seat, no cross-talk and no second CAS implementation.

Every remote read is a real ``git ls-remote``/``fetch``/``push`` against a
disposable local bare repository: no network, no credential and no GitHub call.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto.runtime.github_authority import (  # noqa: E402
    GIT_RUNTIME_BLOB,
    VERSION,
    GitCoordinationRef,
    GitHubBackedAuthority,
    ThreadBinding,
    lease_key,
)
from otto.runtime.quick_chat_open import (  # noqa: E402
    BOUND,
    HELD,
    OPEN_BLOB,
    OPENED,
    POSTING,
    QUARANTINED,
    RECOVERED,
    RESERVED,
    UNKNOWN,
    IssueUnknown,
    OpenIntentStore,
    OpenRefused,
    OpenRequest,
    marker_for,
    open_chat,
    open_intent_ref,
    operation_id,
    recover,
    reserve,
)
from otto.runtime.store import StoreConflict  # noqa: E402

REPO = "peteromallet/otto-hub"
REPO_ID = 100200300
OWNER = "peteromallet"
OWNER_ID = 4242
RUN = "quick-chat-run"

#: The runtime authority's empty document, which the shared Git transport returns
#: for a blob that has never been written -- the sentinel the intent parser reads
#: as "this sub-document does not exist yet".
EMPTY_RUNTIME = json.dumps({"version": VERSION, "leases": [], "asks": [],
                            "resolutions": [], "bindings": {}})


class _Crash(BaseException):
    """A simulated process death: nothing after it runs, and no handler swallows it."""


# --------------------------------------------------------------------------- #
# the in-memory seams (offline: no network, no GitHub)
# --------------------------------------------------------------------------- #
class _MemRemote:
    """One in-memory Git ref: a root tree of named blobs, moved by one moveable etag."""

    def __init__(self, blobs: dict | None = None, etag: str = "e0") -> None:
        self.blobs = dict(blobs or {})
        self.etag = etag
        self._n = 0


class _MemRef:
    """One blob's :class:`CoordinationRef` view over a shared :class:`_MemRemote`.

    This mirrors ``GitCoordinationRef`` exactly: two transports over one ref, each
    reading and writing only its own blob while the ref's etag compare-and-swaps
    both, and an absent blob reading as the runtime authority's empty document.
    """

    def __init__(self, remote: _MemRemote, blob: str) -> None:
        self.remote = remote
        self.blob = blob

    def fetch(self):
        text = self.remote.blobs.get(self.blob, "")
        return (text if text.strip() else EMPTY_RUNTIME), self.remote.etag

    def push(self, text: str, *, expected_etag: str) -> str:
        if expected_etag != self.remote.etag:
            raise StoreConflict(f"etag moved from {expected_etag!r} to {self.remote.etag!r}")
        self.remote._n += 1
        self.remote.blobs[self.blob] = text
        self.remote.etag = f"e{self.remote._n}"
        return self.remote.etag


class _FakeGitHub:
    """One in-memory GitHub: shared by every host, exactly like the real one."""

    def __init__(self) -> None:
        self.issues: list[dict] = []
        self.attempts: list[dict] = []
        self._next = 100
        self.list_error: Exception | None = None
        self.crash_after_create: bool = False
        self.lose_response: bool = False
        self.lose_response_lands: bool = True

    def create_issue(self, *, repository: str, title: str, body: str) -> dict:
        self._next += 1
        record = {"number": self._next, "repo_id": REPO_ID, "author_id": OWNER_ID,
                  "title": title, "body": body}
        self.attempts.append(record)
        if self.crash_after_create:
            self.issues.append(record)
            raise _Crash("process died after GitHub accepted the issue")
        if self.lose_response:
            # The write may or may not have reached GitHub; the caller learns nothing.
            if self.lose_response_lands:
                self.issues.append(record)
            raise IssueUnknown("the POST response was lost after the request was sent")
        self.issues.append(record)
        return record

    def list_issues(self, *, repository: str):
        if self.list_error is not None:
            raise self.list_error
        return [dict(row) for row in self.issues]


def request(*, request_key: str = "req-1", title: str = "A chat about the plan",
            body: str = "please look at the plan", run: str = RUN) -> OpenRequest:
    return OpenRequest(repository=REPO, repo_id=REPO_ID, owner_id=OWNER_ID,
                       request_key=request_key, title=title, body=body, run=run,
                       session="quick-chat-1", holder="hub-app",
                       trusted=(OWNER,))


def _host(remote: _MemRemote) -> tuple[OpenIntentStore, GitHubBackedAuthority]:
    """One host's empty local state over the durable ref (two blobs, one ref)."""
    return (OpenIntentStore(_MemRef(remote, OPEN_BLOB)),
            GitHubBackedAuthority(_MemRef(remote, GIT_RUNTIME_BLOB), clock=lambda: 1000.0))


class _ClaimCrash:
    """A real authority whose first ``claim`` dies after the binding was written."""

    def __init__(self, inner: GitHubBackedAuthority) -> None:
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def claim(self, *args, **kwargs):
        raise _Crash("process died after binding the thread, before claiming the seat")


# --------------------------------------------------------------------------- #
# the caller-stable operation id
# --------------------------------------------------------------------------- #
class OperationIdTests(unittest.TestCase):
    def test_the_same_logical_request_maps_to_one_operation_id_across_retries(self):
        self.assertEqual(operation_id(request()), operation_id(request()))
        self.assertEqual(marker_for(operation_id(request())),
                         marker_for(operation_id(request())))

    def test_another_nonce_or_an_edited_draft_is_a_different_logical_request(self):
        base = operation_id(request())
        self.assertNotEqual(base, operation_id(request(request_key="req-2")))
        self.assertNotEqual(base, operation_id(request(title="another title")))
        self.assertNotEqual(base, operation_id(request(body="please look at the plan.")))

    def test_the_marker_is_embedded_in_the_initial_issue_body(self):
        seam = _FakeGitHub()
        intents, authority = _host(_MemRemote())
        req = request()
        outcome = open_chat(req, issues=seam, intents=intents, authority=authority)
        self.assertEqual(outcome.status, OPENED)
        self.assertEqual(len(seam.attempts), 1)
        marker = marker_for(operation_id(req))
        self.assertIn(marker, seam.attempts[0]["body"].splitlines())


# --------------------------------------------------------------------------- #
# the durable creation intent rides the one ref (never a second store)
# --------------------------------------------------------------------------- #
class IntentTests(unittest.TestCase):
    def test_the_intent_is_written_before_the_post_and_marked_posting_at_it(self):
        seam = _FakeGitHub()
        remote = _MemRemote()
        intents, authority = _host(remote)
        req = request()
        reserve(req, intents)
        intent = json.loads(remote.blobs[OPEN_BLOB])["intents"][operation_id(req)]
        self.assertEqual(intent["state"], RESERVED)
        self.assertEqual(seam.attempts, [])          # nothing posted yet
        open_chat(req, issues=seam, intents=intents, authority=authority)
        self.assertEqual(len(seam.attempts), 1)
        # ... and the runtime authority's own document is untouched and readable
        # beside the intent: one ref, two named sub-documents, one compare-and-swap.
        self.assertEqual(sorted(remote.blobs), sorted([OPEN_BLOB, GIT_RUNTIME_BLOB]))

    def test_the_intent_is_idempotent_by_operation_id(self):
        intents, _ = _host(_MemRemote())
        req = request()
        self.assertEqual(reserve(req, intents), reserve(req, intents))
        self.assertEqual(reserve(req, intents).state, RESERVED)


# --------------------------------------------------------------------------- #
# the B2 crash matrix: each recovers to exactly one logical request
# --------------------------------------------------------------------------- #
class CrashMatrixTests(unittest.TestCase):
    def setUp(self) -> None:
        self.remote = _MemRemote()
        self.seam = _FakeGitHub()

    def test_crash_before_the_post_recovers_by_sending_exactly_once(self):
        req = request()
        intents, _authority = _host(self.remote)
        reserve(req, intents)                        # durable intent, then the process dies
        self.assertEqual(self.seam.attempts, [])
        # A fresh process over the same durable ref sends the one request.
        restarted_intents, restarted_authority = _host(self.remote)
        outcome = open_chat(req, issues=self.seam, intents=restarted_intents,
                            authority=restarted_authority)
        self.assertEqual(outcome.status, OPENED)
        self.assertEqual(len(self.seam.attempts), 1)
        self.assertEqual((outcome.issue, outcome.generation), (self.seam.issues[0]["number"], 1))

    def test_crash_after_acceptance_before_binding_adopts_the_one_issue(self):
        req = request()
        intents, authority = _host(self.remote)
        self.seam.crash_after_create = True
        with self.assertRaises(_Crash):
            open_chat(req, issues=self.seam, intents=intents, authority=authority)
        self.assertEqual(len(self.seam.issues), 1)   # GitHub accepted it
        self.seam.crash_after_create = False
        restarted_intents, restarted_authority = _host(self.remote)
        outcome = open_chat(req, issues=self.seam, intents=restarted_intents,
                            authority=restarted_authority)
        self.assertEqual(outcome.status, RECOVERED)
        self.assertEqual(len(self.seam.attempts), 1)  # never a second POST
        self.assertEqual(outcome.issue, self.seam.issues[0]["number"])

    def test_crash_after_binding_before_claim_recovers_to_one_seat(self):
        req = request()
        intents, authority = _host(self.remote)
        with self.assertRaises(_Crash):
            open_chat(req, issues=self.seam, intents=intents,
                      authority=_ClaimCrash(authority))
        self.assertEqual(len(self.seam.attempts), 1)
        thread = lease_key(REPO_ID, self.seam.issues[0]["number"])
        self.assertEqual(authority.binding_for(thread),
                         ThreadBinding(repo_id=REPO_ID, issue=self.seam.issues[0]["number"]))
        self.assertIsNone(authority.current(thread))     # bound, but no seat yet
        restarted_intents, restarted_authority = _host(self.remote)
        outcome = open_chat(req, issues=self.seam, intents=restarted_intents,
                            authority=restarted_authority)
        self.assertEqual(outcome.status, RECOVERED)
        self.assertEqual((outcome.generation, outcome.holder), (1, "hub-app"))
        self.assertEqual(len(self.seam.attempts), 1)

    def test_crash_after_claim_recovers_without_a_second_seat_or_issue(self):
        req = request()
        intents, authority = _host(self.remote)
        first = open_chat(req, issues=self.seam, intents=intents, authority=authority)
        self.assertEqual((first.status, first.generation), (OPENED, 1))
        intents_after, authority_after = _host(self.remote)
        outcome = open_chat(req, issues=self.seam, intents=intents_after,
                            authority=authority_after)
        self.assertEqual(outcome.status, RECOVERED)
        self.assertEqual((outcome.issue, outcome.generation), (first.issue, 1))
        self.assertEqual(len(self.seam.attempts), 1)
        self.assertEqual(authority_after.generation(lease_key(first.repo_id, first.issue)), 1)

    def test_a_lost_post_response_resolves_to_unknown_and_is_not_retried_blind(self):
        req = request()
        intents, authority = _host(self.remote)
        self.seam.lose_response = True
        self.seam.lose_response_lands = True
        outcome = open_chat(req, issues=self.seam, intents=intents, authority=authority)
        self.assertEqual(outcome.status, UNKNOWN)
        self.assertEqual(outcome.issue, 0)
        # The recovery pass adopts the one issue that landed; it never posts again.
        restarted_intents, restarted_authority = _host(self.remote)
        recovered = recover(req, issues=self.seam, intents=restarted_intents,
                            authority=restarted_authority)
        self.assertEqual(recovered.status, RECOVERED)
        self.assertEqual(len(self.seam.attempts), 1)

    def test_a_lost_post_that_never_landed_holds_and_never_posts_again(self):
        req = request()
        intents, authority = _host(self.remote)
        self.seam.lose_response = True
        self.seam.lose_response_lands = False
        outcome = open_chat(req, issues=self.seam, intents=intents, authority=authority)
        self.assertEqual(outcome.status, UNKNOWN)
        self.assertEqual(self.seam.issues, [])
        # Nothing is visible on GitHub and the attempt was already made: hold, never
        # a second POST (the outcome cannot be read back).
        restarted_intents, restarted_authority = _host(self.remote)
        recovery = recover(req, issues=self.seam, intents=restarted_intents,
                           authority=restarted_authority)
        self.assertEqual(recovery.status, HELD)
        self.assertEqual(len(self.seam.attempts), 1)
        self.assertEqual(restarted_intents.get(operation_id(req)).state, POSTING)


# --------------------------------------------------------------------------- #
# never recover by title; quarantine; fail closed
# --------------------------------------------------------------------------- #
class SafetyTests(unittest.TestCase):
    def test_two_same_title_threads_are_two_requests_and_never_cross_talk(self):
        seam = _FakeGitHub()
        intents, authority = _host(_MemRemote())
        first = open_chat(request(request_key="req-a"), issues=seam, intents=intents,
                          authority=authority)
        second = open_chat(request(request_key="req-b"), issues=seam, intents=intents,
                           authority=authority)
        self.assertEqual((first.status, second.status), (OPENED, OPENED))
        self.assertNotEqual(first.issue, second.issue)
        self.assertNotEqual(first.operation_id, second.operation_id)

    def test_two_marker_matches_are_quarantined_and_never_adopted(self):
        seam = _FakeGitHub()
        intents, authority = _host(_MemRemote())
        req = request()
        marker = marker_for(operation_id(req))
        for number in (7, 8):
            seam.issues.append({"number": number, "repo_id": REPO_ID, "author_id": OWNER_ID,
                                "title": req.title, "body": f"{req.body}\n\n{marker}"})
        outcome = open_chat(req, issues=seam, intents=intents, authority=authority)
        self.assertEqual(outcome.status, QUARANTINED)
        self.assertEqual(seam.attempts, [])

    def test_a_marker_from_another_creator_is_never_adopted(self):
        seam = _FakeGitHub()
        intents, authority = _host(_MemRemote())
        req = request()
        marker = marker_for(operation_id(req))
        seam.issues.append({"number": 7, "repo_id": REPO_ID, "author_id": OWNER_ID + 1,
                            "title": req.title, "body": f"x\n\n{marker}"})
        outcome = open_chat(req, issues=seam, intents=intents, authority=authority)
        # The impostor is ignored, so this is the one safe send.
        self.assertEqual(outcome.status, OPENED)
        self.assertEqual(len(seam.attempts), 1)

    def test_an_unreadable_repository_fails_closed_and_never_posts(self):
        seam = _FakeGitHub()
        seam.list_error = OSError("github unreachable")
        intents, authority = _host(_MemRemote())
        with self.assertRaises(OpenRefused):
            open_chat(request(), issues=seam, intents=intents, authority=authority)
        self.assertEqual(seam.attempts, [])

    def test_an_unauthorized_repository_is_refused_before_any_write(self):
        seam = _FakeGitHub()
        remote = _MemRemote()
        intents, authority = _host(remote)
        with self.assertRaises(OpenRefused):
            open_chat(request(), issues=seam, intents=intents, authority=authority,
                      authorized_repositories=["someone/else"])
        self.assertIsNone(intents.get(operation_id(request())))
        self.assertEqual(seam.attempts, [])
        self.assertEqual(remote.blobs, {})

    def test_a_malformed_intent_document_is_refused(self):
        remote = _MemRemote({OPEN_BLOB: json.dumps({"version": 99, "intents": {}})})
        intents, _ = _host(remote)
        with self.assertRaises(OpenRefused):
            intents.get("op")


# --------------------------------------------------------------------------- #
# HC-4c.2: two independent hosts over one local bare Git remote
# --------------------------------------------------------------------------- #
class TwoHostGitTests(unittest.TestCase):
    """Two hosts with empty local state fence each other through Git alone."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.remote = str(Path(self._tmp.name) / "remote.git")
        subprocess.run(["git", "init", "--bare", "--quiet", self.remote],
                       check=True, capture_output=True)

    def _host(self):
        """One host: its own mirrors and its own empty local state."""
        intent_ref = open_intent_ref(self.remote)
        self.addCleanup(intent_ref.close)
        runtime_ref = GitCoordinationRef(self.remote)
        self.addCleanup(runtime_ref.close)
        return OpenIntentStore(intent_ref), GitHubBackedAuthority(runtime_ref,
                                                                 clock=lambda: 1000.0)

    def test_two_hosts_recover_one_thread_and_one_winning_seat(self):
        github = _FakeGitHub()
        req = request()
        # Host A opens the chat: one issue, one binding, one seat -- all on Git.
        a_intents, a_authority = self._host()
        opened = open_chat(req, issues=github, intents=a_intents, authority=a_authority)
        self.assertEqual((opened.status, opened.generation), (OPENED, 1))
        self.assertEqual(len(github.attempts), 1)

        # Host B is brand new: its own mirrors, no local state at all.
        b_intents, b_authority = self._host()
        intent = b_intents.get(opened.operation_id)
        self.assertIsNotNone(intent)
        self.assertEqual((intent.state, intent.issue), (BOUND, opened.issue))
        self.assertEqual(b_authority.binding_for(lease_key(REPO_ID, opened.issue)),
                         ThreadBinding(repo_id=REPO_ID, issue=opened.issue))
        lease = b_authority.current(lease_key(REPO_ID, opened.issue))
        self.assertEqual((lease.holder, lease.generation), ("hub-app", 1))
        self.assertEqual(lease.operation_id, opened.operation_id)

        # Host B recovers the *same* thread through Git, adopting the one issue.
        recovered = recover(req, issues=github, intents=b_intents, authority=b_authority)
        self.assertEqual(recovered.status, RECOVERED)
        self.assertEqual((recovered.issue, recovered.generation), (opened.issue, 1))
        self.assertEqual(len(github.attempts), 1)      # never a second POST

        # The seat is held at generation 1: another claimant at generation 0 loses.
        c_intents, c_authority = self._host()
        with self.assertRaises(StoreConflict):
            c_authority.claim(lease_key(REPO_ID, opened.issue), "host-c", "other-op",
                              expected_generation=0)

    def test_one_ref_carries_both_named_sub_documents(self):
        github = _FakeGitHub()
        intents, authority = self._host()
        open_chat(request(), issues=github, intents=intents, authority=authority)
        reader = GitCoordinationRef(self.remote)
        self.addCleanup(reader.close)
        _sha, blobs = reader.read_tree()
        self.assertEqual(sorted(blobs), sorted([GIT_RUNTIME_BLOB, OPEN_BLOB]))

    def test_two_threads_share_no_lease_across_hosts(self):
        github = _FakeGitHub()
        a_intents, a_authority = self._host()
        first = open_chat(request(request_key="req-a"), issues=github, intents=a_intents,
                          authority=a_authority)
        second = open_chat(request(request_key="req-b"), issues=github, intents=a_intents,
                           authority=a_authority)
        self.assertNotEqual(first.issue, second.issue)
        _b_intents, b_authority = self._host()
        self.assertIsNone(b_authority.current(lease_key(REPO_ID, first.issue)).released_at)
        self.assertIsNone(b_authority.current(lease_key(REPO_ID, second.issue)).released_at)
        # A release on the first thread never touches the second.
        b_authority.release(lease_key(REPO_ID, first.issue), "hub-app", generation=1,
                            now=1060.0)
        self.assertEqual(
            b_authority.current(lease_key(REPO_ID, first.issue)).released_at, 1060.0)
        self.assertIsNone(
            b_authority.current(lease_key(REPO_ID, second.issue)).released_at)


if __name__ == "__main__":
    unittest.main()
