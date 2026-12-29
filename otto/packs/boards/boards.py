"""The board pack: write transport, journal, cursors and the watch loop.

The board grammar itself has one home in ``core``: :mod:`otto.core.board_codec`
owns the message types and ``@body-fields`` forms, the header contract,
:class:`BoardMessage` and ``parse_message`` / ``format_message``, and
:mod:`otto.core.board_reader` owns the read/transport protocol, the canonical
envelope marker and the ``otto-board-continuation`` grammar that links a board's
segments.  This module keeps the write transport, the durable per-recipient
journal and the watch loop, and re-exports the codec and reader surfaces so
``otto.packs.boards.boards`` and its ``otto.boards`` alias stay unchanged.
Parsing only describes a message: it does not authenticate a sender, grant
permission to act, deduplicate messages, or implement a mailbox transport.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from types import MappingProxyType

from ...core.board_codec import (
    ACTIVITY_ACTIVE,
    ACTIVITY_IDLE,
    ACTIVITY_MESSAGE_TYPE,
    ACTIVITY_VALUES,
    ACTIVITY_WAITING,
    BoardFormatError,
    BoardMessage,
    BodyForm,
    DEFAULT_BOARD_TYPES,
    DEFAULT_ISSUE_TYPES,
    EXPECT_FIELD,
    EXPECT_MESSAGE_TYPE,
    EXPECT_MESSAGE_TYPES,
    FAULT_KEY_FIELD,
    FAULT_MESSAGE_TYPE,
    REQUIRED_HEADER_FIELDS,
    _BARE_TASK_ID,
    _BOARD_NAME,
    _CANONICAL_DECIMAL,
    _FAULT_KEY_HEX,
    _FIELD_NAME,
    _FORM_MARKER,
    _HEADER,
    _HEADER_FIELD_NAMES,
    _ISSUE_NAME,
    _OPTIONAL,
    _TASK_FIELD_TYPES,
    _TASK_RULE,
    _declared_body_form,
    _declared_task_value,
    _extend_types,
    _refuse_task_value,
    _validate_header,
    _validate_header_value,
    board_types,
    body_form_registry,
    collect_task_row_ids,
    fault_key,
    format_message,
    issue_types,
    parse_message,
    task_row_ids_from_text,
    validate_body_form,
    validate_task_field,
)
from ...core.board_vocabulary import (
    ACTIONABLE, INFORMATIONAL, FILTERED_WRONG_RECIPIENT, FILTERED_WRONG_RUN,
    FILTERED_MALFORMED, FILTERED_UNBOUND_SESSION, FILTERED_UNTRUSTED_AUTHOR,
    FILTERED_BROADCAST, FILTERED_UNKNOWN_TYPE, EDIT_CONFLICT, UNVERIFIED_ORIGINAL,
    LOGICAL_CONFLICT, DUPLICATE_LOGICAL, FILTERED_EDIT, _NON_AUTHORITATIVE,
    INTERRUPT_TYPES,
)
from ...core.board_receipts import BoardReceiptPolicy, MissingBoardAssignment, receipt_policy_for_read
from ...core.trusted_receipts import ReceiptUnavailableError
from ...core.board_reader import (
    MESSAGE_ID_MARKER, SUCCESSOR_MARKER_PREFIX, _CONTINUATION, _REPOSITORY,
    message_marker, is_successor_marker, segment_key, successor_marker,
    continuation_line, continuation_link, COMMENTS_CAP, _INFORMATIONAL_TYPES,
    _DEFAULT_ACTIONABLE_TYPES, _PAGE_SIZE, MAX_SEGMENTS, UNKNOWN, LIVE_STATES,
    INTERRUPT_WINDOW_SECONDS, INTERRUPT_CAP, _age, RecipientState,
    recipient_state, wake_decision, drift_warning, interrupt_gate,
    BoardReadError, BoardReceiptReadError, FetchResult, Transport, _gh_transport, _raw_token,
    _gh_cli_scope, board_credential_scope, ConditionalBoardReader,
    default_board_reader, ClassifiedComment, OriginalProvenance,
    _provider_time, _original_provenance, _payload_digest, _classify,
    resolve_segments, resolve_plan_segments, BoardRead, _scan_floor,
    _validate_marks, _comment_fields, _MAX_PAGES_PER_SEGMENT,
    _iter_segment_comments, read_board, attempts_board_message,
    MalformedComment, read_messages_with_findings, read_messages,
    capture_watermark, refresh_board_comment, verify_board_attribution,
)

# --- Write transport ------------------------------------------------------

def repair_board_root_run(repo: str, root: int, *, run: str | None = None,
                          poster: str | None = None, dry_run: bool = False) -> dict:
    """Check or repair a root binding through the same writer as board posts."""
    from ...effects import repair_board_root_run as repair

    return repair(repo, root, run=run, poster=poster, dry_run=dry_run)


def reset_board_reserved(operation_id: str, attempt_id: str, *, evidence: str,
                         dry_run: bool = False) -> dict:
    """Explicitly clear one orphaned pre-attempt `reserved` row in the send store."""
    from ...effects import reset_board_reserved as reset

    return reset(operation_id, attempt_id, evidence=evidence, dry_run=dry_run)

# ``post_message`` is the board write transport: it validates and formats the
# message, then routes the write through the engine's logical-board effect.
# It lives with that effect in the engine and is re-exported here so
# ``otto.packs.boards.boards.post_message`` and its ``otto.boards`` alias
# keep their public surface.
from ...effects import post_message  # noqa: F401  (re-export)


# --- Journal, cursors, and watch ------------------------------------------

_DELIVERED_STATES = frozenset({"accepted", "woken", "resumed", "queued"})
_UNSENT_STATES = frozenset({"ready", "refused", "unsupported"})
_RESOLVED_STATES = _DELIVERED_STATES | frozenset({"filtered", "informational",
                              "duplicate"})
_UNRESOLVED_STATES = frozenset({"ready", "pending", "unknown", "conflict", "unsupported",
                                "refused"})


@dataclass(frozen=True)
class JournalEntry:
    """One durable delivery record (section 5.1). Written with state
    `pending` before any adapter side effect, so a crash cannot leave a
    message looking unsent."""
    key: str
    segment_issue: int
    comment_id: int
    logical_id: str | None
    digest: str
    message_type: str | None
    classification: str
    state: str
    body: str = ""
    receipt: str | None = None
    reason: str | None = None
    attribution_key: str | None = None

    def to_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__dataclass_fields__
                if name != "attribution_key" or self.attribution_key is not None}

    @classmethod
    def from_dict(cls, data) -> "JournalEntry":
        if not isinstance(data, dict) or set(data) - set(cls.__dataclass_fields__):
            raise BoardReadError("delivery journal entry is malformed")
        try:
            entry = cls(**data)
        except TypeError as exc:
            raise BoardReadError("delivery journal entry is malformed") from exc
        if (type(entry.segment_issue) is not int or entry.segment_issue < 1
                or type(entry.comment_id) is not int or entry.comment_id < 1
                or not isinstance(entry.key, str) or not entry.key
                or not isinstance(entry.body, str)
                or entry.digest != _payload_digest(entry.body)
                or not isinstance(entry.state, str)
                or entry.state not in _RESOLVED_STATES | _UNRESOLVED_STATES
                or not isinstance(entry.classification, str)):
            raise BoardReadError("delivery journal entry is malformed")
        for value in (entry.logical_id, entry.message_type, entry.receipt, entry.reason):
            if value is not None and not isinstance(value, str):
                raise BoardReadError("delivery journal entry is malformed")
        if entry.state in _DELIVERED_STATES and not (entry.receipt or "").strip():
            raise BoardReadError("delivery acceptance has no receipt")
        if entry.attribution_key is not None and not _is_attribution_key(entry.attribution_key):
            raise BoardReadError("delivery journal has malformed broker attribution")
        return entry


@dataclass(frozen=True)
class BoardDeliveryState:
    """Per-recipient durable state: observation scan, accepted frontier,
    watermark, and journal are separate facts (section 5.1 cursors). The
    frontier is the contiguous segment/comment position up to which every
    entry is accepted, queued, or deliberately filtered with a record."""
    repository: str
    root_issue: int
    logical_board: str | None
    run: str
    recipient_role: str
    recipient_session: str | None = None
    binding_generation: int = 1
    watermark: Mapping[int, int] = field(default_factory=dict)
    scan: Mapping[int, int] = field(default_factory=dict)
    segments: tuple[int, ...] = ()
    frontier_segment: int | None = None
    frontier_comment_id: int = 0
    journal: tuple[JournalEntry, ...] = ()
    acknowledged: tuple[str, ...] = ()
    receipt_scope: str | None = None

    def to_dict(self) -> dict:
        return {"version": 1, "repository": self.repository,
                "root_issue": self.root_issue, "logical_board": self.logical_board,
                "run": self.run, "recipient_role": self.recipient_role,
                "recipient_session": self.recipient_session,
                "binding_generation": self.binding_generation,
                "watermark": {str(k): v for k, v in self.watermark.items()},
                "scan": {str(k): v for k, v in self.scan.items()},
                "segments": list(self.segments),
                "frontier_segment": self.frontier_segment,
                "frontier_comment_id": self.frontier_comment_id,
                "journal": [entry.to_dict() for entry in self.journal],
                "acknowledged": list(self.acknowledged),
                **({"receipt_scope": self.receipt_scope} if self.receipt_scope is not None else {})}

    @classmethod
    def from_dict(cls, data) -> "BoardDeliveryState":
        if (not isinstance(data, dict) or type(data.get("version")) is not int
                or data["version"] != 1):
            raise BoardReadError("delivery state has an unsupported version")
        def marks(key):
            raw = data.get(key, {})
            if not isinstance(raw, dict):
                raise BoardReadError(f"delivery state {key} is malformed")
            try:
                if any(not isinstance(k, str) or not re.fullmatch(r"[1-9][0-9]*", k)
                       for k in raw):
                    raise ValueError("invalid issue ID")
                return _validate_marks({int(k): v for k, v in raw.items()}, key)
            except (TypeError, ValueError) as exc:
                raise BoardReadError(f"delivery state {key} is malformed") from exc
        try:
            for key in ("segments", "journal", "acknowledged"):
                if not isinstance(data.get(key, []), list):
                    raise BoardReadError(f"delivery state {key} is malformed")
            state = cls(repository=data["repository"], root_issue=data["root_issue"],
                       logical_board=data.get("logical_board"), run=data["run"],
                       recipient_role=data["recipient_role"],
                       recipient_session=data.get("recipient_session"),
                       binding_generation=data.get("binding_generation", 1),
                       watermark=marks("watermark"), scan=marks("scan"),
                       segments=tuple(data.get("segments", [])),
                       frontier_segment=data.get("frontier_segment"),
                       frontier_comment_id=data.get("frontier_comment_id", 0),
                       journal=tuple(JournalEntry.from_dict(e)
                                     for e in data.get("journal", [])),
                       acknowledged=tuple(data.get("acknowledged", [])),
                       receipt_scope=data.get("receipt_scope"))
            _validate_delivery_state(state)
            return state
        except BoardReadError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise BoardReadError("delivery state is malformed") from exc


def _is_attribution_key(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _validate_delivery_state(state: BoardDeliveryState) -> None:
    if (not isinstance(state.repository, str) or not _REPOSITORY.fullmatch(state.repository)
            or type(state.root_issue) is not int or state.root_issue < 1
            or type(state.binding_generation) is not int or state.binding_generation < 1
            or type(state.frontier_comment_id) is not int or state.frontier_comment_id < 0):
        raise BoardReadError("delivery state has an invalid binding or frontier")
    try:
        for key in ("run", "recipient_role"):
            _validate_header_value(key, getattr(state, key))
        for key in ("logical_board", "recipient_session"):
            if getattr(state, key) is not None:
                _validate_header_value(key, getattr(state, key))
    except BoardFormatError as exc:
        raise BoardReadError("delivery state has an invalid binding") from exc
    _validate_marks(state.watermark, "watermark")
    _validate_marks(state.scan, "scan")
    if (any(type(n) is not int or n < 1 for n in state.segments)
            or len(set(state.segments)) != len(state.segments)
            or (state.segments and state.segments[0] != state.root_issue)):
        raise BoardReadError("delivery state segments are malformed")
    if state.frontier_segment is not None:
        if (type(state.frontier_segment) is not int or state.frontier_segment < 1
                or state.frontier_comment_id > state.scan.get(state.frontier_segment, -1)):
            raise BoardReadError("delivery state frontier is outside its scan")
    elif state.frontier_comment_id:
        raise BoardReadError("delivery state frontier has no segment")
    if state.receipt_scope is not None and not _is_attribution_key(state.receipt_scope):
        raise BoardReadError("delivery state has a malformed receipt reader scope")
    keys = set()
    for entry in state.journal:
        JournalEntry.from_dict(entry.to_dict())
        expected_key = (f"g{state.binding_generation}:{entry.segment_issue}:"
                        f"{entry.comment_id}:{entry.logical_id or '-'}:{entry.digest[:16]}")
        # Conflict observations have their own key, even when the edited
        # bytes equal the original delivery bytes. Old conflict-only journal
        # entries remain readable; never reinterpret them as deliveries.
        valid_keys = {expected_key}
        if entry.state == "conflict":
            valid_keys.add(expected_key + ":conflict")
        elif entry.state == "filtered" and entry.classification == FILTERED_EDIT:
            valid_keys.add(expected_key + ":filtered-edit")
        # A receipt-bound single delivery persists its claim and outcome
        # before committing the poll cursor, in case the next check fails.
        if (entry.key not in valid_keys or entry.key in keys
                or state.receipt_scope is None and entry.comment_id > state.scan.get(entry.segment_issue, -1)
                or entry.segment_issue not in state.segments):
            raise BoardReadError("delivery journal does not match its binding and scan")
        if (entry.attribution_key is not None and state.receipt_scope is None
                or state.receipt_scope is not None and entry.state not in ("filtered", "conflict")
                and entry.attribution_key is None):
            raise BoardReadError("delivery journal is missing its exact receipt reader or attribution")
        keys.add(entry.key)
    if any(not isinstance(lid, str) or not lid for lid in state.acknowledged):
        raise BoardReadError("delivery state acknowledgements are malformed")


def initial_delivery_state(*, repository: str, root_issue: int, run: str,
                           recipient_role: str, recipient_session: str | None = None,
                           logical_board: str | None = None,
                           watermark: Mapping[int, int] | None = None,
                           binding_generation: int = 1) -> BoardDeliveryState:
    """A fresh binding. When a pre-launch watermark is supplied, the accepted
    frontier starts there: everything at or below it was observed before this
    recipient existed and is not owed delivery."""
    marks = _validate_marks(watermark, "watermark")
    frontier_segment, frontier_id = None, 0
    if marks:
        frontier_segment = list(marks)[-1]  # capture order is chain order
        frontier_id = marks[frontier_segment]
    state = BoardDeliveryState(
        repository=repository, root_issue=root_issue, logical_board=logical_board,
        run=run, recipient_role=recipient_role, recipient_session=recipient_session,
        binding_generation=binding_generation, watermark=marks, scan=dict(marks),
        frontier_segment=frontier_segment, frontier_comment_id=frontier_id)
    _validate_delivery_state(state)
    return state


def acknowledge(state: BoardDeliveryState, logical_ids) -> BoardDeliveryState:
    """Receiver processing acknowledgement, separate from delivery acceptance.
    A queue receipt never counts as this."""
    acked = state.acknowledged + tuple(
        lid for lid in logical_ids if lid and lid not in state.acknowledged)
    return replace(state, acknowledged=acked)


def _state_lock(path: Path):
    from contextlib import contextmanager

    @contextmanager
    def hold():
        lock = path.with_name("." + path.name + ".otto-board-lock")
        try:
            lock.mkdir()
        except FileExistsError as exc:
            raise BoardReadError(
                "delivery state is locked by another writer; inspect before retry") from exc
        try:
            yield
        finally:
            lock.rmdir()

    return hold()


def _write_delivery_state(path: Path, state: BoardDeliveryState) -> None:
    """Durable atomic publication; the caller holds the binding's guard."""
    _validate_delivery_state(state)
    data = json.dumps(state.to_dict(), sort_keys=True).encode("utf-8")
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".otto-board-")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def save_delivery_state(path, state: BoardDeliveryState) -> None:
    """Save a state snapshot. Use watch_board_file for a guarded whole poll."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _state_lock(path):
        _write_delivery_state(path, state)


def watch_board_file(reader: ConditionalBoardReader, path, initial: BoardDeliveryState, *,
                     capture: bool = False, receipt_policy: BoardReceiptPolicy | None = None,
                     **watch_options) -> "WatchResult":
    """One durable watch poll: hold a single-writer guard from load to receipt.

    A new binding's watermark is saved before observation/delivery begins.
    Existing state always wins over a stale caller snapshot. A lock surviving
    a controller crash requires explicit custody recovery, never blind expiry.
    Call once per configured scheduler slot with a fresh reader, not a tight loop.
    """
    receipt_policy = receipt_policy_for_read(receipt_policy)
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    _validate_delivery_state(initial)
    with _state_lock(path):
        existing = path.exists()
        if existing:
            state = load_delivery_state(path)
            binding_fields = ("repository", "root_issue", "logical_board", "run",
                              "recipient_role", "recipient_session", "binding_generation")
            if any(getattr(state, name) != getattr(initial, name) for name in binding_fields):
                raise BoardReadError("board watch arguments do not match the saved delivery state")
            if capture:
                raise BoardReadError("--capture-watermark is only for creating a new delivery state")
        else:
            state = initial
            if capture:
                marks = capture_watermark(reader, repository=state.repository,
                                          root_issue=state.root_issue, run=state.run,
                                          logical_board=state.logical_board)
                state = initial_delivery_state(
                    repository=state.repository, root_issue=state.root_issue,
                    run=state.run, logical_board=state.logical_board,
                    recipient_role=state.recipient_role,
                    recipient_session=state.recipient_session,
                    binding_generation=state.binding_generation, watermark=marks)
        bound_state = _bound_receipt_state(reader, state, receipt_policy)
        if not existing or bound_state != state:
            _write_delivery_state(path, bound_state)
        return watch_board(reader, bound_state, receipt_policy=receipt_policy,
                           persist=lambda new: _write_delivery_state(path, new),
                           **watch_options)


def load_delivery_state(path) -> BoardDeliveryState:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BoardReadError(f"cannot read delivery state {path}") from exc
    return BoardDeliveryState.from_dict(data)


@dataclass(frozen=True)
class DeliveryOutcome:
    """An adapter's evidenced result for one call (section 6.2 vocabulary,
    reduced here to the delivery facts watch may act on)."""
    status: str  # accepted | woken | resumed | queued | refused | unknown | unsupported
    receipt: str | None = None
    reason: str | None = None


def _delivery_outcome(outcome) -> DeliveryOutcome:
    if (not isinstance(outcome, DeliveryOutcome)
            or not isinstance(outcome.status, str)
            or outcome.status not in _DELIVERED_STATES | {"refused", "unknown", "unsupported"}
            or (outcome.reason is not None and not isinstance(outcome.reason, str))
            or (outcome.receipt is not None and not isinstance(outcome.receipt, str))):
        return DeliveryOutcome("unknown", reason="adapter returned no usable outcome")
    if outcome.status in _DELIVERED_STATES and not (outcome.receipt or "").strip():
        return DeliveryOutcome("unknown", reason="adapter acceptance has no native receipt")
    return outcome


class NoBoardAdapter:
    """The honest default before HB-3: no host can be signalled, so eligible
    entries stay pending/unknown in the journal rather than looking sent."""

    def deliver(self, batch) -> DeliveryOutcome:
        return DeliveryOutcome("unsupported", reason="no board adapter is configured")


@dataclass(frozen=True)
class WatchResult:
    state: BoardDeliveryState
    read: BoardRead
    batch: tuple[ClassifiedComment, ...]
    outcome: DeliveryOutcome | None
    pending: tuple[JournalEntry, ...]
    conflicts: tuple[JournalEntry, ...]
    next_mover: str | None


def _entry_for(state: BoardDeliveryState, comment: ClassifiedComment,
               entry_state: str, reason: str | None = None, *,
               original: JournalEntry | None = None) -> JournalEntry:
    logical_id = original.logical_id if original is not None else comment.logical_id
    logical = logical_id or "-"
    suffix = ":conflict" if entry_state == "conflict" else ""
    if entry_state == "filtered" and comment.classification == FILTERED_EDIT:
        suffix = ":filtered-edit"
    return JournalEntry(
        key=f"g{state.binding_generation}:{comment.segment_issue}:"
            f"{comment.comment_id}:{logical}:{comment.digest[:16]}{suffix}",
        segment_issue=comment.segment_issue, comment_id=comment.comment_id,
        logical_id=logical_id, digest=comment.digest,
        message_type=comment.message.message_type if comment.message else None,
        classification=comment.classification, state=entry_state,
        body=comment.body, reason=reason or comment.reason,
        attribution_key=comment.attribution_key if original is None else None)


def _retry_comment(entry: JournalEntry, extra_types=None) -> ClassifiedComment:
    try:
        message = parse_message(entry.body, extra_types=extra_types)
    except BoardFormatError:
        message = None
    return ClassifiedComment(entry.comment_id, entry.segment_issue, None, None,
                             ACTIONABLE, entry.reason or "retry after refusal",
                             entry.digest, entry.body, message,
                             attribution_key=entry.attribution_key)


def _verified_delivery(reader, policy, entry, observed, *, extra_types, trusted_authors):
    """Revalidate an unsent entry against the current native object and job."""
    if observed is None or observed.body != entry.body:
        raise ValueError("receipt refused: original board comment is missing or changed")
    observed = refresh_board_comment(reader, repository=observed.provenance.repository,
                                     segment=entry.segment_issue, comment_id=entry.comment_id)
    if observed.body != entry.body:
        raise ValueError("receipt refused: original board comment changed before delivery")
    if trusted_authors is not None and observed.author not in trusted_authors:
        raise ValueError("receipt refused: board author is outside the configured allowlist")
    message = parse_message(observed.body, extra_types=extra_types)
    validate_body_form(message, extra_types=extra_types)
    try:
        attribution = verify_board_attribution(
            reader, policy, body=observed.body, message=message, provenance=observed.provenance)
    except MissingBoardAssignment as exc:
        # A previously authorized assignment has disappeared. Only an
        # independent new publication may deliver under another assignment.
        raise ValueError(str(exc)) from exc
    except ReceiptUnavailableError as exc:
        if policy.clock() - _provider_time(observed.provenance.created_at) < policy.max_age:
            raise BoardReceiptReadError(f"board comment {entry.comment_id}: {exc}") from exc
        raise ValueError(str(exc)) from exc
    if attribution != entry.attribution_key:
        raise ValueError("receipt refused: sender assignment differs from the original attribution")
    return replace(observed, message=message, attribution_key=attribution)


def _advance_frontier(state: BoardDeliveryState, segments: tuple[int, ...]):
    order = {segment: index for index, segment in enumerate(segments)}
    ordered = sorted(state.journal,
                     key=lambda e: (order.get(e.segment_issue, len(order)),
                                    e.comment_id))
    frontier_segment, frontier_id = state.frontier_segment, state.frontier_comment_id
    frontier_at = (order.get(frontier_segment, -1), frontier_id)
    for entry in ordered:
        if entry.state not in _RESOLVED_STATES:
            break
        at = (order.get(entry.segment_issue, len(order)), entry.comment_id)
        if at > frontier_at:  # the frontier never moves backward
            frontier_segment, frontier_id = entry.segment_issue, entry.comment_id
            frontier_at = at
    return frontier_segment, frontier_id


def _bound_receipt_state(reader, state, receipt_policy):
    scope = receipt_policy.scope_key(reader.scope) if receipt_policy is not None else None
    if state.receipt_scope == scope:
        return state
    if state.receipt_scope is not None or state.journal:
        raise BoardReadError("receipt reader scope differs from the durable board watch")
    return replace(state, receipt_scope=scope)


def watch_board(reader: ConditionalBoardReader, state: BoardDeliveryState, *,
                adapter=None, persist: Callable[[BoardDeliveryState], None] | None = None,
                extra_types: Mapping[str, str] | None = None,
                actionable_types=None, informational_types=None,
                trusted_authors=None, known_logical: Mapping[str, str | None] | None = None,
                receipt_policy: BoardReceiptPolicy | None = None,
                ) -> WatchResult:
    """One watch poll (section 5.2 steps 2-6) for one recipient binding.

    Reads once, records every newly seen comment in the journal, and calls
    the adapter at most once with the ordered actionable batch. Pending
    entries are durable (via `persist`, when given) before the adapter is
    called. The scan advances over observed comments; the accepted frontier
    advances only over accepted or deliberately filtered journal entries.
    Pending or unknown entries from an earlier poll are reconciled through
    the adapter's optional `reconcile` and never blindly resent; while one
    blocks, this recipient's batch pauses and a named next mover is reported.
    Receiver acknowledgement stays separate (`acknowledge`). No workflow
    transition is executed here. This is the in-memory/injected-store core;
    real controllers must use watch_board_file or hold their binding's guard
    around loading state, this entire call, and durable persistence. A missing
    persist callback is suitable only for simulations, not a live adapter.
    `known_logical` seeds identities already woken elsewhere (another binding
    on the same account, say) so this binding records them as duplicates
    instead of signalling them again.
    A receipt policy binds the journal to the configured reader and records
    verified native events durably before any adapter call. Use a fresh watch
    binding or an empty journal when enabling the policy.
    """
    receipt_policy = receipt_policy_for_read(receipt_policy)
    _validate_delivery_state(state)
    if receipt_policy is not None and persist is None:
        raise BoardReadError("receipt-authorized watches require a durable delivery journal")
    bound_state = _bound_receipt_state(reader, state, receipt_policy)
    if persist is not None and bound_state != state:
        persist(bound_state)
    state = bound_state
    adapter = adapter or NoBoardAdapter()
    known_native, known_conflicts, original_native = {}, set(), {}
    known_logical = dict(known_logical or {})
    known_filtered_edits = set()
    for entry in state.journal:
        native = (entry.segment_issue, entry.comment_id)
        known_native.setdefault(native, set()).add(entry.digest)
        # The earliest journalled native identity survives subsequent edits,
        # including edits that change or erase the envelope.
        original_native.setdefault(native, entry)
        if entry.state == "conflict":
            known_conflicts.add((*native, entry.digest))
        elif entry.classification == FILTERED_EDIT:
            known_filtered_edits.add((*native, entry.digest))
        elif entry.logical_id and entry.classification in (ACTIONABLE, INFORMATIONAL):
            known_logical.setdefault(entry.logical_id, entry.digest)
    for entry in state.journal:
        if entry.state == "conflict" and entry.logical_id:
            known_logical.setdefault(entry.logical_id, None)
    known_unrelated = {native for native, entry in original_native.items()
                       if entry.state == "filtered" and entry.classification in _NON_AUTHORITATIVE}
    retry_natives = {(e.segment_issue, e.comment_id) for e in state.journal
                     if e.state in _UNSENT_STATES | {"pending", "unknown"}} if receipt_policy else ()
    read = read_board(reader, repository=state.repository, root_issue=state.root_issue,
                      run=state.run, logical_board=state.logical_board,
                      recipient_role=state.recipient_role,
                      recipient_session=state.recipient_session,
                      scan=state.scan, watermark=state.watermark,
                      extra_types=extra_types, actionable_types=actionable_types,
                      informational_types=informational_types,
                      trusted_authors=trusted_authors, known_comments=known_native,
                      known_conflicts=known_conflicts, known_logical=known_logical,
                      known_unrelated=known_unrelated, known_filtered_edits=known_filtered_edits,
                      receipt_policy=receipt_policy, hold_for_receipts=True, retry_natives=retry_natives)
    if state.segments and read.segments[:len(state.segments)] != state.segments:
        raise BoardReadError("verified board continuation chain changed under the delivery binding")
    journal = list(state.journal)

    def replace_entry(entry: JournalEntry, **changes) -> None:
        for index, current in enumerate(journal):
            if current.key == entry.key:
                journal[index] = replace(current, **changes)
                return

    reconciled_outcome = None
    reconcile = getattr(adapter, "reconcile", None)
    if callable(reconcile):
        for entry in list(journal):
            if entry.state not in ("pending", "unknown"):
                continue
            try:
                outcome = _delivery_outcome(reconcile(entry))
            except Exception as exc:  # an adapter failure is unknown, not unsent
                outcome = DeliveryOutcome("unknown", reason=f"reconcile failed: {type(exc).__name__}")
            if outcome.status == "unsupported":
                outcome = DeliveryOutcome("unknown", reason="adapter cannot reconcile prior submission")
            replace_entry(entry, state=outcome.status, receipt=outcome.receipt,
                          reason=outcome.reason)
            reconciled_outcome = outcome

    # Ambiguity carried over from an earlier poll pauses this recipient;
    # a conflict discovered in this poll halts the frontier at its position
    # (below) without stranding the legitimate messages before it.
    # `unsupported` is confirmed non-submission, so it is retryable below
    # rather than blocking, like `refused`.
    blocking = [e for e in journal if e.state in ("pending", "unknown")]

    for comment in read.messages:
        native = (comment.segment_issue, comment.comment_id)
        if native in known_unrelated and comment.classification in _NON_AUTHORITATIVE:
            # Keep actual edit evidence without assigning a non-authoritative
            # observation's conflict to this delivery binding. Unchanged
            # unverified metadata alone cannot create a new obligation.
            proof = comment.provenance
            if proof.status != "edited":
                continue
            reason = (f"{comment.reason}; {proof.reason}; "
                      f"created_at={proof.created_at}; updated_at={proof.updated_at}")
            diagnostic = _entry_for(state, replace(comment, classification=FILTERED_EDIT),
                                    "filtered", reason, original=original_native[native])
            if not any(e.key == diagnostic.key for e in journal):
                journal.append(diagnostic)
            continue
        if (comment.classification in (EDIT_CONFLICT, UNVERIFIED_ORIGINAL, LOGICAL_CONFLICT)
                or native in known_native):
            original = original_native.get(native)
            reason = comment.reason
            if original is not None and original.logical_id != comment.logical_id:
                reason += (f"; original logical id {original.logical_id!r}, "
                           f"observed logical id {comment.logical_id!r}")
            conflict = _entry_for(state, comment, "conflict", reason, original=original)
            # Never replace a delivery entry, including a pending/unknown
            # submission or an accepted original with the same digest.
            if not any(e.key == conflict.key for e in journal):
                journal.append(conflict)
            continue
        if comment.classification == DUPLICATE_LOGICAL:
            journal.append(_entry_for(state, comment, "duplicate"))
        elif comment.classification in (ACTIONABLE, INFORMATIONAL):
            journal.append(_entry_for(state, comment,
                                      "ready" if comment.classification == ACTIONABLE
                                      else "informational"))
        else:
            journal.append(_entry_for(state, comment, "filtered"))

    ready = [e for e in journal if e.state in _UNSENT_STATES]
    batch: tuple[ClassifiedComment, ...] = ()
    outcome: DeliveryOutcome | None = reconciled_outcome
    next_mover = None
    deliver_one = getattr(adapter, "deliver_one", None)
    individual_receipts = receipt_policy is not None and callable(deliver_one)

    def verified(entry, observed):
        try:
            return _verified_delivery(reader, receipt_policy, entry, observed,
                                      extra_types=extra_types, trusted_authors=trusted_authors)
        except BoardReadError:
            raise
        except ValueError as exc:
            replace_entry(entry, state="filtered", receipt=None, reason=str(exc))
            return None

    if blocking:
        next_mover = ("manager/manual receiver must reconcile the pending journal "
                      "entries before this recipient is signalled again")
    else:
        order = {segment: index for index, segment in enumerate(read.segments)}
        conflict_at = [(order.get(e.segment_issue, len(order)), e.comment_id)
                       for e in journal if e.state == "conflict"]
        cutoff = min(conflict_at) if conflict_at else None
        conflict_ids = {e.logical_id for e in journal
                        if e.state == "conflict" and e.logical_id}
        conflict_natives = {(e.segment_issue, e.comment_id) for e in journal
                            if e.state == "conflict"}
        # A new, explicitly linked correction is a separate logical message.
        # It may be delivered without treating the disputed event as accepted
        # or advancing the contiguous frontier through that conflict.
        def correction(entry):
            try:
                message = parse_message(entry.body, extra_types=extra_types)
            except BoardFormatError:
                return False
            return (message.reply_to in conflict_ids and
                    message.message_id not in conflict_ids)

        retryable = [e for e in ready
                     if (e.segment_issue, e.comment_id) not in conflict_natives
                     and (cutoff is None
                          or (order.get(e.segment_issue, len(order)), e.comment_id) < cutoff
                          or correction(e))]
        retryable.sort(key=lambda e: (order[e.segment_issue], e.comment_id))
        fresh = {(m.segment_issue, m.comment_id): m for m in read.messages}
        selected = []
        for entry in retryable:
            native = (entry.segment_issue, entry.comment_id)
            observed = fresh.get(native) or read.retry_observations.get(native)
            if receipt_policy is None:
                comment = (observed if observed is not None and observed.digest == entry.digest
                           else _retry_comment(entry, extra_types))
            elif individual_receipts:
                selected.append((entry, observed))
                continue
            else:
                comment = verified(entry, observed)
            if comment is not None:
                selected.append((entry, comment))
                # The adapter call makes confirmed non-submission ambiguous again.
                replace_entry(entry, state="pending", receipt=None)
        if not individual_receipts:
            batch = tuple(comment for _, comment in selected)
    scan = {**state.scan, **read.proposed_scan}
    if individual_receipts:
        # A previous interrupted poll may have durably observed a comment
        # that was deleted before the scan could be committed.
        for entry in journal:
            scan[entry.segment_issue] = max(scan.get(entry.segment_issue, 0), entry.comment_id)
    working = replace(state, journal=tuple(journal), scan=scan, segments=read.segments)
    if not blocking and individual_receipts:
        attempted = []
        for entry, observed in selected:
            comment = verified(entry, observed)
            if comment is None:
                continue
            replace_entry(entry, state="pending", receipt=None)
            persist(replace(working, scan=state.scan, journal=tuple(journal)))
            attempted.append(comment)
            try:
                outcome = _delivery_outcome(deliver_one(comment))
            except Exception as exc:
                outcome = DeliveryOutcome("unknown", reason=f"adapter failed: {type(exc).__name__}")
            replace_entry(entry, state=outcome.status, receipt=outcome.receipt,
                          reason=outcome.reason or entry.reason)
            persist(replace(working, scan=state.scan, journal=tuple(journal)))
            if outcome.status not in _DELIVERED_STATES:
                break
        batch = tuple(attempted)
    elif batch:
        if persist is not None:
            persist(working)  # journal before signalling
        if callable(deliver_one):
            # Host adapters admit and receipt one logical identity at a time.
            # A partial batch must never lend one message's receipt to another.
            attempted = []
            paused = False
            for comment in batch:
                entry = _entry_for(state, comment, "pending")
                if paused:
                    replace_entry(entry, state="ready", receipt=None)
                    continue
                attempted.append(comment)
                try:
                    outcome = _delivery_outcome(deliver_one(comment))
                except Exception as exc:
                    outcome = DeliveryOutcome("unknown", reason=f"adapter failed: {type(exc).__name__}")
                replace_entry(entry, state=outcome.status, receipt=outcome.receipt,
                              reason=outcome.reason or entry.reason)
                paused = outcome.status not in _DELIVERED_STATES
            batch = tuple(attempted)
        else:
            try:
                outcome = _delivery_outcome(adapter.deliver(batch))
            except Exception as exc:
                outcome = DeliveryOutcome("unknown", reason=f"adapter failed: {type(exc).__name__}")
            batch_keys = {_entry_for(state, c, "pending").key for c in batch}
            for entry in list(journal):
                if entry.state == "pending" and entry.key in batch_keys:
                    replace_entry(entry, state=outcome.status, receipt=outcome.receipt,
                                  reason=outcome.reason or entry.reason)
    receipts = {(e.logical_id, e.digest): e.receipt for e in journal
                if e.state in _DELIVERED_STATES}
    for entry in list(journal):
        if entry.state == "duplicate":
            receipt = receipts.get((entry.logical_id, entry.digest))
            if receipt is not None:
                replace_entry(entry, receipt=receipt)
    working = replace(working, journal=tuple(journal))
    frontier_segment, frontier_id = _advance_frontier(working, read.segments)
    final = replace(working, frontier_segment=frontier_segment,
                    frontier_comment_id=frontier_id)
    if persist is not None:
        persist(final)
    pending = tuple(e for e in final.journal if e.state in _UNRESOLVED_STATES)
    conflicts = tuple(e for e in final.journal if e.state == "conflict")
    if pending and next_mover is None:
        next_mover = ("manager/manual receiver must reconcile the pending journal "
                      "entries before this recipient is signalled again")
    return WatchResult(final, read, batch, outcome, pending, conflicts, next_mover)


def watch_board_binding(reader: ConditionalBoardReader, store, binding,
                        initial: BoardDeliveryState, *, capture: bool = False,
                        extra_types=None, actionable_types=None,
                        informational_types=None, trusted_authors=None,
                        receipt_policy: BoardReceiptPolicy | None = None) -> WatchResult:
    """Poll an exact binding through the production OMP controller adapter.

    BindingStore's host journal is the ONLY delivery ledger. The controller
    owns claim-before-prompt, native receipts and reconciliation. The adjacent
    ``board_watches`` records contain observation cursors, classifications and
    original bytes, never pending/accepted states or delivery receipts. The
    returned BoardDeliveryState is a projection of those observations and the
    host journal, not another persisted delivery journal.

    Callers supply the expected generation/session/run/actor; none is inferred
    from a newer binding. The watch guard serializes observations. The host
    lifecycle lock is held only for local transactions, NEVER across an RPC
    to the supervisor, which takes that same lock itself.
    """
    import fcntl
    from ...hosts import BindingStore, get_adapter

    receipt_policy = receipt_policy_for_read(receipt_policy)
    _validate_delivery_state(initial)
    if not isinstance(store, BindingStore):
        raise BoardReadError("board watch requires the existing BindingStore")
    if (binding.adapter_id != "omp-controller" or not binding.binding_id
            or type(binding.generation) is not int or binding.generation < 1
            or not binding.session or not binding.run or not binding.actor
            or (binding.run, binding.actor, binding.session, binding.generation) !=
            (initial.run, initial.recipient_role, initial.recipient_session,
             initial.binding_generation)):
        raise BoardReadError("board watch requires the exact controller binding, generation, run, actor and session")
    if initial.journal or dict(initial.scan) != dict(initial.watermark):
        raise BoardReadError("initial board watch state may supply only a pre-launch watermark")

    identity_fields = ("binding_id", "adapter_id", "generation", "run", "actor",
                       "session", "native_id", "native_url", "governing_owner")
    board_fields = ("repository", "root_issue", "logical_board", "run",
                    "recipient_role", "recipient_session", "binding_generation")

    def exact_binding():
        current = store.get_binding(binding.binding_id)
        if (current is None or any(getattr(current, k) != getattr(binding, k)
                                  for k in identity_fields[:6])
                or any(getattr(binding, k) and getattr(binding, k) != getattr(current, k)
                       for k in identity_fields[6:])):
            raise BoardReadError("wrong or stale exact controller binding/generation/session")
        if (not BindingStore._verified(current.to_dict())
                or BindingStore._unresolved(current.to_dict())):
            raise BoardReadError("board watch requires verified, unretired controller custody")
        return current

    # Snapshot all native identity fields once; later checks may only confirm
    # them, never substitute a current target for the caller's expected one.
    binding = exact_binding()
    identity = {k: getattr(binding, k) for k in identity_fields}
    key = json.dumps([binding.binding_id, binding.generation], separators=(",", ":"))
    guard = store.state_dir / ("board-watch-" + hashlib.sha256(key.encode()).hexdigest() + ".lock")
    with guard.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise BoardReadError("board watch is already running for this exact binding") from exc

        with store.lifecycle_lock():
            exact_binding()
            saved, deliveries = store.transact(lambda d: (
                d.get("board_watches", {}).get(key),
                {e["message_id"]: e for e in d["journal"].values()
                 if e.get("binding_id") == binding.binding_id
                 and e.get("generation") == binding.generation}), save=False)
        if saved is not None:
            if (not isinstance(saved, dict) or saved.get("version") != 1
                    or saved.get("binding") != identity
                    or not isinstance(saved.get("board"), dict)
                    or not isinstance(saved.get("observations"), list)
                    or "journal" in saved["board"]
                    or any(saved["board"].get(k) != getattr(initial, k) for k in board_fields)):
                raise BoardReadError("board watch arguments do not match the saved binding/observations")
            if capture:
                raise BoardReadError("--capture-watermark is only for creating new watch observations")
            entries = []
            for observation in saved["observations"]:
                if (not isinstance(observation, dict) or "state" in observation
                        or "receipt" in observation):
                    raise BoardReadError("board watch observations contain a second delivery ledger")
                fields = dict(observation)
                disposition = fields.pop("disposition", None)
                if disposition not in ("eligible", "duplicate", "conflict", "filtered", "informational"):
                    raise BoardReadError("board watch observation is malformed")
                entry = JournalEntry.from_dict({**fields,
                    "state": "ready" if disposition == "eligible" else disposition})
                host = deliveries.get(entry.logical_id)
                if disposition == "eligible" and host:
                    if host.get("digest") != entry.digest or host.get("logical_payload") != entry.body:
                        entry = replace(entry, state="conflict", reason="host journal has a different logical payload")
                    else:
                        status, receipt = host.get("state"), host.get("receipt")
                        if status in _DELIVERED_STATES and (not receipt or not host.get("attempt_id")):
                            status, receipt = "unknown", None
                        if status not in _DELIVERED_STATES | {"pending", "unknown", "refused", "unsupported"}:
                            status, receipt = "unknown", None
                        entry = replace(entry, state=status, receipt=receipt, reason=host.get("reason"))
                entries.append(entry.to_dict())
            state = BoardDeliveryState.from_dict({**saved["board"], "journal": entries})
            if initial.watermark and dict(initial.watermark) != dict(state.watermark):
                raise BoardReadError("pre-launch watermark differs from the saved watch")
        else:
            state = initial
            if capture:
                marks = capture_watermark(reader, repository=state.repository,
                                          root_issue=state.root_issue, run=state.run,
                                          logical_board=state.logical_board)
                state = initial_delivery_state(
                    repository=state.repository, root_issue=state.root_issue,
                    logical_board=state.logical_board, run=state.run,
                    recipient_role=state.recipient_role, recipient_session=state.recipient_session,
                    binding_generation=state.binding_generation, watermark=marks)

        def persist(view):
            """Persist read evidence, attaching native observations to ONE journal."""
            _validate_delivery_state(view)
            board = view.to_dict()
            entries = board.pop("journal")
            with store.lifecycle_lock():
                exact_binding()

                def save(data):
                    watches = data.setdefault("board_watches", {})
                    previous = watches.get(key, {}).get("observations", [])
                    reasons = {e["key"]: e.get("reason") for e in previous}
                    observations = []
                    host_entries = {e["message_id"]: e for e in data["journal"].values()
                                    if e.get("binding_id") == binding.binding_id
                                    and e.get("generation") == binding.generation}
                    for entry in entries:
                        fact = dict(entry)
                        status = fact.pop("state")
                        fact.pop("receipt")
                        fact["disposition"] = (status if status in
                            ("duplicate", "conflict", "filtered", "informational") else "eligible")
                        # Native read reasons survive; adapter outcomes live
                        # only in the controller's journal.
                        if status != "filtered" or fact.get("attribution_key") is None:
                            fact["reason"] = reasons.get(fact["key"], fact.get("reason"))
                        observations.append(fact)
                        host = host_entries.get(fact["logical_id"])
                        if host is not None:
                            native = {"repository": view.repository, "root_issue": view.root_issue,
                                      **{k: fact[k] for k in ("segment_issue", "comment_id", "digest", "classification")}}
                            if fact.get("attribution_key") is not None:
                                native["attribution_key"] = fact["attribution_key"]
                            if native not in host.setdefault("observations", []):
                                host["observations"].append(native)
                    watches[key] = {"version": 1, "binding": identity,
                                    "board": board, "observations": observations}

                store.transact(save)

        adapter = get_adapter("omp-controller", store=store)

        class ControllerDelivery:
            """Translate watch identities; do not claim or settle host deliveries."""

            def result(self, result, logical_id, digest, body):
                status = result.status.value
                if (result.binding_id, result.message_id, result.digest) != (binding.binding_id, logical_id, digest):
                    return DeliveryOutcome("unknown", reason="controller returned another delivery identity")
                if status in _DELIVERED_STATES:
                    exact_binding()
                    entry = store.journal_get(binding.binding_id, logical_id, digest, binding.generation)
                    if (result.target != binding.native_id or not entry or not entry.get("attempt_id")
                            or entry.get("logical_payload") != body or entry.get("state") != status
                            or not result.receipt or entry.get("receipt") != result.receipt):
                        return DeliveryOutcome("unknown", reason="controller acceptance lacks its exact durable receipt")
                return _delivery_outcome(DeliveryOutcome(status, result.receipt or None, result.reason))

            def deliver_one(self, comment):
                exact_binding()
                result = adapter.deliver(binding, comment.logical_id, comment.digest, comment.body, mode="wake")
                return self.result(result, comment.logical_id, comment.digest, comment.body)

            def reconcile(self, entry):
                exact_binding()
                result = adapter.reconcile(binding, entry.logical_id, entry.digest)
                return self.result(result, entry.logical_id, entry.digest, entry.body)

        bound_state = _bound_receipt_state(reader, state, receipt_policy)
        if saved is None or bound_state != state:
            persist(bound_state)  # launch watermark and reader scope precede observation/effects
        result = watch_board(reader, bound_state, adapter=ControllerDelivery(), persist=persist,
                             extra_types=extra_types, actionable_types=actionable_types,
                             informational_types=informational_types, trusted_authors=trusted_authors,
                             receipt_policy=receipt_policy)
        if result.pending:
            result = replace(result, next_mover=(
                f"governing owner {binding.governing_owner}: reconcile binding "
                f"{binding.binding_id} generation {binding.generation} and its controller journal"))
        return result
