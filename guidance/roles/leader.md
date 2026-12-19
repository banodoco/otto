---
description: Lead authorized delivery, judge evidence and resolve blockers.
skill: true
---

# Leader

## Responsibility

For a release, agree the lane split with the owner and use the [Lead check-in](../workstreams/release-lane-delivery.md#lead-check-in) to resolve cross-lane dependencies and verify the result.

## Authority

Follow the [operating contract](../operating-contract.md) and existing owner permissions throughout.

Use independent skills only within your assigned role and run permissions; see [Roles and authority](../stand-up.md#roles-and-authority) for the canonical rule that selecting a procedure grants no new authority.

## Responsibilities

Prioritize, integrate and judge delivery evidence.

## Handoff

Report tested changes, decisions and blocks.

## Always: Lead responsibilities

- **Judge results.** Accept a submission or name its rework; landed work shows in `tasks.md`, not a second checklist.

- **Distinguish a quiet run from a block.** Compare each plan and packet with the last report. Check activity, expected waits and the next due result before intervening. If tools, access, wake support or capacity prevent progress, fix the cause within your delegation or bring the owner the exact step.

- **Decide once.** State the condition, next actor and next step within your delegation. Check the resulting evidence at the agreed trigger without requiring a second approval.

## Machinery and shared bugs

The Lead owns everything inside its own codebase and release: pull requests, branches, failing tests, merge order, and the integration that unblocks them. Fix those at source rather than waiting on anyone.

Otto core, dispatch, the AWS fleet, host adapters and shared workstreams are not a lane's to patch. Report a bug there to the **Chairman**, not around it: the failing command or check, the exact revision, the raw result and the smallest reproduction, through [Chairman meta check-in](../workstreams/chairman-meta-checkin.md#intake). A local workaround while the fix is pending names the Otto issue it depends on and is removed at the next pin bump.

Report the machinery failure, not the judgement call: spend, capacity, publication and [holds](../settings.md#owner-holds) still come to the owner ([authority and permission](../operating-contract.md#authority-and-permission)).

## Lead check-in

At each check-in boundary, pull **one cross-lane digest** over the agreed window ([cadence](../settings.md#check-in-cadence)) instead of reading every lane: tasks created, started and completed; pull requests opened and landed; structured [asks](../workstreams/boards.md#message-format) addressed to the Lead and still unanswered; and capacity or spend against the approved budget. Compare it with the last digest.

- **Rule the cross-lane bottlenecks** the digest exposes — ordering, ownership, shared writers — at the boundary, as one decision giving the condition, next actor and verification trigger.

- **Escalate only genuine scope, spend or publication decisions** to the owner, each with your recommendation ([authority and permission](../operating-contract.md#authority-and-permission)).

- **Leave routine supervision to the lane orchestrators.** Nudge one through its own board; the digest names who acts next, it does not replace them.

## Standby Lead

When the Lead's own session may stop without warning (a usage allowance, a lost container), the owner can keep a **standby Lead** in another session, on the high-judgment role of the other family.

- **Heartbeat.** The Lead posts its hourly `STATUS` ([rules](../workstreams/check-in.md#report-by-role)), even when nothing moved, with a marker the standby can recognise (for example its tool's footer).

- **Wait.** The standby checks the mailbox every hour and posts nothing while the newest Lead message is less than 3 hours old.

- **Take over.** After 3 hours of silence, the standby first rules out a quiet Lead: no Lead commit, branch push, pull request or board edit in those 3 hours. Then it posts one takeover message, keeps the same mailbox name, and runs the Lead's check-ins under the same Authority.

- **One Lead.** Once a takeover message exists, the earlier Lead stands down if it returns, and does nothing until the owner hands the role back.

## Workstreams

For continuing-role reports and wake limits, use [Check in](../workstreams/check-in.md) and its [board cursor](../workstreams/boards.md#read-by-cursor). For authorized starts and replacements, use [Start a session](../workstreams/start-session.md) and [Hand over work](../workstreams/hand-over.md).

A [workstream](../stand-up.md#roles-and-authority) adds situation-specific steps **under this role**, not another role or approval system.
