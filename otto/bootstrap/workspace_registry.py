"""The workspace check registry, composed once for every caller.

``otto check``/``otto list``, ``otto impact``, the declared-transition guards
and the declaration checks all need the same registry: the engine's checks plus
the pack-owned always-checks of an opted-in workspace. Composing packs is the
composition root's job, so it lives here rather than in :mod:`otto.cli`, which
the engine modules used to reach back into.
"""
from __future__ import annotations

from .. import checks, declarations, templates, transitions
from . import providers


def _prose_floor(context):
    """The executable-prose floor read against the live argparse tree."""
    from .command_tree import _parser
    return checks.prose_floor(context, _parser())


def _with_prose_floor(entries):
    """Place the executable-prose check where the engine's generic checks end."""
    prose = checks.Check("executable-prose", "always",
                         "Check prose commands resolve against the live parser", _prose_floor)
    index = next((i for i, entry in enumerate(entries)
                  if entry.id == "agent-test-coverage-floor"), len(entries))
    return entries[:index] + (prose,) + entries[index:]


def workspace_registry(workspace, *, listing=False, include_prerequisite_errors=False,
                        composed=None):
    """Assemble the checks shared by CLI discovery, full runs and guard selection.

    Add the runner's always-check for opted-in workspaces, without duplicating
    a workspace's own agent-tests registration. Selected guards can opt in to
    prerequisite diagnostics without changing the full-run default. ``composed``
    is the command's one pack composition (PK-5b), threaded to the checks that
    read guidance or pipelines.
    """
    entries = checks.workspace_registry(
        workspace, listing=listing,
        include_prerequisite_errors=include_prerequisite_errors, composed=composed)
    entries = _with_prose_floor(entries)
    agent_tests = providers.guidance_agent_tests()
    if ((workspace.root / agent_tests.CASES_DIR.parent).is_dir()
            and not any(entry.id == "agent-tests" for entry in entries)):
        entries += (checks.Check("agent-tests", "always",
                                 "Check agent-test cases and run sheets",
                                 lambda context: agent_tests.validate(context.root,
                                                                     composed=composed)),)
    if (workspace.config.transitions is not None
            and workspace.config.transitions.directory is not None
            and not any(entry.id == "declared-transitions" for entry in entries)):
        from ..declarations import check_diagnostics
        entries += (checks.Check(
            "declared-transitions", "always", "Declared transitions are well-formed",
            lambda context, _workspace=workspace: check_diagnostics(_workspace)),)
    # CL-4a: while both a binding and its otto-schedule fence exist they must
    # agree; the check is silent unless the workspace declares both.
    if (workspace.config.comms.bindings
            and not any(entry.id == "comms-schedule-drift" for entry in entries)):
        from ..runtime.schedules import check_comms_schedule_drift
        entries += (checks.Check(
            "comms-schedule-drift", "always",
            "A declared binding agrees with its otto-schedule fence",
            lambda context, _workspace=workspace: check_comms_schedule_drift(_workspace)),)
    return entries


# §2: ``engine`` may not import ``bootstrap``, so the registry composed here is
# handed to the engine's guard readers instead of imported by them.
declarations.register_registry_factory(workspace_registry)
transitions.register_registry_factory(workspace_registry)
templates.register_registry_factory(workspace_registry)
