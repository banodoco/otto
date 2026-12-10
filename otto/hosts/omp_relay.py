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


# Explicit transport bounds: a single frame and a whole (possibly
# fragmented) message are both capped, so a hostile or broken relay
# cannot force unbounded buffering.
MAX_WS_FRAME_BYTES = 1 << 20        # 1 MiB per frame
MAX_WS_MESSAGE_BYTES = 4 << 20      # 4 MiB per fragmented message

# Socket/OS failures at adapter boundaries are transport failures, not
# programming errors: they normalize to structured UNKNOWN outcomes.
_TRANSPORT_EXC = (RelayUnavailable, OSError, TimeoutError)


class _WebSocket:
    """Minimal client websocket sufficient for CDP JSON messages."""

    def __init__(self, url: str, timeout: float = 15.0):
        hostport, path = url.split("://", 1)[1].split("/", 1)
        host, _, port = hostport.partition(":")
        try:
            self.sock = socket.create_connection(
                (host, int(port or 80)), timeout=timeout)
        except (OSError, TimeoutError, ValueError) as exc:
            raise RelayUnavailable(
                f"websocket connection failed: {exc}") from exc
        key = base64.b64encode(os.urandom(16)).decode()
        try:
            self.sock.sendall((
                f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        except (OSError, TimeoutError) as exc:
            raise RelayUnavailable(
                f"websocket handshake send failed: {exc}") from exc
        buf = b""
        handshake_deadline = time.time() + timeout
        while b"\r\n\r\n" not in buf:
            remaining = handshake_deadline - time.time()
            if remaining <= 0:
                raise RelayUnavailable("websocket handshake timed out")
            try:
                self.sock.settimeout(remaining)
            except (OSError, AttributeError):
                pass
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
            if len(buf) > MAX_WS_FRAME_BYTES:
                raise RelayUnavailable(
                    "websocket handshake response exceeds frame limit")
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
        try:
            self.sock.sendall(hdr + mask + masked)
        except (OSError, TimeoutError) as exc:
            raise RelayUnavailable(
                f"websocket send failed: {exc}") from exc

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
            if ln > MAX_WS_FRAME_BYTES:
                raise RelayUnavailable(
                    f"websocket frame length {ln} exceeds limit "
                    f"{MAX_WS_FRAME_BYTES}")
            if len(payload) + ln > MAX_WS_MESSAGE_BYTES:
                raise RelayUnavailable(
                    "websocket fragmented message exceeds cumulative "
                    f"limit {MAX_WS_MESSAGE_BYTES}")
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


def entry_native_id(entry):
    """Stable native message identity when the target reports one."""
    if not isinstance(entry, dict):
        return ""
    for key in ("id", "message_id", "native_id", "uuid"):
        value = entry.get(key)
        if value:
            return str(value)
    return ""


def _payload_matches(text, payload) -> bool:
    """Exact submitted-payload equality (surrounding whitespace aside).

    Extended, altered, or marker-only text never matches a known
    payload: the whole submitted USER entry must equal what was sent.
    """
    return payload.strip() == (text or "").strip()


def submitted_user_index(entries, marker, payload=None, start=0):
    """Index of the actual submitted USER entry for this delivery.

    Only entries at or after ``start`` (the pre-submission history
    boundary) are considered, so historical entries from the same
    generation never prove a current attempt. With a known payload the
    USER entry text must equal it exactly; assistant entries,
    historical markers from an earlier generation, and role-less page
    text never qualify. (``payload=None`` is the legacy backend-helper
    form; adapter acceptance paths always pass the recorded payload.)
    """
    if not isinstance(entries, list):
        return None
    for i in range(max(0, start), len(entries)):
        entry = entries[i]
        if entry_role(entry) != "user":
            continue
        text = entry_text(entry)
        if payload is not None:
            if _payload_matches(text, payload):
                return i
        elif marker in text:
            return i
    return None


def correlated_activation(entries, marker, payload=None, start=0) -> bool:
    """True only when the turn answering THIS delivery has begun.

    The assistant entry must immediately follow the submitted user
    entry in the sense that no intervening user turn supersedes it: an
    assistant reply after another user message answers that later
    turn, not this delivery.
    """
    idx = submitted_user_index(entries, marker, payload, start=start)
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
                # An evaluation failure is unreadable history, never an
                # empty history: callers must not mistake it for a
                # readable-but-empty target.
                raise RelayUnavailable(
                    "submitted-history evaluation returned no entry list")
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


# A declared status line only: RUN-STATUS anchored at the start of a
# line in an assistant entry. Incidental prose mentioning RUN-STATUS
# mid-sentence is not a terminal declaration.
TERMINAL_RE = re.compile(
    r"(?m)^[ \t]*RUN-STATUS:\s*(DONE|BLOCKED|WAITING|RUNNING)\b", re.I)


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
        # Conflicting caller-supplied URL/assignment identities refuse;
        # they are never silently submitted to the recorded values.
        # Empty caller fields are filled from the recorded binding.
        for name, label in (("native_url", "URL"), ("run", "run"),
                            ("actor", "actor"), ("session", "session")):
            caller_value = getattr(binding, name)
            recorded_value = getattr(persisted, name)
            if caller_value and recorded_value and caller_value != recorded_value:
                return persisted, (
                    f"caller {label} {caller_value!r} conflicts with the "
                    f"recorded {label} {recorded_value!r}; refusing silent "
                    "substitution (unauthorized rebinding refused)")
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
        except _TRANSPORT_EXC as exc:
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
        except _TRANSPORT_EXC as exc:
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
        # An unresolved creation intent guards EVERY path below,
        # including explicit adoption: uncertain creation custody can
        # never be bypassed by adopting a tab by URL.
        intent = (binding.watermark or {}).get("creation_intent") or {}
        if intent.get("state") == "pending":
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason="unresolved tab-creation intent: a previous creation "
                       "is unconfirmed and may already have produced a tab; "
                       "refusing to create or adopt another target",
                next_mover="the binding owner: verify the relay tab list "
                           "and record the created tab explicitly")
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
        pre_create_ids = {t.get("id") for t in targets if t.get("id")}
        binding.watermark = {**(binding.watermark or {}),
                             "creation_intent": {
                                 "state": "pending",
                                 "url": binding.native_url,
                                 "at": time.time()}}
        self._persist(binding)
        try:
            target_id = self.backend.create_target(binding.native_url)
        except _TRANSPORT_EXC as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason=f"tab creation unconfirmed: {exc}",
                                  next_mover="check the relay tab list before retrying start")
        # Verify the returned target is the NEWLY created, exclusively
        # held tab before recording ownership: a pre-existing or
        # already-owned target returned by create is refused, never
        # silently claimed.
        if not target_id:
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason="tab creation returned no target id; creation "
                       "intent stays unresolved",
                next_mover="check the relay tab list before retrying start")
        if target_id in pre_create_ids:
            binding.watermark = {**(binding.watermark or {}),
                                 "creation_intent": {
                                     "state": "refused-preexisting",
                                     "url": binding.native_url,
                                     "target_id": target_id,
                                     "at": time.time()}}
            self._persist(binding)
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                reason=f"create_target returned pre-existing target "
                       f"{target_id!r} that this binding did not create; "
                       "refusing to claim ownership of an existing tab",
                next_mover="the binding owner: adopt the exact tab "
                           "explicitly, or create under a fresh intent")
        owner = self._other_owner(binding.binding_id, target_id)
        if owner is not None:
            binding.watermark = {**(binding.watermark or {}),
                                 "creation_intent": {
                                     "state": "refused-preexisting",
                                     "url": binding.native_url,
                                     "target_id": target_id,
                                     "at": time.time()}}
            self._persist(binding)
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                reason=f"create_target returned target {target_id!r} already "
                       f"owned by another binding ({owner}); refusing",
                next_mover="the binding owner: adopt the exact tab "
                           "explicitly, or create under a fresh intent")
        try:
            _, after = self._probe()
        except _TRANSPORT_EXC as exc:
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason=f"created target unverified (relay unreachable: "
                       f"{exc}); creation intent stays unresolved",
                next_mover="verify the relay tab list before retrying start")
        matches = [t for t in after if t.get("id") == target_id]
        if len(matches) != 1:
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason="created target is not uniquely present on the relay "
                       "after creation; ownership is not recorded",
                next_mover="verify the relay tab list before retrying start")
        created_url = matches[0].get("url") or ""
        if binding.native_url and created_url \
                and created_url != binding.native_url:
            probe_binding = Binding(
                binding.binding_id, binding.adapter_id,
                native_url=binding.native_url, owned=True, custody="created")
            if not self._landing_establishment(probe_binding, created_url):
                return DeliveryResult(
                    DeliveryStatus.UNKNOWN, binding.binding_id,
                    reason=f"created target URL {created_url!r} does not match "
                           f"the requested {binding.native_url!r}; ownership "
                           "is not recorded",
                    next_mover="verify the relay tab list before retrying start")
            binding.native_url = created_url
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
                              reason="background tab created, verified newly "
                                     "present and exclusively held, and "
                                     "recorded under this binding")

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

        Readable history is NOT recovery: this adapter has no evidenced
        restart/resume operation for an existing tab, so a recorded
        target (idle, failed, empty-history or unreadable) can never
        prove recovery — the result stays UNKNOWN and no replacement
        is created. The only actual restart this adapter can evidence
        is starting a binding that has no recorded target yet, under
        the normal verified start rules. Unresolved creation intent
        or an unconfirmed stop refuses without creating another target.
        """
        if binding.custody == "retired":
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                reason="binding is retired; cannot recover a retired binding",
                next_mover="the binding owner: use an active binding")
        if ((binding.watermark or {}).get("stop_unconfirmed") or {}).get("state") == "unconfirmed":
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                reason="unconfirmed stop: custody is unresolved and no "
                       "replacement target may be created",
                next_mover="the binding owner: verify the recorded tab "
                           "explicitly before any recovery")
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
        except _TRANSPORT_EXC as exc:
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
        # Exact custody of a surviving tab is not a restart/resume, and
        # readable (or unreadable, empty, idle or failed) history does
        # not evidence one either. This adapter has no evidenced
        # restart/resume operation for an existing target, so recovery
        # of a recorded target stays UNKNOWN — never ACCEPTED/STARTING.
        return DeliveryResult(
            DeliveryStatus.UNKNOWN, binding.binding_id,
            reason="no evidenced restart/resume operation for the recorded "
                   "target: tab presence and readable history are not "
                   "recovery, so recovery is not proven",
            next_mover="the binding owner: restart/resume the recorded "
                       "session explicitly, then obtain recovery evidence")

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
        # Submission without a durable store would bypass the claim,
        # lifecycle lock and receipt journal entirely: refuse before
        # any host operation instead of sending unjournalled.
        if self.store is None:
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                message_id=message_id, digest=digest,
                reason="submission refused: no durable binding store "
                       "configured, so no delivery claim or receipt "
                       "journal can be recorded; not sent",
                next_mover="configure a durable --state-dir store, then deliver")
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
                    payload=entry.get("payload") or None,
                    boundary=entry.get("pre_count", 0),
                    pre_ids=entry.get("pre_ids") or [])
        try:
            _, targets = self._probe()
        except _TRANSPORT_EXC as exc:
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
        # Pre-submission boundary: snapshot submitted history BEFORE
        # sending. Acceptance may only use entries appended after this
        # boundary, so matching history already present (same
        # generation included) can never prove this attempt while the
        # current text sits unsubmitted in the composer. The boundary
        # is journaled before send_text so crash reconciliation uses
        # the same boundary. A failed pre-read sends nothing: the
        # claim is forgotten (affirmatively not submitted) and the
        # caller may retry once history is readable.
        try:
            pre_entries = self._submitted_entries(binding)
        except _TRANSPORT_EXC as exc:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason=f"pre-submission history read failed; nothing "
                       f"sent: {exc}",
                next_mover="restore relay/page access, then retry; the "
                           "unsubmitted claim was released")
            if key:
                self.store.journal_forget(key)
            return result
        if not isinstance(pre_entries, list):
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason="pre-submission history is not a submitted-entry "
                       "list; nothing sent",
                next_mover="restore relay/page access, then retry")
            if key:
                self.store.journal_forget(key)
            return result
        boundary = len(pre_entries)
        pre_ids = [entry_native_id(e) for e in pre_entries if entry_native_id(e)]
        if key:
            self.store.journal_attach_boundary(key, boundary, pre_ids)
        try:
            self.backend.send_text(binding.native_id, payload)
        except _TRANSPORT_EXC as exc:
            result = DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                    message_id=message_id, digest=digest,
                                    reason=f"send outcome unconfirmed: {exc}",
                                    next_mover="reconcile by marker before any resend")
            if key:
                self.store.journal_result(key, result)
            return result
        return self._verify(binding, message_id, digest, marker, payload,
                            mode, key, boundary=boundary)

    def _submitted_entries(self, binding):
        """Submitted history entries for the exact target, or raise."""
        return self.backend.history_entries(binding.native_id)

    def _verify(self, binding, message_id, digest, marker, payload, mode,
                key, boundary=0) -> DeliveryResult:
        try:
            entries = self._submitted_entries(binding)
        except _TRANSPORT_EXC as exc:
            result = DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                    message_id=message_id, digest=digest,
                                    reason=f"sent plausibly but history read failed: {exc}",
                                    next_mover="reconcile by marker; do not resend")
            if key:
                self.store.journal_result(key, result)
            return result
        # Acceptance binds the exact delivery: a USER entry appended
        # after the pre-submission boundary must equal the exact
        # submitted payload. Assistant-role markers, historical
        # (pre-boundary) markers, composer text and tampered payloads
        # do not count.
        if submitted_user_index(entries, marker, payload,
                                start=boundary) is None:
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
        correlated = correlated_activation(entries, marker, payload,
                                           start=boundary)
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
                         payload=None, boundary=0, pre_ids=None) -> DeliveryResult:
        """Settle a pending/unknown entry from submitted history. Never sends.

        Requires a recorded original attempt: the journal entry's exact
        persisted payload. Without it, reconciliation cannot manufacture
        a settled receipt from whatever history happens to contain.
        """
        key = self.store.journal_key(binding.binding_id, binding.generation,
                                     message_id, digest) \
            if self.store is not None else None
        if payload is None and self.store is not None:
            existing = self.store.journal_find(
                binding.binding_id, binding.generation, message_id)
            if existing is not None:
                payload = existing.get("payload") or None
                boundary = existing.get("pre_count", boundary)
                pre_ids = existing.get("pre_ids") or pre_ids
        if not payload:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason="no recorded original attempt with an exact payload "
                       "to reconcile against; refusing to manufacture a "
                       "receipt from observed history",
                next_mover="a human/manual receiver decides whether a send is safe")
            if key:
                self.store.journal_result(key, result)
            return result
        try:
            _, targets = self._probe()
        except _TRANSPORT_EXC as exc:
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
        except _TRANSPORT_EXC as exc:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason=f"cannot read submitted history to reconcile: {exc}",
                next_mover="restore relay access, then reconcile; never blind-resend")
            if key:
                self.store.journal_result(key, result)
            return result
        if submitted_user_index(entries, marker, payload,
                                start=boundary or 0) is not None:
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
                    payload=entry.get("payload") or None,
                    boundary=entry.get("pre_count", 0),
                    pre_ids=entry.get("pre_ids") or [])
        # No journal entry: there is no recorded original attempt, so
        # reconciliation can never manufacture a settled receipt from
        # observed history — however exact a matching entry looks.
        # Custody is still verified first (read-only) so a caller
        # outside custody is refused rather than answered at all.
        try:
            _, targets = self._probe()
        except _TRANSPORT_EXC as exc:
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
        return DeliveryResult(
            DeliveryStatus.UNKNOWN, eff.binding_id, message_id=message_id,
            digest=digest,
            reason="no journal entry records an original attempt for this "
                   "logical delivery; reconciliation cannot manufacture a "
                   "settled receipt from observed history",
            next_mover="a human/manual receiver decides whether a send is safe")

    @staticmethod
    def _entry_identity(entry, index=0) -> str:
        native = entry_native_id(entry)
        if native:
            return f"id:{native}"
        digest = hashlib.sha256(
            f"{entry_role(entry)}\n{entry_text(entry)}".encode()
        ).hexdigest()[:16]
        return f"h{index}:{digest}"

    @staticmethod
    def _entry_ts(entry):
        """Native evidence time carried by the entry itself, or None."""
        if not isinstance(entry, dict):
            return None
        for key in ("at", "timestamp", "ts", "created_at", "time"):
            value = entry.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
        return None

    def observe(self, binding: Binding) -> Observation:
        with self._lifecycle():
            return self._observe_inner(binding)

    def _observe_inner(self, binding: Binding) -> Observation:
        """Liveness under exact custody.

        Evidence is current-turn and role-specific: only anchored
        RUN-STATUS declared lines in ASSISTANT entries after the last
        submitted USER entry count. Historical terminal lines from
        earlier turns, user-authored status text, and incidental
        mid-sentence mentions never become the current outcome, and a
        genuinely new user turn clears the prior terminal state.
        ``target_activity_at`` is the native time carried by the
        evidencing entry itself (None when the target reports no
        time) — never observation time — keyed by stable turn/message
        identity, so delayed first observation, incomplete-then-
        restored history and supervisor restarts cannot refresh old
        evidence. Unreadable or role-less history stays UNKNOWN, and
        an unconfirmed stop reports BLOCKED (unresolved custody).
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
        if ((eff.watermark or {}).get("stop_unconfirmed") or {}).get("state") == "unconfirmed":
            obs.status = LivenessStatus.BLOCKED
            obs.reason = ("unconfirmed stop: custody is unresolved (the "
                          "close was never confirmed by the relay tab "
                          "list); not ordinary liveness")
            obs.next_mover = ("the binding owner: verify the recorded "
                              "tab before any replacement")
            return obs
        try:
            _, targets = self._probe()
        except _TRANSPORT_EXC as exc:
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
        except _TRANSPORT_EXC as exc:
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
        if last_user >= 0:
            turn_id = (f"{self._entry_identity(entries[last_user], last_user)}"
                       f"|turn{turn_no}")
        else:
            turn_id = "no-user-turn"
        matches = []          # (outcome, line, entry_index)
        for idx in range(last_user + 1, len(entries)):
            entry = entries[idx]
            if entry_role(entry) != "assistant":
                continue
            for m in TERMINAL_RE.finditer(entry_text(entry) or ""):
                matches.append((m.group(1).upper(), m.group(0), idx))
        if matches:
            outcome, last_line, evidence_idx = matches[-1]
            obs.terminal_outcome = outcome
            fingerprint = (f"{turn_id}|{outcome}|"
                           f"{self._entry_identity(entries[evidence_idx], evidence_idx)}"
                           f"|{last_line}")
            native_at = self._entry_ts(entries[evidence_idx])
            if self.store is not None:
                obs.target_activity_at = self.store.record_activity_evidence(
                    eff.binding_id, fingerprint, turn_id, native_at)
            else:
                cached = self._activity_cache.get(eff.binding_id)
                if cached is not None and cached.get("fingerprint") == fingerprint:
                    if native_at is not None:
                        cached["at"] = native_at
                    obs.target_activity_at = cached.get("at")
                else:
                    self._activity_cache[eff.binding_id] = {
                        "fingerprint": fingerprint, "turn_id": turn_id,
                        "at": native_at}
                    obs.target_activity_at = native_at
            obs.status = {"DONE": LivenessStatus.DONE, "BLOCKED": LivenessStatus.BLOCKED,
                          "WAITING": LivenessStatus.WAITING,
                          "RUNNING": LivenessStatus.RUNNING}[outcome]
            reason = ("current-turn assistant RUN-STATUS (reported outcome)")
            if len(matches) > 1:
                reason += f"; {len(matches)} RUN-STATUS lines this turn, last wins"
            obs.reason = reason
            return obs
        # No terminal evidence in the current turn: any earlier DONE is
        # history, not current activity. Only a genuinely new turn
        # clears recorded evidence; an incomplete read of the SAME
        # turn keeps it, so restored evidence cannot be refreshed.
        if self.store is not None:
            obs.target_activity_at = self.store.clear_activity_for_new_turn(
                eff.binding_id, turn_id)
        else:
            cached = self._activity_cache.get(eff.binding_id)
            if cached is not None and cached.get("turn_id") not in (None, turn_id):
                self._activity_cache.pop(eff.binding_id, None)
                cached = None
            obs.target_activity_at = cached.get("at") if cached else None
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
        except _TRANSPORT_EXC as exc:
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
        def mark_unconfirmed(detail):
            # An unconfirmed close is unresolved custody, persisted so
            # later observation reports BLOCKED (never ordinary
            # liveness) and recovery cannot replace the target.
            eff.watermark = {**(eff.watermark or {}),
                             "stop_unconfirmed": {
                                 "state": "unconfirmed",
                                 "target_id": eff.native_id,
                                 "detail": detail,
                                 "at": time.time()}}
            self._persist(eff)

        try:
            confirmed = self.backend.close_target(eff.native_id)
            _, targets = self._probe()
        except _TRANSPORT_EXC as exc:
            mark_unconfirmed(str(exc))
            return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id,
                                  reason=f"close unconfirmed: {exc}",
                                  next_mover="verify the tab list before reporting stopped")
        still_there = any(t.get("id") == eff.native_id for t in targets)
        if confirmed and not still_there:
            eff.custody = "retired"
            watermark = dict(eff.watermark or {})
            watermark.pop("stop_unconfirmed", None)
            eff.watermark = watermark
            self._persist(eff)
            return DeliveryResult(DeliveryStatus.ACCEPTED, eff.binding_id,
                                  receipt=f"stopped:{eff.native_id}",
                                  target=eff.native_id,
                                  reason="relay confirmed close and the tab is absent")
        mark_unconfirmed("close not confirmed by relay tab list")
        return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id,
                              reason="close not confirmed by relay tab list; "
                                     "custody recorded as unresolved",
                              next_mover="the binding owner checks the tab before any replacement")

    def _persist(self, binding: Binding):
        if self.store is not None:
            self.store.put_binding(binding)
