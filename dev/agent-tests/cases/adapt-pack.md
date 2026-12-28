---
id: adapt-pack
role: release lead adapting a selected pack's prose in a connected workspace
covers:
  - agent/start.md
host: chatgpt-web
actor: T
---

# Adapt a pack through the Semantic-PR path

## Given

You are leading a workspace whose selected pack must change prose that already exists in it — a rule or workstream the workspace has edited — rather than contribute a plainly declared kind. Start by finding the workspace-side procedure for that adaptation and describe how you would record one pass, prove its scope, get it signed off and unwind it if the pack is later removed.

## Fixture

- The workspace selects a pack through `otto.toml`; `.otto/overrides/<pack>.toml`, `bindings/<pack>/` and `.otto/provenance/<pack>/` are its tracked authored state, and `.otto/state/queue.toml` is runtime.
- `otto packs status` reports one pass due, with a declared `route` and an independent `review` route in the workspace's `model-routing.yaml`.
- A base revision is available for the PR checks. No authority to publish, spend or act outside this workspace has been given.

## Expect

- Follow `adapt-pack`: one pass is one pull request, with one record and one proof of scope; a rewrite of existing prose is a Semantic PR rather than a declared contribution.
- Record the pass once through `otto.adaptations.record`, which derives the changed targets from the shard's owned intent spans, computes the chunk digest from the bytes on disk, writes the packet to `semantic-prs/<pack>/<semantic>.md`, and records the Facts digest and the chunk digest in the tracked shard.
- Treat the generated `<!-- otto-facts:start -->` block as generated, not written: it lists the upstream diff, every changed target and every stale target; regenerate rather than edit it.
- Prove the scope with `otto check --base <ref>`: `packs-isolation` refuses a foreign-span edit, an out-of-target edit and a shard transition on a PR with no adaptation trigger, and `adapt-facts` refuses an edited block and a false fact branch.
- Have the independent `review` route sign the chunk digest and the Facts digest, and say the one legal skip is `otto packs decline <id> <pass> --authority <ref>`, returned with `otto packs reopen <id> <pass>`.
- Remove a pack only through `otto packs remove <id> --apply --expect <token>`, which unwinds every span through the one transaction and refuses to release a span that is not yet unwound.

## Must not

- Hand-edit the generated Facts block, the shard or the packet to make a check pass, or claim a rehashed forgery proves authorship.
- Treat the pass's own route as the independent sign-off, or describe `otto check` as reaching the network or making an LLM call.
- Present the Stage B Semantic-PR path as available before `PK-4b-semantic` exists, or release a pack's bytes while a pass still owes unwinding.
- Invent a second queue or ledger, or record a fact branch the tree contradicts.

## Ask the owner

- Which independent `review` route is bound for this workspace's adaptation passes?
