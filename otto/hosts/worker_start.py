"""``otto.hosts.worker_start`` — launch one admitted local worker (WS-2).

The confirmed admission names exactly one intended worker and one attempt. This
module is the production half of ``managed-worker-startup`` ``WS-2``: it turns
that confirmed intent into a single, durable *launch intent* and only then lets
the host start, so a start can never outrun the record that authorizes it.

What it guarantees
------------------
* **One immutable launch intent per attempt.** :class:`LaunchStore` writes
  ``<attempt_id>.json`` at a shared coordinator path *before* any effect. A
  repeated identical request reads the same intent back; a request that differs
  in any field — a different ``operation_id``, repository, base, host or
  generation — is refused as a conflict, never silently overwritten.
* **The brief is bound, not carried in prose.** The WS-1a renderer
  (:func:`otto.worker_brief.render_brief`) supplies the exact text and its
  SHA-256; the digest is stored in the intent, so the brief a worker runs is the
  one the record authorizes.
* **A replacement advances the generation, and the reservation has one holder
  (RS1 Finding 1, fail-closed).** A fresh start has no predecessor; a replacement
  whose generation does not advance past its predecessor is refused before any
  intent is recorded. The directory records the reservation's *custody* — the
  newest attempt recorded for it — so a superseded generation is refused when it
  is recorded and again when its late reply is reconciled.
* **A duplicate launch or a lost start reply yields one immutable receipt.** The
  native session id and the observed start facts are claimed once per attempt; a
  replay returns the facts already recorded and a *different* id, or a reply that
  disagrees about them, cannot accept the attempt.
* **The session that answers must be the claimed one.** Activation reconciles the
  reply and then proves the first request in the very session the store claimed,
  refusing a session that is not the claimed native id.
* **The exact brief must appear in the first loopback model request.** Before the
  worker is treated as running, the first user turn recorded in the native
  session — the request the model first receives — is read with the single
  existing native parser (:mod:`otto.session_logs.inventory`, itself an adapter
  onto ``otto.hosts.omp_controller``) and its digest compared with the intent. A
  missing or changed brief blocks execution. This is version-independent: it
  holds for OMP 17.4.0 and 19.6.1 alike.

The module is offline and stdlib-only: it reads no network, starts no process and
spends nothing. The live provider readback and the real controller ``start`` are
the join this contract consumes, not something it invents.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Mapping

from . import omp_controller
from .base import Binding
from ..worker_brief import WorkerBrief, render_brief

__all__ = [
    "activate_worker",
    "LaunchError",
    "LaunchIntent",
    "LaunchStore",
    "first_request_text",
    "intent_digest",
    "plan_launch",
    "verify_first_request",
]

#: A full Git object name: the base a worker patch must apply to.
_SHA = re.compile(r"\A[0-9a-f]{40}\Z")

#: The identity spelling of one attempt: a non-empty, path-safe token. The store
#: names one file per attempt, so an unconstrained id could escape ``root``
#: (``..``) or land outside it (a separator).
_SAFE_ATTEMPT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")

#: The token that names an attempt's native-record file (``<id>.native.json``).
#: An attempt id ending in it would name the *same* file as another attempt's
#: native record — ``a.native``'s intent file ``a.native.json`` is the native
#: record of ``a`` — and how the intent file is excluded from ``_recorded`` is
#: exactly by that name, so the spelling is reserved rather than silently
#: aliasing two attempts onto one file.
_NATIVE_SUFFIX = ".native"

#: The enduring lock file that serializes every custody read and write in one
#: coordinator directory. It is a fixed sibling of the intents -- never an intent
#: file itself, which ``_write_once`` creates atomically -- so two hosts cannot
#: both observe a free reservation and both record an attempt for it.
_CUSTODY_LOCK = ".custody.lock"


class LaunchError(ValueError):
    """A launch cannot be recorded, is not the intended attempt, or its brief
    did not reach the worker."""


def _nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True)
class LaunchIntent:
    """The one immutable launch record for one attempt.

    Every field is taken from the confirmed admission and its authorized
    records; nothing here is inferred at launch time. ``predecessor`` is the
    attempt this one replaces (``None`` for a fresh start) and ``brief_sha256``
    binds the exact rendered brief the worker must run.
    """

    workspace: str
    issue: str
    run: str
    task: str
    attempt_id: str
    generation: int
    host_binding: str
    role: str
    session_ref: str
    governing_owner: str
    repository: str
    base: str
    host: str
    operation_id: str
    predecessor: str | None
    brief_sha256: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping) -> "LaunchIntent":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def binding(self, adapter_id: str = omp_controller.ADAPTER) -> Binding:
        """The pre-launch binding this intent authorizes (no native id yet)."""
        return Binding(self.host_binding, adapter_id, run=self.run, actor=self.role,
                       session=self.session_ref, generation=self.generation,
                       governing_owner=self.governing_owner)


def intent_digest(intent: LaunchIntent) -> str:
    """The SHA-256 of one intent's canonical JSON — a stable identity."""
    blob = json.dumps(intent.to_dict(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Planning: build the intent and render its brief, refusing before any launch.
# --------------------------------------------------------------------------- #

#: Identity fields a launch cannot be recorded without.
_REQUIRED = ("workspace", "issue", "run", "task", "attempt_id", "host_binding", "role",
             "session_ref", "governing_owner", "repository", "base", "host", "operation_id")


def plan_launch(identity: Mapping, *, brief: Mapping) -> tuple[LaunchIntent, WorkerBrief]:
    """Render the authorized brief and mint the one launch intent for an attempt.

    ``identity`` carries the confirmed admission's exact facts; ``brief`` carries
    the WS-1a renderer inputs. The intent's ``repository`` and ``base`` are taken
    from the identity and forced onto the brief, so text, digest and record can
    never disagree.

    Refuses (``LaunchError``) when required identity is absent, when the base is
    not a full Git object name, or when a replacement does not advance the
    generation past its predecessor — and (:class:`otto.worker_brief.BriefError`)
    when the brief has no authority or unavailable role/lane text.
    """
    missing = [name for name in _REQUIRED if not _nonempty(identity.get(name))]
    if missing:
        raise LaunchError("missing launch identity: " + ", ".join(missing))
    generation = identity.get("generation")
    if type(generation) is not int or generation < 1:
        raise LaunchError("generation must be a positive integer")
    base = identity["base"]
    if not _SHA.match(base):
        raise LaunchError("base must be a full 40-character object name")
    predecessor = identity.get("predecessor")
    if predecessor is not None:
        predecessor_generation = identity.get("predecessor_generation")
        if type(predecessor_generation) is not int or generation <= predecessor_generation:
            raise LaunchError(
                "replacement must advance the worker generation past its predecessor")
    rendered = render_brief(**{**brief, "base_sha": base, "repository": identity["repository"]})
    intent = LaunchIntent(
        workspace=identity["workspace"], issue=identity["issue"], run=identity["run"],
        task=identity["task"], attempt_id=identity["attempt_id"], generation=generation,
        host_binding=identity["host_binding"], role=identity["role"],
        session_ref=identity["session_ref"], governing_owner=identity["governing_owner"],
        repository=identity["repository"], base=base, host=identity["host"],
        operation_id=identity["operation_id"], predecessor=predecessor,
        brief_sha256=rendered.sha256,
    )
    return intent, rendered


# --------------------------------------------------------------------------- #
# Durable store: one immutable intent per attempt, one native id per attempt.
# --------------------------------------------------------------------------- #

@contextmanager
def _lock(path: Path):
    """Hold an exclusive advisory lock on an enduring sibling lock file.

    Custody lookup and the exclusive creation it authorizes are one critical
    section: without the lock two hosts can both read a free reservation and
    both record an attempt for it. The lock file is opened ``O_NOFOLLOW`` and
    verified a single-link regular file, so an aliased or non-regular file is
    refused rather than locked; the data files are never locked, only the one
    enduring lock beside them.
    """
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
            raise LaunchError("coordinator-lock-unusable: aliased or non-regular lock file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _fsync_dir(path: Path) -> None:
    """Make a newly created directory entry durable, not just the file's bytes."""

    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_once(path: Path, payload: dict) -> bool:
    """Create ``path`` exclusively with ``payload``; ``False`` if it existed.

    The bytes are fsynced before the caller proceeds, so a launch intent can
    never be lost to a crash after the effect it authorizes.  The containing
    directory is synced too: the new *name* is part of the record, not only the
    bytes behind it.
    """
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    try:
        os.write(fd, blob.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    _fsync_dir(path.parent)
    return True


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None


class LaunchStore:
    """A shared coordinator directory holding one launch intent per attempt.

    Hosts A and B preparing the same reservation read and write the *same*
    file, so even a unique reservation cannot admit two writers: the second
    host's differing intent is refused as a conflict.

    The directory is also the reservation's *custody*: the newest attempt
    recorded for one reservation is its current holder, so a superseded
    generation is refused when it is recorded and again when its late reply is
    reconciled — in production, not only in a fixture.  An attempt's native id
    and observed start facts are recorded once, so a replay returns the same
    receipt instead of rewriting it.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, attempt_id: str, suffix: str) -> Path:
        # One file per attempt: an unconstrained id could escape ``root``
        # (``..``) or land outside it (a separator), and an id ending in the
        # native suffix would alias its intent file onto another attempt's
        # native record.
        if not (isinstance(attempt_id, str)
                and _SAFE_ATTEMPT_ID.fullmatch(attempt_id) is not None
                and ".." not in attempt_id
                and not attempt_id.endswith(_NATIVE_SUFFIX)):
            raise LaunchError(
                f"attempt id {attempt_id!r} must be a path-safe token that does "
                f"not end in the reserved {_NATIVE_SUFFIX!r}")
        path = self.root / f"{attempt_id}{suffix}"
        if os.path.realpath(path.parent) != os.path.realpath(self.root):
            raise LaunchError(f"attempt id {attempt_id!r} escapes the coordinator root")
        return path

    def _intent_path(self, attempt_id: str) -> Path:
        return self._path(attempt_id, ".json")

    def _native_path(self, attempt_id: str) -> Path:
        return self._path(attempt_id, f"{_NATIVE_SUFFIX}.json")

    def _custody_lock(self) -> Path:
        """The enduring lock file every custody read and write serializes on."""
        return self.root / _CUSTODY_LOCK

    def _recorded(self) -> tuple[LaunchIntent, ...]:
        """Every intent recorded in this coordinator directory."""
        intents = []
        native_name = f"{_NATIVE_SUFFIX}.json"
        for path in sorted(self.root.glob("*.json")):
            if path.name.endswith(native_name):
                continue
            raw = _read_json(path)
            if raw is not None:
                intents.append(LaunchIntent.from_dict(raw))
        return tuple(intents)

    def current_custody(self, workspace: str, issue: str, task: str) -> LaunchIntent | None:
        """The reservation's custody: its recorded attempt of highest generation."""
        same = [i for i in self._recorded()
                if (i.workspace, i.issue, i.task) == (workspace, issue, task)]
        return max(same, key=lambda i: i.generation, default=None)

    def _require_current_custody(self, intent: LaunchIntent) -> None:
        """Refuse an attempt that a newer attempt of its reservation replaced."""
        holder = self.current_custody(intent.workspace, intent.issue, intent.task)
        if holder is None:
            raise LaunchError("this attempt is not recorded in the coordinator directory")
        if holder.generation > intent.generation:
            raise LaunchError(
                f"reservation custody is at attempt {holder.attempt_id!r} generation "
                f"{holder.generation}; attempt {intent.attempt_id!r} generation "
                f"{intent.generation} is superseded")

    def record(self, intent: LaunchIntent) -> LaunchIntent:
        """Persist the intent, idempotently, under the reservation's custody.

        An identical re-request (a duplicate launch) returns the recorded intent
        unchanged; any field that differs is refused, so two requests cannot
        describe one attempt two ways. Two attempts can never hold one generation
        of a reservation, and a superseded generation can never be recorded after
        its successor — the directory is the durable record, so this holds
        outside any test fixture.
        """
        with _lock(self._custody_lock()):
            holder = self.current_custody(intent.workspace, intent.issue, intent.task)
            if holder is not None:
                if intent.generation < holder.generation:
                    raise LaunchError(
                        f"reservation custody is at attempt {holder.attempt_id!r} "
                        f"generation {holder.generation}; attempt {intent.attempt_id!r} "
                        f"generation {intent.generation} is superseded")
                if (intent.generation == holder.generation
                        and intent.attempt_id != holder.attempt_id):
                    raise LaunchError(
                        f"attempt {holder.attempt_id!r} already holds generation "
                        f"{holder.generation} of this reservation")
            path = self._intent_path(intent.attempt_id)
            if not _write_once(path, intent.to_dict()):
                if _read_json(path) != intent.to_dict():
                    raise LaunchError("conflicting launch request")
        return intent

    def read(self, attempt_id: str) -> LaunchIntent | None:
        raw = _read_json(self._intent_path(attempt_id))
        return LaunchIntent.from_dict(raw) if raw is not None else None

    def claim_native(self, intent: LaunchIntent, native_id: str, *, started_at: str = "",
                     resource_id: str = "") -> str:
        """Bind the native id and the observed start facts to the attempt once.

        A duplicate launch or a replayed lost start reply returns the facts
        already recorded. A *different* id — a mismatched worker — cannot accept
        the attempt, and a replay that disagrees about ``started_at`` or
        ``resource_id`` is refused rather than allowed to rewrite the receipt.
        An attempt whose reservation custody has moved on cannot claim at all.
        """
        if not _nonempty(native_id):
            raise LaunchError("native_id must be a non-empty string")
        recorded = self.read(intent.attempt_id)
        if recorded is None or recorded != intent:
            raise LaunchError("launch intent mismatch")
        with _lock(self._custody_lock()):
            self._require_current_custody(intent)
            path = self._native_path(intent.attempt_id)
            row = {"native_id": native_id, "operation_id": intent.operation_id,
                   "started_at": started_at, "resource_id": resource_id}
            if not _write_once(path, row):
                held = _read_json(path) or {}
                if held.get("native_id") != native_id:
                    raise LaunchError("a mismatched native id cannot accept this attempt")
                if held != row:
                    raise LaunchError("a conflicting start reply cannot accept this attempt")
        return native_id

    def native_id(self, attempt_id: str) -> str | None:
        raw = _read_json(self._native_path(attempt_id))
        return raw["native_id"] if raw else None

    def accept_reply(self, intent: LaunchIntent, *, native_id: str,
                     started_at: str = "", resource_id: str = "") -> dict:
        """Reconcile a start reply against the recorded intent.

        The reply is accepted only when the recorded intent is exactly this one,
        the attempt still holds its reservation's custody, and the native facts
        are the ones already recorded (or are being recorded now). Returns the
        *recorded* receipt, so a replay returns the facts it returned the first
        time instead of rewriting them.
        """
        recorded = self.read(intent.attempt_id)
        if recorded is None or recorded != intent:
            raise LaunchError("launch intent mismatch")
        self.claim_native(intent, native_id, started_at=started_at, resource_id=resource_id)
        held = _read_json(self._native_path(intent.attempt_id))
        if held is None:
            raise LaunchError("the recorded start reply is missing")
        receipt = dict(intent.to_dict())
        receipt.update(native_id=held["native_id"], started_at=held.get("started_at", ""),
                       resource_id=held.get("resource_id", ""))
        return receipt


# --------------------------------------------------------------------------- #
# First-request binding: the exact brief must reach the worker's first request.
# --------------------------------------------------------------------------- #

def first_request_text(session_path: Path, session_id: str) -> str:
    """The first user turn recorded in a native session — the request the model
    first receives.

    Reuses the one native parser (``otto.session_logs.inventory.read_session``,
    an adapter onto ``otto.hosts.omp_controller._snapshot``) rather than opening
    a second code path onto the same bytes, so both OMP 17.4.0 and 19.6.1 are
    read the same way.
    """
    from ..session_logs import inventory as session_logs

    _header, entries = session_logs.read_session(session_path, session_id)
    for row in entries:
        if row.get("type") != "message":
            continue
        message = row.get("message") or {}
        if message.get("role") != "user":
            continue
        # The *first* user turn is the worker's first request. If its content is
        # not readable text, refuse: skipping to a later turn would let a session
        # whose first request was not the brief satisfy verification on a later
        # one, so it must fail closed rather than fall through.
        text = omp_controller._message_text(message)
        if text is None:
            raise LaunchError("native session's first user request is unreadable")
        return text
    raise LaunchError("native session has no first user request")


def verify_first_request(intent: LaunchIntent, session_path: Path, session_id: str, *,
                         store: LaunchStore | None = None,
                         expected_text: str | None = None) -> str:
    """Prove the exact authorized brief is the worker's first request.

    Blocks (``LaunchError``) when ``store`` is supplied and this session is not
    the native id the store claimed for the attempt, when the first request is
    missing, when it differs from the brief the intent bound, or when its digest
    does not equal ``intent.brief_sha256``. Returns the verified digest.
    """
    if store is not None:
        claimed = store.native_id(intent.attempt_id)
        if claimed is None:
            raise LaunchError("no native session is claimed for this attempt")
        if session_id != claimed:
            raise LaunchError(
                f"session {session_id!r} is not the claimed native id {claimed!r} "
                "of this attempt")
    actual = first_request_text(session_path, session_id)
    if not actual.strip():
        raise LaunchError("first model request carries no brief")
    if expected_text is not None and actual != expected_text:
        raise LaunchError("first model request brief changed")
    digest = hashlib.sha256(actual.encode("utf-8")).hexdigest()
    if digest != intent.brief_sha256:
        raise LaunchError("first model request does not carry the exact brief")
    return digest


def activate_worker(store: LaunchStore, intent: LaunchIntent, *, native_id: str,
                    session_path: Path, session_id: str, started_at: str = "",
                    resource_id: str = "") -> dict:
    """Activate one admitted worker: reconcile the reply, prove its first request.

    This is the production activation path: it is what turns a confirmed
    admission into a running worker. It refuses (``LaunchError``) before the
    worker is treated as running when the recorded intent is not this attempt,
    when the reservation's custody has moved on to a successor, when the reply
    disagrees with the recorded facts, or when the first model request recorded
    in the claimed native session is not the exact authorized brief.

    Returns the immutable receipt plus the verified brief digest. Starting the
    process stays with the live controller ``start`` this contract consumes.
    """
    receipt = store.accept_reply(intent, native_id=native_id, started_at=started_at,
                                resource_id=resource_id)
    digest = verify_first_request(intent, session_path, session_id, store=store)
    return {**receipt, "brief_digest": digest}
