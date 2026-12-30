"""The composition root: wires use cases to adapters, engine seams and selected packs.

Importing any module under this package composes every declared seam once
(:func:`otto.bootstrap.composition.compose`), so a library caller that enters
through ``otto.bootstrap`` -- or the CLI, which imports it -- reaches the
authored documents, skill packages, inbox renderers, routing readers and the
workspace reader's engine callables.  ``otto/__init__.py`` is not a wiring root.
"""
from .. import __version__  # noqa: F401  (the version ``cli`` reports, reached through bootstrap)
from .composition import compose

compose()
