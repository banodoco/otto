"""The composition root's one door to a first-party pack's provider modules.

``otto.cli`` and the engine do not import ``packs``; the verbs and checks a pack
brings are reached here, and only after the pack is in the effective PK-S
selection (:func:`otto.inventory.require_selected`). Importing this module
imports no pack, so ``import otto.cli`` loads no provider before a workspace is
supplied, and a process whose selection lacks a pack never imports its code.
"""
from __future__ import annotations

from ..inventory import require_selected


def guidance_agent_tests():
    """The guidance pack's agent-test module, activated through its selection."""
    require_selected("guidance")
    from ..packs.guidance import agent_tests
    return agent_tests


def guidance_workstreams():
    """The guidance pack's workstream module, activated through its selection."""
    require_selected("guidance")
    from ..packs.guidance import workstreams
    return workstreams


def boards_health():
    """The boards pack's health module, activated through its selection."""
    require_selected("boards")
    from ..packs.boards import health
    return health


def boards_correspondence():
    """The boards pack's correspondence module, activated through its selection."""
    require_selected("boards")
    from ..packs.boards import correspondence
    return correspondence
