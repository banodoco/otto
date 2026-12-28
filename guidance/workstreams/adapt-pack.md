---
description: Take a pack's prose adaptation through the Semantic-PR path — record one pass, emit its immutable Facts block, prove its scope with the PR checks, sign it independently and unwind it at removal.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager, worker
---

# Adapt a pack

## When to use

When a selected pack must change prose that already exists in the workspace — a rule, a workstream or a version-stamped override the workspace has edited — rather than contribute a plainly declared record kind, check or view. This is the **Semantic-PR path**, and it is **Stage B**. Use it on the pass's declared `route` once `otto packs status` reports the pass due. Selecting, upgrading or removing a pack is [Manage packs](manage-packs.md); authoring the pack is [Author a pack](author-pack.md); choosing the layer is [Build on Otto](building-on-otto.md).

## Outcome

Each due pass is recorded once as one Semantic PR: a deterministic context packet carrying the generated `<!-- otto-facts:start -->` Facts block and the intent spans the pass owns, and a tracked `.otto/provenance/<pack>/<semantic>.toml` shard that binds the trusted prior state, the target revision and the two digests. The `packs-isolation` and `adapt-facts` PR checks pass against the base, the independent `review` route signs the chunk digest and the Facts digest, and a removal unwinds every span before it releases the pack's bytes.

## Inputs

- The selected pack, its one due pass (`.otto/provenance/<pack>/<semantic>.toml`), and the workspace's tracked overrides (`.otto/overrides/<pack>.toml`) and `local` pack that the pass may edit.
- The pass's declared `route` from the workspace's `model-routing.yaml`, and the independent `review` route that signs off — neither the pass's own route.
- The base revision for the PR checks and the trusted prior state the shard binds to. `otto check` reaches no network and makes no LLM call.

## Procedure

Deterministic apply covers what a declaration can express; a rewrite of existing prose is the case a declaration cannot, so it is a **Semantic PR** (contract §12). One pass is one pull request, with one record and one proof of scope.

### Record the pass

1. Recompute the queue with `otto packs status`. It evaluates each shard through the one due core over the triggers `select`, `update`, `base`, `fact`, `binding`, `remove`, `drift` and `missing-history`, and routes each due pass to exactly one owner as the generic `adaptation-due` obligation. The durable clock lives in `.otto/state/queue.toml`; the queue is recomputed from the tree, never kept in a second ledger.
2. Record the pass once through `otto.adaptations.record` — the one writer. It derives the changed targets from the shard's **owned intent spans**, computes the **chunk digest** from the bytes on disk, writes the packet to `semantic-prs/<pack>/<semantic>.md`, and records the **Facts digest** and the **chunk digest** in the shard. A fact branch the tree contradicts cannot be recorded, because the digest is taken over the bytes rather than typed by hand.

### The context packet and the immutable Facts block

The packet *is* the pass's claim of scope, made bytes-deterministic. Its generated Facts v1 block, delimited by `<!-- otto-facts:start -->` and `<!-- otto-facts:end -->`, lists the upstream diff, every changed target and every stale target left unchanged.

- The block is **generated, not written**: regenerate rather than edit. Its bytes hash to the Facts digest the shard records.
- An **intent span** is an owned region of a target file, keyed `(pack, pass, branch, iteration, occurrence)` and stored in the shard with its before and after bytes. The pass edits only *inside* its own spans; an honest new edit records a new span rather than widening an old one.

### Prove the scope with the PR checks

Both are `pr` checks: run them the way the repository runs every pull request, with the base revision named.

```
otto check --base <ref>
```

- `packs-isolation` refuses a **foreign-span** edit (a changed region outside every span the pass owns), an **out-of-target** edit (a file outside the pass's declared targets, its shard and its Semantic PR document), and a **shard transition** on a PR that carries no adaptation trigger. A pin PR touches only the pin, the vendor tree and the generated views.
- `adapt-facts` refuses an **edited or forged Facts block** (its bytes no longer hash to the recorded digest) and a **false fact branch** (the block's chunk contradicts the tree).

### Sign off, decline and reopen

1. The independent `review` route signs off on the **chunk digest** and the **Facts digest** — a route distinct from the pass's own. Record the ACCEPT and its digests on the adaptation PR (see the [adaptation contribution template](../../templates/contribution/adaptation.md)). A false fact branch or an out-of-target edit fails; hashing proves bytes, never authorship.
2. The one legal skip is `otto packs decline <id> <pass> --authority <ref>`: it writes the shard in state `declined` with the owner authority that authorised it, and the pass stays visible. Return it with `otto packs reopen <id> <pass>`. A declined pass is never silently dropped.
3. A pass whose declared route is unbound is parked `held` — visible and routed to nobody — rather than silently downgraded. A workspace may only raise a route binding, never lower it.

### Unwind at removal

A pass owns prose in the workspace until it is unwound, so removal releases spans, not just bytes:

1. Preview with `otto packs remove <id>`: the plan names what the removal would touch and refuse, in step order.
2. Commit with `otto packs remove <id> --apply --expect <token>`. It deactivates first, unwinds every pass through `PK-4b-core`'s one multi-file transaction, keeps the vendored bytes present so link checks stay green until the last provenance shard is empty, and only then deletes the vendor tree. A pass whose span is not yet unwound is **refused** — the retirement runs `retiring --release--> superseded` only once its spans unwind. Human prose and sibling-pack spans survive; the transaction deletes only what this pack owns.

## Completion

Every due pass is recorded once as a Semantic PR whose `packs-isolation` and `adapt-facts` checks pass against the base, whose chunk and Facts digests the independent `review` route has signed, and whose one trigger, declared targets and owned spans match its shard. Each pass is applied, visibly declined or unopened; nothing is invented, hand-edited or forged; and a removal unwinds every span before it releases the pack's bytes.
