"""Record an expected-work inventory from a trusted supervisor pass.

The supervisor samples eligible work independently of the scheduler. Only
this producer writes. Pulse consumes the resulting bounded local snapshot.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

from . import exits
from .pulse_expected import (
    DispatchEvidence, ExpectedDispatch, ExpectedDispatchSnapshot, reduce_expected_dispatches,
)
from .pulse_expected_source import MAX_BYTES, encode, latest, safe_json, source, timestamp


def _key(row):
    return row.repo.casefold(), row.run, row.scope, row.expectation_id


def _flag(row, name, default=False):
    value = row.get(name, default)
    if type(value) is not bool:
        raise ValueError(f"{name} must be a boolean")
    return value


def _blocker(row, at):
    if not _flag(row, "schedule_enabled", True):
        return "schedule_disabled"
    if row.get("permit_expires_at") and timestamp(row["permit_expires_at"]) <= at:
        return "permit_expired"
    for field, code in (("dirty_checkout", "dirty_checkout"), ("handoff_missed", "missed_handoff"),
                        ("stale_reservation", "stale_reservation"), ("retained_receipt", "retained_receipt")):
        if _flag(row, field):
            return code
    return None


def _expected(row, at):
    refs = row.get("refs", [])
    if not isinstance(refs, list) or not all(isinstance(s, str) and s.strip() for s in refs):
        raise ValueError("invalid dispatch references")
    if any(not isinstance(row.get(field, ""), str) for field in
           ("dispatcher_actor", "binding_actor", "binding", "hold_reason")):
        raise ValueError("invalid dispatch identity or hold")
    issued = timestamp(row["issued_at"])
    if issued > at:
        raise ValueError("cannot issue future expectations")
    return ExpectedDispatch(
        row["expectation_id"], row["scope"], row["run"], row["repo"], row["dispatcher"],
        issued, timestamp(row["due_at"]), binding=row.get("binding", ""),
        dispatcher_actor=row.get("dispatcher_actor", ""), binding_actor=row.get("binding_actor", ""),
        blocker=_blocker(row, at), refs=tuple(refs), hold_reason=row.get("hold_reason", ""),
        hold_until=timestamp(row["hold_until"]) if row.get("hold_until") else None,
    )


def _execution(path, verifier, at):
    # This file is exported independently by the operator's execution observer.
    # No verifier identity or evidence comes from the scheduler report on stdin.
    try:
        feed = safe_json(path)
        if not _flag(feed, "complete") or timestamp(feed["through"]) < at:
            return False, ()
        events = []
        for raw in feed["events"]:
            event = DispatchEvidence(**{**raw, "actor": verifier,
                                        "observed_at": timestamp(raw["observed_at"])})
            if event.observed_at <= at:
                events.append(event)
        return True, tuple(events)
    except (OSError, KeyError, TypeError, ValueError, AttributeError, RecursionError, OverflowError):
        return False, ()


def _merge(previous, report, at, verifier, proof):
    complete, events = _execution(proof, verifier, at)
    complete = _flag(report, "complete") and complete
    prior = {_key(row): row for row in previous.expectations} if previous else {}
    items = dict(prior)
    seen = set()
    if not isinstance(report["expectations"], list):
        raise ValueError("expected an inventory")
    for raw in report["expectations"]:
        if not _flag(raw, "eligible", True):
            continue
        row = _expected(raw, at)
        key = _key(row)
        if key in seen:
            raise ValueError("duplicate expected dispatch")
        seen.add(key)
        if key in prior:
            old = prior[key]
            row = replace(row, issued_at=old.issued_at, due_at=old.due_at, missed_at=old.missed_at,
                          refs=tuple(dict.fromkeys((*old.refs, *row.refs))))
        items[key] = row

    # Disappearing receipts and re-planning never cancel an admitted obligation.
    # Keep evidence for the current attempt only. Never transfer it to a retry.
    historical = previous.evidence if previous else ()
    evidence = tuple(dict.fromkeys(
        event for event in (*historical, *events)
        if _key(event) in items and event.binding == items[_key(event)].binding
    ))
    snapshot = ExpectedDispatchSnapshot(at, timestamp(report["valid_until"]), complete,
                                        tuple(items.values()), evidence, frozenset({verifier}))
    findings = {_key(f): f for f in reduce_expected_dispatches(snapshot, end=at)}
    for key, row in items.items():
        finding = findings[key]
        if finding.missed_at:
            items[key] = replace(row, missed_at=finding.missed_at)
        if key not in seen and finding.state != "recovered":
            complete = False
    return replace(snapshot, expectations=tuple(items.values()), complete=complete)


def record(root, report):
    """Serialize passes and preserve the original deadline and first missed observation."""
    path, verifier, proof = source(root)
    at = timestamp(report["observed_at"])
    now = datetime.now(timezone.utc)
    if at > now:
        raise ValueError("future observation")
    db = sqlite3.connect(path, timeout=1)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS inventory "
                       "(observed TEXT PRIMARY KEY, workspace TEXT, verifier TEXT, body BLOB)")
            previous = latest(db, root, verifier, now)
            if previous and at <= previous.observed_at:
                raise ValueError("duplicate or out-of-order dispatch observation")
            snapshot = _merge(previous, report, at, verifier, proof)
            db.execute("INSERT INTO inventory VALUES (?, ?, ?, ?)",
                       (at.isoformat(timespec="microseconds"), str(Path(root).resolve()),
                        verifier, encode(snapshot)))
            return snapshot
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["record"])
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        data = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("inventory too large")
        snapshot = record(args.root, json.loads(data))
    except (OSError, sqlite3.Error, TypeError, KeyError, ValueError, AttributeError, RecursionError,
            RuntimeError, OverflowError):
        print("Dispatch observation rejected. Check source binding, timestamps and inventory.", file=sys.stderr)
        return exits.FAILURE
    print(json.dumps({"complete": snapshot.complete, "tracked": len(snapshot.expectations)}))
    return exits.OK if snapshot.complete else exits.FAILURE


if __name__ == "__main__":
    exits.run(main)
