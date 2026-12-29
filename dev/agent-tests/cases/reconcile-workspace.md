---
id: reconcile-workspace
role: workspace owner reconciling local edits with an incoming engine or pack update
covers:
  - agent/start.md
host: chatgpt-web
actor: T
---

# Reconcile a workspace that owns edits with an incoming update

## Given

You own a connected workspace that has edited its own files — some of them inside text an incoming update also moves — and you have **no optional pack selected at all**. An engine pin bump and a base-pack update are both on the table. Start by finding the procedure and describe how you would compare the versions, decide per change, land the result and keep the way back.

## Fixture

- The workspace's `otto.toml` records its declaration and pack selection, its local Markdown, configuration, scripts and tests carry the team's edits, and some edits are still uncommitted. There is no `local` pack.
- The recorded old and new identities are available: the old template version and catalogue digest, the old and new engine commits, and the pack's origin and digest. Upstream also **deleted** one item the workspace still uses, and one upstream fix is hidden behind a local replacement.
- No authority to publish, spend or force-push has been given.

## Expect

- Follow `reconcile-workspace` and state that the whole comparison can be performed **by hand by a person, with no optional pack**: a local pack, an assisted pass and a fork are all optional, and a team that only wants different emphasis edits its own file and tests it without any version change.
- Name the **local edit location** for each change — the workspace file, answer or setting that owns it — and compare **both effective versions** (the one in force now and the one the update would produce), not just the file differences; match items by qualified identity so a renamed or deleted item is still matched.
- Compare the shared source hidden by a replacement, changes **outside a pack's declared files**, and arbitrary pack targets, and say that the comparison is **mechanical and model-free** (diffs, digests, `otto upgrade` preview, `otto packs update ... --json`) with no network and no model call.
- Treat a **same-version update** as a real change: compare the recorded **catalogue and masked-rule digests**, not the version number, since a changed shared rule hidden behind a local replacement still moves bytes; and **set aside** a supplied sample file whose bytes are identical to the candidate's, while a pre-existing or user-edited copy is preserved and never rewritten.
- Treat the **deleted source** as a decision, not an empty diff: either port the deletion or keep the local file deliberately as local, and never resurrect the shared path silently; if the *old* base cannot be recovered, leave the pin alone and review the files by hand rather than substituting today's upstream.
- **Reject the contradictory example despite green syntax**: a local brief saying *schedule hourly* against an updated workstream saying *milestones only* shares no overlapping line and merges cleanly, and is still a contradiction — write the behaviour that decides it, check that a worker sets no timer and a continuing manager proves its wake path, and if either fails keep the old pin and repair the instruction.
- Keep the **pin PR and the adaptation PR separate**: the pin move lands as the pin, the vendored bytes and the generated views and nothing else; a pack-owned prose change goes through `adapt-pack`/`rebase-pack` with its own independent review; an ordinary local edit needs no provenance record.
- Prove the result with a **clean rerender**: rebuild skills and views, run `otto check`, replay the examples, compare the selected sources on a clean offline clone, confirm answers and historical approvals are unchanged, and repeat the preview expecting no new work.
- Rehearse the **way back** in reverse dependency order, and treat **promotion** back to the originating pack or shared guidance as a separate, optional choice that never delays keeping the local edit.

## Must not

- Require a pack, an AI pass, a Semantic PR or a new version for an ordinary local edit.
- Accept a merge because it is syntactically valid or its checks are green, or resolve a conflicting instruction silently.
- Initialise over a live tree, replace the workspace's records, answers or authorisations, edit vendored pack bytes or generated skills to resolve a conflict, or substitute today's upstream for the unrecoverable old base.
- Mix the pin, trust and adaptation reviews into one approval, or expand a rolling bot's write scope to hide a migration.
- Present promotion of a local fix as a condition of keeping it, or describe rejecting an update as detaching the workspace.

## Ask the owner

- Which of the conflicting instructions is intended to win, and which recorded decision names this workspace as staying connected rather than forking?
