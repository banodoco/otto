"""Backward-compatible alias for :mod:`otto.packs.delivery.time_snapshot` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.time_snapshot`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.time_snapshot import (  # noqa: F401
    Counter,
    HEADER,
    LocatedError,
    MilestoneTable,
    Path,
    RecordBatch,
    STATES,
    TYPES,
    annotations,
    argparse,
    assess_milestones,
    build_snapshot,
    day,
    headings,
    json,
    load_records,
    load_workspace,
    main,
    period_bounds,
    read_milestones,
    read_text,
    read_timed_outcomes,
)
