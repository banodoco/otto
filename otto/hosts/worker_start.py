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
* **A replacement advances the generation (RS1 Finding 1, fail-closed).** A fresh
  start has no predecessor; a replacement whose generation does not advance past
  its predecessor is refused before any intent is recorded.
* **A duplicate launch or a lost start reply yields one native id.** The native
  session id is claimed once per attempt; replaying the reply returns that id and
  a *different* id cannot accept the attempt.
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

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Mapping

from . import omp_controller
from .base import Binding
from ..worker_brief import WorkerBrief, render_brief

__all__ = [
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

def _write_once(path: Path, payload: dict) -> bool:
    """Create ``path`` exclusively with ``payload``; ``False`` if it existed.

    The bytes are fsynced before the caller proceeds, so a launch intent can
    never be lost to a crash after the effect it authorizes.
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
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _intent_path(self, attempt_id: str) -> Path:
        return self.root / f"{attempt_id}.json"

    def _native_path(self, attempt_id: str) -> Path:
        return self.root / f"{attempt_id}.native.json"

    def record(self, intent: LaunchIntent) -> LaunchIntent:
        """Persist the intent, idempotently.

        An identical re-request (a duplicate launch) returns the recorded intent
        unchanged; any field that differs is refused, so two requests cannot
        describe one attempt two ways.
        """
        path = self._intent_path(intent.attempt_id)
        if not _write_once(path, intent.to_dict()):
            if _read_json(path) != intent.to_dict():
                raise LaunchError("conflicting launch request")
        return intent

    def read(self, attempt_id: str) -> LaunchIntent | None:
        raw = _read_json(self._intent_path(attempt_id))
        return LaunchIntent.from_dict(raw) if raw is not None else None

    def claim_native(self, intent: LaunchIntent, native_id: str) -> str:
        """Bind the native session id to the attempt exactly once.

        A duplicate launch or a replayed lost start reply returns the id already
        recorded. A *different* id — a mismatched worker — cannot accept the
        attempt, so no second native session can claim it.
        """
        if not _nonempty(native_id):
            raise LaunchError("native_id must be a non-empty string")
        recorded = self.read(intent.attempt_id)
        if recorded is None or recorded != intent:
            raise LaunchError("launch intent mismatch")
        path = self._native_path(intent.attempt_id)
        row = {"native_id": native_id, "operation_id": intent.operation_id}
        if not _write_once(path, row):
            held = _read_json(path)
            if held != row:
                raise LaunchError("a mismatched native id cannot accept this attempt")
        return native_id

    def native_id(self, attempt_id: str) -> str | None:
        raw = _read_json(self._native_path(attempt_id))
        return raw["native_id"] if raw else None

    def accept_reply(self, intent: LaunchIntent, *, native_id: str,
                     started_at: str = "", resource_id: str = "") -> dict:
        """Reconcile a start reply against the recorded intent.

        The reply is accepted only when the recorded intent is exactly this one
        and the native id is the one already claimed (or is being claimed now).
        Returns the receipt: the recorded intent plus the observed native facts.
        """
        recorded = self.read(intent.attempt_id)
        if recorded is None or recorded != intent:
            raise LaunchError("launch intent mismatch")
        self.claim_native(intent, native_id)
        receipt = dict(intent.to_dict())
        receipt.update(native_id=native_id, started_at=started_at, resource_id=resource_id)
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
        text = omp_controller._message_text(message)
        if text is not None:
            return text
    raise LaunchError("native session has no first user request")


def verify_first_request(intent: LaunchIntent, session_path: Path, session_id: str, *,
                         expected_text: str | None = None) -> str:
    """Prove the exact authorized brief is the worker's first request.

    Blocks (``LaunchError``) when the first request is missing, differs from the
    brief the intent bound, or its digest does not equal ``intent.brief_sha256``.
    Returns the verified digest.
    """
    actual = first_request_text(session_path, session_id)
    if not actual.strip():
        raise LaunchError("first model request carries no brief")
    if expected_text is not None and actual != expected_text:
        raise LaunchError("first model request brief changed")
    digest = hashlib.sha256(actual.encode("utf-8")).hexdigest()
    if digest != intent.brief_sha256:
        raise LaunchError("first model request does not carry the exact brief")
    return digest
