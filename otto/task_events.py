"""Append-only per-plan task events on ``refs/otto/tasks/<plan>``.

Execution state (claims, ticks, holds, route overrides, board links, evidence)
changes far more often than the plan does, so it lives on its own Git ref
instead of in committed ``tasks.md`` edits or a rewrite-on-save document.

A card's status (the cell ``tasks.md`` historically kept under ``Progress``) is
the event field ``meta.status``. New packs have no ``Progress`` column; a pack
that still has one is read as the starting value until an event overrides it.

An event's ``kind``, not its status text, decides what it does:

* ``claim`` and ``release`` move custody only.
* ``evidence`` records a submission, proof or review round. A review that found
  blocking findings is evidence with ``meta.verdict`` ``HOLD`` and an open box
  (``[ ] [HOLD 1/1](report)``): the round is consumed, the card is not complete.
* ``tick`` alone completes a card, and only with a terminal receipt such as
  ``[x] [MERGED](receipt)``. An open pull request or a ``HOLD`` is not one.

A new event whose kind and status contradict each other is refused; on a log
that already holds one, the status is ignored. An event ref is a local claim:
a reader that needs proof of completion verifies it against an independent
record.

* **One ref per plan, one blob.** The ref's tip is a commit whose tree holds
  ``events.jsonl``; each write is a child commit that appends lines. Existing
  lines are copied byte for byte, so unknown fields and unknown kinds written by
  a newer Otto survive every later write.
* **One authoritative remote.** A shared workspace publishes every write to the
  remote it declares (``[task_events] remote``, default ``origin``): the remote
  tip is read, the write is a compare-and-swap against it, and it succeeds only
  once the remote accepted it. An unreachable remote refuses; a ref the remote
  does not have yet is an empty log. ``[task_events] local = true`` declares a
  single offline checkout, which writes the local ref only.
* **Compare-and-swap only.** A local write is
  ``git update-ref <ref> <new> <expected>``; a published one is
  ``git push <remote> <new>:<ref> --force-with-lease=<ref>:<expected>``. A ref
  that moved raises :class:`TaskEventConflictError` and nothing is written.
  :meth:`TaskEventStore.append_with_retry` re-reads the tip, re-runs the
  caller's check against it and appends again, deduplicating by ``event_id``.
* **A published write is never silently overridden.** Events held only by this
  clone are published by :meth:`TaskEventStore.sync` alone, and one that moves a
  card the remote has moved since is refused and kept aside under
  ``refs/otto/superseded/``.
* **Log order is the order of record.** :func:`project_task_states` folds the log
  in the order the compare-and-swap accepted it, never by clock time.

Readers overlay the local ref onto ``tasks.md`` when it exists
(:func:`live_task_states`) and behave as before when it does not. Status
generated from a bare tick carries :data:`PROJECTION_MARKER`;
:func:`refuse_committed_execution_projections` refuses it, and a new committed
``Progress`` column, in ``tasks.md``.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from typing import Any
import uuid

from .core.task_text import (LocatedError, SourceLocation, TaskRow, _TASK_HEADERS, _tables,
                             live_lines)

__all__ = [
    "SCHEMA_VERSION",
    "REF_PREFIX",
    "EVENTS_BLOB",
    "KINDS",
    "VERDICTS",
    "PROJECTION_MARKER",
    "DEFAULT_REMOTE",
    "TaskEventError",
    "TaskEventConflictError",
    "TaskEventRefusedError",
    "TaskEventUnavailableError",
    "TaskEvent",
    "TaskState",
    "TaskEventStore",
    "workspace_remote",
    "card_generation",
    "review_spent",
    "custody_refusal",
    "new_event",
    "is_complete",
    "is_consumed_hold",
    "review_round",
    "releases",
    "is_fix_row",
    "project_task_states",
    "fold_task_events",
    "live_task_states",
    "overlay_progress",
    "overlay_brief_rows",
    "overlay_task_rows",
    "card_status",
    "projection_violations",
    "refuse_committed_execution_projections",
]

SCHEMA_VERSION = 1
#: The authoritative remote of a workspace that declares no ``[task_events]``.
DEFAULT_REMOTE = "origin"
REF_PREFIX = "refs/otto/tasks/"
#: Local events the remote refused to take, kept so nothing is lost.
SUPERSEDED_PREFIX = "refs/otto/superseded/"
EVENTS_BLOB = "events.jsonl"
KINDS = ("claim", "release", "tick", "untick", "hold", "unhold",
         "route_override", "board_ref", "evidence")
#: The review verdicts an event may record in ``meta.verdict``.
VERDICTS = ("ACCEPT", "HOLD", "REJECT")
#: The committed column the event ref replaces.
STATUS_COLUMN = "Progress"
#: Written into every status cell generated from an event ref.
PROJECTION_MARKER = "otto:task-event-projection"

_PLAN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*")
_TASK = re.compile(r"[A-Za-z0-9][\w.\-]*")
_COMMIT = re.compile(r"[0-9a-f]{7,64}")
#: Every card status starts with its box.
_BOX = re.compile(r"\[(?: |x)\](?:\s|$)")
#: A terminal receipt. A ``PR`` badge is a submission and a ``HOLD`` badge a
#: consumed review round, so neither is one.
_ACCEPTANCE = re.compile(
    r"\[x\]\s+\[(?:MERGED|ACCEPTED|ACCEPT|AMENDED|TRIAL RELEASE|LANDED)\]\([^\s)]+\)")
_HOLD = re.compile(r"\[(?: |x)\]\s+\[?HOLD\b")
#: A review badge: the round it names is spent, whatever its box says.
REVIEWED = re.compile(r"\[(?: |x)\]\s+\[(?:ACCEPT|HOLD)\b")
_FIX_SUFFIX = re.compile(r"\.?\d+(?:\.\d+)*")
_REQUIRED = ("event_id", "ts", "plan", "task_id", "kind", "actor")
_OPTIONAL = ("commit", "route", "reason", "board")
_FIELDS = ("schema_version", *_REQUIRED, *_OPTIONAL, "meta")
#: A deterministic bot identity, so no operator's global identity leaks in.
_GIT_ENV = {
    "GIT_AUTHOR_NAME": "otto-task-events",
    "GIT_AUTHOR_EMAIL": "task-events@otto.invalid",
    "GIT_COMMITTER_NAME": "otto-task-events",
    "GIT_COMMITTER_EMAIL": "task-events@otto.invalid",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_NO_REPLACE_OBJECTS": "1",
}
_LOCK_REFUSALS = ("stale info", "cannot lock ref", "failed to lock", "failed to update ref")


class TaskEventError(ValueError):
    """A task event ref that cannot be read, or an event that cannot be written."""


class TaskEventConflictError(TaskEventError):
    """The ref moved under this writer; nothing was written."""


class TaskEventRefusedError(TaskEventError):
    """A write the recorded custody does not allow; retrying cannot help."""


class TaskEventUnavailableError(TaskEventError):
    """The authoritative remote cannot be read, so the current state is unknown."""


def workspace_remote(workspace) -> str | None:
    """The remote ``workspace`` publishes task events to; ``None`` when local only."""
    config = getattr(workspace, "config", None)
    return DEFAULT_REMOTE if config is None else config.task_events_remote


def _moves_state(event: "TaskEvent") -> bool:
    """Whether an event changes custody, completion or a card's recorded state.

    A typed verdict does, with or without status wording.
    """
    meta = event.meta or {}
    return event.kind != "evidence" or "status" in meta or "verdict" in meta


def review_round(event: "TaskEvent") -> str | None:
    """The status of the review round ``event`` consumes, or ``None``.

    A typed verdict consumes a round without any prose: ``HOLD`` and ``REJECT``
    leave it held, and an ``ACCEPT`` stays open until a tick records its receipt.
    """
    meta = event.meta or {}
    status = meta.get("status")
    status = status if isinstance(status, str) else ""
    verdict = meta.get("verdict")
    if is_consumed_hold(status):
        return status
    if verdict in ("HOLD", "REJECT"):
        return "[ ] [HOLD 1/1]"
    if event.kind == "tick" and _ACCEPTANCE.match(status):
        return status
    if verdict in VERDICTS or is_complete(status) or REVIEWED.match(status):
        return "[ ] [ACCEPT 1/1]"  # spent, but only a tick's receipt clears it
    return None


def is_complete(cell: str) -> bool:
    """Whether a status cell carries a well-formed ticked box."""
    return cell.startswith("[x]") and _BOX.match(cell) is not None


def is_consumed_hold(cell: str) -> bool:
    """Whether a status cell records a review round that ended in ``HOLD``."""
    return _HOLD.match(cell) is not None


def review_spent(cell: str | None, state: "TaskState | None") -> bool:
    """Whether a card's one review round is consumed.

    By any event, or by the review badge or ``HOLD`` of its committed ``cell``.
    Later status wording never hands the round back.
    """
    cell = cell or ""
    return (state is not None and state.review_consumed
            or is_consumed_hold(cell) or REVIEWED.match(cell) is not None)


def releases(cells: Mapping[str, str], card: str, task: str = "") -> bool:
    """Whether ``card`` is finished for ``task``, given every card's status cell.

    A ticked card releases every dependent. A consumed ``HOLD`` is not an
    acceptance: it releases its own fix rows, and everything else only once
    each of those fix rows is ticked.
    """
    cell = cells[card]
    if not is_consumed_hold(cell):
        return is_complete(cell)
    fixes = [status for other, status in cells.items() if is_fix_row(other, card)]
    return is_fix_row(task, card) or bool(fixes) and all(map(is_complete, fixes))


def is_fix_row(task_id: str, stop: str) -> bool:
    """Whether ``task_id`` names a fix row of review ``stop`` (``R1.2``, ``RS1.1``)."""
    if "." in stop or task_id == stop or not task_id.startswith(stop):
        return False
    suffix = task_id[len(stop):]
    # ``A-12`` is another card, not a fix of ``A-1``.
    if stop[-1].isdigit() and not suffix.startswith("."):
        return False
    return _FIX_SUFFIX.fullmatch(suffix) is not None


def _status_contradiction(kind: str, status: str | None, verdict: str | None) -> str | None:
    """Why ``kind`` cannot carry this status and verdict, or ``None`` when it can."""
    if verdict is not None:
        if verdict not in VERDICTS:
            return f"meta.verdict must be one of {', '.join(VERDICTS)}"
        if kind == "tick" and verdict != "ACCEPT":
            return f"a {verdict} review does not complete a card; record it as evidence"
        if kind not in ("evidence", "tick"):
            return f"a {kind} event cannot carry a review verdict; record it as evidence"
        if verdict == "HOLD" and status is not None and not is_consumed_hold(status):
            return "a HOLD verdict's status records the hold, e.g. '[ ] [HOLD 1/1](<report>)'"
    if status is None:
        if kind == "tick":
            return ("a tick needs its terminal receipt in meta.status, "
                    "e.g. '[x] [MERGED](<receipt>)'")
        return None
    if _BOX.match(status) is None:
        return "meta.status must start with [ ] or [x]"
    if kind == "tick":
        if _ACCEPTANCE.match(status) is None:
            return (f"{status!r} is not a terminal receipt; a tick records MERGED, ACCEPTED, "
                    "ACCEPT, AMENDED, TRIAL RELEASE or LANDED with its reference")
    elif status.startswith("[x]"):
        return f"a {kind} event cannot complete a card; only a tick records completion"
    return None


@dataclass(frozen=True)
class TaskEvent:
    """One immutable record. ``extra`` holds fields this version does not know."""

    schema_version: int
    event_id: str
    ts: str
    plan: str
    task_id: str
    kind: str
    actor: str
    commit: str | None = None
    route: str | None = None
    reason: str | None = None
    board: str | None = None
    meta: Mapping[str, Any] | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = dict(self.extra)
        for name in _FIELDS:
            value = getattr(self, name)
            if value is not None:
                data[name] = value
        return data

    def to_line(self) -> bytes:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode("utf-8")

    @classmethod
    def from_dict(cls, data: Any) -> "TaskEvent":
        """Read one record, tolerating kinds and fields a newer writer added."""
        if not isinstance(data, Mapping):
            raise TaskEventError("a task event must be a JSON object")
        version = data.get("schema_version")
        if type(version) is not int or version < 1:
            raise TaskEventError("task event schema_version must be a positive integer")
        for name in _REQUIRED:
            if not isinstance(data.get(name), str) or not data[name]:
                raise TaskEventError(f"task event {name} must be a nonempty string")
        for name in _OPTIONAL:
            if data.get(name) is not None and not isinstance(data[name], str):
                raise TaskEventError(f"task event {name} must be a string")
        meta = data.get("meta")
        if meta is not None and not isinstance(meta, Mapping):
            raise TaskEventError("task event meta must be an object")
        return cls(**{name: data.get(name) for name in _FIELDS},
                   extra={key: value for key, value in data.items() if key not in _FIELDS})


def _validate_new(event: TaskEvent) -> None:
    """The stricter contract for an event this version writes."""
    TaskEvent.from_dict(event.to_dict())
    if event.schema_version != SCHEMA_VERSION:
        raise TaskEventError(f"new task events must be schema {SCHEMA_VERSION}")
    if event.kind not in KINDS:
        raise TaskEventError(f"unknown task event kind {event.kind!r}")
    if not _PLAN.fullmatch(event.plan) or event.plan.endswith(".lock"):
        raise TaskEventError(f"invalid plan name {event.plan!r}")
    if not _TASK.fullmatch(event.task_id):
        raise TaskEventError(f"invalid task id {event.task_id!r}")
    try:
        offset = datetime.fromisoformat(event.ts).utcoffset()
    except ValueError:
        offset = None
    if offset != timedelta(0):
        raise TaskEventError(f"task event ts must be UTC ISO-8601, not {event.ts!r}")
    if event.commit is not None and not _COMMIT.fullmatch(event.commit):
        raise TaskEventError("task event commit must be 7 to 64 lowercase hex digits")
    if event.kind == "board_ref" and not event.board:
        raise TaskEventError("a board_ref event needs a board")
    meta = event.meta or {}
    status = meta.get("status")
    if status is not None and (not isinstance(status, str) or not status.strip()
                               or any(c in status for c in "\r\n|")):
        raise TaskEventError("task event meta.status must be one nonempty table cell")
    contradiction = _status_contradiction(event.kind, status, meta.get("verdict"))
    if contradiction is not None:
        raise TaskEventError(contradiction)
    try:
        event.to_line()
    except (TypeError, ValueError) as exc:
        raise TaskEventError(f"task event is not JSON serialisable: {exc}") from exc


def new_event(plan: str, task_id: str, kind: str, actor: str, *, commit: str | None = None,
              route: str | None = None, reason: str | None = None, board: str | None = None,
              meta: Mapping[str, Any] | None = None, event_id: str | None = None,
              ts: str | None = None) -> TaskEvent:
    """A validated event, stamped with a fresh id and the current UTC time."""
    event = TaskEvent(
        SCHEMA_VERSION, event_id or uuid.uuid4().hex,
        ts or datetime.now(timezone.utc).isoformat(), plan, task_id, kind, actor,
        commit=commit, route=route, reason=reason, board=board,
        meta=None if meta is None else dict(meta))
    _validate_new(event)
    return event


def _parse_line(line: bytes, where: str) -> TaskEvent:
    try:
        return TaskEvent.from_dict(json.loads(line))
    except (UnicodeError, ValueError) as exc:
        raise TaskEventError(f"{where}: unreadable task event: {exc}") from exc


# --------------------------------------------------------------------------- #
# The ref
# --------------------------------------------------------------------------- #
class TaskEventStore:
    """One plan's event ref in ``repo_dir``, published through ``remote`` when given."""

    def __init__(self, repo_dir, plan: str, *, remote: str | None = None) -> None:
        if not _PLAN.fullmatch(plan) or plan.endswith(".lock"):
            raise TaskEventError(f"invalid plan name {plan!r}")
        self.repo_dir = Path(repo_dir)
        self.plan = plan
        self.remote = remote
        self.ref = REF_PREFIX + plan

    def _run(self, *args: str, data: bytes = b"") -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(["git", "-C", str(self.repo_dir), *args], input=data,
                              capture_output=True, check=False, env={**os.environ, **_GIT_ENV})

    def _git(self, *args: str, data: bytes = b"") -> bytes:
        result = self._run(*args, data=data)
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip() or "git refused"
            raise TaskEventError(f"git {args[0]} failed for {self.ref}: {detail}")
        return result.stdout

    # -- read ------------------------------------------------------------
    def in_repository(self) -> bool:
        return self._run("rev-parse", "--git-dir").returncode == 0

    def head(self) -> str | None:
        """The local ref's commit, or ``None`` when the ref does not exist here."""
        result = self._run("rev-parse", "--verify", "--quiet", f"{self.ref}^{{commit}}")
        return result.stdout.decode().strip() if result.returncode == 0 else None

    def remote_head(self) -> str | None:
        """The remote ref's commit, with its objects fetched; no ref is updated."""
        oid = None
        try:
            for line in self._git("ls-remote", self.remote, self.ref).decode().splitlines():
                sha, _, name = line.partition("\t")
                if name == self.ref:
                    oid = sha
            if oid is not None and self._run("cat-file", "-e", f"{oid}^{{commit}}").returncode:
                # An empty refmap stops configured fetch refspecs moving local refs.
                self._git("fetch", "--no-tags", "--quiet", "--no-write-fetch-head",
                          "--refmap=", self.remote, self.ref)
        except TaskEventError as exc:
            raise TaskEventUnavailableError(
                f"authoritative remote {self.remote!r} is unavailable for {self.ref} ({exc}); "
                "restore it, or declare [task_events] local = true for a single offline "
                "checkout") from exc
        return oid

    def tip(self) -> str | None:
        """The commit a new write must be based on: the remote's, else the local."""
        return self.remote_head() if self.remote else self.head()

    def _lines(self, oid: str) -> list[bytes]:
        data = self._git("cat-file", "blob", f"{oid}:{EVENTS_BLOB}")
        return [line for line in data.split(b"\n") if line]

    def read(self, oid: str | None = None) -> list[TaskEvent]:
        """The events at ``oid`` (default: the local ref), in log order."""
        oid = oid or self.head()
        if oid is None:
            return []
        return [_parse_line(line, f"{self.ref} line {number}")
                for number, line in enumerate(self._lines(oid), 1)]

    # -- write -----------------------------------------------------------
    def _is_ancestor(self, ancestor: str, descendant: str) -> bool:
        return self._run("merge-base", "--is-ancestor", ancestor, descendant).returncode == 0

    def _build(self, base: str | None,
               pending: Sequence[tuple[bytes, TaskEvent]]) -> str | None:
        """A child of ``base`` appending the ``pending`` lines it does not hold.

        ``base`` lines are kept verbatim. Returns ``base`` if nothing is new.
        """
        lines = self._lines(base) if base else []
        known = {}
        for line in lines:
            event = _parse_line(line, self.ref)
            known.setdefault(event.event_id, event.to_line())
        added = 0
        for line, event in pending:
            canonical = event.to_line()
            prior = known.get(event.event_id)
            if prior is None:
                known[event.event_id] = canonical
                lines.append(line)
                added += 1
            elif prior != canonical:
                raise TaskEventError(
                    f"event {event.event_id} is already recorded with different content")
        if not added:
            return base
        blob = self._git("hash-object", "-w", "--stdin",
                         data=b"".join(line + b"\n" for line in lines)).decode().strip()
        tree = self._git("mktree", data=f"100644 blob {blob}\t{EVENTS_BLOB}\n".encode()
                         ).decode().strip()
        parent = ("-p", base) if base else ()
        return self._git("commit-tree", tree, *parent,
                         "-m", f"task events: {self.plan} (+{added})").decode().strip()

    def fetch_ref(self) -> list[TaskEvent]:
        """The events a read must decide on; no ref is written or published.

        The authoritative remote's log, then the events only this clone holds
        that :meth:`sync` would publish. Without a remote, the local log.
        """
        if not self.remote:
            return self.read()
        tip = self.remote_head()
        publishable, _ = self._unpublished(tip, self.head())
        return (self.read(tip) if tip else []) + [event for _, event in publishable]

    def _unpublished(self, remote: str | None, local: str | None) -> tuple[list, list]:
        """``local``'s events ``remote`` lacks, as ``(publishable, superseded)``.

        Both are ``(line, event)`` pairs. An event is superseded when it moves a
        card that ``remote`` has moved since the two histories parted.
        """
        if local is None or local == remote or (remote and self._is_ancestor(local, remote)):
            return [], []
        published = {event.event_id: event for event in (self.read(remote) if remote else ())}
        mine = [(line, _parse_line(line, self.ref)) for line in self._lines(local)]
        held = {event.event_id for _, event in mine}
        moved = {event.task_id for key, event in published.items()
                 if key not in held and _moves_state(event)}
        publishable, superseded = [], []
        for line, event in mine:
            prior = published.get(event.event_id)
            if prior is None:
                stale = event.task_id in moved and _moves_state(event)
                (superseded if stale else publishable).append((line, event))
            elif prior.to_line() != event.to_line():
                raise TaskEventError(
                    f"event {event.event_id} is already recorded with different content")
        return publishable, superseded

    def _require_published(self, remote: str | None, local: str | None) -> None:
        publishable, superseded = self._unpublished(remote, local)
        if publishable or superseded:
            raise TaskEventRefusedError(
                f"{self.ref} holds {len(publishable) + len(superseded)} event(s) that "
                f"{self.remote} does not; reconcile them first with "
                f"`otto task-events sync --plan {self.plan}`")

    def preflight(self) -> None:
        """Refuse, before any irreversible effect, a write that could not be recorded.

        Checks the repository and, for a published ref, that the remote is
        reachable, accepts a push and holds everything this clone does. Nothing
        is written here or there.
        """
        if not self.in_repository():
            raise TaskEventError(f"{self.repo_dir} is not a git repository; "
                                 f"{self.ref} cannot be written")
        if not self.remote:
            return
        tip = self.remote_head()
        self._require_published(tip, self.head())
        # The empty tree exists in every repository without being written.
        probe = tip or self._git("hash-object", "-t", "tree", "--stdin").decode().strip()
        self._git("push", "--dry-run", "--porcelain", self.remote, f"{probe}:{self.ref}",
                  f"--force-with-lease={self.ref}:{tip or ''}")

    def _update_local(self, new: str, expected: str | None) -> None:
        """``git update-ref`` CAS; all zeros means the ref must not exist yet."""
        result = self._run("update-ref", self.ref, new, expected or "0" * len(new))
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip()
            if self.head() != expected:
                raise TaskEventConflictError(
                    f"{self.ref} moved under this writer; nothing was written ({detail})")
            raise TaskEventError(f"git update-ref failed for {self.ref}: {detail}")

    def _push(self, new: str, expected: str | None) -> None:
        # An empty lease value means the remote ref must not exist yet.
        result = self._run("push", "--porcelain", self.remote, f"{new}:{self.ref}",
                           f"--force-with-lease={self.ref}:{expected or ''}")
        if result.returncode == 0:
            return
        detail = (result.stdout + result.stderr).decode("utf-8", "replace").strip()
        current = self.remote_head()
        if current == new:
            return  # the remote took it; only the acknowledgement was lost
        if any(marker in detail for marker in _LOCK_REFUSALS) or current != expected:
            raise TaskEventConflictError(
                f"{self.ref} on {self.remote} moved under this writer; nothing was "
                f"written ({detail})")
        raise TaskEventError(f"git push failed for {self.ref}: {detail}")

    def append(self, events: Iterable[TaskEvent], *, expected: str | None) -> str:
        """One compare-and-swap append on top of ``expected`` (``None`` creates).

        With a remote, the remote ref must still equal ``expected``, this clone
        must hold no unpublished event, and the local ref follows the remote.
        Without one, the local ref must equal ``expected``. Returns the ref's new
        commit.
        """
        events = tuple(events)
        if not events:
            raise TaskEventError("append needs at least one event")
        for event in events:
            _validate_new(event)
            if event.plan != self.plan:
                raise TaskEventError(f"event for plan {event.plan!r} cannot go on {self.ref}")
        pending = [(event.to_line(), event) for event in events]
        if not self.remote:
            new = self._build(expected, pending)
            self._update_local(new, expected)
            return new
        local = self.head()
        self._require_published(expected, local)
        new = self._build(expected, pending)
        if new != expected:
            self._push(new, expected)
        elif self.remote_head() != expected:
            raise TaskEventConflictError(f"{self.ref} on {self.remote} moved under this writer")
        if new != local:
            try:
                self._update_local(new, local)
            except TaskEventConflictError:
                pass  # published; the next sync reconciles this clone's ref
        return new

    def append_with_retry(self, events: Iterable[TaskEvent], *,
                          check: Callable[[list[TaskEvent]], bool] | None = None,
                          attempts: int = 5) -> str | None:
        """:meth:`append` on the latest tip, re-reading after each lost race.

        ``check`` binds the write to the state it was decided on. It sees the
        events of exactly the tip each attempt swaps against, returns ``False``
        when nothing is left to record and raises when the write is no longer
        allowed. With a ``check``, events already recorded are a duplicate retry
        that writes nothing; both cases return ``None``. A duplicate matches in
        everything but its time; an id recorded with other content refuses.
        """
        events = tuple(events)
        for attempt in range(1, attempts + 1):
            tip = self.tip()
            if check is not None:
                current = self.read(tip) if tip else []
                # The first record of an id is the one every reader counts.
                recorded = {e.event_id: e for e in reversed(current)}
                for event in events:
                    prior = recorded.get(event.event_id)
                    if prior is not None and replace(prior, ts=event.ts) != event:
                        raise TaskEventRefusedError(
                            f"{self.ref}: event {event.event_id} is already recorded with "
                            "different content")
                if all(e.event_id in recorded for e in events) or not check(current):
                    return None
            try:
                return self.append(events, expected=tip)
            except TaskEventConflictError:
                if attempt == attempts:
                    raise
        raise TaskEventError("attempts must be at least 1")

    def sync(self, *, attempts: int = 5) -> str | None:
        """Reconcile the local ref, which the bridge reads, with the remote's.

        Events only this clone holds are published, except those that move a
        card the remote has moved since: they are never published, are kept under
        ``refs/otto/superseded/`` and raise :class:`TaskEventRefusedError` once
        the rest is reconciled.
        """
        if not self.remote:
            return self.head()
        for attempt in range(1, attempts + 1):
            local, remote = self.head(), self.remote_head()
            publishable, superseded = self._unpublished(remote, local)
            parked = None
            try:
                if not publishable and not superseded:
                    new = remote or local
                elif not superseded and (remote is None or self._is_ancestor(remote, local)):
                    new = local
                else:
                    new = self._build(remote, publishable)
                if new != remote:
                    self._push(new, remote)
                if superseded:
                    parked = f"{SUPERSEDED_PREFIX}{self.plan}/{local}"
                    self._git("update-ref", parked, local)
                if new != local:
                    self._update_local(new, local)
            except TaskEventConflictError:
                if attempt == attempts:
                    raise
                continue
            if parked:
                raise TaskEventRefusedError(
                    f"not published, because {self.remote} moved these cards since: "
                    + ", ".join(f"{event.kind} {event.task_id} ({event.event_id})"
                                for _, event in superseded)
                    + f"; the refused history is kept at {parked}")
            return new
        raise TaskEventError("attempts must be at least 1")


# --------------------------------------------------------------------------- #
# Projection
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TaskState:
    """One task's state as the log leaves it.

    ``done`` is ``None`` until a ``tick`` or ``untick`` is recorded, ``status``
    until an event carries a ``meta.status`` consistent with its kind or a typed
    verdict, and ``route`` is ``None`` without a standing override: readers then
    keep ``tasks.md``. ``status`` never changes whether a card is complete.
    ``verdict`` is the last typed review verdict, and ``review_consumed`` stays
    true once any event spends a review round, whatever later wording says.
    """

    task_id: str
    done: bool | None = None
    commit: str | None = None
    held: bool = False
    hold_reason: str | None = None
    route: str | None = None
    claimer: str | None = None
    board_ref: str | None = None
    last_event_ts: str | None = None
    status: str | None = None
    verdict: str | None = None
    review_consumed: bool = False


def card_generation(events: Sequence[TaskEvent], task_id: str,
                    repeat: tuple[str, str, Mapping[str, Any] | None] | None = None
                    ) -> str | None:
    """The card state a write builds on: the card's last event.

    Other cards' events never change it. ``repeat`` is the ``(actor, kind, meta)``
    of a write whose retry must name the generation it first saw, so its own
    landed event is passed over; another actor's write, however alike, is not.
    """
    for event in reversed(events):
        if event.task_id == task_id and (event.actor, event.kind, event.meta) != repeat:
            return event.event_id
    return None


def custody_refusal(state: "TaskState | None", kind: str, holder: str | None) -> str | None:
    """Why ``holder``'s ``claim`` or ``release`` cannot land on ``state``."""
    if state is None:
        return None
    if kind == "claim" and state.held:
        return f"task {state.task_id} is held" + (
            f": {state.hold_reason}" if state.hold_reason else "")
    if kind in ("claim", "release") and state.claimer not in (None, holder):
        return f"task {state.task_id} is claimed by {state.claimer}, not {holder}"
    return None


def project_task_states(events: Iterable[TaskEvent]) -> dict[str, TaskState]:
    """Fold ``events`` in log order; a repeated ``event_id`` counts once."""
    states: dict[str, TaskState] = {}
    for _ in fold_task_events(events, states):
        pass
    return states


def fold_task_events(events: Iterable[TaskEvent], states: dict[str, TaskState]):
    """Fold ``events`` into ``states`` in log order, yielding ``(event, state before, state
    after)`` of the task each moves; a repeated ``event_id`` is passed over."""
    seen: set[str] = set()
    for event in events:
        if event.event_id in seen:
            continue
        seen.add(event.event_id)
        meta = event.meta or {}
        state = states.get(event.task_id) or TaskState(event.task_id)
        changes: dict[str, Any] = {"last_event_ts": event.ts}
        status = meta.get("status")
        if not isinstance(status, str) or _BOX.match(status) is None:
            status = None
        spent = review_round(event)
        if spent is not None:
            changes["review_consumed"] = True
        if meta.get("verdict") in VERDICTS:
            changes["verdict"] = meta["verdict"]
            if status is None:
                status = spent
        if event.kind == "claim":
            changes["claimer"] = meta.get("holder") or event.actor
        elif event.kind == "release":
            changes["claimer"] = None
            # The custody note goes; a completion or a consumed round stays.
            current = state.status or ""
            if not state.done and not (is_consumed_hold(current) or REVIEWED.match(current)):
                changes["status"] = None
        elif event.kind == "tick":
            # A tick without a terminal receipt is only a claim of completion.
            if status is not None and _ACCEPTANCE.match(status):
                changes.update(done=True, commit=event.commit, status=status)
        elif event.kind == "untick":
            # A HOLD never completed anything, so reopening does not clear it.
            held = state.status if is_consumed_hold(state.status or "") else None
            changes.update(done=False, commit=None, status=held)
        elif event.kind == "hold":
            changes.update(held=True, hold_reason=event.reason)
        elif event.kind == "unhold":
            changes.update(held=False, hold_reason=None)
        elif event.kind == "route_override":
            changes["route"] = event.route or None
        elif event.kind == "board_ref":
            changes["board_ref"] = event.board
        # Only a tick records a ticked status; other wording stays open.
        if (event.kind != "tick" and status is not None and status.startswith("[ ]")
                and not changes.get("done", state.done)):
            changes["status"] = status
        states[event.task_id] = after = replace(state, **changes)
        yield event, state, after


# --------------------------------------------------------------------------- #
# Bridge to tasks.md readers
# --------------------------------------------------------------------------- #
def live_task_states(directory, plan: str, *, remote: str | None = None,
                     until: datetime | None = None) -> dict[str, TaskState] | None:
    """States from the event ref of the repository holding ``directory``.

    The local ref, or with ``remote`` the authoritative log fetched without
    writing any ref (:meth:`TaskEventStore.fetch_ref`), which raises when the
    remote is unavailable. ``None`` when there is nothing to overlay: no
    repository, no event, or a name that cannot name a ref. A ref that exists
    but cannot be read raises :class:`TaskEventError` rather than silently
    showing stale ``tasks.md``. ``until`` keeps only events recorded at or
    before that instant.
    """
    if not directory or not _PLAN.fullmatch(plan or "") or plan.endswith(".lock"):
        return None
    store = TaskEventStore(directory, plan, remote=remote)
    try:
        if remote and not store.in_repository():
            return None
        events = store.fetch_ref()
    except OSError:
        return None
    if not events:
        return None
    if until is not None:
        try:
            events = [e for e in events if datetime.fromisoformat(e.ts) <= until]
        except (TypeError, ValueError) as exc:
            raise TaskEventError(f"{store.ref}: unreadable task event ts: {exc}") from exc
    return project_task_states(events)


def overlay_progress(cell: str, state: TaskState, plan: str) -> str:
    """The recorded status; else ``cell`` unless a tick or untick disagrees with it.

    A recorded status only chooses the wording: whether the card is complete
    comes from a tick or untick, else from ``cell``.
    """
    checked = cell.lstrip().lower().startswith("[x]")
    done = checked if state.done is None else state.done
    if state.status is not None and state.status.startswith("[x]") == done:
        return state.status
    if done == checked:
        return cell
    commit = f" commit:{state.commit}" if state.done and state.commit else ""
    box = "[x]" if state.done else "[ ]"
    return f"{box}{commit} ({PROJECTION_MARKER} {REF_PREFIX}{plan})"


def overlay_brief_rows(rows: Mapping[str, dict], states: Mapping[str, TaskState],
                       plan: str) -> dict[str, dict]:
    """Overlay ``states`` onto :func:`otto.runtime.brief.parse_tasks_table` rows."""
    result = dict(rows)
    for task_id in result.keys() & states.keys():
        state, row = states[task_id], dict(result[task_id])
        if state.done is not None or state.status is not None:
            row["raw_status"] = overlay_progress(row["raw_status"], state, plan)
        if state.done is not None:
            row["done"] = state.done
        for key in ("commit", "route", "claimer", "board_ref"):
            value = getattr(state, key)
            if value:
                row[key] = value
        result[task_id] = row
    return result


def overlay_task_rows(rows: tuple[TaskRow, ...], states: Mapping[str, TaskState],
                      plan: str) -> tuple[TaskRow, ...]:
    """Overlay ``states`` onto :func:`otto.templates.read_task_rows` rows."""
    if not states:
        return rows
    return tuple(
        row if (state := states.get(row.task_id)) is None else replace(
            row, progress=overlay_progress(row.progress, state, plan),
            route=state.route or row.route)
        for row in rows)


def card_status(cell: str | None, state: TaskState | None, plan: str) -> str:
    """One card's current status: the event ref over the committed cell, if any."""
    cell = "[ ]" if cell is None else cell
    return cell if state is None else overlay_progress(cell, state, plan)


def _status_column_line(tasks_text: str) -> int | None:
    """The line of the first task table that commits a status column."""
    for header, line, _ in _tables(tasks_text):
        if header[0] in _TASK_HEADERS and STATUS_COLUMN in header:
            return line
    return None


def refuse_committed_execution_projections(
        tasks_text: str, path: str = "tasks.md", *, base_text: str | None = None,
        new_pack: bool = False) -> list[LocatedError]:
    """Refuse execution state newly committed into ``tasks.md``.

    Generated status is always refused. A ``Progress`` column is refused in a
    new pack, or when the base revision's table (``base_text``) had none; a
    historical pack keeps the column it already had.
    """
    errors = projection_violations(tasks_text, path)
    line = _status_column_line(tasks_text)
    if line is not None and (new_pack or (base_text is not None
                                          and _status_column_line(base_text) is None)):
        errors.append(LocatedError(SourceLocation(path, line), (
            f"new {STATUS_COLUMN} column: execution state lives on {REF_PREFIX}<plan>, "
            "not in tasks.md; remove the column and record it with "
            "`otto task-events emit`")))
    return errors


def projection_violations(tasks_text: str, path: str = "tasks.md") -> list[LocatedError]:
    """Refuse generated execution state committed into ``tasks.md``."""
    if PROJECTION_MARKER not in tasks_text:
        return []
    return [LocatedError(SourceLocation(path, number),
                         "generated task-event status must not be committed; execution "
                         f"state lives on {REF_PREFIX}<plan>")
            for number, line in enumerate(live_lines(tasks_text), 1)
            if PROJECTION_MARKER in line]
