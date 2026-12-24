"""``otto packs`` — the pack verbs — and ``otto tool``, the isolated runner.

``check`` (PK-3) validates one pack's ``pack.toml`` and tree through the pure
data layer in :mod:`otto.pack_manifest`. ``list``, ``show``, ``add`` and
``remove`` (PK-4a) read and edit the workspace's ``[[packs]]`` selection:
``add`` vendors a ``git`` pack at its exact commit under ``.otto/packs/<id>/``
(or records a ``local`` or ``wheel`` entry) and appends one ``[[packs]]`` table
to ``otto.toml``; ``remove`` is a **preview only** — the destructive apply and
its deselect-before-delete proof land with the safe-removal transaction
(PK-4b-core). ``otto tool`` (PK-7) runs one *declared* tool of one selected pack
out of process under the ref-only ``.otto/trust.toml`` grant, checked by
:mod:`otto.tool_runner`; it spawns nothing the grant does not name. ``ratchet``
(PK-8) reads or advances one check's tracked ``objective_score`` floor in
``.otto/ratchet.toml``: raising is free, and lowering is a **floor change** the
verb writes only when the same host-attested approval record the ``packs-ratchet``
check consults (named by ``OTTO_TRUSTED_RATCHET_APPROVAL``) covers it exactly;
with no such record the verb refuses, because free text is never an authority.
``check`` additionally refuses the governed blind-review flags
(``--run-batches``, ``--external-start``, ``--external-submission``), because a
pack declares checks but never governs a candidate round. ``update`` (PK-10) is a
**preview** of one pin move — the per-file diff of the vendored bytes, the passes
that reopen, the new items the workspace has not selected, and the trust step a
declared tool needs — and writes nothing; the safe update transaction lands with
``PK-4b-core``. :func:`pack_inputs` is the pack block ``otto settings`` reports.
``status``, ``decline`` and ``reopen`` (PK-11b) are the adaptation queue's durable
surface: ``status`` refreshes the durable clock (:mod:`otto.adaptations`) and
routes the due obligations to one owner each (:mod:`otto.dispatch_queues`),
``decline`` writes the one legal skip as a visible provenance shard, and
``reopen`` returns a skipped pass to the queue. The verbs live here, not in
``otto/cli.py``, so the pack surface grows without touching the shared CLI.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

from . import adaptations, dispatch_queues, tool_runner
from .inventory import compose_workspace as _compose_workspace
from .pack_manifest import (PackRefused, RATCHET_APPROVAL_ACTION, RATCHET_PATH,
                            declared_items, diff_pack_trees, load_pack,
                            pack_digest, plan_remove, ratchet_scope, ratchet_state,
                            refused_review_operation, verify_selection)

__all__ = ["add_arguments", "add_tool_arguments", "compose_workspace", "run",
           "run_tool", "plan_update", "pack_inputs"]


def compose_workspace(workspace, *, package_root=None, core=()):
    """Compose one resolved workspace's ``[[packs]]`` for the readers (PK-5b).

    ``otto.inventory`` is pure engine and never imports the workspace layer, so
    the CLI's composition root builds the one inventory here and threads it to
    every reader a command runs. A wheel pack resolves under ``package_root``,
    which the caller names with the same value the readers use. With no
    ``[[packs]]`` selected the composed layer list is exactly the wheel-plus-
    workspace pair, so every reader's output is byte-identical.
    """
    return _compose_workspace(workspace.root, workspace, package_root=package_root,
                              core=core)


def add_arguments(parser) -> None:
    """Register the ``packs`` verbs on the shared top-level parser."""
    commands = parser.add_subparsers(dest="packs_command", required=True)
    check = commands.add_parser(
        "check", help="validate one pack's pack.toml and tree",
        description="Load and validate a pack's pack.toml and prove its tree "
                    "holds no symlink or escaping path.")
    check.add_argument(
        "path", nargs="?", default=".",
        help="pack directory or pack.toml, relative to the workspace root "
             "(default: the workspace root itself)")
    check.add_argument("--json", action="store_true",
                       help="emit the validated manifest as JSON")
    # A pack declares checks; it never governs a candidate round. These three
    # governed blind-review operations are refused by name (PK-8): Otto alone
    # dispatches investigation_batches, and only its review-start/review-verdict
    # lifecycle may spend or clear a candidate round.
    check.add_argument("--run-batches", action="store_true",
                       help="run governed blind-review batches (refused: Otto alone dispatches them)")
    check.add_argument("--external-start", action="store_true",
                       help="start an external review (refused)")
    check.add_argument("--external-submission", action="store_true",
                       help="submit results externally (refused)")
    listing = commands.add_parser(
        "list", help="list the workspace's [[packs]] selection",
        description="List every [[packs]] entry with its origin, selected data "
                    "and whether its recorded bytes are current.")
    listing.add_argument("--json", action="store_true", help="emit JSON")
    show = commands.add_parser(
        "show", help="show one selected pack",
        description="Show one [[packs]] entry, its manifest and its tracked "
                    "overrides and binding answers.")
    show.add_argument("id", help="the pack id")
    show.add_argument("--json", action="store_true", help="emit JSON")
    add = commands.add_parser(
        "add", help="add one pack to [[packs]]",
        description="Add a pack. A git pack is fetched at its exact commit, "
                    "vendored under .otto/packs/<id>/ and recorded with the "
                    "sha256 of the vendored tree; a local pack must already "
                    "exist there; a wheel pack is pinned by the Otto release. "
                    "Selecting data is explicit: --select names it, and no "
                    "wildcard or dependency is activated implicitly.")
    add.add_argument("id", help="the pack id (lowercase kebab-case)")
    add.add_argument("--origin", required=True, choices=("wheel", "git", "local"))
    add.add_argument("--repo", help="git origin: the repository to fetch")
    add.add_argument("--commit", help="git origin: the exact commit (40 or 64 hex)")
    add.add_argument("--select", action="append", default=[], metavar="NAME",
                     help="data to activate; repeatable, no wildcards")
    remove = commands.add_parser(
        "remove", help="preview removing one pack (writes nothing)",
        description="Preview what removing a pack would touch and refuse. This "
                    "verb never writes: the destructive apply lands with the "
                    "safe-removal transaction.")
    remove.add_argument("id", help="the pack id")
    remove.add_argument("--json", action="store_true", help="emit JSON")
    update = commands.add_parser(
        "update", help="preview a pin move (writes nothing)",
        description="Preview what moving a pack to another revision would touch: "
                    "the per-file diff of its vendored bytes, the passes that "
                    "reopen, the new items the workspace has not selected and the "
                    "trust step a declared tool needs. This verb never writes: the "
                    "safe update transaction lands with PK-4b-core.")
    update.add_argument("id", nargs="?",
                        help="the pack id (default: every selected pack)")
    update.add_argument("--repo",
                        help="git origin: the repository to fetch the candidate "
                             "from (default: the recorded one)")
    update.add_argument("--commit",
                        help="git origin: the exact candidate commit (40 or 64 hex)")
    update.add_argument("--json", action="store_true", help="emit JSON")
    ratchet = commands.add_parser(
        "ratchet", help="read or advance one check's objective_score floor",
        description="Read or move the tracked ratchet floor for one (pack, check). "
                    "Raising is free. Lowering is a floor change, written only "
                    "when the host-attested approval record the packs-ratchet "
                    "check consults (named by OTTO_TRUSTED_RATCHET_APPROVAL) "
                    "covers exactly this lowering at this head SHA; with no such "
                    "record the verb refuses. Free text is never an authority.")
    ratchet.add_argument("pack", help="the pack id")
    ratchet.add_argument("check", help="the declared check id")
    ratchet.add_argument("--floor", type=float,
                         help="the new floor (raising is free; lowering needs a "
                              "verified host-attested approval record)")
    ratchet.add_argument("--json", action="store_true", help="emit JSON")
    status = commands.add_parser(
        "status", help="show the adaptation queue and the visible declines",
        description="Refresh the durable adaptation clock (.otto/state/queue.toml) "
                    "from the selected packs' recorded passes and declared "
                    "obligations, route every due obligation to exactly one owner, "
                    "and list the declined passes that stay visible. The queue is "
                    "recomputed from the tree; a pin move is previewed by "
                    "`packs update`.")
    status.add_argument("--json", action="store_true", help="emit JSON")
    status.add_argument("--now", metavar="ISO",
                        help="the clock to evaluate against (default: now, UTC)")
    status.add_argument("--lease-store", dest="lease_store", type=Path,
                        help="the runtime wake/lease store to read, when the "
                             "workspace has one (never written to)")
    decline = commands.add_parser(
        "decline", help="record the one legal skip for a pass (writes a shard)",
        description="Decline one pass: writes its tracked provenance shard in "
                    "state declined with the owner authority that authorized the "
                    "skip. A decline stays visible until it is reopened.")
    decline.add_argument("id", help="the pack id")
    decline.add_argument("pass_id", metavar="PASS",
                         help="the pass (semantic) id, as recorded under "
                              ".otto/provenance/<pack>/")
    decline.add_argument("--authority", required=True,
                         help="the owner authority ref that authorized the skip")
    decline.add_argument("--json", action="store_true", help="emit JSON")
    reopen = commands.add_parser(
        "reopen", help="return a declined pass to the queue (writes a shard)",
        description="Reopen one declined pass: its shard returns to `selected`, so "
                    "the next `packs status` opens it on a fresh clock.")
    reopen.add_argument("id", help="the pack id")
    reopen.add_argument("pass_id", metavar="PASS", help="the pass (semantic) id")
    reopen.add_argument("--json", action="store_true", help="emit JSON")


def add_tool_arguments(parser) -> None:
    """Register ``otto tool`` — run one *declared* pack tool in isolation."""
    parser.add_argument("id", help="the declared tool id (from a selected pack's pack.toml)")
    parser.add_argument("operation", help="the declared operation to run")
    parser.add_argument(
        "argv", nargs="*", help=argparse.SUPPRESS, metavar="passthrough")
    # ``--root`` is the global workspace root, so the tool's declared input root
    # needs its own name: a subparser default would silently clobber it.
    parser.add_argument("--input-root", dest="input_root", default=".",
                        help="the declared input root, workspace-relative (default: the root)")
    parser.add_argument("--out", action="append", default=[], metavar="PATH",
                        help="a declared output path; repeatable")
    parser.add_argument("--json", action="store_true", help="emit the run record as JSON")


def run(root: Path, args, config=None) -> int:
    """Dispatch a ``packs`` verb; return the process exit status.

    ``config`` is the ``otto.config`` module, injected by ``otto/cli.py`` (the
    same seam ``otto impact`` uses) so this application-layer module never
    imports the workspace layer back into a cycle. ``check`` needs none.
    """
    if args.packs_command == "check":
        return _check(root, args)
    if args.packs_command in _SELECTION_VERBS:
        try:
            return _SELECTION_VERBS[args.packs_command](Path(root), args, config)
        except (PackRefused, ValueError) as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 1
    if args.packs_command == "ratchet":
        try:
            return _ratchet(Path(root), args)
        except (PackRefused, ValueError) as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 1
    raise ValueError(f"unknown packs command: {args.packs_command}")


def run_tool(root: Path, args, config) -> int:
    """Run one declared pack tool in isolation; return the child's exit status.

    The resolution is deliberately narrow: the tool must be *declared* by one
    selected pack (never chosen by a free-form argument) and the operation must
    be in that declaration. Execution authority and the byte check live in
    :mod:`otto.tool_runner`, so this verb can only ever ask, never grant.
    """
    root = Path(root)
    try:
        workspace = _workspace(root, config)
        declaration, pack_root = _declared_tool(root, workspace, args.id, config)
        if args.argv:
            raise tool_runner.ToolRefused(
                tool_runner.OPERATION_NOT_DECLARED,
                f"operation not declared: {args.id!r} takes no free-form arguments, "
                f"got {args.argv!r}")
        status = tool_runner.run_tool(
            args.id, args.operation, declared=declaration, pack_root=pack_root,
            workspace=workspace.root, root=args.input_root, outputs=tuple(args.out))
    except (tool_runner.ToolRefused, PackRefused, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    record = {"tool": args.id, "operation": args.operation, "root": args.input_root,
              "outputs": list(args.out), "exit": status}
    if args.json:
        print(json.dumps(record, indent=2))
    else:
        print(f"{args.id} {args.operation}: exit {status}")
    return status


def _declared_tool(root: Path, workspace, tool_id: str, config):
    """Resolve ``tool_id`` to ``(declaration, bytes root)`` over the selection.

    A pack declares its own tools (``[[contributes.tools]]``); a declaration is
    inert data, so this only finds *what* may be asked. Two selected packs
    declaring the same tool id is refused rather than silently ordered, because
    each names different bytes.
    """
    found = []
    for selection in workspace.config.packs:
        pack_root = _pack_bytes_root(root, selection, config)
        try:
            manifest = load_pack(pack_root)
        except PackRefused:
            continue  # a bad or unvendored pack is reported by `otto packs check`
        for declaration in tool_runner.declared_tools(manifest.contributes, pack=manifest.id):
            if declaration.id == tool_id:
                found.append((declaration, pack_root))
    if not found:
        raise tool_runner.ToolRefused(
            tool_runner.UNKNOWN_TOOL,
            f"unknown tool: no selected pack declares a tool {tool_id!r}")
    if len(found) > 1:
        raise tool_runner.ToolRefused(
            tool_runner.AMBIGUOUS_TOOL,
            f"ambiguous tool: {len(found)} selected packs declare {tool_id!r}")
    return found[0]


def _pack_bytes_root(root: Path, selection, config) -> Path:
    """Where one selected pack's bytes live: vendored, local, or in the wheel."""
    if selection.origin == "wheel":
        return Path(__file__).resolve().parent / "packs" / selection.id
    vendor = selection.vendor or config.pack_vendor_path(selection.id)

    return root / vendor


def _bytes_roots(root: Path, selections, config) -> dict[str, Path]:
    """Every selection's bytes root, by the one resolver ``otto tool`` uses."""
    return {entry.id: _pack_bytes_root(root, entry, config) for entry in selections}


def _check(root: Path, args) -> int:
    for flag, operation in (("run_batches", "run-batches"),
                            ("external_start", "external-start"),
                            ("external_submission", "external-submission")):
        if getattr(args, flag, False):
            print(f"refused: {refused_review_operation(operation)}",
                  file=sys.stderr)
            return 1
    path = Path(args.path)
    if not path.is_absolute():
        path = Path(root) / path
    try:
        manifest = load_pack(path)
        digest = pack_digest(manifest.root)
    except PackRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({
            "id": manifest.id,
            "version": manifest.version,
            "name": manifest.name,
            "applies_to": list(manifest.applies_to),
            "requires": {
                "capabilities": list(manifest.requires_capabilities),
                "packs": list(manifest.requires_packs),
                "rules": list(manifest.requires_rules),
            },
            "bindings": [binding.id for binding in manifest.bindings],
            "digest": digest,
        }, indent=2))
    else:
        print(f"{manifest.id} v{manifest.version}: ok ({digest[:12]})")
    return 0


def _ratchet(root: Path, args) -> int:
    """Read or advance one ``(pack, check)`` floor in the tracked ratchet state.

    Raising (or setting an initial floor) is free. Lowering is a floor change:
    the verb writes it only when **the same verifier the ``packs-ratchet`` check
    consults** proves a host-attested owner approval for exactly this
    ``pack.check:from->to`` at this head SHA (the record named by
    ``OTTO_TRUSTED_RATCHET_APPROVAL``). Free text is never an authority, and with
    no verified record the verb refuses rather than writing state nothing honours.
    """
    state, problems = ratchet_state(root)
    if problems:
        print(f"refused: {problems[0]}", file=sys.stderr)
        return 1
    current = state.get(args.pack, {}).get(args.check)
    if args.floor is None:
        if args.json:
            print(json.dumps({"pack": args.pack, "check": args.check,
                              "floor": current}, indent=2))
        else:
            shown = "unset" if current is None else f"{current:g}"
            print(f"{args.pack}.{args.check}: floor {shown}")
        return 0
    if current is not None and args.floor < current:
        from . import permissions

        covered = permissions.verified_ratchet_approval(
            root, action=RATCHET_APPROVAL_ACTION,
            scope=ratchet_scope(args.pack, args.check, current, args.floor))
        if covered is None:
            print(
                f"refused: lowering {args.pack}.{args.check} from {current:g} to "
                f"{args.floor:g} needs a broker-verified owner approval bound to this "
                f"exact change and head SHA; the host attests it on "
                f"{permissions.RATCHET_APPROVAL_ENV} (an in-tree or free-text approval "
                f"is never an authority)", file=sys.stderr)
            return 1
    _write_ratchet(root, args.pack, args.check, args.floor)
    if args.json:
        print(json.dumps({"pack": args.pack, "check": args.check,
                          "floor": args.floor}, indent=2))
    else:
        print(f"{args.pack}.{args.check}: floor {args.floor:g}")
    return 0


def _write_ratchet(root: Path, pack: str, check: str, floor: float) -> None:
    """Rewrite the tracked ratchet state with one advanced floor.

    Keys are quoted so an id with a dot round-trips. Only floors are written: an
    approval is never recorded here, because the one authority a floor change may
    cite is the host-attested record the ``packs-ratchet`` check verifies.
    """
    state, _ = ratchet_state(root)
    state.setdefault(pack, {})[check] = floor
    lines: list[str] = []
    for pack_id in sorted(state):
        lines.append(f"[{json.dumps(pack_id)}]")
        lines.extend(f"{json.dumps(name)} = {value!r}"
                     for name, value in sorted(state[pack_id].items()))
    path = root / RATCHET_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, "\n".join(lines) + "\n")


def _workspace(root: Path, config):
    return config.load_workspace(root, validate_registrations=False)


def _status(root: Path, selection) -> list[dict]:
    return [{"code": r.code, "detail": r.detail} for r in verify_selection(root, selection)]


def _selection_row(root: Path, selection) -> dict:
    problems = _status(root, selection)
    return {"id": selection.id, "origin": selection.origin,
            "select": list(selection.select), "vendor": selection.vendor,
            "commit": selection.commit, "sha256": selection.sha256,
            "current": not problems, "problems": problems}


def _list(root: Path, args, config) -> int:
    rows = [_selection_row(root, entry) for entry in _workspace(root, config).config.packs]
    if args.json:
        print(json.dumps(rows, indent=2))
    elif not rows:
        print("no packs selected")
    for row in ([] if args.json else rows):
        state = "current" if row["current"] else "STALE: " + row["problems"][0]["detail"]
        chosen = ", ".join(row["select"]) or "nothing selected"
        print(f"{row['id']}\t{row['origin']}\t{chosen}\t{state}")
    return 0 if all(row["current"] for row in rows) else 1


def _show(root: Path, args, config) -> int:
    entry = next((e for e in _workspace(root, config).config.packs if e.id == args.id), None)
    if entry is None:
        raise PackRefused("unselected", f"no [[packs]] entry for {args.id!r}")
    row = _selection_row(root, entry)
    override = Path(".otto") / "overrides" / f"{entry.id}.toml"
    row["override"] = override.as_posix() if (root / override).is_file() else None
    bindings = Path("bindings") / entry.id
    row["bindings"] = bindings.as_posix() if (root / bindings).is_dir() else None
    row["name"] = None
    if entry.vendor and (root / entry.vendor / "pack.toml").is_file():
        try:
            manifest = load_pack(root / entry.vendor)
        except PackRefused:
            pass
        else:
            row["name"], row["version"] = manifest.name, manifest.version
    if args.json:
        print(json.dumps(row, indent=2))
    else:
        for key, value in row.items():
            print(f"{key}: {value}")
    return 0 if row["current"] else 1


def _remove(root: Path, args, config) -> int:
    plan = plan_remove(root, _workspace(root, config).config.packs, args.id)
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print(f"preview only - nothing written; remove {plan['id']} ({plan['origin']}):")
        for path in plan["would_delete"]:
            print(f"  delete {path}")
        if plan["would_delete_override"]:
            print(f"  delete {plan['would_delete_override']}")
        if plan["workspace_owned_kept"]:
            print(f"  keep {plan['workspace_owned_kept']}/ (the workspace's own answers)")
        if plan["local_pack_is_workspace_authored"]:
            print("  WARNING: a local pack is workspace-authored; removing it deletes the only copy")
        if plan["deselect_first"]:
            print(f"  deselect first: {', '.join(plan['selected'])} still active")
        for blocker in plan["blockers"]:
            print(f"  blocked: {blocker}")
    return 1 if plan["blockers"] else 0


def _update(root: Path, args, config) -> int:
    """Preview one pin move; never writes to the workspace."""
    selections = _workspace(root, config).config.packs
    if args.id is None:
        if args.commit or args.repo:
            raise PackRefused("manifest", "--commit/--repo name one pack: give its id")
        plan = plan_update(root, selections, bytes_roots=_bytes_roots(root, selections, config))
    else:
        chosen = next((entry for entry in selections if entry.id == args.id), None)
        if chosen is None:
            raise PackRefused("unselected", f"no [[packs]] entry for {args.id!r}")
        if args.commit is None:
            if args.repo:
                raise PackRefused(
                    "manifest",
                    f"--repo names the candidate repository for {args.id!r}: pass --commit too")
            plan = plan_update(root, selections, bytes_roots=_bytes_roots(root, selections, config),
                               only=args.id)
        else:
            if chosen.origin != "git":
                holder = ("the Otto release" if chosen.origin == "wheel"
                          else "the workspace")
                raise PackRefused(
                    "manifest",
                    f"only a git pack moves by --commit; the {chosen.origin} pack "
                    f"{args.id!r} is pinned by {holder}")
            repo = args.repo or chosen.repo
            if not repo:
                raise PackRefused("manifest", f"{args.id}: no recorded repo; pass --repo")
            # Staged outside the workspace: a preview fetches the candidate bytes
            # to diff them and leaves the workspace untouched.
            stage_parent = Path(tempfile.mkdtemp(prefix="otto-pack-update-"))
            try:
                stage = _fetch(root, args.id, repo, args.commit, stage_parent=stage_parent)
                plan = plan_update(root, selections, bytes_roots=_bytes_roots(root, selections, config),
                                   candidate_roots={args.id: stage / args.id},
                                   candidates={args.id: args.commit})
            finally:
                shutil.rmtree(stage_parent, ignore_errors=True)
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        _print_update(plan)
    return 1 if plan["blockers"] else 0


def _print_update(plan: dict) -> None:
    print("preview only - nothing written; packs update:")
    if not plan["packs"]:
        print("  no packs selected - nothing to preview")
        return
    for row in plan["changes"]:
        moved = row["before"] != row["after"]
        print(f"  {row['key']}: {row['before'] or 'unpinned'} -> "
              f"{row['after'] or 'unpinned'}{'' if moved else ' (unchanged)'}")
        for diff in (d for d in plan["vendored_diffs"] if d["pack"] == row["key"]):
            for change in diff["files"]:
                print(f"    {change['status']} {change['path']}")
            if not diff["files"]:
                print("    (vendored bytes identical)")
        for reopened in (r for r in plan["pack_passes_reopened"] if r["pack"] == row["key"]):
            print(f"    reopen pass {reopened['pass']} ({', '.join(reopened['triggers'])})")
    for item in plan["unselected_new_items"]:
        print(f"  new, unselected: {item['kind']} {item['id']} ({item['pack']}); "
              "listed, never applied")
    step = plan["trust_step"]
    if step["required"]:
        for tool in step["tools"]:
            state = ("granted" if tool["granted"]
                     else "NOT granted" if tool["bound"] else "unbound: no bytes to check")
            print(f"  trust step: {step['path']} must grant tool {tool['tool']} "
                  f"({tool['pack']}) - {state}")
    else:
        print(f"  trust step: none ({step['detail']})")
    for blocker in plan["blockers"]:
        print(f"  blocked: {blocker}")


def _clock(args) -> datetime:
    """The clock a verb evaluates against: the caller's ``--now``, else the wall clock."""
    return getattr(args, "now", None) or datetime.now(timezone.utc)


def _declared_rows(manifest) -> tuple:
    """The ``[[contributes.obligations]]`` rows one pack's manifest declares (§15)."""
    contributes = getattr(manifest, "contributes", None) or {}
    return tuple(contributes.get("obligations") or ())


def _declared_obligations(entry, manifest) -> list["adaptations.QueueItem"]:
    """The obligations one selected pack declares (contract §15), as queue records.

    A declared obligation is the pack's own schedule — a role, a period and the
    condition that clears it — so it is raised by the selection itself and its
    owner is the role the pack names, not the generic adaptation owner.
    """
    items = []
    for row in _declared_rows(manifest):
        missing = [key for key in ("id", "role", "due", "clear") if not row.get(key)]
        if missing:
            raise PackRefused(
                "obligation", f"{entry.id}: a declared obligation is missing "
                f"{', '.join(missing)}")
        items.append(adaptations.QueueItem(
            pack=entry.id, semantic=str(row["id"]), role=str(row["role"]),
            due=str(row["due"]), clear=str(row["clear"]), causes=("select",)))
    adaptations.check_schedules(
        [{"id": item.semantic, "role": item.role, "due": item.due} for item in items])
    return items


def _recorded_shards(root: Path, entry) -> list["adaptations.Shard"]:
    """The tracked provenance shards one selected pack records, verified on read."""
    directory = adaptations.shard_path(root, entry.id, "").parent
    if not directory.is_dir():
        return []
    return [adaptations.load_shard(root, entry.id, path.name[: -len(".toml")])
            for path in sorted(directory.glob("*.toml"))]


def _recorded_inputs(shard) -> tuple:
    """Every input one shard's pass relied on (contract §6)."""
    return shard.facts + tuple(item for binding in shard.bindings
                               for item in binding.inputs)


def _reopened_item(shard) -> "adaptations.QueueItem":
    """The queue record a reopened pass raises: due again, owned generically."""
    declared = adaptations.ADAPTATION_OBLIGATION
    return adaptations.QueueItem(
        pack=shard.pack, semantic=shard.semantic, role=str(declared["role"]),
        due=str(declared["due"]), clear=str(declared["clear"]), state="selected",
        causes=("select",))




def _pack_revision(root: Path, entry, config) -> str:
    """One selected pack's current revision: its pin, else the digest of its bytes.

    A pinned (``git``/``wheel``) pack is identified by the revision it is pinned
    to; a ``local`` pack has no pin, so its revision is the digest of the bytes
    on disk. Either way a shard's ``pack:<id>`` input compares equal while the
    pack is unchanged, and a pin move is exactly what re-opens a pass.
    """
    directory = _pack_bytes_root(root, entry, config)
    if entry.commit:
        return entry.commit
    return pack_digest(directory) if directory.is_dir() else ""


def _raised_obligations(root: Path, selections, config) -> list["adaptations.QueueItem"]:
    """The queue the trusted tree raises for the selection right now.

    Two sources, both *recomputed* rather than kept in a second ledger: the
    obligations each selected pack declares (contract §15), and the passes its
    recorded provenance shards show as due against the tree — evaluated through
    the one due core, with every recorded input supplied at its recorded digest
    but the pack's own revision read from the tree, so an unchanged pack raises
    nothing and a pin move re-opens exactly the passes it should.

    A pass whose shard is ``declined`` contributes nothing: the skip stays
    visible as its tracked shard and owes no work until :func:`reopen_pass`
    returns it, and a reopened pass is due again by that act alone.

    The fact, target and declaration inputs a shard also records are compared by
    whichever reader resolves those facts for the workspace (the ``bindings/``
    answers and the Facts block: PK-9a's join and PK-12's recorder); a pack verb
    does not invent them. A pack whose bytes the workspace cannot read
    contributes nothing here; ``packs list`` already refuses it by name.
    """
    raised: list[adaptations.QueueItem] = []
    for entry in selections:
        manifest = _safe_manifest(_pack_bytes_root(root, entry, config))
        if manifest is not None:
            raised.extend(_declared_obligations(entry, manifest))
        revision = _pack_revision(root, entry, config)
        for shard in _recorded_shards(root, entry):
            if shard.state == "declined":
                continue
            inputs = _recorded_inputs(shard)
            pass_ = adaptations.Pass(shard.pack, shard.semantic, shard.state, inputs)
            workspace = _update_workspace(entry, inputs, {entry.id: revision})
            items = list(adaptations.adaptation_queue([pass_], workspace))
            if not items and "reopen" in shard.triggers:
                items = [_reopened_item(shard)]
            raised.extend(items)
    return raised


def _comms_readers(workspace):
    """The comms readers routing consults: ``(line, session, escalation)``.

    All three read the CL-1 comms projection the workspace already resolved
    (``CommsConfig.bindings``: a role's board, its session and the assignment it
    reports to), so routing never invents a recipient: a role that binds to no
    board or session, or to more than one, resolves to ``None`` and the escalated
    copy is simply not raised.
    """
    comms = getattr(workspace.config, "comms", None)
    bindings = tuple((comms.bindings if comms is not None else {}).values())

    def line(role, purpose):
        boards = sorted({b.board for b in bindings if b.role == role and b.board})
        return f"{role}@{boards[0]}" if len(boards) == 1 else None

    def session(role):
        sessions = sorted({b.session for b in bindings if b.role == role and b.session})
        return sessions[0] if len(sessions) == 1 else None

    def escalation(role):
        chain, seen, current = [], {role}, role
        while True:
            parents = sorted({b.reports_to for b in bindings
                              if b.role == current and b.reports_to})
            if len(parents) != 1 or parents[0] in seen:
                return tuple(chain)
            current = parents[0]
            seen.add(current)
            chain.append(current)

    return line, session, escalation


def _runtime_readers(path):
    """The runtime readers routing consults: ``(lease, wake)``, from one store.

    ``otto.wake``'s ``LeaseStore`` *is* the runtime's wake-and-lease record (one
    lease names its ``wake_id`` and generation), so both readers project the one
    document: an obligation whose owner holds a live lease is being worked and is
    not escalated again. The store is read ONLY — a pack verb never acquires,
    renews or releases a lease, and a store that cannot be read yields no
    observation rather than an invented one.
    """
    if path is None:
        return None, None
    from .wake import LeaseStore
    store = LeaseStore(path)

    def current():
        try:
            return store.read()
        except Exception:  # a runtime store this verb cannot read proves nothing
            return None

    def lease(role, scope):
        held = current()
        return held if held is not None and held.role == role and held.live(time.time()) else None

    def wake(role, scope):
        held = current()
        if held is None or held.role != role:
            return None
        return f"{held.wake_id}@{int(held.acquired_at)}"

    return lease, wake


def _queue_status(root: Path, args, config) -> int:
    """Refresh the durable adaptation queue, route it, and show the visible declines.

    The queue is *computed*: ``status`` recomputes what the trusted tree raises,
    advances the durable clock (:func:`otto.adaptations.advance_queue`) — keeping
    every open item's ``opened_at``, so a repeated or concurrent read can never
    reset an escalation deadline — and writes it back through the one merge-safe
    writer. Routing reuses the one base queue (:mod:`otto.dispatch_queues`):
    exactly one owner per obligation, the 24-hour ``daily`` boundary marked, and
    the next role up the declared chain seeing the same identity once it
    escalates. Declines are read from their tracked shards, so a skip stays
    visible until it is reopened.
    """
    workspace = _workspace(root, config)
    moment = _clock(args)
    previous = adaptations.read_queue(root)
    queue = adaptations.advance_queue(
        previous, _raised_obligations(root, workspace.config.packs, config), now=moment)
    adaptations.write_queue(root, queue, previous=previous)
    line, session, escalation = _comms_readers(workspace)
    lease, wake = _runtime_readers(getattr(args, "lease_store", None))
    view = dispatch_queues.route_adaptation_queue(
        queue, scope=f"workspace:{workspace.config.name}", line=line, session=session,
        escalation=escalation, lease=lease, wake=wake, now=moment)
    declined = adaptations.declined_passes(root)
    payload = {
        "queue": adaptations.QUEUE_FILE,
        "clock": view.now.isoformat(),
        "entries": [dispatch_queues.entry_to_dict(entry) for entry in view.entries],
        "escalated": [dispatch_queues.entry_to_dict(entry)
                      for role in sorted({entry.next_up() for entry in view.entries
                                          if entry.next_up()})
                      for entry in dispatch_queues.role_queue(view, role)
                      if entry.escalated_from],
        "declined": [{"pack": shard.pack, "pass": shard.semantic,
                      "authority": shard.approval, "triggers": list(shard.triggers)}
                     for shard in declined],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        _print_status(payload)
    return 0


def _print_status(payload: dict) -> None:
    print(f"adaptation queue ({payload['queue']}); clock {payload['clock']}")
    if not payload["entries"]:
        print("  nothing due")
    for entry in payload["entries"]:
        due = entry["due_at"] or entry["due_basis"]
        print(f"  {entry['owner_role']}: {entry['obligation_id']} due {due} "
              f"overdue={str(entry['overdue']).lower()}")
        for item in entry["evidence"]:
            print(f"    evidence {item}")
    for entry in payload["escalated"]:
        print(f"  escalated to {entry['escalated_from']}'s next role: "
              f"{entry['obligation_id']} (owner {entry['owner_role']})")
    if payload["declined"]:
        print("declined (visible until reopened):")
    for row in payload["declined"]:
        print(f"  {row['pack']}/{row['pass']} by {row['authority']}")


def _decline(root: Path, args, config) -> int:
    """Write the one legal skip: a visible ``declined`` provenance shard.

    A decline is recorded against a *pass* — the adaptation work a shard
    replays. A pack's declared obligation (§15) is its own schedule and not a
    pass, and the two share one identity namespace, so declining one by name is
    refused here rather than left to collide with the raised declaration.
    """
    workspace = _workspace(root, config)
    entry = next((e for e in workspace.config.packs if e.id == args.id), None)
    if entry is None:
        raise PackRefused("unselected", f"no [[packs]] entry for {args.id!r}")
    directory = _pack_bytes_root(root, entry, config)
    if not directory.is_dir():
        raise PackRefused(
            "bytes", f"{args.id}: no bytes on disk to bind the decline to")
    declared = {str(row.get("id")) for row in _declared_rows(_safe_manifest(directory))}
    if args.pass_id in declared:
        raise PackRefused(
            "declared-obligation",
            f"{args.id}/{args.pass_id}: that is a declared obligation, not a pass; "
            "a decline records a skipped adaptation pass")
    revision = _pack_revision(root, entry, config)
    shard = adaptations.Shard(
        pack=args.id, semantic=args.pass_id, state="selected",
        prior_revision=revision, prior_digest=pack_digest(directory),
        target_revision=revision, triggers=("declined",))
    path = adaptations.decline_pass(root, shard, authority=args.authority)
    if args.json:
        print(json.dumps({"pack": args.id, "pass": args.pass_id,
                          "state": "declined", "authority": args.authority,
                          "shard": str(path)}, indent=2))
    else:
        print(f"declined {args.id}/{args.pass_id} by {args.authority}: {path}")
    return 0


def _reopen(root: Path, args, config) -> int:
    """Return a declined pass to the queue (its next opening starts a fresh clock)."""
    shard = adaptations.reopen_pass(root, args.id, args.pass_id)
    if args.json:
        print(json.dumps({"pack": shard.pack, "pass": shard.semantic,
                          "state": shard.state}, indent=2))
    else:
        print(f"reopened {shard.pack}/{shard.semantic}: state {shard.state}")
    return 0


def _add(root: Path, args, config) -> int:
    pack_vendor_path = config.pack_vendor_path
    selected = _workspace(root, config).config.packs
    pack_id = args.id
    if any(entry.id == pack_id for entry in selected):
        raise PackRefused("duplicate", f"{pack_id!r} is already in [[packs]]")
    fields = {"id": pack_id, "origin": args.origin}
    if args.select:
        fields["select"] = list(args.select)
    stage = None
    vendor = root / pack_vendor_path(pack_id)
    try:
        if args.origin == "git":
            if not args.repo or not args.commit:
                raise PackRefused("manifest", "a git pack needs --repo and --commit")
            if vendor.exists() or vendor.is_symlink():
                raise PackRefused("exists", f"{pack_vendor_path(pack_id)} already exists")
            stage = _fetch(root, pack_id, args.repo, args.commit)
            manifest = load_pack(stage / pack_id)
            if manifest.id != pack_id:
                raise PackRefused("identity", f"the fetched pack declares id {manifest.id!r}")
            fields.update(repo=args.repo, commit=args.commit,
                          vendor=pack_vendor_path(pack_id), sha256=pack_digest(stage / pack_id))
        elif args.origin == "local":
            if args.repo or args.commit:
                raise PackRefused("manifest", "a local pack takes no --repo or --commit")
            if load_pack(vendor).id != pack_id:
                raise PackRefused("identity", f"{pack_vendor_path(pack_id)}/pack.toml declares another id")
            fields["path"] = pack_vendor_path(pack_id)
        elif args.repo or args.commit:
            raise PackRefused("manifest", "a wheel pack is pinned by the Otto release: no --repo or --commit")
        path = root / "otto.toml"
        text = path.read_text(encoding="utf-8")
        text += ("" if text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n")
        text += "[[packs]]\n" + "".join(f"{key} = {_toml(value)}\n" for key, value in fields.items())
        data, source = config.parse_declaration(text)
        config.WorkspaceReader(root, data, source).declaration()  # the edited file must still mean exactly this
        if stage is not None:
            vendor.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / pack_id, vendor)
        try:
            _write(path, text)
        except BaseException:
            if stage is not None:  # no selection records these bytes: leave none behind
                shutil.rmtree(vendor, ignore_errors=True)
            raise
    finally:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)
    print(f"added {pack_id} ({args.origin})" + (f" at {fields['commit'][:12]}" if args.origin == "git" else ""))
    return 0


def plan_update(root: Path, selections, *, bytes_roots=None, candidate_roots=None,
                candidates=None, only: str | None = None) -> dict:
    """Preview a pin move over the selected packs. Reads only; writes nothing.

    ``bytes_roots`` maps a pack id to where its bytes live (:func:`_pack_bytes_root`);
    ``candidate_roots`` maps a pack id to a staged directory holding the bytes a
    pin move would bring, and ``candidates`` maps a pack id to the revision those
    bytes would pin; a pack absent from ``candidates`` does not move and
    contributes no diff. The four things the preview must name are computed from
    the existing layers rather than re-derived here: the per-file vendored diff
    from the pack engine (:mod:`otto.pack_manifest`), the reopened passes from
    the provenance core (:mod:`otto.adaptations`), and the trust step from the
    trust adapter (:mod:`otto.tool_runner`). ``applies`` is always ``False``:
    the safe update transaction lands with ``PK-4b-core``.
    """
    bytes_roots, candidate_roots = dict(bytes_roots or {}), dict(candidate_roots or {})
    candidates = dict(candidates or {})
    packs = [entry for entry in selections if only is None or entry.id == only]
    vendored_diffs: list[dict] = []
    reopened: list[dict] = []
    unselected: list[dict] = []
    changes: list[dict] = []
    blockers: list[str] = []
    tools: list[dict] = []
    for entry in packs:
        vendor = bytes_roots.get(entry.id) or (root / entry.vendor if entry.vendor else None)
        candidate = candidate_roots.get(entry.id)
        old_manifest = _safe_manifest(vendor)
        new_manifest = _safe_manifest(candidate) if candidate is not None else old_manifest
        if candidate is not None and new_manifest is None:
            blockers.append(f"{entry.id}: the candidate bytes declare no valid pack.toml, "
                            "so none of what they would bring can be listed")
        if candidate is not None:
            if vendor is None:
                blockers.append(
                    f"{entry.id}: the pack has no bytes root on disk (a wheel "
                    "pack with no vendored tree), so its per-file diff cannot "
                    "be computed")
            else:
                vendored_diffs.append({"pack": entry.id, "from": entry.commit,
                                       "to": candidates.get(entry.id),
                                       "files": diff_pack_trees(vendor, candidate)})
        pack_reopened = _reopened_passes(root, entry, candidates)
        reopened.extend(pack_reopened)
        unselected.extend(_unselected_new_items(entry, old_manifest, new_manifest))
        if new_manifest is not None:
            # The grant binds the exact bytes ``otto tool`` will hash, so a tool
            # row carries the digest of the tree a run would use (the staged
            # candidate when a move is previewed, otherwise the pack's own
            # vendored, local or in-wheel tree). A grant for other bytes is not a
            # grant for these, and bytes we cannot read leave the step unbound.
            bytes_dir = candidate if candidate is not None else vendor
            digest = (pack_digest(bytes_dir)
                      if bytes_dir is not None and bytes_dir.is_dir() else None)
            tools.extend({"pack": entry.id, "tool": declaration.id,
                          "operations": list(declaration.operations),
                          "sha256": digest}
                         for declaration in tool_runner.declared_tools(
                             new_manifest.contributes, pack=entry.id))
        blockers.extend(f"{entry.id}: {problem['code']} - {problem['detail']}"
                        for problem in _status(root, entry))
        changes.append({"section": "packs", "key": entry.id, "before": entry.commit,
                        "after": candidates.get(entry.id, entry.commit),
                        "requires_resolution": False,
                        "pack_passes_reopened": [row["pass"] for row in pack_reopened]})
    return {
        "operation": "update",
        "applies": False,
        "packs": [entry.id for entry in packs],
        "vendored_diffs": vendored_diffs,
        "pack_passes_reopened": reopened,
        "unselected_new_items": unselected,
        "trust_step": _trust_step(root, tools),
        "changes": changes,
        "blockers": blockers,
        "scope": "preview only; the safe update transaction (PK-4b-core) applies",
    }


def pack_inputs(root: Path, config) -> dict:
    """The pack block ``otto settings`` reports: selection, trust grants, floors.

    One read-only view over the same engine (:func:`_selection_row`,
    :func:`ratchet_state`, :mod:`otto.tool_runner`) the ``packs`` verbs use, so
    ``otto settings`` and ``otto packs list`` cannot drift. ``config`` is the
    ``otto.config`` module injected by the CLI seam. A pack contributes selection
    and data, never authority, so an upgrade cannot widen any of these.
    """
    rows = [_selection_row(root, entry)
            for entry in _workspace(root, config).config.packs]
    grants, refused = _trust_grants(root)
    return {
        "packs": rows,
        "trust": {"path": tool_runner.TRUST_PATH,
                  "commit": grants.commit if grants else None,
                  "tools": [grant.tool for grant in (grants.grants if grants else ())],
                  "refused": refused},
        "ratchet": {pack: dict(checks) for pack, checks in ratchet_state(root)[0].items()},
        "scope": "pack selection, trust grants and check floors; a pack "
                 "contributes inert data, never authority",
    }


def _safe_manifest(directory: Path | None):
    """The manifest at ``directory``, or ``None`` when there is nothing to read."""
    if directory is None:
        return None
    try:
        return load_pack(directory)
    except PackRefused:
        return None


def _reopened_passes(root: Path, entry, candidates) -> list[dict]:
    """The passes of ``entry`` a pin move to ``candidates`` re-opens.

    The recorded inputs a pass relied on come from its tracked provenance shard
    (:mod:`otto.adaptations`); the candidate revision is the only input a pin
    move changes, so every other recorded input is supplied at its recorded
    digest and only ``update``/``base`` can fire. A pack that is not moving has
    no candidate and no reopened pass.
    """
    if entry.id not in candidates:
        return []
    directory = adaptations.shard_path(root, entry.id, "").parent
    if not directory.is_dir():
        return []
    rows = []
    for path in sorted(directory.glob("*.toml")):
        shard = adaptations.load_shard(root, entry.id, path.name[: -len(".toml")])
        recorded = shard.facts + tuple(
            item for binding in shard.bindings for item in binding.inputs)
        pass_ = adaptations.Pass(shard.pack, shard.semantic, shard.state, recorded)
        due = adaptations.evaluate(pass_, _update_workspace(entry, recorded, candidates))
        if due.due and set(due.triggers) & {"update", "base"}:
            rows.append({"pack": entry.id, "pass": shard.semantic,
                         "triggers": list(due.triggers), "state": due.state})
    return rows


def _update_workspace(entry, recorded, candidates) -> "adaptations.Workspace":
    """The trusted state a pin move is evaluated against: recorded inputs, moved pin."""
    by_prefix = {
        "fact:": {},
        "target:": {},
        "binding:": {},
    }
    for item in recorded:
        for prefix, table in by_prefix.items():
            if item.name.startswith(prefix):
                table[item.name[len(prefix):]] = item.digest
    return adaptations.Workspace(
        revisions={entry.id: candidates[entry.id]},
        facts=by_prefix["fact:"], targets=by_prefix["target:"],
        declarations=by_prefix["binding:"],
        selected=frozenset({entry.id}))


def _unselected_new_items(entry, old_manifest, new_manifest) -> list[dict]:
    """Items the candidate declares that are both new and not selected.

    An item is *new* when the currently vendored manifest does not already
    declare it, and *unselected* when the workspace's ``select`` list does not
    name it. Selection is explicit, so a new item is listed and never applied.
    """
    if new_manifest is None:
        return []
    known = ({(item["kind"], item["id"]) for item in declared_items(old_manifest)}
             if old_manifest is not None else set())
    return [{"pack": entry.id, "kind": item["kind"], "id": item["id"],
             "selected": False, "applies": False}
            for item in declared_items(new_manifest)
            if (item["kind"], item["id"]) not in known and item["id"] not in entry.select]


def _trust_grants(root: Path) -> tuple:
    """``(grants, refusal)`` for ``.otto/trust.toml`` read where ``otto tool`` reads it.

    :func:`otto.tool_runner.run_tool` reads the grant at ``DEFAULT_TRUST_REF``
    (``origin/main``) relative to the workspace — never at the checkout's
    ``HEAD`` — so the preview calls the same reader with the same ref: a grant
    committed only on a session's branch is not one the runner honours, and a
    grant on ``main`` is honoured by both.
    """
    try:
        return tool_runner.load_trust(tool_runner.DEFAULT_TRUST_REF, repo=root), None
    except tool_runner.ToolRefused as exc:
        return None, str(exc)


def _trust_step(root: Path, tools: list[dict]) -> dict:
    """The trust step a pin move's declared tools need: a ref-only grant, named.

    The row is ``granted`` only on exactly what ``otto.tool_runner.run_tool``
    checks before it spawns: a grant naming this tool, for this pack, approving
    the digest of the bytes the run would hash **and** every operation the pack
    declares — a narrowing ``operations`` list the runner refuses leaves the row
    ungranted here too. Bytes the preview cannot read (a wheel pack with no tree
    on disk) leave the step ``bound: false`` and so never ``granted`` — the
    preview never claims a grant it cannot prove.
    """
    if not tools:
        return {"path": tool_runner.TRUST_PATH, "required": False, "granted": True,
                "tools": [], "detail": "no selected pack declares a tool"}
    grants, _ = _trust_grants(root)
    rows = []
    for tool in tools:
        grant = grants.for_tool(tool["tool"]) if grants else None
        digest = tool.get("sha256")
        bound = digest is not None
        rows.append({**tool, "bound": bound, "granted": bool(
            bound and grant and grant.pack == tool["pack"] and grant.sha256 == digest
            and all(grant.approves(operation) for operation in tool["operations"]))})
    return {"path": tool_runner.TRUST_PATH, "required": True,
            "granted": all(row["granted"] for row in rows), "tools": rows,
            "detail": "a declared tool runs only under a ref-only .otto/trust.toml "
                      "grant that lands on main first, naming the tool, its pack and "
                      "the digest of those exact bytes; the preview grants nothing"}


def _toml(value) -> str:
    return "[" + ", ".join(json.dumps(v) for v in value) + "]" if isinstance(value, list) else json.dumps(value)


def _write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".otto.toml.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def _fetch(root: Path, pack_id: str, repo: str, commit: str, *,
           stage_parent: Path | None = None) -> Path:
    """Fetch exactly ``commit`` of ``repo`` into ``<stage>/<pack_id>``; return ``<stage>``.

    Never into the vendor path: the caller verifies the staged tree and only
    then moves it into place, so a refused pack leaves no bytes. The tree sits
    in a folder named for the pack because ``load_pack`` requires the two to
    agree; the caller removes the stage directory either way. ``stage_parent``
    defaults to the workspace's ``.otto/packs/`` (the ``add`` writer); a
    read-only preview passes its own directory so a fetch never touches the
    workspace it is previewing.
    """
    if not (len(commit) in (40, 64) and all(c in "0123456789abcdef" for c in commit)):
        raise PackRefused("floating-ref", f"{commit!r} is not an exact commit")
    packs = root / ".otto" / "packs" if stage_parent is None else stage_parent
    packs.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=packs, prefix=".stage-"))
    with tempfile.TemporaryDirectory() as scratch:
        def git(*argv: str) -> bytes:
            done = subprocess.run(("git", "-C", scratch, *argv), capture_output=True)
            if done.returncode:
                shutil.rmtree(stage, ignore_errors=True)
                raise PackRefused("fetch", f"git {argv[0]} failed: "
                                  f"{done.stderr.decode('utf-8', 'replace').strip()}")
            return done.stdout
        git("init", "-q")
        git("fetch", "-q", "--depth", "1", repo, commit)
        if git("rev-parse", "FETCH_HEAD").decode().strip() != commit:
            shutil.rmtree(stage, ignore_errors=True)
            raise PackRefused("floating-ref", f"{repo} did not resolve {commit} exactly")
        archive = git("archive", "--format=tar", "FETCH_HEAD")
    try:
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            (stage / pack_id).mkdir()
            tar.extractall(stage / pack_id, filter="data")
    except (tarfile.TarError, OSError) as exc:
        shutil.rmtree(stage, ignore_errors=True)
        raise PackRefused("escape", f"the fetched tree was refused: {exc}") from exc
    return stage


_SELECTION_VERBS = {"list": _list, "show": _show, "add": _add, "remove": _remove,
                    "update": _update, "status": _queue_status, "decline": _decline,
                    "reopen": _reopen}
