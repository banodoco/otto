# Managed dispatch and worker history

**Decision · 16 December 2026.** A new managed project uses programmatic dispatch by default. This applies to every project in Fleet Operations. It sets who starts the worker. A project record, GitHub event or policy default cannot itself authorize a start.

**The trusted dispatcher entrypoint is a brief binding, not a launch-text quote.** A lane or project brief binds the exact entrypoint that alone may start managed root workers (for example `python3 -m otto.task.dispatch`); the launcher renders that binding into the execution-context block it prints, and a session dispatches managed work only through the entrypoint its brief binds. An entrypoint that is only quoted — from a launch text, an issue comment or a policy default — with no accepted brief binding it is a stop: show the reason and start nothing, and never substitute or invent one.

## One path into a worker

1. The orchestrator grants scope and limits. The manager owns the task outcome and proof. On a dispatcher lane the dispatcher performs the delegated manager duties. An assigned dispatcher alone starts managed root workers. The parent worker may start bounded helpers within the same assignment.
2. Resolve a new managed project's absent start setting to programmatic dispatch. An explicit alternative needs an authorized exception recorded in the brief, with one identified starter. Preserve existing assignments and unmanaged projects. If the dispatcher, permit, role mapping, approved model or current holder check is missing, show the reason and start nothing. Never silently appoint a second starter. Installation and preview remain read-only with respect to dispatch.
3. Reconcile issue, timer and manual requests against one task reservation. Before launch, resolve the exact repository and base, claim the task under the installed authority and persist the attempt and launch intent. Recheck at activation. A lost response requires readback. A retry or replacement references the earlier attempt and gets a new attempt ID. An unchanged session resume retains its identity.
4. The parent integrates and verifies its helpers’ evidence and returns one result. Preserve the [Otto delivery rules](../../../guidance/workstreams/release-lane-delivery.md) and the [board handoff](issues.md). A helper has no independent authority to accept, merge, review its own work or grant more capacity.

## Move the common parts from Astrid now

| Use in Otto | Keep in Astrid Dev |
| --- | --- |
| Generalize [task brief generation](https://github.com/banodoco/astrid-dev/blob/25e5f2a98c1b09e8f643012d9deac31c23b3a6ea/scripts/ember_runner.py#L727-L759) and reuse the [native relay test](https://github.com/banodoco/astrid-dev/blob/25e5f2a98c1b09e8f643012d9deac31c23b3a6ea/scripts/test_task_dispatch_e2e.py#L301-L316) as a compatibility fixture. | Map the existing plan row, workspace paths, release decisions, branch conventions, board vocabulary and proof workflow into that input. |
| Use Otto’s dispatch, host, safe-send and usage contracts. Before coding, compare [worker activation #304](https://github.com/banodoco/otto/pull/304) and [profile plan #388](https://github.com/banodoco/otto/blob/3ac2e2cca9e4b5e53328da98c01dbd9f298a20a8/dev/projects/programmatic-dispatch/tasks.md#L38-L46). Coordinate PD-16 drivers, PD-19 helpers, PD-23 event replay and PD-24 capacity. Implement only missing behavior with those owners. | Keep one live reservation authority through migration. Compare generated instructions and side effects offline before switching. Keep release-specific provider choices and rollback here. |
| Use [HB-5](../../../otto/usage.py) for per-invocation evidence, the session backup for private files and SR-1 for lookup. This pilot prices usage only after completion. If a selected profile mandates advance spend reservation, record the incompatibility at preflight. Never bypass an existing restriction. | Continue using the current installer and environment checks. Feed requirements to [Workspace environments](../../projects/workspace-environments/plan.md). The shared environment project is independent of this work. |

### What the worker receives

WS-1a renders a versioned brief per attempt from the authorized records. Include the creator and reply destination, role and lane instructions at fixed revisions, one outcome, allowed and excluded paths, base SHA, branch and commit policy, focused proof, escalation and stop rules, and the helper policy below. Include only relevant information. A role file in a different repository must be bundled or verified readable at its exact revision. If required information is absent, block before execution.

Store the exact rendered brief privately with its SHA-256, source revisions and delivery record. Verify the assigned brief text inside the first model request on a loopback provider, independent of host instructions. Also check a retry and one helper. In production record the observed delivery boundary. Rendering, host acceptance, model request and a worker’s first status are distinct evidence. Never claim the model read a referenced file from a path alone.

### How to delegate

Use the [Otto task rubric](../../../guidance/settings.md#default-execution-route) for each subtask and [bounded delegation](../../../guidance/workstreams/iterate.md#delegate-bounded-facts). Apply [Astrid’s rule for separating difficult work](https://github.com/banodoco/astrid-dev/blob/25e5f2a98c1b09e8f643012d9deac31c23b3a6ea/agent/shared/workstreams/plan.md#L98-L109).

> X and S authors should delegate most separable implementation, research and checks to the route named by their binding's `delegate_to` within the approved grant. Include the exact [routing-file](../../model-routing.yaml) instructions in each brief — the helper route, model, effort and intent all come from that YAML. Give each helper one smaller outcome, allowed tools and files, proof and a return destination. Use the default route by default, including ordinary hard work. Use X for a specific extra-hard problem such as a crash race and record why. Keep the final decision, integration and verification with the parent. Do small inseparable work directly. Report any unavailable required delegation.

X and S leads delegate bounded research, mechanical changes and checks to their helper route where allowed. Preserve the rubric’s exceptional S design and T editorial routes. Role and route do not imply an effort flag. Resolve provider, model and effort from the approved run binding's routing file rather than from this prose. Enforce shared slots, time, depth and permissions at the host. A child may return a candidate patch within its scope where allowed. Follow stricter evidence-only profiles. No independent branch updates or recursive grants. Observe nested agents even when the profile would refuse creating them.

## What gets saved

Keep a private append-only event file per writer with stable record IDs and a versioned manifest per attempt. Store local evidence on durable storage during rehearsal, then use encrypted S3 for the AWS trial. The index is rebuildable. GitHub keeps its current task and board records.

| Record | Key and contents |
| --- | --- |
| Assignment | Workspace, issue, run, project, card, holder generation and attempt. Record the authorizing grant, dispatcher identity, machine reference and root launch ID. |
| Launch | Unique launch ID, immediate parent launch ID, root ID, parent OMP session ID, tool-call ID, child slot, name, reason, route, brief digest and requested binding. Record intent before starting even if the child never produces a transcript. |
| Session | Join the launch to the native session UUID, lifecycle timestamps, terminal outcome or missing end, result and evidence references. A replacement has a predecessor link distinct from a parent link. |
| Model use | Attach each observed invocation to its launch and HB-5 identity. Record configured route, resolved model, observed provider and model, effort when evidenced, usage, retries and fallback changes. Keep upstream identity unknown when only an alias is reported. A transcript message is not proof of every provider retry. |
| Archive | Checksums, stream ranges, upload time, last verified manifest and explicit gaps. Publish the manifest after its referenced objects. Retain the parent-child edges across loss, restore and path changes. |

Subscribe before the first prompt. Pair the emitting parent session and task tool-call ID with the lifecycle child index and session file, then read the child UUID from its session header. Store the edge immediately. A single call can spawn several siblings. The same display name, path or call ID can recur elsewhere. Use an explicit unknown when evidence conflicts. Deduplicate replay by stable IDs and never add a parent’s summary to its children’s usage.

In local two-child trials, both OMP 17.4.0 and 19.6.1 emitted the parent call ID and slot in lifecycle events. Only 19.6.1 also recorded the parent path and initialization call ID in these child files. Capture the live events on both versions. Do not rely on reconstructing the tree later from filenames.

**Operator view.** Resolve the issue plus run and task to all attempts. Expand a worker to see its helpers, requested and observed models, route reasons, status, missing evidence and authorized links to exact briefs and logs. A normal GitHub STATUS can say “Two helpers finished. One retry. Proof attached.” Keep prompts, model IDs, provider data and transcript contents private. [FQ-3a](../../projects/fleet-qualification/tasks.md) can price observed usage afterwards without waking an agent.
