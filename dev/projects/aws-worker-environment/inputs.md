# Inputs — AWS worker environment

[Plan](plan.md) · [Tasks](tasks.md) · [Release](../../releases/managed-workers.md)

## Planning evidence

**Scope decision:** On 15 December 2026 the owner requested one dedicated Otto lane for Astrid Dev first, including AWS setup, managed startup, parent and child log backup and economical cleanup using worker and log evidence. [Release scope](../../releases/managed-workers.md#scope-and-cut-line) records that instruction. Implementation details and live activation are separate.

**Prior art:** [Astrid’s EC2 recipe](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/env/dev/README.md#L5-L19) assumes an existing host. [Workspace environments](../workspace-environments/plan.md) covers preparation once a shell exists. [ECS RunTask](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_RunTask.html) documents launch tokens and eventual consistency.

**Approach:** Choose one small AWS implementation behind the worker contract. Compare standalone tasks with existing EC2 capacity at preview. List persistent network, storage and logging resources before creating resources. Require an explicit deployment manifest and a no-credential local preview. Keep owned infrastructure distinct from shared dependencies.

**Challenge:** Planning review, 15 December 2026. Accepted a separate AWS setup project to make provisioning and teardown testable without running an expensive fleet. The integration owner remains responsible for proving the actual deployment. A provider adapter cannot decide task ownership.

**Proof and limits:** From an empty fixture produce a reproducible plan, apply twice without duplication, survive partial creation and destroy only the intended resources. Lose a launch reply and find the same task. During a coordinator outage the independent expiry path remains effective. Prove real AWS behavior separately through M3. The joined result remains unproved.

**Review rounds:** One independent final R round focused on workload identity, bounded runtime and cleanup. Use a fresh read-only `completion_reviewer` for each verdict; the N row is evidence collection only. Allocation authorized by the owner's [standing direction](https://github.com/banodoco/otto/issues/174#issuecomment-7758921957); a reservation and the normal readiness checks are still required.

**Run start:** Pending — No lane appointment or live change. Record the authorized scope, holder, review limits and actual base at start.

## Owner decisions

- [ ] AW — Use ECS Fargate for the initial two-task AWS trial unless the operator selects existing EC2 capacity. Confirm the account, region and limits at the live gate.

## Source identities

Planning baselines are [Otto ea2ed3c](https://github.com/banodoco/otto/tree/ea2ed3cc86107d5e76532da15b7ffbea8be7b52e) with dev pin v0.5.0 at 31249c4, and [Astrid 41cf5e5](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539) with Otto pin bea16be4. The issue-channel prototype builds on [4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62). Record a portable diff and digest before relying on it. Refresh each consumed revision, package, host and open proposal at dispatch. External changes remain with their repository owner.

## References

[Component reuse](../../releases/managed-workers/reuse.md) · [Lane prerequisites and related proposals](../../releases/managed-workers/briefs/fleet-operations.md#existing-work-that-stays-with-its-owners) · [Qualification ladder](../../releases/managed-workers.md#what-counts-as-working) · [Consumer decisions](../../releases/README.md#consumer-decisions)
