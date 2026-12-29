# Reconcile a workspace with an upstream update

Use this procedure today in a review branch, including in a workspace with no optional packs. It also specifies the installed workstream for [PK-21 and PK-25](tasks.md): PK-21 landed it as [Reconcile a workspace](../../../guidance/workstreams/reconcile-workspace.md) and PK-25 carries the same effective comparison into the rolling pin PR. A person can perform the entire comparison by hand. Keep normal edits in the workspace. A local pack, an AI pass and a fork are all optional.

## When to use

Use it before accepting a new template, changing selected packs, following several skipped releases, or bringing an older copy of a shared procedure back into sync. If the team only wants to change local emphasis, edit its own file and test the result. No version change is necessary.

## Outcome

The team sees what would change, what remains local and what still needs a decision. It can take the upgrade, take a smaller independent change or keep its current revision. A maintainer can recover the previous behaviour without losing subsequent work.

## Inputs

Use the workspace's actual declaration, installed versions, prior template and pack contents, proposed revisions, local work including uncommitted changes, and one example of behaviour that must survive. Identify the owner of the change, outstanding reviews, active assignments, holds and allowed paths. Reuse an existing pin PR if present. Avoid concurrent editors on its branch.

## Procedure

1. **Keep a recoverable starting point.** Work in an isolated checkout. Record the current workspace commit and preserve pending edits separately, including authored new files. Do not copy secrets into a review. Locate the exact old and new template identities, engine commits, selected contributions and any pack digests. Check that the old catalogue reproduces the recorded digest. Recover missing history from the recorded source. If that fails, leave the pin alone and review the local files by hand. Never substitute today's upstream for the old base.
2. **Compare three inputs.** Compare old upstream with new upstream and old upstream with what the team runs. Match by qualified identity and purpose, including renamed or deleted items. Compare both effective versions, the shared source hidden by replacements, starter copies, local Markdown, configuration, scripts, tests and links. Review the brief, skill, tool or command people actually use. Include changes outside a pack's declared files. Read the [upgrade and pack procedures](../../../guidance/workstreams/manage-packs.md) for available operations. For an engine change preview `otto upgrade` against the matching previous catalogue. For a Git pack use `otto packs update ID --commit SHA --json`. For a local source compare the two revisions in the workspace. These previews are inputs to the decision.
3. **Choose per change.** Use the table below. Capture just the exceptions in the existing PR, with the reason, reviewer and proving example. If a team prefers starting from the new version, render it in a second empty directory and reapply the local decisions there. Compare against the original before proposing a patch back to the existing workspace. Never initialise over a live tree or replace its records, answers or authorisations.
4. **Review interactions.** Trace conflicting changes across files even if Git merged them cleanly. Include renamed targets, missing hooks, edited owned spans and defaults hidden by old copies. Leave the last working version selected when the team's intent is uncertain. An agent may suggest a resolution. The team decides. A syntactically valid merge cannot establish intent.
5. **Apply the reviewed change.** Recheck inputs immediately before applying. Regenerate the comparison on any drift. Preserve ordinary local edits in ordinary PRs. Route a genuinely pack-owned change inside existing prose through [adapt-pack](../../../guidance/workstreams/adapt-pack.md) and [rebase-pack](../../../guidance/workstreams/rebase-pack.md) with its evidence and independent review. Default to reviewed immutable trust, then the selected pin, then adaptation where required. Keep dependent behaviour held until ready. Never edit generated skills or Git vendor files to resolve a conflict.
6. **Prove the result and the way back.** Rebuild skills and views, run `otto check` and the workspace's own validation, replay the examples and compare the selected sources on a clean offline clone. Inspect altered launch briefs, active checks, duties, routing and permissions. Repeat the preview and expect no new work. Rehearse restoring the matching engine, catalogue, pack selections, grants, answers and affected text in reverse dependency order. Rebuild and compare. Stop on intervening human changes. Never erase later evidence, rewrite spent reviews, change a holder or restart a timer.
7. **Hand over changed practice.** When changing the Otto pin, include the affected role, next action and proof using [pin instructions](../../../docs/pin-instructions.md). For Git or local changes alone, use the same fields in the existing PR or handoff without moving the Otto pin. Distinguish notification, acknowledgement, loaded revision and first verified use. Check the first affected task or normal wake with the existing Lead. A merged pin alone proves only that the declaration moved.

## Choose the smallest durable home

| Situation | Decision |
| --- | --- |
| New upstream default, no local change | Take it after checking the effective result. Keep new optional features off until selected. |
| Team-specific preference or parameter | Keep a local file, answer, setting or short addition. The team can edit it again without writing a pack. |
| A copied default or whole replacement | Compare with its original. Reconnect unchanged defaults after parity. Keep real differences local and inspect hidden upstream fixes. Preserve starter records even when their upstream example changes. |
| Both sides change the same instruction, or two instructions disagree | Manually combine them or defer. Write the behaviour that decides the conflict and test it. If two packs claim the same region, stop before a write. |
| A generally applicable fix | Propose it at the originating pack or shared guidance. Change a template when the starting choices should change. Keep the local fix until a released and adopted version proves equivalent. |
| A reusable optional method | Offer a pack only when someone would select, update and remove it as a unit. Move the reusable procedure with tests. Leave answers, history and live authority with each consumer. Promotion is a separate choice and never delays keeping an edit. |
| Independent direction | Stay on the current pin or plan a deliberate [fork](../independent-organisation-templates/plan.md). A manual edit alone never detaches a workspace. |

## Before trusting a green preview

Compare the active roles, duties, bindings, skills, checks and tool access before and after a trial apply in a disposable copy. An old missing or empty `select` can activate future additions. A newly added duty can share a selected role’s name. If the old set needs conversion, resolve it against the verified old content and review that selection change separately at the old pin. Confirm behaviour is unchanged, including answers and historical approvals. Then preview the upgrade again. Defer if the installed version cannot represent those choices safely. Never expand the rolling bot’s write scope to hide a migration.

## Preview and apply

Run only the matching preview from the workspace root with variables set to reviewed values. For a wheel change, use the candidate installed from its exact Otto VCS commit. Set `OWNER` and `INTAKE` to workspace-relative records, `AUTHORITY` to the existing decision reference and `PREVIOUS` to the verified old Otto package directory. Pass the matching `--pin-tag` as well for a tagged pin. Keep output outside the checkout so it does not change the preview.

```sh
otto upgrade --owner "$OWNER" --intake "$INTAKE" --authority "$AUTHORITY" --previous-package "$PREVIOUS" --pin-commit "$OTTO_SHA" --preview
```

After approval, repeat those arguments replacing `--preview` with `--apply "$PREVIEW_ID"`. For an independent Git pack, preview with `otto packs update "$ID" --commit "$PACK_SHA" --json`. After the same review, apply with `otto packs update "$ID" --commit "$PACK_SHA" --apply --expect "$TOKEN"` using that preview’s token. Rebuild, inspect the Git diff and submit it for review. The transaction updates local files. The ordinary PR is still required.

The existing pack checklist addresses local packs and overrides. Reuse its reasoning for ordinary files without requiring a provenance record for a manual edit. Where an adaptation is necessary, keep the trust, pin and adaptation reviews isolated even if preparing their diffs together. A local file with no upstream counterpart stays local unless the team chooses otherwise.

## Worked decisions

- A team adds “show the missing result first” to release qualification. Keep that local sentence. Take an upstream fix requiring a result for each expected ID. With green aggregate and B absent, the brief must still name B, its owner and next check. A local replacement hiding the fix needs an explicit port or a hold.
- A local worker brief says “schedule hourly”. The updated workstream says “milestones only”. There is no overlapping line. Verify a worker sets no timer and a continuing manager proves its wake path. If either fails, keep the old pin and repair the conflicting instruction.
- A team manually improves a benchmark procedure. Other teams can adopt the method without the hardware budget. Extract a pack only if useful. Keep the original until the consumer selects the shared version and its local fixture passes.

## Reproducible cases

Two recorded cases exercise the comparison above. Each names its exact identities and the mechanical command, so a reviewer repeats it with no model call.

### A skipped upgrade whose shared change hides behind a local replacement

`astrid-dev` moved from `0c7b924e` to `40075d19` in one step — 43 commits ([compare](https://github.com/banodoco/astrid-dev/compare/0c7b924e...40075d19)). The declaration kept **template version `1`** and moved only the catalogue digest, `d116a9f5…` → `9a3ef9ef…`, while the Otto pin moved `1e0354c5` → `9af3c763`. The workspace already replaced the shared rule in its own `[guidance.replacements]`: `"otto:workstreams/check-in" = "workspace:astrid-dev:shared/workstreams/check-in"`. The masked rule's own digest moved `fd226dc8…` → `af1390a8…` (verified with `git show <pin>:guidance/workstreams/check-in.md | sha256sum`) because the `resolved:` line reader changed from `^\W{0,4}resolved:\s*(\S+)` to `^\W{0,4}resolved:\s*(.+)$`. The local replacement keeps the workspace rendering the old rule, so the change is invisible until the two effective versions are compared.

- **Local edit location:** `otto.toml` (`[otto] commit`, `[organisation] sha256`, the `[guidance.replacements]` line above) and the local replacement `agent/shared/workstreams/check-in.md`, named as `otto:workstreams/check-in` in generated navigation.
- **Both effective versions, hidden change surfaced:** compare the **digests**, not the version number — equal `version = "1"` with a different `sha256` is a real change, and a masking local file hides it. Run `otto settings` and `otto packs status` on both revisions and diff the effective set.
- **Decision:** port the changed rule into the local replacement or drop the local one deliberately. A same-version digest move is never a no-op.

### A same-version update with an untouched sample file

The wheel ships an inert sample, `model-allocation.example.yaml` ([`templates.py`](../../../otto/templates.py)), into every new workspace's starter tree and hands it to an existing one **once**: `otto setup` and `otto upgrade` supply it only when no copy exists and never rewrite one afterwards ([`workspace_setup.py`](../../../otto/bootstrap/workspace_setup.py)). A workspace with an existing copy keeps it byte for byte.

- **Set aside, do not “reconcile”:** a sample file whose bytes are **identical to the candidate's** is not a local edit; the comparison shows no divergence, so there is nothing to port or hold.
- **Preserve:** a pre-existing or user-edited copy (different bytes) stays local, is never overwritten by the update, and is compared against the candidate as the workspace's own file.
- **Reproduce:** preview the move on a disposable copy (`otto upgrade … --preview`) and confirm the sample is neither re-supplied nor listed as a local change when the bytes match, and is left untouched when they differ.

## Completion

The PR records the starting and proposed identities, the important local decisions, unresolved holds, actual proof and rollback. Every affected instruction has an owner and an edit location. A clean rerun has no unexplained change. The receiving team either accepts the exact revision with evidence of changed practice or stays on the prior version with a named next decision.
