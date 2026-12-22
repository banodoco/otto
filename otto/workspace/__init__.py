"""The public Resolve seam (P1-4): ``workspace.resolve()``.

Named contract from the technical philosophy (§3). One callable resolves a
workspace root into the immutable read model, or refuses through the single
``P1-0b`` channel — never a bare value, never a leaked ``ValueError``:

* ``resolve(root, *, validate_registrations=True)`` returns an ``Outcome``:
  ``Outcome.resolved(workspace=...)`` on success, or ``Outcome.refused(...)``
  carrying the same ``code`` / ``detail`` / ``where`` the loader raised.
* ``Workspace`` is the public type of a resolved root.

This package is a leaf over ``otto.config`` and ``otto.outcomes`` and imports
no ``_``-private symbol of another module, so a template, pack or workspace may
depend on it across a pin bump.
"""
from __future__ import annotations

from pathlib import Path
from typing import Union

from otto.config import Workspace, WorkspaceConfig, load_workspace
from otto.outcomes import Outcome, Refused

__all__ = ["Workspace", "WorkspaceConfig", "resolve"]

PathLike = Union[str, Path]


def resolve(root: PathLike, *, validate_registrations: bool = True) -> Outcome:
    """Resolve ``root`` into a ``Workspace`` as an ``Outcome`` on the channel.

    A malformed declaration surfaces as a ``LocatedError`` (a ``Refused``) with
    its ``path:line``; a missing root or an absent ``otto.toml`` is the loader's
    own ``ValueError``. Both become a refused ``Outcome``, so a caller guards a
    single shape and never a bare exception.
    """
    try:
        workspace = load_workspace(root, validate_registrations=validate_registrations)
    except Refused as refusal:
        return Outcome.from_refused(refusal)
    except ValueError as exc:
        return Outcome.refused("unresolved-binding", str(exc))
    return Outcome.resolved(workspace=workspace)
