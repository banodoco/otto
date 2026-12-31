"""``otto routing`` and ``otto launch``/``otto claim``: allocation and appointments.

P3-R1.2b moved these decisions and effects out of ``otto.cli``.  Routing reads
and steers the durable model allocation (one state format, no second one); a
launch renders the brief, joins the standing-permission ledger through the comms
resolver and mints the appointment; a claim redeems it.  The CLI parses argv,
calls one of these use cases and renders nothing of its own.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import exits
from ..config import load_workspace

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


def run(args) -> int:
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

        profile = launch_runtime.load_host_profile() if args.target == "local" else None
        supported = launch_runtime.supported_local_executors(profile=profile)
        specs = profile.backend_config("local").get("executors", {}) if profile else {}
        capabilities = (allocation_runtime.TargetCapabilities(
            "local", supported, frozenset(allocation_runtime.TRANSPORTS))
            if specs else None)
        return emit(allocation_runtime.status_report(
            routing_path=args.routing, allocation_path=args.allocation,
            workspace=args.workspace, state_path=_routing_state_path(args), target=args.target,
            project=args.project, capabilities=capabilities,
            supported_executors=supported))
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


def launch(args) -> int:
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
        release=args.release, lane=args.lane, projects=args.project, task=args.task,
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


def claim(args) -> int:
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
