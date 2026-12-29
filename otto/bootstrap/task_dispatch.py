"""``otto task ready|flow|pulse|queue`` and ``otto task ready --free``, as use cases.

One snapshot read through the workspace's registered dispatch readers, then a
view, a role queue or an admission preview. The CLI hands in its output sinks
(``out``/``err``), so this module renders to whatever stream it is given and
never imports :mod:`otto.cli`. Providers are the test and embedding seams.
"""
from __future__ import annotations

import json


def run_views(args, workspace, *, out, err, snapshot_provider=None, health_provider=None) -> int:
    """`otto task ready|flow|pulse`: one snapshot read, then a TD-4 view.

    ``pulse`` prints the Lead's twelve-line headline; ``--full`` keeps the event
    dump and ``--hours`` sets the window in the units the check-in is scheduled
    in. The headline's git reads are the workspace repository's: the dispatch
    record supplies the lanes, git supplies the cards and the silence.
    """
    from ..packs.delivery.dispatch_types import canonical_scope, utc
    from ..packs.delivery.dispatch_views import Window, flow_view, pulse_view, readiness_view, render_executive, render_flow, render_pulse, render_readiness, view_to_dict

    if snapshot_provider is None and getattr(workspace.config, "dispatch", None) is None:
        err("task views require a dispatch-opted workspace ([dispatch] in otto.toml)")
        return 1
    from ..declarations import Invocation
    arguments = {"at": args.at} if args.task_command == "pulse" and args.at else {}
    if args.task_command == "ready" and args.scope:
        # A named scope observes only its own boards; readiness reads one scope.
        arguments = {**arguments, "scope": args.scope}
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
        err(f"task view unavailable: {exc}")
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
            executive = executive_headline(workspace, snapshot, window, window_seconds, end)
        elif not scope.startswith("project:"):
            from ..packs.delivery.dispatch_views import executive_lanes, executive_view
            executive = executive_view(workspace=scope, hours=window_seconds / 3600, now=end,
                                       lanes=executive_lanes(snapshot, window, scope=scope))
        text = render_pulse(result) if args.full or executive is None else render_executive(executive)
    if args.json:
        payload = view_to_dict(result)
        if executive is not None:
            payload["executive"] = view_to_dict(executive)
        out(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        out(text, end="")
    return 0


def executive_headline(workspace, snapshot, window, window_seconds, end):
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


def run_admission(args, workspace, *, out, err, snapshot_provider=None, context_provider=None) -> int:
    """Read one registered snapshot and verified slot context; never reserve."""
    from ..declarations import Invocation, load_rule_registry
    from ..packs.delivery.dispatch_admission import evaluate_admission, plan_to_dict, render_admission
    from ..packs.delivery.dispatch_types import canonical_scope, utc

    if snapshot_provider is None and getattr(workspace.config, "dispatch", None) is None:
        err("task admission requires a dispatch-opted workspace ([dispatch] in otto.toml)")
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
            out(json.dumps(plan_to_dict(plan), ensure_ascii=False, indent=2, sort_keys=True))
        else:
            out(render_admission(plan), end="")
        return 1 if plan.slot_error else 0
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        err(f"task admission unavailable: {exc}")
        return 1


def run_queue(args, workspace, *, out, err, snapshot_provider=None, health_provider=None,
              obligations_provider=None) -> int:
    """`otto task queue`: one snapshot read, then TD-6b role queues."""
    from ..packs.delivery.dispatch_queues import build_queue, entry_to_dict, queue_to_dict, render_queue
    from ..packs.delivery.dispatch_types import canonical_scope, utc
    from ..packs.delivery.dispatch_views import Window

    if snapshot_provider is None and getattr(workspace.config, "dispatch", None) is None:
        err("task queue requires a dispatch-opted workspace ([dispatch] in otto.toml)")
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
        err(f"task queue unavailable: {exc}")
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
        out(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        if not view.complete:
            out("coverage=unknown")
        out(render_queue(entries), end="")
    return 0
