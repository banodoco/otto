"""The one package-root resolver (P1).

Where Otto's shipped resources live — the ``_assets`` of an installed
distribution, or the authored tree of a checkout — is needed by both the
template readers and the ``otto packs`` command surface. It lives here, in
``core/``, which imports nothing from the wider ``otto`` package, so the pack
CLI can reach it without pulling ``otto.pack_cli`` into the core-path import
cycle (Strata §2: zero non-trivial SCCs in ``core``/``workspace``/``engine``).

``PACKAGE_ROOT`` has this one authoritative home; :mod:`otto.templates`
re-exports it (and :func:`_resource_root`) so existing importers are unchanged.
"""
from __future__ import annotations

from pathlib import Path
import tomllib


def resource_root(package: Path) -> Path:
    """Use installed assets, or the authored tree of an Otto checkout.

    ``package`` is the ``otto`` package directory; a wheel ships its resources
    beside the modules as ``_assets``, and an authored checkout keeps them at
    the repository root.
    """
    installed = package / "_assets"
    if installed.exists() or installed.is_symlink():
        return installed

    # Never fall back to the working directory or to unrelated templates
    # and guidance alongside a package in site-packages.
    checkout = package.parent
    try:
        with (checkout / "pyproject.toml").open("rb") as stream:
            project = tomllib.load(stream).get("project")
    except (OSError, ValueError):
        return installed
    if isinstance(project, dict) and project.get("name") == "banodoco-otto":
        return checkout
    # Missing installed resources stay missing; the existing readers
    # diagnose them rather than consulting another distribution's data.
    return installed


#: This module is ``otto/core/resources.py``, so the package directory is its
#: parent's parent — the locator finds ``otto/_assets`` or the checkout.
PACKAGE_ROOT = resource_root(Path(__file__).resolve().parent.parent)


def packs_root(package: Path) -> Path:
    """The first-party packs ship *beside the modules*, never in the assets.

    ``package`` is the ``otto`` package directory; the four families PK-S
    resolves as ``wheel`` packs live at ``<package>/packs/<id>`` — the same
    ``otto/packs/<id>`` in an authored checkout and in an installed wheel, since
    the wheel keeps its ``otto.packs`` package data where the modules are. The
    checkout's own ``packs/`` collection is *not* this directory: it is the
    caller's ``package_root`` (``PACKAGE_ROOT``), and the one resolver falls
    back to it so those bytes stay reachable.
    """
    return package / "packs"


#: ``otto/packs`` — the one directory a shipped ``wheel`` pack resolves under,
#: read by :func:`otto.inventory.resolve_pack` (RS3 finding 5). Its single home
#: is here so the inventory engine and the runtime context share one answer.
PACKS_ROOT = packs_root(Path(__file__).resolve().parent.parent)
