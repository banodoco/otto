"""The canonical origin-lineage ``invocation_id`` (``CA-1a.0``).

One assistant message, one id. The identity is the immutable
``(root_session_id, entry_id, session_timestamp)`` triple — never the file path
a branched session happens to write to — so a copy, a fork or a retry of the
same attempt collapses to one row, while a distinct attempt stays distinct.

This is a ``core`` leaf: it imports only the standard library, so the ``engine``
executor receipt (:mod:`otto.executor_manifest`) and the ``packs:runtime``
accounting schema (:mod:`otto.accounting.schema`) both read one identity without
that engine → pack edge. :mod:`otto.accounting.schema` re-exports every name
here, so its consumers (``otto.accounting``, ``CE``'s receipt, the release gate)
keep importing one identity rather than keeping a second digest.
"""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import json
import re

__all__ = [
    "DISTINCT_ATTEMPT_FIXTURE",
    "DISTINCT_ATTEMPT_FIXTURE_ID",
    "IDENTITY_FIXTURE",
    "IDENTITY_FIXTURE_ID",
    "InvocationIdentityError",
    "canonical_invocation_id",
]

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class InvocationIdentityError(ValueError):
    """A triple that cannot name a canonical origin lineage."""


def _identity_text(value, where: str) -> str:
    """A non-empty, control-free, stripped identity component."""
    if value is None:
        raise InvocationIdentityError(f"{where} is required")
    if not isinstance(value, str) or not value.strip():
        raise InvocationIdentityError(f"{where} must be a non-empty string")
    if _CONTROL.search(value):
        raise InvocationIdentityError(f"{where} contains control characters")
    return value.strip()


def _identity_timestamp(value, where: str) -> str:
    text = _identity_text(value, where)
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        raise InvocationIdentityError(
            f"{where} must be an ISO 8601 timestamp: {text!r}") from None
    return text


def canonical_invocation_id(*, root_session_id, entry_id, session_timestamp) -> str:
    """The canonical ``invocation_id`` for one origin-lineage identity.

    The bytes are the contract: the lower-case hex SHA-256 of the canonical JSON
    of the three normalised components, with no prefix and no extra salt.
    """
    payload = {
        "root_session_id": _identity_text(root_session_id, "root_session_id"),
        "entry_id": _identity_text(entry_id, "entry_id"),
        "session_timestamp": _identity_timestamp(session_timestamp, "session_timestamp"),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Shared canonical-identity fixtures (the ``CE`` executor receipt join)
# --------------------------------------------------------------------------- #
#: One assistant message's immutable origin-lineage identity. A copy, a fork or
#: a retry of the same attempt re-emits **this** triple, so every consumer that
#: recomputes :func:`canonical_invocation_id` — the ``CE`` executor receipt and
#: the release gate — joins on one value rather than two.
IDENTITY_FIXTURE = {
    "root_session_id": "root-1",
    "entry_id": "entry-1",
    "session_timestamp": "2026-12-01T00:00:00Z",
}
#: The same root session, a **distinct** attempt: only ``entry_id`` differs, so
#: its ``invocation_id`` must differ too — distinct attempts stay distinct.
DISTINCT_ATTEMPT_FIXTURE = {
    "root_session_id": "root-1",
    "entry_id": "entry-2",
    "session_timestamp": "2026-12-01T00:00:00Z",
}
#: The ids the two fixtures must hash to. A consumer pins these rather than
#: re-deriving the recipe, so the join is asserted instead of assumed.
IDENTITY_FIXTURE_ID = canonical_invocation_id(**IDENTITY_FIXTURE)
DISTINCT_ATTEMPT_FIXTURE_ID = canonical_invocation_id(**DISTINCT_ATTEMPT_FIXTURE)
