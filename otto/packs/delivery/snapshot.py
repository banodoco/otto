"""Multi-repo workspace snapshot lockfile.

Standard-library only.  Captures the immutable HEAD commit SHA of every repo in
a multi-repo workspace, serialises the result as ``snapshot.json`` canonically
and deterministically, detects drift between a saved snapshot and the live
workspace, and builds the SHA-verified ``git checkout`` sequence that reproduces
the snapshot.

Exit-code contract
------------------
``ENV_EXIT_CODE`` is reserved for environment / setup failures -- a repo that is
absent, unreadable or is not a Git repository.  It is deliberately distinct from
test-failure exit codes and MUST NOT be used to signal an assertion failure.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Mapping

__all__ = [
    "ENV_EXIT_CODE",
    "SNAPSHOT_VERSION",
    "SHA_RE",
    "SnapshotError",
    "InvalidShaError",
    "SnapshotEnvironmentError",
    "validate_sha",
    "resolve_head_sha",
    "capture_workspace",
    "dumps",
    "loads",
    "write_snapshot",
    "read_snapshot",
    "detect_drift",
    "checkout_plan",
    "checkout_commands",
]

# Environment / setup failure exit code.  Never returned for an assertion.
ENV_EXIT_CODE = 3

# On-disk schema version for ``snapshot.json``.
SNAPSHOT_VERSION = 1

# A commit SHA is exactly 40 lowercase hexadecimal characters.
SHA_RE = re.compile(r"[0-9a-f]{40}")


class SnapshotError(Exception):
    """Base class for snapshot failures."""


class InvalidShaError(SnapshotError, ValueError):
    """Raised when a value is not a 40-character lowercase hex commit SHA."""


class SnapshotEnvironmentError(SnapshotError, RuntimeError):
    """Environment / setup failure; carries :data:`ENV_EXIT_CODE`."""

    exit_code = ENV_EXIT_CODE


def validate_sha(sha: object) -> str:
    """Return ``sha`` unchanged, or raise :class:`InvalidShaError`.

    A valid SHA is a ``str`` of exactly 40 lowercase hexadecimal characters.
    """
    if not isinstance(sha, str) or SHA_RE.fullmatch(sha) is None:
        raise InvalidShaError(f"not a 40-character lowercase hex SHA: {sha!r}")
    return sha


def _git(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=path, text=True, capture_output=True, check=False
    )


def resolve_head_sha(repo: str | Path) -> str:
    """Resolve the immutable HEAD commit SHA of a git repository.

    Raises :class:`SnapshotEnvironmentError` if the path is not a readable Git
    repository (environment / setup failure).
    """
    path = Path(repo)
    if not path.is_dir():
        raise SnapshotEnvironmentError(f"cannot resolve HEAD in {path}: no such directory")
    result = _git(path, "rev-parse", "HEAD")
    if result.returncode != 0:
        detail = result.stderr.strip() or "not a git repository"
        raise SnapshotEnvironmentError(f"cannot resolve HEAD in {path}: {detail}")
    return validate_sha(result.stdout.strip())


def capture_workspace(workspace: Mapping[str, str | Path]) -> dict:
    """Capture a ``{name: path}`` workspace into a snapshot document.

    Repos are recorded in sorted-name order so the structure is stable
    regardless of mapping order.
    """
    repos: dict[str, dict[str, str]] = {}
    for name in sorted(workspace):
        path = Path(workspace[name])
        repos[name] = {"path": str(path), "sha": resolve_head_sha(path)}
    return {"version": SNAPSHOT_VERSION, "repos": repos}


def dumps(snapshot: Mapping) -> str:
    """Serialise a snapshot canonically: sorted keys, stable separators."""
    return json.dumps(snapshot, sort_keys=True, indent=2, ensure_ascii=True) + "\n"


def loads(text: str) -> dict:
    """Parse a snapshot document written by :func:`dumps`."""
    return json.loads(text)


def write_snapshot(path: str | Path, snapshot: Mapping) -> None:
    """Write ``snapshot`` to ``path`` as canonical JSON."""
    Path(path).write_text(dumps(snapshot), encoding="utf-8")


def read_snapshot(path: str | Path) -> dict:
    """Read a canonical snapshot document from ``path``."""
    return loads(Path(path).read_text(encoding="utf-8"))


def _head_or_none(path: Path | None) -> str | None:
    if path is None or not path.is_dir():
        return None
    result = _git(path, "rev-parse", "HEAD")
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _is_dirty(path: Path) -> bool:
    result = _git(path, "status", "--porcelain")
    return result.returncode == 0 and bool(result.stdout.strip())


def detect_drift(snapshot: Mapping, workspace: Mapping[str, str | Path]) -> dict:
    """Compare a saved snapshot against the live workspace.

    ``workspace`` maps repo name to the live path (defaulting to the path saved
    in the snapshot).  Returns sorted lists of repos that:

    * ``moved`` -- present but whose HEAD differs from the snapshot;
    * ``missing`` -- absent from the workspace or not a Git repository;
    * ``dirty`` -- present but with uncommitted working-tree changes.
    """
    repos = snapshot.get("repos", {})
    moved: list[str] = []
    missing: list[str] = []
    dirty: list[str] = []
    for name in sorted(repos):
        entry = repos[name]
        raw = workspace.get(name, entry.get("path"))
        path = Path(raw) if raw is not None else None
        live = _head_or_none(path)
        if live is None:
            missing.append(name)
            continue
        if live != entry.get("sha"):
            moved.append(name)
        if _is_dirty(path):
            dirty.append(name)
    return {
        "moved": moved,
        "missing": missing,
        "dirty": dirty,
        "clean": not (moved or missing or dirty),
    }


def checkout_plan(snapshot: Mapping) -> list[dict]:
    """Build the SHA-verified checkout plan reproducing ``snapshot``.

    Emits one step per repo in sorted-name order.  Every SHA is validated;
    an invalid SHA raises :class:`InvalidShaError` rather than emitting a
    command that would check out an unintended revision.
    """
    repos = snapshot.get("repos", {})
    plan: list[dict] = []
    for name in sorted(repos):
        entry = repos[name]
        sha = validate_sha(entry.get("sha"))
        plan.append(
            {"name": name, "path": entry.get("path"), "command": ["git", "checkout", sha]}
        )
    return plan


def checkout_commands(snapshot: Mapping) -> list[list[str]]:
    """Return the exact ``git checkout <sha>`` command sequence for ``snapshot``."""
    return [step["command"] for step in checkout_plan(snapshot)]
