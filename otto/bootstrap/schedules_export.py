"""``otto schedules export --format relay`` — the one generated projection (CL-4a).

Moved out of ``otto.cli`` (P3-R1.5). The decision (which projection, validated
against the pinned schema) and the file write are one library call, so the CLI
parses argv, calls :func:`run` and renders nothing of its own. The projection is
built through the single writer
:func:`otto.runtime.schedules.export_relay_projection` — never by calling the
read-only ``otto schedules`` and never through a second producer — so an export
the pinned consumer could not read is refused here rather than discovered
downstream.
"""
from __future__ import annotations

import json

from .. import exits


def run(args, *, out, err) -> int:
    """Project and write ``otto schedules export``; return its exit status."""
    from ..config import load_workspace
    from ..runtime.schedules import export_relay_projection, read_relay_projection

    if args.format != "relay":
        err("otto schedules export: --format relay is required")
        return exits.USAGE
    try:
        workspace = load_workspace(args.root, validate_registrations=False)
    except (OSError, ValueError) as exc:
        err(f"otto schedules export: the workspace declaration is invalid: {exc}")
        return exits.PENDING
    try:
        projection = read_relay_projection(
            export_relay_projection(workspace, bindings=workspace.config.comms.bindings))
    except (ValueError, TypeError) as exc:
        err(f"otto schedules export: {exc}")
        return exits.PENDING
    payload = json.dumps(projection, indent=2, sort_keys=True) + "\n"
    if args.out is not None:
        args.out.write_text(payload, encoding="utf-8")
        out(f"otto schedules export: wrote {len(projection['routes'])} route(s), "
            f"{len(projection['slots'])} slot(s) to {args.out}")
    else:
        out(payload, end="")
    return exits.OK
