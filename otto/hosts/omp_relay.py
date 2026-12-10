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
from contextlib import contextmanager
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
        handshake_deadline = time.time() + timeout
        while b"\r\n\r\n" not in buf:
            if time.time() >= handshake_deadline:
                raise RelayUnavailable("websocket handshake timed out")
            try:
                chunk = self.sock.recv(4096)
            except (socket.timeout, TimeoutError) as exc:
                raise RelayUnavailable(
                    "websocket handshake timed out") from exc
            except OSError as exc:
                raise RelayUnavailable(
                    f"websocket handshake failed: {exc}") from exc
            if not chunk:
                raise RelayUnavailable(
                    "websocket closed (EOF) during handshake")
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

    def _fill(self, minimum: int, deadline: float):
        """Buffer at least ``minimum`` bytes, bounded by ``deadline``.

        An empty recv() is transport EOF, never a retryable pause: it
        raises RelayUnavailable at once instead of spinning past the
        caller's deadline. Socket timeouts and OS errors are likewise
        translated to RelayUnavailable.
        """
        while len(self._pending) < minimum:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise RelayUnavailable(
                    "websocket frame reception timed out")
            try:
                self.sock.settimeout(remaining)
            except (OSError, AttributeError):
                pass
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout as exc:
                raise RelayUnavailable(
                    "websocket frame reception timed out") from exc
            except OSError as exc:
                raise RelayUnavailable(
                    f"websocket recv failed: {exc}") from exc
            if not chunk:
                raise RelayUnavailable(
                    "websocket closed (EOF) during frame reception")
            self._pending += chunk

    def _recv_msg(self, deadline: float | None = None) -> bytes:
        if deadline is None:
            deadline = time.time() + 30
        payload = b""
        while True:
            self._fill(2, deadline)
            b0, b1 = self._pending[0], self._pending[1]
            self._pending = self._pending[2:]
            fin, opcode, ln = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
            if ln == 126:
                self._fill(2, deadline)
                ln = struct.unpack("!H", self._pending[:2])[0]
                self._pending = self._pending[2:]
            elif ln == 127:
                self._fill(8, deadline)
                ln = struct.unpack("!Q", self._pending[:8])[0]
                self._pending = self._pending[8:]
            self._fill(ln, deadline)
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
            raw = self._recv_msg(deadline)
            try:
                got = json.loads(raw)
            except ValueError as exc:
                raise RelayUnavailable(
                    f"{method}: undecodable frame: {exc}") from exc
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


def entry_role(entry) -> str:
    return entry.get("role", "") if isinstance(entry, dict) else ""


def entry_text(entry) -> str:
    return entry.get("text", "") if isinstance(entry, dict) else str(entry)


def submitted_user_index(entries, marker, payload=None):
    """Index of the actual submitted USER entry for this delivery.

    The entry must carry the exact binding/generation/message/digest
    marker and, when the payload is known, the exact submitted payload
    (marker plus text). Assistant entries, historical markers from an
    earlier generation, and role-less page text never qualify.
    """
    for i, entry in enumerate(entries):
        if entry_role(entry) != "user":
            continue
        text = entry_text(entry)
        if marker in text and (payload is None or payload in text):
            return i
    return None


def correlated_activation(entries, marker, payload=None) -> bool:
    """True only when the turn answering THIS delivery has begun.

    The assistant entry must immediately follow the submitted user
    entry in the sense that no intervening user turn supersedes it: an
    assistant reply after another user message answers that later
    turn, not this delivery.
    """
    idx = submitted_user_index(entries, marker, payload)
    if idx is None:
        return False
    for entry in entries[idx + 1:]:
        if entry_role(entry) == "user":
            return False
        if entry_role(entry) == "assistant" and entry_text(entry).strip():
            return True
    return False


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
        """A new turn correlated to this delivery: the assistant entry
        answering the submitted USER entry carrying ``marker``, with no
        intervening user turn. A stop button, an assistant-role marker,
        or page activity alone is not correlated evidence."""
        return correlated_activation(
            self.history_entries(target_id), marker)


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
        """True only when the assistant entry answering the submitted
        USER entry carrying ``marker`` has begun (no intervening user
        turn)."""
        try:
            entries = self.history_entries(target_id)
        except RelayUnavailable:
            return False
        return correlated_activation(entries, marker)


def marker_for(message_id: str, digest: str, binding_id: str = "",
               generation=None) -> str:
    """Native acceptance marker.

    With binding identity and generation the marker binds the exact
    logical delivery under the exact custody generation: a marker left
    in a conversation by an earlier generation (or a generation-less
    legacy marker) can never prove acceptance for a later one.
    """
    if binding_id and generation is not None:
        return (f"[otto-delivery {binding_id} g{generation} "
                f"{message_id} {digest}]")
    return f"[otto-delivery {message_id} {digest}]"


TERMINAL_RE = re.compile(r"RUN-STATUS:\s*(DONE|BLOCKED|WAITING|RUNNING)", re.I)


class OmpRelayAdapter(HostAdapter):
    adapter_id = "omp-relay"

    def __init__(self, backend: RelayBackend | None = None,
                 store: BindingStore | None = None):
        self.backend = backend or CdpRelayBackend()
        self.store = store
        self._activity_cache = {}   # no-store fallback: fingerprint -> at

    @contextmanager
    def _lifecycle(self):
        """Hold the store lifecycle lock across one whole operation.

        Custody check+transition and delivery check+claim+submit+settle
        are single serialized units; concurrent controllers cannot both
        pass a check before either records its transition. Without a
        store there is nothing durable to serialize against.
        """
        if self.store is None:
            yield
            return
        with self.store.lifecycle_lock():
            yield

    def _strong_marker(self, binding, message_id, digest):
        return marker_for(message_id, digest, binding.binding_id,
                          binding.generation)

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
                     "actor", "session", "watermark"):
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
        with self._lifecycle():
            return self._capabilities_inner(binding)

    def _capabilities_inner(self, binding: Binding) -> dict[str, Capability]:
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
        with self._lifecycle():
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
        intent = (binding.watermark or {}).get("creation_intent") or {}
        if intent.get("state") == "pending":
            # A prior creation may already have produced a tab whose
            # acknowledgement was lost. Creating another would leave an
            # unaccounted-for target; unresolved creation never retries
            # into a second create_target.
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason="unresolved tab-creation intent: a previous creation "
                       "is unconfirmed and may already have produced a tab; "
                       "refusing to create a second target",
                next_mover="the binding owner: verify the relay tab list "
                           "and record the created tab explicitly")
        binding.watermark = {**(binding.watermark or {}),
                             "creation_intent": {
                                 "state": "pending",
                                 "url": binding.native_url,
                                 "at": time.time()}}
        self._persist(binding)
        try:
            target_id = self.backend.create_target(binding.native_url)
        except RelayUnavailable as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason=f"tab creation unconfirmed: {exc}",
                                  next_mover="check the relay tab list before retrying start")
        binding.native_id = target_id
        binding.owned = True
        binding.custody = "created"
        binding.watermark = {**(binding.watermark or {}),
                             "creation_intent": {
                                 "state": "confirmed",
                                 "url": binding.native_url,
                                 "target_id": target_id,
                                 "at": time.time()}}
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
        # Persist the authoritative budget first, including cap zero:
        # a refused zero-cap recovery must not leave the budget for a
        # later larger cap to establish.
        budget.ensure(eff.binding_id)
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
        with self._lifecycle():
            eff, err = self._effective(binding)
            if err:
                result = DeliveryResult(DeliveryStatus.REFUSED,
                                        eff.binding_id, reason=err)
            else:
                result = self._recover_prove(eff)
        if result.status == DeliveryStatus.ACCEPTED:
            obs.reason = (f"{obs.reason}; recovery proven: {result.reason}")
            return obs, result
        # Unproven recovery is never reported STARTING: a surviving or
        # absent tab is not a restarted/resumed session, and unresolved
        # custody never creates a replacement.
        obs.status = LivenessStatus.UNKNOWN
        obs.reason = f"recovery not proven: {result.reason}"
        obs.next_mover = (result.next_mover
                          or "the binding owner: verify the recorded "
                             "session explicitly")
        return obs, result

    def _recover_prove(self, binding: Binding) -> DeliveryResult:
        """Prove an actual restart/resume for ``binding``.

        Presence in the tab list alone proves nothing. A recorded
        native target must pass exact custody AND answer a submitted-
        history read (the live session responds); a binding with no
        recorded target is actually restarted by creating/adopting its
        tab under the normal start rules. Unresolved creation intent
        refuses without creating another target.
        """
        if binding.custody == "retired":
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                reason="binding is retired; cannot recover a retired binding",
                next_mover="the binding owner: use an active binding")
        intent = (binding.watermark or {}).get("creation_intent") or {}
        if intent.get("state") == "pending" and not binding.native_id:
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason="unresolved tab-creation intent: custody is uncertain "
                       "and no replacement target may be created",
                next_mover="the binding owner: verify the relay tab list "
                           "and record the created tab explicitly")
        if not binding.native_id:
            return self._start_recorded(binding)
        try:
            _, targets = self._probe()
        except RelayUnavailable as exc:
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason=f"relay unreachable during recovery: {exc}",
                next_mover="repair the relay, then retry recovery")
        target, reason = self._custody_check(binding, targets)
        if target is None:
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id, reason=reason,
                next_mover="the binding owner: verify the recorded tab "
                           "explicitly; no replacement is created")
        try:
            entries = self.backend.history_entries(binding.native_id)
        except RelayUnavailable as exc:
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason=f"recorded session does not answer history reads: "
                       f"{exc}; a surviving tab is not a recovered session",
                next_mover="the binding owner: restart the session in the "
                           "recorded tab, then retry recovery")
        if not isinstance(entries, list):
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason="recorded session returned no readable history; "
                       "recovery is not proven",
                next_mover="the binding owner: verify the recorded session")
        self._persist(binding)
        return DeliveryResult(
            DeliveryStatus.ACCEPTED, binding.binding_id,
            receipt=f"recovered:{binding.native_id}",
            target=binding.native_id,
            reason="exact custody verified and the recorded session "
                   "answered a submitted-history read (live session, "
                   "not tab presence alone)")

    def deliver(self, binding: Binding, message_id: str, digest: str, text: str,
                mode: str = "wake") -> DeliveryResult:
        if mode not in ("wake", "resume"):
            return unsupported(binding.binding_id, f"deliver mode {mode!r}",
                               message_id, digest)
        with self._lifecycle():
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
        # The caller holds the lifecycle lock across this whole method:
        # claim, custody check, submit and settlement are one atomic
        # unit for this logical identity. A concurrent sender of the
        # same binding+generation+message either waits and then sees
        # the settled/pending/conflict outcome, or (cross-process) the
        # flock serializes it the same way.
        marker = self._strong_marker(binding, message_id, digest)
        payload = f"{marker}\n{text}" if text else marker
        key = None
        if self.store is not None:
            claim = self.store.journal_claim(
                binding.binding_id, binding.generation, message_id,
                digest, marker, payload=payload)
            key = claim["key"]
            entry = claim["entry"]
            if claim["outcome"] == "conflict":
                return DeliveryResult(
                    DeliveryStatus.REFUSED, binding.binding_id,
                    message_id=message_id, digest=digest,
                    reason="same logical message_id with a changed payload digest "
                           "is a conflict, not a new delivery; not sent",
                    next_mover="the named manual receiver: resolve the conflicting "
                               "payload under this logical message_id")
            if claim["outcome"] == "settled":
                return DeliveryResult(
                    DeliveryStatus(entry.get("state", "accepted")),
                    binding_id=binding.binding_id,
                    message_id=message_id, digest=digest,
                    receipt=entry.get("receipt", ""),
                    target=binding.native_id,
                    reason="already delivered under this generation; "
                           "existing receipt reused, not resent")
            if claim["outcome"] == "pending":
                # Crash-after-submit (or lost acknowledgement): a previous
                # controller claimed this identity and may already have
                # sent. Never send again; reconcile or pause UNKNOWN.
                return self._reconcile_entry(
                    binding, message_id, digest, marker,
                    payload=entry.get("payload") or payload)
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
        return self._verify(binding, message_id, digest, marker, payload,
                            mode, key)

    def _submitted_entries(self, binding):
        """Submitted history entries for the exact target, or raise."""
        return self.backend.history_entries(binding.native_id)

    def _verify(self, binding, message_id, digest, marker, payload, mode,
                key) -> DeliveryResult:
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
        # Acceptance binds the exact delivery: the submitted USER entry
        # must carry this binding/generation marker and the exact
        # submitted payload. Assistant-role markers, historical
        # markers, composer text and tampered payloads do not count.
        if submitted_user_index(entries, marker, payload) is None:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id, message_id=message_id,
                digest=digest,
                reason="exact submitted user entry not found (marker, "
                       "generation and payload must match a submitted user "
                       "message; composer/page/assistant text is not "
                       "acceptance evidence)",
                next_mover="reconcile by marker; a second send needs affirmative not-sent evidence")
            if key:
                self.store.journal_result(key, result)
            return result
        # Correlated activation is computed from the same submitted
        # history, never trusted from a backend flag: the assistant
        # entry answering this delivery, with no intervening user turn.
        correlated = correlated_activation(entries, marker, payload)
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

    def _reconcile_entry(self, binding, message_id, digest, marker,
                         payload=None) -> DeliveryResult:
        """Settle a pending/unknown entry from submitted history. Never sends."""
        key = self.store.journal_key(binding.binding_id, binding.generation,
                                     message_id, digest) \
            if self.store is not None else None
        if payload is None and self.store is not None:
            existing = self.store.journal_find(
                binding.binding_id, binding.generation, message_id)
            if existing is not None:
                payload = existing.get("payload") or None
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
        if submitted_user_index(entries, marker, payload) is not None:
            result = DeliveryResult(
                DeliveryStatus.ACCEPTED, binding_id=binding.binding_id,
                message_id=message_id, digest=digest,
                receipt=self._receipt(binding, message_id, digest),
                target=binding.native_id,
                reason="exact submitted user entry found on reconcile; "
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
        with self._lifecycle():
            return self._reconcile_inner(binding, message_id, digest)

    def _reconcile_inner(self, binding: Binding, message_id: str,
                         digest: str) -> DeliveryResult:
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
        marker = self._strong_marker(eff, message_id, digest)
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
                return self._reconcile_entry(
                    eff, message_id, digest, marker,
                    payload=entry.get("payload") or None)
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
        if submitted_user_index(entries, marker) is not None:
            result = DeliveryResult(
                DeliveryStatus.ACCEPTED, binding_id=eff.binding_id,
                message_id=message_id, digest=digest,
                receipt=self._receipt(eff, message_id, digest),
                target=eff.native_id,
                reason="exact submitted user entry found on reconcile; "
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
        with self._lifecycle():
            return self._observe_inner(binding)

    def _observe_inner(self, binding: Binding) -> Observation:
        """Liveness under exact custody.

        Evidence is current-turn and role-specific: only RUN-STATUS
        lines in ASSISTANT entries after the last submitted USER entry
        count. Historical terminal lines from earlier turns and
        user-authored status text never become the current outcome,
        and a new user turn clears the prior terminal state.
        ``target_activity_at`` is the time that terminal evidence was
        first observed; re-observing unchanged evidence (or mere tab
        presence) never refreshes it. Unreadable or role-less history
        stays UNKNOWN.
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
            entries = self.backend.history_entries(eff.native_id)
        except RelayUnavailable as exc:
            obs.reason = (f"target history unreadable: {exc}; unreadable stays "
                          "UNKNOWN, not empty/RUNNING")
            obs.next_mover = "repair relay/page access, then observe again"
            return obs
        if not isinstance(entries, list):
            obs.reason = ("target history is not role-structured submitted "
                          "history; cannot classify a current-turn outcome")
            obs.next_mover = "repair relay/page access, then observe again"
            return obs
        roles = [entry_role(e) for e in entries]
        if entries and not any(roles):
            obs.reason = ("target history carries no entry roles; page text "
                          "alone cannot prove a current-turn agent outcome")
            obs.next_mover = "the target session reports its outcome, or a named manual receiver"
            return obs
        last_user = max((i for i, r in enumerate(roles) if r == "user"),
                        default=-1)
        turn_no = roles[:last_user + 1].count("user") if last_user >= 0 else 0
        current_assistant = [entry_text(e) for e in entries[last_user + 1:]
                             if entry_role(e) == "assistant"]
        matches = []
        last_line = ""
        for text in current_assistant:
            for m in TERMINAL_RE.finditer(text or ""):
                matches.append(m.group(1).upper())
                last_line = m.group(0)
        if matches:
            outcome = matches[-1]
            obs.terminal_outcome = outcome
            fingerprint = f"turn{turn_no}|{outcome}|{last_line}"
            if self.store is not None:
                obs.target_activity_at = self.store.record_activity(
                    eff.binding_id, time.time(), fingerprint)
            else:
                cached = self._activity_cache.get(eff.binding_id)
                if cached is None or cached[0] != fingerprint:
                    cached = (fingerprint, time.time())
                    self._activity_cache[eff.binding_id] = cached
                obs.target_activity_at = cached[1]
            obs.status = {"DONE": LivenessStatus.DONE, "BLOCKED": LivenessStatus.BLOCKED,
                          "WAITING": LivenessStatus.WAITING,
                          "RUNNING": LivenessStatus.RUNNING}[outcome]
            reason = ("current-turn assistant RUN-STATUS (reported outcome)")
            if len(matches) > 1:
                reason += f"; {len(matches)} RUN-STATUS lines this turn, last wins"
            obs.reason = reason
            return obs
        # No terminal evidence in the current turn: any earlier DONE is
        # history, not current activity, and must not be refreshed.
        if self.store is not None:
            self.store.record_activity(eff.binding_id, None)
        else:
            self._activity_cache.pop(eff.binding_id, None)
        obs.target_activity_at = None
        obs.terminal_outcome = ""
        obs.status = LivenessStatus.UNKNOWN
        obs.reason = ("target present under exact custody and readable, but no "
                      "current-turn assistant RUN-STATUS reported; presence "
                      "and historical terminal lines are not activity")
        obs.next_mover = "the target session reports its outcome, or a named manual receiver"
        return obs

    def stop(self, binding: Binding) -> DeliveryResult:
        with self._lifecycle():
            return self._stop_inner(binding)

    def _stop_inner(self, binding: Binding) -> DeliveryResult:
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
