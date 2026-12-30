"""The packaged rule factories: ``packaged:dispatch`` and ``packaged:software``.

§2 forbids ``engine`` from importing ``packs``, but :mod:`otto.declarations` must
resolve a workspace's ``[transitions].rules = "packaged:<name>"`` to the
pack-composed factory that fills the names its own registry omits.  The
composition root owns the packs, so the two factories live here and are handed
back to the engine on activation through
:func:`otto.declarations.register_packaged_rules`, exactly as
:mod:`otto.bootstrap.workspace_registry` hands over the workspace check registry.
"""
from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ..declarations import (
    LIFECYCLE_COMMANDS,
    RuleEntry,
    RuleRegistry,
    StateRead,
    _adapter_board_reader,
    _adapter_dispatch_registry,
    register_packaged_rules,
)
from ..packs.delivery.dispatch_commands import (
    CapacityStore,
    CommandInputs,
    Session,
    bind_command_rules,
    command_port,
    register_command_decisions,
)
from ..packs.delivery.dispatch_ports import bind_dispatch_rules
from ..packs.delivery.software_lifecycle import POLICY_EXPORT, software_lifecycle_reader


def _packaged_dispatch_rules(workspace) -> RuleRegistry:
    """The packaged dispatch rules factory: `[dispatch]` needs no dev module.

    Named as `rules = "packaged:dispatch"`. It composes the packaged dispatch
    machinery over the workspace's declared manifest, so a workspace can
    declare dispatch without an adapter module of its own.
    """
    if workspace.config.dispatch is None:
        return RuleRegistry()
    return bind_command_rules(
        bind_dispatch_rules(workspace, register_command_decisions(RuleRegistry())))


def _packaged_software_rules(workspace, composed=None, *,
                             dispatch: RuleRegistry | None = None) -> RuleRegistry:
    """The packaged software rules factory: `software.lifecycle` needs no adapter.

    Named as `rules = "packaged:software"`. It supplies the lifecycle reader the
    selected software workspace's dispatch manifests declare (``[state] reader =
    "software.lifecycle"``). For ``task-close`` the reader joins the authored
    pack to the workspace's declared ``[dispatch]`` snapshot and its
    ``software_proofs`` export through ``software_close_state``; every other
    command is the pack reader alone. Without the declared dispatch binding the
    join fails closed, so a plain selected workspace needs no adapter module of
    its own.

    A workspace that declares ``[dispatch]`` supplies its domain ports through
    the optional ``software_dispatch_rules`` adapter export (mirroring
    ``[transitions].rules``); the packaged factory only composes them. A
    caller may pass the ``[dispatch]`` machinery already composed as
    ``dispatch``; the packaged lifecycle reader is then bound to that
    registry's snapshot instead of a second composition.
    """
    if dispatch is None:
        dispatch = RuleRegistry()
        if workspace.config.dispatch is not None:
            supplied = _adapter_dispatch_registry(workspace)
            dispatch = bind_command_rules(
                bind_dispatch_rules(workspace, register_command_decisions(supplied),
                                    hb_reader=_adapter_board_reader(workspace)))
    snapshot = dispatch.readers.get("dispatch.snapshot")
    readers = dict(dispatch.readers)
    readers["software.lifecycle"] = RuleEntry(
        _trusted_lifecycle_state(
            workspace, snapshot.func if snapshot else None,
            software_lifecycle_reader(workspace, snapshot.func if snapshot else None,
                                      composed=composed)),
        source="packaged:software")
    return RuleRegistry(readers, dict(dispatch.predicates),
                        dict(dispatch.effects), dict(dispatch.decisions))


def _trusted_lifecycle_state(workspace, snapshot_reader, base):
    """Compose the workspace's trusted ``software_policy`` for the whole lifecycle.

    ``software.lifecycle`` reads that one trusted channel for its own
    policy-command allowlist; the delivery lifecycle's other declarations
    (``task-accept``, ``task-claim``, ``task-release``, ``submit``) also read the
    trusted ``head`` and ``board.repository``/``board.number`` it supplies, and
    had no source for them on the packaged path. The engine composes the same
    channel for every lifecycle command and stays fail-closed: with no export, no
    snapshot or an unreadable one it fabricates nothing, so a declaration that
    needs trusted state refuses on the absent value rather than passing.
    """
    module = getattr(workspace, "_module", None)
    export = getattr(module, POLICY_EXPORT, None) if module is not None else None
    if not callable(export):
        return base

    def session_for(invocation):
        # The export's ``session`` is the TD one when the workspace composes a
        # ``[dispatch]`` snapshot and ``None`` otherwise; an export that needs a
        # session it did not get raises, and the read above fails closed.
        if snapshot_reader is None:
            return None
        value = snapshot_reader(invocation)
        ports = value.values["dispatch_ports"]
        inputs = command_port(ports, invocation, "command_inputs", CommandInputs)
        store = command_port(ports, invocation, "command_store", CapacityStore)
        return Session(invocation, value.values["snapshot"], ports, inputs, store)

    def reader(invocation):
        state = base(invocation)
        if not isinstance(state, StateRead) or invocation.command not in LIFECYCLE_COMMANDS:
            return state
        try:
            mapping = export(invocation, session_for(invocation))
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            return state
        if not isinstance(mapping, Mapping):
            return state
        return StateRead({**dict(mapping), **dict(state.values)}, state.findings)
    return reader


PACKAGED_RULES = MappingProxyType({"dispatch": _packaged_dispatch_rules,
                                   "software": _packaged_software_rules})


def compose() -> None:
    """Activate the factories once ``delivery`` is in the effective PK-S selection.

    The composition root (:mod:`otto.bootstrap`) publishes this as the
    ``packaged_rules`` activator, so ``otto.declarations`` reaches it over the
    seam in :mod:`otto.core.engine_seams` on first use.  It lives here rather
    than in :mod:`otto.bootstrap.composition` because ``composition`` importing
    this sibling module would close an ``otto.bootstrap`` ↔
    ``otto.bootstrap.composition`` import cycle.  Refuses by name — importing
    none of the code below — for a wheel without the pack, or a process that
    never selected it.
    """
    from ..inventory import require_selected
    require_selected("delivery")
    activate()


def activate() -> None:
    """Hand the pack-composed factories to the engine's declaration reader.

    §2: ``engine`` may not import ``bootstrap``, so the factories are handed over
    rather than imported by it. Importing this module registers nothing;
    ``compose`` above calls this once the ``delivery`` pack is in the effective
    PK-S selection.
    """
    register_packaged_rules(PACKAGED_RULES)
