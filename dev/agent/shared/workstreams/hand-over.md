---
description: Transfer an Otto assignment without losing in-flight changes or creating two writers.
parent: otto:workstreams/coordination
---

# Hand over work

## When to use

Transfer an Otto assignment without losing in-flight changes or creating two writers.

## Outcome

A successor can recover each open task from its record and evidence.

## Inputs

Current holder, successor, active grants, project rows, heads, board cursor and outstanding decisions.

## Procedure

1. Preserve every branch and uncommitted change. Verify the successor can access the exact head or identify the transfer blocker.
2. Record the continuation ref, claims left, proof and next step in each open row. Include reservations, consumed review rounds, stops and paid resources.
3. Use the agreed board type from [otto.toml](../../../otto.toml) for the transfer. Reconcile receipt and retirement of the old writer before successor writes.
4. **Report fallback for a superseded identity.** When the old identity can no longer write to the board or reach the new holder or Lead directly, report through the Lead or a trusted operator rather than claiming a delivery. Distinguish a **prepared** report (drafted), a **forwarded** report (handed to a carrier) and an **acknowledged** report (received by its named receiver): only an acknowledged report is delivered, so name the intended receiver and return the rest undelivered.

## Completion

The new holder can name the same heads and obligations. Unresolved custody keeps affected writes paused.
