"""Backward-compatible alias for :mod:`otto.packs.boards.checkin` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.checkin`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.core.flow import (  # noqa: F401
    FLOW,
    FLOW_DECISIONS,
    FLOW_FIELDS,
    parse_flow,
)
from otto.packs.boards.checkin import (  # noqa: F401
    Any,
    CHECK_IN,
    CHECK_IN_FIELDS,
    DEEP_FIELDS,
    DEEP_MAX_LINES,
    EVIDENCE_FIELDS,
    EVIDENCE_LINE,
    Sequence,
    annotations,
    blocker_identities,
    datetime,
    is_unchanged,
    lint_checkin,
    lint_flow_lines,
    normalize_identity,
    parse_checkin,
    parse_evidence,
    parse_pulse,
    re,
    render_checkin,
    render_dive_brief,
    render_flow,
    timezone,
    unicodedata,
)
