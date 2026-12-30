"""The ``otto calibrate`` command surface: the door to the use cases.

Every subcommand is a thin argument adapter: it parses flags, calls one
function in :mod:`otto.calibration.controller`, :mod:`otto.calibration.ec2`,
:mod:`otto.calibration.judge`, :mod:`otto.calibration.card` or
:mod:`otto.calibration.ledger`, and prints a JSON summary.

P3-R1.2b moved those adapters into the composition root
(:mod:`otto.bootstrap.calibration`).  §2 lets this ``cli`` module import
``application/`` and ``bootstrap`` and nothing else, so the adapters' direct
reads of the ``calibration`` pack had to leave the stratum; the door name stays,
because ``otto calibrate`` and the calibration tests address the command surface
here.  The names below are re-exported unchanged.

The argument tree itself is declared in :mod:`otto.calibration.arguments`, which
imports nothing from ``otto``: the composition root attaches the subcommands from
there, so nothing has to import this ``cli/`` module to build the parser (§2).
"""

from __future__ import annotations

from ..bootstrap.calibration import (  # noqa: F401  (this door's public surface)
    _HANDLERS,
    _card_evaluations,
    _capture,
    _ec2,
    _emit,
    _export_blind,
    _judge,
    _ledger,
    _ledger_for,
    _materialize,
    _parse_command,
    _parse_units,
    _post_issue,
    _probe,
    _record_campaign,
    _record_unblinded,
    _review,
    _run,
    _split_list,
    _synthesize,
    _unblind,
    run,
)
