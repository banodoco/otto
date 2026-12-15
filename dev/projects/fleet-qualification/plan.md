# Fleet qualification with Astrid Dev

**Project:** Fleet qualification with Astrid Dev

**Goal:** Demonstrate the full issue-to-result workflow on Astrid Dev and a second workspace, then qualify one cloud environment.

**Status:** queued

**Owner:** Unassigned

**Estimate:** First local pilot is the near-term target. Size the cloud trial after M2 and provider selection.

**Waiting on:** [Lane](../../releases/managed-workers/briefs/fleet-operations.md) launch and assignment. Resolve [operating choices](inputs.md#owner-decisions) at their gates. Offline scope first.

## Outcome and scope

Own the runnable consumer fixture, actual installer integration proposal, failure tests and first provider trial. Keep the fixture in Otto and the opt-in installer change in an Astrid-owned patch. Exercise the same worker interface with Otto dev. Defer a general multi-cloud provisioner.

## Existing work and decision

[Astrid setup](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539/env/dev) and [the adoption project](../astrid-dev-adoption/plan.md) already separate preparation and consumer rollout. The isolated issue-channel prototype includes an opt-in hook and a real Astrid plan-claim fixture. Its host and board tests do not establish worker replacement.

Begin with a failing joined test. Run the exact Astrid setup, doctor, plan claim and addressed request on disposable copies. Preserve the existing default install and check how the current pin behaves. Prove an immutable compatible candidate separately. Provide the patch, readback, rollback and remaining holds to the consumer owner.

## Sequence and readiness

FQ-0 → FQ-1 → FQ-2 → FQ-3 → R → FQ-5, with FQ-4 joining at R. Keep M3 outside the local pilot. See the [cards and checks](tasks.md). Start only under a recorded assignment.

## Interfaces and handoff

Record both package IDs, image digest, adapter revision, installer diff, machine identities, attempt history, final task evidence and cleanup. The consumer handoff names the owner and destination for each patch. For affected command families include at least a full day of shadow comparison, resolved differences and tested revert before the owner’s switch decision.

## Completion

Show M0–M2 locally. Record cloud qualification separately with real resource cleanup. Report the exact Astrid adoption disposition even if deferred. A consumer switch needs its own release evidence.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
