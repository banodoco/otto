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
import http.client
import io
import ipaddress
import json
import math
import os
import re
import socket
import struct
import shutil
import subprocess
import time
import uuid
from urllib.parse import urlsplit
from datetime import datetime
from html.parser import HTMLParser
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
WS_HANDSHAKE_SECONDS = 15.0         # overall websocket upgrade bound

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
        handshake_deadline = time.monotonic() + timeout
        try:
            parsed = urlsplit(url)
            if (parsed.scheme != "ws" or not parsed.hostname or parsed.username
                    or parsed.password or parsed.fragment):
                raise ValueError("unsupported or malformed websocket URL")
            hostport = parsed.netloc
            path = parsed.path.lstrip("/") or ""
            if parsed.query:
                path += "?" + parsed.query
            self.sock = socket.create_connection(
                (parsed.hostname, parsed.port or 80), timeout=timeout)
        except (OSError, TimeoutError, ValueError) as exc:
            raise RelayUnavailable(
                f"websocket connection failed: {exc}") from exc
        key = base64.b64encode(os.urandom(16)).decode()
        try:
            remaining = handshake_deadline - time.monotonic()
            if remaining <= 0:
                raise RelayUnavailable("websocket handshake timed out")
            self.sock.settimeout(remaining)
            self.sock.sendall((
                f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        except (OSError, TimeoutError) as exc:
            raise RelayUnavailable(
                f"websocket handshake send failed: {exc}") from exc
        buf = b""
        while b"\r\n\r\n" not in buf:
            remaining = handshake_deadline - time.monotonic()
            if remaining <= 0:
                raise RelayUnavailable("websocket handshake timed out")
            try:
                self.sock.settimeout(remaining)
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
        lines = head.decode("iso-8859-1").split("\r\n")
        if any("\r" in line or "\n" in line for line in lines):
            raise RelayUnavailable("malformed websocket handshake line endings")
        status_parts = lines[0].split() if lines else []
        if len(status_parts) < 2 or status_parts[:2] != ["HTTP/1.1", "101"]:
            raise RelayUnavailable(f"websocket handshake failed: {head[:120]!r}")
        headers = {}
        for line in lines[1:]:
            name, sep, value = line.partition(":")
            if not sep or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+", name):
                raise RelayUnavailable("malformed websocket handshake header")
            headers.setdefault(name.lower(), []).append(value.strip())
        def tokens(name):
            return {v.strip().lower() for h in headers.get(name, []) for v in h.split(",")}
        if ("websocket" not in tokens("upgrade") or "upgrade" not in tokens("connection")
                or headers.get("sec-websocket-extensions")
                or headers.get("sec-websocket-protocol")):
            raise RelayUnavailable(
                "websocket handshake failed: missing Upgrade: websocket")
        expected_accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
        ).digest()).decode()
        if headers.get("sec-websocket-accept", []) != [expected_accept]:
            raise RelayUnavailable(
                "websocket handshake failed: Sec-WebSocket-Accept mismatch")

    def _send_frame(self, payload: bytes, opcode: int = 1, deadline=None):
        if len(payload) > MAX_WS_FRAME_BYTES:
            raise RelayUnavailable("websocket outbound frame exceeds size limit")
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
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RelayUnavailable("websocket write deadline exceeded")
                self.sock.settimeout(remaining)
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
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RelayUnavailable(
                    "websocket frame reception timed out")
            try:
                self.sock.settimeout(remaining)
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
            deadline = time.monotonic() + 30
        payload = b""
        fragmented = False
        while True:
            if time.monotonic() >= deadline:
                raise RelayUnavailable("websocket frame reception timed out")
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
                if ln < 126:
                    raise RelayUnavailable("noncanonical websocket frame length")
            elif ln == 127:
                self._fill(8, deadline)
                ln = struct.unpack("!Q", self._pending[:8])[0]
                self._pending = self._pending[8:]
                if ln < 65536 or ln >= 1 << 63:
                    raise RelayUnavailable("invalid websocket frame length")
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
                self._send_frame(frame, opcode=10, deadline=deadline)
                continue
            if opcode == 8:
                raise RelayUnavailable("websocket peer closed during CDP call")
            if opcode == 10:
                continue
            payload += frame
            if opcode in (1, 2) and not fin:
                fragmented = True
            if fin:
                return payload
            fragmented = True

    def call(self, method: str, params: dict | None = None,
             session_id: str | None = None) -> dict:
        self._next_id = getattr(self, "_next_id", 0) + 1
        request_id = self._next_id
        msg: dict = {"id": request_id, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        deadline = time.monotonic() + 30
        self._send_frame(json.dumps(msg).encode(), deadline=deadline)
        while time.monotonic() < deadline:
            raw = self._recv_msg(deadline)
            try:
                got = json.loads(raw)
            except ValueError as exc:
                raise RelayUnavailable(
                    f"{method}: undecodable frame: {exc}") from exc
            if not isinstance(got, dict):
                raise RelayUnavailable(
                    f"{method}: non-object CDP response {type(got).__name__}")
            if got.get("id") == request_id:
                if got.get("sessionId") not in (None, session_id):
                    raise RelayUnavailable(f"{method}: response belongs to another native session")
                if "error" in got:
                    raise RelayUnavailable(f"{method}: {got['error']}")
                result = got.get("result")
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
        if isinstance(value, str) and value:
            return value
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
            try:
                ts = float(value)
            except (OverflowError, ValueError):
                continue
            if ts > 1e11:      # epoch milliseconds
                ts /= 1000.0
            return ts if math.isfinite(ts) and ts > 0 else None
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
                    continue
                try:
                    ts = parsed.timestamp()
                except (OverflowError, OSError, ValueError):
                    continue
                return ts if math.isfinite(ts) and ts > 0 else None
            if ts > 1e11:
                ts /= 1000.0
            return ts if math.isfinite(ts) and ts > 0 else None
    return None


def _payload_matches(text, payload) -> bool:
    return isinstance(text, str) and text == payload


def _stable_candidate(entry, pre_ids, boundary_at) -> bool:
    native_id = entry_native_id(entry)
    ts = entry_native_ts(entry)
    # The unique attempt payload is the freshness witness. A supplied native
    # timestamp must not contradict it; absence of a time is not evidence of
    # activity and must not be manufactured from the controller clock.
    return bool(native_id and native_id not in pre_ids
                and (ts is None or ts >= boundary_at))


def submitted_user_index(entries, marker, payload=None, start=0,
                         pre_ids=None, require_stable=False,
                         boundary_at=None):
    """One exact submitted USER message, not positional history or composer.

    Strong callers supply a persisted attempt payload and native boundary.
    A restored/virtualized history is not a new position-based identity.
    Legacy read helpers may inspect markers but cannot settle deliveries.
    """
    if not isinstance(entries, list) or start is None:
        return None
    if require_stable and (pre_ids is None or boundary_at is None or not payload):
        return None
    candidates = []
    for i in range(0 if require_stable else max(0, start), len(entries)):
        e = entries[i]
        if entry_role(e) != "user":
            continue
        text = entry_text(e)
        matched = _payload_matches(text, payload) if payload is not None else marker in text
        if matched and (not require_stable or _stable_candidate(e, pre_ids, boundary_at)):
            candidates.append(i)
    return candidates[0] if len(candidates) == 1 else None


def _answers(entry, user):
    """Require a native parent or common native turn, never mere adjacency."""
    parent = entry.get("parent_id")
    turn = user.get("turn_id")
    if parent:
        return parent == entry_native_id(user)
    return bool(turn and turn == entry.get("turn_id"))


def correlated_activation(entries, marker, payload=None, start=0,
                          pre_ids=None, require_stable=False,
                          boundary_at=None) -> bool:
    idx = submitted_user_index(entries, marker, payload, start=start,
                               pre_ids=pre_ids, require_stable=require_stable,
                               boundary_at=boundary_at)
    if idx is None:
        return False
    for entry in entries[idx + 1:]:
        if entry_role(entry) == "user":
            return False
        if (entry_role(entry) == "assistant" and entry_text(entry).strip()
                and (not require_stable or _stable_candidate(entry, pre_ids, boundary_at))
                and _answers(entry, entries[idx])):
            return True
    return False


class RelayBackend:
    """Backend protocol; tests substitute a fake with the same surface."""

    def relay_endpoint(self):
        """Configured local endpoint identity, if this backend exposes one."""
        return None

    def relay_identity(self, version):
        """A stable native namespace, never Browser/version or tab ids alone."""
        instance = version.get("RelayInstanceId")
        transport = version.get("webSocketDebuggerUrl")
        endpoint = self.relay_endpoint()
        if not all(isinstance(v, str) and v for v in (instance, transport, endpoint)):
            raise RelayUnavailable("relay/controller instance identity is not evidenced")
        return {"instance": instance, "transport": transport, "endpoint": endpoint}

    def pin_relay_identity(self, identity):
        previous = getattr(self, "_pinned_relay_identity", None)
        if previous is not None and previous != identity:
            raise RelayUnavailable("relay instance changed during this controller operation")
        self._pinned_relay_identity = dict(identity)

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

    def send_text_checked(self, target_id: str, text: str, expected_url: str):
        # Other backends must honor the caller's exact target contract.
        return self.send_text(target_id, text)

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

    def history_entries_checked(self, target_id: str, expected_url: str):
        return self.history_entries(target_id)

    def activation_for(self, target_id: str, marker: str) -> bool:
        """A new turn correlated to this delivery: the assistant entry
        answering the submitted USER entry carrying ``marker``, with no
        intervening user turn. A stop button, an assistant-role marker,
        or page activity alone is not correlated evidence."""
        return correlated_activation(
            self.history_entries(target_id), marker)


class _DeadlineReader(io.RawIOBase):
    """Bound every underlying socket receive, even during HTTP headers."""
    def __init__(self, sock, deadline, limit):
        super().__init__()
        self.sock, self.deadline, self.limit = sock, deadline, limit
        self.received = 0

    def readable(self):
        return True

    def readinto(self, buffer):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise RelayUnavailable("HTTP discovery reception deadline exceeded")
        self.sock.settimeout(remaining)
        size = min(len(buffer), self.limit - self.received + 1)
        n = self.sock.recv_into(memoryview(buffer)[:size])
        self.received += n
        if self.received > self.limit:
            raise RelayUnavailable("HTTP discovery response exceeds wire limit")
        return n


class _DeadlineHttpSocket:
    def __init__(self, sock, deadline):
        self.sock, self.deadline = sock, deadline

    def makefile(self, mode):
        return io.BufferedReader(_DeadlineReader(
            self.sock, self.deadline, MAX_HTTP_BYTES + 65536))


class CdpRelayBackend(RelayBackend):
    def __init__(self, base_url: str = DEFAULT_BASE_URL):
        self.base_url = base_url.rstrip("/")

    @staticmethod
    def _local_endpoint(url, schemes):
        parsed = urlsplit(url)
        host = parsed.hostname
        try:
            local = host == "localhost" or ipaddress.ip_address(host or "").is_loopback
        except ValueError:
            local = False
        if (parsed.scheme not in schemes or not local or parsed.username or parsed.password
                or parsed.fragment):
            raise RelayUnavailable("only a direct local controller relay is supported")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        # Conservative equivalence for loopback aliases, including localhost.
        return (f"{parsed.scheme}://loopback:{port}{parsed.path.rstrip('/')}"
                + ("?" + parsed.query if parsed.query else "")), port

    def relay_endpoint(self):
        return self._local_endpoint(self.base_url, ("http", "https"))[0]

    @staticmethod
    def _listener_identity(port):
        """Fallback for the local OMP relay's generic CDP discovery path.

        The managed listener's actual process identity and start time must
        be observable on the same local controller account. No endpoint-only
        fallback; an unavailable/ambiguous listener is unknown custody.
        """
        lsof = shutil.which("lsof")
        if lsof is None:
            raise RelayUnavailable("relay has no instance id and local listener evidence is unavailable")
        try:
            result = subprocess.run([lsof, "-nP", "-a", "-u", str(os.getuid()),
                                     f"-iTCP:{port}", "-sTCP:LISTEN", "-Fp"],
                                    capture_output=True, text=True, timeout=3, check=False)
            pids = {line[1:] for line in result.stdout.splitlines()
                    if line.startswith("p") and line[1:].isdigit()}
            if result.returncode or len(pids) != 1:
                raise RelayUnavailable("local relay listener is absent or ambiguous")
            pid = next(iter(pids))
            ps = subprocess.run(["ps", "-p", pid, "-o", "uid=", "-o", "lstart="],
                                capture_output=True, text=True, timeout=3, check=False)
            fields = ps.stdout.strip().split(maxsplit=1)
            if ps.returncode or len(fields) != 2 or fields[0] != str(os.getuid()):
                raise RelayUnavailable("local relay listener ownership/start time is unverified")
            return f"listener:{pid}:{fields[1]}"
        except (OSError, subprocess.SubprocessError) as exc:
            raise RelayUnavailable(f"local relay listener identity unavailable: {exc}") from exc

    def relay_identity(self, version):
        endpoint, port = self._local_endpoint(self.base_url, ("http", "https"))
        transport, ws_port = self._local_endpoint(version.get("webSocketDebuggerUrl", ""), ("ws",))
        raw = version.get("RelayInstanceId")
        if isinstance(raw, str) and raw.strip():
            instance = "relay:" + raw
        else:
            path = urlsplit(version["webSocketDebuggerUrl"]).path
            match = re.fullmatch(r"/devtools/browser/([0-9a-fA-F-]{36})", path)
            if match:
                try:
                    instance = "browser:" + str(uuid.UUID(match.group(1)))
                except ValueError as exc:
                    raise RelayUnavailable("invalid native browser instance identity") from exc
            else:
                instance = self._listener_identity(port)
                if ws_port != port and self._listener_identity(ws_port) != instance:
                    raise RelayUnavailable("discovery and websocket are not the same evidenced relay listener")
        return {"endpoint": endpoint, "instance": instance, "transport": transport}

    def _get(self, path: str):
        """Size and overall reception deadline cover status, headers and body."""
        deadline = time.monotonic() + HTTP_DEADLINE_SECONDS
        conn = response = None
        try:
            self.relay_endpoint()  # refuse remote/ambiguous controller namespaces
            url = urlsplit(self.base_url)
            if (url.scheme not in ("http", "https") or not url.hostname
                    or url.username or url.password or url.query or url.fragment):
                raise RelayUnavailable("invalid relay discovery URL")
            connection = (http.client.HTTPSConnection if url.scheme == "https"
                          else http.client.HTTPConnection)
            conn = connection(url.hostname, url.port, timeout=HTTP_DEADLINE_SECONDS)
            conn.connect()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RelayUnavailable("HTTP discovery connection deadline exceeded")
            conn.sock.settimeout(remaining)
            conn.request("GET", url.path.rstrip("/") + path,
                         headers={"Connection": "close", "Accept": "application/json"})
            response = http.client.HTTPResponse(_DeadlineHttpSocket(conn.sock, deadline))
            response.begin()
            if response.status != 200:
                raise RelayUnavailable(f"relay {path}: HTTP {response.status}")
            if response.length is not None and response.length > MAX_HTTP_BYTES:
                raise RelayUnavailable("HTTP discovery response exceeds size limit")
            chunks, total = [], 0
            while True:
                chunk = response.read1(min(65536, MAX_HTTP_BYTES - total + 1))
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_HTTP_BYTES:
                    raise RelayUnavailable("HTTP discovery response exceeds size limit")
                chunks.append(chunk)
            if response.length not in (0, None):
                raise RelayUnavailable("truncated HTTP discovery response")
            return json.loads(b"".join(chunks).decode("utf-8"))
        except RelayUnavailable:
            raise
        except (http.client.HTTPException, OSError, ValueError) as exc:
            raise RelayUnavailable(f"relay {path}: {exc}") from exc
        finally:
            if response is not None:
                response.close()
            if conn is not None:
                conn.close()

    def version(self) -> dict:
        data = self._get("/json/version")
        if not isinstance(data, dict):
            raise RelayUnavailable(
                f"relay /json/version: non-object response "
                f"{type(data).__name__}")
        if not isinstance(data.get("webSocketDebuggerUrl"), str) or not data["webSocketDebuggerUrl"]:
            raise RelayUnavailable("relay /json/version: missing webSocketDebuggerUrl")
        return data

    def list_targets(self) -> list[dict]:
        data = self._get("/json/list")
        if not isinstance(data, list):
            raise RelayUnavailable(
                f"relay /json/list: non-list response "
                f"{type(data).__name__}")
        if any(not isinstance(t, dict) or not isinstance(t.get("type"), str)
               for t in data):
            raise RelayUnavailable("relay /json/list: malformed target record")
        pages = [t for t in data if t.get("type") == "page"]
        if any(not isinstance(t.get("id"), str) or not t["id"]
               or not isinstance(t.get("url"), str) for t in pages):
            raise RelayUnavailable("relay /json/list: invalid page identity")
        return pages

    def _browser_ws(self) -> _WebSocket:
        version = self.version()
        identity = self.relay_identity(version)
        if identity != getattr(self, "_pinned_relay_identity", None):
            raise RelayUnavailable("relay instance changed or no authoritative custody namespace is pinned")
        url = version.get("webSocketDebuggerUrl")
        if not isinstance(url, str) or not url:
            raise RelayUnavailable(
                "relay /json/version: missing webSocketDebuggerUrl")
        ws = _WebSocket(url, timeout=WS_HANDSHAKE_SECONDS)
        try:
            if self.relay_identity(self.version()) != identity:
                raise RelayUnavailable("relay instance changed while connecting to native transport")
        except BaseException:
            ws.close()
            raise
        return ws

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
            success = ws.call("Target.closeTarget", {"targetId": target_id}).get("success")
            if not isinstance(success, bool):
                raise RelayUnavailable("Target.closeTarget: missing boolean success")
            return success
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
        if "exceptionDetails" in result or "exceptionDetails" in inner:
            raise RelayUnavailable("Runtime.evaluate returned exception evidence")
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
        # Direct backend use is not the custody boundary; the adapter always
        # calls send_text_checked with its authoritative URL.
        raise RelayUnavailable("checked target URL required for native submission")

    def send_text_checked(self, target_id: str, text: str, expected_url: str):
        ws = self._browser_ws()
        try:
            sid = self._page_session(ws, target_id)
            focused = self._evaluate(ws, sid, (
                "(() => { if (location.href !== " + json.dumps(expected_url) + ") return false; "
                "const el = document.querySelector('#prompt-textarea, textarea[placeholder]'); "
                "if (!el || (el.value || el.innerText || '').trim()) return false; "
                "el.focus(); return document.activeElement === el; })()"))
            if focused is not True:
                raise RelayUnavailable("exact target or empty composer not verified")
            ws.call("Input.insertText", {"text": text}, session_id=sid)
            ready = self._evaluate(ws, sid, (
                "(() => { if (location.href !== " + json.dumps(expected_url) + ") return false; "
                "const el = document.querySelector('#prompt-textarea, textarea[placeholder]'); "
                "return !!el && document.activeElement === el && "
                "(el.value !== undefined ? el.value : el.innerText) === " + json.dumps(text) + "; })()"))
            if ready is not True:
                raise RelayUnavailable("exact target/composer changed before submission")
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
        return self._history_entries(target_id)

    def history_entries_checked(self, target_id: str, expected_url: str):
        return self._history_entries(target_id, expected_url)

    def _history_entries(self, target_id: str, expected_url=None) -> list:
        """Read submitted roles and explicit native evidence, never generic DOM ids.

        Missing message/parent ids or times remain missing. The adapter will
        distinguish exact submission acceptance from proven activation.
        """
        ws = self._browser_ws()
        try:
            sid = self._page_session(ws, target_id)
            url_guard = ("if (location.href !== " + json.dumps(expected_url) + ") return null; "
                         if expected_url is not None else "")
            value = self._evaluate(ws, sid, (
                "(() => { " + url_guard + "return [...document.querySelectorAll('[data-message-author-role]')]"
                ".map(e => { const role = e.getAttribute('data-message-author-role') || ''; "
                "const text = e.innerText || ''; "
                "const roots = e.matches('.markdown') ? [e] : [...e.querySelectorAll('.markdown')]; "
                "const root = role === 'assistant' && roots.length === 1 ? roots[0] : null; "
                "const quoted = root && root.closest('blockquote,pre,code,li,ol,ul,table,q'); "
                "const last = root && root.lastElementChild; "
                "const visible = last && last.tagName === 'P' && last.getClientRects().length > 0 "
                "&& getComputedStyle(last).visibility === 'visible'; "
                # Preserve the rendered content, not merely its flattened text. A
                # unique renderer root must account for the whole visible message.
                "const rendered = root && root.tagName === 'DIV' && !quoted "
                "&& root.innerText.trim() === text.trim() ? root.innerHTML : null; "
                "return {role, text, rendered_html: rendered, "
                "rendered_final_text: rendered !== null && visible ? last.innerText : null, "
                "id: e.getAttribute('data-message-id') || '', "
                "parent_id: e.getAttribute('data-parent-message-id') || '', "
                "turn_id: e.getAttribute('data-turn-id') || '', "
                "timestamp: e.getAttribute('data-timestamp') || "
                "e.getAttribute('data-created-at') || null}; }); })()"))
            if not isinstance(value, list):
                raise RelayUnavailable("submitted-history evaluation returned no entry list")
            entries = []
            for e in value:
                if (not isinstance(e, dict) or e.get("role") not in ("user", "assistant")
                        or not isinstance(e.get("text"), str)):
                    raise RelayUnavailable("malformed submitted-history entry")
                entries.append({"role": e["role"], "text": e["text"],
                                "id": entry_native_id(e),
                                "parent_id": e.get("parent_id") if isinstance(e.get("parent_id"), str) else "",
                                "turn_id": e.get("turn_id") if isinstance(e.get("turn_id"), str) else "",
                                "timestamp": entry_native_ts(e),
                                # Native rendered text is never raw Markdown. Missing
                                # structure cannot prove an unquoted declaration.
                                "status_source": "rendered-dom",
                                "rendered_html": (e.get("rendered_html")
                                                  if isinstance(e.get("rendered_html"), str)
                                                  else None),
                                "rendered_final_text": (e.get("rendered_final_text")
                                                        if isinstance(e.get("rendered_final_text"), str)
                                                        else None)})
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
TERMINAL_RE = re.compile(r"RUN-STATUS: (?:(DONE|WAITING|RUNNING)|BLOCKED: (\S.*))")


def final_status_line(text):
    """Only a final declared status line, not a quoted/example/prefix match.

    The donor declares DONE, WAITING, or BLOCKED: <reason>; RUNNING is
    retained as a nonterminal report. No arbitrary suffix on other states.
    """
    lines = text.rstrip().splitlines()
    if not lines:
        return None
    fence, in_comment = None, False
    for line in lines[:-1]:
        match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if match and not in_comment:
            marker, tail = match.groups()
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence) and not tail.strip():
                fence = None
            continue
        if fence is None:
            # HTML comments can end with either --> or --!>.
            for token in re.findall(r"<!--|--!?>", line):
                if token == "<!--":
                    in_comment = True
                elif in_comment:
                    in_comment = False
    if fence is not None or in_comment:
        return None
    line = lines[-1]
    match = TERMINAL_RE.fullmatch(line)
    if not match:
        return None
    return match.group(1) or "BLOCKED", line


class _RenderedFinalParagraph(HTMLParser):
    """Recognize a final plain paragraph in the serialized rendered content.

    Never flatten a quote, pre/code block, list, table, or an arbitrary
    nested wrapper into a declaration. HTML comes from one DOM renderer
    root, not from assistant-authored raw Markdown. Unknown markup fails
    closed; this is deliberately not a general Markdown/HTML converter.
    """

    _VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input",
                       "link", "meta", "param", "source", "track", "wbr"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.valid = True
        self.last = None
        self.parts = []
        self.plain = False

    def handle_starttag(self, tag, attrs):
        if not self.stack:
            self.last, self.parts = tag, []
            self.plain = tag == "p" and not any(k in ("hidden", "style", "aria-hidden")
                                                for k, _ in attrs)
        elif self.last == "p":
            if tag == "br" and len(self.stack) == 1 and not attrs:
                self.parts.append("\n")
            else:
                self.plain = False
        if tag not in self._VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.valid = False
        else:
            self.stack.pop()

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self._VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.stack:
            if data.strip():
                self.last, self.plain = None, False
        elif self.last == "p" and self.plain:
            self.parts.append(data)

    def handle_comment(self, data):
        if self.stack and self.last == "p":
            self.plain = False

    def handle_decl(self, decl):
        self.valid = False

    def declaration(self):
        if self.valid and not self.stack and self.last == "p" and self.plain:
            return final_status_line("".join(self.parts))
        return None


def final_status_declaration(entry):
    """Require both final-line grammar and the source's structural evidence."""
    candidate = final_status_line(entry_text(entry))
    if not candidate:
        return None
    if entry.get("status_source") == "raw-markdown":
        return candidate
    html = entry.get("rendered_html")
    final_text = entry.get("rendered_final_text")
    if (entry.get("status_source") != "rendered-dom" or not isinstance(html, str)
            or not isinstance(final_text, str) or final_status_line(final_text) != candidate):
        return None
    parser = _RenderedFinalParagraph()
    try:
        parser.feed(html)
        parser.close()
    except (ValueError, AssertionError):
        return None
    return candidate if parser.declaration() == candidate else None


class OmpRelayAdapter(HostAdapter):
    adapter_id = "omp-relay"

    def __init__(self, backend: RelayBackend | None = None,
                 store: BindingStore | None = None):
        self.backend = backend or CdpRelayBackend()
        self.store = store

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

    @staticmethod
    def _tab_closed(binding):
        # Legacy stop_confirmed only established tab closure, never retirement.
        return bool((binding.watermark or {}).get("tab_closed")
                    or (binding.watermark or {}).get("stop_confirmed"))

    def _closed_tab_result(self, binding, message_id="", digest=""):
        return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                              message_id=message_id, digest=digest, target=binding.native_id,
                              reason="native tab closure confirmed; assigned writer retirement is unverified",
                              next_mover="the governing owner confirms actual writer retirement and accounts for changes")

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
    @staticmethod
    def _verified_custody(binding):
        return BindingStore._verified(binding.to_dict())

    def _effective(self, binding: Binding, *, for_start=False):
        """Resolve identity under the lifecycle lock; empty persisted fields
        are authoritative too. Only an unverified start can fill them.
        """
        if (not binding.binding_id or binding.adapter_id != self.adapter_id
                or type(binding.generation) is not int or binding.generation < 1):
            return binding, "invalid binding id, adapter or generation"
        persisted = self.store.get_binding(binding.binding_id) if self.store else None
        if persisted is None:
            if for_start and (binding.owned or binding.custody not in ("", "adopted")
                              or binding.relay_authority
                              or BindingStore._CUSTODY_KEYS.intersection(binding.watermark or {})):
                return binding, "caller cannot assert native custody or a lifecycle receipt"
            return binding, ""
        if binding.generation != persisted.generation:
            return persisted, (f"stale binding generation {binding.generation}; "
                               f"active generation is {persisted.generation}")
        if persisted.adapter_id != self.adapter_id:
            return persisted, "recorded binding belongs to a different adapter"
        if (persisted.generation > 1 and persisted.session
                and binding.session != persisted.session):
            return persisted, "successor generation requires its exact assigned writer session"
        if persisted.relay_authority:
            try:
                endpoint = self.backend.relay_endpoint()
                if not self.store.checks_relay_authority(persisted.relay_authority, endpoint):
                    return persisted, "recorded controller/relay authority conflicts with configured endpoint or store"
            except _TRANSPORT_EXC as exc:
                return persisted, f"controller/relay authority unavailable: {exc}"
            if binding.relay_authority and binding.relay_authority != persisted.relay_authority:
                return persisted, "caller relay authority conflicts with recorded namespace"
        elif self._verified_custody(persisted) or self._pending_creation(persisted) or self._tab_closed(persisted):
            return persisted, "legacy custody lacks authoritative relay/controller identity; governing owner must reconcile"
        unresolved = (self._pending_creation(persisted) or self._unconfirmed_stop(persisted)
                      or self._tab_closed(persisted))
        may_prepare = (for_start and not unresolved and not self._verified_custody(persisted)
                       and persisted.custody != "retired")
        for name, label in (("native_url", "URL"), ("run", "run"),
                            ("actor", "actor"), ("session", "session"),
                            ("governing_owner", "governing owner")):
            supplied, recorded = getattr(binding, name), getattr(persisted, name)
            if supplied and supplied != recorded:
                if not recorded and may_prepare:
                    setattr(persisted, name, supplied)
                else:
                    return persisted, (f"caller {label} {supplied!r} conflicts with the recorded "
                                       f"{label} {recorded!r}; refusing to rebind")
        if binding.native_id and binding.native_id != persisted.native_id:
            if persisted.native_id or (not unresolved and not may_prepare):
                return persisted, "binding native id conflicts with the recorded native id"
            if may_prepare:
                if binding.owned or binding.custody == "created":
                    return persisted, "caller cannot assert native ownership"
                persisted.native_id, persisted.custody = binding.native_id, "adopted"
        if may_prepare and not persisted.native_id and binding.custody == "adopted":
            persisted.custody = "adopted"
        for name in ("native_id", "native_url", "owned", "custody", "run", "actor",
                     "session", "governing_owner", "watermark", "created_at", "relay_authority"):
            setattr(binding, name, getattr(persisted, name))
        return binding, ""

    def _other_owner(self, binding_id: str, native_id: str, native_url=""):
        if self.store is None:
            return None
        return self.store.native_owner(binding_id, native_id, native_url)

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

    def _custody_check(self, binding: Binding, targets, *, allow_landing=False):
        """Exact id and URL; only read a provisional conversation for an
        outstanding first-send attempt. Never silently establish custody.
        """
        if binding.custody == "retired" or self._tab_closed(binding):
            return None, "binding retired or native tab closed; writer custody cannot be reused"
        if not binding.native_url:
            return None, "no exact recorded URL"
        if binding.native_id:
            matches = [t for t in targets if t.get("id") == binding.native_id]
        else:
            matches = [t for t in targets if t.get("url") == binding.native_url]
        if len(matches) != 1:
            return None, "recorded target absent or ambiguous"
        target = matches[0]
        current = target.get("url") or ""
        if not target.get("id") or not current:
            return None, "missing native target identity or URL"
        if current != binding.native_url and not (
                allow_landing and self._verified_custody(binding)
                and self._landing_establishment(binding, current)):
            return None, f"target navigated outside recorded custody ({current!r})"
        owner = self._other_owner(binding.binding_id, target["id"], current)
        if owner is not None:
            return None, f"tab or conversation is owned/reserved by another binding ({owner})"
        return target, ""

    def _custody_target(self, binding: Binding, targets) -> dict | None:
        target, _ = self._custody_check(binding, targets)
        return target

    def _probe(self, *, establish=False):
        version = self.backend.version()
        if not isinstance(version, dict):
            raise RelayUnavailable(
                f"relay version response is not an object "
                f"({type(version).__name__})")
        identity = self.backend.relay_identity(version)
        if self.store is None:
            raise RelayUnavailable("relay custody requires the authoritative local controller store")
        authority = (self.store.claim_relay_authority(identity) if establish
                     else self.store.relay_authority())
        if (not authority or authority.get("relay") != identity
                or not self.store.checks_relay_authority(authority, identity["endpoint"])):
            raise RelayUnavailable("relay/controller authority conflict; namespace is not held by this store")
        self.backend.pin_relay_identity(identity)
        targets = self.backend.list_targets()
        if self.backend.relay_identity(self.backend.version()) != identity:
            raise RelayUnavailable("relay instance changed during target discovery")
        if (not isinstance(targets, list) or any(not isinstance(t, dict)
                or not isinstance(t.get("id"), str) or not t["id"]
                or not isinstance(t.get("url"), str) for t in targets)):
            raise RelayUnavailable("relay target list response has malformed target identity")
        if len({t["id"] for t in targets}) != len(targets):
            raise RelayUnavailable("relay target list has duplicate native identities")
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
        registered = (self.store is not None and self.store.get_binding(eff.binding_id) is not None
                      and self._verified_custody(eff))
        if self._pending_creation(eff) or self._tab_closed(eff):
            exact, custody_reason = None, "unresolved creation or confirmed tab closure"
        # Start is evidenced while the relay answers, a durable store
        # records custody, and the binding is not retired: creation
        # needs no pre-existing tab, recorded sessions verify exact
        # custody in start() itself. Storeless start refuses (no durable
        # custody), an unconfirmed stop or unresolved creation blocks,
        # and wake/resume/stop additionally require registration below.
        if eff.custody != "retired" and not err and self.store is not None \
                and not self._unconfirmed_stop(eff) \
                and not self._pending_creation(eff) and not self._tab_closed(eff):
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
        for name, result_state in (("wake", "woken"), ("resume", "resumed")):
            c = caps[name]
            proof = (self.store.delivery_evidence(eff.binding_id, eff.generation,
                                                result_state, browser)
                     if exact is not None and registered else None)
            if proof:
                c.supported, c.evidence, c.evidence_at = True, proof["receipt"], proof.get("at")
                c.detail = "native correlated turn evidenced for this binding and relay version"
            else:
                c.detail = custody_reason or "no correlated native turn receipt for this operation"
        if exact is not None and registered:
            try:
                self._submitted_entries(eff)
                c = caps["observe"]
                c.supported, c.evidence, c.evidence_at = True, ev, now
                c.detail = "readable exact-target submitted history; not a claim of activity"
            except _TRANSPORT_EXC as exc:
                caps["observe"].detail = f"submitted history unavailable: {exc}"
        # Browser close is available for verified owned tabs, but the relay
        # does not prove that the hosted conversational writer stopped.
        caps["stop"].detail = ("native tab close only; actual writer retirement requires governing-owner evidence"
                               if eff.owned and exact is not None and registered else
                               custody_reason or "no evidenced writer stop")
        caps["queue"].detail = "relay has no durable queue; a send is not a queue receipt"
        caps["interrupt"].detail = "no evidenced interrupt of an owned active turn"
        caps["schedule"].detail = "declared slot planning available; native scheduler installation is unsupported"
        caps["artifacts"].detail = "relay exposes no artifact store"
        return caps

    # -- lifecycle -----------------------------------------------------
    def schedule(self, binding: Binding, slot: dict, installed=None):
        with self._lifecycle():
            eff, err = self._effective(binding)
            if err or eff.custody == "retired" or self._tab_closed(eff) \
                    or self._unconfirmed_stop(eff) or self._pending_creation(eff):
                raise ValueError(err or "schedule planning requires an active exact assignment")
            recorded, disposition = (self.store.schedule_diagnosis_frontier(eff.binding_id, eff.generation, installed)
                                     if self.store is not None else (None, None))
            from .schedule import schedule_result
            scheduler_binding = Binding.from_dict(eff.to_dict())
            inception = (self.store.schedule_assignment_inception(eff.binding_id, eff.generation)
                         if self.store is not None else None)
            if inception is not None:
                scheduler_binding.created_at = inception
            result = schedule_result(scheduler_binding, slot, installed, recorded=recorded,
                                     disposition=disposition)
            if self.store is not None:
                installation = result["installation"]
                installation["coverage"] = self.store.schedule_coverage(eff.binding_id, eff.generation)
                conflict = (self.store.schedule_readback_conflict(eff.binding_id, eff.generation, installed)
                            if installation["status"] == "match" else
                            self.store.schedule_accounting_issue(eff.binding_id, eff.generation))
                if conflict:
                    installation.setdefault("historical_status", installation["status"])
                    installation.update(status="unknown", reason=conflict)
            return result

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
            eff, err = self._effective(binding, for_start=True)
            if err:
                return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                      reason=err,
                                      next_mover="the binding owner: use the recorded assignment")
            return self._start_recorded(eff)

    def _start_recorded(self, binding: Binding) -> DeliveryResult:
        if binding.custody == "retired":
            return DeliveryResult(DeliveryStatus.REFUSED, binding.binding_id,
                                  reason="binding is retired")
        refused = self._require_store("start", binding.binding_id)
        if refused is not None:
            return refused
        if self._unconfirmed_stop(binding):
            return self._unconfirmed_stop_result(binding)
        if self._pending_creation(binding):
            return self._pending_creation_result(binding)
        if self._tab_closed(binding):
            return self._closed_tab_result(binding)
        recorded = self.store.get_binding(binding.binding_id)
        if (recorded is None or not self._verified_custody(recorded)) and not self.store.first_custody_ready(binding):
            return DeliveryResult(DeliveryStatus.REFUSED, binding.binding_id,
                                  reason="first native custody requires confirmed predecessor retirement and schedule accounting",
                                  next_mover="the governing owner reconciles outstanding scheduler evidence")
        try:
            parsed = urlsplit(binding.native_url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                return DeliveryResult(DeliveryStatus.REFUSED, binding.binding_id,
                                      reason="start requires an exact HTTP(S) target URL")
            _, targets = self._probe(establish=True)
        except _TRANSPORT_EXC as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason=f"relay unreachable or authority unverified at start: {exc}")
        if binding.native_id or binding.custody == "adopted":
            target, reason = self._custody_check(binding, targets)
            if target is None:
                return DeliveryResult(DeliveryStatus.REFUSED, binding.binding_id,
                                      reason=reason,
                                      next_mover="the binding owner: verify exact custody")
            if not self._verified_custody(binding):
                # Explicit native-id/URL adoption is not creation ownership.
                binding.native_id, binding.owned, binding.custody = target["id"], False, "adopted"
            if not self._persist(binding, verified=True):
                return self._custody_write_failed(binding)
            verb = "adopted" if binding.custody == "adopted" else "verified"
            return DeliveryResult(DeliveryStatus.ACCEPTED, binding.binding_id,
                                  receipt=f"{verb}:{binding.native_id}", target=binding.native_id,
                                  reason="exact native custody verified and durably recorded")
        if self._other_owner(binding.binding_id, "", binding.native_url):
            return DeliveryResult(DeliveryStatus.REFUSED, binding.binding_id,
                                  reason="conversation already assigned to another binding")
        # An unresolved creation on the same origin could still produce a
        # target; don't launch another until the owner reconciles it.
        for other in self.store.all_bindings():
            if other.binding_id == binding.binding_id or not self._pending_creation(other):
                continue
            launch = urlsplit(other.native_url)
            if (launch.scheme, launch.netloc) == (parsed.scheme, parsed.netloc):
                return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                      reason="another creation on this origin is unresolved",
                                      next_mover="the binding owner reconciles that creation")
        pre_ids = sorted(t["id"] for t in targets if t.get("id"))
        binding.watermark = {**(binding.watermark or {}), "creation_intent": {
            "state": "pending", "url": binding.native_url, "pre_ids": pre_ids, "at": time.time()}}
        if not self._persist(binding):
            return self._custody_write_failed(binding)
        try:
            target_id = self.backend.create_target(binding.native_url)
            if not isinstance(target_id, str) or not target_id:
                raise RelayUnavailable("creation returned no native identity")
            # Persist the returned identity while the effect remains unresolved.
            binding.watermark["creation_intent"]["target_id"] = target_id
            if not self._persist(binding):
                return self._custody_write_failed(binding)
            if target_id in pre_ids or self._other_owner(binding.binding_id, target_id, binding.native_url):
                return DeliveryResult(DeliveryStatus.REFUSED, binding.binding_id,
                                      reason="creation returned a pre-existing or reserved target; intent unresolved",
                                      next_mover="the binding owner reconciles creation")
            _, after = self._probe()
        except _TRANSPORT_EXC as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason=f"creation intent unresolved: {exc}",
                                  next_mover="the binding owner reconciles creation")
        matches = [t for t in after if t.get("id") == target_id]
        if (len(matches) != 1 or matches[0].get("url") != binding.native_url
                or self._other_owner(binding.binding_id, target_id, binding.native_url)):
            return self._pending_creation_result(binding)
        binding.native_id, binding.owned, binding.custody = target_id, True, "created"
        binding.watermark["creation_intent"].update(state="confirmed", confirmed_at=time.time())
        if not self._persist(binding, verified=True):
            return self._custody_write_failed(binding)
        return DeliveryResult(DeliveryStatus.ACCEPTED, binding.binding_id,
                              receipt=f"created:{target_id}", target=target_id,
                              reason="new exact target verified and durably held")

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
        if self.store is None or self.store.get_binding(eff.binding_id) is None:
            result = DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason="automatic recovery requires a durable recorded binding",
                next_mover="configure --state-dir so the restart cap persists")
            return Observation(LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                               reason=result.reason), result
        budget = RestartBudget(self.store, cap=cap)
        # Persist the authoritative budget first, including cap zero:
        # a refused zero-cap recovery must not leave the budget for a
        # later larger cap to establish.
        budget.ensure(eff.binding_id)
        if eff.custody == "retired":
            result = DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                    reason="binding retired; no recovery operation permitted",
                                    next_mover="the governing owner uses the authorized successor")
            return Observation(LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                               reason=result.reason, next_mover=result.next_mover), result
        # A known unconfirmed stop is BLOCKED custody, consistently in
        # recovery as in observation/lifecycle -- never generic UNKNOWN
        # liveness and never a consumed restart attempt.
        if self._unconfirmed_stop(eff) or self._pending_creation(eff) or self._tab_closed(eff):
            result = (self._closed_tab_result(eff) if self._tab_closed(eff) else
                      self._unconfirmed_stop_result(eff) if self._unconfirmed_stop(eff)
                      else self._pending_creation_result(eff))
            return Observation(
                LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                reason=result.reason,
                next_mover=result.next_mover), result
        if kind == "crash" and not budget.can_restart(eff.binding_id):
            obs = Observation(
                LivenessStatus.BLOCKED, binding_id=eff.binding_id,
                reason=(f"restart cap exhausted: {budget.consumed(eff.binding_id)} "
                        f"automatic recovery attempts used of cap "
                        f"{budget.stored_cap(eff.binding_id)}"),
                next_mover="the named manual receiver for this binding")
            return obs, DeliveryResult(
                DeliveryStatus.REFUSED, eff.binding_id,
                reason="restart cap exhausted; automatic recovery refused before "
                       "any host operation",
                next_mover="the named manual receiver for this binding")
        # This adapter only performs a bounded diagnostic, never a native restart.
        obs = budget.record(eff.binding_id, kind, diagnostic=True)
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
        if kind == "crash" and budget.exhausted(eff.binding_id):
            obs.status = LivenessStatus.BLOCKED
            obs.reason = (f"restart cap exhausted after diagnostic recovery attempt: "
                          f"{budget.consumed(eff.binding_id)} of {budget.stored_cap(eff.binding_id)}; "
                          f"no native restart performed; {result.reason}")
            obs.next_mover = "the named manual receiver for this binding"
            return obs, result
        obs.status = LivenessStatus.UNKNOWN
        obs.reason = f"diagnostic recovery not proven (no native restart performed): {result.reason}"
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
        is not available on this adapter. A prepared binding is not a
        failed session to restart. Unresolved custody never creates a target.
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
        if self._tab_closed(binding):
            return self._closed_tab_result(binding)
        if not self._verified_custody(binding) or self.store.get_binding(binding.binding_id) is None:
            return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                                  reason="no established native target to recover; start is not restart proof",
                                  next_mover="the binding owner establishes custody explicitly")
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
            if self._tab_closed(eff):
                return self._closed_tab_result(eff, message_id, digest)
            return self._deliver(eff, message_id, digest, text, mode)

    def _receipt(self, binding, message_id, digest):
        identity = json.dumps([binding.binding_id, binding.generation, message_id, digest],
                              separators=(",", ":"))
        return hashlib.sha256(identity.encode()).hexdigest()[:16]

    def _result(self, status, binding, message_id, digest, reason, *, receipt="", target=""):
        return DeliveryResult(status, binding.binding_id, message_id=message_id,
                              digest=digest, receipt=receipt, target=target, reason=reason,
                              next_mover=("the named manual receiver: resolve uncertainty before another send"
                                          if status in (DeliveryStatus.UNKNOWN, DeliveryStatus.REFUSED) else ""))

    def _durably_registered(self, binding):
        return (self.store is not None and self._verified_custody(binding)
                and self.store.get_binding(binding.binding_id) is not None)

    def _deliver(self, binding, message_id, digest, text, mode) -> DeliveryResult:
        if not self._durably_registered(binding):
            return self._result(DeliveryStatus.REFUSED, binding, message_id, digest,
                                "no durable verified custody; start the binding before delivery")
        if not isinstance(text, str) or not message_id or not digest:
            return self._result(DeliveryStatus.REFUSED, binding, message_id, digest,
                                "exact message identity and text are required")
        marker = self._strong_marker(binding, message_id, digest)
        logical_payload = f"{marker}\n{text}" if text else marker
        existing = self.store.journal_find(binding.binding_id, binding.generation, message_id)
        if existing is not None:
            recorded = existing.get("logical_payload", existing.get("payload")) or ""
            if (existing.get("digest") != digest or (recorded and recorded != logical_payload)
                    or (not recorded and existing.get("state") in BindingStore.SETTLED_STATES)):
                self.store.journal_conflict(binding.binding_id, binding.generation, message_id,
                                            digest, marker)
                return self._result(DeliveryStatus.REFUSED, binding, message_id, digest,
                                    "changed payload under the same logical message identity; not sent")
            if existing.get("state") in BindingStore.SETTLED_STATES:
                return self._historical_receipt(binding, existing)
            if existing.get("state", "pending") in ("pending", "unknown"):
                return self._reconcile_entry(binding, existing)
        if self.store.has_unresolved_delivery(binding.binding_id, binding.generation):
            return self._result(DeliveryStatus.UNKNOWN, binding, message_id, digest,
                                "an earlier logical delivery is unresolved; recipient is paused")
        try:
            version, targets = self._probe()
            target, reason = self._custody_check(binding, targets)
            if target is None:
                return self._result(DeliveryStatus.REFUSED, binding, message_id, digest, reason)
            pre_entries, _ = self._submitted_entries(binding)
            if any(not entry_native_id(e) for e in pre_entries):
                raise RelayUnavailable("pre-submission history lacks stable native ids")
        except _TRANSPORT_EXC as exc:
            return self._result(DeliveryStatus.UNKNOWN, binding, message_id, digest,
                                f"pre-submission evidence unavailable; nothing sent: {exc}")
        # The nonce is unique to this attempt (not the logical message). It
        # cannot occur in restored historical entries even when history is
        # incomplete or timestamps are unavailable. Persist it with the exact
        # payload and pre-send native identity boundary BEFORE the effect.
        attempt_id = uuid.uuid4().hex
        payload = f"{logical_payload}\n[otto-attempt {attempt_id}]"
        pre_ids = [entry_native_id(e) for e in pre_entries]
        boundary_at = time.time()
        try:
            claim = self.store.journal_claim(
                binding.binding_id, binding.generation, message_id, digest, marker,
                payload=payload, pre_count=len(pre_entries), pre_ids=pre_ids,
                boundary_at=boundary_at, logical_payload=logical_payload, attempt_id=attempt_id,
                relay_version=str(version.get("Browser", "unknown")))
        except OSError as exc:
            return self._result(DeliveryStatus.UNKNOWN, binding, message_id, digest,
                                f"durable claim could not be confirmed; nothing sent: {exc}")
        entry, key = claim["entry"], claim["key"]
        if claim["outcome"] == "conflict":
            return self._result(DeliveryStatus.REFUSED, binding, message_id, digest,
                                "changed logical payload; not sent")
        if claim["outcome"] == "settled":
            return self._historical_receipt(binding, entry)
        if claim["outcome"] == "pending":
            return self._reconcile_entry(binding, entry)
        try:
            _, targets = self._probe()
            target, reason = self._custody_check(binding, targets)
            if target is None:
                raise RelayUnavailable(f"custody lost before submission: {reason}")
            self.backend.send_text_checked(binding.native_id, payload, binding.native_url)
        except _TRANSPORT_EXC as exc:
            result = self._result(DeliveryStatus.UNKNOWN, binding, message_id, digest,
                                  f"send outcome unconfirmed: {exc}")
            return self._settle(binding, key, result)
        return self._verify_attempt(binding, entry, key, mode=mode)

    def _historical_receipt(self, binding, entry):
        if (not entry.get("receipt") or not entry.get("logical_payload", entry.get("payload"))
                or entry.get("generation") != binding.generation):
            return self._result(DeliveryStatus.UNKNOWN, binding, entry["message_id"], entry["digest"],
                                "historical record lacks exact identity, payload or receipt")
        # Historical receipts remain durable, but a different live relay must
        # not receive a successful result as if it were the same namespace.
        try:
            current = self.backend.relay_identity(self.backend.version())
        except _TRANSPORT_EXC:
            current = None  # absence cannot erase a settled historical fact
        if current is not None and current != binding.relay_authority.get("relay"):
            return self._result(DeliveryStatus.REFUSED, binding, entry["message_id"], entry["digest"],
                                "historical receipt retained; current relay instance conflicts with its namespace")
        return self._result(DeliveryStatus(entry["state"]), binding, entry["message_id"],
                            entry["digest"], "historical receipt for recorded namespace reused; not resent",
                            receipt=entry.get("receipt", ""), target=binding.native_id)

    def _submitted_entries(self, binding, *, allow_landing=False):
        """Read only the exact target; a read-only provisional root transition
        is permitted for a recorded attempt, never an arbitrary observation.
        Check both sides of the read and reject malformed history.
        """
        _, targets = self._probe()
        target, reason = self._custody_check(binding, targets, allow_landing=allow_landing)
        if target is None or not binding.native_id:
            raise RelayUnavailable(f"custody unavailable for history: {reason}")
        # Copy the URL before the read; backends may reuse mutable target
        # objects, and a navigation must not mutate our pre-read evidence.
        observed_url = target["url"]
        entries = self.backend.history_entries_checked(binding.native_id, observed_url)
        _, after = self._probe()
        confirmed, _ = self._custody_check(binding, after, allow_landing=allow_landing)
        if confirmed is None or confirmed.get("url") != observed_url:
            raise RelayUnavailable("custody changed during history read")
        if (not isinstance(entries, list) or any(not isinstance(e, dict)
                or entry_role(e) not in ("user", "assistant")
                or not isinstance(e.get("text"), str) for e in entries)):
            raise RelayUnavailable("malformed submitted history")
        ids = [entry_native_id(e) for e in entries if entry_native_id(e)]
        if len(ids) != len(set(ids)):
            raise RelayUnavailable("ambiguous duplicate native message ids")
        return entries, observed_url

    @staticmethod
    def _attempt_recorded(entry):
        attempt = entry.get("attempt_id")
        payload = entry.get("payload")
        logical = entry.get("logical_payload")
        ids = entry.get("pre_ids")
        count, at = entry.get("pre_count"), entry.get("boundary_at")
        return (isinstance(attempt, str) and re.fullmatch(r"[a-f0-9]{32}", attempt)
                and isinstance(logical, str) and payload == f"{logical}\n[otto-attempt {attempt}]"
                and type(count) is int and count >= 0 and isinstance(ids, list)
                and len(ids) == count and all(isinstance(i, str) and i for i in ids)
                and len(set(ids)) == count and type(at) in (int, float)
                and math.isfinite(at) and at > 0)

    def _verify_attempt(self, binding, entry, key, *, mode=None):
        message_id, digest = entry["message_id"], entry["digest"]
        if not self._attempt_recorded(entry):
            return self._result(DeliveryStatus.UNKNOWN, binding, message_id, digest,
                                "no complete durable submission attempt; historical evidence cannot settle it")
        try:
            entries, current_url = self._submitted_entries(binding, allow_landing=True)
            kwargs = {"start": entry["pre_count"], "pre_ids": set(entry["pre_ids"]),
                      "require_stable": True, "boundary_at": entry["boundary_at"]}
            idx = submitted_user_index(entries, entry["marker"], entry["payload"], **kwargs)
            if idx is None:
                raise RelayUnavailable("no unique exact native submitted user entry for this attempt")
            # A root URL may establish the resulting conversation only after
            # the newly submitted attempt itself is verified in that target.
            if current_url != binding.native_url:
                old_url = binding.native_url
                binding.native_url = current_url
                if not self._persist(binding, verified=True):
                    binding.native_url = old_url
                    raise RelayUnavailable("could not durably establish the new conversation URL")
            # A proven submission supersedes any earlier observed terminal
            # turn, even if a subsequent partial history omits it. Record the
            # stable user id before settling the journal. If the controller
            # dies earlier, the pending journal prevents stale terminal claims.
            users = [(i, e) for i, e in enumerate(entries)
                     if entry_role(e) == "user" and entry_native_id(e)]
            _, latest = users[-1]
            visible = [f"id:{entry_native_id(e)}" for _, e in users]
            advanced = self.store.observe_current_turn(binding.binding_id,
                f"id:{entry_native_id(latest)}", entry_native_ts(latest), visible, proven_new=True)
            if not advanced:
                raise RelayUnavailable("submitted history contradicts the durable native turn frontier")
            status = DeliveryStatus.ACCEPTED
            reason = "exact submitted user message accepted; no correlated activation claimed"
            if mode and correlated_activation(entries, entry["marker"], entry["payload"], **kwargs):
                status = DeliveryStatus.RESUMED if mode == "resume" else DeliveryStatus.WOKEN
                reason = "exact submitted user message and native correlated response verified"
            result = self._result(status, binding, message_id, digest, reason,
                                  receipt=self._receipt(binding, message_id, digest), target=binding.native_id)
        except _TRANSPORT_EXC as exc:
            result = self._result(DeliveryStatus.UNKNOWN, binding, message_id, digest,
                                  f"submission unresolved: {exc}; never resend blindly")
        return self._settle(binding, key, result)

    def _settle(self, binding, key, result):
        try:
            settled = self.store.journal_result(key, result)
            if settled is not None and settled.get("state") == result.status.value \
                    and settled.get("receipt", "") == result.receipt:
                return result
            if settled is not None and settled.get("state") in BindingStore.SETTLED_STATES:
                return self._historical_receipt(binding, settled)
        except OSError:
            pass
        return self._result(DeliveryStatus.UNKNOWN, binding, result.message_id, result.digest,
                            "durable receipt could not be confirmed; reconcile, never resend blindly")

    def _reconcile_entry(self, binding, entry):
        key = self.store.journal_entry_key(binding.binding_id, binding.generation,
                                           entry["message_id"], entry["digest"])
        return self._verify_attempt(binding, entry, key)

    def reconcile(self, binding: Binding, message_id: str, digest: str) -> DeliveryResult:
        with self._lifecycle():
            eff, err = self._effective(binding)
            if err or eff.custody == "retired":
                return self._result(DeliveryStatus.REFUSED, eff, message_id, digest, err or "binding retired")
            if self._unconfirmed_stop(eff):
                return self._unconfirmed_stop_result(eff, message_id, digest)
            if self._pending_creation(eff):
                return self._pending_creation_result(eff, message_id, digest)
            if self._tab_closed(eff):
                return self._closed_tab_result(eff, message_id, digest)
            if not self._durably_registered(eff):
                return self._result(DeliveryStatus.REFUSED, eff, message_id, digest,
                                    "no durable verified custody for reconciliation")
            entry = self.store.journal_find(eff.binding_id, eff.generation, message_id)
            if entry is None:
                try:
                    _, targets = self._probe()
                    target, reason = self._custody_check(eff, targets)
                    if target is None:
                        return self._result(DeliveryStatus.REFUSED, eff, message_id, digest, reason)
                except _TRANSPORT_EXC as exc:
                    return self._result(DeliveryStatus.UNKNOWN, eff, message_id, digest, str(exc))
                return self._result(DeliveryStatus.UNKNOWN, eff, message_id, digest,
                                    "no durable original attempt; no receipt can be manufactured")
            if entry.get("digest") != digest:
                self.store.journal_conflict(eff.binding_id, eff.generation, message_id,
                                            digest, self._strong_marker(eff, message_id, digest))
                return self._result(DeliveryStatus.REFUSED, eff, message_id, digest,
                                    "changed logical payload digest; no receipt")
            if entry.get("state") in BindingStore.SETTLED_STATES:
                return self._historical_receipt(eff, entry)
            if entry.get("state") not in ("pending", "unknown"):
                return self._result(DeliveryStatus.REFUSED, eff, message_id, digest, "recorded non-submission")
            return self._reconcile_entry(eff, entry)

    def observe(self, binding: Binding) -> Observation:
        with self._lifecycle():
            return self._observe_inner(binding)

    def _observe_inner(self, binding: Binding) -> Observation:
        eff, err = self._effective(binding)
        obs = Observation(LivenessStatus.UNKNOWN, binding_id=eff.binding_id)
        if err:
            obs.reason = err
            return obs
        if self.store is None or self.store.get_binding(eff.binding_id) is None:
            obs.reason = "observation requires recorded custody"
            return obs
        hb = self.store.heartbeat(eff.binding_id)
        obs.controller_heartbeat_at = hb.get("controller")
        obs.target_activity_at = hb.get("target_activity")
        if self._unconfirmed_stop(eff) or self._pending_creation(eff):
            obs.status = LivenessStatus.BLOCKED
            obs.reason = ("unconfirmed stop: custody unresolved" if self._unconfirmed_stop(eff)
                          else "unresolved creation intent")
            obs.next_mover = "the binding owner reconciles native custody before replacement"
            return obs
        if eff.custody == "retired" and self.store.writer_retirement(eff.binding_id, eff.generation):
            obs.status = LivenessStatus.STOPPED
            obs.reason = "governing owner confirmed writer retirement and accounted for changes"
            return obs
        if self._tab_closed(eff):
            result = self._closed_tab_result(eff)
            obs.status, obs.reason, obs.next_mover = LivenessStatus.BLOCKED, result.reason, result.next_mover
            return obs
        if eff.custody == "retired":
            obs.reason = "retired binding; retirement alone does not prove native stop"
            return obs
        if not self._durably_registered(eff):
            obs.reason = "binding has no verified native custody"
            return obs
        if self.store.has_unresolved_delivery(eff.binding_id, eff.generation):
            obs.reason = "unresolved delivery may have started a newer turn; reconcile before classifying activity"
            obs.next_mover = "the named manual receiver reconciles delivery"
            return obs
        try:
            entries, _ = self._submitted_entries(eff)
        except _TRANSPORT_EXC as exc:
            obs.reason = f"target history/custody unavailable: {exc}"
            obs.next_mover = "restore relay access or confirm exact custody"
            return obs
        users = [(i, e) for i, e in enumerate(entries) if entry_role(e) == "user"]
        if not users or any(not entry_native_id(e) for _, e in users):
            obs.reason = "no stable native identity for the current submitted user turn"
            return obs
        times = [entry_native_ts(e) for _, e in users if entry_native_ts(e) is not None]
        if times != sorted(times):
            obs.reason = "native history ordering is contradictory"
            return obs
        last_user, user = users[-1]
        turn_id = f"id:{entry_native_id(user)}"
        if not self.store.observe_current_turn(eff.binding_id, turn_id, entry_native_ts(user),
                [f"id:{entry_native_id(e)}" for _, e in users]):
            obs.reason = "current turn not established; history may be incomplete or superseded"
            return obs
        state = self.store.activity_state(eff.binding_id)
        obs.target_activity_at = state.get("target_activity")
        # Only the latest assistant response in this turn can conclude it.
        # An earlier status, even one in a correlated response, is not a
        # terminal outcome when the latest response has no final declaration.
        assistants = [(i, e) for i, e in enumerate(entries[last_user + 1:], last_user + 1)
                      if entry_role(e) == "assistant"]
        if not assistants:
            obs.reason = "no current-turn assistant response"
            return obs
        idx, entry = assistants[-1]
        user_at, assistant_at = entry_native_ts(user), entry_native_ts(entry)
        evidence = entry_native_id(entry)
        if not evidence:
            obs.reason = "latest response lacks a stable native identity"
            return obs
        if not self.store.observe_current_response(eff.binding_id, turn_id, evidence, assistant_at,
                [entry_native_id(e) for _, e in assistants if entry_native_id(e)]):
            obs.reason = "latest response not established; history may be incomplete or superseded"
            return obs
        declaration = final_status_declaration(entry)
        if (not declaration or not _answers(entry, user)
                or (user_at is not None and assistant_at is not None and assistant_at < user_at)):
            obs.reason = "latest current-turn response lacks a correlated final RUN-STATUS declaration"
            return obs
        outcome, line = declaration
        fingerprint = f"{turn_id}|{outcome}|id:{evidence}|{line}"
        native_at = entry_native_ts(entry)
        recorded_at = state.get("target_activity")
        prior_evidence = state.get("evidence_id")
        if (fingerprint in state.get("superseded_fingerprints", [])
                or (prior_evidence and prior_evidence != evidence
                    and prior_evidence not in {entry_native_id(e) for e in entries[last_user + 1:idx]}
                    and not (native_at is not None and recorded_at is not None
                             and native_at > recorded_at))):
            obs.reason = "superseded or incomplete current-turn evidence"
            return obs
        obs.terminal_outcome = outcome
        obs.target_activity_at = self.store.record_activity_evidence(
            eff.binding_id, fingerprint, turn_id, native_at, evidence_id=evidence)
        obs.status = {"DONE": LivenessStatus.DONE, "BLOCKED": LivenessStatus.BLOCKED,
                      "WAITING": LivenessStatus.WAITING, "RUNNING": LivenessStatus.RUNNING}[outcome]
        obs.reason = "current-turn assistant RUN-STATUS (reported outcome)"
        return obs

    def heartbeat(self, binding: Binding, store: BindingStore) -> Observation:
        # Keep observation + controller stamp under one lifecycle lock; a
        # retired or stale-generation writer cannot update successor activity.
        with self._lifecycle():
            obs = self._observe_inner(binding)
            eff, err = self._effective(binding)
            if (not err and self.store is not None and store is not None
                    and self.store.path.resolve() == store.path.resolve()
                    and self.store.get_binding(eff.binding_id) is not None
                    and eff.custody != "retired"):
                obs.controller_heartbeat_at = time.time()
                self.store.record_heartbeat(eff.binding_id, obs.controller_heartbeat_at)
            return obs

    def stop(self, binding: Binding) -> DeliveryResult:
        with self._lifecycle():
            return self._stop_inner(binding)

    def _stop_inner(self, binding: Binding) -> DeliveryResult:
        refused = self._require_store("stop", binding.binding_id)
        if refused is not None:
            return refused
        eff, err = self._effective(binding)
        if err or eff.custody == "retired":
            return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                  reason=err or "binding already retired")
        if self._pending_creation(eff):
            return self._pending_creation_result(eff)
        if self._unconfirmed_stop(eff):
            return self._unconfirmed_stop_result(eff)
        if self._tab_closed(eff):
            return self._closed_tab_result(eff)
        if not self._durably_registered(eff) or not eff.owned or eff.custody != "created":
            return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id,
                                  reason="only a verified adapter-created target may be closed",
                                  next_mover="the binding owner confirms retirement")
        try:
            _, targets = self._probe()
            target, reason = self._custody_check(eff, targets)
            if target is None:
                return DeliveryResult(DeliveryStatus.REFUSED, eff.binding_id, reason=reason)
        except _TRANSPORT_EXC as exc:
            return DeliveryResult(DeliveryStatus.UNKNOWN, eff.binding_id, reason=str(exc))
        # Persist intent before close, retain it until positive native settlement.
        eff.watermark = {**(eff.watermark or {}), "stop_unconfirmed": {
            "state": "unconfirmed", "target_id": eff.native_id, "at": time.time()}}
        if not self._persist(eff):
            return self._custody_write_failed(eff)
        try:
            _, targets = self._probe()
            if self._custody_check(eff, targets)[0] is None:
                return self._unconfirmed_stop_result(eff)
            confirmed = self.backend.close_target(eff.native_id)
            _, targets = self._probe()
        except _TRANSPORT_EXC:
            return self._unconfirmed_stop_result(eff)
        if confirmed is not True or any(t.get("id") == eff.native_id for t in targets):
            return self._unconfirmed_stop_result(eff)
        # Positive close + absence proves only that the browser tab closed.
        # Hosted work may continue. Retain active writer custody and reserve
        # the conversation until the governing owner records retirement.
        eff.watermark.pop("stop_unconfirmed", None)
        eff.watermark["tab_closed"] = {"target_id": eff.native_id, "at": time.time(),
                                       "receipt": f"tab-closed:{eff.native_id}"}
        if not self._persist(eff):
            return self._custody_write_failed(eff)
        return self._closed_tab_result(eff)

    def _custody_write_failed(self, binding):
        return DeliveryResult(DeliveryStatus.UNKNOWN, binding.binding_id,
                              reason="durable custody transition refused; no further native operation",
                              next_mover="the binding owner reconciles recorded custody")

    def _persist(self, binding: Binding, *, verified=False) -> bool:
        if self.store is None:
            return False
        if verified:
            binding.watermark = {**(binding.watermark or {}), "custody_verified": True}
        try:
            authority = self.store.relay_authority()
            if not authority or (binding.relay_authority and binding.relay_authority != authority):
                return False
            binding.relay_authority = authority
            expected = self.store.get_binding(binding.binding_id)
            return self.store._transition_binding(binding, expected)
        except OSError:
            return False
