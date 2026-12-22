"""A loopback allowlist proxy: the only network an actor is permitted to reach.

The proxy binds an ephemeral port on ``127.0.0.1`` (or, for a containerised
actor that cannot reach the host loopback, on ``REPLAY_PROXY_BIND``) and forwards
HTTPS ``CONNECT`` tunnels and absolute-form plain HTTP requests to exactly the
hosts the caller allowlists.
Everything else — the public internet, ``github.com``, and the cloud
metadata endpoint ``169.254.169.254`` — is refused with ``403 Forbidden`` and
recorded as a JSONL denial the run keeps as evidence.

Only ``(host, port)`` pairs that match ``allowed_hosts`` are forwarded: an entry
``api.example.com`` permits any port on that name, while ``127.0.0.1:11434``
permits only that exact name and port. A bare IP literal is refused unless it is
itself an allowlist entry, so no host can reach the link-local metadata service
by accident.
"""

from __future__ import annotations

import datetime
import http.client
import json
import select
import socket
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

# Only headers that describe the hop are dropped; provider auth headers pass.
HOP_HEADERS = frozenset(
    {
        "proxy-authorization",
        "proxy-connection",
        "proxy-authenticate",
        "connection",
        "keep-alive",
        "transfer-encoding",
        "upgrade",
    }
)

DEFAULT_PORTS = {"http": 80, "https": 443}
CONNECT_TIMEOUT = 30.0
TUNNEL_TIMEOUT = 300.0


def split_host_port(target: str) -> tuple[str, str | None]:
    """Split ``host``, ``host:port`` or ``[v6]:port`` into ``(host, port)``.

    ``port`` is ``None`` when the target does not name one. IPv6 literals are
    unwrapped from their brackets so they can be compared and connected.
    """
    text = target.strip()
    if text.startswith("["):
        end = text.find("]")
        if end == -1:
            return text, None
        host = text[1:end]
        rest = text[end + 1 :]
        return (host, rest[1:]) if rest.startswith(":") else (host, None)
    host, sep, port = text.rpartition(":")
    if not sep or ":" in host:
        # No colon at all, or a bare IPv6 literal without a port.
        return text, None
    return host, port


def _record(denial_log: Path, lock: threading.Lock, method: str, target: str, reason: str) -> None:
    entry = {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "method": method,
        "target": target,
        "reason": reason,
    }
    with lock:
        denial_log.parent.mkdir(parents=True, exist_ok=True)
        with denial_log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")


class _ProxyServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "otto-calibration-proxy"
    sys_version = ""

    # Proxying is enormous and uninteresting; silence per-request logging.
    def log_message(self, *args: object) -> None:  # noqa: D401 - stdlib hook
        pass

    # -- helpers -----------------------------------------------------------

    def _resolve_allowed(self, host: str, port: str | None) -> tuple[str, int] | None:
        """Return the trusted ``(host, port)`` from the server allowlist, or ``None``."""
        allowed = self.server.allowed_hosts  # type: ignore[attr-defined]
        name = host.strip().lower().strip("[]")
        try:
            port_num = int(port) if port else 0
        except ValueError:
            return None
        if not name or not 1 <= port_num <= 65535:
            return None
        for entry in allowed:
            if entry == name:
                return (entry, port_num)
            if entry == f"{name}:{port_num}":
                trusted_host, _, trusted_port = entry.rpartition(":")
                return (trusted_host, int(trusted_port))
        return None

    def _permitted(self, host: str, port: str | None) -> bool:
        return self._resolve_allowed(host, port) is not None
    def _deny(self, target: str, reason: str) -> None:
        self.server.record(self.command, target, reason)  # type: ignore[attr-defined]
        self.close_connection = True
        try:
            self.send_response(403, "Forbidden")
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
        except OSError:
            pass

    # -- protocols ---------------------------------------------------------

    def do_CONNECT(self) -> None:  # noqa: N802 - stdlib hook
        host, port = split_host_port(self.path)
        resolved = self._resolve_allowed(host, port) if host else None
        if resolved is None:
            self._deny(self.path, "host-not-allowlisted")
            return
        trusted_host, trusted_port = resolved
        try:
            upstream = socket.create_connection((trusted_host, trusted_port), timeout=CONNECT_TIMEOUT)
        except OSError as error:
            self._deny(self.path, f"connect-failed:{error.__class__.__name__}")
            return
        try:
            self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            self.wfile.flush()
            self._tunnel(self.connection, upstream)
        except OSError:
            pass
        finally:
            upstream.close()
            self.close_connection = True

    def _tunnel(self, client: socket.socket, upstream: socket.socket) -> None:
        client.setblocking(True)
        upstream.setblocking(True)
        while True:
            try:
                readable, _, errored = select.select([client, upstream], [], [client, upstream], TUNNEL_TIMEOUT)
            except OSError:
                return
            if errored or not readable:
                return
            for source in readable:
                peer = upstream if source is client else client
                try:
                    data = source.recv(65536)
                except OSError:
                    return
                if not data:
                    return
                try:
                    peer.sendall(data)
                except OSError:
                    return

    def _relay(self) -> None:
        parts = urlsplit(self.path)
        if not parts.scheme:
            # Only absolute-form request targets can be proxied; an origin-form
            # path would be reaching the proxy's own loopback address.
            self._deny(self.path, "absolute-form-url-required")
            return
        host = parts.hostname or ""
        port = parts.port or DEFAULT_PORTS.get(parts.scheme)
        resolved = self._resolve_allowed(host, str(port) if port else None) if host else None
        if resolved is None:
            self._deny(self.path, "host-not-allowlisted")
            return
        trusted_host, trusted_port = resolved
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {
            name: value
            for name, value in self.headers.items()
            if name.lower() not in HOP_HEADERS
            and "\r" not in name and "\n" not in name
            and "\r" not in value and "\n" not in value
        }
        target = parts.path or "/"
        if parts.query:
            target = f"{target}?{parts.query}"
        if "\r" in target or "\n" in target:
            self._deny(self.path, "invalid-request-target")
            return
        try:
            connection = http.client.HTTPConnection(trusted_host, trusted_port, timeout=CONNECT_TIMEOUT)
            connection.request(self.command, target, body=body, headers=headers)
            response = connection.getresponse()
            payload = response.read()
        except (OSError, http.client.HTTPException) as error:
            self._deny(self.path, f"upstream-failed:{error.__class__.__name__}")
            return
        finally:
            try:
                connection.close()  # type: ignore[possibly-undefined]
            except (NameError, OSError):
                pass
        self.close_connection = True
        try:
            # The body is fully buffered, so the proxy states its own framing and
            # drops the upstream's hop-by-hop and length headers.
            self.send_response_only(response.status, response.reason)
            for name, value in response.getheaders():
                if name.lower() in HOP_HEADERS or name.lower() in ("content-length", "date"):
                    continue
                if any(ch in name or ch in value for ch in ("\r", "\n")):
                    continue
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
        except OSError:
            pass

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _relay


class AllowlistProxy:
    """Run an allowlist HTTP/HTTPS proxy for the ``with`` block.

    ``allowed_hosts`` holds hostnames (``api.example.com``) and/or ``host:port``
    pairs (``127.0.0.1:11434``). A denial appends one JSON record to
    ``denial_log``; the append is guarded so concurrent handler threads never
    interleave a line.

    ``bind_host`` defaults to the loopback address. A containerised actor cannot
    reach the host's loopback, so a Docker run binds on the bridge gateway
    instead (``REPLAY_PROXY_BIND``); :attr:`url` then names that gateway so the
    proxy environment placed in the container is the one it can actually dial.
    """

    def __init__(
        self,
        allowed_hosts: set[str],
        denial_log: Path,
        bind_host: str = "127.0.0.1",
    ) -> None:
        host = str(bind_host).strip()
        if not host:
            raise ValueError("AllowlistProxy bind_host must be a non-empty host or address")
        self.bind_host = host
        self._allowed = {entry.strip().lower() for entry in allowed_hosts if entry.strip()}
        self._denial_log = Path(denial_log)
        self._lock = threading.Lock()
        self._server: _ProxyServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("AllowlistProxy is not running; use it as a context manager")
        return int(self._server.server_address[1])

    @property
    def url(self) -> str:
        return f"http://{self.bind_host}:{self.port}"

    def record(self, method: str, target: str, reason: str) -> None:
        _record(self._denial_log, self._lock, method, target, reason)

    def __enter__(self) -> "AllowlistProxy":
        server = _ProxyServer((self.bind_host, 0), _Handler)
        server.allowed_hosts = self._allowed  # type: ignore[attr-defined]
        server.record = self.record  # type: ignore[attr-defined]
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, name="allowlist-proxy", daemon=True
        )
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        server, thread = self._server, self._thread
        self._server = self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=5)


#: The same handler, served over a Unix domain socket. A ``bwrap --unshare-all``
#: actor has no route to the host loopback at all, so an in-namespace bridge dials
#: this socket instead and the allowlist, ``CONNECT``/HTTP relay and denial log all
#: apply unchanged.
class _UnixProxyServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


class UnixAllowlistProxy:
    """Serve the allowlist proxy on a Unix domain socket for the ``with`` block.

    Identical policy to :class:`AllowlistProxy` -- ``allowed_hosts``, the same
    ``403`` denials and the same JSONL ``denial_log`` -- but the listener is a
    filesystem socket rather than a loopback port. The isolated-network sandbox
    that cannot reach ``127.0.0.1`` dials this ``socket_path`` through a tiny
    in-namespace TCP-to-Unix bridge, so the policy is enforced in one place only.
    """

    def __init__(
        self,
        allowed_hosts: set[str],
        denial_log: Path,
        socket_path: Path,
    ) -> None:
        self._allowed = {entry.strip().lower() for entry in allowed_hosts if entry.strip()}
        self._denial_log = Path(denial_log)
        self._socket_path = Path(socket_path)
        self._lock = threading.Lock()
        self._server: _UnixProxyServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def path(self) -> Path:
        return self._socket_path

    def record(self, method: str, target: str, reason: str) -> None:
        _record(self._denial_log, self._lock, method, target, reason)

    def __enter__(self) -> "UnixAllowlistProxy":
        self._socket_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._socket_path.unlink()
        except FileNotFoundError:
            pass
        server = _UnixProxyServer(str(self._socket_path), _Handler)
        # ``BaseHTTPRequestHandler`` reads these for its (silenced) logging; a Unix
        # server never sets them itself.
        server.server_name = "localhost"  # type: ignore[attr-defined]
        server.server_port = 0  # type: ignore[attr-defined]
        server.allowed_hosts = self._allowed  # type: ignore[attr-defined]
        server.record = self.record  # type: ignore[attr-defined]
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, name="allowlist-proxy-unix", daemon=True
        )
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        server, thread = self._server, self._thread
        self._server = self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=5)
        try:
            self._socket_path.unlink()
        except FileNotFoundError:
            pass


__all__ = ["AllowlistProxy", "UnixAllowlistProxy", "split_host_port"]
