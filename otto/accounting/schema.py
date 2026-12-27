"""Accounting schemas for the local accounting leaf store (CA-1a.0).

This module is the one home for the shapes the local accounting store reads and
writes: the frozen HB-5 v1 row, the additive v2 leaf-usage row with its
canonical origin-lineage identity, the three-basis ``pricing.yaml`` schema and
the credit-pool schema. It is schema-only on purpose: it imports nothing from
the leased consumers (``otto.usage``, ``otto.config``, ``otto.hosts``), so the
schema can land, and be reviewed at ``RS1``, before those files are touched.

Two invariants run through every shape here:

* **Unknown is never zero.** A missing or deliberately unpriced amount is
  represented explicitly (``None``, or an ``unpriced: <reason>`` entry), never
  silently coerced to ``0``. An unpriced model is first-class and visible.
* **One row per attempt.** A copy, a fork or a retry of the same assistant
  message collapses to one identity, because the identity is the immutable
  origin-lineage ``(root_session_id, entry_id, session_timestamp)`` triple, not
  the file path a branched session happens to write it to.

The HB-5 v1 contract is frozen. Its field names, token keys and canonical
serialisation are reproduced here (``V1_*``) so a v2 store can validate v1 rows
*beside* v2 rows, and re-verify a v1 row byte-identically, without this module
depending on the v1 implementation. The bytes are the contract: :func:`read_row`
refuses to read a v1 row as v2, or a v2 row as v1.

The file syntax is YAML, but Otto ships no third-party parser. :func:`parse_pricing_yaml`
is a small, fail-closed reader for the documented subset (:ref:`pricing-subset`)
that this module's own ``pricing.template.yaml`` uses.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
from typing import Iterable, Mapping

# --------------------------------------------------------------------------- #
# Schema versions and rule keys
# --------------------------------------------------------------------------- #

#: The frozen HB-5 v1 store row.
SCHEMA_V1 = 1
#: The additive v2 leaf-usage row.
SCHEMA_V2 = 2
#: The ``pricing.yaml`` document schema.
PRICING_SCHEMA = 1
#: The dedupe rule v2 stores implement (per-file ``UNIQUE(session_file, entry_id)``
#: plus a cross-file skip of an ``(entry_id, session_timestamp)`` already seen in
#: the same root session).
FORK_DEDUPE_V1 = "fork_dedupe_v1"

# --------------------------------------------------------------------------- #
# Frozen HB-5 v1 contract
# --------------------------------------------------------------------------- #

V1_REQUIRED_FIELDS = (
    "invocation_id", "run", "actor", "host_binding", "observed_at",
    "route", "role", "task", "basis",
)
V1_OPTIONAL_FIELDS = (
    "reasoning_effort", "evidence", "tokens", "provider", "model", "override",
)
V1_EVENT_FIELDS = V1_REQUIRED_FIELDS + V1_OPTIONAL_FIELDS + ("supersedes",)
V1_STORED_FIELDS = V1_EVENT_FIELDS + ("schema", "event_id")
V1_TOKEN_KEYS = ("input", "output", "total")
V1_BASES = ("runtime-observed", "self-reported")

# --------------------------------------------------------------------------- #
# v2 leaf usage
# --------------------------------------------------------------------------- #

#: The immutable origin-lineage identity: an assistant message's ``entry_id``
#: and timestamp inside its root session. The pair is stable across a copy, a
#: fork or a retry of the same attempt; the file path is not.
V2_IDENTITY_FIELDS = ("root_session_id", "entry_id", "session_timestamp")

V2_LEAF_REQUIRED_FIELDS = (
    "invocation_id", "run", "actor", "host_binding", "observed_at",
    "route", "role", "task", "basis",
    "project", "workspace", "lane", "agent_type",
) + V2_IDENTITY_FIELDS
V2_LEAF_OPTIONAL_FIELDS = (
    "reasoning_effort", "evidence", "tokens", "provider", "model", "override",
)
V2_LEAF_EVENT_FIELDS = V2_LEAF_REQUIRED_FIELDS + V2_LEAF_OPTIONAL_FIELDS + ("supersedes",)
V2_LEAF_STORED_FIELDS = V2_LEAF_EVENT_FIELDS + ("schema", "event_id")

#: v2 records v1's ``input``/``output``/``total`` unchanged and adds the cache
#: and reasoning detail the fleet reader needs. ``cache_read`` and ``cache_write``
#: are disjoint from ``input``; ``reasoning`` is disjoint from ``input`` too, and
#: is a subset of ``output`` (see :data:`OUTPUT_INCLUDES_REASONING`).
V2_TOKEN_KEYS = V1_TOKEN_KEYS + ("cache_read", "cache_write", "reasoning")

#: A ledger's ``output`` count already contains its ``reasoning`` count, so an
#: engine prices reasoning once, inside output, and never adds it a second time.
#: The ``reasoning`` token key exists to record the split, not to add a charge.
OUTPUT_INCLUDES_REASONING = True

# --------------------------------------------------------------------------- #
# Pricing bases
# --------------------------------------------------------------------------- #

BASIS_PER_TOKEN = "per_token"
BASIS_CAPACITY_ENDPOINT = "capacity_endpoint"
BASIS_HOST_INTERVAL = "host_interval"
PRICING_BASES = (BASIS_PER_TOKEN, BASIS_CAPACITY_ENDPOINT, BASIS_HOST_INTERVAL)

#: The five disjoint ``per_token`` billing dimensions. ``reasoning`` is a
#: recorded split of ``output`` (never a second charge).
PER_TOKEN_UNITS = ("input", "output", "cache_read", "cache_write", "reasoning")

#: ``capacity_endpoint`` rates: a shared GPU-hour price plus the idle warm
#: capacity that is not attributable to any project.
CAPACITY_ENDPOINT_RATES = ("gpu_hour_usd", "idle_capacity_usd")

#: ``host_interval`` rates: an EC2 host-hour price, charged once per boot, plus
#: the EBS volume price that survives a stop.
HOST_INTERVAL_RATES = ("hour_usd", "ebs_gb_month_usd")

#: The one spelling for "we do not know this amount". It is never ``0``.
UNKNOWN = "unknown"

_PRICING_TOP_LEVEL = ("schema", "models", "credit_pools")
_ENTRY_KEYS = ("effective_from", "basis", "rates", "unpriced")
_POOL_REQUIRED = ("name", "basis", "balance_usd")
_POOL_OPTIONAL = ("currency", "expires_at")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@/+-]*$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class SchemaError(ValueError):
    """A record or document that does not match its declared schema."""


class PricingError(SchemaError):
    """A ``pricing.yaml`` document that must refuse or be reported."""


# --------------------------------------------------------------------------- #
# Canonical serialisation and identity
# --------------------------------------------------------------------------- #

def canonical_json(value) -> str:
    """The one canonical serialisation: sorted keys, compact, UTF-8 safe."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(text: str) -> str:
    """The lower-case hex SHA-256 of ``text`` encoded as UTF-8."""
    return sha256(text.encode("utf-8")).hexdigest()


def event_id(fields: Mapping) -> str:
    """``sha256(canonical JSON)`` of a normalised event, as v1 defines it."""
    return digest(canonical_json(dict(fields)))


def canonical_invocation_id(*, root_session_id, entry_id, session_timestamp) -> str:
    """The canonical ``invocation_id`` for one origin-lineage identity.

    A copy, a fork or a retry of the same assistant message collapses to this
    one id, because it is derived from the immutable
    ``(root_session_id, entry_id, session_timestamp)`` triple rather than from
    the file that happens to contain the line.
    """
    payload = {
        "root_session_id": _text(root_session_id, "root_session_id"),
        "entry_id": _text(entry_id, "entry_id"),
        "session_timestamp": _timestamp(session_timestamp, "session_timestamp"),
    }
    return digest(canonical_json(payload))


def lineage_key(record: Mapping) -> tuple:
    """The ``(root_session_id, entry_id, session_timestamp)`` identity of a row."""
    return tuple(_text(record.get(name), name) for name in V2_IDENTITY_FIELDS)


def lineage_matches(first: Mapping, second: Mapping) -> bool:
    """Whether two rows share one origin-lineage identity (the dedupe predicate)."""
    return lineage_key(first) == lineage_key(second)


def content_fingerprint(record: Mapping) -> str:
    """A fingerprint of a row's content, ignoring its identity and envelope.

    A collision whose identity matches but whose fingerprint differs is
    *divergent*: it is quarantined and reported loudly rather than silently
    summed (the ``fork_dedupe_v1`` rule).
    """
    skip = set(V2_IDENTITY_FIELDS) | {"schema", "event_id", "invocation_id"}
    return digest(canonical_json({k: record[k] for k in sorted(record) if k not in skip}))


# --------------------------------------------------------------------------- #
# Scalars
# --------------------------------------------------------------------------- #

def _text(value, where, *, required=True):
    if value is None:
        if required:
            raise SchemaError(f"{where} is required")
        return None
    if not isinstance(value, str) or not value.strip():
        raise SchemaError(f"{where} must be a non-empty string")
    if _CONTROL.search(value):
        raise SchemaError(f"{where} contains control characters")
    return value.strip()


def _timestamp(value, where):
    text = _text(value, where)
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        raise SchemaError(f"{where} must be an ISO 8601 timestamp: {text!r}") from None
    return text


def _count(value, where):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise SchemaError(f"{where} must be a non-negative integer")
    return value


def _amount(value, where):
    """A non-negative amount, or ``None`` for the explicit ``unknown`` spelling."""
    if value is None or (isinstance(value, str) and value.strip().lower() == UNKNOWN):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise SchemaError(f"{where} must be a non-negative number or {UNKNOWN!r}")
    amount = float(value)
    if not math.isfinite(amount):
        raise SchemaError(f"{where} must be a finite number or {UNKNOWN!r}")
    return amount


def _tokens(value, keys, where):
    if value is None:
        return None
    if not isinstance(value, Mapping) or not value:
        raise SchemaError(f"{where} must be a non-empty object")
    unknown = sorted(set(value) - set(keys))
    if unknown:
        raise SchemaError(f"{where}: unknown token field(s): {', '.join(unknown)}")
    return {key: _count(value[key], f"{where}.{key}") for key in keys if key in value}


def _version(record, expected, where):
    schema = record.get("schema")
    if isinstance(schema, bool) or schema != expected:
        raise SchemaError(f"{where}: unsupported schema {schema!r}")
    return schema


def _closed(record, allowed, where, *, required=()):
    if not isinstance(record, Mapping):
        raise SchemaError(f"{where} must be a JSON object")
    unknown = sorted(set(record) - set(allowed))
    if unknown:
        raise SchemaError(f"{where}: unknown field(s): {', '.join(unknown)}")
    missing = sorted(set(required) - set(record))
    if missing:
        raise SchemaError(f"{where}: missing field(s): {', '.join(missing)}")


# --------------------------------------------------------------------------- #
# v1 rows (frozen) and v2 rows
# --------------------------------------------------------------------------- #

def validate_v1_row(row) -> dict:
    """Verify one stored HB-5 v1 row byte-identically, or raise :class:`SchemaError`.

    The produced dict is the normalised event plus ``schema`` and ``event_id``;
    its canonical serialisation is the frozen v1 bytes.
    """
    _closed(row, V1_STORED_FIELDS, "v1 usage row", required=V1_STORED_FIELDS)
    _version(row, SCHEMA_V1, "v1 usage row")
    normalised = _normalise_v1(row)
    if row["event_id"] != event_id(normalised):
        raise SchemaError("v1 usage row: event_id does not match record content")
    return {"schema": SCHEMA_V1, "event_id": row["event_id"], **normalised}


def _normalise_v1(record) -> dict:
    basis = _text(record.get("basis"), "basis")
    if basis not in V1_BASES:
        raise SchemaError(f"basis must be one of {', '.join(V1_BASES)}: {basis!r}")
    if basis == "runtime-observed" and not _text(record.get("evidence"), "evidence",
                                                 required=False):
        raise SchemaError("runtime-observed basis requires an evidence receipt/reference")
    normalised = {name: _text(record.get(name), name)
                  for name in V1_REQUIRED_FIELDS if name != "observed_at"}
    normalised["observed_at"] = _timestamp(record.get("observed_at"), "observed_at")
    normalised["reasoning_effort"] = (
        _text(record.get("reasoning_effort"), "reasoning_effort", required=False) or "unknown")
    normalised["evidence"] = _text(record.get("evidence"), "evidence", required=False)
    normalised["tokens"] = _tokens(record.get("tokens"), V1_TOKEN_KEYS, "tokens")
    for name in ("provider", "model", "override"):
        normalised[name] = _text(record.get(name), name, required=False)
    normalised["supersedes"] = _supersedes(record.get("supersedes"))
    return normalised


def _supersedes(value):
    if value is None:
        return None
    if not isinstance(value, str) or not _HEX64.match(value):
        raise SchemaError("supersedes must be a prior event ID")
    return value


def validate_v2_row(row) -> dict:
    """Verify one stored v2 leaf-usage row, or raise :class:`SchemaError`.

    The canonical ``invocation_id`` must equal the origin-lineage identity of
    the row, so a divergent copy cannot masquerade as the original attempt.
    """
    _closed(row, V2_LEAF_STORED_FIELDS, "v2 leaf row", required=V2_LEAF_STORED_FIELDS)
    _version(row, SCHEMA_V2, "v2 leaf row")
    normalised = _normalise_v2(row)
    if row["event_id"] != event_id(normalised):
        raise SchemaError("v2 leaf row: event_id does not match record content")
    return {"schema": SCHEMA_V2, "event_id": row["event_id"], **normalised}


def _normalise_v2(record) -> dict:
    basis = _text(record.get("basis"), "basis")
    if basis not in V1_BASES:
        raise SchemaError(f"basis must be one of {', '.join(V1_BASES)}: {basis!r}")
    if basis == "runtime-observed" and not _text(record.get("evidence"), "evidence",
                                                 required=False):
        raise SchemaError("runtime-observed basis requires an evidence receipt/reference")
    normalised = {name: _text(record.get(name), name)
                  for name in V2_LEAF_REQUIRED_FIELDS
                  if name not in ("observed_at", "session_timestamp")}
    normalised["observed_at"] = _timestamp(record.get("observed_at"), "observed_at")
    normalised["session_timestamp"] = _timestamp(record.get("session_timestamp"),
                                                 "session_timestamp")
    expected = canonical_invocation_id(
        root_session_id=normalised["root_session_id"],
        entry_id=normalised["entry_id"],
        session_timestamp=normalised["session_timestamp"])
    if normalised["invocation_id"] != expected:
        raise SchemaError(
            "v2 leaf row: invocation_id is not the origin-lineage identity of the row")
    normalised["reasoning_effort"] = (
        _text(record.get("reasoning_effort"), "reasoning_effort", required=False) or "unknown")
    normalised["evidence"] = _text(record.get("evidence"), "evidence", required=False)
    normalised["tokens"] = _tokens(record.get("tokens"), V2_TOKEN_KEYS, "tokens")
    for name in ("provider", "model", "override"):
        normalised[name] = _text(record.get(name), name, required=False)
    normalised["supersedes"] = _supersedes(record.get("supersedes"))
    return normalised


def make_v2_row(**fields) -> dict:
    """Build one normalised v2 leaf row ready for append, or raise.

    ``invocation_id`` is computed from the identity fields when omitted; when
    supplied it must already match them. ``observed_at`` defaults to now, as it
    does for a v1 record.
    """
    unknown = sorted(set(fields) - set(V2_LEAF_EVENT_FIELDS))
    if unknown:
        raise SchemaError(f"v2 leaf row: unknown field(s): {', '.join(unknown)}")
    identity = {name: fields.get(name) for name in V2_IDENTITY_FIELDS}
    if not fields.get("observed_at"):
        fields["observed_at"] = datetime.now(timezone.utc).isoformat()
    if not fields.get("invocation_id"):
        fields["invocation_id"] = canonical_invocation_id(
            root_session_id=identity["root_session_id"],
            entry_id=identity["entry_id"],
            session_timestamp=identity["session_timestamp"])
    normalised = _normalise_v2(fields)
    return {"schema": SCHEMA_V2, "event_id": event_id(normalised), **normalised}


def detect_schema(row) -> int:
    """The declared schema of a stored row (1 or 2), or a refusal."""
    if not isinstance(row, Mapping):
        raise SchemaError("accounting row must be a JSON object")
    schema = row.get("schema")
    if isinstance(schema, bool) or schema not in (SCHEMA_V1, SCHEMA_V2):
        raise SchemaError(f"unsupported accounting schema {schema!r}")
    return schema


def read_row(row) -> tuple[int, dict]:
    """Dispatch on the declared schema, refusing a cross-version read.

    A v1 row cannot be read as v2, and a v2 row cannot be read as v1: each
    reader refuses the other's fields rather than silently dropping them.
    """
    schema = detect_schema(row)
    if schema == SCHEMA_V1:
        return SCHEMA_V1, validate_v1_row(row)
    return SCHEMA_V2, validate_v2_row(row)


# --------------------------------------------------------------------------- #
# pricing.yaml — the document subset
# --------------------------------------------------------------------------- #
# Documented subset, deliberately fail-closed. Supported: full-line ``#``
# comments and blank lines, block mappings ``key: value``, block sequences
# ``- value`` (including ``- key: value`` that opens a mapping), nested blocks
# by indentation, and single-line scalars (bare, single- or double-quoted,
# ``true``/``false``, ``null``/``~``, integers and floats). Refused: tabs,
# duplicate keys, inconsistent indentation, inline flow collections
# (``[a, b]`` / ``{a: b}``), anchors, aliases and multi-line scalars.

def _scalar(text: str, line: int):
    value = text.strip()
    if value[:1] in ("'", '"'):
        quote = value[0]
        if len(value) < 2 or value[-1] != quote:
            raise PricingError(f"unterminated {quote} string at line {line}")
        body = value[1:-1]
        return body.replace("''", "'") if quote == "'" else _unescape(body, line)
    if value[:1] in ("&", "*", "!"):
        raise PricingError(f"anchors, aliases and tags are not supported (line {line})")
    if value == "[]":
        return []
    if value == "{}":
        return {}
    if value[:1] in ("[", "{"):
        raise PricingError(f"inline flow collections are not supported (line {line})")
    lowered = value.lower()
    if lowered in ("null", "~", ""):
        return None
    if lowered in ("true", "false"):
        return lowered == "true"
    if re.fullmatch(r"[-+]?\d+", value):
        return int(value)
    if re.fullmatch(r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?", value):
        return float(value)
    if _CONTROL.search(value):
        raise PricingError(f"control character in value at line {line}")
    return value


def _unescape(text: str, line: int) -> str:
    out, index = [], 0
    while index < len(text):
        char = text[index]
        if char != "\\":
            out.append(char)
            index += 1
            continue
        index += 1
        if index >= len(text):
            raise PricingError(f"dangling escape at line {line}")
        escape = text[index]
        out.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/"}.get(escape, escape))
        index += 1
    return "".join(out)


def _tokenize(text: str) -> list[tuple[int, str]]:
    tokens: list[tuple[int, str]] = []
    for line, raw in enumerate(text.splitlines(), 1):
        if "\t" in raw:
            raise PricingError(f"tab character at line {line}: pricing.yaml uses spaces")
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if stripped.startswith("- ") or stripped == "-":
            tokens.append((indent, ""))
            rest = stripped[1:].strip()
            if rest:
                tokens.append((indent + 2, rest))
        else:
            tokens.append((indent, stripped))
    return tokens


def _scalar_token(text: str, line: int):
    """A mapping value: a scalar, or ``None`` for an empty block opener."""
    if text == "":
        return None
    return _scalar(text, line)


def _block(tokens: list[tuple[int, str]], index: int, indent: int):
    is_sequence = tokens[index][1] == ""
    container = [] if is_sequence else {}
    step = None
    while index < len(tokens):
        line_indent, text = tokens[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            raise PricingError(f"inconsistent indentation at entry {index + 1}")
        if (text == "") != is_sequence:
            raise PricingError("cannot mix a mapping and a sequence at one level")
        if step is None:
            step = line_indent
        index += 1
        if is_sequence:
            if index < len(tokens) and tokens[index][0] > indent:
                value, index = _block(tokens, index, tokens[index][0])
            else:
                value = None
            container.append(value)
            continue
        key, colon, rest = text.partition(":")
        key = key.strip()
        if not colon or not _KEY.match(key):
            raise PricingError(f"expected 'key: value' at entry {index}")
        if key in container:
            raise PricingError(f"duplicate key {key!r} at entry {index}")
        value_text = rest.strip()
        if "#" in value_text and not value_text.startswith(("'", '"')):
            value_text = value_text.split("#", 1)[0].strip()
        if value_text == "" and index < len(tokens) and tokens[index][0] > indent:
            value, index = _block(tokens, index, tokens[index][0])
        else:
            value = _scalar_token(value_text, index)
        container[key] = value
    return container, index


def parse_pricing_yaml(text: str) -> dict:
    """Parse the documented ``pricing.yaml`` subset into plain dicts and lists."""
    if not isinstance(text, str):
        raise PricingError("pricing document must be YAML text")
    tokens = _tokenize(text)
    if not tokens:
        raise PricingError("pricing document is empty")
    value, index = _block(tokens, 0, tokens[0][0])
    if index != len(tokens):
        raise PricingError(f"trailing content at entry {index + 1}")
    if not isinstance(value, dict):
        raise PricingError("pricing document must be a mapping")
    return value


# --------------------------------------------------------------------------- #
# pricing.yaml — the schema
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class RateEntry:
    """One append-only ``effective_from`` entry for a model."""

    model: str
    effective_from: str
    basis: str
    rates: Mapping[str, float] | None = None
    reason: str | None = None

    @property
    def unpriced(self) -> bool:
        return self.rates is None

    @property
    def effective_at(self) -> datetime:
        text = self.effective_from
        candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        moment = datetime.fromisoformat(candidate)
        return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class CreditPool:
    """One credit pool.

    ``balance_usd`` is ``None`` when the balance is ``unknown`` — never ``0``.
    """

    name: str
    basis: str
    balance_usd: float | None
    currency: str = "USD"
    expires_at: str | None = None


@dataclass(frozen=True)
class Pricing:
    """A validated ``pricing.yaml`` document, with its hash-equals-version."""

    schema: int
    version: str
    models: Mapping[str, tuple]
    credit_pools: tuple

    def rate_for(self, model: str, *, at=None) -> RateEntry:
        """The entry in force for ``model`` at ``at`` (default: now, UTC).

        A model the document does not cover, or one with no entry effective yet,
        is a refusal — never an implicit ``$0``.
        """
        entries = self.models.get(model)
        if not entries:
            raise PricingError(f"no pricing entry for model {model!r}")
        moment = at or datetime.now(timezone.utc)
        if isinstance(moment, str):
            moment = datetime.fromisoformat(
                moment[:-1] + "+00:00" if moment.endswith(("Z", "z")) else moment)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        eligible = [entry for entry in entries if entry.effective_at <= moment]
        if not eligible:
            raise PricingError(
                f"no pricing entry for model {model!r} effective at {moment.isoformat()}")
        return eligible[-1]


def _rate_payload(basis: str, rates, where: str) -> Mapping[str, float] | None:
    if rates is None:
        return None
    if not isinstance(rates, Mapping) or not rates:
        raise PricingError(f"{where}: rates must be a non-empty object")
    if basis == BASIS_PER_TOKEN:
        allowed, required = PER_TOKEN_UNITS, ()
    elif basis == BASIS_CAPACITY_ENDPOINT:
        allowed, required = CAPACITY_ENDPOINT_RATES, CAPACITY_ENDPOINT_RATES
    elif basis == BASIS_HOST_INTERVAL:
        allowed, required = HOST_INTERVAL_RATES, ("hour_usd",)
    else:
        raise PricingError(f"{where}: unknown basis {basis!r}; expected one of "
                           + ", ".join(PRICING_BASES))
    unknown = sorted(set(rates) - set(allowed))
    if unknown:
        raise PricingError(f"{where}: rate(s) not valid for {basis}: {', '.join(unknown)}")
    missing = sorted(set(required) - set(rates))
    if missing:
        raise PricingError(f"{where}: {basis} requires {', '.join(missing)}")
    return {key: _amount(rates[key], f"{where}.{key}") for key in sorted(rates)}


def _entry(model: str, raw, where: str) -> RateEntry:
    _closed(raw, _ENTRY_KEYS, where)
    effective_from = _timestamp(raw.get("effective_from"), f"{where}.effective_from")
    has_rates, has_reason = "rates" in raw, "unpriced" in raw
    if has_rates == has_reason:
        raise PricingError(f"{where}: exactly one of 'rates' or 'unpriced' is required")
    if has_reason:
        reason = _text(raw["unpriced"], f"{where}.unpriced")
        return RateEntry(model, effective_from, UNKNOWN, None, reason)
    basis = _text(raw.get("basis"), f"{where}.basis")
    rates = _rate_payload(basis, raw["rates"], where)
    return RateEntry(model, effective_from, basis, rates, None)


def _pools(raw, where: str) -> tuple:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise PricingError(f"{where} must be a list")
    pools, seen = [], set()
    for index, item in enumerate(raw):
        spot = f"{where}[{index}]"
        _closed(item, _POOL_REQUIRED + _POOL_OPTIONAL, spot, required=_POOL_REQUIRED)
        name = _text(item.get("name"), f"{spot}.name")
        if name in seen:
            raise PricingError(f"{spot}: duplicate credit pool {name!r}")
        seen.add(name)
        basis = _text(item.get("basis"), f"{spot}.basis")
        if basis not in PRICING_BASES:
            raise PricingError(f"{spot}.basis: unknown basis {basis!r}")
        currency = _text(item.get("currency", "USD"), f"{spot}.currency")
        if len(currency) != 3 or not currency.isalpha():
            raise PricingError(f"{spot}.currency must be a 3-letter code")
        expires = (_timestamp(item["expires_at"], f"{spot}.expires_at")
                   if item.get("expires_at") is not None else None)
        pools.append(CreditPool(name, basis, _amount(item.get("balance_usd"),
                                                     f"{spot}.balance_usd"),
                                currency.upper(), expires))
    return tuple(sorted(pools, key=lambda pool: pool.name))


def validate_pricing(data) -> Pricing:
    """Validate a parsed ``pricing.yaml`` document, or raise :class:`PricingError`."""
    try:
        return _validate_pricing(data)
    except PricingError:
        raise
    except SchemaError as exc:
        # A shape refusal inside the document is still a pricing refusal.
        raise PricingError(str(exc)) from None


def _validate_pricing(data) -> Pricing:
    _closed(data, _PRICING_TOP_LEVEL, "pricing document")
    if data.get("schema") != PRICING_SCHEMA or isinstance(data.get("schema"), bool):
        raise PricingError(f"pricing document: unsupported schema {data.get('schema')!r}")
    raw_models = data.get("models")
    if not isinstance(raw_models, Mapping) or not raw_models:
        raise PricingError("pricing document: 'models' must be a non-empty mapping")
    models = {}
    for model in sorted(raw_models):
        _text(model, "model id")
        entries = raw_models[model]
        if not isinstance(entries, list) or not entries:
            raise PricingError(f"models.{model}: must be a non-empty list of entries")
        parsed = [_entry(model, item, f"models.{model}[{index}]")
                  for index, item in enumerate(entries)]
        moments = [entry.effective_at for entry in parsed]
        if moments != sorted(moments):
            raise PricingError(f"models.{model}: entries must be ordered by effective_from")
        if len(set(moments)) != len(moments):
            raise PricingError(f"models.{model}: duplicate effective_from entry")
        models[model] = tuple(parsed)
    pools = _pools(data.get("credit_pools"), "credit_pools")
    return Pricing(PRICING_SCHEMA, pricing_version(data), models, pools)


def load_pricing(data) -> Pricing:
    """Validate a document supplied as a mapping or as ``pricing.yaml`` text."""
    if isinstance(data, str):
        data = parse_pricing_yaml(data)
    return validate_pricing(data)


def pricing_version(data) -> str:
    """The document hash. The hash *is* the version: equal hash, equal policy."""
    if isinstance(data, str):
        data = parse_pricing_yaml(data)
    return digest(canonical_json(data))


def check_no_past_edits(previous, current, *, now=None) -> None:
    """Refuse an edit to any entry already effective at ``now`` (append-only).

    A rate change is a new ``effective_from`` entry. An entry dated in the
    future may still be corrected or removed before it takes effect.
    """
    before, after = load_pricing(previous), load_pricing(current)
    moment = now or datetime.now(timezone.utc)
    if isinstance(moment, str):
        moment = datetime.fromisoformat(
            moment[:-1] + "+00:00" if moment.endswith(("Z", "z")) else moment)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    for model, entries in before.models.items():
        kept = {entry.effective_from: entry for entry in after.models.get(model, ())}
        for entry in entries:
            if entry.effective_at > moment:
                continue
            replacement = kept.get(entry.effective_from)
            if replacement is None:
                raise PricingError(
                    f"pricing is append-only: model {model!r} drops effective entry "
                    f"{entry.effective_from}")
            if replacement != entry:
                raise PricingError(
                    f"pricing is append-only: model {model!r} changes past entry "
                    f"{entry.effective_from}; add a new effective_from entry instead")


def seed_pricing(models: Iterable[str], *, reason: str = "rate not confirmed") -> dict:
    """A seed document covering ``models``, each entry explicitly ``unpriced``.

    Coverage is the fix for the ``$0`` blind spot: every routed model is named,
    and an unknown rate is visible as ``unpriced: <reason>`` rather than quietly
    priced at zero. A caller replaces an entry with a ``rates`` entry once the
    rate is confirmed, using a new ``effective_from``.
    """
    entries = {}
    for model in sorted(dict.fromkeys(models)):
        entries[_text(model, "model id")] = [
            {"effective_from": "1970-01-01T00:00:00Z", "unpriced": reason}
        ]
    return {"schema": PRICING_SCHEMA, "models": entries,
            "credit_pools": []}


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


