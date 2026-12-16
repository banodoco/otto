# Development releases

**First make dispatch reliable, then make the workflow reusable.** Astrid's Release 17 exposed where agents lose custody, miss a handoff or accept stale evidence. Otto needs to prove the shared commands in its own lanes. A fresh team should then be able to choose the software template and take a project through publication without an Astrid checkout.

## Release order

The owner set this order on 8 December 2026, superseding 6 December. The stages overlap where their prerequisites allow. The [Lead board #174](https://github.com/banodoco/otto/issues/174) coordinates both active Otto releases following the [11 December transfer](https://github.com/banodoco/otto/issues/174#issuecomment-7633564116).

| Stage | Priority and state | Where to follow it |
| --- | --- | --- |
| 1 · [Workspace delivery](workspace-delivery.md) | **Closed.** M2 shipped as Otto v0.4.0. RD-7 landed and final qualification passed. | [Delivery lane](workspace-delivery/briefs/workspace-delivery.md) · [#56](https://github.com/banodoco/otto/issues/56) |
| 2 · [Dispatch mechanism](dispatch-mechanism.md) | **Active.** Two lanes work in parallel on guarded commands, reliable boards and task custody. Prove the first Astrid command family can switch safely. | [Transitions and dispatch](dispatch-mechanism/briefs/transitions-and-dispatch.md) · [#175](https://github.com/banodoco/otto/issues/175) and [Boards and hosts](dispatch-mechanism/briefs/boards-and-hosts.md) · [#176](https://github.com/banodoco/otto/issues/176) |
| 3 · [astrid-dev adoption](../projects/astrid-dev-adoption/plan.md) | **Inside Astrid releases from Release 18.** Foundation and contribution work can proceed while Otto prepares later packages. Each command family has its own switch. | Astrid's own PRs and [family adoption decision #168](https://github.com/banodoco/otto/issues/168) |
| 4 · [Organisations from Otto](organisations.md) | **Contracts prepared.** TM-1 and SW-1 ran in parallel. Both review rounds are recorded and the two TM findings repaired. Prepare SW-7 independently and TM-2 after Shapes R. Integration waits for D1 and the [required work on main](organisations.md#joins-with-the-dispatch-mechanism). | [Templates lane](organisations/briefs/templates.md) · [#133](https://github.com/banodoco/otto/issues/133) |

[Validation](../projects/change-aware-validation/tasks.md) retains CI-5S and CI-5T in its backlog. [Software development](../projects/software-development-template/tasks.md) owns the remaining guidance and Otto dev transfer in SW-7 and SW-8.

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

**Astrid** takes AD-2a, AD-RC, AD-2b, AD-3 and AD-G through its own releases starting with Release 18. Each [command family](dispatch-mechanism.md#adoption) needs its owner's landing ruling, at least a full day of shadow comparisons, resolved differences and a tested revert. TD-5b follows D2. Astrid adopts the release and lane workflow once through SW-9 after T1, incorporating AD-4. HB-9 also needs the SW-9 handoff receipt.

**After T1** the Otto dev and Marketing owners control their live pins. SW-10 can run independently of Astrid's switch on a supported HB-3 host. A fresh actor must reach publication and carry work into the next release using only the installed workflow. SW-11 follows when the owner names the next development workspace.

## Beyond the current releases

- **[Managed workers](managed-workers.md)** has one queued [fleet operations lane](managed-workers/briefs/fleet-operations.md) for recoverable issue-driven work. Start with a two-worker Astrid rehearsal and repeat in Otto dev. Unscheduled. No change to release order, current capacity or consumer decisions.

- **[Workspace environments](../projects/workspace-environments/plan.md)** is a proposed follow-up for the next Templates planning pass. Compare HB-3/4/6, TM-4/5 and SW-7/8 evidence with the fresh SW-10 run when available. Resolve any remaining gaps in machine preparation separately. This adds no dependency to D1, D2, T1 or Astrid's rollout. See the [consumer split](../projects/astrid-dev-adoption/plan.md#environment-handoff).
- **Proposed after the shared template is proven.** [Independent organisation templates](../projects/independent-organisation-templates/plan.md) would let teams author their own local model or maintain a fork independently. This work has no release assignment and does not gate T1.
- **Deferred by the owner on 8 December.** Revisit [workspace management](../projects/workspace-management/plan.md), [guided organisation design](../projects/guided-organisation-design/plan.md) and [external template distribution (TM-6)](../projects/organisation-templates/tasks.md) when there are more than about three workspaces. All three remain outside any release.

## Coordination

The owner starts releases and decides changes to release scope. Follow the [development routing decision](https://github.com/banodoco/otto/issues/174#issuecomment-7662313857) and verify the installed controller and custody for fresh ordinary author assignments. The host trial does not qualify D2 or change review budgets. The Lead can reorder work within scope. The 9 December limit of six concurrent ChatGPT sessions applies across Otto and Astrid, with staggered slots. The dispatch lanes' launch records are [#186](https://github.com/banodoco/otto/pull/186) and [#187](https://github.com/banodoco/otto/pull/187).

Start with the release master, then its lane brief and the [project pack](../projects/README.md). Task progress lives in each project's `tasks.md`. This index maps the sequence. Release records use lowercase slug filenames. Keep only lane briefs in `briefs/` and supporting material in `references/` or `evidence/`.
