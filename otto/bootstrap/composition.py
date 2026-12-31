"""The composition root: fill every declared seam and publish the pack activators.

Philosophy §2 keeps ``engine`` from importing ``packs`` and ``core``/``workspace``
from importing ``engine``, so those layers declare their upward callables as
*seams* (``register_*`` functions) and stay empty until something fills them.
This module is that something: ``bootstrap`` is the one stratum permitted to
cross strata, and the bare ``otto`` package ``__init__`` is deliberately **not**
a second wiring root — it holds only ``__version__`` and imports nothing.

:func:`compose` is the one entry.  It loads the engine modules (whose
module-scope ``register_*`` calls fill :mod:`otto.core.engine_seams`) and hands
that seam the per-family *activators* below, so an engine accessor reached
before composition still raises ``RuntimeError`` naming this module while one
reached after it fills itself on demand:

* ``guidance`` — the authored documents, generated skill packages and role
  sections (``templates``, ``views`` and ``checks`` all read them);
* ``boards`` — the turn-1 inbox block ``otto.runtime.brief`` renders;
* ``runtime`` — the ``model-routing.yaml`` / ``model-allocation.yaml`` readers
  ``otto.checks`` runs its two sidecar checks with;
* ``packaged_rules`` — the delivery-composed ``packaged:<name>`` rule factories
  ``otto.declarations`` resolves (published by :mod:`otto.bootstrap`, not here).

Each activator is **selection-gated** (PK-S): it calls
:func:`otto.inventory.require_selected` before importing any pack module, so a
wheel without the pack — or a process that never selected it — imports none of
its code.  Entering the root therefore imports no pack and activates nothing:
the pack a seam needs is imported only when a caller first reaches the engine
accessor that reads it.
"""
from __future__ import annotations


def compose_guidance() -> None:
    """Guidance pack -> the engine's document, skill-package and role-section seams.

    Refused by name when the effective PK-S selection does not hold ``guidance``.
    """
    from ..inventory import require_selected
    require_selected("guidance")
    # The skills modules register their readers on import, and so does the
    # agent-test module, which fills ``otto.impact``'s covered-guidance seam; the
    # pack's own renderer is handed over by its explicit ``activate``.
    from ..packs.guidance import agent_tests  # noqa: F401
    from ..packs.guidance import workstreams
    from ..skills import builder  # noqa: F401
    from ..skills import documents  # noqa: F401
    workstreams.activate()


def compose_boards() -> None:
    """Boards pack -> the engine's turn-1 inbox seam in ``otto.views``."""
    from ..inventory import require_selected
    require_selected("boards")
    from ..packs.boards import comms_inbox
    comms_inbox.activate()


def compose_runtime() -> None:
    """Runtime pack -> the engine's model-routing and model-allocation seams."""
    from ..runtime import allocation  # noqa: F401
    from ..runtime import routing  # noqa: F401


def compose_engine_seams() -> None:
    """Engine modules -> the declared seam in ``otto.core.engine_seams``.

    The first three hand over the workspace reader's callables; the rest hand
    over the ``engine`` stratum's own upward calls, so the engine modules import
    one another in one direction only.
    """
    from .. import builtins  # noqa: F401
    from .. import checks  # noqa: F401
    from .. import conformance  # noqa: F401
    from .. import declarations  # noqa: F401
    from .. import templates  # noqa: F401
    from .. import transitions  # noqa: F401


def compose() -> None:
    """Enter the composition root: wire the engine seams, publish the pack activators.

    Idempotent.  Imports no pack: an engine accessor that needs one runs its
    published activator, which imports (and selection-gates) that pack alone.

    The ``packaged_rules`` activator is the one family this module does not
    publish itself: it lives in the sibling :mod:`otto.bootstrap.packaged_rules`,
    and importing that from here would close an ``otto.bootstrap`` ↔
    ``otto.bootstrap.composition`` cycle, so :mod:`otto.bootstrap` publishes it
    beside this call.
    """
    compose_engine_seams()
    from ..core import engine_seams
    engine_seams.register_activators(
        guidance=compose_guidance,
        boards=compose_boards,
        runtime=compose_runtime,
    )
