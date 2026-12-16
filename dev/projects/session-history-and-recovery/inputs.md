# Inputs — Session history and recovery

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** Local OMP 17.4.0 and 19.6.1 trials each produced a root JSONL file, child JSONL and child result. Only the newer child recorded parentSession. [Host rules](../../hosts/README.md) require exclusive ownership. [Capacity transfer](../../../otto/dispatch_capacity.py) still requires fresh successor admission.

**Approach:** Consume the [log backup](../session-log-backup/plan.md) manifest and keep session IDs independent from machine and assignment IDs. A handover can start a new session when native resume is unsafe or incompatible.

**Challenge:** Planning review, 15 December 2026. Accepted the distinction between resuming an existing holder and admitting a successor. Recover explicit unfinished work while leaving the original delivery bound to its first recipient.

**Proof and limits:** Kill a parent during upload. Restore the last complete checkpoint on a new host, recover child lineage, identify the lost interval and accept a single result after confirmed transfer. Refuse late writes and cross-assignment reads. Demonstrate that a replacement can find the verified checkpoint from a scoped issue link without exposing a private archive. The joined result remains unproved.

**Review rounds:** One independent final R round focused on recovery and private data access; join WS-1 at its existing review. Use a fresh read-only `completion_reviewer` for each verdict; the N row is evidence collection only. Allocation authorized by the owner's [standing direction](https://github.com/banodoco/otto/issues/174#issuecomment-7758921957); a reservation and the normal readiness checks are still required.

**Run start:** Pending — No lane appointment or live change. Record the authorized scope, holder, review limits and actual base at start.

## Owner decisions

- [ ] SR — Guarantee exact native resume or guarantee a recoverable task. Recommend task recovery first with native resume only for proven compatible custody.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Component reuse](../../releases/managed-workers/reuse.md) · [Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)
