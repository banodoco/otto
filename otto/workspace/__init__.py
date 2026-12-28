"""The public Resolve seam (P1-4): ``workspace.resolve()``.

Named contract from the technical philosophy (§3). One callable resolves a
workspace root into the immutable read model, or refuses through the single
``P1-0b`` channel — never a bare value, never a leaked ``ValueError``:

* ``resolve(root, *, validate_registrations=True)`` returns an ``Outcome``:
  ``Outcome.resolved(workspace=...)`` on success, or ``Outcome.refused(...)``
  carrying the same ``code`` / ``detail`` / ``where`` the loader raised.
* ``Workspace`` is the public type of a resolved root.

The one implementation sits with the loader it wraps (``otto.config``); this
module publishes the seam's names and imports no ``_``-private symbol of
another module, so a template, pack or workspace may depend on it across a pin
bump without reaching into the reader.
"""
from __future__ import annotations

from otto.config import Workspace, WorkspaceConfig, resolve

__all__ = ["Workspace", "WorkspaceConfig", "resolve"]
