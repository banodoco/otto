# What to reuse for managed workers

[Lane](briefs/fleet-operations.md) · [Astrid implementation](../../projects/fleet-qualification/tasks.md) · [AWS setup](aws.md) · [Retirement](retirement.md)

Start with the existing Astrid dispatcher, Otto admission and the OMP extension. Use one compute adapter and one shared reader. Keep a single place where a worker is authorized. The source checks below are planning evidence from 15 December 2026. A working component still needs its joined proof.

## Implement in Astrid Dev

| Card | Existing behavior | Change and proof |
| --- | --- | --- |
| FQ-1 | [Linux installer](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/env/dev/README.md#L5-L19) already sets up the selected sources, profiles and skills. | Wire the optional issue-channel hook into the supported setup path. Verify the pinned workspace engine, separate current watcher, launcher and selected model route. Default installs stay unchanged. |
| FQ-1a | [Task dispatch](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/scripts/task_dispatch.py#L1725-L1740) records the claim before calling run_one. [The runner](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/scripts/ember_runner.py#L1094-L1116) restricts native routes. | Bind a managed executor explicitly to an authorized card. Preserve the existing permit, allowed paths, holder, base and provider checks. A plan claim identifies a manager. It cannot grant an arbitrary worker or model. Verify the exact installed dispatch path before editing, especially if [#389](https://github.com/banodoco/otto/pull/389) changes the owner. |
| FQ-1b | [GLM runner](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/scripts/glm_runner.py#L70-L114) already reserves, settles and reconciles uncertain charges. [The temporary home](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/scripts/glm_runner.py#L181-L211) is removed on exit. | Reuse the accounting cases, isolation and event parser where compatible. Invoke the selected Modal-hosted DeepSeek route via a managed OMP profile with native sessions enabled. Capture the full tree while running. Keep credentials outside the backup. A timeout with unknown usage leaves an unsettled reservation. |
| FQ-1c and FQ-2 | [Existing proof path](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/scripts/task_dispatch.py#L583-L654) checks the holder, verifies the base, records handoff and reconciles interrupted effects. | Send the result back through that path. Destroy the disposable worker and recover the unfinished patch and child logs in a fresh home. Require exactly one accepted completion, a verified drain and an operator rollback. Link the runnable Astrid change set, both source revisions and evidence before marking implementation complete. |

The deliverable includes the consumer implementation and tests. Landing or changing the live pin follows [Astrid’s release process](../README.md#consumer-decisions). Report separately when a feature works in a candidate and when it is actually enabled.

## Reusable components

### AWS launch and shutdown

AW-1 through AW-4 should start with the MIT-0 AWS sample for autonomous cloud coding agents. Inspect its [ECS cluster](https://github.com/aws-samples/sample-autonomous-cloud-coding-agents/blob/681770d5095e21c805d9678d94a9b2ccdc8b8e03/cdk/src/constructs/ecs-agent-cluster.ts), [Fargate strategy](https://github.com/aws-samples/sample-autonomous-cloud-coding-agents/blob/681770d5095e21c805d9678d94a9b2ccdc8b8e03/cdk/src/handlers/shared/strategies/ecs-strategy.ts#L271-L388) and [poll tests](https://github.com/aws-samples/sample-autonomous-cloud-coding-agents/blob/681770d5095e21c805d9678d94a9b2ccdc8b8e03/cdk/test/handlers/shared/strategies/ecs-strategy-poll.test.ts#L98-L145). Adapt the launch token, network wiring, delayed visibility tests and provider status mapping. Retain the immutable task definition revision, bind one token to one attempt and verify terminal state after a stop request. Leave the sample’s orchestration and agent runtime out of the deployment. Compare the resulting plan against the existing-account footprint and the zero-worker cost.

RT-2 can adapt the [Cloud Custodian inventory pattern](https://github.com/cloud-custodian/cloud-custodian/blob/98401552118cb9ef243e7e1b4556f4e06915f1b0/c7n/resources/ecs.py#L662-L700) for listing and describing ECS tasks in batches. Keep failures visible and reconcile with the launch ledger. Use [Symphony’s stalled-worker logic](https://github.com/openai/symphony/blob/be10a1b79df723d6d7612b5651c8522704dafb2e/elixir/lib/symphony_elixir/orchestrator.ex#L581-L635) as examples for the fake clock. Both projects use Apache-2.0. Preserve Otto’s own child, archive, custody and deadline checks. An elapsed timer alone cannot authorize a replacement.

### Shared GitHub reads and wakeups

GH-2 should reuse the [MIT issue-channel receiver](https://github.com/iamwrm/issue-channel/blob/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62/server/app.mjs) and the existing OMP adapter candidate. Pin its reviewed diff and retest with real Otto board classification. The receiver’s duplicate suppression does not establish worker admission.

Try [Python singleflight](https://github.com/aarondwi/singleflight/blob/1d8bc1a9f7ab2acd497d31b0d144d61851c9c72e/singleflight/basic.py#L42-L90) (MIT) around [Otto’s reader](../../../otto/boards.py#L469-L556) inside **one shared process**. Scope access before sharing. Include host, effective permission scope, operation, representation, API version, exact page and conditional validator in the key. Use bounded waits, timeouts and immutable results. Keep writes, fresh custody checks and readback after an unknown outcome separate.

In an offline probe 50 independent Otto readers started together behind a barrier. A deterministic test transport delayed each result by 200 ms. Each row used a fresh shared group. The next nonoverlapping read always reached the transport again.

| Fifty callers | Transport calls |
| --- | ---: |
| Identical page without grouping | 50 |
| Same permission and page with grouping | 1 |
| Two permission scopes, same page | 2 |
| Same permission, two pages | 2 |
| Fifty distinct pages | 50 |
| One simultaneous outage, followed by a successful independent retry | 1 failed, 1 later success |

This measures overlap within one process, not fleet traffic or a live GitHub quota. If independent CLI traffic dominates, evaluate [Prow ghProxy](https://github.com/kubernetes-sigs/prow/blob/b8e11f0643240639bdc942403f5d62697f68188d/pkg/ghcache/coalesce.go#L75-L105) (Apache-2.0) per authorization boundary. Verify partitioning before any shared use. Keep the existing batched GraphQL path and webhook reconciliation for distinct requests.

### Session logs

LB-1 should reuse [OMP’s offline transfer format](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/session/session-transfer.ts) where available. A real 19.6.1 local trial preserved the archived parent bytes, all four parent messages after import, the child transcript and its result file. The parent header changed on import. The existing worker must relinquish the session before final packing. Continuous capture, nested-child reconciliation, private upload, loss reporting and restore verification remain essential. Keep the 17.4 fallback. Rehearse on isolated data only.

## Delivery discipline

For each adopted component record the source revision, files, license, local changes and negative tests. Preserve required license and notice files for any vendored or adapted source. The AWS, inventory and stall examples above were inspected only. No donor stack has been deployed. Assign one substantial implementation per worker with the existing task proof and an independent joined run before switching consumers.
