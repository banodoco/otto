# Inputs — <project name>

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

A compact record for a **new project's** decision. Bugs and small fixes use their issue/PR evidence instead. The [planning workstream](../../agent/shared/workstreams/plan.md) describes when a deeper independent review is worthwhile. For a draft, use **Pending — why. Next: action**; do not invent a source or approval.

**Scope decision:** Pending — The owner has not selected an end state. Next: present meaningful alternatives and record the actual decision.

**Prior art:** Pending — Relevant implementations and prior plans have not been inspected. Next: trace current behavior. Could [existing open source](../../agent/shared/workstreams/plan.md#find-reusable-open-source) supply a meaningful part? If so, search and cite the source, revision, reuse limits and next proof. Record useful negative findings.

**Approach:** Pending — Reuse, an existing pack, a new pack, a core change or doing less has not been selected. Next: compare alternatives and identify the smallest complete approach.

**Challenge:** Pending — The open question is unclear. Next: choose the depth and capability, link the independent verdict when required or explain why a separate critique adds little.

**Proof and limits:** Pending — Acceptance evidence and supported contexts are not yet known. Next: specify observable results, meaningful failure cases and unresolved assumptions.

**Review rounds:** Pending — None for a simple, bounded project; otherwise recommend a number and say why ([guide](../../agent/shared/run-contract.md#review-and-promotion-boundaries)); name each review stop and what it protects, because a route label adds no review; the plan's manager runs them by the [review workstream](../../agent/roles/manager/review.md). Next: the owner confirms.

**Run start:** Pending — No run is authorized. Next: when the owner starts a run outside a lane, record these fields once in this line:

- **Go:** the owner's words, date and link to where they were given.
- **Covers:** phase or task IDs.
- **Plan SHA:** the astrid-dev commit the run starts from.
- **Accountable:** session ID, manager route, permission mode and a one-line reason ([who answers](../../agent/shared/run-contract.md#who-answers-for-a-run)).
- **Workers:** Codex or Claude, and the account check from [start-session step 11](../../agent/shared/workstreams/start-session.md#procedure).
- **Release and landing:** per repository, the release branch and plan branch, or the [landing rule for repositories without release branches](../../agent/shared/pipeline.md#branches-and-pull-requests); or `astrid-dev-only`.
- **May do alone:** what the run may do without asking.
- **Needs the owner:** what still needs the owner's go.
- **Advisor:** session ID or none.
- **Check-ins:** Hourly, 60 min; additions: none; until <end condition> ([check-in](../../agent/shared/workstreams/check-in.md)).

In a [lane](../../agent/shared/glossary.md), write only the pointer form instead: `**Run start:** Lane <lane>: the brief records the owner's go, authority and limits.`, with `<lane>` a relative link to the lane brief; the same **Check-ins:** field follows the pointer.

## Owner decisions

Inherits every rung above ([brief ladder](../../agent/shared/workstreams/release.md#keep-the-releases-records)); write only what this plan adds or narrows.

Record plan rulings in the [ruling format](../../agent/shared/run-contract.md#coordination-boards-and-check-ins). Number each decision the owner must make (`D1`, `D2`, …) with the options, your recommendation, and the [default and the date it applies](../../agent/shared/workstreams/flags.md#raising-a-flag); when decided, rewrite it as a ruling-format bullet. If there are none, write `None` and keep the heading.

## Source identities

Before code work, record the actual repository/ref/SHA, retained changes, base versus donors, and intended integration destination: for a plan in Release 14 or later, its plan branch in each repository it changes ([branches](../../agent/shared/pipeline.md#branches-and-pull-requests)). Never guess or confuse historical snapshots with the current source.

## References

Link supporting research, reviewer notes or the owner's decision when readers need the detail. Keep credentials, private logs and machine-specific data out of this pack.
