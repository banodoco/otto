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
        # Legacy compatibility for callers that mutated self.data directly.
        # Internal callers use transact(). Merge the caller's snapshot over
        # the fresh on-disk state per top-level key (per binding/entry key),
        # so keys added by another writer after the snapshot survive.
        caller = copy.deepcopy(self.data)
        with self._locked() as data:
            for section, values in caller.items():
                if isinstance(values, dict) and isinstance(data.get(section), dict):
                    if section == "journal":
                        # Monotonic settlement also holds for the legacy
                        # merge: a stale snapshot can never overwrite a
                        # settled receipt.
                        for jkey, jentry in values.items():
                            existing = data[section].get(jkey)
                            if existing is not None \
                                    and existing.get("state") in self.SETTLED_STATES \
                                    and jentry.get("state") not in self.SETTLED_STATES:
                                continue
                            data[section][jkey] = jentry
                    elif section == "bindings":
                        # The legacy merge obeys the same custody guards
                        # as put_binding(): a stale snapshot cannot advance
                        # an active generation or revive a retired binding.
                        for bid, entry in values.items():
                            existing = data[section].get(bid)
                            if existing is not None and not self._binding_replacement_ok(
                                    existing, entry):
                                continue
                            data[section][bid] = entry
                    else:
                        data[section].update(values)
                else:
                    data[section] = values
            self._save_locked(data)

    # -- bindings ------------------------------------------------------
    @staticmethod
    def _binding_replacement_ok(existing, payload) -> bool:
        """Custody guard for replacing a recorded binding.

        Advancing the generation of an ACTIVE binding requires confirmed
        retirement (the recorded binding is retired) or a confirmed
        custody transfer recorded in the payload watermark naming the
        generation being replaced. A same-generation update may refresh
        recorded custody fields, but never revives a retired binding and
        never substitutes a conflicting native id.
        """
        eg = existing.get("generation", 1)
        pg = payload.get("generation", 1)
        if pg < eg:
            return False
        if pg > eg:
            transfer = (payload.get("watermark") or {}).get(
                "custody_transfer") or {}
            confirmed = (transfer.get("state") == "confirmed"
                         and transfer.get("from_generation") == eg)
            if existing.get("custody") != "retired" and not confirmed:
                return False
        elif existing.get("custody") == "retired" \
                and payload.get("custody") != "retired":
            return False
        if existing.get("native_id") and payload.get("native_id") \
                and existing["native_id"] != payload["native_id"] \
                and pg == eg:
            return False
        return True

    def put_binding(self, binding: Binding) -> bool:
        """Record a binding, rejecting stale/unsafe replacements.

        A snapshot from an older generation, an active snapshot over a
        retired binding, a generation advance over an active binding
        without confirmed retirement/transfer, or a conflicting native
        id can never overwrite the recorded binding. Returns True when
        recorded.
        """
        payload = binding.to_dict()

        def mutate(d):
            existing = d["bindings"].get(binding.binding_id)
            if existing is not None and not self._binding_replacement_ok(
                    existing, payload):
                return False
            d["bindings"][binding.binding_id] = payload
            return True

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
            entry["controller"] = at
            if target_activity_at:
                entry["target_activity"] = target_activity_at
        self.transact(mutate)

    def heartbeat(self, binding_id):
        return self.transact(
            lambda d: dict(d["heartbeats"].get(binding_id, {})), save=False)

    def record_activity(self, binding_id, at, fingerprint=None):
        """Record target activity for one observed terminal fingerprint.

        Re-observing the unchanged terminal evidence returns the
        originally recorded time, never a refreshed one. ``at=None``
        clears activity (a new turn with no terminal evidence of its
        own). Returns the authoritative activity time.
        """
        def mutate(d):
            entry = d["heartbeats"].setdefault(binding_id, {})
            if at is None:
                entry.pop("target_activity", None)
                entry.pop("activity_fingerprint", None)
                return None
            if fingerprint is not None \
                    and entry.get("activity_fingerprint") == fingerprint \
                    and entry.get("target_activity"):
                return entry["target_activity"]
            entry["target_activity"] = at
            entry["activity_fingerprint"] = fingerprint
            return at

        return self.transact(mutate)

    def activity_state(self, binding_id):
        """Durable activity evidence: fingerprint, turn identity, time."""
        def read(d):
            entry = d["heartbeats"].get(binding_id, {})
            return {"fingerprint": entry.get("activity_fingerprint"),
                    "turn_id": entry.get("activity_turn"),
                    "target_activity": entry.get("target_activity")}
        return self.transact(read, save=False)

    def record_activity_evidence(self, binding_id, fingerprint, turn_id, at):
        """Record terminal evidence keyed by stable turn/message identity.

        ``at`` is the native evidence time carried by the target entry
        itself (or None when the target reports no time); it is never
        the observation time. Re-recording the same fingerprint keeps
        the originally recorded activity time. Returns the recorded
        activity time (possibly None).
        """
        def mutate(d):
            entry = d["heartbeats"].setdefault(binding_id, {})
            if entry.get("activity_fingerprint") == fingerprint:
                entry["activity_turn"] = turn_id
                if at is not None:
                    entry["target_activity"] = at
                return entry.get("target_activity")
            entry["activity_fingerprint"] = fingerprint
            entry["activity_turn"] = turn_id
            if at is not None:
                entry["target_activity"] = at
            else:
                entry.pop("target_activity", None)
            return entry.get("target_activity")
        return self.transact(mutate)

    def clear_activity_for_new_turn(self, binding_id, turn_id):
        """Clear stale terminal activity only for a genuinely new turn.

        An incomplete history read that temporarily drops the evidence
        entry keeps the recorded fingerprint/activity: when the same
        turn's evidence reappears it cannot acquire a fresh timestamp.
        Returns the surviving activity time (possibly None).
        """
        def mutate(d):
            entry = d["heartbeats"].setdefault(binding_id, {})
            recorded = entry.get("activity_turn")
            if recorded is not None and turn_id is not None \
                    and recorded != turn_id:
                entry.pop("target_activity", None)
                entry.pop("activity_fingerprint", None)
                entry.pop("activity_turn", None)
                return None
            return entry.get("target_activity")
        return self.transact(mutate)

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
        # Exact generation-aware key only. Generation-less legacy entries
        # never satisfy a lookup for a specific generation.
        def read(d):
            entry = d["journal"].get(
                self.journal_key(binding_id, generation, message_id, digest))
            return copy.deepcopy(entry) if entry is not None else None
        return self.transact(read, save=False)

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
                      marker, payload=""):
        """Atomically admit one logical delivery, in one transaction.

        Returns ``{"outcome", "key", "entry"}`` where outcome is
        ``acquired`` (caller owns the sole right to send), ``settled``
        (existing receipt stands), ``pending`` (a prior claim may have
        been submitted; reconcile, never send), or ``conflict`` (same
        logical id, changed digest; recorded, never sent). Callers
        hold the lifecycle lock across claim+submit+settle, so two
        concurrent senders of one logical identity cannot both acquire.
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
                    recorded_payload = entry.get("payload") or ""
                    payload_conflict = (
                        entry.get("digest") != digest
                        or (recorded_payload and payload
                            and recorded_payload != payload)
                        or (recorded_payload and not payload
                            and entry.get("state") in self.SETTLED_STATES))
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
                    d["journal"][key] = fresh
                    return {"outcome": "acquired", "key": key,
                            "entry": copy.deepcopy(fresh)}
            key = self.journal_key(binding_id, generation, message_id, digest)
            entry = self._new_entry(binding_id, generation, message_id,
                                    digest, marker, payload)
            d["journal"][key] = entry
            return {"outcome": "acquired", "key": key,
                    "entry": copy.deepcopy(entry)}

        return self.transact(mutate)

    def journal_pending(self, binding_id, message_id, digest, marker,
                        generation=1, payload=""):
        key = self.journal_key(binding_id, generation, message_id, digest)

        def mutate(d):
            entry = d["journal"].setdefault(key, self._new_entry(
                binding_id, generation, message_id, digest, marker, payload))
            if payload and not entry.get("payload"):
                entry["payload"] = payload
            return key
        return self.transact(mutate)

    def journal_result(self, key, result: DeliveryResult):
        """Settle an entry monotonically.

        A settled receipt (accepted/woken/resumed/queued/read) is never
        overwritten by a later unknown/refused observation.
        """
        def mutate(d):
            entry = d["journal"].setdefault(key, {"observations": [],
                                                  "conflicts": []})
            if entry.get("state") in self.SETTLED_STATES:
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
        """Drop an entry affirmatively known never to have been submitted."""
        self.transact(lambda d: d["journal"].pop(key, None))

    def journal_attach_boundary(self, key, boundary, pre_ids):
        """Record the pre-submission history boundary for an entry.

        Persisted BEFORE send_text is invoked, so a crash after submit
        reconciles only against history appended after this boundary:
        matching entries already present before the send are historical,
        never proof of this attempt.
        """
        def mutate(d):
            entry = d["journal"].get(key)
            if entry is not None:
                entry["pre_count"] = boundary
                entry["pre_ids"] = sorted(pre_ids or [])
            return copy.deepcopy(entry) if entry is not None else None
        return self.transact(mutate)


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
