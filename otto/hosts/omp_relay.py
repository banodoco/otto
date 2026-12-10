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
                   LivenessStatus, Observation, unsupported)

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


def marker_for(message_id: str, digest: str) -> str:
    return f"[otto-delivery {message_id} {digest}]"


TERMINAL_RE = re.compile(r"RUN-STATUS:\s*(DONE|BLOCKED|WAITING|RUNNING)", re.I)


class OmpRelayAdapter(HostAdapter):
    adapter_id = "omp-relay"

    def __init__(self, backend: RelayBackend | None = None,
                 store: BindingStore | None = None):
        self.backend = backend or CdpRelayBackend()
        self.store = store

    # -- evidence ------------------------------------------------------
    def _custody_target(self, binding: Binding, targets) -> dict | None:
        """Exact custody: native id wins; a navigated URL is refreshed, never guessed.

        A recorded conversation URL (/c/<id>) must match exactly. A recorded
        launch URL (host root) for the same native tab may be refreshed to
        the conversation URL the tab navigated to after its first send.
        """
        if binding.native_id:
            for t in targets:
                if t.get("id") == binding.native_id:
                    current = t.get("url") or ""
                    if current and current != binding.native_url:
                        from urllib.parse import urlparse
                        recorded_path = urlparse(binding.native_url).path
                        if recorded_path not in ("", "/"):
                            return None
                        binding.native_url = current
                        self._persist(binding)
                    return t
            return None
        for t in targets:
            if binding.native_url and t.get("url") == binding.native_url:
                return t
        return None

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
        exact = self._custody_target(binding, targets)
        for name in ("start", "wake", "resume", "observe"):
            c = caps[name]
            c.supported, c.evidence, c.evidence_at = True, ev, now
            c.detail = ("verified against the live relay for this binding"
                        if name != "start" or exact or not binding.native_id else "")
        if binding.native_id and not exact:
            caps["wake"].supported = caps["resume"].supported = False
            caps["wake"].detail = caps["resume"].detail = (
                "recorded native target not found by exact id+URL custody")
        if binding.owned:
            c = caps["stop"]
            c.supported, c.evidence, c.evidence_at = True, ev, now
            c.detail = "adapter-created tab; close confirmed by relay"
        else:
            caps["stop"].detail = ("adopted tab: releasing a driver is not stopping "
                                   "the owner's session; only adapter-created tabs stop")
        caps["queue"].detail = "relay has no durable queue; a send is not a queue receipt"
        caps["interrupt"].detail = "no evidenced interrupt of an owned active turn"
        caps["schedule"].detail = "relay does not schedule ticks; slot timing is the caller's"
        caps["artifacts"].detail = "relay exposes no artifact store"
        return caps

    # -- lifecycle -----------------------------------------------------
    def start(self, binding: Binding) -> DeliveryResult:
        try:
            version, targets = self._probe()
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason=f"relay unreachable at start: {exc}",
                                  next_mover="repair the relay, then retry start")
        if binding.native_url:
            exact = [t for t in targets if t.get("url") == binding.native_url]
            if exact:
                binding.native_id = exact[0].get("id", binding.native_id)
                binding.custody = binding.custody or "adopted"
                self._persist(binding)
                return DeliveryResult(
                    DeliveryStatus.ACCEPTED, binding.binding_id,
                    receipt=f"adopted:{binding.native_id}", target=binding.native_id,
                    reason="exact recorded URL found on the relay; tab adopted, not created")
            if binding.native_id:
                return DeliveryResult(
                    DeliveryStatus.REFUSED, binding.binding_id,
                    reason="recorded native target is gone and its URL is not on the relay; "
                           "refusing to guess a replacement tab",
                    next_mover="the binding owner: rebind explicitly or retire this binding")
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

    def deliver(self, binding: Binding, message_id: str, digest: str, text: str,
                mode: str = "wake") -> DeliveryResult:
        if mode not in ("wake", "resume"):
            return unsupported(binding.binding_id, f"deliver mode {mode!r}",
                               message_id, digest)
        return self._deliver(binding, message_id, digest, text, mode)

    def _deliver(self, binding, message_id, digest, text, mode) -> DeliveryResult:
        marker = marker_for(message_id, digest)
        payload = f"{marker}\n{text}" if text else marker
        key = None
        if self.store is not None:
            existing = self.store.journal_get(binding.binding_id, message_id, digest)
            if existing and existing.get("state") not in ("pending",):
                return DeliveryResult(DeliveryStatus(existing["state"]),
                                      binding_id=binding.binding_id,
                                      message_id=message_id, digest=digest,
                                      receipt=existing.get("receipt", ""))
            key = self.store.journal_pending(binding.binding_id, message_id, digest, marker)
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
        exact = self._custody_target(binding, targets)
        if not exact:
            result = DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id, message_id=message_id,
                digest=digest,
                reason="exact target custody check failed (native id/URL not on relay); not sent",
                next_mover="the binding owner: verify the recorded conversation URL")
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

    def _verify(self, binding, message_id, digest, marker, mode, key) -> DeliveryResult:
        try:
            history = self.backend.read_text(binding.native_id)
        except RelayUnavailable as exc:
            result = DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                    message_id=message_id, digest=digest,
                                    reason=f"sent plausibly but history read failed: {exc}",
                                    next_mover="reconcile by marker; do not resend")
            if key:
                self.store.journal_result(key, result)
            return result
        if marker not in history:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id, message_id=message_id,
                digest=digest,
                reason="marker not observable in target history after send",
                next_mover="reconcile by marker; a second send needs affirmative not-sent evidence")
            if key:
                self.store.journal_result(key, result)
            return result
        status = (DeliveryStatus.RESUMED if mode == "resume"
                  else DeliveryStatus.WOKEN
                  if self.backend.activation_seen(binding.native_id, marker)
                  else DeliveryStatus.ACCEPTED)
        result = DeliveryResult(
            status, binding_id=binding.binding_id, message_id=message_id,
            digest=digest, receipt=hashlib.sha256(
                f"{binding.binding_id}|{message_id}|{digest}".encode()).hexdigest()[:16],
            target=binding.native_id,
            reason="stable marker verified in the exact target's history")
        if key:
            self.store.journal_result(key, result)
        return result

    def reconcile(self, binding: Binding, message_id: str, digest: str) -> DeliveryResult:
        marker = marker_for(message_id, digest)
        if self.store is not None:
            entry = self.store.journal_get(binding.binding_id, message_id, digest)
            if entry and entry.get("state") not in ("pending", "unknown"):
                return DeliveryResult(DeliveryStatus(entry["state"]),
                                      binding_id=binding.binding_id,
                                      message_id=message_id, digest=digest,
                                      receipt=entry.get("receipt", ""))
        try:
            history = self.backend.read_text(binding.native_id)
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  message_id=message_id, digest=digest,
                                  reason=f"cannot read target to reconcile: {exc}",
                                  next_mover="restore relay access, then reconcile; never blind-resend")
        if marker in history:
            status = DeliveryStatus.ACCEPTED
            result = DeliveryResult(
                status, binding_id=binding.binding_id, message_id=message_id,
                digest=digest, receipt=hashlib.sha256(
                    f"{binding.binding_id}|{message_id}|{digest}".encode()).hexdigest()[:16],
                target=binding.native_id,
                reason="marker found on reconcile; receipt attached without resending")
            if self.store is not None:
                settled = self.store.journal_pending(binding.binding_id, message_id, digest, marker)
                self.store.journal_result(settled, result)
            return result
        return DeliveryResult(
            DeliveryStatus.UNKNOWN, binding.binding_id, message_id=message_id,
            digest=digest,
            reason="marker absent, but absence alone does not prove not-sent after a plausible send",
            next_mover="a human/manual receiver decides whether a resend is safe")

    def observe(self, binding: Binding) -> Observation:
        obs = Observation(LivenessStatus.UNKNOWN, binding_id=binding.binding_id)
        if self.store is not None:
            hb = self.store.heartbeat(binding.binding_id)
            obs.controller_heartbeat_at = hb.get("controller")
            obs.target_activity_at = hb.get("target_activity")
        try:
            _, targets = self._probe()
        except RelayUnavailable as exc:
            obs.reason = f"relay unreachable: {exc}"
            obs.next_mover = "repair the relay/extension, then observe again"
            return obs
        present = any(t.get("id") == binding.native_id for t in targets)
        if not present:
            obs.status = LivenessStatus.UNKNOWN
            obs.reason = "target tab absent from relay list (not proof of stop)"
            obs.next_mover = "the binding owner: confirm custody before replacing"
            return obs
        obs.target_activity_at = time.time()
        try:
            text = self.backend.read_text(binding.native_id)
        except RelayUnavailable:
            text = ""
        match = TERMINAL_RE.search(text or "")
        if match:
            outcome = match.group(1).upper()
            obs.terminal_outcome = outcome
            obs.status = {"DONE": LivenessStatus.DONE, "BLOCKED": LivenessStatus.BLOCKED,
                          "WAITING": LivenessStatus.WAITING,
                          "RUNNING": LivenessStatus.RUNNING}[outcome]
            obs.reason = "final RUN-STATUS line observed in target (reported outcome)"
            return obs
        obs.status = LivenessStatus.RUNNING
        obs.reason = "target present on relay; presence alone is not progress proof"
        return obs

    def stop(self, binding: Binding) -> DeliveryResult:
        if not binding.owned:
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                reason="adopted tab: closing the owner's tab is not a confirmed stop of "
                       "this binding, and a disappeared tab would not prove one either",
                next_mover="the session owner stops the session; then retire the binding")
        try:
            confirmed = self.backend.close_target(binding.native_id)
            _, targets = self._probe()
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason=f"close unconfirmed: {exc}",
                                  next_mover="verify the tab list before reporting stopped")
        still_there = any(t.get("id") == binding.native_id for t in targets)
        if confirmed and not still_there:
            binding.custody = "retired"
            self._persist(binding)
            return DeliveryResult(DeliveryStatus.ACCEPTED, binding.binding_id,
                                  receipt=f"stopped:{binding.native_id}",
                                  target=binding.native_id,
                                  reason="relay confirmed close and the tab is absent")
        return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                              reason="close not confirmed by relay tab list",
                              next_mover="the binding owner checks the tab before any replacement")

    def _persist(self, binding: Binding):
        if self.store is not None:
            self.store.put_binding(binding)
