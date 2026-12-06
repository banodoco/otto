"""Registry contract and runner for repository checks."""
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Callable, Literal
import argparse
import json
import posixpath
import re
from urllib.parse import unquote

from .markdown import read_text, markdown_heading_anchors


@dataclass(frozen=True)
class Context:
    root: Path
    base: str | None = None
    event: Path | None = None
    body_file: Path | None = None


@dataclass(frozen=True)
class Check:
    id: str
    trigger: Literal["always", "pr"]
    description: str
    run: Callable[[Context], list[str]]

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id or any(c.isspace() for c in self.id):
            raise ValueError("check id must be a nonempty token")
        if self.trigger not in ("always", "pr"):
            raise ValueError("check trigger must be always or pr")
        if (not isinstance(self.description, str) or not self.description.strip()
                or "\n" in self.description or "\r" in self.description):
            raise ValueError("check description must be one nonempty line")
        if not callable(self.run):
            raise ValueError("check must be callable")


@dataclass(frozen=True)
class CheckPolicy:
    """Optional workspace policy for one built-in check.

    Unspecified fields retain the engine's own defaults. File patterns are
    checkout-relative, slash-separated globs; ** matches zero or more path
    components. Markdown scopes select sources, never link targets.
    """
    trigger: Literal["always", "pr"] | None = None
    description: str | None = None
    files: tuple[str, ...] | None = None
    exclude: tuple[str, ...] = ()
    required_files: tuple[str, ...] = ()
    located: bool | None = None
    message: str | None = None
    changed_only: bool = False
    allow_missing_output: bool = False

    def includes(self, path: Path) -> bool:
        return ((self.files is None or any(_matches(path, p) for p in self.files))
                and not self.excludes(path))

    def excludes(self, path: Path) -> bool:
        return any(_matches(path, p) for p in self.exclude)


def _matches(path: Path, pattern: str) -> bool:
    """Root-anchored, case-sensitive glob matching on path components."""
    parts, patterns = path.parts, tuple(pattern.split("/"))

    def match(i, j):
        if j == len(patterns):
            return i == len(parts)
        if patterns[j] == "**":
            return match(i, j + 1) or (i < len(parts) and match(i + 1, j))
        return (i < len(parts) and fnmatchcase(parts[i], patterns[j])
                and match(i + 1, j + 1))

    return match(0, 0)


def _finding(message, template, **fields):
    return message if template is None else template.format(message=message, **fields)


LINK = re.compile(r'(?<!!)\[[^\]\n]+\]\(([^)\n]+)\)')


def read(root: Path, path: Path) -> str:
    return read_text(root, path)


_FENCE = re.compile(r"(?ms)^\s*```.*?^\s*```[^\n]*$")


def _live_links(root, path):
    text = read(root, path)
    # Keep offsets and line breaks while ignoring the same fences as the
    # compatibility checks.
    live = _FENCE.sub(lambda hit: re.sub(r"[^\n]", " ", hit.group()), text)
    for hit in LINK.finditer(live):
        yield text.count("\n", 0, hit.start()) + 1, hit.group(1)


def local_links(root: Path, path: Path, *, located=False, message=None) -> list[str]:
    """Check paths, not GitHub-generated anchor fragments or external URLs."""
    missing = []
    for line, value in _live_links(root, path):
        target = value.strip().split(' "', 1)[0].strip('<>')
        if target.startswith(('#', '/', '//')) or re.match(r'^[a-z][\w+.-]*:', target, re.I):
            continue
        target = unquote(target.split('#', 1)[0].split('?', 1)[0])
        if target and not (root / path.parent / target).exists():
            location = f"{path.as_posix()}:{line}" if located else str(path)
            missing.append(_finding(f'{location}: missing link target {target}', message,
                                    path=path.as_posix(), line=line, target=target))
    return missing


def _markdown_paths(root, excluded=None):
    return sorted(p.relative_to(root) for p in root.rglob("*.md")
                  if ".git" not in p.relative_to(root).parts
                  and ".generated" not in p.relative_to(root).parts
                  and (excluded is None or not p.is_relative_to(excluded)))


def _source_paths(root, excluded, policy):
    """Select Markdown sources, union required literal paths, exclude history.

    The default discovery and errors are deliberately unchanged. Required
    sources are reported separately even if missing; an exclusion cannot
    silently hide a required source.
    """
    discovered = _markdown_paths(root, excluded)
    if not policy:
        return discovered
    selected = {path for path in discovered if policy.includes(path)}
    required = {Path(path) for path in policy.required_files}
    for path in required:
        if (policy.excludes(path) or ".git" in path.parts or ".generated" in path.parts
                or (excluded is not None and (root / path).is_relative_to(excluded))):
            raise ValueError(f"{path.as_posix()}: required Markdown source is excluded")
    return sorted(selected | required)


def _missing_source(root, path, policy):
    if policy and path.as_posix() in policy.required_files:
        if not (root / path).resolve().is_relative_to(root.resolve()):
            return f"{path.as_posix()}: required Markdown source is outside the workspace"
        if not (root / path).is_file():
            return f"{path.as_posix()}: missing Markdown source"
    return None


def _link_anchors(context, target_pattern=None, *, located=False, excluded=None,
                  markdown_only=False, policy=None):
    """A relative Markdown link with a fragment must name a heading in its target.

    Direct callers retain the historical explicit-pattern domain. Workspace
    declarations can only narrow the default Markdown target domain.
    """
    root = context.root

    def anchors(relative):
        return {anchor for _, _, anchor in markdown_heading_anchors(read(root, relative))}

    errors = []
    for path in _source_paths(root, excluded, policy):
        if missing := _missing_source(root, path, policy):
            errors.append(missing)
            continue
        for line, value in _live_links(root, path):
            address, _, fragment = value.strip().split(' "', 1)[0].strip("<>").partition("#")
            if not fragment or re.match(r"^([a-z][\w+.-]*:|/)", address, re.I):
                continue
            target = posixpath.normpath((path.parent / (address or path.name)).as_posix())
            if (markdown_only or target_pattern is None) and not target.endswith(".md"):
                continue
            if (target_pattern is not None and not re.fullmatch(target_pattern, target)):
                continue
            if (root / target).is_file() and fragment not in anchors(Path(target)):
                location = f"{path.as_posix()}:{line}" if located else path.as_posix()
                errors.append(_finding(
                    f"{location}: link to {target}#{fragment} matches no heading in that file; point the link at a heading that exists",
                    policy.message if policy else None, path=path.as_posix(), line=line,
                    target=target, fragment=fragment))
    return errors


def _body(context):
    if context.body_file:
        return context.body_file.read_text(encoding='utf-8')
    if context.event:
        return json.loads(context.event.read_text(encoding='utf-8')).get('pull_request', {}).get('body') or ''
    return ''


def skill_config(workspace):
    """Return the workspace's single resolved immutable skill configuration."""
    return workspace.skill_config


def _skill_findings(workspace, *, allow_missing_output=False):
    from .skills.builder import check_packages
    config = skill_config(workspace)
    if allow_missing_output:
        # A clean checkout can declare generated output optional until built.
        # Still validate source rendering and the output path's safety. An
        # existing (even empty) output must pass the full currency check.
        from .skills.builder import _output_root, expected_packages
        try:
            if not _output_root(workspace.root, config).exists():
                expected_packages(workspace.root, config)
                return []
        except (OSError, UnicodeError, ValueError) as exc:
            return [str(exc)]
    errors = check_packages(workspace.root, config)
    # The engine identifies the package and the affected file in these two
    # drift diagnostics. Attach that real path, never an invented line.
    located = []
    for message in errors:
        name, sep, detail = message.partition(": ")
        if sep and name.startswith(config.namespace) and re.fullmatch(r"[a-z0-9-]+", name):
            filename = {"generated SKILL.md is stale": "SKILL.md",
                        "ownership/source marker is stale": config.marker}.get(detail)
            if filename:
                message = f"{(config.output / name / filename).as_posix()}: {message}"
        located.append(message)
    return located


def _load_checks(workspace, generic_ids):
    registration = workspace.config.checks
    if registration is None:
        return ()
    declaration = ("checks", "register")
    error = lambda message: workspace.source_map.error(declaration, message)
    factory = workspace.export(registration.register, declaration=declaration)
    try:
        entries = factory(workspace)
    except ValueError as exc:
        if str(exc) in ("check id must be a nonempty token",
                       "check trigger must be always or pr",
                       "check description must be one nonempty line",
                       "check must be callable"):
            raise error(str(exc)) from exc
        raise error(f"cannot load adapter {workspace.config.adapters.module}: {exc}") from exc
    except Exception as exc:
        raise error(f"cannot load adapter {workspace.config.adapters.module}: {exc}") from exc
    invalid = f"adapter export {registration.register!r} returned an invalid check registry"
    if not isinstance(entries, tuple) or not all(isinstance(entry, Check) for entry in entries):
        raise error(invalid)
    ids = set(generic_ids)
    for entry in entries:
        if entry.id in ids:
            raise error(f"duplicate check id {entry.id!r}")
        ids.add(entry.id)
    return entries


def _ordered(messages):
    """Sort located findings by path and numerical line; retain unlocated bodies."""
    def key(message):
        match = re.match(r"^(.+?):([1-9]\d*): (.*)$", message, re.S)
        return (0, match[1], int(match[2]), match[3]) if match else (1, "", 0, message)
    return sorted(messages, key=key)


def _apply_policies(workspace, generic):
    """Apply declarations to the existing registry, never replace a check."""
    policies = workspace.config.check_policies
    by_id = {entry.id: entry for entry in generic}
    for id, policy in policies.items():
        key = ("check_policies", id)
        entry = by_id.get(id)
        if entry is None:
            raise workspace.source_map.error(key, f"unknown generic check id {id!r}")
        markdown = id in ("markdown-links", "link-anchors")
        scoped = markdown or id == "generated-views"
        for field, invalid in (
            ("files", policy.files is not None and not scoped),
            ("exclude", bool(policy.exclude) and not scoped),
            ("required_files", bool(policy.required_files) and not markdown),
            ("located", policy.located is not None and not markdown),
            ("changed_only", policy.changed_only and
             (id != "generated-views" or (policy.trigger or entry.trigger) != "pr")),
            ("allow_missing_output", policy.allow_missing_output and id != "skill-packages-current"),
        ):
            if invalid:
                raise workspace.source_map.error(key + (field,),
                                                 f"{field} is not supported by check {id!r}")

    def apply(entry):
        policy = policies.get(entry.id)
        if policy is None:
            return entry
        run = entry.run
        if policy.message is not None and entry.id not in ("markdown-links", "link-anchors"):
            def run(context):
                return [_finding(message, policy.message) for message in entry.run(context)]
        return replace(entry, trigger=policy.trigger or entry.trigger,
                       description=policy.description or entry.description, run=run)

    return tuple(apply(entry) for entry in generic)


def workspace_registry(workspace, *, listing=False, include_prerequisite_errors=False,
                       _check_delivery_clashes=True):
    """Assemble the fixed checks and local registrations around one workspace.

    Record and graph validation are lazy, shared between dependent checks, and
    report a failed upstream stage only at relationship-validity by default.
    Isolated check selection can opt in to its own prerequisite diagnostics.
    """
    from . import views
    from .conformance import PIPELINE_CONFORMANCE, check_pipeline_conformance
    from .records import load_records
    from .relationships import RelationshipIndex, RelationshipSchema
    from .templates import check_pack_shape

    root = workspace.root
    excluded = workspace.paths["skills_output"]
    policies = workspace.config.check_policies
    links_policy = policies.get("markdown-links")
    anchors_policy = policies.get("link-anchors")
    views_policy = policies.get("generated-views")
    skills_policy = policies.get("skill-packages-current")
    not_loaded = object()
    batch = schema = index = not_loaded
    record_errors = []
    graph_errors = []

    def records():
        nonlocal batch
        if batch is not_loaded:
            try:
                batch = load_records(workspace)
            except (OSError, ValueError) as exc:
                record_errors.append(str(exc))
                batch = None
        return batch

    def graph():
        nonlocal schema, index
        if index is not_loaded:
            current = records()
            if current is None:
                index = None
            else:
                try:
                    schema = RelationshipSchema.from_workspace(workspace)
                    index = RelationshipIndex.from_batch(current, schema=schema)
                except (OSError, ValueError) as exc:
                    graph_errors.append(str(exc))
                    index = None
        return index

    def pack(context):
        current = records()
        if current is None:
            return list(record_errors) if include_prerequisite_errors else []
        return check_pack_shape(workspace, current, base=context.base)

    def relations(context):
        graph()
        return record_errors + graph_errors

    def conformance(context):
        current = graph()
        if current is None:
            return record_errors + graph_errors if include_prerequisite_errors else []
        return check_pipeline_conformance(
            workspace, schema=schema, batch=batch, index=current)

    def markdown_links(context):
        errors = []
        located = (True if links_policy is None or links_policy.located is None
                   else links_policy.located)
        for path in _source_paths(root, excluded, links_policy):
            if missing := _missing_source(root, path, links_policy):
                errors.append(missing)
                continue
            errors.extend(local_links(root, path, located=located,
                                      message=links_policy.message if links_policy else None))
        return errors

    view_error = None
    declared_views, preflight = (), []
    try:
        declared_views, preflight = views.load_views(workspace)
    except ValueError as exc:
        if listing:
            raise
        view_error = str(exc)
    if listing and preflight:
        raise ValueError("; ".join(preflight))

    def generated_views(context):
        if view_error is not None:
            return [view_error]
        if not views_policy or preflight:
            return views.check_registered(workspace, declared_views, preflight)
        # Keep the safety guard over all declarations, even those out of scope.
        try:
            views._safe_targets(root, declared_views)
        except (OSError, ValueError) as exc:
            return [str(exc)]
        selected, errors = [], []
        for view in declared_views:
            if not views_policy.includes(Path(view.target)):
                continue
            try:
                if not views_policy.changed_only or (context.base and views.touched(view, root, context.base)):
                    selected.append(view)
            except (OSError, ValueError) as exc:
                errors.append(str(exc))
        return errors + views.check_registered(workspace, selected, [])

    generic = (
        Check("markdown-links", "always", "Check relative Markdown links", markdown_links),
        Check("link-anchors", "always", "Check relative Markdown headings",
              lambda context: _link_anchors(
                  context, workspace.config.link_anchor_target_pattern,
                  located=(True if anchors_policy is None or anchors_policy.located is None
                           else anchors_policy.located),
                  excluded=excluded, markdown_only=True, policy=anchors_policy)),
        Check("pack-shape", "always", "Check pack shape and templates", pack),
        Check("relationship-validity", "always", "Check declared relationships", relations),
        Check(PIPELINE_CONFORMANCE.id, PIPELINE_CONFORMANCE.trigger,
              PIPELINE_CONFORMANCE.description, conformance),
        Check("skill-packages-current", "always", "Check generated skill packages",
              lambda context: _skill_findings(workspace,
                  allow_missing_output=bool(skills_policy and skills_policy.allow_missing_output))),
        Check("generated-views", "always", "Check generated views", generated_views),
    )
    generic = _apply_policies(workspace, generic)
    local = _load_checks(workspace, (entry.id for entry in generic))
    from . import delivery_guards, transitions
    if not delivery_guards.delivery_selected(workspace):
        local_ids = {entry.id for entry in local}
        return generic + local + tuple(entry for entry in delivery_guards.inactive_checks(workspace)
                                       if entry.id not in local_ids)
    common = delivery_guards.register_checks(workspace)
    common_ids = {entry.id for entry in common}
    local_ids = {entry.id for entry in local}
    local = tuple(replace(entry, description=f"{entry.description} [adapter: {workspace.config.adapters.module}]")
                  if entry.id in common_ids else entry for entry in local)
    common = tuple(replace(entry, description=f"{entry.description} [package: otto.delivery_guards]")
                   for entry in common if entry.id not in local_ids)
    entries = generic + local + common
    if _check_delivery_clashes:
        transitions.workspace_registry(workspace, _check_ids={entry.id for entry in entries})
    return entries


def list_registry(registry):
    for entry in registry:
        print(f"{entry.id} {entry.trigger} {entry.description}")
    return 0


def run_registry(context, registry, *, ordered=False):
    failed = False
    for entry in registry:
        if entry.trigger == "always" or context.base:
            try:
                messages = entry.run(context)
            except (OSError, ValueError) as exc:
                if not ordered:
                    raise
                messages = [str(exc)]
            for message in (_ordered(messages) if ordered else messages):
                print(f"ERROR {entry.id}: {message}")
                failed = True
    return int(failed)


def main(argv=None, *, root=None, registry=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List each check's id, trigger and description")
    check = commands.add_parser("check", help="Run applicable checks")
    check.add_argument("--base")
    body = check.add_mutually_exclusive_group()
    body.add_argument("--event", type=Path)
    body.add_argument("--body-file", type=Path)
    args = parser.parse_args(argv)
    entries = () if registry is None else registry
    if args.command == "list":
        return list_registry(entries)
    if bool(args.base) != bool(args.event or args.body_file):
        parser.error("--base and one of --event or --body-file must be supplied together")
    context = Context(Path.cwd() if root is None else Path(root), args.base, args.event, args.body_file)
    return run_registry(context, entries)
