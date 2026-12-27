"""P4-5a: the dependency-free Git compare-and-swap primitive.

Why this module exists rather than ``from otto.coordination import
CoordinationStore``: ``otto.coordination`` is *not* dependency-isolated. It
imports ``otto.wake`` for its lease contract, and ``otto.wake`` transitively
imports ``otto.runtime.allocation``/``brief``/``context``/``lanes``/``launch``/
``lead_digest``/``routing``/``supervisor``. Importing ``otto.coordination``
therefore drags the whole runtime package into ``sys.modules``, which is exactly
what a pinned leaf controller may not depend on. The proof is
``tests/test_controller_p4_5a.py::ImportClosureTest``.

What is kept is the *contract*, not the module: one document per ref, read with
``git ls-remote`` + ``fetch`` into a disposable mirror, written with
``git push --force-with-lease=<ref>:<expected>``. A lost push raises
:class:`FenceConflict` and changes nothing; nothing is ever force-pushed
unconditionally. Only the standard library is imported here.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


class ControllerRefused(RuntimeError):
    """A controller operation was refused and nothing was written."""


class FenceConflict(ControllerRefused):
    """A conditional push lost: the ref moved under this writer."""


#: A deterministic bot identity for every ref commit, so the ref's history is
#: reproducible and no operator's global git identity leaks into it.
_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": "otto-controller",
    "GIT_AUTHOR_EMAIL": "controller@otto.invalid",
    "GIT_COMMITTER_NAME": "otto-controller",
    "GIT_COMMITTER_EMAIL": "controller@otto.invalid",
}

#: The schedule document's schema, refused when it is anything else. The relay's
#: half (``relay/controller_fence.py``) writes the same number, and either side
#: refuses a document it does not recognise rather than guessing at its fields.
SCHEMA = 1

#: The blob each schedule document is written as, at its ref's root tree.
DEFAULT_BLOB = "schedule.json"

#: The local ref a mirror fetches a remote ref into.
MIRROR_REF = "refs/otto/controller/mirror"

#: The ref namespace the controller fences under. One ref per schedule: a single
#: ref for every schedule would make two unrelated schedules contend, and two
#: refs would make a slot reservation non-atomic with its ownership check.
REF_ROOT = "refs/otto/coordination/schedules"

#: ``YYYY-MM-DDTHH:MM:SSZ`` — the one spelling of a canonical UTC slot. Fixed
#: width and zero-padded on purpose: the canonical spelling is also the sort
#: order, and a slot that is not exactly this shape is refused rather than
#: normalised into a different instant than the caller meant.
CANONICAL_SLOT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def canonical_utc_slot(moment: datetime | str) -> str:
    """Render ``moment`` as the canonical UTC slot string ``YYYY-MM-DDTHH:MM:SSZ``.

    A naive ``datetime`` is treated as UTC, an aware one is converted to UTC, and
    a string must already be canonical — parsing a loose string into an instant
    would let two spellings of one slot slip past the uniqueness key.
    """
    if isinstance(moment, str):
        text = moment.strip()
        if not CANONICAL_SLOT_RE.match(text):
            raise ControllerRefused(
                f"slot {moment!r} is not canonical UTC ISO-8601 (YYYY-MM-DDTHH:MM:SSZ)"
            )
        try:
            datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError as exc:
            raise ControllerRefused(f"slot {moment!r} is not a real instant: {exc}") from exc
        return text
    if not isinstance(moment, datetime):
        raise ControllerRefused(f"slot {moment!r} is neither a datetime nor a canonical string")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def schedule_ref(schedule_id: str) -> str:
    """The one ref a schedule's fence lives on."""
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$", schedule_id or "") or ".." in schedule_id:
        raise ControllerRefused(f"schedule id {schedule_id!r} is not a safe ref component")
    return f"{REF_ROOT}/{schedule_id}"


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
    *after* the caller believed it had fenced. Either side may be the ancestor —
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


def _validate_document(document: Mapping[str, Any]) -> Mapping[str, Any]:
    schema = document.get("schema")
    if schema != SCHEMA:
        raise ControllerRefused(
            f"schedule document schema {schema!r} is not 1; refusing to read it"
        )
    if not isinstance(document.get("slots"), Mapping):
        raise ControllerRefused("schedule document carries no slots mapping")
    return document


class GitCas:
    """One ref, read and written with compare-and-swap, as a local bare mirror.

    ``remote`` is any git remote — a path to a local bare repository in tests, a
    real ``origin`` in production. ``ref`` defaults to
    ``refs/otto/coordination/schedules/<schedule_id>`` and the document is the
    ``DEFAULT_BLOB`` blob at that ref's root tree.
    """

    def __init__(self, remote: str, *, ref: str, blob: str = DEFAULT_BLOB,
                 mirror: Path | str | None = None) -> None:
        self.remote = str(remote)
        if not self.remote:
            raise ControllerRefused("a git remote is required")
        self.ref = str(ref)
        self.blob = str(blob)
        self._owns_tmp: Path | None = None
        if mirror is None:
            self._owns_tmp = Path(tempfile.mkdtemp(prefix="otto-controller-mirror-"))
            mirror = self._owns_tmp
        self.mirror = Path(mirror)

    # -- subprocess ------------------------------------------------------ #
    def _git(self, args: Sequence[str], *, env: Mapping[str, str] | None = None,
             text: bool = True) -> subprocess.CompletedProcess:
        result = subprocess.run(
            ["git", *args], cwd=self.mirror, capture_output=True, text=text, check=False,
            input="" if text else b"", env={**os.environ, **(env or {})},
        )
        if not text:
            result.stdout = result.stdout.decode("utf-8", "replace")
            result.stderr = result.stderr.decode("utf-8", "replace")
        return result

    def _stdin(self, args: Sequence[str], data: bytes, *,
               env: Mapping[str, str] | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=self.mirror, input=data,
                                capture_output=True, check=False,
                                env={**os.environ, **(env or {})})
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip() or "git refused"
            raise ControllerRefused(f"git {' '.join(args)} failed: {detail}")
        return result.stdout.decode("utf-8", "replace").strip()

    def _ensure_mirror(self) -> None:
        self.mirror.mkdir(parents=True, exist_ok=True)
        if not (self.mirror / "HEAD").exists() and not (self.mirror / "objects").exists():
            init = self._git(["init", "--bare", "--quiet", str(self.mirror)])
            if init.returncode != 0:
                raise ControllerRefused(
                    f"cannot create a mirror for {self.remote}: {init.stderr.strip()}")

    def close(self) -> None:
        """Drop the disposable mirror. A no-op for a caller-supplied mirror."""
        if self._owns_tmp is not None:
            subprocess.run(["rm", "-rf", str(self._owns_tmp)], check=False)
            self._owns_tmp = None

    # -- read ------------------------------------------------------------ #
    def remote_sha(self) -> str | None:
        """The ref's current sha at the remote, or ``None`` when it does not exist."""
        result = self._git(["ls-remote", self.remote, self.ref])
        if result.returncode != 0:
            detail = result.stderr.strip() or "remote unreachable"
            raise ControllerRefused(f"cannot read {self.ref} from {self.remote}: {detail}")
        for line in result.stdout.splitlines():
            sha, _, name = line.partition("\t")
            if name == self.ref:
                return sha
        return None

    def list_refs(self) -> list[str]:
        """Every ref name the remote currently advertises, sorted.

        The whole advertisement is read — not just this fence's own ref —
        because the collision this guards against is between *siblings* and
        their shared ancestor directory, not within one ref's own history.
        """
        result = self._git(["ls-remote", "--refs", self.remote])
        if result.returncode != 0:
            detail = result.stderr.strip() or "remote unreachable"
            raise ControllerRefused(f"cannot list refs at {self.remote}: {detail}")
        names: list[str] = []
        for line in result.stdout.splitlines():
            _sha, _, name = line.partition("\t")
            if name:
                names.append(name)
        return sorted(names)

    def assert_ref_namespace_free(self, ref: str | None = None) -> None:
        """Refuse when the remote already holds a ref that collides with ``ref``.

        Proved *before* the fence writes, so a namespace collision is a refusal
        with nothing written rather than a first write that silently makes the
        second impossible.
        """
        target = ref or self.ref
        collisions = ref_namespace_collisions(target, self.list_refs())
        if collisions:
            rendered = ", ".join(f"{a} <-> {b}" for a, b in collisions)
            raise ControllerRefused(
                f"{target} collides with an existing ref on a conventional Git ref "
                f"store ({rendered}); refs/otto/coordination and its children cannot "
                f"coexist")

    def read(self) -> tuple[str | None, dict[str, Any]]:
        """Read ``(sha, document)`` together — the base for one CAS write.

        An absent ref reads as ``(None, skeleton)``; a concurrent writer between
        the sha read and the fetch is caught by the push lease, not here.
        """
        sha = self.remote_sha()
        if sha is None:
            return None, {"schema": SCHEMA, "generation": 0, "ownership": None, "slots": {},
                          "updated_at": None}
        self._ensure_mirror()
        fetched = self._git(["fetch", "--no-tags", "--quiet", self.remote,
                             f"+{self.ref}:{MIRROR_REF}"])
        if fetched.returncode != 0:
            detail = fetched.stderr.strip() or "fetch failed"
            raise ControllerRefused(f"cannot read objects from {self.remote}: {detail}")
        tip = self._git(["rev-parse", MIRROR_REF]).stdout.strip()
        # The base is read at the fetched tip, not at ``sha``: the two are equal
        # unless another host pushed in between, in which case the lease on
        # ``sha`` refuses the write and the caller re-reads.
        shown = self._git(["show", f"{tip}:{self.blob}"])
        if shown.returncode != 0:
            raise ControllerRefused(
                f"{self.ref} does not carry {self.blob}: {shown.stderr.strip() or 'missing blob'}")
        try:
            payload = json.loads(shown.stdout)
        except ValueError as exc:
            raise ControllerRefused(f"the schedule document is not readable JSON: {exc}") from exc
        return sha, dict(_validate_document(payload))

    # -- write ----------------------------------------------------------- #
    def compare_and_swap(self, document: Mapping[str, Any], *, expected: str | None) -> str:
        """CAS-push ``document``; refuse (never overwrite) if the ref moved.

        ``expected`` is the sha this writer based its document on — ``None``
        means "the ref must still not exist". A conflict raises
        :class:`FenceConflict` and leaves the remote untouched.
        """
        self._ensure_mirror()
        payload = json.dumps(document, sort_keys=True, indent=2).encode("utf-8")
        blob = self._stdin(["hash-object", "-w", "--stdin"], payload)
        line = f"100644 blob {blob}\t{self.blob}\n".encode("utf-8")
        result = subprocess.run(["git", "mktree"], cwd=self.mirror, input=line,
                                capture_output=True, check=False, env=os.environ.copy())
        if result.returncode != 0:
            raise ControllerRefused(
                f"cannot build the schedule tree: {result.stderr.decode().strip()}")
        tree = result.stdout.decode().strip()
        args = ["commit-tree", tree]
        if expected:
            args += ["-p", expected]
        args += ["-m", f"controller: {self.ref} @ {document.get('updated_at')}"]
        commit = self._stdin(args, b"", env=_COMMIT_ENV)
        lease = f"--force-with-lease={self.ref}:{expected or ''}"
        pushed = self._git(["push", "--quiet", self.remote, f"{commit}:{self.ref}", lease])
        if pushed.returncode != 0:
            detail = pushed.stderr.strip() or "conditional push refused"
            raise FenceConflict(
                f"{self.ref} moved under this writer; nothing was written ({detail})")
        return commit
