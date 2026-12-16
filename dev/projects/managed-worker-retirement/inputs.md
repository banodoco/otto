# Inputs — Managed worker retirement

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** [Holder status](../../../otto/dispatch_holders.py) distinguishes stale from released. The [OMP controller](../../../otto/hosts/omp_controller.py) checks ongoing turns and delivery before stopping. [Usage](../../../otto/usage.py) preserves missing observations. Reconcile the installed [dispatcher recovery contract](https://github.com/banodoco/otto/pull/304) before adding state.

**Approach:** Use a deterministic policy with an explanation for every decision. The [decision table](../../releases/managed-workers/retirement.md) distinguishes quiet, suspect, idle, expired and confirmed exit. Keep an independent absolute deadline for disposable compute. A policy-driven cancellation can interrupt work only when that consequence was explicitly accepted at launch.

**Challenge:** Planning review, 15 December 2026. Accepted a separate pre-stop check under the lifecycle lock. A silent worker can be waiting on a long tool call. A stopped process can still have an outstanding provider job. Never infer task release, machine exit or remote job completion from the others.

**Proof and limits:** Demonstrate zero false stops in the quiet-worker suite, bounded detection of owned orphans, one logical stop per eligible attempt, no stale effect after replacement and explicit gaps on incomplete evidence. Show stopped capacity, retained resources and time spent idle separately. The joined result remains unproved.

**Review rounds:** One independent final R round focused on false stops, hard cancellation and inventory reconciliation. Use a fresh read-only `completion_reviewer` for each verdict; the N row is evidence collection only. Allocation authorized by the owner's [standing direction](https://github.com/banodoco/otto/issues/174#issuecomment-7758921957); a reservation and the normal readiness checks are still required.

**Run start:** Pending — No lane appointment or live change. Record the authorized scope, holder, review limits and actual base at start.

## Owner decisions

- [ ] RT — Start with observation and ordinary idle drains. Set a maximum lifetime, grace interval, cleanup deadline and cancellation authority for each live pool before enabling expiry.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Component reuse](../../releases/managed-workers/reuse.md) · [Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)
