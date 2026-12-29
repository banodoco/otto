# Role appointments across local and AWS hosts

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-role-appointments; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Role appointments across local and AWS hosts

**Goal:** Give one person or agent responsibility for a role, show where its work is running and safely return disposable machines when the work ends.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Eight delivery cards and two independent review stops. Re-estimate after AP-1 identifies the remaining provider work.

**Waiting on:** Placement and run authority. Fleet changes and live AWS qualification have separate gates in [inputs](inputs.md#owner-decisions).

## Outcome and scope

A manager starts on a laptop. A second operator tries to launch that same manager on EC2. They see the current holder and the next valid action before any machine is bought. The manager can move to a new host, hand over to a successor or finish the assignment. Someone arriving later can reconstruct each decision without access to the first laptop.

Use one workflow for a project manager, lane orchestrator, release lead or initiative lead. Resolve the role, scope, assignment, instructions, pinned sources, holds, board, allowed model, budget and end condition from workspace records. A missing role binding or ambiguous assignment stops the launch. Keep manual and local execution first class. Nothing about holding a role requires a cloud account.

| Proposed operator action | Observable result |
| --- | --- |
| `otto launch --role manager --target 42 --backend local` | Preview with `--dry-run`, then use the approved local executor. Neither operation needs AWS. |
| `otto launch --role manager --target 42 --fresh` | After authority and budget checks, reserve once, stage the approved brief, claim and verify the first STATUS. An existing eligible host can instead be selected by `--host`. |
| `otto appointments --project 42` and `otto appointments inspect <id> --live` | Show who holds the role, last verified activity, current work, machine allocation, expiry, next wake, cleanup state and owner of any uncertainty. |
| `otto appointments transfer <id>` or `otto appointments retire <id>` | Preview the exact effects. Require the current appointment, expected ownership version and authorized reason or successor. Report what remains. |

A role can span many jobs. A single-use launch grant expires independently of the holder's tenure. A machine lease covers one allocation. Completion of a worker job proves only the outcome of that attempt. Continuing coverage requires a verified wake. The first check-in may legitimately show **appointed, idle, no recurring wake**.

## From a project claim to a running manager

1. **Publish the project once.** The planning PR adds scope, tasks and review limits to the directory. It creates no session. A claimant never has to register those limits again.
2. **Claim ownership.** For an eligible [Astrid contributor claim](https://github.com/banodoco/astrid-dev/blob/ad327785313e7e02e1a3031b7ceaad6d8a84bb3d/docs/contribution-workflow.md#L168-L176), the PR changes only the Owner line. After merge, inspection reads the canonical revision and shows the owner and “not started”. Two competing claims resolve against that same line. The owner stays in the project record. The claim contains no machine information.
3. **Authorize the run.** Follow the existing [scope and activation rules](https://github.com/banodoco/astrid-dev/blob/ad327785313e7e02e1a3031b7ceaad6d8a84bb3d/docs/contribution-workflow.md#L177-L181), including a reviewed activation PR where required. Reuse an existing authorized start. In a managed lane, resolve the approved manager from the brief and run record. Astrid’s [plan claim](https://github.com/banodoco/astrid-dev/blob/ad327785313e7e02e1a3031b7ceaad6d8a84bb3d/docs/workflow-transitions.md#L33-L34) can also establish the board. Respect each workspace's assignment rules. A project owner and a manager session can be different.
4. **Start once.** An authorized local or AWS launch rechecks that assignment at its exact revision, reserves the role and delivers the brief. The launched session first redeems the grant with [`otto claim --appointment <id>`](../../agent/shared/workstreams/take-a-role.md). Otto automatically links the receipt and any machine lease, then includes the opaque reference in the first permitted STATUS. Neither the appointment nor the machine needs a separate registration PR. A second launch shows the holder and offers inspection or authorized transfer.

## Existing work and decision

Build on [shared coordination](../workspace-runtime-and-coordination/tasks.md), [the P4 controller](../p4-headless-runtime-and-relay-boundary/tasks.md), [Stateless role jobs](../stateless-role-jobs/plan.md) and [Fleet Operations](../../releases/managed-workers/briefs/fleet-operations.md). This project connects the holder to those contracts and exposes that relationship to operators. It adds no scheduler, credential service, fleet inventory or task ledger. After migration, a managed workspace uses one shared decision about its holder. Local receipts are evidence and caches.

P4 already took on the old Controller proposal’s scheduling and packaging work. Keep [that proposal](../otto-controller/plan.md) for historical context. The [planning record](inputs.md#dependencies-and-ownership) maps what remains. Preserve every existing hold, review decision and project owner. Exclude release placement, deployment, paid trials and consumer rollout from project registration.

## Sequence and readiness

Start with two independent controllers and a disposable remote. Reproduce duplicate claims, inventory current records and show the result read-only. Review the identity and migration contract before writes. Then prove shared claims and fleet exclusion, join them to launch, retire manually and replay the same operation from verified lifecycle events. See [task dependencies](tasks.md). Keep enforcement off until the owning workspace accepts its migration and rollback evidence.

## Interfaces and handoff

| Trigger | Required behavior |
| --- | --- |
| Approved assignment | Launch once only when the workspace explicitly permits it. Creating a project, claiming a task or recording a role alone spends nothing. |
| Task accepted or session ends | Reconcile that attempt. Return eligible capacity after evidence is safe. Keep a continuing appointment available. A one-off ends only on its declared completion evidence. |
| Transfer or machine replacement | Fence old execution before enabling the replacement. A change of holder advances the ownership version. A machine move alone keeps the holder and rotates the allocation. If the successor fails to check in, show a coverage gap and who must recover it. |
| Project completion or authorized cancellation | End only that run's manager and dedicated work. Keep any shared host, other project, lane, release and initiative intact. Apply the same rule to their own closures and surface unfinished children. |
| Silence, expired lease, issue closure or interrupted controller | Inspect and reconcile. Preserve separate, preauthorized hard cancellation rules. None of these signals alone permits deletion. |

Use the authoritative transition for the workspace. Otto task events and Astrid plan-board messages have different meanings. Publish a small, deduplicated milestone on the existing board where authorized and archive a sanitized summary with project evidence. After closure, surface pending cleanup to the active parent or operator. No per-machine issue or heartbeat feed.

## Completion

1. Race two clean controllers. Show one winner A, at most one allocation and zero spend by the loser.
2. Transfer project 42 to B. Replay A’s claim, wake and cleanup. B keeps control. In a separate failed check-in case, report the gap without reviving A.
3. Verify completion of that run twice. Retire B once. Project 43 and its lane keep running. Shared machines and laptops receive zero power operations.
4. Reopen 42 with holder C. Deliver the old close event again. C stays active. Recover a lost provider reply and account for each disposable allocation once, including storage or costs that remain.
5. Supply redacted evidence for all four roles, rollback and board-independent recovery. Distinguish offline acceptance from any separately authorized AWS proof.
