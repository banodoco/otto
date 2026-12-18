"""S3 brief and checkpoint-manifest parity helpers (chunk C3).

A worker brief that is too large for the fleet function's 3000-byte prompt cap
is carried to S3 as an ``s3://bucket/key`` URL instead, and a ``--session-dir``
JSONL is compared against a manifest synced from S3. This module supplies the
pure, standard-library half of that transport: it computes a brief's SHA-256,
builds and parses its URL form, fetches it through an **injected** callable
while verifying the digest, and compares a local session manifest against a
remote one.

There is deliberately no boto3, no botocore, no endpoint, no account id, no ARN
and no credential here. The only thing that could touch the network is the
``fetch`` callable a caller passes to :func:`fetch_brief`; every other helper is
pure, so ``MODE == "offline"`` holds until a deployment injects a real client at
the paid gate. Module import makes no call.

Record shape: a session checkpoint line is one JSON object per line, exactly the
shape ``scripts/lane_checkpoint.py`` prints (``json.dumps`` of a flat, stringly
addressed record). Each checkpoint record names itself (``name``) and carries the
``sha256`` and ``size`` of the bytes it refers to; that triple is one manifest
entry.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence, Tuple

#: The largest brief, in UTF-8 bytes, the fleet function accepts as a prompt.
#: A larger brief is carried as an ``s3://`` URL; parity means the URL form
#: round-trips the brief up to and beyond this bound.
BRIEF_LIMIT_BYTES = 3000

#: No cloud call is made unless a caller injects a real ``fetch`` callable.
MODE = "offline"

_S3_SCHEME = "s3://"
_BUCKET_PATTERN = re.compile(r"\A[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]\Z")
_SHA256_PATTERN = re.compile(r"\A[0-9a-f]{64}\Z")


class ParityError(Exception):
    """Base refusal for the parity helpers."""

    code = "parity-error"


class S3UrlError(ParityError):
    """A value is not a well-formed ``s3://bucket/key`` URL."""

    code = "s3-url-error"


class DigestMismatch(ParityError):
    """Fetched bytes hash to a different digest than the one expected."""

    code = "digest-mismatch"

    def __init__(self, expected: str, actual: str) -> None:
        super().__init__(
            f"fetched brief digest {actual} does not match expected {expected}"
        )
        self.expected = expected
        self.actual = actual


class ManifestError(ParityError):
    """A checkpoint manifest is malformed."""

    code = "manifest-error"


def _as_bytes(data: Any, field_name: str) -> bytes:
    if isinstance(data, str):
        return data.encode("utf-8")
    if isinstance(data, (bytes, bytearray, memoryview)):
        return bytes(data)
    raise TypeError(f"{field_name} must be str or bytes, not {type(data).__name__}")


def sha256_hex(data: Any) -> str:
    """Return the lowercase-hex SHA-256 of ``data``'s UTF-8/raw bytes."""

    return hashlib.sha256(_as_bytes(data, "data")).hexdigest()


def brief_bytes(brief: Any) -> bytes:
    """Return a brief's payload bytes (``str`` is UTF-8 encoded)."""

    return _as_bytes(brief, "brief")


def brief_sha256(brief: Any) -> str:
    """Return the lowercase-hex SHA-256 of a brief's bytes."""

    return hashlib.sha256(brief_bytes(brief)).hexdigest()


def exceeds_prompt_limit(brief: Any) -> bool:
    """Whether a brief is too large to carry inline as a fleet prompt."""

    return len(brief_bytes(brief)) > BRIEF_LIMIT_BYTES


def _valid_sha256(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not _SHA256_PATTERN.match(value):
        raise ParityError(f"{field_name} must be 64 lowercase hex characters")
    return value


@dataclass(frozen=True)
class S3Location:
    """A parsed ``s3://bucket/key`` location."""

    bucket: str
    key: str

    def __str__(self) -> str:
        return build_s3_url(self.bucket, self.key)


def build_s3_url(bucket: Any, key: Any) -> str:
    """Return the ``s3://bucket/key`` URL form for a bucket and key."""

    if not isinstance(bucket, str) or not _BUCKET_PATTERN.match(bucket):
        raise S3UrlError("bucket must be a lowercase S3 bucket name")
    if not isinstance(key, str) or not key or key.startswith("/"):
        raise S3UrlError("key must be a non-empty relative path")
    if any(part in ("", ".", "..") for part in key.rstrip("/").split("/")):
        raise S3UrlError("key must not contain empty or dotted path segments")
    if any(ch.isspace() for ch in key) or "?" in key or "#" in key:
        raise S3UrlError("key must not contain whitespace, '?' or '#'")
    return f"{_S3_SCHEME}{bucket}/{key}"


def parse_s3_url(url: Any) -> S3Location:
    """Parse an ``s3://bucket/key`` URL into its parts, refusing anything else."""

    if not isinstance(url, str) or not url.startswith(_S3_SCHEME):
        raise S3UrlError("URL must start with s3://")
    remainder = url[len(_S3_SCHEME):]
    bucket, separator, key = remainder.partition("/")
    if not separator or not key:
        raise S3UrlError("URL must be s3://bucket/key")
    # Reuse the builder's validators so the round-trip is exact.
    return S3Location(bucket, key) if build_s3_url(bucket, key) == url else _reject(url)


def _reject(url: str) -> S3Location:
    raise S3UrlError(f"not a canonical s3 URL: {url!r}")


def brief_url(bucket: Any, key: Any) -> str:
    """The URL a brief is fetched from."""

    return build_s3_url(bucket, key)


def fetch_brief(
    url: Any,
    expected_sha256: Any,
    *,
    fetch: Callable[[str], bytes],
) -> bytes:
    """Fetch a brief through ``fetch`` and verify it against ``expected_sha256``.

    ``fetch`` is the only thing that may touch the network; this helper is inert
    offline. It calls ``fetch`` exactly once, hashes the returned bytes and
    refuses a mismatch by raising :class:`DigestMismatch` (the offending bytes
    are discarded), so a corrupted or substituted object never reaches the
    worker as if it were the expected brief.
    """

    target = str(url)
    if not callable(fetch):
        raise ParityError("fetch must be a callable taking the URL")
    expected = _valid_sha256(
        expected_sha256.lower() if isinstance(expected_sha256, str) else expected_sha256,
        "expected_sha256",
    )
    data = fetch(target)
    if data is None:
        raise ParityError("fetch returned no bytes")
    payload = _as_bytes(data, "fetched brief")
    actual = hashlib.sha256(payload).hexdigest()
    if actual != expected:
        raise DigestMismatch(expected=expected, actual=actual)
    return payload


# ---------------------------------------------------------------------------
# Checkpoint manifest parity
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ManifestEntry:
    """One checkpoint: its name and the digest and size of its bytes."""

    name: str
    size: int
    sha256: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ManifestError("manifest entry name must be a non-empty string")
        if isinstance(self.size, bool) or not isinstance(self.size, int) or self.size < 0:
            raise ManifestError("manifest entry size must be a non-negative integer")
        _valid_sha256(self.sha256, "manifest entry sha256")

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "size": self.size, "sha256": self.sha256}


def manifest_entry(name: Any, data: Any) -> ManifestEntry:
    """Build one manifest entry from a checkpoint's name and payload bytes."""

    if not isinstance(name, str) or not name:
        raise ManifestError("checkpoint name must be a non-empty string")
    payload = _as_bytes(data, "checkpoint payload")
    return ManifestEntry(name=name, size=len(payload), sha256=hashlib.sha256(payload).hexdigest())


def build_manifest(checkpoints: Iterable[Tuple[str, Any]]) -> Tuple[ManifestEntry, ...]:
    """Build a manifest, one entry per ``(name, payload)`` checkpoint, name-sorted.

    A duplicate checkpoint name is refused: a manifest must name each checkpoint
    once, or parity could hide a rewrite behind a second entry.
    """

    entries: dict[str, ManifestEntry] = {}
    for name, data in checkpoints:
        if name in entries:
            raise ManifestError(f"duplicate checkpoint name: {name!r}")
        entries[name] = manifest_entry(name, data)
    return tuple(entries[name] for name in sorted(entries))


def _entry_from_record(record: Any, source: str) -> ManifestEntry:
    if not isinstance(record, Mapping):
        raise ManifestError(f"{source}: manifest record must be an object")
    try:
        name = record["name"]
        size = record["size"]
        digest = record["sha256"]
    except KeyError as exc:
        raise ManifestError(f"{source}: manifest record missing {exc.args[0]!r}") from None
    if isinstance(size, bool) or not isinstance(size, int):
        raise ManifestError(f"{source}: size must be an integer")
    return ManifestEntry(name=name, size=size, sha256=str(digest).lower())


def parse_manifest(payload: Any) -> Tuple[ManifestEntry, ...]:
    """Parse a remote manifest payload into entries, name-sorted.

    The payload is either a JSON object ``{"entries": [...]}`` or a bare JSON
    list of ``{"name", "size", "sha256"}`` records; ``bytes``/``str`` payloads
    are decoded as JSON first.
    """

    if isinstance(payload, (bytes, bytearray, memoryview)):
        payload = bytes(payload).decode("utf-8")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ManifestError(f"manifest is not valid JSON: {exc}") from None
    if isinstance(payload, Mapping):
        if "entries" not in payload:
            raise ManifestError("manifest object must carry an 'entries' list")
        records = payload["entries"]
    else:
        records = payload
    if not isinstance(records, Sequence) or isinstance(records, (str, bytes)):
        raise ManifestError("manifest entries must be a list")
    entries: dict[str, ManifestEntry] = {}
    for index, record in enumerate(records):
        entry = _entry_from_record(record, f"entries[{index}]")
        if entry.name in entries:
            raise ManifestError(f"duplicate manifest entry: {entry.name!r}")
        entries[entry.name] = entry
    return tuple(entries[name] for name in sorted(entries))


def render_manifest(entries: Iterable[ManifestEntry], *, schema_version: int = 1) -> str:
    """Render entries as the canonical manifest JSON a sync would upload."""

    ordered = sorted(entries, key=lambda entry: entry.name)
    document = {"schema_version": schema_version, "entries": [e.as_dict() for e in ordered]}
    return json.dumps(document, sort_keys=True, separators=(",", ":"))


def _iter_jsonl_lines(path: Path) -> Iterator[str]:
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ManifestError(f"{path.name}:{number}: not valid JSON: {exc}") from None
        yield record


def read_session_manifest(session_dir: Any) -> Tuple[ManifestEntry, ...]:
    """Read every checkpoint record under a ``--session-dir`` as a local manifest.

    Each ``*.jsonl`` file supplies one record per non-blank, non-comment line,
    the JSON-per-line shape ``scripts/lane_checkpoint.py`` emits. Files are read
    in sorted order so the result is deterministic; duplicate names are refused.
    """

    directory = Path(session_dir)
    if not directory.is_dir():
        raise ManifestError(f"session directory not found: {directory}")
    entries: dict[str, ManifestEntry] = {}
    for path in sorted(directory.glob("*.jsonl")):
        for record in _iter_jsonl_lines(path):
            entry = _entry_from_record(record, f"{path.name}")
            if entry.name in entries:
                raise ManifestError(f"duplicate checkpoint in session: {entry.name!r}")
            entries[entry.name] = entry
    return tuple(entries[name] for name in sorted(entries))


@dataclass(frozen=True)
class ManifestParity:
    """The three ways a local session can differ from the remote manifest."""

    missing: Tuple[str, ...]
    extra: Tuple[str, ...]
    mismatched: Tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not (self.missing or self.extra or self.mismatched)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "missing": list(self.missing),
            "extra": list(self.extra),
            "mismatched": list(self.mismatched),
        }


def compare_manifests(
    local: Iterable[ManifestEntry],
    remote: Iterable[ManifestEntry],
) -> ManifestParity:
    """Compare a local manifest against a remote one.

    - ``missing``  — named by the remote manifest but absent locally;
    - ``extra``    — present locally but not named by the remote manifest;
    - ``mismatched`` — present in both, but digest or size differs.

    Every list is name-sorted so the report is stable.
    """

    local_map = {entry.name: entry for entry in local}
    remote_map = {entry.name: entry for entry in remote}
    missing = sorted(name for name in remote_map if name not in local_map)
    extra = sorted(name for name in local_map if name not in remote_map)
    mismatched = sorted(
        name
        for name in local_map.keys() & remote_map.keys()
        if local_map[name].sha256 != remote_map[name].sha256
        or local_map[name].size != remote_map[name].size
    )
    return ManifestParity(
        missing=tuple(missing), extra=tuple(extra), mismatched=tuple(mismatched)
    )


def compare_session_dir(session_dir: Any, remote_manifest: Any) -> ManifestParity:
    """Compare a ``--session-dir``'s JSONL against a remote manifest payload."""

    return compare_manifests(read_session_manifest(session_dir), parse_manifest(remote_manifest))


__all__ = [
    "BRIEF_LIMIT_BYTES",
    "MODE",
    "ParityError",
    "S3UrlError",
    "DigestMismatch",
    "ManifestError",
    "S3Location",
    "ManifestEntry",
    "ManifestParity",
    "sha256_hex",
    "brief_bytes",
    "brief_sha256",
    "exceeds_prompt_limit",
    "build_s3_url",
    "parse_s3_url",
    "brief_url",
    "fetch_brief",
    "manifest_entry",
    "build_manifest",
    "parse_manifest",
    "render_manifest",
    "read_session_manifest",
    "compare_manifests",
    "compare_session_dir",
]
