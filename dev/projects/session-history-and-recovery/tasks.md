# Tasks — Session history and recovery

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** SR-1, SR-1a, SR-2, SR-3, SR-4, R.

**Critical path:** SR-1 → SR-2 → SR-3 and SR-4 in parallel → R. SR-1a follows SR-1 independently and joins R.

**Test inventory:** Existing tests/test_hosts.py, tests/test_dispatch_holders.py and tests/test_send.py. New tests/test_session_index.py, tests/test_agent_tree.py, tests/test_worker_checkpoint.py, tests/test_worker_recovery.py and tests/test_issue_handoff.py.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| SR-1 Index task history | N | — | New otto/hosts/session_index.py and tests/test_session_index.py. Map versioned archive references and HB-5 invocation IDs to attempts. Expose a read-only lookup in the existing Otto CLI. Resolve a board URL plus run and task to a read-only history. Refuse ambiguous matches. | Look up a task across machines. Resolve its root and children, distinguish attempts and missing history, and deduplicate usage receipts without storing transcripts in the index. | [x] [Proof and independent review](https://github.com/banodoco/otto/issues/426#issuecomment-7798090337) |
| SR-1a Show the agent tree and model history | X | SR-1 | Extend the read-only Otto lookup and tests/test_agent_tree.py using [launch and model records](../../releases/managed-workers/dispatch.md). Rebuild from manifests with reordered events and overlapping retries. | From an issue, run and task show the starter, exact parent and children, requested versus observed models per turn, status and archive gaps. Test reused names and call IDs, missing start or end, provider fallback, unknown model and a replacement distinct from a child. Verify a redacted board summary. | [ ] |
| SR-2 Persist complete checkpoints | X | SR-1 | New otto/hosts/worker_checkpoint.py and tests/test_worker_checkpoint.py. Handle interruption and reordered uploads. | Kill during a work checkpoint and before the matching archive reference is committed. Restore only complete data and an unpushed patch. A synthetic secret stays out of metrics, issue links and shared exports. | [ ] |
| SR-3 Recover an unfinished assignment | X | SR-2 | New otto/hosts/worker_recovery.py and tests/test_worker_recovery.py. Join confirmed transfer, fresh admission and old receipt reconciliation. | Hold on silence. Prove a same-holder restart separately from replacement. A late old result, duplicate delivery and lost acknowledgement cannot cause another accepted effect. | [ ] |
| SR-4 Prepare an issue handoff | N | SR-2 | New otto/hosts/issue_handoff.py and tests/test_issue_handoff.py. Render the last verified revision, proof, unfinished step and safe checkpoint alias from durable evidence. Return a fragment for the existing STATUS writer. | With the worker gone, resolve an authorized issue, run and task to the latest complete manifest. A stale alias, ambiguous task, denied access or missing evidence cannot select a substitute. Test redaction and batching. Emit no GitHub write or grant. | [ ] |
| R Check replacement evidence | N | SR-1a, SR-3, SR-4 | Review agent attribution, stale actor rejection, issue lookup, archive access and retained data. | Resolve findings before qualification and record which versions can resume. | [ ] |
