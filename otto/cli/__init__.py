"""Command-line entry point for Otto.

P3-2 tore the former 5,000-line ``otto/cli.py`` into this ``otto/cli/`` package:
the facade here keeps ``main`` and ``console`` (the console script and every test
still import exactly these) and routes each parsed noun to its handler. The
small nouns (``graph``, ``contract``, ``docs``, ``broker``, ``gh``, …) are thin
sibling modules that import nothing from ``otto`` — the facade injects the engine
and the one output emitter (``otto.cli.emitter``).

P3-F4 finished the exit, output and consumer parity: every handler status here
names a code from ``otto.exits`` (none is a bare literal), the streams stay the
emitter's (no ``sys.stdout.write`` beside it), and the delegated command modules
(``otto.plan_cli``, ``otto.dated_cli``) take that writer as a keyword-only
``out`` instead of printing — they are the ``application`` stratum, so the CLI
injects the one emitter rather than letting them import it.

P3-F2 moved the heavier nouns' decisions and effects into library use cases that
never import this package: repository setup (``otto.engine.repo_setup``), the
setup/upgrade/new use cases, the check registry, task views/queue/admission, board
watch and host control (``otto.bootstrap``), and the argparse tree itself
(``otto.bootstrap.command_tree``, which ``_parser`` re-exports). The CLI parses,
calls a use case and renders its outcome. A command's failure is a refusal (the
message tells the caller what to change) or an internal failure
(``otto.exits.DEFECTS``, reported under its own ``otto: internal failure``
diagnostic). ``python -m otto.cli`` runs ``otto/cli/__main__.py``, which shares
the one exit helper ``otto.exits``.
"""

from dataclasses import asdict
import inspect
from pathlib import Path
import sys
import subprocess
import traceback
import re
import json
from ..bootstrap import board_watch, host_control, pin_instructions, task_dispatch, workspace_setup
from ..bootstrap.board_receipts import configured_comment_check, with_board_receipts
from ..bootstrap.command_tree import DEFAULT_PULSE_VIEWER, DEFAULT_PULSE_WINDOWS, _parser
from ..bootstrap.workspace_registry import workspace_registry as _workspace_registry
# §2: ``engine`` (``declarations``) may not import ``packs``, but a workspace's
# ``[transitions].rules = "packaged:<name>"`` must resolve to the pack-composed
# factory. The composition root hands the factories over at import, exactly as
# the workspace check registry above is handed over — never from ``otto/__init__``,
# which stays a leaf so ``otto.controller``/``otto.cadence`` keep their
# stdlib-only import closures.
from ..bootstrap import packaged_rules as _packaged_rules  # noqa: F401
# Names tests and older callers import from ``otto.cli``; the implementations are
# the setup library's (``otto.engine.repo_setup``, via the setup use cases).
from ..bootstrap.workspace_setup import (
    _OTTO_REPOSITORY, _setup_create, _setup_git, _setup_hash, _setup_observe, _setup_package,
    _setup_root, _verify_release_pin, apply_setup, preview_setup)
from ..bootstrap.workspace_setup import heading_changes as _heading_changes
from . import broker as broker_handler
from . import contract as contract_handler
from . import docs as docs_handler
from . import emitter
from . import gh as gh_handler
from . import graph as graph_handler
from . import schedule as schedule_handler
from . import transitions as transitions_handler
from .. import __version__, checks, exits, transitions, views
from ..packs.guidance import agent_tests
from ..pack_cli import compose_workspace
from ..config import load_skill_config, load_workspace
from ..packs.guidance.workstreams import render_workstreams, search_workstreams
from ..pipelines import list_pipelines, show_pipeline
from ..skills.builder import build_packages
from ..skills.installer import install_packages
from ..templates import PACKAGE_ROOT


def _read_json_file(path, *, what):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"the {what} at {path} could not be read: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"the {what} at {path} is not JSON: {exc}") from exc


def _chat_binding(args):
    """Resolve ``--routes``/``--repo-id``/``--issue`` into one thread binding."""
    from ..runtime.quick_chat import resolve_binding

    if args.routes is None:
        raise ValueError("otto chat needs --routes (or OTTO_CHAT_ROUTES)")
    projection = _read_json_file(args.routes, what="route projection")
    return resolve_binding(projection, repo_id=args.repo_id, issue=args.issue)


def _chat_authority(args):
    """The coordination authority the terminal writes through.

    One document, two transports, exactly one authority: a local file
    (``--coordination`` / ``OTTO_CHAT_COORDINATION``) is the terminal's own
    transport, and a Git remote (``OTTO_CHAT_COORDINATION_GIT``) is the *durable*
    one -- the one Git compare-and-swap over ``refs/otto/coordination/document``
    that two hosts with no shared filesystem fence each other through. Naming both
    is refused rather than resolved into a silent choice, and the Git transport
    proves its ref namespace clear (no colliding ``refs/otto/coordination``) before
    the first write, so a parent/child ref collision is a refusal, not a lost write.
    """
    import os

    from ..runtime.github_authority import (FileCoordinationRef, GitCoordinationRef,
                                            GitHubBackedAuthority)

    remote = os.environ.get("OTTO_CHAT_COORDINATION_GIT")
    if remote and args.coordination is not None:
        raise ValueError("otto chat takes a coordination file or a Git remote, never both "
                         "(--coordination and OTTO_CHAT_COORDINATION_GIT)")
    if remote:
        return GitHubBackedAuthority(GitCoordinationRef(remote))
    if args.coordination is None:
        raise ValueError("otto chat needs --coordination (or OTTO_CHAT_COORDINATION), "
                         "or a Git remote in OTTO_CHAT_COORDINATION_GIT")
    return GitHubBackedAuthority(FileCoordinationRef(args.coordination))


def _github_read():
    """The live GitHub GET the production thread reader is bound to."""
    from .. import gh

    return gh.read


def _file_reader(path):
    """A comments file read *for one thread only*.

    The file is a projection of one thread's comments, but it is the reader that
    must honour ``repository``/``issue``: a row naming a different repository or
    issue is dropped here rather than folded into this thread's transcript, so two
    threads can never bleed into one another.  Rows that name no thread at all are
    dropped as well -- a comment whose thread cannot be read is never assumed to
    belong to this one.
    """
    from ..runtime import quick_chat

    comments = _read_json_file(path, what="comments")

    class _FileReader:
        def comments_after(self, *, repository, issue, after_id):
            scoped = quick_chat.scope_comments(comments, repository=repository, issue=issue)
            return [row for row in scoped
                    if int(row.get("comment_id") or 0) > after_id]

    return _FileReader()


def _chat_command(args) -> int:
    """Dispatch one ``otto chat`` verb over the one thread contract."""
    from ..runtime import directory as directory_mod

    try:
        if args.chat_command == "directory":
            workspace = load_workspace(args.root, validate_registrations=False)
            bindings = list(workspace.config.comms.bindings.values())
            assignments = (_read_json_file(args.assignments, what="assignments")
                           if args.assignments else [])
            liveness = (directory_mod.parse_liveness_snapshot(
                _read_json_file(args.liveness, what="liveness snapshot"))
                if args.liveness else None)
            document = directory_mod.build_directory(
                bindings=bindings, assignments=assignments, liveness=liveness)
            directory_mod.parse_directory(document)
            payload = directory_mod.directory_json(document)
            if args.out is not None:
                args.out.write_text(payload, encoding="utf-8")
            if args.json:
                emitter.out(payload, end="")
            else:
                emitter.out(directory_mod.render_directory(document), end="")
            return exits.OK

        if args.chat_command == "next":
            from ..runtime.quick_chat import GitHubThreadReader, read_next, resolve_cursor

            if args.owner_id is None:
                raise ValueError("otto chat next needs --owner-id (or OTTO_OWNER_ID)")
            binding = _chat_binding(args)
            cursor_file = Path(args.cursor_file) if args.cursor_file is not None else None
            cursor = resolve_cursor(args.cursor, cursor_file)
            # A local projection when one is given (offline proof), else the live
            # paginated GitHub read: one contract, one reader shape, two bindings.
            reader = (_file_reader(args.comments) if args.comments is not None
                      else GitHubThreadReader(_github_read()))
            event = read_next(reader, binding=binding, owner_id=args.owner_id,
                              cursor=cursor, wait=args.wait, timeout=args.timeout)
            if event is None:
                if args.json:
                    emitter.out(json.dumps({"event": None}))
                return exits.FAILURE
            if cursor_file is not None:
                # Persist the cursor so a restart resumes after this event: the
                # last handled comment id is the one thing a fresh terminal needs.
                cursor_file.write_text(f"{event.comment_id}\n", encoding="utf-8")
            emitter.out(json.dumps({"event": event.to_dict()}, sort_keys=True)
                  if args.json else f"{event.kind} {event.comment_id} {event.author}: {event.body}")
            return exits.OK

        from ..runtime.github_authority import COORDINATOR
        from ..runtime.quick_chat import (claim_coordinator, render_coordinator_prompt,
                                         render_worker_prompt, take_over)

        binding = _chat_binding(args)
        authority = _chat_authority(args)
        operation_id = args.operation_id or args.holder
        if args.chat_command == "start":
            generation = authority.generation(binding.thread.name)
            lease = authority.claim(binding.thread.name, args.holder, operation_id,
                                    expected_generation=generation)
            payload = {"thread": binding.identity, "repo_id": binding.thread.repo_id,
                       "issue": binding.thread.issue, "seat": "worker",
                       "holder": lease.holder, "generation": lease.generation,
                       "prompt": render_worker_prompt(thread=binding.thread, run=binding.route.run,
                                                      board=binding.route.board)}
        elif args.chat_command == "attach":
            generation = (args.expected_generation if args.expected_generation is not None
                          else authority.generation(binding.thread.name, scope=COORDINATOR))
            lease = claim_coordinator(binding, authority, holder=args.holder,
                                      operation_id=operation_id,
                                      expected_generation=generation)
            payload = {"thread": binding.identity, "repo_id": binding.thread.repo_id,
                       "issue": binding.thread.issue, "seat": "coordinator",
                       "holder": lease.holder, "generation": lease.generation,
                       "prompt": render_coordinator_prompt(thread=binding.thread)}
        else:  # take-over
            lease = take_over(binding, authority, holder=args.holder, operation_id=operation_id,
                              expected_generation=args.expected_generation)
            payload = {"thread": binding.identity, "repo_id": binding.thread.repo_id,
                       "issue": binding.thread.issue, "seat": "coordinator",
                       "holder": lease.holder, "generation": lease.generation,
                       "predecessor": lease.predecessor,
                       "prompt": render_coordinator_prompt(thread=binding.thread)}
        if args.json:
            emitter.out(json.dumps(payload, sort_keys=True))
        else:
            emitter.out(f"{payload['seat']} seat {payload['thread']}: {payload['holder']} "
                  f"generation {payload['generation']}")
            emitter.out(payload["prompt"])
        return exits.OK
    except (OSError, ValueError, RuntimeError) as exc:
        emitter.err(f"otto chat: {exc}")
        return exits.FAILURE


def _routing_state_path(args):
    """The allocation state file ``otto routing`` reads and writes.

    The canonical flag is ``--state-dir``; it resolves the file ``<dir>/state.json``.
    The hidden compat spelling ``--state`` still names the file directly, so every
    pinned invocation replays unchanged. The two are mutually exclusive (see
    ``_routing_args``), so a caller cannot pass a directory and a file at once.
    """
    if args.state_dir is not None:
        return args.state_dir / "state.json"
    return args.state


def _routing_scope(args):
    """The allocation scope a write targets: the routing document's own path."""
    from ..runtime import routing as routing_runtime

    table = routing_runtime.optional_routing(path=args.routing, workspace=args.workspace)
    return (table or {}).get("path")


def _routing_bindings(pairs):
    """Parse ``ROUTE=TARGET`` arguments into an ordered mapping."""
    bindings: dict[str, str] = {}
    for pair in pairs:
        route, separator, target = str(pair).partition("=")
        if not separator or not route.strip() or not target.strip():
            raise ValueError(f"expected ROUTE=TARGET, got {pair!r}")
        bindings[route.strip()] = target.strip()
    return bindings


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


_PROJECT_MODE = "project"
# Workspace creation options a project pack cannot honour. Silently ignoring one
# would make a preview write or a pin quietly inert.
_WORKSPACE_ONLY_OPTIONS = (
    ("name", "--name"), ("without_vision", "--without-vision"),
    ("repo_root", "--repo-root"), ("pin_commit", "--pin-commit"),
    ("pin_tag", "--pin-tag"), ("ci", "--ci"),
    ("preview", "--preview"), ("apply", "--apply"),
)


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
    from .. import declarations

    return transitions_handler.run(args, out=emitter.out, err=emitter.err,
                                   declarations=declarations)


def _supported(func, **candidates):
    """The subset of ``candidates`` that ``func`` actually declares.

    The CLI is the last piece of the pulse-v2 change to land, so it is built to
    run against both contract versions: a keyword the bound callable does not take
    is dropped rather than raising ``TypeError``. Against ``otto.pulse/1`` the
    v2-only names (``windows``, ``viewer``, ``progress``) are filtered out; the
    moment the v2 modules merge, the same call carries them.
    """
    parameters = inspect.signature(func).parameters
    if any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()):
        return dict(candidates)
    return {name: value for name, value in candidates.items() if name in parameters}


def _board_codec(workspace, *, findings=None, review_reader=None):
    """The board parsers ``otto.pulse/2`` reads posts with, bound from the board pack.

    ``findings``, when given, collects one record per post that attempted a
    board message but would not parse (a real malformed post). A headerless
    post is prose, not a board message, and stays silently skipped, so this
    read is not noisy about ordinary comments (RM#22).
    """
    from ..packs.boards.boards import (BoardFormatError, attempts_board_message,
                                       continuation_link, parse_message)
    from ..packs.boards.comms import (RESOLUTION_MESSAGE_TYPES, parse_field_block,
                                      parse_intervention, parse_pulse, post_evidence)
    from ..packs.boards.correspondence import outstanding
    from ..packs.boards.health import ObservedMessage, health_settings
    from ..pulse_events import BoardCodec, PostEvidence
    from ..runtime.lead_digest import comment_entry
    from ..runtime.schedules import derive_routes

    reported = set()

    def parse_posts(posts):
        observations = []
        for post in posts:
            try:
                message = parse_message(post.body,
                                        extra_types=workspace.config.board_type_extensions)
            except BoardFormatError as exc:
                # A headerless post is prose, not a board message; a post laid
                # out in the board's own grammar that will not parse is a real
                # reader finding, surfaced rather than dropped in silence.
                if (findings is not None and post.comment_id not in reported
                        and attempts_board_message(post.body)):
                    reported.add(post.comment_id)
                    findings.append({"comment_id": post.comment_id, "board": post.board,
                                     "author": post.author or None, "url": post.url or None,
                                     "error": str(exc)})
                continue
            observations.append(ObservedMessage(
                message=message, comment_id=post.comment_id,
                segment_issue=int(post.board.rpartition("#")[2]), author=post.author or None,
                observed_at=post.at, url=post.url, body=message.body))
        return observations

    parsed_posts = observations = None

    def waiting(posts, *, role, run, now):
        """Parse the same evidence once. Each intervention still has its own as-of time."""
        nonlocal parsed_posts, observations
        snapshot = tuple(posts)
        if snapshot != parsed_posts:
            observations = parse_posts(snapshot)
            parsed_posts = snapshot
        report = outstanding(observations, health_settings(), role=role, run=run, now=now)
        return {row["message_id"]: row["root_ref"] for row in report["rows"]
                if row["group"] == "waiting"}

    def parents():
        from ..pulse_review_cli import review_parents
        return review_parents(workspace)

    return BoardCodec(comment_entry, parse_field_block, continuation_link,
                      RESOLUTION_MESSAGE_TYPES, derive_routes, parse_intervention, waiting,
                      lambda body: PostEvidence(**post_evidence(body)), checkin=parse_pulse,
                      review_reader=review_reader, review_parents=parents,
                      authenticate=configured_comment_check(
                          cwd=getattr(workspace, "root", None),
                          extra_types=workspace.config.board_type_extensions))


def _report_malformed_findings(findings, progress, *, all_findings=False):
    """Keep the default stderr sample bounded even when a caller reads stdout first."""
    if not findings or progress is None:
        return
    samples = findings if all_findings else findings[:5]
    for finding in samples:
        line = (f"malformed board comment {finding['comment_id']} on {finding['board']} "
                f"by {finding['author'] or 'unknown'}: {finding['error']}")
        if finding["url"]:
            line += f" ({finding['url']})"
        if not all_findings and len(line.encode()) > 512:
            line = line.encode()[:509].decode(errors="ignore") + "..."
        progress(line)
    if len(samples) < len(findings):
        progress(f"{len(findings)} malformed board comments, showing {len(samples)}. "
                 "Set OTTO_PULSE_ALL_FINDINGS=1 for every diagnostic.")


def _read_pulse(workspace, *, scope=None, window="24h", at=None, read=None, dates=None,
                windows=None, viewer=None, progress=None, end=None, branch_checks=None,
                review_reader=None):
    """Bind the same dispatch, adherence and budgeted GitHub ports as the other readers.

    One function serves both contract versions. Against ``otto.pulse/1`` it reads
    the single ``window``; when the v2 reader answers to ``windows`` and ``viewer``
    the same call reads every window for the named viewer. The version is read from
    the reader's own signature, so the CLI needs no flag to switch. ``end`` is the
    present instant a caller reading several workspaces shares; ``at`` reads the past.
    Base CI is read only through ``branch_checks``, which the commands bind to
    ``gh.branch_checks``.
    """
    import os
    from datetime import datetime, timezone
    from functools import partial
    from .. import adherence, gh
    from ..packs.delivery import dispatch_types
    from ..declarations import Invocation, load_rule_registry
    from ..packs.delivery.dispatch_types import workspace_scope_graph
    from ..packs.delivery.dispatch_views import Window
    from ..pulse import duration, read_pulse
    from ..runtime.lanes import CONTROL_ENV

    spans = tuple(windows) if windows else ((window,) if isinstance(window, str) else tuple(window))
    end = end or (datetime.fromisoformat(at) if isinstance(at, str)
                  else at or datetime.now(timezone.utc))
    readers = load_rule_registry(workspace).readers

    def invoke(name, when, since):
        arguments = {"at": when.isoformat(), "since": since.isoformat()}
        invocation = Invocation("pulse", workspace.root, arguments, workspace=workspace)
        return readers[name].func(invocation).values

    findings = []
    ports = _supported(
        read_pulse,
        historical=at is not None, sources=workspace_scope_graph(workspace), invoke=invoke,
        read=read or partial(gh.read, operation="pulse"),
        dates=dates or partial(gh.commit_dates, operation="branch-tips"),
        branch_checks=branch_checks,
        adherence=adherence, contracts=dispatch_types,
        control_dir=os.environ.get(CONTROL_ENV), progress=progress,
        board_codec=_board_codec(workspace, findings=findings, review_reader=review_reader))
    if "windows" in inspect.signature(read_pulse).parameters:
        report = read_pulse(workspace, scope=scope, windows=spans,
                            viewer=viewer or DEFAULT_PULSE_VIEWER, end=end, **ports)
    else:
        current = Window.ending_at(end, duration(spans[0]))
        report = read_pulse(workspace, scope=scope, current=current, **ports)
    _report_malformed_findings(findings, progress,
                               all_findings=os.environ.get("OTTO_PULSE_ALL_FINDINGS") == "1")
    return report


#: The version of the ``otto pulse`` diagnostic document. ``LOAD FAILED`` shares
#: the channel and the versioning convention of every other structured Otto
#: report, so a consumer reads one field to know the shape it is parsing.
_PULSE_SCHEMA_VERSION = "pulse/1"


def _pulse_declaration_facts(root: Path) -> tuple[str | None, str | None]:
    """The ``[adapters]`` module and ``[otto]`` pin read straight from ``otto.toml``.

    The declaration may be the very thing that failed to load, so this is a
    tolerant best-effort read: anything unparseable yields ``None`` rather than
    raising and masking the original failure.
    """
    import tomllib
    try:
        data = tomllib.loads((Path(root) / "otto.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    if not isinstance(data, dict):
        return None, None
    adapters = data.get("adapters")
    adapter = adapters.get("module") if isinstance(adapters, dict) else None
    pin = data.get("otto")
    declared = None
    if isinstance(pin, dict) and pin.get("commit"):
        declared = str(pin["commit"])
        if pin.get("tag"):
            declared += f" ({pin['tag']})"
    return (str(adapter) if adapter else None), declared


def _pulse_load_remedy(cause: str, adapter: str | None, declared_pin: str | None) -> str:
    """One actionable next step for a failed workspace or adapter load."""
    text = cause.lower()
    if "no otto.toml" in text or "not an existing directory" in text:
        return ("point --root at a workspace containing otto.toml, or create one "
                "with `otto new` / `otto setup`")
    if "cannot load adapter" in text or "cannot import" in text or "no module named" in text:
        step = (f"migrate the workspace adapter ({adapter}) to the installed Otto API "
                if adapter else "migrate the workspace adapter to the installed Otto API ")
        step += f"(otto {__version__})"
        if declared_pin:
            step += f", or align the [otto] pin ({declared_pin}) with the installed package"
        return step
    return "fix the workspace declaration, then rerun `otto pulse`"


def _pulse_load_failure(args, exc: BaseException) -> int:
    """Emit the structured ``LOAD FAILED`` diagnostic for one failed pulse load."""
    root = Path(args.root)
    try:
        workspace = str(root.resolve())
    except OSError:
        workspace = str(root)
    adapter, declared_pin = _pulse_declaration_facts(root)
    cause = str(exc) or exc.__class__.__name__
    payload = {
        "schema_version": _PULSE_SCHEMA_VERSION,
        "verdict": "LOAD_FAILED",
        "workspace": workspace,
        "adapter": adapter,
        "declared_pin": declared_pin,
        "cause": cause,
        "remedy": _pulse_load_remedy(cause, adapter, declared_pin),
    }
    if args.json:
        emitter.out(json.dumps(payload, indent=2, sort_keys=True))
    else:
        emitter.err(f"LOAD FAILED · {workspace}")
        emitter.err(f"  adapter: {adapter or '-'}")
        emitter.err(f"  declared pin: {declared_pin or '-'}")
        emitter.err(f"  cause: {cause}")
        emitter.err(f"  remedy: {payload['remedy']}")
    return exits.FAILURE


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


def _remind(root, role, session=None):
    reminder = pin_instructions.reminder(root, role, session)
    if reminder:
        emitter.err(reminder)


def _pulse_command(args) -> int:
    """``otto pulse``: load the workspace, then render one report for one viewer.

    A workspace or adapter that will not load is a structured ``LOAD FAILED``
    diagnostic on the one channel, never a bare traceback or a silent success.
    Progress is one clean line on stderr, so a slow read stays observable without
    polluting the stdout document a ``--json`` consumer parses.
    """
    from .. import gh
    from ..pulse import render_pulse
    from ..pulse_render import render_interventions
    windows = tuple(args.window)
    viewer = args.for_role
    _remind(args.root, viewer, getattr(args, "actor_session", None))
    progress = (lambda line: emitter.err(f"pulse: {line}")) if not args.json else (lambda line: None)
    progress(f"loading {args.root}")
    try:
        workspace = load_workspace(args.root, validate_registrations=False)
    except (OSError, ValueError, RuntimeError) as exc:
        return _pulse_load_failure(args, exc)
    from ..pulse_review_cli import review_command, wants_reviews
    if wants_reviews(args):
        try:
            return review_command(args, workspace, read=_read_pulse, progress=progress,
                                  branch_checks=gh.branch_checks, emit=emitter.out)
        except (OSError, ValueError, RuntimeError) as exc:
            emitter.err(f"otto pulse: {exc}")
            return exits.USAGE
    if args.scope == "portfolio":
        return _portfolio_command(args, workspace, progress)
    progress(f"reading {args.scope or 'the workspace'} for {viewer} over {','.join(windows)}")
    from ..pulse_events import UnknownViewer
    try:
        report = _read_pulse(workspace, scope=args.scope, windows=windows, at=args.at,
                             viewer=viewer, progress=progress, branch_checks=gh.branch_checks)
    except UnknownViewer as exc:
        emitter.err(f"otto pulse: {exc}")
        return exits.USAGE
    if args.json:
        document = report.to_json(full=args.full) if hasattr(report, "to_json") \
            else json.dumps(report, indent=2, sort_keys=True)
        emitter.out(document)
        return exits.OK
    if args.interventions:
        emitter.out(render_interventions(report, full=args.full))
        return exits.OK
    # The reader resolved an alias to its role; render for that role, not the spelling.
    viewer = getattr(report, "viewer", viewer)
    emitter.out(render_pulse(report, **_supported(render_pulse, full=args.full, viewer=viewer)))
    return exits.OK


def _portfolio_command(args, hub, progress) -> int:
    """``otto pulse portfolio``: every workspace ``hub`` lists, read and combined."""
    from functools import partial
    from .. import gh
    from ..packs.delivery.dispatch_types import workspace_scope_graph
    from ..pulse_events import UnknownViewer
    from ..pulse_portfolio import NotAHub, portfolio_json, read_portfolio, render_portfolio
    from ..pulse_render import render_interventions
    if args.at:
        emitter.err("otto pulse portfolio: --at is not supported; the portfolio reads the present")
        return exits.USAGE
    try:
        portfolio = read_portfolio(
            hub, read_member=partial(_read_pulse, branch_checks=gh.branch_checks),
            load=partial(load_workspace, validate_registrations=False),
            records=lambda workspace: workspace_scope_graph(workspace)[1],
            read=partial(gh.read, operation="pulse"),
            dates=partial(gh.commit_dates, operation="branch-tips"),
            viewer=args.for_role, windows=args.window, progress=progress)
    except UnknownViewer as exc:
        emitter.err(f"otto pulse: {exc}")
        return exits.USAGE
    except NotAHub as exc:
        payload = {"schema_version": _PULSE_SCHEMA_VERSION, "verdict": "NOT_A_HUB",
                   "workspace": str(hub.root), "cause": str(exc),
                   "remedy": "run it with --root on a Hub workspace (`otto new --template hub`)"}
        if args.json:
            emitter.out(json.dumps(payload, indent=2, sort_keys=True))
        else:
            emitter.err(f"NOT A HUB \u00b7 {hub.root}")
            emitter.err(f"  cause: {exc}")
            emitter.err(f"  remedy: {payload['remedy']}")
        return exits.FAILURE
    if args.json:
        emitter.out(portfolio_json(portfolio.document, full=args.full))
    elif args.interventions:
        emitter.out(render_interventions(portfolio.document, full=args.full))
    else:
        emitter.out(render_portfolio(portfolio, full=args.full))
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
    # One composition per command, threaded to every reader it runs (PK-5b).
    # With no ``[[packs]]`` selected the composed layer list is exactly the
    # wheel-plus-workspace pair, so the output is byte-identical to the
    # two-root readers.
    composed = compose_workspace(workspace, package_root=PACKAGE_ROOT)
    if args.command == "transition":
        receipt = transitions.invoke(workspace, args.name, args.arguments,
                                     dry_run=args.dry_run, composed=composed)
        emitter.out(receipt.render(), end="")
        return int(not receipt.ok)
    if args.command == "list":
        return checks.list_registry(_workspace_registry(workspace, listing=True,
                                                        composed=composed))
    if args.command == "check":
        entries = _workspace_registry(workspace, composed=composed)
        context = checks.Context(workspace.root, args.base, args.event, args.body_file)
        return checks.run_registry(context, entries, ordered=True)
    if args.command == "views":
        provider = workspace._declared_provider
        # Evaluate once before writes. The opted-in generator relocates that
        # outcome snapshot across generated source regions before projections.
        findings = provider.findings() if provider is not None else []
        try:
            declared, errors = views.load_views(workspace, composed=composed)
            if errors:
                for message in checks._ordered(findings):
                    emitter.out(f"ERROR declared-tables: {message}")
                for message in errors:
                    emitter.err(message)
                return exits.FAILURE
            changed = views.sync(workspace.root, declared, workspace=workspace)
        except (OSError, ValueError):
            # A failed settlement invalidates serving the batch, but not
            # the diagnostics certified against its latest published source
            # transition. Do not retry validation or print obsolete locations.
            latest = provider.certified_findings() if provider is not None else None
            if latest is not None:
                findings = latest
            for message in checks._ordered(findings):
                emitter.out(f"ERROR declared-tables: {message}")
            raise
        if provider is not None:
            findings = provider.findings()
        for message in checks._ordered(findings):
            emitter.out(f"ERROR declared-tables: {message}")
        for target in changed:
            emitter.out(target)
        return int(bool(findings))
    if args.command == "skills":
        config = checks.skill_config(workspace)
        if args.subcommand == "check":
            errors = checks._skill_findings(workspace, composed=composed)
            for message in errors:
                emitter.out(message)
            return int(bool(errors))
        if args.subcommand == "build":
            actions = build_packages(workspace.root, config, composed=composed)
        else:
            actions = install_packages(workspace.root, config, args.destination,
                                       dry_run=args.dry_run, composed=composed)
        for action in actions:
            emitter.out(action)
        return exits.OK
    if args.command == "pipeline":
        output = (list_pipelines(workspace, composed=composed) if args.subcommand == "list"
                  else show_pipeline(workspace, args.pipeline, args.record, composed=composed))
        emitter.out(output, end="")
        return exits.OK
    raise AssertionError("unhandled command")


def _guidance(args, composed=None) -> int:
    from ..skills.documents import discover_documents, document_provenance, _lookup, qualified_source_target
    from ..skills.builder import _real_anchors
    from ..packs.guidance.workstreams import guidance_uses, render_guidance, selected_settings

    config = load_skill_config(args.root)
    inventory = discover_documents(args.root, config, composed=composed, include_replaced=True)
    if args.guidance_command == "list":
        records = [document_provenance(doc) for doc in inventory]
        if args.json:
            emitter.out(json.dumps(records, ensure_ascii=False, indent=2))
        else:
            for record in records:
                status = "effective" if record["effective"] else "replaced"
                emitter.out(f"{record['id']} [{status}; {record['kind']}] — {record['title']}")
                if record["replaces"]:
                    emitter.out(f"  Masks {record['replaces']} at SHA-256 {record['masked_sha256']}")
        return exits.OK
    # Follow the same qualified links emitted by roles and workstreams.
    from urllib.parse import unquote
    address, separator, fragment = args.identity.partition("#")
    identity, query, mode = address.partition("?")
    identity, fragment = unquote(identity), unquote(fragment)
    if query:
        if identity != "otto:settings" or mode != "effective" or not fragment:
            raise ValueError(f"unknown guidance link {args.identity!r}")
        setting = selected_settings(args.root).get(fragment)
        if setting is None:
            raise ValueError(f"unknown selected setting {fragment!r}")
        if args.json:
            emitter.out(json.dumps({"id": args.identity, **asdict(setting)}, indent=2))
        else:
            emitter.out(f"{fragment} — {setting.value} {setting.unit} from {setting.source}")
            emitter.out(f"Default {setting.default} {setting.unit} from {setting.default_source}")
            emitter.out(f"Guidance for {setting.consumer}. Actual schedules require a run binding.")
        return exits.OK
    if ":resource/" in identity and not any(doc.canonical_id == identity for doc in inventory):
        from hashlib import sha256
        target = qualified_source_target(inventory, identity, workspace=(
            f"workspace:{config.workspace_name}", args.root))
        allowed = target.suffix.lower() == ".md"
        if target.suffix == ".toml":
            # Only follow declaration backlinks, never arbitrary TOML files.
            uses = guidance_uses(args.root, config, inventory, composed=composed)
            allowed = any(use.source == identity for rows in uses.values() for use in rows)
        if not target.is_file() or not allowed:
            raise ValueError(f"guidance show needs a Markdown resource or linked declaration: {identity}")
        raw = target.read_bytes()
        source = raw.decode("utf-8")
        if separator and fragment not in _real_anchors(source):
            raise ValueError(f"missing heading in {args.identity}")
        origin, path = identity.split(":resource/", 1)
        record = {"id": identity, "origin": origin, "path": path, "kind": "resource",
                  "content_sha256": sha256(raw).hexdigest(), "source": source}
        if args.json:
            emitter.out(json.dumps(record, ensure_ascii=False, indent=2))
        else:
            emitter.out(f"{identity} — {path}")
            emitter.out(f"Source SHA-256: {record['content_sha256']}")
            emitter.out(source, end="" if source.endswith("\n") else "\n")
        return exits.OK
    doc = _lookup(inventory, identity)
    # Keep the authored source separate from generated navigation.
    original = doc.source_text
    body = render_guidance(doc, inventory, args.root, config, portable=True, composed=composed)
    if separator and fragment not in _real_anchors(body):
        raise ValueError(f"missing heading in {args.identity}")
    if args.json:
        emitter.out(json.dumps({**document_provenance(doc), "source": original,
                          "body": body}, ensure_ascii=False, indent=2))
    else:
        emitter.out(f"{doc.canonical_id} — {doc.source_path}")
        emitter.out(f"Source SHA-256: {doc.content_sha256}")
        emitter.out(original.split("\n---\n", 1)[0] + "\n---\n")
        emitter.out(body, end="" if body.endswith("\n") else "\n")
    return exits.OK


def _graph(args) -> int:
    """`otto graph resolve|capture`: read-only reads against the configured remotes."""
    from ..packs.delivery import release_graph

    return graph_handler.run(args, out=emitter.out, err=emitter.err,
                             release_graph=release_graph)


def _contract(args) -> int:
    """`otto contract verify`: prove a producer's exports against its consumers."""
    from ..packs.delivery import consumer_contract

    return contract_handler.run(args, out=emitter.out,
                                consumer_contract=consumer_contract)


def _docs_command(args) -> int:
    """`otto docs`: print, regenerate or verify the generated grammar tables."""
    from .. import declarations

    return docs_handler.run(args, out=emitter.out, err=emitter.err,
                            declarations=declarations)


def _broker_command(args) -> int:
    """`otto broker`: verify a server-side custody decision offline (C12-2)."""
    from ..packs.delivery import broker

    return broker_handler.run(args, out=emitter.out, err=emitter.err, broker=broker)


def _gh(args) -> int:
    """`otto gh`: read GitHub endpoints and check rollups through the adapter."""
    from .. import gh

    return gh_handler.run(args, out=emitter.out, gh=gh)


def _intervention_history(repo: str, issue: int, message, extra_types) -> list:
    """The records already on the board for this repeat's loop, for its write-time check.

    Every repeat was posted after its first attempt, so the board is read from
    that attempt to its newest comment, however long it is. A history that cannot
    be read refuses the post rather than passing as an empty one.
    """
    from datetime import datetime
    from .. import gh
    from ..packs.boards.comms import INTERVENTION_TYPE, intervention_history, parse_field_block
    from ..packs.boards.boards import BoardFormatError, parse_message

    origin = parse_field_block(message.body).get("origin", "").strip("`<>")
    if not origin:
        return []  # a first attempt has no history
    linked = re.fullmatch(
        r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)#issuecomment-(\d+)", origin)
    authenticate = configured_comment_check(extra_types=extra_types)
    comments = []
    try:
        since = ""
        if linked:
            original = gh.read(f"/repos/{linked[1]}/issues/comments/{linked[3]}")
            if authenticate is not None:
                authenticate(original, f"{linked[1]}#{linked[2]}")
            comments.append(original)
            since = f"since={original['created_at']}&"
        page = 1
        while True:
            rows = gh.read(f"/repos/{repo}/issues/{issue}/comments?{since}per_page=100&page={page}")
            if authenticate is not None:
                # Only this loop's receipts can change its lifecycle decision.
                for row in rows:
                    try:
                        candidate = parse_message(row.get("body") or "", extra_types=extra_types)
                    except BoardFormatError:
                        continue
                    fields = parse_field_block(candidate.body)
                    if (candidate.run == message.run and candidate.message_type == INTERVENTION_TYPE
                            and (row.get("html_url") == origin
                                 or fields.get("origin", "").strip("`<>") == origin)):
                        authenticate(row, f"{repo}#{issue}")
            comments.extend(rows)
            if len(rows) < 100:
                break
            page += 1
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"REFUSED: INTERVENTION repeat not checked, earlier attempts unread: {exc}") from exc
    return intervention_history(
        [(row.get("body") or "", row.get("html_url") or "",
          datetime.fromisoformat(row["created_at"]))
         for row in comments
         if row.get("author_association") in ("OWNER", "MEMBER", "COLLABORATOR")
         or row.get("performed_via_github_app")],
        run=message.run, origin=origin, extra_types=extra_types)


def _check_authored_body(workspace, message, target: str, *, gate_facts=(),
                         observe=None) -> tuple[str, ...]:
    """Refuse a malformed authored body **before** any write, and evaluate its gates.

    An ``INTERVENTION`` is refused when :func:`otto.packs.boards.checkin.lint_intervention`
    finds a problem. Four further checks, all on human-authored bodies only: a ``DEEP`` record must go to
    the workspace's one declared Deep Dive log, an authored ``REQUEST`` body's
    ``FLOW:`` lines must be well-formed, an authored check-in body must be
    structurally sound (:func:`otto.packs.boards.comms.lint_authored_checkin` — a malformed
    line, a ``blocked=N`` naming no N ``gate:``/``ask:`` evidence lines, or one
    slot claimed twice in one message), and the gate facts **already recorded**
    on the role's prior board record (BC-4a, ``gate_facts``) are evaluated at
    posting time through ``otto.packs.boards.comms``'s one shared predicate.

    The check-in rule is **routine-only**. A ``STATUS`` — the terminal check-in
    line — is refused before any write, while every other type, each interrupt
    type and a scheduled ``DEEP`` included, is **warned about on stderr and still
    posted**: the advisory lint can never hide an emergency and weakens no
    pre-existing mandatory check. None of the checks runs inside
    ``otto.packs.boards.boards.post_message``, so typed dispatch payloads that merely carry a
    ``FLOW`` value, a ``check-in`` word or reuse a type are never rewritten or
    refused.

    The gate evaluation is **not** a refusal and is **not** an authority over the
    write: it returns the honest verdict lines (``cleared`` / ``pending`` /
    ``unknown``) for the caller to report, derived from the recorded gate rather
    than from a refusal. A ``cleared`` gate makes the next action *due* without
    proving the downstream task complete, and an API failure, a missing page or
    insufficient permission is ``unknown`` — never ``cleared``.
    """
    from datetime import datetime, timezone
    from ..packs.boards import comms as comms_module

    log = workspace.config.deep_dive_log if workspace is not None else None
    comms_module.require_log_home(message.message_type, target, log)
    problems = comms_module.lint_authored_request(message.message_type, message.body)
    if problems:
        raise ValueError("REFUSED: malformed FLOW line — " + "; ".join(problems))
    problems = comms_module.lint_authored_checkin(message.body)
    if problems:
        if message.message_type == comms_module.ROUTINE_TYPE:
            raise ValueError("REFUSED: malformed check-in — " + "; ".join(problems))
        emitter.err(f"otto: check-in lint warning (advisory; {message.message_type} posted anyway) — "
              + "; ".join(problems))
    if message.message_type == comms_module.INTERVENTION_TYPE:
        repo, _, issue = target.rpartition("#")
        prior = _intervention_history(
            repo, int(issue), message,
            workspace.config.board_type_extensions if workspace else None)
        problems, warnings = comms_module.lint_authored_intervention(
            message, now=datetime.now(timezone.utc), prior=prior)
        if problems:
            raise ValueError("REFUSED: malformed INTERVENTION — " + "; ".join(problems))
        for warning in warnings:
            emitter.err(f"otto: intervention warning: {warning}")
    if not gate_facts:
        return ()
    return comms_module.gate_report(gate_facts, observe=observe)


def _board_post(args) -> int:
    from ..packs.boards import boards
    from ..packs.boards.boards import parse_message, post_message

    workspace = (load_workspace(args.root, validate_registrations=False)
                 if (args.root / "otto.toml").is_file() else None)
    extra_types = workspace.config.board_type_extensions if workspace else {}
    # HB-2d: read the named project's task rows at write time so a
    # GO/RESERVE/RELEASE task: naming no existing row is refused before posting.
    if workspace is not None:
        projects_dir = workspace.paths.get("kinds.project", args.root / "projects")
    elif (args.root / "dev" / "projects").is_dir():
        projects_dir = args.root / "dev" / "projects"
    else:
        projects_dir = args.root / "projects"
    if getattr(args, "project", None):
        tasks_file = projects_dir / args.project / "tasks.md"
        if not tasks_file.is_file():
            raise ValueError(f"unknown project {args.project!r}: no tasks.md at {tasks_file}")
        task_files = [tasks_file]
    else:
        task_files = sorted(projects_dir.glob("*/tasks.md")) if projects_dir.is_dir() else []
    raw = (sys.stdin.read() if args.message_file == Path("-")
           else args.message_file.read_text(encoding="utf-8"))
    message = parse_message(raw, extra_types=extra_types)
    _check_authored_body(workspace, message, f"{args.repo}#{args.issue}")
    # Opus 5.5 invariant 2: `--interrupt` promotes a non-interrupt type so it
    # wakes its recipient, but only with an explicit --reason (and within the
    # caller's rate cap). A refused promotion never posts, so it cannot wake.
    refusal = boards.interrupt_gate(message.message_type,
                                    interrupt=bool(getattr(args, "interrupt", False)),
                                    reason=getattr(args, "reason", None))
    if refusal:
        raise ValueError(refusal)
    if getattr(args, "interrupt", False):
        emitter.err(f"otto board post: --interrupt promoting {message.message_type} — "
              f"{args.reason}")
    effect = post_message(args.repo, args.issue, message, run=args.run,
                          actor=args.actor, actor_session=args.actor_session,
                          extra_types=extra_types, reconcile=args.reconcile,
                          logical_board=args.board,
                          task_row_ids=boards.collect_task_row_ids(task_files))
    effect.needed()
    created = effect.apply()
    result = effect.confirmed_result()
    if not result:
        raise ValueError("board operation has no verified provider result; reconcile before retry")
    if args.json:
        emitter.out(json.dumps(dict(result, created=created is not None), sort_keys=True))
    else:
        emitter.out(("created: " if created is not None else "confirmed: ") + result["url"])
    return exits.OK


def _board_ensure(args) -> int:
    """HB-11: bind one scope to its board, creating it at most once."""
    from ..packs.boards.provisioning import ensure_board

    result = ensure_board(args.scope, args.bindings, args.repo, args.title,
                          body=args.body, reconcile=args.reconcile)
    if args.json:
        emitter.out(json.dumps(result, sort_keys=True))
    else:
        emitter.out(("created: " if result["created"] else "bound: ") + result["url"])
    return exits.OK


def _board_repair_root(args) -> int:
    """Reconcile a conflicting local `board_routing` `root` row against the root issue body."""
    from ..packs.boards.boards import repair_board_root_run

    result = repair_board_root_run(args.repo, args.issue, run=args.run, poster=args.poster,
                                   dry_run=args.dry_run)
    if args.json:
        emitter.out(json.dumps(result, sort_keys=True))
    else:
        emitter.out(f"{result['status']}: {result['root']} run={result['declared_run']}")
    return exits.OK


def _board_reset_reserved(args) -> int:
    """Clear one orphaned pre-attempt `reserved` row in the shared board send store."""
    from ..packs.boards.boards import reset_board_reserved

    result = reset_board_reserved(
        args.operation_id,
        args.attempt_id,
        evidence=args.evidence,
        dry_run=args.dry_run,
    )
    if args.json:
        emitter.out(json.dumps(result, sort_keys=True))
    else:
        emitter.out(f"{result['status']}: {result['operation_id']} attempt={result['attempt_id']}")
    return exits.OK


def _permissions_command(args) -> int:
    """SP-1: read the workspace's ledger and resolve one ``(actor, action)`` pair.

    The ledger is read from the workspace's trusted source: an **unenrolled**
    workspace (whose declaration carries no ``permissions`` key) resolves the
    packaged nested-pyramid defaults, while an **enrolled** workspace whose
    declared ledger is missing, malformed or unreadable is refused.
    """
    from .. import permissions as permissions_module

    workspace = load_workspace(args.root, validate_registrations=False)
    declaration = ({"permissions": workspace.config.permissions}
                   if workspace.config.permissions else None)
    try:
        # SP-3.1: a host/broker-verified commit pin (``OTTO_TRUSTED_PERMISSIONS_COMMIT``)
        # binds the read to the exact commit the host attests.
        pinned = permissions_module.trusted_commit_pin()
        ledger, commit = permissions_module.load_workspace_permissions(
            workspace.root, declaration=declaration, trusted_commit=pinned)
    except permissions_module.PermissionError as exc:
        emitter.err(str(exc))
        return exits.USAGE

    if args.permissions_command == "show":
        if args.json:
            emitter.out(json.dumps(
                {"commit": commit, "default": ledger.default,
                 "rules": [permissions_module._rule_json(rule) for rule in ledger.rules]},
                sort_keys=True))
        else:
            emitter.out(f"default\t{ledger.default}\tcommit={commit or '-'}")
            for rule in ledger.rules:
                emitter.out(f"{rule.id}\t{rule.actor}\t{rule.action}\t"
                      f"{rule.decision}\t{rule.notify}\tline={rule.line}")
        return exits.OK

    if args.permissions_command == "flag":
        return _permissions_flag(workspace, ledger, args)
    if args.permissions_command == "digest":
        return _permissions_digest(workspace, args)
    if args.permissions_command in ("grant", "revoke", "tighten"):
        return _permissions_write(workspace, args)
    if getattr(args, "verify_fences", False):
        return _permissions_verify_fences(workspace, ledger, args)

    if not args.actor or not args.action:
        emitter.err("otto permissions check needs --actor and --action to resolve one pair, "
              "or --verify-fences to check the declared fences against the live sources")
        return exits.USAGE

    decision = ledger.resolve(args.actor, args.action, amount=args.amount)
    if args.json:
        emitter.out(json.dumps(permissions_module._decision_json(decision), sort_keys=True))
    else:
        emitter.out(decision.render())
    return exits.OK if decision.outcome != "NO-GO" else exits.FAILURE


def _permissions_write(workspace, args) -> int:
    """SP-3: one audited mutation, compared with the actor's authority at the base.

    The comparison is against the ledger read from the workspace's **trusted
    source** (the protected branch), never the working tree, so a session that
    writes its own checkout mints no authority; ``--write`` lands the reviewed
    change as an ordinary file edit for the normal review path. Refusals change
    nothing and exit 2.
    """
    from .. import permissions as permissions_module

    declared = ({"permissions": workspace.config.permissions}
                if workspace.config.permissions else None)
    path = permissions_module.declaration_source(declared) or permissions_module.DEFAULT_PERMISSIONS_PATH
    try:
        pinned = permissions_module.trusted_commit_pin()
    except permissions_module.PermissionError as exc:
        emitter.err(str(exc))
        return exits.USAGE
    try:
        source_text, commit = permissions_module.read_source_permissions(
            workspace.root, path=path, trusted_commit=pinned)
    except permissions_module.PermissionError as exc:
        if pinned is not None:
            # A pinned read that cannot be honoured is a refusal, never a
            # fallback: the host attested a commit this checkout cannot honour.
            emitter.err(str(exc))
            return exits.USAGE
        # An unenrolled workspace with no committed ledger yet: the proposal is
        # authored from the packaged defaults, still with no committed source to widen.
        source_text, commit = permissions_module.render_ledger(
            permissions_module.packaged_permissions()), ""
    try:
        expires = (permissions_module._timestamp(args.expires, "expires")
                   if getattr(args, "expires", None) else None)
        request = permissions_module.MutationRequest(
            kind=args.permissions_command, rule_id=args.rule,
            actor=getattr(args, "actor", None) or permissions_module.ANY,
            action=getattr(args, "action", None) or "*",
            # ``revoke`` declares neither flag (its subparser carries only
            # ``--rule`` and the shared mutation flags), so they are read
            # defensively rather than assumed present.
            decision=getattr(args, "decision", None),
            notify=getattr(args, "notify", None) or permissions_module.SILENT,
            expires=expires, ceiling=getattr(args, "ceiling", None),
            supersedes=getattr(args, "supersedes", None),
            revision=getattr(args, "revision", None), policy_revision=commit)
    except permissions_module.PermissionError as exc:
        emitter.err(str(exc))
        return exits.USAGE
    approval = None
    if args.approval_file:
        try:
            approval = permissions_module.Approval.from_dict(
                json.loads(Path(args.approval_file).read_text(encoding="utf-8")))
        except (OSError, ValueError, permissions_module.PermissionError) as exc:
            emitter.err(f"cannot read the approval record at {args.approval_file}: {exc}")
            return exits.USAGE
    store = permissions_module.ApprovalStore(
        args.store or (Path(workspace.root) / permissions_module.DEFAULT_APPROVAL_STORE))
    try:
        new_text, status = permissions_module.apply_mutation_text(
            source_text, request, by=args.by, approval=approval, approval_store=store)
    except permissions_module.PermissionError as exc:
        emitter.err(str(exc))
        return exits.USAGE
    written = bool(args.write and status == "applied")
    if written:
        target = Path(workspace.root) / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new_text, encoding="utf-8")
    if args.json:
        emitter.out(json.dumps({"status": status, "path": path, "commit": commit,
                          "written": written, "by": args.by}, sort_keys=True))
    else:
        emitter.out(f"{status}: {args.permissions_command} {args.rule} (by {args.by})"
              + (" -> " + path if written else " (dry run; pass --write to land it)"))
        if status == "applied" and not written:
            emitter.out(new_text, end="")
    return exits.OK


def _read_fence(path, name):
    """Read one live fence record; a missing record is unavailable, not empty."""
    from .. import permissions as permissions_module

    if not path:
        return permissions_module.LiveFence(name=name, available=False)
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return permissions_module.LiveFence(name=name, available=False)
    return permissions_module.LiveFence(
        name=str(data.get("name", name)),
        covered=frozenset(data.get("covered", ())),
        actions=frozenset(data.get("actions", ())),
        available=bool(data.get("available", True)))


def _permissions_verify_fences(workspace, ledger, args) -> int:
    """SP-3: compare the declared ledger against the live fences (``--verify-fences``).

    An over-claim is refused (exit 1); a workspace that tightens below the
    packaged defaults passes with its under-claims reported; a source that is
    unavailable, or a rule outside every source's declared coverage, is refused
    rather than guessed at.
    """
    from .. import permissions as permissions_module

    platform = _read_fence(args.platform_allowlist, "platform")
    broker = _read_fence(args.broker_allowlist, "broker")
    findings = permissions_module.verify_fences(ledger, platform=platform, broker=broker)
    blocked = any(finding.kind != "under_claim" for finding in findings)
    if args.json:
        emitter.out(json.dumps({"ok": not blocked,
                          "findings": [{"kind": f.kind, "rule": f.rule, "action": f.action,
                                        "detail": f.detail} for f in findings]},
                         sort_keys=True))
    elif findings:
        for finding in findings:
            emitter.out(finding.render())
    else:
        emitter.out("fences ok: the declared ledger claims nothing the live sources block")
    return exits.FAILURE if blocked else exits.OK


def _permissions_flag(workspace, ledger, args) -> int:
    """SP-2: write exactly one ``PASSIVE-FLAG`` for a ``go + daily_flag`` act.

    A ``go + silent`` act writes none, an escalation is the comms side's and a
    ``NO-GO`` act is refused - each with its own reason. The record is written
    **before** it is posted and deduplicated by its stable ``id`` on retry.
    """
    from .. import permissions as permissions_module

    flag = permissions_module.flag_for_act(
        ledger, actor=args.actor, action=args.action, undo=args.undo,
        ref=args.ref, amount=args.amount, id=args.flag_id)
    store = permissions_module.FlagStore(
        args.store or (Path(workspace.root) / permissions_module.DEFAULT_FLAG_STORE))
    status, recorded = store.record(flag)
    if status == "duplicate":
        emitter.out(f"{recorded.line()}\n(duplicate: flag {recorded.id} is already posted)")
        return exits.OK
    if status == "new":
        # The write-ahead record is durable before the post; a post that fails
        # leaves the record unposted, so a retry recovers it rather than losing it.
        store.mark_posted(recorded.id)
    if args.json:
        emitter.out(json.dumps({**recorded.to_dict(), "status": status}, sort_keys=True))
    else:
        emitter.out(recorded.line())
        if status == "recovered":
            emitter.out(f"(recovered: flag {recorded.id} was written but never posted)")
    return exits.OK


def _permissions_digest(workspace, args) -> int:
    """SP-2: roll the day's flags into **one** Owner Digest entry, deduplicated."""
    from datetime import datetime, timezone

    from .. import permissions as permissions_module

    day = args.day or datetime.now(timezone.utc).date().isoformat()
    store = permissions_module.FlagStore(
        args.store or (Path(workspace.root) / permissions_module.DEFAULT_FLAG_STORE))
    flags = permissions_module.flags_for_day(store.entries(), day=day)
    text = permissions_module.render_digest(flags, day=day)
    digest = permissions_module.digest_id(day, flags)
    digests = permissions_module.DigestStore(
        Path(workspace.root) / permissions_module.DEFAULT_DIGEST_STORE)
    fresh = digests.record_digest(digest, day=day) if flags else False
    if args.json:
        emitter.out(json.dumps({"day": day, "digest": digest, "flags": [flag.to_dict() for flag in flags],
                          "posted": fresh}, sort_keys=True))
    else:
        emitter.out(text, end="")
        if flags and not fresh:
            emitter.out(f"(duplicate: digest {digest} for {day} was already rolled up)")
    return exits.OK


def _comms_command(args) -> int:
    """CL-2: the sender's declared lines, and one validated send with its receipt."""
    from dataclasses import asdict

    from ..packs.boards import comms as comms_module
    from ..packs.boards.boards import BoardMessage, post_message
    from ..packs.boards.correspondence import binding_for_session

    if args.comms_command == "inbox":
        _remind(args.root, args.role, args.session)
    elif args.comms_command == "check-in":
        _remind(args.root, args.role, args.actor_session)
    workspace = load_workspace(args.root, validate_registrations=False)
    config = workspace.config.comms
    if args.comms_command == "lines":
        binding = binding_for_session(config, args.session) if args.session else None
        if binding is None and not args.role:
            raise ValueError("comms lines needs --role, or --session to resolve it")
        role = binding.role if binding is not None else args.role
        lines = tuple(config.lines.get(role) or ())
        if args.json:
            emitter.out(json.dumps({"role": role, "lines": [asdict(line) for line in lines]},
                             sort_keys=True))
        elif not lines:
            emitter.out(f"{role}: declares no lines")
        else:
            for line in lines:
                emitter.out(f"{line.name}\t{line.tier}\t{line.to}\t{line.purpose}\t{line.when}")
        return exits.OK

    if args.comms_command == "show":
        record = comms_module.readback(_comms_records(args), args.message_id)
        if args.json:
            emitter.out(json.dumps({"message_id": record.message_id, "found": record.found,
                              "line": record.line, "interrupt": record.interrupt},
                             sort_keys=True))
        elif record.found:
            emitter.out(f"{record.message_id}\tline={record.line or '-'}\t"
                  f"interrupt={record.interrupt}")
        else:
            emitter.out(f"{args.message_id}: no such message on {args.repo}#{args.issue}")
        return exits.OK if record.found else exits.FAILURE

    if args.comms_command in ("ack", "resolve"):
        return _comms_lifecycle(args, config)

    if args.comms_command == "inbox":
        return _comms_inbox(args, config)
    if args.comms_command == "dive-brief":
        return _comms_dive_brief(args, workspace)
    if args.comms_command == "dive-record":
        return _comms_dive_record(args, workspace, config)
    if args.comms_command == "check-in":
        from ..pulse_review_cli import checkin_sender
        with checkin_sender(args, workspace):
            return _comms_check_in(args, workspace, config)

    binding = binding_for_session(config, args.actor_session)
    if binding is None:
        raise ValueError(
            f"comms send: session {args.actor_session!r} resolves to no assignment")
    if binding.role != args.actor:
        raise ValueError(
            f"comms send: --actor {args.actor!r} does not match the session's role "
            f"{binding.role!r}")
    if args.for_ask and args.reply_to:
        raise ValueError("comms send: --for-ask and --reply-to are mutually exclusive")
    raw = (sys.stdin.read() if args.body_file == Path("-")
           else args.body_file.read_text(encoding="utf-8"))
    plan = comms_module.plan_send(
        args.line_name, kind=args.kind, body=raw, config=config, role=binding.role,
        binding=binding, scope=_comms_scope(config, binding), message_id=args.message_id)
    if args.for_ask:
        _check_for_ask(config, binding, plan, args)
    message = BoardMessage(
        run=args.run, message_id=plan.message_id, from_role=args.actor,
        to_role=plan.recipient, message_type=plan.kind, reply_to=args.reply_to,
        body=plan.body, from_session=args.actor_session, to_session=None)
    workspace = load_workspace(args.root, validate_registrations=False)
    extra_types = workspace.config.board_type_extensions
    _check_authored_body(workspace, message, f"{args.repo}#{args.issue}")
    # A write whose outcome is unknown (a crash after GitHub accepted, or a
    # cross-host replay) is reconciled against GitHub's own ``message_id``
    # marker before any retry: if the id is already on the board with an
    # identical body, the post is the one that landed and no second comment is
    # written. A record whose body differs under the same id is a conflict and
    # is refused rather than silently discarded.
    reconciliation = comms_module.reconcile_posted(
        _comms_records(args), plan.message_id, plan.body)
    if reconciliation.found:
        if not reconciliation.same:
            raise ValueError(
                f"comms send: {plan.message_id} is already on {args.repo}#{args.issue} "
                "with a different body; refusing to discard the new message — reissue "
                "it under a new --message-id or reconcile the existing comment")
        emitter.out(f"comms send: {plan.message_id} already on {args.repo}#{args.issue}; "
              "reconciled, not resent")
        return exits.OK
    effect = post_message(args.repo, args.issue, message, run=args.run, actor=args.actor,
                          actor_session=args.actor_session, extra_types=extra_types,
                          reconcile=True)
    effect.needed()
    created = effect.apply()
    result = effect.confirmed_result()
    if not result:
        raise ValueError("comms send has no verified provider result; reconcile before retry")
    posted_at = _comms_posted_at(args, plan.message_id)
    receipt = comms_module.render_receipt(
        "POSTED", url=result["url"], message_id=plan.message_id,
        reply_due_by=comms_module.reply_deadline(
            posted_at, getattr(plan.line, "reply_within", None)) if posted_at else None)
    if args.json:
        emitter.out(json.dumps({"receipt": receipt, "line": plan.line_name,
                          "interrupt": plan.interrupt, "created": created is not None,
                          "url": result["url"]}, sort_keys=True))
    else:
        emitter.out(receipt)
    return exits.OK


def _comms_lifecycle(args, config):
    """CL-3: move one addressed message's lifecycle row in the locked store.

    The board is the truth: the message is read by its stable id and the caller
    is authenticated against its own addressee (role and session).  The local
    ``hosts.json`` row is a disposable projection keyed by the message id and the
    binding generation."""
    from ..packs.boards.comms_inbox import acknowledge, resolve
    from ..packs.boards.correspondence import binding_for_session
    from ..hosts.base import BindingStore

    binding = binding_for_session(config, args.session)
    if binding is None:
        raise ValueError(f"comms {args.comms_command}: session {args.session!r} "
                         "resolves to no assignment")
    found = None
    for message, _created in _comms_records(args):
        if message.message_id == args.message_id:
            found = message
            break
    if found is None:
        raise ValueError(f"comms {args.comms_command}: no message "
                         f"{args.message_id!r} on {args.repo}#{args.issue}")
    if found.to_role not in (binding.role, "all"):
        raise ValueError(
            f"comms {args.comms_command}: {args.message_id!r} is addressed to "
            f"{found.to_role!r}, not {binding.role!r}")
    if found.to_session is not None and found.to_session != args.session:
        raise ValueError(
            f"comms {args.comms_command}: {args.message_id!r} is addressed to "
            f"session {found.to_session!r}, not {args.session!r}")
    generation = binding.generation or 0
    store = BindingStore(args.state_dir)
    if args.comms_command == "resolve":
        reply_to = getattr(args, "reply_to", None)
        answered = (found.message_type != "REQUEST"
                    or _answer_posted(args, reply_to, ask_id=found.message_id))
        row = resolve(store, message_id=args.message_id, generation=generation,
                      role=binding.role, session=args.session, note=args.note,
                      reply_to=reply_to, answered_request=answered)
    else:
        row = acknowledge(store, message_id=args.message_id, generation=generation,
                          role=binding.role, session=args.session)
    if args.json:
        emitter.out(json.dumps(row.to_dict(), sort_keys=True))
    else:
        emitter.out(f"{args.message_id}\t{row.state}"
              + (f"\t{row.note}" if row.note else ""))
    return exits.OK


def _comms_inbox(args, config):
    """CL-3: render the Turn-1 inbox for one assignment (read-only projection).

    The one live caller of :func:`otto.packs.boards.comms_inbox.inbox_view`, which itself
    calls :func:`otto.packs.boards.comms_inbox.project_inbox`: the board read is the truth,
    the ``hosts.json`` row only the ``acknowledged`` cache, resolved mail is
    dropped and the order is overdue-first, then oldest."""
    from ..packs.boards.comms_inbox import inbox_view
    from ..packs.boards.correspondence import binding_for_session
    from ..hosts.base import BindingStore

    binding = binding_for_session(config, args.session)
    if binding is None:
        raise ValueError(f"comms inbox: session {args.session!r} resolves to no assignment")
    block = inbox_view(_comms_records(args), BindingStore(args.state_dir),
                       role=args.role, session=args.session,
                       generation=binding.generation or 0,
                       board_url=f"{args.repo}#{args.issue}",
                       reply_windows=_line_reply_windows(config))
    if args.json:
        emitter.out(json.dumps({"role": args.role, "session": args.session,
                          "inbox": block}, sort_keys=True))
    else:
        emitter.out(block, end="")
    return exits.OK


def _line_reply_windows(config):
    """The declared ``reply_within`` window per line name, from the config.

    The one mapping ``project_inbox`` reads to give each ask its own deadline:
    ``{line_name: window}`` over every ``[[lines]]`` declaration that carries a
    ``reply_within``. A line without a window is simply absent, so its asks fall
    back to the generic stale window rather than inventing a deadline."""
    windows = {}
    for lines in (getattr(config, "lines", None) or {}).values():
        for line in lines:
            window = getattr(line, "reply_within", None)
            if window:
                windows.setdefault(line.name, window)
    return windows


def _comms_dive_brief(args, workspace) -> int:
    """Render one Deep Dive brief for its pass (CL-4).

    Pass 1 is blind: the configured Deep Dive log is **rejected** if it appears
    among the operational ``--board`` values *before* the renderer is called, so
    the exclusion is enforced at the caller and not merely withheld from the
    renderer. Pass 2 links the log."""
    from ..packs.boards.comms import canonical_issue_ref, render_dive_brief

    log = workspace.config.deep_dive_log
    if args.pass_no == 1:
        # Compare canonical issue references, not raw spellings: the configured
        # log's case-variant (``Banodoco/Otto#839``) and its full issue URL
        # (``https://github.com/banodoco/otto/issues/839``) both name the same
        # issue and are just as excluded from the blind pass.
        log_ref = canonical_issue_ref(log)
        offending = [board for board in args.board
                     if log_ref and canonical_issue_ref(board) == log_ref]
        if offending:
            raise ValueError(
                f"dive-brief --pass 1: the Deep Dive log {log!r} is a Pass 2 only link "
                "and may not be listed among the operational boards")
    text = render_dive_brief(pass_no=args.pass_no, scope=args.scope,
                             boards=args.board, window=args.window,
                             log=log if args.pass_no == 2 else None)
    if args.json:
        emitter.out(json.dumps({"pass": args.pass_no, "brief": text}, sort_keys=True))
    else:
        emitter.out(text)
    return exits.OK


def _comms_dive_record(args, workspace, config) -> int:
    """Post one ``DEEP`` record to the workspace Deep Dive log (CL-4).

    The log address comes from config alone -- there is no ``--repo``/``--issue``
    -- so a record can only be written to its one declared home. The write is
    reconciled against GitHub's ``message_id`` marker before any retry, so a
    crash after GitHub accepted the comment never posts a second record."""
    from ..packs.boards.boards import BoardMessage, post_message

    from ..packs.boards.comms import plan_dive_record, reconcile_posted

    log = workspace.config.deep_dive_log
    raw = (sys.stdin.read() if args.body_file == Path("-")
           else args.body_file.read_text(encoding="utf-8"))
    plan = plan_dive_record(raw, workspace=workspace.config.name or "workspace",
                            role=args.role, slot=args.slot, log=log)
    extra_types = workspace.config.board_type_extensions
    read_args = _RecordProbe(repo=plan.repo, issue=plan.issue, run=args.run,
                             root=args.root)
    message = BoardMessage(
        run=args.run, message_id=plan.message_id, from_role=args.actor,
        to_role=args.to, message_type="DEEP", reply_to=None, body=plan.body,
        from_session=args.actor_session, to_session=None)
    # The id is derived, so a retry reuses it; the *content* is compared, so a
    # changed DEEP record is refused rather than silently discarded under an
    # existing marker (an identical one replays idempotently).
    reconciliation = reconcile_posted(
        _comms_records(read_args), plan.message_id, plan.body)
    if reconciliation.found:
        if not reconciliation.same:
            raise ValueError(
                f"comms dive-record: {plan.message_id} is already on "
                f"{plan.repo}#{plan.issue} with a different body; refusing to discard "
                "the new record — reconcile the existing record before retrying")
        emitter.out(f"comms dive-record: {plan.message_id} already on "
              f"{plan.repo}#{plan.issue}; reconciled, not resent")
        return exits.OK
    effect = post_message(plan.repo, plan.issue, message, run=args.run, actor=args.actor,
                          actor_session=args.actor_session, extra_types=extra_types,
                          reconcile=True)
    effect.needed()
    created = effect.apply()
    result = effect.confirmed_result()
    if not result:
        raise ValueError("comms dive-record has no verified provider result; reconcile before retry")
    if args.json:
        emitter.out(json.dumps({"message_id": plan.message_id, "repo": plan.repo,
                          "issue": plan.issue, "url": result["url"],
                          "created": created is not None}, sort_keys=True))
    else:
        emitter.out(f"POSTED {result['url']} message_id={plan.message_id}")
    return exits.OK


class _RecordProbe:
    """The minimal argument surface :func:`_comms_records` reads."""

    __slots__ = ("repo", "issue", "run", "root")

    def __init__(self, *, repo, issue, run, root):
        self.repo, self.issue, self.run, self.root = repo, issue, run, root


def _gate_observer():
    """One reader of a recorded gate's authoritative state, or an honest ``unknown``.

    ``otto.gh.read`` fetches the prerequisite's own page at posting time (never a
    cache, a fixture or a guess); the page is normalized by
    :func:`otto.packs.boards.comms.gate_observation`. Any failure -- a missing page,
    insufficient permission or an API error -- is returned as an error
    observation, so the verdict is ``unknown`` and is **never** ``cleared``.
    """

    def observe(reference):
        from .. import gh
        from ..packs.boards.comms import gate_observation

        try:
            payload = gh.read(
                f"/repos/{reference.repository}/issues/{reference.number}")
        except Exception as exc:  # a failed read is unknown, never a cached answer
            return gate_observation(None, error=f"{type(exc).__name__}: {exc}")
        return gate_observation(payload)

    return observe


def _comms_check_in(args, workspace, config) -> int:
    """Post one role's check-in line (CL-4), printing it only on a settled outcome.

    The line prints at column one **only** after a confirmed post, a confirmed
    replay, or a deliberate silent decision. A failed post prints nothing and
    closes nothing, so a reader never mistakes a failed write for a closed slot.

    Suppression is **semantic** (BC-3): a pulse whose declared fields and
    ``did-ref:``/``gate:``/``ask:`` evidence add nothing is silent even when only
    its ``slot`` and its wording changed, and the receipt it prints still carries
    the **current** slot. A structurally invalid routine check-in (a count that is
    not a nonnegative integer, ``blocked=N`` with no N gate/ask evidence lines, one
    slot claimed twice) is refused by ``_check_authored_body`` before any write.

    The gate facts **already recorded** on the role's prior record (BC-4a) are
    evaluated at posting time through ``otto.packs.boards.comms``'s one shared predicate and
    reported beside the line, on both the posted and the silent path: a silent
    pulse never hides a cleared gate. A ``cleared`` gate makes the next action
    *due* without proving the downstream task complete.
    """
    from ..packs.boards.boards import BoardMessage, post_message

    from ..packs.boards.comms import gate_report, plan_checkin, reconcile_posted

    fields = {"state": args.state, "slot": args.slot, "did": args.did,
              "blocked": args.blocked, "ack": args.ack, "next": args.next_at}
    body = ""
    if args.body_file is not None:
        body = (sys.stdin.read() if args.body_file == Path("-")
                else args.body_file.read_text(encoding="utf-8"))
    # A failed read must never be read as an empty one: _comms_records raises on
    # a transport failure, so it is never passed here as an empty tuple.
    records = _comms_records(args)
    plan = plan_checkin(records, workspace=workspace.config.name or "workspace",
                        role=args.role, slot=args.slot, fields=fields, body=body)
    from ..pulse_review_cli import review_binding, writer

    # Failed passes cannot establish delivery and must leave staged work pending.
    binding = None if args.state == "failed" else review_binding(args, workspace, config)
    to_session = getattr(args, "to_session", None) or (
        args.actor_session if args.to in ("self", args.actor) else "all")

    def envelope(text):
        return BoardMessage(run=args.run, message_id=plan.message_id, from_role=args.actor,
                            to_role=args.to, message_type="STATUS", reply_to=None, body=text,
                            from_session=args.actor_session, to_session=to_session)

    def prepare(message, reconcile):
        effect = post_message(args.repo, args.issue, message, run=args.run, actor=args.actor,
                              actor_session=args.actor_session,
                              extra_types=workspace.config.board_type_extensions, reconcile=reconcile)
        effect.needed()
        return effect

    pending = None

    def preflight(text):
        # The ledger lock protects this exact batch through validation. Provider
        # construction and read errors leave no reservation. Only apply can send.
        nonlocal pending
        message = envelope(text)
        _check_authored_body(workspace, message, f"{args.repo}#{args.issue}")
        pending = prepare(message, False)

    if binding:
        _check_authored_body(workspace, envelope(plan.body), f"{args.repo}#{args.issue}")
        if (any(getattr(m, "message_id", None) == plan.message_id for m, _ in records)
                and not writer.frozen_slot(workspace.root, binding)):
            raise ValueError("comms check-in: slot already occupied; staged reviews remain pending")
    frozen = writer.freeze(workspace.root, binding, plan.body, force=plan.post,
                           preflight=preflight) if binding else None
    if frozen:
        from dataclasses import replace
        plan = replace(plan, post=True, body=frozen["body"],
                       line=frozen["body"].splitlines()[0])
    # Reconcile before suppression: a previously occupied slot is never silent.
    reconciliation = reconcile_posted(records, plan.message_id, plan.body)
    if reconciliation.found and not reconciliation.same and (plan.post or binding):
        raise ValueError(
            f"comms check-in: {plan.message_id} is already on {args.repo}#"
            f"{args.issue} with a different body; refusing to discard the new "
            "check-in — post it under a new slot or reconcile the existing record")
    # The reader is built only when a gate was recorded, so a check-in with no
    # gate facts never touches the provider.
    observe = _gate_observer() if plan.gate_facts else None

    def report(gate_lines):
        for line in gate_lines:
            emitter.out(line)

    if not plan.post and (not reconciliation.found or not binding):
        # A deliberate silent decision: the line still prints -- with the current
        # slot -- so silence closes the slot without a board write. Suppression is
        # semantic (BC-3), so a supplied body that declares no delta is not
        # written; say so rather than let an author believe it posted. The gate
        # verdict still prints: silence never hides a cleared gate.
        if binding:
            writer.settle_silent(workspace.root, binding)
        emitter.out(plan.line)
        report(gate_report(plan.gate_facts, observe=observe))
        if body.strip():
            emitter.err(f"otto comms check-in: {plan.reason}; the supplied body declares nothing "
                  "new and was not posted")
        return exits.OK
    message = envelope(plan.body)
    gate_lines = _check_authored_body(workspace, message, f"{args.repo}#{args.issue}",
                                      gate_facts=plan.gate_facts, observe=observe)
    # A record already carrying this deterministic id is reconciled by
    # *content*: an identical body is an idempotent replay (receipt, no post),
    # a different body is a conflict refused before any write, so a changed
    # check-in is never silently discarded and its new line is never printed
    # as if it had posted.
    if reconciliation.found and not frozen:
        emitter.out(f"comms check-in: {plan.message_id} already on {args.repo}#{args.issue}; "
              "reconciled, not resent")
        emitter.out(plan.line)
        report(gate_lines)
        return exits.OK
    effect = pending if pending is not None else prepare(message, reconciliation.found)
    created = effect.apply()
    result = effect.confirmed_result()
    if not result:
        raise ValueError("comms check-in has no verified provider result; reconcile before retry")
    if frozen:
        writer.settle(workspace.root, binding, result.get("url"))
    emitter.out(plan.line)
    report(gate_lines)
    if args.json:
        emitter.out(json.dumps({"message_id": plan.message_id, "url": result["url"],
                          "created": created is not None}, sort_keys=True))
    return exits.OK


def _answer_posted(args, reply_to, *, ask_id=None):
    """Whether ``reply_to`` names the posted comment that answers the ask ``ask_id``.

    The linked comment must both exist and carry a resolution type
    (:data:`otto.packs.boards.comms.RESOLUTION_MESSAGE_TYPES`: ``ANSWER``/``DECISION``/
    ``RULING``/``NACK``). Merely naming an id is not enough: an ``ACK``/``NOTE``/
    ``STATUS`` that quotes an ask's id acknowledges or reports -- it never
    answers the ask -- so admitting it here would let the very chatter the ask
    waits through close the ask and disable its silence escalation. ``ask_id``
    names the ``REQUEST`` being resolved: the linked comment must itself link
    that ask, so a resolution that answers an unrelated ask is never admitted as
    this one's answer. ``ask_id`` is ``None`` only for a caller with no ask in
    hand, which asks the weaker question -- whether ``reply_to`` names a posted
    resolution at all. This mirrors :func:`otto.packs.boards.comms.build_ask_index`, so
    ``comms resolve`` and ``--for-ask`` agree on exactly what "answered" means."""
    if not reply_to:
        return False
    from ..packs.boards.comms import RESOLUTION_MESSAGE_TYPES

    for message, _ in _comms_records(args):
        if message.message_id != reply_to:
            continue
        if getattr(message, "message_type", None) not in RESOLUTION_MESSAGE_TYPES:
            return False
        return ask_id is None or getattr(message, "reply_to", None) == ask_id
    return False


def _comms_scope(config, binding):
    """The relative roles/boards a declared ``to`` resolves through (CL-2 Part 1).

    An absolute name maps to itself and ``self`` to the binding's own role.
    Relationship terms (``parent``, ``peer:<name>``) are supplied by the
    relationship readers in Part 2, so a scope that names none refuses rather
    than guessing a recipient."""
    roles = {name: name for name in config.lines}
    roles["self"] = binding.role
    boards = {}
    for entry in config.bindings.values():
        if entry.board:
            boards.setdefault(entry.role, entry.board)
    return {"roles": roles, "boards": boards}


def _comms_records(args, *, receipt_policy=None):
    """Every parsed message on the board, with its native ``created_at`` (CL-2).

    A recipient-unfiltered read (``otto.packs.boards.boards.read_messages``) over the same
    transport the board write uses, so ``--for-ask`` and the ``reply due by``
    receipt both read the board's own authoritative timestamps, never a local
    clock."""
    from ..packs.boards.boards import default_board_reader, read_messages

    root = getattr(args, "root", None)
    workspace = (load_workspace(root, validate_registrations=False)
                 if root is not None and (root / "otto.toml").is_file() else None)
    extra_types = workspace.config.board_type_extensions if workspace else None
    return read_messages(default_board_reader(repository=args.repo, cwd=root),
                         repository=args.repo, root_issue=args.issue,
                         run=args.run, extra_types=extra_types, receipt_policy=receipt_policy)


def _comms_posted_at(args, message_id):
    """The just-posted comment's provider ``created_at``, read back by its id."""
    for message, created_at in _comms_records(args):
        if message.message_id == message_id:
            return created_at
    return None


def _ask_reply_within(config, role, line_name):
    """The ask's line ``reply_within`` window, or ``None`` when undeclared."""
    for line in config.lines.get(role) or ():
        if line.name == line_name:
            return getattr(line, "reply_within", None)
    return None


def _check_for_ask(config, binding, plan, args):
    """Validate a ``--for-ask`` silence escalation against the board's ask index.

    The named ask must exist on the board (a missing id refuses), sit on this
    escalation's own line/recipient/run (an unrelated ask refuses), be unanswered
    (an answered ask refuses), and its declared ``reply_within`` window must have
    elapsed (a send at the deadline is allowed; one instant before it refuses)."""
    from datetime import datetime, timezone

    from ..packs.boards import comms as comms_module

    index = comms_module.build_ask_index(_comms_records(args))
    ask = index.get(args.for_ask)
    if ask is None:
        raise ValueError(
            f"comms send: --for-ask {args.for_ask!r} is not on board "
            f"{args.repo}#{args.issue}")
    comms_module.check_silence_escalation(
        ask, now=datetime.now(timezone.utc), line=plan.line_name,
        recipient=plan.recipient, run=args.run,
        reply_within=_ask_reply_within(config, binding.role, ask.line))


def _board_command(args) -> int:
    """Read-only observations, or watch through an exact controller binding."""
    return board_watch.run(args, out=emitter.out)

def _host_command(args) -> int:
    """`otto host ...` (HB-3). Exit 0 accepted, 1 refused/unsupported, 3 unknown/blocked."""
    return host_control.run(args, out=emitter.out)

def _schedule_command(args) -> int:
    """`otto schedule ...`: durable OS-backed check-ins (exit 0 ok, 1 refused, 3 blocked)."""
    from ..hosts import linux_scheduler

    return schedule_handler.run(args, out=emitter.out, linux_scheduler=linux_scheduler)


def _declared_check_in(root: Path) -> str | None:
    """The workspace's declared ``[orchestration] check_in``, or ``None`` when absent.

    Read without discovery or adapter execution, exactly as ``otto settings`` does,
    and probed with ``lstat()`` so only a genuinely missing ``otto.toml`` returns
    ``None``. A broken or circular symlink, a directory, or any other unreadable
    declaration is raised for the caller to refuse rather than silently default.
    """
    try:
        (root / "otto.toml").lstat()
    except FileNotFoundError:
        return None
    from ..config import _read_validator

    return _read_validator(root).declaration()[0].orchestration.check_in


def _schedules_command(args) -> int:
    """`otto schedules`: print the brief-derived wake slot table, read-only (C9-2).

    Core names no path: the caller names the lane briefs and this verb projects
    their declared otto-schedule blocks into HB-3's slot-table shape. A lane is
    scheduled iff its brief reads a canonical ``State: running``; any unreadable
    or ambiguous brief yields an empty table rather than a guessed cadence. It
    installs nothing, wakes nothing, calls no model and executes no workspace
    adapter code: the declaration is resolved without discovery.
    """
    if args.briefs[:1] == ["export"]:
        return _schedules_export_command(args)
    if args.format is not None or args.out is not None:
        emitter.err("otto schedules: --format/--out are only valid with 'otto schedules "
              "export'")
        return exits.USAGE
    import glob

    from ..config import DEFAULT_CHECK_IN, _DURATION
    from ..runtime.schedules import derive_from_paths, empty_table

    if args.default_check_in is not None and not _DURATION.fullmatch(args.default_check_in):
        emitter.err("otto schedules: --default-check-in must be a duration such as '3h' or "
              f"'30m': {args.default_check_in!r}")
        return exits.USAGE

    candidates: list[Path] = []
    for pattern in args.briefs:
        matches = sorted(glob.glob(str(pattern), recursive=True))
        # A directory names no brief. A symlink is kept whether or not it resolves:
        # an unreadable brief must reach the derivation and fail closed, never be
        # silently dropped from the table (C9 invariant (a)).
        files = [Path(match) for match in matches if not Path(match).is_dir()]
        if files:
            candidates.extend(files)
        elif not matches:
            # A pattern that matches nothing is an unreadable brief, never "none".
            candidates.append(Path(pattern))
        # A pattern that matched only directories names no brief: contribute nothing.

    paths: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        try:
            key = path.resolve()
        except (OSError, RuntimeError):
            # A path that cannot be resolved (a symlink loop, an unreadable parent)
            # is an unreadable brief: keep it so the projection fails closed.
            paths.append(path)
            continue
        if key not in seen:  # one brief named by two patterns is still one brief
            seen.add(key)
            paths.append(path)

    default_check_in = args.default_check_in
    if default_check_in is None:
        try:
            declared = _declared_check_in(args.root)
        except (OSError, ValueError) as exc:
            # A declaration that exists but cannot be read or is invalid is a
            # refusal, never a silently invented cadence (C9 invariant (c)).
            emitter.err(f"otto schedules: the workspace declaration is invalid: {exc}")
            return exits.PENDING
        # No workspace declaration to read: the config default stands.
        default_check_in = DEFAULT_CHECK_IN if declared is None else declared

    table = (derive_from_paths(paths, default_check_in=default_check_in)
             if paths else empty_table())
    if args.json:
        emitter.out(json.dumps(table, indent=2, sort_keys=True))
    else:
        _render_derived_schedules(table, default_check_in)
    return exits.OK


def _schedules_export_command(args) -> int:
    """`otto schedules export --format relay`: the one generated projection (CL-4a).

    Writes the relay/wake projection from the workspace's declared
    ``[bindings.<assignment>]`` through the single writer
    :func:`otto.runtime.schedules.export_relay_projection` — never by calling
    ``_schedules_command`` read-only and never through a second producer. The
    result is validated against the pinned schema before it is written, so an
    export the pinned consumer could not read is refused here rather than
    discovered downstream.
    """
    from ..config import load_workspace
    from ..runtime.schedules import export_relay_projection, read_relay_projection

    if args.format != "relay":
        emitter.err("otto schedules export: --format relay is required")
        return exits.USAGE
    try:
        workspace = load_workspace(args.root, validate_registrations=False)
    except (OSError, ValueError) as exc:
        emitter.err(f"otto schedules export: the workspace declaration is invalid: {exc}")
        return exits.PENDING
    try:
        projection = read_relay_projection(
            export_relay_projection(workspace, bindings=workspace.config.comms.bindings))
    except (ValueError, TypeError) as exc:
        emitter.err(f"otto schedules export: {exc}")
        return exits.PENDING
    payload = json.dumps(projection, indent=2, sort_keys=True) + "\n"
    if args.out is not None:
        args.out.write_text(payload, encoding="utf-8")
        emitter.out(f"otto schedules export: wrote {len(projection['routes'])} route(s), "
              f"{len(projection['slots'])} slot(s) to {args.out}")
    else:
        emitter.out(payload, end="")
    return exits.OK


def _render_derived_schedules(table: dict, default_check_in: str) -> None:
    """One line per derived slot; the ``--json`` payload stays HB-3's contract."""
    slots = table["slots"]
    emitter.out(f"otto schedules: {len(slots)} slot(s) (default check-in {default_check_in})")
    if not slots:
        emitter.out("  no lane scheduled: no running otto-schedule brief, or an unreadable one")
        return
    for row in slots:
        minutes = ", ".join(f":{n:02d}" for n in row["due_minutes"])
        emitter.out(f"  {row['binding_id']} gen {row['generation']} "
              f"[{row['run']} / {row['role']} / session {row['session']}] "
              f"hourly at {minutes} {row['timezone']} — {row['source']}")


def _adherence_command(args) -> int:
    """`otto adherence`: read the per-tick adherence record against a named grid.

    The grid is the caller's: the lanes to expect and the trailing windows to
    check come from the flags, never from what the record happens to contain —
    so a window that wrote nothing is a gap, not an absent key. This verb reads
    the record only: it installs nothing, wakes nothing and calls no model.
    """
    from datetime import datetime, timedelta, timezone

    from ..adherence import SERVED, evaluate, read_ticks, window_key, window_start

    record = Path(args.record).expanduser() if args.record else Path("control/adherence.jsonl")
    window_seconds = args.window_seconds
    if window_seconds <= 0:
        emitter.err("otto adherence: --window-seconds must be positive")
        return exits.USAGE
    if args.windows <= 0:
        emitter.err("otto adherence: --windows must be positive")
        return exits.USAGE

    moment = datetime.now(timezone.utc)
    if args.now:
        try:
            moment = datetime.fromisoformat(str(args.now).replace("Z", "+00:00"))
        except ValueError as exc:
            emitter.err(f"otto adherence: --now is not a timestamp: {exc}")
            return exits.USAGE

    ticks, error = read_ticks(record)
    latest = window_start(moment, width_seconds=window_seconds)
    windows = [window_key(latest - timedelta(seconds=window_seconds * step))
               for step in reversed(range(args.windows))]
    lanes = args.lane or sorted({tick.lane for tick in ticks if tick.lane})

    report = evaluate(ticks, lanes=lanes, windows=windows,
                      window_seconds=window_seconds,
                      artifact_windows=int(args.artifact_windows), now=moment)
    if error:
        report["state"] = "UNKNOWN"
        report["counts"] = {"served": 0, "missed": 0, "unknown": len(lanes)}
        report["read_error"] = error
        for lane in report["lanes"]:
            lane.update(state="UNKNOWN", reasons=["unreadable"])
            for cell in lane["windows"]:
                cell.update(state="UNKNOWN", reason="unreadable")
    report["record"] = str(record)

    if args.json:
        emitter.out(json.dumps(report, indent=2, sort_keys=True))
        return exits.OK if report["state"] == SERVED else exits.FAILURE

    emitter.out(f"otto adherence: {report['state']} — {len(lanes)} lane(s), "
          f"{len(windows)} window(s) of {window_seconds}s (record: {record})")
    if error:
        emitter.out(f"  unreadable record: {error}")
    for lane in report["lanes"]:
        age = lane["artifact_age_windows"]
        age_text = "no artifact" if age is None else f"artifact age {age} window(s)"
        emitter.out(f"  {lane['lane']}: {lane['state']} — {age_text}")
        for cell in lane["windows"]:
            digest = (cell.get("prompt_sha256") or "")[:12]
            body = (f"model={cell.get('model_id') or '-'} sha256={digest or '-'} "
                    f"bytes={cell.get('prompt_bytes') if cell.get('prompt_bytes') is not None else '-'}")
            reason = f" ({cell['reason']})" if cell.get("reason") else ""
            peak = cell.get("max_concurrency")
            workers = f" workers={peak}" if peak is not None else ""
            emitter.out(f"    {cell['window']} {cell['state']} "
                  f"{cell.get('outcome') or '-'} {body}{workers}{reason}")
    return exits.OK if report["state"] == SERVED else exits.FAILURE


def _routing_command(args) -> int:
    """`otto routing ...`: inspect and steer the durable model allocation."""
    from ..runtime import allocation as allocation_runtime

    def emit(payload, code: int = 0) -> int:
        if not args.json and args.routing_command == "status":
            emitter.out(allocation_runtime.format_status_table(payload))
        else:
            emitter.out(json.dumps(payload, indent=2, sort_keys=True))
        return code

    command = args.routing_command
    if command == "status":
        from ..runtime import launch as launch_runtime

        return emit(allocation_runtime.status_report(
            routing_path=args.routing, allocation_path=args.allocation,
            workspace=args.workspace, state_path=_routing_state_path(args), target=args.target,
            project=args.project,
            supported_executors=launch_runtime.supported_local_executors()))
    if command == "override":
        return emit(allocation_runtime.set_override(
            args.route, args.target, duration=args.duration, until=args.until,
            reason=args.reason, scope=_routing_scope(args), project=args.project,
            state_path=_routing_state_path(args)))
    if command == "prefer":
        return emit(allocation_runtime.set_window(
            args.window, _routing_bindings(args.bindings), until=args.until,
            reason=args.reason, scope=_routing_scope(args), state_path=_routing_state_path(args)))
    if command == "pause":
        return emit(allocation_runtime.pause_billing(
            args.billing, duration=args.duration, until=args.until,
            reason=args.reason, state_path=_routing_state_path(args)))
    if command == "resume":
        resumed = allocation_runtime.resume_billing(args.billing, state_path=_routing_state_path(args))
        return emit({"action": "resume", "billing": args.billing, "resumed": resumed})
    if command == "clear":
        kind, project = args.kind, args.project
        if kind == "project-override":
            kind = "override"
            if not project:
                emitter.err("error: clear project-override needs --project <slug>")
                return exits.USAGE
        cleared = allocation_runtime.clear_state(kind, args.key, scope=_routing_scope(args),
                                                 project=project, state_path=_routing_state_path(args))
        return emit({"action": "clear", "kind": args.kind, "key": args.key,
                     "project": project, "cleared": cleared}, 0 if cleared else 1)
    if command == "record-outcome":
        extra = {}
        if args.duration:
            extra["cooldown_hours"] = allocation_runtime.parse_duration(
                args.duration).total_seconds() / 3600.0
        return emit(allocation_runtime.record_outcome(
            {"billing": args.billing, "requested_model": args.requested or ""},
            quota_exhausted=args.quota_exhausted, observed_model=args.observed,
            state_path=_routing_state_path(args), reason=args.reason, **extra))
    if command == "switch":
        return emit(_routing_switch(args))
    raise ValueError(f"unknown routing command: {command}")


def _routing_target_model(routing_runtime, args) -> str:
    """The concrete model ``--to`` names: an alias/route resolved, else the id.

    The route name an override records stays ``--to`` verbatim (the resolver
    looks it up), but the provider comparison for a pre-switch compaction must
    see the concrete id, so ``sonnet`` is compared as ``aws/...sonnet-5-5``.
    """
    name = str(args.to).strip()
    if not name:
        return name
    table = routing_runtime.optional_routing(path=args.routing, workspace=args.workspace)
    if table:
        if name in table["aliases"]:
            return table["aliases"][name]
        binding = table["routes"].get(name)
        if binding:
            return binding["model"]
    return name


def _routing_switch(args) -> dict:
    """`otto routing switch`: compact the session first, then pin the route.

    A model switch on a *resumed* session replays its transcript through the new
    provider; across providers that can be rejected outright. When ``--session``
    names a JSONL whose recorded model differs from ``--to``, the session is
    compacted on its **previous** model before the pin is written, so the target
    never replays another provider's reasoning signatures.

    The pin is written through the same override writer as `otto routing
    override` — one durable state format, no second one. The route to pin is
    ``--route`` (``--project`` narrows it); ``--lane``/``--owner`` are recorded
    for provenance. ``--dry-run`` reports the plan and writes nothing.
    """
    from ..runtime import routing as routing_runtime

    reason = args.reason or ""
    scoped = [f"{key}={value}" for key, value in
              (("lane", args.lane), ("owner", args.owner)) if value]
    if scoped:
        reason = (reason + " " + " ".join(scoped)).strip()

    previous = routing_runtime.last_session_model(args.session) if args.session else None
    target = _routing_target_model(routing_runtime, args)
    cross_provider = bool(previous) and not routing_runtime.same_provider(previous, target)

    if args.dry_run:
        # A dry run decides nothing: report what the switch would do and stop.
        return {
            "action": "switch",
            "dry_run": True,
            "would_pin": True,
            "route": args.route,
            "to": args.to,
            "target_model": target,
            "project": args.project,
            "session": str(args.session) if args.session else None,
            "previous_model": previous,
            "cross_provider": cross_provider,
            "would_compact": bool(args.session and args.compact
                                  and previous is not None and previous != args.to),
        }

    from ..runtime import allocation as allocation_runtime

    switch = None
    if args.session and args.compact:
        switch = routing_runtime.compact_session_before_switch(
            args.session, previous, target)

    return {
        "action": "switch",
        "route": args.route,
        "to": args.to,
        "target_model": target,
        "project": args.project,
        "session": str(args.session) if args.session else None,
        "previous_model": previous,
        "compacted": bool(switch and switch.get("compacted")),
        "cross_provider": bool(cross_provider or (switch and switch.get("cross_provider"))),
        "compaction": switch,
        "pinned": allocation_runtime.set_override(
            args.route, args.to, until=args.expires, reason=reason,
            scope=_routing_scope(args), project=args.project,
            state_path=_routing_state_path(args)),
    }


def _launch_permission_resolver(root, role):
    """SP-2: the comms resolver a launch's Turn-1 permission block joins through.

    The ledger (``otto.permissions``) stores no addressee, so the block resolves
    its escalation through the comms side's own resolver. It is supplied here as
    a callable because both the ledger and the launcher sit below the comms
    stratum, so the join stays one-directional. ``None`` for a directory that
    declares no workspace at all.
    """
    from ..config import load_workspace
    from ..packs.boards.correspondence import resolve_declared_line

    if not (Path(root) / "otto.toml").is_file():
        return None
    config = load_workspace(root, validate_registrations=False).config.comms
    return lambda name: resolve_declared_line(name, config=config, role=role)


def _launch_command(args) -> int:
    """`otto launch`: render the brief, mint the appointment, deliver it (exit 0 ok, 1 refused)."""
    from ..runtime import launch as launch_runtime

    workspace_root = args.workspace if args.workspace is not None else args.root
    try:
        resolver = _launch_permission_resolver(workspace_root, args.role)
    except (OSError, ValueError) as exc:
        emitter.err(f"launch refused: standing-permission ledger: {exc}")
        return exits.FAILURE
    payload = launch_runtime.launch_role(
        role=args.role, target=args.target,
        workspace=args.workspace if args.workspace is not None else args.root,
        permission_resolver=resolver,
        workspace_name=args.workspace_name, backend=args.backend,
        fallback=args.fallback, profile_path=args.profile, state_dir=args.state_dir,
        release=args.release, lane=args.lane, projects=args.project,
        project_modes=args.project_mode, lane_mode=args.lane_mode,
        dispatcher_command=args.dispatcher_command, assignment=args.assignment,
        cadence=args.cadence, claimant=args.claimant,
        ttl_seconds=args.ttl_seconds or launch_runtime.DEFAULT_TTL_SECONDS,
        route=args.route, model=args.model, board=args.board, lead_board=args.lead_board,
        repo=args.repo, test_cmd=args.test_cmd, focus=args.focus,
        owner_holds=args.owner_hold, role_guidance=args.role_guidance,
        reference_docs=tuple(args.reference_doc) if args.reference_doc else None,
        size=args.size, host=args.host, run_id=args.run_id, dry_run=args.dry_run,
        # A `--json` run keeps stdout parseable: the manual brief goes to stderr.
        stream=sys.stderr if args.json else None)

    if args.json:
        emitter.out(json.dumps(payload, indent=2, sort_keys=True))
        return exits.OK if payload["ok"] else exits.FAILURE
    if not payload["ok"]:
        emitter.err(f"launch refused: {', '.join(payload['reasons']) or 'unknown reason'}")
        return exits.FAILURE
    # The launcher renders its own one-screen result, so the human line and the
    # `--json` payload cannot disagree. A `printed` backend already wrote the
    # whole copy-paste block to stdout ahead of this summary.
    emitter.out(payload["summary"], end="")
    return exits.OK


def _claim_command(args) -> int:
    """`otto claim`: redeem one appointment into custody (exit 0 redeemed, 1 refused)."""
    from ..runtime import launch as launch_runtime

    payload = launch_runtime.claim_role(
        appointment_id=args.appointment,
        claimant=args.claimant or launch_runtime.default_claimant(),
        state_dir=args.state_dir, receipt_path=args.receipt_file)

    if args.json:
        emitter.out(json.dumps(payload, indent=2, sort_keys=True))
        return exits.OK if payload["ok"] else exits.FAILURE
    if not payload["ok"]:
        emitter.err(f"claim refused ({payload['reason']}): {payload['detail']}")
        return exits.FAILURE
    emitter.out(payload["summary"], end="")
    if payload.get("receipt_path"):
        emitter.out(f"receipt written: {payload['receipt_path']}")
    emitter.out(payload["receipt_markdown"], end="")
    return exits.OK


@with_board_receipts
def main(argv: list[str] | None = None) -> int:
    """Dispatch an Otto command and return its exit status."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.version:
        emitter.out(f"otto {__version__}")
        return exits.OK
    if args.command is None:
        exits.refuse("a command is required", parser=parser)
    if args.command == "check" and bool(args.base) != bool(args.event or args.body_file):
        exits.refuse("--base and one of --event or --body-file must be supplied together", parser=parser)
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
                                  template=args.template,
                                  preview_only=args.preview, preview_id=args.apply,
                                  repo_root=args.repo_root, pin_commit=args.pin_commit,
                                  pin_tag=args.pin_tag, ci=args.ci)
        if args.command == "setup":
            return _setup_command(args)
        if args.command == "pin-instructions":
            return _pin_instructions_command(args)
        if args.command == "settings":
            from ..config import _read_validator
            config, _, _ = _read_validator(args.root).declaration()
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
            return agent_tests.run(args.root, args,
                                   composed=compose_workspace(
                                       load_workspace(args.root, validate_registrations=False),
                                       package_root=PACKAGE_ROOT))
        if args.command == "calibrate":
            from ..calibration import cli as calibration_cli
            return calibration_cli.run(args)
        if args.command == "guidance":
            return _guidance(args, compose_workspace(
                load_workspace(args.root, validate_registrations=False),
                package_root=PACKAGE_ROOT))
        if args.command == "workstreams":
            workspace = load_workspace(args.root, validate_registrations=False)
            result = search_workstreams(args.root, workspace.skill_config,
                                        role=args.role, query=args.search,
                                        all_roles=args.all_roles, shared_only=args.shared,
                                        include_shared=not args.no_shared,
                                        composed=compose_workspace(workspace,
                                                                   package_root=PACKAGE_ROOT))
            emitter.out(render_workstreams(result, args.format), end="")
            return exits.OK
        if args.command == "ci":
            from .. import project_ci
            return project_ci.run(args.root, args)
        if args.command == "impact":
            from ..impact import run
            return run(args.root, args, registry_factory=_workspace_registry)
        if args.command == "packs":
            from .. import config as workspace_config
            from ..pack_cli import run as packs_run
            # The P2 commit boundary is the engine module ``transitions`` (the
            # layer ``application`` only re-exports); ``otto/cli.py`` already
            # imports it, so injecting it here keeps ``otto.pack_cli`` — and
            # ``otto.application`` — out of the frozen core-path SCC.
            return packs_run(args.root, args, workspace_config, commit_boundary=transitions)
        if args.command == "tool":
            from .. import config as workspace_config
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
            from ..runs import run_command
            workspace = load_workspace(args.root, validate_registrations=False)
            return run_command(workspace, args,
                               composed=compose_workspace(workspace, package_root=PACKAGE_ROOT))
        if args.command == "board":
            if args.board_command == "sender":
                from ..pulse_review_cli import sender_command
                return sender_command(args, load_workspace(args.root), emitter.out)
            if args.board_command == "post":
                from ..bootstrap.board_watch import post_as
                with post_as(args.actor, args.actor_session):
                    return _board_post(args)
            if args.board_command == "ensure":
                return _board_ensure(args)
            if args.board_command == "repair-root":
                return _board_repair_root(args)
            if args.board_command == "reset-reserved":
                return _board_reset_reserved(args)
            if args.board_command == "health":
                from ..packs.boards.health import run_health_command
                return run_health_command(args)
            if args.board_command == "outstanding":
                from ..packs.boards.correspondence import run_outstanding_command
                return run_outstanding_command(args)
            return _board_command(args)
        if args.command == "comms":
            return _comms_command(args)
        if args.command == "permissions":
            return _permissions_command(args)
        if args.command == "launch":
            return _launch_command(args)
        if args.command == "claim":
            return _claim_command(args)
        if args.command == "routing":
            return _routing_command(args)
        if args.command == "usage":
            from ..usage import run_usage_command
            return run_usage_command(args)
        if args.command == "pulse":
            return _pulse_command(args)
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
            from ..wake import run_wake_command
            if not args.exit:
                _remind(args.root, args.role, args.session)
            return run_wake_command(args)
        if args.command == "lanes":
            from ..runtime.lanes import run_lanes_command
            return run_lanes_command(args)
        if args.command == "accounting":
            from ..runtime.lanes import run_accounting_command
            return run_accounting_command(args)
        if args.command == "schedules":
            return _schedules_command(args)
        if args.command == "adherence":
            return _adherence_command(args)
        if args.command == "host-profile":
            from ..host_profile import run_host_profile_command
            return run_host_profile_command(args)
        if args.command == "host":
            return _host_command(args)
        if args.command == "schedule":
            return _schedule_command(args)
        if args.command == "session":
            from ..hosts.session_index import run_session_command
            return run_session_command(args)
        if args.command == "chat":
            return _chat_command(args)
        workspace = load_workspace(args.root, validate_registrations=False)
        return _dispatch(args, workspace)
    except exits.DEFECTS as exc:
        # An Otto defect (a broken invariant or a programming error), never a
        # refusal of this invocation: say so, and keep the traceback.
        emitter.err(f"otto: internal failure ({type(exc).__name__}): {exc}")
        traceback.print_exc()
        return exits.FAILURE
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        # A refusal of this invocation: bad input, or an environment that
        # cannot serve it. The message tells the caller what to change.
        emitter.err(str(exc))
        return exits.FAILURE


def console() -> None:
    """Run ``main`` and exit with its status — the one door both spellings use.

    The console script (``otto = otto.cli:console``, ``pyproject.toml``) and
    ``python -m otto.cli`` (which runs ``otto/cli/__main__.py``) both call this,
    so every door reaches the one helper, ``otto.exits.run``.
    """
    exits.run(main)


if __name__ == "__main__":
    console()
