---
description: Rebase upstream onto a connected workspace's own edits with the opt-in 3-way LLM checklist — machine diff, three-bucket sort, a reviewable checklist recorded as the pass's shard, and a reviewed apply that advances the override stamps.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager, worker
---

# Rebase a pack

## When to use

When a workspace is **staying connected** but has drifted far enough that a base or stacked pack's upgrade would move a target it has overridden — or the workspace is heavily customised and would rather replay upstream onto its own edits than lose either side. The owner names this path per workspace; it is never implicit. A workspace that stays connected *without* overrides never needs the checklist, and one that would rather stop receiving upstream updates takes the hard fork instead ([Build on Otto](building-on-otto.md)). Adapting one pass's prose is [Adapt a pack](adapt-pack.md); selecting or upgrading a pack is [Manage packs](manage-packs.md); reconciling the workspace's own files by hand, with no local pack at all, is [Reconcile a workspace](reconcile-workspace.md).

## Outcome

Upstream `origin@v1 → upstream@v2` is replayed onto the workspace's tracked overrides and `local` pack through one reviewable checklist: every changed item is classified `auto-take`, `auto-keep` or `true collision`; every collision carries a recommendation and one `[ ] take / keep / merge` line; the checklist is recorded as the pass's provenance shard; and the approved checklist is applied in one reviewed PR that advances the override target-version stamps `v1 → v2`. Nothing advances on an unapproved or partially reviewed checklist.

## Inputs

- The workspace's recorded `origin@v1` and the pack's `upstream@v2`, both as exact commits, and the workspace's tracked overrides (`.otto/overrides/<pack>.toml`) and its `local` pack.
- The workspace side is **its tracked overrides and `local` pack only** — never the vendored pack bytes, which are the pack's own history and move with the pin rather than being edited in place.
- The owner's recorded decision to take this path, and the independent `review` route for the apply.

## Procedure

`rebase-pack` is a checklist procedure, not a second engine: it reuses `adapt-pack`'s ledger, Facts block and the `PK-4b-core` transaction, and adds only the 3-way reconciliation below.

### 1. Machine 3-way diff

Compute two diffs, mechanically, before any file is edited:

```
git diff <origin@v1> <upstream@v2>
git diff <origin@v1> <workspace overrides/local>
```

The first is the upstream change; the second is the workspace's own change. The workspace side reads its tracked overrides and `local` pack, never the vendored `.otto/packs/<id>/` bytes.

### 2. Three-bucket sort

Classify every changed item by comparing the two diffs on the same rule, workstream or override:

| Bucket | Meaning |
| --- | --- |
| `auto-take` | Upstream improved an item the workspace never touched — take upstream's version. |
| `auto-keep` | The workspace edited an item upstream left alone — keep the workspace's version. |
| `true collision` | Both changed the same rule, workstream or override — neither side wins silently. |

### 3. Reviewable checklist — the pass's provenance shard

Before any file is edited, read both intents and write a concrete checklist: one `[ ] take / keep / merge` line per item, plus a **recommendation** for every `true collision`. Record it as the pass's tracked provenance shard (`.otto/provenance/<pack>/<semantic>.toml`), with the trusted prior state, the target revision, the independent approval reference and the fact values it bound to. The checklist is the reviewable artefact, and a `true collision` is never auto-resolved.

### 4. Reviewed apply and pin bump

Apply the **approved** checklist in one reviewed PR, and bump the pin through the same transacted move the connected path uses (`otto packs update <id> --commit <sha> --apply --expect <token>`). Run `otto check --base <ref>` and the tests, then advance the override target-version stamps in `.otto/overrides/<pack>.toml` from the version they were written against (`v1`) to the new one (`v2`). Nothing advances on an unapproved or partially reviewed checklist: a partially reviewed checklist is an incomplete rebase, not a smaller one.

### 5. Scope and PR order

The checklist covers what the **pack** owns: the workspace's tracked overrides and its `local` pack. Ordinary workspace files — its own Markdown, answers, settings and scripts, even with no local pack at all — take the same three decisions by hand, through [Reconcile a workspace](reconcile-workspace.md); they carry no Facts block and no provenance shard, and a hidden upstream change behind a local copy or a deleted source is a manual decision rather than a checklist line.

Order the pull requests so the pin lands before the prose it justifies. A **pin PR** carries the pin, the vendored tree and the generated views and nothing else — the rule `packs-isolation` enforces — so when a workspace lands the move on its own, that PR goes first and the accepted checklist follows as an **adaptation PR carrying one `update` trigger and its shard**. The rebase's own PR is an adaptation PR and may carry the transacted pin move with the accepted checklist, because one `update` justifies both, but the override stamps advance only after the accepted result is verified. Keep the trust, pin and adaptation reviews isolated even when their diffs are prepared together, treat a moved base, head or target as invalidating the approval, and remember that a pin PR alone advances nothing.

## Completion

Every changed item sorts into exactly one bucket; every `true collision` carries a recommendation and a signed `[ ] take / keep / merge` line; the checklist is recorded as the pass's shard; and the approved checklist has been applied in one reviewed PR whose checks pass and whose override target-version stamps read `v2`. The workspace's own edits survive, upstream's improvements land, and no collision was resolved silently.
