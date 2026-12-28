"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_decisions` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.dispatch_decisions`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.dispatch_decisions import (  # noqa: F401
    COMMON,
    DecisionEvidence,
    GATE_PREFIX,
    Mapping,
    MissingDecision,
    RunObservation,
    SUBJECTS,
    claims_digest,
    dataclass,
    decision_rule,
    exact_run,
    forward_subject,
    frozen,
    json,
    match_decision,
    no_new_failures_subject,
    plain,
    re,
    resolve_actor,
    sha256,
    utc,
)
