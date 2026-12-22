"""The public read-model facade (P1-4): ``application.describe``.

The Resolve contract's companion (technical philosophy §3). ``describe``
resolves a workspace through ``workspace.resolve`` and returns one plain,
JSON-able description of the read model — name, root, resolved paths, declared
record kinds and the planned views — as an ``Outcome``.

A resolution refusal is returned unchanged, so ``describe`` never raises for a
declaration the seam refuses. This module imports only the public seams and the
channel; it reaches no ``_``-private symbol of ``config`` or ``views``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Union

from otto.outcomes import Outcome
from otto.views import plan as _plan
from otto.workspace import Workspace, resolve as _resolve

__all__ = ["describe"]

PathLike = Union[str, Path]


def describe(target: Union[PathLike, Workspace], *,
             validate_registrations: bool = True) -> Outcome:
    """Describe the resolved read model for ``target`` as an ``Outcome``.

    ``target`` is a workspace root or an already resolved ``Workspace``.
    """
    workspace = target
    if isinstance(target, (str, Path)):
        resolution = _resolve(target, validate_registrations=validate_registrations)
        if not resolution.ok:
            return resolution
        workspace = resolution.values["workspace"]
    views = _plan(workspace)
    if not views.ok:
        return views
    description = {
        "name": workspace.name,
        "root": str(workspace.root),
        "paths": {name: str(path) for name, path in workspace.paths.items()},
        "record_kinds": [kind.name for kind in workspace.record_kinds],
        "views": [view["name"] for view in views.values["views"]],
        "view_errors": list(views.values["errors"]),
    }
    return Outcome.resolved(description=description)
