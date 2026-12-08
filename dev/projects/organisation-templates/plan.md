# Organisation templates

**Project:** Organisation templates

**Goal:**
- Otto ships empty. A person chooses an organisation template at `otto new` and gets a whole way of working, built only from Otto's mechanism.
- A template is inherited at a pinned version, never copied. A workspace overrides parts by declaration and upgrades with a preview. Ten workspaces on one template stay one way of working.
- Anyone can publish a template of their own.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** not given. Size it at TM-1.

**Waiting on:** the owner's go on the [templates lane brief](../../releases/organisations/briefs/templates.md), which says when each card starts. Cross-project waits are on specific cards landing on main, listed in the [release's joins](../../releases/organisations.md#joins-with-the-dispatch-mechanism).

## Outcome and scope

1. **An empty base.** `otto new` with no template creates a workspace with no operating model.
   - **What it writes:** the workspace identity and Otto pin, an entry point, enough stand-up guidance to choose a template now or later, and the vision structure: vision, pillars, goals and gaps, as Foundation's F-4 built it, with its switch to leave it out. Every organisation needs a direction and a record of where it falls short, so this is base, not a way of working (owner, 5 December 2026).
   - **Wording:** the owner's word for what connects a pillar to practice is **goal**; Foundation's starter templates say "aspiration". TM-1 settles the rename with the Foundation template owner, without changing the running release.
   - **What the installed base keeps:** loaders, checks, views, command discovery and the common rules for authority, proof and handoff.
   - **Roles and workstreams:** their texts stay available in the package and become active only when chosen.
   - **Overrides:** "override" means replacing an explicitly replaceable part of a chosen template. A local change cannot weaken the common rules.
   - **Upgrades:** an existing workspace is preserved.
   - **Who settles it:** TM-1 settles the detail with the Foundation template owner.
2. **One template model for every kind of record,** not only project packs. A template's manifest declares:
   - the kind it is for;
   - its documents and their headings;
   - its workstream;
   - the commands and checks it relies on, by their declared names.

   So a project, piece, gap or release can each have several templates (sweep, speed, video piece, Creative Journey), all defined the same way. Otto's existing project manifest (`templates/*/template.toml`, which already names and checks its workstream) is the starting point.
3. **Organisation templates:** a named bundle of record templates, declarations, guidance, forms, workflows and settings that `otto new --template <name>` selects.
4. **Inherited, not copied.**
   - A workspace names its template and version, as it pins Otto.
   - It overrides any part by declaration, and leaves out any part.
   - `otto upgrade` previews what a new Otto or template version changes, then applies it while keeping the overrides.
   - This follows Foundation's rule for guidance: inherited from the pinned version.
5. **Templates from outside Otto.** A template can come from a repository at a pinned commit, so other people publish and share their own. Otto's catalogue ships the software development, marketing and management templates (the last built by [workspace management](../workspace-management/plan.md)).
6. **Guidance links, generated rather than hand-written:**
   - a workstream shows which templates, commands and agent tests use it;
   - a role's workstream list is always generated;
   - a workstream may declare that it `extends` an inherited one (witnessed: astrid-dev's speed and its live loop; Marketing's creative sense check);
   - shared workstreams are found by structure, not by the folder name `guidance`;
   - one sense-check workstream that the three current copies extend.
7. **The marketing template,** taken from Astrid Marketing once it has adopted declared workspace shapes (DS-9). Astrid Marketing moves onto it.
8. **Fixes found on the way:** `otto new` copies the project template into a folder Otto never reads; Marketing's templates have no manifests, so the loop template lost its workstream link.

**Out of scope:**
- the software development template's content ([software development template](../software-development-template/plan.md));
- the shared skeleton, the management workspace, references between workspaces, upgrading together and newcomer documentation ([workspace management](../workspace-management/plan.md));
- any change to the running release.

**Rule for growth:** template content and template hooks enter Otto only when two workspaces use them.

## Existing work and decision

- **Design and decisions:** the [Otto-only organisation design](../../proposals/otto-only-organisation/design.md) and owner decisions O1 to O3 (auto-merge ships, Otto ships empty, templates are chosen).
- **Owner context, 5 December 2026:**
  - about ten workspaces: several development workspaces based on the astrid-dev way of working (Otto included), marketing, and community management;
  - other people running their own workspaces;
  - the owner should not have to think about the mechanism underneath.
- **Split from this project:** the software development template's content and adoption, so the mechanism can ship first and the marketing template need not wait.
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

1. **TM-1** settles the template model, the empty base, inheritance and upgrade with the Foundation template owner.
2. **RS1** reviews it.
3. **TM-2 to TM-6** build the mechanism.
4. **TM-7** builds the marketing template, and Astrid Marketing moves onto it.
5. **R** reviews, then a release.
6. **TM-8** rehearses a fresh marketing workspace and an upgrade.

The [software development template](../software-development-template/plan.md) builds on TM-2 to TM-5. Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Interfaces and handoff

**Consumes:**
- declared workspace shapes' declarations, kinds and states;
- Foundation's inherited guidance;
- the template loader.

**Produces:**
- the template model and catalogue;
- inheritance and `otto upgrade`;
- outside template sources;
- generated guidance links and `extends`;
- the marketing template;
- an Otto release;
- Astrid Marketing's adoption receipt.

The [software development template](../software-development-template/plan.md) and [workspace management](../workspace-management/plan.md) build on it.

## Completion

- `otto new` with no template has no operating model, only the base and the vision structure.
- `otto new --template marketing` produces a workspace that passes `otto check` and runs one production.
- A workspace on a template upgrades across two template versions with its overrides kept and the changes previewed first.
- A template published from an outside repository installs the same way.
- Every workstream shows what uses it.
- Astrid Marketing runs on the marketing template.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:new-organisation-needs-a-copy | primary |
| bridges-gap | gap:pin-bump-misses-copies | supporting |
