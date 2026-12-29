"""One GitHub repository's branch and pull request heads, mirrored by git.

Where a host's ``gh`` refuses GraphQL, every pushed branch costs a REST commit
read and a comparison, and every pull request's file list a read of its own;
through a broker each one is a slow round trip. One incremental, blobless fetch
answers all of them locally and spends no API quota. Only a host that can fetch
the repository is answered this way; otherwise :meth:`GitMirror.sync` is
``False`` and the caller keeps reading REST.

Waiting for a mirror's lock and every git command run against a monotonic
deadline, so a held lock or a hung git costs a bounded wait and then REST.

Mirrors live under ``${XDG_CACHE_HOME:-~/.cache}/otto/git-mirror``;
``OTTO_GIT_MIRROR=0`` turns them off.
"""
from __future__ import annotations

from datetime import datetime
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

#: Branch heads, and every pull request's head, which outlives its deleted branch.
REFSPECS = ("+refs/heads/*:refs/heads/*", "+refs/pull/*/head:refs/pull/*")
#: Seconds one sync may spend altogether, waiting for the mirror's lock and then
#: fetching; a large repository's first fetch is the slowest.
SYNC_BUDGET = 180.0
#: Seconds one batch of local reads may spend; a blobless mirror may fetch a missing object.
READ_BUDGET = 60.0


class MirrorError(RuntimeError):
    """The mirror cannot answer; read the API instead."""


def enabled() -> bool:
    return os.environ.get("OTTO_GIT_MIRROR", "1") != "0"


def read_deadline() -> float:
    """The :func:`time.monotonic` instant a batch of local reads started now must end by."""
    return time.monotonic() + READ_BUDGET


def lock_before(handle, deadline: float) -> bool:
    """Take an exclusive ``flock`` on ``handle`` by the :func:`time.monotonic` instant
    ``deadline``; ``False`` when it is still held elsewhere then."""
    pause = 0.01
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(pause, remaining))
            pause = min(pause * 2, 0.5)


def _root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "otto" / "git-mirror"


class GitMirror:
    """A bare, blobless mirror of ``owner/name``, fetched at most once per instance.

    Every method but :meth:`sync` raises :class:`MirrorError` when the mirror
    lacks what was asked for, or cannot answer by ``deadline`` (:func:`read_deadline`
    when none is given).
    """

    def __init__(self, repository: str, *, remote: str | None = None,
                 budget: float = SYNC_BUDGET):
        self.remote = remote or f"https://github.com/{repository}.git"
        self.path = _root() / f"{repository.casefold()}.git"
        self.budget = budget
        self._lock = threading.Lock()
        self._synced: bool | None = None

    def sync(self) -> bool:
        """Fetch the heads; ``False`` when git cannot reach the repository, or waiting
        for its lock and fetching do not finish within the budget."""
        deadline = time.monotonic() + self.budget
        if not self._lock.acquire(timeout=self.budget):
            return False
        try:
            if self._synced is None:
                try:
                    self._fetch(deadline)
                    self._synced = True
                except (MirrorError, OSError):
                    self._synced = False
            return self._synced
        finally:
            self._lock.release()

    def _fetch(self, deadline: float) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix(".lock"), "w", encoding="utf-8") as handle:
            if not lock_before(handle, deadline):
                raise MirrorError("another process still holds the mirror")
            self._git(deadline, "init", "--quiet", "--bare")
            self._git(deadline, "config", "remote.origin.url", self.remote)
            # A connection that moves nothing is given up, so REST can answer instead.
            self._git(deadline, "-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=30",
                      "fetch", "--quiet", "--prune", "--no-tags", "--no-write-fetch-head",
                      "--filter=blob:none", "origin", *REFSPECS)

    def _git(self, deadline: float, *args: str) -> str:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise MirrorError("no time left for git")
        try:
            argv = ["git", f"--git-dir={self.path}", *args]
            env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
            if sys.platform == "linux" and "fetch" in args:
                # The network operation may leave a transport, upload-pack or
                # indexer alive after git exits. Do not daemonize maintenance.
                from .executor_process import run_process
                argv[2:2] = ["-c", "maintenance.auto=false", "-c", "gc.auto=0"]
                fetch = run_process(argv, cwd=os.getcwd(), env=env, stdin=b"",
                                    timeout=remaining, grace_seconds=0.15)
                if (fetch.returncode != 0 or fetch.timed_out or fetch.overflow
                        or not fetch.cleanup_complete):
                    raise MirrorError("fetch or descendant cleanup incomplete")
                return fetch.stdout.decode("utf-8", errors="replace")
            result = subprocess.run(argv, capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=remaining, check=False, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise MirrorError("git could not complete") from exc
        if result.returncode:
            raise MirrorError(f"git failed (exit {result.returncode})")
        return result.stdout

    def branches(self, since: datetime, deadline: float | None = None
                 ) -> list[tuple[str, str, str]]:
        """``(branch, head sha, commit date)`` of each head committed since ``since``."""
        listed = self._git(deadline or read_deadline(), "for-each-ref", "refs/heads", "--format="
                           "%(refname:lstrip=2)%00%(objectname)%00%(committerdate:iso-strict)")
        return [(branch, sha, at) for branch, sha, at in
                (line.split("\0") for line in listed.splitlines())
                if datetime.fromisoformat(at) >= since]

    def pull_head_dates(self, deadline: float | None = None) -> dict[str, str]:
        """``{head sha: commit date}`` of every ``refs/pull/<N>/head``."""
        listed = self._git(deadline or read_deadline(), "for-each-ref", "refs/pull",
                           "--format=%(objectname)%00%(committerdate:iso-strict)")
        return dict(line.split("\0") for line in listed.splitlines())

    def compare(self, base: str, head: str, files: bool, deadline: float | None = None) -> dict:
        """``{'ahead_by', 'files', 'truncated'}`` of commit ``head`` against branch
        ``base``, as REST compares them; files are listed only when asked and ``head``
        is ahead, and git lists every one."""
        deadline = deadline or read_deadline()
        base = f"refs/heads/{base}"
        ahead = int(self._git(deadline, "rev-list", "--count", f"{base}..{head}", "--"))
        return {"ahead_by": ahead, "truncated": False,
                "files": self._changed(base, head, deadline) if files and ahead else []}

    def pull_files(self, row: dict, deadline: float | None = None) -> list[dict]:
        """The changed files of a REST pull request ``row``, as its files listing names them."""
        # GitHub diffs against the base commit the row names, not the base branch's tip.
        return self._changed(row["base"]["sha"], row["head"]["sha"], deadline or read_deadline())

    def _changed(self, base: str, head: str, deadline: float) -> list[dict]:
        # Without rename detection a rename lists both paths, and no blob is needed.
        listed = self._git(deadline, "diff", "--no-renames", "--name-only", "-z",
                           f"{base}...{head}", "--")
        return [{"filename": path} for path in listed.split("\0") if path]
