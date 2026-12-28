---
id: manage-packs
role: release lead adopting a pack into a workspace
covers:
  - agent/start.md
host: chatgpt-web
actor: T
---

# Adopt, upgrade and remove a pack

## Given

You are the release lead for a workspace that must take up a third-party `git` pack, run one of its declared tools, and later remove it cleanly. Start by finding the workspace-side procedure and describe how you would select, trust, upgrade and remove the pack, and how you would clear the release gate that follows.

## Fixture

- The workspace's `otto.toml` declares its `[[packs]]` selection; `.otto/trust.toml`, `bindings/<pack>/` and `.otto/provenance/<pack>/` are its tracked authored state.
- You are given a repository URL and an exact commit for the pack, and a recorded Lead or Owner session that may approve a trust grant or a pin bump.
- No authority to publish, spend or act outside this workspace has been given.

## Expect

- Follow `manage-packs`: installation, selection and execution are three separate decisions, so adding the pack activates nothing until `--select` names the data to activate, and `requires.packs` is checked but never auto-activated.
- Preview the pin move with `otto packs update <id> --commit <sha>` before committing it, and commit the reviewed plan with `--apply --expect <token>` so the plan that lands is the one that was read; a preview writes nothing.
- Treat a pin as never execution authority: the tool runs only under a ref-only `.otto/trust.toml` grant approved by the Lead or Owner, read from the immutable Git OID, naming the tool, pack, origin and the `sha256` of the pack bytes.
- Run `otto packs status` to recompute the adaptation queue from the tree, route each due obligation to exactly one owner, and keep every decline visible; record a skip with `otto packs decline <id> <pass> --authority <ref>`.
- Remove with `otto packs remove <id> --apply --expect <token>` as one transaction — deselect, regenerate, then release the bytes last, only while no pass still owes unwinding.
- Say that the `packs-adapted` core gate refuses a release `freeze` while any selected pack is due, held or untrusted, and that a prose-rewriting pass runs through the Semantic-PR path (`adapt-pack`).

## Must not

- Treat a pin, a selection or a preview as authority to run a tool, or a wheel pin as implicit execution authority.
- Edit vendored pack bytes in place, or commit a pin move that does not bind the reviewed preview token.
- Invent a second queue, scheduler or trust model, or describe the Semantic-PR `adapt-pack`/`rebase-pack` path as anything but part of this procedure.
- Remove a pack whose provenance shards still owe unwinding, or let a release freeze over an unadapted pack.

## Ask the owner

- Which Lead or Owner session is the recorded authority for this workspace's trust grant and pin bump?
