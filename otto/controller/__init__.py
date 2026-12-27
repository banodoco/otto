"""P4-5a: the dependency-isolated schedule controller and its bilateral fence.

This package is a **leaf**: it imports nothing from ``otto.runtime`` and nothing
from ``otto.cli``, so it can be deployed, pinned and reasoned about on its own
while Otto itself moves. It is also the one place a schedule slot is reserved:

* :mod:`otto.controller.cas` — the dependency-free Git CAS primitive. Every
  write is a compare-and-swap conditional push, and a lost push refuses rather
  than overwrites.
* :mod:`otto.controller.fence` — the ownership *and* slot fence. The uniqueness
  key is **``(schedule_id, canonical_utc_slot)``**; ``generation`` fences
  *ownership only*, so a takeover can never launch an already-launched slot.
* :mod:`otto.controller.shadow` / :mod:`otto.controller.runner` — the controller
  loop, its ``shadow`` (credentialless, observe-only) mode and the parity diff.
* :mod:`otto.controller.cli` — the ``python -m otto.controller`` entry point.
"""

from __future__ import annotations

from .cas import (
    DEFAULT_BLOB,
    REF_ROOT,
    SCHEMA,
    ControllerRefused,
    FenceConflict,
    GitCas,
    canonical_utc_slot,
)
from .fence import (
    DISPATCHED,
    AMBIGUOUS,
    COMPLETED,
    DEFERRED_NO_LAUNCH,
    RESERVED,
    REQUIRES_RECONCILIATION,
    SLOT_STATES,
    ScheduleSlotKey,
    ControllerOwnership,
    SlotReservation,
    GitCasScheduleFence,
    ReservationRefused,
)
from .config import load_controller_config
from .shadow import Decision, ShadowLedger, diff_shadow_decisions
from .runner import (
    ControllerRunner,
    ScheduleSpec,
    check_wake_role_consistency,
    load_schedules,
    pulse_command,
    wake_role_conflicts,
)

__all__ = [
    "DEFAULT_BLOB",
    "REF_ROOT",
    "SCHEMA",
    "ControllerRefused",
    "FenceConflict",
    "GitCas",
    "canonical_utc_slot",
    "AMBIGUOUS",
    "COMPLETED",
    "DEFERRED_NO_LAUNCH",
    "DISPATCHED",
    "RESERVED",
    "REQUIRES_RECONCILIATION",
    "SLOT_STATES",
    "ScheduleSlotKey",
    "ControllerOwnership",
    "SlotReservation",
    "GitCasScheduleFence",
    "ReservationRefused",
    "ControllerRunner",
    "ScheduleSpec",
    "load_schedules",
    "wake_role_conflicts",
    "check_wake_role_consistency",
    "Decision",
    "ShadowLedger",
    "diff_shadow_decisions",
    "load_controller_config",
    "pulse_command",
]
