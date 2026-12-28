"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_known_red` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.dispatch_known_red`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.dispatch_known_red import (  # noqa: F401
    Finding,
    KnownRedBinding,
    KnownRedEntry,
    KnownRedObservation,
    KnownRedResult,
    Mapping,
    canonical_task,
    dataclass,
    dedupe_register,
    entry_from_mapping,
    evaluate_known_red,
    known_red_decision,
    parse_register,
    re,
    utc,
    valid_owner_ref,
    validity_findings,
)
