# AWS worker environment

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-aws-worker-environment; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Managed workers](../../releases/managed-workers.md) (active) → [Fleet operations](../../releases/managed-workers/briefs/fleet-operations.md) (active)
<!-- block:delivery-links:end -->

**Project:** AWS worker environment

**Goal:** Provision an isolated AWS CPU worker pool from a clean account configuration, verify it and remove the resources it owns.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size after identifying which networking and storage resources already exist.

**Waiting on:** [Lane](../../releases/managed-workers/briefs/fleet-operations.md) launch and assignment. Resolve [operating choices](inputs.md#owner-decisions) at their gates. Offline scope first.

## Outcome and scope

Deliver repeatable infrastructure definitions, a Linux x86_64 image, preview, provisioning, doctor and teardown. Use standalone ECS tasks on Fargate for the initial CPU trial. Reuse an approved network when possible. Keep the provider adapter independent of Astrid and pass the workspace recipe at launch. GCP and Modal compute remain future drivers. Modal model usage is in scope.

## Existing work and decision

[Astrid’s EC2 recipe](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/env/dev/README.md#L5-L19) assumes an existing host. [Workspace environments](../workspace-environments/plan.md) covers preparation once a shell exists. [ECS RunTask](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_RunTask.html) documents launch tokens and eventual consistency.

Choose one small AWS implementation behind the worker contract. Compare standalone tasks with existing EC2 capacity at preview. List persistent network, storage and logging resources before creating resources. Require an explicit deployment manifest and a no-credential local preview. Keep owned infrastructure distinct from shared dependencies.

## Sequence and readiness

AW-1 → AW-2 and AW-3 in parallel → AW-4 → R. No live account is required for these checks. See the [cards and checks](tasks.md). Start only under a recorded assignment.

## Interfaces and handoff

Return an immutable image digest, task definition revision, account and region, resource ownership manifest, task ID, expiry, logs and checkpoint references. Bind each launch token to one immutable attempt and exact parameters. Expose launch, inspect, list, drain, stop and cleanup evidence for RT-4. The paid exercise belongs to FQ-5.

## Completion

From an empty fixture produce a reproducible plan, apply twice without duplication, survive partial creation and destroy only the intended resources. Lose a launch reply and find the same task. During a coordinator outage the independent expiry path remains effective. Prove real AWS behavior separately through M3.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
