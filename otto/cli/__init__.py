"""Command-line entry point for Otto.

P3-2 tore the former 5,000-line ``otto/cli.py`` into this ``otto/cli/`` package:
the facade here keeps ``main``, ``console`` and ``_parser`` (the console script
and every test still import exactly these), while the per-noun handlers live in
thin sibling modules (``graph``, ``contract``, ``docs``, ``broker``, ``gh``, …)
that import nothing from ``otto`` — the facade injects the engine and the one
output emitter (``otto.cli.emitter``). ``python -m otto.cli`` runs
``otto/cli/__main__.py``, which shares the one exit helper ``otto.exits``.
"""

import argparse
from dataclasses import asdict
import inspect
from pathlib import Path
import sys
import subprocess
import re
import json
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
from ..templates import (ALLOCATION_EXAMPLE, ORGANISATION_CATALOGUE, PACKAGE_ROOT,
                        allocation_example, create_project, organisation_selection,
                        workspace_files)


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


class _PackScopedParser(argparse.ArgumentParser):
    """The root parser whose ``--help`` reflects the workspace's selected packs.

    P3-2 reads the *effective selection inventory* PK-S already composes
    (``otto.inventory``, reached through ``otto.pack_cli.compose_workspace``) —
    never a second selector — and appends the selected packs to ``--help``. So a
    marketing workspace shows its own packs and nothing it did not select, and
    the section is read by file only: no host, no network. A missing or
    unreadable workspace, or a pack that refuses to compose, simply omits the
    section, so ``--help`` keeps working outside a workspace.
    """

    def format_help(self) -> str:
        text = super().format_help()
        # ``add_subparsers`` propagates this parser class, so only the root
        # parser — which declares ``--root`` — carries the pack section; a
        # subparser's ``root`` default is ``None``.
        root = self.get_default("root")
        section = _selected_packs_section(root) if root is not None else ""
        return f"{text}\n{section}" if section else text


def _selected_packs_section(root) -> str:
    """The selected-packs block for ``otto --help``, or ``""`` when there is none."""
    try:
        workspace = load_workspace(root, validate_registrations=False)
    except (OSError, ValueError, RuntimeError):
        return ""
    declarations = getattr(workspace.config, "packs", ())
    if not declarations:
        return ""
    try:
        selected = compose_workspace(workspace, package_root=PACKAGE_ROOT).inventory.packs()
        rows = [f"  {ref.id} ({ref.origin}, {ref.version})" for ref in selected]
    except (OSError, ValueError, RuntimeError):
        rows = [f"  {pack.id} ({pack.origin})" for pack in declarations]
    return "selected packs (via the one PK-S inventory):\n" + "\n".join(rows)


def _parser() -> argparse.ArgumentParser:
    parser = _PackScopedParser(
        prog="otto",
        description="An importable framework for Markdown-first organisations.",
        epilog=(
            "Commands: plan, today, work, new, settings, upgrade, list, check, views generate, skills build, "
            "skills check, skills install, pipeline list, pipeline show, guidance list, guidance show, "
            "workstreams, broker schema, broker verify, wake-role, lanes, schedules, adherence, host-profile, agent-test, calibrate, transition, launch, claim, routing, gh read, gh checks, "
            "graph resolve, graph capture, packs check."
        ),
    )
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
    agent_tests.add_arguments(agent_test)

    calibrate = commands.add_parser(
        "calibrate",
        help="calibrate the agent arms against a task corpus, blind and deterministic")
    from ..calibration import cli as calibration_cli
    calibration_cli.add_arguments(calibrate)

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

    board_post = board_commands.add_parser(
        "post", help="post or reconcile one checked message by its stable message_id",
        epilog=("Requires OTTO_BOARD_SEND_STORE (one absolute authoritative SQLite database "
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
                "GitHub call; the first create needs OTTO_BOARD_SEND_STORE and "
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
        epilog=("Requires OTTO_BOARD_SEND_STORE and OTTO_BOARD_POSTER. Preserves segment, "
                "message, and sends rows intact; refuses if a continuation link exists."))
    board_repair_root.add_argument("--repo", required=True, help="owner/name of the board repository")
    board_repair_root.add_argument("--issue", type=int, required=True, help="root board issue number")
    board_repair_root.add_argument("--run",
                                   help="optional expected canonical run to verify against the root issue")
    board_repair_root.add_argument("--dry-run", action="store_true",
                                   help="inspect and report the planned repair without modifying SQLite")
    board_repair_root.add_argument("--json", action="store_true")

    board_reset_reserved = board_commands.add_parser(
        "reset-reserved",
        help="clear one orphaned pre-attempt reserved row in the board send store",
        epilog=("Requires OTTO_BOARD_SEND_STORE and OTTO_BOARD_POSTER. Fail-closed: refuses "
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
    from ..packs.boards.health import add_arguments as add_health_arguments
    add_health_arguments(board_health)

    board_outstanding = board_commands.add_parser(
        "outstanding", help="outstanding mail for one assignment (OC-3, read-only)")
    from ..packs.boards.correspondence import add_arguments as add_outstanding_arguments
    add_outstanding_arguments(board_outstanding)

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
        epilog=("Requires OTTO_BOARD_SEND_STORE and OTTO_BOARD_POSTER like any board write. "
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
                        choices=("lead", "orchestrator", "manager", "worker", "reviewer"))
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
    pulse.add_argument("--json", action="store_true")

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
    """The coordination authority the terminal writes through."""
    from ..runtime.github_authority import FileCoordinationRef, GitHubBackedAuthority

    if args.coordination is None:
        raise ValueError("otto chat needs --coordination (or OTTO_CHAT_COORDINATION)")
    return GitHubBackedAuthority(FileCoordinationRef(args.coordination))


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
                sys.stdout.write(payload)
            else:
                sys.stdout.write(directory_mod.render_directory(document))
            return 0

        if args.chat_command == "next":
            from ..runtime import quick_chat
            from ..runtime.quick_chat import read_next

            if args.owner_id is None:
                raise ValueError("otto chat next needs --owner-id (or OTTO_OWNER_ID)")
            binding = _chat_binding(args)
            comments = (_read_json_file(args.comments, what="comments")
                        if args.comments else [])

            class _FileReader:
                """A comments file read *for one thread only*.

                The file is a projection of one thread's comments, but it is the
                reader that must honour ``repository``/``issue``: a row naming a
                different repository or issue is dropped here rather than folded
                into this thread's transcript, so two threads can never bleed
                into one another.  Rows that name no thread at all are dropped as
                well -- a comment whose thread cannot be read is never assumed to
                belong to this one.
                """

                def comments_after(self, *, repository, issue, after_id):
                    scoped = quick_chat.scope_comments(
                        comments, repository=repository, issue=issue)
                    return [row for row in scoped
                            if int(row.get("comment_id") or 0) > after_id]

            event = read_next(_FileReader(), binding=binding, owner_id=args.owner_id,
                              cursor=args.cursor, wait=args.wait, timeout=args.timeout)
            if event is None:
                if args.json:
                    emitter.out(json.dumps({"event": None}))
                return 1
            emitter.out(json.dumps({"event": event.to_dict()}, sort_keys=True)
                  if args.json else f"{event.kind} {event.comment_id} {event.author}: {event.body}")
            return 0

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
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        emitter.err(f"otto chat: {exc}")
        return 1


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


# Setup owns only local file effects. It deliberately does not resolve a
# delivery's current custody, grant owner GO, install a package or change
# repository settings. Callers must supply their actual authorized context.
_OTTO_REPOSITORY = "https://github.com/banodoco/otto"


def _setup_hash(content: bytes) -> str:
    from hashlib import sha256
    return sha256(content).hexdigest()


def _setup_root(path: Path) -> Path:
    path = path.absolute()
    resolved = path.resolve()
    # macOS exposes temporary directories through /var, a system alias for
    # /private/var. Accept that one exact prefix rewrite while continuing to
    # reject caller supplied symlink traversal anywhere else in the path.
    var_alias = (
        path.parts[1:2] == ("var",)
        and Path("/var").is_symlink()
        and Path("/var").resolve() == Path("/private/var")
        and resolved == Path("/private").joinpath(*path.parts[1:])
    )
    if (resolved != path and not var_alias) or any(
        p.is_symlink() and not (var_alias and p == Path("/var"))
        for p in (path, *path.parents)
    ):
        raise ValueError(f"setup root must not traverse symlinks or '..': {path}")
    return resolved if var_alias else path


def _setup_path(root: Path, relative: str) -> Path:
    from pathlib import PurePosixPath
    path = PurePosixPath(relative)
    if (not path.parts or path.is_absolute() or path.as_posix() != relative
            or any(p in (".", "..", ".git") for p in path.parts)
            or "\\" in relative or any(ord(c) < 32 for c in relative)):
        raise ValueError(f"unsafe setup path: {relative!r}")
    target = root.joinpath(*path.parts)
    for parent in target.parents:
        if parent == root:
            break
        if (parent.is_symlink() or (parent.exists() and not parent.is_dir())
                or (parent / ".git").exists() or (parent / ".git").is_symlink()):
            raise ValueError(f"foreign setup parent: {parent}")
    return target


def _setup_protected(relative: str, protected_paths: tuple[str, ...] = ()) -> bool:
    """Conservative path names, not secret detection; never inspect content."""
    from pathlib import PurePosixPath
    parts = tuple(p.casefold() for p in PurePosixPath(relative).parts)
    for protected in protected_paths:
        prefix = tuple(p.casefold() for p in PurePosixPath(protected).parts)
        if parts[:len(prefix)] == prefix:
            return True
    for part in parts:
        if (part == ".env" or part.startswith(".env.") or part == ".envrc"
                or part in {".codex", ".ssh", ".aws", ".gnupg", ".git-credentials",
                            ".netrc", ".npmrc", ".pypirc", "auth.json"}
                or part.endswith((".key", ".pem", ".p12", ".pfx"))):
            return True
        stem = part.lstrip(".").split(".", 1)[0]
        if (re.search(r"(?:^|[-_])(?:credentials?|tokens?|secrets?)$", stem)
                or stem in {"api-key", "api_key", "id_rsa", "id_ed25519"}):
            return True
    return False


def _setup_protected_paths(root: Path, paths) -> tuple[str, ...]:
    """Bind caller-declared additional paths before observing the workspace."""
    protected = tuple(sorted(set(paths)))
    for relative in protected:
        target = _setup_path(root, relative)
        # The package fingerprint is a separate trusted input and cannot omit
        # selected resources while still attesting to the complete package.
        for folder in (Path(__file__).resolve().parent.parent,
                       PACKAGE_ROOT / "guidance", PACKAGE_ROOT / "templates"):
            folder = folder.resolve()
            if target.is_relative_to(folder) or folder.is_relative_to(target):
                raise ValueError(f"protected path overlaps setup package resources: {relative}")
    return protected


def _setup_protected_input(root: Path, path: Path, protected_paths: tuple[str, ...]) -> bool:
    # Check both the supplied name and resolved target before reading an
    # explicitly selected input (including a context-file symlink).
    for candidate in (path.absolute(), path.resolve()):
        relative = candidate.relative_to(root) if candidate.is_relative_to(root) else candidate
        if _setup_protected(relative.as_posix(), protected_paths):
            return True
    return False


def _setup_observe(path: Path) -> dict | None:
    import os
    import stat
    try:
        initial = path.lstat()
    except FileNotFoundError:
        return None
    mode = initial.st_mode
    if stat.S_ISLNK(mode):
        return {"kind": "symlink", "sha256": _setup_hash(os.fsencode(os.readlink(path)))}
    if stat.S_ISREG(mode):
        # Do not follow a link swapped in between the initial observation
        # and the read. The caller still owns cooperative filesystem custody.
        if not hasattr(os, "O_NOFOLLOW"):
            raise ValueError("safe setup observation requires no-follow file access")
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as stream:
            observed = os.fstat(stream.fileno())
            if (not stat.S_ISREG(observed.st_mode)
                    or (initial.st_dev, initial.st_ino) != (observed.st_dev, observed.st_ino)):
                raise ValueError(f"setup file changed during observation: {path}")
            content = stream.read()
            final = os.fstat(stream.fileno())
            if (observed.st_size, observed.st_mtime_ns, observed.st_mode) != (
                    final.st_size, final.st_mtime_ns, final.st_mode):
                raise ValueError(f"setup file changed during observation: {path}")
        return {"kind": "file", "sha256": _setup_hash(content),
                "mode": stat.S_IMODE(observed.st_mode), "executable": bool(observed.st_mode & 0o111)}
    return {"kind": "directory" if stat.S_ISDIR(mode) else "foreign"}


def _setup_desired(content: bytes | str) -> dict:
    import os
    if isinstance(content, str):
        return {"kind": "symlink", "sha256": _setup_hash(os.fsencode(content))}
    return {"kind": "file", "sha256": _setup_hash(content), "mode": 0o644, "executable": False}


def _setup_git(root: Path, *args, optional=False, raw=False) -> str:
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                                text=True, check=False)
    except FileNotFoundError:
        if optional:
            return ""
        raise
    if result.returncode:
        if optional:
            return ""
        raise ValueError(f"cannot observe repository ({' '.join(args)}): {result.stderr.strip()}")
    return result.stdout if raw else result.stdout.strip()


def _setup_source(root: Path, protected_paths: tuple[str, ...] = ()) -> tuple[dict, dict]:
    """Observe ordinary tracked and non-ignored untracked paths, not protected bytes."""
    if Path(_setup_git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("setup requires the actual Git repository root")
    head = _setup_git(root, "rev-parse", "--verify", "HEAD", optional=True)
    origin = _setup_git(root, "config", "--get", "remote.origin.url", optional=True)
    identity = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                            r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?", origin)
    # Never echo an arbitrary remote URL: it may contain credentials.
    source = {"head": head or None,
              "origin_identity": identity.group(1) if identity else None,
              "tree": _setup_git(root, "rev-parse", "HEAD^{tree}") if head else None,
              "ref": _setup_git(root, "symbolic-ref", "-q", "HEAD", optional=True) or None,
              "index_sha256": _setup_hash(_setup_git(root, "ls-files", "-z", "--stage",
                                                    raw=True).encode("utf-8")),
              "scope": ("tracked and non-ignored untracked ordinary paths; protected contents excluded; "
                        "Git identities are metadata, not protected-byte verification; "
                        "remote and other-host custody unverified"),
              "unobserved_protected_paths": []}
    paths = _setup_git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", raw=True)
    observed = {}
    for relative in sorted(set(paths.split("\0")) - {""}):
        if _setup_protected(relative, protected_paths):
            source["unobserved_protected_paths"].append(relative)
            continue
        observed[relative] = _setup_observe(_setup_path(root, relative))
    return source, observed


def _verify_release_pin(commit: str, tag: str) -> None:
    """Compare the complete exact tag ref (peeled when annotated) before use."""
    if (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit)
            or not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", tag)):
        raise ValueError("setup requires an exact 40-hex Otto commit and a simple release tag")
    ref = f"refs/tags/{tag}"
    result = subprocess.run(["git", "ls-remote", "--tags", _OTTO_REPOSITORY,
                             ref, ref + "^{}"], capture_output=True, text=True, check=True)
    refs = {}
    for line in result.stdout.splitlines():
        sha, name = line.split("\t")
        if (name not in (ref, ref + "^{}") or name in refs
                or not re.fullmatch(r"[0-9a-f]{40}", sha)):
            raise ValueError("ambiguous Otto release tag evidence")
        refs[name] = sha
    if ref not in refs or refs.get(ref + "^{}", refs[ref]) != commit:
        raise ValueError(f"incorrect Otto release pin: {tag} does not resolve to {commit}")


def _setup_package(pin: dict | None = None, *, candidate: bool = True) -> dict:
    """A version/creation marker never proves a release commit."""
    from importlib.metadata import PackageNotFoundError, distribution
    from .. import __file__ as module_file
    module = Path(module_file).resolve()
    # Fingerprint the actual code and package assets used for this proposal,
    # including candidate changes not represented by the package version.
    resources = {}
    for folder in (module.parent, PACKAGE_ROOT / "guidance", PACKAGE_ROOT / "templates"):
        for path in sorted(folder.rglob("*")):
            if (path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts
                    and path.suffix != ".pyc"):
                if _setup_protected(path.relative_to(folder).as_posix()):
                    raise ValueError("protected path in setup package resources; cannot fingerprint safely")
                resources[str(path)] = _setup_hash(path.read_bytes())
    checkout = _setup_git(module.parent, "rev-parse", "--show-toplevel", optional=True)
    source = None
    if checkout and Path(checkout) / "otto/__init__.py" == module:
        source_root = Path(checkout)
        head = _setup_git(source_root, "rev-parse", "--verify", "HEAD", optional=True)
        source = {"head": head or None,
                  "tree": _setup_git(source_root, "rev-parse", "HEAD^{tree}") if head else None,
                  "note": "resource digest binds current bytes, which may differ from the committed tree"}
    evidence = {"version": __version__, "import_origin": str(module),
                "module_sha256": _setup_hash(module.read_bytes()),
                "resources_sha256": _setup_hash(json.dumps(resources, sort_keys=True).encode("utf-8")),
                "source_checkout": source,
                "declared_pin": pin, "verified_tag_commit": None,
                "installed_vcs_commit": None, "distribution_record_sha256": None,
                "artifact_sha256": None, "qualification": "candidate"}
    if pin is not None:
        commit, tag = pin.get("commit"), pin.get("tag")
        if tag is None:
            # A commit-only declaration is an explicitly unqualified local pin —
            # an observed installed commit, never a release. A release or CI
            # claim still demands the tagged form, enforced by ``candidate``
            # here and by the caller's CI pin check.
            if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
                raise ValueError("setup requires an exact 40-hex Otto commit")
            if not candidate:
                raise ValueError("verified release install requires a tagged Otto pin")
        else:
            _verify_release_pin(commit, tag)
            evidence["verified_tag_commit"] = commit
    try:
        dist = distribution("banodoco-otto")
        if (Path(dist.locate_file("otto/__init__.py")).resolve() == module
                and dist.version == __version__):
            record = dist.read_text("RECORD")
            if record:
                evidence["distribution_record_sha256"] = _setup_hash(record.encode("utf-8"))
            direct = json.loads(dist.read_text("direct_url.json") or "{}")
            vcs = direct.get("vcs_info", {})
            if (record and direct.get("url") in (_OTTO_REPOSITORY, _OTTO_REPOSITORY + ".git")
                    and not direct.get("dir_info", {}).get("editable") and vcs.get("vcs") == "git"):
                evidence["installed_vcs_commit"] = vcs.get("commit_id")
    except PackageNotFoundError:
        pass
    if pin and evidence["verified_tag_commit"] and evidence["installed_vcs_commit"] == pin["commit"]:
        evidence["qualification"] = "tag-and-installed-vcs-match"
    elif not candidate:
        raise ValueError("verified release install required; current package is an unqualified candidate")
    return evidence


def preview_setup(repo_root: Path, workspace_root: Path, files: dict[str, bytes | str],
                  *, owner: str | None, intake: str | None, package: dict,
                  context: dict | None = None, fresh: bool = False,
                  reviewed_updates: dict[str, dict] | None = None,
                  protected_paths: tuple[str, ...] = ()) -> dict:
    """One local preview boundary for starter and consuming setup composers.

    Files are repository-relative exact desired bytes (generated starter links
    only for fresh creation). No arbitrary update or deletion is inferred from
    an owner's name, matching bytes, a declaration or supplied custody evidence.
    A consumer may explicitly request an owned update by supplying its exact
    reviewed before identity, owner record and authority receipt reference.
    The actual owner/custody confirmation remains with that consumer.
    Protected names and caller-declared paths/subtrees are never observed as
    workspace contents. This is not perfect secret detection; callers must
    declare other sensitive paths, keep credentials out of trusted package
    inputs and Git control metadata, or refrain from setup.
    """
    repo_root, workspace_root = _setup_root(repo_root), _setup_root(workspace_root)
    if not workspace_root.is_relative_to(repo_root):
        raise ValueError("workspace must be within its repository root")
    protected_paths = _setup_protected_paths(repo_root, protected_paths)
    for relative in files:
        if _setup_protected(relative, protected_paths):
            raise ValueError(f"protected setup target: {relative}")
    if not fresh:
        for reference in (owner, intake):
            if reference is not None:
                target = _setup_path(workspace_root, reference.split("#", 1)[0])
                if _setup_protected_input(repo_root, target, protected_paths):
                    raise ValueError(f"protected setup owner/intake reference: {reference}")
        if _setup_protected_input(repo_root, workspace_root / "otto.toml", protected_paths):
            raise ValueError("protected setup workspace declaration")
    if fresh:
        if repo_root == workspace_root and not repo_root.parent.is_dir():
            raise ValueError("fresh standalone workspace requires an existing parent directory")
        if workspace_root.exists() or workspace_root.is_symlink():
            raise ValueError(f"workspace destination already exists: {workspace_root}")
        if repo_root == workspace_root:
            source, observed = {"head": None, "tree": None, "ref": None,
                                "scope": "new workspace; no repository identity yet"}, {}
        else:
            source, observed = _setup_source(repo_root, protected_paths)
    else:
        if not workspace_root.is_dir() or not (workspace_root / "otto.toml").is_file():
            raise ValueError("setup adoption requires an existing workspace declaration")
        if not owner or not intake:
            raise ValueError("populated setup requires the actual owner and intake record references")
        if Path(_setup_git(workspace_root, "rev-parse", "--show-toplevel")).resolve() != repo_root:
            raise ValueError("workspace is in a different Git repository")
        source, observed = _setup_source(repo_root, protected_paths)
    # Do not let a caller-supplied package dictionary attest stale or
    # fabricated local package evidence; re-observe the actual package.
    if _setup_package(package.get("declared_pin"), candidate=True) != package:
        raise ValueError("setup package evidence has changed or is not the observed package")
    updates = reviewed_updates or {}
    if set(updates) - set(files) or (fresh and updates):
        raise ValueError("reviewed updates must be selected populated setup targets")
    effects, refusals = [], []
    for relative in files:
        target = _setup_path(repo_root, relative)
        if any(parent.relative_to(repo_root).as_posix() in files
               for parent in target.parents if parent.is_relative_to(repo_root)):
            raise ValueError(f"overlapping setup destinations: {relative}")
    for relative, content in sorted(files.items()):
        if not fresh and isinstance(content, str):
            raise ValueError("adoption accepts regular file bytes only")
        target = _setup_path(repo_root, relative)
        before, after = _setup_observe(target), _setup_desired(content)
        reviewed = updates.get(relative)
        if reviewed is not None:
            if (not isinstance(reviewed, dict) or set(reviewed) != {"before", "owner", "authority"}
                    or not isinstance(reviewed["before"], dict)
                    or reviewed["before"].get("kind") != "file"
                    or reviewed["before"].get("executable") is not False
                    or not isinstance(reviewed["before"].get("mode"), int)
                    or reviewed["before"]["mode"] & ~0o666
                    or not isinstance(reviewed["owner"], str) or not reviewed["owner"].strip()
                    or not isinstance(reviewed["authority"], str) or not reviewed["authority"].strip()):
                raise ValueError(f"reviewed update requires exact non-executable file identity, owner and authority: {relative}")
            after["mode"] = reviewed["before"]["mode"]
            state = ("unchanged" if before == after else
                     "update" if before == reviewed["before"] else "refused")
        else:
            state = "create" if before is None else "unchanged" if before == after else "refused"
        if state == "refused":
            refusals.append(f"foreign or changed destination: {relative}; preserve and resolve with its owner")
        effects.append({"path": relative, "owner": reviewed["owner"] if reviewed else owner,
                        "authority": reviewed["authority"] if reviewed else None,
                        "reviewed_before": reviewed["before"] if reviewed else None,
                        "before": before, "after": after, "state": state})
    # The caller supplies canonical references and fresh accepted custody
    # evidence. Echo and bind them; never invent their validation or ownership.
    references = {}
    if not fresh:
        for reference in (owner, intake):
            if reference is not None:
                target = _setup_path(workspace_root, reference.split("#", 1)[0])
                identity = _setup_observe(target)
                if not identity or identity["kind"] != "file":
                    raise ValueError(f"owner/intake must name an existing regular record: {reference}")
                references[reference] = identity
    directories = set()
    for effect in effects:
        if effect["state"] == "create":
            target = _setup_path(repo_root, effect["path"])
            directories.update(p.relative_to(repo_root).as_posix() for p in target.parents
                               if p != repo_root and p.is_relative_to(repo_root) and not p.exists())
    proposed = {"operation": "fresh" if fresh else "adopt", "repository_root": str(repo_root),
                "workspace_root": str(workspace_root), "source": source, "package": package,
                "owner_record": owner, "intake_record": intake, "record_identities": references,
                "context": context or {},
                "protected_paths": list(protected_paths),
                "effects": effects, "planned_directories": sorted(directories),
                "preserved": {p: v for p, v in observed.items() if p not in files},
                "refusals": refusals,
                "rollback": ("no automatic undo; inspect actual results, remove only reviewed unchanged creations "
                             "or restore retained reviewed prior bytes only while the result still matches"),
                "claims_left": ["owner GO and current custody require their governing decision and receiver",
                                "no live installation, publication, enrollment or external settings effected",
                                "release qualification and full artifact digest are not established",
                                "protected paths are not read or hashed; their content preservation and custody "
                                "are unverified. Name-based exclusions are not perfect secret detection; "
                                "declare other sensitive paths before setup or do not run it"]}
    proposed["preview_id"] = _setup_hash(json.dumps(proposed, sort_keys=True,
                                                    separators=(",", ":")).encode("utf-8"))
    return proposed


def _setup_create(root: Path, relative: str, content: bytes | str) -> None:
    """Publish a complete file exclusively; never replace even equal bytes."""
    import os
    import tempfile
    path = _setup_path(root, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = _setup_path(root, relative)
    if isinstance(content, str):
        path.symlink_to(content)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            pending.write(content)
            pending.close()
            os.chmod(temporary, 0o644)
            os.link(temporary, path)  # EEXIST, including symlinks, never replaces.
        finally:
            temporary.unlink(missing_ok=True)


def _setup_update(root: Path, relative: str, content: bytes, before: dict) -> None:
    """An explicitly reviewed file replacement under caller-confirmed custody.

    Recheck the exact regular-file identity immediately before publication.
    This is not a lock against another independent or hostile writer.
    """
    import os
    import tempfile
    path = _setup_path(root, relative)
    if _setup_observe(path) != before:
        raise ValueError(f"reviewed update changed before application: {relative}")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            pending.write(content)
            pending.close()
            os.chmod(temporary, before["mode"])
            path = _setup_path(root, relative)
            if _setup_observe(path) != before:
                raise ValueError(f"reviewed update changed before publication: {relative}")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def apply_setup(repo_root: Path, workspace_root: Path, files: dict[str, bytes | str],
                *, preview_id: str, owner: str | None, intake: str | None,
                package: dict, context: dict | None = None, fresh: bool = False,
                reviewed_updates: dict[str, dict] | None = None,
                protected_paths: tuple[str, ...] = ()) -> dict:
    """Re-observe before effects, stop on failure, report rather than roll back."""
    preview = preview_setup(repo_root, workspace_root, files, owner=owner, intake=intake,
                            package=package, context=context, fresh=fresh,
                            reviewed_updates=reviewed_updates, protected_paths=protected_paths)
    result = {"preview": preview, "completed": [], "failed": [], "uncertain": [],
              "actual": {},
              "unattempted": [e["path"] for e in preview["effects"] if e["state"] in ("create", "update")],
              "unchanged": [e["path"] for e in preview["effects"] if e["state"] == "unchanged"]}
    if preview["preview_id"] != preview_id or preview["refusals"]:
        result["status"] = "refused"
        result["reason"] = "stale or refused preview; inspect and preview again"
        return result
    root = Path(preview["repository_root"])
    if fresh:
        # A concurrent creator must not be adopted or overwritten.
        try:
            workspace_root.mkdir(parents=True, exist_ok=False)
        except OSError as exc:
            result["status"] = "refused"
            result["reason"] = f"fresh destination could not be reserved: {exc}"
            return result
        result["created_workspace"] = str(workspace_root)
    for effect in preview["effects"]:
        relative = effect["path"]
        if effect["state"] not in ("create", "update"):
            continue
        result["unattempted"].remove(relative)
        try:
            if effect["state"] == "update":
                _setup_update(root, relative, files[relative], effect["before"])
            else:
                _setup_create(root, relative, files[relative])
            observed = _setup_observe(_setup_path(root, relative))
            result["actual"][relative] = observed
            if observed != effect["after"]:
                raise ValueError(f"setup result identity does not match preview: {relative}")
            result["completed"].append(relative)
        except (OSError, ValueError) as exc:
            result["failed"].append({"path": relative, "error": str(exc)})
            # A failed effect can have been published before a later cleanup
            # error; observed equality alone does not establish who wrote it.
            try:
                current = _setup_observe(_setup_path(root, relative))
            except (OSError, ValueError):
                current = {"kind": "unknown"}
            result["actual"][relative] = current
            if current != effect["before"]:
                result["uncertain"].append({"path": relative, "observed": current})
            result["status"] = "partial" if result["completed"] or result["uncertain"] else "failed"
            _setup_account(root, preview, result)
            return result
    _setup_account(root, preview, result)
    if result["preservation_changes"] or result["uncertain"]:
        result["status"] = "partial" if result["completed"] else "refused"
        result["reason"] = "preserved source changed during application; inspect custody"
    else:
        result["status"] = "applied" if result["completed"] else "no-op"
    return result


def _setup_account(root: Path, preview: dict, result: dict) -> None:
    result["observed_new_directories"] = []
    for relative in preview["planned_directories"]:
        try:
            path = _setup_path(root, relative)
            if path.is_dir() and not path.is_symlink():
                result["observed_new_directories"].append(relative)
        except (OSError, ValueError):
            result["uncertain"].append({"path": relative, "observed": {"kind": "unknown"}})
    result["preservation_changes"] = []
    for relative, expected in preview["preserved"].items():
        try:
            observed = _setup_observe(_setup_path(root, relative))
        except (OSError, ValueError):
            observed = {"kind": "unknown"}
        if observed != expected:
            result["preservation_changes"].append({"path": relative, "before": expected, "after": observed})
    # A new standalone workspace has no repository source yet. In a real
    # repository, report source or index drift as an uncertain custody event.
    if preview["operation"] == "adopt" or preview["repository_root"] != preview["workspace_root"]:
        try:
            source, _ = _setup_source(root, tuple(preview["protected_paths"]))
            if source != preview["source"]:
                result["preservation_changes"].append({"source_before": preview["source"],
                                                       "source_after": source})
        except (OSError, ValueError, RuntimeError) as exc:
            result["preservation_changes"].append({"source_observation_error": str(exc)})


def _setup_workflow(workspace_relative: str) -> bytes:
    """Root-owned generated CI; verify tag before install, install exact SHA.

    This is bootstrap text, not an author-side installation. The workflow
    only reads and checks, does not write settings or publish.
    """
    if not re.fullmatch(r"[A-Za-z0-9_./ -]+", workspace_relative):
        raise ValueError("workspace path is not representable in generated CI")
    import inspect
    # The standalone bootstrap uses the same pin checker as setup itself.
    # No local adapter or per-repository verification script is required.
    verifier = inspect.getsource(_verify_release_pin)
    bootstrap = ("import re, subprocess, sys, tomllib\nfrom pathlib import Path\n"
                 f"_OTTO_REPOSITORY = {_OTTO_REPOSITORY!r}\n"
                 + verifier
                 + "\npin = tomllib.loads(Path('otto.toml').read_text(encoding='utf-8'))['otto']\n"
                 "_verify_release_pin(pin.get('commit'), pin.get('tag'))\n"
                 "subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-deps', "
                 "'banodoco-otto @ git+' + _OTTO_REPOSITORY + '@' + pin['commit']], check=True)\n"
                 "from importlib.metadata import distribution\n"
                 "import json\n"
                 "dist = distribution('banodoco-otto')\n"
                 "direct = json.loads(dist.read_text('direct_url.json') or '{}')\n"
                 "if (direct.get('url') not in (_OTTO_REPOSITORY, _OTTO_REPOSITORY + '.git')\n"
                 "        or direct.get('vcs_info', {}).get('vcs') != 'git'\n"
                 "        or direct.get('vcs_info', {}).get('commit_id') != pin['commit']):\n"
                 "    raise SystemExit('installed Otto VCS provenance does not match the pin')\n")
    from textwrap import indent
    return ("name: Otto workspace\n"
            "on: [push, pull_request]\npermissions:\n  contents: read\n"
            "jobs:\n  check:\n    runs-on: ubuntu-latest\n"
            "    defaults:\n      run:\n        working-directory: " + json.dumps(workspace_relative) + "\n"
            "    steps:\n      - uses: actions/checkout@v4\n        with:\n          persist-credentials: false\n"
            "      - uses: actions/setup-python@v5\n        with:\n          python-version: '3.12'\n"
            "      - name: Verify release pin and install exact commit\n        shell: bash\n"
            "        run: |\n          python - <<'PY'\n"
            + indent(bootstrap, "          ") + "          PY\n"
            "      - run: otto skills build\n"
            "      - run: otto check\n").encode("utf-8")


def _effective_settings(config) -> dict:
    return {"otto": asdict(config.otto) if config.otto else None,
            "organisation": asdict(config.organisation) if config.organisation else None,
            "settings": {key: asdict(value) for key, value in config.settings.items()},
            "scope": "guidance only; operational limits and schedules require authorised bindings"}


def _upgrade_inventory(workspace, bundle) -> dict:
    from ..templates import common_shape

    inventory = _effective_settings(workspace.config)
    if bundle:
        inventory.update(entry=asdict(bundle.entry), resources=dict(bundle.resources),
                         manifests=dict(bundle.manifests))
        if bundle.entry.project_templates:
            inventory["common_shape"] = asdict(common_shape(workspace, package_root=bundle.root))
    return inventory


def _inherited_document(key: str) -> bool:
    """Inherited operating procedures, never a workspace-owned copy."""
    return key.startswith(("guidance/", "templates/"))


def _heading_digests(text: str) -> list:
    """Ordered level-2 sections as (anchor, title, SHA-256 of the section body).

    The anchor, not the title, is the identity: a document with two ``## X``
    sections reports ``x`` and ``x-1`` rather than one collapsed entry.
    """
    import hashlib
    from .. import markdown

    return [(anchor, title, hashlib.sha256(body.encode("utf-8")).hexdigest())
            for title, anchor, body in markdown.section_spans(text)]


def _heading_changes(before: str, after: str) -> list:
    """Changed, added or removed sections, each with its own authenticated digest."""
    old = {anchor: (title, digest) for anchor, title, digest in _heading_digests(before)}
    new = {anchor: (title, digest) for anchor, title, digest in _heading_digests(after)}
    changes = []
    for anchor in [a for a, _, _ in _heading_digests(before)] + [
            a for a, _, _ in _heading_digests(after) if a not in old]:
        previous, current = old.get(anchor), new.get(anchor)
        if previous == current:
            continue
        changes.append({"heading": (current or previous)[0], "anchor": anchor,
                        "status": "changed" if anchor in old and anchor in new
                        else ("added" if anchor in new else "removed"),
                        "before_sha256": previous[1] if previous else None,
                        "after_sha256": current[1] if current else None})
    return changes


def _upgrade_changes(before: dict, after: dict, current, proposed) -> list:
    from difflib import unified_diff

    changes = []
    for section in ("otto", "organisation", "entry", "settings", "manifests", "resources"):
        old, new = before.get(section) or {}, after.get(section) or {}
        for key in sorted(old.keys() | new.keys()):
            if old.get(key) == new.get(key):
                continue
            change = {"section": section, "key": key, "before": old.get(key), "after": new.get(key)}
            if section == "resources":
                previous, wanted = current.contents.get(key, ""), proposed.contents.get(key, "")
                change.update(before_sha256=old.get(key), after_sha256=new.get(key),
                              inherited=_inherited_document(key), requires_resolution=True,
                              diff=list(unified_diff(
                                  previous.splitlines(keepends=True),
                                  wanted.splitlines(keepends=True),
                                  fromfile=f"before/{key}", tofile=f"after/{key}", n=2)))
                if _inherited_document(key):
                    change["headings"] = _heading_changes(previous, wanted)
                change["summary"] = (
                    f"{'inherited procedure' if change['inherited'] else 'resource'} {key} "
                    f"changed ({str(old.get(key))[:12]} -> {str(new.get(key))[:12]}); "
                    "review the diff and resolve it explicitly")
            elif section in ("entry", "manifests"):
                change["requires_resolution"] = True
                change["summary"] = f"declaration {section}.{key} changed; resolve it explicitly"
            changes.append(change)
    return changes


def _upgrade_obligations(workspace, repo, protected):
    """Check selected destinations and replacements without loading adapters."""
    from ..skills.builder import (_assert_package_dir, _output_root, _ownership_layers,
                                 expected_packages)
    from ..skills.documents import discover_documents
    from ..templates import COMMON, vision_summary_view

    def require_visible(path):
        if _setup_protected_input(repo, path, protected):
            raise ValueError(f"protected upgrade input: {path}")

    targets = {}
    for view in vision_summary_view(workspace):
        target = _setup_path(workspace.root, view.target)
        require_visible(target)
        if target.is_symlink():
            raise ValueError(f"foreign generated target: {view.target}")
        views._require_owned_target(view, target)
        targets[view.target] = _setup_observe(target)

    common = {}
    if "pack_templates" in workspace.paths:
        for name in COMMON:
            path = workspace.paths["pack_templates"] / name
            require_visible(path)
            common[path.relative_to(workspace.root).as_posix()] = _setup_observe(path)

    config = workspace.skill_config
    replacements, refresh = {}, {}
    output = _output_root(workspace.root, config)
    if config.replacements or workspace.config.organisation:
        # One composition per command, threaded to every reader it runs (PK-5b):
        # a pack-owned generated package is expected under its own layer, so an
        # un-composed upgrade would read a valid pack skill as stale and refuse it.
        composed = compose_workspace(workspace, package_root=PACKAGE_ROOT)
        agent = workspace.root / config.source_root
        require_visible(agent)
        for path in agent.rglob("*.md"):
            require_visible(path)
        if config.replacements:
            for doc in discover_documents(workspace.root, config, composed=composed):
                if doc.replaces:
                    replacements[doc.replaces] = {"target": doc.canonical_id, "sha256": doc.content_sha256}
        # Skills are a separate local build, never a second inherited source.
        # Check ownership even for ignored outputs and show the expected delta.
        require_visible(output)
        expected = expected_packages(workspace.root, config, composed=composed)
        actual = {p.name for p in output.iterdir()} if output.exists() else set()
        for name in sorted(actual | expected.keys()):
            directory = output / name
            require_visible(directory)
            for leaf in ("SKILL.md", config.marker):
                require_visible(directory / leaf)
            if name in actual:
                _assert_package_dir(directory, config, stale=name not in expected,
                                    layers=_ownership_layers(config, composed))
            for leaf, content in zip(("SKILL.md", config.marker), expected.get(name, (None, None))):
                path = directory / leaf
                before = _setup_observe(path)
                previous = before["sha256"] if before else None
                desired = _setup_hash(content.encode("utf-8")) if content is not None else None
                if previous != desired:
                    refresh[path.relative_to(workspace.root).as_posix()] = {
                        "before": previous, "after": desired}
    return {"preserved_generated_targets": targets, "retained_replacements": replacements,
            "local_common_pack": common, "generated_refresh": refresh}


def _upgrade_bundles(args, text, repo, protected):
    """Resolve both ends before validating local declarations against each."""
    from ..config import parse_declaration
    from ..templates import legacy_selection, organisation_bundle

    data, source = parse_declaration(text)
    if "organisation" not in data:
        if args.template_version is not None:
            raise ValueError("upgrade cannot select an organisation for an unselected workspace")
        return None, None
    selection = data["organisation"]
    if not isinstance(selection, dict) or not all(
            isinstance(selection.get(k), str) for k in ("name", "version", "sha256")):
        raise source.error(("organisation",), "upgrade needs an exact organisation selection")
    name = selection["name"]
    proposed = organisation_bundle(name)
    if args.template_version is not None and args.template_version != proposed.selection.version:
        raise ValueError(f"unavailable organisation {name}@{args.template_version}")
    matches_installed = all(selection[k] == v for k, v in asdict(proposed.selection).items())
    if matches_installed and legacy_selection(name, proposed.entry) and not args.previous_package:
        # A legacy pin's digest omits its inherited procedures, so matching the
        # installed bundle cannot certify them unchanged. Refuse rather than
        # report a false "no changes"; the previous package is what lets the
        # omitted procedures be diffed.
        raise ValueError(
            f"organisation {name}@{proposed.selection.version} predates its inherited "
            "guidance inventory; supply --previous-package to diff it")
    # A declaration that already names the installed bundle is conclusive only
    # when its digest covers every resource; a legacy pin falls through to be
    # diffed against the caller's previous package.
    if matches_installed and (not args.previous_package
                              or not legacy_selection(name, proposed.entry)):
        return proposed, proposed

    roots = {}
    if args.previous_package:
        previous = _setup_root(args.previous_package)
        assets = previous / "_assets"
        if assets.is_symlink():
            raise ValueError("unsafe previous package assets")
        if not assets.exists():
            assets = previous.parent
        for path in (assets / "templates", assets / "guidance", previous / "starter"):
            if (path.is_symlink() or _setup_protected_input(repo, path, protected)
                    or any((repo / excluded).is_relative_to(path) for excluded in protected)):
                raise ValueError("unsafe or protected previous package")
        roots = {"package_root": assets, "starter_root": previous / "starter"}
    current = organisation_bundle(name, version=selection["version"], **roots)
    if current.selection.sha256 != selection["sha256"]:
        raise source.error(("organisation", "sha256"),
                           "cannot resolve pinned resources; supply the matching --previous-package")
    return current, proposed


def _upgrade_command(args) -> int:
    from ..config import Pin, upgrade_declaration

    root = _setup_root(args.root)
    repo = _setup_root(args.repo_root or Path(_setup_git(root, "rev-parse", "--show-toplevel")))
    if not root.is_relative_to(repo):
        raise ValueError("workspace must be inside repository root")
    protected = _setup_protected_paths(repo, args.protect_path)
    declaration = _setup_path(root, "otto.toml")
    if declaration.is_symlink() or _setup_protected_input(repo, declaration, protected):
        raise ValueError("unsafe or protected workspace declaration")
    identity = _setup_observe(declaration)
    if not identity or identity["kind"] != "file":
        raise ValueError("upgrade requires an existing workspace declaration")
    raw = declaration.read_bytes()
    if _setup_hash(raw) != identity["sha256"]:
        raise ValueError("workspace declaration changed during upgrade")
    text = raw.decode("utf-8")
    current, proposed = _upgrade_bundles(args, text, repo, protected)

    if args.pin_tag is not None and args.pin_commit is None:
        raise ValueError("--pin-tag requires --pin-commit")
    pin = Pin(args.pin_commit, args.pin_tag) if args.pin_commit is not None else None
    before, after, edited = upgrade_declaration(root, text, current, proposed, pin)
    if not after.config.otto and edited != raw:
        raise ValueError("upgrade requires an exact Otto commit in the workspace declaration")
    package = _setup_package()
    installed = package["installed_vcs_commit"]
    if pin and installed != pin.commit:
        raise ValueError("--pin-commit requires matching installed Otto VCS provenance")
    if installed and (not after.config.otto or installed != after.config.otto.commit):
        raise ValueError("installed Otto contradicts workspace pin; select the exact --pin-commit")
    if pin and pin.tag:
        package = _setup_package(asdict(pin), candidate=False)

    obligations = _upgrade_obligations(after, repo, protected)
    old, new = _upgrade_inventory(before, current), _upgrade_inventory(after, proposed)
    if proposed:
        if proposed.entry.project_templates and not any(
                kind.name == "project" and kind.pack for kind in after.record_kinds):
            raise ValueError("incompatible organisation selection requires a project pack kind")
        if old.get("common_shape") != new.get("common_shape"):
            raise ValueError("incompatible common pack headings or task table require a separate migration")
        for name, manifest in current.manifests.items():
            target = proposed.manifests.get(name)
            if not target or any(manifest.get(k) != target.get(k) for k in ("kind", "documents")):
                raise ValueError(f"incompatible template {name!r} requires a separate record migration")
    changes = _upgrade_changes(old, new, current, proposed)
    context = {"operation": "upgrade", "before": old, "after": new,
               "previous_resources": str(current.root) if current else None,
               "proposed_resources": str(proposed.root) if proposed else None,
               "declaration": identity, "authority": args.authority,
               "requested_template_version": args.template_version,
               "changes": changes,
               # Human preview of every inherited procedure a pin bump would
               # change. Inherited documents are never auto-merged; each needs
               # an explicit decision before the declaration is rewritten.
               "inherited_changes": [change["summary"] for change in changes
                                     if change.get("requires_resolution")],
               "retained_overrides": {
                   key: {"value": setting.value,
                         "default_changed": setting.default != before.config.settings[key].default}
                   for key, setting in after.config.settings.items() if setting.overridden},
               "proof_after_apply": ["otto settings",
                                     *(["otto skills build"] if obligations["generated_refresh"] else []),
                                     "otto check"],
               **obligations}
    relative = declaration.relative_to(repo).as_posix()
    files = {relative: edited} if edited != raw else {}
    updates = {relative: {"before": identity, "owner": args.owner,
                          "authority": args.authority}} if files else {}
    # Hand an existing workspace the inert example once; never observe or
    # overwrite a copy it already holds, so local rail edits survive a pin bump.
    example = root / ALLOCATION_EXAMPLE
    if not example.exists() and not example.is_symlink():
        files[example.relative_to(repo).as_posix()] = allocation_example()
    options = dict(owner=args.owner, intake=args.intake, package=package, context=context,
                   reviewed_updates=updates, protected_paths=protected)
    if args.apply is None:
        result = preview_setup(repo, root, files, **options)
        emitter.out(json.dumps(result, indent=2))
        return int(bool(result["refusals"]))
    result = apply_setup(repo, root, files, preview_id=args.apply, **options)
    emitter.out(json.dumps(result, indent=2))
    return int(result["status"] not in ("applied", "no-op"))


def _setup_command(args) -> int:
    import tomllib
    root, repo = _setup_root(args.root), _setup_root(args.repo_root)
    if not root.is_relative_to(repo):
        raise ValueError("workspace must be inside repository root")
    protected_paths = _setup_protected_paths(repo, args.protect_path)
    for reference in (args.owner, args.intake):
        if not _setup_path(root, reference.split("#", 1)[0]).is_file():
            raise ValueError(f"local owner/intake record not found: {reference}")
        if _setup_path(root, reference.split("#", 1)[0]).is_symlink():
            raise ValueError(f"local owner/intake record must not be a symlink: {reference}")
    declaration = _setup_path(root, "otto.toml")
    if declaration.is_symlink():
        raise ValueError("workspace declaration must not be a symlink")
    if _setup_protected_input(repo, declaration, protected_paths):
        raise ValueError("protected setup workspace declaration")
    if args.context and _setup_protected_input(repo, args.context, protected_paths):
        raise ValueError("protected setup context input")
    config = tomllib.loads(declaration.read_text(encoding="utf-8"))
    pin = config.get("otto")
    if pin is not None and (not isinstance(pin, dict)
                            or not {"commit"} <= set(pin) <= {"commit", "tag"}):
        raise ValueError("setup release pin requires an Otto commit and an optional release tag")
    package = _setup_package(pin, candidate=args.candidate)
    context = json.loads(args.context.read_text(encoding="utf-8")) if args.context else {}
    if not isinstance(context, dict):
        raise ValueError("setup context must be a JSON object of canonical references and observations")
    files = {".github/ISSUE_TEMPLATE/intake.md":
             (Path(__file__).resolve().parent.parent / "starter/.github/ISSUE_TEMPLATE/intake.md").read_bytes()}
    # The inert example is supplied once, on adoption only, and never re-read or
    # replaced afterwards: an existing copy of any content is left exactly as the
    # workspace holds it.
    example = root / ALLOCATION_EXAMPLE
    if not example.exists() and not example.is_symlink():
        files[example.relative_to(repo).as_posix()] = allocation_example()
    if args.ci:
        if not package["verified_tag_commit"]:
            raise ValueError("CI setup requires an exact verified release pin; candidate alone is not a pin")
        relative = root.relative_to(repo).as_posix()
        files[".github/workflows/otto-workspace.yml"] = _setup_workflow(relative)
    options = dict(owner=args.owner, intake=args.intake, package=package, context=context,
                   protected_paths=protected_paths)
    if args.apply:
        result = apply_setup(repo, root, files, preview_id=args.apply, **options)
        emitter.out(json.dumps(result, indent=2, sort_keys=True))
        return int(result["status"] not in ("applied", "no-op"))
    result = preview_setup(repo, root, files, **options)
    emitter.out(json.dumps(result, indent=2, sort_keys=True))
    return int(bool(result["refusals"]))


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
    """Create one project pack inside an existing workspace, or refuse cleanly.

    The workspace supplies the declared pack root and locator; every creation
    refusal belongs to ``create_project`` and precedes any write.
    """
    refused = [option for attribute, option in _WORKSPACE_ONLY_OPTIONS
               if getattr(args, attribute, None)]
    if refused:
        raise ValueError("workspace creation option(s) do not apply to a project pack: "
                         + ", ".join(refused))
    if not args.slug:
        raise ValueError("project creation needs its slug: "
                         "otto new project <slug> [--template standard|loop]")
    root = getattr(args, "root", None) or Path.cwd()
    if not (root / "otto.toml").is_file():
        raise ValueError(f"project creation requires a workspace declaring otto.toml: {root}")
    template = args.template or "standard"
    from ..packs.delivery.delivery_navigation import enabled, refresh_after_creation
    workspace = load_workspace(root)
    # One composition for this command, so a pack-declared template resolves
    # exactly as ``otto check`` resolves it (PK-5b).
    composed = compose_workspace(workspace, package_root=PACKAGE_ROOT)
    navigation = enabled(workspace.root)
    target = create_project(workspace, args.slug, template=template, title=args.title,
                            composed=composed)
    emitter.out(f"Created project {args.slug} from the {template} template: {target}")
    if navigation:
        # The pack now exists. A projection failure is recoverable and must
        # never be reported as a refused creation or retried as a second pack.
        try:
            refresh_after_creation(load_workspace(root), target)
        except (OSError, ValueError) as exc:
            emitter.err(f"Project created, delivery links need attention: {exc}. "
                  "Run `otto views generate` and `otto check` in the workspace.")
    return 0


def _new_workspace(directory: Path, name: str | None, *, vision: bool = True,
                   template: str | None = None,
                   preview_only: bool = False, preview_id: str | None = None,
                   repo_root: Path | None = None, pin_commit: str | None = None,
                   pin_tag: str | None = None, ci: bool = False) -> int:
    """Create a fresh workspace without a checkout or adapter."""
    import os
    import tempfile
    from ..skills.builder import expected_packages

    target = _setup_root(directory)
    if name is None:
        name = re.sub(r"[^a-z0-9]+", "-", target.name.lower()).strip("-")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        raise ValueError("workspace name must be lowercase kebab-case; supply --name")
    if len(name) > 55:
        raise ValueError("workspace name must be at most 55 characters; supply --name")
    if target.exists() or target.is_symlink():
        raise ValueError(f"workspace destination already exists: {target}")

    repo = _setup_root(repo_root) if repo_root is not None else target
    if not target.is_relative_to(repo):
        raise ValueError("workspace must be within its repository root")
    selection = organisation_selection(template) if template is not None else None
    if (pin_commit is None) != (pin_tag is None):
        raise ValueError("supply both --pin-commit and --pin-tag")
    pin = {"commit": pin_commit, "tag": pin_tag} if pin_commit is not None else None
    package = _setup_package(pin, candidate=True)
    installed = package["installed_vcs_commit"]
    if installed is not None:
        if not isinstance(installed, str) or not re.fullmatch(r"[0-9a-f]{40}", installed):
            raise ValueError("invalid installed Otto commit")
        if pin and pin_commit != installed:
            raise ValueError("Otto release pin contradicts the installed VCS commit")
        pin_commit = installed
    if ci and not package["verified_tag_commit"]:
        raise ValueError("CI setup requires an exact verified release pin")
    if repo != target:
        _setup_source(repo)  # Refuse the wrong Git root before generating.
    files = workspace_files(selection, vision=vision)
    files["otto.toml"] = (files["otto.toml"].decode("utf-8")
                          .replace('name = "workspace"', f'name = "{name}"')
                          .replace('skill_namespace = "workspace-"', f'skill_namespace = "{name}-"')
                          .encode("utf-8"))
    if pin_commit:
        files["otto.toml"] += f'\n[otto]\ncommit = "{pin_commit}"\n'.encode()
        if pin_tag:
            files["otto.toml"] += f'tag = "{pin_tag}"\n'.encode()
    else:
        emitter.err("Unpinned candidate. Supply --pin-commit and --pin-tag for reproducible creation.")
    # Generate the exact candidate in scratch, without a live skill install.
    # Relative workspace links and absolute package resource links keep their
    # meaning after publication; the scratch directory itself is not recorded.
    with tempfile.TemporaryDirectory(prefix="otto-new-preview-") as directory:
        stage = Path(directory).resolve()
        for relative, content in sorted(files.items()):
            _setup_create(stage, relative, content)
        (stage / "otto-version.txt").write_text(__version__ + "\n", encoding="utf-8")
        workspace = load_workspace(stage)
        declared, errors = views.load_views(workspace)
        if errors:
            raise ValueError("; ".join(errors))
        views.sync(stage, declared)
        if selection:
            build_packages(stage, workspace.skill_config)
        else:
            expected_packages(stage, workspace.skill_config)
        proposed_files = {}
        for path in sorted(stage.rglob("*")):
            relative = path.relative_to(stage).as_posix()
            if path.is_symlink():
                proposed_files[relative] = os.readlink(path)
            elif path.is_file():
                proposed_files[relative] = path.read_bytes()
        if repo != target:
            # GitHub consumes these at repository root, not under a workspace.
            prefix = target.relative_to(repo).as_posix()
            proposed_files = {
                path if path.startswith(".github/") else f"{prefix}/{path}": content
                for path, content in proposed_files.items()
            }
        if ci:
            proposed_files[".github/workflows/otto-workspace.yml"] = _setup_workflow(
                target.relative_to(repo).as_posix())
        options = dict(owner=None, intake=None, package=package, fresh=True,
                       context={"name": name, "vision": vision, "owner_go": "not established",
                                "organisation": asdict(selection) if selection else None})
        preview = preview_setup(repo, target, proposed_files, **options)
        if preview_only:
            emitter.out(json.dumps(preview, indent=2, sort_keys=True))
            return int(bool(preview["refusals"]))
        # The existing explicit 'new' operation accepts its immediately
        # observed preview; callers can instead require a previously reviewed ID.
        result = apply_setup(repo, target, proposed_files,
                             preview_id=preview_id or preview["preview_id"], **options)
        if preview_id or result["status"] != "applied":
            emitter.out(json.dumps(result, indent=2, sort_keys=True))
        else:
            emitter.out(f"Created {target}")
        return int(result["status"] != "applied")

def _workspace_registry(workspace, *, listing=False, include_prerequisite_errors=False,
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


def _transitions_inspect(args) -> int:
    """Module-free declared-transition inspection (list/show)."""
    from .. import declarations

    return transitions_handler.run(args, out=emitter.out, err=emitter.err,
                                   declarations=declarations)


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


def _board_codec(workspace):
    """The board parsers ``otto.pulse/2`` reads posts with, bound from the board pack."""
    from ..packs.boards.boards import BoardFormatError, continuation_link, parse_message
    from ..packs.boards.comms import (RESOLUTION_MESSAGE_TYPES, parse_field_block,
                                      parse_intervention)
    from ..packs.boards.correspondence import outstanding
    from ..packs.boards.health import ObservedMessage, health_settings
    from ..pulse_events import BoardCodec
    from ..runtime.lead_digest import comment_entry
    from ..runtime.schedules import derive_routes

    def waiting(posts, *, role, run, now):
        """``request id -> receipt`` for what ``role`` still waits on, as ``board outstanding``."""
        observations = []
        for post in posts:
            try:
                message = parse_message(post.body,
                                        extra_types=workspace.config.board_type_extensions)
            except BoardFormatError:
                continue
            observations.append(ObservedMessage(
                message=message, comment_id=post.comment_id,
                segment_issue=int(post.board.rpartition("#")[2]), author=post.author or None,
                observed_at=post.at, url=post.url, body=message.body))
        report = outstanding(observations, health_settings(), role=role, run=run, now=now)
        return {row["message_id"]: row["root_ref"] for row in report["rows"]
                if row["group"] == "waiting"}

    return BoardCodec(comment_entry, parse_field_block, continuation_link,
                      RESOLUTION_MESSAGE_TYPES, derive_routes, parse_intervention, waiting)


def _read_pulse(workspace, *, scope=None, window="24h", at=None, read=None, dates=None,
                windows=None, viewer=None, progress=None, end=None):
    """Bind the same dispatch, adherence and budgeted GitHub ports as the other readers.

    One function serves both contract versions. Against ``otto.pulse/1`` it reads
    the single ``window``; when the v2 reader answers to ``windows`` and ``viewer``
    the same call reads every window for the named viewer. The version is read from
    the reader's own signature, so the CLI needs no flag to switch. ``end`` is the
    present instant a caller reading several workspaces shares; ``at`` reads the past.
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

    ports = _supported(
        read_pulse,
        historical=at is not None, sources=workspace_scope_graph(workspace), invoke=invoke,
        read=read or partial(gh.read, operation="pulse"),
        dates=dates or partial(gh.commit_dates, operation="branch-tips"),
        adherence=adherence, contracts=dispatch_types,
        control_dir=os.environ.get(CONTROL_ENV), progress=progress,
        board_codec=_board_codec(workspace))
    if "windows" in inspect.signature(read_pulse).parameters:
        return read_pulse(workspace, scope=scope, windows=spans,
                          viewer=viewer or DEFAULT_PULSE_VIEWER, end=end, **ports)
    current = Window.ending_at(end, duration(spans[0]))
    return read_pulse(workspace, scope=scope, current=current, **ports)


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
    return 1


def _pulse_command(args) -> int:
    """``otto pulse``: load the workspace, then render one report for one viewer.

    A workspace or adapter that will not load is a structured ``LOAD FAILED``
    diagnostic on the one channel, never a bare traceback or a silent success.
    Progress is one clean line on stderr, so a slow read stays observable without
    polluting the stdout document a ``--json`` consumer parses.
    """
    from ..pulse import render_pulse
    windows = tuple(args.window)
    viewer = args.for_role
    progress = (lambda line: emitter.err(f"pulse: {line}")) if not args.json else (lambda line: None)
    progress(f"loading {args.root}")
    try:
        workspace = load_workspace(args.root, validate_registrations=False)
    except (OSError, ValueError, RuntimeError) as exc:
        return _pulse_load_failure(args, exc)
    if args.scope == "portfolio":
        return _portfolio_command(args, workspace, progress)
    progress(f"reading {args.scope or 'the workspace'} for {viewer} over {','.join(windows)}")
    from ..pulse_events import UnknownViewer
    try:
        report = _read_pulse(workspace, scope=args.scope, windows=windows, at=args.at,
                             viewer=viewer, progress=progress)
    except UnknownViewer as exc:
        emitter.err(f"otto pulse: {exc}")
        return 2
    if args.json:
        document = report.to_json(full=args.full) if hasattr(report, "to_json") \
            else json.dumps(report, indent=2, sort_keys=True)
        emitter.out(document)
        return 0
    # The reader resolved an alias to its role; render for that role, not the spelling.
    viewer = getattr(report, "viewer", viewer)
    emitter.out(render_pulse(report, **_supported(render_pulse, full=args.full, viewer=viewer)))
    return 0


def _portfolio_command(args, hub, progress) -> int:
    """``otto pulse portfolio``: every workspace ``hub`` lists, read and combined."""
    from functools import partial
    from .. import gh
    from ..packs.delivery.dispatch_types import workspace_scope_graph
    from ..pulse_events import UnknownViewer
    from ..pulse_portfolio import NotAHub, portfolio_json, read_portfolio, render_portfolio
    if args.at:
        emitter.err("otto pulse portfolio: --at is not supported; the portfolio reads the present")
        return 2
    try:
        portfolio = read_portfolio(
            hub, read_member=_read_pulse,
            load=partial(load_workspace, validate_registrations=False),
            records=lambda workspace: workspace_scope_graph(workspace)[1],
            read=partial(gh.read, operation="pulse"),
            dates=partial(gh.commit_dates, operation="branch-tips"),
            viewer=args.for_role, windows=args.window, progress=progress)
    except UnknownViewer as exc:
        emitter.err(f"otto pulse: {exc}")
        return 2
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
        return 1
    emitter.out(portfolio_json(portfolio.document, full=args.full) if args.json
                else render_portfolio(portfolio, full=args.full))
    return 0


def _task_views_dispatch(args, workspace, *, snapshot_provider=None, health_provider=None) -> int:
    """`otto task ready|flow|pulse`: one snapshot read, then a TD-4 view.

    ``pulse`` prints the Lead's twelve-line headline; ``--full`` keeps the event
    dump and ``--hours`` sets the window in the units the check-in is scheduled
    in. The headline's git reads are the workspace repository's: the dispatch
    record supplies the lanes, git supplies the cards and the silence.
    """
    from ..packs.delivery.dispatch_types import canonical_scope, utc
    from ..packs.delivery.dispatch_views import Window, flow_view, pulse_view, readiness_view, render_executive, render_flow, render_pulse, render_readiness, view_to_dict

    if snapshot_provider is None and getattr(workspace.config, "dispatch", None) is None:
        emitter.err("task views require a dispatch-opted workspace ([dispatch] in otto.toml)")
        return 1
    from ..declarations import Invocation
    arguments = {"at": args.at} if args.task_command == "pulse" and args.at else {}
    inv_value = Invocation(f"task-{args.task_command}", workspace.root, arguments, workspace=workspace)
    next_mover_opportunities = None
    window_seconds = int(args.hours * 3600) if getattr(args, "hours", None) else args.window_seconds
    try:
        if snapshot_provider is not None:
            snapshot, health = snapshot_provider(workspace), None
        else:
            from ..declarations import load_rule_registry
            registry = load_rule_registry(workspace)
            reader = registry.readers.get("dispatch.snapshot")
            if reader is None:
                raise ValueError("dispatch.snapshot reader is not registered")
            snapshot = reader.func(inv_value).values["snapshot"]
            health_reader = registry.readers.get("dispatch.health")
            health = health_reader.func(inv_value) if health_reader is not None else None
        if health_provider is not None:
            health = health_provider(workspace)
        scope = canonical_scope(args.scope or snapshot.scope.workspace)
        if scope not in snapshot.scope.scopes:
            raise ValueError(f"unknown scope {scope}")
        end = utc(args.at) if args.at else snapshot.identity.observed_at
        window = Window.ending_at(end, window_seconds)
        if snapshot_provider is None and args.task_command == "pulse":
            from ..packs.delivery.dispatch_config import load_manifest
            from ..packs.delivery.dispatch_ports import read_command_schedule
            manifest = load_manifest(workspace.root / workspace.config.dispatch.manifest)
            schedule = read_command_schedule(registry, manifest, inv_value, snapshot, window)
            next_mover_opportunities = schedule.next_mover_counts()
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        emitter.err(f"task view unavailable: {exc}")
        return 1
    health_value = health
    executive = None
    if args.task_command == "ready":
        result = readiness_view(snapshot, scope)
        text = render_readiness(result)
    elif args.task_command == "flow":
        result = flow_view(snapshot, scope, window, health=health_value, invocation=inv_value)
        text = render_flow(result)
    else:
        result = pulse_view(snapshot, window, scope=scope, health=health_value, invocation=inv_value,
                            next_mover_opportunities=next_mover_opportunities)
        if scope == snapshot.scope.workspace:
            executive = _executive_headline(workspace, snapshot, window, window_seconds, end)
        elif not scope.startswith("project:"):
            from ..packs.delivery.dispatch_views import executive_lanes, executive_view
            executive = executive_view(workspace=scope, hours=window_seconds / 3600, now=end,
                                       lanes=executive_lanes(snapshot, window, scope=scope))
        text = render_pulse(result) if args.full or executive is None else render_executive(executive)
    if args.json:
        payload = view_to_dict(result)
        if executive is not None:
            payload["executive"] = view_to_dict(executive)
        emitter.out(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        emitter.out(text, end="")
    return 0


def _executive_headline(workspace, snapshot, window, window_seconds, end):
    """One window's headline: the record gives the lanes, git the cards and silence."""
    from ..packs.delivery.dispatch_views import executive_lanes, executive_view
    from ..runtime.lead_digest import card_delta, repo_window, silent_repos

    hours = window_seconds / 3600.0
    root = workspace.root
    silent, unread, repos = (), (), None
    reads = repo_window(root, hours, now=end)
    if reads["read"]:
        rows = silent_repos((), {reads["repo"]: {"count": reads["count"],
                                                "merges": reads["merges"]}})
        silent = tuple(row for row in rows if row["state"] == "silent")
        unread = tuple(row["repo"] for row in rows if row["state"] == "unknown")
        repos = {"merges": reads["merges"], "commits": reads["count"],
                 "active": int(bool(reads["count"] or reads["merges"])), "total": 1}
    return executive_view(
        workspace=str(snapshot.scope.workspace).split(":", 1)[-1],
        hours=hours, now=end, lanes=executive_lanes(snapshot, window),
        cards=card_delta(root, "HEAD", hours, now=end), repos=repos,
        silent=silent, unread=unread)


def _task_admission_dispatch(args, workspace, *, snapshot_provider=None, context_provider=None) -> int:
    """Read one registered snapshot and verified slot context; never reserve."""
    from ..declarations import Invocation, load_rule_registry
    from ..packs.delivery.dispatch_admission import evaluate_admission, plan_to_dict, render_admission
    from ..packs.delivery.dispatch_types import canonical_scope, utc

    if snapshot_provider is None and getattr(workspace.config, "dispatch", None) is None:
        emitter.err("task admission requires a dispatch-opted workspace ([dispatch] in otto.toml)")
        return 1
    try:
        invocation = Invocation("task-ready-free", workspace.root, {}, workspace=workspace)
        registry = None if snapshot_provider is not None and context_provider is not None else load_rule_registry(workspace)
        if snapshot_provider is not None:
            snapshot = snapshot_provider(invocation)
        else:
            reader = registry.readers.get("dispatch.snapshot")
            if reader is None:
                raise ValueError("dispatch.snapshot reader is not registered")
            snapshot = reader.func(invocation).values["snapshot"]
        if context_provider is not None:
            context = context_provider(invocation)
        else:
            reader = registry.readers.get("dispatch.admission-context")
            if reader is None:
                raise ValueError("verified dispatch.admission-context reader is not registered")
            context = reader.func(invocation).values["context"]
        scope = canonical_scope(args.scope or context.tick.scope)
        if args.at is not None and utc(args.at) != snapshot.identity.observed_at:
            raise ValueError("admission preview uses the observed current slot, not an arbitrary time")
        plan = evaluate_admission(snapshot, context, scope)
        if args.json:
            emitter.out(json.dumps(plan_to_dict(plan), ensure_ascii=False, indent=2, sort_keys=True))
        else:
            emitter.out(render_admission(plan), end="")
        return 1 if plan.slot_error else 0
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        emitter.err(f"task admission unavailable: {exc}")
        return 1


def _task_queue_dispatch(args, workspace, *, snapshot_provider=None, health_provider=None,
                         obligations_provider=None) -> int:
    """`otto task queue`: one snapshot read, then TD-6b role queues."""
    from ..packs.delivery.dispatch_queues import build_queue, entry_to_dict, queue_to_dict, render_queue
    from ..packs.delivery.dispatch_types import canonical_scope, utc
    from ..packs.delivery.dispatch_views import Window

    if snapshot_provider is None and getattr(workspace.config, "dispatch", None) is None:
        emitter.err("task queue requires a dispatch-opted workspace ([dispatch] in otto.toml)")
        return 1
    from ..declarations import Invocation
    arguments = {"at": args.at} if args.at else {}
    inv_value = Invocation("task-queue", workspace.root, arguments, workspace=workspace)
    try:
        obligations = obligations_provider(workspace) if obligations_provider else None
        known_red_declaration, known_red_rules = None, {}
        if snapshot_provider is not None:
            snapshot, health = snapshot_provider(workspace), None
            if getattr(workspace.config, "dispatch", None) is not None:
                from ..declarations import load_rule_registry
                from ..packs.delivery.dispatch_config import load_manifest
                manifest = load_manifest(
                    workspace.root / workspace.config.dispatch.manifest)
                known_red_declaration = manifest.known_red
                if known_red_declaration is not None:
                    registry = load_rule_registry(workspace)
                    for collection in (registry.readers, registry.predicates,
                                       registry.effects, registry.decisions):
                        known_red_rules.update(
                            {name: entry.func for name, entry in collection.items()})
        else:
            from ..declarations import load_rule_registry
            from ..packs.delivery.dispatch_config import load_manifest
            manifest_path = workspace.root / workspace.config.dispatch.manifest
            manifest = load_manifest(manifest_path)
            obligations = manifest.other.get("obligations") or {}
            known_red_declaration = manifest.known_red
            registry = load_rule_registry(workspace)
            reader = registry.readers.get("dispatch.snapshot")
            if reader is None:
                raise ValueError("dispatch.snapshot reader is not registered")
            read = reader.func(inv_value)
            snapshot = read.values["snapshot"]
            # Acceptance reads the register through the snapshot ports'
            # registered rules; the queue reads the same binding here.
            known_red_rules = getattr(read.values.get("dispatch_ports"),
                                      "rules", None) or {}
            health_reader = registry.readers.get("dispatch.health")
            health = health_reader.func(inv_value) if health_reader is not None else None
        if health_provider is not None:
            health = health_provider(workspace)
        scope = canonical_scope(args.scope or snapshot.scope.workspace)
        end = utc(args.at) if args.at else snapshot.identity.observed_at
        window = Window.ending_at(end, args.window_seconds)
        known_red_entries, known_red_steward, known_red_deciders = (), None, None
        if known_red_declaration is not None:
            from collections.abc import Mapping
            register_rule = known_red_rules.get(
                known_red_declaration.record_binding)
            if not callable(register_rule):
                raise ValueError(
                    f"known-red register reader "
                    f"{known_red_declaration.record_binding!r} is not registered; "
                    "register unknown, queue refused")
            register = register_rule(inv_value)
            entries = register.get("entries") if isinstance(register, Mapping) else None
            deciders = (register.get("authorized_deciders")
                        if isinstance(register, Mapping) else None)
            if (not isinstance(entries, (tuple, list))
                    or deciders is None
                    or any(not all(hasattr(entry, field) for field in
                                   ("id", "expires_at", "created_at",
                                    "repair_owner", "bindings"))
                           for entry in entries)):
                raise ValueError(
                    "known-red register reader returned an invalid register; "
                    "queue refused")
            known_red_entries = tuple(entries)
            known_red_steward = known_red_declaration.steward
            known_red_deciders = deciders
        schedule = None
        if snapshot_provider is None:
            from ..packs.delivery.dispatch_ports import read_command_schedule
            schedule = read_command_schedule(registry, manifest, inv_value, snapshot, window)
        view = build_queue(snapshot, obligations, now=end, health=health,
                           window=window, invocation=inv_value,
                           next_mover_opportunities=(schedule.next_mover_counts() if schedule else None),
                           elapsed_opportunities=(schedule.deadline_count if schedule else None),
                           known_red_entries=known_red_entries,
                           known_red_steward=known_red_steward,
                           authorized_deciders=known_red_deciders)
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        emitter.err(f"task queue unavailable: {exc}")
        return 1
    owed_by = getattr(args, "owed_by", None)
    if owed_by:
        entries = view.for_role(owed_by, scope)
    else:
        entries = view.for_scope(scope)
    if args.json:
        payload = queue_to_dict(view)
        payload["entries"] = [entry_to_dict(e) for e in entries]
        payload["scope"] = scope
        payload["owed_by"] = owed_by
        emitter.out(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        if not view.complete:
            emitter.out("coverage=unknown")
        emitter.out(render_queue(entries), end="")
    return 0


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
                return 1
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
        return 0
    if args.command == "pipeline":
        output = (list_pipelines(workspace, composed=composed) if args.subcommand == "list"
                  else show_pipeline(workspace, args.pipeline, args.record, composed=composed))
        emitter.out(output, end="")
        return 0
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
        return 0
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
        return 0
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
        return 0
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
    return 0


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


def _board_marks(values) -> dict:
    marks = {}
    for value in values or ():
        issue, sep, comment = value.partition(":")
        if (not sep or not issue.isascii() or not issue.isdigit() or int(issue) < 1
                or not comment.isascii() or not comment.isdigit()):
            raise ValueError(f"board mark must be ISSUE:COMMENT_ID, got {value!r}")
        if int(issue) in marks:
            raise ValueError(f"duplicate board mark for issue {issue}")
        marks[int(issue)] = int(comment)
    return marks


def _tail_view(result, tail: int):
    """The last `tail` messages with the cursor that re-reads exactly that tail.

    Cropping to a tail never advances a segment cursor past comments the caller
    was not shown: every segment the tail reaches proposes the comment immediately
    before its first retained message, so saving this scan re-reads the tail and
    nothing else. Segments the tail never reaches keep their fully observed
    position, so already-consumed history is never re-delivered. `tail <= 0`
    returns the read unchanged.
    """
    if tail <= 0:
        return result.messages, result.proposed_scan
    messages = result.messages[-tail:]
    proposed = dict(result.proposed_scan)
    reached = set()
    for message in messages:
        if message.segment_issue not in reached:
            reached.add(message.segment_issue)
            proposed[message.segment_issue] = message.comment_id - 1
    return messages, proposed


def _intervention_history(repo: str, issue: int, message, extra_types) -> list:
    """The records already on the board for this repeat's loop, for its write-time check.

    Every repeat was posted after its first attempt, so the board is read from
    that attempt to its newest comment, however long it is. A history that cannot
    be read refuses the post rather than passing as an empty one.
    """
    from datetime import datetime
    from .. import gh
    from ..packs.boards.comms import intervention_history, parse_field_block

    origin = parse_field_block(message.body).get("origin", "").strip("`<>")
    if not origin:
        return []  # a first attempt has no history
    linked = re.fullmatch(
        r"https://github\.com/([\w.-]+/[\w.-]+)/issues/\d+#issuecomment-(\d+)", origin)
    comments = []
    try:
        since = ""
        if linked:
            comments.append(gh.read(f"/repos/{linked[1]}/issues/comments/{linked[2]}"))
            since = f"since={comments[0]['created_at']}&"
        page = 1
        while True:
            rows = gh.read(f"/repos/{repo}/issues/{issue}/comments?{since}per_page=100&page={page}")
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
    return 0


def _board_ensure(args) -> int:
    """HB-11: bind one scope to its board, creating it at most once."""
    from ..packs.boards.provisioning import ensure_board

    result = ensure_board(args.scope, args.bindings, args.repo, args.title,
                          body=args.body, reconcile=args.reconcile)
    if args.json:
        emitter.out(json.dumps(result, sort_keys=True))
    else:
        emitter.out(("created: " if result["created"] else "bound: ") + result["url"])
    return 0


def _board_repair_root(args) -> int:
    """Reconcile a conflicting local `board_routing` `root` row against the root issue body."""
    from ..packs.boards.boards import repair_board_root_run

    result = repair_board_root_run(args.repo, args.issue, run=args.run, dry_run=args.dry_run)
    if args.json:
        emitter.out(json.dumps(result, sort_keys=True))
    else:
        emitter.out(f"{result['status']}: {result['root']} run={result['declared_run']}")
    return 0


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
    return 0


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
        return 2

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
        return 0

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
        return 2

    decision = ledger.resolve(args.actor, args.action, amount=args.amount)
    if args.json:
        emitter.out(json.dumps(permissions_module._decision_json(decision), sort_keys=True))
    else:
        emitter.out(decision.render())
    return 0 if decision.outcome != "NO-GO" else 1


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
        return 2
    try:
        source_text, commit = permissions_module.read_source_permissions(
            workspace.root, path=path, trusted_commit=pinned)
    except permissions_module.PermissionError as exc:
        if pinned is not None:
            # A pinned read that cannot be honoured is a refusal, never a
            # fallback: the host attested a commit this checkout cannot honour.
            emitter.err(str(exc))
            return 2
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
        return 2
    approval = None
    if args.approval_file:
        try:
            approval = permissions_module.Approval.from_dict(
                json.loads(Path(args.approval_file).read_text(encoding="utf-8")))
        except (OSError, ValueError, permissions_module.PermissionError) as exc:
            emitter.err(f"cannot read the approval record at {args.approval_file}: {exc}")
            return 2
    store = permissions_module.ApprovalStore(
        args.store or (Path(workspace.root) / permissions_module.DEFAULT_APPROVAL_STORE))
    try:
        new_text, status = permissions_module.apply_mutation_text(
            source_text, request, by=args.by, approval=approval, approval_store=store)
    except permissions_module.PermissionError as exc:
        emitter.err(str(exc))
        return 2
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
    return 0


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
    return 1 if blocked else 0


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
        return 0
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
    return 0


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
    return 0


def _comms_command(args) -> int:
    """CL-2: the sender's declared lines, and one validated send with its receipt."""
    from dataclasses import asdict

    from ..packs.boards import comms as comms_module
    from ..packs.boards.boards import BoardMessage, post_message
    from ..packs.boards.correspondence import binding_for_session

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
        return 0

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
        return 0 if record.found else 1

    if args.comms_command in ("ack", "resolve"):
        return _comms_lifecycle(args, config)

    if args.comms_command == "inbox":
        return _comms_inbox(args, config)
    if args.comms_command == "dive-brief":
        return _comms_dive_brief(args, workspace)
    if args.comms_command == "dive-record":
        return _comms_dive_record(args, workspace, config)
    if args.comms_command == "check-in":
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
        return 0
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
    return 0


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
    return 0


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
    return 0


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
    return 0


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
        return 0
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
    return 0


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
    # The reader is built only when a gate was recorded, so a check-in with no
    # gate facts never touches the provider.
    observe = _gate_observer() if plan.gate_facts else None

    def report(gate_lines):
        for line in gate_lines:
            emitter.out(line)

    if not plan.post:
        # A deliberate silent decision: the line still prints -- with the current
        # slot -- so silence closes the slot without a board write. Suppression is
        # semantic (BC-3), so a supplied body that declares no delta is not
        # written; say so rather than let an author believe it posted. The gate
        # verdict still prints: silence never hides a cleared gate.
        emitter.out(plan.line)
        report(gate_report(plan.gate_facts, observe=observe))
        if body.strip():
            emitter.err(f"otto comms check-in: {plan.reason}; the supplied body declares nothing "
                  "new and was not posted")
        return 0
    message = BoardMessage(
        run=args.run, message_id=plan.message_id, from_role=args.actor,
        to_role=args.to, message_type="STATUS", reply_to=None, body=plan.body,
        from_session=args.actor_session, to_session=None)
    gate_lines = _check_authored_body(workspace, message, f"{args.repo}#{args.issue}",
                                      gate_facts=plan.gate_facts, observe=observe)
    # A record already carrying this deterministic id is reconciled by
    # *content*: an identical body is an idempotent replay (receipt, no post),
    # a different body is a conflict refused before any write, so a changed
    # check-in is never silently discarded and its new line is never printed
    # as if it had posted.
    reconciliation = reconcile_posted(records, plan.message_id, plan.body)
    if reconciliation.found:
        if not reconciliation.same:
            raise ValueError(
                f"comms check-in: {plan.message_id} is already on {args.repo}#"
                f"{args.issue} with a different body; refusing to discard the new "
                "check-in — post it under a new slot or reconcile the existing record")
        emitter.out(f"comms check-in: {plan.message_id} already on {args.repo}#{args.issue}; "
              "reconciled, not resent")
        emitter.out(plan.line)
        report(gate_lines)
        return 0
    effect = post_message(args.repo, args.issue, message, run=args.run, actor=args.actor,
                          actor_session=args.actor_session,
                          extra_types=workspace.config.board_type_extensions,
                          reconcile=True)
    effect.needed()
    created = effect.apply()
    result = effect.confirmed_result()
    if not result:
        raise ValueError("comms check-in has no verified provider result; reconcile before retry")
    emitter.out(plan.line)
    report(gate_lines)
    if args.json:
        emitter.out(json.dumps({"message_id": plan.message_id, "url": result["url"],
                          "created": created is not None}, sort_keys=True))
    return 0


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


def _comms_records(args):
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
                         run=args.run, extra_types=extra_types)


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
    from ..packs.boards import boards

    reader = boards.default_board_reader(
        cache_dir=args.cache_dir,
        repository=getattr(args, "repo", None),
        cwd=getattr(args, "root", None),
    )
    if args.board_command == "watermark":
        marks = boards.capture_watermark(
            reader, repository=args.repo, root_issue=args.issue, run=args.run,
            logical_board=args.board)
        if args.json:
            emitter.out(json.dumps({"watermark": {str(k): v for k, v in marks.items()},
                              "cache": reader.stats}, sort_keys=True))
        else:
            for segment, comment_id in marks.items():
                emitter.out(f"issue {segment}: {comment_id}")
            emitter.out(f"cache: requests={reader.stats['requests']} "
                  f"hits={reader.stats['cache_hits']} misses={reader.stats['cache_misses']}")
        return 0
    extra_types = (load_workspace(args.root, validate_registrations=False)
                   .config.board_type_extensions if (args.root / "otto.toml").is_file() else {})
    if args.actionable_type:
        unknown = set(args.actionable_type) - set(boards.board_types(extra_types))
        if unknown:
            raise ValueError(f"unknown actionable board types: {', '.join(sorted(unknown))}")
    policy = {"extra_types": extra_types, "actionable_types": args.actionable_type,
              "trusted_authors": args.trusted_author}
    if args.board_command == "read":
        if args.tail < 0:
            raise ValueError("--tail must be zero or greater")
        result = boards.read_board(
            reader, repository=args.repo, root_issue=args.issue, run=args.run,
            logical_board=args.board, recipient_role=args.recipient_role,
            recipient_session=args.to_session,
            scan=_board_marks(args.scan), watermark=_board_marks(args.watermark), **policy)
        messages, proposed_scan = _tail_view(result, args.tail)
        unparsed_requests = None
        if args.fail_on_unparsed_requests:
            from ..packs.delivery import contribution
            unparsed_requests = contribution.count_unparsed_request_comments(result.messages)
        if args.json:
            payload = {
                "segments": list(result.segments),
                "proposed_scan": {str(k): v for k, v in proposed_scan.items()},
                "complete": result.complete, "coverage": result.coverage,
                "cache": result.cache_stats,
                "messages": [{
                    "comment_id": m.comment_id, "segment_issue": m.segment_issue,
                    "author": m.author, "url": m.url,
                    "classification": m.classification, "reason": m.reason,
                    "body": m.body,
                    "provenance": m.provenance.to_dict() if m.provenance else None,
                    "logical_id": m.logical_id,
                    "type": m.message.message_type if m.message else None,
                } for m in messages]}
            if unparsed_requests is not None:
                payload["unparsed_request_comments"] = unparsed_requests
            emitter.out(json.dumps(payload, sort_keys=True))
        else:
            for m in messages:
                kind = m.message.message_type if m.message else "unparsed"
                emitter.out(f"#{m.comment_id} issue {m.segment_issue} {m.classification} "
                      f"{kind} {m.logical_id or '-'}: {m.reason}")
                if m.provenance is not None:
                    emitter.out(f"original: {m.provenance.status}; "
                          f"created_at={m.provenance.created_at}; updated_at={m.provenance.updated_at}; "
                          f"sha256={m.provenance.digest}")
                emitter.out(m.body, end="\n" if not m.body.endswith("\n") else "")
            scan = " ".join(f"{k}:{v}" for k, v in sorted(proposed_scan.items()))
            emitter.out(f"proposed scan: {scan or '(none)'}")
            emitter.out(f"cache: requests={result.cache_stats['requests']} "
                  f"hits={result.cache_stats['cache_hits']} "
                  f"misses={result.cache_stats['cache_misses']}")
            if unparsed_requests is not None:
                emitter.out(f"unparsed REQUEST-like comments: {unparsed_requests}")
        return 1 if unparsed_requests else 0
    # watch
    from ..hosts import Binding, BindingStore

    if not args.to_session:
        raise ValueError("board watch requires --to-session for the exact controller binding")
    if not (args.state_dir / "hosts.json").is_file():
        raise ValueError("board watch requires an existing --state-dir containing hosts.json")
    if args.capture_watermark and args.watermark:
        raise ValueError("use either --capture-watermark or --watermark")
    binding = Binding(args.binding_id, "omp-controller", generation=args.generation,
                      run=args.run, actor=args.recipient_role, session=args.to_session)
    state = boards.initial_delivery_state(
        repository=args.repo, root_issue=args.issue, run=args.run,
        recipient_role=args.recipient_role, recipient_session=args.to_session,
        logical_board=args.board, binding_generation=args.generation,
        watermark=_board_marks(args.watermark))
    result = boards.watch_board_binding(
        reader, BindingStore(args.state_dir), binding, state,
        capture=args.capture_watermark, **policy)
    if args.json:
        emitter.out(json.dumps({
            "outcome": result.outcome.status if result.outcome else None,
            "binding": {"binding_id": binding.binding_id,
                        "generation": binding.generation, "session": binding.session},
            "batch": [m.comment_id for m in result.batch],
            "deliveries": [{"message_id": e.logical_id, "digest": e.digest,
                            "state": e.state, "receipt": e.receipt}
                           for e in result.state.journal
                           if e.classification in (boards.ACTIONABLE, boards.DUPLICATE_LOGICAL)],
            "frontier": [result.state.frontier_segment,
                         result.state.frontier_comment_id],
            "scan": {str(k): v for k, v in result.state.scan.items()},
            "pending": [e.key for e in result.pending],
            "conflicts": [e.key for e in result.conflicts],
            "next_mover": result.next_mover,
            "cache": result.read.cache_stats}, sort_keys=True))
    else:
        for m in result.read.messages:
            emitter.out(f"#{m.comment_id} issue {m.segment_issue} {m.classification}: {m.reason}")
        emitter.out(f"outcome: {result.outcome.status if result.outcome else '(no batch)'}")
        emitter.out(f"frontier: issue {result.state.frontier_segment} "
              f"comment {result.state.frontier_comment_id}")
        emitter.out(f"pending: {len(result.pending)}")
        if result.next_mover:
            emitter.out(f"next mover: {result.next_mover}")
    return 3 if result.pending else 0


def _host_command(args) -> int:
    """`otto host ...` (HB-3). Exit 0 accepted, 1 refused/unsupported, 3 unknown/blocked."""
    from hashlib import sha256
    from ..hosts import Binding, BindingStore, get_adapter
    from ..hosts.base import DeliveryResult, DeliveryStatus, LivenessStatus

    if not args.state_dir and args.host_command != "capabilities":
        raise ValueError("--state-dir is required (durable bindings, journal and restart budget)")
    if args.adapter == "omp-controller" and args.state_dir:
        args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = BindingStore(args.state_dir) if args.state_dir else None
    if args.host_command == "controller-serve":
        from ..hosts.omp_controller import ControllerError, serve_controller
        try:
            serve_controller(store, args.omp_executable)
        except (ControllerError, OSError) as exc:
            raise ValueError(str(exc)) from exc
        return 0
    if args.host_command == "controller-shutdown":
        from ..hosts.omp_controller import ControllerError, OmpControllerAdapter
        try:
            OmpControllerAdapter(store=store).shutdown()
        except (ControllerError, OSError) as exc:
            raise ValueError(str(exc)) from exc
        return 0
    backend = None
    if args.base_url:
        from ..hosts.omp_relay import CdpRelayBackend
        backend = CdpRelayBackend(args.base_url)
    adapter = get_adapter(args.adapter, store=store, backend=backend)

    def binding(required=True):
        if required and (store is None or store.get_binding(args.binding_id) is None):
            raise ValueError(f"unknown binding: {args.binding_id} (start it first)")
        # Never construct a successor identity from the current store head.
        # The adapter verifies the caller's expected generation/session under
        # the same lock as the operation; an old invocation cannot retarget.
        return Binding(args.binding_id or "", args.adapter,
                       native_id=getattr(args, "native_id", "") or "",
                       native_url=getattr(args, "url", "") or "",
                       generation=args.generation if args.generation is not None else 1,
                       session=args.session)

    def emit(payload, code):
        if args.json:
            emitter.out(json.dumps(payload, sort_keys=True))
        else:
            for key, value in payload.items():
                emitter.out(f"{key}: {value}")
        return code

    def delivery_code(status):
        return {DeliveryStatus.ACCEPTED: 0, DeliveryStatus.WOKEN: 0,
                DeliveryStatus.RESUMED: 0, DeliveryStatus.QUEUED: 0,
                DeliveryStatus.READ: 0, DeliveryStatus.UNKNOWN: 3}.get(status, 1)

    cmd = args.host_command
    if cmd == "capabilities":
        caps = adapter.capabilities(binding(required=False))
        return emit({"adapter": args.adapter,
                     "capabilities": {k: v.to_dict() for k, v in caps.items()}}, 0)
    if cmd == "start":
        # Pass the caller's actual identity to the adapter; it compares against
        # the authoritative record under the lifecycle lock. Never mutate the
        # recorded snapshot or silently substitute conflicting assignment fields.
        generation = args.generation if args.generation is not None else 1
        b = Binding(args.binding_id, args.adapter, run=args.run,
                    actor=args.actor, session=args.session,
                    governing_owner=args.governing_owner, native_id=args.native_id,
                    native_url=args.url, generation=generation,
                    custody="adopted" if args.adopt or args.native_id else "")
        if args.adapter == "omp-controller":
            if args.adopt:
                raise ValueError("omp-controller does not adopt live interactive sessions")
            b.custody = ""
            b.native_id = args.native_id or args.session
            result = adapter.start(b, predecessor_pid=args.predecessor_pid,
                                   confirmed_by=args.confirmed_by, retirement_evidence=args.retirement_evidence,
                                   changes_evidence=args.changes_evidence, confirmation_evidence=args.confirmation_evidence)
        else:
            result = adapter.start(b)
        return emit({**result.to_dict(), "native_id": b.native_id,
                     "url": b.native_url, "owned": b.owned}, delivery_code(result.status))
    if cmd == "deliver":
        text = (args.text_file.read_text() if args.text_file
                else args.text or "")
        computed = sha256(text.encode()).hexdigest()
        if args.digest and args.digest != computed:
            result = DeliveryResult(
                DeliveryStatus.REFUSED, args.binding_id,
                message_id=args.message_id, digest=args.digest,
                reason="supplied digest does not match the submitted text; "
                       "refusing to deliver under a tampered digest",
                next_mover="the caller: resend with the digest of the exact "
                           "text, or omit --digest")
            return emit(result.to_dict(), 1)
        digest = args.digest or computed
        result = adapter.deliver(binding(), args.message_id, digest, text, mode=args.mode)
        return emit(result.to_dict(), delivery_code(result.status))
    if cmd == "reconcile":
        result = adapter.reconcile(binding(), args.message_id, args.digest)
        return emit(result.to_dict(), delivery_code(result.status))
    if cmd == "observe":
        obs = adapter.observe(binding())
        code = 3 if obs.status in (LivenessStatus.BLOCKED, LivenessStatus.UNKNOWN) else 0
        return emit(obs.to_dict(), code)
    if cmd == "heartbeat":
        obs = adapter.heartbeat(binding(), store)
        code = 3 if obs.status in (LivenessStatus.BLOCKED, LivenessStatus.UNKNOWN) else 0
        return emit(obs.to_dict(), code)
    if cmd == "stop":
        result = adapter.stop(binding())
        return emit(result.to_dict(), delivery_code(result.status))
    if cmd == "artifacts":
        result = adapter.artifacts(binding())
        code = 0 if result.status == "retrieved" else 1
        return emit(result.to_dict(), code)
    if cmd == "schedule":
        table = json.loads(args.slot_table.read_text())
        readback = json.loads(args.readback.read_text()) if args.readback else None
        payload = adapter.schedule(binding(), table, installed=readback)
        # A generated plan is successful planning, never native installation.
        status = payload["installation"]["status"]
        code = 1 if status == "drift" else (3 if args.readback and status == "unknown" else 0)
        return emit(payload, code)
    if cmd == "restart":
        # The persisted budget gates the actual recovery path: crash
        # (automatic) recovery is refused before any host operation once
        # exhausted; deliberate/waiting resumes are not gated or counted.
        obs, result = adapter.recover(binding(), kind=args.kind, cap=args.cap)
        payload = obs.to_dict()
        if result is not None:
            payload["recovery"] = result.to_dict()
        if obs.status == LivenessStatus.BLOCKED or \
                (result is not None and result.status == DeliveryStatus.UNKNOWN):
            code = 3
        elif result is not None and result.status == DeliveryStatus.REFUSED:
            code = 1
        else:
            code = 0
        return emit(payload, code)
    raise ValueError(f"unknown host command: {cmd}")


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
        return 2
    import glob

    from ..config import DEFAULT_CHECK_IN, _DURATION
    from ..runtime.schedules import derive_from_paths, empty_table

    if args.default_check_in is not None and not _DURATION.fullmatch(args.default_check_in):
        emitter.err("otto schedules: --default-check-in must be a duration such as '3h' or "
              f"'30m': {args.default_check_in!r}")
        return 2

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
            return 3
        # No workspace declaration to read: the config default stands.
        default_check_in = DEFAULT_CHECK_IN if declared is None else declared

    table = (derive_from_paths(paths, default_check_in=default_check_in)
             if paths else empty_table())
    if args.json:
        emitter.out(json.dumps(table, indent=2, sort_keys=True))
    else:
        _render_derived_schedules(table, default_check_in)
    return 0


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
        return 2
    try:
        workspace = load_workspace(args.root, validate_registrations=False)
    except (OSError, ValueError) as exc:
        emitter.err(f"otto schedules export: the workspace declaration is invalid: {exc}")
        return 3
    try:
        projection = read_relay_projection(
            export_relay_projection(workspace, bindings=workspace.config.comms.bindings))
    except (ValueError, TypeError) as exc:
        emitter.err(f"otto schedules export: {exc}")
        return 3
    payload = json.dumps(projection, indent=2, sort_keys=True) + "\n"
    if args.out is not None:
        args.out.write_text(payload, encoding="utf-8")
        emitter.out(f"otto schedules export: wrote {len(projection['routes'])} route(s), "
              f"{len(projection['slots'])} slot(s) to {args.out}")
    else:
        sys.stdout.write(payload)
    return 0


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
        return 2
    if args.windows <= 0:
        emitter.err("otto adherence: --windows must be positive")
        return 2

    moment = datetime.now(timezone.utc)
    if args.now:
        try:
            moment = datetime.fromisoformat(str(args.now).replace("Z", "+00:00"))
        except ValueError as exc:
            emitter.err(f"otto adherence: --now is not a timestamp: {exc}")
            return 2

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
        return 0 if report["state"] == SERVED else 1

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
    return 0 if report["state"] == SERVED else 1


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
                return 2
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
        return 1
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
        return 0 if payload["ok"] else 1
    if not payload["ok"]:
        emitter.err(f"launch refused: {', '.join(payload['reasons']) or 'unknown reason'}")
        return 1
    # The launcher renders its own one-screen result, so the human line and the
    # `--json` payload cannot disagree. A `printed` backend already wrote the
    # whole copy-paste block to stdout ahead of this summary.
    emitter.out(payload["summary"], end="")
    return 0


def _claim_command(args) -> int:
    """`otto claim`: redeem one appointment into custody (exit 0 redeemed, 1 refused)."""
    from ..runtime import launch as launch_runtime

    payload = launch_runtime.claim_role(
        appointment_id=args.appointment,
        claimant=args.claimant or launch_runtime.default_claimant(),
        state_dir=args.state_dir, receipt_path=args.receipt_file)

    if args.json:
        emitter.out(json.dumps(payload, indent=2, sort_keys=True))
        return 0 if payload["ok"] else 1
    if not payload["ok"]:
        emitter.err(f"claim refused ({payload['reason']}): {payload['detail']}")
        return 1
    emitter.out(payload["summary"], end="")
    if payload.get("receipt_path"):
        emitter.out(f"receipt written: {payload['receipt_path']}")
    emitter.out(payload["receipt_markdown"], end="")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Dispatch an Otto command and return its exit status."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.version:
        emitter.out(f"otto {__version__}")
        return 0
    if args.command is None:
        exits.refuse("a command is required", parser=parser)
    if args.command == "check" and bool(args.base) != bool(args.event or args.body_file):
        exits.refuse("--base and one of --event or --body-file must be supplied together", parser=parser)
    try:
        if args.command == "plan":
            from ..plan_cli import run as run_plan
            return run_plan(args)
        if args.command in ("today", "work"):
            from ..dated_cli import run as run_dated
            return run_dated(args)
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
        if args.command == "settings":
            from ..config import _read_validator
            config, _, _ = _read_validator(args.root).declaration()
            emitter.out(json.dumps(_effective_settings(config), indent=2))
            return 0
        if args.command == "upgrade":
            return _upgrade_command(args)
        if args.command == "list" and args.root.is_dir():
            try:
                (args.root / "otto.toml").lstat()
            except FileNotFoundError:
                emitter.err("no otto.toml found")
                return 0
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
            return 0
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
            if args.board_command == "post":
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
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        emitter.err(str(exc))
        return 1


def console() -> None:
    """Run ``main`` and exit with its status — the ``python -m otto.cli`` door.

    The console script (``otto = otto.cli:main``) calls ``main`` directly;
    ``python -m otto.cli`` runs ``otto/cli/__main__.py``, which calls this. Both
    route the process status through the one helper, ``otto.exits.run``.
    """
    exits.run(main)


if __name__ == "__main__":
    console()
