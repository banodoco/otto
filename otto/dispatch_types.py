"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_types` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.dispatch_types`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.dispatch_types import (  # noqa: F401
    ActorBinding,
    ActorKey,
    AllocationCharge,
    BoardBinding,
    BoardCoverage,
    CapacityObservation,
    CapacityProjection,
    CapacityReceipt,
    Card,
    DispatchEvent,
    DispatchIdentity,
    DispatchSnapshot,
    EventEvidence,
    EventRef,
    Finding,
    Mapping,
    MappingProxyType,
    NativeRef,
    Obligation,
    ScopeGraph,
    ScopeSignal,
    Signal,
    TaskState,
    canonical_scope,
    canonical_task,
    dataclass,
    datetime,
    field,
    frozen,
    re,
    timezone,
    utc,
    workspace_scope_graph,
)
