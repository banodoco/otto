"""WR-2: the durable Git coordination ref for claims, custody leases, receipts.

Live coordination state -- the generation-fenced TTL claims a role holds, the
interactive Lead's 60-minute **custody lease** and the durable spent delivery
receipts -- lives on one dedicated Git ref (``refs/otto/coordination``) written
with a compare-and-swap conditional push, independent of PR-protected ``main``.
``tasks.md`` stays the authoritative record of planned work; this ref carries the
live execution state alone, so a host move or a lost push can neither reclaim an
active job by silence nor lose custody of one.

The rules, in order:

* **One document, one ref.** The ref holds one canonical JSON document. A read is
  a read-only ``git ls-remote`` + ``fetch`` against the configured remote; a write
  is ``git push ... --force-with-lease=<ref>:<expected>``, which the remote refuses
  unless its ref still equals the value this writer based on.
* **A lost push refuses, never overwrites.** A CAS mismatch -- including a lost
  custody take -- raises :class:`CoordinationConflict` and changes nothing; the
  caller re-reads and retries. Nothing is force-pushed unconditionally.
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
import os
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import wake
from .hosts import issue_handoff

__all__ = [
    "SCHEMA",
    "DEFAULT_REF",
    "DEFAULT_BLOB",
    "CUSTODY_ROLE",
    "CUSTODY_TTL_SECONDS",
    "MIRROR_REF",
    "CoordinationRefused",
    "CoordinationConflict",
    "CoordinationDocument",
    "CustodyRevert",
    "CoordinationStore",
]

#: The coordination document's schema, refused when it is anything else.
SCHEMA = 1

#: The one ref the live coordination state lives on, under ``refs/otto/`` so it
#: never collides with a branch and is never PR-protected.
DEFAULT_REF = "refs/otto/coordination"
#: The blob the document is written as, at the ref's root tree.
DEFAULT_BLOB = "coordination.json"
#: The local ref the disposable mirror fetches the remote ref into.
MIRROR_REF = "refs/otto/mirror"

#: The role the interactive Lead's custody lease is held under.
CUSTODY_ROLE = "lead-custody"
#: How long a custody lease is good for when the caller says nothing: 60 minutes.
CUSTODY_TTL_SECONDS = 60 * 60.0

#: A deterministic bot identity for the ref's own commits, so the ref history is
#: reproducible and no operator's global git identity leaks into it.
_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": "otto-coordination",
    "GIT_AUTHOR_EMAIL": "coordination@otto.invalid",
    "GIT_COMMITTER_NAME": "otto-coordination",
    "GIT_COMMITTER_EMAIL": "coordination@otto.invalid",
}


class CoordinationRefused(RuntimeError):
    """A coordination write the evidence does not authorise. Nothing follows it."""


class CoordinationConflict(CoordinationRefused):
    """The ref moved under this writer; a CAS mismatch refuses, never overwrites."""


@dataclass(frozen=True)
class CoordinationDocument:
    """The one document the coordination ref holds.

    ``claims`` maps a role to its live :class:`otto.wake.Lease`; ``custody`` is
    the interactive Lead's 60-minute lease (or ``None``); ``receipts`` are the
    durable spent delivery IDs. ``generation`` is the ref's own monotonic counter,
    bumped on every accepted push, so two writers can be told apart.
    """

    generation: int = 0
    claims: Mapping[str, wake.Lease] = field(default_factory=dict)
    custody: wake.Lease | None = None
    receipts: tuple[str, ...] = ()
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "generation": self.generation,
            "claims": {role: lease.to_dict() for role, lease in sorted(self.claims.items())},
            "custody": None if self.custody is None else self.custody.to_dict(),
            "receipts": list(self.receipts),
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
        generation = data.get("generation", 0)
        if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
            raise CoordinationRefused("coordination generation must be a nonnegative integer")
        updated = data.get("updated_at", 0.0)
        if isinstance(updated, bool) or not isinstance(updated, (int, float)):
            raise CoordinationRefused("coordination updated_at must be a number")
        return cls(generation=generation, claims=claims, custody=custody,
                   receipts=tuple(raw_receipts), updated_at=float(updated))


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
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self._mirror: Path | None = None

    # -- subprocess ------------------------------------------------------
    def _git(self, args: Sequence[str], *, cwd: Path | None = None,
             env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True,
                              check=False, env={**os.environ, **(env or {})}, input="")

    def _git_stdin(self, args: Sequence[str], data: bytes, *,
                   env: Mapping[str, str] | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=self._mirror, input=data,
                                capture_output=True, check=False,
                                env={**os.environ, **(env or {})})
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip() or "git refused"
            raise CoordinationRefused(f"git {' '.join(args)} failed: {detail}")
        return result.stdout.decode("utf-8", "replace").strip()

    def _ensure_mirror(self) -> Path:
        if self._mirror is None:
            self._tmp = tempfile.TemporaryDirectory()
            self._mirror = Path(self._tmp.name) / "mirror.git"
            init = self._git(["init", "--bare", "--quiet", str(self._mirror)])
            if init.returncode != 0:
                raise CoordinationRefused(
                    f"cannot create a mirror for {self.remote}: {init.stderr.strip()}")
        return self._mirror

    def close(self) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None
            self._mirror = None

    # -- read ------------------------------------------------------------
    def _remote_sha(self) -> str | None:
        result = self._git(["ls-remote", self.remote, self.ref])
        if result.returncode != 0:
            detail = result.stderr.strip() or "remote unreachable"
            raise CoordinationRefused(f"cannot read {self.ref} from {self.remote}: {detail}")
        for line in result.stdout.splitlines():
            sha, _, name = line.partition("\t")
            if name == self.ref:
                return sha
        return None

    def read(self) -> CoordinationDocument:
        """Read the ref read-only; an absent ref is an empty document."""
        sha = self._remote_sha()
        if sha is None:
            return CoordinationDocument()
        mirror = self._ensure_mirror()
        fetched = self._git(["fetch", "--no-tags", "--quiet", self.remote,
                             f"+{self.ref}:{MIRROR_REF}"], cwd=mirror)
        if fetched.returncode != 0:
            detail = fetched.stderr.strip() or "fetch failed"
            raise CoordinationRefused(f"cannot read objects from {self.remote}: {detail}")
        shown = self._git(["show", f"{MIRROR_REF}:{self.blob}"], cwd=mirror)
        if shown.returncode != 0:
            raise CoordinationRefused(
                f"{self.ref} does not carry {self.blob}: {shown.stderr.strip() or 'missing blob'}")
        try:
            payload = json.loads(shown.stdout)
        except ValueError as exc:
            raise CoordinationRefused(f"the coordination document is not readable JSON: {exc}")
        return CoordinationDocument.from_dict(payload)

    # -- write -----------------------------------------------------------
    def _push(self, document: CoordinationDocument, *, expected: str | None) -> str:
        """CAS-push ``document``; refuse (never overwrite) if the ref moved."""
        mirror = self._ensure_mirror()
        payload = json.dumps(document.to_dict(), sort_keys=True, indent=2).encode("utf-8")
        blob = self._git_stdin(["hash-object", "-w", "--stdin"], payload)
        line = f"100644 blob {blob}\t{self.blob}\n".encode("utf-8")
        result = subprocess.run(["git", "mktree"], cwd=mirror, input=line,
                                capture_output=True, check=False, env=os.environ.copy())
        if result.returncode != 0:
            raise CoordinationRefused(f"cannot build the coordination tree: {result.stderr.decode().strip()}")
        tree = result.stdout.decode().strip()
        args = ["commit-tree", tree]
        if expected:
            args += ["-p", expected]
        args += ["-m", f"coordination: generation {document.generation}"]
        commit = self._git_stdin(args, b"", env=_COMMIT_ENV)
        lease = f"--force-with-lease={self.ref}:{expected or ''}"
        pushed = self._git(["push", "--quiet", self.remote, f"{commit}:{self.ref}", lease],
                           cwd=mirror)
        if pushed.returncode != 0:
            detail = pushed.stderr.strip() or "conditional push refused"
            raise CoordinationConflict(
                f"the coordination ref {self.ref} moved under this writer; nothing was "
                f"written ({detail})")
        return commit

    def _load(self) -> tuple[str | None, CoordinationDocument]:
        """Read the ref's current sha and document together, for one CAS write."""
        return self._remote_sha_and_doc()

    def _remote_sha_and_doc(self) -> tuple[str | None, CoordinationDocument]:
        sha = self._remote_sha()
        if sha is None:
            return None, CoordinationDocument()
        mirror = self._ensure_mirror()
        fetched = self._git(["fetch", "--no-tags", "--quiet", self.remote,
                             f"+{self.ref}:{MIRROR_REF}"], cwd=mirror)
        if fetched.returncode != 0:
            detail = fetched.stderr.strip() or "fetch failed"
            raise CoordinationRefused(f"cannot read objects from {self.remote}: {detail}")
        tip = self._git(["rev-parse", MIRROR_REF], cwd=mirror).stdout.strip()
        shown = self._git(["show", f"{tip}:{self.blob}"], cwd=mirror)
        if shown.returncode != 0:
            raise CoordinationRefused(
                f"{self.ref} does not carry {self.blob}: {shown.stderr.strip() or 'missing blob'}")
        try:
            payload = json.loads(shown.stdout)
        except ValueError as exc:
            raise CoordinationRefused(f"the coordination document is not readable JSON: {exc}")
        return tip, CoordinationDocument.from_dict(payload)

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
