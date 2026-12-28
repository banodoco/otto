"""Compose delivery setup and the optional software release commands.

The project packs and any adopted release/lane records are inputs, not output
of a migration. This module owns only the delivery-specific desired bytes and
canonical selection. Setup uses repo_setup.preview_setup/apply_setup. Finalization
uses the transition runner and its snapshot-checked record writer.
"""
from dataclasses import replace
from pathlib import Path
import re
from string import Template
import tempfile
import tomllib

from ...engine import repo_setup
from ...config import WorkspaceReader, read_declaration
from ...ids import RecordRef, identity_from_path
from ...pipelines import load_pipeline, load_pipelines, traverse
from ...core.documents import matches as _matches
from ...records import RecordBatch, load_records, read_record
from ...relationships import RelationshipSchema, RelationshipIndex
from ...templates import PACKAGE_ROOT


RESOURCES = PACKAGE_ROOT / "templates" / "delivery"


def _regular_bytes(path):
    before = repo_setup._setup_observe(path)
    if before is None or before["kind"] != "file":
        raise ValueError(f"missing or foreign delivery source: {path}")
    content = path.read_bytes()
    if repo_setup._setup_hash(content) != before["sha256"]:
        raise ValueError(f"delivery source changed during observation: {path}")
    return content


def _declaration(original, *, planning_origins=None, planning_ref=None):
    import json
    from .delivery_guards import validate_planning_trust

    raw = tomllib.loads(original.decode("utf-8"))
    kinds = set(raw.get("kinds", {})) | {k["name"] for k in raw.get("record_kinds", [])}
    relations = {r["name"] for r in raw.get("relation_kinds", [])}
    selected = (kinds & {"release", "lane"}, relations & {"has-lane", "includes-project"})
    if selected == ({"release", "lane"}, {"has-lane", "includes-project"}):
        desired = original
    else:
        if any(selected):
            raise ValueError("partial delivery declaration; reconcile local policy before setup")
        if "kinds" not in raw or "record_kinds" in raw or "ids" in raw:
            raise ValueError("delivery setup requires compact kinds or an existing complete delivery declaration")
        desired = original + b"\n\n" + (RESOURCES / "declarations.toml").read_bytes()
    if "delivery" in raw:
        existing = validate_planning_trust(raw["delivery"])
    else:
        existing = None
    if planning_origins is None and planning_ref is None:
        return desired
    values = {"planning_origins": list(planning_origins) if isinstance(planning_origins, (list, tuple))
              else planning_origins, "planning_ref": planning_ref}
    supplied = validate_planning_trust(values)
    if existing is not None:
        if existing != supplied:
            raise ValueError("conflicting delivery trust declaration; reconcile local policy before setup")
        return desired
    return desired + ("\n\n[delivery]\nplanning_origins = "
                      + json.dumps(values["planning_origins"], ensure_ascii=False)
                      + "\nplanning_ref = " + json.dumps(planning_ref, ensure_ascii=False)
                      + "\n").encode("utf-8")


def _record_paths(batch, refs):
    resolver = batch.resolver()
    paths = {}
    for ref in refs:
        try:
            path = resolver.source_for(ref).path
        except KeyError:
            raise ValueError(f"missing canonical delivery record: {ref}") from None
        paths[ref] = path
    return paths


def _new_records(workspace, batch, stage, release, lane, projects, *, software_release=False):
    for ref in (release, lane):
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", ref.id):
            raise ValueError(f"new delivery record requires a lowercase slug: {ref}")
    paths = {release: f"releases/{release.id}.md",
             lane: f"releases/{release.id}/briefs/{lane.id}.md"}
    replacements = {"release": release.id, "lane": lane.id,
                    "draft_start": "" if software_release else "~~~markdown",
                    "draft_end": "" if software_release else "~~~",
                    "projects": "\n".join(f"| includes-project | {ref} | included |" for ref in projects)}
    files, existing = {}, {}
    records, rows = list(batch.records), list(batch.relationships)
    for ref, path in paths.items():
        kind = next(k for k in workspace.record_kinds if k.name == ref.kind)
        target = repo_setup._setup_path(workspace.root, path)
        relative = target.relative_to(workspace.paths[kind.root]).as_posix()
        if (kind.reader == "adapter" or not any(_matches(relative, p) for p in kind.files)
                or identity_from_path(ref.kind, workspace.ids[ref.kind], path) != ref.id):
            raise ValueError(f"new delivery path does not match local declaration: {path}")
        content = Template((RESOURCES / f"{ref.kind}.md").read_text(encoding="utf-8"))
        desired = content.substitute(replacements).encode("utf-8")
        observed = repo_setup._setup_observe(target)
        if observed is not None:
            existing[path] = _regular_bytes(target)
            if _record_paths(batch, (ref,))[ref] != path:
                raise ValueError(f"conflicting canonical delivery destination: {path}")
        else:
            # Read the two proposed records with the same canonical reader in
            # scratch. No project, workspace or authored source is copied.
            scratch = stage / path
            scratch.parent.mkdir(parents=True, exist_ok=True)
            scratch.write_bytes(desired)
            proposed = read_record(replace(workspace, root=stage, sources={kind.name: (path,)}),
                                   kind, path)
            records.extend(proposed.records)
            rows.extend(proposed.relationships)
        files[path] = desired
    from .delivery_navigation import enabled, seed_record_links
    proposed = RecordBatch(tuple(records), tuple(rows))
    if enabled(workspace.root):
        seed_record_links(workspace, proposed, paths, files)
    for path, current in existing.items():
        if current != files[path]:
            raise ValueError(f"foreign or conflicting delivery destination: {path}")
    return proposed, files


def delivery_setup(repo_root, workspace_root, *, release, lane, projects, owner, intake,
                   context=None, candidate=False, create_records=False,
                   reviewed_updates=None, preview_id=None,
                   planning_origins=None, planning_ref=None, software_release=False):
    """Preview an explicit delivery selection, or apply the exact preview ID.

    Pass canonical identity strings, not titles. The default adopts existing
    records without regenerating them. create_records=True is only for new
    records at the packaged paths (or a converged identical retry). Select
    software_release=True to start the new release as a Draft. Projects
    must already exist, e.g. through templates.create_project. A changed
    otto.toml requires the caller's reviewed update in F-3's exact format.
    Context carries independently confirmed authority/custody references; this
    function never authenticates them or grants GO. Candidate is explicit.
    Supply both planning trust fields to establish workspace-local policy;
    omitting both leaves any existing declaration intact or trust absent.
    """
    repo = repo_setup._setup_root(Path(repo_root))
    root = repo_setup._setup_root(Path(workspace_root))
    if not root.is_relative_to(repo):
        raise ValueError("delivery workspace must be inside its repository root")
    config = repo_setup._setup_path(root, "otto.toml")
    before = _regular_bytes(config)
    desired = _declaration(before, planning_origins=planning_origins, planning_ref=planning_ref)
    config_target = config.relative_to(repo).as_posix()
    updates = reviewed_updates or {}
    if set(updates) - {config_target}:
        raise ValueError("delivery setup only accepts a reviewed configuration update")
    if isinstance(projects, str):
        raise ValueError("delivery projects must be a nonempty collection of canonical identities")
    release, lane = RecordRef("release", release), RecordRef("lane", lane)
    projects = tuple(RecordRef("project", project) for project in projects)
    if not projects or len(set(projects)) != len(projects):
        raise ValueError("delivery requires nonempty, distinct canonical projects")
    if context is not None and (not isinstance(context, dict) or "delivery" in context):
        raise ValueError("delivery setup context must not replace the canonical delivery selection")

    with tempfile.TemporaryDirectory(prefix="otto-delivery-preview-") as temporary:
        stage = Path(temporary).resolve()
        declaration = stage / "otto.toml"
        declaration.write_bytes(desired)
        data, source = read_declaration(declaration, display_path="otto.toml")
        # Use the existing declaration/discovery validator on the actual root,
        # with proposed bytes, before any effects. Local declarations remain local.
        workspace = WorkspaceReader(root, data, source).validate()
        schema = RelationshipSchema.from_workspace(workspace)
        defaults, location = read_declaration(RESOURCES / "declarations.toml")
        expected = RelationshipSchema.from_declarations(
            ("release", "lane", "project"), defaults["relation_kinds"], location)
        for name, rule in expected.relation_kinds.items():
            if schema.relation_kinds.get(name) != rule:
                raise ValueError(f"conflicting local delivery relation: {name}")
        batch = load_records(workspace)
        project_paths = _record_paths(batch, projects)
        for path in project_paths.values():
            if Path(path).name != "plan.md":
                raise ValueError(f"delivery project must use its canonical pack: {path}")
            for name in ("plan.md", "inputs.md", "tasks.md"):
                _regular_bytes(repo_setup._setup_path(root, (Path(path).parent / name).as_posix()))
        files = {}
        if create_records:
            batch, files = _new_records(workspace, batch, stage, release, lane, projects,
                                        software_release=software_release)
        canonical = _record_paths(batch, (release, lane, *projects))
        for ref, path in canonical.items():
            if path not in files:
                _regular_bytes(repo_setup._setup_path(root, path))
        index = RelationshipIndex.from_batch(batch, schema=schema)
        if lane not in {edge.target for edge in index.outgoing(release, "has-lane")}:
            raise ValueError(f"{release} does not govern {lane}")
        if set(projects) != {edge.target for edge in index.outgoing(lane, "includes-project")}:
            raise ValueError(f"selected projects differ from canonical membership of {lane}")
        pipeline = load_pipeline(RESOURCES / "delivery.toml", schema)
        selected = {path.refs for path in traverse(pipeline, index, release) if path.refs[1] == lane}
        if selected != {(release, lane, project) for project in projects}:
            raise ValueError("delivery pipeline does not resolve the selected canonical hierarchy")
        pipeline_path = (workspace.paths["pipelines"] / "delivery.toml").relative_to(root).as_posix()
        pipeline_target = repo_setup._setup_path(root, pipeline_path)
        pipeline_bytes = (RESOURCES / "delivery.toml").read_bytes()
        # Keep a locally formatted equivalent pipeline, never replace local
        # policy. Different content is a create-only conflict at F-3.
        pipeline_before = repo_setup._setup_observe(pipeline_target)
        equivalent = False
        if pipeline_before is not None and pipeline_before["kind"] == "file":
            try:
                local_pipeline = tomllib.loads(_regular_bytes(pipeline_target).decode("utf-8"))
                equivalent = local_pipeline == tomllib.loads(pipeline_bytes.decode("utf-8"))
            except (UnicodeError, tomllib.TOMLDecodeError):
                pass
        if equivalent or pipeline_before is None:
            load_pipelines(workspace, schema=schema)
        if not equivalent:
            files[pipeline_path] = pipeline_bytes
        if canonical[release] == f"releases/{release.id}.md":
            navigation = repo_setup._setup_path(root, "releases/README.md")
            existing = repo_setup._setup_observe(navigation)
            if existing is None or existing["kind"] != "file":
                files["releases/README.md"] = (RESOURCES / "navigation.md").read_bytes()
        if desired != before or updates:
            files["otto.toml"] = desired

    files = {(root / path).relative_to(repo).as_posix(): content for path, content in files.items()}
    selection = {"release": str(release), "lane": str(lane),
                 "projects": [str(ref) for ref in projects],
                 "canonical_paths": {str(ref): path for ref, path in canonical.items()},
                 "pipeline": pipeline_path, "create_records": create_records}
    package = repo_setup._setup_package(tomllib.loads(before.decode("utf-8")).get("otto"), candidate=candidate)
    options = dict(owner=owner, intake=intake, package=package,
                   context={**(context or {}), "delivery": selection}, reviewed_updates=updates)
    if preview_id is not None:
        return repo_setup.apply_setup(repo, root, files, preview_id=preview_id, **options)
    return repo_setup.preview_setup(repo, root, files, **options)


def software_release_transitions(workspace, *, evidence, publication):
    """Select from transitions.register alongside the packaged delivery guards.

    evidence(ref) returns a trusted StateRead of the current release-final
    decision, approved Final SHA-256, canonical allocation, TD task states,
    agreed bar, identities and qualification packets by milestone. The local
    reader authenticates the cut, decision conditions, carry and receipts.
    publication(ref, cut, receipt) verifies actual publication at the recorded
    external locator. Only an explicit True confirms it. Neither command posts.
    """
    from .delivery_guards import _ref, _release_context, _verify_release
    from ...effects import record_from_template
    from ...transitions import Guard, Transition

    declaration = ("transitions", "register")
    observe = workspace.local_hook(evidence, declaration=declaration)
    published = workspace.local_hook(publication, declaration=declaration)

    def arguments(parser):
        parser.add_argument("--release", required=True)
        parser.add_argument("--base", required=True)

    def finalize(current, args):
        finals, records, index, sends = _release_context(current, args.base)
        record = records[_ref(records, "release", args.release)]
        path = record.source.path
        if path in finals or record.fields.get("Record state") != "Draft":
            return [f"{path}: select an editable Draft"]
        draft = _regular_bytes(current.root / path).decode()
        # Bind the template substitution to the live header identified by DS.
        # The shared record writer compares the entire Draft again under lock.
        line = record.field_locations["Record state"].line
        lines = draft.splitlines(keepends=True)
        if lines[line - 1].strip() != "**Record state:** Draft":
            return [f"{path}:{line}: expected the Draft header"]
        lines[line - 1] = lines[line - 1].replace("Draft", "Final")
        final = "".join(lines)
        _verify_release(current, records, index, record, final, sends, observe)
        args.effect = record_from_template(current.root, path, final, previous=draft)
        return []

    def receipt(current, args):
        finals, records, _, _ = _release_context(current, args.base)
        record = records[_ref(records, "release", args.release)]
        if record.source.path not in finals:
            return [f"{record.ref}: supply a trusted base containing Final"]
        if published(record.ref, record.fields["Cut"], record.fields["Publication receipt"]) is not True:
            return [f"{record.ref}: verify the publication receipt for this cut"]
        return []

    return (
        Transition("release-finalize", "Freeze the approved release record", arguments,
                   guards=(Guard("release-decision", finalize),),
                   effects=lambda current, args: (args.effect,)),
        Transition("release-publication", "Verify publication separately from Final", arguments,
                   guards=(Guard("publication-receipt", receipt),)),
    )
