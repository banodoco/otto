"""``otto routing`` and ``otto launch``/``otto claim``: allocation and appointments.

P3-R1.2b moved these decisions and effects out of ``otto.cli``.  Routing reads
and steers the durable model allocation (one state format, no second one) and
carries one reviewed *routing change* through the same preview --> apply
contract the pack pin move and ``otto upgrade`` use; a launch renders the brief,
joins the standing-permission ledger through the comms resolver and mints the
appointment; a claim redeems it.  The CLI parses argv, calls one of these use
cases and renders nothing of its own.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .. import exits
from ..adaptations import STATE_ROOT
from ..config import load_workspace
from ..outcomes import Refused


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
    if command in ("preview", "apply", "undo"):
        return _routing_change_command(args)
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


# --------------------------------------------------------------------------- #
# One reviewed routing change: preview, reconcile, apply, undo
# --------------------------------------------------------------------------- #
#: What a change *found*: information a reviewer needs before deciding.
FINDING_DIRECT_EDITS = "direct-edits"
FINDING_NO_PROVENANCE = "no-provenance"
FINDING_CHANGED_DIGEST = "changed-digest-at-unchanged-version"
FINDING_VERSION_MOVED = "template-version-moved"
FINDING_REMOVED = "removed"
FINDING_ADDED = "added"
FINDING_MASKED = "masked-billing-preference"

#: Why a change cannot be applied as it stands. A blocker is a refusal:
#: ``apply`` writes nothing while one is reported.
BLOCKER_UNSETTLED = "unsettled"
BLOCKER_CANDIDATE_REFUSED = "candidate-refused"
BLOCKER_MASKED = FINDING_MASKED

#: The stamp one recorded change carries.
_STAMP = "%Y-%m-%dT%H:%M:%SZ"

#: The one recorded undo entry: the bytes one applied change replaced, beside
#: the workspace's other runtime state (``.otto/state/`` is the reserved,
#: gitignored root :mod:`otto.adaptations` owns).
UNDO_FILE = "routing-change.json"


def undo_record_path(root) -> Path:
    """The one undo entry for the workspace at ``root``."""
    return Path(root) / STATE_ROOT / UNDO_FILE


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_bytes(path: Path) -> bytes | None:
    """The bytes at ``path``, or ``None`` when there is no file there."""
    try:
        return Path(path).read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise Refused("routing-unreadable", f"{path}: {exc}") from None


def _write_bytes(path: Path, content: bytes) -> None:
    """Write ``content`` at ``path`` in one rename, so no reader sees a partial file.

    A forward change goes through ``otto.runtime.routing.materialize_routing``
    (the one writer of a rendered routing document); an undo restores bytes no
    plan produced, so it uses the same temporary-file-and-rename discipline
    directly.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.",
                                         suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _parse_document(raw: bytes, path: Path) -> dict:
    """One routing document read from disk, or a named refusal."""
    from ..runtime import routing as routing_runtime

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Refused("routing-unreadable", f"{path}: not UTF-8 text: {exc}") from None
    try:
        return routing_runtime.parse_routing_yaml(text)
    except ValueError as exc:
        raise Refused("routing-invalid", f"{path}: {exc}") from None


def workspace_template(root) -> str | None:
    """The organisation template a workspace's own ``otto.toml`` names, or ``None``."""
    from ..core.declaration_text import parse_declaration

    path = Path(root) / "otto.toml"
    if not path.is_file():
        return None
    try:
        data, _ = parse_declaration(path.read_text(encoding="utf-8"), str(path))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise Refused("routing-declaration", f"{path}: {exc}") from None
    organisation = data.get("organisation")
    name = organisation.get("name") if isinstance(organisation, dict) else None
    return str(name) if name else None


def _workspace_packs(root):
    """The workspace's own ``[[packs]]`` selection, or the wheel default alone."""
    from .. import templates

    if not (Path(root) / "otto.toml").is_file():
        return ()
    try:
        return templates.workspace_packs(root)
    except (OSError, ValueError) as exc:
        raise Refused("routing-packs", f"{Path(root) / 'otto.toml'}: {exc}") from None


def _default_identity(value):
    """The identity of one pinned default, however the caller holds it.

    ``otto.runtime.routing`` validates the value itself (and refuses a mapping
    whose recorded digest is not the digest of its text); this is only the
    identity a preview reports and a token is taken over, so a ``str``/``bytes``
    default is digest-only, exactly as the primitive reads it.
    """
    from ..runtime import routing as routing_runtime

    if isinstance(value, routing_runtime.RoutingDefault):
        return value
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if isinstance(value, str):
        return routing_runtime.RoutingDefault(text=value,
                                              digest=_sha256(value.encode("utf-8")))
    if isinstance(value, dict):
        return routing_runtime.RoutingDefault(
            text=str(value.get("text", "")), pack=str(value.get("pack", "")),
            template=str(value.get("template", "")), version=str(value.get("version", "")),
            digest=str(value.get("digest", "")), source=str(value.get("source", "")))
    raise Refused("routing-default",
                  "a pinned default is routing YAML text, a routing mapping or the "
                  "mapping otto.templates.pinned_routing returns")


def _candidate_default(workspace, *, default=None, template=None, candidate=None):
    """The pinned default a change comes from: passed in, named, or the workspace's."""
    from .. import templates

    if default is not None:
        return default
    name = template or workspace_template(workspace)
    if not name:
        raise Refused(
            "routing-template",
            "name the organisation template (--template NAME) or pin one under "
            "[organisation] in otto.toml")
    packs = (Path(candidate),) if candidate is not None else _workspace_packs(workspace)
    try:
        return templates.pinned_routing(name, packs=packs)
    except (OSError, ValueError) as exc:
        raise Refused("routing-template", str(exc)) from None


def _candidate_plan(workspace, default, *, path, intent, explicit, header):
    """The plan the caller's own decision produces, and why an unforced one was refused.

    ``plan_routing`` refuses to adopt a document it did not write (direct edits,
    no provenance at all) until the caller decides. The preview reports that
    refusal *and* shows what adopting the recorded intent would write, so the
    decision is made against a table rather than against a message.
    """
    from ..runtime import routing as routing_runtime

    try:
        plan = routing_runtime.plan_routing(workspace, default, path=path, intent=intent,
                                            explicit=explicit)
    except ValueError as exc:
        unsettled = str(exc)
    else:
        return plan, ""
    fallback = intent or (header["intent"] if header else "inherit")
    try:
        plan = routing_runtime.plan_routing(workspace, default, path=path, intent=fallback,
                                            explicit=explicit)
    except ValueError as exc:
        return None, str(exc)
    return plan, unsettled


def _recorded_table_digest(workspace, default, *, path) -> str | None:
    """The digest the provenance header records for the table as it stands.

    ``otto.runtime.routing`` records ``materialized`` as the canonical digest of
    the table it writes, so re-materializing the workspace's own table unchanged
    (``intent='replace'``, no explicit field) reads today's value back through
    the one canonicaliser. Comparing it with the header's own ``materialized``
    is the direct-edit test the primitive applies, reported rather than raised.
    """
    from ..runtime import routing as routing_runtime

    try:
        plan = routing_runtime.plan_routing(workspace, default, path=path, intent="replace",
                                            explicit={})
    except ValueError:
        return None
    return routing_runtime.routing_source(plan.document)["materialized"]


def _effective(decision) -> dict | None:
    """One route's effective binding, as a change reports it."""
    if not decision:
        return None
    if "error" in decision:
        return {"error": decision["error"]}
    selection = decision["selection"]
    return {"model": decision["binding"]["model"], "source": selection["source"],
            "chosen": selection["chosen"], "executor": selection["executor"],
            "billing": selection["billing"]}


def _route_rows(before_report, after_report) -> list[dict]:
    """Every route, its old effective binding beside its new one, for one target."""
    rows = []
    for name in sorted(set(before_report) | set(after_report)):
        old, new = _effective(before_report.get(name)), _effective(after_report.get(name))
        rows.append({"route": name, "before": old, "after": new, "changed": old != new})
    return rows


def _report_for(target, *, routing_table, path, allocation, workspace, state_path, project,
                now, capabilities, supported_executors) -> dict:
    """One target's decision per route, or ``{}`` when there is no table to read."""
    from ..runtime import allocation as allocation_runtime

    if routing_table is None:
        return {}
    report = allocation_runtime.status_report(
        routing=routing_table, routing_path=path, allocation=allocation, workspace=workspace,
        state_path=state_path, target=target, project=project, now=now,
        capabilities=(capabilities or {}).get(target),
        supported_executors=supported_executors)
    return report["routes"]


def _masked_routes(before_table, after_table, before_rows, after_rows) -> dict[str, dict]:
    """The routes whose default moved but whose *effective* local model would not.

    Both tables are already normalized, so ``model`` is the exact model either
    side declares. A local rail preference, credit window or override still
    resolves the route to the model it already ran, so the pin move changes
    nothing a reader sees until the preference changes too. That is a choice,
    not a silent result: the route is reported, and ``apply`` refuses until it
    is named.
    """
    masked: dict[str, dict] = {}
    for name, entry in ((after_table or {}).get("routes") or {}).items():
        previous = ((before_table or {}).get("routes") or {}).get(name)
        if previous is None or previous["model"] == entry["model"]:
            continue
        old, new = before_rows.get(name), after_rows.get(name)
        if not old or not new or "error" in old or "error" in new:
            continue
        if new["model"] == old["model"] and new["source"] != "canonical":
            masked[name] = {"model": new["model"], "source": new["source"],
                            "chosen": new["chosen"], "billing": new["billing"]}
    return masked


def _change_token(plan, path, default) -> str:
    """The identity a reviewed preview is applied by: these bytes, this default."""
    payload = {
        "path": str(path),
        "before": plan.before,
        "document": _sha256(plan.document.encode("utf-8")),
        "intent": plan.intent,
        "explicit": [[name, value] for name, value in plan.explicit],
        "default": {"pack": default.pack, "template": default.template,
                    "version": default.version, "digest": default.digest},
    }
    return _sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))


@dataclass(frozen=True)
class RoutingChange:
    """One reviewed routing change, computed without writing anything.

    ``plan`` is the primitive's own plan — ``None`` when even the unforced
    candidate is refused (a foreign pack, a dangling alias) — and carries the
    effective table readers would use plus the exact document text.
    ``header`` is the workspace's own recorded provenance, ``targets`` the
    effective route rows for each host target under the workspace's own rails,
    and ``token`` the identity ``apply`` compares: any other bytes, or any other
    declared default, is a different plan.
    """

    workspace: Path
    path: Path
    default: object
    requested_intent: str | None
    requested_explicit: object
    header: dict | None
    plan: object | None
    targets: dict
    findings: tuple
    blockers: tuple
    token: str | None

    @property
    def table(self):
        """The effective table readers would use, or ``None`` when none applies."""
        return None if self.plan is None else self.plan.table

    @property
    def document(self) -> str | None:
        """The exact text ``apply`` would write, or ``None``."""
        return None if self.plan is None else self.plan.document

    @property
    def changed(self) -> bool:
        """Whether applying would change the document's bytes."""
        return bool(self.plan is not None and self.plan.changed)

    def to_dict(self) -> dict:
        """A JSON-ready preview: identity, intent, per-target rows, findings, token."""
        default = _default_identity(self.default)
        plan = self.plan
        return {
            "operation": "routing-change",
            "applies": False,
            "workspace": str(self.workspace),
            "path": str(self.path),
            "source": {"pack": default.pack, "template": default.template,
                       "version": default.version, "digest": default.digest},
            "previous": None if self.header is None else {
                "pack": self.header["pack"], "template": self.header["template"],
                "version": self.header["version"], "digest": self.header["digest"],
                "intent": self.header["intent"],
                "explicit": sorted(self.header["explicit"])},
            "intent": None if plan is None else plan.intent,
            "explicit": ([] if plan is None
                         else [[name, value] for name, value in plan.explicit]),
            "changed": self.changed,
            "before_sha256": None if plan is None else (plan.before or None),
            "document_sha256": (None if plan is None
                                else _sha256(plan.document.encode("utf-8"))),
            "targets": self.targets,
            "findings": [dict(item) for item in self.findings],
            "blockers": [dict(item) for item in self.blockers],
            "preview": self.token,
        }

    def render(self) -> list[str]:
        """The human preview: identity, old versus new route per target, findings."""
        default = _default_identity(self.default)
        plan = self.plan
        lines = [f"preview only - nothing written; routing change for {self.path}"]
        source = f"{default.pack or '(no pack)'}/{default.template or '(no template)'}"
        if plan is None:
            lines.append(f"  candidate: {source} (refused before any table could be built)")
        else:
            lines.append(f"  candidate: {source}@{default.version} "
                         f"digest {default.digest[:12]}")
            lines.append(f"  intent: {plan.intent} "
                         f"(explicit: {', '.join(name for name, _ in plan.explicit) or 'none'})")
        for target, rows in self.targets.items():
            lines.append(f"  {target}:")
            for row in rows:
                lines.append(f"   {'*' if row['changed'] else ' '} {row['route']}: "
                             f"{_row_text(row['before'])} -> {_row_text(row['after'])}")
        for finding in self.findings:
            lines.append(f"  finding: {finding['code']}: {finding['detail']}")
        for blocker in self.blockers:
            lines.append(f"  blocked: {blocker['code']}: {blocker['detail']}")
        if self.token:
            lines.append(f"  preview token: {self.token} (pass --expect to apply this plan)")
        return lines


def _row_text(effective) -> str:
    """One route's effective binding, on one line."""
    if effective is None:
        return "(absent)"
    if "error" in effective:
        return f"refused ({effective['error']})"
    return f"{effective['model']} ({effective['source']}, {effective['executor']})"


def preview_routing_change(*, workspace, default=None, routing=None, template=None,
                           candidate=None, intent=None, explicit=None, allocation=None,
                           state_path=None, project=None, targets=("local", "ec2"), now=None,
                           capabilities=None, supported_executors=None) -> RoutingChange:
    """Compute, without writing anything, the change a workspace's next default makes.

    ``workspace`` is the workspace root and ``default`` the pinned default the
    change comes from — ``otto.templates.pinned_routing``'s mapping, its
    ``RoutingDefault``, or its text. With no ``default`` the workspace's own
    ``[organisation]`` pin names the template (``template=`` overrides it) and
    ``candidate=`` a pack tree whose declared default stands in for the
    installed bytes, so a pin move is reviewed before it lands.

    ``intent`` and ``explicit`` are the caller's decision, exactly as
    ``otto.runtime.routing`` takes them; with neither, the workspace's own
    recorded intent decides, and a document it did not write is reported as a
    blocker rather than adopted. Reported beside the candidate table: for each
    host target the old and new *effective* binding of every route with the
    source that won, the routes a change removes or adds, a changed declared
    digest at an unchanged version label, direct edits since the last
    materialization, and a masked billing preference. Nothing is fetched, no
    host is probed and no file is written.
    """
    from ..runtime import routing as routing_runtime

    root = Path(workspace)
    path = Path(routing) if routing is not None else root / routing_runtime.DEFAULT_FILENAME
    resolved = _candidate_default(root, default=default, template=template, candidate=candidate)
    identity = _default_identity(resolved)
    before = _read_bytes(path)
    previous = None if before is None else _parse_document(before, path)
    header = None if previous is None else routing_runtime.routing_source(previous)
    plan, unsettled = _candidate_plan(root, resolved, path=path, intent=intent,
                                      explicit=explicit, header=header)

    findings: list[dict] = []
    if header is not None:
        if header["digest"] != identity.digest:
            findings.append({
                "code": (FINDING_CHANGED_DIGEST if header["version"] == identity.version
                         else FINDING_VERSION_MOVED),
                "detail": f"the declared default moved from {header['pack']}/"
                          f"{header['template']}@{header['version']} "
                          f"({header['digest'][:12]}) to {identity.pack}/{identity.template}"
                          f"@{identity.version} ({identity.digest[:12]})"})
        current = _recorded_table_digest(root, resolved, path=path)
        if current is not None and current != header["materialized"]:
            findings.append({
                "code": FINDING_DIRECT_EDITS,
                "detail": f"{path} no longer matches the digest it recorded "
                          f"({header['materialized'][:12]} recorded, {current[:12]} now); "
                          "keep it locally, restore inheritance or stand it alone"})
    elif previous is not None:
        findings.append({
            "code": FINDING_NO_PROVENANCE,
            "detail": f"{path} records no provenance; adopting the default, keeping the "
                      "table or standing it alone is the caller's decision"})

    targets_report: dict[str, list[dict]] = {}
    earlier = None if previous is None else routing_runtime.normalize_routing(previous)
    for target in targets:
        after_rows = _report_for(
            target, routing_table=(None if plan is None else plan.table), path=path,
            allocation=allocation, workspace=root, state_path=state_path, project=project,
            now=now, capabilities=capabilities, supported_executors=supported_executors)
        before_rows = _report_for(
            target, routing_table=earlier, path=path, allocation=allocation, workspace=root,
            state_path=state_path, project=project, now=now, capabilities=capabilities,
            supported_executors=supported_executors)
        targets_report[target] = _route_rows(before_rows, after_rows)

    if earlier is not None and plan is not None:
        mine, theirs = set(earlier.get("routes") or {}), set(plan.table["routes"])
        for code, names in ((FINDING_REMOVED, sorted(mine - theirs)),
                            (FINDING_ADDED, sorted(theirs - mine))):
            if names:
                moved = ("no longer declared" if code == FINDING_REMOVED
                         else "newly declared")
                findings.append({"code": code, "routes": names,
                                 "detail": f"{moved} by the candidate: {', '.join(names)}"})

    blockers: list[dict] = []
    if plan is None:
        blockers.append({"code": BLOCKER_CANDIDATE_REFUSED, "detail": unsettled})
    elif unsettled:
        blockers.append({"code": BLOCKER_UNSETTLED, "detail": unsettled})
    chosen = set() if plan is None else {name for name, _ in plan.explicit}
    rows = {row["route"]: row for row in targets_report.get("local", ())}
    masked = _masked_routes(earlier, None if plan is None else plan.table,
                            {name: row["before"] for name, row in rows.items()},
                            {name: row["after"] for name, row in rows.items()})
    for name, effective in sorted(masked.items()):
        findings.append({
            "code": FINDING_MASKED, "routes": [name],
            "detail": f"route {name!r} would still run {effective['model']} through "
                      f"{effective['chosen']} ({effective['source']}, billing "
                      f"{effective['billing']}); the local preference hides the change"})
        if not any(field.startswith(f"routes.{name}.") for field in chosen):
            blockers.append({
                "code": BLOCKER_MASKED, "routes": [name],
                "detail": f"route {name!r} resolves to {effective['model']} through a local "
                          "rail preference; name what it should run (--explicit "
                          f"routes.{name}.model=MODEL) before applying"})
    return RoutingChange(workspace=root, path=path, default=identity,
                         requested_intent=intent, requested_explicit=explicit, header=header,
                         plan=plan,
                         targets=targets_report, findings=tuple(findings),
                         blockers=tuple(blockers),
                         token=None if plan is None else _change_token(plan, path, identity))


def apply_routing_change(*, expect=None, **keywords) -> dict:
    """Apply one reviewed change, atomically, or refuse before writing a byte.

    The plan is recomputed from the bytes in front of us and applied through
    ``otto.runtime.routing.materialize_routing`` (plan, validate, one atomic
    write). ``expect`` is the reviewed preview token: any other workspace state,
    or any other declared default, is refused as a stale preview rather than
    silently re-enrolled. The bytes the change replaces are recorded first, so
    ``undo_routing_change`` puts them back even if the write is interrupted.
    """
    from ..runtime import routing as routing_runtime

    change = preview_routing_change(**keywords)
    if change.blockers:
        raise Refused("routing-blocked",
                      "; ".join(f"{item['code']}: {item['detail']}"
                                for item in change.blockers))
    if expect is not None and expect != change.token:
        raise Refused(
            "stale-preview",
            f"the workspace changed since that preview (reviewed {str(expect)[:12]}, now "
            f"{str(change.token)[:12]}); review it again and apply the new plan")
    record = _record_change(change)
    routing_runtime.materialize_routing(change.workspace, change.default, path=change.path,
                                        intent=change.requested_intent,
                                        explicit=change.requested_explicit)
    payload = change.to_dict()
    payload.update({"operation": "routing-apply", "applies": True, "undo": record,
                    "applied": change.changed})
    return payload


def _record_change(change) -> dict:
    """Record the bytes this change replaces, beside the workspace's runtime state."""
    prior = _read_bytes(change.path)
    identity = _default_identity(change.default)
    plan = change.plan
    record = {
        "version": 1,
        "path": str(change.path),
        "before": None if prior is None else base64.b64encode(prior).decode("ascii"),
        "before_sha256": "" if prior is None else _sha256(prior),
        "after_sha256": _sha256(plan.document.encode("utf-8")),
        "applied_at": datetime.now(timezone.utc).strftime(_STAMP),
        "intent": plan.intent,
        "explicit": [[name, value] for name, value in plan.explicit],
        "source": {"pack": identity.pack, "template": identity.template,
                   "version": identity.version, "digest": identity.digest},
    }
    path = undo_record_path(change.workspace)
    _write_bytes(path, (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return {**record, "record": str(path)}


def _load_record(path: Path) -> dict | None:
    """One recorded change, validated, or ``None`` when nothing is recorded."""
    raw = _read_bytes(path)
    if raw is None:
        return None
    try:
        record = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Refused("routing-undo-invalid", f"{path}: {exc}") from None
    if not isinstance(record, dict) or not {"path", "before", "before_sha256",
                                            "after_sha256", "applied_at"} <= set(record):
        raise Refused("routing-undo-invalid",
                      f"{path}: not a recorded routing change; delete it to start again")
    return record


def undo_routing_change(*, workspace, routing=None) -> dict:
    """Put back exactly the bytes the last applied change replaced.

    Re-runnable: a document already at the recorded prior state is a clean
    no-op, and a document that has moved on since the change was applied is
    refused rather than silently clobbered.
    """
    root = Path(workspace)
    document = Path(routing) if routing is not None else None
    record_path = undo_record_path(root)
    record = _load_record(record_path)
    if record is None:
        raise Refused("routing-undo", f"no routing change is recorded at {record_path}")
    if document is not None and str(document) != record["path"]:
        raise Refused("routing-undo",
                      f"the recorded change is for {record['path']}, not {document}")
    document = Path(record["path"]) if document is None else document
    current = _read_bytes(document)
    digest = "" if current is None else _sha256(current)
    payload = {"operation": "routing-undo", "path": str(document),
               "record": str(record_path), "applied_at": record["applied_at"],
               "intent": record.get("intent"), "source": record.get("source")}
    if digest == record["before_sha256"]:
        return {**payload, "status": "already-restored", "sha256": digest or None}
    if digest != record["after_sha256"]:
        raise Refused(
            "routing-undo-refused",
            f"{document} changed since {record['applied_at']} (recorded "
            f"{record['after_sha256'][:12]}, now {digest[:12] or 'absent'}); review the "
            "change again rather than reverting over it")
    if record["before"] is None:
        try:
            document.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise Refused("routing-undo-refused", f"{document}: {exc}") from None
        return {**payload, "status": "restored", "sha256": None, "removed": True}
    _write_bytes(document, base64.b64decode(record["before"]))
    return {**payload, "status": "restored", "sha256": record["before_sha256"],
            "removed": False}


def _explicit_fields(pairs) -> dict:
    """Parse ``PATH=VALUE`` arguments the way the routing file itself reads a value."""
    from ..runtime import routing as routing_runtime

    values: dict = {}
    for pair in pairs:
        name, separator, text = str(pair).partition("=")
        if not separator or not name.strip():
            raise Refused("routing-explicit", f"expected PATH=VALUE, got {pair!r}")
        values[name.strip()] = routing_runtime.parse_routing_yaml(f"value: {text}")["value"]
    return values


def _change_keywords(args) -> dict:
    """The keyword arguments one ``preview``/``apply`` reads from the parsed CLI."""
    return {
        "workspace": args.workspace if args.workspace is not None else args.root,
        "routing": args.routing,
        "template": args.template,
        "candidate": args.candidate,
        "intent": args.intent,
        "explicit": _explicit_fields(args.explicit) if args.explicit else None,
        "allocation": args.allocation,
        "state_path": _routing_state_path(args),
        "project": args.project,
        "targets": tuple(args.target or ("local", "ec2")),
    }


def _routing_change_command(args) -> int:
    """``otto routing preview|apply|undo``: one reviewed change, in the repo's own terms."""
    workspace = args.workspace if args.workspace is not None else args.root
    if args.routing_command == "undo":
        payload = undo_routing_change(workspace=workspace, routing=args.routing)
        if args.json:
            emitter.out(json.dumps(payload, indent=2, sort_keys=True))
            return exits.OK
        verb = ("removed the local document" if payload.get("removed")
                else "already at the recorded state")
        emitter.out(f"undo: {payload['status']} ({verb}); {payload['path']}")
        return exits.OK
    keywords = _change_keywords(args)
    if args.routing_command == "apply":
        payload = apply_routing_change(expect=args.expect, **keywords)
        if args.json:
            emitter.out(json.dumps(payload, indent=2, sort_keys=True))
            return exits.OK
        emitter.out(f"applied {payload['path']} "
                    f"({'written' if payload['applied'] else 'unchanged'})")
        for finding in payload["findings"]:
            emitter.out(f"  finding: {finding['code']}: {finding['detail']}")
        emitter.out(f"  undo record: {payload['undo']['record']}")
        return exits.OK
    change = preview_routing_change(**keywords)
    if args.json:
        emitter.out(json.dumps(change.to_dict(), indent=2, sort_keys=True))
    else:
        emitter.out("\n".join(change.render()))
    return exits.FAILURE if change.blockers else exits.OK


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
