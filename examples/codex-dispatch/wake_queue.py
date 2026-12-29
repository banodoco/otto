"""Single-host reference for batching authenticated wakes into one role turn.

The caller supplies current role bindings and verified delivery facts. This
example owns only its local dispatch journal. Keep the database across
restarts. Otto's Git-backed production coordination and sources still own
bindings, scheduled occurrences and GitHub messages.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from otto.controller.fence import ScheduleSlotKey


def _utc(value: datetime | str) -> str:
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    if moment.utcoffset() is None:
        raise ValueError("wake timestamps must include an offset")
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class RoleBinding:
    """An authenticated role binding supplied by the calling controller."""

    role: str
    generation: int
    active: bool = True

    def __post_init__(self) -> None:
        if not self.role or self.role != self.role.strip():
            raise ValueError("a binding needs a stable, workspace-scoped role")
        if type(self.generation) is not int or self.generation < 1:
            raise ValueError("binding generation must be a positive integer")
        if type(self.active) is not bool:
            raise ValueError("binding active must be a boolean")


@dataclass(frozen=True)
class Wake:
    role: str
    generation: int
    source: str
    key: str
    deliver_at: str | None
    expires_at: str | None

    def __post_init__(self) -> None:
        if self.source == "reminder" and not (self.deliver_at and self.expires_at):
            raise ValueError("a reminder needs delivery and expiry times")
        if self.deliver_at and self.expires_at and self.expires_at <= self.deliver_at:
            raise ValueError("a wake must expire after its delivery time")

    @classmethod
    def schedule(cls, binding: RoleBinding, schedule_id: str, slot_utc: datetime | str,
                 *, expires_at: datetime | str | None = None) -> Wake:
        if not schedule_id.strip():
            raise ValueError("a wake needs a schedule ID")
        moment = datetime.fromisoformat(_utc(slot_utc))
        slot = ScheduleSlotKey.of(schedule_id, moment)
        return cls(binding.role, binding.generation, "schedule", f"schedule:{slot.name}",
                   _utc(slot.canonical_utc_slot),
                   _utc(expires_at) if expires_at is not None else None)

    @classmethod
    def github(cls, binding: RoleBinding, repository: str, comment_id: int,
               *, deliver_at: datetime | str | None = None,
               expires_at: datetime | str | None = None, reminder: bool = False) -> Wake:
        if not re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+", repository):
            raise ValueError("a GitHub wake needs an owner/repository name")
        if type(comment_id) is not int or comment_id < 1:
            raise ValueError("a GitHub wake needs a positive numeric comment ID")
        return cls(binding.role, binding.generation, "reminder" if reminder else "comment",
                   f"github:{repository.lower()}:{comment_id}",
                   _utc(deliver_at) if deliver_at is not None else None,
                   _utc(expires_at) if expires_at is not None else None)


@dataclass(frozen=True)
class Turn:
    id: str
    role: str
    generation: int
    wakes: tuple[Wake, ...]


@dataclass(frozen=True)
class Evidence:
    kind: str
    reference: str


@dataclass(frozen=True)
class Receipt:
    key: str
    source: str
    status: str
    reason: str
    turn_id: str | None = None
    execution_receipt: str | None = None
    evidence: Evidence | None = None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS bindings (
    role TEXT PRIMARY KEY, generation INTEGER NOT NULL, active INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    id TEXT PRIMARY KEY, role TEXT NOT NULL, generation INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('reserved', 'uncertain', 'stopped')),
    execution_receipt TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS active_role_turn
    ON turns (role) WHERE state != 'stopped';
CREATE TABLE IF NOT EXISTS wakes (
    role TEXT NOT NULL, wake_key TEXT NOT NULL, generation INTEGER NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('schedule', 'comment', 'reminder')),
    deliver_at TEXT, expires_at TEXT, turn_id TEXT, missed INTEGER NOT NULL DEFAULT 0,
    evidence_kind TEXT, evidence_reference TEXT,
    PRIMARY KEY (role, wake_key)
);
"""

_WAKE_COLUMNS = "w.role, w.generation, w.source, w.wake_key, w.deliver_at, w.expires_at"
_RECEIPTS = f"""
    SELECT {_WAKE_COLUMNS}, w.turn_id, w.missed, w.evidence_kind, w.evidence_reference,
           t.state, t.execution_receipt
    FROM wakes w LEFT JOIN turns t ON w.turn_id = t.id
"""


class WakeQueue:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).resolve()
        with closing(self._connect()) as db:
            db.executescript(_SCHEMA)

    def bind(self, binding: RoleBinding) -> bool:
        """Observe authority supplied by the caller, preserving the highest generation."""
        with self._write() as db:
            result = db.execute(
                """INSERT INTO bindings VALUES (?, ?, ?)
                   ON CONFLICT (role) DO UPDATE SET
                       generation = excluded.generation, active = excluded.active
                   WHERE excluded.generation > bindings.generation
                      OR (excluded.generation = bindings.generation
                          AND excluded.active <= bindings.active)""",
                (binding.role, binding.generation, binding.active),
            )
            return result.rowcount == 1

    def enqueue(self, wake: Wake, *, trusted: bool, now: datetime | str) -> Receipt:
        """Store only already authenticated, addressed occurrences.

        The trusted input comes from the caller's source and recipient check.
        Delivery channels, redeliveries and generation changes share one key.
        """
        if trusted is not True:
            return Receipt(wake.key, wake.source, "rejected", "source or recipient unverified")
        instant = _utc(now)
        with self._write() as db:
            reason = self._binding_error(db, wake.role, wake.generation)
            if reason:
                return Receipt(wake.key, wake.source, "rejected", reason)
            db.execute(
                """INSERT INTO wakes
                       (role, wake_key, generation, source, deliver_at, expires_at, missed)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (role, wake_key) DO UPDATE SET missed = 1
                   WHERE wakes.turn_id IS NULL AND wakes.expires_at <= ?""",
                (wake.role, wake.key, wake.generation, wake.source, wake.deliver_at,
                 wake.expires_at, wake.expires_at is not None and wake.expires_at <= instant,
                 instant),
            )
            # Only a fresh verified read of this exact occurrence can transfer a
            # pending delivery. Never move a reserved, expired or settled ask.
            db.execute(
                """UPDATE wakes SET generation = ?
                   WHERE role = ? AND wake_key = ? AND generation < ?
                     AND source = ? AND deliver_at IS ? AND expires_at IS ?
                     AND turn_id IS NULL AND missed = 0""",
                (wake.generation, wake.role, wake.key, wake.generation,
                 wake.source, wake.deliver_at, wake.expires_at),
            )
            row = db.execute(_RECEIPTS + " WHERE w.role = ? AND w.wake_key = ?",
                             (wake.role, wake.key)).fetchone()
            return self._receipt(row)

    def claim(self, binding: RoleBinding, *, now: datetime | str) -> Turn | None:
        """Reserve the ready snapshot after the caller has ingested both sources."""
        instant = _utc(now)
        with self._write() as db:
            if not binding.active or self._binding_error(db, binding.role, binding.generation):
                return None
            db.execute(
                """UPDATE wakes SET missed = 1
                   WHERE role = ? AND turn_id IS NULL AND expires_at <= ?""",
                (binding.role, instant),
            )
            if db.execute("SELECT id FROM turns WHERE role = ? AND state != 'stopped'",
                          (binding.role,)).fetchone():
                return None
            rows = db.execute(
                f"""SELECT {_WAKE_COLUMNS} FROM wakes w
                    WHERE w.role = ? AND w.generation = ? AND w.turn_id IS NULL AND w.missed = 0
                      AND (w.deliver_at IS NULL OR w.deliver_at <= ?)
                    ORDER BY w.deliver_at, w.rowid""",
                (binding.role, binding.generation, instant),
            ).fetchall()
            if not rows:
                return None
            wakes = tuple(self._wake(row) for row in rows)
            turn = Turn(uuid4().hex, binding.role, binding.generation, wakes)
            db.execute("INSERT INTO turns (id, role, generation, state) VALUES (?, ?, ?, 'reserved')",
                       (turn.id, turn.role, turn.generation))
            db.executemany("UPDATE wakes SET turn_id = ? WHERE role = ? AND wake_key = ?",
                           ((turn.id, turn.role, wake.key) for wake in wakes))
            return turn

    def current(self, turn: Turn) -> bool:
        """Check that the reserved turn still has the active binding generation."""
        with closing(self._connect()) as db:
            row = db.execute(
                """SELECT 1 FROM turns t JOIN bindings b ON t.role = b.role
                   WHERE t.id = ? AND t.role = ? AND t.generation = ? AND t.state = 'reserved'
                     AND b.active = 1 AND b.generation = t.generation""",
                (turn.id, turn.role, turn.generation),
            ).fetchone()
            return row is not None

    def finish(self, turn: Turn, *, stopped: bool, receipt: str) -> None:
        """Record process evidence. Release the role only after a confirmed stop."""
        if type(stopped) is not bool or not receipt.strip():
            raise ValueError("finish requires a stop verdict and an execution receipt")
        with self._write() as db:
            result = db.execute(
                """UPDATE turns SET
                       state = CASE WHEN state = 'stopped' THEN state ELSE ? END,
                       execution_receipt = CASE WHEN state = 'stopped'
                                                THEN execution_receipt ELSE ? END
                   WHERE id = ? AND role = ? AND generation = ?""",
                ("stopped" if stopped else "uncertain", receipt,
                 turn.id, turn.role, turn.generation),
            )
            if result.rowcount != 1:
                raise ValueError("finish requires the recorded turn identity")

    def settle(self, turn: Turn, wake: Wake, evidence: Evidence, *,
               verify: Callable[[Wake, Evidence], bool]) -> Receipt:
        """Use source-specific evidence to settle exactly one admitted occurrence."""
        select = _RECEIPTS + " WHERE t.id = ? AND t.role = ? AND t.generation = ? AND w.wake_key = ?"
        identity = (turn.id, turn.role, turn.generation, wake.key)
        with closing(self._connect()) as db:
            row = db.execute(select, identity).fetchone()
        if row is None or wake.role != turn.role:
            raise ValueError("settlement requires a wake from the recorded turn")
        admitted = self._wake(row)
        allowed = {"check-in"} if admitted.source == "schedule" else {"result", "cancellation"}
        if evidence.kind not in allowed or not evidence.reference.strip():
            raise ValueError("settlement evidence has the wrong kind or no reference")
        if verify(admitted, evidence) is not True:
            raise ValueError("settlement evidence could not be verified")

        with self._write() as db:
            db.execute(
                """UPDATE wakes SET evidence_kind = ?, evidence_reference = ?
                   WHERE role = ? AND wake_key = ? AND turn_id = ? AND evidence_kind IS NULL""",
                (evidence.kind, evidence.reference, turn.role, wake.key, turn.id),
            )
            result = self._receipt(db.execute(select, identity).fetchone())
            if result.evidence != evidence:
                raise ValueError("wake already settled with different evidence")
            return result

    def receipts(self, role: str) -> tuple[Receipt, ...]:
        with closing(self._connect()) as db:
            rows = db.execute(_RECEIPTS + " WHERE w.role = ? ORDER BY w.rowid", (role,))
            return tuple(self._receipt(row) for row in rows)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _binding_error(db: sqlite3.Connection, role: str, generation: int) -> str:
        row = db.execute("SELECT generation, active FROM bindings WHERE role = ?", (role,)).fetchone()
        if row is None or not row["active"]:
            return "role has no active binding"
        if row["generation"] != generation:
            return "wake does not match the current binding generation"
        return ""

    @staticmethod
    def _wake(row: sqlite3.Row) -> Wake:
        return Wake(row["role"], row["generation"], row["source"], row["wake_key"],
                    row["deliver_at"], row["expires_at"])

    @staticmethod
    def _receipt(row: sqlite3.Row) -> Receipt:
        evidence = None
        if row["evidence_kind"] is not None:
            evidence = Evidence(row["evidence_kind"], row["evidence_reference"])
            status, reason = "settled", "verified obligation evidence"
        elif row["missed"]:
            status, reason = "missed", "delivery window expired before admission"
        else:
            status, reason = {
                None: ("pending", "waiting for delivery time or a free role turn"),
                "reserved": ("reserved", "start intent recorded and stop unconfirmed"),
                "uncertain": ("uncertain", "start or stop unresolved and turn held for review"),
                "stopped": ("unsettled", "process stopped and obligation evidence is still due"),
            }[row["state"]]
        return Receipt(row["wake_key"], row["source"], status, reason, row["turn_id"],
                       row["execution_receipt"], evidence)
