# Organisational communication

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-organisational-communication; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Dispatch mechanism](../../releases/dispatch-mechanism.md) (active) → [Boards and hosts](../../releases/dispatch-mechanism/briefs/boards-and-hosts.md) (active)
<!-- block:delivery-links:end -->

**Project:** Organisational communication

**Goal:** A fresh agent can see what it owes, what it is waiting for and where to reply, even after a board rolls over or a role changes hands.

**Status:** done

**Owner:** `boards-hosts-orchestrator`, the boards-and-hosts lane owner (RS1 ACCEPTED at [#176](https://github.com/banodoco/otto/issues/176#issuecomment-7895083243))

**Estimate:** One read-only pilot first. Size the remaining work from the mismatches it finds.

**Waiting on:** none. Every card is terminal on `main`, so no obligation is outstanding: the two planning rows delivered their evidence (`OC-1` [coverage](evidence/coverage.md), `OC-2` [contract](contract.md) + [first turn](first-turn.md)); `RS1` was ACCEPTED as the one planned round ([#176](https://github.com/banodoco/otto/issues/176#issuecomment-7895083243)); `OC-3`–`OC-7` landed ([#663](https://github.com/banodoco/otto/pull/663) `4d9176f`, [#669](https://github.com/banodoco/otto/pull/669) `5c99b42`, [#680](https://github.com/banodoco/otto/pull/680) `6c15ad8`, [#683](https://github.com/banodoco/otto/pull/683) `a17f8ea`, [#703](https://github.com/banodoco/otto/pull/703) `f73db60`); and the closing review `R` was disposed HOLD 1/1 with all five findings closed at source ([#176](https://github.com/banodoco/otto/issues/176#issuecomment-7915657687)).

[Try two conversations offline](first-turn.md) · [Code and project map](evidence/coverage.md) · [Decisions](inputs.md#owner-decisions) · [Tasks](tasks.md)

## Outcome and scope

Give a role **one place to start** in its existing brief. Start from the accepted assignment. Show the current scope, open questions, people waiting for an answer, the next check-in and gaps in coverage. Let the agent follow a question to its original comment, governing decision and permitted response. A worker should never have to reconstruct the organisation from issue numbers or read every lane's history to find one request.

The first useful change is a **read-only view** of existing correspondence for one assignment. Prove it with a development role and a campaign approver. Try a link and a short summary in the existing brief before adding a command. Keep the same answer available to a human inspecting a board. If existing readers plus a better brief suffice, ship the guidance and stop.

### Where responsibility sits

| Question | Authority | What the agent sees |
| --- | --- | --- |
| Who am I here? | Accepted assignment, workspace graph and current binding | Workspace, scope, role, with any exact recipient restriction |
| Where do I read and reply? | Selected communication line, trusted board root and verified continuation | One conversation link, original evidence and current destination |
| Who owes an answer? | Dispatch for its typed signals, board health for ordinary correspondence | One accountable recipient, reason it remains open and next move |
| Is the work complete? | Canonical task, evidence and decision records | A link to work state independent of the conversation |
| Can I act now? | Existing grant, current custody and applicable host policy | Allowed action or the precise hold and who can clear it |
| Will the recipient wake? | Runtime delivery and host observations | Confirmed, pending or unknown, with an agreed fallback |

GitHub issue comments retain the exchange. Git holds the organisation's intent and durable decisions. Existing delivery stores keep cursors and receipts. Rebuild the view from those sources. A role label, shared GitHub login, presence on a board or report of activity confers no authority.

### Roles, scope and boards

One reusable `Lead` role carries every delivery lead, instantiated at the scope that holds the work; it and the **Chairman**'s cross-workspace machinery boundary are stated once in [Leader](../../../guidance/roles/leader.md) and [Chairman](../../../guidance/roles/chairman.md). Only a continuing accountability scope owns a board; a bounded worker owns none — see [Board ownership](contract.md#one-board-per-continuing-scope).

## Existing work and decision

[Boards and Hosts](../agent-hosts-and-boards/tasks.md) already follows continuations. [Dispatch](../task-dispatch-and-flow/tasks.md) understands scoped asks and faults. [Runtime's proposed WR-5 through WR-9](https://github.com/banodoco/otto/pull/598) cover routes, launch on wake, recovery and a pilot. Keep those responsibilities there. The missing connection is from an accepted role to a **complete, explained set of outstanding correspondence**, including old asks outside a recent digest. The [coverage comparison](evidence/coverage.md) distinguishes landed code, active repairs, proposals and consumer pins.

Use a thin read-only composition over those readers. Keep optional line policy in the selected organisation template and its permitted workspace overrides. The software template can teach reporting through a manager. A campaign may have a single shared approval board. Neither requires development roles in the core. Keep a plain workspace working unchanged when it selects no policy.

### Proposed communication lines

Resolve the **purpose** against the sender's scope. A line selects a relative recipient, a board rule, permitted message forms and the expected response. Derive sender, scope, reporting relation and schedule from existing records. Only declare a choice that cannot be derived. These are examples to test, not enabled routes.

| Purpose | Recipient and destination | Expected result |
| --- | --- | --- |
| Report progress | Continuing role's own board, read by the parent. Bounded worker uses the assigned project or creator board. | One STATUS per due slot or milestone. No reply required. |
| Ask for a decision | Responsible manager, orchestrator or Lead at the nearest governing scope with that decision right | One addressed REQUEST. Record a consequential ruling in the project and link it in the answer. |
| Coordinate a dependency | Named peer on the affected lane's declared board, only where a peer line exists | Link the shared dependency. Each holder keeps its own task. |
| Raise an exception | Local blocker to its Lead. Shared machinery fault through the authorised Chairman line. Owner decisions follow the Hub protocol. | Reference the original, observed failure, impact, requested remedy and follow-up. Preserve one owner per question. |
| Approve campaign artwork | Approver for that campaign on the shared campaign board | One decision for that asset revision. Publishing remains a separate action. |

Choose a unique destination or explain the missing or competing bindings. Never guess from a title, last poster or nearest issue number. When a role is vacant, keep its history visible to entitled readers and show who can appoint a holder. A paused assignment can retain mail without being reachable. A retired assignment cannot be revived by reopening an issue.

## Sequence and readiness

1. **Orient.** Reproduce the [source comparison](evidence/coverage.md) and [two worked exchanges](first-turn.md). Review the [reader contract](contract.md) against any changes to WR, HB, TD and template selection since the snapshot.
2. **Read.** After allocation, connect one trusted assignment and its existing boards to a read-only summary. Rehearse a replacement session, an old unanswered ask and an inaccessible segment. Keep a manual route for pins missing a capability.
3. **Simplify.** Cold-read the result in two workspaces. Add a declaration only when a second real routing choice demonstrates ambiguity. Add composition only when the agent cannot safely form a reply using current tools. Never grant a send through discovery.
4. **Compare and hand off.** Compare against existing readers and check-ins, account for differences, rehearse removal and offer the smallest proven change to the owning projects. See [the stop conditions](tasks.md#when-to-stop).

## Interfaces and handoff

The [contract](contract.md) defines the derived facts and refusal cases. Runtime can include the summary or a link in its existing brief. Boards owns checked posting and delivery history, and the board provisioning seam lives in that project as [HB-11](../agent-hosts-and-boards/tasks.md). Templates owns inheritance and guidance discovery. Workspace Management can later group permitted rows across workspaces by owner or urgency, linking originals. Preserve the Hub's host-bound rules throughout.

No new mailbox service, wake process, scheduler, task state machine, registry of agents, replicated board history or dashboard is required. Package publication, adopting a new pin, changing a live board or activating a route stays with its existing owner.

## Completion

A fresh reader given only an assignment can locate the right conversation, explain why an ask remains open, identify the next actor and prepare a safe reply or an explicit refusal. The parent sees the same outcome without a duplicate post. The same test works with different role names and a shared board. A missing page cannot yield an all-clear, and a replacement cannot spend an old session's authority. Record the observed results, source versions, differences and reversal before proposing any switch.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:agents-reached-by-hand | supporting |
| bridges-gap | gap:no-view-across-workspaces | supporting |
