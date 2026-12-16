# Inputs — Software development template

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Split on 5 December 2026 from [organisation templates](../organisation-templates/plan.md) in a planning session. The owner plans several development workspaces based on the astrid-dev way of working, Otto included, and wants them to run from Otto alone.

**Prior art:**
- The [Otto-only organisation design](../../proposals/otto-only-organisation/design.md).
- In astrid-dev at `01f781b`:
  - Plan 117's transitions;
  - its release scripts and workstreams.
- The [AD-1 inventory](https://github.com/banodoco/otto/tree/a8af9d2edd399693c37a663db7c0c36203630157/dev/projects/astrid-dev-adoption/evidence).
- Release-lane delivery at `b9ca15f`: `otto/delivery.py`, `dev/delivery.py`, `RELEASING.md`.
- Contribution automation's read-only auto-merge.

**Approach:**
- declarations, guidance and settings over Otto mechanism;
- the trimming rule keeps only what both Otto dev and astrid-dev use.

**Challenge:** Codex Astra's independent map and sense check of the design (`../../proposals/otto-only-organisation/evidence/`).

**Proof and limits:**
- the clean-room rehearsal;
- Otto dev and astrid-dev receipts.

No claim about product qualification.

**Review rounds:** RS1 and R, one round each (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

**R round 1 (15 December 2026):** [HOLD](https://github.com/banodoco/otto/issues/135#issuecomment-7738818207), nine blocking findings R1.1-R1.9; [report](https://github.com/banodoco/otto/issues/135#issuecomment-7738818207). R is consumed 1 of 1; there is no second round. Dispositions (templates-orchestrator, 15 December 2026): findings recorded as R1.1-R1.9 above for correction and focused proof in dependency order; unresolved decisions escalated to the Lead under the review workstream. This verdict grants no publication or adoption authority; SW-9 follows this review per the owner ruling.

**RS1 round 1 (12 December 2026):** [ACCEPT](https://github.com/banodoco/otto/issues/135#issuecomment-7641613050); [report](https://github.com/banodoco/otto/blob/e56499fb145a3763dc7e2061510ee82a21147ccf/dev/projects/software-development-template/evidence/rs1-round-1.md). RS1 is consumed 1 of 1; there is no second round. Dispositions (templates-orchestrator, 12 December 2026): accepted as published, no correction rows; the report's non-blocking citation and wording notes stand recorded there for any later correction card.

**Run start:** The owner opened the [templates lane](../../releases/organisations/briefs/templates.md) of the [organisations release](../../releases/organisations.md) on 11 December 2026 for contract work. `templates-orchestrator` coordinates on [#133](https://github.com/banodoco/otto/issues/133) and gives each task its own `GO`. `templates-dispatcher` runs this project on [#135](https://github.com/banodoco/otto/issues/135) from `project/software-development-template`. The Lead coordinates on [#174](https://github.com/banodoco/otto/issues/174). The first assignment is SW-1. Worker custody starts with its actual reservation.

## Owner decisions

- [x] **O1 — Auto-merge:** Otto ships it as a configured effect, after proof on a disposable venue. Decided 5 December 2026.
- [x] **D1 — Declared transitions' ruling against shipping astrid-dev's commands as defaults:** Leave the ruling; the lifecycle commands ship in this template, and DT-8 keeps only astrid-dev's local command families. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

**12 December 2026 · Owner decision on active plans.** The owner accepted a shared amendment procedure and difficulty rubric plus the narrower SW-7, SW-8 and SW-10 proofs in the Otto Lead planning session. The planning challenge identified an unnecessary SW-7 wait for TM-5. Use existing guidance first and exercise the joined behaviour at SW-8. Preserve all assignments, review counts and release joins. See [TM-5’s decision](../organisation-templates/inputs.md#owner-decisions).

The [missed sibling grant](https://github.com/banodoco/otto/issues/175#issuecomment-7655836904) motivates the rehearsal. [Astrid’s card check](https://github.com/banodoco/astrid-dev/blob/96a29ac969e33f146c0cb668ed336f56d2a5e471/agent/shared/workstreams/sense-check.md#card-check) and [active claim path](https://github.com/banodoco/astrid-dev/blob/96a29ac969e33f146c0cb668ed336f56d2a5e471/scripts/otto_dev.py#L2170-L2194) show why changed assumptions need a fresh card check even when the holder stays the same.

## Design direction

Improve and exercise the shared development workflow in Otto first. Downstream adoption is a consumer choice. Custom roles and procedures are legitimate. The owner requested this direction on 12 December 2026. See the [strategy](../../strategy.md). Existing release gates, completed evidence, review budgets and consumer permissions stand.

## Source identities

**Planning snapshot, not migration bases:**
- Otto `main` `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`;
- release-lane delivery branch `b9ca15f`;
- astrid-dev `01f781b`.

Before dispatch, pin the exact current sources and check dependencies and permitted edits against the code. Record the inputs used in the contract. The dispatcher uses Codex Astra for S and X tasks and the declared reviewers, and Meta Muse Ember only for N tasks. Only RS1 and R have review rounds. The lane brief governs reservations, recovery and owner decisions.

## References

- [Design](../../proposals/otto-only-organisation/design.md).
- [Organisation templates](../organisation-templates/plan.md), [agent hosts and boards](../agent-hosts-and-boards/plan.md), [workspace management](../workspace-management/plan.md).
- [astrid-dev adoption](../astrid-dev-adoption/plan.md).
