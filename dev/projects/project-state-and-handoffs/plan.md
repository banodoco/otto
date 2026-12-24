# Project state and handoffs

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-project-state-and-handoffs; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Project state and handoffs

**Goal:** A person or a fresh agent starting from a project or a role board can recover the same verified account of what changed, who can act next and what still needs to happen, even after a partial failure or a change of holder.

**Status:** queued

**Owner:** Unassigned

**Estimate:** One short read-only comparison first. Size the remaining changes from the gaps it reproduces.

**Waiting on:** Otto Lead to arrange the owner-requested Opus 5.6 review with parallel DeepSeek research, reconcile the design, obtain an independent Astra challenge and place the converged work at the earliest viable point in the release schedule.

[Why this matters](evidence.md) · [Decisions and prior art](inputs.md) · [Delivery outline](tasks.md) · [Review brief](review.md)

## Outcome and scope

A release lead asks whether a fix is ready. The product change merged, the task record is on a local branch and the next review is still on hold. Each statement is true. The answer should say all three, identify the person responsible for publishing the record and point to the evidence. A replacement must be able to finish the missing step without repeating the merge or the message.

A project should answer six questions at a glance. What outcome matters? What changed for its users? How far has the change reached? What evidence or decision still limits it? Who can act next, and what triggers that action? Does anything need my attention? Present the same facts at the appropriate level of detail on the project, in a lane and in Hub. Preserve disagreements, dates, source revisions and limits of access. Keep the detailed evidence one link away.

The proposed deliverable is the working handoff across those surfaces, including recovery and a test at the receiving workspace. Existing projects own the underlying capabilities. Challenge whether a separately scheduled project earns its place. If existing owners can deliver the whole result, retain these cases and transfer each to a named receiving task with a link back here.

## How a change travels

| Situation | What changes at the source | Who should hear about it |
| --- | --- | --- |
| A routine edit or a passing check | Update the relevant artifact or evidence. Refresh affected views. | Nobody unless the result changes a decision or a promised handoff. |
| A task lands | Verify the actual target and proof. Show the product stage and shared record publication separately. Recompute affected dependencies. | A waiting role whose next action has changed. Group routine movement in its normal view. |
| A review returns HOLD | Keep the exact verdict and findings together. Expose open blocking findings separately from optional ones. | The accountable role gets the required change and a link. Escalate only what exceeds its authority. |
| A board contribution changes direction | Preserve the original. Interpret its scope, verify authority and use the owning action to amend the decision, plan or task. Ordinary discussion can remain discussion. | Reply on the original exchange with the actual outcome or pending decision. Notify affected roles once. |
| One reply concerns several requests | Keep its conversational parent. Follow each accepted action to its own destination, owner and proof. | Acknowledge what was understood. Leave any undecided part, missing record or unverified delivery visible. |
| A role changes hands or an update fails | Reconcile existing effects against shared evidence. Preserve the remaining obligation under the accountable role. | Tell the incoming holder what is still owed. Escalate ambiguous custody before another writer acts. |
| A scheduled check finds no material change | Retain liveness and verification evidence. | Stay quiet unless an explicit reporting obligation, deadline, changed risk or recovery requires a message. |

These are proposed defaults to test. A workspace chooses its terms and consequential events. Some facts already live on a board, including a valid Astrid reservation. Preserve that authority. A casual comment, a citation or a role label alone grants no permission. A directed urgent request must still arrive when summaries are suppressed.

## Existing work and decision

Start from [Operational state reflects reality](../../gaps/operational-state-reflects-reality.md) and its RD-4, RD-6 and RD-7 adoption work. [Organisational communication](../organisational-communication/plan.md) already distinguishes the question, work, authority and delivery. [Declared transitions](../declared-transitions/plan.md) already coordinates effects. [The integration map](inputs.md#existing-owners) identifies the other providers, including the proposed [linked records and composable operations](https://github.com/banodoco/otto/pull/919).

The working hypothesis is that a meaningful action should determine its record changes, evidence and necessary notifications together. Agents interpret ambiguity, explain consequences and exercise judgment. Existing tools verify mechanical facts, route work and expose incomplete effects. Check-ins recover missed changes and intervene. Compare this with improving instructions alone and with extending only the existing readers. Avoid a second progress ledger, a new generic event system, automatic mirroring or a mandatory type for every comment.

## Sequence and readiness

Run the [planning challenge](review.md) first. After convergence, favour the earliest parallel work that preserves the release's actual constraints. Compare [Dispatch](../../releases/dispatch-mechanism.md#lanes) with the proposed [Work visibility lane](../../releases/operational-control.md#timeline). A read-only comparison can use existing sources and fixtures before changes to delivery or any new package release. The [tasks](tasks.md) identify parallel work, provider dependencies and write ownership. No lane, implementation start or review budget is assumed.

## Interfaces and handoff

For each action identify the affected workspace, project, task or decision, exact source revision, responsible role, allowed audience and evidence for each effect. Reuse existing identifiers and resolve provider aliases. Show missing or ambiguous links instead of guessing from a branch title. Keep manual GitHub work legible and support corrections, board rollover and older records.

A change may succeed in one place and still be pending in another. Read back the actual destination before claiming success. Recover with the original operation identity. If the result is uncertain, reconcile before retrying. Do not equate proposed, committed locally, merged to a plan, included in a release, qualified and available to a consumer. A workspace can instead have an editable cut, creative approval and separate publication consent.

## Completion

Give two fresh readers identical access and the same observation time. Start one from the project and one from a role board. Both must reach the independently verified answer, including pending work and the next actor. Then interrupt an operation, replace the holder and show that only the missing effect completes. A private or partial read must expose uncertainty without leaking evidence. Repeat in Otto dev, Astrid Dev and a non-software example through their normal entry points. Compare attention cost and missed actions before and after. Keep the result open where a consumer has yet to adopt it.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
