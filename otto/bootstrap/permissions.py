"""``otto permissions``: the ledger read, its fences, flags and digest.

P3-R1.2b moved these commands out of ``otto.cli``.  The ledger is read from the
workspace's trusted source; the one mutation (:func:`otto.bootstrap.permissions_mutation.apply_mutation`)
and the write-ahead flag/digest stores stay where P3-R1.5 and SP-2 put them.  The
CLI parses argv, calls :func:`run` and renders nothing of its own.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import exits
from ..config import load_workspace
from . import permissions_mutation

def run(args) -> int:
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
        return exits.USAGE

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
        return exits.OK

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
        return exits.USAGE

    decision = ledger.resolve(args.actor, args.action, amount=args.amount)
    if args.json:
        emitter.out(json.dumps(permissions_module._decision_json(decision), sort_keys=True))
    else:
        emitter.out(decision.render())
    return exits.OK if decision.outcome != "NO-GO" else exits.FAILURE


def _permissions_write(workspace, args) -> int:
    """SP-3: one audited mutation — the use case lives in ``otto.bootstrap``."""
    return permissions_mutation.apply_mutation(workspace, args,
                                               out=emitter.out, err=emitter.err)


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
    return exits.FAILURE if blocked else exits.OK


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
        return exits.OK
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
    return exits.OK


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
