"""``otto adherence``: read the per-tick record against the caller's grid.

P3-R1.2b moved this command out of ``otto.cli``.  The grid is the caller's: the
lanes to expect and the trailing windows to check come from the flags, never
from what the record happens to contain, so a window that wrote nothing is a
gap rather than an absent key.  The CLI parses argv, calls :func:`run` and
renders nothing of its own.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import exits

def run(args) -> int:
    """`otto adherence`: read the per-tick adherence record against a named grid.

    The grid is the caller's: the lanes to expect and the trailing windows to
    check come from the flags, never from what the record happens to contain —
    so a window that wrote nothing is a gap, not an absent key. This verb reads
    the record only: it installs nothing, wakes nothing and calls no model.
    """
    from datetime import datetime, timedelta, timezone

    from ..adherence import SERVED, evaluate, read_ticks, window_key, window_start

    record = Path(args.record).expanduser() if args.record else Path("control/adherence.jsonl")
    window_seconds = args.window_seconds
    if window_seconds <= 0:
        emitter.err("otto adherence: --window-seconds must be positive")
        return exits.USAGE
    if args.windows <= 0:
        emitter.err("otto adherence: --windows must be positive")
        return exits.USAGE

    moment = datetime.now(timezone.utc)
    if args.now:
        try:
            moment = datetime.fromisoformat(str(args.now).replace("Z", "+00:00"))
        except ValueError as exc:
            emitter.err(f"otto adherence: --now is not a timestamp: {exc}")
            return exits.USAGE

    ticks, error = read_ticks(record)
    latest = window_start(moment, width_seconds=window_seconds)
    windows = [window_key(latest - timedelta(seconds=window_seconds * step))
               for step in reversed(range(args.windows))]
    lanes = args.lane or sorted({tick.lane for tick in ticks if tick.lane})

    report = evaluate(ticks, lanes=lanes, windows=windows,
                      window_seconds=window_seconds,
                      artifact_windows=int(args.artifact_windows), now=moment)
    if error:
        report["state"] = "UNKNOWN"
        report["counts"] = {"served": 0, "missed": 0, "unknown": len(lanes)}
        report["read_error"] = error
        for lane in report["lanes"]:
            lane.update(state="UNKNOWN", reasons=["unreadable"])
            for cell in lane["windows"]:
                cell.update(state="UNKNOWN", reason="unreadable")
    report["record"] = str(record)

    if args.json:
        emitter.out(json.dumps(report, indent=2, sort_keys=True))
        return exits.OK if report["state"] == SERVED else exits.FAILURE

    emitter.out(f"otto adherence: {report['state']} — {len(lanes)} lane(s), "
          f"{len(windows)} window(s) of {window_seconds}s (record: {record})")
    if error:
        emitter.out(f"  unreadable record: {error}")
    for lane in report["lanes"]:
        age = lane["artifact_age_windows"]
        age_text = "no artifact" if age is None else f"artifact age {age} window(s)"
        emitter.out(f"  {lane['lane']}: {lane['state']} — {age_text}")
        for cell in lane["windows"]:
            digest = (cell.get("prompt_sha256") or "")[:12]
            body = (f"model={cell.get('model_id') or '-'} sha256={digest or '-'} "
                    f"bytes={cell.get('prompt_bytes') if cell.get('prompt_bytes') is not None else '-'}")
            reason = f" ({cell['reason']})" if cell.get("reason") else ""
            peak = cell.get("max_concurrency")
            workers = f" workers={peak}" if peak is not None else ""
            emitter.out(f"    {cell['window']} {cell['state']} "
                  f"{cell.get('outcome') or '-'} {body}{workers}{reason}")
    return exits.OK if report["state"] == SERVED else exits.FAILURE


# --------------------------------------------------------------------------- #
# the cli stratum's one output surface (injected; this module never imports it)
# --------------------------------------------------------------------------- #
#: ``otto.cli.emitter`` — the one home for the CLI's stdout/stderr writes (P3-2).
#: §2 lets ``bootstrap`` import ``core``/``workspace``/``engine``/``adapters`` and
#: the packs, but nothing may import ``cli/``, so the port arrives by
#: registration: ``otto.cli`` calls :func:`wire` as it imports this module.
emitter = None


def wire(output) -> None:
    """Declare the ``cli`` stratum's one output surface for these use cases."""
    global emitter
    emitter = output
