# Workspace environments

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-workspace-environments; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Run a workspace independently](../../releases/workspace-independence.md) (draft) → [Workspace portability](../../releases/workspace-independence/briefs/workspace-portability.md) (draft)
<!-- block:delivery-links:end -->

**Project:** Workspace environments

**Goal:** A fresh or returning agent can verify and, when authorised, prepare the environment for a specific assignment without inheriting another workspace's tools or changing anyone's work.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size the remaining work after WE-1. Stop there if the existing package and guidance suffice.

**Waiting on:** Owner allocation and scope decision. Proposed follow-up to the [Templates lane](../../releases/organisations/briefs/templates.md), outside current releases. No implementation or live switch is authorised.

**Proposed destination:** [Workspace independence · Workspace portability](../../releases/workspace-independence/briefs/workspace-portability.md) (draft). WE-1 can gather evidence during SW-10 if approved. Close the investigation there if the existing checks suffice.

## Outcome and scope

Answer one question before work starts. Can this machine do the requested work from the intended sources now?

A coordinator may need only records and skills. A developer may need several editable repositories at exact revisions. A publishing team may need document tools and no source checkout beyond its workspace. Use the same preparation procedure in all three cases. Start with the requested work. A role title alone never selects a checkout, spends money or appoints a holder.

## Existing work and decision

[Repository setup](../../../guidance/workstreams/workspace-setup.md) prepares workspace files. [Host adapters](../../../otto/hosts/base.py) describe what a session supports. [Dispatch](../task-dispatch-and-flow/plan.md) checks tasks and holders. A healthy session with a valid task can still have no executable, the wrong editable import or skills linked to another checkout.

Start with a comparison against these mechanisms and [Otto's skill installer](../../../otto/skills/installer.py). Extend the smallest existing interface that fails the comparison. The [evidence and alternatives](inputs.md) include a two-workspace collision. A common configuration language, a new CLI and a service are all premature.

## Sequence and readiness

1. **Look for existing proof.** Compare packaged behaviour with the [template](../organisation-templates/tasks.md) and [software](../software-development-template/tasks.md) rehearsals. Record each missing observation. If a rehearsal is pending, keep its result unknown.
2. **Prove only the gaps.** On disposable machines test two independent workspaces, including a non-software fixture. Separate a missing capability from an operation that needs permission. Check that running preparation twice preserves the first result and pending work.
3. **Propose adoption.** Rehearse on Otto dev first. Offer a qualified, immutable package to consumers. Each owner decides whether and when to change the live pin.

[Tasks](tasks.md) are an outline. No D1, D2, T1, SW-9 or SW-10 milestone depends on this project. A host timeout, temporary checkout or unverified package cannot count as a successful rehearsal.

## Interfaces and handoff

| Who supplies it | What crosses the boundary |
| --- | --- |
| Host | Reachable shell, supported operations and skill destinations. The host handles failures before a shell is available. |
| Workspace | Pinned Otto identity, required tools and named checks, approved setup entrypoint, and local rules for interpreting the assignment. |
| Assignment | Exact source identities and required capabilities for this task. Existing records remain authoritative for scope and permission. |
| Otto | If WE-1 justifies it, shared inspection, a preview of safe changes, ownership checks and a record of what succeeded, failed or remains unknown. |

Record the observed machine, workspace and revision, selected sources, capabilities, stage, attempt and outcome without credentials. Recheck after a restart or change of checkout. Separate skill files, live discovery and product proof. Let existing host or dispatch consumers read this evidence without changing their decisions or creating a second assignment system.

## Completion

A fresh actor can prepare the intended environment and a returning actor can verify it without losing edits. A moved pin, foreign link or ambiguous assignment leaves the prior environment usable. Interrupted setup retains its original evidence through recovery. No case needs Astrid's release vocabulary. Publish the exact comparison and remaining local responsibilities for [Astrid adoption](../astrid-dev-adoption/plan.md#environment-handoff). A successful setup grants no role, launch, publication or release authority.
