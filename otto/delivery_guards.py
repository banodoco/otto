"""Backward-compatible alias for the delivery guards (P3-4b, P3-F1b).

P3-4 co-located the first-party packs under ``otto/packs/**``; P3-F1b then split
the guards along philosophy §2 — the shared vocabulary now lives in
:mod:`otto.core.delivery`, the run/completion/qualification reads in
:mod:`otto.transitions`, and the software-release and card-evidence
machinery stays in :mod:`otto.packs.delivery.delivery_guards`.  This module
keeps the pre-move flat path ``otto.delivery_guards`` importable for the ``dev/``
workspace, which must also run under the pinned released Otto (where the flat
module is native). It re-exports and defines nothing of its own.
"""
from otto.core.delivery import (  # noqa: F401
    CURRENT,
    HISTORY,
    PLACEHOLDERS,
    READY,
    RECEIPT_CONTEXT,
    RUN_CONTEXT,
    SELECTION,
    STATES,
    validate_planning_trust,
)
from otto.transitions import (  # noqa: F401
    IDENTITY,
    MILESTONES,
    PUBLICATION_IDENTITY,
    QUALIFICATION_ARGS,
    QUALIFICATION_HEADER,
    QUALIFICATION_HEADERS,
    delivery_selected,
    inactive_checks,
    inspect_current_delivery,
    inspect_qualification,
    publication_identity_errors,
    register_checks,
    register_transitions,
)
from otto.packs.delivery.delivery_guards import (  # noqa: F401
    CARRY,
    CardEvidence,
    MergedProof,
    SoftwareBinding,
    resolve_card_evidence,
    software_close_state,
    software_draft,
    software_release_checks,
    software_run,
)
