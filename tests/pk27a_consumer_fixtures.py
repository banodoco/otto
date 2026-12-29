"""PK-27a replay helpers: materialise the independent consumer fixtures.

The committed fixture tree lives at ``tests/fixtures/pk27a_consumer/`` and its
catalogue is ``manifest.json`` (see ``dev/projects/interoperable-packs/tasks.md``
row ``PK-27a``). This module is the *only* reader of that catalogue: it turns a
catalogue entry into a disposable workspace root and exposes the pack-level
operations the failure controls need.

Design rules (the card's constraints, and why the code looks like this):

* **Offline.** Nothing here opens a socket or runs a pack tool. ``offline()``
  patches the network stack for a block, so a test can prove the fixture path
  reaches no host.
* **Deterministic.** ``tree_digest`` is a pure function of file bytes.
  ``git_repo`` pins the author, committer and commit dates, so a built history
  has reproducible object ids on any machine.
* **Isolated.** ``materialise`` copies a fixture into a caller-supplied
  directory and vendors pack bytes from ``sources/`` into the workspace; the
  committed fixture is never written to.
* **Data, not authority.** Vendoring a pack's bytes here grants nothing: the
  contract keeps install, select and execute apart (``contract.md`` section 1),
  so a materialised workspace still needs a matching ``.otto/trust.toml`` grant
  read from the immutable Git OID before any tool runs.

Reuse for ``PK-27b`` / ``PK-28``: ``materialise(name, dest)`` returns a
workspace root, and ``git_repo`` builds the local Git fixture a staged-add or
trust-history control needs.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from typing import Iterable, Iterator, Mapping, Sequence
from unittest.mock import patch

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "pk27a_consumer"

#: The frozen author/committer identity and dates for :func:`git_repo`. Pinning
#: every field of a commit object is what makes a built history reproducible.
GIT_ENV = {
    "PATH": os.environ.get("PATH", ""),
    "HOME": os.environ.get("HOME", ""),
    "GIT_AUTHOR_NAME": "PK-27a fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_NAME": "PK-27a fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2026-12-29T00:00:00+00:00",
    "GIT_COMMITTER_DATE": "2026-12-29T00:00:00+00:00",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
}

#: The contract's one eligibility refusal code (``pack_manifest._applies_to``),
#: returned by :func:`eligibility_refusal` for a host the pack never declared.
APPLIES_TO = "applies-to"

__all__ = [
    "APPLIES_TO",
    "FIXTURES",
    "GIT_ENV",
    "catalogue",
    "case",
    "control",
    "source_path",
    "workspace_path",
    "failure_path",
    "materialise",
    "tree_digest",
    "git_repo",
    "git_out",
    "offline",
    "refusal_of",
    "eligibility_refusal",
]


def catalogue() -> dict:
    """The parsed fixture catalogue (``manifest.json``)."""
    return json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))


def case(case_id: str) -> dict:
    """One catalogue case by id; a missing id is a KeyError naming it."""
    for entry in catalogue()["cases"]:
        if entry["id"] == case_id:
            return entry
    raise KeyError(f"no catalogue case {case_id!r}")


def control(control_id: str) -> dict:
    """One failure control by id (``manifest.json`` ``controls``)."""
    controls = catalogue()["controls"]
    if control_id not in controls:
        raise KeyError(f"no failure control {control_id!r}")
    return controls[control_id]


def source_path(name: str) -> Path:
    """A captured pack source: ``previous`` or ``candidate``."""
    return FIXTURES / catalogue()["sources"][name]["path"]


def workspace_path(name: str) -> Path:
    """A committed workspace fixture's directory (read-only)."""
    return FIXTURES / catalogue()["workspaces"][name]["path"]


def failure_path(relative: str) -> Path:
    """A failure-control fixture by workspace-relative path."""
    return FIXTURES / relative


def _ignore(directory: str, names: Sequence[str]) -> set[str]:
    return {name for name in names if name in {"__pycache__", ".git"}}


def materialise(name: str, dest: str | os.PathLike[str]) -> Path:
    """Copy one workspace fixture to ``dest`` and vendor its declared pack bytes.

    The committed fixture is copied verbatim (never mutated) and each
    ``vendor`` entry copies a captured source tree to the workspace-relative
    target the declaration pins. Returns the new workspace root.
    """
    entry = catalogue()["workspaces"][name]
    root = Path(dest)
    shutil.copytree(FIXTURES / entry["path"], root, ignore=_ignore)
    for pair in entry.get("vendor", []):
        target = root / pair["target"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(FIXTURES / pair["source"], target, ignore=_ignore)
    return root


def tree_digest(root: str | os.PathLike[str]) -> str:
    """A stable sha256 over every file byte under ``root`` (paths and contents).

    Order-independent and machine-independent: only relative posix paths and
    file bytes enter the hash, so two copies of one tree always agree and a
    single changed byte never does.
    """
    base = Path(root)
    rows = []
    for path in sorted(p for p in base.rglob("*") if p.is_file()):
        rel = path.relative_to(base).as_posix()
        rows.append(f"{rel}\0{hashlib.sha256(path.read_bytes()).hexdigest()}")
    return hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(root), *args], env=GIT_ENV, check=True,
        capture_output=True, text=True,
    )


def git_out(root: str | os.PathLike[str], *args: str) -> str:
    """Run one read-only ``git`` command under the pinned fixture environment."""
    return _git(Path(root), *args).stdout.strip()


def git_repo(dest: str | os.PathLike[str],
             steps: Iterable[tuple[str, Mapping[str, str], Iterable[str]]]) -> tuple[str, ...]:
    """Build a local Git origin deterministically; return each commit's OID.

    ``steps`` is a sequence of ``(message, writes, removals)``: ``writes`` maps
    workspace-relative paths to exact text, ``removals`` deletes paths. Every
    step is one commit under the pinned :data:`GIT_ENV` identity and date, so
    the returned object ids are reproducible and a caller can pin them in a
    ``.otto/trust.toml`` history or a staged-add control.
    """
    root = Path(dest)
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "--quiet", "--initial-branch=main")
    commits = []
    for message, writes, removals in steps:
        for rel, text in writes.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        for rel in removals:
            path = root / rel
            if path.exists():
                path.unlink()
        _git(root, "add", "--all")
        _git(root, "commit", "--quiet", "--message", message)
        commits.append(git_out(root, "rev-parse", "HEAD"))
    return tuple(commits)


@contextmanager
def offline() -> Iterator[None]:
    """Fail loudly if a block tries to reach the network.

    Patches ``socket.socket.connect``, ``socket.create_connection`` and
    ``urllib.request.urlopen`` so an accidental fetch raises instead of
    silently succeeding. Proves the fixture path is offline, not merely
    untested.
    """
    def refuse(*_args, **_kwargs):
        raise AssertionError("the fixture path must not touch the network")

    with patch.object(socket.socket, "connect", refuse), \
            patch.object(socket, "create_connection", refuse), \
            patch("urllib.request.urlopen", refuse):
        yield


def refusal_of(call, *args, **kwargs) -> tuple[str, str]:
    """Run ``call`` and return its refusal ``(code, detail)``; fail on success.

    A refusal is a ``Refused`` (a ``ValueError``) carrying a bare ``code``. A
    call that returns normally is the *negative* result the failure controls
    exist to catch, so it is an assertion failure rather than a silent pass.
    """
    try:
        result = call(*args, **kwargs)
    except ValueError as exc:  # Refused subclasses ValueError
        code = getattr(exc, "code", None)
        if code is None:
            raise
        return str(code), str(exc)
    raise AssertionError(f"{getattr(call, '__name__', call)} did not refuse: {result!r}")


def eligibility_refusal(applies_to: Iterable[str], host_template: str) -> str | None:
    """The contract's declared eligibility rule, as the oracle the control pins.

    ``pack.toml`` section 2 and the refusal catalogue (section 14) require an
    ``applies_to`` mismatch to be refused at *selection resolution* with the
    code ``applies-to``; ``pack_manifest._applies_to`` already names that code
    when it parses the value, and ``PK-23`` owns the selection-resolution site
    that returns it. This function states the rule once so the fixture pins the
    expected code and ``PK-23`` cannot quietly choose a different one: ``None``
    means the pack may be hosted, otherwise the refusal code.
    """
    declared = tuple(applies_to)
    if declared == ("*",) or host_template in declared:
        return None
    return APPLIES_TO
