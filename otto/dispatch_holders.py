"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_holders` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.dispatch_holders`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.dispatch_holders import (  # noqa: F401
    HolderProjection,
    LimitedStreak,
    OWNER_LOCATION,
    ReplacementDecision,
    charge_totals,
    count_served_slots,
    dataclass,
    elapsed_opportunities,
    is_stale,
    pool_lane_limit,
    pool_new_starts,
    project_holder,
    project_snapshot,
    route_admits_start,
    two_slot_obligation_open,
    utc,
)
