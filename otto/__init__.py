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
    _COMPOSED = True
    # Import for their module-scope ``register_*`` calls; the names are unused.
    from .packs.guidance import workstreams  # noqa: F401
    from .skills import builder  # noqa: F401
    from .skills import documents  # noqa: F401
