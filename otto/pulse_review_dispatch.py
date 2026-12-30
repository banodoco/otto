"""Read authorized dispatch observations at the review's cutoff.

A provider must resolve eligibility, the responsible assignment and authority,
the current binding, observation reference and digest independently of the
observation bytes. Execution evidence and its verifier must come from a
separate authorized reader. Workspace documents and worker reports are not
providers. The operator supplies the provider. A workspace cannot select one.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import datetime

from .hosts.attempt_observation import AttemptExecution, AttemptIdentity
from .pulse_reviews import ReviewCustody, ReviewSpec


@dataclass(frozen=True)
class DispatchReviewSource:
    """One registered subject and independently resolved evidence.

    All fields come from the trusted provider, not an unchecked report. The
    original issuance and deadline belong to the registration and survive
    retries. A missing field is a gap, never evidence of absence.
    """

    spec: ReviewSpec
    binding: AttemptIdentity | None = None
    raw: bytes | None = None
    source_ref: str = ''
    source_digest: str = ''
    custody: ReviewCustody | None = None
    custody_valid_until: datetime | None = None
    execution: AttemptExecution | None = None
    trusted_verifiers: tuple[str, ...] = ()
    worker_actors: tuple[str, ...] = ()


def resolve_attempt_export(source: DispatchReviewSource, snapshot: dict) -> DispatchReviewSource:
    """Supply bytes for a registration authenticated outside the report.

    The operator pins the source reference, digest and current binding. Never
    infer any of them from the export. The collector checks the canonical
    bytes against the binding, validity window, and independent custody.
    """
    if (not isinstance(source, DispatchReviewSource) or not isinstance(source.binding, AttemptIdentity)
            or not source.source_ref or not source.source_digest or source.raw is not None):
        raise ValueError("Missing independent attempt registration")
    batch = snapshot.get("native_attempts") if isinstance(snapshot, dict) else None
    if (not isinstance(batch, dict) or type(batch.get("schema")) is not int or batch["schema"] != 1
            or snapshot.get("complete") is not True or batch.get("complete") is not True
            or not isinstance(batch.get("rows"), list)):
        raise ValueError("Native attempt coverage unavailable")
    matched = None
    for entry in batch["rows"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("observation"), dict):
            raise ValueError("Malformed attempt export")
        if entry.get("source_digest") != source.source_digest:
            continue
        raw = json.dumps(entry["observation"], sort_keys=True, separators=(",", ":")).encode()
        if matched is not None or hashlib.sha256(raw).hexdigest() != source.source_digest:
            raise ValueError("Ambiguous or changed attempt export")
        matched = raw
    if matched is None:
        raise ValueError("Registered attempt export unavailable")
    return replace(source, raw=matched)


def read_dispatch_reviews(reader, workspace, *, run, assignment, cutoff):
    """Distinguish a verified empty inventory from unavailable coverage."""
    from .gh import GitHubUnavailable

    try:
        rows = reader(workspace, run=run, assignment=assignment, cutoff=cutoff)
        if rows is None:
            return None
        rows = tuple(rows)
    except (OSError, ValueError, TypeError, GitHubUnavailable):
        return None
    if any(not isinstance(item, DispatchReviewSource) or not isinstance(item.spec, ReviewSpec)
           or item.spec.run != run or item.spec.workspace != "workspace:" + workspace.config.name
           for item in rows):
        return None
    return rows
