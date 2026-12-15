# AWS deployment and removal checklist

[AWS project](../../projects/aws-worker-environment/plan.md) · [Qualification](../../projects/fleet-qualification/tasks.md) · [Retirement policy](retirement.md)

The first AWS implementation targets standalone ECS Fargate CPU tasks. Prepare an offline plan and local simulator before touching an account. The deliverable is a reproducible operator workflow with a preview, apply, verification, drain and teardown. Keep the provider-specific implementation in the AWS project.

## Before apply

1. Require account, region, pool owner, deployment ID, permitted repositories, image digest, CPU, RAM, maximum parallelism, model routes, spend limit, lifetime, cleanup deadline and escalation owner. Validate account identity and quota at live preflight. Expose the estimated per-hour cost and persistent costs at zero workers. Count full cost before credits.
2. Select an approved VPC, subnets, egress and security groups. Verify connectivity to the coordinator, registry, artifact store, logging, GitHub and chosen model endpoint. Include NAT, endpoints, cross-region transfer and public address costs in the preview. Require an explicit choice before creating permanent networking.
3. Identify existing versus owned resources. Provision an ECS cluster and task definition, registry image, private artifact storage, log retention, coordinator persistence and independent scheduled expiry handler as needed. Record what must survive teardown. Keep the coordinator available across worker loss.
4. Separate the provisioning identity, task execution role, [application task role](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task-iam-roles.html) and cleanup role. Bind access to the authorized workspace, assignment and generation. Expose only short-lived scoped GitHub access and the selected model route. Keep developer sign-ins, personal home directories and provider master credentials outside task images and logs.

## Acceptance and removal

- Apply the same plan twice. On interruption, reconcile each resource by stable identity. Never remove shared network or storage on a partial apply.
- Use [RunTask](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_RunTask.html) for a bounded standalone task. On a lost response reuse its original client token and exact launch parameters. Handle eventual consistency and partial failures. The agent becomes eligible for work only after the native session and admitted binding match.
- At M3, use two tasks. Exercise a crash, replacement, idle retirement and an expiry while the coordinator is unavailable. The replacement waits for a slot. Verify the healthy worker remains untouched. Restore the main and child session logs from private S3 storage on a fresh host and compare hashes. Test the operator stop control before expanding.
- Drain and checkpoint before [StopTask](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_StopTask.html) where possible. Record [DescribeTasks](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_DescribeTasks.html) readback promptly and reconcile outstanding remote jobs. Remove or account for registry images, scheduled jobs, storage, logs, network resources and control services. Retain the independent expiry handler until every owned execution has been accounted for.
- Use [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) for a second alerting path. Admission, per-attempt limits and the independent cancellation deadline must work without waiting for a billing update. Record the final estimate, actual usage when available, remaining liabilities and cleanup owner.
