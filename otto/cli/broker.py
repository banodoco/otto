"""``otto broker`` — verify a server-side custody decision offline (C12-2).

Split out of ``otto.cli`` (P3-2). The handler is a move: the broker engine, the
one output emitter and the one status home (``otto.exits``) are injected by the
facade, so this module imports nothing from ``otto`` and the strata DAG is
unchanged.

Custody is the broker's, not the client's: this verb reads one decision the
owner-gated broker would produce and answers it against the four custody
invariants, entirely offline. It names no repository, account, ARN or credential
and makes no GitHub or AWS call, so the contract, its schema and its verification
land in-repo while the AWS deploy stays owner-gated. ``schema`` exports the
decision JSON schema the broker is deployed from, so a caller can validate
against the same shape ``verify`` reads; ``verify`` exits ``0`` only on an
admitted decision, ``1`` on a refusal, and ``2`` on input it cannot read, and
never infers a pass from an absent reason.
"""
from __future__ import annotations

import json
import sys
from typing import Any, Callable


def run(args: Any, *, out: Callable[..., None], err: Callable[[str], None],
        broker: Any, exits: Any) -> int:
    """Run ``otto broker`` and return its exit status.

    ``exits`` is the one status home (``otto.exits``), injected by the facade so
    the code is named once rather than re-decided here.
    """
    if args.broker_command == "schema":
        payload = json.dumps(broker.decision_schema(), indent=2, sort_keys=True) + "\n"
        if args.out is None:
            out(payload, end="")
        else:
            args.out.write_text(payload, encoding="utf-8")
        return exits.OK

    try:
        raw = (sys.stdin.read() if str(args.decision) == "-"
               else args.decision.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        err(f"otto broker verify: cannot read the decision: {exc}")
        return exits.USAGE
    try:
        decision = json.loads(raw)
    except json.JSONDecodeError as exc:
        err(f"otto broker verify: the decision is not readable JSON: {exc}")
        return exits.USAGE
    verdict = broker.verify(decision)
    if args.json:
        out(json.dumps(verdict, sort_keys=True, indent=2))
    else:
        out(broker.render_decision(verdict), end="")
    return exits.OK if verdict["ok"] else exits.FAILURE
