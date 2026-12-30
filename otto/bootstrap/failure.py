"""How an escaped command failure is reported: a refusal, or an internal failure.

P3-R1.5 moved this decision out of ``otto.cli.main``'s ``except`` clauses. It is
a library use case — importable without the parser — because "is this a refusal
of my input, or Otto itself failing?" is a decision a non-CLI caller makes too,
and the CLI is only allowed to *render* what this module decides.

Three kinds, from :func:`classify`:

``refusal``
    the typed :class:`otto.outcomes.Refused` (P1-0b): a located, coded refusal
    of this invocation.
``input``
    the builtin posture beside it — ``OSError``/``ValueError``/
    ``subprocess.CalledProcessError`` — which the framework already reads as bad
    input or an environment that cannot serve it (``Refused`` *is* a
    ``ValueError``, so the typed kind is named first and stays distinguishable).
``internal``
    everything else: the named defects ``otto.exits.DEFECTS`` and any unexpected
    ``RuntimeError`` alike.

A refusal prints its reason alone, which tells the caller what to change. An
internal failure is reported under its own ``otto: internal failure`` diagnostic
and keeps its traceback, rather than being rendered as bad input — which would
lose the one piece of evidence that says the input was fine and Otto was not.
"""
from __future__ import annotations

import subprocess
import traceback

from ..exits import FAILURE
from ..outcomes import Refused

#: The three classifications :func:`classify` returns.
TYPED_REFUSAL = "refusal"   # otto.outcomes.Refused — the located, coded refusal
INPUT_REFUSAL = "input"     # the builtin malformed-input / environment posture
INTERNAL = "internal"       # a named defect, or an unexpected RuntimeError


def classify(exc: BaseException) -> str:
    """Kind of ``exc``: :data:`TYPED_REFUSAL`, :data:`INPUT_REFUSAL` or :data:`INTERNAL`.

    A ``Refused`` is checked before the builtin ``ValueError`` because it *is*
    one (P1-0b): naming it first is what keeps the typed refusal apart from an
    ordinary malformed-input ``ValueError``. Nothing in the two refusal kinds is
    a member of ``otto.exits.DEFECTS``.
    """
    if isinstance(exc, Refused):
        return TYPED_REFUSAL
    if isinstance(exc, (OSError, ValueError, subprocess.CalledProcessError)):
        return INPUT_REFUSAL
    return INTERNAL


def report(exc: BaseException, *, err) -> int:
    """Render ``exc`` through ``err`` and return ``otto.exits.FAILURE``.

    A refusal writes its reason alone; an internal failure writes the
    ``otto: internal failure (<type>)`` diagnostic and keeps the traceback on
    stderr. Either way the status is the canonical ``FAILURE``: the codes are a
    closed set (``otto/exits.py``), and a defect is still a failure.
    """
    if classify(exc) == INTERNAL:
        err(f"otto: internal failure ({type(exc).__name__}): {exc}")
        traceback.print_exc()
    else:
        err(str(exc))
    return FAILURE
