"""``otto graph resolve|capture`` — read-only reads against the configured remotes.

Split out of ``otto.cli`` (P3-2). The handler is a move, not a rewrite: the
release-graph engine and the one output emitter are injected by the facade, so
this module imports nothing from ``otto`` and the strata DAG is unchanged.
"""
from __future__ import annotations

import json
from typing import Any, Callable


def parse_repo_spec(spec: str) -> dict:
    """Parse ``NAME=URL[#BRANCH]`` (default branch ``main``)."""
    name, sep, rest = spec.partition("=")
    if not sep or not name or not rest:
        raise ValueError(f"repository must be NAME=URL[#BRANCH], got {spec!r}")
    url, hash_mark, branch = rest.partition("#")
    return {"name": name, "url": url, "branch": branch if hash_mark else "main"}


def run(args: Any, *, out: Callable[..., None], err: Callable[[str], None],
        release_graph: Any) -> int:
    """Run ``otto graph`` and return its exit status."""
    environment_error = release_graph.GraphEnvironmentError
    try:
        if args.graph_command == "capture":
            carried = (json.loads(args.carried.read_text(encoding="utf-8"))
                       if args.carried else [])
            repositories = [parse_repo_spec(spec) for spec in args.repo]
            text = release_graph.dumps(
                release_graph.capture_graph(args.release, repositories, carried))
            if args.out:
                args.out.write_text(text, encoding="utf-8")
            else:
                out(text, end="")
            return 0
        local = {}
        for spec in args.local:
            name, sep, path = spec.partition("=")
            if not sep or not name or not path:
                raise ValueError(f"--local must be NAME=PATH, got {spec!r}")
            local[name] = path
        resolution = release_graph.resolve_graph(
            release_graph.read_graph(args.graph), local=local or None)
        if args.json:
            out(json.dumps(resolution, sort_keys=True, indent=2))
        else:
            out(release_graph.render_resolution(resolution), end="")
        return 0 if resolution["ok"] else 1
    except environment_error as exc:
        err(str(exc))
        return exc.exit_code
