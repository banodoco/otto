"""Read authorized dispatch observations at the review's cutoff.

A provider must resolve eligibility, the responsible assignment and authority,
the current binding, observation reference and digest independently of the
observation bytes. Execution evidence and its verifier must come from a
separate authorized reader. Workspace documents and worker reports are not
providers. The operator supplies the provider. A workspace cannot select one.
"""
from __future__ import annotations

from dataclasses import dataclass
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
