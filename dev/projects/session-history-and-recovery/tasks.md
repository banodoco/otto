# Tasks — Session history and recovery

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** SR-1, SR-2, SR-3, R.

**Critical path:** SR-1 → SR-2 → SR-3 → R.

**Test inventory:** Existing tests/test_hosts.py, tests/test_dispatch_holders.py and tests/test_send.py. New tests/test_session_index.py, tests/test_worker_checkpoint.py and tests/test_worker_recovery.py.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| SR-1 Index task history | N | — | New otto/hosts/session_index.py and tests/test_session_index.py. Map versioned archive references to attempts. Resolve a board URL plus run and task to a read-only history. Refuse ambiguous matches. | Look up a task across machines. Resolve its root and children, distinguish attempts and missing history, and deduplicate usage receipts without storing transcripts in the index. | [ ] |
| SR-2 Persist complete checkpoints | X | SR-1 | New otto/hosts/worker_checkpoint.py and tests/test_worker_checkpoint.py. Handle interruption and reordered uploads. | Kill during a work checkpoint and before the matching archive reference is committed. Restore only complete data and an unpushed patch. A synthetic secret stays out of metrics, issue links and shared exports. | [ ] |
| SR-3 Recover an unfinished assignment | X | SR-2 | New otto/hosts/worker_recovery.py and tests/test_worker_recovery.py. Join confirmed transfer, fresh admission and old receipt reconciliation. | Hold on silence. Prove a same-holder restart separately from replacement. A late old result, duplicate delivery and lost acknowledgement cannot cause another accepted effect. | [ ] |
| R Check replacement evidence | N | SR-3 | Review stale actor rejection, archive access and retained data. | Resolve findings before qualification and record which versions can resume. | [ ] |
