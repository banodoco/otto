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


class InternalFailure(RuntimeError):
    """An Otto defect or a broken invariant — never a user refusal.

    A refusal (``otto.outcomes.Refused``, or the ``ValueError``/``OSError`` a
    command raises about its caller's input and environment) tells the caller
    what to change. This is the opposite: the input was acceptable and Otto
    itself failed, so the CLI reports it under its own ``otto: internal
    failure`` diagnostic rather than as an ordinary message. The status is
    still ``FAILURE``: the canonical codes are a closed set.
    """


#: The exception classes that are programming errors by construction. No
#: command raises one on purpose to refuse an input, so the CLI reports each as
#: an internal failure alongside :class:`InternalFailure`.
DEFECTS: tuple[type[BaseException], ...] = (
    InternalFailure, AssertionError, AttributeError, IndexError, KeyError, NameError, TypeError)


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
