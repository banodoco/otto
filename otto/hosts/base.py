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
import math
import os
import tempfile
import threading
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
    governing_owner: str = ""   # trusted pre-launch assignment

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
        store.record_heartbeat(binding.binding_id, obs.controller_heartbeat_at)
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
    return {"bindings": {}, "restart": {}, "journal": {}, "heartbeats": {},
            "custody_transfers": {}, "retired_bindings": {}}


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

    _lifecycle_registry = {}
    _lifecycle_registry_guard = threading.Lock()

    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / "hosts.json"
        self._lock_path = self.state_dir / "hosts.json.lock"
        self._lifecycle_path = self.state_dir / "hosts.json.lifecycle.lock"
        self.data = self._load_fresh()

    @contextmanager
    def lifecycle_lock(self):
        """Serialize a whole custody/delivery operation across processes.

        Individual store transactions lock only themselves; this lock is
        held across check-claim-submit and custody check+transition so
        two controllers cannot both pass a check before either records
        its claim. Reentrant for the holding thread (nested adapter
        operations); held via flock for other processes. The lock file
        is separate from the per-transaction lock, so transactions
        inside the operation never deadlock against it.
        """
        key = str(self._lifecycle_path.resolve())
        with BindingStore._lifecycle_registry_guard:
            entry = BindingStore._lifecycle_registry.setdefault(
                key, {"rlock": threading.RLock(), "fh": None, "depth": 0})
        entry["rlock"].acquire()
        try:
            if entry["fh"] is None:
                fh = open(self._lifecycle_path, "a+")
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                entry["fh"] = fh
            entry["depth"] += 1
            try:
                yield
            finally:
                entry["depth"] -= 1
                if entry["depth"] == 0:
                    fh = entry["fh"]
                    entry["fh"] = None
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                    fh.close()
        finally:
            entry["rlock"].release()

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
        """Refresh legacy diagnostic snapshots; never publish stale state.

        Only typed transactions below write custody, journal and evidence.
        A mutable copy of the JSON file is not a transition API.
        """
        with self._locked():
            pass

    # -- bindings ------------------------------------------------------
    _CUSTODY_KEYS = frozenset({"creation_intent", "stop_unconfirmed",
                               "stop_confirmed", "custody_verified",
                               "custody_transfer_confirmation", "custody_transfer"})

    @staticmethod
    def _identity(record):
        return tuple(record.get(k) for k in (
            "adapter_id", "run", "actor", "session", "governing_owner",
            "generation", "native_id", "native_url", "owned", "custody"))

    @staticmethod
    def _unresolved(record):
        w = record.get("watermark") or {}
        return ((w.get("creation_intent") or {}).get("state") == "pending"
                or (w.get("stop_unconfirmed") or {}).get("state") == "unconfirmed")

    @staticmethod
    def _verified(record):
        w = record.get("watermark") or {}
        return (record.get("custody") in ("created", "adopted")
                and bool(record.get("native_id") and record.get("native_url"))
                and w.get("custody_verified") is True)

    @staticmethod
    def _transfer_key(binding_id, generation):
        return json.dumps([binding_id, generation], separators=(",", ":"))

    @classmethod
    def _native_owner_in(cls, data, binding_id, native_id, native_url=""):
        from urllib.parse import urlparse
        # A second tab pointing to the same conversation is another writer
        # for the same session, even when its native target id differs.
        def conversation(url):
            parsed = urlparse(url or "")
            if parsed.path.startswith("/c/"):
                return (parsed.scheme, parsed.netloc, parsed.path.rstrip("/"))
            return None
        conv = conversation(native_url)
        for bid, other in data["bindings"].items():
            if bid == binding_id:
                continue
            transfer = data["custody_transfers"].get(
                cls._transfer_key(bid, other.get("generation", 1)))
            if other.get("custody") == "retired" and transfer is None:
                continue
            if ((native_id and other.get("native_id") == native_id)
                    or (conv and conversation(other.get("native_url")) == conv)):
                return bid
            intent = (other.get("watermark") or {}).get("creation_intent") or {}
            if intent.get("state") == "pending" and native_id:
                # An unresolved creation reserves a returned target and any
                # previously unseen target on its launch origin. Do not let a
                # second binding adopt an unaccounted-for creation.
                launch, candidate = urlparse(intent.get("url", "")), urlparse(native_url)
                if (intent.get("target_id") == native_id
                        or (native_id not in intent.get("pre_ids", [])
                            and launch.scheme == candidate.scheme
                            and launch.netloc == candidate.netloc)):
                    return bid
        return None

    def native_owner(self, binding_id, native_id, native_url=""):
        return self.transact(lambda d: self._native_owner_in(
            d, binding_id, native_id, native_url), save=False)

    @classmethod
    def _recorded_transfer_confirmed(cls, data, old, new):
        receipt = data["custody_transfers"].get(cls._transfer_key(
            old["binding_id"], old["generation"]))
        return bool(receipt and receipt.get("state") == "confirmed"
                    and old.get("custody") == "retired"
                    and receipt.get("to_generation") == new.get("generation")
                    and receipt.get("new_writer") == new.get("session")
                    and receipt.get("governing_owner") == old.get("governing_owner")
                    and receipt.get("old_writer") == old.get("session")
                    and new.get("custody") == receipt.get("prior_custody")
                    and all(old.get(k) == new.get(k) for k in (
                        "adapter_id", "run", "actor", "governing_owner",
                        "native_id", "native_url", "owned")))

    def put_binding(self, binding: Binding) -> bool:
        """Prepare a binding, or activate a separately confirmed successor.

        Ordinary caller snapshots cannot assert native ownership, settle a
        creation/stop intent, rewrite a verified assignment or manufacture
        governing-owner transfer evidence. The adapter uses the private CAS
        transition below for its observed native effects.
        """
        payload = binding.to_dict()
        if (not binding.binding_id or type(binding.generation) is not int
                or binding.generation < 1):
            return False
        def mutate(d):
            old = d["bindings"].get(binding.binding_id)
            if old is not None and payload == old:
                return True
            if old is not None and payload["generation"] <= old["generation"]:
                return False
            if self._native_owner_in(d, binding.binding_id,
                                     binding.native_id, binding.native_url):
                return False
            transfer = False
            if old is not None:
                if (payload["generation"] != old["generation"] + 1
                        or old.get("custody") != "retired" or self._unresolved(old)):
                    return False
                if self._unresolved_delivery_in(d, binding.binding_id, old["generation"]):
                    return False
                receipt = d["custody_transfers"].get(self._transfer_key(
                    binding.binding_id, old["generation"]))
                if receipt is not None:
                    transfer = self._recorded_transfer_confirmed(d, old, payload)
                    if not transfer:
                        return False
                elif not (old.get("watermark") or {}).get("stop_confirmed"):
                    return False
            if transfer:
                # Keep the actual native custody receipt, not caller flags.
                payload["watermark"] = copy.deepcopy(old["watermark"])
            elif (binding.owned or binding.custody not in ("", "adopted")
                    or self._CUSTODY_KEYS.intersection(binding.watermark or {})):
                return False
            if old is not None:
                d["retired_bindings"][self._transfer_key(
                    binding.binding_id, old["generation"])] = copy.deepcopy(old)
                d["heartbeats"].pop(binding.binding_id, None)
            d["bindings"][binding.binding_id] = payload
            return True
        with self.lifecycle_lock():
            return self.transact(mutate)

    def _transition_binding(self, binding: Binding, expected: Binding | None) -> bool:
        """Adapter-only compare-and-set while holding the lifecycle lock.

        No generation advance or identity change is permitted here. A
        verified operation may establish missing identity at start, establish
        its own newly submitted conversation URL, or settle its own intent.
        """
        payload = binding.to_dict()
        previous = expected.to_dict() if expected is not None else None
        def mutate(d):
            old = d["bindings"].get(binding.binding_id)
            # from_dict normalizes new fields on preexisting state.
            if (Binding.from_dict(old).to_dict() if old else None) != previous:
                return False
            if old is not None:
                if (old.get("generation", 1) != binding.generation
                        or old.get("custody") == "retired"
                        or any(old.get(k) and old[k] != payload.get(k) for k in (
                            "adapter_id", "run", "actor", "session", "governing_owner", "native_id"))):
                    return False
            if binding.custody != "retired" and self._native_owner_in(
                    d, binding.binding_id, binding.native_id, binding.native_url):
                return False
            d["bindings"][binding.binding_id] = payload
            return True
        with self.lifecycle_lock():
            return self.transact(mutate)

    def record_custody_transfer(self, binding_id, from_generation,
                                to_generation, governing_owner, confirmed_by,
                                old_writer, old_writer_evidence,
                                old_writer_evidence_at=None, *, new_writer="",
                                changes_evidence="", confirmation_evidence="") -> bool:
        """Record a trusted controller's externally verified owner receipt.

        The governing owner and old writer must already belong to the durable
        assignment. The next writer is explicitly nominated. Evidence must
        cover retirement AND accounting for local changes. This is a private
        trusted administrative boundary, not remote caller authentication.
        Retire the old generation in the same transaction as the receipt.
        """
        if (not governing_owner or confirmed_by != governing_owner
                or not old_writer or not new_writer or new_writer == old_writer
                or not old_writer_evidence or not changes_evidence or not confirmation_evidence
                or to_generation != from_generation + 1):
            return False
        at = time.time() if old_writer_evidence_at is None else old_writer_evidence_at
        if type(at) not in (int, float) or not math.isfinite(at) or at <= 0:
            return False
        def mutate(d):
            old = d["bindings"].get(binding_id)
            if (not old or old.get("generation", 1) != from_generation
                    or old.get("governing_owner") != governing_owner
                    or old.get("session") != old_writer or not self._verified(old)
                    or self._unresolved(old) or at < old.get("created_at", 0)):
                return False
            if self._unresolved_delivery_in(d, binding_id, from_generation):
                return False
            key = self._transfer_key(binding_id, from_generation)
            if key in d["custody_transfers"]:
                return False
            d["custody_transfers"][key] = {
                "state": "confirmed", "from_generation": from_generation,
                "to_generation": to_generation, "governing_owner": governing_owner,
                "confirmed_by": confirmed_by, "old_writer": old_writer,
                "new_writer": new_writer, "old_writer_evidence": old_writer_evidence,
                "changes_evidence": changes_evidence,
                "confirmation_evidence": confirmation_evidence,
                "old_writer_evidence_at": at,
                "prior_custody": old["custody"], "at": time.time()}
            old["custody"] = "retired"
            return True
        with self.lifecycle_lock():
            return self.transact(mutate)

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
            entry["controller"] = max(at, entry.get("controller") or at)
            # A controller heartbeat is not evidence of native activity.
        self.transact(mutate)

    def heartbeat(self, binding_id):
        return self.transact(
            lambda d: dict(d["heartbeats"].get(binding_id, {})), save=False)

    def record_activity(self, binding_id, at, fingerprint=None):
        """Legacy observation cannot replace stable native evidence."""
        return self.activity_state(binding_id).get("target_activity")

    @staticmethod
    def _supersede_activity(entry):
        fingerprint = entry.get("activity_fingerprint")
        if fingerprint:
            superseded = entry.setdefault("superseded_activity", [])
            if not any(item.get("fingerprint") == fingerprint for item in superseded):
                superseded.append({"fingerprint": fingerprint,
                                   "turn_id": entry.get("activity_turn"),
                                   "target_activity": entry.get("target_activity")})

    def activity_state(self, binding_id):
        def read(d):
            entry = d["heartbeats"].get(binding_id, {})
            superseded = entry.get("superseded_activity") or []
            return {"fingerprint": entry.get("activity_fingerprint"),
                    "turn_id": entry.get("activity_turn"),
                    "current_turn": entry.get("current_turn"),
                    "current_turn_at": entry.get("current_turn_at"),
                    "evidence_id": entry.get("activity_evidence_id"),
                    "target_activity": entry.get("target_activity"),
                    "superseded_fingerprints": [s.get("fingerprint") for s in superseded],
                    "superseded_turns": [s.get("turn_id") for s in superseded]}
        return self.transact(read, save=False)

    def observe_current_turn(self, binding_id, turn_id, native_at, visible_turns,
                             *, proven_new=False):
        """Advance a durable native-user frontier, including unterminated turns.

        Do not reclassify a previously seen earlier id as current. An unseen
        turn must follow the prior frontier in the same history, or have a
        strictly later native time. Position alone is not native identity.
        """
        def mutate(d):
            entry = d["heartbeats"].setdefault(binding_id, {})
            old = entry.get("current_turn") or entry.get("activity_turn")
            old_at = entry.get("current_turn_at")
            earlier = set(entry.get("earlier_turns") or [])
            if turn_id in earlier or any(s.get("turn_id") == turn_id
                    for s in entry.get("superseded_activity", [])
                    if s.get("turn_id") != old):
                return False
            if old and old != turn_id:
                if (native_at is not None and old_at is not None and native_at < old_at):
                    return False
                if not proven_new and old not in visible_turns[:-1] and not (
                        native_at is not None and old_at is not None and native_at > old_at):
                    return False
                earlier.add(old)
                self._supersede_activity(entry)
                for key in ("target_activity", "activity_fingerprint", "activity_turn",
                            "activity_evidence_id"):
                    entry.pop(key, None)
            earlier.update(visible_turns[:-1])
            entry["earlier_turns"] = sorted(earlier)
            if old != turn_id or "current_turn" not in entry:
                entry["current_turn"] = turn_id
                entry["current_turn_at"] = native_at
            return True
        return self.transact(mutate)

    def record_activity_evidence(self, binding_id, fingerprint, turn_id, at,
                                 evidence_id=None):
        """Native evidence time is immutable, even across status text edits."""
        def mutate(d):
            entry = d["heartbeats"].setdefault(binding_id, {})
            if (entry.get("current_turn") not in (None, turn_id)
                    or fingerprint == entry.get("activity_fingerprint")
                    or any(s.get("fingerprint") == fingerprint
                           for s in entry.get("superseded_activity", []))):
                return entry.get("target_activity")
            self._supersede_activity(entry)
            times = entry.setdefault("native_evidence_times", {})
            if evidence_id:
                # First observed native time, including unknown, wins.
                at_value = times.setdefault(evidence_id, at)
            else:
                at_value = at
            entry.update(activity_fingerprint=fingerprint, activity_turn=turn_id,
                         activity_evidence_id=evidence_id)
            if at_value is None:
                entry.pop("target_activity", None)
            else:
                entry["target_activity"] = at_value
            return at_value
        return self.transact(mutate)

    def clear_activity_for_new_turn(self, binding_id, turn_id):
        """Legacy caller cannot advance a frontier without native evidence."""
        return self.activity_state(binding_id).get("target_activity")

    # -- delivery journal ----------------------------------------------
    # Identity is binding generation + logical message_id + exact digest
    # (HB-1 section 5.1). The same logical ID under a changed digest is a
    # conflict recorded against the one existing entry, never a second
    # delivery.
    @staticmethod
    def journal_key(binding_id, generation, message_id, digest):
        return json.dumps([binding_id, generation, message_id, digest], separators=(",", ":"))

    @staticmethod
    def _unresolved_delivery_in(data, binding_id, generation):
        return any(j.get("binding_id") == binding_id
                   and j.get("generation", 1) == generation
                   and j.get("state", "pending") in ("pending", "unknown")
                   for j in data["journal"].values())

    def has_unresolved_delivery(self, binding_id, generation):
        return self.transact(lambda d: self._unresolved_delivery_in(
            d, binding_id, generation), save=False)

    def delivery_evidence(self, binding_id, generation, status, relay_version):
        def read(d):
            return next((e for e in reversed(list(d["journal"].values()))
                         if e.get("binding_id") == binding_id
                         and e.get("generation") == generation and e.get("state") == status
                         and e.get("relay_version") == relay_version and e.get("receipt")
                         and e.get("attempt_id")), None)
        return self.transact(read, save=False)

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
        # Exact generation-aware key only. Generation-less legacy entries
        # never satisfy a lookup for a specific generation.
        entry = self.journal_find(binding_id, generation, message_id)
        return entry if entry is not None and entry.get("generation") == generation \
            and entry.get("digest") == digest else None

    SETTLED_STATES = frozenset(
        {"accepted", "woken", "resumed", "queued", "read"})

    @staticmethod
    def _new_entry(binding_id, generation, message_id, digest, marker,
                   payload=""):
        return {"binding_id": binding_id, "generation": generation,
                "message_id": message_id, "digest": digest, "marker": marker,
                "payload": payload, "state": "pending", "at": time.time(),
                "observations": [], "conflicts": []}

    def journal_claim(self, binding_id, generation, message_id, digest,
                      marker, payload="", pre_count=None, pre_ids=None,
                      boundary_at=None, logical_payload=None, attempt_id=None,
                      relay_version=None):
        """Atomically admit one logical delivery, in one transaction.

        Returns ``{"outcome", "key", "entry"}`` where outcome is
        ``acquired`` (caller owns the sole right to send), ``settled``
        (existing receipt stands), ``pending`` (a prior claim may have
        been submitted; reconcile, never send), or ``conflict`` (same
        logical id, changed digest; recorded, never sent). Callers
        hold the lifecycle lock across claim+submit+settle, so two
        concurrent senders of one logical identity cannot both acquire.

        When ``pre_count`` is supplied, the pre-submission boundary
        (positional count, stable native ids, boundary time) is written
        in the SAME transaction as the claim itself: a crash after the
        claim therefore always leaves a durable boundary, and
        reconciliation can never default a missing boundary to zero.
        """
        def mutate(d):
            for key, entry in d["journal"].items():
                if (entry.get("binding_id") == binding_id
                        and entry.get("generation", 1) == generation
                        and entry.get("message_id") == message_id):
                    # The persisted exact payload, not the caller-supplied
                    # digest alone, decides identity: changed text under
                    # an unchanged digest is a conflict, never a reuse of
                    # the original receipt.
                    recorded_payload = entry.get("logical_payload", entry.get("payload")) or ""
                    candidate = logical_payload if logical_payload is not None else payload
                    payload_conflict = (
                        entry.get("digest") != digest
                        or (recorded_payload and recorded_payload != candidate)
                        or (not recorded_payload and entry.get("state") in self.SETTLED_STATES))
                    if payload_conflict:
                        entry.setdefault("conflicts", []).append({
                            "digest": digest, "marker": marker,
                            "payload": payload, "at": time.time(),
                            "reason": "same logical message_id, changed "
                                      "payload (digest or exact text)"})
                        entry.setdefault("observations", []).append(
                            {"digest": digest, "at": time.time(),
                             "conflict": True})
                        return {"outcome": "conflict", "key": key,
                                "entry": copy.deepcopy(entry)}
                    state = entry.get("state", "pending")
                    if state in self.SETTLED_STATES:
                        return {"outcome": "settled", "key": key,
                                "entry": copy.deepcopy(entry)}
                    if state in ("pending", "unknown"):
                        return {"outcome": "pending", "key": key,
                                "entry": copy.deepcopy(entry)}
                    # refused/unsupported: affirmative not-sent outcome.
                    # This caller alone re-claims the identity.
                    fresh = self._new_entry(binding_id, generation,
                                            message_id, digest, marker,
                                            payload)
                    fresh["conflicts"] = entry.get("conflicts", [])
                    if pre_count is not None:
                        fresh["pre_count"] = pre_count
                        fresh["pre_ids"] = sorted(pre_ids or [])
                        fresh["boundary_at"] = boundary_at
                    if attempt_id is not None:
                        fresh.update(attempt_id=attempt_id, logical_payload=logical_payload,
                                     relay_version=relay_version)
                    d["journal"][key] = fresh
                    return {"outcome": "acquired", "key": key,
                            "entry": copy.deepcopy(fresh)}
            key = self.journal_key(binding_id, generation, message_id, digest)
            entry = self._new_entry(binding_id, generation, message_id,
                                    digest, marker, payload)
            if pre_count is not None:
                entry["pre_count"] = pre_count
                entry["pre_ids"] = sorted(pre_ids or [])
                entry["boundary_at"] = boundary_at
            if attempt_id is not None:
                entry.update(attempt_id=attempt_id, logical_payload=logical_payload,
                             relay_version=relay_version)
            d["journal"][key] = entry
            return {"outcome": "acquired", "key": key,
                    "entry": copy.deepcopy(entry)}

        return self.transact(mutate)

    def journal_pending(self, binding_id, message_id, digest, marker,
                        generation=1, payload=""):
        """Legacy pending entry still uses exclusive logical admission."""
        claim = self.journal_claim(binding_id, generation, message_id, digest,
                                   marker, payload=payload)
        if claim["outcome"] == "conflict":
            raise ValueError("conflicting logical delivery identity")
        return claim["key"]

    def journal_entry_key(self, binding_id, generation, message_id, digest):
        def read(d):
            for key, entry in d["journal"].items():
                if (entry.get("binding_id") == binding_id and entry.get("generation") == generation
                        and entry.get("message_id") == message_id and entry.get("digest") == digest):
                    return key
            return None
        return self.transact(read, save=False)

    def journal_result(self, key, result: DeliveryResult):
        """Settle an entry monotonically.

        A settled receipt (accepted/woken/resumed/queued/read) is never
        overwritten by a later unknown/refused observation.
        """
        def mutate(d):
            entry = d["journal"].get(key)
            if entry is None:
                return None
            if any(getattr(result, k) != entry.get(k) for k in (
                    "binding_id", "message_id", "digest")):
                return copy.deepcopy(entry)
            if entry.get("state") in self.SETTLED_STATES:
                return copy.deepcopy(entry)
            if entry.get("attempt_id") and result.status.value not in self.SETTLED_STATES | {"unknown"}:
                # This relay has no affirmative non-submission evidence after
                # an attempted effect. A caller refusal cannot reopen it.
                return copy.deepcopy(entry)
            entry.update(state=result.status.value, receipt=result.receipt,
                         reason=result.reason, at=time.time())
            return copy.deepcopy(entry)

        return self.transact(mutate)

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
        """Do not erase a possibly submitted or settled operation."""
        def mutate(d):
            entry = d["journal"].get(key)
            if entry and entry.get("state") in ("refused", "unsupported"):
                d["journal"].pop(key)
        self.transact(mutate)

    def journal_attach_boundary(self, key, boundary, pre_ids, boundary_at=None):
        """A legacy claim cannot acquire retroactive submission evidence."""
        return self.transact(lambda d: d["journal"].get(key), save=False)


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

    def ensure(self, binding_id: str) -> dict:
        """Persist the authoritative budget entry, including a zero cap.

        The first entry recorded for a binding wins forever; a later
        budget object never replaces it. Persisting zero matters: a
        zero-cap invocation must not leave the budget unrecorded for a
        later larger cap to establish instead.
        """
        def mutate(d):
            return copy.deepcopy(self._entry_in(d, binding_id))

        return self.store.transact(mutate)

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
            blocked = kind == "crash" and entry["consumed"] >= cap
            if kind == "crash" and not blocked:
                entry["consumed"] += 1
            entry["events"].append({"kind": kind, "at": at, "blocked": blocked,
                                    "consumed": entry["consumed"]})
            return {"cap": cap, "consumed": entry["consumed"], "blocked": blocked}

        result = self.store.transact(mutate)
        cap, consumed = result["cap"], result["consumed"]
        if result["blocked"]:
            return Observation(
                LivenessStatus.BLOCKED, binding_id=binding_id,
                reason=(f"restart cap exhausted: {consumed} automatic restarts "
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
