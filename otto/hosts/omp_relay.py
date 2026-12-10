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
from datetime import datetime, timezone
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
MAX_HTTP_BYTES = 1 << 20            # 1 MiB per discovery response
HTTP_DEADLINE_SECONDS = 10.0        # overall discovery reception bound

# Socket/OS failures and malformed-relay shape failures (missing keys,
# non-object JSON, wrong types) at adapter boundaries are transport
# failures: every one normalizes to a structured UNKNOWN outcome and
# never escapes as KeyError/AttributeError/TypeError/ValueError.
_TRANSPORT_EXC = (RelayUnavailable, OSError, TimeoutError, KeyError,
                  AttributeError, TypeError, ValueError)


class _WebSocket:
    """Minimal client websocket sufficient for CDP JSON messages."""

    def __init__(self, url: str, timeout: float = 15.0):
        try:
            self._connect(url, timeout)
        except BaseException:
            sock = getattr(self, "sock", None)
            if sock is not None:
                try:
                    sock.close()
                except (OSError, AttributeError):
                    pass
            raise

    def _connect(self, url: str, timeout: float = 15.0):
        try:
            hostport, path = url.split("://", 1)[1].split("/", 1)
        except (AttributeError, IndexError, TypeError, ValueError) as exc:
            raise RelayUnavailable(
                f"malformed websocket URL {url!r}: {exc}") from exc
        host, _, port = hostport.partition(":")
        if not host:
            raise RelayUnavailable(f"malformed websocket URL {url!r}: no host")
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
        lines = head.decode("iso-8859-1", "replace").splitlines()
        status_parts = lines[0].split() if lines else []
        if len(status_parts) < 2 or status_parts[1] != "101":
            raise RelayUnavailable(f"websocket handshake failed: {head[:120]!r}")
        headers = {}
        for line in lines[1:]:
            name, _, value = line.partition(":")
            if name.strip():
                headers.setdefault(name.strip().lower(), []).append(
                    value.strip())
        if "websocket" not in ",".join(
                headers.get("upgrade", [])).lower():
            raise RelayUnavailable(
                "websocket handshake failed: missing Upgrade: websocket")
        expected_accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
        ).digest()).decode()
        if expected_accept not in headers.get("sec-websocket-accept", []):
            raise RelayUnavailable(
                "websocket handshake failed: Sec-WebSocket-Accept mismatch")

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
        fragmented = False
        while True:
            self._fill(2, deadline)
            b0, b1 = self._pending[0], self._pending[1]
            self._pending = self._pending[2:]
            fin, opcode, ln = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
            # Protocol validation: no RSV extensions, server frames are
            # never masked, control frames are single unfragmented small
            # frames, and fragmentation sequences must be well formed
            # (a continuation with no message in progress, or a new data
            # frame inside a fragmented message, is a broken relay).
            if b0 & 0x70:
                raise RelayUnavailable("websocket frame has RSV bits set")
            if b1 & 0x80:
                raise RelayUnavailable("websocket server frame is masked")
            if opcode >= 8:
                if opcode not in (8, 9, 10):
                    raise RelayUnavailable(
                        f"websocket unknown control opcode {opcode}")
                if not fin:
                    raise RelayUnavailable(
                        "websocket fragmented control frame")
                if ln > 125:
                    raise RelayUnavailable(
                        "websocket control frame exceeds 125 bytes")
            elif opcode == 0:
                if not fragmented:
                    raise RelayUnavailable(
                        "websocket continuation frame without a "
                        "fragmented message in progress")
            elif opcode in (1, 2):
                if fragmented:
                    raise RelayUnavailable(
                        "websocket new data frame inside a fragmented "
                        "message")
            else:
                raise RelayUnavailable(
                    f"websocket unknown opcode {opcode}")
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
            if opcode in (1, 2) and not fin:
                fragmented = True
            if fin:
                return payload
            fragmented = True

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
            if not isinstance(got, dict):
                raise RelayUnavailable(
                    f"{method}: non-object CDP response {type(got).__name__}")
            if got.get("id") == _id[0]:
                if "error" in got:
                    raise RelayUnavailable(f"{method}: {got['error']}")
                result = got.get("result", {})
                if not isinstance(result, dict):
                    raise RelayUnavailable(
                        f"{method}: non-object CDP result "
                        f"{type(result).__name__}")
                return result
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


def entry_native_ts(entry):
    """Native evidence time carried by the entry itself (epoch seconds).

    Accepts numeric epoch seconds/milliseconds and ISO-8601 strings;
    anything else (including observation time, which is never stored
    on an entry) yields None. Booleans are not timestamps.
    """
    if not isinstance(entry, dict):
        return None
    for key in ("at", "timestamp", "ts", "created_at", "time",
                "datetime"):
        value = entry.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            ts = float(value)
            if ts > 1e11:      # epoch milliseconds
                ts /= 1000.0
            return ts if ts > 0 else None
        if isinstance(value, str) and value.strip():
            text = value.strip()
            try:
                ts = float(text)
            except ValueError:
                try:
                    parsed = datetime.fromisoformat(
                        text.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return parsed.timestamp()
            if ts > 1e11:
                ts /= 1000.0
            return ts if ts > 0 else None
    return None


def _payload_matches(text, payload) -> bool:
    """Exact submitted-payload equality (surrounding whitespace aside).

    Extended, altered, or marker-only text never matches a known
    payload: the whole submitted USER entry must equal what was sent.
    """
    return payload.strip() == (text or "").strip()


def _stable_candidate(entry, pre_ids, boundary_at) -> bool:
    """Stable-native-evidence gate for one acceptance candidate.

    The entry must carry a native message id that was not present in
    the pre-submission history (``pre_ids``) and a native timestamp at
    or after the durable submission boundary. A restored historical
    entry reappearing beyond the positional boundary fails one of
    these checks; an entry with no stable native evidence fails closed.
    """
    native_id = entry_native_id(entry)
    if not native_id or native_id in (pre_ids or set()):
        return False
    if boundary_at is not None:
        ts = entry_native_ts(entry)
        if ts is None or ts < boundary_at:
            return False
    return True


def submitted_user_index(entries, marker, payload=None, start=0,
                         pre_ids=None, require_stable=False,
                         boundary_at=None):
    """Index of the actual submitted USER entry for this delivery.

    Only entries at or after ``start`` (the pre-submission history
    boundary) are considered, so historical entries from the same
    generation never prove a current attempt. With ``require_stable``
    (every adapter acceptance path) the candidate must additionally
    pass :func:`_stable_candidate` against the recorded ``pre_ids``
    and ``boundary_at``. With a known payload the USER entry text must
    equal it exactly; assistant entries, historical markers from an
    earlier generation, and role-less page text never qualify.
    (``payload=None`` is the legacy backend-helper form; adapter
    acceptance paths always pass the recorded payload.)
    """
    if not isinstance(entries, list):
        return None
    if start is None:
        return None
    for i in range(max(0, start), len(entries)):
        entry = entries[i]
        if entry_role(entry) != "user":
            continue
        text = entry_text(entry)
        matched = _payload_matches(text, payload) if payload is not None \
            else marker in text
        if not matched:
            continue
        if require_stable and not _stable_candidate(
                entry, pre_ids, boundary_at):
            continue
        return i
    return None


def correlated_activation(entries, marker, payload=None, start=0,
                          pre_ids=None, require_stable=False,
                          boundary_at=None) -> bool:
    """True only when the turn answering THIS delivery has begun.

    The assistant entry must immediately follow the submitted user
    entry in the sense that no intervening user turn supersedes it: an
    assistant reply after another user message answers that later
    turn, not this delivery. Under ``require_stable`` the assistant
    entry must carry the same stable native evidence as the user entry.
    """
    idx = submitted_user_index(
        entries, marker, payload, start=start, pre_ids=pre_ids,
        require_stable=require_stable, boundary_at=boundary_at)
    if idx is None:
        return False
    for entry in entries[idx + 1:]:
        if entry_role(entry) == "user":
            return False
        if entry_role(entry) == "assistant" and entry_text(entry).strip():
            if require_stable and not _stable_candidate(
                    entry, pre_ids, boundary_at):
                continue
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
        """Discovery GET bounded by total size and overall deadline."""
        deadline = time.time() + HTTP_DEADLINE_SECONDS
        try:
            request = urllib.request.Request(self.base_url + path)
            with urllib.request.urlopen(request, timeout=HTTP_DEADLINE_SECONDS) as r:
                chunks = []
                total = 0
                while True:
                    remaining = deadline - time.time()
                    if remaining <= 0:
                        raise RelayUnavailable(
                            f"relay {path}: reception deadline exceeded")
                    try:
                        r.timeout = remaining
                    except (AttributeError, OSError, ValueError):
                        pass
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_HTTP_BYTES:
                        raise RelayUnavailable(
                            f"relay {path}: response exceeds "
                            f"{MAX_HTTP_BYTES} bytes")
                    chunks.append(chunk)
                return json.loads(b"".join(chunks).decode("utf-8", "replace"))
        except RelayUnavailable:
            raise
        except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
            raise RelayUnavailable(f"relay {path}: {exc}") from exc

    def version(self) -> dict:
        data = self._get("/json/version")
        if not isinstance(data, dict):
            raise RelayUnavailable(
                f"relay /json/version: non-object response "
                f"{type(data).__name__}")
        return data

    def list_targets(self) -> list[dict]:
        data = self._get("/json/list")
        if not isinstance(data, list):
            raise RelayUnavailable(
                f"relay /json/list: non-list response "
                f"{type(data).__name__}")
        return [t for t in data
                if isinstance(t, dict) and t.get("type") == "page"]

    def _browser_ws(self) -> _WebSocket:
        url = self.version().get("webSocketDebuggerUrl")
        if not isinstance(url, str) or not url:
            raise RelayUnavailable(
                "relay /json/version: missing webSocketDebuggerUrl")
        return _WebSocket(url)

    def create_target(self, url: str) -> str:
        ws = self._browser_ws()
        try:
            target_id = ws.call("Target.createTarget",
                                {"url": url, "background": True}).get("targetId")
            if not isinstance(target_id, str) or not target_id:
                raise RelayUnavailable(
                    "Target.createTarget: missing targetId in response")
            return target_id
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
        session_id = ws.call(
            "Target.attachToTarget",
            {"targetId": target_id, "flatten": True}).get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise RelayUnavailable(
                "Target.attachToTarget: missing sessionId in response")
        return session_id

    def _evaluate(self, ws, session_id, expression):
        result = ws.call("Runtime.evaluate",
                         {"expression": expression, "returnByValue": True},
                         session_id=session_id)
        inner = result.get("result")
        if not isinstance(inner, dict):
            raise RelayUnavailable(
                "Runtime.evaluate: malformed result (missing result object)")
        if "exceptionDetails" in inner:
            raise RelayUnavailable(
                f"Runtime.evaluate exception: {inner.get('exceptionDetails')}")
        return inner.get("value")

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
        Each entry carries the target's STABLE NATIVE message identity
        and native timestamp when the DOM reports them: the id comes
        from ``data-message-id``/``data-id``/the element id, the time
        from a ``<time datetime>``, ``data-timestamp``/``data-created-at``
        attribute, converted to epoch seconds. Entries the target gives
        no stable identity/time keep empty/None evidence and fail closed
        in the adapter -- positional identity is never manufactured here.
        """
        ws = self._browser_ws()
        try:
            sid = self._page_session(ws, target_id)
            value = self._evaluate(ws, sid, (
                "(() => [...document.querySelectorAll("
                "'[data-message-author-role]')].map(e => {"
                "const timeEl = e.querySelector('time[datetime]'); "
                "const rawTs = e.getAttribute('data-timestamp') "
                "|| e.getAttribute('data-created-at') "
                "|| (timeEl && timeEl.getAttribute('datetime')) || ''; "
                "let ts = null; "
                "if (rawTs) { const n = Number(rawTs); "
                "if (Number.isFinite(n)) { ts = n > 1e11 ? n / 1000 : n; } "
                "else { const p = Date.parse(rawTs); "
                "ts = Number.isFinite(p) ? p / 1000 : null; } } "
                "return {"
                "role: e.getAttribute('data-message-author-role') || '', "
                "text: e.innerText || '', "
                "id: e.getAttribute('data-message-id') "
                "|| e.getAttribute('data-id') "
                "|| (e.dataset && e.dataset.messageId) || e.id || '', "
                "timestamp: ts};}))()"))
            if not isinstance(value, list):
                # An evaluation failure is unreadable history, never an
                # empty history: callers must not mistake it for a
                # readable-but-empty target.
                raise RelayUnavailable(
                    "submitted-history evaluation returned no entry list")
            entries = []
            for e in value:
                if not isinstance(e, dict):
                    continue
                entries.append({
                    "role": e.get("role") if isinstance(e.get("role"), str) else "",
                    "text": e.get("text") if isinstance(e.get("text"), str) else "",
                    "id": str(e.get("id") or ""),
                    "timestamp": entry_native_ts(e)})
            return entries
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
        pass a check before either records its transition. Every public
        operation runs inside this lock; mutating operations additionally
        refuse outright without a durable store (see ``_require_store``),
        so the storeless path never performs an unserialized native
        mutation.
        """
        if self.store is None:
            yield
            return
        with self.store.lifecycle_lock():
            yield

    def _require_store(self, operation: str, binding_id: str,
                       message_id: str = "", digest: str = ""):
        """REFUSED result when no durable store is configured, else None.

        Durable custody is mandatory at the public adapter boundary for
        every native mutation (start/create/adopt/stop/deliver): without
        a store there is no journal, no lifecycle serialization and no
        custody record, so the operation refuses before any host call.
        """
        if self.store is not None:
            return None
        return DeliveryResult(
            DeliveryStatus.REFUSED, binding_id,
            message_id=message_id, digest=digest,
            reason=f"{operation} refused: no durable binding store "
                   "configured, so custody cannot be recorded or "
                   "serialized; no native mutation performed",
            next_mover="configure a durable --state-dir store, then retry")

    @staticmethod
    def _pending_creation(binding) -> bool:
        intent = (binding.watermark or {}).get("creation_intent") or {}
        return intent.get("state") == "pending"

    @staticmethod
    def _unconfirmed_stop(binding) -> bool:
        stop = (binding.watermark or {}).get("stop_unconfirmed") or {}
        return stop.get("state") == "unconfirmed"

    def _pending_creation_result(self, binding, message_id="", digest=""):
        return DeliveryResult(
            DeliveryStatus.UNKNOWN, binding.binding_id,
            message_id=message_id, digest=digest,
            reason="unresolved tab-creation intent: a previous creation "
                   "is unconfirmed and may already have produced a tab; "
                   "refusing to create, adopt, verify or deliver against "
                   "any target until custody is recorded explicitly",
            next_mover="the binding owner: verify the relay tab list "
                       "and record the created tab explicitly")

    def _unconfirmed_stop_result(self, binding, message_id="", digest=""):
        return DeliveryResult(
            DeliveryStatus.UNKNOWN, binding.binding_id,
            message_id=message_id, digest=digest,
            reason="unconfirmed stop: custody is unresolved (a recorded "
                   "stop intent was never confirmed settled); refusing "
                   "native operations against this binding",
            next_mover="the binding owner: verify the recorded tab "
                       "explicitly before any replacement")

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
        if not isinstance(version, dict):
            raise RelayUnavailable(
                f"relay version response is not an object "
                f"({type(version).__name__})")
        targets = self.backend.list_targets()
        if not isinstance(targets, list) \
                or any(not isinstance(t, dict) for t in targets):
            raise RelayUnavailable(
                "relay target list response is not a list of objects")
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
        if self._unconfirmed_stop(eff):
            custody_reason = ("unconfirmed stop: custody is unresolved; "
                              "not ordinary liveness")
            exact = None
        registered = self.store is not None and self.store.get_binding(
            eff.binding_id) is not None
        # Start is evidenced while the relay answers, a durable store
        # records custody, and the binding is not retired: creation
        # needs no pre-existing tab, recorded sessions verify exact
        # custody in start() itself. Storeless start refuses (no durable
        # custody), an unconfirmed stop or unresolved creation blocks,
        # and wake/resume/stop additionally require registration below.
        if eff.custody != "retired" and not err and self.store is not None \
                and not self._unconfirmed_stop(eff) \
                and not self._pending_creation(eff):
            c = caps["start"]
            c.supported, c.evidence, c.evidence_at = True, ev, now
            c.detail = ("create a tab under this binding, or verify/adopt an "
                        "explicitly recorded exact target")
        else:
            caps["start"].detail = err or "binding is retired"
        # Wake/resume/observe require exact custody of a recorded target
        # right now; a reachable relay alone is not per-binding evidence.
        # Wake/resume additionally require DURABLE registration: an
        # unregistered caller-supplied binding cannot deliver before
        # custody is established through start (see deliver()).
        for name in ("wake", "resume", "observe"):
            c = caps[name]
            if exact is not None and (name == "observe" or registered):
                c.supported, c.evidence, c.evidence_at = True, ev, now
                c.detail = "exact native id+URL custody verified on the live relay"
            elif exact is not None:
                c.detail = ("binding is not registered in the durable "
                            "store; establish custody via start first")
            else:
                c.detail = custody_reason or "no exact custody target"
        if eff.owned and exact is not None and registered:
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
            refused = self._require_store(
                "start", binding.binding_id)
            if refused is not None:
                return refused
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
        refused = self._require_store("start", binding.binding_id)
        if refused is not None:
            return refused
        # Unresolved custody precedes EVERY route below -- native-id
        # verification, explicit adoption and creation alike. An
        # unconfirmed stop or a pending creation intent means a prior
        # native mutation may already have taken effect unrecorded;
        # verifying/adopting a caller-supplied native id here could
        # silently claim exactly that uncertain tab.
        if self._unconfirmed_stop(binding):
            return self._unconfirmed_stop_result(binding)
        if self._pending_creation(binding):
            return self._pending_creation_result(binding)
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
        with self._lifecycle():
            return self._recover_inner(binding, kind=kind, cap=cap)

    def _recover_inner(self, binding: Binding, kind: str = "crash",
                       cap: int = 3):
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
        # A known unconfirmed stop is BLOCKED custody, consistently in
        # recovery as in observation/lifecycle -- never generic UNKNOWN
        # liveness and never a consumed restart attempt.
        if self._unconfirmed_stop(eff):
            result = self._unconfirmed_stop_result(eff)
            return Observation(
                LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                reason=result.reason,
                next_mover=result.next_mover), result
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
        # custody never creates a replacement. A known unconfirmed stop
        # stays BLOCKED here too, never generic UNKNOWN liveness.
        if self._unconfirmed_stop(eff) \
                or "unconfirmed stop" in (result.reason or ""):
            obs.status = LivenessStatus.BLOCKED
            obs.reason = result.reason
            obs.next_mover = result.next_mover
            return obs, result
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
        if self._unconfirmed_stop(binding):
            return self._unconfirmed_stop_result(binding)
        # Pending creation guards every route, with or without a
        # caller-supplied native id.
        if self._pending_creation(binding):
            return self._pending_creation_result(binding)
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
            if self._unconfirmed_stop(eff):
                return self._unconfirmed_stop_result(
                    eff, message_id=message_id, digest=digest)
            if self._pending_creation(eff):
                return self._pending_creation_result(
                    eff, message_id=message_id, digest=digest)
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
        # Durable custody establishment precedes delivery: an
        # unregistered caller-supplied binding (even one naming a real
        # tab) cannot deliver until start() has established and recorded
        # custody. Registration alone does not re-point custody --
        # _effective has already refused any conflicting identity.
        if self.store.get_binding(binding.binding_id) is None:
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                message_id=message_id, digest=digest,
                reason="unregistered binding: durable custody has not "
                       "been established for this binding; refusing to "
                       "deliver before start records custody; not sent",
                next_mover="the binding owner: start this binding "
                           "explicitly first")
        marker = self._strong_marker(binding, message_id, digest)
        payload = f"{marker}\n{text}" if text else marker
        # Existing-entry classification is read-only first: settled
        # receipts stand, pending entries reconcile (never resend), and
        # changed-payload conflicts are recorded -- none of these paths
        # claims a new submission. Only a genuinely new (or affirmatively
        # refused) identity proceeds to probe/pre-read/claim below, so
        # the durable boundary is recorded in the SAME transaction as
        # the claim: a crash after the claim always leaves a boundary,
        # and a crash before it leaves no entry reconciliation could
        # ever settle against the whole history.
        existing = self.store.journal_find(
            binding.binding_id, binding.generation, message_id)
        if existing is not None:
            recorded_payload = existing.get("payload") or ""
            payload_conflict = (
                existing.get("digest") != digest
                or (recorded_payload and recorded_payload != payload))
            if payload_conflict:
                self.store.journal_conflict(
                    binding.binding_id, binding.generation, message_id,
                    digest, marker)
                return DeliveryResult(
                    DeliveryStatus.REFUSED, binding.binding_id,
                    message_id=message_id, digest=digest,
                    reason="same logical message_id with a changed payload "
                           "is a conflict, not a new delivery; not sent",
                    next_mover="the named manual receiver: resolve the "
                               "conflicting payload under this logical "
                               "message_id")
            state = existing.get("state", "pending")
            if state in BindingStore.SETTLED_STATES:
                return DeliveryResult(
                    DeliveryStatus(state),
                    binding_id=binding.binding_id,
                    message_id=message_id, digest=digest,
                    receipt=existing.get("receipt", ""),
                    target=binding.native_id,
                    reason="already delivered under this generation; "
                           "existing receipt reused, not resent")
            if state in ("pending", "unknown"):
                # Crash-after-submit (or lost acknowledgement): a previous
                # controller claimed this identity and may already have
                # sent. Never send again; reconcile or pause UNKNOWN.
                return self._reconcile_entry(
                    binding, message_id, digest, marker,
                    payload=recorded_payload or None,
                    boundary=existing.get("pre_count"),
                    pre_ids=existing.get("pre_ids"),
                    boundary_at=existing.get("boundary_at"))
        # Probe and custody BEFORE any claim: an initial probe failure
        # creates no journal entry, so it can never later be reconciled
        # into acceptance against the entire history.
        try:
            _, targets = self._probe()
        except _TRANSPORT_EXC as exc:
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason=f"relay unreachable before send: {exc}; no claim "
                       "recorded, nothing can settle from this attempt",
                next_mover="reconcile when the relay is back; do not "
                           "resend blindly")
        target, custody_reason = self._custody_check(binding, targets)
        if target is None or not binding.native_id:
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                message_id=message_id, digest=digest,
                reason=("exact target custody check failed: "
                        f"{custody_reason or 'binding has no recorded native id'}; not sent"),
                next_mover="the binding owner: start this binding explicitly first")
        # Pre-submission boundary: snapshot submitted history BEFORE the
        # claim and BEFORE sending. Acceptance may only use entries
        # appended after this boundary -- by stable native id (not in
        # pre_ids) and native timestamp (at/after boundary_at) -- so
        # matching history already present (same generation included),
        # or restored later after an incomplete read, can never prove
        # this attempt while the current text sits unsubmitted in the
        # composer. A failed pre-read sends nothing and claims nothing.
        boundary_at = time.time()
        try:
            pre_entries = self._submitted_entries(binding)
        except _TRANSPORT_EXC as exc:
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason=f"pre-submission history read failed; nothing "
                       f"sent: {exc}",
                next_mover="restore relay/page access, then retry")
        if not isinstance(pre_entries, list):
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason="pre-submission history is not a submitted-entry "
                       "list; nothing sent",
                next_mover="restore relay/page access, then retry")
        if any(not entry_native_id(e) for e in pre_entries):
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason="pre-submission history lacks stable native "
                       "message ids; acceptance cannot be evidenced "
                       "against it, so nothing is sent",
                next_mover="restore a target that reports stable native "
                           "message ids, then retry")
        boundary = len(pre_entries)
        pre_ids = [entry_native_id(e) for e in pre_entries]
        # Atomic claim+boundary: the durable submission boundary is
        # recorded in the same transaction as the claim, BEFORE
        # send_text. A crash after the claim reconciles only against
        # stable-id/timestamp evidence after this boundary; a missing
        # boundary (legacy entry) can never settle acceptance.
        claim = self.store.journal_claim(
            binding.binding_id, binding.generation, message_id, digest,
            marker, payload=payload, pre_count=boundary,
            pre_ids=pre_ids, boundary_at=boundary_at)
        key = claim["key"]
        entry = claim["entry"]
        if claim["outcome"] == "conflict":
            return DeliveryResult(
                DeliveryStatus.REFUSED, binding.binding_id,
                message_id=message_id, digest=digest,
                reason="same logical message_id with a changed payload "
                       "is a conflict, not a new delivery; not sent",
                next_mover="the named manual receiver: resolve the "
                           "conflicting payload under this logical "
                           "message_id")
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
            return self._reconcile_entry(
                binding, message_id, digest, marker,
                payload=entry.get("payload") or None,
                boundary=entry.get("pre_count"),
                pre_ids=entry.get("pre_ids"),
                boundary_at=entry.get("boundary_at"))
        try:
            self.backend.send_text(binding.native_id, payload)
        except _TRANSPORT_EXC as exc:
            result = DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                    message_id=message_id, digest=digest,
                                    reason=f"send outcome unconfirmed: {exc}",
                                    next_mover="reconcile by marker before any resend")
            self.store.journal_result(key, result)
            return result
        return self._verify(binding, message_id, digest, marker, payload,
                            mode, key, boundary=boundary,
                            pre_ids=pre_ids, boundary_at=boundary_at)

    def _submitted_entries(self, binding):
        """Submitted history entries for the exact target, or raise."""
        return self.backend.history_entries(binding.native_id)

    def _verify(self, binding, message_id, digest, marker, payload, mode,
                key, boundary=None, pre_ids=None, boundary_at=None) -> DeliveryResult:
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
        # submitted payload AND carry stable native evidence (native id
        # absent from pre_ids, native timestamp at/after boundary_at).
        # Assistant-role markers, historical (pre-boundary) markers,
        # restored-after-incomplete-read entries, composer text and
        # tampered payloads do not count. A missing durable boundary
        # (boundary/boundary_at/pre_ids None) can never settle: without
        # it there is no evidence this attempt was ever submitted.
        if boundary is None or boundary_at is None or pre_ids is None \
                or submitted_user_index(
                    entries, marker, payload, start=boundary,
                    pre_ids=set(pre_ids), require_stable=True,
                    boundary_at=boundary_at) is None:
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id, message_id=message_id,
                digest=digest,
                reason="exact submitted user entry not found with stable "
                       "native evidence after the durable submission "
                       "boundary (marker, generation, payload, native id "
                       "and native timestamp must all match a submitted "
                       "user message; composer/page/assistant/historical "
                       "text is not acceptance evidence)",
                next_mover="reconcile by marker; a second send needs affirmative not-sent evidence")
            if key:
                self.store.journal_result(key, result)
            return result
        # Correlated activation is computed from the same submitted
        # history, never trusted from a backend flag: the assistant
        # entry answering this delivery, with no intervening user turn.
        correlated = correlated_activation(
            entries, marker, payload, start=boundary,
            pre_ids=set(pre_ids), require_stable=True,
            boundary_at=boundary_at)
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
                         payload=None, boundary=None, pre_ids=None,
                         boundary_at=None) -> DeliveryResult:
        """Settle a pending/unknown entry from submitted history. Never sends.

        Requires a recorded original attempt: the journal entry's exact
        persisted payload AND its durable pre-submission boundary
        (pre_count, pre_ids, boundary_at recorded atomically with the
        claim). Without a recorded boundary, reconciliation cannot
        manufacture a settled receipt from whatever history happens to
        contain -- a missing boundary is never defaulted to zero, so a
        crash after claim but before boundary/send, or an initial probe
        failure, stays UNKNOWN forever against historical entries.
        """
        key = self.store.journal_key(binding.binding_id, binding.generation,
                                     message_id, digest) \
            if self.store is not None else None
        if payload is None and self.store is not None:
            existing = self.store.journal_find(
                binding.binding_id, binding.generation, message_id)
            if existing is not None:
                payload = existing.get("payload") or None
                if boundary is None:
                    boundary = existing.get("pre_count")
                if pre_ids is None:
                    pre_ids = existing.get("pre_ids")
                if boundary_at is None:
                    boundary_at = existing.get("boundary_at")
        if payload and (boundary is None or boundary_at is None
                        or pre_ids is None):
            result = DeliveryResult(
                DeliveryStatus.UNKNOWN, binding.binding_id,
                message_id=message_id, digest=digest,
                reason="no durable submission boundary was recorded for "
                       "this attempt before any send; reconciliation "
                       "refuses to settle acceptance against the whole "
                       "history (a missing boundary is never zero)",
                next_mover="a human/manual receiver decides whether a "
                           "send is safe")
            if key:
                self.store.journal_result(key, result)
            return result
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
        if submitted_user_index(
                entries, marker, payload, start=boundary,
                pre_ids=set(pre_ids), require_stable=True,
                boundary_at=boundary_at) is not None:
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
        if self._unconfirmed_stop(eff):
            return self._unconfirmed_stop_result(
                eff, message_id=message_id, digest=digest)
        if self._pending_creation(eff):
            return self._pending_creation_result(
                eff, message_id=message_id, digest=digest)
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
                    boundary=entry.get("pre_count"),
                    pre_ids=entry.get("pre_ids"),
                    boundary_at=entry.get("boundary_at"))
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
        """Stable native identity only; positional fallback is NOT identity.

        Returns ``""`` when the target reports no native id: callers must
        treat the turn/outcome as UNKNOWN rather than manufacture an
        identity from position and text hash, which is unstable under
        partial history reads.
        """
        native = entry_native_id(entry)
        return f"id:{native}" if native else ""

    @staticmethod
    def _entry_ts(entry):
        """Native evidence time carried by the entry itself, or None."""
        return entry_native_ts(entry)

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
        if self._unconfirmed_stop(eff):
            obs.status = LivenessStatus.BLOCKED
            obs.reason = ("unconfirmed stop: custody is unresolved (the "
                          "close was never confirmed by the relay tab "
                          "list); not ordinary liveness")
            obs.next_mover = ("the binding owner: verify the recorded "
                              "tab before any replacement")
            return obs
        if self._pending_creation(eff):
            obs.status = LivenessStatus.BLOCKED
            obs.reason = ("unresolved tab-creation intent: custody is "
                          "uncertain and no target can be verified or "
                          "replaced until the created tab is recorded "
                          "explicitly")
            obs.next_mover = ("the binding owner: verify the relay tab "
                              "list and record the created tab explicitly")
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
        # Current-turn identity is the LAST USER entry's STABLE NATIVE
        # ID -- never a positional turn counter, which shifts under
        # partial reads. Without a stable native id (or without any
        # submitted user turn to anchor to) the current outcome is
        # UNKNOWN and recorded activity is left untouched: an incomplete
        # history omitting the newer turn must not resurrect an earlier
        # DONE, and a backend supplying no stable ids cannot classify.
        turn_native = entry_native_id(entries[last_user]) \
            if last_user >= 0 else ""
        if not turn_native:
            obs.reason = ("no stable native identity for the current "
                          "user turn (target reports no native message "
                          "id); current-turn outcome stays UNKNOWN "
                          "rather than relying on positional identity")
            obs.next_mover = "the target session reports its outcome, or a named manual receiver"
            return obs
        turn_id = f"id:{turn_native}"
        matches = []          # (outcome, line, entry_index)
        for idx in range(last_user + 1, len(entries)):
            entry = entries[idx]
            if entry_role(entry) != "assistant":
                continue
            for m in TERMINAL_RE.finditer(entry_text(entry) or ""):
                matches.append((m.group(1).upper(), m.group(0), idx))
        if matches:
            outcome, last_line, evidence_idx = matches[-1]
            evidence_native = entry_native_id(entries[evidence_idx])
            if not evidence_native:
                obs.reason = ("terminal evidence carries no stable "
                              "native message id; current outcome stays "
                              "UNKNOWN rather than relying on positional "
                              "identity")
                obs.next_mover = "the target session reports its outcome, or a named manual receiver"
                return obs
            fingerprint = (f"{turn_id}|{outcome}|"
                           f"id:{evidence_native}|{last_line}")
            native_at = self._entry_ts(entries[evidence_idx])
            # Superseded-evidence guard: if a newer turn has already
            # superseded this fingerprint (durably recorded), a partial
            # history showing only the old turn cannot resurrect it.
            # Native-timestamp ordering is a second layer: evidence
            # strictly older than the recorded current turn's activity
            # belongs to a superseded turn.
            if self.store is not None:
                state = self.store.activity_state(eff.binding_id)
                recorded_at = state.get("target_activity")
                if fingerprint in (state.get("superseded_fingerprints") or []) \
                        or (state.get("turn_id") not in (None, turn_id)
                            and native_at is not None
                            and recorded_at is not None
                            and native_at < recorded_at):
                    obs.target_activity_at = recorded_at
                    obs.reason = ("superseded turn evidence: this "
                                  "RUN-STATUS belongs to an earlier turn "
                                  "already superseded by a newer "
                                  "submitted turn; a partial history "
                                  "cannot resurrect it")
                    obs.next_mover = "the target session reports its current-turn outcome, or a named manual receiver"
                    return obs
                obs.terminal_outcome = outcome
                obs.target_activity_at = self.store.record_activity_evidence(
                    eff.binding_id, fingerprint, turn_id, native_at)
            else:
                cached = self._activity_cache.get(eff.binding_id)
                if cached is not None and fingerprint in (
                        cached.get("superseded_fingerprints") or set()):
                    obs.target_activity_at = cached.get("at")
                    obs.reason = ("superseded turn evidence: this "
                                  "RUN-STATUS belongs to an earlier turn "
                                  "already superseded by a newer "
                                  "submitted turn; a partial history "
                                  "cannot resurrect it")
                    obs.next_mover = "the target session reports its current-turn outcome, or a named manual receiver"
                    return obs
                obs.terminal_outcome = outcome
                if cached is not None \
                        and cached.get("fingerprint") == fingerprint:
                    # Immutable for an unchanged fingerprint (no-store
                    # mirror of record_activity_evidence).
                    obs.target_activity_at = cached.get("at")
                else:
                    superseded = set(
                        (cached or {}).get("superseded_fingerprints") or set())
                    if cached is not None and cached.get("fingerprint") \
                            and cached.get("turn_id") != turn_id:
                        superseded.add(cached["fingerprint"])
                    self._activity_cache[eff.binding_id] = {
                        "fingerprint": fingerprint, "turn_id": turn_id,
                        "at": native_at,
                        "superseded_fingerprints": superseded}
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
                # Retain the superseded fingerprint so a later partial
                # read showing only the old turn cannot resurrect it.
                superseded = set(
                    cached.get("superseded_fingerprints") or set())
                if cached.get("fingerprint"):
                    superseded.add(cached["fingerprint"])
                self._activity_cache[eff.binding_id] = {
                    "fingerprint": None, "turn_id": turn_id, "at": None,
                    "superseded_fingerprints": superseded}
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
        refused = self._require_store("stop", binding.binding_id)
        if refused is not None:
            return refused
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
        if self._pending_creation(eff):
            return self._pending_creation_result(eff)
        if self.store.get_binding(eff.binding_id) is None:
            return DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason="unregistered binding: durable custody has not "
                       "been established for this binding; refusing to "
                       "close any tab for it",
                next_mover="the binding owner: start this binding "
                           "explicitly first")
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

        # Persist stop INTENT before the native close, and retain it
        # until confirmed settlement below. A controller dying during
        # close -- after the native effect but before any outcome write
        # -- therefore still leaves durable unresolved-stop evidence:
        # the next supervisor reports BLOCKED, never ordinary target
        # disappearance. If the intent cannot be recorded durably, the
        # tab is not closed at all.
        mark_unconfirmed("close intent recorded; outcome unconfirmed")
        persisted = self.store.get_binding(eff.binding_id) \
            if self.store is not None else None
        if persisted is None or not self._unconfirmed_stop(persisted):
            return DeliveryResult(
                DeliveryStatus.UNKNOWN, eff.binding_id,
                reason="durable stop intent could not be recorded; "
                       "tab not closed",
                next_mover="configure a durable --state-dir store, then retry stop")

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
            settled = self.store.get_binding(eff.binding_id) \
                if self.store is not None else None
            if settled is None or self._unconfirmed_stop(settled):
                return DeliveryResult(
                    DeliveryStatus.UNKNOWN, eff.binding_id,
                    reason="close confirmed by relay but retirement "
                           "could not be recorded durably; stop intent "
                           "stays unresolved",
                    next_mover="the binding owner: verify the recorded "
                               "tab before reporting stopped")
            return DeliveryResult(DeliveryStatus.ACCEPTED, eff.binding_id,
                                  receipt=f"stopped:{eff.native_id}",
                                  target=eff.native_id,
                                  reason="relay confirmed close and the tab is absent")
        mark_unconfirmed("close not confirmed by relay tab list")
        return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id,
                              reason="close not confirmed by relay tab list; "
                                     "custody recorded as unresolved",
                              next_mover="the binding owner checks the tab before any replacement")

    def _persist(self, binding: Binding) -> bool:
        if self.store is None:
            return False
        return self.store.put_binding(binding)
