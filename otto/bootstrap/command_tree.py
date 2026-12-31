"""The ``otto`` argparse tree: every noun's flags, built once.

The tree is the command-line *contract*, separate from the handlers that serve
it. It lives here, below :mod:`otto.cli`, so a library that must read the live
tree (the executable-prose floor in :mod:`otto.checks` proves every ``otto ...``
code span in the shipped guidance against it) does not have to import the CLI
facade. :mod:`otto.cli` builds it with ``_parser`` and dispatches the parsed
arguments to the nouns' use cases.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ..config import load_workspace
from . import providers
from ..pack_cli import compose_workspace
from ..templates import ORGANISATION_CATALOGUE, PACKAGE_ROOT


def _add_mutation_flags(parser) -> None:
    """The flags every audited ``permissions`` mutation shares (SP-3)."""
    parser.add_argument("--by", required=True,
                        help="the effective role making the change (worker|orchestrator|lead|chairman|owner)")
    parser.add_argument("--approval-file", type=Path,
                        help="an independently authenticated owner approval record (JSON; S1)")
    parser.add_argument("--store", type=Path,
                        help="the single-use approval store (default .otto/approvals.jsonl)")
    parser.add_argument("--write", action="store_true",
                        help="write the new ledger (default: print the proposal only)")
    parser.add_argument("--json", action="store_true")


#: The first-party pack each top-level verb comes from. A verb absent here is
#: Core and every workspace sees it; a verb listed here appears in ``otto
#: --help`` only when its pack is in the workspace's own PK-S selection. The
#: ``boards`` pack brings the board verbs, the ``delivery`` pack (whose
#: ``dispatch_*`` family the runtime verbs serve) brings the runtime ones — so a
#: marketing workspace, which selects neither, lists neither.
_PACK_VERBS: dict[str, tuple[str, ...]] = {
    "boards": ("board", "comms"),
    "delivery": ("run", "host", "schedule", "wake-role", "lanes", "schedules",
                 "adherence", "host-profile", "launch", "claim", "appointments", "routing",
                 "session",
                 "chat", "transition", "transitions", "pulse", "task", "task-events",
                 "accounting", "usage"),
}

#: The curated ``Commands:`` line ``otto --help`` closes with (P3-2). It is a
#: subset of the top-level verbs, kept in declaration order and filtered to the
#: workspace's selection so the epilog moves with the body rather than naming
#: verbs the workspace did not select.
_COMMAND_LIST: tuple[str, ...] = (
    "plan", "today", "work", "new", "settings", "pin-instructions", "upgrade", "list", "check",
    "views generate", "skills build", "skills check", "skills install",
    "pipeline list", "pipeline show", "guidance list", "guidance show",
    "workstreams", "broker schema", "broker verify", "wake-role", "lanes",
    "schedules", "adherence", "host-profile", "agent-test", "calibrate",
    "transition", "launch", "claim", "routing", "gh read", "gh checks",
    "graph resolve", "graph capture", "packs check",
)


def _owner(verb: str) -> str | None:
    """The first-party pack that brings ``verb``; ``None`` for a Core verb."""
    for pack, verbs in _PACK_VERBS.items():
        if verb in verbs:
            return pack
    return None


def _selected_command_list(available: frozenset[str] | None) -> str:
    """The ``Commands:`` epilog for ``available`` packs (``None`` = unfiltered)."""
    kept = [entry for entry in _COMMAND_LIST
            if available is None or (owner := _owner(entry.split()[0])) is None
            or owner in available]
    return "Commands: " + ", ".join(kept) + "."


def _subparsers_action(parser: argparse.ArgumentParser):
    """The top-level subcommand action of ``parser``, or ``None``."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def _pre_scanned_root(args) -> Path | None:
    """The ``--root`` value in ``args`` before argparse processes ``--help``.

    ``--help`` fires the moment argparse reaches it, so the root the help
    renders for must be read ahead of parsing — from the *typed* argument, not
    the parser default. Returns ``None`` when the caller named no root.
    """
    tokens = list(sys.argv[1:] if args is None else args)
    for index, token in enumerate(tokens):
        if token == "--root" and index + 1 < len(tokens):
            return Path(tokens[index + 1]).expanduser()
        if token.startswith("--root="):
            return Path(token[len("--root="):]).expanduser()
    return None


def _pack_selection(root) -> tuple[frozenset[str] | None, str]:
    """``(available pack ids, pack section)`` for the workspace at ``root``.

    ``None`` means "no restriction": the caller is outside a workspace, so the
    full tree is shown and no pack section is appended. A workspace that selects
    packs — or refuses to compose — returns the ids it actually activated (or
    the empty set, failing closed) and the section to append. A refused or
    unreadable composition never falls back to the raw ``[[packs]]``
    declarations; it simply omits the section.
    """
    try:
        workspace = load_workspace(root, validate_registrations=False)
    except (OSError, ValueError, RuntimeError):
        return None, ""
    try:
        composed = compose_workspace(workspace, package_root=PACKAGE_ROOT)
    except (OSError, ValueError, RuntimeError):
        return frozenset(), ""
    if composed.inventory.refusals():
        return frozenset(), ""
    selected = composed.inventory.packs()
    if not selected:
        return frozenset(), ""
    rows = [f"  {ref.id} ({ref.origin}, {ref.version})" for ref in selected]
    return (frozenset(ref.id for ref in selected),
            "selected packs (via the one PK-S inventory):\n" + "\n".join(rows))


class _PackScopedParser(argparse.ArgumentParser):
    """The root parser whose ``--help`` reflects the workspace's selected packs.

    P3-2 reads the *effective selection inventory* PK-S already composes
    (``otto.inventory``, reached through ``otto.pack_cli.compose_workspace``) —
    never a second selector — for the ``--root`` the caller actually typed, not
    the parser default, and renders the command set it selects: the top-level
    verbs its packs bring are shown, the rest are hidden, and the ``Commands:``
    epilog moves with them. A workspace that refuses to compose fails closed
    (its raw ``[[packs]]`` declarations are never shown), and a caller outside
    a workspace gets the full tree and no pack section, with no host and no
    network.
    """

    def parse_known_args(self, args=None, namespace=None):
        # The class propagates to every subparser; only the root — the parser
        # ``_parser`` marks — reads a ``--root`` it must render help for.
        if getattr(self, "_otto_root", False):
            self._otto_requested_root = _pre_scanned_root(args)
        return super().parse_known_args(args, namespace)

    def format_help(self) -> str:
        if not getattr(self, "_otto_root", False):
            return super().format_help()
        root = getattr(self, "_otto_requested_root", None)
        if root is None:
            root = self.get_default("root")
        available, section = _pack_selection(root)
        action = _subparsers_action(self)
        hidden = (set() if available is None or action is None
                  else {name for name in action.choices if not _visible(name, available)})
        saved_choices = dict(action.choices) if action is not None else None
        saved_actions = list(action._choices_actions) if action is not None else None
        saved_epilog = self.epilog
        self.epilog = _selected_command_list(available)
        if hidden:
            for name in hidden:
                action.choices.pop(name, None)
            action._choices_actions = [entry for entry in action._choices_actions
                                       if getattr(entry, "dest", None) not in hidden]
        try:
            text = super().format_help()
        finally:
            self.epilog = saved_epilog
            if saved_choices is not None:
                action.choices.clear()
                action.choices.update(saved_choices)
                action._choices_actions[:] = saved_actions
        return f"{text}\n{section}" if section else text


def _visible(verb: str, available: frozenset[str]) -> bool:
    """Whether ``verb`` is shown for a workspace selecting ``available``."""
    owner = _owner(verb)
    return owner is None or owner in available


def _parser() -> argparse.ArgumentParser:
    parser = _PackScopedParser(
        prog="otto",
        description="An importable framework for Markdown-first organisations.",
        epilog=_selected_command_list(None),
    )
    # Mark the one parser ``format_help`` filters; ``add_subparsers`` copies the
    # class (never this attribute) to every subcommand parser.
    parser._otto_root = True
    parser.add_argument("--version", action="store_true", help="show Otto's version")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="workspace root")
    commands = parser.add_subparsers(dest="command")
    from ..dated_cli import add_commands as add_dated_commands
    add_dated_commands(commands)
    from ..plan_cli import add_command as add_plan
    add_plan(commands)

    new = commands.add_parser("new", help="create a starter workspace, or a project pack inside one")
    new.add_argument("directory", type=Path,
                     help="new workspace directory, or the literal 'project' to create a project pack")
    new.add_argument("slug", nargs="?",
                     help="project slug, required after the literal 'project' "
                          "(written to <pack root>/<slug>)")
    new.add_argument("--name", help="workspace name (lowercase kebab-case)")
    new.add_argument("--template", metavar="NAME",
                     help="workspace mode: select an organisation template (default: none); "
                          "project mode: select a discovered project template (default: standard). "
                          "Shipped organisations: " + ", ".join(ORGANISATION_CATALOGUE))
    new.add_argument("--pack-source", type=Path, metavar="DIR",
                     help="carry an existing workspace's [[packs]] selection and its vendored pack "
                          "bytes into the fresh workspace, so a local or vendored Git template creates it")
    new.add_argument("--without-vision", action="store_true", help="omit the structured vision scaffold")
    new.add_argument("--repo-root", type=Path, help="existing Git repository root for a fresh nested workspace")
    new.add_argument("--pin-commit", help="exact Otto commit for a new workspace declaration")
    new.add_argument("--pin-tag", help="matching Otto release tag")
    new.add_argument("--ci", action="store_true", help="propose root CI using a verified release pin")
    new.add_argument("--title", metavar="TEXT", help="project mode: project title (default: the slug)")
    new.add_argument("--root", type=Path, default=argparse.SUPPRESS,
                     help="project mode: existing workspace root declaring the pack root "
                          "(default: the working directory)")
    new_mode = new.add_mutually_exclusive_group()
    new_mode.add_argument("--preview", action="store_true", help="show exact proposed files without creating the workspace")
    new_mode.add_argument("--apply", metavar="PREVIEW_ID", help="require an exact earlier preview")

    setup = commands.add_parser("setup", help="preview repository setup without overwriting local files")
    setup.add_argument("--repo-root", type=Path, required=True, help="actual Git repository root")
    setup.add_argument("--owner", required=True, help="workspace-relative governing owner record")
    setup.add_argument("--intake", required=True, help="workspace-relative local intake record")
    setup.add_argument("--context", type=Path, help="JSON references to accepted context and current custody evidence")
    setup.add_argument("--protect-path", action="append", default=[], metavar="REPO_PATH",
                       help="exclude an additional sensitive repository-relative path or subtree from observation; repeat as needed")
    setup.add_argument("--candidate", action="store_true", help="allow explicitly unqualified local package evidence")
    setup.add_argument("--ci", action="store_true", help="propose a root read-only check workflow for a verified release pin")
    setup.add_argument("--apply", metavar="PREVIEW_ID", help="apply only this exact preview; default is inert preview")

    commands.add_parser("settings", help="show selected guidance defaults, overrides and consumers as JSON",
                        description="Inspect the selected guidance settings. In otto.toml, set an "
                        "overridable key under [organisation.overrides] to a positive integer in "
                        "the indicated unit. Remove the key to inherit the selected default.")
    notice = commands.add_parser("pin-instructions", help="read or acknowledge this pin's instructions offline")
    notice.add_argument("--for", dest="for_role", metavar="ROLE", help="show only pending instructions for this role")
    notice.add_argument("--actor-session", metavar="SESSION", help="scope the receipt to this holder")
    notice.add_argument("--ack", metavar="ID", help="acknowledge the exact instructions locally for --for ROLE")
    notice.add_argument("--json", action="store_true")
    upgrade = commands.add_parser("upgrade", help="preview a pinned workspace against this Otto package",
                                  description="Compare the selected template with this package. "
                                  "Apply only a reviewed preview under confirmed local custody. "
                                  "No package installation or schedule changes.")
    upgrade.add_argument("--owner", required=True, help="workspace-relative governing owner record")
    upgrade.add_argument("--intake", required=True, help="workspace-relative local intake record")
    upgrade.add_argument("--authority", required=True, help="reference to the existing update decision")
    upgrade.add_argument("--repo-root", type=Path, help="Git root (defaults to the enclosing repository)")
    upgrade.add_argument("--protect-path", action="append", default=[], metavar="REPO_PATH")
    upgrade.add_argument("--previous-package", type=Path,
                         help="previous Otto package directory containing starter/ and _assets/ "
                              "(or otto/ in a source distribution), read as data only")
    upgrade.add_argument("--template-version", help="require this exact version in the installed catalogue")
    upgrade.add_argument("--pin-commit", help="update an existing pin to this exact installed VCS commit")
    upgrade.add_argument("--pin-tag", help="matching verified release tag for a tagged pin")
    upgrade_mode = upgrade.add_mutually_exclusive_group()
    upgrade_mode.add_argument("--preview", action="store_true", help="show all changes (default)")
    upgrade_mode.add_argument("--apply", metavar="PREVIEW_ID", help="apply this exact preview")

    commands.add_parser("list", help="list registered checks")
    guidance = commands.add_parser("guidance", help="read packaged and local guidance")
    guidance_commands = guidance.add_subparsers(dest="guidance_command", required=True)
    guide_list = guidance_commands.add_parser("list", help="list source identities and provenance")
    guide_list.add_argument("--json", action="store_true")
    guide_show = guidance_commands.add_parser("show", help="read a full source document by ID")
    guide_show.add_argument("identity")
    guide_show.add_argument("--json", action="store_true")
    workstreams = commands.add_parser("workstreams", help="find authored workstreams")
    workstreams.add_argument("--role", help="assigned role (filename stem)")
    workstreams.add_argument("--search", default="", help="search names, descriptions and discovery sections")
    workstreams.add_argument("--all", dest="all_roles", action="store_true", help="include other roles")
    shared = workstreams.add_mutually_exclusive_group()
    shared.add_argument("--shared", action="store_true", help="only shared workstreams")
    shared.add_argument("--no-shared", action="store_true", help="exclude shared workstreams")
    output = workstreams.add_mutually_exclusive_group()
    output.add_argument("--format", choices=("text", "xml", "json"), default="text")
    output.add_argument("--json", dest="format", action="store_const", const="json")
    agent_test = commands.add_parser("agent-test", help="run declared agent tests")
    # The verb's flags are the guidance pack's own: reached through its selection,
    # never imported when this module is.
    providers.guidance_agent_tests().add_arguments(agent_test)

    calibrate = commands.add_parser(
        "calibrate",
        help="calibrate the agent arms against a task corpus, blind and deterministic")
    # The registration itself, not the ``cli/`` command surface: §2 forbids
    # ``bootstrap`` from importing ``cli/``.
    from ..calibration import arguments as calibration_arguments
    calibration_arguments.add_arguments(calibrate)

    packs = commands.add_parser("packs", help="inspect and validate packs")
    from .. import pack_cli
    pack_cli.add_arguments(packs)
    tool = commands.add_parser(
        "tool", help="run one declared pack tool in isolation",
        description="Run one operation of a tool a selected pack declares, out "
                    "of process, under the ref-only .otto/trust.toml grant and "
                    "its tamper-before-execution byte check. Nothing runs that "
                    "the grant does not name.")
    pack_cli.add_tool_arguments(tool)
    check = commands.add_parser("check", help="check the workspace")
    check.add_argument("--base")
    body = check.add_mutually_exclusive_group()
    body.add_argument("--event", type=Path)
    body.add_argument("--body-file", type=Path)

    from .. import project_ci
    project_ci.add_arguments(commands.add_parser("ci", help="plan or run project checks at a Git root"))
    impact = commands.add_parser("impact", help="describe affected proof in shadow mode")
    from ..impact import add_arguments
    add_arguments(impact)

    from ..gh import DASHBOARD_OPERATIONS
    gh = commands.add_parser("gh", help="read GitHub on the shared token without exhausting it")
    gh_commands = gh.add_subparsers(dest="gh_command", required=True)
    gh_read = gh_commands.add_parser("read", help="cached REST read; an unchanged read is free")
    gh_read.add_argument("endpoint", help="slash-prefixed REST path, e.g. /repos/owner/name/pulls/1")
    gh_read.add_argument("--operation", choices=DASHBOARD_OPERATIONS, default=None,
                         help="admit this read against the named dashboard operation's shared budget")
    gh_checks = gh_commands.add_parser(
        "checks", help="one batched rollup of a pull request's checks, not one call per check")
    gh_checks.add_argument("repository", help="owner/name")
    gh_checks.add_argument("number", type=int, help="pull request number")
    gh_checks.add_argument("--operation", choices=DASHBOARD_OPERATIONS, default=None,
                           help="admit each poll against the named dashboard operation's shared budget")
    gh_checks.add_argument("--watch", action="store_true",
                           help="poll until the checks finish or --timeout elapses")
    gh_checks.add_argument("--interval", type=float, default=60.0, metavar="SECONDS",
                           help="minimum gap between polls while pending (default 60)")
    gh_checks.add_argument("--timeout", type=float, default=1800.0, metavar="SECONDS",
                           help="stop watching after this long (default 1800)")
    gh_checks.add_argument("--json", action="store_true", help="print the rollup as JSON")
    graph = commands.add_parser(
        "graph", help="resolve one release's cross-repo graph from the configured remotes")
    graph_commands = graph.add_subparsers(dest="graph_command", required=True)
    graph_resolve = graph_commands.add_parser(
        "resolve", help="re-read each branch head from the remote and verify ancestry")
    graph_resolve.add_argument("--graph", type=Path, required=True,
                               help="recorded release graph JSON")
    graph_resolve.add_argument("--local", action="append", default=[], metavar="NAME=PATH",
                               help="working copy to cross-check against the remote; repeatable")
    graph_resolve.add_argument("--json", action="store_true", help="print the resolution as JSON")
    graph_capture = graph_commands.add_parser(
        "capture", help="record one release's exact repository/branch set from the remotes")
    graph_capture.add_argument("--release", required=True, help="release id to record")
    graph_capture.add_argument("--repo", action="append", default=[], required=True,
                               metavar="NAME=URL[#BRANCH]",
                               help="repository to record; repeat for each (default branch: main)")
    graph_capture.add_argument("--carried", type=Path,
                               help="JSON file listing the unfinished work carried forward")
    graph_capture.add_argument("--out", type=Path,
                               help="write the canonical graph here (default: stdout)")
    contract = commands.add_parser(
        "contract", help="prove a producer's exported shape against its consumers before publish")
    contract_commands = contract.add_subparsers(dest="contract_command", required=True)
    contract_verify = contract_commands.add_parser(
        "verify", help="refuse a changed exported shape a consumer cannot read")
    contract_verify.add_argument("--contract", type=Path, required=True,
                                 help="contract declaration JSON")
    contract_verify.add_argument("--json", action="store_true",
                                 help="print the verdict as JSON")
    docs = commands.add_parser(
        "docs", help="print, regenerate or verify the generated documentation")
    docs_commands = docs.add_subparsers(dest="docs_command", required=True)
    docs_grammar = docs_commands.add_parser(
        "grammar", help="the generated otto.toml grammar tables in docs/contract.md")
    docs_grammar.add_argument("--check", action="store_true",
                              help="refuse when docs/contract.md is not regenerated")
    docs_grammar.add_argument("--write", action="store_true",
                              help="rewrite the delimited grammar block in place")
    docs_grammar.add_argument("--path", type=Path, default=Path("docs/contract.md"),
                              help="the contract document to print, check or write")
    broker = commands.add_parser(
        "broker", help="verify a server-side custody decision offline, or export its schema")
    broker_commands = broker.add_subparsers(dest="broker_command", required=True)
    broker_schema = broker_commands.add_parser(
        "schema", help="print the custody-decision JSON schema the owner-gated broker deploys from")
    broker_schema.add_argument("--out", type=Path,
                               help="write the schema here (default: stdout)")
    broker_verify = broker_commands.add_parser(
        "verify", help="decide one custody request against the four custody invariants")
    broker_verify.add_argument("--decision", type=Path, required=True,
                               help="the decision document (JSON); '-' reads stdin")
    broker_verify.add_argument("--json", action="store_true",
                               help="print the verdict as JSON")
    run = commands.add_parser("run", help="read-only run preparation and start checks")
    run_commands = run.add_subparsers(dest="run_command", required=True)
    from ..runs import add_arguments as add_run_arguments
    prepare = run_commands.add_parser("prepare", help="explain a candidate run and its blockers")
    add_run_arguments(prepare, require_record=False)
    check_start = run_commands.add_parser("check-start", help="refuse a run whose record mismatches the pinned source")
    add_run_arguments(check_start, require_record=True)
    board = commands.add_parser("board", help="read, watch and post to a GitHub issue board")
    board_commands = board.add_subparsers(dest="board_command", required=True)

    def _board_target(parser):
        parser.add_argument("--repo", required=True, help="owner/name of the board repository")
        parser.add_argument("--issue", type=int, required=True, help="root board issue number")
        parser.add_argument("--run", required=True, help="expected run in the board envelope")
        parser.add_argument("--board", help="logical board id, when the chain declares one")
        parser.add_argument("--to", required=True, dest="recipient_role",
                            help="recipient role to classify messages for")
        parser.add_argument("--to-session", help="exact recipient session, when bound")
        parser.add_argument("--cache-dir", type=Path,
                            help="conditional-request cache directory")
        parser.add_argument("--trusted-author", action="append",
                            help="allowlisted GitHub login; repeat for each trusted author")
        parser.add_argument("--actionable-type", action="append",
                            help="declared type that may wake this recipient; repeat as needed")

    board_read = board_commands.add_parser(
        "read", help="read board comments classified for a recipient (read-only)")
    _board_target(board_read)
    board_read.add_argument("--scan", action="append", default=[], metavar="ISSUE:COMMENT_ID",
                            help="observation cursor for one segment; repeatable")
    board_read.add_argument("--watermark", action="append", default=[],
                            metavar="ISSUE:COMMENT_ID",
                            help="pre-launch watermark for one segment; repeatable")
    board_read.add_argument("--json", action="store_true")
    board_read.add_argument(
        "--fail-on-unparsed-requests", action="store_true",
        help="count unparsed REQUEST-like comments over the whole read and exit 1 when "
             "any is present (prints 'unparsed REQUEST-like comments: N')")
    board_read.add_argument("--tail", type=int, default=0, metavar="K",
                            help="show only the last K board messages, with a proposed scan that "
                                 "re-reads exactly that tail (0 shows every message)")

    board_watch = board_commands.add_parser(
        "watch", help="perform one journalled watch poll; schedule subsequent polls at configured slots")
    _board_target(board_watch)
    board_watch.add_argument("--state-dir", type=Path, required=True,
                             help="existing omp-controller BindingStore directory")
    board_watch.add_argument("--binding-id", required=True,
                             help="exact existing controller binding")
    board_watch.add_argument("--generation", type=int, required=True,
                             help="expected binding generation; never follows a successor")
    board_watch.add_argument("--watermark", action="append", default=[],
                             metavar="ISSUE:COMMENT_ID",
                             help="pre-launch watermark on first creation; repeatable")
    board_watch.add_argument("--capture-watermark", action="store_true",
                             help="on first creation, capture the watermark in BindingStore")
    board_watch.add_argument("--json", action="store_true")

    board_mark = board_commands.add_parser(
        "watermark", help="print the per-segment watermark to save before launch (read-only)")
    board_mark.add_argument("--repo", required=True)
    board_mark.add_argument("--issue", type=int, required=True)
    board_mark.add_argument("--run", required=True)
    board_mark.add_argument("--board")
    board_mark.add_argument("--cache-dir", type=Path)
    board_mark.add_argument("--json", action="store_true")

    sender = board_commands.add_parser(
        "sender", help="check the assigned board sender without posting, or enroll an existing journal")
    sender.add_argument("--for", dest="assignment", required=True, help="current assignment")
    sender.add_argument("--actor-session", required=True, help="current holder session")
    enrollment = sender.add_mutually_exclusive_group()
    enrollment.add_argument("--initialize", action="store_true",
                            help="deployment only: initialize a new shared journal after confirming sole custody")
    enrollment.add_argument("--install", metavar="ABSOLUTE_DB",
                        help="deployment only: bind the existing authoritative send journal to this assignment")
    sender.add_argument("--json", action="store_true")

    board_post = board_commands.add_parser(
        "post", help="post or reconcile one checked message by its stable message_id",
        epilog=("Use a provisioned sender or OTTO_BOARD_SEND_STORE (one absolute authoritative SQLite database "
                "shared by all callers/clones) and OTTO_BOARD_POSTER (permitted GitHub login). "
                "Never change message_id to retry an unknown outcome."))
    board_post.add_argument("--repo", required=True, help="authorized owner/name")
    board_post.add_argument("--issue", type=int, required=True, help="authorized logical board root issue")
    board_post.add_argument("--board", help="logical board id; defaults to the registered chain/root")
    board_post.add_argument("--project",
                            help="named project whose tasks.md rows a GO/RESERVE/RELEASE task must name; "
                                 "default is every project in the workspace")
    board_post.add_argument("--run", required=True, help="authorized run in the envelope")
    board_post.add_argument("--actor", required=True, help="authorized sender role")
    board_post.add_argument("--actor-session", required=True, help="authorized sender session")
    board_post.add_argument("--message-file", required=True, type=Path,
                            help="complete board envelope and body; '-' reads stdin")
    board_post.add_argument("--reconcile", action="store_true",
                            help="read back only; never start a new send")
    board_post.add_argument("--json", action="store_true", help="print verified provider result")
    board_post.add_argument("--interrupt", action="store_true",
                            help="promote a non-interrupt type (STATUS/ACK) so it wakes its "
                                 "recipient; requires --reason. Callers that track recent "
                                 "promotions also apply the per-recipient rate cap")
    board_post.add_argument("--reason",
                            help="why a non-interrupt --interrupt post wakes; required")

    board_ensure = board_commands.add_parser(
        "ensure", help="provision one scope's board from its binding (HB-11)",
        epilog=("Binds one canonical scope ID to its board in the caller's --bindings file "
                "(conventionally dev/hosts/boards.json). A bound scope is returned with no "
                "GitHub call; the first create needs a provisioned sender or OTTO_BOARD_SEND_STORE and "
                "OTTO_BOARD_POSTER like any other board write."))
    board_ensure.add_argument("scope",
                              help="canonical scope ID, e.g. lane:boards-and-hosts")
    board_ensure.add_argument("--bindings", type=Path, required=True,
                              help="caller-named scope-to-board JSON file")
    board_ensure.add_argument("--repo", required=True,
                              help="owner/name of the board repository")
    board_ensure.add_argument("--title", required=True,
                              help="title for a newly created board issue")
    board_ensure.add_argument("--body", default="",
                              help="body for a newly created board issue")
    board_ensure.add_argument("--reconcile", action="store_true",
                              help="read back the recorded create only; never start a new send")
    board_ensure.add_argument("--json", action="store_true")

    board_repair_root = board_commands.add_parser(
        "repair-root",
        help="reconcile a conflicting local board_routing root row to the root issue's run header and canonical [bot] poster",
        epilog=("Requires a provisioned sender or OTTO_BOARD_SEND_STORE and OTTO_BOARD_POSTER. Preserves segment, "
                "message, and sends rows intact; refuses if a continuation link exists."))
    board_repair_root.add_argument("--repo", required=True, help="owner/name of the board repository")
    board_repair_root.add_argument("--issue", type=int, required=True, help="root board issue number")
    board_repair_root.add_argument("--run",
                                   help="explicit canonical run to write, proved against the root issue when it names one")
    board_repair_root.add_argument("--poster",
                                   help="explicit canonical poster login to write in place of the bound sender")
    board_repair_root.add_argument("--dry-run", action="store_true",
                                   help="inspect and report the planned repair without modifying SQLite")
    board_repair_root.add_argument("--json", action="store_true")

    board_reset_reserved = board_commands.add_parser(
        "reset-reserved",
        help="clear one orphaned pre-attempt reserved row in the board send store",
        epilog=("Requires a provisioned sender or OTTO_BOARD_SEND_STORE and OTTO_BOARD_POSTER. Fail-closed: refuses "
                "missing, non-reserved, confirmed, attempt-mismatched, or foreign-poster rows."))
    board_reset_reserved.add_argument("--operation-id", required=True,
                                      help="exact operation_id of the orphaned reserved row")
    board_reset_reserved.add_argument("--attempt-id", required=True,
                                      help="exact attempt_id recorded on the reserved row")
    board_reset_reserved.add_argument("--evidence", required=True,
                                      help="operator evidence explaining why the reservation is orphaned")
    board_reset_reserved.add_argument("--dry-run", action="store_true",
                                      help="verify custody preconditions without modifying SQLite")
    board_reset_reserved.add_argument("--json", action="store_true")

    board_health = board_commands.add_parser(
        "health", help="board roster and health signals with workspace settings (HB-4, read-only)")
    providers.boards_health().add_arguments(board_health)

    board_outstanding = board_commands.add_parser(
        "outstanding", help="outstanding mail for one assignment (OC-3, read-only)")
    providers.boards_correspondence().add_arguments(board_outstanding)

    comms = commands.add_parser(
        "comms", help="send and read the declared comms lines (CL-2)")
    comms_commands = comms.add_subparsers(dest="comms_command", required=True)

    comms_lines = comms_commands.add_parser(
        "lines", help="the sender's own declared lines, with their 'when' rules (read-only)")
    comms_lines.add_argument("--role", help="the sender's abstract role")
    comms_lines.add_argument("--session", help="the sender's session; resolves its one assignment")
    comms_lines.add_argument("--json", action="store_true")

    comms_show = comms_commands.add_parser(
        "show",
        help="re-read one posted message by its stable id (never a resend or a resolve)",
        epilog=("Reads the board and prints one message's persisted @line/@interrupt "
                "witness. It never resends and never mutates the recipient's lifecycle; "
                "a lifecycle change is CL-3's `otto comms resolve`."))
    comms_show.add_argument("message_id", metavar="ID", help="the stable message id to re-read")
    comms_show.add_argument("--repo", required=True, help="authorized owner/name")
    comms_show.add_argument("--issue", type=int, required=True, help="authorized board root issue")
    comms_show.add_argument("--run", required=True, help="authorized run in the envelope")
    comms_show.add_argument("--json", action="store_true")

    comms_send = comms_commands.add_parser(
        "send", help="send one declared line; resolve, validate and print the observed receipt",
        epilog=("Requires a provisioned sender or OTTO_BOARD_SEND_STORE and OTTO_BOARD_POSTER like any board write. "
                "The (line, kind) decision sets interruptibility; there is deliberately no "
                "--interrupt and no --queue."))
    comms_send.add_argument("line_name", metavar="LINE", help="the declared line name to address")
    comms_send.add_argument("--kind", required=True, help="the board message type")
    comms_send.add_argument("--body-file", required=True, type=Path, help="'-' reads stdin")
    comms_send.add_argument("--repo", required=True, help="authorized owner/name")
    comms_send.add_argument("--issue", type=int, required=True, help="authorized board root issue")
    comms_send.add_argument("--run", required=True, help="authorized run in the envelope")
    comms_send.add_argument("--actor", required=True, help="authorized sender role")
    comms_send.add_argument("--actor-session", required=True, help="authorized sender session")
    comms_send.add_argument("--message-id", required=True, help="the stable message id")
    comms_send.add_argument("--reply-to", help="the id this carries an answer to")
    comms_send.add_argument("--for-ask", help="the id of the ask this escalation is silent on")
    comms_send.add_argument("--json", action="store_true")

    comms_ack = comms_commands.add_parser(
        "ack",
        help="acknowledge one message you were addressed (unread -> acknowledged)",
        epilog=("Moves one message's lifecycle row in the locked hosts.json, keyed by "
                "the message_id and the binding generation, authenticated by the "
                "addressed role and session. The board stays the truth; the local row "
                "is a disposable projection."))
    _comms_lifecycle_args(comms_ack)

    comms_resolve = comms_commands.add_parser(
        "resolve",
        help="resolve one message you were addressed (acknowledged -> resolved)",
        epilog=("A local-only close of an unanswered REQUEST is refused: link the "
                "posted answer with --reply-to."))
    _comms_lifecycle_args(comms_resolve)
    comms_resolve.add_argument("--note", required=True,
                               help="the resolution note (retained on the row)")
    comms_resolve.add_argument("--reply-to",
                               help="the posted answer this resolution links")

    comms_inbox = comms_commands.add_parser(
        "inbox",
        help="render the Turn-1 inbox for one assignment (read-only projection)",
        epilog=("Projects the live board read through otto.packs.boards.comms_inbox.project_inbox "
                "(dropping resolved mail, overlaying the disposable hosts.json cache) "
                "and renders it overdue-first, then oldest. Read-only: it never moves "
                "a lifecycle row and never posts."))
    comms_inbox.add_argument("--repo", required=True, help="authorized owner/name")
    comms_inbox.add_argument("--issue", type=int, required=True,
                             help="authorized board root issue")
    comms_inbox.add_argument("--run", required=True, help="authorized run in the envelope")
    comms_inbox.add_argument("--role", required=True, help="the addressed role")
    comms_inbox.add_argument("--session", required=True, help="the addressed session")
    comms_inbox.add_argument("--state-dir", type=Path, required=True,
                             help="the state dir holding hosts.json")
    comms_inbox.add_argument("--json", action="store_true")
    comms_check_in = comms_commands.add_parser(
        "check-in",
        help="post one role's check-in line; silent only when nothing changed",
        epilog=("Prints the parseable 'check-in:' line at column one only after a "
                "confirmed post, a confirmed replay or a deliberate silent decision; "
                "a failed post prints nothing and closes nothing. Evidence rides "
                "below the line as 'did-ref:', 'gate:' and 'ask:' lines in "
                "--body-file; a blocked count needs one such line per blocked item. "
                "The comparison is semantic: a pulse that moved nothing is silent "
                "even when only its slot and its wording changed, while a new "
                "failure, blocker, acknowledgement, first observation or terminal "
                "outcome posts."))
    comms_check_in.add_argument("--slot", required=True, help="the obligation this answers")
    comms_check_in.add_argument("--state", required=True,
                                help="ok | idle | blocked | failed")
    comms_check_in.add_argument("--did", type=int, default=0, help="count acted on")
    comms_check_in.add_argument("--blocked", type=int, default=0, help="count blocked")
    comms_check_in.add_argument("--ack", default="none",
                                help="every ask handled (comma-separated ids), or none")
    comms_check_in.add_argument("--next", dest="next_at",
                                help="when it will next report (UTC), or none")
    comms_check_in.add_argument("--role", required=True, help="the sending role")
    comms_check_in.add_argument("--body-file", type=Path, help="'-' reads stdin; optional")
    comms_check_in.add_argument("--to", default="self", help="the declared recipient role")
    comms_check_in.add_argument("--to-session", help="recipient session when routing a STATUS")
    comms_check_in.add_argument("--repo", required=True, help="authorized owner/name")
    comms_check_in.add_argument("--issue", type=int, required=True, help="authorized board root issue")
    comms_check_in.add_argument("--run", required=True, help="authorized run in the envelope")
    comms_check_in.add_argument("--actor", required=True, help="authorized sender role")
    comms_check_in.add_argument("--actor-session", required=True, help="authorized sender session")
    comms_check_in.add_argument("--json", action="store_true")

    comms_dive_brief = comms_commands.add_parser(
        "dive-brief",
        help="render one Deep Dive brief for its pass (Pass 1 is blind)",
        epilog=("Pass 1 is given only its scope and operational boards and refuses "
                "the Deep Dive log address outright; Pass 2 overlays history and "
                "links the log."))
    comms_dive_brief.add_argument("--pass", dest="pass_no", type=int, required=True,
                                  choices=(1, 2), help="1 (blind) or 2 (history overlay)")
    comms_dive_brief.add_argument("--scope", required=True, help="what this dive covers")
    comms_dive_brief.add_argument("--board", action="append", default=[],
                                  help="an operational board (owner/repo#N); repeatable")
    comms_dive_brief.add_argument("--window", required=True, help="the period this dive covers")
    comms_dive_brief.add_argument("--json", action="store_true")

    comms_dive_record = comms_commands.add_parser(
        "dive-record",
        help="post one DEEP record to the workspace Deep Dive log",
        epilog=("Posts only to the configured [boards] deep_dive_log; there is "
                "deliberately no --repo/--issue, so a record cannot be scattered "
                "onto a role board."))
    comms_dive_record.add_argument("--slot", required=True, help="the obligation this answers")
    comms_dive_record.add_argument("--role", required=True, help="the sending role")
    comms_dive_record.add_argument("--body-file", required=True, type=Path,
                                   help="the five-field DEEP record; '-' reads stdin")
    comms_dive_record.add_argument("--run", required=True, help="authorized run in the envelope")
    comms_dive_record.add_argument("--actor", required=True, help="authorized sender role")
    comms_dive_record.add_argument("--actor-session", required=True,
                                   help="authorized sender session")
    comms_dive_record.add_argument("--to", default="self", help="the declared recipient role")
    comms_dive_record.add_argument("--to-session",
                                   help="recipient session when routing a DEEP record")
    comms_dive_record.add_argument("--json", action="store_true")

    usage = commands.add_parser(
        "usage", help="record private model usage and summarise it publicly (HB-5)")
    from ..usage import add_arguments as add_usage_arguments
    add_usage_arguments(usage)

    permissions = commands.add_parser(
        "permissions", help="read and resolve the standing-permission ledger (SP-1)")
    permissions_commands = permissions.add_subparsers(dest="permissions_command",
                                                      required=True)
    permissions_show = permissions_commands.add_parser(
        "show", help="print the workspace's governing rules and their origins")
    permissions_show.add_argument("--json", action="store_true")
    permissions_check = permissions_commands.add_parser(
        "check", help="resolve one (actor, action) pair: the outcome word, rule and flag")
    # SP-3.1: ``--actor``/``--action`` are needed only to resolve one pair, so a
    # bare ``check --verify-fences`` works; the pair is insisted on below.
    permissions_check.add_argument("--actor")
    permissions_check.add_argument("--action")
    permissions_check.add_argument("--amount", type=int,
                                   help="the act's magnitude, compared with a rule's ceiling")
    permissions_check.add_argument("--verify-fences", dest="verify_fences", action="store_true",
                                   help="check the declared ledger against the live fences (SP-3)")
    permissions_check.add_argument("--platform-allowlist", type=Path,
                                   help="a live platform-fence record (JSON); absent refuses")
    permissions_check.add_argument("--broker-allowlist", type=Path,
                                   help="a live broker allow-list record (JSON); absent refuses")
    permissions_check.add_argument("--json", action="store_true")
    permissions_grant = permissions_commands.add_parser(
        "grant", help="write one audited rule to the ledger, compared with your authority (SP-3)")
    permissions_grant.add_argument("--rule", required=True, help="the new rule's stable id")
    permissions_grant.add_argument("--actor", required=True, help="the role the rule is for")
    permissions_grant.add_argument("--action", required=True, help="the action glob the rule covers")
    permissions_grant.add_argument("--decision", default="go",
                                   help="go | ask_lead | ask_chairman | owner_only | deny")
    permissions_grant.add_argument("--notify", default="silent",
                                   help="silent | daily_flag | interrupt")
    permissions_grant.add_argument("--expires", help="an ISO-8601 UTC instant the grant lapses at")
    permissions_grant.add_argument("--ceiling", type=int, help="the numeric ceiling the rule binds")
    permissions_grant.add_argument("--supersedes", help="the rule id a temporary grant amends")
    permissions_grant.add_argument("--revision", type=int, help="the grant's monotonic revision")
    _add_mutation_flags(permissions_grant)
    permissions_revoke = permissions_commands.add_parser(
        "revoke", help="remove one audited rule, compared with your authority (SP-3)")
    permissions_revoke.add_argument("--rule", required=True, help="the rule id to revoke")
    _add_mutation_flags(permissions_revoke)
    permissions_tighten = permissions_commands.add_parser(
        "tighten", help="narrow one declared rule, compared with your authority (SP-3)")
    permissions_tighten.add_argument("--rule", required=True, help="the rule id to tighten")
    permissions_tighten.add_argument("--decision", help="the stricter decision (never wider)")
    permissions_tighten.add_argument("--notify", help="the more visible notify (never lower)")
    _add_mutation_flags(permissions_tighten)
    permissions_flag = permissions_commands.add_parser(
        "flag", help="write one PASSIVE-FLAG for a go + daily_flag act (SP-2)")
    permissions_flag.add_argument("--actor", required=True)
    permissions_flag.add_argument("--action", required=True)
    permissions_flag.add_argument("--undo", required=True, help="the revert that undoes the act")
    permissions_flag.add_argument("--ref", required=True, help="the URL where the act is visible")
    permissions_flag.add_argument("--id", dest="flag_id",
                                  help="the stable id (defaults to a content hash of the act)")
    permissions_flag.add_argument("--amount", type=int,
                                  help="the act's magnitude, compared with a rule's ceiling")
    permissions_flag.add_argument("--store", type=Path,
                                  help="the write-ahead flag store (default .otto/flags.jsonl)")
    permissions_flag.add_argument("--json", action="store_true")
    permissions_digest = permissions_commands.add_parser(
        "digest", help="roll the day's flags into one Owner Digest entry (SP-2)")
    permissions_digest.add_argument("--day", help="the UTC day (YYYY-MM-DD; defaults to today)")
    permissions_digest.add_argument("--store", type=Path,
                                    help="the write-ahead digest store (default .otto/digests.jsonl)")
    permissions_digest.add_argument("--json", action="store_true")

    host = commands.add_parser(
        "host", help="host adapter operations (HB-3); exit 0 accepted, 1 refused/unsupported, 3 unknown/blocked")
    host_commands = host.add_subparsers(dest="host_command", required=True)

    def _host_adapter(parser):
        parser.add_argument("--adapter", default="omp-relay",
                            help="host adapter id (only evidenced adapters are registered)")
        parser.add_argument("--base-url", help="local relay base URL (must match the recorded controller/relay authority)")
        parser.add_argument("--state-dir", type=Path,
                            help="authoritative durable relay state; another directory cannot claim the same relay")

    def _host_binding(parser, required=True):
        parser.add_argument("--binding-id", required=required)
        parser.add_argument("--generation", type=int,
                            help="expected binding generation (default 1; never implicitly retargets a successor)")
        parser.add_argument("--session", default="", help="expected assigned writer session")

    host_cap = host_commands.add_parser(
        "capabilities", help="advertise only evidenced capabilities for a binding")
    _host_adapter(host_cap)
    _host_binding(host_cap, required=False)
    host_cap.add_argument("--url")
    host_cap.add_argument("--native-id")
    host_cap.add_argument("--json", action="store_true")

    host_start = host_commands.add_parser("start", help="start or exactly adopt a session tab")
    _host_adapter(host_start)
    _host_binding(host_start)
    host_start.add_argument("--url", required=True)
    host_start.add_argument("--run", default="")
    host_start.add_argument("--actor", default="")
    host_start.add_argument("--governing-owner", default="",
                            help="governing custody owner from the trusted assignment")
    host_start.add_argument("--native-id", default="",
                            help="explicit native target identity for adoption or verification")
    host_start.add_argument("--adopt", action="store_true",
                            help="explicitly adopt the unique exact-URL tab "
                                 "instead of creating a new tab under this binding")
    host_start.add_argument("--predecessor-pid", type=int, help="omp-controller: exact stopped predecessor PID")
    host_start.add_argument("--confirmed-by", default="", help="omp-controller: trusted governing owner")
    host_start.add_argument("--retirement-evidence", default="")
    host_start.add_argument("--changes-evidence", default="")
    host_start.add_argument("--confirmation-evidence", default="")
    host_start.add_argument("--json", action="store_true")

    controller_serve = host_commands.add_parser("controller-serve", help="run the private foreground OMP RPC supervisor")
    controller_serve.add_argument("--state-dir", type=Path, required=True)
    controller_serve.add_argument("--omp-executable", default="omp")
    controller_serve.set_defaults(adapter="omp-controller", base_url=None)
    controller_shutdown = host_commands.add_parser("controller-shutdown", help="stop an empty controller supervisor")
    controller_shutdown.add_argument("--state-dir", type=Path, required=True)
    controller_shutdown.set_defaults(adapter="omp-controller", base_url=None)

    host_deliver = host_commands.add_parser(
        "deliver", help="journal then deliver one message; mode wake|resume|queue")
    _host_adapter(host_deliver)
    _host_binding(host_deliver)
    host_deliver.add_argument("--message-id", required=True)
    host_deliver.add_argument("--digest")
    host_deliver.add_argument("--text")
    host_deliver.add_argument("--text-file", type=Path)
    host_deliver.add_argument("--mode", default="wake", choices=("wake", "resume", "queue"))
    host_deliver.add_argument("--json", action="store_true")

    host_rec = host_commands.add_parser("reconcile", help="reconcile by marker; never resends")
    _host_adapter(host_rec)
    _host_binding(host_rec)
    host_rec.add_argument("--message-id", required=True)
    host_rec.add_argument("--digest", required=True)
    host_rec.add_argument("--json", action="store_true")

    for name, help_text in (("observe", "liveness observation for a binding"),
                            ("heartbeat", "record a controller heartbeat and observe"),
                            ("stop", "close a verified owned tab; writer retirement requires separate owner evidence"),
                            ("artifacts", "retrieve artifacts; absent evidence is unknown")):
        sub = host_commands.add_parser(name, help=help_text)
        _host_adapter(sub)
        _host_binding(sub)
        sub.add_argument("--json", action="store_true")

    host_restart = host_commands.add_parser(
        "restart", help="bounded recovery diagnostic; a probe is not a native restart")
    _host_adapter(host_restart)
    _host_binding(host_restart)
    host_restart.add_argument("--kind", default="crash",
                              choices=("crash", "waiting-resume", "deliberate-resume"))
    host_restart.add_argument("--cap", type=int, default=3,
                              help="automatic recovery-attempt cap recorded with the binding (default 3)")
    host_restart.add_argument("--json", action="store_true")

    host_schedule = host_commands.add_parser(
        "schedule", help="generate declared slot cadence and launch text; diagnose native readback without installing")
    _host_adapter(host_schedule)
    _host_binding(host_schedule)
    host_schedule.add_argument("--slot-table", type=Path, required=True,
                               help="normalized declared slot table JSON")
    host_schedule.add_argument("--readback", type=Path,
                               help="optional actual native scheduler readback JSON")
    host_schedule.add_argument("--json", action="store_true")

    schedule = commands.add_parser(
        "schedule",
        help="install, list, enable, disable and remove durable OS-backed check-ins "
             "(Linux/EC2: systemd --user or cron; never needs root)")
    schedule_commands = schedule.add_subparsers(dest="schedule_command", required=True)

    def _schedule_args(parser, *, name_required=False, has_dry_run=False):
        parser.add_argument("--name", required=name_required,
                            help="schedule slug ([a-z0-9][a-z0-9-]{0,47})")
        parser.add_argument("--backend", default="auto",
                            choices=("auto", "systemd-user", "cron"),
                            help="native scheduler (default: auto — prefer systemd --user, "
                                 "fall back to cron)")
        parser.add_argument("--state-dir", type=Path,
                            help="durable schedules state (default: ~/.otto/schedules)")
        parser.add_argument("--unit-dir", type=Path,
                            help="systemd user unit directory (default: ~/.config/systemd/user)")
        if has_dry_run:
            parser.add_argument("--dry-run", action="store_true",
                                help="show the exact units/crontab line without installing")
        parser.add_argument("--json", action="store_true")

    schedule_add = schedule_commands.add_parser(
        "add", help="install one durable check-in, replacing an existing one of the same name")
    _schedule_args(schedule_add, name_required=True, has_dry_run=True)
    # `dest` is explicit: a bare `--command` would overwrite the top-level
    # `args.command` subcommand name and never reach this handler.
    schedule_add.add_argument("--command", dest="run_command", metavar="COMMAND",
                              required=True,
                              help="the exact command the timer runs (one line)")
    schedule_add.add_argument("--interval", default="3h",
                              help="whole count and unit: 15m, 1h, 3h, 1d (default: 3h)")
    schedule_add.add_argument("--working-dir", type=Path,
                              help="working directory for the run (default: the current one)")
    schedule_add.add_argument("--timeout", type=int,
                              help="TimeoutStartSec in seconds (default: 3600)")
    schedule_add.add_argument("--log-path", type=Path,
                              help="append log file (default: <state-dir>/logs/<name>.log)")
    schedule_add.add_argument("--lock-path", type=Path,
                              help="flock file (default: <state-dir>/locks/<name>.lock)")

    schedule_list = schedule_commands.add_parser(
        "list", help="recorded check-ins with their live native state beside them")
    _schedule_args(schedule_list)

    for name, help_text in (("enable", "re-enable one installed check-in"),
                            ("disable", "stop one check-in firing without removing it"),
                            ("remove", "uninstall one check-in and forget its record")):
        sub = schedule_commands.add_parser(name, help=help_text)
        _schedule_args(sub, name_required=True, has_dry_run=True)

    schedule_doctor = schedule_commands.add_parser(
        "doctor", help="read-only health read: backend, linger and every recorded check-in")
    _schedule_args(schedule_doctor)

    launch = commands.add_parser(
        "launch", help="launch a role: mint a pending appointment and deliver its brief",
        epilog=("Renders the four-layer role brief, mints one expiring appointment at "
                "the slot's current custody epoch, and hands the launch text to the chosen "
                "backend. The launched session claims it with `otto claim`. Bootstrap only: "
                "`otto launch` itself installs no schedule — the durable check-in is a separate, "
                "explicit `otto schedule add` (Linux/EC2 systemd --user or cron) or the "
                "workspace's central scheduler."))
    launch.add_argument("--role", required=True,
                        help="the role to launch: one the shipped ladder declares, or one "
                             "this workspace declares as [role.<id>] in its own otto.toml "
                             "(an undeclared role is refused, never rendered as another role's brief)")
    launch.add_argument("--target", required=True,
                        help="the object the role is accountable for: a release (lead) or a lane")
    launch.add_argument("--workspace", type=Path, default=None,
                        help="workspace root holding the brief's reference documents")
    launch.add_argument("--workspace-name", default=None,
                        help="the workspace's name in the appointment (default: the directory name)")
    launch.add_argument("--backend", default=None,
                        help="manual | local | aws-ec2 (alias aws), or a profile-declared plugin")
    launch.add_argument("--fallback", choices=("allow", "deny"), default=None,
                        help="'deny' refuses rather than falling back to local/manual")
    launch.add_argument("--profile", type=Path, default=None,
                        help="host profile (default: ~/.otto/host-profile.toml)")
    launch.add_argument("--state-dir", type=Path, default=None,
                        help="appointments and custody epochs (default: ~/.otto/launch)")
    launch.add_argument("--release", default=None, help="override the release scope")
    launch.add_argument("--lane", default=None, help="override the lane scope")
    launch.add_argument("--project", action="append", default=[], metavar="ID",
                        help="repeatable: a project in the lane scope")
    launch.add_argument("--task", default=None, metavar="CARD",
                        help="the card a worker/reviewer launch works: renders a "
                             "card-scoped brief from exactly one --project")
    launch.add_argument("--project-mode", action="append", default=[], metavar="ID=MODE",
                        help="repeatable: a project's dispatch_mode (manual|programmatic)")
    launch.add_argument("--lane-mode", choices=("manual", "programmatic"), default="manual",
                        help="the lane's dispatch_mode")
    launch.add_argument("--dispatcher-command", default=None,
                        help="the trusted dispatcher entrypoint a programmatic scope requires")
    launch.add_argument("--assignment", default=None, help="the assignment this role holds")
    launch.add_argument("--cadence", default=None, help="declare a check-in cadence (e.g. 3h)")
    launch.add_argument("--claimant", default=None,
                        help="pin the appointment to one claimant (default: any claimant)")
    launch.add_argument("--ttl-seconds", type=int, default=None,
                        help="how long the appointment stays redeemable")
    launch.add_argument("--route", default=None, help="model route letter (N|X|S|review)")
    launch.add_argument("--model", default=None, help="pin the exact model id")
    launch.add_argument("--board", default=None, help="the role's own board reference")
    launch.add_argument("--lead-board", default=None, help="the board escalations go to")
    launch.add_argument("--repo", default=None, help="owner/name, for the PR contract line")
    launch.add_argument("--test-cmd", default=None, help="the focused proof command")
    launch.add_argument("--focus", action="append", default=[],
                        help="repeatable: one never-slips focus for the lane")
    launch.add_argument("--owner-hold", action="append", default=[],
                        help="repeatable: an owner hold the role must never violate")
    launch.add_argument("--role-guidance", action="append", default=[],
                        help="repeatable: a guidance path the role reads first")
    launch.add_argument("--reference-doc", action="append", default=[], metavar="PATH",
                        help="repeatable: replace the discovered reference documents")
    launch.add_argument("--size", choices=("small", "medium", "large", "compute"),
                        default=None, help="EC2 instance size, mapped by the host profile")
    launch.add_argument("--host", default=None, help="an existing host id to reuse")
    launch.add_argument("--run-id", default=None, help="the run id rendered into the envelope")
    launch.add_argument("--dry-run", action="store_true",
                        help="plan the delivery without running or writing to a host")
    launch.add_argument("--json", action="store_true")

    claim = commands.add_parser(
        "claim", help="redeem a pending appointment into custody (fenced and idempotent)",
        epilog=("Verifies the appointment is unexpired, unpinned or yours, and still at the "
                "slot's live custody epoch — then bumps that epoch and records the holder. "
                "Re-redeeming as the same claimant returns the original receipt; a competing, "
                "expired or stale-epoch claim fails closed."))
    claim.add_argument("--appointment", required=True, help="the appointment id to redeem")
    claim.add_argument("--claimant", default=None,
                       help="the claiming identity (default: $OTTO_CLAIMANT, then $USER)")
    claim.add_argument("--state-dir", type=Path, default=None,
                       help="appointments and custody epochs (default: ~/.otto/launch)")
    claim.add_argument("--receipt-file", type=Path, default=None,
                       help="write the CLAIM markdown fragment here for posting")
    claim.add_argument("--json", action="store_true")

    appointments = commands.add_parser(
        "appointments",
        help="inspect role appointments: holder, custody, host and the next safe action",
        epilog=("Read-only. Joins the appointment records, the custody generation and independent "
                "host observations into one projection. Writes nothing, and makes no provider call "
                "unless --live is passed with an injected transport."))
    appointments_commands = appointments.add_subparsers(dest="appointments_command", required=True)

    def _appointments_args(parser):
        parser.add_argument("--state-dir", type=Path,
                            help="appointments and custody (default: ~/.otto/launch)")
        parser.add_argument("--workspace", type=Path,
                            help="workspace root holding the project records")
        parser.add_argument("--workspace-name",
                            help="the workspace name a launch would record (default: the directory name)")
        parser.add_argument("--project", action="append", default=[], metavar="ROLE@KIND:NAME",
                            help="repeatable: a declared role to show even with no appointment")
        parser.add_argument("--live", action="store_true",
                            help="read the provider inventory (default: offline, zero calls)")
        parser.add_argument("--json", action="store_true")
        return parser

    _appointments_args(appointments_commands.add_parser(
        "list", help="every appointment, plus any declared role"))
    _appointments_args(appointments_commands.add_parser(
        "inspect", help="one appointment, slot or declared role")).add_argument(
        "appointment", help="an appointment id, a slot (workspace::role::scope) or role@kind:name")

    routing = commands.add_parser(
        "routing",
        help="inspect and steer model allocation: status, overrides, windows and cooldowns",
        epilog=("Reads the workspace's model-routing.yaml, its optional "
                "model-allocation.yaml sidecar and the durable local allocation "
                "state. An owner override or credit window is a durable pin; a "
                "paused billing rail is skipped until it expires or is resumed."))
    routing_commands = routing.add_subparsers(dest="routing_command", required=True)

    routing_status = routing_commands.add_parser(
        "status", help="report the frozen selection for every route")
    routing_status.add_argument("--allocation", type=Path, default=None,
                                help="explicit model-allocation.yaml sidecar")
    _routing_args(routing_status, target=True, project=True)

    routing_override = routing_commands.add_parser(
        "override", help="pin one route to one rail, alias or model until it expires")
    routing_override.add_argument("route", help="the logical route to pin")
    routing_override.add_argument("target", help="a rail name, an alias or a model id")
    routing_override.add_argument("--for", dest="duration", default=None, metavar="DUR",
                                  help="lifetime, e.g. 30m, 2h, 1d")
    routing_override.add_argument("--until", default=None, metavar="ISO",
                                  help="absolute expiry (YYYY-MM-DDTHH:MM:SSZ)")
    routing_override.add_argument("--reason", default="", help="why this pin exists")
    _routing_args(routing_override, project=True)

    routing_prefer = routing_commands.add_parser(
        "prefer", help="open a bounded window preferring one target per route")
    routing_prefer.add_argument("window", help="the window's name")
    routing_prefer.add_argument("bindings", nargs="+", metavar="ROUTE=TARGET")
    routing_prefer.add_argument("--until", required=True, metavar="ISO",
                                help="absolute expiry (YYYY-MM-DDTHH:MM:SSZ)")
    routing_prefer.add_argument("--reason", default="", help="why this window exists")
    _routing_args(routing_prefer)

    routing_pause = routing_commands.add_parser(
        "pause", help="pause one billing rail until it expires or is resumed")
    routing_pause.add_argument("billing", help="the billing rail to pause")
    routing_pause.add_argument("--for", dest="duration", default=None, metavar="DUR",
                               help="lifetime, e.g. 6h, 1d")
    routing_pause.add_argument("--until", default=None, metavar="ISO",
                               help="absolute expiry (YYYY-MM-DDTHH:MM:SSZ)")
    routing_pause.add_argument("--reason", default="", help="why the rail is paused")
    _routing_args(routing_pause, routing=False)

    routing_resume = routing_commands.add_parser(
        "resume", help="clear one billing pause early")
    routing_resume.add_argument("billing", help="the billing rail to resume")
    _routing_args(routing_resume, routing=False)

    routing_clear = routing_commands.add_parser(
        "clear", help="drop one override, window or cooldown")
    routing_clear.add_argument("kind", choices=("override", "window", "cooldown",
                                                "project-override"))
    routing_clear.add_argument("key", help="the route, window or billing name")
    _routing_args(routing_clear, project=True)

    routing_record = routing_commands.add_parser(
        "record-outcome", help="record one run's observed outcome for a billing rail")
    routing_record.add_argument("--billing", required=True, help="the billing rail observed")
    routing_record.add_argument("--quota-exhausted", action="store_true",
                                help="the rail refused because its quota is exhausted")
    routing_record.add_argument("--requested", default=None, metavar="MODEL",
                                help="the model the run asked for")
    routing_record.add_argument("--observed", default=None, metavar="MODEL",
                                help="the model the run actually reported")
    routing_record.add_argument("--for", dest="duration", default=None, metavar="DUR",
                                help="cooldown length (default: 6h)")
    routing_record.add_argument("--reason", default=None, help="why the rail is paused")
    _routing_args(routing_record, routing=False)

    routing_switch = routing_commands.add_parser(
        "switch",
        help="compact a session on its current model, then pin the route to a new one")
    routing_switch.add_argument("--route", required=True,
                                help="the logical route to pin (the switch's subject)")
    routing_switch.add_argument("--project", default=None, metavar="SLUG",
                                help="narrow the pin to one project")
    routing_switch.add_argument("--lane", default=None,
                                help="record the lane this switch serves")
    routing_switch.add_argument("--owner", default=None,
                                help="record the owner this switch serves")
    routing_switch.add_argument("--to", required=True, metavar="MODEL|ROUTE",
                                help="the target: a rail name, an alias or a model id")
    routing_switch.add_argument("--session", type=Path, default=None,
                                help="an OMP session JSONL to compact before pinning")
    routing_switch.add_argument("--compact", dest="compact", action="store_true",
                                default=True,
                                help="compact the session on its current model first (default)")
    routing_switch.add_argument("--no-compact", dest="compact", action="store_false",
                                help="pin without compacting the session")
    routing_switch.add_argument("--reason", default="", help="why this switch exists")
    routing_switch.add_argument("--expires", default=None, metavar="ISO",
                                help="absolute expiry (YYYY-MM-DDTHH:MM:SSZ)")
    routing_switch.add_argument("--dry-run", action="store_true",
                                help="report the plan without compacting or pinning")
    _routing_args(routing_switch)

    routing_preview = routing_commands.add_parser(
        "preview",
        help="preview the routing change the selected template's next default makes",
        description="Show the effective routing table a workspace's next declared "
                    "default would produce: old versus new binding per route for each "
                    "host target with the source that won, the routes a change removes "
                    "or adds, a changed declared digest at an unchanged version, direct "
                    "edits since the last materialization and a masked billing "
                    "preference. Writes nothing; prints the token --expect applies.")
    _routing_change_args(routing_preview)

    routing_apply = routing_commands.add_parser(
        "apply",
        help="apply a reviewed routing change atomically (refuses a stale preview)",
        description="Apply the change a preview described, in one atomic write, and "
                    "record the bytes it replaces so `otto routing undo` restores them. "
                    "A plan made against other bytes, or against another declared "
                    "default, is refused before anything is written.")
    _routing_change_args(routing_apply)
    routing_apply.add_argument("--expect", metavar="TOKEN",
                               help="the reviewed preview token; the apply is refused "
                                    "if the plan has moved on since that preview")

    routing_undo = routing_commands.add_parser(
        "undo",
        help="restore the effective table recorded before the last applied change",
        description="Put back exactly the bytes the last applied routing change "
                    "replaced; re-running it once the document is already restored is a "
                    "clean no-op, and a document that has moved on since is refused.")
    routing_undo.add_argument("--workspace", type=Path, default=None,
                              help="workspace root holding model-routing.yaml")
    routing_undo.add_argument("--routing", type=Path, default=None,
                              help="explicit model-routing.yaml")
    routing_undo.add_argument("--json", action="store_true")

    session = commands.add_parser(
        "session", help="read-only task and session history lookup (SR-1)")
    session_commands = session.add_subparsers(dest="session_command", required=True)
    session_history = session_commands.add_parser(
        "history", help="resolve a board URL, run and task to a read-only history")
    session_history.add_argument(
        "--manifests", type=Path, required=True,
        help="directory of versioned archive manifests, or one JSON file")
    session_history.add_argument(
        "--usage", type=Path, help="private HB-5 usage store (JSONL)")
    session_history.add_argument(
        "--board", help="board/issue reference: a GitHub issue URL or owner/repo#number")
    session_history.add_argument("--run", help="run identity to resolve")
    session_history.add_argument("--task", help="task identity to resolve (exact or unique prefix)")
    session_history.add_argument("--json", action="store_true")
    session_tree = session_commands.add_parser(
        "tree", help="resolve a board URL, run and task to the agent tree and model history")
    session_tree.add_argument(
        "--manifests", type=Path, required=True,
        help="directory of versioned archive manifests, or one JSON file")
    session_tree.add_argument(
        "--usage", type=Path, help="private HB-5 usage store (JSONL)")
    session_tree.add_argument(
        "--board", help="board/issue reference: a GitHub issue URL or owner/repo#number")
    session_tree.add_argument("--run", help="run identity to resolve")
    session_tree.add_argument("--task", help="task identity to resolve (exact or unique prefix)")
    session_tree.add_argument(
        "--summary", action="store_true",
        help="print the redacted board summary instead of the operator tree")
    session_tree.add_argument("--json", action="store_true")

    transition = commands.add_parser("transition", help="validate and apply a named transition")
    transition.add_argument("--dry-run", action="store_true", help="show edits and posts without applying")
    transition.add_argument("name", help="registered transition name")
    transition.add_argument("arguments", nargs=argparse.REMAINDER,
                            help="transition arguments; use <name> --help for details")

    transitions_parser = commands.add_parser(
        "transitions", help="inspect declared transitions without running callbacks")
    transitions_subcommands = transitions_parser.add_subparsers(
        dest="transitions_command", required=True)
    transitions_list = transitions_subcommands.add_parser(
        "list", help="list declared transitions")
    transitions_show = transitions_subcommands.add_parser(
        "show", help="show one declared transition source")
    transitions_show.add_argument("name", help="declared transition name")

    pulse = commands.add_parser(
        "pulse", help="read output, flow, causes and effort for one scope, for one viewer")
    pulse.add_argument("scope", nargs="?",
                       help="workspace:, release:, lane:, project: or task:project/id; "
                            "`portfolio` reads every workspace a Hub lists")
    pulse.add_argument("--window", default=DEFAULT_PULSE_WINDOWS, type=_pulse_windows,
                       help="one duration or a comma-separated list, e.g. 30m, 24h, 7d "
                            f"or 1h,3h,24h (default {DEFAULT_PULSE_WINDOWS})")
    pulse.add_argument("--at", help="ISO window end; compare with the preceding window")
    pulse.add_argument("--for", dest="for_role", default=DEFAULT_PULSE_VIEWER, metavar="ROLE",
                       help="the role reading this pulse — owner, chairman, an initiative, release "
                            "or lane lead, a project manager or @login; asks of this role read "
                            f"NEEDS YOU and the rest read WAITING ON (default {DEFAULT_PULSE_VIEWER})")
    pulse.add_argument("--full", action="store_true",
                       help="drill into every row the compact layout folds away")
    pulse.add_argument("--interventions", action="store_true",
                       help="list every intervention in scope, most urgent first, with its proof "
                            "and link; --json already carries them")
    pulse.add_argument("--json", action="store_true")
    from ..pulse_review_cli import add_options
    add_options(pulse)

    from ..task_events_cli import add_command as add_task_events
    add_task_events(commands)
    _task_views_parser(commands)
    _task_admission_parser(commands)
    _task_queue_parser(commands)

    from ..wake import add_arguments as add_wake_arguments
    add_wake_arguments(commands)

    from ..runtime.lanes import add_accounting_arguments, add_arguments as add_lanes_arguments
    add_lanes_arguments(commands)
    # CA-2: ``otto accounting ingest-local`` / ``session-usage`` — registered from
    # this module because ``cli``'s one legal lazy edge into the runtime pack is
    # already ``otto.runtime.lanes`` (the P3-1 strata-DAG baseline).
    add_accounting_arguments(commands)

    schedules = commands.add_parser(
        "schedules",
        help="derive the fleet wake slot table from the lane briefs, read-only",
        epilog=("Reads each named lane brief's declared otto-schedule block and prints "
                "HB-3's slot-table shape (the `otto host schedule --slot-table` input). A "
                "lane is scheduled iff its brief reads a canonical State of `running`; an "
                "unreadable or ambiguous brief yields an empty table, never a guessed "
                "cadence. This verb installs nothing, wakes nothing and names no path."))
    schedules.add_argument("briefs", nargs="*", metavar="BRIEF",
                           help="a lane brief (Markdown); a glob is expanded here")
    schedules.add_argument("--default-check-in", default=None, metavar="DUR",
                           help="the cadence a running lane inherits when it declares none "
                                "(default: this workspace's [orchestration] check_in)")
    schedules.add_argument("--json", action="store_true")
    # CL-4a: `otto schedules export --format relay --out <path>` — the one
    # generated relay/wake projection, written from the declared bindings.
    schedules.add_argument("--format", choices=("relay",), default=None,
                           help="export format (only 'relay'); used with the 'export' verb")
    schedules.add_argument("--out", type=Path, default=None, metavar="PATH",
                           help="write the projection here (default: stdout)")

    adherence = commands.add_parser(
        "adherence",
        help="read the fail-loud per-tick adherence record, read-only",
        epilog=("Reads the record the supervisor appends to (one line per lane tick) "
                "and reports, for an independent grid of windows the caller names, "
                "whether each lane wrote exactly one valid record per window, carries "
                 "the prompt digests the rendered brief produces, and reports artifact "
                 "age separately. A missing, duplicated or gapped (lane, "
                 "window) reads MISSED; an unreadable record reads UNKNOWN. This verb "
                "installs nothing, wakes nothing and calls no model."))
    adherence.add_argument("--record", type=Path, default=None, metavar="PATH",
                           help="the adherence record (default: control/adherence.jsonl)")
    adherence.add_argument("--lane", action="append", default=None, metavar="NAME",
                           help="an expected lane; repeat for each (default: lanes found "
                                "in the record)")
    adherence.add_argument("--window-seconds", type=int, default=10800, metavar="SEC",
                           help="window width in seconds (default: 10800 = the 3h cadence)")
    adherence.add_argument("--windows", type=int, default=8, metavar="N",
                           help="how many trailing windows to check (default: 8)")
    adherence.add_argument("--artifact-windows", type=int, default=2, metavar="N",
                            help="windows without a new artifact before a stale warning "
                                "(default: 2; 0 disables the check)")
    adherence.add_argument("--now", default=None, metavar="ISO",
                           help="the instant to read the grid at (default: now)")
    adherence.add_argument("--json", action="store_true")

    from ..host_profile import add_arguments as add_host_profile_arguments
    add_host_profile_arguments(commands)

    for group, description, children in (
        ("views", "manage views", ("generate",)),
        ("skills", "manage skills", ("build", "check", "install")),
        ("pipeline", "inspect pipelines", ("list", "show")),
    ):
        group_parser = commands.add_parser(group, help=description)
        subcommands = group_parser.add_subparsers(dest="subcommand", required=True)
        for child in children:
            command = subcommands.add_parser(child)
            if group == "skills" and child == "install":
                command.add_argument("--out", dest="destination", type=Path,
                                     action="append", metavar="DIR",
                                     help="install skills into this directory (repeatable)")
                command.add_argument("--destination", dest="destination", type=Path,
                                     action="append", help=argparse.SUPPRESS)
                command.add_argument("--dry-run", action="store_true")
            if group == "pipeline" and child == "show":
                command.add_argument("pipeline")
                command.add_argument("record")

    _chat_parser(commands)

    return parser


def _chat_parser(commands) -> None:
    """Register ``otto chat``: the terminal's thin access to one Otto thread.

    Five verbs over the one thread contract -- never a second messaging
    subsystem. ``start`` and ``attach`` take the worker and coordinator seats;
    ``next`` is the cursor-based blocking read a terminal LLM polls one event at
    a time; ``take-over`` atomically fences the coordinator seat; ``directory``
    exports the generated Contact Directory the Hub app renders.
    """
    import os

    chat = commands.add_parser(
        "chat", help="terminal access to one Otto thread (thread, coordinator seat, directory)")
    subcommands = chat.add_subparsers(dest="chat_command", required=True)

    def _thread_args(parser, *, routes_default=True):
        parser.add_argument("--repo-id", type=int, required=True,
                            help="the repository's immutable numeric id")
        parser.add_argument("--issue", type=int, required=True, help="the thread's issue number")
        if routes_default:
            parser.add_argument("--routes", type=Path,
                                default=os.environ.get("OTTO_CHAT_ROUTES"),
                                help="a route projection JSON file (env OTTO_CHAT_ROUTES)")

    def _coordination_arg(parser):
        parser.add_argument("--coordination", type=Path,
                            default=os.environ.get("OTTO_CHAT_COORDINATION"),
                            help="the coordination document (env OTTO_CHAT_COORDINATION)")

    start = subcommands.add_parser("start", help="resolve the thread and take its worker seat")
    _thread_args(start)
    _coordination_arg(start)
    start.add_argument("--holder", required=True, help="the worker taking the seat")
    start.add_argument("--operation-id", help="the operation id (default: the holder)")
    start.add_argument("--json", action="store_true")

    attach = subcommands.add_parser("attach", help="take this terminal's coordinator seat")
    _thread_args(attach)
    _coordination_arg(attach)
    attach.add_argument("--holder", required=True, help="the coordinator taking the seat")
    attach.add_argument("--operation-id", help="the operation id (default: the holder)")
    attach.add_argument("--expected-generation", type=int,
                        help="the seat generation you read (default: the current one)")
    attach.add_argument("--json", action="store_true")

    nxt = subcommands.add_parser(
        "next", help="read the next event after a cursor, optionally blocking")
    _thread_args(nxt)
    nxt.add_argument("--comments", type=Path,
                     default=os.environ.get("OTTO_CHAT_COMMENTS"),
                     help="a comments JSON file, oldest first (env OTTO_CHAT_COMMENTS)")
    nxt.add_argument("--owner-id", type=int,
                     default=int(os.environ["OTTO_OWNER_ID"]) if os.environ.get("OTTO_OWNER_ID")
                     else None,
                     help="the verified owner's numeric id (env OTTO_OWNER_ID)")
    nxt.add_argument("--cursor", type=int, default=0, help="the last comment id already handled")
    nxt.add_argument("--cursor-file", type=Path,
                     default=os.environ.get("OTTO_CHAT_CURSOR"),
                     help="persist the last handled comment id here and resume from it "
                          "(env OTTO_CHAT_CURSOR)")
    nxt.add_argument("--wait", action="store_true", help="block until an actionable event arrives")
    nxt.add_argument("--timeout", type=float, default=0.0, help="how long --wait blocks, seconds")
    nxt.add_argument("--json", action="store_true")

    take = subcommands.add_parser("take-over", help="atomically fence the coordinator seat")
    _thread_args(take)
    _coordination_arg(take)
    take.add_argument("--holder", required=True, help="the coordinator taking the seat")
    take.add_argument("--operation-id", help="the operation id (default: the holder)")
    take.add_argument("--expected-generation", type=int, required=True,
                      help="the seat generation you read; the takeover fences it")
    take.add_argument("--json", action="store_true")

    directory = subcommands.add_parser(
        "directory", help="export the generated Contact Directory JSON contract")
    directory.add_argument("--assignments", type=Path,
                           help="accepted assignments JSON: [{role, holder, kind, parent, ...}]")
    directory.add_argument("--liveness", type=Path,
                           help="the relay's redacted liveness snapshot JSON")
    directory.add_argument("--out", type=Path, help="write the directory JSON here")
    directory.add_argument("--json", action="store_true")


def _routing_args(parser, *, routing: bool = True, target: bool = False,
                  project: bool = False) -> None:
    """The flags one ``otto routing`` subcommand accepts, in one place."""
    if routing:
        parser.add_argument("--workspace", type=Path, default=None,
                            help="workspace root holding model-routing.yaml")
        parser.add_argument("--routing", type=Path, default=None,
                            help="explicit model-routing.yaml")
    if target:
        parser.add_argument("--target", choices=("local", "ec2"), default="local",
                            help="the host the selection is made for")
    if project:
        parser.add_argument("--project", default=None, metavar="SLUG",
                            help="narrow the override or selection to one project")
    state = parser.add_mutually_exclusive_group()
    state.add_argument("--state-dir", type=Path, default=None, metavar="DIR",
                       help="allocation state directory (resolves <DIR>/state.json; "
                            "default: ~/.local/state/otto-routing)")
    state.add_argument("--state", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true")


def _routing_change_args(parser) -> None:
    """The flags ``otto routing preview``/``apply`` share: the candidate default and intent."""
    from ..runtime.routing import INTENTS

    _routing_args(parser, target=False, project=True)
    parser.add_argument("--allocation", type=Path, default=None,
                        help="explicit model-allocation.yaml sidecar")
    parser.add_argument("--template", metavar="NAME",
                        help="the organisation template whose declared default is the "
                             "candidate (default: the workspace's own [organisation] pin)")
    parser.add_argument("--candidate", type=Path, metavar="PACK_DIR",
                        help="a candidate pack tree: the default it declares stands in for "
                             "the installed bytes, so a pin move can be previewed first")
    parser.add_argument("--intent", choices=INTENTS, default=None,
                        help="the workspace's intent: inherit the new default, keep named "
                             "fields, or keep a complete standalone table (default: what "
                             "the document already records)")
    parser.add_argument("--explicit", action="append", default=[], metavar="PATH=VALUE",
                        help="one field the workspace keeps for itself, e.g. "
                             "routes.S.model=astra; repeatable")
    parser.add_argument("--target", action="append", choices=("local", "ec2"), default=None,
                        metavar="TARGET",
                        help="report this host target (repeatable; default: local and ec2)")


def _task_views_parser(parser):
    """Register `otto task ready|flow|pulse` (TD-4 dispatch views)."""
    task = parser.add_parser("task", help="dispatch task views over the one snapshot")
    subcommands = task.add_subparsers(dest="task_command", required=True)
    for name, help_text in (("ready", "card-check readiness rows with a fix per failing row"),
                            ("flow", "held by state, capacity and accepted durations"),
                            ("pulse", "the Lead's headline: lane states, cards and silent repos")):
        sub = subcommands.add_parser(name, help=help_text)
        sub.add_argument("scope", nargs="?",
                         help="canonical scope (workspace:, release:, lane: or project:)")
        sub.add_argument("--window-seconds", type=int, default=3 * 3600,
                         help="pulse/flow window length (default 10800)")
        sub.add_argument("--at", help="window end as an ISO UTC instant (default snapshot time)")
        sub.add_argument("--json", action="store_true", help="print structured JSON")
    pulse = subcommands.choices["pulse"]
    pulse.add_argument("--hours", type=float, default=None,
                       help="window length in hours; overrides --window-seconds")
    pulse.add_argument("--full", action="store_true",
                       help="print the full event dump instead of the headline")
    return task


def _task_admission_parser(commands):
    """Add the TD-2b preview flag to TD-4's existing ready parser."""
    task = commands.choices["task"]
    children = next(action for action in task._actions
                    if isinstance(action, argparse._SubParsersAction))
    children.choices["ready"].add_argument(
        "--free", action="store_true", help="preview admission under current slot and capacity limits")


def _task_queue_parser(parser):
    """Register `otto task queue` beside TD-4's read commands (TD-6b).

    Accepts the top-level parser or its command subparsers action (the
    form `_parser` passes, matching `_task_views_parser`'s call site).
    """
    if isinstance(parser, argparse._SubParsersAction):
        task = parser.choices["task"]
    else:
        subparsers = next(action for action in parser._actions
                          if isinstance(action, argparse._SubParsersAction))
        task = subparsers.choices["task"]
    task_subparsers = next(action for action in task._actions
                           if isinstance(action, argparse._SubParsersAction))
    queue = task_subparsers.add_parser(
        "queue", help="role queues: one owning role per open obligation, escalations labelled")
    queue.add_argument("scope", nargs="?",
                       help="canonical scope (workspace:, release:, lane: or project:)")
    queue.add_argument("--owed-by", dest="owed_by",
                       help="narrow to this owning role (its escalations included)")
    queue.add_argument("--window-seconds", type=int, default=3 * 3600,
                       help="pulse window length behind the flags (default 10800)")
    queue.add_argument("--at", help="observation instant as ISO UTC (default snapshot time)")
    queue.add_argument("--json", action="store_true", help="print structured JSON")
    return queue


#: The windows a bare ``otto pulse`` reads, coarsest last. One read serves every
#: zoom, so a single default shows the last hour's motion beside the day's.
DEFAULT_PULSE_WINDOWS = "1h,3h,24h"

#: The role a bare ``otto pulse`` is rendered for; ``--for`` names another.
DEFAULT_PULSE_VIEWER = "owner"


def _pulse_windows(text: str) -> tuple[str, ...]:
    """Parse and validate one duration or a comma-separated list of them.

    Every token is checked here, at parse time, so an invalid window is refused
    before the workspace is loaded and before a single network read is spent.
    """
    from ..pulse import duration

    tokens = tuple(token.strip() for token in text.split(","))
    if not tokens or any(not token for token in tokens):
        raise argparse.ArgumentTypeError(
            "expected a comma-separated list of durations such as 1h,3h,24h")
    for token in tokens:
        try:
            duration(token)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"invalid window {token!r}: {exc}") from exc
    return tokens


def _comms_lifecycle_args(parser):
    """The shared arguments for ``comms ack``/``comms resolve`` (CL-3)."""
    parser.add_argument("message_id", metavar="ID", help="the stable message id")
    parser.add_argument("--repo", required=True, help="authorized owner/name")
    parser.add_argument("--issue", type=int, required=True,
                        help="authorized board root issue")
    parser.add_argument("--run", required=True, help="authorized run in the envelope")
    parser.add_argument("--session", required=True,
                        help="the addressed session; authenticates the move")
    parser.add_argument("--state-dir", type=Path, required=True,
                        help="the state dir holding hosts.json")
    parser.add_argument("--json", action="store_true")
