"""``otto board watermark|read|watch``: read-only board observations and the watch.

Reads a board through the default reader, classifies its comments and, for
``watch``, advances an exact controller binding. The CLI hands in its stdout
sink; this module opens no stream and never imports :mod:`otto.cli`. Bad input is
a :class:`otto.outcomes.Refused` raised before any read or write.
"""
from __future__ import annotations

import json

from ..config import load_workspace
from ..outcomes import Refused


def board_marks(values) -> dict:
    marks = {}
    for value in values or ():
        issue, sep, comment = value.partition(":")
        if (not sep or not issue.isascii() or not issue.isdigit() or int(issue) < 1
                or not comment.isascii() or not comment.isdigit()):
            raise Refused("board-refused", f"board mark must be ISSUE:COMMENT_ID, got {value!r}")
        if int(issue) in marks:
            raise Refused("board-refused", f"duplicate board mark for issue {issue}")
        marks[int(issue)] = int(comment)
    return marks


def tail_view(result, tail: int):
    """The last `tail` messages with the cursor that re-reads exactly that tail.

    Cropping to a tail never advances a segment cursor past comments the caller
    was not shown: every segment the tail reaches proposes the comment immediately
    before its first retained message, so saving this scan re-reads the tail and
    nothing else. Segments the tail never reaches keep their fully observed
    position, so already-consumed history is never re-delivered. `tail <= 0`
    returns the read unchanged.
    """
    if tail <= 0:
        return result.messages, result.proposed_scan
    messages = result.messages[-tail:]
    proposed = dict(result.proposed_scan)
    reached = set()
    for message in messages:
        if message.segment_issue not in reached:
            reached.add(message.segment_issue)
            proposed[message.segment_issue] = message.comment_id - 1
    return messages, proposed


def run(args, *, out) -> int:
    """Read-only observations, or watch through an exact controller binding."""
    from ..packs.boards import boards

    reader = boards.default_board_reader(
        cache_dir=args.cache_dir,
        repository=getattr(args, "repo", None),
        cwd=getattr(args, "root", None),
    )
    if args.board_command == "watermark":
        marks = boards.capture_watermark(
            reader, repository=args.repo, root_issue=args.issue, run=args.run,
            logical_board=args.board)
        if args.json:
            out(json.dumps({"watermark": {str(k): v for k, v in marks.items()},
                              "cache": reader.stats}, sort_keys=True))
        else:
            for segment, comment_id in marks.items():
                out(f"issue {segment}: {comment_id}")
            out(f"cache: requests={reader.stats['requests']} "
                  f"hits={reader.stats['cache_hits']} misses={reader.stats['cache_misses']}")
        return 0
    extra_types = (load_workspace(args.root, validate_registrations=False)
                   .config.board_type_extensions if (args.root / "otto.toml").is_file() else {})
    if args.actionable_type:
        unknown = set(args.actionable_type) - set(boards.board_types(extra_types))
        if unknown:
            raise Refused("board-refused", f"unknown actionable board types: {', '.join(sorted(unknown))}")
    policy = {"extra_types": extra_types, "actionable_types": args.actionable_type,
              "trusted_authors": args.trusted_author}
    from .board_receipts import configured_reader
    try:
        receipts = configured_reader()
    except ValueError as exc:
        raise Refused("board-refused", str(exc)) from exc
    if receipts is not None:
        policy["receipt_policy"] = receipts
    if args.board_command == "read":
        if args.tail < 0:
            raise Refused("board-refused", "--tail must be zero or greater")
        result = boards.read_board(
            reader, repository=args.repo, root_issue=args.issue, run=args.run,
            logical_board=args.board, recipient_role=args.recipient_role,
            recipient_session=args.to_session,
            scan=board_marks(args.scan), watermark=board_marks(args.watermark), **policy)
        messages, proposed_scan = tail_view(result, args.tail)
        unparsed_requests = None
        if args.fail_on_unparsed_requests:
            from ..packs.delivery import contribution
            unparsed_requests = contribution.count_unparsed_request_comments(result.messages)
        if args.json:
            payload = {
                "segments": list(result.segments),
                "proposed_scan": {str(k): v for k, v in proposed_scan.items()},
                "complete": result.complete, "coverage": result.coverage,
                "cache": result.cache_stats,
                "messages": [{
                    "comment_id": m.comment_id, "segment_issue": m.segment_issue,
                    "author": m.author, "url": m.url,
                    "classification": m.classification, "reason": m.reason,
                    "body": m.body,
                    "provenance": m.provenance.to_dict() if m.provenance else None,
                    "logical_id": m.logical_id,
                    "type": m.message.message_type if m.message else None,
                } for m in messages]}
            if unparsed_requests is not None:
                payload["unparsed_request_comments"] = unparsed_requests
            out(json.dumps(payload, sort_keys=True))
        else:
            for m in messages:
                kind = m.message.message_type if m.message else "unparsed"
                out(f"#{m.comment_id} issue {m.segment_issue} {m.classification} "
                      f"{kind} {m.logical_id or '-'}: {m.reason}")
                if m.provenance is not None:
                    out(f"original: {m.provenance.status}; "
                          f"created_at={m.provenance.created_at}; updated_at={m.provenance.updated_at}; "
                          f"sha256={m.provenance.digest}")
                out(m.body, end="\n" if not m.body.endswith("\n") else "")
            scan = " ".join(f"{k}:{v}" for k, v in sorted(proposed_scan.items()))
            out(f"proposed scan: {scan or '(none)'}")
            out(f"cache: requests={result.cache_stats['requests']} "
                  f"hits={result.cache_stats['cache_hits']} "
                  f"misses={result.cache_stats['cache_misses']}")
            if unparsed_requests is not None:
                out(f"unparsed REQUEST-like comments: {unparsed_requests}")
        return 1 if unparsed_requests else 0
    # watch
    from ..hosts import Binding, BindingStore

    if not args.to_session:
        raise Refused("board-refused", "board watch requires --to-session for the exact controller binding")
    if not (args.state_dir / "hosts.json").is_file():
        raise Refused("board-refused", "board watch requires an existing --state-dir containing hosts.json")
    if args.capture_watermark and args.watermark:
        raise Refused("board-refused", "use either --capture-watermark or --watermark")
    binding = Binding(args.binding_id, "omp-controller", generation=args.generation,
                      run=args.run, actor=args.recipient_role, session=args.to_session)
    state = boards.initial_delivery_state(
        repository=args.repo, root_issue=args.issue, run=args.run,
        recipient_role=args.recipient_role, recipient_session=args.to_session,
        logical_board=args.board, binding_generation=args.generation,
        watermark=board_marks(args.watermark))
    result = boards.watch_board_binding(
        reader, BindingStore(args.state_dir), binding, state,
        capture=args.capture_watermark, **policy)
    if args.json:
        out(json.dumps({
            "outcome": result.outcome.status if result.outcome else None,
            "binding": {"binding_id": binding.binding_id,
                        "generation": binding.generation, "session": binding.session},
            "batch": [m.comment_id for m in result.batch],
            "deliveries": [{"message_id": e.logical_id, "digest": e.digest,
                            "state": e.state, "receipt": e.receipt}
                           for e in result.state.journal
                           if e.classification in (boards.ACTIONABLE, boards.DUPLICATE_LOGICAL)],
            "frontier": [result.state.frontier_segment,
                         result.state.frontier_comment_id],
            "scan": {str(k): v for k, v in result.state.scan.items()},
            "pending": [e.key for e in result.pending],
            "conflicts": [e.key for e in result.conflicts],
            "next_mover": result.next_mover,
            "cache": result.read.cache_stats}, sort_keys=True))
    else:
        for m in result.read.messages:
            out(f"#{m.comment_id} issue {m.segment_issue} {m.classification}: {m.reason}")
        out(f"outcome: {result.outcome.status if result.outcome else '(no batch)'}")
        out(f"frontier: issue {result.state.frontier_segment} "
              f"comment {result.state.frontier_comment_id}")
        out(f"pending: {len(result.pending)}")
        if result.next_mover:
            out(f"next mover: {result.next_mover}")
    return 3 if result.pending else 0


def post_as(actor, session):
    """Select the actor's deployment profile for the duration of a board post."""
    from ..engine.board_sender import assignment
    return assignment(actor, session)
