"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_config` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.dispatch_config`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.dispatch_config import (  # noqa: F401
    CadenceReference,
    DecisionKind,
    DispatchManifest,
    EVENT_KINDS,
    EventForm,
    Forms,
    KnownRedDeclaration,
    Mapping,
    Move,
    ObligationDeclaration,
    Parser,
    Path,
    Pool,
    Route,
    SignalDeclaration,
    Status,
    ViewDeclaration,
    canonical_scope,
    dataclass,
    frozen,
    load_manifest,
    missing_signal_routes,
    parse_admission,
    parse_cadence_reference,
    parse_command_decision_kinds,
    parse_decision_kinds,
    parse_health_thresholds,
    parse_known_red,
    parse_manifest,
    parse_obligations,
    parse_pools,
    parse_routes,
    parse_signals,
    parse_views,
    re,
)
