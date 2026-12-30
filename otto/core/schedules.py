"""The wake-owner vocabulary, shared by ``workspace`` and the ``runtime`` pack.

P3-F1m lifted ``WAKE_OWNERS`` out of the ``runtime`` pack into ``core``.  It is
the closed set of components a route's ``wake_owner`` may name: ``otto.config``
(workspace) refuses a declaration against it and ``otto.runtime.schedules`` (the
``runtime`` pack) resolves a route's owner against it, so philosophy §2 gives it
one home in ``core`` -- the leaf primitive more than one stratum needs.  Nothing
here imports the wider ``otto`` package, so every stratum can reach it.
"""
from __future__ import annotations

#: The three wake owners a route may name: ``relay`` (today's behaviour, the
#: ``personal-relay`` host owns every wake), ``controller`` (``otto-controller``
#: owns the wake) and ``manual`` (no component wakes the role automatically — a
#: human acts). A route declares exactly one, so a later cutover can never
#: double-wake a lane still on another.  The **sole** authoritative home of the
#: wake-owner vocabulary: ``config`` refuses an unknown declared owner and
#: ``runtime.schedules`` an unresolvable one, both against this tuple.
WAKE_OWNERS = ("relay", "controller", "manual")
