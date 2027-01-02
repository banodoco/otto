"""``otto comms ...``: the sender's declared lines, sends and lifecycle.

P3-R1.2b moved these decisions and effects out of ``otto.cli``.  Every verb
plans against the ``boards`` pack's one grammar, reconciles by the deterministic
message id before any retry, and posts through the one board-post effect; the
authored-body check and the gate observer are :mod:`otto.bootstrap.boards`'.
The CLI parses argv, calls :func:`run` and renders nothing of its own.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import exits
from ..config import load_workspace
from . import board_post
from .boards import check_authored_body, gate_observer
from .pin_instructions import remind

def _comms_sender(config, args, binding=None):
    """Enter the board-sender assignment this comms write publishes under.

    A provisioned host resolves its private profile from the concrete
    assignment its session names -- falling back to the actor/role the verb was
    given, and to the binding's trusted posters -- so ``otto comms send`` and
    ``otto comms dive-record`` find ``~/.config/otto/board-senders/<role>.toml``
    without ``OTTO_BOARD_POSTER``/``OTTO_BOARD_SEND_STORE``. An unprovisioned
    host keeps that environment pair: entering the context leaves ``resolve``'s
    fallback untouched."""
    from ..engine import board_sender
    from ..packs.boards.correspondence import CorrespondenceError, binding_for_session

    session = getattr(args, "actor_session", None)
    if binding is None and config is not None and session:
        try:
            binding = binding_for_session(config, session)
        except CorrespondenceError:
            binding = None
    name = (binding.assignment if binding is not None
            else getattr(args, "actor", None) or getattr(args, "role", None))
    trusted = tuple(binding.trusted) if binding is not None else ()
    return board_sender.assignment(name, session, trusted)


def run(args, *, records=None) -> int:
    """CL-2: the sender's declared lines, and one validated send with its receipt."""
    records = records or _comms_records
    from dataclasses import asdict

    from ..packs.boards import comms as comms_module
    from ..packs.boards.boards import BoardMessage
    from ..packs.boards.correspondence import binding_for_session

    if args.comms_command == "inbox":
        remind(args.root, args.role, args.session, err=emitter.err)
    elif args.comms_command == "check-in":
        remind(args.root, args.role, args.actor_session, err=emitter.err)
    workspace = load_workspace(args.root, validate_registrations=False)
    config = workspace.config.comms
    if args.comms_command == "lines":
        binding = binding_for_session(config, args.session) if args.session else None
        if binding is None and not args.role:
            raise ValueError("comms lines needs --role, or --session to resolve it")
        role = binding.role if binding is not None else args.role
        lines = tuple(config.lines.get(role) or ())
        if args.json:
            emitter.out(json.dumps({"role": role, "lines": [asdict(line) for line in lines]},
                             sort_keys=True))
        elif not lines:
            emitter.out(f"{role}: declares no lines")
        else:
            for line in lines:
                emitter.out(f"{line.name}\t{line.tier}\t{line.to}\t{line.purpose}\t{line.when}")
        return exits.OK

    if args.comms_command == "show":
        record = comms_module.readback(records(args), args.message_id)
        if args.json:
            emitter.out(json.dumps({"message_id": record.message_id, "found": record.found,
                              "line": record.line, "interrupt": record.interrupt},
                             sort_keys=True))
        elif record.found:
            emitter.out(f"{record.message_id}\tline={record.line or '-'}\t"
                  f"interrupt={record.interrupt}")
        else:
            emitter.out(f"{args.message_id}: no such message on {args.repo}#{args.issue}")
        return exits.OK if record.found else exits.FAILURE

    if args.comms_command in ("ack", "resolve"):
        return _comms_lifecycle(args, config, records=records)

    if args.comms_command == "inbox":
        return _comms_inbox(args, config, records=records)
    if args.comms_command == "dive-brief":
        return _comms_dive_brief(args, workspace, records=records)
    if args.comms_command == "dive-record":
        return _comms_dive_record(args, workspace, config, records=records)
    if args.comms_command == "check-in":
        from ..pulse_review_cli import checkin_sender
        with checkin_sender(args, workspace):
            return _comms_check_in(args, workspace, config, records=records)

    binding = binding_for_session(config, args.actor_session)
    if binding is None:
        raise ValueError(
            f"comms send: session {args.actor_session!r} resolves to no assignment")
    if binding.role != args.actor:
        raise ValueError(
            f"comms send: --actor {args.actor!r} does not match the session's role "
            f"{binding.role!r}")
    if args.for_ask and args.reply_to:
        raise ValueError("comms send: --for-ask and --reply-to are mutually exclusive")
    raw = (sys.stdin.read() if args.body_file == Path("-")
           else args.body_file.read_text(encoding="utf-8"))
    plan = comms_module.plan_send(
        args.line_name, kind=args.kind, body=raw, config=config, role=binding.role,
        binding=binding, scope=_comms_scope(config, binding), message_id=args.message_id)
    if args.for_ask:
        _check_for_ask(config, binding, plan, args, records=records)
    # ``board_codec`` requires the session pair, so the resolved recipient is
    # supplied exactly as the sibling verbs supply theirs: the sender's own
    # session for a line that resolves back to it, and ``all`` for anyone else.
    to_session = args.actor_session if plan.recipient in ("self", args.actor) else "all"
    message = BoardMessage(
        run=args.run, message_id=plan.message_id, from_role=args.actor,
        to_role=plan.recipient, message_type=plan.kind, reply_to=args.reply_to,
        body=plan.body, from_session=args.actor_session, to_session=to_session)
    workspace = load_workspace(args.root, validate_registrations=False)
    extra_types = workspace.config.board_type_extensions
    check_authored_body(workspace, message, f"{args.repo}#{args.issue}")
    # A write whose outcome is unknown (a crash after GitHub accepted, or a
    # cross-host replay) is reconciled against GitHub's own ``message_id``
    # marker before any retry: if the id is already on the board with an
    # identical body, the post is the one that landed and no second comment is
    # written. A record whose body differs under the same id is a conflict and
    # is refused rather than silently discarded.
    reconciliation = comms_module.reconcile_posted(
        records(args), plan.message_id, plan.body)
    if reconciliation.found:
        if not reconciliation.same:
            raise ValueError(
                f"comms send: {plan.message_id} is already on {args.repo}#{args.issue} "
                "with a different body; refusing to discard the new message — reissue "
                "it under a new --message-id or reconcile the existing comment")
        emitter.out(f"comms send: {plan.message_id} already on {args.repo}#{args.issue}; "
              "reconciled, not resent")
        return exits.OK
    with _comms_sender(config, args, binding):
        created, result = board_post.post(
            message, repository=args.repo, issue=args.issue, run=args.run,
            actor=args.actor, actor_session=args.actor_session, extra_types=extra_types,
            reconcile=reconciliation.found, noun="comms send")
        posted_at = _comms_posted_at(args, plan.message_id, records=records)
    receipt = comms_module.render_receipt(
        "POSTED", url=result["url"], message_id=plan.message_id,
        reply_due_by=comms_module.reply_deadline(
            posted_at, getattr(plan.line, "reply_within", None)) if posted_at else None)
    if args.json:
        emitter.out(json.dumps({"receipt": receipt, "line": plan.line_name,
                          "interrupt": plan.interrupt, "created": created is not None,
                          "url": result["url"]}, sort_keys=True))
    else:
        emitter.out(receipt)
    return exits.OK


def _comms_lifecycle(args, config, *, records=None):
    """CL-3: move one addressed message's lifecycle row in the locked store.

    The board is the truth: the message is read by its stable id and the caller
    is authenticated against its own addressee (role and session).  The local
    ``hosts.json`` row is a disposable projection keyed by the message id and the
    binding generation."""
    records = records or _comms_records
    from ..packs.boards.comms_inbox import acknowledge, resolve
    from ..packs.boards.correspondence import binding_for_session
    from ..hosts.base import BindingStore

    binding = binding_for_session(config, args.session)
    if binding is None:
        raise ValueError(f"comms {args.comms_command}: session {args.session!r} "
                         "resolves to no assignment")
    found = None
    for message, _created in records(args):
        if message.message_id == args.message_id:
            found = message
            break
    if found is None:
        raise ValueError(f"comms {args.comms_command}: no message "
                         f"{args.message_id!r} on {args.repo}#{args.issue}")
    if found.to_role not in (binding.role, "all"):
        raise ValueError(
            f"comms {args.comms_command}: {args.message_id!r} is addressed to "
            f"{found.to_role!r}, not {binding.role!r}")
    if found.to_session is not None and found.to_session != args.session:
        raise ValueError(
            f"comms {args.comms_command}: {args.message_id!r} is addressed to "
            f"session {found.to_session!r}, not {args.session!r}")
    generation = binding.generation or 0
    store = BindingStore(args.state_dir)
    if args.comms_command == "resolve":
        reply_to = getattr(args, "reply_to", None)
        answered = (found.message_type != "REQUEST"
                    or _answer_posted(args, reply_to, ask_id=found.message_id, records=records))
        row = resolve(store, message_id=args.message_id, generation=generation,
                      role=binding.role, session=args.session, note=args.note,
                      reply_to=reply_to, answered_request=answered)
    else:
        row = acknowledge(store, message_id=args.message_id, generation=generation,
                          role=binding.role, session=args.session)
    if args.json:
        emitter.out(json.dumps(row.to_dict(), sort_keys=True))
    else:
        emitter.out(f"{args.message_id}\t{row.state}"
              + (f"\t{row.note}" if row.note else ""))
    return exits.OK


def _comms_inbox(args, config, *, records=None):
    """CL-3: render the Turn-1 inbox for one assignment (read-only projection).

    The one live caller of :func:`otto.packs.boards.comms_inbox.inbox_view`, which itself
    calls :func:`otto.packs.boards.comms_inbox.project_inbox`: the board read is the truth,
    the ``hosts.json`` row only the ``acknowledged`` cache, resolved mail is
    dropped and the order is overdue-first, then oldest."""
    records = records or _comms_records
    from ..packs.boards.comms_inbox import inbox_view
    from ..packs.boards.correspondence import binding_for_session
    from ..hosts.base import BindingStore

    binding = binding_for_session(config, args.session)
    if binding is None:
        raise ValueError(f"comms inbox: session {args.session!r} resolves to no assignment")
    block = inbox_view(records(args), BindingStore(args.state_dir),
                       role=args.role, session=args.session,
                       generation=binding.generation or 0,
                       board_url=f"{args.repo}#{args.issue}",
                       reply_windows=_line_reply_windows(config))
    if args.json:
        emitter.out(json.dumps({"role": args.role, "session": args.session,
                          "inbox": block}, sort_keys=True))
    else:
        emitter.out(block, end="")
    return exits.OK


def _line_reply_windows(config):
    """The declared ``reply_within`` window per line name, from the config.

    The one mapping ``project_inbox`` reads to give each ask its own deadline:
    ``{line_name: window}`` over every ``[[lines]]`` declaration that carries a
    ``reply_within``. A line without a window is simply absent, so its asks fall
    back to the generic stale window rather than inventing a deadline."""
    windows = {}
    for lines in (getattr(config, "lines", None) or {}).values():
        for line in lines:
            window = getattr(line, "reply_within", None)
            if window:
                windows.setdefault(line.name, window)
    return windows


def _comms_dive_brief(args, workspace, *, records=None) -> int:
    """Render one Deep Dive brief for its pass (CL-4).

    Pass 1 is blind: the configured Deep Dive log is **rejected** if it appears
    among the operational ``--board`` values *before* the renderer is called, so
    the exclusion is enforced at the caller and not merely withheld from the
    renderer. Pass 2 links the log."""
    records = records or _comms_records
    from ..packs.boards.comms import canonical_issue_ref, render_dive_brief

    log = workspace.config.deep_dive_log
    if args.pass_no == 1:
        # Compare canonical issue references, not raw spellings: the configured
        # log's case-variant (``Banodoco/Otto#839``) and its full issue URL
        # (``https://github.com/banodoco/otto/issues/839``) both name the same
        # issue and are just as excluded from the blind pass.
        log_ref = canonical_issue_ref(log)
        offending = [board for board in args.board
                     if log_ref and canonical_issue_ref(board) == log_ref]
        if offending:
            raise ValueError(
                f"dive-brief --pass 1: the Deep Dive log {log!r} is a Pass 2 only link "
                "and may not be listed among the operational boards")
    text = render_dive_brief(pass_no=args.pass_no, scope=args.scope,
                             boards=args.board, window=args.window,
                             log=log if args.pass_no == 2 else None)
    if args.json:
        emitter.out(json.dumps({"pass": args.pass_no, "brief": text}, sort_keys=True))
    else:
        emitter.out(text)
    return exits.OK


def _comms_dive_record(args, workspace, config, *, records=None) -> int:
    """Post one ``DEEP`` record to the workspace Deep Dive log (CL-4).

    The log address comes from config alone -- there is no ``--repo``/``--issue``
    -- so a record can only be written to its one declared home. The write is
    reconciled against GitHub's ``message_id`` marker before any retry, so a
    crash after GitHub accepted the comment never posts a second record."""
    records = records or _comms_records
    from ..packs.boards.boards import BoardMessage

    from ..packs.boards.comms import plan_dive_record, reconcile_posted

    log = workspace.config.deep_dive_log
    raw = (sys.stdin.read() if args.body_file == Path("-")
           else args.body_file.read_text(encoding="utf-8"))
    plan = plan_dive_record(raw, workspace=workspace.config.name or "workspace",
                            role=args.role, slot=args.slot, log=log)
    extra_types = workspace.config.board_type_extensions
    read_args = _RecordProbe(repo=plan.repo, issue=plan.issue, run=args.run,
                             root=args.root)
    to_session = getattr(args, "to_session", None) or (
        args.actor_session if args.to in ("self", args.actor) else "all")
    message = BoardMessage(
        run=args.run, message_id=plan.message_id, from_role=args.actor,
        to_role=args.to, message_type="DEEP", reply_to=None, body=plan.body,
        from_session=args.actor_session, to_session=to_session)
    # The id is derived, so a retry reuses it; the *content* is compared, so a
    # changed DEEP record is refused rather than silently discarded under an
    # existing marker (an identical one replays idempotently).
    reconciliation = reconcile_posted(
        records(read_args), plan.message_id, plan.body)
    if reconciliation.found:
        if not reconciliation.same:
            raise ValueError(
                f"comms dive-record: {plan.message_id} is already on "
                f"{plan.repo}#{plan.issue} with a different body; refusing to discard "
                "the new record — reconcile the existing record before retrying")
        emitter.out(f"comms dive-record: {plan.message_id} already on "
              f"{plan.repo}#{plan.issue}; reconciled, not resent")
        return exits.OK
    with _comms_sender(config, args):
        created, result = board_post.post(
            message, repository=plan.repo, issue=plan.issue, run=args.run,
            actor=args.actor, actor_session=args.actor_session, extra_types=extra_types,
            reconcile=reconciliation.found, noun="comms dive-record")
    if args.json:
        emitter.out(json.dumps({"message_id": plan.message_id, "repo": plan.repo,
                          "issue": plan.issue, "url": result["url"],
                          "created": created is not None}, sort_keys=True))
    else:
        emitter.out(f"POSTED {result['url']} message_id={plan.message_id}")
    return exits.OK


def _comms_check_in(args, workspace, config, *, records=None) -> int:
    """Post one role's check-in line (CL-4), printing it only on a settled outcome.

    The line prints at column one **only** after a confirmed post, a confirmed
    replay, or a deliberate silent decision. A failed post prints nothing and
    closes nothing, so a reader never mistakes a failed write for a closed slot.

    Suppression is **semantic** (BC-3): a pulse whose declared fields and
    ``did-ref:``/``gate:``/``ask:`` evidence add nothing is silent even when only
    its ``slot`` and its wording changed, and the receipt it prints still carries
    the **current** slot. A structurally invalid routine check-in (a count that is
    not a nonnegative integer, ``blocked=N`` with no N gate/ask evidence lines, one
    slot claimed twice) is refused by ``otto.bootstrap.boards.check_authored_body`` before any write.

    The gate facts **already recorded** on the role's prior record (BC-4a) are
    evaluated at posting time through ``otto.packs.boards.comms``'s one shared predicate and
    reported beside the line, on both the posted and the silent path: a silent
    pulse never hides a cleared gate. A ``cleared`` gate makes the next action
    *due* without proving the downstream task complete.
    """
    records = records or _comms_records
    from ..packs.boards.boards import BoardMessage

    from ..packs.boards.comms import gate_report, plan_checkin, reconcile_posted

    fields = {"state": args.state, "slot": args.slot, "did": args.did,
              "blocked": args.blocked, "ack": args.ack, "next": args.next_at}
    body = ""
    if args.body_file is not None:
        body = (sys.stdin.read() if args.body_file == Path("-")
                else args.body_file.read_text(encoding="utf-8"))
    # A failed read must never be read as an empty one: _comms_records raises on
    # a transport failure, so it is never passed here as an empty tuple.
    records = records(args)
    plan = plan_checkin(records, workspace=workspace.config.name or "workspace",
                        role=args.role, slot=args.slot, fields=fields, body=body,
                        run=args.run, identity=args.actor)
    from ..pulse_review_cli import review_binding, writer

    # Failed passes cannot establish delivery and must leave staged work pending.
    binding = None if args.state == "failed" else review_binding(args, workspace, config)
    to_session = getattr(args, "to_session", None) or (
        args.actor_session if args.to in ("self", args.actor) else "all")

    def envelope(text):
        return BoardMessage(run=args.run, message_id=plan.message_id, from_role=args.actor,
                            to_role=args.to, message_type="STATUS", reply_to=None, body=text,
                            from_session=args.actor_session, to_session=to_session)

    def prepare(message, reconcile):
        return board_post.prepare(
            message, repository=args.repo, issue=args.issue, run=args.run, actor=args.actor,
            actor_session=args.actor_session,
            extra_types=workspace.config.board_type_extensions, reconcile=reconcile)

    pending = None

    def preflight(text):
        # The ledger lock protects this exact batch through validation. Provider
        # construction and read errors leave no reservation. Only apply can send.
        nonlocal pending
        message = envelope(text)
        check_authored_body(workspace, message, f"{args.repo}#{args.issue}")
        pending = prepare(message, False)

    if binding:
        check_authored_body(workspace, envelope(plan.body), f"{args.repo}#{args.issue}")
        if (any(getattr(m, "message_id", None) == plan.message_id for m, _ in records)
                and not writer.frozen_slot(workspace.root, binding)):
            raise ValueError("comms check-in: slot already occupied; staged reviews remain pending")
    frozen = writer.freeze(workspace.root, binding, plan.body, force=plan.post,
                           preflight=preflight) if binding else None
    if frozen:
        from dataclasses import replace
        plan = replace(plan, post=True, body=frozen["body"],
                       line=frozen["body"].splitlines()[0])
    # Reconcile before suppression: a previously occupied slot is never silent.
    reconciliation = reconcile_posted(records, plan.message_id, plan.body)
    if reconciliation.found and not reconciliation.same and (plan.post or binding):
        raise ValueError(
            f"comms check-in: {plan.message_id} is already on {args.repo}#"
            f"{args.issue} with a different body; refusing to discard the new "
            "check-in — post it under a new slot or reconcile the existing record")
    # The reader is built only when a gate was recorded, so a check-in with no
    # gate facts never touches the provider.
    observe = gate_observer() if plan.gate_facts else None

    def report(gate_lines):
        for line in gate_lines:
            emitter.out(line)

    if not plan.post and (not reconciliation.found or not binding):
        # A deliberate silent decision: the line still prints -- with the current
        # slot -- so silence closes the slot without a board write. Suppression is
        # semantic (BC-3), so a supplied body that declares no delta is not
        # written; say so rather than let an author believe it posted. The gate
        # verdict still prints: silence never hides a cleared gate.
        if binding:
            writer.settle_silent(workspace.root, binding)
        emitter.out(plan.line)
        report(gate_report(plan.gate_facts, observe=observe))
        if body.strip():
            emitter.err(f"otto comms check-in: {plan.reason}; the supplied body declares nothing "
                  "new and was not posted")
        return exits.OK
    message = envelope(plan.body)
    gate_lines = check_authored_body(workspace, message, f"{args.repo}#{args.issue}",
                                      gate_facts=plan.gate_facts, observe=observe)
    # A record already carrying this deterministic id is reconciled by
    # *content*: an identical body is an idempotent replay (receipt, no post),
    # a different body is a conflict refused before any write, so a changed
    # check-in is never silently discarded and its new line is never printed
    # as if it had posted.
    if reconciliation.found and not frozen:
        emitter.out(f"comms check-in: {plan.message_id} already on {args.repo}#{args.issue}; "
              "reconciled, not resent")
        emitter.out(plan.line)
        report(gate_lines)
        return exits.OK
    effect = pending if pending is not None else prepare(message, reconciliation.found)
    created, result = board_post.confirm(effect, noun="comms check-in")
    if frozen:
        writer.settle(workspace.root, binding, result.get("url"))
    emitter.out(plan.line)
    report(gate_lines)
    if args.json:
        emitter.out(json.dumps({"message_id": plan.message_id, "url": result["url"],
                          "created": created is not None}, sort_keys=True))
    return exits.OK


class _RecordProbe:
    """The minimal argument surface :func:`_comms_records` reads."""

    __slots__ = ("repo", "issue", "run", "root")

    def __init__(self, *, repo, issue, run, root):
        self.repo, self.issue, self.run, self.root = repo, issue, run, root


def _answer_posted(args, reply_to, *, ask_id=None, records=None):
    """Whether ``reply_to`` names the posted comment that answers the ask ``ask_id``.

    The linked comment must both exist and carry a resolution type
    (:data:`otto.packs.boards.comms.RESOLUTION_MESSAGE_TYPES`: ``ANSWER``/``DECISION``/
    ``RULING``/``NACK``). Merely naming an id is not enough: an ``ACK``/``NOTE``/
    ``STATUS`` that quotes an ask's id acknowledges or reports -- it never
    answers the ask -- so admitting it here would let the very chatter the ask
    waits through close the ask and disable its silence escalation. ``ask_id``
    names the ``REQUEST`` being resolved: the linked comment must itself link
    that ask, so a resolution that answers an unrelated ask is never admitted as
    this one's answer. ``ask_id`` is ``None`` only for a caller with no ask in
    hand, which asks the weaker question -- whether ``reply_to`` names a posted
    resolution at all. This mirrors :func:`otto.packs.boards.comms.build_ask_index`, so
    ``comms resolve`` and ``--for-ask`` agree on exactly what "answered" means."""
    records = records or _comms_records
    if not reply_to:
        return False
    from ..packs.boards.comms import RESOLUTION_MESSAGE_TYPES

    for message, _ in records(args):
        if message.message_id != reply_to:
            continue
        if getattr(message, "message_type", None) not in RESOLUTION_MESSAGE_TYPES:
            return False
        return ask_id is None or getattr(message, "reply_to", None) == ask_id
    return False


def _comms_scope(config, binding):
    """The relative roles/boards a declared ``to`` resolves through (CL-2 Part 1).

    An absolute name maps to itself and ``self`` to the binding's own role.
    Relationship terms (``parent``, ``peer:<name>``) are supplied by the
    relationship readers in Part 2, so a scope that names none refuses rather
    than guessing a recipient."""
    roles = {name: name for name in config.lines}
    roles["self"] = binding.role
    boards = {}
    for entry in config.bindings.values():
        if entry.board:
            boards.setdefault(entry.role, entry.board)
    return {"roles": roles, "boards": boards}


def _comms_records(args):
    """Every parsed message on the board, with its native ``created_at`` (CL-2).

    A recipient-unfiltered read (``otto.packs.boards.boards.read_messages``) over the same
    transport the board write uses, so ``--for-ask`` and the ``reply due by``
    receipt both read the board's own authoritative timestamps, never a local
    clock."""
    from ..packs.boards.boards import default_board_reader, read_messages

    root = getattr(args, "root", None)
    workspace = (load_workspace(root, validate_registrations=False)
                 if root is not None and (root / "otto.toml").is_file() else None)
    extra_types = workspace.config.board_type_extensions if workspace else None
    return read_messages(default_board_reader(repository=args.repo, cwd=root),
                         repository=args.repo, root_issue=args.issue,
                         run=args.run, extra_types=extra_types)


def _comms_posted_at(args, message_id, *, records=None):
    """The just-posted comment's provider ``created_at``, read back by its id."""
    records = records or _comms_records
    for message, created_at in records(args):
        if message.message_id == message_id:
            return created_at
    return None


def _ask_reply_within(config, role, line_name):
    """The ask's line ``reply_within`` window, or ``None`` when undeclared."""
    for line in config.lines.get(role) or ():
        if line.name == line_name:
            return getattr(line, "reply_within", None)
    return None


def _check_for_ask(config, binding, plan, args, *, records=None):
    """Validate a ``--for-ask`` silence escalation against the board's ask index.

    The named ask must exist on the board (a missing id refuses), sit on this
    escalation's own line/recipient/run (an unrelated ask refuses), be unanswered
    (an answered ask refuses), and its declared ``reply_within`` window must have
    elapsed (a send at the deadline is allowed; one instant before it refuses)."""
    records = records or _comms_records
    from datetime import datetime, timezone

    from ..packs.boards import comms as comms_module

    index = comms_module.build_ask_index(records(args))
    ask = index.get(args.for_ask)
    if ask is None:
        raise ValueError(
            f"comms send: --for-ask {args.for_ask!r} is not on board "
            f"{args.repo}#{args.issue}")
    comms_module.check_silence_escalation(
        ask, now=datetime.now(timezone.utc), line=plan.line_name,
        recipient=plan.recipient, run=args.run,
        reply_within=_ask_reply_within(config, binding.role, ask.line))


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
