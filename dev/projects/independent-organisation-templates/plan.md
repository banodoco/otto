# Independent organisation templates

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-independent-organisation-templates; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Run a workspace independently](../../releases/workspace-independence.md) (draft) → [Workspace portability](../../releases/workspace-independence/briefs/workspace-portability.md) (draft)
<!-- block:delivery-links:end -->

**Project:** Independent organisation templates

**Goal:** A team can author a workflow from scratch or take independent ownership of a selected template and run it without the original template or its repository.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size after IT-1 compares both paths against the installed package.

**Waiting on:** Proposed after the shared software template and its clean-install proof (SW-10). Outside the [current release order](../../releases/README.md#release-order). The owner decides allocation and start.

**Proposed destination:** [Workspace independence · Workspace portability](../../releases/workspace-independence/briefs/workspace-portability.md) (draft). Use the clean installation to decide whether local authorship or a fork is needed.

## Outcome and scope

Support a local organisation bundle using the same validation, configuration and source reporting as the shipped catalogue. Demonstrate two ways to obtain it. One team starts with a single coordinator and no engineering release procedure. Another deliberately forks a selected workflow to change it beyond the exposed settings.

An existing workspace may keep its own declarations without selecting a bundle. Preserve the simpler [pin and override path](../organisation-templates/plan.md#outcome-and-scope) for teams that want upstream changes. No registry, outside download, cross-workspace coordinator or second release engine. TM-6 retains external distribution.

## Existing work and decision

Reuse the [manifest and resolution model](../organisation-templates/evidence/tm-1.md#5-manifest-contract) and [upgrade preview](../organisation-templates/evidence/tm-1.md#8-pinning-and-upgrade-contract). Confirm how the installed version resolves names before adding anything. A fork has its own identity and authored resources. Its optional origin records history without introducing a runtime parent. A documented transformation is sufficient if it is reproducible and checked. See [planning evidence](inputs.md#planning-evidence).

## Opt-in sync: rebase or fork

A team that owns its workflow has three lawful ways to take upstream updates, and picks per workspace:

| Path | Home | Guarantee |
| --- | --- | --- |
| **Stay connected** | the [pin and override path](../organisation-templates/plan.md#outcome-and-scope) | Pin bumps recompose the layers; no fork and no copied files. |
| **Hard fork** | `IT-4` | The fork detaches: `origin` is recorded purely as history, there is no runtime parent, and upstream never mutates the fork. |
| **Opt-in rebase** | `sync-fork`, proved in `IT-5` | A forked workspace replays `origin@v1 → upstream@v2` onto its `origin@v1 → fork` edits through the same 3-way LLM checklist as [`rebase-pack`](../interoperable-packs/plan.md#staying-connected-forking-or-rebasing), then bumps its `origin` stamp `v1 → v2` in one reviewed PR. |

`sync-fork` reuses the checklist — machine 3-way diff, the `auto-take` / `auto-keep` / true-collision sort, a reviewable LLM checklist and a reviewed apply — rather than adding a second mechanism. It is strictly opt-in: a fork that never runs it stays untouched by upstream, and no stamp advances until the reviewed apply is approved.

## Sequence and readiness

[IT-1](tasks.md) first verifies what the released loader already does. Narrow or drop work already proved. Specify resource ownership and allowed changes before implementing. Local creation and fork examples share one loader. Once its interface is stable they can proceed independently on separate fixtures. Rejoin for migration and recovery proof. No work starts from this outline.

## Interfaces and handoff

Consume the verified engine, common manifest and software-template versions from the T1 and SW-10 receipts. Produce a validated local entry, an explanation of the effective sources and a tested migration procedure. A local switch inventories dependencies, preserves workspace records and either retains active assignments under their accepted terms or stops before writing. Copy no live grants, credentials, worker state or generated output into a distributable example.

## Completion

A fresh actor can run both examples on the compatible engine without the donor template. Changing the upstream software default affects only a workspace that deliberately upgrades its inherited selection. An unresolved reference prevents a switch. Restoration recovers the prior selection and preserves work recorded since migration. Demonstrate an uninterrupted held task and an unchanged consumed review round. A fork that chooses to sync replays upstream onto its own edits through the 3-way checklist and advances its `origin` stamp only on an approved apply, while a fork that does not stays exactly as authored. No external publication is required.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:new-organisation-needs-a-copy | primary |
| bridges-gap | gap:pin-bump-misses-copies | supporting |
