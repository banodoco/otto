"""WR-2: the durable Git coordination ref for claims, custody leases, receipts.

Live coordination state -- the generation-fenced TTL claims a role holds, the
interactive Lead's 60-minute **custody lease** and the durable spent delivery
receipts -- lives on one dedicated Git ref (``refs/otto/coordination``) written
with a compare-and-swap conditional push, independent of PR-protected ``main``.
``tasks.md`` stays the authoritative record of planned work; this ref carries the
live execution state alone, so a host move or a lost push can neither reclaim an
active job by silence nor lose custody of one.

The rules, in order:

* **One document, one ref, one CAS.** The ref holds one canonical JSON document.
  A read is a read-only ``git ls-remote`` + ``fetch`` against the configured
  remote; a write is ``git push ... --force-with-lease=<ref>:<expected>``, which
  the remote refuses unless its ref still equals the value this writer based on.
  The ref's root tree may carry more than one named sub-document -- the WR-2
  document (:data:`DEFAULT_BLOB`) and the runtime authority's
  (:data:`RUNTIME_BLOB`) -- and every write rebuilds the tree it just read, so one
  push moves both and a writer never drops a sibling it did not touch. There is
  no second ref and no second store: two documents, one compare-and-swap. The
  ref read and the one conditional push are the dependency-free leaf
  :class:`otto.core.git_cas.GitTreeCas` -- the same transport
  :mod:`otto.runtime.github_authority` writes the runtime document through -- so
  this module keeps its document, its ref and its refusals and no second spelling
  of the transport.
* **The ref lives *below* the namespace, never at its root.** The one ref is
  :data:`DOCUMENT_REF` (``refs/otto/coordination/document``), a child of
  :data:`REF_ROOT`. A ref equal to ``refs/otto/coordination`` itself is a *file*
  on a conventional Git ref store, so the P4-5a per-schedule refs
  (``refs/otto/coordination/schedules/<schedule_id>``) and it cannot coexist:
  whichever is written second is refused by Git *after* the caller believed it
  had fenced. :meth:`CoordinationStore.assert_namespace_free` therefore proves the
  namespace clear read-only, *before* the first write, and
  :func:`ref_namespace_collisions` names the exact pair -- and
  :func:`migrate_ref` moves a document off the bare legacy ref, losslessly.
* **A slot is spent by key, not by generation.** One atomic reservation of a
  ``(schedule_id, canonical UTC slot)`` -- :class:`DispatchIntent`, carrying the
  durable ``operation_id`` and marker schema -- precedes dispatch, and the
  ``generation`` fences *ownership* alone. A takeover moves ownership at the next
  generation within the same key and never re-opens the slot, so no holder at any
  generation can launch one slot twice; only ``deferred_no_launch`` carrying
  ``no_launch_evidence`` may be retried, and ``ambiguous`` fails closed as
  :data:`REQUIRES_RECONCILIATION`.
* **A lost push refuses, never overwrites.** A CAS mismatch -- including a lost
  custody take -- raises :class:`CoordinationConflict` and changes nothing; the
  caller re-reads and retries. Nothing is force-pushed unconditionally.
* **A dispatcher's board position is durable, not local.** Each route records its
  run cursor -- the run it reads and the last board message/comment id it has
  handled -- on the same document, keyed by route (:class:`RouteCursor`), so a
  host move resumes exactly after the last handled message instead of replaying
  one or skipping it. A replay at the recorded position writes nothing and an
  advance behind it is refused: a cursor never rewinds silently. The read path
  itself is :class:`RoutePosition`: a route's position is *asked of the ref*
  every time, never carried beside it, so the seam holds no local state a host
  move could lose or a second writer could make stale.
* **The lease is reused, not re-implemented.** Claims and the custody lease are
  :class:`otto.wake.Lease` records -- the same generation fence, TTL and field
  whitelist -- taken and released through :func:`otto.wake.plan_acquire`, the one
  home of the acquire rule.
* **An expired custody lease reverts on evidence.** The sweep hands custody to the
  fallback Lead at the next generation and renders the handoff through
  :mod:`otto.hosts.issue_handoff`; custody moves on a deadline, never a guess.
* **No board is ever the store.** A claim, a lease or a ``READY`` count is never
  read from, or written to, an issue comment.

Focused proof lives in ``tests/test_coordination.py``.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping

from . import wake
from .core.git_cas import (
    DEFAULT_MIRROR_REF,
    GitCasConflict,
    GitCasRefused,
    GitTreeCas,
    canonical_utc_slot,
    ref_ancestors,
    ref_namespace_collisions,
)
from .hosts import issue_handoff

__all__ = [
    "SCHEMA",
    "DEFAULT_REF",
    "DOCUMENT_REF",
    "REF_ROOT",
    "DEFAULT_BLOB",
    "RUNTIME_BLOB",
    "CUSTODY_ROLE",
    "CUSTODY_TTL_SECONDS",
    "MIRROR_REF",
    "MARKER_SCHEMA",
    "RESERVED",
    "DISPATCHED",
    "COMPLETED",
    "FAILED",
    "DEFERRED_NO_LAUNCH",
    "AMBIGUOUS",
    "SPENT_STATES",
    "DISPATCH_STATES",
    "REQUIRES_RECONCILIATION",
    "CoordinationRefused",
    "CoordinationConflict",
    "canonical_utc_slot",
    "slot_key",
    "ref_ancestors",
    "ref_namespace_collisions",
    "DispatchIntent",
    "DispatchDecision",
    "RouteCursor",
    "CoordinationDocument",
    "CustodyRevert",
    "CoordinationStore",
    "RoutePosition",
    "migrate_ref",
]

#: The coordination document's schema, refused when it is anything else.
SCHEMA = 1

#: The ref namespace the one Git CAS owns, under ``refs/otto/`` so it never
#: collides with a branch and is never PR-protected. Every coordination ref --
#: this document and P4-5a's ``schedules/<schedule_id>`` fences -- lives below it.
REF_ROOT = "refs/otto/coordination"
#: The ref the coordination document lives on: a *child* of :data:`REF_ROOT`, so
#: it coexists with the per-schedule refs on a conventional Git ref store.
DOCUMENT_REF = "refs/otto/coordination/document"
#: The legacy ref the document lived on before the namespace was nested. A ref
#: here is a file where :data:`DOCUMENT_REF` needs a directory, so the two can
#: never both exist; :func:`migrate_ref` moves a document off it, losslessly.
DEFAULT_REF = "refs/otto/coordination"
#: The blob the coordination document is written as, at the ref's root tree.
DEFAULT_BLOB = "coordination.json"
#: The blob the runtime authority's document is written as, at the *same* ref's
#: root tree. One ref, one CAS, two named sub-documents -- never two stores.
RUNTIME_BLOB = "runtime.json"
#: The local ref the disposable mirror fetches the remote ref into: one spelling
#: for every ref, owned by the shared CAS leaf.
MIRROR_REF = DEFAULT_MIRROR_REF

#: The marker schema of the durable creation intent, refused when it is anything
#: else. The intent is persisted *before* the launch POST, so a crash between the
#: write and the POST is a slot that may not have run -- never a free slot.
MARKER_SCHEMA = 1

#: The states one ``(schedule_id, canonical UTC slot)`` moves through. The
#: durable intent is written ``reserved`` (before the POST), then ``dispatched``
#: once the POST is known to have been sent, then a terminal outcome.
RESERVED = "reserved"
DISPATCHED = "dispatched"
COMPLETED = "completed"
#: A run whose launch is known to have failed before any process existed.
FAILED = "failed"
#: The one state that carries proof nothing ran; the only state a retry may act on.
DEFERRED_NO_LAUNCH = "deferred_no_launch"
#: A crash whose outcome cannot be read back: the slot may or may not have run.
AMBIGUOUS = "ambiguous"

DISPATCH_STATES = frozenset({RESERVED, DISPATCHED, COMPLETED, FAILED, DEFERRED_NO_LAUNCH,
                             AMBIGUOUS})
#: The states a slot never leaves *whatever the generation*: uniqueness is the
#: key, not the fence, so a takeover cannot make any of these launchable again.
SPENT_STATES = frozenset({RESERVED, DISPATCHED, COMPLETED, FAILED, AMBIGUOUS})
#: What an ambiguous slot answers a would-be launcher: a reconciliation, never a
#: relaunch. Nothing in this module ever returns a launch for this state.
REQUIRES_RECONCILIATION = "REQUIRES_RECONCILIATION"

#: The role the interactive Lead's custody lease is held under.
CUSTODY_ROLE = "lead-custody"
#: How long a custody lease is good for when the caller says nothing: 60 minutes.
CUSTODY_TTL_SECONDS = 60 * 60.0

#: The refusal vocabulary is the shared CAS leaf's -- one transport, one set of
#: refusals, no second spelling of either: :class:`CoordinationRefused` refuses a
#: write the evidence does not authorise, :class:`CoordinationConflict` is the
#: compare-and-swap mismatch that moved the ref under this writer.
CoordinationRefused = GitCasRefused
CoordinationConflict = GitCasConflict


def _component(value: Any, name: str) -> str:
    """One nonempty, whitespace-free component of a document key."""
    text = wake._text(value, name)
    if any(character.isspace() for character in text):
        raise CoordinationRefused(f"{name} must not carry whitespace: {text!r}")
    return text


def slot_key(schedule_id: str, slot: str) -> str:
    """The one uniqueness key for a ``(schedule_id, canonical UTC slot)`` pair.

    Nothing else is part of it -- not the holder, not the generation. That is the
    invariant, and it is the reason no takeover can ever launch a spent slot twice.
    """
    return f"schedule:{_component(schedule_id, 'schedule_id')}@{canonical_utc_slot(slot)}"


def _cursor_component(value: Any, name: str) -> str:
    """One nonempty, whitespace-free cursor key component, in this seam's vocabulary."""
    try:
        return _component(value, name)
    except wake.WakeRefused as exc:
        raise CoordinationRefused(str(exc)) from exc


def _cursor_text(value: Any, name: str) -> str:
    """One nonempty cursor field, refused through this seam's own vocabulary."""
    try:
        return wake._text(value, name)
    except wake.WakeRefused as exc:
        raise CoordinationRefused(str(exc)) from exc


def _cursor_position(value: Any, name: str = "position") -> int:
    """The one board position a cursor records: a positive message/comment id."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise CoordinationRefused(f"a cursor {name} must be an integer >= 1")
    return value


@dataclass(frozen=True)
class DispatchIntent:
    """The durable creation intent for one ``(schedule_id, canonical UTC slot)``.

    The record *is* the reservation: it is written, atomically, **before** the
    launch POST, and carries the ``operation_id`` and :data:`MARKER_SCHEMA` that
    make the intent durable and recognisable. ``generation`` fences *ownership*
    only -- :meth:`key` fences uniqueness -- so a record at a later generation
    never re-opens a spent slot.
    """

    schedule_id: str
    slot: str
    operation_id: str
    holder: str
    generation: int = 1
    state: str = RESERVED
    marker_schema: int = MARKER_SCHEMA
    created_at: float = 0.0
    updated_at: float = 0.0
    no_launch_evidence: str | None = None

    def __post_init__(self) -> None:
        _component(self.schedule_id, "schedule_id")
        canonical_utc_slot(self.slot)
        _component(self.operation_id, "operation_id")
        _component(self.holder, "holder")
        if self.marker_schema != MARKER_SCHEMA:
            raise CoordinationRefused(
                f"dispatch marker schema {self.marker_schema!r} is not {MARKER_SCHEMA}")
        if self.state not in DISPATCH_STATES:
            raise CoordinationRefused(f"unknown dispatch state {self.state!r}")
        if isinstance(self.generation, bool) or not isinstance(self.generation, int) \
                or self.generation < 1:
            raise CoordinationRefused("a dispatch intent needs a generation >= 1")

    @property
    def key(self) -> str:
        return slot_key(self.schedule_id, self.slot)

    def spent(self) -> bool:
        """True when this key may never launch again, at any generation."""
        return self.state in SPENT_STATES

    def retryable(self) -> bool:
        """True only for ``deferred_no_launch`` carrying proof nothing ran."""
        return self.state == DEFERRED_NO_LAUNCH and bool(self.no_launch_evidence)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schedule_id": self.schedule_id,
            "slot": self.slot,
            "operation_id": self.operation_id,
            "holder": self.holder,
            "generation": self.generation,
            "state": self.state,
            "marker_schema": self.marker_schema,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "no_launch_evidence": self.no_launch_evidence,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "DispatchIntent":
        if not isinstance(data, Mapping):
            raise CoordinationRefused("a dispatch intent must be a mapping")
        extra = sorted(set(data) - set(cls.__dataclass_fields__))
        if extra:
            raise CoordinationRefused("a dispatch intent carries unexpected fields: "
                                      + ", ".join(extra))
        missing = [name for name in ("schedule_id", "slot", "operation_id", "holder")
                   if name not in data]
        if missing:
            raise CoordinationRefused("a dispatch intent is missing " + ", ".join(missing))
        return cls(**{name: data[name] for name in cls.__dataclass_fields__})


@dataclass(frozen=True)
class DispatchDecision:
    """What one slot may do next: the only launch authority this module grants."""

    key: str
    state: str
    may_launch: bool
    reason: str


@dataclass(frozen=True)
class RouteCursor:
    """One route's durable board position: the run and the last handled id.

    The record *is* the route's watermark, keyed by the route alone -- not by the
    holder, the session or the run -- so a fresh host that reads the ref and
    nothing else resumes after exactly the last handled message/comment. The
    position is compared *within one run*: naming a new ``run`` starts a fresh
    watermark (a retired assignment's messages are never replayed into its
    successor), while inside one run a cursor never moves backwards.
    """

    route: str
    run: str
    position: int
    updated_at: float = 0.0

    def __post_init__(self) -> None:
        _cursor_component(self.route, "route")
        _cursor_text(self.run, "run")
        _cursor_position(self.position)
        try:
            wake._number(self.updated_at, "updated_at")
        except wake.WakeRefused as exc:
            raise CoordinationRefused(str(exc)) from exc

    def to_dict(self) -> dict[str, Any]:
        return {"route": self.route, "run": self.run, "position": self.position,
                "updated_at": self.updated_at}

    @classmethod
    def from_dict(cls, data: Any) -> "RouteCursor":
        if not isinstance(data, Mapping):
            raise CoordinationRefused("a route cursor must be a mapping")
        extra = sorted(str(name) for name in set(data) - set(cls.__dataclass_fields__))
        if extra:
            raise CoordinationRefused("a route cursor carries unexpected fields: "
                                      + ", ".join(extra))
        missing = [name for name in ("route", "run", "position") if name not in data]
        if missing:
            raise CoordinationRefused("a route cursor is missing " + ", ".join(missing))
        return cls(**{name: data[name] for name in cls.__dataclass_fields__})


@dataclass(frozen=True)
class CoordinationDocument:
    """The one document the coordination ref holds.

    ``claims`` maps a role to its live :class:`otto.wake.Lease`; ``custody`` is
    the interactive Lead's 60-minute lease (or ``None``); ``receipts`` are the
    durable spent delivery IDs; ``reservations`` maps a
    :func:`slot_key` to its :class:`DispatchIntent`; ``cursors`` maps a route to
    its durable :class:`RouteCursor`. ``generation`` is the ref's own monotonic
    counter, bumped on every accepted push, so two writers can be told apart.

    ``cursors`` is *additive and optional*: a document written before it existed
    parses with no cursors, so :data:`SCHEMA` is unchanged and an older reader
    that ignores the key reads the same document it always did.
    """

    generation: int = 0
    claims: Mapping[str, wake.Lease] = field(default_factory=dict)
    custody: wake.Lease | None = None
    receipts: tuple[str, ...] = ()
    reservations: Mapping[str, DispatchIntent] = field(default_factory=dict)
    cursors: Mapping[str, RouteCursor] = field(default_factory=dict)
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "generation": self.generation,
            "claims": {role: lease.to_dict() for role, lease in sorted(self.claims.items())},
            "custody": None if self.custody is None else self.custody.to_dict(),
            "receipts": list(self.receipts),
            "reservations": {key: intent.to_dict()
                             for key, intent in sorted(self.reservations.items())},
            "cursors": {route: cursor.to_dict()
                        for route, cursor in sorted(self.cursors.items())},
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "CoordinationDocument":
        if not isinstance(data, Mapping):
            raise CoordinationRefused("a coordination document must be a mapping")
        if data.get("schema") != SCHEMA:
            raise CoordinationRefused(
                f"a coordination document must be schema {SCHEMA}")
        raw_claims = data.get("claims") or {}
        if not isinstance(raw_claims, Mapping):
            raise CoordinationRefused("coordination claims must be a mapping")
        claims = {}
        for role, record in raw_claims.items():
            try:
                lease = wake.Lease.from_dict(record)
            except wake.WakeRefused as exc:
                raise CoordinationRefused(f"coordination claim {role!r}: {exc}") from exc
            if lease.role != role:
                raise CoordinationRefused(
                    f"claim keyed {role!r} names role {lease.role!r}")
            claims[role] = lease
        custody = data.get("custody")
        if custody in (None, {}):
            custody = None
        else:
            try:
                custody = wake.Lease.from_dict(custody)
            except wake.WakeRefused as exc:
                raise CoordinationRefused(f"coordination custody: {exc}") from exc
        raw_receipts = data.get("receipts") or ()
        if not isinstance(raw_receipts, (list, tuple)) or any(
                not isinstance(item, str) or not item for item in raw_receipts):
            raise CoordinationRefused("coordination receipts must be nonempty strings")
        raw_reservations = data.get("reservations") or {}
        if not isinstance(raw_reservations, Mapping):
            raise CoordinationRefused("coordination reservations must be a mapping")
        reservations = {}
        for key, record in raw_reservations.items():
            intent = DispatchIntent.from_dict(record)
            if intent.key != key:
                raise CoordinationRefused(
                    f"reservation keyed {key!r} names slot {intent.key!r}")
            reservations[key] = intent
        raw_cursors = data.get("cursors") or {}
        if not isinstance(raw_cursors, Mapping):
            raise CoordinationRefused("coordination cursors must be a mapping")
        cursors = {}
        for route, record in raw_cursors.items():
            cursor = RouteCursor.from_dict(record)
            if cursor.route != route:
                raise CoordinationRefused(
                    f"cursor keyed {route!r} names route {cursor.route!r}")
            cursors[route] = cursor
        generation = data.get("generation", 0)
        if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
            raise CoordinationRefused("coordination generation must be a nonnegative integer")
        updated = data.get("updated_at", 0.0)
        if isinstance(updated, bool) or not isinstance(updated, (int, float)):
            raise CoordinationRefused("coordination updated_at must be a number")
        return cls(generation=generation, claims=claims, custody=custody,
                   receipts=tuple(raw_receipts), reservations=reservations,
                   cursors=cursors, updated_at=float(updated))


@dataclass(frozen=True)
class CustodyRevert:
    """The verdict of one sweep: custody moved on evidence, with its handoff."""

    previous: wake.Lease
    holder: str
    lease: wake.Lease
    ref: str
    handoff: str


class CoordinationStore:
    """One workspace's durable coordination ref, read from and written to Git.

    ``remote`` is the configured remote (a path or URL); ``ref`` is the
    coordination ref; ``board`` names the issue board a reverted custody is
    announced on, for the handoff's identity only -- this store writes no comment.
    """

    def __init__(self, remote: str, *, ref: str = DEFAULT_REF, blob: str = DEFAULT_BLOB,
                 board: str | None = None) -> None:
        self.remote = wake._text(remote, "remote")
        self.ref = wake._text(ref, "ref")
        self.blob = wake._text(blob, "blob")
        self.board = board
        #: The one shared CAS leaf carries the transport; this store keeps its
        #: document schema, its ref and its refusals, and nothing else.
        self._cas = GitTreeCas(self.remote, ref=self.ref, error=CoordinationRefused,
                               conflict=CoordinationConflict)
        #: The sibling blobs the last read found at this ref, carried into the
        #: write that follows so no sub-document is dropped by a write that did
        #: not touch it.
        self._siblings: dict[str, bytes] = {}

    @property
    def _mirror(self) -> Path | None:
        """The disposable mirror this store reads and writes through, once opened."""
        return self._cas.mirror

    def close(self) -> None:
        """Drop the disposable mirror. The store holds no other local state."""
        self._cas.close()

    # -- read ------------------------------------------------------------
    def list_refs(self) -> list[str]:
        """Every ref name the remote advertises, sorted -- read-only, no objects fetched.

        The whole advertisement is read, not just this ref, because the collision
        this guards against is between *siblings* and their shared ancestor path.
        """
        return self._cas.list_refs()

    def assert_namespace_free(self, ref: str | None = None) -> None:
        """Refuse when the remote already holds a ref that collides with ``ref``.

        A loose Git ref is a file, so ``refs/otto/coordination`` and any child of
        it cannot both exist. Proved read-only, *before* the first write, so a
        namespace collision is a refusal with nothing written rather than a first
        write that silently makes the second impossible.
        """
        self._cas.assert_namespace_free(None if ref is None else wake._text(ref, "ref"))

    def read_raw(self, ref: str | None = None) -> tuple[str | None, dict[str, bytes]]:
        """Read one ref's whole root tree as ``{blob name: bytes}``, read-only.

        The ref sha is the ETag: it moves on every accepted push, so it is the one
        compare-and-swap token, and the tree is read whole so a writer can rebuild
        it without dropping a sibling blob it did not touch.
        """
        return self._cas.read_tree(ref)

    def _parse(self, blobs: Mapping[str, bytes]) -> CoordinationDocument:
        payload = blobs.get(self.blob)
        if payload is None:
            if blobs:
                raise CoordinationRefused(f"{self.ref} does not carry {self.blob}")
            return CoordinationDocument()
        try:
            parsed = json.loads(payload.decode("utf-8"))
        except ValueError as exc:
            raise CoordinationRefused(f"the coordination document is not readable JSON: {exc}")
        return CoordinationDocument.from_dict(parsed)

    def read(self) -> CoordinationDocument:
        """Read the ref read-only; an absent ref is an empty document."""
        return self._parse(self.read_raw()[1])

    # -- write -----------------------------------------------------------
    def write_raw(self, blobs: Mapping[str, bytes], *, expected: str | None,
                  ref: str | None = None, message: str = "coordination: document") -> str:
        """CAS-push one ref's whole root tree; refuse (never overwrite) if it moved.

        ``expected`` is the sha this writer based its tree on -- ``None`` means
        "the ref must still not exist". The push leases on it, so a tree that moved
        under this writer raises :class:`CoordinationConflict` and changes nothing.
        """
        return self._cas.write_tree(blobs, expected=expected, ref=ref, message=message)

    def _push(self, document: CoordinationDocument, *, expected: str | None) -> str:
        """CAS-push ``document`` at this ref, preserving every sibling blob.

        The siblings come from the read that produced ``document`` (kept in
        ``self._siblings``), so one compare-and-swap moves this document and
        carries every other sub-document it did not touch -- and the lease on
        ``expected`` still refuses a write whose ref moved underneath it.
        """
        payload = json.dumps(document.to_dict(), sort_keys=True, indent=2).encode("utf-8")
        return self.write_raw({**self._siblings, self.blob: payload}, expected=expected,
                              message=f"coordination: generation {document.generation}")

    def _load(self) -> tuple[str | None, CoordinationDocument]:
        """Read the ref's sha and document together, for one CAS write.

        The ref's sibling blobs -- the runtime authority's sub-document beside this
        one -- are kept in ``self._siblings`` for the write that follows, so one
        write preserves every sub-document it did not touch without a second read.
        """
        sha, blobs = self.read_raw()
        self._siblings = {name: payload for name, payload in blobs.items()
                          if name != self.blob}
        return sha, self._parse(blobs)

    # -- claims ----------------------------------------------------------
    def acquire_claim(self, role: str, session: str, account: str, wake_id: str, *,
                      now: float, ttl_seconds: float = wake.DEFAULT_TTL_SECONDS,
                      wake_generation: int = 1, predecessor_health: Any = None) -> wake.Lease:
        """Join a role's claim, or refuse with the reason (one CAS write)."""
        sha, doc = self._load()
        current = doc.claims.get(role)
        lease = self._plan_acquire(current, role=role, session=session, account=account,
                                   wake_id=wake_id, now=now, ttl_seconds=ttl_seconds,
                                   wake_generation=wake_generation,
                                   predecessor_health=predecessor_health)
        new = replace(doc, generation=doc.generation + 1,
                      claims={**doc.claims, role: lease}, updated_at=now)
        self._push(new, expected=sha)
        return lease

    def renew_claim(self, lease: wake.Lease, *, now: float,
                    ttl_seconds: float | None = None) -> wake.Lease:
        """Extend one live claim, refusing a stale or expired holder."""
        sha, doc = self._load()
        renewed = self._renew(doc.claims.get(lease.role), lease, now=now, ttl_seconds=ttl_seconds)
        new = replace(doc, generation=doc.generation + 1,
                      claims={**doc.claims, lease.role: renewed}, updated_at=now)
        self._push(new, expected=sha)
        return renewed

    def release_claim(self, lease: wake.Lease, *, now: float) -> wake.Lease:
        """Give up one held claim, refusing a superseded holder."""
        sha, doc = self._load()
        current = self._fence(doc.claims.get(lease.role), lease)
        released = replace(current, released_at=now)
        new = replace(doc, generation=doc.generation + 1,
                      claims={**doc.claims, lease.role: released}, updated_at=now)
        self._push(new, expected=sha)
        return released

    # -- custody ---------------------------------------------------------
    def take_custody(self, holder: str, *, now: float, account: str | None = None,
                     ttl_seconds: float = CUSTODY_TTL_SECONDS,
                     wake_id: str = "custody") -> wake.Lease:
        """Take the interactive Lead's custody lease, or refuse if one is live."""
        sha, doc = self._load()
        current = doc.custody
        if (current is not None and current.live(now)
                and not (current.session == holder and current.account == (account or holder))):
            raise CoordinationRefused(
                f"custody of {CUSTODY_ROLE} is held by {current.session!r} until "
                f"{current.expires_at:.0f}; a live custody is never overwritten")
        lease = self._plan_acquire(current, role=CUSTODY_ROLE, session=holder,
                                   account=account or holder, wake_id=wake_id, now=now,
                                   ttl_seconds=ttl_seconds)
        new = replace(doc, generation=doc.generation + 1, custody=lease, updated_at=now)
        self._push(new, expected=sha)
        return lease

    def renew_custody(self, lease: wake.Lease, *, now: float,
                      ttl_seconds: float | None = None) -> wake.Lease:
        """Heartbeat-renew the custody lease, refusing a stale or expired holder."""
        sha, doc = self._load()
        renewed = self._renew(doc.custody, lease, now=now, ttl_seconds=ttl_seconds)
        new = replace(doc, generation=doc.generation + 1, custody=renewed, updated_at=now)
        self._push(new, expected=sha)
        return renewed

    def release_custody(self, lease: wake.Lease, *, now: float) -> wake.Lease:
        """Release the custody lease, refusing a superseded holder."""
        sha, doc = self._load()
        current = self._fence(doc.custody, lease)
        released = replace(current, released_at=now)
        new = replace(doc, generation=doc.generation + 1, custody=released, updated_at=now)
        self._push(new, expected=sha)
        return released

    def sweep_expired_custody(self, *, now: float, fallback: str,
                              fallback_account: str | None = None,
                              board: str | None = None) -> CustodyRevert | None:
        """Revert an expired custody to the fallback Lead, with a rendered handoff.

        Returns ``None`` while custody is held, absent or already released (an
        explicitly released lease is not an expiry); otherwise hands custody to
        ``fallback`` at the next generation and returns the revert and its
        :func:`otto.hosts.issue_handoff.render_handoff` fragment. The reverted
        lease's account defaults to ``fallback`` itself, so ``take_custody`` by
        that same holder is admitted rather than refused.
        """
        sha, doc = self._load()
        custody = doc.custody
        if custody is None or custody.released_at is not None or custody.live(now):
            return None
        holder = wake._text(fallback, "fallback")
        account = holder if fallback_account is None else wake._text(fallback_account, "fallback_account")
        reverted = wake.Lease(
            role=CUSTODY_ROLE, session=holder, account=account,
            generation=custody.generation + 1,
            wake_generation=custody.wake_generation, wake_id=custody.wake_id,
            acquired_at=now, ttl_seconds=custody.ttl_seconds, predecessor=custody.session)
        new = replace(doc, generation=doc.generation + 1, custody=reverted, updated_at=now)
        ref = self._push(new, expected=sha)
        handoff = self._render_revert(custody, reverted, board if board is not None else self.board, ref)
        return CustodyRevert(previous=custody, holder=reverted.session, lease=reverted,
                             ref=ref, handoff=handoff)

    # -- spent receipts --------------------------------------------------
    def record_delivery(self, delivery_id: str, *, now: float) -> bool:
        """Record a spent delivery once; ``True`` iff it was newly spent.

        A concurrent writer that won the race is not an error: the id is read
        back and reported as already spent.
        """
        delivery_id = wake._text(delivery_id, "delivery_id")
        sha, doc = self._load()
        if delivery_id in doc.receipts:
            return False
        new = replace(doc, generation=doc.generation + 1,
                      receipts=tuple(sorted({*doc.receipts, delivery_id})), updated_at=now)
        try:
            self._push(new, expected=sha)
        except CoordinationConflict:
            if delivery_id in self.read().receipts:
                return False
            raise
        return True

    def spent(self, delivery_id: str) -> bool:
        """True iff this delivery ID has already been spent on the ref."""
        return wake._text(delivery_id, "delivery_id") in self.read().receipts

    # -- dispatch ledger -------------------------------------------------
    def intent_for(self, schedule_id: str, slot: str) -> DispatchIntent | None:
        """The durable intent for one ``(schedule_id, canonical UTC slot)``, or ``None``."""
        return self.read().reservations.get(slot_key(schedule_id, slot))

    def reserve_dispatch(self, schedule_id: str, slot: str, *, holder: str,
                         operation_id: str, now: float,
                         takeover: bool = False,
                         expected_generation: int | None = None) -> tuple[DispatchIntent, bool]:
        """Reserve one ``(schedule_id, canonical UTC slot)`` atomically and return it.

        The intent -- ``operation_id`` and :data:`MARKER_SCHEMA` included -- is
        written **before** the launch POST, in one compare-and-swap, so a slot is
        never dispatched without a durable record of the intent that preceded it.
        The second return value is the launch authority: ``True`` only on the
        single reservation that created the key. Uniqueness is the key, so a
        second reservation is refused at *any* generation; ``takeover=True`` moves
        ownership within the same key (requiring the current ``expected_generation``)
        and returns ``False`` -- a takeover inspects and reconciles, it never
        launches the slot again.
        """
        key = slot_key(schedule_id, slot)
        sha, doc = self._load()
        holder = wake._text(holder, "holder")
        operation_id = wake._text(operation_id, "operation_id")
        current = doc.reservations.get(key)
        if current is not None:
            if not takeover:
                raise CoordinationRefused(
                    f"slot {key} is already spent ({current.state} by {current.holder!r} at "
                    f"generation {current.generation}); a reserved slot is never re-reserved")
            if expected_generation is None or current.generation != expected_generation:
                raise CoordinationRefused(
                    f"a takeover of {key} names generation {expected_generation!r} but the "
                    f"reservation is at generation {current.generation}; a stale takeover "
                    f"never moves ownership")
            intent = replace(current, holder=holder, operation_id=operation_id,
                             generation=current.generation + 1, updated_at=now)
            new = replace(doc, generation=doc.generation + 1,
                          reservations={**doc.reservations, key: intent}, updated_at=now)
            self._push(new, expected=sha)
            return intent, False
        intent = DispatchIntent(schedule_id=schedule_id, slot=slot, operation_id=operation_id,
                                holder=holder, generation=1, state=RESERVED,
                                created_at=now, updated_at=now)
        new = replace(doc, generation=doc.generation + 1,
                      reservations={**doc.reservations, key: intent}, updated_at=now)
        self._push(new, expected=sha)
        return intent, True

    def transition_intent(self, intent: DispatchIntent, state: str, *, now: float,
                          no_launch_evidence: str | None = None) -> DispatchIntent:
        """Move one reserved intent to ``state``, fenced on its holder and generation.

        An ``ambiguous`` outcome is terminal for this module: it is written once and
        no later call re-opens it, so a crash whose outcome cannot be read back
        fails closed rather than being auto-relaunched.
        """
        if state not in DISPATCH_STATES:
            raise CoordinationRefused(f"unknown dispatch state {state!r}")
        sha, doc = self._load()
        current = doc.reservations.get(intent.key)
        if current is None or current.generation != intent.generation \
                or current.holder != intent.holder:
            held = ("nothing" if current is None
                    else f"generation {current.generation} held by {current.holder!r}")
            raise CoordinationRefused(
                f"intent {intent.key} at generation {intent.generation} for "
                f"{intent.holder!r} was superseded by {held}; a superseded holder never acts")
        if current.state == AMBIGUOUS:
            raise CoordinationRefused(
                f"intent {intent.key} is ambiguous; it fails closed pending reconciliation "
                f"and is never moved by a later write")
        updated = replace(current, state=state, updated_at=now,
                          no_launch_evidence=(wake._text(no_launch_evidence, "no_launch_evidence")
                                              if no_launch_evidence else None))
        new = replace(doc, generation=doc.generation + 1,
                      reservations={**doc.reservations, intent.key: updated}, updated_at=now)
        self._push(new, expected=sha)
        return updated

    def plan_dispatch(self, schedule_id: str, slot: str) -> DispatchDecision:
        """What one slot may do next: the only launch authority this module grants.

        ``reserved``/``dispatched``/``completed``/``failed`` never launch again;
        ``ambiguous`` fails closed as :data:`REQUIRES_RECONCILIATION`; a
        ``deferred_no_launch`` carrying evidence is the one retry, and the same
        state *without* evidence is refused rather than retried.
        """
        key = slot_key(schedule_id, slot)
        intent = self.read().reservations.get(key)
        if intent is None:
            return DispatchDecision(key=key, state="unreserved", may_launch=True,
                                    reason="the slot is unclaimed; reserve it before dispatch")
        if intent.state == AMBIGUOUS:
            return DispatchDecision(
                key=key, state=intent.state, may_launch=False,
                reason=f"{REQUIRES_RECONCILIATION}: the launch outcome of generation "
                       f"{intent.generation} cannot be read back, so it is never relaunched")
        if intent.retryable():
            return DispatchDecision(
                key=key, state=intent.state, may_launch=True,
                reason=f"the slot never launched ({intent.no_launch_evidence}); a deferred "
                       f"retry is authorised")
        if intent.state == DEFERRED_NO_LAUNCH:
            return DispatchDecision(
                key=key, state=intent.state, may_launch=False,
                reason="a deferred retry requires no_launch_evidence; none was recorded")
        return DispatchDecision(
            key=key, state=intent.state, may_launch=False,
            reason=f"the slot is spent ({intent.state} by {intent.holder!r} at generation "
                   f"{intent.generation}); uniqueness is the key, not the generation")

    # -- route cursors ---------------------------------------------------
    def cursor(self, route: str) -> RouteCursor | None:
        """One route's durable board position, or ``None`` when it never advanced.

        A route that has never been advanced is an *answer*, not an error: the
        absence is what the ref says, and a fresh host reads it exactly as the
        host that never wrote one did.
        """
        return self.read().cursors.get(_cursor_component(route, "route"))

    def advance_cursor(self, route: str, *, run: str, position: int, now: float,
                       expected: int | None = None) -> RouteCursor:
        """Advance one route's cursor to ``position`` in ``run``, by one CAS push.

        ``expected`` is the position this writer based its advance on (``None``
        means it claims none): a writer whose ``expected`` no longer matches the
        ref raises :class:`CoordinationConflict` rather than moving a cursor the
        ref has already carried past it, and the push itself leases on the sha it
        read, so a writer that wins the race for the ref is refused the same way
        and nothing is overwritten. Three other moves are not plain advances:

        * a *replay* at the recorded position writes nothing, bumps no generation
          and errors not at all -- the same message is never handled twice;
        * a *rewind* inside the recorded run is refused, naming both positions,
          because a cursor never moves backwards silently;
        * a *new run* starts a fresh watermark: positions are compared within one
          run, so a successor is never fenced by its predecessor's board.
        """
        wanted = RouteCursor(route=route, run=run, position=position, updated_at=now)
        key = wanted.route
        sha, doc = self._load()
        current = doc.cursors.get(key)
        if expected is not None:
            observed = None if current is None else current.position
            if observed != expected:
                raise CoordinationConflict(
                    f"the cursor for {key!r} moved from position {expected!r} to "
                    f"{observed!r} under this writer; re-read the ref and retry")
        if current is not None and current.run == wanted.run:
            if wanted.position < current.position:
                raise CoordinationRefused(
                    f"the cursor for {key!r} is at position {current.position} in run "
                    f"{current.run!r}; {wanted.position} is behind it and a cursor never "
                    f"rewinds")
            if wanted.position == current.position:
                return current
        new = replace(doc, generation=doc.generation + 1,
                      cursors={**doc.cursors, key: wanted}, updated_at=now)
        try:
            self._push(new, expected=sha)
        except CoordinationConflict:
            # Another writer moved the ref first. A replayed advance -- its run
            # already at, or past, this position -- is not an error and is never
            # handled twice; anything else is refused and left to the caller.
            settled = self.read().cursors.get(key)
            if settled is not None and settled.run == wanted.run \
                    and settled.position >= wanted.position:
                return settled
            raise
        return wanted

    # -- the runtime authority's sibling document ------------------------
    def read_runtime(self) -> tuple[str | None, str]:
        """Read the runtime authority's sub-document as ``(etag, text)``, or absent."""
        sha, blobs = self.read_raw()
        payload = blobs.get(RUNTIME_BLOB)
        return sha, "" if payload is None else payload.decode("utf-8")

    def write_runtime(self, text: str, *, expected: str | None) -> str:
        """CAS-write the runtime authority's sub-document, preserving the WR-2 blob.

        Both documents ride one ref, one tree and one compare-and-swap, so a
        runtime write can neither lose the coordination document beside it nor
        race a coordination write into a second store.
        """
        sha, blobs = self.read_raw()
        if (sha or "") != (expected or ""):
            raise CoordinationConflict(
                f"the coordination ref {self.ref} moved from {expected!r} to {sha!r}")
        blobs[RUNTIME_BLOB] = text.encode("utf-8")
        return self.write_raw(blobs, expected=sha, message="coordination: runtime document")

    def _plan_acquire(self, current: wake.Lease | None, **kwargs: Any) -> wake.Lease:
        """The one acquire rule, refused through this seam's own vocabulary."""
        try:
            return wake.plan_acquire(current, **kwargs)
        except wake.WakeRefused as exc:
            raise CoordinationRefused(str(exc)) from exc

    # -- helpers ---------------------------------------------------------
    def _fence(self, current: wake.Lease | None, lease: wake.Lease) -> wake.Lease:
        if not lease.is_current(current):
            held = ("nothing" if current is None
                    else f"generation {current.generation} held by {current.session!r}")
            raise CoordinationRefused(
                f"lease generation {lease.generation} for {lease.session!r} was superseded by "
                f"{held}; a superseded holder never acts")
        return current

    def _renew(self, current: wake.Lease | None, lease: wake.Lease, *,
               now: float, ttl_seconds: float | None) -> wake.Lease:
        """Extend one live lease, refused through this seam's own vocabulary."""
        current = self._fence(current, lease)
        try:
            now = wake._number(now, "now")
            if not current.live(now):
                raise CoordinationRefused(
                    f"lease generation {current.generation} ended at {current.expires_at:.0f} "
                    f"(now {now:.0f}); an expired holder never acts")
            ttl = current.ttl_seconds if ttl_seconds is None else ttl_seconds
            return replace(current, acquired_at=now, ttl_seconds=ttl)
        except wake.WakeRefused as exc:
            raise CoordinationRefused(str(exc)) from exc

    def _render_revert(self, previous: wake.Lease, reverted: wake.Lease,
                       board: str | None, ref: str) -> str:
        handoff = issue_handoff.Handoff(
            requested_board=board or "", requested_run=None, requested_task=None,
            requested_alias=None, found=True, refused=False,
            task=f"custody of {CUSTODY_ROLE}", generation=reverted.generation,
            revision=ref,
            unfinished_step=(f"the custody lease held by {previous.session!r} expired at "
                             f"{previous.expires_at:.0f}; custody reverts to "
                             f"{reverted.session!r}"))
        return issue_handoff.render_handoff(handoff)


@dataclass(frozen=True)
class RoutePosition:
    """The read path to one route's durable board position: the ref, and nothing else.

    The consumer of :class:`RouteCursor`. It is a *view* over one injected
    :class:`CoordinationStore`, carrying the route and nothing more, and every
    read is a read of the ref -- so a dispatcher host move resumes after exactly
    the last handled message with no local position state to carry, to lose or to
    grow stale, and a record another writer pushed is what answers next.

    An unadvanced route is an answer (:data:`None`), never an error: the ref's
    silence and the ref's absence of the key read the same. A record naming
    another ``run`` is not this run's watermark either, so a successor is never
    fenced at its predecessor's board, while inside one run the store's own rules
    stand: :meth:`advance` writes nothing for a replayed position, refuses a
    rewind and refuses a stale ``expected``.
    """

    store: CoordinationStore
    route: str

    def __post_init__(self) -> None:
        if not isinstance(self.store, CoordinationStore):
            raise CoordinationRefused("a route position reads through a CoordinationStore")
        _cursor_component(self.route, "route")

    def read(self) -> RouteCursor | None:
        """The ref's durable record for this route, or ``None`` when it never advanced.

        The recorded ``run`` travels with the position, so a caller can see whose
        watermark it is reading rather than assuming its own.
        """
        return self.store.cursor(self.route)

    def resume(self, run: str) -> RouteCursor | None:
        """What ``run`` resumes after on this route, or ``None`` when it handled nothing.

        The ref is asked every time, and only a record *naming this run* is a
        watermark of this run's: another run's position, like an absent one, reads
        as never advanced rather than fencing this run at a predecessor's board.
        """
        wanted = _cursor_text(run, "run")
        cursor = self.read()
        if cursor is None or cursor.run != wanted:
            return None
        return cursor

    def advance(self, *, run: str, position: int, now: float,
                expected: int | None = None) -> RouteCursor:
        """Take this run's watermark to ``position``, by the store's one CAS push.

        ``advance_cursor`` is the whole rule: a replay at the recorded position
        writes nothing and bumps no generation, a rewind inside this run raises
        :class:`CoordinationRefused`, and an ``expected`` the ref has moved past
        raises :class:`CoordinationConflict`.
        """
        return self.store.advance_cursor(self.route, run=run, position=position,
                                         now=now, expected=expected)


def migrate_ref(source: CoordinationStore, target: CoordinationStore) -> CoordinationDocument:
    """Copy one coordination document onto another ref, losslessly.

    The source's whole root tree is read once and written, byte for byte, to the
    target ref -- every claim, its generation, every receipt and every reservation
    survives unchanged, and the runtime authority's sibling sub-document is carried
    across with it. Two refusals run *before* anything is written: the target's
    namespace must be collision-free (proved read-only, so a target that would need
    the source's own ref to become a directory is refused rather than half-written),
    and the write itself is a compare-and-swap on ``expected=None``, so a target
    ref that already holds a document is refused rather than overwritten. A
    migration is never a silent second store, and the source ref is left untouched:
    an interrupted migration is simply re-run, and the rollback is the source.
    """
    sha, blobs = source.read_raw()
    if sha is None:
        raise CoordinationRefused(f"{source.ref} carries no document to migrate")
    target.assert_namespace_free()
    document = source._parse(blobs)
    target.write_raw(blobs, expected=None, message=f"coordination: migrate {source.ref}")
    return document
