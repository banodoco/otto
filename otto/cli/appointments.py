"""``otto appointments`` — read-only inspection of role appointments (AP-2).

A thin door in the ``otto/cli/schedule.py`` mould.  The handler imports nothing
from ``otto``: §2 lets the ``cli`` stratum import ``application`` and
``bootstrap`` and nothing below them, and ``otto.runtime`` is the runtime pack,
so the projection arrives as an **injected port** exactly as schedule's Linux
scheduler does.  The facade injects ``otto.runtime.appointments`` (wired through
``otto.bootstrap.ports``), which is why the reserved ``otto/cli/__init__.py``
needs one line and this module needs none.

The handler renders; it decides nothing and writes nothing.  ``--json`` is the
machine contract (``appointments_json``), the default is the human rendering,
and a typed projection refusal exits 1 with its reason on the same stream —
never a traceback, and never a partial document.

Exit status: 0 read, 1 refused (malformed state or an unknown reference).
"""
from __future__ import annotations

import json
from typing import Any, Callable

#: The exit statuses this door returns.  Literals, like ``otto/cli/schedule.py``'s,
#: because the module carries no ``otto`` import to reach ``otto.exits`` with.
OK = 0
REFUSED = 1


def run(args: Any, *, out: Callable[..., None], projection: Any, transport: Any = None) -> int:
    """Run ``otto appointments`` and return its exit status.

    ``args`` carries ``appointments_command`` (``list`` or ``inspect``),
    ``appointment`` (the reference to inspect), ``state_dir``, ``workspace``,
    ``workspace_name``, ``project`` (repeatable ``role@kind:name`` declarations),
    ``json`` and ``live``.  ``projection`` is the injected
    ``otto.runtime.appointments`` port and ``transport`` the injected read-only
    inventory adapter (``None`` when the workspace has none); ``out`` is the
    CLI's ``print``-compatible emitter.

    ``--live`` is the only thing that makes ``transport`` reachable, and a
    ``--live`` read with no configured adapter reports an explicit ``unknown``
    rather than speaking as offline success.
    """
    command = getattr(args, "appointments_command", None) or "list"
    as_json = bool(getattr(args, "json", False))
    keywords = {
        "state_dir": getattr(args, "state_dir", None),
        "workspace": getattr(args, "workspace", None),
        "workspace_name": getattr(args, "workspace_name", None),
        "declared": tuple(getattr(args, "project", None) or ()),
        "live": bool(getattr(args, "live", False)),
        "transport": transport,
    }
    try:
        if command == "list":
            payload = projection.list_appointments(**keywords)
            rendered = projection.appointments_json(payload) if as_json \
                else projection.render_list(payload)
        elif command == "inspect":
            reference = getattr(args, "appointment", None)
            if not reference:
                return _refuse(out, as_json, "inspect needs an appointment, a slot "
                                             "or a declared role reference")
            payload = projection.inspect_appointment(reference, **keywords)
            rendered = projection.appointments_json(payload) if as_json \
                else projection.render_inspect(payload)
        else:
            return _refuse(out, as_json, f"unknown appointments command: {command}")
    except projection.AppointmentsRefused as exc:
        return _refuse(out, as_json, str(exc))
    # The renderings already end in exactly one newline; ``end=""`` keeps the
    # document byte-identical to what ``appointments_json`` produced.
    out(rendered, end="")
    return OK


def _refuse(out: Callable[..., None], as_json: bool, reason: str) -> int:
    """One refusal, in whichever stream convention the caller asked for."""
    if as_json:
        out(json.dumps({"ok": False, "reason": reason}, sort_keys=True), end="")
    else:
        out(f"appointments refused: {reason}")
    return REFUSED
