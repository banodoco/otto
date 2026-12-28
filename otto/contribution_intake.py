"""Backward-compatible alias for :mod:`otto.packs.delivery.contribution_intake` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.contribution_intake`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.contribution_intake import (  # noqa: F401
    ABOUT,
    ASSESSMENT,
    AboutRule,
    BOLD_ABOUT,
    EvidenceError,
    HTTPError,
    IntakePolicy,
    LOGIN,
    MAX_ABOUT_LABELS,
    PROJECT,
    PurePosixPath,
    ROUTE,
    ROUTES,
    RecordRef,
    ReviewDecision,
    Target,
    about_labels,
    annotations,
    classify_review,
    dataclass,
    file_inventory,
    identity_from_path,
    issue_labels,
    label_event,
    live_lines,
    markdown,
    parse_intent,
    quote,
    re,
    replace,
    route_event,
    type_label,
)
