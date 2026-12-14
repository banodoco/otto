# Otto development strategy

**Give a team a working development process it can change or leave.** Otto dev should run the same software template that a new team can install. An Astrid maintainer can adopt an improvement through a reviewed pin change and keep the procedures that belong to Astrid.

[Vision](vision.md) · [Release order and dependency map](releases/README.md) · [Project directory](projects/README.md) · [Lead board](https://github.com/banodoco/otto/issues/174)

## Where to invest

| Priority | Outcome | Evidence that unlocks the next step |
| --- | --- | --- |
| 1 · Make the underlying work reliable | Two [dispatch lanes](releases/dispatch-mechanism.md#lanes) share one account of task state, evidence and custody. | D1 qualifies transitions, boards and shapes. D2 proves task dispatch in Otto dev. The [release map](releases/README.md#package-dependencies) distinguishes their dependencies. |
| 2 · Turn a working process into a reusable choice | The [Templates lane](releases/organisations/briefs/templates.md) supplies a common loader, inheritance, upgrades and a development workflow. Marketing exercises the same mechanism against different work. | On the candidate, Otto dev runs its own release workflow and Marketing rehearses its template. Both feed [T1 qualification](releases/organisations.md#package-milestones). |
| 3 · Prove a second team can use it | A clean installation runs a full cycle. Astrid adopts the agreed release and lane workflow through its own release. | A fresh team upgrades without losing a setting. Astrid demonstrates an ordinary and carried task, refusal and rollback. Compare the [adoption rows](projects/software-development-template/tasks.md) separately from each [command family](releases/dispatch-mechanism.md#adoption). |
| 4 · Prove a team can own the whole process | [Independent organisation templates](projects/independent-organisation-templates/plan.md) proposes local authorship and a self-contained fork using the same loader. | A different team runs without the donor workflow, including after an engine update. This is queued outside the current releases. Outside distribution stays deferred under the [release order](releases/README.md#release-order). |

Work can overlap whenever its recorded prerequisites permit. The [Templates joins](releases/organisations.md#joins-with-the-dispatch-mechanism) let guidance and catalogue work start on isolated candidates before D1 while keeping integration and qualification behind it. The schedule uses observable milestones. No calendar date, new launch or package version follows from a priority.

## What a team gets to choose

| Choice | Where a change belongs | Upgrade behaviour |
| --- | --- | --- |
| Keep the base | Workspace declarations, records and local procedures | An engine update leaves the team’s operating model alone. |
| Select the software template | Pin the catalogue entry. Change shared behaviour once in Otto. | Preview inherited changes and opt in to an upgrade. |
| Customise it | Bind a permitted setting, add a procedure or declare a replacement. | Keep local choices and show which changed defaults they mask. Removing an override reveals the selected default. |
| Own a different workflow | In the proposed follow-up, author a local bundle or fork one under a distinct name. | The team maintains it. Any donor revision is history only. |

This table describes the target. Today Otto has workspace settings, named guidance replacements and record templates. The complete organisation selector and upgrade flow still need [TM-2 through TM-5](projects/organisation-templates/tasks.md). Selection cannot assign a worker, change a review budget or authorize a publication.

## Let teams choose how work starts

A person, an agent, a timer or an incoming event can ask what should run next. They can also work together. For example, a timer can prepare a shortlist for a person to confirm while an existing grant allows routine work to start automatically. All use the same decision and reservation path. A wakeup confers no authority.

Otto owns identity, dependencies, approvals, limits, reservations, evidence and recovery. [Templates](projects/organisation-templates/plan.md#dispatch-settings) declare defaults and permitted changes. Teams choose eligibility, ordering, confirmation and worker profiles within those limits. Hosts connect clocks, events and worker clients. Changing a rule or client preserves holders and review history.

The target is a decision anyone can explain and replay. Show why work was chosen or held, where each rule came from and what a proposed change would do on the same facts. Prove it with one installed build. A [development team](projects/software-development-template/plan.md#what-a-fresh-clone-inherits) protects the last shared slot for a due review. Another team orders eligible work by deadline and waits for confirmation. Replaying a request or losing a response must never duplicate a writer, charge or round.

## Keep plans usable as work changes

A team should be able to improve a running plan without restarting its work. Start with the missing outcome. Use [Amend an existing plan](../guidance/workstreams/amend-plan.md) to choose between clarifying a proof, adding a task, deferring it or asking the owner to change scope. New and amended tasks share a [difficulty rubric](../guidance/settings.md#default-execution-route). Consequences determine which decisions need independent challenge. Each workspace chooses its own worker bindings.

[Organisation templates](projects/organisation-templates/plan.md#guidance-navigation) make the applicable procedures discoverable from a role or a parent procedure. The [software template](projects/software-development-template/plan.md#changing-an-active-plan) puts the change into practice. The orchestrator checks the actual assignment, the dispatcher reconciles grants and the Lead verifies the effect. Prove this in Otto dev before offering it to consumers. Keep one task table and preserve work in progress, ownership and review limits.

## How a change travels

Take the recurring problem of an unanswered dependency. The [board protocol](../guidance/workstreams/boards.md) identifies the request, receiver, reply and last processed message. The [software template](projects/software-development-template/plan.md#shared-check-ins) tells a lane orchestrator to inspect evidence and follow the original request when overdue. The workspace names its sessions, escalation contacts and actual schedule.

1. Reproduce the problem in Otto dev. Compare the two real uses required by the [Templates brief](releases/organisations/briefs/templates.md#standing-rulings). Keep a single-workspace convention local.
2. Change the shared procedure and its behavioural case in one Otto PR. Common mechanisms belong in Otto. Development choices belong in the selected template.
3. Prove the candidate through Otto dev’s normal entry point. Check what happens when the follow-up is still unanswered. A status message alone does not settle a request.
4. After qualification and approval, consumers preview the exact pin change. Inspect inherited rules, retained local decisions and changed defaults. Regenerate derived skills, exercise the same case and prove the way back. Each consumer owns its merge.

## Where to look next

The [vision](vision.md) states the goals. [Gaps](vision.md#gaps) connect observed problems to projects. The [release register](releases/README.md) owns order, release masters own qualification, and lane briefs own coordination. Each project owns its inputs, decisions, tasks and evidence. Boards route action. Read [current projects](README.md#now) for activity and [all projects](projects/README.md) for scope. Keep task counts out of this page.
