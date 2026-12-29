---
description: Reconcile a workspace with an incoming engine, template or pack update — compare the effective versions, choose the smallest durable home per change, prove the result and keep the way back.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager, worker
---

# Reconcile a workspace

## When to use

Before accepting a new template, changing the selected packs, following several skipped releases, or bringing an older copy of a shared procedure back into sync — and whenever a workspace owns edits that an update would move. **A person can perform the entire comparison by hand, in a workspace with no optional pack at all.** A `local` pack, an assisted pass and a fork are all optional: a team that only wants to change its own emphasis edits its own file and tests the result, and no version change is required for that. Use it *with* the pack workstreams rather than instead of them — selecting, upgrading or removing a pack is [Manage packs](manage-packs.md), replaying upstream onto tracked overrides with the checklist is [Rebase a pack](rebase-pack.md), rewriting a selected pack's prose is [Adapt a pack](adapt-pack.md), and choosing the core, pack or workspace layer is [Build on Otto](building-on-otto.md).

## Outcome

The team sees, per change, what the update would do, what stays local and what still needs a decision, and it can take the upgrade, take a smaller independent change or keep its current revision. Every changed instruction has an owner and an edit location, a clean rerun has no unexplained change, and a maintainer can recover the previous behaviour without losing the work that followed it.

## Inputs

- The workspace's actual declaration, installed versions, prior template and pack contents, the proposed revision, its local work including uncommitted changes, and one example of behaviour that must survive.
- The recorded identities: template name, version and catalogue digest; engine commits; the selected contributions; and each pack's origin — `wheel`, `git` by exact commit, or `local` bytes — with its recorded digest.
- The owner of the change, outstanding reviews, active assignments, holds and the allowed paths. Reuse an existing pin PR rather than opening a second one, and avoid concurrent editors on its branch.
- Nothing here grants authority: a preview, a green check or a merged pin is not approval to publish, spend or force-push.

## Procedure

The comparison is **rendered, not judged**: the diffs, the digests and the previews below are mechanical, reach no network and make no model call, so the whole procedure is complete without an AI pass. An agent may suggest a resolution later; the team decides, and the mechanical evidence is what the decision cites.

### Keep a recoverable starting point

1. Work in an isolated checkout. Record the current workspace commit and preserve pending edits separately, including authored new files. Do not copy secrets into a review.
2. Locate the exact old and new identities from the Inputs and check that the **old** catalogue reproduces the recorded digest. Recover missing history from the recorded source rather than assuming today's upstream.
3. If the old base cannot be reconstructed, leave the pin alone and review the local files by hand. **Never substitute today's upstream for the old base**, and never initialise over a live tree or replace its records, answers or authorisations.

### Compare three inputs

Compute two diffs before editing anything, and match items by qualified identity and purpose rather than by path, so a renamed or deleted item is still matched to its successor:

| Comparison | Answers |
| --- | --- |
| old upstream → new upstream | What the update actually changes, including a change **hidden behind a local copy** |
| old upstream → what the team runs | What the workspace actually owns, and where each edit lives |

1. Compare **both effective versions** — the version in force now and the version the update would produce — not just the file differences. Read the brief, skill, tool or command people actually use.
2. Compare the shared source hidden by a replacement, starter copies, local Markdown, configuration, scripts, tests and links, and include changes **outside a pack's declared files**: a pack may target roles, workstreams, checks, templates or docs anywhere in the workspace, exactly as a workspace may edit a file no pack declares.
3. Read [Manage packs](manage-packs.md) for the available operations, and preview the matching one: `otto upgrade` against the matching previous catalogue for an engine change, `otto packs update ID --commit SHA --json` for a Git pack, and the two revisions in the workspace for a local source. These previews are inputs to the decision, not the decision.
4. **A deleted source is a decision, not an empty diff.** When upstream deletes an item the workspace still uses, the local copy is now a fork of it: either port the deletion or keep the local file deliberately, named as local, and never resurrect the shared path silently. When the *old* source is missing or unrecoverable, say so and fall back to hand review at the recorded pin.
5. **An unchanged version is not an unchanged input.** Compare the recorded **digests** — the template catalogue and each shared rule a local file masks — not the version number: a same-version update can still move a shared rule's bytes, and a local replacement that masks that rule hides the move from the workspace's own rendering. Equally, a supplied sample file whose bytes are **identical to the candidate's** is not a local edit, so set it aside; a pre-existing or user-edited copy is preserved and never rewritten by the update, and is compared against the candidate as the workspace's own file.

### Choose per change

Capture just the exceptions in the existing PR, each with its reason, reviewer and proving example.

| Situation | Decision |
| --- | --- |
| New upstream default, no local change | Take it after checking the effective result. Keep new optional features off until selected. |
| Team-specific preference or parameter | Keep a local file, answer, setting or short addition. The team can edit it again without writing a pack. |
| A copied default or whole replacement | Compare with its original, reconnect unchanged defaults after parity, keep real differences local, and preserve starter records even when their upstream example changes. |
| Both sides change the same instruction, or two instructions disagree | Combine them by hand or defer. Write the behaviour that decides the conflict and test it. If two packs claim the same region, stop before a write. |
| A generally applicable fix | Propose it at the originating pack or shared guidance. Keep the local fix until a released and adopted version proves equivalent. |
| A reusable optional method | Offer a pack only when someone would select, update and remove it as a unit; move the procedure with its tests and leave answers, history and live authority with each consumer. |
| Independent direction | Stay on the current pin, or plan a deliberate fork. A manual edit alone never detaches a workspace. |

If a team prefers starting from the new version, render it in a second empty directory and reapply the local decisions there, then compare against the original before proposing a patch back to the existing workspace.

### Review interactions

Trace conflicting changes across files **even when Git merged them cleanly**. Include renamed targets, missing hooks, edited owned spans and defaults hidden by old copies, and leave the last working version selected while the team's intent is uncertain.

**Reject a clean merge that changes intent.** A local worker brief says *schedule hourly*; the updated workstream says *milestones only*. The two share no overlapping line, both parse, and the merge is syntactically valid and green — and it is still a contradiction. Write down the behaviour that decides it and check it: a worker must set no timer, and a continuing manager must prove its wake path. If either check fails, keep the old pin and repair the instruction. **A syntactically valid merge cannot establish intent**, so a green preview is a floor and never the decision.

### Apply the reviewed change

1. Recheck the inputs immediately before applying, and regenerate the comparison on any drift.
2. **Keep the pin PR and the adaptation PR separate.** The pin move lands as one reviewed change: the pin, the vendored bytes and the generated views, and nothing else. A genuinely pack-owned prose change inside existing text goes through [Adapt a pack](adapt-pack.md) and [Rebase a pack](rebase-pack.md) with its own evidence and independent review. Ordinary local edits stay ordinary PRs and require no provenance record.
3. Default to reviewed immutable trust, then the selected pin, then adaptation where required. Keep dependent behaviour held until it is ready, never edit generated skills or Git vendor files to resolve a conflict, and never expand a rolling bot's write scope to hide a migration.

### Preview and apply

Run only the matching preview from the workspace root with the variables set to reviewed values. For a wheel change, use the candidate installed from its exact Otto VCS commit, and set `OWNER` and `INTAKE` to workspace-relative records, `AUTHORITY` to the existing decision reference and `PREVIOUS` to the verified old Otto package directory. Pass the matching `--pin-tag` as well for a tagged pin, and keep the output outside the checkout so it cannot change the preview:

```sh
otto upgrade --owner "$OWNER" --intake "$INTAKE" --authority "$AUTHORITY" \
  --previous-package "$PREVIOUS" --pin-commit "$OTTO_SHA" --preview
```

After approval, repeat those arguments replacing `--preview` with `--apply "$PREVIEW_ID"`. For an independent Git pack, preview with `otto packs update "$ID" --commit "$PACK_SHA" --json` and, after the same review, apply with `otto packs update "$ID" --commit "$PACK_SHA" --apply --expect "$TOKEN"` using that preview's token. A preview writes nothing; the transaction updates local files, and the ordinary PR is still required.

### Prove the result and the way back

1. Rebuild skills and views, run `otto check` and the workspace's own validation, replay the examples, and compare the selected sources on a clean offline clone.
2. Inspect the altered launch briefs, active checks, duties, routing and permissions. Confirm behaviour is unchanged, including answers and historical approvals, then repeat the preview and expect no new work.
3. Rehearse restoring the matching engine, catalogue, pack selections, grants, answers and affected text **in reverse dependency order**, rebuild and compare. Stop on intervening human changes: never erase later evidence, rewrite spent reviews, change a holder or restart a timer.
4. A local file with no upstream counterpart stays local unless the team chooses otherwise, and a green preview is never the whole proof: compare the active roles, duties, bindings, skills, checks and tool access before and after a trial apply in a disposable copy. An old missing or empty `select` can activate future additions, and a newly added duty can share a selected role's name; confirm the effective set rather than trusting the reader that produced it.

### Hand over changed practice

1. When the change moves the Otto pin, include the affected role, the next action and the proof the workspace's pin instructions ask for — `otto pin-instructions --for <role>` prints them, and the same fields belong in the handoff when nothing else moves. For Git or local changes alone, use the same fields in the existing PR or handoff without moving the pin.
2. Distinguish notification, acknowledgement, loaded revision and first verified use, and check the first affected task or normal wake with the existing Lead. **A merged pin alone proves only that the declaration moved.**
3. Promoting a local fix back to the originating pack or shared guidance is a **separate, optional choice**, never a condition of keeping it: the local file keeps working until a released and adopted version proves equivalent.

## Completion

The PR records the starting and proposed identities, the important local decisions, unresolved holds, the actual proof and the rollback. Every affected instruction has an owner and an edit location, a clean rerun has no unexplained change, and no contradiction was merged on syntax alone. The receiving team either accepts the exact revision with evidence of changed practice, or stays on the prior version with a named next decision.
