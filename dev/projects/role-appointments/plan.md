# Role appointments across local and AWS hosts

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-role-appointments; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Dispatch mechanism](../../releases/dispatch-mechanism.md) (active) → [Transitions and dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) (active)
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
| `otto launch --role manager --target 42 --fresh` | After authority and budget checks, reserve once, stage the approved brief, claim and verify the first STATUS. Add `--size large` to override the default for this launch. |
| `otto launch --role manager --target 42 --backend aws --host <id>` | Check the existing machine and its lease before attaching. Do not provision, resize or change its disposal policy. |
| `otto appointments --project 42` and `otto appointments inspect <id> --live` | Show who holds the role, last verified activity, current work, machine allocation, expiry, next wake, cleanup state and owner of any uncertainty. |
| `otto appointments transfer <id>` or `otto appointments retire <id>` | Preview the exact effects. Require the current appointment, expected ownership version and authorized reason or successor. Report what remains. |

A role can span many jobs. A single-use launch grant expires independently of the holder's tenure. A machine lease covers one allocation. Completion of a worker job proves only the outcome of that attempt. Continuing coverage requires a verified wake. The first check-in may legitimately show **appointed, idle, no recurring wake**.

## Machine choice and cleanup

Keep the existing fleet CLI usable on its own. For example, `otto-ec2 launch --name research-box --size t3.large` provisions a machine without assigning a role. Operators can use `otto-ec2 list`, `status`, `ready`, `start`, `stop` and `terminate` independently. A fleet owner label alone grants no role. An authorized appointment may later attach the instance by ID. Independent management must respect active allocations and drains.

For fresh EC2, default a release lead to **small** and a manager or lane orchestrator to **medium**. Resolve initiative lead sizing from its approved role definition before provisioning. Reuse the [host profile and size mapping](inputs.md#size-resolution-and-evidence). Preview the requested class, actual instance type, reason for selection, budget and end policy before committing.

| Where the work runs | Default when that allocation ends |
| --- | --- |
| Local computer | Release the appointment or attempt as appropriate. Never call AWS or power off the computer. |
| Existing or independently provisioned EC2 | Retain the host and disk. Safely detach only the ended allocation. Show who remains responsible for cost. |
| Shared capacity | Release only this assignment’s share. Other jobs and leases continue. |
| Fresh, dedicated EC2 explicitly authorized as disposable | Terminate after verified completion, drain, recoverable checkpoint, exclusive ownership and provider checks. Record the observed exit. |

Record how capacity was acquired and the approved disposal policy on each allocation. Keep both through retries and handovers. Fresh capacity alone gives no deletion authority. If ownership, policy or evidence is uncertain, hold cleanup and name the next check. Stopping retains storage. Never infer termination from a completed job.

## From a project claim to a running manager

**Publish the project once.** `otto new project <slug>` creates the local draft. For Otto dev, register the review limits on the trusted base before the project records land. No session starts. Claimants never have to register those limits again.

**Choose the route that applies.** These are alternate ways to establish responsibility. Never run one automatically after the other.

| Route | What gets filed | What the agent sees |
| --- | --- | --- |
| [Astrid contributor](https://github.com/banodoco/astrid-dev/blob/ad327785313e7e02e1a3031b7ceaad6d8a84bb3d/docs/contribution-workflow.md#L168-L181) | The PR changes only the Owner line. Use its merged revision, then follow existing scope and activation rules, including a reviewed activation PR where required. | While open, show the PR and pending status. After merge, show the owner and “not started” until an approved start exists. No extra owner file. |
| [Managed assignment](https://github.com/banodoco/astrid-dev/blob/ad327785313e7e02e1a3031b7ceaad6d8a84bb3d/docs/workflow-transitions.md#L33-L34) | Use the workspace’s authorized transition. Astrid’s plan claim can set the accountable owner, activate the plan and establish a board. | Show the recorded assignment. A dispatcher lane may have no manager. Never turn a contributor login into a manager session or overwrite it through automatic activation. |

**Start once.** An authorized local or AWS launch rechecks the exact assignment and run, reserves the role and delivers the brief. The receiving session first redeems the grant with [`otto claim --appointment <id>`](../../agent/shared/workstreams/take-a-role.md). A remote worker may request this same redemption through its controller. Otto links the receipt and any machine lease automatically. No appointment or machine registration PR is needed. A second launch shows the holder and offers inspection or authorized transfer.

**Return one result.** A verified claim, first check-in, GitHub delivery and recurring coverage are separate facts. For example, a local manager can hold the role while a post awaits confirmation. In that case the next action is to reconcile the post. Never repeat the launch to fix a message.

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
5. Demonstrate a size override, attachment of a separately provisioned machine and closure with that machine still intact. Supply redacted evidence for all four roles, rollback and board-independent recovery. Distinguish offline acceptance from any separately authorized AWS proof.
