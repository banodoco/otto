"""Cross-repo release graph (MR-2).

Standard-library only.  Records one release's exact target repository/branch
set and the unfinished work carried forward, then resolves that record against
the configured remotes.  Every branch head is re-read from the remote with
``git ls-remote`` and every ancestry claim is re-read from the remote's own
objects, so a locally forged branch is refused rather than trusted: a working
copy whose branch disagrees with the remote is a forgery, and carried work is
returned in full -- a malformed entry is a hard error, never a silent drop.

Exit-code contract
------------------
``ENV_EXIT_CODE`` (shared with :mod:`otto.packs.delivery.snapshot`) is reserved for
environment / setup failures -- a remote that is unreadable or a branch that is
absent when a graph is captured.  It is never returned for a resolution
verdict: a disagreement between the record and the remote is reported as a
problem, not an environment fault.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from .snapshot import ENV_EXIT_CODE, InvalidShaError, validate_sha

__all__ = [
    "ENV_EXIT_CODE",
    "GRAPH_VERSION",
    "ReleaseGraphError",
    "InvalidGraphError",
    "GraphEnvironmentError",
    "ForgedBranchError",
    "validate_branch",
    "read_remote_ref",
    "read_remote_branches",
    "capture_graph",
    "dumps",
    "loads",
    "write_graph",
    "read_graph",
    "ancestry_ok",
    "resolve_graph",
    "render_resolution",
]

# On-disk schema version for the release graph document.
GRAPH_VERSION = 1

# A branch ref is rejected if it contains whitespace/control characters or any
# of ``~ ^ : ? * [ \``, ``..``, ``@{`` or ``//``, or if a component begins with
# ``.`` / the ref ends with ``.`` or ``.lock`` (git's own ref-name rules).
_BAD_BRANCH = re.compile(r"[\x00-\x20\x7f~^:?*\[\\]|\.\.|@\{|//")


class ReleaseGraphError(Exception):
    """Base class for release-graph failures."""


class InvalidGraphError(ReleaseGraphError, ValueError):
    """A release graph is malformed; it must be repaired, not silently ignored."""


class GraphEnvironmentError(ReleaseGraphError, RuntimeError):
    """Environment / setup failure; carries :data:`ENV_EXIT_CODE`."""

    exit_code = ENV_EXIT_CODE


class ForgedBranchError(ReleaseGraphError, ValueError):
    """A local working copy disagrees with the remote the graph was read from."""


def _run(args: Sequence[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True, check=False)


def _sha(value: object, where: str) -> str:
    try:
        return validate_sha(value)
    except InvalidShaError as exc:
        raise InvalidGraphError(f"{where}: {exc}") from exc


def _optional_sha(value: object, where: str) -> str | None:
    if value is None:
        return None
    return _sha(value, where)


def validate_branch(branch: object) -> str:
    """Return ``branch`` unchanged, or raise :class:`InvalidGraphError`."""
    if not isinstance(branch, str) or not branch:
        raise InvalidGraphError(f"not a branch name: {branch!r}")
    if (_BAD_BRANCH.search(branch) or branch.startswith(("/", "."))
            or branch.endswith(("/", ".", ".lock")) or branch == "@"):
        raise InvalidGraphError(f"not a branch name: {branch!r}")
    return branch


# -- read-only remote reads ---------------------------------------------------


def read_remote_branches(url: str) -> dict[str, str]:
    """Read ``{branch: sha}`` for every branch on ``url``, read-only.

    Raises :class:`GraphEnvironmentError` if the remote cannot be read.
    """
    result = _run(["ls-remote", "--heads", url])
    if result.returncode != 0:
        detail = result.stderr.strip() or "remote unreachable"
        raise GraphEnvironmentError(f"cannot read refs from {url}: {detail}")
    branches: dict[str, str] = {}
    for line in result.stdout.splitlines():
        sha, _, ref = line.partition("\t")
        prefix = "refs/heads/"
        if ref.startswith(prefix):
            branches[ref[len(prefix):]] = sha
    return branches


def read_remote_ref(url: str, branch: str) -> str | None:
    """Read one branch's head SHA from ``url``, or ``None`` when absent."""
    validate_branch(branch)
    result = _run(["ls-remote", "--heads", url, f"refs/heads/{branch}"])
    if result.returncode != 0:
        detail = result.stderr.strip() or "remote unreachable"
        raise GraphEnvironmentError(f"cannot read refs from {url}: {detail}")
    ref = f"refs/heads/{branch}"
    for line in result.stdout.splitlines():
        sha, _, name = line.partition("\t")
        if name == ref:
            return sha
    return None


def _fetch_objects(url: str, store: Path) -> None:
    """Mirror ``url``'s branch objects into a disposable bare repository."""
    init = _run(["init", "--bare", "--quiet", str(store)])
    if init.returncode != 0:
        raise GraphEnvironmentError(f"cannot create a mirror for {url}: {init.stderr.strip()}")
    result = _run(
        ["fetch", "--no-tags", "--quiet", url, "+refs/heads/*:refs/remotes/graph/*"], cwd=store
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "fetch failed"
        raise GraphEnvironmentError(f"cannot read objects from {url}: {detail}")


def _is_ancestor(store: Path, ancestor: str, descendant: str) -> bool:
    # ``--is-ancestor`` exits 1 for "not an ancestor" and 128 when an object is
    # unknown (for example a base that no longer exists on the remote).  Both
    # mean ancestry is not established from the remote, so both refuse.
    result = _run(["merge-base", "--is-ancestor", ancestor, descendant], cwd=store)
    return result.returncode == 0


class _ObjectStore:
    """Disposable mirrors of remote objects, fetched once per URL, read-only."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._stores: dict[str, Path] = {}

    def ancestor(self, url: str, ancestor: str, descendant: str) -> bool:
        store = self._stores.get(url)
        if store is None:
            store = Path(self._tmp.name) / f"mirror-{len(self._stores):02d}"
            _fetch_objects(url, store)
            self._stores[url] = store
        return _is_ancestor(store, ancestor, descendant)

    def close(self) -> None:
        self._tmp.cleanup()


def ancestry_ok(url: str, ancestor: str, descendant: str) -> bool:
    """True iff ``ancestor`` is an ancestor of ``descendant`` on ``url``.

    Ancestry is read from the remote's own objects, never from a local branch.
    """
    ancestor = _sha(ancestor, "ancestor")
    descendant = _sha(descendant, "descendant")
    store = _ObjectStore()
    try:
        return store.ancestor(url, ancestor, descendant)
    finally:
        store.close()


# -- document round-trip ------------------------------------------------------


def dumps(graph: Mapping) -> str:
    """Serialise a release graph canonically: sorted keys, stable separators."""
    return json.dumps(graph, sort_keys=True, indent=2, ensure_ascii=True) + "\n"


def loads(text: str) -> dict:
    """Parse a release graph document written by :func:`dumps`."""
    return json.loads(text)


def write_graph(path: str | Path, graph: Mapping) -> None:
    """Write ``graph`` to ``path`` as canonical JSON."""
    Path(path).write_text(dumps(graph), encoding="utf-8")


def read_graph(path: str | Path) -> dict:
    """Read a canonical release graph document from ``path``."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        return loads(text)
    except json.JSONDecodeError as exc:
        raise InvalidGraphError(f"{path}: not a release graph JSON document: {exc}") from exc


# -- carried work -------------------------------------------------------------


def _read_carried(carried: object) -> list[dict]:
    """Validate and return the carried-unfinished work, in recorded order.

    A malformed entry is an error: carried work is never silently dropped.
    """
    if carried is None:
        return []
    if not isinstance(carried, Sequence) or isinstance(carried, (str, bytes)):
        raise InvalidGraphError("carried work must be a list of objects")
    items: list[dict] = []
    for index, item in enumerate(carried):
        if not isinstance(item, Mapping):
            raise InvalidGraphError(f"carried item #{index} is not an object")
        identifier, project = item.get("id"), item.get("project")
        if not isinstance(identifier, str) or not identifier:
            raise InvalidGraphError(f"carried item #{index} has no id")
        if not isinstance(project, str) or not project:
            raise InvalidGraphError(f"carried item {identifier!r} names no project")
        reason, state = item.get("reason", ""), item.get("state", "unfinished")
        if not isinstance(reason, str) or not isinstance(state, str):
            raise InvalidGraphError(f"carried item {identifier!r} has a non-string reason or state")
        items.append({"id": identifier, "project": project, "reason": reason, "state": state})
    return items


# -- capture ------------------------------------------------------------------


def capture_graph(release: str, repositories: Sequence[Mapping], carried: object = ()) -> dict:
    """Record one release's exact repository/branch set from the remotes.

    Each repository entry names ``name``, ``url`` and ``branch`` (default
    ``main``), and may record a ``base`` revision.  Every branch head is read
    from the remote, so the record cannot be built from local trust.
    """
    if not isinstance(release, str) or not release.strip():
        raise InvalidGraphError("capture needs a release name")
    entries: list[dict] = []
    seen: set[str] = set()
    for index, repository in enumerate(repositories):
        if not isinstance(repository, Mapping):
            raise InvalidGraphError(f"repository #{index} is not an object")
        name = repository.get("name")
        url = repository.get("url")
        branch = repository.get("branch", "main")
        if not isinstance(name, str) or not name:
            raise InvalidGraphError(f"repository #{index} has no name")
        if name in seen:
            raise InvalidGraphError(f"duplicate repository name: {name!r}")
        seen.add(name)
        if not isinstance(url, str) or not url:
            raise InvalidGraphError(f"repository {name!r} has no url")
        branch = validate_branch(branch)
        base = _optional_sha(repository.get("base"), f"repository {name!r} base")
        head = read_remote_ref(url, branch)
        if head is None:
            raise GraphEnvironmentError(f"cannot record {name}: branch {branch} is absent from {url}")
        entries.append({"name": name, "url": url, "branch": branch, "base": base, "head": head})
    entries.sort(key=lambda entry: entry["name"])
    return {"version": GRAPH_VERSION, "release": release,
            "repositories": entries, "carried": _read_carried(carried)}


# -- resolve ------------------------------------------------------------------


def _local_branch_head(path: Path, branch: str) -> str | None:
    result = _run(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=path)
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _fail(row: dict, problems: list[str], status: str, message: str) -> dict:
    row["ok"] = False
    if row["status"] == "ok":
        row["status"] = status
    problems.append(message)
    return row


def _resolve_repository(entry: object, index: int, local: Mapping[str, str],
                        objects: _ObjectStore) -> tuple[dict, list[str]]:
    if not isinstance(entry, Mapping):
        raise InvalidGraphError(f"repository #{index} is not an object")
    name, url, branch = entry.get("name"), entry.get("url"), entry.get("branch")
    if not isinstance(name, str) or not name:
        raise InvalidGraphError(f"repository #{index} has no name")
    if not isinstance(url, str) or not url:
        raise InvalidGraphError(f"repository {name!r} has no url")
    if not isinstance(branch, str) or not branch:
        raise InvalidGraphError(f"repository {name!r} names no branch")
    branch = validate_branch(branch)
    recorded_head = _optional_sha(entry.get("head"), f"repository {name!r} head")
    base = _optional_sha(entry.get("base"), f"repository {name!r} base")

    row = {"name": name, "url": url, "branch": branch, "recorded_head": recorded_head,
           "remote_head": None, "base": base, "ancestors_ok": None, "status": "ok", "ok": True}
    problems: list[str] = []

    remote_head = read_remote_ref(url, branch)
    if remote_head is None:
        return _fail(row, problems, "missing-branch",
                     f"{name}: branch {branch} is absent from {url}"), problems
    row["remote_head"] = remote_head

    if recorded_head is not None and recorded_head != remote_head:
        _fail(row, problems, "drift",
              f"{name}: recorded head {recorded_head} disagrees with remote {branch} {remote_head}")

    local_path = local.get(name)
    if local_path is not None:
        local_head = _local_branch_head(Path(local_path), branch)
        if local_head != remote_head:
            raise ForgedBranchError(
                f"{name}: local branch {branch} is {local_head or 'absent'} but the remote is "
                f"{remote_head}; ancestry is re-read from the remote")

    if base is not None:
        ancestors_ok = objects.ancestor(url, base, remote_head)
        row["ancestors_ok"] = ancestors_ok
        if not ancestors_ok:
            _fail(row, problems, "not-ancestor",
                  f"{name}: recorded base {base} is not an ancestor of remote {branch} {remote_head}")
    return row, problems


def resolve_graph(graph: Mapping, *, local: Mapping[str, str] | None = None) -> dict:
    """Resolve a recorded release graph against the configured remotes.

    Returns ``{release, ok, repositories, carried, problems}``.  ``local`` maps
    repository name to a working-copy path; a branch there that disagrees with
    the remote is refused as :class:`ForgedBranchError`.  Carried work is
    returned in full, in recorded order.
    """
    if graph.get("version") != GRAPH_VERSION:
        raise InvalidGraphError(f"unsupported release graph version: {graph.get('version')!r}")
    release = graph.get("release")
    if not isinstance(release, str) or not release.strip():
        raise InvalidGraphError("release graph has no release name")
    repositories = graph.get("repositories")
    if not isinstance(repositories, list) or not repositories:
        raise InvalidGraphError("release graph records no repositories")

    local = dict(local or {})
    objects = _ObjectStore()
    rows: list[dict] = []
    problems: list[str] = []
    seen: set[str] = set()
    try:
        for index, entry in enumerate(repositories):
            row, entry_problems = _resolve_repository(entry, index, local, objects)
            if row["name"] in seen:
                raise InvalidGraphError(f"duplicate repository name: {row['name']!r}")
            seen.add(row["name"])
            rows.append(row)
            problems.extend(entry_problems)
        carried = _read_carried(graph.get("carried", ()))
    finally:
        objects.close()

    rows.sort(key=lambda row: row["name"])
    return {"release": release, "ok": not problems, "repositories": rows,
            "carried": carried, "problems": problems}


def render_resolution(resolution: Mapping) -> str:
    """Render a resolution as deterministic text: the set, then every carry."""
    lines = [f"Release: {resolution['release']}",
             f"Repositories ({len(resolution['repositories'])}):"]
    for row in resolution["repositories"]:
        note = row["status"]
        if row["base"] is not None:
            note += f" base={row['base']}"
        lines.append(f"  {row['name']}  {row['branch']}  {row['remote_head'] or '-'}  {note}")
    carried = resolution["carried"]
    lines.append(f"Carried unfinished work ({len(carried)}):")
    for item in carried:
        lines.append(f"  {item['id']}  {item['project']}  {item['state']}  {item['reason']}".rstrip())
    if resolution["problems"]:
        lines.append(f"Problems ({len(resolution['problems'])}):")
        lines.extend(f"  {problem}" for problem in resolution["problems"])
    return "\n".join(lines) + "\n"
