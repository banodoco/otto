"""A tiny in-namespace TCP-to-Unix bridge for the contained actor.

The actor sandbox runs ``bwrap --unshare-all``: its network namespace has no
route to the host loopback, the public internet, ``github.com`` or
``169.254.169.254`` -- by kernel construction. The only way out is a Unix
domain socket the supervisor bind-mounts in, and there the supervisor runs the
real :class:`otto.calibration.proxy.UnixAllowlistProxy`.

This script is that missing hop. It is started *inside* the namespace and

1. binds a loopback TCP listener on ``127.0.0.1:0``,
2. points the child's ``HTTP(S)_PROXY`` at that listener, and
3. streams every accepted connection, both directions, to the supervisor's
   Unix socket.

Every request therefore lands on the same allowlist proxy as an uncontained run,
so the policy -- allowed hosts, ``CONNECT`` tunnels, plain-HTTP relay, ``403``
denials and the JSONL denial log -- is enforced in exactly one place.

It is deliberately a single stdlib file with no package imports: the supervisor
runs it by absolute path with ``-B`` so the candidate's ``PYTHONPATH`` is never
polluted by Otto's own checkout.
"""

from __future__ import annotations

import os
import select
import signal
import socket
import socketserver
import subprocess
import sys
import threading

#: How long a single bridged connection may sit idle before it is torn down.
TUNNEL_TIMEOUT = 300.0
_CHUNK = 65536


class _BridgeServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class _BridgeHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:  # pragma: no cover - I/O only
        upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            upstream.connect(self.server.unix_path)  # type: ignore[attr-defined]
        except OSError:
            upstream.close()
            return
        try:
            _pump(self.request, upstream)
        finally:
            upstream.close()


def _pump(client: socket.socket, upstream: socket.socket) -> None:
    """Copy bytes between a TCP client and the Unix upstream until either closes."""
    client.setblocking(True)
    upstream.setblocking(True)
    while True:
        try:
            readable, _, errored = select.select(
                [client, upstream], [], [client, upstream], TUNNEL_TIMEOUT
            )
        except OSError:
            return
        if errored or not readable:
            return
        for source in readable:
            peer = upstream if source is client else client
            try:
                data = source.recv(_CHUNK)
            except OSError:
                return
            if not data:
                return
            try:
                peer.sendall(data)
            except OSError:
                return


def _parse(argv: list[str]) -> tuple[str, list[str]]:
    if "--" not in argv:
        raise SystemExit("usage: _ns_proxy_bridge.py <unix_sock> -- <command...>")
    separator = argv.index("--")
    unix_path = argv[separator - 1] if separator else ""
    command = argv[separator + 1 :]
    if not unix_path or not command:
        raise SystemExit("usage: _ns_proxy_bridge.py <unix_sock> -- <command...>")
    return unix_path, command


def main(argv: list[str]) -> int:
    unix_path, command = _parse(argv)
    server = _BridgeServer(("127.0.0.1", 0), _BridgeHandler)
    server.unix_path = unix_path  # type: ignore[attr-defined]
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, name="ns-proxy-bridge", daemon=True)
    thread.start()

    env = dict(os.environ)
    proxy = f"http://127.0.0.1:{port}"
    env.update(
        {
            "HTTP_PROXY": proxy,
            "HTTPS_PROXY": proxy,
            "http_proxy": proxy,
            "https_proxy": proxy,
            "NO_PROXY": "127.0.0.1,localhost",
        }
    )

    child = subprocess.Popen(command, env=env)

    def _forward(signum: int, _frame: object) -> None:
        try:
            child.send_signal(signum)
        except OSError:
            pass

    previous = {sig: signal.signal(sig, _forward) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        returncode = child.wait()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    return returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
