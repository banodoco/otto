"""SR-2: persist complete worker checkpoints.

A checkpoint is the durable work state a replacement machine needs after the
original worker is lost: the base revision the work started from, the work
delta (patch hunks), the evidence, the next unfinished step and the receipt
references.  This module owns how that state is written so that a kill can
never publish a partial checkpoint, and so that a restart restores only
complete data plus the one patch that was never pushed.

Sources (durable evidence, consumed read-only):

* The versioned archive manifest recorded in
  ``dev/releases/managed-workers/dispatch.md`` ("Archive": checksums, stream
  ranges, upload time, last verified manifest and explicit gaps; the manifest
  is published after its referenced objects).  SR-2 writes one manifest per
  checkpoint under ``manifests/<attempt_id>/`` in the exact shape SR-1
  (``otto/hosts/session_index.py``) consumes, so a replacement can rebuild the
  task index from the same files.
* The private HB-5 invocation IDs (``otto/usage.py``) named in ``receipts``.

Design decisions:

* **Objects first, archive reference last.**  Every range (patch hunk or
  evidence blob) is written to a content-addressed store keyed by its SHA-256.
  Object writes are atomic (temp file plus rename), so a kill mid-write never
  leaves a partial object under its digest name, and an identical retry is
  idempotent.  The *archive reference* -- the manifest that names the ranges
  and their digests -- is written afterwards and is itself atomic.  Until it
  is committed nothing about the attempt is restorable, even when every object
  already exists.  That is the commit point.
* **Uploads may arrive reordered.**  Ranges carry an explicit ``sequence``;
  ``commit`` accepts them in any order, orders them, rejects duplicate
  sequences, and refuses a range whose object is missing or whose bytes no
  longer hash to the declared digest.  The reference therefore always matches
  the objects it names.
* **Restore is complete-or-nothing.**  ``restore`` selects the highest-sequence
  *complete* committed reference, verifies every object and the manifest
  payload digest, and returns only that.  A newer reference with an explicit
  gap, a non-complete status or a missing object is skipped, never partially
  restored; with no complete reference the result is ``found=False``.
* **Only the unpushed patch is replayed.**  A patch range already pushed to
  the remote is recoverable from git and is reported in ``pushed`` rather than
  re-applied; the unpushed hunks are assembled in sequence order into
  ``unpushed_patch``.
* **Assignments are isolated.**  Manifests live under their ``attempt_id`` and
  a read is scoped to one assignment.  An ``attempt_id`` is validated as a
  single safe path component, so it can never escape the store root.
  Conflicting identity across the versions of one attempt is an error, and a
  manifest whose ``attempt_id`` does not match its location is never restored.
* **Shared surfaces are whitelist-only and redacted.**  ``metrics`` records
  counts and digests, never payload text, and its identity fields pass through
  the redactor.  ``export`` and ``issue_link`` carry identity, counts and the
  redacted next step, evidence, receipts and read errors; payload objects are
  never copied into them.  Free text the worker does not control is passed
  through :class:`Redactor`, which masks registered secrets and provider token
  shapes.  A private credential therefore never reaches an operational metric,
  an issue link or a shared export.

Inventory and design rationale live in ``tests/test_worker_checkpoint.py``.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import re
import tempfile

from . import session_index


SCHEMA = 1
MANIFEST_VERSION = 1
SUPPORTED_MANIFEST_VERSIONS = (1,)
KINDS = ("patch", "evidence")
REDACTED = "[redacted]"

# Provider token shapes that must never survive redaction even when the writer
# did not register them.  Kept narrow so ordinary prose is left untouched.
_TOKEN_PATTERNS = (
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
)


class CheckpointError(ValueError):
    """A malformed checkpoint, unusable store or a refused write/restore."""


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise CheckpointError(f"{name} must be a non-empty string")
    if any(ord(char) < 32 for char in value):
        raise CheckpointError(f"{name} contains control characters")
    return value.strip()


def _text_list(value, name):
    if value is None:
        return []
    if not isinstance(value, (list, tuple)) or any(
            not isinstance(item, str) or not item.strip() for item in value):
        raise CheckpointError(f"{name} must be a list of non-empty strings")
    return [item.strip() for item in value]


def _attempt_component(value, name="attempt_id"):
    """Return ``value`` as a single safe path component, or raise.

    ``attempt_id`` names a manifest directory (``manifests/<id>/``) and an
    export file (``exports/<id>.json``) under the store root, so it must be
    exactly one component: no separator, no ``..`` anywhere, no control
    character and not absolute.  An unconstrained id would let those paths
    re-root outside the store and read or overwrite another assignment's files.
    """
    text = _text(value, name)
    if (text in (".", "..") or ".." in text
            or os.sep in text or (os.altsep and os.altsep in text)
            or os.path.isabs(text) or os.path.basename(text) != text):
        raise CheckpointError(
            f"{name} must be a single path component with no separator or "
            f"'..', not {text!r}")
    return text


def _atomic_write(path, data):
    """Write ``data`` so a reader sees either the old file or the new one."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


@dataclass(frozen=True)
class Redactor:
    """Mask secrets before free text reaches a shared surface.

    ``secrets`` are literal values the writer knows it holds; provider token
    shapes are masked whether or not they were registered.
    """

    secrets: tuple[str, ...] = ()

    def redact(self, text):
        if text is None:
            return None
        result = str(text)
        for secret in self.secrets:
            if secret:
                result = result.replace(secret, REDACTED)
        for pattern in _TOKEN_PATTERNS:
            result = pattern.sub(REDACTED, result)
        return result

    def redact_list(self, values):
        return [self.redact(value) for value in values]

    def redact_bytes(self, data: bytes) -> bytes:
        """Mask secrets inside raw bytes before they are uploaded.

        Free text is redacted through :meth:`redact`; a byte blob (a diff, a log
        tail) must be redacted too, rather than relying on the surrounding
        metadata alone, so a registered secret can never leave in the payload.
        Non-UTF-8 bytes are handled without loss: the replacement is applied on
        the decoded text with ``surrogateescape`` and re-encoded the same way.
        """
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("redact_bytes needs bytes")
        text = bytes(data).decode("utf-8", "surrogateescape")
        for secret in self.secrets:
            if secret:
                text = text.replace(secret, REDACTED)
        for pattern in _TOKEN_PATTERNS:
            text = pattern.sub(REDACTED, text)
        return text.encode("utf-8", "surrogateescape")


DEFAULT_REDACTOR = Redactor()


@dataclass(frozen=True)
class Assignment:
    """The identity a checkpoint is written for and restored against."""

    attempt_id: str
    run: str
    task: str
    workspace: str | None = None
    repo: str | None = None
    issue: int | None = None
    generation: int | None = None
    holder: str | None = None
    host: str | None = None
    holder_binding: str | None = None

    def __post_init__(self):
        _attempt_component(self.attempt_id, "attempt_id")
        _text(self.run, "run")
        _text(self.task, "task")
        if (self.repo is None) != (self.issue is None):
            raise CheckpointError("an assignment needs both a repository and an issue")
        if self.repo is not None:
            session_index.parse_board_url(f"{self.repo}#{self.issue}")
        if self.generation is not None and (
                isinstance(self.generation, bool)
                or not isinstance(self.generation, int)
                or self.generation < 0):
            raise CheckpointError("generation must be an integer >= 0")

    def _issue_field(self):
        if self.repo is None:
            return None
        return {"repo": self.repo, "number": self.issue}

    def manifest_fields(self):
        return {
            "attempt_id": self.attempt_id,
            "launch_id": self.attempt_id,
            "run": self.run,
            "task": self.task,
            "workspace": self.workspace,
            "issue": self._issue_field(),
            "generation": self.generation,
            "host": self.host,
            "host_binding": self.holder_binding,
        }


@dataclass(frozen=True)
class RangeRef:
    """One uploaded stream range: a patch hunk or an evidence blob."""

    sequence: int
    kind: str
    sha256: str
    length: int
    pushed: bool = False

    def to_dict(self):
        return {
            "sequence": self.sequence,
            "kind": self.kind,
            "sha256": self.sha256,
            "length": self.length,
            "pushed": self.pushed,
        }


@dataclass(frozen=True)
class RestoredRange:
    sequence: int
    kind: str
    sha256: str
    pushed: bool
    data: bytes


@dataclass(frozen=True)
class Checkpoint:
    """A committed archive reference, as rebuilt from its manifest."""

    attempt_id: str
    task: str
    workspace: str | None
    sequence: int
    manifest_version: int
    status: str
    uploaded_at: str | None
    repo: str | None
    issue: int | None
    run: str | None
    base_revision: str
    next_step: str
    ranges: tuple[RangeRef, ...]
    evidence: tuple[str, ...]
    receipts: tuple[str, ...]
    gaps: tuple[str, ...]
    digest: str
    complete: bool
    generation: int | None = None
    manifest_digest: str | None = None
    holder: str | None = None

    def to_dict(self):
        return {
            "attempt_id": self.attempt_id,
            "sequence": self.sequence,
            "manifest_version": self.manifest_version,
            "status": self.status,
            "uploaded_at": self.uploaded_at,
            "repo": self.repo,
            "issue": self.issue,
            "base_revision": self.base_revision,
            "next_step": self.next_step,
            "task": self.task,
            "workspace": self.workspace,
            "run": self.run,
            "evidence": list(self.evidence),
            "receipts": list(self.receipts),
            "gaps": list(self.gaps),
            "digest": self.digest,
            "complete": self.complete,
        }


@dataclass(frozen=True)
class RestoreResult:
    """The last complete checkpoint, or an explained absence.

    ``found`` is true only when a complete reference was restored, so a caller
    never has to check whether the fields that follow hold partial data.
    """

    found: bool
    complete: bool
    attempt_id: str | None
    task: str | None
    workspace: str | None
    repo: str | None
    issue: int | None
    run: str | None
    sequence: int | None
    base_revision: str | None
    next_step: str | None
    ranges: tuple[RestoredRange, ...]
    unpushed_patch: bytes
    pushed: tuple[int, ...]
    evidence: tuple[str, ...]
    receipts: tuple[str, ...]
    gaps: tuple[str, ...]
    reason: str = ""
    manifest_digest: str | None = None
    generation: int | None = None
    holder: str | None = None

    def to_dict(self):
        return {
            "found": self.found,
            "complete": self.complete,
            "attempt_id": self.attempt_id,
            "task": self.task,
            "workspace": self.workspace,
            "repo": self.repo,
            "issue": self.issue,
            "run": self.run,
            "sequence": self.sequence,
            "base_revision": self.base_revision,
            "next_step": self.next_step,
            "ranges": [
                {"sequence": item.sequence, "kind": item.kind,
                 "sha256": item.sha256, "pushed": item.pushed,
                 "length": len(item.data)}
                for item in self.ranges],
            "unpushed_patch_sha256": _sha256(self.unpushed_patch),
            "pushed": list(self.pushed),
            "evidence": list(self.evidence),
            "receipts": list(self.receipts),
            "gaps": list(self.gaps),
            "reason": self.reason,
        }


def _missing_result(attempt_id, reason):
    return RestoreResult(
        found=False, complete=False, attempt_id=attempt_id, task=None,
        workspace=None, repo=None, issue=None, run=None, sequence=None,
        base_revision=None, next_step=None, ranges=(), unpushed_patch=b"",
        pushed=(), evidence=(), receipts=(), gaps=(), reason=reason)


class CheckpointStore:
    """A durable checkpoint store rooted at one directory.

    Layout::

        objects/<sha256>                    private, content-addressed payloads
        manifests/<attempt_id>/<seq>.json   committed archive references
        exports/<attempt_id>.json           redacted shared export
        metrics.jsonl                       public operational metrics
    """

    def __init__(self, root, *, redactor=DEFAULT_REDACTOR):
        self.root = Path(root)
        self.objects = self.root / "objects"
        self.manifests = self.root / "manifests"
        self.exports = self.root / "exports"
        self.metrics_path = self.root / "metrics.jsonl"
        self.redactor = redactor

    # -- objects ---------------------------------------------------------
    def upload(self, assignment, sequence, data, *, kind="patch", pushed=False):
        """Write one range object and return its reference.

        The write is atomic and content-addressed, so an identical retry is
        idempotent and a kill mid-write never leaves a partial object visible.
        """
        if not isinstance(assignment, Assignment):
            raise CheckpointError("upload needs an Assignment")
        if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
            raise CheckpointError("range sequence must be an integer >= 0")
        if kind not in KINDS:
            raise CheckpointError(f"range kind must be one of {KINDS}, not {kind!r}")
        if not isinstance(data, (bytes, bytearray)):
            raise CheckpointError("range data must be bytes")
        if not isinstance(pushed, bool):
            raise CheckpointError("pushed must be a boolean")
        payload = bytes(data)
        digest = _sha256(payload)
        target = self.objects / digest
        if target.exists():
            if _sha256(target.read_bytes()) != digest:
                raise CheckpointError(
                    f"object store corruption for {digest}: contents do not hash")
        else:
            _atomic_write(target, payload)
        return RangeRef(sequence=sequence, kind=kind, sha256=digest,
                        length=len(payload), pushed=pushed)

    def _read_object(self, digest):
        path = self.objects / digest
        try:
            data = path.read_bytes()
        except OSError:
            return None
        if _sha256(data) != digest:
            return None
        return data

    # -- commit ----------------------------------------------------------
    def commit(self, assignment, ranges, *, base_revision, next_step,
               uploaded_at, evidence=(), receipts=(), gaps=(), status="complete",
               manifest_version=MANIFEST_VERSION, sequence=None):
        """Publish the archive reference for a complete checkpoint.

        Every declared range object must already exist with a matching digest;
        otherwise the commit is refused and nothing is written.  The reference
        itself is written atomically, so this call is the commit point.
        """
        attempt_id = assignment.attempt_id
        base_revision = _text(base_revision, "base_revision")
        next_step = _text(next_step, "next_step")
        uploaded_at = _text(uploaded_at, "uploaded_at")
        status = _text(status, "status")
        if manifest_version not in SUPPORTED_MANIFEST_VERSIONS:
            raise CheckpointError(f"unsupported manifest_version {manifest_version}")
        evidence = _text_list(evidence, "evidence")
        receipts = _text_list(receipts, "receipts")
        gaps = _text_list(gaps, "gaps")

        ordered = self._validate_ranges(ranges)
        for ref in ordered:
            data = self._read_object(ref.sha256)
            if data is None:
                raise CheckpointError(
                    f"incomplete checkpoint: object {ref.sha256} for range "
                    f"{ref.sequence} is missing or does not match its digest")
            if len(data) != ref.length:
                raise CheckpointError(
                    f"incomplete checkpoint: object {ref.sha256} length "
                    f"{len(data)} != declared {ref.length}")

        existing, errors = self._load_checkpoints(attempt_id)
        if errors:
            raise CheckpointError("cannot commit over unreadable history: "
                                  + "; ".join(errors))
        assigned = self._next_sequence(existing, sequence)

        manifest = self._build_manifest(
            assignment, ordered, base_revision=base_revision, next_step=next_step,
            uploaded_at=uploaded_at, evidence=evidence, receipts=receipts,
            gaps=gaps, status=status, manifest_version=manifest_version,
            sequence=assigned)
        try:
            session_index.validate_manifest(manifest)
        except session_index.SessionIndexError as exc:
            raise CheckpointError(f"checkpoint manifest is not index-compatible: {exc}")

        path = self._reference_path(attempt_id, assigned)
        if path.exists():
            raise CheckpointError(
                f"archive reference {attempt_id} sequence {assigned} already exists")
        _atomic_write(path, _canonical_manifest(manifest))
        self._append_metric(manifest)
        return self._checkpoint_from_manifest(manifest)

    def _validate_ranges(self, ranges):
        items = list(ranges)
        if not items:
            raise CheckpointError("a checkpoint needs at least one range")
        seen = set()
        for ref in items:
            if not isinstance(ref, RangeRef):
                raise CheckpointError("ranges must be RangeRef values")
            if ref.sequence in seen:
                raise CheckpointError(f"duplicate range sequence {ref.sequence}")
            seen.add(ref.sequence)
        items.sort(key=lambda ref: ref.sequence)
        return items

    def _next_sequence(self, existing, requested):
        highest = max((item.sequence for item in existing), default=0)
        if requested is None:
            return highest + 1
        if isinstance(requested, bool) or not isinstance(requested, int) or requested < 1:
            raise CheckpointError("sequence must be an integer >= 1")
        if any(item.sequence == requested for item in existing):
            raise CheckpointError(f"archive reference sequence {requested} already exists")
        return requested

    def _build_manifest(self, assignment, ordered, *, base_revision, next_step,
                        uploaded_at, evidence, receipts, gaps, status,
                        manifest_version, sequence):
        checkpoint = {
            "schema": SCHEMA,
            "base_revision": base_revision,
            "next_step": next_step,
            "holder": assignment.holder,
            "evidence": list(evidence),
            "ranges": [ref.to_dict() for ref in ordered],
        }
        manifest = dict(assignment.manifest_fields())
        manifest.update({
            "manifest_version": manifest_version,
            "sequence": sequence,
            "status": status,
            "uploaded_at": uploaded_at,
            "last_verified_upload": uploaded_at,
            "missing": list(gaps),
            "invocations": list(receipts),
            "digest": _sha256(_canonical(checkpoint)),
            "checkpoint": checkpoint,
        })
        return manifest

    def _reference_path(self, attempt_id, sequence):
        _attempt_component(attempt_id, "attempt_id")
        return self.manifests / attempt_id / f"{MANIFEST_VERSION}-{sequence}.json"

    # -- reads -----------------------------------------------------------
    def references(self, attempt_id):
        """Return the committed archive references for one assignment."""
        checkpoints, errors = self._load_checkpoints(attempt_id)
        if errors:
            raise CheckpointError("; ".join(errors))
        return tuple(checkpoints)

    def _load_checkpoints(self, attempt_id):
        _attempt_component(attempt_id, "attempt_id")
        directory = self.manifests / attempt_id
        checkpoints, errors = [], []
        if not directory.is_dir():
            return [], []
        for path in sorted(directory.glob("*.json")):
            try:
                manifest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, ValueError) as exc:
                errors.append(f"{path.name}: unreadable reference: {exc}")
                continue
            if not isinstance(manifest, dict):
                errors.append(f"{path.name}: reference is not an object")
                continue
            if manifest.get("attempt_id", manifest.get("launch_id")) != attempt_id:
                errors.append(
                    f"{path.name}: reference attempt_id does not match its location")
                continue
            try:
                session_index.validate_manifest(manifest)
                checkpoints.append(self._checkpoint_from_manifest(manifest))
            except (session_index.SessionIndexError, ValueError, KeyError,
                    TypeError) as exc:
                errors.append(f"{path.name}: invalid reference: {exc}")
        checkpoints.sort(key=lambda item: item.sequence)
        return checkpoints, errors

    def _checkpoint_from_manifest(self, manifest):
        checkpoint = manifest.get("checkpoint")
        if not isinstance(checkpoint, dict):
            raise CheckpointError("reference has no checkpoint payload")
        ranges = []
        for item in checkpoint.get("ranges", []):
            ranges.append(RangeRef(
                sequence=int(item["sequence"]),
                kind=str(item["kind"]),
                sha256=str(item["sha256"]),
                length=int(item["length"]),
                pushed=bool(item.get("pushed", False))))
        ranges.sort(key=lambda ref: ref.sequence)
        gaps = tuple(str(item) for item in manifest.get("missing", []))
        for ref in ranges:
            if self._read_object(ref.sha256) is None:
                gaps = gaps + (f"range {ref.sequence} object {ref.sha256} is missing",)
        digest = str(manifest.get("digest") or "")
        expected = _sha256(_canonical({
            "schema": checkpoint.get("schema", SCHEMA),
            "base_revision": checkpoint.get("base_revision"),
            "next_step": checkpoint.get("next_step"),
            "holder": checkpoint.get("holder"),
            "evidence": list(checkpoint.get("evidence", [])),
            "ranges": [ref.to_dict() for ref in ranges],
        }))
        if digest != expected:
            gaps = gaps + ("checkpoint payload does not match its digest",)
        status = str(manifest.get("status") or "unknown")
        complete = (status == "complete" and not gaps and bool(ranges))
        return Checkpoint(
            attempt_id=str(manifest.get("attempt_id") or manifest.get("launch_id")),
            task=str(manifest.get("task") or ""),
            workspace=manifest.get("workspace"),
            run=manifest.get("run"),
            sequence=int(manifest["sequence"]),
            manifest_version=int(manifest.get("manifest_version", MANIFEST_VERSION)),
            status=status,
            uploaded_at=manifest.get("uploaded_at"),
            repo=(manifest.get("issue") or {}).get("repo") if manifest.get("issue") else None,
            issue=(manifest.get("issue") or {}).get("number") if manifest.get("issue") else None,
            base_revision=str(checkpoint.get("base_revision") or ""),
            next_step=str(checkpoint.get("next_step") or ""),
            ranges=tuple(ranges),
            evidence=tuple(str(item) for item in checkpoint.get("evidence", [])),
            receipts=tuple(str(item) for item in manifest.get("invocations", [])),
            gaps=gaps,
            digest=digest,
            complete=complete,
            generation=manifest.get("generation"),
            manifest_digest=_sha256(_canonical_manifest(manifest)),
            holder=checkpoint.get("holder"),
        )

    def restore(self, attempt_id):
        """Return the last complete checkpoint for one assignment.

        Only a complete, verified reference is returned.  A newer reference
        with an explicit gap, a non-complete status or a missing object is
        skipped rather than partially restored.
        """
        checkpoints, errors = self._load_checkpoints(attempt_id)
        if errors:
            # A reference that does not belong to the assignment, or one that
            # cannot be read, makes the whole history unknown: refuse rather
            # than restore around it.
            return _missing_result(attempt_id, "; ".join(errors))
        complete = [item for item in checkpoints if item.complete]
        if not complete:
            reason = "no complete checkpoint"
            if checkpoints:
                reason = "the newest reference is incomplete and no earlier one is complete"
            return _missing_result(attempt_id, reason)
        chosen = complete[-1]
        ranges, patch, pushed = [], [], []
        for ref in chosen.ranges:
            data = self._read_object(ref.sha256)
            if data is None:
                return _missing_result(
                    attempt_id, f"object {ref.sha256} vanished before restore")
            ranges.append(RestoredRange(sequence=ref.sequence, kind=ref.kind,
                                        sha256=ref.sha256, pushed=ref.pushed,
                                        data=data))
            if ref.kind == "patch" and not ref.pushed:
                patch.append(data)
            if ref.pushed:
                pushed.append(ref.sequence)
        return RestoreResult(
            found=True, complete=True, attempt_id=attempt_id,
            task=chosen.task, workspace=chosen.workspace, repo=chosen.repo,
            issue=chosen.issue, run=chosen.run,
            sequence=chosen.sequence, base_revision=chosen.base_revision,
            next_step=chosen.next_step, ranges=tuple(ranges),
            unpushed_patch=b"".join(patch), pushed=tuple(pushed),
            evidence=chosen.evidence, receipts=chosen.receipts, gaps=(),
            reason="", manifest_digest=chosen.manifest_digest,
            generation=chosen.generation, holder=chosen.holder)

    # -- shared surfaces -------------------------------------------------
    def _append_metric(self, manifest):
        checkpoint = manifest["checkpoint"]
        record = {
            "schema": SCHEMA,
            "attempt_id": self.redactor.redact(
                manifest.get("attempt_id") or manifest.get("launch_id")),
            "run": self.redactor.redact(manifest.get("run")),
            "task": self.redactor.redact(manifest.get("task")),
            "sequence": manifest["sequence"],
            "status": manifest.get("status"),
            "uploaded_at": manifest.get("uploaded_at"),
            "ranges": len(checkpoint["ranges"]),
            "bytes": sum(int(item["length"]) for item in checkpoint["ranges"]),
            "gaps": len(manifest.get("missing", [])),
            "digest": manifest.get("digest"),
        }
        line = json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
        self.metrics_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.metrics_path, "a", encoding="utf-8") as handle:
            handle.write(line)

    def metric_records(self):
        """Append-only public metric records: counts and digests only."""
        try:
            text = self.metrics_path.read_text(encoding="utf-8")
        except OSError:
            return []
        records = []
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                # A kill during the append can tear the last line; the metric
                # is advisory, so a torn record is dropped rather than fatal.
                continue
        return records

    def metrics(self):
        """Summarise the operational metrics; never a payload or a next step."""
        records = self.metric_records()
        by_status, ranges, byte_total, gaps = {}, 0, 0, 0
        for record in records:
            status = record.get("status") or "unknown"
            by_status[status] = by_status.get(status, 0) + 1
            ranges += int(record.get("ranges") or 0)
            byte_total += int(record.get("bytes") or 0)
            gaps += int(record.get("gaps") or 0)
        return {
            "schema": SCHEMA,
            "checkpoints": len(records),
            "attempts": len({record.get("attempt_id") for record in records}),
            "by_status": by_status,
            "ranges": ranges,
            "bytes": byte_total,
            "gaps": gaps,
        }

    def _scoped(self, attempt_id):
        _attempt_component(attempt_id, "attempt_id")
        checkpoints, errors = self._load_checkpoints(attempt_id)
        if errors:
            return None, errors
        complete = [item for item in checkpoints if item.complete]
        chosen = complete[-1] if complete else (checkpoints[-1] if checkpoints else None)
        return chosen, errors

    def issue_link(self, attempt_id):
        """A scoped board link plus a redacted summary, or ``None``.

        The summary names counts and the redacted next step only; payload
        objects are never read into it.
        """
        _attempt_component(attempt_id, "attempt_id")
        chosen, _errors = self._scoped(attempt_id)
        if chosen is None:
            return None
        repo = self.redactor.redact(chosen.repo) if chosen.repo else None
        summary = self.redactor.redact(chosen.next_step)
        link = f"https://github.com/{repo}/issues/{chosen.issue}" if repo else None
        return {
            "repo": repo,
            "issue": chosen.issue,
            "url": (f"{link}#otto-checkpoint-{self.redactor.redact(attempt_id)}-"
                    f"{chosen.sequence}" if link else None),
            "sequence": chosen.sequence,
            "complete": chosen.complete,
            "ranges": len(chosen.ranges),
            "next_step": summary,
            "summary": (f"{len(chosen.ranges)} range(s), "
                        f"{len(chosen.evidence)} evidence ref(s); next: {summary}"),
        }

    def export(self, attempt_id):
        """Write and return the redacted shared export for one assignment."""
        _attempt_component(attempt_id, "attempt_id")
        chosen, errors = self._scoped(attempt_id)
        payload = {
            "schema": SCHEMA,
            "attempt_id": self.redactor.redact(attempt_id),
            "found": chosen is not None,
            "complete": bool(chosen and chosen.complete),
            "errors": self.redactor.redact_list(errors),
        }
        if chosen is not None:
            payload.update({
                "sequence": chosen.sequence,
                "base_revision": self.redactor.redact(chosen.base_revision),
                "next_step": self.redactor.redact(chosen.next_step),
                "evidence": self.redactor.redact_list(chosen.evidence),
                "receipts": self.redactor.redact_list(list(chosen.receipts)),
                "ranges": [
                    {"sequence": ref.sequence, "kind": ref.kind,
                     "sha256": ref.sha256, "length": ref.length,
                     "pushed": ref.pushed}
                    for ref in chosen.ranges],
                "gaps": [self.redactor.redact(item) for item in chosen.gaps],
            })
        path = self.exports / f"{attempt_id}.json"
        _atomic_write(path, json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"))
        return payload


def _canonical_manifest(manifest):
    return json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
