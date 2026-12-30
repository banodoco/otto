"""The one GitHub ``owner/name`` grammar (P3-R1.2).

Every GitHub call Otto makes names its repository through this one rule, so a
malformed repository is refused before a request is built.  It is pure ``re``
over a string -- no I/O and no wider ``otto`` import -- so it lives in
``core``: the ``adapters``' GitHub reader (:mod:`otto.gh`) reaches it without
the upward ``adapters -> engine`` edge it used to need, and the ``engine``'s
bound effects (:mod:`otto.effects`) import it the same way.
"""
from __future__ import annotations

import re

_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")


def repository_name(repo) -> str:
    """One owner/name rule for every GitHub call Otto makes."""
    if (not isinstance(repo, str)
            or not _REPOSITORY.fullmatch(repo)
            or repo.split("/")[1] in (".", "..")):
        raise ValueError("GitHub repository must be owner/name")
    return repo
