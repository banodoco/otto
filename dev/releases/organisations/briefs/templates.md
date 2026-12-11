# Lane brief — Templates

**Lane:** templates

**Release:** [organisations](../../organisations.md)

**Status:** active

**State:** TM-1 and SW-1 contract preparation first. Implementation waits for D1 and the [release joins](../../organisations.md#joins-with-the-dispatch-mechanism). No consumer switch, new package or publication is authorized by this launch.

**Go:** the owner's 11 December 2026 instruction to set up the lane with one dispatcher and one orchestrator, using local Codex Astra and Meta. This replaces the 5 December manager launch messages and opens the two read-only contracts. Keep the agreed review limits and owner decisions.

**Orchestrator:** `templates-orchestrator` on [#133](https://github.com/banodoco/otto/issues/133), accountable for both projects.

**Dispatcher:** `templates-dispatcher` operates [#134 for TM](https://github.com/banodoco/otto/issues/134) and [#135 for SW](https://github.com/banodoco/otto/issues/135). These are project boards. Do not start the former managers.

**Reviewer:** a fresh Codex Astra session independent of the authors, only for a reserved RS1 or R. One round per stage per project.

**Board:** [#133](https://github.com/banodoco/otto/issues/133). The [Lead](https://github.com/banodoco/otto/issues/174) coordinates all three lanes. Use run `otto-organisations-2026-12` and preserve signed handoffs.

This brief is the orchestrator's master document: current state only. The release master owns scope, joins, milestones and qualification; each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

A workspace is a chosen template plus its own product binding. Otto ships an empty base and a catalogue; astrid-dev's way of working is the software development template, which Otto dev, astrid-dev and the owner's next development workspace run on.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Organisation templates](../../../projects/organisation-templates/plan.md) | **Now:** TM-1, the contract, checked against shipped Foundation decisions or a Lead ruling. TM-2 needs D1 and shapes R. TM-3 also needs DS-2 on main. TM-7 waits for DS-9. | `project/organisation-templates` from main |
| [Software development template](../../../projects/software-development-template/plan.md) | **Now:** SW-1, the contract cut to what both witnesses use. After D1, SW-7 needs its RS1 and TM-1 placement. SW-2 needs its RS1, shapes R, TM-4, TM-5, DT-2, DT-3 and TD-3 on main. | `project/software-development-template` from main |

Organisation templates leads this lane: the software template is a template.

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Organisation templates tasks](../../../projects/organisation-templates/tasks.md)
- [Software development template tasks](../../../projects/software-development-template/tasks.md)

## How it runs

Use the [local dispatcher procedure](../references/astrid-execution.md#templates-local-dispatcher). One pair runs both queues. No per-project managers, ChatGPT chats, browser relay, sentinel or cloud workers for this lane.

| Role | Check-in minutes each hour | Responsibility |
| --- | --- | --- |
| `templates-orchestrator` | :04 and :34 | Read #174, #133 and both project boards. Recheck dependencies and permitted edits, reserve exact paths, issue GO on the corresponding project board, resolve questions and prepare accepted slices as PRs. |
| `templates-dispatcher` | :09 and :39 | Reconcile decisions, confirm custody, launch at most one author per card, verify the task and merged project heads, dispose of findings, integrate accepted work into its project and propose task progress on main. |
| `otto-lead` | :52 | Resolve cross-lane collisions and merge qualified PRs to main. |

At launch run both preflights. Start the two S contracts concurrently once each has GO. TM-1 writes only `dev/projects/organisation-templates/evidence/tm-1.md`. SW-1 writes only `dev/projects/software-development-template/evidence/sw-1.md`. Both inspect immutable inputs and record paths and commits, witnesses, exclusions and unresolved decisions. Do not change product code or consumer repositories. Resolve shared contract terminology at the join before dependent work.

Use the same author for corrections. On a repeat block, identify the policy, process or capability that caused it, correct it within delegated authority and test the failing example. Keep unrelated work moving. Before each GO and amendment [check the entire assignment](../../../../guidance/workstreams/packet-dispatch.md#check-the-assignment-before-dispatch). Report pushed, tested and landed heads separately. Check-ins continue through handoff or closure. Cancel only the relevant session's schedule when its role ends.

## Standing rulings

- **Empty base:** keeps identity, pin, entry point, stand-up guidance and the vision structure (vision, pillars, goals, gaps); roles, workstreams and release process come from the chosen template (owner, 5 December 2026).
- **Two witnesses:** a piece enters a template only when Otto dev and astrid-dev, or two other real workspaces, both use it; otherwise it stays the workspace's own code (owner, 5 December 2026).

## Context

- **Decisions:** the [design](../../../proposals/otto-only-organisation/design.md), its [dispositions](../../../proposals/otto-only-organisation/dispositions.md), and each project's owner decisions in its `inputs.md`.
- **Gaps this lane bridges:** [a new organisation needs a copy](../../../gaps/new-organisation-needs-a-copy.md), [no view across workspaces](../../../gaps/no-view-across-workspaces.md), [pin bump misses copies](../../../gaps/pin-bump-misses-copies.md) and [guards not in the package](../../../gaps/guards-not-in-the-package.md).
- **Lead and lane procedures:** SW-7 brings this release's Lead and lane procedures, and fuller release and lane templates, into Otto; this release is their second witness.

## Cut line and coordination

- **Never slips:** the template model, inheritance and upgrade (TM-1 to TM-5); the software template through Otto dev's adoption (SW-8) and the clean-room rehearsal (SW-10); astrid-dev's release and lane workflow from the template (SW-9, which now holds AD-4).
- **Slips first:** the marketing rehearsal (TM-8). Outside templates (TM-6) are deferred.
- **The dispatch mechanism:** this lane builds on its slices once they land on main; watch its lane boards for landings.
- **Shared files:** `otto/cli.py` and `otto/templates.py`. Reserve exact functions on the lane board, and take collisions with the dispatch mechanism's lanes to the Lead.
- **Foundation:** TM-1 checks the empty base and goal/aspiration terminology against the shipped Foundation and its [decisions](https://github.com/banodoco/otto/issues/57). The foundation project is closed. Route unresolved ownership to the Lead instead of waking a retired manager.
- **Workspace delivery:** check relevant historical reservations and the current [transitions](https://github.com/banodoco/otto/issues/175) and [boards](https://github.com/banodoco/otto/issues/176) lanes before assigning shared files. SW-9 owns the single adoption of AD-4.
- **CI:** shared with the dispatch mechanism's lanes. Stagger full runs.

## Owner only

- The owner's go on this brief. It delegates merging accepted slices and project PRs to main to the Lead, on green CI and recorded proof.
- Owner decisions listed in each project's `inputs.md`.
- Turning auto-merge on for any repository.
- Package publication, consumer pins, and any change to astrid-dev or Astrid Marketing (their owners land their own adoption PRs).
- Naming the next development workspace (SW-11).
- Scope or completion changes, new spending, credentials or permissions.

## Launch

1. Reuse #133, #134 and #135. The Lead records the two verified local OMP sessions, the coordinator checkout and dispatcher binding. Supersede legacy instructions without reviving old sessions. Verify exactly one session schedule for each role.
2. Fetch main and inspect both project branches. Advance an unchanged ancestor by fast-forward only after the setup lands. Preserve any divergent work and contact the Lead. Verify task branches and existing holders before dispatch.
3. Post preflight evidence on #133. The orchestrator posts one scoped GO per project with actual SHA, route, evidence location, source pins, and proof. The dispatcher [checks freshness and identity](../references/astrid-execution.md#dispatch-mechanism-launch-checks) immediately before each launch. Record worker identity and actual start separately from GO.
4. For recovery, reconcile existing sessions, processes, logs, remote pushes and any review receipt before retrying. Do not use a new session to reset an allowance. Escalate an unresolved binding to the Lead.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:organisation-templates | included |
| includes-project | project:software-development-template | included |
