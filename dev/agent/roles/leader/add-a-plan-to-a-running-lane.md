---
description: Insert an approved project without disrupting other work or starting it prematurely.
---

# Add a plan to a running lane

## When to use

Insert an approved project without disrupting other work or starting it prematurely.

## Outcome

The active lane sees the new dependency and retains its previous assignments.

## Inputs

Placement decision, release, brief, project tasks, affected reservations and current dispatcher inventory.

## Procedure

1. Check scope, project-qualified IDs, joins, shared paths and capacity with the orchestrator. Hold admissions affected by a new dependency.
2. Update membership and prerequisites before any launch. Verify the lane with `python3 -m otto.cli --root dev pipeline show delivery lane:SLUG` from the repository root using the lane slug.
3. Confirm the starter sees the correct ready and blocked rows. Reconcile existing claims before any new grant.

## Completion

The receiver can point to the changed brief and first eligible task. Other lanes retain their accepted schedules.
