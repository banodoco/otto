# Main and subagent log backup

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-session-log-backup; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Managed workers](../../releases/managed-workers.md) (active) → [Fleet operations](../../releases/managed-workers/briefs/fleet-operations.md) (active)
<!-- block:delivery-links:end -->

**Project:** Main and subagent log backup

**Goal:** Find and restore an entire authorized OMP conversation tree and its diagnostics after the original machine has disappeared.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size after LB-1 measures existing coverage and bytes per active hour.

**Waiting on:** [Lane](../../releases/managed-workers/briefs/fleet-operations.md) launch and assignment. Resolve [operating choices](inputs.md#owner-decisions) at their gates. Offline scope first.

## Outcome and scope

Cover every managed parent, parallel and nested subagent on a machine, including failed children. Back up session JSONL, referenced results and approved artifacts plus separately labelled process diagnostics and stdout or stderr. Include per-source freshness and coverage for each authorized run. Support laptops through explicit enrollment. Leave unrelated homes, workspaces, credentials and personal sessions untouched.

## Existing work and decision

Local OMP 17.4.0 and 19.6.1 trials with loopback models each wrote a main JSONL file and a sibling tree containing a distinct child JSONL and result file. The child parentSession field was present only in 19.6.1. [Otto usage](../../../otto/usage.py) measures calls. [Astrid session evidence](https://github.com/banodoco/astrid-dev/blob/41cf5e5eeb796aeaaeba413f92ebfb6995484539/agent/roles/optimiser/collect-session-evidence.md) consumes records that already exist. [ECS logging](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/using_awslogs.html) captures process streams. Verify existing collectors against a clean-machine restore before writing another one.

Reuse [OMP session pack and unpack](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/session/session-transfer.ts) for the final offline archive on 19.6.1 after the writer releases ownership. A disposable two-home test recovered all four parent messages and a byte-identical child transcript plus its result file. The parent header changed on restore. Check archive hashes before unpacking and compare message records afterwards. Treat reported missing blobs as incomplete. The 17.4.0 host lacks that command. Keep live collection portable across both versions. Run one collector per enrolled machine or container with a private root per assignment. Enable native persistence and record the actual session path. Subscribe to child lifecycle events before prompting and reconcile the recursively discovered tree. Capture temporary children before cleanup. Use a private local store in fixtures and encrypted S3 for the AWS trial. Publish immutable data first and a checksummed manifest last.

## Sequence and readiness

LB-1 → LB-2 → LB-3 → LB-4 → R. Keep local storage proof independent of the AWS account. See the [cards and checks](tasks.md). Start only under a recorded assignment.

## Interfaces and handoff

Emit one versioned manifest per run attempt with host, workspace, issue, task, generation, root, parent, child, launch ID, spawn call and slot, brief digest, requested and observed models, timestamps, expected streams, byte ranges, sequence, hashes, missing files and last verified upload. Export a restricted lookup by issue, run, machine or child ID. SR-1 consumes these references. RT-3 receives the final flush receipt or an explicit loss record. Restoring evidence never activates a session or acquires custody.

## Completion

On two clean Linux homes run concurrent main sessions, two children and a nested child. Lose one machine mid-write. Reconstruct the tree elsewhere with all complete records through the last acknowledged manifest, correct parentage and bounded or reported loss. Deny a different assignment access. Separate archive completeness from ability to resume.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
