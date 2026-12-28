"""Read the same plan at the terminal and over JSON. Writes require explicit verbs."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path

from . import dated_cli, dated_source, exits, plan


def add_command(commands):
    p = commands.add_parser(
        "plan", help="plan tomorrow, a day or a week across dated work",
        description="Show tomorrow by default. Choose a private view or a granted collection.",
        epilog="Examples: otto plan tomorrow --actor person:owner | otto plan all --view waiting | "
               "otto plan reprioritise A --priority 1 --actor role:producer",
        allow_abbrev=False)
    p.add_argument("when", nargs="?", choices=("today", "tomorrow", "week", "all",
                                              "reprioritise", "preview"),
                   help="period, or an explicit source edit command")
    p.add_argument("value", nargs="?", help="item for reprioritise or a JSON change set for preview")
    dates = p.add_mutually_exclusive_group()
    dates.add_argument("--day", metavar="YYYY-MM-DD", help="one local calendar day")
    dates.add_argument("--week", nargs="?", const="", metavar="YYYY-MM-DD",
                       help="seven days starting here, default this Monday")
    dates.add_argument("--overdue", action="store_true", help="all open, overdue deadlines")
    p.add_argument("--due-only", action="store_true",
                   help="confirmed action deadlines and separately labelled untyped deadlines")
    p.add_argument("--zone", default=os.environ.get("OTTO_ZONE", "UTC"),
                   help="IANA display zone (OTTO_ZONE or UTC)")
    p.add_argument("--at", help="reference instant with offset, e.g. 2027-01-10T09:00:00Z")
    p.add_argument("--json", action="store_true", help="emit one machine-readable plan")
    who = p.add_mutually_exclusive_group()
    who.add_argument("--actor", help="next actor, lead in lead view, or local editor for changes")
    who.add_argument("--me", action="store_true", help="use OTTO_ACTOR, e.g. person:owner")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--workspace", action="append", metavar="PATH",
                        help="read a private workspace you own directly, repeat to combine")
    source.add_argument("--collection", type=Path, help="trusted portfolio registry for one audience")
    p.add_argument("--audience", help="exact audience for the collection")
    p.add_argument("--source", action="append", help="one workspace's relative companion, repeatable")
    p.add_argument("--org", action="append", help="workspace name or granted alias, repeatable")
    p.add_argument("--initiative", help="initiative label")
    p.add_argument("--project", help="project, piece or document slug, typed key or public alias")
    p.add_argument("--block", help="block and all nested members, or granted group label")
    p.add_argument("--item", help="unique short ID or qualified key")
    p.add_argument("--view", choices=plan.VIEWS, help="narrow the list by role or state")
    p.add_argument("--group-by", choices=plan.GROUPS, help="group without duplicating tasks")
    p.add_argument("--sort", choices=plan.SORTS, help="chronology, rank or immediate releases")
    p.add_argument("--dependencies", action="store_true", help="include local links and source detail")
    p.add_argument("--priority", choices=("1", "2", "3", "4", "5", "inherit"),
                   help="for reprioritise only, 1 is highest")
    p.add_argument("--apply", metavar="PREVIEW_ID", help="apply one reviewed local rank change")


def _editor(args, actor):
    from .plan_changes import preview_batch, reprioritise

    selectors = ("collection", "audience", "source", "org", "initiative", "project",
                 "block", "item", "view", "sort", "group_by", "day", "week")
    if ((args.workspace and args.when != "preview")
            or any(getattr(args, key) is not None for key in selectors) or args.dependencies
            or args.due_only or args.overdue):
        raise ValueError("use --root before plan for one local edit, without read filters")
    if not args.value:
        raise ValueError("provide an item ID or a change set")
    at = args.at if args.at is not None else datetime.now(timezone.utc).isoformat()
    dated_source.instant(at)
    if args.when == "reprioritise":
        if args.priority is None:
            raise ValueError("specify --priority 1 through 5, or inherit")
        value = None if args.priority == "inherit" else int(args.priority)
        return reprioritise(args.root, args.value, value, actor=actor, at=at, zone=args.zone,
                            apply=args.apply)
    if args.apply is not None or args.priority is not None:
        raise ValueError("a change set only produces a review patch")
    spec = dated_cli._change(args.value)
    if set(spec) != {"changes"}:
        raise ValueError("provide a JSON object with a changes list")
    if args.workspace:
        from .plan_changes import preview_workspaces
        return preview_workspaces(args.workspace, spec["changes"], actor=actor, at=at, zone=args.zone)
    return preview_batch(args.root, spec["changes"], actor=actor, at=at, zone=args.zone)


def _read(args, actor):
    if args.value is not None or args.apply is not None or args.priority is not None:
        raise ValueError("use plan reprioritise ITEM --priority N to preview a rank change")
    if args.when and (args.day is not None or args.week is not None or args.overdue):
        raise ValueError("select a single planning period")
    if args.dependencies and args.collection is not None:
        raise ValueError("dependencies are available only in the owning workspace")
    if args.collection is not None and args.source:
        raise ValueError("a collection selects its own sources")
    when = args.when or "tomorrow"
    if args.week is not None:
        when = "week"
    elif args.overdue or (args.when is None and (args.item or args.view == "unscheduled")):
        when = "all"
    if args.view == "unscheduled" and (when != "all" or args.day or args.overdue or args.due_only):
        raise ValueError("use plan all --view unscheduled without a date filter")
    roots = () if args.collection is not None else args.workspace or [args.root]
    return plan.build(
        roots, when=when, day=args.day, week=args.week or None, at=args.at, zone=args.zone,
        actor=actor, collection=args.collection, audience=args.audience, paths=args.source,
        orgs=args.org, initiative=args.initiative, project=args.project, block=args.block,
        item=args.item, view=args.view or "all", group_by=args.group_by or (
            "day" if when == "week" else "none"), sort=args.sort or "date",
        due_only=args.due_only, overdue=args.overdue)


def run(args, *, out):
    """Render one plan through the caller's single writer.

    ``out`` is ``otto.cli.emitter.out``, injected rather than imported: this
    module is the ``application`` stratum and must not reach ``otto.cli``.
    """
    if args.workspace:
        args.workspace = [Path(dated_source._text(root, "workspace")) for root in args.workspace]
    actor = args.actor
    if args.me:
        actor = os.environ.get("OTTO_ACTOR")
        if not actor:
            raise ValueError("set OTTO_ACTOR to your typed identity or use --actor person:owner")
    if actor is not None:
        if ":" not in actor:
            actor = "person:" + actor
        dated_source.actor(actor)
    editing = args.when in ("reprioritise", "preview")
    try:
        report = _editor(args, actor) if editing else _read(args, actor)
    except OverflowError:
        raise ValueError("date outside supported range") from None
    if args.json:
        out(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    elif editing and "workspaces" in report:
        for workspace, patch in report["workspaces"].items():
            out(f"\n{workspace}  ·  preview only")
            dated_cli._print_edit(patch, out)
    elif editing:
        dated_cli._print_edit(report, out)
    else:
        from .plan_text import render
        out(render(report, dependencies=args.dependencies))
    return exits.OK
