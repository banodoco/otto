"""The composition root: hand each pack's and engine module's seam callables over.

Philosophy §2 keeps ``engine`` from importing ``packs`` and ``core``/``workspace``
from importing ``engine``, so those layers declare their upward callables as
*seams* (``register_*`` functions) and stay empty until something fills them.
This module is that something -- ``bootstrap`` is the one stratum permitted to
cross strata, and the bare ``otto`` package ``__init__`` is deliberately **not**
a second wiring root: it holds only ``__version__`` and imports nothing.

Each import below runs the target module's module-scope ``register_*`` calls;
the imported names are unused.  :func:`compose` is idempotent (a second call
re-imports already-loaded modules).  A seam accessor reached before composition
raises ``RuntimeError`` naming this function, so the caller -- the CLI, or any
library entry point under :mod:`otto.bootstrap` -- composes first.
"""
from __future__ import annotations


def compose_guidance() -> None:
    """Guidance pack -> the engine's document, skill-package and role-section seams."""
    from ..packs.guidance import workstreams  # noqa: F401
    from ..skills import builder  # noqa: F401
    from ..skills import documents  # noqa: F401


def compose_boards() -> None:
    """Boards pack -> the engine's turn-1 inbox seam in ``otto.views``."""
    from ..packs.boards import comms_inbox  # noqa: F401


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
    """Fill every declared seam.  Call once before using a library entry point."""
    compose_engine_seams()
    compose_guidance()
    compose_boards()
    compose_runtime()
