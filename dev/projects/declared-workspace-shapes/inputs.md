# Inputs — Declared workspace shapes

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Template integration after [#1227](https://github.com/banodoco/otto/pull/1227).** The [study probe](../workspace-operating-practices/inputs.md#validation-baseline) isolated a gap in where declarations apply. Reuse the same validators through [scoped requirements](plan.md#requirements-inside-a-template). Keep the [archived board's custody](https://github.com/banodoco/otto/issues/130#issuecomment-8009441305), [paused lane](../../releases/dispatch-mechanism/briefs/boards-and-hosts.md) and receiver approvals. Recheck the pin and lane decisions at handoff. This amendment gives no permission to start DS-12.3 or change a receiver.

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

**RS1 round 1 (10 December 2026):** [HOLD](https://github.com/banodoco/otto/issues/130#issuecomment-7577417683), with three blocking and four nonblocking findings; [report](https://github.com/banodoco/otto/blob/9d5d9cb2d90b6adfec8503e2568d2eba5cee509b/dev/projects/declared-workspace-shapes/evidence/rs1-round-1.md). Route S ran at actual Extra High because the account's Pro option was usage-limit locked ([launch record](https://github.com/banodoco/otto/issues/130#issuecomment-7577315592)). RS1 is consumed 1 of 1; there is no second round. Dispositions (boards-hosts-manager, 10 December 2026): all seven findings are accepted and kept as bounded contract/card-amendment rows; none declined, deferred or needing an owner ruling. RS1.1 gates DS-2/DS-3/DS-4a, RS1.2 gates DS-2, and RS1.3 gates DS-2/DS-4a. RS1.4 follows DS-2/DS-3 and gates DS-5/DS-7; RS1.5 records interface and symbol ownership before DS-2/DS-3/DS-4a/DS-5/DS-6; RS1.6 gates DS-8/DS-9/DS-10; RS1.7 follows DS-2 and gates DS-3. No finding changes consumer source, a package pin, live-fetch prohibition D3, release scope or authority. DS-1's prototype and evidence remain immutable; its 69/69 dispatcher proof and four merged-head checks stand. The reviewer executed no prototype and reported static contract/coverage judgments, not runtime failures. R is consumed 1 of 1.

**R round 1 (12 December 2026):** [HOLD](https://github.com/banodoco/otto/issues/130#issuecomment-7644417970), R is consumed 1 of 1 (reservation receipt `32f50c163be1747013937bcb8d8e6aaba217263bbab815ec`, reviewer `ds-r-reviewer-20261212a`, chat https://chatgpt.com/c/6b1ccc30-afac-83eb-b069-b572e90e843a; route S attempted Pro then Extra High, both usage-limit locked — reviewer ran at actual High and stated so). Exact package identity: head `58002f9d13792b89192cd545d6abc9806d972801`, tree `134e5db8144cad464a178377ef443e53dde08329`, distribution `banodoco-otto` version 0.4.0, base `737ceadf7a0b139d3eed51942d23de548d83f7f8`. Dispositions (boards-hosts-manager, 12 December 2026): all four findings kept as rows R1.1-R1.4; none declined. R1.1 (DS-5 17-view Marketing parity evidence) and R1.2 (131 actual frozen memberships parity) are bounded route-N evidence runs in disposable copies; R1.3 (release version identity vs existing v0.4.0 tag) is route X owner/Lead coordination with no publication by dispatcher; R1.4 (project shallow DS-8a baseline fetch consistency) is non-blocking for main (slice already has the fix and green hosted runs) and kept for exact-project-venue reproducibility. No successor review round (1 of 1); no release or adoption on this verdict. Reviewer launch record: #130/7644364679; verdict binding via review_budget (HOLD, report https://github.com/banodoco/otto/issues/130#issuecomment-7644417970).

**R1.1/R1.2/R1.4 closures (12 December 2026):** R1.1 closed by actual-witness 17/17 byte parity (evidence/r1-1.md, dispatcher rerun #130/7646124577); R1.2 closed by exact 131-tuple parity (evidence/r1-2.md, #579 at releases/16.md:153); R1.4 closed by shallow baseline fetch ported to the project test file with project baseline a98b7b77 preserved and shallow full discovery 1170 OK (#130/7645718989). R1.3 remains open pending shared D1 candidate identity repeat (version alignment merged c05ae93).

**R1.3 closure (13 December 2026):** proved on the shared D1 candidate (Lead proof https://github.com/banodoco/otto/issues/176#issuecomment-7664256192: candidate `0045114a` tree `0a1999f0`, wheel SHA-256 f546d4897389a7908b183a6f5e77061bc0a975246a3202fc72b94c73cc55c04d, RECORD 4003a1b3edf2c486acb0335f344cbb3ea8a0fd7821c919656aecdcc12d13b55c, installed RECORD 96f9c6e69b713a3b969f2b6010844d913b3a41f8ea4a7be58a168626928345b9; tag v0.5.0 absent, v0.4.0 unchanged; no full-suite or release claim). Recorded by dispatcher per orchestrator GO #130/7664265194; shapes-side alignment itself merged at `c05ae93`.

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
