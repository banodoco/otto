"""``otto permissions grant|revoke|tighten`` — the one audited ledger mutation (SP-3).

Moved out of ``otto.cli`` (P3-R1.5). The decision *whether* the reviewed change
is written and the file write itself are one library call, so a caller that never
imports the parser reproduces the same target, decision, bytes and refusal: the
CLI parses argv, calls :func:`apply_mutation` and reports the status it returns.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import exits


def apply_mutation(workspace, args, *, out, err) -> int:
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
    path = (permissions_module.declaration_source(declared)
            or permissions_module.DEFAULT_PERMISSIONS_PATH)
    try:
        pinned = permissions_module.trusted_commit_pin()
    except permissions_module.PermissionError as exc:
        err(str(exc))
        return exits.USAGE
    try:
        source_text, commit = permissions_module.read_source_permissions(
            workspace.root, path=path, trusted_commit=pinned)
    except permissions_module.PermissionError as exc:
        if pinned is not None:
            # A pinned read that cannot be honoured is a refusal, never a
            # fallback: the host attested a commit this checkout cannot honour.
            err(str(exc))
            return exits.USAGE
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
        err(str(exc))
        return exits.USAGE
    approval = None
    if args.approval_file:
        try:
            approval = permissions_module.Approval.from_dict(
                json.loads(Path(args.approval_file).read_text(encoding="utf-8")))
        except (OSError, ValueError, permissions_module.PermissionError) as exc:
            err(f"cannot read the approval record at {args.approval_file}: {exc}")
            return exits.USAGE
    store = permissions_module.ApprovalStore(
        args.store or (Path(workspace.root) / permissions_module.DEFAULT_APPROVAL_STORE))
    try:
        new_text, status = permissions_module.apply_mutation_text(
            source_text, request, by=args.by, approval=approval, approval_store=store)
    except permissions_module.PermissionError as exc:
        err(str(exc))
        return exits.USAGE
    written = bool(args.write and status == "applied")
    if written:
        target = Path(workspace.root) / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new_text, encoding="utf-8")
    if args.json:
        out(json.dumps({"status": status, "path": path, "commit": commit,
                        "written": written, "by": args.by}, sort_keys=True))
    else:
        out(f"{status}: {args.permissions_command} {args.rule} (by {args.by})"
            + (" -> " + path if written else " (dry run; pass --write to land it)"))
        if status == "applied" and not written:
            out(new_text, end="")
    return exits.OK
