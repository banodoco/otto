# Tasks — Managed worker retirement

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** RT-1, RT-2, RT-3, RT-4, R.

**Critical path:** RT-1 → RT-2 → RT-3 → RT-4 → R. Begin with synthetic observations while startup is being built.

**Test inventory:** Existing tests/test_hosts.py and tests/test_dispatch_holders.py. New tests/test_worker_health.py, tests/test_worker_inventory.py, tests/test_worker_drain.py and tests/test_worker_retirement.py.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| RT-1 Explain worker health | N | — | New otto/hosts/worker_health.py and tests/test_worker_health.py. Replay timestamped independent observations with a controlled clock. | Distinguish a quiet live child, long tool, waiting role, missing logs, stalled writer and actual exit. Incomplete evidence returns unknown. A single missing heartbeat cannot authorize termination. | [x] [Proof and independent review](https://github.com/banodoco/otto/issues/427#issuecomment-7802591069) |
| RT-2 Reconcile every resource | X | RT-1 | New otto/hosts/worker_inventory.py and tests/test_worker_inventory.py. Join launch records to paginated provider inventory in both directions across a restart. | Simulate 50 workers, a lost create reply, a duplicate, a missing page and a foreign job. Report owned orphans by the next complete sweep, surface incomplete coverage and retain unresolved operation IDs. | [x] [MERGED — PR #530 @ f774d815](https://github.com/banodoco/otto/pull/530) |
| RT-3 Drain and fence one attempt | X | RT-2 | New otto/hosts/worker_drain.py and tests/test_worker_drain.py. Serialize with work admission and replacement. | Race new activity, queued delivery, child startup, a stale controller and cancellation. Recheck exact identity before stopping. Persist one intent and a checkpoint or explicit loss record. No action targets the replacement. | [x] [MERGED — PR #743 @ 710dfeaf](https://github.com/banodoco/otto/pull/743) |
| RT-4 Verify stop and release capacity | X | RT-3 | New otto/hosts/worker_retirement.py and tests/test_worker_retirement.py. Reconcile late provider replies and independent expiry checks. | Lose a stop reply, restart the coordinator and replay both sweeps. Verify provider exit, outstanding external work, one slot release and a private receipt with stop time, idle seconds and retained resources with billing offline. Failed readback stays unresolved and escalates. | [x] [MERGED — PR #757 @ f99d355c](https://github.com/banodoco/otto/pull/757) |
| R Review the stop policy | N | RT-4 | Check adverse cases and the exact boundary between a suspicion and cancellation. | Record any wrong stop, late effect or untracked resource as blocking for automated cleanup. | [ ] |
