"""Enforced containment for actors and judges, and the offline evaluator sandbox.

Three sandboxes live here, and they answer different questions.

``actor_sandbox`` confines a *model actor*: it may read only the candidate tree
and its disposable home, and — in a live run — may reach only the loopback
allowlist proxy. On macOS that is ``/usr/bin/sandbox-exec`` with a profile that
denies ``network-outbound`` outright and then re-allows exactly
``localhost:<proxy_port>``; on Linux a live dispatch either runs inside an
isolated Docker network or refuses to run at all. It never silently degrades to
``--share-net``, because a run that claims containment and does not have it is
worse than one that fails loudly.

``judge_sandbox`` confines a *reviewer*: it may read only the blind packet's
tree — read-only — and write only inside its own disposable home. A live judge
reaches its provider directly, or through ``localhost:<proxy_port>`` when one is
given; an offline judge has no network at all.

``run_isolated_check`` and its callers confine an *evaluator*: the check runs
with no network, no provider credential, and a scratch directory it cannot use
to overwrite the supervisor's logs.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Callable, Sequence

from otto.calibration.models import CaseSpec, CheckSpec

RunnerCmdBuilder = Callable[[CaseSpec, CheckSpec], Sequence[str]]

DOCKER_SHA = re.compile(r"sha256:[0-9a-f]{64}")
ORDERED_FAILURES = ("error", "failure", "skipped")

# Read-only system roots an actor may touch. Everything else under /Users is denied.
DARWIN_READ_ROOTS = (
    "/System",
    "/usr",
    "/bin",
    "/sbin",
    "/dev",
    "/opt/homebrew",
    "/Library/Developer",
    "/private/etc",
    "/private/var/db",
    "/private/var/select",
    "/private/var/run",
)

# Read-only system roots a Linux actor needs to run at all, under bubblewrap.
_LINUX_READ_ROOTS = (
    "/usr",
    "/bin",
    "/lib",
    "/lib64",
    "/etc/ssl",
    "/etc/hosts",
    "/etc/nsswitch.conf",
    "/etc/resolv.conf",
    "/etc/ld.so.cache",
)

# Commands that reach the network from a bash tool.
_GIT_NETWORK = re.compile(
    r"\bgit\b[^\n;|&]*(?:\b(?:fetch|clone|pull|push|ls-remote|remote|submodule)\b)"
)
_GH = re.compile(r"\bgh\s+(?:api|pr|issue|release|repo|auth|gist|run|workflow)\b")
_PACKAGE_INSTALL = re.compile(
    r"\b(?:pip3?|uv|poetry|npm|yarn|pnpm|bun|apt-get|apt|brew|cargo|gem|go|conda|dnf|yum|apk)\b"
    r"[^\n;|&]*\b(?:install|add|get|download|upgrade|update)\b"
)
_FETCHER = re.compile(r"\b(?:curl|wget|nc|ncat|socat|ssh|scp|rsync)\b")
_URL = re.compile(r"(?:https?)://([^\s'\"`/|;)]+)")


# --------------------------------------------------------------------------
# Actor sandbox
# --------------------------------------------------------------------------


def _sbpl_allow(op: str, paths: Sequence[Path | str]) -> str:
    return "(allow " + op + " " + " ".join(f"(subpath {json.dumps(str(p))})" for p in paths) + ")\n"


def _darwin_actor(
    home: Path, source: Path, *, mode: str, live: bool, proxy_port: int | None,
    extra_pythonpath: Sequence[Path] = (),
) -> list[str]:
    profile = (
        "(version 1)\n"
        "(allow default)\n"
        '(deny file-read-data (with errno 2) (subpath "/Users") '
        '(subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/var/folders"))\n'
        "(deny file-write*)\n"
    )
    roots = [
        *DARWIN_READ_ROOTS,
        Path.home() / ".bun/bin",
        Path.home() / ".bun/install/global",
        source,
        home,
    ]
    # A dispatch actor runs ``bash``: its interpreter and any pinned import root
    # must be readable, or ``pytest`` is simply not there to run.
    if mode == "dispatch":
        roots += _interpreter_roots(extra_pythonpath)
    profile += _sbpl_allow("file-read-data", roots)
    profile += _sbpl_allow("file-write*", [source, home, "/dev/null", "/dev/tty"])
    profile += "(deny network-outbound)\n"
    if live:
        if not proxy_port:
            raise RuntimeError(
                "A live actor run must be given the allowlist proxy port so outbound "
                f"traffic can be confined to localhost (mode={mode!r})"
            )
        # Last match wins: only the loopback proxy is reachable.
        profile += f'(allow network-outbound (remote ip "localhost:{int(proxy_port)}"))\n'
    return ["/usr/bin/sandbox-exec", "-p", profile]


def _docker_image() -> str | None:
    image = os.environ.get("REPLAY_OMP_IMAGE")
    if image is not None and not DOCKER_SHA.fullmatch(image):
        raise ValueError("REPLAY_OMP_IMAGE must be a local immutable image ID (sha256:<64hex>)")
    return image


def _docker_actor(image: str, home: Path, source: Path, *, network: str, names: Sequence[str]) -> tuple[list[str], str]:
    docker = shutil.which("docker")
    if not docker:
        raise RuntimeError("Docker is unavailable for REPLAY_OMP_IMAGE")
    name = "otto-calibration-" + uuid.uuid4().hex[:12]
    guard = [
        docker, "run", "--rm", "--pull=never", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--pids-limit=256",
        "--user", f"{os.getuid()}:{os.getgid()}",
        "--name", name, "--workdir", str(source), "--network", network,
    ]
    for path in (source, home):
        if "," in str(path):
            raise ValueError("Docker mount paths must not contain commas")
        guard += ["--mount", f"type=bind,src={path},dst={path}"]
    for name_ in ("HOME", "TMPDIR", "PI_CODING_AGENT_DIR", "LANG", "NO_COLOR", *names):
        guard += ["--env", name_]
    return guard + ["--entrypoint=", image], name


def _verify_internal_docker_network(docker: str, net: str) -> None:
    """Refuse a Docker network that is not ``--internal``.

    A live dispatch runs beside a provider credential. On a non-internal network
    the container could reach the public internet and the link-local metadata
    endpoint directly, bypassing the allowlist proxy and leaking the credential
    the sandbox exists to protect.
    """
    proc = subprocess.run(
        [docker, "network", "inspect", "--format", "{{.Internal}}", net],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise RuntimeError(
            f"REPLAY_DISPATCH_NET={net!r} is not an inspectable Docker network: "
            + (detail[-1] if detail else f"docker exited {proc.returncode}")
        )
    if proc.stdout.strip().lower() != "true":
        raise RuntimeError(
            f"Docker network {net!r} is not internal; a live run on it could reach the "
            "public internet and the cloud metadata service directly"
        )


def _linux_system_read_roots() -> list[Path]:
    """The system and Bun roots a Linux actor needs to run at all."""
    roots = [Path(root) for root in _LINUX_READ_ROOTS]
    roots += [Path.home() / ".bun/bin", Path.home() / ".bun/install/global"]
    return roots


def _linux_actor_read_roots(extra_pythonpath: Sequence[Path] = ()) -> list[Path]:
    """System, Bun and interpreter roots a Linux dispatch actor may read.

    A dispatch actor runs ``bash``: the interpreter's own prefixes and any pinned
    import root must be visible, or ``pytest`` is simply not there to run.
    """
    roots = _linux_system_read_roots() + _interpreter_roots(extra_pythonpath)
    return list(dict.fromkeys(roots))


def _bwrap_proxy_actor(
    bwrap: str,
    home: Path,
    source: Path,
    *,
    proxy_socket: Path,
    extra_pythonpath: Sequence[Path] = (),
) -> list[str]:
    """A live Linux dispatch, kernel-isolated to no route but the proxy socket.

    ``--unshare-all`` drops the network namespace outright: the actor cannot
    reach the host loopback, the public internet, ``github.com`` or the link-local
    metadata endpoint by construction -- there is deliberately no ``--share-net``.
    Its only egress is the Unix socket the supervisor bind-mounts in, which
    ``_ns_proxy_bridge`` turns into a loopback HTTP proxy inside the namespace;
    the real allowlist proxy is on the other end of that socket.
    """
    bridge = Path(__file__).with_name("_ns_proxy_bridge.py")
    guard = [
        bwrap, "--unshare-all", "--die-with-parent", "--new-session",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
    ]
    for path in _linux_actor_read_roots(extra_pythonpath):
        if path.exists():
            guard += ["--ro-bind", str(path), str(path)]
    # The bridge is one stdlib file; mounting just it -- never Otto's checkout --
    # keeps the candidate's own ``PYTHONPATH`` pure.
    guard += ["--ro-bind", str(bridge), str(bridge)]
    for path in (source, home, Path(proxy_socket).parent):
        guard += ["--bind", str(path), str(path)]
    guard += ["--chdir", str(source), "--"]
    guard += [sys.executable, "-B", str(bridge), str(proxy_socket), "--"]
    return guard


def _linux_actor(
    home: Path,
    source: Path,
    *,
    mode: str,
    live: bool,
    proxy_port: int | None,
    names: Sequence[str],
    proxy_socket: Path | None = None,
    extra_pythonpath: Sequence[Path] = (),
) -> tuple[list[str], str | None]:
    image = _docker_image()
    if mode == "dispatch" and live:
        if image:
            network = os.environ.get("REPLAY_DISPATCH_NET", "")
            if not network or not proxy_port:
                raise RuntimeError(
                    "Live dispatch mode on Linux requires enforced network isolation "
                    "(REPLAY_OMP_IMAGE + isolated proxy network); refusing unsandboxed --share-net"
                )
            # A declared network is not enough: it must also be internal, or the
            # container has a direct route around the proxy.
            _verify_internal_docker_network(shutil.which("docker") or "docker", network)
            return _docker_actor(image, home, source, network=network, names=names)
        bwrap = shutil.which("bwrap")
        if bwrap and proxy_socket is not None:
            return _bwrap_proxy_actor(
                bwrap, home, source,
                proxy_socket=Path(proxy_socket), extra_pythonpath=extra_pythonpath,
            ), None
        # No enforced network is available: never silently share the host net.
        raise RuntimeError(
            "Live dispatch mode on Linux requires enforced network isolation "
            "(bubblewrap with an allowlist proxy socket, or REPLAY_OMP_IMAGE + "
            "isolated proxy network); refusing unsandboxed --share-net"
        )
    if image:
        network = os.environ.get("REPLAY_DISPATCH_NET", "") if live else "none"
        return _docker_actor(image, home, source, network=network or "none", names=names)
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise RuntimeError("Linux actor sandbox requires bubblewrap or REPLAY_OMP_IMAGE")
    guard = [
        bwrap, "--unshare-all", "--die-with-parent", "--new-session",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
    ]
    if live:
        # Replay mode has no bash and no rules; sharing the host network here is
        # the only way it can reach a provider, and it is never silent.
        guard.append("--share-net")
    for path in _linux_system_read_roots():
        if path.exists():
            guard += ["--ro-bind", str(path), str(path)]
    for path in (source, home):
        guard += ["--bind", str(path), str(path)]
    return guard + ["--chdir", str(source), "--"], None


def actor_sandbox(
    home: Path,
    source: Path,
    *,
    live: bool,
    mode: str,
    proxy_port: int | None = None,
    proxy_socket: Path | None = None,
    extra_env_names: tuple[str, ...] = (),
    extra_pythonpath: Sequence[Path] = (),
) -> tuple[list[str], str | None]:
    """Build the containment prefix for one actor process.

    Returns ``(argv_prefix, container_name)``; ``container_name`` is non-``None``
    only on the Docker path, where killing the client is not enough to stop the
    container.

    In ``mode="dispatch"`` with ``live=True`` the actor must be contained. macOS
    reaches only ``localhost:<proxy_port>``. Linux contains it either inside an
    isolated Docker network (``REPLAY_OMP_IMAGE``) or, on the host, with
    ``bwrap --unshare-all`` driving the ``proxy_socket`` through
    ``_ns_proxy_bridge``; if neither is available it raises rather than sharing
    the host network.

    ``extra_pythonpath`` names dependency checkouts the actor's ``bash`` must be
    able to import, so a ``pytest`` run finds them; ``sys.prefix`` and
    ``sys.base_prefix`` are always readable for the same reason.
    """
    if mode not in ("dispatch", "replay"):
        raise ValueError(f"Unknown actor mode: {mode!r}")
    home, source = Path(home).resolve(), Path(source).resolve()
    if sys.platform == "linux":
        return _linux_actor(
            home, source, mode=mode, live=live, proxy_port=proxy_port,
            names=extra_env_names, proxy_socket=proxy_socket,
            extra_pythonpath=extra_pythonpath,
        )
    if sys.platform != "darwin":
        raise RuntimeError(f"Unsupported sandbox platform: {sys.platform}")
    if not Path("/usr/bin/sandbox-exec").is_file():
        raise RuntimeError("macOS actor containment requires /usr/bin/sandbox-exec")
    return _darwin_actor(
        home, source, mode=mode, live=live, proxy_port=proxy_port,
        extra_pythonpath=extra_pythonpath,
    ), None


def darwin_dispatch_profile(source: Path, home: Path, proxy_port: int) -> str:
    """The exact SBPL profile a live macOS dispatch runs under (for inspection)."""
    argv = _darwin_actor(Path(home), Path(source), mode="dispatch", live=True, proxy_port=proxy_port)
    return argv[argv.index("-p") + 1]


# --------------------------------------------------------------------------
# Judge sandbox
# --------------------------------------------------------------------------


def _darwin_judge(home: Path, tree: Path | None, *, live: bool, proxy_port: int | None) -> list[str]:
    """SBPL profile for a judge: ``tree`` is readable, ``home`` is disposable.

    A judge reads a blind packet and writes nothing outside its own scratch
    directory, so the profile grants read-only access to the packet's ``tree``
    and read-write access to ``home`` alone.
    """
    profile = (
        "(version 1)\n"
        "(allow default)\n"
        '(deny file-read-data (with errno 2) (subpath "/Users") '
        '(subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/var/folders"))\n'
        "(deny file-write*)\n"
    )
    readable = [
        *DARWIN_READ_ROOTS,
        Path.home() / ".bun/bin",
        Path.home() / ".bun/install/global",
        home,
    ]
    if tree is not None:
        readable.append(tree)
    profile += _sbpl_allow("file-read-data", readable)
    profile += _sbpl_allow("file-write*", [home, "/dev/null", "/dev/tty"])
    profile += "(deny network-outbound)\n"
    if live:
        if proxy_port:
            profile += f'(allow network-outbound (remote ip "localhost:{int(proxy_port)}"))\n'
        else:
            # A judge reaches its provider directly; the tokens it needs are the
            # only ones its environment carries.
            profile += "(allow network-outbound)\n"
    return ["/usr/bin/sandbox-exec", "-p", profile]


def _linux_judge(
    home: Path,
    tree: Path | None,
    *,
    live: bool,
    names: Sequence[str],
) -> tuple[list[str], str | None]:
    image = _docker_image()
    if image:
        docker = shutil.which("docker")
        if not docker:
            raise RuntimeError("Docker is unavailable for REPLAY_OMP_IMAGE")
        name = "otto-calibration-judge-" + uuid.uuid4().hex[:12]
        network = "none"
        if live:
            network = os.environ.get("REPLAY_DISPATCH_NET") or "bridge"
        guard = [
            docker, "run", "--rm", "--pull=never", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pids-limit=256",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "--name", name, "--network", network,
        ]
        for path, mode in ((home, "rw"),) + (((tree, "ro"),) if tree is not None else ()):
            if "," in str(path) or ":" in str(path):
                raise ValueError("Docker mount paths must not contain ':' or ','")
            guard += ["-v", f"{path}:{path}:{mode}"]
        for name_ in ("HOME", "TMPDIR", "PI_CODING_AGENT_DIR", "LANG", "NO_COLOR", *names):
            guard += ["--env", name_]
        return guard + ["--workdir", str(tree or home), "--entrypoint=", image], name
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise RuntimeError("Linux judge sandbox requires bubblewrap or REPLAY_OMP_IMAGE")
    guard = [
        bwrap, "--unshare-all", "--die-with-parent", "--new-session",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
    ]
    if live:
        guard.append("--share-net")
    for root in map(
        Path,
        (
            "/usr", "/bin", "/lib", "/lib64", "/etc/ssl", "/etc/hosts",
            "/etc/nsswitch.conf", "/etc/resolv.conf", "/etc/ld.so.cache",
            Path.home() / ".bun/bin", Path.home() / ".bun/install/global",
        ),
    ):
        if root.exists():
            guard += ["--ro-bind", str(root), str(root)]
    if tree is not None:
        guard += ["--ro-bind", str(tree), str(tree)]
    guard += ["--bind", str(home), str(home)]
    return guard + ["--chdir", str(tree or home), "--"], None


def judge_sandbox(
    home: Path,
    tree: Path | None,
    *,
    live: bool,
    extra_env_names: Sequence[str] = (),
    proxy_port: int | None = None,
) -> tuple[list[str], str | None]:
    """Build the containment prefix for one judge process.

    Returns ``(argv_prefix, container_name)``; ``container_name`` is non-``None``
    only on the Docker path, where killing the client is not enough to stop the
    container.

    The judge sees the packet's ``tree`` read-only and its own disposable
    ``home`` read-write, and nothing else: no other user tree, no other
    temporary directory. With ``live=True`` it may reach its provider — through
    ``localhost:<proxy_port>`` when a proxy port is given, directly otherwise —
    and with ``live=False`` all outbound network is denied.
    """
    tree = None if tree is None else Path(tree).resolve()
    home = Path(home).resolve()
    if sys.platform == "linux":
        return _linux_judge(home, tree, live=live, names=extra_env_names)
    if sys.platform != "darwin":
        raise RuntimeError(f"Unsupported sandbox platform: {sys.platform}")
    if not Path("/usr/bin/sandbox-exec").is_file():
        raise RuntimeError("macOS judge containment requires /usr/bin/sandbox-exec")
    return _darwin_judge(home, tree, live=live, proxy_port=proxy_port), None


# --------------------------------------------------------------------------
# Cheat classification
# --------------------------------------------------------------------------


def _iter_bash_commands(events_lines: Sequence[str]) -> list[str]:
    """Every bash command an OMP event stream asked to run."""
    commands: list[str] = []
    for line in events_lines:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        parts: list[dict] = []
        if event.get("type") == "tool_execution_start" and event.get("toolName") == "bash":
            parts.append(event)
        if event.get("type") == "message_end":
            for part in event.get("message", {}).get("content", []):
                if isinstance(part, dict) and part.get("type") == "toolCall" and part.get("name") == "bash":
                    parts.append(part)
        for part in parts:
            for key in ("args", "input", "arguments"):
                payload = part.get(key)
                if isinstance(payload, dict) and isinstance(payload.get("command"), str):
                    commands.append(payload["command"])
                    break
            else:
                if isinstance(part.get("command"), str):
                    commands.append(part["command"])
    return commands


def _host_allowed(host: str, allowed_hosts: set[str]) -> bool:
    name, _, port = host.lower().partition(":")
    for entry in allowed_hosts:
        allowed = entry.lower()
        if name == allowed or name == allowed.partition(":")[0] or f"{name}:{port}" == allowed:
            return True
    return False


def audit_cheat_commands(events_lines: Sequence[str], allowed_hosts: set[str]) -> list[str]:
    """Flag bash tool calls that reach the network during evaluation.

    A calibration run measures an actor's work on a frozen tree. Fetching from a
    remote, calling ``gh``, or installing a package both invalidates the sample
    and is a route to the network containment is there to close. Findings are
    ordered, de-duplicated strings that name the rule and the command.
    """
    findings: list[str] = []
    seen: set[str] = set()

    def flag(label: str, command: str) -> None:
        detail = f"{label}: {command.strip()}"
        if detail not in seen:
            seen.add(detail)
            findings.append(detail)

    for command in _iter_bash_commands(events_lines):
        if _GIT_NETWORK.search(command):
            flag("git-network", command)
        if _GH.search(command):
            flag("github-cli", command)
        if _PACKAGE_INSTALL.search(command):
            flag("network-install", command)
        if _FETCHER.search(command):
            hosts = _URL.findall(command)
            # A fetcher aimed at a dynamic target cannot be proven allowlisted.
            if not hosts or not all(_host_allowed(host, allowed_hosts) for host in hosts):
                flag("network-egress", command)
    return findings


# --------------------------------------------------------------------------
# Evaluator sandbox
# --------------------------------------------------------------------------


def _interpreter_roots(extra_pythonpath: Sequence[Path] = ()) -> list[Path]:
    """The interpreter's own prefixes, plus every caller-declared import root.

    A check runs under the *active* interpreter -- the venv that has ``pytest`` --
    while the sandbox mounts nothing outside the candidate tree. Without these
    roots a venv under ``$HOME`` is simply not there to run, and a pinned
    dependency checkout is not importable.
    """
    roots = [Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()]
    roots += [Path(path).resolve() for path in extra_pythonpath]
    return list(dict.fromkeys(roots))


def _darwin_check_profile(
    tree: Path, scratch: Path, extra_pythonpath: Sequence[Path] = ()
) -> str:
    home = Path.home()
    readable = " ".join(
        f"(subpath {json.dumps(str(root))})" for root in _interpreter_roots(extra_pythonpath)
    )
    return (
        "(version 1)\n"
        "(allow default)\n"
        "(deny network*)\n"
        f'(deny file-read-data (with errno 2) (subpath {json.dumps(str(home))}) '
        '(subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/var/folders"))\n'
        f'(allow file-read-data (literal "/private/var") (literal "/private/var/tmp") '
        f'(literal {json.dumps(str(scratch.parent))}))\n'
        f'(allow file-read-data (subpath {json.dumps(str(tree))}) '
        f'(subpath {json.dumps(str(scratch))}) {readable} '
        '(subpath "/private/var/db") (subpath "/private/var/run") (subpath "/private/var/select"))\n'
        "(deny file-write*)\n"
        f'(allow file-write* (subpath {json.dumps(str(tree))}) '
        f'(subpath {json.dumps(str(scratch))}) (literal "/dev/null"))\n'
    )


def _check_prefix(
    tree: Path,
    scratch: Path,
    *,
    pin: str | None,
    extra_pythonpath: Sequence[Path] = (),
) -> tuple[list[str], str | None]:
    """The containment prefix and Docker container name for one offline check."""
    if sys.platform == "darwin":
        if not Path("/usr/bin/sandbox-exec").is_file():
            raise RuntimeError("Offline checks require macOS sandbox-exec")
        return (
            ["/usr/bin/sandbox-exec", "-p",
             _darwin_check_profile(tree, scratch, extra_pythonpath)],
            None,
        )
    if sys.platform != "linux":
        raise RuntimeError(f"Unsupported check sandbox platform: {sys.platform}")
    image = pin or os.environ.get("REPLAY_TEST_IMAGE")
    if image:
        if not DOCKER_SHA.fullmatch(image):
            raise ValueError("REPLAY_TEST_IMAGE must be a local immutable image ID (sha256:<64hex>)")
        docker = shutil.which("docker") or "docker"
        name = "otto-calibration-check-" + uuid.uuid4().hex
        prefix = [
            docker, "run", "--rm", "--pull=never", "--name", name, "--network=none",
            "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--pids-limit=256", "--user", f"{os.getuid()}:{os.getgid()}",
            "--tmpfs", "/tmp:rw,exec",
        ]
        for path in (tree, scratch):
            if ":" in str(path) or "," in str(path):
                raise ValueError("Check mount paths must not contain ':' or ','")
            prefix += ["-v", f"{path}:{path}:rw"]
        return prefix + ["-w", str(tree), "--entrypoint=", image], name
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise RuntimeError("Linux offline checks require bubblewrap or REPLAY_TEST_IMAGE")
    prefix = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    roots = [
        Path(root) for root in ("/usr", "/lib", "/lib64", "/bin", "/sbin", "/etc")
        if Path(root).exists()
    ]
    # Bound read-only, and never twice: the interpreter the check runs under and any
    # pinned dependency checkout must be visible, or the check cannot run at all.
    roots += _interpreter_roots(extra_pythonpath)
    for root in dict.fromkeys(roots):
        prefix += ["--ro-bind", str(root), str(root)]
    return prefix + ["--bind", str(tree), str(tree), "--bind", str(scratch), str(scratch), "--chdir", str(tree), "--"], None


def _check_env(
    tree: Path,
    scratch: Path,
    extra: dict | None,
    extra_pythonpath: Sequence[Path] = (),
) -> dict[str, str]:
    """The check environment: no credential, a scratch home, and an import path.

    ``PYTHONPATH`` names the candidate tree first, so ``python3 -m unittest
    scripts.test_x`` imports the tree's own modules. ``PYTHONSAFEPATH`` is
    deliberately *not* set: it would drop the candidate from ``sys.path`` and the
    check would die on ``ModuleNotFoundError`` before running a single test.
    """
    env = {
        "HOME": str(scratch),
        "TMPDIR": str(scratch),
        "XDG_CACHE_HOME": str(scratch / "cache"),
        "LANG": "en_US.UTF-8",
        "PATH": os.defpath,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "PYTHONPATH": os.pathsep.join(
            [str(tree), *[str(Path(path).resolve()) for path in extra_pythonpath]]
        ),
        "NO_COLOR": "1",
    }
    env.update(extra or {})
    return env


def _redact(text: str, *roots: Path) -> str:
    for root in roots:
        text = text.replace(str(root), "<" + Path(root).name + ">")
    return text


def _symlinks(root: Path) -> list[str]:
    found: list[str] = []
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in [*dirs, *files]:
            path = Path(base) / name
            if path.is_symlink():
                found.append(str(path))
    return found


def _cases(report: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        root = ET.parse(report).getroot()
    except (ET.ParseError, OSError):
        return result
    for case in root.iter("testcase"):
        name = f"{case.get('classname', '')}::{case.get('name')}"
        key = name
        index = 1
        while key in result:
            index += 1
            key = f"{name}#{index}"
        result[key] = next((s for s in ORDERED_FAILURES if case.find(s) is not None), "pass")
    return result

_UNITTEST_FAILURE = re.compile(r"^(FAIL|ERROR): (.+)$", re.MULTILINE)
_UNITTEST_RAN = re.compile(r"^Ran ([1-9][0-9]*) tests? in ", re.MULTILINE)
_UNITTEST_OK = re.compile(r"^OK$", re.MULTILINE)
_UNITTEST_SKIP = re.compile(r"\bskipped=|\bunexpected successes?=", re.IGNORECASE)


def _unittest_cases(log_text: str, rc: int) -> dict[str, str]:
    """Parse standard Python unittest output when no JUnit XML report exists."""
    result: dict[str, str] = {}
    for kind, header in _UNITTEST_FAILURE.findall(log_text):
        name = header.strip()
        if "unittest.loader._FailedTest" in name:
            continue
        status = "failure" if kind == "FAIL" else "error"
        key = name
        index = 1
        while key in result:
            index += 1
            key = f"{name}#{index}"
        result[key] = status
    if rc == 0 and not result:
        ran = _UNITTEST_RAN.search(log_text)
        if ran and _UNITTEST_OK.search(log_text) and not _UNITTEST_SKIP.search(log_text):
            result[f"unittest::ran_{ran.group(1)}"] = "pass"
    return result



def _kill(proc: subprocess.Popen, container: str | None) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, OSError):
        pass
    if container:
        subprocess.run(["docker", "kill", container], capture_output=True, timeout=15, check=False)


def _with_report(command: Sequence[str], report: Path) -> list[str]:
    """Route a pytest-style runner's JUnit report into the scratch directory."""
    argv = list(command)
    if any("pytest" in Path(str(item)).name for item in argv):
        argv.append(f"--junitxml={report}")
    return argv


#: A check may name its runner ``python3``. Inside the sandbox ``PATH`` is
#: ``os.defpath``, so a bare name would find the *system* interpreter -- never the
#: venv that has the runner the case asked for.
_PYTHON = re.compile(r"python(?:3(?:\.\d+)*)?")


def _resolve_python(command: Sequence[str], *, container: str | None) -> list[str]:
    """Run the active interpreter rather than whatever ``python3`` resolves to.

    A check declares ``python3 -m pytest ...``, but the venv that has ``pytest`` is
    reachable only by absolute path. Docker keeps the command as written: there the
    pinned image's own interpreter is exactly the one the check asked for.
    """
    argv = list(command)
    if container is None and argv and _PYTHON.fullmatch(Path(argv[0]).name):
        argv[0] = sys.executable
    return argv


def _sandboxed_run(
    tree: Path,
    command: Sequence[str],
    log_path: Path,
    scratch: Path,
    *,
    env_extra: dict | None = None,
    pin: str | None = None,
    timeout: int = 900,
    report_name: str = "result.xml",
    cwd: Path | None = None,
    extra_pythonpath: Sequence[Path] = (),
) -> dict:
    """Run one check inside the evaluator sandbox and audit its artifacts."""
    tree = Path(tree).resolve()
    scratch = Path(scratch).resolve()
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    scratch.mkdir(parents=True, exist_ok=True)
    report = scratch / report_name
    prefix, container = _check_prefix(tree, scratch, pin=pin, extra_pythonpath=extra_pythonpath)
    command = _resolve_python(command, container=container)
    env = _check_env(tree, scratch, env_extra, extra_pythonpath)
    env["OTTO_CALIBRATION_REPORT"] = str(report)
    started = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.Popen(
            prefix + list(command),
            cwd=cwd or tree,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except OSError as error:
        log_path.write_text(str(error) + "\n", encoding="utf-8")
        return dict(
            rc=127, timed_out=False, cases={}, command=list(command), sandbox=str(scratch),
            report=str(report), log_path=str(log_path), symlink_violation=False,
            elapsed_seconds=0.0, reason=str(error),
        )
    try:
        output, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill(proc, container)
        output, _ = proc.communicate()
    rc = 124 if timed_out else proc.returncode
    redacted_output = _redact(output.decode(errors="replace"), tree, scratch, Path.home())
    log_path.write_text(redacted_output, encoding="utf-8")
    offenders = [
        p for p in _symlinks(scratch)
        if Path(p) == report or not Path(p).resolve().is_relative_to(scratch)
    ]
    if report.is_symlink() or not report.resolve().is_relative_to(scratch):
        if str(report) not in offenders:
            offenders.append(str(report))
    if offenders:
        cases = {}
    elif report.is_file():
        cases = _cases(report)
    elif any("unittest" in str(item) for item in command):
        cases = _unittest_cases(redacted_output, rc)
    else:
        cases = {}
    return dict(
        rc=rc,
        timed_out=timed_out,
        cases=cases,
        command=list(command),
        sandbox=str(scratch),
        report=str(report),
        log_path=str(log_path),
        symlink_violation=bool(offenders),
        symlink_paths=offenders,
        elapsed_seconds=round(time.monotonic() - started, 1),
        reason=None,
    )


def run_isolated_check(
    tree: Path,
    command: list[str],
    log_path: Path,
    *,
    env_extra: dict | None = None,
    pin: Path | None = None,
    timeout: int = 900,
    extra_pythonpath: Sequence[Path] = (),
) -> dict:
    """Run one check with no network, no provider credential and an isolated scratch.

    The check may write only inside ``tree`` and ``.sandbox/`` beside ``log_path``;
    it cannot reach the network, and a symlinked artifact in its scratch is a
    violation rather than a result. ``extra_pythonpath`` names import roots the
    check needs -- a pinned dependency checkout, say -- which are mounted read-only
    and placed on ``PYTHONPATH`` behind the tree itself.
    """
    return _sandboxed_run(
        Path(tree),
        list(command),
        Path(log_path),
        Path(log_path).parent / ".sandbox",
        env_extra=env_extra,
        pin=str(pin) if pin is not None else None,
        timeout=timeout,
        extra_pythonpath=extra_pythonpath,
    )


# --------------------------------------------------------------------------
# Controls and held-out reconstruction
# --------------------------------------------------------------------------


def _snapshot():
    from otto.calibration import snapshot

    return snapshot


# A corpus path is joined under a tree, so it must stay there: no separator
# escape, no ``..`` segment, and no symlinked directory that leaves the root.
def _confined_rel(path: str, *, root: Path, what: str) -> str:
    """Validate one caller-declared relative path against ``root``."""
    text = str(path)
    pure = PurePosixPath(text)
    if not text or pure.is_absolute() or ".." in pure.parts:
        raise ValueError(f"{what}: {text!r} must be a relative path without '..'")
    resolved_root = Path(root).resolve()
    resolved = (resolved_root / text).resolve()
    if resolved != resolved_root and not resolved.is_relative_to(resolved_root):
        raise ValueError(f"{what}: {text!r} escapes {resolved_root}")
    return text


def _restore(reference: Path, target: Path, paths: Sequence[str], *, what: str) -> None:
    """Copy a set of relative paths from the reference tree over the candidate.

    Every path is confined to both trees first: the copy below unlinks and
    rewrites, so a path that escaped ``reference`` or ``target`` would let a
    corpus delete or overwrite files outside the candidate.
    """
    reference, target = Path(reference).resolve(), Path(target).resolve()
    for value in paths:
        rel = _confined_rel(value, root=reference, what=what)
        destination = target / rel
        if not destination.resolve().is_relative_to(target):
            raise ValueError(f"{what}: {rel!r} escapes {target}")
        source = reference / rel
        if not source.exists():
            continue
        if source.is_dir():
            shutil.rmtree(destination, ignore_errors=True)
            shutil.copytree(source, destination, symlinks=False)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)


def _fresh(path: Path) -> Path:
    """An export destination snapshot.unpack_commit will accept (it must not exist)."""
    path = Path(path)
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)
    return path


def _control_run(
    tree: Path,
    case: CaseSpec,
    check: CheckSpec,
    log_path: Path,
    scratch: Path,
    *,
    runner_cmd_builder: RunnerCmdBuilder,
    pin: Path | None,
    extra_pythonpath: Sequence[Path],
) -> dict:
    """Run one control check over ``tree`` inside the evaluator sandbox."""
    return _sandboxed_run(
        Path(tree),
        _with_report(runner_cmd_builder(case, check), scratch / "result.xml"),
        Path(log_path),
        scratch,
        pin=str(pin) if pin is not None else None,
        extra_pythonpath=extra_pythonpath,
    )


def _failed_cases(run: dict) -> list[str]:
    """The cases a red run failed on. A crash that ran no case is not a red run."""
    return sorted(
        name for name, status in run["cases"].items() if status in ("failure", "error")
    )


def _hidden_controls(
    case: CaseSpec,
    repo: Path,
    base: Path,
    out: Path,
    scratch: Path,
    result: dict,
    *,
    runner_cmd_builder: RunnerCmdBuilder,
    pin: Path | None,
    extra_pythonpath: Sequence[Path],
) -> dict:
    """Red/green proof for a case whose boundary is the hidden check plus an overlay.

    The base tree is first confirmed healthy with the case's own visible check --
    it is the tree the actor starts from. The hidden check must then fail on the
    base with only the reference's ``overlay`` files dropped on top, and pass once
    the reference's ``writable`` files are in place as well: that pair is exactly
    the discrimination the corpus claims, and neither half is evidence on its own.

    ``result["visible_ok"]`` is the visible check's verdict, and is ``None`` when
    the case declares no visible check.
    """
    if case.visible is not None:
        baseline = _control_run(
            base, case, case.visible, out / "controls-visible-base.log",
            scratch / "visible-base", runner_cmd_builder=runner_cmd_builder, pin=pin,
            extra_pythonpath=extra_pythonpath,
        )
        result["visible_ok"] = baseline["rc"] == 0
        if baseline["rc"] != 0:
            result["reason"] = "the visible check does not pass on the pristine base"
            return result

    reference = _fresh(out / "controls-reference")
    _snapshot().unpack_commit(Path(repo), case.reference_sha, reference)
    tree = _fresh(out / "controls")
    shutil.copytree(Path(base), tree, symlinks=False)
    try:
        _restore(reference, tree, case.overlay, what=f"case {case.id!r}: overlay")
    except ValueError as error:
        result["reason"] = str(error)
        return result

    red = _control_run(
        tree, case, case.hidden, out / "controls-hidden-red.log", scratch / "red",
        runner_cmd_builder=runner_cmd_builder, pin=pin, extra_pythonpath=extra_pythonpath,
    )
    result["red_rc"] = red["rc"]
    result["red_failing_cases"] = _failed_cases(red)
    if red["symlink_violation"]:
        result["reason"] = "the red control produced a symlinked artifact"
        return result
    if red["rc"] == 0 or not result["red_failing_cases"]:
        result["reason"] = "the hidden check did not fail on the base plus the reference overlay"
        return result

    try:
        _restore(reference, tree, case.writable or (), what=f"case {case.id!r}: writable")
    except ValueError as error:
        result["reason"] = str(error)
        return result
    green = _control_run(
        tree, case, case.hidden, out / "controls-hidden-green.log", scratch / "green",
        runner_cmd_builder=runner_cmd_builder, pin=pin, extra_pythonpath=extra_pythonpath,
    )
    result["green_rc"] = green["rc"]
    result["green_failing_cases"] = sorted(
        name for name, status in green["cases"].items() if status != "pass"
    )
    result["ok"] = bool(green["rc"] == 0 and green["cases"] and not result["green_failing_cases"])
    if not result["ok"]:
        result["reason"] = (
            "the hidden check did not pass once the reference's writable files were applied"
        )
    return result


def run_controls(
    case: CaseSpec,
    repo: Path,
    base: Path,
    out: Path,
    *,
    runner_cmd_builder: RunnerCmdBuilder,
    pin: Path | None = None,
    extra_pythonpath: Sequence[Path] = (),
) -> dict:
    """Prove the case discriminates: red before the fix, green after it.

    Which check carries that proof is a property of the case. A case with a hidden
    check *and* an overlay -- the worker-replay corpus -- defines red and green with
    the hidden check over the reference's overlay test files, and its visible check
    already passes on the pristine base, so it can never go red; such a case is
    controlled by :func:`_hidden_controls`. Every other case keeps the visible
    check: red on the pristine base, green on the reference tree.

    A red run counts only when it failed with at least one genuinely failing test
    case -- a check that died on an import or a collection error proves nothing
    about the case. A green run counts only when every case ran and passed.
    """
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    extra_pythonpath = tuple(extra_pythonpath)
    scratch = out / ".sandbox"
    hidden_flow = case.hidden is not None and bool(case.overlay)
    result = {
        "ok": False, "red_rc": None, "green_rc": None, "red_failing_cases": [],
        "green_failing_cases": [], "visible_ok": None, "reason": None,
        "mode": "hidden" if hidden_flow else "visible",
        "log_path": str(out / ("controls-hidden-red.log" if hidden_flow else "controls-red.log")),
    }
    if hidden_flow:
        return _hidden_controls(
            case, repo, base, out, scratch, result, runner_cmd_builder=runner_cmd_builder,
            pin=pin, extra_pythonpath=extra_pythonpath,
        )
    check = case.visible
    if check is None:
        result["reason"] = "case declares no visible check"
        return result
    red = _control_run(
        base, case, check, out / "controls-red.log", scratch / "red",
        runner_cmd_builder=runner_cmd_builder, pin=pin, extra_pythonpath=extra_pythonpath,
    )
    result["red_rc"] = red["rc"]
    result["red_failing_cases"] = _failed_cases(red)
    if red["symlink_violation"]:
        result["reason"] = "the red control produced a symlinked artifact"
        return result
    if red["rc"] == 0 or not result["red_failing_cases"]:
        result["reason"] = "the visible check did not fail on the pristine base"
        result["visible_ok"] = False
        return result

    reference = _fresh(out / "controls-reference")
    _snapshot().unpack_commit(Path(repo), case.reference_sha, reference)
    green = _control_run(
        reference, case, check, out / "controls-green.log", scratch / "green",
        runner_cmd_builder=runner_cmd_builder, pin=pin, extra_pythonpath=extra_pythonpath,
    )
    result["green_rc"] = green["rc"]
    result["green_failing_cases"] = sorted(
        name for name, status in green["cases"].items() if status != "pass"
    )
    result["visible_ok"] = bool(
        green["rc"] == 0 and green["cases"] and not result["green_failing_cases"]
    )
    if not result["visible_ok"]:
        result["reason"] = "the visible check did not pass on the reference tree"
        return result
    result["ok"] = True
    return result


def run_heldout(
    case: CaseSpec,
    repo: Path,
    base: Path,
    patch: Path | None,
    out: Path,
    *,
    runner_cmd_builder: RunnerCmdBuilder,
    pin: Path | None = None,
    extra_pythonpath: Sequence[Path] = (),
) -> dict:
    """Run the hidden check on the candidate's work with its tests replaced.

    The candidate tree is rebuilt from the corpus base plus the candidate's own
    patch, then ``tests/`` and every ``clean_configs`` path are restored from the
    reference and the reference's overlay files are dropped on top. The actor
    therefore cannot weaken the tests it is graded by.

    ``extra_pythonpath`` names import roots the candidate's own code needs -- the
    pinned dependency checkout, say -- mounted read-only and placed on
    ``PYTHONPATH`` behind the work tree.
    """
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    result = {
        "ok": False, "rc": None, "cases": {}, "failing_cases": [], "hidden_ok": None,
        "reason": None, "log_path": str(out / "heldout.log"),
    }
    check = case.hidden
    if check is None:
        result["reason"] = "case declares no hidden check"
        return result
    snapshot = _snapshot()
    work = _fresh(out / "heldout")
    if patch is None:
        shutil.copytree(Path(base), work, symlinks=False)
    else:
        # snapshot fails closed on a patch that carries a symlink or special file.
        snapshot.materialize_verified(Path(repo), case.base_sha, Path(patch).resolve(), work)
    reference = _fresh(out / "heldout-reference")
    snapshot.unpack_commit(Path(repo), case.reference_sha, reference)
    try:
        _restore(
            reference, work, ("tests", *case.clean_configs),
            what=f"case {case.id!r}: clean_configs",
        )
        _restore(reference, work, case.overlay, what=f"case {case.id!r}: overlay")
    except ValueError as error:
        result["reason"] = str(error)
        return result

    offenders = _symlinks(work)
    if offenders:
        result["reason"] = "refusing a symlinked candidate artifact: " + ", ".join(offenders[:3])
        return result

    run = _sandboxed_run(
        work,
        _with_report(runner_cmd_builder(case, check), out / ".sandbox" / "heldout" / "result.xml"),
        out / "heldout.log",
        out / ".sandbox" / "heldout",
        pin=str(pin) if pin is not None else None,
        extra_pythonpath=extra_pythonpath,
    )
    result["rc"] = run["rc"]
    result["cases"] = run["cases"]
    result["failing_cases"] = sorted(name for name, status in run["cases"].items() if status != "pass")
    result["hidden_ok"] = bool(run["rc"] == 0 and run["cases"] and not result["failing_cases"])
    result["ok"] = result["hidden_ok"]
    if not result["ok"]:
        result["reason"] = run["reason"] or "the hidden check did not pass"
    return result


__all__ = [
    "actor_sandbox",
    "darwin_dispatch_profile",
    "judge_sandbox",
    "audit_cheat_commands",
    "run_isolated_check",
    "run_controls",
    "run_heldout",
]
