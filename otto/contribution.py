"""Backward-compatible alias for :mod:`otto.packs.delivery.contribution` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.contribution`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.contribution import (  # noqa: F401
    Callable,
    Decision,
    EvidenceError,
    Iterable,
    Mapping,
    MappingProxyType,
    PullIdentity,
    RecordBatch,
    RecordRef,
    RepositoryInventory,
    Target,
    UNCLASSIFIED,
    UNUSUAL_LINE_BREAKS,
    Workspace,
    annotations,
    base64,
    boards,
    copy,
    count_unparsed_request_comments,
    dataclass,
    decide,
    difflib,
    file_inventory,
    github_api,
    hashlib,
    identity_from_path,
    inventory,
    key_value_lines,
    looks_like_request,
    markdown,
    planning_precheck,
    quote,
    re,
    validate_identity,
    with_verified_author,
)
