"""Backward-compatible alias for :mod:`otto.packs.delivery.milestones` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.milestones`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.milestones import (  # noqa: F401
    CATEGORIES,
    LocatedError,
    LocatedRow,
    Mapping,
    MappingProxyType,
    Milestone,
    MilestoneAssessment,
    MilestoneIdentity,
    MilestoneTable,
    Path,
    RecordRef,
    STATUSES,
    View,
    annotations,
    assess_milestones,
    chronological_key,
    dataclass,
    milestone_view,
    re,
    read_milestones,
    read_text,
    replace,
    resolve_document,
    select_table,
)
