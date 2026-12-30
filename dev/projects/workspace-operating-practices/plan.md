# Workspace operating practices and the software template

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-workspace-operating-practices; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Workspace practices](../../releases/organisations/briefs/workspace-practices.md) (queued)
<!-- block:delivery-links:end -->

**Project:** workspace-operating-practices

**Goal:** Let a team put its operating guide in a folder it chooses, organise it around its own activities, drill down as far as the work requires and reach the same guidance from any role or assignment. Publish the authoring rubric and migration procedure in Otto. Adopt the guide and project navigation in every existing workspace, using the five-activity software template for Otto Dev and Astrid Dev. Make project structures shareable and check that readers can still reach them after changes.

**Status:** queued

**Owner:** `workspace-practices-dispatcher` under `workspace-practices-orchestrator`. Both roles are designated for a future run. No session holds an assignment.

**Estimate:** Develop and rehearse the shared reader and author guidance, then run independent receiver migrations. Size each against the WOP-1 survey.

**Waiting on:** Confirmation of the [review policy and holders](inputs.md#owner-decisions) and the [lane readiness checks](../../releases/organisations/briefs/workspace-practices.md#run-start-and-limits). The [owner decision](https://github.com/banodoco/otto/issues/174#issuecomment-8208927328) directs Otto Lead to queue and deploy the lane on [#1237](https://github.com/banodoco/otto/issues/1237). Each receiver controls its own cutover.

## Outcome and scope

**Explore this project** · [Decisions and evidence](inputs.md) · [Task sequence](tasks.md) · [Frozen contract](contract.md) · [Guide design](design.md) · [Project templates](project-templates.md) · [Tools and HTML](tools.md) · [Checks and warnings](checks.md) · [Migration](migration.md)

**End state for authors.** Start with a notebook. Add an introduction when it helps readers. Give an idea a type when it needs to be found again. Turn a repeated action into a workstream with children. Require a particular layout only where there is a real dependency. These choices can coexist in one folder and change independently. [An open collection](documents.md#open-collections) can guarantee a minimum structure without taking ownership of the rest of the folder.

**One way to enforce a promise.** A workspace author [declares a requirement once](checks.md#declare-the-requirement-once). Inspect a folder to see what it requires, where each rule came from and when it runs. Creation, explanations, ordinary checks, CI, upgrades and removal all use the same selected rules. Ship a complete software example and let another author build a study or publishing workflow without changing core or adding workflow code. [Consolidate the checks already in use](migration.md#consolidate-existing-checks) as part of each adoption.

**Direction and work.** A [vision section](design.md#vision-goals-and-gaps) can open a plain page or a generated view of goals, evidence and related projects. Reuse declared records for anything that needs an independent identity. Preserve [Astrid's existing public consumer](checks.md#direction-and-published-views) and support workspaces with no vision at all.

**One way to navigate.** Start leads to a section or to an existing project directory. A project’s [plan anchors the record](project-templates.md#the-record-and-the-first-page). Someone returning to the work can open its chosen brief or current experiment first. Find the decisions, tasks, extra records and current method there. The same procedure is reachable from a role or activity. Share a blank project structure, guidance and optional tool [in one pack](project-templates.md#one-pack-in-two-workspaces). Leave the actual work, authorisation and evidence with its owner.

**Catch regressions early.** Keep broken internal routes, invalid structures and stale enabled outputs in the ordinary check. Offer separate, non-blocking advice on discoverability locally and on PRs. Use the [trigger rules](checks.md#trigger-rules) and report a changed destination even when the broken caller was untouched.

**Start with the guidance.** Use [Organising your workspace](organising-your-workspace.md) to design the starter and classify existing material. Use [Migrate a workspace guide](migrate-guide.md) for every adoption. Ship both through Otto's pinned guidance and use the same examples to test the result.

**Start is a map of [workspace sections](design.md#workspace-sections).** Vision can open an existing direction record, Philosophy a collection of ideas and Digest a parent workstream. Each gets one line. Define their order and destinations once in `guidance.sections`. The [Start block](documents.md#generated-start-block) reuses the resolved descriptions. Keep the opening and return route human-written. A published Start skill opens that same map.

Say “just digest this” about a voice note with a bug report and a new idea. Find the evidence on the existing issue and the idea in the team's inbox, or an explicit indication of what could not be filed. No priorities, projects or assignments change. Later, ask to ingest the batch. Compare it with existing commitments, recommend an amendment to the export project and defer the unrelated idea with a reason. The receiving owner can act on that decision within the current grant.

A new reader follows the workspace README to Start. A returning reader can go straight to an assignment. The author chooses the guide folder once with `[paths].agent`. Keep the existing `agent/` by default, or use `agents/` or `docs/playbook/`. All examples below are relative to that folder. Existing project, release and direction records keep their own homes.

**Let the folder name suit the work.** A procedure-only guide can be called `workstreams/`. A mixed guide might use `docs/`. Under the [proposed document contract](documents.md), authors put `otto_type` and a description at the top of a participating page. Existing notes can keep ordinary metadata such as `type` or `owner`. Folders organise it, `skill: true` publishes it separately, and the author chooses whether to show a child list. An agent can [find every workstream](documents.md#finding-documents) across the whole guide, even beside philosophy, principles and roles.

**Let each workspace name its own types.** A personal workspace can call an essay `philosophy`. Software can supply `principle`. A pack can contribute `runbook`. Each [name maps directly to one existing kind](documents.md#defining-your-own-types), so a runbook remains discoverable as a workstream. Names organise guidance. Projects, issues and other records keep their own contracts.

The development template teaches five activities. **Each has a real parent document and a sibling folder.** Its author writes the purpose, branch rules, choices and stopping point. The starter shows direct children, one-line descriptions and a responsible role where useful. Keep technical details in inspection. Open any child to repeat the pattern. A reader arriving directly at a deep procedure gets the same applicable guidance as someone who walked there.

| Start here | What belongs underneath | Where the result lives |
| --- | --- | --- |
| `digest.md` + `digest/` | Capture, split, find the right record, attach evidence or clarify a destination | The authorised existing issue, inbox or source conversation, with a receipt |
| `ingest.md` + `ingest/` | Group signals, assess gaps, prioritise, triage, amend a plan, propose a project, defer or decline | Source disposition and the governing project inputs, plan or decision |
| `action.md` + `action/` | Execute an accepted task, iterate, integrate or deliver under its actual grant | Existing task events, change and handoff |
| `review.md` + `review/` | Challenge a proposal, verify a candidate, qualify delivery, check actual use | Verdict, evidence and limits alongside the reviewed item |
| `improve.md` + `improve/` | Diagnose recurring friction, test a change to the method, check the next use | Regression case, measured result and decision at the owning source |

Keep `start.md` short. Use [the same presentation](design.md#one-index-different-responsibilities) for Start, Vision, Strategy, Roles, Shared, ordinary references and activities. Each can introduce its immediate destinations. Ship `roles.md` for orientation in software. Apply [one rule at every depth](documents.md#the-same-rule-at-every-depth). Teach the sibling page first. A folder works with or without an introduction, including when a pack contributes to it. Generated summaries are optional. Only a procedure needs procedural sections. Keep cross-cutting coordination, host operations and handover under `shared.md` and `shared/`. Put the actual development principles where they guide decisions. A role page and a project brief can both lead to an existing procedure without owning copies of it.

The [design](design.md) defines the general primitives, authoring experience, boundaries and examples. The [migration inventory](migration.md) covers active guidance, role procedures, raw material, references and supporting files. Both are part of the project.

## Existing work and decision

Build on [the landed software foundation](../software-development-template/plan.md), [P3](../p3-strata-cli-and-pack-composition/plan.md) and [Interoperable Packs](../interoperable-packs/contract.md#11-templates-are-named-pack-selections-plus-starter-values). Both development workspaces already select `software` v1. Upgrade them in place. Keep Otto as publisher and consumer of the same base. Retain justified local differences, including Astrid's independent release policy.

Generalise the existing Markdown documents, composition, generated views and skill publication. A different template can have a single idea-to-post branch, unrelated single actions or a role-first structure. No core vocabulary of five activities, compulsory sequence, new workflow language, general scheduler, reporting hierarchy or parallel project ledger. This project covers routing guidance and verified handoffs through existing mechanisms. Voice transcription and new unattended automation are outside scope.

## Sequence and readiness

WOP-1 inventories current enforcement before the design stop. In parallel after that stop, WOP-PT1 binds [declared shapes](../declared-workspace-shapes/plan.md#requirements-inside-a-template) and WOP-V1 verifies [pack check evidence](../interoperable-packs/plan.md#checks-supplied-by-a-pack). WOP-2b integrates those with guidance. Then WOP-PT2 owns creation, WOP-V2 owns selection changes and WOP-2d owns CI. Join all three before WOP-3 ships the software example. [Selective routing](../change-aware-validation/plan.md#portable-check-inputs) can wait. After this lane starts, these checks require no other lane to restart and no new project.

The [project template plan](project-templates.md) has its own acceptance cards in this queue. Build the template inventory beside guide discovery. Integrate project navigation and the local and CI checks against the shared reader before the publisher rehearsal. Reuse change-aware validation without waiting for a routing switch. One cutover per receiver covers both guides and project records. Recheck the combined scope at launch.

[Tasks and acceptance tests](tasks.md) separate the contract, implementation, publication candidate and [all receiving workspaces](migration.md#workspace-adoption-roster). Once launched, start WOP-1 alongside Packs. Use the dedicated [Workspace practices lane](../../releases/organisations/briefs/workspace-practices.md#projects-and-order) for delivery and [Packs](https://github.com/banodoco/otto/issues/863) for shared interfaces. Prepare the inventory, layout fixtures and contract without competing for files. Neither a full Packs close nor SW-11 is a prerequisite. Confirm the named handoffs before writing to those interfaces. Preserve old package resources **before the first change to digested content**.

After the independent design stop, develop resolution and presentation against the same fixtures, then integrate them together. Ship the software selection through the existing composer. Rehearse on disposable roots before landing compatible support on Otto main. Only then change consumer pins. Prepare all inventories in parallel. Use the two development rehearsals as the software examples. Each receiver can then land independently on a compatible revision. A held receiver leaves its own work open and blocks project closure. It need not delay any other adoption.

## Interfaces and handoff

The publisher supplies a built package, verified prior revisions, template identity and version, effective guidance inventory, placement and alias map, generated output, examples, compatibility evidence and rollback instructions. Each consumer verifies the exact landed revision and its existing settings, overlays, replacements, skills and scripts. The receiving lead records the deployed or loaded revision separately from source integration. [Inputs](inputs.md) distinguish evidence, open choices and launch authority.

## Completion

- A new author builds the [software and alternative examples](checks.md#a-strong-first-template) from the installed guidance. Verify equal structural verdicts through local and CI entry points for the same inputs. Prove trusted required results, independent pins and dependency-safe removal.
- Account for every old validator and invocation on every receiver. Demonstrate parity or an approved difference, remove superseded code, retain host protections and prove recovery with actual receiving evidence. Verify [continued enforcement after adoption](checks.md#prove-the-installed-checks-run) and [scheduled upgrade safety](migration.md#rehearse-scheduled-upgrades).

- Discover, inspect, preview, create and check Standard, Loop, Marketing and Release Train and a pack-supplied study. Every required companion is reachable. The effective method and its reverse uses agree. A starter wording change leaves existing valid records usable. Test an edited local base, a shared base, [independent upgrades](project-templates.md#safe-template-changes) and a single pack that can also start a whole workspace. Verify [tool operation and refusal](tools.md#acceptance-and-migration) on both project and project-free hosts.
- Pass the [regression cases](checks.md#regression-cases) locally and in CI. An unchanged caller can break a build. Editorial suggestions never do. Record the comparison baseline and any limitations.
- Reconcile [all project records and templates](migration.md#project-and-template-migration) on each receiver, including historical records, deliberate exceptions and roots without projects. Replay the [existing project shapes](migration.md#project-shapes-to-replay), keep supporting material flexible and distinguish a companion README from a separate record. A fresh template alone cannot prove adoption.

- A fresh reader uses the published rubric to classify a new page and the installed migration workstream to preview, adopt and reverse an existing guide. Start shows the chosen sections in order, including a real existing view. Editing a source description refreshes the right entries without changing authored prose. Check [naming and collision cases](documents.md#start-and-skill-names).
- A workspace, a selected template and an optional pack can each supply their own [types](documents.md#defining-your-own-types) without changing Core. Family and exact searches agree with role, skill and workstream readers. Unknown or conflicting mappings cannot silently change behaviour. A pack update or removal preserves local pages and their meaning.
- The [mixed folder](documents.md#one-folder-can-contain-several-types) returns identical types and skill choices under three different names. Queries find the active, effective documents in scope. Deep mixed branches preserve direct-child navigation, logical names and applicable rules across naming conventions. The [personal workspace cases](documents.md#acceptance-examples) retain their authored order, direct role links and unpublished children.
- A fresh reader reaches the guide from the workspace README in default, renamed and nested layouts. [Relocation](migration.md#move-the-guide-safely) preserves effective guidance and coverage. Grouping the activities below an overview changes navigation only. No duplicate Start, role index or direction record.
- A fresh software workspace has all five working file and folder pairs, populated branches and correct shortcuts. All eligible guidance is accounted for. A changed child description updates its immediate index where enabled. Removing an optional list preserves discovery and rules. An applicable rule change reaches deep entry points. Two renders agree.
- A reader can file without planning, ingest without dispatching, resume an existing held assignment, follow a failed review back to the right owner and demonstrate whether a process change helped. No lost permission boundary, swallowed failure or duplicated work.
- A non-software template can use a completely different tree. Legacy workspaces retain their existing behaviour. A [single optional pack](design.md#prove-a-pack-can-span-the-guide) contributes across branches, upgrades with local edits and leaves cleanly. Manual edits, historical versions and necessary compatibility links survive a tested upgrade and rollback.
- Each [receiving workspace](migration.md#workspace-adoption-roster) supplies a reviewed, landed adoption, a before/after inventory and evidence of real use against its loaded revision. This includes Second Renaissance Man, Astrid Marketing and both hubs. Compatibility checks alone cannot close adoption. A held external adoption remains outstanding. The final reviewer checks the actual results and records any residual risk. This plan grants no execution, release or publication permission.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:new-organisation-needs-a-copy | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
