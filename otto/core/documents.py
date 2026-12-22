"""One home for the read model's shared document parsers (P1-2).

Dossier B named three ``same-format-parser`` duplicates, each reached from two
files. Each is defined here once and every former site reads it from here:

* the root-anchored glob matcher — ``otto/checks.py`` and ``otto/templates.py``;
* the ``owner/name`` repository pattern — ``otto/records.py`` and
  ``otto/repos.py``;
* the fenced-block regex — ``otto/views.py`` and ``otto/checks.py``.

This module is a leaf: it imports only the standard library, so any module may
read it without risking a cycle. ``parse`` and ``matches`` are the published
Documents seam (P1-4) — public, ``_``-free, and stable across a pin bump.
"""
from __future__ import annotations

import re
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Union

__all__ = ["matches", "parse", "REPO_SEGMENT", "REPO", "REPO_PATTERN", "FENCE"]

PathLike = Union[str, Path]

#: One path segment of a repository slug: the conservative GitHub set, so a
#: leading ``-`` or ``.`` cannot start one.
REPO_SEGMENT = r"[A-Za-z0-9][A-Za-z0-9._-]*"
#: ``owner/name`` — the only repository spelling core accepts, as a fragment.
REPO = rf"{REPO_SEGMENT}/{REPO_SEGMENT}"
#: The same repository spelling, compiled and matched in full.
REPO_PATTERN = re.compile(REPO)

#: Fenced code (`` ``` `` or ``~~~``): handles a longer closing fence and an
#: example left open through end of file, and matches the whole block from its
#: opening line. The record reader's fence rules, in one regex.
FENCE = re.compile(r"(?ms)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*$")


def parse(pattern: str) -> tuple[str, ...]:
    """Normalise a root-anchored glob pattern into its component segments.

    Empty and ``.`` segments are dropped, so a trailing or doubled slash does
    not silently become a literal component that can never match.
    """
    return tuple(part for part in pattern.split("/") if part not in {"", "."})


def matches(path: PathLike, pattern: str) -> bool:
    """Root-anchored, case-sensitive glob matching on path components."""
    parts = PurePosixPath(str(path)).parts
    patterns = parse(pattern)

    def match(i, j):
        if j == len(patterns):
            return i == len(parts)
        if patterns[j] == "**":
            return match(i, j + 1) or (i < len(parts) and match(i + 1, j))
        return (i < len(parts) and fnmatchcase(parts[i], patterns[j])
                and match(i + 1, j + 1))

    return match(0, 0)
