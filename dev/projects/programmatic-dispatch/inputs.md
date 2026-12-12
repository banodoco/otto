# Inputs — Programmatic dispatch

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Accepted — the owner requested an isolated, reusable port and named the Codex parent as orchestrator on 12 December 2026.

**Prior art:** [Astrid dispatcher](https://github.com/banodoco/astrid-dev/pull/4065) orchestrates sibling plans and records worker attempts. Otto already charges shared pools, derives readiness, resolves actor bindings and reconciles reservations.

**Approach:** Add the missing execution handoff after reconciliation. Porting the whole script would import a second source of admission decisions and product-specific policy.

**Challenge:** Independent Astra analysis identified the gap between a successful send and a confirmed reservation, and the risk of competing parents using separate local directories. Bind the handoff to confirmed custody in the existing coordinator.

**Proof and limits:** Local temporary Git repositories, actual Otto allocation and fake board transport. No claims about deployed hosts or package compatibility beyond the tested revisions.

**Review rounds:** No additional formal round for this isolated prototype. The owner requested independent Astra design challenges. Consumers keep their existing declared review budgets.

**Run start:** Owner direction on 12 December 2026 to develop and test in isolation under the Codex parent. No activation or release.

## Owner decisions

None.

## Selection scope

On 12 December the owner requested project-list and time criteria with an Astrid adoption prompt. Three Astra subagents examined project parsing, recurrence and admission safety. Keep the existing task table and the registered cards reader. A host supplies exact UTC occurrences and trusted predicates. Preserve all holders, dependencies, approved priorities and review budgets.

## Consumer follow-up

The owner requested implementation of four behaviors on 12 December. The comparison sources are Astrid's [explicit lanes](https://github.com/banodoco/astrid-dev/pull/4101), [first verified start](https://github.com/banodoco/astrid-dev/pull/4082), [corrected receipt](https://github.com/banodoco/astrid-dev/pull/4100), [clean refresh](https://github.com/banodoco/astrid-dev/pull/4094) and [draft visibility](https://github.com/banodoco/astrid-dev/pull/4104). Use the existing dispatcher and shared custody journal. The consumer keeps approvals, remote compare-and-swap, hosted proof and landing authority.

## Source identities

Otto base `6b6f151e4650d03031e0e865499d22f76e6a65a5`. Astrid's [original instructions](https://github.com/banodoco/astrid-dev/blob/d2c372aa921f19d5f4414b33388ac9a72d3ff42b/agent/roles/deployer/native-astra.md) and [implementation examined](https://github.com/banodoco/astrid-dev/tree/b556b3f8df4d0b3fad05681b7c6d2e941ed160b8) are separate revisions. The target is an isolated Otto development branch.

## References

[Lane brief](../../releases/dispatch-mechanism/briefs/programmatic-dispatch.md) · [Astrid parent responsibilities](https://github.com/banodoco/astrid-dev/blob/b556b3f8df4d0b3fad05681b7c6d2e941ed160b8/agent/roles/orchestrator/orchestrate-deployer-lane.md)
