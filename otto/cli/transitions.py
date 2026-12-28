"""``otto transitions`` — module-free declared-transition inspection (list/show).

Split out of ``otto.cli`` (P3-2). The handler is a move: the declaration engine
and the one output emitter are injected by the facade, so this module imports
nothing from ``otto`` and the strata DAG is unchanged.
"""
from __future__ import annotations

from typing import Any, Callable


def run(args: Any, *, out: Callable[..., None], err: Callable[[str], None],
        declarations: Any) -> int:
    """Run ``otto transitions list|show`` and return its exit status."""
    workspace = declarations.load_declaration_workspace(args.root)
    registration = workspace.config.transitions
    if registration is None or registration.directory is None:
        if args.transitions_command == "list":
            return 0
        err(f"unknown declared transition {args.name!r}")
        return 1
    found, errors = declarations.discover_declarations(
        workspace.root, registration.directory, config_source=workspace.source_map)
    if args.transitions_command == "list":
        if errors:
            for error in errors:
                err(str(error))
            return 1
        for declaration in found:
            out(f"{declaration.name} — {declaration.description} ({declaration.path})")
        return 0
    # show
    for declaration in found:
        if declaration.name == args.name:
            text = (workspace.root / declaration.path).read_text(encoding="utf-8")
            out(text, end="" if text.endswith("\n") else "\n")
            return 0
    relevant = [e for e in errors
                if e.source.path.endswith(f"/{args.name}.toml")
                or e.source.path == f"{registration.directory}/{args.name}.toml"]
    for error in relevant or errors:
        err(str(error))
    if not relevant:
        err(f"unknown declared transition {args.name!r}")
    return 1
