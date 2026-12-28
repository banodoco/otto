"""Backward-compatible alias for :mod:`otto.packs.delivery.lifecycle` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.lifecycle`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.lifecycle import (  # noqa: F401
    CATEGORIES,
    COMPLETION_ASSESSMENT,
    DATE_ROLES,
    DeclaredDate,
    NAMED_OWNER,
    NEEDS,
    STATUSES,
    Status,
    category_of,
    dataclass,
    definitions,
    names,
    parse_declared_date,
    parse_declared_date_range,
    phrase,
    re,
    requiring,
    route_pattern,
    terminal,
)
