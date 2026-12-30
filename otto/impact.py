"""Non-authoritative change-impact report. The ordinary check runner is unchanged.

The optional local JSON declaration is read from the exact base and candidate
Git trees, not from an uncommitted file. It has version 1, complete: true,
policy_inputs (routing/registry/pin inputs), case_inputs (runner, guidance
and artifacts arrays; empty artifacts explicitly means none), and groups:
an object mapping group IDs to {inputs: [...], depends_on: [...], always:
false}. Paths are workspace-relative, root-anchored check-policy globs.
Complete is a local declaration of coverage, NOT proof of coverage or an
authorization to skip tests. CI must continue to run the full contract.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from . import checks, templates, views
from .core import documents
from .core.agent_cases import CASES_DIR, parse_case
from .config import _read_validator, load_workspace

#: The guidance pack's covered-guidance resolver
#: (``otto.packs.guidance.agent_tests.inherited_case_overlays``): given a
#: workspace root, its guidance selection and one ``otto:``-qualified reference,
#: it reports the local overlay files that reference reads.  The pack hands it
#: over at import (§2 forbids ``engine`` from importing ``packs``); the impact
#: report composes it rather than reaching into the pack.
_CASE_OVERLAY_RESOLVER = None


def register_case_overlay_resolver(resolver) -> None:
    """Declare the guidance pack's ``inherited_case_overlays`` reader."""
    global _CASE_OVERLAY_RESOLVER
    _CASE_OVERLAY_RESOLVER = resolver


def _case_overlay_resolver():
    resolver = _CASE_OVERLAY_RESOLVER
    if resolver is None:
        # The composition root publishes this activator; run it on first use so a
        # process that entered through ``otto.bootstrap`` resolves the pack's
        # reader instead of an unfilled seam.
        from .core.engine_seams import activate
        activate("guidance")
        resolver = _CASE_OVERLAY_RESOLVER
    if resolver is None:
        raise RuntimeError("no covered-guidance resolver is registered; "
                           "call otto.bootstrap.composition.compose() first")
    return resolver


def _git(root, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(root), *args],
        stderr=subprocess.PIPE)


def _identity(root, ref):
    return _git(root, "rev-parse", "--verify", ref).decode().strip()


def _clean(repo, head):
    if (_identity(repo, "HEAD^{commit}") != head
            or _git(repo, "status", "--porcelain=v1", "-z",
                    "--untracked-files=all", "--ignore-submodules=none")
            or _git(repo, "ls-files", "--others", "--ignored", "--exclude-standard",
                    "--directory", "--no-empty-directory", "-z")
            or any(not entry.startswith(b"H ") for entry in
                   _git(repo, "ls-files", "-v", "-z").split(b"\0") if entry)):
        raise ValueError("candidate checkout is dirty, changed, ignored, or hides tracked inputs")


@dataclass(frozen=True)
class Snapshot:
    repo: Path
    commit: str
    tree: str
    entries: dict

    @classmethod
    def read(cls, repo, commit):
        if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
            raise ValueError("base and candidate must be full commit object IDs")
        if _identity(repo, commit + "^{commit}") != commit:
            raise ValueError("identity is not the exact commit object")
        entries = {}
        for record in _git(repo, "ls-tree", "-r", "-z", commit).split(b"\0"):
            if not record:
                continue
            meta, name = record.split(b"\t", 1)
            mode, kind, oid = meta.decode().split()
            entries[name.decode("utf-8")] = (mode, kind, oid)
        return cls(repo, commit, _identity(repo, commit + "^{tree}"), entries)

    def workspace(self, prefix):
        return {name[len(prefix):]: entry for name, entry in self.entries.items()
                if name.startswith(prefix)}

    def blob(self, path, prefix):
        entry = self.entries.get(prefix + path)
        if not entry or entry[0] not in ("100644", "100755") or entry[1] != "blob":
            raise ValueError(f"{path}: missing or nonregular committed input")
        return _git(self.repo, "cat-file", "blob", entry[2])

    def materialize(self, root, prefix):
        # Use raw blobs, without checkout filters or archive attributes. The
        # declaration and guidance readers only consume this data directory.
        root.mkdir()
        command = ["git", "--no-replace-objects", "-C", str(self.repo), "cat-file", "--batch"]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as reader:
            for path, (mode, kind, oid) in self.workspace(prefix).items():
                target = root / _path(path)
                if (mode not in ("100644", "100755") or kind != "blob"
                        or ".git" in path.lower().split("/")):
                    raise ValueError(f"{path}: unsafe committed input")
                object_id = oid.encode("ascii")
                reader.stdin.write(object_id + b"\n")
                reader.stdin.flush()
                header = reader.stdout.readline().split()
                if len(header) != 3 or header[:2] != [object_id, b"blob"]:
                    raise ValueError(f"{path}: missing committed blob")
                remaining = int(header[2])
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as output:
                    while remaining:
                        chunk = reader.stdout.read(min(remaining, 1024 * 1024))
                        if not chunk:
                            raise ValueError(f"{path}: incomplete committed blob")
                        output.write(chunk)
                        remaining -= len(chunk)
                if reader.stdout.read(1) != b"\n":
                    raise ValueError(f"{path}: incomplete committed blob")
            reader.stdin.close()
            if reader.wait():
                raise ValueError("could not read committed workspace inputs")


def _path(value, *, pattern=False):
    if (not isinstance(value, str) or not value
            or any(part in ("", ".", "..") for part in value.split("/"))
            or any(ord(char) < 32 or char in "\\:" for char in value)
            or (pattern and any("**" in part and part != "**" for part in value.split("/")))
            or (not pattern and any(char in value for char in "*?[]"))):
        raise ValueError(f"unsafe or ambiguous input path: {value!r}")
    return value


def _strings(value, *, patterns=False):
    if (not isinstance(value, list) or not all(isinstance(item, str) and item for item in value)
            or len(set(value)) != len(value)):
        raise ValueError("expected an array of distinct nonempty strings")
    return tuple(_path(item, pattern=True) if patterns else item for item in value)


def _matches(path, patterns):
    return any(documents.matches(path, pattern) for pattern in patterns)


def _mapped(path, patterns):
    # Broad glob groups can be selected, but a catch-all is not evidence that
    # an otherwise unknown input has a specifically declared dependency.
    return any(not any(char in pattern.split("/")[0] for char in "*?[]")
               and _matches(path, (pattern,)) for pattern in patterns)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate declaration key: {key}")
        result[key] = value
    return result


def _acyclic(graph):
    done, active = set(), set()

    def visit(name):
        if name not in graph or name in active:
            raise ValueError(f"unknown or cyclic dependency: {name}")
        if name in done:
            return
        active.add(name)
        for dependency in graph[name]:
            visit(dependency)
        active.remove(name)
        done.add(name)

    for name in graph:
        visit(name)


def _policy(raw):
    value = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(value, dict)
            or set(value) != {"version", "complete", "groups", "policy_inputs", "case_inputs"}
            or type(value["version"]) is not int or value["version"] != 1
            or value["complete"] is not True):
        raise ValueError("missing, incomplete or unsupported impact declaration")
    groups = value["groups"]
    if not isinstance(groups, dict) or not groups:
        raise ValueError("missing test-group inventory")
    for name, group in groups.items():
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name)
                or not isinstance(group, dict) or "inputs" not in group
                or set(group) - {"inputs", "depends_on", "always"}
                or type(group.get("always", False)) is not bool):
            raise ValueError(f"invalid test group: {name}")
        group["inputs"] = _strings(group["inputs"], patterns=True)
        group["depends_on"] = _strings(group.get("depends_on", []))
        if not group["inputs"] and not group.get("always", False):
            raise ValueError(f"{name}: no declared inputs")
    _acyclic({name: group["depends_on"] for name, group in groups.items()})
    case_inputs = value["case_inputs"]
    if not isinstance(case_inputs, dict) or set(case_inputs) != {"runner", "guidance", "artifacts"}:
        raise ValueError("case inputs must declare runner, guidance and artifacts")
    return (groups, _strings(value["policy_inputs"], patterns=True),
            {name: _strings(paths, patterns=True) for name, paths in case_inputs.items()})


def _control(path):
    name = Path(path).name
    # Until a reviewed code/import closure exists, implementation and common
    # environment/routing changes are full controls, not group exemptions.
    return (".github" in Path(path).parts
            or name in {"otto.toml", "otto-version.txt", "pyproject.toml", "setup.cfg",
                        "Makefile", "Dockerfile", "package.json", "package-lock.json",
                        "Pipfile", ".gitignore", ".gitattributes", ".gitmodules"}
            or name.startswith("requirements")
            or Path(path).suffix.lower() in {".py", ".sh", ".ps1", ".js", ".ts",
                                           ".toml", ".yaml", ".yml", ".lock"})


def _case_paths(entries):
    return {Path(path).stem: path for path in entries
            if Path(path).parent == CASES_DIR
            and Path(path).suffix == ".md" and Path(path).name != "README.md"}


def _inherited_case_inputs(snapshot, prefix, root, references):
    snapshot.materialize(root, prefix)
    config, _, _ = _read_validator(root).declaration()
    composed = templates.compose_selections(root, config.packs) or None
    guidance = config.skills
    resolved = {}
    result = {}
    for ref in sorted(references):
        _path(ref.partition("#")[0].removeprefix("otto:"))
        try:
            # The package is shared across the comparison. Bound overlay
            # files can change independently of the package and its pin.
            sources = _case_overlay_resolver()(
                root, guidance, ref, composed=composed, documents=resolved)
            overlays = {_path(source) for source in sources}
            for source in sorted(overlays):
                (root / source).read_text(encoding="utf-8")
            result[ref] = overlays
        except (OSError, ValueError) as exc:
            raise ValueError(f"unresolved covered inherited guidance {ref}: {exc}") from exc
    return result


def _cases(snapshot, prefix):
    entries = snapshot.workspace(prefix)
    result = {}
    with TemporaryDirectory() as directory:
        root = Path(directory)
        parsed = {}
        for name, path in sorted(_case_paths(entries).items()):
            file = root / Path(path).name
            file.write_bytes(snapshot.blob(path, prefix))
            case = parse_case(root, file)
            parsed[name] = (path, case, case.covers + ([case.brief] if case.brief else []))
        qualified = {ref for _, _, refs in parsed.values() for ref in refs if ref.startswith("otto:")}
        inherited = (_inherited_case_inputs(snapshot, prefix, root / "workspace", qualified)
                     if qualified else {})
        for name, (path, case, refs) in parsed.items():
            inputs = {path}
            for ref in refs:
                if ref in inherited:
                    inputs.update(inherited[ref])
                    continue
                target_name, separator, fragment = ref.partition("#")
                target = _path(target_name)
                entry = entries.get(target)
                if not entry or entry[0] not in ("100644", "100755"):
                    raise ValueError(f"case {name}: unresolved covered input {ref}")
                if separator:
                    if (not fragment or not target.endswith(".md")
                            or fragment not in {anchor for _, _, anchor in
                                                checks.markdown_heading_anchors(
                                                    snapshot.blob(target, prefix).decode("utf-8"))}):
                        raise ValueError(f"case {name}: unresolved covered heading {ref}")
                inputs.add(target)
            if case.after is not None and not isinstance(case.after, str):
                raise ValueError(f"case {name}: invalid after dependency")
            result[name] = (path, inputs, case.after)
    _acyclic({name: (after,) if after else () for name, (_, _, after) in result.items()})
    return result


def _mark(selected, name, reason):
    selected.setdefault(name, set()).add(reason)


def _downstream(selected, edges, label):
    # Iterate to closure, not just immediate dependents.
    while True:
        before = set(selected)
        for dependent, prerequisites in edges.items():
            for prerequisite in prerequisites:
                if prerequisite in selected:
                    _mark(selected, dependent, f"{label} {prerequisite}")
        if set(selected) == before:
            return


def _report_items(selected):
    return [{"id": name, "reasons": sorted(reasons)} for name, reasons in sorted(selected.items())]


def plan(root, base, candidate, declaration, *, registry_factory, force_full=False):
    """Describe impact at a clean exact checkout; no checks, tests or actors run.

    Missing identity/metadata returns full, even if the full inventory itself
    cannot be enumerated. The report never accepts test/shard/judge receipts.
    """
    root = Path(root).resolve()
    report = {"authoritative": False, "proof": "not-run", "mode": "full",
              "full_check_required": True, "base": base,
              "requested_candidate": candidate, "candidate": None, "candidate_tree": None,
              "base_tree": None, "workspace_prefix": None, "changes": [],
              "declaration": declaration, "policy_blobs": {}, "case_input_blobs": {},
              "checks": [], "views": [], "cases": [], "groups": [],
              "inventory_complete": False, "fallback_reasons": []}
    failures = report["fallback_reasons"]
    all_groups, all_cases, all_views = set(), set(), set()
    selected, selected_cases, selected_views = {}, {}, {}
    old = head = None
    prefix = ""
    policies = {}
    case_graphs = []
    changed = set()
    current_verified = False
    declared_views = ()
    # Resolve the current checkout separately so a missing base can still
    # name the current inventory, without pretending to have the old one.
    try:
        repo = Path(_git(root, "rev-parse", "--show-toplevel").decode().rstrip("\n")).resolve()
        relative = root.relative_to(repo)
        prefix = "" if relative == Path(".") else relative.as_posix() + "/"
        report["workspace_prefix"] = prefix
        actual = _identity(repo, "HEAD^{commit}")
        head = Snapshot.read(repo, actual)
        report["candidate"] = actual
        report["candidate_tree"] = head.tree
        if candidate is not None and candidate != actual:
            raise ValueError("requested candidate does not match checkout HEAD")
        _clean(repo, actual)
        current_verified = True
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        failures.append(f"candidate unverifiable: {exc}")
    if head is not None:
        try:
            old = Snapshot.read(head.repo, base)
            report["base_tree"] = old.tree
            _git(head.repo, "merge-base", "--is-ancestor", old.commit, head.commit)
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            failures.append(f"base missing, unverifiable or not an ancestor: {exc}")
    if old is not None and head is not None:
        for path in sorted(old.entries.keys() | head.entries.keys()):
            left, right = old.entries.get(path), head.entries.get(path)
            if left == right:
                continue
            # A rename is deliberately represented by delete + add, so neither
            # endpoint can be dropped by similarity heuristics.
            report["changes"].append({"path": path, "status":
                                      "added" if left is None else "deleted" if right is None else "modified"})
            if path.startswith(prefix):
                changed.add(path[len(prefix):])
            else:
                failures.append(f"change outside workspace: {path}")
        if not report["changes"]:
            failures.append("empty file diff cannot establish event/body impact")
    if force_full:
        failures.append("explicit full control")
    try:
        declaration = _path(declaration)
    except ValueError as exc:
        failures.append(str(exc))
        declaration = None

    for side, snapshot in (("base", old), ("candidate", head)):
        if snapshot is None:
            continue
        entries = snapshot.workspace(prefix)
        all_cases.update(_case_paths(entries))
        if any(mode not in ("100644", "100755") or kind != "blob"
               for mode, kind, _ in entries.values()):
            failures.append(f"{side}: alias or nonregular tree input")
        try:
            if declaration is None:
                raise ValueError("no valid local test-group declaration")
            raw = snapshot.blob(declaration, prefix)
            report["policy_blobs"][side] = entries[declaration][2]
            policy = _policy(raw)
            policies[side] = (raw, policy)
            all_groups.update(policy[0])
        except (OSError, ValueError, subprocess.CalledProcessError, RecursionError) as exc:
            failures.append(f"{side} group inventory: {exc}")
        try:
            case_graphs.append(_cases(snapshot, prefix))
        except (OSError, ValueError, TypeError, AttributeError,
                subprocess.CalledProcessError, RecursionError) as exc:
            failures.append(f"{side} case inventory: {exc}")

    if len(policies) == 2 and policies["base"][0] != policies["candidate"][0]:
        failures.append("selector policy changed; candidate cannot exempt itself")
    if any(_control(path) for path in changed):
        failures.append("implementation, configuration, pin or workflow control changed")
    if current_verified:
        try:
            # Do not execute check functions or view renderers. The existing
            # workspace loader and registry factories supply the metadata.
            # Changed config/implementation can change the registry itself.
            if any(_control(path) for path in changed):
                raise ValueError("registry-shaping control changed; use complete ordinary check")
            workspace = load_workspace(root, validate_registrations=False)
            registry = registry_factory(workspace, listing=True)
            ids = [entry.id for entry in registry]
            if len(set(ids)) != len(ids):
                raise ValueError("duplicate check registry ID")
            report["checks"] = [
                {"id": entry.id, "trigger": entry.trigger,
                 "reasons": ["retain complete check contract; ordinary runner decides PR applicability"]}
                for entry in registry]
            declared_views, errors = views.load_views(workspace)
            all_views.update(view.name for view in declared_views)
            if errors or len(all_views) != len(declared_views):
                raise ValueError("invalid view inventory: " + "; ".join(errors))
            views._safe_targets(root, declared_views)
            # Built-in view registration can change with README markers or
            # authored role inventory; no trusted old view registry is loaded.
            guidance = workspace.skill_config.source_root.as_posix()
            if "README.md" in changed or any(
                    guidance == "." or path == guidance or path.startswith(guidance + "/")
                    for path in changed):
                failures.append("possible change to built-in view registration")
            _clean(head.repo, head.commit)
        except (OSError, ValueError, RuntimeError, TypeError, AttributeError,
                subprocess.CalledProcessError) as exc:
            failures.append(f"registry metadata unavailable: {exc}")

    if not failures and len(policies) == 2 and old is not None and head is not None:
        groups, controls, shared_cases = policies["base"][1]
        known = old.workspace(prefix).keys() | head.workspace(prefix).keys()
        try:
            def verified(patterns):
                for pattern in patterns:
                    _path(pattern, pattern=True)
                    if not any(_matches(path, (pattern,)) for path in known):
                        raise ValueError(f"unverified dependency pattern: {pattern}")

            verified(controls)
            if any(_matches(path, controls) for path in changed):
                raise ValueError("declared selector/registry policy input changed")
            for group in groups.values():
                verified(group["inputs"])
            if all_cases and not (shared_cases["runner"] and shared_cases["guidance"]):
                raise ValueError("case runner or installed guidance provenance undeclared")
            shared = tuple(pattern for paths in shared_cases.values() for pattern in paths)
            verified(shared)
            if all_cases:
                for side, snapshot in (("base", old), ("candidate", head)):
                    entries = snapshot.workspace(prefix)
                    report["case_input_blobs"][side] = {
                        name: {path: entries[path][2] for path in sorted(entries)
                               if _matches(path, patterns)}
                        for name, patterns in shared_cases.items()}
                    for pattern in shared:
                        if not any(_matches(path, (pattern,)) for path in entries):
                            raise ValueError(f"case shared input unverified in one tree: {pattern}")
            for view in declared_views:
                _path(view.target)
                if view.target not in known or not view.sources:
                    raise ValueError(f"view {view.name}: incomplete source/target metadata")
                verified(view.sources)
            # Propagate generated destinations and case dependencies. Both
            # old and new case edges count, including removed case files.
            case_edges = {}
            for graph in case_graphs:
                for name, (_, _, after) in graph.items():
                    case_edges.setdefault(name, set()).update([after] if after else [])
            _acyclic(case_edges)
            impacted = set(changed)
            while True:
                previous = set(impacted)
                for view in declared_views:
                    for path in sorted(impacted):
                        if path == view.target or _matches(path, view.sources):
                            _mark(selected_views, view.name, f"source or target {path}")
                            impacted.add(view.target)
                for graph in case_graphs:
                    for name, (_, inputs, _) in graph.items():
                        for path in inputs & impacted:
                            _mark(selected_cases, name, f"case, cover or brief {path}")
                        for path in impacted:
                            if _matches(path, shared):
                                _mark(selected_cases, name, f"shared case input {path}")
                _downstream(selected_cases, case_edges, "downstream of")
                for graph in case_graphs:
                    impacted.update(path for name, (path, _, _) in graph.items()
                                    if name in selected_cases)
                if previous == impacted:
                    break
            for path in sorted(impacted):
                hits = [name for name, group in groups.items()
                        if _matches(path, group["inputs"])]
                if not any(not groups[name].get("always", False)
                           and _mapped(path, groups[name]["inputs"]) for name in hits):
                    raise ValueError(f"unknown or incomplete test-group mapping: {path}")
                for name in hits:
                    _mark(selected, name, f"changed or affected input {path}")
            edges = {name: group["depends_on"] for name, group in groups.items()}
            _downstream(selected, edges, "affected prerequisite")
            for name, group in groups.items():
                if group.get("always", False):
                    _mark(selected, name, "declared always (including non-file inputs)")
            while True:
                previous = set(selected)
                for name in sorted(previous):
                    for dependency in edges[name]:
                        _mark(selected, dependency, f"required by {name}")
                if previous == set(selected):
                    break
        except (ValueError, RecursionError) as exc:
            failures.append(str(exc))

    if failures:
        for inventory, selection in ((all_groups, selected), (all_views, selected_views),
                                     (all_cases, selected_cases)):
            for name in inventory:
                _mark(selection, name, "full fallback")
    else:
        report["mode"] = "affected"
        report["inventory_complete"] = True
    report["groups"] = _report_items(selected)
    report["views"] = _report_items(selected_views)
    candidate_cases = _case_paths(head.workspace(prefix)) if head else {}
    report["cases"] = [dict(item, proof="not-run",
                            present_in_candidate=item["id"] in candidate_cases)
                       for item in _report_items(selected_cases)]
    report["fallback_reasons"] = sorted(set(failures))
    return report


def add_arguments(parser):
    parser.add_argument("--base", help="exact ancestor commit; absent or unverifiable means full")
    parser.add_argument("--candidate", help="expected exact HEAD commit (defaults to observed HEAD)")
    parser.add_argument("--groups", required=True, help="committed workspace-relative JSON declaration")
    parser.add_argument("--full", action="store_true", help="describe the full control")


def run(root, args, *, registry_factory):
    print(json.dumps(plan(root, args.base, args.candidate, args.groups,
                          registry_factory=registry_factory, force_full=args.full),
                     indent=2, sort_keys=True))
    # This status describes report production only, never test success.
    return 0
