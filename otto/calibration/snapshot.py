"""Frozen inputs: history-free trees, deterministic digests and runnable patches.

Standard library only, and strictly offline: every function here either reads a
local repository, writes a local tree, or hashes one.  Nothing fetches.

Why export rather than check out
--------------------------------
A calibration run must be reproducible from a commit *and* from a run's own
artifacts.  So inputs are exported with ``git archive`` into a tree with no
``.git`` directory and no history (an agent cannot mine a future commit out of
it), file modes are normalised afterwards so a digest never depends on the umask
of the machine that produced it, and symlinks are refused outright -- a symlink
is a path out of the sandbox and a way to smuggle a digest mismatch past a
reviewer who only reads file contents.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path, PurePosixPath
from typing import Mapping

__all__ = [
    "apply_patch",
    "changed_files",
    "files_map",
    "freeze_patch",
    "make_reference_patch",
    "materialize_verified",
    "overlay_commit_paths",
    "tree_digest",
    "unpack_commit",
]

_SHA_RE = re.compile(r"[0-9a-f]{4,64}")

#: Modes every exported tree is normalised to, so digests are umask independent.
_FILE_MODE = 0o644
_EXEC_MODE = 0o755
_DIR_MODE = 0o755

_PATCH_HEADER_PREFIXES = (
    b"diff --git ",
    b"--- ",
    b"+++ ",
    b"rename from ",
    b"rename to ",
)


def _git_env() -> dict[str, str]:
    """A hermetic git environment: no user config, no system config, no pager."""
    env = dict(os.environ)
    env.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_PAGER": "cat",
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
        }
    )
    env.pop("GIT_INDEX_FILE", None)
    return env


def _git(argv: list[str], *, cwd: Path, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    if not Path(cwd).is_dir():
        raise ValueError(f"git {' '.join(argv)} needs an existing directory, not {cwd}")
    result = subprocess.run(["git", *argv], cwd=str(cwd), env=_git_env(), capture_output=True)
    if check and result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ValueError(f"git {' '.join(argv)} failed in {cwd}: {detail}")
    return result


def _validate_sha(sha: str) -> str:
    if not isinstance(sha, str) or not _SHA_RE.fullmatch(sha):
        raise ValueError(f"Refusing to resolve suspicious commit id {sha!r}")
    return sha


# --------------------------------------------------------------------------- #
# Digests
# --------------------------------------------------------------------------- #


def _walk_entries(root: Path) -> list[tuple[str, Path, str]]:
    """Sorted ``(relative posix path, path, kind)`` triples, rejecting links."""
    entries: list[tuple[str, Path, str]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in dirnames:
            path = base / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                raise ValueError(f"Symlinks are not permitted in a snapshot tree: {rel}")
            entries.append((rel, path, "dir"))
        for name in filenames:
            path = base / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                raise ValueError(f"Symlinks are not permitted in a snapshot tree: {rel}")
            if not path.is_file():
                raise ValueError(f"Unsupported snapshot entry {rel}")
            entries.append((rel, path, "file"))
    entries.sort(key=lambda item: item[0])
    return entries


def _check_root(root: Path) -> Path:
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Expected a real directory at {root}")
    return root


def tree_digest(root: Path) -> str:
    """Deterministic SHA-256 over relative paths, kinds, modes and contents.

    Independent of walk order, of the machine's umask (see :func:`unpack_commit`)
    and of timestamps.  Raises ``ValueError`` for a missing directory, a symlink
    or any special file: an unverifiable tree must not hash to a plausible value.
    """
    root = _check_root(root)
    digest = hashlib.sha256()
    for rel, path, kind in _walk_entries(root):
        mode = os.stat(path, follow_symlinks=False).st_mode
        if kind == "dir":
            label, value = "dir", ""
        else:
            label = "exe" if mode & 0o111 else "file"
            with path.open("rb") as stream:
                value = hashlib.file_digest(stream, "sha256").hexdigest()
        line = json.dumps([rel, label, f"{mode:o}", value], separators=(",", ":"))
        digest.update((line + "\n").encode("utf-8"))
    return digest.hexdigest()


def files_map(root: Path) -> dict[str, tuple[str, int]]:
    """Map every regular file to ``(sha256 hex, permission bits)``.

    Directories are not tracked; symlinks and special files raise ``ValueError``.
    """
    root = _check_root(root)
    result: dict[str, tuple[str, int]] = {}
    for rel, path, kind in _walk_entries(root):
        if kind != "file":
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        result[rel] = (digest, os.stat(path, follow_symlinks=False).st_mode & 0o7777)
    return result


def changed_files(original: Mapping[str, tuple[str, int]], current_root: Path) -> list[str]:
    """Relative paths added, removed, or changed (content or mode) since ``original``."""
    current = files_map(current_root)
    return sorted(
        rel for rel in set(original) | set(current) if original.get(rel) != current.get(rel)
    )


# --------------------------------------------------------------------------- #
# Exporting frozen trees
# --------------------------------------------------------------------------- #


def _normalize_modes(root: Path) -> None:
    """Pin modes so a digest does not depend on the umask that produced the tree.

    Walks with :func:`_walk_entries`, so a symlink or special file raises
    ``ValueError`` here rather than being followed -- ``chmod`` through a link
    either escapes the tree or fails with a confusing errno.
    """
    for _rel, path, kind in _walk_entries(root):
        if kind == "dir":
            path.chmod(_DIR_MODE)
            continue
        mode = os.stat(path, follow_symlinks=False).st_mode
        path.chmod(_EXEC_MODE if mode & 0o111 else _FILE_MODE)
    root.chmod(_DIR_MODE)


def _prepare_dest(dest: Path) -> Path:
    dest = Path(dest)
    if os.path.lexists(dest):
        raise FileExistsError(f"Refusing to export over existing path {dest}")
    dest.mkdir(parents=True)
    return dest


def _extract_archive(data: bytes, dest: Path) -> None:
    """Extract a git tar stream, refusing links, devices and path escapes."""
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive.getmembers():
            rel = PurePosixPath(member.name)
            if rel.is_absolute() or ".." in rel.parts or str(rel) in (".", ""):
                raise ValueError(f"Archive entry escapes its destination: {member.name}")
            if member.issym() or member.islnk() or member.ischr() or member.isblk() or member.isfifo():
                raise ValueError(f"Unsupported archive entry (link or device): {member.name}")
            target = dest.joinpath(*rel.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise ValueError(f"Unsupported archive entry: {member.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError(f"Archive entry {member.name} has no content")
            with target.open("wb") as out:
                shutil.copyfileobj(stream, out)
            # The archive records the mode; the extraction umask must not decide it.
            target.chmod(_EXEC_MODE if member.mode & 0o111 else _FILE_MODE)


def _export_tree(repo: Path, sha: str, dest: Path) -> Path:
    """``git archive`` ``sha`` into a brand-new ``dest``."""
    dest = _prepare_dest(dest)
    data = _git(["archive", "--format=tar", _validate_sha(sha)], cwd=Path(repo)).stdout
    _extract_archive(data, dest)
    return dest


def _apply_patch_bytes(dest: Path, patch: Path) -> None:
    result = _git(
        ["apply", "--binary", "--whitespace=nowarn", "-p1", str(patch)], cwd=dest, check=False
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ValueError(f"Could not apply {patch} in {dest}: {detail}")


def unpack_commit(repo: Path, sha: str, dest: Path) -> str:
    """Export ``sha`` from ``repo`` into a new, history-free ``dest``.

    The result contains no ``.git`` directory, no links and normalised modes, and
    its :func:`tree_digest` is returned.  ``dest`` must not already exist.
    """
    dest = _export_tree(repo, sha, dest)
    _normalize_modes(dest)
    return tree_digest(dest)


def overlay_commit_paths(repo: Path, sha: str, dest: Path, paths: tuple[str, ...]) -> None:
    """Overwrite ``paths`` in an existing ``dest`` with their ``sha`` contents.

    Paths absent from ``sha`` are skipped, so overlaying a reference test file
    that the commit deleted is a no-op rather than an error.
    """
    dest = _check_root(dest)
    if not paths:
        return
    listed = _git(
        ["ls-tree", "-r", "--name-only", _validate_sha(sha), "--", *paths], cwd=Path(repo)
    ).stdout.decode("utf-8")
    present = tuple(line for line in listed.splitlines() if line)
    if not present:
        return
    data = _git(["archive", "--format=tar", sha, "--", *present], cwd=Path(repo)).stdout
    _extract_archive(data, dest)
    _normalize_modes(dest)


# --------------------------------------------------------------------------- #
# Patches
# --------------------------------------------------------------------------- #


def _common_parent(base: Path, source: Path) -> tuple[Path, str, str]:
    base, source = Path(base).resolve(), Path(source).resolve()
    if base == source:
        raise ValueError("base and source must be different directories")
    parent = Path(os.path.commonpath([str(base), str(source)]))
    base_rel = os.path.relpath(base, parent)
    source_rel = os.path.relpath(source, parent)
    for rel in (base_rel, source_rel):
        if rel == "." or rel.startswith(".."):
            raise ValueError(f"{base} and {source} must be distinct sibling directories")
    return parent, base_rel, source_rel


def _normalize_no_index_headers(diff: bytes, base_rel: str, source_rel: str) -> bytes:
    """Strip the compared directory names so the patch applies at a tree root."""
    replacements = tuple(
        (old.encode(), new.encode())
        for old, new in (
            (f"a/{base_rel}/", "a/"),
            (f"a/{source_rel}/", "a/"),
            (f"b/{base_rel}/", "b/"),
            (f"b/{source_rel}/", "b/"),
        )
    )
    lines = []
    for line in diff.splitlines(keepends=True):
        if line.startswith(_PATCH_HEADER_PREFIXES):
            for old, new in replacements:
                line = line.replace(old, new)
        lines.append(line)
    return b"".join(lines)


def freeze_patch(base: Path, source: Path, dest: Path) -> None:
    """Write the binary patch that turns ``base`` into ``source``.

    Headers are rewritten to ``a/``/``b/`` form so the patch applies to any tree
    root, and rename detection is off so the patch is a pure function of content.
    """
    parent, base_rel, source_rel = _common_parent(base, source)
    result = _git(
        [
            "diff",
            "--no-index",
            "--binary",
            "--no-renames",
            "--no-color",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            base_rel,
            source_rel,
        ],
        cwd=parent,
        check=False,
    )
    if result.returncode not in (0, 1):  # 1 == differences found
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ValueError(f"git diff --no-index failed for {base} -> {source}: {detail}")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(_normalize_no_index_headers(result.stdout, base_rel, source_rel))


def make_reference_patch(
    repo: Path,
    base_sha: str,
    reference_sha: str,
    paths: tuple[str, ...] | None,
    dest: Path,
) -> None:
    """Write the binary patch from ``base_sha`` to ``reference_sha``, optionally limited to ``paths``."""
    argv = [
        "diff",
        "--binary",
        "--no-renames",
        "--no-color",
        _validate_sha(base_sha),
        _validate_sha(reference_sha),
    ]
    if paths:
        argv += ["--", *paths]
    result = _git(argv, cwd=Path(repo))
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(result.stdout)


def apply_patch(dest: Path, patch_path: Path) -> None:
    """Apply a binary patch at the root of ``dest`` (the inverse of the two builders)."""
    dest = _check_root(dest)
    patch = Path(patch_path).resolve()
    if not patch.is_file():
        raise ValueError(f"Patch {patch} does not exist")
    if patch.stat().st_size == 0:
        return
    _apply_patch_bytes(dest, patch)
    _normalize_modes(dest)


def materialize_verified(
    repo: Path,
    base_sha: str,
    patch_path: Path,
    dest: Path,
    expected_tree_sha256: str | None = None,
) -> str:
    """Rebuild a tree from ``base_sha`` plus ``patch_path`` and verify its digest.

    The patch is applied at its resolved (absolute) path, so the result does not
    depend on the caller's working directory.  When ``expected_tree_sha256`` is
    given and disagrees with the rebuilt tree, the mismatch raises ``ValueError``
    -- a rebuilt tree that is not the tree under review is never returned.
    """
    patch = Path(patch_path).resolve()
    if not patch.is_file():
        raise ValueError(f"Patch {patch} does not exist")
    dest = _export_tree(repo, base_sha, dest)
    if patch.stat().st_size:
        _apply_patch_bytes(dest, patch)
    _normalize_modes(dest)
    digest = tree_digest(dest)
    if expected_tree_sha256 is not None and digest != expected_tree_sha256:
        raise ValueError(
            f"Rebuilt tree at {dest} has digest {digest}, expected {expected_tree_sha256}"
        )
    return digest
