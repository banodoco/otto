"""Command-line entry point for Otto."""

import argparse
from pathlib import Path
import sys
import subprocess
import re
import shutil
import json

from . import __version__, agent_tests, checks, transitions, views
from .config import load_skill_config, load_workspace
from .workstreams import render_workstreams, search_workstreams
from .pipelines import list_pipelines, show_pipeline
from .skills.builder import build_packages
from .skills.installer import install_packages
from .templates import PACKAGE_ROOT


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="otto",
        description="An importable framework for Markdown-first organisations.",
        epilog=(
            "Commands: new, list, check, views generate, skills build, "
            "skills check, skills install, pipeline list, pipeline show, guidance list, guidance show, "
            "workstreams, agent-test, transition."
        ),
    )
    parser.add_argument("--version", action="store_true", help="show Otto's version")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="workspace root")
    commands = parser.add_subparsers(dest="command")

    new = commands.add_parser("new", help="create a starter workspace")
    new.add_argument("directory", type=Path)
    new.add_argument("--name", help="workspace name (lowercase kebab-case)")
    new.add_argument("--without-vision", action="store_true", help="omit the structured vision scaffold")

    commands.add_parser("list", help="list workspace contents")
    guidance = commands.add_parser("guidance", help="read packaged and local guidance")
    guidance_commands = guidance.add_subparsers(dest="guidance_command", required=True)
    guide_list = guidance_commands.add_parser("list", help="list source identities and provenance")
    guide_list.add_argument("--json", action="store_true")
    guide_show = guidance_commands.add_parser("show", help="read a full source document by ID")
    guide_show.add_argument("identity")
    guide_show.add_argument("--json", action="store_true")
    workstreams = commands.add_parser("workstreams", help="find authored workstreams")
    workstreams.add_argument("--role", help="assigned role (filename stem)")
    workstreams.add_argument("--search", default="", help="search names, descriptions and discovery sections")
    workstreams.add_argument("--all", dest="all_roles", action="store_true", help="include other roles")
    shared = workstreams.add_mutually_exclusive_group()
    shared.add_argument("--shared", action="store_true", help="only shared workstreams")
    shared.add_argument("--no-shared", action="store_true", help="exclude shared workstreams")
    output = workstreams.add_mutually_exclusive_group()
    output.add_argument("--format", choices=("text", "xml", "json"), default="text")
    output.add_argument("--json", dest="format", action="store_const", const="json")
    agent_test = commands.add_parser("agent-test", help="run declared agent tests")
    agent_tests.add_arguments(agent_test)
    check = commands.add_parser("check", help="check the workspace")
    check.add_argument("--base")
    body = check.add_mutually_exclusive_group()
    body.add_argument("--event", type=Path)
    body.add_argument("--body-file", type=Path)

    transition = commands.add_parser("transition", help="validate and apply a named transition")
    transition.add_argument("--dry-run", action="store_true", help="show edits and posts without applying")
    transition.add_argument("name", help="registered transition name")
    transition.add_argument("arguments", nargs=argparse.REMAINDER,
                            help="transition arguments; use <name> --help for details")

    for group, description, children in (
        ("views", "manage views", ("generate",)),
        ("skills", "manage skills", ("build", "check", "install")),
        ("pipeline", "inspect pipelines", ("list", "show")),
    ):
        group_parser = commands.add_parser(group, help=description)
        subcommands = group_parser.add_subparsers(dest="subcommand", required=True)
        for child in children:
            command = subcommands.add_parser(child)
            if group == "skills" and child == "install":
                command.add_argument("--destination", type=Path, action="append")
                command.add_argument("--dry-run", action="store_true")
            if group == "pipeline" and child == "show":
                command.add_argument("pipeline")
                command.add_argument("record")

    return parser


def _new_workspace(directory: Path, name: str | None, *, vision: bool = True) -> int:
    """Create a fresh workspace without a checkout or an adapter."""
    target = directory.absolute()
    if name is None:
        name = re.sub(r"[^a-z0-9]+", "-", target.name.lower()).strip("-")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        raise ValueError("workspace name must be lowercase kebab-case; supply --name")
    # Leave room for the namespace hyphen and the stand-up skill's name.
    if len(name) > 55:
        raise ValueError("workspace name must be at most 55 characters; supply --name")
    if target.exists() or target.is_symlink():
        raise ValueError(f"workspace destination already exists: {target}")

    from .templates import starter_files

    files = dict(starter_files(vision=vision))
    files["otto.toml"] = (files["otto.toml"].decode("utf-8")
                          .replace('name = "workspace"', f'name = "{name}"')
                          .replace('skill_namespace = "workspace-"', f'skill_namespace = "{name}-"')
                          .encode("utf-8"))
    # Reserve the destination exclusively, including a race with mkdir.
    target.mkdir(parents=True, exist_ok=False)
    for relative, content in sorted(files.items()):
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content)
    # Reuse the packaged common pack, so TP-5's template is the one source.
    shutil.copytree(PACKAGE_ROOT / "templates" / "project",
                    target / "projects" / "templates" / "project")
    (target / "otto-version.txt").write_text(__version__ + "\n", encoding="utf-8")
    workspace = load_workspace(target)
    declared, errors = views.load_views(workspace)
    if errors:
        raise ValueError("; ".join(errors))
    views.sync(workspace.root, declared)
    # A new workspace must already pass check, including skill currency.
    build_packages(workspace.root, workspace.skill_config)
    print(f"Created {workspace.root}")
    return 0


def _workspace_registry(workspace, *, listing=False, include_prerequisite_errors=False):
    """Assemble the checks shared by CLI discovery, full runs and guard selection.

    Add the runner's always-check for opted-in workspaces, without duplicating
    a workspace's own agent-tests registration. Selected guards can opt in to
    prerequisite diagnostics without changing the full-run default.
    """
    entries = checks.workspace_registry(
        workspace, listing=listing,
        include_prerequisite_errors=include_prerequisite_errors)
    if ((workspace.root / agent_tests.CASES_DIR.parent).is_dir()
            and not any(entry.id == "agent-tests" for entry in entries)):
        entries += (checks.Check("agent-tests", "always",
                                 "Check agent-test cases and run sheets",
                                 lambda context: agent_tests.validate(context.root)),)
    return entries


def _dispatch(args, workspace) -> int:
    if args.command == "transition":
        receipt = transitions.invoke(workspace, args.name, args.arguments, dry_run=args.dry_run)
        print(receipt.render(), end="")
        return int(not receipt.ok)
    if args.command == "list":
        return checks.list_registry(_workspace_registry(workspace, listing=True))
    if args.command == "check":
        entries = _workspace_registry(workspace)
        context = checks.Context(workspace.root, args.base, args.event, args.body_file)
        return checks.run_registry(context, entries, ordered=True)
    if args.command == "views":
        declared, errors = views.load_views(workspace)
        if errors:
            for message in errors:
                print(message, file=sys.stderr)
            return 1
        for target in views.sync(workspace.root, declared):
            print(target)
        return 0
    if args.command == "skills":
        config = checks.skill_config(workspace)
        if args.subcommand == "check":
            errors = checks._skill_findings(workspace)
            for message in errors:
                print(message)
            return int(bool(errors))
        if args.subcommand == "build":
            actions = build_packages(workspace.root, config)
        else:
            actions = install_packages(workspace.root, config, args.destination,
                                       dry_run=args.dry_run)
        for action in actions:
            print(action)
        return 0
    if args.command == "pipeline":
        output = (list_pipelines(workspace) if args.subcommand == "list"
                  else show_pipeline(workspace, args.pipeline, args.record))
        print(output, end="")
        return 0
    raise AssertionError("unhandled command")


def _guidance(args) -> int:
    from dataclasses import replace
    from .skills.documents import discover_documents, document_provenance, _lookup, qualified_source_target
    from .skills.builder import _rewrite_links
    from .workstreams import render_role_document

    config = load_skill_config(args.root)
    inventory = discover_documents(args.root, config, include_replaced=True)
    if args.guidance_command == "list":
        records = [document_provenance(doc) for doc in inventory]
        if args.json:
            print(json.dumps(records, ensure_ascii=False, indent=2))
        else:
            for record in records:
                status = "effective" if record["effective"] else "replaced"
                print(f"{record['id']} [{status}; {record['kind']}] — {record['title']}")
        return 0
    # Supporting Markdown resources linked by a guidance document are
    # readable through the same explicit origin and contained target rule.
    from urllib.parse import unquote
    identity = (args.identity if any(doc.canonical_id == args.identity for doc in inventory)
                else unquote(args.identity))
    if ":resource/" in identity and not any(doc.canonical_id == identity for doc in inventory):
        from hashlib import sha256
        target = qualified_source_target(inventory, identity)
        if not target.is_file() or target.suffix.lower() != ".md":
            raise ValueError(f"guidance show needs a Markdown resource: {identity}")
        raw = target.read_bytes()
        source = raw.decode("utf-8")
        origin, path = identity.split(":resource/", 1)
        record = {"id": identity, "origin": origin, "path": path, "kind": "resource",
                  "content_sha256": sha256(raw).hexdigest(), "source": source}
        if args.json:
            print(json.dumps(record, ensure_ascii=False, indent=2))
        else:
            print(f"{identity} — {path}")
            print(f"Source SHA-256: {record['content_sha256']}")
            print(source, end="" if source.endswith("\n") else "\n")
        return 0
    doc = _lookup(inventory, identity)
    effective = tuple(item for item in inventory if item.effective)
    # Keep both the authored source and the derived role view available. Links
    # are resolved from the actual source before rendering cross-origin IDs.
    original = doc.source_text
    portable = _rewrite_links(doc, doc.root, portable=True, inventory=inventory)
    body = render_role_document(replace(doc, body=portable), effective)
    if args.json:
        print(json.dumps({**document_provenance(doc), "source": original,
                          "body": body}, ensure_ascii=False, indent=2))
    else:
        print(f"{doc.canonical_id} — {doc.source_path}")
        print(f"Source SHA-256: {doc.content_sha256}")
        print(original.split("\n---\n", 1)[0] + "\n---\n")
        print(body, end="" if body.endswith("\n") else "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Dispatch an Otto command and return its exit status."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.version:
        print(f"otto {__version__}")
        return 0
    if args.command is None:
        parser.error("a command is required")
    if args.command == "check" and bool(args.base) != bool(args.event or args.body_file):
        parser.error("--base and one of --event or --body-file must be supplied together")
    try:
        if args.command == "new":
            return _new_workspace(args.directory, args.name, vision=not args.without_vision)
        if args.command == "list" and args.root.is_dir():
            try:
                (args.root / "otto.toml").lstat()
            except FileNotFoundError:
                print("no otto.toml found", file=sys.stderr)
                return 0
        if args.command == "agent-test":
            return agent_tests.run(args.root, args)
        if args.command == "guidance":
            return _guidance(args)
        if args.command == "workstreams":
            result = search_workstreams(args.root, load_skill_config(args.root),
                                        role=args.role, query=args.search,
                                        all_roles=args.all_roles, shared_only=args.shared,
                                        include_shared=not args.no_shared)
            print(render_workstreams(result, args.format), end="")
            return 0
        workspace = load_workspace(args.root, validate_registrations=False)
        return _dispatch(args, workspace)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
