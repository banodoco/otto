"""Receipt policy for an independently configured board reader."""

from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os

from .trusted_receipts import (
    AttributionContext, ReceiptStore, ReceiptStoreUnavailableError, ReceiptUnavailableError,
    validate_trusted_receipt,
)


@dataclass(frozen=True)
class BoardCommentLocation:
    repository_id: int
    issue: int
    comment_id: int


@dataclass(frozen=True)
class BoardReceiptExpectation:
    receipt_id: str
    principal: str
    role: str
    job_id: str
    generation: int


def _key(*values) -> str:
    return hashlib.sha256(json.dumps(values, separators=(",", ":"),
                                     sort_keys=True).encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


board_receipt_factory: ContextVar[Callable | None] = ContextVar("board_receipt_factory", default=None)


def receipt_policy_for_read(policy):
    """Resolve the policy injected by the trusted command or controller boundary."""
    if policy is not None:
        return policy
    factory = board_receipt_factory.get()
    if factory is not None:
        policy = factory()
    if policy is None and "OTTO_BOARD_RECEIPTS" in os.environ:
        raise ValueError("The host requires board receipts. Bind the trusted receipt reader.")
    return policy


class MissingBoardAssignment(ReceiptUnavailableError):
    """The controller has no assignment for this object."""


@dataclass(frozen=True)
class BoardReceiptPolicy:
    """Require trusted broker attribution for all board messages in this reader.

    Resolve the receipt ID and expected sender from an independently trusted
    association between the native object and the current job. The lookup
    gets provider coordinates only. The message and the broker's receipt
    cannot supply the expected sender or job generation.
    """

    store: ReceiptStore
    reader_id: str
    resolve: Callable[[BoardCommentLocation], BoardReceiptExpectation | None]
    max_age: timedelta
    clock: Callable[[], datetime] = _now

    def scope_key(self, transport_scope: str) -> str:
        if (not isinstance(self.reader_id, str) or not self.reader_id
                or self.reader_id != self.reader_id.strip()):
            raise ValueError("board receipt reader needs a configured reader ID")
        return _key("otto-board-receipt-reader-v1", self.reader_id, transport_scope)

    def validate(self, location: BoardCommentLocation, *, transport_scope: str,
                 body: str, visible_role: str) -> str:
        """Return a durable event marker after independently verifying the receipt."""
        scope = self.scope_key(transport_scope)

        def assigned_sender():
            try:
                sender = self.resolve(location)
            except OSError as exc:
                raise ReceiptStoreUnavailableError("Cannot read the current board assignment") from exc
            if sender is None:
                raise MissingBoardAssignment("receipt refused: no trusted sender binding for board comment")
            if not isinstance(sender, BoardReceiptExpectation):
                raise ValueError("receipt refused: invalid trusted sender binding for board comment")
            return sender

        sender = assigned_sender()

        def checked_at():
            if assigned_sender() != sender:
                raise ValueError("receipt refused: board assignment changed while reading the receipt")
            return self.clock()

        expected = AttributionContext(
            principal=sender.principal, role=sender.role, job_id=sender.job_id,
            generation=sender.generation, operation="post_board_comment",
            repository_id=location.repository_id, target=f"issues/{location.issue}",
            github_object_id=str(location.comment_id),
        )
        try:
            receipt = validate_trusted_receipt(
                self.store, sender.receipt_id, expected=expected, content=body.encode("utf-8"),
                now=checked_at, max_age=self.max_age,
            )
        except OSError as exc:
            raise ReceiptStoreUnavailableError("Cannot read the broker receipt from the audit store") from exc
        if receipt.context.role != visible_role:
            raise ValueError("receipt refused: board sender role differs from broker attribution")
        return _key("otto-board-receipt-event-v1", scope, receipt.receipt_id,
                    asdict(expected), receipt.content_sha256)
