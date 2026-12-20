# Session history and recovery

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-session-history-and-recovery; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Managed workers](../../releases/managed-workers.md) (active) → [Fleet operations](../../releases/managed-workers/briefs/fleet-operations.md) (active)
<!-- block:delivery-links:end -->

**Project:** Session history and recovery

**Goal:** Find a task’s parent and child sessions and recover its unfinished work on a replacement machine.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size after mapping the recovery data missing from the archive and dispatch receipts.

**Waiting on:** [Lane](../../releases/managed-workers/briefs/fleet-operations.md) launch and assignment. Resolve [operating choices](inputs.md#owner-decisions) at their gates. Offline scope first.

## Outcome and scope

Index workspace, issue, task, attempt, generation, parent and child IDs, model, observed usage, status and checkpoint location. Persist the work needed for a handover alongside a private session archive. Prepare a portable [issue handoff](../../releases/managed-workers/issues.md) for the existing board writer. Resolve the issue link to authorized history after a worker is lost.

## Existing work and decision

Local OMP 17.4.0 and 19.6.1 trials each produced a root JSONL file, child JSONL and child result. Only the newer child recorded parentSession. [Host rules](../../hosts/README.md) require exclusive ownership. [Capacity transfer](../../../otto/dispatch_capacity.py) still requires fresh successor admission.

Consume the [log backup](../session-log-backup/plan.md) manifest and keep session IDs independent from machine and assignment IDs. A handover can start a new session when native resume is unsafe or incompatible.

## Sequence and readiness

SR-1 → SR-2 → SR-3 and SR-4 in parallel → R. SR-1a follows SR-1 independently and joins R. See the [cards and checks](tasks.md). Start only under a recorded assignment.

## Interfaces and handoff

Publish complete immutable checkpoint manifests with base revision, work delta, evidence, next step and receipt references. Keep private artifacts separate from operational metrics, support expiry and isolate assignments. Use HB-5 usage when present and avoid counting a child twice.

## Completion

Kill a parent during upload. Restore the last complete checkpoint on a new host, recover child lineage, identify the lost interval and accept a single result after confirmed transfer. Refuse late writes and cross-assignment reads. Demonstrate that a replacement can find the verified checkpoint from a scoped issue link without exposing a private archive.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
