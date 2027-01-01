# Otto development strategy

**Give a team a working development process it can change or leave.** Otto dev should run the same software template that a new team can install. An Astrid maintainer can adopt an improvement through a reviewed pin change and keep the procedures that belong to Astrid.

[Vision](vision.md) · [Release order and dependency map](releases/README.md) · [Project directory](projects/README.md) · [Lead board](https://github.com/banodoco/otto/issues/174)

## Focus now

**20 December 2026.** The next test for Otto is whether a second team can run the system without the people who built it. Three releases are open together. [Dispatch](releases/dispatch-mechanism.md) establishes which task can move and who holds it. [Managed workers](releases/managed-workers.md) has to preserve that work through a lost host. [Organisations](releases/organisations.md) makes the workflow reusable, including model choice and coordination across repositories. Keep the existing lanes with those outcomes. A worker can be waiting on a consumer or a decision while its release remains active.

The [release register](releases/README.md#current-lanes) maps each lane to its release. The [project directory](projects/README.md) includes work that stays outside a release. For the live queue, follow the lane brief and its board.

## Release map

This map follows the recorded relationships. Read the [project directory](projects/README.md#release-based-delivery) for project membership and the [handoffs](releases/README.md#current-lanes) before choosing work. A project without an Otto lane may be standing work, deferred or owned by a consumer.

<!-- block:delivery-map:start -->
<!-- Generated view: delivery-map-strategy; sources: release, lane and project records. Do not edit. -->
| Release | Lanes |
| --- | --- |
| [Consolidate Otto around one neutral core](releases/architecture-consolidation.md) (active) | [architecture-consolidation](releases/architecture-consolidation/briefs/architecture-consolidation.md) (active) |
| [Dispatch mechanism](releases/dispatch-mechanism.md) (active) | [Boards and hosts](releases/dispatch-mechanism/briefs/boards-and-hosts.md) (active) · [Transitions and dispatch](releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) (active) |
| [Extend an organisation with packs](releases/extensions.md) (active) | [Cost accounting](releases/extensions/briefs/accounting.md) (draft) · [Pack integration](releases/extensions/briefs/pack-integration.md) (active) |
| [Managed workers](releases/managed-workers.md) (active) | [Fleet operations](releases/managed-workers/briefs/fleet-operations.md) (active) |
| [Keep work moving across hosts](releases/operational-control.md) (draft) | No lanes declared |
| [Organisations from Otto](releases/organisations.md) (active) | [Multi-repo delivery](releases/organisations/briefs/multi-repo-delivery.md) (closed) · [Runtime and allocation](releases/organisations/briefs/runtime-and-allocation.md) (running) · [Templates](releases/organisations/briefs/templates.md) (paused) · [Workspace practices](releases/organisations/briefs/workspace-practices.md) (queued) · [Pilot standing brief — WR-8 board-to-machine wake](releases/organisations/briefs/wr-pilot.md) (draft) |
| [Reliability](releases/reliability.md) (active) | [Reliability](releases/reliability/briefs/reliability.md) (active) |
| [Complete workspace delivery](releases/workspace-delivery.md) (done) | [Workspace delivery](releases/workspace-delivery/briefs/workspace-delivery.md) (done) |
| [Run a workspace independently](releases/workspace-independence.md) (draft) | [Workspace portability](releases/workspace-independence/briefs/workspace-portability.md) (draft) |

**No lane declared** · [Action-first role check-ins](projects/action-first-role-checkins/plan.md) (queued) · [Actor agenda](projects/actor-agenda/plan.md) (queued) · [Adopt the workspace delivery release in astrid-dev](projects/astrid-dev-adoption/plan.md) (queued) · [Backstop empirical loop](projects/backstop-empirical-loop/plan.md) (active) · [GitHub identity consolidation](projects/github-identity-consolidation/plan.md) (queued) · [Guided organisation design](projects/guided-organisation-design/plan.md) (queued) · [Live improvement loop](projects/live-improvement-loop/plan.md) (active) · [Operational issues](projects/operational-issues/plan.md) (queued) · [Otto Controller](projects/otto-controller/plan.md) (queued) · [Pluggable CLI executors](projects/pluggable-cli-executors/plan.md) (queued) · [Unified pulse escalation and reliability](projects/pulse-escalation-and-reliability/plan.md) (queued) · [Pulse resolutions](projects/pulse-resolutions/plan.md) (queued) · [Pluggable measurement for &#96;otto pulse&#96;](projects/pulse-units/plan.md) (queued) · [Stateless role jobs](projects/stateless-role-jobs/plan.md) (queued) · [Unified pulse and task events](projects/unified-pulse-and-task-events/plan.md) (queued) · [Workspace management](projects/workspace-management/plan.md) (active)
<!-- block:delivery-map:end -->

## Release sequencing and gating rules

**Treat a handoff as a specific result.** The orchestrator should be able to say who needs what, which part can start now, which evidence would change that answer and who decides. A merged project PR, a qualified Otto package and an installed consumer pin answer different questions. Check the revision the receiving workspace will actually use.

- **Dispatch → Organisations.** Templates can prepare isolated work while Dispatch finishes. Integration waits for the [named changes on main](releases/organisations.md#joins-with-the-dispatch-mechanism) and the D1 package gate. Dispatch's D2 proof independently unlocks the Astrid dispatch handoff. A delay there need not stop template preparation.
- **Organisations → consumers.** After `T1-SW`, the clean-install proof (SW-10) can run separately from Astrid's adoption (SW-9). Astrid's board and health switch (HB-9) needs the SW-9 handoff. Its own release Lead lands that change. Otto keeps the upstream qualification evidence. **`T1-SW` and `SW-9` are unblocked by Pack integration and `P3`** and do not wait on `T1-TM`: packs consume the template contract, never the reverse.
- **Running lanes → [Operational control](releases/operational-control.md).** A holder should be able to discover a stalled task, see who owes the next action and resume it once. Prepare the pulse, agenda and controller proposals together. A local visibility test can precede a paid host trial. The communication reader matters to the agenda even if the rest of Dispatch has shipped.
- **Templates → [Extensions](releases/extensions.md).** Close **both `R1` correction handoffs** (`SW R1` and `TM R1`) before opening Pack integration, per [Organisations](releases/organisations/briefs/templates.md#r1-corrections). Start the pack contract when the template corrections and selection contract are ready. Local cost accounting can proceed independently on its own decisions. Prove the Accountant against synthetic data during pack development, then run pack work in **two stages with separate reviews** — **Stage A** (compose, trust, tools, accounting fixtures) and **Stage B** (Semantic PRs, Desloppify, adoption). Wait for both reviewed implementations before trying them together in a Hub. Only then consider a live reporting schedule.
- **Templates and Pack integration → [Architecture consolidation](releases/architecture-consolidation.md).** P1-7 needs no fork ruling and can start at opening (`P1-0` is waived/superseded); P1's read-model spine is already on `main` (9/12). The rest of P1 waits for the `T1` custody release of the files it extends. Gate each card on the file it touches, not on a lane finishing. **Pack integration owns resolution and composition through `PK-S`** (`RS1` + `PK-3` + `PK-4a` + `PK-5a`/`PK-5b`): `P3-2` reads `PK-S`'s effective selection inventory for pack-scoped `--help`, and `P3-4` relocates content only and never resolves packs itself. The `PK-5b` reader rewire waits for `P1` `R`, so P1 keeps the PK fixtures passing unchanged.
- **Runtime ruling → P4.** RS0-1 decides which runtime survives before P4 starts. The [Controller](releases/operational-control.md) keeps host authority. P4 may replace runtime code beneath it but adds no second wake, schedule or lease path. If the owner chooses the process contract, P4 consumes the pulse from Work visibility.
- **Clean installation → [Workspace independence](releases/workspace-independence.md).** Use SW-10 to distinguish a machine that cannot run the assignment from a workflow that still depends on its author. Investigate the machine during rehearsal. Try a standalone template and a fork after the clean install succeeds. Neither needs to wait for every pack or host provider.

**If only one lane becomes free**, first protect reviews and handoffs for the running releases. Give the next available slot to visibility into stalled work across those lanes if the owner accepts the scope and the project records have landed. If those decisions are still open, take the first ready Extensions lane. Architecture consolidation follows once the owner opens it: all six `RS0` forks are ruled (22 December 2026) and `PK-S` is the single pack resolution and composition path. Collect environment evidence alongside SW-10 before committing a separate team to portability.

The four proposed releases have independent entry conditions. The owner chooses which to open. No draft starts a worker, moves a task, grants spend or selects a package. A project may supply evidence to several releases while one lane retains the work. If the boundary changes, record the receiving holder and remaining work before moving it.

## Approved project references

**Accountable writer:** the owner ([`@peteromallet`](https://github.com/banodoco/otto/issues/174)). The owner writes this order and its ceilings; the **Lead** consumes them and never rewrites the order or a ceiling. This is the minimal **ordered** approved-project reference list the bounded delegation (`LS-D1`, [owner ruling](https://github.com/banodoco/otto/issues/174#issuecomment-8129222749)) draws from: the Lead may pull and place the projects below, in this order, within the owner's stored spend and standing WIP ceiling (WIP ≤ 8), for 30 days through 26 January 2027 or until the delegation is revoked. Scope add/drop, permissions, credentials and security, irreversible deletion and public publication stay **`owner_only`**.

Listing a reference authorizes no run by itself. The Lead reads placement only through the workspace's **trusted effective authority** — never [`dev/.otto/permissions.toml`](.otto/permissions.toml), which is inert while [`dev/otto.toml`](otto.toml) is unenrolled — and the existing **`FEED`** check-in word is a non-authorizing signal and ask that joins to it.

1. [Organisation templates](projects/organisation-templates/plan.md) — the template contract both real consumers read.
2. [Software development template](projects/software-development-template/plan.md) — the reusable software procedure a second team installs.
3. [Structured sense-checks](projects/structured-sense-checks/plan.md) — the two-workspace sense-check procedure; queued, and not launched.
4. [Declarable roles, check-ins and reminders](projects/unified-role-schedules/plan.md) — the resolved check-in contract behind [Runtime and allocation](releases/organisations/briefs/runtime-and-allocation.md): one binding, one clock, one composed message and the evidence that it is the message sent. Queued, unallocated and **not launched**; the **next eligible `#590` pull** within `WIP ≤ 8`, with schedule-reader custody reconciled against `WR-4` and `HC-4b.5` before any edit, and the Lead counting WIP, placing it and assigning the holder.

## Where to invest

| Priority | Outcome | Evidence that unlocks the next step |
| --- | --- | --- |
| 1 · Make the underlying work reliable | Two [dispatch lanes](releases/dispatch-mechanism.md#lanes) share one account of task state, evidence and custody. | D1 qualifies transitions, boards and shapes. D2 proves task dispatch in Otto dev. The [release map](releases/README.md#package-dependencies) distinguishes their dependencies. |
| 2 · Turn a working process into a reusable choice | The [Templates lane](releases/organisations/briefs/templates.md) supplies a common loader, inheritance, upgrades and a development workflow. Marketing exercises the same mechanism against different work. | On the candidate, Otto dev runs its own release workflow and Marketing rehearses its template. Both feed [T1 qualification](releases/organisations.md#package-milestones). |
| 3 · Prove a second team can use it | A clean installation runs a full cycle. Astrid adopts the agreed release and lane workflow through its own release. | A fresh team upgrades without losing a setting. Astrid demonstrates an ordinary and carried task, refusal and rollback. Compare the [adoption rows](projects/software-development-template/tasks.md) separately from each [command family](releases/dispatch-mechanism.md#adoption). |
| 4 · Prove a team can own the whole process | [Independent organisation templates](projects/independent-organisation-templates/plan.md) proposes local authorship and a self-contained fork using the same loader. | A different team runs without the donor workflow, including after an engine update. This is queued outside the current releases. Outside distribution stays deferred under the [release order](releases/README.md#release-order). |

Work can overlap whenever its recorded prerequisites permit. The [Templates joins](releases/organisations.md#joins-with-the-dispatch-mechanism) let guidance and catalogue work start on isolated candidates before D1 while keeping integration and qualification behind it. The schedule uses observable milestones. No calendar date, new launch or package version follows from a priority.

The [draft sequence](releases/README.md#proposed-releases) preserves room to stop. If existing preparation checks cover both workspaces, close the environment investigation with that evidence. If a team can meet its needs through a setting or pack, it need not maintain a fork.

## What a team gets to choose

| Choice | Where a change belongs | Upgrade behaviour |
| --- | --- | --- |
| Keep the base | Workspace declarations, records and local procedures | An engine update leaves the team’s operating model alone. |
| Select the software template | Pin the catalogue entry. Change shared behaviour once in Otto. | Preview inherited changes and opt in to an upgrade. |
| Customise it | Bind a permitted setting, add a procedure or declare a replacement. | Keep local choices and show which changed defaults they mask. Removing an override reveals the selected default. |
| Extend a selected workflow | The proposed [packs](projects/interoperable-packs/plan.md) add roles, tools, checks and procedures together. | Rehearse a pin change and removal while preserving the team’s own work. |
| Own a different workflow | In the proposed follow-up, author a local bundle or fork one under a distinct name. | The team maintains it. Any donor revision is history only. |

This table describes the target. Today Otto has workspace settings, named guidance replacements and record templates. The complete organisation selector and upgrade flow still need [TM-2 through TM-5](projects/organisation-templates/tasks.md). Selection cannot assign a worker, change a review budget or authorize a publication.

## Keep plans usable as work changes

A team should be able to improve a running plan without restarting its work. Start with the missing outcome. Use [Amend an existing plan](../guidance/workstreams/amend-plan.md) to choose between clarifying a proof, adding a task, deferring it or asking the owner to change scope. New and amended tasks share a [difficulty rubric](../guidance/settings.md#default-execution-route). Consequences determine which decisions need independent challenge. Each workspace chooses its own worker bindings.

[Organisation templates](projects/organisation-templates/plan.md#guidance-navigation) make the applicable procedures discoverable from a role or a parent procedure. The [software template](projects/software-development-template/plan.md#changing-an-active-plan) puts the change into practice. The orchestrator checks the actual assignment, the dispatcher reconciles grants and the Lead verifies the effect. Prove this in Otto dev before offering it to consumers. Keep one task table and preserve work in progress, ownership and review limits.

## How a change travels

Take the recurring problem of an unanswered dependency. The [board protocol](../guidance/workstreams/boards.md) identifies the request, receiver, reply and last processed message. The [software template](projects/software-development-template/plan.md#shared-check-ins) tells a lane orchestrator to inspect evidence and follow the original request when overdue. The workspace names its sessions, escalation contacts and actual schedule.

1. Reproduce the problem in Otto dev. Compare the two real uses required by the [Templates brief](releases/organisations/briefs/templates.md#standing-rulings). Keep a single-workspace convention local.
2. Change the shared procedure and its behavioural case in one Otto PR. Common mechanisms belong in Otto. Development choices belong in the selected template.
3. Prove the candidate through Otto dev’s normal entry point. Check what happens when the follow-up is still unanswered. A status message alone does not settle a request.
4. After qualification and approval, consumers preview the exact pin change. Inspect inherited rules, retained local decisions and changed defaults. Regenerate derived skills, exercise the same case and prove the way back. Each consumer owns its merge.

## Keeping this page current

Use the [release scoping procedure](agent/shared/workstreams/scope-release.md) to review new and carried projects. At a release opening, change of scope or handoff, update the outcome and reason here if the strategy changed. Put the exact entry evidence, parallel work, cut line and outstanding decisions in the receiving release's Timeline. When membership changes, edit the Relationships tables on the release and lane, then refresh the generated maps and return links with `python3 -m otto.cli --root dev views generate` from the repository root. Update the reasoning in the [release register](releases/README.md) and [project directory](projects/README.md) when a decision changes. An orchestrator should be able to explain a wait from those records without reconstructing the decision from chat. Keep daily progress in the project and board.

New projects inherit the navigation block from the [plan template](projects/templates/project/plan.md). For manually authored releases and briefs, add the following pair below the title. Keep all decisions outside it.

```markdown
<!-- block:delivery-links:start -->
<!-- block:delivery-links:end -->
```

## Where to look next

The [vision](vision.md) states the goals. [Gaps](vision.md#gaps) connect observed problems to projects. The [release register](releases/README.md) owns order, release masters own qualification, and lane briefs own coordination. Each project owns its inputs, decisions, tasks and evidence. Boards route action. Read [current projects](README.md#now) for activity and [all projects](projects/README.md) for scope. Keep task counts out of this page. The [technical philosophy](technical-philosophy.md) states the architecture rules.
