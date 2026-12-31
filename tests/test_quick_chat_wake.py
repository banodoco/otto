"""Focused proof for HC-4b.3 -- per-thread Quick-chat binding, archive/reopen fence
and idle stop (``otto/runtime/quick_chat.py``).

What is asserted here, in the order the card names it:

* **binding by identity** -- a thread resolves its ``WakeRoute`` by the immutable
  ``(repo_id, issue_number)`` pair; zero or two matches refuse, and a repository
  renamed under a live thread keeps the same thread;
* **two same-title threads** -- distinct issue numbers are distinct threads, and a
  coordination lease on one never governs the other;
* **duplicate delivery** -- a redelivered send mints one appointment and one job;
* **bot echo** -- the app's own login never wakes a worker;
* **concurrent sends** -- a second send while a job runs is queued on it, never a
  second holder;
* **closed board** -- a closed (or unreadable) thread refuses a launch;
* **late answer** -- an answer after closure is held, and published once open;
* **idle stop / resume** -- the idle stop checkpoints redacted progress, releases
  the lease and stops the worker, and the resume decision is a *native resume* only
  on a trusted exact handoff with compatible state and a stopped predecessor, and a
  *visibly labelled fresh reconstruction* from verified GitHub history otherwise.

Every test is offline: the reader, the state source, the authority and the stop are
injected, so no token, socket or account is touched.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto import wake  # noqa: E402
from otto.packs.boards import boards
from otto.hosts.worker_checkpoint import REDACTED, Assignment, CheckpointStore, Redactor  # noqa: E402
from otto.runtime import launch as launch_runtime  # noqa: E402
from otto.runtime.github_authority import VERSION, GitHubBackedAuthority  # noqa: E402
from otto.runtime.quick_chat import (  # noqa: E402
    FRESH_LABEL,
    RESUME_FRESH,
    RESUME_NATIVE,
    THREAD_CLOSED,
    THREAD_OPEN,
    THREAD_UNKNOWN,
    QuickChatFence,
    QuickChatRefused,
    QuickChatWake,
    general_purpose_renderer,
    idle_stop,
    plan_resume,
    render_general_purpose_brief,
    resolve_binding,
)

RUN = "quick-chat-run"
REPO = "peteromallet/otto-hub"
REPO_ID = 100200300
OWNER = "peteromallet"


def route_row(issue, *, role="quick-chat", session=None, board=None, trusted=(OWNER,),
              binding_id=None, repo_id=REPO_ID):
    return {"role": role, "run": RUN,
            "binding_id": binding_id or f"chat:{REPO_ID}/{issue}", "generation": 1,
            "session": session or f"quick-chat-{issue}", "board": board or f"{REPO}#{issue}",
            "trusted": list(trusted), "repo_id": repo_id}


def routes_projection(*rows):
    return {"version": 1, "routes": list(rows)}


def board_message(message_id="req-1", *, run=RUN, to_role="quick-chat",
                  to_session="quick-chat-11", from_role=OWNER, body="hello there"):
    return boards.format_message(boards.BoardMessage(
        run=run, message_id=message_id, from_role=from_role, to_role=to_role,
        message_type="REQUEST", reply_to=None, body=body,
        from_session="owner-mac", to_session=to_session))


def comment(comment_id=7, *, author=OWNER, logical_id="req-1", digest="d" * 64,
            to_session="quick-chat-11", body="hello there"):
    text = board_message(message_id=logical_id, to_session=to_session, body=body,
                         from_role=author)
    message = boards.parse_message(text)
    return boards.ClassifiedComment(comment_id, 11, author, None, boards.ACTIONABLE,
                                    "REQUEST addressed to this recipient", digest, body,
                                    message)


class FakeJobs:
    def __init__(self, running=None, default_state=wake.JOB_ABSENT):
        self.running = running
        self.default_state = default_state

    def running_job(self, route):
        return self.running

    def job_state(self, job_id):
        return self.default_state


class _JobsByRoute:
    """A job observer that answers per thread identity, never one run-level row."""

    def __init__(self, running):
        self.running = dict(running)

    def running_job(self, route):
        return self.running.get(route.session)

    def job_state(self, job_id):
        return wake.JOB_RUNNING


class FakeBackend:
    def __init__(self):
        self.real = launch_runtime.AwsEc2Backend({"instance_id": "i-0123456789abcdef0"})
        self.submitted = []

    def job_id(self, request):
        return self.real.job_id(request)

    def deliver(self, request):
        self.submitted.append(request)
        return launch_runtime.DeliveryOutcome(
            "aws-ec2", "delivered", detail="one bounded fleet job",
            identity={"job_id": self.job_id(request)})


class _Ref:
    """An in-memory coordination ref with compare-and-swap semantics."""

    def __init__(self, text=""):
        self.text = text
        self.etag = "e0"
        self._n = 0

    def fetch(self):
        return self.text, self.etag

    def push(self, text, *, expected_etag):
        from otto.runtime.store import StoreConflict
        if expected_etag != self.etag:
            raise StoreConflict(f"etag moved from {expected_etag!r} to {self.etag!r}")
        self._n += 1
        self.text = text
        self.etag = f"e{self._n}"
        return self.etag


def empty_document():
    return json.dumps({"version": VERSION, "leases": [], "asks": [], "resolutions": []})


def binding(issue=11, **overrides):
    return resolve_binding(routes_projection(route_row(issue, **overrides)),
                           repo_id=REPO_ID, issue=issue)


def wake_for(tmp, bound, *, fence_state=THREAD_OPEN, jobs=None, backend=None,
             bot_logins=(), stop=None):
    adapter = wake.LaunchOnWake(
        route=bound.route, workspace=tmp, renderer=general_purpose_renderer(),
        jobs=FakeJobs() if jobs is None else jobs, backend=backend or FakeBackend(),
        state_dir=Path(tmp) / "launch")
    fence = QuickChatFence(lambda thread: fence_state)
    return QuickChatWake(bound, adapter=adapter, fence=fence, bot_logins=bot_logins,
                         stop=stop)


# --------------------------------------------------------------------------- #
# binding by identity
# --------------------------------------------------------------------------- #
class BindingTests(unittest.TestCase):
    def test_a_thread_resolves_its_route_by_immutable_identity(self):
        bound = binding(11)
        self.assertEqual((bound.thread.repo_id, bound.thread.issue), (REPO_ID, 11))
        self.assertEqual(bound.identity, f"repo:{REPO_ID}#issue:11")
        self.assertEqual(bound.route.board, f"{REPO}#11")

    def test_zero_or_two_matches_refuse_rather_than_guess(self):
        with self.assertRaises(QuickChatRefused):
            resolve_binding(routes_projection(route_row(12)), repo_id=REPO_ID, issue=11)
        with self.assertRaises(QuickChatRefused):
            resolve_binding(routes_projection(route_row(11), route_row(11, binding_id="x")),
                            repo_id=REPO_ID, issue=11)

    def test_a_repository_rename_keeps_the_same_thread(self):
        before = resolve_binding(routes_projection(route_row(11)), repo_id=REPO_ID,
                                 issue=11, repository="old/name")
        after = resolve_binding(
            routes_projection(route_row(11, board=f"new/name#11")), repo_id=REPO_ID,
            issue=11, repository="new/name")
        self.assertTrue(before.same_thread(after))
        self.assertEqual(before.identity, after.identity)


class TwoSameTitleThreadsTests(unittest.TestCase):
    def test_two_same_title_threads_are_distinct_and_share_no_lease(self):
        projection = routes_projection(
            route_row(11, role="quick-chat", session="quick-chat-11"),
            route_row(12, role="quick-chat", session="quick-chat-12"))
        first = resolve_binding(projection, repo_id=REPO_ID, issue=11)
        second = resolve_binding(projection, repo_id=REPO_ID, issue=12)
        self.assertFalse(first.same_thread(second))
        # A lease taken on one thread never governs the other: identity is the key.
        authority = GitHubBackedAuthority(_Ref(empty_document()), clock=lambda: 1000.0)
        authority.claim(first.identity, "worker-a", "op-1", expected_generation=0)
        self.assertEqual(authority.generation(first.identity), 1)
        self.assertEqual(authority.generation(second.identity), 0)

    def test_two_same_title_threads_never_share_one_job(self):
        # One run hosts both threads; the live holder each one queues on must be
        # *its own*, keyed by thread identity, never the sibling's job.
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            projection = routes_projection(
                route_row(11, role="quick-chat", session="quick-chat-11"),
                route_row(12, role="quick-chat", session="quick-chat-12"))
            first = resolve_binding(projection, repo_id=REPO_ID, issue=11)
            second = resolve_binding(projection, repo_id=REPO_ID, issue=12)
            jobs = _JobsByRoute({"quick-chat-11": "job-11", "quick-chat-12": "job-12"})
            backend = FakeBackend()
            queued_first = wake_for(one, first, jobs=jobs,
                                    backend=backend).deliver_one(
                comment(logical_id="req-11", to_session="quick-chat-11"))
            queued_second = wake_for(two, second, jobs=jobs,
                                     backend=backend).deliver_one(
                comment(logical_id="req-12", to_session="quick-chat-12"))
            self.assertEqual((queued_first.status, queued_first.receipt),
                             ("queued", "job-11"))
            self.assertEqual((queued_second.status, queued_second.receipt),
                             ("queued", "job-12"))
            self.assertEqual(backend.submitted, [])


# --------------------------------------------------------------------------- #
# duplicate delivery, bot echo, concurrent sends
# --------------------------------------------------------------------------- #
class DeliveryTests(unittest.TestCase):
    def test_a_duplicate_delivery_launches_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            thread = wake_for(temporary, bound, jobs=FakeJobs(default_state=wake.JOB_RUNNING),
                              backend=backend)
            first = thread.deliver_one(comment())
            second = thread.deliver_one(comment())
            self.assertEqual(first.status, "woken")
            self.assertEqual(first.receipt, second.receipt)
            self.assertEqual(len(backend.submitted), 1)

    def test_a_bot_echo_never_wakes_a_worker(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            thread = wake_for(temporary, bound, backend=backend,
                              bot_logins={"hub-app[bot]"})
            outcome = thread.deliver_one(comment(author="hub-app[bot]"))
            self.assertEqual(outcome.status, "refused")
            self.assertIn("bot echo", outcome.reason)
            self.assertEqual(backend.submitted, [])

    def test_concurrent_sends_launch_one_holder_and_queue_the_second(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            thread = wake_for(temporary, bound, backend=backend,
                              jobs=FakeJobs(running="job-77"))
            queued = thread.deliver_one(comment(logical_id="req-2"))
            self.assertEqual((queued.status, queued.receipt), ("queued", "job-77"))
            self.assertEqual(backend.submitted, [])


    def test_a_post_with_no_witness_is_stamped_with_the_threads_interrupt(self):
        # The shared wake path reads the post's own ``@line``/``@interrupt``
        # witness (CL-2). A Quick-chat post is written straight to its issue and
        # carries none, so the poll owns the decision and admits the launch.
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            thread = wake_for(temporary, bound, backend=backend)
            outcome = thread.deliver_one(comment())
            self.assertEqual(outcome.status, "woken")
            self.assertEqual(len(backend.submitted), 1)

    def test_a_post_with_its_own_queue_witness_is_never_woken(self):
        # A post that carries a witness of its own is left exactly as written:
        # an explicit ``queue`` never becomes an interrupt.
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            thread = wake_for(temporary, bound, backend=backend)
            outcome = thread.deliver_one(comment(
                body="@line: release\n@interrupt: queue\nqueued please"))
            self.assertEqual(outcome.status, "queued")
            self.assertEqual(backend.submitted, [])


# --------------------------------------------------------------------------- #
# closed board and late answer
# --------------------------------------------------------------------------- #
class FenceTests(unittest.TestCase):
    def test_a_closed_thread_refuses_a_launch(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            thread = wake_for(temporary, bound, fence_state=THREAD_CLOSED, backend=backend)
            outcome = thread.deliver_one(comment())
            self.assertEqual(outcome.status, "refused")
            self.assertIn("not open", outcome.reason)
            self.assertEqual(backend.submitted, [])

    def test_an_unreadable_state_fails_closed(self):
        def broken(thread):
            raise RuntimeError("GitHub unavailable")
        fence = QuickChatFence(broken)
        self.assertEqual(fence.state(binding(11).thread), THREAD_UNKNOWN)
        self.assertIsNotNone(fence.may_launch(binding(11).thread))

    def test_a_late_answer_is_held_while_closed_and_published_once_open(self):
        state = {"value": THREAD_OPEN}
        fence = QuickChatFence(lambda thread: state["value"])
        thread = QuickChatWake(binding(11), adapter=object(), fence=fence)
        posted = []
        state["value"] = THREAD_CLOSED
        held = thread.publish("the answer", post=posted.append)
        self.assertEqual(held.status, "held")
        self.assertEqual(posted, [])
        state["value"] = THREAD_OPEN
        published = thread.publish("the answer", post=posted.append)
        self.assertEqual(published.status, "published")
        self.assertEqual(posted, ["the answer"])

    def test_draining_a_closed_thread_stops_the_live_worker_and_never_stops_blind(self):
        stopped = []
        fence = QuickChatFence(lambda thread: THREAD_CLOSED)
        thread = QuickChatWake(
            binding(11), adapter=object(), fence=fence,
            stop=lambda job, reason: stopped.append((job, reason)) or {"stopped": True})
        self.assertEqual(thread.drain(running_job=wake.JOB_UNKNOWN).status, "unknown")
        self.assertEqual(stopped, [])
        self.assertEqual(thread.drain(running_job=None).status, "none")
        self.assertEqual(thread.drain(running_job="job-9").status, "stopped")
        self.assertEqual(stopped, [("job-9", "the thread was archived")])
        open_fence = QuickChatFence(lambda thread: THREAD_OPEN)
        opened = QuickChatWake(binding(11), adapter=object(), fence=open_fence,
                               stop=lambda job, reason: {"stopped": True})
        self.assertEqual(opened.drain(running_job="job-9").status, "kept")

    def test_draining_an_unknown_thread_state_never_stops(self):
        stopped = []
        thread = QuickChatWake(
            binding(11), adapter=object(), fence=QuickChatFence(lambda thread: THREAD_UNKNOWN),
            stop=lambda job, reason: stopped.append(job) or {"stopped": True})
        outcome = thread.drain(running_job="job-9")
        self.assertEqual(outcome.status, "unknown")
        self.assertEqual(stopped, [])

    def test_a_bare_truthy_stop_receipt_is_not_a_confirmation(self):
        for receipt in ("ok", True, object(), {"state": "maybe"}, ""):
            with self.subTest(receipt=receipt):
                thread = QuickChatWake(
                    binding(11), adapter=object(),
                    fence=QuickChatFence(lambda thread: THREAD_CLOSED),
                    stop=lambda job, reason, r=receipt: r)
                self.assertEqual(thread.drain(running_job="job-9").status, "unknown")

# --------------------------------------------------------------------------- #
# the durable poll (``watch``) delivers through the thread, not the inner adapter
# --------------------------------------------------------------------------- #
class _ThreadTransport:
    """GitHub-shaped conditional GETs for one Quick-chat thread; no network."""

    def __init__(self, repository, issue, comments):
        self.repository, self.issue = repository, issue
        self.comments = list(comments)
        self.etags, self.requests = {}, []

    def __call__(self, endpoint, etag):
        self.requests.append((endpoint, etag))
        current = self.etags.get(endpoint, '"v1"')
        if etag is not None and etag == current:
            return boards.FetchResult(304, current, None)
        return boards.FetchResult(200, current, self._payload(endpoint))

    def _payload(self, endpoint):
        import re as _re
        if _re.fullmatch(r"/repos/[^/]+/[^/]+/issues/\d+", endpoint):
            return {"number": self.issue, "comments": len(self.comments), "body": "thread"}
        match = _re.fullmatch(
            r"/repos/[^/]+/[^/]+/issues/(\d+)/comments\?per_page=100&page=(\d+)", endpoint)
        if match:
            page = int(match.group(2))
            return [dict(item) for item in self.comments[(page - 1) * 100:page * 100]]
        raise AssertionError(f"unexpected endpoint {endpoint}")


def github_comment(comment_id, *, author=OWNER, logical_id="req-1"):
    """One raw GitHub comment carrying a board message authored by ``author``."""
    return {"id": comment_id, "body": board_message(message_id=logical_id, from_role=author),
            "user": {"login": author}, "html_url": f"https://example.test/c/{comment_id}",
            "created_at": "2026-12-22T08:00:00Z", "updated_at": "2026-12-22T08:00:00Z"}


class WatchPathTests(unittest.TestCase):
    """``watch`` must poll with the thread itself as the delivery adapter.

    ``LaunchOnWake.watch`` polls the board with ``adapter=self`` -- the inner
    adapter -- so a plain delegation would let the inner ``deliver_one`` deliver
    and skip both the bot-echo self-filter and the archive/reopen fence, which
    live on this thread object.  Each case drives the real ``LaunchOnWake.watch``
    over a real ``ConditionalBoardReader``, so the poll path itself is proved.
    """

    def _poll(self, temporary, *, fence_state=THREAD_OPEN, trusted=(OWNER,),
              bot_logins=(), author=OWNER):
        bound = binding(11, trusted=trusted)
        backend = FakeBackend()
        thread = wake_for(temporary, bound, fence_state=fence_state, backend=backend,
                          bot_logins=bot_logins)
        reader = boards.ConditionalBoardReader(
            _ThreadTransport(REPO, 11, [github_comment(1, author=author)]), scope="quick-chat")
        result = thread.watch(reader, Path(temporary) / "watch-state.json")
        return backend, result

    def _entry(self, result):
        return next(e for e in result.state.journal if e.comment_id == 1)

    def test_a_closed_thread_never_launches_from_the_poll(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend, result = self._poll(temporary, fence_state=THREAD_CLOSED)
            self.assertEqual(backend.submitted, [])
            entry = self._entry(result)
            self.assertEqual(entry.state, "refused")
            self.assertIn("not open", entry.reason)

    def test_the_apps_own_login_never_launches_from_the_poll(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend, result = self._poll(temporary, bot_logins={"hub-app[bot]"},
                                         trusted=(OWNER, "hub-app[bot]"), author="hub-app[bot]")
            self.assertEqual(backend.submitted, [])
            entry = self._entry(result)
            self.assertEqual(entry.state, "refused")
            self.assertIn("bot echo", entry.reason)

    def test_an_open_thread_poll_launches_exactly_one_holder(self):
        with tempfile.TemporaryDirectory() as temporary:
            backend, result = self._poll(temporary)
            self.assertEqual(len(backend.submitted), 1)
            self.assertEqual(len(result.batch), 1)
            self.assertEqual(self._entry(result).state, "woken")


# --------------------------------------------------------------------------- #
# HC-4c.4: the wake half of the offline adoption rehearsal
# --------------------------------------------------------------------------- #
class WakeRehearsalTests(unittest.TestCase):
    """The reader/adoption half of HC-4c.4 lives in the #1224 rehearsal
    (``tests/test_github_authority.py``).  What that journey never drove is the
    wake's own recovery: a wake whose outcome is read back settles by the one
    appointment it minted -- never a re-baseline -- and a holder the watcher
    cannot observe never becomes a second daemon.
    """

    def test_a_lost_wake_reconciles_by_its_appointment_and_never_re_baselines(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            jobs = FakeJobs(default_state=wake.JOB_ABSENT)
            thread = wake_for(temporary, bound, jobs=jobs, backend=backend)
            message = comment()
            launched = thread.deliver_one(message)
            self.assertEqual(launched.status, "woken")
            self.assertEqual(len(backend.submitted), 1)

            # Only a worker *claiming* the slot redeems the appointment; the
            # launching side merely mints it.  So drive the redemption a real
            # holder's claim would leave before reading the wake back.
            store = launch_runtime.AppointmentStore(Path(temporary) / "launch")
            appointment_id = thread.adapter.appointment_id(message.logical_id, message.digest)
            store.put(replace(store.get(appointment_id),
                              state=launch_runtime.STATE_REDEEMED,
                              redeemed_at="2026-12-22T08:00:00Z"))

            # The wake is lost from the watcher's view: the job it launched can no
            # longer be observed.  Reconcile settles it by the deterministic job id
            # the appointment mints -- the same wake, never a re-baseline.
            settled = thread.reconcile(message)
            self.assertEqual((settled.status, settled.receipt),
                             ("woken", launched.receipt))
            self.assertEqual(len(backend.submitted), 1)   # never a second daemon

    def test_a_minted_but_unredeemed_appointment_refuses_rather_than_settling(self):
        # Minting is persisted *before* the brief is rendered and the job
        # submitted, so a crash, a render refusal or a non-landed submit leaves
        # "appointment exists, job absent".  That is not evidence a holder ever
        # took custody, so the entry refuses (retryable on the next poll) rather
        # than settling as delivered for a job that never ran.
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            jobs = FakeJobs(default_state=wake.JOB_ABSENT)
            thread = wake_for(temporary, bound, jobs=jobs, backend=backend)
            message = comment()
            launched = thread.deliver_one(message)
            self.assertEqual(launched.status, "woken")
            self.assertEqual(len(backend.submitted), 1)

            appointment_id = thread.adapter.appointment_id(message.logical_id, message.digest)
            self.assertEqual(launch_runtime.AppointmentStore(
                Path(temporary) / "launch").get(appointment_id).state,
                launch_runtime.STATE_PENDING)
            unsettled = thread.reconcile(message)
            self.assertEqual(unsettled.status, "refused")
            self.assertEqual(len(backend.submitted), 1)   # no immediate re-launch

    def test_an_unobservable_holder_never_starts_a_second_daemon(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            backend = FakeBackend()
            thread = wake_for(temporary, bound, jobs=wake.UnobservedJobs(), backend=backend)
            outcome = thread.deliver_one(comment())
            self.assertEqual(outcome.status, "unknown")
            self.assertIn(wake.NEXT_MOVER, outcome.reason)
            self.assertEqual(backend.submitted, [])


# --------------------------------------------------------------------------- #
# the general-purpose brief
# --------------------------------------------------------------------------- #
class BriefTests(unittest.TestCase):
    def test_the_brief_names_the_thread_and_carries_no_project_ceremony(self):
        request = SimpleNamespace(repository=REPO, root_issue=11, run=RUN,
                                  role="quick-chat", session="quick-chat-11")
        rendered = render_general_purpose_brief(request, instructions="be brief")
        self.assertTrue(rendered["ok"])
        self.assertIn(f"{REPO}#11", rendered["brief"])
        self.assertIn("no project, lane or release", rendered["brief"])
        self.assertIn("be brief", rendered["brief"])
        for ceremony in ("Lane brief", "Release:", "Project:", "## Projects"):
            self.assertNotIn(ceremony, rendered["brief"])


# --------------------------------------------------------------------------- #
# idle stop and the resume decision
# --------------------------------------------------------------------------- #
class IdleStopTests(unittest.TestCase):
    def test_idle_stop_checkpoints_redacted_progress_releases_the_lease_and_stops(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            authority = GitHubBackedAuthority(_Ref(empty_document()), clock=lambda: 1000.0)
            authority.claim(bound.identity, "worker-a", "op-1", expected_generation=0)
            store = CheckpointStore(Path(temporary) / "cp",
                                    redactor=Redactor(secrets=("s3cr3t-token",)))
            assignment = Assignment(attempt_id="att-1", run=RUN, task="chat-11",
                                    repo=REPO, issue=11)
            stopped = []
            receipt = idle_stop(
                binding=bound, authority=authority, checkpoint_store=store,
                assignment=assignment, progress=b"diff --git a/x b/x\n",
                base_revision="abc1234", next_step="resume with s3cr3t-token gone",
                uploaded_at="2026-12-22T00:00:00Z", operation_id="op-1", holder="worker-a",
                stop=lambda operation_id, reason: stopped.append(operation_id) or "stopped")
            self.assertTrue(receipt.stopped)
            self.assertEqual(receipt.released_generation, 1)
            self.assertEqual(stopped, ["op-1"])
            # The lease is released, so the next claim is free to take it.
            leases = authority.snapshot().leases
            self.assertIsNotNone(leases[-1]["released_at"])
            self.assertEqual(leases[-1]["holder"], "worker-a")
            restored = store.restore("att-1")
            self.assertTrue(restored.found)
            self.assertIn(REDACTED, restored.next_step)
            self.assertNotIn("s3cr3t-token", restored.next_step)

    def test_idle_stop_refuses_non_bytes_progress(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(QuickChatRefused):
                idle_stop(binding=binding(11), authority=object(),
                          checkpoint_store=object(), assignment=object(),
                          progress="not bytes", base_revision="a", next_step="b",
                          uploaded_at="c", operation_id="o", holder="h", stop=lambda *a: None)

    def test_a_bare_truthy_stop_retains_custody_and_never_releases(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            store = CheckpointStore(Path(temporary) / "cp", redactor=Redactor())
            auth = GitHubBackedAuthority(_Ref(empty_document()), clock=lambda: 1000.0)
            auth.claim(bound.identity, "worker-a", "op-1", expected_generation=0)
            for receipt in ("ok", True, {"state": "pending"}):
                with self.subTest(receipt=receipt):
                    receipt_out = idle_stop(
                        binding=bound, authority=auth, checkpoint_store=store,
                        assignment=Assignment(attempt_id="att-1", run=RUN, task="chat-11",
                                              repo=REPO, issue=11),
                        progress=b"diff\n", base_revision="abc", next_step="wait",
                        uploaded_at="t", operation_id="op-1", holder="worker-a",
                        stop=lambda operation_id, reason, r=receipt: r)
                    self.assertFalse(receipt_out.stopped)
                    self.assertEqual(receipt_out.released_generation, 0)
            self.assertIsNone(auth.current(bound.identity).released_at)

    def test_the_generation_is_read_before_the_worker_is_stopped(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            store = CheckpointStore(Path(temporary) / "cp", redactor=Redactor())
            auth = GitHubBackedAuthority(_Ref(empty_document()), clock=lambda: 1000.0)
            auth.claim(bound.identity, "worker-a", "op-1", expected_generation=0)
            observed = []

            def stop(operation_id, reason):
                # The generation for the release must already be known here; a
                # re-read *after* this point could name a successor's fence.
                observed.append(auth.generation(bound.identity))
                return {"stopped": True}

            receipt = idle_stop(
                binding=bound, authority=auth, checkpoint_store=store,
                assignment=Assignment(attempt_id="att-1", run=RUN, task="chat-11",
                                      repo=REPO, issue=11),
                progress=b"diff\n", base_revision="abc", next_step="go",
                uploaded_at="t", operation_id="op-1", holder="worker-a", stop=stop)
            self.assertEqual(observed, [1])
            self.assertTrue(receipt.stopped)
            self.assertEqual(receipt.released_generation, 1)

    def test_raw_progress_bytes_are_redacted_before_upload(self):
        with tempfile.TemporaryDirectory() as temporary:
            bound = binding(11)
            store = CheckpointStore(Path(temporary) / "cp",
                                    redactor=Redactor(secrets=("s3cr3t-token",)))
            auth = GitHubBackedAuthority(_Ref(empty_document()), clock=lambda: 1000.0)
            auth.claim(bound.identity, "worker-a", "op-1", expected_generation=0)
            idle_stop(
                binding=bound, authority=auth, checkpoint_store=store,
                assignment=Assignment(attempt_id="att-1", run=RUN, task="chat-11",
                                      repo=REPO, issue=11),
                progress=b"+token=s3cr3t-token\n", base_revision="abc", next_step="go",
                uploaded_at="t", operation_id="op-1", holder="worker-a",
                stop=lambda operation_id, reason: {"stopped": True})
            restored = store.restore("att-1")
            self.assertTrue(restored.found)
            blob = b"".join(rng.data for rng in restored.ranges)
            self.assertNotIn(b"s3cr3t-token", blob)
            self.assertIn(REDACTED.encode(), blob)


class ResumeTests(unittest.TestCase):
    HANDOFF = {"session": "sess-1", "native_id": "sess-1",
               "native_url": "file:///tmp/sess-1.jsonl", "trusted": True}

    def test_a_native_resume_needs_a_trusted_exact_handoff_compatible_state_and_a_stop(self):
        plan = plan_resume(handoff=self.HANDOFF, predecessor_stopped=True,
                           session_compatible=True)
        self.assertEqual(plan.mode, RESUME_NATIVE)
        self.assertIn("native resume", plan.label)

    def test_every_missing_proof_yields_a_labelled_fresh_reconstruction(self):
        cases = [
            (None, True, True),
            ({"session": "sess-1", "native_id": "other",
              "native_url": "file:///tmp/x.jsonl", "trusted": True}, True, True),
            (dict(self.HANDOFF, trusted=False), True, True),
            (self.HANDOFF, False, True),
            (self.HANDOFF, True, False),
        ]
        for handoff, stopped, compatible in cases:
            with self.subTest(handoff=handoff, stopped=stopped, compatible=compatible):
                plan = plan_resume(handoff=handoff, predecessor_stopped=stopped,
                                   session_compatible=compatible,
                                   history=[{"id": 1, "body": "the verified turn"}])
                self.assertEqual(plan.mode, RESUME_FRESH)
                self.assertEqual(plan.label, FRESH_LABEL)
                self.assertEqual(plan.history, ({"id": 1, "body": "the verified turn"},))
                self.assertNotIn("native resume", plan.label)


if __name__ == "__main__":
    unittest.main()
