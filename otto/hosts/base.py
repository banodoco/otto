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
            "schedule_disposition_history": {}, "schedule_task_conflicts": {}}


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
                    and cls._schedule_accounted_in(data, key=cls._transfer_key(
                        bid, other.get("generation", 1)))):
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
                    and cls._schedule_accounted_in(data, key=key)
                    and (data["schedule_dispositions"].get(key) or {}).get("state") != "rebound"):
                # A rebound task reserves the nominated successor assignment,
                # not an arbitrary new binding id for the same role/session.
                continue
            disposition = cls._schedule_disposition_in(data, key)
            rebound_session = ((disposition or {}).get("successor") or {}).get("session")
            if ((actor and actor == other.get("actor"))
                    or (session and session in (other.get("session"), rebound_session))):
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
                        or not self._schedule_accounted_in(d, key=self._transfer_key(
                            binding.binding_id, old["generation"]), successor=payload)):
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
            if (key in d["custody_transfers"]
                    or not self._schedule_accounted_in(d, key=key, new_writer=new_writer)):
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
            if (key in d["writer_retirements"] or key in d["custody_transfers"]
                    or not self._schedule_accounted_in(d, key=key)):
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

    @staticmethod
    def _schedule_disposition_in(data, key):
        """Return only a receipt that settles the exact current installation."""
        from .schedule import readback_time
        installation = data["schedule_installations"].get(key)
        receipt = data["schedule_dispositions"].get(key)
        if not installation or not receipt or receipt.get("previous") != installation:
            return None
        before, after = readback_time(installation), readback_time(receipt)
        if before is None or after is None or after <= before:
            return None
        if receipt.get("state") == "released" and receipt.get("disabled") is True:
            return receipt
        if receipt.get("state") == "rebound":
            successor = receipt.get("successor") or {}
            successor_key = BindingStore._transfer_key(successor.get("binding_id"),
                                                       successor.get("generation"))
            readback = data["schedule_installations"].get(successor_key)
            # The successor's receipt may itself later be updated or released.
            # Keep its initial verified rebind readback in the immutable old
            # receipt, and ensure the durable successor evidence still exists.
            if (readback and readback.get("native_id") == installation.get("native_id")
                    and readback_time(readback) is not None
                    and readback_time(readback) >= after
                    and all(readback.get(k) == v for k, v in successor.items())):
                return receipt
        return None

    @staticmethod
    def _conflicting_task_released(entry):
        """Only a positive disable receipt for the latest exact task settles it."""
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
    def _conflicting_tasks_accounted_in(cls, data, key):
        return all(cls._conflicting_task_released(entry) for entry in
                   data["schedule_task_conflicts"].get(key, {}).values())

    @classmethod
    def _schedule_accounted_in(cls, data, *, key, successor=None, new_writer=None):
        if not cls._conflicting_tasks_accounted_in(data, key):
            return False
        if key not in data["schedule_installations"]:
            return key not in data["schedule_dispositions"]
        receipt = cls._schedule_disposition_in(data, key)
        if receipt is None:
            return False
        if receipt["state"] == "rebound":
            target = receipt["successor"]
            if new_writer is not None and target["session"] != new_writer:
                return False
            if successor is not None:
                identity = {"role": successor.get("actor"), "run": successor.get("run"),
                            "binding_id": successor.get("binding_id"),
                            "generation": successor.get("generation"), "session": successor.get("session")}
                return (target == identity
                        and successor.get("governing_owner") == receipt["governing_owner"])
        return True

    @classmethod
    def _schedule_native_available(cls, data, key, observed):
        """Previously disposed task IDs may be reused, but not before release."""
        from .schedule import readback_time
        for other_key, existing in data["schedule_installations"].items():
            if other_key == key or existing.get("native_id") != observed.get("native_id"):
                continue
            disposition = cls._schedule_disposition_in(data, other_key)
            if (disposition is None or readback_time(observed) <= readback_time(disposition)):
                return False
        return cls._conflicting_task_available(data, key, observed)

    @classmethod
    def _schedule_native_reserved_elsewhere(cls, data, key, observed):
        """An unresolved foreign reservation is evidence of conflicting custody.

        Distinguish it from a merely stale readback of an already disposed
        task. This check never grants the receiving assignment ownership.
        """
        native_id, binding_id = observed["native_id"], observed["binding_id"]
        for other_key, existing in data["schedule_installations"].items():
            if (other_key != key and existing.get("binding_id") != binding_id
                    and existing.get("native_id") == native_id
                    and cls._schedule_disposition_in(data, other_key) is None):
                return True
        for other_key, tasks in data["schedule_task_conflicts"].items():
            if other_key == key:
                continue
            entry = tasks.get(native_id)
            if (entry is not None and entry["observation"].get("binding_id") != binding_id
                    and not cls._conflicting_task_released(entry)):
                return True
        return False

    @classmethod
    def _conflicting_task_available(cls, data, key, observed):
        from .schedule import readback_time
        for other_key, tasks in data["schedule_task_conflicts"].items():
            if other_key == key:
                continue
            entry = tasks.get(observed.get("native_id"))
            if entry is not None and (not cls._conflicting_task_released(entry)
                    or readback_time(observed) <= readback_time(entry["releases"][-1])):
                return False
        return True

    @classmethod
    def _record_conflicting_task_in(cls, data, key, observed):
        """Retain additional exact-assignment task evidence, not installation authority.

        Each distinct ID has its own observation and disable frontier; a receipt
        for the primary task proves nothing about these tasks. Keep the primary
        installation, disposition and any provisional successor untouched.
        """
        from .schedule import readback_time
        tasks = data["schedule_task_conflicts"].setdefault(key, {})
        entry = tasks.get(observed["native_id"])
        if entry is None:
            tasks[observed["native_id"]] = {"observation": copy.deepcopy(observed), "releases": []}
            return True
        at = readback_time(observed)
        releases = entry["releases"]
        if releases and at <= readback_time(releases[-1]):
            return False
        previous = entry["observation"]
        if previous == observed:
            return True
        if at <= readback_time(previous):
            return False
        entry["observation"] = copy.deepcopy(observed)
        return True

    def record_schedule_installation(self, plan, observed):
        """Record an externally verified scheduler readback, not an install.

        Native adapters must obtain that readback from their scheduler. The
        trusted local controller may import an independently verified receipt.
        Never record expected bytes as a native observation without provenance.
        Existence and conformity are distinct: a verified exact-binding native
        task is accountable even if drifted or semantically unqualified. Keep
        its newest observation so handover and readback use the same frontier.
        Closing the browser tab does not invalidate independent scheduler
        evidence. Neither does confirmed writer retirement while this is still
        the recorded generation: the first discovery of an installed task
        must block replacement until the task is positively accounted for.
        A handover receipt is evidence of a past disposition, not a guarantee
        against later native changes. Until successor activation, a newer
        verified observation of the same task assigned to the old generation
        supersedes that receipt for accounting, without authorizing an install.
        Independently verified additional task IDs or first discoveries of
        tasks reserved by other bindings are retained as accounting conflicts,
        never as a second authorized installation. True means the observation
        was retained, not that the task is authorized or conformant.
        """
        from .schedule import installation_observation_error
        if installation_observation_error(plan, observed) is not None:
            return False
        def mutate(d):
            binding = d["bindings"].get(plan.binding_id)
            key = self._transfer_key(plan.binding_id, plan.generation)
            disposition = d["schedule_dispositions"].get(key)
            # The old binding may already have a writer retirement/transfer
            # receipt, but remains the authoritative assignment until put_binding
            # activates the successor. Independent first-discovery or
            # contradictory evidence must still be admitted in that interval,
            # not mistaken for a new install or restoration of writer authority.
            if (not binding or self._unresolved(binding)
                    or not binding.get("relay_authority")
                    or binding.get("relay_authority") != d.get("relay_authority")
                    or binding.get("generation") != plan.generation
                    or binding.get("session") != plan.session
                    or binding.get("actor") != plan.role or binding.get("run") != plan.run):
                return False
            if not (self._verified(binding) or (binding.get("custody") == "retired"
                    and (key in d["writer_retirements"] or key in d["custody_transfers"]))):
                return False
            old = d["schedule_installations"].get(key)
            if ((old and old.get("native_id") != observed["native_id"])
                    or observed["native_id"] in d["schedule_task_conflicts"].get(key, {})):
                if observed["observed_at"] < binding.get("created_at", 0):
                    return False
                # A different task can remain installed even if the primary
                # task was positively disabled or rebound. Its own exact
                # observation is sufficient to block handover; don't compare
                # its time with a receipt about a DIFFERENT native ID. An
                # already recorded conflict stays on its own disable frontier,
                # even if a foreign reservation has since been released.
                return self._record_conflicting_task_in(d, key, observed)
            if disposition is not None:
                from .schedule import readback_time
                # Only the existing exact native task can contradict a prior
                # release/rebind. Its new observation must advance BOTH the
                # installation and disposition frontiers. Retain the old
                # receipt (including its initial successor readback) verbatim;
                # _schedule_disposition_in no longer considers it accounting.
                disposed_at = readback_time(disposition)
                old_at = readback_time(old)
                if (not old or old_at is None or disposed_at is None
                        or disposition.get("relay_authority") != binding["relay_authority"]
                        or old.get("native_id") != observed["native_id"]
                        or (disposition.get("previous") or {}).get("native_id") != observed["native_id"]
                        or observed["observed_at"] <= disposed_at):
                    return False
                if old == observed:
                    return True
                if observed["observed_at"] <= old_at:
                    return False
                if disposition.get("state") == "rebound":
                    successor = disposition.get("successor") or {}
                    next_key = self._transfer_key(successor.get("binding_id"), successor.get("generation"))
                    provisional = d["schedule_installations"].get(next_key)
                    # No activated successor exists here. Its provisional
                    # evidence is historical and cannot hide the reversion.
                    if (provisional != disposition.get("successor_readback")
                            or readback_time(provisional) is None
                            or observed["observed_at"] <= readback_time(provisional)):
                        return False
                d["schedule_installations"][key] = copy.deepcopy(observed)
                return True
            # Refuse a legacy successor whose earlier task was not accounted for.
            if any(existing.get("binding_id") == plan.binding_id
                    and type(existing.get("generation")) is int
                    and existing["generation"] < plan.generation
                    and not self._schedule_accounted_in(d, key=k)
                    for k, existing in d["schedule_installations"].items()):
                return False
            if old == observed:
                return True  # exact idempotent import, not fresh evidence
            if observed["observed_at"] < binding.get("created_at", 0):
                return False
            if old and (old.get("native_id") != observed["native_id"]
                        or old.get("observed_at", 0) >= observed["observed_at"]):
                return False  # no stale or equal-time contradictory overwrite
            # Updating an existing primary's exact task advances its accounting
            # frontier, not its authorization. A foreign conflict must not hide
            # newer installation evidence and thereby make a delayed disable
            # receipt appear sufficient. Availability still gates first primary
            # admission, readback diagnosis and successor rebind.
            if old is None and not self._schedule_native_available(d, key, observed):
                if self._schedule_native_reserved_elsewhere(d, key, observed):
                    # No primary installation yet. Keep the independently
                    # verified contradiction without claiming this task or
                    # changing the foreign binding's reservation/disposition.
                    return self._record_conflicting_task_in(d, key, observed)
                return False
            d["schedule_installations"][key] = copy.deepcopy(observed)
            return True
        with self.lifecycle_lock():
            authority = self.relay_authority()
            if not authority or not self.checks_relay_authority(authority, authority["relay"]["endpoint"]):
                return False
            return self.transact(mutate)

    def _record_schedule_handover(self, binding_id, generation, governing_owner, confirmed_by,
                                  writer, previous, observed_at, evidence, *, disabled=False,
                                  successor_plan=None, observed=None):
        """Trusted-controller CAS of the exact old installation and disposition.

        No scheduler operation is performed. The caller has independently
        verified actual disable or rebind and governing-owner confirmation.
        Keep the prior receipt; rebind also reserves the same native task and
        its verified readback for one exact successor before custody changes.
        """
        from .schedule import diagnose_schedule, readback_time
        if (not governing_owner or confirmed_by != governing_owner or not writer
                or not isinstance(evidence, str) or not evidence.strip()
                or readback_time({"observed_at": observed_at}) is None
                or not isinstance(previous, dict) or readback_time(previous) is None
                or not isinstance(previous.get("native_id"), str) or not previous["native_id"]
                or observed_at <= readback_time(previous)):
            return False
        rebind = successor_plan is not None
        if rebind:
            if (disabled or diagnose_schedule(successor_plan, observed)["status"] != "match"
                    or observed["observed_at"] != observed_at
                    or observed["native_id"] != previous.get("native_id")):
                return False
        elif disabled is not True:
            return False

        def mutate(d):
            key = self._transfer_key(binding_id, generation)
            old = d["bindings"].get(binding_id)
            installation = d["schedule_installations"].get(key)
            if (not old or old.get("generation") != generation
                    or old.get("governing_owner") != governing_owner or old.get("session") != writer
                    or not old.get("relay_authority") or old["relay_authority"] != d.get("relay_authority")
                    or any(previous.get(k) != v for k, v in {
                        "binding_id": binding_id, "generation": generation,
                        "session": writer, "run": old.get("run"), "role": old.get("actor")}.items())):
                return False
            # Also permit settlement of a pre-correction retired binding whose
            # successor was never activated. Do not invent writer retirement.
            if not (self._verified(old) or (old.get("custody") == "retired" and
                    (key in d["writer_retirements"] or key in d["custody_transfers"]))):
                return False
            receipt = {"state": "rebound" if rebind else "released",
                       "previous": copy.deepcopy(previous), "observed_at": observed_at,
                       "evidence": evidence, "disabled": disabled,
                       "governing_owner": governing_owner, "confirmed_by": confirmed_by,
                       "writer": writer, "relay_authority": copy.deepcopy(old["relay_authority"])}
            if installation != previous:
                # Only a verified disable of the additional task can settle
                # a conflict. Rebinding it would create another successor
                # schedule. Preserve the primary task's receipt verbatim.
                entry = d["schedule_task_conflicts"].get(key, {}).get(previous.get("native_id"))
                if rebind or entry is None or entry.get("observation") != previous:
                    return False
                releases = entry["releases"]
                if releases:
                    if receipt == releases[-1]:
                        return True
                    if (self._conflicting_task_released(entry)
                            or observed_at <= readback_time(releases[-1])):
                        return False
                releases.append(receipt)
                return True
            prior = d["schedule_dispositions"].get(key)
            next_key = self._transfer_key(binding_id, generation + 1)
            superseded = False
            if prior is not None and readback_time(previous) > (readback_time(prior) or float("inf")):
                # A later exact-task observation invalidated this disposition.
                # A new receipt may settle it, but only from the latest native
                # evidence and without discarding the original disposition.
                if (prior.get("relay_authority") != old["relay_authority"]
                        or (prior.get("previous") or {}).get("native_id") != previous["native_id"]
                        or self._schedule_disposition_in(d, key) is not None):
                    return False
                if prior.get("state") == "rebound":
                    # The next-generation row was a reservation, not an active
                    # binding. Only supersede that exact provisional readback;
                    # preserve it inside the archived rebind receipt.
                    if (d["schedule_installations"].get(next_key) != prior.get("successor_readback")
                            or prior.get("successor_readback") is None):
                        return False
                    superseded = True
            elif prior is not None:
                # Existing disposition remains authoritative unless superseded
                # by newer installation evidence. Permit only exact replay.
                if rebind:
                    receipt.update(successor=successor_plan.identity(), successor_readback=copy.deepcopy(observed))
                return prior == receipt
            if rebind:
                target = successor_plan.identity()
                if (target["binding_id"] != binding_id or target["generation"] != generation + 1
                        or target["role"] != old["actor"] or target["run"] != old["run"]
                        or target["session"] == writer):
                    return False
                transfer = d["custody_transfers"].get(key)
                if transfer and transfer.get("new_writer") != target["session"]:
                    return False
                if self._assignment_owner_in(d, {**old, "session": target["session"]}):
                    return False
                receipt.update(successor=target, successor_readback=copy.deepcopy(observed))
                if not self._conflicting_task_available(d, key, observed):
                    return False
                if (next_key in d["schedule_installations"] and not superseded) or any(
                        k != key and not (superseded and k == next_key)
                        and v.get("native_id") == previous["native_id"]
                        and not self._schedule_accounted_in(d, key=k)
                        for k, v in d["schedule_installations"].items()):
                    return False
                d["schedule_installations"][next_key] = copy.deepcopy(observed)
            elif superseded:
                # The fresh disable settles the reverted task, so the former
                # provisional successor no longer owns it. Its historical
                # readback survives in the archived disposition below.
                d["schedule_installations"].pop(next_key)
            if prior is not None:
                d["schedule_disposition_history"].setdefault(key, []).append(copy.deepcopy(prior))
            d["schedule_dispositions"][key] = receipt
            return True

        with self.lifecycle_lock():
            authority = self.relay_authority()
            if not authority or not self.checks_relay_authority(authority, authority["relay"]["endpoint"]):
                return False
            return self.transact(mutate)

    def record_schedule_release(self, binding_id, generation, governing_owner, confirmed_by,
                                writer, *, previous, observed_at, evidence, disabled):
        """Record positive disable/absence evidence for this generation's exact task."""
        return self._record_schedule_handover(binding_id, generation, governing_owner, confirmed_by,
            writer, previous, observed_at, evidence, disabled=disabled)

    def record_schedule_rebind(self, binding_id, generation, governing_owner, confirmed_by,
                               writer, *, previous, successor_plan, observed, evidence):
        """Record independent native readback of the SAME task rebound to the next writer."""
        from .schedule import readback_time
        return self._record_schedule_handover(binding_id, generation, governing_owner, confirmed_by,
            writer, previous, readback_time(observed), evidence,
            successor_plan=successor_plan, observed=observed)

    def schedule_installation(self, binding_id, generation):
        return self.schedule_frontier(binding_id, generation)[0]

    def schedule_frontier(self, binding_id, generation):
        """Read installation and handover receipt from one durable snapshot."""
        key = self._transfer_key(binding_id, generation)
        return self.transact(lambda d: (d["schedule_installations"].get(key),
            d["schedule_dispositions"].get(key)), save=False)

    def schedule_task_conflicts(self, binding_id, generation):
        """Additional task observations and their independently verified disable receipts."""
        key = self._transfer_key(binding_id, generation)
        return self.transact(lambda d: d["schedule_task_conflicts"].get(key, {}), save=False)

    def schedule_disposition_history(self, binding_id, generation):
        """Earlier handover receipts superseded by later verified native evidence."""
        key = self._transfer_key(binding_id, generation)
        return self.transact(lambda d: d["schedule_disposition_history"].get(key, []), save=False)

    def schedule_readback_conflict(self, binding_id, generation, observed):
        """Check known task ownership and disposition times across generations."""
        from .schedule import readback_time
        if readback_time(observed) is None:
            return "scheduler readback lacks a usable observation time"
        key = self._transfer_key(binding_id, generation)
        def read(d):
            if not self._conflicting_tasks_accounted_in(d, key):
                return "additional verified native scheduler tasks are unresolved; positive disable evidence required"
            if observed.get("native_id") in d["schedule_task_conflicts"].get(key, {}):
                return "native task is conflict evidence, not a primary installation; disable receipt is historical"
            if any(existing.get("binding_id") == binding_id
                    and type(existing.get("generation")) is int
                    and existing["generation"] < generation
                    and not self._schedule_accounted_in(d, key=k)
                    for k, existing in d["schedule_installations"].items()):
                return "an earlier generation's scheduler installation is unresolved"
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
