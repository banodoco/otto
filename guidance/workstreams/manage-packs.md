---
description: Select, upgrade or remove a pack in a workspace, grant its declared tools trust, discharge its adaptation obligations, and clear the release gate.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager, worker
---

# Manage packs

## When to use

When a workspace must take up, move or drop a pin on a pack — an in-wheel base pack, a third-party `git` pack or the workspace's own `local` pack — and carry the trust, adaptation and release consequences that follow. Use it at selection, at a pin bump, at a removal, and whenever `otto packs status` reports outstanding work. Authoring a pack of your own is [Author a pack](author-pack.md); reconciling the workspace's own edits against an incoming update is [Reconcile a workspace](reconcile-workspace.md); choosing the layer is [Build on Otto](building-on-otto.md).

## Outcome

The workspace's `[[packs]]` selection names exactly the packs it means to run; every vendored byte matches its recorded `sha256`; each declared tool has a Lead- or Owner-approved, ref-only trust grant; every adaptation pass is applied, visibly declined or unopened; and no release is frozen while a selected pass is due, held or untrusted.

## Inputs

- The workspace's `otto.toml` `[[packs]]` selection, `.otto/trust.toml`, the tracked `.otto/provenance/<pack>/` shards and the `bindings/<pack>/` answers.
- A `git` pack's repository URL and the exact commit (40 or 64 hex); a `local` pack's bytes already under `.otto/packs/<id>/`; a `wheel` pack is pinned by the Otto release itself.
- The recorded authority: the Lead or Owner session that approves a trust grant or a pin bump, and where that approval is written. A selection, preview or CI check grants no authority of its own.

## Procedure

**Installation, selection and execution are three separate decisions.** Syntax and structure are [Build on Otto](building-on-otto.md) and the [glossary](../glossary.md); this page is the workspace-side procedure.

### Select

1. Add one pack with `otto packs add <id> --origin git --repo <url> --commit <sha>`, `--origin wheel`, or `--origin local`. A `git` pack is fetched at its exact commit and vendored under `.otto/packs/<id>/` with the `sha256` of the vendored tree recorded; a `local` pack must already exist there; a `wheel` pack is pinned by the Otto release. A floating ref or a bad digest is refused.
2. Activate data explicitly with `--select <name>`, repeated once per item. Available is not active: there are no wildcards and no implicit dependency activation. `requires.packs` is resolved and checked but is never a second selection, and `requires.capabilities` is checked against what the host template provides — a missing or version-incompatible entry is refused **by name**, never silently downgraded.
3. Inspect the selection with `otto packs list` and `otto packs show <id>`. The `packs-current` always check verifies every vendored `sha256`, valid `select` ids, typed inputs, route bindings and non-forged shards; it never fails merely because a pass is due.

### Grant tool trust

A pin alone is never execution authority. Execution needs a **named authority plus a verified byte check, for every origin** (`wheel`, `git`, `local`).

1. Write a grant in the tracked, ref-only `.otto/trust.toml` naming the tool, its pack and origin, the exact `sha256` of the pack bytes it approves, and the trusted executable record to run. The grant is read only from the immutable Git OID — never from a working tree — so a dirty checkout cannot grant itself the right to run code.
2. Have the Lead or Owner approve it (the two-pull-request default: the grant lands on `main` first, then the pin or bump). `otto settings` reports the selection, trust grants and floors.
3. Run a declared tool with `otto tool <id> <operation>`, scoping its inputs and outputs with `--input-root <dir>` and `--out <path>`. The child runs out of process with an explicit environment allowlist; Otto's own venv is never mutated and no ambient policy directory is read. An untrusted tool is refused before anything is spawned (`untrusted-tool`), an operation outside the tool's declared set is refused (`operation-not-declared`), and bytes that do not match the grant are refused (`untrusted-bytes`).

### Upgrade

1. Preview the pin move with `otto packs update <id> --commit <sha>`. The preview lists the per-file diff of the vendored bytes, the passes a move re-opens, the new items the workspace has not selected, and the trust step a declared tool needs. It writes nothing.
2. Review it as one pin bump: the pin, the vendored tree and the generated views change and nothing else. Only the bindings whose recorded inputs changed re-open; local bytes survive.
3. Commit the reviewed plan with `otto packs update <id> --commit <sha> --apply --expect <token>`. The apply is refused if the tree has moved on since the preview — the token binds the change that lands to the plan you read.

### Discharge adaptation obligations

1. Run `otto packs status`. It recomputes the durable queue from the trusted tree (the triggers are select, update, base, fact, binding, remove, drift and missing-history), routes each due obligation to exactly one owner as the generic `adaptation-due` obligation, and lists the declines that stay visible. The queue is recomputed from the tree, never a second ledger.
2. Execute each pass on its declared route; a pass records its inputs and lands its tracked provenance shard. A binding re-opens only when an input it recorded changed, so unchanged inputs mean no work.
3. Record the one legal skip with `otto packs decline <id> <pass> --authority <ref>` — a visible `declined` shard whose authority is named — and return it with `otto packs reopen <id> <pass>`. A declined pass stays visible until it is reopened.
4. A pass that rewrites existing prose takes the Semantic-PR path — [Adapt a pack](adapt-pack.md). A heavily customised connected workspace replays upstream onto its own edits with [Rebase a pack](rebase-pack.md). A pass whose change a declaration can express needs no Semantic PR: it carries its deterministic shard and its review. An edit the workspace owns rather than the pack — its own Markdown, answers, settings or scripts, with no local pack at all — is reconciled by hand through [Reconcile a workspace](reconcile-workspace.md) and needs no provenance record.

### Remove

1. Preview with `otto packs remove <id>`. The preview names what the removal would touch and refuse, in step order.
2. Commit with `otto packs remove <id> --apply --expect <token>`: deselect (drop the `[[packs]]` table), regenerate the derived state, and release the pack's bytes as **one** multi-file transaction. The bytes go last and only while no pass still owes unwinding, so link checks stay green until the last provenance shard is empty. A pack whose spans are not yet unwound is refused: unwinding runs through the Semantic-PR path ([Adapt a pack](adapt-pack.md)).

### Clear the release gate

The `packs-adapted` core gate refuses a release `freeze` while any selected pack is due, held by a live runtime lease, retiring, or its declared tool is untrusted, naming the pack that owes work. The release's Qualification table names exactly the packs adapted for that release. A release does not ship stale.

## Completion

The selection is current, every declared tool is trusted, each adaptation pass is applied, visibly declined or unopened, and a release over the selection freezes only when the `packs-adapted` gate clears. Every refusal named a pack: which one owes work, and the exact step that clears it.
