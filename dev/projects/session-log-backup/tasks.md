# Tasks — Main and subagent log backup

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** LB-1, LB-2, LB-3, LB-4, R.

**Critical path:** LB-1 → LB-2 → LB-3 → LB-4 → R. Keep local storage proof independent of the AWS account.

**Test inventory:** Existing tests/test_hosts.py. New tests/logs/test_inventory.py, tests/logs/test_capture.py, tests/logs/test_archive.py and tests/logs/test_restore.py. Use generated records and isolated real OMP processes with a loopback model.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| LB-1 Establish coverage | N | — | tests/logs/test_inventory.py and the collector inventory. Compare native sessions, diagnostic streams, usage and any existing uploader. | For each OMP version identify root, child, failed child, nested child and attachments. Verify native pack on a stopped writer, missing blobs and the 17.4 fallback. A title may precede the session record. Detect disabled persistence and foreign roots. Reuse an existing collector wherever the restore test passes. | [x] [MERGED — PR #492 @ da5b88e](https://github.com/banodoco/otto/pull/492) |
| LB-2 Capture the session tree | X | LB-1 | otto/session_logs/capture.py and tests/logs/test_capture.py. Capture [parent and child evidence](../../releases/managed-workers/dispatch.md) before the first prompt. Join lifecycle events and transcript UUIDs before transient children disappear. | Run two parents with identical child names and multiple siblings per call on OMP 17.4.0 and 19.6.1. Verify parent, call, slot and assistant model evidence. Handle absent parentSession, rotation, compaction, partial JSONL and process restart. Record gaps explicitly. No mixed parents, double-counted records or unrelated files. | [x] [MERGED — PR #764 @ 9f6d6391](https://github.com/banodoco/otto/pull/764) |
| LB-3 Ship verifiable backups | X | LB-2 | otto/session_logs/archive.py and tests/logs/test_archive.py. Support local and S3-compatible fixtures, retries, bounded spool and expiry. | Target 30-second checkpoints plus child completion, shutdown and pre-drain flush. Interrupt an upload, replay it and verify manifests never expose partial data. Alert on stale backup or full spool. Test access isolation, retention and redaction of shared views. | [x] [MERGED — PR #765 @ b691c032](https://github.com/banodoco/otto/pull/765) |
| LB-4 Restore on a clean machine | N | LB-3 | otto/session_logs/restore.py and tests/logs/test_restore.py. Provide an operator lookup and read-only restore with integrity report. | Destroy the original disposable home. Recover exact committed records, launch edges, brief digests, child results and private invocation references usable by SR-1a after machine loss, report the missing tail, detect corruption and deny another workspace. Verify a synthetic secret never appears in an issue, index or operator log. | [x] [MERGED — PR #776 @ 1aec619a](https://github.com/banodoco/otto/pull/776) |
| R Assess restore and privacy | N | LB-4 | Check restore proof, scope boundaries and deletion behavior. | Block a complete-backup claim on missing children, undisclosed loss, unrelated capture or access leakage. | [ ] |
