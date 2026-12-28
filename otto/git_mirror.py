"""One GitHub repository's branch and pull request heads, mirrored by git.

Where a host's ``gh`` refuses GraphQL, every pushed branch costs a REST commit
read and a comparison, and every pull request's file list a read of its own;
through a broker each one is a slow round trip. One incremental, blobless fetch
answers all of them locally and spends no API quota. Only a host that can fetch
the repository is answered this way; otherwise :meth:`GitMirror.sync` is
``False`` and the caller keeps reading REST.

Mirrors live under ``${XDG_CACHE_HOME:-~/.cache}/otto/git-mirror``;
``OTTO_GIT_MIRROR=0`` turns them off.
"""
from __future__ import annotations

from datetime import datetime
import fcntl
import os
from pathlib import Path
import subprocess
import threading

#: Branch heads, and every pull request's head, which outlives its deleted branch.
REFSPECS = ("+refs/heads/*:refs/heads/*", "+refs/pull/*/head:refs/pull/*")
#: Seconds one git command may take; a large repository's first fetch is the slowest.
TIMEOUT = 180


class MirrorError(RuntimeError):
    """The mirror cannot answer; read the API instead."""


def enabled() -> bool:
    return os.environ.get("OTTO_GIT_MIRROR", "1") != "0"


def _root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "otto" / "git-mirror"


class GitMirror:
    """A bare, blobless mirror of ``owner/name``, fetched at most once per instance.

    Every method but :meth:`sync` raises :class:`MirrorError` when the mirror
    lacks what was asked for.
    """

    def __init__(self, repository: str, *, remote: str | None = None):
        self.remote = remote or f"https://github.com/{repository}.git"
        self.path = _root() / f"{repository.casefold()}.git"
        self._lock = threading.Lock()
        self._synced: bool | None = None

    def sync(self) -> bool:
        """Fetch the heads; ``False`` when git cannot reach the repository."""
        with self._lock:
            if self._synced is None:
                try:
                    self._fetch()
                    self._synced = True
                except (MirrorError, OSError):
                    self._synced = False
            return self._synced

    def _fetch(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix(".lock"), "w", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self._git("init", "--quiet", "--bare")
            self._git("config", "remote.origin.url", self.remote)
            # A connection that moves nothing is given up, so REST can answer instead.
            self._git("-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=30",
                      "fetch", "--quiet", "--prune", "--no-tags", "--no-write-fetch-head",
                      "--filter=blob:none", "origin", *REFSPECS)

    def _git(self, *args: str) -> str:
        try:
            result = subprocess.run(
                ["git", f"--git-dir={self.path}", *args], capture_output=True, encoding="utf-8",
                errors="replace", timeout=TIMEOUT, check=False,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise MirrorError("git could not complete") from exc
        if result.returncode:
            raise MirrorError(f"git failed (exit {result.returncode})")
        return result.stdout

    def branches(self, since: datetime) -> list[tuple[str, str, str]]:
        """``(branch, head sha, commit date)`` of each head committed since ``since``."""
        listed = self._git("for-each-ref", "refs/heads", "--format="
                           "%(refname:lstrip=2)%00%(objectname)%00%(committerdate:iso-strict)")
        return [(branch, sha, at) for branch, sha, at in
                (line.split("\0") for line in listed.splitlines())
                if datetime.fromisoformat(at) >= since]

    def compare(self, base: str, head: str, files: bool) -> dict:
        """``{'ahead_by', 'files'}`` of commit ``head`` against branch ``base``, as REST
        compares them; files are listed only when asked and ``head`` is ahead."""
        base = f"refs/heads/{base}"
        ahead = int(self._git("rev-list", "--count", f"{base}..{head}", "--"))
        return {"ahead_by": ahead, "files": self._changed(base, head) if files and ahead else []}

    def pull_files(self, row: dict) -> list[dict]:
        """The changed files of a REST pull request ``row``, as its files listing names them."""
        # GitHub diffs against the base commit the row names, not the base branch's tip.
        return self._changed(row["base"]["sha"], row["head"]["sha"])

    def _changed(self, base: str, head: str) -> list[dict]:
        # Without rename detection a rename lists both paths, and no blob is needed.
        listed = self._git("diff", "--no-renames", "--name-only", "-z", f"{base}...{head}", "--")
        return [{"filename": path} for path in listed.split("\0") if path]
