# Role appointments across local and AWS hosts

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-role-appointments; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Dispatch mechanism](../../releases/dispatch-mechanism.md) (active) → [Transitions and dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) (active)
<!-- block:delivery-links:end -->

**Project:** Role appointments across local and AWS hosts

**Goal:** Give one person or agent responsibility for a role, show where its work is running and safely return disposable machines when the work ends.

**Status:** active

**Owner:** transitions-dispatch-orchestrator

**Estimate:** Nine delivery cards and two independent review stops. Re-estimate after AP-1 identifies the remaining provider work.

**Waiting on:** `RS1.8`, the one remaining `RS1` row, waits on [#1222](https://github.com/banodoco/otto/pull/1222) releasing its `otto/cli/__init__.py` reservation, and `AP-3`, `AP-3a` and `AP-4` wait on the owner's `RS1` round-2 reset and managed-writer authorization; `AP-3`, the lane's next startable card, was ruled a recorded **HOLD** on 1 January 2027 (option (c), [`#175/8276688402`](https://github.com/banodoco/otto/issues/175#issuecomment-8276688402)) and no writer enters `otto/runtime/**` before that reset lands. Delivered: `RS1.1`–`RS1.7` ([#1379](https://github.com/banodoco/otto/pull/1379) `f289ad13`, [#1373](https://github.com/banodoco/otto/pull/1373) `324aa87f`, [#1384](https://github.com/banodoco/otto/pull/1384) `034c3f53`), `RS1.9` ([#1368](https://github.com/banodoco/otto/pull/1368) `cc0e25a0`) and `RS1.10` ([#1426](https://github.com/banodoco/otto/pull/1426) `811abffa`), all ticked on `refs/otto/tasks/role-appointments` (`RS1.10` at `4947d0e7`). The pack is **active** on [Transitions and dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) (board [#175](https://github.com/banodoco/otto/issues/175)) under the owner's activation ruling ([`#174/8246032658`](https://github.com/banodoco/otto/issues/174#issuecomment-8246032658), 31 December 2026): `AP-1` is delivered ([#1309](https://github.com/banodoco/otto/pull/1309), `a0ecb3cb`) and `AP-2` is delivered ([#1363](https://github.com/banodoco/otto/pull/1363), merged 31 December 2026), whose `RS1` review returned `HOLD` with the ten remediation rows ([#1368](https://github.com/banodoco/otto/pull/1368)). Fleet changes and live AWS qualification keep their separate gates in [inputs](inputs.md#owner-decisions); `AP-D2` stays open.

**Serial:** task:role-appointments/AP-3 — one writer owns `otto/runtime/**` and the appointment CLI until the owner's `RS1` round-2 reset and managed-writer authorization land, with `AP-3a` and then `AP-4` behind it; `RS1.8` waits on [#1222](https://github.com/banodoco/otto/pull/1222) releasing `otto/cli/__init__.py`.

## Outcome and scope

A manager starts on a laptop. A second operator tries to launch that same manager on EC2. They see the current holder and the next valid action before any machine is bought. The manager can move to a new host, hand over to a successor or finish the assignment. Someone arriving later can reconstruct each decision without access to the first laptop.

Use one workflow for any **declared role** reached through a **scoped binding**. The workspace declares the role — its guidance, permitted workstreams and effective check-ins; the binding supplies the concrete scope, the board or an explicit boardless mode, the wake owner, the session and the resource policy. A project manager, lane orchestrator, release lead and initiative lead are the four fixtures this project proves, not a closed list: a newly declared role resolves through the same path with no Core change and no second command family.

Declaring a role and joining its board are **idempotent and reviewable**: one declaration, one issue created or adopted, one published resolved target (`AP-3a`). Neither confers an appointment, a child privilege or recursive delegation. Resolve the role, scope, assignment, instructions, pinned sources, holds, board, allowed model, budget and end condition from workspace records. A missing role binding or ambiguous assignment stops the launch. Keep manual and local execution first class. Nothing about holding a role requires a cloud account.

| Proposed operator action | Observable result |
| --- | --- |
| `otto role add <role> --dry-run` | Preview the exact declaration, the binding it needs, the board mode (create, adopt or boardless), the parent authority and the effective check-ins, naming every blocker. Zero writes. |
| `otto role inspect <role> --live` | Show the current holder, last verified activity, current work, machine allocation, expiry, next wake, cleanup state and the owner of any uncertainty. |
| `otto launch --role <role> --target 42 --backend local` | Preview with `--dry-run`, then use the approved local executor. Neither operation needs AWS. |
| `otto launch --role <role> --target 42 --fresh` | After authority and budget checks, reserve once, stage the approved brief, claim and verify the first STATUS. Add `--size large` to override the default for this launch. |
| `otto launch --role <role> --target 42 --backend aws --host <id>` | Check the existing machine and its lease before attaching. Do not provision, resize or change its disposal policy. |
| `otto role transfer <id>` or `otto role retire <id>` | Preview the exact effects. Require the current appointment, the expected ownership generation and an authorized reason or successor. Report what remains. |

Every launch mode — manual, local, existing host and fresh host — consumes the same resolved payload. Declaration, inspection and lifecycle extend the existing role surface; they never add a second, parallel `appointments` command family.

A role can span many jobs. A single-use launch grant expires independently of the holder's tenure. A machine lease covers one allocation. Completion of a worker job proves only the outcome of that attempt. Continuing coverage requires a verified wake. The first check-in may legitimately show **appointed, idle, no recurring wake**.

## Machine choice and cleanup

Keep the existing fleet CLI usable on its own. For example, `otto-ec2 launch --name research-box --size t3.large` provisions a machine without assigning a role. Operators can use `otto-ec2 list`, `status`, `ready`, `start`, `stop` and `terminate` independently. A fleet owner label alone grants no role. An authorized appointment may later attach the instance by ID. Independent management must respect active allocations and drains.

For fresh EC2, default a release lead to **small** and a manager or lane orchestrator to **medium**. Resolve any other declared role's sizing from its role definition before provisioning. Reuse the [host profile and size mapping](inputs.md#size-resolution-and-evidence). Preview the requested class, actual instance type, reason for selection, budget and end policy before committing.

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

This project resolves **who holds a role and how a declaration becomes live**. It does not own *when* a check-in runs: the effective schedule — inherited defaults, frequency, message and evidence — belongs to [`unified-role-schedules`](https://github.com/banodoco/otto/pull/1348) on Organisations → Runtime and allocation ([#590](https://github.com/banodoco/otto/issues/590)). `AP-5` closes the custom-role launch gap (finding B2) against the agreed binding contract and must not require a finished URS clock; `AP-7` consumes URS reason identifiers rather than defining a second vocabulary.

P4 already took on the old Controller proposal’s scheduling and packaging work. Keep [that proposal](../otto-controller/plan.md) for historical context. The [planning record](inputs.md#dependencies-and-ownership) maps what remains. Preserve every existing hold, review decision and project owner. Exclude release placement, deployment, paid trials and consumer rollout from project registration.

## Sequence and readiness

Start with two independent controllers and a disposable remote. Reproduce duplicate claims, inventory current records and show the result read-only. Review the identity and migration contract before writes. Then prove the idempotent declaration and board join (`AP-3a`), shared claims and fleet exclusion, join them to launch, retire manually and replay the same operation from verified lifecycle events. See [task dependencies](tasks.md). Keep enforcement off until the owning workspace accepts its migration and rollback evidence.

## Interfaces and handoff

| Trigger | Required behavior |
| --- | --- |
| Declared role and board join | Apply a reviewed binding, or a permitted existing-child assignment, exactly once: reuse `otto board ensure`, adopt or omit a board, and publish the resolved target. Two concurrent requests or a lost create reply leave one declaration and one issue, or an explicit hold. No child privilege and no recursive delegation follows. |
| Approved assignment | Launch once only when the workspace explicitly permits it. Creating a project, claiming a task or recording a role alone spends nothing. |
| Task accepted or session ends | Reconcile that attempt. Return eligible capacity after evidence is safe. Keep a continuing appointment available. A one-off ends only on its declared completion evidence. |
| Transfer, pause or machine replacement | Fence old execution before enabling the replacement, under one generation: pause, transfer and retirement never fork the appointment. Drain children, stop no shared host, close no shared or adopted board, and release capacity only on verified evidence. A change of holder advances the ownership version. A machine move alone keeps the holder and rotates the allocation. If the successor fails to check in, show a coverage gap and who must recover it. |
| Project completion or authorized cancellation | End only that run's manager and dedicated work. Keep any shared host, other project, lane, release and initiative intact. Apply the same rule to their own closures and surface unfinished children. |
| Silence, expired lease, issue closure or interrupted controller | Inspect and reconcile. Preserve separate, preauthorized hard cancellation rules. None of these signals alone permits deletion. |

Use the authoritative transition for the workspace. Otto task events and Astrid plan-board messages have different meanings. Publish a small, deduplicated milestone on the existing board where authorized and archive a sanitized summary with project evidence. After closure, surface pending cleanup to the active parent or operator. No per-machine issue or heartbeat feed.

## Completion

1. Race two clean controllers. Show one winner A, at most one allocation and zero spend by the loser.
2. Transfer project 42 to B. Replay A’s claim, wake and cleanup. B keeps control. In a separate failed check-in case, report the gap without reviving A.
3. Verify completion of that run twice. Retire B once. Project 43 and its lane keep running. Shared machines and laptops receive zero power operations.
4. Reopen 42 with holder C. Deliver the old close event again. C stays active. Recover a lost provider reply and account for each disposable allocation once, including storage or costs that remain.
5. Demonstrate a size override, attachment of a separately provisioned machine and closure with that machine still intact. Supply redacted evidence for the four fixture roles and for one newly declared custom role, rollback and board-independent recovery. Distinguish offline acceptance from any separately authorized AWS proof.
6. Declare one new role end to end: preview the change, create or adopt its board once, and show that a concurrent request and a lost create reply each leave exactly one declaration and one issue — or an explicit hold. Retiring it leaves no resurrected child, board or holder.
