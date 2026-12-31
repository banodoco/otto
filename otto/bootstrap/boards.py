"""``otto board ...``: the board-write use cases and the authored-body check.

P3-R1.2b moved these decisions and effects out of ``otto.cli``: posting an
authored message, binding a scope to its board, repairing a conflicting root
and clearing an orphaned reservation all read the ``boards`` pack's grammar and
write through the one board-post effect.  ``check_authored_body`` refuses a
malformed authored body **before** any write; the CLI parses argv, calls one of
these use cases and renders nothing of its own.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .. import exits
from ..config import load_workspace
from . import board_post
from .board_receipts import configured_comment_check

def intervention_history(repo: str, issue: int, message, extra_types) -> list:
    """The records already on the board for this repeat's loop, for its write-time check.

    Every repeat was posted after its first attempt, so the board is read from
    that attempt to its newest comment, however long it is. A history that cannot
    be read refuses the post rather than passing as an empty one.
    """
    from datetime import datetime
    from .. import gh
    from ..packs.boards.comms import INTERVENTION_TYPE, intervention_history, parse_field_block
    from ..packs.boards.boards import BoardFormatError, parse_message

    origin = parse_field_block(message.body).get("origin", "").strip("`<>")
    if not origin:
        return []  # a first attempt has no history
    linked = re.fullmatch(
        r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)#issuecomment-(\d+)", origin)
    authenticate = configured_comment_check(extra_types=extra_types)
    comments = []
    try:
        since = ""
        if linked:
            original = gh.read(f"/repos/{linked[1]}/issues/comments/{linked[3]}")
            if authenticate is not None:
                authenticate(original, f"{linked[1]}#{linked[2]}")
            comments.append(original)
            since = f"since={original['created_at']}&"
        page = 1
        while True:
            rows = gh.read(f"/repos/{repo}/issues/{issue}/comments?{since}per_page=100&page={page}")
            if authenticate is not None:
                # Only this loop's receipts can change its lifecycle decision.
                for row in rows:
                    try:
                        candidate = parse_message(row.get("body") or "", extra_types=extra_types)
                    except BoardFormatError:
                        continue
                    fields = parse_field_block(candidate.body)
                    if (candidate.run == message.run and candidate.message_type == INTERVENTION_TYPE
                            and (row.get("html_url") == origin
                                 or fields.get("origin", "").strip("`<>") == origin)):
                        authenticate(row, f"{repo}#{issue}")
            comments.extend(rows)
            if len(rows) < 100:
                break
            page += 1
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"REFUSED: INTERVENTION repeat not checked, earlier attempts unread: {exc}") from exc
    return intervention_history(
        [(row.get("body") or "", row.get("html_url") or "",
          datetime.fromisoformat(row["created_at"]))
         for row in comments
         if row.get("author_association") in ("OWNER", "MEMBER", "COLLABORATOR")
         or row.get("performed_via_github_app")],
        run=message.run, origin=origin, extra_types=extra_types)


def check_authored_body(workspace, message, target: str, *, gate_facts=(),
                         observe=None) -> tuple[str, ...]:
    """Refuse a malformed authored body **before** any write, and evaluate its gates.

    An ``INTERVENTION`` is refused when :func:`otto.packs.boards.checkin.lint_intervention`
    finds a problem. Four further checks, all on human-authored bodies only: a ``DEEP`` record must go to
    the workspace's one declared Deep Dive log, an authored ``REQUEST`` body's
    ``FLOW:`` lines must be well-formed, an authored check-in body must be
    structurally sound (:func:`otto.packs.boards.comms.lint_authored_checkin` — a malformed
    line, a ``blocked=N`` naming no N ``gate:``/``ask:`` evidence lines, or one
    slot claimed twice in one message), and the gate facts **already recorded**
    on the role's prior board record (BC-4a, ``gate_facts``) are evaluated at
    posting time through ``otto.packs.boards.comms``'s one shared predicate.

    The check-in rule is **routine-only**. A ``STATUS`` — the terminal check-in
    line — is refused before any write, while every other type, each interrupt
    type and a scheduled ``DEEP`` included, is **warned about on stderr and still
    posted**: the advisory lint can never hide an emergency and weakens no
    pre-existing mandatory check. None of the checks runs inside
    ``otto.packs.boards.boards.post_message``, so typed dispatch payloads that merely carry a
    ``FLOW`` value, a ``check-in`` word or reuse a type are never rewritten or
    refused.

    The gate evaluation is **not** a refusal and is **not** an authority over the
    write: it returns the honest verdict lines (``cleared`` / ``pending`` /
    ``unknown``) for the caller to report, derived from the recorded gate rather
    than from a refusal. A ``cleared`` gate makes the next action *due* without
    proving the downstream task complete, and an API failure, a missing page or
    insufficient permission is ``unknown`` — never ``cleared``.
    """
    from datetime import datetime, timezone
    from ..packs.boards import comms as comms_module

    log = workspace.config.deep_dive_log if workspace is not None else None
    comms_module.require_log_home(message.message_type, target, log)
    problems = comms_module.lint_authored_request(message.message_type, message.body)
    if problems:
        raise ValueError("REFUSED: malformed FLOW line — " + "; ".join(problems))
    problems = comms_module.lint_authored_checkin(message.body)
    if problems:
        if message.message_type == comms_module.ROUTINE_TYPE:
            raise ValueError("REFUSED: malformed check-in — " + "; ".join(problems))
        emitter.err(f"otto: check-in lint warning (advisory; {message.message_type} posted anyway) — "
              + "; ".join(problems))
    if message.message_type == comms_module.INTERVENTION_TYPE:
        repo, _, issue = target.rpartition("#")
        prior = intervention_history(
            repo, int(issue), message,
            workspace.config.board_type_extensions if workspace else None)
        problems, warnings = comms_module.lint_authored_intervention(
            message, now=datetime.now(timezone.utc), prior=prior)
        if problems:
            raise ValueError("REFUSED: malformed INTERVENTION — " + "; ".join(problems))
        for warning in warnings:
            emitter.err(f"otto: intervention warning: {warning}")
    if not gate_facts:
        return ()
    return comms_module.gate_report(gate_facts, observe=observe)


def gate_observer():
    """One reader of a recorded gate's authoritative state, or an honest ``unknown``.

    ``otto.gh.read`` fetches the prerequisite's own page at posting time (never a
    cache, a fixture or a guess); the page is normalized by
    :func:`otto.packs.boards.comms.gate_observation`. Any failure -- a missing page,
    insufficient permission or an API error -- is returned as an error
    observation, so the verdict is ``unknown`` and is **never** ``cleared``.
    """

    def observe(reference):
        from .. import gh
        from ..packs.boards.comms import gate_observation

        try:
            payload = gh.read(
                f"/repos/{reference.repository}/issues/{reference.number}")
        except Exception as exc:  # a failed read is unknown, never a cached answer
            return gate_observation(None, error=f"{type(exc).__name__}: {exc}")
        return gate_observation(payload)

    return observe


def post(args) -> int:
    from ..packs.boards import boards
    from ..packs.boards.boards import parse_message

    workspace = (load_workspace(args.root, validate_registrations=False)
                 if (args.root / "otto.toml").is_file() else None)
    extra_types = workspace.config.board_type_extensions if workspace else {}
    # HB-2d: read the named project's task rows at write time so a
    # GO/RESERVE/RELEASE task: naming no existing row is refused before posting.
    if workspace is not None:
        projects_dir = workspace.paths.get("kinds.project", args.root / "projects")
    elif (args.root / "dev" / "projects").is_dir():
        projects_dir = args.root / "dev" / "projects"
    else:
        projects_dir = args.root / "projects"
    if getattr(args, "project", None):
        tasks_file = projects_dir / args.project / "tasks.md"
        if not tasks_file.is_file():
            raise ValueError(f"unknown project {args.project!r}: no tasks.md at {tasks_file}")
        task_files = [tasks_file]
    else:
        task_files = sorted(projects_dir.glob("*/tasks.md")) if projects_dir.is_dir() else []
    raw = (sys.stdin.read() if args.message_file == Path("-")
           else args.message_file.read_text(encoding="utf-8"))
    message = parse_message(raw, extra_types=extra_types)
    check_authored_body(workspace, message, f"{args.repo}#{args.issue}")
    # Opus 5.5 invariant 2: `--interrupt` promotes a non-interrupt type so it
    # wakes its recipient, but only with an explicit --reason (and within the
    # caller's rate cap). A refused promotion never posts, so it cannot wake.
    refusal = boards.interrupt_gate(message.message_type,
                                    interrupt=bool(getattr(args, "interrupt", False)),
                                    reason=getattr(args, "reason", None))
    if refusal:
        raise ValueError(refusal)
    if getattr(args, "interrupt", False):
        emitter.err(f"otto board post: --interrupt promoting {message.message_type} — "
              f"{args.reason}")
    created, result = board_post.post(
        message, repository=args.repo, issue=args.issue, run=args.run, actor=args.actor,
        actor_session=args.actor_session, extra_types=extra_types, reconcile=args.reconcile,
        logical_board=args.board, task_row_ids=boards.collect_task_row_ids(task_files),
        noun="board operation")
    if args.json:
        emitter.out(json.dumps(dict(result, created=created is not None), sort_keys=True))
    else:
        emitter.out(("created: " if created is not None else "confirmed: ") + result["url"])
    return exits.OK


def ensure(args) -> int:
    """HB-11: bind one scope to its board, creating it at most once."""
    from ..packs.boards.provisioning import ensure_board

    result = ensure_board(args.scope, args.bindings, args.repo, args.title,
                          body=args.body, reconcile=args.reconcile)
    if args.json:
        emitter.out(json.dumps(result, sort_keys=True))
    else:
        emitter.out(("created: " if result["created"] else "bound: ") + result["url"])
    return exits.OK


def repair_root(args) -> int:
    """Reconcile a conflicting local `board_routing` `root` row against the root issue body."""
    from ..packs.boards.boards import repair_board_root_run

    result = repair_board_root_run(args.repo, args.issue, run=args.run, poster=args.poster,
                                   dry_run=args.dry_run)
    if args.json:
        emitter.out(json.dumps(result, sort_keys=True))
    else:
        emitter.out(f"{result['status']}: {result['root']} run={result['declared_run']}")
    return exits.OK


def reset_reserved(args) -> int:
    """Clear one orphaned pre-attempt `reserved` row in the shared board send store."""
    from ..packs.boards.boards import reset_board_reserved

    result = reset_board_reserved(
        args.operation_id,
        args.attempt_id,
        evidence=args.evidence,
        dry_run=args.dry_run,
    )
    if args.json:
        emitter.out(json.dumps(result, sort_keys=True))
    else:
        emitter.out(f"{result['status']}: {result['operation_id']} attempt={result['attempt_id']}")
    return exits.OK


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
