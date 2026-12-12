# Bounded autonomy

**Project:** Bounded autonomy

**Goal:** Let a workspace say how far an agent may act on its own and who takes over when it reaches the limit.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD after the two examples agree on a common contract.

**Waiting on:** [Scope and authority decisions](inputs.md#owner-decisions). Draft backlog project outside all releases.

## Outcome and scope

A reviewer finds a blocker on the last allowed round. The author fixes it and the dispatcher runs the agreed tests. Asking a different agent for another verdict would spend another round, even if the request says “proof”. Otto refuses that launch and shows the outstanding finding, the spent allowance and the person who can decide what happens next.

Prove the same mechanism works for a second kind of action.

| Action | What owns the allowance | What spends it | At the limit |
| --- | --- | --- | --- |
| Independent review | Project run and declared review stage | A fresh request for a verdict | Keep unresolved findings open and route the decision to the declared authority |
| Automatic restart | Existing host binding | An automatic recovery attempt under the host's current rules | Stop automatic recovery and show the blocked binding |

Start with **counts of attempts**. Compare dispatch starts per slot as a boundary case. Leave elapsed time, cost, simultaneous capacity and an engine for arbitrary loops outside the first cut.

## Existing work and decision

Reuse Otto's guarded actions and durable receipts. The workspace or template defines what counts, the limit, the scope's lifetime, the evidence needed to continue and the escalation route. Otto enforces that declaration before the action can run. [Inputs](inputs.md) explain the proposed split with host recovery and the software development template.

## Sequence and readiness

[Tasks](tasks.md) start with two recorded examples. Establish which decisions both need before designing an interface. If the overlap is only arithmetic, keep the existing mechanisms separate and record that result. No active release depends on this work.

## Interfaces and handoff

1. Read the policy from an approved source. Resolve a stable scope and action from the actual operation. A new commit, session, checkout or label cannot reset the same allowance.
2. Reserve an attempt atomically before an external effect. Bind the receipt to the exact request. An identical retry reads that receipt. Conflicting reuse of its identity fails.
3. If delivery is uncertain, reconcile the original request before any repeat. Keep the reservation counted while the outcome is unknown. A failed verdict still spends its round.
4. On refusal, report the reason, usage, limit, supporting receipt and next authorized actor. Record any authorized change with its decision and prior usage intact.

## Completion

Two disposable workspaces use the same installed Otto mechanism for review and recovery. Race two callers for the last attempt and observe one external action. Lose its acknowledgement, replace the caller and recover the same receipt without a second action. At exhaustion a fresh agent can explain the stop and route the work. Focused tests remain runnable, other scopes remain independent and existing host limits survive migration. These proofs use fake providers and grant no live rollout authority.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | primary |
| bridges-gap | gap:guards-not-in-the-package | supporting |
