"""Opt-in navigation from declared release, lane and project relationships.

The workspace owns the prose around each block. Membership is read in both
directions, never inferred from paths, dates, status or a project's title.
"""
from pathlib import Path
from urllib.parse import quote
import os

from ...records import _read_source, load_records
from ...relationships import RelationshipIndex, RelationshipSchema
from ...views import View, _blank_fences, block_regions, _now_label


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
    from ...views import _with_marker

    nav = _Navigation(workspace, batch)
    for ref, path in paths.items():
        view = _record_view(nav, path, ref)
        text = files[path].decode("utf-8") + "\n## Navigation\n\n" + block(LINKS)
        rendered = _replace(text, path, LINKS, nav.record_links(path, ref))
        files[path] = _with_marker(view, rendered).encode("utf-8")


def refresh_after_creation(workspace, target):
    """Refresh the new plan and its indexes without running unrelated adapters."""
    from ...views import load_views, sync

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
