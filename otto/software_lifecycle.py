"""Backward-compatible alias for :mod:`otto.packs.delivery.software_lifecycle` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.software_lifecycle`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.software_lifecycle import (  # noqa: F401
    CLOSE_SOURCE,
    DECISION_AUTHORITY,
    DecisionRead,
    Delegation,
    LEAD_ACTIONS,
    LEAD_ROLE,
    Mapping,
    OWNER_ROLE,
    PHASE_FIELD,
    PHASE_NAMESPACE,
    POLICY_EXPORT,
    PROOFS_EXPORT,
    Path,
    TARGET_NAMESPACES,
    annotations,
    bold_fields,
    bounded_delegation,
    dataclass,
    datetime,
    declared_phase,
    hashlib,
    invocation_scope,
    is_placeholder,
    normalise_pack,
    owner_decision_findings,
    pack_revision,
    project_name,
    re,
    read_lifecycle,
    read_task_rows,
    software_lifecycle_reader,
    timezone,
    trusted_delegation,
)
