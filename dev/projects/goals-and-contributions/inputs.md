# Inputs — Goals and contributions across workspaces

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 28 December 2026 the owner requested a project for a general implementation, refined from use. This records the proposal. The design, delivery budget, placement and rollout are undecided.

**Prior art:** The [dated work contract](../../../docs/dated-work-contract.md) already distinguishes subjects, occurrences and responses. [Task events](../../../otto/task_events.py) preserve changes to a plan. The [time snapshot](../../../docs/time-snapshots.md) carries declared milestones. A checked row or current holder alone cannot establish who delivered which version last week. [Workspace management](../workspace-management/tasks.md) retains WM-2 history and WM-5 reference resolution.

**Approach:** First compare the existing readers against one worked example. Guidance alone may cover local goal authoring. A shared review is justified where separate readers leave the same ambiguity in different workspaces. Reuse an existing producer or request the smallest missing fact from its owner. A central copy would create another place to correct a result. Doing nothing leaves the reader to infer attribution.

**Challenge:** Before accepting a contract, use the independent `plan_judgment` route in [model routing](../../model-routing.yaml) to challenge identity, history, privacy and whether a pack earns its cost. Give the reader GC-1, the [layer boundary](../../technical-philosophy.md) and an example where a simpler local rule works. Record numbered findings, dispositions and unresolved assumptions here. No routed verdict yet.

**Taste / UX check:** At the first sample review, ask a fresh `T` reader to identify the contributor, approver, unmet goal and coverage gap without reading a schema. Revise any wording that suggests an unearned completion. Pending.

**Proof and limits:** Use synthetic records with explicit actor and audience grants, two local naming systems and a fixed clock. Test both a current reconstruction and what was knowable at a historical cutoff. A fixture cannot establish adoption or permission in a real workspace.

**Review rounds:** Propose one independent RS1 round on the contract and one final R round on the integrated example. No rounds allocated. [Registration](https://github.com/banodoco/otto/pull/1045) covers queued planning only. Record the agreed stops in trusted policy before dispatch.

**Run start:** Pending. No delivery holder, assignment, live data access, release placement, consumer change or launch authorised.

**Phase:** planning

## Advisory read on 28 December 2026

A fresh reader challenged the draft before registration of the project files. The [example](plan.md#first-useful-case) and [tasks](tasks.md) now reflect these findings. The routed checks above remain pending.

1. E belongs to the editor. Give the producer a separate decision on E-v1 and leave the logger unknown without evidence.
2. A next-actor grant cannot answer a past-performer question. Require separate authority for additional shared fields and test revocation on refresh.
3. Try existing pipelines and task ranks first. Count results independently of graph paths.
4. Freeze interfaces and file ownership before parallel work. Refer missing facts to their existing producers.
5. Give assignment, acceptance, delivery, project completion and goal achievement distinct proof. Preserve earlier evidence after a reopen.

**Local check:** A disposable copy using `tests/test_dated_work.py` at the planning baseline verified A → C → E and a separate review F of E-v1. The editor completed E at 17:00 UTC on 17 January 2027, recorded at 08:00 on the 18th. E was incomplete at Sunday’s cutoff. The producer’s F decision at 10:00 on the 18th left D and G open. An approval on ordinary task E and a producer completion of E were rejected. A separate agreement to take E still needs its own evidence. This checks local feasibility only. The cross-workspace comparison remains queued.

## Questions to test

| Question | Smallest candidate | What would change the recommendation? |
| --- | --- | --- |
| Can a goal have a date and rank without a second plan? | Declare optional fields on the local goal, use its existing timed outcomes and link projects by stable key. | If declarations alone suffice in both examples, publish a recipe. A missing shared operation needs its own failing case. |
| Can a person see their contribution after a handoff? | Join exact assignment and result evidence by occurrence and version. Keep prior credit when a new holder accepts the next revision. | If the source cannot distinguish two attempts, show unknown and ask the source owner for the missing fact. |
| Can someone trust an empty week? | Distinguish an authorised empty selection from missing sources, missing mappings and unknown history. | If a coverage warning would disclose private work, withhold that detail and narrow the claim. |

## Learning from use

Keep an observation with its source. For a proposed change, bring a **fictional reproduction**, the decision it would change, what already works, a second use or counterexample, the smallest layer that could fix it and a check that would fail today. Update the matching question once. A repeated report of the same event supplies no new evidence.

Choose between keeping a local rule, improving guidance, proposing a reusable workflow or referring a neutral mechanism to its existing owner. Drop a candidate when current behaviour suffices. Preserve the reason. Use [the amendment procedure](../../../guidance/workstreams/amend-plan.md) for a change to scope, proof or dependencies. Keep private reflections, identities and inventories at source.

## Owner decisions

- [ ] GC-D1 — Choose the first delivery boundary. Recommend a read-only review on two synthetic workspaces, with a stop after GC-1 if guidance suffices. Alternatives are a recipe alone or deferral. No shared write path proposed.
- [ ] GC-D2 — Decide review allowance and placement before a run. Recommend the two proposed stops and no release commitment until the existing producers and their owners are confirmed.

## Source identities

Planning baseline [Otto 792258ae](https://github.com/banodoco/otto/commit/792258ae1342d97c5e2604368c2b8f7d14efae1c) in `dev/`. Recheck the accepted source, workspace pin, extension interfaces, effective grants, current holders and exact test paths at assignment. Preserve the original evidence versions.

## References

[Actor agenda](../actor-agenda/plan.md) owns current obligations. [Interoperable packs](../interoperable-packs/plan.md) owns extension mechanics. Recheck the open proposals for [workspace relationships](https://github.com/banodoco/otto/pull/914), [linked records](https://github.com/banodoco/otto/pull/919) and [project handoffs](https://github.com/banodoco/otto/pull/934) before defining new interfaces. Their existence supplies no authority or guaranteed dependency.
