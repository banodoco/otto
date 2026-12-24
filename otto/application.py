"""The public application seam: ``describe`` (P1-4) and the Commit contract (P2-2).

The Resolve contract's companion (technical philosophy §3). ``describe``
resolves a workspace through ``workspace.resolve`` and returns one plain,
JSON-able description of the read model — name, root, resolved paths, declared
record kinds and the planned views — as an ``Outcome``.

``apply`` is the Commit contract's single authority over the persisted records
(``tasks.md`` / ``inputs.md`` / ``plan.md``) *and* board posts. A pure
``transitions.plan()`` produces a ``ChangeSet``; ``apply(change_set, authority,
expected_revision)`` commits it once, or refuses it as a typed value, never a
silent partial write. ``apply`` keeps four separate identities apart and never
collapses one into another:

* **revision** — ``expected_revision`` is the revision the plan was made
  against; a mismatch refuses *before* any mutation (the atomic check at commit).
* **authorization** — ``authority.permission`` is the resolved permission
  decision; possession of a resource is never authorization.
* **custody** — ``authority`` carries the independently validated holder and
  its generation, checked against the trusted :class:`AuthorityMap`; a stale
  holder, or the same normalized name in another home, refuses.
* **replay** — a durable per-``ChangeSet`` change identity names which change
  this is; a replay is recognized by it alone and is never re-applied, while a
  lost acknowledgement reconciles to the recorded outcome or fails closed.

The commit boundary itself lives in the engine (``otto/transitions.py``), which
the runner executes in and which the layering puts below this layer, so the
engine never imports ``application`` and no cycle joins the commit's home to the
layer that publishes it. This module is the application-layer surface for the
public seam — it re-exports the one implementation instead of defining a second
— and imports only public seams and the channel; it reaches no ``_``-private
symbol of ``config`` or ``views``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Union

from otto.outcomes import Outcome
from otto.transitions import (Authority, AuthorityMap, CommitJournal, CommitResult,
                              PathLike, Permission, ResourceGrant, ResourceKey, apply,
                              change_identity)
from otto.views import plan as _plan
from otto.workspace import Workspace, resolve as _resolve

__all__ = [
    "apply",
    "describe",
    "change_identity",
    "Authority",
    "AuthorityMap",
    "CommitJournal",
    "CommitResult",
    "Permission",
    "ResourceGrant",
    "ResourceKey",
]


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
