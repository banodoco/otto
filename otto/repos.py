"""``otto.repos`` — one workspace repository registry, and the refusal for the rest.

The loop read repositories from wherever it found them: ``lead_digest`` parsed a
board ref, the contribution reader trusted the target it was handed, and a broker
scope was whatever the caller named. Three readers, three lists, no single one to
read and none that refused a repository it did not name.

This module is the one source. A workspace declares its repositories once — as
bare ``owner/name`` strings, as ``{"ref": …}`` mappings, or through the monitored
board refs it already keeps — and every consumer reads :meth:`RepositoryRegistry.refs`.
A repository the registry does not name is refused with :class:`UnlistedRepository`,
never guessed, so a typo or a stray fork cannot silently enter the loop.

Core reads nothing and names no repository, workspace, account or endpoint: the
caller supplies the already observed registry document. Standard library only
(Python 3.11+).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .core.documents import REPO_SEGMENT as _SEGMENT, REPO_PATTERN as REF_PATTERN

__all__ = [
    "REF_PATTERN",
    "UnlistedRepository",
    "Repository",
    "RepositoryRegistry",
    "load_repository_registry",
]

#: A whole repository ref: ``owner/name``, optionally carrying an ``#<issue>``
#: suffix. Matched in full, so surrounding whitespace or a non-numeric, path-like
#: ``#`` suffix is refused rather than silently trimmed to a bare repository name.
#: The issue number is a real one: ``#0`` and ``#00`` name nothing on GitHub and
#: are refused rather than admitted as a repository ref.
_REF_RE = re.compile(rf"(?P<repo>{_SEGMENT}/{_SEGMENT})(?:#[1-9][0-9]*)?")

#: Keys under which a registry document lists its repositories.
_LIST_KEYS = ("repositories", "repos")
#: Keys under which an individual entry, or a monitored board ref, names one.
_REF_KEYS = ("ref", "repository", "repo", "name", "board")


class UnlistedRepository(ValueError):
    """A repository the registry does not name — never inferred, never admitted."""


def _segment_of(value: Any) -> str | None:
    """The exact ``owner/name`` a ref names, or ``None`` if it is not one.

    Only ``owner/name`` and ``owner/name#<issue>`` are refs, matched whole: a
    whitespace-padded value, a non-numeric or path-like ``#`` suffix, or any
    other deviation yields ``None`` and is refused, never trimmed to a bare name.
    """
    if not isinstance(value, str):
        return None
    match = _REF_RE.fullmatch(value)
    return match.group("repo") if match else None


def _refs_from_entry(entry: Any) -> list[str]:
    """Every repository named by one registry/monitor entry, in order."""
    if isinstance(entry, Mapping):
        for key in _REF_KEYS:
            found = _segment_of(entry.get(key))
            if found is not None:
                return [found]
        return []
    found = _segment_of(entry)
    return [found] if found is not None else []


def _canonical(listed: Iterable[Any]) -> list[str]:
    """Every well-formed ``owner/name`` a list of entries names, in order."""
    return [ref for entry in listed for ref in _refs_from_entry(entry)
            if REF_PATTERN.fullmatch(ref)]


@dataclass(frozen=True)
class Repository:
    ref: str
    role: str = "deliverable"
    control: tuple[str, ...] = ()


@dataclass(frozen=True)
class RepositoryRegistry:
    """An ordered, de-duplicated set of the repositories a workspace declares.

    Construction is total: a non-mapping document is an empty registry, and a
    malformed entry contributes nothing rather than a guessed name. Refusal lives
    in :meth:`require`, so a reader that must not guess calls it before acting.
    """

    refs: tuple[str, ...] = ()
    entries: tuple[Repository, ...] = ()

    def __post_init__(self) -> None:
        seen: list[str] = []
        for ref in self.refs:
            if not isinstance(ref, str) or not REF_PATTERN.fullmatch(ref):
                raise UnlistedRepository(f"not a repository ref: {ref!r}")
            if ref not in seen:
                seen.append(ref)
        object.__setattr__(self, "refs", tuple(seen))
        declared = {entry.ref: entry for entry in self.entries}
        object.__setattr__(self, "entries", tuple(
            declared[ref] if ref in declared else Repository(ref) for ref in seen))

    @classmethod
    def from_document(cls, document: Mapping[str, Any] | None) -> "RepositoryRegistry":
        """Read a workspace registry document into the single repository list.

        An explicit top-level ``repositories``/``repos`` declaration governs: it is
        read as declared, and an empty or wholly malformed one yields an empty
        registry rather than silently falling through to another section — a
        declaration that names no repository refuses every repository, it never
        guesses. Only when no such key is present are the monitored board refs
        under ``monitors``/``boards`` read: a workspace that already keeps those has
        already declared its repositories, and they are the same list. A malformed
        entry contributes nothing, and a later :meth:`require` refuses anything the
        document did not declare.
        """
        if not isinstance(document, Mapping):
            return cls()
        for key in _LIST_KEYS:
            if key not in document:
                continue
            listed = document[key]
            if not isinstance(listed, Iterable) or isinstance(listed, (str, bytes, Mapping)):
                return cls()
            entries = {}
            for entry in listed:
                for ref in _refs_from_entry(entry):
                    if ref in entries or not REF_PATTERN.fullmatch(ref):
                        continue
                    table = entry if isinstance(entry, Mapping) else {}
                    role, control = table.get("role", "deliverable"), table.get("control", ())
                    if (role in ("deliverable", "control") and isinstance(control, (list, tuple))
                            and all(isinstance(p, str) and p for p in control)):
                        entries[ref] = Repository(ref, role, tuple(control))
            return cls(tuple(entries), tuple(entries.values()))
        for key in ("monitors", "boards"):
            listed = document.get(key)
            if isinstance(listed, Iterable) and not isinstance(listed, (str, bytes, Mapping)):
                refs = _canonical(listed)
                if refs:
                    return cls(tuple(refs))
        return cls()

    def names(self, ref: Any) -> bool:
        """Whether this exact repository is declared (no case folding, no guessing)."""
        return isinstance(ref, str) and ref in self.refs

    def require(self, ref: Any) -> str:
        """Return ``ref`` if declared, else refuse — the reader never proceeds."""
        segment = _segment_of(ref)
        if segment is None or segment not in self.refs:
            raise UnlistedRepository(
                f"repository not in the workspace registry: {segment or ref!r}")
        return segment


def load_repository_registry(source: Mapping[str, Any] | str | Path | None) -> RepositoryRegistry:
    """Read the registry from a document or a JSON file; an absent file is empty.

    A missing registry is an empty registry, never an error: it refuses every
    repository rather than allowing an undeclared one, which is the safe default.
    """
    if source is None:
        return RepositoryRegistry()
    if isinstance(source, Mapping):
        return RepositoryRegistry.from_document(source)
    path = Path(source)
    if not path.is_file():
        return RepositoryRegistry()
    return RepositoryRegistry.from_document(json.loads(path.read_text(encoding="utf-8")))
