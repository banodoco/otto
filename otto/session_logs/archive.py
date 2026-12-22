"""LB-3: ship verifiable backups of the managed-worker session tree.

Task ``session-log-backup/LB-3`` ("Ship verifiable backups"). LB-1
(``otto.session_logs.inventory``) pins the collector inventory and the pack
contract; LB-2 (``otto.session_logs.capture``) records the live parent/child
tree. This module is the *durability boundary*: it turns the worker home into
content-addressed objects at a destination, publishes a manifest only when
every member is present and digest-verified, and retains or expires whole
generations.

What it consumes, read-only
---------------------------
* The worker home, packed by the reused LB-1 walk
  :func:`otto.session_logs.inventory.fallback_pack` -- the host has no
  whole-home pack command, so checkpoints run while the writer is still live
  and the reused native reader classifies each session (an unsettled session
  is named in ``unsettled`` but its bytes still travel).
* SR-2's :class:`otto.hosts.worker_checkpoint.Redactor` for the shared view,
  so one redaction rule serves every operator-facing surface.

Design decisions
----------------
* **The manifest is the publish point.** Objects are content-addressed
  (``objects/<sha256>``) and the manifest is written **last**, after every
  member is stored and read back with a matching digest. A reader that lists
  manifests therefore never sees a generation whose bytes are partial or
  corrupt, and an interrupted upload publishes nothing at all.
* **Backups are verifiable, not merely attempted.** Every stored object is
  fetched back and hashed before it is trusted; the object key *is* its
  digest, so a key that disagrees with its bytes is refused, never counted.
* **A lost upload is replayed, never re-issued blindly.** Pending objects and
  the pending manifest live in a **bounded spool** on disk. A restart drains
  the spool: an object already present is dropped without a second write, and a
  generation whose members have all landed is published on the replay pass.
  Replaying the same content yields the same generation id, so a re-run can
  never double-publish a backup.
* **The spool is bounded, and a full spool is an alert.** Staging more bytes
  than the cap refuses the checkpoint and raises ``spool-full``; the operator
  sees the reason instead of an unbounded disk.
* **Silence is an alert too.** ``check`` raises ``stale-backup`` when the
  newest published generation is older than the staleness window, and
  ``partial-archive`` while a generation is staged but unpublished.
* **Access is partitioned by scope.** Destination keys are prefixed with the
  workspace scope, and a manifest that names another scope is refused even if
  it is reached through this scope's prefix.
* **Retention never prunes the newest backups.** ``prune`` removes generations
  past the retention window beyond the newest ``keep``, then drops only the
  objects no surviving manifest still references (content addressing makes a
  shared member safe).

Everything here runs offline: no SDK, no credentials, no socket. The local
destination and the S3-compatible destination are exercised against
in-process fixtures; a real bucket remains an open limit for LB-4, recorded
rather than claimed.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import stat
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..hosts.worker_checkpoint import DEFAULT_REDACTOR, Redactor
from . import inventory

ARCHIVE_SCHEMA = 1
DEFAULT_INTERVAL = 30.0              # the 30-second checkpoint cadence
DEFAULT_RETRIES = 3                  # transient store failures per object
DEFAULT_SPOOL_BYTES = 64 * 1024 * 1024
DEFAULT_RETENTION_SECONDS = 24 * 3600.0
DEFAULT_KEEP = 2
STALE_FACTOR = 2.0                   # stale after two missed intervals

# Why a checkpoint ran. The forced events do not wait for the interval.
EVENT_INTERVAL = "interval"
EVENT_CHILD_COMPLETE = "child-complete"
EVENT_SHUTDOWN = "shutdown"
EVENT_PRE_DRAIN = "pre-drain"
EVENT_MANUAL = "manual"
FORCED_EVENTS = frozenset({EVENT_CHILD_COMPLETE, EVENT_SHUTDOWN, EVENT_PRE_DRAIN})
CHECKPOINT_EVENTS = frozenset({EVENT_INTERVAL, EVENT_MANUAL}) | FORCED_EVENTS

# Alert reasons. Each names an operator-visible condition, never a silent gap.
ALERT_STALE = "stale-backup"
ALERT_SPOOL_FULL = "spool-full"
ALERT_PARTIAL = "partial-archive"
ALERT_UPLOAD = "upload-failed"
ALERT_REASONS = (ALERT_STALE, ALERT_SPOOL_FULL, ALERT_PARTIAL, ALERT_UPLOAD)


class ArchiveError(ValueError):
    """A malformed request, an unusable destination or a bad archive."""


class DestinationError(ArchiveError):
    """The destination refused a read or write; the bytes are not landed."""


class UploadFailed(ArchiveError):
    """Every retry for one object was spent; nothing was published."""


class SpoolFull(ArchiveError):
    """The bounded spool would exceed its cap; the checkpoint is refused."""


class AccessDenied(ArchiveError):
    """The object exists but belongs to another workspace scope."""


class ArchiveNotFound(ArchiveError):
    """No published generation with that id in this scope."""


class ArchiveCorrupt(ArchiveError):
    """A stored manifest is malformed or disagrees with the schema."""


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


@contextmanager
def store_lock(path):
    """Hold an exclusive advisory lock on an enduring sibling lock file.

    The backup protocol (stage -> land -> publish -> drop -> prune) is a
    read-check-write sequence; two processes sharing one store must not
    interleave it. The lock is an enduring sibling ``.lock`` file -- never the
    spool or manifest that is atomically replaced -- opened and verified the
    same way ``otto.hosts.worker_limits`` guards its store.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        if not (stat.S_ISREG(st.st_mode) and st.st_nlink == 1):
            raise ArchiveError("archive-lock-unusable: aliased or non-regular lock file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Destinations: where the objects land.
# ---------------------------------------------------------------------------

class Destination(Protocol):
    """The narrow object-store surface the archiver needs."""

    def store(self, key, data):
        """Write ``data`` under ``key``, replacing any previous value."""

    def fetch(self, key):
        """Return the bytes at ``key`` or raise :class:`DestinationError`."""

    def keys(self, prefix):
        """Return every key starting with ``prefix``, sorted."""

    def remove(self, key):
        """Delete ``key`` if it exists; a missing key is not an error."""


class LocalDestination:
    """A directory tree standing in for an object store.

    Writes are atomic (temporary file plus ``os.replace``), so a reader sees
    either the previous object or the new one, never a half-written value.
    """

    def __init__(self, root):
        self.root = Path(root)

    def _path(self, key):
        return self.root / key

    def store(self, key, data):
        path = self._path(key)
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

    def fetch(self, key):
        try:
            return self._path(key).read_bytes()
        except OSError as exc:
            raise DestinationError(f"cannot read {key}: {exc}") from exc

    def keys(self, prefix):
        if not self.root.exists():
            return []
        found = []
        for path in self.root.rglob("*"):
            if path.is_file():
                key = path.relative_to(self.root).as_posix()
                if key.startswith(prefix):
                    found.append(key)
        return sorted(found)

    def remove(self, key):
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            return
        except OSError as exc:
            raise DestinationError(f"cannot remove {key}: {exc}") from exc


class S3Client(Protocol):
    """The subset of the boto3 client shape an S3-compatible store needs."""

    def put_object(self, **kwargs):
        ...

    def get_object(self, **kwargs):
        ...

    def list_objects_v2(self, **kwargs):
        ...

    def delete_object(self, **kwargs):
        ...


class S3Destination:
    """An S3-compatible destination over an injected client.

    The client is any object with the ``put_object`` / ``get_object`` /
    ``list_objects_v2`` / ``delete_object`` shape, so the tests drive it with an
    in-process fixture and the worker drives it with the real SDK-bound client.
    """

    def __init__(self, client, bucket, *, prefix=""):
        self.client = client
        self.bucket = bucket
        self.prefix = prefix.strip("/")

    def _full(self, key):
        return f"{self.prefix}/{key}" if self.prefix else key

    def store(self, key, data):
        try:
            self.client.put_object(Bucket=self.bucket, Key=self._full(key), Body=data)
        except Exception as exc:                      # noqa: BLE001 - transport-agnostic
            raise DestinationError(f"cannot write {key}: {exc}") from exc

    def fetch(self, key):
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=self._full(key))
            body = response["Body"]
        except Exception as exc:                      # noqa: BLE001
            raise DestinationError(f"cannot read {key}: {exc}") from exc
        return body.read() if hasattr(body, "read") else bytes(body)

    def keys(self, prefix):
        full = self._full(prefix)
        found, token = [], None
        while True:
            kwargs = {"Bucket": self.bucket, "Prefix": full}
            if token:
                kwargs["ContinuationToken"] = token
            try:
                response = self.client.list_objects_v2(**kwargs)
            except Exception as exc:                  # noqa: BLE001
                raise DestinationError(f"cannot list {prefix}: {exc}") from exc
            for row in response.get("Contents", ()):
                key = row["Key"]
                if self.prefix and key.startswith(self.prefix + "/"):
                    key = key[len(self.prefix) + 1:]
                found.append(key)
            if not response.get("IsTruncated"):
                return sorted(found)
            token = response.get("NextContinuationToken")

    def remove(self, key):
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self._full(key))
        except Exception as exc:                      # noqa: BLE001
            raise DestinationError(f"cannot remove {key}: {exc}") from exc


# ---------------------------------------------------------------------------
# The bounded spool: durable pending objects and pending manifests.
# ---------------------------------------------------------------------------

class Spool:
    """A bounded, content-addressed spool of objects not yet at the destination.

    Objects are keyed by their digest, so staging the same member twice costs
    no extra space and a later generation reuses an earlier one's bytes. Only
    object bytes count against ``capacity_bytes``; manifests are small metadata
    and always fit.
    """

    def __init__(self, root, *, capacity_bytes=DEFAULT_SPOOL_BYTES):
        if capacity_bytes < 0:
            raise ArchiveError("spool capacity must not be negative")
        self.root = Path(root)
        self.capacity_bytes = capacity_bytes
        self.objects_dir = self.root / "objects"
        self.manifests_dir = self.root / "manifests"
        self.full_path = self.root / "full.json"

    # -- objects ------------------------------------------------------------
    def objects(self):
        if not self.objects_dir.exists():
            return []
        return sorted(p.name for p in self.objects_dir.iterdir() if p.is_file())

    def object_bytes(self):
        return sum(p.stat().st_size for p in self.objects_dir.iterdir()
                   if p.is_file()) if self.objects_dir.exists() else 0

    @property
    def at_capacity(self):
        return self.object_bytes() >= self.capacity_bytes

    def has_object(self, digest):
        return (self.objects_dir / digest).is_file()

    def put_object(self, digest, data):
        """Stage ``data`` under its digest; refuse when the cap would break."""
        if self.has_object(digest):
            return False
        if self.object_bytes() + len(data) > self.capacity_bytes:
            raise SpoolFull(
                f"spool would hold more than {self.capacity_bytes} bytes")
        self.objects_dir.mkdir(parents=True, exist_ok=True)
        _atomic(self.objects_dir / digest, data)
        return True

    def read_object(self, digest):
        return (self.objects_dir / digest).read_bytes()

    def drop_object(self, digest):
        try:
            (self.objects_dir / digest).unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise ArchiveError(f"cannot drop spooled object {digest}: {exc}") from exc

    # -- pending manifests --------------------------------------------------
    def manifests(self):
        if not self.manifests_dir.exists():
            return []
        return sorted(p.stem for p in self.manifests_dir.iterdir() if p.is_file())

    def put_manifest(self, generation, payload):
        self.manifests_dir.mkdir(parents=True, exist_ok=True)
        _atomic(self.manifests_dir / f"{generation}.json", _canonical(payload) + b"\n")

    def read_manifest(self, generation):
        try:
            return json.loads((self.manifests_dir / f"{generation}.json").read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise ArchiveError(f"cannot read pending manifest {generation}: {exc}") from exc

    def drop_manifest(self, generation):
        try:
            (self.manifests_dir / f"{generation}.json").unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise ArchiveError(f"cannot drop pending manifest {generation}: {exc}") from exc

    # -- the full condition -------------------------------------------------
    def mark_full(self, detail):
        """Record that the cap refused an object, so the alert survives a pass."""
        _atomic(self.full_path, _canonical({"detail": str(detail)}) + b"\n")

    def clear_full(self):
        try:
            self.full_path.unlink()
        except FileNotFoundError:
            pass

    @property
    def full_reason(self):
        """Why the cap last refused an object, or None when it has not."""
        try:
            return json.loads(self.full_path.read_text()).get("detail")
        except (OSError, ValueError, AttributeError):
            return None


def _atomic(path, data):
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


# ---------------------------------------------------------------------------
# The manifest: one published, verifiable generation.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ObjectRef:
    name: str
    sha256: str
    size: int


def generation_of(*, version, method, complete, missing, unsettled, members):
    """The stable id of one generation: its content, not its timing.

    Re-running a checkpoint over unchanged bytes yields the same id, so a
    replay can neither double-publish nor fork the backup history.
    """
    payload = {
        "version": version, "method": method, "complete": bool(complete),
        "missing": list(missing), "unsettled": list(unsettled),
        "members": [[m.name, m.sha256, m.size] for m in members],
    }
    return _digest(_canonical(payload))[:32]


@dataclass(frozen=True)
class ArchiveManifest:
    """One published backup generation, with the evidence it is whole."""

    schema: int
    scope: str
    generation: str
    created_at: float
    event: str
    interval: float
    version: str
    method: str
    complete: bool
    members: tuple
    missing: tuple = ()
    unsettled: tuple = ()
    root: str | None = None
    excluded: tuple = ()   # symlinks / foreign files deliberately not packed

    def to_dict(self):
        return {
            "schema": self.schema, "scope": self.scope, "generation": self.generation,
            "created_at": self.created_at, "event": self.event, "interval": self.interval,
            "version": self.version, "method": self.method, "complete": self.complete,
            "root": self.root, "missing": list(self.missing),
            "unsettled": list(self.unsettled), "excluded": list(self.excluded),
            "members": [{"name": m.name, "sha256": m.sha256, "size": m.size}
                        for m in self.members],
        }

    def to_pack_dict(self):
        """The manifest in LB-1's pack shape, so ``inventory.unpack`` reads it."""
        return {
            "schema": inventory.PACK_SCHEMA, "ompVersion": self.version,
            "method": self.method, "complete": self.complete, "root": self.root,
            "missing": list(self.missing), "unsettled": list(self.unsettled),
            "excluded": list(self.excluded),
            "members": [{"name": m.name, "sha256": m.sha256, "size": m.size}
                        for m in self.members],
        }

    @classmethod
    def from_dict(cls, row):
        if not isinstance(row, dict) or row.get("schema") != ARCHIVE_SCHEMA:
            raise ArchiveCorrupt("unexpected archive manifest schema")
        try:
            members = tuple(ObjectRef(name=str(m["name"]), sha256=str(m["sha256"]),
                                      size=int(m["size"])) for m in row["members"])
            manifest = cls(
                schema=ARCHIVE_SCHEMA, scope=str(row["scope"]),
                generation=str(row["generation"]), created_at=float(row["created_at"]),
                event=str(row["event"]), interval=float(row["interval"]),
                version=str(row["version"]), method=str(row["method"]),
                complete=bool(row["complete"]), members=members,
                missing=tuple(row.get("missing", ())), unsettled=tuple(row.get("unsettled", ())),
                root=row.get("root"), excluded=tuple(row.get("excluded", ())))
        except (KeyError, TypeError, ValueError) as exc:
            raise ArchiveCorrupt(f"malformed archive manifest: {exc}") from exc
        if manifest.generation != generation_of(
                version=manifest.version, method=manifest.method, complete=manifest.complete,
                missing=manifest.missing, unsettled=manifest.unsettled, members=members):
            raise ArchiveCorrupt("manifest id disagrees with its contents")
        return manifest

    @property
    def bytes(self):
        return sum(m.size for m in self.members)


# ---------------------------------------------------------------------------
# Alerts and receipts.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Alert:
    """One operator-visible condition, never a silent failure."""

    reason: str
    detail: str
    generation: str | None = None

    def __post_init__(self):
        if self.reason not in ALERT_REASONS:
            raise ArchiveError(f"unknown alert reason: {self.reason!r}")

    def render(self, redactor=DEFAULT_REDACTOR):
        line = f"{self.reason}: {self.detail}"
        if self.generation:
            line += f" (generation {self.generation})"
        return redactor.redact(line)


@dataclass(frozen=True)
class BackupReceipt:
    """The explained outcome of one checkpoint, safe to retain and report."""

    generation: str | None
    event: str
    published: bool
    complete: bool
    replayed: bool
    uploaded: int
    objects: int
    bytes: int
    spool_bytes: int
    alerts: tuple = ()

    def render(self, redactor=DEFAULT_REDACTOR):
        state = "published" if self.published else "pending"
        head = (f"backup {self.generation or '-'} {state} "
                f"objects={self.objects} bytes={self.bytes} "
                f"uploaded={self.uploaded} spool={self.spool_bytes}")
        lines = [redactor.redact(head)]
        lines.extend(alert.render(redactor) for alert in self.alerts)
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# The archiver.
# ---------------------------------------------------------------------------

class SessionArchiver:
    """Publish verifiable backups of one worker home to one destination.

    ``home`` holds ``sessions/`` as LB-1 expects; ``destination`` is a
    :class:`LocalDestination` or :class:`S3Destination`; ``scope`` is the
    workspace partition the backup belongs to.
    """

    def __init__(self, home, destination, *, version, scope, spool=None,
                 interval=DEFAULT_INTERVAL, retries=DEFAULT_RETRIES,
                 retention_seconds=DEFAULT_RETENTION_SECONDS, keep=DEFAULT_KEEP,
                 redactor=None, clock=time.time, enrolled_roots=()):
        if version not in inventory.SUPPORTED_VERSIONS:
            raise ArchiveError(f"unsupported OMP version: {version!r}")
        if not isinstance(scope, str) or not scope.strip():
            raise ArchiveError("scope must be a non-empty string")
        if retries < 0:
            raise ArchiveError("retries must not be negative")
        if keep < 1:
            raise ArchiveError("keep must be at least one generation")
        self.home = Path(home)
        self.destination = destination
        self.version = version
        self.scope = scope.strip()
        self.spool = spool if spool is not None else Spool(self.home / "spool")
        self.interval = float(interval)
        self.retries = int(retries)
        self.retention_seconds = float(retention_seconds)
        self.keep = int(keep)
        self.redactor = redactor or DEFAULT_REDACTOR
        self.clock = clock
        self.enrolled_roots = tuple(enrolled_roots)
        self.prefix = f"archives/{self.scope}"
        self._lock_path = self.spool.root / ".archive.lock"
        self._started = self.clock()
        self._last_attempt = self._started - self.interval
        published = self.generations()
        self._last_success = published[0].created_at if published else None

    def _locked(self):
        """Serialize a whole store protocol against other processes."""
        return store_lock(self._lock_path)

    # -- keys ---------------------------------------------------------------
    @property
    def _objects_prefix(self):
        return f"{self.prefix}/objects/"

    @property
    def _manifests_prefix(self):
        return f"{self.prefix}/manifests/"

    def _object_key(self, digest):
        return f"{self._objects_prefix}{digest}"

    def _manifest_key(self, generation):
        return f"{self._manifests_prefix}{generation}.json"

    def _now(self, now):
        return self.clock() if now is None else float(now)

    # -- destination verification ------------------------------------------
    def _store_verified(self, key, digest, data):
        """Store ``data`` at ``key`` and read it back; only a match is landed."""
        last = None
        for attempt in range(self.retries + 1):
            try:
                self.destination.store(key, data)
                landed = self.destination.fetch(key)
            except DestinationError as exc:
                last = exc
            else:
                if _digest(landed) == digest:
                    return
                last = DestinationError(f"{key}: stored bytes disagree with their digest")
            if attempt < self.retries:
                continue
        raise UploadFailed(f"gave up on {key} after {self.retries + 1} attempts: {last}")

    def _present(self, digest):
        try:
            return _digest(self.destination.fetch(self._object_key(digest))) == digest
        except DestinationError:
            return False

    def _published(self, generation):
        return self._manifest_key(generation) in self.destination.keys(self._manifests_prefix)

    # -- drain --------------------------------------------------------------
    def drain(self, now=None):
        """Push pending objects and publish any generation now complete.

        An object already present is dropped without a second write; a
        generation whose members have all landed is published on this pass.
        Returns the number of objects actually uploaded. The whole pass runs
        under the store lock, so a concurrent checkpoint or prune cannot
        interleave with it.
        """
        with self._locked():
            return self._drain(now)

    def _drain(self, now=None):
        uploaded = 0
        for digest in self.spool.objects():
            data = self.spool.read_object(digest)
            if not self._present(digest):
                self._store_verified(self._object_key(digest), digest, data)
                uploaded += 1
            self.spool.drop_object(digest)
        for generation in list(self.spool.manifests()):
            manifest = ArchiveManifest.from_dict(self.spool.read_manifest(generation))
            if all(self._present(member.sha256) for member in manifest.members):
                self._publish(manifest)
                self.spool.drop_manifest(generation)
        if not self.spool.objects() and not self.spool.manifests():
            self.spool.clear_full()          # the cap is no longer refusing
        return uploaded

    def _publish(self, manifest):
        """Write the manifest object -- the only act that publishes a backup."""
        self.destination.store(self._manifest_key(manifest.generation),
                               _canonical(manifest.to_dict()) + b"\n")

    # -- checkpoints --------------------------------------------------------
    def due(self, now=None):
        """True when the interval checkpoint is owed."""
        return self._now(now) - self._last_attempt >= self.interval

    def tick(self, now=None):
        """Run the interval checkpoint when due, else do nothing."""
        if not self.due(now):
            return None
        return self.checkpoint(EVENT_INTERVAL, now=now)

    def flush(self, event=EVENT_MANUAL, now=None):
        """Run a checkpoint now for a forced event (child, shutdown, drain)."""
        if event not in CHECKPOINT_EVENTS:
            raise ArchiveError(f"unknown checkpoint event: {event!r}")
        return self.checkpoint(event, now=now)

    def checkpoint(self, event=EVENT_INTERVAL, now=None):
        """Pack the home, ship every object, and publish when it is whole.

        The whole pack -> stage -> land -> publish sequence runs under the
        store lock, so a concurrent checkpoint, drain or prune cannot observe
        or disturb a half-built generation.
        """
        if event not in CHECKPOINT_EVENTS:
            raise ArchiveError(f"unknown checkpoint event: {event!r}")
        with self._locked():
            return self._checkpoint(event, now)

    def _checkpoint(self, event, now):
        now = self._now(now)
        self._last_attempt = now
        alerts = []
        try:
            uploaded = self._drain(now)
        except UploadFailed as exc:
            alerts.append(Alert(ALERT_UPLOAD, str(exc)))
            return self._receipt(None, event, False, False, False, 0, alerts)
        staging = Path(tempfile.mkdtemp(dir=self._staging_root(), prefix="pack-"))
        try:
            pack = inventory.fallback_pack(self.home, version=self.version,
                                           destination=staging,
                                           enrolled_roots=self.enrolled_roots)
            manifest = self._manifest(event, now, pack)
            if self._published(manifest.generation) and self._objects_present(manifest):
                # Same content, already verifiable: a replay, not a new backup.
                # ``complete`` is the manifest's own verdict, never assumed, and
                # the stored objects are rechecked rather than trusted.
                self._last_success = now
                return self._receipt(manifest, event, True, manifest.complete, True,
                                     uploaded, alerts)
            try:
                for member in manifest.members:
                    data = (staging / "members" / member.name).read_bytes()
                    self.spool.put_object(member.sha256, data)
            except SpoolFull as exc:
                self.spool.mark_full(str(exc))
                alerts.append(Alert(ALERT_SPOOL_FULL, str(exc), manifest.generation))
                return self._receipt(manifest, event, False, manifest.complete,
                                     False, uploaded, alerts)
            self.spool.put_manifest(manifest.generation, manifest.to_dict())
            try:
                uploaded += self._drain(now)
            except UploadFailed as exc:
                alerts.append(Alert(ALERT_UPLOAD, str(exc), manifest.generation))
                return self._receipt(manifest, event, False, manifest.complete,
                                     False, uploaded, alerts)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        published = self._published(manifest.generation)
        if published:
            self._last_success = now
        else:
            alerts.append(Alert(ALERT_PARTIAL, "generation staged but not published",
                                manifest.generation))
        return self._receipt(manifest, event, published, manifest.complete, False,
                             uploaded, alerts)

    def _objects_present(self, manifest):
        """True only when every member is stored and digest-verified."""
        return all(self._present(member.sha256) for member in manifest.members)

    def _staging_root(self):
        root = self.spool.root
        root.mkdir(parents=True, exist_ok=True)
        return str(root)

    def _manifest(self, event, now, pack):
        members = tuple(ObjectRef(name=m.name, sha256=m.sha256, size=m.size)
                        for m in pack.members)
        generation = generation_of(version=pack.version, method=pack.method,
                                   complete=pack.complete, missing=pack.missing,
                                   unsettled=pack.unsettled, members=members)
        return ArchiveManifest(
            schema=ARCHIVE_SCHEMA, scope=self.scope, generation=generation,
            created_at=now, event=event, interval=self.interval,
            version=pack.version, method=pack.method, complete=pack.complete,
            members=members, missing=tuple(pack.missing),
            unsettled=tuple(pack.unsettled), root=pack.root,
            excluded=tuple(pack.excluded))

    def _receipt(self, manifest, event, published, complete, replayed, uploaded, alerts):
        return BackupReceipt(
            generation=None if manifest is None else manifest.generation,
            event=event, published=published, complete=complete, replayed=replayed,
            uploaded=uploaded,
            objects=0 if manifest is None else len(manifest.members),
            bytes=0 if manifest is None else manifest.bytes,
            spool_bytes=self.spool.object_bytes(), alerts=tuple(alerts))

    # -- health -------------------------------------------------------------
    def alerts(self, now=None):
        """Every operator-visible condition right now, newest state first."""
        now = self._now(now)
        found = []
        refused = self.spool.full_reason
        if refused:
            found.append(Alert(ALERT_SPOOL_FULL, refused))
        elif self.spool.at_capacity:
            found.append(Alert(ALERT_SPOOL_FULL,
                               f"spool holds {self.spool.object_bytes()} of "
                               f"{self.spool.capacity_bytes} bytes"))
        pending = self.spool.manifests()
        for generation in pending:
            found.append(Alert(ALERT_PARTIAL, "generation staged but not published",
                               generation))
        baseline = self._last_success if self._last_success is not None else self._started
        if now - baseline > self.stale_after:
            found.append(Alert(ALERT_STALE,
                               f"no published backup for {now - baseline:.1f}s"))
        return tuple(found)

    @property
    def stale_after(self):
        return self.interval * STALE_FACTOR

    # -- reading ------------------------------------------------------------
    def generations(self):
        """Every published generation in this scope, newest first."""
        found = []
        for key in self.destination.keys(self._manifests_prefix):
            name = key[len(self._manifests_prefix):]
            if not name.endswith(".json"):
                continue
            found.append(self.read(name[:-5]))
        return tuple(sorted(found, key=lambda m: (m.created_at, m.generation), reverse=True))

    def read(self, generation):
        """Read one published manifest, refusing a foreign scope's backup."""
        try:
            raw = self.destination.fetch(self._manifest_key(generation))
        except DestinationError as exc:
            raise ArchiveNotFound(f"no published generation {generation}") from exc
        try:
            row = json.loads(raw)
        except ValueError as exc:
            raise ArchiveCorrupt(f"unreadable manifest {generation}: {exc}") from exc
        manifest = ArchiveManifest.from_dict(row)
        if manifest.scope != self.scope:
            raise AccessDenied(
                f"generation {generation} belongs to scope {manifest.scope!r}")
        return manifest

    def restore(self, generation, destination):
        """Materialise one generation, verifying every member's digest.

        Reuses LB-1's ``inventory.unpack``, so a member whose bytes disagree
        with the manifest aborts the restore rather than landing partial data.
        The whole read runs under the store lock so a concurrent prune cannot
        remove a member between verification and writing.
        """
        with self._locked():
            return self._restore(generation, destination)

    def _restore(self, generation, destination):
        manifest = self.read(generation)
        if not manifest.complete:
            raise ArchiveCorrupt(f"generation {generation} is not complete")
        staging = Path(tempfile.mkdtemp(dir=self._staging_root(), prefix="restore-"))
        try:
            (staging / "members").mkdir(parents=True, exist_ok=True)
            for member in manifest.members:
                try:
                    data = self.destination.fetch(self._object_key(member.sha256))
                except DestinationError as exc:
                    raise ArchiveCorrupt(
                        f"{member.name}: member bytes are absent") from exc
                if _digest(data) != member.sha256:
                    raise ArchiveCorrupt(f"{member.name}: bytes disagree with the manifest")
                target = staging / "members" / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            (staging / "manifest.json").write_bytes(
                _canonical(manifest.to_pack_dict()) + b"\n")
            inventory.unpack(staging, destination)
            return manifest
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    # -- retention ----------------------------------------------------------
    def prune(self, now=None):
        """Expire old generations, then drop only unreferenced objects.

        The newest ``keep`` generations always survive; beyond them, a
        generation is removed once it is older than the retention window. A
        member still named by a surviving manifest is never deleted, so
        content-addressed sharing cannot break a live backup.

        Objects a **pending** generation owns (staged and landed but not yet
        published, or interrupted mid-publish) are protected too: dropping them
        before their manifest is published would strand the upload, since no
        published manifest would reference the objects the spool still needs.
        Runs under the store lock so it cannot race a publish.
        """
        with self._locked():
            return self._prune(now)

    def _prune(self, now=None):
        now = self._now(now)
        generations = self.generations()
        removed = []
        for manifest in generations[self.keep:]:
            if now - manifest.created_at >= self.retention_seconds:
                self.destination.remove(self._manifest_key(manifest.generation))
                removed.append(manifest.generation)
        surviving = self.generations()
        referenced = {member.sha256 for manifest in surviving for member in manifest.members}
        for generation in self.spool.manifests():
            pending = ArchiveManifest.from_dict(self.spool.read_manifest(generation))
            referenced |= {member.sha256 for member in pending.members}
        for key in self.destination.keys(self._objects_prefix):
            if key[len(self._objects_prefix):] not in referenced:
                self.destination.remove(key)
        return tuple(removed)

    # -- shared view --------------------------------------------------------
    def shared_view(self, now=None):
        """A redacted operator view: counts, ids and masked names only.

        The full manifests stay in the archive; this text is what a shared
        surface may show, so every member name and gap goes through SR-2's
        redactor and no workspace path is rendered.
        """
        lines = [f"scope: {self.redactor.redact(self.scope)}"]
        for manifest in self.generations():
            lines.append(
                f"- {manifest.generation} {manifest.event} "
                f"objects={len(manifest.members)} bytes={manifest.bytes} "
                f"complete={'yes' if manifest.complete else 'no'}")
            for name in manifest.unsettled:
                lines.append(f"    unsettled: {self.redactor.redact(name)}")
            for name in manifest.excluded:
                lines.append(f"    excluded: {self.redactor.redact(name)}")
        for alert in self.alerts(now):
            lines.append(f"! {alert.render(self.redactor)}")
        return "\n".join(lines)
