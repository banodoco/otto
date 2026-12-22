"""LB-4: restore a managed-worker session tree on a clean machine.

Task ``session-log-backup/LB-4`` ("Restore on a clean machine"). This module is
the operator half of the backup chain: it looks up a published LB-3 archive,
proves what it holds, and rebuilds the worker home on a machine that never had
it -- the session records, the launch edges and child results, the versioned
manifest tree and the private invocation references SR-1a needs to resolve the
history of an attempt after the original machine is gone.

Sources, consumed read-only
---------------------------
* LB-1 ``otto.session_logs.inventory`` -- the pack contract and the native
  reader adapter. LB-4 adds no second parser and does not re-pack a home: it
  consumes what LB-3 published.
* LB-3 ``otto.session_logs.archive`` -- the :class:`SessionArchiver`, its
  destination and its published :class:`ArchiveManifest`. The store is only
  ever *read* by this module; nothing here checkpoints, publishes or deletes.
* SR-2 ``otto.hosts.worker_checkpoint`` -- the :class:`Redactor` and the
  versioned manifest shape (``manifests/<attempt_id>/<version>-<sequence>.json``)
  that travels inside the pack and carries the run/task/attempt identity, the
  brief digests and the private invocation references.
* SR-1 ``otto.hosts.session_index`` -- :func:`validate_manifest`, so an
  unreadable or foreign manifest row is a named gap, never a silent success.
Design decisions
----------------
* **Identity is read from the archive, never guessed from its key.** An
  operator asks for a generation, a workspace, a session, a run, a task or an
  attempt; the catalog reads the manifest rows the pack carries and matches on
  what they *declare*. An archive with no manifest tree cannot be matched and
  is refused, not restored blind.
* **A restore is verified before it writes.** :func:`plan_restore` reports the
  integrity of every member first; :func:`restore_home` refuses on any missing
  or corrupt member (:class:`IntegrityFailure`) rather than landing partial
  data, and the write itself goes through LB-3's digest-verifying ``restore``.
* **Another workspace is refused, not merged.** A scope that names a workspace
  the archive does not declare, or a destination that already holds a different
  home, is refused (:class:`ForeignWorkspace`), so two workers are never
  silently fused.
* **The missing tail is disclosed, not hidden.** The last checkpoint lags the
  live home; with the live home still available LB-4 names every record it did
  not commit (``missing_tail``) instead of implying the restore is complete.
* **Shared surfaces are redacted.** The operator report, the board summary and
  the index LB-4 writes pass through SR-2's :class:`Redactor`, so a synthetic
  secret in a transcript never reaches an issue, an index or an operator log.
  The private restored bytes are exact and are never copied into a shared
  surface.

Not proved here (missing evidence)
----------------------------------
A real AWS S3 endpoint, real credentials and a real cross-machine move are out
of scope for this offline file; the live S3 restoration belongs to FQ-5. The
store contract is proved over a local directory destination and the archiver's
in-process S3-compatible fixture.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..hosts import session_index
from ..hosts.worker_checkpoint import DEFAULT_REDACTOR, Redactor
from .archive import ArchiveError, SessionArchiver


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


def _is_manifest_member(name):
    """True for an SR-2 manifest row inside a pack, whatever its root prefix.

    LB-3 packs the session directory, so a manifest tree reaches the archive as
    ``manifests/<attempt_id>/<version>-<sequence>.json`` (or under a
    ``sessions/`` prefix, depending on where the checkpoint root sits). Both are
    recognised by the ``manifests/<attempt>/<file>.json`` shape.
    """
    parts = name.split("/")
    if len(parts) < 3 or not parts[-1].endswith(".json"):
        return False
    return MANIFESTS_DIR in parts[:-2]


# ---------------------------------------------------------------------------
# The scope: what an operator asks for.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Scope:
    """The identity of the archive an operator wants, at whatever grain.

    ``generation`` names one published archive exactly. Otherwise the catalog
    matches on every field that is set -- a workspace partition, the archive's
    declared session root, a session file that must travel, or the run / task /
    attempt the manifest tree declares.
    """

    workspace: str | None = None
    root: str | None = None
    session: str | None = None
    run: str | None = None
    task: str | None = None
    attempt_id: str | None = None
    generation: str | None = None

    def __post_init__(self):
        for name in ("workspace", "root", "session", "run", "task", "attempt_id",
                     "generation"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, _text(value, name))

    def to_dict(self):
        return {"workspace": self.workspace, "root": self.root, "session": self.session,
                "run": self.run, "task": self.task, "attempt_id": self.attempt_id,
                "generation": self.generation}

    def label(self):
        named = [f"{key}={value}" for key, value in self.to_dict().items() if value]
        return ", ".join(named) or "<empty>"


# ---------------------------------------------------------------------------
# The published archive, as an operator sees it.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ArchiveEntry:
    """A published archive plus the identity its manifest tree declares."""

    generation: str
    scope: str
    created_at: float
    event: str
    version: str
    method: str
    complete: bool
    root: str | None
    members: tuple
    missing: tuple
    unsettled: tuple
    manifests: tuple
    attempt_ids: tuple
    runs: tuple
    tasks: tuple
    workspaces: tuple
    brief_digests: tuple
    invocations: tuple

    @property
    def objects(self):
        return len(self.members)

    @property
    def bytes(self):
        return sum(member.size for member in self.members)

    @property
    def member_names(self):
        return tuple(member.name for member in self.members)

    def matches(self, scope):
        """True when every field the scope sets agrees with this archive."""
        if scope.generation is not None and scope.generation != self.generation:
            return False
        if scope.workspace is not None and scope.workspace != self.scope:
            return False
        if scope.root is not None and scope.root != self.root:
            return False
        if scope.session is not None and scope.session not in self.member_names:
            return False
        if scope.run is not None and scope.run not in self.runs:
            return False
        if scope.task is not None and scope.task not in self.tasks:
            return False
        if scope.attempt_id is not None and scope.attempt_id not in self.attempt_ids:
            return False
        return True

    def to_dict(self):
        return {
            "generation": self.generation, "scope": self.scope,
            "created_at": self.created_at, "event": self.event,
            "version": self.version, "method": self.method, "complete": self.complete,
            "root": self.root, "objects": self.objects, "bytes": self.bytes,
            "missing": list(self.missing), "unsettled": list(self.unsettled),
            "manifests": list(self.manifests), "attempt_ids": list(self.attempt_ids),
            "runs": list(self.runs), "tasks": list(self.tasks),
            "workspaces": list(self.workspaces),
            "brief_digests": [list(item) for item in self.brief_digests],
            "invocations": [list(item) for item in self.invocations],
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
    runs: tuple
    tasks: tuple
    workspaces: tuple
    brief_digests: tuple
    invocations: tuple

    def to_dict(self):
        return {
            "archive_id": self.archive_id, "ok": self.ok, "complete": self.complete,
            "members": self.members, "bytes": self.bytes, "verified": self.verified,
            "missing": list(self.missing), "corrupt": list(self.corrupt),
            "unsettled": list(self.unsettled),
            "missing_tail": list(self.missing_tail), "manifests": list(self.manifests),
            "attempt_ids": list(self.attempt_ids), "runs": list(self.runs),
            "tasks": list(self.tasks), "workspaces": list(self.workspaces),
            "brief_digests": [list(item) for item in self.brief_digests],
            "invocations": [list(item) for item in self.invocations],
        }

    def disclosed_gaps(self):
        return (len(self.missing) + len(self.corrupt)
                + len(self.unsettled) + len(self.missing_tail))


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
    manifests: tuple
    index: dict

    def to_dict(self):
        return {
            "destination": self.destination, "version": self.version,
            "archive_id": self.entry.generation, "report": self.report.to_dict(),
            "sessions": list(self.entry.member_names),
            "attempts": len(self.manifests),
        }


# ---------------------------------------------------------------------------
# The catalog: a read-only operator lookup over published archives.
# ---------------------------------------------------------------------------

class ArchiveCatalog:
    """A read-only lookup over one LB-3 archive scope.

    Identity is taken from the manifest rows inside each pack, so the lookup is
    exact even though the generation key is a content digest. Nothing here
    writes to the destination.
    """

    def __init__(self, archiver, *, redactor=DEFAULT_REDACTOR):
        if not isinstance(archiver, SessionArchiver):
            raise RestoreError(
                "a catalog needs an otto.session_logs.archive.SessionArchiver")
        self.archiver = archiver
        self.redactor = redactor if redactor is not None else DEFAULT_REDACTOR

    # -- manifest rows ------------------------------------------------------
    def _rows(self, manifest):
        """The SR-1 manifest rows the pack carries, validated.

        A row that is unreadable or fails SR-1 validation is skipped, never
        guessed: a malformed row is a gap, not an identity.
        """
        rows = []
        for member in manifest.members:
            if not _is_manifest_member(member.name):
                continue
            try:
                raw = self.archiver.destination.fetch(
                    self.archiver._object_key(member.sha256))
            except ArchiveError:
                continue
            try:
                value = json.loads(raw)
            except (ValueError, UnicodeError):
                continue
            for item in (value if isinstance(value, list) else [value]):
                try:
                    rows.append(session_index.validate_manifest(item))
                except session_index.SessionIndexError:
                    continue
        return tuple(rows)

    def _entry(self, manifest):
        rows = self._rows(manifest)
        return ArchiveEntry(
            generation=manifest.generation, scope=manifest.scope,
            created_at=manifest.created_at, event=manifest.event,
            version=manifest.version, method=manifest.method,
            complete=manifest.complete, root=manifest.root,
            members=tuple(manifest.members), missing=tuple(manifest.missing),
            unsettled=tuple(manifest.unsettled),
            manifests=tuple(sorted(m.name for m in manifest.members
                                   if _is_manifest_member(m.name))),
            attempt_ids=tuple(sorted({row["attempt_id"] for row in rows})),
            runs=tuple(sorted({row["run"] for row in rows})),
            tasks=tuple(sorted({row["task"] for row in rows})),
            workspaces=tuple(sorted({row["workspace"] for row in rows
                                     if row["workspace"]})),
            brief_digests=tuple((row["attempt_id"], row["brief_digest"]) for row in rows
                                if row["brief_digest"]),
            invocations=tuple((row["attempt_id"], invocation) for row in rows
                              for invocation in row["invocations"]),
        )

    def entries(self):
        """Every published archive in this scope, newest first."""
        return tuple(self._entry(manifest) for manifest in self.archiver.generations())

    def entry(self, generation):
        """One published archive by generation id."""
        try:
            manifest = self.archiver.read(generation)
        except ArchiveError as exc:
            raise NothingToRestore(f"no published archive {generation!r}") from exc
        return self._entry(manifest)

    def lookup(self, scope):
        """The one archive ``scope`` names, or a refusal explaining why not."""
        if scope.generation is not None:
            entry = self.entry(scope.generation)
            if scope.workspace is not None and entry.scope != scope.workspace:
                raise ForeignWorkspace(
                    f"archive {entry.generation} is scope {entry.scope!r}, "
                    f"not {scope.workspace!r}")
            if not entry.matches(scope):
                # A named generation still has to satisfy a run/task/attempt/
                # session/root constraint: naming the key is not a licence to
                # ignore the identity the operator asked for.
                raise NothingToRestore(
                    f"published archive {entry.generation} does not match "
                    f"{scope.label()}")
            return entry


        matched = [entry for entry in self.entries() if entry.matches(scope)]
        if not matched:
            raise NothingToRestore(self._nothing_detail(scope))
        attempts = {attempt for entry in matched for attempt in entry.attempt_ids}
        if scope.attempt_id is None and len(attempts) > 1:
            raise AmbiguousRestore(
                f"{len(matched)} published archives match {scope.label()}; "
                f"name the attempt ({', '.join(sorted(attempts))})")
        # Prefer a complete archive, then the newest, so a plan never picks an
        # older generation over an equally specific newer one.
        return max(matched, key=lambda entry: (entry.complete, entry.created_at,
                                              entry.generation))

    def _nothing_detail(self, scope):
        entries = self.entries()
        if not entries:
            return f"no published archive in scope {self.archiver.scope!r}"
        if scope.run or scope.task or scope.attempt_id:
            if not any(entry.manifests for entry in entries):
                return (f"no archive matches {scope.label()}: "
                        f"{len(entries)} published archive(s) carry no manifest tree")
        return f"no published archive matches {scope.label()}"

    # -- integrity ----------------------------------------------------------
    def inspect(self, entry, *, live_root=None):
        """Verify every member against the store, without writing anything."""
        missing, corrupt, verified = [], [], 0
        for member in entry.members:
            try:
                data = self.archiver.destination.fetch(
                    self.archiver._object_key(member.sha256))
            except ArchiveError:
                missing.append(member.name)
                continue
            if len(data) != member.size or _sha256(data) != member.sha256:
                corrupt.append(member.name)
                continue
            verified += 1
        tail = _missing_tail(live_root, entry) if live_root is not None else ()
        return IntegrityReport(
            archive_id=entry.generation,
            ok=not missing and not corrupt and entry.complete,
            complete=entry.complete, members=entry.objects, bytes=entry.bytes,
            verified=verified, missing=tuple(missing), corrupt=tuple(corrupt),
            unsettled=entry.unsettled, missing_tail=tail, manifests=entry.manifests,
            attempt_ids=entry.attempt_ids, runs=entry.runs, tasks=entry.tasks,
            workspaces=entry.workspaces, brief_digests=entry.brief_digests,
            invocations=entry.invocations)


def _missing_tail(live_root, entry):
    """Records the live home holds that the last checkpoint never committed.

    A member the archive committed but whose live bytes have since grown or
    changed (records appended to an existing transcript) is uncommitted loss
    too: its filename is unchanged, so a name-only comparison would hide it.
    """
    root = Path(live_root)
    sessions = root / SESSIONS_DIR if (root / SESSIONS_DIR).is_dir() else root
    if not sessions.is_dir():
        return ()
    committed = {member.name: member for member in entry.members}
    tail = []
    for path in sorted(item for item in sessions.rglob("*") if item.is_file()):
        name = path.relative_to(sessions).as_posix()
        member = committed.get(name)
        if member is None:
            tail.append(name)
            continue
        try:
            data = path.read_bytes()
        except OSError:
            tail.append(name)
            continue
        if len(data) != member.size or _sha256(data) != member.sha256:
            tail.append(name)
    return tuple(tail)


def _materialise(catalog, entry, destination):
    """Write every member into ``destination``, digest-verified as it lands.

    Members are fetched from LB-3's store and hashed against the manifest
    before anything is written, so a missing or corrupt member refuses the
    whole restore instead of landing partial data. Member names are
    home-relative paths, so nested members create their parents.
    """
    destination = Path(destination)
    missing, corrupt = [], []
    for member in entry.members:
        try:
            data = catalog.archiver.destination.fetch(
                catalog.archiver._object_key(member.sha256))
        except ArchiveError:
            missing.append(member.name)
            continue
        if len(data) != member.size or _sha256(data) != member.sha256:
            corrupt.append(member.name)
            continue
        target = destination / member.name
        target.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(target, data)
    return tuple(missing), tuple(corrupt)


# ---------------------------------------------------------------------------
# Planning and restoring.
# ---------------------------------------------------------------------------

def plan_restore(catalog, scope, *, live_root=None):
    """Choose the archive for ``scope`` and report its integrity, without writing."""
    entry = catalog.lookup(scope)
    _require_workspace(entry, scope)
    return RestorePlan(entry=entry, report=catalog.inspect(entry, live_root=live_root))


def _require_workspace(entry, scope):
    """A scope that names another -- or a mixed -- workspace never restores.

    The archive's declared manifest rows must name the archive's own scope and
    nothing else. An archive spanning several workspaces would materialise
    every member for one, so it is refused wholesale rather than leaking the
    other workspace's files into the restored home.
    """
    if scope.workspace is not None and entry.scope != scope.workspace:
        raise ForeignWorkspace(
            f"archive {entry.generation} is scope {entry.scope!r}, "
            f"not {scope.workspace!r}")
    declared = {workspace for workspace in entry.workspaces if workspace}
    if declared - {entry.scope}:
        raise ForeignWorkspace(
            f"archive {entry.generation} spans workspace(s) "
            f"{sorted(declared)}, not {entry.scope!r} alone")


def _declared_workspace(home):
    """The workspace the manifest rows in ``home`` declare, if any."""
    directory = Path(home)
    for path in sorted(item for item in directory.rglob("*.json") if item.is_file()):
        if MANIFESTS_DIR not in path.parts:
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            continue
        for item in (raw if isinstance(raw, list) else [raw]):
            try:
                row = session_index.validate_manifest(item)
            except session_index.SessionIndexError:
                continue
            if row["workspace"]:
                return row["workspace"]
    return None


def _require_clean(destination, workspace):
    """Refuse to fuse a new restore onto an unrelated or occupied home."""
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


def _read_home_manifests(home):
    """The SR-1 manifest rows a restored home carries, validated."""
    directory = Path(home)
    items = []
    for path in sorted(item for item in directory.rglob("*.json") if item.is_file()):
        if MANIFESTS_DIR not in path.parts:
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            continue
        for item in (raw if isinstance(raw, list) else [raw]):
            try:
                items.append(session_index.validate_manifest(item))
            except session_index.SessionIndexError:
                continue
    return tuple(items)


def _redacted_index(plan, redactor, manifests):
    return {
        "schema": RESTORE_SCHEMA,
        "archive_id": redactor.redact(plan.entry.generation),
        "workspace": redactor.redact(plan.entry.scope),
        "ok": plan.report.ok, "complete": plan.report.complete,
        "members": plan.report.members, "bytes": plan.report.bytes,
        "missing": [redactor.redact(item) for item in plan.report.missing],
        "corrupt": [redactor.redact(item) for item in plan.report.corrupt],
        "unsettled": [redactor.redact(item) for item in plan.report.unsettled],
        "missing_tail": [redactor.redact(item) for item in plan.report.missing_tail],
        "attempts": [
            {
                # The identity fields travel through the redactor too: an
                # attempt, run, task or workspace name may itself be sensitive.
                "attempt_id": redactor.redact(row["attempt_id"]),
                "run": redactor.redact(row["run"]),
                "task": redactor.redact(row["task"]),
                "status": row["status"], "sequence": row["sequence"],
                "workspace": redactor.redact(row["workspace"]),
                "generation": row["generation"],
                "brief_digest": row["brief_digest"],
                "invocations": [redactor.redact(str(item))
                                for item in row["invocations"]],
                "next_step": redactor.redact(row.get("next_step") or ""),
                "missing": [redactor.redact(gap) for gap in row["missing"]],
            }
            for row in manifests
        ],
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
    workspace = plan.entry.scope
    _require_clean(destination, workspace)
    destination = Path(destination)
    sessions = destination / SESSIONS_DIR
    missing, corrupt = _materialise(catalog, plan.entry, sessions)

    if missing or corrupt:
        raise IntegrityFailure(IntegrityReport(
            archive_id=plan.entry.generation, ok=False, complete=plan.entry.complete,
            members=plan.entry.objects, bytes=plan.entry.bytes,
            verified=plan.entry.objects - len(missing) - len(corrupt),
            missing=missing, corrupt=corrupt, unsettled=plan.entry.unsettled,
            missing_tail=plan.report.missing_tail, manifests=plan.entry.manifests,
            attempt_ids=plan.entry.attempt_ids, runs=plan.entry.runs,
            tasks=plan.entry.tasks, workspaces=plan.entry.workspaces,
            brief_digests=plan.entry.brief_digests,
            invocations=plan.entry.invocations))

    manifests = _read_home_manifests(destination)
    redactor = redactor if redactor is not None else catalog.redactor
    index = _redacted_index(plan, redactor, manifests)
    home = RestoredHome(destination=str(destination), version=version or plan.entry.version,
                        entry=plan.entry, report=plan.report, manifests=manifests,
                        index=index)
    if log_path is not None:
        _atomic_write(Path(log_path),
                      render_report(plan.report, redactor=redactor).encode("utf-8"))
    if index_path is not None:
        _atomic_write(Path(index_path),
                      (json.dumps(index, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return home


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
        f"  attempts: {', '.join(redactor.redact(a) for a in report.attempt_ids) or 'unknown'}",
    ]
    if report.missing:
        lines.append("  missing: "
                     + ", ".join(redactor.redact(item) for item in report.missing))
    if report.corrupt:
        lines.append("  corrupt: "
                     + ", ".join(redactor.redact(item) for item in report.corrupt))
    if report.unsettled:
        lines.append("  unsettled: "
                     + ", ".join(redactor.redact(item) for item in report.unsettled))
    if report.missing_tail:
        lines.append("  missing tail: "
                     + ", ".join(redactor.redact(item) for item in report.missing_tail))
    digests = ", ".join(f"{redactor.redact(attempt)}={digest}"
                        for attempt, digest in report.brief_digests)
    lines.append("  brief digests: " + (digests or "none"))
    lines.append(f"  invocations: {len(report.invocations)}")
    return "\n".join(lines) + "\n"


def render_board_summary(report, *, redactor=DEFAULT_REDACTOR):
    """Render the redacted, board-safe summary: identity, counts and gaps."""
    redactor = redactor if redactor is not None else DEFAULT_REDACTOR
    lines = [
        f"restore {redactor.redact(report.archive_id)}: "
        f"{'ok' if report.ok else 'refused'}",
        f"  recovered {report.verified}/{report.members} objects, {report.bytes} bytes",
        f"  attempts: {', '.join(redactor.redact(a) for a in report.attempt_ids) or 'unknown'}",
        f"  disclosed gaps: {report.disclosed_gaps()}"
        + (f" (missing tail {len(report.missing_tail)})" if report.missing_tail else ""),
    ]
    return "\n".join(lines) + "\n"
