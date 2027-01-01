# Development releases

**First make dispatch reliable, then make the workflow reusable.** Astrid's Release 17 exposed where agents lose custody, miss a handoff or accept stale evidence. Otto needs to prove the shared commands in its own lanes. A fresh team should then be able to choose the software template and take a project through publication without an Astrid checkout.

## Release order

The owner set this order on 8 December 2026, superseding 6 December. The stages overlap where their prerequisites allow. The [Lead board #174](https://github.com/banodoco/otto/issues/174) coordinates the programme following the [11 December transfer](https://github.com/banodoco/otto/issues/174#issuecomment-7633564116). The original order below records priorities. Read the [current lanes](#current-lanes) for later launches and the [drafts](#proposed-releases) for proposed follow-ons.

| Stage | Priority and state | Where to follow it |
| --- | --- | --- |
| 1 · [Workspace delivery](workspace-delivery.md) | **Closed.** M2 shipped as Otto v0.4.0. RD-7 landed and final qualification passed. | [Delivery lane](workspace-delivery/briefs/workspace-delivery.md) · [#56](https://github.com/banodoco/otto/issues/56) |
| 2 · [Dispatch mechanism](dispatch-mechanism.md) | **Active.** Two lanes work in parallel on guarded commands, reliable boards and task custody. Prove the first Astrid command family can switch safely. | [Transitions and dispatch](dispatch-mechanism/briefs/transitions-and-dispatch.md) · [#175](https://github.com/banodoco/otto/issues/175) and [Boards and hosts](dispatch-mechanism/briefs/boards-and-hosts.md) · [#176](https://github.com/banodoco/otto/issues/176) |
| 3 · [astrid-dev adoption](../projects/astrid-dev-adoption/plan.md) | **Inside Astrid releases from Release 18.** Foundation and contribution work can proceed while Otto prepares later packages. Each command family has its own switch. | Astrid's own PRs and [family adoption decision #168](https://github.com/banodoco/otto/issues/168) |
| 4 · [Organisations from Otto](organisations.md) | **Active.** Templates and Runtime and allocation can progress separately. Template integration consumes the [Dispatch handoffs](organisations.md#joins-with-the-dispatch-mechanism). Multi-repo delivery has closed. | [Templates](organisations/briefs/templates.md) · [Runtime and allocation](organisations/briefs/runtime-and-allocation.md) · [Multi-repo delivery](organisations/briefs/multi-repo-delivery.md) |

[Validation](../projects/change-aware-validation/tasks.md) retains CI-5S and CI-5T in its backlog. [Software development](../projects/software-development-template/tasks.md) owns the remaining guidance and Otto dev transfer in SW-7 and SW-8.

## Release map

[Strategy](../strategy.md) · [Project allocation](../projects/README.md#release-based-delivery)

<!-- block:delivery-map:start -->
<!-- Generated view: delivery-map-index; sources: release, lane and project records. Do not edit. -->
| Release | Lanes |
| --- | --- |
| [Consolidate Otto around one neutral core](architecture-consolidation.md) (active) | [architecture-consolidation](architecture-consolidation/briefs/architecture-consolidation.md) (active) |
| [Dispatch mechanism](dispatch-mechanism.md) (active) | [Boards and hosts](dispatch-mechanism/briefs/boards-and-hosts.md) (active) · [Transitions and dispatch](dispatch-mechanism/briefs/transitions-and-dispatch.md) (active) |
| [Extend an organisation with packs](extensions.md) (active) | [Cost accounting](extensions/briefs/accounting.md) (draft) · [Pack integration](extensions/briefs/pack-integration.md) (active) |
| [Managed workers](managed-workers.md) (active) | [Fleet operations](managed-workers/briefs/fleet-operations.md) (active) |
| [Keep work moving across hosts](operational-control.md) (draft) | No lanes declared |
| [Organisations from Otto](organisations.md) (active) | [Multi-repo delivery](organisations/briefs/multi-repo-delivery.md) (closed) · [Runtime and allocation](organisations/briefs/runtime-and-allocation.md) (running) · [Templates](organisations/briefs/templates.md) (paused) · [Workspace practices](organisations/briefs/workspace-practices.md) (queued) · [Pilot standing brief — WR-8 board-to-machine wake](organisations/briefs/wr-pilot.md) (draft) |
| [Reliability](reliability.md) (active) | [Reliability](reliability/briefs/reliability.md) (active) |
| [Complete workspace delivery](workspace-delivery.md) (done) | [Workspace delivery](workspace-delivery/briefs/workspace-delivery.md) (done) |
| [Run a workspace independently](workspace-independence.md) (draft) | [Workspace portability](workspace-independence/briefs/workspace-portability.md) (draft) |

**No lane declared** · [Action-first role check-ins](../projects/action-first-role-checkins/plan.md) (queued) · [Actor agenda](../projects/actor-agenda/plan.md) (queued) · [Adopt the workspace delivery release in astrid-dev](../projects/astrid-dev-adoption/plan.md) (queued) · [Backstop empirical loop](../projects/backstop-empirical-loop/plan.md) (active) · [GitHub identity consolidation](../projects/github-identity-consolidation/plan.md) (queued) · [Guided organisation design](../projects/guided-organisation-design/plan.md) (queued) · [Live improvement loop](../projects/live-improvement-loop/plan.md) (active) · [Operational issues](../projects/operational-issues/plan.md) (queued) · [Otto Controller](../projects/otto-controller/plan.md) (queued) · [Pluggable CLI executors](../projects/pluggable-cli-executors/plan.md) (queued) · [Unified pulse escalation and reliability](../projects/pulse-escalation-and-reliability/plan.md) (queued) · [Pulse resolutions](../projects/pulse-resolutions/plan.md) (queued) · [Pluggable measurement for &#96;otto pulse&#96;](../projects/pulse-units/plan.md) (queued) · [Stateless role jobs](../projects/stateless-role-jobs/plan.md) (queued) · [Unified pulse and task events](../projects/unified-pulse-and-task-events/plan.md) (queued) · [Workspace management](../projects/workspace-management/plan.md) (active)
<!-- block:delivery-map:end -->

## Current lanes

**Handoffs reviewed on 20 December 2026.** A lane can have no ready cards. Check the named brief for the actual holder and the board for current readiness before dispatch.

| Release | Lane and board | Next handoff to check |
| --- | --- | --- |
| [Dispatch](dispatch-mechanism.md#timeline) | [Transitions and dispatch](dispatch-mechanism/briefs/transitions-and-dispatch.md) · [#175](https://github.com/banodoco/otto/issues/175) | Otto build rows landed. Track the remaining Astrid rows with its Lead. Separate live migration from independent cards. |
| Dispatch | [Boards and hosts](dispatch-mechanism/briefs/boards-and-hosts.md) · [#176](https://github.com/banodoco/otto/issues/176) | Keep the communication review with this lane. Separate its readiness from package decisions and the SW-9 handoff for HB-9. |
| [Organisations](organisations.md#timeline) | [Templates](organisations/briefs/templates.md) · [#133](https://github.com/banodoco/otto/issues/133) | Finish R1 repairs and candidate rehearsals for T1. Structured sense-checks stays third. |
| Organisations | [Workspace practices](organisations/briefs/workspace-practices.md) · [#1237](https://github.com/banodoco/otto/issues/1237) | Queued for deployment under the [start decision](https://github.com/banodoco/otto/issues/174#issuecomment-8208927328). Verify the [start conditions](organisations/briefs/workspace-practices.md#run-start-and-limits) before any dispatch. |
| Organisations | [Runtime and allocation](organisations/briefs/runtime-and-allocation.md) · [#590](https://github.com/banodoco/otto/issues/590) | Match executor outcomes to the worker lifecycle and consume the shared repository and schedule readers. Check the actual integration base. |
| [Reliability](reliability.md) | [Reliability](reliability/briefs/reliability.md) · [#1243](https://github.com/banodoco/otto/issues/1243) | Direct development with [Astrid 154](https://github.com/banodoco/astrid-dev/pull/6630). Verify the paired evidence before handing a task to automated dispatch. |
| [Managed workers](managed-workers.md#timeline) | [Fleet operations](managed-workers/briefs/fleet-operations.md) · [#422](https://github.com/banodoco/otto/issues/422) | Check Cloud controller readiness and review capacity before claiming a slot. Keep cloud qualification separate from offline work. |

[Multi-repo delivery](organisations/briefs/multi-repo-delivery.md) closed after MR-1 through MR-6 landed. [Workspace delivery](workspace-delivery.md) closed at v0.4.0. The Lead's [live improvement loop](../projects/live-improvement-loop/plan.md) supplies fixes across releases without becoming a second owner of their tasks.

## Proposed releases

The [strategy](../strategy.md#release-sequencing-and-gating-rules) explains why these can overlap. Each draft's Timeline names the evidence to bring to an opening decision. These are proposals outside the approved release order. No dates, version numbers or holders are assigned.

| Draft | Proposed grouping | First decision and what can proceed separately |
| --- | --- | --- |
| [Operational control](operational-control.md#timeline) | Work visibility and Controller | Review the three pending records and their owner decisions. Pulse and agenda can use fixtures while the controller proves safe local recovery. |
| [Extensions](extensions.md#timeline) | [Pack integration](extensions/briefs/pack-integration.md) and [Cost accounting](extensions/briefs/accounting.md) | Decide local accounting scope independently of Templates. Pack work needs the repaired template contract and closes both `R1` correction handoffs first. Run it in **Stage A** (compose, trust, tools, accounting fixtures) then **Stage B** (Semantic PRs, Desloppify, adoption), each with its own review; combine the two for a Hub rehearsal before considering adoption. |
| [Workspace independence](workspace-independence.md#timeline) | [Workspace portability](workspace-independence/briefs/workspace-portability.md) | Compare environment evidence during the clean-install proof. Only take up independent templates after SW-10. |
| [Architecture consolidation](architecture-consolidation.md#timeline) | [Architecture consolidation](architecture-consolidation/briefs/architecture-consolidation.md): one neutral core across five projects | The six `RS0` forks are ruled (22 December 2026) and **`PK-S`** (`RS1` + `PK-3` + `PK-4a` + `PK-5a`/`PK-5b`) is the single pack resolution and composition path. P1-7 can start at opening (`P1-0` is waived/superseded — `integrations/issue-channel/` stays in-repo); P1 is 9/12 done on `main` and the rest waits for file custody after `T1`. |

## Package dependencies

Arrows show prerequisites. D1, D2 and T1 name package milestones. The owner chooses each version and authorizes publication of the exact qualified candidate. Each consumer separately authorizes its own switch.

```mermaid
flowchart TD
    core["Transitions, boards and shapes reviewed"] --> D1["D1 · Shared commands and records"]
    dispatch["Dispatch reviewed and proved in Otto dev"] --> D2["D2 · Task dispatch"]
    D2 --> TD5b["TD-5b · Astrid dispatch families"]
    contracts["Template contracts and repairs"] --> SW7["SW-7 · Prepare guidance"]
    contracts --> TM2["TM-2 · Prepare catalogue"]
    shapesR["Shapes R resolved"] --> TM2
    shapesR --> core
    D1 --> shared["Template integration and inheritance"]
    SW7 --> shared
    TM2 --> shared
    custody["TD-3 custody on main"] --> software["SW-8 · Stage Otto dev"]
    shared --> software
    D1 --> shapes["DS-9 · Marketing adopts shapes"]
    shapes --> marketing["TM-7 · Stage Marketing template"]
    shared --> marketing
    software --> T1["T1 · Both templates reviewed and qualified"]
    marketing --> T1
    T1 --> SW9["SW-9 · Astrid release and lane adoption"]
    SW9 --> HB9["HB-9 · Astrid boards and health"]
    T1 --> fresh["SW-10 · Fresh development workspace"]
    fresh -.-> localmodels["Proposed · Independent local templates and forks"]
    T1 --> switches["Otto dev and Marketing template switches"]
```

- **[D1 and D2](dispatch-mechanism.md#package-milestones) have distinct proofs.** D1 needs final reviews for declared transitions, agent hosts and boards, and declared workspace shapes. D2 needs the integrated dispatch review followed by TD-5a in Otto dev. Both lanes build on the [shared work landed on main](dispatch-mechanism.md#joins-between-lanes).
- **[Software work](../projects/software-development-template/tasks.md) can overlap D2 preparation.** SW-7 guidance and TM-2 catalogue preparation can overlap before D1 under the [lane conditions](organisations/briefs/templates.md#projects-and-order). SW-2 needs both inheritance and generated guidance (TM-4 and TM-5), the shapes review, DT-2, DT-3a/b/c and TD-3 on main. Verify each selected capability in the installed package. The [programmatic dispatcher draft #304](https://github.com/banodoco/otto/pull/304) is a separate proposal.
- **[T1](organisations.md#package-milestones) needs both candidate rehearsals and both final reviews.** The Marketing owner first adopts the released shapes through [DS-9](../projects/declared-workspace-shapes/tasks.md). [TM-7](../projects/organisation-templates/tasks.md) then stages the template on a disposable copy. SW-8 rehearses Otto dev without its delivery adapter. Only the later fresh Marketing rehearsal (TM-8) is first to slip under the [release priorities](organisations.md#cut-line).

## Consumer decisions

**Astrid** takes AD-2a, AD-RC, AD-2b, AD-3 and AD-G through its own releases starting with [Release 18](https://github.com/banodoco/astrid-dev/blob/main/releases/18.md#rulings). Reconcile the [adoption inventory](../projects/astrid-dev-adoption/plan.md#sequence-and-readiness) against the receiving workspace's [current pin](https://github.com/banodoco/astrid-dev/blob/main/otto.toml) and [switch rules](https://github.com/banodoco/astrid-dev/blob/main/env/otto-adoption.md#when-to-switch) at the cut. Each [command family](dispatch-mechanism.md#adoption) needs its owner's landing ruling, at least a full day of shadow comparisons, resolved differences and a tested revert. TD-5b follows D2. Astrid adopts the release and lane workflow once through SW-9 after T1, incorporating AD-4. HB-9 also needs the SW-9 handoff receipt.

**After T1** the Otto dev and Marketing owners control their live pins. SW-10 can run independently of Astrid's switch on a supported HB-3 host. A fresh actor must reach publication and carry work into the next release using only the installed workflow. SW-11 follows when the owner names the next development workspace.

## Beyond the current releases

[Managed workers](managed-workers.md) now runs alongside the original programme. Its M1–M3 proofs qualify worker behaviour independently of the D1, D2 and T1 package milestones. The former environment and independent-template proposals now share a [draft](workspace-independence.md). The [technical philosophy](../technical-philosophy.md) binds Architecture consolidation only. Other releases consult it at sense-check and never wait for it to open.

- **Workspace management.** The [22 December reset](../projects/workspace-management/inputs.md#planning-evidence) reopens time on existing records and the read-only handoff to Hub and a first consumer. The wider programme was deferred on 8 December. The project remains outside any release.
- **Still deferred by the owner from 8 December.** Revisit [guided organisation design](../projects/guided-organisation-design/plan.md) and [external template distribution (TM-6)](../projects/organisation-templates/tasks.md) when there are more than about three workspaces.

## Coordination

The owner starts releases and decides changes to release scope. Follow the [development routing decision](https://github.com/banodoco/otto/issues/174#issuecomment-7662313857) and verify the installed controller and custody for fresh ordinary author assignments. The host trial does not qualify D2 or change review budgets. The Lead can reorder work within scope. The 9 December limit of six concurrent ChatGPT sessions applies across Otto and Astrid, with staggered slots. The dispatch lanes' launch records are [#186](https://github.com/banodoco/otto/pull/186) and [#187](https://github.com/banodoco/otto/pull/187).

Start with the release master, then its lane brief and the [project pack](../projects/README.md). Task progress lives in each project's `tasks.md`. This index maps the sequence. Release records use lowercase slug filenames. Keep only lane briefs in `briefs/` and supporting material in `references/` or `evidence/`.
