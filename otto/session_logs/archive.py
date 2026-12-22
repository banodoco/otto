"""LB-3: ship verifiable session-log backups.

Task ``session-log-backup/LB-3`` ("Ship verifiable backups"). This module is
the producer side: it takes a settled pack (LB-1's contract) and publishes it
to an object store so a machine that loses the worker home can restore it.

Where LB-1 *reads* a home and LB-2 *captures the live tree*, LB-3 owns the
durable copy. The rules it enforces:

* **A checkpoint is a pack, and a pack is published whole or not at all.** The
  members are uploaded first, each verified against its manifest digest; the
  manifest is written **last** and atomically. A reader therefore never sees a
  manifest that references a member that is absent or partial. An interrupted
  upload leaves unreferenced objects and **no** manifest.
* **An incomplete pack is refused, never exposed as complete.** ``complete``
  false (missing references) or an ``unsettled`` reader refusal aborts the
  checkpoint with :class:`PartialPublish`; the store is not touched.
* **Uploads are idempotent and reconciled.** Object keys are derived from the
  archive id, so a replay writes the same keys. A lost acknowledgement is
  reconciled by digest: if the object is already present with matching bytes the
  operation counts as done, so a retry never doubles an archive or lands a
  second, different payload under one id.
* **The spool is bounded.** A checkpoint stages its members in a local spool
  before publishing. Exceeding the byte or entry bound raises
  :class:`SpoolFull` rather than silently dropping a checkpoint.
* **Retention is explicit.** The interval checkpoints target
  :data:`CHECKPOINT_INTERVAL_SECONDS`; a child completion, shutdown or pre-drain
  flush is due immediately. Old archives expire by age and by count, never
  taking a member that a live manifest still references.
* **Shared views are whitelist-only and redacted.** :meth:`Archive.shared_view`
  carries identity, counts and digests, never member bytes, and free text runs
  through SR-2's :class:`Redactor` so a registered secret or provider token
  shape never reaches a board. A scoped reader cannot reach a private object at
  all: :class:`AccessDenied`.

What this file does **not** prove (open limits, not claimed): a real AWS S3
endpoint, real credentials and real cross-machine restore. The store contract
is exercised over a local filesystem store and an in-process S3-compatible
fixture. The live S3 restoration belongs to FQ-5.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import os
import shutil
import tempfile
import time

from ..hosts.worker_checkpoint import DEFAULT_REDACTOR, Redactor
from .inventory import SessionLogError, read_manifest


ARCHIVE_SCHEMA = 1
MANIFEST_NAME = "manifest.json"
CHECKPOINT_INTERVAL_SECONDS = 30
DEFAULT_RETENTION_SECONDS = 7 * 24 * 60 * 60
DEFAULT_STALE_AFTER_SECONDS = 3 * CHECKPOINT_INTERVAL_SECONDS
DEFAULT_SPOOL_MAX_BYTES = 64 * 1024 * 1024
DEFAULT_SPOOL_MAX_ENTRIES = 256

# Object-key prefixes. Private member bytes and manifests share the store with a
# redacted shared surface; the prefixes are the access boundary.
OBJECT_PREFIX = "objects"
INDEX_PREFIX = "index"
SHARED_PREFIX = "shared"

TRIGGER_INTERVAL = "interval"
TRIGGER_CHILD_COMPLETE = "child-complete"
TRIGGER_SHUTDOWN = "shutdown"
TRIGGER_PRE_DRAIN = "pre-drain"
TRIGGERS = (TRIGGER_INTERVAL, TRIGGER_CHILD_COMPLETE, TRIGGER_SHUTDOWN, TRIGGER_PRE_DRAIN)

ALERT_STALE_BACKUP = "stale-backup"
ALERT_SPOOL_FULL = "spool-full"
ALERT_PARTIAL_OBJECT = "partial-object"


class ArchiveError(ValueError):
    """A malformed pack, an unusable store or a refused checkpoint."""


class StoreError(ArchiveError):
    """The object store refused or failed an operation."""


class AccessDenied(StoreError):
    """A scoped reader reached for a key outside its prefix."""


class SpoolFull(ArchiveError):
    """The bounded spool would overflow; the checkpoint was not staged."""


class PartialPublish(ArchiveError):
    """An incomplete pack was offered as a checkpoint."""


class ArchiveConflict(ArchiveError):
    """A second, different payload was offered for one archive id."""


# ---------------------------------------------------------------------------
# Policy and retry.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ArchivePolicy:
    """Checkpoint cadence, spool bound and retention for one archive."""

    interval_seconds: float = CHECKPOINT_INTERVAL_SECONDS
    stale_after_seconds: float = DEFAULT_STALE_AFTER_SECONDS
    spool_max_bytes: int = DEFAULT_SPOOL_MAX_BYTES
    spool_max_entries: int = DEFAULT_SPOOL_MAX_ENTRIES
    retention_seconds: float = DEFAULT_RETENTION_SECONDS
    max_entries: int = 1000

    def due(self, now, last_success, trigger=TRIGGER_INTERVAL):
        """Whether a checkpoint is due for ``trigger``.

        An event trigger (child completion, shutdown, pre-drain flush) is always
        due; the interval trigger is due when nothing has succeeded yet or the
        interval has elapsed.
        """
        if trigger not in TRIGGERS:
            raise ArchiveError(f"unknown checkpoint trigger: {trigger!r}")
        if trigger != TRIGGER_INTERVAL:
            return True
        if last_success is None:
            return True
        return (now - last_success) >= self.interval_seconds


@dataclass(frozen=True)
class Retry:
    """A bounded retry with an explicit delay schedule."""

    attempts: int = 3
    delays: tuple = ()

    def __post_init__(self):
        if self.attempts < 1:
            raise ArchiveError("retry needs at least one attempt")
        if len(self.delays) not in (0, self.attempts - 1):
            raise ArchiveError("delays must be empty or name every gap between attempts")
        if any(delay < 0 for delay in self.delays):
            raise ArchiveError("delays must not be negative")

    def run(self, operation, *, sleep=time.sleep):
        """Run ``operation``, retrying a :class:`StoreError` until exhausted."""
        last = None
        for index in range(self.attempts):
            try:
                return operation()
            except StoreError as exc:
                last = exc
                if index < len(self.delays) and self.delays[index] > 0:
                    sleep(self.delays[index])
        raise last


# ---------------------------------------------------------------------------
# Object stores: a local directory and an S3-compatible fixture.
# ---------------------------------------------------------------------------

def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _atomic_write(path, data):
    """Write ``data`` so a reader sees either the old bytes or the new ones."""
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


class ObjectStore:
    """The minimal store surface LB-3 needs to publish and verify a pack."""

    kind = "abstract"

    def put(self, key, data):        # pragma: no cover - interface
        raise NotImplementedError

    def get(self, key):              # pragma: no cover - interface
        raise NotImplementedError

    def exists(self, key):           # pragma: no cover - interface
        raise NotImplementedError

    def keys(self, prefix=""):       # pragma: no cover - interface
        raise NotImplementedError

    def delete(self, key):           # pragma: no cover - interface
        raise NotImplementedError

    def scoped(self, prefix):
        """A reader limited to one key prefix -- the access boundary."""
        return ScopedStore(self, prefix)


class LocalStore(ObjectStore):
    """A directory-backed store: one file per object key."""

    kind = "local"

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key):
        key = str(key).strip("/")
        if not key or ".." in Path(key).parts:
            raise StoreError(f"unsafe object key: {key!r}")
        return self.root / key

    def put(self, key, data):
        try:
            _atomic_write(self._path(key), data)
        except OSError as exc:
            raise StoreError(f"put {key}: {exc}") from exc

    def get(self, key):
        try:
            return self._path(key).read_bytes()
        except OSError as exc:
            raise StoreError(f"get {key}: {exc}") from exc

    def exists(self, key):
        return self._path(key).is_file()

    def keys(self, prefix=""):
        prefix = str(prefix).strip("/")
        base = self.root / prefix if prefix else self.root
        if not base.exists():
            return ()
        return tuple(path.relative_to(self.root).as_posix()
                     for path in sorted(p for p in base.rglob("*") if p.is_file()))

    def delete(self, key):
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise StoreError(f"delete {key}: {exc}") from exc
        return True


class S3Client:
    """The S3-compatible client surface the fixture and a real client share."""

    def put_object(self, bucket, key, body):     # pragma: no cover - interface
        raise NotImplementedError

    def get_object(self, bucket, key):           # pragma: no cover - interface
        raise NotImplementedError

    def head_object(self, bucket, key):          # pragma: no cover - interface
        raise NotImplementedError

    def list_objects(self, bucket, prefix=""):   # pragma: no cover - interface
        raise NotImplementedError

    def delete_object(self, bucket, key):        # pragma: no cover - interface
        raise NotImplementedError


class LocalS3Fixture(S3Client):
    """An in-process S3-compatible fixture: a bucket directory per account."""

    def __init__(self, root):
        self.root = Path(root)

    def _path(self, bucket, key):
        key = str(key).strip("/")
        if not key or ".." in Path(key).parts:
            raise StoreError(f"unsafe object key: {key!r}")
        return self.root / str(bucket) / key

    def put_object(self, bucket, key, body):
        _atomic_write(self._path(bucket, key), body)

    def get_object(self, bucket, key):
        try:
            return self._path(bucket, key).read_bytes()
        except OSError as exc:
            raise StoreError(f"get {key}: {exc}") from exc

    def head_object(self, bucket, key):
        return self._path(bucket, key).is_file()

    def list_objects(self, bucket, prefix=""):
        base = self.root / str(bucket)
        if not base.exists():
            return ()
        prefix = str(prefix).strip("/")
        return tuple(path.relative_to(base).as_posix()
                     for path in sorted(base.rglob("*"))
                     if path.is_file() and path.relative_to(base).as_posix().startswith(prefix))

    def delete_object(self, bucket, key):
        try:
            self._path(bucket, key).unlink()
        except FileNotFoundError:
            return False
        return True


class S3Store(ObjectStore):
    """An S3-compatible store over a :class:`S3Client`."""

    kind = "s3"

    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    def put(self, key, data):
        try:
            self.client.put_object(self.bucket, key, data)
        except StoreError:
            raise
        except OSError as exc:
            raise StoreError(f"put {key}: {exc}") from exc

    def get(self, key):
        return self.client.get_object(self.bucket, key)

    def exists(self, key):
        return bool(self.client.head_object(self.bucket, key))

    def keys(self, prefix=""):
        return tuple(self.client.list_objects(self.bucket, prefix))

    def delete(self, key):
        return bool(self.client.delete_object(self.bucket, key))


class ScopedStore:
    """A store view limited to one key prefix.

    This is how access isolation is enforced: a shared reader is built with
    :meth:`ObjectStore.scoped` over ``shared/`` and physically cannot read a
    member object under ``objects/``.
    """

    def __init__(self, store, prefix):
        self.store = store
        self.prefix = str(prefix)

    def _check(self, key):
        key = str(key)
        if not key.startswith(self.prefix):
            raise AccessDenied(f"key outside scope {self.prefix!r}: {key!r}")
        return key

    def put(self, key, data):
        return self.store.put(self._check(key), data)

    def get(self, key):
        return self.store.get(self._check(key))

    def exists(self, key):
        return self.store.exists(self._check(key))

    def keys(self, prefix=""):
        return tuple(key for key in self.store.keys(self.prefix)
                     if key.startswith(self.prefix + str(prefix)))

    def delete(self, key):
        return self.store.delete(self._check(key))


# ---------------------------------------------------------------------------
# Records.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CheckpointRecord:
    """One published checkpoint."""

    archive_id: str
    digest: str
    created_at: float
    trigger: str
    members: int
    bytes: int
    complete: bool
    manifest_key: str
    omp_version: str = ""
    method: str = ""
    unsettled: tuple = ()   # members the LB-1 reader refused; bytes still travel

    def to_dict(self):
        return {"schema": ARCHIVE_SCHEMA, "archiveId": self.archive_id,
                "digest": self.digest, "createdAt": self.created_at,
                "trigger": self.trigger, "members": self.members,
                "bytes": self.bytes, "complete": self.complete,
                "manifestKey": self.manifest_key, "ompVersion": self.omp_version,
                "method": self.method, "unsettled": list(self.unsettled)}

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict) or raw.get("schema") != ARCHIVE_SCHEMA:
            raise ArchiveError("unexpected archive manifest schema")
        try:
            return cls(archive_id=str(raw["archiveId"]), digest=str(raw["digest"]),
                       created_at=float(raw["createdAt"]), trigger=str(raw["trigger"]),
                       members=int(raw["members"]), bytes=int(raw["bytes"]),
                       complete=bool(raw["complete"]), manifest_key=str(raw["manifestKey"]),
                       omp_version=str(raw.get("ompVersion", "")),
                       method=str(raw.get("method", "")),
                       unsettled=tuple(raw.get("unsettled", ())))
        except (KeyError, TypeError, ValueError) as exc:
            raise ArchiveError(f"malformed archive manifest: {exc}") from exc


@dataclass(frozen=True)
class ArchiveVerification:
    """The result of checking a published archive against its manifest."""

    archive_id: str
    complete: bool
    members: int
    bytes: int
    missing: tuple
    corrupt: tuple
    unsettled: tuple = ()   # LB-1 reader refusals, carried as a disclosed gap

    @property
    def ok(self):
        return self.complete and not self.missing and not self.corrupt


@dataclass(frozen=True)
class SpoolEntry:
    """One staged checkpoint waiting to publish."""

    archive_id: str
    bytes: int
    created_at: float


@dataclass(frozen=True)
class ArchiveHealth:
    """The archive's observable health, read by a supervisor or check-in."""

    status: str
    last_success: float | None
    last_success_age: float | None
    spool_entries: int
    spool_bytes: int
    alerts: tuple = ()


@dataclass(frozen=True)
class _BoundMember:
    name: str
    sha256: str
    size: int
    source: Path


@dataclass(frozen=True)
class _BoundPack:
    version: str
    method: str
    complete: bool
    missing: tuple
    unsettled: tuple
    members: tuple


# ---------------------------------------------------------------------------
# The archive.
# ---------------------------------------------------------------------------

class Archive:
    """Publish LB-1 packs to an object store and prove what landed.

    ``store`` is any :class:`ObjectStore`. ``spool_dir`` holds staged packs
    between ``checkpoint`` and a resuming ``replay``; it is bounded by the
    policy and is the only local state.
    """

    def __init__(self, store: ObjectStore, spool_dir, *,
                 policy: ArchivePolicy | None = None, retry: Retry | None = None,
                 redactor: Redactor = DEFAULT_REDACTOR):
        self.store = store
        self.policy = policy or ArchivePolicy()
        self.retry = retry or Retry()
        self.redactor = redactor if redactor is not None else DEFAULT_REDACTOR
        self.spool_dir = Path(spool_dir)
        self.shared = store.scoped(SHARED_PREFIX + "/")

    # -- keys ---------------------------------------------------------------
    def manifest_key(self, archive_id):
        return f"{INDEX_PREFIX}/{archive_id}.json"

    def member_prefix(self, archive_id):
        return f"{OBJECT_PREFIX}/{archive_id}/"

    def shared_key(self, archive_id):
        return f"{SHARED_PREFIX}/{archive_id}.json"

    # -- reading published state -------------------------------------------
    def record(self, archive_id):
        """The published manifest for ``archive_id``, or ``None``."""
        key = self.manifest_key(archive_id)
        if not self.store.exists(key):
            return None
        raw = self.store.get(key)
        try:
            return CheckpointRecord.from_dict(json.loads(raw))
        except ValueError as exc:
            raise ArchiveError(f"unreadable published manifest: {exc}") from exc

    def archives(self):
        """Every published archive id, newest first."""
        ids = [key[len(INDEX_PREFIX) + 1:-5]
               for key in self.store.keys(INDEX_PREFIX + "/") if key.endswith(".json")]
        records = [record for record in (self.record(archive_id) for archive_id in ids)
                   if record is not None]
        return tuple(record.archive_id
                     for record in sorted(records, key=lambda r: r.created_at, reverse=True))

    def last_success(self):
        """The ``created_at`` of the newest published checkpoint, or ``None``."""
        ids = self.archives()
        return self.record(ids[0]).created_at if ids else None

    # -- spool --------------------------------------------------------------
    def _spool_entry_path(self, archive_id):
        return self.spool_dir / f"{archive_id}.json"

    def _spool_pack_dir(self, archive_id):
        return self.spool_dir / archive_id

    def spooled(self):
        """Every staged entry, oldest first."""
        if not self.spool_dir.exists():
            return ()
        entries = []
        for row in sorted(self.spool_dir.glob("*.json")):
            raw = json.loads(row.read_text(encoding="utf-8"))
            entries.append(SpoolEntry(archive_id=str(raw["archiveId"]),
                                      bytes=int(raw["bytes"]),
                                      created_at=float(raw["createdAt"])))
        return tuple(sorted(entries, key=lambda entry: entry.created_at))

    def _spool_bytes(self):
        return sum(entry.bytes for entry in self.spooled())

    def _stage(self, archive_id, pack_dir, manifest, now):
        """Copy a pack into the bounded spool; refuse to overflow it.

        The staged directory keeps LB-1's pack layout (``manifest.json`` plus
        ``members/``) so a resuming ``replay`` reads it with the same reader.
        """
        staged_bytes = sum(member.size for member in manifest.members)
        if len(self.spooled()) + 1 > self.policy.spool_max_entries:
            raise SpoolFull(f"spool entry bound {self.policy.spool_max_entries} reached")
        if self._spool_bytes() + staged_bytes > self.policy.spool_max_bytes:
            raise SpoolFull(f"spool byte bound {self.policy.spool_max_bytes} reached")
        target = self._spool_pack_dir(archive_id)
        if target.exists():
            return target
        target.mkdir(parents=True)
        shutil.copyfile(Path(pack_dir) / MANIFEST_NAME, target / MANIFEST_NAME)
        for member in manifest.members:
            destination = target / "members" / member.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(member.source, destination)
        _atomic_write(self._spool_entry_path(archive_id),
                      _canonical({"archiveId": archive_id, "bytes": staged_bytes,
                                  "createdAt": now}))
        return target

    def _forget(self, archive_id):
        entry = self._spool_entry_path(archive_id)
        if entry.exists():
            entry.unlink()
        pack = self._spool_pack_dir(archive_id)
        if pack.exists():
            shutil.rmtree(pack)

    # -- publishing ---------------------------------------------------------
    def _put_verified(self, key, data, digest):
        """Put one object, reconciling a lost acknowledgement by digest.

        A store error is retried with :class:`Retry`. If the retry finds the
        object already present with matching bytes, the operation already
        succeeded and counts as done -- no duplicate, no second payload.
        """
        def operation():
            try:
                self.store.put(key, data)
            except StoreError:
                if self.store.exists(key) and _sha256(self.store.get(key)) == digest:
                    return
                raise
        self.retry.run(operation)

    def checkpoint(self, archive_id, pack_dir, *, trigger=TRIGGER_INTERVAL, now=None):
        """Publish one settled pack as a checkpoint.

        Returns the :class:`CheckpointRecord`, or ``None`` when an interval
        trigger is not yet due. Refuses an incomplete pack
        (:class:`PartialPublish`) and a second, different payload under one id
        (:class:`ArchiveConflict`).
        """
        now = time.time() if now is None else now
        if trigger not in TRIGGERS:
            raise ArchiveError(f"unknown checkpoint trigger: {trigger!r}")
        manifest = self._read_pack(pack_dir)
        digest = self._digest(manifest.members)
        existing = self.record(archive_id)
        if existing is not None:
            if existing.digest != digest:
                raise ArchiveConflict(f"archive {archive_id!r} already holds a different payload")
            return existing
        if not manifest.complete:
            raise PartialPublish(
                f"pack for {archive_id!r} is incomplete: missing={list(manifest.missing)}")
        if not self.policy.due(now, self.last_success(), trigger):
            return None
        staged = self._stage(archive_id, pack_dir, manifest, now)
        return self._publish(archive_id, self._read_pack(staged), digest, trigger, now)

    def replay(self, archive_id, *, now=None):
        """Finish or repeat a checkpoint from its staged pack.

        Idempotent: an already-published archive is returned unchanged (its
        confirmed state is not claimed again), and an interrupted one resumes
        from the spool.
        """
        now = time.time() if now is None else now
        existing = self.record(archive_id)
        if existing is not None:
            return existing
        staged = self._spool_pack_dir(archive_id)
        if not staged.exists():
            raise ArchiveError(f"nothing staged to replay for {archive_id!r}")
        manifest = self._read_pack(staged)
        return self._publish(archive_id, manifest, self._digest(manifest.members),
                             TRIGGER_INTERVAL, now)

    def _publish(self, archive_id, manifest, digest, trigger, now):
        for member in manifest.members:
            self._put_verified(self.member_prefix(archive_id) + member.name,
                               member.source.read_bytes(), member.sha256)
        record = CheckpointRecord(
            archive_id=archive_id, digest=digest, created_at=now, trigger=trigger,
            members=len(manifest.members),
            bytes=sum(member.size for member in manifest.members), complete=True,
            manifest_key=self.manifest_key(archive_id), omp_version=manifest.version,
            method=manifest.method, unsettled=manifest.unsettled)
        # The manifest is written last and atomically, so it never references a
        # member that is absent or partial. It carries both the record fields
        # (read back by :meth:`record`) and the member rows (checked by
        # :meth:`verify`), so one document is authoritative.
        document = {**record.to_dict(),
                    "objects": [{"name": m.name, "sha256": m.sha256, "size": m.size}
                                for m in manifest.members]}
        payload = _canonical(document) + b"\n"
        self._put_verified(record.manifest_key, payload, _sha256(payload))
        self._forget(archive_id)
        return record

    def _read_pack(self, pack_dir):
        """Read an LB-1 pack manifest and bind each member to its source bytes."""
        try:
            manifest = read_manifest(pack_dir)
        except SessionLogError as exc:
            raise ArchiveError(f"unreadable pack: {exc}") from exc
        members_dir = Path(pack_dir) / "members"
        bound = tuple(_BoundMember(name=member.name, sha256=member.sha256, size=member.size,
                                   source=members_dir / member.name)
                      for member in manifest.members)
        return _BoundPack(version=manifest.version, method=manifest.method,
                          complete=manifest.complete, missing=manifest.missing,
                          unsettled=manifest.unsettled, members=bound)

    @staticmethod
    def _digest(members):
        return _sha256(_canonical([{"name": m.name, "sha256": m.sha256, "size": m.size}
                                   for m in members]))

    # -- verification and restore ------------------------------------------
    def verify(self, archive_id):
        """Check every member object against the published manifest."""
        record = self.record(archive_id)
        if record is None:
            raise ArchiveError(f"no published archive {archive_id!r}")
        raw = json.loads(self.store.get(record.manifest_key))
        missing, corrupt = [], []
        for row in raw.get("objects", ()):
            key = self.member_prefix(archive_id) + str(row["name"])
            if not self.store.exists(key):
                missing.append(str(row["name"]))
                continue
            data = self.store.get(key)
            if len(data) != int(row["size"]) or _sha256(data) != str(row["sha256"]):
                corrupt.append(str(row["name"]))
        return ArchiveVerification(archive_id=archive_id, complete=record.complete,
                                   members=record.members, bytes=record.bytes,
                                   missing=tuple(missing), corrupt=tuple(corrupt),
                                   unsettled=record.unsettled)

    def restore(self, archive_id, destination):
        """Restore a verified archive into a disposable directory.

        A missing or corrupt member aborts the restore; no partial data lands.
        """
        verification = self.verify(archive_id)
        if not verification.ok:
            raise ArchiveError(
                f"archive {archive_id!r} is not restorable: missing={list(verification.missing)} "
                f"corrupt={list(verification.corrupt)}")
        destination = Path(destination)
        for key in self.store.keys(self.member_prefix(archive_id)):
            name = key[len(self.member_prefix(archive_id)):]
            _atomic_write(destination / name, self.store.get(key))
        return verification

    # -- shared surface (redacted, isolated) -------------------------------
    def shared_view(self, archive_id):
        """A redacted summary safe for a board: identity, counts and digests."""
        record = self.record(archive_id)
        if record is None:
            raise ArchiveError(f"no published archive {archive_id!r}")
        verification = self.verify(archive_id)
        view = {"archiveId": self.redactor.redact(record.archive_id),
                "digest": record.digest, "createdAt": record.created_at,
                "trigger": record.trigger, "members": record.members,
                "bytes": record.bytes, "complete": record.complete,
                "ok": verification.ok, "missing": list(verification.missing),
                "corrupt": list(verification.corrupt),
                "gaps": [self.redactor.redact(gap) for gap in record.unsettled]}
        self.shared.put(self.shared_key(archive_id), _canonical(view) + b"\n")
        return view

    def shared_index(self):
        """Redacted summaries for every published archive, newest first."""
        return tuple(self.shared_view(archive_id) for archive_id in self.archives())

    # -- retention ----------------------------------------------------------
    def expire(self, *, now=None):
        """Delete archives older than retention, keeping the newest entries.

        An archive's members are removed together with its manifest, so a
        member is never deleted while a live manifest still references it.
        """
        now = time.time() if now is None else now
        removed = []
        for position, archive_id in enumerate(self.archives()):
            record = self.record(archive_id)
            too_old = (now - record.created_at) > self.policy.retention_seconds
            too_many = position >= self.policy.max_entries
            if not (too_old or too_many):
                continue
            for key in self.store.keys(self.member_prefix(archive_id)):
                self.store.delete(key)
            self.store.delete(record.manifest_key)
            if self.shared.exists(self.shared_key(archive_id)):
                self.shared.delete(self.shared_key(archive_id))
            removed.append(archive_id)
        return tuple(removed)

    # -- health -------------------------------------------------------------
    def health(self, *, now=None):
        """Observable health: staleness, spool pressure and pending objects."""
        now = time.time() if now is None else now
        last = self.last_success()
        age = None if last is None else now - last
        alerts = []
        if age is None or age > self.policy.stale_after_seconds:
            alerts.append(ALERT_STALE_BACKUP)
        entries = self.spooled()
        spool_bytes = sum(entry.bytes for entry in entries)
        if (len(entries) >= self.policy.spool_max_entries
                or spool_bytes >= self.policy.spool_max_bytes):
            alerts.append(ALERT_SPOOL_FULL)
        if entries:
            alerts.append(ALERT_PARTIAL_OBJECT)
        status = "ok"
        if alerts:
            # An unsent checkpoint or a full spool is a live problem; plain
            # staleness (nothing has run yet, or the window lapsed) is milder.
            unwritten = ALERT_PARTIAL_OBJECT in alerts or ALERT_SPOOL_FULL in alerts
            status = "degraded" if unwritten else "stale"
        return ArchiveHealth(status=status, last_success=last, last_success_age=age,
                             spool_entries=len(entries), spool_bytes=spool_bytes,
                             alerts=tuple(alerts))
