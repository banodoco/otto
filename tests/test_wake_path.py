"""Focused proof for HC-4b.5 -- unified role-chat and Quick-chat wake wiring
(``otto.wake.wake_path``).

What is asserted, in the order the card names it:

* **one wake path serves both** -- ``wake_path`` builds a role route and a
  Quick-chat thread over *one* ``LaunchOnWake`` (same observer, backend and state
  directory); a role route is the bare adapter and a Quick chat is that same
  adapter behind its archive/reopen guard, so there is no second wake path;
* **an eligible role chat and a Quick chat both wake through it** -- each mints
  exactly one job on the shared backend;
* **a retired or paused assignment's board causes no wake** -- a route whose
  ``wake`` is false, one absent from the current projection, and a closed
  Quick-chat thread are each refused with nothing launched;
* **the credential guard passes (and refuses a leak)** -- the launch path runs
  ``assert_no_credentials`` on the rendered text, so a clean brief reaches the
  backend and a credential-bearing one never does.

Every test is offline: the observer, backend, route projection and fence are
injected, so no token, socket or account is touched.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from otto import wake  # noqa: E402
from otto.packs.boards import boards
from otto.runtime import launch as launch_runtime  # noqa: E402
from otto.runtime.quick_chat import (  # noqa: E402
    THREAD_CLOSED,
    THREAD_OPEN,
    QuickChatFence,
    QuickChatWake,
    general_purpose_renderer,
    resolve_binding,
)

RUN = "run-2026-12"
OWNER = "otto-lead"
BOARD = "banodoco/otto#590"
REPO = "peteromallet/otto-hub"
REPO_ID = 100200300


def role_row(*, wake_enabled=True, board=BOARD, session="ra-orchestrator"):
    return {"role": "orchestrator", "run": RUN,
            "binding_id": "lane:runtime-and-allocation/orchestrator", "generation": 1,
            "session": session, "board": board, "trusted": [OWNER], "wake": wake_enabled}


def chat_row(issue=11, **overrides):
    row = {"role": "quick-chat", "run": RUN, "binding_id": f"chat:{REPO_ID}/{issue}",
           "generation": 1, "session": f"quick-chat-{issue}", "board": f"{REPO}#{issue}",
           "trusted": [OWNER], "repo_id": REPO_ID}
    row.update(overrides)
    return row


def projection(*rows):
    return {"version": 1, "routes": list(rows)}


def _classified(issue, to_role, to_session, *, body, logical_id="req-1", digest="d" * 64):
    message = boards.parse_message(boards.format_message(boards.BoardMessage(
        run=RUN, message_id=logical_id, from_role=OWNER, to_role=to_role,
        message_type="REQUEST", reply_to=None, body=body,
        from_session="owner-mac", to_session=to_session)))
    return boards.ClassifiedComment(7, issue, OWNER, None, boards.ACTIONABLE,
                                    "REQUEST addressed to this recipient", digest, body,
                                    message)


def role_comment(*, logical_id="req-1", digest="d" * 64,
                 body="@line: orchestrator\n@interrupt: interrupt\nwork the next card"):
    return _classified(590, "orchestrator", "ra-orchestrator", body=body,
                       logical_id=logical_id, digest=digest)


def chat_comment(*, logical_id="req-1", digest="d" * 64, body="hello there"):
    return _classified(11, "quick-chat", "quick-chat-11", body=body,
                       logical_id=logical_id, digest=digest)


class FakeJobs:
    def __init__(self, running=None, default_state=wake.JOB_ABSENT):
        self.running = running
        self.default_state = default_state

    def running_job(self, route):
        return self.running

    def job_state(self, job_id):
        return self.default_state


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


def role_renderer(brief="role orchestrator\n\nwork the next card\n"):
    def render(request):
        return {"ok": True, "brief": brief, "model": "test-model",
                "brief_sha256": "0" * 64, "reasons": [], "layers": {"role": "orchestrator"}}
    return render


def build(tmp, *, row, renderer, jobs=None, backend=None, routes=None, **extra):
    return wake.wake_path(
        row, workspace=tmp, renderer=renderer, jobs=jobs or FakeJobs(),
        backend=backend or FakeBackend(), routes=routes,
        state_dir=Path(tmp) / "launch", **extra)


def open_thread(tmp, *, backend, fence_state=THREAD_OPEN):
    bound = resolve_binding(projection(chat_row(11)), repo_id=REPO_ID, issue=11)
    return build(tmp, row=chat_row(11), renderer=general_purpose_renderer(),
                 backend=backend, thread=bound,
                 fence=QuickChatFence(lambda thread: fence_state))


# --------------------------------------------------------------------------- #
# one wake path serves both
# --------------------------------------------------------------------------- #
class OneWakePathTests(unittest.TestCase):
    def test_a_role_route_is_the_bare_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = build(tmp, row=role_row(), renderer=role_renderer())
            self.assertIsInstance(path, wake.LaunchOnWake)
            self.assertEqual(path.route.role, "orchestrator")

    def test_a_quick_chat_is_the_same_adapter_behind_its_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = FakeBackend()
            path = open_thread(tmp, backend=backend)
            self.assertIsInstance(path, QuickChatWake)
            # The Quick chat and a role route are one adapter, not two: the
            # thread guard wraps the very same ``LaunchOnWake`` seam.
            self.assertIsInstance(path.adapter, wake.LaunchOnWake)
            self.assertEqual(path.adapter.state_dir, (Path(tmp) / "launch").resolve())


# --------------------------------------------------------------------------- #
# an eligible role chat and a Quick chat both wake through it
# --------------------------------------------------------------------------- #
class WakesThroughOnePathTests(unittest.TestCase):
    def test_an_eligible_role_message_wakes_one_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = FakeBackend()
            path = build(tmp, row=role_row(), renderer=role_renderer(), backend=backend)
            outcome = path.deliver_one(role_comment())
            self.assertEqual(outcome.status, "woken")
            self.assertEqual(len(backend.submitted), 1)

    def test_a_quick_chat_message_wakes_through_the_same_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = FakeBackend()
            path = open_thread(tmp, backend=backend)
            outcome = path.deliver_one(chat_comment())
            self.assertEqual(outcome.status, "woken")
            self.assertEqual(len(backend.submitted), 1)


# --------------------------------------------------------------------------- #
# a retired or paused assignment's board causes no wake
# --------------------------------------------------------------------------- #
class NoWakeTests(unittest.TestCase):
    def test_a_paused_role_route_never_wakes(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = FakeBackend()
            path = build(tmp, row=role_row(wake_enabled=False), renderer=role_renderer(),
                         backend=backend)
            outcome = path.deliver_one(role_comment())
            self.assertEqual(outcome.status, "refused")
            self.assertIn("wake = false", outcome.reason)
            self.assertEqual(backend.submitted, [])

    def test_a_route_absent_from_the_projection_never_wakes(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = FakeBackend()
            path = build(tmp, row=role_row(), renderer=role_renderer(), backend=backend,
                         routes=lambda: projection())
            outcome = path.deliver_one(role_comment())
            self.assertEqual(outcome.status, "refused")
            self.assertIn("not wake-eligible", outcome.reason)
            self.assertEqual(backend.submitted, [])

    def test_a_closed_quick_chat_never_wakes(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = FakeBackend()
            path = open_thread(tmp, backend=backend, fence_state=THREAD_CLOSED)
            outcome = path.deliver_one(chat_comment())
            self.assertEqual(outcome.status, "refused")
            self.assertEqual(backend.submitted, [])


# --------------------------------------------------------------------------- #
# the credential guard passes (and refuses a leak)
# --------------------------------------------------------------------------- #
class CredentialGuardTests(unittest.TestCase):
    def test_a_clean_brief_passes_the_guard_and_reaches_the_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = FakeBackend()
            path = build(tmp, row=role_row(), renderer=role_renderer(), backend=backend)
            self.assertEqual(path.deliver_one(role_comment()).status, "woken")
            self.assertEqual(len(backend.submitted), 1)

    def test_a_credential_shaped_brief_never_reaches_the_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = FakeBackend()
            path = build(tmp, row=role_row(), backend=backend,
                         renderer=role_renderer("token sk-ABCDEFGHIJKLMNOPQRSTUVWX\n"))
            with self.assertRaises(launch_runtime.CredentialLeakError):
                path.deliver_one(role_comment())
            self.assertEqual(backend.submitted, [])


if __name__ == "__main__":
    unittest.main()
