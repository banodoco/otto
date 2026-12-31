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
from .core import tool_readiness
from .pulse_expected import (
    DispatchEvidence, ExpectedDispatch, ExpectedDispatchSnapshot, HostObservation,
    reduce_expected_dispatches, expected_dispatch_visibility,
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
    if not _flag(row, "grant_present", True):
        return "missing_grant"
    for field, code in (("dirty_checkout", "dirty_checkout"), ("retained_receipt", "retained_receipt"),
                        ("handoff_missed", "missed_handoff"), ("stale_reservation", "stale_reservation"),
                        ("admission_busy", "admission_busy")):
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


def _host(raw, at):
    """The host observation a report carries, or ``None`` when it observed no host.

    The source observes its host itself: ``reachable`` and ``running`` are its own
    facts, and ``tool_readiness`` is the controller's bounded record of whether the
    worker tooling there was usable (``observe.py``'s published row), re-bounded
    here. The readiness is carried as the controller proved it, never inferred from
    reachability and never defaulted to ready.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("host"), str):
        raise ValueError("invalid host observation")
    seen = timestamp(raw["observed_at"])
    if seen > at:
        raise ValueError("cannot observe the host in the future")
    reported = raw.get("tool_readiness")
    return HostObservation(
        raw["host"], seen, raw["reachable"], raw["running"],
        tool_readiness=None if reported is None else tool_readiness.ToolReadiness.from_dict(reported))


def _held(previous, observed, at):
    """``observed``, with a tooling failure the same host already carried kept standing.

    A later observation of one host that reports no readiness, or a ready record
    that is undated, older than the failure, stale or for another host, leaves the
    recorded failure in place; only :func:`otto.core.tool_readiness.recovers`
    clears it. A different host owes nothing to the old one's record.

    A pass that omits the host altogether (the supervisor could not read it) is not
    an observation of a healthy one: the recorded failed host stands as it was last
    observed, with its original ``observed_at``, so the fault is neither dropped nor
    re-dated. What the pass did *not* see is not carried: that host's reachability
    and running state become unobserved (``None``), never the old ``True``.
    """
    old = previous.host if previous else None
    if old is None or not tool_readiness.is_failed(old.tool_readiness):
        return observed
    if observed is None:
        return replace(old, reachable=None, running=None)
    if old.host != observed.host:
        return observed
    kept = tool_readiness.merge(old.tool_readiness, observed.tool_readiness, end=at)
    return replace(observed, tool_readiness=tool_readiness.ToolReadiness.from_dict(kept))


def _execution(path, verifier, at):
    # This file is exported independently by the operator's execution observer.
    # No verifier identity or evidence comes from the scheduler report on stdin.
    try:
        feed = safe_json(path)
        if not _flag(feed, "complete") or timestamp(feed["through"]) < at:
            return False, ()
        events = []
        for raw in feed["events"]:
            if raw.get("actor", verifier) != verifier:
                raise ValueError("execution identity differs from trusted observer")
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
    items = {key: replace(row, observed=False) for key, row in prior.items()}
    seen = set()
    if not isinstance(report["expectations"], list):
        raise ValueError("expected an inventory")
    for raw in report["expectations"]:
        if not _flag(raw, "eligible", True):
            continue
        row = _expected(raw, at)
        key = _key(row)
        if _flag(raw, "observed_binding_only") and key not in prior:
            continue
        if key in seen:
            raise ValueError("duplicate expected dispatch")
        seen.add(key)
        if key in prior:
            old = prior[key]
            if old.settled:
                # A genuinely new obligation must have a new occurrence ID.
                items[key] = old
                continue
            row = replace(row, issued_at=old.issued_at, due_at=old.due_at, missed_at=old.missed_at,
                          refs=tuple(dict.fromkeys((*old.refs, *row.refs))))
        items[key] = row

    # Disappearing receipts and re-planning never cancel an admitted obligation.
    # Keep evidence for the current attempt only. Never transfer it to a retry.
    historical = previous.evidence if previous else ()
    known = set(historical)
    evidence = tuple(dict.fromkeys(
        event for event in (*historical, *events)
        if _key(event) in items and event.binding == items[_key(event)].binding
        and (event in known or _key(event) in seen)
    ))
    host = _held(previous, _host(report.get("host"), at), at)
    snapshot = ExpectedDispatchSnapshot(at, timestamp(report["valid_until"]), complete,
                                        tuple(items.values()), evidence, frozenset({verifier}), host)
    findings = {_key(f): f for f in reduce_expected_dispatches(snapshot, end=at)}
    for key, row in items.items():
        finding = findings[key]
        items[key] = replace(row, missed_at=finding.missed_at,
                             settled=finding.state == "recovered")
    return replace(snapshot, expectations=tuple(items.values()), complete=complete)


def _fold(hosts, at):
    """The one readiness record several rows of the same host agree on, or ``None``.

    Oldest ``checked_at`` first (an undated one before any dated one, a failure after a
    non-failure at the same instant), so a failure wins a tie, a newer failure beats an
    older ``ready`` and only a strictly newer, fresh ready proof clears one.
    """
    records = [tool_readiness.sanitize(h["tool_readiness"]) for h in hosts
               if h.get("tool_readiness") is not None]
    records.sort(key=lambda r: (r["checked_at"] or "", tool_readiness.is_failed(r)))
    held = None
    for record in records:
        held = tool_readiness.merge(held, record, end=at)
    return held


def join(reports):
    """Combine the enrolled lanes in one transaction at their shared coverage cutoff."""
    if not reports:
        raise ValueError("empty observation set")
    at = max(timestamp(r["observed_at"]) for r in reports)
    expiry = min(timestamp(r["valid_until"]) for r in reports)
    joined = dict(observed_at=at.isoformat(), valid_until=max(at, expiry).isoformat(),
                  complete=expiry >= at and all(_flag(r, "complete") for r in reports),
                  expectations=[item for r in reports for item in r["expectations"]])
    # One snapshot holds one host: lanes that observed different hosts are
    # ambiguous, and an ambiguous observation answers nothing rather than one lane's.
    hosts = [r["host"] for r in reports if r.get("host") is not None]
    if len({h.get("host") if isinstance(h, dict) else None for h in hosts}) > 1:
        raise ValueError("conflicting host observations")
    if hosts:
        # Reachability is the freshest row's own reading; the tooling record is every
        # row's, folded oldest-first through ``tool_readiness.merge`` so that the answer
        # never depends on row order or on which lane happened to observe last.
        freshest = max(hosts, key=lambda h: timestamp(h["observed_at"]))
        joined["host"] = dict(freshest, tool_readiness=_fold(hosts, at))
    return joined


def record(root, report):
    """Serialize passes and preserve the original deadline and first missed observation."""
    if isinstance(report, list):
        report = join(report)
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
    covered = expected_dispatch_visibility(snapshot, end=datetime.now(timezone.utc))
    print(json.dumps({"complete": covered, "tracked": len(snapshot.expectations)}))
    return exits.OK if covered else exits.FAILURE


if __name__ == "__main__":
    exits.run(main)
