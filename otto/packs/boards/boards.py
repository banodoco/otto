"""Transport-independent issue vocabulary and the board message codec.

The codec is the single owner of the board grammar: the message types and
``@body-fields`` forms, the header contract, :class:`BoardMessage`,
``parse_message`` / ``format_message`` / ``post_message``, and the canonical
envelope marker and ``otto-board-continuation`` grammar that links a board's
segments. Read, watch, journal and send paths call these; none re-implements
the grammar. Parsing only describes a message: it does not authenticate a
sender, grant permission to act, deduplicate messages, or implement a mailbox
transport.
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

from ...core.board_vocabulary import (
    ACTIONABLE, INFORMATIONAL, FILTERED_WRONG_RECIPIENT, FILTERED_WRONG_RUN,
    FILTERED_MALFORMED, FILTERED_UNBOUND_SESSION, FILTERED_UNTRUSTED_AUTHOR,
    FILTERED_BROADCAST, FILTERED_UNKNOWN_TYPE, EDIT_CONFLICT, UNVERIFIED_ORIGINAL,
    LOGICAL_CONFLICT, DUPLICATE_LOGICAL, FILTERED_EDIT, _NON_AUTHORITATIVE,
)
from ...core.trusted_receipts import ReceiptUnavailableError
from .receipt_reader import BoardCommentLocation, BoardReceiptPolicy


DEFAULT_ISSUE_TYPES = MappingProxyType({
    "bug": "Something observed to be wrong.",
    "idea": "A suggested change or opportunity.",
    "question": "Something that needs an answer or a decision.",
})

DEFAULT_BOARD_TYPES = MappingProxyType({
    "STATUS": "Report progress, evidence, and the next action.",
    "REQUEST": "Ask for a bounded action or decision.",
    "DECISION": "Record a ruling by the responsible authority.",
    "DONE": "Report completion with evidence.",
    "BLOCKED": "Name an impediment, the needed decision, and independent work.",
    # One Deep Dive record, posted only to the workspace Deep Dive log.
    "DEEP": ("One Deep Dive record, posted only to the workspace Deep Dive log.\n"
             "@body-fields: window, pattern, evidence, change made, escalation"),
    # An action launched on a stall, read by ``otto pulse``. Informational.
    "INTERVENTION": ("Record an action launched on a stall, the proof expected and its deadline.\n"
                     "@body-fields: on, stall, do, expect, deadline"),
})

_ISSUE_NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_BOARD_NAME = re.compile(r"[A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)*")


def _extend_types(defaults, extra_types, pattern, label):
    result = dict(defaults)
    if extra_types is None:
        return result
    if not isinstance(extra_types, Mapping):
        raise ValueError(f"{label} types must be a mapping of names to descriptions")
    for name, description in extra_types.items():
        if not isinstance(name, str) or not pattern.fullmatch(name):
            raise ValueError(f"invalid {label} type name {name!r}")
        if name in result:
            raise ValueError(f"cannot redefine default {label} type {name!r}")
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"{label} type {name!r} needs a nonempty description")
        result[name] = description
    return result


def issue_types(extra_types: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the built-in intake types plus additive workspace declarations."""
    return _extend_types(DEFAULT_ISSUE_TYPES, extra_types, _ISSUE_NAME, "issue")


def board_types(extra_types: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the built-in message types plus additive workspace declarations."""
    result = _extend_types(DEFAULT_BOARD_TYPES, extra_types, _BOARD_NAME, "board")
    for name, declaration in result.items():
        _declared_body_form(name, declaration)
    return result


# A reserved line in the existing description string keeps the declaration
# readable by older workspace loaders. No field names or prose are built in.
_FORM_MARKER = "@body-fields"
_FIELD_NAME = re.compile(r"[a-z][a-z0-9]*(?:[-_ ][a-z0-9]+)*")


@dataclass(frozen=True)
class BodyForm:
    required_fields: tuple[str, ...]

    def render(self) -> str:
        return "\n".join(f"{name}: <value>" for name in self.required_fields)


def _declared_body_form(name: str, declaration: str) -> BodyForm | None:
    lines = declaration.splitlines()
    markers = [line for line in lines if line.lstrip().startswith(_FORM_MARKER)]
    if not markers:
        return None
    if (len(markers) != 1 or not markers[0].startswith(_FORM_MARKER + ": ")
            or lines[-1] != markers[0] or not "\n".join(lines[:-1]).strip()):
        raise ValueError(f"board type {name!r} needs one final '@body-fields: field, field' line")
    fields = tuple(field.strip() for field in markers[0].split(": ", 1)[1].split(","))
    if (any(not _FIELD_NAME.fullmatch(field) for field in fields)
            or len(fields) != len(set(fields))):
        raise ValueError(f"board type {name!r} has invalid or duplicate required body fields")
    return BodyForm(fields)


def body_form_registry(extra_types: Mapping[str, str] | None = None) -> Mapping[str, BodyForm]:
    """The declared forms, shared by writers and readers; undeclared types stay unchecked."""
    return MappingProxyType({name: form for name, declaration in board_types(extra_types).items()
                             if (form := _declared_body_form(name, declaration)) is not None})


def validate_body_form(message: "BoardMessage", *,
                       extra_types: Mapping[str, str] | None = None) -> dict[str, str] | None:
    """Check a canonical field block, followed optionally by a blank line and prose.

    Required fields must be nonempty and occur exactly once. Optional named
    fields are allowed. Notes, quotes and code after the blank line cannot
    satisfy the form. A line starting with ``@`` is a reserved marker -- the
    declared ``@body-fields`` form, or CL-2's persisted ``@line``/``@interrupt``
    witness -- and is neither a field nor an error. Values are opaque; policy
    belongs to the workspace.
    """
    form = body_form_registry(extra_types).get(message.message_type)
    if form is None:
        return None
    fields, errors, seen = {}, [], set()
    for number, line in enumerate(message.body.splitlines(), 1):
        if not line.strip():
            break
        if line.lstrip().startswith("@"):
            continue
        name, sep, value = line.partition(":")
        if not sep or not _FIELD_NAME.fullmatch(name):
            errors.append(f"line {number} (expected field: value)")
            continue
        if name in seen:
            errors.append(f"duplicate field {name!r}")
        seen.add(name)
        if not value.strip():
            errors.append(f"empty field {name!r}")
        else:
            fields[name] = value.strip()
    errors.extend(f"missing field {name!r}" for name in form.required_fields if name not in seen)
    if errors:
        raise BoardFormatError(f"{message.message_type} body mismatch: {'; '.join(errors)}"
                               f"\nRequired form:\n{form.render()}")
    return fields


# HB-2d (issue #346): GO, RESERVE and RELEASE name their task in the body
# form's `task:` field. Descriptive text there ("Transitions GO of 11:41
# UTC") cannot be matched to a lane, so a write must refuse it and name the
# bare-row-ID rule instead.
_TASK_FIELD_TYPES = frozenset({"GO", "RESERVE", "RELEASE"})
_BARE_TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9]*(?:[.-][A-Za-z0-9]+)*")
_TASK_RULE = ("task: must hold one bare row ID of an existing task row in the "
              "named project's tasks.md (for example 'HB-2d'); descriptive text "
              "belongs in the body prose")


def _refuse_task_value(message_type: str, value: str, detail: str):
    raise BoardFormatError(f"{message_type} task {value!r} {detail}: {_TASK_RULE}")


def _declared_task_value(message: "BoardMessage", extra_types) -> str | None:
    """The canonical block's task value for a task-bearing type, else None."""
    if message.message_type not in _TASK_FIELD_TYPES:
        return None
    form = body_form_registry(extra_types).get(message.message_type)
    if form is None or "task" not in form.required_fields:
        return None
    if not isinstance(message.body, str):
        return None
    for line in message.body.splitlines():
        if not line.strip():
            break
        name, sep, value = line.partition(":")
        if sep and name == "task":
            return value.strip()
    return None


def validate_task_field(message: "BoardMessage", fields: Mapping[str, str] | None,
                        known_task_ids: Iterable[str] | None) -> str | None:
    """Refuse a GO/RESERVE/RELEASE whose task is not a bare existing row ID.

    Message types without a task field are unchanged. `known_task_ids` are
    the row IDs read from the named project's tasks.md at write time; when
    none are supplied a task-bearing write cannot be verified and refuses.
    """
    if message.message_type not in _TASK_FIELD_TYPES or fields is None or "task" not in fields:
        return None
    value = fields["task"]
    if not value:
        _refuse_task_value(message.message_type, value, "is empty")
    if not _BARE_TASK_ID.fullmatch(value):
        _refuse_task_value(message.message_type, value, "is not a bare row ID")
    if known_task_ids is None:
        _refuse_task_value(message.message_type, value,
                           "cannot be verified because no existing task row IDs were supplied")
    if value not in set(known_task_ids):
        _refuse_task_value(message.message_type, value,
                           "does not name an existing task row")
    return value


def task_row_ids_from_text(text: str) -> set[str]:
    """Row IDs from the first cell of each task table row in a tasks.md text."""
    ids = set()
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = line.split("|")
        if len(cells) < 3:
            continue
        cell = cells[1].strip().lstrip("*`").strip()
        token = cell.split(maxsplit=1)[0].rstrip("*`") if cell else ""
        if token and token not in {"Task", "Unit"} and _BARE_TASK_ID.fullmatch(token):
            ids.add(token)
    return ids


def collect_task_row_ids(paths: Iterable[Path | str]) -> set[str]:
    """Existing row IDs read from the given tasks.md files at write time."""
    ids = set()
    for path in paths:
        try:
            ids.update(task_row_ids_from_text(Path(path).read_text(encoding="utf-8")))
        except OSError:
            continue
    return ids


# OTTO-IDLE-1: the optional ``activity`` header is a self-declaration on a
# STATUS message. It is a claim by the author, never evidence of liveness or
# progress; ``otto.idle_detection`` treats it as one input among three
# orthogonal axes and never lets it mask a stalled-output pattern.
ACTIVITY_ACTIVE = "active"
ACTIVITY_WAITING = "waiting"
ACTIVITY_IDLE = "idle"
ACTIVITY_VALUES = (ACTIVITY_ACTIVE, ACTIVITY_WAITING, ACTIVITY_IDLE)
ACTIVITY_MESSAGE_TYPE = "STATUS"


# OTTO-WR-4: two optional headers carry the escalation vocabulary. A
# ``TOOL-FAULT`` names its own dedup key (``sha256(host + error_signature)``)
# so a repeated machinery fault posts once; a ``DECISION`` may declare the
# checkable outcome it expects (``expect:``) so the next sweep can verify a
# 1-tick ``ACK``/``NACK``. Both are routing labels, never proof or authority.
FAULT_MESSAGE_TYPE = "TOOL-FAULT"
FAULT_KEY_FIELD = "fault_key"
EXPECT_MESSAGE_TYPE = "DECISION"
EXPECT_MESSAGE_TYPES = ("DECISION", "RULING")
EXPECT_FIELD = "expect"
_FAULT_KEY_HEX = re.compile(r"[0-9a-f]{64}")


def fault_key(host: str, error_signature: str) -> str:
    """The stable dedup key for one machinery fault: ``sha256(host + error_signature)``."""
    if not isinstance(host, str) or not isinstance(error_signature, str):
        raise BoardFormatError("a fault key requires a host and an error signature")
    return hashlib.sha256((host + error_signature).encode("utf-8")).hexdigest()


# One header layout for both serialization and parsing. The session fields
# retain the routing information used by existing multi-session mailboxes.
#
# ``generation`` and ``seen_through`` are optional envelope headers the Hub's
# ``renderEnvelope`` writes: the coordination generation the envelope was
# composed at and the watermark it had read through. They are routing labels a
# reader may use and never proof or authority, so Otto parses and re-emits an
# envelope it did not compose rather than refusing the fields (HC-4a-R v2
# wire-format blocker 1).
_HEADER = (
    ("run", "run"),
    ("message_id", "message_id"),
    ("from", "from_role"),
    ("from_session", "from_session"),
    ("to", "to_role"),
    ("to_session", "to_session"),
    ("type", "message_type"),
    ("reply_to", "reply_to"),
    ("activity", "activity"),
    ("fault_key", FAULT_KEY_FIELD),
    ("expect", EXPECT_FIELD),
    ("generation", "generation"),
    ("seen_through", "seen_through"),
)
_OPTIONAL = frozenset({"from_session", "to_session", "activity",
                       FAULT_KEY_FIELD, EXPECT_FIELD,
                       "generation", "seen_through"})
REQUIRED_HEADER_FIELDS = tuple(key for key, _ in _HEADER if key not in _OPTIONAL)
_HEADER_FIELD_NAMES = frozenset(key for key, _ in _HEADER)
#: ``generation`` and ``seen_through`` are the Hub envelope's coordination
#: coordinate and read watermark: both are canonical decimals -- ``0`` or
#: ``[1-9][0-9]*``, never a leading zero -- on the same rule as
#: ``otto/coordination.py``. Absent means unknown; ``0`` means never claimed.
_CANONICAL_DECIMAL = re.compile(r"0|[1-9][0-9]*")


class BoardFormatError(ValueError):
    """A malformed or unrecognized board message."""


@dataclass(frozen=True)
class BoardMessage:
    run: str
    message_id: str
    from_role: str
    to_role: str
    message_type: str
    reply_to: str | None
    body: str
    from_session: str | None = None
    to_session: str | None = None
    activity: str | None = None
    fault_key: str | None = None
    expect: str | None = None
    generation: str | None = None
    seen_through: str | None = None


def _validate_header_value(key, value):
    if (not isinstance(value, str) or not value or value != value.strip()
            or not value.isprintable()):
        raise BoardFormatError(f"invalid board header field {key!r}: expected a nonempty single line")


def _validate_header(header, extra_types):
    for key in REQUIRED_HEADER_FIELDS:
        if key not in header:
            raise BoardFormatError(f"missing board header field {key!r}")
    if ("from_session" in header) != ("to_session" in header):
        missing = "to_session" if "from_session" in header else "from_session"
        raise BoardFormatError(f"missing board header field {missing!r} for session routing")
    for key, value in header.items():
        _validate_header_value(key, value)
    if header["type"] not in board_types(extra_types):
        raise BoardFormatError(f"unknown board message type {header['type']!r}")
    activity = header.get("activity")
    if activity is not None:
        if header["type"] != ACTIVITY_MESSAGE_TYPE:
            raise BoardFormatError(
                f"activity {activity!r} is only valid on a {ACTIVITY_MESSAGE_TYPE} message")
        if activity not in ACTIVITY_VALUES:
            raise BoardFormatError(
                f"unknown activity {activity!r}: expected one of "
                + ", ".join(ACTIVITY_VALUES))
    fault = header.get(FAULT_KEY_FIELD)
    if fault is not None:
        if header["type"] != FAULT_MESSAGE_TYPE:
            raise BoardFormatError(
                f"{FAULT_KEY_FIELD} is only valid on a {FAULT_MESSAGE_TYPE} message")
        if not _FAULT_KEY_HEX.fullmatch(fault):
            raise BoardFormatError(
                f"invalid board header field {FAULT_KEY_FIELD!r}: "
                "expected a sha256 hex digest")
    if EXPECT_FIELD in header and header["type"] not in EXPECT_MESSAGE_TYPES:
        raise BoardFormatError(
            f"{EXPECT_FIELD} is only valid on a {' or '.join(EXPECT_MESSAGE_TYPES)} message")
    generation = header.get("generation")
    if generation is not None and not _CANONICAL_DECIMAL.fullmatch(generation):
        raise BoardFormatError(
            "invalid board header field 'generation': expected a canonical nonnegative integer")
    seen_through = header.get("seen_through")
    if seen_through is not None and not _CANONICAL_DECIMAL.fullmatch(seen_through):
        raise BoardFormatError(
            "invalid board header field 'seen_through': expected a canonical nonnegative integer")


def parse_message(text: str, *, extra_types: Mapping[str, str] | None = None) -> BoardMessage:
    """Parse one header/body message; report malformed headers and unknown types.

    IDs and roles are opaque routing labels, not proof of identity. The body
    is returned unchanged and is never interpreted as an instruction or header.
    """
    if not isinstance(text, str):
        raise BoardFormatError("board message must be text")
    separator = re.search(r"\r?\n\r?\n", text)
    if separator is None:
        raise BoardFormatError("missing blank line after board header")
    header, body = {}, text[separator.end():]
    attributes = dict(_HEADER)
    for line in re.split(r"\r?\n", text[:separator.start()]):
        key, colon, value = line.partition(":")
        if not colon:
            raise BoardFormatError(f"malformed board header line {line!r}")
        if key not in attributes:
            raise BoardFormatError(f"unknown board header field {key!r}")
        if key in header:
            raise BoardFormatError(f"duplicate board header field {key!r}")
        header[key] = value.strip(" ")
    _validate_header(header, extra_types)
    values = {attributes[key]: value for key, value in header.items()}
    if values["reply_to"] == "none":
        values["reply_to"] = None
    return BoardMessage(**values, body=body)


def format_message(message: BoardMessage, *, extra_types: Mapping[str, str] | None = None) -> str:
    """Serialize the canonical header, validating the same contract as the parser."""
    header = {}
    for key, attribute in _HEADER:
        value = getattr(message, attribute)
        if key in _OPTIONAL and value is None:
            continue
        if key == "reply_to":
            if value == "none":
                raise BoardFormatError("reply_to 'none' is reserved; use None")
            if value is None:
                value = "none"
        header[key] = value
    _validate_header(header, extra_types)
    if not isinstance(message.body, str):
        raise BoardFormatError("board message body must be text")
    # HB-2d: a present task value on GO/RESERVE/RELEASE must at least be a
    # bare row ID; existence against the named project is checked on post.
    task_value = _declared_task_value(message, extra_types)
    if task_value is not None:
        if not task_value:
            _refuse_task_value(message.message_type, task_value, "is empty")
        if not _BARE_TASK_ID.fullmatch(task_value):
            _refuse_task_value(message.message_type, task_value, "is not a bare row ID")
    return "\n".join(f"{key}: {value}" for key, value in header.items()) + "\n\n" + message.body


# --- Board codec: canonical markers and the continuation/segment grammar ---
# One owner for the wire grammar a board message carries beyond its header:
# the ``message_id`` envelope marker, the reserved successor marker, and the
# ``otto-board-continuation`` line linking one board's segments. The write
# path (``post_message``) and every read/watch/journal/send caller import
# these rather than re-deriving the strings or re-parsing the line.

MESSAGE_ID_MARKER = "message_id: "
SUCCESSOR_MARKER_PREFIX = "otto-board-successor: "

_CONTINUATION = re.compile(
    r"^otto-board-continuation:[ \t]+(successor|predecessor)=(\S+)[ \t]+"
    r"board=(\S+)[ \t]+run=(\S+)[ \t]*$", re.MULTILINE)
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")


def message_marker(message: "BoardMessage | str") -> str:
    """The canonical envelope marker naming one message's stable id.

    ``message`` is a :class:`BoardMessage` or the bare id; the one marker
    grammar is ``message_id: <id>``.
    """
    message_id = message.message_id if isinstance(message, BoardMessage) else message
    _validate_header_value("message id", message_id)
    return MESSAGE_ID_MARKER + message_id


def is_successor_marker(marker) -> bool:
    """Whether ``marker`` is the reserved continuation (successor) marker."""
    return isinstance(marker, str) and marker.startswith(SUCCESSOR_MARKER_PREFIX)


def segment_key(repository: str, issue: int) -> str:
    """The stable ``owner/name#issue`` key naming one board segment."""
    return f"{repository}#{issue}"


def successor_marker(repository: str, issue: int) -> str:
    """One reserved marker per predecessor, even for a conflicting caller."""
    return SUCCESSOR_MARKER_PREFIX + segment_key(repository, issue)


def continuation_line(field: str, *, key: str, board: str, run: str) -> str:
    """Render one continuation marker line; :func:`continuation_link` parses it."""
    if field not in ("successor", "predecessor"):
        raise ValueError("continuation field must be successor or predecessor")
    return f"otto-board-continuation: {field}={key} board={board} run={run}"


def continuation_link(body, field: str):
    """Parse one exact successor/predecessor marker line, or None."""
    if not isinstance(body, str):
        return None
    found = None
    for line in body.splitlines():
        if not line.startswith("otto-board-continuation:"):
            continue
        match = _CONTINUATION.fullmatch(line)
        if match is None:
            raise BoardReadError("board issue carries a malformed continuation marker")
        if match.group(1) != field:
            continue
        if found is not None:
            raise BoardReadError("board issue carries duplicate continuation markers")
        target = match.group(2)
        repo, sep, number = target.partition("#")
        if (not sep or not _REPOSITORY.fullmatch(repo) or not number.isdigit()
                or int(number) < 1):
            raise BoardReadError(f"unverifiable continuation target {target!r}")
        found = {"repository": repo, "issue": int(number),
                 "board": match.group(3), "run": match.group(4)}
    return found


# --- Write transport ------------------------------------------------------

def repair_board_root_run(repo: str, root: int, *, run: str | None = None,
                          dry_run: bool = False) -> dict:
    """Check or repair a root binding through the same writer as board posts."""
    from ...effects import repair_board_root_run as repair

    return repair(repo, root, run=run, dry_run=dry_run)


def reset_board_reserved(operation_id: str, attempt_id: str, *, evidence: str,
                         dry_run: bool = False) -> dict:
    """Explicitly clear one orphaned pre-attempt `reserved` row in the send store."""
    from ...effects import reset_board_reserved as reset

    return reset(operation_id, attempt_id, evidence=evidence, dry_run=dry_run)


def post_message(repository: str, issue: int, message: BoardMessage, *,
                 run: str, actor: str, actor_session: str,
                 extra_types: Mapping[str, str] | None = None,
                 reconcile: bool = False, logical_board: str | None = None,
                 task_row_ids: Iterable[str] | None = None):
    """Prepare a checked logical board comment with a stable message ID.

    The caller supplies its authorized exact board/run and actor binding;
    the envelope does not itself confer that authority. GitHub account and
    shared operation-store custody are checked by the board effect. No read
    or watch operation imports the write/transition implementation.
    """
    from ...effects import logical_board_comment

    _validate_header_value("expected run", run)
    _validate_header_value("expected actor", actor)
    _validate_header_value("expected actor session", actor_session)
    body = format_message(message, extra_types=extra_types)
    fields = validate_body_form(message, extra_types=extra_types)
    validate_task_field(message, fields, task_row_ids)
    if message.run != run:
        raise BoardFormatError("board post run must match the authorized run")
    if message.from_role != actor or message.from_session != actor_session:
        raise BoardFormatError("board post from/from_session must match the authorized actor binding")
    # The canonical envelope already contains this exact marker line.
    return logical_board_comment(repository, issue, body, message_marker(message),
                                 run=run, logical_board=logical_board, reconcile=reconcile)



# --- Read/watch transport -------------------------------------------------
# HB-2a (evidence/hb-1.md sections 5.2 and 5.4). Read is read-only transport:
# it returns classified comments and a proposed scan position, and never
# acknowledges delivery or mutates an accepted cursor. Watch combines the
# same reader with a durable per-recipient journal and a caller-supplied
# adapter seam; no host adapter ships here (HB-3 owns that).

COMMENTS_CAP = 2500
_INFORMATIONAL_TYPES = frozenset({"STATUS", "ACK", "INTERVENTION"})
# OTTO-WR-4: a NACK rejects a DECISION and is wake-worthy; an ACK only
# acknowledges receipt and is not.
_DEFAULT_ACTIONABLE_TYPES = frozenset({"REQUEST", "DECISION", "DONE", "BLOCKED", "NACK"})
_PAGE_SIZE = 100
MAX_SEGMENTS = 100


# --- Opus 5.5 invariant 2: recipient liveness, post-time drift, interrupt gate ---
# A post is always delivered; these seams decide only whether the *same* act may
# also wake the recipient, and refuse a speculative wake when the reader could
# not reach the recipient's controller. Pure over their inputs: no store, no
# timer, no network. A relay or the `otto board post` verb supplies the live
# observation and acts on the returned reason.

#: The one state meaning the controller was unreachable when the state was read.
UNKNOWN = "UNKNOWN"
#: The states in which a recipient is live and may be woken.
LIVE_STATES = frozenset({"running", "active"})
#: Types that already wake their recipient by design, so `--interrupt` is a
#: no-op. This is the **sole** authoritative home of the interrupt vocabulary
#: (reliability architecture §6.1/§7 Phase 3): ``correspondence`` and
#: ``comms_inbox`` import it rather than re-declaring a drifting subset, and it
#: is exported verbatim to the relay. A tuple, in this declared order, so the
#: exported vocabulary is deterministic (a frozenset's iteration order is not).
INTERRUPT_TYPES = ("DECISION", "REQUEST", "RULING", "ANSWER", "BLOCKED",
                   "TOOL-FAULT", "NACK")
#: The default promotion window and cap: at most this many `--interrupt` promotions
#: per recipient per window, so a promoted post can never become an off-cron loop.
INTERRUPT_WINDOW_SECONDS = 3600.0
INTERRUPT_CAP = 3


def _age(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{int(seconds)}s"
    if seconds < 3600:
        return f"{int(seconds // 60)}m"
    return f"{int(seconds // 3600)}h"


@dataclass(frozen=True)
class RecipientState:
    """A recipient's live wake state, with the age of an ``UNKNOWN`` observation.

    ``UNKNOWN`` means the controller was unreachable when the state was read, not
    that the recipient is stopped: a post is always delivered, and the recipient
    still sees it on its next natural turn.
    """

    state: str
    age_seconds: float | None = None
    detail: str = ""

    @property
    def label(self) -> str:
        if self.state == UNKNOWN and self.age_seconds is not None:
            return f"{UNKNOWN} @{_age(self.age_seconds)}"
        return self.state

    @property
    def live(self) -> bool:
        return self.state.lower() in LIVE_STATES


def recipient_state(state: str | None, *, age_seconds: float | None = None,
                    detail: str = "") -> RecipientState:
    """Normalize a read recipient state; a missing one is ``UNKNOWN``, never live."""
    if not isinstance(state, str) or not state.strip():
        return RecipientState(UNKNOWN, age_seconds, detail)
    return RecipientState(state.strip(), age_seconds, detail)


def wake_decision(recipient: RecipientState) -> tuple[bool, str]:
    """Whether a delivered post may also wake its recipient, with the reason.

    ``UNKNOWN`` (controller unreachable) posts normally and NEVER speculatively
    wakes or boots: a speculative boot could double-run a live job. The reason
    is one line, so a caller can print it verbatim as the explicit warning.
    """
    if recipient.state == UNKNOWN:
        return False, (f"recipient state {recipient.label}: post delivered, "
                       "no speculative wake")
    if recipient.live:
        return True, f"recipient state {recipient.label} is live"
    return False, f"recipient state {recipient.label} is not wakeable"


def drift_warning(snapshot: RecipientState, live: RecipientState) -> str | None:
    """Warn when the live state at post time drifted from the Turn-1 snapshot.

    ``None`` when the two agree, or when the snapshot was already ``UNKNOWN`` (a
    snapshot that never saw a live state cannot drift); otherwise a one-line
    warning naming both, so a post is never silently sent on a stale view.
    """
    if snapshot.state == live.state or snapshot.state == UNKNOWN:
        return None
    return (f"recipient state drifted since the Turn-1 brief: was {snapshot.label}, "
            f"now {live.label}")


def interrupt_gate(message_type: str, *, interrupt: bool, reason: str | None,
                   recent: int = 0, window_seconds: float = INTERRUPT_WINDOW_SECONDS,
                   cap: int = INTERRUPT_CAP) -> str | None:
    """The refusal for an ``--interrupt`` promotion, or ``None`` when allowed.

    ``--interrupt`` promotes a non-interrupt type (``STATUS``, ``ACK``) so it
    wakes its recipient, but only with a nonempty ``--reason`` and within the
    rate cap: at most ``cap`` promotions per ``window_seconds`` per recipient.
    A type that already interrupts is unchanged whatever the flags say.
    """
    if not interrupt or message_type in INTERRUPT_TYPES:
        return None
    if not isinstance(reason, str) or not reason.strip():
        return ("--interrupt of a non-interrupt type needs --reason: a promoted "
                f"{message_type} must say why it wakes its recipient")
    if recent >= cap:
        return (f"--interrupt rate cap reached ({recent}/{cap} in "
                f"{int(window_seconds // 60)}m): a promoted {message_type} waits "
                "for the recipient's next turn")
    return None


class BoardReadError(ValueError):
    """A board observation is incomplete or unverifiable; never an empty board."""


@dataclass(frozen=True)
class FetchResult:
    status: int
    etag: str | None
    payload: object = None


Transport = Callable[[str, "str | None"], FetchResult]


def _gh_transport(endpoint: str, etag: str | None) -> FetchResult:
    """One authenticated conditional GET through the `gh` CLI.

    This scoped path exists because the endpoint-only cache in `otto/gh.py`
    (absent on this base, and not scoped to a credential context where it
    exists) cannot provide the isolation section 5.4 requires; HB-2a supplies
    the scoped wrapper here rather than importing that cache. `gh` exits 1
    on a 304, so the status line, not the exit code, decides.
    """
    command = ["gh", "api", "--hostname", "github.com", "--include",
               "-H", "Accept: application/vnd.github+json"]
    if etag:
        command += ["-H", f"If-None-Match: {etag}"]
    command.append(endpoint)
    try:
        result = subprocess.run(command, capture_output=True, encoding="utf-8",
                                timeout=60, check=False)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        raise BoardReadError(f"gh api GET {endpoint} could not complete") from exc
    parts = re.split(r"\r?\n\r?\n", result.stdout or "", maxsplit=1)
    head, body = parts[0], parts[1] if len(parts) > 1 else ""
    lines = head.splitlines()
    match = re.match(r"HTTP/\S+\s+(\d{3})", lines[0]) if lines else None
    status = int(match.group(1)) if match else None
    response_etag = None
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if sep and name.strip().lower() == "etag":
            response_etag = value.strip()
    if status == 304:
        return FetchResult(304, response_etag or etag, None)
    if status != 200 or result.returncode:
        raise BoardReadError(f"gh api GET {endpoint} failed (exit {result.returncode or 1})")
    try:
        return FetchResult(200, response_etag, json.loads(body))
    except ValueError as exc:
        raise BoardReadError(f"gh api GET {endpoint} returned invalid JSON") from exc


def _raw_token() -> str:
    """The raw GitHub token this host holds, or "".

    A raw ``GH_TOKEN``/``GITHUB_TOKEN`` wins; else the ``gh`` CLI's own stored
    login is asked for. A GitHub App broker host holds no raw token and refuses
    ``gh auth token`` (exit 4) by design, so an empty answer here is not yet a
    missing credential: `_gh_cli_scope` asks the CLI itself, read-only.
    """
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if token:
        return token
    try:
        result = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                                capture_output=True,
                                encoding="utf-8", timeout=15, check=False)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return ""
    return (result.stdout or "").strip() if result.returncode == 0 else ""


def _gh_cli_scope(*, repository: str | None = None,
                  cwd: Path | str | None = None) -> str | None:
    """A cache scope for a host whose own ``gh`` CLI is the credential, or None.

    The read transport is already a read-only ``gh api`` GET, so a host whose
    ``gh`` answers one authenticated GET can read a board even when it holds no
    raw token and refuses ``gh auth token`` — exactly a GitHub App broker host,
    whose installed wrapper mints a short-lived installation token per call.

    The probe is one strict GET of an endpoint only an authenticated
    installation may read, so a missing ``gh``, the broker's refusal (exit 4),
    any other non-zero exit or unparseable output all leave the context
    unresolved and a genuinely unauthenticated host still fails closed. When
    ``cwd`` is an existing directory (such as a workspace checkout passed via
    ``--root``), the probe runs there so a repository-scoped broker wrapper can
    resolve ``origin`` even when the caller's own cwd is outside a git tree;
    if that still fails and a valid ``owner/name`` ``repository`` is known,
    one broker-scoped ``gh -R <repository> api`` retry of the same endpoint is
    attempted (which an unauthenticated ``gh`` still refuses). The scope is a
    stable label, never a token: one host holds one installation credential,
    and the cache key already names the exact endpoint, so there is nothing
    else to keep apart.
    """
    run_kwargs = {}
    if cwd is not None:
        cwd_path = Path(cwd)
        if cwd_path.is_dir():
            run_kwargs["cwd"] = str(cwd_path)

    def _probe(command: list[str]) -> str | None:
        try:
            result = subprocess.run(command, capture_output=True,
                                    encoding="utf-8", timeout=45, check=False,
                                    **run_kwargs)
        except (OSError, UnicodeError, subprocess.TimeoutExpired):
            return None
        if result.returncode:
            return None
        try:
            payload = json.loads(result.stdout or "")
        except ValueError:
            return None
        if not isinstance(payload, dict):
            return None
        return "ctx-gh-cli"

    scope = _probe(["gh", "api", "--hostname", "github.com",
                    "/installation/repositories"])
    if scope is not None:
        return scope
    if isinstance(repository, str) and _REPOSITORY.fullmatch(repository):
        return _probe(["gh", "-R", repository, "api", "--hostname", "github.com",
                       "/installation/repositories"])
    return None


def board_credential_scope(*, repository: str | None = None,
                           cwd: Path | str | None = None) -> str:
    """Fingerprint of the credential context, used only to scope the cache.

    The token itself is never stored or printed. A changed account gets a
    different scope, so a previous account's cached body is never reused. With
    no raw token held, the host's own read-only ``gh`` CLI supplies the context
    (`_gh_cli_scope`); when neither exists this refuses rather than risk
    sharing a cache scope with whatever account wrote the cached body.
    """
    token = _raw_token()
    if not token:
        scope = _gh_cli_scope(repository=repository, cwd=cwd)
        if scope is None:
            raise BoardReadError("cannot establish the GitHub credential context for board reads")
        return scope
    return "ctx-" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


class ConditionalBoardReader:
    """Scoped conditional-GET reader: a per-invocation memo plus a scoped cache.

    Each exact endpoint/page is cached under `(scope, endpoint)`. A 304 is
    usable only with a valid matching cached body. Within one command each
    endpoint is requested once. Failure is visible, never an empty board.
    An optional `coordinator` (see otto/shared_reads.py) coalesces equal reads
    across readers and orders them against invalidations. When one is present
    it *is* the shared memo: the reader keeps no separate copy, so a signed
    invalidation or a sweep from any reader sharing it is observed by every
    one of them. Without one, each reader keeps only its own memo and cache.
    """

    def __init__(self, transport: Transport, *, scope: str,
                 cache_dir: Path | None = None, coordinator=None):
        if not isinstance(scope, str) or not scope:
            raise BoardReadError("board reader needs a nonempty credential scope")
        self._transport = transport
        self.scope = scope
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._coordinator = coordinator
        self._memo: dict[str, object] = {}
        self._stats = {"requests": 0, "cache_hits": 0, "cache_misses": 0}

    @property
    def stats(self) -> dict[str, int]:
        return dict(self._stats)

    @property
    def coordinator(self):
        """The shared read coordinator in front of this reader, or None."""
        return self._coordinator

    def _cache_path(self, endpoint: str) -> Path:
        key = hashlib.sha256(
            f"github.com/vnd.github+json\0{self.scope}\0{endpoint}".encode("utf-8")
        ).hexdigest()
        return self.cache_dir / (key + ".json")  # type: ignore[operator]

    def _load_cached(self, endpoint: str):
        if self.cache_dir is None:
            return None
        try:
            entry = json.loads(self._cache_path(endpoint).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if (not isinstance(entry, dict) or entry.get("scope") != self.scope
                or entry.get("endpoint") != endpoint
                or not isinstance(entry.get("etag"), str) or not entry["etag"]
                or "body" not in entry):
            return None
        return entry

    def _store_cached(self, endpoint: str, etag: str, body) -> None:
        if self.cache_dir is None:
            return
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=self.cache_dir, prefix=".tmp-",
                                                 suffix=".json")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as stream:
                    json.dump({"scope": self.scope, "endpoint": endpoint,
                               "etag": etag, "body": body}, stream)
                os.replace(temporary, self._cache_path(endpoint))
            except BaseException:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
                raise
        except OSError:
            return  # An unwritable cache only costs the next request.

    def invalidate_endpoint(self, endpoint: str) -> int:
        """Revalidate this exact request on the next read, never reuse it.

        With a coordinator this is the signed-event path: the read the event
        names is refetched instead of served. Without one, the scoped ETag
        cache still revalidates the body conditionally.
        """
        self._memo.pop(endpoint, None)
        if self._coordinator is None:
            return 0
        return self._coordinator.invalidate(self.scope, endpoint)

    def forget_observed(self) -> None:
        """End this command's memo so the next read is a fresh observation.

        A long-lived reader serving repeated polls (see otto/shared_reads.py)
        must not let one poll's memoized page hide a later change. The scoped
        ETag cache still revalidates conditionally, so the fresh observation
        costs one conditional GET per page rather than a body download. With a
        coordinator there is no reader-local memo to end; freshness is driven
        entirely by that reader's invalidation and sweep (see ``get_json``).
        """
        self._memo.clear()

    def get_json(self, endpoint: str):
        """GET one exact endpoint as parsed JSON, memoized for this reader.

        A coordinator, when configured, performs one upstream fetch for all
        simultaneous equal requests and rejects a response superseded by an
        invalidation. It is also the *only* memo the reader keeps: routing
        every read through it (rather than a reader-local copy) is what lets a
        signed invalidation or a sweep from one reader reach every sibling
        reader that shares the coordinator, instead of each serving a page
        another reader had already superseded.
        """
        if self._coordinator is not None:
            return self._coordinator.read(
                self.scope, endpoint, lambda _generation: self._fetch(endpoint))
        if endpoint in self._memo:
            return self._memo[endpoint]
        payload = self._fetch(endpoint)
        self._memo[endpoint] = payload
        return payload

    def _fetch(self, endpoint: str):
        """One conditional GET, revalidated against this scope's cached body."""
        cached = self._load_cached(endpoint)
        etag = cached["etag"] if cached else None
        self._stats["requests"] += 1
        result = self._transport(endpoint, etag)
        if result.status == 304:
            # If-None-Match uses weak comparison: ignore only the W/ prefix,
            # preserving the opaque validator and the original request header.
            if cached is None or (result.etag is not None
                    and result.etag.removeprefix("W/") != cached["etag"].removeprefix("W/")):
                raise BoardReadError(
                    f"board GET {endpoint} returned 304 without a matching cached body")
            self._stats["cache_hits"] += 1
            payload = cached["body"]
        elif result.status == 200:
            self._stats["cache_misses"] += 1
            payload = result.payload
            if result.etag:
                self._store_cached(endpoint, result.etag, payload)
        else:
            raise BoardReadError(f"board GET {endpoint} failed ({result.status})")
        return payload

    def get_issue(self, repository: str, number: int) -> dict:
        payload = self.get_json(f"/repos/{repository}/issues/{number}")
        repo_url = payload.get("repository_url") if isinstance(payload, dict) else None
        if (not isinstance(payload, dict) or type(payload.get("number")) is not int
                or payload["number"] != number
                or ("repository_url" in payload and (
                    not isinstance(repo_url, str)
                    or repo_url.lower() != f"https://api.github.com/repos/{repository}".lower()))):
            raise BoardReadError(f"board issue {repository}#{number} returned a malformed issue")
        return payload

    def get_repository_id(self, repository: str) -> int:
        payload = self.get_json(f"/repos/{repository}")
        if (not isinstance(payload, dict) or type(payload.get("id")) is not int
                or payload["id"] < 1 or not isinstance(payload.get("full_name"), str)
                or payload["full_name"].casefold() != repository.casefold()):
            raise BoardReadError(f"board repository {repository} returned a malformed identity")
        return payload["id"]

    def get_comments_page(self, repository: str, number: int, page: int) -> list:
        endpoint = (f"/repos/{repository}/issues/{number}/comments"
                    f"?per_page={_PAGE_SIZE}&page={page}")
        payload = self.get_json(endpoint)
        if not isinstance(payload, list) or len(payload) > _PAGE_SIZE:
            raise BoardReadError(f"board comments page {endpoint} is malformed")
        return payload


def default_board_reader(cache_dir: Path | None = None, scope: str | None = None,
                         coordinator=None, *, repository: str | None = None,
                         cwd: Path | str | None = None) -> ConditionalBoardReader:
    """The `gh`-backed reader, scoped to the current credential context.

    Pass a `coordinator` (otto/shared_reads.py) to share and order these
    reads across sessions on one account.
    """
    if cache_dir is None and os.environ.get("OTTO_BOARD_CACHE", "1") != "0":
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(
            os.path.expanduser("~"), ".cache")
        cache_dir = Path(base) / "otto" / "board-read"
    elif cache_dir is None and os.environ.get("OTTO_BOARD_CACHE") == "0":
        cache_dir = None
    resolved_scope = scope or board_credential_scope(repository=repository, cwd=cwd)
    return ConditionalBoardReader(_gh_transport, scope=resolved_scope,
                                  cache_dir=cache_dir, coordinator=coordinator)


@dataclass(frozen=True)
class ClassifiedComment:
    comment_id: int
    segment_issue: int
    author: str | None
    url: str | None
    classification: str
    reason: str
    digest: str
    body: str
    message: BoardMessage | None = None
    provenance: "OriginalProvenance | None" = None
    attribution_key: str | None = None

    @property
    def logical_id(self) -> str | None:
        return self.message.message_id if self.message else None


@dataclass(frozen=True)
class OriginalProvenance:
    """Provider observation, not an authorization or delivery receipt.

    GitHub REST comments report creation and last update. Only a valid
    equal pair establishes an unedited provider observation. Missing or
    contradictory evidence never establishes an original.
    """
    status: str
    repository: str
    segment_issue: int
    comment_id: int
    author: str | None
    digest: str
    created_at: str | None
    updated_at: str | None
    reason: str

    def to_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def _provider_time(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", value):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _original_provenance(repository, segment, comment_id, author, digest, created, updated):
    first, last = _provider_time(created), _provider_time(updated)
    if first is None or last is None or last < first or not author:
        status, reason = "unverified", "missing or invalid original-comment metadata"
    elif last > first:
        status, reason = "edited", "GitHub updated_at is later than created_at"
    else:
        status, reason = "verified_original", "GitHub created_at equals updated_at"
    return OriginalProvenance(status, repository, segment, comment_id, author, digest,
                              created if isinstance(created, str) else None,
                              updated if isinstance(updated, str) else None, reason)


def _payload_digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _board_attribution(reader, policy, repository, segment, comment_id, body, message, provenance):
    if provenance.status != "verified_original":
        raise ValueError(f"receipt refused: {provenance.reason}")
    repository_id = reader.get_repository_id(repository)
    return policy.validate(BoardCommentLocation(repository_id, segment, comment_id),
                           transport_scope=reader.scope, body=body,
                           visible_role=message.from_role)


def _classify(body: str, *, run: str, recipient_role: str,
              recipient_session: str | None, author: str | None,
              trusted_authors, extra_types, actionable_types,
              informational_types) -> tuple[str, str, BoardMessage | None]:
    """Wake filter (section 5.2 step 3). Headers are routing labels, not
    credentials; this grants no permission to act on a message."""
    if trusted_authors is not None and author not in trusted_authors:
        return (FILTERED_UNTRUSTED_AUTHOR,
                f"author {author!r} is not a trusted board author", None)
    try:
        message = parse_message(body, extra_types=extra_types)
    except BoardFormatError as exc:
        if "unknown board message type" in str(exc):
            return (FILTERED_UNKNOWN_TYPE,
                    "unknown message type is never wake-worthy", None)
        return FILTERED_MALFORMED, str(exc), None
    if message.run != run:
        return FILTERED_WRONG_RUN, f"run {message.run!r} does not match {run!r}", message
    if message.to_role != recipient_role:
        return (FILTERED_WRONG_RECIPIENT,
                f"addressed to {message.to_role!r}, not {recipient_role!r}", message)
    if message.to_role == "all" or message.to_session == "all":
        return FILTERED_BROADCAST, "broadcast messages do not wake", message
    if recipient_session is not None:
        if message.to_session is None:
            return (FILTERED_UNBOUND_SESSION,
                    "message has no exact session binding for automatic wake", message)
        if message.to_session != recipient_session:
            return (FILTERED_WRONG_RECIPIENT,
                    f"addressed to session {message.to_session!r}, "
                    f"not {recipient_session!r}", message)
    else:
        return (FILTERED_UNBOUND_SESSION,
                "reader has no exact recipient session binding for automatic wake", message)
    if message.message_type in informational_types:
        return INFORMATIONAL, f"{message.message_type} traffic does not wake", message
    if message.message_type in actionable_types:
        return ACTIONABLE, f"{message.message_type} addressed to this recipient", message
    return (FILTERED_UNKNOWN_TYPE,
            f"type {message.message_type!r} has no declared wake semantics", message)


def resolve_segments(reader: ConditionalBoardReader, *, repository: str,
                     root_issue: int, run: str, logical_board: str | None = None,
                     ) -> tuple[tuple[int, dict], ...]:
    """Traverse the verified continuation chain from the configured root.

    Readers reject cycles, cross-repository or cross-run/board jumps, and
    successors whose back-link does not name their predecessor. A link in
    ordinary comment text is never followed: only exact issue-body markers
    on the configured chain count.
    """
    if not isinstance(repository, str) or not _REPOSITORY.fullmatch(repository):
        raise BoardReadError(f"invalid board repository {repository!r}")
    if type(root_issue) is not int or root_issue < 1:
        raise BoardReadError("board root issue must be a positive integer")
    _validate_header_value("run", run)
    if logical_board is not None:
        _validate_header_value("logical_board", logical_board)
    segments, visited = [], set()
    current, expected_board = root_issue, logical_board
    predecessor = None
    while True:
        if current in visited:
            raise BoardReadError(f"board continuation cycle at issue {current}")
        if len(segments) >= MAX_SEGMENTS:
            raise BoardReadError("board continuation chain is unreasonably long")
        visited.add(current)
        issue = reader.get_issue(repository, current)
        if (not isinstance(issue.get("comments"), int)
                or isinstance(issue.get("comments"), bool) or issue["comments"] < 0):
            raise BoardReadError(f"board issue {repository}#{current} has no comment count")
        if predecessor is not None:
            back = continuation_link(issue.get("body"), "predecessor")
            if back is None:
                raise BoardReadError(
                    f"continuation issue {repository}#{current} has no predecessor link")
            if (back["repository"] != repository or back["issue"] != predecessor
                    or back["run"] != run
                    or (expected_board is not None and back["board"] != expected_board)):
                raise BoardReadError(
                    f"continuation issue {repository}#{current} back-link does not "
                    f"verify against its predecessor")
        segments.append((current, issue))
        forward = continuation_link(issue.get("body"), "successor")
        if forward is None:
            return tuple(segments)
        if forward["repository"] != repository or forward["run"] != run:
            raise BoardReadError("continuation link jumps repository or run")
        if expected_board is None:
            expected_board = forward["board"]
        elif forward["board"] != expected_board:
            raise BoardReadError("continuation link jumps logical board")
        predecessor, current = current, forward["issue"]


def resolve_plan_segments(reader: ConditionalBoardReader, *, repository: str,
                          root_issue: int, run: str,
                          logical_board: str | None = None,
                          ) -> tuple[tuple[int, dict], ...]:
    """Return the plan's whole board chain, earliest to latest.

    `resolve_segments` walks successors from the configured root, so it finds
    R1.1 cap continuations. A lane or release move instead leaves the earlier
    board linked forward to the new root: walk exact predecessor links back to
    it and verify each reciprocal successor link. Both directions use the
    same cached reader, so no segment is fetched twice.
    """
    forward = resolve_segments(reader, repository=repository, root_issue=root_issue,
                               run=run, logical_board=logical_board)
    segments = list(forward)
    visited = {number for number, _ in segments}
    board = logical_board
    if board is None:
        for _, issue in segments:
            link = continuation_link(issue.get("body"), "successor")
            if link is not None:
                board = link["board"]
                break
    earliest, issue = segments[0]
    while True:
        back = continuation_link(issue.get("body"), "predecessor")
        if back is None:
            return tuple(segments)
        if len(segments) >= MAX_SEGMENTS:
            raise BoardReadError("board continuation chain is unreasonably long")
        if back["repository"] != repository or back["run"] != run:
            raise BoardReadError("continuation link jumps repository or run")
        if board is None:
            board = back["board"]
        elif back["board"] != board:
            raise BoardReadError("continuation link jumps logical board")
        target = back["issue"]
        if target in visited:
            raise BoardReadError(f"board continuation cycle at issue {target}")
        earlier = reader.get_issue(repository, target)
        if (not isinstance(earlier.get("comments"), int)
                or isinstance(earlier.get("comments"), bool)
                or earlier["comments"] < 0):
            raise BoardReadError(
                f"board issue {repository}#{target} has no comment count")
        forward_link = continuation_link(earlier.get("body"), "successor")
        if (forward_link is None or forward_link["repository"] != repository
                or forward_link["issue"] != earliest or forward_link["run"] != run
                or forward_link["board"] != board):
            raise BoardReadError(
                f"earlier board {repository}#{target} does not link forward to "
                f"{repository}#{earliest}")
        visited.add(target)
        segments.insert(0, (target, earlier))
        earliest, issue = target, earlier


@dataclass(frozen=True)
class BoardRead:
    messages: tuple[ClassifiedComment, ...]
    proposed_scan: dict[int, int]
    segments: tuple[int, ...]
    complete: bool
    coverage: dict
    cache_stats: dict


def _scan_floor(scan, watermark, segment: int) -> int:
    floors = [marks.get(segment, 0) for marks in (scan, watermark) if marks]
    return max(floors, default=0)


def _validate_marks(marks, label: str) -> dict[int, int]:
    if marks is None:
        return {}
    if (not isinstance(marks, Mapping)
            or any(type(k) is not int or k < 1 or type(v) is not int or v < 0
                   for k, v in marks.items())):
        raise BoardReadError(f"{label} must map positive issue IDs to nonnegative comment IDs")
    return dict(marks)


def _comment_fields(item, endpoint: str):
    if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] < 1:
        raise BoardReadError(f"board comments page {endpoint} carries a malformed comment")
    body = item.get("body")
    if body is not None and not isinstance(body, str):
        raise BoardReadError(f"board comments page {endpoint} carries a malformed body")
    user = item.get("user")
    author = user.get("login") if isinstance(user, dict) else None
    if author is not None and not isinstance(author, str):
        raise BoardReadError(f"board comments page {endpoint} carries a malformed author")
    url = item.get("html_url") if isinstance(item.get("html_url"), str) else None
    return item["id"], body or "", author, url, item.get("created_at"), item.get("updated_at")


_MAX_PAGES_PER_SEGMENT = COMMENTS_CAP // _PAGE_SIZE + 1


def _iter_segment_comments(reader, repository, segment, *, expected_count=0,
                           coverage=None):
    """Yield (comment fields, page count); a failed page raises, never truncates."""
    page, pages, seen, previous = 1, 0, 0, 0
    while True:
        items = reader.get_comments_page(repository, segment, page)
        pages += 1
        if coverage is not None:
            coverage[segment] = pages
        if pages > _MAX_PAGES_PER_SEGMENT:
            raise BoardReadError(
                f"board issue {repository}#{segment} exceeds the {COMMENTS_CAP}-comment cap")
        for item in items:
            fields = _comment_fields(
                item, f"/repos/{repository}/issues/{segment}/comments?page={page}")
            if fields[0] <= previous:
                raise BoardReadError(f"board issue {repository}#{segment} has repeated or unordered comments")
            previous = fields[0]
            seen += 1
            if seen > COMMENTS_CAP:
                raise BoardReadError(f"board issue {repository}#{segment} exceeds the comment cap")
            yield fields, pages
        if len(items) < _PAGE_SIZE:
            if seen < expected_count:
                raise BoardReadError(
                    f"board issue {repository}#{segment} observation is incomplete: "
                    f"expected at least {expected_count} comments, read {seen}")
            return
        page += 1


def read_board(reader: ConditionalBoardReader, *, repository: str, root_issue: int,
               run: str, logical_board: str | None = None, recipient_role: str,
               recipient_session: str | None = None,
               scan: Mapping[int, int] | None = None,
               watermark: Mapping[int, int] | None = None,
               extra_types: Mapping[str, str] | None = None,
               actionable_types=None, informational_types=None,
               trusted_authors=None, known_comments=None, known_conflicts=None,
               known_logical=None, known_unrelated=None, known_filtered_edits=None,
               receipt_policy: BoardReceiptPolicy | None = None,
               hold_for_receipts: bool = False) -> BoardRead:
    """Read-only transport (section 5.2): classify every comment after the
    scan/watermark floor, in chain order, and propose a new scan position.

    This never acknowledges delivery, launches anything, or mutates a cursor.
    A failed page or an unverifiable continuation raises BoardReadError, so
    an incomplete observation is never reported as a healthy empty board.
    A receipt policy validates new authority without consuming evidence.
    Durable watches hold the poll when required evidence is unavailable.
    """
    scan = _validate_marks(scan, "scan")
    watermark = _validate_marks(watermark, "watermark")
    _validate_header_value("recipient_role", recipient_role)
    if recipient_session is not None:
        _validate_header_value("recipient_session", recipient_session)
    actionable = (frozenset(actionable_types) if actionable_types is not None
                  else _DEFAULT_ACTIONABLE_TYPES)
    informational = (frozenset(informational_types) if informational_types is not None
                     else _INFORMATIONAL_TYPES)
    segments = resolve_plan_segments(reader, repository=repository, root_issue=root_issue,
                                     run=run, logical_board=logical_board)
    if (set(scan) | set(watermark)) - {n for n, _ in segments}:
        raise BoardReadError("board cursor names an issue outside the verified continuation chain")
    messages, proposed, seen = [], {}, 0
    # Include earlier observations (even below a scan cursor) when checking
    # identity. A native original receipt is not a second logical event.
    # None denotes a disputed identity with no verified original digest.
    logical = dict(known_logical or {})
    pages_by_segment: dict[int, int] = {}
    for segment, _issue in segments:
        floor = _scan_floor(scan, watermark, segment)
        highest = proposed.get(segment, floor)
        for (comment_id, body, author, url, created, updated), _page_count in _iter_segment_comments(
                reader, repository, segment, expected_count=_issue["comments"],
                coverage=pages_by_segment):
            seen += 1
            highest = max(highest, comment_id)
            digest = _payload_digest(body)
            native = (segment, comment_id)
            prior = (known_comments or {}).get(native)
            provenance = _original_provenance(repository, segment, comment_id, author,
                                              digest, created, updated)
            recorded_conflict = (segment, comment_id, digest) in (known_conflicts or ())
            already_scanned = comment_id <= floor and (not prior or (digest in prior and
                (provenance.status == "verified_original" or recorded_conflict)))
            # A journalled disputed observation cannot become a verified
            # logical identity merely because its digest is now known and
            # the provider still reports equal timestamps.
            if recorded_conflict and already_scanned:
                continue
            if receipt_policy is not None and already_scanned:
                # Durable attributed history already seeded the logical map.
                # A watermark without history cannot establish authority.
                continue
            classification, reason, message = _classify(
                body, run=run, recipient_role=recipient_role,
                recipient_session=recipient_session, author=author,
                trusted_authors=trusted_authors, extra_types=extra_types,
                actionable_types=actionable, informational_types=informational)
            # A malformed form is non-authoritative independently of the
            # timestamp evidence; an earlier authoritative native still
            # retains its edit-conflict protection below.
            if classification in (ACTIONABLE, INFORMATIONAL):
                try:
                    validate_body_form(message, extra_types=extra_types)
                except BoardFormatError as exc:
                    classification, reason = FILTERED_MALFORMED, str(exc)
            attribution_key = None
            if receipt_policy is not None and classification in (ACTIONABLE, INFORMATIONAL):
                try:
                    attribution_key = _board_attribution(reader, receipt_policy, repository,
                        segment, comment_id, body, message, provenance)
                except ReceiptUnavailableError as exc:
                    if hold_for_receipts:
                        raise BoardReadError(f"board comment {comment_id}: {exc}") from exc
                    classification, reason, message = FILTERED_UNTRUSTED_AUTHOR, str(exc), None
                except BoardReadError:
                    raise
                except ValueError as exc:
                    classification, reason, message = FILTERED_UNTRUSTED_AUTHOR, str(exc), None
            was_filtered = native in (known_unrelated or ())
            still_filtered = was_filtered and classification in _NON_AUTHORITATIVE
            recorded_filtered_edit = (segment, comment_id, digest) in (known_filtered_edits or ())
            if recorded_conflict:
                classification, reason = LOGICAL_CONFLICT, "native observation already recorded as disputed"
            elif prior and digest not in prior:
                provenance = replace(provenance, status="edited",
                                     reason="native comment payload changed after observation")
                if not still_filtered:
                    classification, reason = EDIT_CONFLICT, provenance.reason
            elif still_filtered:
                # Missing metadata on the same filtered bytes is not edit
                # evidence. Suppress repeated diagnostics, not authority
                # checks if the observation later crosses into scope.
                if comment_id <= floor and (provenance.status != "edited" or recorded_filtered_edit):
                    continue
            elif classification in (ACTIONABLE, INFORMATIONAL):
                if recorded_filtered_edit:
                    classification, reason = EDIT_CONFLICT, "previously recorded filtered edit entered authoritative scope"
                    already_scanned = False
                elif provenance.status == "edited":
                    classification, reason = EDIT_CONFLICT, provenance.reason
                elif provenance.status != "verified_original":
                    classification, reason = UNVERIFIED_ORIGINAL, provenance.reason
                elif was_filtered and already_scanned:
                    # No new native observation/receipt for this binding.
                    # Do not let a previously filtered ID seed the map.
                    continue
            elif prior and not was_filtered and provenance.status == "edited":
                classification, reason = EDIT_CONFLICT, provenance.reason
            if classification in (ACTIONABLE, INFORMATIONAL):
                identity = message.message_id
                if identity in logical:
                    if logical[identity] == digest:
                        classification, reason = DUPLICATE_LOGICAL, "logical message already observed with this payload"
                    else:
                        classification, reason = LOGICAL_CONFLICT, "logical message id reused without a matching verified original"
                else:
                    logical[identity] = digest
            elif (classification in (EDIT_CONFLICT, UNVERIFIED_ORIGINAL)
                  and message is not None and not prior):
                # A fresh reader must not let a later native comment claim
                # an identity whose earlier original is unverifiable.
                logical.setdefault(message.message_id, None)
            if not already_scanned:
                messages.append(ClassifiedComment(
                    comment_id, segment, author, url, classification, reason,
                    digest, body, message, provenance,
                    attribution_key if classification in (ACTIONABLE, INFORMATIONAL,
                                                          DUPLICATE_LOGICAL) else None))
        proposed[segment] = highest
    return BoardRead(tuple(messages), proposed, tuple(n for n, _ in segments), True,
                     {"segments": len(segments), "comments_seen": seen,
                      "pages": sum(pages_by_segment.values())},
                     reader.stats)


def attempts_board_message(text: str) -> bool:
    """Whether an unparseable comment was *attempting* a board message.

    The board format is ``name: value`` header lines naming canonical fields,
    a blank line, then the body (:func:`format_message`). A plain human
    comment carries no such header -- prose, or a field block naming no field
    the board has ever declared -- and is not a board message: it must stay
    silently skipped. A comment whose leading block names any canonical header
    field is laid out in the board's own grammar, so a parse failure on it is
    a malformed post a reader must surface, never drop in silence (RM#22: a
    non-canonical ``cc:`` header hid a lane's STATUSes).
    """
    if not isinstance(text, str):
        return False
    for line in re.split(r"\r?\n", text):
        if not line.strip():
            break
        name, colon, _value = line.partition(":")
        if colon and name.strip() in _HEADER_FIELD_NAMES:
            return True
    return False


@dataclass(frozen=True)
class MalformedComment:
    """A comment that tried to be a board message but did not parse.

    The raw :func:`read_messages` transport skips any comment it cannot parse.
    A headerless human comment is not a board message and stays silent; a
    comment laid out in the board's header grammar that fails to parse is a
    real malformed post. This record names what was skipped -- the comment id,
    its author and URL, and the parse error -- so a lane can tell that a post
    never landed instead of reading a short board as complete.
    """
    comment_id: int
    segment_issue: int
    author: str | None
    url: str | None
    error: str

    def to_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def read_messages_with_findings(reader: ConditionalBoardReader, *, repository: str,
                                root_issue: int, run: str,
                                logical_board: str | None = None,
                                extra_types: Mapping[str, str] | None = None,
                                receipt_policy: BoardReceiptPolicy | None = None,
                                ) -> tuple[tuple, tuple[MalformedComment, ...]]:
    """``read_messages`` plus a structured finding for every malformed post.

    Same transport and ``(BoardMessage, created_at)`` message contract as
    :func:`read_messages`; the returned findings name each comment that
    attempted a board message (:func:`attempts_board_message`) but did not
    parse. A headerless human comment stays silent -- it is not a board
    message -- so the ``comms`` callers that legitimately skip prose are
    unaffected.
    """
    segments = resolve_plan_segments(reader, repository=repository, root_issue=root_issue,
                                     run=run, logical_board=logical_board)
    records, findings = [], []
    for segment, _issue in segments:
        for (comment_id, body, author, url, created, updated), _page in _iter_segment_comments(
                reader, repository, segment, expected_count=_issue["comments"]):
            try:
                message = parse_message(body, extra_types=extra_types)
            except BoardFormatError as exc:
                if attempts_board_message(body):
                    findings.append(MalformedComment(comment_id, segment, author, url, str(exc)))
                continue
            if receipt_policy is not None:
                try:
                    provenance = _original_provenance(repository, segment, comment_id, author,
                                                      _payload_digest(body), created, updated)
                    _board_attribution(reader, receipt_policy, repository, segment, comment_id,
                                       body, message, provenance)
                except BoardReadError:
                    raise
                except ValueError as exc:
                    findings.append(MalformedComment(comment_id, segment, author, url, str(exc)))
                    continue
            records.append((message, created))
    return tuple(records), tuple(findings)


def read_messages(reader: ConditionalBoardReader, *, repository: str, root_issue: int,
                  run: str, logical_board: str | None = None,
                  extra_types: Mapping[str, str] | None = None,
                  receipt_policy: BoardReceiptPolicy | None = None) -> tuple:
    """Every parsed board message in chain order, with its native ``created_at``.

    A read-only, recipient-unfiltered view over the same transport
    :func:`read_board` uses. The ``comms`` verb needs this for two things the
    recipient-filtered classification cannot give it: the ask index that
    ``--for-ask`` validates against, and the just-posted comment's authoritative
    ``created_at`` for its ``reply due by`` receipt. A comment that does not
    parse as a message is skipped rather than failing the read -- it is not an
    ask. A caller that must tell a skipped *board* post from a plain human
    comment reads :func:`read_messages_with_findings` instead, which reports
    every header-shaped comment that failed to parse. A configured receipt
    policy also omits messages that cannot establish broker attribution."""
    return read_messages_with_findings(
        reader, repository=repository, root_issue=root_issue, run=run,
        logical_board=logical_board, extra_types=extra_types, receipt_policy=receipt_policy)[0]


def capture_watermark(reader: ConditionalBoardReader, *, repository: str,
                      root_issue: int, run: str,
                      logical_board: str | None = None) -> dict[int, int]:
    """Pre-launch watermark (section 5.2 step 1): the highest comment ID per
    segment now. Save this with the intended binding before launch; a first
    STATUS after launch must confirm the binding without resetting it."""
    segments = resolve_plan_segments(reader, repository=repository, root_issue=root_issue,
                                     run=run, logical_board=logical_board)
    watermark = {}
    for segment, _issue in segments:
        highest = 0
        for (comment_id, _b, _a, _u, _created, _updated), _p in _iter_segment_comments(
                reader, repository, segment, expected_count=_issue["comments"]):
            highest = max(highest, comment_id)
        watermark[segment] = highest
    return watermark


# --- Journal, cursors, and watch ------------------------------------------

_DELIVERED_STATES = frozenset({"accepted", "woken", "resumed", "queued"})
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
        if (entry.key not in valid_keys or entry.key in keys
                or entry.comment_id > state.scan.get(entry.segment_issue, -1)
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
                      receipt_policy=receipt_policy, hold_for_receipts=True)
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

    ready = [e for e in journal if e.state in ("ready", "refused", "unsupported")]
    batch: tuple[ClassifiedComment, ...] = ()
    outcome: DeliveryOutcome | None = reconciled_outcome
    next_mover = None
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
        fresh = {(m.segment_issue, m.comment_id, m.digest): m for m in read.messages}
        batch = tuple(fresh.get((e.segment_issue, e.comment_id, e.digest))
                      or _retry_comment(e, extra_types) for e in retryable)
        # Every attempt, including a retry after affirmative non-submission,
        # is ambiguous if the controller dies during the adapter call.
        for entry in retryable:
            replace_entry(entry, state="pending", receipt=None)
    working = replace(state, journal=tuple(journal), scan={**state.scan, **read.proposed_scan},
                      segments=read.segments)
    if batch:
        if persist is not None:
            persist(working)  # journal before signalling
        deliver_one = getattr(adapter, "deliver_one", None)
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
