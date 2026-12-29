# Inputs — Fast Pulse and shared GitHub reads

[Plan](plan.md) · [Task cards](tasks.md) · [Programme](../pulse-recovery/programme.md)

## Planning evidence

**Scope decision:** Accepted — on 29 December 2026 the owner requested execution of the three reliability projects under one orchestrator. The [decision](#owner-decisions) covers development, review and verification.

**Prior art:** [#1179](https://github.com/banodoco/otto/pull/1179) reduced subprocess fan-out. [#715](https://github.com/banodoco/otto/pull/715) recorded closure of prior shared-read findings. At [a158415d](https://github.com/banodoco/otto/commit/a158415d8c011aa0d09846fdb6545f272f4a03a9) the [review command](../../../otto/pulse_review_cli.py) builds the full document before filtering. The portfolio wrapper drops the bounded board walk. The coordinator and budget live in one process. A token-derived cache key alone cannot establish entitlement across machines.

**Approach:** Reuse the reader, scoped broker, verified change hints and full discovery pass. Profile before persistent infrastructure. Separate coalescing of identical in-flight reads from incremental updates for different boards. Share facts within verified access, never a recipient's review decision.

**Challenge:** Reviewed — independent latency and sharing investigations found different limiting cases. Fifty readers of the same three pages took 150 requests independently, 15 across five coordinators and 3 behind one reference coordinator. Fifty distinct boards still needed 150. These are simulated counts. A cache alone cannot meet the cold target.

**Proof and limits:** Use disposable GitHub fixtures, fake time and instrumented broker calls. Compare the same snapshot with both readers. Include edits, deletes, dropped events, moved page boundaries, role changes, cross-installation reads, permission revocation and quota resets. Live timing requires a separate approved read-only observation. No trial was authorized or run by creation of this pack.

**Review rounds:** One independent RS1 on visibility, freshness and budget boundaries. One independent R on cross-host safety, parity, performance and fallback. Keep both linked verdicts on the registered project.

**Run start:** Started 29 December 2026. Manager and session `reliability-20261229` own direct development on `codex/reliability-20261229` from `4069a08d6576d69288ea1a786a6686b78f3a3899` under the [recorded start](https://github.com/banodoco/otto/commit/d53096348e2749f7e48bf349aeb1ce8032491394). Use [lane board #1243](https://github.com/banodoco/otto/issues/1243) and isolated fixtures with GitHub CI for the paired Astrid candidate. The same coordinator assigns helpers and integrates the results.

**Check-ins:** Report cold and warm samples separately with coverage and quota. Record old and new results on the same fixtures. Escalate an access mismatch immediately and disable the affected sharing scope.

## Owner decisions

The owner directly assigned the coordinating Codex session to take this programme through implementation, the registered reviews and verification on 29 December 2026. [#1215](https://github.com/banodoco/otto/pull/1215) registered one RS1 and one R review per project. This run uses that ceiling and the [shared writer order](../pulse-recovery/programme.md#coordination-and-approval). It grants no additional credential access or service deployment. Existing release holders keep their roles. The [reliability brief](../../releases/reliability/briefs/reliability.md) records the manual assignment. Live dispatch requires its own transfer and proof.

The owner asked for a plan covering both performance problems. Three seconds is a proposed warm target. The reported timeouts were [300 seconds](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8190157448) and later [180 seconds](https://github.com/banodoco/astrid-dev/issues/5140#issuecomment-8193724823). Use the existing trust domain. A new cross-host service, change to credential lifetime or access grant requires an explicit operating decision.

## Source identities

The [broker trace](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8191402878) observed 7–16 seconds per GET with eight in flight and repeated authentication. Local comparison of 120 branches took 2.37 seconds. Release 19 had nine primary boards and five additional Steerable Motion worker boards in the observed read. Freeze the fixture at [Astrid 12b8939c](https://github.com/banodoco/astrid-dev/blob/12b8939c1bf90478115c1e25baa3a6696cb637c0/pulse-reviews.toml). Record subsequent additions explicitly.

## References

[Shared reads disposition](../shared-github-reads/inputs.md#review) · [Review cases](../pulse-recovery/programme.md#acceptance-tests) · [Operating contract](../../../guidance/operating-contract.md)
