"""Verification contract for independently stored broker attribution receipts.

This is an offline integration boundary, not a receipt issuer or a trust store.
Only a store authenticated to the broker may implement ``ReceiptStore``; a
receipt copied from a GitHub body or supplied by its author is not evidence.
The caller must obtain the expected context and object bytes independently and
use a stable, trusted reader ID. The store must atomically persist consumption
per (receipt ID, reader ID), including across processes and restarts.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import re
from typing import Protocol


@dataclass(frozen=True)
class AttributionContext:
    principal: str
    role: str
    job_id: str
    generation: int
    operation: str
    repository_id: int
    target: str
    github_object_id: str


@dataclass(frozen=True)
class TrustedReceipt:
    receipt_id: str
    context: AttributionContext
    content_sha256: str
    issued_at: datetime
    expires_at: datetime


class ReceiptUnavailableError(ValueError):
    """The broker record is not available yet. Keep this event pending."""


class ReceiptStoreUnavailableError(ReceiptUnavailableError):
    """A trusted receipt or assignment store could not be reached."""


class ReceiptStore(Protocol):
    def load(self, receipt_id: str) -> TrustedReceipt | None:
        """Load the immutable broker record from an authenticated source."""

    def consume_once(self, receipt_id: str, reader_id: str) -> bool:
        """Atomically record first consumption for this stable reader; false on replay."""


def _exact_string(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip()


def _valid_context(context: object) -> bool:
    return (isinstance(context, AttributionContext)
            and all(_exact_string(getattr(context, field)) for field in
                    ("principal", "role", "job_id", "operation", "target", "github_object_id"))
            and type(context.generation) is int and context.generation > 0
            and type(context.repository_id) is int and context.repository_id > 0)


def _utc(value: object) -> bool:
    return (isinstance(value, datetime) and value.tzinfo is not None
            and value.utcoffset() == timedelta(0))


def verify_trusted_receipt(store: ReceiptStore, receipt_id: str, *, reader_id: str,
                           expected: AttributionContext, content: bytes,
                           now: datetime, max_age: timedelta) -> TrustedReceipt:
    """Load, compare and consume a trusted record, or raise ``ValueError``.

    ``expected`` must come from trusted principal, job-generation and GitHub
    sources, not the visible role line or the receipt itself. ``content`` is the
    exact independently fetched object bytes. ``max_age`` is a trusted reader
    policy; expiry alone cannot grant an arbitrarily long validity period.
    Store errors propagate as failures. No consumption occurs on a mismatch.
    """
    if not _exact_string(reader_id):
        raise ValueError("receipt refused: invalid reader identity")
    receipt = validate_trusted_receipt(store, receipt_id, expected=expected, content=content,
                                       now=now, max_age=max_age)
    if store.consume_once(receipt_id, reader_id) is not True:
        raise ValueError("receipt refused: replay")
    return receipt


def validate_trusted_receipt(store: ReceiptStore, receipt_id: str, *,
                             expected: AttributionContext, content: bytes,
                             now: datetime | Callable[[], datetime], max_age: timedelta) -> TrustedReceipt:
    """Compare independent evidence without consuming it.

    For repeatable reads only. A durable admission journal must deduplicate
    the exact verified object before any effect. One-shot readers should
    use verify_trusted_receipt instead.
    """
    if (not _exact_string(receipt_id)
            or not _valid_context(expected) or not isinstance(content, bytes)
            or not (callable(now) or _utc(now)) or not isinstance(max_age, timedelta)
            or max_age <= timedelta(0)):
        raise ValueError("receipt refused: invalid independent evidence or policy")
    receipt = store.load(receipt_id)
    if receipt is None:
        raise ReceiptUnavailableError("receipt refused: missing broker record. Check the audit store before retrying.")
    if (not isinstance(receipt, TrustedReceipt) or receipt.receipt_id != receipt_id
            or not _valid_context(receipt.context) or receipt.context != expected
            or not isinstance(receipt.content_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", receipt.content_sha256) is None
            or receipt.content_sha256 != hashlib.sha256(content).hexdigest()
            or not _utc(receipt.issued_at) or not _utc(receipt.expires_at)):
        raise ValueError("receipt refused: missing or mismatched broker record. Check the broker audit record for this operation.")
    if callable(now):
        now = now()
    if (not _utc(now) or receipt.issued_at > now or receipt.expires_at <= now
            or receipt.expires_at < receipt.issued_at
            or now - receipt.issued_at > max_age):
        raise ValueError("receipt refused: stale or invalid freshness")
    return receipt
