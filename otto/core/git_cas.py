"""P4-2a: the dependency-free Git compare-and-swap leaf.

One ref, one root tree, one atomic step. :class:`GitTreeCas` reads a ref's whole
root tree -- ``git ls-remote`` for the sha, ``git fetch`` into a disposable mirror
for the objects -- and writes it back with
``git push --force-with-lease=<ref>:<expected>``, so a writer based on a stale read
is refused and nothing is ever overwritten. There is no ``flock``, no SQLite and
no S3 lock: two hosts with no shared filesystem fence each other through Git
alone. The ref's tree may carry several named sub-documents, and every write
rebuilds the tree it read, so one writer never drops a sibling it did not touch.

It is a *leaf*: standard library only, importing nothing from the wider ``otto``
package. Both the ``packs:runtime`` writers (``otto.coordination``'s WR-2 dispatch
ledger and ``otto.runtime.github_authority``'s runtime authority) reach it without
a stratum edge, and a pinned ``adapters`` reader may reach it the same way. What
lives here is the transport and nothing else: the ref name, the blob names, the
document schemas and the error vocabulary stay with the callers, which pass their
own refusal classes in.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "CANONICAL_SLOT_RE",
    "COMMIT_ENV",
    "DEFAULT_MIRROR_REF",
    "GitCasConflict",
    "GitCasRefused",
    "GitTreeCas",
    "canonical_utc_slot",
    "ref_ancestors",
    "ref_namespace_collisions",
]


class GitCasRefused(RuntimeError):
    """A Git compare-and-swap operation was refused and nothing was written."""


class GitCasConflict(GitCasRefused):
    """A conditional push lost: the ref moved under this writer."""


#: A deterministic bot identity for every ref commit, so the ref's history is
#: reproducible and no operator's global git identity leaks into it.
COMMIT_ENV = {
    "GIT_AUTHOR_NAME": "otto-coordination",
    "GIT_AUTHOR_EMAIL": "coordination@otto.invalid",
    "GIT_COMMITTER_NAME": "otto-coordination",
    "GIT_COMMITTER_EMAIL": "coordination@otto.invalid",
}

#: The local ref a mirror fetches a remote ref into. It never leaves the
#: disposable mirror, so one spelling serves every ref and every caller.
DEFAULT_MIRROR_REF = "refs/otto/mirror"

#: ``YYYY-MM-DDTHH:MM:SSZ`` -- the one spelling of a canonical UTC slot. Fixed
#: width and zero-padded on purpose: the canonical spelling is also the sort
#: order, and a slot that is not exactly this shape is refused rather than
#: normalised into a different instant than the caller meant.
CANONICAL_SLOT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def canonical_utc_slot(moment: datetime | str) -> str:
    """Render ``moment`` as the canonical UTC slot string ``YYYY-MM-DDTHH:MM:SSZ``.

    A naive ``datetime`` is treated as UTC, an aware one is converted to UTC, and
    a string must already be canonical -- parsing a loose string into an instant
    would let two spellings of one slot slip past the uniqueness key.
    """
    if isinstance(moment, str):
        text = moment.strip()
        if not CANONICAL_SLOT_RE.match(text):
            raise GitCasRefused(
                f"slot {moment!r} is not canonical UTC ISO-8601 (YYYY-MM-DDTHH:MM:SSZ)")
        try:
            datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError as exc:
            raise GitCasRefused(f"slot {moment!r} is not a real instant: {exc}") from exc
        return text
    if not isinstance(moment, datetime):
        raise GitCasRefused(
            f"slot {moment!r} is neither a datetime nor a canonical string")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ref_ancestors(ref: str) -> list[str]:
    """Every strict prefix path of ``ref``.

    ``refs/otto/coordination/schedules/x`` has the ancestors
    ``refs/otto/coordination`` and ``refs/otto/coordination/schedules``. On a
    conventional Git ref store each of those is the *directory* the ref's own
    file would sit in, so a ref equal to one of them cannot coexist with it.
    """
    parts = str(ref).split("/")
    return ["/".join(parts[:index]) for index in range(1, len(parts))]


def ref_namespace_collisions(ref: str, existing: Iterable[str]) -> list[tuple[str, str]]:
    """The conventional-ref-store collisions between ``ref`` and ``existing``.

    A loose Git ref is a file below ``<gitdir>/refs``. ``refs/otto/coordination``
    (a file) and ``refs/otto/coordination/schedules/x`` (which needs
    ``refs/otto/coordination`` to be a directory) therefore cannot both exist:
    git refuses whichever is written second with ``cannot lock ref ... exists``,
    *after* the caller believed it had fenced. Either side may be the ancestor --
    the pair ``(ancestor, descendant)`` is returned for every collision.
    """
    ref = str(ref)
    ancestors = set(ref_ancestors(ref))
    collisions: list[tuple[str, str]] = []
    for other in existing:
        other = str(other)
        if other == ref:
            continue
        if other in ancestors:
            collisions.append((other, ref))
        elif ref in ref_ancestors(other):
            collisions.append((ref, other))
    return collisions


class GitTreeCas:
    """One ref's whole root tree, read and compare-and-swap written through Git.

    ``remote`` is any git remote -- a path to a local bare repository in tests, a
    real ``origin`` in production. ``error`` and ``conflict`` are the refusal
    classes this seam raises in: the caller keeps its own vocabulary, and the
    leaf never invents a second one.
    """

    def __init__(self, remote: str, *, ref: str, mirror_ref: str = DEFAULT_MIRROR_REF,
                 error: type[Exception] = GitCasRefused,
                 conflict: type[Exception] = GitCasConflict) -> None:
        if not isinstance(remote, str) or not remote.strip():
            raise error("a git remote is required")
        self.remote = remote.strip()
        self.ref = str(ref)
        self.mirror_ref = str(mirror_ref)
        self._error = error
        self._conflict = conflict
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self.mirror: Path | None = None

    # -- subprocess --------------------------------------------------------
    def _git(self, args: Sequence[str], *, cwd: Path | None = None,
             env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True,
                              check=False, env={**os.environ, **(env or {})}, input="")

    def _stdin(self, args: Sequence[str], data: bytes, *,
               env: Mapping[str, str] | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=self._ensure_mirror(), input=data,
                                capture_output=True, check=False,
                                env={**os.environ, **(env or {})})
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip() or "git refused"
            raise self._error(f"git {' '.join(args)} failed: {detail}")
        return result.stdout.decode("utf-8", "replace").strip()

    def _ensure_mirror(self) -> Path:
        """The one disposable bare mirror this seam reads and writes through."""
        if self.mirror is None:
            self._tmp = tempfile.TemporaryDirectory()
            self.mirror = Path(self._tmp.name) / "mirror.git"
            init = self._git(["init", "--bare", "--quiet", str(self.mirror)])
            if init.returncode != 0:
                raise self._error(
                    f"cannot create a mirror for {self.remote}: {init.stderr.strip()}")
        return self.mirror

    def close(self) -> None:
        """Drop the disposable mirror. The seam holds no other local state."""
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None
            self.mirror = None

    # -- read --------------------------------------------------------------
    def remote_sha(self, ref: str | None = None) -> str | None:
        """The ref's current sha at the remote, or ``None`` when it does not exist."""
        ref = self.ref if ref is None else str(ref)
        result = self._git(["ls-remote", self.remote, ref])
        if result.returncode != 0:
            detail = result.stderr.strip() or "remote unreachable"
            raise self._error(f"cannot read {ref} from {self.remote}: {detail}")
        for line in result.stdout.splitlines():
            sha, _, name = line.partition("\t")
            if name == ref:
                return sha
        return None

    def list_refs(self) -> list[str]:
        """Every ref name the remote currently advertises, sorted.

        The whole advertisement is read -- not just this seam's own ref --
        because the collision this guards against is between *siblings* and
        their shared ancestor directory, not within one ref's own history.
        """
        result = self._git(["ls-remote", "--refs", self.remote])
        if result.returncode != 0:
            detail = result.stderr.strip() or "remote unreachable"
            raise self._error(f"cannot list refs at {self.remote}: {detail}")
        names: list[str] = []
        for line in result.stdout.splitlines():
            _sha, _, name = line.partition("\t")
            if name:
                names.append(name)
        return sorted(names)

    def assert_namespace_free(self, ref: str | None = None) -> None:
        """Refuse when the remote already holds a ref that collides with ``ref``.

        Proved *before* the first write, so a namespace collision is a refusal
        with nothing written rather than a first write that silently makes the
        second impossible.
        """
        target = self.ref if ref is None else str(ref)
        collisions = ref_namespace_collisions(target, self.list_refs())
        if collisions:
            rendered = ", ".join(f"{ancestor} <-> {descendant}"
                                 for ancestor, descendant in collisions)
            raise self._error(
                f"{target} collides with an existing ref on a conventional Git ref "
                f"store ({rendered}); refs/otto/coordination and its children cannot "
                f"coexist")

    def read_tree(self, ref: str | None = None) -> tuple[str | None, dict[str, bytes]]:
        """Read the ref's whole root tree as ``{blob name: bytes}``, read-only.

        The tree is read whole so a writer can rebuild it without dropping a
        sibling sub-document, and the ref sha it returns is the ETag the push
        leases on.
        """
        ref = self.ref if ref is None else str(ref)
        sha = self.remote_sha(ref)
        if sha is None:
            return None, {}
        mirror = self._ensure_mirror()
        fetched = self._git(["fetch", "--no-tags", "--quiet", self.remote,
                             f"+{ref}:{self.mirror_ref}"], cwd=mirror)
        if fetched.returncode != 0:
            detail = fetched.stderr.strip() or "fetch failed"
            raise self._error(f"cannot read objects from {self.remote}: {detail}")
        tip = self._git(["rev-parse", self.mirror_ref], cwd=mirror).stdout.strip()
        listing = self._git(["ls-tree", tip], cwd=mirror)
        if listing.returncode != 0:
            detail = listing.stderr.strip() or "cannot list the tree"
            raise self._error(f"cannot read {ref}'s tree: {detail}")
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
                raise self._error(f"cannot read {ref}:{name}: {detail}")
            blobs[name] = shown.stdout
        return tip, blobs

    # -- write -------------------------------------------------------------
    def write_tree(self, blobs: Mapping[str, bytes | str], *, expected: str | None,
                   ref: str | None = None, message: str = "coordination: document") -> str:
        """CAS-push one ref's whole root tree; refuse (never overwrite) if it moved.

        ``expected`` is the sha this writer based its tree on -- ``None`` means
        "the ref must still not exist". The push leases on it, so a tree that
        moved under this writer is refused and the remote is left untouched.
        """
        ref = self.ref if ref is None else str(ref)
        if not blobs:
            raise self._error("a coordination tree needs at least one blob")
        mirror = self._ensure_mirror()
        lines = []
        for name in sorted(blobs):
            payload: Any = blobs[name]
            if isinstance(payload, str):
                payload = payload.encode("utf-8")
            oid = self._stdin(["hash-object", "-w", "--stdin"], payload)
            lines.append(f"100644 blob {oid}\t{name}\n")
        result = subprocess.run(["git", "mktree"], cwd=mirror,
                                input="".join(lines).encode("utf-8"),
                                capture_output=True, check=False, env=os.environ.copy())
        if result.returncode != 0:
            raise self._error(
                f"cannot build the coordination tree: {result.stderr.decode().strip()}")
        tree = result.stdout.decode().strip()
        args = ["commit-tree", tree]
        if expected:
            args += ["-p", expected]
        args += ["-m", message]
        commit = self._stdin(args, b"", env=COMMIT_ENV)
        lease = f"--force-with-lease={ref}:{expected or ''}"
        pushed = self._git(["push", "--quiet", self.remote, f"{commit}:{ref}", lease],
                           cwd=mirror)
        if pushed.returncode != 0:
            detail = pushed.stderr.strip() or "conditional push refused"
            raise self._conflict(
                f"the coordination ref {ref} moved under this writer; nothing was "
                f"written ({detail})")
        return commit
