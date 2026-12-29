"""Backward-compatible alias for :mod:`otto.packs.delivery.delivery_navigation` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.delivery_navigation`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.delivery_navigation import (  # noqa: F401
    LINKS,
    MAP,
    PROJECTS,
    Path,
    RelationshipIndex,
    RelationshipSchema,
    SOURCES,
    View,
    block,
    block_regions,
    delivery_views,
    enabled,
    load_records,
    marked,
    os,
    quote,
    refresh_after_creation,
    seed_record_links,
)
