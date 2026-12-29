# Workspace operating practices and the software template

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-workspace-operating-practices; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** workspace-operating-practices

**Goal:** Let a team organise its workspace around its own activities, drill down as far as the work requires and reach the same guidance from any role or assignment. Ship the five-activity software template and adopt it in Otto Dev and Astrid Dev.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Three delivery stages after the contract review. Size the work against the verified movement inventory in WOP-1.

**Waiting on:** [Placement, implementation decisions and review allowance](inputs.md#owner-decisions), the applicable [Packs handoffs](tasks.md#file-custody) and an explicit run start. Astrid controls its own adoption.

## Outcome and scope

Say “just digest this” about a voice note with a bug report and a new idea. Find the evidence on the existing issue and the idea in the team's inbox, or an explicit indication of what could not be filed. No priorities, projects or assignments change. Later, ask to ingest the batch. Compare it with existing commitments, recommend an amendment to the export project and defer the unrelated idea with a reason. The receiving owner can act on that decision within the current grant.

The development template teaches five activities. **Each has a real parent document and a sibling folder.** Its author writes the purpose, branch rules, choices and stopping point. Otto shows the current direct children, their one-line descriptions and responsible roles. Open any child to repeat the pattern. A reader arriving directly at a deep procedure gets the same applicable guidance as someone who walked there.

| Start here | What belongs underneath | Where the result lives |
| --- | --- | --- |
| `digest.md` + `digest/` | Capture, split, find the right record, attach evidence or clarify a destination | The authorised existing issue, inbox or source conversation, with a receipt |
| `ingest.md` + `ingest/` | Group signals, assess gaps, prioritise, triage, amend a plan, propose a project, defer or decline | Source disposition and the governing project inputs, plan or decision |
| `action.md` + `action/` | Execute an accepted task, iterate, integrate or deliver under its actual grant | Existing task events, change and handoff |
| `review.md` + `review/` | Challenge a proposal, verify a candidate, qualify delivery, check actual use | Verdict, evidence and limits alongside the reviewed item |
| `improve.md` + `improve/` | Diagnose recurring friction, test a change to the method, check the next use | Regression case, measured result and decision at the owning source |

Keep a short `agent/start.md` with direction, the current assignment shortcut, these activities, roles and shared help. Keep one home for cross-cutting coordination, host operations and handover. Put the actual development principles where they guide decisions. A role page and a project brief can both lead to an existing procedure without owning copies of it.

The [design](design.md) defines the general primitives, authoring experience, boundaries and examples. The [migration inventory](migration.md) covers active guidance, role procedures, raw material, references and supporting files. Both are part of the project.

## Existing work and decision

Build on [the landed software foundation](../software-development-template/plan.md), [P3](../p3-strata-cli-and-pack-composition/plan.md) and [Interoperable Packs](../interoperable-packs/contract.md#11-templates-are-named-pack-selections-plus-starter-values). Both consumers already select `software` v1. Upgrade them in place. Keep Otto as publisher and consumer of the same base. Retain justified local differences, including Astrid's independent release policy.

Generalise the existing Markdown documents, composition, generated views and skill publication. A different template can have a single idea-to-post branch, unrelated single actions or a role-first structure. No core vocabulary of five activities, compulsory sequence, new workflow language, general scheduler, reporting hierarchy or parallel project ledger. This project covers routing guidance and verified handoffs through existing mechanisms. Voice transcription and new unattended automation are outside scope.

## Sequence and readiness

[Tasks and acceptance tests](tasks.md) separate the contract, implementation, publication candidate and two consumer cutovers. Prepare the inventory and contract without competing for the files being changed by Packs. Confirm the named handoffs before writing to those interfaces. Preserve old package resources **before the first change to digested content**.

After the independent design stop, develop resolution and presentation against the same fixtures, then integrate them together. Ship the software selection through the existing composer. Rehearse on disposable roots before landing compatible support on Otto main. Only then change consumer pins. The two leads can schedule their own adoptions independently. Closing requires both and the compatibility matrix.

## Interfaces and handoff

The publisher supplies a built package, verified prior revisions, template identity and version, effective guidance inventory, placement and alias map, generated output, examples, compatibility evidence and rollback instructions. Each consumer verifies the exact landed revision and its existing settings, overlays, replacements, skills and scripts. The receiving lead records the deployed or loaded revision separately from source integration. [Inputs](inputs.md) distinguish evidence, open choices and launch authority.

## Completion

- A fresh software workspace has all five working file and folder pairs, populated branches and correct shortcuts. All eligible guidance is accounted for. A changed child description updates its immediate index. An applicable rule change reaches deep entry points. Two renders agree.
- A reader can file without planning, ingest without dispatching, resume an existing held assignment, follow a failed review back to the right owner and demonstrate whether a process change helped. No lost permission boundary, swallowed failure or duplicated work.
- A non-software template can use a completely different tree. Legacy workspaces retain their existing behaviour. A pack adds and removes a subtree cleanly. Manual edits, historical versions and necessary compatibility links survive a tested upgrade and rollback.
- Otto Dev and Astrid Dev each supply a reviewed adoption, a before/after inventory and evidence of real use against the selected revision. A held external adoption remains outstanding. The final reviewer checks the actual results and records any residual risk. This plan grants no execution, release or publication permission.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:new-organisation-needs-a-copy | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
