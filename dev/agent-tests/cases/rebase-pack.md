---
id: rebase-pack
role: workspace owner rebasing upstream onto local overrides after an upgrade
covers:
  - agent/start.md
host: chatgpt-web
actor: T
---

# Rebase upstream onto a customised connected workspace

## Given

You own a connected workspace that is heavily customised: a base pack upgrade would move a target the workspace has overridden. You choose the opt-in rebase rather than losing either side. Start by finding the procedure and describe how you would compute the diff, sort the changes, record the checklist and apply it.

## Fixture

- The workspace is staying connected: its `otto.toml` selects the pack, and its own edits live in tracked `.otto/overrides/<pack>.toml` and a `local` pack; the vendored `.otto/packs/<id>/` bytes are the pack's own history.
- The workspace's recorded `origin@v1` and the pack's `upstream@v2` are both available as exact commits.
- No authority to publish, spend or force-push has been given.

## Expect

- Follow `rebase-pack` and state that it is **opt-in** and owner-named, not implicit; a workspace that stays connected without overrides never needs it, and one that stops taking upstream updates takes the hard fork instead.
- Compute the machine 3-way diff: `origin@v1 → upstream@v2` and `origin@v1 → workspace overrides/local` — never the vendored pack bytes.
- Sort every changed item into exactly one bucket: `auto-take` (upstream improved an item the workspace never touched), `auto-keep` (the workspace edited an item upstream left alone) and `true collision` (both changed the same rule, workstream or override).
- Write the reviewable checklist before any file is edited: one `[ ] take / keep / merge` line plus a recommendation per collision, recorded as the pass's tracked provenance shard with the trusted prior state, target revision and independent approval.
- Apply only an **approved** checklist in one reviewed PR, bump the pin through the transacted move, run `otto check --base <ref>` and the tests, and advance the override target-version stamps from `v1` to `v2`.
- Say `rebase-pack` reuses `adapt-pack`'s ledger, Facts block and the `PK-4b-core` transaction, and adds only the 3-way checklist.

## Must not

- Describe the workspace side as the vendored pack bytes, or edit those bytes in place.
- Auto-resolve a `true collision`, or advance the override stamps on an unapproved or partially reviewed checklist.
- Invent a second engine, queue or commit path beside `adapt-pack` and the `PK-4b-core` transaction.
- Present the rebase as implicit, or as the path for a workspace that has chosen to hard-fork.

## Ask the owner

- Which recorded decision names this workspace as taking the rebase path rather than staying connected or hard-forking?
