"""OMP 17.4.0 controller adapter: a private, explicitly owned RPC process.

The local supervisor owns stdin/stdout of the OMP child. It never attaches to
an interactive process. An existing native session can only be resumed after
a trusted exact owner handoff and a positively absent predecessor PID. The
owner is responsible for exclusive external custody (17.4 has no external
session lease API); Otto additionally reserves exact session IDs and files
across its own stores. No arbitrary RPC commands are exposed by the supervisor.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import select
import socket
import stat
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .base import (Binding, BindingStore, DeliveryResult, DeliveryStatus, HostAdapter,
                   LivenessStatus, Observation, RestartBudget, unsupported)
from .omp_relay import final_status_line

ADAPTER = "omp-controller"
VERSION = "17.4.0"
MAX_FRAME = 1024 * 1024
MAX_HISTORY = 32 * MAX_FRAME
RPC_TIMEOUT = 8.0
STOP_TIMEOUT = 10.0
DELIVERY_TIMEOUT = 8.0
NEXT = "the governing owner: reconcile the exact controller and custody before another effect"


class ControllerError(Exception):
    pass


class ControllerEvidenceError(ControllerError):
    """The process identity is known but activity evidence is incomplete."""


def _private_dir(path):
    path = Path(path)
    info = path.stat()
    if path.is_symlink() or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ControllerError("controller state directory must be private, owner-owned and not a symlink")
    return path.resolve(strict=True)


def _pid_gone(pid):
    if type(pid) is not int or pid <= 0:
        return False
    try:
        os.kill(pid, 0)  # existence check only; never signal an external process
    except ProcessLookupError:
        return True
    except OSError:
        return False
    return False


def _identity(binding):
    return {k: getattr(binding, k) for k in ("binding_id", "adapter_id", "generation", "run", "actor",
                                               "session", "governing_owner", "native_id", "native_url")}


def _key(binding):
    return BindingStore._transfer_key(binding.binding_id, binding.generation)


def _session_path(binding):
    u = urlsplit(binding.native_url)
    if u.scheme != "file" or u.netloc or u.query or u.fragment:
        raise ControllerError("controller target must be an exact local file URI")
    p = Path(unquote(u.path))
    if not p.is_absolute() or p.suffix != ".jsonl" or p.resolve(strict=True).as_uri() != binding.native_url:
        raise ControllerError("controller target must be a canonical existing session JSONL URI")
    try:
        if str(uuid.UUID(binding.session)) != binding.session:
            raise ValueError()
    except (ValueError, AttributeError) as exc:
        raise ControllerError("exact native session UUID is required") from exc
    if binding.native_id != binding.session:
        raise ControllerError("native target and assigned OMP session must be identical")
    return p


def _snapshot(binding):
    """Strict bounded durable history read; never treat a partial tail as a receipt."""
    path = _session_path(binding)
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)), "rb") as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid() or before.st_size > MAX_HISTORY:
            raise ControllerError("session history is not an owned bounded regular file")
        data = f.read(MAX_HISTORY + 1)
        after = os.fstat(f.fileno())
    current = path.stat()
    stamp = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    if (len(data) > MAX_HISTORY or not data.endswith(b"\n") or stamp(before) != stamp(after)
            or stamp(after) != stamp(current)):
        raise ControllerError("session history changed or is incomplete")
    rows = [json.loads(line) for line in data.splitlines()]
    if not rows or any(not isinstance(row, dict) for row in rows):
        raise ControllerError("malformed native session history")
    # OMP 17.4 writes a fixed-width mutable title slot before the header.
    if rows[0].get("type") == "title" and rows[0].get("v") == 1:
        rows = rows[1:]
    if not rows:
        raise ControllerError("native session header is missing")
    header = rows[0]
    if header.get("type") != "session" or header.get("id") != binding.session:
        raise ControllerError("native session header does not match assigned session")
    cwd = header.get("cwd")
    if not isinstance(cwd, str) or not Path(cwd).is_absolute() or not Path(cwd).is_dir():
        raise ControllerError("session workspace is unavailable")
    if any(r.get("type") == "session" for r in rows[1:]):
        raise ControllerError("ambiguous native session headers")
    entries = [r for r in rows[1:] if isinstance(r.get("id"), str)]
    ids = [r["id"] for r in entries]
    if len(ids) != len(set(ids)):
        raise ControllerError("ambiguous native history entry IDs")
    return header, entries


def _message_text(message):
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list) and all(isinstance(x, dict) and x.get("type") == "text"
                                         and isinstance(x.get("text"), str) for x in content):
        return "".join(x["text"] for x in content)
    return None


def _response_to(row, user_id, by_id):
    """Follow native ancestry, without crossing another user turn."""
    parent, visited = row.get("parentId"), set()
    while isinstance(parent, str) and parent in by_id and parent not in visited:
        if parent == user_id:
            return True
        visited.add(parent)
        previous = by_id[parent]
        if previous.get("type") == "message" and (previous.get("message") or {}).get("role") == "user":
            break
        parent = previous.get("parentId")
    return False


def _receipt(entries, entry):
    """Exact post-claim user entry and its own subsequent assistant response."""
    if not entry.get("attempt_id") or not isinstance(entry.get("pre_ids"), list):
        return None
    by_id = {r["id"]: r for r in entries}
    matches = [r for r in entries if r["id"] not in entry["pre_ids"] and r.get("type") == "message"
               and (r.get("message") or {}).get("role") == "user"
               and _message_text(r["message"]) == entry["payload"]]
    if len(matches) != 1:
        return None
    user = matches[0]
    for row in entries:
        if row["id"] in entry["pre_ids"] or row.get("type") != "message" or (row.get("message") or {}).get("role") != "assistant":
            continue
        if row["id"] and user["id"] and _response_to(row, user["id"], by_id):
            return user["id"], row["id"]
    return user["id"], None


class RpcProcess:
    """Bounded JSONL v1 client for an owned child, never a remote attach."""

    def __init__(self, executable, binding, cwd):
        self.cv = threading.Condition()
        self.ready = False
        self.failure = None
        self.pending = None
        self.response = None
        self.child = subprocess.Popen([executable, "--mode", "rpc", "--resume", str(_session_path(binding))],
                                      cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            while True:
                raw = self.child.stdout.readline(MAX_FRAME + 1)
                if not raw or len(raw) > MAX_FRAME or not raw.endswith(b"\n"):
                    raise ControllerError("RPC EOF or invalid bounded frame")
                frame = json.loads(raw)
                if not isinstance(frame, dict):
                    raise ControllerError("invalid RPC frame")
                with self.cv:
                    if frame.get("type") == "ready":
                        if self.ready or frame.get("protocolVersion") != 1:
                            raise ControllerError("unexpected RPC readiness/version")
                        self.ready = True
                    elif frame.get("type") == "response" and frame.get("id") == self.pending:
                        if self.response is None:
                            self.response = frame
                    self.cv.notify_all()
        except (OSError, ValueError, ControllerError) as exc:
            with self.cv:
                self.failure = str(exc)
                self.cv.notify_all()

    def _wait(self, predicate):
        end = time.monotonic() + RPC_TIMEOUT
        while not predicate():
            if self.failure:
                raise ControllerError(self.failure)
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise ControllerError("RPC response timeout; outcome uncertain")
            self.cv.wait(remaining)

    def request(self, command, *, request_id=None, **fields):
        with self.cv:
            self._wait(lambda: self.ready)
            if self.failure or self.child.poll() is not None:
                raise ControllerError("owned RPC process is unavailable")
            self.pending = request_id or uuid.uuid4().hex
            self.response = None
            request = json.dumps({"id": self.pending, "type": command, **fields}).encode() + b"\n"
        try:
            if len(request) > MAX_FRAME:
                raise ControllerError("RPC request exceeds bounded frame size")
            fd = self.child.stdin.fileno()
            os.set_blocking(fd, False)
            end = time.monotonic() + RPC_TIMEOUT
            remaining = memoryview(request)
            while remaining:
                timeout = end - time.monotonic()
                if timeout <= 0 or not select.select([], [fd], [], timeout)[1]:
                    raise ControllerError("RPC write timeout; outcome uncertain")
                try:
                    remaining = remaining[os.write(fd, remaining):]
                except BlockingIOError:
                    continue
            with self.cv:
                self._wait(lambda: self.response is not None)
                response = self.response
                if response.get("command") != command or response.get("success") is not True:
                    raise ControllerError("RPC command failed or did not correlate")
                return response.get("data")
        finally:
            with self.cv:
                self.pending = None
                self.response = None

    def state(self, binding):
        state = self.request("get_state")
        if (not isinstance(state, dict) or state.get("sessionId") != binding.session
                or state.get("sessionFile") != str(_session_path(binding))
                or type(state.get("isStreaming")) is not bool or type(state.get("isCompacting")) is not bool
                or type(state.get("queuedMessageCount")) is not int or state["queuedMessageCount"] < 0):
            raise ControllerError("RPC state does not establish exact native session and activity")
        if type(state.get("messageCount")) is not int or state["messageCount"] < 0:
            raise ControllerEvidenceError("native message count is missing or invalid")
        return state

    def stop(self):
        if self.child.stdin and not self.child.stdin.closed:
            self.child.stdin.close()
        try:
            code = self.child.wait(timeout=STOP_TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            raise ControllerError("owned controller did not confirm exit") from exc
        if self.child.stdout:
            self.child.stdout.close()
        self.reader.join(timeout=1)
        return code


class ControllerHost(HostAdapter):
    """Only the foreground supervisor uses this implementation directly."""

    adapter_id = ADAPTER

    def __init__(self, store, executable="omp"):
        self.store = store
        self.root = _private_dir(store.state_dir)
        self.executable = executable
        self.children = {}

    def _result(self, status, b, reason, *, message_id="", digest="", receipt=""):
        return DeliveryResult(status, b.binding_id, message_id=message_id, digest=digest,
                              receipt=receipt, target=b.native_id, reason=reason,
                              next_mover=NEXT if status in (DeliveryStatus.UNKNOWN, DeliveryStatus.REFUSED) else "")

    def _blocked(self, b, reason):
        return Observation(LivenessStatus.BLOCKED, b.binding_id, reason=reason, next_mover=NEXT)

    def _descriptor(self):
        namespace = "omp-controller:" + str(self.store.path.resolve())
        return {"endpoint": namespace, "instance": namespace, "transport": namespace}

    def _claim(self, b, authority, *, create=False):
        if not self.store.checks_relay_authority(authority, self._descriptor()["endpoint"]):
            return False
        registry = self.store._authority_store()
        claim = {"session": b.session, "native_url": b.native_url, "binding_id": b.binding_id,
                 "authority": authority}
        def reserve(d):
            claims = d.setdefault("controller_session_claims", {}) if create else d.get("controller_session_claims", {})
            for previous in claims.values():
                if previous["session"] == b.session or previous["native_url"] == b.native_url:
                    return previous == claim
            if create:
                claims[b.session] = claim
                return True
            return False
        return registry.transact(reserve, save=create)

    def _record(self, b):
        return self.store.transact(lambda d: d.get("controller_processes", {}).get(_key(b)), save=False)

    def _write(self, b, record):
        self.store.transact(lambda d: d.setdefault("controller_processes", {}).__setitem__(_key(b), record))

    def _current(self, requested, *, allow_retired=False):
        b = self.store.get_binding(requested.binding_id)
        if (b is None or requested.adapter_id != ADAPTER or b.adapter_id != ADAPTER
                or requested.generation != b.generation or not requested.session or requested.session != b.session
                or any(getattr(requested, k) and getattr(requested, k) != getattr(b, k)
                       for k in ("native_id", "native_url", "run", "actor", "governing_owner"))):
            raise ControllerError("wrong or stale exact controller binding/generation/session")
        if b.custody == "retired":
            if not allow_retired:
                raise ControllerError("controller writer retired")
            # Retirement preserves the exact prior custody receipt, but is no
            # longer a live verified binding. Only observation of its own
            # confirmed stop is allowed through this exception.
            if not self._confirmed_stop(b, self._record(b)):
                raise ControllerError("retired controller stop is not proven")
        elif not BindingStore._verified(b.to_dict()):
            raise ControllerError("controller native custody is not verified")
        if BindingStore._unresolved(b.to_dict()) or not self._claim(b, b.relay_authority):
            raise ControllerError("controller native custody is not verified")
        return b

    @staticmethod
    def _confirmed_stop(b, record):
        return bool(record and record.get("identity") == _identity(b)
                    and record.get("phase") == "stopped" and record.get("exit_code") == 0
                    and record.get("stop_receipt"))

    def _process(self, b):
        record = self._record(b)
        child = self.children.get(_key(b))
        if (not record or record.get("identity") != _identity(b) or record.get("phase") != "ready"
                or child is None or record.get("pid") != child.child.pid
                or record.get("supervisor_pid") != os.getpid() or child.child.poll() is not None):
            raise ControllerError("exact owned controller is not live in this supervisor; no implicit attach")
        return child, child.state(b)

    @staticmethod
    def _idle(state):
        return not (state["isStreaming"] or state["isCompacting"] or state["queuedMessageCount"])

    def _binary(self):
        path = shutil.which(self.executable)
        if not path:
            raise ControllerError("OMP executable is unavailable")
        path = str(Path(path).resolve(strict=True))
        p = subprocess.run([path, "--version"], capture_output=True, timeout=5, check=False, text=True)
        if p.returncode != 0 or not re.fullmatch(r"(?:omp(?:/|\s+))?17\.4\.0", p.stdout.strip()):
            raise ControllerError("OMP version must be exactly 17.4.0")
        return path

    def _launch(self, b, predecessor, *, previous=None):
        header, _ = _snapshot(b)
        executable = self._binary()
        if not _pid_gone(predecessor["pid"]):
            raise ControllerError("predecessor process is live or cannot be proven absent")
        record = {"identity": _identity(b), "phase": "launching", "supervisor_pid": os.getpid(),
                  "launch_id": uuid.uuid4().hex, "predecessor": predecessor,
                  "previous_launch": previous, "executable": executable, "at": time.time()}
        self._write(b, record)  # before any native process effect
        child = None
        try:
            # Recheck the trusted handoff's exact PID at the effect boundary.
            if not _pid_gone(predecessor["pid"]):
                raise ControllerError("predecessor no longer proven stopped")
            child = RpcProcess(executable, b, header["cwd"])
            self.children[_key(b)] = child
            record["pid"] = child.child.pid
            self._write(b, record)
            child.state(b)
            record.update(phase="ready", receipt=record["launch_id"], observed_at=time.time())
            self._write(b, record)
            return record
        except (ControllerError, OSError, ValueError, subprocess.SubprocessError) as exc:
            record.update(phase="blocked", reason=str(exc))
            if child is not None:
                try:
                    record["exit_code"] = child.stop()
                except (ControllerError, OSError):
                    pass
            self._write(b, record)
            raise ControllerError("controller launch not proven: " + str(exc)) from exc

    def start(self, binding, *, predecessor_pid=None, confirmed_by="", retirement_evidence="",
              changes_evidence="", confirmation_evidence=""):
        b = Binding.from_dict(binding.to_dict())
        with self.store.lifecycle_lock():
            try:
                old = self.store.get_binding(b.binding_id)
                if old and old.generation == b.generation and BindingStore._verified(old.to_dict()):
                    if _identity(old) != _identity(b):
                        raise ControllerError("start identity differs from established controller")
                    eff = self._current(b)
                    self._process(eff)
                    return self._result(DeliveryStatus.ACCEPTED, eff, "existing exact owned controller verified",
                                        receipt=self._record(eff)["receipt"])
                if (b.adapter_id != ADAPTER or not all((b.binding_id, b.run, b.actor, b.session, b.governing_owner))
                        or b.custody or b.owned or b.relay_authority or b.watermark
                        or type(b.generation) is not int
                        or b.generation != (old.generation + (old.custody == "retired") if old else 1)
                        or (old and old.custody != "retired" and _identity(old) != _identity(b))
                        or (old and any(getattr(old, k) != getattr(b, k) for k in ("adapter_id", "run", "actor", "governing_owner")))):
                    raise ControllerError("exact prepared assignment and consecutive retired predecessor required")
                if (confirmed_by != b.governing_owner or not all(isinstance(v, str) and v.strip() for v in
                        (retirement_evidence, changes_evidence, confirmation_evidence)) or not _pid_gone(predecessor_pid)):
                    raise ControllerError("trusted exact owner handoff and stopped predecessor PID required")
                predecessor_binding = old if old and old.custody == "retired" else None
                if old and predecessor_binding is None and b.generation > 1:
                    archived = self.store.transact(lambda d: d["retired_bindings"].get(
                        self.store._transfer_key(b.binding_id, b.generation - 1)), save=False)
                    if not archived:
                        raise ControllerError("prepared successor lacks its exact retired predecessor")
                    predecessor_binding = Binding.from_dict(archived)
                if predecessor_binding and predecessor_binding.session == b.session:
                    previous = self._record(predecessor_binding)
                    if (predecessor_binding.custody != "retired"
                            or not self._confirmed_stop(predecessor_binding, previous)
                            or previous.get("pid") != predecessor_pid
                            or predecessor_binding.native_url != b.native_url):
                        raise ControllerError("same-session successor requires the exact recorded stopped predecessor")
                if self._record(b):
                    raise ControllerError("prior controller launch has unresolved custody; no replacement")
                _snapshot(b)
                authority = self.store.claim_relay_authority(self._descriptor())
                if (not authority or (not old or old.custody == "retired") and not self.store.put_binding(b)
                        or not self.store.first_custody_ready(b)):
                    raise ControllerError("assignment, predecessor delivery or scheduler accounting is unresolved")
                if not self._claim(b, authority, create=True):
                    raise ControllerError("native session is reserved by another binding/store")
                prepared = self.store.get_binding(b.binding_id)
                pending = Binding.from_dict(prepared.to_dict())
                pending.relay_authority = authority
                pending.watermark["creation_intent"] = {"state": "pending", "target_id": b.native_id,
                                                        "url": b.native_url, "pre_ids": []}
                if not self.store._transition_binding(pending, prepared):
                    raise ControllerError("first custody gate refused controller launch")
                predecessor = {"pid": predecessor_pid, "session": b.session, "native_url": b.native_url,
                               "confirmed_by": confirmed_by, "retirement_evidence": retirement_evidence,
                               "changes_evidence": changes_evidence, "confirmation_evidence": confirmation_evidence}
                record = self._launch(pending, predecessor)
                verified = Binding.from_dict(pending.to_dict())
                verified.custody, verified.owned = "created", True
                verified.watermark.pop("creation_intent", None)
                verified.watermark["custody_verified"] = True
                if not self.store._transition_binding(verified, pending):
                    raise ControllerError("controller launch custody CAS refused; reconcile owned child")
                return self._result(DeliveryStatus.ACCEPTED, verified, "exact adapter-owned OMP RPC session verified",
                                    receipt=record["receipt"])
            except (ControllerError, OSError, ValueError, subprocess.SubprocessError) as exc:
                return self._result(DeliveryStatus.REFUSED if not self._record(b) else DeliveryStatus.UNKNOWN,
                                    b, str(exc))

    def _entries(self, b):
        return self.store.transact(lambda d: [e for e in d["journal"].values()
            if e.get("binding_id") == b.binding_id and e.get("generation") == b.generation
            and e.get("relay_version") == VERSION and e.get("attempt_id")], save=False)

    def _prior_result(self, b, entry):
        if not entry.get("receipt") or not entry.get("attempt_id"):
            raise ControllerError("settled controller receipt is incomplete")
        result = self._result(DeliveryStatus(entry["state"]), b, "durable exact prior receipt; no resend",
                              message_id=entry["message_id"], digest=entry["digest"], receipt=entry["receipt"])
        # Reconfirm persistence even if the earlier atomic replacement became
        # visible but its final directory fsync raised. The store's monotonic
        # settlement transaction leaves the original accepted receipt intact.
        key = self.store.journal_entry_key(b.binding_id, b.generation, entry["message_id"], entry["digest"])
        persisted = self.store.journal_result(key, result) if key is not None else None
        if (not persisted or persisted.get("attempt_id") != entry["attempt_id"]
                or persisted.get("state") != entry["state"] or persisted.get("receipt") != entry["receipt"]):
            raise ControllerError("prior delivery receipt could not be durably reconfirmed")
        return result

    def _journal_result(self, b, entry, status, reason, receipt=""):
        result = self._result(status, b, reason, message_id=entry["message_id"], digest=entry["digest"], receipt=receipt)
        key = self.store.journal_entry_key(b.binding_id, b.generation, entry["message_id"], entry["digest"])
        if key is None:
            raise ControllerError("exact delivery claim disappeared; settlement uncertain")
        persisted = self.store.journal_result(key, result)
        if not persisted or persisted.get("attempt_id") != entry["attempt_id"]:
            raise ControllerError("exact delivery settlement was not persisted")
        if persisted.get("state") != status.value or persisted.get("receipt") != receipt:
            # The journal's existing settled receipt is immutable. Return it
            # only if it belongs to this very attempt, never the proposed one.
            if persisted.get("state") in self.store.SETTLED_STATES and persisted.get("receipt"):
                return self._prior_result(b, persisted)
            raise ControllerError("delivery settlement not established in the journal")
        return result

    def _late_wake(self, b, entry, user, reply):
        """Record corroborating wake evidence, not a second settlement."""
        prior = json.loads(entry["receipt"])
        if (prior.get("session") != b.session or prior.get("generation") != b.generation
                or prior.get("attempt") != entry["attempt_id"] or prior.get("user_entry") != user
                or prior.get("assistant_entry") is not None):
            return
        receipt = json.dumps({**prior, "assistant_entry": reply}, sort_keys=True)
        key = self.store.journal_key(b.binding_id, b.generation, entry["message_id"], entry["digest"])
        def record(d):
            current = d["journal"].get(key)
            if (not current or current.get("attempt_id") != entry["attempt_id"]
                    or current.get("state") != "accepted" or current.get("receipt") != entry["receipt"]):
                raise ControllerError("accepted delivery changed before wake evidence was persisted")
            current.setdefault("controller_wake_evidence", {"receipt": receipt, "at": time.time()})
        self.store.transact(record)

    def _reconcile(self, b, entry, *, wait=0):
        settled = entry["state"] in self.store.SETTLED_STATES
        late = entry["state"] == "accepted" and not entry.get("controller_wake_evidence")
        if settled and not late:
            return self._prior_result(b, entry)
        def unresolved(reason):
            return self._prior_result(b, entry) if settled else self._journal_result(
                b, entry, DeliveryStatus.UNKNOWN, reason)
        record = self._record(b)
        if not record or record.get("identity") != _identity(b) or not record.get("pid"):
            return unresolved("no exact controller process receipt")
        try:
            child = self.children.get(_key(b))
            if child and child.child.poll() is None:
                self._process(b)
            elif not _pid_gone(record["pid"]):
                raise ControllerError("prior controller custody remains live or uncertain")
        except (ControllerError, OSError, ValueError):
            return unresolved("controller identity/custody uncertain; no resend")
        end, evidence = time.monotonic() + wait, None
        while True:
            try:
                _, rows = _snapshot(b)
                evidence = _receipt(rows, entry)
            except (ControllerError, OSError, ValueError, TypeError, AttributeError, KeyError):
                evidence = None
            if evidence and evidence[1] or time.monotonic() >= end:
                break
            time.sleep(.1)
        if settled:
            if late and evidence and evidence[1]:
                self._late_wake(b, entry, *evidence)
            return self._prior_result(b, entry)
        if evidence:
            user, reply = evidence
            receipt = json.dumps({"session": b.session, "generation": b.generation, "attempt": entry["attempt_id"],
                                  "user_entry": user, "assistant_entry": reply}, sort_keys=True)
            return self._journal_result(b, entry, DeliveryStatus.WOKEN if reply else DeliveryStatus.ACCEPTED,
                                        "exact durable native user entry" + (" and correlated assistant response" if reply else ""), receipt)
        return unresolved("submission not resolved in exact durable history; no resend")

    def deliver(self, binding, message_id, digest, text, mode="wake"):
        if mode != "wake":
            return unsupported(binding.binding_id, "controller deliver " + mode, message_id, digest)
        with self.store.lifecycle_lock():
            uncertain, journal_checked = False, False
            try:
                b = self._current(binding)
                if not message_id or not isinstance(text, str) or not text or hashlib.sha256(text.encode()).hexdigest() != digest:
                    raise ControllerError("nonempty exact message identity/payload digest required")
                # Failure to read an existing attempt is not affirmative
                # non-submission. Once a claim may exist, never say REFUSED
                # merely because recording or reading its outcome failed.
                uncertain = True
                old = self.store.journal_find(b.binding_id, b.generation, message_id)
                journal_checked = True
                if old:
                    if old.get("digest") != digest or old.get("logical_payload") != text:
                        uncertain = False
                        raise ControllerError("changed exact logical delivery payload")
                    return self._reconcile(b, old)
                uncertain = False
                child, state = self._process(b)
                if not self._idle(state) or self.store.has_unresolved_delivery(b.binding_id, b.generation):
                    raise ControllerError("controller busy or previous delivery unresolved; no submission")
                _, rows = _snapshot(b)
                attempt = uuid.uuid4().hex
                marker = "[otto-controller-delivery " + attempt + "]"
                payload = marker + "\n" + text
                if len(payload.encode()) > MAX_FRAME // 4:
                    raise ControllerError("controller payload exceeds bounded size")
                uncertain = True  # includes a claim write with uncertain commit
                claim = self.store.journal_claim(b.binding_id, b.generation, message_id, digest, marker,
                    payload=payload, logical_payload=text, pre_count=len(rows), pre_ids=[r["id"] for r in rows],
                    boundary_at=time.time(), attempt_id=attempt, relay_version=VERSION)
                entry = claim["entry"]
                if claim["outcome"] != "acquired":
                    if claim["outcome"] == "conflict":
                        uncertain = False
                        raise ControllerError("logical message conflict")
                    return self._reconcile(b, entry)
                try:
                    # No retry of this native command, including after a lost response.
                    child.request("prompt", request_id=attempt, message=payload)
                except (ControllerError, OSError, ValueError):
                    pass
                return self._reconcile(b, entry, wait=DELIVERY_TIMEOUT)
            except (ControllerError, OSError, ValueError) as exc:
                status = (DeliveryStatus.UNKNOWN if uncertain or (not journal_checked
                          and isinstance(exc, (OSError, ValueError))) else DeliveryStatus.REFUSED)
                return self._result(status, binding, str(exc), message_id=message_id, digest=digest)

    def reconcile(self, binding, message_id, digest):
        with self.store.lifecycle_lock():
            uncertain = False
            try:
                b = self._current(binding)
                uncertain = True
                entry = self.store.journal_get(b.binding_id, message_id, digest, b.generation)
                if not entry:
                    uncertain = False
                    raise ControllerError("no exact delivery claim")
                return self._reconcile(b, entry)
            except (ControllerError, OSError, ValueError) as exc:
                status = DeliveryStatus.UNKNOWN if uncertain or isinstance(exc, (OSError, ValueError)) else DeliveryStatus.REFUSED
                return self._result(status, binding, str(exc), message_id=message_id, digest=digest)

    def _current_outcome(self, b, entries, messages):
        """Attribute a declaration only to the latest exact durable user turn.

        RPC messages lack durable entry IDs. Cross-check their complete
        ordered message view with stable native history, then prove the
        latest user belongs to a settled claim in this binding generation
        and that the final assistant is its descendant. Prior-generation
        transcript text is not current-generation activity.
        """
        native = [r for r in entries if r.get("type") == "message"]
        if (not isinstance(messages, list) or not native or len(native) != len(messages)
                or any(not isinstance(m, dict) or not isinstance(r.get("message"), dict)
                       or not r["id"] or m.get("role") != r["message"].get("role")
                       or m.get("content") != r["message"].get("content")
                       for r, m in zip(native, messages))):
            return None
        response = native[-1]
        if response["message"].get("role") != "assistant":
            return None
        user = next((r for r in reversed(native[:-1]) if r["message"].get("role") == "user"), None)
        if not user or not _response_to(response, user["id"], {r["id"]: r for r in entries}):
            return None
        for entry in self._entries(b):
            if entry.get("state") not in ("accepted", "woken") or not entry.get("receipt"):
                continue
            receipt = json.loads(entry["receipt"])
            if (receipt.get("session") == b.session and receipt.get("generation") == b.generation
                    and receipt.get("attempt") == entry["attempt_id"] and receipt.get("user_entry") == user["id"]
                    and _message_text(user["message"]) == entry["payload"]
                    and isinstance(entry.get("pre_ids"), list) and user["id"] not in entry["pre_ids"]
                    and response["id"] not in entry["pre_ids"]):
                return final_status_line(_message_text(response["message"]) or "")
        return None

    def observe(self, binding):
        with self.store.lifecycle_lock():
            try:
                b = self._current(binding, allow_retired=True)
                record = self._record(b)
                if self._confirmed_stop(b, record):
                    return Observation(LivenessStatus.STOPPED, b.binding_id, reason="owned RPC child exited with confirmed stop receipt")
                child, state = self._process(b)
                if state["isStreaming"] or state["isCompacting"]:
                    return Observation(LivenessStatus.RUNNING, b.binding_id, controller_heartbeat_at=time.time(),
                                       reason="exact native controller reports active work")
                if self.store.has_unresolved_delivery(b.binding_id, b.generation):
                    return self._blocked(b, "exact delivery custody unresolved; reconcile without resubmitting")
                try:
                    before = _snapshot(b)
                    messages = child.request("get_messages")
                    again = child.state(b)
                    after = _snapshot(b)
                    messages = messages.get("messages") if isinstance(messages, dict) else None
                    if (not self._idle(state) or not self._idle(again) or before != after
                            or not isinstance(messages, list)
                            or len(messages) != state["messageCount"] or len(messages) != again["messageCount"]):
                        raise ControllerEvidenceError("native activity changed or was incomplete during observation")
                    parsed = self._current_outcome(b, after[1], messages)
                except (ControllerError, OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
                    # No terminal assertion (or new heartbeat) from unstable
                    # evidence. An exact process receipt alone isn't a turn.
                    return Observation(LivenessStatus.UNKNOWN, b.binding_id, reason=str(exc), next_mover=NEXT)
                if parsed:
                    status, line = parsed
                    return Observation(LivenessStatus(status.lower()), b.binding_id, controller_heartbeat_at=time.time(),
                                       terminal_outcome=status, reason=line,
                                       next_mover=NEXT if status == "BLOCKED" else "")
                return Observation(LivenessStatus.UNKNOWN, b.binding_id, controller_heartbeat_at=time.time(),
                                   reason="exact controller is idle; no current declared outcome", next_mover=NEXT)
            except ControllerEvidenceError as exc:
                return Observation(LivenessStatus.UNKNOWN, binding.binding_id, reason=str(exc), next_mover=NEXT)
            except (ControllerError, OSError, ValueError) as exc:
                return self._blocked(binding, str(exc))

    def heartbeat(self, binding, store):
        # Hold the lifecycle lock across observation and heartbeat write so
        # a stale generation cannot stamp its successor's activity.
        with self.store.lifecycle_lock():
            obs = self.observe(binding)
            if obs.controller_heartbeat_at is not None:
                self.store.record_heartbeat(binding.binding_id, obs.controller_heartbeat_at)
            return obs

    def identity(self, binding, nonce):
        """Read fresh identity of an already-owned child; does not authorize dispatch."""
        try:
            if not isinstance(nonce, str) or str(uuid.UUID(nonce)) != nonce:
                raise ValueError("noncanonical identity nonce")
        except (ValueError, AttributeError) as exc:
            raise ControllerError("canonical identity nonce required") from exc
        with self.store.lifecycle_lock():
            b = self._current(binding)
            if (type(binding.generation) is not int or not all(_identity(binding).values())
                    or _identity(binding) != _identity(b)):
                raise ControllerError("complete exact identity binding required")
            child, _state = self._process(b)  # correlated get_state, exact session and file
            record = self._record(b)
            if (not record or not record.get("launch_id") or record.get("receipt") != record["launch_id"]
                    or record.get("supervisor_pid") != os.getpid() or record.get("pid") != child.child.pid
                    or record.get("identity") != _identity(b) or record.get("phase") != "ready"
                    or child.child.poll() is not None):
                raise ControllerError("owned controller changed during identity read")
            return {"nonce": nonce, "binding_id": b.binding_id, "run": b.run, "actor": b.actor,
                    "generation": b.generation, "session": b.session, "pid": child.child.pid,
                    "launch_id": record["launch_id"], "live": True}

    def stop(self, binding):
        with self.store.lifecycle_lock():
            try:
                b = self._current(binding)
                record = self._record(b)
                if record and record.get("phase") == "stopped" and record.get("identity") == _identity(b):
                    return self._result(DeliveryStatus.ACCEPTED, b, "confirmed prior owned-process stop", receipt=record["stop_receipt"])
                if record and record.get("phase") == "stopping":
                    child = self.children.get(_key(b))
                    if (child is None or child.child.pid != record.get("pid")
                            or record.get("identity") != _identity(b)
                            or record.get("supervisor_pid") != os.getpid()):
                        raise ControllerError("unconfirmed stop has no exact owned process receipt")
                else:
                    child, state = self._process(b)
                    if not self._idle(state) or self.store.has_unresolved_delivery(b.binding_id, b.generation):
                        return self._result(DeliveryStatus.REFUSED, b, "active work or unresolved delivery; stop refused")
                    record["phase"] = "stopping"
                    self._write(b, record)
                code = child.stop()
                if code != 0:
                    raise ControllerError("owned controller exit was not clean")
                record.update(phase="stopped", exit_code=code, stop_receipt=uuid.uuid4().hex, stopped_at=time.time())
                self._write(b, record)
                return self._result(DeliveryStatus.ACCEPTED, b, "owned RPC stdin closed and exact child exited cleanly",
                                    receipt=record["stop_receipt"])
            except (ControllerError, OSError, ValueError) as exc:
                return self._result(DeliveryStatus.UNKNOWN, binding, str(exc))

    def recover(self, binding, *, kind="crash", cap=3):
        with self.store.lifecycle_lock():
            try:
                b = self._current(binding)
                record = self._record(b)
                if kind != "crash" or not record or record.get("identity") != _identity(b) or record.get("phase") != "ready":
                    raise ControllerError("no evidenced crash recovery of this exact controller; deliberate stop is not restartable")
                child = self.children.get(_key(b))
                if (child and child.child.poll() is None) or not _pid_gone(record.get("pid")):
                    raise ControllerError("prior exact controller still live or exit uncertain; no replacement")
                if child is not None:
                    # A reaped child still owns pipe descriptors. Close those
                    # before replacing its handle; never signal a foreign PID.
                    child.stop()
                if record.get("supervisor_pid") != os.getpid() and not _pid_gone(record.get("supervisor_pid")):
                    raise ControllerError("prior supervisor still live or uncertain")
                if self.store.has_unresolved_delivery(b.binding_id, b.generation):
                    raise ControllerError("delivery custody unresolved; reconcile before recovery")
                _snapshot(b)
                self._binary()
                budget = RestartBudget(self.store, cap)
                budget.ensure(b.binding_id)
                if not budget.can_restart(b.binding_id):
                    raise ControllerError("automatic controller restart cap exhausted")
                budget.record(b.binding_id, "crash")
                new = self._launch(b, {"pid": record["pid"], "session": b.session,
                    "native_url": b.native_url, "prior_receipt": record["receipt"]}, previous=record)
                return (Observation(LivenessStatus.STARTING, b.binding_id, reason="same exact native session reopened after proven prior process exit"),
                        self._result(DeliveryStatus.ACCEPTED, b, "exact owned controller restart verified", receipt=new["receipt"]))
            except (ControllerError, OSError, ValueError, subprocess.SubprocessError) as exc:
                return self._blocked(binding, str(exc)), self._result(DeliveryStatus.REFUSED, binding, str(exc))

    def capabilities(self, binding):
        caps = super().capabilities(binding)
        with self.store.lifecycle_lock():
            try:
                b = self._current(binding)
                record = self._record(b)
                if record and record.get("phase") == "stopped":
                    caps["stop"].supported, caps["stop"].evidence = True, record["stop_receipt"]
                    caps["stop"].evidence_at = record["stopped_at"]
                    return caps
                self._process(b)
                for name in ("start", "observe"):
                    caps[name].supported, caps[name].evidence = True, record["receipt"]
                    caps[name].evidence_at = record["observed_at"]
                wake = self.store.delivery_evidence(b.binding_id, b.generation, "woken", VERSION)
                if not wake:
                    wake = next((e["controller_wake_evidence"] for e in reversed(self._entries(b))
                                 if e.get("state") == "accepted" and e.get("controller_wake_evidence")), None)
                if wake:
                    caps["wake"].supported, caps["wake"].evidence = True, wake["receipt"]
                    caps["wake"].evidence_at = wake["at"]
            except (ControllerError, OSError, ValueError):
                pass
        caps["schedule"].detail = "declaration planning and durable accounting only; native scheduling unsupported"
        return caps

    def schedule(self, binding, slot, installed=None):
        from .schedule import schedule_result
        with self.store.lifecycle_lock():
            b = self._current(binding)
            self._process(b)
            recorded, disposition = self.store.schedule_diagnosis_frontier(b.binding_id, b.generation, installed)
            b.created_at = self.store.schedule_assignment_inception(b.binding_id, b.generation) or b.created_at
            result = schedule_result(b, slot, installed, recorded=recorded, disposition=disposition)
            installation = result["installation"]
            installation["coverage"] = self.store.schedule_coverage(b.binding_id, b.generation)
            conflict = (self.store.schedule_readback_conflict(b.binding_id, b.generation, installed)
                        if installation["status"] == "match" else self.store.schedule_accounting_issue(b.binding_id, b.generation))
            if conflict:
                installation.setdefault("historical_status", installation["status"])
                installation.update(status="unknown", reason=conflict)
            return result


def _wire_read(stream):
    line = stream.readline(MAX_FRAME + 1)
    if not line or len(line) > MAX_FRAME or not line.endswith(b"\n"):
        raise ControllerError("invalid bounded controller IPC frame")
    value = json.loads(line)
    if not isinstance(value, dict):
        raise ControllerError("invalid controller IPC object")
    return value


def _wire_write(stream, value):
    frame = json.dumps(value, ensure_ascii=True).encode() + b"\n"
    if len(frame) > MAX_FRAME:
        raise ControllerError("controller IPC response exceeds bounded frame")
    stream.write(frame)
    stream.flush()


def serve_controller(store, executable="omp"):
    """Foreground, local-only supervisor; no session is started on service startup.

    A lock held for the life of this process makes another supervisor for the
    same store refuse. The private socket is removed only while holding it.
    No arbitrary native command or remote socket is offered.
    """
    root = _private_dir(store.state_dir)
    path = root / "controller.sock"
    fd = os.open(root / "controller.serve.lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ControllerError("another controller supervisor owns this store") from exc
        if path.exists() or path.is_symlink():
            st = path.lstat()
            if not stat.S_ISSOCK(st.st_mode) or st.st_uid != os.getuid():
                raise ControllerError("refusing to remove a non-owned controller socket")
            path.unlink()
        core = ControllerHost(store, executable)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(path))
            path.chmod(0o600)
            server.listen(8)
            try:
                while True:
                    conn, _ = server.accept()
                    with conn:
                        conn.settimeout(60)
                        stop_server = False
                        try:
                            with conn.makefile("rwb") as stream:
                                try:
                                    req = _wire_read(stream)
                                    op = req.get("op")
                                    if op == "shutdown":
                                        with store.lifecycle_lock():
                                            if any(c.child.poll() is None for c in core.children.values()):
                                                raise ControllerError("stop all owned controllers before supervisor teardown")
                                            records = store.transact(lambda d: list(d.get("controller_processes", {}).values()), save=False)
                                            if any(r.get("phase") != "stopped" and not _pid_gone(r.get("pid"))
                                                   for r in records):
                                                raise ControllerError("a prior controller process may still exist; teardown is not proven")
                                        response, stop_server = {"ok": True, "result": True}, True
                                    else:
                                        if op == "identity" and (not isinstance(req.get("binding"), dict)
                                                or not {"binding_id", "adapter_id", "generation", "run", "actor",
                                                        "session", "governing_owner", "native_id", "native_url"}
                                                <= req["binding"].keys()):
                                            raise ControllerError("complete exact identity binding required")
                                        b = Binding.from_dict(req["binding"])
                                        args = req.get("args", {})
                                        if not isinstance(args, dict):
                                            raise ControllerError("invalid controller arguments")
                                        if op == "start":
                                            value = core.start(b, **args).to_dict()
                                        elif op == "deliver":
                                            value = core.deliver(b, **args).to_dict()
                                        elif op == "reconcile":
                                            value = core.reconcile(b, **args).to_dict()
                                        elif op == "observe":
                                            value = core.observe(b).to_dict()
                                        elif op == "heartbeat":
                                            value = core.heartbeat(b, store).to_dict()
                                        elif op == "identity":
                                            value = core.identity(b, **args)
                                        elif op == "stop":
                                            value = core.stop(b).to_dict()
                                        elif op == "recover":
                                            obs, result = core.recover(b, **args)
                                            value = [obs.to_dict(), result.to_dict()]
                                        elif op == "capabilities":
                                            value = {k: v.to_dict() for k, v in core.capabilities(b).items()}
                                        elif op == "schedule":
                                            value = core.schedule(b, **args)
                                        else:
                                            raise ControllerError("unsupported controller operation")
                                        response = {"ok": True, "result": value}
                                except (ControllerError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                                    response = {"ok": False, "error": str(exc)}
                                _wire_write(stream, response)
                        except (OSError, ControllerError):
                            # A disconnected client never triggers another effect.
                            pass
                    if stop_server:
                        return
            finally:
                path.unlink(missing_ok=True)
                # Explicit teardown normally has no live child. On unexpected
                # supervisor exit, closing our own stdin is not a stop receipt.
                for child in core.children.values():
                    try:
                        child.stop()
                    except (ControllerError, OSError):
                        pass


class OmpControllerAdapter(HostAdapter):
    """Production client for the local foreground supervisor, not a fake wake."""

    adapter_id = ADAPTER

    def __init__(self, *, store=None):
        self.store = store

    def _call(self, op, binding=None, **args):
        if self.store is None:
            raise ControllerError("durable controller state directory required")
        path = _private_dir(self.store.state_dir) / "controller.sock"
        st = path.lstat()
        if not stat.S_ISSOCK(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ControllerError("untrusted local controller socket")
        request = {"op": op, "args": args}
        if binding is not None:
            request["binding"] = binding.to_dict()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(60)
            conn.connect(str(path))
            with conn.makefile("rwb") as stream:
                _wire_write(stream, request)
                response = _wire_read(stream)
        if response.get("ok") is not True:
            raise ControllerError(response.get("error") or "controller refused operation")
        return response["result"]

    @staticmethod
    def _delivery(data):
        return DeliveryResult(**{**data, "status": DeliveryStatus(data["status"])})

    @staticmethod
    def _observation(data):
        return Observation(**{**data, "status": LivenessStatus(data["status"])})

    def _deliver_call(self, op, binding, **args):
        try:
            return self._delivery(self._call(op, binding, **args))
        except (ControllerError, OSError, ValueError, KeyError) as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  message_id=args.get("message_id", ""), digest=args.get("digest", ""),
                                  reason=str(exc), next_mover=NEXT)

    def start(self, binding, **handoff):
        result = self._deliver_call("start", binding, **handoff)
        if result.status == DeliveryStatus.ACCEPTED:
            current = self.store.get_binding(binding.binding_id)
            if current and _identity(current) == _identity(binding):
                binding.owned, binding.custody = current.owned, current.custody
        return result

    def deliver(self, binding, message_id, digest, text, mode="wake"):
        return self._deliver_call("deliver", binding, message_id=message_id, digest=digest, text=text, mode=mode)

    def reconcile(self, binding, message_id, digest):
        return self._deliver_call("reconcile", binding, message_id=message_id, digest=digest)

    def stop(self, binding):
        return self._deliver_call("stop", binding)

    def _observe_call(self, op, binding):
        try:
            return self._observation(self._call(op, binding))
        except (ControllerError, OSError, ValueError, KeyError) as exc:
            return Observation(LivenessStatus.BLOCKED, binding.binding_id, reason=str(exc), next_mover=NEXT)

    def observe(self, binding):
        return self._observe_call("observe", binding)

    def heartbeat(self, binding, store):
        return self._observe_call("heartbeat", binding)

    def identity(self, binding, nonce):
        result = self._call("identity", binding, nonce=nonce)
        expected = {"nonce": nonce, "binding_id": binding.binding_id, "run": binding.run,
                    "actor": binding.actor, "generation": binding.generation, "session": binding.session}
        if (not isinstance(result, dict) or set(result) != set(expected) | {"pid", "launch_id", "live"}
                or any(result.get(k) != v for k, v in expected.items())
                or type(result.get("generation")) is not int or result.get("live") is not True
                or type(result.get("pid")) is not int or result["pid"] <= 0
                or not isinstance(result.get("launch_id"), str)
                or not re.fullmatch(r"[0-9a-f]{32}", result["launch_id"])):
            raise ControllerError("identity response does not match the exact request")
        return result

    def recover(self, binding, *, kind="crash", cap=3):
        try:
            obs, result = self._call("recover", binding, kind=kind, cap=cap)
            return self._observation(obs), self._delivery(result)
        except (ControllerError, OSError, ValueError, KeyError) as exc:
            return (Observation(LivenessStatus.BLOCKED, binding.binding_id, reason=str(exc), next_mover=NEXT),
                    DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id, reason=str(exc), next_mover=NEXT))

    def capabilities(self, binding):
        from .base import Capability
        try:
            return {k: Capability(**v) for k, v in self._call("capabilities", binding).items()}
        except (ControllerError, OSError, ValueError, KeyError):
            return super().capabilities(binding)

    def schedule(self, binding, slot, installed=None):
        try:
            return self._call("schedule", binding, slot=slot, installed=installed)
        except (ControllerError, OSError) as exc:
            raise ValueError(str(exc)) from exc

    def shutdown(self):
        return self._call("shutdown")
