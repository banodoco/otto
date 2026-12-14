# Inputs — Programmatic dispatch

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Accepted — the owner requested an isolated, reusable port and named the Codex parent as orchestrator on 12 December 2026.

**Prior art:** [Astrid dispatcher](https://github.com/banodoco/astrid-dev/pull/4065) orchestrates sibling plans and records worker attempts. Otto already charges shared pools, derives readiness, resolves actor bindings and reconciles reservations.

**Approach:** Add the missing execution handoff after reconciliation. Porting the whole script would import a second source of admission decisions and product-specific policy.

**Challenge:** Independent Astra analysis identified the gap between a successful send and a confirmed reservation, and the risk of competing parents using separate local directories. Bind the handoff to confirmed custody in the existing coordinator.

**Proof and limits:** Local temporary Git repositories, actual Otto allocation and fake board transport. No claims about deployed hosts or package compatibility beyond the tested revisions.

**Review rounds:** No additional formal round for this isolated prototype. The owner requested independent Astra design challenges. Consumers keep their existing declared review budgets.

**Initial run:** Owner direction on 12 December 2026 to develop and test in isolation under the Codex parent. No activation or release.

## Owner decisions

On 12 December 2026 the [owner-directed switch](https://github.com/banodoco/otto/issues/174#issuecomment-7652424641) extended scope to new ordinary Otto development authors only. Use the [host procedure](../../../docs/otto-dev-dispatch.md) for existing grants in transitions-and-dispatch, boards-and-hosts and Templates. Keep the current sessions, generation 1 bindings, slots, canonical tasks, GO, checkpoint, review budgets, spending limits and owner holds. Keep R.4 with its resumed author through proof, delivery and release. This decision grants no additional GO and leaves TD-5a open.

## Selection scope

On 12 December the owner requested project-list and time criteria with an Astrid adoption prompt. Three Astra subagents examined project parsing, recurrence and admission safety. Keep the existing task table and the registered cards reader. A host supplies exact UTC occurrences and trusted predicates. Preserve all holders, dependencies, approved priorities and review budgets.

## Consumer follow-up

The owner requested implementation of four behaviors on 12 December. The comparison sources are Astrid's [explicit lanes](https://github.com/banodoco/astrid-dev/pull/4101), [first verified start](https://github.com/banodoco/astrid-dev/pull/4082), [corrected receipt](https://github.com/banodoco/astrid-dev/pull/4100), [clean refresh](https://github.com/banodoco/astrid-dev/pull/4094) and [draft visibility](https://github.com/banodoco/astrid-dev/pull/4104). Use the existing dispatcher and shared custody journal. The consumer keeps approvals, remote compare-and-swap, hosted proof and landing authority.

## Source identities

Otto base `6b6f151e4650d03031e0e865499d22f76e6a65a5`. Astrid's [original instructions](https://github.com/banodoco/astrid-dev/blob/d2c372aa921f19d5f4414b33388ac9a72d3ff42b/agent/roles/deployer/native-astra.md) and [implementation examined](https://github.com/banodoco/astrid-dev/tree/b556b3f8df4d0b3fad05681b7c6d2e941ed160b8) are separate revisions. The initial target was an isolated Otto development branch.

## References

[Lane brief](../../releases/dispatch-mechanism/briefs/programmatic-dispatch.md) · [Astrid parent responsibilities](https://github.com/banodoco/astrid-dev/blob/b556b3f8df4d0b3fad05681b7c6d2e941ed160b8/agent/roles/orchestrator/orchestrate-deployer-lane.md)

## Portable worker decision

14 December 2026. The owner requested a planning update for general CLI and model selection, independent review dispatch, helpers and eventual retirement of duplicate Astrid tooling. Existing consumers can keep their dispatcher while these changes are prepared. The update grants no live launch, model switch, new review allowance, spending, publication or consumer migration.

**Baseline.** At [44aa131](https://github.com/banodoco/otto/tree/44aa13120015a9c497403059a7a74b230c326142), `scripts/otto_dev_routes.py` couples three route letters to commands and a fixed effort. The worker pass already accepts route callbacks. The review module already checks independent authorship, reservations and verdict identity. The development ledger refuses multiple ranges. No second scheduler or parallel review ledger is needed.

**Choice.** Extract reusable drivers behind the current callback boundary. A client-specific script per workspace would duplicate launch recovery and cost accounting. A single universal command template would lose provider-specific checks and native handoff ownership. Bind approved identifiers and options through a typed profile. Keep limits, evidence requirements, authority, repository mappings and acceptance with the workspace.

**Independent challenge.** Adopt the four findings from the 14 December architecture check. Pin the resolved profile to the permit. Keep repeated authorization reads free of billing effects. Guard every review send with the existing receipt and a ledger that supports the exact ranges. Keep Astrid retirement separate from the task-command migration. The existing prototype review decision stands. No consumer round is spent by these tasks.

## Dispatch policy decision

On 14 December the owner requested reusable dispatch mechanisms and rules across teams. Use [one decision path](plan.md#configurable-dispatch-rules) with host triggers, named settings and registered pure selectors. Separate schedulers per trigger would duplicate recovery. Keep provider commands and policy functions out of task prose.

At the same [draft revision](https://github.com/banodoco/otto/tree/44aa13120015a9c497403059a7a74b230c326142), a disposable probe gave one admission for two routes sharing a pool capped at one, and two for disjoint pools capped at one each. With a fixture that authorized reviewer identity alone, a simulated review left an author offer available. This isolates the need for shared admission in PD-24. It does not establish a live overrun. A changed selector stopped a stale commit before posting. Reopening the store and replaying the reservation produced one fake post overall. Repeat these cases in the maintained suites.

**Handoff.** At the next authorized planning check the Codex parent reconciles PD-14 through PD-25 against the active checkout, reservations and [lane brief](../../releases/dispatch-mechanism/briefs/programmatic-dispatch.md). Record the resulting waits before issuing any new grant. Preserve in-flight packets and their original profile revisions.
