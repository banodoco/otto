"""The composition root package: entering it wires the framework's declared seams.

Importing anything under this package runs :func:`otto.bootstrap.composition.compose`
once, so a library caller that enters through ``otto.bootstrap`` — or the CLI,
which imports it — reaches the workspace reader's engine callables and, on first
use, the selected pack's document, skill-package, inbox and sidecar readers.
``otto/__init__.py`` is not a wiring root: it holds only ``__version__``.

:func:`compose` publishes the ``guidance``, ``boards`` and ``runtime`` activators
and imports no pack, so ``import otto.cli`` stays pack-free.  The
``packaged_rules`` activator is published here too, but its module
(:mod:`otto.bootstrap.packaged_rules`, which imports the ``delivery`` pack at
module scope) is imported only when an engine accessor first needs it:
``composition`` may not import it at all — that would close an ``otto.bootstrap``
↔ ``otto.bootstrap.composition`` import cycle — and this package importing it
eagerly would defeat the pack-free entry.
"""
from .. import __version__  # noqa: F401  (the version ``cli`` reports, reached through bootstrap)
from ..core import engine_seams
from .composition import compose

compose()


def _compose_packaged_rules() -> None:
    """The ``packaged_rules`` activator: selection-gated, imported on first use.

    ``otto.declarations`` reaches this over the seam in
    :mod:`otto.core.engine_seams`.  Defined here rather than in
    :mod:`otto.bootstrap.composition` so the composition module imports no
    sibling of this package (see the module docstring).
    """
    from . import packaged_rules
    packaged_rules.compose()


engine_seams.register_activators(packaged_rules=_compose_packaged_rules)
