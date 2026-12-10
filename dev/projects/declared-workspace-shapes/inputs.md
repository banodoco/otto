# Inputs — Declared workspace shapes

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Requested on 5 December 2026 in a planning session. The request was to create this project, supersede the queued projects it replaces, link the issues it tackles, and include issues as general records that Marketing can use for ideas and critiques. Adoption in Astrid Marketing and astrid-dev is required, carried over from both superseded projects.

**Prior art:**
- The [record-model proposal folder](../../proposals/record-model/design.md).
- The [declarative modelling adapter audit](../declarative-workspace-modelling/adapter-audit.md).
- The [milestones and calendar plan](../milestones-calendar/plan.md).
- Issues #39, #40, #42, #45, #100, #105 and #107.
- The 4 December design notes on those issues.
- Otto already reads bold header fields (`otto/records.py` `_header_fields`), `## Relationships` tables, leading-token task IDs (`read_task_rows`) and keyed rows (`_row_effect`). It already registers workspace checks, views, records and transitions from a module.

**Approach:** Declarations over the existing graph, checks and view writers (see [plan](plan.md#outcome-and-scope)). DS-1 tests it as a working prototype against real consumer data.

**Challenge:** Two independent sense checks by Codex Astra:
- the [first](../../proposals/record-model/evidence/sense-check.md), with [dispositions](../../proposals/record-model/dispositions.md);
- the [second](../../proposals/record-model/evidence/sense-check-2.md).

The second's findings 1–9 become DS-1 fixtures. RS1 reviews the prototype.

**Proof and limits:**
- Parity in disposable copies, with the pinned and candidate implementations run independently.
- Behaviour through ordinary commands.
- Deleted consumer code, new Otto code and remaining local policy counted separately.

No claim about live sends, consent or concurrency.

**Review rounds:** RS1 and R, one round each (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

**Run start:** running since 10 December 2026, under the [boards-and-hosts lane brief](../../releases/dispatch-mechanism/briefs/boards-and-hosts.md) of the [dispatch mechanism release](../../releases/dispatch-mechanism.md), on the owner's launch message. Accountable: `boards-hosts-manager` (board [#130](https://github.com/banodoco/otto/issues/130); run-start link [lane brief](../../releases/dispatch-mechanism/briefs/boards-and-hosts.md)); advisor: `boards-hosts-orchestrator`, session `omp-local-boards-hosts-orchestrator-20261210`.

## Owner decisions

- [x] **D1 — When DS-1 starts:** Now, as a read-only prototype in disposable copies; the package release still follows M2. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").
- [x] **D2 — Marketing's approval rules:** A named local check, kept visibly Marketing's. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").
- [x] **D3 — Issues as references:** References only, with no live fetch; revisit with contribution automation's intake. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

## Source identities

**Planning snapshot, not migration bases:**
- Otto `main` `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`.
- Otto v0.3.0 `2c444949cf8a691431345c2199ca7df08ca8b65c`, the pin of both consumers.
- astrid-dev `fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7`.
- Astrid Marketing `d81275ff9def01aa452aaada0af783d49b2ea294`.
- The AD-1 inventory at `a8af9d2edd399693c37a663db7c0c36203630157`.

Recheck every identity, active run and pin at dispatch.

## References

- [Superseded: declarative workspace modelling](../declarative-workspace-modelling/plan.md).
- [Superseded: milestones and calendar](../milestones-calendar/plan.md), [board #100](https://github.com/banodoco/otto/issues/100).
- Consumers: [declared transitions](../declared-transitions/plan.md) and [guided organisation design](../guided-organisation-design/plan.md).
- [astrid-dev adoption](../astrid-dev-adoption/plan.md).
