"""Backward-compatible alias for :mod:`otto.packs.delivery.work_supply` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.work_supply`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.work_supply import (  # noqa: F401
    ApprovedReference,
    FLOW_DECISIONS,
    Mapping,
    ORDER_HEADING,
    Path,
    STRATEGY_DOCUMENT,
    SupplyCandidate,
    SupplyRead,
    SupplyRoute,
    TYPE_CHECKING,
    WRITER_LABEL,
    annotations,
    dataclass,
    flow_decision,
    parse_flow,
    re,
    read_order,
    read_supply,
    route_flow,
)
