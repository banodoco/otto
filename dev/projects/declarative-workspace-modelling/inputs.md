# Inputs — Declarative workspace modelling

[Plan](plan.md) · [Tasks](tasks.md) · [Issue #105](https://github.com/banodoco/otto/issues/105)

## Planning evidence

**Scope decision:** Owner, 4 December 2026, requested this project and linked issues following the Marketing setup, with concrete evidence and solution direction rather than a predetermined solution. On 4 December 2026 the owner additionally required actual implementation/adoption in Astrid Marketing and migration of Astrid-dev in this project's completion scope.

**Prior art:** [Adapter audit](adapter-audit.md). Related open issues [#39](https://github.com/banodoco/otto/issues/39), [#40](https://github.com/banodoco/otto/issues/40), [#42](https://github.com/banodoco/otto/issues/42), [#45](https://github.com/banodoco/otto/issues/45), [#105](https://github.com/banodoco/otto/issues/105). The current Marketing adapter is approximately 370 lines and supports typed edge projection, Posts parsing, local checks and views.

**Approach:** Pending — first distinguish existing capability, convenient authoring and actual missing capability. Consider alternative modelling using the current graph and template interfaces before proposing new generic code.

**Challenge:** Pending — an independent simplification critique is warranted if the proposed contract is consequential; no design selected or reviewer commissioned.

**Proof and limits:** Preserve local publication and approval semantics; demonstrate actual consumer behaviour and quantify residual custom code without optimizing for line count alone. Exact checks and migration controls to be agreed after the audit. Both populated consumers must actually adopt the released capability on main, with exact migration receipts and preserved identities, behaviour, authority and ongoing work. Coordinate overlapping migration work with foundation, release/lane delivery, guided organisation design, milestones and declared transitions.

**Review rounds:** Pending — propose after investigation.

**Run start:** Pending — queued planning only; no implementation, pin change, publication or manager launch authorized.

## Owner decisions

None needed to record this project. The exact model, API, schema, sequence, and affected migration surfaces remain open. Adoption in both named consumer repositories is required.

## Source identities

- Otto main: `c68b0e8705946a8cc6c512586ec363e2e902ed3e`.
- Astrid Marketing main: `125af29ae75d335d768ecdf91366eb780da785fa`.
- Marketing's current Otto pin: v0.3.0 at `2c444949cf8a691431345c2199ca7df08ca8b65c`. Recheck accepted source and installed release identities at dispatch, including the actual Astrid-dev baseline, active runs and pin. The historical audit snapshots are not authorized migration bases.

## References

[Foundation](../complete-workspace-foundation/plan.md) · [Milestones and calendar](../milestones-calendar/plan.md) · [Declared transitions](../declared-transitions/plan.md) · [Marketing PR #13](https://github.com/banodoco/astrid-marketing/pull/13)
