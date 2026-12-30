"""``otto packs`` — the pack verbs — and ``otto tool``, the isolated runner.

``check`` (PK-3) validates one pack's ``pack.toml`` and tree through the pure
data layer in :mod:`otto.pack_manifest`. ``list``, ``show``, ``add`` and
``remove`` (PK-4a) read and edit the workspace's ``[[packs]]`` selection:
``add`` vendors a ``git`` pack at its exact commit under ``.otto/packs/<id>/``
(or records a ``local`` or ``wheel`` entry) and appends one ``[[packs]]`` table
to ``otto.toml``; ``remove`` previews the change and, with ``--apply``, commits
it (PK-4b-core): deselect, regenerate and release the bytes are one
multi-file transaction through ``otto.application.apply``, so the reviewed
preview and the change that lands are the same plan. ``otto tool`` (PK-7) runs
one *declared* tool of one selected pack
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
preview of one pin move — the per-file diff of the vendored bytes, the passes
that reopen, the new items the workspace has not selected, and the trust step a
declared tool needs — and ``update --apply --commit <sha>`` (PK-4b-core) lands
the pin move and the bytes it names as one commit. :func:`pack_inputs` is the
pack block ``otto settings`` reports.
``status``, ``decline`` and ``reopen`` (PK-11b) are the adaptation queue's durable
surface: ``status`` refreshes the durable clock (:mod:`otto.adaptations`), reports
each pass's **live review inputs** (:func:`otto.adaptations.review_inputs`, PK-24:
every recorded input re-read against the trusted tree, so a changed binding, a
masked target, a sibling pin or a nested ratchet base re-opens only its own
review) and routes the due obligations to one owner each
(:mod:`otto.adaptations`),
``decline`` writes the one legal skip as a visible provenance shard, and
``reopen`` returns a skipped pass to the queue. The verbs live here, not in
``otto/cli.py``, so the pack surface grows without touching the shared CLI.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
import argparse
import fcntl
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

from . import __version__, adaptations, tool_runner
from .core.resources import PACKAGE_ROOT
from .inventory import (compose_workspace as _compose_workspace, effective_items,
                        explicit_selection, resolve_pack, select_refusals)
from .pack_manifest import (HOST_CAPABILITIES, PACK_BYTES_SCHEMA, FileStep, PackRefusal,
                            PackRefused, PackTransaction, RATCHET_APPROVAL_ACTION,
                            RATCHET_PATH, SELECTION_SCHEMA, admit, contribution_entries,
                            declared_items, diff_pack_trees, file_digest, load_pack,
                            pack_digest, plan_remove, ratchet_scope, ratchet_state,
                            refused_review_operation, verify_selection)

__all__ = ["add_arguments", "add_tool_arguments", "compose_workspace", "run",
           "run_tool", "plan_update", "pack_inputs", "remove_transaction",
           "update_transaction", "run_pack_transaction", "reviewed_packs"]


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
        "remove", help="remove one pack: preview, or --apply the transaction",
        description="Preview what removing a pack would touch and refuse, or "
                    "--apply it. The apply is one multi-file transaction through "
                    "the commit boundary: deselect (drop the [[packs]] table), "
                    "regenerate the derived state, unwind every pass that still "
                    "owns workspace bytes and release the pack's bytes land "
                    "together, in that order — the bytes go last, and a span "
                    "that is not yet unwound is refused by name rather than "
                    "released.")
    remove.add_argument("id", help="the pack id")
    remove.add_argument("--apply", action="store_true",
                        help="commit the transaction (default: preview only)")
    remove.add_argument("--expect", metavar="TOKEN",
                        help="the reviewed preview token; the apply is refused "
                             "if the plan has moved on since that preview")
    remove.add_argument("--json", action="store_true", help="emit JSON")
    update = commands.add_parser(
        "update", help="preview a pin move, or --apply it",
        description="Preview what moving a pack to another revision would touch: "
                    "the per-file diff of its vendored bytes, the passes that "
                    "reopen, the new items the workspace has not selected and the "
                    "trust step a declared tool needs. With --commit and --apply "
                    "the pin move and the bytes it names land as one commit.")
    update.add_argument("id", nargs="?",
                        help="the pack id (default: every selected pack)")
    update.add_argument("--repo",
                        help="git origin: the repository to fetch the candidate "
                             "from (default: the recorded one)")
    update.add_argument("--commit",
                        help="git origin: the exact candidate commit (40 or 64 hex)")
    update.add_argument("--apply", action="store_true",
                        help="commit the pin move (needs one pack and its --commit)")
    update.add_argument("--expect", metavar="TOKEN",
                        help="the reviewed preview token; the apply is refused "
                             "if the plan has moved on since that preview")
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


def run(root: Path, args, config=None, *, commit_boundary=None) -> int:
    """Dispatch a ``packs`` verb; return the process exit status.

    ``config`` is the ``otto.config`` module, injected by ``otto/cli.py`` (the
    same seam ``otto impact`` uses) so this application-layer module never
    imports the workspace layer back into a cycle. ``commit_boundary`` is P2's
    commit boundary — ``otto.application`` and ``otto.transitions`` are the
    same objects (``application`` only re-exports the engine) — injected by
    ``otto/cli.py`` so ``remove``/``update`` commit through it without this
    module importing ``application`` or ``transitions`` back into a core-path
    cycle. ``check`` needs neither.
    """
    if args.packs_command == "check":
        return _check(root, args)
    if args.packs_command in _SELECTION_VERBS:
        verb = _SELECTION_VERBS[args.packs_command]
        if args.packs_command in _COMMITTING_VERBS:
            verb = partial(verb, commit_boundary=commit_boundary)
        try:
            return verb(Path(root), args, config)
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
        declaration, pack_root, manifest, selection = _declared_tool(
            root, workspace, args.id, config)
        if args.argv:
            raise tool_runner.ToolRefused(
                tool_runner.OPERATION_NOT_DECLARED,
                f"operation not declared: {args.id!r} takes no free-form arguments, "
                f"got {args.argv!r}")
        status = tool_runner.run_tool(
            args.id, args.operation, declared=declaration, pack_root=pack_root,
            workspace=workspace.root, root=args.input_root, outputs=tuple(args.out),
            admission=_admission_refusals(workspace, manifest, selection.select))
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
    """Resolve ``tool_id`` to ``(declaration, bytes root, manifest, selection)``.

    A pack declares its own tools (``[[contributes.tools]]``); a declaration is
    inert data, so this only finds *what* may be asked. A declaring pack the one
    admission predicate refuses is **withheld** — its tool is not a reader of
    this host — and the first such refusal is raised by name, so the reader
    refuses exactly what the tool runner would. Two selected packs declaring the
    same tool id is refused rather than silently ordered, because each names
    different bytes.
    """
    found = []
    withheld: list[PackRefusal] = []
    for selection in workspace.config.packs:
        try:
            resolved = resolve_pack(root, selection, package_root=PACKAGE_ROOT)
        except PackRefused:
            continue  # a bad or unvendored pack is reported by `otto packs check`
        # A tool is a *selected* contribution: the same ``select`` set every
        # reader composes decides whether it may be asked, so a deselected tool
        # is not a reader here any more than it is one to the composer.
        active = set(effective_items(resolved.manifest, selection.select))
        declarations = [declaration
                        for declaration in tool_runner.declared_tools(
                            resolved.manifest.contributes, pack=resolved.manifest.id)
                        if declaration.id == tool_id
                        and ("tools", declaration.id) in active]
        if not declarations:
            continue
        refusals = _admission_refusals(workspace, resolved.manifest, selection.select)
        if refusals:
            withheld.extend(refusals)
            continue
        for declaration in declarations:
            found.append((declaration, resolved.root, resolved.manifest, selection))
    if not found:
        if withheld:
            refusal = withheld[0]
            raise tool_runner.ToolRefused(refusal.code, refusal.detail)
        raise tool_runner.ToolRefused(
            tool_runner.UNKNOWN_TOOL,
            f"unknown tool: no selected pack declares a tool {tool_id!r}")
    if len(found) > 1:
        raise tool_runner.ToolRefused(
            tool_runner.AMBIGUOUS_TOOL,
            f"ambiguous tool: {len(found)} selected packs declare {tool_id!r}")
    return found[0]


def _pack_bytes_root(root: Path, selection, config=None) -> Path:
    """Where one selected pack's bytes live — the one canonical resolver's answer.

    :func:`otto.inventory.resolve_pack` is the resolver every reader uses
    (PK-5b): a ``wheel`` pack's bytes are ``<package_root>/packs/<id>`` and a
    ``git``/``local`` pack's are vendored under its recorded workspace-relative
    path. ``<otto package dir>/otto/packs/<id>`` names nothing and is never
    consulted, so ``otto packs status``, ``otto tool`` and the ratchet check
    read exactly the bytes a reader composes.
    """
    return resolve_pack(root, selection, package_root=PACKAGE_ROOT).root


def _bytes_roots(root: Path, selections, config) -> dict[str, Path]:
    """Every selection's bytes root, by the one resolver ``otto tool`` uses.

    A selection whose bytes cannot be resolved is *absent* from the map rather
    than raising mid-preview: ``plan_update`` already names "no bytes root" as a
    blocker and ``otto packs list`` refuses the pack by name, so nothing is
    silently downgraded here and a partially installed workspace still previews.
    """
    roots: dict[str, Path] = {}
    for entry in selections:
        try:
            roots[entry.id] = _pack_bytes_root(root, entry, config)
        except PackRefused:
            continue
    return roots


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


def _host_context(workspace, selections) -> dict:
    """The host template, its capabilities and the versions in force — one source.

    The **host template** is the workspace's ``[organisation]`` selection; its
    capabilities are the contract's host-provided capability names (contract §2),
    which every Otto workspace always supplies (:data:`HOST_CAPABILITIES` —
    release records and their gates, the check registry and declared boards) so a
    universal pack fails closed only on a capability outside that set. ``versions``
    maps each already-selected pack id to the version in force, so a new pack's
    ``requires.packs`` is resolved against the real selection and is never
    auto-activated.
    """
    organisation = getattr(workspace.config, "organisation", None)
    host = getattr(organisation, "name", None) if organisation is not None else None
    versions: dict[str, str] = {}
    for entry in selections:
        if entry.origin == "wheel":
            versions[entry.id] = __version__
        elif entry.origin == "git":
            versions[entry.id] = entry.commit or "0"
        else:
            versions[entry.id] = "local"
    return {"host": host, "capabilities": HOST_CAPABILITIES, "versions": versions}


def _admission_refusals(workspace, manifest, select) -> tuple[PackRefusal, ...]:
    """The one admission predicate (:func:`otto.pack_manifest.admit`) for a selection.

    Both the selection reader (:func:`_declared_tool`) and the tool runner
    (:func:`run_tool`) call this, so a reader and a runner can never disagree
    about which packs this host may host and activate. Empty is the only pass.
    """
    context = _host_context(workspace, workspace.config.packs)
    return admit(manifest, host=context["host"], capabilities=context["capabilities"],
                 versions=context["versions"], select=select)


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


def _remove(root: Path, args, config, *, commit_boundary) -> int:
    """Preview a removal, or commit it as the one multi-file transaction."""
    workspace = _workspace(root, config)
    plan = plan_remove(root, workspace.config.packs, args.id,
                       vendor=config.pack_vendor_path(args.id))
    transaction = remove_transaction(root, plan, config)
    if args.apply:
        if plan["blockers"]:
            raise PackRefused("required-by", "; ".join(plan["blockers"]))
        status, payload = run_pack_transaction(root, workspace, transaction,
                                              expect=args.expect,
                                              commit_boundary=commit_boundary)
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            _print_transaction(payload)
        return status
    plan["preview"] = transaction.preview
    plan["transaction"] = transaction.to_dict()
    plan["refusals"] = list(transaction.refusals)
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        _print_remove_plan(plan)
    return 1 if plan["blockers"] or transaction.refusals else 0


def _print_remove_plan(plan: dict) -> None:
    """The removal preview: what a transaction would touch, in step order."""
    print(f"preview only - nothing written; remove {plan['id']} ({plan['origin']}):")
    if plan["workspace_owned_kept"]:
        print(f"  keep {plan['workspace_owned_kept']}/ (the workspace's own answers)")
    if plan["local_pack_is_workspace_authored"]:
        print("  WARNING: a local pack is workspace-authored; removing it deletes "
              "the only copy")
    if plan["deselect_first"]:
        print(f"  deselect first: {', '.join(plan['selected'])} still active")
    if plan["resume"]:
        print("  resume: the [[packs]] entry is already gone; this finishes the "
              "interrupted removal")
    for step in plan["transaction"]["steps"]:
        print(f"  {step['phase']}: {step['action']} {step['path']}")
    for refusal in plan["refusals"]:
        print(f"  refused: {refusal}")
    for blocker in plan["blockers"]:
        print(f"  blocked: {blocker}")
    print(f"  preview token: {plan['preview']} (pass --expect to apply this plan)")


def _update(root: Path, args, config, *, commit_boundary) -> int:
    """Preview one pin move, or commit it as the one transaction it describes."""
    workspace = _workspace(root, config)
    selections = workspace.config.packs
    if args.id is None:
        if args.commit or args.repo:
            raise PackRefused("manifest", "--commit/--repo name one pack: give its id")
        if args.apply:
            raise PackRefused("manifest", "--apply needs one pack: give its id and --commit")
        plan = plan_update(root, selections, bytes_roots=_bytes_roots(root, selections, config))
        transaction = None
    else:
        chosen = next((entry for entry in selections if entry.id == args.id), None)
        if chosen is None:
            raise PackRefused("unselected", f"no [[packs]] entry for {args.id!r}")
        if args.commit is None:
            if args.repo:
                raise PackRefused(
                    "manifest",
                    f"--repo names the candidate repository for {args.id!r}: pass --commit too")
            if args.apply:
                raise PackRefused("manifest",
                                  f"--apply moves {args.id!r}: pass the candidate --commit")
            plan = plan_update(root, selections, bytes_roots=_bytes_roots(root, selections, config),
                               only=args.id)
            transaction = None
        else:
            repo = _candidate_repo(chosen, args)
            # Staged outside the workspace: both the preview and the apply read
            # the candidate's bytes here, and a refusal writes nothing.
            stage_parent = Path(tempfile.mkdtemp(prefix="otto-pack-update-"))
            try:
                stage = _fetch(root, args.id, repo, args.commit, stage_parent=stage_parent)
                plan = plan_update(root, selections,
                                   bytes_roots=_bytes_roots(root, selections, config),
                                   candidate_roots={args.id: stage / args.id},
                                   candidates={args.id: args.commit})
                transaction = update_transaction(
                    root, selections, config, pack_id=args.id, commit=args.commit,
                    candidate_root=stage / args.id)
                if args.apply:
                    if plan["blockers"]:
                        raise PackRefused("blocked", "; ".join(plan["blockers"]))
                    if plan["silent_additions"]:
                        # The selection never named these items, so a move would
                        # activate them the moment the new bytes land (contract
                        # §11: "Never interpret it as consent to future
                        # additions"). Refuse here — nothing is written — and
                        # make the workspace name what it means in ``otto.toml``.
                        named = ", ".join(f"{row['kind']} {row['id']}"
                                          for row in plan["silent_additions"])
                        raise PackRefused(
                            "selection",
                            f"{args.id}: the move would newly activate {named}; "
                            "name them in [[packs]] select (or leave them out) "
                            "before applying")
                    status, payload = run_pack_transaction(root, workspace, transaction,
                                                          expect=args.expect,
                                                          commit_boundary=commit_boundary)
                    if args.json:
                        print(json.dumps(payload, indent=2))
                    else:
                        _print_transaction(payload)
                    return status
            finally:
                shutil.rmtree(stage_parent, ignore_errors=True)
    if transaction is not None:
        plan["preview"] = transaction.preview
        plan["transaction"] = transaction.to_dict()
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        _print_update(plan)
    return 1 if plan["blockers"] else 0


def _candidate_repo(chosen, args) -> str:
    """The repository a candidate commit is fetched from: named, else recorded."""
    if chosen.origin != "git":
        holder = "the Otto release" if chosen.origin == "wheel" else "the workspace"
        raise PackRefused(
            "manifest",
            f"only a git pack moves by --commit; the {chosen.origin} pack "
            f"{args.id!r} is pinned by {holder}")
    repo = args.repo or chosen.repo
    if not repo:
        raise PackRefused("manifest", f"{args.id}: no recorded repo; pass --repo")
    return repo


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
    for step in plan.get("transaction", {}).get("steps", ()):
        print(f"  would commit: {step['phase']}: {step['action']} {step['path']}")
    for item in plan["unselected_new_items"]:
        print(f"  new, unselected: {item['kind']} {item['id']} ({item['pack']}); "
              "listed, never applied")
    for item in plan["silent_additions"]:
        print(f"  selected now, not named: {item['kind']} {item['id']} ({item['pack']}); "
              "the move would newly activate it - --apply refuses until it is named")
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
    if plan.get("preview"):
        print(f"  preview token: {plan['preview']} (pass --expect to apply this plan)")


def _clock(args) -> datetime:
    """The clock a verb evaluates against: the caller's ``--now``, else the wall clock."""
    return getattr(args, "now", None) or datetime.now(timezone.utc)


def _declared_rows(manifest) -> tuple:
    """The ``[[contributes.obligations]]`` rows one pack's manifest declares (§15)."""
    contributes = getattr(manifest, "contributes", None) or {}
    return tuple(contributes.get("obligations") or ())


def _activated(select, names) -> set[str]:
    """The declared ids one ``[[packs]].select`` activates (contract §3).

    The composer's own rule (:func:`otto.inventory._activate`), restated here so
    ``otto packs status`` narrows exactly as the readers do: an empty ``select``
    activates the whole pack, and a named list activates only the ids it names.
    """
    chosen = set(select or ())
    return set(names) if not chosen else {name for name in names if name in chosen}


def _contributed_roles(manifest, select) -> set[str]:
    """Every role id this pack contributes and ``select`` activates (§3/§14)."""
    entry = (getattr(manifest, "contributes", None) or {}).get("roles")
    names = [name for name, _body, _where in contribution_entries("roles", entry)
             if isinstance(name, str) and name]
    return _activated(select, names)


def _declared_obligations(entry, manifest, roles) -> list["adaptations.QueueItem"]:
    """The obligations one selected pack declares (contract §15), as queue records.

    A declared obligation is the pack's own schedule — a role, a period and the
    condition that clears it — so it is raised by the selection itself and its
    owner is the role the pack names, not the generic adaptation owner. Two
    rules narrow the declaration. ``[[packs]].select`` activates only the ids it
    names (contract §3), so a workspace selecting just ``capture-receipts``
    schedules no portfolio Accountant (contract §15). An obligation whose
    ``role`` no selected pack contributes has no owner to route to — contract
    §14's "absent role binding" — so it is raised ``held`` rather than routed
    with empty ownership (plan: an unbound route enters ``held``, never a silent
    downgrade).
    """
    rows = _declared_rows(manifest)
    for row in rows:
        missing = [key for key in ("id", "role", "due", "clear") if not row.get(key)]
        if missing:
            raise PackRefused(
                "obligation", f"{entry.id}: a declared obligation is missing "
                f"{', '.join(missing)}")
    activated = _activated(entry.select, [str(row["id"]) for row in rows])
    items = []
    for row in rows:
        if str(row["id"]) not in activated:
            continue  # unselected data contributes nothing (contract §3)
        items.append(adaptations.QueueItem(
            pack=entry.id, semantic=str(row["id"]), role=str(row["role"]),
            due=str(row["due"]), clear=str(row["clear"]), causes=("select",),
            state="selected" if str(row["role"]) in roles else "held"))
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
    """Every input one shard's pass relied on, canonically named (contract §6).

    A shard's ``facts`` table records its facts *unprefixed* — ``name = "facts"``,
    ``name = "chunk"`` (§12) — while its bindings' inputs already carry their
    ``binding:`` class. Every name is resolved through
    :func:`otto.adaptations.canonical_input_name`, so the pass and the trusted
    state it is evaluated against (:func:`_update_workspace`) spell the same
    inputs the same way; left bare, those two facts land in no table and read as
    a permanent ``drift`` obligation for an already-applied pass.
    """
    recorded = shard.facts + tuple(item for binding in shard.bindings
                                   for item in binding.inputs)
    return tuple(adaptations.Input(adaptations.canonical_input_name(item.name),
                                   item.digest)
                 for item in recorded)


def _reopened_item(shard) -> "adaptations.QueueItem":
    """The queue record a reopened pass raises: due again, owned generically."""
    declared = adaptations.ADAPTATION_OBLIGATION
    return adaptations.QueueItem(
        pack=shard.pack, semantic=shard.semantic, role=str(declared["role"]),
        due=str(declared["due"]), clear=str(declared["clear"]), state="selected",
        causes=("select",))




def _pack_revision(root: Path, entry, config) -> str:
    """One selected pack's current revision: its pin, else the digest of its bytes.

    A pinned ``git`` pack is identified by the commit it is pinned to; a
    ``local`` or ``wheel`` pack has no commit pin, so its revision is the digest
    of the bytes :func:`otto.inventory.resolve_pack` names — read through that
    one resolver, so a ``wheel`` pack's digest comes from
    ``<package_root>/packs/<id>`` rather than from a path that exists nowhere,
    which would report an unchanged pack as permanently moved. Either way a
    shard's ``pack:<id>`` input compares equal while the pack is unchanged, and
    a pin move is exactly what re-opens a pass. A pack whose bytes cannot be
    resolved has no revision to compare and reads ``""``.
    """
    if entry.commit:
        return entry.commit
    try:
        return resolve_pack(root, entry, package_root=PACKAGE_ROOT).digest
    except PackRefused:
        return ""


def _raised_obligations(root: Path, selections, config) -> list["adaptations.QueueItem"]:
    """The queue the trusted tree raises for the selection right now.

    Two sources, both *recomputed* rather than kept in a second ledger: the
    obligations each selected pack declares (contract §15), and the passes its
    recorded provenance shards show as due against the tree — evaluated through
    the one due core, with every recorded input supplied at its recorded digest
    but the pack's own revision read from the tree, so an unchanged pack raises
    nothing and a pin move re-opens exactly the passes it should.

    A pass whose shard is ``declined`` or ``superseded`` contributes nothing: the
    skip stays visible as its tracked shard and owes no work until
    :func:`reopen_pass` returns it (a reopened pass is due again by that act
    alone), and a superseded pass is retired, so it owes nothing at all.

    The fact, target and declaration inputs a shard also records are compared by
    whichever reader resolves those facts for the workspace (the ``bindings/``
    answers and the Facts block: PK-9a's join and PK-12's recorder); a pack verb
    does not invent them. A pack whose bytes the workspace cannot read
    contributes nothing here; ``packs list`` already refuses it by name.
    """
    manifests: dict[str, object] = {}
    roles: set[str] = set()
    for entry in selections:
        try:
            manifest = load_pack(_pack_bytes_root(root, entry, config))
        except PackRefused:
            manifest = None  # ``packs list`` already refuses it by name
        manifests[entry.id] = manifest
        if manifest is not None:
            roles |= _contributed_roles(manifest, entry.select)
    raised: list[adaptations.QueueItem] = []
    for entry in selections:
        manifest = manifests[entry.id]
        if manifest is not None:
            raised.extend(_declared_obligations(entry, manifest, roles))
        revision = _pack_revision(root, entry, config)
        for shard in _recorded_shards(root, entry):
            if shard.state in ("declined", "superseded"):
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


def _queue_status(root: Path, args, config) -> int:
    """Refresh the durable adaptation queue, route it, and show the visible declines.

    The queue is *computed*: ``status`` recomputes what the trusted tree raises,
    advances the durable clock (:func:`otto.adaptations.advance_queue`) — keeping
    every open item's ``opened_at``, so a repeated or concurrent read can never
    reset an escalation deadline — and writes it back through the one merge-safe
    writer. Routing is the engine's, over the one base queue
    (:func:`otto.adaptations.route_adaptation_queue`): exactly one owner per
    obligation, the 24-hour ``daily`` boundary marked, and the next role up the
    declared chain seeing the same identity once it escalates. Declines are read
    from their tracked shards, so a skip stays visible until it is reopened, and
    an obligation whose role no contribution provides is shown ``held`` rather
    than routed to nobody (contract §14, "absent role binding").
    """
    workspace = _workspace(root, config)
    moment = _clock(args)
    previous = adaptations.read_queue(root)
    queue = adaptations.advance_queue(
        previous, _raised_obligations(root, workspace.config.packs, config), now=moment)
    adaptations.write_queue(root, queue, previous=previous)
    line, session, escalation = _comms_readers(workspace)
    lease, wake = adaptations.runtime_lease_readers(getattr(args, "lease_store", None))
    view = adaptations.route_adaptation_queue(
        queue, scope=f"workspace:{workspace.config.name}", line=line, session=session,
        escalation=escalation, lease=lease, wake=wake, now=moment)
    declined = adaptations.declined_passes(root)
    review = [row.to_dict() for entry in workspace.config.packs
              for row in _live_review_inputs(root, entry, workspace.config.packs, config)]
    payload = {
        "queue": adaptations.QUEUE_FILE,
        "clock": view.now.isoformat(),
        "entries": [entry.to_dict() for entry in view.entries],
        "escalated": [copy.to_dict() for copy in view.escalations()],
        "held": [{"pack": item.pack, "obligation": item.semantic, "role": item.role}
                 for item in queue.held()],
        "declined": [{"pack": shard.pack, "pass": shard.semantic,
                      "authority": shard.approval, "triggers": list(shard.triggers)}
                     for shard in declined],
        "review": review,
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
    if payload["held"]:
        print("held (no contribution provides the named role):")
    for row in payload["held"]:
        print(f"  {row['pack']}/{row['obligation']} names role {row['role']!r}: "
              "not routed")
    if payload["declined"]:
        print("declined (visible until reopened):")
    for row in payload["declined"]:
        print(f"  {row['pack']}/{row['pass']} by {row['authority']}")
    if payload["review"]:
        print("live review inputs (reopened reviews owe a fresh sign-off):")
    for row in payload["review"]:
        state = ("current" if row["current"]
                 else f"reopened: {', '.join(row['triggers'])}")
        print(f"  {row['pack']}/{row['pass']}: {state}")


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
    workspace = _workspace(root, config)
    selected = workspace.config.packs
    pack_id = args.id
    if any(entry.id == pack_id for entry in selected):
        raise PackRefused("duplicate", f"{pack_id!r} is already in [[packs]]")
    # ``--select`` names the data to activate. Without it, the pack's own
    # declared contributions are persisted explicitly (contract §11: "Persist
    # accepted contributions with unambiguous pack, kind and ID") rather than
    # left as an empty ``select`` — an empty list is the legacy all-selection, so
    # a later pin move would activate whatever the pack grows. A pack that
    # declares nothing keeps an empty selection: there is nothing to freeze.
    select = [name for name in args.select]
    fields = {"id": pack_id, "origin": args.origin}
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
            manifest = load_pack(vendor)
            if manifest.id != pack_id:
                raise PackRefused("identity", f"{pack_vendor_path(pack_id)}/pack.toml declares another id")
            fields["path"] = pack_vendor_path(pack_id)
        elif args.repo or args.commit:
            raise PackRefused("manifest", "a wheel pack is pinned by the Otto release: no --repo or --commit")
        else:
            # A wheel pack's bytes are pinned by the release and are not re-read
            # here, so there is nothing to freeze against: today's behaviour.
            manifest = None
        if manifest is not None and not select:
            select = list(explicit_selection(manifest))
        # Validate compatibility and trust against the **staged** bytes (a git
        # pack's fetched tree, a local pack's existing bytes) and against the
        # host, before a single byte is written: a wrong host, a missing
        # capability, an incompatible requirement or a missing role is refused by
        # name here, so a failed ``otto packs add`` leaves no partial change.
        if manifest is not None:
            refusals = _admission_refusals(workspace, manifest, select)
            if refusals:
                raise PackRefused(refusals[0].code, refusals[0].detail)
        if select:
            fields["select"] = select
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

    Two rows keep the preview and the installed inventory from disagreeing
    (contract §11). ``selected_items`` is the **frozen** ``(kind, id)`` set the
    composition activates for each pack right now —
    :func:`otto.inventory.effective_items` over the *installed* bytes, so an
    empty ``select`` reports every declared contribution *and* every declared
    binding, exactly as ``compose`` activates them. ``silent_additions`` is the
    delta the candidate would newly activate — the same set over its bytes minus
    the frozen one — so a new role or a duty can be named before it lands rather
    than appearing only after ``--apply`` (the reproduced failure in
    ``inputs.md``: a new role previewed as inactive appeared after apply).
    """
    bytes_roots, candidate_roots = dict(bytes_roots or {}), dict(candidate_roots or {})
    candidates = dict(candidates or {})
    packs = [entry for entry in selections if only is None or entry.id == only]
    vendored_diffs: list[dict] = []
    reopened: list[dict] = []
    unselected: list[dict] = []
    selected: list[dict] = []
    silent: list[dict] = []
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
        if old_manifest is not None:
            # ``selected_items`` is what the installed bytes compose to *now*, so
            # a reader comparing the preview with ``compose_workspace`` sees the
            # same frozen set; ``silent_additions`` is the candidate's own set
            # minus it, i.e. the items a move would newly activate without the
            # workspace ever naming them (contract §11).
            installed = set(effective_items(old_manifest, entry.select))
            selected.extend({"pack": entry.id, "kind": kind, "id": ident}
                            for kind, ident in sorted(installed))
            if new_manifest is not None:
                would = set(effective_items(new_manifest, entry.select))
                silent.extend({"pack": entry.id, "kind": kind, "id": ident}
                              for kind, ident in sorted(would - installed))
                # An ambiguous or unknown ``select`` is refused at its own line
                # here rather than composing to nothing: the same rule the
                # composer applies, surfaced so the preview names it (§11).
                blockers.extend(f"{entry.id}: {refusal.code} - {refusal.detail}"
                                for refusal in select_refusals(new_manifest, entry.select))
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
        "selected_items": selected,
        "silent_additions": silent,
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
        recorded = _recorded_inputs(shard)
        pass_ = adaptations.Pass(shard.pack, shard.semantic, shard.state, recorded)
        due = adaptations.evaluate(pass_, _update_workspace(entry, recorded, candidates))
        if due.due and set(due.triggers) & {"update", "base"}:
            rows.append({"pack": entry.id, "pass": shard.semantic,
                         "triggers": list(due.triggers), "state": due.state})
    return rows


def _update_workspace(entry, recorded, candidates) -> "adaptations.Workspace":
    """The trusted state a pin move is evaluated against: recorded inputs, moved pin.

    Names are read through :func:`otto.adaptations.canonical_input_name`, the one
    spelling :meth:`otto.adaptations.Workspace.current` keys the trusted state by,
    so an input a shard records unprefixed (its ``facts`` and ``chunk``, §12)
    lands in the ``fact:`` table beside every other recorded fact instead of in
    none at all.
    """
    by_prefix = {
        "fact:": {},
        "target:": {},
        "binding:": {},
    }
    for item in recorded:
        name = adaptations.canonical_input_name(item.name)
        for prefix, table in by_prefix.items():
            if name.startswith(prefix):
                table[name[len(prefix):]] = item.digest
    return adaptations.Workspace(
        revisions={entry.id: candidates[entry.id]},
        facts=by_prefix["fact:"], targets=by_prefix["target:"],
        declarations=by_prefix["binding:"],
        selected=frozenset({entry.id}))


def _live_review_inputs(root: Path, entry, selections,
                        config) -> list["adaptations.ReviewInputs"]:
    """One selected pack's recorded passes, with their **live** review inputs (PK-24).

    Every recorded input is re-read against the *trusted tree* rather than echoed
    back from the shard, so a change the shard alone cannot see still re-opens
    exactly its own review:

    * ``pack:<id>`` for every selected pack, so a **sibling pin** moves;
    * ``base:<id>`` for the base pack a pass recorded (a **nested ratchet base**);
    * ``binding:<id>`` from the live ``[[bindings]]`` declaration
      (:func:`otto.adaptations.declaration_digest`), and a binding the manifest no
      longer declares resolves to nothing at all;
    * ``target:<path>`` from the file's current bytes (a **masked target** moves
      even when the template version does not);
    * the Facts and chunk digests from the workspace's own Semantic PR document.

    A name no reader resolves falls back to its recorded digest, so only a name a
    reader owns can move, and the reader that owns it is the one that decides.
    """
    revisions = {item.id: _pack_revision(root, item, config) for item in selections}
    manifest = _safe_manifest(_pack_bytes_root(root, entry, config))
    declarations = {declaration.id: adaptations.declaration_digest(declaration)
                    for declaration in getattr(manifest, "bindings", ())}
    rows: list["adaptations.ReviewInputs"] = []
    directory = adaptations.shard_path(root, entry.id, "").parent
    if not directory.is_dir():
        return rows
    for path in sorted(directory.glob("*.toml")):
        shard = adaptations.load_shard(root, entry.id, path.name[: -len(".toml")])
        recorded = _recorded_inputs(shard)
        document = adaptations.packet_path(root, entry.id, shard.semantic)
        text = document.read_text(encoding="utf-8") if document.is_file() else None
        facts: dict[str, str] = {}
        targets: dict[str, str] = {}
        for item in recorded:
            kind, _, key = item.name.partition(":")
            if kind == "target":
                targets[key] = file_digest(root / key)
            elif kind == "fact" and text is not None:
                if key == adaptations.FACTS_FACT:
                    facts[key] = adaptations.facts_digest(adaptations.facts_block(text))
                elif key == adaptations.CHUNK_FACT:
                    facts[key] = adaptations.tree_chunk(
                        root, adaptations.parse_facts(text).changed)
                else:
                    facts[key] = item.digest
            elif kind == "fact":
                facts[key] = item.digest
        base = next((item.name[len("base:"):] for item in sorted(recorded)
                     if item.name.startswith("base:")), "")
        workspace = adaptations.Workspace(
            base=base, revisions=revisions, facts=facts, targets=targets,
            declarations=declarations, selected=frozenset(revisions))
        rows.append(adaptations.review_inputs(
            adaptations.Pass(shard.pack, shard.semantic, shard.state, recorded),
            workspace))
    return rows


def reviewed_packs(root: Path, selections, config) -> tuple[str, ...]:
    """Exactly the selected packs whose live review inputs are all current (PK-24).

    The set ``freeze`` and ``publish`` hold a release against: a pack with any
    reopened review -- or with no recorded review at all -- is simply absent, so
    an omitted or stale input can never read as reviewed.
    """
    rows = {entry.id: _live_review_inputs(root, entry, selections, config)
            for entry in selections}
    # A pack is reviewed only while it has at least one recorded review *and*
    # every reviewed input still resolves: a pack with no review at all has no
    # row to be stale, so absence is refused here rather than read as agreement.
    return tuple(sorted(entry.id for entry in selections
                        if rows[entry.id]
                        and all(row.current for row in rows[entry.id])))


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
    _replace_bytes(path, text.encode("utf-8"))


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


# --------------------------------------------------------------------------- #
# PK-4b-core: the one generic multi-file pack transaction
# --------------------------------------------------------------------------- #
#
# ``otto packs update`` and ``otto packs remove`` are the same transaction over
# different steps: a set of files, each bound to its canonical target and to the
# content identity either side of the change, committed once through
# ``application.apply`` — P2's commit boundary — and never by a second writer.
# A removal's four phases land together and in this order: **deselect** (drop
# the ``[[packs]]`` table from ``otto.toml``), **regenerate** the derived state
# the composition recomputes, **unwind** every pass that still owns workspace
# bytes (revert its owned intent spans and release it), and **finalize**
# (release the pack's bytes). The unwind is what lets the bytes go: the vendor
# tree stays present until the last provenance shard is empty (plan principle
# 9), and a span the record cannot prove reverted is refused by name rather than
# released — a retirement never releases a span that is not yet unwound.
#
# Nothing here re-implements staging, identity recheck, atomic replacement or
# recovery: a step's probe is re-read from the tree, each write lands through
# one ``os.replace``, and the revision, custody and replay checks belong to
# ``application.apply``. Because the plan is re-derived from the tree, a step
# that already landed probes ``False`` and drops out, so an interrupted
# transaction resumes instead of repeating itself.

#: The one declaration whose ``[[packs]]`` table *is* the selection.
SELECTION_PATH = "otto.toml"
#: The schema of the runtime state a transaction regenerates.
QUEUE_SCHEMA = "queue-toml-v1"
#: Pass states that still own workspace bytes, so a removal must unwind them
#: before it releases anything (contract §12; plan principle 9).
OWING_STATES = ("selected", "applied", "retiring")
#: The workspace's reserved namespace (``otto.config.RESERVED_NAMESPACE``). A
#: transaction may leave it empty but never removes it: ``.otto/`` holds the
#: trust grant and the commit ledger the next run reads. Spelled here rather
#: than imported so the application layer keeps taking ``config`` by injection.
RESERVED_NAMESPACE = ".otto"


def remove_transaction(root: Path, plan: dict, config) -> PackTransaction:
    """The one removal transaction: deselect, regenerate, unwind, release the bytes.

    ``plan`` is :func:`otto.pack_manifest.plan_remove`'s preview — the one
    description of what a removal touches — so the steps and the preview cannot
    drift apart. An unselected pack whose bytes are still present is an
    interruption's remainder: the deselect step is simply already satisfied, and
    the rest is planned from the tree.
    """
    root = Path(root)
    pack_id = plan["id"]
    steps: list[FileStep] = []
    if not plan["resume"]:
        text = (root / SELECTION_PATH).read_text(encoding="utf-8")
        edited = config.drop_pack_selection(text, pack_id, display=SELECTION_PATH)
        steps.append(_write_step(root, "deselect", SELECTION_PATH, edited.encode("utf-8"),
                                 schema=SELECTION_SCHEMA, span=f"packs/{pack_id}"))
    steps.extend(_regenerate_steps(root, pack_id))
    unwind, released, refusals = _unwind_steps(root, pack_id)
    steps.extend(unwind)
    steps.extend(_release_steps(root, plan, released=released))
    return PackTransaction("remove", pack_id, tuple(steps), tuple(refusals))


def update_transaction(root: Path, selections, config, *, pack_id: str, commit: str,
                       candidate_root: Path) -> PackTransaction:
    """The one pin-move transaction: re-pin the selection, then land the bytes.

    The candidate is staged outside the workspace by the caller (``_fetch``
    never writes into the vendor path), so a refused or interrupted move leaves
    the workspace's own bytes untouched. Every file the candidate adds, changes
    or removes is one step, and the recorded ``commit``/``sha256`` the
    ``packs-current`` check verifies are written by the same commit as the bytes
    they describe — never before, never after.
    """
    root = Path(root)
    entry = next((one for one in selections if one.id == pack_id), None)
    if entry is None:
        raise PackRefused("unselected", f"no [[packs]] entry for {pack_id!r}")
    if entry.origin != "git":
        holder = ("the Otto release" if entry.origin == "wheel" else "the workspace")
        raise PackRefused(
            "manifest", f"only a git pack moves by --commit; the {entry.origin} pack "
            f"{pack_id!r} is pinned by {holder}")
    candidate = Path(candidate_root)
    manifest = load_pack(candidate)
    if manifest.id != pack_id:
        raise PackRefused("identity", f"the candidate declares id {manifest.id!r}")
    text = (root / SELECTION_PATH).read_text(encoding="utf-8")
    edited = config.repin_pack_selection(
        text, pack_id, commit=commit, sha256=pack_digest(candidate), display=SELECTION_PATH)
    steps = [_write_step(root, "repin", SELECTION_PATH, edited.encode("utf-8"),
                         schema=SELECTION_SCHEMA, span=f"packs/{pack_id}")]
    vendor = root / entry.vendor
    for change in diff_pack_trees(vendor, candidate):
        path = f"{entry.vendor}/{change['path']}"
        if change["status"] == "removed":
            steps.append(_delete_step(root, "finalize", path))
        else:
            # A vendored file is one resource whatever operation touches it, so
            # its key carries no part-span: an update's write and a removal's
            # delete name the same `.otto/packs/<pack>/<rel>` file, and two
            # transactions over it fence each other.
            steps.append(_write_step(root, "finalize", path,
                                     (candidate / change["path"]).read_bytes()))
    return PackTransaction("update", pack_id, tuple(steps))


def run_pack_transaction(root: Path, workspace, transaction: PackTransaction, *,
                         commit_boundary, expect: str | None = None, journal=None,
                         expected_revision: int | None = None) -> tuple[int, dict]:
    """Commit one pack transaction once; return ``(exit status, payload)``.

    ``commit_boundary`` is P2's commit boundary (``otto.application`` /
    ``otto.transitions`` — the same objects), injected by ``otto/cli.py`` so
    this module never imports either back into a core-path cycle. ``expect`` is
    the reviewed preview token: a plan made against any other state is refused
    *without writing*, because the tree it described is not the tree in front
    of us. The commit itself is ``commit_boundary.apply``'s, so the revision is
    checked atomically at commit, a replayed ``ChangeSet`` reconciles instead of
    re-applying, and competing writers serialize on the workspace's one
    transaction lock (``_one_writer``) — which is what keeps a transaction that
    reads the tree and the ledger together from reading the unacknowledged
    fence of a commit still in flight.
    """
    root = Path(root)
    if transaction.refusals:
        raise PackRefused("semantic-unwind", "; ".join(transaction.refusals))
    if expect is not None and expect != transaction.preview:
        raise PackRefused(
            "stale-preview",
            f"the workspace changed since that preview (reviewed {expect[:12]}, "
            f"now {transaction.preview[:12]}); review it again and apply the new plan")
    name = getattr(workspace, "name", None) or "workspace"
    writer = f"workspace:{name}"
    keys = _transaction_keys(name, transaction.pack, transaction.steps, commit_boundary)
    authority = commit_boundary.Authority(
        keys[0], writer, "granted",
        map=commit_boundary.AuthorityMap(
            [(key, commit_boundary.ResourceGrant(writer)) for key in keys]))
    ledger = journal if journal is not None else commit_boundary.workspace_journal(workspace)
    # One writer per workspace for the whole transaction: the steps the tree
    # still owes and the revision they commit against are read *inside* the
    # lock, so a competing writer reads the settled tree rather than the fence
    # of a commit still in flight -- which is what makes two identical removals
    # serialise onto one commit instead of the loser fencing a revision above
    # the winner's and then refusing over it (``_one_writer``).
    #
    # Every step of the plan is a bound effect, but only the ones the live tree
    # still owes are ``pending``. A resumed transaction therefore re-fences the
    # *whole* plan — an attempt that failed part-way is superseded on every key
    # it touched, not only on the keys it left work for — while its effects, and
    # so the change identity, still name exactly what it will write.
    #
    # The revision the plan commits at is part of that identity. One plan
    # re-derived from the tree is one intent, and a *resumed* attempt already
    # differs from the attempt it resumes (its pending effects are the
    # remainder); naming the revision extends that to the case where nothing
    # landed at all, where the retry is otherwise byte-identical to the attempt
    # whose fence the engine holds. The retry is then the new intent it is,
    # fenced at the new revision, instead of a lost acknowledgement against an
    # attempt the probe has already proved wrote nothing (every target still
    # holds exactly the bytes the plan recorded). Nothing is loosened: a
    # re-presentation of one intent at one revision still reconciles to its
    # recorded outcome, work the tree already holds is a satisfaction rather
    # than a write, and an out-of-band edit still trips a step's ``verify``
    # before the commit mutates anything.
    with _one_writer(root):
        pending = transaction.pending(root)
        if not pending:
            return 0, _payload(transaction, "no-op", committed=[],
                               detail="every step is already applied")
        revision = (ledger.revision(authority.key) if expected_revision is None
                    else expected_revision)
        change_set = commit_boundary.ChangeSet(
            transition=f"packs.{transaction.operation}:{transaction.pack}",
            effects=tuple(_effect(name, root, step, commit_boundary)
                          for step in transaction.steps),
            arguments=(("operation", transaction.operation), ("pack", transaction.pack),
                       ("revision", str(revision))),
            pending=tuple(step.name for step in pending),
            satisfied=tuple(step.name for step in transaction.landed(root)),
            root=root)
        result = commit_boundary.apply(change_set, authority, revision, journal=ledger)
    payload = _payload(transaction, result.status, committed=list(result.committed),
                       errors=list(result.errors),
                       findings=[{"code": finding.code, "message": finding.message}
                                 for finding in result.findings],
                       replayed=result.replayed, revision=result.revision)
    if not result.ok:
        payload["detail"] = ("nothing further was written; a re-run resumes the "
                             "transaction from the tree")
        return 1, payload
    return 0, payload


@contextmanager
def _one_writer(root: Path):
    """Hold the workspace's exclusive transaction lock for one whole transaction.

    The ledger's own check-and-set serialises the *reservation*, but a
    transaction also reads the workspace tree, re-probes every target and then
    writes many files. A writer that interleaves those reads with another's
    writes plans on top of a commit still in flight: it reads the other
    attempt's unacknowledged fence as its base, fences a revision above it, and
    its own probe then refuses — leaving a fence that outranks, and so hides,
    the commit that did land. One exclusive lock per workspace makes the second
    writer read a settled tree, so it reconciles or no-ops instead of fencing
    over live work.

    The workspace root directory is the mutex: it is the one thing every writer
    of this workspace shares and no transaction creates or replaces, and an
    advisory lock on a directory leaves no file behind for a removal's "a
    removal leaves no file the pre-adoption tree did not have" to find. The
    lock is released by the OS when its holder dies, so a crashed attempt's
    fence is still superseded by the tree-derived retry.
    """
    handle = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        os.close(handle)


def _payload(transaction: PackTransaction, status: str, *, committed, errors=(), findings=(),
             replayed: bool = False, revision: int = 0, detail: str = "") -> dict:
    return {"operation": transaction.operation, "pack": transaction.pack,
            "status": status, "preview": transaction.preview, "revision": revision,
            "replayed": replayed, "committed": list(committed), "errors": list(errors),
            "findings": list(findings), "detail": detail}


def _write_step(root: Path, phase: str, path: str, content: bytes, *,
                schema: str = PACK_BYTES_SCHEMA, span: str = "") -> FileStep:
    return FileStep(phase=phase, action="write", path=path,
                    before=file_digest(root / path),
                    after=hashlib.sha256(content).hexdigest(),
                    content=content, schema=schema, span=span)


def _delete_step(root: Path, phase: str, path: str, *,
                 schema: str = PACK_BYTES_SCHEMA, span: str = "") -> FileStep:
    return FileStep(phase=phase, action="delete", path=path,
                    before=file_digest(root / path), after="", schema=schema, span=span)


def _regenerate_steps(root: Path, pack_id: str) -> list[FileStep]:
    """The derived state the new composition recomputes: the durable queue.

    Deselecting stops the pack's future obligations, so its records leave the
    queue in the same commit as the selection change — recomputed from the tree
    rather than tracked in a second ledger. An emptied queue is removed rather
    than left as an empty file.
    """
    previous = adaptations.read_queue(root)
    remaining = adaptations.Queue(
        tuple(item for item in previous.items if item.pack != pack_id))
    if len(remaining.items) == len(previous.items):
        return []
    if not remaining.items:
        return [_delete_step(root, "regenerate", adaptations.QUEUE_FILE, schema=QUEUE_SCHEMA)]
    return [_write_step(root, "regenerate", adaptations.QUEUE_FILE,
                        adaptations.render_queue(remaining).encode("utf-8"),
                        schema=QUEUE_SCHEMA)]


def _release_steps(root: Path, plan: dict, *, released: tuple[str, ...] = ()) -> list[FileStep]:
    """The ``finalize`` phase: release the shards, then the pack's own bytes.

    The order is the plan's: a released (``superseded``) span is no longer
    evidence and goes first, the vendored tree follows, and the pack's override
    file last. ``released`` names the shards the ``unwind`` phase has just
    emptied, so they leave in the same commit as the prose they described —
    only after the unwind lands may the shard file and the pack's bytes be
    released. ``bindings/<pack>/`` is the workspace's own answer and is never
    released; a ``declined`` shard is a visible skip, not work owed, so it stays.
    """
    steps = [_delete_step(root, "finalize", _relative(root, path))
             for path in _released_shards(root, plan["id"])]
    steps.extend(_delete_step(root, "finalize", path) for path in released)
    steps.extend(_delete_step(root, "finalize", path) for path in plan["would_delete"])
    if plan["would_delete_override"]:
        steps.append(_delete_step(root, "finalize", plan["would_delete_override"]))
    return steps


def _unwind_steps(root: Path, pack_id: str) -> tuple[list[FileStep], tuple[str, ...], list[str]]:
    """The ``unwind`` phase: revert every pass that still owns workspace bytes (§12).

    Each provenance shard whose state still owns workspace bytes (``selected``,
    ``applied``, ``retiring``) has its owned intent spans reverted to their
    ``before`` bytes in every target it edited, and only then is the pass
    released — ``retiring --release--> superseded`` — so the ``finalize`` phase
    that follows may release the shard file and the pack's bytes. Only bytes
    *inside* an owned span move, so human prose and a sibling pack's spans are
    byte-identical afterwards.

    Returns the steps, the shard files this phase released, and any refusal. A
    span the record cannot prove — its target absent, or its live bytes matching
    neither the recorded edit nor its prior bytes — is refused by name: a
    retirement never releases a span that is not yet unwound, and never partly.
    """
    root = Path(root)
    owing = _owing_shards(root, pack_id)
    targets: dict[str, list["adaptations.OwnedSpan"]] = {}
    for shard in owing:
        for owned in shard.spans:
            targets.setdefault(owned.target, []).append(owned)
    steps: list[FileStep] = []
    refusals: list[str] = []
    for target in sorted(targets):
        reverted, failure = _reverted_target(root, pack_id, target, targets[target])
        if failure is not None:
            refusals.append(failure)
        elif reverted is not None:
            steps.append(_write_step(root, "unwind", target, reverted, span=f"packs/{pack_id}"))
    released: list[str] = []
    for shard in owing:
        failure = _releasable(pack_id, shard)
        if failure is not None:
            refusals.append(failure)
            continue
        released.append(_relative(root, adaptations.shard_path(root, pack_id, shard.semantic)))
    return steps, tuple(released), refusals


def _reverted_target(root: Path, pack_id: str, target: str,
                     spans: list["adaptations.OwnedSpan"]) -> tuple[bytes | None, str | None]:
    """One target's unwound bytes — ``(None, None)`` when it is already unwound.

    A refusal keeps the pack's bytes in place: the whole transaction is refused,
    so nothing is released even partly.
    """
    path = root / target
    if not path.is_file():
        return None, (f"{pack_id}: {target} still owns intent spans and the target is "
                      "absent; refusing to release a span that is not yet unwound")
    text = path.read_text(encoding="utf-8")
    try:
        reverted = adaptations.unwind_text(text, spans)
    except adaptations.AdaptationRefused as exc:
        return None, (f"{pack_id}: {exc.detail}; refusing to release a span that is "
                      "not yet unwound")
    return (reverted.encode("utf-8") if reverted != text else None), None


def _releasable(pack_id: str, shard: "adaptations.Shard") -> str | None:
    """Why one shard may not be released, or ``None``.

    A removal *retires* the pass and *releases* its spans — ``retiring --release
    --> superseded`` — and the closed machine refuses a state that can reach
    neither, so a shard whose record is not a pass state is named here rather
    than left behind beside the deleted bytes.
    """
    try:
        adaptations.released_state(shard.state)
    except adaptations.AdaptationRefused as exc:
        return f"{pack_id}/{shard.semantic}: {exc.detail}"
    return None


def _released_shards(root: Path, pack_id: str) -> list[Path]:
    """The pack's released (``superseded``) provenance shards, in stable order."""
    return [path for path in _shard_paths(root, pack_id)
            if _shard_state(root, pack_id, path) == "superseded"]


def _owing_shards(root: Path, pack_id: str) -> list["adaptations.Shard"]:
    """The pack's provenance shards whose state still owns workspace bytes (§12)."""
    return [adaptations.load_shard(root, pack_id, path.name[: -len(".toml")])
            for path in _shard_paths(root, pack_id)
            if _shard_state(root, pack_id, path) in OWING_STATES]


def _shard_paths(root: Path, pack_id: str) -> list[Path]:
    directory = adaptations.shard_path(root, pack_id, "").parent
    return sorted(directory.glob("*.toml")) if directory.is_dir() else []


def _shard_state(root: Path, pack_id: str, path: Path) -> str:
    """One shard's recorded state, verified the way every reader verifies it."""
    return adaptations.load_shard(root, pack_id, path.name[: -len(".toml")]).state


def _transaction_keys(name: str, pack_id: str, steps, commit_boundary) -> tuple:
    """Every distinct key the transaction fences, the selection key first."""
    keys = [commit_boundary.ResourceKey(name, SELECTION_PATH, f"packs/{pack_id}", SELECTION_SCHEMA)]
    seen = {keys[0].as_tuple()}
    for step in steps:
        key = commit_boundary.ResourceKey(name, step.path, step.span, step.schema)
        if key.as_tuple() not in seen:
            seen.add(key.as_tuple())
            keys.append(key)
    return tuple(keys)


def _effect(name: str, root: Path, step: FileStep, commit_boundary):
    """One bound file step as an engine ``Effect`` (its probe, write and recheck)."""
    return commit_boundary.Effect(name=step.name, kind="change",
                  needed=partial(_step_pending, root, step),
                  apply=partial(_apply_step, root, step),
                  target=(name, step.path, step.span, step.schema),
                  payload=step.after or None,
                  verify=partial(_step_stale, root, step))


def _step_pending(root: Path, step: FileStep) -> bool:
    return step.probe(root)


def _step_stale(root: Path, step: FileStep) -> str | None:
    return step.stale(root)


def _apply_step(root: Path, step: FileStep) -> str | None:
    """Land one step: one atomic replacement, or one unlink and its empty dirs.

    The receipt names the *step* the plan named (``regenerate:…``), so what
    landed reads in the same vocabulary as what was planned and skipped.
    """
    path = Path(root) / step.path
    if step.action == "write":
        _replace_bytes(path, step.content)
        return step.name
    try:
        os.unlink(path)
    except FileNotFoundError:
        return None
    _prune_empty(root, path.parent)
    return step.name


def _replace_bytes(path: Path, content: bytes) -> None:
    """Write ``content`` at ``path`` through one temporary file and one rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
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


def _prune_empty(root: Path, directory: Path) -> None:
    """Remove the directories a delete emptied, never above ``.otto/`` itself."""
    namespace = Path(root) / RESERVED_NAMESPACE
    while directory != namespace and directory.is_relative_to(namespace):
        try:
            directory.rmdir()
        except OSError:
            return
        directory = directory.parent



def _relative(root: Path, path: Path) -> str:
    return Path(path).relative_to(root).as_posix()


def _print_transaction(payload: dict) -> None:
    """Report one committed (or failed) transaction: what landed, and what refused."""
    print(f"packs {payload['operation']} {payload['pack']}: {payload['status']}")
    for item in payload["committed"]:
        print(f"  {item}")
    for item in payload["errors"]:
        print(f"  failed: {item}")
    for finding in payload["findings"]:
        print(f"  refused: {finding['code']}: {finding['message']}")
    if payload["detail"]:
        print(f"  {payload['detail']}")
    if payload["status"] in ("committed", "reconciled"):
        print(f"  one commit for {payload['operation']} {payload['pack']}; "
              "review it as a single change")


_SELECTION_VERBS = {"list": _list, "show": _show, "add": _add, "remove": _remove,
                    "update": _update, "status": _queue_status, "decline": _decline,
                    "reopen": _reopen}
#: The two selection verbs that commit through the injected ``commit_boundary``.
_COMMITTING_VERBS = ("remove", "update")
