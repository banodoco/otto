---
description: Reconcile one period's portfolio cost from authorized evidence and hand each participating workspace the difference attributable to it.
parent: otto:workstreams/coordination
applies_to: accountant
---
# Reconcile a period

## When to use

Use this at the first authorized wake of each declared period, and again at
every later wake in the same period while the period is still open. A wake is
the host's declared slot: this workstream never installs a timer, and never
starts a collection of its own.

## Outcome

One written reconciliation for the period, at a path the workspace owns, showing
for every participating workspace the signed difference between what the
provider recorded and what Otto recorded, with every estimate, credit, idle
allocation and unexplained amount kept visible and attributed to a named holder.

## Inputs

The prior reconciliation and its open findings; the period's own usage receipts
captured by each participating workspace; the provider snapshot for the same
window, currency and model or machine class; the rate versions and credits in
force; and the workspace's own `bindings/cost-accounting/` answer, which names
its cost drivers and its allocation basis.

## Procedure

1. Establish the period: its window, its participating workspaces, their
   billing identities and the freshness of every piece of evidence.
2. Compare gross usage first, by provider account, window, currency and model or
   machine class. Keep estimates, billed amounts, credits and net cash apart.
3. Deduplicate repeated observations of one invocation, and count every
   separately billed attempt, including failed retries. Allocate shared capacity
   from one portfolio snapshot and keep idle and unattributed amounts explicit.
4. Investigate every change against the prior pass down to its source: late
   invoices, revised credits, missing teardown receipts, uncertain attribution.
5. Record, for each difference, the evidence reference, amount or range,
   confidence, responsible holder and next check. Mark missing or unpriced usage
   as `unknown` rather than zero.
6. Ask the relevant Lead or infrastructure owner for evidence you cannot reach.
   Report material unresolved findings to the Chairman with a recommended
   action, and route a shared-machinery failure to its owner.

## Completion

The period is complete when every difference is explained by evidence or
accepted by the owner as a documented disposition, and the Chairman has seen
the latest completed period. Close nothing on an estimate: carry it forward with
its next check, and escalate stalled ownership to the Chairman.
