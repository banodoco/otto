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
import uuid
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
    relay_authority: dict = field(default_factory=dict)  # verified controller/relay namespace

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

    def schedule(self, binding: Binding, slot: dict, installed=None):
        """Generate and diagnose a declared cadence; native installation is separate."""
        from .schedule import schedule_result
        return schedule_result(binding, slot, installed)

    def artifacts(self, binding: Binding, destination: str = "") -> ArtifactResult:
        return ArtifactResult(
            "unsupported", binding_id=binding.binding_id,
            reason="artifact retrieval is not an evidenced capability of this adapter",
            next_mover="the host that produced the artifacts, by exact provider identity")


def _empty_store():
    return {"bindings": {}, "restart": {}, "journal": {}, "heartbeats": {},
            "custody_transfers": {}, "retired_bindings": {}, "writer_retirements": {},
            "relay_claims": {}, "schedule_installations": {}, "schedule_dispositions": {},
            "schedule_disposition_history": {}, "schedule_task_conflicts": {},
            "schedule_absences": {}, "schedule_observation_history": {},
            "schedule_temporal_conflicts": {}, "schedule_provisional_assignments": {},
            "schedule_settlement_history": {}, "schedule_assignments": {}}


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

    # -- controller-wide relay authority -------------------------------
    @staticmethod
    def _authority_dir():
        # Fixed, private, per local controller account; deliberately not
        # derived from --state-dir, the workspace, or the relay URL. All
        # independent Otto controllers for this account share this registry.
        import pwd
        return Path(pwd.getpwuid(os.getuid()).pw_dir) / ".otto" / "relay-authority-v1"

    @classmethod
    def _authority_store(cls):
        root = cls._authority_dir()
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        stat = root.stat()
        if root.is_symlink() or stat.st_uid != os.getuid() or stat.st_mode & 0o077:
            raise PermissionError("relay authority registry must be private and controller-owned")
        return cls(root)

    def relay_authority(self):
        return self.transact(lambda d: d.get("relay_authority"), save=False)

    def claim_relay_authority(self, descriptor):
        """Reserve one native namespace to ONE durable local custody store.

        The private controller registry is the authority across independent
        state directories and processes. A copied store is not its owner;
        neither a new endpoint nor a different instance can repin it. Do not
        recover a lost registry by silently claiming an existing binding.
        """
        if not isinstance(descriptor, dict) or set(descriptor) != {"endpoint", "instance", "transport"} \
                or any(not isinstance(v, str) or not v for v in descriptor.values()):
            return None
        with self.lifecycle_lock():
            existing_authority = self.relay_authority()
            if existing_authority:
                return (existing_authority if existing_authority.get("relay") == descriptor
                        and self.checks_relay_authority(existing_authority, descriptor["endpoint"]) else None)
            registry = self._authority_store()
            if self.path.resolve() == registry.path.resolve():
                return None
            def prepare(d):
                existing = d.get("relay_authority")
                if existing and existing.get("relay") != descriptor:
                    return None
                if not existing and any(self._verified(b) or self._unresolved(b)
                                        or b.get("relay_authority")
                                        or b.get("custody") == "retired"
                                        for b in d["bindings"].values()):
                    # No auto-upgrade of custody whose native namespace was
                    # never evidenced. Only an unverified preparation may bind.
                    return None
                return {"store_id": d.setdefault("store_id", uuid.uuid4().hex),
                        "existing": existing}
            prepared = self.transact(prepare)
            if prepared is None:
                return None
            store_id, existing = prepared["store_id"], prepared["existing"]
            path = str(self.path.resolve())
            def reserve(d):
                if existing and not d.get("controller_id"):
                    return None
                controller = d.setdefault("controller_id", uuid.uuid4().hex)
                candidate = {"controller_id": controller, "store_id": store_id,
                             "store_path": path, "relay": copy.deepcopy(descriptor)}
                if existing and existing != candidate:
                    return None
                claims = d["relay_claims"]
                if store_id in claims and claims[store_id] != candidate:
                    return None
                for claim in claims.values():
                    relay = claim["relay"]
                    # Also reserve the configured endpoint and actual transport
                    # across instance changes; aliases cannot fork custody.
                    if (relay["instance"] == descriptor["instance"]
                            or relay["endpoint"] == descriptor["endpoint"]
                            or relay["transport"] == descriptor["transport"]
                            or claim["store_path"] == path):
                        return candidate if claim == candidate else None
                if existing:
                    return None  # a missing authority record is not consent
                claims[store_id] = candidate
                return candidate
            authority = registry.transact(reserve)
            if authority is not None:
                self.transact(lambda d: d.update(relay_authority=authority))
            return authority

    def checks_relay_authority(self, authority, endpoint):
        if not authority or authority.get("relay", {}).get("endpoint") != endpoint:
            return False
        if authority.get("store_path") != str(self.path.resolve()):
            return False
        if self.relay_authority() != authority:
            return False
        registry = self._authority_store()
        return registry.transact(lambda d: (
            d.get("controller_id") == authority.get("controller_id")
            and d["relay_claims"].get(authority.get("store_id")) == authority), save=False)

    # -- bindings ------------------------------------------------------
    _CUSTODY_KEYS = frozenset({"creation_intent", "stop_unconfirmed",
                               "stop_confirmed", "custody_verified",
                               "custody_transfer_confirmation", "custody_transfer", "tab_closed",
                               "writer_retirement"})

    @staticmethod
    def _identity(record):
        return tuple(record.get(k) for k in (
            "adapter_id", "run", "actor", "session", "governing_owner",
            "generation", "native_id", "native_url", "owned", "custody", "relay_authority"))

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
            retirement = data["writer_retirements"].get(
                cls._transfer_key(bid, other.get("generation", 1)))
            if (other.get("custody") == "retired" and transfer is None and retirement
                    and cls._retired_schedule_releasable_in(data, other)):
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

    @classmethod
    def _assignment_owner_in(cls, data, binding):
        """A different binding id cannot replace an unreleased assigned writer."""
        run, actor, session = (binding.get(k) for k in ("run", "actor", "session"))
        if not run or not (actor or session):
            return None
        for bid, other in data["bindings"].items():
            if bid == binding["binding_id"] or other.get("run") != run:
                continue
            key = cls._transfer_key(bid, other.get("generation", 1))
            if (other.get("custody") == "retired" and key in data["writer_retirements"]
                    and cls._retired_schedule_releasable_in(data, other)):
                # A rebound task reserves the nominated successor assignment,
                # not an arbitrary new binding id for the same role/session.
                continue
            disposition = data["schedule_dispositions"].get(key)
            nominee = data["schedule_provisional_assignments"].get(
                cls._transfer_key(bid, other.get("generation", 1) + 1), {})
            rebound_session = (nominee.get("session")
                or ((disposition or {}).get("successor") or {}).get("session"))
            if ((actor and actor == other.get("actor"))
                    or (session and session in (other.get("session"), rebound_session))):
                return bid
        for key, other in data["retired_bindings"].items():
            if (other.get("binding_id") != binding["binding_id"] and other.get("run") == run
                    and ((actor and actor == other.get("actor")) or (session and session == other.get("session")))
                    and not cls._schedule_accounted_in(data, key=key)):
                return other["binding_id"]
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
                        "native_id", "native_url", "owned", "relay_authority")))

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
            if (self._assignment_owner_in(d, payload)
                    or self._native_owner_in(d, binding.binding_id,
                                             binding.native_id, binding.native_url)):
                return False
            transfer = False
            if old is not None:
                if (payload["generation"] != old["generation"] + 1
                        or old.get("custody") != "retired" or self._unresolved(old)):
                    return False
                if (self._unresolved_delivery_in(d, binding.binding_id, old["generation"])
                        or not self._schedule_lineage_accounted_in(d, old)
                        or not self._schedule_accounted_in(d, key=self._transfer_key(
                            binding.binding_id, old["generation"]), successor=payload)
                        or not self._provisional_schedule_ready_in(d, old, payload)):
                    return False
                receipt = d["custody_transfers"].get(self._transfer_key(
                    binding.binding_id, old["generation"]))
                if receipt is not None:
                    transfer = self._recorded_transfer_confirmed(d, old, payload)
                    if not transfer:
                        return False
                elif not d["writer_retirements"].get(self._transfer_key(
                        binding.binding_id, old["generation"])):
                    return False
            if transfer:
                # Keep the actual native custody receipt, not caller flags.
                payload["watermark"] = copy.deepcopy(old["watermark"])
            elif (binding.owned or binding.custody not in ("", "adopted")
                    or binding.relay_authority
                    or self._CUSTODY_KEYS.intersection(binding.watermark or {})):
                return False
            if old is not None and not self._remember_schedule_assignment_in(d, old):
                return False
            if not self._remember_schedule_assignment_in(d, payload, inception=time.time()):
                return False
            if old is not None:
                d["retired_bindings"][self._transfer_key(
                    binding.binding_id, old["generation"])] = copy.deepcopy(old)
                d["heartbeats"].pop(binding.binding_id, None)
            d["bindings"][binding.binding_id] = payload
            return True
        with self.lifecycle_lock():
            authority = self.relay_authority()
            if authority and not self.checks_relay_authority(authority, authority["relay"]["endpoint"]):
                return False
            return self.transact(mutate)

    @classmethod
    def _first_custody_ready_in(cls, data, payload):
        """Recheck writer and scheduler lineage at the first native custody effect.

        Registration is not a permanent entitlement. A historical discovery
        between registration and start must be accounted for before creating or
        adopting a native target. Existing verified custody is not revoked by
        this admission gate; pending browser effects retain their uncertainty.
        """
        binding_id, generation = payload["binding_id"], payload["generation"]
        if (cls._assignment_owner_in(data, payload)
                or cls._native_owner_in(data, binding_id, payload.get("native_id"), payload.get("native_url"))
                or not cls._schedule_lineage_accounted_in(data, payload)):
            return False
        key = cls._transfer_key(binding_id, generation)
        predecessor_key = cls._transfer_key(binding_id, generation - 1)
        predecessor = data["retired_bindings"].get(predecessor_key)
        if predecessor is not None:
            transfer = data["custody_transfers"].get(predecessor_key)
            retirement = data["writer_retirements"].get(predecessor_key)
            if (predecessor.get("custody") != "retired" or cls._unresolved(predecessor)
                    or cls._unresolved_delivery_in(data, binding_id, generation - 1)):
                return False
            if transfer is not None:
                if not cls._recorded_transfer_confirmed(data, predecessor, payload):
                    return False
            elif not (retirement and retirement.get("writer") == predecessor.get("session")
                    and retirement.get("governing_owner") == predecessor.get("governing_owner")
                    and retirement.get("confirmed_by") == predecessor.get("governing_owner")
                    and retirement.get("relay_authority") == predecessor.get("relay_authority")):
                return False
            if (not cls._schedule_accounted_in(data, key=predecessor_key, successor=payload)
                    or not cls._provisional_schedule_ready_in(data, predecessor, payload)):
                return False
        elif not cls._conflicting_tasks_accounted_in(data, key):
            return False
        # First custody for a prepared assignment must not turn independent
        # unresolved scheduler evidence into native writer authority. H11
        # evidence discovered after a native creation intent remains recorded.
        if predecessor is None and key in data["schedule_installations"]:
            if not cls._schedule_accounted_in(data, key=key):
                return False
        return True

    def first_custody_ready(self, binding):
        """Read the same gate used by the CAS; caller holds lifecycle_lock."""
        payload = binding.to_dict()
        return self.transact(lambda d: self._first_custody_ready_in(d, payload), save=False)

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
                            "adapter_id", "run", "actor", "session", "governing_owner", "native_id",
                            "relay_authority"))):
                    return False
            if not binding.relay_authority or binding.relay_authority != d.get("relay_authority"):
                return False
            if binding.custody != "retired" and (self._assignment_owner_in(d, payload)
                    or self._native_owner_in(d, binding.binding_id, binding.native_id, binding.native_url)):
                return False
            if (not old or not self._verified(old)) and not self._first_custody_ready_in(d, payload):
                return False
            if not self._remember_schedule_assignment_in(d, payload,
                    inception=time.time() if old is None else old.get("created_at")):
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
                    or self._unresolved(old) or (old.get("watermark") or {}).get("tab_closed")
                    or not old.get("relay_authority")
                    or old.get("relay_authority") != d.get("relay_authority")
                    or at < old.get("created_at", 0)):
                return False
            if self._unresolved_delivery_in(d, binding_id, from_generation):
                return False
            key = self._transfer_key(binding_id, from_generation)
            if key in d["custody_transfers"]:
                return False
            if not self._nominate_schedule_assignment(d, old, to_generation, new_writer, inception=at):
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
            authority = self.relay_authority()
            if not authority or not self.checks_relay_authority(authority, authority["relay"]["endpoint"]):
                return False
            return self.transact(mutate)

    def record_writer_retirement(self, binding_id, generation, governing_owner,
                                 confirmed_by, writer, *, retirement_evidence,
                                 changes_evidence, confirmation_evidence):
        """Trusted administrative confirmation of actual writer retirement.

        Native tab closure is NOT this evidence. The governing controller must
        establish that the assigned writer can no longer act and its changes
        are accounted for. The receipt is bound to the exact old generation
        and namespace, not to a caller-supplied lifecycle flag.
        """
        if (not governing_owner or confirmed_by != governing_owner or not writer
                or not all(isinstance(v, str) and v.strip() for v in
                           (retirement_evidence, changes_evidence, confirmation_evidence))):
            return False
        def mutate(d):
            old = d["bindings"].get(binding_id)
            if (not old or old.get("generation") != generation
                    or old.get("governing_owner") != governing_owner
                    or old.get("session") != writer or not self._verified(old)
                    or self._unresolved(old) or not old.get("relay_authority")
                    or old.get("relay_authority") != d.get("relay_authority")
                    or self._unresolved_delivery_in(d, binding_id, generation)):
                return False
            key = self._transfer_key(binding_id, generation)
            if key in d["writer_retirements"] or key in d["custody_transfers"]:
                return False
            d["writer_retirements"][key] = {
                "binding_id": binding_id, "generation": generation,
                "governing_owner": governing_owner, "confirmed_by": confirmed_by,
                "writer": writer, "relay_authority": copy.deepcopy(old["relay_authority"]),
                "retirement_evidence": retirement_evidence, "changes_evidence": changes_evidence,
                "confirmation_evidence": confirmation_evidence, "at": time.time()}
            old["custody"] = "retired"
            return True
        with self.lifecycle_lock():
            authority = self.relay_authority()
            if not authority or not self.checks_relay_authority(authority, authority["relay"]["endpoint"]):
                return False
            return self.transact(mutate)

    def writer_retirement(self, binding_id, generation):
        return self.transact(lambda d: d["writer_retirements"].get(
            self._transfer_key(binding_id, generation)), save=False)

    # -- schedule accounting: retain evidence, authorize separately, carry --------
    @classmethod
    def _legacy_schedule_inception_in(cls, data, assignment):
        """Recover a pre-ledger nominee's boundary from exact trusted receipts.

        Older provisional rows copied their predecessor's browser creation
        time. Do not mistake that for the successor's actual inception.
        """
        from .schedule import readback_time
        identity = cls._schedule_identity(assignment)
        key = cls._transfer_key(identity["binding_id"], identity["generation"] - 1)
        authority, owner = assignment.get("relay_authority"), assignment.get("governing_owner")
        if not authority or authority != data.get("relay_authority") or not owner:
            return None
        times = []
        receipts = (list(data["schedule_settlement_history"].get(key, []))
                    + list(data["schedule_disposition_history"].get(key, [])))
        current = data["schedule_dispositions"].get(key)
        if current:
            receipts.append(current)
        for receipt in receipts:
            readback = receipt.get("successor_readback") or {}
            at = readback_time(receipt)
            if (receipt.get("state") == "rebound" and receipt.get("successor") == identity
                    and receipt.get("relay_authority") == authority
                    and receipt.get("governing_owner") == receipt.get("confirmed_by") == owner
                    and at is not None and readback_time(readback) == at
                    and all(readback.get(k) == v for k, v in identity.items())
                    and readback.get("native_id") == (receipt.get("previous") or {}).get("native_id")):
                times.append(at)
        transfer = data["custody_transfers"].get(key) or {}
        at = readback_time({"observed_at": transfer.get("old_writer_evidence_at")})
        if (transfer.get("state") == "confirmed" and transfer.get("to_generation") == identity["generation"]
                and transfer.get("new_writer") == identity["session"]
                and transfer.get("governing_owner") == transfer.get("confirmed_by") == owner
                and at is not None):
            times.append(at)
        return min(times) if times else None

    @classmethod
    def _remember_schedule_assignment_in(cls, data, binding, *, inception=None):
        """Keep exact scheduler assignment identity/inception independent of browser custody.

        Namespace is the already claimed durable controller/relay authority;
        registration never confers native custody. An incomplete legacy
        preparation is not an exact scheduler assignment.
        """
        identity = cls._schedule_identity(binding)
        authority = binding.get("relay_authority") or data.get("relay_authority")
        if not authority or not all(isinstance(identity[k], str) and identity[k]
                                    for k in ("binding_id", "run", "role", "session")):
            return True
        if authority != data.get("relay_authority"):
            return False
        key = cls._transfer_key(identity["binding_id"], identity["generation"])
        existing = data["schedule_assignments"].get(key)
        # Migrate an existing durable nomination before consulting browser
        # construction time, which can be later than scheduler assignment.
        if existing is None:
            provisional = data["schedule_provisional_assignments"].get(key)
            if provisional is not None:
                existing = cls._schedule_assignment_in(data, key)
                if existing is None:
                    return False
        if existing is not None:
            if (cls._schedule_identity(existing) != identity
                    or existing.get("relay_authority") != authority
                    or (existing.get("governing_owner") and
                        existing.get("governing_owner") != binding.get("governing_owner"))):
                return False
            # Only the existing prepared assignment's missing owner may be
            # filled; never replace a recorded governing owner or inception.
            durable = {**copy.deepcopy(existing), "governing_owner": binding.get("governing_owner")}
            data["schedule_assignments"][key] = durable
            return True
        candidate = {"binding_id": identity["binding_id"], "generation": identity["generation"],
                     "run": identity["run"], "actor": identity["role"], "session": identity["session"],
                     "governing_owner": binding.get("governing_owner"), "relay_authority": copy.deepcopy(authority),
                     "created_at": binding.get("created_at", 0) if inception is None else inception,
                     "custody": "scheduler-assignment"}
        data["schedule_assignments"][key] = candidate
        return True

    @classmethod
    def _schedule_assignment_in(cls, data, key):
        """Resolve an exact current, archived or nominated assignment, never a writer grant."""
        binding_id, generation = json.loads(key)
        assignment = data["schedule_assignments"].get(key)
        if assignment is not None:
            return assignment
        current = data["bindings"].get(binding_id)
        provisional = data["schedule_provisional_assignments"].get(key)
        if provisional is not None:
            inception = cls._legacy_schedule_inception_in(data, provisional)
            provisional = ({**provisional, "created_at": inception} if inception is not None else None)
        if current and current.get("generation") == generation:
            if (provisional and cls._schedule_identity(current) == cls._schedule_identity(provisional)
                    and provisional.get("governing_owner") == current.get("governing_owner")
                    and provisional.get("relay_authority") == data.get("relay_authority")):
                return provisional
            if current.get("relay_authority"):
                return current
            # A prepared binding in a pinned store has scheduler identity
            # even before its browser tab acquires relay custody. Do not infer
            # a namespace for legacy verified/uncertain browser custody.
            if cls._verified(current) or cls._unresolved(current) or current.get("custody") == "retired":
                return current
            return {**current, "relay_authority": data.get("relay_authority")}
        archived = data["retired_bindings"].get(key)
        if archived is not None:
            if (provisional and cls._schedule_identity(archived) == cls._schedule_identity(provisional)
                    and provisional.get("governing_owner") == archived.get("governing_owner")
                    and provisional.get("relay_authority") == archived.get("relay_authority")):
                return provisional
            return archived
        if provisional is not None:
            return provisional
        # Read legacy rebind/transfer nominations without manufacturing custody.
        previous_key = cls._transfer_key(binding_id, generation - 1)
        previous = (current if current and current.get("generation") == generation - 1
                    else data["retired_bindings"].get(previous_key))
        receipt = data["schedule_dispositions"].get(previous_key) or {}
        transfer = data["custody_transfers"].get(previous_key) or {}
        target = receipt.get("successor") or {}
        session = transfer.get("new_writer") or target.get("session")
        if previous and session and (transfer.get("to_generation") == generation
                or target.get("generation") == generation):
            candidate = {**previous, "generation": generation, "session": session, "custody": "provisional"}
            inception = cls._legacy_schedule_inception_in(data, candidate)
            if inception is not None:
                return {**candidate, "created_at": inception}
        return None

    @staticmethod
    def _schedule_identity(binding):
        return {"binding_id": binding.get("binding_id"), "generation": binding.get("generation"),
                "run": binding.get("run"), "role": binding.get("actor"), "session": binding.get("session")}

    @classmethod
    def _nominate_schedule_assignment(cls, data, old, generation, session, *, save=True, inception=None):
        key = cls._transfer_key(old["binding_id"], generation)
        candidate = {**old, "generation": generation, "session": session, "custody": "provisional",
                     "created_at": old.get("created_at", 0) if inception is None else inception}
        existing = cls._schedule_assignment_in(data, key)
        if existing and (cls._schedule_identity(existing) != cls._schedule_identity(candidate)
                or existing.get("relay_authority") != candidate.get("relay_authority")
                or existing.get("governing_owner") != candidate.get("governing_owner")):
            return False
        if save:
            if not cls._remember_schedule_assignment_in(data, existing or candidate,
                                                         inception=(existing or candidate)["created_at"]):
                return False
            data["schedule_provisional_assignments"].setdefault(key, copy.deepcopy(existing or candidate))
        return True

    @classmethod
    def _schedule_assignment_valid(cls, data, key, identity):
        binding = cls._schedule_assignment_in(data, key)
        return (binding if binding and binding.get("relay_authority")
                and binding["relay_authority"] == data.get("relay_authority")
                and cls._schedule_identity(binding) == identity else None)

    @staticmethod
    def _retain_temporal_in(data, key, observed):
        entries = data["schedule_temporal_conflicts"].setdefault(key, {}).setdefault(observed["native_id"], [])
        if observed not in entries:
            entries.append(copy.deepcopy(observed))

    @staticmethod
    def _temporal_settled_in(data, key, native_id, receipt):
        from .schedule import readback_time
        entries = data["schedule_temporal_conflicts"].get(key, {}).get(native_id, [])
        at = readback_time(receipt)
        return not entries or (at is not None and all(at > readback_time(e) for e in entries))

    @staticmethod
    def _settlement_effect(receipt):
        """Material exact-task settlement, independent of receipt provenance/time."""
        native = receipt.get("successor_readback") or {}
        return (receipt.get("state"), receipt.get("successor"),
                {k: v for k, v in native.items() if k not in ("observed_at", "evidence", "relay_authority")})

    @classmethod
    def _settlement_current_in(cls, data, key, native_id, receipt):
        """Later incompatible trusted facts invalidate earlier settlement authority."""
        from .schedule import readback_time
        at = readback_time(receipt)
        if at is None:
            return False
        effect = cls._settlement_effect(receipt)
        return not any((other.get("previous") or {}).get("native_id") == native_id
                       and readback_time(other) >= at and cls._settlement_effect(other) != effect
                       for other in data["schedule_settlement_history"].get(key, []))

    @classmethod
    def _schedule_disposition_in(cls, data, key):
        """A historical receipt settles only its exact old task and observation frontier.

        Rebind authorization of the carried reservation is checked separately at activation.
        A later successor disposition does not erase the old historical receipt.
        """
        from .schedule import readback_time
        installation = data["schedule_installations"].get(key)
        receipt = data["schedule_dispositions"].get(key)
        if not installation or not receipt or receipt.get("previous") != installation:
            return None
        before, after = readback_time(installation), readback_time(receipt)
        if (before is None or after is None or after <= before
                or not cls._temporal_settled_in(data, key, installation["native_id"], receipt)
                or not cls._settlement_current_in(data, key, installation["native_id"], receipt)):
            return None
        if receipt.get("state") == "released" and receipt.get("disabled") is True:
            return receipt
        if receipt.get("state") == "rebound":
            target, evidence = receipt.get("successor") or {}, receipt.get("successor_readback") or {}
            if (evidence.get("native_id") == installation["native_id"]
                    and readback_time(evidence) == after
                    and all(evidence.get(k) == v for k, v in target.items())):
                return receipt
        return None

    @staticmethod
    def _conflicting_task_released(entry):
        from .schedule import readback_time
        observation = entry.get("observation")
        receipts = entry.get("releases") or []
        receipt = receipts[-1] if receipts else None
        if (not receipt or receipt.get("state") != "released"
                or receipt.get("previous") != observation or receipt.get("disabled") is not True):
            return False
        before, after = readback_time(observation), readback_time(receipt)
        return before is not None and after is not None and after > before

    @classmethod
    def _conflict_released_in(cls, data, key, native_id, entry):
        return (cls._conflicting_task_released(entry) and cls._temporal_settled_in(
            data, key, native_id, entry["releases"][-1]) and cls._settlement_current_in(
                data, key, native_id, entry["releases"][-1]))

    @classmethod
    def _conflicting_tasks_accounted_in(cls, data, key):
        return all(cls._conflict_released_in(data, key, native_id, entry) for native_id, entry in
                   data["schedule_task_conflicts"].get(key, {}).items())

    @classmethod
    def _schedule_accounted_in(cls, data, *, key, successor=None, new_writer=None):
        if not cls._conflicting_tasks_accounted_in(data, key):
            return False
        if key not in data["schedule_installations"]:
            # An empty ledger is UNKNOWN. A conflict-only ledger with every
            # task explicitly disabled is positive accounting, not ownership.
            return (key not in data["schedule_dispositions"] and bool(
                data["schedule_absences"].get(key) or data["schedule_task_conflicts"].get(key)))
        receipt = cls._schedule_disposition_in(data, key)
        if receipt is None:
            return False
        if receipt["state"] == "rebound":
            target = receipt["successor"]
            if new_writer is not None and target["session"] != new_writer:
                return False
            if successor is not None:
                return (target == cls._schedule_identity(successor)
                        and successor.get("governing_owner") == receipt["governing_owner"])
        return True

    @classmethod
    def _schedule_lineage_accounted_in(cls, data, binding):
        """Every known earlier assignment counts, including conflict-only generations."""
        binding_id, generation = binding["binding_id"], binding["generation"]
        keys = set(data["retired_bindings"]) | set(data["schedule_installations"]) | set(data["schedule_task_conflicts"])
        return all(cls._schedule_accounted_in(data, key=k) for k in keys
                   if json.loads(k)[0] == binding_id and json.loads(k)[1] < generation)

    @classmethod
    def _retired_schedule_releasable_in(cls, data, binding):
        key = cls._transfer_key(binding["binding_id"], binding["generation"])
        next_key = cls._transfer_key(binding["binding_id"], binding["generation"] + 1)
        # A nominated successor is not an alias invitation, even if its
        # scheduler evidence was subsequently contradicted or disabled.
        return (cls._schedule_lineage_accounted_in(data, binding)
                and cls._schedule_accounted_in(data, key=key)
                and next_key not in data["schedule_provisional_assignments"]
                and (data["schedule_dispositions"].get(key) or {}).get("state") != "rebound")

    @classmethod
    def _schedule_native_available(cls, data, key, observed, *, incoming=None):
        """Authorization only: no foreign live reservation or later/equal disposition."""
        from .schedule import readback_time
        for other_key, existing in data["schedule_installations"].items():
            if other_key == key or existing.get("native_id") != observed.get("native_id"):
                continue
            disposition = cls._schedule_disposition_in(data, other_key)
            if other_key == incoming and disposition and disposition.get("state") == "rebound":
                if readback_time(observed) >= readback_time(disposition):
                    continue
            if disposition is None or readback_time(observed) <= readback_time(disposition):
                return False
        return cls._conflicting_task_available(data, key, observed)

    @classmethod
    def _conflicting_task_available(cls, data, key, observed):
        from .schedule import readback_time
        for other_key, tasks in data["schedule_task_conflicts"].items():
            if other_key == key:
                continue
            native_id = observed.get("native_id")
            entry = tasks.get(native_id)
            if entry is not None and (not cls._conflict_released_in(data, other_key, native_id, entry)
                    or readback_time(observed) <= readback_time(entry["releases"][-1])):
                return False
        return True

    @classmethod
    def _provisional_schedule_ready_in(cls, data, old, successor):
        """Revalidate the nominated carry at activation; no writer is activated here."""
        from .schedule import SchedulePlan, diagnose_schedule
        old_key = cls._transfer_key(old["binding_id"], old["generation"])
        key = cls._transfer_key(successor["binding_id"], successor["generation"])
        nominated = cls._schedule_assignment_in(data, key)
        if nominated and (cls._schedule_identity(nominated) != cls._schedule_identity(successor)
                or nominated.get("governing_owner") != successor.get("governing_owner")):
            return False
        if not cls._conflicting_tasks_accounted_in(data, key):
            return False
        incoming = cls._schedule_disposition_in(data, old_key)
        readback = data["schedule_installations"].get(key)
        if readback is None:
            # A promised carry requires its own durable evidence, not merely
            # the old rebind receipt. A non-carried successor need not already
            # own a scheduler task; predecessor coverage is checked separately.
            return not (incoming and incoming.get("state") == "rebound")
        settled = cls._schedule_disposition_in(data, key)
        if settled and settled["state"] == "released":
            return True  # independently verified alternative settlement of the carry
        if (not incoming or incoming.get("state") != "rebound"
                or incoming.get("successor") != cls._schedule_identity(successor)
                or not cls._temporal_settled_in(data, key, readback["native_id"], None)
                or not cls._schedule_native_available(data, key, readback, incoming=old_key)):
            return False
        expected = incoming.get("successor_readback") or {}
        if expected.get("native_id") != readback.get("native_id"):
            return False
        try:
            plan = SchedulePlan(**{name: expected[name] for name in SchedulePlan.__dataclass_fields__})
            return diagnose_schedule(plan, readback)["status"] == "match"
        except (KeyError, TypeError, ValueError):
            return False

    @classmethod
    def _retain_schedule_observation_in(cls, data, key, binding, observed, classification):
        """Audit all exact verified observations; frontier decisions never erase history."""
        entries = data["schedule_observation_history"].setdefault(key, [])
        if not any(item["observation"] == observed for item in entries):
            entries.append({"observation": copy.deepcopy(observed), "classification": classification,
                            "relay_authority": copy.deepcopy(binding["relay_authority"])})

    @classmethod
    def _advance_task_in(cls, data, key, observed, previous, receipt):
        """Advance only monotonic evidence. Equal-time contradictions stay unresolved."""
        from .schedule import readback_time
        at, before, disposed = readback_time(observed), readback_time(previous), readback_time(receipt)
        if previous == observed:
            return "replay" if disposed is None or at > disposed else "stale"
        if disposed is not None and at < disposed or before is not None and at < before:
            return "stale"
        if at == disposed or at == before:
            cls._retain_temporal_in(data, key, observed)
            return "ambiguous"
        return "advance"

    @classmethod
    def _record_conflicting_task_in(cls, data, key, observed):
        tasks = data["schedule_task_conflicts"].setdefault(key, {})
        entry = tasks.get(observed["native_id"])
        if entry is None:
            tasks[observed["native_id"]] = {"observation": copy.deepcopy(observed), "releases": []}
            return True
        releases = entry["releases"]
        action = cls._advance_task_in(data, key, observed, entry["observation"], releases[-1] if releases else None)
        if action == "advance":
            entry["observation"] = copy.deepcopy(observed)
        return action in ("advance", "replay")

    def _schedule_transaction(self, mutate):
        with self.lifecycle_lock():
            authority = self.relay_authority()
            if not authority or not self.checks_relay_authority(authority, authority["relay"]["endpoint"]):
                return False
            return self.transact(mutate)

    def record_schedule_absence(self, binding_id, generation, governing_owner, confirmed_by,
                                writer, *, observed_at, evidence, absent):
        """Trusted exact-assignment inventory: positively verified no installed scheduler task.

        A blanket absence never substitutes for exact known-task disable/rebind receipts.
        """
        from .schedule import readback_time
        if (absent is not True or not governing_owner or confirmed_by != governing_owner or not writer
                or not isinstance(evidence, str) or not evidence.strip()
                or readback_time({"observed_at": observed_at}) is None or type(generation) is not int):
            return False
        def mutate(d):
            key = self._transfer_key(binding_id, generation)
            binding = self._schedule_assignment_in(d, key)
            if (not binding or binding.get("relay_authority") != d.get("relay_authority")
                    or not binding.get("relay_authority") or binding.get("session") != writer
                    or binding.get("governing_owner") != governing_owner
                    or observed_at < binding.get("created_at", 0)):
                return False
            if not self._remember_schedule_assignment_in(d, binding):
                return False
            receipt = {"state": "absent", **self._schedule_identity(binding), "governing_owner": governing_owner,
                       "confirmed_by": confirmed_by, "observed_at": observed_at, "evidence": evidence,
                       "relay_authority": copy.deepcopy(binding["relay_authority"])}
            receipts = d["schedule_absences"].setdefault(key, [])
            if receipt in receipts:
                return True
            receipts.append(receipt)
            return True
        return self._schedule_transaction(mutate)

    def schedule_accounted(self, binding_id, generation):
        """Read-only per-generation positive scheduler accounting (not writer authority)."""
        return self.transact(lambda d: self._schedule_accounted_in(
            d, key=self._transfer_key(binding_id, generation)), save=False)

    @classmethod
    def _record_schedule_observation_in(cls, d, plan, observed):
        from .schedule import diagnose_schedule, installation_observation_error
        if installation_observation_error(plan, observed) is not None:
            return False
        key = cls._transfer_key(plan.binding_id, plan.generation)
        binding = cls._schedule_assignment_valid(d, key, plan.identity())
        if (not binding or observed["observed_at"] < binding.get("created_at", 0)
                or observed.get("relay_authority", binding["relay_authority"]) != binding["relay_authority"]):
            return False
        if not cls._remember_schedule_assignment_in(d, binding):
            return False
        old = d["schedule_installations"].get(key)
        current = d["bindings"].get(plan.binding_id)
        provisional = (not current or current.get("generation", 0) < plan.generation
            or (current.get("generation") == plan.generation and not current.get("relay_authority")))
        conflict = ((old and old.get("native_id") != observed["native_id"])
            or observed["native_id"] in d["schedule_task_conflicts"].get(key, {})
            or (old is None and (provisional or not cls._schedule_native_available(d, key, observed))))
        classification = "conflict" if conflict else diagnose_schedule(plan, observed)["status"]
        if old:
            cls._retain_schedule_observation_in(d, key, binding, old, "primary")
        existing_conflict = d["schedule_task_conflicts"].get(key, {}).get(observed["native_id"])
        if existing_conflict:
            cls._retain_schedule_observation_in(d, key, binding, existing_conflict["observation"], "conflict")
        cls._retain_schedule_observation_in(d, key, binding, observed, classification)
        if conflict:
            return cls._record_conflicting_task_in(d, key, observed)
        action = cls._advance_task_in(d, key, observed, old, d["schedule_dispositions"].get(key))
        if action == "advance":
            d["schedule_installations"][key] = copy.deepcopy(observed)
        return action in ("advance", "replay")

    def record_schedule_installation(self, plan, observed):
        """Keep exact independently verified evidence, including drift and conflicts.

        Authority, writer lifecycle and browser custody do not determine whether
        a verified scheduler task exists. Older imports are retained for audit
        but do not regress the frontier; equal-time contradictions are durable.
        False for a stale or ambiguous import does not erase its audit evidence.
        """
        return self._schedule_transaction(lambda d: self._record_schedule_observation_in(d, plan, observed))

    def _record_schedule_handover(self, binding_id, generation, governing_owner, confirmed_by,
                                  writer, previous, observed_at, evidence, *, disabled=False,
                                  successor_plan=None, observed=None):
        """Trusted settlement of one exact assignment/task, with immutable receipt history."""
        from .schedule import diagnose_schedule, installation_observation_error, readback_time
        if (not governing_owner or confirmed_by != governing_owner or not writer
                or not isinstance(evidence, str) or not evidence.strip()
                or readback_time({"observed_at": observed_at}) is None
                or not isinstance(previous, dict) or readback_time(previous) is None
                or not isinstance(previous.get("native_id"), str) or not previous["native_id"]
                or observed_at <= readback_time(previous) or type(generation) is not int):
            return False
        rebind = successor_plan is not None
        if rebind:
            if (disabled or installation_observation_error(successor_plan, observed) is not None
                    or observed["observed_at"] != observed_at
                    or observed["native_id"] != previous.get("native_id")):
                return False
        elif disabled is not True:
            return False
        def mutate(d):
            key = self._transfer_key(binding_id, generation)
            old = self._schedule_assignment_in(d, key)
            installation = d["schedule_installations"].get(key)
            if (not old or old.get("governing_owner") != governing_owner or old.get("session") != writer
                    or not old.get("relay_authority") or old["relay_authority"] != d.get("relay_authority")
                    or previous["observed_at"] < old.get("created_at", 0)
                    or observed_at < old.get("created_at", 0)
                    or any(previous.get(k) != v for k, v in self._schedule_identity(old).items())):
                return False
            receipt = {"state": "rebound" if rebind else "released",
                       "previous": copy.deepcopy(previous), "observed_at": observed_at,
                       "evidence": evidence, "disabled": disabled, "governing_owner": governing_owner,
                       "confirmed_by": confirmed_by, "writer": writer,
                       "relay_authority": copy.deepcopy(old["relay_authority"])}
            # A delayed independently verified receipt may be historical, but
            # it must not disappear or replace a later accounting frontier.
            known_conflict = d["schedule_task_conflicts"].get(key, {}).get(previous["native_id"], {})
            known = (installation == previous or known_conflict.get("observation") == previous
                     or any(item["observation"] == previous for item in
                            d["schedule_observation_history"].get(key, [])))
            if not known or not self._remember_schedule_assignment_in(d, old):
                return False
            if rebind:
                target = successor_plan.identity()
                if (target["binding_id"] != binding_id or target["generation"] != generation + 1
                        or target["run"] != old["run"] or target["role"] != old["actor"]
                        or target["session"] == writer
                        or observed.get("relay_authority", old["relay_authority"]) != old["relay_authority"]):
                    return False
                receipt.update(successor=target, successor_readback=copy.deepcopy(observed))
            receipts = d["schedule_settlement_history"].setdefault(key, [])
            # Compare the material settlement, not import order or provenance.
            # Equal-time release versus rebind (or incompatible rebinds) is
            # unresolved even when one receipt already passed authorization.
            # Include legacy current receipts which predate the audit ledger.
            existing_receipts = list(receipts)
            current_receipt = d["schedule_dispositions"].get(key)
            if current_receipt:
                existing_receipts.append(current_receipt)
            existing_receipts.extend(known_conflict.get("releases", []))
            for other in existing_receipts:
                if ((other.get("previous") or {}).get("native_id") == previous["native_id"]
                        and readback_time(other) == observed_at
                        and self._settlement_effect(other) != self._settlement_effect(receipt)):
                    # Canonical pair of independently verified contradictory facts.
                    for fact in (other, receipt):
                        self._retain_temporal_in(d, key, {"native_id": previous["native_id"],
                            "observed_at": observed_at, "settlement": copy.deepcopy(fact)})
            if receipt not in receipts:
                receipts.append(copy.deepcopy(receipt))
            if rebind and diagnose_schedule(successor_plan, observed)["status"] != "match":
                return False  # evidence retained; drift is never rebind authority
            temporal_ok = self._temporal_settled_in(d, key, previous["native_id"], receipt)
            current_ok = self._settlement_current_in(d, key, previous["native_id"], receipt)
            prior = d["schedule_dispositions"].get(key)
            # A verified candidate for the existing primary task can reserve
            # the same provisional evidence row in either settlement order.
            # It still cannot settle the predecessor or activate a writer
            # until a strictly later positive receipt resolves the ambiguity.
            candidate_only = bool(rebind and not temporal_ok and installation == previous
                and prior and readback_time(prior) == observed_at
                and self._settlement_effect(prior) != self._settlement_effect(receipt)
                and all(readback_time(r) <= observed_at for r in receipts
                        if (r.get("previous") or {}).get("native_id") == previous["native_id"]))
            if (not temporal_ok or not current_ok) and not candidate_only:
                return False
            if installation != previous:
                entry = d["schedule_task_conflicts"].get(key, {}).get(previous["native_id"])
                if rebind or entry is None or entry.get("observation") != previous:
                    return False
                releases = entry["releases"]
                if releases:
                    if receipt == releases[-1]:
                        return self._conflict_released_in(d, key, previous["native_id"], entry)
                    if observed_at <= readback_time(releases[-1]) or self._conflict_released_in(
                            d, key, previous["native_id"], entry):
                        return False
                releases.append(receipt)
                return True
            prior = d["schedule_dispositions"].get(key)
            if rebind:
                target = successor_plan.identity()
                receipt.update(successor=target, successor_readback=copy.deepcopy(observed))
            if prior is not None:
                if receipt == prior:
                    return self._schedule_disposition_in(d, key) is not None
                if observed_at <= readback_time(prior) and not candidate_only:
                    return False
                # A valid old receipt is not silently rewritten. If a carried
                # task is no longer valid, settle its own exact provisional row.
                if self._schedule_disposition_in(d, key) is not None and not (
                        rebind and prior.get("state") == "rebound" and prior.get("successor") == target):
                    return False
            if rebind:
                current = d["bindings"].get(binding_id)
                if (not current or current.get("generation") != generation
                        or observed.get("relay_authority", old["relay_authority"]) != old["relay_authority"]
                        or self._unresolved(current) or target["binding_id"] != binding_id
                        or target["generation"] != generation + 1 or target["role"] != old["actor"]
                        or target["run"] != old["run"] or target["session"] == writer
                        or not self._nominate_schedule_assignment(d, old, generation + 1, target["session"], save=False)
                        or self._assignment_owner_in(d, {**old, "session": target["session"]})):
                    return False
                next_key = self._transfer_key(binding_id, generation + 1)
                successor_assignment = self._schedule_assignment_in(d, next_key)
                if successor_assignment and observed_at < successor_assignment.get("created_at", 0):
                    return False
                next_installation = d["schedule_installations"].get(next_key)
                if (next_installation and (next_installation["native_id"] != previous["native_id"]
                        or observed_at < readback_time(next_installation)
                        or (observed_at == readback_time(next_installation) and observed != next_installation))
                        or next_key in d["schedule_dispositions"]
                        or not self._temporal_settled_in(d, next_key, observed["native_id"], None)
                        or observed["native_id"] in d["schedule_task_conflicts"].get(next_key, {})
                        or not self._conflicting_tasks_accounted_in(d, next_key)
                        or not self._conflicting_task_available(d, key, observed)):
                    return False
                if any(k not in (key, next_key) and v.get("native_id") == previous["native_id"]
                       and (self._schedule_disposition_in(d, k) is None
                            or observed_at <= readback_time(self._schedule_disposition_in(d, k)))
                       for k, v in d["schedule_installations"].items()):
                    return False
                if not self._nominate_schedule_assignment(d, old, generation + 1, target["session"],
                                                          inception=observed_at):
                    return False
                provisional = d["schedule_provisional_assignments"][next_key]
                if next_installation:
                    self._retain_schedule_observation_in(d, next_key, provisional, next_installation, "primary")
                self._retain_schedule_observation_in(d, next_key, provisional, observed, "match")
                d["schedule_installations"][next_key] = copy.deepcopy(observed)
            if candidate_only:
                return False  # keep the provisional observation, not authority
            # No release of a predecessor can erase a provisional or historical
            # assignment's distinct task evidence. Settle that row explicitly.
            if prior is not None:
                d["schedule_disposition_history"].setdefault(key, []).append(copy.deepcopy(prior))
            d["schedule_dispositions"][key] = receipt
            return True
        return self._schedule_transaction(mutate)

    def record_schedule_release(self, binding_id, generation, governing_owner, confirmed_by,
                                writer, *, previous, observed_at, evidence, disabled):
        """Record positive disable/absence evidence for this generation's exact task."""
        return self._record_schedule_handover(binding_id, generation, governing_owner, confirmed_by,
            writer, previous, observed_at, evidence, disabled=disabled)

    def record_schedule_rebind(self, binding_id, generation, governing_owner, confirmed_by,
                               writer, *, previous, successor_plan, observed, evidence):
        """Record independent native readback of the SAME task rebound to the next writer."""
        from .schedule import readback_time, installation_observation_error
        with self.lifecycle_lock():
            result = self._record_schedule_handover(binding_id, generation, governing_owner, confirmed_by,
                writer, previous, readback_time(observed), evidence,
                successor_plan=successor_plan, observed=observed)
            if result:
                return True
            # A denied rebind is not a negative existence observation. A
            # trusted owner can nominate the exact next assignment separately
            # from schedule authority. Preserve a verified readback of that
            # assignment, including when a qualified rebind cannot authorize it.
            if (governing_owner and confirmed_by == governing_owner and writer
                    and isinstance(evidence, str) and evidence.strip()
                    and installation_observation_error(successor_plan, observed) is None):
                def retain(d):
                    key = self._transfer_key(binding_id, generation)
                    old = self._schedule_assignment_in(d, key)
                    identity = successor_plan.identity()
                    if (not old or old.get("relay_authority") != d.get("relay_authority")
                            or not old.get("relay_authority") or old.get("governing_owner") != governing_owner
                            or old.get("session") != writer or identity["binding_id"] != binding_id
                            or identity["generation"] != generation + 1 or identity["run"] != old["run"]
                            or identity["role"] != old["actor"] or identity["session"] == writer
                            or observed.get("relay_authority", old["relay_authority"]) != old["relay_authority"]
                            or observed["observed_at"] < old.get("created_at", 0)):
                        return False
                    next_key = self._transfer_key(binding_id, generation + 1)
                    target = self._schedule_assignment_valid(d, next_key, identity)
                    if target is None:
                        # A verified same-task readback with an exact owner
                        # nomination establishes scheduler identity even when
                        # drift or availability prevents authorization. An
                        # unrelated request cannot establish a new nominee.
                        current = d["bindings"].get(binding_id)
                        known_conflict = (d["schedule_task_conflicts"].get(key, {}).get(
                            previous.get("native_id"), {}) if isinstance(previous, dict) else {})
                        if (not current or current.get("generation") != generation
                                or not isinstance(previous, dict) or readback_time(previous) is None
                                or (d["schedule_installations"].get(key) != previous
                                    and known_conflict.get("observation") != previous
                                    and not any(item["observation"] == previous for item in
                                                d["schedule_observation_history"].get(key, [])))
                                or observed["native_id"] != previous.get("native_id")
                                or observed["observed_at"] <= readback_time(previous)
                                or not self._nominate_schedule_assignment(d, old, generation + 1, identity["session"],
                                                                          inception=observed["observed_at"])):
                            return False
                        target = self._schedule_assignment_valid(d, next_key, identity)
                    if target and target.get("governing_owner") == governing_owner:
                        self._record_schedule_observation_in(d, successor_plan, observed)
                    return False
                self._schedule_transaction(retain)
            return False

    def schedule_assignment_inception(self, binding_id, generation):
        """Exact durable scheduler assignment boundary, not browser construction time."""
        key = self._transfer_key(binding_id, generation)
        return self.transact(lambda d: (self._schedule_assignment_in(d, key) or {}).get("created_at"), save=False)

    def schedule_installation(self, binding_id, generation):
        return self.schedule_frontier(binding_id, generation)[0]

    def schedule_frontier(self, binding_id, generation):
        key = self._transfer_key(binding_id, generation)
        return self.transact(lambda d: (d["schedule_installations"].get(key),
            d["schedule_dispositions"].get(key)), save=False)

    def schedule_task_conflicts(self, binding_id, generation):
        key = self._transfer_key(binding_id, generation)
        return self.transact(lambda d: d["schedule_task_conflicts"].get(key, {}), save=False)

    def schedule_disposition_history(self, binding_id, generation):
        key = self._transfer_key(binding_id, generation)
        return self.transact(lambda d: d["schedule_disposition_history"].get(key, []), save=False)

    def schedule_coverage(self, binding_id, generation):
        """Durable coverage, distinct from a live scheduler match or writer authority."""
        key = self._transfer_key(binding_id, generation)
        def read(d):
            if key in d["schedule_installations"] or d["schedule_task_conflicts"].get(key):
                return "accounted" if self._schedule_accounted_in(d, key=key) else "observed-unaccounted"
            return "verified-absent" if d["schedule_absences"].get(key) else "unknown"
        return self.transact(read, save=False)

    def schedule_evidence_history(self, binding_id, generation):
        """Read-only evidence and temporal contradictions; never scheduler authority."""
        key = self._transfer_key(binding_id, generation)
        return self.transact(lambda d: {"observations": d["schedule_observation_history"].get(key, []),
            "absences": d["schedule_absences"].get(key, []),
            "temporal_conflicts": d["schedule_temporal_conflicts"].get(key, {}),
            "settlements": d["schedule_settlement_history"].get(key, [])}, save=False)

    @classmethod
    def _schedule_accounting_issue_in(cls, d, binding_id, generation):
        key = cls._transfer_key(binding_id, generation)
        assignment = cls._schedule_assignment_in(d, key)
        if assignment and not cls._schedule_lineage_accounted_in(d, assignment):
            return "an earlier generation's scheduler installation is unresolved"
        # Alternative binding IDs for the same assigned role must not obscure
        # still-unaccounted predecessor evidence after a historical discovery.
        if assignment:
            for other in d["bindings"].values():
                if (other["binding_id"] != binding_id and other.get("custody") == "retired"
                        and other.get("run") == assignment.get("run")
                        and ((assignment.get("actor") and other.get("actor") == assignment["actor"])
                             or (assignment.get("session") and other.get("session") == assignment["session"]))
                        and not cls._retired_schedule_releasable_in(d, other)):
                    return "related predecessor scheduler evidence is unresolved"
        if assignment:
            for previous_key, previous in d["retired_bindings"].items():
                if (previous.get("binding_id") != binding_id and previous.get("run") == assignment.get("run")
                        and ((assignment.get("actor") and previous.get("actor") == assignment["actor"])
                             or (assignment.get("session") and previous.get("session") == assignment["session"]))
                        and not cls._schedule_accounted_in(d, key=previous_key)):
                    return "related predecessor scheduler evidence is unresolved"
        if not cls._conflicting_tasks_accounted_in(d, key):
            return "additional verified native scheduler tasks are unresolved; positive disable evidence required"
        primary = d["schedule_installations"].get(key)
        if primary and not cls._temporal_settled_in(d, key, primary["native_id"],
                                                  cls._schedule_disposition_in(d, key)):
            return "equal-time scheduler evidence is unresolved; later positive settlement required"
        return None

    def schedule_accounting_issue(self, binding_id, generation):
        return self.transact(lambda d: self._schedule_accounting_issue_in(d, binding_id, generation), save=False)

    def schedule_readback_conflict(self, binding_id, generation, observed):
        """Read-only diagnosis never grants schedule authority or clears evidence."""
        from .schedule import readback_time
        if readback_time(observed) is None:
            return "scheduler readback lacks a usable observation time"
        key = self._transfer_key(binding_id, generation)
        def read(d):
            issue = self._schedule_accounting_issue_in(d, binding_id, generation)
            if issue:
                return issue
            if observed.get("native_id") in d["schedule_task_conflicts"].get(key, {}):
                return "native task is conflict evidence, not a primary installation; disable receipt is historical"
            if any(readback_time(observed) <= readback_time(r) for r in d["schedule_absences"].get(key, [])):
                return "scheduler readback predates or contradicts an exact-assignment absence receipt"
            if not self._schedule_native_available(d, key, observed):
                return "native task is reserved by another generation or readback predates its handover"
            return None
        return self.transact(read, save=False)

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
                            "activity_evidence_id", "current_response", "current_response_at",
                            "earlier_responses"):
                    entry.pop(key, None)
            earlier.update(visible_turns[:-1])
            entry["earlier_turns"] = sorted(earlier)
            if old != turn_id or "current_turn" not in entry:
                entry["current_turn"] = turn_id
                entry["current_turn_at"] = native_at
            return True
        return self.transact(mutate)

    def observe_current_response(self, binding_id, turn_id, response_id, native_at,
                                 visible_responses):
        """Remember a later response even when it has no final status line."""
        def mutate(d):
            entry = d["heartbeats"].setdefault(binding_id, {})
            if entry.get("current_turn") != turn_id:
                return False
            old = entry.get("current_response") or entry.get("activity_evidence_id")
            old_at = entry.get("current_response_at")
            earlier = set(entry.get("earlier_responses") or [])
            if response_id in earlier:
                return False
            if old and old != response_id:
                if native_at is not None and old_at is not None and native_at < old_at:
                    return False
                if old not in visible_responses[:-1] and not (
                        native_at is not None and old_at is not None and native_at > old_at):
                    return False
                earlier.add(old)
            earlier.update(visible_responses[:-1])
            entry["earlier_responses"] = sorted(earlier)
            if old != response_id or "current_response" not in entry:
                entry["current_response"], entry["current_response_at"] = response_id, native_at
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

    Automatic recovery attempts consume the bounded budget; diagnostic
    probes are counted separately from native restart attempts. Deliberate
    resumes do not consume it. Exhaustion yields BLOCKED immediately.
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
            binding_id, {"cap": self.cap, "consumed": 0, "events": [],
                         "diagnostic_probes": 0, "native_attempts": 0})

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

    def record(self, binding_id: str, kind: str, *, diagnostic=False) -> Observation:
        """Reserve an attempt before work; a diagnostic is not a native restart.

        The final admitted attempt is allowed to run. Its post-attempt
        observation must reflect exhaustion if no recovery was proved.
        """
        at = time.time()

        def mutate(d):
            entry = self._entry_in(d, binding_id)
            cap = entry["cap"]  # stored cap wins; never overwritten
            blocked = kind == "crash" and entry["consumed"] >= cap
            if kind == "crash" and not blocked:
                entry["consumed"] += 1
                counter = "diagnostic_probes" if diagnostic else "native_attempts"
                entry[counter] = entry.get(counter, 0) + 1
            entry["events"].append({"kind": kind, "at": at, "blocked": blocked,
                                    "effect": "diagnostic" if diagnostic else "native_attempt",
                                    "consumed": entry["consumed"]})
            return {"cap": cap, "consumed": entry["consumed"], "blocked": blocked}

        result = self.store.transact(mutate)
        cap, consumed = result["cap"], result["consumed"]
        if result["blocked"]:
            return Observation(
                LivenessStatus.BLOCKED, binding_id=binding_id,
                reason=(f"restart cap exhausted: {consumed} automatic recovery attempts "
                        f"used of cap {cap}"),
                next_mover="the named manual receiver for this binding", at=at)
        status = (LivenessStatus.UNKNOWN if diagnostic else
                  LivenessStatus.WAITING if kind == "waiting-resume" else
                  LivenessStatus.STARTING if consumed else LivenessStatus.PREPARED)
        return Observation(status, binding_id=binding_id, at=at,
                           reason=f"{kind} {'diagnostic probe' if diagnostic else 'attempt'} recorded; consumed {consumed} of cap {cap}")

    def consumed(self, binding_id: str) -> int:
        return int(self._read_entry(binding_id)["consumed"])

    def exhausted(self, binding_id: str) -> bool:
        # Gate semantics: no automatic restart remains once every allowed
        # attempt has been consumed.
        entry = self._read_entry(binding_id)
        return entry["consumed"] >= entry["cap"]
