"""Receipt policy for an independently configured board reader."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json

from ...core.trusted_receipts import (
    AttributionContext, ReceiptStore, ReceiptUnavailableError, validate_trusted_receipt,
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
        sender = self.resolve(location)
        if sender is None:
            raise ReceiptUnavailableError("receipt refused: no trusted sender binding for board comment")
        if not isinstance(sender, BoardReceiptExpectation):
            raise ValueError("receipt refused: invalid trusted sender binding for board comment")
        expected = AttributionContext(
            principal=sender.principal, role=sender.role, job_id=sender.job_id,
            generation=sender.generation, operation="post_board_comment",
            repository_id=location.repository_id, target=f"issues/{location.issue}",
            github_object_id=str(location.comment_id),
        )
        receipt = validate_trusted_receipt(
            self.store, sender.receipt_id, expected=expected, content=body.encode("utf-8"),
            now=self.clock(), max_age=self.max_age,
        )
        if receipt.context.role != visible_role:
            raise ValueError("receipt refused: board sender role differs from broker attribution")
        return _key("otto-board-receipt-event-v1", scope, receipt.receipt_id,
                    asdict(expected), receipt.content_sha256)
