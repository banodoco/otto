"""Backward-compatible alias for :mod:`otto.packs.boards.comms_inbox` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.comms_inbox`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.boards.comms_inbox import (  # noqa: F401
    ACKNOWLEDGED,
    DiscoveredIssue,
    INBOX_LIMIT,
    INTERRUPT_TYPES,
    InboxError,
    InboxRow,
    IntakeError,
    LIFECYCLE_STATES,
    LifecycleRow,
    Mapping,
    REF_PATTERN,
    RESOLUTION_MESSAGE_TYPES,
    RESOLVED,
    STALE_INTERRUPT_AFTER,
    STORE_KEY,
    UNREAD,
    acknowledge,
    annotations,
    dataclass,
    datetime,
    discover_intake,
    inbox_view,
    lifecycle_key,
    move,
    parse_witness,
    project_inbox,
    read_row,
    render_inbox,
    reply_deadline,
    resolve,
    resolve_intake,
    timedelta,
    timezone,
)
