"""Append-only per-plan task events on ``refs/otto/tasks/<plan>``.

Execution state (claims, ticks, holds, route overrides, board links, evidence)
changes far more often than the plan does, so it lives on its own Git ref
instead of in committed ``tasks.md`` edits or a rewrite-on-save document.

A card's status (the cell ``tasks.md`` historically kept under ``Progress``) is
the event field ``meta.status``. New packs have no ``Progress`` column; a pack
that still has one is read as the starting value until an event overrides it.

* **One ref per plan, one blob.** The ref's tip is a commit whose tree holds
  ``events.jsonl``; each write is a child commit that appends lines. Existing
  lines are copied byte for byte, so unknown fields and unknown kinds written by
  a newer Otto survive every later write.
* **Compare-and-swap only.** Without a remote a write is
  ``git update-ref <ref> <new> <expected>``; with a remote it is
  ``git push <remote> <new>:<ref> --force-with-lease=<ref>:<expected>``. A ref
  that moved raises :class:`TaskEventConflictError` and nothing is written.
  :meth:`TaskEventStore.append_with_retry` re-reads the tip and appends again,
  deduplicating by ``event_id``.
* **Log order is the order of record.** :func:`project_task_states` folds the log
  in the order the compare-and-swap accepted it, never by clock time.

Readers overlay the local ref onto ``tasks.md`` when it exists
(:func:`live_task_states`) and behave as before when it does not. Status
generated from a bare tick carries :data:`PROJECTION_MARKER`;
:func:`refuse_committed_execution_projections` refuses it, and a new committed
``Progress`` column, in ``tasks.md``.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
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
    "PROJECTION_MARKER",
    "TaskEventError",
    "TaskEventConflictError",
    "TaskEvent",
    "TaskState",
    "TaskEventStore",
    "new_event",
    "project_task_states",
    "live_task_states",
    "overlay_progress",
    "overlay_brief_rows",
    "overlay_task_rows",
    "card_status",
    "projection_violations",
    "refuse_committed_execution_projections",
]

SCHEMA_VERSION = 1
REF_PREFIX = "refs/otto/tasks/"
EVENTS_BLOB = "events.jsonl"
KINDS = ("claim", "release", "tick", "untick", "hold", "unhold",
         "route_override", "board_ref", "evidence")
#: The committed column the event ref replaces.
STATUS_COLUMN = "Progress"
#: Written into every status cell generated from an event ref.
PROJECTION_MARKER = "otto:task-event-projection"

_PLAN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*")
_TASK = re.compile(r"[A-Za-z0-9][\w.\-]*")
_COMMIT = re.compile(r"[0-9a-f]{7,64}")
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
    status = (event.meta or {}).get("status")
    if status is not None and (not isinstance(status, str) or not status.strip()
                               or any(c in status for c in "\r\n|")):
        raise TaskEventError("task event meta.status must be one nonempty table cell")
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
    """One plan's event ref in ``repo_dir``, optionally shared through ``remote``."""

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
    def head(self) -> str | None:
        """The local ref's commit, or ``None`` when the ref does not exist here."""
        result = self._run("rev-parse", "--verify", "--quiet", f"{self.ref}^{{commit}}")
        return result.stdout.decode().strip() if result.returncode == 0 else None

    def remote_head(self) -> str | None:
        """The remote ref's commit, with its objects fetched; no ref is updated."""
        oid = None
        for line in self._git("ls-remote", self.remote, self.ref).decode().splitlines():
            sha, _, name = line.partition("\t")
            if name == self.ref:
                oid = sha
        if oid is not None and self._run("cat-file", "-e", f"{oid}^{{commit}}").returncode:
            self._git("fetch", "--no-tags", "--quiet", "--no-write-fetch-head",
                      self.remote, self.ref)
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

    def _build(self, base: str | None, local: str | None,
               events: Sequence[TaskEvent]) -> str | None:
        """A commit appending, to ``base``, unseen ``local`` events then ``events``.

        ``base`` lines are kept verbatim. ``local`` becomes a second parent when
        it holds history that ``base`` lacks. Returns ``base`` if nothing is new.
        """
        lines = self._lines(base) if base else []
        known = {}
        for line in lines:
            event = _parse_line(line, self.ref)
            known.setdefault(event.event_id, event.to_line())
        parents = [base] if base else []
        pending: list[tuple[bytes, TaskEvent]] = []
        if local and local != base and not (base and self._is_ancestor(local, base)):
            parents.append(local)
            pending += [(line, _parse_line(line, self.ref)) for line in self._lines(local)]
        pending += [(event.to_line(), event) for event in events]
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
        if not added and len(parents) <= 1:
            return base
        blob = self._git("hash-object", "-w", "--stdin",
                         data=b"".join(line + b"\n" for line in lines)).decode().strip()
        tree = self._git("mktree", data=f"100644 blob {blob}\t{EVENTS_BLOB}\n".encode()
                         ).decode().strip()
        args = ["commit-tree", tree]
        for parent in parents:
            args += ["-p", parent]
        args += ["-m", f"task events: {self.plan} (+{added})"]
        return self._git(*args).decode().strip()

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
        if any(marker in detail for marker in _LOCK_REFUSALS) or self.remote_head() != expected:
            raise TaskEventConflictError(
                f"{self.ref} on {self.remote} moved under this writer; nothing was "
                f"written ({detail})")
        raise TaskEventError(f"git push failed for {self.ref}: {detail}")

    def append(self, events: Iterable[TaskEvent], *, expected: str | None) -> str:
        """One compare-and-swap append on top of ``expected`` (``None`` creates).

        With a remote, the remote ref must still equal ``expected``; the local ref
        then follows it, keeping any events only this clone held. Without one, the
        local ref must equal ``expected``. Returns the ref's new commit.
        """
        events = tuple(events)
        if not events:
            raise TaskEventError("append needs at least one event")
        for event in events:
            _validate_new(event)
            if event.plan != self.plan:
                raise TaskEventError(f"event for plan {event.plan!r} cannot go on {self.ref}")
        if not self.remote:
            new = self._build(expected, None, events)
            self._update_local(new, expected)
            return new
        local = self.head()
        new = self._build(expected, local, events)
        if new != expected:
            self._push(new, expected)
        elif self.remote_head() != expected:
            raise TaskEventConflictError(f"{self.ref} on {self.remote} moved under this writer")
        try:
            self._update_local(new, local)
        except TaskEventConflictError:
            # Another writer in this clone moved the local ref. The remote write
            # already succeeded, so reconcile rather than report a lost write.
            self.sync()
        return new

    def append_with_retry(self, events: Iterable[TaskEvent], *, attempts: int = 5) -> str:
        """:meth:`append` on the latest tip, re-reading after each lost race."""
        events = tuple(events)
        for attempt in range(1, attempts + 1):
            try:
                return self.append(events, expected=self.tip())
            except TaskEventConflictError:
                if attempt == attempts:
                    raise
        raise TaskEventError("attempts must be at least 1")

    def sync(self) -> str | None:
        """Bring the remote's events into the local ref, which the bridge reads.

        Nothing is pushed; local-only events are kept and go out with the next
        append.
        """
        local = self.head()
        if not self.remote:
            return local
        remote = self.remote_head()
        if remote is None or remote == local or (local and self._is_ancestor(remote, local)):
            return local
        new = remote if local is None or self._is_ancestor(local, remote) \
            else self._build(remote, local, ())
        self._update_local(new, local)
        return new


# --------------------------------------------------------------------------- #
# Projection
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TaskState:
    """One task's state as the log leaves it.

    ``done`` is ``None`` until a ``tick``, ``untick`` or status is recorded,
    ``status`` until an event carries ``meta.status`` (a later tick, untick or
    release without one clears it), and ``route`` is ``None`` without a standing
    override: readers then keep ``tasks.md``.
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


def project_task_states(events: Iterable[TaskEvent]) -> dict[str, TaskState]:
    """Fold ``events`` in log order; a repeated ``event_id`` counts once."""
    states: dict[str, TaskState] = {}
    seen: set[str] = set()
    for event in events:
        if event.event_id in seen:
            continue
        seen.add(event.event_id)
        meta = event.meta or {}
        state = states.get(event.task_id) or TaskState(event.task_id)
        changes: dict[str, Any] = {"last_event_ts": event.ts}
        if event.kind == "claim":
            changes["claimer"] = meta.get("holder") or event.actor
        elif event.kind == "release":
            changes.update(claimer=None, status=None)
            if state.status is not None:  # its box came from the released status
                changes["done"] = None
        elif event.kind == "tick":
            changes.update(done=True, commit=event.commit, status=None)
        elif event.kind == "untick":
            changes.update(done=False, commit=None, status=None)
        elif event.kind == "hold":
            changes.update(held=True, hold_reason=event.reason)
        elif event.kind == "unhold":
            changes.update(held=False, hold_reason=None)
        elif event.kind == "route_override":
            changes["route"] = event.route or None
        elif event.kind == "board_ref":
            changes["board_ref"] = event.board
        status = meta.get("status")
        if isinstance(status, str):
            changes.update(status=status, done=status.lstrip().lower().startswith("[x]"))
        states[event.task_id] = replace(state, **changes)
    return states


# --------------------------------------------------------------------------- #
# Bridge to tasks.md readers
# --------------------------------------------------------------------------- #
def live_task_states(directory, plan: str, *,
                     until: datetime | None = None) -> dict[str, TaskState] | None:
    """States from the local event ref of the repository holding ``directory``.

    ``None`` when there is nothing to overlay: no repository, no ref, or a name
    that cannot name a ref. A ref that exists but cannot be read raises
    :class:`TaskEventError` rather than silently showing stale ``tasks.md``.
    ``until`` keeps only events recorded at or before that instant.
    """
    if not directory or not _PLAN.fullmatch(plan or "") or plan.endswith(".lock"):
        return None
    store = TaskEventStore(directory, plan)
    try:
        oid = store.head()
    except OSError:
        return None
    if oid is None:
        return None
    events = store.read(oid)
    if until is not None:
        try:
            events = [e for e in events if datetime.fromisoformat(e.ts) <= until]
        except (TypeError, ValueError) as exc:
            raise TaskEventError(f"{store.ref}: unreadable task event ts: {exc}") from exc
    return project_task_states(events)


def overlay_progress(cell: str, state: TaskState, plan: str) -> str:
    """The recorded status; else ``cell`` unless a tick or untick disagrees with it."""
    if state.status is not None:
        return state.status
    if state.done is None or state.done == cell.lstrip().lower().startswith("[x]"):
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
