"""Backward-compatible alias for :mod:`otto.packs.delivery.contribution_setup` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.contribution_setup`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.contribution_setup import (  # noqa: F401
    CALLER_PATH,
    EvidenceError,
    FUTURE_CREDENTIAL_NAMES,
    Mapping,
    Path,
    PlanningActor,
    SettingsObservation,
    WORKFLOW,
    annotations,
    cli,
    dataclass,
    json,
    preview_contribution_setup,
    re,
    read_declaration,
    render_caller,
)
