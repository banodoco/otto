"""The board message codec: the leaf primitive both pack families read.

P3-F1e lifted the board message codec out of the ``boards`` pack into ``core``.
The ``boards`` pack owns the board grammar, but the ``delivery`` pack reads the
same codec -- the message types and ``@body-fields`` forms, the header contract,
:class:`BoardMessage`, ``parse_message`` / ``format_message``, and the
``GO``/``RESERVE``/``RELEASE`` task rule -- so philosophy §2 gives the primitive
one home in ``core``, the leaf more than one pack needs, instead of letting the
``delivery`` pack import a sibling.  Nothing here imports the wider ``otto``
package, so every stratum can reach it.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from types import MappingProxyType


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
# ``cc`` is an optional non-routing copy label written by roles across boards;
# ``generation`` and ``seen_through`` are optional envelope headers the Hub's
# ``renderEnvelope`` writes (coordination generation and read watermark). They
# are informational labels, never proof or authority, so Otto parses and
# re-emits envelopes carrying them rather than dropping messages as malformed
# (HC-4a-R v2 wire-format blocker 1; RM#22/8224020363).
_HEADER = (
    ("run", "run"),
    ("message_id", "message_id"),
    ("from", "from_role"),
    ("from_session", "from_session"),
    ("to", "to_role"),
    ("to_session", "to_session"),
    ("cc", "cc"),
    ("type", "message_type"),
    ("reply_to", "reply_to"),
    ("activity", "activity"),
    ("fault_key", FAULT_KEY_FIELD),
    ("expect", EXPECT_FIELD),
    ("generation", "generation"),
    ("seen_through", "seen_through"),
)
_OPTIONAL = frozenset({"from_session", "to_session", "cc", "activity",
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
    cc: str | None = None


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
