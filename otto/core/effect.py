"""The bound-action contract shared by the transitions planner, the effect
runner and the delivery pack's ``SendEffect``.

``Effect`` is a pure, standard-library-only record: a read-only state probe
(``needed``) followed by an idempotent application (``apply``), bound to the
commit authority by the ``target``/``payload``/``verify`` slots. It lives in
``core`` — the contracts stratum — so the planner (:mod:`otto.transitions`),
the effect runner (:mod:`otto.effects`) and the sender (:mod:`otto.send`) share
one shape without a core-path cycle (P3-3).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Literal


def _line(value, label):
    if (not isinstance(value, str) or not value.strip()
            or any(c in value for c in "\r\n")):
        raise ValueError(f"{label} must be one nonempty line")


@dataclass(frozen=True)
class Effect:
    """A bound action: read-only state probe, then an idempotent application.

    The name describes the pending edit/post in dry-run. A successful apply
    returns the actual changed item or posted URL; None means no change.

    ``target``, ``payload`` and ``verify`` bind the action to the commit
    authority so a plan is not identified by its label alone. ``target`` is the
    canonical ``(workspace, resource, span, schema)`` slot the effect commits;
    ``payload`` is the exact content identity it will write or post; and
    ``verify`` re-reads the target at mutation and returns a reason if it
    changed out of band since planning. They are keyword-only so a bound
    :class:`otto.core.effect.Effect` stays construction-compatible with the
    effect runner and the ``SendEffect`` subclass.
    """
    name: str
    kind: Literal["change", "post"]
    needed: Callable[[], bool]
    apply: Callable[[], str | None]
    target: tuple[str, str, str, str] | None = field(default=None, kw_only=True)
    payload: str | None = field(default=None, kw_only=True)
    verify: Callable[[], str | None] | None = field(default=None, kw_only=True)

    def __post_init__(self):
        _line(self.name, "effect name")
        if self.kind not in ("change", "post"):
            raise ValueError("effect kind must be change or post")
        if not callable(self.needed) or not callable(self.apply):
            raise ValueError("effect probe and application must be callable")
        if self.target is not None:
            if (not isinstance(self.target, tuple) or len(self.target) != 4
                    or not all(isinstance(part, str) for part in self.target)):
                raise ValueError("effect target must be a (workspace, resource, span, schema) tuple")
        if self.payload is not None and not isinstance(self.payload, str):
            raise ValueError("effect payload must be a string identity or None")
        if self.verify is not None and not callable(self.verify):
            raise ValueError("effect verify must be callable or None")
