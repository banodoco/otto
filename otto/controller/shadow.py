"""P4-5a: the shadow decision ledger and the parity diff that gates cutover.

Shadow mode is the credentialless half of the controller: it evaluates every
enabled schedule, mints the same ``(schedule_id, canonical_utc_slot)`` key the
live path would, asks the pinned ``otto task pulse`` subprocess contract what
Otto thinks is due — and then **writes nothing to the production fence**. The
decision goes to a local ledger file instead, so a shadow run can be compared,
line for line, against what the existing production path actually did.

``diff_shadow_decisions`` is the gate: it is a parity diff between the shadow
ledger and the production log, and anything it cannot explain is returned as an
unexplained difference. A cutover needs zero of those across every enabled
schedule, plus the replay and contention proofs in the tests.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

__all__ = [
    "Decision",
    "ShadowLedger",
    "diff_shadow_decisions",
    "canonical_slot_of",
    "ReadOnlyFence",
]

#: A decision that was recorded but must not be compared with production — an
#: evaluation the shadow path could not finish. Never silently dropped.
UNRESOLVED = "unresolved"


def canonical_slot_of(moment: datetime | str) -> str:
    """Local import-free re-export so callers need not know about :mod:`cas`."""
    from .cas import canonical_utc_slot

    return canonical_utc_slot(moment)


@dataclass(frozen=True)
class Decision:
    """One shadow evaluation: what this slot is, and what the controller would do.

    ``action`` is the union of decisions the live path can take — ``reserve``,
    ``skip_spent``, ``skip_taken_over``, ``defer``, ``ambiguous`` — and ``reason``
    always says why, so the diff has something to match production against.
    ``otto_view`` carries what the pinned ``otto task pulse`` returned, verbatim,
    so the diff compares the two worlds rather than this module's summary of
    them.
    """

    schedule_id: str
    canonical_utc_slot: str
    action: str
    reason: str
    holder: str | None = None
    generation: int | None = None
    intent_id: str | None = None
    observed_at: str = ""
    otto_view: Mapping[str, Any] = field(default_factory=dict)
    mode: str = "shadow"

    def __post_init__(self) -> None:
        from .cas import canonical_utc_slot

        object.__setattr__(self, "canonical_utc_slot", canonical_utc_slot(self.canonical_utc_slot))

    @property
    def key_name(self) -> str:
        return f"{self.schedule_id}@{self.canonical_utc_slot}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schedule_id": self.schedule_id,
            "canonical_utc_slot": self.canonical_utc_slot,
            "action": self.action,
            "reason": self.reason,
            "holder": self.holder,
            "generation": self.generation,
            "intent_id": self.intent_id,
            "observed_at": self.observed_at,
            "otto_view": dict(self.otto_view),
            "mode": self.mode,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Decision":
        return cls(
            schedule_id=str(data["schedule_id"]),
            canonical_utc_slot=str(data["canonical_utc_slot"]),
            action=str(data["action"]),
            reason=str(data.get("reason") or ""),
            holder=data.get("holder"),
            generation=data.get("generation"),
            intent_id=data.get("intent_id"),
            observed_at=str(data.get("observed_at") or ""),
            otto_view=dict(data.get("otto_view") or {}),
            mode=str(data.get("mode") or "shadow"),
        )


class ReadOnlyFence:
    """The only view of the fence a shadow run holds: reads, and nothing else.

    Any other attribute — every method that pushes a ref among them — is refused,
    so shadow mode's zero-mutation property does not rest on each caller's branch.
    """

    _READS = frozenset({"bind", "ownership", "reservation"})

    def __init__(self, fence: Any) -> None:
        self._fence = fence

    def __getattr__(self, name: str) -> Any:
        if name not in self._READS:
            from .cas import ControllerRefused

            raise ControllerRefused(f"shadow mode may not call fence.{name}")
        return getattr(self._fence, name)


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ShadowLedger:
    """Append-only JSONL of shadow decisions, outside the production fence.

    The file is the shadow run's whole record: one JSON object per line, flushed
    and fsynced on every append so a crash loses at most the decision in flight.
    Nothing here reads or writes a fence ref.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        if self.path.parent != Path(""):
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, decision: Decision) -> Decision:
        line = json.dumps(decision.to_dict(), sort_keys=True, ensure_ascii=False)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return decision

    def decisions(self) -> list[Decision]:
        if not self.path.exists():
            return []
        out: list[Decision] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(Decision.from_dict(json.loads(line)))
        return out

    def reset(self) -> None:
        if self.path.exists():
            self.path.unlink()


def _production_slots(
        entries: Iterable[Mapping[str, Any]]) -> tuple[dict[str, Mapping[str, Any]], list[str]]:
    """Index production log entries by ``<schedule_id>@<canonical_utc_slot>``.

    Returns the index **and** the keys seen more than once. A production log that
    records one slot twice is not a parity pass: the duplicate is surfaced rather
    than silently collapsed to whichever entry happened to be written last.
    """
    index: dict[str, Mapping[str, Any]] = {}
    duplicates: list[str] = []
    for entry in entries:
        schedule_id = entry.get("schedule_id") or entry.get("id") or entry.get("name")
        slot = entry.get("canonical_utc_slot") or entry.get("slot")
        if not schedule_id or not slot:
            continue
        key = f"{schedule_id}@{slot}"
        if key in index:
            duplicates.append(key)
        index[key] = entry
    return index, duplicates


def diff_shadow_decisions(shadow: Iterable[Decision | Mapping[str, Any]],
                          production: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Reconcile a shadow ledger against the production log, key first.

    The result names every difference the two records cannot explain:

    * ``missing_in_production`` — the shadow path decided on a slot production
      never ran. A shadow-only decision is a bug, not a finding, unless the
      production run is still to come; either way it is unexplained here.
    * ``missing_in_shadow`` — production ran a slot shadow never evaluated. The
      shadow run was incomplete, so parity is unproven.
    * ``action_mismatch`` — both saw the slot and disagreed on what to do. The
      decision's ``action`` must match production's ``action``/``status``.
    * ``otto_view_mismatch`` — the pinned ``otto task pulse`` view recorded in
      shadow does not equal the one production recorded for that slot.
    * ``unresolved`` — the shadow path could not finish an evaluation, so the
      ``otto task pulse`` contract it was comparing against never answered.
      An unresolved decision is **never** quietly dropped: a run with any of
      them has not proven parity.
    * ``duplicate_shadow_keys`` / ``duplicate_production_keys`` — the shadow
      ledger or the production log recorded one ``<schedule_id>@<slot>`` more
      than once. The comparison cannot be sound if either side is self-
      contradictory, so the duplicate is surfaced rather than collapsed.

    ``parity`` is true exactly when **every** list is empty — the 24h shadow
    gate — so empty or unresolved inputs can never yield a false pass.
    """
    decided: dict[str, Decision] = {}
    unresolved: list[dict[str, Any]] = []
    duplicate_shadow_keys: list[str] = []
    for item in shadow:
        decision = item if isinstance(item, Decision) else Decision.from_dict(item)
        if decision.action == UNRESOLVED:
            unresolved.append({"key": decision.key_name, "shadow_reason": decision.reason})
            continue
        if decision.key_name in decided:
            duplicate_shadow_keys.append(decision.key_name)
        decided[decision.key_name] = decision
    ran, duplicate_production_keys = _production_slots(production)

    missing_in_production: list[dict[str, Any]] = []
    action_mismatch: list[dict[str, Any]] = []
    otto_view_mismatch: list[dict[str, Any]] = []
    for key, decision in sorted(decided.items()):
        entry = ran.get(key)
        if entry is None:
            missing_in_production.append({"key": key, "shadow_action": decision.action,
                                          "shadow_reason": decision.reason})
            continue
        expected = str(entry.get("action") or entry.get("status") or "")
        if expected and expected != decision.action:
            action_mismatch.append({"key": key, "shadow_action": decision.action,
                                    "production_action": expected,
                                    "shadow_reason": decision.reason})
        produced_view = entry.get("otto_view")
        if produced_view is not None and dict(produced_view) != dict(decision.otto_view):
            otto_view_mismatch.append({"key": key, "shadow_view": dict(decision.otto_view),
                                       "production_view": dict(produced_view)})

    missing_in_shadow = [{"key": key, **{k: v for k, v in entry.items() if k != "otto_view"}}
                        for key, entry in sorted(ran.items()) if key not in decided]

    return {
        "missing_in_production": missing_in_production,
        "missing_in_shadow": missing_in_shadow,
        "action_mismatch": action_mismatch,
        "otto_view_mismatch": otto_view_mismatch,
        "unresolved": unresolved,
        "duplicate_shadow_keys": sorted(duplicate_shadow_keys),
        "duplicate_production_keys": sorted(duplicate_production_keys),
        "parity": not (missing_in_production or missing_in_shadow
                       or action_mismatch or otto_view_mismatch
                       or unresolved or duplicate_shadow_keys
                       or duplicate_production_keys),
    }
