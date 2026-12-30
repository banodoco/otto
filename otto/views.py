"""Declared generated views, their sources, and stale-view diagnostics."""
from dataclasses import dataclass, field, replace
from contextlib import contextmanager
from pathlib import Path
from types import MappingProxyType
from fnmatch import fnmatchcase
import subprocess
import os
import shutil
import tempfile
import re
import html
from urllib.parse import quote
from typing import Callable


from .markdown import markdown_heading_anchors
from .outcomes import Outcome, Refused

#: The guidance pack's readers, declared at import (§2 forbids ``engine`` from
#: importing ``packs``).  See :func:`register_document_discovery` and
#: :func:`register_role_sections`.
_DOCUMENT_DISCOVERY = None
_ROLE_SECTIONS = None


def register_document_discovery(reader) -> None:
    """Declare the guidance pack reader that discovers an authored document set."""
    global _DOCUMENT_DISCOVERY
    _DOCUMENT_DISCOVERY = reader


def register_role_sections(reader) -> None:
    """Declare the guidance pack renderer for one role's workstream sections."""
    global _ROLE_SECTIONS
    _ROLE_SECTIONS = reader


def _guidance_readers():
    if _DOCUMENT_DISCOVERY is None or _ROLE_SECTIONS is None:
        # The composition root publishes this activator; run it on first use so a
        # process that entered through ``otto.bootstrap`` reads the pack's
        # readers instead of an unfilled seam.
        from .core.engine_seams import activate
        activate("guidance")
    if _DOCUMENT_DISCOVERY is None or _ROLE_SECTIONS is None:
        raise RuntimeError("no guidance readers are registered; "
                           "call otto.bootstrap.composition.compose() first")
    return _DOCUMENT_DISCOVERY, _ROLE_SECTIONS


#: The boards pack's turn-1 inbox renderers, declared at import (§2 forbids a
#: pack importing a *sibling* pack, and the inbox block's caller,
#: ``otto.runtime.brief``, is the ``runtime`` pack).  See
#: :func:`register_inbox_view`.
_INBOX_RENDERERS = None


def register_inbox_view(view, render) -> None:
    """Declare the boards pack's inbox projection and its renderer."""
    global _INBOX_RENDERERS
    _INBOX_RENDERERS = (view, render)


def inbox_renderers():
    """The declared ``(inbox_view, render_inbox)`` pair, composed on first use."""
    if _INBOX_RENDERERS is None:
        # The composition root publishes this activator; run it on first use.
        from .core.engine_seams import activate
        activate("boards")
    if _INBOX_RENDERERS is None:
        raise RuntimeError("no inbox renderers are registered; "
                           "call otto.bootstrap.composition.compose() first")
    return _INBOX_RENDERERS


@dataclass(frozen=True)
class View:
    name: str
    sources: tuple[str, ...]
    target: str
    render: Callable[[Path], str]
    region: str | None = None
    marker_prefix: str | None = None
    # Opt-in for automatically registered whole-file views, where the view
    # declaration itself does not establish custody of an existing destination.
    require_owned_target: bool = False
    # An opted-in registry carries its already-loaded provider into direct sync.
    _workspace: object = field(default=None, repr=False, compare=False)

    @property
    def _marker_prefix(self) -> str:
        return "<!-- Generated view: " if self.marker_prefix is None else self.marker_prefix

    @property
    def marker(self) -> str:
        return f"{self._marker_prefix}{self.name}; sources: {', '.join(self.sources)}. Do not edit. -->"


def _with_marker(view: View, content: str) -> str:
    if isinstance(view.region, str) and view.region.startswith("block:"):
        name = view.region.removeprefix("block:")
        regions = block_regions(content, view.target)
        if ("block", name) not in regions:
            raise ValueError(f"view {view.name}: {view.target} must contain one <!-- block:{name}:start --> and one <!-- block:{name}:end --> line; restore them")
        _, body_start, body_end, _ = regions[("block", name)]
        body = content[body_start:body_end]
        if view.marker in body:
            return content
        generated = "\n".join(line for line in body.strip("\n").splitlines() if not line.startswith(view._marker_prefix))
        return content[:body_start] + "\n" + view.marker + "\n" + generated + "\n" + content[body_end:]
    if view.region:
        region = view.region
        start = f"<!-- {region}:start -->"
        end = f"<!-- {region}:end -->"
        if content.count(start) != 1 or content.count(end) != 1:
            raise ValueError(f"view {view.name}: target must contain exactly one {start} line and one {end} line; restore them in {view.target}")
        if content.count(view.marker) == 1:
            return content
        before, rest = content.split(start, 1)
        _, after = rest.split(end, 1)
        generated = rest.split(end, 1)[0].lstrip("\n").rstrip("\n")
        generated = "\n".join(line for line in generated.splitlines() if not line.startswith(view._marker_prefix))
        return before + start + "\n" + view.marker + "\n" + generated + "\n" + end + after
    if content.startswith(view.marker + "\n"):
        return content
    if content.startswith(view._marker_prefix):
        content = content.split("\n", 1)[1]
    return view.marker + "\n" + content


def expected(view: View, root: Path) -> str:
    return _with_marker(view, view.render(root))


def touched(view: View, root: Path, base: str) -> bool:
    """Compare the generated part at the merge base with the working tree."""
    root = root.resolve()
    try:
        merge_base = subprocess.check_output(
            ["git", "merge-base", base, "HEAD"], cwd=root, text=True,
            stderr=subprocess.PIPE).strip()
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"view {view.name}: cannot find merge base for {base}: {exc}") from exc

    def region_content(text: str, revision: str, *, baseline: bool = False) -> str | None:
        if not view.region:
            return text
        if isinstance(view.region, str) and view.region.startswith("block:"):
            try:
                found = block_regions(text, view.target).get(("block", view.region.removeprefix("block:")))
            except ValueError:
                found = None
            if found is None and not baseline:
                raise ValueError(f"view {view.name}: {view.target} must contain one {view.region} marker pair ({revision})")
            return None if found is None else text[found[1]:found[2]]
        region = view.region
        start = f"<!-- {region}:start -->"
        end = f"<!-- {region}:end -->"
        if text.count(start) != 1 or text.count(end) != 1:
            if baseline:
                return None
            raise ValueError(f"view {view.name}: {view.target} must contain exactly one {start} and {end} marker pair ({revision})")
        before, remainder = text.split(start, 1)
        content, after = remainder.split(end, 1)
        if after.find(start) >= 0 or before.find(end) >= 0:
            if baseline:
                return None
            raise ValueError(f"view {view.name}: invalid {region} marker order in {view.target} ({revision})")
        return content

    try:
        baseline = subprocess.check_output(
            ["git", "show", f"{merge_base}:{view.target}"], cwd=root,
            stderr=subprocess.PIPE).decode("utf-8")
    except subprocess.CalledProcessError:
        baseline = None
    try:
        current = (root / view.target).read_text(encoding="utf-8")
    except FileNotFoundError:
        current = None
    if baseline is None or current is None:
        if current is not None:
            # Validate a present region even when the target is new.
            region_content(current, "working tree")
        return baseline != current
    baseline_content = region_content(baseline, merge_base, baseline=True)
    current_content = region_content(current, "working tree")
    return baseline_content is None or baseline_content != current_content


def check_view(view: View, root: Path, hint: str = "regenerate the view", *,
               generic: bool = False) -> list[str]:
    try:
        actual = (root / view.target).read_text(encoding="utf-8")
        wanted = expected(view, root)
        if actual != wanted:
            return [f"view {view.name}: the generated part of {view.target} does not match its sources; "
                    f"edit {', '.join(view.sources)} instead and undo your change to that part; " +
                    (f"then {hint}" if generic else "it refreshes itself on main after merge")]
    except ValueError as exc:
        detail = str(exc).removeprefix(f"view {view.name}: ")
        return [f"view {view.name}: cannot check {view.target}: {detail}; "
                f"then {hint}"]
    except (OSError, subprocess.CalledProcessError) as exc:
        return [f"view {view.name}: cannot check {view.target}: {exc}; "
                f"{view.target} is generated from {', '.join(view.sources)}, so fix any error there, "
                f"then {hint}"]
    return []


def check(root: Path, declarations=()) -> list[str]:
    declared, errors = views_for(root, declarations)
    return [*errors, *(message for view in declared for message in check_view(view, root))]


def _require_owned_target(view: View, target: Path) -> None:
    """An exact first-line marker is an explicit ownership declaration.

    Neither the destination name nor equality with the rendered body establishes
    ownership. Never insert this marker into an existing unselected file. Any
    conversion is a separate, reviewed edit by the workspace owner.
    """
    if not view.require_owned_target or not target.exists():
        return
    marker = view.marker.encode("utf-8")
    if target.is_file():
        with target.open("rb") as stream:
            first = stream.readline(len(marker) + 3)
        if first.removesuffix(b"\n").removesuffix(b"\r") == marker:
            return
    raise ValueError(
        f"view {view.name}: refusing existing target {view.target} without its "
        "explicit generated-view ownership marker; preserve or relocate the authored "
        "file, or explicitly review and select it for generation by adding this "
        f"first-line marker: {view.marker}"
    )


def _safe_targets(root: Path, declared) -> list[Path]:
    targets = []
    for view in declared:
        target_name = Path(view.target)
        if target_name.is_absolute() or ".." in target_name.parts:
            raise ValueError(f"view {view.name}: unsafe target outside repository: {view.target}")
        target = root / target_name
        current = target
        while current != root and current != current.parent:
            if current.is_symlink():
                raise ValueError(f"view {view.name}: target path contains symlink: {view.target}")
            current = current.parent
        if not target.resolve().is_relative_to(root):
            raise ValueError(f"view {view.name}: target outside repository: {view.target}")
        targets.append(target)

    # Check every protected destination before rendering or writing ANY view.
    # An adapter must not also claim a protected whole-file target (including
    # equivalent relative spellings); ordinary region sharing is unaffected.
    for view, target in zip(declared, targets):
        if view.require_owned_target:
            if view.region is not None or targets.count(target) != 1:
                raise ValueError(f"view {view.name}: protected whole-file target "
                                 f"{view.target} must have exactly one view")
            _require_owned_target(view, target)

    return targets


def _sync_targets(root, declared, targets, *, before_write=None):
    """The ordinary target writer; optionally witness a generated region edit."""
    changed = []
    changed_targets = set()
    for view, target in zip(declared, targets):
        try:
            content = expected(view, root)
        except FileNotFoundError as exc:
            if before_write is None:
                raise
            raise ViewDependencyError(
                f"view {view.name}: cannot settle {view.target} in declaration order "
                f"(missing dependency: {exc})") from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        if view.require_owned_target and not target.exists():
            if before_write is not None:
                before_write(view, target, None, content)
            # Do not silently overwrite a file created after preflight.
            with target.open("x", encoding="utf-8") as stream:
                stream.write(content)
        else:
            _require_owned_target(view, target)
            previous = target.read_text(encoding="utf-8") if target.exists() else None
            if previous == content:
                continue
            if before_write is not None:
                before_write(view, target, previous, content)
            if before_write is None:
                target.write_text(content, encoding="utf-8")
            else:
                # The opted-in source guard proved exact encoded bytes.
                target.write_bytes(content.encode("utf-8"))
        if view.target not in changed_targets:
            changed.append(view.target)
            changed_targets.add(view.target)
    return changed


def _region_relocation(view, path, before, after):
    """Map unchanged authored lines by the exact generated-body replacement.

    No fuzzy text matching: repeated row/header text is immaterial. The
    prefix and suffix outside the one registered region must be unchanged,
    and a tracked occurrence inside its replaced body cannot be relocated.
    """
    def body(text):
        if view.region.startswith("block:"):
            _, start, end, _ = block_regions(text, path)[
                ("block", view.region.removeprefix("block:"))]
            return start, end
        start = f"<!-- {view.region}:start -->"
        end = f"<!-- {view.region}:end -->"
        if text.count(start) != 1 or text.count(end) != 1:
            raise ValueError(f"{path}: view {view.name} needs one generated region")
        first = text.index(start) + len(start)
        last = text.index(end)
        if first > last:
            raise ValueError(f"{path}: view {view.name} has reversed region markers")
        return first, last

    if before is None or view.region is None:
        raise ValueError(f"{path}: view {view.name} cannot replace an authored source "
                         "without a registered generated region")
    try:
        start, end = body(before)
        new_start, new_end = body(after)
    except KeyError as exc:
        raise ValueError(f"{path}: view {view.name} lost its generated region") from exc
    if before[:start] != after[:new_start] or before[end:] != after[new_end:]:
        raise ValueError(f"{path}: view {view.name} changed bytes outside its generated region")

    def lines(text):
        offset = 0
        for number, line in enumerate(text.splitlines(keepends=True), 1):
            yield number, offset, line
            offset += len(line)

    final = {offset: (number, line) for number, offset, line in lines(after)}
    mapped = {}
    for number, offset, line in lines(before):
        if offset + len(line) <= start:
            new_offset = offset
        elif offset >= end:
            new_offset = offset + new_end - end
        else:
            continue
        if new_offset in final and final[new_offset][1] == line:
            mapped[number] = final[new_offset][0]

    def relocate(line):
        if line not in mapped:
            raise ValueError(f"{path}:{line}: view {view.name} would change an authored "
                             "occurrence inside its generated region")
        return mapped[line]

    return relocate


class ViewDependencyError(ValueError):
    """Ordinary render order cannot settle this generated layout/content."""


def _require_settled_views(root, declared, phase):
    """Read-only consistency guard; do not silently repair a dependency cycle.

    Compare against the same snapshot used for the pass. A non-coordinate
    dependency that is stale even with that snapshot is not a justification
    for an extra generation pass.
    """
    for view in declared:
        errors = check_view(view, root, generic=True)
        if errors:
            raise ViewDependencyError(
                f"view {view.name}: cannot settle {view.target} in declaration order "
                f"({phase}): {'; '.join(errors)}")


def _matches_source_pattern(parts, pattern):
    """Conservative path-only preflight; actual membership uses discovery."""
    if not pattern:
        return not parts
    if pattern[0] == "**":
        return (_matches_source_pattern(parts, pattern[1:])
                or bool(parts) and _matches_source_pattern(parts[1:], pattern))
    return (bool(parts) and fnmatchcase(parts[0], pattern[0])
            and _matches_source_pattern(parts[1:], pattern[1:]))


def _could_be_source(workspace, target):
    for kind in workspace.record_kinds:
        directory = workspace.paths[kind.root]
        if not target.is_relative_to(directory):
            continue
        parts = target.relative_to(directory).parts
        for pattern in kind.files:
            components = tuple(p for p in pattern.split("/") if p not in {"", "."})
            if _matches_source_pattern(parts, components):
                return True
    return False


def _require_source_membership(workspace):
    # Reuse the frozen discovery rules, not the record loader, module importer
    # or field/table evaluator. This catches newly admitted physical aliases
    # as well as ordinary lexical matches.
    from .config import _read_validator
    try:
        validator = _read_validator(workspace.root)
        _, authored, _ = validator.declaration()
        actual = validator.discover(workspace.record_kinds, authored)
    except (OSError, ValueError) as exc:
        raise ViewDependencyError(f"cannot settle final authored source membership: {exc}") from exc
    if actual != workspace.sources:
        raise ViewDependencyError("generated targets changed authored source membership")


def _require_input_versions(root, reads, phase):
    """Refuse a witness whose captured file bytes do not describe this root."""
    from .core.inputs import workspace_input_digest
    for path, versions in sorted(reads.items()):
        if versions != {workspace_input_digest(root / path)}:
            raise ViewDependencyError(
                f"{path}: cannot settle {phase}: captured input changed since it was read")


def _view_signature(view):
    return (view.name, view.sources, view.target, view.region,
            view.marker_prefix, view.require_owned_target)


def _paths_alias(target, other):
    if target.resolve() == other.resolve():
        return True
    return target.exists() and other.exists() and target.samefile(other)


def _require_target_transition(workspace, target, sources):
    """Retain the real authored/generated ownership and physical-alias guards."""
    root = workspace.root
    path = target.relative_to(root).as_posix()
    protected = (root / "otto.toml", root / workspace.config.adapters.module)
    if any(_paths_alias(target, other) for other in protected):
        raise ViewDependencyError(f"{path}: cannot rewrite the bound workspace declaration or adapter")
    if any(path != name and _paths_alias(target, root / name) for name in sources):
        raise ViewDependencyError(f"{path}: generated target aliases an authored source")
    if path not in sources and _could_be_source(workspace, target):
        raise ViewDependencyError(f"{path}: generated target would change authored source membership")


def _rebind_registered_views(workspace, current):
    """Recreate closures against this layout, not a new module or evaluation."""
    try:
        rebound, errors = load_views(workspace)
        if errors:
            raise ValueError("; ".join(errors))
        if [_view_signature(v) for v in rebound] != [_view_signature(v) for v in current]:
            raise ValueError("registered view targets changed during source settlement")
        _safe_targets(workspace.root, rebound)
    except (OSError, ValueError) as exc:
        raise ViewDependencyError(f"cannot settle final view registration: {exc}") from exc
    return rebound


def _sync_declared_sources(workspace, declared, targets, provider):
    """Keep the ordinary content order, then settle source coordinates.

    The first pass is the existing ordered writer, also witnessing exact
    source-region changes. Its coordinates are provisional until the layout
    settles. If they moved, rebind to one coordinate-rebased immutable
    snapshot and refresh in the SAME order, not source-first order. Refuse
    unsettled dependencies/layout instead of iterating arbitrary renderers.
    """
    root = workspace.root
    provider.verified_batch()
    sources = provider.authored_paths()

    def fresh_registry(current):
        return _rebind_registered_views(workspace, current)

    def witness(current, phase):
        # Re-registering an existing module cannot refresh values it captured
        # at initialization. Compare the observed byte versions themselves;
        # never reload that module (or its declarations/gates) to mask drift.
        _require_input_versions(root, workspace._adapter_input_reads,
                                phase + " adapter initialization")
        _require_settled_views(root, current, phase)
        # Opted-in direct calls are subject to the same registered witness.
        # An arbitrary unregistered declaration set has no fresh registration
        # counterpart and is explicitly refused rather than silently settled.
        rebound = fresh_registry(current)
        # Registration may retain inputs in module state (for example an
        # lru_cache). A later factory invocation need not read them again.
        # Keep all observed registration versions, not just the latest call.
        _require_input_versions(root, workspace._registration_input_reads,
                                phase + " registration inputs")
        _require_settled_views(root, rebound, phase + " registration witness")

    def sync_ordered(current, *, final=False):
        edits = []

        def before_write(view, target, previous, content):
            path = target.relative_to(root).as_posix()
            _require_target_transition(workspace, target, sources)
            if path not in sources:
                return
            # read_text normalizes CRLF (and bare CR). Never certify those
            # normalized characters as the actual unchanged outside bytes.
            if (previous is not None
                    and target.read_bytes() != previous.encode("utf-8")) or "\r" in content:
                raise ViewDependencyError(f"{path}: cannot prove exact outside-region bytes")
            edits.append((path, _region_relocation(view, path, previous, content)))
            moved = provider.validate_source_edit(path, previous, content, edits)
            if final and moved:
                raise ViewDependencyError(
                    f"{path}: generated region {view.name} would move authored "
                    "locations again after final rebinding")

        changed = _sync_targets(root, current, targets, before_write=before_write)
        _require_source_membership(workspace)
        # Re-register against the provisional coordinates after the ordered
        # writes, but before authorizing a coordinate refresh. A captured
        # content dependency cannot be accidentally repaired by rebinding.
        provisional = (None if final else
                       lambda: witness(current, "provisional layout"))
        return changed, provider.apply_relocation(edits, provisional_witness=provisional)

    changed, moved = sync_ordered(declared)
    if moved:
        declared = fresh_registry(declared)
        targets = _safe_targets(root, declared)
        refreshed, _ = sync_ordered(declared, final=True)
        changed.extend(refreshed)

    provider.verify_current()
    witness(declared, "final layout")
    return list(dict.fromkeys(view.target for view in declared if view.target in changed))


@contextmanager
def _candidate_workspace(workspace, provider, root):
    """Temporarily bind the already evaluated workspace to a private layout.

    No adapter/module/declaration/identity reload and no gate evaluation.
    Existing closures retain the very same workspace and canonical batch.
    Only the filesystem roots of that snapshot are rebound for planning.
    """
    original, config = workspace.root, workspace.config
    paths = MappingProxyType({
        name: root / path.relative_to(original) for name, path in config.paths.items()})
    candidate_config = replace(config, paths=paths)
    boundary = provider.boundary
    reader = provider._reader if boundary is not None else None
    boundary_root = boundary.root if boundary is not None else None
    reader_root = reader.root if reader is not None else None
    real_findings = provider.certified_findings()
    module = workspace._module
    original_file = getattr(module, "__file__", None)
    if original_file is None:
        raise ViewDependencyError("cannot settle private layout without adapter file provenance")
    try:
        candidate_file = str(root / Path(original_file).resolve().relative_to(original))
    except (OSError, RuntimeError, ValueError) as exc:
        raise ViewDependencyError(
            "cannot settle private layout outside the loaded adapter's workspace") from exc
    object.__setattr__(workspace, "root", root)
    object.__setattr__(workspace, "config", candidate_config)
    try:
        # The existing module's globals are also the live renderer globals.
        # Rebind its file anchor during certification, including factory
        # calls that capture a path and renderers that resolve it on demand.
        # Never execute its initialization again or discard retained inputs.
        module.__file__ = candidate_file
        if boundary is not None:
            object.__setattr__(boundary, "root", root)
            reader.root = root
        yield
    finally:
        module.__file__ = original_file
        if boundary is not None:
            object.__setattr__(boundary, "root", boundary_root)
            reader.root = reader_root
        object.__setattr__(workspace, "config", config)
        object.__setattr__(workspace, "root", original)
        # Certification inside the private candidate is not publication.
        # Keep the real-root diagnostic snapshot on every planning exit.
        provider._certified_findings = real_findings


def _sync_gate_sensitive_layout(workspace, declared, targets, provider):
    """Plan a C12-sensitive layout before publishing *any* workspace output.

    Only generation that may move an uncertified governed occurrence uses
    this private candidate. Run the existing ordered writer and bounded
    coordinate refresh there; a located gate refusal leaves the real
    workspace entirely untouched. Publish only the already certified target
    bytes, not a copied tree, and never roll back real files. Unrelated
    dependency/I/O refusals on the ordinary path retain their old semantics.
    """
    from .core.inputs import capture_workspace_inputs, workspace_input_digest
    root = workspace.root
    sources = provider.authored_paths()
    # Protect the real source/target snapshot as well as the candidate's.
    watched = sources | {target.relative_to(root).as_posix() for target in targets}
    versions = {path: {workspace_input_digest(root / path)} for path in watched}
    if Path(tempfile.gettempdir()).resolve().is_relative_to(root):
        raise ViewDependencyError("cannot settle gate-sensitive layout outside the workspace")
    with tempfile.TemporaryDirectory(prefix="otto-view-layout-") as directory:
        candidate = Path(directory).resolve() / "workspace"
        # Keep all ordinary renderer inputs and relative paths available.
        # Symlinks are copied as links, never followed into another tree.
        shutil.copytree(root, candidate, symlinks=True)
        for link in candidate.rglob("*"):
            if not link.is_symlink():
                continue
            destination = Path(os.readlink(link))
            if destination.is_absolute() and destination.is_relative_to(root):
                link.unlink()
                link.symlink_to(candidate / destination.relative_to(root))
        _require_input_versions(candidate, versions, "candidate source snapshot")
        # A renderer that uses a captured absolute original path instead of
        # the bound root may read an older generated dependency. Record those
        # actual reads and refuse before publication if their bytes differ.
        with capture_workspace_inputs(root) as outside_reads:
            with _candidate_workspace(workspace, provider, candidate):
                # The initial closures may have captured paths under the
                # real root. Bind live path readers before the ordered
                # producer/consumer pass, using this same loaded adapter
                # and batch; do not clear retained content-read evidence.
                staged = _rebind_registered_views(workspace, declared)
                staged_targets = _safe_targets(candidate, staged)
                changed = _sync_declared_sources(
                    workspace, staged, staged_targets, provider)
                candidate_findings = provider.certified_findings()
        _require_input_versions(candidate, outside_reads, "candidate dependency")
        _require_input_versions(root, versions, "prepublication source snapshot")
        targets = _safe_targets(root, declared)
        planned = {}
        for view, target in zip(declared, targets):
            if view.target not in changed or target in planned:
                continue
            # Recheck real aliases (including hardlinks that the copy does
            # not retain), source membership and ownership before ANY write.
            _require_target_transition(workspace, target, sources)
            data = (candidate / target.relative_to(root)).read_bytes()
            if str(candidate).encode("utf-8") in data:
                raise ViewDependencyError(
                    f"{view.target}: cannot settle a renderer that publishes the private layout root")
            if target.is_file() and target.read_bytes() == data:
                continue
            planned[target] = (view, data)
        # All C12 source transitions in both ordered passes have now been
        # checked. Do not rerender/revalidate a source while publishing.
        for target, (view, data) in planned.items():
            _require_owned_target(view, target)
            target.parent.mkdir(parents=True, exist_ok=True)
            if view.require_owned_target and not target.exists():
                with target.open("xb") as stream:
                    stream.write(data)
            else:
                target.write_bytes(data)
        provider.verify_current()
        _require_source_membership(workspace)
        # These are now the certified real target/source bytes. Later
        # registration or content refusal must report their provenance.
        provider._certified_findings = candidate_findings
        _require_input_versions(root, workspace._adapter_input_reads,
                                "published adapter initialization")
        registered = _rebind_registered_views(workspace, declared)
        _require_input_versions(root, workspace._registration_input_reads,
                                "published registration inputs")
        _require_settled_views(root, registered, "published layout")
        return list(dict.fromkeys(view.target for view, target in zip(declared, targets)
                                  if target in planned))


def sync(root: Path, declarations=(), *, workspace=None) -> list[str]:
    root = root.resolve()
    declared, errors = views_for(root, declarations)
    if errors:
        raise ValueError("shared blocks: " + "; ".join(errors))
    targets = _safe_targets(root, declared)
    bound = [view._workspace for view in declared if view._workspace is not None]
    if bound:
        if workspace is None:
            workspace = bound[0]
        if any(other is not workspace for other in bound):
            raise ViewDependencyError("registered views belong to a different workspace snapshot")
    provider = getattr(workspace, "_declared_provider", None)
    if provider is not None:
        if workspace.root != root:
            raise ViewDependencyError("registered views belong to a different workspace root")
        try:
            # The stronger prepublication obligation belongs to C12, not
            # general generation. If a target can change an uncertified
            # row/owner coordinate, certify the entire layout before writes.
            guarded = provider.uncertified_coordinate_paths()
            if any(_paths_alias(target, root / path)
                   for target in targets for path in guarded):
                return _sync_gate_sensitive_layout(workspace, declared, targets, provider)
            return _sync_declared_sources(workspace, declared, targets, provider)
        except (OSError, ValueError) as exc:
            # Earlier writes need not roll back, but a failed settlement
            # must not subsequently serve the now-unsettled old snapshot.
            provider._failure = exc
            raise
    return _sync_targets(root, declared, targets)


def plan(target) -> Outcome:
    """Plan a workspace's views — the public Documents seam (P1-4).

    ``target`` is a workspace root or an already resolved ``Workspace``.
    Returns an ``Outcome`` whose ``values`` carry the planned ``views``
    (``name``, ``target``, ``region``) and the non-fatal ``errors``; a
    resolution or registration failure is refused on the one ``P1-0b``
    channel rather than raised as a bare ``ValueError``.
    """
    workspace = target
    if isinstance(target, (str, Path)):
        from .config import resolve
        resolution = resolve(target)
        if not resolution.ok:
            return resolution
        workspace = resolution.values["workspace"]
    try:
        views, errors = load_views(workspace)
    except Refused as refusal:
        return Outcome.from_refused(refusal)
    except ValueError as exc:
        return Outcome.refused("unresolved-binding", str(exc))
    return Outcome.resolved(
        views=tuple({"name": view.name, "target": view.target, "region": view.region}
                    for view in views),
        errors=tuple(errors),
    )


def rebase_links(value: str, from_dir: Path, to_dir: Path) -> str:
    """Re-base relative Markdown link targets between source directories."""
    def replace(match):
        target = match.group(2)
        if re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|/|#)", target, re.I):
            return match.group(0)
        path, sep, fragment = target.partition("#")
        relative = os.path.relpath(from_dir / path, to_dir)
        return f"[{match.group(1)}]({relative}{sep}{fragment})"
    return re.sub(r"(?<!!)\[([^]\n]+)\]\(([^)\n]+)\)", replace, value)


BLOCK_MARKER = re.compile(r"(?m)^<!-- (block-source|block):([a-z0-9-]+):(start|end) -->[ \t]*$")


def _blank_fences(text: str) -> str:
    """Blank fenced code (``` or ~~~) with spaces, keeping every offset and newline."""
    if "```" not in text and "~~~" not in text:
        return text
    # Use the record reader's fence rules, including a longer closing fence
    # and examples left open through EOF.
    from .records import live_lines
    return "".join(line if live else re.sub(r"[^\r\n]", " ", line)
                   for line, live in zip(text.splitlines(keepends=True), live_lines(text)))


def block_regions(text: str, path: str) -> dict[tuple[str, str], tuple[int, int, int, int]]:
    """Return {(kind, name): (start marker begin, body begin, body end, end marker end)} offsets in `text`.

    Markers inside code fences are ignored. Unpaired or repeated markers are an error.
    """
    seen: dict[tuple[str, str], list[tuple[str, int, int]]] = {}
    for hit in BLOCK_MARKER.finditer(_blank_fences(text)):
        seen.setdefault((hit.group(1), hit.group(2)), []).append((hit.group(3), hit.start(), hit.end()))
    regions = {}
    for (kind, name), marks in seen.items():
        if [edge for edge, _, _ in marks] != ["start", "end"]:
            raise ValueError(f"{path}: {kind}:{name} needs exactly one start marker followed by one end marker "
                             f"(found {', '.join(edge for edge, _, _ in marks)}); fix the markers")
        regions[(kind, name)] = (marks[0][1], marks[0][2], marks[1][1], marks[1][2])
    return regions


#: Deprecated alias retained for pre-publish workspaces whose adapters still
#: reach the private name. Otto's own modules use ``block_regions``; a consumer
#: migrates on its own adoption. Remove once no workspace reaches it.
_block_regions = block_regions


def _owner_body(text: str, name: str, path: str) -> tuple[str, str, str]:
    """Return the owner's body, its nearest heading title and that heading's anchor."""
    begin, body_start, body_end, _ = block_regions(text, path)[("block-source", name)]
    body = text[body_start:body_end].strip("\n")
    headings = markdown_heading_anchors(text[:begin])
    if not headings:
        return body, "", ""
    _, title, anchor = headings[-1]
    return body, re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", title).replace("`", ""), anchor


def _render_block(root: Path, name: str, owner: str, target: str) -> str:
    body, title, anchor = _owner_body((root / owner).read_text(encoding="utf-8"), name, owner)
    owner_dir, target_dir = Path(owner).parent, Path(target).parent
    # A same-file #anchor link must keep pointing at the owner once copied elsewhere.
    body = re.sub(r"(?<!!)(\[[^\]\n]+\])\(#([^)\n]*)\)", lambda hit: f"{hit.group(1)}({Path(owner).name}#{hit.group(2)})", body)
    body = rebase_links(body, owner_dir, target_dir)
    link = os.path.relpath(owner, target_dir)
    link = f"{link}#{anchor}" if anchor else link
    note = f"*From [{title or Path(owner).name}]({link}); edit it there.*"
    text = (root / target).read_text(encoding="utf-8")
    regions = block_regions(text, target)
    if ("block", name) not in regions:
        raise ValueError(f"view block-{name}-{target}: {target} must contain one <!-- block:{name}:start --> and one <!-- block:{name}:end --> line; restore them")
    _, body_start, body_end, _ = regions[("block", name)]
    return text[:body_start] + "\n" + body + "\n\n" + note + "\n" + text[body_end:]


def views_for(root: Path, declarations=()) -> tuple[tuple[View, ...], list[str]]:
    """Return the workspace-provided view declarations."""
    return tuple(declarations), []


def _index_parts(text: str, target: str, region: str) -> tuple[str, str]:
    start, end = f"<!-- {region}:start -->", f"<!-- {region}:end -->"
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) > text.index(end):
        raise ValueError(f"{target}: expected exactly one ordered {start} and {end} pair")
    before, rest = text.split(start, 1)
    _, after = rest.split(end, 1)
    return before, after



def workstream_index_views(root: Path, config, *, marker_prefix: str | None = None,
                           required: bool = False,
                           composed=None) -> tuple[tuple[View, ...], list[str]]:
    """Use one selector for role sections and the existing PR #53 indexes.

    Only authored targets in this workspace are ever written. Installed roles
    expose the same sections through guidance show and generated skills.
    """
    discover_documents, role_sections = _guidance_readers()

    root = Path(root).resolve()
    source = root / config.source_root
    catalog = source / "README.md"
    legacy = ("workstreams", "shared-workstreams")
    modern = ("your-workstreams", "also-binds-you", "settings-you-use")

    def contains(text, region):
        return (f"<!-- {region}:start -->" in text
                or f"<!-- {region}:end -->" in text)

    try:
        # Keep PR #53's preflight: never use a symlink to discover targets.
        if any(path.is_symlink() for path in (source, *source.parents)
               if path != root and path.is_relative_to(root)):
            raise ValueError(f"{config.source_root.as_posix()}/ must be a real directory")
        role_dir = source / "roles"
        if role_dir.is_symlink():
            raise ValueError(f"{role_dir.relative_to(root)} must be a real directory")
        candidates = (catalog, *sorted(role_dir.glob("*.md")))
        texts = {path: _blank_fences(path.read_text(encoding="utf-8"))
                 for path in candidates if path.is_file() and not path.is_symlink()}
        legacy_on = required or any(contains(text, region)
                                    for text in texts.values() for region in legacy)
        if not legacy_on and not any(contains(text, region)
                                     for text in texts.values() for region in modern):
            return (), []
        documents = discover_documents(root, config, composed=composed)
        roles = tuple(doc for doc in documents if doc.kind == "role"
                      and doc.root == root and doc.source_root == config.source_root)
        shared_folders = (Path("workstreams"), Path("shared/workstreams"))

        def render(root: Path, target: str, role: str | None, region: str) -> str:
            root = root.resolve()
            before, after = _index_parts((root / target).read_text(encoding="utf-8"),
                                         target, region)
            def link(doc):
                if doc.root == root:
                    return quote(Path(os.path.relpath(doc.path, (root / target).parent)).as_posix(), safe="/")
                # A workspace cannot link by a host-specific installed path.
                return quote(doc.canonical_id, safe=":/-._~")
            sections = role_sections(role, discover_documents(root, config, composed=composed),
                                     link=link, root=root)
            content = sections[region] or ("None." if region in modern else "")
            return (before + f"<!-- {region}:start -->\n" + content
                    + f"\n<!-- {region}:end -->" + after)

        def declaration(name: str, target: Path, folders: tuple[Path, ...],
                        role: str | None, region: str) -> View:
            target_name = target.as_posix()
            # Advertise only folders this workspace actually authors. A
            # nested-only repository (roles/<role>/workstreams/) never creates
            # the flat ``workstreams`` directory, so listing it would claim
            # ownership of sources that cannot exist and break affected-mode
            # regeneration.
            sources = tuple((config.source_root / folder / "*.md").as_posix()
                            for folder in folders
                            if (root / config.source_root / folder).is_dir())
            return View(name, sources,
                        target_name,
                        lambda root: render(root, target_name, role, region),
                        region, marker_prefix=marker_prefix)

        views = []
        if legacy_on:
            for doc in roles:
                target = config.source_root / doc.relative
                role = doc.relative.stem
                views.append(declaration(f"workstream-index-{role}", target,
                                         (doc.relative.with_suffix(""),), role, "workstreams"))
            for doc in roles:
                target = config.source_root / doc.relative
                role = doc.relative.stem
                views.append(declaration(f"shared-workstream-index-{role}", target,
                                         shared_folders, role, "shared-workstreams"))
            views.append(declaration("shared-workstream-index", config.source_root / "README.md",
                                     shared_folders, None, "shared-workstreams"))
        for doc in roles:
            target = config.source_root / doc.relative
            role = doc.relative.stem
            live = texts.get(root / target, "")
            if any(contains(live, region) for region in modern):
                for region in modern:
                    views.append(declaration(f"{region}-{role}", target,
                                             (Path("."), doc.relative.with_suffix(""), *shared_folders),
                                             role, region))
        errors = []
        for view in views:
            try:
                path = root / view.target
                if path.is_symlink() or not path.is_file():
                    raise ValueError(f"{view.target}: index target must be an authored regular file")
                text = path.read_text(encoding="utf-8")
                _index_parts(_blank_fences(text), view.target, view.region)
                _index_parts(text, view.target, view.region)
            except (OSError, UnicodeError, ValueError) as exc:
                errors.append(str(exc))
        return tuple(views), errors
    except (OSError, UnicodeError, ValueError) as exc:
        return (), [f"agent indexes: {exc}"]


def _now_label(value: str) -> str:
    """Keep authored labels readable without embedding their Markdown or HTML."""
    escaped = html.escape(value, quote=False)
    return "".join(f"&#{ord(char)};" if char in "[]()*_~`\\|#" else char
                   for char in escaped)


# The one neutral decision row (LS-1). A row may bind its actor, the card,
# phase or scope it holds (``blocks``) and its ``status`` in one leading
# directive::
#
#     - [ ] [actor: <role>, blocks: <target>, status: <status>] <the decision>
#
# The actor is any role of the declared role vocabulary, resolved through the
# existing known-actor helper, so Core names no role and every organisation
# type reads the row the same way. A row with no directive keeps reading
# exactly as it always has -- the migration until it is typed -- and a typed
# row whose actor binding is missing or unknown is refused at its own line.
_DECISION_BINDINGS = ("actor", "blocks", "status")

# One ``blocks`` target: an optional ``namespace:`` prefix and an identity
# token. A directive part that is not a binding key continues the preceding
# ``blocks`` value only when it is itself a target, so ``blocks: a, b`` names
# two targets while prose still leaves the row untyped rather than silently
# giving it a binding it never declared.
_TARGET = re.compile(r"^(?:[a-z0-9]+(?:-[a-z0-9]+)*:)?[A-Za-z0-9][A-Za-z0-9._/-]*$")


@dataclass(frozen=True)
class DecisionRow:
    """One open row under ``## Owner decisions``.

    ``actor``, ``blocks`` and ``status`` carry the typed binding when the row
    declares one; all three are ``None`` for a legacy untyped row, which keeps
    rendering as it always has.
    """

    text: str
    actor: str | None = None
    blocks: str | None = None
    status: str | None = None

    @property
    def typed(self) -> bool:
        return self.actor is not None


def _read_decision_row(text: str, line: int) -> DecisionRow:
    """Read one authored row, refusing a malformed or unbound typed directive."""
    from . import permissions

    directive = re.match(r"^\[([^\[\]]*)\][ \t]*(.*)$", text, re.DOTALL)
    if directive is None:
        return DecisionRow(text)
    pairs = []
    for part in directive.group(1).split(","):
        key, colon, value = part.partition(":")
        binding = key.strip().lower()
        if colon and binding in _DECISION_BINDINGS:
            pairs.append((binding, value.strip()))
        elif pairs and pairs[-1][0] == "blocks" and _TARGET.match(part.strip()):
            # A further target in the same ``blocks`` binding: the neutral
            # grammar's ``<card, phase or scope>`` list form is authored with
            # commas, so ``blocks: a, b`` must not degrade the row to untyped.
            pairs[-1] = ("blocks", f"{pairs[-1][1]}, {part.strip()}")
        elif pairs:
            # A directive that starts as a binding and then degrades into prose
            # is refused where it is written: reading it as untyped would
            # silently widen it into the owner's blanket hold.
            raise ValueError(
                f"line {line}: decision row declares a typed binding and then "
                f"{part.strip()!r}, which is neither a binding nor a ``blocks`` "
                "target; write '[actor: <role>, blocks: <target>, "
                "status: <status>]' or leave the row untyped")
        else:
            # A Markdown link or plain prose, never a decision directive.
            return DecisionRow(text)
    if not pairs:
        return DecisionRow(text)
    bound: dict[str, str] = {}
    for key, value in pairs:
        if key in bound:
            raise ValueError(f"line {line}: decision row repeats the {key!r} binding")
        bound[key] = value
    for key in _DECISION_BINDINGS:
        if key not in bound:
            raise ValueError(
                f"line {line}: decision row declares a typed binding but no "
                f"{key!r}; write '[actor: <role>, blocks: <target>, "
                "status: <status>]' or leave the row untyped")
    if not bound["actor"]:
        raise ValueError(f"line {line}: decision row declares no actor binding")
    try:
        permissions._known_actor(bound["actor"])
    except permissions.PermissionError as exc:
        raise ValueError(
            f"line {line}: decision row actor binding {bound['actor']!r}: {exc}"
        ) from exc
    return DecisionRow(directive.group(2).strip(), bound["actor"], bound["blocks"],
                       bound["status"])


def _open_decisions(text: str) -> list[DecisionRow]:
    """The starter's Owner decisions section uses open/closed Markdown boxes."""
    from .markdown import _heading_spans
    from .records import live_lines

    headings = _heading_spans(text, 2)
    positions = [i for i, (title, _, _) in enumerate(headings)
                 if title == "Owner decisions"]
    if len(positions) != 1:
        raise ValueError("expected exactly one '## Owner decisions' section")
    index = positions[0]
    start = headings[index][2]
    end = headings[index + 1][1] if index + 1 < len(headings) else len(text)
    body = text[start:end]
    first_line = text.count("\n", 0, start) + 1
    # Only top-level authored decision rows, not examples or nested subtasks.
    rows = []
    for number, line in enumerate(live_lines(body)):
        match = re.fullmatch(r"[-*+] \[ \] (.+)", line)
        if match and match[1].strip():
            rows.append(_read_decision_row(match[1].strip(), first_line + number))
    return rows


def _decision_line(link: str, row: DecisionRow) -> str:
    """One generated ``### Open decisions`` bullet.

    A legacy row renders exactly as it always has. A typed row keeps its prose
    and shows the binding it declared, so the type is observable in the view.
    """
    parts = [_now_label(row.text)] if row.text else []
    if row.typed:
        parts.append(f"actor {_now_label(row.actor)}, blocks {_now_label(row.blocks)},"
                     f" status {_now_label(row.status)}")
    return f"- {link}:" + (" " + " — ".join(parts) if parts else "")


def _render_now(workspace, root: Path) -> str:
    from .records import _read_source, load_records

    if root.resolve() != workspace.root:
        raise ValueError("now view must render in its declared workspace")
    text = (root / "README.md").read_text(encoding="utf-8")
    regions = block_regions(text, "README.md")
    if ("block", "now") not in regions:
        raise ValueError("README.md: restore the now block marker pair")
    _, body_start, body_end, _ = regions[("block", "now")]

    active, decisions = [], []
    records = sorted(load_records(workspace).records, key=lambda record: record.source.path)
    for record in records:
        if record.ref.kind != "project":
            continue
        path = record.source.path
        label = _now_label(record.title or path)
        plan_link = f"[{label}]({quote(path, safe='/')})"
        if (record.status or "").casefold() == "active":
            active.append(f"- {plan_link}")
        inputs = (Path(path).parent / "inputs.md").as_posix()
        # The standard project pack owns this document. Missing or malformed
        # input is a real error, not evidence that there are no open decisions.
        try:
            open_items = _open_decisions(_read_source(workspace, inputs))
        except ValueError as exc:
            raise ValueError(f"{inputs}: {exc}") from exc
        for decision in open_items:
            link = f"[{label}]({quote(inputs, safe='/')}#owner-decisions)"
            decisions.append(_decision_line(link, decision))
    generated = (
        "\n### Active projects\n\n"
        + ("\n".join(active) if active else "None.")
        + "\n\n### Open decisions\n\n"
        + ("\n".join(decisions) if decisions else "None.")
        + "\n"
    )
    return text[:body_start] + generated + text[body_end:]


# --- Declared projections and opt-in Now (DS-5) --------------------------------
# Projections match subjects and targets by canonical typed RecordRef (kind
# plus canonical ID), never by a bare ID string. Row backlinks stand alone at
# the row's own located source and group by owning record. Chronological
# order uses one normalized axis (RS1.4): zoned values by absolute instant,
# date-only values anchored at 00:00 UTC for mixed comparison only, and valid
# unset values after every set value. Raw authored values stay displayed.
# DS-2 owns the date/lifecycle declarations and DS-3 the located rows; this
# section only reads them. The default Now above is unchanged.

def chronological_key(raw, *, unset=None, allow_empty_unset=False, location=None):
    """Return the one normalized ordering key for one authored date value.

    Zoned values compare by absolute instant; date-only values anchor to
    00:00 UTC on the ordering axis only. A valid unset value (the declared
    unset word, or an empty value where empty is permitted) sorts after
    every set value. A blank or otherwise invalid required date is a located
    refusal at ``location`` when one is given, never an unset entry. Lexical
    string order and the host timezone are never used.
    """
    import datetime as _dt

    from .ids import LocatedError
    from .core.lifecycle import parse_declared_date

    unset_key = (1, _dt.datetime.max.replace(tzinfo=_dt.timezone.utc))
    text = raw.strip() if isinstance(raw, str) else raw
    if isinstance(text, str) and unset is not None and text == unset:
        return unset_key
    if isinstance(text, str) and text == "" and allow_empty_unset:
        return unset_key
    try:
        declared = parse_declared_date(text, roles=("happens",), unset=unset)
    except (ValueError, TypeError) as exc:
        if location is not None:
            raise LocatedError(location, str(exc)) from exc
        raise ValueError(str(exc)) from exc
    if declared.unset:
        return unset_key
    start = declared.start
    if isinstance(start, _dt.datetime):
        instant = start.astimezone(_dt.timezone.utc)
    else:  # a calendar date: start-of-date anchor, ordering only
        instant = _dt.datetime(start.year, start.month, start.day,
                               tzinfo=_dt.timezone.utc)
    return (0, instant)


def _declared_date_key(declared):
    """Chronological key for an already validated DS-2 ``DeclaredDate``."""
    import datetime as _dt

    if declared is None or declared.unset:
        return (1, _dt.datetime.max.replace(tzinfo=_dt.timezone.utc))
    start = declared.start
    if isinstance(start, _dt.datetime):
        return (0, start.astimezone(_dt.timezone.utc))
    return (0, _dt.datetime(start.year, start.month, start.day,
                            tzinfo=_dt.timezone.utc))


def list_records(batch, kind, *, order=(), date_field=None, unset=None,
                 allow_empty_unset=False):
    """Records of one kind in declared order, ties stable, none dropped.

    ``order`` is the declared order source: a sequence of typed RecordRefs
    (or records). Listed entries follow it exactly and are never re-sorted
    by ID or raw date string; unlisted entries keep their underlying located
    sequence after the listed ones. With ``date_field``, entries instead
    order by the single normalized chronological key of that field (the
    bound batch's validated date when present, else the raw authored value
    parsed here), with tied entries retaining the underlying sequence.
    """
    rank = {}
    for index, item in enumerate(order):
        ref = item.ref if hasattr(item, "ref") else item
        rank.setdefault(ref, index)
    if date_field is not None and rank:
        raise ValueError("declare either an order source or a date field, not both")
    entries = [record for record in batch.records if record.ref.kind == kind]
    if date_field is not None:
        def date_key(record):
            declared = batch.dates.get(record.ref, {}).get(date_field)
            if declared is not None:
                return _declared_date_key(declared)
            raw = record.fields.get(date_field, "")
            if raw == "" and date_field in record.empty_occurrences:
                return chronological_key(raw, unset=unset, allow_empty_unset=True)
            location = record.field_locations.get(date_field, record.source)
            return chronological_key(raw, unset=unset,
                                     allow_empty_unset=allow_empty_unset,
                                     location=location)
        entries.sort(key=date_key)  # stable: ties keep the located sequence
    elif rank:
        listed = len(rank)
        entries.sort(key=lambda record: rank.get(record.ref, listed))
    return tuple(entries)


@dataclass(frozen=True)
class RowReference:
    """One declared typed row reference: a column naming ``target_kind``."""

    column: str
    target_kind: str
    relation: str | None = None
    role: str | None = None


@dataclass(frozen=True)
class BacklinkEntry:
    """One record-edge or row backlink at its own canonical source location."""

    owner: object  # the referring RecordRef (the row's owner for row entries)
    source: object  # SourceLocation: full path and exact line of the referrer
    relation: str | None = None
    role: str | None = None
    record: object = None  # referring Record for owner-level edges
    row: object = None  # referring LocatedRow for row-only entries


_EMPTY_CELL = frozenset({"", "—", "–", "-", "none"})
_LINK_CELL = re.compile(r"^\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)$")


def _row_target(raw, declaration):
    """Resolve one row cell to a typed RecordRef, or None when it names none.

    A typed ``kind:id`` cell resolves to exactly that kind plus ID. A bare
    ID resolves only within the declared target kind; it can never match a
    different kind sharing the same ID. Blank/empty spellings name nothing.
    """
    from .ids import RecordRef

    text = raw.strip() if isinstance(raw, str) else ""
    if text.casefold() in _EMPTY_CELL:
        return None
    link = _LINK_CELL.match(text)
    if link:
        text = link.group(1).split("#", 1)[0]
    if ":" in text:
        prefix, _, _identity = text.partition(":")
        if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", prefix):
            try:
                return RecordRef.parse(text)
            except ValueError:
                return None
    if not text or any(char.isspace() for char in text):
        return None
    return RecordRef(declaration.target_kind, text)


def _accepted_projection_rows(batch, rows, *, other_items=False):
    """Only possession of the canonical row object identifies an occurrence.

    Equal cells, physical location, owner or table name cannot transfer
    eligibility between separate evaluations or declaration ordinals.
    """
    pairs = getattr(batch, "accepted_rows", None)
    if pairs is None:
        return rows
    from .tables import LocatedRow
    remaining = {id(row): row for _, row in pairs}
    selected = []
    for row in rows:
        if other_items and not isinstance(row, LocatedRow):
            selected.append(row)
        elif id(row) in remaining:
            selected.append(remaining.pop(id(row)))
    return tuple(selected)


def grouped_backlinks(batch, target, *, rows=(), row_references=()):
    """Backlinks to one typed target, grouped by owning record.

    Owner-level edges and row references stand independently: a row-only
    reference yields its own entry at the row's full canonical path and line
    through DS-3's located row, even with no owner-level edge. Multiple rows
    under one owner stay separate entries and are never collapsed. Groups
    appear in first-seen owner order; entries keep their input sequence.
    Matching is by canonical typed RecordRef, so another kind sharing the
    target's ID never cross-matches.
    """
    from .ids import SourceLocation

    by_ref = {record.ref: record for record in batch.records}
    groups: dict = {}

    def add(entry):
        groups.setdefault(entry.owner, []).append(entry)

    for edge in batch.relationships:
        if edge.target == target:
            add(BacklinkEntry(edge.source,
                              SourceLocation(edge.source_path, edge.source_line),
                              edge.kind, edge.role,
                              record=by_ref.get(edge.source)))
    for row in _accepted_projection_rows(batch, rows):
        for declaration in row_references:
            if declaration.column not in row.cells:
                continue
            if _row_target(row.cells[declaration.column], declaration) == target:
                add(BacklinkEntry(row.owner, row.source, declaration.relation,
                                  declaration.role, row=row))
    return {owner: tuple(entries) for owner, entries in groups.items()}


@dataclass(frozen=True)
class CalendarEntry:
    """One calendar/list entry on the shared chronological axis."""

    raw: str
    key: tuple
    record: object = None
    row: object = None


def calendar_entries(items, *, date_of, unset=None, allow_empty_unset=False,
                     location_of=None, batch=None):
    """Order records or located rows by the one chronological key.

    ``date_of(item)`` returns the raw authored value. Every entry is kept,
    tied entries retain their input (located) sequence, valid unset values
    sort after every set value, and an invalid required date is a located
    refusal at the record field or row line. Registered row projections
    supply the canonical batch; the context-free chronology primitive
    remains available without it.
    """
    from .core.records import Record
    from .tables import LocatedRow

    entries = []
    for item in _accepted_projection_rows(batch, items, other_items=True):
        raw = date_of(item)
        if isinstance(item, LocatedRow):
            location, record, row = item.source, None, item
        elif isinstance(item, Record):
            location, record, row = item.source, item, None
        else:
            location, record, row = None, item, None
        if location_of is not None:
            location = location_of(item)
        key = chronological_key(raw, unset=unset,
                                allow_empty_unset=allow_empty_unset,
                                location=location)
        entries.append(CalendarEntry(raw, key, record=record, row=row))
    entries.sort(key=lambda entry: entry.key)  # stable: ties retained in order
    return tuple(entries)


def _projection_link(record):
    label = _now_label(record.title or record.ref.id)
    return f"[{label}]({quote(record.source.path, safe='/')})"


def list_view(workspace, name, target, kind, *, columns=(), order=(),
              date_field=None, unset=None, allow_empty_unset=False, region=None):
    """A ``View`` rendering ``list_records`` with raw authored column values."""
    from .records import load_records

    def render(root):
        batch = load_records(workspace)
        lines = []
        for record in list_records(batch, kind, order=order, date_field=date_field,
                                   unset=unset, allow_empty_unset=allow_empty_unset):
            extra = "".join(f"; {column}: {record.fields[column]}"
                            for column in columns if column in record.fields)
            lines.append(f"- {_projection_link(record)}{extra}")
        return "\n".join(lines) + ("\n" if lines else "")
    return View(name, ("otto.toml",), target, render, region=region)


def backlinks_view(workspace, name, target, subject, *, rows=(),
                   row_references=(), region=None):
    """A ``View`` rendering grouped backlinks to one typed subject."""
    from .records import load_records

    def render(root):
        batch = load_records(workspace)
        groups = grouped_backlinks(batch, subject, rows=rows,
                                   row_references=row_references)
        by_ref = {record.ref: record for record in batch.records}
        lines = []
        for owner, entries in groups.items():
            owner_record = by_ref.get(owner)
            heading = _projection_link(owner_record) if owner_record else str(owner)
            lines.append(f"### {heading}")
            for entry in entries:
                where = f"{entry.source.path}:{entry.source.line}"
                if entry.row is not None:
                    lines.append(f"- row {entry.row.key or ''} at {where}".replace("  ", " "))
                else:
                    detail = f" via {entry.relation}" if entry.relation else ""
                    lines.append(f"- {where}{detail}")
        return "\n".join(lines) + ("\n" if lines else "")
    return View(name, ("otto.toml",), target, render, region=region)


def calendar_view(workspace, name, target, *, kind=None, date_field=None, rows=(),
                  date_column=None, unset=None, allow_empty_unset=False, region=None):
    """A ``View`` rendering calendar entries in normalized chronological order."""
    from .records import load_records

    def render(root):
        batch = load_records(workspace)
        if kind is not None:
            items = [record for record in batch.records if record.ref.kind == kind]
            entries = calendar_entries(
                items, date_of=lambda record: record.fields.get(date_field, ""),
                unset=unset, allow_empty_unset=allow_empty_unset,
                location_of=lambda record: record.field_locations.get(
                    date_field, record.source))
            lines = [f"- {entry.raw} — {_projection_link(entry.record)}"
                     for entry in entries]
        else:
            entries = calendar_entries(
                rows, batch=batch,
                date_of=lambda row: row.cells.get(date_column, ""),
                unset=unset, allow_empty_unset=allow_empty_unset)
            lines = [f"- {entry.raw} — {entry.row.owner} "
                     f"{entry.row.source.path}:{entry.row.source.line}"
                     for entry in entries]
        return "\n".join(lines) + ("\n" if lines else "")
    return View(name, ("otto.toml",), target, render, region=region)


def _lifecycle_kinds(workspace):
    """Kinds declaring lifecycle categories, in declared kind order."""
    return [kind for kind in workspace.record_kinds
            if any(binding.type == "lifecycle" and binding.categories
                   for binding in kind.fields)]


def render_now_lifecycle(workspace, root: Path, batch=None) -> str:
    """Render the opt-in lifecycle Now over every declared lifecycle kind.

    Records whose declared lifecycle category is ``active`` are listed,
    whatever their kind. The default Now rendering is separate and unchanged.
    """
    from .records import _read_source, load_records

    if root.resolve() != workspace.root:
        raise ValueError("now view must render in its declared workspace")
    text = (root / "README.md").read_text(encoding="utf-8")
    regions = block_regions(text, "README.md")
    if ("block", "now-lifecycle") not in regions:
        raise ValueError("README.md: restore the now-lifecycle block marker pair")
    _, body_start, body_end, _ = regions[("block", "now-lifecycle")]
    if batch is None:
        batch = load_records(workspace)
    kind_order = {kind.name: index for index, kind in enumerate(workspace.record_kinds)}
    lifecycle_fields = {kind.name: [binding.name for binding in kind.fields
                                    if binding.type == "lifecycle" and binding.categories]
                        for kind in _lifecycle_kinds(workspace)}
    records = sorted(batch.records,
                     key=lambda record: (kind_order.get(record.ref.kind, 0),
                                         record.source.path))
    active, decisions = [], []
    for record in records:
        fields = lifecycle_fields.get(record.ref.kind)
        if not fields:
            continue
        if not any(batch.category(record.ref, field) == "active" for field in fields):
            continue
        label = _now_label(record.title or record.source.path)
        active.append(f"- [{label}]({quote(record.source.path, safe='/')})")
    for record in records:
        if record.ref.kind != "project":
            continue
        label = _now_label(record.title or record.source.path)
        inputs = (Path(record.source.path).parent / "inputs.md").as_posix()
        try:
            open_items = _open_decisions(_read_source(workspace, inputs))
        except ValueError as exc:
            raise ValueError(f"{inputs}: {exc}") from exc
        for decision in open_items:
            link = f"[{label}]({quote(inputs, safe='/')}#owner-decisions)"
            decisions.append(_decision_line(link, decision))
    generated = (
        "\n### Active\n\n"
        + ("\n".join(active) if active else "None.")
        + "\n\n### Open decisions\n\n"
        + ("\n".join(decisions) if decisions else "None.")
        + "\n"
    )
    return text[:body_start] + generated + text[body_end:]


def _pack_rows(inventory, dispatch) -> list[str]:
    """The obligation rows: routed owners when a snapshot is supplied, else declared."""
    if dispatch is not None:
        return [f"- {_now_label(entry.obligation_id)} → {_now_label(entry.owner_role)} "
                f"({_now_label(entry.action)})"
                for entry in sorted(dispatch.entries,
                                    key=lambda e: (str(e.owner_role), e.scope, e.obligation_id))]
    return [f"- {_now_label(c.id)} (from {_now_label(c.pack)})"
            for c in inventory.contributions("obligations")]


def _render_packs(workspace, root: Path, inventory, dispatch=None) -> str:
    """Render the ``block:packs`` Now region from the composed inventory.

    Pure: the roster comes from the composed :class:`otto.inventory.Inventory`
    (PK-5a) and the obligation rows from the dispatch snapshot. No fact
    participates, so an unrelated fact-only change leaves the committed block
    byte-identical.
    """
    if root.resolve() != workspace.root:
        raise ValueError("packs view must render in its declared workspace")
    text = (root / "README.md").read_text(encoding="utf-8")
    regions = block_regions(text, "README.md")
    if ("block", "packs") not in regions:
        raise ValueError("README.md: restore the packs block marker pair")
    _, body_start, body_end, _ = regions[("block", "packs")]

    roster = [f"- {_now_label(pack.id)} ({pack.origin}, v{_now_label(pack.version)})"
              for pack in inventory.packs()]
    rows = _pack_rows(inventory, dispatch)
    refusals = [f"- {_now_label(r.code)}: {_now_label(r.detail)}" for r in inventory.refusals()]
    generated = (
        "\n### Packs\n\n"
        + ("\n".join(roster) if roster else "None selected.")
        + "\n\n### Obligations\n\n"
        + ("\n".join(rows) if rows else "None due.")
        + ("\n\n### Refusals\n\n" + "\n".join(refusals) if refusals else "")
        + "\n"
    )
    return text[:body_start] + generated + text[body_end:]


def pack_views(workspace, *, inventory=None, dispatch=None) -> tuple[View, ...]:
    """The pure pack views: one ``block:packs`` Now region per workspace.

    ``inventory`` is an already-composed :class:`otto.inventory.Inventory`
    (PK-5a) or ``None`` while nothing is composed. ``None`` — and a workspace
    without the ``block:packs`` marker pair — emits no view at all, so the
    no-pack path stays byte-identical to the registry before packs existed.
    ``dispatch`` is the built queue snapshot (``dispatch_queues.QueueView``) so
    each due obligation shows its one routed owner.
    """
    if inventory is None:
        return ()
    readme = workspace.root / "README.md"
    if readme.is_symlink() or not readme.is_file():
        return ()
    live = _blank_fences(readme.read_text(encoding="utf-8"))
    blocks = {hit.group(1, 2) for hit in BLOCK_MARKER.finditer(live)}
    if ("block", "packs") not in blocks:
        return ()
    return (View("packs", ("otto.toml", "the composed pack inventory"),
                 "README.md",
                 lambda root: _render_packs(workspace, root, inventory, dispatch),
                 region="block:packs"),)


def _builtin_views(workspace) -> tuple[View, ...]:
    """A README now marker opts in; existing workspaces need no config change.

    The default ``now`` block keeps its exact historical rendering. A
    workspace opts in to the lifecycle Now (DS-5) by carrying a separate
    ``now-lifecycle`` block marker pair instead of, or beside, it; either
    block alone leaves the other's bytes unchanged.
    """
    readme = workspace.root / "README.md"
    if readme.is_symlink() or not readme.is_file():
        return ()
    live = _blank_fences(readme.read_text(encoding="utf-8"))
    blocks = {hit.group(1, 2) for hit in BLOCK_MARKER.finditer(live)}
    views = []
    if ("block", "now") in blocks:
        views.append(View("now", ("otto.toml", "project plan.md and inputs.md files"),
                          "README.md", lambda root: _render_now(workspace, root),
                          region="block:now"))
    if ("block", "now-lifecycle") in blocks:
        views.append(View("now-lifecycle", ("otto.toml",),
                          "README.md",
                          lambda root: render_now_lifecycle(workspace, root),
                          region="block:now-lifecycle"))
    return tuple(views)


# --------------------------------------------------------------------------- #
# Declared delivery-navigation views (P3-F1k).
#
# Opt-in navigation from declared release, lane and project relationships: the
# workspace owns the prose around each block, and membership is read in both
# directions, never inferred from paths, dates, status or a project's title.
#
# These live here, in the engine, rather than with the delivery pack: §2 keeps
# ``engine`` from importing ``packs``, and every one of them is a declared
# generated view over the workspace's own records, exactly like the built-in
# views above.  The pack keeps the pre-move path
# (``otto.packs.delivery.delivery_navigation``) as a re-export alias, so the
# delivery pack's own runtime and ``bootstrap`` reach them unchanged.
# --------------------------------------------------------------------------- #

MAP = "delivery-map"
PROJECTS = "delivery-projects"
LINKS = "delivery-links"
SOURCES = ("release, lane and project records",)


def block(name):
    return f"<!-- block:{name}:start -->\n<!-- block:{name}:end -->\n"


def marked(text, path, name):
    if name not in text:
        return False
    live = _blank_fences(text)
    if f"<!-- block:{name}:" not in live and f"<!-- Generated view: {name}-" not in live:
        return False
    if ("block", name) not in block_regions(text, path):
        raise ValueError(f"{path}: restore the {name} block markers")
    return True


def enabled(root):
    """The strategy marker opts in, including on an existing delivery workspace."""
    path = root / "strategy.md"
    return (not path.is_symlink() and path.is_file()
            and marked(path.read_text(encoding="utf-8"), "strategy.md", MAP))


def _replace(text, target, name, body):
    regions = block_regions(text, target)
    if ("block", name) not in regions:
        raise ValueError(f"{target}: restore the {name} block markers")
    start, left, right, end = regions["block", name]
    for key, (a, _, _, b) in regions.items():
        if key != ("block", name) and a < end and b > start:
            raise ValueError(f"{target}: {name} cannot overlap another block")
    return text[:left] + "\n" + body + "\n" + text[right:]


def _link(target, path, label):
    relative = os.path.relpath(path, Path(target).parent)
    return f"[{_now_label(label)}]({quote(relative, safe='/')})"


class _Navigation:
    def __init__(self, workspace, batch):
        from .relationships import RelationshipIndex, RelationshipSchema
        self.index = RelationshipIndex.from_batch(
            batch, schema=RelationshipSchema.from_workspace(workspace))
        self.records = {r.ref: r for r in batch.records}

    def parents(self, ref, relation):
        return sorted(edge.source for edge in self.index.incoming(ref, relation))

    def children(self, ref, relation):
        return sorted(edge.target for edge in self.index.outgoing(ref, relation))

    def link(self, target, ref, *, status=True):
        record = self.records[ref]
        title = record.title or ref.id
        if ref.kind == "release":
            title = title.removeprefix("Release — ")
        elif ref.kind == "lane":
            title = title.removeprefix("Lane brief — ")
        result = _link(target, record.source.path, title)
        if status and record.status:
            result += f" ({_now_label(record.status)})"
        return result

    def routes(self, target, project):
        return [f"{self.link(target, release)} → {self.link(target, lane)}"
                for lane in self.parents(project, "includes-project")
                for release in self.parents(lane, "has-lane")]

    def release_map(self, target):
        rows = []
        for ref in sorted(self.records):
            if ref.kind == "release":
                lanes = [self.link(target, lane) for lane in self.children(ref, "has-lane")]
                rows.append(f"| {self.link(target, ref)} | {' · '.join(lanes) or 'No lanes declared'} |")
        lines = (["| Release | Lanes |", "| --- | --- |", *rows] if rows
                 else ["No releases declared."])
        unassigned = [self.link(target, ref) for ref in sorted(self.records)
                      if ref.kind == "project" and not self.parents(ref, "includes-project")
                      and (self.records[ref].status or "").lower() not in {"done", "cancelled"}]
        if unassigned:
            lines.extend(["", "**No lane declared** · " + " · ".join(unassigned)])
        return "\n".join(lines)

    def projects(self, target):
        rows = []
        for ref in sorted(self.records):
            if ref.kind == "project":
                routes = self.routes(target, ref)
                rows.append(f"| {self.link(target, ref)} | {' · '.join(routes) or 'No lane declared'} |")
        if not rows:
            return "No projects declared."
        return "\n".join(["| Project | Release → lane |", "| --- | --- |", *rows])

    def record_links(self, target, ref):
        links = [_link(target, "strategy.md", "Strategy")]
        if ref.kind == "project":
            links.extend(self.routes(target, ref) or ["No lane declared"])
        elif ref.kind == "lane":
            links.extend(self.link(target, r) for r in self.parents(ref, "has-lane"))
            links.extend(self.link(target, p, status=False)
                         for p in self.children(ref, "includes-project"))
        else:
            links.extend(self.link(target, lane, status=False)
                         for lane in self.children(ref, "has-lane"))
        return " · ".join(links)


def _view(target, name, body, suffix):
    def render(root):
        text = (root / target).read_text(encoding="utf-8")
        return _replace(text, target, name, body)

    return View(f"{name}-{suffix}", SOURCES, target, render, region=f"block:{name}")


def _record_view(nav, path, ref):
    return _view(path, LINKS, nav.record_links(path, ref), f"{ref.kind}-{ref.id}")


def seed_record_links(workspace, batch, paths, files):
    """Include the proposed graph in create-only preview and exact retries."""
    nav = _Navigation(workspace, batch)
    for ref, path in paths.items():
        view = _record_view(nav, path, ref)
        text = files[path].decode("utf-8") + "\n## Navigation\n\n" + block(LINKS)
        rendered = _replace(text, path, LINKS, nav.record_links(path, ref))
        files[path] = _with_marker(view, rendered).encode("utf-8")


def refresh_after_creation(workspace, target):
    """Refresh the new plan and its indexes without running unrelated adapters."""
    if workspace._declared_provider is None:
        plan = (target / "plan.md").relative_to(workspace.root).as_posix()
        declared = tuple(view for view in delivery_views(workspace)
                         if view.target == plan or view.region != f"block:{LINKS}")
    else:
        # Coordinate-bound workspaces must settle the complete registry.
        if workspace.config.views:
            raise ValueError("the workspace has a custom view registry")
        declared, errors = load_views(workspace)
        if errors:
            raise ValueError("; ".join(errors))
    sync(workspace.root, declared, workspace=workspace)


def delivery_views(workspace):
    from .records import _read_source, load_records

    if not {"release", "lane", "project"}.issubset(workspace.sources):
        return ()
    if not enabled(workspace.root):
        for path, name in (("releases/README.md", MAP), ("projects/README.md", PROJECTS)):
            if (workspace.root / path).is_file() and marked(_read_source(workspace, path), path, name):
                raise ValueError(f"{path}: restore the delivery-map block in strategy.md")
        return ()
    nav = _Navigation(workspace, load_records(workspace))
    views = [_view("strategy.md", MAP, nav.release_map("strategy.md"), "strategy")]
    for path, name, render in (("releases/README.md", MAP, nav.release_map),
                               ("projects/README.md", PROJECTS, nav.projects)):
        if (workspace.root / path).is_file() and marked(_read_source(workspace, path), path, name):
            views.append(_view(path, name, render(path), "index"))
    for ref, record in sorted(nav.records.items()):
        if ref.kind not in {"project", "release", "lane"}:
            continue
        path = record.source.path
        if marked(_read_source(workspace, path), path, LINKS):
            views.append(_record_view(nav, path, ref))
    return tuple(views)


def load_views(workspace, *, composed=None, inventory=None,
               dispatch=None) -> tuple[tuple[View, ...], list[str]]:
    """Resolve built-in views and the declared trusted adapter factory.

    ``composed`` is the caller's one pack composition (PK-5b), threaded to the
    index views that read guidance; without it those readers take the
    wheel-plus-workspace path. ``inventory`` is an already-composed
    :class:`otto.inventory.Inventory` and ``dispatch`` its built queue
    snapshot. A caller that holds the composition already carries its
    ``inventory``, so ``inventory=None`` falls back to ``composed.inventory``:
    the ``block:packs`` region then renders from the same composition every
    other reader consumes, and a stale or hand-edited pack block fails
    ``generated-views`` instead of being invisible. With no composition at all
    both stay ``None``, so a workspace with no pack selection keeps today's
    registry byte for byte.
    """
    registration = workspace.config.views
    if inventory is None and composed is not None:
        inventory = getattr(composed, "inventory", None)
    provider = getattr(workspace, "_declared_provider", None)

    def bind(views):
        return (tuple(replace(view, _workspace=workspace) for view in views)
                if provider is not None else tuple(views))

    indexes, index_errors = workstream_index_views(
        workspace.root, workspace.skill_config,
        marker_prefix=registration.marker_prefix if registration else None,
        composed=composed)
    from .core.engine_seams import vision_summary_view
    builtins = (_builtin_views(workspace) + indexes + vision_summary_view(workspace)
                + delivery_views(workspace)
                + pack_views(workspace, inventory=inventory, dispatch=dispatch))
    if registration is None:
        return bind(builtins), index_errors
    declaration = ("views", "register")
    error = lambda message: workspace.source_map.error(declaration, message)
    factory = workspace.export(registration.register, declaration=declaration)
    from .core.inputs import InputReadProvenanceError, capture_workspace_inputs
    try:
        if provider is None:
            result = factory(workspace)
        else:
            with capture_workspace_inputs(workspace.root) as reads:
                result = factory(workspace)
            # Accumulate, rather than replace: cache hits on a subsequent
            # registration do not establish that the earlier read is fresh.
            retained = {path: set(versions) for path, versions in
                        workspace._registration_input_reads.items()}
            for path, versions in reads.items():
                retained.setdefault(path, set()).update(versions)
            object.__setattr__(workspace, "_registration_input_reads", MappingProxyType({
                path: frozenset(versions) for path, versions in retained.items()}))
    except (FileNotFoundError, InputReadProvenanceError) as exc:
        located = error(f"cannot load adapter {workspace.config.adapters.module}: {exc}")
        if provider is not None:
            raise ViewDependencyError(str(located)) from exc
        raise located from exc
    except Exception as exc:
        raise error(f"cannot load adapter {workspace.config.adapters.module}: {exc}") from exc
    invalid = f"adapter export {registration.register!r} returned an invalid view registry"
    if (not isinstance(result, tuple) or len(result) != 2
            or not isinstance(result[0], tuple) or not isinstance(result[1], list)
            or not all(isinstance(message, str) for message in result[1])):
        raise error(invalid)
    declared, errors = result
    names = {view.name for view in builtins}
    configured = list(builtins)
    for view in declared:
        if (not isinstance(view, View) or not isinstance(view.name, str) or not view.name
                or not isinstance(view.sources, tuple)
                or not all(isinstance(source, str) and source for source in view.sources)
                or not isinstance(view.target, str) or not view.target
                or not callable(view.render)
                or (view.region is not None and not isinstance(view.region, str))
                or (view.marker_prefix is not None and not isinstance(view.marker_prefix, str))
                or type(view.require_owned_target) is not bool):
            raise error(invalid)
        if view.name in names:
            raise error(f"duplicate view name {view.name!r}")
        names.add(view.name)
        configured.append(replace(view, marker_prefix=registration.marker_prefix))
    return bind(configured), [*index_errors, *errors]


def check_registered(workspace, declared, errors) -> list[str]:
    """Check registered outputs using the same target guard as generation."""
    if errors:
        return list(errors)
    try:
        _safe_targets(workspace.root, declared)
    except (OSError, ValueError) as exc:
        return [str(exc)]
    hint = workspace.config.views.hint if workspace.config.views else "regenerate the view"
    return [message for view in declared
            for message in check_view(view, workspace.root, hint, generic=True)]
