# Inputs — Milestones and unified calendar

[Plan](plan.md) · [Tasks](tasks.md) · [Project board](https://github.com/banodoco/otto/issues/100)

## Planning evidence

**Scope decision:** Owner, 4 December 2026: requested typed state on main delivery points and publishing gates, a single calendar across marketing work (not only publication), agreed the mechanism belongs in Otto generally, requested one Otto dev project including the Astrid Marketing adoption and planning changes pushed to main. No implementation run was requested.

**Prior art:** Otto's records, views, configuration and common task template exist; its current release-lane delivery and foundation projects explicitly exclude a general scheduler. Marketing v0.3.0 has a workspace adapter reading Posts and generating the publishing calendar. No existing common milestone model was found in the inspected source tree. See source identities below.

**Approach:** One generic optional model and read-only views over authoritative authored data; local Marketing projection for existing Posts and local publication gates. Prefer a small Markdown section on owning records; no independent calendar ledger, no minute-task state, no automatic dispatch. MC-1 freezes precise syntax, behavior and proof.

**Challenge:** Independent simplification critique at MC-1 and a contract review RS1 recommended because identity, dependency semantics and projection authority affect all consumers. No independent review has occurred yet.

**Proof and limits:** The completion criteria in the plan distinguish generic fixture proof, exact installed candidate proof and actual Marketing pin adoption. No live publishing, third-party integration or release/agent scheduling.

**Review rounds:** Propose one contract review round at RS1 and one integrated core review round at R, plus ordinary consumer PR review. Owner confirmation before dispatch; no rounds consumed.

**Run start:** Pending — queued planning only. No manager assigned, release membership, tag, provider call or spend authorized.

## Owner decisions

No unresolved decision is needed to record this backlog project. MC-1 will present the exact schema, review recommendation and release/consumer boundaries for owner acceptance before implementation.

## Source identities

- Otto main at planning: `6c3564277ca08a27f62fd6ff14b0d30fa4da5830` — [records](https://github.com/banodoco/otto/blob/6c3564277ca08a27f62fd6ff14b0d30fa4da5830/otto/records.py), [views](https://github.com/banodoco/otto/blob/6c3564277ca08a27f62fd6ff14b0d30fa4da5830/otto/views.py), [configuration](https://github.com/banodoco/otto/blob/6c3564277ca08a27f62fd6ff14b0d30fa4da5830/otto/config.py), [tasks template](https://github.com/banodoco/otto/blob/6c3564277ca08a27f62fd6ff14b0d30fa4da5830/templates/project/tasks.md).
- Marketing main at planning: `b252f5c9a2dd4c6510042be5bf77d53de1e74391` — [adapter](https://github.com/banodoco/astrid-marketing/blob/b252f5c9a2dd4c6510042be5bf77d53de1e74391/scripts/workspace.py), [pin](https://github.com/banodoco/astrid-marketing/blob/b252f5c9a2dd4c6510042be5bf77d53de1e74391/otto.toml), [calendar](https://github.com/banodoco/astrid-marketing/blob/b252f5c9a2dd4c6510042be5bf77d53de1e74391/views/calendar.md), [piece](https://github.com/banodoco/astrid-marketing/blob/b252f5c9a2dd4c6510042be5bf77d53de1e74391/projects/tires-01-world-build/README.md).
- Current Marketing pin v0.3.0 at `2c444949cf8a691431345c2199ca7df08ca8b65c`. Recheck actual accepted foundation, source and consumer heads at dispatch; do not assume planning SHA is the implementation base.

## References

- [Foundation](../complete-workspace-foundation/plan.md)
- [Release and lane delivery](../release-lane-delivery/plan.md)
- [Change-aware validation](../change-aware-validation/plan.md)
- [Declared transitions](../declared-transitions/plan.md) — separate guarded write/send capability, not a prerequisite for read-only milestones.
