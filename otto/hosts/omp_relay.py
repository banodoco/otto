"""OMP browser-relay host adapter (HB-3, HB-1 section 6).

The relay daemon (default http://127.0.0.1:9224) bridges a Chrome
extension to local CDP clients. This adapter drives it over the relay's
HTTP discovery endpoints plus a minimal stdlib websocket CDP client:
it creates background tabs it owns, adopts recorded conversation tabs
only after exact URL custody checks, journals a stable marker before
sending, and verifies acceptance by reading the target back.

Evidenced capabilities only: start (create or exactly-adopt a tab),
wake/resume (send into the recorded tab and verify), observe,
stop (only tabs this adapter created, confirmed by the relay), and
heartbeat bookkeeping. Queue, interrupt, schedule and artifacts are
not evidenced for this host and report unsupported.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import socket
import struct
import time
import urllib.error
import urllib.request
from pathlib import Path

from .base import (Binding, BindingStore, Capability, CapabilityName,
                   DeliveryResult, DeliveryStatus, HostAdapter,
                   LivenessStatus, Observation, RestartBudget, unsupported)

DEFAULT_BASE_URL = "http://127.0.0.1:9224"


class RelayUnavailable(RuntimeError):
    pass


class _WebSocket:
    """Minimal client websocket sufficient for CDP JSON messages."""

    def __init__(self, url: str, timeout: float = 15.0):
        hostport, path = url.split("://", 1)[1].split("/", 1)
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection((host, int(port or 80)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RelayUnavailable("websocket closed during handshake")
            buf += chunk
        head, self._pending = buf.split(b"\r\n\r\n", 1)
        if b"101" not in head.splitlines()[0]:
            raise RelayUnavailable(f"websocket handshake failed: {head[:120]!r}")

    def _send_frame(self, payload: bytes, opcode: int = 1):
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        n = len(payload)
        if n < 126:
            hdr = struct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 65536:
            hdr = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            hdr = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        self.sock.sendall(hdr + mask + masked)

    def _recv_msg(self) -> bytes:
        payload = b""
        while True:
            while len(self._pending) < 2:
                self._pending += self.sock.recv(65536)
            b0, b1 = self._pending[0], self._pending[1]
            self._pending = self._pending[2:]
            fin, opcode, ln = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
            if ln == 126:
                while len(self._pending) < 2:
                    self._pending += self.sock.recv(65536)
                ln = struct.unpack("!H", self._pending[:2])[0]
                self._pending = self._pending[2:]
            elif ln == 127:
                while len(self._pending) < 8:
                    self._pending += self.sock.recv(65536)
                ln = struct.unpack("!Q", self._pending[:8])[0]
                self._pending = self._pending[8:]
            while len(self._pending) < ln:
                self._pending += self.sock.recv(65536)
            frame, self._pending = self._pending[:ln], self._pending[ln:]
            if opcode == 9:
                self._send_frame(frame, opcode=10)
                continue
            if opcode in (10, 8):
                continue
            payload += frame
            if fin:
                return payload

    def call(self, method: str, params: dict | None = None,
             session_id: str | None = None, _id=[0]) -> dict:
        _id[0] += 1
        msg: dict = {"id": _id[0], "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        self._send_frame(json.dumps(msg).encode())
        deadline = time.time() + 30
        while time.time() < deadline:
            got = json.loads(self._recv_msg())
            if got.get("id") == _id[0]:
                if "error" in got:
                    raise RelayUnavailable(f"{method}: {got['error']}")
                return got.get("result", {})
        raise RelayUnavailable(f"{method}: timed out")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class RelayBackend:
    """Backend protocol; tests substitute a fake with the same surface."""

    def version(self) -> dict:
        raise NotImplementedError

    def list_targets(self) -> list[dict]:
        raise NotImplementedError

    def create_target(self, url: str) -> str:
        raise NotImplementedError

    def close_target(self, target_id: str) -> bool:
        raise NotImplementedError

    def send_text(self, target_id: str, text: str) -> None:
        raise NotImplementedError

    def read_text(self, target_id: str) -> str:
        raise NotImplementedError

    def activation_seen(self, target_id: str, marker: str) -> bool:
        raise NotImplementedError

    def history_entries(self, target_id: str) -> list:
        """Submitted user-message entries only (composer/page text excluded).

        Backends that only implement read_text fall back to the whole
        visible text as a single entry; evidenced backends override this
        with the target's actual submitted-message history.
        """
        return [self.read_text(target_id)]

    def activation_for(self, target_id: str, marker: str) -> bool:
        """A new turn correlated to this delivery: an assistant entry that
        follows the submitted entry containing ``marker``. A stop button
        or other page activity alone is not correlated evidence."""
        entries = self.history_entries(target_id)
        seen_marker = False
        for entry in entries:
            if isinstance(entry, dict):
                role, text = entry.get("role", ""), entry.get("text", "")
            else:
                role, text = "", str(entry)
            if not seen_marker and marker in text:
                seen_marker = True
                continue
            if seen_marker and role == "assistant" and text.strip():
                return True
        # Marker seen but no following assistant entry (or history carries
        # no roles): no correlated activation evidence.
        return False


class CdpRelayBackend(RelayBackend):
    def __init__(self, base_url: str = DEFAULT_BASE_URL):
        self.base_url = base_url.rstrip("/")

    def _get(self, path: str):
        try:
            with urllib.request.urlopen(self.base_url + path, timeout=10) as r:
                return json.loads(r.read())
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise RelayUnavailable(f"relay {path}: {exc}") from exc

    def version(self) -> dict:
        return self._get("/json/version")

    def list_targets(self) -> list[dict]:
        return [t for t in self._get("/json/list") if t.get("type") == "page"]

    def _browser_ws(self) -> _WebSocket:
        return _WebSocket(self.version()["webSocketDebuggerUrl"])

    def create_target(self, url: str) -> str:
        ws = self._browser_ws()
        try:
            return ws.call("Target.createTarget",
                           {"url": url, "background": True})["targetId"]
        finally:
            ws.close()

    def close_target(self, target_id: str) -> bool:
        ws = self._browser_ws()
        try:
            return bool(ws.call("Target.closeTarget",
                                {"targetId": target_id}).get("success"))
        finally:
            ws.close()

    def _page_session(self, ws: _WebSocket, target_id: str) -> str:
        return ws.call("Target.attachToTarget",
                       {"targetId": target_id, "flatten": True})["sessionId"]

    def _evaluate(self, ws, session_id, expression):
        result = ws.call("Runtime.evaluate",
                         {"expression": expression, "returnByValue": True},
                         session_id=session_id)
        return result.get("result", {}).get("value")

    def read_text(self, target_id: str) -> str:
        ws = self._browser_ws()
        try:
            sid = self._page_session(ws, target_id)
            value = self._evaluate(ws, sid, "document.body ? document.body.innerText : ''")
            return value if isinstance(value, str) else ""
        finally:
            ws.close()

    def send_text(self, target_id: str, text: str) -> None:
        ws = self._browser_ws()
        try:
            sid = self._page_session(ws, target_id)
            focused = self._evaluate(ws, sid, (
                "(() => { const el = document.querySelector('#prompt-textarea, "
                "textarea, [contenteditable], [role=textbox]'); "
                "if (!el) return false; el.focus(); return true; })()"))
            if not focused:
                raise RelayUnavailable("no composer/focusable input on target")
            ws.call("Input.insertText", {"text": text}, session_id=sid)
            ws.call("Input.dispatchKeyEvent",
                    {"type": "keyDown", "key": "Enter", "code": "Enter",
                     "windowsVirtualKeyCode": 13}, session_id=sid)
            ws.call("Input.dispatchKeyEvent",
                    {"type": "keyUp", "key": "Enter", "code": "Enter",
                     "windowsVirtualKeyCode": 13}, session_id=sid)
        finally:
            ws.close()

    def activation_seen(self, target_id: str, marker: str) -> bool:
        ws = self._browser_ws()
        try:
            sid = self._page_session(ws, target_id)
            value = self._evaluate(ws, sid, (
                "(() => { const b = document.querySelector("
                "'button[data-testid*=stop], button[aria-label*=Stop]'); "
                "return !!b; })()"))
            return bool(value)
        except RelayUnavailable:
            return False
        finally:
            ws.close()

    def history_entries(self, target_id: str) -> list:
        """Submitted messages only: user/assistant history entries.

        The composer (textarea/contenteditable) is never read here, so
        unsubmitted draft text cannot masquerade as an accepted message.
        """
        ws = self._browser_ws()
        try:
            sid = self._page_session(ws, target_id)
            value = self._evaluate(ws, sid, (
                "(() => [...document.querySelectorAll("
                "'[data-message-author-role]')].map(e => ({"
                "role: e.getAttribute('data-message-author-role') || '', "
                "text: e.innerText || ''})))()"))
            if not isinstance(value, list):
                return []
            return [e for e in value if isinstance(e, dict)]
        finally:
            ws.close()

    def activation_for(self, target_id: str, marker: str) -> bool:
        """True only when an assistant entry follows the submitted user
        entry containing ``marker`` (a new turn answering that delivery)."""
        try:
            entries = self.history_entries(target_id)
        except RelayUnavailable:
            return False
        seen = False
        for entry in entries:
            if not seen and marker in entry.get("text", ""):
                seen = True
                continue
            if seen and entry.get("role") == "assistant" \
                    and entry.get("text", "").strip():
                return True
        return False


def marker_for(message_id: str, digest: str) -> str:
    return f"[otto-delivery {message_id} {digest}]"


TERMINAL_RE = re.compile(r"RUN-STATUS:\s*(DONE|BLOCKED|WAITING|RUNNING)", re.I)


class OmpRelayAdapter(HostAdapter):
    adapter_id = "omp-relay"

    def __init__(self, backend: RelayBackend | None = None,
                 store: BindingStore | None = None):
        self.backend = backend or CdpRelayBackend()
        self.store = store

    # -- custody -------------------------------------------------------
    def _effective(self, binding: Binding):
        """Resolve the authoritative binding for an operation.

        Returns ``(effective, error)``. When the store holds this binding,
        its generation/native identity is authoritative: a stale
        generation or a conflicting native id refuses, and the recorded
        native id/URL are synced back onto the caller's object. Without a
        stored binding the caller's object stands as recorded.
        """
        if self.store is None or not binding.binding_id:
            return binding, ""
        persisted = self.store.get_binding(binding.binding_id)
        if persisted is None:
            return binding, ""
        if binding.generation != persisted.generation:
            return persisted, (f"stale binding generation {binding.generation}; "
                               f"active generation is {persisted.generation}")
        if binding.native_id and persisted.native_id \
                and binding.native_id != persisted.native_id:
            return persisted, ("binding native id conflicts with the recorded "
                               "native id; unauthorized rebinding refused")
        for name in ("native_id", "native_url", "owned", "custody", "run",
                     "actor", "session"):
            value = getattr(persisted, name)
            if value or name in ("owned",):
                setattr(binding, name, value)
        return binding, ""

    def _other_owner(self, binding_id: str, native_id: str):
        if self.store is None or not native_id:
            return None
        for other in self.store.all_bindings():
            if other.binding_id != binding_id and other.native_id == native_id \
                    and other.custody != "retired":
                return other.binding_id
        return None

    def _landing_establishment(self, binding: Binding, current_url: str) -> bool:
        """A created tab at a host-root launch URL may establish its
        conversation URL on the same host (path /c/...). Any other URL
        change is outside custody and is never refreshed."""
        if not binding.owned or binding.custody != "created":
            return False
        from urllib.parse import urlparse
        recorded = urlparse(binding.native_url)
        current = urlparse(current_url)
        return (recorded.path in ("", "/")
                and recorded.scheme == current.scheme
                and recorded.netloc == current.netloc
                and current.path.startswith("/c/")
                and len(current.path) > 3)

    def _custody_check(self, binding: Binding, targets):
        """Exact custody check. Returns ``(target, "")`` or ``(None, reason)``.

        Enforces: not retired; recorded native id present; recorded URL
        exact (sole narrow exception: same-host conversation establishment
        for an adapter-created root tab, persisted on establishment);
        no other active binding owns the tab; URL-only matches must be
        unique. Never guesses and never refreshes to an arbitrary URL.
        """
        if binding.custody == "retired":
            return None, "binding is retired"
        if binding.native_id:
            matches = [t for t in targets if t.get("id") == binding.native_id]
            if not matches:
                return None, "recorded native target is absent from the relay"
            if len(matches) > 1:
                return None, "ambiguous native target matches"
            target = matches[0]
            current = target.get("url") or ""
            if binding.native_url and current != binding.native_url:
                if current and self._landing_establishment(binding, current):
                    binding.native_url = current
                    self._persist(binding)
                else:
                    return None, (f"target navigated outside recorded custody "
                                  f"(recorded {binding.native_url!r}, now {current!r})")
            owner = self._other_owner(binding.binding_id, binding.native_id)
            if owner is not None:
                return None, f"tab is owned by another active binding ({owner})"
            return target, ""
        if not binding.native_url:
            return None, "no recorded native id or URL"
        candidates = [t for t in targets if t.get("url") == binding.native_url]
        if not candidates:
            return None, "no target at the recorded URL"
        if len(candidates) > 1:
            return None, "ambiguous: multiple targets at the recorded URL"
        owner = self._other_owner(binding.binding_id, candidates[0].get("id", ""))
        if owner is not None:
            return None, f"tab is owned by another active binding ({owner})"
        return candidates[0], ""

    def _custody_target(self, binding: Binding, targets) -> dict | None:
        target, _ = self._custody_check(binding, targets)
        return target

    def _probe(self):
        version = self.backend.version()
        targets = self.backend.list_targets()
        return version, targets

    def capabilities(self, binding: Binding) -> dict[str, Capability]:
        caps = {name.value: Capability(name.value, False,
                                       detail="no evidence for this binding")
                for name in CapabilityName}
        try:
            version, targets = self._probe()
        except RelayUnavailable as exc:
            for c in caps.values():
                c.detail = f"relay unavailable: {exc}"
            return caps
        now = time.time()
        browser = str(version.get("Browser", "unknown"))
        ev = f"relay /json/version Browser={browser}; /json/list={len(targets)} pages"
        eff, err = self._effective(binding)
        exact, custody_reason = (None, err) if err else \
            self._custody_check(eff, targets)
        # Start is evidenced while the relay answers and the binding is not
        # retired: creation needs no pre-existing tab, recorded sessions
        # verify exact custody in start() itself.
        if eff.custody != "retired" and not err:
            c = caps["start"]
            c.supported, c.evidence, c.evidence_at = True, ev, now
            c.detail = ("create a tab under this binding, or verify/adopt an "
                        "explicitly recorded exact target")
        else:
            caps["start"].detail = err or "binding is retired"
        # Wake/resume/observe require exact custody of a recorded target
        # right now; a reachable relay alone is not per-binding evidence.
        for name in ("wake", "resume", "observe"):
            c = caps[name]
            if exact is not None:
                c.supported, c.evidence, c.evidence_at = True, ev, now
                c.detail = "exact native id+URL custody verified on the live relay"
            else:
                c.detail = custody_reason or "no exact custody target"
        if eff.owned and exact is not None:
            c = caps["stop"]
            c.supported, c.evidence, c.evidence_at = True, ev, now
            c.detail = "adapter-created tab under exact custody; close confirmed by relay"
        elif not eff.owned:
            caps["stop"].detail = ("adopted tab: releasing a driver is not stopping "
                                   "the owner's session; only adapter-created tabs stop")
        else:
            caps["stop"].detail = custody_reason or "no exact custody target"
        caps["queue"].detail = "relay has no durable queue; a send is not a queue receipt"
        caps["interrupt"].detail = "no evidenced interrupt of an owned active turn"
        caps["schedule"].detail = "relay does not schedule ticks; slot timing is the caller's"
        caps["artifacts"].detail = "relay exposes no artifact store"
        return caps

    # -- lifecycle -----------------------------------------------------
    def start(self, binding: Binding) -> DeliveryResult:
        """Deliberate start: create, explicitly adopt, or verify recorded.

        Creation and adoption are distinct operations. A binding with a
        recorded native id verifies that exact tab (never a replacement).
        Explicit adoption (custody="adopted", no native id) requires one
        unique exact-URL tab not owned by another binding. Otherwise the
        binding creates its own tab -- two bindings starting at the same
        landing URL therefore never adopt each other's tab.
        """
        eff, err = self._effective(binding)
        if err:
            return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                  reason=err,
                                  next_mover="the binding owner: use the active "
                                             "generation and recorded native id")
        return self._start_recorded(eff)

    def _start_recorded(self, binding: Binding) -> DeliveryResult:
        if binding.custody == "retired":
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                reason="binding is retired; a retired binding cannot be started",
                next_mover="the binding owner: create a new binding generation")
        try:
            _, targets = self._probe()
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason=f"relay unreachable at start: {exc}",
                                  next_mover="repair the relay, then retry start")
        if binding.native_id:
            target, reason = self._custody_check(binding, targets)
            if target is None:
                return DeliveryResult(
                    DeliveryStatus.REFUSED, binding.binding_id, reason=reason,
                    next_mover="the binding owner: verify the recorded tab "
                               "explicitly or retire this binding")
            self._persist(binding)
            verb = "adopted" if binding.custody == "adopted" else "verified"
            return DeliveryResult(
                DeliveryStatus.ACCEPTED, binding.binding_id,
                receipt=f"{verb}:{binding.native_id}",
                target=binding.native_id,
                reason="exact recorded native id+URL custody verified on the relay")
        if binding.custody == "adopted":
            target, reason = self._custody_check(binding, targets)
            if target is None:
                return DeliveryResult(
                    DeliveryStatus.REFUSED, binding.binding_id,
                    reason=f"adoption refused: {reason}",
                    next_mover="the binding owner: record the exact native id, "
                               "or start with creation intent instead")
            if not target.get("id"):
                return DeliveryResult(
                    DeliveryStatus.REFUSED, binding.binding_id,
                    reason="adoption refused: matched target has no native id",
                    next_mover="the binding owner: record the exact native id")
            binding.native_id = target.get("id", "")
            binding.owned = False
            self._persist(binding)
            return DeliveryResult(
                DeliveryStatus.ACCEPTED, binding.binding_id,
                receipt=f"adopted:{binding.native_id}",
                target=binding.native_id,
                reason="unique exact-URL tab adopted under this binding (not created)")
        try:
            target_id = self.backend.create_target(binding.native_url)
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason=f"tab creation unconfirmed: {exc}",
                                  next_mover="check the relay tab list before retrying start")
        binding.native_id = target_id
        binding.owned = True
        binding.custody = "created"
        self._persist(binding)
        return DeliveryResult(DeliveryStatus.ACCEPTED, binding.binding_id,
                              receipt=f"created:{target_id}", target=target_id,
                              reason="background tab created and recorded under this binding")

    def recover(self, binding: Binding, kind: str = "crash", cap: int = 3):
        """Automatic/deliberate recovery gated by the persisted restart cap.

        ``kind="crash"`` is automatic recovery: it is refused (BLOCKED)
        before any host operation once the persisted budget is exhausted,
        and cap replacement cannot reset that budget. Deliberate resumes
        (``waiting-resume`` / ``deliberate-resume``) are authorized operator
        actions: they do not consume the automatic budget and are not
        gated by it. Returns ``(observation, result_or_None)``.
        """
        eff, err = self._effective(binding)
        if err:
            return (Observation(LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                                reason=err,
                                next_mover="the binding owner: use the active generation"),
                    DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id, reason=err))
        if kind not in ("crash", "waiting-resume", "deliberate-resume"):
            result = DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason=f"unknown recovery kind {kind!r}",
                next_mover="the binding owner: crash, waiting-resume or deliberate-resume")
            return Observation(LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                               reason=result.reason), result
        if self.store is None:
            result = DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason="automatic recovery requires a durable binding store",
                next_mover="configure --state-dir so the restart cap persists")
            return Observation(LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                               reason=result.reason), result
        budget = RestartBudget(self.store, cap=cap)
        if kind == "crash" and not budget.can_restart(eff.binding_id):
            obs = Observation(
                LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                reason=(f"restart cap exhausted: {budget.consumed(eff.binding_id)} "
                        f"automatic restarts used of cap "
                        f"{budget.stored_cap(eff.binding_id)}"),
                next_mover="the named manual receiver for this binding")
            return obs, DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason="restart cap exhausted; automatic recovery refused before "
                       "any host operation",
                next_mover="the named manual receiver for this binding")
        obs = budget.record(eff.binding_id, kind)
        if obs.status == LivenessStatus.BLOCKED:
            return obs, DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason=obs.reason, next_mover=obs.next_mover)
        return obs, self._start_recorded(eff)

    def deliver(self, binding: Binding, message_id: str, digest: str, text: str,
                mode: str = "wake") -> DeliveryResult:
        if mode not in ("wake", "resume"):
            return unsupported(binding.binding_id, f"deliver mode {mode!r}",
                               message_id, digest)
        eff, err = self._effective(binding)
        if err:
            return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                  message_id=message_id, digest=digest, reason=err,
                                  next_mover="the binding owner: use the active generation")
        if eff.custody == "retired":
            return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                  message_id=message_id, digest=digest,
                                  reason="binding is retired; refusing delivery",
                                  next_mover="the binding owner: use an active binding")
        return self._deliver(eff, message_id, digest, text, mode)

    def _receipt(self, binding, message_id, digest):
        return hashlib.sha256(
            f"{binding.binding_id}|{binding.generation}|{message_id}|{digest}"
            .encode()).hexdigest()[:16]

    def _deliver(self, binding, message_id, digest, text, mode) -> DeliveryResult:
        marker = marker_for(message_id, digest)
        payload = f"{marker}\n{text}" if text else marker
        key = None
        if self.store is not None:
            existing = self.store.journal_find(
                binding.binding_id, binding.generation, message_id)
            if existing is not None and existing.get("digest") != digest:
                self.store.journal_conflict(
                    binding.binding_id, binding.generation, message_id,
                    digest, marker)
                return DeliveryResult(
                    DeliveryStatus.REFUSED, binding.binding_id,
                    message_id=message_id, digest=digest,
                    reason="same logical message_id with a changed payload digest "
                           "is a conflict, not a new delivery; not sent",
                    next_mover="the named manual receiver: resolve the conflicting "
                               "payload under this logical message_id")
            if existing is not None:
                state = existing.get("state", "pending")
                if state in ("accepted", "woken", "resumed", "queued", "read"):
                    return DeliveryResult(
                        DeliveryStatus(state), binding_id=binding.binding_id,
                        message_id=message_id, digest=digest,
                        receipt=existing.get("receipt", ""),
                        reason="already delivered under this generation; "
                               "existing receipt reused, not resent")
                if state in ("pending", "unknown"):
                    # Crash-after-submit (or lost acknowledgement): a previous
                    # controller may already have sent. Never send again;
                    # reconcile from the submitted history or pause UNKNOWN.
                    return self._reconcile_entry(binding, message_id, digest, marker)
                # refused/unsupported entries are affirmative not-sent
                # outcomes: a fresh attempt under the same identity is safe.
                self.store.journal_forget(existing.get("key") or self.store.journal_key(
                    binding.binding_id, binding.generation, message_id, digest))
            key = self.store.journal_pending(binding.binding_id, message_id,
                                             digest, marker,
                                             generation=binding.generation)
        try:
            _, targets = self._probe()
        except RelayUnavailable as exc:
            result = DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                    message_id=message_id, digest=digest,
                                    reason=f"relay unreachable before send: {exc}",
                                    next_mover="reconcile when the relay is back; do not resend blindly")
            if key:
                self.store.journal_result(key, result)
            return result
        target, custody_reason = self._custody_check(binding, targets)
        if target is None or not binding.native_id:
            result = DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id, message_id=message_id,
                digest=digest,
                reason=("exact target custody check failed: "
                        f"{custody_reason or 'binding has no recorded native id'}; not sent"),
                next_mover="the binding owner: start this binding explicitly first")
            if key:
                self.store.journal_result(key, result)
            return result
        try:
            self.backend.send_text(binding.native_id, payload)
        except RelayUnavailable as exc:
            result = DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                    message_id=message_id, digest=digest,
                                    reason=f"send outcome unconfirmed: {exc}",
                                    next_mover="reconcile by marker before any resend")
            if key:
                self.store.journal_result(key, result)
            return result
        return self._verify(binding, message_id, digest, marker, mode, key)

    def _submitted_entries(self, binding):
        """Submitted history entries for the exact target, or raise."""
        return self.backend.history_entries(binding.native_id)

    @staticmethod
    def _entry_text(entry):
        if isinstance(entry, dict):
            return entry.get("text", "")
        return str(entry)

    def _verify(self, binding, message_id, digest, marker, mode, key) -> DeliveryResult:
        try:
            entries = self._submitted_entries(binding)
        except RelayUnavailable as exc:
            result = DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                    message_id=message_id, digest=digest,
                                    reason=f"sent plausibly but history read failed: {exc}",
                                    next_mover="reconcile by marker; do not resend")
            if key:
                self.store.journal_result(key, result)
            return result
        if not any(marker in self._entry_text(e) for e in entries):
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id, message_id=message_id,
                digest=digest,
                reason="marker not found in a submitted history entry "
                       "(composer/page text is not acceptance evidence)",
                next_mover="reconcile by marker; a second send needs affirmative not-sent evidence")
            if key:
                self.store.journal_result(key, result)
            return result
        try:
            correlated = bool(self.backend.activation_for(binding.native_id, marker))
        except RelayUnavailable:
            correlated = False
        if not correlated:
            status = DeliveryStatus.ACCEPTED
            reason = ("marker verified in a submitted history entry; no "
                      "correlated new-turn evidence, so no wake/resume claim")
        elif mode == "resume":
            status = DeliveryStatus.RESUMED
            reason = ("marker verified in a submitted history entry in the same "
                      "recorded native session, with a correlated new turn")
        else:
            status = DeliveryStatus.WOKEN
            reason = ("marker verified in a submitted history entry with a "
                      "correlated new turn")
        result = DeliveryResult(
            status, binding_id=binding.binding_id, message_id=message_id,
            digest=digest, receipt=self._receipt(binding, message_id, digest),
            target=binding.native_id, reason=reason)
        if key:
            self.store.journal_result(key, result)
        return result

    def _reconcile_entry(self, binding, message_id, digest, marker) -> DeliveryResult:
        """Settle a pending/unknown entry from submitted history. Never sends."""
        key = self.store.journal_key(binding.binding_id, binding.generation,
                                     message_id, digest) \
            if self.store is not None else None
        try:
            _, targets = self._probe()
        except RelayUnavailable as exc:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason=f"cannot verify custody to reconcile: {exc}",
                next_mover="restore relay access, then reconcile; never blind-resend")
            if key:
                self.store.journal_result(key, result)
            return result
        target, custody_reason = self._custody_check(binding, targets)
        if target is None:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason=f"exact custody unavailable to reconcile ({custody_reason}); "
                       "entry stays paused, never resent",
                next_mover="the binding owner: restore exact custody, then reconcile")
            if key:
                self.store.journal_result(key, result)
            return result
        try:
            entries = self._submitted_entries(binding)
        except RelayUnavailable as exc:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason=f"cannot read submitted history to reconcile: {exc}",
                next_mover="restore relay access, then reconcile; never blind-resend")
            if key:
                self.store.journal_result(key, result)
            return result
        if any(marker in self._entry_text(e) for e in entries):
            result = DeliveryResult(
                DeliveryStatus.ACCEPTED, binding_id=binding.binding_id,
                message_id=message_id, digest=digest,
                receipt=self._receipt(binding, message_id, digest),
                target=binding.native_id,
                reason="marker found in a submitted history entry on reconcile; "
                       "receipt attached without resending (activation is not "
                       "re-evidenced here, so ACCEPTED, not WOKEN/RESUMED)")
            if key:
                self.store.journal_result(key, result)
            return result
        result = DeliveryResult(
            DeliveryStatus.UNKNOWN, binding.binding_id, message_id=message_id,
            digest=digest,
            reason="marker absent from submitted history, but absence alone does "
                   "not prove not-sent after a plausible send; paused, never resent",
            next_mover="a human/manual receiver decides whether a resend is safe")
        if key:
            self.store.journal_result(key, result)
        return result

    def reconcile(self, binding: Binding, message_id: str, digest: str) -> DeliveryResult:
        eff, err = self._effective(binding)
        if err:
            return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                  message_id=message_id, digest=digest, reason=err,
                                  next_mover="the binding owner: use the active generation")
        if eff.custody == "retired":
            return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                  message_id=message_id, digest=digest,
                                  reason="binding is retired; refusing to reconcile "
                                         "against a released tab",
                                  next_mover="the binding owner: use an active binding")
        marker = marker_for(message_id, digest)
        if self.store is not None:
            entry = self.store.journal_find(eff.binding_id, eff.generation, message_id)
            if entry is not None and entry.get("digest") != digest:
                self.store.journal_conflict(eff.binding_id, eff.generation,
                                            message_id, digest, marker)
                return DeliveryResult(
                    DeliveryStatus.REFUSED, eff.binding_id,
                    message_id=message_id, digest=digest,
                    reason="same logical message_id with a changed payload digest "
                           "is a conflict; no receipt for the changed payload",
                    next_mover="the named manual receiver")
            if entry is not None and entry.get("state") not in ("pending", "unknown"):
                return DeliveryResult(DeliveryStatus(entry["state"]),
                                      binding_id=eff.binding_id,
                                      message_id=message_id, digest=digest,
                                      receipt=entry.get("receipt", ""))
            if entry is not None:
                return self._reconcile_entry(eff, message_id, digest, marker)
        # No journal entry: reconcile is still read-only under exact custody.
        try:
            _, targets = self._probe()
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id,
                                  message_id=message_id, digest=digest,
                                  reason=f"cannot verify custody to reconcile: {exc}",
                                  next_mover="restore relay access, then reconcile; never blind-resend")
        target, custody_reason = self._custody_check(eff, targets)
        if target is None:
            return DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                message_id=message_id, digest=digest,
                reason=f"exact custody check failed: {custody_reason}; not reading "
                       "any other tab",
                next_mover="the binding owner: verify the recorded conversation URL")
        try:
            entries = self._submitted_entries(eff)
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id,
                                  message_id=message_id, digest=digest,
                                  reason=f"cannot read submitted history to reconcile: {exc}",
                                  next_mover="restore relay access, then reconcile; never blind-resend")
        if any(marker in self._entry_text(e) for e in entries):
            result = DeliveryResult(
                DeliveryStatus.ACCEPTED, binding_id=eff.binding_id,
                message_id=message_id, digest=digest,
                receipt=self._receipt(eff, message_id, digest),
                target=eff.native_id,
                reason="marker found in a submitted history entry on reconcile; "
                       "receipt attached without sending")
            if self.store is not None:
                settled = self.store.journal_pending(
                    eff.binding_id, message_id, digest, marker,
                    generation=eff.generation)
                self.store.journal_result(settled, result)
            return result
        return DeliveryResult(
            DeliveryStatus.UNKNOWN, eff.binding_id, message_id=message_id,
            digest=digest,
            reason="marker absent from submitted history; without a journal "
                   "entry there is no pending send to prove or disprove",
            next_mover="a human/manual receiver decides whether a send is safe")

    def observe(self, binding: Binding) -> Observation:
        """Liveness under exact custody.

        Target presence is not target activity: ``target_activity_at`` is
        only set when a readable history reports a terminal outcome.
        Unreadable history stays UNKNOWN (never empty/RUNNING). The
        current-turn outcome is the last RUN-STATUS reported, not the
        first anywhere on the page.
        """
        eff, err = self._effective(binding)
        obs = Observation(LivenessStatus.UNKNOWN, binding_id=eff.binding_id)
        if self.store is not None:
            hb = self.store.heartbeat(eff.binding_id)
            obs.controller_heartbeat_at = hb.get("controller")
            obs.target_activity_at = hb.get("target_activity")
        if err:
            obs.reason = err
            obs.next_mover = "the binding owner: use the active generation"
            return obs
        if eff.custody == "retired":
            obs.status = LivenessStatus.STOPPED
            obs.reason = "binding is retired"
            return obs
        try:
            _, targets = self._probe()
        except RelayUnavailable as exc:
            obs.reason = f"relay unreachable: {exc}"
            obs.next_mover = "repair the relay/extension, then observe again"
            return obs
        target, custody_reason = self._custody_check(eff, targets)
        if target is None:
            obs.reason = (f"exact custody check failed ({custody_reason}); "
                          "not observing any other tab (absence is not proof of stop)")
            obs.next_mover = "the binding owner: confirm custody before replacing"
            return obs
        try:
            text = self.backend.read_text(eff.native_id)
        except RelayUnavailable as exc:
            obs.reason = (f"target history unreadable: {exc}; unreadable stays "
                          "UNKNOWN, not empty/RUNNING")
            obs.next_mover = "repair relay/page access, then observe again"
            return obs
        matches = TERMINAL_RE.findall(text or "")
        if matches:
            outcome = matches[-1].upper()  # current turn: last reported outcome
            obs.terminal_outcome = outcome
            obs.target_activity_at = time.time()
            obs.status = {"DONE": LivenessStatus.DONE, "BLOCKED": LivenessStatus.BLOCKED,
                          "WAITING": LivenessStatus.WAITING,
                          "RUNNING": LivenessStatus.RUNNING}[outcome]
            reason = "current (last) RUN-STATUS in target history (reported outcome)"
            if len(matches) > 1:
                reason += f"; {len(matches)} RUN-STATUS lines seen, last wins"
            obs.reason = reason
            return obs
        obs.status = LivenessStatus.UNKNOWN
        obs.reason = ("target present under exact custody and readable, but no "
                      "RUN-STATUS activity reported; presence is not activity")
        obs.next_mover = "the target session reports its outcome, or a named manual receiver"
        return obs

    def stop(self, binding: Binding) -> DeliveryResult:
        eff, err = self._effective(binding)
        if err:
            return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                  reason=err,
                                  next_mover="the binding owner: use the active generation")
        if eff.custody == "retired":
            return DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason="binding is already retired",
                next_mover="the binding owner: use an active binding")
        if not eff.owned:
            return DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason="adopted tab: closing the owner's tab is not a confirmed stop of "
                       "this binding, and a disappeared tab would not prove one either",
                next_mover="the session owner stops the session; then retire the binding")
        try:
            _, targets = self._probe()
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id,
                                  reason=f"custody unverified before close: {exc}",
                                  next_mover="verify the tab list before reporting stopped")
        target, custody_reason = self._custody_check(eff, targets)
        if target is None:
            return DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason=f"exact custody check failed ({custody_reason}); refusing "
                       "to close a tab outside recorded custody",
                next_mover="the binding owner: verify the recorded tab before any close")
        try:
            confirmed = self.backend.close_target(eff.native_id)
            _, targets = self._probe()
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id,
                                  reason=f"close unconfirmed: {exc}",
                                  next_mover="verify the tab list before reporting stopped")
        still_there = any(t.get("id") == eff.native_id for t in targets)
        if confirmed and not still_there:
            eff.custody = "retired"
            self._persist(eff)
            return DeliveryResult(DeliveryStatus.ACCEPTED, eff.binding_id,
                                  receipt=f"stopped:{eff.native_id}",
                                  target=eff.native_id,
                                  reason="relay confirmed close and the tab is absent")
        return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id,
                              reason="close not confirmed by relay tab list",
                              next_mover="the binding owner checks the tab before any replacement")

    def _persist(self, binding: Binding):
        if self.store is not None:
            self.store.put_binding(binding)
