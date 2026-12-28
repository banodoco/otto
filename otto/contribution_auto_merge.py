"""Backward-compatible alias for :mod:`otto.packs.delivery.contribution_auto_merge` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.contribution_auto_merge`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.contribution_auto_merge import (  # noqa: F401
    Callable,
    Credentials,
    Destination,
    Effect,
    EvidenceError,
    Guard,
    Inspection,
    Path,
    PlanningActor,
    PullIdentity,
    RequestObservation,
    Target,
    Transition,
    Workspace,
    annotations,
    asdict,
    auto_merge,
    cli,
    dataclass,
    exits,
    github_api,
    inspect_pull,
    json,
    load_records,
    os,
    partial,
    quote,
    re,
    replace,
    run_transition,
    uuid4,
    workflow_main,
)
