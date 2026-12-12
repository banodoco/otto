"""Local Git adapter for supervised dispatch.

The caller supplies a current local source and a private destination, owns
writer exclusion, and chooses trusted proof commands. Clones isolate files,
not processes. No network refresh, publication or implicit worker cleanup.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import math
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


class WorkspaceError(ValueError):
    """Stop the attempt and retain the author's clone for reconciliation."""


class DestinationMoved(WorkspaceError):
    """The destination changed before or after a successful proof command."""


def _environment(extra=None):
    # A parent running in a Git hook can otherwise redirect another clone's
    # index and object store. Keep the controller's Python source out of proof.
    env = {"PATH": os.environ.get("PATH", os.defpath)}
    env.update({k: v for k, v in (extra or {}).items()
                if not k.startswith("GIT_") and k != "PYTHONPATH"})
    env.update(PYTHONNOUSERSITE="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="file")
    return env


def _git(root, *args):
    try:
        result = subprocess.run(["git", "-c", f"core.hooksPath={os.devnull}", *args],
                                cwd=root, env=_environment(), capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=60, check=True)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise WorkspaceError(f"Git {args[0]} failed") from exc
    return os.fsdecode(result.stdout).removesuffix("\n")


def _current(source, base_branch, base_sha, task_branch):
    if _git(source, "rev-parse", "--verify", f"refs/heads/{base_branch}") != base_sha:
        raise DestinationMoved("source base moved or does not match the pinned commit")
    if _git(source, "for-each-ref", "--format=%(refname)",
            f"refs/heads/{task_branch}", f"refs/remotes/origin/{task_branch}"):
        raise WorkspaceError("task branch already exists in the source")


def _clone(source, path, branch):
    # Avoid hardlinks, alternates, user templates and a writable origin.
    _git(path, "clone", "--no-local", "--no-checkout", "--no-tags", "--template=",
         "--single-branch", "--branch", branch, "--", str(source), ".")
    _git(path, "remote", "remove", "origin")


def _clean(path, *, include_ignored=False):
    # status can miss edits to assume-unchanged or skip-worktree entries.
    if any(entry.startswith("S ") or entry[:1].islower()
           for entry in _git(path, "ls-files", "-v", "-z").split("\0")):
        raise WorkspaceError("index hides potential work")
    if _git(path, "status", "--porcelain", "-z", "--untracked-files=all",
            "--ignore-submodules=none", *(["--ignored"] if include_ignored else [])):
        raise WorkspaceError("checkout contains uncommitted files")


@dataclass(frozen=True)
class Workspace:
    source: Path
    path: Path
    base_branch: str
    base_sha: str
    task_branch: str
    _identity: tuple[int, int]

    def _head(self):
        try:
            stat = self.path.lstat()
        except OSError as exc:
            raise WorkspaceError("workspace is unavailable") from exc
        if ((stat.st_dev, stat.st_ino) != self._identity or self.path.resolve() != self.path
                or not (self.path / ".git").is_dir() or (self.path / ".git").is_symlink()):
            raise WorkspaceError("workspace was replaced")
        if _git(self.path, "symbolic-ref", "HEAD") != f"refs/heads/{self.task_branch}":
            raise WorkspaceError("worker switched branches")
        return _git(self.path, "rev-parse", "--verify", "HEAD")

    def check_start(self) -> None:
        """Recheck the prepared clone and the authority immediately before launch."""
        if self._head() != self.base_sha:
            raise WorkspaceError("unexpected initial head")
        _clean(self.path, include_ignored=True)
        _current(self.source, self.base_branch, self.base_sha, self.task_branch)

    def verify(self, allowed_paths: tuple[str, ...]) -> str:
        """Return the exact worker commit after checking the whole outgoing history."""
        head = self._verify_delta(allowed_paths)
        _current(self.source, self.base_branch, self.base_sha, self.task_branch)
        return head

    def _verify_delta(self, allowed_paths):
        if (not allowed_paths or isinstance(allowed_paths, str)
                or any(not isinstance(p, str) or "\0" in p or
                       any(c in {"", ".", "..", ".git"} for c in p.split("/"))
                       for p in allowed_paths)):
            raise WorkspaceError("expected repository-relative allowed paths")
        head = self._head()
        if head == self.base_sha:
            raise WorkspaceError("worker made no commit")
        _clean(self.path)
        _git(self.path, "merge-base", "--is-ancestor", self.base_sha, head)
        # Reverts and the source of a rename count. Include merge resolutions.
        changed = _git(self.path, "log", "--format=", "--name-only", "-z",
                       "--no-renames", "--diff-merges=first-parent", f"{self.base_sha}..{head}")
        if not changed:
            raise WorkspaceError("empty worker change")
        for name in changed.removesuffix("\0").split("\0"):
            if not any(name == p or name.startswith(p + "/") for p in allowed_paths):
                raise WorkspaceError("worker changed a path outside the allowed scope")
        return head

    def destination(self):
        return _git(self.source, "rev-parse", "--verify", f"refs/heads/{self.base_branch}")

    def check_refresh(self, worker, target, paths):
        if self._verify_delta(paths) != worker:
            raise WorkspaceError("worker head moved during refresh")
        _current(self.source, self.base_branch, target, self.task_branch)

    def combine(self, worker, target, paths, destination):
        """Construct one private candidate without moving either input branch."""
        self.check_refresh(worker, target, paths)
        if target == self.base_sha:
            raise WorkspaceError("refresh requires a new destination")
        candidate = prepare_workspace(self.source, destination, base_branch=self.base_branch,
                                      base_sha=target, task_branch=self.task_branch)
        root = candidate.path
        _git(root, "fetch", "--no-tags", "--no-write-fetch-head", "--", str(self.path),
             f"refs/heads/{self.task_branch}")
        if _git(root, "merge-base", "--all", target, worker) != self.base_sha:
            raise WorkspaceError("rewritten destination or unexpected shared history")
        tree = _git(root, "merge-tree", "--write-tree", target, worker)
        diff = ("diff", "--raw", "--no-abbrev", "--no-renames", "-z")
        delta = _git(root, *diff, self.base_sha, worker)
        if not delta or delta != _git(root, *diff, target, tree):
            raise WorkspaceError("refresh changes the worker delta")
        head = _git(root, "-c", "user.name=Otto", "-c", "user.email=dispatch@example.invalid",
                    "commit-tree", tree, "-p", target, "-p", worker, "-m", "Combine authorized work")
        self.check_refresh(worker, target, paths)
        # Compare-and-swap only the fresh clone's private task ref.
        _git(root, "checkout", "--detach", head)
        _git(root, "update-ref", f"refs/heads/{self.task_branch}", head, target)
        _git(root, "checkout", self.task_branch)
        if candidate.verify(paths) != head:
            raise WorkspaceError("combined head changed")
        return candidate, head

    def prove(self, head_sha: str, allowed_paths: tuple[str, ...], argv: tuple[str, ...],
              *, timeout: float = 300, env: Mapping[str, str] | None = None) -> None:
        """Run trusted argv with PATH and explicit env at the detached commit."""
        if (not argv or isinstance(argv, str) or any(not isinstance(a, str) for a in argv)
                or not math.isfinite(timeout) or timeout <= 0):
            raise WorkspaceError("expected proof arguments and a positive timeout")
        if self.verify(allowed_paths) != head_sha:
            raise WorkspaceError("worker head moved before proof")
        with TemporaryDirectory(dir=self.path.parent, prefix="proof-") as directory:
            proof = Path(directory)
            _clone(self.path, proof, self.task_branch)
            _git(proof, "checkout", "--detach", head_sha)
            _clean(proof, include_ignored=True)
            try:
                result = subprocess.run(argv, cwd=proof, env=_environment(env), timeout=timeout,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                raise WorkspaceError("proof failed to run or timed out") from exc
            if result.returncode:
                raise WorkspaceError(f"proof failed with exit {result.returncode}")
            _clean(proof)
            if _git(proof, "rev-parse", "--verify", "HEAD") != head_sha:
                raise WorkspaceError("proof checkout moved")
        if self.verify(allowed_paths) != head_sha:
            raise WorkspaceError("worker head moved during proof")

    def cleanup(self, expected_head: str) -> None:
        """After all writers stop, remove only a clean clone with saved branch tips."""
        if self._head() != expected_head:
            raise WorkspaceError("worker head moved before cleanup")
        _clean(self.path, include_ignored=True)
        refs = _git(self.path, "for-each-ref", "--format=%(refname) %(objectname)")
        expected = {f"refs/heads/{self.task_branch} {expected_head}",
                    f"refs/heads/{self.base_branch} {self.base_sha}"}
        if set(refs.splitlines()) != expected:
            raise WorkspaceError("unexpected workspace refs")
        if _git(self.path, "rev-list", "--max-count=1", "--reflog", "--not", "--all"):
            raise WorkspaceError("unpreserved history in the workspace reflog")
        if expected_head != self.base_sha:
            saved = _git(self.source, "rev-parse", "--verify", f"refs/heads/{self.task_branch}")
            if saved != expected_head:
                raise WorkspaceError("source does not preserve the worker head")
        elif _git(self.source, "rev-parse", "--verify", f"refs/heads/{self.base_branch}") != self.base_sha:
            raise WorkspaceError("source base moved before cleanup")
        shutil.rmtree(self.path)


def check_source(source: Path, parent: Path, *, base_branch: str,
                 base_sha: str, task_branch: str) -> None:
    """Preflight before claiming. Repeat when actually creating the checkout."""
    for branch in (base_branch, task_branch):
        if not branch or branch.startswith("-") or branch == "HEAD":
            raise WorkspaceError("invalid branch name")
        _git(source, "check-ref-format", f"refs/heads/{branch}")
    if parent.resolve().is_relative_to(source.resolve()):
        raise WorkspaceError("destination must be outside source")
    _current(source, base_branch, base_sha, task_branch)


def prepare_workspace(source: Path, destination: Path, *, base_branch: str,
                      base_sha: str, task_branch: str) -> Workspace:
    """Create a fresh task branch. Never reuse or reset an existing destination."""
    source = source.resolve()
    check_source(source, destination, base_branch=base_branch, base_sha=base_sha,
                 task_branch=task_branch)
    try:
        destination.mkdir(mode=0o700)
    except OSError as exc:
        raise WorkspaceError("destination must be a new private directory") from exc
    path = destination.resolve()
    stat = path.stat()
    workspace = Workspace(source, path, base_branch, base_sha, task_branch,
                          (stat.st_dev, stat.st_ino))
    _clone(source, path, base_branch)
    _git(path, "checkout", "--no-track", "-b", task_branch, base_sha)
    workspace.check_start()
    return workspace
