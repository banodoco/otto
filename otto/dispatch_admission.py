"""Backward-compatible alias for :mod:`otto.packs.delivery.dispatch_admission` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.dispatch_admission`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.dispatch_admission import (  # noqa: F401
    ActorKey,
    AdmissionChoice,
    AdmissionContext,
    AdmissionPlan,
    CapacityReceipt,
    CapacityRefusal,
    CapacityStore,
    CardAdmission,
    CommitResult,
    Destination,
    Mapping,
    OWNER_LOCATION,
    OperationIds,
    PostBinding,
    SendSpec,
    ServedTick,
    SlotFact,
    canonical_scope,
    card_admission,
    checked_post_spec,
    commit_admission,
    content_digest,
    dataclass,
    evaluate_admission,
    frozen,
    plan_to_dict,
    prepare_dispatch_post,
    project_holder,
    re,
    render_admission,
    reservation_note,
    resolve_actor,
    route_admits_start,
    utc,
)
