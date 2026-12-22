# Inputs — Shared GitHub reads

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** [Otto board reads](../../../otto/boards.py) memoize within a command. [GitHub helpers](../../../otto/gh.py) revalidate REST reads and batch PR checks. A local fake transport saw 50 calls for 50 warm readers sharing a disk cache. [Astrid #3905](https://github.com/banodoco/astrid-dev/pull/3905) records core and search exhaustion.

**Approach:** Use signed events to invalidate reads, with staggered reconciliation for missing events. Serve board and dashboard queries through existing reader interfaces. Keep authorization, admission and safe-send readback authoritative. Preserve standalone issue filtering and strict board semantics as separate paths.

**Challenge:** Planning review, 15 December 2026. A successor must never receive the old binding’s envelope. Accepted separate delivery state per binding even when the underlying read is shared.

**Proof and limits:** One upstream fetch per simultaneous identical cold page and scope. No cross-scope reuse, no missed change after a dropped webhook, no stale write confirmation and no duplicate wake. Measure idle demand for distinct issues too. The joined result remains unproved.

**Review rounds:** One independent final R round focused on scope isolation and fresh confirmation. Use a fresh read-only `completion_reviewer` for each verdict; the N row is evidence collection only. Allocation authorized by the owner's [standing direction](https://github.com/banodoco/otto/issues/174#issuecomment-7758921957); a reservation and the normal readiness checks are still required.

**Run start:** 16 December 2026. The [owner handoff](https://github.com/banodoco/otto/issues/174#issuecomment-7782920746) assigned `fleet-dispatcher` one Cloud author slot. The [first empty attempt](https://github.com/banodoco/otto/issues/424#issuecomment-7783232107) closed without changes. The [new grant](https://github.com/banodoco/otto/issues/424#issuecomment-7783257458) and [reservation](https://github.com/banodoco/otto/issues/424#issuecomment-7783261616) cover GH-1 only, on route N from `b77c51d91cb7892ea12ce8ca44d3b0f257da6f05`, with a one-hour author limit and cancellation by `fleet-orchestrator`. The [GH-1 launch](https://github.com/banodoco/otto/issues/422#issuecomment-7783287666) consumed no review round. The independent final R remains available.

## Owner decisions

- [ ] GH — Start with a bounded set of operations or proxy arbitrary GitHub traffic. Recommend the measured board and dashboard paths only.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Component reuse](../../releases/managed-workers/reuse.md) · [Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)

## Review

**`R` (joined read path), round 1 of 1 — HOLD** ([#422/7912752265](https://github.com/banodoco/otto/issues/422#issuecomment-7912752265)). Independent read-only verdict on `origin/project/shared-github-reads @ 01a6b72` vs `origin/main @ 6c15ad8`, dispatched on route S (`aws/us.openai.gpt-6.3-astra`). Three blocking findings; dispositions:

1. **[BLOCKING — remediated] Signed wake scope is not bound to dispatch.** `otto/wake.py` verified an envelope but then used its generation with the request's independently supplied account and comment, and `_build_seam` pinned the shared reader's cache scope to the caller's `--account` label, so a valid event for one account/target could dispatch a request for another. Fixed by PR [#691](https://github.com/banodoco/otto/pull/691): `WakeSeam.boot` binds the signed account and target repository to the request before any read or lease acquisition (refusing a mismatch and an event naming no repository target), and the reader now derives its scope from the credential context (`otto/boards.py:board_credential_scope`). Discriminating cases refuse with zero reads and no lease, and prove per-token scope isolation; dropping the bind or restoring `scope=args.account` fails exactly the new cases.
2. **[BLOCKING — remediated] Invalidation misses other readers' local memos.** `otto/boards.py:622–625,644–652` cleared only the invalidating reader's own memo and `otto/shared_reads.py:413–414` cleared only one reader on sweep, so a warmed reader could still return its old page before consulting the coordinator. Fixed by PR [#699](https://github.com/banodoco/otto/pull/699) (merge `65cafce`): invalidation now reaches every shared reader through the coordinator, with a discriminating case where two long-lived readers observe a change after signed invalidation or dropped-event reconciliation without clearing each other.
3. **[BLOCKING — remediated] GH-3 is not connected to dashboard traffic.** No production caller imported `otto/github_budget.py`, and `otto/gh.py:172–179,270` returned endpoint-only cached bodies on 304 and posted GraphQL directly. Fixed by PR [#705](https://github.com/banodoco/otto/pull/705) (merge `edfece5`): dashboard reads (task flow, pulse, ready and PR checks) route through the credential-partitioned, budgeted shared reader, preserving the direct verified send lookup (`otto/send.py:473–480`).

**Disposition: `R` complete — all three blocking findings closed at source.** Finding 1 by [#691](https://github.com/banodoco/otto/pull/691) (`e1be119`) and [#700](https://github.com/banodoco/otto/pull/700) (`8fe3951`); finding 2 by [#699] (`65cafce`); finding 3 by [#705] (`edfece5`). The consumed verdict above is unchanged: this adds the disposition record only and opens no further stop. No live AWS, spend or publication is involved.
