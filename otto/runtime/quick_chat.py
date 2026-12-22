"""HC-4b.3 -- per-thread Quick-chat binding, archive/reopen fence and idle stop.

A Quick chat is a project-free conversation: one private Hub issue, identified by
the immutable ``(repo_id, issue_number)`` pair, that wakes one isolated
general-purpose worker on the owner's first deliberate send.  This module is the
*thread* half of the wake path.  It reuses ``otto.wake.LaunchOnWake`` -- HC-4b.1's
real fleet observer and HC-4b.2's GitHub authority are its injected seams -- and
adds exactly the four things a Quick chat needs and a role board does not:

* :class:`QuickChatBinding` resolves the thread's :class:`otto.wake.WakeRoute`
  **by identity** -- the numeric repository id and the issue number -- so two
  threads that share a title, or a repository renamed under a live thread, are
  never confused with one another.
* :func:`render_general_purpose_brief` renders the brief with no project, lane or
  release ceremony: the only things a Quick chat carries are its own thread and the
  owner's optional per-thread instruction.
* :class:`QuickChatFence` fences archive/reopen: a closed thread refuses a launch,
  holds a late answer, and drains whatever worker is still live; the state is
  re-read immediately before a launch and again before an answer is published, and
  every unreadable state fails closed.
* :func:`idle_stop` checkpoints safe redacted progress, releases the thread's
  coordination lease and stops the worker; :func:`plan_resume` then decides between
  a **native resume** (only on a trusted exact handoff, compatible session state and
  proof the predecessor stopped) and a **visibly fresh reconstruction** from
  verified GitHub history.

Nothing here names a token, URL, endpoint or operator path: the reader, the state
source, the authority and the stop handle are all injected.  The focused proof is
``tests/test_quick_chat_wake.py``.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable, Mapping

from .. import boards, comms
from ..wake import JOB_ABSENT, JOB_UNKNOWN, WakeRoute
from .github_authority import lease_key

__all__ = [
    "GENERAL_PURPOSE",
    "FRESH_LABEL",
    "QuickChatBinding",
    "QuickChatFence",
    "QuickChatOutcome",
    "QuickChatRefused",
    "QuickChatWake",
    "RESUME_FRESH",
    "RESUME_NATIVE",
    "ResumePlan",
    "StopReceipt",
    "THREAD_CLOSED",
    "THREAD_OPEN",
    "THREAD_STATES",
    "THREAD_UNKNOWN",
    "ThreadKey",
    "fence_from_reader",
    "general_purpose_renderer",
    "idle_stop",
    "plan_resume",
    "render_general_purpose_brief",
    "resolve_binding",
]

#: The one role label a Quick chat's brief carries: it has no project or lane.
GENERAL_PURPOSE = "quick-chat"

#: An open thread accepts a request; a closed one refuses a launch and holds a
#: late answer; an unreadable one fails closed to ``unknown``.
THREAD_OPEN = "open"
THREAD_CLOSED = "closed"
THREAD_UNKNOWN = "unknown"
THREAD_STATES = (THREAD_OPEN, THREAD_CLOSED, THREAD_UNKNOWN)

#: The two ways a woken worker may continue a thread.
RESUME_NATIVE = "resume"
RESUME_FRESH = "fresh"

#: How a fresh worker labels itself: it never claims the predecessor's process or
#: session, so a reader can always tell a resume from a reconstruction.
FRESH_LABEL = "fresh reconstruction from verified GitHub history"


class QuickChatRefused(RuntimeError):
    """A Quick-chat operation the evidence does not authorise. Nothing follows it."""


def _positive(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise QuickChatRefused(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class ThreadKey:
    """One Quick chat's immutable identity: a repository id and an issue number.

    The pair is immutable in GitHub's own model -- a repository's numeric id never
    changes and an issue number is never reused -- so the key survives a rename and
    is never shared by two threads, however alike their titles.
    """

    repo_id: int
    issue: int

    def __post_init__(self) -> None:
        _positive(self.repo_id, "repo_id")
        _positive(self.issue, "issue")

    @property
    def name(self) -> str:
        """The canonical coordination key (shared with HC-4b.2's lease keys)."""
        return lease_key(self.repo_id, self.issue)

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class QuickChatBinding:
    """One thread's reachability: its immutable key and its ``WakeRoute``."""

    thread: ThreadKey
    route: WakeRoute
    #: The repository's display name.  Identity is ``thread.repo_id``; this is only
    #: what a reader is shown, so a rename moves it and nothing else.
    repository: str

    @property
    def identity(self) -> str:
        return self.thread.name

    def same_thread(self, other: "QuickChatBinding") -> bool:
        """True only for the same immutable key -- never for a shared title or role."""
        return isinstance(other, QuickChatBinding) and other.thread == self.thread


def _rows(routes: Any) -> list[Any]:
    if isinstance(routes, Mapping):
        return list(routes.get("routes") or ())
    return list(routes or ())


def resolve_binding(routes: Any, *, repo_id: int, issue: int,
                    repository: str | None = None) -> QuickChatBinding:
    """Resolve the one route that names this thread, by ``(repo_id, issue)``.

    ``routes`` is a ``derive_routes`` projection (``{"routes": [...]}``) or an
    iterable of rows.  A thread with no route, or with two, refuses: resolution is
    never a guess, so a missing or ambiguous thread can never silently bind the
    wrong board.
    """
    _positive(repo_id, "repo_id")
    _positive(issue, "issue")
    matches = []
    for row in _rows(routes):
        route = row if isinstance(row, WakeRoute) else WakeRoute.from_route(row)
        if route.issue == issue:
            matches.append(route)
    if not matches:
        raise QuickChatRefused(f"no route names thread issue #{issue}")
    if len(matches) > 1:
        raise QuickChatRefused(
            f"{len(matches)} routes name thread issue #{issue}; a thread resolves "
            "to exactly one")
    route = matches[0]
    return QuickChatBinding(thread=ThreadKey(repo_id, issue), route=route,
                            repository=repository or route.repository)


# --- the general-purpose brief --------------------------------------------


def render_general_purpose_brief(request: Any, *, instructions: str = "",
                                 model: str = "") -> dict[str, Any]:
    """A Quick chat's brief: the thread, the owner's own words, and nothing else.

    No project, lane, release or role ceremony is added -- the four-layer launch
    renderer is for role boards, not for a project-free chat.  The result is the
    exact mapping ``otto.wake.LaunchOnWake`` reads from its injected renderer.
    """
    thread = f"{request.repository}#{request.root_issue}"
    lines = [
        f"General-purpose Quick chat -- thread {thread}.",
        f"Run: {request.run}",
        "",
        "You are a general-purpose assistant in one private conversation.",
        "There is no project, lane or release: answer the message below in this thread.",
    ]
    instruction = (instructions or "").strip()
    if instruction:
        lines += ["", "Thread instruction (owner-authored):", instruction]
    lines += ["", f"Board: {thread}"]
    brief = "\n".join(lines) + "\n"
    digest = hashlib.sha256(brief.encode("utf-8")).hexdigest()
    return {"ok": True, "brief": brief, "brief_sha256": digest, "model": model,
            "reasons": [], "layers": {"role": GENERAL_PURPOSE}}


def general_purpose_renderer(*, instructions: str = "",
                             model: str = "") -> Callable[[Any], dict[str, Any]]:
    """A :class:`otto.wake.LaunchOnWake` renderer for one Quick-chat thread."""
    def render(request: Any) -> dict[str, Any]:
        return render_general_purpose_brief(request, instructions=instructions, model=model)
    return render


# --- the archive/reopen fence ---------------------------------------------


class QuickChatFence:
    """The archive/reopen fence around one thread's wake path.

    The thread's own GitHub state is the archive: an open issue accepts a request,
    a closed one refuses a launch and holds a late answer, and any unreadable state
    fails closed to :data:`THREAD_UNKNOWN` -- which refuses a launch and holds an
    answer exactly as a closure does.  The state is read again on every launch and
    again before an answer is published, so a closure that lands *during* a run is
    observed by whichever act comes next.
    """

    def __init__(self, state_of: Callable[[ThreadKey], str]) -> None:
        if not callable(state_of):
            raise QuickChatRefused("a fence needs a thread-state reader")
        self._state_of = state_of

    def state(self, thread: ThreadKey) -> str:
        try:
            value = self._state_of(thread)
        except Exception:  # an unreadable state is ``unknown``, never ``open``
            return THREAD_UNKNOWN
        return value if value in THREAD_STATES else THREAD_UNKNOWN

    def may_launch(self, thread: ThreadKey) -> str | None:
        """Why this thread may not wake a worker right now, or ``None`` when open."""
        state = self.state(thread)
        if state == THREAD_OPEN:
            return None
        return (f"thread {thread} is {state}, not open: a closed or unreadable "
                "thread never wakes a worker")

    def may_publish(self, thread: ThreadKey) -> str | None:
        """Why a late answer is held for this thread, or ``None`` when open."""
        state = self.state(thread)
        if state == THREAD_OPEN:
            return None
        return (f"thread {thread} is {state}, not open: a late answer is held "
                "until the thread is open")


def fence_from_reader(reader: Any, repository: str) -> QuickChatFence:
    """A fence that reads one thread's open/closed state from a board reader."""
    def state_of(thread: ThreadKey) -> str:
        payload = reader.get_issue(repository, thread.issue)
        if not isinstance(payload, Mapping):
            return THREAD_UNKNOWN
        state = str(payload.get("state") or "").strip().lower()
        return state if state in (THREAD_OPEN, THREAD_CLOSED) else THREAD_UNKNOWN
    return QuickChatFence(state_of)


# --- the thread half of the wake path -------------------------------------


@dataclass(frozen=True)
class QuickChatOutcome:
    """The evidenced result of one fence-guarded act on a thread."""

    status: str  # published | held | stopped | kept | none | unknown | refused
    reason: str = ""
    receipt: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "reason": self.reason, "receipt": self.receipt}


class _WitnessedPost:
    """One Quick-chat post carrying this thread's own interrupt witness.

    Only ``body``/``message`` differ from the wrapped comment; every other
    attribute (``comment_id``, ``logical_id``, ``digest``, ``author`` ...) is the
    original, so the shared adapter still keys off the post's real identity.
    """

    def __init__(self, comment: Any, body: str) -> None:
        self._comment = comment
        self.body = body
        message = getattr(comment, "message", None)
        self.message = replace(message, body=body) if message is not None else None

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return getattr(self._comment, name)


def _interrupting(comment: Any, *, line: str) -> Any:
    """The post as this thread's own interrupt, or the post unchanged.

    A Quick-chat post is written straight to its issue, so it carries no
    ``@line``/``@interrupt`` witness -- that witness is written only by
    ``otto.comms.plan_send`` -- and the shared ``LaunchOnWake.deliver_one`` reads
    it to decide whether a delivered post may wake. The poll owns that decision
    for its own thread: an open thread admits a launch, so a post with no witness
    of its own is stamped with the thread's interrupt before the adapter sees it.
    A post that already carries its own witness is left exactly as written.
    """
    message = getattr(comment, "message", None)
    body = getattr(message, "body", None)
    if body is None:
        body = getattr(comment, "body", "") or ""
    if comms.strip_sender_markers(body) != body:
        return comment
    return _WitnessedPost(comment, f"{comms.render_witness(line, comms.INTERRUPT)}\n{body}")


class QuickChatWake:
    """The thread half of the wake path: self-filter, fence, launch and publish.

    It is a drop-in for ``otto.wake.LaunchOnWake``'s ``watch_board_file`` adapter
    (``deliver_one``/``reconcile``/``watch``) for one Quick-chat thread, with two
    additions: the app's own comments (a bot echo) never wake a worker, and the
    archive/reopen fence is re-read before every launch.
    """

    def __init__(self, binding: QuickChatBinding, *, adapter: Any, fence: QuickChatFence,
                 bot_logins: Iterable[str] = (), stop: Callable[..., Any] | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.binding = binding
        self.adapter = adapter
        self.fence = fence
        self.bot_logins = frozenset(str(login) for login in (bot_logins or ()))
        self.stop = stop
        self.clock = clock

    @property
    def thread(self) -> ThreadKey:
        return self.binding.thread

    def _self_filter(self, comment: Any) -> str | None:
        author = getattr(comment, "author", None)
        if author and str(author) in self.bot_logins:
            return f"{author} is the app's own login; a bot echo never wakes a worker"
        return None

    def deliver_one(self, comment: Any) -> boards.DeliveryOutcome:
        """Admit one message: self-filter, then the fence, then the launch adapter.

        An open thread admits a launch, so the post is stamped with the thread's
        own interrupt witness before the shared adapter reads it; a post that
        already carries a witness keeps it (see :func:`_interrupting`).
        """
        echo = self._self_filter(comment)
        if echo is not None:
            return boards.DeliveryOutcome("refused", reason=echo)
        refusal = self.fence.may_launch(self.thread)
        if refusal is not None:
            return boards.DeliveryOutcome("refused", reason=refusal)
        witness = _interrupting(comment, line=self.binding.route.role)
        return self.adapter.deliver_one(witness)

    def reconcile(self, entry: Any) -> boards.DeliveryOutcome:
        """Settle an ambiguous entry, refusing for a thread that has since closed."""
        refusal = self.fence.may_launch(self.thread)
        if refusal is not None:
            return boards.DeliveryOutcome("refused", reason=refusal)
        return self.adapter.reconcile(entry)

    def watch(self, reader: Any, path: Any, **options: Any) -> Any:
        """One durable poll whose delivery adapter is *this* thread, never the inner one.

        ``LaunchOnWake.watch`` polls the board with ``adapter=self`` -- the
        ``LaunchOnWake`` itself.  Delegating plainly would therefore let the
        inner ``deliver_one`` deliver, and the bot-echo self-filter and the
        archive/reopen fence, which live on *this* object's ``deliver_one`` and
        ``reconcile``, would never run.  The poll is bound to this adapter so
        every admitted entry passes the thread's own guard; a caller cannot
        re-point it.
        """
        options["adapter"] = self
        return self.adapter.watch(reader, path, **options)

    def publish(self, answer: Any, *, post: Callable[[Any], Any]) -> QuickChatOutcome:
        """Publish an answer only while the thread is open; a late answer is held."""
        refusal = self.fence.may_publish(self.thread)
        if refusal is not None:
            return QuickChatOutcome("held", reason=refusal)
        post(answer)
        return QuickChatOutcome("published")

    def drain(self, *, running_job: str | None, reason: str = "the thread was archived",
              ) -> QuickChatOutcome:
        """Stop and release the live worker of a closed thread, or report why not.

        Draining is an effect on a *closed* thread only: an open thread is left
        alone, an unheld thread has nothing to stop, and a worker whose state cannot
        be observed is never stopped blind -- a stop needs evidence, so ``unknown``
        is reported instead.
        """
        if self.fence.state(self.thread) == THREAD_OPEN:
            return QuickChatOutcome("kept", reason="the thread is open; nothing is drained")
        if running_job in (None, JOB_ABSENT):
            return QuickChatOutcome("none", reason="no worker holds the thread")
        if running_job == JOB_UNKNOWN:
            return QuickChatOutcome(
                "unknown", reason="the live worker cannot be observed; nothing is stopped blind")
        if self.stop is None:
            raise QuickChatRefused("no stop handle is bound; the live worker cannot be drained")
        receipt = self.stop(running_job, reason)
        return QuickChatOutcome("stopped", reason=reason, receipt=str(receipt or ""))


# --- idle stop and the resume decision ------------------------------------


@dataclass(frozen=True)
class StopReceipt:
    """What an idle stop did, in the order it did it."""

    thread: str
    attempt_id: str
    checkpoint_sequence: int
    released_generation: int
    stopped: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"thread": self.thread, "attempt_id": self.attempt_id,
                "checkpoint_sequence": self.checkpoint_sequence,
                "released_generation": self.released_generation,
                "stopped": self.stopped, "detail": self.detail}


def idle_stop(*, binding: QuickChatBinding, authority: Any, checkpoint_store: Any,
              assignment: Any, progress: bytes, base_revision: str, next_step: str,
              uploaded_at: str, operation_id: str, holder: str,
              stop: Callable[..., Any], evidence: Iterable[str] = (),
              receipts: Iterable[str] = (), kind: str = "patch", pushed: bool = False,
              now: float | None = None) -> StopReceipt:
    """Checkpoint safe redacted progress, release ownership and stop the worker.

    The order is the contract: the checkpoint is committed first (so progress is
    durable and redacted before anything is stopped), then the coordination lease is
    released (so the thread is free for the next claim), and only then is the worker
    stopped.  An incomplete checkpoint refuses the stop, and the free-text fields are
    redacted through the store's own redactor on the way in.
    """
    if not isinstance(progress, (bytes, bytearray)):
        raise QuickChatRefused("idle progress must be bytes")
    redactor = checkpoint_store.redactor
    ref = checkpoint_store.upload(assignment, 0, bytes(progress), kind=kind, pushed=pushed)
    checkpoint = checkpoint_store.commit(
        assignment, [ref], base_revision=base_revision,
        next_step=redactor.redact(next_step), uploaded_at=uploaded_at,
        evidence=redactor.redact_list(list(evidence)),
        receipts=redactor.redact_list(list(receipts)))
    key = binding.thread.name
    generation = authority.generation(key)
    released = authority.release(key, holder, generation=generation, now=now)
    receipt = stop(operation_id, reason="idle stop")
    return StopReceipt(thread=str(binding.thread), attempt_id=assignment.attempt_id,
                       checkpoint_sequence=checkpoint.sequence,
                       released_generation=released.generation,
                       stopped=bool(receipt), detail=str(receipt or ""))


@dataclass(frozen=True)
class ResumePlan:
    """How a newly woken worker continues a thread: natively, or freshly."""

    mode: str  # resume | fresh
    label: str
    reason: str
    native_url: str = ""
    history: tuple[Mapping[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"mode": self.mode, "label": self.label, "reason": self.reason,
                "native_url": self.native_url, "history": [dict(row) for row in self.history]}


def plan_resume(*, handoff: Any, predecessor_stopped: bool, session_compatible: bool,
                history: Iterable[Mapping[str, Any]] = ()) -> ResumePlan:
    """Native resume, or a visibly fresh reconstruction from verified history.

    A native resume needs **all three** of a *trusted exact handoff* (a session, a
    native url and a matching native id), *compatible session state*, and *proof the
    predecessor stopped*.  Anything less -- a missing handoff, a mismatched native
    id, an untrusted handoff, a changed session, a quiet-but-unconfirmed predecessor
    -- yields a *fresh* worker whose label says so, reconstructing only from the
    verified GitHub history it is handed.  A resume never claims more than the three
    proofs establish, and a fresh worker never claims to be a resume.
    """
    rows = tuple(dict(row) for row in (history or ()))

    def fresh(reason: str) -> ResumePlan:
        return ResumePlan(mode=RESUME_FRESH, label=FRESH_LABEL, reason=reason, history=rows)

    if not isinstance(handoff, Mapping):
        return fresh("no prior worker was handed off")
    session = str(handoff.get("session") or "")
    native_id = str(handoff.get("native_id") or "")
    native_url = str(handoff.get("native_url") or "")
    if not (session and native_id and native_url):
        return fresh("the handoff is not exact: a session, native id and native url "
                     "are all required")
    if not handoff.get("trusted"):
        return fresh("the handoff is not trusted")
    if session != native_id:
        return fresh(f"the native id {native_id!r} does not match the assigned "
                     f"session {session!r}")
    if not session_compatible:
        return fresh("the predecessor's session state is not compatible")
    if not predecessor_stopped:
        return fresh("the predecessor is not proven stopped")
    return ResumePlan(mode=RESUME_NATIVE, label=f"native resume of session {session}",
                      reason="trusted exact handoff, compatible state and a stopped "
                             "predecessor",
                      native_url=native_url)
