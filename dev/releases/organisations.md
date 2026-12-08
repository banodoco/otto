# Release — Organisations from Otto

**Release:** organisations

**Status:** paused

**State:** paused. On 8 December 2026 the owner moved its mechanism lane into its own release, [dispatch mechanism](dispatch-mechanism.md), and deferred workspace management and guided organisation design. This release keeps the templates lane and starts after the dispatch mechanism's D1 package, fourth in the [release order](README.md#release-order).

**Owner:** POM

**Release lead:** the Otto Lead, `otto-lead` ([session_011EzfW4eY7PeQqSsUYDUeEM](https://claude.ai/code/session_011EzfW4eY7PeQqSsUYDUeEM)), which also leads the [dispatch mechanism](dispatch-mechanism.md).

**Board:** the Lead's board, linked from the [dispatch mechanism](dispatch-mechanism.md) page. The earlier organisations Lead board, [#127](https://github.com/banodoco/otto/issues/127), is history.

**Package version:** chosen at publication; see Package milestones.

This page is the release's master document and the Lead's brief. It holds current state only. Procedure lives in Otto's guidance and, until Otto ships its own, in the pinned astrid-dev procedures bound by the [bootstrap](organisations/references/astrid-execution.md). History lives in git and on the boards.

## Highlight

Anyone can start a development organisation from Otto alone by choosing a template, and inherit it by pin rather than copying it.

## Intent

An astrid-dev-like organisation runs from Otto alone: a chosen template plus its own product binding, with nothing copied from astrid-dev. astrid-dev's way of working becomes Otto's software development template, inherited by pin and upgraded with a preview. It builds on the [dispatch mechanism](dispatch-mechanism.md)'s commands.

The [Otto-only organisation design](../proposals/otto-only-organisation/design.md) holds the reasoning and its independent review. The [vision's gaps](../vision.md#gaps) are what this release bridges. Listing a project here authorizes no run: each lane starts on the owner's go on its brief.

## Included projects

Membership is authored in the lane brief's Relationships table.

- [Software development template](../projects/software-development-template/plan.md): astrid-dev's way of working as a template, with custody from task dispatch and flow. Otto dev, astrid-dev and the next development workspace run on it. It also takes astrid-dev adoption's AD-4, adopting the release and lane workflow, so astrid-dev moves once.
- [Organisation templates](../projects/organisation-templates/plan.md): its core only: the empty base, `otto new --template`, inheritance by pin and upgrade with a preview, and the marketing template. Publishing outside templates (TM-6) is deferred.

Deferred, in no release (owner, 8 December 2026): [workspace management](../projects/workspace-management/plan.md) and [guided organisation design](../projects/guided-organisation-design/plan.md).

## Lanes

| Lane | Projects, in order | Brief | Board | Orchestrator |
| --- | --- | --- | --- | --- |
| templates | organisation templates → software development template | [briefs/templates.md](organisations/briefs/templates.md) | opened at launch | `templates-orchestrator`, the placeholder session [session_011EzfW4goHrw646kS9JkUGY](https://claude.ai/code/session_011EzfW4goHrw646kS9JkUGY); it starts on the owner's launch message |
| Lead | — | this page | [#127](https://github.com/banodoco/otto/issues/127) | `otto-lead`: the Otto Lead session |

**One lane:** the two projects build on each other: the software template is a template. The mechanism they build on is the [dispatch mechanism](dispatch-mechanism.md) release.

## Joins with the dispatch mechanism

This lane builds from Otto main once the slice it needs has landed there.

| Producer slice, landed on main | Consumer | What it unblocks |
| --- | --- | --- |
| Declared workspace shapes DS-2 | Organisation templates TM-3 | Record templates for any kind, on DS's field bindings |
| Declared transitions DT-2 and DT-3 | Software development template SW-2 | Lifecycle commands as declared transitions |
| Task dispatch and flow TD-3 | Software development template SW-2 | Custody: claim, accept and release |
| Agent hosts and boards HB-3 | Software development template SW-10 | The clean-room rehearsal on a supported host |

## Cut line

- **Never slips:** the template model, inheritance and upgrade; the software development template through Otto dev's adoption and the clean-room rehearsal; astrid-dev adopting the release and lane workflow (AD-4, now SW-9).
- **Slips first:** the marketing template's rehearsal (TM-8).
- The Lead reorders work within scope. Moving a promised outcome out of the release, or accepting a consequential limitation, goes to the owner.

## Check-ins

| Depth | Every | Additions | Until |
| --- | --- | --- | --- |
| Hourly | 60 min | collisions with the dispatch mechanism's reservations and joins | the release closes |
| Zoom-out | 6 h | is each lane on its biggest win; what blocks next | the release closes |
| Deep | 24 h | the gaps this release bridges, against their closure evidence | the release closes |

## Package milestones

Package numbers are chosen at publication. Each publication is the owner's go on an exact qualified candidate. No package from this release precedes the dispatch mechanism's D1.

| Milestone | What must exist first | What it enables |
| --- | --- | --- |
| T1: templates | Organisation templates R and software development template R | Otto dev runs on the template (SW-8); Marketing moves onto its template (TM-7); astrid-dev adopts the release and lane workflow (SW-9, once AD-4); the clean-room rehearsal (SW-10) |

## Qualification

| Promise | Receiver and evidence |
| --- | --- |
| A new organisation starts from Otto alone | SW-10: a fresh actor, the shipped front door only, one project through to a published release and a carried item; TM-8: a fresh marketing workspace runs one production and survives an upgrade |
| Workspaces keep only what is their own | SW-9 receipt: astrid-dev's release and lane workflow comes from the template, and its remaining code is its product binding, each item with a reason |

Each project's remaining claims come to the Lead, who maps each to a promise, a named remaining check or an explicit limitation.

## Rulings

- **Hierarchy:** release → lane brief → project pack → task card; one home per fact, linked upward, and a lower rung may narrow a ruling but never widen it (owner, 5 December 2026).
- **Slice landing:** a project lands an accepted slice on Otto main (its contract, or merged cards with their focused proof and green CI) so the other lane builds from main. The Lead approves and merges each slice and project PR (owner's go on each brief delegates this; package tags stay with the owner).
- **Planning on main:** planning is merged to main before it is handed over (owner, 5 December 2026).
- **Sessions and launches:** the Otto Lead creates the lane orchestrator's Claude cloud session as an idle placeholder when this release resumes, and gives the owner its link with the brief's launch message. A message from the Lead is never a launch or a go (Otto's [operating contract](../../guidance/operating-contract.md#who-decides-what)).
- **astrid-dev:** this release changes nothing in astrid-dev. SW-9 is astrid-dev's change, landed by its owner in one of its releases.
- **Procedure source:** the [bootstrap](organisations/references/astrid-execution.md) until Otto's release and lane delivery and the Lead and lane procedures (software development template SW-7) are released. This release is their second witness.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:templates | delivery |
