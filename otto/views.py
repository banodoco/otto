"""Declared generated views, their sources, and stale-view diagnostics."""
from dataclasses import dataclass, replace
from pathlib import Path
import subprocess
import os
import re
import html
from urllib.parse import quote
from typing import Callable


from .markdown import markdown_heading_anchors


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

    @property
    def _marker_prefix(self) -> str:
        return "<!-- Generated view: " if self.marker_prefix is None else self.marker_prefix

    @property
    def marker(self) -> str:
        return f"{self._marker_prefix}{self.name}; sources: {', '.join(self.sources)}. Do not edit. -->"


def _with_marker(view: View, content: str) -> str:
    if isinstance(view.region, str) and view.region.startswith("block:"):
        name = view.region.removeprefix("block:")
        regions = _block_regions(content, view.target)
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
                found = _block_regions(text, view.target).get(("block", view.region.removeprefix("block:")))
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


def sync(root: Path, declarations=()) -> list[str]:
    root = root.resolve()
    declared, errors = views_for(root, declarations)
    if errors:
        raise ValueError("shared blocks: " + "; ".join(errors))
    targets = _safe_targets(root, declared)

    changed = []
    changed_targets = set()
    for view, target in zip(declared, targets):
        content = expected(view, root)
        target.parent.mkdir(parents=True, exist_ok=True)
        if view.require_owned_target and not target.exists():
            # Do not silently overwrite a file created after preflight.
            with target.open("x", encoding="utf-8") as stream:
                stream.write(content)
        else:
            _require_owned_target(view, target)
            if target.exists() and target.read_text(encoding="utf-8") == content:
                continue
            target.write_text(content, encoding="utf-8")
        if view.target not in changed_targets:
            changed.append(view.target)
            changed_targets.add(view.target)
    return changed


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
_FENCE = re.compile(r"(?ms)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*$")


def _blank_fences(text: str) -> str:
    """Blank fenced code (``` or ~~~) with spaces, keeping every offset and newline."""
    return _FENCE.sub(lambda hit: re.sub(r"[^\n]", " ", hit.group(0)), text)


def _block_regions(text: str, path: str) -> dict[tuple[str, str], tuple[int, int, int, int]]:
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


def _owner_body(text: str, name: str, path: str) -> tuple[str, str, str]:
    """Return the owner's body, its nearest heading title and that heading's anchor."""
    begin, body_start, body_end, _ = _block_regions(text, path)[("block-source", name)]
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
    regions = _block_regions(text, target)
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
                           required: bool = False) -> tuple[tuple[View, ...], list[str]]:
    """Use one selector for role sections and the existing PR #53 indexes.

    Only authored targets in this workspace are ever written. Installed roles
    expose the same sections through guidance show and generated skills.
    """
    from .skills.documents import discover_documents
    from .workstreams import role_sections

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
        documents = discover_documents(root, config)
        roles = tuple(doc for doc in documents if doc.kind == "role"
                      and doc.root == root and doc.source_root == config.source_root)
        shared_folder = (Path("workstreams") if config.source_root == Path("guidance")
                          else Path("shared/workstreams"))

        def render(root: Path, target: str, role: str | None, region: str) -> str:
            root = root.resolve()
            before, after = _index_parts((root / target).read_text(encoding="utf-8"),
                                         target, region)
            def link(doc):
                if doc.root == root:
                    return quote(Path(os.path.relpath(doc.path, (root / target).parent)).as_posix(), safe="/")
                # A workspace cannot link by a host-specific installed path.
                return quote(doc.canonical_id, safe=":/-._~")
            sections = role_sections(role, discover_documents(root, config), link=link)
            content = sections[region] or ("None." if region in modern else "")
            return (before + f"<!-- {region}:start -->\n" + content
                    + f"\n<!-- {region}:end -->" + after)

        def declaration(name: str, target: Path, folder: Path, role: str | None, region: str) -> View:
            target_name = target.as_posix()
            return View(name, ((config.source_root / folder / "*.md").as_posix(),),
                        target_name,
                        lambda root: render(root, target_name, role, region),
                        region, marker_prefix=marker_prefix)

        views = []
        if legacy_on:
            for doc in roles:
                target = config.source_root / doc.relative
                role = doc.relative.stem
                views.append(declaration(f"workstream-index-{role}", target,
                                         doc.relative.with_suffix(""), role, "workstreams"))
            for doc in roles:
                target = config.source_root / doc.relative
                role = doc.relative.stem
                views.append(declaration(f"shared-workstream-index-{role}", target,
                                         shared_folder, role, "shared-workstreams"))
            views.append(declaration("shared-workstream-index", config.source_root / "README.md",
                                     shared_folder, None, "shared-workstreams"))
        for doc in roles:
            target = config.source_root / doc.relative
            role = doc.relative.stem
            live = texts.get(root / target, "")
            if any(contains(live, region) for region in modern):
                for region in modern:
                    views.append(declaration(f"{region}-{role}", target,
                                             Path("."), role, region))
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


def _open_decisions(text: str) -> list[str]:
    """The starter's Owner decisions section uses open/closed Markdown boxes."""
    from .markdown import _heading_spans
    from .records import _live_lines

    headings = _heading_spans(text, 2)
    positions = [i for i, (title, _, _) in enumerate(headings)
                 if title == "Owner decisions"]
    if len(positions) != 1:
        raise ValueError("expected exactly one '## Owner decisions' section")
    index = positions[0]
    start = headings[index][2]
    end = headings[index + 1][1] if index + 1 < len(headings) else len(text)
    body = text[start:end]
    # Only top-level authored decision rows, not examples or nested subtasks.
    return [match[1].strip()
            for line in _live_lines(body)
            if (match := re.fullmatch(r"[-*+] \[ \] (.+)", line))
            and match[1].strip()]


def _render_now(workspace, root: Path) -> str:
    from .records import _read_source, load_records

    if root.resolve() != workspace.root:
        raise ValueError("now view must render in its declared workspace")
    text = (root / "README.md").read_text(encoding="utf-8")
    regions = _block_regions(text, "README.md")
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
            decisions.append(f"- {link}: {_now_label(decision)}")
    generated = (
        "\n### Active projects\n\n"
        + ("\n".join(active) if active else "None.")
        + "\n\n### Open decisions\n\n"
        + ("\n".join(decisions) if decisions else "None.")
        + "\n"
    )
    return text[:body_start] + generated + text[body_end:]


def _builtin_views(workspace) -> tuple[View, ...]:
    """A README now marker opts in; existing workspaces need no config change."""
    readme = workspace.root / "README.md"
    if readme.is_symlink() or not readme.is_file():
        return ()
    live = _blank_fences(readme.read_text(encoding="utf-8"))
    if not any(hit.group(1, 2) == ("block", "now")
               for hit in BLOCK_MARKER.finditer(live)):
        return ()
    return (View("now", ("otto.toml", "project plan.md and inputs.md files"),
                 "README.md", lambda root: _render_now(workspace, root),
                 region="block:now"),)


def load_views(workspace) -> tuple[tuple[View, ...], list[str]]:
    """Resolve built-in views and the declared trusted adapter factory."""
    registration = workspace.config.views
    indexes, index_errors = workstream_index_views(
        workspace.root, workspace.skill_config,
        marker_prefix=registration.marker_prefix if registration else None)
    from .templates import vision_summary_view
    builtins = _builtin_views(workspace) + indexes + vision_summary_view(workspace)
    if registration is None:
        return builtins, index_errors
    declaration = ("views", "register")
    error = lambda message: workspace.source_map.error(declaration, message)
    factory = workspace.export(registration.register, declaration=declaration)
    try:
        result = factory(workspace)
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
    return tuple(configured), [*index_errors, *errors]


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
