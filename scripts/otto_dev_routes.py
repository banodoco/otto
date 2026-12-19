"""Otto dev's local author route policy. No review or recovery authority.

Resolve commands on the trusted dispatcher host. Run in Otto's isolated clone
with a minimal host environment, retaining both output streams locally. The
dispatcher owns the commit if the sandbox protects .git, and always owns push.
"""

from datetime import datetime, timezone
from hashlib import sha256
import os
import re
from pathlib import Path
import select
import shutil
import subprocess
import sys


# 15 December 2026, 23:59 Pacific. Refuse starts at the boundary.
VERSIONS = {"codex": "codex-cli 0.177.1", "muse": "Muse Code 1.5.0 (1.5.0-R11039.1)"}


def _modal_endpoint() -> str:
    # Host configuration only. No board, packet or model supplied endpoint.
    url = os.environ.get("OTTO_MODAL_BASE_URL", "").rstrip("/")
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+/v1", url):
        raise RuntimeError("expected approved Modal HTTPS /v1 endpoint; hold before reservation")
    return url


def _deepseek_endpoint() -> str:
    # Host configuration only, from OMP's modal-deepseek provider entry.
    url = os.environ.get("OTTO_DEEPSEEK_BASE_URL", "").rstrip("/")
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+/v1", url):
        raise RuntimeError("expected approved Modal HTTPS /v1 endpoint; hold before reservation")
    return url


def author_environment(route: str) -> dict[str, str]:
    """Build only the author CLI environment, never the proof environment.

    This is a local prerequisite check, not an authenticated provider call.
    Do not look up another session, read login contents or persist the result.
    """
    if route not in ("N", "X", "S"):
        raise ValueError("unsupported ordinary author route")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
    # Hosted Cloud needs its approved outgoing HTTPS proxy and system trust bundle.
    # Do not forward arbitrary parent settings or any credentials in proxy URLs.
    from urllib.parse import urlsplit
    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        if value := os.environ.get(name):
            entry = urlsplit(value)
            if entry.scheme not in ("http", "https") or not entry.hostname or entry.username is not None or entry.password is not None or entry.query or entry.fragment:
                raise RuntimeError("unexpected Cloud proxy configuration")
            env[name] = value
    for name in ("NO_PROXY", "no_proxy", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        if value := os.environ.get(name):
            env[name] = value
    if "SSL_CERT_FILE" in env:
        env["CODEX_CA_CERTIFICATE"] = env["SSL_CERT_FILE"]
    if route == "X":
        _modal_endpoint()
        token = os.environ.get("MODAL_PROXY_TOKEN", "")
        if not token or any(c.isspace() for c in token):
            raise RuntimeError("Modal access unavailable in this launcher; hold before reservation")
        env["MODAL_PROXY_TOKEN"] = token
    elif route == "N":
        _deepseek_endpoint()
        token = os.environ.get("MODAL_PROXY_TOKEN", "")
        if not token or any(c.isspace() for c in token):
            raise RuntimeError("Modal access unavailable in this launcher; hold before reservation")
        env["MODAL_PROXY_TOKEN"] = token
    return env


def _binary(name):
    exe = shutil.which(name)
    if not exe or not Path(exe).is_absolute():
        raise RuntimeError(f"missing absolute {name} executable")
    try:
        version = subprocess.check_output(
            [exe, "--version"], stdin=subprocess.DEVNULL, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"cannot verify {name} version") from error
    if version.strip() != VERSIONS[name]:
        raise RuntimeError(f"unexpected {name} version, hold for host verification")
    return exe


# run_cli uses stdin for its own gate. After activation pass the verified
# prompt on an open descriptor. Keep the provider binding out of tool shells.
_PACKET = """import hashlib, os, sys, time
path, digest, deadline, *command = sys.argv[1:]
with open(path, 'rb') as packet:
    if hashlib.file_digest(packet, 'sha256').hexdigest() != digest:
        sys.exit('author packet changed')
    packet.seek(0)
    key = ""
    if key:
        read_end, write_end = os.pipe()
        payload = key.encode()
        if (len(payload) > os.fpathconf(write_end, "PC_PIPE_BUF")
                or os.write(write_end, payload) != len(payload)):
            sys.exit("invalid Meta author binding")
        os.close(write_end)
        os.dup2(read_end, 0)
        os.close(read_end)
        prompt_fd = os.dup(packet.fileno())
        os.set_inheritable(prompt_fd, True)
        command[command.index("--prompt-file") + 1] = f"/dev/fd/{prompt_fd}"
        command.append("--api-key-stdin")
    else:
        os.dup2(packet.fileno(), 0)
if deadline and time.time() >= float(deadline):
    sys.exit('Meta spending cutoff reached')
os.execv(command[0], command)
"""


def author_command(route: str, *, now: datetime,
                   prompt_file: Path | None = None) -> tuple[str, ...]:
    """Build fresh author argv, reading stdin or a pinned host packet for run_cli."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("expected an aware dispatch timestamp")
    if route in ("X", "N", "S"):
        codex = _binary("codex")
        if route == "X":
            model = ("--model", "zai-org/GLM-5.4",
                     "-c", 'model_provider="modal"',
                     "-c", 'model_providers.modal.name="Modal"',
                     "-c", f'model_providers.modal.base_url="{_modal_endpoint()}"',
                     "-c", 'model_providers.modal.wire_api="responses"',
                     "-c", 'model_providers.modal.env_key="MODAL_PROXY_TOKEN"',
                     "-c", 'shell_environment_policy.exclude=["MODAL_PROXY_TOKEN"]')
        elif route == "N":
            model = ("--model", "deepseek-ai/DeepSeek-V4.1-Flash-1214",
                     "-c", 'model_provider="modal-deepseek"',
                     "-c", 'model_providers.modal-deepseek.name="Modal DeepSeek"',
                     "-c", f'model_providers.modal-deepseek.base_url="{_deepseek_endpoint()}"',
                     "-c", 'model_providers.modal-deepseek.wire_api="responses"',
                     "-c", 'model_providers.modal-deepseek.env_key="MODAL_PROXY_TOKEN"',
                     "-c", 'shell_environment_policy.exclude=["MODAL_PROXY_TOKEN"]')
        else:
            model = ("--model", "gpt-6.3-astra", "-c", 'model_reasoning_effort="high"')
        command = (codex, "--ask-for-approval", "never", "exec",
                   "--ignore-user-config", *model,
                   "--sandbox", "workspace-write", "--json", "-")
    else:
        raise ValueError("unsupported ordinary author route")
    if prompt_file is None:
        return command
    path = Path(prompt_file)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError("expected an absolute regular host packet file")
    packet = path.read_bytes()
    if not packet.strip():
        raise ValueError("empty author packet")
    deadline = ""
    return (sys.executable, "-I", "-c", _PACKET, str(path),
            sha256(packet).hexdigest(), deadline, *command)


def commit_reply(workspace: Path, *, paths: tuple[str, ...], task: str) -> str:
    """After exit, commit the author's exact allowed files in its private clone.

    The caller still verifies the resulting history and runs the trusted proof.
    """
    from otto.dispatch_workspace import WorkspaceError, _git

    root = Path(workspace)
    if root.resolve() != root or (root / ".git").is_symlink() or not (root / ".git").is_dir():
        raise WorkspaceError("expected an isolated author clone")
    if not isinstance(paths, tuple) or not paths or any(
            not isinstance(p, str) or any(c in {"", ".", "..", ".git"} for c in p.split("/"))
            for p in paths):
        raise WorkspaceError("expected exact repository-relative files")

    # Reuse the workspace adapter's hook suppression and clean Git environment.
    def git(*args):
        return _git(root, "-c", "core.fsmonitor=false", "--literal-pathspecs", *args)

    head = git("rev-parse", "--verify", "HEAD")
    if any(entry.startswith("S ") or entry[:1].islower()
           for entry in git("ls-files", "-v", "-z").split("\0")):
        raise WorkspaceError("index hides potential work")
    changes = git("status", "--porcelain=v1", "--no-renames", "-z",
                  "--untracked-files=all", "--ignore-submodules=none")
    if not changes:
        return head
    pending = []
    for row in changes.removesuffix("\0").split("\0"):
        name = row[3:]
        if name not in paths or (root / name).is_symlink() or (root / name).is_dir():
            raise WorkspaceError("unexpected author change outside the permitted files")
        if row[1] != " ":
            pending.append(name)
    if pending:
        git("add", "-A", "--", *pending)
    staged = git("diff", "--cached", "--no-renames", "--name-only", "-z")
    if not staged or not set(staged.removesuffix("\0").split("\0")).issubset(paths):
        raise WorkspaceError("unexpected staged author changes")
    git("-c", "user.name=Otto", "-c", "user.email=dispatch@example.invalid",
        "commit", "--no-gpg-sign", "-m", f"Record author work for {task}")
    return git("rev-parse", "--verify", "HEAD")
