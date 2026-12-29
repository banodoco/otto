"""Repository setup: observation, planning and writes, as a library.

The decisions and effects behind ``otto setup``, ``otto new`` and ``otto upgrade``
and the delivery pack's setup composers. They moved here from ``otto.cli`` so that
no library module has to import the command-line facade: the CLI parses and
renders; this module observes a repository, plans exact effects and applies a
reviewed preview. It reads and writes files and runs ``git`` only, and it owns
no output stream. A caller's bad input is a :class:`otto.outcomes.Refused` (a
``ValueError``), raised before any write.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .. import __version__
from ..core.resources import PACKAGE_ROOT
from ..outcomes import Refused


# Setup owns only local file effects. It deliberately does not resolve a
# delivery's current custody, grant owner GO, install a package or change
# repository settings. Callers must supply their actual authorized context.
_OTTO_REPOSITORY = "https://github.com/banodoco/otto"


def _setup_hash(content: bytes) -> str:
    from hashlib import sha256
    return sha256(content).hexdigest()


def _setup_root(path: Path) -> Path:
    path = path.absolute()
    resolved = path.resolve()
    # macOS exposes temporary directories through /var, a system alias for
    # /private/var. Accept that one exact prefix rewrite while continuing to
    # reject caller supplied symlink traversal anywhere else in the path.
    var_alias = (
        path.parts[1:2] == ("var",)
        and Path("/var").is_symlink()
        and Path("/var").resolve() == Path("/private/var")
        and resolved == Path("/private").joinpath(*path.parts[1:])
    )
    if (resolved != path and not var_alias) or any(
        p.is_symlink() and not (var_alias and p == Path("/var"))
        for p in (path, *path.parents)
    ):
        raise Refused("setup-refused", f"setup root must not traverse symlinks or '..': {path}")
    return resolved if var_alias else path


def _setup_path(root: Path, relative: str) -> Path:
    from pathlib import PurePosixPath
    path = PurePosixPath(relative)
    if (not path.parts or path.is_absolute() or path.as_posix() != relative
            or any(p in (".", "..", ".git") for p in path.parts)
            or "\\" in relative or any(ord(c) < 32 for c in relative)):
        raise Refused("setup-refused", f"unsafe setup path: {relative!r}")
    target = root.joinpath(*path.parts)
    for parent in target.parents:
        if parent == root:
            break
        if (parent.is_symlink() or (parent.exists() and not parent.is_dir())
                or (parent / ".git").exists() or (parent / ".git").is_symlink()):
            raise Refused("setup-refused", f"foreign setup parent: {parent}")
    return target


def _setup_protected(relative: str, protected_paths: tuple[str, ...] = ()) -> bool:
    """Conservative path names, not secret detection; never inspect content."""
    from pathlib import PurePosixPath
    parts = tuple(p.casefold() for p in PurePosixPath(relative).parts)
    for protected in protected_paths:
        prefix = tuple(p.casefold() for p in PurePosixPath(protected).parts)
        if parts[:len(prefix)] == prefix:
            return True
    for part in parts:
        if (part == ".env" or part.startswith(".env.") or part == ".envrc"
                or part in {".codex", ".ssh", ".aws", ".gnupg", ".git-credentials",
                            ".netrc", ".npmrc", ".pypirc", "auth.json"}
                or part.endswith((".key", ".pem", ".p12", ".pfx"))):
            return True
        stem = part.lstrip(".").split(".", 1)[0]
        if (re.search(r"(?:^|[-_])(?:credentials?|tokens?|secrets?)$", stem)
                or stem in {"api-key", "api_key", "id_rsa", "id_ed25519"}):
            return True
    return False


def _setup_protected_paths(root: Path, paths) -> tuple[str, ...]:
    """Bind caller-declared additional paths before observing the workspace."""
    protected = tuple(sorted(set(paths)))
    for relative in protected:
        target = _setup_path(root, relative)
        # The package fingerprint is a separate trusted input and cannot omit
        # selected resources while still attesting to the complete package.
        for folder in (Path(__file__).resolve().parent.parent,
                       PACKAGE_ROOT / "guidance", PACKAGE_ROOT / "templates"):
            folder = folder.resolve()
            if target.is_relative_to(folder) or folder.is_relative_to(target):
                raise Refused("setup-refused", f"protected path overlaps setup package resources: {relative}")
    return protected


def _setup_protected_input(root: Path, path: Path, protected_paths: tuple[str, ...]) -> bool:
    # Check both the supplied name and resolved target before reading an
    # explicitly selected input (including a context-file symlink).
    for candidate in (path.absolute(), path.resolve()):
        relative = candidate.relative_to(root) if candidate.is_relative_to(root) else candidate
        if _setup_protected(relative.as_posix(), protected_paths):
            return True
    return False


def _setup_observe(path: Path) -> dict | None:
    import os
    import stat
    try:
        initial = path.lstat()
    except FileNotFoundError:
        return None
    mode = initial.st_mode
    if stat.S_ISLNK(mode):
        return {"kind": "symlink", "sha256": _setup_hash(os.fsencode(os.readlink(path)))}
    if stat.S_ISREG(mode):
        # Do not follow a link swapped in between the initial observation
        # and the read. The caller still owns cooperative filesystem custody.
        if not hasattr(os, "O_NOFOLLOW"):
            raise Refused("setup-refused", "safe setup observation requires no-follow file access")
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as stream:
            observed = os.fstat(stream.fileno())
            if (not stat.S_ISREG(observed.st_mode)
                    or (initial.st_dev, initial.st_ino) != (observed.st_dev, observed.st_ino)):
                raise Refused("setup-refused", f"setup file changed during observation: {path}")
            content = stream.read()
            final = os.fstat(stream.fileno())
            if (observed.st_size, observed.st_mtime_ns, observed.st_mode) != (
                    final.st_size, final.st_mtime_ns, final.st_mode):
                raise Refused("setup-refused", f"setup file changed during observation: {path}")
        return {"kind": "file", "sha256": _setup_hash(content),
                "mode": stat.S_IMODE(observed.st_mode), "executable": bool(observed.st_mode & 0o111)}
    return {"kind": "directory" if stat.S_ISDIR(mode) else "foreign"}


def _setup_desired(content: bytes | str) -> dict:
    import os
    if isinstance(content, str):
        return {"kind": "symlink", "sha256": _setup_hash(os.fsencode(content))}
    return {"kind": "file", "sha256": _setup_hash(content), "mode": 0o644, "executable": False}

def _setup_match(before: dict | None, after: dict | None) -> bool:
    """Whether an observed and an intended path identity describe the same state.

    A regular file matches on kind, content and the executable bit only;
    incidental non-executable permission bits (a host umask, for example) are
    not part of its identity, so an identical caller stays ``unchanged`` on any
    host instead of a false ``refused``. A foreign, changed-content or
    executable file still differs.
    """
    if (before is None or after is None
            or before.get("kind") != "file" or after.get("kind") != "file"):
        return before == after
    return (before["sha256"] == after["sha256"]
            and bool(before.get("executable")) == bool(after.get("executable")))


def _setup_git(root: Path, *args, optional=False, raw=False) -> str:
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                                text=True, check=False)
    except FileNotFoundError:
        if optional:
            return ""
        raise
    if result.returncode:
        if optional:
            return ""
        raise Refused("setup-refused", f"cannot observe repository ({' '.join(args)}): {result.stderr.strip()}")
    return result.stdout if raw else result.stdout.strip()


def _setup_source(root: Path, protected_paths: tuple[str, ...] = ()) -> tuple[dict, dict]:
    """Observe ordinary tracked and non-ignored untracked paths, not protected bytes."""
    if Path(_setup_git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise Refused("setup-refused", "setup requires the actual Git repository root")
    head = _setup_git(root, "rev-parse", "--verify", "HEAD", optional=True)
    origin = _setup_git(root, "config", "--get", "remote.origin.url", optional=True)
    identity = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                            r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?", origin)
    # Never echo an arbitrary remote URL: it may contain credentials.
    source = {"head": head or None,
              "origin_identity": identity.group(1) if identity else None,
              "tree": _setup_git(root, "rev-parse", "HEAD^{tree}") if head else None,
              "ref": _setup_git(root, "symbolic-ref", "-q", "HEAD", optional=True) or None,
              "index_sha256": _setup_hash(_setup_git(root, "ls-files", "-z", "--stage",
                                                    raw=True).encode("utf-8")),
              "scope": ("tracked and non-ignored untracked ordinary paths; protected contents excluded; "
                        "Git identities are metadata, not protected-byte verification; "
                        "remote and other-host custody unverified"),
              "unobserved_protected_paths": []}
    paths = _setup_git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", raw=True)
    observed = {}
    for relative in sorted(set(paths.split("\0")) - {""}):
        if _setup_protected(relative, protected_paths):
            source["unobserved_protected_paths"].append(relative)
            continue
        observed[relative] = _setup_observe(_setup_path(root, relative))
    return source, observed


# Plain ``ValueError`` on purpose: ``_setup_workflow`` embeds this function's
# source in the generated CI bootstrap, which imports nothing from otto.
def _verify_release_pin(commit: str, tag: str) -> None:
    """Compare the complete exact tag ref (peeled when annotated) before use."""
    if (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit)
            or not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", tag)):
        raise ValueError("setup requires an exact 40-hex Otto commit and a simple release tag")
    ref = f"refs/tags/{tag}"
    result = subprocess.run(["git", "ls-remote", "--tags", _OTTO_REPOSITORY,
                             ref, ref + "^{}"], capture_output=True, text=True, check=True)
    refs = {}
    for line in result.stdout.splitlines():
        sha, name = line.split("\t")
        if (name not in (ref, ref + "^{}") or name in refs
                or not re.fullmatch(r"[0-9a-f]{40}", sha)):
            raise ValueError("ambiguous Otto release tag evidence")
        refs[name] = sha
    if ref not in refs or refs.get(ref + "^{}", refs[ref]) != commit:
        raise ValueError(f"incorrect Otto release pin: {tag} does not resolve to {commit}")


def _setup_package(pin: dict | None = None, *, candidate: bool = True) -> dict:
    """A version/creation marker never proves a release commit."""
    from importlib.metadata import PackageNotFoundError, distribution
    from .. import __file__ as module_file
    module = Path(module_file).resolve()
    # Fingerprint the actual code and package assets used for this proposal,
    # including candidate changes not represented by the package version.
    resources = {}
    for folder in (module.parent, PACKAGE_ROOT / "guidance", PACKAGE_ROOT / "templates"):
        for path in sorted(folder.rglob("*")):
            if (path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts
                    and path.suffix != ".pyc"):
                if _setup_protected(path.relative_to(folder).as_posix()):
                    raise Refused("setup-refused", "protected path in setup package resources; cannot fingerprint safely")
                resources[str(path)] = _setup_hash(path.read_bytes())
    checkout = _setup_git(module.parent, "rev-parse", "--show-toplevel", optional=True)
    source = None
    if checkout and Path(checkout) / "otto/__init__.py" == module:
        source_root = Path(checkout)
        head = _setup_git(source_root, "rev-parse", "--verify", "HEAD", optional=True)
        source = {"head": head or None,
                  "tree": _setup_git(source_root, "rev-parse", "HEAD^{tree}") if head else None,
                  "note": "resource digest binds current bytes, which may differ from the committed tree"}
    evidence = {"version": __version__, "import_origin": str(module),
                "module_sha256": _setup_hash(module.read_bytes()),
                "resources_sha256": _setup_hash(json.dumps(resources, sort_keys=True).encode("utf-8")),
                "source_checkout": source,
                "declared_pin": pin, "verified_tag_commit": None,
                "installed_vcs_commit": None, "distribution_record_sha256": None,
                "artifact_sha256": None, "qualification": "candidate"}
    if pin is not None:
        commit, tag = pin.get("commit"), pin.get("tag")
        if tag is None:
            # A commit-only declaration is an explicitly unqualified local pin —
            # an observed installed commit, never a release. A release or CI
            # claim still demands the tagged form, enforced by ``candidate``
            # here and by the caller's CI pin check.
            if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
                raise Refused("setup-refused", "setup requires an exact 40-hex Otto commit")
            if not candidate:
                raise Refused("setup-refused", "verified release install requires a tagged Otto pin")
        else:
            _verify_release_pin(commit, tag)
            evidence["verified_tag_commit"] = commit
    try:
        dist = distribution("banodoco-otto")
        if (Path(dist.locate_file("otto/__init__.py")).resolve() == module
                and dist.version == __version__):
            record = dist.read_text("RECORD")
            if record:
                evidence["distribution_record_sha256"] = _setup_hash(record.encode("utf-8"))
            direct = json.loads(dist.read_text("direct_url.json") or "{}")
            vcs = direct.get("vcs_info", {})
            if (record and direct.get("url") in (_OTTO_REPOSITORY, _OTTO_REPOSITORY + ".git")
                    and not direct.get("dir_info", {}).get("editable") and vcs.get("vcs") == "git"):
                evidence["installed_vcs_commit"] = vcs.get("commit_id")
    except PackageNotFoundError:
        pass
    if pin and evidence["verified_tag_commit"] and evidence["installed_vcs_commit"] == pin["commit"]:
        evidence["qualification"] = "tag-and-installed-vcs-match"
    elif not candidate:
        raise Refused("setup-refused", "verified release install required; current package is an unqualified candidate")
    return evidence


def preview_setup(repo_root: Path, workspace_root: Path, files: dict[str, bytes | str],
                  *, owner: str | None, intake: str | None, package: dict,
                  context: dict | None = None, fresh: bool = False,
                  reviewed_updates: dict[str, dict] | None = None,
                  protected_paths: tuple[str, ...] = ()) -> dict:
    """One local preview boundary for starter and consuming setup composers.

    Files are repository-relative exact desired bytes (generated starter links
    only for fresh creation). No arbitrary update or deletion is inferred from
    an owner's name, matching bytes, a declaration or supplied custody evidence.
    A consumer may explicitly request an owned update by supplying its exact
    reviewed before identity, owner record and authority receipt reference.
    The actual owner/custody confirmation remains with that consumer.
    Protected names and caller-declared paths/subtrees are never observed as
    workspace contents. This is not perfect secret detection; callers must
    declare other sensitive paths, keep credentials out of trusted package
    inputs and Git control metadata, or refrain from setup.
    """
    repo_root, workspace_root = _setup_root(repo_root), _setup_root(workspace_root)
    if not workspace_root.is_relative_to(repo_root):
        raise Refused("setup-refused", "workspace must be within its repository root")
    protected_paths = _setup_protected_paths(repo_root, protected_paths)
    for relative in files:
        if _setup_protected(relative, protected_paths):
            raise Refused("setup-refused", f"protected setup target: {relative}")
    if not fresh:
        for reference in (owner, intake):
            if reference is not None:
                target = _setup_path(workspace_root, reference.split("#", 1)[0])
                if _setup_protected_input(repo_root, target, protected_paths):
                    raise Refused("setup-refused", f"protected setup owner/intake reference: {reference}")
        if _setup_protected_input(repo_root, workspace_root / "otto.toml", protected_paths):
            raise Refused("setup-refused", "protected setup workspace declaration")
    if fresh:
        if repo_root == workspace_root and not repo_root.parent.is_dir():
            raise Refused("setup-refused", "fresh standalone workspace requires an existing parent directory")
        if workspace_root.exists() or workspace_root.is_symlink():
            raise Refused("setup-refused", f"workspace destination already exists: {workspace_root}")
        if repo_root == workspace_root:
            source, observed = {"head": None, "tree": None, "ref": None,
                                "scope": "new workspace; no repository identity yet"}, {}
        else:
            source, observed = _setup_source(repo_root, protected_paths)
    else:
        if not workspace_root.is_dir() or not (workspace_root / "otto.toml").is_file():
            raise Refused("setup-refused", "setup adoption requires an existing workspace declaration")
        if not owner or not intake:
            raise Refused("setup-refused", "populated setup requires the actual owner and intake record references")
        if Path(_setup_git(workspace_root, "rev-parse", "--show-toplevel")).resolve() != repo_root:
            raise Refused("setup-refused", "workspace is in a different Git repository")
        source, observed = _setup_source(repo_root, protected_paths)
    # Do not let a caller-supplied package dictionary attest stale or
    # fabricated local package evidence; re-observe the actual package.
    if _setup_package(package.get("declared_pin"), candidate=True) != package:
        raise Refused("setup-refused", "setup package evidence has changed or is not the observed package")
    updates = reviewed_updates or {}
    if set(updates) - set(files) or (fresh and updates):
        raise Refused("setup-refused", "reviewed updates must be selected populated setup targets")
    effects, refusals = [], []
    for relative in files:
        target = _setup_path(repo_root, relative)
        if any(parent.relative_to(repo_root).as_posix() in files
               for parent in target.parents if parent.is_relative_to(repo_root)):
            raise Refused("setup-refused", f"overlapping setup destinations: {relative}")
    for relative, content in sorted(files.items()):
        if not fresh and isinstance(content, str):
            raise Refused("setup-refused", "adoption accepts regular file bytes only")
        target = _setup_path(repo_root, relative)
        before, after = _setup_observe(target), _setup_desired(content)
        reviewed = updates.get(relative)
        if reviewed is not None:
            if (not isinstance(reviewed, dict) or set(reviewed) != {"before", "owner", "authority"}
                    or not isinstance(reviewed["before"], dict)
                    or reviewed["before"].get("kind") != "file"
                    or reviewed["before"].get("executable") is not False
                    or not isinstance(reviewed["before"].get("mode"), int)
                    or reviewed["before"]["mode"] & ~0o666
                    or not isinstance(reviewed["owner"], str) or not reviewed["owner"].strip()
                    or not isinstance(reviewed["authority"], str) or not reviewed["authority"].strip()):
                raise Refused("setup-refused", f"reviewed update requires exact non-executable file identity, owner and authority: {relative}")
            after["mode"] = reviewed["before"]["mode"]
            state = ("unchanged" if _setup_match(before, after) else
                     "update" if _setup_match(before, reviewed["before"]) else "refused")
        else:
            state = "create" if before is None else "unchanged" if _setup_match(before, after) else "refused"
        if state == "refused":
            refusals.append(f"foreign or changed destination: {relative}; preserve and resolve with its owner")
        effects.append({"path": relative, "owner": reviewed["owner"] if reviewed else owner,
                        "authority": reviewed["authority"] if reviewed else None,
                        "reviewed_before": reviewed["before"] if reviewed else None,
                        "before": before, "after": after, "state": state})
    # The caller supplies canonical references and fresh accepted custody
    # evidence. Echo and bind them; never invent their validation or ownership.
    references = {}
    if not fresh:
        for reference in (owner, intake):
            if reference is not None:
                target = _setup_path(workspace_root, reference.split("#", 1)[0])
                identity = _setup_observe(target)
                if not identity or identity["kind"] != "file":
                    raise Refused("setup-refused", f"owner/intake must name an existing regular record: {reference}")
                references[reference] = identity
    directories = set()
    for effect in effects:
        if effect["state"] == "create":
            target = _setup_path(repo_root, effect["path"])
            directories.update(p.relative_to(repo_root).as_posix() for p in target.parents
                               if p != repo_root and p.is_relative_to(repo_root) and not p.exists())
    proposed = {"operation": "fresh" if fresh else "adopt", "repository_root": str(repo_root),
                "workspace_root": str(workspace_root), "source": source, "package": package,
                "owner_record": owner, "intake_record": intake, "record_identities": references,
                "context": context or {},
                "protected_paths": list(protected_paths),
                "effects": effects, "planned_directories": sorted(directories),
                "preserved": {p: v for p, v in observed.items() if p not in files},
                "refusals": refusals,
                "rollback": ("no automatic undo; inspect actual results, remove only reviewed unchanged creations "
                             "or restore retained reviewed prior bytes only while the result still matches"),
                "claims_left": ["owner GO and current custody require their governing decision and receiver",
                                "no live installation, publication, enrollment or external settings effected",
                                "release qualification and full artifact digest are not established",
                                "protected paths are not read or hashed; their content preservation and custody "
                                "are unverified. Name-based exclusions are not perfect secret detection; "
                                "declare other sensitive paths before setup or do not run it"]}
    proposed["preview_id"] = _setup_hash(json.dumps(proposed, sort_keys=True,
                                                    separators=(",", ":")).encode("utf-8"))
    return proposed


def _setup_create(root: Path, relative: str, content: bytes | str) -> None:
    """Publish a complete file exclusively; never replace even equal bytes."""
    import os
    import tempfile
    path = _setup_path(root, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = _setup_path(root, relative)
    if isinstance(content, str):
        path.symlink_to(content)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            pending.write(content)
            pending.close()
            os.chmod(temporary, 0o644)
            os.link(temporary, path)  # EEXIST, including symlinks, never replaces.
        finally:
            temporary.unlink(missing_ok=True)


def _setup_update(root: Path, relative: str, content: bytes, before: dict) -> None:
    """An explicitly reviewed file replacement under caller-confirmed custody.

    Recheck the exact regular-file identity immediately before publication.
    This is not a lock against another independent or hostile writer.
    """
    import os
    import tempfile
    path = _setup_path(root, relative)
    if _setup_observe(path) != before:
        raise Refused("setup-refused", f"reviewed update changed before application: {relative}")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            pending.write(content)
            pending.close()
            os.chmod(temporary, before["mode"])
            path = _setup_path(root, relative)
            if _setup_observe(path) != before:
                raise Refused("setup-refused", f"reviewed update changed before publication: {relative}")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def apply_setup(repo_root: Path, workspace_root: Path, files: dict[str, bytes | str],
                *, preview_id: str, owner: str | None, intake: str | None,
                package: dict, context: dict | None = None, fresh: bool = False,
                reviewed_updates: dict[str, dict] | None = None,
                protected_paths: tuple[str, ...] = ()) -> dict:
    """Re-observe before effects, stop on failure, report rather than roll back."""
    preview = preview_setup(repo_root, workspace_root, files, owner=owner, intake=intake,
                            package=package, context=context, fresh=fresh,
                            reviewed_updates=reviewed_updates, protected_paths=protected_paths)
    result = {"preview": preview, "completed": [], "failed": [], "uncertain": [],
              "actual": {},
              "unattempted": [e["path"] for e in preview["effects"] if e["state"] in ("create", "update")],
              "unchanged": [e["path"] for e in preview["effects"] if e["state"] == "unchanged"]}
    if preview["preview_id"] != preview_id or preview["refusals"]:
        result["status"] = "refused"
        result["reason"] = "stale or refused preview; inspect and preview again"
        return result
    root = Path(preview["repository_root"])
    if fresh:
        # A concurrent creator must not be adopted or overwritten.
        try:
            workspace_root.mkdir(parents=True, exist_ok=False)
        except OSError as exc:
            result["status"] = "refused"
            result["reason"] = f"fresh destination could not be reserved: {exc}"
            return result
        result["created_workspace"] = str(workspace_root)
    for effect in preview["effects"]:
        relative = effect["path"]
        if effect["state"] not in ("create", "update"):
            continue
        result["unattempted"].remove(relative)
        try:
            if effect["state"] == "update":
                _setup_update(root, relative, files[relative], effect["before"])
            else:
                _setup_create(root, relative, files[relative])
            observed = _setup_observe(_setup_path(root, relative))
            result["actual"][relative] = observed
            if not _setup_match(observed, effect["after"]):
                raise Refused("setup-refused", f"setup result identity does not match preview: {relative}")
            result["completed"].append(relative)
        except (OSError, ValueError) as exc:
            result["failed"].append({"path": relative, "error": str(exc)})
            # A failed effect can have been published before a later cleanup
            # error; observed equality alone does not establish who wrote it.
            try:
                current = _setup_observe(_setup_path(root, relative))
            except (OSError, ValueError):
                current = {"kind": "unknown"}
            result["actual"][relative] = current
            if current != effect["before"]:
                result["uncertain"].append({"path": relative, "observed": current})
            result["status"] = "partial" if result["completed"] or result["uncertain"] else "failed"
            _setup_account(root, preview, result)
            return result
    _setup_account(root, preview, result)
    if result["preservation_changes"] or result["uncertain"]:
        result["status"] = "partial" if result["completed"] else "refused"
        result["reason"] = "preserved source changed during application; inspect custody"
    else:
        result["status"] = "applied" if result["completed"] else "no-op"
    return result


def _setup_account(root: Path, preview: dict, result: dict) -> None:
    result["observed_new_directories"] = []
    for relative in preview["planned_directories"]:
        try:
            path = _setup_path(root, relative)
            if path.is_dir() and not path.is_symlink():
                result["observed_new_directories"].append(relative)
        except (OSError, ValueError):
            result["uncertain"].append({"path": relative, "observed": {"kind": "unknown"}})
    result["preservation_changes"] = []
    for relative, expected in preview["preserved"].items():
        try:
            observed = _setup_observe(_setup_path(root, relative))
        except (OSError, ValueError):
            observed = {"kind": "unknown"}
        if observed != expected:
            result["preservation_changes"].append({"path": relative, "before": expected, "after": observed})
    # A new standalone workspace has no repository source yet. In a real
    # repository, report source or index drift as an uncertain custody event.
    if preview["operation"] == "adopt" or preview["repository_root"] != preview["workspace_root"]:
        try:
            source, _ = _setup_source(root, tuple(preview["protected_paths"]))
            if source != preview["source"]:
                result["preservation_changes"].append({"source_before": preview["source"],
                                                       "source_after": source})
        except (OSError, ValueError, RuntimeError) as exc:
            result["preservation_changes"].append({"source_observation_error": str(exc)})


def _setup_workflow(workspace_relative: str) -> bytes:
    """Root-owned generated CI; verify tag before install, install exact SHA.

    This is bootstrap text, not an author-side installation. The workflow
    only reads and checks, does not write settings or publish.
    """
    if not re.fullmatch(r"[A-Za-z0-9_./ -]+", workspace_relative):
        raise Refused("setup-refused", "workspace path is not representable in generated CI")
    import inspect
    # The standalone bootstrap uses the same pin checker as setup itself.
    # No local adapter or per-repository verification script is required.
    verifier = inspect.getsource(_verify_release_pin)
    bootstrap = ("import re, subprocess, sys, tomllib\nfrom pathlib import Path\n"
                 f"_OTTO_REPOSITORY = {_OTTO_REPOSITORY!r}\n"
                 + verifier
                 + "\npin = tomllib.loads(Path('otto.toml').read_text(encoding='utf-8'))['otto']\n"
                 "_verify_release_pin(pin.get('commit'), pin.get('tag'))\n"
                 "subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-deps', "
                 "'banodoco-otto @ git+' + _OTTO_REPOSITORY + '@' + pin['commit']], check=True)\n"
                 "from importlib.metadata import distribution\n"
                 "import json\n"
                 "dist = distribution('banodoco-otto')\n"
                 "direct = json.loads(dist.read_text('direct_url.json') or '{}')\n"
                 "if (direct.get('url') not in (_OTTO_REPOSITORY, _OTTO_REPOSITORY + '.git')\n"
                 "        or direct.get('vcs_info', {}).get('vcs') != 'git'\n"
                 "        or direct.get('vcs_info', {}).get('commit_id') != pin['commit']):\n"
                 "    raise SystemExit('installed Otto VCS provenance does not match the pin')\n")
    from textwrap import indent
    return ("name: Otto workspace\n"
            "on: [push, pull_request]\npermissions:\n  contents: read\n"
            "jobs:\n  check:\n    runs-on: ubuntu-latest\n"
            "    defaults:\n      run:\n        working-directory: " + json.dumps(workspace_relative) + "\n"
            "    steps:\n      - uses: actions/checkout@v4\n        with:\n          persist-credentials: false\n"
            "      - uses: actions/setup-python@v5\n        with:\n          python-version: '3.12'\n"
            "      - name: Verify release pin and install exact commit\n        shell: bash\n"
            "        run: |\n          python - <<'PY'\n"
            + indent(bootstrap, "          ") + "          PY\n"
            "      - run: otto skills build\n"
            "      - run: otto check\n").encode("utf-8")
