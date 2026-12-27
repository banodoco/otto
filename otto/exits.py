"""The single process-exit helper (P3-2).

Every process exit under ``otto/`` goes through this module: one home for the
canonical status codes, one ``run`` epilogue for a module's ``main()``, and one
``refuse`` for a usage refusal.  No other module refers to ``sys.exit`` or
``SystemExit`` — ``tests/test_cli_exit_codes.py`` proves that mechanically, so
the codes cannot drift apart again and a new entry point has exactly one door
to exit through.

The one documented exception is ``otto.controller.__main__``: the P4-5a leaf is
import-isolated by construction (its closure is proved in
``tests/test_controller_p4_5a.py``), so it keeps its own ``SystemExit`` rather
than importing this module.
"""
from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from typing import NoReturn

#: The canonical process statuses.  ``OK``/``FAILURE``/``USAGE`` are the three
#: the card names; ``PENDING`` is the fourth value the CLI already returns (a
#: command that did not complete because a gated prerequisite is outstanding),
#: kept so the set has one home rather than a bare ``3`` at each call site.
OK = 0        # the command completed
FAILURE = 1   # a check, refusal or located failure
USAGE = 2     # the invocation itself was malformed (argparse's own default)
PENDING = 3   # the command did not complete; a gated prerequisite is outstanding

#: Every canonical status, for the mechanical test and for callers that need to
#: validate a code.
CODES = frozenset({OK, FAILURE, USAGE, PENDING})


def run(main: Callable[[], int]) -> NoReturn:
    """Run ``main()`` and exit with the status it returns.

    The one epilogue every console entry point shares: ``run(main)`` next to
    ``if __name__ == "__main__":``.
    """
    raise SystemExit(main())


def refuse(message: str, *, code: int = USAGE, parser: argparse.ArgumentParser | None = None) -> NoReturn:
    """Write one refusal to stderr and exit with ``code``.

    With ``parser`` the call reproduces ``argparse``'s own ``parser.error`` —
    the usage line, then ``<prog>: error: <message>`` — so converting a
    ``parser.error(...)`` site keeps its exact stderr wording and status.
    Without one, ``message`` is written verbatim, which is the
    ``raise SystemExit(str)`` form (a bare usage string, exit status 1).
    """
    if parser is not None:
        parser.print_usage(sys.stderr)
        print(f"{parser.prog}: error: {message}", file=sys.stderr)
    else:
        print(message, file=sys.stderr)
    raise SystemExit(code)
