# Organisation templates

**Project:** Organisation templates

**Goal:**
- Otto ships empty. A person chooses an organisation template at `otto new` and gets a whole way of working, built only from Otto's mechanism.
- A workspace can inherit a pinned template, tune its permitted settings and preview upgrades. Multiple teams can share one template while keeping different local choices. [Independent organisation templates](../independent-organisation-templates/plan.md) covers the proposed later path for a fully local model or a fork.
- Publishing templates from other repositories remains a longer-term goal. TM-6 is deferred under the [release order](../../releases/README.md#release-order).

**Status:** active

**Owner:** `templates-dispatcher` under `templates-orchestrator` in the [templates lane](../../releases/organisations/briefs/templates.md).

**Estimate:** not given. Size it at TM-1.

**Waiting on:** The TM-1 contract stage is complete. TM-2 can prepare after DS-8 and resolved declared workspace shapes R. Integration requires D1. TM-4 and TM-5 can overlap after TM-3. See the [release joins](../../releases/organisations.md#joins-with-the-dispatch-mechanism).

## Outcome and scope

1. **An empty base.** `otto new` with no template creates a workspace with no operating model.
   - **What it writes:** the workspace identity and Otto pin, an entry point, enough stand-up guidance to choose a template now or later, and the vision structure: vision, pillars, goals and gaps, as Foundation's F-4 built it, with its switch to leave it out. Every organisation needs a direction and a record of where it falls short, so this is base, not a way of working (owner, 5 December 2026).
   - **Wording:** the owner's word for what connects a pillar to practice is **goal**; Foundation's starter templates say "aspiration". TM-1 checks the wording against the shipped Foundation and its [decisions](https://github.com/banodoco/otto/issues/57) without changing the running release.
   - **What the installed base keeps:** loaders, checks, views, command discovery and the common rules for authority, proof and handoff.
   - **Roles and workstreams:** their texts stay available in the package and become active only when chosen.
   - **Overrides:** "override" means replacing an explicitly replaceable part of a chosen template. A local change cannot weaken the common rules.
   - **Upgrades:** an existing workspace is preserved.
   - **Who settles it:** Route unresolved questions about Foundation to the Lead.
2. **One template model for every kind of record,** not only project packs. A template's manifest declares:
   - the kind it is for;
   - its documents and their headings;
   - its workstream;
   - the commands and checks it relies on, by their declared names.

   So a project, piece, gap or release can each have several templates (sweep, speed, video piece, Creative Journey), all defined the same way. Otto's existing project manifest (`templates/*/template.toml`, which already names and checks its workstream) is the starting point.
3. **Organisation templates:** a named bundle of record templates, declarations, guidance, forms, workflows and settings that `otto new --template <name>` selects.
4. **Inherited, not copied.**
   - A workspace names its template and version. Show the engine revision, selected template identity and local changes separately. An engine change must preserve the selection or explain an incompatibility before writing.
   - Show the effective value, origin, permitted local override and actual consumer of each exposed setting. Removing a local choice reveals the selected default. An operational limit comes from its authorised binding. Changing guidance alone cannot reschedule a host.
   - It can override or omit the parts the manifest allows it to change.
   - `otto upgrade` previews what a new Otto or template version changes, then applies it while keeping the overrides.
   - This follows Foundation's rule for guidance: inherited from the pinned version.
5. **Catalogue scope.** The software development and marketing templates use the shipped catalogue. External sources (TM-6) and [workspace management](../workspace-management/plan.md) remain outside this release.
6. **Guidance links, generated rather than hand-written:**
   - a workstream shows which templates, commands and agent tests use it;
   - a role's workstream list is always generated;
   - a workstream may declare that it `extends` an inherited one (witnessed: astrid-dev's speed and its live loop; Marketing's creative sense check);
   - shared workstreams are found by structure, not by the folder name `guidance`;
   - one sense-check workstream that the three current copies extend.
7. **The marketing template,** taken from Astrid Marketing once it has adopted declared workspace shapes (DS-9). TM-7 stages the adoption on the candidate. The Marketing owner controls the actual switch after T1.
8. **Fixes found on the way:** `otto new` copies the project template into a folder Otto never reads; Marketing's templates have no manifests, so the loop template lost its workstream link.

**Out of scope:**
- the software development template's content ([software development template](../software-development-template/plan.md));
- the shared skeleton, the management workspace, references between workspaces, upgrading together and newcomer documentation ([workspace management](../workspace-management/plan.md));
- any change to the running release.

**Rule for growth:** template content and template hooks enter Otto only when two workspaces use them.

### Dispatch settings

Use a pair of disposable selections to exercise TM-4's existing setting contract. The template permits a priority choice and sets a capacity ceiling. One workspace inherits the priority. The other chooses an allowed alternative and narrows the limit. Show each value and source, preview a pin change, preserve the override and remove it to expose the new default. Reject a wider limit, an unknown choice or conflicting values at equal precedence before writing. Point to both declarations for a conflict.

This tests inheritance with data alone. Keep runtime selection and reservation in programmatic dispatch. Keep live grants, clients and account bindings local. No new template hook or dependency on the dispatcher is needed.

### Guidance navigation

TM-5 uses the selected inventory for the role list and for the direct children of an effective parent. A reader starting at [Coordinate a run](../../../guidance/workstreams/coordination.md) should find [Start a session](../../../guidance/workstreams/start-session.md) once and still be able to open it directly. Keep run bindings and examples as explicitly linked references. Follow [the contract](evidence/tm-1.md#63-workstream-structure-and-authority) for replacements, original links and specialisation. Retain the single level of grouping.

[Planning](../../../guidance/workstreams/plan.md) and [amending a plan](../../../guidance/workstreams/amend-plan.md) share the same proposal challenge. TM-5 supplies its shared sense-check procedure. The software template supplies the development cases. A recursive hierarchy, automatic example catalogues and a full role-design suite remain outside this release.

## Existing work and decision

- **Design and decisions:** the [Otto-only organisation design](../../proposals/otto-only-organisation/design.md) and owner decisions O1 to O3 (auto-merge ships, Otto ships empty, templates are chosen).
- **Owner context, 5 December 2026:**
  - about ten workspaces: several development workspaces based on the astrid-dev way of working (Otto included), marketing, and community management;
  - other people running their own workspaces;
  - the owner should not have to think about the mechanism underneath.
- **Split from this project:** the software development template owns its content and adoption. Both projects contribute to the same T1 package.
- **Builds on:**
  - Foundation's inherited guidance and setup;
  - Otto's project template loader (`otto/templates.py`);
  - declared workspace shapes' declarations.
- **Issues it tackles:**
  - [#46](https://github.com/banodoco/otto/issues/46) (the starter's pin and CI check, settled at TM-1);
  - [#27](https://github.com/banodoco/otto/issues/27) (overlays drifting from Otto: inheritance replaces copies);
  - [#39](https://github.com/banodoco/otto/issues/39) (templates for non-code work, together with declared workspace shapes).
- **Related:** [#44](https://github.com/banodoco/otto/issues/44), [#32](https://github.com/banodoco/otto/issues/32), [#108](https://github.com/banodoco/otto/issues/108).

## Sequence and readiness

1. **TM-1** records the template model, empty base, inheritance and upgrade contract. Settle the Foundation wording and scope through the [lane’s coordination procedure](../../releases/organisations/briefs/templates.md#cut-line-and-coordination).
2. **RS1** reviews it.
3. **TM-2** can prepare before D1 after RS1 and its repairs, DS-8 and declared workspace shapes R including all repairs. **TM-3** also requires DS-2 on main. **TM-4** and **TM-5** can proceed together after TM-3.
4. **TM-7** builds the marketing template and stages adoption on the candidate after TM-4, TM-5 and DS-9.
5. **R** reviews the candidate. T1 requires both projects’ final verdicts, qualification and the owner’s publication decision.
6. After T1, the Marketing owner controls adoption. **TM-8** rehearses a fresh marketing workspace and an upgrade.

The [software development template](../software-development-template/plan.md) builds on TM-2 to TM-5. Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Interfaces and handoff

**Consumes:**
- declared workspace shapes' declarations, kinds and states;
- Foundation's inherited guidance;
- the template loader.

**Produces:**
- the template model and catalogue;
- inheritance and `otto upgrade`;
- generated guidance links and `extends`;
- the marketing template;
- the mechanism and marketing template for the shared T1 package;
- Astrid Marketing's adoption receipt.

The [software development template](../software-development-template/plan.md) and [workspace management](../workspace-management/plan.md) build on it.

## Completion

- `otto new` with no template has no operating model, only the base and the vision structure.
- `otto new --template marketing` produces a workspace that passes `otto check` and runs one production.
- A workspace on a template upgrades across two template versions with its overrides kept and the changes previewed first.
- Every workstream shows what uses it.
- Astrid Marketing runs on the marketing template.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:new-organisation-needs-a-copy | primary |
| bridges-gap | gap:pin-bump-misses-copies | supporting |
