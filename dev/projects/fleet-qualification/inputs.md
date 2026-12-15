# Inputs — Fleet qualification with Astrid Dev

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** [Astrid setup](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539/env/dev) and [the adoption project](../astrid-dev-adoption/plan.md) already separate preparation and consumer rollout. The isolated issue-channel prototype includes an opt-in hook and a real Astrid plan-claim fixture. Its host and board tests do not establish worker replacement.

**Approach:** Begin with a failing joined test. Run the exact Astrid setup, doctor, plan claim and addressed request on disposable copies. Preserve the existing default install and check how the current pin behaves. Prove an immutable compatible candidate separately. Provide the patch, readback, rollback and remaining holds to the consumer owner.

**Challenge:** Planning review, 15 December 2026. Accepted the recommendation to start the Astrid fixture immediately, use Otto dev as a second witness and keep the live switch under the consumer release.

**Proof and limits:** Show M0–M2 locally. Record cloud qualification separately with real resource cleanup. Report the exact Astrid adoption disposition even if deferred. A consumer switch needs its own release evidence. The joined result remains unproved.

**Review rounds:** Pending — Recommend one final joined round before external actions. Qualify any later change to common code again. Record the agreed allowance before dispatch.

**Run start:** Pending — No lane appointment or live change. Record the authorized scope, holder, budget and actual base at start.

## Owner decisions

- [ ] FQ — Confirm the exact AWS candidate, account, time and spend limits and teardown owner at M3. Keep adoption separate.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)
