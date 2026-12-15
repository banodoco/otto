# Agent test feedback

**Project:** Agent test feedback

**Goal:** A team can see where a handover failed, fix the responsible instruction or tool and prove the change by replaying the same scenario with fresh agents.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size only the gaps left by AT-1.

**Waiting on:** Scope decision and allocation. This is a draft outside current releases and lanes.

## Outcome and scope

Give one fresh agent an ordinary request to prepare a handover. Give a second fresh agent only the message prepared for that recipient and the situation they can observe. Could they take the right action on the first turn? If the assignment is held, can they find the evidence, continue independent work and avoid a duplicate start?

Otto supplies reusable case selection, evidence capture, comparison and feedback. Workspaces supply scenarios, authority, role names, tools, expectations and the destination for a finding. Keep product rules and live operations with the workspace.

## Existing work and decision

Extend [Otto’s agent tests](../../agent-tests/README.md) only where [the comparison](inputs.md) shows a missing capability. Existing cases already chain by recipient. Compare three levels of proof separately.

| Mode | What the evidence can establish |
| --- | --- |
| Cold read | What a fresh actor would do from the instructions. |
| Offline rehearsal | Which actions the actor took against controlled tools, in what order, and what the tools returned as simulated time advanced. |
| Live observation | What an independently authorised host actually delivered. A declaration or simulated wake alone cannot establish this. |

## Sequence and readiness

[AT-1](tasks.md) compares existing proofs first. Retain the smallest uncovered work. Use the existing host interface where possible. If a capability is unavailable, record that limit. Keep the existing report-only path usable. No general scheduler, model launcher, new issue tracker or automatic production action is in scope.

## Interfaces and handoff

Preserve the selected handover exactly as delivered, with its case, recipient, source revision and fixture identity. Keep expectations, verdicts and previous reports away from both actors. Use synthetic data. A separate judge sees the actual message, the observations available to each actor, the event trace and the expected and forbidden behaviours. Distinguish a bad prompt, a missed instruction and a host failure. Missing evidence remains unknown.

Send the smallest supported finding to the responsible record using the workspace’s [improvement procedure](../../../guidance/workstreams/improve.md). Link related failures by cause. Keep the original result, correction and fresh replay together in the run sheet. Reopen only affected cases after a relevant input changes.

## Completion

Reproduce one failure, fix its source, rerun the entire affected chain from the original request and show the changed action. Prove the same mechanism on a software handover and a non-software example such as a publication approval. A deliberately broken sender, an unavailable tool and a recipient describing an action without taking it must give distinguishable results. An unrelated case keeps its evidence. No live side effects are required.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:improvement-runs-by-hand | primary |
