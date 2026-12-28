"""The origin-lineage session-tree reader (``CA-2``).

One lane wake writes a **session tree**, not one file: the root transcript
``…/<ISO>_<uuid>.jsonl``, the nested ``…/<ISO>_<uuid>/<AgentId>.jsonl`` of every
delegated child, and the ``…/__advisor[.<slug>].jsonl`` side-chats. A lane's
spend is the whole tree's, so this reader walks all of it (the three legacy
``parse_session_usage`` copies read only the single root file).

Four rules make the total exact and fail *loud*:

1. **One assistant message, one id.** The identity is the immutable
   ``(root_session_id, entry_id, session_timestamp)`` triple — never the file
   path a branch happens to write to — so the canonical ``invocation_id``
   (:mod:`otto.core.invocation_id`, the one home ``CA-1a.0`` froze) collapses a
   copy, a fork or a retry of one attempt onto one row while distinct attempts
   stay distinct.
2. **Do not read ``TaskToolDetails.usage`` (TRAP A).** The aggregated child
   usage OMP attaches to the parent's ``tool_result`` payload double-counts a
   nested JSONL this reader already reads, so only ``type == "message"`` entries
   whose ``message.role`` is ``assistant`` are ever counted; a tool result's
   ``details``/``usage`` is recognised and ignored, never summed.
3. **Dedupe a fork or a branch deep-copy on ``(entry_id, timestamp)`` across the
   files of one root session (TRAP B)**, and *quarantine* a divergent collision
   — two rows claiming one identity with different content — rather than summing
   it. First occurrence in canonical file order wins; the divergent copy is
   reported.
4. **Pin the shape to OMP ``17.4.0``.** An entry the pinned shape does not
   describe is refused loudly (:class:`SessionShapeError`); it never silently
   reads as zero rows. The extension/hook lifecycle events (``session_start``,
   ``turn_end``, ``message_end``, ``agent_end``, ``session_shutdown`` — with its
   2-second hard timeout — and ``pi.appendEntry``) are recognised and never
   counted as usage.

Missing-reader policy (``D5a``): a missing or unreadable session file, and a row
whose cost is missing or unpriced, are reported as ``unknown``
(:class:`MissingReaderError` / an ``unpriced`` entry) — never as ``$0.00`` — so
the breaker can fail safe and pause the lane instead of continuing on an
under-count. Amounts are the OMP write-time cost (``basis: omp_writetime``);
repricing them from ``pricing.yaml`` is ``CA-5``'s engine, which returns
``basis: otto_repriced`` beside it so a repriced row stays distinguishable.

Standard library only, like the rest of ``otto.core``/``otto.accounting``.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from otto.accounting import schema
from otto.core.invocation_id import canonical_invocation_id

__all__ = [
    "ADVISOR_PREFIX",
    "BASIS_OMP_WRITETIME",
    "DEFAULT_SESSIONS_ROOT",
    "DEFAULT_STORE",
    "KNOWN_ENTRY_TYPES",
    "LIFECYCLE_TYPES",
    "MESSAGE_TYPE",
    "MissingReaderError",
    "OMP_PACKAGES",
    "OMP_VERSION",
    "QUARANTINE_DIVERGENT",
    "SESSION_SUFFIX",
    "SUPPORTED_OMP_VERSIONS",
    "LaneSpend",
    "LeafUsage",
    "Quarantine",
    "SessionShapeError",
    "SessionTree",
    "add_arguments",
    "discover_session_files",
    "lane_spend",
    "read_session_tree",
    "read_sessions",
    "run_command",
    "store_path",
]

# --------------------------------------------------------------------------- #
# The OMP 17.4.0 pin
# --------------------------------------------------------------------------- #
#: The reader is pinned to this OMP transcript shape. A session that declares a
#: different one is refused rather than read as if it still meant the same.
OMP_VERSION = "17.4.0"
#: The two pinned packages the shape was read from (provenance, not a dependency).
OMP_PACKAGES = ("@oh-my-pi/pi-coding-agent@17.4.0", "@oh-my-pi/omp-stats@17.4.0")
SUPPORTED_OMP_VERSIONS = (OMP_VERSION,)

#: The entry kinds the pinned shape describes. ``message`` is the only one that
#: can carry usage; the rest are transcript structure.
TRANSCRIPT_TYPES = frozenset({
    "message", "session", "session_info", "model_change", "thinking_level_change",
    "compaction", "branch_summary", "custom", "label", "tool_execution_start",
    "tool_execution_end", "tool_result",
})
#: The extension/hook lifecycle events (OMP 17.4.0). Recognised, never counted;
#: ``session_shutdown`` is the one with the 2-second hard timeout.
LIFECYCLE_TYPES = frozenset({
    "session_start", "turn_end", "message_end", "agent_end", "session_shutdown",
    "pi.appendEntry",
})
KNOWN_ENTRY_TYPES = TRANSCRIPT_TYPES | LIFECYCLE_TYPES

#: The keys a session header may declare its own OMP version under.
VERSION_KEYS = ("ompVersion", "omp_version", "omp-version", "schemaVersion", "version")
MESSAGE_TYPE = "message"
#: The roles whose payload is *not* usage, whatever it carries (TRAP A).
NON_ASSISTANT_ROLES = frozenset({"user", "tool", "toolResult", "tool_result"})
#: Where a tool result keeps its aggregated child usage, which is never read.
TOOL_USAGE_KEYS = ("details", "toolCallDetails", "tool_call_details")

SESSION_SUFFIX = ".jsonl"
ADVISOR_PREFIX = "__advisor"

ROLE_ROOT = "root"
ROLE_SUBAGENT = "subagent"
ROLE_ADVISOR = "advisor"

#: The cost basis an OMP write-time amount is recorded under. ``CA-5`` adds
#: ``otto_repriced`` beside it once ``pricing.yaml`` is seeded.
BASIS_OMP_WRITETIME = "omp_writetime"

QUARANTINE_DIVERGENT = "divergent-collision"

#: The operator-side defaults (never a workspace path, so the checkout stays
#: publishable). Both are overridable on the command line and by argument.
DEFAULT_SESSIONS_ROOT = Path("~/.omp/agent/sessions")
DEFAULT_STORE = Path("~/.otto/accounting")

#: ``message.usage`` token keys (OMP 17.4.0 camelCase) → the rollup key every
#: lane-status consumer already reads → the v2 leaf row's own snake_case key.
TOKEN_KEYS = (
    ("input", "input", "input"),
    ("output", "output", "output"),
    ("cacheRead", "cacheRead", "cache_read"),
    ("cacheWrite", "cacheWrite", "cache_write"),
    ("totalTokens", "total", "total"),
    ("reasoningTokens", "reasoningTokens", "reasoning"),
)
#: The keys that make a row's *content* — everything a divergent collision is
#: judged on. Where the row was read from (``file``), which role the reader
#: assigned that file (``role``/``actor``) and the identity-derived
#: ``invocation_id`` are deliberately absent: a fork's copy of one attempt is
#: the same content in another file.
CONTENT_FIELDS = ("entry_id", "session_timestamp", "parent_id", "api", "provider",
                  "model", "stop_reason", "response_id", "duration_ms", "ttft_ms",
                  "reasoning_effort", "tokens", "cost", "basis")
#: ``message.usage.cost`` keys (OMP camelCase) → this reader's snake_case.
COST_KEYS = (("input", "input"), ("output", "output"), ("cacheRead", "cache_read"),
             ("cacheWrite", "cache_write"), ("total", "total"))


class SessionShapeError(schema.SchemaError):
    """A transcript entry the pinned OMP 17.4.0 shape does not describe.

    Raised loudly: reading an unknown shape as if it were the pinned one is how
    a lane silently under-counts its own spend.
    """


class MissingReaderError(RuntimeError):
    """The reader (or a child's) usage could not be read at all (``D5a``).

    The lane must fail safe — ``loud-unknown`` plus a paused lane — rather than
    continue with an under-count or report ``$0.00`` for a row it never saw.
    """


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(moment: datetime | None = None) -> str:
    return (moment or _now()).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def _parse_ts(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp (``Z`` or ``±HH:MM``); ``None`` if unusable."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        moment = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return int(value)


def _amount(value: Any) -> float | None:
    """A written amount, or ``None`` when the transcript does not price the row."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


# --------------------------------------------------------------------------- #
# what one counted assistant message is
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LeafUsage:
    """One counted assistant message, with its immutable origin-lineage identity.

    ``cost`` carries the OMP write-time amount per component (``input``,
    ``output``, ``cache_read``, ``cache_write``, ``total``); ``cost_usd`` is
    ``None`` when the transcript prices none of it, which is the *unpriced*
    signal ``D5a`` fails safe on.
    """

    invocation_id: str
    root_session_id: str
    entry_id: str
    session_timestamp: str
    parent_id: str | None
    file: str
    role: str
    actor: str
    api: str | None
    provider: str | None
    model: str | None
    stop_reason: str | None
    response_id: str | None
    duration_ms: float | None
    ttft_ms: float | None
    reasoning_effort: str | None
    tokens: Mapping[str, int]
    cost: Mapping[str, float]
    cost_usd: float | None
    basis: str = BASIS_OMP_WRITETIME

    def as_dict(self) -> dict[str, Any]:
        return {
            "invocation_id": self.invocation_id,
            "root_session_id": self.root_session_id,
            "entry_id": self.entry_id,
            "session_timestamp": self.session_timestamp,
            "parent_id": self.parent_id,
            "file": self.file,
            "role": self.role,
            "actor": self.actor,
            "api": self.api,
            "provider": self.provider,
            "model": self.model,
            "stop_reason": self.stop_reason,
            "response_id": self.response_id,
            "duration_ms": self.duration_ms,
            "ttft_ms": self.ttft_ms,
            "reasoning_effort": self.reasoning_effort,
            "tokens": dict(self.tokens),
            "cost": dict(self.cost),
            "cost_usd": self.cost_usd,
            "basis": self.basis,
        }

    def content_fingerprint(self) -> str:
        """A digest of the row's *content*, ignoring where it was read from.

        Two rows that share an origin identity and this digest are one attempt
        seen twice — a fork, a branch deep-copy or a retry — and collapse to one
        row. Two rows that share the identity but differ here are a divergent
        collision and are quarantined rather than summed.
        """
        payload = {key: self.as_dict()[key] for key in CONTENT_FIELDS}
        return schema.digest(schema.canonical_json(payload))


@dataclass(frozen=True)
class Quarantine:
    """A row excluded from the totals, with the reason it was held back."""

    reason: str
    entry_id: str
    session_timestamp: str
    file: str
    kept_file: str

    def as_dict(self) -> dict[str, Any]:
        return {"reason": self.reason, "entry_id": self.entry_id,
                "session_timestamp": self.session_timestamp, "file": self.file,
                "kept_file": self.kept_file}


@dataclass(frozen=True)
class SessionTree:
    """One root session and every transcript that belongs to it."""

    root_session_id: str
    omp_version: str
    files: tuple[str, ...]
    leaves: tuple[LeafUsage, ...]
    quarantined: tuple[Quarantine, ...] = ()
    unknown_types: tuple[str, ...] = ()
    malformed_lines: int = 0
    ignored_tool_usage: int = 0
    unpriced: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()

    @property
    def turns(self) -> int:
        return len(self.leaves)

    @property
    def unpriced_share(self) -> float:
        return round(len(self.unpriced) / self.turns, 6) if self.turns else 0.0

    def totals(self) -> dict[str, Any]:
        """The single-count rollup: ``turns``, ``tokens`` and ``cost``.

        ``cost["total"]`` is ``None`` — *unknown*, never ``0.0`` — as soon as
        one row in the tree is unpriced, so a partial sum is never published as
        if it were the tree's whole spend (``D5a``).
        """
        tokens = {name: 0 for name in ("input", "output", "cacheRead", "cacheWrite",
                                       "reasoningTokens", "total")}
        cost = {name: 0.0 for name in ("input", "output", "cacheRead", "cacheWrite")}
        total = 0.0
        for leaf in self.leaves:
            for omp_key, rollup_key, v2_key in TOKEN_KEYS:
                tokens[rollup_key] += int(leaf.tokens.get(v2_key) or 0)
            for omp_key, snake in COST_KEYS:
                if snake == "total":
                    continue
                cost[omp_key] = round(cost[omp_key] + float(leaf.cost.get(snake) or 0.0), 8)
            total = round(total + float(leaf.cost_usd or 0.0), 8)
        cost["total"] = None if self.unpriced else total
        return {"turns": self.turns, "tokens": tokens, "cost": cost,
                "unpriced": list(self.unpriced), "unpriced_share": self.unpriced_share,
                "quarantined": [item.as_dict() for item in self.quarantined],
                "unknown": list(self.unknown),
                "unknown_types": list(self.unknown_types),
                "malformed_lines": self.malformed_lines,
                "ignored_tool_usage": self.ignored_tool_usage}

    def as_dict(self, *, leaves: bool = False) -> dict[str, Any]:
        """The tree rollup in the shape the lane status and the CLI print."""
        payload: dict[str, Any] = {
            "sessionPath": self.files[0] if self.files else None,
            "exists": True,
            "rootSessionId": self.root_session_id,
            "ompVersion": self.omp_version,
            "files": list(self.files),
            "leaves": [leaf.as_dict() for leaf in self.leaves] if leaves else len(self.leaves),
        }
        payload.update(self.totals())
        return payload


# --------------------------------------------------------------------------- #
# discovery: one root session file and every transcript under it
# --------------------------------------------------------------------------- #
def discover_session_files(root_path) -> tuple[Path, list[tuple[Path, str]]]:
    """The root file plus ``(path, role)`` for each child/advisor transcript.

    OMP 17.4.0 writes the children of ``…/<ISO>_<uuid>.jsonl`` beside it, in a
    directory of the same stem: ``…/<ISO>_<uuid>/<AgentId>.jsonl`` for each
    delegated child and ``…/__advisor[.<slug>].jsonl`` for an advisor
    side-chat. Files are returned in a canonical order — root, then children,
    then advisors, each sorted — so the dedupe below is deterministic however
    the tree was written.
    """
    root = Path(root_path)
    nested = root.with_suffix("")
    found: list[tuple[Path, str]] = []
    if nested.is_dir():
        for path in sorted(nested.glob(f"*{SESSION_SUFFIX}")):
            if not path.is_file():
                continue
            role = ROLE_ADVISOR if path.stem.startswith(ADVISOR_PREFIX) else ROLE_SUBAGENT
            found.append((path, role))
    ordered = sorted(found, key=lambda item: (item[1] != ROLE_SUBAGENT, str(item[0])))
    return root, ordered


def _root_files(sessions_dir: Path) -> list[Path]:
    """Every root transcript under ``sessions_dir`` (a nested child is not one)."""
    roots: list[Path] = []
    for path in sorted(Path(sessions_dir).rglob(f"*{SESSION_SUFFIX}")):
        if not path.is_file():
            continue
        # A file inside ``<stem>/`` is a child of the root file of the same stem.
        if (path.parent.parent / f"{path.parent.name}{SESSION_SUFFIX}").exists():
            continue
        roots.append(path)
    return roots


def _root_session_id(path: Path, header: Mapping[str, Any] | None) -> str:
    """The immutable root-session id: the header's id, else the file stem's uuid."""
    declared = _text((header or {}).get("sessionId")) or _text((header or {}).get("id"))
    if declared:
        return declared
    stem = path.stem
    _, _, uuid = stem.partition("_")
    return uuid or stem


def _declared_version(header: Mapping[str, Any] | None) -> str | None:
    for key in VERSION_KEYS:
        value = (header or {}).get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


# --------------------------------------------------------------------------- #
# reading one file
# --------------------------------------------------------------------------- #
@dataclass
class _FileRead:
    """One parsed transcript: its assistant records, its header and its refusals."""

    path: Path
    messages: list[tuple[int, Mapping]] = field(default_factory=list)
    unknown_types: list[str] = field(default_factory=list)
    malformed_lines: int = 0
    ignored_tool_usage: int = 0
    header: dict[str, Any] | None = None
    header_line: int | None = None


def _parse_file(path: Path, omp_version: str | None) -> _FileRead:
    """Parse one transcript, refusing a shape the pinned OMP shape does not describe.

    The assistant records are collected, not yet identified: the origin-lineage
    ``root_session_id`` is settled from the *root* file's header before any leaf
    in the tree is built, so a child's copy of a row carries the root session's
    identity and not its own file's.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise MissingReaderError(f"session file is unreadable: {path}: {exc}") from None
    read = _FileRead(path=path)
    for line_number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            # A torn append tail is not usage; it is reported, never counted.
            read.malformed_lines += 1
            continue
        if not isinstance(record, dict):
            raise SessionShapeError(
                f"{path}:{line_number}: OMP {OMP_VERSION} session entries are JSON "
                f"objects, not {type(record).__name__}")
        entry_type = record.get("type")
        if not isinstance(entry_type, str) or not entry_type:
            raise SessionShapeError(
                f"{path}:{line_number}: OMP {OMP_VERSION} session entry has no "
                "usable 'type'")
        if entry_type not in KNOWN_ENTRY_TYPES:
            if _carries_usage(record):
                raise SessionShapeError(
                    f"{path}:{line_number}: unknown OMP shape — entry type "
                    f"{entry_type!r} carries usage the pinned {OMP_VERSION} shape does "
                    "not describe; refusing rather than reading it as zero")
            read.unknown_types.append(entry_type)
            continue
        if entry_type != MESSAGE_TYPE:
            if _tool_usage(record) is not None:
                # TRAP A: the aggregated child usage a tool result carries
                # would double-count the nested JSONL this reader reads.
                read.ignored_tool_usage += 1
            if read.header is None:
                read.header = record
                read.header_line = line_number
            continue
        message = record.get("message")
        if not isinstance(message, Mapping):
            raise SessionShapeError(
                f"{path}:{line_number}: OMP {OMP_VERSION} 'message' entry has no "
                "message object")
        if message.get("role") != "assistant":
            if _tool_usage(message) is not None:
                # TRAP A: the aggregated child usage on a tool result would
                # double-count a nested JSONL this reader already reads.
                read.ignored_tool_usage += 1
            continue
        read.messages.append((line_number, record))
    if read.header is not None and omp_version is None:
        declared = _declared_version(read.header)
        if declared is not None and declared not in SUPPORTED_OMP_VERSIONS:
            raise SessionShapeError(
                f"{path}:{read.header_line}: session declares OMP {declared}, "
                f"but this reader is pinned to OMP {OMP_VERSION} "
                f"({', '.join(SUPPORTED_OMP_VERSIONS)}); refusing to read it")
    return read


def _leaves_of(read: _FileRead, role: str, root_session_id: str) -> list[LeafUsage]:
    """Every counted assistant message in one parsed transcript."""
    return [_leaf(read.path, line_number, record, record["message"], role,
                  root_session_id)
            for line_number, record in read.messages]


def _carries_usage(record: Mapping[str, Any]) -> bool:
    """Whether an unrecognised entry could be carrying usage we would miss."""
    if record.get("usage") is not None or _tool_usage(record) is not None:
        return True
    message = record.get("message")
    if isinstance(message, Mapping):
        return message.get("usage") is not None or message.get("role") == "assistant"
    return False


def _tool_usage(payload: Mapping[str, Any]):
    """The aggregated child usage a tool result carries, if any (TRAP A)."""
    for key in TOOL_USAGE_KEYS:
        section = payload.get(key)
        if isinstance(section, Mapping) and "usage" in section:
            return section["usage"]
    return None


def _leaf(path: Path, line_number: int, record: Mapping[str, Any],
          message: Mapping[str, Any], role: str, root_session_id: str) -> LeafUsage:
    """Build one counted leaf, or refuse a shape that cannot name it."""
    entry_id = _text(record.get("id"))
    if entry_id is None:
        raise SessionShapeError(
            f"{path}:{line_number}: OMP 17.4.0 assistant message has no 'id'; the "
            "origin-lineage identity cannot be read from it")
    session_timestamp = _text(record.get("timestamp"))
    if session_timestamp is None:
        raise SessionShapeError(
            f"{path}:{line_number}: OMP 17.4.0 assistant message has no 'timestamp'; "
            "the origin-lineage identity cannot be read from it")
    usage = message.get("usage")
    if usage is not None and not isinstance(usage, Mapping):
        raise SessionShapeError(
            f"{path}:{line_number}: OMP 17.4.0 message.usage is not an object")
    usage = usage if isinstance(usage, Mapping) else {}
    try:
        invocation_id = canonical_invocation_id(
            root_session_id=root_session_id, entry_id=entry_id,
            session_timestamp=session_timestamp)
    except Exception as exc:  # InvocationIdentityError: not an identity we can join on
        raise SessionShapeError(f"{path}:{line_number}: {exc}") from None
    tokens = {v2_key: _count(usage.get(omp_key)) for omp_key, _, v2_key in TOKEN_KEYS}
    section = usage.get("cost")
    section = section if isinstance(section, Mapping) else {}
    cost = {snake: (_amount(section.get(omp_key)) or 0.0)
            for omp_key, snake in COST_KEYS if snake != "total"}
    cost["total"] = _amount(section.get("total"))
    reasoning = message.get("reasoning")
    reasoning_effort = None
    if isinstance(reasoning, Mapping) or isinstance(reasoning, str):
        reasoning_effort = _text(reasoning.get("effort")) if isinstance(reasoning, Mapping) \
            else _text(reasoning)
    return LeafUsage(
        invocation_id=invocation_id,
        root_session_id=root_session_id,
        entry_id=entry_id,
        session_timestamp=session_timestamp,
        parent_id=_text(record.get("parentId")),
        file=str(path),
        role=role,
        actor=(path.stem if role != ROLE_ROOT else ROLE_ROOT),
        api=_text(message.get("api")),
        provider=_text(message.get("provider")),
        model=_text(message.get("model")),
        stop_reason=_text(message.get("stopReason")),
        response_id=_text(message.get("responseId")),
        duration_ms=_amount(message.get("duration")),
        ttft_ms=_amount(message.get("ttft")),
        reasoning_effort=reasoning_effort,
        tokens=tokens,
        cost=cost,
        cost_usd=cost["total"],
    )


# --------------------------------------------------------------------------- #
# reading one session tree
# --------------------------------------------------------------------------- #
def read_session_tree(root_path, *, omp_version: str | None = None,
                      root_session_id: str | None = None) -> SessionTree:
    """Read one root session and every transcript that belongs to it.

    Raises :class:`MissingReaderError` when the root file cannot be read at all
    (``D5a``: fail safe, never ``$0.00``) and :class:`SessionShapeError` when an
    entry is not the pinned OMP ``17.4.0`` shape.
    """
    root = Path(root_path)
    if not root.exists():
        raise MissingReaderError(f"session file does not exist: {root}")
    if omp_version is not None and omp_version not in SUPPORTED_OMP_VERSIONS:
        raise SessionShapeError(
            f"reader pinned to OMP {OMP_VERSION} cannot read OMP {omp_version}")
    root_file, children = discover_session_files(root)
    root_read = _parse_file(root_file, omp_version)
    session_id = root_session_id or _root_session_id(root_file, root_read.header)

    seen: dict[tuple[str, str], LeafUsage] = {}
    quarantined: list[Quarantine] = []
    leaves: list[LeafUsage] = []
    unknown_types = list(root_read.unknown_types)
    malformed = root_read.malformed_lines
    ignored_tool_usage = root_read.ignored_tool_usage

    def take(reads: Iterable[LeafUsage]) -> None:
        for leaf in reads:
            key = (leaf.entry_id, leaf.session_timestamp)
            first = seen.get(key)
            if first is None:
                seen[key] = leaf
                leaves.append(leaf)
            elif first.content_fingerprint() != leaf.content_fingerprint():
                quarantined.append(Quarantine(
                    reason=QUARANTINE_DIVERGENT, entry_id=leaf.entry_id,
                    session_timestamp=leaf.session_timestamp, file=leaf.file,
                    kept_file=first.file))

    take(_leaves_of(root_read, ROLE_ROOT, session_id))
    for path, role in children:
        child = _parse_file(path, omp_version)
        unknown_types.extend(child.unknown_types)
        malformed += child.malformed_lines
        ignored_tool_usage += child.ignored_tool_usage
        take(_leaves_of(child, role, session_id))

    unpriced = tuple(leaf.invocation_id for leaf in leaves if leaf.cost_usd is None)
    unknown: list[str] = []
    if quarantined:
        unknown.append(
            f"{len(quarantined)} divergent collision(s) quarantined (not summed)")
    if unpriced:
        unknown.append(f"{len(unpriced)} row(s) unpriced")
    if unknown_types:
        unknown.append("unrecognised entry type(s): " + ", ".join(sorted(set(unknown_types))))
    return SessionTree(
        root_session_id=session_id,
        omp_version=omp_version or OMP_VERSION,
        files=(str(root_file), *(str(path) for path, _ in children)),
        leaves=tuple(leaves),
        quarantined=tuple(quarantined),
        unknown_types=tuple(sorted(set(unknown_types))),
        malformed_lines=malformed,
        ignored_tool_usage=ignored_tool_usage,
        unpriced=unpriced,
        unknown=tuple(unknown),
    )


def session_usage(root_path, *, omp_version: str | None = None) -> dict[str, Any]:
    """The rollup for one session tree, in the lane-status shape."""
    return read_session_tree(root_path, omp_version=omp_version).as_dict(leaves=True)


def read_sessions(sessions_dir, *, omp_version: str | None = None) -> list[SessionTree]:
    """Every root session tree under ``sessions_dir``, in a deterministic order."""
    directory = Path(sessions_dir)
    if not directory.exists():
        raise MissingReaderError(f"sessions root does not exist: {directory}")
    return [read_session_tree(path, omp_version=omp_version)
            for path in _root_files(directory)]


# --------------------------------------------------------------------------- #
# the rolling-window rollup the breaker reads
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LaneSpend:
    """A lane's spend over one window, with its unknown/unpriced evidence.

    ``usd`` is ``None`` — never a partial ``0.0`` — as soon as a tree could not
    be read or a row was unpriced, so the caller fails safe (``D5a``).
    """

    usd: float | None
    turns: int
    unpriced: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    quarantined: tuple[Quarantine, ...] = ()
    trees: tuple[str, ...] = ()
    window_seconds: int = 3600
    now: str = ""

    @property
    def unpriced_share(self) -> float:
        return round(len(self.unpriced) / self.turns, 6) if self.turns else 0.0

    @property
    def known(self) -> bool:
        return self.usd is not None

    def as_dict(self) -> dict[str, Any]:
        return {"usd": self.usd, "rolling_1h_usd": self.usd, "turns": self.turns,
                "unpriced": list(self.unpriced), "unpriced_share": self.unpriced_share,
                "unknown": list(self.unknown), "known": self.known,
                "quarantined": [item.as_dict() for item in self.quarantined],
                "trees": list(self.trees), "windowSeconds": self.window_seconds,
                "asOf": self.now}


def lane_spend(session_dir, *, now: datetime | None = None,
               window_seconds: int = 3600) -> LaneSpend:
    """Roll a lane's session directory up over the last ``window_seconds``.

    Every root session tree under ``session_dir`` is walked — children and
    advisors included — and every counted leaf inside the window is summed
    exactly once. A tree that cannot be read, or a row the transcript does not
    price, makes the whole window ``unknown`` rather than quietly smaller.
    """
    moment = now or _now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    directory = Path(session_dir)
    if not directory.is_dir():
        return LaneSpend(usd=0.0, turns=0, window_seconds=window_seconds,
                         now=_iso(moment))
    total, turns = 0.0, 0
    unpriced: list[str] = []
    unknown: list[str] = []
    quarantined: list[Quarantine] = []
    trees: list[str] = []
    for path in _root_files(directory):
        trees.append(str(path))
        try:
            tree = read_session_tree(path)
        except (MissingReaderError, SessionShapeError) as exc:
            unknown.append(f"{path}: {exc}")
            continue
        quarantined.extend(tree.quarantined)
        for leaf in tree.leaves:
            observed = _parse_ts(leaf.session_timestamp)
            if observed is None:
                continue
            age = (moment - observed).total_seconds()
            if not 0 <= age <= window_seconds:
                continue
            turns += 1
            if leaf.cost_usd is None:
                unpriced.append(leaf.invocation_id)
            else:
                total += leaf.cost_usd
    if unpriced:
        unknown.append(f"{len(unpriced)} row(s) unpriced")
    known = not unknown and not unpriced
    return LaneSpend(
        usd=round(total, 8) if known else None,
        turns=turns,
        unpriced=tuple(unpriced),
        unknown=tuple(unknown),
        quarantined=tuple(quarantined),
        trees=tuple(trees),
        window_seconds=window_seconds,
        now=_iso(moment),
    )


# --------------------------------------------------------------------------- #
# ``ingest-local`` — the v2 leaf rows the local store appends
# --------------------------------------------------------------------------- #
def store_path(store=None) -> Path:
    """The leaf store the ingest verb appends to (``~/.otto/accounting/usage.jsonl``)."""
    base = Path(store).expanduser() if store else DEFAULT_STORE.expanduser()
    return base if base.suffix == ".jsonl" else base / "usage.jsonl"


def _leaf_row(leaf: LeafUsage) -> dict[str, Any]:
    """One v2 leaf row for the store.

    The placement fields (``project``/``workspace``/``lane``/``task``) stay
    ``unknown`` until ``CA-3`` attributes a launch: never a guessed owner, and
    never a dropped row (``D6``). The row carries tokens and the reported
    provider/model, while the amount is OMP's own write-time one
    (``basis: omp_writetime``) until ``CA-5`` reprices it.
    """
    return schema.make_v2_row(
        invocation_id=leaf.invocation_id,
        run=leaf.root_session_id,
        actor=leaf.actor,
        host_binding="local",
        observed_at=leaf.session_timestamp,
        route="unknown",
        role=leaf.role,
        task="unknown",
        basis="runtime-observed",
        evidence=f"omp-session:{leaf.root_session_id}#{leaf.entry_id}",
        reasoning_effort=leaf.reasoning_effort,
        tokens={v2_key: leaf.tokens[v2_key] for _, _, v2_key in TOKEN_KEYS},
        provider=leaf.provider,
        model=leaf.model,
        project="unknown",
        workspace="unknown",
        lane="unknown",
        agent_type=leaf.role,
        root_session_id=leaf.root_session_id,
        entry_id=leaf.entry_id,
        session_timestamp=leaf.session_timestamp,
    )


def ingest_local(*, sessions_root=None, store=None, omp_version: str | None = None,
                 now: datetime | None = None) -> dict[str, Any]:
    """Walk every local session tree and append its leaf rows to the store.

    Idempotent: a row already recorded is skipped (the store dedupes on the
    canonical ``invocation_id``), so the ten-minute Relay sweep and a lane
    wake-exit can both run it without double-counting.
    """
    from otto import usage as usage_module

    sessions = Path(sessions_root).expanduser() if sessions_root \
        else DEFAULT_SESSIONS_ROOT.expanduser()
    target = store_path(store)
    moment = now or _now()
    trees = read_sessions(sessions, omp_version=omp_version)
    leaves = [leaf for tree in trees for leaf in tree.leaves]
    created, duplicates = 0, 0
    for leaf in leaves:
        result = usage_module.append_record(target, _leaf_row(leaf))
        created += 1 if result.created else 0
        duplicates += 0 if result.created else 1
    unpriced = [leaf.invocation_id for leaf in leaves if leaf.cost_usd is None]
    quarantined = [item.as_dict() for tree in trees for item in tree.quarantined]
    unknown = [reason for tree in trees for reason in tree.unknown]
    document = {
        "last_ingested_at": _stamp(moment),
        "store": str(target),
        "sessionsRoot": str(sessions),
        "ompVersion": omp_version or OMP_VERSION,
        "trees": len(trees),
        "files": sum(len(tree.files) for tree in trees),
        "leaves": len(leaves),
        "created": created,
        "duplicate": duplicates,
        "unpriced": unpriced,
        "unpriced_share": round(len(unpriced) / len(leaves), 6) if leaves else 0.0,
        "quarantined": quarantined,
        "unknown": unknown,
        "basis": BASIS_OMP_WRITETIME,
    }
    return document


# --------------------------------------------------------------------------- #
# CLI — ``otto accounting ingest-local`` / ``otto accounting session-usage``
# --------------------------------------------------------------------------- #
def add_arguments(commands) -> None:
    """Register ``otto accounting`` on the top-level subparser group."""
    accounting = commands.add_parser(
        "accounting", help="read local session trees into the local usage store (CA-2)",
        epilog=("Reads the OMP 17.4.0 session trees under the sessions root — the root "
                "transcript plus each nested subagent and __advisor JSONL — and appends "
                "one v2 leaf row per assistant message, deduped on the canonical "
                "invocation identity. Amounts are OMP's own write-time ones "
                "(basis: omp_writetime) until CA-5 reprices them; an unreadable tree or "
                "an unpriced row reads unknown, never $0.00."))
    verbs = accounting.add_subparsers(dest="accounting_command", required=True)
    ingest = verbs.add_parser(
        "ingest-local", help="read every local OMP session tree into the local store",
        epilog=("Idempotent: a tree already recorded is skipped, so the Relay sweep and "
                "a lane wake-exit can both run it without double-counting."))
    ingest.add_argument("--sessions", type=Path, default=None,
                        help=f"OMP sessions root (default: {DEFAULT_SESSIONS_ROOT})")
    ingest.add_argument("--store", type=Path, default=None,
                        help=f"local accounting store (default: {DEFAULT_STORE}/usage.jsonl)")
    ingest.add_argument("--json", action="store_true")
    usage = verbs.add_parser(
        "session-usage", help="read one session tree and print its exact rollup")
    usage.add_argument("session", type=Path,
                       help="a root session JSONL (its children and advisors are read too)")
    usage.add_argument("--json", action="store_true")


def run_command(args) -> int:
    """Run ``otto accounting``; ``1`` when a read failed loudly, else ``0``."""
    if args.accounting_command == "ingest-local":
        try:
            document = ingest_local(sessions_root=args.sessions, store=args.store)
        except (MissingReaderError, SessionShapeError) as exc:
            print(f"otto accounting ingest-local: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(document, indent=2, sort_keys=True))
            return 0
        print(f"otto accounting ingest-local: {document['leaves']} leaf row(s) from "
              f"{document['trees']} session tree(s) — {document['created']} appended, "
              f"{document['duplicate']} already recorded")
        print(f"  store: {document['store']} (basis: {document['basis']}, "
              f"omp {document['ompVersion']}, last_ingested_at "
              f"{document['last_ingested_at']})")
        if document["unpriced"]:
            print(f"  unknown: {len(document['unpriced'])} row(s) unpriced — never $0.00")
        for reason in document["unknown"]:
            print(f"  unknown: {reason}")
        return 0
    try:
        document = session_usage(args.session)
    except (MissingReaderError, SessionShapeError) as exc:
        print(f"otto accounting session-usage: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
        return 0
    cost = document["cost"]["total"]
    amount = "unknown" if cost is None else f"${cost:.4f}"
    print(f"otto accounting session-usage: {document['turns']} turn(s), "
          f"{document['tokens']['total']} token(s), {amount} "
          f"(basis: {BASIS_OMP_WRITETIME}, omp {document['ompVersion']})")
    print(f"  session: {document['sessionPath']} ({len(document['files'])} file(s))")
    if cost is None:
        print(f"  unknown: {len(document['unpriced'])} row(s) unpriced — never $0.00")
    for reason in document["unknown"]:
        print(f"  unknown: {reason}")
    return 0
