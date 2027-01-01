"""Command-line entry point for Otto.

The facade keeps ``main`` and ``console`` (the console script and every test
import exactly these) and routes each parsed noun to its handler.  The small
nouns (``graph``, ``contract``, ``docs``, ``broker``, ``gh``, …) are thin
sibling modules that import nothing from ``otto`` — the facade injects the engine
and the one output emitter (``otto.cli.emitter``).

P3-R1.2b finished the §2 boundary: the ``cli`` stratum imports ``application/``
and ``bootstrap`` and nothing else.  The remaining decisions and effects moved
into the composition root's per-noun use cases (``otto.bootstrap.chat``,
``.routing``, ``.pulse``, ``.comms``, ``.boards``, ``.schedules``,
``.adherence``, ``.permissions``, ``.calibration``), the module a thin door
reads arrives through ``otto.bootstrap.ports``, and the moved use cases render
through the one emitter this module wires into them at import.  No flag,
stream, exit status or door name changed.

P3-F4 finished the exit, output and consumer parity: every handler status here
names a code from ``otto.exits`` (none is a bare literal), the streams stay the
emitter's (no ``sys.stdout.write`` beside it), and the delegated command modules
(``otto.plan_cli``, ``otto.dated_cli``) take that writer as a keyword-only
``out`` instead of printing — they are the ``application`` stratum, so the CLI
injects the one emitter rather than letting them import it.

R1.6 finished the same contract inside the package: ``broker``, ``docs`` and
``transitions`` take the canonical codes as an injected ``exits`` port (so no
status is a bare literal anywhere under ``otto/``), and this module's own
refusals write through ``emitter.err`` by passing it to ``exits.refuse``.  The
status and output contract for the CLI is the table in
``dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-r1-6-status-output-contract.md``;
``tests/test_cli_exit_codes.py``'s ``PinnedInvocationTests`` replay every pinned
invocation through the library, console and module doors and compare status,
streams and file effects.

P3-F2 moved the heavier nouns' decisions and effects into library use cases that
never import this package: repository setup (``otto.engine.repo_setup``), the
setup/upgrade/new use cases, the check registry, task views/queue/admission, board
watch and host control (``otto.bootstrap``), and the argparse tree itself
(``otto.bootstrap.command_tree``, which ``_parser`` re-exports). P3-R1.5
finished the extraction: the permission mutation and its file write, the schedule
export, and the board-post effect are ``otto.bootstrap`` use cases
(``permissions_mutation``, ``schedules_export``, ``board_post``), and the escape
classifier is ``otto.bootstrap.failure``. The CLI parses, calls a use case and
renders its outcome. A command's failure is a refusal (the reason tells the caller
what to change) or an internal failure (``otto.exits.DEFECTS``, or an unexpected
``RuntimeError`` — both reported under their own ``otto: internal failure``
diagnostic by ``otto.bootstrap.failure``). ``python -m otto.cli`` runs
``otto/cli/__main__.py``, which shares the one exit helper ``otto.exits``.
"""

import json
from pathlib import Path

# The composition root's per-noun use cases: the decisions and effects no longer
# live in this stratum (§2: ``cli`` imports ``application/`` and ``bootstrap``).

from ..bootstrap import (adherence as adherence_dispatch, board_post, board_watch,
                         boards as boards_dispatch, chat as chat_dispatch,
                         comms as comms_dispatch, dispatch, failure, host_control,
                         permissions as permissions_dispatch, pin_instructions, providers,
                         pulse as pulse_dispatch, routing as routing_dispatch,
                         schedules as schedules_dispatch, schedules_export, task_dispatch,
                         workspace_setup)
from ..bootstrap.board_receipts import with_board_receipts
from ..bootstrap.command_tree import DEFAULT_PULSE_VIEWER, DEFAULT_PULSE_WINDOWS, _parser
from ..bootstrap.workspace_registry import workspace_registry as _workspace_registry
# Names tests and older callers import from ``otto.cli``; the implementations are
# the setup library's (``otto.engine.repo_setup``, via the setup use cases).
from ..bootstrap.workspace_setup import (
    _OTTO_REPOSITORY, _setup_create, _setup_git, _setup_hash, _setup_observe, _setup_package,
    _setup_root, _verify_release_pin, apply_setup, preview_setup)
from ..bootstrap.workspace_setup import heading_changes as _heading_changes
# The composition root's ports for this stratum: §2 lets ``cli`` import
# ``application`` and ``bootstrap`` and nothing below them.
from ..bootstrap import ports
from ..bootstrap.ports import PACKAGE_ROOT, exits, load_skill_config, load_workspace  # noqa: F401
from ..bootstrap.ports import transitions as transitions_engine  # noqa: F401
from ..bootstrap.boards import check_authored_body as _check_authored_body  # noqa: F401
from ..bootstrap.boards import gate_observer as _gate_observer  # noqa: F401
from ..bootstrap.boards import intervention_history as _intervention_history  # noqa: F401
from ..bootstrap.chat import _chat_authority  # noqa: F401
from ..bootstrap.comms import _comms_records  # noqa: F401
from ..bootstrap.pulse import _PULSE_SCHEMA_VERSION, board_codec as _board_codec  # noqa: F401
from ..bootstrap.pulse import _report_malformed_findings  # noqa: F401
from ..bootstrap.pulse import read_pulse as _read_pulse  # noqa: F401

#: The host's dispatch review provider (``reader(workspace, run=, assignment=, cutoff=)``); a
#: host that supplies one points this at it, as a test points ``_read_pulse``.
_read_dispatch = None
from . import appointments as appointments_handler
from . import broker as broker_handler
from . import contract as contract_handler
from . import docs as docs_handler
from . import emitter
from . import gh as gh_handler
from . import graph as graph_handler
from . import schedule as schedule_handler
from . import transitions as transitions_handler
from ..bootstrap import __version__
from ..pack_cli import compose_workspace

# The moved use cases render through the one output surface (P3-2): §2 forbids
# them from importing this stratum, so the port is handed over here, at the
# composition boundary, exactly as the engine's seams are registered.
for _use_case in (adherence_dispatch, boards_dispatch, chat_dispatch, comms_dispatch,
                  permissions_dispatch, pulse_dispatch, routing_dispatch, schedules_dispatch):
    _use_case.wire(emitter)
del _use_case


#: The facade seams for the moved ``otto comms`` use cases: this module owns the
#: patchable ``_comms_records`` global, so a test that patches ``otto.cli``'s
#: reader reaches the use case through the ``records`` keyword rather than the
#: use case's own module global.
def _comms_check_in(args, workspace, config, *, records=None):
    """``otto comms check-in``: post one role's check-in line through this stratum."""
    return comms_dispatch._comms_check_in(args, workspace, config,
                                          records=records or _comms_records)


def _comms_dive_brief(args, workspace, *, records=None):
    """``otto comms dive-brief``: render one Deep Dive brief through this stratum."""
    return comms_dispatch._comms_dive_brief(args, workspace, records=records or _comms_records)


def _answer_posted(args, reply_to, *, ask_id=None, records=None):
    """Whether ``reply_to`` names the posted comment answering ``ask_id``."""
    return comms_dispatch._answer_posted(args, reply_to, ask_id=ask_id,
                                         records=records or _comms_records)


#: ``otto new project``: the literal first argument that selects a project pack.
_PROJECT_MODE = "project"
# Workspace creation options a project pack cannot honour. Silently ignoring one
# would make a preview write or a pin quietly inert.
_WORKSPACE_ONLY_OPTIONS = (
    ("name", "--name"), ("pack_source", "--pack-source"), ("without_vision", "--without-vision"),
    ("repo_root", "--repo-root"), ("pin_commit", "--pin-commit"),
    ("pin_tag", "--pin-tag"), ("ci", "--ci"),
    ("preview", "--preview"), ("apply", "--apply"),
)


def _render_setup(outcome: workspace_setup.SetupOutcome, *, sort_keys: bool = True) -> int:
    """Print one setup-family outcome and return its status."""
    for note in outcome.notes:
        emitter.err(note)
    if outcome.created is not None:
        emitter.out(f"Created {outcome.created}")
    else:
        emitter.out(json.dumps(outcome.payload, indent=2, sort_keys=sort_keys))
    return exits.FAILURE if outcome.refused else exits.OK


def _upgrade_command(args) -> int:
    return _render_setup(workspace_setup.upgrade_workspace(
        root=args.root, repo_root=args.repo_root, protect_paths=args.protect_path,
        template_version=args.template_version, previous_package=args.previous_package,
        pin_commit=args.pin_commit, pin_tag=args.pin_tag, authority=args.authority,
        owner=args.owner, intake=args.intake, apply_id=args.apply), sort_keys=False)


def _setup_command(args) -> int:
    return _render_setup(workspace_setup.setup_workspace(
        root=args.root, repo_root=args.repo_root, owner=args.owner, intake=args.intake,
        context_file=args.context, protect_paths=args.protect_path,
        candidate=args.candidate, ci=args.ci, apply_id=args.apply))


def _new_project(args) -> int:
    """Create one project pack inside an existing workspace, or refuse cleanly."""
    refused = [option for attribute, option in _WORKSPACE_ONLY_OPTIONS
               if getattr(args, attribute, None)]
    if refused:
        raise ValueError("workspace creation option(s) do not apply to a project pack: "
                         + ", ".join(refused))
    created = workspace_setup.create_project_pack(
        root=getattr(args, "root", None), slug=args.slug, template=args.template,
        title=args.title)
    emitter.out(f"Created project {args.slug} from the {created.template} template: {created.target}")
    if created.navigation_error is not None:
        emitter.err(f"Project created, delivery links need attention: {created.navigation_error}. "
                    "Run `otto views generate` and `otto check` in the workspace.")
    return exits.OK


def _new_workspace(directory: Path, name: str | None, **options) -> int:
    """Create a fresh workspace without a checkout or adapter."""
    return _render_setup(workspace_setup.create_workspace(directory, name, **options))


def _transitions_inspect(args) -> int:
    """Module-free declared-transition inspection (list/show)."""
    return transitions_handler.run(args, out=emitter.out, err=emitter.err,
                                   declarations=ports.declarations(), exits=exits)


def _pin_instructions_command(args) -> int:
    if (args.ack is not None or args.actor_session is not None) and not args.for_role:
        raise ValueError("use --for ROLE with --ack or --actor-session")
    if args.ack is not None:
        pin_instructions.acknowledge(args.root, args.for_role, args.actor_session, args.ack)
        if args.json:
            emitter.document({"acknowledged": args.ack})
        else:
            emitter.out(f"Acknowledged {args.ack} locally for {args.for_role}")
        return exits.OK
    record = (pin_instructions.pending(args.root, args.for_role, args.actor_session)
              if args.for_role else pin_instructions.read(args.root))
    if args.json:
        emitter.document({"notice": record})
    elif record:
        emitter.out(pin_instructions.render(record))
    return exits.OK


def _task_views_dispatch(args, workspace, *, snapshot_provider=None, health_provider=None) -> int:
    """`otto task ready|flow|pulse`: one snapshot read, then a TD-4 view."""
    return task_dispatch.run_views(args, workspace, out=emitter.out, err=emitter.err,
                                   snapshot_provider=snapshot_provider,
                                   health_provider=health_provider)


def _task_admission_dispatch(args, workspace, *, snapshot_provider=None, context_provider=None) -> int:
    """`otto task ready --free`: read one registered snapshot and slot context; never reserve."""
    return task_dispatch.run_admission(args, workspace, out=emitter.out, err=emitter.err,
                                       snapshot_provider=snapshot_provider,
                                       context_provider=context_provider)


def _task_queue_dispatch(args, workspace, *, snapshot_provider=None, health_provider=None,
                         obligations_provider=None) -> int:
    """`otto task queue`: one snapshot read, then TD-6b role queues."""
    return task_dispatch.run_queue(args, workspace, out=emitter.out, err=emitter.err,
                                   snapshot_provider=snapshot_provider,
                                   health_provider=health_provider,
                                   obligations_provider=obligations_provider)


def _dispatch(args, workspace) -> int:
    """`otto transition|list|check|views|skills|pipeline`: the composition root's use case.

    The decision and its effects live in the composition root
    (``otto.bootstrap.dispatch``, P3-R1.2); this door keeps the name tests and
    older callers import from ``otto.cli`` and renders through ``emitter``.
    """
    return dispatch.run(args, workspace, out=emitter.out, err=emitter.err)


def _guidance(args, composed=None) -> int:
    """`otto guidance`: the composition root's document reader (P3-R1.2)."""
    return dispatch.run_guidance(args, out=emitter.out)


def _graph(args) -> int:
    """`otto graph resolve|capture`: read-only reads against the configured remotes."""
    return graph_handler.run(args, out=emitter.out, err=emitter.err,
                             release_graph=ports.delivery_release_graph())


def _contract(args) -> int:
    """`otto contract verify`: prove a producer's exports against its consumers."""
    return contract_handler.run(args, out=emitter.out,
                                consumer_contract=ports.delivery_consumer_contract())


def _docs_command(args) -> int:
    """`otto docs`: print, regenerate or verify the generated grammar tables."""
    return docs_handler.run(args, out=emitter.out, err=emitter.err,
                            declarations=ports.declarations(), exits=exits)


def _broker_command(args) -> int:
    """`otto broker`: verify a server-side custody decision offline (C12-2)."""
    return broker_handler.run(args, out=emitter.out, err=emitter.err,
                              broker=ports.delivery_broker(), exits=exits)


def _gh(args) -> int:
    """`otto gh`: read GitHub endpoints and check rollups through the adapter."""
    return gh_handler.run(args, out=emitter.out, gh=ports.gh())


def _board_command(args) -> int:
    """Read-only observations, or watch through an exact controller binding."""
    return board_watch.run(args, out=emitter.out)


def _host_command(args) -> int:
    """`otto host ...` (HB-3). Exit 0 accepted, 1 refused/unsupported, 3 unknown/blocked."""
    return host_control.run(args, out=emitter.out)


def _schedule_command(args) -> int:
    """`otto schedule ...`: durable OS-backed check-ins (exit 0 ok, 1 refused, 3 blocked)."""
    return schedule_handler.run(args, out=emitter.out,
                                linux_scheduler=ports.hosts_linux_scheduler())


@with_board_receipts
def main(argv: list[str] | None = None) -> int:
    """Dispatch an Otto command and return its exit status."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.version:
        emitter.out(f"otto {__version__}")
        return exits.OK
    if args.command is None:
        exits.refuse("a command is required", parser=parser, write=emitter.err)
    if args.command == "check" and bool(args.base) != bool(args.event or args.body_file):
        exits.refuse("--base and one of --event or --body-file must be supplied together",
                     parser=parser, write=emitter.err)
    try:
        if args.command == "plan":
            from ..plan_cli import run as run_plan
            return run_plan(args, out=emitter.out)
        if args.command in ("today", "work"):
            from ..dated_cli import run as run_dated
            return run_dated(args, out=emitter.out)
        if args.command == "new":
            if args.directory == Path(_PROJECT_MODE):
                return _new_project(args)
            if args.slug is not None or args.title is not None:
                raise ValueError("a project pack takes the literal 'project' first: "
                                 "otto new project <slug> [--template standard|loop]")
            return _new_workspace(args.directory, args.name, vision=not args.without_vision,
                                  template=args.template, pack_source=args.pack_source,
                                  preview_only=args.preview, preview_id=args.apply,
                                  repo_root=args.repo_root, pin_commit=args.pin_commit,
                                  pin_tag=args.pin_tag, ci=args.ci)
        if args.command == "setup":
            return _setup_command(args)
        if args.command == "pin-instructions":
            return _pin_instructions_command(args)
        if args.command == "settings":
            config, _, _ = ports.config_read_validator()(args.root).declaration()
            emitter.out(json.dumps(workspace_setup.effective_settings(config), indent=2))
            return exits.OK
        if args.command == "upgrade":
            return _upgrade_command(args)
        if args.command == "list" and args.root.is_dir():
            try:
                (args.root / "otto.toml").lstat()
            except FileNotFoundError:
                emitter.err("no otto.toml found")
                return exits.OK
        if args.command == "agent-test":
            return providers.guidance_agent_tests().run(args.root, args,
                                   composed=compose_workspace(
                                       load_workspace(args.root, validate_registrations=False),
                                       package_root=PACKAGE_ROOT))
        if args.command == "calibrate":
            from ..calibration import cli as calibration_cli
            return calibration_cli.run(args)
        if args.command == "guidance":
            return dispatch.run_guidance(args, out=emitter.out)
        if args.command == "workstreams":
            workstreams = providers.guidance_workstreams()
            workspace = load_workspace(args.root, validate_registrations=False)
            result = workstreams.search_workstreams(
                args.root, workspace.skill_config,
                role=args.role, query=args.search,
                all_roles=args.all_roles, shared_only=args.shared,
                include_shared=not args.no_shared,
                composed=compose_workspace(workspace, package_root=PACKAGE_ROOT))
            emitter.out(workstreams.render_workstreams(result, args.format), end="")
            return exits.OK
        if args.command == "ci":
            from .. import project_ci
            return project_ci.run(args.root, args)
        if args.command == "impact":
            return ports.impact().run(args.root, args, registry_factory=_workspace_registry)
        if args.command == "packs":
            workspace_config = ports.config_module()
            from ..pack_cli import run as packs_run
            # The P2 commit boundary is the engine module ``transitions`` (the
            # layer ``application`` only re-exports); ``otto/cli.py`` already
            # imports it, so injecting it here keeps ``otto.pack_cli`` — and
            # ``otto.application`` — out of the frozen core-path SCC.
            return packs_run(args.root, args, workspace_config,
                             commit_boundary=transitions_engine)
        if args.command == "tool":
            workspace_config = ports.config_module()
            from ..pack_cli import run_tool as tool_run
            return tool_run(args.root, args, workspace_config)
        if args.command == "gh":
            return _gh(args)
        if args.command == "graph":
            return _graph(args)
        if args.command == "contract":
            return _contract(args)
        if args.command == "docs":
            return _docs_command(args)
        if args.command == "broker":
            return _broker_command(args)
        if args.command == "transitions":
            return _transitions_inspect(args)
        if args.command == "run":
            run_command = ports.runs().run_command
            workspace = load_workspace(args.root, validate_registrations=False)
            return run_command(workspace, args,
                               composed=compose_workspace(workspace, package_root=PACKAGE_ROOT))
        if args.command == "board":
            if args.board_command == "sender":
                from ..pulse_review_cli import sender_command
                return sender_command(args, load_workspace(args.root), emitter.out)
            if args.board_command == "post":
                with board_watch.post_as(args.actor, args.actor_session):
                    return boards_dispatch.post(args)
            if args.board_command == "ensure":
                return boards_dispatch.ensure(args)
            if args.board_command == "repair-root":
                return boards_dispatch.repair_root(args)
            if args.board_command == "reset-reserved":
                return boards_dispatch.reset_reserved(args)
            if args.board_command == "health":
                return ports.boards_health().run_health_command(args)
            if args.board_command == "outstanding":
                return ports.boards_correspondence().run_outstanding_command(args)
            return _board_command(args)
        if args.command == "comms":
            return comms_dispatch.run(args, records=_comms_records)
        if args.command == "permissions":
            return permissions_dispatch.run(args)
        if args.command == "launch":
            return routing_dispatch.launch(args)
        if args.command == "claim":
            return routing_dispatch.claim(args)
        if args.command == "appointments":
            return appointments_handler.run(
                args, out=emitter.out, projection=ports.runtime_appointments(),
                transport=ports.runtime_appointments_transport())
        if args.command == "routing":
            return routing_dispatch.run(args)
        if args.command == "usage":
            return ports.usage().run_usage_command(args)
        if args.command == "pulse":
            return pulse_dispatch.run(args, read=_read_pulse, read_dispatch=_read_dispatch)
        if args.command == "task-events":
            from ..task_events_cli import run as run_task_events
            workspace = (load_workspace(args.root, validate_registrations=False)
                         if (args.root / "otto.toml").is_file() else None)
            return run_task_events(args, out=emitter.out, workspace=workspace)
        if args.command == "task":
            workspace = load_workspace(args.root, validate_registrations=False)
            if args.task_command == "queue":
                return _task_queue_dispatch(args, workspace)
            if args.task_command == "ready" and args.free:
                return _task_admission_dispatch(args, workspace)
            return _task_views_dispatch(args, workspace)
        if args.command == "wake-role":
            if not args.exit:
                pin_instructions.remind(args.root, args.role, args.session, err=emitter.err)
            return ports.wake().run_wake_command(args)
        if args.command == "lanes":
            return ports.runtime_lanes().run_lanes_command(args)
        if args.command == "accounting":
            return ports.runtime_lanes().run_accounting_command(args)
        if args.command == "schedules":
            return schedules_dispatch.run_table(args)
        if args.command == "adherence":
            return adherence_dispatch.run(args)
        if args.command == "host-profile":
            return ports.host_profile().run_host_profile_command(args)
        if args.command == "host":
            return _host_command(args)
        if args.command == "schedule":
            return _schedule_command(args)
        if args.command == "session":
            return ports.hosts_session_index().run_session_command(args)
        if args.command == "chat":
            return chat_dispatch.run(args)
        workspace = load_workspace(args.root, validate_registrations=False)
        return dispatch.run(args, workspace, out=emitter.out, err=emitter.err)
    except Exception as exc:
        # One classifier, in the library (``otto.bootstrap.failure``): a typed
        # refusal, or the ``OSError``/``ValueError``/``CalledProcessError`` a
        # command raises about its caller's input, prints its reason alone; a
        # named defect and an unexpected ``RuntimeError`` are reported as an
        # internal failure and keep their traceback. ``SystemExit`` is a
        # ``BaseException``, so ``exits.refuse`` still propagates to
        # ``exits.run``.
        return failure.report(exc, err=emitter.err)


def console() -> None:
    """Run ``main`` and exit with its status — the one door both spellings use.

    The console script (``otto = otto.cli:console``, ``pyproject.toml``) and
    ``python -m otto.cli`` (which runs ``otto/cli/__main__.py``) both call this,
    so every door reaches the one helper, ``otto.exits.run``.
    """
    exits.run(main)
