"""``otto gh`` — read GitHub endpoints and check rollups through the gh adapter.

Split out of ``otto.cli`` (P3-2). The handler is a move: the gh adapter and the
one output emitter are injected by the facade, so this module imports nothing
from ``otto`` and the strata DAG is unchanged.
"""
from __future__ import annotations

import json
from typing import Any, Callable


def run(args: Any, *, out: Callable[..., None], gh: Any) -> int:
    """Run ``otto gh`` and return its exit status."""
    if args.gh_command == "read":
        out(json.dumps(gh.read(args.endpoint, operation=args.operation),
                       ensure_ascii=False, indent=2))
        return 0
    rollup = (gh.watch(args.repository, args.number, interval=args.interval,
                       timeout=args.timeout, operation=args.operation)
              if args.watch
              else gh.checks(args.repository, args.number, operation=args.operation))
    out(json.dumps(rollup, ensure_ascii=False, indent=2) if args.json
        else gh.format_rollup(rollup))
    return gh.STATES[rollup["state"]]
