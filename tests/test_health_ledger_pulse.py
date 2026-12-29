"""§7 Phase 3: ``otto board health`` reads the relay's ledger export as receipts.

The relay records every scheduled slot as a ``slot:`` obligation and closes it
only on that owner's check-in line. Health already has exactly one quiet-slot
formula; this proves the ledger export feeds it through the existing
``tick_receipts`` input -- a *served* slot is a ``close`` receipt, a *missed* one
has no row and is made visible by the same quiet computation, and a receipt for
another run is scoped out rather than silently serving a slot.
"""
from __future__ import annotations

import io
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import json
import tempfile
from pathlib import Path
import unittest

from otto.packs.boards.health import HealthError, board_health, health_settings, read_ledger_receipts

NOW = datetime(2026, 12, 22, 18, 10, tzinfo=timezone.utc)
RUN = "run-1"
# Four daily occurrences at 16:17, 16:47, 17:17 and 17:47 (minutes-of-day).
SLOTS = [16 * 60 + 17, 16 * 60 + 47, 17 * 60 + 17, 17 * 60 + 47]


def member(**overrides):
    base = {"role": "orchestrator", "session": "timeline-fit",
            "slots": list(SLOTS), "scheduler_coverage": "supported",
            "slot_lateness_minutes": 5,
            "schedule_applicable_from": "2026-12-01T00:00:00Z"}
    return {**base, **overrides}


def settings(**overrides):
    return health_settings({"members": [member()], "quiet_window_hours": 2,
                            "quiet_missed_slots": 1, **overrides})


def quiet(report):
    return [f for f in report["findings"] if f["signal"] == "quiet"]


def scheduled_at(minute):
    return NOW.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=minute)


def row(*, ob, ts, role="orchestrator", session="timeline-fit", run=RUN,
        scheduled_for=None, kind="close", why="answered", ref="", ident=None,
        **extra):
    data = {"role": role, "session": session, "run": run}
    if scheduled_for is not None:
        data["scheduled_for"] = scheduled_for
    record = {"id": ident or f"e-{ob}-{kind}", "ts": ts, "ob": ob, "kind": kind,
              "owner": session, "actor": "relay", "why": why, "ref": ref, "data": data}
    record.update(extra)
    return record


def write_ledger(rows):
    handle = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
    for record in rows:
        handle.write(json.dumps(record) + "\n")
    handle.close()
    return Path(handle.name)


def served(slot_minute, *, run=RUN, session="timeline-fit", minutes_late=2):
    at = scheduled_at(slot_minute)
    ob = f"slot:{session}@{at.strftime('%Y-%m-%dT%H:%MZ')}"
    ts = (at + timedelta(minutes=minutes_late)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return row(ob=ob, ts=ts, run=run, session=session,
               scheduled_for=at.strftime("%Y-%m-%dT%H:%M:%SZ"))


class LedgerReceiptsTest(unittest.TestCase):
    def test_only_served_slot_closes_become_receipts(self):
        rows = [
            served(SLOTS[0]),
            # An open has no receipt; a non-slot obligation is not a slot receipt.
            row(ob=f"slot:timeline-fit@2026-12-22T16:47Z", ts="2026-12-22T16:47:00Z",
                kind="open", scheduled_for="2026-12-22T16:47:00Z"),
            row(ob="int:banodoco/otto#1:42:orchestrator", ts="2026-12-22T16:50:00Z"),
        ]
        receipts = read_ledger_receipts(write_ledger(rows))
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0].slot_id, f"slot:timeline-fit@2026-12-22T16:17Z")
        self.assertEqual(receipts[0].message.message_type, "TICK")
        self.assertEqual(receipts[0].message.run, RUN)

    def test_a_slot_receipt_without_a_role_is_refused(self):
        rows = [{"ts": "2026-12-22T16:19:00Z", "ob": "slot:x@2026-12-22T16:17Z",
                 "kind": "close", "data": {}}]
        with self.assertRaises(HealthError):
            read_ledger_receipts(write_ledger(rows))

    def test_served_slots_clear_the_quiet_finding(self):
        rows = [served(slot) for slot in SLOTS]
        receipts = read_ledger_receipts(write_ledger(rows))
        report = board_health([], settings(), now=NOW, expected_run=RUN,
                              tick_receipts=receipts)
        self.assertEqual(quiet(report), [])
        self.assertEqual(report["signal_coverage"]["quiet"]["state"], "measured-healthy")
        self.assertIsNotNone(report["roster"][0]["last_tick_at"])

    def test_a_missing_close_is_a_missed_slot(self):
        # Three of four slots served; the fourth has no row and must be visible.
        rows = [served(slot) for slot in SLOTS[:3]]
        receipts = read_ledger_receipts(write_ledger(rows))
        report = board_health([], settings(), now=NOW, expected_run=RUN,
                              tick_receipts=receipts)
        findings = quiet(report)
        self.assertEqual(len(findings), 1)
        self.assertIn("missed 1 of 4", findings[0]["observed"])
        # The threshold is the same quiet_missed_slots, never a second formula.
        self.assertIn("quiet_missed_slots=1", findings[0]["threshold"])

    def test_a_receipt_for_another_run_does_not_serve_a_slot(self):
        rows = [served(slot, run="other-run") for slot in SLOTS]
        receipts = read_ledger_receipts(write_ledger(rows))
        report = board_health([], settings(), now=NOW, expected_run=RUN,
                              tick_receipts=receipts)
        self.assertIn("missed 4 of 4", quiet(report)[0]["observed"])

    def test_the_receipts_option_reaches_the_command(self):
        rows = [served(slot) for slot in SLOTS]
        path = write_ledger(rows)
        fixture = Path(tempfile.mkdtemp()) / "board.json"
        fixture.write_text("[]", encoding="utf-8")
        from otto.cli import main
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--root", ".", "board", "health", "--fixture", str(fixture),
                         "--run", RUN, "--now", NOW.isoformat(),
                         "--settings", self._settings_file(), "--tick-receipts", str(path)])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("0 finding(s)", out.getvalue())

    def _settings_file(self):
        path = Path(tempfile.mkdtemp()) / "settings.json"
        path.write_text(json.dumps({"members": [member()], "quiet_window_hours": 2,
                                    "quiet_missed_slots": 1}), encoding="utf-8")
        return str(path)


if __name__ == "__main__":
    unittest.main()
