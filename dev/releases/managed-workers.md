# Managed workers

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-managed-workers; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [Fleet operations](managed-workers/briefs/fleet-operations.md)
<!-- block:delivery-links:end -->

**Release:** managed-workers

**Status:** active

**Owner:** `fleet-orchestrator` for the Fleet Operations lane under the [owner handoff](https://github.com/banodoco/otto/issues/174#issuecomment-7782920746).

**Board:** [Fleet operations #422](https://github.com/banodoco/otto/issues/422).

**Release lead:** `otto-lead` accepted operational responsibility for the FQ-0 readback and grant decision on [board #174](https://github.com/banodoco/otto/issues/174#issuecomment-7758529813). This appointment does not itself activate the lane.

**Advisory lead:** The owner assigned the existing [`otto-lead`](https://github.com/banodoco/otto/issues/174#issuecomment-7665248891) on 16 December 2026 for advice across all seven projects. Confirm the current holder on [board #174](https://github.com/banodoco/otto/issues/174) before asking for a decision. Route cross-project design, custody conflicts and FQ-0 compatibility questions there. This grants no launch, review, spend or release authority.

**State:** The [GH-1 launch](https://github.com/banodoco/otto/issues/422#issuecomment-7783287666) on 16 December 2026 began offline authoring under the [starter ruling](https://github.com/banodoco/otto/issues/174#issuecomment-7773367090). The release order stays unchanged. AWS provisioning, paid trials and live consumer rollout each require separate approval.

## Outcome

Give a team a way to send work from a GitHub issue to a disposable machine, inspect what the agent and its children did, and complete the task after the machine disappears. Start with Astrid Dev on Linux. Repeat the same path with Otto dev to find assumptions that belong in Astrid.

The [fleet operations lane](managed-workers/briefs/fleet-operations.md) owns the joined result. It can start with disposable copies of both workspaces. Keep the existing dispatcher as the sole writer on live work. No current release waits on this proposal.

## Scope and cut line

The owner asked for a dedicated lane covering AWS setup, startup, issue-driven work, backups of the main thread and subagent logs, recovery and economical cleanup of idle, expired and likely dead machines. One orchestrator follows the whole outcome across seven projects. The [16 December decision](managed-workers/dispatch.md) makes programmatic dispatch the default for new managed projects and requires recoverable worker briefs and subagent history. Split another lane only if a provider has its own team, schedule and independent qualification.

M1 is the first usable local handover from a GitHub issue. The optional offline report can follow M1 independently. No milestone waits for billing. M2 adds reusable operation and measured retirement. M3 is required to claim AWS readiness. A 50-machine production rollout, a second cloud implementation and any live Astrid version change are outside this cut. Keep the existing release order unchanged.

## Timeline

1. **Before each assignment**, check the [Fleet Operations journal](https://github.com/banodoco/otto/issues/422), the review route and the [FQ-0 and FQ-0.1 preflights](../projects/fleet-qualification/tasks.md). An active lane permits no inference about available workers or a paid trial.
2. **Prove the local pilot and reuse.** Follow the seven [Fleet projects](managed-workers/briefs/fleet-operations.md) through the M1 and M2 evidence below. Hand the reviewed RT-3 drain and fence to [Runtime and allocation](organisations.md#timeline) when the consumer can verify it on its own base. That handoff need not wait for M3.
3. **Before cloud proof**, resolve the account, capacity, recovery and shutdown decisions below. If held, keep M3 open. Do not relabel fixture evidence as an AWS run.
4. **For accounting**, preserve the worker and host evidence for [remote reconciliation](extensions/briefs/accounting.md). Fleet keeps shutdown and FQ-3a. The accounting collector can compare exports offline. Billing access and successful reconciliation must never be prerequisites for stopping a host.

## What counts as working

| Milestone | Demonstration | Decision enabled |
| --- | --- | --- |
| M0 · First assignment | From a clean Linux home, prepare the selected Astrid sources twice, admit one intended worker, start a fresh private OMP process and correlate its native ID to the issue. Refuse a wrong role and a full pool before launch. | Debug setup and handoff without cloud access. |
| M1 · First local pilot | Two isolated workers and two real OMP helpers launched in one call. Verify the initial briefs and recover the parent, sibling identities and observed model history. A receives a trusted request. B stays busy. Stop A after the durable receipt and checkpoint. Restore its main and child logs in a fresh home using the verified backup. Reconcile ownership, explicitly hand over unfinished work, admit a replacement and accept one result. Replay the old delivery and a late completion. Neither may affect B or the new holder. | A useful local pilot. Require an actual Astrid task claim, worker handoff, archive restore, authoritative result and issue handoff with billing offline on disposable copies. A manager wake alone is insufficient. |
| M2 · Reusable candidate | Repeat the critical path on Otto dev with only workspace configuration changed. Simulate 50 concurrent workers, shared and distinct reads, a coordinator restart, a provider outage and simultaneous stop. Verify per-scope isolation, bounded demand, zero false idle stops, recovery of owned orphans and replayable usage evidence with gaps marked. | Decide whether to qualify a particular immutable candidate for a cloud trial. |
| M3 · Cloud proof | In one approved AWS account, deploy the reviewed stack and run two tasks with fixed capacity and a hard deadline, kill one, restore on a fresh machine, drain both and reconcile provider resources. Review bills separately after the trial. | Qualifies that provider and image only. A 10-worker step and then 50 require evidence and a limit for each. |

M0–M2 use local fixtures for GitHub, model and provider infrastructure with real Otto and OMP processes for the joined rehearsal. A simulated participant is not an OMP process. Preserve counts for each in the evidence. Report M3 as pending until a real trial. The local milestone may ship as a rehearsal independently. A claim of end-to-end cloud operation requires M3.

## Boundaries and owner choices

- **Otto** owns the reusable worker lifecycle, permission checks, shared observations, session index and evidence. Use the existing dispatch, host, delivery and safe-send contracts. Keep provider drivers replaceable. Start with one coordinator on persistent local storage.
- **Astrid Dev** supplies the actual setup recipe, checkout list, workspace policy and verification commands. Require a working Astrid change set covering installation, confirmed task dispatch, child log backup, recovery, proof return and shutdown. An installer-only patch cannot satisfy M1. Track the reviewed Astrid revision and test it against an exact Otto candidate. Track adoption through [consumer adoption](README.md#consumer-decisions). The incumbent remains the only live writer during shadowing.
- **The OMP adapter** owns native session capture, child discovery and wake transport. A normal issue label can suggest work. Only a trusted, addressed board message and the relevant Otto checks can act on an assignment.
- **Provider policy** sets account, region, concurrent slots, allowed routes, attempt limits, deadline, teardown owner and emergency stop before any paid experiment. Existing permissions and provider restrictions still apply. GitHub request limits protect control traffic.
- **[Issue handoffs and reporting](managed-workers/issues.md)** keep a human-readable trail on the assigned board. Save usage as work happens. Price it only after the run. The pilot requires neither billing access nor a new database.

## Qualification record

For each milestone retain immutable input revisions, installation and negative controls, elapsed times, usage by model, provider operations, attempts, custody changes, delivered IDs, task readback, cleanup and evidence links. Keep raw sessions private. Record what was simulated and what failed. The release lead closes only the demonstrated scope. Report consumer rehearsal, proposed patch, deployed switch and rollback separately.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:fleet-operations | delivery |
