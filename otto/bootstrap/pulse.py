"""``otto pulse``: one report for one viewer, and the reader it is bound to.

P3-R1.2b moved the pulse reader, its board codec and both commands out of
``otto.cli``.  A workspace or adapter that will not load is a structured
``LOAD FAILED`` diagnostic on the one channel, never a bare traceback; progress
is one clean line on stderr.  The CLI parses argv, calls :func:`run` and renders
nothing of its own.
"""
from __future__ import annotations

import inspect
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .. import exits
from ..config import load_workspace
from . import __version__
from .command_tree import DEFAULT_PULSE_VIEWER
from .pin_instructions import remind


#: The version of the ``otto pulse`` diagnostic document. ``LOAD FAILED`` shares
#: the channel and the versioning convention of every other structured Otto
#: report, so a consumer reads one field to know the shape it is parsing.
_PULSE_SCHEMA_VERSION = "pulse/1"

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


def board_codec(workspace, *, findings=None, review_reader=None):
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
    from .board_receipts import configured_comment_check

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


def read_pulse(workspace, *, scope=None, window="24h", at=None, read=None, dates=None,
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
        board_codec=board_codec(workspace, findings=findings, review_reader=review_reader))
    if "windows" in inspect.signature(read_pulse).parameters:
        report = read_pulse(workspace, scope=scope, windows=spans,
                            viewer=viewer or DEFAULT_PULSE_VIEWER, end=end, **ports)
    else:
        current = Window.ending_at(end, duration(spans[0]))
        report = read_pulse(workspace, scope=scope, current=current, **ports)
    _report_malformed_findings(findings, progress,
                               all_findings=os.environ.get("OTTO_PULSE_ALL_FINDINGS") == "1")
    return report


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


def run(args, *, read=None, read_dispatch=None) -> int:
    """``otto pulse``: load the workspace, then render one report for one viewer.

    A workspace or adapter that will not load is a structured ``LOAD FAILED``
    diagnostic on the one channel, never a bare traceback or a silent success.
    Progress is one clean line on stderr, so a slow read stays observable without
    polluting the stdout document a ``--json`` consumer parses.

    ``read`` is the reader the ``cli`` stratum binds to its own ``_read_pulse``
    (the seam tests and callers point at); ``None`` uses this module's reader.
    ``read_dispatch`` is the host's dispatch review provider, called as ``reader(workspace,
    run=, assignment=, cutoff=)``; ``None`` means the host has none, and a duty read from
    the document alone carries no authority.
    """
    from .. import gh
    from ..pulse import render_pulse
    from ..pulse_render import render_interventions
    windows = tuple(args.window)
    viewer = args.for_role
    remind(args.root, viewer, getattr(args, "actor_session", None), err=emitter.err)
    progress = (lambda line: emitter.err(f"pulse: {line}")) if not args.json else (lambda line: None)
    progress(f"loading {args.root}")
    from ..pulse_review_cli import review_command, wants_reviews
    reviewing = wants_reviews(args)
    try:
        # Only the plain read tolerates a stale organisation pin: the review path delivers and responds.
        workspace = load_workspace(args.root, validate_registrations=False,
                                   allow_catalogue_skew=not reviewing)
    except (OSError, ValueError, RuntimeError) as exc:
        return _pulse_load_failure(args, exc)
    if reviewing:
        try:
            return review_command(args, workspace, read=read or read_pulse, progress=progress,
                                  branch_checks=gh.branch_checks, emit=emitter.out,
                                  read_dispatch=read_dispatch)
        except (OSError, ValueError, RuntimeError) as exc:
            emitter.err(f"otto pulse: {exc}")
            return exits.USAGE
    if args.scope == "portfolio":
        return _portfolio_command(args, workspace, progress, read)
    progress(f"reading {args.scope or 'the workspace'} for {viewer} over {','.join(windows)}")
    from ..pulse_events import UnknownViewer
    try:
        report = read_pulse(workspace, scope=args.scope, windows=windows, at=args.at,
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


def _portfolio_command(args, hub, progress, read=None) -> int:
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
            hub, read_member=partial(read or read_pulse, branch_checks=gh.branch_checks),
            load=partial(load_workspace, validate_registrations=False, allow_catalogue_skew=True),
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


# --------------------------------------------------------------------------- #
# the cli stratum's one output surface (injected; this module never imports it)
# --------------------------------------------------------------------------- #
#: ``otto.cli.emitter`` — the one home for the CLI's stdout/stderr writes (P3-2).
#: §2 lets ``bootstrap`` import ``core``/``workspace``/``engine``/``adapters`` and
#: the packs, but nothing may import ``cli/``, so the port arrives by
#: registration: ``otto.cli`` calls :func:`wire` as it imports this module.
emitter = None


def wire(output) -> None:
    """Declare the ``cli`` stratum's one output surface for these use cases."""
    global emitter
    emitter = output
