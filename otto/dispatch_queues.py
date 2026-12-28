"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_queues` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.dispatch_queues`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.dispatch_queues import (  # noqa: F401
    EventRef,
    Input,
    Mapping,
    Obligation,
    QueueEntry,
    QueueView,
    STALE_VIEW,
    build_obligations,
    build_queue,
    canonical_scope,
    changed_inputs,
    check_schedules,
    copy_due,
    dataclass,
    entry_to_dict,
    frozen,
    queue_to_dict,
    raise_pack_obligations,
    re,
    render_queue,
    replace,
    role_queue,
    screen_name,
    signal_candidates,
    timedelta,
    utc,
)
