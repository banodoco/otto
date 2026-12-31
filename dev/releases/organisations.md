# Release — Organisations from Otto

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-organisations; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [Multi-repo delivery](organisations/briefs/multi-repo-delivery.md) · [Runtime and allocation](organisations/briefs/runtime-and-allocation.md) · [Templates](organisations/briefs/templates.md) · [Workspace practices](organisations/briefs/workspace-practices.md) · [Pilot standing brief — WR-8 board-to-machine wake](organisations/briefs/wr-pilot.md)
<!-- block:delivery-links:end -->

**Release:** organisations

**Status:** active

**State:** Templates and [Runtime and allocation](organisations/briefs/runtime-and-allocation.md) are active. Multi-repo delivery is closed. [Workspace practices](organisations/briefs/workspace-practices.md) is queued for deployment under the [start decision](https://github.com/banodoco/otto/issues/174#issuecomment-8208927328). Under the [Templates launch](organisations/briefs/templates.md#launch) and the [22 December 2026 owner decision](https://github.com/banodoco/otto/issues/174#issuecomment-7932769240), Milestone `T1` is split into **`T1-SW`** (unlocking `SW-9` `astrid-dev` adoption) and **`T1-TM`** (independent Marketing track). `templates-orchestrator` closes the open `R1` corrections under the [split order and coupled-invariant pipelining](organisations/briefs/templates.md#r1-corrections). [SW-7](../projects/software-development-template/tasks.md) and [TM-2](../projects/organisation-templates/tasks.md) have merged. Retain the [Dispatch joins](#joins-with-the-dispatch-mechanism) for qualification.

**Owner:** POM

**Release lead:** `otto-lead`, the same Lead as [dispatch mechanism](dispatch-mechanism.md), on [#174](https://github.com/banodoco/otto/issues/174).

**Board:** the Lead's board, linked from the [dispatch mechanism](dispatch-mechanism.md) page. The earlier organisations Lead board, [#127](https://github.com/banodoco/otto/issues/127), is history.

**Package version:** chosen at publication; see Package milestones.

This page is the release's master document and the Lead's brief. It holds current state only. Procedure lives in Otto's guidance and, until Otto ships its own, in the pinned astrid-dev procedures bound by the [bootstrap](organisations/references/astrid-execution.md). History lives in git and on the boards.

## Highlight

Choose the software development template, use its defaults and change the settings your workspace needs. Preview upgrades before applying them and keep your declared choices.

## Intent

As the [strategy](../strategy.md) sets out, a team can start with the empty base and choose an operating model later. This release offers one shared software development template alongside Marketing. It builds on the [dispatch mechanism](dispatch-mechanism.md) and packages the practices Otto dev and astrid-dev share. A new workspace can run from the installed pin without either source checkout.

Workspaces own their records, product bindings, local policies and permitted overrides. The template identifies which defaults can change. A check-in recommendation belongs in guidance. Changing the actual cadence requires a host schedule. A workspace setting for earlier board rollover would need the board writer to honor it within the platform limit. An upgrade shows what changed, what stays local and which choices conflict.

The [Otto-only organisation design](../proposals/otto-only-organisation/design.md) holds the reasoning and its independent review. The [vision's gaps](../vision.md#gaps) are what this release bridges. Listing a project here authorizes no run: each lane starts on the owner's go on its brief.

## Included projects

Each lane brief records membership in its Relationships table.

- [Software development template](../projects/software-development-template/plan.md) supplies shared engineering defaults and uses task dispatch and flow for custody. Otto dev goes first (SW-8). The downstream astrid-dev adoption (SW-9) includes AD-4 so the release and lane workflow moves once. SW-10 tests a fresh workspace and SW-11 starts the next workspace the owner names.
- The [organisation templates project](../projects/organisation-templates/plan.md) supplies the empty base, `otto new --template`, inheritance by pin, declared overrides, upgrade previews and the marketing template.
- The [structured sense-checks project](../projects/structured-sense-checks/plan.md) gives a sense-check a declared durable record, a typed target and one reusable question set, and turns "share an idea with an agent" into the whole planning loop. It is **queued**, not started: third on the templates lane behind every open `TM R1.*` and `SW R1.*` correction, waiting on `T1` and the [joins](#joins-with-the-dispatch-mechanism), and it changes no `T1` gate.
- The [lead work supply project](../projects/lead-work-supply/plan.md) types the decision row so a Lead — not only the owner — can hold a decision, scopes which decisions the software template gives the Lead, and supplies a Lead continuously from approved work the owner has already ordered, proved by one cross-workspace witness. Its `LS-1`…`LS-R` chain has landed on `main` with both review stops consumed, allocated and authorized on the Templates lane by the [27 December 2026 owner ruling](https://github.com/banodoco/otto/issues/174#issuecomment-8129222749).
- [Workspace operating practices](../projects/workspace-operating-practices/plan.md) has its own [Workspace practices lane](organisations/briefs/workspace-practices.md#projects-and-order). Otto Lead has authority to deploy it after the review policy and lane checks are in place. It publishes a shared author rubric and migration procedure, evolves the software template and plans [independent adoption across all existing workspaces](../projects/workspace-operating-practices/migration.md#workspace-adoption-roster). It includes [shareable project structures](../projects/workspace-operating-practices/project-templates.md) and [navigation checks](../projects/workspace-operating-practices/checks.md) with one adoption receipt per receiver. Contract work can overlap Packs once launched. It adds no prerequisite to the current release cut or live switches.
- [Multi-repo delivery](../projects/multi-repo-delivery/plan.md) supplied the shared delivery workflow. The six rows landed and its lane closed.
- [Model allocation and transfer](../projects/model-allocation-and-transfer/plan.md) and [Workspace runtime and coordination](../projects/workspace-runtime-and-coordination/plan.md) share the running Runtime and allocation lane. The former chooses an execution route. The latter carries claims and coordination across repositories.

The later [independent organisation templates project](../projects/independent-organisation-templates/plan.md) lets a team demonstrate a standalone custom template or fork. That optional proof sits outside T1. Distribution from external repositories (TM-6) remains deferred.

Deferred, in no release (owner, 8 December 2026): [workspace management](../projects/workspace-management/plan.md) and [guided organisation design](../projects/guided-organisation-design/plan.md).

## Lanes

| Lane | Projects, in order | Brief | Board | Orchestrator |
| --- | --- | --- | --- | --- |
| templates | organisation templates, software development template, lead work supply and structured sense-checks (queued after `T1`) | [briefs/templates.md](organisations/briefs/templates.md) | [#133](https://github.com/banodoco/otto/issues/133) | `templates-orchestrator` with `templates-dispatcher` |
| workspace-practices | workspace operating practices (queued, start authorised) | [briefs/workspace-practices.md](organisations/briefs/workspace-practices.md) | [#1237](https://github.com/banodoco/otto/issues/1237) | `workspace-practices-orchestrator` with `workspace-practices-dispatcher`, no sessions started |
| multi-repo-delivery | multi-repo delivery | [briefs/multi-repo-delivery.md](organisations/briefs/multi-repo-delivery.md) | closed — MR-1..MR-6 landed on main | `multi-repo-orchestrator` with `multi-repo-dispatcher` |
| runtime-and-allocation | model allocation and cross-workspace transfer and workspace runtime and coordination | [briefs/runtime-and-allocation.md](organisations/briefs/runtime-and-allocation.md) | [#590](https://github.com/banodoco/otto/issues/590) | `runtime-and-allocation-orchestrator` |
| wr-pilot | workspace runtime and coordination (the WR-8 board-to-machine pilot; a standing brief, not a delivery lane) | [briefs/wr-pilot.md](organisations/briefs/wr-pilot.md) | [#1328](https://github.com/banodoco/otto/issues/1328) | `runtime-and-allocation-orchestrator` |
| Lead | — | this page | [#174](https://github.com/banodoco/otto/issues/174) | `otto-lead` |

**Templates lane:** its first two projects build on each other: the software template is a template. Its third, structured sense-checks, is queued behind the `R1` corrections and `T1` and is not launched. [Lead work supply](../projects/lead-work-supply/plan.md) has landed its **`LS-1`…`LS-R` chain on `main`** under the [27 December 2026 owner ruling](https://github.com/banodoco/otto/issues/174#issuecomment-8129222749): its trusted manifest registration ([#999](https://github.com/banodoco/otto/pull/999)) and records pull request ([#1000](https://github.com/banodoco/otto/pull/1000)) landed on 27 December 2026 ahead of `LS-1`. The mechanism they build on is the [dispatch mechanism](dispatch-mechanism.md) release.

**Multi-repo delivery lane:** closed. Its [project pack](../projects/multi-repo-delivery/plan.md) and six-card DAG are recorded, and MR-1..MR-6 have all landed on main ([tasks](../projects/multi-repo-delivery/tasks.md)); no separate lane launch is needed.

**Runtime and allocation lane.** The owner's 19 December launch covers both project queues. Its [brief](organisations/briefs/runtime-and-allocation.md#projects-and-order) records the original sequencing. Check the [lane board](https://github.com/banodoco/otto/issues/590) for current holders.

## Timeline

**Work already in parallel.** Templates owns the R1 corrections and candidate rehearsals. Runtime and allocation can work on admission, outcomes and coordination without waiting for the template package. Multi-repo delivery has no remaining launch. Use its landed workflow for changes spanning repositories.

**Check the receiving revision.** The runtime plan [#583](https://github.com/banodoco/otto/pull/583), repository registry [#585](https://github.com/banodoco/otto/pull/585) and schedule reader [#578](https://github.com/banodoco/otto/pull/578) have landed. Reuse those surfaces for WR-1 and WR-4. For MA-5 check the [Fleet drain and fence](https://github.com/banodoco/otto/pull/581) on the integration base alongside the [outcome](https://github.com/banodoco/otto/pull/622) and [replay](https://github.com/banodoco/otto/pull/629) changes. A merge to a project branch alone cannot prove the combined path.

**Before `T1-SW` / `T1-TM`.** Follow the [Dispatch joins](#joins-with-the-dispatch-mechanism) and [package evidence](#package-milestones). After `T1-SW` closes, pre-stage `SW-9` adoption prerequisites with `astrid-initiative-lead` (`banodoco/astrid-dev#5476`) for post-R18 pickup without touching R19 product lanes. After both sets of template corrections, offer the reviewed selector and manifest to [Pack integration](extensions/briefs/pack-integration.md). Do not require that future pack to qualify the template it consumes.

**After `T1-SW` / `T1-TM`.** `T1-SW` unlocks Otto dev's live `SW-8` switch, downstream `SW-9` (`astrid-dev` adoption, handing Astrid's board switch to `HB-9`), and the independent `SW-10` clean-room rehearsal (`Workspace independence` baseline) without waiting on Marketing (`T1-TM`). `T1-TM` independently gates Marketing's live switch and `TM-8` rehearsal. The [Templates queue](organisations/briefs/templates.md#queue) can consider structured sense-checks once `T1` (`T1-SW` + `T1-TM`) and its own scope, holder and witness decisions are ready. Consumer pins remain separate decisions.

## Joins with the dispatch mechanism

The [13 December sequencing decision](https://github.com/banodoco/otto/issues/174#issuecomment-7662586765) permits two isolated candidates before D1. SW-7 needs the SW-1 contract, TM-1 placement and both RS1 dispositions with all repairs closed. M2 already supplied the delivery templates. TM-2 needs the corrected TM-1 contract, resolved RS1, DS-8 and resolved Shapes R on main. A checked HOLD consumes a round. Close its findings, including R1.3, before proceeding.

Use the [lane boundaries](organisations/briefs/templates.md#projects-and-order) and separate grants. Keep both cards open and both candidates out of main until D1. Then refresh each against current main, check path ownership again and prove the full card on the exact head before integration. Keep qualification, publication and adoption in their existing order. All other implementation waits for D1 and its own joins. SW-2 also requires TM-4 and TM-5. D2 is the separate dispatch publication for TD-5b. Templates can progress alongside it. Verify the capabilities in each installed pin before relying on them.

| Required slice on main or consumer adoption | Consumer | What it unblocks |
| --- | --- | --- |
| Declared workspace shapes DS-2 | Organisation templates TM-3 | Record templates for any kind, on DS's field bindings |
| Marketing shapes adoption DS-9 | Organisation templates TM-7 | Rehearse the Marketing template on the adopted shapes |
| Declared transitions DT-2 and DT-3a/b/c | Software development template SW-2 | Lifecycle commands as declared transitions |
| Task dispatch and flow TD-3 | Software development template SW-2 | Custody: claim, accept and release |
| Agent hosts and boards HB-3 | Software development template SW-10 | The clean-room rehearsal on a supported host |

The [Templates lane](organisations/briefs/templates.md#changing-a-plan) rehearses plan changes without widening a grant. TM-5 supplies direct navigation. SW-7 prepares the role guidance independently. SW-8 proves the combined behaviour in Otto dev before T1 and SW-10 checks installed discovery after T1. The [strategy](../strategy.md#keep-plans-usable-as-work-changes) explains the division of responsibility.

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
| `T1-SW`: software template | D1, `SW` `R` verdict, `SW` closing-review fixes (`R1.2`–`R1.8`), shared core safety gates ONLY (`TM R1.4` upgrade tail + `TM R1.8` wrong-kind rejection), shared-core regression evidence, and owner publication ([owner decision, 22 December 2026](https://github.com/banodoco/otto/issues/174#issuecomment-7932769240)) | Owner-authorized live switch to the released pin for Otto dev (`SW-8`). The tag itself is **not** a precondition of the downstream rehearsals: `SW-9` (`astrid-dev` adoption), `SW-10` (clean-room rehearsal) and `SW-11` (owner's next workspace) execute against `main` ahead of it (owner, 23 December 2026) |
| `T1-TM`: marketing template | Independent Marketing track (no longer gates `astrid-dev` / `SW-9`): `TM R1.1` (Marketing selection), `TM R1.2` (Marketing boundary), `TM R1.9` (non-blocking, deferred off critical path), and owner publication | Owner-authorized live switch for Astrid Marketing and full `T1` closure. `TM-8` (Marketing rehearsal) executes against `main` ahead of the tag (owner, 23 December 2026) |

**Rehearsals run off the `T1` tag** (owner, 23 December 2026). `TM-8`, `SW-9`, `SW-10` and `SW-11` do not wait for `T1-SW` / `T1-TM` publication: they execute against `main`, and the published tags record the live switches once the owner authorizes them. After `T1-SW`, record Otto dev's live `SW-8` switch. `SW-10` can run on a supported `HB-3` host in parallel with `astrid-dev`'s `SW-9`. `SW-9` supplies the handoff receipt for `HB-9`, which also requires `D1` and its owner's landing ruling. `SW-11` follows `SW-10` when the owner names the workspace. `T1-TM` advances independently on its own track.

## Qualification

| Promise | Receiver and evidence |
| --- | --- |
| A new organisation starts from Otto alone | SW-10: a fresh actor, the shipped front door only, one project through to a published release and a carried item; TM-8: a fresh marketing workspace runs one production and survives an upgrade |
| A workspace can keep its own choices through upgrades | TM-4 compares two workspaces across two versions. Preview the changed default, preserve the declared override and authored records, and show that repeating the upgrade changes nothing. |
| Real workspaces adopt the shared workflow | SW-8 records Otto dev's candidate rehearsal and live pin. SW-9 shows astrid-dev adopting the release and lane workflow once, retaining named local rules and bindings with reasons, and proving rollback. |

Each project's remaining claims come to the Lead, who maps each to a promise, a named remaining check or an explicit limitation.

## Rulings

- **Workspace practices.** The [30 December 2026 decision](https://github.com/banodoco/otto/issues/174#issuecomment-8208927328) authorises deployment and supersedes the earlier hold. The [start conditions](organisations/briefs/workspace-practices.md#run-start-and-limits) apply independently of Templates. Keep the existing release cut, pin decisions and SW-11 deferral unchanged. Use the [direct-to-main policy](../.otto/branch-policy.toml) for Otto card PRs.
- **Hierarchy:** release → lane brief → project pack → task card; one home per fact, linked upward, and a lower rung may narrow a ruling but never widen it (owner, 5 December 2026).
- **Slice landing:** a project lands an accepted slice on Otto main (its contract, or merged cards with their focused proof and green CI) so the other lane builds from main. The Lead approves and merges each slice and project PR (owner's go on each brief delegates this; package tags stay with the owner).
- **Planning on main:** planning is merged to main before it is handed over (owner, 5 December 2026).
- **Templates sessions and launches:** one local orchestrator and one local dispatcher serve both projects. The [lane brief](organisations/briefs/templates.md) supersedes the earlier manager launches. The orchestrator issues each GO. The dispatcher alone launches workers. The Lead verifies custody and merges accepted slices.
- **astrid-dev:** this release changes nothing in astrid-dev. SW-9 is astrid-dev's change, landed by its owner in one of its releases.
- **Procedure source:** the [bootstrap](organisations/references/astrid-execution.md) until Otto's release and lane delivery and the Lead and lane procedures (software development template SW-7) are released. This release is their second witness.
- **Milestone `T1` split (`T1-SW` vs `T1-TM`):** `T1` is split into `T1-SW` (`SW R1.2`–`R1.8` + shared core safety gates `TM R1.4` upgrade tail and `TM R1.8` wrong-kind rejection + shared-core regression evidence, unlocking `SW-9` `astrid-dev` adoption) and `T1-TM` (`TM R1.1`, `TM R1.2`, `TM R1.9` deferred off critical path, and `TM-8` Marketing rehearsal — independent Marketing track that no longer gates `astrid-dev`) (owner, 22 December 2026, [#174/7932769240](https://github.com/banodoco/otto/issues/174#issuecomment-7932769240)).

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:templates | delivery |
| has-lane | lane:workspace-practices | delivery |
| has-lane | lane:multi-repo-delivery | delivery |
| has-lane | lane:runtime-and-allocation | delivery |
| has-lane | lane:wr-pilot | delivery |
