"""LB-2: capture the managed-worker session tree while it is being created.

Task ``session-log-backup/LB-2`` ("Capture the session tree"). LB-1
(``otto.session_logs.inventory``) reconciles a *settled* tree and pins the
pack contract; this module is the *live* half. It subscribes to the OMP
child lifecycle before the first prompt and records each parent/child edge
the moment the launch event is seen, so the edge survives a transient child
that has already disappeared by the time anyone looks.

Sources, consumed read-only
---------------------------
* The lifecycle journal ``sessions/lifecycle.jsonl`` -- the ``type: launch``
  rows named in ``dev/releases/managed-workers/dispatch.md`` ("Launch"): the
  emitting parent session, the spawn ``call_id`` and ``slot``, the child
  ``file`` name, an optional ``name`` and the declared ``model`` route. The
  launch row is durable *intent*; the transcript is the effect.
* The child transcript, read with the reused LB-1 adapter
  :func:`otto.session_logs.inventory.read_session`, which owns the only native
  parser. A child's native session UUID is its file stem, so the identity is
  captured even when the reader refuses the bytes.

Design decisions
----------------
* **Capture intent immediately, verify the effect when it lands.**  ``record``
  writes the edge (with the child UUID taken from the file name) and only then
  refines it with the header and assistant-model evidence. A child that never
  produces a settled transcript is still a captured edge carrying an explicit
  gap, never a silent omission.
* **Identity is stable across replay.**  A record id is derived from
  ``(parent, call_id, slot)`` -- the dispatch identity from ``dispatch.md``,
  where one spawn call can produce several siblings distinguished by slot.
  Replaying the journal (a restart, a duplicated event) is idempotent: the same
  id is never appended twice, so a replayed launch can neither double-count a
  child nor mix two parents.
* **Gaps are first-class.**  Every edge carries ``complete`` and, when it is not
  whole, a ``gap`` reason: a missing child, a partial live tail, an
  unreadable/compacted transcript, a foreign workspace, a header/launch parent
  disagreement or a rotation. ``complete`` records the topology and bytes; the
  one *soft* gap, ``model-unknown``, leaves it true because a transcript with
  no assistant model is still a whole edge for the tree, only short of the
  model evidence. An edge that is not whole is never reported as a clean
  capture, and no gap reason hides an unrelated file.
* **No second reader, no unrelated files.**  Bytes are accepted only through
  ``read_session``; a session whose ``cwd`` lies outside the enrolled roots is
  classified ``foreign-file`` and is never counted as one of our children.
* **Restart resumes, it does not restart.**  The append-only capture journal is
  the durable state. :class:`SessionTreeCapture` replays it on construction, so
  a process restart continues the same capture (same ids, same gaps) instead of
  inventing a new generation; a later row for one record id supersedes the
  earlier one.

Everything here runs offline: no OMP binary, no live worker, no network. A real
19.6.1 ``session-transfer`` capture and a real ECS ``awslogs`` stream remain
open limits for LB-3/LB-4, recorded rather than claimed.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from ..hosts import omp_controller as controller
from .inventory import LIFECYCLE_NAME, SUPPORTED_VERSIONS, read_session

CAPTURE_SCHEMA = 1
CAPTURE_NAME = "capture.jsonl"

# Gap reasons. An edge with a gap is never a clean capture.
GAP_MISSING_CHILD = "missing-child"
GAP_PARTIAL_TAIL = "partial-tail"
GAP_COMPACTED = "compacted"
GAP_UNREADABLE = "unreadable"
GAP_FOREIGN_FILE = "foreign-file"
GAP_MIXED_PARENT = "mixed-parent"
GAP_ROTATED = "rotated"
GAP_MODEL_UNKNOWN = "model-unknown"

GAP_REASONS = (GAP_MISSING_CHILD, GAP_PARTIAL_TAIL, GAP_COMPACTED, GAP_UNREADABLE,
               GAP_FOREIGN_FILE, GAP_MIXED_PARENT, GAP_ROTATED, GAP_MODEL_UNKNOWN)


class CaptureError(ValueError):
    """A malformed launch event, an unusable capture journal or a bad version."""


def record_id(parent: str, call_id: str, slot: int) -> str:
    """The stable dispatch identity: one edge per (parent, call, slot)."""
    return hashlib.sha256(f"{parent}\x00{call_id}\x00{slot}".encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Events and edges.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LaunchEvent:
    """One ``type: launch`` row, normalised and validated."""

    parent: str
    call_id: str
    slot: int
    file: str
    name: str = ""
    model: str = ""
    sequence: int = 0

    @property
    def record_id(self) -> str:
        return record_id(self.parent, self.call_id, self.slot)

    @property
    def child(self) -> str:
        """The child's native session UUID -- its file stem, by construction."""
        return Path(self.file).stem


def _text(row, name):
    value = row.get(name)
    return value.strip() if isinstance(value, str) else ""


def parse_launch(row, *, sequence=0):
    """Validate one raw launch row into a :class:`LaunchEvent`."""
    if not isinstance(row, dict) or row.get("type") != "launch":
        raise CaptureError("launch event must be an object with type 'launch'")
    for field in ("parent", "call_id", "file"):
        if not _text(row, field):
            raise CaptureError(f"launch event needs a non-empty {field}")
    slot = row.get("slot")
    if isinstance(slot, bool) or not isinstance(slot, int) or slot < 0:
        raise CaptureError("launch event slot must be a non-negative integer")
    return LaunchEvent(parent=_text(row, "parent"), call_id=_text(row, "call_id"),
                       slot=slot, file=_text(row, "file"), name=_text(row, "name"),
                       model=_text(row, "model"), sequence=sequence)


@dataclass(frozen=True)
class CaptureEdge:
    """One captured parent/child edge with its completeness and gap."""

    record_id: str
    child: str
    parent: str
    call_id: str
    slot: int
    file: str
    name: str
    declared_model: str
    observed_model: str | None
    complete: bool
    gap: str | None

    def to_dict(self):
        return {
            "record_id": self.record_id, "child": self.child, "parent": self.parent,
            "call_id": self.call_id, "slot": self.slot, "file": self.file,
            "name": self.name, "declared_model": self.declared_model,
            "observed_model": self.observed_model, "complete": self.complete,
            "gap": self.gap,
        }

    @classmethod
    def from_dict(cls, row):
        if not isinstance(row, dict):
            raise CaptureError("capture row must be an object")
        gap = row.get("gap")
        if gap is not None and gap not in GAP_REASONS:
            raise CaptureError(f"unknown capture gap reason: {gap!r}")
        try:
            return cls(
                record_id=str(row["record_id"]), child=str(row["child"]),
                parent=str(row["parent"]), call_id=str(row["call_id"]),
                slot=int(row["slot"]), file=str(row["file"]), name=str(row.get("name", "")),
                declared_model=str(row.get("declared_model", "")),
                observed_model=row.get("observed_model"), complete=bool(row["complete"]),
                gap=gap)
        except (KeyError, TypeError, ValueError) as exc:
            raise CaptureError(f"malformed capture row: {exc}") from exc


@dataclass(frozen=True)
class CaptureTree:
    """A read-only view of the capture: edges, roots, gaps, foreign files."""

    version: str
    edges: tuple
    roots: tuple
    children: tuple
    gaps: tuple
    foreign: tuple
    replayed: int

    def children_of(self, parent):
        """Every captured child edge of one parent session, in capture order."""
        return tuple(edge for edge in self.edges if edge.parent == parent)

    def gap_for(self, edge_record_id):
        return next((gap for rid, gap in self.gaps if rid == edge_record_id), None)


# ---------------------------------------------------------------------------
# Live capture.
# ---------------------------------------------------------------------------

class SessionTreeCapture:
    """Durable, idempotent capture of the parent/child session tree.

    ``root`` is the worker home; ``sessions/lifecycle.jsonl`` is the source and
    ``sessions/capture.jsonl`` (or ``journal``) is the durable capture log.
    """

    def __init__(self, root, *, version, enrolled_roots=(), journal=None):
        if version not in SUPPORTED_VERSIONS:
            raise CaptureError(f"unsupported OMP version: {version!r}")
        self.version = version
        self.root = Path(root)
        self.sessions = self.root / "sessions"
        self.enrolled = tuple(Path(p).resolve() for p in enrolled_roots)
        self.capture_path = Path(journal) if journal is not None else self.sessions / CAPTURE_NAME
        self._edges = {}
        self._order = []
        self.replayed = 0
        if self.capture_path.exists():
            self._replay()

    # -- durable state ------------------------------------------------------
    def _replay(self):
        """Read the append-only log; a later row for one id supersedes earlier."""
        try:
            text = self.capture_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise CaptureError(f"unreadable capture journal: {exc}") from exc
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                edge = CaptureEdge.from_dict(json.loads(line))
            except CaptureError:
                raise
            except ValueError as exc:
                raise CaptureError(f"unreadable capture journal row: {exc}") from exc
            if edge.record_id not in self._order:
                self._order.append(edge.record_id)
            self._edges[edge.record_id] = edge

    def _append(self, edge):
        self.capture_path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(edge.to_dict(), sort_keys=True) + "\n"
        fd = os.open(self.capture_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        if edge.record_id not in self._order:
            self._order.append(edge.record_id)
        self._edges[edge.record_id] = edge

    # -- capture ------------------------------------------------------------
    def capture(self, events):
        """Record a batch of launch rows; return only the newly added edges."""
        added = []
        for sequence, row in enumerate(events):
            event = row if isinstance(row, LaunchEvent) else parse_launch(row, sequence=sequence)
            edge = self.record(event)
            if edge is not None:
                added.append(edge)
        return added

    def capture_journal(self):
        """Capture every launch row currently in ``sessions/lifecycle.jsonl``."""
        path = self.sessions / LIFECYCLE_NAME
        if not path.exists():
            return []
        events = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise CaptureError(f"unreadable lifecycle row: {exc}") from exc
            if isinstance(row, dict) and row.get("type") == "launch":
                events.append(row)
        return self.capture(events)

    def record(self, event):
        """Record one launch edge, idempotently. Returns the new edge or None.

        A replay of the same ``(parent, call_id, slot)`` adds nothing. A replay
        whose ``file`` changed is a **rotation**: the identity is preserved and
        the edge is rewritten with a ``rotated`` gap, never a second child.
        """
        if not isinstance(event, LaunchEvent):
            event = parse_launch(event)
        current = self._edges.get(event.record_id)
        if current is not None:
            self.replayed += 1
            if current.file != event.file and current.gap != GAP_ROTATED:
                rotated = CaptureEdge(
                    record_id=current.record_id, child=current.child, parent=current.parent,
                    call_id=current.call_id, slot=current.slot, file=current.file,
                    name=current.name, declared_model=current.declared_model,
                    observed_model=current.observed_model, complete=False, gap=GAP_ROTATED)
                self._append(rotated)
                return rotated
            return None
        edge = self._resolve(event)
        self._append(edge)
        return edge

    # -- resolution ---------------------------------------------------------
    def _resolve(self, event):
        path = self.sessions / event.file
        child = event.child
        if not path.exists():
            return self._edge(event, child, None, False, GAP_MISSING_CHILD)
        try:
            header, entries = read_session(path, child)
        except controller.ControllerError:
            return self._edge(event, child, None, False, self._refusal_gap(path))
        cwd = header.get("cwd")
        observed = _observed_model(entries)
        if cwd and not self._enrolled(cwd):
            return self._edge(event, str(header.get("id", child)), observed, False, GAP_FOREIGN_FILE)
        parent_in_header = header.get("parentSession")
        if parent_in_header and parent_in_header != event.parent:
            return self._edge(event, str(header.get("id", child)), observed, False, GAP_MIXED_PARENT)
        if observed is None:
            # Topology is whole; only the assistant-model evidence is absent.
            return self._edge(event, str(header.get("id", child)), None, True, GAP_MODEL_UNKNOWN)
        return self._edge(event, str(header.get("id", child)), observed, True, None)

    def _edge(self, event, child, observed, complete, gap):
        return CaptureEdge(record_id=event.record_id, child=child, parent=event.parent,
                           call_id=event.call_id, slot=event.slot, file=event.file,
                           name=event.name, declared_model=event.model,
                           observed_model=observed, complete=complete, gap=gap)

    def _refusal_gap(self, path):
        """Classify why the reused reader refused a transcript's bytes."""
        try:
            data = Path(path).read_bytes()
        except OSError:
            return GAP_UNREADABLE
        if not data.endswith(b"\n"):
            return GAP_PARTIAL_TAIL
        headers = 0
        for line in data.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("type") == "session":
                headers += 1
                if headers > 1:
                    return GAP_COMPACTED
        return GAP_UNREADABLE

    def _enrolled(self, cwd):
        try:
            resolved = Path(cwd).resolve()
        except OSError:
            return True
        return any(resolved == base or base in resolved.parents for base in self.enrolled)

    # -- view ---------------------------------------------------------------
    def snapshot(self):
        edges = tuple(self._edges[rid] for rid in self._order)
        roots = []
        for edge in edges:
            if edge.parent not in roots:
                roots.append(edge.parent)
        children = tuple(edge.child for edge in edges if edge.gap != GAP_FOREIGN_FILE)
        gaps = tuple((edge.record_id, edge.gap) for edge in edges if edge.gap)
        foreign = tuple(edge.record_id for edge in edges if edge.gap == GAP_FOREIGN_FILE)
        return CaptureTree(version=self.version, edges=edges, roots=tuple(roots),
                           children=children, gaps=gaps, foreign=foreign, replayed=self.replayed)


def _observed_model(entries):
    """The distinct assistant models seen on one child transcript, or None."""
    seen = []
    for entry in entries:
        message = entry.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        model = message.get("model") or entry.get("model")
        if isinstance(model, str) and model.strip() and model.strip() not in seen:
            seen.append(model.strip())
    return ", ".join(seen) if seen else None
