"""Transport-independent issue vocabulary and board message contract.

Parsing only describes a message. It does not authenticate a sender, grant
permission to act, deduplicate messages, or implement a mailbox transport.
"""

from collections.abc import Mapping
from dataclasses import dataclass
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
    return _extend_types(DEFAULT_BOARD_TYPES, extra_types, _BOARD_NAME, "board")


# One header layout for both serialization and parsing. The session fields
# retain the routing information used by existing multi-session mailboxes.
_HEADER = (
    ("run", "run"),
    ("message_id", "message_id"),
    ("from", "from_role"),
    ("from_session", "from_session"),
    ("to", "to_role"),
    ("to_session", "to_session"),
    ("type", "message_type"),
    ("reply_to", "reply_to"),
)
_OPTIONAL = frozenset({"from_session", "to_session"})
REQUIRED_HEADER_FIELDS = tuple(key for key, _ in _HEADER if key not in _OPTIONAL)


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
    return "\n".join(f"{key}: {value}" for key, value in header.items()) + "\n\n" + message.body
