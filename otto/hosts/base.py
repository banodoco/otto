"""Common host adapter contract (HB-1 section 6).

An adapter answers where a session runs and how it is started, woken,
kept alive and stopped. Adapters advertise only capabilities they have
evidence for, per binding. A missing operation returns unsupported or
unknown; it never simulates success. Delivery results use the section
6.2 vocabulary and liveness the section 6.3 vocabulary.
"""

from __future__ import annotations

import copy
import fcntl
import json
import os
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path


class DeliveryStatus(str, Enum):
    READ = "read"
    QUEUED = "queued"
    ACCEPTED = "accepted"
    WOKEN = "woken"
    RESUMED = "resumed"
    REFUSED = "refused"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class LivenessStatus(str, Enum):
    PREPARED = "prepared"
    STARTING = "starting"
    RUNNING = "running"
    WAITING = "waiting"
    DONE = "done"
    BLOCKED = "blocked"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


class CapabilityName(str, Enum):
    START = "start"
    QUEUE = "queue"
    WAKE = "wake"
    RESUME = "resume"
    INTERRUPT = "interrupt"
    STOP = "stop"
    OBSERVE = "observe"
    SCHEDULE = "schedule"
    ARTIFACTS = "artifacts"


@dataclass
class Capability:
    name: str
    supported: bool
    evidence: str = ""
    evidence_at: float | None = None
    detail: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class Binding:
    binding_id: str
    adapter_id: str
    run: str = ""
    actor: str = ""
    session: str = ""
    native_id: str = ""          # adapter-private native handle (e.g. tab id)
    native_url: str = ""         # recorded conversation/target URL
    generation: int = 1
    owned: bool = False          # adapter created and may close the target
    # custody: "" (undecided: start creates) | created | adopted | retired.
    # Adoption of a pre-existing tab must be explicit (custody="adopted" with
    # exact native id/URL evidence); a fresh binding never adopts by URL alone.
    custody: str = ""
    watermark: dict = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class DeliveryResult:
    status: DeliveryStatus
    binding_id: str = ""
    message_id: str = ""
    digest: str = ""
    receipt: str = ""
    target: str = ""
    interrupted: bool = False
    reason: str = ""
    next_mover: str = ""
    at: float = field(default_factory=time.time)

    def to_dict(self):
        d = asdict(self)
        d["status"] = self.status.value
        return d


@dataclass
class Observation:
    status: LivenessStatus
    binding_id: str = ""
    controller_heartbeat_at: float | None = None
    target_activity_at: float | None = None
    last_tick_at: float | None = None
    terminal_outcome: str = ""
    reason: str = ""
    next_mover: str = ""
    at: float = field(default_factory=time.time)

    def to_dict(self):
        d = asdict(self)
        d["status"] = self.status.value
        return d


@dataclass
class ArtifactResult:
    status: str  # retrieved | unknown | unsupported | refused
    binding_id: str = ""
    artifacts: list = field(default_factory=list)
    reason: str = ""
    next_mover: str = ""
    at: float = field(default_factory=time.time)

    def to_dict(self):
        return asdict(self)


def unsupported(binding_id: str, operation: str, message_id: str = "",
                digest: str = "") -> DeliveryResult:
    return DeliveryResult(
        DeliveryStatus.UNSUPPORTED, binding_id=binding_id,
        message_id=message_id, digest=digest,
        reason=f"{operation} is not an evidenced capability of this adapter for this binding",
        next_mover="a host that evidences this capability, or a named manual receiver")


class HostAdapter:
    """Common interface. Subclasses override only evidenced operations."""

    adapter_id = "base"

    def capabilities(self, binding: Binding) -> dict[str, Capability]:
        return {name.value: Capability(name.value, False,
                                        detail="no capability evidence for this binding")
                for name in CapabilityName}

    def start(self, binding: Binding) -> DeliveryResult:
        return unsupported(binding.binding_id, "start")

    def deliver(self, binding: Binding, message_id: str, digest: str, text: str,
                mode: str = "wake") -> DeliveryResult:
        return unsupported(binding.binding_id, f"deliver({mode})", message_id, digest)

    def reconcile(self, binding: Binding, message_id: str, digest: str) -> DeliveryResult:
        return unsupported(binding.binding_id, "reconcile", message_id, digest)

    def observe(self, binding: Binding) -> Observation:
        return Observation(LivenessStatus.UNKNOWN, binding_id=binding.binding_id,
                           reason="adapter does not observe this binding",
                           next_mover="the session's controller or a named manual receiver")

    def heartbeat(self, binding: Binding, store: "BindingStore") -> Observation:
        obs = self.observe(binding)
        obs.controller_heartbeat_at = time.time()
        store.record_heartbeat(binding.binding_id, obs.controller_heartbeat_at,
                               obs.target_activity_at)
        return obs

    def stop(self, binding: Binding) -> DeliveryResult:
        return unsupported(binding.binding_id, "stop")

    def schedule(self, binding: Binding, slot: dict) -> DeliveryResult:
        return unsupported(binding.binding_id, "schedule")

    def artifacts(self, binding: Binding, destination: str = "") -> ArtifactResult:
        return ArtifactResult(
            "unsupported", binding_id=binding.binding_id,
            reason="artifact retrieval is not an evidenced capability of this adapter",
            next_mover="the host that produced the artifacts, by exact provider identity")


def _empty_store():
    return {"bindings": {}, "restart": {}, "journal": {}, "heartbeats": {}}


class BindingStore:
    """Durable per-binding state outside any supervised process.

    Restart budget, consumed attempts, heartbeat and the delivery journal
    live here so a supervisor restart cannot silently reset the cap.

    Every operation re-reads the file under an exclusive advisory lock,
    mutates that fresh snapshot, and publishes atomically (tempfile +
    fsync + os.replace + directory fsync). A process holding a stale
    in-memory snapshot therefore cannot erase another writer's receipt:
    its write is applied to the current on-disk state, never over it.
    """

    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / "hosts.json"
        self._lock_path = self.state_dir / "hosts.json.lock"
        self.data = self._load_fresh()

    # -- durable primitives -------------------------------------------
    def _load_fresh(self):
        if self.path.is_file():
            data = json.loads(self.path.read_text())
            for key, default in _empty_store().items():
                data.setdefault(key, default)
            return data
        return _empty_store()

    def _save_locked(self, data):
        fd, tmp = tempfile.mkstemp(dir=self.state_dir, prefix="hosts.json.",
                                   suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(json.dumps(data, sort_keys=True, indent=1))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        dir_fd = os.open(self.state_dir, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    @contextmanager
    def _locked(self):
        with open(self._lock_path, "a+") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            try:
                self.data = self._load_fresh()
                yield self.data
            finally:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)

    def transact(self, mutator, *, save=True):
        """Apply ``mutator(data)`` to the fresh on-disk state under lock.

        Returns a deep copy of the mutator's result so callers can never
        hold (and later write back) a stale snapshot.
        """
        with self._locked() as data:
            result = mutator(data)
            if save:
                self._save_locked(data)
            return copy.deepcopy(result)

    def save(self):
        # Legacy compatibility for callers that mutated self.data directly.
        # Internal callers use transact(). Merge the caller's snapshot over
        # the fresh on-disk state per top-level key (per binding/entry key),
        # so keys added by another writer after the snapshot survive.
        caller = copy.deepcopy(self.data)
        with self._locked() as data:
            for section, values in caller.items():
                if isinstance(values, dict) and isinstance(data.get(section), dict):
                    data[section].update(values)
                else:
                    data[section] = values
            self._save_locked(data)

    # -- bindings ------------------------------------------------------
    def put_binding(self, binding: Binding):
        payload = binding.to_dict()
        self.transact(lambda d: d["bindings"].__setitem__(
            binding.binding_id, payload))

    def get_binding(self, binding_id: str) -> Binding | None:
        def read(d):
            raw = d["bindings"].get(binding_id)
            return Binding.from_dict(copy.deepcopy(raw)) if raw else None
        return self.transact(read, save=False)

    def all_bindings(self):
        def read(d):
            return [Binding.from_dict(copy.deepcopy(raw))
                    for raw in d["bindings"].values()]
        return self.transact(read, save=False)

    def record_heartbeat(self, binding_id, at, target_activity_at=None):
        def mutate(d):
            entry = d["heartbeats"].setdefault(binding_id, {})
            entry["controller"] = at
            if target_activity_at:
                entry["target_activity"] = target_activity_at
        self.transact(mutate)

    def heartbeat(self, binding_id):
        return self.transact(
            lambda d: dict(d["heartbeats"].get(binding_id, {})), save=False)

    # -- delivery journal ----------------------------------------------
    # Identity is binding generation + logical message_id + exact digest
    # (HB-1 section 5.1). The same logical ID under a changed digest is a
    # conflict recorded against the one existing entry, never a second
    # delivery.
    @staticmethod
    def journal_key(binding_id, generation, message_id, digest):
        return f"{binding_id}|{generation}|{message_id}|{digest}"

    def journal_find(self, binding_id, generation, message_id):
        """The one entry for this logical message (any digest), or None."""
        def read(d):
            for entry in d["journal"].values():
                if (entry.get("binding_id") == binding_id
                        and entry.get("generation", 1) == generation
                        and entry.get("message_id") == message_id):
                    return copy.deepcopy(entry)
            return None
        return self.transact(read, save=False)

    def journal_get(self, binding_id, message_id, digest, generation=1):
        def read(d):
            entry = d["journal"].get(
                self.journal_key(binding_id, generation, message_id, digest))
            if entry is not None:
                return copy.deepcopy(entry)
            # Legacy keys predate generation-aware identity.
            for candidate in d["journal"].values():
                if (candidate.get("binding_id") == binding_id
                        and candidate.get("message_id") == message_id
                        and candidate.get("digest") == digest):
                    return copy.deepcopy(candidate)
            return None
        return self.transact(read, save=False)

    def journal_pending(self, binding_id, message_id, digest, marker,
                        generation=1):
        key = self.journal_key(binding_id, generation, message_id, digest)

        def mutate(d):
            d["journal"].setdefault(key, {
                "binding_id": binding_id, "generation": generation,
                "message_id": message_id, "digest": digest, "marker": marker,
                "state": "pending", "at": time.time(), "observations": [],
                "conflicts": []})
            return key
        return self.transact(mutate)

    def journal_result(self, key, result: DeliveryResult):
        def mutate(d):
            entry = d["journal"].setdefault(key, {"observations": [],
                                                  "conflicts": []})
            entry.update(state=result.status.value, receipt=result.receipt,
                         reason=result.reason, at=time.time())
        self.transact(mutate)

    def journal_conflict(self, binding_id, generation, message_id,
                         digest, marker):
        """Record a changed-payload observation against the existing entry."""
        def mutate(d):
            for entry in d["journal"].values():
                if (entry.get("binding_id") == binding_id
                        and entry.get("generation", 1) == generation
                        and entry.get("message_id") == message_id):
                    entry.setdefault("conflicts", []).append({
                        "digest": digest, "marker": marker, "at": time.time(),
                        "reason": "same logical message_id, changed payload digest"})
                    entry.setdefault("observations", []).append(
                        {"digest": digest, "at": time.time(), "conflict": True})
                    return copy.deepcopy(entry)
            return None
        return self.transact(mutate)

    def journal_forget(self, key):
        """Drop an entry affirmatively known never to have been submitted."""
        self.transact(lambda d: d["journal"].pop(key, None))


class RestartBudget:
    """Persisted restart cap per binding (section 6.3).

    Automatic crash restarts consume the budget; a deliberate resume from
    WAITING does not. Exhaustion yields BLOCKED with a named next mover.
    The store is re-read on construction, so a new supervisor process
    inherits the consumed attempts instead of resetting them.
    """

    def __init__(self, store: BindingStore, cap: int = 3):
        if cap < 0:
            raise ValueError("restart cap must not be negative")
        self.store = store
        self.cap = cap

    def _entry_in(self, data, binding_id):
        # The first cap recorded for a binding is authoritative. A later
        # budget object (even with a larger --cap) never replaces it, so
        # cap replacement cannot reset or raise an exhausted budget.
        return data["restart"].setdefault(
            binding_id, {"cap": self.cap, "consumed": 0, "events": []})

    def _read_entry(self, binding_id):
        def read(d):
            entry = d["restart"].get(binding_id)
            if entry is None:
                return {"cap": self.cap, "consumed": 0, "events": []}
            return copy.deepcopy(entry)
        return self.store.transact(read, save=False)

    def stored_cap(self, binding_id: str) -> int:
        return int(self._read_entry(binding_id)["cap"])

    def can_restart(self, binding_id: str) -> bool:
        """Automatic-recovery gate: True while consumed attempts remain."""
        entry = self._read_entry(binding_id)
        return entry["consumed"] < entry["cap"]

    def record(self, binding_id: str, kind: str) -> Observation:
        """kind: crash | waiting-resume | deliberate-resume"""
        at = time.time()

        def mutate(d):
            entry = self._entry_in(d, binding_id)
            cap = entry["cap"]  # stored cap wins; never overwritten
            if kind == "crash":
                entry["consumed"] += 1
            entry["events"].append({"kind": kind, "at": at,
                                    "consumed": entry["consumed"]})
            return {"cap": cap, "consumed": entry["consumed"]}

        result = self.store.transact(mutate)
        cap, consumed = result["cap"], result["consumed"]
        if kind == "crash" and consumed > cap:
            return Observation(
                LivenessStatus.BLOCKED, binding_id=binding_id,
                reason=(f"restart cap exhausted: {consumed - 1} automatic restarts "
                        f"used of cap {cap}"),
                next_mover="the named manual receiver for this binding", at=at)
        status = (LivenessStatus.WAITING if kind == "waiting-resume"
                  else LivenessStatus.STARTING if consumed else LivenessStatus.PREPARED)
        return Observation(status, binding_id=binding_id, at=at,
                           reason=f"{kind} recorded; consumed {consumed} of cap {cap}")

    def consumed(self, binding_id: str) -> int:
        return int(self._read_entry(binding_id)["consumed"])

    def exhausted(self, binding_id: str) -> bool:
        # Gate semantics: no automatic restart remains once every allowed
        # attempt has been consumed.
        entry = self._read_entry(binding_id)
        return entry["consumed"] >= entry["cap"]
