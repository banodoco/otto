---
description: How a workspace answers the cost-drivers binding - which drivers it reconciles, on what allocation basis, and what evidence the answer must reconcile to.
---

# Find the cost drivers

This is the `cost-drivers` binding's instruction sheet. The pack asks the
question once; **the workspace owns the answer**, which lives in
`bindings/cost-accounting/answer.json` and is never written by the pack, by an
upgrade or by a removal.

## What the answer must say

- `drivers` — every cost driver this workspace actually reconciles, each with the
  basis it is measured on: `measured` (read from a provider record), `allocated`
  (apportioned from a shared pool by a stated rule) or `estimate` (an internal
  figure that has no provider record yet).
- `allocation.shared-pool` — the rule that apportions shared capacity. Name the
  snapshot it apportions from, not just the pool.
- `allocation.idle-policy` — `retain-visible` keeps idle capacity as its own
  visible amount; `absorb` folds it into the allocations. Either is allowed;
  only silently dropping it is not.
- `currency` — the ISO 4217 code every amount in the answer is stated in.
- `period-cap-minutes` — the ceiling this workspace puts on one period's
  collection, so a runaway collection is visible rather than silent.

## How to answer it

1. Read what this workspace's own records already carry: the provider call
   identifiers on each invocation, the machine or model class, the runtime, and
   whether teardown completed.
2. Choose the drivers you can really evidence. A driver you cannot evidence is
   an `estimate`, not a driver you may leave out.
3. State the allocation rule you will actually use. If you share an endpoint,
   name the portfolio snapshot you apportion from.
4. Reconcile the answer to its source: every driver name must appear in this
   workspace's captured receipts or in its `bindings/` evidence. An answer that
   reconciles to nothing is refused by the declared proof, not accepted quietly.

## What it must not say

No credentials, no raw session content and no private billing identifier. The
answer is a fact about this workspace's accounting, not a place to store
evidence. A later period's answer supersedes an earlier one; the previous
answer is preserved by the workspace's own history, not by the pack.
