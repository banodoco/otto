# Inputs — Astrid Dev implementation and fleet qualification

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** [Astrid setup](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539/env/dev) and [the adoption project](../astrid-dev-adoption/plan.md) already separate preparation and consumer rollout. The isolated issue-channel prototype includes an opt-in hook and a real Astrid plan-claim fixture. Its host and board tests do not establish worker replacement.

**Approach:** Start from the [mapped reuse points](../../releases/managed-workers/reuse.md). Reuse Astrid’s guarded task flow and proof return. A plan claim binds a manager to a board. Starting a worker requires a separate authorized card and confirmed holder. Add a managed execution route without changing the existing provider checks or starting another dispatcher.

**Challenge:** Planning review, 15 December 2026. A test-only receiver and installer proposal could pass without an Astrid worker ever executing a task. Require the exact consumer changes, a positive run using its normal entrypoints, negative controls and rollback. Keep the live switch under the consumer release.

**Proof and limits:** M1 requires a reproducible Astrid implementation and a completed task after replacement. M2 requires independent reproduction in Otto dev. An outstanding consumer code change keeps the implementation open. Report real AWS qualification and the consumer’s live rollout separately. A deferred rollout cannot count as adoption. The joined result remains unproved.

**Review rounds:** One independent final joined R round before external actions; qualify later changes to shared code again. Use a fresh read-only `completion_reviewer` for each verdict; the N row is evidence collection only. Allocation authorized by the owner's [standing direction](https://github.com/banodoco/otto/issues/174#issuecomment-7758921957); a reservation and the normal readiness checks are still required.

**Run start:** Pending — No lane appointment or live change. Record the authorized scope, holder, review limits and actual base at start.

## Owner decisions

- [ ] FQ — Confirm the exact AWS candidate, account, size and time limits and teardown owner at M3. Keep adoption separate.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Component reuse](../../releases/managed-workers/reuse.md) · [Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)
