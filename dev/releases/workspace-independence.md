# Run a workspace independently

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-workspace-independence; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [Workspace portability](workspace-independence/briefs/workspace-portability.md)
<!-- block:delivery-links:end -->

**Release:** workspace-independence

**Status:** draft

**State:** Proposed on 20 December 2026. Scope and opening await the owner.

**Owner:** not assigned

**Release lead:** not assigned

**Board:** not opened

## Intent

A team should be able to prove that a new machine can do its assigned work and that its chosen workflow survives without the original author's repository. Pair the two rehearsals so a missing executable cannot masquerade as a broken template.

## Proposed lane

[Workspace portability](workspace-independence/briefs/workspace-portability.md) pairs [Workspace environments](../projects/workspace-environments/plan.md) and [Independent organisation templates](../projects/independent-organisation-templates/plan.md). The same clean machine and second workspace can supply evidence for both. The projects keep distinct decisions and exit criteria.

## Timeline

1. **At the next Templates planning pass**, the owner can authorize WE-1 to compare the existing host, assignment, skill and template checks. Gather evidence during the clean-install rehearsal. If the current package covers the cases, record the proof and end the environment work there. A new environment manager is not assumed.
2. **After [T1](organisations.md#package-milestones) and [SW-10](../projects/software-development-template/tasks.md)**, use the shared template's clean installation plus [TM-4 and TM-5](../projects/organisation-templates/tasks.md) evidence to decide IT-1. Confirm a gap that ordinary selection, a setting, a replacement or a [pack](extensions.md) cannot reasonably fill. There is no dependency on publishing all packs or on Astrid completing its migration.
3. **Build only the missing pieces.** After IT-2, a locally authored workflow and an independent fork can be tried side by side. If WE-1 found a gap, test the affected preparation paths against those same machines. Keep the ordinary inherited workflow as the comparison case.
4. **Before proposing a switch**, remove the donor checkout, repeat the handoff after an engine update and rehearse rollback. If a machine cannot be reproduced, distinguish a missing environment capability from an invalid local template and return the evidence to its owner.

## Cut line and qualification

Require the [IT-5 comparison](../projects/independent-organisation-templates/tasks.md) and either a documented WE-1 stop or the [WE-5 handoff](../projects/workspace-environments/tasks.md). Keep external template distribution, cross-workspace management and guided organisation design [deferred](README.md#beyond-the-current-releases). No new host installation, publication or consumer adoption is authorized.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:workspace-portability | delivery |
