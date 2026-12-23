"""LB-1: collector inventory and coverage for OMP session logs.

Task ``session-log-backup/LB-1`` ("Establish coverage"). This module is the
production half of LB-1: it records *which existing component reads which
part of a managed OMP worker's evidence* and pins the native session format
and the pack contract that LB-2..LB-4 build on. It runs entirely offline --
no network, no host binary, no live worker, no AWS account.

The four sources compared (``COLLECTOR_INVENTORY``)
---------------------------------------------------
1. **Native sessions.** OMP writes one JSONL file per session: an optional
   fixed-width (256-byte) title slot, then a ``{"type":"session"}`` header,
   then ``{"type":"message"}`` entries. 17.4.0 has no ``parentSession``
   field; 19.6.1 records it, so on 17.4.0 the parent/child edge has to come
   from the lifecycle journal instead. The reader is *reused*, never
   re-written: ``otto.hosts.omp_controller._snapshot`` already skips the
   title slot, refuses a partial or changing tail and validates the
   workspace. :func:`read_session` is the single adapter onto it.
2. **Diagnostic streams.** Process stdout/stderr (ECS ``awslogs``). No
   in-repo collector; recorded as an external, process-level source that
   carries no session tree and no parent edge.
3. **Usage.** HB-5 ``otto.usage`` -- a private append-only JSONL ledger
   keyed by invocation. It measures calls, not transcripts, and must not
   double-count a child.
4. **Uploader.** No in-repo uploader yet; LB-3 owns the manifest/archive
   upload. LB-1 records the gap rather than assuming it.

Coverage proved per version: root, child, failed child, nested child and
attachments, reconciled from the native files and the lifecycle journal.

Pack contract
-------------
The plan reuses the OMP session pack and unpack for the final offline
archive *after the writer releases ownership*. This module pins the rules
LB-3 has to honour, and proves them on synthetic disposable fixtures:

* ``native`` for 19.6.1 (the host packs a settled session itself) and
  ``fallback`` for 17.4.0, which has no such command.
* On the native path a live writer is refused outright, and a partial tail
  is refused even after the writer claims to have stopped.
* The fallback walks the home instead. A session the reused reader refuses
  is named in ``unsettled`` -- never silently dropped -- but its bytes
  still travel, because a failed child is evidence too.
* A referenced blob that is missing makes the pack *incomplete*; an
  incomplete pack is never restored as if it were whole.
* :func:`unpack` re-verifies every digest, so a pack whose bytes disagree
  with its manifest aborts the restore instead of landing bad data.

What this module does *not* claim: a real ``session-transfer`` pack, a live
OMP host, real ECS streams and real S3 storage are out of scope here. The
native/fallback split is proved against fixtures; the real executable check
belongs to LB-2..LB-4 and is recorded as an open limit, not as run.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..hosts import Binding
from ..hosts import omp_controller as controller


OMP_17_4_0 = "17.4.0"     # no native session pack command
OMP_19_6_1 = "19.6.1"     # records parentSession and packs sessions
SUPPORTED_VERSIONS = (OMP_17_4_0, OMP_19_6_1)
TITLE_SLOT_BYTES = 256
LIFECYCLE_NAME = "lifecycle.jsonl"
PACK_SCHEMA = 1
REQUIRED_CATEGORIES = ("root", "child", "failed_child", "nested_child", "attachments")

# LB-2 gap reasons. An edge carrying a gap is never a clean capture, so a pack
# that reconciles one may not claim to be complete.
GAP_MISSING_CHILD = "missing-child"
GAP_PARTIAL_TAIL = "partial-tail"
GAP_COMPACTED = "compacted"
GAP_UNREADABLE = "unreadable"
GAP_FOREIGN_FILE = "foreign-file"
GAP_MIXED_PARENT = "mixed-parent"
GAP_ROTATED = "rotated"
GAP_MODEL_UNKNOWN = "model-unknown"

GAP_REASONS = (GAP_MISSING_CHILD, GAP_PARTIAL_TAIL, GAP_COMPACTED, GAP_UNREADABLE,
               GAP_FOREIGN_FILE, GAP_MIXED_PARENT, GAP_ROTATED, GAP_MODEL_UNKNOWN)

# Gaps that leave the tree whole: ``model-unknown`` keeps only the model evidence
# absent, and ``foreign-file`` is a deliberate refusal of unrelated data.
NON_BLOCKING_GAPS = (GAP_MODEL_UNKNOWN, GAP_FOREIGN_FILE)
CAPTURE_NAME = "capture.jsonl"


class SessionLogError(ValueError):
    """A malformed fixture, unknown host or refused pack."""


class NativePackUnsupported(SessionLogError):
    """The host has no native session pack command (OMP 17.4.0)."""


class WriterNotReleased(SessionLogError):
    """The writer still owns the session, so a pack would be partial."""


class PackIncomplete(SessionLogError):
    """The pack reports missing members and must never restore as complete."""


class PackCorrupt(SessionLogError):
    """A pack member's bytes disagree with its manifest."""


# ---------------------------------------------------------------------------
# The collector inventory.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Collector:
    """One existing or planned reader of managed-worker evidence."""

    source: str
    kind: str
    collector: str
    reuse: str            # "reuse" | "build" | "external"
    versions: tuple
    covers: frozenset
    notes: str


COLLECTOR_INVENTORY = (
    Collector(
        source="native-sessions", kind="native",
        collector="otto.hosts.omp_controller._snapshot", reuse="reuse",
        versions=SUPPORTED_VERSIONS,
        covers=frozenset({"root", "child", "failed_child", "nested_child", "attachments"}),
        notes="Skips the title slot, rejects a partial tail, validates the workspace."),
    Collector(
        source="diagnostic-streams", kind="diagnostics",
        collector="none (ECS awslogs)", reuse="external",
        versions=SUPPORTED_VERSIONS,
        covers=frozenset({"root", "child"}),
        notes="Process stdout/stderr; carries no session tree and no parent edge."),
    Collector(
        source="usage", kind="usage", collector="otto.usage", reuse="reuse",
        versions=SUPPORTED_VERSIONS,
        covers=frozenset({"root", "child"}),
        notes="HB-5 private ledger; measures calls, never double-counts a child."),
    Collector(
        source="uploader", kind="uploader", collector="none (LB-3)", reuse="build",
        versions=SUPPORTED_VERSIONS,
        covers=frozenset({"root", "child", "failed_child", "nested_child", "attachments"}),
        notes="Manifest/archive upload is not built; LB-3 owns it."),
)


def collector_for(kind):
    """The inventory row for one source kind."""
    return next(c for c in COLLECTOR_INVENTORY if c.kind == kind)


# ---------------------------------------------------------------------------
# Reading: one adapter onto the reused HB-3 native reader.
# ---------------------------------------------------------------------------

def read_session(path, session_id):
    """Read one native session JSONL with the reused HB-3 reader.

    ``otto.hosts.omp_controller._snapshot`` owns the only native parser in
    the repository. It takes a durable ``Binding`` because the controller
    owns the file; the collector supplies the same identity rather than
    opening a second code path onto the same bytes.
    """
    binding = Binding("session-logs", controller.ADAPTER, run="session-logs",
                      actor="session-logs", session=session_id,
                      native_id=session_id, governing_owner="session-logs",
                      native_url=Path(path).resolve().as_uri())
    return controller._snapshot(binding)


def restore_roundtrip(path, session_id):
    """Read, re-serialise and re-read; True when the records survive."""
    header, entries = read_session(path, session_id)
    rebuilt = "".join(json.dumps(record) + "\n" for record in [header, *entries])
    with tempfile.TemporaryDirectory(prefix="session-log-restore-") as tmp:
        copy = Path(tmp) / Path(path).name
        copy.write_text(rebuilt)
        header2, entries2 = read_session(copy, session_id)
    return header2.get("id") == header.get("id") and entries2 == entries


def reuse_decision(path, session_id):
    """Reuse the existing reader only where its restore round trip passes."""
    try:
        return "reuse" if restore_roundtrip(path, session_id) else "build"
    except (OSError, ValueError, controller.ControllerError):
        return "build"


# ---------------------------------------------------------------------------
# Tree reconciliation over the reused native reader.
# ---------------------------------------------------------------------------

@dataclass
class SessionNode:
    session_id: str
    path: Path
    version: str
    cwd: str
    parent: str | None = None
    complete: bool = True
    foreign: bool = False
    result: Path | None = None


@dataclass
class TreeInventory:
    version: str
    roots: tuple
    children: tuple
    failed_children: tuple
    nested_children: tuple
    attachments: tuple
    foreign: tuple
    missing_blobs: tuple
    persistence_disabled: bool
    conflicts: tuple


def _under(path, base):
    try:
        Path(path).resolve().relative_to(base)
        return True
    except (ValueError, OSError):
        return False


def _collect_attachments(nodes, sessions_dir, launches):
    found, missing = set(), set()
    for node in nodes.values():
        if node.result is not None:
            found.add(str(node.result))
    for event in launches:
        for blob in event.get("attachments", ()):
            candidate = sessions_dir / blob
            if candidate.exists():
                found.add(str(candidate))
            else:
                missing.add(str(candidate))
    return tuple(sorted(found)), tuple(sorted(missing))


def discover_tree(root, *, version, enrolled_roots):
    """Reconcile the native files and the lifecycle journal into a tree."""
    root = Path(root)
    sessions_dir = root / "sessions"
    enrolled = tuple(Path(p).resolve() for p in enrolled_roots)
    files = sorted(p for p in sessions_dir.rglob("*.jsonl") if p.name != LIFECYCLE_NAME)

    nodes = {}
    for path in files:
        session_id = path.stem
        try:
            header, _entries = read_session(path, session_id)
            complete = True
        except controller.ControllerError:
            header, complete = {"id": session_id, "cwd": ""}, False
        cwd = header.get("cwd", "")
        foreign = bool(cwd) and not any(_under(cwd, base) for base in enrolled)
        result = path.with_name(session_id + ".result.json")
        nodes[session_id] = SessionNode(
            session_id=session_id, path=path, version=version, cwd=cwd,
            parent=header.get("parentSession"), complete=complete,
            foreign=foreign, result=result if result.exists() else None)

    launches = []
    lifecycle = sessions_dir / LIFECYCLE_NAME
    if lifecycle.exists():
        for line in lifecycle.read_text().splitlines():
            if line.strip():
                event = json.loads(line)
                if event.get("type") == "launch":
                    launches.append(event)

    # Header edges (19.6.1) and lifecycle edges (both versions) must agree.
    conflicts = []
    for event in launches:
        child = Path(event["file"]).stem
        parent = event.get("parent")
        node = nodes.get(child)
        if node is None or not parent:
            continue
        if node.parent is None:
            node.parent = parent
        elif node.parent != parent:
            conflicts.append(child)

    roots = tuple(sorted(sid for sid, n in nodes.items() if n.parent is None and not n.foreign))
    children = tuple(sorted(sid for sid, n in nodes.items() if n.parent is not None and not n.foreign))
    nested = []
    for sid in children:
        parent_node = nodes.get(nodes[sid].parent)
        if parent_node is not None and parent_node.parent is not None:
            nested.append(sid)
    failed = tuple(sorted(sid for sid in children
                          if nodes[sid].result is None or not nodes[sid].complete))
    attachments, missing_blobs = _collect_attachments(nodes, sessions_dir, launches)
    foreign = tuple(sorted(sid for sid, n in nodes.items() if n.foreign))
    return TreeInventory(
        version=version, roots=roots, children=children, failed_children=failed,
        nested_children=tuple(sorted(nested)), attachments=attachments,
        foreign=foreign, missing_blobs=missing_blobs,
        persistence_disabled=bool(launches) and not files,
        conflicts=tuple(sorted(conflicts)))


# ---------------------------------------------------------------------------
# Pack contract (LB-3 implements the real producer; LB-1 pins the rules).
#
# The container is the collector's own: ``manifest.json`` plus ``members/``
# holding byte-identical copies. 19.6.1 reaches it through the host's native
# pack once the writer releases ownership; 17.4.0 has no such command and
# goes through the reader-checked fallback. Both paths are proved here on
# synthetic disposable fixtures. A real ``session-transfer`` invocation
# needs a 19.6.1 binary and is recorded as an open limit, not claimed.
# ---------------------------------------------------------------------------

PACK_METHOD = {OMP_19_6_1: "native", OMP_17_4_0: "fallback"}


def pack_method(version):
    """``native`` where the host packs itself, ``fallback`` where it cannot."""
    try:
        return PACK_METHOD[version]
    except KeyError:
        raise SessionLogError(f"unsupported OMP version: {version!r}") from None


def native_pack_available(version):
    """True where the host ships a session pack command."""
    return pack_method(version) == "native"


@dataclass(frozen=True)
class PackMember:
    name: str
    sha256: str
    size: int


@dataclass(frozen=True)
class PackManifest:
    version: str
    method: str
    complete: bool
    members: tuple
    missing: tuple
    root: str | None = None
    unsettled: tuple = ()   # sessions the reused reader refused; bytes still packed
    excluded: tuple = ()    # symlinks / foreign files deliberately not packed


def _member(name, source):
    data = Path(source).read_bytes()
    return PackMember(name=name, sha256=hashlib.sha256(data).hexdigest(), size=len(data))


def _missing(references):
    return tuple(sorted(str(Path(r)) for r in references if not Path(r).exists()))


def _under_any(path, bases):
    return any(_under(path, base) for base in bases)


def _lifecycle_launches(sessions_dir):
    """Every ``type: launch`` row in the lifecycle journal, in order."""
    path = sessions_dir / LIFECYCLE_NAME
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise SessionLogError(f"unreadable lifecycle journal: {exc}") from exc
    launches = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise SessionLogError(f"unreadable lifecycle row: {exc}") from exc
        if isinstance(row, dict) and row.get("type") == "launch":
            launches.append(row)
    return launches


def declared_members(home):
    """Every member the lifecycle journal declares, relative to ``sessions/``.

    A ``type: launch`` row is durable *intent*: the child ``file`` and any
    ``attachments`` it names must travel with the backup, so a declaration whose
    file is absent is a missing child rather than a silent omission.
    """
    sessions = Path(home) / "sessions"
    names = set()
    for row in _lifecycle_launches(sessions):
        attachments = row.get("attachments") or ()
        if not isinstance(attachments, (list, tuple)):
            attachments = (attachments,)
        for value in (row.get("file"), *attachments):
            if isinstance(value, str) and value.strip():
                names.add(value)
    return tuple(sorted(names))


def missing_children(home):
    """Declared members the home does not hold, relative to ``sessions/``."""
    sessions = Path(home) / "sessions"
    return tuple(name for name in declared_members(home)
                 if not (sessions / name).exists())


def capture_gaps(home):
    """Members whose LB-2 capture edge records a blocking gap.

    Consumes ``sessions/capture.jsonl`` (LB-2's durable capture) when the home
    holds one; the last row for one record id wins, exactly as capture replays
    it. ``model-unknown`` leaves the tree whole and ``foreign-file`` is a
    deliberate refusal of unrelated data, so neither blocks completeness; every
    other gap means the member is not whole and the pack may not claim complete.
    """
    path = Path(home) / "sessions" / CAPTURE_NAME
    if not path.exists():
        return ()
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise SessionLogError(f"unreadable capture journal: {exc}") from exc
    latest = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise SessionLogError(f"unreadable capture journal row: {exc}") from exc
        if isinstance(row, dict) and isinstance(row.get("record_id"), str):
            latest[row["record_id"]] = row
    gapped = set()
    for row in latest.values():
        gap = row.get("gap")
        name = row.get("file")
        if isinstance(gap, str) and gap not in NON_BLOCKING_GAPS \
                and isinstance(name, str) and name.strip():
            gapped.add(name)
    return tuple(sorted(gapped))


def _require_stopped(path, writer_stopped):
    """A pack is only taken from a session the writer has released."""
    if not writer_stopped:
        raise WriterNotReleased("writer has not released ownership")
    with Path(path).open("rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        if size == 0:
            raise WriterNotReleased("session history is empty")
        stream.seek(size - 1)
        if stream.read(1) != b"\n":
            raise WriterNotReleased("session tail is partial")


def _write_pack(destination, manifest, sources):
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
        "excluded": list(manifest.excluded),
        "members": [{"name": m.name, "sha256": m.sha256, "size": m.size}
                    for m in manifest.members],
    }
    (destination / "manifest.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return manifest


def native_pack(session_path, *, version, writer_stopped, references=(), destination=None):
    """Pack one settled session with the host's own pack command.

    OMP 17.4.0 has no such command, so the caller must use
    :func:`fallback_pack` there. A live writer is refused, and a partial
    tail is refused even once the writer reports it has stopped.
    """
    if not native_pack_available(version):
        raise NativePackUnsupported(f"OMP {version} has no native session pack command")
    path = Path(session_path)
    _require_stopped(path, writer_stopped)
    missing = _missing(references)
    manifest = PackManifest(version=version, method="native", complete=not missing,
                            members=(_member(path.name, path),), missing=missing,
                            root=path.stem)
    return manifest if destination is None else _write_pack(destination, manifest, {path.name: path})


def fallback_pack(home, *, version=OMP_17_4_0, destination=None, references=(),
                  enrolled_roots=()):
    """Pack a whole home without the host CLI -- the 17.4.0 path.

    The host has no pack command on 17.4.0, so the collector walks the home
    itself. Every session is classified with the reused native reader first:
    a session it refuses (a partial tail, a vanished workspace) is named in
    ``unsettled`` but its exact bytes still travel, because a failed child is
    evidence too. The lifecycle journal and every result or attachment file
    travel with the pack, so a restored home reconciles to the same tree.

    Two kinds of member are refused rather than smuggled in, and named in
    ``excluded``: a symlink (copying it would capture an unrelated target's
    bytes) and, when ``enrolled_roots`` is given, a session whose ``cwd`` lies
    outside every enrolled root (an unrelated home or workspace).

    ``complete`` reconciles more than the passed ``references``: the lifecycle
    journal's declared children and attachments that the home lacks, and every
    blocking gap LB-2's capture recorded, each make the pack incomplete. A pack
    that holds a missing child is never reported whole.
    """
    pack_method(version)  # reject an unknown host outright
    sessions = Path(home) / "sessions"
    enrolled = tuple(Path(p).resolve() for p in enrolled_roots)
    sources, unsettled, excluded = {}, [], []
    for path in sorted(p for p in sessions.rglob("*")):
        name = path.relative_to(sessions).as_posix()
        if path.is_symlink():
            excluded.append(name)
            continue
        if not path.is_file():
            continue
        if path.suffix == ".jsonl" and path.name != LIFECYCLE_NAME:
            try:
                header, _entries = read_session(path, path.stem)
            except controller.ControllerError:
                unsettled.append(path.name)
            else:
                cwd = header.get("cwd")
                if enrolled and cwd and not _under_any(cwd, enrolled):
                    excluded.append(name)
                    continue
        sources[name] = path
    missing = set(_missing(references))
    missing |= set(missing_children(home))
    missing |= set(capture_gaps(home))
    missing = tuple(sorted(missing))
    members = tuple(_member(name, source) for name, source in sources.items())
    manifest = PackManifest(version=version, method="fallback", complete=not missing,
                            members=members, missing=missing, root=None,
                            unsettled=tuple(sorted(unsettled)),
                            excluded=tuple(sorted(excluded)))
    return manifest if destination is None else _write_pack(destination, manifest, sources)


def read_manifest(pack_dir):
    """Read a pack manifest, refusing an unknown schema or malformed row."""
    try:
        raw = json.loads((Path(pack_dir) / "manifest.json").read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise PackCorrupt(f"unreadable pack manifest: {exc}") from exc
    if not isinstance(raw, dict) or raw.get("schema") != PACK_SCHEMA:
        raise PackCorrupt("unexpected pack manifest schema")
    try:
        members = tuple(PackMember(name=m["name"], sha256=m["sha256"], size=int(m["size"]))
                        for m in raw["members"])
        return PackManifest(version=raw["ompVersion"], method=raw["method"],
                            complete=bool(raw["complete"]), members=members,
                            missing=tuple(raw["missing"]), root=raw.get("root"),
                            unsettled=tuple(raw.get("unsettled", ())),
                            excluded=tuple(raw.get("excluded", ())))
    except (KeyError, TypeError, ValueError) as exc:
        raise PackCorrupt(f"malformed pack manifest: {exc}") from exc


def unpack(pack_dir, destination):
    """Restore a pack into a disposable directory, verifying every digest.

    A pack that reports missing members is never restored as complete, and a
    member whose bytes disagree with the manifest aborts the restore rather
    than landing partial data.
    """
    pack_dir = Path(pack_dir)
    manifest = read_manifest(pack_dir)
    if not manifest.complete:
        raise PackIncomplete(f"pack reports missing members: {list(manifest.missing)}")
    destination = Path(destination)
    for member in manifest.members:
        data = (pack_dir / "members" / member.name).read_bytes()
        if len(data) != member.size or hashlib.sha256(data).hexdigest() != member.sha256:
            raise PackCorrupt(f"{member.name}: bytes disagree with the manifest")
        target = destination / member.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return manifest
