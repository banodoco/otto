# Inputs — Workspace operating practices

[Plan](plan.md) · [Design](design.md) · [Migration](migration.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 29 December 2026 the owner requested an end-to-end revision of the existing project. Generalise how workspaces organise activities, roles and nested workstreams. Give the development template real `digest.md`, `ingest.md`, `action.md`, `review.md` and `improve.md` anchors with same-named folders. Digest files material in the right place. Ingest processes it into decisions and work. A user can ask for either independently. Permit any finite depth, summarise immediate children, keep hand-written principles and provide role and assignment access to the same definitions. Include both Otto Dev and Astrid Dev as receiving workspaces. This instruction sets design direction and requests planning. It does not start implementation.

**Layout refinement.** The owner asked for the same authoring pattern across Start, direction, roles, activities, shared material and references, with a guide that can live below any suitable named folder. Reuse the existing `[paths].agent` setting. Retain the current folder in both receivers by default and prove [safe moves](migration.md#move-the-guide-safely) separately. The [two-workspace experiment](evidence/layout-probe.md) found unchanged document identities but broken callers. The [multi-branch pack trial](design.md#prove-a-pack-can-span-the-guide) covers composition, manual edits and removal. The [independent follow-up](evidence/sense-check-2026-12-29-astra-max.md#configurable-guide-follow-up) accepted the updated creation path, file handoffs and recovery plan at `f903743a`.

**Document model refinement.** The owner wants folder names to be a workspace choice, including a single subject containing principles, philosophy, roles and workstreams. Use the [authoring contract](documents.md) and [agent queries](documents.md#finding-documents). Make collection introductions and generated child summaries optional. Keep the software starter opinionated. Preserve legacy recognition until a source is deliberately migrated. The private personal workspace informs [three acceptance cases](documents.md#acceptance-examples). Use synthetic equivalents in shared tests.

**Authoring decision after [the typed guide proposal](https://github.com/banodoco/otto/pull/1213).** The owner wants descriptive opt-in metadata, a vocabulary that teams can extend and pack placement without compulsory introduction pages. The [updated contract](documents.md#defining-your-own-types) uses flat `otto_type` so mixed notes can keep ordinary keys and the existing [front matter parser](../../../otto/markdown.py) can read one line. The new reader still needs to accept and validate that key. Map names to three existing kinds. Requiring a new parser for each name would make references unnecessarily costly to share.

**Simplicity review.** The independent Astra Max read identified accidental participation, bare-folder placement, competing introduction names and heavy summaries. Retain the single flat key instead of nested metadata. Teach the sibling page first, keep the other spellings for compatibility, bind contributions to folders independently of introductions and show short descriptions by default. WOP-1 and WOP-RS1 check those choices and the added vocabulary examples. At the next authorised start the Templates holder should reconcile this amendment against current Packs interfaces and both inventories. Task IDs, launch decisions, grants and handoffs are unchanged.

**Draft readback.** The same planning reviewer caught the order of validation, an untracked empty folder and a missing heading. Resolve names before checking page bodies. A tracked host placement supplies the logical folder on a clean checkout. The [reference rules](design.md#references) have a stable heading. These advisory reads leave both proposed implementation reviews available.

**Current reader evidence.** On both [recorded pins](#source-identities), the same complete five-section body read as a workstream under `workstreams/decide.md` and as a reference under `review/decide.md`. Both parsers rejected an explicit `type` key. Toggling `skill` changed publication independently for roles, workstreams and references. The installed all-workstreams JSON results matched the recorded active, effective sets by qualified ID, 105 for Otto and 103 for Astrid. Only 40 in each set were standalone skills. These observations establish a baseline. The new metadata and filter flags are proposed changes.

**Prior art:** [Software development template](../software-development-template/plan.md) already delivered the common base. Both declarations select `software` v1. [P3](../p3-strata-cli-and-pack-composition/plan.md) converted template delivery to existing packs. [Interoperable Packs](../interoperable-packs/tasks.md) owns selection, versioning, upgrade, removal and consumer replay. Its follow-on tasks were [dispatched](https://github.com/banodoco/otto/issues/863#issuecomment-8190953234). Confirm actual landings at handoff. The current [document reader](../../../otto/skills/documents.py) already models role, workstream, reference, parent, extension, audience and skill publication. The [renderer](../../../otto/packs/guidance/workstreams.py) builds role lists, child links and overlays. Existing [Desloppify guidance](../../.otto/packs/desloppify/workstreams/desloppify-triage.md) names a parent and an audience across origins.

**Approach:** A single page or plain directory can grow into a tree with optional introductions. Use one selected inventory and one direct-child index. Preserve owner, audience, provenance, scope and identity separately from path. Keep relevant role projections and direct leaf entry. Put the vocabulary in software. A compact index alone cannot propagate a rule to the right descendants. A mandatory sequence, an additional physical software pack or a new type system for each activity would constrain other templates and duplicate existing interfaces.

**Challenge:** The [27 December planning review](evidence/sense-check-2026-12-27.md) and [28 December practical review](evidence/sense-check-2026-12-28-astra.md) returned HOLD on earlier proposals. Retain them verbatim. See [the historical dispositions](https://github.com/banodoco/otto/blob/9c97555dc8e8a56825eda13ee9b0543ef483d746/dev/projects/workspace-operating-practices/inputs.md#planning-evidence) and the carry-forward below. The 29 December Astra Max planning pass flagged selection isolation, changed holds, overlapping names, role nesting, wheel coverage and task custody. The [independent recheck](evidence/sense-check-2026-12-29-astra-max.md) accepted the revised plan at `b3d1be17`. This planning pass consumes no implementation review.

**Proof and limits:** The [measured migration baseline](migration.md#measured-baseline) and [inventory](evidence/inventory.csv) distinguish what currently exists from proposed placements. A disposable reader probe on an Otto 0.8.0 wheel built at `7f55efbd` resolved two levels and refused a third with “only one level is allowed”. A same-named pair outside the recognised procedure shapes was classified as references. Explicit `owner` was refused. A separate offline design example traversed 128 levels, rendered only direct children and reached a fifth-level leaf from its role with identical rules. These observations motivate acceptance tests. The example is not product code, upgrade evidence or a production rollout.

**Review rounds:** Proposed — one independent WOP-RS1 design round after WOP-1 and one WOP-R closing round on the actual results, route `review`, `counters = false`. Include an advisory, uncounted T read on the entry page, anchors and role views. [#1016](https://github.com/banodoco/otto/pull/1016) landed the planning exemption only. Land the records, then register the owner-approved allowance on the trusted base before launch. The records change leaves [review policy](../../../scripts/review-stops.toml) untouched.

**Run start:** Pending — queued for [Templates](../../releases/organisations/briefs/templates.md#projects-and-order), with no accepted holder or dispatch. Confirm accountable holder, accepted scope, budget, approvals, paths and source revisions before starting. Neither a records merge nor a review grants publication or external write authority.

**Phase:** planning

## Decisions inherited from Packs

- **WOP-D2 · Version.** The [template contract](../interoperable-packs/contract.md#11-templates-are-named-pack-selections-plus-starter-values) requires a new version for breaking defaults and ownership changes. Plan `software@2` with exact v1 replay and explicit adoption. Confirm the next available version at handoff if another revision lands first.
- **WOP-D6 · Publisher.** The same contract establishes a named software selection over existing first-party packs. Retain delivery and guidance. Other templates choose their own structure. Reopen this decision only for a specific incompatible requirement.

## Owner decisions

The five development activities, deep nesting, optional direct summaries enabled in software, actual physical homes and both target consumers are settled direction. The project proposes a Templates slot. Confirm the holder, review policy and explicit start before execution. The two receiving decisions apply separately to their adoption cards. D2 and D6 follow the existing contract.

- [ ] WOP-D1 — Confirm a named Templates holder and the run start with Otto Lead. Begin WOP-1 alongside Packs as soon as authorised. Check open assignments and the [interface handoffs](tasks.md#file-custody) before each dependent task. The earlier lane authorisation does not start this project.
- [ ] WOP-D3 — Register the proposed design and closing allowances after the records land, or select a different stop budget. Recommend one round each and the advisory T read.
- [ ] WOP-D4 — Astrid's owner chooses its receiving lead, compatible revision and cutover window. Recommend one rehearsed, coherent adoption on its own schedule. Split into compatible steps if the receiver requires it. This is separate from optional Packs adoption PK-16.
- [ ] WOP-D5 — Otto's owner chooses the matching consumer pin window once support is reachable on main. Recommend adoption in the next reviewed compatible update, or stay pinned until a coordinated window. A source-only rehearsal cannot substitute for adoption.

## Source identities

- Otto main [12e11267](https://github.com/banodoco/otto/commit/12e11267ebca8d1cc0b731fdde57e5d11c42889a) is this revision's planning base. [Otto Dev](../../otto.toml) uses `fb38a210786d5c8293cb13bed00c1dfb4333950e`, `software` v1 digest `9a3ef9ef69ff61194eccbbf429bf1bfdc0967df08bea791285601b7420851b8b`. Target the compatible product change to Otto main, then a separate consumer change.
- Astrid Dev [7ab24193](https://github.com/banodoco/astrid-dev/blob/7ab24193e600a06e14460b01dc32693849e4e706/otto.toml) uses `05ebd45eb2e822d5b8368d4fb05974a5aa821e56`, `software` v1 digest `8bff9df239352986afcc711bad9b8b1ac35b7503dd74168283e0d4c2b2b0e1ea`. Check the exact digest from the declaration before replay. Its receiver targets Astrid Dev main separately.
- [Original records](https://github.com/banodoco/otto/pull/1017) at `9c97555d` and their earlier base are historical evidence. Refresh both publishers and consumers before WOP-1, at cutover and for closing. Preserve concurrent changes, verified previous resources and all active limits. Keep independent release and task state.

## References

### Earlier findings carried forward

| Earlier issue | Required disposition in this plan |
| --- | --- |
| Versioning, stale constants and unsafe starter replacement | WOP-1 captures exact pre-edit resources and refusals. WOP-3 and WOP-3a prove installed upgrades and explicit starter adoption including the real Hub witness. |
| Discovery, role masking, identity and nested rendering | WOP-2 and WOP-2a use one selected inventory and preserve references, parent inference, role companions, deep children and namespace limits. |
| Coverage disappearing after relocation, retirement of links and unused criteria | WOP-2b preserves identity-based coverage, proves old callers, and tests reading linked decision criteria before a verdict. |
| Physical and inherited resources, software selection and P3 ownership | WOP-3 owns the software-specific content. [File custody](tasks.md#file-custody) supersedes previous estimates and assignments. |
| Two-commit Otto adoption, external adapter and generator conflicts | WOP-4 and WOP-5 require landed support, separate approvals and [coordinated cutovers](migration.md#adoption-sequence). |
| Role overload, stale counts, compatibility and closing order | WOP-6 exercises six real workspaces, compact role navigation, usable assignments and rollback. WOP-R judges exact results after both adoptions. |

The old four-page alternative, the exclusion of Digest, folder README files as the only anchors, the stale 70/52 assumption and a compulsory Otto-before-Astrid release sequence are superseded. Preserve the [Packs upgrade contract](../interoperable-packs/contract.md#11-templates-are-named-pack-selections-plus-starter-values), [manual workstream](../interoperable-packs/reconcile-workspace.md) and existing project, review and delivery interfaces.
