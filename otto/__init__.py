"""An importable framework for Markdown-first organisations."""

__version__ = "0.8.0"

#: The composition root.  §2 keeps ``engine`` from importing ``packs``, so the
#: engine declares its guidance seams empty and the guidance pack fills them
#: (``views`` document discovery and role sections, ``templates`` document
#: readers, ``checks`` skill-package readers).  Reconciling the two is this
#: bare package ``__init__``'s job — §2 exempts it from the strata DAG, so the
#: import below adds no ``engine → packs`` edge and grows no SCC.
#:
#: It composes lazily rather than at import: the leaf guarantees pinned elsewhere
#: (``import otto.controller.relay_fence`` and ``import otto.runtime.context``
#: read no pack) hold only while ``import otto`` itself loads no pack module.
_COMPOSED = False


def _compose_guidance() -> None:
    """Hand the guidance pack's readers to the engine's declared seams.

    Called on first use by the engine's seam accessors, so an isolated process
    that imports only ``otto.config`` / ``otto.checks`` / ``otto.templates``
    (or calls ``load_workspace`` / ``create_project`` / ``workspace_registry``)
    still reaches the authored documents, the generated skill packages and the
    role-section renderer instead of raising ``RuntimeError``.
    """
    global _COMPOSED
    if _COMPOSED:
        return
    from .inventory import require_selected
    require_selected("guidance")
    _COMPOSED = True
    # The skills modules register their readers on import; the pack's own
    # renderer is handed over by its explicit ``activate``.
    from .packs.guidance import workstreams
    from .skills import builder  # noqa: F401
    from .skills import documents  # noqa: F401
    workstreams.activate()


#: The packaged ``[transitions].rules`` seam, composed the same way: the
#: ``packaged:dispatch`` and ``packaged:software`` factories are built from the
#: ``delivery`` pack, so ``otto.declarations`` reaches them through this
#: accessor only when a workspace declares or falls back to packaged rules.
_COMPOSED_PACKAGED_RULES = False


def _compose_packaged_rules() -> None:
    """Hand the delivery-composed rule factories to the declaration reader."""
    global _COMPOSED_PACKAGED_RULES
    if _COMPOSED_PACKAGED_RULES:
        return
    from .inventory import require_selected
    require_selected("delivery")
    _COMPOSED_PACKAGED_RULES = True
    from .bootstrap import packaged_rules
    packaged_rules.activate()


#: The boards seam, composed the same way: the turn-1 inbox block is rendered for
#: ``otto.runtime.brief`` (the ``runtime`` pack), so §2 -- which keeps a pack from
#: importing a *sibling* pack -- routes it through the engine's seam in
#: ``otto.views`` instead.  Composed lazily, for the same reason as above.
_COMPOSED_BOARDS = False


def _compose_boards() -> None:
    """Hand the boards pack's inbox renderers to the engine's declared seam.

    Called on first use by ``views.inbox_renderers``, so a process that imports
    only ``otto.runtime.brief`` still renders the turn-1 inbox block instead of
    raising ``RuntimeError``.
    """
    global _COMPOSED_BOARDS
    if _COMPOSED_BOARDS:
        return
    from .inventory import require_selected
    require_selected("boards")
    _COMPOSED_BOARDS = True
    from .packs.boards import comms_inbox
    comms_inbox.activate()


#: The runtime seam, composed the same way: ``otto.checks`` (the ``engine``
#: stratum) runs the ``model_routing`` and ``allocation_valid`` checks, whose
#: ``model-routing.yaml`` / ``model-allocation.yaml`` readers live with the
#: ``runtime`` pack; §2 routes them through the engine's declared seam in
#: ``otto/checks.py`` instead.  Composed lazily, for the same reason as above.
_COMPOSED_RUNTIME = False


def _compose_runtime() -> None:
    """Hand the runtime pack's readers to the engine's declared seam.

    Called on first use by ``checks._runtime_readers``, so a process that runs
    ``otto check`` without importing the runtime pack itself still reads the
    routing and allocation documents instead of raising ``RuntimeError``.
    """
    global _COMPOSED_RUNTIME
    if _COMPOSED_RUNTIME:
        return
    _COMPOSED_RUNTIME = True
    # Import for their module-scope ``register_*`` calls; the names are unused.
    from .runtime import allocation  # noqa: F401
    from .runtime import routing  # noqa: F401


#: The engine seam, composed the same way: ``otto.config`` (the ``workspace``
#: declaration reader) composes engine-owned callables -- ``checks``'s
#: ``CheckPolicy`` and ``_DeclaredBatchProvider``, ``declarations``'s
#: ``rule_factory`` and ``templates``'s organisation trio -- so §2 routes them
#: through the engine's declared seam in ``otto/core/engine_seams.py`` instead
#: of an illegal ``workspace -> engine`` import.  Composed lazily, for the same
#: reason as above: ``import otto`` itself loads no engine module.
_COMPOSED_ENGINE_SEAMS = False


def _compose_engine_seams() -> None:
    """Hand the engine's callables to the workspace reader's declared seam.

    Called on first use by ``core.engine_seams.__getattr__``, so a process that
    imports only ``otto.config`` (or calls ``load_workspace``) still builds its
    ``CheckPolicy`` values, its declared-batch provider, its packaged rule
    factory and its organisation bundle -- and, since P3-F1o, reads the
    ``engine`` stratum's own upward callables -- instead of raising
    ``RuntimeError``.
    """
    global _COMPOSED_ENGINE_SEAMS
    if _COMPOSED_ENGINE_SEAMS:
        return
    _COMPOSED_ENGINE_SEAMS = True
    # Import for their module-scope ``register_*`` calls; the names are unused.
    # The first three hand over the workspace reader's callables; the rest hand
    # over the ``engine`` stratum's own upward calls (P3-F1o), so the eight
    # engine modules import one another in one direction only.
    from . import builtins  # noqa: F401
    from . import checks  # noqa: F401
    from . import conformance  # noqa: F401
    from . import declarations  # noqa: F401
    from . import templates  # noqa: F401
    from . import transitions  # noqa: F401
