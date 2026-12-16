# Inputs — Shared GitHub reads

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** [Otto board reads](../../../otto/boards.py) memoize within a command. [GitHub helpers](../../../otto/gh.py) revalidate REST reads and batch PR checks. A local fake transport saw 50 calls for 50 warm readers sharing a disk cache. [Astrid #3905](https://github.com/banodoco/astrid-dev/pull/3905) records core and search exhaustion.

**Approach:** Use signed events to invalidate reads, with staggered reconciliation for missing events. Serve board and dashboard queries through existing reader interfaces. Keep authorization, admission and safe-send readback authoritative. Preserve standalone issue filtering and strict board semantics as separate paths.

**Challenge:** Planning review, 15 December 2026. A successor must never receive the old binding’s envelope. Accepted separate delivery state per binding even when the underlying read is shared.

**Proof and limits:** One upstream fetch per simultaneous identical cold page and scope. No cross-scope reuse, no missed change after a dropped webhook, no stale write confirmation and no duplicate wake. Measure idle demand for distinct issues too. The joined result remains unproved.

**Review rounds:** One independent final R round focused on scope isolation and fresh confirmation. Use a fresh read-only `completion_reviewer` for each verdict; the N row is evidence collection only. Allocation authorized by the owner's [standing direction](https://github.com/banodoco/otto/issues/174#issuecomment-7758921957); a reservation and the normal readiness checks are still required.

**Run start:** Pending — No lane appointment or live change. Record the authorized scope, holder, review limits and actual base at start.

## Owner decisions

- [ ] GH — Start with a bounded set of operations or proxy arbitrary GitHub traffic. Recommend the measured board and dashboard paths only.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Component reuse](../../releases/managed-workers/reuse.md) · [Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)
