"""Backward-compatible alias for :mod:`otto.packs.delivery.chunks` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.chunks`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.chunks import (  # noqa: F401
    CHUNK_CLASSES,
    CHUNK_COMPLEX,
    CHUNK_ROUTINE,
    DEFAULT_PROTECTED_PATHS,
    Mapping,
    PurePosixPath,
    ROUTINE_DELETION_LIMIT,
    ScopeError,
    Sequence,
    annotations,
    canonical_chunk_text,
    chunk_sha256,
    classify_chunk,
    matches_protected_path,
    prove_scope,
    recheck_pr_diff,
    recheck_pr_scope,
    resolve_protected_paths,
    resolve_scope,
    sha256,
    verify_chunk_admission,
)
