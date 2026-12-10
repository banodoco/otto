"""Common host adapter contract (HB-1 section 6).

An adapter answers where a session runs and how it is started, woken,
kept alive and stopped. Adapters advertise only capabilities they have
evidence for, per binding. A missing operation returns unsupported or
unknown; it never simulates success. Delivery results use the section
6.2 vocabulary and liveness the section 6.3 vocabulary.
"""

from __future__ import annotations

import json
import time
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
    custody: str = "adopted"     # adopted | created | retired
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


class BindingStore:
    """Durable per-binding state outside any supervised process.

    Restart budget, consumed attempts, heartbeat and the delivery journal
    live here so a supervisor restart cannot silently reset the cap.
    """

    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / "hosts.json"
        self.data = self._load()

    def _load(self):
        if self.path.is_file():
            return json.loads(self.path.read_text())
        return {"bindings": {}, "restart": {}, "journal": {}, "heartbeats": {}}

    def save(self):
        self.path.write_text(json.dumps(self.data, sort_keys=True, indent=1))

    def put_binding(self, binding: Binding):
        self.data["bindings"][binding.binding_id] = binding.to_dict()
        self.save()

    def get_binding(self, binding_id: str) -> Binding | None:
        raw = self.data["bindings"].get(binding_id)
        return Binding.from_dict(raw) if raw else None

    def record_heartbeat(self, binding_id, at, target_activity_at=None):
        entry = self.data["heartbeats"].setdefault(binding_id, {})
        entry["controller"] = at
        if target_activity_at:
            entry["target_activity"] = target_activity_at
        self.save()

    def heartbeat(self, binding_id):
        return dict(self.data["heartbeats"].get(binding_id, {}))

    # delivery journal: pending is durable before the host side effect
    def journal_pending(self, binding_id, message_id, digest, marker):
        key = f"{binding_id}|{message_id}|{digest}"
        self.data["journal"].setdefault(key, {
            "binding_id": binding_id, "message_id": message_id,
            "digest": digest, "marker": marker, "state": "pending",
            "at": time.time(), "observations": []})
        self.save()
        return key

    def journal_result(self, key, result: DeliveryResult):
        entry = self.data["journal"].setdefault(key, {})
        entry.update(state=result.status.value, receipt=result.receipt,
                     reason=result.reason, at=time.time())
        self.save()

    def journal_get(self, binding_id, message_id, digest):
        return self.data["journal"].get(f"{binding_id}|{message_id}|{digest}")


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

    def _entry(self, binding_id):
        return self.store.data["restart"].setdefault(
            binding_id, {"cap": self.cap, "consumed": 0, "events": []})

    def record(self, binding_id: str, kind: str) -> Observation:
        """kind: crash | waiting-resume | deliberate-resume"""
        entry = self._entry(binding_id)
        entry["cap"] = self.cap
        at = time.time()
        if kind == "crash":
            entry["consumed"] += 1
        entry["events"].append({"kind": kind, "at": at, "consumed": entry["consumed"]})
        self.store.save()
        exhausted = kind == "crash" and entry["consumed"] > self.cap
        if exhausted:
            return Observation(
                LivenessStatus.BLOCKED, binding_id=binding_id,
                reason=(f"restart cap exhausted: {entry['consumed'] - 1} automatic restarts "
                        f"used of cap {self.cap}"),
                next_mover="the named manual receiver for this binding", at=at)
        status = (LivenessStatus.WAITING if kind == "waiting-resume"
                  else LivenessStatus.STARTING if entry["consumed"] else LivenessStatus.PREPARED)
        return Observation(status, binding_id=binding_id, at=at,
                           reason=f"{kind} recorded; consumed {entry['consumed']} of cap {self.cap}")

    def consumed(self, binding_id: str) -> int:
        return int(self._entry(binding_id)["consumed"])

    def exhausted(self, binding_id: str) -> bool:
        e = self._entry(binding_id)
        return e["consumed"] > e["cap"]
