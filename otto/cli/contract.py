"""``otto contract verify`` — prove a producer's exports against its consumers.

Split out of ``otto.cli`` (P3-2). The handler is a move: the consumer-contract
engine and the one output emitter are injected by the facade, so this module
imports nothing from ``otto`` and the strata DAG is unchanged.
"""
from __future__ import annotations

import json
from typing import Any, Callable


def run(args: Any, *, out: Callable[..., None],
        consumer_contract: Any) -> int:
    """Run ``otto contract verify`` and return its exit status.

    A changed exported shape a consumer cannot read is refused before publish:
    the verdict is ``compatible`` false and the process exits non-zero, never
    a silent pass.
    """
    verdict = consumer_contract.prove_contract(consumer_contract.read_contract(args.contract))
    if args.json:
        out(json.dumps(verdict, sort_keys=True, indent=2))
    else:
        out(consumer_contract.render_verdict(verdict), end="")
    return 0 if verdict["compatible"] else 1
