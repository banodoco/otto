"""HC-4c -- the ``otto chat`` Git transport driven end to end through ``otto.cli.main``.

``tests/test_p4_2a_coordination_cas.py`` proves the one Git compare-and-swap and
its ``ChatAuthoritySwitchTestCase`` unit-tests ``_chat_authority(args)``; what was
missing is a proof that the **real entry point** -- ``otto.cli.main(["chat", ...])``,
parsing argv exactly as the CLI does -- selects the durable transport, fences two
hosts, refuses the transport ambiguity and the parent/child ref collision, and
carries the recoverable first-send sub-document on the same ref.  That is what is
asserted here, in the order the card names it:

* **two independent hosts with empty local state** -- two sequential ``main``
  invocations (each its own disposable mirror, nothing but the bare remote shared)
  read generation 0: the second's conditional write is refused as a **stale
  generation** rather than displacing the first, and the shared ref shows one seat
  (a stale-generation refusal, not simultaneous contention);
* **mutual exclusion of transports** -- naming both ``--coordination <file>`` and
  ``OTTO_CHAT_COORDINATION_GIT`` is refused ("never both"), the exit fails and
  nothing is written on either transport;
* **parent/child ref collision** -- ``refs/otto/coordination`` (a file) and
  ``refs/otto/coordination/document`` (its child) cannot coexist: the collision is
  proved read-only before any write, and the real CLI refuses rather than writing;
* **shared-ref interoperability with ``quick_chat_open`` B2** -- the coordination
  document and the creation intent (``quick_chat_open.json``) coexist on the one
  ref, and a duplicate first send recovers to exactly one logical request (one
  issue, one seat), never a second POST;
* **owner takeover over the same ref** -- ``otto chat take-over`` fences the live
  coordinator seat in one compare-and-swap, reads the successor and the fenced
  predecessor back through a fresh ``GitCoordinationRef`` reader, and a terminal
  acting on the generation it read before the takeover is refused.

HC-4c.2 closes the two gaps the families above left open, both through the same
real entry point:

* **two hosts *simultaneously* inside the one compare-and-swap window** -- both
  hosts read generation 0 and reach the atomic step together, and Git itself admits
  exactly one winner: the loser is refused by the push, writes nothing, is fenced
  at the generation it read, and cannot displace the live holder even at the live
  generation;
* **recovery with empty local state** -- a *fresh process* whose working directory
  is empty (no coordination file, no cache, no cursor) rebuilds the coordinator
  seat, its generation and its predecessor from the one ref alone and carries the
  sibling sub-documents it never touched;
* **no second CAS implementation** -- the production authority is P4-2a's adapter
  over the one shared leaf :class:`otto.core.git_cas.GitTreeCas`, the same class
  the WR-2 document beside it is moved by, with no dual writable fallback.

Every remote read is a real ``git ls-remote``/``fetch``/``push`` against a
disposable local bare repository: no network, no credential and no GitHub call.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto.bootstrap import chat as chat_bootstrap  # noqa: E402
from otto.cli import main  # noqa: E402
from otto.coordination import (  # noqa: E402
    CoordinationConflict,
    CoordinationDocument,
    CoordinationRefused,
    CoordinationStore,
)
from otto.core.git_cas import GitTreeCas  # noqa: E402
from otto.exits import FAILURE, OK  # noqa: E402
from otto.runtime import github_authority  # noqa: E402
from otto.runtime.github_authority import (  # noqa: E402
    COORDINATOR,
    GIT_DOCUMENT_REF,
    GIT_RUNTIME_BLOB,
    GitCoordinationRef,
    GitHubBackedAuthority,
    lease_key,
)
from otto.runtime.quick_chat_open import (  # noqa: E402
    OPEN_BLOB,
    OPENED,
    RECOVERED,
    OpenIntentStore,
    OpenRequest,
    open_chat,
    open_intent_ref,
)

REPO = "peteromallet/otto-hub"
REPO_ID = 100200300
OWNER = "peteromallet"
OWNER_ID = 4242
RUN = "quick-chat-run"
ISSUE = 11

#: The CLI reads ``OTTO_CHAT_*`` as argparse/env defaults; the harness clears every
#: one of them so a test's environment is exactly what it names and nothing leaks in.
CHAT_ENV = ("OTTO_CHAT_COORDINATION_GIT", "OTTO_CHAT_COORDINATION", "OTTO_CHAT_ROUTES",
            "OTTO_CHAT_COMMENTS", "OTTO_CHAT_CURSOR", "OTTO_OWNER_ID")

IDENTITY = {
    "GIT_AUTHOR_NAME": "CLI Git CAS Test",
    "GIT_AUTHOR_EMAIL": "cli-cas@example.test",
    "GIT_COMMITTER_NAME": "CLI Git CAS Test",
    "GIT_COMMITTER_EMAIL": "cli-cas@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def route_row(issue, *, role="quick-chat", session=None, board=None, allowlist=(OWNER,),
              binding_id=None, repo_id=REPO_ID):
    # The route schema's ``session`` and ``trusted`` keys are set literally below; the
    # local names stay clear of CodeQL's sensitive-name heuristic
    # (``py/clear-text-storage-sensitive-data`` reads a name containing ``trusted`` or
    # ``secret`` as a secret flowing into this serialised fixture).
    return {"role": role, "run": RUN,
            "binding_id": binding_id or f"chat:{repo_id}/{issue}", "generation": 1,
            "session": session or f"quick-chat-{issue}", "board": board or f"{REPO}#{issue}",
            "trusted": list(allowlist), "repo_id": repo_id}


def routes_projection(*rows):
    return {"version": 1, "routes": list(rows)}


@contextmanager
def chat_env(**values):
    """Run with exactly the ``OTTO_CHAT_*`` environment named, and nothing ambient."""
    saved = {name: os.environ.pop(name, None) for name in CHAT_ENV}
    try:
        for name, value in values.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = str(value)
        yield
    finally:
        for name in CHAT_ENV:
            os.environ.pop(name, None)
        for name, value in saved.items():
            if value is not None:
                os.environ[name] = value


class _Issues:
    """One in-memory GitHub, shared by every host exactly as the real one is."""

    def __init__(self) -> None:
        self.issues: list[dict] = []
        self.attempts: list[dict] = []
        self._next = 100

    def create_issue(self, *, repository: str, title: str, body: str) -> dict:
        self._next += 1
        record = {"number": self._next, "repo_id": REPO_ID, "author_id": OWNER_ID,
                  "title": title, "body": body}
        self.attempts.append(record)
        self.issues.append(record)
        return record

    def list_issues(self, *, repository: str):
        return [dict(row) for row in self.issues]


class CliGitCasTestCase(unittest.TestCase):
    """A disposable local bare repository, driven through the real ``otto chat`` CLI."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.remote = self.dir / "remote.git"
        self._git("init", "--bare", "--quiet", str(self.remote), cwd=self.dir)
        self.routes = self.dir / "routes.json"
        self.routes.write_text(json.dumps(routes_projection(route_row(ISSUE))),
                               encoding="utf-8")

    def _git(self, *args: str, check: bool = True,
             cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=cwd or self.remote, text=True, input="",
                              capture_output=True, check=check,
                              env={**os.environ, **IDENTITY})

    def refs(self) -> list[str]:
        store = CoordinationStore(str(self.remote))
        self.addCleanup(store.close)
        return store.list_refs()

    def ref_sha(self, ref: str = GIT_DOCUMENT_REF) -> str | None:
        """The one ref's sha as the remote advertises it: the compare-and-swap token."""
        store = CoordinationStore(str(self.remote), ref=ref)
        self.addCleanup(store.close)
        return store.read_raw()[0]

    def publish_ref(self, ref: str, payload: str = "{}") -> str:
        """Write one real commit straight onto ``ref``, the way a real writer writes it.

        The ref name is written from the bare remote's own object database, so the
        side of a parent/child pair a store under test must never create is
        reachable; Git itself refuses whichever of the pair is written second.
        """
        scratch = self.dir / "payload.json"
        scratch.write_text(payload)
        oid = self._git("hash-object", "-w", str(scratch)).stdout.strip()
        tree = subprocess.run(["git", "mktree"], cwd=self.remote,
                              input=f"100644 blob {oid}\tdocument.json\n", text=True,
                              capture_output=True, check=True,
                              env={**os.environ, **IDENTITY}).stdout.strip()
        commit = self._git("commit-tree", tree, "-m", f"payload {ref}").stdout.strip()
        self._git("update-ref", ref, commit)
        return commit

    def invoke(self, argv: list[str], *, env: dict | None = None):
        """Drive the real entry point and return ``(status, stdout, stderr)``."""
        stdout, stderr = io.StringIO(), io.StringIO()
        with chat_env(**(env or {})), redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(argv)
            except SystemExit as exc:  # argparse refusal: a status, never a passing test
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

    def chat(self, verb: str, *extra: str, **env):
        """The argv for one ``otto chat`` verb, with the thread's own routes file."""
        return ["chat", verb, "--repo-id", str(REPO_ID), "--issue", str(ISSUE),
                "--routes", str(self.routes), *extra]

    def request(self, **overrides) -> OpenRequest:
        fields = dict(repository=REPO, repo_id=REPO_ID, owner_id=OWNER_ID,
                      request_key="req-1", title="A chat about the plan",
                      body="please look at the plan", run=RUN, session=f"quick-chat-{ISSUE}",
                      holder="hub-app", trusted=(OWNER,))
        fields.update(overrides)
        return OpenRequest(**fields)

    def authority(self, **kwargs) -> GitHubBackedAuthority:
        ref = GitCoordinationRef(str(self.remote))
        self.addCleanup(ref.close)
        return GitHubBackedAuthority(ref, **kwargs)


# --------------------------------------------------------------------------- #
# 1. Two empty hosts: a stale generation is refused, not a race.
# --------------------------------------------------------------------------- #
class TwoHostExclusionTests(CliGitCasTestCase):
    """Two empty hosts on one ref, proving a **stale-generation** refusal.

    The two ``attach`` calls below are **sequential**, never simultaneous: host B
    reads generation 0, host A commits it, and B's conditional write is then
    refused because the ref moved under it -- a stale generation never displaces
    its successor.  No separate case here establishes simultaneous contention.
    """

    def test_a_second_host_on_a_stale_generation_is_refused_and_writes_nothing(self):
        # Both are empty terminals for the same thread: neither holds local state,
        # each makes its own disposable mirror, and only the bare remote is shared.
        first_status, _out, first_err = self.invoke(
            self.chat("attach", "--holder", "terminal-a", "--expected-generation", "0"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(first_status, OK, first_err)

        # The second host read generation 0 too; the ref moved under it, so its
        # conditional write is refused rather than displacing the winner.
        second_status, _out2, second_err = self.invoke(
            self.chat("attach", "--holder", "terminal-b", "--expected-generation", "0"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(second_status, FAILURE)
        self.assertIn("generation", second_err)
        self.assertIn("stale", second_err)

        # The shared ref shows one seat, and the loser wrote nothing.
        key = lease_key(REPO_ID, ISSUE)
        authority = self.authority()
        lease = authority.current(key, scope=COORDINATOR)
        self.assertEqual((lease.holder, lease.generation), ("terminal-a", 1))
        self.assertEqual(authority.generation(key, scope=COORDINATOR), 1)
        self.assertEqual(self.refs(), [GIT_DOCUMENT_REF])


# --------------------------------------------------------------------------- #
# 2. Mutual exclusion of transports.
# --------------------------------------------------------------------------- #
class TransportSwitchTests(CliGitCasTestCase):
    def test_naming_both_transports_is_refused_and_writes_nothing(self):
        coordination = self.dir / "document.json"
        status, _out, err = self.invoke(
            self.chat("start", "--holder", "hub-app", "--coordination", str(coordination)),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(status, FAILURE)
        self.assertIn("never both", err)
        # Nothing is written on either transport: no local file, no ref.
        self.assertFalse(coordination.exists())
        self.assertEqual(self.refs(), [])


# --------------------------------------------------------------------------- #
# 3. Parent/child ref collision, proved read-only before any write.
# --------------------------------------------------------------------------- #
class RefCollisionTests(CliGitCasTestCase):
    def test_a_parent_child_ref_collision_is_refused_read_only(self):
        self.publish_ref("refs/otto/coordination", '{"parent": true}')

        # The read-only guard (the same one P4-2a names) detects the collision and
        # writes nothing: the bare parent is still the only ref afterwards.
        guard = CoordinationStore(str(self.remote))
        self.addCleanup(guard.close)
        with self.assertRaises(CoordinationRefused) as caught:
            guard.assert_namespace_free(GIT_DOCUMENT_REF)
        message = str(caught.exception)
        self.assertIn("refs/otto/coordination", message)
        self.assertIn(GIT_DOCUMENT_REF, message)
        self.assertIn("cannot coexist", message)
        self.assertEqual(self.refs(), ["refs/otto/coordination"])

        # The real entry point refuses too -- its push cannot create the child of a
        # ref that is a file -- and the colliding parent is still the only ref.
        status, _out, err = self.invoke(
            self.chat("attach", "--holder", "terminal-a"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(status, FAILURE)
        self.assertIn("nothing was written", err)
        self.assertEqual(self.refs(), ["refs/otto/coordination"])


# --------------------------------------------------------------------------- #
# 4. One ref carries the coordination document and the creation intent.
# --------------------------------------------------------------------------- #
class SharedRefInteropTests(CliGitCasTestCase):
    def test_one_ref_carries_both_sub_documents_and_a_duplicate_send_recovers(self):
        # The terminal writes the coordination document at the shared ref ...
        status, _out, err = self.invoke(
            self.chat("start", "--holder", "hub-app"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(status, OK, err)

        # ... and the recoverable first-send protocol writes its own named
        # sub-document at the *same* ref, over the same transport.
        github = _Issues()
        intents = OpenIntentStore(open_intent_ref(str(self.remote)))
        self.addCleanup(intents.ref.close)
        opened = open_chat(self.request(), issues=github, intents=intents,
                           authority=self.authority(clock=lambda: 1000.0))
        self.assertEqual((opened.status, opened.generation), (OPENED, 1))
        self.assertEqual(len(github.attempts), 1)

        reader = GitCoordinationRef(str(self.remote))
        self.addCleanup(reader.close)
        _sha, blobs = reader.read_tree()
        self.assertEqual(sorted(blobs), sorted([OPEN_BLOB, "runtime.json"]))

        # A duplicate first send (a second terminal with empty local state) recovers
        # to exactly one logical request: the same issue, never a second POST.
        restarted = OpenIntentStore(open_intent_ref(str(self.remote)))
        self.addCleanup(restarted.ref.close)
        again = open_chat(self.request(), issues=github, intents=restarted,
                          authority=self.authority(clock=lambda: 1000.0))
        self.assertEqual(again.status, RECOVERED)
        self.assertEqual(again.issue, opened.issue)
        self.assertEqual(len(github.attempts), 1)
        # The coordination document the terminal wrote is still on the ref, intact.
        _sha2, blobs2 = reader.read_tree()
        self.assertEqual(sorted(blobs2), sorted([OPEN_BLOB, "runtime.json"]))


# --------------------------------------------------------------------------- #
# 5. Owner takeover over the same bare Git ref.
# --------------------------------------------------------------------------- #
class TakeOverOverBareGitTests(CliGitCasTestCase):
    def test_take_over_moves_the_seat_and_a_stale_generation_is_refused(self):
        # terminal-a takes the coordinator seat at generation 0 -> 1.
        first_status, _out, first_err = self.invoke(
            self.chat("attach", "--holder", "terminal-a", "--expected-generation", "0"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(first_status, OK, first_err)

        # The owner's phone fences that live seat in one compare-and-swap: the seat
        # moves to terminal-b at generation 2 and the fenced holder is recorded.
        status, out, err = self.invoke(
            self.chat("take-over", "--holder", "terminal-b",
                      "--expected-generation", "1", "--json"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(status, OK, err)
        payload = json.loads(out)
        self.assertEqual((payload["seat"], payload["holder"], payload["generation"]),
                         ("coordinator", "terminal-b", 2))
        self.assertEqual(payload["predecessor"], "terminal-a")

        # A fresh reader -- no local state, the bare remote opened anew -- sees
        # exactly one coordinator seat: terminal-b at generation 2, predecessor
        # terminal-a.
        key = lease_key(REPO_ID, ISSUE)
        successor = self.authority()
        seat = successor.current(key, scope=COORDINATOR)
        self.assertEqual((seat.holder, seat.generation, seat.predecessor),
                         ("terminal-b", 2, "terminal-a"))

        # A terminal acting on the generation it read *before* the takeover (1) is
        # fenced: its conditional write is refused and the successor keeps the seat.
        stale_status, _stale_out, stale_err = self.invoke(
            self.chat("take-over", "--holder", "terminal-c", "--expected-generation", "1"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(stale_status, FAILURE)
        self.assertIn("generation", stale_err)
        self.assertIn("stale", stale_err)

        held = self.authority()
        held_seat = held.current(key, scope=COORDINATOR)
        self.assertEqual((held_seat.holder, held_seat.generation), ("terminal-b", 2))
        self.assertEqual(self.refs(), [GIT_DOCUMENT_REF])


# --------------------------------------------------------------------------- #
# 6. HC-4c.2 -- two independent hosts *simultaneously* inside the one CAS window.
# --------------------------------------------------------------------------- #
class SimultaneousContentionTests(CliGitCasTestCase):
    """Two hosts in the same compare-and-swap window: exactly one wins the seat.

    ``TwoHostExclusionTests`` is deliberately *sequential*: host B reads after host
    A has committed, so its refusal is the generation check. The clause HC-4c.2
    owes is the other interleaving -- both hosts read generation 0 and are inside
    the atomic step at the same instant -- and it is proved here through the real
    entry point ``otto.cli.main(["chat", "attach", ...])`` over the bare remote.

    The rendezvous is harness, never a second transport: it wraps the production
    ``GitCoordinationRef.fetch`` and holds each host at the instant it has read the
    ref and before it has written, so the two hosts are provably in the window
    together rather than merely likely to be. Nothing else is replaced -- both hosts
    run the production read, the production document build and the production
    ``git push --force-with-lease``, and Git itself decides the winner.
    """

    def test_two_hosts_inside_one_cas_window_admit_exactly_one_winner(self):
        barrier = threading.Barrier(2, timeout=30)

        class _RendezvousRef(GitCoordinationRef):
            """The production transport, held exactly once at the read side of the CAS."""

            def __init__(self, remote, **kwargs):
                super().__init__(remote, **kwargs)
                self._synced = False

            def fetch(self):
                read = super().fetch()
                if not self._synced:
                    self._synced = True
                    barrier.wait()
                return read

        statuses: dict[str, int] = {}

        def host(holder: str) -> None:
            statuses[holder] = main(self.chat(
                "attach", "--holder", holder, "--expected-generation", "0"))

        stdout, stderr = io.StringIO(), io.StringIO()
        with chat_env(OTTO_CHAT_COORDINATION_GIT=str(self.remote)), \
                redirect_stdout(stdout), redirect_stderr(stderr), \
                mock.patch.object(github_authority, "GitCoordinationRef", _RendezvousRef):
            threads = [threading.Thread(target=host, args=(holder,), name=holder)
                       for holder in ("terminal-a", "terminal-b")]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
        hung = [thread.name for thread in threads if thread.is_alive()]
        self.assertEqual(hung, [], "a contending host never finished")
        self.assertEqual(sorted(statuses.values()), [OK, FAILURE],
                         f"{statuses} / {stderr.getvalue()}")
        winner = next(holder for holder, status in statuses.items() if status == OK)
        loser = next(holder for holder, status in statuses.items() if status != OK)
        # The loser was refused by the *push*, which is reachable only if its read
        # preceded the winner's write: the two truly contended inside one window.
        self.assertIn("moved under this writer", stderr.getvalue())
        self.assertIn("nothing was written", stderr.getvalue())

        # One seat, at generation 1, held by the winner.
        key = lease_key(REPO_ID, ISSUE)
        authority = self.authority()
        seat = authority.current(key, scope=COORDINATOR)
        self.assertEqual((seat.holder, seat.generation), (winner, 1))
        self.assertEqual(authority.generation(key, scope=COORDINATOR), 1)
        self.assertEqual(self.refs(), [GIT_DOCUMENT_REF])

        # The loser wrote nothing: the document names the winner's lease and no
        # other, and never names the loser at all.
        reader = GitCoordinationRef(str(self.remote))
        self.addCleanup(reader.close)
        _sha, blobs = reader.read_tree()
        document = json.loads(blobs[GIT_RUNTIME_BLOB].decode("utf-8"))
        self.assertEqual([lease["holder"] for lease in document["leases"]], [winner])
        self.assertNotIn(loser, json.dumps(document))

        # The loser is fenced: the generation it read is spent ...
        before = self.ref_sha()
        stale_status, _out, stale_err = self.invoke(
            self.chat("attach", "--holder", loser, "--expected-generation", "0"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(stale_status, FAILURE)
        self.assertIn("stale", stale_err)
        # ... and even the live generation does not yield the seat: only an
        # explicit, fenced takeover may displace a live holder.
        live_status, _out2, live_err = self.invoke(
            self.chat("attach", "--holder", loser, "--expected-generation", "1"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(live_status, FAILURE)
        self.assertIn("displacing it needs an explicit, fenced takeover", live_err)
        self.assertEqual(self.ref_sha(), before)


# --------------------------------------------------------------------------- #
# 7. HC-4c.2 -- recovery with empty local state, from the ref alone.
# --------------------------------------------------------------------------- #
class EmptyLocalStateRecoveryTests(CliGitCasTestCase):
    """A host with **no local state at all** rebuilds the seat from the ref alone.

    ``SharedRefInteropTests`` showed recovery of the creation-intent sub-document
    only. What HC-4c.2 owes is the coordination document itself, through the
    production entry point: a *fresh process* whose working directory is empty --
    no ``--coordination`` file, no cache, no cursor -- reads the seat, its
    generation and its predecessor from the one ref, fences it in one
    compare-and-swap, and carries the sibling sub-document it never touched.
    """

    def test_a_fresh_process_rebuilds_the_seat_and_its_siblings_from_the_ref(self):
        # The one ref already carries the WR-2 document, written by the other
        # transport -- the sibling a rebuild must not drop ...
        store = CoordinationStore(str(self.remote), ref=GIT_DOCUMENT_REF)
        self.addCleanup(store.close)
        store.record_delivery("delivery-1", now=1000.0)

        # ... and the terminal takes the coordinator seat beside it through the real
        # CLI, over the durable Git transport.
        status, _out, err = self.invoke(
            self.chat("attach", "--holder", "terminal-a", "--expected-generation", "0"),
            env={"OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        self.assertEqual(status, OK, err)
        reader = GitCoordinationRef(str(self.remote))
        self.addCleanup(reader.close)
        self.assertEqual(sorted(reader.read_tree()[1]), sorted([store.blob, GIT_RUNTIME_BLOB]))

        # A fresh process, in an empty directory it does not share with the first
        # host: nothing but the Git remote is carried over.
        scratch = self.dir / "scratch"
        scratch.mkdir()
        env = {name: value for name, value in os.environ.items() if name not in CHAT_ENV}
        env.update(IDENTITY)
        env.update({"PYTHONPATH": str(ROOT), "OTTO_CHAT_COORDINATION_GIT": str(self.remote)})
        result = subprocess.run(
            [sys.executable, "-m", "otto",
             *self.chat("take-over", "--holder", "terminal-b",
                        "--expected-generation", "1", "--json")],
            check=False, cwd=scratch, text=True, input="", capture_output=True, env=env)
        self.assertEqual(result.returncode, OK, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual((payload["seat"], payload["holder"], payload["generation"],
                          payload["predecessor"]),
                         ("coordinator", "terminal-b", 2, "terminal-a"))

        # Nothing local was written: the fresh host's own directory is still empty.
        self.assertEqual(list(scratch.iterdir()), [])
        # The rebuild carried every sub-document on the ref: the seat moved, and the
        # WR-2 document this host never touched is still there, intact.
        self.assertEqual(store.read().receipts, ("delivery-1",))
        self.assertEqual(sorted(reader.read_tree()[1]), sorted([store.blob, GIT_RUNTIME_BLOB]))
        self.assertEqual(self.refs(), [GIT_DOCUMENT_REF])
        # And the seat it built is exactly the one the ref holds, read back cold.
        seat = self.authority().current(lease_key(REPO_ID, ISSUE), scope=COORDINATOR)
        self.assertEqual((seat.holder, seat.generation, seat.predecessor),
                         ("terminal-b", 2, "terminal-a"))


# --------------------------------------------------------------------------- #
# 8. HC-4c.2 -- exactly one CAS: the adapter is P4-2a's and there is no fallback.
# --------------------------------------------------------------------------- #
class SingleCasLeafTests(CliGitCasTestCase):
    """The chat authority is P4-2a's adapter over the one shared CAS leaf.

    HC-4c.2 must not implement its own ``GitHubCoordinationRef``. What is asserted
    here is the identity of the production wiring's atomic step -- the shared
    dependency-free leaf :class:`otto.core.git_cas.GitTreeCas`, the *same* class the
    WR-2 document beside it is moved by -- that the one code-level spelling of the
    conditional push lives in that leaf, and that naming both transports is refused
    outright rather than resolved into a writable fallback.
    """

    def test_the_chat_authority_is_p4_2a_adapter_over_the_one_cas_leaf(self):
        with chat_env(OTTO_CHAT_COORDINATION_GIT=str(self.remote)):
            authority = chat_bootstrap._chat_authority(SimpleNamespace(coordination=None))
        self.addCleanup(authority.ref.close)
        self.assertIs(type(authority.ref), GitCoordinationRef)
        self.assertIs(type(authority.ref._cas), GitTreeCas)
        self.assertEqual(GitTreeCas.__module__, "otto.core.git_cas")
        # The writer of the *sibling* document at the one ref holds the same leaf
        # class, so the two documents cannot drift onto two compare-and-swaps.
        store = CoordinationStore(str(self.remote), ref=GIT_DOCUMENT_REF)
        self.addCleanup(store.close)
        self.assertIs(type(store._cas), GitTreeCas)
        # No second CAS on this path: the one code-level spelling of the atomic step
        # is the leaf's, and each transport only reaches it.
        for name in ("otto/coordination.py", "otto/core/git_cas.py",
                     "otto/runtime/github_authority.py", "otto/runtime/quick_chat_open.py",
                     "otto/bootstrap/chat.py"):
            source = (ROOT / name).read_text(encoding="utf-8")
            if name.endswith("core/git_cas.py"):
                self.assertIn('"--force-with-lease={ref}:', source)
                continue
            self.assertNotIn('"--force-with-lease=', source)
            self.assertNotIn("def write_tree", source)
        # A dual writable fallback would be a second transport on the authority:
        # naming both is refused, and nothing is written on either.
        with chat_env(OTTO_CHAT_COORDINATION_GIT=str(self.remote)), \
                self.assertRaises(ValueError) as caught:
            chat_bootstrap._chat_authority(
                SimpleNamespace(coordination=self.dir / "document.json"))
        self.assertIn("never both", str(caught.exception))
        self.assertFalse((self.dir / "document.json").exists())
        self.assertEqual(self.refs(), [])

    def test_one_lease_moves_both_documents_at_the_one_ref(self):
        store = CoordinationStore(str(self.remote), ref=GIT_DOCUMENT_REF)
        self.addCleanup(store.close)
        store.record_delivery("delivery-1", now=1.0)
        etag = store.read_raw()[0]          # the token a WR-2 writer based its write on

        # The runtime transport writes the *other* document at the same ref ...
        authority = self.authority()
        authority.record_ask(REPO, ISSUE, 101, now=2.0)

        # ... which spends the WR-2 writer's token: its conditional write is refused
        # by the one lease, and neither document is disturbed.
        document = CoordinationDocument(receipts=("delivery-2",))
        with self.assertRaises(CoordinationConflict):
            store.write_raw({store.blob: json.dumps(document.to_dict()).encode("utf-8")},
                            expected=etag)
        self.assertEqual(store.read().receipts, ("delivery-1",))
        self.assertEqual([a["comment_id"] for a in self.authority().snapshot().asks], [101])


if __name__ == "__main__":
    unittest.main()
