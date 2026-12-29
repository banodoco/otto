# Workspace operating practices and the software template

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-workspace-operating-practices; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Templates](../../releases/organisations/briefs/templates.md) (active)
<!-- block:delivery-links:end -->

**Project:** workspace-operating-practices

**Goal:** Let a team put its operating guide in a folder it chooses, organise it around its own activities, drill down as far as the work requires and reach the same guidance from any role or assignment. Ship the five-activity software template and adopt it in Otto Dev and Astrid Dev.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Three delivery stages after the contract review. Size the work against the verified movement inventory in WOP-1.

**Waiting on:** [A holder and review allowance](inputs.md#owner-decisions), the applicable [Packs handoffs](tasks.md#file-custody) and an explicit run start. Astrid controls its own adoption.

## Outcome and scope

Say “just digest this” about a voice note with a bug report and a new idea. Find the evidence on the existing issue and the idea in the team's inbox, or an explicit indication of what could not be filed. No priorities, projects or assignments change. Later, ask to ingest the batch. Compare it with existing commitments, recommend an amendment to the export project and defer the unrelated idea with a reason. The receiving owner can act on that decision within the current grant.

A new reader follows the workspace README to Start. A returning reader can go straight to an assignment. The author chooses the guide folder once with `[paths].agent`. Keep the existing `agent/` by default, or use `agents/` or `docs/playbook/`. All examples below are relative to that folder. Existing project, release and direction records keep their own homes.

The development template teaches five activities. **Each has a real parent document and a sibling folder.** Its author writes the purpose, branch rules, choices and stopping point. Otto shows the current direct children, their one-line descriptions and responsible roles. Open any child to repeat the pattern. A reader arriving directly at a deep procedure gets the same applicable guidance as someone who walked there.

| Start here | What belongs underneath | Where the result lives |
| --- | --- | --- |
| `digest.md` + `digest/` | Capture, split, find the right record, attach evidence or clarify a destination | The authorised existing issue, inbox or source conversation, with a receipt |
| `ingest.md` + `ingest/` | Group signals, assess gaps, prioritise, triage, amend a plan, propose a project, defer or decline | Source disposition and the governing project inputs, plan or decision |
| `action.md` + `action/` | Execute an accepted task, iterate, integrate or deliver under its actual grant | Existing task events, change and handoff |
| `review.md` + `review/` | Challenge a proposal, verify a candidate, qualify delivery, check actual use | Verdict, evidence and limits alongside the reviewed item |
| `improve.md` + `improve/` | Diagnose recurring friction, test a change to the method, check the next use | Regression case, measured result and decision at the owning source |

Keep `start.md` short. Use [the same presentation](design.md#one-index-different-responsibilities) for Start, Vision, Strategy, Roles, Shared, ordinary references and activities. Each can introduce its immediate destinations. Only a procedure needs procedural sections. Keep cross-cutting coordination, host operations and handover under `shared.md` and `shared/`. Put the actual development principles where they guide decisions. A role page and a project brief can both lead to an existing procedure without owning copies of it.

The [design](design.md) defines the general primitives, authoring experience, boundaries and examples. The [migration inventory](migration.md) covers active guidance, role procedures, raw material, references and supporting files. Both are part of the project.

## Existing work and decision

Build on [the landed software foundation](../software-development-template/plan.md), [P3](../p3-strata-cli-and-pack-composition/plan.md) and [Interoperable Packs](../interoperable-packs/contract.md#11-templates-are-named-pack-selections-plus-starter-values). Both consumers already select `software` v1. Upgrade them in place. Keep Otto as publisher and consumer of the same base. Retain justified local differences, including Astrid's independent release policy.

Generalise the existing Markdown documents, composition, generated views and skill publication. A different template can have a single idea-to-post branch, unrelated single actions or a role-first structure. No core vocabulary of five activities, compulsory sequence, new workflow language, general scheduler, reporting hierarchy or parallel project ledger. This project covers routing guidance and verified handoffs through existing mechanisms. Voice transcription and new unattended automation are outside scope.

## Sequence and readiness

[Tasks and acceptance tests](tasks.md) separate the contract, implementation, publication candidate and two consumer cutovers. Once launched, start WOP-1 alongside Packs. Use the existing [Templates lane](../../releases/organisations/briefs/templates.md#projects-and-order) for delivery and [Packs](https://github.com/banodoco/otto/issues/863) for shared interfaces. Prepare the inventory, layout fixtures and contract without competing for files. Neither a full Packs close nor SW-11 is a prerequisite. Confirm the named handoffs before writing to those interfaces. Preserve old package resources **before the first change to digested content**.

After the independent design stop, develop resolution and presentation against the same fixtures, then integrate them together. Ship the software selection through the existing composer. Rehearse on disposable roots before landing compatible support on Otto main. Only then change consumer pins. The two leads can schedule their own adoptions independently. Closing requires both and the compatibility matrix.

## Interfaces and handoff

The publisher supplies a built package, verified prior revisions, template identity and version, effective guidance inventory, placement and alias map, generated output, examples, compatibility evidence and rollback instructions. Each consumer verifies the exact landed revision and its existing settings, overlays, replacements, skills and scripts. The receiving lead records the deployed or loaded revision separately from source integration. [Inputs](inputs.md) distinguish evidence, open choices and launch authority.

## Completion

- A fresh reader reaches the guide from the workspace README in default, renamed and nested layouts. [Relocation](migration.md#move-the-guide-safely) preserves effective guidance and coverage. Grouping the activities below an overview changes navigation only. No duplicate Start, role index or direction record.
- A fresh software workspace has all five working file and folder pairs, populated branches and correct shortcuts. All eligible guidance is accounted for. A changed child description updates its immediate index. An applicable rule change reaches deep entry points. Two renders agree.
- A reader can file without planning, ingest without dispatching, resume an existing held assignment, follow a failed review back to the right owner and demonstrate whether a process change helped. No lost permission boundary, swallowed failure or duplicated work.
- A non-software template can use a completely different tree. Legacy workspaces retain their existing behaviour. A [single optional pack](design.md#prove-a-pack-can-span-the-guide) contributes across branches, upgrades with local edits and leaves cleanly. Manual edits, historical versions and necessary compatibility links survive a tested upgrade and rollback.
- Otto Dev and Astrid Dev each supply a reviewed adoption, a before/after inventory and evidence of real use against the selected revision. A held external adoption remains outstanding. The final reviewer checks the actual results and records any residual risk. This plan grants no execution, release or publication permission.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:new-organisation-needs-a-copy | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
