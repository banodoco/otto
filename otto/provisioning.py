"""Backward-compatible alias for :mod:`otto.packs.boards.provisioning` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.provisioning`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.boards.provisioning import (  # noqa: F401
    BINDINGS_VERSION,
    BindingError,
    Path,
    annotations,
    canonical_url,
    contextmanager,
    effects,
    ensure_board,
    json,
    load_bindings,
    os,
    re,
    read_binding,
    sqlite3,
    tempfile,
    validate_scope,
)
