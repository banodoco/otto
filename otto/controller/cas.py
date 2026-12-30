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
unconditionally.

The transport itself is not written here. It is the shared, standard-library-only
leaf :class:`otto.core.git_cas.GitTreeCas`, which this module reaches without a
strata edge (``adapters -> core`` is allowed, and the leaf imports nothing from
the wider ``otto`` package). :class:`GitCas` keeps only the controller's own
vocabulary -- the schema, the blob name, the ref namespace and its refusal
classes -- and hands every Git read and conditional push to the leaf.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Mapping

from ..core.git_cas import (
    CANONICAL_SLOT_RE,
    GitCasConflict,
    GitCasRefused,
    GitTreeCas,
    canonical_utc_slot,
    ref_ancestors,
    ref_namespace_collisions,
)

__all__ = [
    "CANONICAL_SLOT_RE",
    "DEFAULT_BLOB",
    "FenceConflict",
    "GitCas",
    "MIRROR_REF",
    "REF_ROOT",
    "SCHEMA",
    "ControllerRefused",
    "canonical_utc_slot",
    "ref_ancestors",
    "ref_namespace_collisions",
    "schedule_ref",
]

#: The controller's refusal vocabulary *is* the leaf's: one spelling of either,
#: so a caller catching the controller class catches every refusal the same leaf
#: raises (``otto.coordination`` aliases its own pair to the leaf the same way).
ControllerRefused = GitCasRefused
FenceConflict = GitCasConflict


#: The schedule document's schema, refused when it is anything else. The relay's
#: half (``relay/controller_fence.py``) writes the same number, and either side
#: refuses a document it does not recognise rather than guessing at its fields.
SCHEMA = 1

#: The blob each schedule document is written as, at its ref's root tree.
DEFAULT_BLOB = "schedule.json"

#: The local ref a mirror fetches a remote ref into. Owned by the shared leaf
#: (``otto.core.git_cas.DEFAULT_MIRROR_REF``); kept here as the controller's
#: historical spelling. It never leaves the disposable mirror.
MIRROR_REF = "refs/otto/controller/mirror"

#: The ref namespace the controller fences under. One ref per schedule: a single
#: ref for every schedule would make two unrelated schedules contend, and two
#: refs would make a slot reservation non-atomic with its ownership check.
REF_ROOT = "refs/otto/coordination/schedules"


def schedule_ref(schedule_id: str) -> str:
    """The one ref a schedule's fence lives on."""
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$", schedule_id or "") or ".." in schedule_id:
        raise ControllerRefused(f"schedule id {schedule_id!r} is not a safe ref component")
    return f"{REF_ROOT}/{schedule_id}"


def _validate_document(document: Mapping[str, Any]) -> Mapping[str, Any]:
    schema = document.get("schema")
    if schema != SCHEMA:
        raise ControllerRefused(
            f"schedule document schema {schema!r} is not 1; refusing to read it"
        )
    if not isinstance(document.get("slots"), Mapping):
        raise ControllerRefused("schedule document carries no slots mapping")
    return document


class ControllerGit(GitTreeCas):
    """Bound remote operations without changing the shared CAS transport."""

    def _git(self, args, *, cwd=None, env=None):
        try:
            return subprocess.run(
                ["git", *args], cwd=cwd, text=True, capture_output=True, input="",
                timeout=4, env={**os.environ, **(env or {}), "GIT_TERMINAL_PROMPT": "0"})
        except subprocess.TimeoutExpired as exc:
            # In particular a lost push reply is not proof the push failed.
            raise ControllerRefused(f"controller git {args[0]} timed out") from exc


class GitCas:
    """One ref, read and written with compare-and-swap, as a local bare mirror.

    ``remote`` is any git remote — a path to a local bare repository in tests, a
    real ``origin`` in production. ``ref`` defaults to
    ``refs/otto/coordination/schedules/<schedule_id>`` and the document is the
    ``DEFAULT_BLOB`` blob at that ref's root tree.

    The Git work is the shared, dependency-free :class:`otto.core.git_cas.GitTreeCas`;
    this class binds it to the controller's refusal classes and document shape.
    """

    def __init__(self, remote: str, *, ref: str, blob: str = DEFAULT_BLOB,
                 mirror: Path | str | None = None) -> None:
        self.remote = str(remote)
        if not self.remote:
            raise ControllerRefused("a git remote is required")
        self.ref = str(ref)
        self.blob = str(blob)
        # ``mirror`` is accepted for callers that used to pin the disposable
        # mirror's directory; the shared leaf owns its own, so it is not needed.
        self._cas = ControllerGit(self.remote, ref=self.ref, error=ControllerRefused,
                                  conflict=FenceConflict)

    # -- reads ------------------------------------------------------------ #
    def remote_sha(self) -> str | None:
        """The ref's current sha at the remote, or ``None`` when it does not exist."""
        return self._cas.remote_sha()

    def list_refs(self) -> list[str]:
        """Every ref name the remote currently advertises, sorted.

        The whole advertisement is read — not just this fence's own ref —
        because the collision this guards against is between *siblings* and
        their shared ancestor directory, not within one ref's own history.
        """
        return self._cas.list_refs()

    def assert_ref_namespace_free(self, ref: str | None = None) -> None:
        """Refuse when the remote already holds a ref that collides with ``ref``.

        Proved *before* the fence writes, so a namespace collision is a refusal
        with nothing written rather than a first write that silently makes the
        second impossible.
        """
        self._cas.assert_namespace_free(ref)

    def read(self) -> tuple[str | None, dict[str, Any]]:
        """Read ``(sha, document)`` together — the base for one CAS write.

        An absent ref reads as ``(None, skeleton)``; a concurrent writer between
        the sha read and the fetch is caught by the push lease, not here.
        """
        sha, blobs = self._cas.read_tree()
        if sha is None:
            return None, {"schema": SCHEMA, "generation": 0, "ownership": None, "slots": {},
                          "updated_at": None}
        payload = blobs.get(self.blob)
        if payload is None:
            raise ControllerRefused(f"{self.ref} does not carry {self.blob}")
        try:
            document = json.loads(payload.decode("utf-8"))
        except ValueError as exc:
            raise ControllerRefused(f"the schedule document is not readable JSON: {exc}") from exc
        return sha, dict(_validate_document(document))

    # -- write ----------------------------------------------------------- #
    def compare_and_swap(self, document: Mapping[str, Any], *, expected: str | None) -> str:
        """CAS-push ``document``; refuse (never overwrite) if the ref moved.

        ``expected`` is the sha this writer based its document on — ``None``
        means "the ref must still not exist". A conflict raises
        :class:`FenceConflict` and leaves the remote untouched.
        """
        payload = json.dumps(document, sort_keys=True, indent=2)
        return self._cas.write_tree(
            {self.blob: payload}, expected=expected, ref=self.ref,
            message=f"controller: {self.ref} @ {document.get('updated_at')}")

    def close(self) -> None:
        """Drop the disposable mirror. A no-op for a caller-supplied mirror."""
        self._cas.close()
