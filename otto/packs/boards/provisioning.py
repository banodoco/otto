"""HB-11: idempotent board provisioning from an explicit scope binding file.

`otto board ensure <scope>` binds one canonical scope ID to its GitHub board
issue. The caller names the binding file (`--bindings <path>`); Otto core never
hardcodes a workspace path, never reads a host-local ``BindingStore`` and never
touches the ``otto.toml`` schema. The conventional workspace path is
``dev/hosts/boards.json``, beside ``slots.json`` and ``health.json``.

The binding is the idempotency key. A scope already bound is returned with zero
GitHub calls; an absent scope is created once through the shared safe-send store
under the stable marker ``otto-board-ensure:<scope>``, so a lost create reply or
a crash before the binding write reconciles to the same issue number without a
duplicate. There is no issue-body marker search, no issue list search and no
``retire`` subcommand (retiring closes the GitHub issue directly).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from contextlib import contextmanager
from ... import effects
from ...core.github_names import repository_name

BINDINGS_VERSION = 1

# Canonical scope IDs: one or more colon-separated slug segments, e.g.
# ``chairman``, ``workspace:<slug>``, ``release:<slug>``, ``lane:<slug>`` or
# ``project:<slug>``. No whitespace, no empty segment, no leading separator.
_SCOPE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?::[A-Za-z0-9][A-Za-z0-9._-]*)*\Z")
_ISSUE_URL = re.compile(
    r"https://github\.com/(?P<repo>[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+)"
    r"/issues/(?P<number>[1-9][0-9]*)\Z")


class BindingError(ValueError):
    """A binding file or scope that must fail closed."""


def canonical_url(repository: str, issue: int) -> str:
    return f"https://github.com/{repository}/issues/{issue}"


def validate_scope(scope: str) -> str:
    if not isinstance(scope, str) or not _SCOPE.fullmatch(scope):
        raise BindingError(f"invalid scope {scope!r}: expected a canonical ID such as "
                           "'lane:boards-and-hosts'")
    return scope


def _validate_repository(repository: str) -> str:
    # One owner/name rule for every GitHub call Otto makes; GitHub is
    # case-insensitive, so the canonical persisted form is lowercase.
    return repository_name(repository).lower()


def _validate_entry(scope: str, entry: object) -> dict:
    if not isinstance(entry, dict) or set(entry) != {"repository", "issue", "url"}:
        raise BindingError(f"binding for scope {scope!r} must carry exactly "
                           "repository, issue and url")
    repository = _validate_repository(entry["repository"])
    issue = entry["issue"]
    if type(issue) is not int or issue < 1:
        raise BindingError(f"binding for scope {scope!r} has a non-positive issue number")
    canonical = canonical_url(repository, issue)
    url = entry["url"]
    if not isinstance(url, str) or url.lower() != canonical:
        raise BindingError(f"binding for scope {scope!r} does not carry the canonical "
                           f"board URL {canonical}")
    return {"repository": repository, "issue": issue, "url": canonical}


def load_bindings(path: Path) -> dict:
    """Read and strictly validate the bindings file; a missing file is empty.

    Any malformed or corrupt document fails closed: Otto never provisions from
    a binding it cannot trust, and never rewrites a file it could not parse.
    """
    path = Path(path)
    if not path.exists():
        if path.is_symlink():
            raise BindingError(f"bindings file {path} is a dangling symlink")
        return {}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BindingError(f"cannot read bindings file {path}: {exc}") from None
    if not isinstance(document, dict):
        raise BindingError(f"bindings file {path} must hold a JSON object")
    if set(document) != {"version", "boards"}:
        raise BindingError(f"bindings file {path} must carry exactly version and boards")
    version = document["version"]
    if type(version) is not int or version != BINDINGS_VERSION:
        raise BindingError(f"bindings file {path} has unsupported version {version!r}; "
                           f"expected {BINDINGS_VERSION}")
    boards = document.get("boards")
    if not isinstance(boards, dict):
        raise BindingError(f"bindings file {path} must hold a boards object")
    validated = {}
    for scope, entry in boards.items():
        validate_scope(scope)
        validated[scope] = _validate_entry(scope, entry)
    return validated


@contextmanager
def _lock(path: Path):
    """Cross-process advisory lock for one bindings read-modify-write."""
    try:
        connection = sqlite3.connect(str(path) + ".lock", timeout=60)
        connection.execute("BEGIN IMMEDIATE")
    except sqlite3.Error:
        raise BindingError(f"cannot lock bindings file {path}") from None
    try:
        yield
    finally:
        connection.close()  # rollback and release; a process death also releases


def _atomic_write(path: Path, boards: dict) -> None:
    """Replace the bindings file in one atomic step; never a partial document."""
    path = Path(path)
    parent = path.parent
    if not parent.is_dir():
        raise BindingError(f"bindings directory {parent} does not exist")
    document = {"version": BINDINGS_VERSION,
                "boards": {scope: boards[scope] for scope in sorted(boards)}}
    handle, temporary = tempfile.mkstemp(dir=str(parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(document, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    try:
        directory = os.open(str(parent), os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except OSError:
        pass


def ensure_board(scope: str, bindings_path, repository: str, title: str, *,
                 body: str = "", reconcile: bool = False) -> dict:
    """Return the canonical board for `scope`, creating it at most once.

    A bound scope is a pure read: zero GitHub calls, and a mismatched
    ``--repo`` refuses rather than silently overwriting another scope's board.
    """
    scope = validate_scope(scope)
    repository = _validate_repository(repository)
    path = Path(bindings_path)
    if not path.parent.is_dir():
        raise BindingError(f"bindings directory {path.parent} does not exist")

    def already_bound(boards):
        bound = boards.get(scope)
        if bound is None:
            return None
        if bound["repository"] != repository:
            raise BindingError(
                f"scope {scope!r} is bound to {bound['repository']}, not {repository}; "
                "refusing to overwrite an existing scope's board")
        return dict(bound, scope=scope, created=False)

    # A bound scope is a pure read: no lock file (so a read-only directory is
    # fine) and no GitHub call. The locked path below re-checks under the lock,
    # so a concurrent first writer is still serialized.
    bound = already_bound(load_bindings(path))
    if bound is not None:
        return bound

    with _lock(path):
        boards = load_bindings(path)
        bound = already_bound(boards)
        if bound is not None:
            return bound

        # The binding is the idempotency key; the marker is the second line of
        # defence that reconciles a create whose reply, or whose binding write,
        # was lost. No issue-body search is involved.
        marker = f"otto-board-ensure:{scope}"
        effect = effects.create_issue(repository, title, body, marker, reconcile=reconcile)
        effect.needed()
        created = effect.apply()
        result = effect.confirmed_result()
        if not result:
            raise BindingError("board ensure has no verified provider result; "
                               "reconcile before retry")
        issue = result.get("provider_id")
        if not isinstance(issue, str) or not issue.isdigit() or int(issue) < 1:
            raise BindingError("board ensure returned no verified issue number")
        entry = {"repository": repository, "issue": int(issue),
                 "url": canonical_url(repository, int(issue))}
        if result.get("url") != entry["url"]:
            raise BindingError("board ensure result disagrees with the canonical board URL")
        boards[scope] = entry
        _atomic_write(path, boards)
        return dict(entry, scope=scope, created=created is not None)


def read_binding(scope: str, bindings_path) -> dict | None:
    """Read one scope's binding without creating anything (read-only)."""
    scope = validate_scope(scope)
    bound = load_bindings(Path(bindings_path)).get(scope)
    return None if bound is None else dict(bound, scope=scope)
