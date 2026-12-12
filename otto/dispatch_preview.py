"""Preview authored tasks in a trusted Otto workspace without starting workers."""
import argparse
import json
from pathlib import PurePosixPath

from .config import load_workspace
from .dispatch_project import project_cards
from .dispatch_types import Card, ScopeGraph, canonical_task
from .dispatch_views import LaneSelection, resolve_lane
from .ids import SourceLocation
from .records import load_records
from .relationships import RelationshipIndex, RelationshipSchema
from .templates import _contained, _file, _read, _relative, common_shape


def _project_rows(workspace, record, header):
    source = PurePosixPath(record.source.path).with_name("tasks.md").as_posix()
    where = SourceLocation(source, 1)
    path = _relative(workspace.root, source, where, "tasks.md must stay inside the workspace")
    _contained(path.parent, path, where, "tasks.md must stay inside its project pack")
    if not _file(path, where):
        raise ValueError(f"{record.ref}: missing task file {source}")

    def describe(task, row, order):
        # Show explicit refs even in mixed clauses. Their meaning and the
        # remaining prose stay unresolved until a trusted host binds them.
        refs = []
        for cell in row.depends_on.split(","):
            try:
                refs.append(canonical_task(cell.strip()))
            except ValueError:
                continue
        return Card(task, f"{source}:{row.line}", "", "", None, None, dependencies=refs,
                    fields={"outcome": row.outcome, "route": row.route,
                            "depends_on": row.depends_on, "scope": row.scope,
                            "proof": row.proof, "progress": row.progress})

    cards = project_cards(str(record.ref), _read(path, where), task_header=header,
                          bind=describe, resolve_dependencies=lambda card, row: None)
    return [{"task": c.task, "source": c.source, **c.fields, "dependencies": c.dependencies,
             "annotations": c.readiness_errors} for c in cards]


def preview(workspace, *, project=None, lane=None, release=None):
    """Return a read-only description. No readiness or closure is inferred."""
    if (project is None) == (lane is None) or (project is not None and release is not None):
        raise ValueError("choose a project or a lane with an optional release")
    batch = load_records(workspace)
    index = RelationshipIndex.from_batch(batch, schema=RelationshipSchema.from_workspace(workspace))
    projects = {str(r.ref): r for r in batch.records if r.ref.kind == "project"}
    if project is not None:
        if project not in projects:
            raise ValueError(f"unknown project {project!r}")
        selected = LaneSelection(project, None)
        members = (project,)
    else:
        def edges(kind, relation):
            return {str(r.ref): tuple(str(e.target) for e in index.outgoing(r.ref, relation))
                    for r in batch.records if r.ref.kind == kind}

        briefs = {str(r.ref): r.source.path for r in batch.records if r.ref.kind == "lane"}
        graph = ScopeGraph(f"workspace:{workspace.name}", edges("release", "has-lane"),
                           edges("lane", "includes-project"), dict.fromkeys(projects, ()))
        selected = resolve_lane(graph, lane=lane, release=release, briefs=briefs)
        members = graph.lane_projects[selected.scope]
        if not members:
            raise ValueError(f"{selected.scope} has no included projects")
    header = common_shape(workspace).task_header
    tasks = [row for member in members for row in _project_rows(workspace, projects[member], header)]
    return {"mode": "preview", "scope": selected.scope, "release": selected.release, "tasks": tasks}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--guide", action="store_true", help="show the installed dispatch guide")
    choice.add_argument("--project", metavar="project:slug")
    choice.add_argument("--lane", metavar="lane:slug")
    parser.add_argument("--release", metavar="release:id")
    args = parser.parse_args(argv)
    if args.release is not None and args.lane is None:
        parser.error("--release requires --lane")
    try:
        if args.guide:
            from .delivery import RESOURCES
            print((RESOURCES / "dispatch.md").read_text(encoding="utf-8"), end="")
            return
        report = preview(load_workspace("."), project=args.project, lane=args.lane, release=args.release)
        print(json.dumps(report, indent=2, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
