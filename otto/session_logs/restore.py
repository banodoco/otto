"""LB-4: restore a managed-worker session tree on a clean machine.

Task ``session-log-backup/LB-4`` ("Restore on a clean machine"). This module is
the operator half of the backup chain: it looks up a published LB-3 archive,
proves what it holds, and rebuilds the worker home on a machine that never had
it -- the session records, the launch edges, the child results, the versioned
manifest tree and the private invocation references SR-1a needs to resolve the
history of an attempt after the original machine is gone.

Sources, consumed read-only
---------------------------
* LB-1 ``otto.session_logs.inventory`` -- the pack contract (``manifest.json``
  plus ``members/``), the native reader adapter (:func:`read_session`) and the
  tree reconciliation (:func:`discover_tree`). LB-4 adds no second parser. A
  *restorable home pack* is the home itself, so its members are home-relative
  (``sessions/...``, ``manifests/...``); LB-1's own ``fallback_pack`` packs the
  session directory alone, which is why :func:`pack_home` exists here.
* LB-3 ``otto.session_logs.archive`` -- the object store, the published
  :class:`~otto.session_logs.archive.CheckpointRecord` and ``verify``. The
  store is only ever *read* by this module; nothing here publishes or deletes.
* SR-2 ``otto.hosts.worker_checkpoint`` -- the :class:`Redactor` and the
  manifest shape (``manifests/<attempt_id>/<version>-<sequence>.json``) that
  travels inside the pack.
* SR-1 ``otto.hosts.session_index`` -- :func:`validate_manifest` and the index
  the recovered manifests feed.

Design decisions
----------------
* **Identity is read from the archive, never guessed from its key.** An
  operator asks for a run/task/attempt; the catalog reads the manifest members
  named by the LB-3 manifest document and matches on what they *declare*. An
  archive with no manifest tree cannot be matched and is refused, not restored
  blind.
* **A restore is verified before it writes.** :func:`plan_restore` reports the
  integrity of every member first; :func:`restore` refuses on any missing or
  corrupt member (:class:`IntegrityFailure`) rather than landing partial data,
  and the write itself goes through LB-3's verified ``restore``.
* **Another workspace is refused, not merged.** A scope that names a workspace
  the archive does not declare, or a destination that already holds a different
  home, is refused (:class:`ForeignWorkspace`), so two workers are never
  silently fused.
* **The missing tail is disclosed, not hidden.** The last checkpoint lags the
  live home; with the live home still available LB-4 names every record it did
  not commit (``missing_tail``) instead of implying the restore is complete.
* **Shared surfaces are redacted.** The operator report, the board summary and
  any index LB-4 writes pass through SR-2's :class:`Redactor`, so a synthetic
  secret in a transcript never reaches an issue, an index or an operator log.
  The private restored bytes are exact and are never copied into a shared
  surface.

Not proved here (missing evidence)
----------------------------------
A real AWS S3 endpoint, real credentials and a real cross-machine move are out
of scope for this offline file; the live S3 restoration belongs to FQ-5. The
store contract is proved over a local directory store and an in-process
S3-compatible fixture.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .archive import MANIFEST_NAME, Archive, ArchiveError
from .inventory import (LIFECYCLE_NAME, OMP_19_6_1, PACK_SCHEMA, PackManifest,
                        PackMember, TreeInventory, discover_tree, read_session)
from ..hosts import omp_controller as controller
from ..hosts import session_index
from ..hosts.worker_checkpoint import DEFAULT_REDACTOR, Redactor


RESTORE_SCHEMA = 1
SESSIONS_DIR = "sessions"
MANIFESTS_DIR = "manifests"
LOG_NAME = "restore.log"
INDEX_NAME = "restore-index.json"


class RestoreError(ValueError):
    """A malformed scope, unusable archive or a refused restore."""


class NothingToRestore(RestoreError):
    """No published archive matches the requested scope."""


class AmbiguousRestore(RestoreError):
    """More than one attempt matches; the operator must name the attempt."""


class ForeignWorkspace(RestoreError):
    """The archive or the destination belongs to another workspace."""


class IntegrityFailure(RestoreError):
    """A member is missing or its bytes disagree with the manifest."""

    def __init__(self, report):
        self.report = report
        super().__init__(
            f"archive {report.archive_id!r} is not restorable: "
            f"missing={list(report.missing)} corrupt={list(report.corrupt)}")


# ---------------------------------------------------------------------------
# Small helpers.
# ---------------------------------------------------------------------------

def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise RestoreError(f"{name} must be a non-empty string")
    if any(ord(char) < 32 for char in value):
        raise RestoreError(f"{name} contains control characters")
    return value.strip()


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _atomic_write(path, data):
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


def _home_names(root):
    """The home-relative file names under ``root`` (the member namespace)."""
    home = Path(root)
    if not home.is_dir():
        return ()
    return tuple(sorted(path.relative_to(home).as_posix()
                        for path in home.rglob("*") if path.is_file()))


# ---------------------------------------------------------------------------
# The operator's request: what to bring back, and for whom.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Scope:
    """The assignment an operator wants restored."""

    run: str
    task: str
    workspace: str | None = None
    repo: str | None = None
    issue: int | None = None
    attempt_id: str | None = None
    generation: int | None = None

    def __post_init__(self):
        _text(self.run, "run")
        _text(self.task, "task")
        if (self.repo is None) != (self.issue is None):
            raise RestoreError("a scope needs both a repository and an issue, or neither")
        if self.repo is not None:
            session_index.parse_board_url(f"{self.repo}#{self.issue}")
        if self.generation is not None and (
                isinstance(self.generation, bool)
                or not isinstance(self.generation, int)
                or self.generation < 0):
            raise RestoreError("generation must be an integer >= 0")
        if self.attempt_id is not None:
            _text(self.attempt_id, "attempt_id")

    def to_dict(self):
        return {"run": self.run, "task": self.task, "workspace": self.workspace,
                "repo": self.repo, "issue": self.issue,
                "attempt_id": self.attempt_id, "generation": self.generation}


# ---------------------------------------------------------------------------
# What the catalog sees: one published archive with the identity it declares.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ArchiveEntry:
    """A published archive plus the identity its manifest tree declares."""

    archive_id: str
    created_at: float
    omp_version: str
    method: str
    complete: bool
    members: int
    bytes: int
    manifests: tuple
    run: str | None = None
    task: str | None = None
    workspace: str | None = None
    repo: str | None = None
    issue: int | None = None
    attempt_ids: tuple = ()
    generations: tuple = ()
    brief_digests: tuple = ()      # ((attempt_id, digest-or-None), ...)
    invocations: tuple = ()
    next_steps: tuple = ()         # ((attempt_id, declared next step), ...)

    def matches(self, scope):
        """Whether this archive answers ``scope`` (workspace is checked apart)."""
        if self.run != scope.run or self.task != scope.task:
            return False
        if scope.attempt_id is not None and scope.attempt_id not in self.attempt_ids:
            return False
        if scope.repo is not None and self.repo != scope.repo:
            return False
        if scope.issue is not None and self.issue != scope.issue:
            return False
        if scope.generation is not None and scope.generation not in self.generations:
            return False
        return True

    def to_dict(self):
        return {
            "archive_id": self.archive_id, "created_at": self.created_at,
            "omp_version": self.omp_version, "method": self.method,
            "complete": self.complete, "members": self.members, "bytes": self.bytes,
            "manifests": list(self.manifests), "run": self.run, "task": self.task,
            "workspace": self.workspace, "repo": self.repo, "issue": self.issue,
            "attempt_ids": list(self.attempt_ids),
            "generations": list(self.generations),
            "brief_digests": [list(item) for item in self.brief_digests],
            "invocations": list(self.invocations),
        }


@dataclass(frozen=True)
class IntegrityReport:
    """The result of checking a published archive, for an operator or a board."""

    archive_id: str
    ok: bool
    complete: bool
    members: int
    bytes: int
    verified: int
    missing: tuple
    corrupt: tuple
    unsettled: tuple
    missing_tail: tuple
    manifests: tuple
    attempt_ids: tuple
    brief_digests: tuple
    invocations: tuple
    children: tuple
    next_steps: tuple = ()     # ((attempt_id, declared next step), ...)

    def to_dict(self):
        return {
            "archive_id": self.archive_id, "ok": self.ok, "complete": self.complete,
            "members": self.members, "bytes": self.bytes, "verified": self.verified,
            "missing": list(self.missing), "corrupt": list(self.corrupt),
            "unsettled": list(self.unsettled),
            "missing_tail": list(self.missing_tail),
            "manifests": list(self.manifests),
            "attempt_ids": list(self.attempt_ids),
            "brief_digests": [list(item) for item in self.brief_digests],
            "invocations": list(self.invocations), "children": list(self.children),
            "next_steps": [list(item) for item in self.next_steps],
        }


@dataclass(frozen=True)
class RestorePlan:
    """A dry run: the archive that would be used and its integrity."""

    entry: ArchiveEntry
    report: IntegrityReport

    @property
    def ok(self):
        return self.report.ok

    def to_dict(self):
        return {"entry": self.entry.to_dict(), "report": self.report.to_dict()}


@dataclass(frozen=True)
class RestoredHome:
    """A verified home rebuilt on a clean machine, plus what it proves."""

    destination: str
    version: str
    entry: ArchiveEntry
    report: IntegrityReport
    inventory: TreeInventory
    manifests: tuple
    index: dict
    foreign_known: bool = True

    def to_dict(self):
        return {
            "destination": self.destination, "version": self.version,
            "archive_id": self.entry.archive_id, "report": self.report.to_dict(),
            "sessions": {
                "roots": len(self.inventory.roots),
                "children": len(self.inventory.children),
                "failed_children": len(self.inventory.failed_children),
                "nested_children": len(self.inventory.nested_children),
                "attachments": len(self.inventory.attachments),
                "foreign": len(self.inventory.foreign) if self.foreign_known else None,
                "missing_blobs": list(self.inventory.missing_blobs),
                "conflicts": list(self.inventory.conflicts),
            },
            "attempts": len(self.manifests),
        }


# ---------------------------------------------------------------------------
# The catalog: a read-only operator lookup over published archives.
# ---------------------------------------------------------------------------

class ArchiveCatalog:
    """A read-only lookup over one LB-3 archive store.

    Identity is taken from the manifest tree inside each pack, so the lookup is
    exact even though the archive key is opaque. Nothing here writes to the
    store.
    """

    def __init__(self, archive, *, redactor=DEFAULT_REDACTOR):
        if not isinstance(archive, Archive):
            raise RestoreError("a catalog needs an otto.session_logs.archive.Archive")
        self.archive = archive
        self.store = archive.store
        self.redactor = redactor if redactor is not None else DEFAULT_REDACTOR

    # -- reading one archive ------------------------------------------------
    def _document(self, archive_id):
        """The published LB-3 manifest document (record fields plus member rows)."""
        record = self.archive.record(archive_id)
        if record is None:
            return None, None
        try:
            document = json.loads(self.store.get(record.manifest_key))
        except (ArchiveError, ValueError, UnicodeError) as exc:
            raise RestoreError(f"unreadable manifest for {archive_id!r}: {exc}") from exc
        if not isinstance(document, dict) or not isinstance(document.get("objects"), list):
            raise RestoreError(f"manifest for {archive_id!r} has no member rows")
        return record, document

    @staticmethod
    def _rows(document):
        return tuple(document["objects"])

    def _manifest_members(self, document):
        return tuple(sorted(str(row["name"]) for row in self._rows(document)
                            if str(row.get("name", "")).startswith(MANIFESTS_DIR + "/")))

    def _read_member(self, archive_id, name):
        return self.store.get(self.archive.member_prefix(archive_id) + name)

    def _declared(self, archive_id, names):
        """The SR-1 manifests a pack carries, validated; unreadable rows are skipped.

        Each item is ``(validated, raw)`` so the raw document can still supply
        the operator-facing resume step, which SR-1's normaliser drops.
        """
        items = []
        for name in names:
            try:
                raw = json.loads(self._read_member(archive_id, name))
            except (ArchiveError, ValueError, UnicodeError):
                continue
            try:
                items.append((session_index.validate_manifest(raw), raw))
            except session_index.SessionIndexError:
                continue
        return tuple(items)

    @staticmethod
    def _first(values):
        for value in values:
            if value not in (None, ""):
                return value
        return None

    def _entry(self, record, document, names, declared):
        items = [item for item, _raw in declared]
        return ArchiveEntry(
            archive_id=record.archive_id, created_at=record.created_at,
            omp_version=record.omp_version, method=record.method,
            complete=record.complete, members=record.members, bytes=record.bytes,
            manifests=names,
            run=self._first(item["run"] for item in items),
            task=self._first(item["task"] for item in items),
            workspace=self._first(item["workspace"] for item in items),
            repo=self._first(item["repo"] for item in items),
            issue=self._first(item["issue"] for item in items),
            attempt_ids=tuple(sorted({item["attempt_id"] for item in items})),
            generations=tuple(sorted({item["generation"] for item in items
                                      if item["generation"] is not None})),
            brief_digests=tuple((item["attempt_id"], item["brief_digest"])
                                for item in items),
            invocations=tuple(sorted({name for item in items
                                      for name in item["invocations"]})),
            next_steps=tuple((item["attempt_id"],
                              self.redactor.redact((raw.get("checkpoint") or {}).get("next_step")))
                             for item, raw in declared),
        )

    def entry(self, archive_id):
        """The identity view of one published archive, or ``None``."""
        record, document = self._document(archive_id)
        if record is None:
            return None
        names = self._manifest_members(document)
        declared = self._declared(archive_id, names)
        return self._entry(record, document, names, declared)

    def entries(self):
        """Every published archive, as an identity view."""
        found = []
        for archive_id in self.archive.archives():
            item = self.entry(archive_id)
            if item is not None:
                found.append(item)
        return tuple(found)

    def lookup(self, scope):
        """The one archive that answers ``scope``; refuse none or many.

        A single attempt may publish several archives (a re-checkpoint): the
        newest *complete* one wins. A scope that names only a task and matches
        more than one attempt is refused rather than guessed.
        """
        matches = [item for item in self.entries() if item.matches(scope)]
        if not matches:
            raise NothingToRestore(
                f"no published archive matches run={scope.run!r} task={scope.task!r}"
                + (f" attempt={scope.attempt_id!r}" if scope.attempt_id else ""))
        if scope.attempt_id is None:
            attempts = {item.attempt_ids for item in matches}
            if len(attempts) > 1:
                candidates = sorted({attempt for item in matches
                                     for attempt in item.attempt_ids})
                raise AmbiguousRestore(
                    f"run={scope.run!r} task={scope.task!r} matches "
                    f"{len(candidates)} attempts: {candidates}; name the attempt")
        complete = [item for item in matches if item.complete] or matches
        return max(complete, key=lambda item: item.created_at)

    # -- integrity ----------------------------------------------------------
    def inspect(self, entry, *, live_root=None):
        """Verify one archive and disclose its gaps and any uncommitted tail."""
        _record, document = self._document(entry.archive_id)
        verification = self.archive.verify(entry.archive_id)
        rows = self._rows(document)
        missing = tuple(verification.missing)
        corrupt = tuple(verification.corrupt)
        children = tuple(sorted(str(row["name"]) for row in rows
                                if str(row["name"]).endswith(".result.json")))
        missing_tail = ()
        if live_root is not None:
            archived = {str(row["name"]) for row in rows}
            missing_tail = tuple(name for name in _home_names(live_root)
                                 if name not in archived)
        return IntegrityReport(
            archive_id=entry.archive_id, ok=verification.ok,
            complete=verification.complete, members=verification.members,
            bytes=verification.bytes,
            verified=len(rows) - len(missing) - len(corrupt),
            missing=missing, corrupt=corrupt,
            unsettled=tuple(verification.unsettled), missing_tail=missing_tail,
            manifests=entry.manifests, attempt_ids=entry.attempt_ids,
            brief_digests=entry.brief_digests, invocations=entry.invocations,
            children=children, next_steps=entry.next_steps)


# ---------------------------------------------------------------------------
# Planning and restoring.
# ---------------------------------------------------------------------------

def _require_workspace(entry, scope):
    """Refuse a scope whose workspace the archive does not declare."""
    if scope.workspace is not None and entry.workspace != scope.workspace:
        raise ForeignWorkspace(
            f"archive {entry.archive_id!r} declares workspace {entry.workspace!r}, "
            f"not {scope.workspace!r}")


def _declared_workspace(root):
    directory = Path(root) / MANIFESTS_DIR
    if not directory.is_dir():
        return None
    for path in sorted(directory.rglob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return session_index.validate_manifest(raw)["workspace"]
        except (OSError, UnicodeError, ValueError, session_index.SessionIndexError):
            continue
    return None


def _require_clean(destination, workspace):
    """A restore lands in a clean machine, never over another worker's home."""
    destination = Path(destination)
    if not destination.exists():
        return
    if not destination.is_dir():
        raise RestoreError(f"destination is not a directory: {destination}")
    if not any(destination.iterdir()):
        return
    other = _declared_workspace(destination)
    if other is not None and other != workspace:
        raise ForeignWorkspace(
            f"destination {destination} already holds workspace {other!r}, "
            f"not {workspace!r}")
    raise RestoreError(f"destination is not clean: {destination}")


def plan_restore(catalog, scope, *, live_root=None):
    """Choose the archive for ``scope`` and report its integrity, without writing."""
    entry = catalog.lookup(scope)
    _require_workspace(entry, scope)
    return RestorePlan(entry=entry, report=catalog.inspect(entry, live_root=live_root))


def _read_home_manifests(home):
    directory = Path(home) / MANIFESTS_DIR
    if not directory.is_dir():
        return ()
    items = []
    for path in sorted(directory.rglob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            continue
        try:
            items.append(session_index.validate_manifest(raw))
        except session_index.SessionIndexError:
            continue
    return tuple(items)


def _reconcile(destination, version, workspace):
    """Reconcile the restored sessions.

    Foreignness is relative to a workspace boundary; with no declared
    workspace LB-4 cannot tell a foreign session from a local one, so it
    reconciles for the tree it does know and marks the classification unknown
    rather than claiming every session is foreign.
    """
    if workspace:
        return discover_tree(destination, version=version,
                             enrolled_roots=[workspace]), True
    return discover_tree(destination, version=version,
                         enrolled_roots=[destination]), False


def _redacted_index(plan, redactor, inventory, manifests, foreign_known=True):
    steps = dict(plan.report.next_steps)
    attempts = []
    for item in manifests:
        attempts.append({
            "attempt_id": item["attempt_id"], "run": item["run"], "task": item["task"],
            "status": item["status"], "sequence": item["sequence"],
            "workspace": item["workspace"], "host": item["host"],
            "generation": item["generation"], "brief_digest": item["brief_digest"],
            "invocations": list(item["invocations"]),
            "next_step": redactor.redact(steps.get(item["attempt_id"]) or ""),
            "missing": [redactor.redact(gap) for gap in item["missing"]],
        })
    sessions = {
        "roots": len(inventory.roots), "children": len(inventory.children),
        "failed_children": len(inventory.failed_children),
        "nested_children": len(inventory.nested_children),
        "attachments": len(inventory.attachments),
        "foreign": len(inventory.foreign) if foreign_known else None,
        "conflicts": [redactor.redact(item) for item in inventory.conflicts],
        "missing_blobs": [redactor.redact(item) for item in inventory.missing_blobs],
    }
    return {
        "schema": RESTORE_SCHEMA,
        "archive_id": plan.entry.archive_id,
        "run": plan.entry.run, "task": plan.entry.task,
        "workspace": plan.entry.workspace,
        "ok": plan.report.ok, "complete": plan.report.complete,
        "members": plan.report.members, "bytes": plan.report.bytes,
        "missing": [redactor.redact(item) for item in plan.report.missing],
        "corrupt": [redactor.redact(item) for item in plan.report.corrupt],
        "unsettled": [redactor.redact(item) for item in plan.report.unsettled],
        "missing_tail": [redactor.redact(item) for item in plan.report.missing_tail],
        "sessions": sessions, "attempts": attempts,
    }


def restore_home(catalog, scope, destination, *, version=None, live_root=None,
                   log_path=None, index_path=None, redactor=None):
    """Rebuild the worker home for ``scope`` on a clean machine.

    The archive store is read only. A missing or corrupt member refuses the
    whole restore (:class:`IntegrityFailure`) rather than landing partial data.
    ``log_path`` and ``index_path`` receive the redacted operator surfaces.
    """
    plan = plan_restore(catalog, scope, live_root=live_root)
    if not plan.report.ok:
        raise IntegrityFailure(plan.report)
    workspace = scope.workspace if scope.workspace is not None else plan.entry.workspace
    _require_clean(destination, workspace)
    destination = Path(destination)
    catalog.archive.restore(plan.entry.archive_id, destination)

    version = version or plan.entry.omp_version or OMP_19_6_1
    inventory, foreign_known = _reconcile(destination, version, plan.entry.workspace)
    manifests = _read_home_manifests(destination)
    redactor = redactor if redactor is not None else catalog.redactor
    index = _redacted_index(plan, redactor, inventory, manifests, foreign_known)
    home = RestoredHome(destination=str(destination), version=version, entry=plan.entry,
                        report=plan.report, inventory=inventory, manifests=manifests,
                        index=index, foreign_known=foreign_known)
    if log_path is not None:
        _atomic_write(Path(log_path), render_report(plan.report, redactor=redactor).encode("utf-8"))
    if index_path is not None:
        _atomic_write(Path(index_path),
                      (json.dumps(index, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return home


# ---------------------------------------------------------------------------
# Packing a home: the input a restore consumes.
# ---------------------------------------------------------------------------

def write_pack(destination, manifest, sources):
    """Write an LB-1 manifest and its ``members/`` for a home pack."""
    destination = Path(destination)
    members_dir = destination / "members"
    if members_dir.exists():
        shutil.rmtree(members_dir)
    members_dir.mkdir(parents=True)
    for name, source in sources.items():
        target = members_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    payload = {
        "schema": PACK_SCHEMA,
        "ompVersion": manifest.version,
        "method": manifest.method,
        "complete": manifest.complete,
        "root": manifest.root,
        "missing": list(manifest.missing),
        "unsettled": list(manifest.unsettled),
        "members": [{"name": m.name, "sha256": m.sha256, "size": m.size}
                    for m in manifest.members],
    }
    (destination / MANIFEST_NAME).write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return manifest


def pack_home(home, destination, *, version=OMP_19_6_1, references=()):
    """Pack a whole worker home so a clean machine can rebuild it.

    LB-1's ``fallback_pack`` packs the session directory alone; a restorable
    home also needs the versioned manifest tree (SR-1's identity, brief digests
    and invocation references) and SR-2's objects. Members are therefore
    home-relative and :func:`restore` writes them straight back into the home
    layout, which is what :func:`~otto.session_logs.inventory.discover_tree`
    reads. Sessions are classified with the reused LB-1 reader: a session it
    refuses is named in ``unsettled`` but its exact bytes still travel.
    """
    home = Path(home)
    if not home.is_dir():
        raise RestoreError(f"home is not a directory: {home}")
    sources = {}
    for path in sorted(item for item in home.rglob("*") if item.is_file()):
        sources[path.relative_to(home).as_posix()] = path

    unsettled = []
    for name, path in sources.items():
        if (name.startswith(SESSIONS_DIR + "/") and path.suffix == ".jsonl"
                and path.name != LIFECYCLE_NAME):
            try:
                read_session(path, path.stem)
            except controller.ControllerError:
                unsettled.append(name)

    missing = tuple(sorted(str(Path(reference)) for reference in references
                           if not Path(reference).exists()))
    members = tuple(PackMember(name=name, sha256=_sha256(path.read_bytes()),
                               size=path.stat().st_size)
                    for name, path in sorted(sources.items()))
    manifest = PackManifest(version=version, method="fallback", complete=not missing,
                            members=members, missing=missing, root=None,
                            unsettled=tuple(sorted(unsettled)))
    return write_pack(destination, manifest, sources)


# ---------------------------------------------------------------------------
# Operator surfaces (redacted).
# ---------------------------------------------------------------------------

def render_report(report, *, redactor=DEFAULT_REDACTOR):
    """Render the redacted operator report for one integrity check."""
    redactor = redactor if redactor is not None else DEFAULT_REDACTOR
    lines = [
        f"restore {redactor.redact(report.archive_id)}",
        f"  complete: {report.complete}  ok: {report.ok}",
        f"  objects: {report.verified}/{report.members} verified, {report.bytes} bytes",
        f"  attempts: {', '.join(report.attempt_ids) or 'unknown'}",
    ]
    if report.missing:
        lines.append("  missing: " + ", ".join(redactor.redact(item) for item in report.missing))
    if report.corrupt:
        lines.append("  corrupt: " + ", ".join(redactor.redact(item) for item in report.corrupt))
    if report.unsettled:
        lines.append("  unsettled: "
                     + ", ".join(redactor.redact(item) for item in report.unsettled))
    if report.missing_tail:
        lines.append("  missing tail: "
                     + ", ".join(redactor.redact(item) for item in report.missing_tail))
    for attempt, step in report.next_steps:
        lines.append(f"  resume {attempt}: {redactor.redact(step)}")
    digests = ", ".join(f"{attempt}={digest}" for attempt, digest in report.brief_digests)
    lines.append("  brief digests: " + (digests or "none"))
    lines.append(f"  invocations: {len(report.invocations)}")
    lines.append(f"  child results: {len(report.children)}")
    return "\n".join(lines) + "\n"


def render_board_summary(report, *, redactor=DEFAULT_REDACTOR):
    """Render the redacted, board-safe summary: identity, counts and digests."""
    redactor = redactor if redactor is not None else DEFAULT_REDACTOR
    disclosed = (len(report.missing) + len(report.corrupt)
                 + len(report.unsettled) + len(report.missing_tail))
    lines = [
        f"restore {redactor.redact(report.archive_id)}: "
        f"{'ok' if report.ok else 'refused'}",
        f"  recovered {report.verified}/{report.members} objects, {report.bytes} bytes",
        f"  attempts: {', '.join(report.attempt_ids) or 'unknown'}",
        f"  disclosed gaps: {disclosed}"
        + (f" (missing tail {len(report.missing_tail)})" if report.missing_tail else ""),
    ]
    return "\n".join(lines) + "\n"
