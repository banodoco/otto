"""``otto task-events sync|emit|show``: the append-only event ref at the CLI.

An application-stratum command surface, beside ``dated_cli``/``plan_cli``: it
binds :mod:`otto.task_events` — the one compare-and-swap store for
``refs/otto/tasks/<plan>`` — to a parser and a handler and owns no store, no
parser and no second home for execution state. ``otto.cli`` may import the
``application`` stratum and nothing lower (§2), so the one road from the command
line to the event engine runs through here, and per-task state is read and
written only through the store the bridge readers already use.

``emit`` and ``sync`` use the workspace's authoritative remote (``[task_events]``,
default ``origin``; ``local = true`` stays in this checkout). An ``emit`` is bound
to the card as it first observed it: a write by anyone else on that card refuses
it, while other cards may move.

No path here opens a pull request or edits ``tasks.md``; the ref is the one home.
"""
from __future__ import annotations

import json
from pathlib import Path

from .task_events import (KINDS, TaskEventRefusedError, TaskEventStore, card_generation,
                          custody_refusal, new_event, project_task_states, workspace_remote)

__all__ = ["add_command", "run"]


def add_command(commands):
    """Register ``otto task-events sync|emit|show`` on the command subparsers."""
    events = commands.add_parser(
        "task-events",
        help="append and read per-plan task events on refs/otto/tasks/<plan>",
        epilog=("Execution events (claims, ticks, holds, route overrides, board links, "
                "evidence) live on one append-only Git ref per plan, never in a pull "
                "request and never in a committed tasks.md cell. Reads and writes are "
                "the compare-and-swap engine in otto.task_events; this verb adds no "
                "second store."))
    subcommands = events.add_subparsers(dest="task_events_command", required=True)

    def _common(sub):
        sub.add_argument("--plan", required=True,
                         help="plan name naming refs/otto/tasks/<plan>")
        sub.add_argument("--repo", type=Path, default=None,
                         help="repository holding the ref (default: --root)")
        sub.add_argument("--json", action="store_true", help="print structured JSON")

    def _authority(sub):
        sub.add_argument("--remote", default=None,
                         help="authoritative remote (default: [task_events], else origin)")

    sync = subcommands.add_parser(
        "sync", help="reconcile the local ref with the remote's, publishing what "
                     "nothing has superseded")
    _common(sync)
    _authority(sync)

    emit = subcommands.add_parser(
        "emit", help="append one typed event under compare-and-swap")
    _common(emit)
    emit.add_argument("--task", required=True, help="task id the event is about")
    emit.add_argument("--kind", required=True, choices=KINDS)
    emit.add_argument("--actor", required=True,
                      help="the role or session recording the event; a claim or release is "
                           "for this holder unless --meta names one")
    emit.add_argument("--commit", help="head commit the event names, if any")
    emit.add_argument("--route", help="standing route override target (route_override)")
    emit.add_argument("--reason", help="hold reason (hold)")
    emit.add_argument("--board", help="board reference, e.g. owner/repo#1 (board_ref)")
    emit.add_argument("--meta", help="a JSON object of extra fields: a tick needs its receipt, "
                                     "'{\"status\": \"[x] [MERGED](url)\"}'; a submission stays "
                                     "open, '{\"status\": \"[ ] [PR](url)\"}' on evidence; a "
                                     "blocking review is evidence with "
                                     "'{\"verdict\": \"HOLD\"}', which consumes the round and "
                                     "shows the card held and open (verdicts go on evidence, "
                                     "or ACCEPT on a tick); release another's claim with "
                                     "'{\"holder\": \"<claimer>\"}'")
    _authority(emit)

    show = subcommands.add_parser(
        "show", help="print the projected per-task states of the plan's event ref")
    _common(show)
    return events


def run(args, *, out, workspace=None) -> int:
    """Run the selected verb; the store raises ``ValueError`` for bad input.

    ``workspace`` declares the authoritative remote; without one it is ``origin``.
    """
    repo = args.repo or args.root
    remote = None
    if args.task_events_command != "show":
        remote = args.remote or workspace_remote(workspace)
    store = TaskEventStore(repo, args.plan, remote=remote)
    if args.task_events_command == "sync":
        commit = store.sync()
        if args.json:
            out(json.dumps({"plan": args.plan, "ref": store.ref, "commit": commit},
                           indent=2, sort_keys=True))
        else:
            out(f"{store.ref} {commit or '(absent)'}")
        return 0
    if args.task_events_command == "show":
        commit = store.head()
        events = store.read(commit)
        states = project_task_states(events)
        if args.json:
            out(json.dumps({
                "plan": args.plan, "ref": store.ref, "commit": commit,
                "events": [event.to_dict() for event in events],
                "tasks": {task: _state_dict(state) for task, state in sorted(states.items())}},
                indent=2, sort_keys=True))
        else:
            out(f"{store.ref} {commit or '(absent)'}")
            for task, state in sorted(states.items()):
                out(f"{task} · {_state_line(state)}")
        return 0
    event = new_event(args.plan, args.task, args.kind, args.actor, commit=args.commit,
                      route=args.route, reason=args.reason, board=args.board,
                      meta=_meta(args.meta))
    holder = (event.meta or {}).get("holder") or args.actor
    # The card this command decides on, observed before its first attempt.
    tip = store.tip()
    generation = card_generation(store.read(tip) if tip else [], args.task, args.kind, event.meta)

    def check(events):
        state = project_task_states(events).get(args.task)
        if reason := custody_refusal(state, args.kind, holder):
            raise TaskEventRefusedError(reason)
        if card_generation(events, args.task, args.kind, event.meta) != generation:
            raise TaskEventRefusedError(
                f"task {args.task} changed since this command observed it; inspect with "
                f"`otto task-events show --plan {args.plan}` before retrying")
        return True

    commit = store.append_with_retry([event], check=check)
    if args.json:
        out(json.dumps({"plan": args.plan, "ref": store.ref, "commit": commit,
                        "event": event.to_dict()}, indent=2, sort_keys=True))
    else:
        out(f"{store.ref} {commit}")
    return 0


def _meta(text):
    """``--meta`` parsed as one JSON object, or ``None`` when it is not given."""
    if text is None:
        return None
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"--meta must be a JSON object: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("--meta must be a JSON object")
    return value


def _state_dict(state) -> dict:
    """One projected task state as the ``show --json`` payload reads it."""
    return {"task_id": state.task_id, "done": state.done, "commit": state.commit,
            "held": state.held, "hold_reason": state.hold_reason, "route": state.route,
            "claimer": state.claimer, "board_ref": state.board_ref,
            "status": state.status, "verdict": state.verdict,
            "review_consumed": state.review_consumed, "last_event_ts": state.last_event_ts}


def _state_line(state) -> str:
    """One projected task state as one human line."""
    status = "unknown" if state.done is None else ("done" if state.done else "open")
    parts = [status]
    if state.held:
        parts.append(f"held ({state.hold_reason})" if state.hold_reason else "held")
    for name in ("claimer", "route", "board_ref", "verdict"):
        value = getattr(state, name)
        if value:
            parts.append(f"{name}={value}")
    if state.review_consumed and not state.done:
        parts.append("review consumed")
    if state.commit:
        parts.append(f"commit={state.commit}")
    return " · ".join(parts)
