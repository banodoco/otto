"""``otto transitions`` — module-free declared-transition inspection (list/show).

Split out of ``otto.cli`` (P3-2). The handler is a move: the declaration engine,
the one output emitter and the one status home (``otto.exits``) are injected by
the facade, so this module imports nothing from ``otto`` and the strata DAG is
unchanged.
"""
from __future__ import annotations

from typing import Any, Callable


def run(args: Any, *, out: Callable[..., None], err: Callable[[str], None],
        declarations: Any, exits: Any) -> int:
    """Run ``otto transitions list|show`` and return its exit status.

    ``exits`` is the one status home (``otto.exits``), injected by the facade so
    the code is named once rather than re-decided here.
    """
    workspace = declarations.load_declaration_workspace(args.root)
    registration = workspace.config.transitions
    if registration is None or registration.directory is None:
        if args.transitions_command == "list":
            return exits.OK
        err(f"unknown declared transition {args.name!r}")
        return exits.FAILURE
    found, errors = declarations.discover_declarations(
        workspace.root, registration.directory, config_source=workspace.source_map)
    if args.transitions_command == "list":
        if errors:
            for error in errors:
                err(str(error))
            return exits.FAILURE
        for declaration in found:
            out(f"{declaration.name} — {declaration.description} ({declaration.path})")
        return exits.OK
    # show
    for declaration in found:
        if declaration.name == args.name:
            text = (workspace.root / declaration.path).read_text(encoding="utf-8")
            out(text, end="" if text.endswith("\n") else "\n")
            return exits.OK
    relevant = [e for e in errors
                if e.source.path.endswith(f"/{args.name}.toml")
                or e.source.path == f"{registration.directory}/{args.name}.toml"]
    for error in relevant or errors:
        err(str(error))
    if not relevant:
        err(f"unknown declared transition {args.name!r}")
    return exits.FAILURE
