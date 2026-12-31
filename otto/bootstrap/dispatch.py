"""The ``transition``/``list``/``check``/``views``/``skills``/``pipeline`` commands (P3-R1.2).

``otto transition``, ``otto check``, ``otto views``, ``otto skills`` and
``otto pipeline`` decide and act: they compose one pack selection per command
(PK-5b), read the workspace check registry and reach the engine's ``checks`` /
``views`` / ``transitions`` readers and the ``guidance`` pack's builder and
installer.  Philosophy §2 keeps the ``cli`` stratum from importing any of
those (``cli/`` reaches ``bootstrap`` and ``application/`` only), so the
decisions and effects live here, in the composition root, beside the other
per-noun use cases (``task_dispatch``, ``host_control``, ``board_post``); the
CLI parses argv, calls :func:`run` and renders nothing of its own.
"""
from __future__ import annotations

import json
from dataclasses import asdict

from .. import checks, exits, transitions, views
from ..config import load_skill_config, load_workspace
from ..core.resources import PACKAGE_ROOT
from ..pack_cli import compose_workspace
from ..pipelines import list_pipelines, show_pipeline
from ..skills.builder import build_packages
from ..skills.documents import (discover_documents, document_provenance, _lookup,
                                qualified_source_target)
from ..skills.installer import install_packages
from . import providers
from .workspace_registry import workspace_registry


def run(args, workspace, *, out, err) -> int:
    """Run one dispatched command against ``workspace``, rendering through ``out``/``err``."""
    # One composition per command, threaded to every reader it runs (PK-5b).
    # With no ``[[packs]]`` selected the composed layer list is exactly the
    # wheel-plus-workspace pair, so the output is byte-identical to the
    # two-root readers.
    composed = compose_workspace(workspace, package_root=PACKAGE_ROOT)
    if args.command == "transition":
        receipt = transitions.invoke(workspace, args.name, args.arguments,
                                     dry_run=args.dry_run, composed=composed)
        out(receipt.render(), end="")
        return int(not receipt.ok)
    if args.command == "list":
        return checks.list_registry(workspace_registry(workspace, listing=True,
                                                       composed=composed))
    if args.command == "check":
        entries = workspace_registry(workspace, composed=composed)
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
                    out(f"ERROR declared-tables: {message}")
                for message in errors:
                    err(message)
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
                out(f"ERROR declared-tables: {message}")
            raise
        if provider is not None:
            findings = provider.findings()
        for message in checks._ordered(findings):
            out(f"ERROR declared-tables: {message}")
        for target in changed:
            out(target)
        return int(bool(findings))
    if args.command == "skills":
        config = checks.skill_config(workspace)
        if args.subcommand == "check":
            errors = checks._skill_findings(workspace, composed=composed)
            for message in errors:
                out(message)
            return int(bool(errors))
        if args.subcommand == "build":
            actions = build_packages(workspace.root, config, composed=composed)
        else:
            actions = install_packages(workspace.root, config, args.destination,
                                       dry_run=args.dry_run, composed=composed)
        for action in actions:
            out(action)
        return exits.OK
    if args.command == "pipeline":
        output = (list_pipelines(workspace, composed=composed) if args.subcommand == "list"
                  else show_pipeline(workspace, args.pipeline, args.record, composed=composed))
        out(output, end="")
        return exits.OK
    raise AssertionError("unhandled command")


def run_guidance(args, *, out) -> int:
    """``otto guidance``: the workspace's documents, or one addressable identity."""
    from ..skills.builder import _real_anchors
    composed = compose_workspace(load_workspace(args.root, validate_registrations=False),
                                 package_root=PACKAGE_ROOT)
    workstreams = providers.guidance_workstreams()
    guidance_uses, render_guidance, selected_settings = (
        workstreams.guidance_uses, workstreams.render_guidance, workstreams.selected_settings)

    config = load_skill_config(args.root)
    inventory = discover_documents(args.root, config, composed=composed, include_replaced=True)
    if args.guidance_command == "list":
        records = [document_provenance(doc) for doc in inventory]
        if args.json:
            out(json.dumps(records, ensure_ascii=False, indent=2))
        else:
            for record in records:
                status = "effective" if record["effective"] else "replaced"
                out(f"{record['id']} [{status}; {record['kind']}] — {record['title']}")
                if record["replaces"]:
                    out(f"  Masks {record['replaces']} at SHA-256 {record['masked_sha256']}")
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
            out(json.dumps({"id": args.identity, **asdict(setting)}, indent=2))
        else:
            out(f"{fragment} — {setting.value} {setting.unit} from {setting.source}")
            out(f"Default {setting.default} {setting.unit} from {setting.default_source}")
            out(f"Guidance for {setting.consumer}. Actual schedules require a run binding.")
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
            out(json.dumps(record, ensure_ascii=False, indent=2))
        else:
            out(f"{identity} — {path}")
            out(f"Source SHA-256: {record['content_sha256']}")
            out(source, end="" if source.endswith("\n") else "\n")
        return exits.OK
    doc = _lookup(inventory, identity)
    # Keep the authored source separate from generated navigation.
    original = doc.source_text
    body = render_guidance(doc, inventory, args.root, config, portable=True, composed=composed)
    if separator and fragment not in _real_anchors(body):
        raise ValueError(f"missing heading in {args.identity}")
    if args.json:
        out(json.dumps({**document_provenance(doc), "source": original,
                        "body": body}, ensure_ascii=False, indent=2))
    else:
        out(f"{doc.canonical_id} — {doc.source_path}")
        out(f"Source SHA-256: {doc.content_sha256}")
        out(original.split("\n---\n", 1)[0] + "\n---\n")
        out(body, end="" if body.endswith("\n") else "\n")
    return exits.OK
