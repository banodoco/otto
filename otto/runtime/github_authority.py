"""HC-4b.2 -- GitHub-backed durable coordination for the runtime cache.

``otto/runtime/store.py`` made local SQLite a *disposable cache*: the durable
runtime records -- task leases, inbox asks and the resolutions that close them --
live in GitHub/Git, and the cache only projects them.  This module is the
authority that cache reads and writes: it turns the coordination records an
issue board carries into the exact :class:`otto.runtime.store.AuthoritySnapshot`
the cache materialises, and it moves them with a compare-and-swap write.

Identity
--------

Every record is keyed by the immutable ``(repo_id, issue_number)`` pair -- a
repository's numeric id never changes and an issue number is never reused --
* :meth:`CoordinationRef.push` writes a new document **only if** the ETag still
  matches the one that was read -- a compare-and-swap -- and raises
  :class:`otto.runtime.store.StoreConflict` otherwise.

Fencing and fail-closed behaviour
---------------------------------

Writes go through one injected seam, :class:`CoordinationRef`, so the authority
itself names no token, URL or endpoint:

* :meth:`CoordinationRef.fetch` returns the coordination document and its ETag,
  or raises when GitHub/Git cannot be read;
* :meth:`CoordinationRef.push` writes a new document **only if** the ETag still
  matches the one that was read -- a compare-and-swap -- and raises
  :class:`otto.runtime.store.StoreConflict` otherwise.

Two callers holding the same expected generation therefore cannot both win: the
first push moves the ETag, the second's push conflicts.  A caller presenting a
stale generation is refused rather than allowed to displace its successor, and a
read that cannot be reached refuses rather than projecting a partial snapshot.
A claim also refuses to displace a lease that is still **live** (unreleased and
inside its TTL) unless ``allow_takeover`` is passed, so a bare generation match
never steals an active holder; only an explicit, fenced takeover
(:meth:`GitHubBackedAuthority.take_over`) may.

Two seats, one thread. A thread carries two *independently fenced* custody slots
on the same key: the **worker** that does the work and the **coordinator** a
terminal holds. They are the same :class:`otto.runtime.store.FencedLease` records
with the same generation-fenced TTL semantics, distinguished only by their scope
(:func:`scoped_lease_key`), so either can disappear, expire or be taken over
without disturbing the other -- and there is no second store.

Two transports, one authority. :class:`CoordinationRef` is the seam and there are
two implementations of it: :class:`FileCoordinationRef` (a terminal's own local
file, a disposable transport) and :class:`GitCoordinationRef`, which is the
*durable* one -- the one Git compare-and-swap over
``refs/otto/coordination/document`` that two hosts with no shared filesystem fence
each other through. The Git transport's ref carries this module's document and the
WR-2 coordination document side by side in one tree (one ref, one CAS, two named
sub-documents), so a runtime write can never drop the coordination document beside
it and there is no second store to lose. Identity is bound the same way it is
keyed: a :class:`ThreadBinding` records the immutable ``(repo_id, issue_number)``
pair -- two identifiers that can never be re-pointed -- so a thread is never
silently re-routed to another issue by a later write.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable

from .store import (
    ASK_FIELDS,
    DEFAULT_TTL_SECONDS,
    RESOLUTION_FIELDS,
    AuthoritySnapshot,
    FencedLease,
    StoreConflict,
    StoreRefused,
)

__all__ = [
    "COORDINATOR",
    "CoordinationRef",
    "GIT_DOCUMENT_REF",
    "GIT_RUNTIME_BLOB",
    "FileCoordinationRef",
    "GitCoordinationRef",
    "GitHubBackedAuthority",
    "LEASE_SCOPES",
    "ThreadBinding",
    "VERSION",
    "WORKER",
    "lease_key",
    "parse_coordination",
    "parse_thread_binding",
    "scoped_lease_key",
]

#: The coordination document schema.  An unseen version is refused rather than
#: migrated, so a newer document is never read as an older one.
VERSION = 1

#: ``bindings`` -- the immutable ``(repo_id, issue)`` thread bindings -- is the one
#: section this module added beside the runtime records.  It is written and read
#: under the same ETag, so a reader that predates it refuses the whole document
#: rather than silently routing a thread to the wrong issue.
_DOCUMENT_KEYS = frozenset({"version", "leases", "asks", "resolutions", "bindings"})

#: The complete field set of one binding record.  ``repo_id`` and ``issue`` are
#: immutable identifiers -- a repository id never changes and an issue number is
#: never reused -- so a binding is never re-pointed, only re-read.
BINDING_FIELDS = ("key", "repo_id", "issue")

#: The ref the one coordination document lives on: a *child* of
#: ``refs/otto/coordination``, so P4-5a's per-schedule refs coexist with it on a
#: conventional Git ref store.  ``otto.coordination`` writes the WR-2 document to
#: ``coordination.json`` at this same ref; ``tests/test_p4_2a_coordination_cas.py``
#: pins the two spellings together, so there is one ref and never two.
GIT_DOCUMENT_REF = "refs/otto/coordination/document"
#: The blob this authority's document is written as, at that ref's root tree.
GIT_RUNTIME_BLOB = "runtime.json"
#: The local ref the disposable mirror fetches the remote ref into.
_GIT_MIRROR_REF = "refs/otto/runtime-authority/mirror"
#: A deterministic bot identity for the ref's own commits, so its history is
#: reproducible and no operator's global git identity leaks into it.
_GIT_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": "otto-coordination",
    "GIT_AUTHOR_EMAIL": "coordination@otto.invalid",
    "GIT_COMMITTER_NAME": "otto-coordination",
    "GIT_COMMITTER_EMAIL": "coordination@otto.invalid",
}

#: The two custody slots one thread carries. A **worker** does the work; a
#: **coordinator** is the terminal's seat. Both are generation-fenced TTL leases
#: over the same thread key, so either can vanish independently.
WORKER = "worker"
COORDINATOR = "coordinator"
LEASE_SCOPES = (WORKER, COORDINATOR)


def lease_key(repo_id: int, issue: int) -> str:
    """The canonical key for one ``(repo_id, issue_number)`` coordination slot."""
    if isinstance(repo_id, bool) or not isinstance(repo_id, int) or repo_id <= 0:
        raise StoreRefused("repo_id must be a positive integer")
    if isinstance(issue, bool) or not isinstance(issue, int) or issue <= 0:
        raise StoreRefused("issue must be a positive integer")
    return f"repo:{repo_id}#issue:{issue}"


def scoped_lease_key(key: str, scope: str = WORKER) -> str:
    """The one coordination slot for a thread ``key`` at a given lease ``scope``.

    A thread's two seats -- :data:`WORKER` and :data:`COORDINATOR` -- must never
    fence each other, so each gets its own slot in the one coordination document.
    The worker slot is the bare thread key (so today's single-seat leases are
    unchanged); the coordinator slot is that key suffixed with its scope. Both are
    written, read and CAS-moved by exactly the same machinery, so there is one
    store and two independent fences.
    """
    if not isinstance(key, str) or not key.strip() or key != key.strip():
        raise StoreRefused("a lease key must be one nonempty line")
    if scope not in LEASE_SCOPES:
        raise StoreRefused(f"unknown lease scope {scope!r}; expected one of "
                           + ", ".join(LEASE_SCOPES))
    return key if scope == WORKER else f"{key}#scope:{scope}"


@dataclass(frozen=True)
class ThreadBinding:
    """One immutable ``(repo_id, issue_number)`` thread identity.

    A thread is bound by the two identifiers that can never be re-pointed: a
    repository's numeric id and an issue number that is never reused. A binding is
    frozen and compared by value, so a document that names a different issue for a
    key already bound is refused rather than followed -- a thread can never be
    silently re-routed to another issue by a later write.
    """

    repo_id: int
    issue: int

    def __post_init__(self) -> None:
        lease_key(self.repo_id, self.issue)

    @property
    def key(self) -> str:
        """The canonical coordination key this binding names."""
        return lease_key(self.repo_id, self.issue)

    def to_dict(self) -> dict[str, Any]:
        return {"key": self.key, "repo_id": self.repo_id, "issue": self.issue}


def parse_thread_binding(data: Any) -> ThreadBinding:
    """Read one binding record, refusing anything but the exact field set."""
    record = _binding_record(data)
    return ThreadBinding(repo_id=record["repo_id"], issue=record["issue"])


@runtime_checkable
class CoordinationRef(Protocol):
    """The GitHub/Git read and the compare-and-swap write, in one seam."""

    def fetch(self) -> tuple[str, str]:
        """Return ``(document_text, etag)``, or raise when GitHub/Git is unreadable."""

    def push(self, text: str, *, expected_etag: str) -> str:
        """Write ``text`` if the ETag still matches, returning the new ETag.

        Raises :class:`otto.runtime.store.StoreConflict` when it moved.
        """


class FileCoordinationRef:
    """A :class:`CoordinationRef` over one local JSON file: the terminal's read/write.

    The coordination *document* is the store; a Git ref and a local file are two
    transports of the same document, not two stores. A terminal in a checkout (or
    a test) uses this transport; the ETag is the file's content hash, so a push
    based on a stale read is refused exactly as the Git ref refuses one. A file
    that does not exist yet reads as the empty, valid document.

    The compare-and-swap is *atomic* on the local transport: :meth:`push` runs
    the whole fetch/compare/write under one exclusive ``flock`` on a stable
    sibling lock file and publishes with ``fsync`` + ``os.replace``, so two
    contenders serialise rather than race and a reader never sees a partial,
    truncated or empty document.
    """

    def __init__(self, path: Any) -> None:
        from pathlib import Path

        self.path = Path(path)

    def _lock_path(self) -> Any:
        """The one lock file every writer of this document takes first.

        It is a *sibling* of the document (``<name>.lock``), never the document
        itself: the replace that publishes a new document swaps the document's
        inode, while the lock's inode is stable, so two contenders always
        serialise on the same file no matter how many times the document moved.
        """
        return self.path.with_name(self.path.name + ".lock")

    def _etag(self, text: str) -> str:
        import hashlib

        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def fetch(self) -> tuple[str, str]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            text = ""
        except OSError as exc:
            raise StoreRefused(f"the coordination file could not be read: {exc}") from exc
        if not text.strip():
            text = json.dumps({"version": VERSION, "leases": [], "asks": [],
                               "resolutions": []})
        return text, self._etag(text)

    def push(self, text: str, *, expected_etag: str) -> str:
        """Compare-and-swap the document, atomically and under one exclusive lock.

        The whole fetch -> compare -> write runs inside one ``fcntl.flock`` on a
        stable sibling lock file, so two contenders can never both pass the ETag
        check and then overwrite one another: the second waits, re-reads the
        moved document and is refused.  The write itself is *atomic* -- a
        ``mkstemp`` scratch file in the same directory is ``fsync``-ed and then
        ``os.replace``-d over the document -- so a reader never observes a
        truncated or half-written document, and a crash leaves the previous
        complete document in place rather than a partial one.
        """
        import fcntl
        import os

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StoreRefused(f"the coordination file could not be written: {exc}") from exc
        lock_path = self._lock_path()
        try:
            lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        except OSError as exc:
            raise StoreRefused(f"the coordination lock could not be opened: {exc}") from exc
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            # The compare happens *inside* the lock, so no other writer can slip
            # a commit between the read and this one.
            current, etag = self.fetch()
            if etag != expected_etag:
                raise StoreConflict(
                    f"the coordination file moved from {expected_etag!r} to {etag!r}")
            self._atomic_write(text)
        except OSError as exc:
            raise StoreRefused(f"the coordination file could not be written: {exc}") from exc
        finally:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)
        return self._etag(text)

    def _atomic_write(self, text: str) -> None:
        """Publish ``text`` by writing a scratch file, ``fsync``-ing and replacing."""
        import os
        import tempfile

        directory = self.path.parent
        fd, scratch = tempfile.mkstemp(dir=directory, prefix=self.path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(scratch, self.path)
            # Durably record the rename in the directory itself.
            dir_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            try:
                os.unlink(scratch)
            except OSError:
                pass
            raise


def _empty_document() -> str:
    """The valid, empty coordination document every transport reads before the first write."""
    return json.dumps({"version": VERSION, "leases": [], "asks": [], "resolutions": [],
                       "bindings": {}})


class GitCoordinationRef:
    """A :class:`CoordinationRef` over the one shared Git ref: the durable transport.

    The same coordination *document* the local file carries is written here over
    :data:`GIT_DOCUMENT_REF`, a child of ``refs/otto/coordination`` (so P4-5a's
    per-schedule refs coexist with it), with the one atomic step
    ``git push --force-with-lease=<ref>:<etag>``. The ETag is the ref sha, so a
    push based on a stale read is refused exactly as the local transport refuses
    one, and no ``flock``, SQLite or S3 lock is involved: two hosts with no shared
    filesystem fence each other through Git alone.

    The ref's root tree may carry a sibling sub-document (the WR-2 coordination
    document at ``coordination.json``, written by ``otto.coordination``), and every
    write rebuilds the tree it read, so a runtime write never drops a document it
    did not touch: two documents, one ref, one compare-and-swap.

    Why the read and the one conditional push are written *here* rather than
    imported from ``otto.coordination``: the P3 strata DAG classifies this module
    ``packs:runtime`` inside the frozen ``{otto.runtime.quick_chat, otto.wake}``
    cycle, so importing the WR-2 store would grow a deferred SCC the ratchet
    forbids. :data:`GIT_DOCUMENT_REF` and :data:`GIT_RUNTIME_BLOB` are pinned
    against ``otto.coordination``'s own spellings by
    ``tests/test_p4_2a_coordination_cas.py``; when the shared CAS is lifted into
    the dependency-free leaf module P4-5a anticipates, this class becomes that
    leaf's thin caller.
    """

    def __init__(self, remote: str, *, ref: str = GIT_DOCUMENT_REF,
                 blob: str = GIT_RUNTIME_BLOB) -> None:
        if not isinstance(remote, str) or not remote.strip():
            raise StoreRefused("a coordination remote is required")
        self.remote = remote.strip()
        self.ref = ref
        self.blob = blob
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self._mirror: Path | None = None

    # -- subprocess --------------------------------------------------------
    def _git(self, args: Sequence[str], *, cwd: Path | None = None,
             env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True,
                              check=False, env={**os.environ, **(env or {})}, input="")

    def _stdin(self, args: Sequence[str], data: bytes, *,
               env: Mapping[str, str] | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=self._mirror, input=data,
                                capture_output=True, check=False,
                                env={**os.environ, **(env or {})})
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip() or "git refused"
            raise StoreRefused(f"git {' '.join(args)} failed: {detail}")
        return result.stdout.decode("utf-8", "replace").strip()

    def _ensure_mirror(self) -> Path:
        """The one disposable bare mirror this transport reads and writes through."""
        if self._mirror is None:
            self._tmp = tempfile.TemporaryDirectory()
            self._mirror = Path(self._tmp.name) / "mirror.git"
            init = self._git(["init", "--bare", "--quiet", str(self._mirror)])
            if init.returncode != 0:
                raise StoreRefused(
                    f"cannot create a mirror for {self.remote}: {init.stderr.strip()}")
        return self._mirror

    def close(self) -> None:
        """Drop the disposable mirror. A transport holds no other local state."""
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None
            self._mirror = None

    # -- read and compare-and-swap write -----------------------------------
    def read_tree(self) -> tuple[str | None, dict[str, bytes]]:
        """Read the ref's whole root tree as ``{blob name: bytes}``, read-only.

        The tree is read whole so a writer can rebuild it without dropping a
        sibling sub-document, and the ref sha it returns is the ETag the push
        leases on.
        """
        result = self._git(["ls-remote", self.remote, self.ref])
        if result.returncode != 0:
            detail = result.stderr.strip() or "remote unreachable"
            raise StoreRefused(f"cannot read {self.ref} from {self.remote}: {detail}")
        sha = None
        for line in result.stdout.splitlines():
            found, _, name = line.partition("\t")
            if name == self.ref:
                sha = found
        if sha is None:
            return None, {}
        mirror = self._ensure_mirror()
        fetched = self._git(["fetch", "--no-tags", "--quiet", self.remote,
                             f"+{self.ref}:{_GIT_MIRROR_REF}"], cwd=mirror)
        if fetched.returncode != 0:
            detail = fetched.stderr.strip() or "fetch failed"
            raise StoreRefused(f"cannot read objects from {self.remote}: {detail}")
        tip = self._git(["rev-parse", _GIT_MIRROR_REF], cwd=mirror).stdout.strip()
        listing = self._git(["ls-tree", tip], cwd=mirror)
        if listing.returncode != 0:
            detail = listing.stderr.strip() or "cannot list the tree"
            raise StoreRefused(f"cannot read {self.ref}'s tree: {detail}")
        blobs: dict[str, bytes] = {}
        for line in listing.stdout.splitlines():
            meta, _, name = line.partition("\t")
            fields = meta.split()
            if len(fields) != 3 or fields[1] != "blob":
                continue
            shown = subprocess.run(["git", "cat-file", "blob", fields[2]], cwd=mirror,
                                   capture_output=True, check=False, env=os.environ.copy())
            if shown.returncode != 0:
                detail = shown.stderr.decode("utf-8", "replace").strip() or "missing blob"
                raise StoreRefused(f"cannot read {self.ref}:{name}: {detail}")
            blobs[name] = shown.stdout
        return tip, blobs

    def fetch(self) -> tuple[str, str]:
        """Return ``(document_text, etag)``: this authority's document and the ref sha."""
        etag, blobs = self.read_tree()
        payload = blobs.get(self.blob)
        text = "" if payload is None else payload.decode("utf-8")
        return (text if text.strip() else _empty_document()), etag or ""

    def push(self, text: str, *, expected_etag: str) -> str:
        """Compare-and-swap the document at this ref, preserving its siblings."""
        mirror = self._ensure_mirror()
        lines = []
        for name, payload in sorted(self.read_tree()[1].items()):
            if name == self.blob:
                continue
            oid = self._stdin(["hash-object", "-w", "--stdin"], payload)
            lines.append(f"100644 blob {oid}\t{name}\n")
        mine = self._stdin(["hash-object", "-w", "--stdin"], text.encode("utf-8"))
        lines.append(f"100644 blob {mine}\t{self.blob}\n")
        result = subprocess.run(["git", "mktree"], cwd=mirror, input="".join(lines),
                                capture_output=True, check=False, env=os.environ.copy(),
                                text=True)
        if result.returncode != 0:
            raise StoreRefused(
                f"cannot build the coordination tree: {result.stderr.strip()}")
        commit = self._stdin(["commit-tree", result.stdout.strip(), "-m",
                              f"coordination: {self.blob}"], b"", env=_GIT_COMMIT_ENV)
        lease = f"--force-with-lease={self.ref}:{expected_etag or ''}"
        pushed = self._git(["push", "--quiet", self.remote, f"{commit}:{self.ref}", lease],
                           cwd=mirror)
        if pushed.returncode != 0:
            detail = pushed.stderr.strip() or "conditional push refused"
            raise StoreConflict(
                f"the coordination ref {self.ref} moved under this writer; nothing was "
                f"written ({detail})")
        return commit


def _ask_record(data: Any, fields: tuple[str, ...], kind: str) -> Mapping[str, Any]:
    if not isinstance(data, Mapping):
        raise StoreRefused(f"a {kind} record must be a mapping")
    extra = sorted(set(data) - set(fields))
    if extra:
        raise StoreRefused(f"a {kind} record carries unexpected fields: " + ", ".join(extra))
    missing = [name for name in fields if name not in data]
    if missing:
        raise StoreRefused(f"a {kind} record is missing " + ", ".join(missing))
    return data


def _binding_record(data: Any) -> Mapping[str, Any]:
    """One binding record, checked against the key its numbers actually name."""
    record = _ask_record(data, BINDING_FIELDS, "binding")
    expected = lease_key(record["repo_id"], record["issue"])
    if record["key"] != expected:
        raise StoreRefused(
            f"binding keyed {record['key']!r} names the thread {expected!r}")
    return record


def _bindings(document: Mapping[str, Any]) -> dict[str, ThreadBinding]:
    """Every ``bindings`` entry, keyed by its canonical thread key, validated."""
    raw = document.get("bindings") or {}
    if not isinstance(raw, Mapping):
        raise StoreRefused("coordination bindings must be a mapping")
    bindings: dict[str, ThreadBinding] = {}
    for key, record in raw.items():
        try:
            binding = parse_thread_binding(record)
        except StoreRefused as exc:
            raise StoreRefused(f"coordination binding {key!r}: {exc}") from exc
        if binding.key != key:
            raise StoreRefused(
                f"binding keyed {key!r} names the thread {binding.key!r}")
        bindings[key] = binding
    return bindings


def _document(text: str) -> Mapping[str, Any]:
    """The document envelope: JSON, a known key set and the one version, or a refusal."""
    try:
        document = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as exc:
        raise StoreRefused(f"the coordination document is not JSON: {exc}") from exc
    if not isinstance(document, Mapping):
        raise StoreRefused("the coordination document must be a JSON object")
    unknown = sorted(set(document) - _DOCUMENT_KEYS)
    if unknown:
        raise StoreRefused("the coordination document carries unexpected keys: "
                           + ", ".join(unknown))
    if document.get("version") != VERSION:
        raise StoreRefused(f"unsupported coordination document version "
                           f"{document.get('version')!r}; expected {VERSION}")
    return document


def parse_coordination(text: str) -> AuthoritySnapshot:
    """Parse one coordination document into the cache's authoritative snapshot.

    Every record is validated: a lease through :meth:`FencedLease.from_dict`, an
    ask or resolution through its exact field set, and a thread binding through
    its immutable ``(repo_id, issue)`` pair.  A document that is not JSON, names
    another version, carries an unexpected key, or holds a malformed record is
    refused rather than partly believed.
    """
    document = _document(text)
    leases = tuple(FencedLease.from_dict(raw).to_dict()
                   for raw in document.get("leases") or ())
    asks = tuple(_ask_record(raw, ASK_FIELDS, "ask") for raw in document.get("asks") or ())
    resolutions = tuple(_ask_record(raw, RESOLUTION_FIELDS, "resolution")
                        for raw in document.get("resolutions") or ())
    _bindings(document)  # validated, and refused whole if any record is malformed
    return AuthoritySnapshot(leases=leases, asks=asks, resolutions=resolutions, digest="")


@dataclass(frozen=True)
class _Read:
    """One read of the coordination ref: the parsed records and the ETag."""

    leases: tuple[FencedLease, ...]
    asks: tuple[Mapping[str, Any], ...]
    resolutions: tuple[Mapping[str, Any], ...]
    bindings: Mapping[str, ThreadBinding]
    etag: str


class GitHubBackedAuthority:
    """A :class:`otto.runtime.store.RuntimeAuthority` over one coordination ref.

    ``ref`` is the injected GitHub/Git seam; ``clock`` supplies ``now`` so a
    test is deterministic.  :meth:`snapshot` is the read the disposable cache
    projects; :meth:`claim`, :meth:`release`, :meth:`record_ask` and
    :meth:`resolve` are the compare-and-swap writes that move the records.
    """

    def __init__(self, ref: CoordinationRef, *, clock: Callable[[], float] = time.time) -> None:
        self.ref = ref
        self.clock = clock

    # -- reads -------------------------------------------------------------
    def snapshot(self) -> AuthoritySnapshot:
        """One atomic read of GitHub/Git, or a refusal -- never a partial view."""
        read = self._read()
        return AuthoritySnapshot(leases=tuple(l.to_dict() for l in read.leases),
                                 asks=read.asks, resolutions=read.resolutions,
                                 digest=read.etag)

    def generation(self, key: str, *, scope: str = WORKER) -> int:
        """The current fence for ``key`` in ``scope``: 0 when no lease is recorded."""
        read = self._read()
        slot = scoped_lease_key(key, scope)
        return max((l.generation for l in read.leases if l.key == slot), default=0)

    def current(self, key: str, *, scope: str = WORKER) -> FencedLease | None:
        """The latest record for ``key`` in ``scope``: highest generation, last written."""
        return self._current(self._read(), scoped_lease_key(key, scope))

    def binding_for(self, key: str) -> ThreadBinding | None:
        """The immutable ``(repo_id, issue)`` binding recorded for ``key``, or ``None``."""
        return self._read().bindings.get(scoped_lease_key(key))

    def bind_thread(self, binding: ThreadBinding) -> ThreadBinding:
        """Record one immutable thread binding for ``binding.key``; idempotent.

        The binding is the *identity* half of the coordination slot: a claim and a
        generation fence who may act, and the ``(repo_id, issue)`` pair fences
        *which thread* is acted on. It is immutable by construction -- frozen, and
        keyed by the two identifiers that can never be re-pointed -- so re-binding
        the same thread writes nothing, and a document whose record names other
        numbers than its key is refused when it is read rather than followed.
        """
        read = self._read()
        existing = read.bindings.get(binding.key)
        if existing is not None:
            return existing
        self._write(read, bindings={**read.bindings, binding.key: binding})
        return binding

    # -- compare-and-swap writes -------------------------------------------
    def claim(self, key: str, holder: str, operation_id: str, *,
              scope: str = WORKER, expected_generation: int,
              ttl_seconds: float | None = None, now: float | None = None,
              allow_takeover: bool = False) -> FencedLease:
        """Take the next generation on ``key``/``scope``, or ``StoreConflict`` on a stale fence.

        A claim is refused when the current lease is still *live* (unreleased and
        inside its TTL) unless ``allow_takeover`` is set: an active holder is
        only ever displaced by an explicit, fenced takeover (``HC-4b.4``'s
        drained ``RT-1``/``RT-3`` handoff, or a coordinator takeover), never by a
        bare generation match. The two scopes fence independently, so claiming
        the coordinator seat never displaces the worker and vice versa.
        """
        slot = scoped_lease_key(key, scope)
        read = self._read()
        current = self._current(read, slot)
        held = 0 if current is None else current.generation
        if held != expected_generation:
            raise StoreConflict(
                f"lease {slot!r} is at generation {held}, not the expected "
                f"{expected_generation}; a stale claimant never displaces its successor")
        if current is not None and current.live(self._now(now)) and not allow_takeover:
            raise StoreConflict(
                f"lease {slot!r} generation {current.generation} is held live by "
                f"{current.holder!r} until {current.expires_at}; displacing it needs an "
                f"explicit, fenced takeover")
        fields: dict[str, Any] = {
            "key": slot, "holder": holder, "operation_id": operation_id,
            "generation": held + 1, "acquired_at": self._now(now),
            "ttl_seconds": (DEFAULT_TTL_SECONDS if ttl_seconds is None else ttl_seconds),
            "released_at": None,
            "predecessor": "" if current is None else current.holder,
        }
        lease = FencedLease.from_dict(fields)
        self._write(read, leases=(*read.leases, lease))
        return lease

    def take_over(self, key: str, holder: str, operation_id: str, *,
                  expected_generation: int, ttl_seconds: float | None = None,
                  now: float | None = None) -> FencedLease:
        """The owner's takeover: atomically fence the coordinator seat and claim it.

        A takeover claims the :data:`COORDINATOR` slot with ``allow_takeover``, so
        it displaces a live coordinator in one compare-and-swap: the seat moves to
        ``holder`` at the next generation and the fenced coordinator's stale
        generation can no longer present a command. Only one of two concurrent
        takeovers wins -- the other's push conflicts on the moved ETag. The worker
        seat is never touched.
        """
        return self.claim(key, holder, operation_id, scope=COORDINATOR,
                          expected_generation=expected_generation,
                          ttl_seconds=ttl_seconds, now=now, allow_takeover=True)

    def release(self, key: str, holder: str, *, scope: str = WORKER, generation: int,
                now: float | None = None) -> FencedLease:
        """Close the lease ``key``/``scope``/``generation`` held by ``holder``.

        The closed transition is appended to the log, so the released record is
        the latest for ``(slot, generation)`` and both this module's ``_current``
        and the cache's materialisation read the same holder.  A repeat release
        of an already-released lease is refused.
        """
        slot = scoped_lease_key(key, scope)
        read = self._read()
        current = self._current(read, slot)
        if current is None or current.generation != generation or current.holder != holder:
            held = "nothing" if current is None else f"generation {current.generation} held by {current.holder!r}"
            raise StoreConflict(
                f"lease {slot!r} generation {generation} for {holder!r} was superseded by {held}")
        if current.released_at is not None:
            raise StoreConflict(
                f"lease {slot!r} generation {generation} was already released at "
                f"{current.released_at}")
        released = FencedLease(
            key=current.key, holder=current.holder, operation_id=current.operation_id,
            generation=current.generation, acquired_at=current.acquired_at,
            ttl_seconds=current.ttl_seconds, released_at=self._now(now),
            predecessor=current.predecessor)
        self._write(read, leases=(*read.leases, released))
        return released

    def record_ask(self, repo: str, issue: int, comment_id: int, *,
                   now: float | None = None) -> Mapping[str, Any]:
        """Record one GitHub/Git-authoritative ask, idempotently by comment id."""
        read = self._read()
        existing = [a for a in read.asks
                    if a["repo"] == repo and a["issue"] == issue and a["comment_id"] == comment_id]
        if existing:
            return existing[0]
        ask = {"repo": repo, "issue": issue, "comment_id": comment_id, "asked_at": self._now(now)}
        self._write(read, asks=(*read.asks, ask))
        return ask

    def owner_last_comment_id(self, repo: str, issue: int) -> int:
        """The newest **recorded** owner comment on ``(repo, issue)``, or ``0``.

        The owner's comments are recorded as asks (that is what they are: the
        owner asking the thread to act).  A coordinator must read the freshness
        fence from here -- the durable, GitHub-visible record -- rather than
        trust a number handed to it, so a command can never claim to have seen a
        comment that is not in the record.
        """
        read = self._read()
        return max((int(a["comment_id"]) for a in read.asks
                    if a["repo"] == repo and int(a["issue"]) == issue), default=0)

    def commit_command(self, key: str, holder: str, *, generation: int,
                       expected_generation: int, seen_through: int | None = None,
                       repo: str | None = None, issue: int | None = None,
                       now: float | None = None) -> FencedLease:
        """Conditionally commit a coordinator command at the fence it was composed at.

        The seat must still be at ``expected_generation`` **and** held by
        ``holder``; the commit then appends the next generation for the same
        holder (the seat never moves to another holder on a mere command, and a
        live command is not a *displacement*, so the ordinary ``claim``'s
        live-lease guard does not apply here).  The append is one compare-and-swap
        on the ref's ETag, so two concurrent commands admit exactly one winner and
        a fence that moved between validate and publish is refused rather than
        silently accepted.

        When ``seen_through`` is given -- with the ``repo``/``issue`` thread it
        belongs to -- the owner-freshness fence is re-read from the *same*
        snapshot as the seat, so an owner comment that landed after the caller's
        validate, at the same generation where the seat check alone cannot see it,
        holds the command rather than letting a stale one commit.
        """
        slot = scoped_lease_key(key, COORDINATOR)
        moment = self._now(now)
        read = self._read()
        current = self._current(read, slot)
        held = 0 if current is None else current.generation
        if current is None or current.generation != expected_generation:
            raise StoreConflict(
                f"coordinator seat {slot!r} is at generation {held}, not the expected "
                f"{expected_generation}; a fenced command never commits")
        if current.holder != holder:
            raise StoreConflict(
                f"coordinator seat {slot!r} is held by {current.holder!r}, not "
                f"{holder!r}; a fenced command never commits")
        if not current.live(moment):
            raise StoreConflict(
                f"coordinator seat {slot!r} generation {current.generation} ended at "
                f"{current.expires_at}; a lapsed command never commits")
        if generation != expected_generation:
            raise StoreConflict(
                f"the command names generation {generation} but the seat is at "
                f"{expected_generation}; the command is stale")
        if seen_through is not None:
            if repo is None or issue is None:
                raise StoreConflict(
                    "a freshness-checked commit names the thread (repo, issue) it "
                    "fences; refusing rather than committing unchecked")
            owner_last = max(
                (int(a["comment_id"]) for a in read.asks
                 if a["repo"] == repo and int(a["issue"]) == issue), default=0)
            if seen_through < owner_last:
                raise StoreConflict(
                    f"the command saw owner comment {seen_through} but the owner has "
                    f"posted {owner_last} since; the stale command never commits")
        fields: dict[str, Any] = {
            "key": slot, "holder": holder, "operation_id": current.operation_id,
            "generation": current.generation + 1, "acquired_at": moment,
            "ttl_seconds": current.ttl_seconds, "released_at": None,
            "predecessor": current.predecessor,
        }
        lease = FencedLease.from_dict(fields)
        self._write(read, leases=(*read.leases, lease))
        return lease

    def resolve(self, repo: str, issue: int, comment_id: int, *,
                now: float | None = None) -> Mapping[str, Any]:
        """Record the resolution that closes one ask, idempotently by comment id."""
        read = self._read()
        existing = [r for r in read.resolutions
                    if r["repo"] == repo and r["issue"] == issue and r["comment_id"] == comment_id]
        if existing:
            return existing[0]
        resolution = {"repo": repo, "issue": issue, "comment_id": comment_id,
                      "resolved_at": self._now(now)}
        self._write(read, resolutions=(*read.resolutions, resolution))
        return resolution

    # -- internals ---------------------------------------------------------
    def _now(self, now: float | None) -> float:
        return float(self.clock() if now is None else now)

    def _read(self) -> _Read:
        try:
            text, etag = self.ref.fetch()
        except StoreRefused:
            raise
        except Exception as exc:  # an unreachable GitHub/Git is a refusal, not a blank read
            raise StoreRefused(f"the coordination ref could not be read: {exc}") from exc
        snapshot = parse_coordination(text)
        return _Read(leases=tuple(FencedLease.from_dict(raw) for raw in snapshot.leases),
                     asks=snapshot.asks, resolutions=snapshot.resolutions,
                     bindings=_bindings(_document(text)), etag=str(etag or ""))

    @staticmethod
    def _current(read: _Read, key: str) -> FencedLease | None:
        """The latest record for ``key``: the highest generation, last written.

        The log is append-only, so a release appends a record *after* the lease
        it closes and shares that lease's generation.  Selecting the last record
        at the highest generation matches ``SQLiteRuntimeCache._materialise``
        (``>=``, last-wins) exactly, so the authority and its projection never
        disagree about who holds the key.
        """
        current: FencedLease | None = None
        for lease in read.leases:
            if lease.key != key:
                continue
            if current is None or lease.generation >= current.generation:
                current = lease
        return current

    def _write(self, read: _Read, *, leases=None, asks=None, resolutions=None,
               bindings=None) -> str:
        document = {
            "version": VERSION,
            "leases": [l.to_dict() for l in (read.leases if leases is None else leases)],
            "asks": list(read.asks if asks is None else asks),
            "resolutions": list(read.resolutions if resolutions is None else resolutions),
            "bindings": {key: binding.to_dict()
                         for key, binding in sorted((read.bindings if bindings is None
                                                     else bindings).items())},
        }
        text = json.dumps(document, sort_keys=True, indent=2) + "\n"
        return self.ref.push(text, expected_etag=read.etag)
