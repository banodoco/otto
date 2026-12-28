"""Backward-compatible alias for :mod:`otto.packs.delivery.landing_scope` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.landing_scope`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.landing_scope import (  # noqa: F401
    Mapping,
    PurePosixPath,
    ScopeError,
    Sequence,
    annotations,
    matches_scope,
    prove_scope,
    resolve_changes,
    resolve_scope,
)
